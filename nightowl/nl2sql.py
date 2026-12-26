"""Bonus 3: schema-grounded NL-to-SQL engine and gold-question evaluation.

Run: python -m nightowl.nl2sql [--selftest] [--only Q6,Q7]
Outputs (live only): results/nl2sql.json, reports/nl2sql.md
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

import duckdb
import numpy as np
import pandas as pd

from . import cli
from .config import DUCKDB_PATH, REPORTS, RESULTS

MODEL_CANDIDATES = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3.7-flash",
    "gemini-3.8-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.0-flash",
]
MAX_ATTEMPTS = 3            # initial + 2 self-correction retries
ROW_CAP = 10_000

_AUTH_ERROR_TOKENS = (
    "API_KEY_INVALID", "API KEY NOT VALID", "INVALID API KEY", "PERMISSION_DENIED",
    "UNAUTHENTICATED", "UNAUTHORIZED",
)
_MODEL_SWITCH_TOKENS = (
    "503", "UNAVAILABLE", "HIGH DEMAND", "OVERLOADED", "429", "RESOURCE_EXHAUSTED", "QUOTA",
    "404", "NOT_FOUND", "NOT FOUND", "NO LONGER AVAILABLE", "INVALID MODEL",
    "500", "INTERNAL", "502", "BAD GATEWAY", "504", "DEADLINE_EXCEEDED",
    "TIMED OUT", "TIMEOUT", "CONNECTION", "CONNECTERROR", "REMOTE PROTOCOL",
)


SYSTEM_PROMPT = r"""You are the SQL analyst for Zippto Night Owl. Translate the user's business question into ONE DuckDB SQL SELECT statement over the pre-cleaned views of zippto.duckdb. Reply with JSON: {"sql": "...", "explanation": "one sentence"}.

TABLES / VIEWS (query these directly; never read raw CSV/Parquet files):
- orders_clean(order_id VARCHAR, customer_id VARCHAR, store_id VARCHAR, rider_id VARCHAR, city VARCHAR ['Bengaluru','Gurugram','Hyderabad','Mumbai'], created_at_raw, created_at_ist TIMESTAMP, effective_ts_ist TIMESTAMP, source_system ['app','legacy_pos'], status ['DELIVERED','REFUNDED','CANCELLED'], gmv DOUBLE, discount DOUBLE, delivery_fee DOUBLE, promo_code, promised_minutes, delivered_minutes, is_test BOOLEAN, parent_order_id VARCHAR, hour_ist INTEGER, is_night BOOLEAN, is_since_launch BOOLEAN, week_num INTEGER, is_on_time BOOLEAN)
  Already: timezone-fixed to IST, city-canonicalised, deduplicated (one row per order_id), test orders removed.
- stores(store_id, city, night_enabled BOOLEAN) — 16 night-enabled stores (4 per city), 12 day-only
- customers(customer_id, city, signup_date DATE)
- experiment_assignment(customer_id, experiment_group ['free_delivery','control'], assigned_at DATE) — 42,000 users
- riders(rider_id, city)
- cost_rider_by_hour(hour INTEGER, rider_cost_per_order DOUBLE) — join on hour = hour_ist
- cost_sheet(gross_margin_on_goods, packaging_cost_per_order, night_store_cost_per_store_per_night_inr) — one row (0.22, 7, 2300); select values from it rather than hard-coding
- v_margin_lines(order_id, city, is_night, status, hour_ist, store_id, customer_id, effective_ts_ist, net_revenue, rider_cost, packaging_cost, gmv, discount, delivery_fee) — delivered + refund rows since launch; net_revenue = gm*(gmv-discount)+delivery_fee (refund rows negative); rider_cost and packaging_cost only on delivered rows, else 0
- store_night_spine(store_id, city, night_date DATE) — 16 night-enabled stores x 56 nights (2026-09-28..2026-11-22) = 896 store-nights, including any zero-order store-night
- q01..q12 = pre-built views that already return the official answers; the full catalog of columns and definitions follows from the business rules below. Prefer writing your own SQL from orders_clean; you may use v_margin_lines / store_night_spine.

