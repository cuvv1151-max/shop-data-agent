"""Do the alarms go off when they should, and only then? Faults drawn by lot, and definitions changed on purpose in the SQL and in
the documents. What has to be found for a change in the SQL is not read from the lineage but from the data: both versions of the
warehouse are built, and every entry about a column whose values differ has to be marked.

    python -m eval.alarms          # results/alarms.json
"""
import datetime as dt
import json
import random
import tempfile
from pathlib import Path

import duckdb

from shop import ROOT, build, docs, faults, quality
from shop.lineage import Queries

SEED = 20261230
CHANGES = [     # (table, what stands there, what it becomes, times it stands there)
    ("ads_ops_daily", "order_date < date '2018-01-01' or is_valid", "order_date < date '2018-02-01' or is_valid", 1),
    ("ads_ops_daily", "sum(case when is_valid then goods else 0 end)", "sum(case when is_valid then goods + freight else 0 end)", 1),
    ("ads_finance_monthly", "else paid - voucher end", "else paid end", 1),
    ("ads_delivery_monthly", "quantile_disc(delivery_days, 0.9)", "quantile_disc(delivery_days, 0.8)", 1),
    ("ads_repeat_monthly", "<= 90", "<= 60", 2),
    ("ads_pay_monthly", "installments > 1", "installments > 2", 1),
    ("ads_seller_board", "m.orders >= 10", "m.orders >= 5", 1),
    ("dwd_order", "as date) <= cast(o.order_estimated", "as date) < cast(o.order_estimated", 1),
    ("dwd_order_pay", "payment_type = 'voucher'", "payment_type = 'boleto'", 1),
    ("dwd_order_distance", "6371", "6400", 1),
    ("dim_customer", "customer_unique_id ", "customer_id ", 1),
    ("dws_seller_month", "where o.is_valid", "where true", 1),
    ("dim_product", "'unknown')", "'other')", 1),
    ("dws_order", "coalesce(g.goods, 0)", "coalesce(g.goods, p.paid, 0)", 1),
]
HARMLESS = [    # the same said in another way
    ("ads_ops_daily", "-- 运营日报：", "-- 每日运营报表：", 1),
    ("ads_finance_monthly", "    sum(voucher) ", "\n    sum( voucher )", 1),
    ("dws_buyer", "ranked", "numbered", 2),
]
SENTENCES = [   # (what stands in the documents, what somebody makes of it)
    ("商品金额合计，不含运费，按下单日期算", "商品金额合计，含运费，按下单日期算"), ("首单后 90 天内又下了有效订单的客户，占", "首单后 30 天内又下了有效订单的客户，占"), ("承诺日当天签收算准时", "承诺日当天签收算迟到"),
    ("只取最后回复的那一条", "只取最早回复的那一条"), ("当月有效订单不少于 10 单", "当月有效订单不少于 5 单"), ("所有金额都是巴西雷亚尔", "所有金额都是人民币"),
    ("可用范围是 2017-01-05 到 2018-08-21", "可用范围是 2016-09-04 到 2018-10-17"), ("要先按 order_id 汇总成一单一行", "可以直接关联"),
]


def drawn(seed=SEED):
    """A list of faults of every kind, on days of 2018 and in the three large states."""
    rng = random.Random(seed)
    day = lambda first=dt.date(2018, 1, 1), last=dt.date(2018, 8, 18): first+dt.timedelta(rng.randrange((last-first).days+1))
    out = [("half_day", dict(day=str(day()), hour=rng.randint(10, 14))) for _ in range(6)]
    out += [("no_state", dict(day=str(day()), state=state)) for state in ("SP", "RJ", "MG") for _ in range(2)]
    for table in ("ods_orders", "ods_order_items", "ods_order_payments", "ods_order_reviews"):
        for _ in range(2):
            first = day()
            out.append(("twice", dict(table=table, first=str(first), last=str(first+dt.timedelta(rng.randint(0, 3))))))
    out += [("short_zip", {})]+[("names_cut", dict(keep=k)) for k in rng.sample(range(10, 65), 3)]+[("zips_cut", dict(start=str(k))) for k in rng.sample(range(10), 3)]
    tasks = ["dim_product", "dwd_order", "dwd_order_review", "dws_seller_month"]
    return out+[("late", dict(task=t, day=str(day(dt.date(2018, 7, 23), dt.date(2018, 8, 21))), clock=f"{rng.randint(7, 12):02}:{rng.randint(1, 59):02}")) for t in tasks]


