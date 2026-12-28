-- 卖家月汇总：按下单月份，只算有效订单
create table dws_seller_month as
with lines as (
    select
        i.seller_id,
        i.order_id,
        sum(i.price)    as goods
    from dwd_order_item as i
    group by i.seller_id, i.order_id
)
select
    l.seller_id,
    cast(date_trunc('month', o.order_date) as date)                             as month,
    count(*)                                                                    as orders,
    sum(l.goods)                                                                as goods,
    round(avg(case when o.is_delivered then cast(o.is_on_time as int) end), 4)  as on_time_rate,
    round(avg(o.score), 2)                                                      as score
from lines as l
join dws_order as o on l.order_id = o.order_id
where o.is_valid
group by 1, 2
