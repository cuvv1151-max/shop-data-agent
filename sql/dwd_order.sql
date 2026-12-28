-- 订单明细，一单一行
create table dwd_order as
select
    o.order_id,
    c.buyer_id,
    c.state,
    c.zip,
    o.order_status                                                                                  as status,
    o.order_purchase_timestamp                                                                      as ordered_at,
    cast(o.order_purchase_timestamp as date)                                                        as order_date,
    cast(o.order_delivered_customer_date as date)                                                   as delivered_date,
    cast(o.order_estimated_delivery_date as date)                                                   as promised_date,
    o.order_status not in ('canceled', 'unavailable')                                               as is_valid,       -- 有效订单：没有取消，也不是缺货
    o.order_status = 'delivered' and o.order_delivered_customer_date is not null                    as is_delivered,   -- 已签收：状态和签收时间都要有
    cast(o.order_delivered_customer_date as date) <= cast(o.order_estimated_delivery_date as date)  as is_on_time,     -- 准时：签收日不晚于承诺日，承诺日当天算准时
    cast(o.order_delivered_customer_date as date) - cast(o.order_purchase_timestamp as date)        as delivery_days
from ods_orders as o
join dim_customer as c on o.customer_id = c.customer_id
