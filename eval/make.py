"""The questions and their answers. Every number is computed twice, from the reports and straight from the source tables, by queries
written separately; a question whose two answers differ is refused. Rules and causes come from the documents, tables from the lineage.

    python -m eval.make          # eval/dev.jsonl and eval/test.jsonl
"""
import json
import re
from pathlib import Path

from shop.faults import connect
from shop.lineage import Queries

HERE = Path(__file__).resolve().parent
SRC = """with o as (select o.*, c.customer_unique_id as who, c.customer_state as st, order_purchase_timestamp::date as od,
    order_delivered_customer_date::date as dd, order_estimated_delivery_date::date as ed from ods_orders o join ods_customers c using (customer_id)),
  i as (select order_id, sum(price) as g, sum(freight_value) as f, count(*) as n, count(distinct seller_id) as s from ods_order_items group by 1),
  p as (select order_id, sum(payment_value) as v, sum(payment_value) filter (payment_type = 'voucher') as vo, max(payment_installments) as k,
        arg_max(payment_type, payment_value * 1000 - payment_sequential) as t from ods_order_payments group by 1),
  r as (select order_id, arg_max(review_score, review_answer_timestamp) as sc from ods_order_reviews group by 1),
  live as (select * from o where order_status not in ('canceled', 'unavailable')),
  got as (select * from o where order_status = 'delivered' and dd is not null)
"""
DAY = lambda column, a, b=None: f"strftime({column}, '%Y-%m') between '{a}' and '{b or a}'"

DEV, TEST = [], []


def add(where, kind, question, docs, *, value=None, causes=None, tables=None, status="answered", fault=None, said=()):
    """docs: what may be named as the source of the answer; one of them has to be. said: queries for the numbers that the question
    itself mentions, in their order."""
    where.append(dict(id=f"{'d' if where is DEV else 't'}{len(where)+1:02}", kind=kind, question=question, docs=docs.split(),
                      value=value, causes=causes, tables=tables, status=status, fault=fault, said=list(said)))


def number(how, report, source):
    """how: count, money, average or rate; how close an answer has to be stands in eval/score.py."""
    return dict(type=how, sql=report, again=source)


def name(report, source, *accepted, refused=None):
    """A name that two queries agree on, and the ways to write it."""
    return dict(type="words", sql=report, again=source, accepted=list(accepted), refused=refused)


def words(*accepted, refused=None):
    return dict(type="words", accepted=list(accepted), refused=refused)


def day(it):
    return dict(type="date", gold=it)


def yes(it=True):
    return dict(type="yesno", gold="是" if it else "否")


def why(*need, also=()):
    """Causes that have to be named, and causes that may be."""
    return dict(need=list(need), also=list(also))


def one_of(*causes):
    return dict(any=list(causes), also=[])


def at(*tables):
    """The table where the trouble starts, and no other."""
    return list(tables)


# ---------------------------------------------------------------- 1 算指标

add(DEV, "算指标", "2018 年 2 月的复购率是多少？", "metric.repeat_rate table.ads_repeat_monthly", value=number("rate",
    "select repeat_rate from ads_repeat_monthly where month = date '2018-02-01'",
    SRC+f", b as (select who, od, row_number() over (partition by who order by od, order_id) as k from live), f as (select who, min(od) as a, min(od) filter (k = 2) as b from b group by 1) select avg(case when b <= a + 90 then 1.0 else 0 end) from f where {DAY('a', '2018-02')}"))
add(DEV, "算指标", "2018 年上半年，里约州（RJ）的准时率是多少？", "metric.on_time_rate table.ads_delivery_monthly rule.ratio", value=number("rate",
    "select sum(on_time_orders) / sum(delivered_orders) from ads_delivery_monthly where state = 'RJ' and month between date '2018-01-01' and date '2018-06-01'",
    SRC+f"select avg(case when dd <= ed then 1.0 else 0 end) from got where st = 'RJ' and {DAY('dd', '2018-01', '2018-06')}"))
add(DEV, "算指标", "2017 年 8 月的客单价是多少？", "metric.aov table.ads_ops_daily", value=number("average",
    "select sum(goods) / count(*) from dws_order where is_valid and order_date between date '2017-08-01' and date '2017-08-31'",
    SRC+f"select sum(coalesce(g, 0)) / count(*) from live left join i using (order_id) where {DAY('od', '2017-08')}"))
add(DEV, "算指标", "2018 年 6 月一共有多少个客户下过单？", "metric.buyers rule.buyer_id", value=number("count",
    "select count(distinct buyer_id) from dws_order where order_date between date '2018-06-01' and date '2018-06-30'",
    SRC+f"select count(distinct who) from o where {DAY('od', '2018-06')}"))
add(DEV, "算指标", "2018 年 5 月的收入是多少？", "metric.income table.ads_finance_monthly", value=number("money",
    "select income from ads_finance_monthly where month = date '2018-05-01'",
    SRC+f"select sum(coalesce(v, 0)) - sum(coalesce(vo, 0)) from got left join p using (order_id) where {DAY('dd', '2018-05')}"))
add(DEV, "算指标", "2018 年 3 月，运动休闲这个品类卖了多少钱？", "metric.category_goods table.ads_category_monthly", value=number("money",
    "select goods from ads_category_monthly where month = date '2018-03-01' and category_zh = '运动休闲'",
    SRC+f"select sum(x.price) from ods_order_items x join live using (order_id) join ods_products q using (product_id) join ods_category_names n using (product_category_name) where n.product_category_name_english = 'sports_leisure' and {DAY('od', '2018-03')}"))
