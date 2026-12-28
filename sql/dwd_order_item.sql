-- 订单商品明细，一单里的一件商品一行
create table dwd_order_item as
select
    i.order_id,
    i.order_item_id     as line,
    i.product_id,
    i.seller_id,
    p.category,
    p.category_zh,
    i.price,
    i.freight_value     as freight
from ods_order_items as i
left join dim_product as p on i.product_id = p.product_id
