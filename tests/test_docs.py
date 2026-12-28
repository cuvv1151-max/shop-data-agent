import json
import shutil

import pytest

from shop import ROOT, docs
from test_lineage import copy


def test_every_entry_is_approved_and_agrees_with_the_data(con):
    entries = docs.read()
    assert len(entries) >= 90 and docs.doubtful(con) == {}
    assert all(e.text and e.title for e in entries)


@pytest.mark.parametrize("table, old, new, hit, spared", [
    ("ads_seller_board", "else 0.95 end", "else 0.90 end", "metric.seller_level", "metric.income"),
    ("ads_finance_monthly", "date '2017-07-01'", "date '2017-08-01'", "change.voucher_2017", "metric.freight"),
    ("dwd_order", "'canceled', 'unavailable'", "'canceled'", "rule.valid_order", "metric.delivery_days"),
    ("dwd_order_review", "review_answer_timestamp desc", "review_answer_timestamp", "metric.score", "metric.gmv"),
])
def test_when_the_sql_says_something_else_the_entries_about_it_need_a_look(tmp_path, table, old, new, hit, spared):
    copy(tmp_path, table, old, new)
    found = docs.changed(sql=tmp_path)
    assert hit in found and spared not in found and "SQL 改过" in found[hit][0]


def edited(folder, old, new, approve=False):
    """The documents with one sentence changed, approved by somebody who did not look or not at all."""
    shutil.copytree(docs.KNOWLEDGE, folder, dirs_exist_ok=True)
    path = next(p for p in folder.glob("*.md") if old in p.read_text(encoding="utf-8"))
    path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8", newline="\n")
    if approve:
        docs.approve(folder)
    return folder


def test_a_changed_sentence_needs_a_look(tmp_path, con):
    folder = edited(tmp_path, "A 级：准时率不低于 0.95", "A 级：准时率不低于 0.98")
    assert docs.doubtful(con, folder) == {"metric.seller_level": ["文字改过，还没有人核对"]}


def test_a_wrong_number_is_caught_even_when_somebody_approved_it(tmp_path, con):
    folder = edited(tmp_path, "where n <> 2961", "where n <> 3000", approve=True)
    assert docs.doubtful(con, folder) == {"rule.pay_join": ["和数据不符"]}


def test_a_new_entry_waits_for_somebody(tmp_path, con):
    folder = edited(tmp_path, "# 业务规则", "# 业务规则\n\n## rule.new：新规则\n来源：dws_order.goods\n随便写的。\n")
    assert list(docs.doubtful(con, folder)) == ["rule.new"]


def test_the_first_line_has_to_name_the_source(tmp_path):
    (tmp_path/"a.md").write_text("## rule.x：标题\n没有来源。\n", encoding="utf-8")
    with pytest.raises(ValueError, match="rule.x"):
        docs.read(tmp_path)


def test_the_sources_exist(queries):
    for e in docs.read():
        for source in e.sources:
            table, _, column = source.partition(".")
            assert table == "ops_task_run" or table in queries.columns and (not column or column in queries.columns[table]), (e.id, source)
    assert json.loads((ROOT/"knowledge"/"approved.json").read_text(encoding="utf-8")).keys() == {e.id for e in docs.read()}


def test_the_query_of_a_metric_is_run_too(tmp_path, con):
    entries = {e.id: e for e in docs.read()}
    aov = entries["metric.aov"]
    assert aov.example.startswith("select sum(goods) / count(*)") and aov.example in aov.text and "select" not in aov.prose
    assert sum(bool(e.example) for e in entries.values()) >= 20
    folder = edited(tmp_path, "select sum(goods) / count(*) from dws_order", "select sum(gods) / count(*) from dws_order", approve=True)
    assert docs.doubtful(con, folder) == {"metric.aov": ["取数语句跑不通"]}
