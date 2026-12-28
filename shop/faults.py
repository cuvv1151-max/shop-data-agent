"""A connection to the warehouse, as it is or with one thing broken on purpose. The files on disk never change: what a fault
touches is built again in memory, and everything made from it follows.

    connect("half_day", day="2018-08-09")
"""
import datetime as dt
from pathlib import Path

import duckdb

from .build import DB, SQL
from .lineage import Queries

ORDERS_ON = "(select order_id from shop.ods_orders where order_purchase_timestamp::date between date '{first}' and date '{last}')"


def half_day(day, hour=12):
    """The load of a day stopped at noon."""
    return "ods_orders", f"""select * from shop.ods_orders
        where not (order_purchase_timestamp::date = date '{day}' and hour(order_purchase_timestamp) >= {hour})"""


def no_state(day, state):
    """One state's orders of a day never came."""
    return "ods_orders", f"""select o.* from shop.ods_orders as o join shop.ods_customers as c on o.customer_id = c.customer_id
        where not (o.order_purchase_timestamp::date = date '{day}' and c.customer_state = '{state}')"""


def twice(table, first, last=None):
    """The rows of these days were loaded twice."""
    return table, f"""select * from shop.{table} union all
        select * from shop.{table} where order_id in {ORDERS_ON.format(first=first, last=last or first)}"""


def short_zip():
    """Somebody took the zeros in front of the postcodes away again."""
    return "dim_customer", "select * replace (ltrim(zip, '0') as zip) from shop.dim_customer"


def names_cut(keep=25):
    """The table of category names came with its first rows only."""
    return "ods_category_names", f"select * from shop.ods_category_names limit {keep}"


def zips_cut(start="0"):
    """The table of coordinates misses all postcodes that begin with this digit."""
    return "ods_geolocation", f"select * from shop.ods_geolocation where geolocation_zip_code_prefix not like '{start}%'"


def late(task, day, clock):
    """One nightly run ended hours late, and so did all that wait for it."""
    queries = Queries()
    behind = sorted(queries.downstream(task))
    end = dt.datetime.combine(dt.date.fromisoformat(str(day))+dt.timedelta(1), dt.time.fromisoformat(clock))
    return "ops_task_run", f"""select task, biz_date, due_at,
        case when biz_date = date '{day}' and task = '{task}' then timestamp '{end}'
             when biz_date = date '{day}' and task in ({", ".join(f"'{t}'" for t in behind) or "''"})
             then timestamp '{end}' + (finished_at - (select finished_at from shop.ops_task_run where biz_date = date '{day}' and task = '{task}'))
             else finished_at end as finished_at, total_rows
        from shop.ops_task_run"""


FAULTS = {f.__name__: f for f in (half_day, no_state, twice, short_zip, names_cut, zips_cut, late)}


def connect(fault=None, /, db=DB, **how):
    con = duckdb.connect(":memory:")
    con.execute(f"attach '{Path(db).as_posix()}' as shop (read_only)")
    con.execute("set search_path = 'memory.main,shop.main'")
    if fault:
        table, query = FAULTS[fault](**how)
        con.execute(f"create table memory.main.{table} as {query}")
        queries = Queries(SQL)
        for t in queries.order():
            if t in queries.downstream(table):
                con.execute(queries.text[t].replace(f"create table {t} as", f"create table memory.main.{t} as", 1))
    con.execute("set enable_external_access = false")       # queries read the warehouse and nothing else on this computer
    con.execute("set lock_configuration = true")
    return con
