"""Works out the results of a test once more, with nothing from shop/ or eval/: it reads the logs, the questions and the locks,
judges every answer by the rules in plan.md, draws its own samples, and runs the recorded queries again.

    python report/check.py                       # runs/test against results/test.json
    python report/check.py taobao_test           # runs/taobao_test against results/taobao_test.json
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
TESTS = dict(                                # the ways that were compared, the locks, and the warehouse the queries ran on
    test=(("schema", "first", "final"), ("questions", "program"), "shop.duckdb"),
    taobao_test=(("schema", "final"), ("taobao_questions", "taobao_program"), "taobao.duckdb"))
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


def locks(parts):
    """The files that differ from what was locked."""
    bad = []
    for part in parts:
        for name, print_ in load(ROOT/"eval"/f"lock_{part}.json").items():
            if hashlib.sha256((ROOT/name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != print_:
                bad.append(name)
    return bad


def why_different(sql, again, before):
    """Why a query may give something else the second time without anything being wrong, or None. DuckDB works in parallel: without a complete order the
    first rows are any rows, and a sum of fractions can end in another last digit."""
    near = lambda x, y: x == y or isinstance(x, float) and isinstance(y, float) and abs(x-y) <= max(2e-4, 1e-6*abs(y))
    a, b = sorted(again.elements(), key=str), sorted(before.elements(), key=str)
    if len(a) == len(b) and all(len(p) == len(q) and all(map(near, p, q)) for p, q in zip(a, b)):
        return "四舍五入的最后一位"
    return "只取前几行，又没有排出唯一的次序" if re.search(r"\blimit\s+\d+", sql, re.I) else None


def replay(rows, asked, data):
    """Runs the queries of the logs again on the warehouse and counts those that give the same rows, and the others by their reason. Questions with a
    fault are left out, since their queries saw another version of the data."""
    count = collections.Counter()
    plain = lambda x: None if x is None else round(float(x), 4) if isinstance(x, (int, float)) and not isinstance(x, bool) or type(x).__name__ == "Decimal" else x if isinstance(x, bool) else str(x)
    with duckdb.connect(":memory:") as con:
        con.execute(f"attach '{(ROOT/'data'/data).as_posix()}' as shop (read_only); set search_path = 'shop.main'")
        seen = set()
        for r in rows:
            for e in r["events"]:
                result = e.get("result", {})
                if e["kind"] != "tool" or e["name"] != "run_sql" or asked[r["id"]]["fault"] or "rows" not in result or "note" in result or e["arguments"] in seen:
                    continue
                seen.add(e["arguments"])
                sql = json.loads(e["arguments"])["sql"]
                again, before = (collections.Counter(tuple(plain(x) for x in row) for row in rows) for rows in (con.execute(sql).fetchall(), result["rows"]))
                count["一样" if again == before else why_different(sql, again, before) or "说不清"] += 1
    return count


def main(folder=None, results=None, name="test"):
    arms, parts, data = TESTS[name]
    asked, told, problems = {q["id"]: q for q in lines(ROOT/"eval"/f"{name}.jsonl")}, load(results or ROOT/"results"/f"{name}.json"), []
    logs = {arm: lines(Path(folder or ROOT/"runs"/name)/f"{arm}.jsonl") for arm in arms}

    def same(name, mine, theirs, room=1e-9):
        ok = abs(mine-theirs) <= room
        print(f"{'一致' if ok else '不一致'}  {name}：{mine:.4f}" + ("" if ok else f"，报告里是 {theirs:.4f}"))
        if not ok:
            problems.append(name)

    expected = {(q, k) for q in asked for k in range(3)}
    for arm, rows in logs.items():
        if sorted((r["id"], r["repeat"]) for r in rows) != sorted(expected):
            problems.append(f"{arm} 的记录不是 {len(asked)} 题各 3 遍")
        if [r["id"] for r in rows if r["question"] != asked[r["id"]]["question"]]:
            problems.append(f"{arm} 的题目文字和锁定的不同")
    right = {arm: {q: [] for q in asked} for arm in arms}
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
    for pair, d in told["differences"].items():
        b, a = pair.split("-")
        gain = np.array([np.mean(right[b][q])-np.mean(right[a][q]) for q in asked])
        means = gain[rng.integers(0, len(gain), (20000, len(gain)))].mean(1)
        same(f"{pair} 差多少", gain.mean(), d["difference"])
        for side, x, y in zip(("下限", "上限"), np.quantile(means, (.025, .975)), d["interval"]):
            same(f"{pair} 区间{side}（另抽一次）", x, y, max(.01, .5/len(asked)))         # a mean of thirds moves in steps, large ones when the questions are few
    if bad := locks(parts):
        problems.append(f"锁定后改过：{'、'.join(bad)}")
    again = replay([r for rows in logs.values() for r in rows], asked, data)
    print(f"日志里的 {sum(again.values()):,} 条查询重跑："+"，".join(f"{k} {n:,}" for k, n in again.most_common()))
    if again["说不清"]:
        problems.append("重跑的查询和日志不符")
    final = right["final"]
    share = np.mean([x for xs in final.values() for x in xs])
    gain = told["differences"]["final-schema"]
    verdict = [bool(share >= .75)] if name != "test" else [bool(share >= .8 and gain["difference"] >= .2 and gain["interval"][0] > 0),
                                                           told["arms"]["final"]["sourced"] >= .9, told["arms"]["final"]["refused_rightly"] >= .9]
    if verdict != [c["passed"] for c in told["criteria"][:len(verdict)]]:
        problems.append("判定和报告不同")
    print("\n全部一致" if not problems else "\n有问题："+"；".join(problems))
    return not problems


if __name__ == "__main__":
    sys.exit(0 if main(name=sys.argv[1] if sys.argv[1:] else "test") else 1)
