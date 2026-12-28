-- 订单宽表，一单一行：订单、商品金额、支付、评价放在一起，报表都从这里取数
create table dws_order as
with goods as (
    select
        order_id,
        count(*)                    as items,
        count(distinct seller_id)   as sellers,
        sum(price)                  as goods,
        sum(freight)                as freight
    from dwd_order_item
    group by order_id
)
select
    o.order_id,
    o.buyer_id,
    o.state,
    o.status,
    o.order_date,
    o.delivered_date,
    o.promised_date,
    o.is_valid,
    o.is_delivered,
    o.is_on_time,
    o.delivery_days,
    coalesce(g.items, 0)    as items,
    coalesce(g.sellers, 0)  as sellers,
    coalesce(g.goods, 0)    as goods,
    coalesce(g.freight, 0)  as freight,
    coalesce(p.paid, 0)     as paid,
    coalesce(p.voucher, 0)  as voucher,
    p.installments,
    p.main_type,
    r.score
from dwd_order as o
left join goods as g on o.order_id = g.order_id
left join dwd_order_pay as p on o.order_id = p.order_id
left join dwd_order_review as r on o.order_id = r.order_id