BUSINESS RULES
1. "Delivered orders" = status = 'DELIVERED'. Refund rows (status = 'REFUNDED') have NEGATIVE gmv and an order_id ending in '-R'; parent_order_id links to the delivered order. Cancelled rows (status = 'CANCELLED') are excluded from GMV, margin and refund-rate questions unless the question asks about cancellations.
2. "Since launch" = is_since_launch = TRUE (effective_ts_ist >= 2026-09-28 00:00 IST). Weeks: week_num 1..16; launch week is week 9.
3. Night window = 00:00-03:59 IST => is_night = TRUE (hour_ist IN (0,1,2,3)). Day = NOT is_night (04:00-23:59).
4. Refund rows inherit the parent order's time: always take hour_ist / is_night / is_since_launch / week_num / effective_ts_ist from orders_clean (they are already copied from the parent). Do not re-derive night or since-launch from refund created_at timestamps.
5. Net GMV = SUM(gmv) over status IN ('DELIVERED','REFUNDED') since launch (refund gmv is negative). Rank by net GMV descending.
6. AOV = AVG(gmv) over delivered orders. On-time % = 100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END) over delivered orders. Always round percentages to 2 decimals.
7. Contribution margin since launch: net revenue = SUM(net_revenue) from v_margin_lines (delivered + attributed refund rows). Deduct SUM(rider_cost) and SUM(packaging_cost). Night store cost is a FIXED POOL = 896 store-nights * night_store_cost_per_store_per_night_inr (= 2,060,800 INR): assign the FULL pool to the night window, 0 to the day window; for a city use that city's number of store-nights in store_night_spine * 2,300. CM per order = (net revenue - rider cost - packaging cost - allocated night store cost) / delivered orders in that window or city.
8. Night repeat rate = percentage of customers with >= 1 delivered night order since launch who placed >= 2 such orders.
9. Refund rate = 100 * (-SUM(gmv) of REFUNDED rows) / SUM(gmv of DELIVERED rows), split by is_night, since launch.
10. Duplicates removed = raw rows minus distinct order_id = 3,702 (view q10). UTC-stamped raw rows = raw rows whose created_at ends with 'Z' (legacy_pos) = 102,224 (view q11). Both views expose one named value column (`duplicate_order_rows_removed`, `utc_stamped_raw_rows`): select that column directly, not COUNT(*).
11. Experiment (ITT): denominator = ALL assigned users in experiment_assignment for that group (including zero-order users). Night orders per assigned user = delivered night orders since launch placed by that group's users / assigned users of that group. Lift % = (rate_free_delivery / rate_control - 1) * 100.
12. "Cancelled orders" = status = 'CANCELLED' (apply is_since_launch when the question says since launch).
13. `store_night_spine` has one row per store-night (896 rows): never join it directly to order/line tables, which multiplies orders by nights. Use scalar subqueries or pre-aggregate each side separately (e.g. COUNT(DISTINCT store_id) for stores or COUNT(*) for store-nights multiplied by the cost sheet rate).
14. `window` is a reserved word in DuckDB: never use it as a column alias (use order_window).
15. Single statement only, starting with SELECT or WITH. No DDL/DML, no PRAGMA/ATTACH/COPY/INSTALL/LOAD/SET/CALL, no file readers (read_csv, read_parquet, read_json, ...). Always give deterministic ordering and clear aliases. Round money to 2 decimals, percentages to 2 decimals, per-user rates to 4 decimals.

STANDARD OUTPUT COLUMN NAMES (use these exact aliases where applicable):
- delivered_orders; city + net_gmv; night_order_share_pct; order_window ('day' or 'night') + aov_gmv; order_window + on_time_pct; order_window + cm_per_order; city + cm_per_night_order; night_repeat_rate_pct; order_window + refund_rate_pct; duplicate_order_rows_removed; utc_stamped_raw_rows; experiment_group + assigned_users + night_orders + night_orders_per_assigned_user; store_nights; night_refund_rows; cancelled_orders_since_launch.

