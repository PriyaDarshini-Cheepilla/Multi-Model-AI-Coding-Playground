"""Model Comparison Reports & CSV / JSON / PDF Export page."""

from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import streamlit as st

from benchmarks.dataset import BENCHMARK_CATEGORIES, DIFFICULTY_LEVELS
from database.db import DatabaseManager
from evaluation.metrics import (
    build_model_comparison_insights,
    compute_benchmark_leaderboard,
)
from utils.exporter import (
    export_dataframe_csv,
    export_json_bytes,
    generate_pdf_report,
)
from utils.helpers import format_timestamp


@st.cache_data(show_spinner=False)
def _cached_pdf_bytes(
    title: str,
    summary_items: tuple[tuple[str, str], ...],
    lb_json: str,
    cat_json: str,
    insights_json: str,
    notes: str,
) -> bytes:
    import io as _io
    import json as _json

    lb = pd.read_json(_io.StringIO(lb_json)) if lb_json else pd.DataFrame()
    cat = pd.read_json(_io.StringIO(cat_json)) if cat_json else pd.DataFrame()
    ins = _json.loads(insights_json) if insights_json else []
    return generate_pdf_report(
        title=title,
        summary_stats=dict(summary_items),
        leaderboard_df=lb,
        category_df=cat,
        insights=ins,
        notes=notes,
    )


def render_reports_page(db: DatabaseManager) -> None:
    st.markdown("## Reports & Exports")
    st.caption(
        "Review model strengths and weaknesses (measured metrics clearly separated from subjective ratings) "
        "and export real stored records as CSV, JSON, or PDF."
    )

    f1, f2, f3 = st.columns([1.1, 1.5, 1.4])
    with f1:
        include_demo = st.toggle("Include Demo Data", value=False, key="rep_demo")
    with f2:
        sel_cats = st.multiselect("Categories", BENCHMARK_CATEGORIES, key="rep_cats")
    with f3:
        sel_diffs = st.multiselect("Difficulties", DIFFICULTY_LEVELS, key="rep_diffs")

    bm_df = db.get_benchmark_results_dataframe(
        include_demo=include_demo,
        categories=sel_cats or None,
        difficulties=sel_diffs or None,
    )
    leaderboard_df = compute_benchmark_leaderboard(bm_df, min_samples=1)
    insights = build_model_comparison_insights(bm_df)
    human_evals = db.list_evaluations(include_demo=include_demo, limit=500)
    judge_evals = db.list_ai_judge_evaluations(include_demo=include_demo, limit=500)

    # Model Comparison Insights
    st.markdown("### Model Comparison Report")
    if not insights:
        st.info("No benchmark results available for the selected filters. Run a benchmark in **Benchmark Center** first.")
    else:
        for ins in insights:
            with st.container(border=True):
                st.markdown(f"#### {ins['model_name']} — `N={ins['sample_size']}` ({ins['confidence']} confidence)")
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Measured Latency", f"{ins['avg_latency_s']:.2f}s" if ins["avg_latency_s"] is not None else "N/A")
                m2.metric("Est. Avg Cost", f"${ins['avg_est_cost']:.6f}" if ins["avg_est_cost"] is not None else "N/A")
                m3.metric("Test Pass Rate", f"{ins['avg_test_pass_pct']:.1f}%" if ins["avg_test_pass_pct"] is not None else "N/A")
                m4.metric("AI Judge (Subjective)", f"{ins['avg_judge_score']:.2f}/10" if ins["avg_judge_score"] is not None else "N/A")

                c1, c2 = st.columns(2)
                with c1:
                    st.markdown(f"**Best Category:** {ins['best_category']}")
                    st.markdown("**Strengths:**")
                    for s in ins["strengths"]:
                        st.write(f"- {s}")
                with c2:
                    st.markdown(f"**Weakest Category:** {ins['weakest_category']}")
                    st.markdown("**Weaknesses:**")
                    for w in ins["weaknesses"]:
                        st.write(f"- {w}")

    # Exports Section
    st.markdown("---")
    st.markdown("### Export Stored Data")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    filters_meta = {"include_demo": include_demo, "categories": sel_cats, "difficulties": sel_diffs}

    e1, e2, e3, e4 = st.columns(4)

    with e1:
        bm_csv = export_dataframe_csv(bm_df.drop(columns=["created_dt"], errors="ignore")) if not bm_df.empty else b""
        if st.download_button(
            "Benchmark Results (CSV)",
            data=bm_csv,
            file_name=f"benchmark_results_{stamp}.csv",
            mime="text/csv",
            disabled=bm_df.empty,
            use_container_width=True,
        ):
            db.log_export("csv_benchmark", f"benchmark_results_{stamp}.csv", len(bm_df), filters_meta)

    with e2:
        lb_csv = export_dataframe_csv(leaderboard_df) if not leaderboard_df.empty else b""
        if st.download_button(
            "Leaderboard (CSV)",
            data=lb_csv,
            file_name=f"leaderboard_{stamp}.csv",
            mime="text/csv",
            disabled=leaderboard_df.empty,
            use_container_width=True,
        ):
            db.log_export("csv_leaderboard", f"leaderboard_{stamp}.csv", len(leaderboard_df), filters_meta)

    with e3:
        eval_payload = {
            "generated_at_utc": stamp,
            "filters": filters_meta,
            "human_evaluations": human_evals,
            "ai_judge_evaluations": judge_evals,
        }
        eval_json = export_json_bytes(eval_payload)
        if st.download_button(
            "Evaluations (JSON)",
            data=eval_json,
            file_name=f"evaluations_{stamp}.json",
            mime="application/json",
            use_container_width=True,
        ):
            db.log_export("json_evaluations", f"evaluations_{stamp}.json", len(human_evals) + len(judge_evals), filters_meta)

    with e4:
        summary_stats = {
            "Generated (UTC)": stamp,
            "Includes Demo Data": "Yes" if include_demo else "No",
            "Benchmark Results Count": len(bm_df),
            "Models Ranked": len(leaderboard_df),
            "Human Evaluations": len(human_evals),
            "AI Judge Evaluations": len(judge_evals),
        }
        cat_df = (
            bm_df.groupby(["category", "model_name"], as_index=False)["final_score"].mean().round(2)
            if not bm_df.empty and "final_score" in bm_df.columns
            else pd.DataFrame()
        )
        import json as _json

        pdf_bytes = _cached_pdf_bytes(
            title="Multi-Model AI Coding & Evaluation Report",
            summary_items=tuple((k, str(v)) for k, v in summary_stats.items()),
            lb_json=leaderboard_df.to_json() if not leaderboard_df.empty else "",
            cat_json=cat_df.to_json() if not cat_df.empty else "",
            insights_json=_json.dumps(insights, default=str),
            notes="Actual stored SQLite records. Measured metrics and subjective ratings are strictly separated.",
        )
        if st.download_button(
            "Detailed Report (PDF)",
            data=pdf_bytes,
            file_name=f"ai_benchmark_report_{stamp}.pdf",
            mime="application/pdf",
            use_container_width=True,
            type="primary",
        ):
            db.log_export("pdf_report", f"ai_benchmark_report_{stamp}.pdf", len(bm_df), filters_meta)

    # Export History Log
    st.markdown("### Export History")
    hist = db.list_export_history(limit=50)
    if not hist:
        st.caption("No exports logged yet.")
    else:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Type": h["export_type"],
                        "Filename": h["filename"],
                        "Records": h["record_count"],
                        "Timestamp": format_timestamp(h["created_at"]),
                    }
                    for h in hist
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
