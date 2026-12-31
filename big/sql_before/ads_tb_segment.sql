-- 人群对比，直接从原始日志算：展示明细先和画像、行为汇总关联，再分五个维度统计
insert overwrite table old_tb_segment
select
    case when grouping(gender) = 0 then '性别' when grouping(age) = 0 then '年龄段' when grouping(spend) = 0 then '消费档次'
         when grouping(depth) = 0 then '购物深度' else '城市级别' end                                                                as dim,
    coalesce(cast(case when grouping(gender) = 0 then gender when grouping(age) = 0 then age when grouping(spend) = 0 then spend
                       when grouping(depth) = 0 then depth else city end as string), '未知')                                        as dim_value,
    count(distinct uid)                                                                                                             as users,
    count(*)                                                                                                                        as impressions,
    sum(clk)                                                                                                                        as clicks,
    round(sum(clk) / count(*), 4)                                                                                                   as ctr,
    sum(case when nth = 1 then pv else 0 end)                                                                                       as pv,
    sum(case when nth = 1 and buys > 0 then 1 else 0 end)                                                                           as buyers,
    round(sum(case when nth = 1 and buys > 0 then 1 else 0 end) / count(distinct uid), 4)                                           as buyer_share
from (
    select i.uid, i.clk, coalesce(b.pv, 0) as pv, coalesce(b.buys, 0) as buys, row_number() over (partition by i.uid order by i.ts, i.ad) as nth,
        case when u.gender > 0 then u.gender end as gender, u.age, case when u.spend > 0 then u.spend end as spend,
        case when u.depth > 0 then u.depth end as depth, case when u.city > 0 then u.city end as city
    from {impressions} as i
    left outer join {users} as u on i.uid = u.uid
    left outer join (
        select uid, sum(case when kind = 'pv' then 1 else 0 end) as pv, sum(case when kind = 'buy' then 1 else 0 end) as buys
        from (select uid, kind, cast(floor((ts + 28800) / 86400) as int) as d from {behavior}) as x
        where d between {first_day} and {last_day} group by uid
    ) as b on i.uid = b.uid
    where cast(floor((i.ts + 28800) / 86400) as int) between {ads_first_day} and {last_day}
) as shown
group by grouping sets ((gender), (age), (spend), (depth), (city))
