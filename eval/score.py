"""Is an answer right? By rules that were written down before the first run; no model has a say in it.

    python -m eval.score runs/dev1        # the table for every way of setting up the agent in that folder
"""
import collections
import json
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORDER = ["schema", "first", "final"]
KINDS = ["算指标", "查规则", "报表对不上", "变化找原因", "排查数据", "没有答案"]


def questions(name):
    return [json.loads(line) for line in (HERE/f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]


# ---------------------------------------------------------------- one answer

def number(text):
    """The number in a text if there is exactly one, 95% as 0.95."""
    found = re.findall(r"-?\d[\d,]*(?:\.\d+)?\s*%?", text.replace("，", ",").replace("−", "-"))
    if len(found) != 1:
        return None
    x = float(found[0].rstrip("% ").replace(",", ""))
    return x/100 if found[0].endswith("%") else x


def close(how, given, gold):
    """Counts have to be exact. Money may be off by 0.01 % or one real, an average by 0.1 % or half a hundredth, a rate by 2 % of
    itself but no more than 0.0005; a rate may be written as 95 instead of 0.95."""
    if how == "count":
        return given == gold
    if how == "money":
        return abs(given-gold) <= max(1, 1e-4*abs(gold))
    if how == "average":
        return abs(given-gold) <= max(.005, 1e-3*abs(gold))
    room = min(5e-4, .02*abs(gold))
    return min(abs(given-gold), abs(given/100-gold)) <= room+1e-12


def yes_or_no(text):
    text = text.strip("“”\"'。.，, ")
    if re.match(r"否|不|没|无|no\b|false\b", text, re.I):
        return "否"
    return "是" if re.match(r"是|对|有|能|会|可以|算|包含|含|yes\b|true\b", text, re.I) else None


def right_value(gold, text):
    text, how = str(text).strip(), gold["type"]
    if how == "yesno":
        return yes_or_no(text) == gold["gold"]
    if how == "date":
        found = re.findall(r"(\d{4})\D{1,3}(\d{1,2})\D{1,3}(\d{1,2})", text)
        return len(found) == 1 and "{}-{:02}-{:02}".format(found[0][0], int(found[0][1]), int(found[0][2])) == gold["gold"]
    if how == "words":
        return any(re.search(p, text) for p in gold["accepted"]) and not (gold["refused"] and re.search(gold["refused"], text))
    given = number(text)
    return given is not None and close(how, abs(given) if gold.get("sign") == "any" else given, gold["gold"])


def right_causes(gold, given):
    given = set(given)
    if "any" in gold:
        return bool(given & set(gold["any"])) and given <= set(gold["any"]) | set(gold["also"])
    return set(gold["need"]) <= given <= set(gold["need"]) | set(gold["also"])


def right_tables(gold, given):
    given = {str(t).strip() for t in given}
    if all(t.startswith("ads_") for t in gold):         # which reports: tables in between may be named too
        given = {t for t in given if t.startswith("ads_")}
    return given == set(gold)


def judge(question, answer):
    """What of an answer is right. Only what the question asks for counts."""
    parts = dict(status=answer["status"] == question["status"])
    if question["status"] == "answered":
        for part, right, given in (("value", right_value, answer["value"]), ("causes", right_causes, answer["causes"]),
                                   ("tables", right_tables, answer["tables"])):
            if question[part] is not None:
                parts[part] = right(question[part], given)
    return dict(right=all(parts.values()), parts=parts, sourced=bool(set(answer["evidence"]) & set(question["docs"])))


# ---------------------------------------------------------------- a run

def records(folder):
    """{arm: [records]} of a run, every question and repeat once."""
    out = {}
    for path in sorted(Path(folder).glob("*.jsonl"), key=lambda p: ORDER.index(p.stem) if p.stem in ORDER else 9):
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.endswith("}")]
        out[path.stem] = list({(r["id"], r["repeat"]): r for r in rows}.values())
    return out


