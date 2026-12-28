-- 邮编坐标表。源表一个邮编有很多行，这里取平均，一个邮编一行
create table dim_zip as
select
    geolocation_zip_code_prefix     as zip,
    round(avg(geolocation_lat), 4)  as lat,
    round(avg(geolocation_lng), 4)  as lng
from ods_geolocation
group by geolocation_zip_code_prefix