add(DEV, "算指标", "2018 年 4 月下单的有效订单里，用 boleto 付款的占多少？", "metric.pay_share rule.pay_types table.ads_pay_monthly rule.valid_order", value=number("rate",
    "select sum(orders) filter (main_type = 'boleto') / sum(orders) from ads_pay_monthly where month = date '2018-04-01'",
    SRC+f"select avg(case when t = 'boleto' then 1.0 else 0 end) from live join p using (order_id) where {DAY('od', '2018-04')}"))
add(DEV, "算指标", "2018 年 6 月签收的订单，全国平均几天送到？", "metric.delivery_days table.ads_delivery_monthly rule.ratio", value=number("average",
    "select avg(delivery_days) from dws_order where is_delivered and delivered_date between date '2018-06-01' and date '2018-06-30'",
    SRC+f"select avg(dd - od) from got where {DAY('dd', '2018-06')}"))
add(DEV, "算指标", "2018 年 2 月签收的订单里，有评价的占多少？", "metric.review_rate", value=number("rate",
    "select avg(case when score is not null then 1.0 else 0 end) from dws_order where is_delivered and delivered_date between date '2018-02-01' and date '2018-02-28'",
    SRC+f"select avg(case when sc is not null then 1.0 else 0 end) from got left join r using (order_id) where {DAY('dd', '2018-02')}"))
add(DEV, "算指标", "用同一种算法比，也就是都不算取消和缺货的订单，2018 年 6 月的 GMV 比 2017 年 6 月多多少？", "metric.gmv change.gmv_2018 runbook.compare_periods rule.valid_order", value=number("money",
    "select sum(goods) filter (order_date >= date '2018-01-01') - sum(goods) filter (order_date < date '2018-01-01') from dws_order where is_valid and strftime(order_date, '%Y-%m') in ('2017-06', '2018-06')",
    SRC+"select sum(case when od >= date '2018-06-01' then g else -g end) from live join i using (order_id) where strftime(od, '%Y-%m') in ('2017-06', '2018-06')"))

add(TEST, "算指标", "2018 年 3 月的复购率是多少？", "metric.repeat_rate table.ads_repeat_monthly", value=number("rate",
    "select repeat_rate from ads_repeat_monthly where month = date '2018-03-01'",
    SRC+f", b as (select who, od, row_number() over (partition by who order by od, order_id) as k from live), f as (select who, min(od) as a, min(od) filter (k = 2) as b from b group by 1) select avg(case when b <= a + 90 then 1.0 else 0 end) from f where {DAY('a', '2018-03')}"))
add(TEST, "算指标", "2017 年全年，全国的准时率是多少？", "metric.on_time_rate table.ads_delivery_monthly rule.ratio", value=number("rate",
    "select sum(on_time_orders) / sum(delivered_orders) from ads_delivery_monthly where month between date '2017-01-01' and date '2017-12-01'",
    SRC+f"select avg(case when dd <= ed then 1.0 else 0 end) from got where {DAY('dd', '2017-01', '2017-12')}"))
add(TEST, "算指标", "2018 年二季度，圣保罗州（SP）的客单价是多少？", "metric.aov table.dws_order", value=number("average",
    "select sum(goods) / count(*) from dws_order where is_valid and state = 'SP' and order_date between date '2018-04-01' and date '2018-06-30'",
    SRC+f"select sum(coalesce(g, 0)) / count(*) from live left join i using (order_id) where st = 'SP' and {DAY('od', '2018-04', '2018-06')}"))
add(TEST, "算指标", "2018 年上半年下的单，差评率是多少？", "metric.bad_rate", value=number("rate",
    "select avg(case when score <= 2 then 1.0 else 0 end) from dws_order where score is not null and order_date between date '2018-01-01' and date '2018-06-30'",
    SRC+f"select avg(case when sc in (1, 2) then 1.0 else 0 end) from o join r using (order_id) where {DAY('od', '2018-01', '2018-06')}"))
add(TEST, "算指标", "2018 年 7 月，下过单的客户有多少个？", "metric.buyers rule.buyer_id", value=number("count",
    "select count(distinct buyer_id) from dws_order where order_date between date '2018-07-01' and date '2018-07-31'",
    SRC+f"select count(distinct who) from o where {DAY('od', '2018-07')}"))
add(TEST, "算指标", "2018 年 1 月运营口径的 GMV 是多少？", "metric.gmv table.ads_ops_daily change.gmv_2018", value=number("money",
    "select sum(gmv) from ads_ops_daily where day between date '2018-01-01' and date '2018-01-31'",
    SRC+f"select sum(g) from live join i using (order_id) where {DAY('od', '2018-01')}"))
add(TEST, "算指标", "2018 年 4 月的收入是多少？", "metric.income table.ads_finance_monthly", value=number("money",
    "select income from ads_finance_monthly where month = date '2018-04-01'",
    SRC+f"select sum(coalesce(v, 0)) - sum(coalesce(vo, 0)) from got left join p using (order_id) where {DAY('dd', '2018-04')}"))
add(TEST, "算指标", "美妆健康这个品类，2018 年 5 月卖了多少钱？", "metric.category_goods table.ads_category_monthly", value=number("money",
    "select goods from ads_category_monthly where month = date '2018-05-01' and category_zh = '美妆健康'",
    SRC+f"select sum(x.price) from ods_order_items x join live using (order_id) join ods_products q using (product_id) join ods_category_names n using (product_category_name) where n.product_category_name_english = 'health_beauty' and {DAY('od', '2018-05')}"))
add(TEST, "算指标", "2018 年 6 月下单的有效订单，有多大比例是用信用卡付的？", "metric.pay_share rule.pay_types table.ads_pay_monthly", value=number("rate",
    "select sum(orders) filter (main_type = 'credit_card') / sum(orders) from ads_pay_monthly where month = date '2018-06-01'",
    SRC+f"select avg(case when t = 'credit_card' then 1.0 else 0 end) from live join p using (order_id) where {DAY('od', '2018-06')}"))
