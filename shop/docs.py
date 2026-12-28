"""The company documents: about a hundred short entries, each with the columns it speaks about and, where that is possible, a query
that must come back empty as long as the entry is true. Metrics also bring a query to copy from; it is run too, so that it cannot rot.

    python -m shop.docs               # which entries need another look
    python -m shop.docs --approve     # somebody has looked: remember the texts and what the SQL says today
"""
import dataclasses
import functools
import hashlib
import json
import re
import sys
from pathlib import Path

from . import ROOT
from .lineage import Queries

KNOWLEDGE = ROOT/"knowledge"
HEAD = re.compile(r"^## ([a-z]+\.[\w]+)：(.+)$", re.M)


@dataclasses.dataclass(frozen=True)
class Entry:
    id: str
    title: str
    text: str           # what people and the agent read
    sources: tuple      # "table" or "table.column"
    check: str          # a query that finds contradictions, or ""
    file: str

    @property
    def example(self):
        """The query that shows how to get the figure, or "". The reader sees it as the last line of the text."""
        found = re.search(r"^取数：`(.+)`$", self.text, re.M)
        return found[1] if found else ""

    @property
    def prose(self):
        """The text without that query, for the search."""
        return re.sub(r"^取数：`.+`$", "", self.text, flags=re.M).strip()


def read(folder=KNOWLEDGE):
    """All entries in the order of the files."""
    out = []
    for path in sorted(Path(folder).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        heads = list(HEAD.finditer(text))
        for head, after in zip(heads, [*heads[1:], None]):
            body = text[head.end():after.start() if after else len(text)].strip()
            check = "".join(re.findall(r"```sql\n(.*?)```", body, re.S)).strip()
            body = re.sub(r"```sql\n.*?```", "", body, flags=re.S).strip()
            source, _, body = body.partition("\n")
            if not source.startswith("来源："):
                raise ValueError(f"{head[1]}：第一行要写来源")
            out.append(Entry(head[1], head[2].strip(), body.strip(), tuple(s.strip() for s in source[3:].split("，")), check, path.name))
    if len({e.id for e in out}) != len(out):
        raise ValueError("有重复的条目编号")
    return out


def digest(entry):
    return hashlib.sha256(f"{entry.title}\n{entry.text}\n{entry.check}".encode()).hexdigest()[:12]


def meanings(entry, queries):
    """What the SQL says about each source of an entry; source tables have no SQL and stay as they are."""
    out = {}
    for source in entry.sources:
        table, _, column = source.partition(".")
        if table in queries.query:
            out[source] = queries.meaning(table, column or None)
        elif table not in queries.columns and table != "ops_task_run":
            out[source] = "没有这张表"
    return out


def approve(folder=KNOWLEDGE, sql=ROOT/"sql"):
    queries = sql if isinstance(sql, Queries) else Queries(sql)
    seen = {e.id: dict(text=digest(e), sql=meanings_far(e, queries)) for e in read(folder)}
    path = Path(folder)/"approved.json"
    path.write_text(json.dumps(seen, ensure_ascii=False, indent=1)+"\n", encoding="utf-8", newline="\n")
    return len(seen)


def meanings_far(entry, queries):
    """The sources of an entry and everything they are made from, so that a change further up counts too."""
    out = meanings(entry, queries)
    for source in entry.sources:
        table, _, column = source.partition(".")
        for t, c in sorted(ancestors(queries, table, column)):
            out[f"{t}.{c}"] = queries.meaning(t, c)
    return out


@functools.lru_cache(maxsize=4096)
def ancestors(queries, table, column):
    found, waiting = set(), [(table, c) for c in ([column] if column else queries.columns.get(table, []))]
    while waiting:
        here = waiting.pop()
        if here[0] in queries.query:
            for parent in queries.direct[here][1]:
                if parent not in found and parent[0] in queries.query:
                    found.add(parent)
                    waiting.append(parent)
    return frozenset(found)


def changed(folder=KNOWLEDGE, sql=ROOT/"sql"):
    """What speaks against entries before the data are looked at: a text that nobody has approved, or SQL that says something else now."""
    path, queries, out = Path(folder)/"approved.json", sql if isinstance(sql, Queries) else Queries(sql), {}
    approved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for e in read(folder):
        known, why = approved.get(e.id), []
        if known is None:
            why.append("新条目，还没有人核对")
        else:
            if known["text"] != digest(e):
                why.append("文字改过，还没有人核对")
            now = meanings_far(e, queries)
            if other := sorted(k for k in known["sql"].keys() | now.keys() if known["sql"].get(k) != now.get(k)):
                why.append("SQL 改过："+"、".join(other))
        if why:
            out[e.id] = why
    return out


def contradicted(con, folder=KNOWLEDGE):
    """The entries whose own check finds something in the data, or whose query to copy from does not work."""
    out = {}
    for e in read(folder):
        if e.example:
            try:
                works = any(x is not None for row in con.execute(e.example).fetchall() for x in row)
            except Exception:
                works = False
            if not works:
                out[e.id] = ["取数语句跑不通"]
        if e.check:
            try:
                if con.execute(f"select * from ({e.check}) limit 1").fetchall():
                    out[e.id] = out.get(e.id, [])+["和数据不符"]
            except Exception as error:
                out[e.id] = out.get(e.id, [])+[f"检查语句跑不通：{str(error).splitlines()[0][:80]}"]
    return out


def doubtful(con=None, folder=KNOWLEDGE, sql=ROOT/"sql", known=None):
    """{entry: why it needs another look}. `known` is what changed() found, for those who ask often."""
    out = dict(changed(folder, sql) if known is None else known)
    for k, why in (contradicted(con, folder) if con is not None else {}).items():
        out[k] = out.get(k, [])+why
    return out


if __name__ == "__main__":
    from .faults import connect
    if "--approve" in sys.argv:
        print(f"已记下 {approve()} 条")
    entries, bad = read(), doubtful(connect())
    for k, why in bad.items():
        print(f"待核对  {k}：{'；'.join(why)}")
    print(f"共 {len(entries)} 条，{sum(bool(e.check) for e in entries)} 条带检查语句，{len(bad)} 条待核对")
