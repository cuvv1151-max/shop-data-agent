# A data agent for an online shop

Ask about the business in plain Chinese. The agent looks up the metric handbook, writes SQL, checks the data, and answers with the source of every number.

[中文](README.md) · in Chinese: [test report](docs/report.md), [report on 723 million rows](docs/big.md), [plan written beforehand](plan.md) · [![tests](https://github.com/cuvv1151-max/shop-data-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/cuvv1151-max/shop-data-agent/actions/workflows/tests.yml)

**Built with** Python, SQL, DuckDB, MaxCompute, LangGraph, Milvus, sqlglot, MCP, FastAPI, Docker, pytest and GitHub Actions

## Results

| What was done | Result |
|---|---|
| Documents for the agent, 80 questions it was never tuned on | right answers 65% → **87%** |
| The same program on Taobao's data, 30 new questions | right answers 50% → **96%** |
| Five reports from 723 million rows of logs | billed volume 18.07 → **5.27 GB**, 71% less |
| A new day arrives, only that day is computed | **9.7%** of the volume of computing everything again |
| Skew removed from the writing step | median time 159 → **59 s** |
| 1% of the users recomputed locally by a separate program | 176,388 report rows, **none different** |

The criteria were written before the first run, and the test questions were used once. What did not improve is in the reports too.

## One answer

![A real question](docs/demo.gif)

*A real record from the test: "What would the April 2018 income be without deducting vouchers?" The model added two numbers in its head and tried to hand the sum in. The check found no such number in any query result and sent it back to compute it in SQL. There is a [still picture](docs/page.png) too.*

## How it works

```mermaid
flowchart TB
  subgraph S1["Prepare data and documents"]
    direction LR
    A["Olist's orders<br>99,441"] --> C["13 reports"]
    B["Taobao's log<br>723 million rows"] --> C
    C --> D["133 documents<br>how each number is made"]
  end
  subgraph S2["Answer a question"]
    direction LR
    Q(["Question"]) --> E["Agent<br>reads documents, writes SQL"]
    E --> F{"Check"}
    F -- "no source, back" --> E
    F -- "passed" --> G(["Answer, sources, SQL"])
  end
  S1 --> S2
```

1. **Data.** 20 queries turn Olist's nine source tables into eight reports in DuckDB. Taobao's log becomes five reports on Alibaba Cloud's MaxCompute.
2. **Documents.** 133 entries say how metrics are computed, how tables are used, what was changed and how to trace a problem. Each is tied to the SQL it describes; when that SQL changes, the entry is marked for review.
3. **Agent.** It has four tools: search the documents, follow the lineage, run read-only SQL, check data quality. It picks the next one itself, and every step is logged.
4. **Check.** Every number in an answer must appear in a query result or a document, and every source must really have been read. Otherwise the answer goes back.

## Evaluation

The open model qwen4-35b-a3b, each question asked three times. The right answers come from SQL and lineage, and the scoring uses no language model.

| | Olist, 80 questions,<br>schema only | Olist, 80 questions,<br>with documents | Taobao, 30 questions,<br>schema only | Taobao, 30 questions,<br>with documents |
|---|---:|---:|---:|---:|
| **Right answers** | 65.0% | **87.1%** | 50.0% | **95.6%** |
| Says so when the data do not exist | 72.2% | 97.2% | 100% | 100% |
| Right answers that cite a correct source | no documents | 97.6% | no documents | 98.8% |
| Model calls per question | 5.5 | 3.9 | 4.4 | 2.9 |
| Cost per question | ¥0.011 | ¥0.007 | ¥0.006 | ¥0.004 |

![Right answers by kind of question, Olist](docs/results.en.png)

- **How sure.** 22 points more on Olist, 95% interval 13 to 31; 46 points more on Taobao, 28 to 63.
- **Practice scores do not count.** Improving the documents after 40 practice questions raised the practice score from 88% to 96%, but not the test: 87.5% before, 87.1% after.
- **Every number can be traced.** All 900 answers of the two tests are logged, and a separate program scored them again with the same result. Every wrong answer was read; the reasons are in the reports.

## 723 million rows

22 days of user actions published by Taobao, turned into five reports: traffic, retention, funnel, ad clicks and user groups.

![Billed volume](docs/big.en.png)

- **The raw log is read once**, and fills a detail table and a summary table. The reports share the summaries.
- **Skew.** Handing out rows by day gave the busiest machine 2.3 times the average, and the others waited for it. By day and user, the load is even.
- **Checks.** No row was lost, and all ways of computing agree row by row.
- **What did not get faster.** The total time for the five reports hardly changed. What was saved is the volume that is read.

The six comparisons, what did not help and what it cost are in [this report](docs/big.md) (Chinese).

## Quick start

Python 3.13.

```
pip install -r requirements.txt -c constraints.txt
```

**Without a key, free of charge:**

```
python -m report.replay                            # plays the 80 test questions back on a page, step by step
python -m report.replay taobao_test                # the 30 questions about Taobao
python -m shop.build                               # downloads Olist's data and builds 31 tables, less than a minute
python -m shop.lineage ads_finance_monthly.income  # the source columns behind a number
python -m shop.quality                             # data quality checks
python -m pytest -q tests                          # unit tests with a scripted model
```

**Your own questions** need a key for Alibaba Cloud's Bailian, about ¥0.01 each:

```
python -m shop.key                                 # the key stays on your computer
python -m shop.web                                 # http://127.0.0.1:8000
```

## Where things are

| Path | |
|---|---|
| [`sql/`](sql) | Olist's 20 queries. Three pieces of repeated work were merged, and the reports stayed the same row by row |
| [`big/`](big) | Taobao's log: queries, six comparisons, the local check, 37 documents, every run |
| [`knowledge/`](knowledge) | Olist's 96 documents: metrics, tables, business rules, changes, troubleshooting |
| [`shop/agent.py`](shop/agent.py), [`shop/tools.py`](shop/tools.py) | the agent in LangGraph, its tools, and the check before an answer goes out |
| [`shop/search.py`](shop/search.py) | search in Milvus: keywords and vectors together, then reranking |
| [`shop/lineage.py`](shop/lineage.py) | column lineage, read from the SQL with sqlglot |
| [`shop/quality.py`](shop/quality.py) | missing data, late tables, failed joins, duplicates. All 31 faults drawn by lot were found, with no false alarm |
| [`shop/web.py`](shop/web.py), [`shop/mcp_server.py`](shop/mcp_server.py) | the page (FastAPI) and the MCP server, also in Docker |
| [`eval/`](eval) | 160 questions for the two businesses, scoring rules, locks |
| [`runs/`](runs), [`results/`](results) | the log of every run, and what was computed from them |
| [`report/`](report) | statistics, separate check, figures, replay |

## Limits

- The data are public and historical. No real users work with this.
- The questions and the documents were written by the author. Thirty questions about Taobao only show that the approach still works on a second business.
- The nightly run times behind the check for late tables are simulated; the source data have none.

## Licence

The code is under the MIT licence. Olist's data come from [olist/work-at-olist-data](https://github.com/olist/work-at-olist-data), also MIT, and are downloaded when you build. Taobao's log is a public dataset inside MaxCompute; this repository holds only counts.
