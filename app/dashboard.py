"""Streamlit dashboard: light-mode, read-only presentation over results/ and DuckDB.

Run: python -m streamlit run app/dashboard.py
Optional: set a Gemini key in sidebar Settings for the session or as a server default
(GEMINI_API_KEY / GOOGLE_API_KEY in .env, environment or .streamlit/secrets.toml).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import streamlit as st

# Let `streamlit run app/dashboard.py` import both `nightowl` and `app.*`.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.data import current_db_mtime, load_json  # noqa: E402
from app.styles import inject_styles  # noqa: E402
from app.tabs.ask_data import render_ask_data  # noqa: E402
from app.tabs.experiment import render_experiment  # noqa: E402
from app.tabs.forecast import render_forecast  # noqa: E402
from app.tabs.overview import render_overview  # noqa: E402
from nightowl import nl2sql as nl2sql_mod  # noqa: E402
from nightowl.dashboard_ui import (  # noqa: E402
    CITY_OPTIONS,
    COVERAGE_GAP_MESSAGE,
    COVERAGE_GAP_OPTION_HELP,
    EXPERIMENT_GROUPS,
    HOUR_BANDS,
    filter_summary,
    resolve_api_key,
    resolve_server_api_key,
    resolve_server_model,
)

st.set_page_config(
    page_title="Zippto Night Owl · Analytics",
    page_icon=":material/nights_stay:",
    layout="wide",
)


def reset_filters() -> None:
    """Restore sidebar filters to the full-sample defaults."""
    for key, value in {
        "filter_city": "All",
        "filter_weeks": (9, 16),
        "filter_band": "All hours",
        "filter_group": "All",
    }.items():
        st.session_state[key] = value
    st.session_state.pop("_last_city_pick", None)
    st.session_state.pop("city_trend_chart", None)


# Apply pending click-through selection before the sidebar widgets are instantiated.
if "_pending_city" in st.session_state:
    pending_city = st.session_state.pop("_pending_city")
    if pending_city in CITY_OPTIONS:
        st.session_state["filter_city"] = pending_city
if "nl_history" not in st.session_state:
    st.session_state["nl_history"] = []

inject_styles()

answers = load_json("results/answers.json") or {}
econ = load_json("results/economics.json") or {}
exp = load_json("results/experiment.json") or {}
halo = load_json("results/halo.json") or {}

with st.sidebar:
    st.title(":material/nights_stay: Zippto Night Owl")
    st.caption("Night-delivery analytics workspace")
    st.markdown("**Filters**")
    city = st.selectbox("City", CITY_OPTIONS, key="filter_city",
                        help="Filter KPIs, charts and tables by city.")
    weeks = st.slider("Weeks since launch", 9, 16, (9, 16), key="filter_weeks",
                      help="Live slice covers weeks 9–16; canonical benchmarks stay full-sample.")
    band_label = st.selectbox(
        "Hour band (IST)", list(HOUR_BANDS.keys()), key="filter_band",
        help="00:00–03:59 is Night; use other bands to inspect day-part splits. "
             + COVERAGE_GAP_OPTION_HELP,
    )
    group = st.selectbox("Experiment group", EXPERIMENT_GROUPS, key="filter_group",
                         help="Filter live KPIs by randomised experiment arm.")
    band = HOUR_BANDS[band_label]
    if band == "04-06":
        st.caption(COVERAGE_GAP_MESSAGE)
    st.button("Reset filters", key="reset_filters", on_click=reset_filters,
              icon=":material/restart_alt:", width="stretch")
    st.caption("Charts follow the live slice; canonical benchmarks remain full-sample.")
    st.divider()
    with st.expander("Settings · Gemini API key", expanded=False, icon=":material/key:"):
        st.text_input(
            "Your Gemini API key (optional)",
            type="password",
            key="user_gemini_api_key",
            placeholder="Uses server default if blank",
            help="Session-only; never written to disk.",
        )
        try:
            server_key = resolve_server_api_key(os.environ, st.secrets)
            server_model = resolve_server_model(os.environ, st.secrets)
        except Exception:  # noqa: BLE001 - secrets may be unavailable locally
            server_key = resolve_server_api_key(os.environ)
            server_model = resolve_server_model(os.environ)
        active_key, key_source = resolve_api_key(st.session_state.get("user_gemini_api_key"), server_key)
        if st.button("Test API key", key="test_gemini_key", width="stretch"):
            if not active_key:
                st.error("No API key configured.")
            else:
                try:
                    with st.spinner("Testing connection..."):
                        generate, state = nl2sql_mod.make_gemini_generator(active_key, server_model)
                        generate("Connectivity check: return a DuckDB SELECT 1 AS ok")
                    st.success(f"Connected ({key_source}) via {state.get('model')}.")
                except Exception as e:  # noqa: BLE001
                    st.error(f"Connection failed: {e}")

st.title("Night Owl performance")
st.caption(
    f"Zippto's 00:00–04:00 IST delivery pilot  ·  {filter_summary(city, weeks, band_label, group)}"
)

tabs = st.tabs(["Overview", "Experiment", "Forecast", "Ask the Data"])
db_mtime = current_db_mtime()

with tabs[0]:
    render_overview(city, weeks, band, band_label, group, db_mtime, answers, econ)

with tabs[1]:
    render_experiment(city, db_mtime, exp, halo)

with tabs[2]:
    render_forecast(city, db_mtime)

with tabs[3]:
    render_ask_data(active_key, server_key, server_model, key_source)
