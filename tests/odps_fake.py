"""MaxCompute on this computer: the same SQL, translated and run by DuckDB on a small made-up copy of Taobao's tables."""
import datetime as dt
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
    con.execute("""create table adv_ad_feature as select range as adgroup_id, cast(floor(random() * 60) as bigint) as cate_id, range // 5 as campaign_id, range // 20 as customer,
        case when random() < 0.3 then null else cast(floor(random() * 300) as bigint) end as brand, round(random() * 500, 2) as price from range(490)""")
    con.execute("""create table user_profile as select range as userid, cast(floor(random() * 97) as bigint) as cms_segid, cast(floor(random() * 13) as bigint) as cms_group_id,
        cast(floor(random() * 2) as bigint) + 1 as final_gender_code, cast(floor(random() * 7) as bigint) as age_level,
        case when random() < 0.5 then null else cast(floor(random() * 3) as bigint) + 1 end as pvalue_level, cast(floor(random() * 3) as bigint) + 1 as shopping_level,
        cast(random() < 0.05 as bigint) as occupation, case when random() < 0.3 then null else cast(floor(random() * 4) as bigint) + 1 end as new_user_class_level from range(850)""")


class Reader(list):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


class Odps:
    def __init__(self):
        self.con, self.asked = duckdb.connect(":memory:"), []
        tables(self.con)
        self.con.execute("set schema = 'memory.main'")

    def execute_sql_cost(self, sql, hints=None):
        return types.SimpleNamespace(input_size=2**30, complexity=1.0, udf_num=0)

    def execute_sql(self, sql, hints=None):
        self.asked.append((sql, hints))
        out = self.con.execute(sqlglot.transpile(sql, read="hive", write="duckdb")[0])
        columns, rows = [Column(d[0], "string") for d in out.description or []], out.fetchall() if out.description else []
        records = Reader([(c.name, x) for c, x in zip(columns, r)] for r in rows)
        now = dt.datetime(2026, 12, 29)
        return types.SimpleNamespace(start_time=now, end_time=now+dt.timedelta(seconds=3), open_reader=lambda: records,
                                     get_task_cost=lambda: types.SimpleNamespace(cpu_cost=100, memory=200, input_size=2**30))

    def get_table(self, name, project=None, schema=None):
        columns = self.con.execute("select column_name, data_type from information_schema.columns where table_catalog = ? and table_name = ? order by ordinal_position",
                                   [project, name]).fetchall()
        columns = [Column(c, "string" if t == "VARCHAR" else "double" if t == "DOUBLE" else "bigint") for c, t in columns]
        return types.SimpleNamespace(reload=lambda: None, size=2**30, table_schema=types.SimpleNamespace(columns=columns, partitions=[]))


__all__ = ["Odps", "Record"]
