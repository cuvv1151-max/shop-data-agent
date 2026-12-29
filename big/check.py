"""Whether MaxCompute accepts every query of the pipeline and the comparisons, and how much each would read. Nothing runs but the creation of empty
tables, so this is free.

    python -m big.check                  # big/runs/check.json
"""
import json

from . import HOME, compare, reports
from .build import REPORTS, Job, sources, straight
from .cloud import Cloud, complexity


def check(cloud, job, path, say=print):
    compare.tables(cloud)
    todo = {f"{comparison}/{way}/{name}": (sql, hints) for comparison, its in compare.ways(job).items() for way, steps in its.items() for name, sql, hints in steps}
    todo |= {f"straight/{t}": (straight(job, t), {}) for t in REPORTS} | {f"fetch/{t}": (reports.statement(t), {}) for t in REPORTS}
    out, failed = {}, 0
    for name, (sql, hints) in todo.items():
        try:
            gb, weight = cloud.price(sql, **hints)
            out[name] = dict(gb=round(gb, 4), complexity=weight, expected=complexity(sql))
        except Exception as error:
            out[name] = dict(error=cloud.explain(error), sql=sql)
            failed += 1
            say(f"{name}：{out[name]['error'][:200]}", flush=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    return len(out), failed


if __name__ == "__main__":
    try:
        given = sources()
    except Exception:
        raise SystemExit(print("第一次摸底还没有读到四张表，先不检查 SQL。照常上传记录就行"))
    n, failed = check(Cloud(), Job(given), HOME/"runs"/"check.json")
    print(f"检查了 {n} 条 SQL，{'全部能编译' if not failed else f'{failed} 条要改，原因已经写进记录，照常上传就行'}")