SOURCE = dict(half_day=("数据缺失", "ods_orders"), no_state=("数据缺失", "ods_orders"), twice=("重复数据", None), short_zip=("关联失败", "dwd_order"),
              names_cut=("关联失败", "ods_products"), zips_cut=("关联失败", "dwd_order"), late=("产出延迟", None))


def found(fault, how):
    """Whether the checks name the kind of fault, the table where it shows first, and the day."""
    rule, table = SOURCE[fault]
    table = table or how.get("table") or how.get("task")
    with faults.connect(fault, **how) as con:
        hits = [f for f in quality.check(con) if (f["rule"], f["table"]) == (rule, table)]
    if fault in ("half_day", "no_state", "late"):
        hits = [f for f in hits if f["day"] == how["day"]]
    if fault == "twice":
        hits = [f for f in hits if how["first"] <= f["first_day"] and f["last_day"] <= how["last"]]
    return bool(hits)


def written(folder, table, old, new, times):
    """The SQL files with one change."""
    for path in (ROOT/"sql").glob("*.sql"):
        text = path.read_text(encoding="utf-8")
        if path.stem == table:
            assert text.count(old) == times, (table, old, text.count(old))
            text = text.replace(old, new)
        (folder/path.name).write_text(text, encoding="utf-8", newline="\n")


def values(con, entry, queries):
    """What stands in the columns an entry speaks about, as one number per column that does not depend on the order of the rows."""
    out = {}
    for source in entry.sources:
        table, _, column = source.partition(".")
        if table in queries.query:
            for c in [column] if column else queries.columns[table]:
                key = quality.KEYS[table]
                out[table, c] = con.execute(f"select count(*), sum(hash({key}, {c})::hugeint) from {table}").fetchone()
    return out


def sql_change(change, entries, clean, queries):
    with tempfile.TemporaryDirectory() as folder, duckdb.connect(":memory:") as con:
        written(Path(folder), *change)
        build.load(con)
        build.run(con, Path(folder))
        other = {e.id for e in entries if values(con, e, queries) != clean[e.id]}
        marked = set(docs.changed(sql=Path(folder)))
    return dict(table=change[0], new=change[2].strip(), different=len(other), marked=len(marked), missed=sorted(other-marked), only_marked=len(marked-other))


def sentence(old, new):
    with tempfile.TemporaryDirectory() as folder:
        folder, hits = Path(folder), 0
        for path in docs.KNOWLEDGE.iterdir():
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".md":
                hits += text.count(old)
                text = text.replace(old, new)
            (folder/path.name).write_text(text, encoding="utf-8", newline="\n")
        assert hits == 1, (old, hits)
        return len(docs.changed(folder)) == 1


def main():
    entries, queries = docs.read(), Queries()
    with faults.connect() as con:
        quiet = dict(quality=len(quality.check(con)), documents=len(docs.doubtful(con)))
        clean = {e.id: values(con, e, queries) for e in entries}
    broken = [dict(fault=f, how=h, found=found(f, h)) for f, h in drawn()]
    changes, harmless = ([sql_change(c, entries, clean, queries) for c in cs] for cs in (CHANGES, HARMLESS))
    sentences = [dict(new=new, found=sentence(old, new)) for old, new in SENTENCES]
    out = dict(seed=SEED, alarms_on_clean_data=quiet, faults=broken, sql_changes=changes, harmless_changes=harmless, sentences=sentences)
    path = ROOT/"results"/"alarms.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    print(f"正常数据上的误报：数据质量 {quiet['quality']}，文档 {quiet['documents']}")
    print(f"造出来的故障：{len(broken)} 个，报对 {sum(b['found'] for b in broken)} 个", *[f"  漏掉 {b['fault']} {b['how']}" for b in broken if not b["found"]], sep="\n")
    print(f"改 SQL：{len(changes)} 处，内容真的变了的条目共 {sum(c['different'] for c in changes)} 条次，漏标 {sum(len(c['missed']) for c in changes)} 条次，"
          f"多标 {sum(c['only_marked'] for c in changes)} 条次")
    print(f"只改写法：{len(harmless)} 处，标出 {sum(c['marked'] for c in harmless)} 条")
    print(f"改文档：{len(sentences)} 处，标出 {sum(s['found'] for s in sentences)} 处")


if __name__ == "__main__":
    main()
