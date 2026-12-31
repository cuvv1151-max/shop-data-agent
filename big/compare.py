"""Comparisons on MaxCompute. In each of three rounds every statement runs once; a comparison adds up the statements that belong to each way of writing.
All ways must give the same rows.

    python -m big.compare                 # big/runs/compare.json; goes on where it stopped

day       one day of a category report: from the raw table without partitions, or from the partition of that day
merge     the five reports: each straight from the raw log, or one pass over the raw log and shared daily tables from there on
again     a new day arrives: all days once more from the landed log, or only what the new day changes
write     that one pass: the rows handed to the machines by day, or by day and user
machines  two steps with few gigabytes but many rows: on the machines that MaxCompute gives, or on more
skew      people per category: count(distinct) on the machines that it gives, and on 100; on 100 also with its switch against skew, and in two steps
"""
import json
import sys

from . import HOME
from .build import EPOCH, LAST, MANY_DAYS, ONCE, OWN, REPORTS, TEXT, WHOLE, WORK, Job, arranged, build, create, daily, differences, from_raw, old, sources, straight, text_of
from .cloud import Cloud, OverLimit, broken, stages
from .steps import write

ROUNDS = 3
LOG, PAIRS = "ods_tb_behavior", "dws_tb_user_cate_day"
BY_DAY = ("distribute by dt\nsort by uid, cate, brand, ts", "distribute by dt, act\nsort by uid, cate")
EVEN, HUNDRED = {"odps.sql.groupby.skewindata": "true"}, {"odps.stage.reducer.num": "100"}
FEW = [t for t in MANY_DAYS if t != PAIRS]                                  # the steps that ask for more machines
LANDED = f"{PAIRS} from the landed log"
PEOPLE = {"cmp_people_plain": ("plain", {}), "cmp_people_plain_100": ("plain", HUNDRED), "cmp_people_switch_100": ("plain", HUNDRED | EVEN),
          "cmp_people_two_steps_100": ("two_steps", HUNDRED)}
SMALL = dict.fromkeys(("cmp_day_from_raw", "cmp_day_from_partition"), dict(category=TEXT, pv=WHOLE, users=WHOLE)) | dict.fromkeys(PEOPLE, dict(category=TEXT, users=WHOLE, buy_users=WHOLE))
WAYS = {
    "day": {"raw": ["cmp_day_from_raw"], "partition": ["cmp_day_from_partition"]},
    "merge": {"direct": [old(t) for t in REPORTS], "shared": [ONCE, "ods_tb_impression", *(t for t in WORK if t != PAIRS)]},
    "again": {"all": [LANDED, *(t for t in WORK if t != PAIRS)], "new_day": [f"{t}_day" for t in WORK]},
    "write": {"by_day": ["by_day"], "by_day_and_user": [ONCE]},
    "machines": {"given": [f"{t} as given" for t in FEW], "more": FEW},
    "skew": {name.removeprefix("cmp_people_"): [name] for name in PEOPLE},
}


def people(job, way, table):
    """How many people came to each category and how many bought there, over all days."""
    return job.fill(text_of(f"people_{way}", "sql_compare")).replace(f"cmp_people_{way}", table)


def one_day(job, name):
    """The report on 6 May."""
    noon = lambda day: str((day-EPOCH).days*86400-28800)                    # midnight in Beijing as a time stamp
    return job.fill(text_of(name.removeprefix("cmp_"), "sql_compare").replace("{may_6}", noon(LAST.replace(day=6))).replace("{may_7}", noon(LAST.replace(day=7))))


def direct(job):
    return [(old(t), job.fill(text_of(t, "sql_before")), {}) for t in REPORTS]


def blocks(job):
    """{block: [(name, sql, hints)]}, all that one round runs. A block belongs together; which one comes first changes from round to round."""
    copy, new_day = Job(job.sources, suffix="_try", own_log=True), Job(job.sources, first=LAST, suffix="_day")
    return {
        "一天的报表": [(name, one_day(job, name), {}) for name in ("cmp_day_from_raw", "cmp_day_from_partition")],
        "每张直接算": direct(job),
        "共用汇总表": from_raw(job),
        "按天写入": [("by_day", arranged(copy.fill(text_of(ONCE, "sql_once")), *BY_DAY), OWN)],
        "机器照给": [(f"{t} as given", job.fill(text_of(t)), {}) for t in FEW],
        "热门类目": [(name, people(job, way, name), hints) for name, (way, hints) in PEOPLE.items()],
        "从落地重算": [(LANDED, sql, hints) for _, sql, hints in daily(job, [PAIRS])],
        "只算新一天": [(f"{t}_day", sql, hints) for t, sql, hints in daily(new_day, WORK)],
    }


