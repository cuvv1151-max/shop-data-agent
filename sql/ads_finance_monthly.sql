-- 财务月报：按签收日期归月，只算已签收的订单。income 是客户实付，含运费；2017-07-01 起扣掉代金券
create table ads_finance_monthly as
select
    cast(date_trunc('month', delivered_date) as date)                                   as month,
    count(*)                                                                            as delivered_orders,
    sum(case when delivered_date < date '2017-07-01' then paid else paid - voucher end) as income,
    sum(freight)                                                                        as freight_income,
    sum(voucher)                                                                        as voucher
from dws_order
where is_delivered
group by 1
