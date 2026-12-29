"""The agent as a LangGraph graph with three nodes: the model decides what to do next, the tools do it, and a check looks at the
answer before it goes out. Every step is written down as an event.

    python -m shop.agent "2018 年 5 月的收入是多少？"
"""
import dataclasses
import json
import operator
import re
import sys
import time
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from . import docs, faults, search
from .business import OLIST
from .tools import CAUSES, SPECS, Tools, schema

TURNS, REPAIRS, RETURNS = 10, 2, 2          # model calls per question, repairs of a failing query, answers sent back
LONGEST = 9000                              # letters of one tool result that the model gets to see
FOUND_BY_CHECKS = ("数据缺失", "数据重复", "关联失败", "产出延迟")      # causes that the quality checks can confirm

BASE = """怎么做：
- 用工具查，不凭印象回答。问题要的那个数，让 SQL 直接算出来，不要自己心算；规则里写明的数除外。
- SQL 报错时，看清报错再改。
- 数据里没有的，final_answer 的 status 填 not_found，说明缺什么；不要猜，也不要用别的数字代替。
- 查到的结果够回答问题了，就调用 final_answer 提交，不用反复验证，也不要把答案写成普通文字。"""
WITHOUT = """
- 这里没有文档可查，只有下面的表结构。evidence 留空。"""
WITH = """
- 先用 search_docs 查清指标怎么算、按哪个日期、有没有改过口径，再写 SQL。文档里的口径优先于你的常识。
- 问改动会影响什么、数据从哪来，用 get_lineage；问数字异常、突然变化、怀疑数据有问题，先用 check_quality。
- 说数据里没有以前，用 search_docs 查一次有没有写明“没有哪些数据”和“哪些日期可以用”的条目，依据填写明这一点的那条。
- evidence 填真正用到的依据：文档条目编号，或者 get_lineage、check_quality。状态是“待核对”的条目不能当依据。"""


@dataclasses.dataclass(frozen=True)
class Way:
    """One way to set up the agent, so that ways can be compared."""
    name: str
    tools: tuple = ("search_docs", "get_lineage", "run_sql", "check_quality")
    rules: str = BASE+WITH


SCHEMA_ONLY = Way("schema", ("run_sql",), BASE+WITHOUT)
FULL = Way("full")
OWN = object()                              # stands for the documents of the business itself


class State(TypedDict):
    messages: Annotated[list, operator.add]
    events: Annotated[list, operator.add]
    turns: Annotated[int, operator.add]
    failed: int                     # failing queries in a row
    returned: Annotated[int, operator.add]
    answer: dict | None


def numbers(rows):
    return [float(x) for row in rows for x in row if isinstance(x, (int, float)) and not isinstance(x, bool)]


def written(text):
    """The numbers in a text, 95% as 0.95."""
    return [as_number(x) for x in re.findall(r"\d[\d,]*(?:\.\d+)?%?", text)]


def as_number(value):
    """The number in an answer, or None. A percent sign divides by a hundred."""
    text = str(value).strip().replace(",", "").replace("，", "")
    share = text.endswith("%")
    try:
        return float(text.rstrip("%"))/(100 if share else 1)
    except ValueError:
        return None


def yes_or_no(question):
    """Whether a question wants a yes or a no."""
    return bool(re.search(r"有没有|是不是|是否|对不对|能不能|可不可以|吗\s*(?:[？?。，,]|$)", question))


def near(a, b):
    return abs(a-b) <= max(5e-3*min(1, abs(b)), 1e-3*abs(b), 1e-9)


