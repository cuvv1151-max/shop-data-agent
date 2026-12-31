"""MaxCompute on this computer: the same SQL, translated and run by DuckDB on a small made-up copy of Taobao's tables."""
import datetime as dt
import re
import types

import duckdb
import sqlglot
from odps.types import Column, Record

START = 1492790400              # 2017-04-22 00:00 in Beijing
KINDS, SIZE = ["pv", "cart", "fav", "buy"], 40000


def tables(con):
    con.execute("select setseed(0.4); attach ':memory:' as bigdata_public_dataset; create schema bigdata_public_dataset.commerce")
    con.execute("set schema = 'bigdata_public_dataset.commerce'")
    con.execute(f"""create table behavior_log as select cast(floor(pow(random(), 2) * 900) as bigint) as nick, cast({START} + floor(random() * 22 * 86400) as bigint) as time_stamp,
        ['pv', 'pv', 'pv', 'pv', 'pv', 'pv', 'pv', 'cart', 'fav', 'buy'][cast(floor(random() * 10) as int) + 1] as btag,
        cast(floor(pow(random(), 3) * 60) as bigint) as cate, case when random() < 0.1 then null else cast(floor(random() * 300) as bigint) end as brand from range({SIZE})""")
    con.execute("insert into behavior_log select * from behavior_log using sample 200 rows")
    con.execute(f"""create table adv_raw_sample as select cast(floor(random() * 900) as bigint) as user_id, cast({START} + 14 * 86400 + floor(random() * 8 * 86400) as bigint) as time_stamp,
        cast(floor(random() * 500) as bigint) as adgroup_id, case when random() < 0.6 then '430548_1007' else '430539_1007' end as pid, 0 as clk, 1 as nonclk from range(6000)""")
    con.execute("update adv_raw_sample set clk = 1, nonclk = 0 where random() < 0.05")
    con.execute("update behavior_log set cate = 6261 where cate = 0")               # the busiest category goes by its real number
    con.execute("""create table adv_ad_feature as select range as adgroup_id, cast(floor(random() * 60) as bigint) as cate_id, range // 5 as campaign_id, range // 20 as customer,
        case when random() < 0.3 then null else cast(floor(random() * 300) as bigint) end as brand, round(random() * 500, 2) as price from range(490)""")
    con.execute("""create table user_profile as select range as userid, cast(floor(random() * 97) as bigint) as cms_segid, cast(floor(random() * 13) as bigint) as cms_group_id,
        cast(floor(random() * 2) as bigint) + 1 as final_gender_code, cast(floor(random() * 7) as bigint) as age_level,
        case when random() < 0.5 then null else cast(floor(random() * 3) as bigint) + 1 end as pvalue_level, cast(floor(random() * 3) as bigint) + 1 as shopping_level,
        cast(random() < 0.05 as bigint) as occupation, case when random() < 0.3 then null else cast(floor(random() * 4) as bigint) + 1 end as new_user_class_level from range(850)""")
    con.execute("update user_profile set final_gender_code = 0, pvalue_level = 0, shopping_level = 0, new_user_class_level = 0 where userid = 5")


SUMMARY = """Inputs:
\tbigdata_public_dataset.commerce.behavior_log: Outputs:
\tM1_***_20261231075305587gmjil7xqnrf_SQL_0_0_0_job_0:
\tWorker Count:76
\tInput Records:
\t\tTableScan1: 723268134 (min: 5223879, max: 9653478, avg: 9516685)
\tOutput Records:
\t\tStreamLineWrite1: 406665017 (min: 969745, max: 9539226, avg: 5350855)
R2_1_***_20261231075305587gmjil7xqnrf_SQL_0_0_0_job_0:
\tWorker Count:25
\tInput Records:
\t\tStreamLineRead1: 406665017 (min: 8656029, max: 29456101, avg: 16266600)
\tOutput Records:
\t\tTableSink2: 0 (min: 0, max: 7161755, avg: 16266600)
\t***.default.ads_tb_segment: J4_1_2_***_2026123107590833g6vv4mhioj1_SQL_0_0_0_job_0:
\tWorker Count:4
\tInput Records:
\t\tStreamLineRead1: 3111227 (min: 776248, max: 781176, avg: 777806)\t\tStreamLineRead2: 1061769 (min: 264910, max: 266620, avg: 265442)
"""                             # cut from a real one


class Reader(list):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


class Summary(dict):
    summary_text = SUMMARY


class Odps:
    def __init__(self):
        self.con, self.asked = duckdb.connect(":memory:"), []
        tables(self.con)
        self.con.execute("set schema = 'memory.main'")

    def statement(self, sql):
        """Creates and overwrites tables the way MaxCompute does: only the partitions that the query brings are replaced."""
        if made := re.match(r"create table if not exists (\w+) \((.*?)\)( partitioned by \((.*?)\))?( lifecycle \d+)?$", sql):
            return self.con.execute(f"create table if not exists {made[1]} ({made[2]}{f', {made[4]}' if made[4] else ''})")
        if sql.startswith("from ("):                                    # one pass over the source for several tables
            source, *puts = re.split(r"\n(?=insert overwrite table )", sql)
            whole = lambda put: re.sub(r"\n(where|distribute by)\b|\s*\Z", lambda m: f"\n{source}\n{m[1] or ''}", put, count=1).strip()
            return [self.statement(whole(put)) for put in puts][-1]
        if put := re.match(r"insert overwrite table (\w+)( partition \(([\w, ]+)\))?\s+(select.*)$", sql, re.S):
            query = re.sub(r"\bdistribute by .*$", "", put[4], flags=re.S)
            self.con.execute(f"create or replace temp table came as {self.translated(query)}")
            self.con.execute(f"delete from {put[1]}"+(f" where ({put[3]}) in (select ({put[3]}) from came)" if put[3] else ""))
            return self.con.execute(f"insert into {put[1]} select * from came")
        return self.con.execute(self.translated(sql))

    @staticmethod
    def translated(sql):
        return sqlglot.transpile(sql, read="hive", write="duckdb")[0]

    def execute_sql_cost(self, sql, hints=None):
        return types.SimpleNamespace(input_size=2**30, complexity=1.0, udf_num=0)

    def run_sql(self, sql, hints=None):
        self.asked.append((sql, hints))
        out = self.statement(re.sub(r"--.*", "", sql).strip())
        columns, rows = [Column(d[0], "string") for d in out.description or []], out.fetchall() if out.description else []
        records = Reader([(c.name, x) for c, x in zip(columns, r)] for r in rows)
        now = dt.datetime(2026, 12, 29)
        return types.SimpleNamespace(start_time=now, end_time=now+dt.timedelta(seconds=3), open_reader=lambda **how: records, wait_for_success=lambda: None,
                                     get_task_summary=lambda: Summary(Cost=dict(CPU=100, Memory=200, Input=2**30)))

    def get_table(self, name, project=None, schema=None):
        columns = self.con.execute("select column_name, data_type from information_schema.columns where table_catalog = ? and table_name = ? order by ordinal_position",
                                   [project or "memory", name]).fetchall()
        columns = [Column(c, "string" if t == "VARCHAR" else "double" if t == "DOUBLE" else "bigint") for c, t in columns]
        whole = Reader()
        whole.read_all = lambda: self.con.execute(f"select * from {name}").to_arrow_table()
        return types.SimpleNamespace(reload=lambda: None, size=2**30, table_schema=types.SimpleNamespace(columns=columns, partitions=[]), open_reader=lambda arrow: whole)


__all__ = ["Odps", "Record"]
