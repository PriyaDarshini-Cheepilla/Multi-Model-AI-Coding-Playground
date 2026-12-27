"""Prompt, comparison, and evaluation history page."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from config import AppConfig, TASK_CATEGORIES
from database.db import DatabaseManager
from models.model_registry import ModelRegistry
from ui.comparison import render_comparison_view
from utils.helpers import format_cost, format_latency, format_score, format_timestamp, truncate_text


def render_history_page(
    db: DatabaseManager,
    registry: ModelRegistry,
    config: AppConfig,
) -> None:
    """Render searchable, filterable history of prompts, responses, and evaluations."""
    st.markdown("## History")
    st.caption("Browse, filter, inspect, or reopen previous multi-model comparisons and evaluations.")

    prompts_tab, evals_tab = st.tabs(["Prompt & Comparison History", "Saved Evaluations"])

    with prompts_tab:
        all_models = registry.list_models(enabled_only=False)
        model_options = {f"{m.name} ({m.model_id})": m.model_id for m in all_models}

        with st.expander("Filters", expanded=True):
            f1, f2, f3, f4 = st.columns([1.2, 1.2, 1.4, 1.2])
            with f1:
                date_from = st.date_input("From Date", value=None, key="hist_from")
            with f2:
                date_to = st.date_input("To Date", value=None, key="hist_to")
            with f3:
                selected_cats = st.multiselect("Task Categories", TASK_CATEGORIES, key="hist_cats")
            with f4:
                selected_model_labels = st.multiselect("Models", list(model_options.keys()), key="hist_models")

            s1, s2 = st.columns([3, 1])
            with s1:
                search_text = st.text_input("Search prompt text", placeholder="e.g. binary search, SQL, LRU cache...", key="hist_search")
            with s2:
                include_demo = st.checkbox("Include Demo runs", value=True, key="hist_demo")

        prompts = db.list_prompts(
            include_demo=include_demo,
            categories=selected_cats or None,
            date_from=date_from.isoformat() if date_from else None,
            date_to=date_to.isoformat() if date_to else None,
            model_ids=[model_options[label] for label in selected_model_labels] if selected_model_labels else None,
            limit=200,
        )

        if search_text and search_text.strip():
            q = search_text.strip().lower()
            prompts = [p for p in prompts if q in p["content"].lower() or q in p["task_category"].lower()]

        if not prompts:
            st.info("No saved prompt comparisons match your current filters.")
            return

        st.caption(f"Showing **{len(prompts)}** saved comparison(s).")

        for p in prompts:
            pid = int(p["id"])
            mode_tag = "[DEMO]" if p.get("is_demo") else "[LIVE]"
            title = (
                f"#{pid} {mode_tag} {p['task_category']} — {truncate_text(p['content'], 78)} "
                f"({p['success_count']}/{p['response_count']} OK, {p['evaluation_count']} rated) · {format_timestamp(p['created_at'])}"
            )
            with st.expander(title, expanded=False):
                b1, b2, _ = st.columns([1.2, 1.0, 3.0])
                with b1:
                    if st.button("Reopen in Playground", key=f"reopen_{pid}", type="primary", use_container_width=True):
                        st.session_state["active_prompt_id"] = pid
                        st.session_state["active_test_spec"] = None
                        st.session_state["nav_page"] = "Playground"
                        st.rerun()
                with b2:
                    if st.button("Delete Record", key=f"delete_{pid}", use_container_width=True):
                        db.delete_prompt(pid)
                        if st.session_state.get("active_prompt_id") == pid:
                            st.session_state["active_prompt_id"] = None
                        st.success(f"Deleted prompt #{pid}.")
                        st.rerun()

                responses = db.get_responses_for_prompt(pid)
                render_comparison_view(
                    prompt=p,
                    responses=responses,
                    db=db,
                    config=config,
                    test_spec=None,
                    key_prefix=f"hist_{pid}",
                )

    with evals_tab:
        include_demo_ev = st.checkbox("Include Demo evaluations", value=True, key="hist_ev_demo")
        evals = db.list_evaluations(include_demo=include_demo_ev, limit=300)
        if not evals:
            st.info("No human evaluations have been saved yet.")
            return

        rows = []
        for ev in evals:
            rows.append(
                {
                    "Prompt #": ev["prompt_id"],
                    "Category": ev["task_category"],
                    "Model": ev["model_name"],
                    "Mode": "DEMO" if ev.get("is_demo") else "LIVE",
                    "Overall": round(ev["overall_score"], 2),
                    "Correctness": round(ev["correctness"], 1),
                    "Quality": round(ev["code_quality"], 1),
                    "Clarity": round(ev["clarity"], 1),
                    "Usefulness": round(ev["usefulness"], 1),
                    "Latency": format_latency(ev.get("latency_seconds")),
                    "Est. Cost": format_cost(ev.get("estimated_cost")),
                    "Feedback": truncate_text(ev.get("feedback", ""), 90),
                    "Updated": format_timestamp(ev.get("updated_at")),
                }
            )
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        avg_by_model = (
            pd.DataFrame(evals)
            .groupby("model_name", as_index=False)["overall_score"]
            .mean()
            .sort_values("overall_score", ascending=False)
        )
        avg_by_model["overall_score"] = avg_by_model["overall_score"].apply(format_score)
        avg_by_model.columns = ["Model", "Average Overall Score"]
        st.markdown("#### Average Scores Summary")
        st.dataframe(avg_by_model, use_container_width=True, hide_index=True)
