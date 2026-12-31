"""Four comparisons on MaxCompute. Every way of writing runs three times, taking turns, and all of them must give the same rows.

    python -m big.compare                 # big/runs/compare.json; goes on where it stopped

day     one day of a category report: from the raw table without partitions, or from the partition of that day
merge   the five reports: each straight from the raw log, or all through shared daily tables
skew    users per category: count(distinct), the same with MaxCompute's switch against skew, or two steps
again   a new day arrives: all days once more, or only what the new day changes
"""
import json
import sys

from . import HOME
from .build import EPOCH, LANDING, LAST, REPORTS, TEXT, WHOLE, WORK, Job, build, create, differences, old, sources, straight, text_of
from .cloud import Cloud, stages

ROUNDS = 3
EVEN = {"odps.sql.groupby.skewindata": "true"}
SMALL = {"cmp_day_from_raw": dict(category=TEXT, pv=WHOLE, users=WHOLE), "cmp_day_from_partition": dict(category=TEXT, pv=WHOLE, users=WHOLE)} | dict.fromkeys(
    ("cmp_people_plain", "cmp_people_switch", "cmp_people_two_steps"), dict(category=TEXT, users=WHOLE, buy_users=WHOLE))


def ways(job):
    """{comparison: {way: [(name, sql, hints)]}}"""
    noon = lambda day: str((day-EPOCH).days*86400-28800)                    # midnight in Beijing as a time stamp
    may = {"may_6": noon(LAST.replace(day=6)), "may_7": noon(LAST.replace(day=7))}

    def small(name, table=None, **hints):
        sql = text_of(name, "sql_compare")
        for word, value in may.items():
            sql = sql.replace("{"+word+"}", value)
        return [(table or f"cmp_{name}", job.fill(sql).replace(f"cmp_{name}", table or f"cmp_{name}"), hints)]
    new_day = Job(job.sources, first=LAST, suffix="_day")
    return {
        "day": {"raw": small("day_from_raw"), "partition": small("day_from_partition")},
        "merge": {"direct": [(old(t), job.fill(text_of(t, "sql_before")), {}) for t in REPORTS],
                  "shared": [(t, job.fill(text_of(t)), {}) for t in (*LANDING, *WORK)]},
        "skew": {"plain": small("people_plain"), "switch": small("people_plain", "cmp_people_switch", **EVEN), "two_steps": small("people_two_steps")},
        "again": {"all": [(t, job.fill(text_of(t)), {}) for t in WORK], "new_day": [(f"{t}_day", new_day.fill(text_of(t)), {}) for t in WORK]},
    }


def tables(cloud, everything=True):
    """The tables that the comparisons write to, still empty; or only those that are not part of the pipeline."""
    if everything:
        create(cloud)
        create(cloud, "_day")
    create(cloud, tables=REPORTS, name=old)
    for table, columns in SMALL.items():
        cloud.run(f"建表 {table}", f"create table if not exists {table} ({', '.join(f'{c} {t}' for c, t in columns.items())}) lifecycle 30")


def prepare(cloud, job, say=print):
    """Lands the logs and fills the copy that has seen every day but the last."""
    tables(cloud)
    say("先把日志按天落地，再算好前 21 天：")
    return build(cloud, job, LANDING, say=say)+build(cloud, Job(job.sources, last=LAST.replace(day=LAST.day-1), suffix="_day"), WORK, say=say)


def same(cloud):
    """Whether the ways gave the same rows."""
    pairs = [(old(t), t, t) for t in REPORTS]+[(f"{t}_day", t, t) for t in REPORTS]
    out = {f"{a} = {b}": differences(cloud, a, b, t) for a, b, t in pairs}
    for a, b in (("cmp_day_from_raw", "cmp_day_from_partition"), ("cmp_people_plain", "cmp_people_switch"), ("cmp_people_plain", "cmp_people_two_steps")):
        out[f"{a} = {b}"] = differences(cloud, a, b, columns=list(SMALL[a]))
    return out


def compare(cloud, job, path, say=print):
    path.parent.mkdir(parents=True, exist_ok=True)
    out = json.loads(path.read_text(encoding="utf-8")) if path.exists() else dict(runs=[])
    save = lambda: path.write_text(json.dumps(out, ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    if "prepared" not in out:
        out["prepared"] = prepare(cloud, job, say)
        save()
    todo = ways(job)
    if "straight" not in out:       # what each report would read if it had good SQL but shared nothing; only priced
        out["straight"] = {t: dict(zip(("gb", "complexity"), cloud.price(straight(job, t)))) for t in REPORTS}
        save()
    done = {(r["comparison"], r["way"], r["round"], r["name"]) for r in out["runs"]}
    for turn in range(ROUNDS):
        for comparison, its in todo.items():
            names = list(its)
            for way in names[turn % len(names):]+names[:turn % len(names)]:
                for name, sql, hints in its[way]:
                    if (comparison, way, turn, name) in done:
                        continue
                    r = cloud.run(name, sql, **hints)
                    out["runs"].append(dict(comparison=comparison, way=way, round=turn, **r, stages=stages(r.get("text"))))
                    save()
                part = [r for r in out["runs"] if (r["comparison"], r["way"], r["round"]) == (comparison, way, turn)]
                say(f"第 {turn+1} 遍 {comparison:6}{way:10}{sum(r['waited'] for r in part):7.0f} 秒  计费扫描 {sum(r['billed'] for r in part):8.2f} GB", flush=True)
    out["same"] = same(cloud)
    out["billed"] = cloud.billed
    save()
    return out


if __name__ == "__main__":
    cloud = Cloud()
    out = compare(cloud, Job(sources()), HOME/"runs"/"compare.json")
    wrong = [k for k, d in out["same"].items() if d["different"]]
    print(f"累计 {cloud.billed:.0f} GB 计费扫描量；{'各种写法的结果逐行一致' if not wrong else '结果不一致：'+'、'.join(wrong)}")
    sys.exit(0)
