-- 订单评价，一单一行。同一单有多条评价时，只留最后回复的那一条
create table dwd_order_review as
with ranked as (
    select
        order_id,
        review_score,
        cast(review_answer_timestamp as date)                                                       as answered_date,
        row_number() over (partition by order_id order by review_answer_timestamp desc, review_id)  as nth
    from ods_order_reviews
)
select
    order_id,
    review_score    as score,
    answered_date
from ranked
where nth = 1
