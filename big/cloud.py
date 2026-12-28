"""The one door to MaxCompute. Every query is priced before it runs and written down afterwards: seconds, gigabytes read, and what
is billed for, which is gigabytes times the complexity of the query. A limit over all runs stops before the free quota is used up."""
import datetime as dt
import json
import re
import time

from . import DATA, key

LIMIT = 800.                                    # GB x complexity; the free quota of a new account covers about 1,100
HINTS = {"odps.namespace.schema": "true", "odps.sql.type.system.odps2": "true", "odps.sql.allow.fullscan": "true"}
PUBLIC = "bigdata_public_dataset.commerce"


class OverLimit(RuntimeError):
    pass


def plain(x):
    """A value of a result as something that can go into a JSON file."""
    if x is None or isinstance(x, (int, float, str, bool)):
        return x
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    if isinstance(x, (dt.date, dt.datetime)):
        return str(x)
    return float(x)


class Cloud:
    def __init__(self, odps=None, ledger=DATA/"scanned.json", limit=LIMIT):
        self.secret = ""
        if odps is None:
            from odps import ODPS
            given = key.read()
            if not given:
                raise SystemExit("还没有 MaxCompute 的密钥，先运行：python -m big.key")
            self.secret = given["id"]
            odps = ODPS(given["id"], given["secret"], given["project"], endpoint=f"https://service.{given['region']}.maxcompute.aliyun.com/api")
        self.odps, self.ledger, self.limit = odps, ledger, limit

    @property
    def billed(self):
        """GB x complexity of all queries so far."""
        return json.loads(self.ledger.read_text())["billed"] if self.ledger.exists() else 0.

    def price(self, sql, **hints):
        """(gigabytes a query will read, its complexity)"""
        cost = self.odps.execute_sql_cost(sql, hints=HINTS | hints)
        return (cost.input_size or 0)/2**30, float(cost.complexity or 1)

    def run(self, name, sql, rows=False, **hints):
        """Runs one statement. Returns its record; with rows=True also the columns and rows of its result."""
        moves = re.match(r"\s*(--.*\n\s*)*(create|drop|alter|analyze)\b", sql, re.I)        # statements that read no data
        gb, complexity = (0., 0.) if moves else self.price(sql, **hints)
        if self.billed+gb*complexity > self.limit:
            raise OverLimit(f"{name} 要扫 {gb*complexity:.0f} GB，加上已经用掉的 {self.billed:.0f} GB 会超过 {self.limit:.0f} GB 的上限")
        start = time.perf_counter()
        instance = self.odps.execute_sql(sql, hints=HINTS | hints)
        waited = time.perf_counter()-start
        cost = None if moves else instance.get_task_cost()
        inside = (instance.end_time-instance.start_time).total_seconds() if instance.end_time and instance.start_time else None
        out = dict(name=name, seconds=inside, waited=round(waited, 1), gb=round(gb, 4), complexity=complexity,
                   billed=round(gb*complexity, 4), cpu=cost and cost.cpu_cost, memory=cost and cost.memory, hints=hints)
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        self.ledger.write_text(json.dumps(dict(billed=round(self.billed+gb*complexity, 4))))
        if rows:
            with instance.open_reader() as reader:
                found = [list(record) for record in reader]         # every record as (column, value) pairs
            out["columns"], out["rows"] = [c for c, _ in found[0]] if found else [], [[plain(x) for _, x in r] for r in found]
        return out

    def explain(self, error):
        """The text of an error without the name of the account."""
        text = f"{type(error).__name__}: {error}"
        return (text.replace(self.secret, "***") if self.secret else text)[:1500]
