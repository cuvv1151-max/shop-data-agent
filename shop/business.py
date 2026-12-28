"""The lines of business that the assistant can serve. The program is the same for all of them; what differs is listed here."""
import dataclasses
import importlib
from pathlib import Path
from typing import Any, Callable

from . import build, docs, quality
from .lineage import Queries


@dataclasses.dataclass(frozen=True)
class Business:
    name: str
    about: str                      # how the instructions for the model begin
    today: str
    db: Path                        # the warehouse, a DuckDB file
    knowledge: Path                 # the documents
    queries: Callable[[], Any]      # the SQL behind the tables, for the lineage
    checks: Any                     # something with KEYS, FIRST, LAST and check(con, table, day, queries), such as the module quality


OLIST = Business("olist", "你是一家电商公司的数据助手，回答同事关于经营数据的问题。", "2018-08-22", build.DB, docs.KNOWLEDGE, Queries, quality)


def find(name):
    """A line of business by its name. Every one but the first lives in a folder of its own and is loaded when it is asked for."""
    if name == OLIST.name:
        return OLIST
    return importlib.import_module({"taobao": "big.business"}[name]).TAOBAO
