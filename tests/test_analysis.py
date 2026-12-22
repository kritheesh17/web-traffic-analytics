"""Automated validation suite for Google Merchandise Store Web Traffic Analytics (Nov 2020)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from src.analysis import (
    EXPECTED_DEVICES,
    ProjectPaths,
    build_device_comparison_summary,
    build_kpi_summary,
    build_top_pages_summary,
    build_traffic_sources_summary,
    build_visitor_journey_summary,
    load_processed_datasets,
    validate_datasets,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PATHS = ProjectPaths.from_root(PROJECT_ROOT)


@pytest.fixture(scope="module")
def datasets():
    return load_processed_datasets(PATHS.processed_dir)


def test_reporting_period_is_exact_november_2020(datasets):
    k = datasets.monthly_kpis.iloc[0]
    assert str(k["reporting_start_date"]) == "2020-11-01"
    assert str(k["reporting_end_date"]) == "2020-11-30"
    assert str(k["min_event_date"]) == "20201101"
    assert str(k["max_event_date"]) == "20201130"
    assert int(k["distinct_event_dates"]) == 30


def test_data_quality_checks_and_distinct_identifiers(datasets):
    k = datasets.monthly_kpis.iloc[0]
    assert int(k["missing_user_pseudo_id"]) == 0
    assert int(k["missing_ga_session_id"]) == 0
    assert int(k["invalid_timestamps"]) == 0
    assert int(k["missing_page_location_on_pv"]) == 0
    assert int(k["unexpected_device_category"]) == 0
    assert int(k["same_ts_event_page_duplicates"]) == 0
    assert int(k["total_events"]) == 1472712
    assert int(k["total_users"]) == 79421
    assert int(k["new_users_nov"]) + int(k["returning_only_users_nov"]) == int(k["total_users"])
    assert int(k["total_sessions"]) == 108401
    assert int(k["new_user_sessions"]) + int(k["returning_user_sessions"]) == int(k["total_sessions"])


def test_page_views_and_engagement_bounce_reconciliation(datasets):
    k = datasets.monthly_kpis.iloc[0]
    total_sessions = int(k["total_sessions"])
    engaged = int(k["engaged_sessions"])
    bounced = int(k["bounced_sessions"])
    assert engaged + bounced == total_sessions

    eng_rate = engaged / total_sessions * 100.0
    bounce_rate = 100.0 - eng_rate
    assert abs(float(k["engagement_rate_pct"]) - eng_rate) < 1e-3
    assert abs(float(k["bounce_rate_pct"]) - bounce_rate) < 1e-3
    assert abs(float(k["engagement_rate_pct"]) + float(k["bounce_rate_pct"]) - 100.0) < 1e-6

    avg_msec = int(k["total_engagement_time_msec"]) / total_sessions
    assert abs(float(k["avg_engagement_time_sec"]) - (avg_msec / 1000.0)) < 0.02
    assert abs(float(k["avg_engagement_time_min"]) - (avg_msec / 60000.0)) < 1e-3

    # Distinct session-based purchase conversion vs raw purchase event count
    assert int(k["purchase_sessions"]) == 1617
    assert int(k["total_purchase_events"]) == 2054
    assert int(k["purchase_sessions"]) <= int(k["total_purchase_events"])


def test_top_five_pages_sorted_and_reconciled(datasets):
    k = datasets.monthly_kpis.iloc[0]
    top5 = build_top_pages_summary(datasets, top_n=5)
    assert len(top5) == 5
    assert top5["page_rank"].tolist() == [1, 2, 3, 4, 5]
    assert top5["page_views"].is_monotonic_decreasing
    assert int(top5["total_site_page_views"].iloc[0]) == int(k["total_page_views"]) == 453904
    assert (top5["unique_visitors"] <= top5["sessions_with_page"]).all()
    assert (top5["sessions_with_page"] <= top5["page_views"]).all()
    calc_pct = (top5["page_views"] / top5["total_site_page_views"] * 100.0).round(4)
    assert (calc_pct - top5["pct_of_total_page_views"]).abs().max() <= 1e-4


def test_traffic_sources_sorted_and_scope_totals_match(datasets):
    k = datasets.monthly_kpis.iloc[0]
    total_sessions = int(k["total_sessions"])

    for scope in ("session_event_params", "first_user_traffic_source"):
        grp = datasets.traffic_sources[datasets.traffic_sources["attribution_scope"] == scope]
        assert grp["sessions"].is_monotonic_decreasing
        assert int(grp["sessions"].sum()) == total_sessions
        assert int(grp["engaged_sessions"].sum()) == int(k["engaged_sessions"])
        assert int(grp["bounced_sessions"].sum()) == int(k["bounced_sessions"])
        assert ((grp["engagement_rate_pct"] + grp["bounce_rate_pct"] - 100.0).abs() <= 1e-3).all()

    top3 = build_traffic_sources_summary(datasets, top_n=3)
    assert len(top3) == 6
    assert set(top3["attribution_scope"]) == {"session_event_params", "first_user_traffic_source"}


def test_visitor_journey_chronological_and_dropoffs(datasets):
    k = datasets.monthly_kpis.iloc[0]
    vj = build_visitor_journey_summary(datasets)

    for funnel_type in ("combined_funnel", "event_only_funnel"):
        sub = vj[vj["record_type"] == funnel_type].sort_values("stage_or_rank").reset_index(drop=True)
        assert len(sub) == 5
        assert sub["strict_sessions"].is_monotonic_decreasing
        assert (sub["strict_sessions"] <= sub["any_order_sessions"]).all()
        assert (sub["non_strict_sequence_sessions"] == sub["any_order_sessions"] - sub["strict_sessions"]).all()

        for idx in range(1, len(sub)):
            prev_n = int(sub.loc[idx - 1, "strict_sessions"])
            curr_n = int(sub.loc[idx, "strict_sessions"])
            assert int(sub.loc[idx, "previous_stage_sessions"]) == prev_n
            assert int(sub.loc[idx, "step_dropoff_sessions"]) == prev_n - curr_n
            expected_conv = round(curr_n / prev_n * 100.0, 4)
            expected_drop = round(100.0 - expected_conv, 4)
            assert abs(float(sub.loc[idx, "step_conversion_rate_pct"]) - expected_conv) <= 1e-3
            assert abs(float(sub.loc[idx, "step_dropoff_rate_pct"]) - expected_drop) <= 1e-3
            assert abs(
                float(sub.loc[idx, "step_conversion_rate_pct"]) + float(sub.loc[idx, "step_dropoff_rate_pct"]) - 100.0
            ) <= 1e-3

    # Event-only purchase any-order sessions reconcile identically to monthly KPI purchase_sessions
    ev_purchase = vj[(vj["record_type"] == "event_only_funnel") & (vj["stage_or_rank"] == 5)].iloc[0]
    assert int(ev_purchase["any_order_sessions"]) == int(k["purchase_sessions"])


def test_device_groups_mutually_exclusive_and_reconciled(datasets):
    k = datasets.monthly_kpis.iloc[0]
    dc = build_device_comparison_summary(datasets)
    assert set(dc["device_category"]) == set(EXPECTED_DEVICES)
    assert len(dc) == 3
    assert (dc["multi_device_sessions_count"] == 0).all()
    assert int(dc["sessions"].sum()) == int(k["total_sessions"])
    assert int(dc["page_views"].sum()) == int(k["total_page_views"])
    assert int(dc["total_engagement_time_msec"].sum()) == int(k["total_engagement_time_msec"])
    assert int(dc["engaged_sessions"].sum()) == int(k["engaged_sessions"])
    assert int(dc["bounced_sessions"].sum()) == int(k["bounced_sessions"])
    assert int(dc["purchase_sessions"].sum()) == int(k["purchase_sessions"])
    assert int(dc["purchase_events"].sum()) == int(k["total_purchase_events"])

    mob = dc[dc["device_category"] == "mobile"].iloc[0]
    desk = dc[dc["device_category"] == "desktop"].iloc[0]
    assert abs(float(mob["diff_vs_desktop_eng_rate_pp"]) - (float(mob["engagement_rate_pct"]) - float(desk["engagement_rate_pct"]))) < 1e-3
    assert abs(float(mob["diff_vs_desktop_conv_rate_pp"]) - (float(mob["purchase_conversion_rate_pct"]) - float(desk["purchase_conversion_rate_pct"]))) < 1e-3


def test_validate_datasets_rejects_corrupted_inputs(datasets):
    bad = load_processed_datasets(PATHS.processed_dir)
    bad.monthly_kpis.loc[0, "reporting_start_date"] = "2020-10-01"
    with pytest.raises(ValueError, match="2020-11-01"):
        validate_datasets(bad)

    bad_funnel = load_processed_datasets(PATHS.processed_dir)
    mask = (bad_funnel.visitor_journey["record_type"] == "combined_funnel") & (
        bad_funnel.visitor_journey["stage_or_rank"] == 5
    )
    bad_funnel.visitor_journey.loc[mask, "strict_sessions"] = 999999
    with pytest.raises(ValueError, match="increase"):
        validate_datasets(bad_funnel)


def test_output_reports_charts_and_notebook_exist():
    expected_csvs = [
        PATHS.reports_dir / "website_kpis.csv",
        PATHS.reports_dir / "top_pages.csv",
        PATHS.reports_dir / "traffic_sources.csv",
        PATHS.reports_dir / "visitor_journey.csv",
        PATHS.reports_dir / "device_comparison.csv",
    ]
    expected_charts = [
        PATHS.charts_dir / "01_monthly_kpi_overview.png",
        PATHS.charts_dir / "02_top_five_pages.png",
        PATHS.charts_dir / "03_top_three_traffic_sources.png",
        PATHS.charts_dir / "04_visitor_journey_funnel.png",
        PATHS.charts_dir / "05_mobile_vs_desktop_comparison.png",
    ]
    for p in expected_csvs + expected_charts:
        assert p.exists(), f"Missing generated artifact: {p}"
        assert p.stat().st_size > 0, f"Empty artifact: {p}"

    docx_path = PATHS.reports_dir / "Website_Traffic_Analytics_Google_Merchandise_Store.docx"
    assert docx_path.exists() and docx_path.stat().st_size > 0, f"Missing DOCX report: {docx_path}"

    nb_path = PROJECT_ROOT / "notebooks" / "web_traffic_analysis.ipynb"
    assert nb_path.exists()
    nb_json = json.loads(nb_path.read_text(encoding="utf-8"))
    code_cells = [c for c in nb_json["cells"] if c["cell_type"] == "code"]
    assert len(code_cells) > 0
    assert all(len(c.get("outputs", [])) > 0 for c in code_cells), "Notebook has unexecuted code cells"
    for c in code_cells:
        for out in c["outputs"]:
            assert out.get("output_type") != "error", f"Notebook execution error: {out}"
