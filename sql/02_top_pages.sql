-- Query 2: Top Viewed Pages (Top 100 Clean Paths with Full-Site Denominator)
-- Verified against bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_20201101..20201130
-- Export result to: data/processed/02_top_pages.csv

WITH pv_events AS (
  SELECT
    user_pseudo_id,
    CONCAT(
      user_pseudo_id,
      '|',
      CAST((SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_id') AS STRING)
    ) AS session_key,
    (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'page_location') AS raw_page_location
  FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
  WHERE _TABLE_SUFFIX BETWEEN '20201101' AND '20201130'
    AND event_name = 'page_view'
),
cleaned AS (
  SELECT
    user_pseudo_id,
    session_key,
    raw_page_location,
    CASE
      WHEN raw_page_location IS NULL OR TRIM(raw_page_location) = '' THEN '(missing)'
      WHEN NOT REGEXP_CONTAINS(TRIM(raw_page_location), r'^https?://')
           AND NOT STARTS_WITH(TRIM(raw_page_location), '/') THEN '(malformed)'
      ELSE COALESCE(
        NULLIF(
          REGEXP_REPLACE(
            LOWER(
              REGEXP_REPLACE(
                REGEXP_REPLACE(TRIM(raw_page_location), r'[?#].*$', ''),
                r'^https?://[^/]+',
                ''
              )
            ),
            r'/+',
            '/'
          ),
          ''
        ),
        '/'
      )
    END AS page_path
  FROM pv_events
),
agg AS (
  SELECT
    page_path,
    COUNT(*) AS page_views,
    COUNT(DISTINCT user_pseudo_id) AS unique_visitors,
    COUNT(DISTINCT session_key) AS sessions_with_page,
    COUNT(DISTINCT raw_page_location) AS raw_url_variants
  FROM cleaned
  GROUP BY page_path
)
SELECT
  ROW_NUMBER() OVER (ORDER BY page_views DESC, unique_visitors DESC, page_path ASC) AS page_rank,
  page_path,
  page_views,
  unique_visitors,
  sessions_with_page,
  raw_url_variants,
  SUM(page_views) OVER () AS total_site_page_views,
  ROUND(SAFE_DIVIDE(page_views, SUM(page_views) OVER ()) * 100.0, 4) AS pct_of_total_page_views
FROM agg
ORDER BY page_views DESC, unique_visitors DESC, page_path ASC
LIMIT 100;
