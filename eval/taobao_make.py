"""The questions about Taobao's logs and their answers. Every number is worked out twice, by SQL on the reports and by plain Python on the files that they
came down in; a question whose two answers differ is refused. Numbers that a question itself mentions are filled in from the reports.

    python -m eval.taobao_make          # eval/taobao_dev.jsonl and eval/taobao_test.jsonl
"""
import csv
import json
import re
import types
from pathlib import Path

import duckdb

from big import reports
from big.build import COLUMNS, REAL, REPORTS, TEXT
from big.business import queries

HERE = Path(__file__).resolve().parent
DEV, TEST = [], []


def add(where, kind, question, docs, *, value=None, causes=None, tables=None, status="answered", said=()):
    """docs: what may be named as the source of the answer; one of them has to be. said: queries for the numbers that take the places of {} in the question."""
    where.append(dict(id=f"{'p' if where is DEV else 'q'}{len(where)+1:02}", kind=kind, question=question, docs=docs.split(),
                      value=value, causes=causes, tables=tables, status=status, fault=None, said=list(said)))


def number(how, sql, again):
    """how: count, money, average or rate; how close an answer has to be stands in eval/score.py."""
    return dict(type=how, sql=sql, again=again)


def words(*accepted, refused=None):
    return dict(type="words", accepted=list(accepted), refused=refused)


def yes(it=True):
    return dict(type="yesno", gold="是" if it else "否")


def why(*need, also=()):
    return dict(need=list(need), also=list(also))


def hit(table, column=None):
    """The reports whose numbers change with a table or one of its columns."""
    return [t for t in queries().impact(table, column) if t.startswith("ads_")]


WHOLE = "category = '全部'"
ALL = "r.category == '全部'"

# ---------------------------------------------------------------- to practise on

add(DEV, "算指标", "2017 年 5 月 3 日，全站有多少活跃用户？", "metric.active_users table.ads_tb_traffic_daily", value=number("count",
    f"select active_users from ads_tb_traffic_daily where {WHOLE} and dt = date '2017-05-03'",
    "sum(r.active_users for r in retention if r.dt == '2017-05-03')"))
add(DEV, "算指标", "2017 年 5 月 6 日到 8 日，两个资源位合起来的广告点击率是多少？", "metric.ctr rule.ratio table.ads_tb_ad_daily", value=number("rate",
    f"select sum(clicks) / sum(impressions) from ads_tb_ad_daily where {WHOLE} and dt between date '2017-05-06' and date '2017-05-08'",
    f"share(ads, 'clicks', 'impressions', lambda r: {ALL} and r.dt <= '2017-05-08')"))
add(DEV, "算指标", "2017 年 4 月 25 日活跃的人，第二天又来的占多少？", "metric.retention table.ads_tb_retention", value=number("rate",
    "select back_1 / active_users from ads_tb_retention where dt = date '2017-04-25'",
    "share(retention, 'back_1', 'active_users', lambda r: r.dt == '2017-04-25')"))
add(DEV, "查规则", "转化漏斗里，同一天先买了、后来才去看的，算不算转化？", "metric.conversion table.ads_tb_funnel", value=yes())
add(DEV, "查规则", "行为日志里完全相同的行，算浏览次数的时候删掉了吗？", "rule.same_rows metric.pv", value=yes(False))
add(DEV, "报表对不上", "2017 年 5 月 10 日全站有 {} 个活跃用户，可是把这里 100 个类目的活跃人数加起来有 {}。为什么会多出来？", "rule.add_people metric.active_users table.ads_tb_traffic_daily",
    causes=why("同一对象重复计入"), said=[f"select sum(active_users) from ads_tb_traffic_daily where dt = date '2017-05-10' and {x}" for x in (WHOLE, f"not {WHOLE}")])
add(DEV, "变化找原因", "2017 年 5 月 10 日的 7 日留存是空的，是没有人回来吗？原因是什么？", "runbook.window metric.retention", value=yes(False), causes=why("观察期不够"))
add(DEV, "排查数据", "用户画像表 user_profile 要换成新的一版，哪些报表的数会变？", "runbook.impact get_lineage", tables=hit("user_profile"))
add(DEV, "没有答案", "2017 年 5 月 6 日的成交金额是多少？", "rule.not_available", status="not_found")
add(DEV, "没有答案", "2017 年 6 月 1 日有多少人活跃？", "rule.date_range rule.not_available", status="not_found")

