"""Multi-Model AI Coding & Evaluation Playground - Main 9-Page Streamlit Entry Point."""

from __future__ import annotations

import streamlit as st

from benchmarks.dataset import seed_benchmark_dataset
from config import APP_NAME, DEFAULT_SYSTEM_PROMPT, TASK_CATEGORIES, load_config
from database.db import DatabaseManager
from models.groq_provider import DemoModelProvider, GroqProvider, run_models_concurrently
from models.model_registry import ModelRegistry, SETTINGS_DEMO_MODE_KEY
from sample_tasks.tasks import get_all_tasks, get_task_by_id
from ui.benchmark import render_benchmark_page
from ui.code_eval import render_code_eval_page
from ui.comparison import render_comparison_view
from ui.dashboard import render_dashboard_page
from ui.history import render_history_page
from ui.home import render_home_page
from ui.leaderboard import render_leaderboard_page
from ui.reports import render_reports_page
from ui.settings import render_settings_page
from utils.helpers import validate_prompt

st.set_page_config(
    page_title=APP_NAME,
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    .block-container { padding-top: 1.4rem; padding-bottom: 2.5rem; }
    .hero-header {
        background: linear-gradient(135deg, rgba(99,102,241,0.20), rgba(56,189,248,0.10));
        border: 1px solid rgba(99,102,241,0.35);
        border-radius: 14px;
        padding: 1.15rem 1.4rem;
        margin-bottom: 1.2rem;
    }
    .hero-title { font-size: 1.65rem; font-weight: 700; color: #f8fafc; margin: 0; }
    .hero-sub { font-size: 0.92rem; color: #cbd5e1; margin: 0.25rem 0 0 0; }
    .badge {
        display: inline-block;
        font-size: 0.68rem;
        font-weight: 700;
        letter-spacing: 0.05em;
        padding: 0.18rem 0.55rem;
        border-radius: 999px;
        margin-right: 0.35rem;
        vertical-align: middle;
    }
    .badge-ok { background: rgba(16,185,129,0.2); color: #34d399; border: 1px solid rgba(16,185,129,0.4); }
    .badge-err { background: rgba(239,68,68,0.2); color: #f87171; border: 1px solid rgba(239,68,68,0.4); }
    .badge-demo { background: rgba(245,158,11,0.2); color: #fbbf24; border: 1px solid rgba(245,158,11,0.45); }
    .badge-live { background: rgba(56,189,248,0.18); color: #38bdf8; border: 1px solid rgba(56,189,248,0.4); }
    .badge-cat { background: rgba(99,102,241,0.2); color: #a5b4fc; border: 1px solid rgba(99,102,241,0.4); }
    .muted { color: #94a3b8; font-size: 0.8rem; }
    .prompt-banner {
        background: rgba(17,24,39,0.75);
        border: 1px solid rgba(148,163,184,0.2);
        border-radius: 10px;
        padding: 0.65rem 0.9rem;
        margin-bottom: 0.7rem;
    }
    .model-card-header {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        background: rgba(30,41,59,0.65);
        border: 1px solid rgba(148,163,184,0.22);
        border-radius: 10px;
        padding: 0.65rem 0.85rem;
        margin-bottom: 0.5rem;
    }
    .model-title { font-weight: 700; font-size: 1rem; color: #f1f5f9; }
    .model-id { font-family: monospace; font-size: 0.75rem; color: #94a3b8; }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

PAGES = [
    "Home",
    "AI Playground",
    "Benchmark Center",
    "Code Evaluation",
    "Model Leaderboard",
    "Analytics Dashboard",
    "Evaluation History",
    "Reports",
    "Settings",
]


@st.cache_resource
def _seed_once(db_path_str: str) -> int:
    db = DatabaseManager(db_path_str)
    stats = seed_benchmark_dataset(db)
    return int(stats["total"])


def _init_services():
    config = load_config()
    db = DatabaseManager(config.database_path)
    _seed_once(str(config.database_path))
    registry = ModelRegistry(db=db)
    groq_provider = GroqProvider(
        api_key=config.groq_api_key,
        timeout_seconds=config.request_timeout_seconds,
        max_retries=config.max_retries,
    )
    demo_provider = DemoModelProvider()
    return config, db, registry, groq_provider, demo_provider


def _ensure_model_selection_state(enabled_models):
    enabled_keys = [m.key for m in enabled_models]
    if "selected_model_keys" not in st.session_state:
        st.session_state["selected_model_keys"] = [m.key for m in enabled_models if m.is_default] or enabled_keys
    else:
        st.session_state["selected_model_keys"] = [
            k for k in st.session_state["selected_model_keys"] if k in enabled_keys
        ]
    for m in enabled_models:
        cb_key = f"model_chk_{m.key}"
        if cb_key not in st.session_state:
            st.session_state[cb_key] = m.key in st.session_state["selected_model_keys"]


def render_playground_page(config, db, registry, groq_provider, demo_provider, is_demo_mode: bool) -> None:
    st.markdown("## AI Playground")
    st.caption(
        "Submit any coding, debugging, SQL, or engineering prompt concurrently across selected GroqCloud models."
    )

    if is_demo_mode:
        st.warning(
            "**Demo Mode Active** — Responses are clearly labelled local mock outputs. "
            "Turn off Demo Mode in **Settings** to use the live GroqCloud API."
        )
    elif not config.has_groq_api_key:
        st.error(
            "**GROQ_API_KEY is not configured.** Add your key to `.env` or enable **Demo Mode** in **Settings**."
        )

    enabled_models = registry.list_models(enabled_only=True)
    if not enabled_models:
        st.warning("No models are enabled. Enable at least one model in **Settings**.")
        return
    _ensure_model_selection_state(enabled_models)

    tasks = get_all_tasks()
    task_map = {f"[{t['category']} · {t['difficulty']}] {t['title']}": t["id"] for t in tasks}

    with st.container(border=True):
        s_col1, s_col2 = st.columns([3.5, 1])
        with s_col1:
            chosen_sample_label = st.selectbox(
                "Load Sample Coding Task (16 curated tasks)",
                options=["— Choose a sample task —"] + list(task_map.keys()),
                key="sample_task_selector",
            )
        with s_col2:
            st.markdown("<div style='height:1.7rem;'></div>", unsafe_allow_html=True)
            if st.button("Load Task", use_container_width=True):
                task_id = task_map.get(chosen_sample_label)
                task = get_task_by_id(task_id) if task_id else None
                if task:
                    st.session_state["prompt_input"] = task["prompt"]
                    st.session_state["task_category"] = task["category"]
                    st.session_state["loaded_test_spec"] = task.get("test_spec")
                    st.session_state["loaded_task_title"] = task["title"]
                    st.rerun()

        if st.session_state.get("loaded_task_title"):
            has_tests = bool(st.session_state.get("loaded_test_spec"))
            st.caption(
                f"Loaded sample task: **{st.session_state['loaded_task_title']}** "
                f"({'includes predefined automated test cases' if has_tests else 'syntax check / human evaluation'})"
            )

        p_col, c_col = st.columns([3, 1.3], gap="large")
        with p_col:
            prompt_text = st.text_area(
                "Coding / Engineering Prompt",
                height=190,
                placeholder="Paste your coding task, debugging snippet, SQL query, or architecture question...",
                key="prompt_input",
            )
        with c_col:
            current_cat = st.session_state.get("task_category", TASK_CATEGORIES[0])
            cat_idx = TASK_CATEGORIES.index(current_cat) if current_cat in TASK_CATEGORIES else 0
            task_category = st.selectbox(
                "Task Category",
                options=TASK_CATEGORIES,
                index=cat_idx,
                key="task_category",
            )

            st.markdown("**Select Models**")
            b1, b2 = st.columns(2)
            with b1:
                if st.button("Select All", use_container_width=True):
                    for m in enabled_models:
                        st.session_state[f"model_chk_{m.key}"] = True
                    st.rerun()
            with b2:
                if st.button("Deselect All", use_container_width=True):
                    for m in enabled_models:
                        st.session_state[f"model_chk_{m.key}"] = False
                    st.rerun()

            selected_models = []
            for m in enabled_models:
                checked = st.checkbox(f"{m.name}", key=f"model_chk_{m.key}", help=f"Model ID: {m.model_id}")
                if checked:
                    selected_models.append(m)

        with st.expander("Advanced: Optional System Instruction", expanded=False):
            system_prompt = st.text_area("System Prompt", value=DEFAULT_SYSTEM_PROMPT, height=80, key="system_prompt_input")

        submit_btn = st.button(
            f"Run Prompt on {len(selected_models)} Selected Model(s)",
            type="primary",
            use_container_width=True,
        )

    if submit_btn:
        valid, result_or_err = validate_prompt(prompt_text)
        if not valid:
            st.error(result_or_err)
        elif not selected_models:
            st.error("Please select at least one AI model before submitting.")
        elif not is_demo_mode and not config.has_groq_api_key:
            st.error("Cannot run live requests without GROQ_API_KEY. Configure `.env` or enable Demo Mode in Settings.")
        else:
            provider = demo_provider if is_demo_mode else groq_provider
            model_names = ", ".join(m.name for m in selected_models)
            with st.status(f"Executing concurrently across: {model_names}...", expanded=True) as status_box:
                responses = run_models_concurrently(
                    provider=provider,
                    prompt=result_or_err,
                    model_configs=selected_models,
                    system_prompt=system_prompt.strip() or DEFAULT_SYSTEM_PROMPT,
                )
                prompt_id = db.create_prompt(content=result_or_err, task_category=task_category, is_demo=is_demo_mode)
                ok_count = 0
                for resp in responses:
                    db.save_model_response(
                        prompt_id=prompt_id,
                        provider=resp.provider,
                        model_id=resp.model_id,
                        model_name=resp.model_name,
                        response_content=resp.content,
                        latency_seconds=resp.latency_seconds,
                        input_tokens=resp.input_tokens,
                        output_tokens=resp.output_tokens,
                        total_tokens=resp.total_tokens,
                        estimated_cost=resp.estimated_cost,
                        status=resp.status,
                        error_message=resp.error_message,
                        finish_reason=resp.finish_reason,
                        is_demo=resp.is_demo,
                    )
                    if resp.is_success:
                        ok_count += 1
                        st.write(f"✅ **{resp.model_name}** completed in {resp.latency_seconds:.2f}s")
                    else:
                        st.write(f"❌ **{resp.model_name}** failed: {resp.error_message}")

                st.session_state["active_prompt_id"] = prompt_id
                st.session_state["active_test_spec"] = st.session_state.get("loaded_test_spec")
                label = f"Completed: {ok_count}/{len(responses)} succeeded (Saved as Prompt #{prompt_id})"
                status_box.update(label=label, state="complete" if ok_count > 0 else "error", expanded=False)

    active_pid = st.session_state.get("active_prompt_id")
    if active_pid:
        prompt_record = db.get_prompt(int(active_pid))
        if prompt_record:
            st.markdown("---")
            st.markdown("### Model Comparison & Evaluation")
            responses_records = db.get_responses_for_prompt(int(active_pid))
            render_comparison_view(
                prompt=prompt_record,
                responses=responses_records,
                db=db,
                config=config,
                test_spec=st.session_state.get("active_test_spec"),
                key_prefix=f"pg_{active_pid}",
            )


def main() -> None:
    config, db, registry, groq_provider, demo_provider = _init_services()
    is_demo_mode = bool(db.get_setting(SETTINGS_DEMO_MODE_KEY, config.demo_mode))
    active_provider = demo_provider if is_demo_mode else groq_provider

    if "nav_page" not in st.session_state or st.session_state["nav_page"] not in PAGES:
        st.session_state["nav_page"] = "Home"

    with st.sidebar:
        st.markdown("### ⚡ AI Eval Platform")
        st.caption("Multi-Model Benchmarking Suite")
        st.markdown("---")

        selected_page = st.radio(
            "Navigation",
            options=PAGES,
            index=PAGES.index(st.session_state["nav_page"]),
            label_visibility="collapsed",
        )
        st.session_state["nav_page"] = selected_page

        st.markdown("---")
        mode_badge = "DEMO (MOCK)" if is_demo_mode else ("LIVE GROQ" if config.has_groq_api_key else "KEY MISSING")
        st.metric("Active Mode", mode_badge)

        counts = db.get_summary_counts(include_demo=True)
        c1, c2 = st.columns(2)
        c1.metric("Benchmark Qs", counts["benchmark_questions"])
        c2.metric("BM Runs", counts["benchmark_runs"])
        c3, c4 = st.columns(2)
        c3.metric("Prompts", counts["prompts"])
        c4.metric("Judge Evals", counts["judge_evals"])

        st.markdown("---")
        st.caption("Configured Models:")
        for m in registry.list_models(enabled_only=True):
            st.caption(f"• **{m.name}**\n  `{m.model_id}`")

    if selected_page == "Home":
        render_home_page(db, registry, config, is_demo_mode)
    elif selected_page == "AI Playground":
        render_playground_page(config, db, registry, groq_provider, demo_provider, is_demo_mode)
    elif selected_page == "Benchmark Center":
        render_benchmark_page(db, registry, active_provider, config, is_demo_mode)
    elif selected_page == "Code Evaluation":
        render_code_eval_page(db, config)
    elif selected_page == "Model Leaderboard":
        render_leaderboard_page(db)
    elif selected_page == "Analytics Dashboard":
        render_dashboard_page(db)
    elif selected_page == "Evaluation History":
        render_history_page(db, registry, config, provider=active_provider)
    elif selected_page == "Reports":
        render_reports_page(db)
    elif selected_page == "Settings":
        render_settings_page(db, registry, groq_provider, config)


if __name__ == "__main__":
    main()
