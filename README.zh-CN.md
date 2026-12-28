# 电商数据 Agent：会查口径、会跑 SQL，答案带出处

[English](README.md)

用大白话问经营数据的问题，它去查公司的指标文档、看血缘、写 SQL、检查数据质量，最后给出答案和依据。

数据是巴西电商 Olist 公开的真实订单：99,441 单，9 张源表。

> 正式测试还没有跑，结果出来后补在这里。方案和判定标准已经先写好：[plan.md](plan.md)。

## 自己跑一遍

需要 Python 3.13。

```
pip install -r requirements.txt -c constraints.txt
python -m shop.build                                  # 下载数据，建好 31 张表，不到一分钟
python -m shop.key                                    # 填阿里云百炼的密钥，只存在自己的电脑上
python -m shop.web                                    # 打开 http://127.0.0.1:8000
```

不需要密钥的部分：

```
python -m shop.lineage ads_finance_monthly.income     # 一个数从哪些源字段来
python -m shop.lineage --impact ods_order_payments    # 改一张表会影响谁
python -m shop.quality                                # 数据质量检查
python -m shop.docs                                   # 哪些文档要重新核对
python -m pytest -q tests
```

## 目录

| 目录 | 内容 |
|---|---|
| `sql/` | 20 条 SQL：清洗、汇总、8 张报表。`sql_before/` 是合并重复加工之前的写法 |
| `knowledge/` | 96 条文档：指标手册、表说明、业务规则、变更记录、排查手册 |
| `shop/` | 建表、血缘、质量检查、检索、工具、Agent、MCP 服务、网页 |
| `eval/` | 120 道题、打分规则、运行程序、锁 |
| `tests/` | 单元测试，用写死的假模型，不需要密钥 |

数据来自 [olist/work-at-olist-data](https://github.com/olist/work-at-olist-data)，MIT 许可，不放在本仓库里，运行时下载。