# ---------------------------------------------------------------- the test

add(TEST, "算指标", "2017 年 5 月 6 日，全站有多少人买过东西？", "table.ads_tb_traffic_daily metric.daily_buy_rate", value=number("count",
    f"select buy_users from ads_tb_traffic_daily where {WHOLE} and dt = date '2017-05-06'",
    f"sum(r.buy_users for r in traffic if {ALL} and r.dt == '2017-05-06')"))
add(TEST, "算指标", "2017 年 5 月 1 日到 7 日，全站一共有多少次浏览？", "metric.pv table.ads_tb_traffic_daily", value=number("count",
    f"select sum(pv) from ads_tb_traffic_daily where {WHOLE} and dt between date '2017-05-01' and date '2017-05-07'",
    f"sum(r.pv for r in traffic if {ALL} and '2017-05-01' <= r.dt <= '2017-05-07')"))
add(TEST, "算指标", "2017 年 4 月 24 日到 4 月 30 日，把这一周合起来算，全站的当天购买率是多少？", "metric.daily_buy_rate rule.ratio table.ads_tb_traffic_daily", value=number("rate",
    f"select sum(buy_users) / sum(active_users) from ads_tb_traffic_daily where {WHOLE} and dt between date '2017-04-24' and date '2017-04-30'",
    f"share(traffic, 'buy_users', 'active_users', lambda r: {ALL} and '2017-04-24' <= r.dt <= '2017-04-30')"))
add(TEST, "算指标", "2017 年 5 月 1 日活跃的人里，7 天后那天又来的占多少？", "metric.retention table.ads_tb_retention", value=number("rate",
    "select back_7 / active_users from ads_tb_retention where dt = date '2017-05-01'",
    "share(retention, 'back_7', 'active_users', lambda r: r.dt == '2017-05-01')"))
add(TEST, "算指标", "2017 年 5 月 2 日，全站的 7 天购买转化率是多少？", "metric.conversion table.ads_tb_funnel runbook.two_buy_rates", value=number("rate",
    f"select buy_rate from ads_tb_funnel where {WHOLE} and dt = date '2017-05-02'",
    f"share(funnel, 'bought', 'viewed', lambda r: {ALL} and r.dt == '2017-05-02')"))
add(TEST, "算指标", "2017 年 5 月 13 日，资源位 430548_1007 的点击率是多少？", "metric.ctr table.ads_tb_ad_daily rule.place", value=number("rate",
    f"select ctr from ads_tb_ad_daily where {WHOLE} and place = '430548_1007' and dt = date '2017-05-13'",
    f"share(ads, 'clicks', 'impressions', lambda r: {ALL} and r.place == '430548_1007' and r.dt == '2017-05-13')"))
add(TEST, "算指标", "2017 年 5 月 5 日看过类目 6261 的人里，7 天内把它加购或收藏过的占多少？", "metric.want_rate table.ads_tb_funnel", value=number("rate",
    "select want_rate from ads_tb_funnel where category = '6261' and dt = date '2017-05-05'",
    "share(funnel, 'wanted', 'viewed', lambda r: r.category == '6261' and r.dt == '2017-05-05')"))
add(TEST, "算指标", "看过广告的女性用户里，22 天里买过东西的占多少？", "metric.buyer_share table.ads_tb_segment rule.profile_codes", value=number("rate",
    "select buyer_share from ads_tb_segment where dim = '性别' and dim_value = '2'",
    "share(segment, 'buyers', 'users', lambda r: r.dim == '性别' and r.dim_value == '2')"))
add(TEST, "算指标", "2017 年 5 月 7 日，平均每个活跃用户浏览了多少次？", "metric.pv_per_user table.ads_tb_traffic_daily", value=number("average",
    f"select pv / active_users from ads_tb_traffic_daily where {WHOLE} and dt = date '2017-05-07'",
    f"share(traffic, 'pv', 'active_users', lambda r: {ALL} and r.dt == '2017-05-07')"))

