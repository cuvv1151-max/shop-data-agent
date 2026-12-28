-- 运营日报：按下单日期。gmv 是商品金额，不含运费；2018-01-01 起不再计入已取消和缺货的订单
create table ads_ops_daily as
select
    order_date                                                                                                  as day,
    count(*)                                                                                                    as orders,
    count(case when is_valid then 1 end)                                                                        as valid_orders,
    count(distinct buyer_id)                                                                                    as buyers,
    sum(case when order_date < date '2018-01-01' or is_valid then goods else 0 end)                             as gmv,
    round(sum(case when is_valid then goods else 0 end) / nullif(count(case when is_valid then 1 end), 0), 2)   as aov,
    round(count(case when not is_valid then 1 end) / count(*), 4)                                               as cancel_rate
from dws_order
group by order_date
