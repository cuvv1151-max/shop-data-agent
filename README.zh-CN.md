# 电商数据 Agent：会查口径、会跑 SQL，答案带出处

[English](README.md) · [实验报告](docs/report.md) · [事先写定的方案](plan.md) · [![tests](https://github.com/cuvv1151-max/shop-data-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/cuvv1151-max/shop-data-agent/actions/workflows/tests.yml)

用大白话问经营数据的问题，它去查公司的指标文档、看血缘、写 SQL、检查数据质量，最后给出答案和依据。数据是巴西电商 Olist 公开的真实订单：99,441 单，9 张源表。

![一次完整的查询](docs/page.png)

*正式测试里的一条真实记录。模型自己心算出一个数就想交，提交前的核对在查询结果里找不到这个数，退回让它用 SQL 算。*

## 结果

80 道没有练过的题，每题问三遍，模型是开源的 qwen4-35b-a3b：

| | 只给表结构 | 加知识库 |
|---|---:|---:|
| **答对** | 65.0% | **87.1%** |
| 没有答案的题，明确说查不到 | 72.2% | 97.2% |
| 答对时依据正确 | 没有文档可引 | 97.6% |
| 每题调用模型 | 5.5 次 | 3.9 次 |
| 每题花费 | 1.1 分钱 | 0.7 分钱 |

![各类题的答对率](docs/results.png)

- **高 22 个百分点**，95% 区间 13 到 31。标准答案由 SQL 和血缘算出，打分不用大模型。
- **五条判定标准在第一次运行模型前写定**，全部达到。全部 720 次回答的日志都在 `runs/test/`，另写的程序从日志重新算过，数字一致。
- **练习题的成绩不算数。** 根据 40 道练习题改进文档，练习题从 88% 升到 96%，正式题没有变好（初版 87.5%，改进版 87.1%）。

31 次错误逐条读过，分类写在[实验报告](docs/report.md)里。

## 换一块业务：7.23 亿行淘宝日志

Olist 只有 155 万行，几秒就算完，看不出性能问题。所以又接了淘宝公开的行为日志，在阿里云 MaxCompute 上加工成 5 张报表（[`big/`](big)）。

![计费扫描量](docs/big.png)

- **出齐 5 张报表，计费扫描量从 18.07 GB 降到 5.27 GB，少 71%。** 原始日志只读一遍，后面的报表共用汇总表。
- **新来一天只算这一天**，是 22 天全部重算的 9.7%。
- **一行没少，也没有算错。** 抽 1% 用户，用另一个程序在本地重算，17.6 万行报表逐行一致。
- **写入时的数据倾斜**：只按天分，最忙的机器拿到平均 2.3 倍的行；按天和用户分，时间的中位数从 159 秒降到 59 秒。
- 总耗时没有变快，省下来的是读数据的量。
- **接进同一个 Agent，程序一行没改**，只换了数据、血缘和文档：30 道新题答对 96%，只给表结构是 50%。

每组比较的数字、没有起作用的写法和局限，都在[这份报告](docs/big.md)里。

## 里面有什么

- **数据链路**（[`sql/`](sql)）：20 条 SQL，从 9 张源表到 8 张报表。3 处重复加工合并以后，报表逐行不变。
- **血缘**（[`shop/lineage.py`](shop/lineage.py)）：用 sqlglot 解析 SQL，查一个字段从哪来、改它会影响哪些报表。
- **知识库**（[`knowledge/`](knowledge)）：96 条指标、规则、变更记录和排查方法，每条写明出自哪段 SQL。SQL 一改，对应的条目自动标成“待核对”。
- **检索**（[`shop/search.py`](shop/search.py)）：Milvus，关键词和向量一起检索，再重排。
- **数据质量**（[`shop/quality.py`](shop/quality.py)）：缺数据、晚产出、关联失败、数据重复。抽签造的 31 个故障全部报出，正常数据上没有误报。
- **Agent**（[`shop/agent.py`](shop/agent.py)）：LangGraph，四个工具。提交前由程序核对：数字要查得到出处，依据要真的查到过。
- **服务**：FastAPI 网页（[`shop/web.py`](shop/web.py)）和 MCP 服务（[`shop/mcp_server.py`](shop/mcp_server.py)），可以用 Docker 启动。

## 自己跑一遍

需要 Python 3.13。

```
pip install -r requirements.txt -c constraints.txt
python -m report.replay                               # 在网页上回放正式测试的记录，不需要密钥
python -m shop.build                                  # 下载数据，建好 31 张表，不到一分钟
python -m shop.key                                    # 填阿里云百炼的密钥，只存在自己的电脑上
python -m shop.web                                    # 打开 http://127.0.0.1:8000 提问
```

不需要密钥的部分：

```
python -m shop.lineage ads_finance_monthly.income     # 一个数从哪些源字段来
python -m shop.lineage --impact ods_order_payments    # 改一张表会影响谁
python -m shop.quality                                # 数据质量检查
python -m shop.docs                                   # 哪些文档要重新核对
python -m pytest -q tests
```

## 文件

| 路径 | 内容 |
|---|---|
| `sql/`、`sql_before/` | 加工 SQL，以及合并重复加工之前的写法 |
| `knowledge/` | 指标手册、表说明、业务规则、变更记录、排查手册 |
| `shop/` | 建表、血缘、质量检查、检索、工具、Agent、MCP 服务、网页 |
| `big/` | 淘宝日志：MaxCompute 上的加工 SQL、六组比较、本地核对、37 条文档、全部运行记录 |
| `eval/` | 两块业务的 120 道和 40 道题、打分规则、运行程序、锁 |
| `runs/`、`results/` | 每一次运行的日志，算出来的结果 |
| `report/` | 统计、独立核对、画图、回放 |
| `tests/` | 单元测试，用写死的假模型 |

Olist 的数据来自 [olist/work-at-olist-data](https://github.com/olist/work-at-olist-data)，MIT 许可，运行时下载。淘宝的日志在 MaxCompute 的公开数据集里，仓库里只放统计结果。
