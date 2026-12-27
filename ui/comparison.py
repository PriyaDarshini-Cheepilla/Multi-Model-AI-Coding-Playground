"""Model comparison, human evaluation, and automated code check UI components."""

from __future__ import annotations

from typing import Any, Optional

import pandas as pd
import streamlit as st

from config import AppConfig
from database.db import DatabaseManager
from evaluation.code_executor import check_docker_availability, evaluate_code_response
from evaluation.evaluator import calculate_overall_score, save_human_evaluation
from utils.helpers import (
    extract_primary_python_code,
    format_cost,
    format_latency,
    format_score,
    format_timestamp,
    format_tokens,
)


def _status_badge(status: str, is_demo: bool = False) -> str:
    if status == "success":
        demo_html = ' <span class="badge badge-demo">DEMO</span>' if is_demo else ""
        return f'<span class="badge badge-ok">SUCCESS</span>{demo_html}'
    return '<span class="badge badge-err">ERROR</span>'


def render_comparison_summary_table(
    responses: list[dict[str, Any]],
    evaluations: dict[int, dict[str, Any]],
    test_results: dict[int, dict[str, Any]],
) -> None:
    """Render a compact metric comparison table across all models in a run."""
    rows = []
    for resp in responses:
        rid = int(resp["id"])
        ev = evaluations.get(rid)
        tr = test_results.get(rid)
        auto_label = "Not run"
        if tr:
            if tr.get("executed"):
                auto_label = f"{tr['passed_count']} passed / {tr['failed_count']} failed"
            elif tr.get("syntax_valid"):
                auto_label = "Syntax OK (exec disabled)"
            elif tr.get("status") == "syntax_error":
                auto_label = "Syntax Error"
            else:
                auto_label = tr.get("status", "Checked")

        rows.append(
            {
                "Model": resp["model_name"],
                "Model ID": resp["model_id"],
                "Status": resp["status"].upper(),
                "Latency": format_latency(resp.get("latency_seconds")),
                "Input Tokens": format_tokens(resp.get("input_tokens")),
                "Output Tokens": format_tokens(resp.get("output_tokens")),
                "Total Tokens": format_tokens(resp.get("total_tokens")),
                "Est. Cost": format_cost(resp.get("estimated_cost")),
                "Human Score": format_score(ev["overall_score"]) if ev else "Unrated",
                "Code Check": auto_label,
            }
        )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def render_comparison_view(
    prompt: dict[str, Any],
    responses: list[dict[str, Any]],
    db: DatabaseManager,
    config: AppConfig,
    test_spec: Optional[dict[str, Any]] = None,
    key_prefix: str = "cmp",
) -> None:
    """Render full side-by-side comparison, human evaluation, and code checks."""
    if not responses:
        st.info("No model responses are recorded for this prompt yet.")
        return

    prompt_id = int(prompt["id"])
    evaluations = db.get_evaluations_for_prompt(prompt_id)
    test_results = db.get_latest_test_results_for_prompt(prompt_id)
    is_demo_run = bool(prompt.get("is_demo"))

    # Header bar
    st.markdown(
        f"""
        <div class="prompt-banner">
            <div class="prompt-banner-meta">
                <span class="badge badge-cat">{prompt.get('task_category', 'General')}</span>
                {'<span class="badge badge-demo">DEMO MODE (MOCK)</span>' if is_demo_run else '<span class="badge badge-live">LIVE GROQ API</span>'}
                <span class="muted">Prompt #{prompt_id} &middot; {format_timestamp(prompt.get('created_at'))}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    with st.expander("View Prompt Text", expanded=False):
        st.markdown(prompt["content"])

    st.markdown("#### Side-by-Side Metrics Summary")
    st.caption("Token counts are **measured** from Groq API usage metadata when returned. Costs are **estimated** from configured pricing (`N/A` if unavailable).")
    render_comparison_summary_table(responses, evaluations, test_results)

    # Side-by-side response cards
    st.markdown("#### Model Responses")
    max_cols = min(len(responses), 3)
    cols = st.columns(max_cols, gap="medium")

    for idx, resp in enumerate(responses):
        col = cols[idx % max_cols]
        rid = int(resp["id"])
        ev = evaluations.get(rid)
        with col:
            st.markdown(
                f"""
                <div class="model-card-header">
                    <div>
                        <div class="model-title">{resp['model_name']}</div>
                        <div class="model-id">{resp['model_id']}</div>
                    </div>
                    <div>{_status_badge(resp['status'], bool(resp.get('is_demo')))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            m1, m2, m3 = st.columns(3)
            m1.metric("Latency", format_latency(resp.get("latency_seconds")))
            m2.metric("Tokens", format_tokens(resp.get("total_tokens")))
            m3.metric("Est. Cost", format_cost(resp.get("estimated_cost")))

            st.caption(
                f"Measured Input: **{format_tokens(resp.get('input_tokens'))}** | "
                f"Measured Output: **{format_tokens(resp.get('output_tokens'))}** | "
                f"Human Score: **{format_score(ev['overall_score']) if ev else 'Unrated'}**"
            )

            if resp["status"] == "success" and resp.get("response_content"):
                with st.container(border=True, height=440):
                    st.markdown(resp["response_content"])
                extracted = extract_primary_python_code(resp.get("response_content"))
                if extracted:
                    with st.expander("Extracted Python Code"):
                        st.code(extracted, language="python")
            else:
                st.error(resp.get("error_message") or "Model request failed without returning a response.")

    # Separate Human Evaluation & Automated Code Evaluation sections
    st.markdown("---")
    eval_tab, auto_tab = st.tabs(["Human Evaluation (Weighted 1–10)", "Automated Code Check (Isolated)"])

    with eval_tab:
        st.caption(
            "Overall Score = `(Correctness × 0.40) + (Code Quality × 0.25) + (Clarity × 0.15) + (Usefulness × 0.20)`. "
            "Human ratings are stored separately from automated code execution."
        )
        eval_cols = st.columns(min(len(responses), 3), gap="medium")
        for idx, resp in enumerate(responses):
            col = eval_cols[idx % len(eval_cols)]
            rid = int(resp["id"])
            existing = evaluations.get(rid)
            with col:
                with st.container(border=True):
                    st.markdown(f"**{resp['model_name']}**")
                    if resp["status"] != "success":
                        st.info("Cannot evaluate a failed response.")
                        continue

                    default_c = float(existing["correctness"]) if existing else 7.0
                    default_q = float(existing["code_quality"]) if existing else 7.0
                    default_cl = float(existing["clarity"]) if existing else 7.0
                    default_u = float(existing["usefulness"]) if existing else 7.0
                    default_fb = str(existing["feedback"]) if existing else ""

                    c_val = st.slider(
                        "Correctness (40%)",
                        min_value=1,
                        max_value=10,
                        value=int(round(default_c)),
                        key=f"{key_prefix}_c_{rid}",
                    )
                    q_val = st.slider(
                        "Code Quality (25%)",
                        min_value=1,
                        max_value=10,
                        value=int(round(default_q)),
                        key=f"{key_prefix}_q_{rid}",
                    )
                    cl_val = st.slider(
                        "Clarity (15%)",
                        min_value=1,
                        max_value=10,
                        value=int(round(default_cl)),
                        key=f"{key_prefix}_cl_{rid}",
                    )
                    u_val = st.slider(
                        "Usefulness (20%)",
                        min_value=1,
                        max_value=10,
                        value=int(round(default_u)),
                        key=f"{key_prefix}_u_{rid}",
                    )
                    live_overall = calculate_overall_score(c_val, q_val, cl_val, u_val)
                    st.metric("Overall Score", f"{live_overall:.2f} / 10")

                    feedback = st.text_area(
                        "Written Feedback",
                        value=default_fb,
                        placeholder="Optional notes on accuracy, edge cases, style, or bugs...",
                        height=90,
                        key=f"{key_prefix}_fb_{rid}",
                    )
                    btn_label = "Update Evaluation" if existing else "Save Evaluation"
                    if st.button(btn_label, key=f"{key_prefix}_save_{rid}", use_container_width=True, type="primary"):
                        try:
                            save_human_evaluation(
                                db=db,
                                response_id=rid,
                                prompt_id=prompt_id,
                                correctness=c_val,
                                code_quality=q_val,
                                clarity=cl_val,
                                usefulness=u_val,
                                feedback=feedback,
                            )
                            st.success(f"Saved evaluation ({live_overall:.2f}/10) for {resp['model_name']}.")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Failed to save evaluation: {exc}")

    with auto_tab:
        docker_status = check_docker_availability()
        if docker_status.available:
            st.success(f"Docker Sandbox Ready: {docker_status.reason}")
        else:
            st.warning(
                f"**Automated Execution Disabled (Security Policy)** — {docker_status.reason}\n\n"
                "Safe Python **AST syntax validation** is still available because it never executes code."
            )

        if test_spec and test_spec.get("test_cases"):
            st.caption(
                f"Predefined test suite attached: function `{test_spec['function_name']}` "
                f"({len(test_spec['test_cases'])} test cases)."
            )
        else:
            st.caption("No predefined test cases attached to this prompt. Syntax validation only will run.")

        run_btn_label = "Run Syntax Check & Isolated Tests" if (docker_status.available and test_spec) else "Validate Python Syntax"
        if st.button(run_btn_label, key=f"{key_prefix}_auto_run_{prompt_id}", type="secondary"):
            with st.spinner("Checking Python syntax and running isolated tests when Docker is available..."):
                for resp in responses:
                    if resp["status"] != "success":
                        continue
                    res = evaluate_code_response(
                        response_text=resp.get("response_content"),
                        test_spec=test_spec,
                        docker_image=config.docker_image,
                        timeout_seconds=config.code_exec_timeout_seconds,
                        memory_limit=config.code_exec_memory_limit,
                        cpu_limit=config.code_exec_cpu_limit,
                    )
                    db.save_test_result(
                        response_id=int(resp["id"]),
                        prompt_id=prompt_id,
                        syntax_valid=res.syntax_valid,
                        executed=res.executed,
                        passed_count=res.passed_count,
                        failed_count=res.failed_count,
                        execution_time_seconds=res.execution_time_seconds,
                        stdout=res.stdout,
                        stderr=res.stderr,
                        error_message=res.error_message,
                        details=res.details,
                        status=res.status,
                    )
            st.success("Automated check completed and saved to SQLite.")
            st.rerun()

        auto_cols = st.columns(min(len(responses), 3), gap="medium")
        for idx, resp in enumerate(responses):
            col = auto_cols[idx % len(auto_cols)]
            rid = int(resp["id"])
            tr = test_results.get(rid)
            with col:
                with st.container(border=True):
                    st.markdown(f"**{resp['model_name']}**")
                    if not tr:
                        st.caption("No automated check recorded yet.")
                        continue
                    st.write(f"**Status:** `{tr['status']}`")
                    st.write(f"**Syntax Valid:** {'Yes' if tr['syntax_valid'] else 'No'}")
                    if tr.get("executed"):
                        c1, c2, c3 = st.columns(3)
                        c1.metric("Passed", tr["passed_count"])
                        c2.metric("Failed", tr["failed_count"])
                        c3.metric("Exec Time", format_latency(tr.get("execution_time_seconds")))
                    if tr.get("error_message"):
                        st.info(tr["error_message"])
                    if tr.get("details"):
                        st.dataframe(pd.DataFrame(tr["details"]), use_container_width=True, hide_index=True)
                    if tr.get("stdout"):
                        with st.expander("stdout"):
                            st.code(tr["stdout"], language="text")
                    if tr.get("stderr"):
                        with st.expander("stderr"):
                            st.code(tr["stderr"], language="text")
