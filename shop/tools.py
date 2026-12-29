"""What the agent can do: read the documents, follow the lineage, query the warehouse, check the data, draw a chart, hand in an answer.
Every tool returns plain data and never raises: what goes wrong comes back as {"error": …} for the model to read."""
import datetime as dt
import decimal
import json
import re
import threading

import sqlglot
from sqlglot import exp

from . import quality
from .lineage import DIALECT, Queries

ROWS, SECONDS = 50, 20
AS_CAUSE = {"重复数据": "数据重复"}         # the quality rules whose name differs from that of the cause
CAUSES = ["统计日期不同", "是否含取消订单", "是否只算已签收", "是否含运费", "是否扣代金券", "付款与应付有差", "同一对象重复计入", "比率直接取平均",
          "口径变更", "观察期不够", "订单量变化", "客单价变化", "促销活动", "外部事件", "数据缺失", "数据重复", "关联失败", "产出延迟"]


def spec(name, description, required=(), **properties):
    return dict(type="function", function=dict(name=name, description=description, parameters=dict(
        type="object", properties=properties, required=list(required), additionalProperties=False)))


text = lambda description, **more: dict(type="string", description=description, **more)
SPECS = {s["function"]["name"]: s for s in [
    spec("search_docs", "在公司文档里查口径、业务规则、表说明、变更记录、排查方法和外部事件。用一句话描述要查的内容，返回最相关的几条。"
         "状态是“待核对”的条目可能已经过时，不能直接引用。", ["query"], query=text("要查什么，例如：财务月报的收入怎么算")),
    spec("get_lineage", "查血缘。up：一张表或一个字段是从哪些表、哪些字段算出来的；down：它变了以后，下游哪些表的哪些字段的数值会跟着变。",
         ["table", "direction"], table=text("表名"), column=text("字段名，不填表示整张表"), direction=text("方向", enum=["up", "down"])),
    spec("run_sql", f"在 DuckDB 里执行一条只读查询，返回前 {ROWS} 行。金额、日期都是原生类型，日期写成 date '2018-05-01'。", ["sql"],
         sql=text("一条 SELECT 语句")),
    spec("check_quality", "检查数据质量：数据缺失、数据重复、关联失败、产出延迟、上下游对不上。结果按从上游到下游排列，排在最前面的通常是源头。",
         table=text("只查这张表和它的所有上游；不填就查全部"),
         day=text("只看和这一天或这个月有关的问题，格式 2018-08-09 或 2018-08。问的是一个月就填月份，不要只填其中一天；不填就看全部日期")),
    spec("draw_chart", "把一条查询的结果画成图，给提问的人看。", ["title", "kind", "sql"], title=text("图的标题"),
         kind=text("图的类型", enum=["line", "bar"]), sql=text("一条 SELECT 语句，第一列是横轴，后面每列一条线或一组柱子")),
    spec("final_answer", "提交最终答案。每个问题最后都要调用一次，只调用一次。", ["status", "value", "answer", "evidence"],
         status=text("answered：已经回答；not_found：公司的数据和文档里没有答案", enum=["answered", "not_found"]),
         value=text("问题要的那个结果本身：一个数、一个日期、一个名称。问“是不是”“有没有”“……吗”时填“是”或“否”，理由写在 answer 里。"
                    "数字不带单位和千分位，比率写成小数、保留四位，别的小数保留两位。只问原因、只问哪些表时留空"),
         answer=text("给提问人看的回答，三句以内，写明口径"),
         causes=dict(type="array", items=text("原因", enum=CAUSES), description="问原因时填，只填确实成立的；没有问原因就留空。"
                     "“订单量变化”“客单价变化”“促销活动”“外部事件”只用来解释一个指标为什么涨跌，两个数对不上不选它们。"
                     "数据缺失指有的时段、地区或记录没有进来；产出延迟指表出得晚、数据并不缺。两者不要混在一起"),
         tables=dict(type="array", items=text("表名"), description="问涉及哪些表时填：问影响就列受影响的报表，问问题出在哪就只列源头那一张；没有问就留空"),
         evidence=dict(type="array", items=text("文档条目编号，例如 metric.gmv；或者 get_lineage、check_quality"),
                       description="答案的依据：查到过的文档条目编号；由血缘得出的写 get_lineage，由质量检查得出的写 check_quality")),
]}


def plain(x):
    if isinstance(x, decimal.Decimal):
        return float(x)
    if isinstance(x, float):
        return round(x, 6)
    if isinstance(x, (dt.date, dt.datetime, dt.timedelta)):
        return str(x)
    return x