def tables(cloud, everything=True):
    """The tables that the comparisons write to, still empty; or only those that are not part of the pipeline."""
    if everything:
        create(cloud)
        create(cloud, "_day")
        create(cloud, "_try", own_log=True, tables=(LOG, PAIRS))
    create(cloud, tables=REPORTS, name=old)
    for table, columns in SMALL.items():
        cloud.run(f"建表 {table}", f"create table if not exists {table} ({', '.join(f'{c} {t}' for c, t in columns.items())}) lifecycle 30")


def prepare(cloud, job, say=print):
    """Before anything counts: every statement has to compile, all tables are filled once, and a copy has seen every day but the last."""
    tables(cloud)
    say("先检查每条 SQL 能不能编译，不花钱", flush=True)
    wrong = {}
    for name, sql, hints in (it for its in blocks(job).values() for it in its):
        try:
            cloud.price(sql, **hints)
        except Exception as error:
            if broken(error):
                raise
            wrong[name] = cloud.explain(error)
    if wrong:
        raise ValueError(f"没有通过编译：{wrong}")
    say("热身，不算成绩：整条流水线跑一遍，再算好前 21 天", flush=True)
    return build(cloud, from_raw(job), say)+build(cloud, daily(Job(job.sources, last=LAST.replace(day=LAST.day-1), suffix="_day"), WORK), say)


def same(cloud):
    """Whether the ways gave the same rows."""
    out = {f"{a} = {b}": differences(cloud, a, b, t) for t in REPORTS for a, b in ((old(t), t), (f"{t}_day", t))}
    out |= {f"{t}_try = {t}": differences(cloud, f"{t}_try", t, t) for t in (LOG, PAIRS)}
    for a, *others in (("cmp_day_from_raw", "cmp_day_from_partition"), PEOPLE):
        out |= {f"{b} = {a}": differences(cloud, b, a, columns=list(SMALL[a])) for b in others}
    return out


def compare(cloud, job, path, say=print):
    path.parent.mkdir(parents=True, exist_ok=True)
    out = json.loads(path.read_text(encoding="utf-8")) if path.exists() else dict(runs=[])
    out["errors"] = {}

    def save():
        out["billed"] = cloud.billed
        write(path, out)
    if "prepared" not in out:
        out["prepared"] = prepare(cloud, job, say)
        save()
    if "straight" not in out:       # what each report would read if it had good SQL but shared nothing; only priced
        out["straight"] = {t: dict(zip(("gb", "complexity"), cloud.price(straight(job, t)))) for t in REPORTS}
        save()
    todo, done, had = blocks(job), {(r["round"], r["name"]) for r in out["runs"]}, len(out["runs"])
    names = list(todo)
    for turn in range(ROUNDS):
        say(f"\n第 {turn+1} 遍", flush=True)
        first = turn*len(names)//ROUNDS
        for block in names[first:]+names[:first]:
            for name, sql, hints in todo[block]:
                if (turn, name) in done:
                    continue
                try:
                    r = cloud.run(name, sql, **hints)
                except Exception as error:
                    if broken(error) or isinstance(error, OverLimit):
                        raise
                    out["errors"][name] = cloud.explain(error)
                    say(f"  {name}：没跑成，{out['errors'][name][:200]}", flush=True)
                    continue
                out["runs"].append(dict(round=turn, **r, stages=stages(r.get("text"))))
                save()
            part = [r for r in out["runs"] if r["round"] == turn and r["name"] in {name for name, _, _ in todo[block]}]
            say(f"  {block}{sum(r['waited'] for r in part):8.0f} 秒  计费扫描 {sum(r['billed'] for r in part):7.2f} GB", flush=True)
    if "same" not in out or len(out["runs"]) > had:
        say("\n各种写法的结果逐行比对", flush=True)
        out["same"] = same(cloud)
        save()
    if not out["errors"]:
        for table in (f"{LOG}_try", f"{PAIRS}_try"):                        # a whole copy of the log would go on costing room
            cloud.run(f"删掉 {table}", f"drop table if exists {table}")
    save()
    return out


if __name__ == "__main__":
    cloud = Cloud()
    out = compare(cloud, Job(sources()), HOME/"runs"/"compare.json")
    wrong = [k for k, d in out["same"].items() if d["different"]]
    print(f"累计 {cloud.billed:.0f} GB 计费扫描量；{'各种写法的结果逐行一致' if not wrong else '结果不一致：'+'、'.join(wrong)}")
    sys.exit(0)
