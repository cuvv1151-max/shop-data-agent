-- 客户编号对照表。源表的 customer_id 每下一单就换一个，buyer_id 才是同一个人
create table dim_customer as
select
    customer_id,
    customer_unique_id                      as buyer_id,
    customer_state                          as state,
    customer_city                           as city,
    lpad(customer_zip_code_prefix, 5, '0')  as zip         -- 源表丢了开头的 0，补到 5 位才能和邮编坐标表关联
from ods_customers
