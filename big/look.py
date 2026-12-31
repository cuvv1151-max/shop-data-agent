"""First look at Taobao's tables: columns, sizes, days, gaps, repeated rows, and the categories that are far busier than others.
Only counts leave MaxCompute, no single row.

    python -m big.look          # big/runs/look.json
"""
import json
import sys

from . import HOME
from .cloud import PUBLIC, Cloud, OverLimit

TABLES = dict(behavior="behavior_log", impressions="adv_raw_sample", ads="adv_ad_feature", users="user_profile")
COLUMNS = {     # our name for a column: the names it may have there
    "behavior": dict(uid="user nick user_id userid", ts="time_stamp timestamp ts", kind="btag behavior_type", cate="cate cate_id", brand="brand brand_id"),
    "impressions": dict(uid="user user_id userid nick", ts="time_stamp timestamp ts", ad="adgroup_id", place="pid", clk="clk", noclk="nonclk noclk"),
    "ads": dict(ad="adgroup_id", cate="cate_id cate", campaign="campaign_id", customer="customer customer_id", brand="brand brand_id", price="price"),
    "users": dict(uid="userid user_id user nick", segment="cms_segid", crowd="cms_group_id", gender="final_gender_code", age="age_level", spend="pvalue_level",
                  depth="shopping_level", student="occupation", city="new_user_class_level"),
}
DAY = "cast(floor(({ts} + 28800) / 86400) as bigint)"           # days since 1970 on Beijing's clock
GAP = "sum(case when {0} is null then 1 else 0 end) as no_{1}"


def views(schema):
    """A sub-query for every table that gives the columns our names, as whole numbers where they are numbers."""
    out, missing = {}, []
    for table, columns in COLUMNS.items():
        there = {c["name"].lower(): c for c in schema[table]["columns"]}
        parts = []
        for ours, names in columns.items():
            found = next((n for n in names.split() if n in there), None)
            if found is None:
                missing.append(f"{TABLES[table]}.{ours}")
                continue
            text = ours in ("kind", "place") or ours == "price"
            parts.append(f"`{found}` as {ours}" if text else f"cast(`{found}` as bigint) as {ours}")
        out[table] = f"(select {', '.join(parts)} from {PUBLIC}.{TABLES[table]})"
    return out, missing


def queries(v):
    b, i, a, u = (f"{v[table]} t" for table in ("behavior", "impressions", "ads", "users"))
    gaps = lambda *names: ", ".join(GAP.format(n, n) for n in names)
    day = DAY.format(ts="ts")
    same = "count(*) as different_rows, sum(n) as all_rows, sum(n - 1) as extra_rows, max(n) as most"
    return {
        "行为：总数和空值": f"select count(*) as n, min(ts) as first_ts, max(ts) as last_ts, {gaps('uid', 'ts', 'kind', 'cate', 'brand')} from {b}",
        "行为：每天每种": f"select {day} as d, kind, count(*) as n from {b} group by {day}, kind order by n desc limit 1000",
        "行为：每小时": f"select cast(floor(((ts + 28800) % 86400) / 3600) as bigint) as h, count(*) as n from {b} "
                       f"group by cast(floor(((ts + 28800) % 86400) / 3600) as bigint) order by h limit 100",
        "行为：不同的用户、类目、品牌": f"select count(distinct uid) as users, count(distinct cate) as cates, count(distinct brand) as brands from {b}",
        "行为：完全相同的行": f"select {same} from (select uid, ts, kind, cate, brand, count(*) as n from {b} group by uid, ts, kind, cate, brand) g",
        "行为：完全相同的行，按行为分": f"select kind, {same} from (select uid, ts, kind, cate, brand, count(*) as n from {b} group by uid, ts, kind, cate, brand) g "
                                       f"group by kind order by kind limit 10",
        "行为：同一个人又做了同一件事，隔几秒": f"select gap, count(*) as n from (select ts - lag(ts, 1) over (partition by uid, kind, cate, brand order by ts) as gap from {b}) g "
                                            f"where gap <= 60 group by gap order by gap limit 100",
        "行为：最热的类目": f"select cate, count(*) as n from {b} group by cate order by n desc limit 50",
        "行为：最热的品牌": f"select brand, count(*) as n from {b} group by brand order by n desc limit 50",
        "行为：每个用户多少条": f"select count(*) as users, max(n) as most, avg(n) as mean, percentile_approx(n, 0.5) as p50, percentile_approx(n, 0.9) as p90, "
                              f"percentile_approx(n, 0.99) as p99 from (select uid, count(*) as n from {b} group by uid) g",
        "广告：总数和空值": f"select count(*) as n, min(ts) as first_ts, max(ts) as last_ts, sum(clk) as clicks, sum(case when clk + noclk <> 1 then 1 else 0 end) as odd, "
                          f"{gaps('uid', 'ts', 'ad', 'place', 'clk')} from {i}",
        "广告：每天每个位置": f"select {day} as d, place, count(*) as n, sum(clk) as clicks from {i} group by {day}, place order by n desc limit 1000",
        "广告：不同的用户和广告": f"select count(distinct uid) as users, count(distinct ad) as ads from {i}",
        "广告：完全相同的行": f"select {same} from (select uid, ts, ad, place, clk, count(*) as n from {i} group by uid, ts, ad, place, clk) g",
        "广告信息：总数和空值": f"select count(*) as n, count(distinct ad) as ads, count(distinct campaign) as campaigns, count(distinct customer) as customers, "
                              f"{gaps('cate', 'brand', 'price')} from {a}",
        "广告信息：价格": f"select min(cast(price as double)) as low, percentile_approx(cast(price as double), 0.5) as p50, percentile_approx(cast(price as double), 0.99) as p99, "
                        f"max(cast(price as double)) as high from {a}",
        "广告信息：对得上多少展示": f"select count(*) as n, sum(case when f.ad is null then 1 else 0 end) as without from (select ad from {i}) s "
                                  f"left outer join (select ad from {a} group by ad) f on s.ad = f.ad",
        "用户：总数和空值": f"select count(*) as n, count(distinct uid) as users, {gaps(*[c for c in COLUMNS['users'] if c != 'uid'])} from {u}",
        **{f"用户：{name}": f"select {c}, count(*) as n from {u} group by {c} order by n desc limit 100" for c, name in
           dict(gender="性别", age="年龄段", spend="消费档次", depth="购物深度", student="大学生", city="城市级别").items()},
        "用户：对得上多少有行为的人": f"select count(*) as active, sum(case when p.uid is null then 1 else 0 end) as without from (select uid from {b} group by uid) s "
                                    f"left outer join (select uid from {u} group by uid) p on s.uid = p.uid",
        "用户：对得上多少看过广告的人": f"select count(*) as active, sum(case when p.uid is null then 1 else 0 end) as without from (select uid from {i} group by uid) s "
                                      f"left outer join (select uid from {u} group by uid) p on s.uid = p.uid",
    }