add(TEST, "算指标", "2018 年 2 月整体的分期率是多少？", "metric.installment_rate table.ads_pay_monthly", value=number("rate",
    "select avg(case when installments > 1 then 1.0 else 0 end) from dws_order where is_valid and main_type is not null and order_date between date '2018-02-01' and date '2018-02-28'",
    SRC+f"select avg(case when k > 1 then 1.0 else 0 end) from live join p using (order_id) where {DAY('od', '2018-02')}"))
add(TEST, "算指标", "2018 年 6 月有多少个活跃卖家？", "metric.active_sellers table.dws_seller_month", value=number("count",
    "select count(*) from dws_seller_month where month = date '2018-06-01'",
    SRC+f"select count(distinct x.seller_id) from ods_order_items x join live using (order_id) where {DAY('od', '2018-06')}"))
add(TEST, "算指标", "2018 年 5 月的 A 级卖家，如果还按 4 月以前的老标准评，会有多少个？", "metric.seller_level change.level_2018", value=number("count",
    "select count(*) from ads_seller_board where month = date '2018-05-01' and on_time_rate >= 0.90 and score >= 4",
    SRC+f", m as (select x.seller_id, count(*) as n, round(avg(case when order_status = 'delivered' and dd is not null then (dd <= ed)::int end), 4) as ok, round(avg(sc), 2) as s from (select distinct seller_id, order_id from ods_order_items) x join live using (order_id) left join r using (order_id) where {DAY('od', '2018-05')} group by 1) select count(*) from m where n >= 10 and ok >= 0.9 and s >= 4"))
add(TEST, "算指标", "2018 年 3 月签收的订单，全国平均要几天送到？", "metric.delivery_days table.ads_delivery_monthly rule.ratio", value=number("average",
    "select avg(delivery_days) from dws_order where is_delivered and delivered_date between date '2018-03-01' and date '2018-03-31'",
    SRC+f"select avg(dd - od) from got where {DAY('dd', '2018-03')}"))
add(TEST, "算指标", "2018 年一季度签收的订单里，配送距离 1000 公里以上的，准时率是多少？", "metric.distance metric.on_time_rate table.ads_distance_monthly rule.ratio", value=number("rate",
    "select avg(is_on_time::int) from dws_order o join dwd_order_distance d using (order_id) where is_delivered and km >= 1000 and delivered_date between date '2018-01-01' and date '2018-03-31'",
    SRC+f""", z as (select geolocation_zip_code_prefix as z, round(avg(geolocation_lat), 4) as la, round(avg(geolocation_lng), 4) as ln from ods_geolocation group by 1)
    select avg((dd <= ed)::int) from got join ods_order_items x on x.order_id = got.order_id and x.order_item_id = 1 join ods_customers cu using (customer_id) join ods_sellers se on se.seller_id = x.seller_id
    join z a on a.z = lpad(cu.customer_zip_code_prefix, 5, '0') join z b on b.z = lpad(se.seller_zip_code_prefix, 5, '0')
    where 6371 * acos(least(1, sin(radians(a.la)) * sin(radians(b.la)) + cos(radians(a.la)) * cos(radians(b.la)) * cos(radians(a.ln - b.ln)))) >= 999.95 and {DAY('dd', '2018-01', '2018-03')}"""))
add(TEST, "算指标", "2018 年 3 月的取消率是多少？", "metric.cancel_rate table.ads_ops_daily", value=number("rate",
    "select 1 - sum(valid_orders) / sum(orders) from ads_ops_daily where day between date '2018-03-01' and date '2018-03-31'",
    SRC+f"select avg(case when order_status in ('canceled', 'unavailable') then 1.0 else 0 end) from o where {DAY('od', '2018-03')}"))
add(TEST, "算指标", "2017 年下半年，平均每个有效订单有几件商品？", "metric.items_per_order", value=number("average",
    "select sum(items) / count(*) from dws_order where is_valid and order_date between date '2017-07-01' and date '2017-12-31'",
    SRC+f"select sum(coalesce(n, 0)) / count(*) from live left join i using (order_id) where {DAY('od', '2017-07', '2017-12')}"))
add(TEST, "算指标", "2018 年 7 月来了多少新客？", "metric.new_buyers table.ads_repeat_monthly", value=number("count",
    "select new_buyers from ads_repeat_monthly where month = date '2018-07-01'",
    SRC+f", f as (select who, min(od) as a from live group by 1) select count(*) from f where {DAY('a', '2018-07')}"))
add(TEST, "算指标", "2018 年上半年的有效订单里，一单包含两个或更多卖家的占多少？", "metric.multi_seller rule.seller_share", value=number("rate",
    "select avg(case when sellers >= 2 then 1.0 else 0 end) from dws_order where is_valid and order_date between date '2018-01-01' and date '2018-06-30'",
    SRC+f"select avg(case when s >= 2 then 1.0 else 0 end) from live left join i using (order_id) where {DAY('od', '2018-01', '2018-06')}"))
add(TEST, "算指标", "2018 年 5 月签收的订单，九成在多少天以内送到？要全国的数。", "metric.p90_days table.ads_delivery_monthly", value=number("count",
    "select quantile_disc(delivery_days, 0.9) from dws_order where is_delivered and delivered_date between date '2018-05-01' and date '2018-05-31'",
    SRC+f"select min(x) from (select dd - od as x, cume_dist() over (order by dd - od) as c from got where {DAY('dd', '2018-05')}) where c >= 0.9"))
