"""Evaluation History page: prompt history, human ratings, Blind Evaluation, and AI-as-a-Judge."""

from __future__ import annotations

import uuid

import pandas as pd
import streamlit as st

from config import AppConfig, TASK_CATEGORIES
from database.db import DatabaseManager
from evaluation.ai_judge import run_ai_judge
from evaluation.evaluator import calculate_overall_score
from evaluation.scoring import assign_blind_labels
from models.base import BaseModelProvider
from models.model_registry import ModelRegistry
from ui.comparison import render_comparison_view
from utils.helpers import format_cost, format_latency, format_score, format_timestamp, truncate_text


def render_history_page(
    db: DatabaseManager,
    registry: ModelRegistry,
    config: AppConfig,
    provider: BaseModelProvider | None = None,
) -> None:
    st.markdown("## Evaluation History")
    st.caption(
        "Browse saved comparisons, conduct **blind randomized evaluations** to reduce bias, "
        "and run optional **AI-as-a-Judge** assessments with strict JSON validation."
    )

    tab_prompts, tab_evals, tab_blind, tab_judge = st.tabs([
        "Prompt & Comparison History",
        "Saved Human Evaluations",
        "Blind Evaluation (Bias-Reduced)",
        "AI-as-a-Judge",
    ])

    with tab_prompts:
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
        else:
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
                    if b1.button("Reopen in Playground", key=f"reopen_{pid}", type="primary", use_container_width=True):
                        st.session_state["active_prompt_id"] = pid
                        st.session_state["active_test_spec"] = None
                        st.session_state["nav_page"] = "AI Playground"
                        st.rerun()
                    if b2.button("Delete Record", key=f"delete_{pid}", use_container_width=True):
                        db.delete_prompt(pid)
                        if st.session_state.get("active_prompt_id") == pid:
                            st.session_state["active_prompt_id"] = None
                        st.rerun()
                    responses = db.get_responses_for_prompt(pid)
                    render_comparison_view(prompt=p, responses=responses, db=db, config=config, test_spec=None, key_prefix=f"hist_{pid}")

    with tab_evals:
        include_demo_ev = st.checkbox("Include Demo evaluations", value=True, key="hist_ev_demo")
        evals = db.list_evaluations(include_demo=include_demo_ev, limit=300)
        if not evals:
            st.info("No human evaluations have been saved yet.")
        else:
            rows = [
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
                    "Feedback": truncate_text(ev.get("feedback", ""), 80),
                    "Updated": format_timestamp(ev.get("updated_at")),
                }
                for ev in evals
            ]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

            avg_df = pd.DataFrame(evals).groupby("model_name", as_index=False)["overall_score"].mean().sort_values("overall_score", ascending=False)
            avg_df["overall_score"] = avg_df["overall_score"].apply(format_score)
            avg_df.columns = ["Model", "Average Overall Score"]
            st.markdown("#### Average Human Scores Summary")
            st.dataframe(avg_df, use_container_width=True, hide_index=True)

    with tab_blind:
        st.caption(
            "Model identities are **hidden** and response order is **randomized** to eliminate brand/position bias. "
            "Identities are revealed only after you submit ratings."
        )
        prompts_for_blind = db.list_prompts(include_demo=True, limit=50)
        eligible = [p for p in prompts_for_blind if p.get("success_count", 0) >= 2]
        if not eligible:
            st.info("Submit a prompt to at least 2 models in **AI Playground** to start a blind evaluation session.")
        else:
            p_map = {f"#{p['id']} [{p['task_category']}] {truncate_text(p['content'], 65)}": p for p in eligible}
            chosen_lbl = st.selectbox("Select Comparison to Evaluate Blindly", list(p_map.keys()), key="blind_pick")
            chosen_p = p_map[chosen_lbl]
            pid = int(chosen_p["id"])

            if st.button("Start / Reshuffle Blind Session", key="blind_start_btn"):
                resps = [r for r in db.get_responses_for_prompt(pid) if r["status"] == "success" and r.get("response_content")]
                shuffled = assign_blind_labels(resps)
                st.session_state["blind_session"] = {
                    "session_id": f"blind-{uuid.uuid4().hex[:8]}",
                    "prompt_id": pid,
                    "prompt_text": chosen_p["content"],
                    "items": shuffled,
                    "revealed": False,
                }

            session = st.session_state.get("blind_session")
            if session and session["prompt_id"] == pid:
                st.markdown("**Task:**")
                st.info(session["prompt_text"])
                items = session["items"]
                cols = st.columns(min(len(items), 3))
                for idx, item in enumerate(items):
                    with cols[idx % len(cols)]:
                        heading = f"**{item['blind_label']}**"
                        if session.get("revealed"):
                            heading += f" — Revealed: `{item['model_name']}`"
                        st.markdown(heading)
                        with st.container(border=True, height=340):
                            st.markdown(item["response_content"])
                        if not session.get("revealed"):
                            c_v = st.slider("Correctness", 1, 10, 7, key=f"bl_c_{session['session_id']}_{idx}")
                            q_v = st.slider("Code Quality", 1, 10, 7, key=f"bl_q_{session['session_id']}_{idx}")
                            cl_v = st.slider("Clarity", 1, 10, 7, key=f"bl_cl_{session['session_id']}_{idx}")
                            u_v = st.slider("Usefulness", 1, 10, 7, key=f"bl_u_{session['session_id']}_{idx}")
                            fb = st.text_input("Notes", key=f"bl_fb_{session['session_id']}_{idx}")
                            if st.button(f"Submit Rating for {item['blind_label']}", key=f"bl_sub_{session['session_id']}_{idx}"):
                                overall = calculate_overall_score(c_v, q_v, cl_v, u_v)
                                db.save_blind_evaluation(
                                    session_id=session["session_id"],
                                    target_type="response",
                                    target_id=int(item["id"]),
                                    blind_label=item["blind_label"],
                                    display_order=int(item["display_order"]),
                                    correctness=c_v,
                                    code_quality=q_v,
                                    clarity=cl_v,
                                    usefulness=u_v,
                                    overall_score=overall,
                                    feedback=fb,
                                )
                                st.success(f"Saved blind rating ({overall:.2f}/10) for {item['blind_label']}.")

                if len(items) >= 2 and not session.get("revealed"):
                    st.markdown("#### Pairwise A vs B Winner Vote")
                    left_item, right_item = items[0], items[1]
                    pw_notes = st.text_input("Optional pairwise rationale", key=f"pw_notes_{session['session_id']}")
                    pw1, pw2, pw3 = st.columns(3)
                    if pw1.button(f"{left_item['blind_label']} Wins", key=f"pw_l_{session['session_id']}", use_container_width=True):
                        db.save_pairwise_vote(session["session_id"], pid, int(left_item["id"]), int(right_item["id"]), int(left_item["id"]), False, pw_notes)
                        st.success(f"Recorded pairwise vote: {left_item['blind_label']} won.")
                    if pw2.button("Tie", key=f"pw_t_{session['session_id']}", use_container_width=True):
                        db.save_pairwise_vote(session["session_id"], pid, int(left_item["id"]), int(right_item["id"]), None, True, pw_notes)
                        st.success("Recorded pairwise vote: Tie.")
                    if pw3.button(f"{right_item['blind_label']} Wins", key=f"pw_r_{session['session_id']}", use_container_width=True):
                        db.save_pairwise_vote(session["session_id"], pid, int(left_item["id"]), int(right_item["id"]), int(right_item["id"]), False, pw_notes)
                        st.success(f"Recorded pairwise vote: {right_item['blind_label']} won.")

                if st.button("Reveal Model Identities", type="primary", key="blind_reveal"):
                    session["revealed"] = True
                    st.rerun()

        prev_blind = db.list_blind_evaluations(limit=50)
        if prev_blind:
            st.markdown("#### Recent Blind Evaluations")
            st.dataframe(pd.DataFrame(prev_blind)[["session_id", "blind_label", "display_order", "overall_score", "feedback", "created_at"]], use_container_width=True, hide_index=True)
        prev_pw = db.list_pairwise_votes(limit=50)
        if prev_pw:
            st.markdown("#### Recent Pairwise Votes")
            st.dataframe(pd.DataFrame(prev_pw)[["session_id", "prompt_id", "left_model_name", "right_model_name", "winner_model_name", "is_tie", "notes", "created_at"]], use_container_width=True, hide_index=True)

    with tab_judge:
        st.caption(
            "AI-as-a-Judge scores responses blindly using a structured JSON schema validated by Pydantic. "
            "Judge scores are **kept strictly separate** from human evaluations and measured test metrics."
        )
        enabled_models = registry.list_models(enabled_only=True)
        default_judge_key = db.get_setting("judge_model_key", enabled_models[0].key if enabled_models else "")
        j_map = {f"{m.name} ({m.model_id})": m for m in enabled_models}
        j_labels = list(j_map.keys())
        default_idx = next((i for i, lbl in enumerate(j_labels) if j_map[lbl].key == default_judge_key), 0)

        if provider is None or provider.provider_name == "demo":
            st.warning("AI-as-a-Judge is disabled in Demo Mode to prevent fabricating judge evaluations.")
        elif not config.has_groq_api_key:
            st.error("GROQ_API_KEY is required for AI-as-a-Judge.")
        elif j_labels:
            judge_label = st.selectbox("Evaluator (Judge) Model", j_labels, index=default_idx, key="judge_pick_model")
            judge_model = j_map[judge_label]

            target_source = st.radio(
                "Response Source",
                options=["Benchmark Result", "Playground Response"],
                horizontal=True,
                key="judge_target_src",
            )
            if target_source == "Benchmark Result":
                bm_results = [r for r in db.list_benchmark_results(include_demo=False, limit=150) if r["status"] == "success"]
                if bm_results:
                    r_opts = {f"BM #{r['id']} {r['question_id']} — {r['model_name']}": r for r in bm_results}
                    sel_r_lbl = st.selectbox("Select Benchmark Result to Judge", list(r_opts.keys()), key="judge_pick_res")
                    sel_r = r_opts[sel_r_lbl]

                    if st.button("Run Blind AI Judge Evaluation", type="primary", key="judge_run_btn"):
                        test_summary = None
                        if sel_r.get("tests_executed"):
                            test_summary = (
                                f"Passed: {sel_r.get('passed_count', 0)}, Failed: {sel_r.get('failed_count', 0)} "
                                f"({sel_r.get('test_pass_rate', 0):.1f}% pass rate)."
                            )
                        with st.spinner(f"Judging with {judge_model.name}..."):
                            try:
                                validated, meta = run_ai_judge(
                                    provider=provider,
                                    judge_model=judge_model,
                                    question=sel_r.get("question_prompt") or sel_r["question_id"],
                                    response_content=sel_r["response_content"],
                                    expected_behavior=sel_r.get("expected_behavior") or "",
                                    test_summary=test_summary,
                                    blind_label="Response A",
                                )
                                db.save_ai_judge_evaluation(
                                    {
                                        "target_type": "benchmark_result",
                                        "target_id": sel_r["id"],
                                        "run_id": sel_r["run_id"],
                                        "question_id": sel_r["question_id"],
                                        "evaluated_model_id": sel_r["model_id"],
                                        "evaluated_model_name": sel_r["model_name"],
                                        "judge_model_id": meta["judge_model_id"],
                                        "judge_provider": meta["judge_provider"],
                                        "blind_label": "Response A",
                                        "correctness": validated.correctness,
                                        "completeness": validated.completeness,
                                        "code_quality": validated.code_quality,
                                        "logical_consistency": validated.logical_consistency,
                                        "clarity": validated.clarity,
                                        "instruction_adherence": validated.instruction_adherence,
                                        "overall_score": validated.overall_score,
                                        "reliability_findings": validated.reliability_findings,
                                        "explanation": validated.explanation,
                                        "raw_json": meta["raw_json"],
                                        "test_results_provided": meta["test_results_provided"],
                                        "is_demo": False,
                                    }
                                )
                                db.recompute_benchmark_final_scores(run_id=sel_r["run_id"])
                                st.success(f"Validated AI Judge evaluation saved (**{validated.overall_score:.2f}/10**) and final score recomputed.")
                                st.rerun()
                            except Exception as exc:
                                st.error(f"AI Judge evaluation failed: {exc}")
                else:
                    st.info("Run a **live** benchmark in **Benchmark Center** to judge saved benchmark responses.")
            else:
                pg_prompts = db.list_prompts(include_demo=False, limit=50)
                pg_items = []
                for p in pg_prompts:
                    for r in db.get_responses_for_prompt(int(p["id"])):
                        if r["status"] == "success" and r.get("response_content"):
                            pg_items.append((p, r))
                if pg_items:
                    p_opts = {f"Prompt #{p['id']} ({p['task_category']}) — {r['model_name']} [Resp #{r['id']}]": (p, r) for p, r in pg_items}
                    sel_p_lbl = st.selectbox("Select Playground Response to Judge", list(p_opts.keys()), key="judge_pick_pg")
                    sel_p, sel_resp = p_opts[sel_p_lbl]
                    if st.button("Judge Playground Response", type="primary", key="judge_pg_btn"):
                        with st.spinner(f"Judging with {judge_model.name}..."):
                            try:
                                validated, meta = run_ai_judge(
                                    provider=provider,
                                    judge_model=judge_model,
                                    question=sel_p["content"],
                                    response_content=sel_resp["response_content"],
                                    blind_label="Response A",
                                )
                                db.save_ai_judge_evaluation(
                                    {
                                        "target_type": "response",
                                        "target_id": sel_resp["id"],
                                        "prompt_id": sel_p["id"],
                                        "evaluated_model_id": sel_resp["model_id"],
                                        "evaluated_model_name": sel_resp["model_name"],
                                        "judge_model_id": meta["judge_model_id"],
                                        "judge_provider": meta["judge_provider"],
                                        "blind_label": "Response A",
                                        "correctness": validated.correctness,
                                        "completeness": validated.completeness,
                                        "code_quality": validated.code_quality,
                                        "logical_consistency": validated.logical_consistency,
                                        "clarity": validated.clarity,
                                        "instruction_adherence": validated.instruction_adherence,
                                        "overall_score": validated.overall_score,
                                        "reliability_findings": validated.reliability_findings,
                                        "explanation": validated.explanation,
                                        "raw_json": meta["raw_json"],
                                        "test_results_provided": False,
                                        "is_demo": False,
                                    }
                                )
                                st.success(f"Validated Playground AI Judge evaluation saved: **{validated.overall_score:.2f}/10**")
                                st.rerun()
                            except Exception as exc:
                                st.error(f"AI Judge evaluation failed: {exc}")
                else:
                    st.info("Submit a live prompt in **AI Playground** first.")

        saved_judges = db.list_ai_judge_evaluations(include_demo=True, limit=100)
        if saved_judges:
            st.markdown("#### Saved AI Judge Evaluations")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Question": j.get("question_id") or f"Prompt #{j.get('prompt_id')}",
                            "Candidate": j.get("evaluated_model_name"),
                            "Judge": j.get("judge_model_id"),
                            "Overall": j.get("overall_score"),
                            "Correct": j.get("correctness"),
                            "Complete": j.get("completeness"),
                            "Quality": j.get("code_quality"),
                            "Logic": j.get("logical_consistency"),
                            "Clarity": j.get("clarity"),
                            "Reliability Findings": "; ".join(j.get("reliability_findings") or []) or "None",
                            "Explanation": truncate_text(j.get("explanation", ""), 90),
                            "Created": format_timestamp(j.get("created_at")),
                        }
                        for j in saved_judges
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
