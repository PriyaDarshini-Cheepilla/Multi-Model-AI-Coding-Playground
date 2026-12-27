"""Dedicated Code Evaluation & Static Quality Workbench."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from config import AppConfig
from database.db import DatabaseManager
from evaluation.code_executor import (
    check_docker_availability,
    evaluate_code_response,
    extract_best_python_code,
    validate_python_syntax,
)
from evaluation.code_quality import analyze_python_quality
from evaluation.reliability import run_reliability_checks


def render_code_eval_page(db: DatabaseManager, config: AppConfig) -> None:
    st.markdown("## Code Evaluation Workbench")
    st.caption(
        "Inspect Python code extraction, AST syntax validation, objective static analysis (`radon` + `flake8`), "
        "heuristic reliability checks, and Docker-isolated test execution."
    )

    docker = check_docker_availability()
    if docker.available:
        st.success(f"Docker Isolation Ready: {docker.reason}")
    else:
        st.warning(
            f"**Isolated Code Execution Disabled** — {docker.reason}\n\n"
            "Static analysis, AST syntax validation, and reliability checks remain fully available without executing code."
        )

    src_tab1, src_tab2 = st.tabs(["Analyze Any Code / Response", "Inspect Saved Benchmark Results"])

    with src_tab1:
        raw_input = st.text_area(
            "Paste Markdown AI Response or Raw Python Code",
            height=220,
            placeholder="```python\ndef add(a: int, b: int) -> int:\n    return a + b\n```",
            key="ce_raw_input",
        )
        expected_fn = st.text_input("Expected Function/Class Name (optional)", placeholder="e.g. binary_search", key="ce_fn_name")

        if st.button("Run Static Evaluation", type="primary", key="ce_run_btn"):
            if not raw_input.strip():
                st.error("Please paste code or an AI response first.")
            else:
                extracted = extract_best_python_code(raw_input, expected_function=expected_fn.strip() or None)
                code_to_check = extracted if extracted else raw_input.strip()
                syntax_ok, syntax_err = validate_python_syntax(code_to_check)
                q_report = analyze_python_quality(code_to_check)
                rel_findings = run_reliability_checks(
                    response_text=raw_input,
                    extracted_code=code_to_check if syntax_ok else extracted,
                    expected_function=expected_fn.strip() or None,
                    tests_executed=False,
                    expects_code=True,
                )

                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Syntax Valid", "Yes" if syntax_ok else "No")
                c2.metric("Static Score", f"{q_report.static_score_100:.1f}/100" if q_report.static_score_100 is not None else "N/A")
                c3.metric("Max Complexity", str(q_report.max_complexity) if q_report.max_complexity is not None else "N/A")
                c4.metric("PEP 8 Issues", str(q_report.pep8_issue_count) if q_report.pep8_issue_count is not None else "N/A")

                m1, m2, m3, m4 = st.columns(4)
                m1.metric("LOC", q_report.loc)
                m2.metric("Functions", q_report.function_count)
                m3.metric("Maintainability Index", f"{q_report.maintainability_index:.1f}" if q_report.maintainability_index is not None else "N/A")
                m4.metric("Type Hints / Docstrings", f"{'Yes' if q_report.has_type_hints else 'No'} / {'Yes' if q_report.has_docstrings else 'No'}")

                if not syntax_ok:
                    st.error(syntax_err)
                st.markdown("#### Extracted Python Code")
                st.code(code_to_check, language="python")

                st.markdown("#### Static Analysis Findings (Objective)")
                st.caption(f"Tools executed: {', '.join(q_report.tools_used)}")
                if q_report.findings:
                    for item in q_report.findings:
                        st.warning(item)
                else:
                    st.success("No AST/complexity anti-patterns flagged.")

                if q_report.pep8_issues:
                    with st.expander(f"PEP 8 Style Findings ({len(q_report.pep8_issues)} shown)"):
                        st.code("\n".join(q_report.pep8_issues), language="text")

                st.markdown("#### Reliability Check Findings (Heuristic — not guaranteed hallucination detection)")
                if rel_findings:
                    for f in rel_findings:
                        st.info(f"**[{f['severity'].upper()}] {f['category']}**: {f['message']}")
                else:
                    st.success("No heuristic reliability issues detected.")

    with src_tab2:
        results = db.list_benchmark_results(include_demo=True, limit=200)
        if not results:
            st.info("No saved benchmark results yet. Run a benchmark in **Benchmark Center** first.")
            return

        opts = {f"#{r['id']} {r['question_id']} — {r['model_name']} [{r['status']}]": r for r in results}
        chosen_lbl = st.selectbox("Select Saved Benchmark Result", list(opts.keys()), key="ce_pick_res")
        chosen = opts[chosen_lbl]

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Syntax Valid", "Yes" if chosen.get("syntax_valid") == 1 else ("No" if chosen.get("syntax_valid") == 0 else "N/A"))
        c2.metric("Tests Executed", "Yes" if chosen.get("tests_executed") else "No")
        c3.metric("Test Pass %", f"{chosen['test_pass_rate']:.1f}%" if chosen.get("test_pass_rate") is not None else "N/A")
        c4.metric("Static Quality", f"{chosen['code_quality_score']:.1f}/100" if chosen.get("code_quality_score") is not None else "N/A")

        if chosen.get("extracted_code"):
            st.markdown("#### Extracted Code")
            st.code(chosen["extracted_code"], language="python")
        else:
            st.info("No Python code block extracted from this result.")

        if chosen.get("test_details"):
            st.markdown("#### Automated Test Case Details")
            st.dataframe(pd.DataFrame(chosen["test_details"]), use_container_width=True, hide_index=True)

        q_data = chosen.get("code_quality") or {}
        if q_data:
            with st.expander("Static Code Quality Details (JSON)"):
                st.json(q_data)

        if st.button("Re-run Syntax / Isolated Test Check", key="ce_rerun_btn"):
            q_row = db.get_benchmark_question(chosen["question_id"])
            res = evaluate_code_response(
                response_text=chosen.get("response_content"),
                test_spec=q_row.get("test_spec") if q_row else None,
                docker_image=config.docker_image,
                timeout_seconds=config.code_exec_timeout_seconds,
            )
            st.write(f"**Status:** `{res.status}` | **Syntax Valid:** `{res.syntax_valid}` | **Executed:** `{res.executed}`")
            if res.error_message:
                st.info(res.error_message)
