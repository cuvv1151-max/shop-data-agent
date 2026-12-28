import pytest

from shop import faults, quality


def test_no_alarm_on_the_data_as_they_are(con):
    assert quality.check(con) == []


@pytest.mark.parametrize("fault, how, rule, table", [
    ("half_day", dict(day="2018-03-14"), "数据缺失", "ods_orders"),
    ("no_state", dict(day="2018-02-20", state="SP"), "数据缺失", "ods_orders"),
    ("twice", dict(table="ods_order_items", first="2018-01-09"), "重复数据", "ods_order_items"),
    ("twice", dict(table="ods_order_reviews", first="2018-04-10", last="2018-04-12"), "重复数据", "ods_order_reviews"),
    ("short_zip", {}, "关联失败", "dwd_order"),
    ("names_cut", dict(keep=40), "关联失败", "ods_products"),
    ("zips_cut", dict(start="3"), "关联失败", "dwd_order"),
    ("late", dict(task="dim_customer", day="2018-08-03", clock="08:15"), "产出延迟", "dim_customer"),
])
def test_a_fault_is_found_at_its_source(fault, how, rule, table):
    with faults.connect(fault, **how) as con:
        found = quality.check(con)
        assert (rule, table) in {(f["rule"], f["table"]) for f in found}
        if "day" in how:
            assert any(f.get("day") == how["day"] for f in found)
            assert not any("day" in f for f in quality.check(con, day="2017-12-05"))


def test_only_the_table_and_what_it_is_made_from():
    with faults.connect("twice", table="ods_order_reviews", first="2018-04-10") as broken:
        assert quality.check(broken, "ads_seller_board") and not quality.check(broken, "dwd_order_pay")
