-- 客户汇总，一个真实客户一行，只算有效订单
create table dws_buyer as
with ranked as (
    select
        buyer_id,
        order_date,
        paid,
        row_number() over (partition by buyer_id order by order_date, order_id)     as nth
    from dws_order
    where is_valid
)
select
    buyer_id,
    count(*)                                    as orders,
    min(order_date)                             as first_date,
    min(case when nth = 2 then order_date end)  as second_date,
    sum(paid)                                   as paid
from ranked
group by buyer_id