class Tools:
    """The tools on one connection to the warehouse. `doubtful` are the document entries that wait for a second look."""

    def __init__(self, con, index=None, doubtful=(), queries=None, k=5, checks=quality):
        self.con, self.index, self.doubtful, self.queries, self.k, self.checks = con, index, dict(doubtful), queries or Queries(), k, checks

    def search_docs(self, query: str) -> dict:
        out = []
        for e, score in self.index.search(query, self.k):
            why = self.doubtful.get(e.id)
            out.append(dict(id=e.id, title=e.title, status=f"待核对：{'；'.join(why)}" if why else "有效", text=e.text, sources=list(e.sources)))
        return dict(entries=out) if out else dict(entries=[], note="没有找到相关的文档")

    def get_lineage(self, table: str, direction: str, column: str | None = None) -> dict:
        q = self.queries
        if table not in q.columns:
            return dict(error=f"没有表 {table}")
        if column and column not in q.columns[table]:
            return dict(error=f"{table} 没有字段 {column}，它的字段是：{'、'.join(q.columns[table])}")
        if direction == "down":
            hit = q.impact(table, column or None)
            return dict(affected={t: "全部字段" if c == q.columns[t] else c for t, c in hit.items()},
                        reports=[t for t in hit if t.startswith("ads_")])
        columns = [column] if column else q.columns[table]
        return dict(reads=q.reads.get(table, []), columns={c: [".".join(x) for x in sorted(q.origin(table, c))] for c in columns})

    def run_sql(self, sql: str) -> dict:
        try:
            statements = [s for s in sqlglot.parse(sql, dialect=DIALECT) if s]
        except sqlglot.errors.ParseError:
            statements = None                   # the database will say it better
        if statements is not None and (len(statements) != 1 or not isinstance(statements[0], (exp.Query, exp.Describe, exp.Show, exp.Summarize))):
            return dict(error="只能执行一条查询语句")
        if statements is None and not re.match(r"\s*(select|with)\b", sql, re.I):
            return dict(error="只能执行一条查询语句")
        clock = threading.Timer(SECONDS, self.con.interrupt)
        clock.start()
        try:
            result = self.con.execute(sql)
            columns, rows = [d[0] for d in result.description], result.fetchmany(ROWS+1)
        except Exception as error:
            message = str(error).split("\n\n")[0]
            if "INTERRUPT" in message.upper():
                return dict(error="查询超过 20 秒，已经停下")
            return dict(error=message[:400], **self.names(statements, message))
        finally:
            clock.cancel()
        out = dict(columns=columns, rows=[[plain(x) for x in r] for r in rows[:ROWS]])
        if len(rows) > ROWS:
            out["note"] = f"结果超过 {ROWS} 行，只显示前 {ROWS} 行"
        return out

    def names(self, statements, message):
        """After a wrong name: the columns that the tables in the query really have."""
        if not statements or not re.match(r"(Binder|Catalog) Error", message):
            return {}
        parts = {c.alias for s in statements for c in s.find_all(exp.CTE)}
        tables = sorted({t.name.lower() for s in statements for t in s.find_all(exp.Table)}-parts)
        out = dict(columns={t: self.queries.columns[t] for t in tables if t in self.queries.columns})
        if none := [t for t in tables if t not in self.queries.columns and t != "ops_task_run"]:
            out["no_such_table"] = none
        return out

    def check_quality(self, table: str | None = None, day: str | None = None) -> dict:
        checks = self.checks
        if table and table not in checks.KEYS and table != "ops_task_run":
            return dict(error=f"没有表 {table}")
        try:
            days = quality.period(day) if day else None
        except ValueError:
            return dict(error="日期要写成 2018-08-09 这样，月份写成 2018-08")
        order = {t: n for n, t in enumerate([t for t in checks.KEYS if t.startswith("ods_")]+self.queries.order())}
        found = sorted(checks.check(self.con, table, None, self.queries), key=lambda f: order.get(f["table"], 99))
        scope = f"{table} 和它的上游" if table else "全部表"
        show = lambda f: dict(rule=AS_CAUSE.get(f["rule"], f["rule"]), table=f["table"], text=f["text"], **{k: f[k] for k in ("first_day", "last_day") if k in f})
        here = [show(f) for f in found if not days or quality.concerns(f, *days)]
        if days and (days[0] < checks.FIRST or days[1] > checks.LAST):
            here.append(dict(rule="数据缺失", text=f"问的日期有一部分在 {checks.FIRST} 到 {checks.LAST} 以外，那里的源数据没有取全，数变少不能当成业务变化"))
        out = dict(checked=f"{scope}，{checks.FIRST} 到 {checks.LAST}"+(f"，只看 {day}" if day else ""), problems=here or "没有发现问题")
        if elsewhere := [show(f) for f in found if days and not quality.concerns(f, *days)]:
            out["on_other_days"] = elsewhere[:5]
        return out

    def draw_chart(self, title: str, kind: str, sql: str) -> dict:
        result = self.run_sql(sql)
        if "error" in result:
            return result
        if len(result["columns"]) < 2 or not result["rows"]:
            return dict(error="画图至少要两列，并且要有数据")
        return dict(chart=dict(title=title, kind=kind, columns=result["columns"], rows=result["rows"]))

    def call(self, name, arguments):
        """Runs one tool with arguments as the model wrote them."""
        try:
            given = json.loads(arguments or "{}")
            if not isinstance(given, dict):
                raise ValueError
        except ValueError:
            return dict(error="参数不是合法的 JSON")
        if name not in SPECS or name == "final_answer":
            return dict(error=f"没有工具 {name}")
        allowed = SPECS[name]["function"]["parameters"]
        if missing := [k for k in allowed["required"] if not given.get(k)]:
            return dict(error=f"缺少参数：{'、'.join(missing)}")
        try:
            return getattr(self, name)(**{k: v for k, v in given.items() if k in allowed["properties"] and v not in ("", None)})
        except Exception as error:
            return dict(error=f"{type(error).__name__}：{str(error)[:200]}")


def schema(con):
    """The tables and their columns with types, as short as possible."""
    rows = con.execute("""select table_name, string_agg(column_name || ' ' || lower(data_type), ', ' order by ordinal_position)
        from information_schema.columns where table_catalog = 'shop' group by 1 order by 1""").fetchall()
    order = ["ads", "dws", "dwd", "dim", "ops", "ods", "seed"]
    return "\n".join(f"{t}({c.replace('character varying', 'varchar')})" for t, c in sorted(rows, key=lambda r: (order.index(r[0].split('_')[0]), r[0])))
