"""Interactive Analytics Dashboard with all 10 benchmark & playground charts."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from benchmarks.dataset import BENCHMARK_CATEGORIES, DIFFICULTY_LEVELS
from database.db import DatabaseManager
from evaluation.metrics import (
    compute_benchmark_leaderboard,
    compute_model_leaderboard,
)
from utils.helpers import format_cost, format_tokens

_PLOT_COLORS = ["#6366f1", "#38bdf8", "#10b981", "#f59e0b", "#ec4899", "#a855f7"]


def _style_fig(fig: go.Figure, title: str, yaxis_title: str = "") -> go.Figure:
    fig.update_layout(
        title=title,
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(17,24,39,0.55)",
        font=dict(color="#e2e8f0"),
        title_font=dict(size=14),
        margin=dict(l=30, r=20, t=48, b=45),
        legend=dict(orientation="h", yanchor="bottom", y=-0.32, xanchor="center", x=0.5),
        yaxis_title=yaxis_title,
        xaxis_title="",
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(148,163,184,0.15)")
    return fig


def render_dashboard_page(db: DatabaseManager) -> None:
    st.markdown("## Analytics Dashboard")
    st.caption("All charts are generated from actual stored SQLite benchmark and playground records.")

    # Filters Panel
    runs = db.list_benchmark_runs(include_demo=True, limit=100)
    run_map = {f"{r['name']} ({r['run_id']})": r["run_id"] for r in runs}

    with st.expander("Dashboard Filters", expanded=True):
        f1, f2, f3, f4 = st.columns([1.2, 1.4, 1.2, 1.4])
        with f1:
            include_demo = st.toggle("Include Demo Data", value=False, key="dash_inc_demo")
        with f2:
            sel_cats = st.multiselect("Categories", BENCHMARK_CATEGORIES, key="dash_cats")
        with f3:
            sel_diffs = st.multiselect("Difficulties", DIFFICULTY_LEVELS, key="dash_diffs")
        with f4:
            sel_runs = st.multiselect("Benchmark Runs", list(run_map.keys()), key="dash_runs")

        d1, d2, d3 = st.columns([1.2, 1.2, 2.0])
        with d1:
            date_from = st.date_input("From Date", value=None, key="dash_from")
        with d2:
            date_to = st.date_input("To Date", value=None, key="dash_to")
        with d3:
            dynamic_models = db.get_all_model_names(include_demo=include_demo)
            sel_models = st.multiselect("Models (optional filter)", options=dynamic_models, key="dash_models")

    bm_df = db.get_benchmark_results_dataframe(
        include_demo=include_demo,
        run_ids=[run_map[r] for r in sel_runs] if sel_runs else None,
        categories=sel_cats or None,
        difficulties=sel_diffs or None,
        date_from=date_from.isoformat() if date_from else None,
        date_to=date_to.isoformat() if date_to else None,
    )
    pg_df = db.get_analytics_dataframe(
        include_demo=include_demo,
        date_from=date_from.isoformat() if date_from else None,
        date_to=date_to.isoformat() if date_to else None,
    )
    if sel_models:
        if not bm_df.empty:
            bm_df = bm_df[bm_df["model_name"].isin(sel_models)]
        if not pg_df.empty:
            pg_df = pg_df[pg_df["model_name"].isin(sel_models)]
    if sel_cats and not pg_df.empty:
        pg_df = pg_df[pg_df["task_category"].isin(sel_cats)]

    if bm_df.empty and pg_df.empty:
        st.info(
            "No records match your current filters.\n\n"
            "Run a benchmark in **Benchmark Center** or submit a prompt in **AI Playground** "
            "to populate interactive charts."
        )
        return

    # Unified dataset source for speed/tokens/cost charts (prefer benchmark results, show playground as supplemental)
    metric_df = bm_df if not bm_df.empty else pg_df
    source_label = "Benchmark Results" if not bm_df.empty else "Playground Responses"
    st.caption(f"Speed, token, and cost metrics currently displaying: **{source_label}** ({len(metric_df):,} rows).")

    bm_board = compute_benchmark_leaderboard(bm_df, min_samples=1) if not bm_df.empty else pd.DataFrame()
    pg_board = compute_model_leaderboard(pg_df) if not pg_df.empty else pd.DataFrame()

    # KPI Row
    total_tokens = metric_df["total_tokens"].dropna().sum() if not metric_df["total_tokens"].dropna().empty else None
    total_cost = metric_df["estimated_cost"].dropna().sum() if not metric_df["estimated_cost"].dropna().empty else None
    avg_lat = metric_df["latency_seconds"].dropna().mean() if not metric_df["latency_seconds"].dropna().empty else None

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Benchmark Rows", f"{len(bm_df):,}")
    k2.metric("Playground Rows", f"{len(pg_df):,}")
    k3.metric("Avg Latency", f"{avg_lat:.2f}s" if avg_lat is not None and pd.notna(avg_lat) else "N/A")
    k4.metric("Measured Tokens", format_tokens(int(total_tokens)) if total_tokens is not None else "N/A")
    k5.metric("Est. Total Cost", format_cost(float(total_cost)) if total_cost is not None else "N/A")

    if not bm_df.empty and "score_weight_coverage" in bm_df.columns:
        avg_cov = bm_df["score_weight_coverage"].dropna().mean()
        if pd.notna(avg_cov):
            st.caption(f"Average Final Score **Weight Coverage**: **{avg_cov:.1f}%** (missing metrics are never treated as 0 or 100).")

    # 1 & 2: Overall Model Performance + Test Pass Rate
    c1, c2 = st.columns(2)
    with c1:
        if not bm_board.empty and not bm_board["Final Score (/100)"].dropna().empty:
            fig = px.bar(bm_board.dropna(subset=["Final Score (/100)"]), x="Model", y="Final Score (/100)", color="Model", text="Final Score (/100)", color_discrete_sequence=_PLOT_COLORS)
            fig.update_traces(texttemplate="%{text:.1f}", textposition="outside")
            fig.update_yaxes(range=[0, 110])
            st.plotly_chart(_style_fig(fig, "1. Overall Model Performance (Final /100)", "Score / 100"), use_container_width=True)
        else:
            st.info("1. Overall Model Performance will appear after benchmark runs complete.")

    with c2:
        if not bm_board.empty and not bm_board["Test Pass Rate (%)"].dropna().empty:
            fig = px.bar(bm_board.dropna(subset=["Test Pass Rate (%)"]), x="Model", y="Test Pass Rate (%)", color="Model", text="Test Pass Rate (%)", color_discrete_sequence=_PLOT_COLORS)
            fig.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
            fig.update_yaxes(range=[0, 110])
            st.plotly_chart(_style_fig(fig, "2. Automated Test Pass Rate Comparison", "Pass %"), use_container_width=True)
        else:
            st.info("2. Test Pass Rate requires Docker-isolated test execution (currently N/A when Docker is disabled).")

    # 3 & 4: Human Evaluation Comparison + AI Judge Score Comparison
    c3, c4 = st.columns(2)
    with c3:
        if not pg_board.empty and not pg_board["Avg Score"].dropna().empty:
            fig = px.bar(pg_board.dropna(subset=["Avg Score"]), x="Model", y="Avg Score", color="Model", text="Avg Score", color_discrete_sequence=_PLOT_COLORS)
            fig.update_traces(texttemplate="%{text:.2f}", textposition="outside")
            fig.update_yaxes(range=[0, 11])
            st.plotly_chart(_style_fig(fig, "3. Human Evaluation Comparison (/10)", "Avg Human Score"), use_container_width=True)
        else:
            st.info("3. Save human evaluations in AI Playground or History to populate this chart.")

    with c4:
        judge_rows = db.list_ai_judge_evaluations(include_demo=include_demo, limit=500)
        if judge_rows:
            j_df = pd.DataFrame(judge_rows).dropna(subset=["overall_score", "evaluated_model_name"])
            if not j_df.empty:
                j_agg = j_df.groupby("evaluated_model_name", as_index=False)["overall_score"].mean().round(2)
                fig = px.bar(j_agg, x="evaluated_model_name", y="overall_score", color="evaluated_model_name", text="overall_score", color_discrete_sequence=_PLOT_COLORS)
                fig.update_traces(texttemplate="%{text:.2f}", textposition="outside")
                fig.update_yaxes(range=[0, 11])
                st.plotly_chart(_style_fig(fig, "4. AI Judge Score Comparison (/10 — Subjective)", "Avg Judge Score"), use_container_width=True)
            else:
                st.info("4. Run AI-as-a-Judge evaluations in Evaluation History.")
        else:
            st.info("4. No AI-as-a-Judge evaluations recorded yet.")

    # 5 & 6: Average Response Time + Token Consumption
    c5, c6 = st.columns(2)
    with c5:
        lat_ok = metric_df[metric_df["status"] == "success"].dropna(subset=["latency_seconds"])
        if not lat_ok.empty:
            lat_agg = lat_ok.groupby("model_name", as_index=False)["latency_seconds"].mean().round(2)
            fig = px.bar(lat_agg, x="model_name", y="latency_seconds", color="model_name", text="latency_seconds", color_discrete_sequence=_PLOT_COLORS)
            fig.update_traces(texttemplate="%{text:.2f}s", textposition="outside")
            st.plotly_chart(_style_fig(fig, "5. Average Response Time (Lower is Faster)", "Seconds"), use_container_width=True)
        else:
            st.info("5. No latency measurements available.")

    with c6:
        tok_ok = metric_df.dropna(subset=["input_tokens", "output_tokens"], how="all")
        if not tok_ok.empty:
            tok_agg = tok_ok.groupby("model_name", as_index=False)[["input_tokens", "output_tokens"]].sum()
            tok_long = tok_agg.melt(id_vars=["model_name"], var_name="Type", value_name="Tokens")
            tok_long["Type"] = tok_long["Type"].replace({"input_tokens": "Input", "output_tokens": "Output"})
            fig = px.bar(tok_long, x="model_name", y="Tokens", color="Type", barmode="stack", color_discrete_sequence=["#38bdf8", "#6366f1"])
            st.plotly_chart(_style_fig(fig, "6. Measured Token Consumption", "Tokens"), use_container_width=True)
        else:
            st.info("6. Measured token counts unavailable (Demo runs or missing metadata).")

    # 7 & 8: Estimated API Cost + Category-Wise Performance
    c7, c8 = st.columns(2)
    with c7:
        cost_ok = metric_df.dropna(subset=["estimated_cost"])
        if not cost_ok.empty:
            cost_agg = cost_ok.groupby("model_name", as_index=False)["estimated_cost"].sum()
            fig = px.bar(cost_agg, x="model_name", y="estimated_cost", color="model_name", text="estimated_cost", color_discrete_sequence=_PLOT_COLORS)
            fig.update_traces(texttemplate="$%{text:.6f}", textposition="outside")
            st.plotly_chart(_style_fig(fig, "7. Estimated API Cost (USD)", "USD (Estimated)"), use_container_width=True)
        else:
            st.info("7. Estimated costs require measured token usage and configured pricing.")

    with c8:
        if not bm_df.empty and not bm_df["final_score"].dropna().empty:
            cat_agg = bm_df.dropna(subset=["final_score"]).groupby(["category", "model_name"], as_index=False)["final_score"].mean().round(2)
            fig = px.bar(cat_agg, x="category", y="final_score", color="model_name", barmode="group", color_discrete_sequence=_PLOT_COLORS)
            fig.update_yaxes(range=[0, 108])
            st.plotly_chart(_style_fig(fig, "8. Category-Wise Benchmark Performance", "Avg Score / 100"), use_container_width=True)
        elif not pg_df.empty and not pg_df["overall_score"].dropna().empty:
            cat_agg = pg_df.dropna(subset=["overall_score"]).groupby(["task_category", "model_name"], as_index=False)["overall_score"].mean().round(2)
            fig = px.bar(cat_agg, x="task_category", y="overall_score", color="model_name", barmode="group", color_discrete_sequence=_PLOT_COLORS)
            st.plotly_chart(_style_fig(fig, "8. Category-Wise Performance (Playground /10)", "Avg Score"), use_container_width=True)
        else:
            st.info("8. Category performance will populate after scored runs are saved.")

    # 9 & 10: Difficulty-Wise Performance + Historical Trends
    c9, c10 = st.columns(2)
    with c9:
        if not bm_df.empty and not bm_df["final_score"].dropna().empty:
            diff_agg = bm_df.dropna(subset=["final_score"]).groupby(["difficulty", "model_name"], as_index=False)["final_score"].mean().round(2)
            fig = px.bar(diff_agg, x="difficulty", y="final_score", color="model_name", barmode="group",
                         category_orders={"difficulty": DIFFICULTY_LEVELS}, color_discrete_sequence=_PLOT_COLORS)
            fig.update_yaxes(range=[0, 108])
            st.plotly_chart(_style_fig(fig, "9. Difficulty-Wise Performance", "Avg Score / 100"), use_container_width=True)
        else:
            st.info("9. Difficulty-wise performance appears after running benchmarks.")

    with c10:
        if not bm_df.empty and not bm_df["final_score"].dropna().empty:
            tr_agg = bm_df.dropna(subset=["final_score", "date"]).groupby(["date", "model_name"], as_index=False)["final_score"].mean().round(2)
            fig = px.line(tr_agg, x="date", y="final_score", color="model_name", markers=True, color_discrete_sequence=_PLOT_COLORS)
            fig.update_yaxes(range=[0, 108])
            st.plotly_chart(_style_fig(fig, "10. Historical Performance Trends", "Avg Score / 100"), use_container_width=True)
        elif not pg_df.empty and not pg_df["overall_score"].dropna().empty:
            tr_agg = pg_df.dropna(subset=["overall_score", "date"]).groupby(["date", "model_name"], as_index=False)["overall_score"].mean().round(2)
            fig = px.line(tr_agg, x="date", y="overall_score", color="model_name", markers=True, color_discrete_sequence=_PLOT_COLORS)
            st.plotly_chart(_style_fig(fig, "10. Historical Trends (Playground /10)", "Avg Score"), use_container_width=True)
        else:
            st.info("10. Trends populate as evaluations accumulate over time.")
