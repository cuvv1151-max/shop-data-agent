-- 履约月报，合并之前的写法：直接从源表算
create table ads_delivery_monthly as
with trips as (
    select
        o.order_id,
        c.customer_state                                                                                as state,
        cast(o.order_delivered_customer_date as date)                                                   as delivered_date,
        cast(o.order_delivered_customer_date as date) <= cast(o.order_estimated_delivery_date as date)  as is_on_time,
        cast(o.order_delivered_customer_date as date) - cast(o.order_purchase_timestamp as date)        as delivery_days
    from ods_orders as o
    join ods_customers as c on o.customer_id = c.customer_id
    where o.order_status = 'delivered' and o.order_delivered_customer_date is not null
)
select
    cast(date_trunc('month', delivered_date) as date)                         as month,
    state,
    count(*)                                as delivered_orders,
    count(case when is_on_time then 1 end)  as on_time_orders,
    round(avg(cast(is_on_time as int)), 4)  as on_time_rate,
    round(avg(delivery_days), 2)            as avg_days,
    quantile_disc(delivery_days, 0.9)       as p90_days
from trips
group by 1, 2
