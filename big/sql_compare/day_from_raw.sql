-- 5 月 6 日每个类目的浏览次数和人数，从没有分区的原始表里找这一天
insert overwrite table cmp_day_from_raw
select coalesce(cast(cate as string), '未知') as category, sum(case when kind = 'pv' then 1 else 0 end) as pv, count(distinct uid) as users
from {behavior} as raw_log
where ts between {may_6} and {may_7} - 1
group by coalesce(cast(cate as string), '未知')
