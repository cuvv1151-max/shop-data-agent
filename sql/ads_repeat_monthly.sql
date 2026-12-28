-- 复购月报：按首单月份分组，看首单后 90 天内有没有再下有效订单
create table ads_repeat_monthly as
select
    cast(date_trunc('month', first_date) as date)                                   as month,
    count(*)                                                                        as new_buyers,
    count(case when second_date - first_date <= 90 then 1 end)                      as repeat_buyers,
    round(count(case when second_date - first_date <= 90 then 1 end) / count(*), 4) as repeat_rate
from dws_buyer
group by 1
