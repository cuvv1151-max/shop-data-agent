-- 财务月报，合并之前的写法：直接从源表算
create table ads_finance_monthly as
with goods as (
    select order_id, sum(price) as goods, sum(freight_value) as freight
    from ods_order_items group by order_id
),
pay as (
    select order_id, sum(payment_value) as paid, sum(case when payment_type = 'voucher' then payment_value else 0 end) as voucher
    from ods_order_payments group by order_id
)
select
    cast(date_trunc('month', cast(o.order_delivered_customer_date as date)) as date)    as month,
    count(*)                                                                            as delivered_orders,
    sum(case when cast(o.order_delivered_customer_date as date) < date '2017-07-01' then coalesce(p.paid, 0)
             else coalesce(p.paid, 0) - coalesce(p.voucher, 0) end) as income,
    sum(coalesce(g.freight, 0))                                     as freight_income,
    sum(coalesce(p.voucher, 0))                                     as voucher
from ods_orders as o
left join goods as g on o.order_id = g.order_id
left join pay as p on o.order_id = p.order_id
where o.order_status = 'delivered' and o.order_delivered_customer_date is not null
group by 1
