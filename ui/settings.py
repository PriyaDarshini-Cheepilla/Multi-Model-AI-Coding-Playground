"""Application settings, API status, model/judge config, pricing, and DB maintenance."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import streamlit as st

from config import AppConfig
from database.db import DatabaseManager
from evaluation.code_executor import check_docker_availability
from evaluation.scoring import (
    DEFAULT_FINAL_WEIGHTS,
    SETTINGS_FINAL_WEIGHTS_KEY,
    get_configured_final_weights,
    normalize_weights,
)
from models.groq_provider import GroqProvider
from models.model_registry import ModelRegistry, SETTINGS_DEMO_MODE_KEY
from utils.helpers import mask_api_key


def render_settings_page(
    db: DatabaseManager,
    registry: ModelRegistry,
    groq_provider: GroqProvider,
    config: AppConfig,
) -> None:
    st.markdown("## Settings")
    st.caption("Configure GroqCloud models, AI judge, pricing estimates, execution mode, and database maintenance.")

    # Section 1: API & Mode Status
    st.markdown("### Provider & Environment Status")
    s1, s2, s3 = st.columns(3)
    with s1:
        with st.container(border=True):
            st.markdown("**GroqCloud API Key**")
            masked = mask_api_key(config.groq_api_key if config.has_groq_api_key else "")
            if config.has_groq_api_key:
                st.success(f"Configured (`{masked}`)")
            else:
                st.error("Not configured (`GROQ_API_KEY` missing in `.env`)")
            st.caption("Full API keys are never displayed in the UI.")

    with s2:
        with st.container(border=True):
            st.markdown("**Execution Mode**")
            current_demo = bool(db.get_setting(SETTINGS_DEMO_MODE_KEY, config.demo_mode))
            new_demo = st.toggle(
                "Enable Demo Mode (Offline Mock Responses)",
                value=current_demo,
                key="settings_demo_toggle",
                help="Uses clearly labelled mock responses only. Never used silently when off.",
            )
            if new_demo != current_demo:
                db.set_setting(SETTINGS_DEMO_MODE_KEY, bool(new_demo))
                st.success(f"Demo Mode {'enabled' if new_demo else 'disabled'}.")
                st.rerun()
            if new_demo:
                st.warning("Demo Mode active — no live Groq calls will be made.")
            else:
                st.info("Production Mode active — real GroqCloud API calls.")

    with s3:
        with st.container(border=True):
            st.markdown("**Docker Code Sandbox**")
            docker = check_docker_availability(docker_image=config.docker_image)
            if docker.available and docker.image_available is not False:
                st.success(f"{docker.reason} Image: `{config.docker_image}`")
            elif docker.available and docker.image_available is False:
                st.warning(docker.reason)
            else:
                st.warning("Disabled (Docker unavailable)")
                st.caption(docker.reason)

    if st.button("Test GroqCloud Connection & Verify Model IDs", type="secondary"):
        with st.spinner("Contacting GroqCloud API..."):
            st.session_state["groq_conn_check"] = groq_provider.check_connection()

    conn_check = st.session_state.get("groq_conn_check")
    if conn_check:
        if conn_check.get("connected"):
            st.success(conn_check["message"])
            avail = conn_check.get("available_models", [])
            if avail:
                availability_map = registry.check_availability(avail)
                st.markdown("\n".join(
                    f"- **{m.name}** (`{m.model_id}`): **{'Available' if availability_map.get(m.model_id) else 'NOT FOUND in account'}**"
                    for m in registry.list_models()
                ))
                with st.expander(f"All {len(avail)} GroqCloud models visible to your account"):
                    st.code("\n".join(avail), language="text")
        else:
            st.error(conn_check["message"])

    # Section 2: AI Judge & Final Scoring Weights
    st.markdown("---")
    st.markdown("### AI-as-a-Judge & Scoring Methodology")
    j_col, w_col = st.columns(2)
    with j_col:
        with st.container(border=True):
            models = registry.list_models(enabled_only=False)
            key_to_label = {m.key: f"{m.name} ({m.model_id})" for m in models}
            saved_judge = db.get_setting("judge_model_key", models[0].key if models else "")
            keys = list(key_to_label.keys())
            sel_key = st.selectbox(
                "Default AI Judge Model",
                options=keys,
                index=keys.index(saved_judge) if saved_judge in keys else 0,
                format_func=lambda k: key_to_label[k],
                key="settings_judge_model",
            )
            if st.button("Save Default Judge", key="save_judge_btn"):
                db.set_setting("judge_model_key", sel_key)
                st.success("Default AI Judge model saved.")
    with w_col:
        with st.container(border=True):
            st.markdown("**Final Benchmark Score Weights (Editable, Normalized to 100%)**")
            current_w = get_configured_final_weights(db)
            w_inputs: dict[str, float] = {}
            wc1, wc2 = st.columns(2)
            labels = [
                ("test_pass_rate", "Test Pass Rate"),
                ("code_quality", "Static Code Quality"),
                ("correctness", "Correctness (Judge)"),
                ("clarity", "Clarity (Judge)"),
                ("efficiency", "Efficiency (Latency)"),
            ]
            for idx, (wk, wlabel) in enumerate(labels):
                target_col = wc1 if idx % 2 == 0 else wc2
                w_inputs[wk] = target_col.number_input(
                    wlabel,
                    min_value=0.0,
                    max_value=100.0,
                    value=round(current_w.get(wk, DEFAULT_FINAL_WEIGHTS[wk]) * 100.0, 1),
                    step=5.0,
                    key=f"wt_{wk}",
                )
            wb1, wb2 = st.columns(2)
            if wb1.button("Save Weights & Recompute", key="save_weights_btn", type="primary"):
                try:
                    norm = normalize_weights(w_inputs)
                    db.set_setting(SETTINGS_FINAL_WEIGHTS_KEY, norm)
                    updated_n = db.recompute_benchmark_final_scores(weights=norm)
                    st.success(f"Saved normalized weights and recomputed {updated_n} benchmark result(s).")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
            if wb2.button("Reset Weights", key="reset_weights_btn"):
                db.set_setting(SETTINGS_FINAL_WEIGHTS_KEY, DEFAULT_FINAL_WEIGHTS)
                db.recompute_benchmark_final_scores(weights=DEFAULT_FINAL_WEIGHTS)
                st.success("Reset weights to defaults (40/20/20/10/10).")
                st.rerun()
            st.caption("Missing metrics are kept separate and never treated as 0 or 100.")

    # Section 3: Model & Pricing Configuration
    st.markdown("---")
    st.markdown("### Configurable Groq Models & Pricing Estimates")
    for model in registry.list_models(enabled_only=False):
        with st.expander(f"{model.name} — `{model.model_id}` ({'Enabled' if model.enabled else 'Disabled'})", expanded=False):
            with st.form(key=f"model_form_{model.key}"):
                c1, c2 = st.columns(2)
                with c1:
                    name_val = st.text_input("Display Name", value=model.name)
                    model_id_val = st.text_input("Groq Model ID", value=model.model_id)
                    desc_val = st.text_input("Description", value=model.description)
                with c2:
                    t1, t2 = st.columns(2)
                    enabled_val = t1.checkbox("Enabled", value=model.enabled)
                    default_val = t2.checkbox("Selected by default", value=model.is_default)
                    p1, p2 = st.columns(2)
                    temp_val = p1.number_input("Temperature", 0.0, 2.0, float(model.temperature), 0.1)
                    max_tok_val = p2.number_input("Max Output Tokens", 64, 32768, int(model.max_tokens), 128)
                    pr1, pr2 = st.columns(2)
                    in_price_str = pr1.text_input("Input $/1M tokens", "" if model.input_price_per_1m is None else str(model.input_price_per_1m))
                    out_price_str = pr2.text_input("Output $/1M tokens", "" if model.output_price_per_1m is None else str(model.output_price_per_1m))

                if st.form_submit_button(f"Save {model.name}", type="primary"):
                    try:
                        in_p = float(in_price_str.strip()) if in_price_str.strip() else None
                        out_p = float(out_price_str.strip()) if out_price_str.strip() else None
                        registry.update_model(
                            model.key, name=name_val, model_id=model_id_val, description=desc_val,
                            enabled=enabled_val, is_default=default_val, temperature=temp_val,
                            max_tokens=int(max_tok_val), input_price_per_1m=in_p, output_price_per_1m=out_p,
                        )
                        st.success(f"Saved **{name_val}**.")
                        st.rerun()
                    except ValueError as exc:
                        st.error(f"Invalid configuration: {exc}")

    if st.button("Reset Models & Pricing to Defaults", type="secondary"):
        registry.reset_to_defaults()
        st.success("Model configurations reset to defaults.")
        st.rerun()

    # Section 4: Database Integrity & Backup
    st.markdown("---")
    st.markdown("### SQLite Database Maintenance")
    d1, d2 = st.columns(2)
    with d1:
        ok, msg = db.check_integrity()
        versions = db.get_schema_versions()
        st.write(f"**Path:** `{config.database_path}`")
        st.write(f"**Schema Versions Applied:** `{versions}`")
        if ok:
            st.success(f"Integrity Check: `{msg}`")
        else:
            st.error(f"Integrity Check Failed: `{msg}`")
    with d2:
        if st.button("Create Timestamped Backup", key="db_backup_btn"):
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            backup_path = Path(config.database_path).parent / "backups" / f"playground_backup_{stamp}.db"
            db.backup_to(backup_path)
            st.session_state["latest_backup_path"] = str(backup_path)
            st.success(f"Backup created at `{backup_path}`")
        latest_bp = st.session_state.get("latest_backup_path")
        if latest_bp and Path(latest_bp).is_file():
            st.download_button(
                "Download Latest Backup (.db)",
                data=Path(latest_bp).read_bytes(),
                file_name=Path(latest_bp).name,
                mime="application/octet-stream",
                key="db_backup_dl",
            )
