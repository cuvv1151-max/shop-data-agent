-- 行为日志按天落地。源表没有分区，这里按北京时间拆成一天一个分区；时间不在这 22 天里的放进 dt = 'other'，不丢
-- 写入时同一个用户、同一个类目的行挨在一起，压缩后更小。行按“天、用户”分给各台机器：只按天分，几天会碰到一台机器上，别的机器都等它
insert overwrite table ods_tb_behavior partition (dt)
select
    uid,
    ts,
    kind,
    cate,
    brand,
    case when d between {first_day} and {last_day} then substr(cast(date_add(date '1970-01-01', d) as string), 1, 10) else 'other' end as dt
from (
    select uid, ts, kind, cate, brand, cast(floor((ts + 28800) / 86400) as int) as d
    from {behavior}
) as days
distribute by dt, uid
sort by dt, uid, cate, brand, ts
