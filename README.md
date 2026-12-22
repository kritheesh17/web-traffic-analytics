# Web Traffic Analytics — Google Merchandise Store (November 2020)

End-to-end website traffic, acquisition, chronological visitor journey, conversion funnel, and device performance analysis for the **Google Merchandise Store** covering **November 1–30, 2020** (`30` daily tables, `1,472,712` GA4 events).

## Dataset Source & Reporting Period

- **BigQuery Public Dataset:** `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
- **Official Documentation:** [Google Analytics BigQuery Sample Dataset](https://developers.google.com/analytics/bigquery/web-ecommerce-demo-dataset)
- **Reporting Period:** `2020-11-01` to `2020-11-30` (`events_20201101` through `events_20201130`, all `30` daily sharded tables verified, `1,123.6 MB`).
- **Obfuscation Disclosure:** This dataset is publicly obfuscated for privacy (`<Other>`, `(data deleted)`, masked click IDs). It must not be mixed or directly compared with the live Google Analytics demo property.

---

## Project Structure

```text
web-traffic-analytics/
├── data/
│   ├── raw/                     # Schema & table inspection exports (gitignored CSVs)
│   └── processed/               # Validated BigQuery aggregate CSV exports (tracked)
│       ├── 01_monthly_kpis.csv
│       ├── 02_top_pages.csv
│       ├── 03_traffic_sources.csv
│       ├── 04_visitor_journey.csv
│       └── 05_device_comparison.csv
├── sql/                         # Schema-verified BigQuery Standard SQL queries
│   ├── 01_monthly_kpis.sql
│   ├── 02_top_pages.sql
│   ├── 03_traffic_sources.sql
│   ├── 04_visitor_journey.sql
│   └── 05_device_comparison.sql
├── notebooks/
│   └── web_traffic_analysis.ipynb
├── reports/
│   ├── charts/
│   │   ├── 01_monthly_kpi_overview.png
│   │   ├── 02_top_five_pages.png
│   │   ├── 03_top_three_traffic_sources.png
│   │   ├── 04_visitor_journey_funnel.png
│   │   └── 05_mobile_vs_desktop_comparison.png
│   ├── website_kpis.csv
│   ├── top_pages.csv
│   ├── traffic_sources.csv
│   ├── visitor_journey.csv
│   ├── device_comparison.csv
│   └── Website_Traffic_Analytics_Google_Merchandise_Store.docx
├── src/
│   ├── __init__.py
│   ├── analysis.py
│   └── report_builder.py
├── tests/
│   └── test_analysis.py
├── requirements.txt
├── README.md
└── .gitignore
```

---

## Data Cleaning & Methodology

1. **Schema Verification First:** Inspection of `INFORMATION_SCHEMA.COLUMN_FIELD_PATHS` across all 30 tables confirmed `108` consistent field paths. Newer GA4 export columns `collected_traffic_source` and `session_traffic_source_last_click` **do not exist** in the November 2020 schema and are not referenced.
2. **Data Integrity Audit:** Across `1,472,712` events, audit checks confirmed `0` missing `user_pseudo_id`, `0` missing `ga_session_id`, `0` invalid timestamps (`<= 0`), `0` missing `page_location` values on `page_view`, `0` unexpected device categories outside `{'desktop', 'mobile', 'tablet'}`, and `0` same-timestamp/event/page duplicates.
3. **Session Identification & Engaged Flag:** Sessions are uniquely keyed by `(user_pseudo_id, ga_session_id)`. Because `session_engaged` appears across both `string_value` (`1,294,236` rows) and `int_value` (`88,966` rows), queries coalesce `SAFE_CAST(string_value AS INT64)` and `int_value` (`MAX = 1`).
4. **URL Normalization:** `page_location` strings have query/fragment parameters (`[?#].*$`) and scheme/hostname stripped, duplicate slashes collapsed, and paths lowercased to consolidate mixed-case URL variants.
5. **Attribution Separation:** Session-level attribution is derived from earliest non-null `event_params` (`source`, `medium`), kept strictly separate from user-level first-touch `traffic_source.{source, medium}`.
6. **Session Conversion vs. Event Counts:** Purchase conversion (`1,617 / 108,401 = 1.49%`) counts distinct sessions containing at least one `purchase` event, clearly distinguished from total `purchase` events (`2,054`).
7. **Chronological Funnel & Non-Strict Sequences:** Funnel progression enforces `event_timestamp > previous_stage_timestamp` within the same session, alongside `any_order_sessions` counts to distinguish strict single-session ordering from total stage reach (`37,261` sessions reached a Product Page without satisfying the strict chronological `Homepage → Product Page` sequence in the same session; this does not prove that they never visited the homepage, as some may have visited it later or followed a different navigation path).

### Purchase Metric & Funnel Definition Reconciliation (`1,617` vs. `1,056` vs. `1,715`)

Three distinct purchase counts appear in the outputs by design, and each measures a different analytical scope:

| Metric | Count | Exact Definition & Relationship |
| :--- | :---: | :--- |
| **Sessions with a `purchase` event** (`01_monthly_kpis.csv`, `event_only_funnel` any-order) | **1,617** | Distinct `(user_pseudo_id, ga_session_id)` sessions containing at least one `event_name = 'purchase'` event (`1.4917%` session conversion rate; `2,054` total `purchase` events occurred across these `1,617` sessions). |
| **Combined Purchase Stage — Any Order** (`combined_funnel` `any_order_sessions`) | **1,715** | Distinct sessions reaching `is_purchase`: `event_name = 'purchase'` **OR** a `page_view` on `/ordercompleted.html` or `/basket.html/order-confirmed`. The `+98` difference over `1,617` reflects sessions that recorded a confirmation page view without an accompanying `purchase` event. |
| **Combined Purchase Stage — Strict Sequence** (`combined_funnel` `strict_sessions`) | **1,056** | Subset of the `1,715` sessions that progressed strictly chronologically (`t1 < t2 < t3 < t4 < t5`) through all five stages `Homepage → Product Page → Cart → Checkout → Purchase` in the same session. The remaining `659` sessions reached the combined Purchase stage but did not satisfy the complete five-stage chronological sequence within the same session. The available data does not establish the exact reason for each session's missing sequence. *(In the pure-event funnel, `419` of `1,617` strictly followed `page_view → view_item → add_to_cart → begin_checkout → purchase`.)* |

---

## Key Analytical Findings (Nov 1–30, 2020)

| Metric | Verified Result |
| :--- | :--- |
| **Total Users** | **79,421** (`73,018` new; `6,403` returning-only) |
| **Total Sessions** | **108,401** (`73,038` new-user; `35,363` returning-user) |
| **Total Page Views** | **453,904** (`4.19` pages / session) |
| **Average Engagement Time** | **87.80 sec** (`1.4633` min / session; `9,517,078,465` ms total) |
| **Engagement Rate / Bounce Rate** | **84.28%** (`91,363` engaged) / **15.72%** (`17,038` bounced) |
| **Session Purchase Conversion** | **1.49%** (`1,617` purchase sessions; `2,054` purchase events) |
| **Top Viewed Page** | `/` (`87,100` views; `19.19%` of site views), followed by `/basket.html` (`29,010`) and `/store.html` (`21,696`) |
| **Top Traffic Source (Session)** | `google / organic` (`25,413` sessions; `90.47%` engagement); `#2 (not set in event_params)` (`23,195`); `#3 shop.googlemerchandisestore.com / referral` (`18,400`) |
| **Top Traffic Source (First-User)** | `google / organic` (`33,161` sessions; `88.88%` engagement); `#2 (direct) / (none)` (`25,050`); `#3 <Other> / <Other>` (`14,971`) |
| **Biggest Absolute Drop-off** | **Homepage → Product Page** (`-34,067` sessions; `59.73%` step drop-off) |
| **Highest Step % Drop-off** | **Product Page → Cart** (`72.09%` drop-off; `-16,560` sessions) |
| **Mobile vs. Desktop** | Mobile (`43,201` sess): `84.40%` eng., `91.82s`, `1.56%` conv. vs. Desktop (`62,820` sess): `84.16%` eng., `85.15s`, `1.45%` conv. *(Tablet `2,380` sess kept separate: `85.50%` eng., `84.45s`, `1.34%` conv.)* |

---

## Reproducibility

```powershell
# 1. Install dependencies
py -m pip install -r requirements.txt

# 2. (Optional) Re-export from BigQuery if ADC credentials & project ID are configured:
#    gcloud auth application-default login
#    Run SQL scripts in sql/ against bigquery-public-data.ga4_obfuscated_sample_ecommerce

# 3. Generate summary CSVs and 5 charts
py -m src.analysis

# 4. Generate DOCX assignment report
py -m src.report_builder

# 5. Execute Jupyter notebook end-to-end
py -m jupyter nbconvert --to notebook --execute --inplace notebooks/web_traffic_analysis.ipynb

# 6. Run automated validation suite
py -m pytest -v
```

---

## Limitations

- **Obfuscation & Data Masking:** Privacy masking replaces values with `<Other>` or `(data deleted)` and masks click IDs (`gclid`, `dclid`).
- **2020 Attribution Schema:** Missing `collected_traffic_source` / `session_traffic_source_last_click` requires `event_params` extraction, leaving `21.40%` of sessions without session-level source/medium and `16.97%` attributed to internal self-referrals (`shop.googlemerchandisestore.com`).
- **Holiday Seasonality:** November 2020 includes Black Friday / Cyber Monday and pandemic-era ecommerce shifts.
- **Observational Scope:** All insights reflect observed behavioral associations; controlled A/B experiments are required to measure causal lift from recommended site changes.

---

## Publishing the DOCX Report to Google Docs (Viewer-Only Access)

Because local Google Docs/Drive API authentication was not configured, the complete formatted report was generated locally at [reports/Website_Traffic_Analytics_Google_Merchandise_Store.docx](file:///E:/web-traffic-analytics/reports/Website_Traffic_Analytics_Google_Merchandise_Store.docx):

1. Open [Google Drive](https://drive.google.com) and click **New → File upload**, selecting `reports/Website_Traffic_Analytics_Google_Merchandise_Store.docx`.
2. Open the uploaded file in Google Docs and select **File → Save as Google Docs** (verify title: `Website Traffic Analytics – Google Merchandise Store`).
3. Click **Share** (top right) → under **General access**, set **Anyone with the link** and role **Viewer** (do not grant Editor access) → click **Copy link**.
