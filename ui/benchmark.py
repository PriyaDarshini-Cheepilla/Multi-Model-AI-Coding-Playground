"""Benchmark Center: 100-question dataset explorer, runner, pause/cancel/resume, and results."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from benchmarks.dataset import (
    BENCHMARK_CATEGORIES,
    DATASET_ID,
    DIFFICULTY_LEVELS,
)
from benchmarks.engine import BenchmarkEngine
from config import AppConfig
from database.db import DatabaseManager
from evaluation.ai_judge import run_ai_judge
from evaluation.code_executor import check_docker_availability
from models.base import BaseModelProvider
from models.model_registry import ModelRegistry
from utils.helpers import format_cost, format_latency, format_timestamp, format_tokens


def render_benchmark_page(
    db: DatabaseManager,
    registry: ModelRegistry,
    provider: BaseModelProvider,
    config: AppConfig,
    is_demo_mode: bool,
) -> None:
    st.markdown("## Benchmark Center")
    st.caption(
        "Run structured, repeatable evaluations across the 100-question software engineering dataset "
        "with concurrency controls, rate-limit pacing, safe resume, and persistent SQLite storage."
    )

    if is_demo_mode:
        st.warning("**Demo Mode Active** — Benchmark runs executed right now will be labelled `[DEMO]` and excluded from Live views by default.")
    elif not config.has_groq_api_key:
        st.error("GROQ_API_KEY is missing. Configure `.env` or enable Demo Mode in Settings before running benchmarks.")

    tab_run, tab_runs, tab_dataset = st.tabs(["Run Benchmark", "Benchmark Runs & Results", "100-Question Dataset"])

    with tab_run:
        enabled_models = registry.list_models(enabled_only=True)
        model_map = {f"{m.name} ({m.model_id})": m for m in enabled_models}

        with st.container(border=True):
            r_col1, r_col2 = st.columns([2, 1])
            with r_col1:
                run_name = st.text_input("Benchmark Run Name", value="Groq Coding Evaluation", key="bm_run_name")
                selected_model_labels = st.multiselect(
                    "Select AI Models",
                    options=list(model_map.keys()),
                    default=list(model_map.keys()),
                    key="bm_sel_models",
                )
            with r_col2:
                concurrency = st.slider("Concurrency (requests/batch)", 1, 6, min(3, max(1, len(enabled_models))), key="bm_conc")
                batch_delay = st.slider("Delay Between Batches (s)", 0.0, 5.0, 0.5, step=0.5, key="bm_delay",
                                        help="Helps respect Groq API rate limits on larger benchmark runs.")

            f1, f2 = st.columns(2)
            with f1:
                sel_cats = st.multiselect("Categories (leave blank for all)", BENCHMARK_CATEGORIES, default=[], key="bm_cats")
            with f2:
                sel_diffs = st.multiselect("Difficulty Levels", DIFFICULTY_LEVELS, default=DIFFICULTY_LEVELS, key="bm_diffs")

            matching_qs = db.list_benchmark_questions(
                dataset_id=DATASET_ID,
                categories=sel_cats or None,
                difficulties=sel_diffs or None,
            )
            q_options = {f"{q['question_id']} [{q['category']} · {q['difficulty']}] {q['title']}": q for q in matching_qs}
            sel_q_labels = st.multiselect(
                f"Specific Questions (optional — {len(matching_qs)} match filters; leave blank to run all matching)",
                options=list(q_options.keys()),
                default=[],
                key="bm_sel_qs",
            )
            target_questions = [q_options[lbl] for lbl in sel_q_labels] if sel_q_labels else matching_qs

            docker_status = check_docker_availability(docker_image=config.docker_image)
            docker_ok = docker_status.available and docker_status.image_available is not False
            o1, o2 = st.columns(2)
            with o1:
                run_static = st.checkbox("Run Static Code Quality Analysis (radon/flake8)", value=True, key="bm_static")
            with o2:
                run_tests = st.checkbox(
                    f"Run Automated Tests (Docker: {config.docker_image})" if docker_ok else "Validate Syntax (Docker execution disabled)",
                    value=True,
                    key="bm_tests",
                )

            selected_models = [model_map[lbl] for lbl in selected_model_labels]
            total_tasks = len(target_questions) * len(selected_models)
            st.info(
                f"Ready to execute **{len(target_questions)} question(s) × {len(selected_models)} model(s) = {total_tasks} task(s)**."
            )

            launch_disabled = (total_tasks == 0) or (not is_demo_mode and not config.has_groq_api_key)
            if st.button("Start Benchmark Run", type="primary", disabled=launch_disabled, use_container_width=True):
                engine = BenchmarkEngine(
                    db=db,
                    provider=provider,
                    docker_image=config.docker_image,
                    code_timeout_seconds=config.code_exec_timeout_seconds,
                )
                progress_bar = st.progress(0.0, text="Initializing benchmark...")
                status_area = st.empty()

                def _on_progress(done: int, total: int, latest: dict) -> None:
                    frac = done / max(1, total)
                    progress_bar.progress(frac, text=f"Progress: {done}/{total} tasks completed...")
                    status_area.caption(
                        f"Last completed: `{latest.get('question_id')}` on **{latest.get('model_name')}** "
                        f"→ `{latest.get('status')}`"
                    )

                with st.spinner("Running benchmark suite..."):
                    summary = engine.run_benchmark(
                        questions=target_questions,
                        models=selected_models,
                        run_name=run_name,
                        concurrency=concurrency,
                        delay_between_batches_seconds=batch_delay,
                        run_static_analysis=run_static,
                        run_code_tests=run_tests,
                        progress_callback=_on_progress,
                    )
                progress_bar.progress(1.0, text=f"Run {summary['run_id']} finished ({summary['status'].upper()}).")
                st.success(
                    f"Benchmark **{summary['name']}** (`{summary['run_id']}`) saved: "
                    f"{summary['completed_tasks']}/{summary['total_tasks']} tasks, {summary['failed_tasks']} failed."
                )

    with tab_runs:
        inc_demo = st.checkbox("Include Demo benchmark runs", value=True, key="bm_runs_demo")
        runs = db.list_benchmark_runs(include_demo=inc_demo, limit=100)
        if not runs:
            st.info("No benchmark runs recorded yet.")
        else:
            for run in runs:
                rid = run["run_id"]
                mode_tag = "[DEMO]" if run.get("is_demo") else "[LIVE]"
                header = (
                    f"{mode_tag} {run['name']} (`{rid}`) — `{run['status'].upper()}` · "
                    f"{run['completed_tasks']}/{run['total_tasks']} tasks ({run['failed_tasks']} failed) · "
                    f"{format_timestamp(run['created_at'])}"
                )
                with st.expander(header, expanded=False):
                    c1, c2, c3, c4, c5 = st.columns(5)
                    if c1.button("Pause", key=f"bm_pause_{rid}", disabled=run["status"] != "running"):
                        db.update_benchmark_run_status(rid, "paused")
                        st.rerun()
                    if c2.button("Cancel", key=f"bm_cancel_{rid}", disabled=run["status"] in ("completed", "cancelled")):
                        db.update_benchmark_run_status(rid, "cancelled")
                        st.rerun()
                    if c3.button("Resume Remaining", key=f"bm_resume_{rid}", disabled=run["completed_tasks"] >= run["total_tasks"]):
                        qs = db.list_benchmark_questions(question_ids=run["selected_question_ids"] or None)
                        models_by_id = {m.model_id: m for m in registry.list_models(enabled_only=False)}
                        run_models = [models_by_id[m["model_id"]] for m in run["selected_models"] if m["model_id"] in models_by_id]
                        if qs and run_models:
                            engine = BenchmarkEngine(
                                db=db,
                                provider=provider,
                                docker_image=config.docker_image,
                                code_timeout_seconds=config.code_exec_timeout_seconds,
                            )
                            with st.spinner(f"Resuming {rid}..."):
                                engine.run_benchmark(
                                    questions=qs,
                                    models=run_models,
                                    run_name=run["name"],
                                    concurrency=run.get("concurrency", 2),
                                    resume_run_id=rid,
                                )
                            st.success("Resumed run completed.")
                            st.rerun()
                    if c4.button("Repeat Run", key=f"bm_repeat_{rid}", disabled=(not is_demo_mode and not config.has_groq_api_key)):
                        qs = db.list_benchmark_questions(question_ids=run["selected_question_ids"] or None)
                        models_by_id = {m.model_id: m for m in registry.list_models(enabled_only=False)}
                        run_models = [models_by_id[m["model_id"]] for m in run["selected_models"] if m["model_id"] in models_by_id]
                        if qs and run_models:
                            engine = BenchmarkEngine(
                                db=db,
                                provider=provider,
                                docker_image=config.docker_image,
                                code_timeout_seconds=config.code_exec_timeout_seconds,
                            )
                            with st.spinner(f"Repeating {run['name']}..."):
                                cloned = engine.run_benchmark(
                                    questions=qs,
                                    models=run_models,
                                    run_name=f"{run['name']} (Repeat)",
                                    concurrency=run.get("concurrency", 2),
                                )
                            st.success(f"Cloned run completed: `{cloned['run_id']}`")
                            st.rerun()
                    if c5.button("Delete Run", key=f"bm_del_{rid}"):
                        db.delete_benchmark_run(rid)
                        st.success(f"Deleted run {rid}.")
                        st.rerun()

                    results = db.list_benchmark_results(run_id=rid, include_demo=True, limit=500)
                    if results:
                        # Optional batch AI-as-a-Judge button for live runs
                        if not run.get("is_demo") and provider.provider_name != "demo" and config.has_groq_api_key:
                            if st.button("Batch Judge Unjudged Rows & Recompute Scores", key=f"bm_bjudge_{rid}"):
                                enabled_m = registry.list_models(enabled_only=True)
                                judge_key = db.get_setting("judge_model_key", enabled_m[0].key if enabled_m else "")
                                judge_model = next((m for m in enabled_m if m.key == judge_key), enabled_m[0] if enabled_m else None)
                                existing_targets = {
                                    int(j["target_id"])
                                    for j in db.list_ai_judge_evaluations(include_demo=False, target_type="benchmark_result", run_id=rid, limit=1000)
                                }
                                to_judge = [r for r in results if r["status"] == "success" and int(r["id"]) not in existing_targets]
                                if judge_model and to_judge:
                                    judged_cnt = 0
                                    with st.spinner(f"Judging {len(to_judge)} row(s) with {judge_model.name}..."):
                                        for row_r in to_judge:
                                            t_sum = (
                                                f"Passed: {row_r.get('passed_count', 0)}, Failed: {row_r.get('failed_count', 0)} ({row_r.get('test_pass_rate', 0):.1f}%)."
                                                if row_r.get("tests_executed") else None
                                            )
                                            try:
                                                v_out, v_meta = run_ai_judge(
                                                    provider=provider,
                                                    judge_model=judge_model,
                                                    question=row_r.get("question_prompt") or row_r["question_id"],
                                                    response_content=row_r["response_content"],
                                                    expected_behavior=row_r.get("expected_behavior") or "",
                                                    test_summary=t_sum,
                                                )
                                                db.save_ai_judge_evaluation(
                                                    {
                                                        "target_type": "benchmark_result",
                                                        "target_id": row_r["id"],
                                                        "run_id": rid,
                                                        "question_id": row_r["question_id"],
                                                        "evaluated_model_id": row_r["model_id"],
                                                        "evaluated_model_name": row_r["model_name"],
                                                        "judge_model_id": v_meta["judge_model_id"],
                                                        "judge_provider": v_meta["judge_provider"],
                                                        "blind_label": "Response A",
                                                        "correctness": v_out.correctness,
                                                        "completeness": v_out.completeness,
                                                        "code_quality": v_out.code_quality,
                                                        "logical_consistency": v_out.logical_consistency,
                                                        "clarity": v_out.clarity,
                                                        "instruction_adherence": v_out.instruction_adherence,
                                                        "overall_score": v_out.overall_score,
                                                        "reliability_findings": v_out.reliability_findings,
                                                        "explanation": v_out.explanation,
                                                        "raw_json": v_meta["raw_json"],
                                                        "test_results_provided": v_meta["test_results_provided"],
                                                        "is_demo": False,
                                                    }
                                                )
                                                judged_cnt += 1
                                            except Exception:
                                                continue
                                    db.recompute_benchmark_final_scores(run_id=rid)
                                    st.success(f"Judged {judged_cnt}/{len(to_judge)} rows and recomputed final scores.")
                                    st.rerun()
                                else:
                                    st.info("All successful rows in this run already have AI Judge evaluations.")

                        rows = [
                            {
                                "Question": r["question_id"],
                                "Category": r["category"],
                                "Difficulty": r["difficulty"],
                                "Model": r["model_name"],
                                "Status": r["status"].upper(),
                                "Latency": format_latency(r.get("latency_seconds")),
                                "Tokens": format_tokens(r.get("total_tokens")),
                                "Est. Cost": format_cost(r.get("estimated_cost")),
                                "Syntax OK": "Yes" if r.get("syntax_valid") == 1 else ("No" if r.get("syntax_valid") == 0 else "N/A"),
                                "Pass %": f"{r['test_pass_rate']:.1f}%" if r.get("test_pass_rate") is not None else "N/A",
                                "Static Q": f"{r['code_quality_score']:.1f}" if r.get("code_quality_score") is not None else "N/A",
                                "Final /100 (Wt Cov)": (
                                    f"{r['final_score']:.1f} ({r['score_weight_coverage']:.0f}%)"
                                    if r.get("final_score") is not None and r.get("score_weight_coverage") is not None
                                    else (f"{r['final_score']:.1f}" if r.get("final_score") is not None else "N/A")
                                ),
                            }
                            for r in results
                        ]
                        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

                        # Inspect single response
                        pick_opts = {
                            f"{r['question_id']} — {r['model_name']} ({r['status']})": r for r in results
                        }
                        chosen_key = st.selectbox("Inspect Response Details", list(pick_opts.keys()), key=f"bm_insp_{rid}")
                        chosen = pick_opts[chosen_key]
                        if chosen.get("status") == "success" and chosen.get("response_content"):
                            with st.container(border=True):
                                st.markdown(chosen["response_content"])
                            if chosen.get("reliability_findings"):
                                st.warning("Heuristic Evaluation Findings (not guaranteed hallucination detection):")
                                for f in chosen["reliability_findings"]:
                                    st.caption(f"- **[{f['severity'].upper()}] {f['category']}**: {f['message']}")
                        else:
                            st.error(chosen.get("error_message") or "No response recorded.")

    with tab_dataset:
        stats = db.get_benchmark_dataset_stats(DATASET_ID)
        st.info(
            f"**{stats['total']} total unique questions** ({stats['testable']} with predefined executable Python tests) · "
            + " · ".join(f"{d}: {c}" for d, c in stats["by_difficulty"].items())
        )
        c_filt = st.multiselect("Filter by Category", BENCHMARK_CATEGORIES, key="ds_cat_f")
        d_filt = st.multiselect("Filter by Difficulty", DIFFICULTY_LEVELS, key="ds_diff_f")
        qs = db.list_benchmark_questions(
            dataset_id=DATASET_ID,
            categories=c_filt or None,
            difficulties=d_filt or None,
        )
        df_q = pd.DataFrame(
            [
                {
                    "ID": q["question_id"],
                    "Category": q["category"],
                    "Difficulty": q["difficulty"],
                    "Title": q["title"],
                    "Has Auto Tests": "Yes" if q.get("test_spec") else "No",
                    "Expected Behavior": q["expected_behavior"],
                }
                for q in qs
            ]
        )
        st.dataframe(df_q, use_container_width=True, hide_index=True)
