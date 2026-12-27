"""Interactive analytics dashboard powered by Pandas, Plotly, and SQLite."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from database.db import DatabaseManager
from evaluation.metrics import (
    compute_category_performance,
    compute_model_leaderboard,
    compute_token_summary,
    compute_trend_over_time,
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
        title_font=dict(size=15),
        margin=dict(l=30, r=20, t=50, b=40),
        legend=dict(orientation="h", yanchor="bottom", y=-0.3, xanchor="center", x=0.5),
        yaxis_title=yaxis_title,
        xaxis_title="",
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(148,163,184,0.15)")
    return fig


def render_dashboard_page(db: DatabaseManager) -> None:
    """Render the Analytics Dashboard page backed by real SQLite records."""
    st.markdown("## Analytics Dashboard")
    st.caption("All charts and rankings are computed directly from stored SQLite records.")

    col_f1, col_f2 = st.columns([1, 3])
    with col_f1:
        include_demo = st.toggle("Include Demo Mode records", value=False, key="dash_include_demo")

    df = db.get_analytics_dataframe(include_demo=include_demo)
    if df.empty:
        all_df = db.get_analytics_dataframe(include_demo=True)
        if not include_demo and not all_df.empty:
            st.info(
                "No **live** Groq API records exist yet. Toggle **Include Demo Mode records** above "
                "or submit a live prompt from the **Playground**."
            )
        else:
            st.info(
                "No evaluation or response data is stored yet.\n\n"
                "1. Open the **Playground** page.\n"
                "2. Submit a coding task to multiple models.\n"
                "3. Rate the responses under **Human Evaluation** to populate scores, rankings, and trends."
            )
        return

    # KPI summary row
    prompts_count = int(df["prompt_id"].nunique())
    responses_count = len(df)
    eval_df = df.dropna(subset=["overall_score"])
    eval_count = len(eval_df)
    avg_score = float(eval_df["overall_score"].mean()) if not eval_df.empty else None
    total_tokens = df["total_tokens"].dropna().sum() if not df["total_tokens"].dropna().empty else None
    total_cost = df["estimated_cost"].dropna().sum() if not df["estimated_cost"].dropna().empty else None

    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric("Prompts", f"{prompts_count:,}")
    k2.metric("Responses", f"{responses_count:,}")
    k3.metric("Evaluations", f"{eval_count:,}")
    k4.metric("Avg Score", f"{avg_score:.2f}/10" if avg_score is not None else "N/A")
    k5.metric("Measured Tokens", format_tokens(int(total_tokens)) if total_tokens is not None else "N/A")
    k6.metric("Est. Total Cost", format_cost(float(total_cost)) if total_cost is not None else "N/A")

    # Model ranking leaderboard
    leaderboard = compute_model_leaderboard(df)
    st.markdown("### Model Ranking Leaderboard")
    if not leaderboard.empty:
        st.dataframe(leaderboard, use_container_width=True, hide_index=True)

    # Row 1: Scores & Criteria
    c1, c2 = st.columns(2)
    with c1:
        scored = leaderboard.dropna(subset=["Avg Score"])
        if not scored.empty:
            fig = px.bar(
                scored,
                x="Model",
                y="Avg Score",
                color="Model",
                text="Avg Score",
                color_discrete_sequence=_PLOT_COLORS,
            )
            fig.update_traces(texttemplate="%{text:.2f}", textposition="outside")
            fig.update_yaxes(range=[0, 10.8])
            st.plotly_chart(_style_fig(fig, "Average Overall Evaluation Score (out of 10)", "Score"), use_container_width=True)
        else:
            st.info("Rate model responses in the Playground to view evaluation score comparisons.")

    with c2:
        if not scored.empty:
            criteria_long = scored.melt(
                id_vars=["Model"],
                value_vars=["Correctness", "Code Quality", "Clarity", "Usefulness"],
                var_name="Criterion",
                value_name="Score",
            )
            fig = px.bar(
                criteria_long,
                x="Criterion",
                y="Score",
                color="Model",
                barmode="group",
                color_discrete_sequence=_PLOT_COLORS,
            )
            fig.update_yaxes(range=[0, 10.8])
            st.plotly_chart(_style_fig(fig, "Criteria Score Comparison", "Average Score"), use_container_width=True)
        else:
            st.info("Criteria breakdown will appear once human evaluations are saved.")

    # Row 2: Latency & Token Consumption
    c3, c4 = st.columns(2)
    with c3:
        lat_df = leaderboard.dropna(subset=["Avg Latency (s)"])
        if not lat_df.empty:
            fig = px.bar(
                lat_df,
                x="Model",
                y="Avg Latency (s)",
                color="Model",
                text="Avg Latency (s)",
                color_discrete_sequence=_PLOT_COLORS,
            )
            fig.update_traces(texttemplate="%{text:.2f}s", textposition="outside")
            st.plotly_chart(_style_fig(fig, "Average Response Latency (Lower is Faster)", "Seconds"), use_container_width=True)
        else:
            st.info("No successful response latency data recorded yet.")

    with c4:
        token_summary = compute_token_summary(df)
        if not token_summary.empty:
            tok_long = token_summary.melt(
                id_vars=["model_name"],
                value_vars=["input_tokens", "output_tokens"],
                var_name="Token Type",
                value_name="Tokens",
            )
            tok_long["Token Type"] = tok_long["Token Type"].replace(
                {"input_tokens": "Input Tokens", "output_tokens": "Output Tokens"}
            )
            fig = px.bar(
                tok_long,
                x="model_name",
                y="Tokens",
                color="Token Type",
                barmode="stack",
                color_discrete_sequence=["#38bdf8", "#6366f1"],
            )
            st.plotly_chart(_style_fig(fig, "Measured Token Consumption by Model", "Tokens"), use_container_width=True)
        else:
            st.info("No measured API token metadata available (demo runs or responses without usage data).")

    # Row 3: Estimated Cost & Task Category Performance
    c5, c6 = st.columns(2)
    with c5:
        cost_df = leaderboard.dropna(subset=["Total Est. Cost ($)"])
        if not cost_df.empty:
            fig = px.bar(
                cost_df,
                x="Model",
                y="Total Est. Cost ($)",
                color="Model",
                text="Total Est. Cost ($)",
                color_discrete_sequence=_PLOT_COLORS,
            )
            fig.update_traces(texttemplate="$%{text:.6f}", textposition="outside")
            st.plotly_chart(_style_fig(fig, "Estimated Cumulative API Cost (USD)", "USD (Estimated)"), use_container_width=True)
        else:
            st.info("Estimated cost chart requires both measured token usage and configured model pricing.")

    with c6:
        cat_df = compute_category_performance(df)
        if not cat_df.empty:
            fig = px.bar(
                cat_df,
                x="task_category",
                y="avg_score",
                color="model_name",
                barmode="group",
                color_discrete_sequence=_PLOT_COLORS,
            )
            fig.update_yaxes(range=[0, 10.8])
            st.plotly_chart(_style_fig(fig, "Average Score by Task Category", "Avg Score"), use_container_width=True)
        else:
            st.info("Performance by task category will populate after evaluations are saved.")

    # Row 4: Historical Performance Trend
    st.markdown("### Historical Performance Trends")
    trend_df = compute_trend_over_time(df)
    if not trend_df.empty:
        fig = px.line(
            trend_df,
            x="date",
            y="avg_score",
            color="model_name",
            markers=True,
            color_discrete_sequence=_PLOT_COLORS,
        )
        fig.update_yaxes(range=[0, 10.8])
        st.plotly_chart(_style_fig(fig, "Daily Average Evaluation Score Over Time", "Avg Score"), use_container_width=True)
    else:
        st.info("Submit and evaluate prompts across runs to visualize performance trends over time.")
