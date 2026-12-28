-- 卖家表
create table dim_seller as
select
    seller_id,
    seller_state                            as state,
    seller_city                             as city,
    lpad(seller_zip_code_prefix, 5, '0')    as zip
from ods_sellers
