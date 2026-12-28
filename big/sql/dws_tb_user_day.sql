-- 用户、天：四种行为各多少次，看了几个类目
insert overwrite table dws_tb_user_day partition (dt)
select
    uid,
    sum(pv)     as pv,
    sum(cart)   as cart,
    sum(fav)    as fav,
    sum(buy)    as buy,
    count(*)    as cates,
    dt
from dws_tb_user_cate_day
where dt between '{first}' and '{last}'
group by uid, dt
distribute by dt
sort by uid
