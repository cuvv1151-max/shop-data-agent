-- 卖家看板：每月有效订单不少于 10 单的卖家。2018-04-01 起 A 级的准时率门槛从 0.90 提高到 0.95
create table ads_seller_board as
select
    m.month,
    m.seller_id,
    s.state,
    m.orders,
    m.goods,
    m.on_time_rate,
    m.score,
    case
        when m.on_time_rate >= case when m.month < date '2018-04-01' then 0.90 else 0.95 end and m.score >= 4 then 'A'
        when m.on_time_rate >= 0.80 and m.score >= 3 then 'B'
        else 'C'
    end                                                 as level
from dws_seller_month as m
join dim_seller as s on m.seller_id = s.seller_id
where m.orders >= 10
