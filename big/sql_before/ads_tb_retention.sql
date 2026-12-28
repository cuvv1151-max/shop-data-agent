-- 用户留存，直接从原始日志算：每个用户每天一行，和自己关联三次
insert overwrite table old_tb_retention partition (dt)
select
    count(*)                                                        as active_users,
    case when a.d + 1 <= {last_day} then count(b.uid) end           as back_1,
    case when a.d + 3 <= {last_day} then count(c.uid) end           as back_3,
    case when a.d + 7 <= {last_day} then count(e.uid) end           as back_7,
    substr(cast(date_add(date '1970-01-01', a.d) as string), 1, 10)                as dt
from (select uid, d from (select uid, cast(floor((ts + 28800) / 86400) as int) as d from {behavior}) as x where d between {first_day} and {last_day} group by uid, d) as a
left outer join (select uid, d - 1 as d from (select uid, cast(floor((ts + 28800) / 86400) as int) as d from {behavior}) as x group by uid, d) as b on a.uid = b.uid and a.d = b.d
left outer join (select uid, d - 3 as d from (select uid, cast(floor((ts + 28800) / 86400) as int) as d from {behavior}) as x group by uid, d) as c on a.uid = c.uid and a.d = c.d
left outer join (select uid, d - 7 as d from (select uid, cast(floor((ts + 28800) / 86400) as int) as d from {behavior}) as x group by uid, d) as e on a.uid = e.uid and a.d = e.d
group by a.d
