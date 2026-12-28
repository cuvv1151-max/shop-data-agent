-- 支付月报，合并之前的写法：直接从源表算
create table ads_pay_monthly as
with pay as (
    select order_id, sum(payment_value) as paid, sum(case when payment_type = 'voucher' then payment_value else 0 end) as voucher
    from ods_order_payments group by order_id
),
main as (
    select order_id, max(payment_installments) as installments, first(payment_type order by payment_value desc, payment_sequential) as main_type
    from ods_order_payments group by order_id
)
select
    cast(date_trunc('month', cast(o.order_purchase_timestamp as date)) as date)                   as month,
    m.main_type,
    count(*)                                                        as orders,
    sum(p.paid)                                                     as paid,
    round(avg(case when m.installments > 1 then 1 else 0 end), 4)   as installment_rate
from ods_orders as o
join pay as p on o.order_id = p.order_id
join main as m on o.order_id = m.order_id
where o.order_status not in ('canceled', 'unavailable')
group by 1, 2
