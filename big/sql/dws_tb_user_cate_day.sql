-- 用户、类目、天：四种行为各多少次。流量、漏斗、留存都从这里往上算，不再碰原始日志
-- 二级分区 act：当天对这个类目有加购、收藏或购买的是 1，只看过的是 0。漏斗往后看 7 天时只需要读 act = '1' 的那一小块
-- 写入时按用户和类目排序，相邻的值接近，压缩后更小，后面每次读都便宜
insert overwrite table dws_tb_user_cate_day partition (dt, act)
select
    uid,
    cate,
    pv,
    cart,
    fav,
    buy,
    dt,
    case when cart + fav + buy > 0 then '1' else '0' end    as act
from (
    select
        uid,
        cate,
        sum(case when kind = 'pv' then 1 else 0 end)        as pv,
        sum(case when kind = 'cart' then 1 else 0 end)      as cart,
        sum(case when kind = 'fav' then 1 else 0 end)       as fav,
        sum(case when kind = 'buy' then 1 else 0 end)       as buy,
        dt
    from ods_tb_behavior
    where dt between '{first}' and '{last}'
    group by uid, cate, dt
) as counted
distribute by dt, act, uid
sort by dt, act, uid, cate
