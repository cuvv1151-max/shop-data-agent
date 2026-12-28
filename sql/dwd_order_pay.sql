-- 订单支付，先按单汇总，一单一行。源表一单可以有多条付款记录，直接关联会把金额算重
create table dwd_order_pay as
select
    order_id,
    count(*)                                                                as pay_count,
    sum(payment_value)                                                      as paid,
    sum(case when payment_type = 'voucher' then payment_value else 0 end)   as voucher,
    max(payment_installments)                                               as installments,
    first(payment_type order by payment_value desc, payment_sequential)     as main_type       -- 金额最大的那一笔
from ods_order_payments
group by order_id
