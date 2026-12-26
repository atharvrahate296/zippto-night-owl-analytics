"""Shared palette constants, DuckDB connection, cached loaders, and formatting helpers."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

from nightowl.config import DUCKDB_PATH, ROOT
from nightowl.dashboard_queries import (
    city_daily_orders,
    city_weekly_novelty,
    filtered_kpis,
    filtered_unit_economics,
    repeat_rate,
    unit_economics_scope,
    weekly_metrics,
)

NIGHT, DAY, POS, NEG, NEUTRAL = "#1D4ED8", "#C2710C", "#0B8064", "#C0364E", "#5B6B80"
INK, MUTED = "#0B1B33", "#42526B"
CITY_COLORS = ["#1D4ED8", "#C2710C", "#0B8064", "#6D4AD8"]
FORECAST_LINE = "#B45309"
CHART_FONT = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
SERIES_OPTIONS = ["Total", "Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
CITY_ORDER = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]


@st.cache_resource
def get_con():
    """Return a read-only DuckDB connection, bootstrapping the warehouse on cold start."""
    if not DUCKDB_PATH.exists():
        with st.spinner("First run: building the cleaned DuckDB warehouse from data/raw/orders.csv ..."):
            subprocess.run([sys.executable, "-m", "nightowl.clean"], cwd=str(ROOT), check=True)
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
    """Load a JSON artifact from the repo root with mtime-aware caching."""
    return _load_json_cached(name, _file_mtime(name))


def load_csv(name: str):
    """Load a CSV artifact from the repo root with mtime-aware caching."""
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
    """Query actual delivered night orders at daily or weekly granularity."""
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
    """Format a percentage metric value."""
    return f"{float(value):.2f}%" if value is not None else "—"


def money_text(value, decimals: int = 0, signed: bool = False) -> str:
    """Format a rupee metric value."""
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
