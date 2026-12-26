"""Pure presentation helpers for the Streamlit dashboard.

Kept free of Streamlit imports so labels, SQL lookup and table shaping can be
unit-tested. Run tests: python -m pytest -q tests/test_project.py
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Mapping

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
COVERAGE_GAP_BAND = "04-06"
COVERAGE_GAP_MESSAGE = (
    "No orders exist in the source data for 04:00–05:59 IST across all 16 weeks "
    "(coverage gap, not zero demand)."
)
COVERAGE_GAP_OPTION_HELP = (
    "04:00–05:59 IST has zero delivered orders in the source data across all 16 weeks — "
    "a coverage gap, not zero demand."
)
VARIABLE_CM_HELP = (
    "Net revenue after discounts and attributed refunds, minus rider and packaging cost "
    "per delivered order. The fixed night-store pool is excluded."
)
FULLY_LOADED_CM_HELP = (
    "Net revenue after discounts and attributed refunds, minus rider, packaging, and the "
    "slice's fixed night-store pool. Day-only bands exclude the night pool."
)
SCOPE_LABELS: dict[str, str] = {
    "live": "LIVE SLICE",
    "canonical": "CANONICAL FULL-SAMPLE",
    "unfiltered": "UNFILTERED",
}
KNOWN_BENCHMARK_KINDS = {"official", "adversarial"}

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


def resolve_server_model(environ: Mapping[str, str], secrets: Mapping | None = None) -> str | None:
    """Optional server model override from environment, then Streamlit secrets."""
    names = ("GEMINI_MODEL",)
    for name in names:
        value = (environ.get(name) or "").strip()
        if value:
            return value
    if secrets is not None:
        for name in names:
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


def scope_badge(kind: str) -> str:
    """Render an inline badge distinguishing live slices from canonical full-sample views."""
    key = str(kind).strip().lower()
    label = SCOPE_LABELS.get(key, str(kind).upper())
    if key == "live":
        bg, fg, border = "#E7EEFF", "#1741A6", "#B9CCF8"
    else:
        bg, fg, border = "#EEF2F7", "#334155", "#C8D4E3"
    return (
        f"<span style='display:inline-block;background:{bg};color:{fg};border:1px solid {border};"
        "border-radius:999px;font-size:.72rem;font-weight:700;letter-spacing:.045em;"
        "padding:.12rem .52rem;vertical-align:middle;white-space:nowrap'>"
        f"{label}</span>"
    )


def clamped_weeks(lo: float | None, hi: float | None, min_week: int = 9, max_week: int = 16) -> tuple[int, int]:
    """Clamp a brushed week range to the launch window and return integer bounds."""
    if lo is None or hi is None:
        return (min_week, max_week)
    a, b = float(lo), float(hi)
    if not (math.isfinite(a) and math.isfinite(b)):
        return (min_week, max_week)
    if a > b:
        a, b = b, a
    lo_i = max(min_week, min(max_week, int(round(a))))
    hi_i = max(min_week, min(max_week, int(round(b))))
    if hi_i < lo_i:
        lo_i, hi_i = hi_i, lo_i
    return (lo_i, hi_i)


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


def selected_city(event, name: str = "city_pick") -> str | None:
    """Extract the clicked city from an Altair point-selection event."""
    try:
        data = event.selection if hasattr(event, "selection") else event.get("selection")
        if not isinstance(data, Mapping) or not data:
            return None
        node = data.get(name)
        if node is None:
            node = next((v for v in data.values() if isinstance(v, Mapping) and "city" in v), None)
        if isinstance(node, Mapping):
            val = node.get("city")
            if isinstance(val, Mapping):
                val = val.get("city")
            if isinstance(val, (list, tuple)):
                val = val[0] if val else None
            return str(val) if val else None
        if isinstance(node, str):
            return node or None
    except Exception:  # noqa: BLE001 - selection payload is UI-only
        return None
    return None


def coverage_gap_notice(band: str | None, delivered_orders: int | None) -> str | None:
    """Return an explicit coverage-gap warning for the empty 04:00-05:59 band."""
    if band == COVERAGE_GAP_BAND and not int(delivered_orders or 0):
        return COVERAGE_GAP_MESSAGE
    return None


def benchmark_summary(benchmark: Mapping | None) -> dict[str, Any] | None:
    """Normalise the optional live NL-to-SQL benchmark payload for the dashboard scorecard."""
    if not benchmark:
        return None
    results = benchmark.get("results") or []
    return {
        "mode": benchmark.get("mode", ""),
        "model": benchmark.get("model", ""),
        "timestamp_utc": benchmark.get("timestamp_utc", ""),
        "n_questions": int(benchmark.get("n_questions", len(results)) or 0),
        "execution_success_rate_pct": benchmark.get("execution_success_rate_pct"),
        "exact_match_rate_pct": benchmark.get("exact_match_rate_pct"),
        "official_12_match_rate_pct": benchmark.get("official_12_match_rate_pct"),
        "adversarial_match_rate_pct": benchmark.get("adversarial_match_rate_pct"),
        "mean_latency_ms": benchmark.get("mean_latency_ms"),
    }


def benchmark_issues(benchmark: Mapping | None, secret_values: tuple[str, ...] = ()) -> list[str]:
    """Validate a benchmark payload for known kinds/statuses and accidental secret leakage."""
    if not benchmark:
        return []
    issues: list[str] = []
    for r in benchmark.get("results", []):
        if r.get("kind") not in KNOWN_BENCHMARK_KINDS:
            issues.append(f"unknown kind: {r.get('kind')!r}")
        if not isinstance(r.get("exec_ok"), bool) or not isinstance(r.get("matched"), bool):
            issues.append(f"non-boolean status for {r.get('id')!r}")
    raw = str(benchmark)
    for secret in secret_values:
        if secret and secret in raw:
            issues.append("benchmark payload leaks a configured secret")
    return issues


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
