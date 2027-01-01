# 电商数据 Agent

用大白话问经营数据，它自己查指标文档、写 SQL、检查数据，给出答案，并说清楚每个数从哪来。

[English](README.en.md) · [评测报告](docs/report.md) · [7.23 亿行日志的报告](docs/big.md) · [事先写定的方案](plan.md) · [![tests](https://github.com/cuvv1151-max/shop-data-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/cuvv1151-max/shop-data-agent/actions/workflows/tests.yml)

**用到的技术**：Python、SQL、DuckDB、MaxCompute、LangGraph、Milvus、sqlglot、MCP、FastAPI、Docker、pytest、GitHub Actions

## 主要结果

| 做了什么 | 结果 |
|---|---|
| 接入知识库，考 80 道没练过的题 | 答对率 65% → **87%** |
| 程序一行不改，换成淘宝业务，考 30 道新题 | 答对率 50% → **96%** |
| 用 7.23 亿行日志出 5 张报表 | 计费扫描量 18.07 → **5.27 GB**，少 71% |
| 新来一天，只算这一天 | 扫描量是全部重算的 **9.7%** |
| 解决写入时的数据倾斜 | 耗时中位数 159 → **59 秒** |
| 抽 1% 用户，用另一套程序在本地重算 | 17.6 万行报表，**一行不差** |

判定标准都在第一次运行之前写定，正式题只考一次。没有变好的地方也照实写在报告里。

## 看它答一道题

![一次真实的提问](docs/demo.gif)

*正式测试里的真实记录。模型心算出一个数就想提交，程序在查询结果里找不到它，退了回去，它才改用 SQL 算。看不清可以打开[静态大图](docs/page.png)。*

## 工作原理

```mermaid
flowchart TB
  subgraph S1["先把数据和文档备好"]
    direction LR
    A["Olist 订单<br>10 万单"] --> C["13 张报表"]
    B["淘宝行为日志<br>7.23 亿行"] --> C
    C --> D["133 条文档<br>写清每个数怎么算"]
  end
  subgraph S2["再回答问题"]
    direction LR
    Q(["提问"]) --> E["Agent<br>查文档、写 SQL"]
    E --> F{"程序核对"}
    F -- "没有出处，退回" --> E
    F -- "通过" --> G(["答案、依据、SQL"])
  end
  S1 --> S2
```

1. **加工数据。** Olist 的 9 张源表用 20 条 SQL 变成 8 张报表，在 DuckDB 里跑。淘宝的日志在阿里云 MaxCompute 上变成 5 张报表。
2. **写知识库。** 133 条文档，写清指标怎么算、表怎么用、改过什么、出问题怎么查。每条都连着它依据的 SQL，SQL 一改，文档自动标成“待核对”。
3. **回答问题。** Agent 有四个工具：查文档、查血缘、跑只读 SQL、查数据质量。它自己决定下一步用哪个，每一步都留日志。
4. **提交前核对。** 答案里的数字要在查询结果或文档里找得到，引用的依据要真的查到过，不合格就退回重做。

## 评测

模型是开源的 qwen4-35b-a3b，每题问三遍。标准答案由 SQL 和血缘算出，打分也由程序做，不用大模型。

| | Olist 80 题，<br>只给表结构 | Olist 80 题，<br>加知识库 | 淘宝 30 题，<br>只给表结构 | 淘宝 30 题，<br>加知识库 |
|---|---:|---:|---:|---:|
| **答对** | 65.0% | **87.1%** | 50.0% | **95.6%** |
| 没有答案的题，明确说查不到 | 72.2% | 97.2% | 100% | 100% |
| 答对时依据正确 | 没有文档 | 97.6% | 没有文档 | 98.8% |
| 每题调用模型 | 5.5 次 | 3.9 次 | 4.4 次 | 2.9 次 |
| 每题花费 | 1.1 分钱 | 0.7 分钱 | 0.6 分钱 | 0.4 分钱 |

![Olist 各类题的答对率](docs/results.png)

- **差距有多可靠。** Olist 高 22 个百分点，95% 区间 13 到 31；淘宝高 46 个百分点，区间 28 到 63。
- **只报没见过的题。** 根据 40 道练习题改文档，练习题从 88% 升到 96%，正式题却没有变好（87.5% 和 87.1%）。
- **每个数都能查。** 正式测试的 900 次回答都有日志，另写的程序从日志重新打分，结果一致。答错的每一次都读过，原因写在报告里。

## 7.23 亿行日志

淘宝公开的 22 天行为日志，加工成流量、留存、转化漏斗、广告点击率、人群对比 5 张报表。

![计费扫描量](docs/big.png)

- **原始日志只读一遍**，同时写出明细表和汇总表，后面的报表共用汇总表。
- **数据倾斜。** 只按天分，最忙的机器拿到平均 2.3 倍的行，别的机器都在等它；改按天和用户分，每台差不多。
- **核对。** 7.23 亿行一行没少，各种写法的结果逐行比较，没有差别。
- **没有变快的地方。** 出齐 5 张报表的总耗时没有明显变化，省下来的是读数据的量。

六组比较的数字、没有起作用的写法和花费，都在[这份报告](docs/big.md)里。

## 快速开始

需要 Python 3.13。

```
pip install -r requirements.txt -c constraints.txt
```

**不需要密钥，也不花钱：**

```
python -m report.replay                            # 在网页上回放 80 道正式题，看它每一步查了什么
python -m report.replay taobao_test                # 回放淘宝的 30 道
python -m shop.build                               # 下载 Olist 数据，建好 31 张表，不到一分钟
python -m shop.lineage ads_finance_monthly.income  # 一个数从哪些源字段来
python -m shop.quality                             # 数据质量检查
python -m pytest -q tests                          # 单元测试，用写死的假模型
```

**自己提问**，需要阿里云百炼的密钥，一题大约 1 分钱：

```
python -m shop.key                                 # 填密钥，只存在自己的电脑上
python -m shop.web                                 # 打开 http://127.0.0.1:8000
```

## 目录结构

| 路径 | 内容 |
|---|---|
| [`sql/`](sql) | Olist 的 20 条加工 SQL。3 处重复加工已经合并，报表逐行不变 |
| [`big/`](big) | 淘宝日志：加工 SQL、六组性能比较、本地核对、37 条文档、运行记录 |
| [`knowledge/`](knowledge) | Olist 的 96 条文档：指标手册、表说明、业务规则、变更记录、排查手册 |
| [`shop/agent.py`](shop/agent.py)、[`shop/tools.py`](shop/tools.py) | 用 LangGraph 写的 Agent、它的工具、提交前的核对 |
| [`shop/search.py`](shop/search.py) | 检索：Milvus，关键词和向量一起查，再重排 |
| [`shop/lineage.py`](shop/lineage.py) | 字段级血缘：用 sqlglot 解析 SQL，查一个字段从哪来、改它会影响谁 |
| [`shop/quality.py`](shop/quality.py) | 数据质量：缺数据、晚产出、关联失败、重复。随机造的 31 个故障全部报出，没有误报 |
| [`shop/web.py`](shop/web.py)、[`shop/mcp_server.py`](shop/mcp_server.py) | 网页（FastAPI）和 MCP 服务，可以用 Docker 启动 |
| [`eval/`](eval) | 两块业务的 160 道题、打分规则、锁定题目和程序的工具 |
| [`runs/`](runs)、[`results/`](results) | 每一次运行的日志，算出来的结果 |
| [`report/`](report) | 统计、独立核对、画图、回放 |

## 局限

- 数据是公开的历史数据，没有真实用户在用。
- 题目和文档都是自己写的。淘宝只有 30 道题，只能说明这套做法换一块业务仍然管用。
- 检查“晚产出”要用到每晚跑数的时间，源数据里没有，是模拟的。

## 许可

代码用 MIT 许可。Olist 的数据来自 [olist/work-at-olist-data](https://github.com/olist/work-at-olist-data)，同样是 MIT 许可，运行时下载。淘宝的日志在 MaxCompute 的公开数据集里，仓库里只放统计结果。
