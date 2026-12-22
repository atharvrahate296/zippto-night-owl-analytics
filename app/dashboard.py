"""app/dashboard.py — Zippto Night Owl: thin Streamlit presentation layer.

Run:  .venv\\Scripts\\streamlit.exe run app/dashboard.py
Optional: set GEMINI_API_KEY (or .streamlit/secrets.toml) to enable the live Ask-the-Data tab.

The dashboard owns no analysis logic: numbers come from the reproducible artifacts
(results/answers.json, results/economics.json, results/experiment.json, results/halo.json, results/forecast.csv/json, results/nl2sql.json)
and from read-only DuckDB queries against orders_clean for the filtered views.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import altair as alt
import duckdb
import pandas as pd
import streamlit as st

# Allow `streamlit run app/dashboard.py` from a fresh checkout (Streamlit puts app/ on sys.path).
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nightowl import nl2sql as nl2sql_mod  # noqa: E402
from nightowl.config import DUCKDB_PATH  # noqa: E402

st.set_page_config(page_title="Zippto Night Owl · Analytics", page_icon="🌙", layout="wide")

CITIES = ["All", "Bengaluru", "Gurugram", "Hyderabad", "Mumbai"]
DAY_PARTS = {"All hours": None, "Night (00:00-03:59)": "night", "Day (04:00-23:59)": "day"}


# --------------------------------------------------------------------------- #
# data access
# --------------------------------------------------------------------------- #
@st.cache_resource
def get_con():
    # On a fresh clone (e.g. Streamlit Community Cloud) the warehouse does not exist yet:
    # rebuild it from the tracked raw dataset with the same script used locally.
    if not DUCKDB_PATH.exists():
        with st.spinner("First run: building the cleaned DuckDB warehouse from data/raw/orders.csv ..."):
            subprocess.run([sys.executable, "-m", "nightowl.clean"], cwd=str(ROOT), check=True)
    return duckdb.connect(str(DUCKDB_PATH), read_only=True)


@st.cache_data
def load_json(name: str):
    p = ROOT / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


@st.cache_data
def load_csv(name: str):
    p = ROOT / name
    return pd.read_csv(p) if p.exists() else None


@st.cache_data
def kpis(city: str, weeks: tuple[int, int], part: str, group: str):
    con = get_con()
    where = ["1=1"]
    params: list = []
    if city != "All":
        where.append("o.city = ?"); params.append(city)
    where.append("o.week_num BETWEEN ? AND ?"); params += [weeks[0], weeks[1]]
    if part == "night":
        where.append("o.is_night")
    elif part == "day":
        where.append("NOT o.is_night")
    join = ""
    if group != "All":
        join = "JOIN experiment_assignment e ON e.customer_id = o.customer_id"
        where.append("e.experiment_group = ?"); params.append(group)
    w = " AND ".join(where)
    row = con.execute(f"""
        SELECT
          COUNT(*) FILTER (WHERE o.status = 'DELIVERED')                                   AS delivered_orders,
          ROUND(SUM(o.gmv) FILTER (WHERE o.status IN ('DELIVERED', 'REFUNDED')), 0)     AS net_gmv,
          ROUND(100.0 * COUNT(*) FILTER (WHERE o.is_night AND o.status = 'DELIVERED')
                / NULLIF(COUNT(*) FILTER (WHERE o.status = 'DELIVERED'), 0), 2)          AS night_share_pct,
          ROUND(100.0 * AVG(CASE WHEN o.status = 'DELIVERED' AND o.is_on_time THEN 1.0
                                 WHEN o.status = 'DELIVERED' THEN 0.0 END), 2)            AS on_time_pct,
          ROUND(100.0 * -SUM(CASE WHEN o.status = 'REFUNDED' THEN o.gmv ELSE 0 END)
                / NULLIF(SUM(CASE WHEN o.status = 'DELIVERED' THEN o.gmv ELSE 0 END), 0), 2) AS refund_rate_pct,
          ROUND(AVG(CASE WHEN o.status = 'DELIVERED' THEN o.gmv END), 0)                AS aov
        FROM orders_clean o {join}
        WHERE {w}
    """, params).fetchone()
    return row


@st.cache_data
def weekly_orders(city: str, part: str, group: str) -> pd.DataFrame:
    con = get_con()
    where = ["o.status = 'DELIVERED'", "o.is_since_launch"]
    params: list = []
    if city != "All":
        where.append("o.city = ?"); params.append(city)
    if part == "night":
        where.append("o.is_night")
    elif part == "day":
        where.append("NOT o.is_night")
    join = ""
    if group != "All":
        join = "JOIN experiment_assignment e ON e.customer_id = o.customer_id"
        where.append("e.experiment_group = ?"); params.append(group)
    return con.execute(f"""
        SELECT o.week_num,
               COUNT(*) FILTER (WHERE o.is_night) AS night_orders,
               COUNT(*) FILTER (WHERE NOT o.is_night) AS day_orders
        FROM orders_clean o {join}
        WHERE {' AND '.join(where)}
        GROUP BY 1 ORDER BY 1
    """, params).df()


@st.cache_data
def city_summary(city: str) -> pd.DataFrame:
    con = get_con()
    where = "o.status = 'DELIVERED' AND o.is_since_launch AND o.is_night"
    params: list = []
    if city != "All":
        where += " AND o.city = ?"; params.append(city)
    return con.execute(f"""
        SELECT o.city, CAST(o.effective_ts_ist AS DATE) AS night_date, COUNT(*) AS night_orders
        FROM orders_clean o
        WHERE {where}
        GROUP BY 1, 2 ORDER BY 2, 1
    """, params).df()


# --------------------------------------------------------------------------- #
# sidebar
# --------------------------------------------------------------------------- #
st.sidebar.title("🌙 Zippto Night Owl")
st.sidebar.caption("India AI Open · Round 2 · Data Analyst")
city = st.sidebar.selectbox("City", CITIES)
weeks = st.sidebar.slider("Weeks (week_num)", 1, 16, (1, 16))
part_label = st.sidebar.radio("Day-part", list(DAY_PARTS.keys()), horizontal=False)
part = DAY_PARTS[part_label]
group = st.sidebar.selectbox("Experiment group (order-level filter)", ["All", "free_delivery", "control"])
st.sidebar.divider()
st.sidebar.caption("Numbers refresh from local artifacts and read-only DuckDB. "
                   "Economics / experiment / forecast tabs use the full since-launch sample.")

answers = load_json("results/answers.json") or {}
econ = load_json("results/economics.json") or {}
exp = load_json("results/experiment.json") or {}
halo = load_json("results/halo.json") or {}
fc = load_json("results/forecast.json") or {}
nl = load_json("results/nl2sql.json")

tabs = st.tabs(["📊 Executive & Unit Economics", "🧪 Experiment & Novelty", "🔮 4-Week Forecast", "💬 Ask the Data"])

# --------------------------------------------------------------------------- #
# Tab 1 — Executive & Unit Economics
# --------------------------------------------------------------------------- #
with tabs[0]:
    st.subheader("Executive overview")
    k = kpis(city, weeks, part, group)
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Delivered orders", f"{int(k[0] or 0):,}")
    c2.metric("Net GMV (₹)", f"{int(k[1] or 0):,}")
    c3.metric("Night share", f"{k[2] or 0:.2f}%" if k[2] is not None else "—")
    c4.metric("On-time %", f"{k[3] or 0:.2f}%" if k[3] is not None else "—")
    c5.metric("Refund rate", f"{k[4] or 0:.2f}%" if k[4] is not None else "—")
    c6.metric("AOV (₹)", f"{k[5] or 0:,.0f}" if k[5] is not None else "—")
    st.caption(f"Filtered: city={city}, weeks {weeks[0]}–{weeks[1]}, {part_label}, group={group}. "
               "The 5 headline figures are since-launch, unfiltered (see question notes below).")

    st.markdown("**The 12 business questions (since launch = weeks 9–16)**")
    cols = st.columns(3)
    for i in range(1, 13):
        q = answers.get("answers", {}).get(f"q{i:02d}")
        if not q:
            continue
        df = pd.DataFrame(q["rows"])
        with cols[(i - 1) % 3]:
            with st.container(border=True):
                st.caption(f"Q{i}")
                st.markdown(f"_{q['question'][:118]}_")
                st.dataframe(df, hide_index=True, width="stretch")
    if answers.get("q12_lift_pct") is not None:
        st.info(f"Q12 experiment lift (free_delivery vs control, ITT): **+{answers['q12_lift_pct']:.2f}%** night orders per assigned user.")

    st.divider()
    left, right = st.columns([1.25, 1])
    with left:
        st.markdown("**Weekly delivered orders — night vs day**")
        wk = weekly_orders(city, part, group)
        if len(wk):
            long = wk.melt(id_vars="week_num", value_vars=["night_orders", "day_orders"],
                           var_name="window", value_name="orders")
            chart = alt.Chart(long).mark_bar().encode(
                x=alt.X("week_num:O", title="week_num"),
                y=alt.Y("orders:Q", title="delivered orders"),
                color=alt.Color("window:N", scale=alt.Scale(domain=["night_orders", "day_orders"],
                                                             range=["#1f3b73", "#f2a541"]),
                                legend=alt.Legend(title=None)),
                tooltip=["week_num", "window", "orders"],
            ).properties(height=280)
            st.altair_chart(chart, width="stretch")
        else:
            st.caption("No delivered orders in this slice.")
    with right:
        st.markdown("**Contribution margin per order (since launch)**")
        wf = econ.get("waterfall", {})
        if wf:
            cm = pd.DataFrame([
                {"window": "night", "cm_per_order": wf["night"]["cm_per_order"]},
                {"window": "day", "cm_per_order": wf["day"]["cm_per_order"]},
            ])
            st.altair_chart(alt.Chart(cm).mark_bar().encode(
                x=alt.X("window:N", title=None),
                y=alt.Y("cm_per_order:Q", title="₹ per order"),
                color=alt.Color("window:N", scale=alt.Scale(domain=["night", "day"], range=["#1f3b73", "#f2a541"]), legend=None),
                tooltip=["window", "cm_per_order"],
            ).properties(height=135), width="stretch")
            st.markdown(
                f"- Night CM/order **₹{wf['night']['cm_per_order']:,.2f}** (variable CM ₹{econ['night_breakeven_overall']['night_var_cm_per_order']:,.2f} − fixed pool ₹{wf['night']['night_store_cost']:,.0f})  \n"
                f"- Break-even **{econ['night_breakeven_overall']['night_breakeven_orders_per_store_night']:.2f} orders/store-night** vs current **{econ['night_breakeven_overall']['night_current_orders_per_store_night']:.2f}**  \n"
                f"- Store-night spine: {econ['store_night_spine']['stores_night_enabled']} stores × {econ['store_night_spine']['nights']} nights = {econ['store_night_spine']['spine_rows']} store-nights"
            )

    st.divider()
    a, b = st.columns(2)
    with a:
        st.markdown("**Night economics by city (since launch)**")
        if econ.get("by_city_night"):
            cdf = pd.DataFrame(econ["by_city_night"])
            st.dataframe(cdf[["city", "night_delivered_orders", "night_orders_per_store_night", "net_revenue",
                              "rider_cost", "packaging_cost", "night_store_cost", "contribution_margin", "cm_per_night_order"]],
                         hide_index=True, width="stretch")
    with b:
        st.markdown("**Break-even sensitivity by city**")
        if econ.get("breakeven_by_city"):
            bdf = pd.DataFrame(econ["breakeven_by_city"])
            st.dataframe(bdf[["city", "current_orders_per_store_night", "breakeven_orders_per_store_night", "current_aov",
                              "breakeven_aov", "current_delivery_fee_per_order", "breakeven_delivery_fee_per_order"]],
                         hide_index=True, width="stretch")
    st.markdown("**Night orders by city and night (since launch)** — drill-down")
    cs = city_summary(city)
    if len(cs):
        piv = cs.pivot(index="night_date", columns="city", values="night_orders").fillna(0)
        st.line_chart(piv, height=220)

# --------------------------------------------------------------------------- #
# Tab 2 — Experiment & Novelty
# --------------------------------------------------------------------------- #
with tabs[1]:
    st.subheader("Free-delivery experiment — causal readout (ITT, weeks 9–16)")
    if exp:
        itt = exp["itt"]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Frequency lift", f"{itt['frequency']['lift_pct']:+.2f}%",
                  f"{itt['frequency']['treat_mean']:.4f} vs {itt['frequency']['control_mean']:.4f} orders/user")
        c2.metric("Conversion lift", f"{itt['conversion']['lift_pct']:+.2f}%",
                  f"{itt['conversion']['treat_pct']:.2f}% vs {itt['conversion']['control_pct']:.2f}%")
        c3.metric("AOV difference", f"₹{itt['aov']['treat_mean'] - itt['aov']['control_mean']:+.2f}",
                  f"p={itt['aov']['welch']['p']:.3f}")
        c4.metric("CM per assigned user", f"₹{itt['contribution_margin_per_user']['diff']:+.2f}",
                  f"treat ₹{itt['contribution_margin_per_user']['treat_mean']:.2f} vs control ₹{itt['contribution_margin_per_user']['control_mean']:.2f}",
                  delta_color="inverse")
        adj = exp.get("adjusted_itt", {})
        if adj:
            st.caption(f"Robustness: raw +{itt['frequency']['lift_pct']:.2f}% · OLS adjusted "
                       f"+{adj['regression_adjusted']['treat_effect_lift_pct']:.2f}% · CUPED +{adj['cuped']['lift_pct']:.2f}% "
                       f"(p={adj['cuped']['p']:.2e}). A/A balance: {exp['aa_balance']['pass']} "
                       "— see reports/experiment.md for the small any-order-rate imbalance and how it is handled.")

        left, right = st.columns([1.1, 1])
        with left:
            st.markdown("**Novelty decay — weekly ITT lift (night orders, Poisson log-ratio CI)**")
            wdf = pd.DataFrame(exp["novelty"]["weekly"])
            base = alt.Chart(wdf).encode(x=alt.X("week:O", title="week_num"))
            band_ = base.mark_area(opacity=0.18, color="#1f3b73").encode(
                y=alt.Y("lift_ci95_low_pct:Q", title="lift %"), y2="lift_ci95_high_pct:Q")
            line = base.mark_line(point=True, color="#1f3b73").encode(
                y="lift_pct:Q", tooltip=["week", "lift_pct", "orders_treat", "orders_control", "p"])
            zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(strokeDash=[4, 4], color="#888").encode(y="y:Q")
            st.altair_chart((band_ + line + zero).properties(height=270), width="stretch")
            st.dataframe(wdf[["week", "orders_treat", "orders_control", "orders_per_user_treat", "orders_per_user_control",
                              "lift_pct", "lift_ci95_low_pct", "lift_ci95_high_pct", "p"]], hide_index=True, width="stretch")
        with right:
            st.markdown("**Subgroup heterogeneity — frequency lift**")
            gaps = exp.get("subgroups", {})
            srows = []
            for sl in ("city", "tenure"):
                for r in gaps.get(sl, []):
                    srows.append({"slice": sl, "subgroup": r["subgroup"], "lift_pct": r["lift_pct"],
                                  "lo": r["lift_ci95_low_pct"], "hi": r["lift_ci95_high_pct"],
                                  "freq_treat": r["freq_treat"], "freq_control": r["freq_control"]})
            sdf = pd.DataFrame(srows)
            ch = alt.Chart(sdf).mark_point(size=70, color="#1f3b73").encode(
                y=alt.Y("subgroup:N", title=None, sort=None),
                x=alt.X("lift_pct:Q", title="frequency lift %"),
                tooltip=["slice", "subgroup", "freq_treat", "freq_control", "lift_pct", "lo", "hi"])
            err = alt.Chart(sdf).mark_rule(color="#1f3b73", opacity=0.6).encode(y=alt.Y("subgroup:N", sort=None), x="lo:Q", x2="hi:Q")
            z = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(strokeDash=[4, 4], color="#888").encode(x="x:Q")
            st.altair_chart((err + ch + z).properties(height=270), width="stretch")
        st.markdown("**A/A balance (pre-launch weeks 1–8)**")
        st.dataframe(pd.DataFrame(exp["aa_balance"]["tests"])[["covariate", "test", "stat", "p", "mean_treat", "mean_control", "pass_p_gt_0.05"]],
                     hide_index=True, width="stretch")

    st.divider()
    st.markdown("**Bonus 1 — Daytime halo (experimental DiD) & PSM contrast**")
    if halo:
        d = halo["did"]
        c1, c2, c3 = st.columns(3)
        c1.metric("Daytime orders DiD", f"{d['day_orders']['did_coef']:+.4f}", f"{d['day_orders']['did_pp_relative']:+.2f}% · p={d['day_orders']['did_p']:.3f}")
        c2.metric("Daytime GMV DiD", f"₹{d['day_gmv']['did_coef']:+.2f}", f"p={d['day_gmv']['did_p']:.3f} · tail-driven", delta_color="off")
        c3.metric("PSM ATT (day orders/user)", f"{halo['psm']['att']['att_post_day_orders']:+.3f}", f"p={halo['psm']['att']['p']:.3f} · naive {halo['psm']['att']['naive_diff_post_day_orders']:+.3f}")
        st.caption("Verdict: no daytime halo and no cannibalisation — the night lift is incremental at the night day-part.")

# --------------------------------------------------------------------------- #
# Tab 3 — Forecast
# --------------------------------------------------------------------------- #
with tabs[2]:
    st.subheader("4-week night demand forecast — weeks 17–20 (23 Nov – 20 Dec 2026)")
    fcf = load_csv("results/forecast.csv")
    if fc and fcf is not None:
        fw = pd.DataFrame(fc["four_week_summary"])
        fw["model"] = fw["series"].map(fc["selected_model_per_series"])
        c1, c2, c3 = st.columns(3)
        tot = fw[fw["series"] == "Total"].iloc[0]
        c1.metric("Total 4-week forecast", f"{tot['yhat_4wk']:,.0f}", f"{tot['vs_last_4wk_pct']:+.2f}% vs last 4 weeks")
        c2.metric("95% prediction interval", f"{tot['lo95_4wk']:,.0f} – {tot['hi95_4wk']:,.0f}")
        c3.metric("Total-series backtest WAPE", f"{fc['total_series_4wk'][0]['WAPE_pct']:.2f}%",
                  f"best: {fc['total_series_4wk'][0]['model']}")
        left, right = st.columns([1.2, 1])
        with left:
            st.markdown("**Weekly Total forecast with 80% / 95% conformal intervals**")
            wk = pd.DataFrame(fc["weekly_forecast"])
            wkt = wk[wk["series"] == "Total"]
            base = alt.Chart(wkt).encode(x=alt.X("week_start:N", title="week starting"))
            band95 = base.mark_area(opacity=0.15, color="#1f3b73").encode(y=alt.Y("lo95:Q", title="night orders"), y2="hi95:Q")
            band80 = base.mark_area(opacity=0.25, color="#1f3b73").encode(y="lo80:Q", y2="hi80:Q")
            line = base.mark_line(point=True, color="#1f3b73").encode(y="yhat_orders:Q", tooltip=["week", "yhat_orders", "lo80", "hi80", "lo95", "hi95"])
            st.altair_chart((band95 + band80 + line).properties(height=260), width="stretch")
            st.markdown("**Daily forecast by series (head)**")
            st.dataframe(fcf[fcf["series"].isin(["Total", "Bengaluru", "Hyderabad"])].head(28), hide_index=True, width="stretch", height=250)
        with right:
            st.markdown("**4-week summary by series**")
            st.dataframe(fw[["series", "model", "yhat_4wk", "lo80_4wk", "hi80_4wk", "lo95_4wk", "hi95_4wk", "last_4wk_actual", "vs_last_4wk_pct"]],
                         hide_index=True, width="stretch")
            st.markdown("**Model benchmark — 4-week rolling-origin backtest (mean across series)**")
            st.dataframe(pd.DataFrame(fc["overall_4wk"])[["model", "MAE", "RMSE", "WAPE_pct", "sMAPE_pct", "bias"]],
                         hide_index=True, width="stretch")
            c = fc["conformal"]
            st.caption(f"Selected model per series: {fc['selected_model_per_series']}. "
                       f"Conformal coverage on holdout: 80% PI → {100*c['backtest_coverage_80']:.1f}%, 95% PI → {100*c['backtest_coverage_95']:.1f}%. "
                       "Night demand is flat and low-seasonality: ML ties the 14-day moving average (see reports/forecast.md).")

# --------------------------------------------------------------------------- #
# Tab 4 — Ask the Data (NL-to-SQL)
# --------------------------------------------------------------------------- #
with tabs[3]:
    st.subheader("Ask the Data — schema-grounded NL-to-SQL over DuckDB")
    st.caption("Questions are translated to ONE read-only DuckDB SELECT over orders_clean and the clean views, executed in a sandbox, "
               "and shown with the resulting table. Powered by Google Gemini when GEMINI_API_KEY is configured.")

    sample = pd.DataFrame([{"id": g["id"], "kind": g["kind"], "question": g["question"]}
                           for g in nl2sql_mod.load_gold_expected(get_con())])

    if nl:
        with st.expander(f"Last benchmark run — {nl.get('mode')} · {nl.get('model')} · exact match {nl.get('exact_match_rate_pct')}%", expanded=False):
            st.dataframe(pd.DataFrame(nl["results"])[["id", "kind", "exec_ok", "matched", "attempts", "latency_ms", "question"]],
                         hide_index=True, width="stretch")

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        try:
            api_key = st.secrets.get("GEMINI_API_KEY")
        except Exception:  # noqa: BLE001
            api_key = None

    if "nl_answer" not in st.session_state:
        st.session_state["nl_answer"] = None

    with st.form("ask_form"):
        q = st.text_input("Your question", placeholder="e.g. What is the night refund rate since launch?")
        pick = st.selectbox("…or try a gold-set question", ["—"] + sample["question"].tolist() if len(sample) else ["—"])
        submitted = st.form_submit_button("Ask")
    if submitted:
        question = q.strip() or (pick if pick != "—" else "")
        if not question:
            st.warning("Type a question first.")
        else:
            mod = nl2sql_mod
            con = get_con()
            if not api_key:
                # offline fallback: if the question is in the gold set, show the reference SQL + answer
                g = next((x for x in mod.load_gold_expected(con) if x["question"].lower() == question.lower()), None)
                if g:
                    ref_sql = g.get("gold_sql") or con.execute(
                        f"SELECT sql FROM duckdb_views() WHERE view_name = '{g['id'].lower()}'").fetchone()[0]
                    try:
                        df = mod.run_sandboxed(con, ref_sql)
                        st.session_state["nl_answer"] = {"question": question, "sql": ref_sql, "df": df, "note": "Reference answer (no API key configured — live Gemini disabled)."}
                    except Exception as e:  # noqa: BLE001
                        st.session_state["nl_answer"] = {"question": question, "sql": ref_sql, "df": None, "note": f"No API key configured and preview failed: {e}"}
                else:
                    st.session_state["nl_answer"] = {"question": question, "sql": None, "df": None,
                                                     "note": "No GEMINI_API_KEY configured. Set it in the environment (or .streamlit/secrets.toml) to enable live Gemini SQL generation, or pick a gold-set question for the reference answer."}
            else:
                generate, state = mod.make_gemini_generator(api_key)
                feedback, ans, err = None, None, None
                for attempt in range(1, mod.MAX_ATTEMPTS + 1):
                    try:
                        sql_raw, expl = generate(question, feedback)
                        sql = mod.strip_sql(sql_raw)
                        df = mod.run_sandboxed(con, sql)
                        ans = {"question": question, "sql": sql, "explanation": expl, "df": df,
                               "note": f"{state['model']} · attempt {attempt}"}
                        break
                    except Exception as e:  # noqa: BLE001
                        err = str(e)
                        feedback = f"Error: {err}\nSQL attempted: {sql_raw if 'sql_raw' in locals() else ''}"
                if ans is None:
                    ans = {"question": question, "sql": sql_raw if "sql_raw" in locals() else None, "df": None,
                           "note": f"Failed after retries: {err}"}
                st.session_state["nl_answer"] = ans

    a = st.session_state.get("nl_answer")
    if a:
        st.markdown(f"**Q:** {a['question']}")
        st.caption(a.get("note", ""))
        if a.get("explanation"):
            st.markdown(f"_{a['explanation']}_")
        if a.get("sql"):
            st.code(a["sql"], language="sql")
        if a.get("df") is not None:
            st.dataframe(a["df"], hide_index=True, width="stretch")
