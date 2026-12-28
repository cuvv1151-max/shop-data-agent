-- 复购月报，合并之前的写法：直接从源表算
create table ads_repeat_monthly as
with ranked as (
    select
        c.customer_unique_id                                                                                                as buyer_id,
        cast(o.order_purchase_timestamp as date)                                                                            as order_date,
        row_number() over (partition by c.customer_unique_id order by cast(o.order_purchase_timestamp as date), o.order_id) as nth
    from ods_orders as o
    join ods_customers as c on o.customer_id = c.customer_id
    where o.order_status not in ('canceled', 'unavailable')
),
buyers as (
    select buyer_id, min(order_date) as first_date, min(case when nth = 2 then order_date end) as second_date
    from ranked group by buyer_id
)
select
    cast(date_trunc('month', first_date) as date)                                   as month,
    count(*)                                                                        as new_buyers,
    count(case when second_date - first_date <= 90 then 1 end)                      as repeat_buyers,
    round(count(case when second_date - first_date <= 90 then 1 end) / count(*), 4) as repeat_rate
from buyers
group by 1
