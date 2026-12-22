"""Reproducible Web Traffic Analytics pipeline for Google Merchandise Store (GA4 Nov 2020)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import numpy as np
import pandas as pd
import seaborn as sns

REPORTING_START = "2020-11-01"
REPORTING_END = "2020-11-30"
DATASET_ID = "bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*"
EXPECTED_DEVICES = ("desktop", "mobile", "tablet")

PALETTE = {
    "navy": "#1B365D",
    "blue": "#2B6CB0",
    "teal": "#0D9488",
    "amber": "#D97706",
    "coral": "#C53030",
    "slate": "#64748B",
    "light_bg": "#F8FAFC",
    "border": "#CBD5E1",
}


@dataclass(frozen=True)
class ProjectPaths:
    """Filesystem layout for the analytics pipeline."""

    root: Path
    processed_dir: Path
    sql_dir: Path
    reports_dir: Path
    charts_dir: Path

    @classmethod
    def from_root(cls, root: Path | str | None = None) -> "ProjectPaths":
        base = Path(root) if root is not None else Path(__file__).resolve().parent.parent
        return cls(
            root=base,
            processed_dir=base / "data" / "processed",
            sql_dir=base / "sql",
            reports_dir=base / "reports",
            charts_dir=base / "reports" / "charts",
        )


@dataclass
class ProcessedDatasets:
    """Validated BigQuery-exported analytical datasets."""

    monthly_kpis: pd.DataFrame
    top_pages: pd.DataFrame
    traffic_sources: pd.DataFrame
    visitor_journey: pd.DataFrame
    device_comparison: pd.DataFrame


def configure_plot_style() -> None:
    """Apply consistent business-report Matplotlib/Seaborn styling."""
    sns.set_theme(style="whitegrid", context="notebook")
    plt.rcParams.update(
        {
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "axes.edgecolor": PALETTE["border"],
            "axes.linewidth": 0.9,
            "grid.color": "#E2E8F0",
            "grid.linestyle": "--",
            "grid.alpha": 0.7,
            "font.family": "DejaVu Sans",
            "axes.titlesize": 13,
            "axes.titleweight": "bold",
            "axes.labelsize": 10.5,
            "xtick.labelsize": 9.5,
            "ytick.labelsize": 9.5,
        }
    )


def run_bigquery_exports(project_id: str, paths: ProjectPaths) -> None:
    """Optional BigQuery SDK runner when ADC credentials and GCP project_id are available."""
    from google.cloud import bigquery  # Imported lazily so offline CSV mode has no auth requirement.

    client = bigquery.Client(project=project_id)
    paths.processed_dir.mkdir(parents=True, exist_ok=True)
    sql_to_csv = [
        ("01_monthly_kpis.sql", "01_monthly_kpis.csv"),
        ("02_top_pages.sql", "02_top_pages.csv"),
        ("03_traffic_sources.sql", "03_traffic_sources.csv"),
        ("04_visitor_journey.sql", "04_visitor_journey.csv"),
        ("05_device_comparison.sql", "05_device_comparison.csv"),
    ]
    for sql_name, csv_name in sql_to_csv:
        query = (paths.sql_dir / sql_name).read_text(encoding="utf-8")
        df = client.query(query).to_dataframe()
        df.to_csv(paths.processed_dir / csv_name, index=False)


def load_processed_datasets(processed_dir: Path | str) -> ProcessedDatasets:
    """Load the five validated BigQuery CSV exports from data/processed/."""
    pdir = Path(processed_dir)
    return ProcessedDatasets(
        monthly_kpis=pd.read_csv(pdir / "01_monthly_kpis.csv"),
        top_pages=pd.read_csv(pdir / "02_top_pages.csv"),
        traffic_sources=pd.read_csv(pdir / "03_traffic_sources.csv"),
        visitor_journey=pd.read_csv(pdir / "04_visitor_journey.csv"),
        device_comparison=pd.read_csv(pdir / "05_device_comparison.csv"),
    )


def validate_datasets(data: ProcessedDatasets) -> dict[str, Any]:
    """Validate date bounds, metric reconciliation, funnel ordering, and device exclusivity."""
    if len(data.monthly_kpis) != 1:
        raise ValueError(f"Expected 1 row in 01_monthly_kpis.csv, got {len(data.monthly_kpis)}")

    k = data.monthly_kpis.iloc[0]
    if str(k["reporting_start_date"]) != REPORTING_START or str(k["reporting_end_date"]) != REPORTING_END:
        raise ValueError("Reporting window must be exactly 2020-11-01 to 2020-11-30.")
    if str(k["min_event_date"]) != "20201101" or str(k["max_event_date"]) != "20201130":
        raise ValueError("Event date bounds must span 20201101 through 20201130.")
    if int(k["distinct_event_dates"]) != 30:
        raise ValueError(f"Expected 30 distinct daily dates, got {k['distinct_event_dates']}")

    total_sessions = int(k["total_sessions"])
    total_users = int(k["total_users"])
    total_page_views = int(k["total_page_views"])
    engaged_sessions = int(k["engaged_sessions"])
    bounced_sessions = int(k["bounced_sessions"])

    if engaged_sessions + bounced_sessions != total_sessions:
        raise ValueError("Engaged + bounced sessions do not equal total sessions.")
    if int(k["new_user_sessions"]) + int(k["returning_user_sessions"]) != total_sessions:
        raise ValueError("New + returning sessions do not equal total sessions.")
    if int(k["new_users_nov"]) + int(k["returning_only_users_nov"]) != total_users:
        raise ValueError("New + returning-only users do not equal total users.")
    if abs((float(k["engagement_rate_pct"]) + float(k["bounce_rate_pct"])) - 100.0) > 1e-3:
        raise ValueError("Engagement rate + bounce rate must equal 100%.")

    tp = data.top_pages
    if not tp["page_views"].is_monotonic_decreasing:
        raise ValueError("02_top_pages.csv must be sorted descending by page_views.")
    if int(tp["total_site_page_views"].iloc[0]) != total_page_views:
        raise ValueError("Top pages denominator does not match total_page_views.")

    ts = data.traffic_sources
    for scope, grp in ts.groupby("attribution_scope"):
        if not grp["sessions"].is_monotonic_decreasing:
            raise ValueError(f"Traffic sources in scope '{scope}' are not sorted descending by sessions.")
        if int(grp["sessions"].sum()) != total_sessions:
            raise ValueError(f"Traffic source sessions in scope '{scope}' do not sum to total_sessions.")
        if not ((grp["engagement_rate_pct"] + grp["bounce_rate_pct"] - 100.0).abs() <= 1e-3).all():
            raise ValueError(f"Traffic source engagement + bounce rates deviate from 100% in '{scope}'.")

    vj = data.visitor_journey
    for funnel_type in ("combined_funnel", "event_only_funnel"):
        sub = vj[vj["record_type"] == funnel_type].sort_values("stage_or_rank")
        if not sub["strict_sessions"].is_monotonic_decreasing:
            raise ValueError(f"Funnel '{funnel_type}' counts increase across sequential stages.")

    dc = data.device_comparison
    if set(dc["device_category"]) != set(EXPECTED_DEVICES):
        raise ValueError(f"Unexpected device categories: {dc['device_category'].tolist()}")
    if (dc["multi_device_sessions_count"] != 0).any():
        raise ValueError("Device categories must be mutually exclusive per session.")
    if int(dc["sessions"].sum()) != total_sessions:
        raise ValueError("Device session sum does not equal total_sessions.")
    if int(dc["page_views"].sum()) != total_page_views:
        raise ValueError("Device page_views sum does not equal total_page_views.")
    if int(dc["purchase_sessions"].sum()) != int(k["purchase_sessions"]):
        raise ValueError("Device purchase_sessions sum does not match KPI purchase_sessions.")
    if int(dc["purchase_events"].sum()) != int(k["total_purchase_events"]):
        raise ValueError("Device purchase_events sum does not match KPI total_purchase_events.")

    return {
        "reporting_start_date": REPORTING_START,
        "reporting_end_date": REPORTING_END,
        "total_users": total_users,
        "total_sessions": total_sessions,
        "total_page_views": total_page_views,
        "engagement_rate_pct": float(k["engagement_rate_pct"]),
        "bounce_rate_pct": float(k["bounce_rate_pct"]),
    }


def build_kpi_summary(data: ProcessedDatasets) -> pd.DataFrame:
    """Create a clean business KPI summary table with exact units and reporting period."""
    k = data.monthly_kpis.iloc[0]
    total_users = int(k["total_users"])
    total_sessions = int(k["total_sessions"])
    total_pv = int(k["total_page_views"])
    total_eng_ms = int(k["total_engagement_time_msec"])
    avg_eng_ms = total_eng_ms / total_sessions
    engaged_sessions = int(k["engaged_sessions"])
    bounced_sessions = int(k["bounced_sessions"])
    eng_rate = engaged_sessions / total_sessions * 100.0
    bounce_rate = 100.0 - eng_rate
    pages_per_sess = total_pv / total_sessions
    sess_per_user = total_sessions / total_users
    purch_sessions = int(k["purchase_sessions"])
    purch_events = int(k["total_purchase_events"])
    purch_conv = purch_sessions / total_sessions * 100.0

    rows = [
        ("Reporting Period", f"{REPORTING_START} to {REPORTING_END}", "30 days", "All 30 daily GA4 tables verified"),
        ("Total Events", f"{int(k['total_events']):,}", "events", "0 missing user_pseudo_id or ga_session_id"),
        ("Total Users", f"{total_users:,}", "distinct users", "Distinct user_pseudo_id"),
        ("New Users (Nov 2020)", f"{int(k['new_users_nov']):,}", "distinct users", f"{int(k['new_users_nov']) / total_users * 100:.2f}% of users (min ga_session_number = 1)"),
        ("Returning-Only Users (Nov 2020)", f"{int(k['returning_only_users_nov']):,}", "distinct users", f"{int(k['returning_only_users_nov']) / total_users * 100:.2f}% of users (all sessions > 1)"),
        ("Total Sessions", f"{total_sessions:,}", "distinct sessions", "Distinct (user_pseudo_id, ga_session_id)"),
        ("New-User Sessions", f"{int(k['new_user_sessions']):,}", "sessions", f"{int(k['new_user_sessions']) / total_sessions * 100:.2f}% of sessions"),
        ("Returning-User Sessions", f"{int(k['returning_user_sessions']):,}", "sessions", f"{int(k['returning_user_sessions']) / total_sessions * 100:.2f}% of sessions"),
        ("Total Page Views", f"{total_pv:,}", "page_view events", "Count of event_name = 'page_view'"),
        ("Total Engagement Time", f"{total_eng_ms:,}", "milliseconds", f"{total_eng_ms / 3_600_000:,.2f} hours"),
        ("Average Engagement Time (sec)", f"{avg_eng_ms / 1000.0:.2f}", "seconds / session", f"{avg_eng_ms:,.2f} ms / session"),
        ("Average Engagement Time (min)", f"{avg_eng_ms / 60000.0:.4f}", "minutes / session", "Total engagement_time_msec / total_sessions"),
        ("Engaged Sessions", f"{engaged_sessions:,}", "sessions", "GA4 session_engaged = 1 (coalesced string/int)"),
        ("Bounced Sessions", f"{bounced_sessions:,}", "sessions", "Total sessions - Engaged sessions"),
        ("Engagement Rate", f"{eng_rate:.2f}%", "percent", f"{eng_rate:.4f}% exact"),
        ("Bounce Rate", f"{bounce_rate:.2f}%", "percent", f"100% - Engagement Rate ({bounce_rate:.4f}% exact)"),
        ("Pages per Session", f"{pages_per_sess:.2f}", "pages / session", f"{pages_per_sess:.4f} exact"),
        ("Average Sessions per User", f"{sess_per_user:.2f}", "sessions / user", f"{sess_per_user:.4f} exact"),
        ("Sessions with Purchase", f"{purch_sessions:,}", "sessions", "Distinct sessions with >= 1 purchase event"),
        ("Total Purchase Events", f"{purch_events:,}", "purchase events", "Event count (distinct from session count)"),
        ("Session Purchase Conversion Rate", f"{purch_conv:.2f}%", "percent", f"{purch_sessions:,} / {total_sessions:,} ({purch_conv:.4f}% exact)"),
    ]
    return pd.DataFrame(rows, columns=["metric", "value", "unit", "notes"])


def build_top_pages_summary(data: ProcessedDatasets, top_n: int = 5) -> pd.DataFrame:
    """Extract the top N most viewed clean page paths with exact site denominator percentages."""
    df = data.top_pages.sort_values(
        by=["page_views", "unique_visitors", "page_path"],
        ascending=[False, False, True],
    ).head(top_n).copy()
    df["pct_of_total_page_views"] = (df["page_views"] / df["total_site_page_views"] * 100.0).round(4)
    return df[
        [
            "page_rank",
            "page_path",
            "page_views",
            "unique_visitors",
            "sessions_with_page",
            "raw_url_variants",
            "total_site_page_views",
            "pct_of_total_page_views",
        ]
    ].reset_index(drop=True)


def build_traffic_sources_summary(data: ProcessedDatasets, top_n: int = 3) -> pd.DataFrame:
    """Return top N sources per attribution scope, explicitly separating session vs first-user attribution."""
    ts = data.traffic_sources.copy()
    parts = []
    for scope in ("session_event_params", "first_user_traffic_source"):
        sub = (
            ts[ts["attribution_scope"] == scope]
            .sort_values(by=["sessions", "users", "source", "medium"], ascending=[False, False, True, True])
            .head(top_n)
            .copy()
        )
        sub["source_label"] = sub["source"] + " / " + sub["medium"]
        parts.append(sub)
    return pd.concat(parts, ignore_index=True)


def compute_funnel_metrics(df_funnel: pd.DataFrame) -> pd.DataFrame:
    """Compute step conversion rates, drop-off counts, and drop-off rates from strict sequential counts."""
    sub = df_funnel.sort_values("stage_or_rank").copy().reset_index(drop=True)
    strict = sub["strict_sessions"].astype(int).to_numpy()
    any_ord = sub["any_order_sessions"].astype(int).to_numpy()
    stage1 = strict[0]

    prev_sessions = np.roll(strict, 1)
    prev_sessions[0] = strict[0]

    step_conv = np.where(np.arange(len(strict)) == 0, 100.0, strict / prev_sessions * 100.0)
    step_drop_sessions = np.where(np.arange(len(strict)) == 0, 0, prev_sessions - strict)
    step_drop_pct = np.where(np.arange(len(strict)) == 0, 0.0, 100.0 - step_conv)

    sub["previous_stage_sessions"] = prev_sessions
    sub["step_conversion_rate_pct"] = np.round(step_conv, 4)
    sub["step_dropoff_sessions"] = step_drop_sessions
    sub["step_dropoff_rate_pct"] = np.round(step_drop_pct, 4)
    sub["overall_completion_from_stage1_pct"] = np.round(strict / stage1 * 100.0, 4)
    sub["non_strict_sequence_sessions"] = any_ord - strict
    return sub


def build_visitor_journey_summary(data: ProcessedDatasets) -> pd.DataFrame:
    """Compute funnel metrics for both combined and event-only funnels."""
    vj = data.visitor_journey
    combined = compute_funnel_metrics(vj[vj["record_type"] == "combined_funnel"])
    event_only = compute_funnel_metrics(vj[vj["record_type"] == "event_only_funnel"])
    return pd.concat([combined, event_only], ignore_index=True)


def build_device_comparison_summary(data: ProcessedDatasets) -> pd.DataFrame:
    """Format device metrics (keeping tablet separate) and compute Mobile minus Desktop deltas."""
    dc = data.device_comparison.copy()
    total_sessions = int(dc["sessions"].sum())
    dc["session_share_pct"] = (dc["sessions"] / total_sessions * 100.0).round(4)

    desktop = dc[dc["device_category"] == "desktop"].iloc[0]
    mobile = dc[dc["device_category"] == "mobile"].iloc[0]

    dc["diff_vs_desktop_eng_rate_pp"] = (dc["engagement_rate_pct"] - float(desktop["engagement_rate_pct"])).round(4)
    dc["diff_vs_desktop_bounce_rate_pp"] = (dc["bounce_rate_pct"] - float(desktop["bounce_rate_pct"])).round(4)
    dc["diff_vs_desktop_conv_rate_pp"] = (
        dc["purchase_conversion_rate_pct"] - float(desktop["purchase_conversion_rate_pct"])
    ).round(4)
    dc["diff_vs_desktop_avg_eng_sec"] = (dc["avg_engagement_time_sec"] - float(desktop["avg_engagement_time_sec"])).round(2)
    dc["diff_vs_desktop_pages_per_sess"] = (dc["pages_per_session"] - float(desktop["pages_per_session"])).round(4)
    _ = mobile  # Referenced explicitly in chart & findings helpers.
    return dc


def _annotate_horizontal_bars(ax: plt.Axes, labels: list[str], x_offset_ratio: float = 0.015) -> None:
    """Add crisp value labels at the right end of horizontal bars."""
    x_max = ax.get_xlim()[1]
    offset = x_max * x_offset_ratio
    for patch, label in zip(ax.patches, labels):
        w = patch.get_width()
        y = patch.get_y() + patch.get_height() / 2.0
        ax.text(w + offset, y, label, va="center", ha="left", fontsize=9.2, fontweight="bold", color="#1E293B")


def plot_monthly_kpi_overview(data: ProcessedDatasets, out_path: Path) -> None:
    """Chart 1: Monthly Website KPI Overview (Scorecard + Session & User Breakdown)."""
    configure_plot_style()
    k = data.monthly_kpis.iloc[0]

    fig = plt.figure(figsize=(13.5, 7.2), dpi=300)
    gs = fig.add_gridspec(2, 2, height_ratios=[1.1, 1.35], hspace=0.35, wspace=0.22)
    fig.suptitle(
        "Google Merchandise Store — Monthly Website KPI Overview (Nov 1–30, 2020)",
        fontsize=15,
        fontweight="bold",
        color=PALETTE["navy"],
        y=0.98,
    )

    # Top panel: Clean KPI Scorecard cards
    ax_cards = fig.add_subplot(gs[0, :])
    ax_cards.axis("off")
    cards = [
        ("Total Users", f"{int(k['total_users']):,}", "Distinct user_pseudo_id", PALETTE["navy"]),
        ("Total Sessions", f"{int(k['total_sessions']):,}", f"{float(k['avg_sessions_per_user']):.2f} sessions / user", PALETTE["blue"]),
        ("Total Page Views", f"{int(k['total_page_views']):,}", f"{float(k['pages_per_session']):.2f} pages / session", PALETTE["teal"]),
        ("Avg Engagement Time", f"{float(k['avg_engagement_time_sec']):.1f} s", f"{float(k['avg_engagement_time_min']):.2f} min / session", PALETTE["amber"]),
        ("Engagement Rate", f"{float(k['engagement_rate_pct']):.2f}%", f"Bounce Rate: {float(k['bounce_rate_pct']):.2f}%", PALETTE["teal"]),
        ("Purchase Conv. Rate", f"{float(k['session_purchase_conversion_rate_pct']):.2f}%", f"{int(k['purchase_sessions']):,} sess ({int(k['total_purchase_events']):,} events)", PALETTE["coral"]),
    ]
    n_cards = len(cards)
    card_w = 1.0 / n_cards
    for idx, (title, main_val, sub, accent) in enumerate(cards):
        x0 = idx * card_w + 0.008
        w = card_w - 0.016
        rect = plt.Rectangle((x0, 0.08), w, 0.84, facecolor=PALETTE["light_bg"], edgecolor=PALETTE["border"], linewidth=1.2)
        top_bar = plt.Rectangle((x0, 0.84), w, 0.08, facecolor=accent, edgecolor=accent)
        ax_cards.add_patch(rect)
        ax_cards.add_patch(top_bar)
        ax_cards.text(x0 + w / 2, 0.68, title, ha="center", va="center", fontsize=8.8, fontweight="bold", color=PALETTE["slate"])
        ax_cards.text(x0 + w / 2, 0.44, main_val, ha="center", va="center", fontsize=15.5, fontweight="bold", color=PALETTE["navy"])
        ax_cards.text(x0 + w / 2, 0.21, sub, ha="center", va="center", fontsize=8.3, color="#475569")
    ax_cards.set_xlim(0, 1)
    ax_cards.set_ylim(0, 1)

    # Bottom-left: Session Composition (Engaged vs Bounced & New vs Returning)
    ax_left = fig.add_subplot(gs[1, 0])
    categories = ["Engaged\nSessions", "Bounced\nSessions", "New-User\nSessions", "Returning\nSessions"]
    values = [
        int(k["engaged_sessions"]),
        int(k["bounced_sessions"]),
        int(k["new_user_sessions"]),
        int(k["returning_user_sessions"]),
    ]
    colors = [PALETTE["teal"], PALETTE["coral"], PALETTE["blue"], PALETTE["amber"]]
    total_sess = int(k["total_sessions"])
    bars = ax_left.bar(categories, values, color=colors, width=0.58, edgecolor="#1E293B", linewidth=0.5)
    ax_left.set_title(f"Session Composition (Total = {int(k['total_sessions']):,} Sessions)", pad=10, color=PALETTE["navy"])
    ax_left.set_ylabel("Number of Distinct Sessions")
    ax_left.set_ylim(0, max(values) * 1.18)
    ax_left.yaxis.set_major_formatter(mtick.StrMethodFormatter("{x:,.0f}"))
    for bar, val in zip(bars, values):
        pct = val / total_sess * 100.0
        ax_left.text(
            bar.get_x() + bar.get_width() / 2,
            val + total_sess * 0.02,
            f"{val:,}\n({pct:.2f}%)",
            ha="center",
            va="bottom",
            fontsize=9,
            fontweight="bold",
            color="#1E293B",
        )
    sns.despine(ax=ax_left)

    # Bottom-right: User Acquisition Mix & Purchase Funnel Gap
    ax_right = fig.add_subplot(gs[1, 1])
    u_cats = ["New Users\n(Nov 2020)", "Returning-Only\nUsers (Nov 2020)", "Sessions w/\nPurchase", "Total Purchase\nEvents"]
    u_vals = [int(k["new_users_nov"]), int(k["returning_only_users_nov"]), int(k["purchase_sessions"]), int(k["total_purchase_events"])]
    u_colors = [PALETTE["blue"], PALETTE["slate"], PALETTE["teal"], PALETTE["navy"]]
    bars_r = ax_right.bar(u_cats, u_vals, color=u_colors, width=0.58, edgecolor="#1E293B", linewidth=0.5)
    ax_right.set_title("User Mix & Purchase Sessions vs Event Count", pad=10, color=PALETTE["navy"])
    ax_right.set_ylabel("Count (Users / Sessions / Events)")
    ax_right.set_ylim(0, max(u_vals) * 1.18)
    ax_right.yaxis.set_major_formatter(mtick.StrMethodFormatter("{x:,.0f}"))
    total_u = int(k["total_users"])
    notes = [
        f"{u_vals[0]:,}\n({u_vals[0] / total_u * 100:.1f}% users)",
        f"{u_vals[1]:,}\n({u_vals[1] / total_u * 100:.1f}% users)",
        f"{u_vals[2]:,}\n({u_vals[2] / total_sess * 100:.2f}% sess)",
        f"{u_vals[3]:,}\n(events)",
    ]
    for bar, val, txt in zip(bars_r, u_vals, notes):
        ax_right.text(
            bar.get_x() + bar.get_width() / 2,
            val + max(u_vals) * 0.02,
            txt,
            ha="center",
            va="bottom",
            fontsize=8.8,
            fontweight="bold",
            color="#1E293B",
        )
    sns.despine(ax=ax_right)

    fig.text(
        0.01,
        0.01,
        f"Source: bigquery-public-data.ga4_obfuscated_sample_ecommerce (Nov 1–30, 2020, {int(k['distinct_event_dates'])} daily tables, {int(k['total_events']):,} events).",
        fontsize=8.5,
        color=PALETTE["slate"],
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_top_five_pages(top5: pd.DataFrame, out_path: Path) -> None:
    """Chart 2: Top Five Most Viewed Pages (Page Views, Unique Visitors, Share of Views)."""
    configure_plot_style()
    df = top5.sort_values("page_views", ascending=True).copy()
    labels_clean = [
        f"#{int(r['page_rank'])}  {r['page_path']}"
        for _, r in df.iterrows()
    ]

    fig, ax = plt.subplots(figsize=(11.5, 5.8), dpi=300)
    y = np.arange(len(df))
    h = 0.36

    bars_pv = ax.barh(y + h / 2, df["page_views"], height=h, color=PALETTE["navy"], label="Total Page Views")
    bars_uv = ax.barh(y - h / 2, df["unique_visitors"], height=h, color=PALETTE["teal"], label="Unique Visitors (Distinct Users)")

    ax.set_yticks(y)
    ax.set_yticklabels(labels_clean, fontsize=10, fontweight="bold")
    ax.set_xlabel("Count (Views / Distinct Users)")
    ax.set_title("Top Five Most Viewed Pages — Google Merchandise Store (Nov 1–30, 2020)", pad=14, color=PALETTE["navy"])
    ax.xaxis.set_major_formatter(mtick.StrMethodFormatter("{x:,.0f}"))
    ax.set_xlim(0, df["page_views"].max() * 1.35)
    ax.legend(loc="lower right", frameon=True)

    for bar, (_, row) in zip(bars_pv, df.iterrows()):
        ax.text(
            bar.get_width() + df["page_views"].max() * 0.014,
            bar.get_y() + bar.get_height() / 2,
            f"{int(row['page_views']):,} ({row['pct_of_total_page_views']:.2f}% of site views)",
            va="center",
            ha="left",
            fontsize=9,
            fontweight="bold",
            color=PALETTE["navy"],
        )
    for bar, (_, row) in zip(bars_uv, df.iterrows()):
        ax.text(
            bar.get_width() + df["page_views"].max() * 0.014,
            bar.get_y() + bar.get_height() / 2,
            f"{int(row['unique_visitors']):,} users | {int(row['sessions_with_page']):,} sessions",
            va="center",
            ha="left",
            fontsize=8.6,
            color="#0F766E",
        )

    sns.despine(ax=ax)
    fig.text(
        0.01,
        0.01,
        f"Note: URLs normalized (query/fragment stripped, host stripped, lowercased). Total denominator = {int(df['total_site_page_views'].iloc[0]):,} site page_view events.",
        fontsize=8.5,
        color=PALETTE["slate"],
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_top_three_traffic_sources(sources_top3: pd.DataFrame, out_path: Path) -> None:
    """Chart 3: Top Three Traffic Sources by Sessions (Session-Level vs First-User Attribution)."""
    configure_plot_style()
    fig, axes = plt.subplots(1, 2, figsize=(15.5, 6.0), dpi=300, sharex=True)
    fig.subplots_adjust(wspace=0.42)
    fig.suptitle(
        "Top Three Traffic Sources by Sessions — Attribution Scope Comparison (Nov 1–30, 2020)",
        fontsize=14.5,
        fontweight="bold",
        color=PALETTE["navy"],
        y=1.02,
    )

    configs = [
        ("session_event_params", "Session-Level Attribution (event_params.source / medium)", PALETTE["blue"]),
        ("first_user_traffic_source", "First-User Acquisition (traffic_source.source / medium)", PALETTE["teal"]),
    ]

    max_sessions = int(sources_top3["sessions"].max())
    for ax, (scope, subtitle, color) in zip(axes, configs):
        sub = sources_top3[sources_top3["attribution_scope"] == scope].sort_values("sessions", ascending=True).copy()
        labels = [f"#{int(r['source_rank'])} {r['source']}\n[medium: {r['medium']}]" for _, r in sub.iterrows()]
        ax.barh(labels, sub["sessions"], height=0.52, color=color, edgecolor="#1E293B", linewidth=0.5)
        ax.set_title(subtitle, fontsize=11.5, fontweight="bold", color=PALETTE["navy"], pad=10)
        ax.set_xlabel("Distinct Sessions")
        ax.set_xlim(0, max_sessions * 1.54)
        ax.xaxis.set_major_formatter(mtick.StrMethodFormatter("{x:,.0f}"))
        bar_labels = [
            f"{int(r['sessions']):,} ({r['pct_of_sessions']:.1f}%)\nEng: {r['engagement_rate_pct']:.1f}% | Bounce: {r['bounce_rate_pct']:.1f}%"
            for _, r in sub.iterrows()
        ]
        _annotate_horizontal_bars(ax, bar_labels, x_offset_ratio=0.015)
        sns.despine(ax=ax)

    fig.text(
        0.01,
        -0.02,
        "Note: collected_traffic_source & session_traffic_source_last_click do not exist in Nov 2020 GA4 schema. Self-referrals & '(not set)' reflect 2020 obfuscation/tagging limits.",
        fontsize=8.3,
        color=PALETTE["slate"],
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_visitor_journey_funnel(journey_summary: pd.DataFrame, data: ProcessedDatasets, out_path: Path) -> None:
    """Chart 4: Visitor Journey Funnel with Drop-off Counts, Percentages, and Top Stage Journeys."""
    configure_plot_style()
    comb = journey_summary[journey_summary["record_type"] == "combined_funnel"].sort_values("stage_or_rank")
    top_j = data.visitor_journey[data.visitor_journey["record_type"] == "top_stage_journey"].head(6).sort_values("strict_sessions", ascending=True)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(13.2, 9.2), dpi=300, gridspec_kw={"height_ratios": [1.2, 1.0]})
    fig.subplots_adjust(hspace=0.44)
    fig.suptitle(
        "Chronological Ecommerce Visitor Journey & Conversion Funnel (Nov 1–30, 2020)",
        fontsize=15,
        fontweight="bold",
        color=PALETTE["navy"],
        y=0.97,
    )

    # Panel A: Strict Chronological Funnel vs Any-Order Stage Reach
    stages = comb["stage_or_journey_label"].tolist()
    strict_vals = comb["strict_sessions"].astype(int).tolist()
    any_vals = comb["any_order_sessions"].astype(int).tolist()
    y_pos = np.arange(len(stages))[::-1]
    max_val = max(max(strict_vals), max(any_vals))

    ax1.barh(y_pos, any_vals, height=0.58, color="#CBD5E1", alpha=0.85, label="Any-Order Stage Reach (All Sessions Reaching Stage)")
    ax1.barh(y_pos, strict_vals, height=0.40, color=PALETTE["navy"], label="Strict Chronological Order (Homepage → Purchase)")

    ax1.set_yticks(y_pos)
    ax1.set_yticklabels(stages, fontsize=10.5, fontweight="bold")
    ax1.set_xlabel("Distinct Sessions")
    ax1.set_title(
        f"Strict Chronological Funnel & Step Drop-offs ({int(comb['total_sessions'].iloc[0]):,} Total Sessions)",
        fontsize=12,
        color=PALETTE["navy"],
        pad=26,
    )
    ax1.set_xlim(0, max_val * 1.50)
    ax1.xaxis.set_major_formatter(mtick.StrMethodFormatter("{x:,.0f}"))
    ax1.legend(loc="upper center", bbox_to_anchor=(0.5, 1.11), ncol=2, fontsize=9.2, frameon=True)

    for idx, (_, row) in enumerate(comb.iterrows()):
        yp = y_pos[idx]
        s_cnt = int(row["strict_sessions"])
        a_cnt = int(row["any_order_sessions"])
        if idx == 0:
            lbl = f"{s_cnt:,} ({row['pct_of_total_sessions']:.2f}% of all sessions)"
        else:
            lbl = (
                f"{s_cnt:,} strict  |  any-order: {a_cnt:,}   "
                f"[Step conv: {row['step_conversion_rate_pct']:.2f}%  |  Drop: -{int(row['step_dropoff_sessions']):,} (-{row['step_dropoff_rate_pct']:.2f}%)]"
            )
        ax1.text(max(s_cnt, a_cnt) + max_val * 0.015, yp, lbl, va="center", ha="left", fontsize=8.8, fontweight="bold", color="#1E293B")

    sns.despine(ax=ax1)

    # Panel B: Top 6 Most Common Collapsed Stage Journeys
    j_labels = [
        lbl.replace(" -> ", " → ").replace("(Other Non-Funnel Pages / No Mapped Stage)", "(Non-Funnel Pages Only)")
        for lbl in top_j["stage_or_journey_label"]
    ]
    ax2.barh(j_labels, top_j["strict_sessions"], height=0.56, color=PALETTE["amber"], edgecolor="#1E293B", linewidth=0.5)
    ax2.set_title("Top 6 Observed Chronological Stage Journeys", fontsize=12, color=PALETTE["navy"], pad=10)
    ax2.set_xlabel("Distinct Sessions")
    ax2.set_xlim(0, top_j["strict_sessions"].max() * 1.25)
    ax2.xaxis.set_major_formatter(mtick.StrMethodFormatter("{x:,.0f}"))
    j_texts = [f"{int(r['strict_sessions']):,} ({r['pct_of_total_sessions']:.2f}%)" for _, r in top_j.iterrows()]
    _annotate_horizontal_bars(ax2, j_texts, x_offset_ratio=0.015)
    sns.despine(ax=ax2)

    steps_after_1 = comb[comb["stage_or_rank"] > 1].copy()
    max_abs_row = steps_after_1.loc[steps_after_1["step_dropoff_sessions"].idxmax()]
    max_pct_row = steps_after_1.loc[steps_after_1["step_dropoff_rate_pct"].idxmax()]
    max_abs_prev = comb.loc[comb["stage_or_rank"] == max_abs_row["stage_or_rank"] - 1, "stage_or_journey_label"].iloc[0]
    max_pct_prev = comb.loc[comb["stage_or_rank"] == max_pct_row["stage_or_rank"] - 1, "stage_or_journey_label"].iloc[0]
    s1_cnt = int(comb.iloc[0]["strict_sessions"])
    s5_cnt = int(comb.iloc[-1]["strict_sessions"])
    fig.text(
        0.02,
        0.02,
        (
            f"Largest absolute loss: {max_abs_prev} → {max_abs_row['stage_or_journey_label']} (-{int(max_abs_row['step_dropoff_sessions']):,} sessions, {max_abs_row['step_dropoff_rate_pct']:.2f}% drop). "
            f"Highest step % drop-off: {max_pct_prev} → {max_pct_row['stage_or_journey_label']} ({max_pct_row['step_dropoff_rate_pct']:.2f}% drop, -{int(max_pct_row['step_dropoff_sessions']):,}). "
            f"Overall strict completion: {s5_cnt:,} / {s1_cnt:,} ({s5_cnt / s1_cnt * 100.0:.2f}%)."
        ),
        fontsize=8.6,
        color=PALETTE["slate"],
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def plot_device_comparison(device_summary: pd.DataFrame, out_path: Path) -> None:
    """Chart 5: Mobile vs Desktop Engagement Comparison (with Tablet Kept Separate)."""
    configure_plot_style()
    order = ["desktop", "mobile", "tablet"]
    df = device_summary.set_index("device_category").loc[order].reset_index()
    colors = [PALETTE["navy"], PALETTE["teal"], PALETTE["slate"]]
    labels = ["Desktop", "Mobile", "Tablet\n(Separate)"]

    fig, axes = plt.subplots(1, 4, figsize=(17.0, 5.6), dpi=300)
    fig.subplots_adjust(wspace=0.38)
    fig.suptitle(
        "Device Category Comparison — Desktop vs Mobile (Tablet Separate, Nov 1–30, 2020)",
        fontsize=15,
        fontweight="bold",
        color=PALETTE["navy"],
        y=1.03,
    )

    panels = [
        ("sessions", "Total Sessions & Share", "Sessions", lambda r: f"{int(r['sessions']):,}\n({r['session_share_pct']:.1f}%)"),
        ("engagement_rate_pct", "Engagement Rate (%)", "Engagement Rate (%)", lambda r: f"{r['engagement_rate_pct']:.2f}%\nB: {r['bounce_rate_pct']:.2f}%"),
        ("avg_engagement_time_sec", "Avg Engagement Time (s)", "Seconds / Session", lambda r: f"{r['avg_engagement_time_sec']:.2f}s\n{r['pages_per_session']:.2f} pg"),
        ("purchase_conversion_rate_pct", "Purchase Conv. (%)", "Purchase Conv. Rate (%)", lambda r: f"{r['purchase_conversion_rate_pct']:.2f}%\n({int(r['purchase_sessions']):,})"),
    ]

    for ax, (col, title, ylabel, fmt) in zip(axes, panels):
        vals = df[col].tolist()
        bars = ax.bar(labels, vals, color=colors, width=0.52, edgecolor="#1E293B", linewidth=0.5)
        ax.set_title(title, fontsize=11, color=PALETTE["navy"], pad=10)
        ax.set_ylabel(ylabel)
        ax.set_ylim(0, max(vals) * 1.28)
        if col == "sessions":
            ax.yaxis.set_major_formatter(mtick.StrMethodFormatter("{x:,.0f}"))
        for bar, (_, row) in zip(bars, df.iterrows()):
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                float(row[col]) + max(vals) * 0.025,
                fmt(row),
                ha="center",
                va="bottom",
                fontsize=8.2,
                fontweight="bold",
                color="#1E293B",
            )
        sns.despine(ax=ax)

    mob = df[df["device_category"] == "mobile"].iloc[0]
    desk = df[df["device_category"] == "desktop"].iloc[0]
    fig.text(
        0.01,
        -0.04,
        (
            f"Mobile − Desktop differences: Engagement Rate {mob['engagement_rate_pct'] - desk['engagement_rate_pct']:+.2f} pp | "
            f"Bounce Rate {mob['bounce_rate_pct'] - desk['bounce_rate_pct']:+.2f} pp | "
            f"Avg Engagement {mob['avg_engagement_time_sec'] - desk['avg_engagement_time_sec']:+.2f} s | "
            f"Purchase Conv. {mob['purchase_conversion_rate_pct'] - desk['purchase_conversion_rate_pct']:+.2f} pp."
        ),
        fontsize=8.5,
        color=PALETTE["slate"],
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def run_pipeline(root: Path | str | None = None) -> dict[str, pd.DataFrame]:
    """Execute validation, export summary CSVs, and generate all five PNG charts."""
    paths = ProjectPaths.from_root(root)
    datasets = load_processed_datasets(paths.processed_dir)
    validate_datasets(datasets)

    kpi_summary = build_kpi_summary(datasets)
    top_pages_summary = build_top_pages_summary(datasets, top_n=5)
    traffic_sources_summary = build_traffic_sources_summary(datasets, top_n=3)
    visitor_journey_summary = build_visitor_journey_summary(datasets)
    device_summary = build_device_comparison_summary(datasets)

    paths.reports_dir.mkdir(parents=True, exist_ok=True)
    paths.charts_dir.mkdir(parents=True, exist_ok=True)

    kpi_summary.to_csv(paths.reports_dir / "website_kpis.csv", index=False)
    top_pages_summary.to_csv(paths.reports_dir / "top_pages.csv", index=False)
    traffic_sources_summary.to_csv(paths.reports_dir / "traffic_sources.csv", index=False)
    visitor_journey_summary.to_csv(paths.reports_dir / "visitor_journey.csv", index=False)
    device_summary.to_csv(paths.reports_dir / "device_comparison.csv", index=False)

    plot_monthly_kpi_overview(datasets, paths.charts_dir / "01_monthly_kpi_overview.png")
    plot_top_five_pages(top_pages_summary, paths.charts_dir / "02_top_five_pages.png")
    plot_top_three_traffic_sources(traffic_sources_summary, paths.charts_dir / "03_top_three_traffic_sources.png")
    plot_visitor_journey_funnel(visitor_journey_summary, datasets, paths.charts_dir / "04_visitor_journey_funnel.png")
    plot_device_comparison(device_summary, paths.charts_dir / "05_mobile_vs_desktop_comparison.png")

    return {
        "website_kpis": kpi_summary,
        "top_pages": top_pages_summary,
        "traffic_sources": traffic_sources_summary,
        "visitor_journey": visitor_journey_summary,
        "device_comparison": device_summary,
    }


if __name__ == "__main__":
    results = run_pipeline()
    for name, df in results.items():
        print(f"Generated {name}: {df.shape}")
