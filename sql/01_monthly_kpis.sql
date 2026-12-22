-- Query 1: Monthly Website KPIs and Data Quality Audit (November 1-30, 2020)
-- Verified against bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_20201101..20201130
-- Export result to: data/processed/01_monthly_kpis.csv

WITH base_events AS (
  SELECT
    event_date,
    event_timestamp,
    event_bundle_sequence_id,
    event_name,
    user_pseudo_id,
    device.category AS device_category,
    (SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_id') AS ga_session_id,
    (SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_number') AS ga_session_number,
    (SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'engagement_time_msec') AS engagement_time_msec,
    (
      SELECT COALESCE(SAFE_CAST(value.string_value AS INT64), value.int_value)
      FROM UNNEST(event_params)
      WHERE key = 'session_engaged'
    ) AS session_engaged_val,
    (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'page_location') AS page_location
  FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
  WHERE _TABLE_SUFFIX BETWEEN '20201101' AND '20201130'
),
audit AS (
  SELECT
    COUNT(*) AS total_events,
    COUNT(DISTINCT event_date) AS distinct_event_dates,
    MIN(event_date) AS min_event_date,
    MAX(event_date) AS max_event_date,
    COUNTIF(user_pseudo_id IS NULL OR TRIM(user_pseudo_id) = '') AS missing_user_pseudo_id,
    COUNTIF(ga_session_id IS NULL) AS missing_ga_session_id,
    COUNTIF(event_timestamp IS NULL OR event_timestamp <= 0) AS invalid_timestamps,
    COUNTIF(event_name = 'page_view' AND (page_location IS NULL OR TRIM(page_location) = '')) AS missing_page_location_on_pv,
    COUNTIF(device_category IS NULL OR device_category NOT IN ('desktop', 'mobile', 'tablet')) AS unexpected_device_category,
    COUNTIF(event_name = 'page_view') AS total_page_views,
    COUNTIF(event_name = 'purchase') AS total_purchase_events,
    SUM(COALESCE(engagement_time_msec, 0)) AS total_engagement_time_msec
  FROM base_events
),
dup_check AS (
  SELECT
    COALESCE(SUM(cnt - 1), 0) AS same_ts_event_page_duplicates
  FROM (
    SELECT
      user_pseudo_id,
      ga_session_id,
      event_timestamp,
      event_name,
      page_location,
      COUNT(*) AS cnt
    FROM base_events
    GROUP BY 1, 2, 3, 4, 5
    HAVING COUNT(*) > 1
  )
),
sessions AS (
  SELECT
    user_pseudo_id,
    CONCAT(user_pseudo_id, '|', CAST(ga_session_id AS STRING)) AS session_key,
    MAX(IF(session_engaged_val = 1, 1, 0)) AS is_session_engaged,
    MIN(ga_session_number) AS session_number,
    MAX(IF(event_name = 'first_visit', 1, 0)) AS has_first_visit,
    MAX(IF(event_name = 'purchase', 1, 0)) AS has_purchase
  FROM base_events
  WHERE user_pseudo_id IS NOT NULL
    AND TRIM(user_pseudo_id) != ''
    AND ga_session_id IS NOT NULL
  GROUP BY user_pseudo_id, session_key
),
user_rollup AS (
  SELECT
    user_pseudo_id,
    MIN(session_number) AS min_session_number
  FROM sessions
  GROUP BY user_pseudo_id
),
session_agg AS (
  SELECT
    COUNT(DISTINCT user_pseudo_id) AS total_users,
    COUNT(DISTINCT session_key) AS total_sessions,
    COUNTIF(is_session_engaged = 1) AS engaged_sessions,
    COUNTIF(is_session_engaged != 1) AS bounced_sessions,
    COUNTIF(session_number = 1) AS new_user_sessions,
    COUNTIF(session_number > 1) AS returning_user_sessions,
    COUNTIF(has_purchase = 1) AS purchase_sessions
  FROM sessions
),
user_agg AS (
  SELECT
    COUNTIF(min_session_number = 1) AS new_users_nov,
    COUNTIF(min_session_number > 1) AS returning_only_users_nov
  FROM user_rollup
)
SELECT
  '2020-11-01' AS reporting_start_date,
  '2020-11-30' AS reporting_end_date,
  audit.min_event_date,
  audit.max_event_date,
  audit.distinct_event_dates,
  audit.total_events,
  audit.missing_user_pseudo_id,
  audit.missing_ga_session_id,
  audit.invalid_timestamps,
  audit.missing_page_location_on_pv,
  audit.unexpected_device_category,
  dup_check.same_ts_event_page_duplicates,
  session_agg.total_users,
  user_agg.new_users_nov,
  user_agg.returning_only_users_nov,
  session_agg.total_sessions,
  session_agg.new_user_sessions,
  session_agg.returning_user_sessions,
  audit.total_page_views,
  audit.total_engagement_time_msec,
  ROUND(SAFE_DIVIDE(audit.total_engagement_time_msec, session_agg.total_sessions), 2) AS avg_engagement_time_msec,
  ROUND(SAFE_DIVIDE(audit.total_engagement_time_msec, session_agg.total_sessions) / 1000.0, 2) AS avg_engagement_time_sec,
  ROUND(SAFE_DIVIDE(audit.total_engagement_time_msec, session_agg.total_sessions) / 60000.0, 4) AS avg_engagement_time_min,
  session_agg.engaged_sessions,
  session_agg.bounced_sessions,
  ROUND(SAFE_DIVIDE(session_agg.engaged_sessions, session_agg.total_sessions) * 100.0, 4) AS engagement_rate_pct,
  ROUND((1.0 - SAFE_DIVIDE(session_agg.engaged_sessions, session_agg.total_sessions)) * 100.0, 4) AS bounce_rate_pct,
  ROUND(SAFE_DIVIDE(audit.total_page_views, session_agg.total_sessions), 4) AS pages_per_session,
  ROUND(SAFE_DIVIDE(session_agg.total_sessions, session_agg.total_users), 4) AS avg_sessions_per_user,
  session_agg.purchase_sessions,
  audit.total_purchase_events,
  ROUND(SAFE_DIVIDE(session_agg.purchase_sessions, session_agg.total_sessions) * 100.0, 4) AS session_purchase_conversion_rate_pct
FROM audit, dup_check, session_agg, user_agg;
