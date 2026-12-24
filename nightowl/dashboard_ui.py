"""Pure presentation helpers for the Streamlit dashboard.

Kept free of Streamlit imports so labels, SQL lookup and table shaping can be
unit-tested. Run tests: python -m pytest -q tests/test_dashboard_ui.py
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Mapping

import pandas as pd

CITY_OPTIONS = ["All", "Bengaluru", "Gurugram", "Hyderabad", "Mumbai"]
EXPERIMENT_GROUPS = ["All", "free_delivery", "control"]
HOUR_BANDS: dict[str, str | None] = {
    "All hours": None,
    "00:00-03:59 Night": "00-04",
    "04:00-05:59": "04-06",
    "06:00-21:59 Day": "06-22",
    "22:00-23:59": "22-24",
}

QUESTION_TITLES: dict[str, str] = {
    "q01": "Delivered orders",
    "q02": "Net GMV by city",
    "q03": "Night order share",
    "q04": "AOV: night vs day",
    "q05": "On-time %: night vs day",
    "q06": "Contribution margin per order",
    "q07": "City with worst night margin",
    "q08": "Night repeat rate",
    "q09": "Refund rate: night vs day",
    "q10": "Duplicate rows removed",
    "q11": "UTC-stamped raw rows",
    "q12": "Experiment orders/user & lift",
}

ANSWER_LABELS: dict[str, str] = {
    "delivered_orders": "Delivered orders",
    "city": "City",
    "delivered_gmv": "Delivered GMV (₹)",
    "refund_gmv": "Refund GMV (₹)",
    "net_gmv": "Net GMV (₹)",
    "rank": "Rank",
    "delivered_orders_since_launch": "Delivered orders (since launch)",
    "night_orders": "Night orders",
    "night_order_share_pct": "Night share (%)",
    "order_window": "Window",
    "aov_gmv": "AOV (₹)",
    "on_time_pct": "On-time (%)",
    "net_revenue": "Net revenue (₹)",
    "rider_cost": "Rider cost (₹)",
    "packaging_cost": "Packaging cost (₹)",
    "night_store_cost": "Fixed store pool (₹)",
    "contribution_margin_total": "Contribution margin (₹)",
    "cm_per_order": "CM per order (₹)",
    "night_delivered_orders": "Night orders",
    "cm_per_night_order": "CM per night order (₹)",
    "night_customers": "Night customers",
    "repeat_customers": "Repeat customers",
    "night_repeat_rate_pct": "Night repeat rate (%)",
    "refunded_gmv": "Refunded GMV (₹)",
    "refund_rate_pct": "Refund rate (%)",
    "duplicate_order_rows_removed": "Duplicate order rows removed",
    "utc_stamped_raw_rows": "UTC-stamped raw rows",
    "experiment_group": "Experiment group",
    "assigned_users": "Assigned users",
    "night_orders_per_assigned_user": "Night orders per assigned user",
}

INTEGER_LABELS = {
    "Delivered orders",
    "Delivered orders (since launch)",
    "Night orders",
    "Rank",
    "Night customers",
    "Repeat customers",
    "Duplicate order rows removed",
    "UTC-stamped raw rows",
    "Assigned users",
}
MONEY_LABELS = {
    "Delivered GMV (₹)",
    "Refund GMV (₹)",
    "Net GMV (₹)",
    "AOV (₹)",
    "Net revenue (₹)",
    "Rider cost (₹)",
    "Packaging cost (₹)",
    "Fixed store pool (₹)",
    "Contribution margin (₹)",
    "CM per order (₹)",
    "CM per night order (₹)",
    "Refunded GMV (₹)",
}
PERCENT_LABELS = {
    "Night share (%)",
    "On-time (%)",
    "Night repeat rate (%)",
    "Refund rate (%)",
}
RATE_LABELS = {"Night orders per assigned user"}


def resolve_server_api_key(environ: Mapping[str, str], secrets: Mapping | None = None) -> str | None:
    """Server default Gemini key from environment, then Streamlit secrets."""
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        value = (environ.get(name) or "").strip()
        if value:
            return value
    if secrets is not None:
        for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            try:
                value = secrets.get(name)
            except Exception:  # noqa: BLE001 - Streamlit secrets backend may be absent
                value = None
            if value and str(value).strip():
                return str(value).strip()
    return None


def resolve_api_key(user_key: str | None, server_key: str | None) -> tuple[str | None, str]:
    """Pick a session key over the server default and label the active source."""
    own = (user_key or "").strip()
    if own:
        return own, "your session key"
    if server_key:
        return server_key, "server default"
    return None, "none (offline reference SQL)"


def question_ids(answers: Mapping) -> list[str]:
    """Ordered question ids present in results/answers.json."""
    return sorted(answers.get("answers", {}))


def question_label(qid: str, answers: Mapping) -> str:
    """Compact picker label, e.g. 'Q4 · AOV: night vs day'."""
    number = int(qid.lstrip("qQ"))
    return f"Q{number} · {QUESTION_TITLES.get(qid, qid)}"


def relabel_answers(df: pd.DataFrame) -> pd.DataFrame:
    """Rename answer-table columns to readable labels."""
    return df.rename(columns={c: ANSWER_LABELS.get(c, c.replace("_", " ").title()) for c in df.columns})


def extract_view_sql(sql_text: str, views: set[str] | None = None) -> dict[str, str]:
    """Extract CREATE OR REPLACE VIEW bodies keyed by lower-case view name."""
    pattern = re.compile(
        r"CREATE\s+OR\s+REPLACE\s+VIEW\s+(\w+)\s+AS\s+(.*?);",
        flags=re.IGNORECASE | re.DOTALL,
    )
    found = {m.group(1).lower(): m.group(2).strip() for m in pattern.finditer(sql_text)}
    if views is not None:
        found = {k: v for k, v in found.items() if k in views}
    return found


def question_sql_map(sql_path: Path) -> dict[str, str]:
    """Per-question SQL from sql/business_questions.sql (includes q12_lift)."""
    if not sql_path.exists():
        return {}
    return extract_view_sql(sql_path.read_text(encoding="utf-8"), set(QUESTION_TITLES) | {"q12_lift"})


def filter_summary(city: str, weeks: tuple[int, int], band_label: str, group: str) -> str:
    """One-line description of the active live filters."""
    return f"City: {city} · Weeks: {weeks[0]}–{weeks[1]} · {band_label} · Group: {group}"


def waterfall_steps(window: Mapping) -> list[dict]:
    """Waterfall bar rows for one canonical window (night or day)."""
    orders = max(1, int(window["delivered_orders"]))
    steps = [
        ("Net revenue", float(window["net_revenue"]) / orders, "total"),
        ("Rider", -float(window["rider_cost"]) / orders, "delta"),
        ("Packaging", -float(window["packaging_cost"]) / orders, "delta"),
        ("Store pool", -float(window["night_store_cost"]) / orders, "delta"),
        ("Net CM", float(window["cm_per_order"]), "final"),
    ]
    rows: list[dict] = []
    running = 0.0
    for i, (label, value, kind) in enumerate(steps):
        if kind == "total":
            start, end, typ = 0.0, value, "Revenue"
            running = value
        elif kind == "delta":
            start, end, typ = running, running + value, "Cost"
            running += value
        else:
            start, end, typ = 0.0, value, "Net CM"
        rows.append({
            "order": i,
            "label": label,
            "low": round(min(start, end), 2),
            "high": round(max(start, end), 2),
            "value": round(value, 2),
            "type": typ,
        })
    return rows
