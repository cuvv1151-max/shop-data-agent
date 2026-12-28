-- 广告展示日志按天落地，和行为日志一样：一天一个分区，时间不对的放进 dt = 'other'
insert overwrite table ods_tb_impression partition (dt)
select
    uid,
    ts,
    ad,
    place,
    clk,
    case when d between {ads_first_day} and {last_day} then substr(cast(date_add(date '1970-01-01', d) as string), 1, 10) else 'other' end as dt
from (
    select uid, ts, ad, place, clk, cast(floor((ts + 28800) / 86400) as int) as d
    from {impressions}
) as days
distribute by dt
sort by uid, ts