def described(cloud, table):
    """The columns and the size of one of the public tables."""
    project, schema = PUBLIC.split(".")

    def ask():
        found = cloud.odps.get_table(TABLES[table], project=project, schema=schema)
        found.reload()
        return found
    t = cloud.steady(ask)
    return dict(name=TABLES[table], columns=[dict(name=c.name, type=str(c.type), comment=c.comment or "") for c in t.table_schema.columns], bytes=t.size or 0,
                partitions=[c.name for c in t.table_schema.partitions])


def look(cloud, path=HOME/"runs"/"look.json", say=print):
    """Goes through all queries. What fails is written down with its message, and the rest goes on."""
    path.parent.mkdir(parents=True, exist_ok=True)
    out = json.loads(path.read_text(encoding="utf-8")) if path.exists() else dict(tables={}, queries={})
    save = lambda: path.write_text(json.dumps(out, ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    failed = 0
    for table in TABLES:
        if "columns" in out["tables"].get(table, {}):
            continue
        try:
            out["tables"][table] = described(cloud, table)
            say(f"{TABLES[table]}：{out['tables'][table]['bytes']/2**30:.2f} GB，{len(out['tables'][table]['columns'])} 个字段", flush=True)
        except Exception as error:
            out["tables"][table] = dict(name=TABLES[table], error=cloud.explain(error))
            say(f"{TABLES[table]}：读不到，{cloud.explain(error)[:200]}", flush=True)
            failed += 1
        save()
    if failed:
        return failed
    v, missing = views(out["tables"])
    if missing:
        out["missing"] = missing
        save()
        say(f"这些字段的名字和预想的不同：{'、'.join(missing)}")
        return len(missing)
    for name, sql in queries(v).items():
        if "rows" in out["queries"].get(name, {}):
            continue                                                        # done in an earlier run
        try:
            out["queries"][name] = dict(cloud.run(name, sql, rows=True), sql=sql)
            r = out["queries"][name]
            say(f"{name}：{r['waited']:.0f} 秒，扫了 {r['gb']:.2f} GB", flush=True)
        except OverLimit:
            raise
        except Exception as error:
            out["queries"][name] = dict(name=name, sql=sql, error=cloud.explain(error))
            say(f"{name}：没跑成，{cloud.explain(error)[:200]}", flush=True)
            failed += 1
        save()
    out["billed"] = cloud.billed
    save()
    return failed


if __name__ == "__main__":
    cloud = Cloud()
    failed = look(cloud)
    print(f"\n到现在一共用掉 {cloud.billed:.1f} GB 计费扫描量，免费额度大约够 1,100 GB")
    if failed:
        print(f"有 {failed} 项没跑成，原因已经写进记录，照常上传就行")
    sys.exit(0)
