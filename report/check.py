"""Works out the results of the test once more, with nothing from shop/ or eval/: it reads the logs, the questions and the locks,
judges every answer by the rules in plan.md, draws its own samples, and runs the recorded queries again.

    python report/check.py                       # runs/test against results/test.json
"""
import collections
import hashlib
import json
import re
import sys
from pathlib import Path

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
ARMS = ("schema", "first", "final")
load = lambda path: json.loads(Path(path).read_text(encoding="utf-8"))
lines = lambda path: [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x]


def digits(text):
    found = re.findall(r"-?[\d,]*\d(?:\.\d+)?", str(text))
    return (float(found[0].replace(",", ""))/(100 if "%" in str(text) else 1)) if len(found) == 1 else None


def value_is_right(want, text):
    text = str(text).strip()
    if want["type"] == "words":
        return bool([p for p in want["accepted"] if re.search(p, text)]) and (not want["refused"] or re.search(want["refused"], text) is None)
    if want["type"] == "yesno":
        first = text.lstrip("“\"' ")[:1]
        said = "否" if first in "否不没无" and first else "是" if first in "是对有能会可算包含" and first else None
        return said == want["gold"]
    if want["type"] == "date":
        parts = [int(x) for x in re.findall(r"\d+", text)]
        return parts == [int(x) for x in want["gold"].split("-")]
    x, gold = digits(text), want["gold"]
    if x is None:
        return False
    if want.get("sign") == "any":
        x = abs(x)
    if want["type"] == "count":
        return x == gold
    if want["type"] == "rate":
        return min(abs(x-gold), abs(x/100-gold)) <= min(.0005, .02*gold)+1e-12
    return abs(x-gold) <= (max(1, gold/10000) if want["type"] == "money" else max(.005, gold/1000))


def is_right(q, a):
    if a["status"] != q["status"]:
        return False
    if q["status"] == "not_found":
        return True
    if q["value"] and not value_is_right(q["value"], a["value"]):
        return False
    if q["causes"]:
        said, needed, allowed = set(a["causes"]), set(q["causes"].get("need", [])), set(q["causes"]["also"])
        choice = set(q["causes"].get("any", []))
        if needed-said or said-needed-allowed-choice or choice and not said & choice:
            return False
    if q["tables"]:
        said = {t for t in a["tables"] if t.startswith("ads_")} if q["tables"][0].startswith("ads_") else set(a["tables"])
        if said != set(q["tables"]):
            return False
    return True


def locks():
    """The files that differ from what was locked."""
    bad = []
    for part in ("questions", "program"):
        for name, print_ in load(ROOT/"eval"/f"lock_{part}.json").items():
            if hashlib.sha256((ROOT/name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != print_:
                bad.append(name)
    return bad


def replay(rows, asked):
    """Runs the queries of the logs again on the warehouse and counts those that give the same rows. Questions with a fault are left
    out, since their queries saw another version of the data."""
    same = other = 0
    plain = lambda x: None if x is None else round(float(x), 4) if isinstance(x, (int, float)) and not isinstance(x, bool) or type(x).__name__ == "Decimal" else x if isinstance(x, bool) else str(x)
    with duckdb.connect(":memory:") as con:
        con.execute(f"attach '{(ROOT/'data'/'shop.duckdb').as_posix()}' as shop (read_only); set search_path = 'shop.main'")
        seen = set()
        for r in rows:
            for e in r["events"]:
                result = e.get("result", {})
                if e["kind"] != "tool" or e["name"] != "run_sql" or asked[r["id"]]["fault"] or "rows" not in result or "note" in result or e["arguments"] in seen:
                    continue
                seen.add(e["arguments"])
                again = con.execute(json.loads(e["arguments"])["sql"]).fetchall()
                key = lambda rows: collections.Counter(tuple(plain(x) for x in row) for row in rows)
                if key(again) == key(result["rows"]):
                    same += 1
                else:
                    other += 1
    return same, other


def main(folder=ROOT/"runs"/"test", results=ROOT/"results"/"test.json"):
    asked, told, problems = {q["id"]: q for q in lines(ROOT/"eval"/"test.jsonl")}, load(results), []
    logs = {arm: lines(Path(folder)/f"{arm}.jsonl") for arm in ARMS}

    def same(name, mine, theirs, room=1e-9):
        ok = abs(mine-theirs) <= room
        print(f"{'一致' if ok else '不一致'}  {name}：{mine:.4f}" + ("" if ok else f"，报告里是 {theirs:.4f}"))
        if not ok:
            problems.append(name)

    expected = {(q, k) for q in asked for k in range(3)}
    for arm, rows in logs.items():
        if sorted((r["id"], r["repeat"]) for r in rows) != sorted(expected):
            problems.append(f"{arm} 的记录不是 80 题各 3 遍")
        if [r["id"] for r in rows if r["question"] != asked[r["id"]]["question"]]:
            problems.append(f"{arm} 的题目文字和锁定的不同")
    right = {arm: {q: [] for q in asked} for arm in ARMS}
    for arm, rows in logs.items():
        for r in rows:
            right[arm][r["id"]].append(is_right(asked[r["id"]], r["answer"]))
        mean = lambda keep=lambda q: True: float(np.mean([x for q, xs in right[arm].items() if keep(asked[q]) for x in xs]))
        same(f"{arm} 答对", mean(), told["arms"][arm]["right"])
        for kind, share in told["arms"][arm]["by_kind"].items():
            same(f"{arm} {kind}", mean(lambda q: q["kind"] == kind), share)
        same(f"{arm} 说查不到", mean(lambda q: q["status"] == "not_found"), told["arms"][arm]["refused_rightly"])
        cited = [bool(set(r["answer"]["evidence"]) & set(asked[r["id"]]["docs"])) for r in rows if is_right(asked[r["id"]], r["answer"])]
        same(f"{arm} 依据正确", float(np.mean(cited)) if cited else 0, told["arms"][arm]["sourced"] or 0)
        same(f"{arm} 花费", sum(r["yuan"] for r in rows), told["arms"][arm]["yuan"], 1e-6)
    rng = np.random.default_rng(7)
    for name, d in told["differences"].items():
        b, a = name.split("-")
        gain = np.array([np.mean(right[b][q])-np.mean(right[a][q]) for q in asked])
        means = gain[rng.integers(0, len(gain), (20000, len(gain)))].mean(1)
        same(f"{name} 差多少", gain.mean(), d["difference"])
        for side, x, y in zip(("下限", "上限"), np.quantile(means, (.025, .975)), d["interval"]):
            same(f"{name} 区间{side}（另抽一次）", x, y, .01)
    if bad := locks():
        problems.append(f"锁定后改过：{'、'.join(bad)}")
    again, other = replay([r for rows in logs.values() for r in rows], asked)
    print(f"日志里的查询重跑：{again} 条结果相同，{other} 条不同")
    if other > .02*(again+other):
        problems.append("重跑的查询和日志不符")
    final = right["final"]
    share = np.mean([x for xs in final.values() for x in xs])
    verdict = [bool(share >= .8 and told["differences"]["final-schema"]["difference"] >= .2 and told["differences"]["final-schema"]["interval"][0] > 0),
               told["arms"]["final"]["sourced"] >= .9, told["arms"]["final"]["refused_rightly"] >= .9]
    if verdict != [c["passed"] for c in told["criteria"][:3]]:
        problems.append("前三条判定和报告不同")
    print("\n全部一致" if not problems else "\n有问题："+"；".join(problems))
    return not problems


if __name__ == "__main__":
    sys.exit(0 if main(*map(Path, sys.argv[1:])) else 1)
