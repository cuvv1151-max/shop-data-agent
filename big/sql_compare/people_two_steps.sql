-- 同样的结果，分两步：先按“类目、用户”去重，同一个类目的用户分散在各台机器上；再按类目数行数，各台先数好自己那份再汇总
insert overwrite table cmp_people_two_steps
select coalesce(cast(cate as string), '未知') as category, count(*) as users, sum(bought) as buy_users
from (
    select cate, uid, max(case when kind = 'buy' then 1 else 0 end) as bought
    from ods_tb_behavior
    where dt between '{first}' and '{last}'
    group by cate, uid
) as one_row_each
group by coalesce(cast(cate as string), '未知')