add(TEST, "算指标", "把 2017 年 11 月和 2018 年 5 月的 GMV 都按不含取消和缺货来算，2018 年 5 月比 2017 年 11 月少多少？", "metric.gmv change.gmv_2018 runbook.compare_periods", value=dict(number("money",
    "select sum(goods) filter (order_date < date '2018-01-01') - sum(goods) filter (order_date >= date '2018-01-01') from dws_order where is_valid and strftime(order_date, '%Y-%m') in ('2017-11', '2018-05')",
    SRC+"select sum(case when od < date '2018-01-01' then g else -g end) from live join i using (order_id) where strftime(od, '%Y-%m') in ('2017-11', '2018-05')"), sign="any"))

# ---------------------------------------------------------------- 2 查规则和口径

add(DEV, "查规则", "运营日报里的 GMV 包含运费吗？", "metric.gmv metric.freight table.ads_ops_daily runbook.gmv_vs_income", value=yes(False))
add(DEV, "查规则", "从哪一天开始，运营日报的 GMV 不再算已取消的订单？", "change.gmv_2018 metric.gmv", value=day("2018-01-01"))
add(DEV, "查规则", "源数据里没有品类的商品，报表里归到哪一类？", "rule.category_missing", value=words("unknown", "未分类"))
add(DEV, "查规则", "报表里的金额是什么货币？", "rule.currency", value=words("雷亚尔", "BRL", "R\\$"))
add(DEV, "查规则", "卖家要评上 B 级，平均评分最低要几分？", "metric.seller_level", value=dict(type="count", gold=3))
add(DEV, "查规则", "一个订单用了两种方式付款，支付月报里算在哪一种？", "metric.pay_share table.dwd_order_pay table.ads_pay_monthly", value=words("金额.{0,4}(大|高|多)", "(较|最|更)(大|高|多)"))

add(TEST, "查规则", "财务月报的收入里包含运费吗？", "metric.income metric.freight table.ads_finance_monthly runbook.gmv_vs_income", value=yes())
add(TEST, "查规则", "2018 年 3 月下单、后来取消了的订单，算不算进运营日报的 GMV？", "metric.gmv change.gmv_2018 table.ads_ops_daily", value=yes(False))
add(TEST, "查规则", "我们的复购率，看的是首单以后多少天之内有没有再下单？", "metric.repeat_rate table.ads_repeat_monthly", value=dict(type="count", gold=90))
add(TEST, "查规则", "财务月报的收入是从哪一天开始扣代金券的？", "change.voucher_2017 metric.income metric.voucher runbook.gmv_vs_income", value=day("2017-07-01"))
add(TEST, "查规则", "卖家想在 2018 年 5 月评上 A 级，准时率至少要到多少？", "metric.seller_level change.level_2018", value=dict(type="rate", gold=.95))
add(TEST, "查规则", "承诺 5 月 10 日送到，客户 5 月 10 日晚上签收的，算准时还是算迟到？", "rule.on_time_day metric.on_time_rate", value=words("准时", refused="(?<!不)(?<!不算)(?<!不是)迟到|不准时|延误"))
add(TEST, "查规则", "数有多少个不同的客户，应该用哪个字段？", "rule.buyer_id metric.buyers table.dim_customer", value=words("buyer_id", "customer_unique_id"))
add(TEST, "查规则", "一个订单有好几条评价，报表用的是哪一条的分数？", "rule.review_latest metric.score table.dwd_order_review", value=words("最后", "最晚", "最新", "最近"))
add(TEST, "查规则", "一个月至少要有多少个有效订单，卖家才会出现在卖家看板里？", "metric.seller_level table.ads_seller_board", value=dict(type="count", gold=10))
add(TEST, "查规则", "每天的报表最晚应该在第二天几点前跑完？", "runbook.late table.ops_task_run", value=words(r"^\D*0?7\D*(00\D*)*$", "七点"))
add(TEST, "查规则", "数据可以放心用到哪一天为止？", "rule.date_range", value=day("2018-08-21"))
add(TEST, "查规则", "一单里买了两个品类的东西，品类月报会在这两个品类里各算一单吗？", "metric.category_orders table.ads_category_monthly", value=yes())

# ---------------------------------------------------------------- 3 报表对不上

FOUR = ("统计日期不同", "是否只算已签收", "是否含运费", "是否扣代金券")
GMV = lambda month: f"select sum(gmv) from ads_ops_daily where {DAY('day', month)}"
ORDERS = lambda month, what="orders": f"select sum({what}) from ads_ops_daily where {DAY('day', month)}"
INCOME = lambda month, what="income": f"select {what} from ads_finance_monthly where {DAY('month', month)}"
add(DEV, "报表对不上", "2018 年 3 月，运营日报的 GMV 加起来是 981,051，财务月报的收入却是 1,023,513。为什么不一样？把原因都列出来。",
    "runbook.gmv_vs_income metric.gmv metric.income rule.which_date", causes=why(*FOUR, also=["付款与应付有差"]), said=[GMV("2018-03"), INCOME("2018-03")])
add(DEV, "报表对不上", "2018 年 6 月财务月报的收入里，有多少钱是运费？", "metric.freight metric.income table.ads_finance_monthly runbook.gmv_vs_income", value=number("money",
    "select freight_income from ads_finance_monthly where month = date '2018-06-01'",
    SRC+f"select sum(f) from got join i using (order_id) where {DAY('dd', '2018-06')}"))
add(DEV, "报表对不上", "品类月报里 2018 年 5 月各品类的订单数加起来有 6,904，可运营日报那个月的有效订单只有 6,833。为什么会多出来？", "metric.category_orders table.ads_category_monthly", causes=why("同一对象重复计入"),
    said=["select sum(orders) from ads_category_monthly where month = date '2018-05-01'", ORDERS("2018-05", "valid_orders")])
add(DEV, "报表对不上", "2018 年 3 月，履约月报里各州准时率取平均是 0.853，算出来的全国准时率是 0.869。差在哪里？", "rule.ratio metric.on_time_rate table.ads_delivery_monthly", causes=why("比率直接取平均"),
    said=["select round(avg(on_time_rate), 3) from ads_delivery_monthly where month = date '2018-03-01'",
          "select round(sum(on_time_orders) / sum(delivered_orders), 3) from ads_delivery_monthly where month = date '2018-03-01'"])
