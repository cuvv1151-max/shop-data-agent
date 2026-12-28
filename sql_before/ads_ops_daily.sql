-- 运营日报，合并之前的写法：直接从源表算
create table ads_ops_daily as
with goods as (
    select order_id, sum(price) as goods, sum(freight_value) as freight
    from ods_order_items group by order_id
),
base as (
    select
        cast(o.order_purchase_timestamp as date)            as order_date,
        c.customer_unique_id                                as buyer_id,
        o.order_status not in ('canceled', 'unavailable')   as is_valid,
        coalesce(g.goods, 0)                                as goods
    from ods_orders as o
    join ods_customers as c on o.customer_id = c.customer_id
    left join goods as g on o.order_id = g.order_id
)
select
    order_date                                                                                                  as day,
    count(*)                                                                                                    as orders,
    count(case when is_valid then 1 end)                                                                        as valid_orders,
    count(distinct buyer_id)                                                                                    as buyers,
    sum(case when order_date < date '2018-01-01' or is_valid then goods else 0 end)                             as gmv,
    round(sum(case when is_valid then goods else 0 end) / nullif(count(case when is_valid then 1 end), 0), 2)   as aov,
    round(count(case when not is_valid then 1 end) / count(*), 4)                                               as cancel_rate
from base
group by order_date
