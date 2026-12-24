"""Streamlit dashboard: light-mode, read-only presentation over results/ and DuckDB.

Run: python -m streamlit run app/dashboard.py
Optional: set a Gemini key in sidebar Settings for the session or as a server default
(GEMINI_API_KEY / GOOGLE_API_KEY in .env, environment or .streamlit/secrets.toml).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import altair as alt
import duckdb
import pandas as pd
import streamlit as st

# Let `streamlit run app/dashboard.py` import the nightowl package
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nightowl import nl2sql as nl2sql_mod  # noqa: E402
from nightowl.config import DUCKDB_PATH  # noqa: E402
from nightowl.dashboard_queries import (  # noqa: E402
    city_daily_orders,
    city_weekly_novelty,
    filtered_kpis,
    filtered_unit_economics,
    repeat_rate,
    weekly_metrics,
)
from nightowl.dashboard_ui import (  # noqa: E402
    CITY_OPTIONS,
    EXPERIMENT_GROUPS,
    HOUR_BANDS,
    INTEGER_LABELS,
    MONEY_LABELS,
    PERCENT_LABELS,
    RATE_LABELS,
    filter_summary,
    question_ids,
    question_label,
    question_sql_map,
    relabel_answers,
    resolve_api_key,
    resolve_server_api_key,
    waterfall_steps,
)
from nightowl.simulator import PRESETS, simulate_footprint  # noqa: E402

st.set_page_config(page_title="Zippto Night Owl · Analytics", page_icon="🌙", layout="wide")

NIGHT, DAY, POS, NEG, NEUTRAL = "#245B8A", "#E9A13B", "#2A9D8F", "#D1495B", "#7C8798"
SERIES_OPTIONS = ["Total", "Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
CITY_ORDER = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
QUESTION_SQL = question_sql_map(ROOT / "sql" / "business_questions.sql")


@st.cache_resource
def get_con():
    # Streamlit Cloud starts without the warehouse, so build it on first load
    if not DUCKDB_PATH.exists():
        with st.spinner("First run: building the cleaned DuckDB warehouse from data/raw/orders.csv ..."):
            subprocess.run([sys.executable, "-m", "nightowl.clean"], cwd=str(ROOT), check=True)
            subprocess.run([sys.executable, "-m", "nightowl.questions"], cwd=str(ROOT), check=True)
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    has_views = con.execute(
        "SELECT COUNT(*) FROM duckdb_views() WHERE view_name IN ('cost_sheet', 'q01')"
    ).fetchone()[0]
    if has_views < 2:
        con.close()
        with st.spinner("Initializing SQL views in DuckDB warehouse ..."):
            subprocess.run([sys.executable, "-m", "nightowl.questions"], cwd=str(ROOT), check=True)
        con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    return con


@st.cache_data
def load_json(name: str):
    p = ROOT / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


@st.cache_data
def load_csv(name: str):
    p = ROOT / name
    return pd.read_csv(p) if p.exists() else None


@st.cache_data
def kpis_cached(city: str, weeks: tuple[int, int], band: str | None, group: str) -> dict:
    return filtered_kpis(get_con(), city, weeks, None, group, band)


@st.cache_data
def repeat_cached(city: str, weeks: tuple[int, int], band: str | None, group: str) -> dict:
    return repeat_rate(get_con(), city, weeks, None, group, band)


@st.cache_data
def weekly_metrics_cached(city: str, weeks: tuple[int, int], band: str | None, group: str) -> pd.DataFrame:
    return weekly_metrics(get_con(), city, weeks, None, group, band)


@st.cache_data
def filtered_unit_economics_cached(city: str, weeks: tuple[int, int], band: str | None, group: str) -> pd.DataFrame:
    return filtered_unit_economics(get_con(), city, weeks, None, group, band)


@st.cache_data
def city_daily_cached(city: str, weeks: tuple[int, int], band: str | None, group: str) -> pd.DataFrame:
    return city_daily_orders(get_con(), city, weeks, None, group, band)


@st.cache_data
def city_novelty_cached(city: str) -> pd.DataFrame:
    return city_weekly_novelty(get_con(), city)


@st.cache_data
def forecast_actuals(series: str, granularity: str) -> pd.DataFrame:
    con = get_con()
    city_sql = "" if series == "Total" else "AND o.city = ?"
    params: list = [] if series == "Total" else [series]
    if granularity == "Daily":
        df = con.execute(f"""
            SELECT CAST(o.effective_ts_ist AS DATE) AS date, COUNT(*) AS actual
            FROM orders_clean o
            WHERE o.status = 'DELIVERED' AND o.is_night AND o.is_since_launch {city_sql}
            GROUP BY 1 ORDER BY 1
        """, params).df()
        df["date"] = pd.to_datetime(df["date"])
        return df
    df = con.execute(f"""
        SELECT o.week_num AS week, COUNT(*) AS actual
        FROM orders_clean o
        WHERE o.status = 'DELIVERED' AND o.is_night AND o.is_since_launch {city_sql}
        GROUP BY 1 ORDER BY 1
    """, params).df()
    df["date"] = pd.to_datetime("2026-09-28") + pd.to_timedelta((df["week"] - 9) * 7, unit="D")
    return df[["date", "actual"]]


def brushed_weeks(event, name: str = "brush") -> tuple[float, float] | None:
    """Best-effort extraction of the brushed week range from a Streamlit Altair event."""
    try:
        data = event.selection if hasattr(event, "selection") else event.get("selection")
        if not data:
            return None
        node = data.get(name, data) if isinstance(data, dict) else None
        if not isinstance(node, dict):
            return None
        for key in ("week_num", "week_num:O", "week"):
            val = node.get(key)
            if isinstance(val, (list, tuple)) and len(val) == 2:
                lo, hi = float(val[0]), float(val[1])
                return (min(lo, hi), max(lo, hi))
    except Exception:  # noqa: BLE001 - selection payload is UI-only
        return None
    return None


def pct_text(value) -> str:
    return f"{float(value):.2f}%" if value is not None else "—"


def money_text(value, decimals: int = 0, signed: bool = False) -> str:
    if value is None:
        return "—"
    v = float(value)
    if signed:
        return f"₹{v:+,.{decimals}f}"
    return f"₹{v:,.{decimals}f}"


def chart_theme(chart):
    """Apply the shared light Altair axis, grid and legend styling."""
    return (
        chart.configure_view(strokeWidth=0)
        .configure_axis(
            gridColor="#EDF2F7", gridDash=[3, 3], domainColor="#D9E2EC", tickColor="#D9E2EC",
            labelColor="#5D6B7A", titleColor="#5D6B7A", titleFontWeight="normal",
            labelFontSize=11, titleFontSize=11,
        )
        .configure_legend(
            labelColor="#425466", titleColor="#425466", labelFontSize=11, titleFontSize=11,
        )
    )


def answer_column_config(df: pd.DataFrame) -> dict:
    cfg: dict = {}
    for col in df.columns:
        if col in MONEY_LABELS:
            cfg[col] = st.column_config.NumberColumn(format="%.2f")
        elif col in PERCENT_LABELS:
            cfg[col] = st.column_config.NumberColumn(format="%.2f")
        elif col in INTEGER_LABELS:
            cfg[col] = st.column_config.NumberColumn(format="%d")
        elif col in RATE_LABELS:
            cfg[col] = st.column_config.NumberColumn(format="%.4f")
    return cfg


def reference_answer(question: str, con, note: str) -> dict | None:
    """Run the offline reference SQL for a gold-set question, if one is known."""
    mod = nl2sql_mod
    g = next((x for x in mod.load_gold_expected(con) if x["question"].lower() == question.lower()), None)
    if not g:
        return None
    view_name = f"q{int(g['id'][1:]):02d}" if g["id"].startswith("Q") else None
    ref_sql = g.get("gold_sql") or QUESTION_SQL.get(view_name or "")
    if not ref_sql and view_name:
        view_row = con.execute("SELECT sql FROM duckdb_views() WHERE view_name = ?", [view_name]).fetchone()
        view_sql = view_row[0] if view_row and view_row[0] else None
        if view_sql:
            match = re.search(r"\bAS\s+((?:SELECT|WITH)\b.*)$", view_sql,
                              flags=re.IGNORECASE | re.DOTALL)
            ref_sql = match.group(1) if match else view_sql
    if not ref_sql:
        return {"question": question, "sql": None, "df": None,
                "note": f"{note} No reference SQL is available for this question."}
    try:
        df = mod.run_sandboxed(con, ref_sql)
        return {"question": question, "sql": ref_sql, "df": df, "note": note}
    except Exception as e:  # noqa: BLE001
        return {"question": question, "sql": ref_sql, "df": None,
                "note": f"{note} Preview failed: {e}"}


def answer_question(question: str, api_key: str | None, con) -> dict:
    """Run one Ask-the-Data question through live Gemini or the offline reference fallback."""
    mod = nl2sql_mod
    if not api_key:
        fallback = reference_answer(question, con, "Reference answer (no API key configured — live Gemini disabled).")
        if fallback:
            return fallback
        return {"question": question, "sql": None, "df": None,
                "note": "No API key configured. Pick a gold-set question for the reference answer, "
                        "or add a key in sidebar Settings / set GEMINI_API_KEY to enable live SQL generation."}

    generate, state = mod.make_gemini_generator(api_key, os.environ.get("GEMINI_MODEL"))
    feedback, last_sql, last_err = None, None, None
    for attempt in range(1, mod.MAX_ATTEMPTS + 1):
        try:
            sql_raw, expl = generate(question, feedback)
            last_sql = sql_raw
            sql = mod.strip_sql(sql_raw)
            df = mod.run_sandboxed(con, sql)
            return {"question": question, "sql": sql, "explanation": expl, "df": df,
                    "note": f"{state['model']} · attempt {attempt}"}
        except Exception as e:  # noqa: BLE001
            last_err = str(e)
            feedback = f"Error: {last_err}\nSQL attempted: {last_sql or ''}"
    fallback = reference_answer(
        question, con,
        f"Reference answer (live Gemini unavailable after {mod.MAX_ATTEMPTS} attempts; showing offline result).",
    )
    if fallback:
        return fallback
    return {"question": question, "sql": last_sql, "df": None,
            "note": f"Failed after retries: {last_err}"}


answers = load_json("results/answers.json") or {}
econ = load_json("results/economics.json") or {}
exp = load_json("results/experiment.json") or {}
halo = load_json("results/halo.json") or {}
fc = load_json("results/forecast.json") or {}
nl = load_json("results/nl2sql.json")

st.markdown(
    """
    <style>
      :root { --ink:#17212B; --muted:#5D6B7A; --line:#DDE5EE; --accent:#245B8A; --accent-soft:#EEF4FA; }
      .stApp { background:#F5F7FA; }
      .block-container { max-width: 1460px; padding-top: 1.9rem; padding-bottom: 3rem; }
      [data-testid="stSidebar"] { background:#FFFFFF; border-right:1px solid var(--line); }
      [data-testid="stSidebar"] h1 { font-size: 1.38rem !important; font-weight: 760 !important;
                                     letter-spacing:-.02em; margin-bottom:.1rem; }
      [data-testid="stSidebar"] hr { margin: .85rem 0; }
      h1 { font-size: 1.95rem !important; font-weight: 760 !important; letter-spacing: -.03em;
           color: var(--ink); margin-bottom:.1rem; }
      h2, h3 { color: var(--ink) !important; letter-spacing: -.02em; }
      h3 { font-size: 1.2rem !important; font-weight: 700 !important; margin-top: .55rem !important; }
      [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {
          color: var(--muted); font-size: .82rem; line-height: 1.45;
      }
      div[data-testid="stMetric"] { background:#FFFFFF; border:1px solid var(--line); border-radius:14px;
          padding:.78rem .95rem .72rem; box-shadow:0 2px 8px rgba(23,33,51,.035); }
      div[data-testid="stMetricLabel"] p { color:var(--muted) !important; font-size:.76rem !important;
          font-weight:650 !important; letter-spacing:.015em; }
      div[data-testid="stMetricValue"] { color:var(--ink) !important; font-size:1.42rem !important;
          font-weight:740 !important; letter-spacing:-.02em; }
      div[data-testid="stMetricDelta"] { font-size:.76rem !important; }
      div[class*="st-key-card_"] { background:#FFFFFF; border:1px solid var(--line); border-radius:16px;
          padding:1rem 1.1rem .95rem; box-shadow:0 4px 16px rgba(23,33,51,.045); }
      div[data-testid="stTabs"] [role="tablist"] { gap:.35rem; border-bottom:1px solid var(--line);
          padding-bottom:.35rem; }
      div[data-testid="stTabs"] button[role="tab"] { border-radius:999px; padding:.42rem .95rem;
          font-weight:650; color:var(--muted); }
      div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] { background:var(--accent-soft);
          color:var(--accent); }
      div[data-testid="stTabs"] button[role="tab"]:hover { color:var(--accent); }
      div[data-testid="stExpander"] { border:1px solid var(--line); border-radius:12px;
          background:rgba(255,255,255,.78); }
      div[data-testid="stExpander"] summary { font-weight:600; color:#34465A; }
      div[data-testid="stPills"] button { border-radius:999px !important; }
      .stButton > button, button[data-testid="stBaseButton-secondaryFormSubmit"] {
          border-radius:10px; font-weight:650; }
      div[data-testid="stSidebar"] div[data-testid="stExpander"] { background:#F9FBFD; }
      div[data-testid="stForm"] { border:1px solid var(--line); border-radius:14px;
          padding:1rem 1rem .85rem; background:#FBFCFE; }
      hr { border-color:var(--line); }
    </style>
    """,
    unsafe_allow_html=True,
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


with st.sidebar:
    st.title("🌙 Zippto Night Owl")
    st.caption("Night-delivery analytics workspace")
    st.markdown("**Filters**")
    city = st.selectbox("City", CITY_OPTIONS, key="filter_city",
                        help="Filter KPIs, charts and tables by city.")
    weeks = st.slider("Weeks since launch", 9, 16, (9, 16), key="filter_weeks",
                      help="Live slice covers weeks 9–16; canonical benchmarks stay full-sample.")
    band_label = st.selectbox("Hour band (IST)", list(HOUR_BANDS.keys()), key="filter_band",
                              help="00:00–03:59 is Night; use other bands to inspect day-part splits.")
    group = st.selectbox("Experiment group", EXPERIMENT_GROUPS, key="filter_group",
                         help="Filter live KPIs by randomised experiment arm.")
    band = HOUR_BANDS[band_label]
    st.button("Reset filters", key="reset_filters", on_click=reset_filters)
    st.caption("Charts follow the live slice; canonical benchmarks remain full-sample.")
    st.divider()
    with st.expander("Settings · Gemini API key", expanded=False):
        st.text_input(
            "Your Gemini API key (optional)",
            type="password",
            key="user_gemini_api_key",
            help="Used only for this browser session; never written to disk. Leave blank to use the server default.",
        )
        try:
            server_key = resolve_server_api_key(os.environ, st.secrets)
        except Exception:  # noqa: BLE001 - secrets may be unavailable locally
            server_key = resolve_server_api_key(os.environ)
        active_key, key_source = resolve_api_key(st.session_state.get("user_gemini_api_key"), server_key)
        st.caption(f"Ask-the-Data key source: {key_source}. Server default reads `.env`, "
                   "process environment or `.streamlit/secrets.toml`.")

st.title("Night Owl performance")
st.caption("Zippto's 00:00–04:00 IST delivery pilot · "
           f"Live slice: {filter_summary(city, weeks, band_label, group)}")

tabs = st.tabs(["Overview", "Experiment", "Forecast", "Ask the Data"])

# Tab 1: live KPIs, trends, simulator, city detail and question browser
with tabs[0]:
    st.subheader("Live KPIs")
    k = kpis_cached(city, weeks, band, group)
    fed = filtered_unit_economics_cached(city, weeks, band, group)
    rr = repeat_cached(city, weeks, band, group)
    total_delivered = int(fed["delivered_orders"].sum()) if len(fed) else 0
    var_cm_order = float(fed["variable_cm"].sum()) / total_delivered if total_delivered else None
    st.caption("Updates with the sidebar slice · hover the ⓘ on a card for its definition.")

    r1 = st.columns(4)
    r1[0].metric("Delivered orders", f"{int(k['delivered_orders'] or 0):,}",
                 help="Cleaned, delivered orders in the active slice.")
    r1[1].metric("Net GMV", money_text(k["net_gmv"]),
                 help="Delivered GMV plus refund rows (net of refunds).")
    r1[2].metric("AOV", money_text(k["aov"]),
                 help="Average delivered order value (GMV).")
    r1[3].metric("Variable CM / order", money_text(var_cm_order, 2, signed=True),
                 help="Net revenue minus rider and packaging cost per delivered order. "
                      "The fixed night-store pool is excluded.")
    r2 = st.columns(4)
    r2[0].metric("Night share", pct_text(k["night_share_pct"]),
                 help="Night delivered orders (00:00–03:59 IST) as % of delivered orders in the slice.")
    r2[1].metric("Repeat rate", pct_text(rr["repeat_rate_pct"]),
                 help="Customers with 2+ delivered orders in the slice, as % of customers with 1+.")
    r2[2].metric("On-time %", pct_text(k["on_time_pct"]),
                 help="Delivered within promised minutes, as % of delivered orders.")
    r2[3].metric("Refund rate", pct_text(k["refund_rate_pct"]),
                 help="Refunded GMV as % of delivered GMV.")

    st.divider()
    st.subheader("Trends & margin")
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        with st.container(border=True, key="card_weekly_trend"):
            st.markdown("**Weekly trend**")
            metric = st.radio("Metric", ["Orders", "Net GMV", "Night share %"], horizontal=True,
                              key="weekly_metric", label_visibility="collapsed")
            wm = weekly_metrics_cached(city, weeks, band, group)
            if len(wm):
                brush = alt.selection_interval(encodings=["x"], name="brush")
                if metric == "Night share %":
                    cdf = wm[["week_num", "night_share_pct"]].rename(columns={"night_share_pct": "value"})
                    base_ch = alt.Chart(cdf).encode(x=alt.X("week_num:O", title="Week"))
                    chart = base_ch.mark_line(point=alt.OverlayMarkDef(size=55, filled=True), color=NIGHT,
                                              strokeWidth=2.5).encode(
                        y=alt.Y("value:Q", title="Night share %"),
                        tooltip=[alt.Tooltip("week_num:O", title="Week"), alt.Tooltip("value:Q", format=".2f")],
                    ).add_params(brush).properties(height=265)
                else:
                    col_n, col_d = (("night_orders", "day_orders") if metric == "Orders"
                                    else ("night_net_gmv", "day_net_gmv"))
                    long = wm.melt(id_vars="week_num", value_vars=[col_n, col_d],
                                   var_name="window", value_name="value")
                    long["window"] = long["window"].map({col_n: "Night", col_d: "Day"})
                    legend_sel = alt.selection_point(fields=["window"], bind="legend")
                    chart = alt.Chart(long).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
                        x=alt.X("week_num:O", title="Week"),
                        y=alt.Y("value:Q", title=metric),
                        color=alt.Color("window:N", scale=alt.Scale(domain=["Night", "Day"], range=[NIGHT, DAY]),
                                        legend=alt.Legend(title=None, orient="top")),
                        opacity=alt.condition(legend_sel, alt.value(1), alt.value(0.22)),
                        tooltip=[alt.Tooltip("week_num:O", title="Week"), "window",
                                 alt.Tooltip("value:Q", format=",.2f")],
                    ).add_params(legend_sel, brush).properties(height=265)
                event = st.altair_chart(chart_theme(chart), width="stretch", key="weekly_chart",
                                        on_select="rerun", selection_mode=["brush"])
                rng = brushed_weeks(event)
                if rng:
                    lo_w, hi_w = rng
                    sub = wm[(wm["week_num"] >= lo_w) & (wm["week_num"] <= hi_w)]
                    if len(sub):
                        st.caption(
                            f"Selected weeks {int(sub['week_num'].min())}–{int(sub['week_num'].max())}: "
                            f"{int(sub[['night_orders', 'day_orders']].to_numpy().sum()):,} orders · "
                            f"net GMV ₹{(sub['night_net_gmv'] + sub['day_net_gmv']).sum():,.0f} · "
                            f"night share {100.0 * sub['night_orders'].sum() / max(1, (sub['night_orders'] + sub['day_orders']).sum()):.2f}%.")
                else:
                    st.caption("Drag across weeks to brush a range · click a legend item to isolate it.")
                with st.expander("Weekly data table"):
                    st.dataframe(wm, hide_index=True, width="stretch")
            else:
                st.caption("No delivered orders in this slice.")

    with right:
        with st.container(border=True, key="card_waterfall"):
            wh_l, wh_r = st.columns([1.5, 1], vertical_alignment="bottom")
            wh_l.markdown(
                "**Margin waterfall**  \n"
                "<span style='color:#5D6B7A;font-size:.8rem'>₹ per delivered order · canonical</span>",
                unsafe_allow_html=True,
            )
            wf = econ.get("waterfall", {})
            if wf:
                with wh_r:
                    wf_mode = st.radio("Window", ["Night", "Day"], horizontal=True, key="wf_window",
                                       label_visibility="collapsed")
                w = wf[wf_mode.lower()]
                wdf = pd.DataFrame(waterfall_steps(w))
                labels = ["Net revenue", "Rider", "Packaging", "Store pool", "Net CM"]
                wbase = alt.Chart(wdf).encode(
                    x=alt.X("label:N", sort=labels, title=None,
                            axis=alt.Axis(labelAngle=0, labelLimit=80, labelFontSize=11)))
                wbars = wbase.mark_bar(size=42, cornerRadius=4).encode(
                    y=alt.Y("low:Q", title="₹ per delivered order"), y2="high:Q",
                    color=alt.Color("type:N", scale=alt.Scale(domain=["Revenue", "Cost", "Net CM"],
                                                              range=[NIGHT, NEG, POS]), legend=None),
                    tooltip=[alt.Tooltip("label:N", title="Step"),
                             alt.Tooltip("value:Q", title="₹ / order", format="+,.2f")])
                st.altair_chart(chart_theme(wbars.properties(height=265)), width="stretch")
                st.caption("Hover the bars for values · switch Night / Day above.")
                with st.expander("Method & break-even detail"):
                    night_w, day_w = wf["night"], wf["day"]
                    st.markdown(
                        f"- Night **₹{night_w['cm_per_order']:,.2f}** per order "
                        f"(variable ₹{econ['night_breakeven_overall']['night_var_cm_per_order']:,.2f} − fixed pool "
                        f"₹{night_w['night_store_cost']:,.0f}).\n"
                        f"- Day **₹{day_w['cm_per_order']:,.2f}** per order.\n"
                        f"- Break-even **{econ['night_breakeven_overall']['night_breakeven_orders_per_store_night']:.2f}** "
                        f"vs current **{econ['night_breakeven_overall']['night_current_orders_per_store_night']:.2f}** "
                        f"orders/store-night · pool ₹{econ['store_night_spine']['store_night_cost_total']:,.0f} "
                        f"over {econ['store_night_spine']['spine_rows']} store-nights."
                    )

    st.divider()
    st.subheader("CFO what-if lab")
    st.caption("Adjust the footprint and pricing levers to test scenarios against the canonical night baseline.")
    ctrl_col, out_col = st.columns([1, 1.25], gap="large")
    with ctrl_col:
        with st.container(border=True, key="card_levers"):
            st.markdown("**Levers**")
            preset = st.pills("Quick presets", list(PRESETS.keys()), selection_mode="single",
                              default="Status Quo (16)", key="cfo_preset")
            preset = preset or "Status Quo (16)"
            seed = PRESETS[preset]
            st.caption("Active night stores per city (0–4)")
            p1, p2 = st.columns(2)
            p3, p4 = st.columns(2)
            stores_input: dict[str, int] = {}
            stores_input["Bengaluru"] = p1.slider("Bengaluru", 0, 4, seed["Bengaluru"], key=f"st_blr_{preset}")
            stores_input["Mumbai"] = p2.slider("Mumbai", 0, 4, seed["Mumbai"], key=f"st_mum_{preset}")
            stores_input["Gurugram"] = p3.slider("Gurugram", 0, 4, seed["Gurugram"], key=f"st_gur_{preset}")
            stores_input["Hyderabad"] = p4.slider("Hyderabad", 0, 4, seed["Hyderabad"], key=f"st_hyd_{preset}")
            st.caption("Pricing & demand")
            s1, s2 = st.columns(2)
            target_aov = s1.slider("Target AOV (₹)", 450, 650, 475, step=5, key="cfo_aov")
            delivery_fee = s2.slider("Delivery fee (₹)", 0.0, 50.0, 11.58, step=0.5, key="cfo_fee")
            retention = st.slider("Demand retention when consolidating (%)", 50, 100, 100, step=5,
                                  key="cfo_ret")

    with out_col:
        if econ.get("by_city_night") and econ.get("breakeven_by_city"):
            sim = simulate_footprint(econ, stores_input, target_aov=target_aov,
                                     delivery_fee=delivery_fee, retention_pct=retention)
            m1, m2 = st.columns(2)
            m1.metric("Projected Night CM", money_text(sim["projected_cm"], signed=True),
                      delta=f"{sim['delta_vs_baseline']:+,.0f} vs baseline")
            m2.metric("Projected CM / order", money_text(sim["projected_cm_per_order"], 2, signed=True),
                      delta=f"{sim['projected_cm_per_order'] - sim['baseline_cm_per_order']:+.2f} vs baseline")
            m3, m4 = st.columns(2)
            m3.metric("Fixed store cost saved", money_text(sim["fixed_cost_saved"]),
                      delta=f"active stores: {sim['active_stores']}/16")
            m4.metric("Break-even status", "Profit" if sim["profitable"] else "Loss",
                      delta=f"orders retained: {sim['projected_orders']:,.0f} / {sim['baseline_orders']:,}",
                      delta_color="normal" if sim["profitable"] else "inverse",
                      help="Profit when projected night contribution margin is zero or positive.")
            with st.container(border=True, key="card_cfo_scenario"):
                st.markdown("**Scenario vs baseline**")
                before_after = pd.DataFrame([
                    {"scenario": "Actual baseline", "night_cm": sim["baseline_cm"]},
                    {"scenario": "Simulated lever set", "night_cm": sim["projected_cm"]},
                ])
                ba_chart = alt.Chart(before_after).mark_bar(size=58, cornerRadius=4).encode(
                    x=alt.X("scenario:N", title=None),
                    y=alt.Y("night_cm:Q", title="Night contribution margin (₹)"),
                    color=alt.Color("scenario:N", scale=alt.Scale(
                        domain=["Actual baseline", "Simulated lever set"],
                        range=[NEUTRAL, POS if sim["profitable"] else NEG]), legend=None),
                    tooltip=["scenario", alt.Tooltip("night_cm:Q", format=",.2f")],
                ).properties(height=195)
                st.altair_chart(chart_theme(ba_chart), width="stretch")
                st.caption("Hover bars for values.")
            with st.expander("Simulated city detail"):
                st.dataframe(pd.DataFrame(sim["by_city"]), hide_index=True, width="stretch")
            with st.expander("How the model works"):
                st.caption("Each active store costs ₹2,300/night × 56 nights. Reducing stores below 4 in a city "
                           "retains the demand-retention share of that city's night orders; 0 stores exits the city. "
                           "Target AOV scales the 22% net goods margin after city discount/refund rates; the "
                           "delivery fee adds per order.")

    st.divider()
    st.subheader("City economics")
    with st.container(border=True, key="card_city_trend"):
        head_l, head_r = st.columns([3, 1], vertical_alignment="bottom")
        head_l.markdown(
            "**Daily delivered orders by city**  \n"
            "<span style='color:#5D6B7A;font-size:.8rem'>Live slice · hover for values · scroll to zoom · drag to pan</span>",
            unsafe_allow_html=True,
        )
        cs = city_daily_cached(city, weeks, band, group)
        if len(cs):
            long_city = cs.rename(columns={"date": "date", "orders": "orders"})
            long_city["date"] = pd.to_datetime(long_city["date"])
            with head_r:
                use_ma = st.toggle("7-day rolling average", value=False, key="trend_ma")
            if use_ma:
                long_city["orders"] = long_city.groupby("city")["orders"].transform(
                    lambda s: s.rolling(7, min_periods=1).mean())
            nearest = alt.selection_point(nearest=True, on="pointerover", fields=["date"], empty=False)
            cbase = alt.Chart(long_city).encode(
                x=alt.X("date:T", title=None),
                y=alt.Y("orders:Q", title="Delivered orders" + (" (7-day avg)" if use_ma else "")),
                color=alt.Color("city:N", scale=alt.Scale(domain=CITY_ORDER, range=[NIGHT, DAY, POS, NEG]),
                                legend=alt.Legend(title=None, orient="top")),
            )
            clines = cbase.mark_line(strokeWidth=2).encode(
                tooltip=[alt.Tooltip("date:T", title="Date"), "city", alt.Tooltip("orders:Q", format=",.2f")])
            cpoints = cbase.mark_point(size=60, filled=True).encode(
                opacity=alt.condition(nearest, alt.value(1), alt.value(0)),
                tooltip=[alt.Tooltip("date:T", title="Date"), "city", alt.Tooltip("orders:Q", format=",.2f")])
            crule = alt.Chart(long_city).transform_filter(nearest).mark_rule(
                color=NEUTRAL, strokeDash=[4, 4]).encode(x="date:T")
            city_chart = (clines + cpoints + crule).add_params(nearest).interactive().properties(height=270)
            st.altair_chart(chart_theme(city_chart), width="stretch")
        else:
            st.caption("No delivered orders in this slice.")

    t1, t2 = st.columns(2, gap="large")
    with t1:
        with st.expander("Canonical night economics by city"):
            if econ.get("by_city_night"):
                cdf = pd.DataFrame(econ["by_city_night"])
                st.dataframe(cdf[["city", "night_delivered_orders", "night_orders_per_store_night",
                                  "contribution_margin", "cm_per_night_order"]],
                             hide_index=True, width="stretch", column_config={
                                 "city": "City",
                                 "night_delivered_orders": "Night orders",
                                 "night_orders_per_store_night": "Orders / store-night",
                                 "contribution_margin": st.column_config.NumberColumn("Night CM (₹)", format="%.0f"),
                                 "cm_per_night_order": st.column_config.NumberColumn("CM / order (₹)", format="%.2f"),
                             })
        with st.expander("Live filtered unit economics"):
            if len(fed):
                st.dataframe(fed[["city", "delivered_orders", "net_revenue", "variable_cm", "variable_cm_per_order"]],
                             hide_index=True, width="stretch", column_config={
                                 "city": "City",
                                 "delivered_orders": "Delivered orders",
                                 "net_revenue": st.column_config.NumberColumn("Net revenue (₹)", format="%.2f"),
                                 "variable_cm": st.column_config.NumberColumn("Variable CM (₹)", format="%.2f"),
                                 "variable_cm_per_order": st.column_config.NumberColumn(
                                     "Variable CM / order (₹)", format="%.2f"),
                             })
                st.caption("Variable CM excludes the canonical fixed night-store pool "
                           "(₹2,060,800 over 896 store-nights).")
            else:
                st.caption("No delivered/refunded orders in this filter slice.")
    with t2:
        with st.expander("Break-even sensitivity by city"):
            if econ.get("breakeven_by_city"):
                bdf = pd.DataFrame(econ["breakeven_by_city"])
                st.dataframe(bdf[["city", "current_orders_per_store_night", "breakeven_orders_per_store_night",
                                  "breakeven_aov", "breakeven_delivery_fee_per_order"]],
                             hide_index=True, width="stretch", column_config={
                                 "city": "City",
                                 "current_orders_per_store_night": st.column_config.NumberColumn(
                                     "Current orders / store-night", format="%.2f"),
                                 "breakeven_orders_per_store_night": st.column_config.NumberColumn(
                                     "Break-even orders / store-night", format="%.2f"),
                                 "breakeven_aov": st.column_config.NumberColumn("Break-even AOV (₹)", format="%.0f"),
                                 "breakeven_delivery_fee_per_order": st.column_config.NumberColumn(
                                     "Break-even fee (₹)", format="%.2f"),
                             })

    st.divider()
    st.subheader("Business questions")
    with st.container(border=True, key="card_questions"):
        st.caption("Canonical since-launch answers (weeks 9–16). Pick a question to inspect its answer table "
                   "and reference SQL.")
        qids = question_ids(answers)
        if qids:
            left_q, right_q = st.columns([1.25, 2], gap="large")
            with left_q:
                labels = [question_label(qid, answers) for qid in qids]
                label = st.radio("Select question", labels, key="question_picker")
            qid = qids[labels.index(label)]
            qa = answers["answers"][qid]
            with right_q:
                st.markdown(f"**Q{int(qid[1:])}.** {qa['question']}")
                shown = relabel_answers(pd.DataFrame(qa["rows"]))
                if shown.shape == (1, 1):
                    col = shown.columns[0]
                    value = shown.iloc[0, 0]
                    value_text = f"{int(value):,}" if col in INTEGER_LABELS and pd.notna(value) else str(value)
                    st.metric(col, value_text)
                else:
                    st.dataframe(shown, hide_index=True, width="stretch",
                                 column_config=answer_column_config(shown))
                if qid == "q12" and answers.get("q12_lift_pct") is not None:
                    st.caption(f"ITT lift: **+{answers['q12_lift_pct']:.2f}%** night orders per assigned user "
                               "(free_delivery vs control).")
                sql_parts = []
                if qid in QUESTION_SQL:
                    sql_parts.append((f"{qid} view", QUESTION_SQL[qid]))
                if qid == "q12" and "q12_lift" in QUESTION_SQL:
                    sql_parts.append(("q12_lift view", QUESTION_SQL["q12_lift"]))
                if sql_parts:
                    with st.expander("SQL query"):
                        for name, sql in sql_parts:
                            st.caption(name)
                            st.code(sql, language="sql")

# Tab 2: experiment, novelty and halo
with tabs[1]:
    st.subheader("Free-delivery experiment")
    st.caption("Randomised ITT readout · 42,000 assigned users · weeks 9–16. "
               "Select a city in the sidebar to highlight its subgroup row and city novelty view.")
    if exp:
        itt = exp["itt"]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Frequency lift", f"{itt['frequency']['lift_pct']:+.2f}%",
                  delta=f"treat {itt['frequency']['treat_mean']:.4f} vs control {itt['frequency']['control_mean']:.4f}",
                  help="Night orders per assigned user, free_delivery vs control (ITT).")
        c2.metric("Conversion lift", f"{itt['conversion']['lift_pct']:+.2f}%",
                  delta=f"{itt['conversion']['treat_pct']:.2f}% vs {itt['conversion']['control_pct']:.2f}%",
                  help="Share of assigned users placing at least one order.")
        c3.metric("AOV difference", f"₹{itt['aov']['treat_mean'] - itt['aov']['control_mean']:+.2f}",
                  delta=f"p={itt['aov']['welch']['p']:.3f}", help="Welch test on delivered order value.")
        c4.metric("CM per assigned user", f"₹{itt['contribution_margin_per_user']['diff']:+.2f}",
                  delta=f"treat ₹{itt['contribution_margin_per_user']['treat_mean']:.2f} vs "
                        f"control ₹{itt['contribution_margin_per_user']['control_mean']:.2f}",
                  delta_color="inverse", help="Contribution margin allocated per assigned user.")

        left, right = st.columns([1.15, 1], gap="large")
        with left:
            with st.container(border=True, key="card_novelty"):
                st.markdown("**Novelty decay**")
                nov_metric = st.radio("Metric", ["Frequency lift %", "Orders per user: treat vs control"],
                                      horizontal=True, key="novelty_metric", label_visibility="collapsed")
                if city != "All":
                    wdf = city_novelty_cached(city).copy()
                    wdf["week_num"] = wdf["week"]
                    st.caption(f"City view: **{city}** · hover for values.")
                else:
                    wdf = pd.DataFrame(exp["novelty"]["weekly"]).sort_values("week").copy()
                    wdf["week_num"] = wdf["week"]
                tip_cols = [c for c in ["week", "orders_treat", "orders_control", "orders_per_user_treat",
                                        "orders_per_user_control", "lift_pct", "p"] if c in wdf.columns]
                nearest = alt.selection_point(nearest=True, on="pointerover", fields=["week"], empty=False)
                if nov_metric == "Frequency lift %":
                    nbase = alt.Chart(wdf).encode(x=alt.X("week:O", title="Week"))
                    nlayers = []
                    if "lift_ci95_low_pct" in wdf.columns and wdf["lift_ci95_low_pct"].notna().any():
                        nlayers.append(nbase.mark_area(opacity=0.16, color=NIGHT).encode(
                            y=alt.Y("lift_ci95_low_pct:Q", title="Frequency lift %"),
                            y2="lift_ci95_high_pct:Q"))
                        nlayers.append(nbase.mark_line(color=NIGHT, strokeWidth=2, opacity=0.32).encode(
                            y="lift_ci95_high_pct:Q"))
                        nlayers.append(nbase.mark_line(color=NIGHT, strokeWidth=2, opacity=0.32).encode(
                            y="lift_ci95_low_pct:Q"))
                    nlayers.append(nbase.mark_line(point=True, color=NIGHT, strokeWidth=2.5).encode(
                        y="lift_pct:Q", tooltip=tip_cols))
                    nlayers.append(alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(
                        strokeDash=[4, 4], color="#9AA7B5").encode(y="y:Q"))
                    nlayers.append(alt.Chart(wdf).transform_filter(nearest).mark_rule(
                        color=NEUTRAL, strokeDash=[4, 4]).encode(x="week:O"))
                else:
                    nlong = wdf.melt(id_vars=["week"], value_vars=["orders_per_user_treat",
                                                                     "orders_per_user_control"],
                                     var_name="group", value_name="orders_per_user")
                    nlong["group"] = nlong["group"].map({
                        "orders_per_user_treat": "free_delivery (treat)", "orders_per_user_control": "control"})
                    nbase = alt.Chart(nlong).encode(x=alt.X("week:O", title="Week"))
                    nlayers = [
                        nbase.mark_line(point=True, strokeWidth=2.2).encode(
                            y=alt.Y("orders_per_user:Q", title="Night orders per assigned user"),
                            color=alt.Color("group:N", scale=alt.Scale(
                                domain=["free_delivery (treat)", "control"], range=[NIGHT, DAY]),
                                legend=alt.Legend(title=None, orient="top")),
                            tooltip=[alt.Tooltip("week:O", title="Week"), "group",
                                     alt.Tooltip("orders_per_user:Q", format=".4f")]),
                        alt.Chart(nlong).transform_filter(nearest).mark_rule(
                            color=NEUTRAL, strokeDash=[4, 4]).encode(x="week:O"),
                    ]
                st.altair_chart(chart_theme(alt.layer(*nlayers).add_params(nearest).properties(height=265)),
                                width="stretch")
                st.caption("Hover for values · the vertical rule follows the pointer.")
                with st.expander("Weekly novelty table"):
                    show_cols = [c for c in ["week", "orders_treat", "orders_control", "orders_per_user_treat",
                                             "orders_per_user_control", "lift_pct", "lift_ci95_low_pct",
                                             "lift_ci95_high_pct", "p"] if c in wdf.columns]
                    st.dataframe(wdf[show_cols], hide_index=True, width="stretch")
        with right:
            with st.container(border=True, key="card_subgroups"):
                sh_l, sh_r = st.columns([1.2, 1], vertical_alignment="bottom")
                sh_l.markdown("**Subgroup frequency lift**")
                with sh_r:
                    show_ref = st.toggle("Overall ITT reference", value=True, key="subgroup_ref")
                gaps = exp.get("subgroups", {})
                srows = []
                for sl in ("city", "tenure"):
                    for r in gaps.get(sl, []):
                        srows.append({"slice": sl, "subgroup": r["subgroup"], "lift_pct": r["lift_pct"],
                                      "lo": r["lift_ci95_low_pct"], "hi": r["lift_ci95_high_pct"],
                                      "freq_treat": r["freq_treat"], "freq_control": r["freq_control"]})
                sdf = pd.DataFrame(srows)
                sdf["selected"] = sdf["subgroup"].str.lower() == city.lower() if city != "All" else False
                shover = alt.selection_point(on="pointerover", fields=["subgroup"], empty=False)
                serr = alt.Chart(sdf).mark_rule(strokeWidth=2, opacity=0.72).encode(
                    y=alt.Y("subgroup:N", title=None, sort=None), x="lo:Q", x2="hi:Q",
                    color=alt.condition(alt.datum.selected, alt.value(DAY), alt.value(NIGHT)))
                spts = alt.Chart(sdf).mark_point(filled=True).encode(
                    y=alt.Y("subgroup:N", title=None, sort=None),
                    x=alt.X("lift_pct:Q", title="Frequency lift %"),
                    color=alt.condition(alt.datum.selected, alt.value(DAY), alt.value(NIGHT)),
                    size=alt.condition(alt.datum.selected, alt.value(230), alt.value(85)),
                    opacity=alt.condition(shover, alt.value(1), alt.value(0.82)),
                    tooltip=["slice", "subgroup", "freq_treat", "freq_control", "lift_pct", "lo", "hi"])
                slayers = [serr, spts]
                if show_ref:
                    overall_lift = float(exp["itt"]["frequency"]["lift_pct"])
                    slayers.append(alt.Chart(pd.DataFrame({"x": [overall_lift]})).mark_rule(
                        color=NIGHT, strokeDash=[5, 5]).encode(x="x:Q"))
                slayers.append(alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(
                    strokeDash=[3, 3], color="#9AA7B5").encode(x="x:Q"))
                st.altair_chart(chart_theme(alt.layer(*slayers).add_params(shover).properties(height=265)),
                                width="stretch")
                hint = "Hover a row for estimates and CI."
                if city != "All":
                    hint += f" **{city}** is highlighted."
                st.caption(hint)

        with st.expander("Model adjustments & A/A balance"):
            adj = exp.get("adjusted_itt", {})
            if adj:
                st.caption(f"Adjusted frequency lift: OLS +{adj['regression_adjusted']['treat_effect_lift_pct']:.2f}% · "
                           f"CUPED +{adj['cuped']['lift_pct']:.2f}% (p={adj['cuped']['p']:.2e}).")
            st.markdown("**A/A balance (pre-launch weeks 1–8)**")
            aat = pd.DataFrame(exp["aa_balance"]["tests"])
            st.dataframe(aat[["covariate", "test", "stat", "p", "mean_treat", "mean_control", "pass_p_gt_0.05"]],
                         hide_index=True, width="stretch")

    st.divider()
    st.subheader("Daytime halo & cannibalisation")
    if halo:
        d = halo["did"]
        c1, c2, c3 = st.columns(3)
        c1.metric("Daytime orders DiD", f"{d['day_orders']['did_coef']:+.4f}",
                  delta=f"p={d['day_orders']['did_p']:.3f}",
                  help="Experimental difference-in-differences coefficient on daytime orders.")
        c2.metric("Daytime GMV DiD", f"₹{d['day_gmv']['did_coef']:+.2f}",
                  delta=f"p={d['day_gmv']['did_p']:.3f}",
                  help="Difference-in-differences on daytime GMV; read alongside robustness checks.")
        c3.metric("PSM ATT (day orders/user)", f"{halo['psm']['att']['att_post_day_orders']:+.3f}",
                  delta=f"p={halo['psm']['att']['p']:.3f}",
                  help="Observational matched contrast alongside the randomised DiD.")
        st.caption("Hover the ⓘ icons for test definitions.")
        with st.expander("Halo test notes"):
            st.markdown(
                "- **DiD** compares the change in daytime outcomes after launch against the control arm.\n"
                "- **PSM ATT** matches treated and control users on pre-launch observables and is observational.\n"
                "- **GMV sensitivity:** check winsorising, dropping top users and log transforms before relying "
                "on a GMV conclusion."
            )

# Tab 3: forecast
with tabs[2]:
    st.subheader("4-week night demand forecast")
    st.caption("Weeks 17–20 · 23 Nov – 20 Dec 2026 · canonical forecast. "
               "Scroll to zoom, drag to pan and hover for values.")
    fcf = load_csv("results/forecast.csv")
    if fc and fcf is not None:
        fw = pd.DataFrame(fc["four_week_summary"])
        fw["model"] = fw["series"].map(fc["selected_model_per_series"])
        tot = fw[fw["series"] == "Total"].iloc[0]
        c1, c2, c3 = st.columns(3)
        c1.metric("Total 4-week forecast", f"{tot['yhat_4wk']:,.0f}",
                  delta=f"{tot['vs_last_4wk_pct']:+.2f}% vs last 4 weeks")
        c2.metric("95% prediction interval", f"{tot['lo95_4wk']:,.0f} – {tot['hi95_4wk']:,.0f}",
                  help="Conformal interval from rolling-origin backtest residuals.")
        c3.metric("Total-series backtest WAPE", f"{fc['total_series_4wk'][0]['WAPE_pct']:.2f}%",
                  delta=f"best: {fc['total_series_4wk'][0]['model']}", delta_color="off")
        default_series = city if city != "All" else "Total"
        with st.container(border=True, key="card_forecast_controls"):
            st.markdown("**Forecast controls**")
            fcol1, fcol2, fcol3, fcol4, fcol5 = st.columns([1.4, 1.15, .7, .7, 1.1],
                                                             vertical_alignment="bottom")
            with fcol1:
                series = st.selectbox("Series", SERIES_OPTIONS, index=SERIES_OPTIONS.index(default_series),
                                      key=f"fc_series_{default_series}",
                                      help="Starts on the sidebar city when one is selected.")
            with fcol2:
                granularity = st.radio("Granularity", ["Weekly", "Daily"], horizontal=True,
                                       key="fc_granularity")
            with fcol3:
                show80 = st.checkbox("80% PI", value=True, key="fc_show80")
            with fcol4:
                show95 = st.checkbox("95% PI", value=True, key="fc_show95")
            with fcol5:
                st.caption(f"Model: **{fc['selected_model_per_series'][series]}**")

        act = forecast_actuals(series, granularity)
        if granularity == "Weekly":
            fw_s = pd.DataFrame(fc["weekly_forecast"])
            fw_s = fw_s[fw_s["series"] == series].copy()
            fdf = fw_s.rename(columns={"yhat_orders": "yhat"})[["week", "yhat", "lo80", "hi80", "lo95", "hi95",
                                                                "week_start"]].copy()
            fdf["date"] = pd.to_datetime(fdf["week_start"])
        else:
            fdf = fcf[fcf["series"] == series].copy()
            fdf["date"] = pd.to_datetime(fdf["date"])
        layers = []
        if len(act):
            layers.append(alt.Chart(act).mark_line(color=NIGHT, strokeWidth=2.4).encode(
                x=alt.X("date:T", title=None),
                y=alt.Y("actual:Q", title="Night orders", scale=alt.Scale(domainMin=0)),
                tooltip=[alt.Tooltip("date:T", title="Date"), alt.Tooltip("actual:Q", title="Actual", format=",.0f")]))
            if len(fdf):
                bridge = pd.DataFrame({"date": [act["date"].iloc[-1], fdf["date"].iloc[0]],
                                       "value": [float(act["actual"].iloc[-1]), float(fdf["yhat"].iloc[0])]})
                layers.append(alt.Chart(bridge).mark_line(color="#B7791F", strokeDash=[4, 4],
                                                          strokeWidth=1.8).encode(x="date:T", y="value:Q"))
        if len(fdf):
            if show95:
                layers.append(alt.Chart(fdf).mark_area(opacity=0.14, color=NEUTRAL).encode(
                    x=alt.X("date:T", title=None), y=alt.Y("lo95:Q"), y2="hi95:Q"))
            if show80:
                layers.append(alt.Chart(fdf).mark_area(opacity=0.28, color=DAY).encode(
                    x=alt.X("date:T", title=None), y=alt.Y("lo80:Q"), y2="hi80:Q"))
            fmark = alt.Chart(fdf).mark_line(color="#B7791F", strokeWidth=2.4, strokeDash=[6, 4],
                                             point=(granularity == "Weekly"))
            tip_fc = [alt.Tooltip("date:T", title="Date"), alt.Tooltip("yhat:Q", title="Forecast", format=",.1f")]
            layers.append(fmark.encode(
                x=alt.X("date:T", title=None), y=alt.Y("yhat:Q"),
                tooltip=tip_fc + ([alt.Tooltip("lo80:Q", format=",.1f"), alt.Tooltip("hi80:Q", format=",.1f"),
                                   alt.Tooltip("lo95:Q", format=",.1f"), alt.Tooltip("hi95:Q", format=",.1f")]
                                  if show80 or show95 else [])))
            if not len(act):
                layers[-1] = layers[-1].interactive()
        with st.container(border=True, key="card_forecast_chart"):
            if layers:
                fchart = alt.layer(*layers).resolve_scale(y="shared").interactive().properties(height=310)
                st.altair_chart(chart_theme(fchart), width="stretch")
                st.caption("Actuals are solid; forecast and prediction intervals are dashed.")
            else:
                st.caption("No forecast rows for this series.")

        left, right = st.columns([1.15, 1], gap="large")
        with left:
            with st.expander("4-week summary by series"):
                st.dataframe(fw[["series", "model", "yhat_4wk", "lo80_4wk", "hi80_4wk", "lo95_4wk", "hi95_4wk",
                                 "last_4wk_actual", "vs_last_4wk_pct"]],
                             hide_index=True, width="stretch")
            with st.expander("Daily forecast preview"):
                st.dataframe(fcf[fcf["series"].isin(["Total", "Bengaluru", "Hyderabad"])].head(28),
                             hide_index=True, width="stretch", height=250)
        with right:
            with st.container(border=True, key="card_model_benchmark"):
                st.markdown("**Model benchmark**")
                st.caption("Mean 4-week WAPE across series · lower is better.")
                ov = pd.DataFrame(fc["overall_4wk"]).sort_values("WAPE_pct")
                mbars = alt.Chart(ov).mark_bar(color=NIGHT, size=22, cornerRadius=4).encode(
                    x=alt.X("WAPE_pct:Q", title="Mean 4-week WAPE (%)"),
                    y=alt.Y("model:N", sort="ascending", title=None),
                    tooltip=["model", "MAE", "RMSE", "WAPE_pct", "sMAPE_pct", "bias"])
                st.altair_chart(chart_theme(mbars.properties(height=210)), width="stretch")
        c = fc["conformal"]
        with st.expander("Model selection & conformal coverage"):
            st.markdown(
                f"- Selected model per series: `{fc['selected_model_per_series']}`.\n"
                f"- Holdout coverage: 80% PI → {100*c['backtest_coverage_80']:.1f}%; "
                f"95% PI → {100*c['backtest_coverage_95']:.1f}%.\n"
                "- Night demand is flat and low-seasonality; a 14-day moving average is a strong baseline."
            )

# Tab 4: Ask the Data (NL-to-SQL)
with tabs[3]:
    st.subheader("Ask the Data")
    st.caption("Ask a plain-English question and get one read-only DuckDB query, a result preview and a chart. "
               f"Active key source: {key_source}. Without a key, gold-set questions return reference SQL.")
    con = get_con()
    sample = pd.DataFrame([{"id": g["id"], "kind": g["kind"], "question": g["question"]}
                           for g in nl2sql_mod.load_gold_expected(con)])
    if sample.empty:
        sample = pd.DataFrame(columns=["id", "kind", "question"])

    if nl:
        with st.expander(f"Last benchmark run — {nl.get('mode')} · {nl.get('model')} · "
                         f"exact match {nl.get('exact_match_rate_pct')}%", expanded=False):
            st.dataframe(pd.DataFrame(nl["results"])[["id", "kind", "exec_ok", "matched", "attempts", "latency_ms",
                                                       "question"]],
                         hide_index=True, width="stretch")

    api_key = active_key

    quick_picks = {
        "Night CM/order by city": next((q for q in sample["question"] if "most negative contribution margin per night order" in q), ""),
        "Weekly experiment lift": next((q for q in sample["question"] if q.lower().startswith("experiment:")), ""),
        "Refund rate night vs day": next((q for q in sample["question"] if "refund rate" in q.lower()), ""),
        "Night store-night pool": next((q for q in sample["question"] if "store-night" in q.lower()), ""),
    }
    quick_picks = {k: v for k, v in quick_picks.items() if v}
    if "nl_answer" not in st.session_state:
        st.session_state["nl_answer"] = None

    with st.container(border=True, key="card_ask"):
        picked = st.pills("Quick picks", list(quick_picks.keys()), selection_mode="single", key="ask_quick_pick")
        if picked and picked != st.session_state.get("_applied_quick_pick"):
            st.session_state["ask_question_input"] = quick_picks[picked]
            st.session_state["_applied_quick_pick"] = picked
            st.session_state["nl_answer"] = answer_question(quick_picks[picked], api_key, con)
        st.caption("Pick a quick question to run immediately, or type your own below and press Ask.")
        with st.form("ask_form"):
            q = st.text_input("Your question", key="ask_question_input",
                              placeholder="e.g. What is the night refund rate since launch?")
            pick = st.selectbox("…or choose a gold-set question",
                                ["—"] + sample["question"].tolist() if len(sample) else ["—"])
            submitted = st.form_submit_button("Ask")
        if submitted:
            question = q.strip() or (pick if pick != "—" else "")
            if not question:
                st.warning("Type a question first.")
            else:
                st.session_state["nl_answer"] = answer_question(question, api_key, con)

    a = st.session_state.get("nl_answer")
    if a:
        with st.container(border=True, key="card_answer"):
            st.markdown(f"**{a['question']}**")
            st.caption(a.get("note", ""))
            if a.get("explanation"):
                st.markdown(f"_{a['explanation']}_")
            if a.get("df") is not None:
                df = a["df"]
                st.dataframe(df, hide_index=True, width="stretch")
                numeric_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
                if 2 <= len(df) <= 20 and numeric_cols:
                    st.markdown("**Preview chart**")
                    cdf = df.copy()
                    non_num = [c for c in df.columns if c not in numeric_cols]
                    if non_num:
                        x_col = non_num[0]
                        cdf[x_col] = cdf[x_col].astype(str)
                    else:
                        x_col = "_row"
                        cdf["_row"] = [str(i + 1) for i in range(len(cdf))]
                    y_col = numeric_cols[0] if len(numeric_cols) == 1 else st.selectbox(
                        "Chart metric", numeric_cols, key="auto_chart_metric")
                    chart = alt.Chart(cdf).mark_bar(color=NIGHT, cornerRadius=4).encode(
                        x=alt.X(field=x_col, type="nominal", title=x_col, sort=None,
                                axis=alt.Axis(labelAngle=-25, labelLimit=160)),
                        y=alt.Y(field=y_col, type="quantitative", title=y_col),
                        tooltip=[alt.Tooltip(field=x_col, type="nominal"),
                                 alt.Tooltip(field=y_col, type="quantitative", format=",.2f")],
                    ).properties(height=260)
                    st.altair_chart(chart_theme(chart), width="stretch")
                    st.download_button("Download result CSV", df.to_csv(index=False).encode("utf-8"),
                                       file_name="ask_the_data_result.csv", mime="text/csv", key="ask_download")
            if a.get("sql"):
                with st.expander("View SQL query", expanded=False):
                    st.code(a["sql"], language="sql")