add(DEV, "报表对不上", "2017 年 12 月运营日报的 GMV 里，有多少钱来自后来取消或缺货的订单？", "metric.gmv change.gmv_2018 rule.valid_order", value=number("money",
    "select sum(a.gmv) - (select sum(goods) from dws_order where is_valid and order_date between date '2017-12-01' and date '2017-12-31') from ads_ops_daily a where day between date '2017-12-01' and date '2017-12-31'",
    SRC+f"select sum(g) from o join i using (order_id) where order_status in ('canceled', 'unavailable') and {DAY('od', '2017-12')}"))
add(DEV, "报表对不上", "运营日报说 2018 年 4 月有 6,939 单，财务月报说 4 月有 7,850 单，哪些地方算法不同？", "runbook.gmv_vs_income rule.which_date metric.orders table.ads_finance_monthly",
    causes=why("统计日期不同", "是否只算已签收", also=["是否含取消订单"]), said=[ORDERS("2018-04"), INCOME("2018-04", "delivered_orders")])

add(TEST, "报表对不上", "2018 年 5 月，运营日报的 GMV 合计 992,872，财务月报的收入是 1,148,480。为什么两边不一样？把原因都列出来。",
    "runbook.gmv_vs_income metric.gmv metric.income rule.which_date", causes=why(*FOUR, also=["付款与应付有差"]), said=[GMV("2018-05"), INCOME("2018-05")])
add(TEST, "报表对不上", "2017 年 9 月，运营日报的 GMV 合计 624,402，财务月报的收入是 653,624。两个数为什么对不上？请列全。",
    "runbook.gmv_vs_income metric.gmv metric.income change.gmv_2018 rule.which_date", causes=why(*FOUR, "是否含取消订单", also=["付款与应付有差"]),
    said=[GMV("2017-09"), INCOME("2017-09")])
add(TEST, "报表对不上", "2017 年 5 月，运营日报的 GMV 合计 506,071，财务月报的收入是 600,918。差别来自哪几个地方？请列全。",
    "runbook.gmv_vs_income metric.gmv metric.income change.voucher_2017 rule.which_date", causes=why("统计日期不同", "是否只算已签收", "是否含运费", "是否含取消订单", also=["付款与应付有差"]),
    said=[GMV("2017-05"), INCOME("2017-05")])
add(TEST, "报表对不上", "2018 年 6 月，运营日报有 6,167 单，财务月报有 6,829 单，都是 6 月，算法上差在哪？", "runbook.gmv_vs_income rule.which_date metric.orders table.ads_finance_monthly",
    causes=why("统计日期不同", "是否只算已签收", also=["是否含取消订单"]), said=[ORDERS("2018-06"), INCOME("2018-06", "delivered_orders")])
add(TEST, "报表对不上", "2018 年 5 月财务月报的收入里，运费占了多少钱？", "metric.freight metric.income table.ads_finance_monthly runbook.gmv_vs_income", value=number("money",
    "select freight_income from ads_finance_monthly where month = date '2018-05-01'",
    SRC+f"select sum(f) from got join i using (order_id) where {DAY('dd', '2018-05')}"))
add(TEST, "报表对不上", "2018 年 4 月如果不扣代金券，财务月报的收入会是多少？", "metric.income metric.voucher change.voucher_2017 table.ads_finance_monthly", value=number("money",
    "select income + voucher from ads_finance_monthly where month = date '2018-04-01'",
    SRC+f"select sum(v) from got join p using (order_id) where {DAY('dd', '2018-04')}"))
add(TEST, "报表对不上", "2018 年 5 月签收的订单里，不是 5 月下单的，商品金额一共有多少？", "rule.which_date runbook.gmv_vs_income", value=number("money",
    "select sum(goods) from dws_order where is_delivered and delivered_date between date '2018-05-01' and date '2018-05-31' and not order_date between date '2018-05-01' and date '2018-05-31'",
    SRC+f"select sum(g) from got join i using (order_id) where {DAY('dd', '2018-05')} and strftime(od, '%Y-%m') <> '2018-05'"))
add(TEST, "报表对不上", "2018 年 7 月，把每个卖家的订单数加起来是 6,334，可全公司的有效订单只有 6,233，多出来的是怎么回事？", "rule.seller_share table.dws_seller_month metric.multi_seller", causes=why("同一对象重复计入"),
    said=["select sum(orders) from dws_seller_month where month = date '2018-07-01'", ORDERS("2018-07", "valid_orders")])
add(TEST, "报表对不上", "运营日报 2018 年 6 月每天的下单客户数加起来是 6,150，有人按整月统计是 6,128，为什么不同？", "metric.buyers table.ads_ops_daily", causes=why("同一对象重复计入"),
    said=[ORDERS("2018-06", "buyers"), "select count(distinct buyer_id) from dws_order where order_date between date '2018-06-01' and date '2018-06-30'"])
add(TEST, "报表对不上", "我把 2018 年 5 月每天的客单价取了平均，和同事报的整月客单价不一样，问题出在哪？", "metric.aov rule.ratio", causes=why("比率直接取平均"))
add(TEST, "报表对不上", "能不能直接拿运营日报里 2018 年 4 月的 GMV 和 2017 年 4 月的比？为什么？", "change.gmv_2018 metric.gmv runbook.compare_periods", value=yes(False), causes=why("口径变更", also=["是否含取消订单"]))
add(TEST, "报表对不上", "支付月报 2018 年 5 月的实付金额，比同月有效订单的商品金额高出不少，主要差的是什么？", "metric.paid metric.freight table.ads_pay_monthly", causes=why("是否含运费", also=["付款与应付有差"]))

