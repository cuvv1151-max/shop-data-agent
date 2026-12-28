-- 转化漏斗：某天看过某个类目的人（人和类目算一对），7 天内有没有加购或收藏、有没有买这个类目。同一天内不分先后
-- 满 7 天才出数，所以最后 7 天没有行。category = '全部' 是全站，其余一行一个类目
-- 用窗口函数找每一对后面最近的一次加购收藏和购买，不用自己和自己关联
insert overwrite table ads_tb_funnel partition (dt)
select
    case when grouping(cate) = 1 then '全部' else coalesce(cast(cate as string), '未知') end   as category,
    count(*)                                                                                    as viewed,
    sum(case when want - d <= 7 then 1 else 0 end)                                              as wanted,
    sum(case when bought - d <= 7 then 1 else 0 end)                                            as bought,
    round(sum(case when want - d <= 7 then 1 else 0 end) / count(*), 4)                         as want_rate,
    round(sum(case when bought - d <= 7 then 1 else 0 end) / count(*), 4)                       as buy_rate,
    dt
from (
    select
        cate,
        dt,
        d,
        pv,
        min(case when cart + fav > 0 then d end) over (partition by uid, cate order by d rows between current row and unbounded following)  as want,
        min(case when buy > 0 then d end) over (partition by uid, cate order by d rows between current row and unbounded following)         as bought
    from (
        select uid, cate, pv, cart, fav, buy, dt, datediff(cast(dt as date), date '1970-01-01') as d
        from dws_tb_user_cate_day
        where dt between '{first_7}' and '{last}' and (dt <= '{last_7}' or act = '1')
    ) as pairs
) as ahead
where pv > 0 and dt between '{first_7}' and '{last_7}'
group by grouping sets ((dt), (dt, cate))
