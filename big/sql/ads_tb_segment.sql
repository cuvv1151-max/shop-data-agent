-- 人群对比：按性别、年龄段、消费档次、购物深度、城市级别分组，看人数、广告点击率和购买
-- 先把每个人的广告和行为各汇成一行，再和画像关联一次；五个维度用 grouping sets 一次扫描算完
-- 没有画像、画像缺这一项，都归到“未知”。有一个用户的性别、消费档次、购物深度、城市级别是 0，说明里没有这个取值，也归到“未知”
insert overwrite table ads_tb_segment
select
    case when grouping(gender) = 0 then '性别' when grouping(age) = 0 then '年龄段' when grouping(spend) = 0 then '消费档次'
         when grouping(depth) = 0 then '购物深度' else '城市级别' end                                                                as dim,
    coalesce(cast(case when grouping(gender) = 0 then gender when grouping(age) = 0 then age when grouping(spend) = 0 then spend
                       when grouping(depth) = 0 then depth else city end as string), '未知')                                        as dim_value,
    count(*)                                                                as users,
    sum(impressions)                                                        as impressions,
    sum(clicks)                                                             as clicks,
    round(sum(clicks) / sum(impressions), 4)                                as ctr,
    sum(pv)                                                                 as pv,
    sum(case when buys > 0 then 1 else 0 end)                               as buyers,
    round(sum(case when buys > 0 then 1 else 0 end) / count(*), 4)          as buyer_share
from (
    select
        i.impressions,
        i.clicks,
        coalesce(b.pv, 0)   as pv,
        coalesce(b.buys, 0) as buys,
        case when u.gender > 0 then u.gender end    as gender,
        u.age,
        case when u.spend > 0 then u.spend end      as spend,
        case when u.depth > 0 then u.depth end      as depth,
        case when u.city > 0 then u.city end        as city
    from (select uid, count(*) as impressions, sum(clk) as clicks from dwd_tb_impression where dt between '{ads_start}' and '{last}' group by uid) as i
    left outer join {users} as u on i.uid = u.uid
    left outer join (select uid, sum(pv) as pv, sum(buy) as buys from dws_tb_user_day where dt between '{start}' and '{last}' group by uid) as b on i.uid = b.uid
) as people
group by grouping sets ((gender), (age), (spend), (depth), (city))