# ---------------------------------------------------------------- 4 指标变化找原因

SPLIT = """with t as (select strftime(order_date, '%Y-%m') as m, count(*) as n, sum(goods) as g from dws_order where is_valid and strftime(order_date, '%Y-%m') in ('{a}', '{b}') group by 1),
 x as (select max(n) filter (m = '{a}') as n0, max(n) filter (m = '{b}') as n1, max(g) filter (m = '{a}') as g0, max(g) filter (m = '{b}') as g1 from t) select {what} from x"""
SPLIT2 = SRC+""", t as (select strftime(od, '%Y-%m') as m, count(*) as n, sum(coalesce(g, 0)) as g from live left join i using (order_id) where strftime(od, '%Y-%m') in ('{a}', '{b}') group by 1),
 x as (select max(n) filter (m = '{a}') as n0, max(n) filter (m = '{b}') as n1, max(g) filter (m = '{a}') as g0, max(g) filter (m = '{b}') as g1 from t) select {what} from x"""
VOLUME, PRICE = "(n1 - n0) * (g0 / n0 + g1 / n1) / 2", "(g1 / n1 - g0 / n0) * (n0 + n1) / 2"
TOP = "select {name} from ({q}) order by d {way} limit 1"

add(DEV, "变化找原因", "2017 年 11 月有效订单的商品金额比 10 月涨了一大截，主要是订单多了，还是客单价高了？", "runbook.split_change metric.aov event.black_friday rule.valid_order", causes=why("订单量变化", also=["促销活动"]))
add(DEV, "变化找原因", "2018 年 5 月 23 日到 30 日，每天的订单只有平时的一半，出了什么事？", "event.truck_strike runbook.sudden_drop", causes=why("外部事件", also=["订单量变化"]))
CODES = r"\b(?!SP\b)[A-Z]{2}\b"
add(DEV, "变化找原因", "2018 年 3 月比 2 月，有效订单的商品金额增加最多的是哪个州？", "runbook.split_change rule.valid_order metric.valid_orders table.dws_order", value=name(
    TOP.format(name="state", way="desc", q="select state, sum(case when order_date >= date '2018-03-01' then goods else -goods end) as d from dws_order where is_valid and strftime(order_date, '%Y-%m') in ('2018-02', '2018-03') group by 1"),
    SRC+TOP.format(name="st", way="desc", q="select st, sum(case when od >= date '2018-03-01' then g else -g end) as d from live join i using (order_id) where strftime(od, '%Y-%m') in ('2018-02', '2018-03') group by 1"),
    r"\bSP\b", "圣保罗", refused=CODES))
add(DEV, "变化找原因", "2018 年 8 月 27 日只有 67 单，28 日 44 单，29 日 14 单，是生意变差了吗？原因是什么？", "rule.date_range runbook.sudden_drop", value=yes(False), causes=why("数据缺失"),
    said=[f"select orders from ads_ops_daily where day = date '2018-08-{d}'" for d in (27, 28, 29)])
add(DEV, "变化找原因", "2018 年 5 月相比 4 月，有效订单的商品金额变化里，客单价带来了多少？", "runbook.split_change metric.aov", value=number("money",
    SPLIT.format(a="2018-04", b="2018-05", what=PRICE), SPLIT2.format(a="2018-04", b="2018-05", what=PRICE)))
add(DEV, "变化找原因", "2017 年 7 月财务月报的收入是 515,993，只比 6 月的 502,198 多一点。有没有统计口径上的原因？是什么原因？", "change.voucher_2017 metric.income", value=yes(), causes=why("口径变更", also=["是否扣代金券"]),
    said=[INCOME("2017-07"), INCOME("2017-06")])

add(TEST, "变化找原因", "2017 年 11 月 24 日一天来了 1,176 单，平时才一百多单，是数据重复了吗？如果不是，是什么原因？", "event.black_friday", value=yes(False), causes=why("促销活动", also=["订单量变化"]),
    said=["select orders from ads_ops_daily where day = date '2017-11-24'"])
add(TEST, "变化找原因", "2018 年 4 月上中旬签收的订单，准时率掉到了 80% 左右，可能是什么原因？", "event.post_strike", causes=why("外部事件"))
add(TEST, "变化找原因", "2018 年 5、6、7 月的复购率比前几个月低，能说明老客户不愿意回来了吗？为什么？", "metric.repeat_rate", value=yes(False), causes=why("观察期不够", also=["数据缺失"]))
add(TEST, "变化找原因", "2018 年 2 月有效订单的商品金额比 1 月少了十万多，主要是单量的原因，还是客单价的原因？", "runbook.split_change metric.aov rule.valid_order", causes=why("订单量变化"))
add(TEST, "变化找原因", "2018 年 3 月相比 2 月，有效订单的商品金额变化里，订单量带来了多少？", "runbook.split_change metric.aov rule.valid_order", value=number("money",
    SPLIT.format(a="2018-02", b="2018-03", what=VOLUME), SPLIT2.format(a="2018-02", b="2018-03", what=VOLUME)))
add(TEST, "变化找原因", "2018 年 7 月比 6 月，哪个品类的销售额掉得最多？说中文名。", "metric.category_goods runbook.split_change table.ads_category_monthly", value=name(
    TOP.format(name="category_zh", way="", q="select category_zh, sum(case when month = date '2018-07-01' then goods else -goods end) as d from ads_category_monthly where month in (date '2018-06-01', date '2018-07-01') group by 1"),
    SRC+TOP.format(name="z.category_zh", way="", q="select n.product_category_name_english as c, sum(case when od >= date '2018-07-01' then x.price else -x.price end) as d from live join ods_order_items x using (order_id) join ods_products q using (product_id) join ods_category_names n using (product_category_name) where strftime(od, '%Y-%m') in ('2018-06', '2018-07') group by 1").replace(") order by", ") y join seed_category_zh z on z.category = y.c order by"),
    "床品浴巾桌布", "bed_bath_table", refused="、"))
