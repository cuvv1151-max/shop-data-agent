-- 每天流量，直接从原始日志算：全站和每个类目，数人数用 count(distinct)
insert overwrite table old_tb_traffic_daily partition (dt)
select
    case when grouping(cate) = 1 then '全部' else coalesce(cast(cate as string), '未知') end   as category,
    count(distinct uid)                                                                         as active_users,
    count(distinct case when kind = 'pv' then uid end)                                          as viewers,
    count(distinct case when kind = 'cart' then uid end)                                        as cart_users,
    count(distinct case when kind = 'fav' then uid end)                                         as fav_users,
    count(distinct case when kind = 'buy' then uid end)                                         as buy_users,
    sum(case when kind = 'pv' then 1 else 0 end)                                                as pv,
    sum(case when kind = 'cart' then 1 else 0 end)                                              as carts,
    sum(case when kind = 'fav' then 1 else 0 end)                                               as favs,
    sum(case when kind = 'buy' then 1 else 0 end)                                               as buys,
    round(count(distinct case when kind = 'buy' then uid end) / count(distinct uid), 4)         as buy_rate,
    substr(cast(date_add(date '1970-01-01', d) as string), 1, 10)                               as dt
from (select uid, kind, cate, cast(floor((ts + 28800) / 86400) as int) as d from {behavior}) as days
where d between {first_day} and {last_day}
group by grouping sets ((d), (d, cate))
