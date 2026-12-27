"""Application settings, API status, model configuration, and pricing page."""

from __future__ import annotations

import streamlit as st

from config import AppConfig
from database.db import DatabaseManager
from evaluation.code_executor import check_docker_availability
from models.groq_provider import GroqProvider
from models.model_registry import ModelRegistry, SETTINGS_DEMO_MODE_KEY
from utils.helpers import mask_api_key


def render_settings_page(
    db: DatabaseManager,
    registry: ModelRegistry,
    groq_provider: GroqProvider,
    config: AppConfig,
) -> None:
    """Render Settings page without ever exposing the complete API key."""
    st.markdown("## Settings")
    st.caption("Configure GroqCloud models, pricing estimates, execution mode, and verify connectivity.")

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
            docker = check_docker_availability()
            if docker.available:
                st.success(docker.reason)
            else:
                st.warning("Disabled (Docker unavailable)")
                st.caption(docker.reason)

    # Live connectivity check
    if st.button("Test GroqCloud Connection & Verify Model IDs", type="secondary"):
        with st.spinner("Contacting GroqCloud API..."):
            result = groq_provider.check_connection()
            st.session_state["groq_conn_check"] = result

    conn_check = st.session_state.get("groq_conn_check")
    if conn_check:
        if conn_check.get("connected"):
            st.success(conn_check["message"])
            avail = conn_check.get("available_models", [])
            if avail:
                availability_map = registry.check_availability(avail)
                status_lines = []
                for m in registry.list_models():
                    ok = availability_map.get(m.model_id, False)
                    icon = "Available" if ok else "NOT FOUND in account"
                    status_lines.append(f"- **{m.name}** (`{m.model_id}`): **{icon}**")
                st.markdown("\n".join(status_lines))
                with st.expander(f"All {len(avail)} GroqCloud models visible to your account"):
                    st.code("\n".join(avail), language="text")
        else:
            st.error(conn_check["message"])

    # Section 2: Model & Pricing Configuration
    st.markdown("---")
    st.markdown("### Configurable Groq Models & Pricing Estimates")
    st.caption(
        "Model IDs and pricing (USD per 1M tokens) persist in SQLite. Leave pricing blank to display `N/A` "
        "instead of inventing rates."
    )

    models = registry.list_models(enabled_only=False)
    for model in models:
        with st.expander(f"{model.name} — `{model.model_id}` ({'Enabled' if model.enabled else 'Disabled'})", expanded=True):
            with st.form(key=f"model_form_{model.key}"):
                c1, c2 = st.columns(2)
                with c1:
                    name_val = st.text_input("Display Name", value=model.name)
                    model_id_val = st.text_input("Groq Model ID", value=model.model_id)
                    desc_val = st.text_input("Description", value=model.description)
                with c2:
                    t1, t2 = st.columns(2)
                    with t1:
                        enabled_val = st.checkbox("Enabled", value=model.enabled)
                    with t2:
                        default_val = st.checkbox("Selected by default", value=model.is_default)

                    p1, p2 = st.columns(2)
                    with p1:
                        temp_val = st.number_input("Temperature", min_value=0.0, max_value=2.0, value=float(model.temperature), step=0.1)
                    with p2:
                        max_tok_val = st.number_input("Max Output Tokens", min_value=64, max_value=32768, value=int(model.max_tokens), step=128)

                    pr1, pr2 = st.columns(2)
                    with pr1:
                        in_price_str = st.text_input(
                            "Input $/1M tokens",
                            value="" if model.input_price_per_1m is None else str(model.input_price_per_1m),
                            placeholder="Leave blank for N/A",
                        )
                    with pr2:
                        out_price_str = st.text_input(
                            "Output $/1M tokens",
                            value="" if model.output_price_per_1m is None else str(model.output_price_per_1m),
                            placeholder="Leave blank for N/A",
                        )

                submitted = st.form_submit_button(f"Save {model.name}", type="primary")
                if submitted:
                    try:
                        in_price = float(in_price_str.strip()) if in_price_str.strip() else None
                        out_price = float(out_price_str.strip()) if out_price_str.strip() else None
                        registry.update_model(
                            model.key,
                            name=name_val,
                            model_id=model_id_val,
                            description=desc_val,
                            enabled=enabled_val,
                            is_default=default_val,
                            temperature=temp_val,
                            max_tokens=int(max_tok_val),
                            input_price_per_1m=in_price,
                            output_price_per_1m=out_price,
                        )
                        st.success(f"Saved configuration for **{name_val}** (`{model_id_val}`).")
                        st.rerun()
                    except ValueError as exc:
                        st.error(f"Invalid configuration: {exc}")

    if st.button("Reset Models & Pricing to Defaults", type="secondary"):
        registry.reset_to_defaults()
        st.success("Model configurations reset to defaults.")
        st.rerun()