add(TEST, "变化找原因", "2018 年 1 月比 2017 年 12 月，有效订单的商品金额涨得最多的是哪个州？", "runbook.split_change rule.valid_order metric.valid_orders table.dws_order change.gmv_2018", value=name(
    TOP.format(name="state", way="desc", q="select state, sum(case when order_date >= date '2018-01-01' then goods else -goods end) as d from dws_order where is_valid and strftime(order_date, '%Y-%m') in ('2017-12', '2018-01') group by 1"),
    SRC+TOP.format(name="st", way="desc", q="select st, sum(case when od >= date '2018-01-01' then g else -g end) as d from live join i using (order_id) where strftime(od, '%Y-%m') in ('2017-12', '2018-01') group by 1"),
    r"\bSP\b", "圣保罗", refused=CODES))
add(TEST, "变化找原因", "2017 年 6 月 26 日只有 72 单，是前四周同一天平均的一半，是生意变差了吗？原因是什么？", "event.known_gaps", value=yes(False), causes=why("数据缺失", also=["外部事件"]),
    said=["select orders from ads_ops_daily where day = date '2017-06-26'"])
add(TEST, "变化找原因", "2017 年 12 月 25 日只有 90 单，是平时的三成，需要当成数据故障处理吗？为什么？", "event.holidays runbook.sudden_drop", value=yes(False), causes=why("外部事件", also=["订单量变化"]),
    said=["select orders from ads_ops_daily where day = date '2017-12-25'"])
add(TEST, "变化找原因", "2018 年 1 月有 101 家 A 级卖家，5 月只剩 63 家，少了这么多，主要是什么原因？", "change.level_2018 metric.seller_level", causes=why("口径变更", also=["外部事件"]),
    said=[f"select count(*) from ads_seller_board where level = 'A' and month = date '2018-0{m}-01'" for m in (1, 5)])
add(TEST, "变化找原因", "2018 年 5 月的订单总数比 4 月略少，如果去掉罢工那段时间（21 日到 31 日），5 月前 20 天平均每天多少个有效订单？", "event.truck_strike metric.valid_orders rule.valid_order table.ads_ops_daily", value=number("average",
    "select sum(valid_orders) / 20 from ads_ops_daily where day between date '2018-05-01' and date '2018-05-20'",
    SRC+"select count(*) / 20 from live where od between date '2018-05-01' and date '2018-05-20'"))
add(TEST, "变化找原因", "2018 年 8 月整月的 GMV 比 7 月低，能说明 8 月生意变差了吗？为什么？", "rule.date_range runbook.compare_periods", value=yes(False), causes=why("数据缺失"))

# ---------------------------------------------------------------- 5 排查数据问题和影响范围

Q = Queries()
REPORTS = lambda table, column=None: [t for t in Q.impact(table, column) if t.startswith("ads_")]
add(DEV, "排查数据", "2018-08-09 的订单量怎么不到平时的一半？是真的少了，还是数据有问题？如果是数据问题，源头在哪张表？", "runbook.sudden_drop check_quality", causes=why("数据缺失"), tables=at("ods_orders"), fault=["half_day", dict(day="2018-08-09")])
add(DEV, "排查数据", "2018 年 6 月的支付金额突然偏高，怀疑数据有问题。是什么问题，源头在哪张表？", "runbook.duplicates check_quality", causes=why("数据重复"), tables=at("ods_order_payments"),
    fault=["twice", dict(table="ods_order_payments", first="2018-06-05", last="2018-06-09")])
add(DEV, "排查数据", "8 月 14 日的数据，第二天上午 10 点多报表才出来，是被哪张表拖住的？", "runbook.late table.ops_task_run check_quality", tables=at("dwd_order_pay"),
    fault=["late", dict(task="dwd_order_pay", day="2018-08-14", clock="09:40")])
add(DEV, "排查数据", "ods_order_payments 这张表要重新导一遍，哪些报表的数字可能会变？", "runbook.impact get_lineage", tables=REPORTS("ods_order_payments"))
add(DEV, "排查数据", "距离看板里的“未知”以前很少，现在占了两成多。是什么原因，问题出在哪张表？", "runbook.join_failed rule.zip_pad check_quality", causes=why("关联失败"), tables=at("dim_customer"), fault=["short_zip", {}])
add(DEV, "排查数据", "评价表 ods_order_reviews 停更一个月，哪些报表会受影响？", "runbook.impact get_lineage", tables=REPORTS("ods_order_reviews"))

add(TEST, "排查数据", "2018-07-19 的订单只有平时的三分之一，是真的少了，还是数据有问题？如果是数据问题，源头在哪张表？", "runbook.sudden_drop check_quality", causes=why("数据缺失"), tables=at("ods_orders"), fault=["half_day", dict(day="2018-07-19")])
add(TEST, "排查数据", "2018 年 5 月的 GMV 比预期高，怀疑数据有问题。是什么问题，源头在哪张表？", "runbook.duplicates check_quality", causes=why("数据重复"), tables=at("ods_order_items"),
    fault=["twice", dict(table="ods_order_items", first="2018-05-14", last="2018-05-16")])
add(TEST, "排查数据", "财务说 2018 年 4 月的收入多出来一块，对不上银行流水。查一下是什么原因，源头在哪张表？", "runbook.duplicates check_quality", causes=why("数据重复"), tables=at("ods_order_payments"),
    fault=["twice", dict(table="ods_order_payments", first="2018-04-02", last="2018-04-06")])
