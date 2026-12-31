"""From the raw log to five reports in MaxCompute: everything at once, or only what a new day changes.

    python -m big.build              # all 22 days
"""
import dataclasses
import datetime as dt
import json
import re

from . import HOME
from .cloud import Cloud
from .look import views

EPOCH = dt.date(1970, 1, 1)
FIRST, LAST = dt.date(2017, 4, 22), dt.date(2017, 5, 13)        # the days the log covers, on Beijing's clock
ADS_FIRST = dt.date(2017, 5, 6)                                 # advertisements were logged on the last eight days
WINDOW = dt.timedelta(7)                                        # how long the funnel and the retention look ahead
LANDING = ["ods_tb_behavior", "ods_tb_impression"]              # the raw logs, one partition a day, as they would arrive
WORK = ["dws_tb_user_cate_day", "dws_tb_user_day", "dwd_tb_impression", "ads_tb_traffic_daily", "ads_tb_retention", "ads_tb_funnel", "ads_tb_ad_daily",
        "ads_tb_segment"]
REPORTS = [t for t in WORK if t.startswith("ads_")]
ONCE = "ods_tb_behavior_and_dws_tb_user_cate_day"               # one pass over the raw log that fills both tables, in big/sql_once/
OWN = {"odps.sql.reshuffle.dynamicpt": "false"}                 # our own order of the rows counts; by default they are spread once more while they are written
FINER = {"odps.stage.mapper.split.size": "32"}                  # MaxCompute counts out the machines by gigabytes; some steps have few gigabytes but many rows
ALWAYS = {ONCE: OWN, "ods_tb_behavior": OWN, "dws_tb_user_cate_day": OWN}
MANY_DAYS = {"dws_tb_user_cate_day": FINER} | dict.fromkeys(("dws_tb_user_day", "ads_tb_funnel"), FINER | {"odps.stage.reducer.num": "10"})
WHOLE, TEXT, REAL = "bigint", "string", "double"
COUNTS = lambda *names: dict.fromkeys(names, WHOLE)
COLUMNS = {
    "ods_tb_behavior": dict(uid=WHOLE, ts=WHOLE, kind=TEXT, cate=WHOLE, brand=WHOLE),
    "ods_tb_impression": dict(uid=WHOLE, ts=WHOLE, ad=WHOLE, place=TEXT, clk=WHOLE),
    "dws_tb_user_cate_day": COUNTS("uid", "cate", "pv", "cart", "fav", "buy"),
    "dws_tb_user_day": COUNTS("uid", "pv", "cart", "fav", "buy", "cates"),
    "dwd_tb_impression": dict(uid=WHOLE, ad=WHOLE, place=TEXT, clk=WHOLE, cate=WHOLE, price=REAL),
    "ads_tb_traffic_daily": dict(category=TEXT, **COUNTS("active_users", "viewers", "cart_users", "fav_users", "buy_users", "pv", "carts", "favs", "buys"), buy_rate=REAL),
    "ads_tb_retention": COUNTS("active_users", "back_1", "back_3", "back_7"),
    "ads_tb_funnel": dict(category=TEXT, **COUNTS("viewed", "wanted", "bought"), want_rate=REAL, buy_rate=REAL),
    "ads_tb_ad_daily": dict(place=TEXT, category=TEXT, impressions=WHOLE, clicks=WHOLE, ctr=REAL, users=WHOLE),
    "ads_tb_segment": dict(dim=TEXT, dim_value=TEXT, users=WHOLE, impressions=WHOLE, clicks=WHOLE, ctr=REAL, pv=WHOLE, buyers=WHOLE, buyer_share=REAL),
}
PARTS = dict.fromkeys(COLUMNS, ("dt",)) | {"dws_tb_user_cate_day": ("dt", "act"), "ads_tb_segment": ()}


def old(table):
    """The name of a report that was worked out straight from the raw log."""
    return table.replace("ads_", "old_", 1)


def text_of(table, folder="sql"):
    return (HOME/folder/f"{table}.sql").read_text(encoding="utf-8")


@dataclasses.dataclass(frozen=True)
class Job:
    """Which days to work out, up to which day the log is there, and from which tables."""
    sources: dict                       # the public tables as sub-queries with our column names
    first: dt.date = FIRST
    last: dt.date = LAST
    suffix: str = ""                    # put behind the names of the tables, for a second copy beside the first
    own_log: bool = False               # whether the second copy has a landed log of its own

    def fill(self, sql):
        number = lambda day: str((day-EPOCH).days)
        values = dict(self.sources, first_day=number(FIRST), ads_first_day=number(ADS_FIRST), last_day=number(self.last), start=str(FIRST), first=str(self.first),
                      last=str(self.last), first_7=str(max(FIRST, self.first-WINDOW)), last_7=str(self.last-WINDOW), ads_start=str(ADS_FIRST),
                      ads_first=str(max(ADS_FIRST, self.first)))
        for name, value in values.items():
            sql = sql.replace("{"+name+"}", value)
        if "{" in sql:
            raise ValueError(f"nothing for {sql[sql.index('{'):][:30]}")
        if self.suffix:
            names = "|".join([*WORK, *map(old, REPORTS), *(LANDING if self.own_log else [])])
            sql = re.sub(rf"\b({names})\b", rf"\g<1>{self.suffix}", sql)
        return sql


