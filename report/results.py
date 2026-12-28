"""The numbers of the test and the verdict on every criterion, from the logs in runs/test.

    python -m report.results          # results/test.json
"""
import json
import sys
from pathlib import Path

from eval import lock
from eval.score import KINDS, compare, questions, records, summary
from shop import ROOT


def verdicts(arms, gain, merge, alarms):
    """The five criteria of plan.md, with the numbers that decide them."""
    final, share = arms["final"], lambda x: round(x, 4)
    broken, changes = alarms["faults"], alarms["sql_changes"]
    different = sum(t["only_before"]+t["only_after"] for t in merge["tables"].values())
    quiet = sum(alarms["alarms_on_clean_data"].values())+sum(c["marked"] for c in alarms["harmless_changes"])
    missed = sum(not b["found"] for b in broken)+sum(len(c["missed"]) for c in changes)+sum(not s["found"] for s in alarms["sentences"])
    return [
        dict(name="答对", passed=final["right"] >= .8 and gain["difference"] >= .2 and gain["interval"][0] > 0,
             right=share(final["right"]), more_than_schema=share(gain["difference"]), interval=[share(x) for x in gain["interval"]]),
        dict(name="依据", passed=final["sourced"] >= .9, sourced=share(final["sourced"])),
        dict(name="查不到", passed=final["refused_rightly"] >= .9, refused=share(final["refused_rightly"])),
        dict(name="报警", passed=missed == quiet == 0, missed=missed, false_alarms=quiet),
        dict(name="合并", passed=different == 0 and len(merge["tables"]) == 8, different_rows=different)]


def main(folder=ROOT/"runs"/"test", out=ROOT/"results"/"test.json"):
    asked, runs = {q["id"]: q for q in questions("test")}, records(folder)
    for arm in ("schema", "first", "final"):
        if len(runs.get(arm, [])) != 240:
            raise SystemExit(f"{arm} 只有 {len(runs.get(arm, []))} 条记录，应该是 240 条")
    read = lambda name: json.loads((ROOT/"results"/name).read_text(encoding="utf-8"))
    arms = {arm: summary(rows, asked) for arm, rows in runs.items()}
    pairs = {f"{b}-{a}": compare(runs[a], runs[b], asked) for a, b in (("schema", "final"), ("schema", "first"), ("first", "final"))}
    kinds = {k: {f"{b}-{a}": compare([r for r in runs[a] if asked[r["id"]]["kind"] == k], [r for r in runs[b] if asked[r["id"]]["kind"] == k], asked)
                 for a, b in (("schema", "final"), ("first", "final"))} for k in KINDS}
    result = dict(about=json.loads((Path(folder)/"about.json").read_text(encoding="utf-8")), locks_hold=not lock.changed("questions")+lock.changed("program"),
                  arms=arms, differences=pairs, differences_by_kind=kinds, criteria=verdicts(arms, pairs["final-schema"], read("merge.json"), read("alarms.json")))
    Path(out).write_text(json.dumps(result, ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    for c in result["criteria"]:
        print("达到  " if c["passed"] else "没达到", c["name"], {k: v for k, v in c.items() if k not in ("name", "passed")})
    return result


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
