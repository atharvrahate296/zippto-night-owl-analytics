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
import warnings
from html import escape as html_escape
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
    unit_economics_scope,
    weekly_metrics,
)
from nightowl.dashboard_ui import (  # noqa: E402
    CITY_OPTIONS,
    COVERAGE_GAP_MESSAGE,
    COVERAGE_GAP_OPTION_HELP,
    EXPERIMENT_GROUPS,
    FULLY_LOADED_CM_HELP,
    HOUR_BANDS,
    INTEGER_LABELS,
    MONEY_LABELS,
    PERCENT_LABELS,
    QUESTION_TITLES,
    RATE_LABELS,
    VARIABLE_CM_HELP,
    benchmark_issues,
    benchmark_summary,
    brushed_weeks,
    clamped_weeks,
    coverage_gap_notice,
    filter_summary,
    question_ids,
    question_label,
    question_sql_map,
    relabel_answers,
    resolve_api_key,
    resolve_server_api_key,
    resolve_server_model,
    scope_badge,
    selected_city,
    waterfall_steps,
)
from nightowl.simulator import PRESETS, simulate_footprint  # noqa: E402

st.set_page_config(page_title="Zippto Night Owl · Analytics", page_icon="🌙", layout="wide")

NIGHT, DAY, POS, NEG, NEUTRAL = "#1D4ED8", "#C2710C", "#0B8064", "#C0364E", "#5B6B80"
INK, MUTED = "#0B1B33", "#42526B"
CITY_COLORS = ["#1D4ED8", "#C2710C", "#0B8064", "#6D4AD8"]
FORECAST_LINE = "#B45309"
CHART_FONT = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
SERIES_OPTIONS = ["Total", "Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
CITY_ORDER = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
QUESTION_SQL = question_sql_map(ROOT / "sql" / "business_questions.sql")


@st.cache_resource
def get_con():
    # Streamlit Cloud starts without the warehouse, so build it on first load
    if not DUCKDB_PATH.exists():
        with st.spinner("First run: building the cleaned DuckDB warehouse from data/raw/orders.csv ..."):
            subprocess.run([sys.executable, "-m", "nightowl.clean"], cwd=str(ROOT), check=True)
    # `clean` creates orders_clean + dimension views only; also ensure q01..q12,
    # v_margin_lines and store_night_spine exist (required by dashboard + NL SQL).
    from nightowl.questions import REQUIRED_VIEWS, ensure_views

    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    views = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    if REQUIRED_VIEWS <= views:
        return con
    con.close()
    rw = duckdb.connect(str(DUCKDB_PATH))
    try:
        ensure_views(rw)
    finally:
        rw.close()
    return duckdb.connect(str(DUCKDB_PATH), read_only=True)


def current_db_mtime() -> float:
    """Warehouse mtime used in cache keys so rebuilds invalidate cached queries."""
    return DUCKDB_PATH.stat().st_mtime if DUCKDB_PATH.exists() else 0.0


def _file_mtime(name: str) -> float:
    """Artifact mtime used in load cache keys so regenerated files invalidate caches."""
    p = ROOT / name
    return p.stat().st_mtime if p.exists() else 0.0


@st.cache_data(ttl=300)
def _load_json_cached(name: str, mtime: float):
    p = ROOT / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


@st.cache_data(ttl=300)
def _load_csv_cached(name: str, mtime: float):
    p = ROOT / name
    return pd.read_csv(p) if p.exists() else None


def load_json(name: str):
    return _load_json_cached(name, _file_mtime(name))


def load_csv(name: str):
    return _load_csv_cached(name, _file_mtime(name))


@st.cache_data(ttl=300)
def kpis_cached(city: str, weeks: tuple[int, int], band: str | None, group: str,
                db_mtime: float = 0.0) -> dict:
    return filtered_kpis(get_con(), city, weeks, None, group, band)


@st.cache_data(ttl=300)
def repeat_cached(city: str, weeks: tuple[int, int], band: str | None, group: str,
                  night_only: bool = False, db_mtime: float = 0.0) -> dict:
    return repeat_rate(get_con(), city, weeks, None, group, band, night_only=night_only)


@st.cache_data(ttl=300)
def weekly_metrics_cached(city: str, weeks: tuple[int, int], band: str | None, group: str,
                          db_mtime: float = 0.0) -> pd.DataFrame:
    return weekly_metrics(get_con(), city, weeks, None, group, band)


@st.cache_data(ttl=300)
def filtered_unit_economics_cached(city: str, weeks: tuple[int, int], band: str | None, group: str,
                                   db_mtime: float = 0.0) -> pd.DataFrame:
    return filtered_unit_economics(get_con(), city, weeks, None, group, band)


@st.cache_data(ttl=300)
def unit_scope_cached(city: str, weeks: tuple[int, int], band: str | None,
                      db_mtime: float = 0.0) -> dict:
    return unit_economics_scope(get_con(), city, weeks, None, band)


@st.cache_data(ttl=300)
def city_daily_cached(city: str, weeks: tuple[int, int], band: str | None, group: str,
                      db_mtime: float = 0.0) -> pd.DataFrame:
    return city_daily_orders(get_con(), city, weeks, None, group, band)


@st.cache_data(ttl=300)
def city_novelty_cached(city: str, db_mtime: float = 0.0) -> pd.DataFrame:
    return city_weekly_novelty(get_con(), city)


@st.cache_data(ttl=300)
def forecast_actuals(series: str, granularity: str, db_mtime: float = 0.0) -> pd.DataFrame:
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
            gridColor="#DCE5F0", gridDash=[3, 3], domainColor="#B8C4D6", tickColor="#B8C4D6",
            labelColor="#24364F", titleColor="#1E2A3E", titleFontWeight=600,
            labelFont=CHART_FONT, titleFont=CHART_FONT,
            labelFontSize=12, titleFontSize=12, labelPadding=6, titlePadding=10,
        )
        .configure_legend(
            labelColor="#24364F", titleColor="#1E2A3E", labelFont=CHART_FONT, titleFont=CHART_FONT,
            labelFontSize=12, titleFontSize=12,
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


def _two_group_bars(
    df: pd.DataFrame,
    label_col: str,
    label_title: str,
    value_col: str,
    y_title: str,
    color_map: dict[str, str],
    *,
    label_fmt: str = "{:,.2f}",
    y_min: float | None = None,
    y_max: float | None = None,
    tooltip: list | None = None,
    height: int = 205,
):
    """Vertical comparison bars with value labels and a zero baseline when needed."""
    cats = list(color_map)
    data = df.copy()
    values = data[value_col].astype(float)
    fmt = label_fmt if callable(label_fmt) else (lambda v, f=label_fmt: f.format(v))
    data["_label"] = [fmt(v) for v in values]
    lo, hi = float(values.min()), float(values.max())
    domain_min = y_min if y_min is not None else (lo * 1.36 if lo < 0 else 0.0)
    domain_max = y_max if y_max is not None else (hi * 1.24 if hi > 0 else 1.0)
    if domain_max <= domain_min:
        domain_max = domain_min + 1.0
    base = alt.Chart(data).encode(
        x=alt.X(f"{label_col}:N", sort=cats, title=None,
                axis=alt.Axis(labelAngle=0, labelLimit=160)),
        y=alt.Y(f"{value_col}:Q", title=y_title,
                scale=alt.Scale(domain=[domain_min, domain_max])),
    )
    bars = base.mark_bar(cornerRadius=4, size=58).encode(
        color=alt.Color(f"{label_col}:N",
                        scale=alt.Scale(domain=cats, range=[color_map[c] for c in cats]),
                        legend=None),
        tooltip=[alt.Tooltip(f"{label_col}:N", title=label_title), *(tooltip or [])],
    )
    pos = data[data[value_col].astype(float) >= 0]
    neg = data[data[value_col].astype(float) < 0]
    label_layers = []
    if not pos.empty:
        label_layers.append(
            alt.Chart(pos).mark_text(fontSize=12, fontWeight="bold", font=CHART_FONT, color=INK, dy=-10).encode(
                x=alt.X(f"{label_col}:N", sort=cats), y=f"{value_col}:Q", text="_label:N",
            )
        )
    if not neg.empty:
        label_layers.append(
            alt.Chart(neg).mark_text(fontSize=12, fontWeight="bold", font=CHART_FONT, color=INK, dy=14).encode(
                x=alt.X(f"{label_col}:N", sort=cats), y=f"{value_col}:Q", text="_label:N",
            )
        )
    return alt.layer(bars, *label_layers).properties(height=height)


def _two_window_bars(rows: pd.DataFrame, value_col: str, y_title: str,
                     label_fmt: str, tooltip: list, *, y_max: float | None = None):
    """Bar comparison for night vs day answer rows."""
    data = rows.copy()
    data["window"] = data["order_window"].str.title()
    color_map = {"Day": DAY, "Night": NIGHT}
    return _two_group_bars(
        data, "window", "Window", value_col, y_title, color_map,
        label_fmt=label_fmt, y_max=y_max, tooltip=tooltip,
    )


def question_chart(qid: str, qa: dict, answers: dict):
    """Question-specific Altair visual built from one canonical answer's rows."""
    rows = pd.DataFrame(qa.get("rows", []))
    if rows.empty:
        return None

    if qid == "q02":
        data = rows.sort_values("net_gmv", ascending=True).copy()
        data["net_cr"] = data["net_gmv"] / 1e7
        data["_label"] = data["net_cr"].map(lambda v: f"₹{v:.2f} Cr")
        cities = data["city"].tolist()
        base = alt.Chart(data).encode(
            y=alt.Y("city:N", sort=cities, title=None),
            x=alt.X("net_cr:Q", title="Net GMV since launch (₹ crore)",
                    scale=alt.Scale(domain=[0, float(data["net_cr"].max()) * 1.3])),
        )
        bars = base.mark_bar(color=NIGHT, cornerRadius=4, size=22).encode(
            tooltip=[alt.Tooltip("city:N", title="City"),
                     alt.Tooltip("delivered_orders:Q", title="Delivered orders", format=","),
                     alt.Tooltip("delivered_gmv:Q", title="Delivered GMV (₹)", format=",.0f"),
                     alt.Tooltip("refund_gmv:Q", title="Refund GMV (₹)", format=",.0f"),
                     alt.Tooltip("net_gmv:Q", title="Net GMV (₹)", format=",.0f")])
        labels = base.mark_text(align="left", dx=5, color=INK, fontWeight="bold",
                                font=CHART_FONT, fontSize=12).encode(text="_label:N")
        return (bars + labels).properties(height=200)

    if qid == "q03":
        r = rows.iloc[0]
        total = float(r["delivered_orders_since_launch"])
        night = float(r["night_orders"])
        data = pd.DataFrame({
            "window": ["Night (00:00–03:59)", "Day (04:00–23:59)"],
            "orders": [night, total - night],
        })
        data["share_pct"] = 100.0 * data["orders"] / total
        data["_label"] = data["share_pct"].map(lambda v: f"{v:.2f}%")
        cats = data["window"].tolist()
        base = alt.Chart(data).encode(
            y=alt.Y("window:N", sort=cats, title=None),
            x=alt.X("share_pct:Q", title="Share of delivered orders since launch (%)",
                    scale=alt.Scale(domain=[0, 116]),
                    axis=alt.Axis(values=[0, 20, 40, 60, 80, 100])),
        )
        bars = base.mark_bar(cornerRadius=4, size=24).encode(
            color=alt.Color("window:N", scale=alt.Scale(domain=cats, range=[NIGHT, DAY]),
                            legend=None),
            tooltip=[alt.Tooltip("window:N", title="Window"),
                     alt.Tooltip("orders:Q", title="Delivered orders", format=","),
                     alt.Tooltip("share_pct:Q", title="Share (%)", format=".2f")])
        labels = base.mark_text(align="left", dx=5, color=INK, fontWeight="bold",
                                font=CHART_FONT, fontSize=12).encode(text="_label:N")
        return (bars + labels).properties(height=175)

    if qid == "q04":
        return _two_window_bars(
            rows, "aov_gmv", "Average order value (₹)", "₹{:,.2f}",
            [alt.Tooltip("delivered_orders:Q", title="Delivered orders", format=",")],
        )

    if qid == "q05":
        return _two_window_bars(
            rows, "on_time_pct", "On-time delivery rate (%)", "{:.2f}%",
            [alt.Tooltip("delivered_orders:Q", title="Delivered orders", format=",")],
            y_max=100,
        )

    if qid == "q06":
        data = rows.copy()
        data["window"] = data["order_window"].str.title()
        return _two_group_bars(
            data, "window", "Window", "cm_per_order", "Contribution margin per order (₹)",
            {"Day": DAY, "Night": NIGHT},
            label_fmt=lambda v: (f"−₹{abs(v):,.2f}" if v < 0 else f"₹{v:,.2f}"),
            tooltip=[alt.Tooltip("net_revenue:Q", title="Net revenue (₹)", format=",.0f"),
                     alt.Tooltip("rider_cost:Q", title="Rider cost (₹)", format=",.0f"),
                     alt.Tooltip("packaging_cost:Q", title="Packaging cost (₹)", format=",.0f"),
                     alt.Tooltip("night_store_cost:Q", title="Fixed store pool (₹)", format=",.0f")],
        )

    if qid == "q07":
        data = rows.sort_values("cm_per_night_order", ascending=True).copy()
        data["_label"] = data["cm_per_night_order"].map(
            lambda v: f"−₹{abs(v):,.2f}" if v < 0 else f"₹{v:,.2f}")
        worst = data.iloc[0]["city"]
        cities = data["city"].tolist()
        lo = float(data["cm_per_night_order"].min())
        base = alt.Chart(data).encode(
            y=alt.Y("city:N", sort=cities, title=None),
            x=alt.X("cm_per_night_order:Q", title="Night contribution margin per order (₹)",
                    scale=alt.Scale(domain=[lo * 1.36, 4])),
        )
        bars = base.mark_bar(cornerRadius=4, size=22).encode(
            color=alt.Color("city:N", scale=alt.Scale(
                domain=cities,
                range=[NEG if c == worst else "#D9E2F1" for c in cities]), legend=None),
            tooltip=[alt.Tooltip("city:N", title="City"),
                     alt.Tooltip("night_delivered_orders:Q", title="Night orders", format=","),
                     alt.Tooltip("contribution_margin_total:Q", title="Night CM (₹)", format=",.0f"),
                     alt.Tooltip("cm_per_night_order:Q", title="CM / order (₹)", format=",.2f")])
        labels = base.mark_text(align="right", dx=-5, color=INK, fontWeight="bold",
                                font=CHART_FONT, fontSize=12).encode(text="_label:N")
        return (bars + labels).properties(height=200)

    if qid == "q08":
        r = rows.iloc[0]
        total_c = int(r["night_customers"])
        repeat_c = int(r["repeat_customers"])
        repeat_pct = float(r["night_repeat_rate_pct"])
        one_pct = max(0.0, 100.0 - repeat_pct)
        data = pd.DataFrame({
            "group": ["Night customers", "Night customers"],
            "segment": ["Repeat (2+ nights)", "One-time (1 night)"],
            "start": [0.0, repeat_pct], "end": [repeat_pct, 100.0],
            "pct": [repeat_pct, one_pct],
            "customers": [repeat_c, max(0, total_c - repeat_c)],
        })
        data["mid"] = (data["start"] + data["end"]) / 2
        data["_label"] = data["pct"].map(lambda v: f"{v:.2f}%")
        segs = data["segment"].tolist()
        base = alt.Chart(data).encode(
            y=alt.Y("group:N", title=None, axis=alt.Axis(labels=False, ticks=False, domain=False)),
            x=alt.X("start:Q", title="Share of night customers (%)",
                    scale=alt.Scale(domain=[0, 100])),
            x2="end:Q",
        )
        bars = base.mark_bar(height=42, cornerRadius=4).encode(
            color=alt.Color("segment:N", scale=alt.Scale(
                domain=segs, range=[POS, "#E3EAF4"]),
                legend=alt.Legend(title=None, orient="top")),
            tooltip=[alt.Tooltip("segment:N", title="Customer group"),
                     alt.Tooltip("customers:Q", title="Customers", format=","),
                     alt.Tooltip("pct:Q", title="Share (%)", format=".2f")])
        labels = alt.Chart(data).mark_text(fontSize=12, fontWeight="bold", font=CHART_FONT).encode(
            y=alt.Y("group:N", title=None),
            x=alt.X("mid:Q", scale=alt.Scale(domain=[0, 100])),
            text="_label:N",
            color=alt.Color("segment:N", scale=alt.Scale(
                domain=segs, range=["#FFFFFF", "#24364F"]), legend=None),
        )
        return (bars + labels).properties(height=120)

    if qid == "q09":
        return _two_window_bars(
            rows, "refund_rate_pct", "Refund rate (% of delivered GMV)", "{:.2f}%",
            [alt.Tooltip("refunded_gmv:Q", title="Refunded GMV (₹)", format=",.0f"),
             alt.Tooltip("delivered_gmv:Q", title="Delivered GMV (₹)", format=",.0f")],
        )

    if qid == "q12":
        by_group = rows.set_index("experiment_group")
        order = [g for g in ("free_delivery", "control") if g in by_group.index]
        data = pd.DataFrame({
            "group": ["free_delivery (treat)" if g == "free_delivery" else "control" for g in order],
            "_rate": [float(by_group.loc[g, "night_orders_per_assigned_user"]) for g in order],
            "_users": [int(by_group.loc[g, "assigned_users"]) for g in order],
            "_orders": [int(by_group.loc[g, "night_orders"]) for g in order],
        })
        return _two_group_bars(
            data, "group", "Experiment group", "_rate", "Night orders per assigned user",
            {"free_delivery (treat)": NIGHT, "control": DAY},
            label_fmt="{:.4f}",
            tooltip=[alt.Tooltip("_users:Q", title="Assigned users", format=","),
                     alt.Tooltip("_orders:Q", title="Night orders", format=",")],
            height=200,
        )
    return None


def _normalise_question(text: str) -> str:
    return re.sub(r"^\s*q\s*\d+\s*[\.\:\-–]?\s*", "", str(text).strip(), flags=re.I).strip().lower()


def match_question_id(question: str, answers: dict) -> str | None:
    """Map a gold-set question string (with or without its Qn prefix) to q01..q12."""
    target = _normalise_question(question)
    for qid, qa in answers.get("answers", {}).items():
        if _normalise_question(qa.get("question", "")) == target:
            return qid
    return None


def column_label(name: str) -> str:
    """Human-readable column heading for Altair axes and metric callouts."""
    text = str(name).replace("_", " ").strip()
    text = re.sub(r"\bpct\b", "%", text, flags=re.I)
    for short in ("gmv", "aov", "cm", "itt", "id"):
        text = re.sub(rf"\b{short}\b", short.upper(), text, flags=re.I)
    return (text[:1].upper() + text[1:]) if text else str(name)


def format_result_value(name: str, value) -> str:
    """Format one numeric Ask-the-Data result for a metric callout or chart label."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "—"
    v = float(value)
    low = str(name).lower()
    if any(k in low for k in ("pct", "rate", "share")) and not any(k in low for k in ("gmv", "revenue", "fee")):
        return f"−{abs(v):,.2f}%" if v < 0 else f"{v:,.2f}%"
    if any(k in low for k in ("gmv", "revenue", "cost", "margin", "aov", "fee", "price")) or low.startswith("cm_"):
        return f"−₹{abs(v):,.2f}" if v < 0 else f"₹{v:,.2f}"
    if "orders_per" in low or "per_assigned" in low or "frequency" in low:
        return f"−{abs(v):,.4f}" if v < 0 else f"{v:,.4f}"
    if abs(v - round(v)) < 1e-9:
        iv = int(round(v))
        return f"−{abs(iv):,}" if iv < 0 else f"{iv:,}"
    return f"−{abs(v):,.2f}" if v < 0 else f"{v:,.2f}"


def pick_metric_column(columns, question: str) -> str | None:
    """Pick the numeric column that best answers a question from a result set."""
    cols = [str(c) for c in columns]
    if not cols:
        return None
    if len(cols) == 1:
        return cols[0]
    q = re.sub(r"\s+", " ", str(question).lower())
    q_tokens = set(re.findall(r"[a-z0-9]+", q))
    asks_derived = any(k in q for k in (
        "rate", "share", "percent", "%", "lift", "average", "per ", "aov", "margin", "value",
    ))

    def score(col: str, index: int) -> float:
        name = col.lower()
        phrase = name.replace("_", " ")
        toks = re.findall(r"[a-z0-9]+", phrase)
        sc = 0.0
        if phrase and phrase in q:
            sc += 6.0
        expanded = phrase.replace("cm ", "contribution margin ", 1) if "cm " in phrase else phrase
        if expanded != phrase and expanded in q:
            sc += 6.0
        for tok in toks:
            if len(tok) <= 2:
                continue
            if tok in q_tokens or f"{tok}s" in q_tokens:
                sc += 1.5
        derived = any(k in name for k in ("pct", "rate", "share", "per_", "aov", "lift", "margin"))
        if derived and asks_derived:
            sc += 2.5
        if any(k in q_tokens for k in ("cm", "margin", "contribution")):
            if "cm" in name or "margin" in name:
                sc += 2.5
            if name.endswith("_total") and not any(k in q for k in ("total", "pool")):
                sc -= 1.5
        if "refund" in q and "refund" in name:
            sc += 1.5
        if "repeat" in q and "repeat" in name:
            sc += 1.5
        if any(k in q for k in ("on-time", "on time", "promised")) and "on_time" in name:
            sc += 2.5
        if any(k in q for k in ("net gmv", "net revenue")) and "net_" in name:
            sc += 1.5
        if name in ("rank", "index", "row_number") or name.endswith("_id"):
            sc -= 8.0
        if name == "delivered_orders" and any(k in q for k in (
            "rate", "share", "percent", "%", "margin", "aov", "average", "value",
        )):
            sc -= 0.5
        return sc + (len(cols) - index) * 0.001

    return max(cols, key=lambda c: score(c, cols.index(c)))


def _is_temporal_series(series: pd.Series, name: str) -> bool:
    if pd.api.types.is_datetime64_any_dtype(series):
        return True
    low = str(name).lower()
    if pd.api.types.is_numeric_dtype(series):
        return any(h in low for h in ("week", "date", "month", "year", "hour", "period"))
    sample = series.dropna().astype(str).head(12)
    if len(sample) >= 2:
        lows = sample.str.lower()
        if not lows.isin(["day", "night", "control", "free_delivery"]).all():
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                parsed = pd.to_datetime(sample, errors="coerce")
            if parsed.notna().mean() >= 0.8:
                return True
    return False


def prepare_result_frame(df: pd.DataFrame):
    """Split any result table into an x axis and plottable numeric metrics."""
    plot = df.copy()
    numeric_cols = [c for c in plot.columns
                    if pd.api.types.is_numeric_dtype(plot[c]) and not pd.api.types.is_bool_dtype(plot[c])]
    non_num = [c for c in plot.columns if c not in numeric_cols]
    if not numeric_cols:
        return plot, None, [], False
    if non_num:
        x_col = non_num[0]
        temporal = _is_temporal_series(plot[x_col], x_col)
        if temporal and not pd.api.types.is_datetime64_any_dtype(plot[x_col]):
            parsed = pd.to_datetime(plot[x_col], errors="coerce")
            if parsed.notna().all():
                plot[x_col] = parsed
        if temporal:
            plot = plot.sort_values(x_col).reset_index(drop=True)
        return plot, x_col, numeric_cols, temporal
    if len(numeric_cols) >= 2 and len(plot) >= 3:
        candidate = numeric_cols[0]
        values = plot[candidate]
        monotonic_int = (
            pd.api.types.is_integer_dtype(values)
            and values.is_unique
            and (values.diff().dropna() > 0).all()
        )
        if _is_temporal_series(values, candidate) or monotonic_int:
            plot = plot.sort_values(candidate).reset_index(drop=True)
            return plot, candidate, numeric_cols[1:], True
    plot["_row"] = [str(i + 1) for i in range(len(plot))]
    return plot, "_row", numeric_cols, False


def _preview_bar_color(label, value) -> str:
    low = str(label).lower()
    if any(k in low for k in ("night", "free_delivery", "treat")):
        return NIGHT
    if any(k in low for k in ("day", "control")):
        return DAY
    return NEG if float(value) < 0 else NIGHT


def build_result_chart(plot: pd.DataFrame, x_col: str, y_col: str, temporal: bool):
    """Choose a bar, horizontal bar or time-series chart for an Ask-the-Data result."""
    values = plot[y_col].astype(float)
    lo, hi = float(values.min()), float(values.max())
    extra_numeric = [c for c in plot.columns
                     if c != x_col and c != y_col and pd.api.types.is_numeric_dtype(plot[c])
                     and not str(c).startswith("_")]
    x_is_numeric = pd.api.types.is_numeric_dtype(plot[x_col])
    if pd.api.types.is_datetime64_any_dtype(plot[x_col]):
        x_tooltip_type = "temporal"
    else:
        x_tooltip_type = "quantitative" if x_is_numeric else "nominal"
    tooltip = [alt.Tooltip(field=x_col, type=x_tooltip_type, title=column_label(x_col))]
    for c in [y_col, *extra_numeric]:
        fmt = ",.4f" if ("per_" in str(c).lower() or "orders_per" in str(c).lower()) else ",.2f"
        tooltip.append(alt.Tooltip(field=c, type="quantitative", title=column_label(c), format=fmt))

    if temporal:
        if pd.api.types.is_datetime64_any_dtype(plot[x_col]):
            x_type = "temporal"
        elif x_is_numeric:
            x_type = "quantitative"
        else:
            x_type = "ordinal"
        base = alt.Chart(plot).encode(
            x=alt.X(field=x_col, type=x_type, title=column_label(x_col)),
            y=alt.Y(field=y_col, type="quantitative", title=column_label(y_col),
                    scale=alt.Scale(zero=False, nice=True)),
        )
        line = base.mark_line(color=NIGHT, strokeWidth=2.4)
        points = base.mark_point(size=58, filled=True, color=NIGHT).encode(tooltip=tooltip)
        return alt.layer(line, points).properties(height=260)

    if lo >= 0:
        domain_min, domain_max = 0.0, (hi * 1.22 if hi > 0 else 1.0)
    elif hi <= 0:
        domain_min, domain_max = lo * 1.24, max(abs(lo) * 0.08, 1.0)
    else:
        span = hi - lo
        domain_min, domain_max = lo - span * 0.16, hi + span * 0.16

    data = plot.copy()
    data["_bar_color"] = [_preview_bar_color(lbl, val) for lbl, val in zip(data[x_col], values)]
    data["_label"] = [format_result_value(y_col, v) for v in values]
    long_labels = max((len(str(v)) for v in data[x_col]), default=0) > 12 or len(data) > 6
    color = alt.Color("_bar_color:N", scale=None, legend=None)
    if long_labels:
        y_enc = alt.Y(field=x_col, type="nominal", sort=None, title=None,
                      axis=alt.Axis(labelAngle=0, labelLimit=190))
        x_enc = alt.X(field=y_col, type="quantitative", title=column_label(y_col),
                      scale=alt.Scale(domain=[domain_min, domain_max]))
        bars = alt.Chart(data).mark_bar(cornerRadius=4, size=26).encode(
            y=y_enc, x=x_enc, color=color, tooltip=tooltip,
        )
        labels = []
        pos = data[values >= 0]
        neg = data[values < 0]
        if not pos.empty:
            labels.append(alt.Chart(pos).mark_text(
                fontSize=12, fontWeight="bold", font=CHART_FONT, color=INK, align="left", dx=6,
            ).encode(
                y=alt.Y(field=x_col, type="nominal", sort=None),
                x=alt.X(field=y_col, type="quantitative",
                        scale=alt.Scale(domain=[domain_min, domain_max])),
                text="_label:N",
            ))
        if not neg.empty:
            labels.append(alt.Chart(neg).mark_text(
                fontSize=12, fontWeight="bold", font=CHART_FONT, color=INK, align="right", dx=-6,
            ).encode(
                y=alt.Y(field=x_col, type="nominal", sort=None),
                x=alt.X(field=y_col, type="quantitative",
                        scale=alt.Scale(domain=[domain_min, domain_max])),
                text="_label:N",
            ))
        height = max(150, min(300, 34 * len(data) + 72))
        return alt.layer(bars, *labels).properties(height=height)

    x_enc = alt.X(field=x_col, type="nominal", sort=None, title=None,
                  axis=alt.Axis(labelAngle=0, labelLimit=160))
    y_enc = alt.Y(field=y_col, type="quantitative", title=column_label(y_col),
                  scale=alt.Scale(domain=[domain_min, domain_max]))
    bars = alt.Chart(data).mark_bar(cornerRadius=4, size=58).encode(
        x=x_enc, y=y_enc, color=color, tooltip=tooltip,
    )
    labels = []
    pos = data[values >= 0]
    neg = data[values < 0]
    if not pos.empty:
        labels.append(alt.Chart(pos).mark_text(
            fontSize=12, fontWeight="bold", font=CHART_FONT, color=INK, dy=-10,
        ).encode(
            x=alt.X(field=x_col, type="nominal", sort=None),
            y=alt.Y(field=y_col, type="quantitative",
                    scale=alt.Scale(domain=[domain_min, domain_max])),
            text="_label:N",
        ))
    if not neg.empty:
        labels.append(alt.Chart(neg).mark_text(
            fontSize=12, fontWeight="bold", font=CHART_FONT, color=INK, dy=14,
        ).encode(
            x=alt.X(field=x_col, type="nominal", sort=None),
            y=alt.Y(field=y_col, type="quantitative",
                    scale=alt.Scale(domain=[domain_min, domain_max])),
            text="_label:N",
        ))
    return alt.layer(bars, *labels).properties(height=240)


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


def answer_question(question: str, api_key: str | None, con, model_name: str | None = None) -> dict:
    """Run one Ask-the-Data question through live Gemini or the offline reference fallback."""
    mod = nl2sql_mod
    if not api_key:
        fallback = reference_answer(question, con, "Reference answer (no API key configured — live Gemini disabled).")
        if fallback:
            return fallback
        return {"question": question, "sql": None, "df": None,
                "note": "No API key configured. Pick a gold-set question for the reference answer, "
                        "or add a key in sidebar Settings / set GEMINI_API_KEY to enable live SQL generation."}

    generate, state = mod.make_gemini_generator(
        api_key, model_name or os.environ.get("GEMINI_MODEL")
    )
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

st.markdown(
    """
    <style>
      :root {
        --ink:#0B1B33; --ink-soft:#24364F; --muted:#42526B; --line:#D8E1EC;
        --surface:#FFFFFF; --surface-alt:#F6F8FC;
        --accent:#1D4ED8; --accent-strong:#1A46C2; --accent-soft:#E8EFFF;
        --pos:#0B8064; --neg:#C0364E; --amber:#C2710C; --violet:#6D4AD8;
        --kpi-blue:#1D4ED8; --kpi-blue-soft:#E8EFFF; --kpi-blue-label:#1846B5;
        --kpi-amber:#C2710C; --kpi-amber-soft:#FFF2E0; --kpi-amber-label:#8A5206;
        --kpi-teal:#0B8064; --kpi-teal-soft:#E4F5F0; --kpi-teal-label:#086B55;
        --kpi-violet:#6D4AD8; --kpi-violet-soft:#F0EBFF; --kpi-violet-label:#5534B8;
      }
      .stApp { background: linear-gradient(180deg,#F9FBFF 0%,#F4F7FC 48%,#F6F8FC 100%);
               color:var(--ink); }
      .block-container { max-width: 1460px; padding-top: 1.9rem; padding-bottom: 3rem;
          padding-left: clamp(1.1rem, 3vw, 2.4rem); padding-right: clamp(1.1rem, 3vw, 2.4rem); }
      div[data-testid="stMainBlockContainer"] > div[data-testid="stVerticalBlock"] { gap: 1.25rem; }
      div[data-testid="stTabs"] [role="tabpanel"] > div[data-testid="stVerticalBlock"] { gap: 1.15rem; }
      [data-testid="stSidebar"] { background:var(--surface); border-right:1px solid var(--line);
          box-shadow: 6px 0 24px rgba(15,23,42,.035); }
      [data-testid="stSidebar"] div[data-testid="stVerticalBlock"] { gap: 1.15rem; }
      [data-testid="stSidebar"] label p { font-weight:600; color:var(--ink-soft); }
      [data-testid="stSidebar"] [data-testid="stCaptionContainer"] { margin-top:-.35rem; }
      [data-testid="stSidebar"] [data-testid="stButton"] { margin-top:.1rem; }
      [data-testid="stSidebar"] h1 { font-size: 1.4rem !important; font-weight: 700 !important;
          letter-spacing:-.02em; margin-bottom:.1rem; color:var(--ink); }
      [data-testid="stSidebar"] hr { margin: 1.1rem 0; border-color:var(--line); }
      [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] strong { color:var(--accent-strong); }
      h1 { font-size: 1.95rem !important; font-weight: 700 !important; letter-spacing: -.025em;
           color: var(--ink); margin-bottom:.15rem; line-height: 1.25; }
      h2, h3 { color: var(--ink) !important; letter-spacing: -.015em; }
      h3 { font-size: 1.22rem !important; font-weight: 650 !important; margin-top: .9rem !important;
           margin-bottom: .2rem !important; padding-left:.62rem; border-left:4px solid var(--accent);
           line-height:1.3; }
      div[data-testid="stTabs"] [role="tabpanel"] h3:first-child { margin-top:.1rem !important; }
      p, li { line-height: 1.55; }
      [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {
          color: var(--muted); font-size: .875rem; line-height: 1.5;
      }
      .inline-hint { color: var(--muted); font-size: .85rem; line-height: 1.5; }

      /* KPI cards: color-coded accents by position, with clear hover/focus feedback */
      div[class*="st-key-kpi_row_"] { margin: .05rem 0 .25rem; }
      div[class*="st-key-kpi_row_"] div[data-testid="stHorizontalBlock"] { gap: 1rem !important; }
      div[data-testid="stMetric"] {
          --metric-accent: var(--accent); --metric-soft: var(--accent-soft);
          --metric-label: var(--accent-strong);
          display:flex; flex-direction:column; justify-content:center; gap:.3rem;
          min-height: 7rem; box-sizing:border-box;
          background: linear-gradient(180deg,var(--metric-soft) 0%,#FFFFFF 42%);
          border:1px solid var(--line); border-top:3px solid var(--metric-accent);
          border-radius:14px; padding:.95rem 1.05rem .9rem;
          box-shadow:0 2px 10px rgba(15,23,42,.045);
          transition: border-color .18s ease, box-shadow .18s ease, transform .18s ease;
      }
      div[data-testid="stMetric"]:hover {
          border-color:#B7C8EA; border-top-color:var(--metric-accent);
          box-shadow:0 8px 22px rgba(29,78,216,.12); transform: translateY(-1px);
      }
      div[class*="st-key-kpi_row_"] div[data-testid="stHorizontalBlock"] > div:nth-child(4n+1) div[data-testid="stMetric"] {
          --metric-accent:var(--kpi-blue); --metric-soft:var(--kpi-blue-soft);
          --metric-label:var(--kpi-blue-label);
      }
      div[class*="st-key-kpi_row_"] div[data-testid="stHorizontalBlock"] > div:nth-child(4n+2) div[data-testid="stMetric"] {
          --metric-accent:var(--kpi-amber); --metric-soft:var(--kpi-amber-soft);
          --metric-label:var(--kpi-amber-label);
      }
      div[class*="st-key-kpi_row_"] div[data-testid="stHorizontalBlock"] > div:nth-child(4n+3) div[data-testid="stMetric"] {
          --metric-accent:var(--kpi-teal); --metric-soft:var(--kpi-teal-soft);
          --metric-label:var(--kpi-teal-label);
      }
      div[class*="st-key-kpi_row_"] div[data-testid="stHorizontalBlock"] > div:nth-child(4n+4) div[data-testid="stMetric"] {
          --metric-accent:var(--kpi-violet); --metric-soft:var(--kpi-violet-soft);
          --metric-label:var(--kpi-violet-label);
      }
      div[data-testid="stMetricLabel"] p { color: var(--metric-label) !important;
          font-size:.82rem !important; font-weight:700 !important; letter-spacing:.01em;
          line-height:1.35 !important; }
      div[data-testid="stMetricValue"] { color: var(--ink) !important; font-size:1.5rem !important;
          font-weight:700 !important; letter-spacing:-.02em; font-variant-numeric:tabular-nums;
          white-space:normal; overflow-wrap:anywhere; line-height:1.25; }
      div[data-testid="stMetricDelta"] { font-size:.82rem !important; font-weight:600 !important;
          line-height:1.35; }

      /* Cards, navigation, expanders and controls */
      div[class*="st-key-card_"] { background:var(--surface); border:1px solid var(--line);
          border-radius:16px; padding:1.25rem 1.35rem 1.2rem;
          box-shadow:0 4px 16px rgba(15,23,42,.045);
          transition: border-color .18s ease, box-shadow .18s ease; }
      div[class*="st-key-card_"] div[data-testid="stVerticalBlock"] { gap: .95rem; }
      div[class*="st-key-card_"]:hover { border-color:#C3D1EC;
          box-shadow:0 7px 22px rgba(29,78,216,.075); }
      /* Top navigation: plain, generously spaced tabs with a clear active underline */
      div[data-testid="stTabs"] [role="tablist"] {
          display: flex; flex-wrap: wrap; align-items: center; gap: 2.25rem;
          width: 100%; max-width: 100%; background: transparent;
          border: 0; border-bottom: 1px solid var(--line); border-radius: 0;
          padding: 0; margin: .25rem 0 1.25rem; box-shadow: none;
      }
      div[data-testid="stTabs"] [data-baseweb="tab-highlight"],
      div[data-testid="stTabs"] [data-baseweb="tab-border"] { display:none !important; }
      div[data-testid="stTabs"] button[role="tab"] {
          padding: .58rem .1rem .62rem; margin: 0; min-height: 2.35rem; box-sizing: border-box;
          font-weight: 600; font-size: .96rem; color: var(--muted);
          background: transparent; border: 0; border-radius: 0;
          box-shadow: inset 0 -3px 0 transparent;
          transition: color .15s ease, box-shadow .15s ease;
      }
      div[data-testid="stTabs"] button[role="tab"] p,
      div[data-testid="stTabs"] button[role="tab"] span { color: inherit; }
      div[data-testid="stTabs"] button[role="tab"]:hover {
          color: var(--accent); background: transparent;
          box-shadow: inset 0 -3px 0 #BFD0F5;
      }
      div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
          color: var(--accent); background: transparent;
          box-shadow: inset 0 -3px 0 var(--accent);
      }
      div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] p,
      div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] span {
          color: var(--accent) !important;
      }
      div[data-testid="stTabs"] [role="tabpanel"] { padding-top: .1rem; }
      div[data-testid="stExpander"] { border:1px solid var(--line); border-radius:12px;
          background:#FFFFFF; overflow:hidden;
          transition: border-color .15s ease, box-shadow .15s ease; }
      div[data-testid="stExpander"]:hover { border-color:#B7C8EA;
          box-shadow:0 2px 10px rgba(29,78,216,.06); }
      div[data-testid="stExpander"] summary { font-weight:600; color:var(--ink-soft);
          font-size:.92rem; }
      div[data-testid="stExpander"] summary:hover { color: var(--accent); }
      div[data-testid="stSidebar"] div[data-testid="stExpander"] { background:#F8FAFF; }
      div[data-testid="stPills"] button, div[data-testid="stSegmentedControl"] button {
          transition: border-color .15s ease, background .15s ease, box-shadow .15s ease;
      }
      div[data-testid="stPills"] button { border-radius:999px !important; }
      div[data-testid="stPills"] button:hover, div[data-testid="stSegmentedControl"] button:hover {
          border-color:#8FAEEA !important; box-shadow:0 1px 6px rgba(29,78,216,.10);
      }
      div[data-testid="stButton"] button, div[data-testid="stDownloadButton"] button {
          border-radius:10px; font-weight:600;
          transition: background .15s ease, border-color .15s ease, color .15s ease, box-shadow .15s ease;
      }
      button[data-testid^="stBaseButton-secondary"]:hover {
          border-color: var(--accent) !important; color: var(--accent) !important;
          background: var(--accent-soft) !important; box-shadow:0 2px 8px rgba(29,78,216,.12);
      }
      div[data-baseweb="select"] > div, div[data-baseweb="input"] {
          transition: border-color .15s ease, box-shadow .15s ease;
      }
      div[data-baseweb="select"] > div:hover, div[data-baseweb="input"]:hover {
          border-color:#8FAEEA !important;
      }
      div[data-baseweb="select"] > div:focus-within, div[data-baseweb="input"]:focus-within {
          border-color: var(--accent) !important; box-shadow:0 0 0 3px rgba(29,78,216,.15) !important;
      }
      div[data-testid="stForm"] { border:1px solid var(--line); border-radius:14px;
          padding:1rem 1rem .85rem; background:#F8FAFF; }
      div[data-testid="stDataFrame"] { border:1px solid var(--line); border-radius:12px;
          overflow:hidden; background:#FFFFFF; box-shadow:0 1px 3px rgba(15,23,42,.04); }
      a, button, summary, [role="tab"] { -webkit-tap-highlight-color: transparent; }
      a:focus-visible, button:focus-visible, summary:focus-visible, [role="tab"]:focus-visible {
          outline:2px solid var(--accent) !important; outline-offset:2px;
      }
      .question-hero { display:flex; gap:.65rem; align-items:flex-start; margin:.15rem 0 .5rem; }
      .question-badge { background:linear-gradient(135deg,#1D4ED8 0%,#2563EB 100%); color:#FFFFFF;
          border:1px solid #1A46C2; border-radius:9px; font-weight:700; font-size:.82rem;
          padding:.22rem .58rem; letter-spacing:.02em; white-space:nowrap; margin-top:.12rem;
          box-shadow:0 1px 4px rgba(29,78,216,.24); }
      .question-title { font-size:1.12rem; font-weight:700; color:var(--ink); line-height:1.4;
          letter-spacing:-.015em; }
      .question-text { color:var(--muted); font-size:.92rem; line-height:1.55; margin:0 0 .7rem; }
      .scope-strip { display:flex; flex-wrap:wrap; gap:.65rem; align-items:center;
          background:linear-gradient(90deg,#FFFFFF 0%,#EEF4FF 100%);
          border:1px solid var(--line); border-left:4px solid var(--accent); border-radius:11px;
          padding:.55rem .8rem; margin:.15rem 0 .8rem; color:var(--muted); font-size:.86rem;
          box-shadow:0 2px 8px rgba(15,23,42,.035); }
      .scope-strip b { color:var(--ink); font-weight:600; }
      hr { border-color:var(--line); }
      @media (max-width: 900px) {
        div[data-testid="stTabs"] [role="tablist"] { gap: 1.25rem; }
        div[data-testid="stTabs"] button[role="tab"] { padding: .55rem .05rem .6rem; }
        div[class*="st-key-kpi_row_"] div[data-testid="stHorizontalBlock"] { gap:.75rem !important; }
        div[data-testid="stMetric"] { min-height: 6.2rem; }
      }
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
    st.session_state.pop("_last_city_pick", None)
    st.session_state.pop("city_trend_chart", None)


def apply_brushed_weeks(lo: float, hi: float) -> None:
    """Widget callback: write the clamped brushed range back to the weeks slider."""
    st.session_state["filter_weeks"] = clamped_weeks(lo, hi)


def reset_city() -> None:
    """Widget callback: clear the clicked city filter."""
    st.session_state["filter_city"] = "All"
    st.session_state.pop("_last_city_pick", None)
    st.session_state.pop("city_trend_chart", None)


def clear_nl_history() -> None:
    """Clear the Ask-the-Data session history and current answer."""
    st.session_state["nl_history"] = []
    st.session_state["nl_answer"] = None


def _remember_nl_answer(answer: dict) -> None:
    """Append one Ask-the-Data answer to the session history (last 5, capped preview)."""
    df = answer.get("df")
    rows = df.head(200).to_dict("records") if df is not None else None
    entry = {
        "question": answer.get("question", ""),
        "note": answer.get("note", ""),
        "sql": answer.get("sql"),
        "rows": rows,
    }
    hist = list(st.session_state.get("nl_history") or [])
    hist.append(entry)
    st.session_state["nl_history"] = hist[-5:]


# Apply pending click-through selection before the sidebar widgets are instantiated.
if "_pending_city" in st.session_state:
    pending_city = st.session_state.pop("_pending_city")
    if pending_city in CITY_OPTIONS:
        st.session_state["filter_city"] = pending_city
if "nl_history" not in st.session_state:
    st.session_state["nl_history"] = []


with st.sidebar:
    st.title("🌙 Zippto Night Owl")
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

# Tab 1: live KPIs, trends, simulator, city detail and question browser
with tabs[0]:
    st.subheader("Live KPIs")
    db_mtime = current_db_mtime()
    k = kpis_cached(city, weeks, band, group, db_mtime)
    fed = filtered_unit_economics_cached(city, weeks, band, group, db_mtime)
    rr = repeat_cached(city, weeks, band, group, False, db_mtime)
    rr_night = repeat_cached(city, weeks, band, group, True, db_mtime)
    scope_meta = unit_scope_cached(city, weeks, band, db_mtime)
    total_delivered = int(fed["delivered_orders"].sum()) if len(fed) else 0
    var_cm_order = float(fed["variable_cm"].sum()) / total_delivered if total_delivered else None
    fully_loaded_cm_order = (
        float(fed["fully_loaded_cm"].sum()) / total_delivered if total_delivered else None
    )
    st.markdown(
        f"<div class='scope-strip'>{scope_badge('live')}"
        f"<span><b>City:</b> {html_escape(str(city))}</span>"
        f"<span><b>Weeks:</b> {weeks[0]}–{weeks[1]}</span>"
        f"<span><b>Hour band:</b> {html_escape(str(band_label))}</span>"
        f"<span><b>Group:</b> {html_escape(str(group))}</span></div>",
        unsafe_allow_html=True,
    )
    gap_notice = coverage_gap_notice(band, total_delivered)
    if gap_notice:
        st.warning(gap_notice)
    st.caption("Live KPIs update with the sidebar slice · hover the ⓘ on a card for its definition.")

    with st.container(key="kpi_row_volume"):
        r1 = st.columns(4, gap="medium")
        r1[0].metric("Delivered orders", f"{int(k['delivered_orders'] or 0):,}",
                     help="Cleaned, delivered orders in the active slice.")
        r1[1].metric("Net GMV", money_text(k["net_gmv"]),
                     help="Delivered GMV plus refund rows (net of refunds).")
        r1[2].metric("AOV", money_text(k["aov"]),
                     help="Average delivered order value (GMV).")
        r1[3].metric("Night share", pct_text(k["night_share_pct"]),
                     help="Night delivered orders (00:00–03:59 IST) as % of delivered orders in the slice.")
    with st.container(key="kpi_row_unit"):
        r2 = st.columns(4, gap="medium")
        r2[0].metric("Variable CM / order", money_text(var_cm_order, 2, signed=True),
                     help=VARIABLE_CM_HELP)
        r2[1].metric("Fully loaded CM / order", money_text(fully_loaded_cm_order, 2, signed=True),
                     help=FULLY_LOADED_CM_HELP)
        r2[2].metric("Repeat rate (slice)", pct_text(rr["repeat_rate_pct"]),
                     help="Customers with 2+ delivered orders of any time of day in the active slice, "
                          "as % of customers with 1+.")
        r2[3].metric("Night repeat rate", pct_text(rr_night["repeat_rate_pct"]),
                     help="Customers with 2+ delivered night orders (00:00–03:59 IST) in the active slice, "
                          "as % of night customers; matches Q8 at default filters.")
    with st.container(key="kpi_row_quality"):
        r3 = st.columns(4, gap="medium")
        r3[0].metric("On-time %", pct_text(k["on_time_pct"]),
                     help="Delivered within promised minutes, as % of delivered orders.")
        r3[1].metric("Refund rate", pct_text(k["refund_rate_pct"]),
                     help="Refunded GMV as % of delivered GMV.")

    if scope_meta["includes_night"]:
        store_nights = int(scope_meta["stores"]) * int(scope_meta["nights"])
        if scope_meta["alloc_denominator_orders"]:
            alloc_caption = (
                f"Fixed night-store pool in slice: {money_text(scope_meta['fixed_pool_scope'])} over "
                f"{store_nights:,} store-nights · allocated at "
                f"{money_text(scope_meta['fixed_cost_per_order'], 2)} per delivered order across all arms."
            )
        else:
            alloc_caption = (
                f"Fixed night-store pool in slice: {money_text(scope_meta['fixed_pool_scope'])} over "
                f"{store_nights:,} store-nights · no delivered orders in scope to allocate."
            )
    else:
        alloc_caption = "Day-only band: the fixed night-store pool is excluded (₹0 allocated)."
    st.caption(alloc_caption)

    st.space("medium")
    st.subheader("Trends & margin")
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        with st.container(border=True, key="card_weekly_trend"):
            st.markdown(f"**Weekly trend** &nbsp; {scope_badge('live')}", unsafe_allow_html=True)
            metric = st.segmented_control(
                "Metric", ["Orders", "Net GMV", "Night share %"],
                default="Orders", key="weekly_metric", label_visibility="collapsed",
            ) or "Orders"
            wm = weekly_metrics_cached(city, weeks, band, group, db_mtime)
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
                    lo_w, hi_w = clamped_weeks(*rng)
                    sub = wm[(wm["week_num"] >= lo_w) & (wm["week_num"] <= hi_w)]
                    if len(sub):
                        st.caption(
                            f"Selected weeks {int(sub['week_num'].min())}–{int(sub['week_num'].max())}: "
                            f"{int(sub[['night_orders', 'day_orders']].to_numpy().sum()):,} orders · "
                            f"net GMV ₹{(sub['night_net_gmv'] + sub['day_net_gmv']).sum():,.0f} · "
                            f"night share {100.0 * sub['night_orders'].sum() / max(1, (sub['night_orders'] + sub['day_orders']).sum()):.2f}%.")
                    st.button(
                        "Apply brushed weeks", key="apply_brushed_weeks",
                        on_click=apply_brushed_weeks, args=(lo_w, hi_w),
                        icon=":material/date_range:",
                        help=f"Set the sidebar week slider to {lo_w}–{hi_w} and refresh all live slices.",
                    )
                else:
                    st.caption("Drag across weeks to brush a range · click a legend item to isolate it.")
                with st.expander("Weekly data table"):
                    st.dataframe(wm, hide_index=True, width="stretch")
            else:
                st.caption("No delivered orders in this slice.")

    with right:
        with st.container(border=True, key="card_waterfall"):
            wh_l, wh_r = st.columns([1.9, 1], gap="medium", vertical_alignment="bottom")
            wh_l.markdown(
                f"**Margin waterfall** &nbsp; {scope_badge('canonical')}  \n"
                "<span class='inline-hint'>₹ per delivered order · full-sample canonical · "
                "sidebar filters do not apply</span>",
                unsafe_allow_html=True,
            )
            wf = econ.get("waterfall", {})
            if wf:
                with wh_r:
                    wf_mode = st.segmented_control(
                        "Window", ["Night", "Day"],
                        default="Night", key="wf_window", label_visibility="collapsed",
                    ) or "Night"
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

    st.space("medium")
    st.markdown(f"### CFO what-if lab &nbsp; {scope_badge('canonical')}", unsafe_allow_html=True)
    st.caption("Sidebar filters do not apply · adjust the footprint and pricing levers against the "
               "canonical full-sample night baseline.")
    ctrl_col, out_col = st.columns([1, 1.25], gap="large")
    with ctrl_col:
        with st.container(border=True, key="card_levers"):
            st.markdown("**Levers**")
            preset = st.pills("Quick presets", list(PRESETS.keys()), selection_mode="single",
                              default="Status Quo (16)", key="cfo_preset")
            preset = preset or "Status Quo (16)"
            seed = PRESETS[preset]
            st.caption("Active night stores per city (0–4)")
            p1, p2 = st.columns(2, gap="medium")
            p3, p4 = st.columns(2, gap="medium")
            stores_input: dict[str, int] = {}
            stores_input["Bengaluru"] = p1.slider("Bengaluru", 0, 4, seed["Bengaluru"], key=f"st_blr_{preset}")
            stores_input["Mumbai"] = p2.slider("Mumbai", 0, 4, seed["Mumbai"], key=f"st_mum_{preset}")
            stores_input["Gurugram"] = p3.slider("Gurugram", 0, 4, seed["Gurugram"], key=f"st_gur_{preset}")
            stores_input["Hyderabad"] = p4.slider("Hyderabad", 0, 4, seed["Hyderabad"], key=f"st_hyd_{preset}")
            st.caption("Pricing & demand")
            s1, s2 = st.columns(2, gap="medium")
            target_aov = s1.slider("Target AOV (₹)", 450, 650, 475, step=5, key="cfo_aov")
            delivery_fee = s2.slider("Delivery fee (₹)", 0.0, 50.0, 11.58, step=0.5, key="cfo_fee")
            retention = st.slider("Demand retention when consolidating (%)", 50, 100, 100, step=5,
                                  key="cfo_ret")

    with out_col:
        if econ.get("by_city_night") and econ.get("breakeven_by_city"):
            sim = simulate_footprint(econ, stores_input, target_aov=target_aov,
                                     delivery_fee=delivery_fee, retention_pct=retention)
            with st.container(key="kpi_row_cfo"):
                m1, m2 = st.columns(2, gap="medium")
                m1.metric("Projected Night CM", money_text(sim["projected_cm"], signed=True),
                          delta=f"{sim['delta_vs_baseline']:+,.0f} vs baseline")
                m2.metric("Projected CM / order", money_text(sim["projected_cm_per_order"], 2, signed=True),
                          delta=f"{sim['projected_cm_per_order'] - sim['baseline_cm_per_order']:+.2f} vs baseline")
                m3, m4 = st.columns(2, gap="medium")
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

    st.space("medium")
    st.markdown(f"### City economics &nbsp; {scope_badge('live')}", unsafe_allow_html=True)
    with st.container(border=True, key="card_city_trend"):
        head_l, head_r = st.columns([2.5, 1], gap="medium", vertical_alignment="bottom")
        head_l.markdown(
            f"**Daily delivered orders by city** &nbsp; {scope_badge('live')}  \n"
            "<span class='inline-hint'>Live slice · click a city to filter · hover for values</span>",
            unsafe_allow_html=True,
        )
        cs = city_daily_cached(city, weeks, band, group, db_mtime)
        if len(cs):
            long_city = cs.rename(columns={"date": "date", "orders": "orders"})
            long_city["date"] = pd.to_datetime(long_city["date"])
            with head_r:
                use_ma = st.toggle("7-day rolling average", value=False, key="trend_ma")
            if use_ma:
                long_city["orders"] = long_city.groupby("city")["orders"].transform(
                    lambda s: s.rolling(7, min_periods=1).mean())
            nearest = alt.selection_point(nearest=True, on="pointerover", fields=["date"], empty=False)
            city_sel = alt.selection_point(name="city_pick", fields=["city"], on="click",
                                           clear="doubleclick", empty=True)
            cbase = alt.Chart(long_city).encode(
                x=alt.X("date:T", title=None),
                y=alt.Y("orders:Q", title="Delivered orders" + (" (7-day avg)" if use_ma else "")),
                color=alt.Color("city:N", scale=alt.Scale(domain=CITY_ORDER, range=CITY_COLORS),
                                legend=alt.Legend(title=None, orient="top")),
            )
            clines = cbase.mark_line(strokeWidth=2).encode(
                opacity=alt.condition(city_sel, alt.value(1), alt.value(0.2)),
                tooltip=[alt.Tooltip("date:T", title="Date"), "city", alt.Tooltip("orders:Q", format=",.2f")])
            cpoints = cbase.mark_point(size=42, filled=True).encode(
                opacity=alt.condition(nearest, alt.value(1), alt.value(0.55)),
                size=alt.condition(nearest, alt.value(80), alt.value(38)),
                tooltip=[alt.Tooltip("date:T", title="Date"), "city", alt.Tooltip("orders:Q", format=",.2f")],
            )
            crule = alt.Chart(long_city).mark_rule(color=NEUTRAL, strokeDash=[4, 4]).encode(
                x="date:T",
                opacity=alt.condition(nearest, alt.value(0.75), alt.value(0)),
            )
            city_chart = (clines + cpoints + crule).add_params(nearest, city_sel).interactive().properties(height=270)
            city_event = st.altair_chart(
                chart_theme(city_chart), width="stretch", key="city_trend_chart",
                on_select="rerun", selection_mode="city_pick",
            )
            picked_city = selected_city(city_event)
            if picked_city and picked_city != st.session_state.get("_last_city_pick"):
                if picked_city in CITY_OPTIONS and picked_city != "All":
                    st.session_state["_last_city_pick"] = picked_city
                    st.session_state["_pending_city"] = picked_city
                    st.rerun()
            elif not picked_city:
                st.session_state["_last_city_pick"] = None
            st.caption("Click any city line or point to set the sidebar city filter; double-click to clear.")
            if city != "All":
                st.button("Reset city to All", key="reset_city_btn", on_click=reset_city,
                          icon=":material/location_off:")
        else:
            st.caption("No delivered orders in this slice.")

    t1, t2 = st.columns(2, gap="large")
    with t1:
        with st.expander("Canonical night economics by city · full-sample"):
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
                st.dataframe(fed[["city", "delivered_orders", "net_revenue", "variable_cm",
                                  "variable_cm_per_order", "fixed_cost_allocated", "fully_loaded_cm",
                                  "fully_loaded_cm_per_order"]],
                             hide_index=True, width="stretch", column_config={
                                 "city": "City",
                                 "delivered_orders": "Delivered orders",
                                 "net_revenue": st.column_config.NumberColumn("Net revenue (₹)", format="%.2f"),
                                 "variable_cm": st.column_config.NumberColumn("Variable CM (₹)", format="%.2f"),
                                 "variable_cm_per_order": st.column_config.NumberColumn(
                                     "Variable CM / order (₹)", format="%.2f"),
                                 "fixed_cost_allocated": st.column_config.NumberColumn(
                                     "Fixed pool allocated (₹)", format="%.2f"),
                                 "fully_loaded_cm": st.column_config.NumberColumn(
                                     "Fully loaded CM (₹)", format="%.2f"),
                                 "fully_loaded_cm_per_order": st.column_config.NumberColumn(
                                     "Fully loaded CM / order (₹)", format="%.2f"),
                             })
                st.caption("Net revenue includes attributed refunds; denominators are delivered orders. "
                           "Fully loaded CM subtracts this slice's fixed night-store pool allocation.")
            else:
                st.caption("No delivered/refunded orders in this filter slice.")
        with st.expander("Refund treatment sensitivity · canonical"):
            rs = econ.get("refund_sensitivity") or {}
            if rs.get("night") and rs.get("day"):
                st.caption(rs.get("method", ""))
                r_rows = []
                for win in ("night", "day"):
                    rw = rs[win]
                    r_rows.append({
                        "window": win.title(),
                        "delivered_orders": rw["delivered_orders"],
                        "cm_per_order_incl_refunds": rw["cm_per_order_incl_refunds"],
                        "cm_per_order_excl_refunds": rw["cm_per_order_excl_refunds"],
                        "per_order_delta": rw["per_order_delta"],
                    })
                st.dataframe(pd.DataFrame(r_rows), hide_index=True, width="stretch")
                if rs.get("by_city_night"):
                    city_rs = pd.DataFrame(rs["by_city_night"])
                    st.dataframe(city_rs[["city", "cm_per_order_incl_refunds",
                                          "cm_per_order_excl_refunds", "per_order_delta"]],
                                 hide_index=True, width="stretch")
                st.caption("Headline decision unchanged: Hyderabad remains the worst night city under both "
                           "delivered-only and net-of-refunds treatment.")
    with t2:
        with st.expander("Break-even sensitivity by city · canonical full-sample"):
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

    st.space("medium")
    st.markdown(f"### Business questions &nbsp; {scope_badge('canonical')}", unsafe_allow_html=True)
    with st.container(border=True, key="card_questions"):
        st.caption("Canonical full-sample since-launch answers (weeks 9–16); sidebar filters do not change "
                   "these. Pick a question to inspect its answer table and reference SQL.")
        qids = question_ids(answers)
        if qids:
            left_q, right_q = st.columns([1.25, 2], gap="large")
            with left_q:
                labels = [question_label(qid, answers) for qid in qids]
                label = st.radio("Select question", labels, key="question_picker")
            qid = qids[labels.index(label)]
            qa = answers["answers"][qid]
            with right_q:
                st.markdown(
                    f'<div class="question-hero"><span class="question-badge">Q{int(qid[1:])}</span>'
                    f'<span class="question-title">{html_escape(str(qa["question"]))}</span></div>',
                    unsafe_allow_html=True,
                )
                chart = question_chart(qid, qa, answers)
                if chart is not None:
                    st.altair_chart(chart_theme(chart), width="stretch")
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
    st.markdown(f"### Free-delivery experiment &nbsp; {scope_badge('canonical')}", unsafe_allow_html=True)
    st.caption("Canonical both-arm 42,000-user experiment; city highlights subgroup/novelty view; "
               "weeks/group do not restrict the ITT.")
    if exp:
        itt = exp["itt"]
        with st.container(key="kpi_row_experiment"):
            c1, c2, c3, c4 = st.columns(4, gap="medium")
            c1.metric("Frequency lift", f"{itt['frequency']['lift_pct']:+.2f}%",
                      delta=f"treat {itt['frequency']['treat_mean']:.4f} vs control {itt['frequency']['control_mean']:.4f}",
                      help="Night orders per assigned user, free_delivery vs control (ITT).")
            c2.metric("Conversion lift", f"{itt['conversion']['lift_pct']:+.2f}%",
                      delta=f"{itt['conversion']['treat_pct']:.2f}% vs {itt['conversion']['control_pct']:.2f}%",
                      help="Share of assigned users placing at least one order.")
            c3.metric("AOV difference", f"₹{itt['aov']['treat_mean'] - itt['aov']['control_mean']:+.2f}",
                      delta=f"p={itt['aov']['welch']['p']:.3f}", help="Welch test on delivered order value.")
            c4.metric("Fully loaded CM / user",
                      money_text(itt['contribution_margin_per_user']['diff'], 2, signed=True),
                      delta=f"treat ₹{itt['contribution_margin_per_user']['treat_mean']:.2f} vs "
                            f"control ₹{itt['contribution_margin_per_user']['control_mean']:.2f}",
                      delta_color="inverse",
                      help="Contribution margin per assigned user including the fixed night-store "
                           f"allocation (₹{itt.get('store_alloc_per_order_inr', 0.0):.2f}/order).")
        vcm = itt.get("variable_cm_per_user")
        if vcm:
            st.caption(
                f"Variable CM/user: {money_text(vcm['diff'], 2, signed=True)} · fully loaded CM/user: "
                f"{money_text(itt['contribution_margin_per_user']['diff'], 2, signed=True)} "
                f"(includes the committed fixed-store allocation of ₹{itt.get('store_alloc_per_order_inr', 0.0):.2f}/order)."
            )

        st.space("small")
        left, right = st.columns([1.15, 1], gap="large")
        with left:
            with st.container(border=True, key="card_novelty"):
                st.markdown(f"**Novelty decay** &nbsp; {scope_badge('canonical')}", unsafe_allow_html=True)
                nov_metric = st.segmented_control(
                    "Metric", ["Frequency lift %", "Orders per user: treat vs control"],
                    default="Frequency lift %", key="novelty_metric", label_visibility="collapsed",
                ) or "Frequency lift %"
                if city != "All":
                    wdf = city_novelty_cached(city, db_mtime).copy()
                    wdf["week_num"] = wdf["week"]
                    st.caption(f"City subgroup view: **{city}** · hover for values.")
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
                    nlayers.append(nbase.mark_line(color=NIGHT, strokeWidth=2.5).encode(y="lift_pct:Q"))
                    nlayers.append(nbase.mark_point(size=65, filled=True, color=NIGHT).encode(
                        y="lift_pct:Q", tooltip=tip_cols).add_params(nearest))
                    nlayers.append(alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(
                        strokeDash=[4, 4], color=NEUTRAL).encode(y="y:Q"))
                    nlayers.append(alt.Chart(wdf).mark_rule(color=NEUTRAL, strokeDash=[4, 4]).encode(
                        x="week:O",
                        opacity=alt.condition(nearest, alt.value(0.75), alt.value(0)),
                    ))
                else:
                    nlong = wdf.melt(id_vars=["week"], value_vars=["orders_per_user_treat",
                                                                     "orders_per_user_control"],
                                     var_name="group", value_name="orders_per_user")
                    nlong["group"] = nlong["group"].map({
                        "orders_per_user_treat": "free_delivery (treat)", "orders_per_user_control": "control"})
                    nbase = alt.Chart(nlong).encode(x=alt.X("week:O", title="Week"))
                    nlayers = [
                        nbase.mark_line(strokeWidth=2.2).encode(
                            y=alt.Y("orders_per_user:Q", title="Night orders per assigned user"),
                            color=alt.Color("group:N", scale=alt.Scale(
                                domain=["free_delivery (treat)", "control"], range=[NIGHT, DAY]),
                                legend=alt.Legend(title=None, orient="top"))),
                        nbase.mark_point(size=65, filled=True).encode(
                            y="orders_per_user:Q",
                            color=alt.Color("group:N", scale=alt.Scale(
                                domain=["free_delivery (treat)", "control"], range=[NIGHT, DAY]),
                                legend=None),
                            tooltip=[alt.Tooltip("week:O", title="Week"), "group",
                                     alt.Tooltip("orders_per_user:Q", format=".4f")],
                        ).add_params(nearest),
                        alt.Chart(nlong).mark_rule(color=NEUTRAL, strokeDash=[4, 4]).encode(
                            x="week:O",
                            opacity=alt.condition(nearest, alt.value(0.75), alt.value(0)),
                        ),
                    ]
                st.altair_chart(chart_theme(alt.layer(*nlayers).properties(height=265)),
                                width="stretch")
                st.caption("Hover for values · the vertical rule follows the pointer.")
                with st.expander("Weekly novelty table"):
                    show_cols = [c for c in ["week", "orders_treat", "orders_control", "orders_per_user_treat",
                                             "orders_per_user_control", "lift_pct", "lift_ci95_low_pct",
                                             "lift_ci95_high_pct", "p"] if c in wdf.columns]
                    st.dataframe(wdf[show_cols], hide_index=True, width="stretch")
        with right:
            with st.container(border=True, key="card_subgroups"):
                sh_l, sh_r = st.columns([1.7, 1], gap="medium", vertical_alignment="bottom")
                sh_l.markdown(f"**Subgroup frequency lift** &nbsp; {scope_badge('canonical')}",
                              unsafe_allow_html=True)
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
                    strokeDash=[3, 3], color=NEUTRAL).encode(x="x:Q"))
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

    st.space("medium")
    st.subheader("Daytime halo & cannibalisation")
    if halo:
        d = halo["did"]
        with st.container(key="kpi_row_halo"):
            c1, c2, c3 = st.columns(3, gap="medium")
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
    st.markdown(f"### 4-week night demand forecast &nbsp; {scope_badge('canonical')}", unsafe_allow_html=True)
    st.caption("Canonical weeks 17–20 forecast · 23 Nov – 20 Dec 2026 · sidebar city selects the series; "
               "weeks/group do not apply. Scroll to zoom, drag to pan and hover for values.")
    fc = load_json("results/forecast.json") or {}
    fcf = load_csv("results/forecast.csv")
    if fc and fcf is not None:
        fw = pd.DataFrame(fc["four_week_summary"])
        fw["model"] = fw["series"].map(fc["selected_model_per_series"])
        tot = fw[fw["series"] == "Total"].iloc[0]
        coh = fc.get("coherence") or {}
        with st.container(key="kpi_row_forecast"):
            c1, c2, c3, c4 = st.columns(4, gap="medium")
            c1.metric("Total 4-week forecast", f"{tot['yhat_4wk']:,.0f}",
                      delta=f"{tot['vs_last_4wk_pct']:+.2f}% vs last 4 weeks")
            if coh:
                c2.metric("Bottom-up city sum", f"{coh['city_sum_yhat_4wk']:,.1f}",
                          delta=f"{coh['gap_orders']:+,.2f} vs independent Total", delta_color="off",
                          help="Sum of the four city forecasts; the independent aggregate Total model is not "
                               "constrained to equal this sum.")
            else:
                c2.metric("Bottom-up city sum", "—", delta="coherence unavailable", delta_color="off")
            c3.metric("95% prediction interval", f"{tot['lo95_4wk']:,.0f} – {tot['hi95_4wk']:,.0f}",
                      help="Conformal interval from rolling-origin backtest residuals.")
            c4.metric("Total-series backtest WAPE", f"{fc['total_series_4wk'][0]['WAPE_pct']:.2f}%",
                      delta=f"best: {fc['total_series_4wk'][0]['model']}", delta_color="off")
        if coh:
            st.caption(
                f"Forecast coherence: independent aggregate Total {coh['total_yhat_4wk']:,.1f} vs "
                f"bottom-up city sum {coh['city_sum_yhat_4wk']:,.1f} · gap "
                f"{coh['gap_orders']:+,.2f} orders ({coh['gap_pct_of_total']:+.2f}% of Total). "
                "Each series selects its own model; Total is not constrained to equal the city sum."
            )
        st.space("small")
        default_series = city if city != "All" else "Total"
        with st.container(border=True, key="card_forecast_controls"):
            st.markdown(f"**Forecast controls** &nbsp; {scope_badge('canonical')}", unsafe_allow_html=True)
            fcol1, fcol2, fcol3, fcol4, fcol5 = st.columns([1.4, 1.1, .8, .8, 1.2],
                                                             gap="medium",
                                                             vertical_alignment="bottom")
            with fcol1:
                series = st.selectbox("Series", SERIES_OPTIONS, index=SERIES_OPTIONS.index(default_series),
                                      key=f"fc_series_{default_series}",
                                      help="Starts on the sidebar city when one is selected.")
            with fcol2:
                granularity = st.segmented_control(
                    "Granularity", ["Weekly", "Daily"],
                    default="Weekly", key="fc_granularity",
                ) or "Weekly"
            with fcol3:
                show80 = st.checkbox("80% PI", value=True, key="fc_show80")
            with fcol4:
                show95 = st.checkbox("95% PI", value=True, key="fc_show95")
            with fcol5:
                st.caption(f"Model: **{fc['selected_model_per_series'][series]}**")

        act = forecast_actuals(series, granularity, db_mtime)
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
                layers.append(alt.Chart(bridge).mark_line(color=FORECAST_LINE, strokeDash=[4, 4],
                                                          strokeWidth=1.8).encode(x="date:T", y="value:Q"))
        if len(fdf):
            if show95:
                layers.append(alt.Chart(fdf).mark_area(opacity=0.14, color=NEUTRAL).encode(
                    x=alt.X("date:T", title=None), y=alt.Y("lo95:Q"), y2="hi95:Q"))
            if show80:
                layers.append(alt.Chart(fdf).mark_area(opacity=0.28, color=DAY).encode(
                    x=alt.X("date:T", title=None), y=alt.Y("lo80:Q"), y2="hi80:Q"))
            fmark = alt.Chart(fdf).mark_line(color=FORECAST_LINE, strokeWidth=2.4, strokeDash=[6, 4],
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

        st.space("small")
        left, right = st.columns([1.15, 1], gap="large")
        with left:
            if coh:
                with st.expander("Forecast coherence · independent Total vs city sum"):
                    st.caption(coh.get("method", ""))
                    coh_summary = pd.DataFrame([
                        {"basis": "Aggregate Total model (independent)",
                         "yhat_4wk": coh["total_yhat_4wk"],
                         "gap_orders": 0.0},
                        {"basis": "Sum of four city models (bottom-up)",
                         "yhat_4wk": coh["city_sum_yhat_4wk"],
                         "gap_orders": coh["gap_orders"]},
                    ])
                    st.dataframe(coh_summary, hide_index=True, width="stretch")
                    if coh.get("weekly"):
                        st.dataframe(pd.DataFrame(coh["weekly"]), hide_index=True, width="stretch")
            with st.expander("4-week summary by series"):
                st.dataframe(fw[["series", "model", "yhat_4wk", "lo80_4wk", "hi80_4wk", "lo95_4wk", "hi95_4wk",
                                 "last_4wk_actual", "vs_last_4wk_pct"]],
                             hide_index=True, width="stretch")
                st.caption("Rows are fitted independently per series; see the coherence diagnostic for the "
                           "bottom-up city sum versus the aggregate Total model.")
            with st.expander("Daily forecast preview"):
                st.dataframe(fcf[fcf["series"].isin(["Total", "Bengaluru", "Hyderabad"])].head(28),
                             hide_index=True, width="stretch", height=250)
            st.download_button(
                "Download 4-week forecast CSV",
                data=fcf.to_csv(index=False).encode("utf-8"),
                file_name="zippto_night_forecast_weeks17-20.csv",
                mime="text/csv",
                key="forecast_download",
                help=f"Full {len(fcf)} rows: 5 series × 28 daily forecast horizons.",
            )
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
    else:
        st.info("Forecast artifacts are unavailable. Run `python -m nightowl.forecast` to generate them.")

# Tab 4: Ask the Data (NL-to-SQL)
with tabs[3]:
    st.markdown(f"### Natural-language SQL explorer &nbsp; {scope_badge('unfiltered')}", unsafe_allow_html=True)
    st.caption("Not filtered by sidebar; queries run against the read-only DuckDB sandbox with a row cap. "
               f"Active key source: {key_source}. Without a key, gold-set questions return reference SQL.")
    con = get_con()
    nl = load_json("results/nl2sql.json")
    sample = pd.DataFrame([{"id": g["id"], "kind": g["kind"], "question": g["question"]}
                           for g in nl2sql_mod.load_gold_expected(con)])
    if sample.empty:
        sample = pd.DataFrame(columns=["id", "kind", "question"])

    if nl:
        secret_values = tuple(sorted({v for v in (active_key, server_key) if v}))
        issues = benchmark_issues(nl, secret_values=secret_values)
        if issues:
            st.warning("Benchmark payload validation warning: " + "; ".join(issues))
        summary = benchmark_summary(nl) or {}
        mode_label = summary.get("mode") or "unknown mode"
        if str(mode_label).upper().startswith("SELFTEST"):
            st.info("Benchmark artifact is a harness self-test, not a live Gemini run. "
                    "Run `python -m nightowl.nl2sql` with an API key for a live benchmark.")
        st.markdown(
            f"**Latest benchmark scorecard** &nbsp; {scope_badge('canonical')}  \n"
            f"<span class='inline-hint'>{html_escape(str(mode_label))} · "
            f"{html_escape(str(summary.get('model', '')))} · "
            f"{html_escape(str(summary.get('timestamp_utc', '')))}</span>",
            unsafe_allow_html=True,
        )

        def _rate_text(v) -> str:
            return f"{float(v):.1f}%" if v is not None else "—"

        with st.container(key="kpi_row_benchmark"):
            s1, s2, s3, s4, s5 = st.columns(5, gap="medium")
            s1.metric("Execution success", _rate_text(summary.get("execution_success_rate_pct")),
                      help=f"{summary.get('n_questions', 0)} gold questions executed in the read-only sandbox.")
            s2.metric("Exact match", _rate_text(summary.get("exact_match_rate_pct")),
                      help="All gold questions: alias-aware, row-order-insensitive exact match.")
            s3.metric("Official Q1–Q12", _rate_text(summary.get("official_12_match_rate_pct")))
            s4.metric("Adversarial", _rate_text(summary.get("adversarial_match_rate_pct")))
            lat = summary.get("mean_latency_ms")
            s5.metric("Mean latency", f"{float(lat):,.0f} ms" if lat is not None else "—")
        nl_df = pd.DataFrame(nl.get("results") or [])
        with st.expander(f"Per-question benchmark results · {summary.get('n_questions', len(nl_df))} questions",
                         expanded=False):
            show_cols = [c for c in ("id", "kind", "exec_ok", "matched", "attempts", "latency_ms", "question")
                         if c in nl_df.columns]
            st.dataframe(nl_df[show_cols] if show_cols else nl_df,
                         hide_index=True, width="stretch")
    else:
        st.info("No live benchmark shipped; run `python -m nightowl.nl2sql` with GEMINI_API_KEY / "
                "GOOGLE_API_KEY to generate `results/nl2sql.json` and `reports/nl2sql.md`.")

    st.space("small")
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
            ans = answer_question(quick_picks[picked], api_key, con, server_model)
            st.session_state["nl_answer"] = ans
            _remember_nl_answer(ans)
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
                ans = answer_question(question, api_key, con, server_model)
                st.session_state["nl_answer"] = ans
                _remember_nl_answer(ans)
        st.caption(f"Sandbox: read-only DuckDB `SELECT` with a {nl2sql_mod.ROW_CAP:,}-row cap; "
                   "sidebar filters do not apply.")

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
                numeric_cols = [c for c in df.columns
                                if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])]
                if len(df) == 1 and numeric_cols:
                    st.markdown("**Result summary**")
                    with st.container(key="kpi_row_ask"):
                        for start in range(0, len(numeric_cols), 4):
                            chunk = numeric_cols[start:start + 4]
                            slots = st.columns(len(chunk), gap="medium")
                            for slot, col in zip(slots, chunk):
                                slot.metric(column_label(col), format_result_value(col, df.iloc[0][col]))
                elif 2 <= len(df) <= 30 and numeric_cols:
                    plot, x_col, metric_choices, temporal = prepare_result_frame(df)
                    if x_col and metric_choices:
                        default_metric = pick_metric_column(
                            metric_choices, a.get("question", "")) or metric_choices[0]
                        if len(metric_choices) == 1:
                            y_col = metric_choices[0]
                        else:
                            y_col = st.selectbox(
                                "Chart metric", metric_choices,
                                index=metric_choices.index(default_metric),
                                format_func=column_label, key="auto_chart_metric",
                            )
                        st.markdown("**Preview chart**")
                        chart = build_result_chart(plot, x_col, y_col, temporal)
                        st.altair_chart(chart_theme(chart), width="stretch")
                st.download_button("Download result CSV", df.to_csv(index=False).encode("utf-8"),
                                   file_name="ask_the_data_result.csv", mime="text/csv", key="ask_download")
            if a.get("sql"):
                with st.expander("View SQL query", expanded=False):
                    st.code(a["sql"], language="sql")

    hist = st.session_state.get("nl_history") or []
    if hist:
        st.space("small")
        with st.container(border=True, key="card_nl_history"):
            hh_l, hh_r = st.columns([3.5, 1], gap="medium", vertical_alignment="bottom")
            hh_l.markdown(f"**Session history** · last {len(hist)} question(s)")
            hh_r.button("Clear history", key="clear_nl_history", on_click=clear_nl_history)
            for idx, h in enumerate(reversed(hist)):
                title = f"{h.get('question', '')} · {h.get('note', '')}"[:160]
                with st.expander(title, expanded=False):
                    if h.get("sql"):
                        st.code(h["sql"], language="sql")
                    if h.get("rows"):
                        st.dataframe(pd.DataFrame(h["rows"]), hide_index=True, width="stretch")
