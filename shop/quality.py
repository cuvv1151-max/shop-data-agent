"""Checks of the data: days that did not arrive in full, rows that are there twice, joins that find no partner, tables that came late.

    python -m shop.quality            # every check on the warehouse as built
"""
import datetime as dt
import random
import re

from .lineage import Queries

FIRST, LAST = dt.date(2017, 1, 5), dt.date(2018, 8, 21)     # before that a few test orders, after it the extract thins out
DUE = dt.time(7, 0)                                         # reports for a day are due at 7 o'clock the next morning
KEYS = {
    "ods_customers": "customer_id", "ods_sellers": "seller_id", "ods_products": "product_id", "ods_orders": "order_id",
    "ods_category_names": "product_category_name", "ods_order_items": "order_id, order_item_id",
    "ods_order_payments": "order_id, payment_sequential", "ods_order_reviews": "review_id, order_id",
    "dim_zip": "zip", "dim_customer": "customer_id", "dim_seller": "seller_id", "dim_product": "product_id",
    "dwd_order": "order_id", "dwd_order_item": "order_id, line", "dwd_order_pay": "order_id", "dwd_order_review": "order_id",
    "dwd_order_distance": "order_id", "dws_order": "order_id", "dws_buyer": "buyer_id", "dws_seller_month": "seller_id, month",
    "ads_ops_daily": "day", "ads_finance_monthly": "month", "ads_delivery_monthly": "month, state", "ads_repeat_monthly": "month",
    "ads_category_monthly": "month, category", "ads_seller_board": "month, seller_id", "ads_pay_monthly": "month, main_type",
    "ads_distance_monthly": "month, band",
}
RELATIONS = [   # (from, column, to, column, the lowest share that may find a partner)
    ("ods_orders", "customer_id", "ods_customers", "customer_id", .999),
    ("ods_order_items", "order_id", "ods_orders", "order_id", .999),
    ("ods_order_items", "product_id", "ods_products", "product_id", .999),
    ("ods_order_items", "seller_id", "ods_sellers", "seller_id", .999),
    ("ods_order_payments", "order_id", "ods_orders", "order_id", .999),
    ("ods_order_reviews", "order_id", "ods_orders", "order_id", .999),
    ("ods_products", "product_category_name", "ods_category_names", "product_category_name", .99),
    ("dim_customer", "zip", "dim_zip", "zip", .99),
    ("dwd_order", "zip", "dim_zip", "zip", .99),
    ("dim_seller", "zip", "dim_zip", "zip", .99),
    ("dwd_order", "order_id", "dwd_order_pay", "order_id", .999),
]
GAP_ORDERS, STATE_ORDERS = 60, 15       # orders that four earlier weeks had in the same hours, or in the same state, when none came


def finding(rule, table, text, **more):
    return dict(rule=rule, table=table, text=text, **more)


def unique(con, tables):
    for table in tables:
        if table in KEYS:
            extra, = con.execute(f"select count(*)-count(distinct ({KEYS[table]})) from {table}").fetchone()
            if extra:
                yield finding("重复数据", table, f"主键（{KEYS[table]}）重复，多出 {extra:,} 行", rows=extra, **when(con, table))


def when(con, table):
    """The days that repeated rows belong to, for the tables that hold orders."""
    if "order_id" not in KEYS[table]:
        return {}
    first, last, orders = con.execute(f"""
        with twice as (select order_id from {table} group by {KEYS[table]} having count(*) > 1)
        select min(o.order_purchase_timestamp::date), max(o.order_purchase_timestamp::date), count(distinct o.order_id)
        from ods_orders as o where o.order_id in (select order_id from twice)""").fetchone()
    return dict(first_day=str(first), last_day=str(last), orders=orders)


def joined(con, tables):
    for left, a, right, b, least in RELATIONS:
        if left in tables or right in tables:
            share, = con.execute(f"select avg(case when {a} in (select {b} from {right}) then 1.0 else 0 end) from {left} "
                                 f"where {a} is not null").fetchone()
            if share < least:
                yield finding("关联失败", left, f"{left}.{a} 只有 {share:.2%} 能在 {right}.{b} 里找到，正常应不低于 {least:.1%}"+side(con, left, a, right, b),
                              share=round(share, 4), other=right)


def side(con, left, a, right, b):
    """Which side of a failed match looks wrong: the keys are written differently here, or the other table lacks rows."""
    lost = f"from {left} where {a} not in (select {b} from {right} where {b} is not null)"
    short, long, rows = con.execute(f"select min(length({b}::varchar)), max(length({b}::varchar)), count(*) from {right}").fetchone()
    odd, n = con.execute(f"select mode(length({a}::varchar)), count(distinct {a}) {lost}").fetchone()
    if short == long and odd not in (None, short):
        return f"；找不到的大多是 {odd} 位，{right}.{b} 都是 {short} 位，是 {left}.{a} 的写法不对"
    some = "、".join(str(x) for x, in con.execute(f"select distinct {a} {lost} order by 1 limit 3").fetchall())
    return f"；找不到的有 {n:,} 个取值（例如 {some}），写法没有问题，{right} 现在有 {rows:,} 行，更像是它缺了一部分"


