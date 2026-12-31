"""Taobao's logs as a second line of business for the assistant: the reports that MaxCompute worked out, the SQL behind them and the documents.
The assistant itself is the program in shop/, unchanged.

    python -m big.business               # which documents need another look
    python -m big.business --approve     # somebody has looked: remember the texts and what the SQL says today
"""
import functools
import json
import re
import sys

import sqlglot

from shop.business import Business
from shop.lineage import Queries

from . import DATA, HOME, checks
from .build import LANDING, WORK, Job, text_of
from .look import COLUMNS, TABLES, views


def tables():
    """The public tables with their columns, as the first look found them; before it, as they are described on their page."""
    path = HOME/"runs"/"look.json"
    if path.exists() and all("columns" in t for t in json.loads(path.read_text(encoding="utf-8"))["tables"].values()):
        return json.loads(path.read_text(encoding="utf-8"))["tables"]
    return {t: dict(name=TABLES[t], columns=[dict(name=names.split()[0]) for names in columns.values()]) for t, columns in COLUMNS.items()}


@functools.cache
def queries():
    """The SQL of the pipeline for the lineage: every "insert overwrite" read as the table that it makes."""
    job, texts = Job(views(tables())[0]), {}
    for table in (*LANDING, *WORK):
        query = re.sub(r"--.*", "", job.fill(text_of(table)))
        query = re.sub(r"^\s*insert overwrite table \w+( partition \([\w, ]+\))?\s+", "", query)
        query = re.sub(r"\bdistribute by .*$", "", query, flags=re.S).replace("bigdata_public_dataset.commerce.", "")
        texts[table] = f"create table {table} as {sqlglot.transpile(query, read='hive', write='duckdb')[0]}"
    return Queries(texts=texts, sources={t["name"]: [c["name"].lower() for c in t["columns"]] for t in tables().values()})


TAOBAO = Business("taobao", "你是淘宝数据组的数据助手，回答同事关于用户行为和广告数据的问题。", "2017-05-14", DATA/"taobao.duckdb", HOME/"knowledge", queries, checks)


if __name__ == "__main__":
    from shop import docs, faults
    if "--approve" in sys.argv:
        print(f"已记下 {docs.approve(TAOBAO.knowledge, queries())} 条")
    bad = docs.doubtful(faults.connect(db=TAOBAO.db), TAOBAO.knowledge, queries())
    for k, why in bad.items():
        print(f"待核对  {k}：{'；'.join(why)}")
    print(f"共 {len(docs.read(TAOBAO.knowledge))} 条，{len(bad)} 条待核对")
