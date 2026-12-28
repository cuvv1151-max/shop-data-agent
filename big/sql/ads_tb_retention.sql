-- 用户留存：某天活跃的人，第 1、3、7 天后还来不来
-- 每个用户只聚合一次，把来过的日子收成一个数组，不用自己和自己关联
insert overwrite table ads_tb_retention partition (dt)
select
    count(*)                                                                                            as active_users,
    case when d + 1 <= {last_day} then sum(case when array_contains(days, d + 1) then 1 else 0 end) end  as back_1,
    case when d + 3 <= {last_day} then sum(case when array_contains(days, d + 3) then 1 else 0 end) end  as back_3,
    case when d + 7 <= {last_day} then sum(case when array_contains(days, d + 7) then 1 else 0 end) end  as back_7,
    substr(cast(date_add(date '1970-01-01', d) as string), 1, 10)                                                      as dt
from (
    select uid, collect_set(datediff(cast(dt as date), date '1970-01-01')) as days
    from dws_tb_user_day
    where dt between '{first_7}' and '{last}'
    group by uid
) as people
lateral view explode(days) x as d
group by d
