-- 广告展示明细，一次展示一行，带上广告的类目和价格。广告信息表很小，放进内存关联，不用把大表打散
insert overwrite table dwd_tb_impression partition (dt)
select /*+ mapjoin(a) */
    i.uid,
    i.ad,
    i.place,
    i.clk,
    a.cate,
    a.price,
    i.dt
from ods_tb_impression as i
left outer join {ads} as a on i.ad = a.ad
where i.dt between '{ads_first}' and '{last}'
distribute by dt
sort by uid
