import re

import pytest

from shop import ROOT
from shop.lineage import Queries


def copy(folder, table=None, old="", new=""):
    """The SQL files in another folder, one of them changed."""
    for path in (ROOT/"sql").glob("*.sql"):
        text = path.read_text(encoding="utf-8")
        if path.stem == table:
            assert old in text
            text = text.replace(old, new, 1)
        (folder/path.name).write_text(text, encoding="utf-8")
    return Queries(folder)


def test_origin_follows_a_number_to_the_source(queries):
    assert queries.origin("ads_finance_monthly", "freight_income") == {("ods_order_items", "freight_value")}
    assert {t for t, _ in queries.origin("ads_finance_monthly", "income")} == {"ods_order_payments", "ods_orders"}


def test_impact_names_the_columns_that_change(queries):
    hit = queries.impact("ods_order_items", "price")
    assert set(hit) == {"dwd_order_item", "dws_order", "dws_seller_month", "ads_ops_daily", "ads_category_monthly", "ads_seller_board"}
    assert hit["ads_ops_daily"] == ["gmv", "aov"] and hit["ads_seller_board"] == ["goods"]


def test_a_filter_counts_as_impact_too(queries):
    assert "ads_pay_monthly" in queries.impact("dwd_order", "is_valid")
    assert "ads_finance_monthly" not in queries.impact("dwd_order", "is_valid")


def test_tables_come_after_those_they_read(queries):
    order = queries.order()
    assert all(order.index(r) < order.index(t) for t in order for r in queries.reads[t] if r in order) and len(order) == 20


def test_layout_and_comments_do_not_change_the_meaning(queries, tmp_path):
    other = copy(tmp_path, "ads_seller_board", "    m.orders,\n", "    m.orders,    -- 订单数\n\n")
    assert all(other.meaning("ads_seller_board", c) == queries.meaning("ads_seller_board", c) for c in queries.columns["ads_seller_board"])


def test_other_names_for_the_parts_do_not_change_the_meaning(queries, tmp_path):
    text = (ROOT/"sql"/"dws_buyer.sql").read_text(encoding="utf-8")
    other = copy(tmp_path, "dws_buyer", text, text.replace("ranked", "numbered").replace("from dws_order", "from dws_order as d"))
    assert other.meaning("dws_buyer", "second_date") == queries.meaning("dws_buyer", "second_date")
    order = (ROOT/"sql"/"dwd_order.sql").read_text(encoding="utf-8")
    swapped = copy(tmp_path, "dwd_order", order, order.replace("c.state", "o.order_status as state"))
    assert swapped.meaning("dwd_order", "state") != queries.meaning("dwd_order", "state")


def test_a_new_threshold_changes_only_its_column(queries, tmp_path):
    other = copy(tmp_path, "ads_seller_board", "else 0.95 end", "else 0.97 end")
    assert [c for c in queries.columns["ads_seller_board"] if other.meaning("ads_seller_board", c) != queries.meaning("ads_seller_board", c)] == ["level"]


def test_a_file_has_to_create_the_table_of_its_name(tmp_path):
    (tmp_path/"a.sql").write_text("create table b as select 1 as x", encoding="utf-8")
    with pytest.raises(ValueError, match=re.escape("a.sql")):
        Queries(tmp_path)
