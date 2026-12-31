-- 原始行为日志只读一遍，同时写两张表：按天落地的日志，和“用户、类目、天”的汇总。结果和 big/sql/ 里分开写的两条相同
-- 第一次把 22 天全部算出来时用它。平时新来一天，日志已经落地，只跑分开写的那条汇总
-- 行按“天、用户”分给各台机器，每台分到一样多；只按天分，最忙的一台会拿到平均数的 2.3 倍
from (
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
) as raw_log
insert overwrite table ods_tb_behavior partition (dt)
select
    uid,
    ts,
    kind,
    cate,
    brand,
    dt
distribute by dt, uid
sort by dt, uid, cate, brand, ts
insert overwrite table dws_tb_user_cate_day partition (dt, act)
select
    uid,
    cate,
    sum(case when kind = 'pv' then 1 else 0 end)                                                    as pv,
    sum(case when kind = 'cart' then 1 else 0 end)                                                  as cart,
    sum(case when kind = 'fav' then 1 else 0 end)                                                   as fav,
    sum(case when kind = 'buy' then 1 else 0 end)                                                   as buy,
    dt,
    case when sum(case when kind in ('cart', 'fav', 'buy') then 1 else 0 end) > 0 then '1' else '0' end    as act
where dt between '{first}' and '{last}'
group by uid, cate, dt
distribute by dt, act, uid
sort by dt, act, uid, cate
