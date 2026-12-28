-- 每天每个资源位的广告，直接从原始日志算
insert overwrite table old_tb_ad_daily partition (dt)
select
    place,
    case when grouping(cate) = 1 then '全部' else coalesce(cast(cate as string), '未知') end   as category,
    count(*)                                                                                    as impressions,
    sum(clk)                                                                                    as clicks,
    round(sum(clk) / count(*), 4)                                                               as ctr,
    count(distinct uid)                                                                         as users,
    substr(cast(date_add(date '1970-01-01', d) as string), 1, 10)                               as dt
from (
    select i.uid, i.place, i.clk, a.cate, cast(floor((i.ts + 28800) / 86400) as int) as d
    from {impressions} as i
    left outer join {ads} as a on i.ad = a.ad
) as shown
where d between {ads_first_day} and {last_day}
group by grouping sets ((d, place), (d, place, cate))
