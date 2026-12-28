"""The numbers in the reports, checked against the source tables."""
from shop.compare import compare


def one(con, sql):
    return con.execute(sql).fetchone()


def test_the_reports_did_not_change_when_the_repeated_work_was_merged():
    result = compare(times=1)
    assert len(result["tables"]) == 8
    assert all(t["only_before"] == t["only_after"] == 0 and t["rows"] for t in result["tables"].values())
    assert len(result["repeated_pieces"]) == 3 and not result["repeated_pieces_after"]


def test_orders_paid_in_several_parts_count_once(con):
    right, source = one(con, "select (select sum(paid) from dws_order), (select sum(payment_value) from ods_order_payments)")
    assert right == source
    doubled, once = one(con, """select sum(i.price), (select sum(price) from ods_order_items)
        from ods_order_items i join ods_order_payments p using (order_id)""")
    assert doubled > 1.01*float(once)       # what a direct join would have given


def test_every_order_is_there_once(con):
    assert one(con, "select count(*), count(distinct order_id), (select count(*) from ods_orders) from dws_order") == (99441,)*3


def test_one_person_keeps_one_number(con):
    customers, people, again = one(con, "select count(customer_id), count(distinct buyer_id), (select sum(repeat_buyers) from ads_repeat_monthly) from dim_customer")
    assert (customers, people) == (99441, 96096) and again > 0


def test_a_parcel_on_the_promised_day_is_on_time(con):
    n, on_time = one(con, "select count(*), sum(is_on_time::int) from dwd_order where is_delivered and delivered_date = promised_date")
    assert n == on_time == 1292


def test_gmv_changes_its_rule_with_the_new_year(con):
    rows = con.execute("""select order_date >= date '2018-01-01', sum(goods), sum(goods) filter (is_valid),
        (select sum(gmv) from ads_ops_daily a where (a.day >= date '2018-01-01') = (o.order_date >= date '2018-01-01'))
        from dws_order o group by 1, o.order_date >= date '2018-01-01' order by 1""").fetchall()
    (_, everything, valid, before), (_, _, valid_2018, after) = rows
    assert before == everything > valid and after == valid_2018
