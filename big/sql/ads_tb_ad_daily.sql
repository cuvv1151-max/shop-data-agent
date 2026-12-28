-- 每天每个资源位的广告：展示、点击、点击率、看到的人数。category 是广告商品的类目，'全部' 是这个资源位合计
insert overwrite table ads_tb_ad_daily partition (dt)
select
    place,
    case when grouping(cate) = 1 then '全部' else coalesce(cast(cate as string), '未知') end   as category,
    count(*)                                                                                    as impressions,
    sum(clk)                                                                                    as clicks,
    round(sum(clk) / count(*), 4)                                                               as ctr,
    count(distinct uid)                                                                         as users,
    dt
from dwd_tb_impression
where dt between '{ads_first}' and '{last}'
group by grouping sets ((dt, place), (dt, place, cate))