class Agent:
    def __init__(self, model, tools, way=FULL, business=OLIST):
        self.model, self.tools, self.way = model, tools, way
        self.system = f"{business.about}今天是 {business.today}。\n\n{way.rules}\n\n表结构：\n{schema(tools.con)}"
        self.specs = [SPECS[name] for name in way.tools]+[SPECS["final_answer"]]
        graph = StateGraph(State)
        graph.add_node("think", self.think)
        graph.add_node("act", self.act)
        graph.add_node("check", self.check)
        graph.add_edge(START, "think")
        graph.add_conditional_edges("think", self.after_think, ["act", "check", "think", END])
        graph.add_edge("act", "think")
        graph.add_conditional_edges("check", lambda s: END if s["answer"] else "think", ["think", END])
        self.graph = graph.compile()

    # the three nodes

    def think(self, state):
        last = state["turns"] >= TURNS-1
        messages, extra = state["messages"], []
        if last:
            extra = [dict(role="user", content="步数用完了，现在就用 final_answer 提交你能确定的答案。")]
        elif state["turns"] and messages[-1]["role"] == "assistant":
            extra = [dict(role="user", content="请用工具继续查，或者用 final_answer 提交答案。")]
        reply = self.model.chat(messages+extra, [SPECS["final_answer"]] if last else self.specs, self.seed)
        event = dict(kind="model", text=reply.text, calls=[dict(name=n, arguments=a) for _, n, a in reply.calls], tokens=list(reply.tokens),
                     yuan=reply.yuan, seconds=round(reply.seconds, 2))
        out = dict(messages=[*extra, reply.message()], events=[event], turns=1)
        if state["turns"] >= TURNS and not any(n == "final_answer" for _, n, _ in reply.calls):      # it was told twice
            out["answer"] = dict(status="failed", value="", answer=reply.text or "步数用完，没有得出答案", causes=[], tables=[], evidence=[])
        return out

    def after_think(self, state):
        if state["answer"]:
            return END
        calls = [c["function"]["name"] for c in state["messages"][-1].get("tool_calls", [])]
        return "check" if "final_answer" in calls else "act" if calls else "think"

    def act(self, state):
        messages, events, failed = [], [], state["failed"]
        before = {}
        for e in state["events"]:
            if e["kind"] == "tool":
                before.setdefault((e["name"], e["arguments"]), e["result"])
        for call in state["messages"][-1]["tool_calls"]:
            name, arguments = call["function"]["name"], call["function"]["arguments"]
            start = time.perf_counter()
            if (name, arguments) in before:
                result = dict(note="刚才已经查过，结果一样，不要再查一遍", same_as_before=before[name, arguments])
            elif name not in self.way.tools:
                result = dict(error=f"没有工具 {name}")
            else:
                result = self.tools.call(name, arguments)
            if name == "run_sql":
                failed = failed+1 if "error" in result else 0
                if failed > REPAIRS:
                    result = dict(result, note="这类写法已经连续失败，换一种查法；确实查不了就说明原因")
            events.append(dict(kind="tool", name=name, arguments=arguments, result=result, seconds=round(time.perf_counter()-start, 3)))
            messages.append(dict(role="tool", tool_call_id=call["id"], content=json.dumps(result, ensure_ascii=False)[:LONGEST]))
        return dict(messages=messages, events=events, failed=failed)

    def check(self, state):
        messages, answer, wrong = [], None, []
        for call in state["messages"][-1]["tool_calls"]:
            if call["function"]["name"] != "final_answer":
                messages.append(dict(role="tool", tool_call_id=call["id"], content='{"note": "已经提交答案，这一步没有执行"}'))
                continue
            answer, wrong = self.look(call["function"]["arguments"], state["events"], state["messages"][1]["content"])
            back = wrong and state["returned"] < RETURNS
            messages.append(dict(role="tool", tool_call_id=call["id"], content=json.dumps(
                dict(returned=wrong, note="改好后重新提交") if back else dict(ok=True), ensure_ascii=False)))
            if back:
                answer = None
            break
        return dict(messages=messages, events=[dict(kind="check", problems=wrong, passed=not wrong)], answer=answer, returned=int(bool(wrong)))

    def look(self, arguments, events, question=""):
        """The answer in full, and what speaks against it."""
        try:
            given = json.loads(arguments)
            several = lambda name: [given[name]] if isinstance(given.get(name), str) and given[name] else [str(x) for x in given.get(name) or []]
            answer = dict(status=str(given["status"]), value="" if given.get("value") is None else str(given["value"]).strip(), answer=str(given.get("answer") or ""),
                          causes=several("causes"), tables=several("tables"), evidence=several("evidence"))
        except (ValueError, KeyError, TypeError, AttributeError):
            return dict(status="failed", value="", answer=str(arguments), causes=[], tables=[], evidence=[]), ["参数不是合法的 JSON，或者缺少 status"]
        wrong = []
        if answer["status"] not in ("answered", "not_found"):
            wrong.append("status 只能是 answered 或 not_found")
        done = [v for v in events if v["kind"] == "tool"]
        entries = [e for v in done if v["name"] == "search_docs" for e in v["result"].get("entries", [])]
        seen = {e["id"]: e["status"] for e in entries} | {v["name"]: "有效" for v in done if v["name"] in ("get_lineage", "check_quality")}
        if "search_docs" in self.way.tools:
            if unknown := [e for e in answer["evidence"] if e not in seen]:
                wrong.append(f"依据里的 {'、'.join(map(str, unknown))} 没有查到过，先去查，或者删掉")
            if stale := [e for e in answer["evidence"] if seen.get(e, "有效") != "有效"]:
                wrong.append(f"依据里的 {'、'.join(stale)} 状态是待核对，不能引用")
            if not answer["evidence"]:
                wrong.append("没有写依据")
        if odd := [c for c in answer["causes"] if c not in CAUSES]:
            wrong.append(f"causes 只能从给定的原因里选，没有 {'、'.join(map(str, odd))}")
        tables = {*self.tools.queries.columns, "ops_task_run"}
        if missing := [t for t in answer["tables"] if t not in tables]:
            wrong.append(f"没有这些表：{'、'.join(map(str, missing))}")
        if not answer["tables"] and (named := [t for t in re.split(r"[\s,，、;；]+", answer["value"]) if t in tables]):
            wrong.append(f"表名填在 tables 里：{'、'.join(named)}")
        if "check_quality" in self.way.tools and not any(e.startswith("event.") for e in answer["evidence"]):
            reported = {p["rule"] for v in done if v["name"] == "check_quality" for k in ("problems", "on_other_days")
                        for p in v["result"].get(k) or [] if isinstance(p, dict)}
            if guessed := [c for c in answer["causes"] if c in FOUND_BY_CHECKS and c not in reported]:
                note = f"check_quality 没有报出{'、'.join(guessed)}。文档里写明了就保留，并引用那条文档；否则换个范围再查一次，确实没有就删掉"
                if not any(note in v["problems"] for v in events if v["kind"] == "check"):        # said once; after that it is the model's word
                    wrong.append(note)
        if answer["status"] == "answered" and yes_or_no(question) and answer["value"].strip("“”。") not in ("是", "否") and not re.fullmatch(
                r"[-\d.,%:/年月日 ]+", answer["value"]):
            wrong.append("问题问的是“是不是”“有没有”，value 填“是”或“否”，原因和数字写在 causes 和 answer 里")
        value = as_number(answer["value"])
        if answer["status"] == "answered" and value is not None:
            found = [x for v in done if v["name"] == "run_sql" for x in numbers(v["result"].get("rows", []))]+[x for e in entries for x in written(e["text"])]
            if not any(near(value, x) or near(value, x/100) or near(value/100, x) for x in found):
                wrong.append(f"{answer['value']} 在查询结果和文档里都找不到。用 SQL 直接算出这个数，再提交")
        return answer, wrong

    # from outside

    def start(self, question):
        return dict(messages=[dict(role="system", content=self.system), dict(role="user", content=question)], events=[], turns=0, failed=0,
                    returned=0, answer=None)

    def stream(self, question, seed=0):
        """The events one by one as they happen, the answer last."""
        self.seed, answer = seed, None
        for update in self.graph.stream(self.start(question), dict(recursion_limit=5*TURNS), stream_mode="updates"):
            for change in update.values():
                yield from change.get("events", [])
                answer = change.get("answer") or answer
        yield dict(kind="answer", **answer)

    def ask(self, question, seed=0):
        *events, answer = self.stream(question, seed)
        return {k: v for k, v in answer.items() if k != "kind"}, events


