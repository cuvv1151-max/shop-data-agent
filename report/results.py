"""The numbers of a test and the verdict on its criteria, from the logs.

    python -m report.results                  # runs/test and the five criteria of plan.md: results/test.json
    python -m report.results taobao_test      # runs/taobao_test and the fifth criterion of big/plan.md: results/taobao_test.json
"""
import json
import sys
from pathlib import Path

from eval import lock
from eval.score import KINDS, compare, questions, records, summary
from shop import ROOT

TESTS = dict(                                # the ways that were compared, which with which, and the locks that have to hold
    test=dict(arms=("schema", "first", "final"), pairs=(("schema", "final"), ("schema", "first"), ("first", "final")),
              by_kind=(("schema", "final"), ("first", "final")), locks=("questions", "program")),
    taobao_test=dict(arms=("schema", "final"), pairs=(("schema", "final"),), by_kind=(("schema", "final"),), locks=("taobao_questions", "taobao_program")))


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


def second_verdict(arms, gain):
    """The fifth criterion of big/plan.md: what the agent makes of another business, its program unchanged."""
    return [dict(name="答对", passed=arms["final"]["right"] >= .75, right=round(arms["final"]["right"], 4), more_than_schema=round(gain["difference"], 4),
                 interval=[round(x, 4) for x in gain["interval"]])]


def main(folder=None, out=None, name="test"):
    test, asked = TESTS[name], {q["id"]: q for q in questions(name)}
    runs = records(folder := Path(folder or ROOT/"runs"/name))
    for arm in test["arms"]:
        if len(runs.get(arm, [])) != 3*len(asked):
            raise SystemExit(f"{arm} 只有 {len(runs.get(arm, []))} 条记录，应该是 {3*len(asked)} 条")
    read = lambda file: json.loads((ROOT/"results"/file).read_text(encoding="utf-8"))
    arms = {arm: summary(rows, asked) for arm, rows in runs.items()}
    pairs = {f"{b}-{a}": compare(runs[a], runs[b], asked) for a, b in test["pairs"]}
    kinds = {k: {f"{b}-{a}": compare([r for r in runs[a] if asked[r["id"]]["kind"] == k], [r for r in runs[b] if asked[r["id"]]["kind"] == k], asked)
                 for a, b in test["by_kind"]} for k in KINDS}
    criteria = verdicts(arms, pairs["final-schema"], read("merge.json"), read("alarms.json")) if name == "test" else second_verdict(arms, pairs["final-schema"])
    result = dict(about=json.loads((folder/"about.json").read_text(encoding="utf-8")), locks_hold=not any(lock.changed(part) for part in test["locks"]),
                  arms=arms, differences=pairs, differences_by_kind=kinds, criteria=criteria)
    Path(out or ROOT/"results"/f"{name}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    for c in result["criteria"]:
        print("达到  " if c["passed"] else "没达到", c["name"], {k: v for k, v in c.items() if k not in ("name", "passed")})
    return result


if __name__ == "__main__":
    main(name=sys.argv[1] if sys.argv[1:] else "test")
