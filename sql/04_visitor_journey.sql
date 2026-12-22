-- Query 4: Chronological Visitor Journey, Conversion Funnel, and Top Sequences
-- Verified against bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_20201101..20201130
-- Export result to: data/processed/04_visitor_journey.csv

WITH pv_or_ecom AS (
  SELECT
    event_timestamp,
    event_bundle_sequence_id,
    event_name,
    user_pseudo_id,
    (SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_id') AS ga_session_id,
    CASE
      WHEN (SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'page_location') IS NULL
        OR TRIM((SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'page_location')) = '' THEN '(missing)'
      ELSE COALESCE(
        NULLIF(
          REGEXP_REPLACE(
            LOWER(
              REGEXP_REPLACE(
                REGEXP_REPLACE(TRIM((SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'page_location')), r'[?#].*$', ''),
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
  FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
  WHERE _TABLE_SUFFIX BETWEEN '20201101' AND '20201130'
),
flagged AS (
  SELECT
    CONCAT(user_pseudo_id, '|', CAST(ga_session_id AS STRING)) AS session_key,
    event_timestamp,
    event_bundle_sequence_id,
    event_name,
    page_path,
    (event_name = 'page_view' AND page_path IN ('/', '/home', '/home.')) AS is_homepage,
    (
      event_name = 'view_item'
      OR (
        event_name = 'page_view'
        AND (
          STARTS_WITH(page_path, '/google+redesign/')
          OR STARTS_WITH(page_path, '/google redesign/')
          OR STARTS_WITH(page_path, '/google+rmg+redesign/')
          OR STARTS_WITH(page_path, '/google+greenesign/')
          OR STARTS_WITH(page_path, '/google+yellowesign/')
          OR STARTS_WITH(page_path, '/google+redsign/')
          OR STARTS_WITH(page_path, '/eco/')
          OR STARTS_WITH(page_path, '/clearance/')
          OR page_path = '/storeitem.html'
        )
      )
    ) AS is_product,
    (
      event_name = 'add_to_cart'
      OR (
        event_name = 'page_view'
        AND page_path IN ('/basket.html', '/basket.html.', '/basket.html)', '/basket.html/home', '/basket.html/quickview', '/shop.axd/cart')
      )
    ) AS is_cart,
    (
      event_name IN ('begin_checkout', 'add_shipping_info', 'add_payment_info')
      OR (
        event_name = 'page_view'
        AND page_path IN ('/yourinfo.html', '/payment.html', '/revieworder.html')
      )
    ) AS is_checkout,
    (
      event_name = 'purchase'
      OR (
        event_name = 'page_view'
        AND page_path IN ('/ordercompleted.html', '/basket.html/order-confirmed')
      )
    ) AS is_purchase
  FROM pv_or_ecom
  WHERE user_pseudo_id IS NOT NULL
    AND TRIM(user_pseudo_id) != ''
    AND ga_session_id IS NOT NULL
),
s1 AS (
  SELECT
    session_key,
    MIN(IF(is_homepage, event_timestamp, NULL)) AS t1,
    MIN(IF(is_product, event_timestamp, NULL)) AS any_t2,
    MIN(IF(is_cart, event_timestamp, NULL)) AS any_t3,
    MIN(IF(is_checkout, event_timestamp, NULL)) AS any_t4,
    MIN(IF(is_purchase, event_timestamp, NULL)) AS any_t5,
    MIN(IF(event_name = 'page_view', event_timestamp, NULL)) AS e1,
    MIN(IF(event_name = 'view_item', event_timestamp, NULL)) AS any_e2,
    MIN(IF(event_name = 'add_to_cart', event_timestamp, NULL)) AS any_e3,
    MIN(IF(event_name = 'begin_checkout', event_timestamp, NULL)) AS any_e4,
    MIN(IF(event_name = 'purchase', event_timestamp, NULL)) AS any_e5
  FROM flagged
  GROUP BY session_key
),
s2 AS (
  SELECT
    s1.*,
    MIN(IF(f.is_product AND f.event_timestamp > s1.t1, f.event_timestamp, NULL)) AS t2,
    MIN(IF(f.event_name = 'view_item' AND f.event_timestamp > s1.e1, f.event_timestamp, NULL)) AS e2
  FROM s1
  LEFT JOIN flagged f
    ON f.session_key = s1.session_key
   AND (f.is_product OR f.event_name = 'view_item')
  GROUP BY 1,2,3,4,5,6,7,8,9,10,11
),
s3 AS (
  SELECT
    s2.*,
    MIN(IF(f.is_cart AND f.event_timestamp > s2.t2, f.event_timestamp, NULL)) AS t3,
    MIN(IF(f.event_name = 'add_to_cart' AND f.event_timestamp > s2.e2, f.event_timestamp, NULL)) AS e3
  FROM s2
  LEFT JOIN flagged f
    ON f.session_key = s2.session_key
   AND (f.is_cart OR f.event_name = 'add_to_cart')
  GROUP BY 1,2,3,4,5,6,7,8,9,10,11,12,13
),
s4 AS (
  SELECT
    s3.*,
    MIN(IF(f.is_checkout AND f.event_timestamp > s3.t3, f.event_timestamp, NULL)) AS t4,
    MIN(IF(f.event_name = 'begin_checkout' AND f.event_timestamp > s3.e3, f.event_timestamp, NULL)) AS e4
  FROM s3
  LEFT JOIN flagged f
    ON f.session_key = s3.session_key
   AND (f.is_checkout OR f.event_name = 'begin_checkout')
  GROUP BY 1,2,3,4,5,6,7,8,9,10,11,12,13,14,15
),
s5 AS (
  SELECT
    s4.*,
    MIN(IF(f.is_purchase AND f.event_timestamp > s4.t4, f.event_timestamp, NULL)) AS t5,
    MIN(IF(f.event_name = 'purchase' AND f.event_timestamp > s4.e4, f.event_timestamp, NULL)) AS e5
  FROM s4
  LEFT JOIN flagged f
    ON f.session_key = s4.session_key
   AND (f.is_purchase OR f.event_name = 'purchase')
  GROUP BY 1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17
),
totals AS (
  SELECT COUNT(*) AS total_sessions FROM s5
),
combined_funnel AS (
  SELECT 'combined_funnel' AS record_type, 1 AS stage_or_rank, 'Homepage' AS stage_or_journey_label,
         COUNTIF(t1 IS NOT NULL) AS strict_sessions, COUNTIF(t1 IS NOT NULL) AS any_order_sessions FROM s5
  UNION ALL
  SELECT 'combined_funnel', 2, 'Product Page',
         COUNTIF(t2 IS NOT NULL), COUNTIF(any_t2 IS NOT NULL) FROM s5
  UNION ALL
  SELECT 'combined_funnel', 3, 'Cart',
         COUNTIF(t3 IS NOT NULL), COUNTIF(any_t3 IS NOT NULL) FROM s5
  UNION ALL
  SELECT 'combined_funnel', 4, 'Checkout',
         COUNTIF(t4 IS NOT NULL), COUNTIF(any_t4 IS NOT NULL) FROM s5
  UNION ALL
  SELECT 'combined_funnel', 5, 'Purchase',
         COUNTIF(t5 IS NOT NULL), COUNTIF(any_t5 IS NOT NULL) FROM s5
),
event_funnel AS (
  SELECT 'event_only_funnel' AS record_type, 1 AS stage_or_rank, 'page_view' AS stage_or_journey_label,
         COUNTIF(e1 IS NOT NULL) AS strict_sessions, COUNTIF(e1 IS NOT NULL) AS any_order_sessions FROM s5
  UNION ALL
  SELECT 'event_only_funnel', 2, 'view_item',
         COUNTIF(e2 IS NOT NULL), COUNTIF(any_e2 IS NOT NULL) FROM s5
  UNION ALL
  SELECT 'event_only_funnel', 3, 'add_to_cart',
         COUNTIF(e3 IS NOT NULL), COUNTIF(any_e3 IS NOT NULL) FROM s5
  UNION ALL
  SELECT 'event_only_funnel', 4, 'begin_checkout',
         COUNTIF(e4 IS NOT NULL), COUNTIF(any_e4 IS NOT NULL) FROM s5
  UNION ALL
  SELECT 'event_only_funnel', 5, 'purchase',
         COUNTIF(e5 IS NOT NULL), COUNTIF(any_e5 IS NOT NULL) FROM s5
),
stage_events AS (
  SELECT
    session_key,
    event_timestamp,
    event_bundle_sequence_id,
    CASE
      WHEN is_purchase THEN 'Purchase'
      WHEN is_checkout THEN 'Checkout'
      WHEN is_cart THEN 'Cart'
      WHEN is_product THEN 'Product Page'
      WHEN is_homepage THEN 'Homepage'
      ELSE NULL
    END AS stage_name
  FROM flagged
  WHERE is_homepage OR is_product OR is_cart OR is_checkout OR is_purchase
),
stage_dedup AS (
  SELECT
    session_key,
    event_timestamp,
    event_bundle_sequence_id,
    stage_name,
    LAG(stage_name) OVER (PARTITION BY session_key ORDER BY event_timestamp, event_bundle_sequence_id) AS prev_stage
  FROM stage_events
),
stage_paths AS (
  SELECT
    session_key,
    STRING_AGG(stage_name, ' -> ' ORDER BY event_timestamp, event_bundle_sequence_id) AS stage_journey
  FROM stage_dedup
  WHERE prev_stage IS NULL OR stage_name != prev_stage
  GROUP BY session_key
),
stage_journey_agg AS (
  SELECT
    COALESCE(sp.stage_journey, '(Other Non-Funnel Pages / No Mapped Stage)') AS stage_journey,
    COUNT(*) AS strict_sessions
  FROM s1 s
  LEFT JOIN stage_paths sp USING (session_key)
  GROUP BY 1
),
top_stage_journeys AS (
  SELECT
    'top_stage_journey' AS record_type,
    ROW_NUMBER() OVER (ORDER BY strict_sessions DESC, stage_journey ASC) AS stage_or_rank,
    stage_journey AS stage_or_journey_label,
    strict_sessions,
    CAST(NULL AS INT64) AS any_order_sessions
  FROM stage_journey_agg
  ORDER BY strict_sessions DESC, stage_journey ASC
  LIMIT 25
),
pv_dedup AS (
  SELECT
    session_key,
    event_timestamp,
    event_bundle_sequence_id,
    page_path,
    LAG(page_path) OVER (PARTITION BY session_key ORDER BY event_timestamp, event_bundle_sequence_id) AS prev_path
  FROM flagged
  WHERE event_name = 'page_view'
),
pv_steps AS (
  SELECT
    session_key,
    page_path,
    ROW_NUMBER() OVER (PARTITION BY session_key ORDER BY event_timestamp, event_bundle_sequence_id) AS step_num
  FROM pv_dedup
  WHERE prev_path IS NULL OR page_path != prev_path
),
page_paths_seq AS (
  SELECT
    session_key,
    CONCAT(
      STRING_AGG(IF(step_num <= 5, page_path, NULL), ' -> ' ORDER BY step_num),
      IF(MAX(step_num) > 5, ' -> ...', '')
    ) AS page_journey
  FROM pv_steps
  GROUP BY session_key
),
page_journey_agg AS (
  SELECT
    page_journey,
    COUNT(*) AS strict_sessions
  FROM page_paths_seq
  GROUP BY 1
),
top_page_journeys AS (
  SELECT
    'top_page_journey' AS record_type,
    ROW_NUMBER() OVER (ORDER BY strict_sessions DESC, page_journey ASC) AS stage_or_rank,
    page_journey AS stage_or_journey_label,
    strict_sessions,
    CAST(NULL AS INT64) AS any_order_sessions
  FROM page_journey_agg
  ORDER BY strict_sessions DESC, page_journey ASC
  LIMIT 25
),
all_rows AS (
  SELECT * FROM combined_funnel
  UNION ALL
  SELECT * FROM event_funnel
  UNION ALL
  SELECT * FROM top_stage_journeys
  UNION ALL
  SELECT * FROM top_page_journeys
)
SELECT
  a.record_type,
  a.stage_or_rank,
  a.stage_or_journey_label,
  a.strict_sessions,
  a.any_order_sessions,
  t.total_sessions,
  ROUND(SAFE_DIVIDE(a.strict_sessions, t.total_sessions) * 100.0, 4) AS pct_of_total_sessions
FROM all_rows a
CROSS JOIN totals t
ORDER BY
  CASE a.record_type
    WHEN 'combined_funnel' THEN 1
    WHEN 'event_only_funnel' THEN 2
    WHEN 'top_stage_journey' THEN 3
    WHEN 'top_page_journey' THEN 4
  END,
  a.stage_or_rank;