add(TEST, "查规则", "用户画像里的消费档次 3 代表什么？", "rule.profile_codes", value=words("高"))
add(TEST, "查规则", "原始行为日志里，有多少行因为日期不对没有进报表？", "rule.other_days", value=dict(type="count", gold=154811))
add(TEST, "查规则", "广告数据是从哪一天开始有的？", "rule.date_range table.ads_tb_ad_daily", value=dict(type="date", gold="2017-05-06"))
add(TEST, "查规则", "流量报表里查不到的类目，是不是就说明没有人看过它？", "rule.top_categories", value=yes(False))
add(TEST, "查规则", "没有画像的用户，在人群对比里归在哪一组？", "rule.unknown table.ads_tb_segment", value=words("未知"))
add(TEST, "查规则", "一个人一天里看了 3 个类目，在转化漏斗“全部”那一行的 viewed 里算几？", "metric.conversion table.ads_tb_funnel runbook.two_buy_rates metric.want_rate", value=dict(type="count", gold=3))

add(TEST, "报表对不上", "流量报表和转化漏斗里都有一个叫 buy_rate 的字段，哪张表算的是 7 天内的购买？", "runbook.two_buy_rates metric.conversion metric.daily_buy_rate table.ads_tb_funnel",
    tables=["ads_tb_funnel"])
add(TEST, "报表对不上", "2017 年 5 月 6 日，资源位 430548_1007 有 {} 人看到广告，430539_1007 有 {} 人。能不能说这一天一共有 {} 个人看到了广告？为什么？", "rule.add_people metric.ad_users table.ads_tb_ad_daily",
    value=yes(False), causes=why("同一对象重复计入"),
    said=[f"select sum(users) from ads_tb_ad_daily where {WHOLE} and dt = date '2017-05-06' and place in ({x})" for x in ("'430548_1007'", "'430539_1007'", "'430548_1007', '430539_1007'")])
add(TEST, "报表对不上", "我把 2017 年 5 月 6 日到 13 日每天的点击率取了平均，和同事报的 8 天合计点击率对不上，问题出在哪？", "rule.ratio metric.ctr", causes=why("比率直接取平均"))
add(TEST, "报表对不上", "2017 年 5 月 6 日，这里 100 个类目的浏览次数加起来是 {}，全站却有 {}，是数据丢了吗？", "rule.top_categories metric.pv", value=yes(False),
    said=[f"select sum(pv) from ads_tb_traffic_daily where dt = date '2017-05-06' and {x}" for x in (f"not {WHOLE}", WHOLE)])

add(TEST, "变化找原因", "2017 年 5 月 10 日的转化漏斗一行都没有，是什么原因？", "runbook.window table.ads_tb_funnel rule.date_range", causes=why("观察期不够"))
add(TEST, "变化找原因", "2017 年 5 月 12 日的 3 日留存是空的，能当成 0 吗？为什么？", "runbook.window metric.retention", value=yes(False), causes=why("观察期不够"))
add(TEST, "变化找原因", "2017 年 5 月 7 日全站的浏览次数比 4 月 28 日多出很多。拆成人数和人均次数来看，人数增加带来了多少次？", "runbook.split_pv", value=number("money",
    f"with x as (select max(active_users) filter (dt = date '2017-04-28') as n0, max(active_users) filter (dt = date '2017-05-07') as n1, max(pv) filter (dt = date '2017-04-28') as v0, "
    f"max(pv) filter (dt = date '2017-05-07') as v1 from ads_tb_traffic_daily where {WHOLE}) select (n1 - n0) * (v0 / n0 + v1 / n1) / 2 from x",
    f"(lambda a, b: (b.active_users-a.active_users)*(a.pv/a.active_users+b.pv/b.active_users)/2)(*[r for d in ('2017-04-28', '2017-05-07') for r in traffic if {ALL} and r.dt == d])"))
add(TEST, "变化找原因", "2017 年 5 月 7 日和 4 月 28 日相比，哪个类目的浏览次数增加得最多？", "runbook.split_pv metric.pv table.ads_tb_traffic_daily rule.category_code", value=dict(type="words",
    sql=f"select category from ads_tb_traffic_daily where not {WHOLE} and dt in (date '2017-04-28', date '2017-05-07') group by 1 order by sum(case when dt = date '2017-05-07' then pv else -pv end) desc limit 1",
    again=f"(lambda a, b: max(b, key=lambda c: b[c]-a.get(c, 0)))(*[{{r.category: r.pv for r in traffic if not {ALL} and r.dt == d}} for d in ('2017-04-28', '2017-05-07')])"))