def create(cloud, suffix="", own_log=False, tables=(*LANDING, *WORK), name=lambda table: table):
    """The empty tables. They delete themselves after 30 days, so that nothing keeps costing money."""
    for table in tables:
        if suffix and table in LANDING and not own_log:
            continue
        columns = ", ".join(f"{c} {t}" for c, t in COLUMNS[table].items())
        parts = f" partitioned by ({', '.join(f'{p} string' for p in PARTS[table])})" if PARTS[table] else ""
        cloud.run(f"建表 {name(table)}{suffix}", f"create table if not exists {name(table)}{suffix} ({columns}){parts} lifecycle 30")


def daily(job, tables):
    """[(name, sql, hints)] for these tables, one statement each: the way of every day, when the log has landed already."""
    more = MANY_DAYS if job.last > job.first else {}
    return [(t, job.fill(text_of(t)), ALWAYS.get(t, {}) | more.get(t, {})) for t in tables]


def from_raw(job):
    """[(name, sql, hints)] for everything, starting with the raw logs. The behaviour log is read once and fills two tables."""
    return [(ONCE, job.fill(text_of(ONCE, "sql_once")), ALWAYS[ONCE]), *daily(job, [t for t in (*LANDING, *WORK) if t not in ("ods_tb_behavior", "dws_tb_user_cate_day")])]


def build(cloud, statements, say=print):
    """Runs statements one after the other; returns their records."""
    out = []
    for name, sql, hints in statements:
        out.append(cloud.run(name, sql, **hints))
        say(f"  {name:42}{out[-1]['waited']:7.0f} 秒  计费扫描 {out[-1]['billed']:8.2f} GB", flush=True)
    return out


def arranged(sql, *endings):
    """The same statement with other endings: how the rows are handed to the machines that write, and in what order they are written."""
    found, new = re.compile(r"distribute by [^\n]*\nsort by [^\n]*"), iter(endings)
    if len(found.findall(sql)) != len(endings):
        raise ValueError(f"{len(found.findall(sql))} endings, {len(endings)} given")
    return found.sub(lambda m: next(new), sql)


def straight(job, report):
    """One report from the raw log in a single statement, but written the good way: all tables below it as named parts. Only priced, never run: it shows
    what the reports would read if each had good SQL but none shared its tables."""
    body = lambda table: re.sub(r"\bdistribute by .*$", "", re.sub(r"^.*?insert overwrite table \w+( partition \([\w, ]+\))?\s+", "", text_of(table), flags=re.S), flags=re.S)
    need, todo = [], [report]
    while todo:
        table = todo.pop()
        need.append(table)
        todo += [t for t in (*LANDING, *WORK) if re.search(rf"\b{t}\b", body(table)) and t != table]
    order = [t for t in (*LANDING, *WORK) if t in need and t != report]
    return job.fill("with "+",\n".join(f"{t} as (\n{body(t).strip()}\n)" for t in order)+"\n"+body(report).strip())


def differences(cloud, a, b, table=None, columns=None):
    """How many rows of two copies of a table have no partner in the other. Rates follow from the counts beside them and are left out."""
    columns = ", ".join(columns or [c for c, t in COLUMNS[table].items() if t != REAL]+list(PARTS[table]))
    sql = (f"select count(*) as n, coalesce(sum(case when a <> b then 1 else 0 end), 0) as different from (select {columns}, sum(a) as a, sum(b) as b from ("
           f"select {columns}, 1 as a, 0 as b from {a} union all select {columns}, 0 as a, 1 as b from {b}) as rows_of_both group by {columns}) as pairs")
    n, different = cloud.run(f"比对 {a} 和 {b}", sql, rows=True)["rows"][0]
    return dict(rows=n, different=different)


def fetch(cloud, table, where=""):
    """The rows of a report as {column: value}, sorted."""
    got = cloud.run(f"取 {table}", f"select * from {table} {where}", rows="all")
    return sorted((dict(zip(got["columns"], r)) for r in got["rows"]), key=lambda r: json.dumps(r, sort_keys=True, ensure_ascii=False, default=str))


def sources():
    """The public tables as the first look found them."""
    return views(json.loads((HOME/"runs"/"look.json").read_text(encoding="utf-8"))["tables"])[0]


def landed(cloud, job):
    """Whether every raw row has a place: the rows of the public tables and those in our partitions, by day."""
    out = {}
    for table, source in zip(LANDING, ("behavior", "impressions")):
        name = table+(job.suffix if job.own_log else "")
        raw = cloud.run(f"数 {source}", f"select count(*) as n from {job.sources[source]} as t", rows=True)["rows"][0][0]
        days = {day: n for day, n in cloud.run(f"数 {name}", f"select dt, count(*) as n from {name} group by dt", rows=True)["rows"]}
        out[table] = dict(raw=raw, landed=sum(days.values()), other=days.get("other", 0), days=dict(sorted(days.items())))
    return out


if __name__ == "__main__":
    cloud, job = Cloud(), Job(sources())
    create(cloud)
    records = build(cloud, from_raw(job))
    rows = landed(cloud, job)
    path = HOME/"runs"/"build.json"
    path.write_text(json.dumps(dict(records=records, rows=rows), ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    for table, r in rows.items():
        print(f"{table}：原始 {r['raw']:,} 行，落地 {r['landed']:,} 行（时间不对的 {r['other']:,} 行），{'一行不差' if r['raw'] == r['landed'] else '对不上！'}")
    print(f"一共 {sum(r['billed'] for r in records):.1f} GB 计费扫描量，累计 {cloud.billed:.1f} GB")
