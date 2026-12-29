"""The rules that hold whatever the model does. The model here only reads its lines."""
import json

from fake import Scripted, answer
from shop import faults
from shop.agent import REPAIRS, SCHEMA_ONLY, TURNS, Agent, as_number, near, written
from shop.tools import Tools

ASK = "2018 年 5 月的收入是多少？"
LOOK, COUNT = [("search_docs", dict(query="收入怎么算"))], [("run_sql", dict(sql="select income from ads_finance_monthly where month = date '2018-05-01'"))]
RIGHT = [answer(value="1148480.49", evidence=["metric.income"])]


def ask(tools, *lines, way=None):
    model = Scripted(*lines)
    agent = Agent(model, tools, **(dict(way=way) if way else {}))
    given, events = agent.ask(ASK)
    return given, events, model


def problems(events):
    return [e["problems"] for e in events if e["kind"] == "check"]


def test_a_question_from_start_to_end(tools):
    given, events, model = ask(tools, LOOK, COUNT, RIGHT)
    assert given["value"] == "1148480.49" and given["evidence"] == ["metric.income"]
    assert [e["kind"] for e in events] == ["model", "tool", "model", "tool", "model", "check"] and problems(events) == [[]]
    assert ASK in model.seen[0][0][1]["content"] and "ads_finance_monthly(" in model.seen[0][0][0]["content"]


def test_a_number_that_no_query_gave_is_sent_back(tools):
    given, events, model = ask(tools, LOOK, COUNT, [answer(value="1200000", evidence=["metric.income"])], RIGHT)
    assert "1200000" in problems(events)[0][0] and problems(events)[1] == [] and given["value"] == "1148480.49"
    assert "returned" in json.loads(model.seen[-1][0][-1]["content"])


def test_a_number_that_a_rule_states_needs_no_query(tools):
    given, events, _ = ask(tools, [("search_docs", dict(query="卖家等级 A 级 准时率"))], [answer(value="95%", evidence=["metric.seller_level"])])
    assert problems(events) == [[]] and given["value"] == "95%"


def test_sources_have_to_be_real(tools):
    _, events, _ = ask(tools, LOOK, COUNT, [answer(value="1148480.49", evidence=["metric.nope"])], [answer(value="1148480.49")], RIGHT)
    assert "metric.nope" in problems(events)[0][0] and "没有写依据" in problems(events)[1][0]


def test_a_doubtful_entry_is_no_source(tools):
    tools.doubtful = {"metric.income": ["和数据不符"]}
    _, events, model = ask(tools, LOOK, COUNT, RIGHT, RIGHT, RIGHT)
    assert "待核对" in problems(events)[0][0] and any(e["status"].startswith("待核对") for e in json.loads(model.seen[1][0][-1]["content"])["entries"])


def test_a_tool_is_a_source_only_after_it_was_used(tools):
    lineage = [("get_lineage", dict(table="ods_order_payments", direction="down"))]
    done = [answer(tables=["ads_finance_monthly", "ads_pay_monthly"], evidence=["get_lineage"])]
    assert problems(ask(tools, lineage, done)[1]) == [[]]
    assert "get_lineage" in problems(ask(tools, LOOK, done, lineage, done)[1])[0][0]


def test_answers_go_back_twice_at_most(tools):
    wrong = [answer(value="1", evidence=["metric.nope"], tables=["nope"])]
    given, events, _ = ask(tools, LOOK, wrong, wrong, wrong)
    assert len(problems(events)) == 3 and all(problems(events)) and given["value"] == "1"


def test_causes_come_from_the_list(tools):
    _, events, _ = ask(tools, LOOK, COUNT, [answer(value="1148480.49", evidence=["metric.income"], causes=["天气"])], RIGHT)
    assert "天气" in problems(events)[0][0] and problems(events)[1] == []


def test_failing_queries_get_a_word_of_advice(tools):
    bad = lambda k: [("run_sql", dict(sql=f"select x{k} from ads_finance_monthly"))]
    _, events, _ = ask(tools, LOOK, *[bad(k) for k in range(REPAIRS+1)], COUNT, RIGHT)
    results = [e["result"] for e in events if e["kind"] == "tool" and e["name"] == "run_sql"]
    assert "note" not in results[REPAIRS-1] and "换一种查法" in results[REPAIRS]["note"] and "error" not in results[-1]


def test_the_same_call_is_not_run_again(tools):
    _, events, _ = ask(tools, LOOK, COUNT, COUNT, RIGHT)
    assert "same_as_before" in [e["result"] for e in events if e["kind"] == "tool"][-1]


def test_plain_talk_is_nudged_and_silence_ends(tools):
    given, _, model = ask(tools, "收入大概一百万。", LOOK, COUNT, RIGHT)
    assert "final_answer" in model.seen[1][0][-1]["content"] and given["status"] == "answered"
    given, events, model = ask(tools, *["嗯"]*(TURNS+1))
    assert given["status"] == "failed" and len(model.seen) == TURNS+1 and model.seen[-1][1] == ["final_answer"]


