"""Where every column comes from and what depends on it, read from the SQL itself, never written by hand.

    python -m shop.lineage ads_ops_daily.gmv      # the columns it is made of, down to the source tables
    python -m shop.lineage --impact ods_order_payments
    python -m shop.lineage --repeats sql_before   # the same piece of work done in several files
"""
import collections
import functools
import hashlib
import sys
from pathlib import Path

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.pushdown_projections import pushdown_projections
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, build_scope

from . import ROOT

DIALECT = "duckdb"


def source_of(scope, name):
    source = scope.sources[name]
    return source if isinstance(source, Scope) else source.name


def branches(scope):
    """The queries that a union puts under each other, or the one query."""
    return [b for s in scope.set_operation_scopes for b in branches(s)] if scope.set_operation_scopes else [scope]


def follow(scope, column, deciding=True):
    """The columns of real tables behind one column of a query, through its sub-queries. With `deciding`, also what decides
    whether there is a value at all: the filters of those sub-queries and the keys of a left join."""
    source = source_of(scope, column.table)
    if not isinstance(source, Scope):
        found = {(source, column.name)}
    elif isinstance(source.expression, exp.Unnest):         # a list unfolded into rows: what the list is made of
        found = read(scope, source.expression, deciding)
    else:
        place, found = [e.alias_or_name for e in source.expression.selects].index(column.name), set()
        for one in branches(source):
            found |= read(one, one.expression.selects[place], deciding) | (rows(one) if deciding else set())
    for join in scope.expression.args.get("joins") or [] if deciding else []:
        if join.side == "LEFT" and join.alias_or_name == column.table:
            keys = list(join.args["on"].find_all(exp.Column))
            found |= {c for x in keys if x.table != column.table for c in follow(scope, x)}
            found |= {(source, x.name) for x in keys if x.table == column.table and not isinstance(source, Scope)}
    return found


def read(scope, expression, deciding=True):
    return {c for column in expression.find_all(exp.Column) for c in follow(scope, column, deciding)}


def rows(scope):
    """What decides which rows a query has and how they are grouped."""
    query, found = scope.expression, set()
    for part in ("where", "group", "having", "qualify"):
        if query.args.get(part):
            found |= read(scope, query.args[part])
    first = query.args.get("from_") or query.args.get("from")
    joins = query.args.get("joins") or []
    for name in [first.this.alias_or_name, *(j.alias_or_name for j in joins if j.side != "LEFT")]:
        if isinstance(source := source_of(scope, name), Scope):
            if isinstance(source.expression, exp.Unnest):
                found |= read(scope, source.expression)
            else:
                found |= {c for one in branches(source) for c in rows(one)}
    for join in joins:
        if join.side != "LEFT" and join.args.get("on"):
            found |= read(scope, join.args["on"])
    return found


def neutral(query):
    """The query with its parts and aliases numbered in their order."""
    own, names = {c.alias for c in query.find_all(exp.CTE)}, {}
    parts = [p for p in query.find_all(exp.CTE, exp.Table, exp.Subquery) if p.alias]
    for part in parts:
        names.setdefault(part.alias, f"part_{len(names)}")
    for column in query.find_all(exp.Column):
        if column.table in names:
            column.set("table", exp.to_identifier(names[column.table]))
    for part in parts:
        if isinstance(part, exp.Table) and part.name in own:
            part.set("this", exp.to_identifier(names[part.name]))
        part.args["alias"].set("this", exp.to_identifier(names[part.alias]))
    return query