def by_question(rows, asked):
    """{question: share of its repeats that are right}"""
    out = collections.defaultdict(list)
    for r in rows:
        out[r["id"]].append(judge(asked[r["id"]], r["answer"])["right"])
    return {k: sum(v)/len(v) for k, v in out.items()}


def interval(differences, times=10000, seed=20261229):
    """95 % interval of a mean by drawing the questions anew."""
    rng, n = random.Random(seed), len(differences)
    means = sorted(sum(rng.choices(differences, k=n))/n for _ in range(times))
    return means[int(.025*times)], means[int(.975*times)-1]


def summary(rows, asked):
    judged = [(asked[r["id"]], r, judge(asked[r["id"]], r["answer"])) for r in rows]
    mean = lambda values: sum(values)/len(values) if values else None
    right = [r for q, r, j in judged if j["right"]]
    shares = by_question(rows, asked)
    return dict(
        questions=len(shares), answers=len(rows), right=mean([j["right"] for _, _, j in judged]),
        by_kind={k: mean([j["right"] for q, _, j in judged if q["kind"] == k]) for k in KINDS},
        sourced=mean([j["sourced"] for _, _, j in judged if j["right"]]),
        refused_rightly=mean([j["right"] for q, _, j in judged if q["status"] == "not_found"]),
        refused_wrongly=mean([r["answer"]["status"] == "not_found" for q, r, _ in judged if q["status"] == "answered"]),
        same_every_time=mean([v in (0, 1) for v in shares.values()]),
        calls=mean([sum(e["kind"] == "model" for e in r["events"]) for r in rows]), seconds=mean([r["seconds"] for r in rows]),
        tokens=mean([sum(sum(e["tokens"]) for e in r["events"] if e["kind"] == "model") for r in rows]),
        yuan=sum(r["yuan"] for r in rows), right_answers=len(right))


def compare(rows_a, rows_b, asked):
    """How much more often b is right than a, on the questions both have, with its interval."""
    a, b = by_question(rows_a, asked), by_question(rows_b, asked)
    differences = [b[k]-a[k] for k in sorted(a.keys() & b.keys())]
    return dict(difference=sum(differences)/len(differences), interval=interval(differences), questions=len(differences))


def table(folder, asked):
    runs = records(folder)
    lines, percent = [], lambda x: "    —" if x is None else f"{x:5.0%}"
    lines.append("".ljust(14)+"".join(f"{arm:>10}" for arm in runs))
    results = {arm: summary(rows, asked) for arm, rows in runs.items()}
    put = lambda title, get: lines.append(title.ljust(14-sum(ord(c) > 255 for c in title))+"".join(f"{get(s):>10}" for s in results.values()))
    put("答对", lambda s: percent(s["right"]))
    for kind in KINDS:
        put("  "+kind, lambda s: percent(s["by_kind"][kind]))
    put("依据正确", lambda s: percent(s["sourced"]))
    put("误答查不到", lambda s: percent(s["refused_wrongly"]))
    put("每题步数", lambda s: f"{s['calls']:.1f}")
    put("每题秒数", lambda s: f"{s['seconds']:.0f}")
    put("花费（元）", lambda s: f"{s['yuan']:.2f}")
    return "\n".join(lines), results


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    asked = {q["id"]: q for name in ("dev", "test") for q in questions(name)}
    print(table(folder, asked)[0])
    for arm, rows in records(folder).items():
        for r in sorted(rows, key=lambda r: (r["id"], r["repeat"])):
            j = judge(asked[r["id"]], r["answer"])
            if not j["right"]:
                bad, a = "、".join(k for k, v in j["parts"].items() if not v), r["answer"]
                print(f"错  {arm} {r['id']} {asked[r['id']]['question']}\n    错在 {bad}：{a['status']} {a['value']} {a['causes']} {a['tables']}")
