-- 卖家看板，合并之前的写法：直接从源表算
create table ads_seller_board as
with review as (
    select order_id, review_score as score
    from (
        select order_id, review_score, row_number() over (partition by order_id order by review_answer_timestamp desc, review_id) as nth
        from ods_order_reviews
    ) as ranked
    where nth = 1
),
lines as (
    select seller_id, order_id, sum(price) as goods from ods_order_items group by seller_id, order_id
),
monthly as (
    select
        l.seller_id,
        cast(date_trunc('month', cast(o.order_purchase_timestamp as date)) as date) as month,
        count(*)                                                                    as orders,
        sum(l.goods)                                                                as goods,
        round(avg(case when o.order_status = 'delivered' and o.order_delivered_customer_date is not null
            then cast(cast(o.order_delivered_customer_date as date) <= cast(o.order_estimated_delivery_date as date) as int) end), 4)   as on_time_rate,
        round(avg(r.score), 2)                                                                                                          as score
    from lines as l
    join ods_orders as o on l.order_id = o.order_id
    left join review as r on o.order_id = r.order_id
    where o.order_status not in ('canceled', 'unavailable')
    group by 1, 2
)
select
    m.month,
    m.seller_id,
    s.seller_state                                      as state,
    m.orders,
    m.goods,
    m.on_time_rate,
    m.score,
    case
        when m.on_time_rate >= case when m.month < date '2018-04-01' then 0.90 else 0.95 end and m.score >= 4 then 'A'
        when m.on_time_rate >= 0.80 and m.score >= 3 then 'B'
        else 'C'
    end                                                 as level
from monthly as m
join ods_sellers as s on m.seller_id = s.seller_id
where m.orders >= 10
