"""The reports before and after the repeated work was merged: the same rows, and the time both ways take.

    python -m shop.compare        # results/merge.json
"""
import json
import statistics

import duckdb

from . import ROOT
from .build import SQL, load, run
from .lineage import Queries, repeats

BEFORE = ROOT/"sql_before"


def differences(con, left, right):
    """Rows that only one of the two has, counted with their repeats."""
    count = lambda a, b: con.execute(f"select count(*) from (select * from {a} except all select * from {b})").fetchone()[0]
    return count(left, right), count(right, left)


def compare(times=5):
    out, before, after = {}, [], []
    for k in range(times):
        with duckdb.connect(":memory:") as con:
            load(con)
            con.execute("create schema old")
            names = Queries(BEFORE).order()
            old = {}
            for table in names:                 # the old files name their table without a schema; it is moved aside after each run
                old |= run_one(con, table)
                con.execute(f"create table old.{table} as select * from {table}; drop table {table}")
            new = run(con, SQL)
            before.append(sum(old.values()))
            after.append(sum(new.values()))
            if not k:
                out["tables"] = {t: dict(rows=con.execute(f"select count(*) from {t}").fetchone()[0], only_before=a, only_after=b)
                                 for t in names for a, b in [differences(con, f"old.{t}", t)]}
    out["seconds_before"], out["seconds_after"] = (round(statistics.median(x), 3) for x in (before, after))
    out["repeated_pieces"] = [dict(files=files, sql=sql) for sql, files in repeats(BEFORE)]
    out["repeated_pieces_after"] = [dict(files=files, sql=sql) for sql, files in repeats(SQL)]
    return out


def run_one(con, table):
    import time
    start = time.perf_counter()
    con.execute((BEFORE/f"{table}.sql").read_text(encoding="utf-8"))
    return {table: time.perf_counter()-start}


if __name__ == "__main__":
    result = compare()
    path = ROOT/"results"/"merge.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    for t, r in result["tables"].items():
        print(f"{t:24}{r['rows']:>7,} 行，只在旧结果里 {r['only_before']}，只在新结果里 {r['only_after']}")
    print(f"重复的 SQL 片段：合并前 {len(result['repeated_pieces'])} 处，合并后 {len(result['repeated_pieces_after'])} 处")
    print(f"8 张报表的总耗时：合并前 {result['seconds_before']} 秒，合并后（含中间表）{result['seconds_after']} 秒")
