"""Puts the questions to the agent and writes down every step. A run that was cut off goes on where it stopped.

    python -m eval.run dev runs/dev1 --arms schema final      # once each, with a mark for right and wrong
    python -m eval.run test                                   # all three ways, every question three times, into runs/test
    python -m eval.run taobao_dev runs/taobao1                # the same for the second line of business, with questions of its own
"""
import argparse
import concurrent.futures
import dataclasses
import datetime as dt
import importlib.metadata
import json
import platform
import threading
import time
import traceback
from pathlib import Path

from shop.agent import FULL, OWN, SCHEMA_ONLY, Office
from shop.business import find
from shop.model import OverBudget

from . import lock
from .score import judge, questions, table

FIRST = Path(__file__).resolve().parent/"knowledge_v1"
ARMS = dict(schema=(SCHEMA_ONLY, None), first=(FULL, FIRST), final=(FULL, OWN))         # the way to work, and the documents it has
NAMES = dict(schema="只给表结构", first="知识库初版", final="知识库改进版")


@dataclasses.dataclass(frozen=True)
class Set:
    """A set of questions: whose business it asks about, the ways to compare, and what has to be locked before a test."""
    business: str
    arms: tuple
    questions: str
    program: str


SETS = {"dev": Set("olist", ("schema", "first", "final"), "questions", "program"), "taobao_dev": Set("taobao", ("schema", "final"), "taobao_questions", "taobao_program")}
SETS |= {name.replace("dev", "test"): s for name, s in SETS.items()}


def one(office, way, question, repeat):
    """The record of one question: the answer, every step on the way, and what it took."""
    import openai
    start, events, answer = time.perf_counter(), [], None
    fault, how = question["fault"] or (None, {})
    agent = office.agent(way, fault, **how)
    try:
        for event in agent.stream(question["question"], repeat):
            events.append(event)
        answer = {k: v for k, v in events.pop().items() if k != "kind"}
    except openai.BadRequestError as error:                 # the model turns this conversation down; asking again would not help
        answer = dict(status="failed", value="", answer=f"模型拒绝了请求：{error.code}", causes=[], tables=[], evidence=[])
    finally:
        agent.tools.con.close()
    return dict(id=question["id"], repeat=repeat, question=question["question"], answer=answer, events=events,
                seconds=round(time.perf_counter()-start, 2), yuan=round(sum(e.get("yuan", 0) for e in events), 6))


def finished(path):
    """The (question, repeat) pairs a file already has. A line that was cut off half way is taken out."""
    if not path.exists():
        return set()
    lines = path.read_text(encoding="utf-8").splitlines()
    whole = [line for line in lines if line.endswith("}") and readable(line)]
    if len(whole) < len(lines):
        path.write_text("".join(line+"\n" for line in whole), encoding="utf-8", newline="\n")
    return {(r["id"], r["repeat"]) for r in map(json.loads, whole)}


def readable(line):
    try:
        return bool(json.loads(line))
    except ValueError:
        return False