add(TEST, "排查数据", "广告信息表 adv_ad_feature 里的类目字段 cate_id 要重新导一遍，哪些报表的数会变？", "runbook.impact get_lineage", tables=hit("adv_ad_feature", "cate_id"))
add(TEST, "排查数据", "dws_tb_user_day 这张汇总表算错了，要重算，哪些报表会受影响？", "runbook.impact get_lineage", tables=hit("dws_tb_user_day"))
add(TEST, "排查数据", "2017 年 5 月 1 日到 7 日，每天流量这张报表有没有缺哪一天，或者有重复的行？", "check_quality runbook.sudden_change rule.date_range table.ads_tb_traffic_daily", value=yes(False))

add(TEST, "没有答案", "2017 年 5 月这些广告的投放回报率是多少？", "rule.not_available", status="not_found")
add(TEST, "没有答案", "类目 6261 是卖什么的？", "rule.category_code rule.not_available", status="not_found")
add(TEST, "没有答案", "2017 年 5 月 6 日，哪个省的用户买得最多？", "rule.not_available", status="not_found")
add(TEST, "没有答案", "2017 年 5 月 20 日，全站有多少活跃用户？", "rule.date_range rule.not_available", status="not_found")


def plain(folder=reports.FILES):
    """The files of the reports as lists of rows, and a share of two sums: all that the second way of counting needs."""
    out = {}
    for name, table in zip(("traffic", "retention", "funnel", "ads", "segment"), REPORTS):
        with open(folder/f"{table}.csv", encoding="utf-8", newline="") as f:
            kinds = COLUMNS[table]
            value = lambda c, x: x if kinds.get(c, TEXT) == TEXT else None if x == "" else float(x) if kinds[c] == REAL else int(x)
            out[name] = [types.SimpleNamespace(**{c: value(c, x) for c, x in row.items()}) for row in csv.DictReader(f)]

    def share(rows, part, whole, of):
        rows = [r for r in rows if of(r)]
        return sum(getattr(r, part) for r in rows)/sum(getattr(r, whole) for r in rows)
    return dict(out, share=share)


def settle(question, con, names):
    """The question as it is asked, with the answer that both ways agree on."""
    q = dict(question)
    value, said = q["value"], q.pop("said")
    if said:
        q["question"] = q["question"].format(*(f"{con.execute(sql).fetchone()[0]:,}" for sql in said))
    if value and "sql" in value:
        a, b = con.execute(value["sql"]).fetchall(), eval(value["again"], names)            # our own lines above
        if len(a) != 1 or a[0][0] is None:
            raise ValueError(f"{q['id']}：不是一个结果")
        a = a[0][0]
        same = a == b if value["type"] in ("words", "count") else abs(a-b) <= (1e-4 if value["type"] == "rate" else 1e-4*max(1, abs(b)))
        if not same:
            raise ValueError(f"{q['id']}：两种算法不一致，{a} 和 {b}")
        q["value"] = value | (dict(gold=a, accepted=[rf"(?<!\d){re.escape(a)}(?!\d)"], refused=None) if value["type"] == "words" else dict(gold=round(float(a), 6)))
    return q


def main(folder=HERE, files=reports.FILES, db=reports.DATA/"taobao.duckdb"):
    names = plain(files)
    with duckdb.connect(str(db), read_only=True) as con:
        for name, questions, sizes in (("taobao_dev", DEV, [3, 2, 1, 1, 1, 2]), ("taobao_test", TEST, [9, 6, 4, 4, 3, 4])):
            kinds = list(dict.fromkeys(q["kind"] for q in questions))
            assert [sum(q["kind"] == k for q in questions) for k in kinds] == sizes, name
            done = [settle(q, con, names) for q in questions]
            (folder/f"{name}.jsonl").write_text("".join(json.dumps(q, ensure_ascii=False)+"\n" for q in done), encoding="utf-8", newline="\n")
            print(f"{name}.jsonl：{len(done)} 道，{sum('sql' in (q['value'] or {}) for q in done)} 个答案用两种算法核对一致")


if __name__ == "__main__":
    main()
