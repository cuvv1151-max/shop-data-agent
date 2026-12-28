-- 距离看板：按签收日期归月，只算已签收的订单，按配送距离分档
create table ads_distance_monthly as
select
    cast(date_trunc('month', o.delivered_date) as date)               as month,
    case
        when d.km is null then '未知'
        when d.km < 100 then '100 公里内'
        when d.km < 500 then '100-500 公里'
        when d.km < 1000 then '500-1000 公里'
        else '1000 公里以上'
    end                                         as band,
    count(*)                                    as delivered_orders,
    round(avg(o.delivery_days), 2)              as avg_days,
    round(avg(cast(o.is_on_time as int)), 4)    as on_time_rate
from dws_order as o
left join dwd_order_distance as d on o.order_id = d.order_id
where o.is_delivered
group by 1, 2