def test_an_answer_in_plain_words_at_the_end_gets_one_more_chance(tools):
    given, _, model = ask(tools, LOOK, COUNT, *["嗯"]*(TURNS-3), "收入是 991,440 元。", RIGHT)
    assert given["status"] == "answered" and given["value"] and len(model.seen) == TURNS+1


def test_several_calls_at_once(tools):
    given, events, _ = ask(tools, LOOK+COUNT, RIGHT+LOOK)
    assert [e["kind"] for e in events] == ["model", "tool", "tool", "model", "check"] and given["value"]


def test_an_answer_that_is_no_json(tools):
    class Broken(Scripted):
        def chat(self, *a, **k):
            reply = super().chat(*a, **k)
            reply.calls = [(i, n, "{status: answered") for i, n, _ in reply.calls] if len(self.seen) < 2 else reply.calls
            return reply
    given, events = Agent(Broken(RIGHT, LOOK, COUNT, RIGHT), tools).ask(ASK)
    assert "JSON" in problems(events)[0][0] and given["value"] == "1148480.49"


def test_a_single_word_where_a_list_belongs(tools):
    given, events, _ = ask(tools, LOOK, COUNT, [answer(value=1148480.49, evidence="metric.income", causes=None)])
    assert given["evidence"] == ["metric.income"] and given["causes"] == [] and given["value"] == "1148480.49" and problems(events) == [[]]


def test_without_documents(tools):
    given, events, model = ask(tools, COUNT, [answer(value="1148480.49")], way=SCHEMA_ONLY)
    assert problems(events) == [[]] and model.seen[0][1] == ["run_sql", "final_answer"] and "search_docs" not in model.seen[0][0][0]["content"]
    assert "没有工具" in ask(tools, LOOK, COUNT, RIGHT, way=SCHEMA_ONLY)[1][1]["result"]["error"]


def test_reading_numbers():
    assert (as_number("1,148,480.49"), as_number("95%"), as_number("圣保罗"), as_number("")) == (1148480.49, .95, None, None)
    assert written("不低于 0.95，满 10 单，90% 位置，1,278 单") == [.95, 10, .9, 1278]
    assert near(.0299, .029907) and near(1148480, 1148480.49) and not near(.95, .9) and not near(6128, 6150)


def put(tools, question, *lines):
    model = Scripted(*lines)
    given, events = Agent(model, tools).ask(question)
    return given, problems(events), model


def test_a_yes_or_no_question_wants_a_yes_or_no(tools):
    question = "2017 年 7 月的收入只比 6 月多一点，有没有口径上的原因？"
    say = lambda value: [answer(value=value, evidence=["metric.income"], causes=["口径变更"])]
    given, back, _ = put(tools, question, LOOK, say("口径变更（2017-07-01 起扣代金券）"), say(""), say("是"))
    assert "是" in back[0][0] and "是" in back[1][0] and back[2] == [] and given["value"] == "是"
    assert put(tools, "运营日报的 GMV 含运费吗？", LOOK, [answer(value="否", evidence=["metric.income"])])[1] == [[]]
    assert put(tools, "收入怎么算？", LOOK, [answer(value="签收口径", evidence=["metric.income"])])[1] == [[]]


def test_a_fault_in_the_data_has_to_be_seen_by_the_checks(index, queries):
    with faults.connect("half_day", day="2018-04-11") as broken:
        tools = Tools(broken, index, {}, queries)
        check = [("check_quality", dict(day="2018-04-11"))]
        say = lambda *causes: [answer(causes=list(causes), tables=["ods_orders"], evidence=["check_quality"])]
        _, back, model = put(tools, "2018-04-11 的订单怎么这么少？", check, say("数据缺失", "产出延迟"), say("数据缺失"))
        assert "产出延迟" in back[0][0] and "数据缺失" not in back[0][0] and back[1] == [] and "11:" in model.seen[1][0][-1]["content"]
        assert put(tools, "2018-04-11 的订单怎么这么少？", check, say("产出延迟"), say("产出延迟"))[1][1] == []             # said once, then it is the model's word
        known = [answer(causes=["数据缺失"], evidence=["event.known_gaps"])]
        assert put(tools, "2018-03-08 中午为什么没有订单？", [("search_docs", dict(query="已知的订单缺口"))], known)[1] == [[]]


def test_the_name_of_a_table_belongs_in_its_own_field(tools):
    up = [("get_lineage", dict(table="ods_order_reviews", direction="down"))]
    given, back, _ = put(tools, "ods_order_reviews 停更会影响哪张报表？", up, [answer(value="ads_seller_board", evidence=["get_lineage"])],
                         [answer(tables=["ads_seller_board"], evidence=["get_lineage"])])
    assert "ads_seller_board" in back[0][0] and back[1] == [] and given["tables"] == ["ads_seller_board"]
