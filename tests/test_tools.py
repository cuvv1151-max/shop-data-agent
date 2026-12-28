import json

import pytest

from shop import build, tools as module
from shop.tools import ROWS, schema


@pytest.mark.parametrize("sql", ["drop table ods_orders", "create table x as select 1", "select 1; select 2", "attach 'x.db'", "insert into ods_orders select * from ods_orders",
                                 "set enable_external_access = true", "copy ods_orders to 'x.csv'", "pragma database_list", "install httpfs"])
def test_only_queries_are_run(tools, sql):
    assert "error" in tools.run_sql(sql)


@pytest.mark.parametrize("sql", ["select * from read_csv('{path}')", "select * from read_text('{path}')", "select * from '{path}'"])
def test_no_other_file_can_be_read(tools, sql, tmp_path):
    (tmp_path/"secret.csv").write_text("a\n1\n")
    assert "error" in tools.run_sql(sql.format(path=(tmp_path/"secret.csv").as_posix()))


def test_the_file_on_disk_stays_as_it_is(tools):
    before = build.DB.stat().st_mtime_ns
    tools.run_sql("select count(*) from dws_order")
    assert build.DB.stat().st_mtime_ns == before


def test_long_results_are_cut(tools):
    out = tools.run_sql("select order_id from dws_order")
    assert len(out["rows"]) == ROWS and "只显示" in out["note"]


def test_a_mistake_comes_back_as_text(tools):
    assert "ads_finance_monthly" in tools.run_sql("select income from ads_finance_month")["error"]
    assert "error" in tools.run_sql("selec 1")


def test_a_query_that_never_ends_is_stopped(tools, monkeypatch):
    monkeypatch.setattr(module, "SECONDS", .5)
    assert "停下" in tools.run_sql("select sum(a.range * b.range) from range(10000000) a, range(1000000) b")["error"]
    assert tools.run_sql("select 1 as x")["rows"] == [[1]]


def test_lineage(tools):
    out = tools.call("get_lineage", '{"table": "ods_order_reviews", "direction": "down"}')
    assert out["reports"] == ["ads_seller_board"]
    assert tools.call("get_lineage", '{"table": "ads_ops_daily", "direction": "up", "column": "gmv"}')["columns"]["gmv"]
    assert "没有表" in tools.get_lineage("nope", "up")["error"] and "没有字段" in tools.get_lineage("dws_order", "up", "nope")["error"]


def test_quality(tools):
    assert tools.check_quality()["problems"] == "没有发现问题"
    assert "error" in tools.check_quality(day="8 月 9 日") and "error" in tools.check_quality("nope")


def test_a_chart_needs_two_columns(tools):
    assert "error" in tools.draw_chart("x", "bar", "select 1 as a")
    assert tools.draw_chart("x", "bar", "select state, count(*) as n from dws_order group by 1")["chart"]["columns"] == ["state", "n"]


@pytest.mark.parametrize("name, arguments", [("run_sql", "not json"), ("run_sql", "[1]"), ("run_sql", "{}"), ("nope", "{}"), ("final_answer", "{}"), ("get_lineage", '{"table": "dws_order"}')])
def test_bad_calls_do_not_raise(tools, name, arguments):
    assert "error" in tools.call(name, arguments)


def test_results_are_plain_data(tools):
    json.dumps(tools.run_sql("select order_date, goods, is_valid, ordered_at from dws_order join dwd_order using (order_id, order_date, is_valid) limit 3"))


def test_the_schema_names_every_table(con, queries):
    text = schema(con)
    assert all(f"{t}(" in text for t in queries.columns)