def run(asked, folder, arms, repeats, model, workers=8, marks=False, say=print, business="olist"):
    """Asks what has not been asked yet. Returns how many could not be answered because the service did not respond."""
    import openai
    folder, writing, lost, stop = Path(folder), threading.Lock(), [], threading.Event()
    folder.mkdir(parents=True, exist_ok=True)
    jobs = [(arm, q, k) for arm in arms for done in [finished(folder/f"{arm}.jsonl")] for k in range(repeats) for q in asked if (q["id"], k) not in done]
    offices = {arm: Office(model, ARMS[arm][1], find(business)) for arm in dict.fromkeys(a for a, _, _ in jobs)}
    say(f"要问 {len(jobs)} 次，已经有 {len(asked)*len(arms)*repeats-len(jobs)} 次", flush=True)
    count = 0

    def work(job):
        nonlocal count
        arm, q, k = job
        if stop.is_set():
            return
        try:
            record = one(offices[arm], ARMS[arm][0], q, k)
        except OverBudget as error:
            stop.set()
            lost.append(str(error))
            return
        except Exception as error:                          # no answer from the service, or a mistake of ours: nothing is written down
            with writing:
                lost.append(where(error))
                say(f"  {NAMES[arm]} {q['id']} 没跑成：{where(error)}", flush=True)
            if isinstance(error, (openai.AuthenticationError, openai.PermissionDeniedError)):
                stop.set()
            return
        with writing:
            with open(folder/f"{arm}.jsonl", "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(record, ensure_ascii=False)+"\n")
            count += 1
            mark = ("对" if judge(q, record["answer"])["right"] else "错")+"  " if marks else ""
            say(f"[{count}/{len(jobs)}] {NAMES[arm]} {q['id']}  {mark}{sum(e['kind'] == 'model' for e in record['events'])} 步 "
                f"{record['seconds']:.0f} 秒  {q['question'][:28]}", flush=True)

    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        for future in [pool.submit(work, job) for job in jobs]:
            future.result()
    return lost


def where(error):
    """The kind of an error and the place in our own code, without anything that belongs to this computer."""
    ours = [f for f in traceback.extract_tb(error.__traceback__) if Path(f.filename).parent.name in ("shop", "eval")]
    return type(error).__name__+(f"（{Path(ours[-1].filename).name} 第 {ours[-1].lineno} 行）" if ours else "")


def about(model, arms, repeats, kind=SETS["dev"]):
    """What the run was made with."""
    package = lambda name: importlib.metadata.version(name)
    return dict(date=str(dt.date.today()), model=model.name, thinking=getattr(model, "thinking", None), arms=arms, repeats=repeats,
                python=platform.python_version(), system=platform.system(), questions=lock.state(kind.questions), program=lock.state(kind.program),
                packages={n: package(n) for n in ("duckdb", "sqlglot", "langgraph", "pymilvus", "milvus-lite", "openai")})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("set", choices=list(SETS))
    parser.add_argument("folder", nargs="?")
    parser.add_argument("--arms", nargs="+", choices=list(ARMS))
    parser.add_argument("--repeats", type=int)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--only", nargs="+", help="some questions by their ids, on the dev set")
    parser.add_argument("--think", action="store_true", help="let the model think before it speaks, on the dev set")
    parser.add_argument("--least", type=float, default=0, help="end with an error if fewer than this many percent of the last arm's answers are right, on the dev set")
    given = parser.parse_args()
    kind, test = SETS[given.set], given.set.endswith("test")
    if bad := lock.changed(kind.questions)+(lock.changed(kind.program) if test else []):
        raise SystemExit(f"锁定以后改过，不能运行：{'、'.join(bad)}")
    if test and (given.only or given.repeats or given.folder or given.think or given.arms or given.least):
        raise SystemExit(f"正式测试没有选项：{len(kind.arms)} 组、全部正式题、每题三遍，写进 runs/{given.set}")
    arms = given.arms or list(kind.arms)
    from shop.model import Bailian
    model = Bailian(**(dict(thinking=True) if given.think else {}))
    folder, repeats = Path(given.folder or f"runs/{given.set}"), 3 if test else given.repeats or 1
    asked = [q for q in questions(given.set) if not given.only or q["id"] in given.only]
    lost = run(asked, folder, arms, repeats, model, given.workers, marks=not test, business=kind.business)
    text, shares = table(folder, {q["id"]: q for q in questions(given.set)})
    (folder/"about.json").write_text(json.dumps(about(model, arms, repeats, kind), ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    print(f"\n{text}\n\n到现在一共花了 {model.purse.spent:.2f} 元（按标价算）")
    if lost:
        raise SystemExit(f"有 {len(lost)} 次没跑成（{'、'.join(sorted(set(lost)))}）。再粘贴一次同样的命令，会接着跑。")
    if 100*shares[arms[-1]]["right"] < given.least:
        raise SystemExit(f"答对不到 {given.least:.0f}%，先不往下跑")


if __name__ == "__main__":
    main()
