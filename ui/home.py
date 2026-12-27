"""Home / Platform Overview page."""

from __future__ import annotations

import streamlit as st

from benchmarks.dataset import DATASET_ID
from config import APP_NAME, AppConfig
from database.db import DatabaseManager
from evaluation.code_executor import check_docker_availability
from models.model_registry import ModelRegistry
from utils.helpers import format_timestamp


def render_home_page(
    db: DatabaseManager,
    registry: ModelRegistry,
    config: AppConfig,
    is_demo_mode: bool,
) -> None:
    st.markdown(
        f"""
        <div class="hero-header">
            <div class="hero-title">{APP_NAME}</div>
            <div class="hero-sub">
                Production-minded AI coding evaluation &amp; benchmarking platform — compare GroqCloud models
                concurrently across a 100-question dataset with static analysis, isolated Docker testing,
                blind human rating, AI-as-a-Judge, analytics, and exportable PDF/CSV/JSON reports.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    counts = db.get_summary_counts(include_demo=True)
    ds_stats = db.get_benchmark_dataset_stats(DATASET_ID)
    docker = check_docker_availability()
    db_ok, db_msg = db.check_integrity()

    # KPI Strip
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Benchmark Dataset", f"{ds_stats['total']} Qs", f"{ds_stats['testable']} auto-testable")
    k2.metric("Benchmark Runs", f"{counts['benchmark_runs']}")
    k3.metric("Benchmark Results", f"{counts['benchmark_results']}")
    k4.metric("Playground Prompts", f"{counts['prompts']}")
    k5.metric("AI Judge Evals", f"{counts['judge_evals']}")

    # Quick Navigation Cards
    st.markdown("### Quick Actions")
    a1, a2, a3, a4 = st.columns(4)
    with a1:
        with st.container(border=True):
            st.markdown("**AI Playground**")
            st.caption("Compare models side by side on any ad-hoc coding prompt or 16 curated tasks.")
            if st.button("Open Playground", use_container_width=True, key="home_go_pg"):
                st.session_state["nav_page"] = "AI Playground"
                st.rerun()
    with a2:
        with st.container(border=True):
            st.markdown("**Benchmark Center**")
            st.caption("Run structured benchmarks across 100 questions with pause/resume controls.")
            if st.button("Launch Benchmark", use_container_width=True, type="primary", key="home_go_bm"):
                st.session_state["nav_page"] = "Benchmark Center"
                st.rerun()
    with a3:
        with st.container(border=True):
            st.markdown("**Model Leaderboard**")
            st.caption("Rank models by final score, test pass rate, latency, and estimated cost.")
            if st.button("View Leaderboard", use_container_width=True, key="home_go_lb"):
                st.session_state["nav_page"] = "Model Leaderboard"
                st.rerun()
    with a4:
        with st.container(border=True):
            st.markdown("**Reports & Exports**")
            st.caption("Generate executive model comparison reports and download CSV, JSON, or PDF.")
            if st.button("Open Reports", use_container_width=True, key="home_go_rep"):
                st.session_state["nav_page"] = "Reports"
                st.rerun()

    # System Readiness Panel
    st.markdown("### Platform Readiness")
    r1, r2, r3, r4 = st.columns(4)
    with r1:
        with st.container(border=True):
            st.markdown("**GroqCloud API**")
            if is_demo_mode:
                st.warning("Demo Mode (Mock)")
            elif config.has_groq_api_key:
                st.success("API Key Configured")
            else:
                st.error("API Key Missing")
    with r2:
        with st.container(border=True):
            st.markdown("**SQLite Database**")
            if db_ok:
                st.success(f"Healthy (v{max(db.get_schema_versions() or [1])})")
            else:
                st.error(db_msg)
    with r3:
        with st.container(border=True):
            st.markdown("**Docker Code Sandbox**")
            if docker.available:
                st.success("Isolation Active")
            else:
                st.warning("Disabled (No Docker)")
    with r4:
        with st.container(border=True):
            st.markdown("**Enabled Models**")
            enabled = registry.list_models(enabled_only=True)
            st.info(f"{len(enabled)} model(s) active")

    # Dataset Breakdown & Recent Runs
    c1, c2 = st.columns([1.2, 1.8])
    with c1:
        st.markdown("### 100-Question Dataset Coverage")
        for cat, cnt in ds_stats.get("by_category", {}).items():
            st.write(f"- **{cat}**: {cnt} questions")
        st.caption(
            "Difficulty split: "
            + " · ".join(f"{d}: {c}" for d, c in ds_stats.get("by_difficulty", {}).items())
        )
    with c2:
        st.markdown("### Recent Benchmark Runs")
        runs = db.list_benchmark_runs(include_demo=True, limit=5)
        if not runs:
            st.info("No benchmark runs executed yet. Head to **Benchmark Center** to launch your first run.")
        else:
            for run in runs:
                mode_tag = "[DEMO]" if run.get("is_demo") else "[LIVE]"
                st.markdown(
                    f"- **{run['name']}** `{run['run_id']}` {mode_tag} — "
                    f"`{run['status'].upper()}` · {run['completed_tasks']}/{run['total_tasks']} tasks "
                    f"({run['failed_tasks']} failed) · {format_timestamp(run['created_at'])}"
                )
