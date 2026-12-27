"""Dedicated Model Leaderboard page with sample-size and confidence controls."""

from __future__ import annotations

import plotly.express as px
import streamlit as st

from benchmarks.dataset import BENCHMARK_CATEGORIES, DIFFICULTY_LEVELS
from database.db import DatabaseManager
from evaluation.metrics import (
    compute_benchmark_highlights,
    compute_benchmark_leaderboard,
    compute_model_leaderboard,
)


def render_leaderboard_page(db: DatabaseManager) -> None:
    st.markdown("## Model Leaderboard")
    st.caption(
        "Rankings reflect **actual completed benchmark data** only. Sample sizes (`N`) and confidence labels "
        "are displayed to avoid misleading rankings from small runs."
    )

    f1, f2, f3, f4 = st.columns([1.2, 1.2, 1.4, 1.2])
    with f1:
        include_demo = st.toggle("Include Demo Runs", value=False, key="lb_demo")
    with f2:
        min_samples = st.number_input("Minimum Completed Samples", min_value=1, max_value=100, value=1, step=1, key="lb_min_n")
    with f3:
        sel_cats = st.multiselect("Filter Categories", BENCHMARK_CATEGORIES, key="lb_cats")
    with f4:
        sel_diffs = st.multiselect("Filter Difficulties", DIFFICULTY_LEVELS, key="lb_diffs")

    bm_df = db.get_benchmark_results_dataframe(
        include_demo=include_demo,
        categories=sel_cats or None,
        difficulties=sel_diffs or None,
    )

    if bm_df.empty:
        pg_df = db.get_analytics_dataframe(include_demo=include_demo)
        st.info(
            "No completed **benchmark** records match the current filters. "
            "Run a benchmark from **Benchmark Center** to unlock full automated rankings."
        )
        if not pg_df.empty:
            st.markdown("### Playground Human-Evaluation Leaderboard (Supplemental)")
            st.dataframe(compute_model_leaderboard(pg_df), use_container_width=True, hide_index=True)
        return

    # Highlights Grid
    highlights = compute_benchmark_highlights(bm_df, min_samples=int(min_samples))
    if highlights:
        st.markdown("### Category & Metric Leaders")
        cols = st.columns(3)
        for idx, (label, info) in enumerate(highlights.items()):
            with cols[idx % 3]:
                with st.container(border=True):
                    st.caption(label)
                    st.markdown(f"**{info['model']}**")
                    st.metric("Score / Metric", info["value"], f"N={info['n']} ({info['confidence']})")

    # Overall Ranking Table
    st.markdown("### Overall Benchmark Ranking")
    board = compute_benchmark_leaderboard(bm_df, min_samples=int(min_samples))
    if board.empty:
        st.warning(f"No models meet the minimum threshold of **{min_samples}** completed sample(s). Lower the filter to view partial results.")
        return

    st.dataframe(board, use_container_width=True, hide_index=True)

    # Best Performance by Difficulty
    st.markdown("### Performance by Difficulty")
    ok = bm_df[(bm_df["status"] == "success")].dropna(subset=["final_score"])
    if not ok.empty:
        diff_agg = ok.groupby(["difficulty", "model_name"], as_index=False)["final_score"].mean()
        diff_agg["final_score"] = diff_agg["final_score"].round(2)
        fig = px.bar(
            diff_agg,
            x="difficulty",
            y="final_score",
            color="model_name",
            barmode="group",
            category_orders={"difficulty": DIFFICULTY_LEVELS},
            color_discrete_sequence=["#6366f1", "#38bdf8", "#10b981", "#f59e0b"],
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(17,24,39,0.55)",
            yaxis_title="Avg Final Score (/100)",
            xaxis_title="",
        )
        fig.update_yaxes(range=[0, 105])
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.caption("Insufficient scored records for difficulty comparison.")

    st.caption(
        "**Confidence Scale**: `Low (small N)` < 10 samples · `Moderate` 10–29 samples · `High` ≥ 30 samples. "
        "Final score normalizes only available metrics and never treats missing metrics as 0 or 100."
    )
