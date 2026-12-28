-- 5 月 6 日每个类目的浏览次数和人数，只读这一天的分区
insert overwrite table cmp_day_from_partition
select coalesce(cast(cate as string), '未知') as category, sum(case when kind = 'pv' then 1 else 0 end) as pv, count(distinct uid) as users
from ods_tb_behavior
where dt = '2017-05-06'
group by coalesce(cast(cate as string), '未知')
