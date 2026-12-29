# A data agent for an online shop that shows its sources

[中文](README.zh-CN.md) · [Report](docs/report.md) and [plan written beforehand](plan.md) (Chinese) · [![tests](https://github.com/cuvv1151-max/shop-data-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/cuvv1151-max/shop-data-agent/actions/workflows/tests.yml)

Ask a question about the business in plain Chinese. The agent reads the company's metric handbook, follows the lineage, writes SQL, checks the data, and answers with the documents and queries it relied on. The data are the public orders of the Brazilian marketplace Olist: 99,441 orders in nine source tables.

![One complete answer](docs/page.png)

*A real record from the test: "What would the April 2018 income be without deducting vouchers?" The model added two numbers in its head and tried to hand the sum in. The check found no such number in any query result and sent it back to compute it in SQL.*

## Results

80 questions that were never used for practice, each asked three times, with the open model qwen4-35b-a3b:

| | Schema only | With the documents |
|---|---:|---:|
| **Right answers** | 65.0% | **87.1%** |
| Says so when the data do not exist | 72.2% | 97.2% |
| Right answers that cite a correct source | no documents | 97.6% |
| Model calls per question | 5.5 | 3.9 |
| Cost per question | ¥0.011 | ¥0.007 |

![Right answers by kind of question](docs/results.en.png)

- **22 points more**, 95% interval 13 to 31. The right answers were computed from SQL and lineage, and the scoring uses no language model.
- **All five criteria, written before the first run of the model, are met.** The logs of all 720 answers are in `runs/test/`, and a separate program recomputes every number from them.
- **Practice scores do not count.** Improving the documents after 40 practice questions raised the practice score from 88% to 96%, but not the test: 87.5% with the first version, 87.1% with the improved one.

All 31 wrong answers were read and sorted; see the [report](docs/report.md).

## What is inside

- **Warehouse** ([`sql/`](sql)): 20 queries from nine source tables to eight reports. Three pieces of repeated work were merged, and every report stayed the same row by row.
- **Lineage** ([`shop/lineage.py`](shop/lineage.py)): read from the SQL with sqlglot. It tells where a column comes from and which reports a change would touch.
- **Documents** ([`knowledge/`](knowledge)): 96 entries on metrics, rules, changes and troubleshooting, each tied to the SQL it describes. When that SQL changes, the entry is marked for review.
- **Search** ([`shop/search.py`](shop/search.py)): Milvus, keywords and vectors together, then reranking.
- **Data quality** ([`shop/quality.py`](shop/quality.py)): missing data, late tables, failed joins, duplicates. All 31 faults drawn by lot were found, with no false alarm on clean data.
- **Agent** ([`shop/agent.py`](shop/agent.py)): LangGraph with four tools. Before an answer goes out, the program checks that its numbers and sources were really found.
- **Service**: a FastAPI page ([`shop/web.py`](shop/web.py)) and an MCP server ([`shop/mcp_server.py`](shop/mcp_server.py)), also in Docker.

## Run it

Python 3.13.

```
pip install -r requirements.txt -c constraints.txt
python -m report.replay       # plays the test back on the page; no key needed
python -m shop.build          # downloads the data and builds 31 tables, less than a minute
python -m shop.key            # the key for Alibaba Cloud's Bailian; it stays on your computer
python -m shop.web            # ask your own questions at http://127.0.0.1:8000
```

Also without a key: `python -m shop.lineage ads_finance_monthly.income`, `python -m shop.quality`, `python -m shop.docs`, `python -m pytest -q tests`.

## Files

| Path | |
|---|---|
| `sql/`, `sql_before/` | the queries, and the reports before repeated work was merged |
| `knowledge/` | metrics, tables, business rules, changes, troubleshooting |
| `shop/` | warehouse, lineage, quality checks, search, tools, agent, MCP server, web page |
| `eval/` | 120 questions, scoring rules, runner, locks |
| `runs/`, `results/` | the log of every run, and what was computed from them |
| `report/` | statistics, separate check, figure, replay |
| `tests/` | unit tests with a scripted model |

Data: [olist/work-at-olist-data](https://github.com/olist/work-at-olist-data), MIT licence, downloaded when you build, not part of this repository.