class Queries:
    """The SQL files of a folder: one file, one table, one query. Or the same as texts, with the columns of the source tables."""

    def __init__(self, folder=ROOT/"sql", texts=None, sources=None):
        self.text, self.sources = texts or {p.stem: p.read_text(encoding="utf-8") for p in sorted(Path(folder).glob("*.sql"))}, sources
        self.query, self.reads = {}, {}
        for table, text in self.text.items():
            create = sqlglot.parse_one(text, dialect=DIALECT)
            if not isinstance(create, exp.Create) or create.this.name != table:
                raise ValueError(f"{table}.sql does not create {table}")
            self.query[table] = create.expression
            own = {cte.alias for cte in create.expression.find_all(exp.CTE)}
            self.reads[table] = sorted({t.name for t in create.expression.find_all(exp.Table)}-own)

    def order(self):
        """The tables, each after those it reads."""
        done, out = set(), []

        def visit(table, path=()):
            if table in path:
                raise ValueError(" -> ".join([*path, table]))
            if table in self.query and table not in done:
                for other in self.reads[table]:
                    visit(other, (*path, table))
                done.add(table)
                out.append(table)
        for table in self.query:
            visit(table)
        return out

    def upstream(self, table):
        """All tables that this one is made from, near and far."""
        found = set()
        for other in self.reads.get(table, []):
            found |= {other} | self.upstream(other)
        return found

    def downstream(self, table):
        """All tables that change when this one does."""
        return {t for t in self.query if table in self.upstream(t)}

    @functools.cached_property
    def columns(self):
        """The columns of every table; those of the source tables come from the loader."""
        if self.sources is None:
            from .build import COLUMNS, SEEDS
            known = {t: list(c) for t, c in COLUMNS.items()} | {t: list(c) for t, (_, c) in SEEDS.items()}
        else:
            known = {t: list(c) for t, c in self.sources.items()}
        for table in self.order():
            known[table] = [e.alias_or_name for e in self.query[table].selects]
        return known

    def schema(self):
        return {t: {c: "text" for c in cs} for t, cs in self.columns.items()}

    @functools.cached_property
    def direct(self):
        """{(table, column): the columns one step up that decide its value}. Two kinds count: what the expression reads, and what
        decides which rows are there (where, group by, joins). A left join only decides about the columns taken from it."""
        out, schema = {}, self.schema()
        for table, query in self.query.items():
            scope = build_scope(qualify(query.copy(), schema=schema, dialect=DIALECT))
            for e in scope.expression.selects:
                out[table, e.alias_or_name] = (frozenset(read(scope, e, False)), frozenset(read(scope, e) | rows(scope)))
        return out

    def origin(self, table, column):
        """The source columns at the end of the chain, following what the expressions read."""
        if table not in self.query:
            return {(table, column)}
        found = set()
        for t, c in self.direct[table, column][0]:
            found |= self.origin(t, c)
        return found

    def impact(self, table, column=None):
        """{table: columns} further down whose values can change when this table, or one column of it, does."""
        found, waiting = set(), [(table, c) for c in ([column] if column else self.columns[table])]
        while waiting:
            here = waiting.pop()
            for key, (_, parents) in self.direct.items():
                if here in parents and key not in found and key[0] != table:
                    found.add(key)
                    waiting.append(key)
        return {t: [c for c in self.columns[t] if (t, c) in found] for t in self.order() if any(k[0] == t for k in found)}

    def meaning(self, table, column=None):
        """A fingerprint of what the SQL says: for one column only what that column depends on. Layout, comments and the names of
        the parts do not count."""
        query = qualify(self.query[table].copy(), schema=self.schema(), dialect=DIALECT)
        if column:
            keep = [e for e in query.selects if e.alias_or_name == column]
            if not keep:
                raise KeyError(f"{table}.{column}")
            query.set("expressions", keep)
        query = neutral(pushdown_projections(query))
        return hashlib.sha256(query.sql(dialect=DIALECT, comments=False, normalize=True).encode()).hexdigest()[:12]


def repeats(folder, least=2):
    """Pieces of work that appear in several files: sub-queries that say the same once names are set aside."""
    seen = collections.defaultdict(set)
    for table, query in Queries(folder).query.items():
        for part in [c.this for c in query.find_all(exp.CTE)]+[s.this for s in query.find_all(exp.Subquery)]:
            if part.find(exp.Table):
                seen[part.sql(dialect=DIALECT, comments=False, normalize=True)].add(table)
    return sorted(((sql, sorted(t)) for sql, t in seen.items() if len(t) >= least), key=lambda x: (-len(x[1]), x[0]))


def main(argv):
    if argv[:1] == ["--repeats"]:
        for sql, tables in repeats(argv[1]):
            print(f"{len(tables)} 个文件里都有（{'、'.join(tables)}）：\n    {sql}\n")
        return
    q = Queries()
    if argv[:1] == ["--impact"]:
        table, _, column = argv[1].partition(".")
        print(f"{argv[1]} 变了会影响：")
        for t, columns in q.impact(table, column or None).items():
            print(f"  {t}：{'全部字段' if columns == q.columns[t] else '、'.join(columns)}")
        return
    table, _, column = argv[0].partition(".")
    for c in [column] if column else q.columns[table]:
        print(f"{table}.{c} <- {'、'.join('.'.join(x) for x in sorted(q.origin(table, c))) or '（没有直接来源的字段）'}")


if __name__ == "__main__":
    main(sys.argv[1:])
