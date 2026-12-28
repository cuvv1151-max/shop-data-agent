-- 配送距离，一单一行：第一件商品的卖家到客户的直线距离（公里）。邮编在坐标表里找不到时为空
create table dwd_order_distance as
with ends as (
    select
        o.order_id,
        radians(a.lat)          as lat1,
        radians(b.lat)          as lat2,
        radians(a.lat - b.lat)  as dlat,
        radians(a.lng - b.lng)  as dlng
    from dwd_order as o
    join dwd_order_item as i on o.order_id = i.order_id and i.line = 1
    join dim_seller as s on i.seller_id = s.seller_id
    left join dim_zip as a on o.zip = a.zip
    left join dim_zip as b on s.zip = b.zip
)
select
    order_id,
    round(2 * 6371 * asin(sqrt(pow(sin(dlat / 2), 2) + cos(lat1) * cos(lat2) * pow(sin(dlng / 2), 2))), 1)     as km
from ends
