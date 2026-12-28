# A data agent for an online shop that shows its sources

[中文](README.zh-CN.md)

Ask a question about the business in plain Chinese. The agent reads the company's metric handbook, follows the lineage, writes SQL,
checks the data, and answers with the documents and queries it relied on.

The data are the public orders of the Brazilian marketplace Olist: 99,441 orders in nine source tables.

> The test has not been run yet. The plan and the criteria were written first: [plan.md](plan.md) (Chinese).

## Run it

Python 3.13.

```
pip install -r requirements.txt -c constraints.txt
python -m shop.build          # downloads the data and builds 31 tables, less than a minute
python -m shop.key            # the key for Alibaba Cloud's Bailian; it stays on your computer
python -m shop.web            # http://127.0.0.1:8000
```

Without a key: `python -m shop.lineage ads_finance_monthly.income`, `python -m shop.quality`, `python -m shop.docs`, `python -m pytest -q tests`.

## What is where

| Folder | |
|---|---|
| `sql/` | 20 queries from the source tables to eight reports; `sql_before/` holds the reports before repeated work was merged |
| `knowledge/` | 96 entries: metrics, tables, business rules, changes, troubleshooting |
| `shop/` | warehouse, lineage, quality checks, search, tools, agent, MCP server, web page |
| `eval/` | 120 questions, scoring rules, runner, locks |
| `tests/` | unit tests with a scripted model; no key needed |

Data: [olist/work-at-olist-data](https://github.com/olist/work-at-olist-data), MIT licence, downloaded when you build, not part of this repository.
