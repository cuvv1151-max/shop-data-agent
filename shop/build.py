"""Builds the warehouse: the CSV files become the ods_ tables, then every file in sql/ becomes the table of its name.

    python -m shop.build          # data/shop.duckdb, a few seconds
"""
import sys
import time
from pathlib import Path

import duckdb

from . import DATA, ROOT, data
from .lineage import Queries
from .quality import schedule

DB = DATA/"shop.duckdb"
SQL = ROOT/"sql"
TEXT, TIME, MONEY, WHOLE, REAL = "varchar", "timestamp", "decimal(12,2)", "integer", "double"
COLUMNS = {     # the source columns as they are, spelling mistakes included; only the types are ours
    "ods_customers": dict(customer_id=TEXT, customer_unique_id=TEXT, customer_zip_code_prefix=TEXT, customer_city=TEXT, customer_state=TEXT),
    "ods_geolocation": dict(geolocation_zip_code_prefix=TEXT, geolocation_lat=REAL, geolocation_lng=REAL, geolocation_city=TEXT,
                            geolocation_state=TEXT),
    "ods_order_items": dict(order_id=TEXT, order_item_id=WHOLE, product_id=TEXT, seller_id=TEXT, shipping_limit_date=TIME, price=MONEY,
                            freight_value=MONEY),
    "ods_order_payments": dict(order_id=TEXT, payment_sequential=WHOLE, payment_type=TEXT, payment_installments=WHOLE, payment_value=MONEY),
    "ods_order_reviews": dict(review_id=TEXT, order_id=TEXT, review_score=WHOLE, review_comment_title=TEXT, review_comment_message=TEXT,
                              review_creation_date=TIME, review_answer_timestamp=TIME),
    "ods_orders": dict(order_id=TEXT, customer_id=TEXT, order_status=TEXT, order_purchase_timestamp=TIME, order_approved_at=TIME,
                       order_delivered_carrier_date=TIME, order_delivered_customer_date=TIME, order_estimated_delivery_date=TIME),
    "ods_products": dict(product_id=TEXT, product_category_name=TEXT, product_name_lenght=WHOLE, product_description_lenght=WHOLE,
                         product_photos_qty=WHOLE, product_weight_g=WHOLE, product_length_cm=WHOLE, product_height_cm=WHOLE,
                         product_width_cm=WHOLE),
    "ods_sellers": dict(seller_id=TEXT, seller_zip_code_prefix=TEXT, seller_city=TEXT, seller_state=TEXT),
    "ods_category_names": dict(product_category_name=TEXT, product_category_name_english=TEXT),
}
SEEDS = {"seed_category_zh": (SQL/"seeds"/"category_zh.csv", dict(category=TEXT, category_zh=TEXT))}


def load(con, source=data.SOURCE):
    """The source tables and the hand-made one with Chinese category names."""
    files = {table: (Path(source)/data.FILES[table][0], columns) for table, columns in COLUMNS.items()} | SEEDS
    for table, (path, columns) in files.items():
        names = "{"+", ".join(f"'{k}': '{v}'" for k, v in columns.items())+"}"
        con.execute(f"create table {table} as select * from read_csv(?, header=true, columns={names}, quote='\"')", [str(path)])


def run(con, folder=SQL, say=lambda *a: None):
    """Every file of the folder in the order of its dependencies; returns the seconds each took."""
    queries, seconds = Queries(folder), {}
    for table in queries.order():
        start = time.perf_counter()
        con.execute(queries.text[table])
        seconds[table] = time.perf_counter()-start
        say(f"  {table:24}{con.execute(f'select count(*) from {table}').fetchone()[0]:>9,} 行  {seconds[table]:6.2f} 秒")
    return seconds


def build(path=DB, source=data.SOURCE, say=print):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_suffix(".new")
    new.unlink(missing_ok=True)
    with duckdb.connect(str(new)) as con:
        load(con, source)
        run(con, say=say)
        schedule(con, Queries())
        con.execute("checkpoint")
    new.replace(path)
    return path


if __name__ == "__main__":
    data.fetch()
    print("建表 ……", flush=True)
    print(f"完成：{build()}")
