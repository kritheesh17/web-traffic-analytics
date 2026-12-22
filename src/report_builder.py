"""Generate a polished DOCX assignment report directly from validated analytics outputs."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

from src.analysis import (
    DATASET_ID,
    REPORTING_END,
    REPORTING_START,
    ProjectPaths,
    build_device_comparison_summary,
    build_kpi_summary,
    build_top_pages_summary,
    build_traffic_sources_summary,
    build_visitor_journey_summary,
    load_processed_datasets,
    validate_datasets,
)

NAVY = RGBColor(0x1B, 0x36, 0x5D)
BLUE = RGBColor(0x2B, 0x6C, 0xB0)
DARK_TEXT = RGBColor(0x1E, 0x29, 0x3B)
MUTED = RGBColor(0x47, 0x55, 0x69)


def _set_cell_shading(cell, hex_color: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _set_cell_margins(cell, top: int = 80, bottom: int = 80, left: int = 120, right: int = 120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _set_table_borders(table, border_color: str = "CBD5E1") -> None:
    tbl_pr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{border_color}"/>'
        f'<w:bottom w:val="single" w:sz="8" w:space="0" w:color="1B365D"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        f'<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        f"</w:tblBorders>"
    )
    tbl_pr.append(borders)


def _add_page_number_fields(run, field_name: str) -> None:
    fld1 = parse_xml(f'<w:fldChar {nsdecls("w")} w:fldCharType="begin"/>')
    instr = parse_xml(f'<w:instrText {nsdecls("w")} xml:space="preserve"> {field_name} </w:instrText>')
    fld2 = parse_xml(f'<w:fldChar {nsdecls("w")} w:fldCharType="separate"/>')
    fld3 = parse_xml(f'<w:fldChar {nsdecls("w")} w:fldCharType="end"/>')
    run._r.append(fld1)
    run._r.append(instr)
    run._r.append(fld2)
    run._r.append(fld3)


def _add_heading(doc: Document, text: str, level: int = 1) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(14 if level == 1 else 10)
    p.paragraph_format.space_after = Pt(4)
    run = p.add_run(text)
    run.bold = True
    run.font.name = "Calibri"
    run.font.size = Pt(14.5 if level == 1 else 11.5)
    run.font.color.rgb = NAVY if level == 1 else BLUE
    if level == 1:
        p_bdr = parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="6" w:space="2" w:color="CBD5E1"/></w:pBdr>')
        p._p.get_or_add_pPr().append(p_bdr)


def _add_body(doc: Document, text: str, bold_prefix: str | None = None, space_after: float = 5.5) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.15
    if bold_prefix:
        r_pre = p.add_run(bold_prefix)
        r_pre.bold = True
        r_pre.font.name = "Calibri"
        r_pre.font.size = Pt(10.5)
        r_pre.font.color.rgb = DARK_TEXT
    r = p.add_run(text)
    r.font.name = "Calibri"
    r.font.size = Pt(10.5)
    r.font.color.rgb = DARK_TEXT


def _add_bullet(doc: Document, bold_prefix: str, text: str) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(3.5)
    p.paragraph_format.line_spacing = 1.12
    r1 = p.add_run(bold_prefix)
    r1.bold = True
    r1.font.name = "Calibri"
    r1.font.size = Pt(10.2)
    r1.font.color.rgb = DARK_TEXT
    r2 = p.add_run(text)
    r2.font.name = "Calibri"
    r2.font.size = Pt(10.2)
    r2.font.color.rgb = DARK_TEXT


def _add_styled_table(
    doc: Document,
    headers: list[str],
    rows: list[list[str]],
    right_align_cols: set[int] | None = None,
    col_widths: list[float] | None = None,
    font_size: float = 8.8,
) -> None:
    right_cols = right_align_cols or set()
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _set_table_borders(table)
    if col_widths:
        tbl_pr = table._tbl.tblPr
        tbl_pr.append(parse_xml(f'<w:tblLayout {nsdecls("w")} w:type="fixed"/>'))
        total_dxa = int(round(sum(col_widths) * 1440))
        tbl_pr.append(parse_xml(f'<w:tblW {nsdecls("w")} w:w="{total_dxa}" w:type="dxa"/>'))
        for j, w_in in enumerate(col_widths):
            table.columns[j].width = Inches(w_in)

    hdr_row = table.rows[0]
    tr_pr = hdr_row._tr.get_or_add_trPr()
    tr_pr.append(parse_xml(f'<w:tblHeader {nsdecls("w")}/>'))
    tr_pr.append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))

    for j, h_text in enumerate(headers):
        cell = hdr_row.cells[j]
        _set_cell_shading(cell, "1B365D")
        _set_cell_margins(cell, top=80, bottom=80, left=75, right=75)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if j in right_cols else WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(h_text)
        run.bold = True
        run.font.name = "Calibri"
        run.font.size = Pt(font_size)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        if col_widths:
            cell.width = Inches(col_widths[j])

    for i, row_vals in enumerate(rows):
        row = table.rows[i + 1]
        row._tr.get_or_add_trPr().append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))
        bg = "F8FAFC" if i % 2 == 1 else "FFFFFF"
        for j, val in enumerate(row_vals):
            cell = row.cells[j]
            _set_cell_shading(cell, bg)
            _set_cell_margins(cell, top=60, bottom=60, left=75, right=75)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if j in right_cols else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_after = Pt(0)
            run = p.add_run(str(val))
            run.font.name = "Calibri"
            run.font.size = Pt(font_size)
            run.font.color.rgb = DARK_TEXT
            if col_widths:
                cell.width = Inches(col_widths[j])

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Pt(4)


def _add_chart(doc: Document, chart_path: Path, caption: str, width_inches: float = 6.55) -> None:
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.keep_with_next = True
    p_img.paragraph_format.space_before = Pt(4)
    p_img.paragraph_format.space_after = Pt(2)
    p_img.add_run().add_picture(str(chart_path), width=Inches(width_inches))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_after = Pt(8)
    r = p_cap.add_run(caption)
    r.italic = True
    r.font.name = "Calibri"
    r.font.size = Pt(9.0)
    r.font.color.rgb = MUTED


def build_docx_report(root: Path | str | None = None) -> Path:
    """Build the complete DOCX report from validated CSVs and PNG charts."""
    paths = ProjectPaths.from_root(root)
    data = load_processed_datasets(paths.processed_dir)
    validate_datasets(data)

    k = data.monthly_kpis.iloc[0]
    kpi_df = build_kpi_summary(data)
    top5 = build_top_pages_summary(data, top_n=5)
    src_top3 = build_traffic_sources_summary(data, top_n=3)
    vj_df = build_visitor_journey_summary(data)
    dev_df = build_device_comparison_summary(data)

    comb = vj_df[vj_df["record_type"] == "combined_funnel"].sort_values("stage_or_rank").reset_index(drop=True)
    ev_f = vj_df[vj_df["record_type"] == "event_only_funnel"].sort_values("stage_or_rank").reset_index(drop=True)
    top_stage_j = data.visitor_journey[data.visitor_journey["record_type"] == "top_stage_journey"].head(5)

    sess_src = src_top3[src_top3["attribution_scope"] == "session_event_params"].reset_index(drop=True)
    user_src = src_top3[src_top3["attribution_scope"] == "first_user_traffic_source"].reset_index(drop=True)

    desk = dev_df[dev_df["device_category"] == "desktop"].iloc[0]
    mob = dev_df[dev_df["device_category"] == "mobile"].iloc[0]
    tab = dev_df[dev_df["device_category"] == "tablet"].iloc[0]

    # Funnel highlights
    comb_steps = comb[comb["stage_or_rank"] > 1]
    max_abs = comb_steps.loc[comb_steps["step_dropoff_sessions"].idxmax()]
    max_abs_prev = comb.loc[comb["stage_or_rank"] == max_abs["stage_or_rank"] - 1, "stage_or_journey_label"].iloc[0]
    max_pct = comb_steps.loc[comb_steps["step_dropoff_rate_pct"].idxmax()]
    max_pct_prev = comb.loc[comb["stage_or_rank"] == max_pct["stage_or_rank"] - 1, "stage_or_journey_label"].iloc[0]
    hp_sessions = int(comb.iloc[0]["strict_sessions"])
    prod_any = int(comb.iloc[1]["any_order_sessions"])
    prod_strict = int(comb.iloc[1]["strict_sessions"])
    purch_strict = int(comb.iloc[4]["strict_sessions"])
    overall_completion = purch_strict / hp_sessions * 100.0
    cart_any = int(comb.iloc[2]["any_order_sessions"])
    chk_strict = int(comb.iloc[3]["strict_sessions"])
    chk_drop_sessions = int(comb.iloc[4]["step_dropoff_sessions"])
    chk_drop_pct = float(comb.iloc[4]["step_dropoff_rate_pct"])

    doc = Document()
    for section in doc.sections:
        section.top_margin = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin = Inches(0.75)
        section.right_margin = Inches(0.75)
        section.different_first_page_header_footer = True

        # Running header on pages 2+
        hdr = section.header
        hp = hdr.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        hrun = hp.add_run("Website Traffic Analytics – Google Merchandise Store (Nov 1–30, 2020)")
        hrun.font.name = "Calibri"
        hrun.font.size = Pt(8.5)
        hrun.font.color.rgb = MUTED

        # Running footer with Page X of Y
        for ftr in (section.footer, section.first_page_footer):
            fp = ftr.paragraphs[0]
            fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            r1 = fp.add_run("Source: bigquery-public-data.ga4_obfuscated_sample_ecommerce   |   Page ")
            r1.font.name = "Calibri"
            r1.font.size = Pt(8.5)
            r1.font.color.rgb = MUTED
            r_pg = fp.add_run()
            r_pg.font.name = "Calibri"
            r_pg.font.size = Pt(8.5)
            r_pg.font.color.rgb = MUTED
            _add_page_number_fields(r_pg, "PAGE")
            r2 = fp.add_run(" of ")
            r2.font.name = "Calibri"
            r2.font.size = Pt(8.5)
            r2.font.color.rgb = MUTED
            r_num = fp.add_run()
            r_num.font.name = "Calibri"
            r_num.font.size = Pt(8.5)
            r_num.font.color.rgb = MUTED
            _add_page_number_fields(r_num, "NUMPAGES")

    # Title Banner
    p_title = doc.add_paragraph()
    p_title.paragraph_format.space_before = Pt(6)
    p_title.paragraph_format.space_after = Pt(2)
    r_title = p_title.add_run("Website Traffic Analytics – Google Merchandise Store")
    r_title.bold = True
    r_title.font.name = "Calibri"
    r_title.font.size = Pt(21)
    r_title.font.color.rgb = NAVY

    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_after = Pt(10)
    r_sub = p_sub.add_run(
        f"Monthly Traffic, Acquisition, Conversion Funnel, and Device Performance Analysis  |  "
        f"Reporting Period: November 1–30, 2020 ({int(k['distinct_event_dates'])} Daily GA4 Tables)"
    )
    r_sub.font.name = "Calibri"
    r_sub.font.size = Pt(10.5)
    r_sub.font.color.rgb = BLUE

    # 1. Executive Summary
    _add_heading(doc, "1. Executive Summary")
    _add_body(
        doc,
        f"During November 1–30, 2020, the Google Merchandise Store recorded {int(k['total_events']):,} events across "
        f"{int(k['total_users']):,} distinct users, {int(k['total_sessions']):,} distinct sessions, and "
        f"{int(k['total_page_views']):,} page views. Overall session engagement was high under GA4's "
        f"session_engaged definition at {float(k['engagement_rate_pct']):.2f}% ({int(k['engaged_sessions']):,} engaged sessions) "
        f"with a {float(k['bounce_rate_pct']):.2f}% bounce rate ({int(k['bounced_sessions']):,} sessions) and an average "
        f"engagement time of {float(k['avg_engagement_time_sec']):.2f} seconds ({float(k['avg_engagement_time_min']):.2f} minutes) "
        f"per session. A total of {int(k['purchase_sessions']):,} distinct sessions contained at least one purchase event, "
        f"yielding a session-based purchase conversion rate of {float(k['session_purchase_conversion_rate_pct']):.2f}% "
        f"(distinct from the {int(k['total_purchase_events']):,} total purchase events recorded across those sessions).",
    )
    _add_body(
        doc,
        f"Organic Google search led both attribution scopes ({int(sess_src.iloc[0]['sessions']):,} sessions via session-level "
        f"event_params; {int(user_src.iloc[0]['sessions']):,} sessions via first-user traffic_source). Funnel analysis shows "
        f"that the largest absolute session loss occurs between Homepage and Product Page (-{int(max_abs['step_dropoff_sessions']):,} "
        f"sessions, {float(max_abs['step_dropoff_rate_pct']):.2f}% drop-off), whereas the steepest percentage step drop-off "
        f"occurs between Product Page and Cart ({float(max_pct['step_dropoff_rate_pct']):.2f}% drop-off, "
        f"-{int(max_pct['step_dropoff_sessions']):,} sessions). Mobile sessions ({int(mob['sessions']):,}; 39.85%) slightly "
        f"outperformed desktop sessions ({int(desk['sessions']):,}; 57.95%) in engagement rate (+0.24 percentage points), "
        f"average engagement time (+6.67 s), and session purchase conversion rate (+0.12 percentage points).",
    )

    # 2. Project Objective
    _add_heading(doc, "2. Project Objective")
    _add_body(
        doc,
        "This assignment delivers an end-to-end, evidence-based web traffic audit for one complete calendar month "
        "(November 1–30, 2020) using reproducible BigQuery SQL, Python validation, visualizations, and automated tests. "
        "Specifically, the analysis quantifies core traffic KPIs, top viewed pages, top traffic sources (distinguishing "
        "session-level parameters from user-level acquisition), strict chronological visitor journeys and funnel drop-offs, "
        "device category performance (keeping tablet traffic separate), and three grounded product/analytics recommendations.",
    )

    # 3. Dataset Source and Reporting Period
    _add_heading(doc, "3. Dataset Source and Reporting Period")
    _add_bullet(doc, "Dataset: ", f"{DATASET_ID} (Google Cloud BigQuery Public Dataset for Google Merchandise Store GA4 web export).")
    _add_bullet(doc, "Official Documentation: ", "https://developers.google.com/analytics/bigquery/web-ecommerce-demo-dataset")
    _add_bullet(doc, "Reporting Period: ", f"{REPORTING_START} through {REPORTING_END} (verified all 30 daily sharded tables events_20201101–events_20201130; 1,123.6 MB; {int(k['total_events']):,} events).")
    _add_bullet(doc, "Data Obfuscation Notice: ", "This dataset is publicly obfuscated to protect user privacy; certain attribution values appear as <Other> or (data deleted), and results cannot be mixed or directly compared with the live Google Analytics Merchandise Store demo account.")

    # 4. Data Cleaning and Methodology
    _add_heading(doc, "4. Data Cleaning and Methodology")
    _add_body(
        doc,
        "Prior to writing analytical queries, BigQuery INFORMATION_SCHEMA metadata and raw parameter distributions across "
        "all 30 November 2020 tables were inspected directly. This prevented silent schema errors and exposed critical GA4 2020 "
        "export structures:",
    )
    _add_bullet(doc, "Schema Verification: ", "108 field paths are consistently present across all 30 tables. Modern GA4 columns collected_traffic_source (2023) and session_traffic_source_last_click (2024) do not exist in the 2020 schema and were not referenced.")
    _add_bullet(doc, "Completeness & Quality Checks: ", "Zero missing user_pseudo_id values, zero missing ga_session_id values, zero invalid timestamps (<= 0), zero missing page_location strings on page_view events, zero unexpected device categories outside {desktop, mobile, tablet}, and zero same-timestamp/event/page duplicates were detected across all 1,472,712 events.")
    _add_bullet(doc, "Session Key & Engaged Definition: ", "Sessions are uniquely keyed by CONCAT(user_pseudo_id, '|', CAST(ga_session_id AS STRING)). In event_params, session_engaged uses mixed storage (1,294,236 string values and 88,966 integer values), so queries coalesce SAFE_CAST(string_value AS INT64) and int_value, classifying a session as engaged when MAX = 1.")
    _add_bullet(doc, "URL Path Normalization: ", "Page URLs were cleaned by stripping query parameters and fragments ([?#].*$), removing scheme and host, collapsing repeated slashes, and lowercasing—consolidating mixed-case duplicates such as /Google+Redesign/Apparel/Mens and /google+redesign/apparel/mens.")
    _add_bullet(doc, "Attribution Methodology: ", "Session-level attribution is extracted from earliest non-null event_params (source, medium) within each session, whereas first-user attribution uses traffic_source.{source, medium}. Both scopes are reported separately so user acquisition is never misrepresented as session acquisition.")
    _add_bullet(doc, "Conversion vs Event Counting: ", "Purchase conversion rate counts distinct sessions containing at least one purchase event (1,617 / 108,401 = 1.4917%), separated from raw purchase event count (2,054 events).")

    # 5. Website KPI Metrics Table
    _add_heading(doc, "5. Website KPI Metrics Table (November 1–30, 2020)")
    kpi_rows = [[str(r["metric"]), str(r["value"]), str(r["unit"]), str(r["notes"])] for _, r in kpi_df.iterrows()]
    _add_styled_table(
        doc,
        ["Metric", "Value", "Unit", "Methodology / Reconciliation Notes"],
        kpi_rows,
        right_align_cols={1},
        col_widths=[2.05, 1.15, 1.15, 2.65],
    )
    _add_chart(
        doc,
        paths.charts_dir / "01_monthly_kpi_overview.png",
        "Figure 1: Monthly Website KPI Scorecard, Session Composition, and Purchase Sessions vs. Purchase Events (Nov 1–30, 2020).",
    )

    # 6. Top Five Pages
    _add_heading(doc, "6. Top Five Pages")
    _add_body(
        doc,
        f"Across all {int(k['total_page_views']):,} page_view events, the top five normalized page paths generated "
        f"{int(top5['page_views'].sum()):,} views ({int(top5['page_views'].sum()) / int(k['total_page_views']) * 100:.2f}% "
        f"of total site page views). The homepage (/) accounted for nearly one-fifth of all page views, followed by the "
        f"shopping cart (/basket.html), storefront entry (/store.html), sign-in gateway (/signin.html), and men's apparel category.",
    )
    page_rows = [
        [
            str(int(r["page_rank"])),
            str(r["page_path"]),
            f"{int(r['page_views']):,}",
            f"{int(r['unique_visitors']):,}",
            f"{int(r['sessions_with_page']):,}",
            f"{float(r['pct_of_total_page_views']):.2f}%",
        ]
        for _, r in top5.iterrows()
    ]
    _add_styled_table(
        doc,
        ["Rank", "Clean Page Path", "Page Views", "Unique Visitors", "Sessions", "% of Total Views"],
        page_rows,
        right_align_cols={0, 2, 3, 4, 5},
        col_widths=[0.5, 2.4, 1.0, 1.05, 0.95, 1.1],
    )
    _add_chart(
        doc,
        paths.charts_dir / "02_top_five_pages.png",
        "Figure 2: Top Five Most Viewed Normalized Page Paths (Nov 1–30, 2020; Total Site Page Views = 453,904).",
    )

    # 7. Top Three Traffic Sources
    _add_heading(doc, "7. Top Three Traffic Sources")
    _add_body(
        doc,
        "Because 2020 GA4 BigQuery exports lack collected_traffic_source and session_traffic_source_last_click, Table 7a "
        "presents session-level attribution from event_params.{source, medium} and Table 7b separately reports first-user "
        "acquisition from traffic_source.{source, medium}. Both tables reconcile to all 108,401 sessions.",
    )
    _add_body(
        doc,
        "Under session-level event_params, google / organic ranks first with 25,413 sessions (23.44%) and a 90.47% "
        "engagement rate. Rank #2 ((not set in event_params), 23,195 sessions) reflects sessions where no event carried "
        "source/medium parameters, and Rank #3 (shop.googlemerchandisestore.com / referral, 18,400 sessions) reflects an "
        "internal self-referral artifact rather than an external acquisition channel (with lower engagement at 73.82%). "
        "(direct) / (none) follows closely at #4 with 13,224 sessions (12.20%, 91.73% engagement rate).",
    )
    src_rows = [
        [
            "Session\n(event_params)" if r["attribution_scope"] == "session_event_params" else "First-User\n(traffic_source)",
            str(int(r["source_rank"])),
            str(r["source"]),
            str(r["medium"]),
            f"{int(r['sessions']):,}",
            f"{int(r['users']):,}",
            f"{float(r['engagement_rate_pct']):.2f}%",
            f"{float(r['bounce_rate_pct']):.2f}%",
        ]
        for _, r in src_top3.iterrows()
    ]
    _add_styled_table(
        doc,
        ["Scope", "Rank", "Source", "Medium", "Sessions", "Users", "Eng. Rate", "Bounce"],
        src_rows,
        right_align_cols={1, 4, 5, 6, 7},
        col_widths=[1.05, 0.38, 2.02, 1.25, 0.62, 0.56, 0.56, 0.56],
        font_size=8.3,
    )
    _add_chart(
        doc,
        paths.charts_dir / "03_top_three_traffic_sources.png",
        "Figure 3: Top Three Traffic Sources by Session Volume Across Session-Level (event_params) and First-User (traffic_source) Scopes.",
    )

    # 8. Visitor Journey and Funnel
    _add_heading(doc, "8. Visitor Journey and Funnel")
    _add_body(
        doc,
        "Chronological stage progression was evaluated within individual (user_pseudo_id, ga_session_id) sessions where "
        "each subsequent stage occurred strictly after the previous stage timestamp. To avoid assuming every visitor "
        "follows a single linear flow, Table 8 reports both strict sequential counts and any-order stage reach, "
        "alongside the pure GA4 ecommerce event funnel (page_view → view_item → add_to_cart → begin_checkout → purchase).",
    )
    _add_body(
        doc,
        f"Of {int(k['total_sessions']):,} total sessions, {hp_sessions:,} (52.62%) visited the Homepage (/), and {purch_strict:,} "
        f"completed the full strict sequential journey Homepage → Product Page → Cart → Checkout → Purchase "
        f"({overall_completion:.2f}% completion from Homepage; 0.97% of all sessions). However, {prod_any:,} sessions reached "
        f"Product Page overall compared with {prod_strict:,} under strict chronological order from Homepage: "
        f"{prod_any - prod_strict:,} sessions reached a Product Page without satisfying the strict chronological "
        f"Homepage → Product Page sequence in the same session. This does not prove that they never visited the homepage; "
        f"some may have visited it later or followed a different navigation path.",
    )
    _add_body(
        doc,
        "",
        bold_prefix="Purchase Definition Reconciliation (1,617 vs. 1,056 vs. 1,715):",
        space_after=2.5,
    )
    _add_bullet(
        doc,
        "1,617 Sessions Containing a Purchase Event: ",
        f"Distinct (user_pseudo_id, ga_session_id) sessions with at least one event_name = 'purchase' event "
        f"(1.49% session conversion rate; {int(k['total_purchase_events']):,} total purchase events occurred across those 1,617 sessions). "
        f"Only {int(ev_f.iloc[4]['strict_sessions']):,} of these satisfied all five pure-event steps (page_view → view_item → add_to_cart → begin_checkout → purchase) in strict chronological order.",
    )
    _add_bullet(
        doc,
        "1,715 Combined Purchase-Stage Sessions (Any Order): ",
        "Distinct sessions matching event_name = 'purchase' OR viewing confirmation pages (/ordercompleted.html, /basket.html/order-confirmed). "
        "The +98 sessions above 1,617 reflect sessions that recorded a confirmation page view without an accompanying purchase event, regardless of prior funnel path.",
    )
    _add_bullet(
        doc,
        "1,056 Strict Chronological Combined-Funnel Sessions: ",
        f"Subset of the 1,715 sessions completing every stage Homepage → Product Page → Cart → Checkout → Purchase in strict timestamp order "
        f"within the same session. The remaining {int(comb.iloc[4]['any_order_sessions']) - purch_strict:,} sessions reached the combined Purchase stage "
        f"but did not satisfy the complete five-stage chronological sequence within the same session. The available data does not establish the exact reason for each session's missing sequence.",
    )
    funnel_rows = [
        [
            "Combined" if r["record_type"] == "combined_funnel" else "Event-Only",
            str(int(r["stage_or_rank"])),
            str(r["stage_or_journey_label"]),
            f"{int(r['strict_sessions']):,}",
            f"{int(r['any_order_sessions']):,}",
            f"{float(r['step_conversion_rate_pct']):.2f}%" if int(r["stage_or_rank"]) > 1 else "—",
            f"-{int(r['step_dropoff_sessions']):,}" if int(r["stage_or_rank"]) > 1 else "—",
            f"{float(r['step_dropoff_rate_pct']):.2f}%" if int(r["stage_or_rank"]) > 1 else "—",
        ]
        for _, r in vj_df.iterrows()
    ]
    _add_styled_table(
        doc,
        ["Track", "Step", "Stage", "Strict Sess.", "Any-Order Sess.", "Step Conv.", "Step Loss", "Drop-off %"],
        funnel_rows,
        right_align_cols={1, 3, 4, 5, 6, 7},
        col_widths=[0.80, 0.42, 1.40, 0.82, 0.96, 0.85, 0.85, 0.90],
        font_size=8.5,
    )
    _add_body(
        doc,
        "Most Common Observed Journeys: Across collapsed chronological stage sequences, single-stage browsing dominates—"
        + "; ".join(
            f"#{int(r['stage_or_rank'])} {r['stage_or_journey_label']} ({int(r['strict_sessions']):,} sessions, {float(r['pct_of_total_sessions']):.2f}%)"
            for _, r in top_stage_j.iterrows()
        )
        + ". Only 202 sessions (0.19%) followed the exact unrepeated 5-step sequence Homepage → Product Page → Cart → Checkout → Purchase without revisiting earlier stages.",
    )
    _add_chart(
        doc,
        paths.charts_dir / "04_visitor_journey_funnel.png",
        "Figure 4: Strict Chronological Funnel vs. Any-Order Reach and Top Observed Chronological Stage Journeys (Nov 1–30, 2020).",
    )

    # 9. Biggest Drop-off Point
    _add_heading(doc, "9. Biggest Drop-off Point")
    _add_body(
        doc,
        f"Distinguishing absolute volume loss from relative step drop-off reveals two critical friction points in the "
        f"combined chronological funnel:",
    )
    _add_bullet(
        doc,
        f"Largest Absolute Session Loss — {max_abs_prev} → {max_abs['stage_or_journey_label']}: ",
        f"{int(max_abs['step_dropoff_sessions']):,} sessions left after visiting the Homepage without advancing chronologically "
        f"to a Product Page ({float(max_abs['step_dropoff_rate_pct']):.2f}% step drop-off; 32,528 sessions terminated at Homepage alone).",
    )
    _add_bullet(
        doc,
        f"Largest Relative Step Drop-off Rate — {max_pct_prev} → {max_pct['stage_or_journey_label']}: ",
        f"{float(max_pct['step_dropoff_rate_pct']):.2f}% of sessions that progressed from Homepage to Product Page left before "
        f"reaching the Cart (-{int(max_pct['step_dropoff_sessions']):,} of {int(max_pct['previous_stage_sessions']):,} sessions). "
        f"In the pure GA4 event funnel, view_item → add_to_cart shows an even steeper 91.90% step drop-off (-23,497 of 25,567 sessions).",
    )
    _add_bullet(
        doc,
        "Secondary Late-Stage Loss — Checkout → Purchase: ",
        f"68.48% of strict Checkout sessions abandoned before Purchase (-{chk_drop_sessions:,} of {chk_strict:,} sessions), "
        f"making checkout completion a high-leverage late-funnel opportunity alongside cart addition.",
    )

    # 10. Mobile vs Desktop Comparison
    _add_heading(doc, "10. Mobile vs Desktop Comparison (Tablet Separate)")
    _add_body(
        doc,
        "Device categories are mutually exclusive per session (0 sessions switched devices mid-session). Desktop generated "
        "57.95% of all sessions (62,820) and 56.22% of purchase sessions (909), while mobile accounted for 39.85% of sessions "
        "(43,201) and 41.81% of purchase sessions (676). Tablet traffic (2,380 sessions; 2.20%) is reported independently.",
    )
    _add_body(
        doc,
        f"Contrary to common mobile-underperformance assumptions, mobile sessions slightly outperformed desktop across all "
        f"engagement and conversion ratios: engagement rate was +{float(mob['diff_vs_desktop_eng_rate_pp']):.2f} percentage points "
        f"higher ({float(mob['engagement_rate_pct']):.2f}% vs {float(desk['engagement_rate_pct']):.2f}%), bounce rate was "
        f"{float(mob['diff_vs_desktop_bounce_rate_pp']):.2f} percentage points lower ({float(mob['bounce_rate_pct']):.2f}% vs "
        f"{float(desk['bounce_rate_pct']):.2f}%), average engagement time was +{float(mob['diff_vs_desktop_avg_eng_sec']):.2f} seconds "
        f"longer ({float(mob['avg_engagement_time_sec']):.2f} s vs {float(desk['avg_engagement_time_sec']):.2f} s), pages per session "
        f"were +{float(mob['diff_vs_desktop_pages_per_sess']):.4f} higher ({float(mob['pages_per_session']):.2f} vs {float(desk['pages_per_session']):.2f}), "
        f"and session purchase conversion was +{float(mob['diff_vs_desktop_conv_rate_pp']):.2f} percentage points higher "
        f"({float(mob['purchase_conversion_rate_pct']):.2f}% vs {float(desk['purchase_conversion_rate_pct']):.2f}%). "
        f"Desktop's lower per-session engagement rate and conversion rate relative to its 57.95% traffic share—together with "
        f"tablet's lower conversion rate ({float(tab['purchase_conversion_rate_pct']):.2f}%)—represent targeted optimization areas.",
    )
    dev_rows = [
        [
            str(r["device_category"]).title(),
            f"{int(r['users']):,}",
            f"{int(r['sessions']):,} ({float(r['session_share_pct']):.1f}%)",
            f"{int(r['page_views']):,}",
            f"{float(r['avg_engagement_time_sec']):.2f} s",
            f"{float(r['engagement_rate_pct']):.2f}%",
            f"{float(r['bounce_rate_pct']):.2f}%",
            f"{float(r['pages_per_session']):.2f}",
            f"{int(r['purchase_sessions']):,} ({float(r['purchase_conversion_rate_pct']):.2f}%)",
        ]
        for _, r in dev_df.iterrows()
    ]
    _add_styled_table(
        doc,
        ["Device", "Users", "Sessions (Share)", "Page Views", "Avg Eng.", "Eng. Rate", "Bounce", "Pg/Sess", "Purch. Sess (Conv.)"],
        dev_rows,
        right_align_cols={1, 2, 3, 4, 5, 6, 7, 8},
        col_widths=[0.60, 0.60, 1.15, 0.72, 0.66, 0.66, 0.60, 0.58, 1.43],
    )
    _add_chart(
        doc,
        paths.charts_dir / "05_mobile_vs_desktop_comparison.png",
        "Figure 5: Device Category Performance Comparison Across Desktop, Mobile, and Separate Tablet Traffic (Nov 1–30, 2020).",
    )

    # 11. Three Evidence-Based Recommendations
    _add_heading(doc, "11. Three Evidence-Based Recommendations")
    _add_body(
        doc,
        "Because these findings come from observational log data, recommendations target verified friction points and should "
        "be evaluated via controlled A/B experiments before projecting specific percentage lift.",
    )
    recs = [
        (
            "Recommendation 1 — Improve Homepage-to-Product Discovery & Navigation",
            f"57,038 sessions visited /, yet 34,067 sessions (59.73%) failed to progress chronologically to a Product Page, and 32,528 sessions exited after viewing only Homepage stages (with 30,168 viewing solely /).",
            "Redesign the / and /store.html landing experience with clearer above-the-fold category shortcuts (Apparel/Men's, Clearance, Drinkware, YouTube/Google brand collections), curated merchandising cards, and prominent search access.",
            "Lower single-page Homepage abandonment and increase the share of landing sessions advancing into high-intent product exploration.",
            "Homepage-to-Product Page step conversion rate (baseline: 40.27%) and Homepage-only session share (baseline: 30.01% of all sessions).",
        ),
        (
            "Recommendation 2 — Reduce Product-to-Cart Friction on Catalog & Item Pages",
            f"Product Page → Cart exhibits the steepest relative step drop-off in the combined funnel at 72.09% (-16,560 of 22,971 sessions; only 27.91% advance), while the pure event funnel shows a 91.90% drop-off between view_item (25,567) and add_to_cart (2,070).",
            "Add quick-size/variant selectors, upfront stock and shipping-threshold messaging, and persistent sticky Add-to-Cart controls directly on top-viewed category and product pages (starting with /google+redesign/apparel/mens, which generated 16,040 views).",
            "Bridge the gap between high product browsing volume (148,639 view_item events) and cart initiation without requiring extra navigation clicks.",
            "Product-to-Cart step conversion rate (baseline: 27.91% combined; 8.10% view_item → add_to_cart) and /basket.html session entry rate.",
        ),
        (
            "Recommendation 3 — Streamline Multi-Step Checkout & Fix Attribution Tagging",
            f"68.48% of strict Checkout sessions dropped off before Purchase (-{chk_drop_sessions:,} of {chk_strict:,}), and /signin.html recorded 16,552 views (10,947 sessions)—over double /yourinfo.html (7,479 views) and more than triple /payment.html (5,125 views). Additionally, 18,400 sessions (16.97%) were misattributed to self-referral shop.googlemerchandisestore.com.",
            "Introduce a frictionless guest checkout option (reducing mandatory pre-checkout /signin.html gating), consolidate /yourinfo.html → /payment.html → /revieworder.html progress indicators, and configure GA4 cross-domain / self-referral exclusions plus consistent UTM tagging.",
            "Minimize late-funnel abandonment among high-intent buyers (especially on desktop, where conversion trails mobile at 1.45% vs 1.56%) and restore clean channel ROI reporting across the 21.40% unattributed and 16.97% self-referred sessions.",
            "Checkout-to-Purchase step conversion rate (baseline: 31.52%), overall session purchase conversion rate (baseline: 1.49%), and % of sessions attributed to self-referrals or '(not set)'.",
        ),
    ]
    for title, obs, prop, benefit, kpi in recs:
        _add_heading(doc, title, level=2)
        _add_bullet(doc, "Observed Problem & Numerical Evidence: ", obs)
        _add_bullet(doc, "Proposed Improvement: ", prop)
        _add_bullet(doc, "Expected Business Benefit: ", benefit)
        _add_bullet(doc, "KPI to Monitor: ", kpi)

    # 12. Conclusion
    _add_heading(doc, "12. Conclusion")
    _add_body(
        doc,
        f"In November 2020, the Google Merchandise Store attracted substantial traffic ({int(k['total_users']):,} users, "
        f"{int(k['total_sessions']):,} sessions, {int(k['total_page_views']):,} page views) with strong baseline engagement "
        f"({float(k['engagement_rate_pct']):.2f}%). However, converting engagement into transactions ({float(k['session_purchase_conversion_rate_pct']):.2f}% "
        f"session conversion; {int(k['purchase_sessions']):,} purchase sessions) is constrained primarily by early Homepage "
        f"exits (-34,067 sessions), steep Product-to-Cart drop-off (72.09%), and late-stage Checkout abandonment (68.48%). "
        f"Addressing these three bottlenecks—while preserving strong mobile experience and repairing self-referral attribution—"
        f"provides a grounded, measurable roadmap for improving ecommerce performance.",
    )

    # 13. Limitations
    _add_heading(doc, "13. Limitations")
    _add_bullet(doc, "Dataset Obfuscation & Privacy Masking: ", "Public sample data replaces or masks sensitive values (e.g., <Other>, (data deleted), null gclid/dclid values) and may contain internal consistency artifacts; findings cannot be compared directly to the live GA4 demo property.")
    _add_bullet(doc, "2020 GA4 Schema Constraints: ", "collected_traffic_source and session_traffic_source_last_click were introduced in later years and do not exist here. Session-level attribution relies on event_params (source, medium), leaving 23,195 sessions (21.40%) as '(not set in event_params)' and 18,400 (16.97%) as self-referrals from shop.googlemerchandisestore.com.")
    _add_bullet(doc, "Seasonality Window (November 2020): ", "Data covers a single 30-day window coinciding with Black Friday / Cyber Monday and COVID-19-era ecommerce patterns; traffic volume and conversion patterns may not generalize to non-holiday months.")
    _add_bullet(doc, "Session Boundary & Non-Strict Sequences: ", f"Strict sequential funnel counts only progressions within a single (user_pseudo_id, ga_session_id) session in strict timestamp order. Any-order counts ({prod_any:,} Product Page, {cart_any:,} Cart, 4,586 Checkout, 1,715 Purchase vs. 1,056 strict Purchase) show sessions that reached each stage without satisfying the complete five-stage chronological sequence in that session; aggregated stage counts do not establish whether individual sessions visited stages in a different order, omitted an earlier step, or spanned multiple sessions.")
    _add_bullet(doc, "Observational Data Only: ", "Metrics describe observed historical correlations and funnel drop-offs; causal impact of any site change requires controlled experimentation (A/B testing).")

    out_docx = paths.reports_dir / "Website_Traffic_Analytics_Google_Merchandise_Store.docx"
    out_docx.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_docx))
    return out_docx


if __name__ == "__main__":
    out = build_docx_report()
    print("Generated DOCX:", out)
