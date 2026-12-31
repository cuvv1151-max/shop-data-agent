"""What had to be known before the comparisons could be fixed, tried once on the whole log: whether one pass over the raw log can fill two tables, how to
lay out the landed log so that it takes little room, how unevenly the busiest categories load the machines, and how the plain way of writing does. The
sixth part was added after the first five had shown where the time goes: days that meet on one machine, and stages that get a single machine.

    python -m big.tune            # big/runs/tune.json; goes on where it stopped
"""
import re

from . import HOME, compare, look
from .build import REPORTS, Job, create, differences, old, sources, text_of
from .cloud import Cloud, OverLimit, stages
from .steps import Steps

LOG, PAIRS = "ods_tb_behavior", "dws_tb_user_cate_day"
OWN = {"odps.sql.reshuffle.dynamicpt": "false"}             # our own order of the rows counts; by default MaxCompute spreads them once more
LAYOUTS = {                                                 # how the rows of a day are put in order before they are written
    "as_they_come": ("", {}),
    "as_they_come_own": ("", OWN),
    "user_time": ("distribute by dt sort by uid, ts", OWN),
    "user_category": ("distribute by dt sort by uid, cate, brand, ts", OWN),
    "category_user": ("distribute by dt sort by cate, brand, uid, ts", OWN),
}
MANY = {"odps.sql.reducer.instances": "100"}                # meant to share the work among many machines; it turned out to change nothing
FORCE = lambda n: {"odps.stage.reducer.num": str(n)}        # the setting that is obeyed


def size(cloud, table):
    """What a table weighs when it is read whole, in GB. Asking is free."""
    return round(cloud.price(f"select * from {table}")[0], 4)


def outline(cloud, table):
    """A landed log in a few sums per day: equal sums, equal rows."""
    sql = f"select dt, count(*) as n, {', '.join(f'sum({c}) as {c}s' for c in ('uid', 'ts', 'cate', 'brand'))}, sum(case when kind = 'pv' then 1 else 0 end) as pv from {table} group by dt"
    return sorted(cloud.run(f"概括 {table}", sql, rows=True)["rows"])


def rearranged(sql, log, pairs):
    """The statement that fills two tables, with other endings: how the rows are handed to the machines and sorted there."""
    for old_ending, new in (("distribute by dt\nsort by uid, cate, brand, ts", log), ("distribute by dt, act\nsort by uid, cate", pairs)):
        if sql.count(old_ending) != 1:
            raise ValueError(old_ending)
        sql = sql.replace(old_ending, new)
    return sql


def tune(cloud, job, path, say=print):
    step = Steps(cloud, path, say)

    def run(name, sql, hints=None, **more):
        """One statement, timed, with the sizes of the tables that it wrote."""
        def work():
            r = cloud.run(name, sql, **(hints or {}))
            r |= dict(stages=stages(r.get("text")), sizes={t: size(cloud, t) for t in more.get("weigh", ())})
            uneven = max((s["most_rows"]/s["average_rows"] for s in r["stages"].values() if s.get("average_rows", 0) > 1e5), default=1.)
            say(f"  {name:32}{r['waited']:7.0f} 秒  计费扫描 {r['billed']:7.2f} GB  最忙的机器是平均的 {uneven:.1f} 倍"
                +(f"  写出 {'、'.join(f'{g:.2f}' for g in r['sizes'].values())} GB" if r["sizes"] else ""), flush=True)
            return r
        return step(name, work)

    say("一、原始日志只读一遍，写出两张表", flush=True)
    once = Job(job.sources, suffix="_once", own_log=True)
    step("建表", lambda: (compare.tables(cloud, everything=False), create(cloud, "_once", own_log=True, tables=(LOG, PAIRS))), keep=False)
    step("大小", lambda: {t: size(cloud, t) for t in (LOG, PAIRS)})
    for name, hints in dict(once={}, once_own=OWN).items():
        run(name, once.fill(text_of(f"{LOG}_and_{PAIRS}", "sql_once")), hints, weigh=(f"{LOG}_once", f"{PAIRS}_once"))
    step("两张表和分开写的一样", lambda: dict(log=outline(cloud, LOG) == outline(cloud, f"{LOG}_once"), pairs=differences(cloud, PAIRS, f"{PAIRS}_once", PAIRS)))

    say("\n二、落地的日志按什么顺序写", flush=True)
    for name, (order, hints) in LAYOUTS.items():
        table = f"try_log_{name}"
        step(f"建表 {table}", lambda table=table: create(cloud, tables=(LOG,), name=lambda t: table), keep=False)
        run(name, re.sub(r"\bdistribute by .*$", order, job.fill(text_of(LOG)), flags=re.S).replace(LOG, table), hints, weigh=(table,))

    say("\n三、热门类目", flush=True)
    for more, extra in {"": {}, "_100": MANY}.items():
        for way, ((table, sql, hints),) in compare.ways(job)["skew"].items():
            run(f"{way}{more}", sql, hints | extra)
    step("三种写法一样", lambda: [differences(cloud, "cmp_people_plain", f"cmp_people_{way}", columns=list(compare.SMALL["cmp_people_plain"])) for way in ("switch", "two_steps")])

    say("\n四、每张报表都直接从原始日志算", flush=True)
    run("ads_tb_segment", job.fill(text_of("ads_tb_segment")))
    for name, sql, hints in compare.ways(job)["merge"]["direct"]:
        run(name, sql, hints)
    step("报表一样", lambda: {t: differences(cloud, old(t), t, t) for t in REPORTS})

    say("\n五、重复的行", flush=True)
    step("重复的行", lambda: look.look(cloud, path.parent/"look.json", say), keep=False)

    say("\n六、让每台机器分到一样多的活", flush=True)
    both = once.fill(text_of(f"{LOG}_and_{PAIRS}", "sql_once"))
    weigh = (f"{LOG}_once", f"{PAIRS}_once")
    run("once_no_order", rearranged(both, "", ""), OWN, weigh=weigh)
    run("once_even", rearranged(both, "distribute by dt, uid\nsort by dt, uid, cate, brand, ts", "distribute by dt, act, uid\nsort by dt, act, uid, cate"), OWN, weigh=weigh)
    step("换了写法也一样", lambda: dict(log=outline(cloud, LOG) == outline(cloud, f"{LOG}_once"), pairs=differences(cloud, PAIRS, f"{PAIRS}_once", PAIRS)))
    for table in ("dws_tb_user_day", "ads_tb_funnel"):
        for name, hints in ((f"{table} auto", {}), (f"{table} 10", FORCE(10))):
            run(name, job.fill(text_of(table)), hints)
    for way, ((table, sql, hints),) in compare.ways(job)["skew"].items():
        run(f"{way}_forced_100", sql, hints | FORCE(100))

    if not step.out["errors"]:                              # whole copies of the log would go on costing room
        for table in (f"{LOG}_once", f"{PAIRS}_once", *(f"try_log_{name}" for name in LAYOUTS)):
            step(f"删掉 {table}", lambda table=table: cloud.run(f"删掉 {table}", f"drop table if exists {table}"), keep=False)
    step.save()
    return step.out


if __name__ == "__main__":
    cloud = Cloud()
    try:
        out = tune(cloud, Job(sources()), HOME/"runs"/"tune.json")
    except OverLimit as error:
        raise SystemExit(print(error))
    print(f"\n一共用掉 {cloud.billed:.1f} GB 计费扫描量，免费额度大约够 1,100 GB。{f'有 {len(out['errors'])} 步没跑成，原因已经写进记录' if out['errors'] else '每一步都跑成了'}")
