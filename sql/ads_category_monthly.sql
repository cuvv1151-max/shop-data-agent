-- 品类月报：按下单月份，只算有效订单。一单里有几个品类，就在几个品类里各算一单
create table ads_category_monthly as
select
    cast(date_trunc('month', o.order_date) as date)                   as month,
    i.category,
    i.category_zh,
    count(distinct i.order_id)          as orders,
    count(*)                            as items,
    sum(i.price)                        as goods,
    round(sum(i.price) / count(*), 2)   as avg_price
from dwd_order_item as i
join dws_order as o on i.order_id = o.order_id
where o.is_valid
group by 1, 2, 3
