"""Models that need no key: one that reads its lines from a list, and one that knows the answers and only has to use the tools."""
import hashlib
import json
import random

from shop.model import Reply


def calls(tag, *wanted):
    return Reply("", [(f"{tag}-{k}", name, json.dumps(arguments, ensure_ascii=False)) for k, (name, arguments) in enumerate(wanted)], (1000, 50), .0005, .01)


def answer(**given):
    return "final_answer", dict(dict(status="answered", value="", answer="……", evidence=[]), **given)


class Scripted:
    """Says its lines one after the other: a text, or a list of tool calls."""
    name = "scripted"

    def __init__(self, *lines):
        self.lines, self.seen = list(lines), []

    def chat(self, messages, tools, seed=0):
        self.seen.append((messages, [t["function"]["name"] for t in tools]))
        line = self.lines.pop(0)
        return Reply(line, []) if isinstance(line, str) else calls(len(self.seen), *line)


class Clerk:
    """Looks the question up in the documents, runs the query behind the answer and hands it in. `errs` is the share of questions
    where it gives a wrong answer."""
    name = "clerk"

    def __init__(self, questions, errs=0.):
        self.questions, self.errs = {q["question"]: q for q in questions}, errs

    def chat(self, messages, tools, seed=0):
        q, turn = self.questions[messages[1]["content"]], sum(m["role"] == "assistant" for m in messages)
        names = [t["function"]["name"] for t in tools]
        steps = [[("search_docs", dict(query=q["question"]))]] if "search_docs" in names else []
        if q["value"] and q["value"].get("sql"):
            steps.append([("run_sql", dict(sql=q["value"]["sql"]))])
        if turn < len(steps):
            return calls(turn, *steps[turn])
        found = [e["id"] for m in messages if m["role"] == "tool" for e in json.loads(m["content"]).get("entries", [])] if turn else []
        wrong = random.Random(hashlib.sha256(f"{q['id']} {seed}".encode()).digest()).random() < self.errs
        return calls(turn, answer(**(dict(status="not_found") if wrong else self.gold(q)), evidence=[d for d in q["docs"] if d in found] or found[:1]))

    @staticmethod
    def gold(q):
        value, causes = q["value"] or {}, q["causes"] or {}
        example = {"^\\D*0?7\\D*(00\\D*)*$": "7:00", "金额.{0,4}(大|高|多)": "金额最大的那一种"}
        return dict(status=q["status"], value=str(value["gold"]) if "gold" in value else example.get(*value["accepted"][:1]*2) if value else "",
                    causes=causes.get("need") or causes.get("any", [])[:1], tables=q["tables"] or [])