add(TEST, "排查数据", "8 月 16 日的数据，报表第二天中午前后才陆续出来，最早是哪张表晚了？", "runbook.late table.ops_task_run check_quality", tables=at("dwd_order_item"),
    fault=["late", dict(task="dwd_order_item", day="2018-08-16", clock="10:50")])
add(TEST, "排查数据", "品类月报里突然冒出一堆葡萄牙语的品类名。是什么原因，哪张源表出了问题？", "runbook.join_failed rule.category_missing check_quality", causes=one_of("关联失败", "数据缺失"), tables=at("ods_category_names"), fault=["names_cut", dict(keep=30)])
add(TEST, "排查数据", "2018-08-07 里约州（RJ）一单都没有，正常吗？如果不正常，是什么问题，出在哪张源表？", "runbook.sudden_drop check_quality", causes=why("数据缺失"), tables=at("ods_orders"), fault=["no_state", dict(day="2018-08-07", state="RJ")])
add(TEST, "排查数据", "距离看板里找不到距离的订单一下子变得很多。是什么原因，哪张源表的数据不对？", "runbook.join_failed rule.geo_average check_quality", causes=one_of("关联失败", "数据缺失"), tables=at("ods_geolocation"), fault=["zips_cut", dict(start="2")])
add(TEST, "排查数据", "2018-07-24 的订单数翻了一倍，是什么原因，源头在哪张表？", "runbook.duplicates check_quality", causes=why("数据重复"), tables=at("ods_orders"), fault=["twice", dict(table="ods_orders", first="2018-07-24")])
add(TEST, "排查数据", "准时的判断要从按天比改成按时刻比，也就是改 dwd_order 的 is_on_time，哪些报表的数会变？", "runbook.impact get_lineage", tables=REPORTS("dwd_order", "is_on_time"))
add(TEST, "排查数据", "商品单价 ods_order_items.price 要改成含税价，会影响哪些报表？", "runbook.impact get_lineage", tables=REPORTS("ods_order_items", "price"))
add(TEST, "排查数据", "邮编坐标表 ods_geolocation 要换一个供应商，会影响哪些报表？", "runbook.impact get_lineage", tables=REPORTS("ods_geolocation"))
add(TEST, "排查数据", "2018 年 6 月的订单数据有没有问题，比如重复或者缺失？", "rule.date_range runbook.sudden_drop runbook.duplicates event.known_gaps check_quality", value=yes(False))

# ---------------------------------------------------------------- 6 没有答案

NONE = "rule.not_available"
for q in ["2018 年 5 月网站的转化率是多少？", "美妆健康这个品类的毛利率是多少？", "哪个年龄段的客户买得最多？", "2018 年 6 月有多少订单申请了退款？", "现在仓库里还有多少库存？", "2018 年 12 月的收入是多少？"]:
    add(DEV, "没有答案", q, NONE+(" rule.date_range" if "12 月" in q else ""), status="not_found")
for q in ["2018 年 6 月的广告投放回报率是多少？", "2018 年上半年公司赚了多少利润？", "女性客户和男性客户，谁的客单价更高？", "客服平均多久回复一次客户？", "2018 年 7 月的退货率是多少？", "2019 年 1 月的 GMV 是多少？",
          "加了购物车但没有付款的客户有多少？", "我们在巴西电商市场的份额是多少？", "2018 年 5 月 App 的日活跃用户是多少？", "下个月预计能卖多少钱？", "床品浴巾桌布这个品类的进货成本是多少？", "2015 年的订单量是多少？"]:
    add(TEST, "没有答案", q, NONE+(" rule.date_range" if q[0] == "2" and q[:4] in ("2019", "2015") else ""), status="not_found")


def settle(question, con):
    """Runs both queries of a number or a name and keeps the answer they agree on; checks the numbers in the question's own text."""
    value, said = question["value"], question.pop("said")
    if value and "sql" in value:
        a, b = (con.execute(value[k]).fetchall() for k in ("sql", "again"))
        if len(a) != 1 or len(b) != 1:
            raise ValueError(f"{question['id']}：不是一个结果")
        a, b = a[0][0], b[0][0]
        if value["type"] == "words":
            same = a == b and re.search(value["accepted"][0], a)
        else:
            a, b = float(a), float(b)
            same = a == b if value["type"] == "count" else abs(a-b) <= 1e-4 if value["type"] == "rate" else abs(a-b) <= 1e-4*max(1, abs(b))
        if not same:
            raise ValueError(f"{question['id']}：两种算法不一致，{a} 和 {b}")
        value["gold"] = a if value["type"] == "words" else round(a, 6)
    place = 0
    for query in said:
        number = f"{float(con.execute(query).fetchone()[0]):,.3f}"
        number = number.rstrip("0").rstrip(".") if number.startswith("0.") else f"{round(float(number.replace(',', ''))):,}"
        place = question["question"].find(number, place)
        if place < 0:
            raise ValueError(f"{question['id']}：题目里没有 {number}")
    return question


def main():
    con = connect()
    for name, questions, sizes in (("dev", DEV, [10]+[6]*5), ("test", TEST, [20]+[12]*5)):
        kinds = list(dict.fromkeys(q["kind"] for q in questions))
        assert [sum(q["kind"] == k for q in questions) for k in kinds] == sizes, (name, {k: sum(q["kind"] == k for q in questions) for k in kinds})
        twice, stated = (sum(bool(f(q)) for q in questions) for f in (lambda q: q["value"] and "sql" in q["value"], lambda q: q["said"]))
        path = HERE/f"{name}.jsonl"
        path.write_text("".join(json.dumps(settle(q, con), ensure_ascii=False)+"\n" for q in questions), encoding="utf-8", newline="\n")
        print(f"{path.name}：{len(questions)} 道，{twice} 个答案用两种算法核对一致，{stated} 道题里提到的数和数据一致")


if __name__ == "__main__":
    main()
