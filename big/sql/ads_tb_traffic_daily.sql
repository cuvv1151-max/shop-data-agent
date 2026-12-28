-- 每天流量：活跃人数、四种行为的人数和次数、当天购买率。category = '全部' 是全站，其余一行一个类目
-- 每个用户每天（每个类目）已经只有一行，数人数用 count(*) 就行，不用 count(distinct)，热门类目也不会全挤到一台机器上
insert overwrite table ads_tb_traffic_daily partition (dt)
select
    category,
    active_users,
    viewers,
    cart_users,
    fav_users,
    buy_users,
    pv,
    carts,
    favs,
    buys,
    round(buy_users / active_users, 4)                      as buy_rate,
    dt
from (
    select
        '全部'                                              as category,
        count(*)                                            as active_users,
        sum(case when pv > 0 then 1 else 0 end)             as viewers,
        sum(case when cart > 0 then 1 else 0 end)           as cart_users,
        sum(case when fav > 0 then 1 else 0 end)            as fav_users,
        sum(case when buy > 0 then 1 else 0 end)            as buy_users,
        sum(pv)                                             as pv,
        sum(cart)                                           as carts,
        sum(fav)                                            as favs,
        sum(buy)                                            as buys,
        dt
    from dws_tb_user_day
    where dt between '{first}' and '{last}'
    group by dt
    union all
    select
        coalesce(cast(cate as string), '未知')              as category,
        count(*)                                            as active_users,
        sum(case when pv > 0 then 1 else 0 end)             as viewers,
        sum(case when cart > 0 then 1 else 0 end)           as cart_users,
        sum(case when fav > 0 then 1 else 0 end)            as fav_users,
        sum(case when buy > 0 then 1 else 0 end)            as buy_users,
        sum(pv)                                             as pv,
        sum(cart)                                           as carts,
        sum(fav)                                            as favs,
        sum(buy)                                            as buys,
        dt
    from dws_tb_user_cate_day
    where dt between '{first}' and '{last}'
    group by dt, coalesce(cast(cate as string), '未知')
) as both_levels
