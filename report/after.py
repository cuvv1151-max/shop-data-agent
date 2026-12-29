"""What was only looked at once the test was over: which part of the wrong answers was wrong, and what the check before handing in changed.

    python -m report.after          # results/after.json
"""
import collections
import json

from eval.score import judge, questions, records
from shop import ROOT
from shop.agent import FULL, Agent


def reason(q, a):
    """The first part of a wrong answer that fails."""
    if a["status"] != q["status"]:
        return "没有的数据也答了" if q["status"] == "not_found" else "有答案却说查不到" if a["status"] == "not_found" else "没有交出答案"
    parts = judge(q, a)["parts"]
    if parts.get("value") is False:
        return "结果不对"
    if parts.get("causes") is False:
        return "漏了原因" if set(q["causes"].get("need", []))-set(a["causes"]) or q["causes"].get("any") else "多写了原因"
    return "表不对"


def handed_in(events, read):
    """Every answer that the model handed in for one question, the last one is what counts."""
    return [read(call["arguments"]) for e in events if e["kind"] == "model" for call in e["calls"] if call["name"] == "final_answer"]


def main(folder=ROOT/"runs"/"test", out=ROOT/"results"/"after.json"):
    asked, told = {q["id"]: q for q in questions("test")}, {}
    read = lambda arguments: Agent.look(Reader(), arguments, [])[0]
    for arm, rows in records(folder).items():
        right = lambda r, a: judge(asked[r["id"]], a)["right"]
        wrong, tries = [r for r in rows if not right(r, r["answer"])], [handed_in(r["events"], read) for r in rows]
        told[arm] = dict(wrong=len(wrong), reasons=dict(collections.Counter(reason(asked[r["id"]], r["answer"]) for r in wrong).most_common()),
                         sent_back=sum(len(t) > 1 for t in tries), right_at_first=sum(bool(t) and right(r, t[0]) for r, t in zip(rows, tries)), right_in_the_end=len(rows)-len(wrong))
    out.write_text(json.dumps(told, ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    return told


class Reader:
    """Just enough of an agent to read an answer as the program did."""
    way = FULL

    class tools:
        class queries:
            columns = {}


if __name__ == "__main__":
    for arm, o in main().items():
        print(arm, o)
