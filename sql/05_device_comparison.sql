-- Query 5: Device Category Comparison (Mobile vs Desktop, Keeping Tablet Separate)
-- Verified against bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_20201101..20201130
-- Export result to: data/processed/05_device_comparison.csv

WITH base_events AS (
  SELECT
    event_timestamp,
    event_bundle_sequence_id,
    event_name,
    user_pseudo_id,
    COALESCE(NULLIF(TRIM(device.category), ''), '(missing)') AS event_device_category,
    (SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_id') AS ga_session_id,
    (SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'engagement_time_msec') AS engagement_time_msec,
    (
      SELECT COALESCE(SAFE_CAST(value.string_value AS INT64), value.int_value)
      FROM UNNEST(event_params)
      WHERE key = 'session_engaged'
    ) AS session_engaged_val
  FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
  WHERE _TABLE_SUFFIX BETWEEN '20201101' AND '20201130'
),
session_rollup AS (
  SELECT
    user_pseudo_id,
    CONCAT(user_pseudo_id, '|', CAST(ga_session_id AS STRING)) AS session_key,
    ARRAY_AGG(event_device_category ORDER BY event_timestamp ASC, event_bundle_sequence_id ASC LIMIT 1)[SAFE_OFFSET(0)] AS device_category,
    COUNT(DISTINCT event_device_category) AS distinct_devices_in_session,
    COUNTIF(event_name = 'page_view') AS session_page_views,
    SUM(COALESCE(engagement_time_msec, 0)) AS session_engagement_msec,
    MAX(IF(session_engaged_val = 1, 1, 0)) AS is_session_engaged,
    MAX(IF(event_name = 'purchase', 1, 0)) AS has_purchase,
    COUNTIF(event_name = 'purchase') AS session_purchase_events
  FROM base_events
  WHERE user_pseudo_id IS NOT NULL
    AND TRIM(user_pseudo_id) != ''
    AND ga_session_id IS NOT NULL
  GROUP BY user_pseudo_id, session_key
)
SELECT
  device_category,
  COUNT(DISTINCT user_pseudo_id) AS users,
  COUNT(DISTINCT session_key) AS sessions,
  SUM(session_page_views) AS page_views,
  SUM(session_engagement_msec) AS total_engagement_time_msec,
  ROUND(SAFE_DIVIDE(SUM(session_engagement_msec), COUNT(DISTINCT session_key)) / 1000.0, 2) AS avg_engagement_time_sec,
  ROUND(SAFE_DIVIDE(SUM(session_engagement_msec), COUNT(DISTINCT session_key)) / 60000.0, 4) AS avg_engagement_time_min,
  COUNTIF(is_session_engaged = 1) AS engaged_sessions,
  COUNTIF(is_session_engaged != 1) AS bounced_sessions,
  ROUND(SAFE_DIVIDE(COUNTIF(is_session_engaged = 1), COUNT(DISTINCT session_key)) * 100.0, 4) AS engagement_rate_pct,
  ROUND((1.0 - SAFE_DIVIDE(COUNTIF(is_session_engaged = 1), COUNT(DISTINCT session_key))) * 100.0, 4) AS bounce_rate_pct,
  ROUND(SAFE_DIVIDE(SUM(session_page_views), COUNT(DISTINCT session_key)), 4) AS pages_per_session,
  COUNTIF(has_purchase = 1) AS purchase_sessions,
  SUM(session_purchase_events) AS purchase_events,
  ROUND(SAFE_DIVIDE(COUNTIF(has_purchase = 1), COUNT(DISTINCT session_key)) * 100.0, 4) AS purchase_conversion_rate_pct,
  COUNTIF(distinct_devices_in_session > 1) AS multi_device_sessions_count,
  SUM(COUNT(DISTINCT session_key)) OVER () AS total_sessions_all_devices
FROM session_rollup
GROUP BY device_category
ORDER BY sessions DESC;