class Office:
    """What the agents share: the model, the documents with their index, and the lineage. Every agent gets its own connection."""
    business = OLIST

    def __init__(self, model, folder=OWN, business=OLIST):
        self.model, self.business, self.queries = model, business, business.queries()
        self.folder = business.knowledge if folder is OWN else folder
        self.index = search.Index(docs.read(self.folder), model) if self.folder else None
        self.known = docs.changed(self.folder, self.queries) if self.folder else {}

    def tools(self, fault=None, **how):
        con = faults.connect(fault, db=self.business.db, **how)
        return Tools(con, self.index, docs.doubtful(con, self.folder, known=self.known) if self.folder else {}, self.queries, checks=self.business.checks)

    def agent(self, way=FULL, fault=None, **how):
        return Agent(self.model, self.tools(fault, **how), way, self.business)


def main(question):
    from .model import Bailian
    for event in Office(Bailian()).agent().stream(question):
        if event["kind"] == "model":
            print("\n".join(f"→ {c['name']} {c['arguments']}" for c in event["calls"]) or event["text"])
        elif event["kind"] == "tool":
            print("  ", json.dumps(event["result"], ensure_ascii=False)[:300])
        elif event["kind"] == "check" and event["problems"]:
            print("   退回：", "；".join(event["problems"]))
        elif event["kind"] == "answer":
            print(f"\n{event['answer']}\n结果：{event['value']}  依据：{'、'.join(event['evidence'])}")


if __name__ == "__main__":
    main(" ".join(sys.argv[1:]) or "2018 年 5 月的收入是多少？")
