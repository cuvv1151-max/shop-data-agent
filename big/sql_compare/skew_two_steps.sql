-- 同样的结果，分两步：先按“类目、天、用户”去重，这一步很均匀；再按“类目、天”数行数，可以先在各台机器上数好再汇总
insert overwrite table cmp_skew_two_steps
select coalesce(cast(cate as string), '未知') as category, log_day, count(*) as users, sum(bought) as buy_users
from (
    select cate, dt as log_day, uid, max(case when kind = 'buy' then 1 else 0 end) as bought
    from ods_tb_behavior
    where dt between '{first}' and '{last}'
    group by cate, dt, uid
) as one_row_each
group by coalesce(cast(cate as string), '未知'), log_day