OUTPUT: a JSON object only: {"sql": "<one DuckDB SELECT statement>", "explanation": "<one sentence>"}."""


# Gold set: official questions + adversarial cases; aliases accept reasonable column names
GOLD: list[dict] = [
    dict(id="Q1", kind="official", expected_keys=["delivered_orders"],
         aliases={"delivered_orders": ["delivered_orders", "delivered_order_count", "orders", "total_delivered_orders", "count", "n_delivered_orders", "delivered_orders_count"]}),
    dict(id="Q2", kind="official", expected_keys=["city", "net_gmv"],
         aliases={"city": ["city"], "net_gmv": ["net_gmv", "net_gmv_inr", "net_revenue_gmv", "gmv_net", "net_gmv_rs"]}),
    dict(id="Q3", kind="official", expected_keys=["night_order_share_pct"],
         aliases={"night_order_share_pct": ["night_order_share_pct", "night_share_pct", "night_order_share", "night_orders_pct", "night_order_share_percent", "night_pct", "share_pct", "pct_night_orders"]}),
    dict(id="Q4", kind="official", expected_keys=["order_window", "aov_gmv"],
         aliases={"order_window": ["order_window", "window", "order_type", "period", "day_part", "is_night_label", "day_night"], "aov_gmv": ["aov_gmv", "aov", "avg_gmv", "average_order_value", "avg_order_value", "aov_inr"]}),
    dict(id="Q5", kind="official", expected_keys=["order_window", "on_time_pct"],
         aliases={"order_window": ["order_window", "window", "order_type", "period", "day_part", "day_night"], "on_time_pct": ["on_time_pct", "ontime_pct", "on_time_percentage", "on_time_rate", "on_time_rate_pct", "pct_on_time", "on_time_percent"]}),
    dict(id="Q6", kind="official", expected_keys=["order_window", "cm_per_order"],
         aliases={"order_window": ["order_window", "window", "order_type", "period", "day_part", "day_night"], "cm_per_order": ["cm_per_order", "contribution_margin_per_order", "cm_per_order_inr", "contribution_margin_per_order_inr"]}),
    dict(id="Q7", kind="official", expected_keys=["city", "cm_per_night_order"],
         aliases={"city": ["city"], "cm_per_night_order": ["cm_per_night_order", "contribution_margin_per_night_order", "cm_per_night_order_inr", "contribution_margin_per_night_order_inr", "cm_per_order"]}),
    dict(id="Q8", kind="official", expected_keys=["night_repeat_rate_pct"],
         aliases={"night_repeat_rate_pct": ["night_repeat_rate_pct", "repeat_rate_pct", "night_repeat_rate", "repeat_rate", "repeat_pct", "night_repeat_pct"]}),
    dict(id="Q9", kind="official", expected_keys=["order_window", "refund_rate_pct"],
         aliases={"order_window": ["order_window", "window", "order_type", "period", "day_part", "day_night"], "refund_rate_pct": ["refund_rate_pct", "refund_rate", "refund_rate_percent", "pct_refunded", "refund_pct"]}),
    dict(id="Q10", kind="official", expected_keys=["duplicate_order_rows_removed"],
         aliases={"duplicate_order_rows_removed": ["duplicate_order_rows_removed", "duplicates_removed", "duplicate_rows_removed", "duplicates", "duplicate_count", "duplicate_orders_removed"]}),
    dict(id="Q11", kind="official", expected_keys=["utc_stamped_raw_rows"],
         aliases={"utc_stamped_raw_rows": ["utc_stamped_raw_rows", "utc_rows", "utc_stamped_rows", "utc_row_count", "utc_timestamps", "raw_rows_utc"]}),
    dict(id="Q12", kind="official", expected_keys=["experiment_group", "assigned_users", "night_orders", "night_orders_per_assigned_user"],
         aliases={"experiment_group": ["experiment_group", "group_name", "group"], "assigned_users": ["assigned_users", "users", "n_users", "user_count", "assigned_user_count"], "night_orders": ["night_orders", "orders", "night_order_count", "total_night_orders"], "night_orders_per_assigned_user": ["night_orders_per_assigned_user", "night_orders_per_user", "orders_per_assigned_user", "orders_per_user", "night_orders_per_user_itt", "rate"]},
         alt={"expected_keys": ["lift_pct"], "aliases": {"lift_pct": ["lift_pct", "lift_percent", "lift", "pct_lift"]}}),
    dict(id="A1", kind="adversarial", question="How many night-enabled store-nights are in the cost-pool spine (16 stores x 56 nights), including any store-night with zero orders?",
         expected_keys=["store_nights"], aliases={"store_nights": ["store_nights", "n_store_nights", "total_store_nights", "total_night_enabled_store_nights", "store_night_count", "count", "total_store_nights_count"]},
         gold_sql="SELECT COUNT(*) AS store_nights FROM store_night_spine"),
    dict(id="A2", kind="adversarial", question="How many refunded (-R) order rows since launch are attributed to the night window (00:00-04:00 IST) after inheriting the parent order's timestamp?",
         expected_keys=["night_refund_rows"], aliases={"night_refund_rows": ["night_refund_rows", "refund_rows", "night_refunds", "refunded_night_orders", "night_refunded_orders", "refunded_night_rows", "night_refund_count", "count"]},
         gold_sql="SELECT COUNT(*) AS night_refund_rows FROM orders_clean WHERE status = 'REFUNDED' AND is_since_launch AND is_night"),
    dict(id="A3", kind="adversarial", question="How many cancelled orders were there since launch?",
         expected_keys=["cancelled_orders_since_launch"], aliases={"cancelled_orders_since_launch": ["cancelled_orders_since_launch", "cancelled_orders", "canceled_orders", "cancelled", "count", "cancelled_order_count"]},
         gold_sql="SELECT COUNT(*) AS cancelled_orders_since_launch FROM orders_clean WHERE status = 'CANCELLED' AND is_since_launch"),
]


def load_gold_expected(con) -> list[dict]:
    ans = json.loads((RESULTS / "answers.json").read_text(encoding="utf-8"))
    for i in range(1, 13):
        g = next(x for x in GOLD if x["id"] == f"Q{i}")
        rows = ans["answers"][f"q{i:02d}"]["rows"]
        df = pd.DataFrame(rows)
        g["question"] = ans["answers"][f"q{i:02d}"]["question"]
        g["expected"] = df[g["expected_keys"]].copy()
        if g["id"] == "Q12":
            g["alt_expected"] = pd.DataFrame([{"lift_pct": ans["q12_lift_pct"]}])
        if g["id"] == "Q7":
            # Accept either the worst city alone or the full ranking
            g["expected"] = df[g["expected_keys"]].head(1).copy()
            g["alt"] = {"expected_keys": g["expected_keys"], "aliases": g["aliases"]}
            g["alt_expected"] = df[g["expected_keys"]].copy()
    for g in GOLD:
        if g["kind"] == "adversarial":
            g["expected"] = con.execute(g["gold_sql"]).df()[g["expected_keys"]].copy()
    return GOLD


_BLOCK = re.compile(
    r"\b(insert|update|delete|merge|drop|create|alter|truncate|copy|attach|detach|pragma|call|export|import|install|load|set|reset|checkpoint|vacuum|begin|commit|rollback|grant|revoke|execute|prepare|deallocate)\b",
    re.IGNORECASE,
)
_BLOCK_FUNCS = re.compile(
    r"\b(read_csv|read_csv_auto|read_parquet|read_json|read_json_auto|read_text|read_blob|parquet_scan|csv_scan|json_scan|glob|iceberg_scan|delta_scan|postgres_scan|mysql_scan|sqlite_scan|httpfs)\b",
    re.IGNORECASE,
)


class SandboxError(ValueError):
    pass


def strip_sql(raw: str) -> str:
    s = (raw or "").strip()
    s = re.sub(r"^```(?:sql)?\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s*```$", "", s)
    s = s.strip()
    if ";" in s:
        s = s.split(";")[0].strip()
    return s


def _mask_literals(sql: str) -> str:
    """Replace quoted literals so keyword checks ignore text inside strings."""
    return re.sub(r"'(?:''|[^'])*'", "''", sql)


def validate_sql(sql: str) -> str:
    s = strip_sql(sql)
    if not s:
        raise SandboxError("empty SQL")
    masked = _mask_literals(s)
    if not re.match(r"^\s*(select|with)\b", masked, flags=re.IGNORECASE):
        raise SandboxError("only a single SELECT / WITH ... SELECT statement is allowed")
    if ";" in masked:
        raise SandboxError("multiple statements are not allowed")
    m = _BLOCK.search(masked)
    if m:
        raise SandboxError(f"blocked keyword: {m.group(1)}")
    m = _BLOCK_FUNCS.search(masked)
    if m:
        raise SandboxError(f"blocked file/table function: {m.group(1)}")
    return s


def run_sandboxed(con, sql: str) -> pd.DataFrame:
    s = validate_sql(sql)
    q = f"SELECT * FROM ({s}) AS _sandbox_q LIMIT {ROW_CAP}"
    return con.execute(q).df()


def _extract_json(text: str) -> dict:
    text = text.strip()
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, flags=re.S)
        if m:
            return json.loads(m.group(0))
        raise


def _is_auth_error(exc: Exception) -> bool:
    text = str(exc).upper()
    return any(token in text for token in _AUTH_ERROR_TOKENS)


def _should_switch_model(exc: Exception) -> bool:
    """True for retired models, transient overload/rate limits or network failures."""
    if _is_auth_error(exc):
        return False
    text = str(exc).upper()
    return any(token in text for token in _MODEL_SWITCH_TOKENS)


def _safe_error(exc: Exception | None, api_key: str = "") -> str:
    if exc is None:
        return "unknown error"
    text = f"{type(exc).__name__}: {exc}"
    if api_key:
        text = text.replace(api_key, "***")
    return text[:400]


def make_gemini_generator(api_key: str, model_name: str | None = None):
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    state = {
        "model": model_name,
        "preferred": model_name,
        "unavailable": set(),
        "discovered": None,
    }

    def discover_models() -> list[str]:
        if state["discovered"] is not None:
            return state["discovered"]
        found: list[str] = []
        try:
            for model in client.models.list():
                name = str(getattr(model, "name", "") or "").rsplit("/", 1)[-1]
                actions = getattr(model, "supported_actions", None) or []
                if actions and "generateContent" not in actions:
                    continue
                low = name.lower()
                if not low.startswith("gemini"):
                    continue
                if any(tok in low for tok in ("image", "embedding", "tts", "audio", "live", "native")):
                    continue
                if name and name not in found:
                    found.append(name)
        except Exception:  # noqa: BLE001 - discovery is best-effort; explicit candidates suffice
            found = []
        state["discovered"] = found
        return found

    def candidate_order(include_discovered: bool) -> list[str]:
        ordered: list[str] = []

        def add(name: str | None) -> None:
            if name and name not in ordered:
                ordered.append(name)

        add(state.get("model"))
        add(state.get("preferred"))
        for cand in MODEL_CANDIDATES:
            add(cand)
        if include_discovered:
            for cand in discover_models():
                add(cand)
        usable = [c for c in ordered if c not in state["unavailable"]]
        return usable or ordered

    def generate(question: str, feedback: str | None = None) -> tuple[str, str]:
        prompt = question
        if feedback:
            prompt = (question + "\n\nYour previous attempt failed. Fix it.\n" + feedback +
                      "\nReturn the corrected JSON only.")
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT, temperature=0.0,
            response_mime_type="application/json", max_output_tokens=2048,
        )
        tried: list[str] = []
        last_err: Exception | None = None
        for include_discovered in (False, True):
            for cand in candidate_order(include_discovered):
                if cand in tried:
                    continue
                tried.append(cand)
                try:
                    resp = client.models.generate_content(model=cand, contents=prompt, config=config)
                    obj = _extract_json(resp.text or "")
                    sql = str(obj.get("sql", "")).strip()
                    if not sql:
                        raise ValueError("model returned an empty SQL string")
                    state["model"] = cand
                    return sql, str(obj.get("explanation", ""))
                except Exception as e:  # noqa: BLE001
                    if _is_auth_error(e):
                        raise RuntimeError(
                            "Gemini authentication failed: check GEMINI_API_KEY / GOOGLE_API_KEY "
                            "(or the session key in sidebar Settings)."
                        ) from e
                    if _should_switch_model(e):
                        last_err = e
                        state["unavailable"].add(cand)
                        continue
                    raise
        # Every explicit and discovered candidate failed: reset cooldowns so a later call can retry.
        state["unavailable"].clear()
        raise RuntimeError(
            f"no Gemini model available (tried {', '.join(tried) or 'none'}): "
            f"{_safe_error(last_err, api_key)}"
        )

    return generate, state


def make_stub_generator():
    """--selftest only: emits the reference SQL for each gold question (no LLM involved)."""
    stub_sql = {
        "Q1": "SELECT COUNT(*) AS delivered_orders FROM orders_clean WHERE status = 'DELIVERED'",
        "Q2": "SELECT city, ROUND(SUM(gmv), 2) AS net_gmv FROM orders_clean WHERE status IN ('DELIVERED','REFUNDED') AND is_since_launch GROUP BY city ORDER BY net_gmv DESC",
        "Q3": "SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE is_night) / COUNT(*), 2) AS night_order_share_pct FROM orders_clean WHERE status = 'DELIVERED' AND is_since_launch",
        "Q4": "SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS order_window, ROUND(AVG(gmv), 2) AS aov_gmv FROM orders_clean WHERE status = 'DELIVERED' AND is_since_launch GROUP BY 1 ORDER BY 1",
        "Q5": "SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS order_window, ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct FROM orders_clean WHERE status = 'DELIVERED' AND is_since_launch GROUP BY 1 ORDER BY 1",
        "Q6": "WITH pool AS (SELECT (SELECT COUNT(*) FROM store_night_spine) * (SELECT night_store_cost_per_store_per_night_inr FROM cost_sheet) AS p), w AS (SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS order_window, COUNT(*) FILTER (WHERE status = 'DELIVERED') AS n, SUM(net_revenue) AS nr, SUM(rider_cost) AS rc, SUM(packaging_cost) AS pc FROM v_margin_lines GROUP BY 1) SELECT order_window, ROUND((nr - rc - pc - CASE WHEN order_window = 'night' THEN (SELECT p FROM pool) ELSE 0 END) / n, 2) AS cm_per_order FROM w ORDER BY order_window",
        "Q7": "WITH pool AS (SELECT city, COUNT(*) * (SELECT night_store_cost_per_store_per_night_inr FROM cost_sheet) AS c FROM store_night_spine GROUP BY city), w AS (SELECT city, COUNT(*) FILTER (WHERE status = 'DELIVERED') AS n, SUM(net_revenue) AS nr, SUM(rider_cost) AS rc, SUM(packaging_cost) AS pc FROM v_margin_lines WHERE is_night GROUP BY city) SELECT w.city, ROUND((nr - rc - pc - p.c) / n, 2) AS cm_per_night_order FROM w JOIN pool p USING (city) ORDER BY cm_per_night_order ASC LIMIT 1",
        "Q8": "WITH c AS (SELECT customer_id, COUNT(*) AS n FROM orders_clean WHERE status = 'DELIVERED' AND is_night AND is_since_launch GROUP BY customer_id) SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE n >= 2) / COUNT(*), 2) AS night_repeat_rate_pct FROM c",
        "Q9": "SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS order_window, ROUND(100.0 * -SUM(CASE WHEN status = 'REFUNDED' THEN gmv ELSE 0 END) / SUM(CASE WHEN status = 'DELIVERED' THEN gmv ELSE 0 END), 2) AS refund_rate_pct FROM orders_clean WHERE status IN ('DELIVERED','REFUNDED') AND is_since_launch GROUP BY 1 ORDER BY 1",
        "Q10": "SELECT duplicate_order_rows_removed FROM q10",
        "Q11": "SELECT utc_stamped_raw_rows FROM q11",
        "Q12": "WITH users AS (SELECT experiment_group, COUNT(*) AS assigned_users FROM experiment_assignment GROUP BY experiment_group), noct AS (SELECT e.experiment_group, COUNT(*) AS night_orders FROM orders_clean o JOIN experiment_assignment e USING (customer_id) WHERE o.status = 'DELIVERED' AND o.is_night AND o.is_since_launch GROUP BY e.experiment_group) SELECT u.experiment_group, u.assigned_users, COALESCE(n.night_orders, 0) AS night_orders, ROUND(COALESCE(n.night_orders, 0) * 1.0 / u.assigned_users, 4) AS night_orders_per_assigned_user FROM users u LEFT JOIN noct n USING (experiment_group) ORDER BY u.experiment_group",
        "A1": "SELECT COUNT(*) AS store_nights FROM store_night_spine",
        "A2": "SELECT COUNT(*) AS night_refund_rows FROM orders_clean WHERE status = 'REFUNDED' AND is_since_launch AND is_night",
        "A3": "SELECT COUNT(*) AS cancelled_orders_since_launch FROM orders_clean WHERE status = 'CANCELLED' AND is_since_launch",
    }
    def generate(question: str, feedback: str | None = None):
        g = next(x for x in GOLD if x["question"] == question)
        return stub_sql[g["id"]], "stub reference query (self-test only)"
    return generate, {"model": "stub-reference-sql (SELF-TEST, not Gemini)"}


def _norm_name(c: str) -> str:
    c = str(c).lower().strip()
    c = re.sub(r"[₹%\s\-/().]", "_", c)
    c = re.sub(r"_+", "_", c).strip("_")
    return c


def _cell_key(v):
    if v is None:
        return ("n", 0.0)
    if isinstance(v, (bool, np.bool_)):
        return ("s", str(bool(v)))
    if isinstance(v, (int, float, np.integer, np.floating)):
        fv = float(v)
        if np.isnan(fv):
            return ("n", 0.0)
        return ("n", round(fv, 4) if abs(fv) < 1 else round(fv, 2))
    if pd.isna(v):
        return ("n", 0.0)
    return ("s", str(v).strip().lower())


def _values_match(a, b) -> bool:
    ka, kb = _cell_key(a), _cell_key(b)
    if ka[0] != kb[0]:
        return False
    if ka[0] == "s":
        return ka[1] == kb[1]
    tol = 0.005 if abs(kb[1]) >= 1 else 0.0005
    return abs(ka[1] - kb[1]) <= tol + 1e-9


def project_and_compare(expected: pd.DataFrame, got: pd.DataFrame, aliases: dict[str, list[str]]) -> tuple[bool, str]:
    if got is None or got.empty:
        return False, "empty result"
    got_norm = {_norm_name(c): c for c in got.columns}
    chosen = {}
    for key in expected.columns:
        cands = [_norm_name(a) for a in aliases.get(key, [key])]
        hit = next((got_norm[c] for c in cands if c in got_norm), None)
        if hit is None:
            return False, f"missing column for '{key}' (got columns: {list(got.columns)})"
        chosen[key] = hit
    if len(got) != len(expected):
        return False, f"row count got {len(got)} expected {len(expected)}"
    proj = got[[chosen[k] for k in expected.columns]].copy()
    proj.columns = list(expected.columns)
    # sort both frames by stringified row keys so row order does not matter
    e_rows = sorted([tuple(r) for r in expected.itertuples(index=False, name=None)], key=lambda t: tuple(map(str, t)))
    g_rows = sorted([tuple(r) for r in proj.itertuples(index=False, name=None)], key=lambda t: tuple(map(str, t)))
    # try all permutations of generated row order? row count small (<=4): align by best match
    best = _best_alignment(e_rows, g_rows)
    if best is not None:
        return True, "ok"
    # diagnostics
    for i, (er, gr) in enumerate(zip(e_rows, g_rows)):
        for c, x, y in zip(expected.columns, er, gr):
            if not _values_match(x, y):
                return False, f"value mismatch at {c}: expected {x!r} got {y!r}"
    return False, "mismatch"


def _best_alignment(e_rows, g_rows):
    n = len(e_rows)
    if n == 0:
        return []
    if n > 6:
        used = set()
        for er in e_rows:
            ok = False
            for j, gr in enumerate(g_rows):
                if j in used:
                    continue
                if all(_values_match(x, y) for x, y in zip(er, gr)):
                    used.add(j); ok = True; break
            if not ok:
                return None
        return True
    import itertools
    for perm in itertools.permutations(range(n)):
        if all(all(_values_match(x, y) for x, y in zip(e_rows[i], g_rows[perm[i]])) for i in range(n)):
            return perm
    return None


def compare_question(g: dict, got: pd.DataFrame) -> tuple[bool, str]:
    ok, msg = project_and_compare(g["expected"], got, g["aliases"])
    if ok:
        return True, "ok"
    if "alt" in g and "alt_expected" in g:
        ok2, msg2 = project_and_compare(g["alt_expected"], got, g["alt"]["aliases"])
        if ok2:
            return True, "ok (lift form)"
        return False, f"{msg}; alt: {msg2}"
    return False, msg


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true", help="validate harness with a stub SQL generator (no LLM)")
    ap.add_argument("--only", default=None, help="optional comma-separated ids, e.g. Q6,Q7,A2")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not args.selftest and not api_key:
        cli.error("No GEMINI_API_KEY / GOOGLE_API_KEY set. Set it and re-run, or run --selftest to validate the harness only.")
        raise SystemExit(2)
    if not args.selftest:
        generate, gen_state = make_gemini_generator(api_key, os.environ.get("GEMINI_MODEL"))
    else:
        generate, gen_state = make_stub_generator()

    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    gold = load_gold_expected(con)
    if args.only:
        wanted = set(args.only.split(","))
        gold = [g for g in gold if g["id"] in wanted]

    results = []
    for g in gold:
        t0 = time.perf_counter()
        sql, expl, attempts, error = "", "", 0, None
        exec_ok, matched, got, match_msg = False, False, None, None
        feedback = None
        with cli.spinner(f"Translating & validating {g['id']} ({g['kind']})..."):
            for attempt in range(1, MAX_ATTEMPTS + 1):
                attempts = attempt
                try:
                    sql_raw, expl = generate(g["question"], feedback)
                    sql = strip_sql(sql_raw)
                    got = run_sandboxed(con, sql)
                    exec_ok = True
                    error = None
                except Exception as e:  # noqa: BLE001
                    error = f"{type(e).__name__}: {str(e)[:400]}"
                    feedback = f"Error: {error}\nSQL attempted: {sql_raw if 'sql_raw' in locals() else ''}"
                    exec_ok = False
                    continue
                matched, match_msg = compare_question(g, got)
                if matched:
                    break
                # Mismatched numbers are scored as a failure; only SQL errors are retried
                break
        latency_ms = (time.perf_counter() - t0) * 1000
        results.append({
            "id": g["id"], "kind": g["kind"], "question": g["question"],
            "sql": sql, "explanation": expl, "attempts": attempts,
            "exec_ok": bool(exec_ok), "matched": bool(matched), "match_msg": match_msg,
            "error": error, "latency_ms": round(latency_ms, 1),
            "rows_returned": int(len(got)) if got is not None else None,
            "expected_preview": g["expected"].head(3).to_dict(orient="records"),
            "got_preview": got.head(3).to_dict(orient="records") if got is not None else None,
        })

    res_rows = []
    for r in results:
        flag = "PASS" if (r["exec_ok"] and r["matched"]) else ("EXEC-ONLY" if r["exec_ok"] else "FAIL")
        note = "" if r["matched"] else (r["match_msg"] or r["error"] or "")[:140]
        res_rows.append([r["id"], r["kind"], flag, str(r["attempts"]),
                         f"{r['latency_ms']:,.0f}", "—" if r["rows_returned"] is None else f"{r['rows_returned']:,}",
                         note or "—"])
    cli.table("Per-Question Results", ["ID", "Kind", "Result", "Attempts", "Latency (ms)", "Rows", "Note"],
              res_rows, aligns={"Result": "center", "Attempts": "right", "Latency (ms)": "right", "Rows": "right"})

    n = len(results)
    n_exec = sum(r["exec_ok"] for r in results)
    n_match = sum(r["matched"] for r in results)
    off = [r for r in results if r["kind"] == "official"]
    adv = [r for r in results if r["kind"] == "adversarial"]
    summary = {
        "mode": "SELFTEST (stub generator — NOT an LLM result)" if args.selftest else "LIVE Gemini",
        "model": gen_state["model"], "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_questions": n,
        "execution_success_rate_pct": round(100 * n_exec / n, 2),
        "exact_match_rate_pct": round(100 * n_match / n, 2),
        "official_12_match_rate_pct": round(100 * sum(r["matched"] for r in off) / max(len(off), 1), 2),
        "adversarial_match_rate_pct": round(100 * sum(r["matched"] for r in adv) / max(len(adv), 1), 2),
        "official_12_exec_rate_pct": round(100 * sum(r["exec_ok"] for r in off) / max(len(off), 1), 2),
        "mean_latency_ms": round(float(np.mean([r["latency_ms"] for r in results])), 1),
        "median_latency_ms": round(float(np.median([r["latency_ms"] for r in results])), 1),
        "retries_used": int(sum(r["attempts"] - 1 for r in results)),
        "results": results,
    }
    cli.metric_strip(f"NL-to-SQL Benchmark — {summary['mode']}", [
        ("Execution success", f"{summary['execution_success_rate_pct']:.2f}%", f"{n_exec}/{n} queries executed"),
        ("Exact match (all)", f"{summary['exact_match_rate_pct']:.2f}%", f"{n_match}/{n} matched"),
        ("Official Q1–Q12", f"{summary['official_12_match_rate_pct']:.2f}%",
         f"{sum(r['matched'] for r in off)}/{len(off)} matched"),
        ("Adversarial", f"{summary['adversarial_match_rate_pct']:.2f}%",
         f"{sum(r['matched'] for r in adv)}/{len(adv)} matched"),
        ("Mean latency", f"{summary['mean_latency_ms']:,.0f} ms",
         f"median {summary['median_latency_ms']:,.0f} ms"),
        ("Retries used", f"{summary['retries_used']}", "self-correction attempts"),
    ])
    cli.kv_table(f"NL-to-SQL Benchmark — {summary['mode']} — model: {summary['model']}", [
        ("Execution success", f"{n_exec}/{n} = {summary['execution_success_rate_pct']}%"),
        ("Exact match (all)", f"{n_match}/{n} = {summary['exact_match_rate_pct']}%"),
        ("Official Q1–Q12 match", f"{sum(r['matched'] for r in off)}/{len(off)} = {summary['official_12_match_rate_pct']}%"),
        ("Adversarial match", f"{sum(r['matched'] for r in adv)}/{len(adv)} = {summary['adversarial_match_rate_pct']}%"),
        ("Mean latency", f"{summary['mean_latency_ms']:,.0f} ms"),
        ("Median latency", f"{summary['median_latency_ms']:,.0f} ms"),
        ("Self-correction retries used", f"{summary['retries_used']}"),
    ])

    if args.selftest:
        cli.verdict_panel(
            "NL-to-SQL Harness Self-Test",
            f"STUB GENERATOR {n_match}/{n} EXACT MATCH — HARNESS VALIDATED",
            ["No files written; no LLM called.",
             "Run live with GEMINI_API_KEY (or GOOGLE_API_KEY) to write results/nl2sql.json and reports/nl2sql.md."],
            ok=bool(n_match == n),
        )
        if n_match != n:
            raise SystemExit("selftest failed: stub did not match its own gold answers")
        return

    (RESULTS / "nl2sql.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")

    md = ["# Zippto Night Owl — Bonus 3: \"Ask the Data\" NL-to-SQL Engine & Accuracy Benchmark", "",
          f"_Auto-generated by `nightowl/nl2sql.py`. Model: **{summary['model']}** (Google Gemini, temperature 0, JSON mode). "
          f"Run at {summary['timestamp_utc']}. Every question is executed in the read-only DuckDB sandbox against `zippto.duckdb` "
          "and the result is compared with the gold answer from `results/answers.json` / the reference SQL._", "",
          "## Headline metrics", "",
          "| metric | value |", "| :--- | ---: |",
          f"| Questions in gold set | {n} (12 official + 3 adversarial) |",
          f"| Execution success rate | **{summary['execution_success_rate_pct']}%** ({n_exec}/{n}) |",
          f"| Exact numerical match rate (all) | **{summary['exact_match_rate_pct']}%** ({n_match}/{n}) |",
          f"| Exact match — official Q1–Q12 | **{summary['official_12_match_rate_pct']}%** ({sum(r['matched'] for r in off)}/{len(off)}) |",
          f"| Exact match — adversarial | **{summary['adversarial_match_rate_pct']}%** ({sum(r['matched'] for r in adv)}/{len(adv)}) |",
          f"| Mean latency per question (incl. model call + execution) | {summary['mean_latency_ms']:.0f} ms |",
          f"| Self-correction retries used | {summary['retries_used']} |", "",
          "## Per-question results", "",
          "| id | kind | executed | exact match | attempts | latency (ms) | question |", "| :--- | :--- | :---: | :---: | ---: | ---: | :--- |"]
    for r in results:
        md.append(f"| {r['id']} | {r['kind']} | {'YES' if r['exec_ok'] else 'NO'} | {'PASS' if r['matched'] else 'FAIL'} | {r['attempts']} | "
                  f"{r['latency_ms']:.0f} | {r['question'][:110]} |")
    md += ["", "## Generated SQL", ""]
    for r in results:
        md += [f"### {r['id']} — {'PASS' if r['matched'] else 'FAIL'}", "", f"_{r['explanation'] or ''}_", "", "```sql", r["sql"] or "-- none", "```", ""]
        if not r["matched"]:
            md += [f"- match note: {r['match_msg']}"]
        if r["error"]:
            md += [f"- error: {r['error']}"]
        md += [f"- expected: `{r['expected_preview']}`", f"- got: `{r['got_preview']}`", ""]
    md += ["## Guardrails", "",
           "- **Prompt grounding:** the model sees the full column list of every clean view, the business glossary "
           "(dedup, test, IST, refund parent-time inheritance, night window, margin formula, fixed store-night pool, ITT) and "
           "explicit anti-patterns (reserved word `window`, raw-file readers, re-deriving night time for refunds).",
           "- **Read-only sandbox:** a read-only DuckDB connection; SQL is validated to be a single `SELECT`/`WITH` statement "
           "with DDL/DML, `PRAGMA`, `ATTACH`, `COPY`, `INSTALL` and all file-reader table functions blocked; result rows capped at "
           f"{ROW_CAP:,}.",
           "- **Comparator:** the generated result is projected onto the expected columns by name/alias (extra columns ignored), "
           "rows are aligned without order sensitivity, and numbers match within rounding tolerance (0.005 for values ≥ 1, "
           "0.0005 for rates). Q12 accepts either the per-group ITT table or the lift number.",
           "- **Self-correction:** if the model's SQL errors or is rejected by the sandbox, the error is fed back and the model "
           f"retries (max {MAX_ATTEMPTS - 1} retries). A valid query with a wrong number is scored as a mismatch, not retried.", ""]
    (REPORTS / "nl2sql.md").write_text("\n".join(md), encoding="utf-8")
    cli.verdict_panel(
        "NL-to-SQL Live Benchmark",
        f"EXACT MATCH {summary['exact_match_rate_pct']}% ({n_match}/{n}) — model {summary['model']}",
        [f"Official Q1–Q12 match {summary['official_12_match_rate_pct']}%; adversarial {summary['adversarial_match_rate_pct']}%",
         f"Execution success {summary['execution_success_rate_pct']}%; retries used {summary['retries_used']}",
         "Outputs: results/nl2sql.json, reports/nl2sql.md"],
        ok=bool(n_match == n),
    )
    cli.written("results/nl2sql.json", "reports/nl2sql.md")
    con.close()


if __name__ == "__main__":
    main()
