-- Query 3: Traffic Sources (Session-Level event_params vs First-User traffic_source)
-- Note: collected_traffic_source and session_traffic_source_last_click do NOT exist in Nov 2020 schema.
-- Export result to: data/processed/03_traffic_sources.csv

WITH events_extracted AS (
  SELECT
    event_timestamp,
    event_bundle_sequence_id,
    user_pseudo_id,
    (SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_id') AS ga_session_id,
    (
      SELECT COALESCE(SAFE_CAST(value.string_value AS INT64), value.int_value)
      FROM UNNEST(event_params)
      WHERE key = 'session_engaged'
    ) AS session_engaged_val,
    (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'source') AS ep_source,
    (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'medium') AS ep_medium,
    traffic_source.source AS user_source,
    traffic_source.medium AS user_medium
  FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
  WHERE _TABLE_SUFFIX BETWEEN '20201101' AND '20201130'
),
session_base AS (
  SELECT
    user_pseudo_id,
    CONCAT(user_pseudo_id, '|', CAST(ga_session_id AS STRING)) AS session_key,
    MAX(IF(session_engaged_val = 1, 1, 0)) AS is_session_engaged,
    ARRAY_AGG(
      IF(ep_source IS NOT NULL OR ep_medium IS NOT NULL, STRUCT(ep_source, ep_medium), NULL)
      IGNORE NULLS
      ORDER BY event_timestamp ASC, event_bundle_sequence_id ASC
      LIMIT 1
    )[SAFE_OFFSET(0)] AS first_ep_attr,
    ARRAY_AGG(
      STRUCT(user_source, user_medium)
      ORDER BY event_timestamp ASC, event_bundle_sequence_id ASC
      LIMIT 1
    )[SAFE_OFFSET(0)] AS first_user_attr
  FROM events_extracted
  WHERE user_pseudo_id IS NOT NULL
    AND TRIM(user_pseudo_id) != ''
    AND ga_session_id IS NOT NULL
  GROUP BY user_pseudo_id, session_key
),
scoped AS (
  SELECT
    'session_event_params' AS attribution_scope,
    COALESCE(NULLIF(TRIM(first_ep_attr.ep_source), ''), '(not set in event_params)') AS source,
    COALESCE(NULLIF(TRIM(first_ep_attr.ep_medium), ''), '(not set in event_params)') AS medium,
    user_pseudo_id,
    session_key,
    is_session_engaged
  FROM session_base
  UNION ALL
  SELECT
    'first_user_traffic_source' AS attribution_scope,
    COALESCE(NULLIF(TRIM(first_user_attr.user_source), ''), '(not set)') AS source,
    COALESCE(NULLIF(TRIM(first_user_attr.user_medium), ''), '(not set)') AS medium,
    user_pseudo_id,
    session_key,
    is_session_engaged
  FROM session_base
),
agg AS (
  SELECT
    attribution_scope,
    source,
    medium,
    COUNT(DISTINCT session_key) AS sessions,
    COUNT(DISTINCT user_pseudo_id) AS users,
    COUNTIF(is_session_engaged = 1) AS engaged_sessions,
    COUNTIF(is_session_engaged != 1) AS bounced_sessions
  FROM scoped
  GROUP BY attribution_scope, source, medium
)
SELECT
  attribution_scope,
  ROW_NUMBER() OVER (PARTITION BY attribution_scope ORDER BY sessions DESC, users DESC, source ASC, medium ASC) AS source_rank,
  source,
  medium,
  sessions,
  users,
  engaged_sessions,
  bounced_sessions,
  SUM(sessions) OVER (PARTITION BY attribution_scope) AS total_sessions_in_scope,
  ROUND(SAFE_DIVIDE(sessions, SUM(sessions) OVER (PARTITION BY attribution_scope)) * 100.0, 4) AS pct_of_sessions,
  ROUND(SAFE_DIVIDE(engaged_sessions, sessions) * 100.0, 4) AS engagement_rate_pct,
  ROUND((1.0 - SAFE_DIVIDE(engaged_sessions, sessions)) * 100.0, 4) AS bounce_rate_pct
FROM agg
ORDER BY attribution_scope, source_rank;