def complete(con, tables):
    """Days without orders, long stretches of a day without orders, and large states without orders."""
    if not {"ods_orders", "dwd_order"} & set(tables):
        return
    table = "ods_orders"
    con.execute(f"""create or replace temp table came as
        select o.order_purchase_timestamp as t, o.order_purchase_timestamp::date as d, c.customer_state as state
        from ods_orders as o left join ods_customers as c on o.customer_id = c.customer_id
        where o.order_purchase_timestamp::date between date '{FIRST-dt.timedelta(28)}' and date '{LAST}'""")
    days = f"(select unnest(generate_series(date '{FIRST}', date '{LAST}', interval 1 day))::date as d)"
    for d, in con.execute(f"select d from {days} where d not in (select d from came) order by d").fetchall():
        yield finding("数据缺失", table, f"{d} 一单都没有", day=str(d))
    gaps = con.execute(f"""
        with marks as (select d, t from came where hour(t) >= 8 union all select distinct d, d+interval 8 hour from came
                       union all select distinct d, d+interval 24 hour from came),
        gaps as (select d, t as a, lead(t) over (partition by d order by t) as b from marks),
        long as (select d, a, b, (select count(*)/4.0 from came where came.d in (gaps.d-7, gaps.d-14, gaps.d-21, gaps.d-28)
                 and came.t-came.d::timestamp between gaps.a-gaps.d::timestamp and gaps.b-gaps.d::timestamp) as usual
                 from gaps where d >= date '{FIRST}' and b-a >= interval 2 hour)
        select * from long where usual >= {GAP_ORDERS} order by d, a""").fetchall()
    for d, a, b, usual in gaps:
        yield finding("数据缺失", table, f"{d} 的 {a:%H:%M} 到 {'24:00' if b.date() > d else format(b, '%H:%M')} 一单都没有，"
                      f"前四周同一时段平均 {usual:.0f} 单", day=str(d), usual=float(usual))
    states = con.execute(f"""
        with n as (select d, state, count(*) as n from came group by d, state),
        grid as (select d.d, s.state from (select distinct d from came) as d cross join (select distinct state from came) as s),
        none as (select g.d, g.state, (select sum(n.n)/4.0 from n where n.state = g.state and n.d in (g.d-7, g.d-14, g.d-21, g.d-28)) as usual
                 from grid as g anti join n on n.d = g.d and n.state = g.state where g.d >= date '{FIRST}')
        select * from none where usual >= {STATE_ORDERS} order by d, state""").fetchall()
    for d, state, usual in states:
        yield finding("数据缺失", table, f"{d} 没有 {state} 州的订单，前四周同一天平均 {usual:.0f} 单", day=str(d), state=state, usual=float(usual))


def late(con, tables):
    for task, day, due, finished in con.execute("""select task, biz_date, due_at, finished_at from ops_task_run
            where finished_at > due_at order by finished_at""").fetchall():
        if task in tables:
            yield finding("产出延迟", task, f"{day} 的 {task} 在 {finished:%m-%d %H:%M} 才跑完，应在 {due:%m-%d %H:%M} 前", day=str(day),
                          finished=str(finished))


def balanced(con, tables):
    """The same money in the source and in the wide order table."""
    for left, a, right, b in [("ods_order_items", "price", "dws_order", "goods"), ("ods_order_items", "freight_value", "dws_order", "freight"),
                              ("ods_order_payments", "payment_value", "dws_order", "paid")]:
        if right in tables:
            x, y = (con.execute(f"select sum({c}) from {t}").fetchone()[0] for t, c in ((left, a), (right, b)))
            if x != y:
                yield finding("上下游对不上", right, f"{left}.{a} 合计 {x:,}，{right}.{b} 合计 {y:,}，差 {y-x:,}", difference=float(y-x))


RULES = dict(重复数据=unique, 关联失败=joined, 数据缺失=complete, 产出延迟=late, 上下游对不上=balanced)


def check(con, table=None, day=None, queries=None):
    """All findings, or those for one table and everything it is made from; `day` keeps the ones that concern that day or month."""
    tables = set(KEYS) if table is None else {table} | (queries or Queries()).upstream(table)
    found = [f for rule in RULES.values() for f in rule(con, tables)]
    return [f for f in found if concerns(f, *period(day))] if day else found


def period(text):
    """The first and the last day of "2018-08-09" or "2018-08"."""
    text = str(text).strip()
    if re.fullmatch(r"\d{4}-\d{2}", text):
        first = dt.date.fromisoformat(text+"-01")
        return first, (first+dt.timedelta(31)).replace(day=1)-dt.timedelta(1)
    return (dt.date.fromisoformat(text),)*2


def concerns(f, first, last):
    """Whether a finding is about these days. One without a day concerns every day."""
    start, end = f.get("day") or f.get("first_day"), f.get("day") or f.get("last_day")
    return start is None or start <= str(last) and str(first) <= end


def schedule(con, queries, days=30, seed=20180821):
    """The log of the nightly runs. It is made up, since the data come without one: tasks start after those they read from."""
    rng, rows = random.Random(seed), []
    size = {t: con.execute(f"select count(*) from {t}").fetchone()[0] for t in KEYS}
    for k in range(days):
        day = LAST-dt.timedelta(days-1-k)
        night, end = dt.datetime.combine(day+dt.timedelta(1), dt.time(0, 20)), {}
        for task in [t for t in KEYS if t.startswith("ods_")]+queries.order():
            start = max([night+dt.timedelta(minutes=rng.uniform(0, 30))]+[end[t] for t in queries.reads.get(task, []) if t in end])
            end[task] = start+dt.timedelta(minutes=rng.uniform(4, 25))
            rows.append((task, day, dt.datetime.combine(day+dt.timedelta(1), DUE), end[task].replace(microsecond=0), size[task]))
    con.execute("create table ops_task_run (task varchar, biz_date date, due_at timestamp, finished_at timestamp, total_rows bigint)")
    con.executemany("insert into ops_task_run values (?, ?, ?, ?, ?)", rows)


if __name__ == "__main__":
    import duckdb
    from .build import DB
    with duckdb.connect(str(DB), read_only=True) as con:
        found = check(con)
        for f in found:
            print(f"{f['rule']}  {f['table']}：{f['text']}")
        print(f"{len(found)} 个问题")
