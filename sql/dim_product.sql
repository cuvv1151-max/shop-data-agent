-- 商品表。没有品类的商品归到 unknown，有两个品类源表没有英文名，沿用葡萄牙语名
create table dim_product as
with named as (
    select
        p.product_id,
        coalesce(n.product_category_name_english, p.product_category_name, 'unknown')   as category,
        p.product_weight_g                                                              as weight_g,
        p.product_photos_qty                                                            as photos
    from ods_products as p
    left join ods_category_names as n on p.product_category_name = n.product_category_name
)
select
    named.product_id,
    named.category,
    coalesce(z.category_zh, named.category)     as category_zh,
    named.weight_g,
    named.photos
from named
left join seed_category_zh as z on named.category = z.category
