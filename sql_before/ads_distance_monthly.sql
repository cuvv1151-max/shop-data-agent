-- 距离看板，合并之前的写法：直接从源表算
create table ads_distance_monthly as
with trips as (
    select
        o.order_id,
        c.customer_state                                                                                as state,
        cast(o.order_delivered_customer_date as date)                                                   as delivered_date,
        cast(o.order_delivered_customer_date as date) <= cast(o.order_estimated_delivery_date as date)  as is_on_time,
        cast(o.order_delivered_customer_date as date) - cast(o.order_purchase_timestamp as date)        as delivery_days
    from ods_orders as o
    join ods_customers as c on o.customer_id = c.customer_id
    where o.order_status = 'delivered' and o.order_delivered_customer_date is not null
),
zips as (
    select geolocation_zip_code_prefix as zip, round(avg(geolocation_lat), 4) as lat, round(avg(geolocation_lng), 4) as lng
    from ods_geolocation group by geolocation_zip_code_prefix
),
ends as (
    select
        o.order_id,
        radians(a.lat)          as lat1,
        radians(b.lat)          as lat2,
        radians(a.lat - b.lat)  as dlat,
        radians(a.lng - b.lng)  as dlng
    from ods_orders as o
    join ods_customers as c on o.customer_id = c.customer_id
    join ods_order_items as i on o.order_id = i.order_id and i.order_item_id = 1
    join ods_sellers as s on i.seller_id = s.seller_id
    left join zips as a on lpad(c.customer_zip_code_prefix, 5, '0') = a.zip
    left join zips as b on lpad(s.seller_zip_code_prefix, 5, '0') = b.zip
),
far as (
    select order_id, round(2 * 6371 * asin(sqrt(pow(sin(dlat / 2), 2) + cos(lat1) * cos(lat2) * pow(sin(dlng / 2), 2))), 1) as km
    from ends
)
select
    cast(date_trunc('month', t.delivered_date) as date)               as month,
    case
        when f.km is null then '未知'
        when f.km < 100 then '100 公里内'
        when f.km < 500 then '100-500 公里'
        when f.km < 1000 then '500-1000 公里'
        else '1000 公里以上'
    end                                         as band,
    count(*)                                    as delivered_orders,
    round(avg(t.delivery_days), 2)              as avg_days,
    round(avg(cast(t.is_on_time as int)), 4)    as on_time_rate
from trips as t
left join far as f on t.order_id = f.order_id
group by 1, 2
