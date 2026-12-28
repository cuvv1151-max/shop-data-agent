-- 品类月报，合并之前的写法：直接从源表算
create table ads_category_monthly as
with product as (
    select p.product_id, coalesce(n.product_category_name_english, p.product_category_name, 'unknown') as category
    from ods_products as p
    left join ods_category_names as n on p.product_category_name = n.product_category_name
)
select
    cast(date_trunc('month', cast(o.order_purchase_timestamp as date)) as date)   as month,
    p.category,
    coalesce(z.category_zh, p.category) as category_zh,
    count(distinct i.order_id)          as orders,
    count(*)                            as items,
    sum(i.price)                        as goods,
    round(sum(i.price) / count(*), 2)   as avg_price
from ods_order_items as i
join ods_orders as o on i.order_id = o.order_id
left join product as p on i.product_id = p.product_id
left join seed_category_zh as z on p.category = z.category
where o.order_status not in ('canceled', 'unavailable')
group by 1, 2, 3
