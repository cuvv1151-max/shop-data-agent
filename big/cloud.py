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
WAITS = (2, 5, 10, 20, 40, 60, 60, 60)          # seconds before asking once more when the connection broke, about four minutes in all


class OverLimit(RuntimeError):
    pass


def broken(error):
    """Whether it was the connection that failed, and not the service that said no."""
    from requests import RequestException
    from urllib3.exceptions import HTTPError
    return isinstance(error, (RequestException, HTTPError, ConnectionError, TimeoutError))


def complexity(sql):
    """How MaxCompute weighs a query for billing: by the number of its joins, groupings, sortings, distincts, windows and insertions."""
    sql = re.sub(r"--.*|/\*.*?\*/", "", sql.lower())
    count = lambda pattern: len(re.findall(pattern, sql))
    n = count(r"\bjoin\b")+count(r"\bgroup\s+by\b")+count(r"(?<!partition by )\border\s+by\b(?![^()]*\brows\b)")+count(r"\bdistinct\b")+count(r"\bover\s*\(")
    n += max(count(r"\binsert\b")-1, 1)
    return 1. if n <= 3 else 1.5 if n <= 6 else 2. if n <= 19 else 4.


def plain(x):
    """A value of a result as something that can go into a JSON file."""
    if x is None or isinstance(x, (int, float, str, bool)):
        return x
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    if isinstance(x, (dt.date, dt.datetime)):
        return str(x)
    return float(x)


def stages(text):
    """What the summary of a job says of its stages: how many machines, and how much the busiest one had to do beside the average one."""
    out, stage = {}, None
    for line in (text or "").splitlines():
        if head := re.match(r"\s*([MRJ]\d+(?:_\d+)*)\s*:\s*$", line):
            stage, part = out.setdefault(head[1], {}), None
        elif stage is None:
            continue
        elif found := re.search(r"instance count:\s*(\d+)", line):
            stage["machines"] = int(found[1])
        elif found := re.search(r"^\s*run time:\s*([\d.]+)", line):
            stage["seconds"] = float(found[1])
        elif found := re.search(r"^\s*(instance time|input records|output records):", line):
            part = found[1]
        elif found := re.search(r"min:\s*([\d.]+),\s*max:\s*([\d.]+),\s*avg:\s*([\d.]+)", line):
            if part == "instance time":
                stage["slowest"], stage["average"] = float(found[2]), float(found[3])
            elif part == "input records":
                stage["most_rows"] = stage.get("most_rows", 0)+int(float(found[2]))
                stage["average_rows"] = stage.get("average_rows", 0)+int(float(found[3]))
    return out


class Cloud:
    def __init__(self, odps=None, ledger=DATA/"scanned.json", limit=LIMIT):
        self.secret = self.project = ""
        if odps is None:
            given = key.read()
            if not given:
                raise SystemExit("还没有 MaxCompute 的密钥，先运行：python -m big.key")
            self.secret, self.project = given["id"], given["project"]
            odps = key.connect(**given)
        self.odps, self.ledger, self.limit = odps, ledger, limit

    @property
    def billed(self):
        """GB x complexity of all queries so far."""
        return json.loads(self.ledger.read_text())["billed"] if self.ledger.exists() else 0.

    def steady(self, work):
        """Does the work, and does it once more after a while when the connection breaks. All statements here may run twice: they overwrite."""
        for wait in (*WAITS, None):
            try:
                return work()
            except Exception as error:
                if wait is None or not broken(error):
                    raise
                print(f"  网络断了一下，{wait} 秒后接着来", flush=True)
                time.sleep(wait)

    def price(self, sql, **hints):
        """(gigabytes a query will read, its complexity)"""
        cost = self.steady(lambda: self.odps.execute_sql_cost(sql, hints=HINTS | hints))
        return (cost.input_size or 0)/2**30, float(cost.complexity or 1)

    def run(self, name, sql, rows=False, **hints):
        """Runs one statement. Returns its record; with rows=True also the columns and rows of its result, with
        rows="all" even if they are more than ten thousand."""
        moves = re.match(r"\s*(--.*\n\s*)*(create|drop|alter|analyze)\b", sql, re.I)        # statements that read no data
        priced = True
        try:
            gb, weight = (0., 0.) if moves else self.price(sql, **hints)
        except Exception as error:                  # if the query itself is wrong, running it says so and is free
            if broken(error):
                raise
            gb, weight, priced = 0., complexity(sql), False
        if self.billed+gb*weight > self.limit or not priced and self.billed > .9*self.limit:
            raise OverLimit(f"{name} 要扫 {gb*weight:.0f} GB，加上已经用掉的 {self.billed:.0f} GB 会超过 {self.limit:.0f} GB 的上限")
        start = time.perf_counter()
        instance = self.steady(lambda: self.odps.run_sql(sql, hints=HINTS | hints))
        self.steady(instance.wait_for_success)
        waited = time.perf_counter()-start
        summary = None if moves else self.summary(instance)
        inside = (instance.end_time-instance.start_time).total_seconds() if instance.end_time and instance.start_time else None
        cost = (summary or {}).get("Cost") or {}
        read = (cost.get("Input") or 0)/2**30
        gb = gb if priced else read
        out = dict(name=name, seconds=inside, waited=round(waited, 1), gb=round(gb, 4), complexity=weight, billed=round(gb*weight, 4), hints=hints)
        if summary is not None:
            out |= dict(priced=priced, cpu=cost.get("CPU"), memory=cost.get("Memory"), read=round(read, 4), text=self.hide(summary.summary_text or ""))
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        self.ledger.write_text(json.dumps(dict(billed=round(self.billed+gb*weight, 4))))
        if rows:
            def read():
                with instance.open_reader(**(dict(tunnel=True, limit=False) if rows == "all" else {})) as reader:
                    return [list(record) for record in reader]      # every record as (column, value) pairs
            found = self.steady(read)
            out["columns"], out["rows"] = [c for c, _ in found[0]] if found else [], [[plain(x) for _, x in r] for r in found]
        return out

    def summary(self, instance):
        """What MaxCompute says of a finished job. A missing summary stops nothing."""
        try:
            return self.steady(instance.get_task_summary)
        except Exception:
            return None

    def table(self, name):
        """A whole table without partitions as an Arrow table, through the tunnel."""
        def read():
            with self.odps.get_table(name).open_reader(arrow=True) as reader:
                return reader.read_all()
        return self.steady(read)

    def hide(self, text):
        """A text without the key, the name or number of the account, and the name of the project."""
        for word in (self.secret, self.project):
            if word:
                text = text.replace(word, "***")
        return re.sub(r"(?i)\b(aliyun|ram)\$[^\s,;'\"\]})]+|\bLTAI\w+|\b\d{16}\b|[\w.+-]+@[\w-]+(\.[\w-]+)+", "***", text)

    def explain(self, error):
        return self.hide(f"{type(error).__name__}: {error}")[:1500]
