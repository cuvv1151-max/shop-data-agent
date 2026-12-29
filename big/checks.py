"""Checks of the reports that came down from MaxCompute: rows that are there twice, days that are missing, numbers that cannot be."""
import datetime as dt

from shop.quality import finding

from .build import ADS_FIRST, COLUMNS, FIRST, LANDING, LAST, PARTS, REPORTS, TEXT, WINDOW, WORK

KEYS = {t: ", ".join([*PARTS[t], *(c for c, kind in COLUMNS[t].items() if kind == TEXT)]) for t in (*LANDING, *WORK)}
DAYS = {"ads_tb_traffic_daily": (FIRST, LAST), "ads_tb_retention": (FIRST, LAST), "ads_tb_funnel": (FIRST, LAST-WINDOW), "ads_tb_ad_daily": (ADS_FIRST, LAST)}
NEVER = {   # what no row may show
    "ads_tb_traffic_daily": "viewers > active_users or buy_users > active_users or pv < viewers or buys < buy_users",
    "ads_tb_retention": "back_1 > active_users or back_3 > active_users or back_7 > active_users",
    "ads_tb_funnel": "wanted > viewed or bought > viewed",
    "ads_tb_ad_daily": "clicks > impressions or users > impressions",
    "ads_tb_segment": "clicks > impressions or buyers > users",
}


def check(con, table=None, day=None, queries=None):
    """All findings on the five reports, or on one of them; the tables above them are in MaxCompute."""
    out = []
    for t in [t for t in REPORTS if table in (None, t) or queries and t in queries.downstream(table)]:
        extra, = con.execute(f"select count(*) - count(distinct ({KEYS[t]})) from {t}").fetchone()
        if extra:
            out.append(finding("重复数据", t, f"主键（{KEYS[t]}）重复，多出 {extra:,} 行"))
        if t in DAYS:
            there, (first, last) = {str(d) for d, in con.execute(f"select distinct dt from {t}").fetchall()}, DAYS[t]
            for d in (str(first+dt.timedelta(i)) for i in range((last-first).days+1)):
                if d not in there:
                    out.append(finding("数据缺失", t, f"没有 {d} 这一天", day=d))
        wrong, = con.execute(f"select count(*) from {t} where {NEVER[t]}").fetchone()
        if wrong:
            out.append(finding("上下游对不上", t, f"有 {wrong} 行的人数或次数互相矛盾"))
    return out
