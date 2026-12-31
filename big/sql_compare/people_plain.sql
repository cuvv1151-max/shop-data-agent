-- 每个类目 22 天里一共多少人来过、多少人买过。最直接的写法：同一个类目的用户编号都送到一台机器上去重，热门类目那台最忙
insert overwrite table cmp_people_plain
select coalesce(cast(cate as string), '未知') as category, count(distinct uid) as users, count(distinct case when kind = 'buy' then uid end) as buy_users
from ods_tb_behavior
where dt between '{first}' and '{last}'
group by coalesce(cast(cate as string), '未知')
