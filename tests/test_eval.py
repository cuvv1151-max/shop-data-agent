import collections
import json

import pytest

from eval import lock, run, score
from eval.make import DEV, TEST
from fake import Clerk
from shop import docs, tools

ASKED = {q["id"]: q for name in ("dev", "test") for q in score.questions(name)}


def given(q, **other):
    return dict(Clerk.gold(q), answer="……", evidence=q["docs"][:1], **other)


def test_the_right_answer_to_every_question_counts_as_right():
    assert all(score.judge(q, given(q)) == dict(right=True, parts=score.judge(q, given(q))["parts"], sourced=True) for q in ASKED.values())


def test_silence_and_refusal_are_right_only_where_there_is_no_answer():
    for q in ASKED.values():
        refused = dict(status="not_found", value="", causes=[], tables=[], evidence=[])
        assert score.judge(q, refused)["right"] == (q["status"] == "not_found")
        assert not score.judge(q, dict(refused, status="answered"))["right"]


@pytest.mark.parametrize("how, gold, text, right", [
    ("rate", .0198, "1.98%", True), ("rate", .0198, "0.02", True), ("rate", .0198, "0.0224", False), ("rate", .95, "95", True), ("rate", .95, "0.9", False),
    ("rate", .005963, "0.0057", False), ("count", 115, "115 家", True), ("count", 115, "114", False), ("count", 115, "115 家，占 60%", False),
    ("money", 1148480.49, "1,148,480.49", True), ("money", 1148480.49, "1148300", False), ("average", 15.301876, "15.3 天", True), ("average", 15.301876, "15", False),
    ("yesno", "否", "不包含", True), ("yesno", "否", "没有", True), ("yesno", "是", "是的", True), ("yesno", "是", "", False),
    ("date", "2018-01-01", "2018 年 1 月 1 日", True), ("date", "2018-01-01", "2018-01", False)])
def test_how_close_an_answer_has_to_be(how, gold, text, right):
    assert score.right_value(dict(type=how, gold=gold), text) == right


def test_causes_and_tables():
    causes = dict(need=["外部事件"], also=["订单量变化"])
    assert [score.right_causes(causes, c) for c in (["外部事件"], ["外部事件", "订单量变化"], ["订单量变化"], ["外部事件", "数据缺失"], [])] == [True, True, False, False, False]
    assert score.right_tables(["ads_ops_daily"], ["dws_order", "ads_ops_daily"]) and not score.right_tables(["ads_ops_daily"], ["ads_ops_daily", "ads_pay_monthly"])
    assert not score.right_tables(["ods_orders"], ["ods_orders", "dwd_order"])


def test_the_questions():
    """As many of each kind as planned, none twice, and everything they refer to exists."""
    count = lambda name: list(collections.Counter(q["kind"] for q in score.questions(name)).values())
    assert (count("dev"), count("test")) == ([10]+[6]*5, [20]+[12]*5) and (len(DEV), len(TEST)) == (40, 80)
    assert len({q["question"] for q in ASKED.values()}) == 120
    known = {e.id for e in docs.read()} | {"get_lineage", "check_quality"}
    for q in ASKED.values():
        assert q["docs"] and set(q["docs"]) <= known, q["id"]
        named = [c for part in ("need", "also", "any") for c in (q["causes"] or {}).get(part, [])]
        assert set(named) <= set(tools.CAUSES), q["id"]


def test_the_interval():
    low, high = score.interval([1]*40+[0]*40)
    assert .38 < low < .42 and .58 < high < .62 and score.interval([1/3]*10) == pytest.approx((1/3, 1/3))


def test_a_run_goes_on_where_it_stopped(tmp_path):
    asked = [q for q in score.questions("dev") if q["id"] in ("d01", "d11", "d17", "d30", "d32", "d35")]
    said, quiet = [], lambda *a, **k: said.append(a[0])
    assert run.run(asked, tmp_path, ["schema", "final"], 2, Clerk(asked), 4, True, quiet) == []
    assert said[0] == "要问 24 次，已经有 0 次" and all("对" in line for line in said[1:])
    path = tmp_path/"final.jsonl"
    path.write_text(path.read_text(encoding="utf-8")[:-200], encoding="utf-8")
    run.run(asked, tmp_path, ["schema", "final"], 2, Clerk(asked), 4, True, quiet)
    assert "要问 1 次，已经有 23 次" in said
    rows = score.records(tmp_path)["final"]
    assert len(rows) == 12 and list(score.records(tmp_path)) == ["schema", "final"]
    result = score.summary(rows, ASKED)
    assert result["right"] == result["same_every_time"] == 1 and result["refused_wrongly"] == 0 and result["sourced"] > .5
    assert "100%" in score.table(tmp_path, ASKED)[0]
    text = path.read_text(encoding="utf-8")
    assert all(json.loads(line)["events"] for line in text.splitlines())


def test_a_service_that_is_down_leaves_no_answer(tmp_path):
    import httpx
    import openai

    class Down:
        name = "down"

        def chat(self, *a, **k):
            raise openai.APIConnectionError(request=httpx.Request("POST", "http://x"))
    asked = score.questions("dev")[:2]
    lost = run.run(asked, tmp_path, ["schema"], 1, Down(), 2, False, lambda *a, **k: None)
    assert len(lost) == 2 and all(x.startswith("APIConnectionError") for x in lost)
    assert not (tmp_path/"schema.jsonl").exists()


def test_the_questions_and_the_criteria_are_as_locked():
    assert lock.changed("questions") == []


def test_a_poor_practice_run_stops_what_comes_after_it(tmp_path, monkeypatch):
    import types
    clerk = Clerk([ASKED[i] for i in ("d11", "d14")])
    clerk.purse = types.SimpleNamespace(spent=0.)
    monkeypatch.setattr("shop.model.Bailian", lambda **how: clerk)
    monkeypatch.setattr("sys.argv", ["run", "dev", str(tmp_path), "--arms", "final", "--only", "d11", "d14", "--least", "90"])
    run.main()
    log = tmp_path/"final.jsonl"
    log.write_text(log.read_text(encoding="utf-8").replace('"status": "answered"', '"status": "failed"'), encoding="utf-8")
    with pytest.raises(SystemExit, match="不到 90%"):
        run.main()
    monkeypatch.setattr("sys.argv", ["run", "test", "--least", "90"])
    with pytest.raises(SystemExit):
        run.main()
