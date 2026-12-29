"""The five reports on this computer, for the assistant. They come down from MaxCompute once and live in small files after that.

    python -m big.reports --fetch     # big/results/*.csv, from the tables that the pipeline filled; then the same as below
    python -m big.reports             # data/taobao.duckdb from these files; needs no account

Whole reports would be hundreds of thousands of rows, nearly all of them for categories that hardly anybody looks at. The files keep the
totals and the busiest categories.
"""
import csv
import sys

import duckdb

from . import DATA, HOME
from .build import COLUMNS, PARTS, REAL, REPORTS, TEXT
from .cloud import Cloud

TOP = 100
FILES = HOME/"results"
BUSY = {"ads_tb_traffic_daily": ("ads_tb_traffic_daily", "pv"), "ads_tb_funnel": ("ads_tb_traffic_daily", "pv"), "ads_tb_ad_daily": ("ads_tb_ad_daily", "impressions")}


def statement(table):
    """What to bring: everything, or the totals and the categories that are busiest over all days."""
    columns = ", ".join([*PARTS[table], *COLUMNS[table]])
    if table not in BUSY:
        return f"select {columns} from {table}"
    where, by = BUSY[table]
    busiest = f"select category, sum({by}) as n from {where} where category <> '全部' group by category order by n desc, category limit {TOP}"
    return f"select {columns} from {table} where category = '全部' or category in (select category from ({busiest}) as busy)"


def fetch(cloud, folder=FILES, say=print):
    folder.mkdir(parents=True, exist_ok=True)
    for table in REPORTS:
        got = cloud.run(f"取 {table}", statement(table), rows="all")
        rows = sorted(got["rows"], key=lambda row: [str(x) for x in row])
        with open(folder/f"{table}.csv", "w", encoding="utf-8", newline="") as f:
            out = csv.writer(f, lineterminator="\n")
            out.writerow(got["columns"])
            out.writerows(rows)
        say(f"  {table:24}{len(rows):7,} 行")


def load(folder=FILES, db=DATA/"taobao.duckdb"):
    """A new warehouse from the files, with days as dates. An empty field is a number that does not exist yet."""
    db.parent.mkdir(parents=True, exist_ok=True)
    kinds = {TEXT: "varchar", REAL: "double"}
    new = db.with_suffix(".new")
    new.unlink(missing_ok=True)
    with duckdb.connect(str(new)) as con:
        for table in REPORTS:
            columns = dict.fromkeys(PARTS[table], "date") | {c: kinds.get(t, "bigint") for c, t in COLUMNS[table].items()}
            con.execute(f"create table {table} as select * from read_csv(?, header = true, columns = {columns})", [str(folder/f"{table}.csv")])
    new.replace(db)
    return db


if __name__ == "__main__":
    if "--fetch" in sys.argv:
        fetch(Cloud())
    print(f"建好了 {load()}")
