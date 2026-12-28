-- 履约月报：按签收日期归月，只算已签收的订单
create table ads_delivery_monthly as
select
    cast(date_trunc('month', delivered_date) as date)                         as month,
    state,
    count(*)                                as delivered_orders,
    count(case when is_on_time then 1 end)  as on_time_orders,
    round(avg(cast(is_on_time as int)), 4)  as on_time_rate,
    round(avg(delivery_days), 2)            as avg_days,
    quantile_disc(delivery_days, 0.9)       as p90_days
from dws_order
where is_delivered
group by 1, 2
