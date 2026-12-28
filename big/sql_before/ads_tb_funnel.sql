-- 转化漏斗，直接从原始日志算：看过的“人和类目”和后 7 天的加购、收藏、购买关联
insert overwrite table old_tb_funnel partition (dt)
select
    case when grouping(cate) = 1 then '全部' else coalesce(cast(cate as string), '未知') end   as category,
    count(*)                                                                                    as viewed,
    sum(case when wants > 0 then 1 else 0 end)                                                  as wanted,
    sum(case when buys > 0 then 1 else 0 end)                                                   as bought,
    round(sum(case when wants > 0 then 1 else 0 end) / count(*), 4)                             as want_rate,
    round(sum(case when buys > 0 then 1 else 0 end) / count(*), 4)                              as buy_rate,
    substr(cast(date_add(date '1970-01-01', d) as string), 1, 10)                               as dt
from (
    select
        v.uid,
        v.cate,
        v.d,
        sum(case when w.kind in ('cart', 'fav') and w.d between v.d and v.d + 7 then 1 else 0 end)      as wants,
        sum(case when w.kind = 'buy' and w.d between v.d and v.d + 7 then 1 else 0 end)                 as buys
    from (
        select uid, cate, d from (select uid, cate, kind, cast(floor((ts + 28800) / 86400) as int) as d from {behavior}) as x
        where kind = 'pv' and d between {first_day} and {last_day} - 7 group by uid, cate, d
    ) as v
    left outer join (
        select uid, cate, d, kind from (select uid, cate, kind, cast(floor((ts + 28800) / 86400) as int) as d from {behavior}) as x
        where kind <> 'pv' and d between {first_day} and {last_day} group by uid, cate, d, kind
    ) as w on v.uid = w.uid and v.cate = w.cate
    group by v.uid, v.cate, v.d
) as pairs
group by grouping sets ((d), (d, cate))
