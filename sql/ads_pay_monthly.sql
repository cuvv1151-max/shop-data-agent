-- 支付月报：按下单月份，只算有效订单，一单按金额最大的那一笔算支付方式
create table ads_pay_monthly as
select
    cast(date_trunc('month', order_date) as date)                                                 as month,
    main_type,
    count(*)                                                    as orders,
    sum(paid)                                                   as paid,
    round(avg(case when installments > 1 then 1 else 0 end), 4) as installment_rate
from dws_order
where is_valid and main_type is not null
group by 1, 2
