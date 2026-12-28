-- 每天每个类目的人数和购买人数，最直接的写法：同一个类目的用户编号都送到一台机器上去重，热门类目那台最慢
insert overwrite table cmp_skew_plain
select coalesce(cast(cate as string), '未知') as category, dt as log_day, count(distinct uid) as users, count(distinct case when kind = 'buy' then uid end) as buy_users
from ods_tb_behavior
where dt between '{first}' and '{last}'
group by coalesce(cast(cate as string), '未知'), dt
