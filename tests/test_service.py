import asyncio
import json

from fastapi.testclient import TestClient
from mcp import Client

from fake import Scripted, answer
from shop import web
from shop.agent import Office
from shop.mcp_server import server
from test_agent import COUNT, LOOK, RIGHT


class Desk(Office):
    """An office with the index of the tests, so that the documents are read only once."""

    def __init__(self, model, index, queries):
        from shop import docs
        self.model, self.folder, self.queries, self.index, self.known = model, docs.KNOWLEDGE, queries, index, {}


def events(response):
    return [json.loads(part.removeprefix("data: ")) for part in response.text.strip().split("\n\n")]


def test_the_page_and_the_sources(index, queries):
    client = TestClient(web.create(Desk(None, index, queries)))
    assert "电商经营数据助手" in client.get("/").text and client.get("/health").json()["documents"] >= 90
    assert client.get("/entry/metric.income").json()["title"] == "收入，财务口径" and client.get("/entry/nope").status_code == 404


def test_a_question_comes_back_step_by_step(index, queries):
    chart = [("draw_chart", dict(title="每月收入", kind="line", sql="select month, income from ads_finance_monthly order by 1"))]
    client = TestClient(web.create(Desk(Scripted(LOOK, COUNT, chart, RIGHT), index, queries)))
    got = events(client.post("/ask", json=dict(question="2018 年 5 月的收入是多少？")))
    assert [e["kind"] for e in got] == ["model", "tool"]*3+["model", "check", "answer"] and got[-1]["value"] == "1148480.49"
    assert got[5]["result"]["chart"]["rows"]


def test_what_goes_wrong_is_said(index, queries):
    assert "密钥" in events(TestClient(web.create(Desk(None, index, queries))).post("/ask", json=dict(question="收入")))[0]["text"]
    silent = TestClient(web.create(Desk(Scripted(LOOK), index, queries)))
    assert events(silent.post("/ask", json=dict(question="收入")))[-1]["kind"] == "error"
    assert silent.post("/ask", json=dict(question="x"*301)).status_code == 422


def test_other_programs_can_use_the_tools(tools):
    async def talk():
        async with Client(server(tools)) as client:
            listed = {t.name: t for t in (await client.list_tools()).tools}
            assert set(listed) == {"search_docs", "get_lineage", "run_sql", "check_quality"} and listed["run_sql"].input_schema["required"] == ["sql"]
            found = json.loads((await client.call_tool("run_sql", dict(sql="select count(*) as n from dws_order"))).content[0].text)
            assert found["rows"] == [[99441]]
            refused = json.loads((await client.call_tool("run_sql", dict(sql="drop table dws_order"))).content[0].text)
            assert "error" in refused
    asyncio.run(talk())


def test_an_answer_without_a_number(index, queries):
    line = [answer(status="not_found", evidence=["rule.not_available"])]
    client = TestClient(web.create(Desk(Scripted([("search_docs", dict(query="有没有转化率"))], line), index, queries)))
    assert events(client.post("/ask", json=dict(question="转化率是多少？")))[-1]["status"] == "not_found"
