"""Read-only DuckDB queries behind the dashboard's live filters.

Run tests: python -m pytest -q tests/test_project.py
All functions accept a read-only DuckDB connection and never write files.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

CITY_ORDER = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
HOUR_BAND_BOUNDS: dict[str, tuple[int, int]] = {
    "00-04": (0, 3),
    "04-06": (4, 5),
    "06-22": (6, 21),
    "22-24": (22, 23),
}


def _filter_sql(
    city: str,
    part: str | None,
    group: str,
    band: str | None = None,
) -> tuple[list[str], list[Any], str]:
    where = ["1=1"]
    params: list[Any] = []
    if city != "All":
        where.append("o.city = ?")
        params.append(city)
    if band is not None:
        if band not in HOUR_BAND_BOUNDS:
            raise ValueError(f"unknown hour band: {band}")
        lo, hi = HOUR_BAND_BOUNDS[band]
        where.append("o.hour_ist BETWEEN ? AND ?")
        params += [lo, hi]
    elif part == "night":
        where.append("o.is_night")
    elif part == "day":
        where.append("NOT o.is_night")
    join = ""
    if group != "All":
        join = "JOIN experiment_assignment e ON e.customer_id = o.customer_id"
        where.append("e.experiment_group = ?")
        params.append(group)
    return where, params, join


def _slice_has_night(part: str | None, band: str | None) -> bool:
    """Whether the active hour filter includes the 00:00-03:59 night window."""
    if band is not None:
        if band not in HOUR_BAND_BOUNDS:
            raise ValueError(f"unknown hour band: {band}")
        return band == "00-04"
    return part != "day"


def unit_economics_scope(
    con,
    city: str = "All",
    weeks: tuple[int, int] = (9, 16),
    part: str | None = None,
    band: str | None = None,
) -> dict[str, Any]:
    """Canonical fixed-pool scope and its allocation denominator for a filter slice.

    Fixed pool = scope night-enabled stores x scope nights x nightly store cost,
    applied only when the active band includes night orders (band is None with
    part night/all, or band == "00-04"). Day-only bands carry zero fixed pool.
    The per-order allocation denominator always ignores the experiment-group
    filter so arm-filtered views do not load the whole pool onto one arm.
    """
    stores = int(con.execute(
        "SELECT COUNT(*) FROM stores WHERE night_enabled AND (? = 'All' OR city = ?)",
        [city, city],
    ).fetchone()[0] or 0)
    nights = max(0, (int(weeks[1]) - int(weeks[0]) + 1) * 7)
    nsc = float(con.execute(
        "SELECT night_store_cost_per_store_per_night_inr FROM cost_sheet LIMIT 1"
    ).fetchone()[0])
    includes_night = _slice_has_night(part, band)
    pool = float(stores) * nights * nsc if includes_night else 0.0

    where, params, _join = _filter_sql(city, part, "All", band)
    where = [
        "o.status = 'DELIVERED'",
        "o.is_since_launch",
        "o.week_num BETWEEN ? AND ?",
        *where,
    ]
    params = [int(weeks[0]), int(weeks[1]), *params]
    denom = int(con.execute(
        f"SELECT COUNT(*) FROM orders_clean o WHERE {' AND '.join(where)}",
        params,
    ).fetchone()[0] or 0)
    return {
        "stores": stores,
        "nights": nights,
        "night_store_cost_per_store_per_night_inr": nsc,
        "includes_night": includes_night,
        "fixed_pool_scope": pool,
        "alloc_denominator_orders": denom,
        "fixed_cost_per_order": (pool / denom) if denom else 0.0,
    }


def filtered_unit_economics(
    con,
    city: str = "All",
    weeks: tuple[int, int] = (9, 16),
    part: str | None = None,
    group: str = "All",
    band: str | None = None,
) -> pd.DataFrame:
    """Live variable- and fully-loaded-margin economics for the active filters.

    Variable CM = net revenue - rider - packaging. Fully loaded CM additionally
    subtracts the slice's allocated fixed night-store pool, spread over delivered
    orders using the all-arms scope denominator from ``unit_economics_scope``.
    """
    where, params, join = _filter_sql(city, part, group, band)
    where = [
        "o.status IN ('DELIVERED', 'REFUNDED')",
        "o.is_since_launch",
        "o.week_num BETWEEN ? AND ?",
        *where,
    ]
    params = [weeks[0], weeks[1], *params]
    df = con.execute(f"""
        SELECT
          o.city,
          COUNT(*) FILTER (WHERE o.status = 'DELIVERED') AS delivered_orders,
          ROUND(SUM(CASE WHEN o.status IN ('DELIVERED', 'REFUNDED')
                         THEN cs.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee
                         ELSE 0 END), 2) AS net_revenue,
          ROUND(SUM(CASE WHEN o.status = 'DELIVERED' THEN r.rider_cost_per_order ELSE 0 END), 2) AS rider_cost,
          ROUND(SUM(CASE WHEN o.status = 'DELIVERED' THEN cs.packaging_cost_per_order ELSE 0 END), 2) AS packaging_cost
        FROM orders_clean o
        LEFT JOIN cost_rider_by_hour r ON r.hour = o.hour_ist
        CROSS JOIN (SELECT gross_margin_on_goods, packaging_cost_per_order FROM cost_sheet) cs
        {join}
        WHERE {' AND '.join(where)}
        GROUP BY 1
        ORDER BY 1
    """, params).df()
    scope = unit_economics_scope(con, city, weeks, part, band)
    if len(df):
        df["variable_cm"] = (df["net_revenue"] - df["rider_cost"] - df["packaging_cost"]).round(2)
        delivered = df["delivered_orders"].replace(0, pd.NA)
        df["variable_cm_per_order"] = (df["variable_cm"] / delivered).astype(float).round(2)
        df["net_revenue_per_order"] = (df["net_revenue"] / delivered).astype(float).round(2)
        df["fixed_pool_scope"] = scope["fixed_pool_scope"]
        alloc_per_order = scope["fixed_cost_per_order"] if scope["alloc_denominator_orders"] else 0.0
        df["fixed_cost_allocated"] = df["delivered_orders"].astype(float) * alloc_per_order
        df["fully_loaded_cm"] = (df["variable_cm"] - df["fixed_cost_allocated"]).round(2)
        df["fully_loaded_cm_per_order"] = (df["fully_loaded_cm"] / delivered).astype(float).round(2)
    else:
        for col in ("variable_cm", "variable_cm_per_order", "net_revenue_per_order",
                    "fixed_pool_scope", "fixed_cost_allocated", "fully_loaded_cm",
                    "fully_loaded_cm_per_order"):
            df[col] = pd.Series(dtype=float)
    return df


def weekly_metrics(
    con,
    city: str = "All",
    weeks: tuple[int, int] = (9, 16),
    part: str | None = None,
    group: str = "All",
    band: str | None = None,
) -> pd.DataFrame:
    """Weekly delivered orders, net GMV, and night share for the active filters."""
    where, params, join = _filter_sql(city, part, group, band)
    where = [
        "o.status IN ('DELIVERED', 'REFUNDED')",
        "o.is_since_launch",
        "o.week_num BETWEEN ? AND ?",
        *where,
    ]
    params = [weeks[0], weeks[1], *params]
    df = con.execute(f"""
        SELECT
          o.week_num,
          COUNT(*) FILTER (WHERE o.status = 'DELIVERED' AND o.is_night) AS night_orders,
          COUNT(*) FILTER (WHERE o.status = 'DELIVERED' AND NOT o.is_night) AS day_orders,
          COALESCE(SUM(CASE WHEN o.is_night THEN o.gmv ELSE 0 END), 0) AS night_net_gmv,
          COALESCE(SUM(CASE WHEN NOT o.is_night THEN o.gmv ELSE 0 END), 0) AS day_net_gmv
        FROM orders_clean o
        {join}
        WHERE {' AND '.join(where)}
        GROUP BY 1
        ORDER BY 1
    """, params).df()
    if len(df):
        total_orders = df["night_orders"] + df["day_orders"]
        df["night_share_pct"] = (100.0 * df["night_orders"] / total_orders.replace(0, pd.NA)).astype(float).round(2)
    return df


def filtered_kpis(
    con,
    city: str = "All",
    weeks: tuple[int, int] = (9, 16),
    part: str | None = None,
    group: str = "All",
    band: str | None = None,
) -> dict[str, Any]:
    """Headline live-filtered KPIs for the overview tab (DuckDB)."""
    where, params, join = _filter_sql(city, part, group, band)
    where = ["o.is_since_launch", "o.week_num BETWEEN ? AND ?", *where]
    params = [weeks[0], weeks[1], *params]
    row = con.execute(f"""
        SELECT
          COUNT(*) FILTER (WHERE o.status = 'DELIVERED') AS delivered_orders,
          ROUND(SUM(o.gmv) FILTER (WHERE o.status IN ('DELIVERED', 'REFUNDED')), 0) AS net_gmv,
          ROUND(100.0 * COUNT(*) FILTER (WHERE o.is_night AND o.status = 'DELIVERED')
                / NULLIF(COUNT(*) FILTER (WHERE o.status = 'DELIVERED'), 0), 2) AS night_share_pct,
          ROUND(100.0 * AVG(CASE WHEN o.status = 'DELIVERED' AND o.is_on_time THEN 1.0
                                 WHEN o.status = 'DELIVERED' THEN 0.0 END), 2) AS on_time_pct,
          ROUND(100.0 * -SUM(CASE WHEN o.status = 'REFUNDED' THEN o.gmv ELSE 0 END)
                / NULLIF(SUM(CASE WHEN o.status = 'DELIVERED' THEN o.gmv ELSE 0 END), 0), 2) AS refund_rate_pct,
          ROUND(AVG(CASE WHEN o.status = 'DELIVERED' THEN o.gmv END), 0) AS aov
        FROM orders_clean o
        {join}
        WHERE {' AND '.join(where)}
    """, params).fetchone()
    keys = ("delivered_orders", "net_gmv", "night_share_pct", "on_time_pct", "refund_rate_pct", "aov")
    return dict(zip(keys, row, strict=True))


def repeat_rate(
    con,
    city: str = "All",
    weeks: tuple[int, int] = (9, 16),
    part: str | None = None,
    group: str = "All",
    band: str | None = None,
    night_only: bool = False,
) -> dict[str, Any]:
    """Share of customers in the active slice with 2+ delivered orders.

    ``night_only=True`` restricts the denominator/count to night delivered
    orders (matching Q8 at default filters), while the default stays all orders.
    """
    where, params, join = _filter_sql(city, part, group, band)
    where = ["o.status = 'DELIVERED'", "o.is_since_launch", "o.week_num BETWEEN ? AND ?", *where]
    if night_only:
        where.append("o.is_night")
    params = [weeks[0], weeks[1], *params]
    row = con.execute(f"""
        WITH per_customer AS (
          SELECT o.customer_id, COUNT(*) AS orders
          FROM orders_clean o
          {join}
          WHERE {' AND '.join(where)}
          GROUP BY 1
        )
        SELECT COUNT(*) AS customers,
               COUNT(*) FILTER (WHERE orders >= 2) AS repeat_customers,
               ROUND(100.0 * COUNT(*) FILTER (WHERE orders >= 2) / NULLIF(COUNT(*), 0), 2) AS repeat_rate_pct
        FROM per_customer
    """, params).fetchone()
    return {"customers": int(row[0] or 0), "repeat_customers": int(row[1] or 0), "repeat_rate_pct": row[2]}


def city_daily_orders(
    con,
    city: str = "All",
    weeks: tuple[int, int] = (9, 16),
    part: str | None = None,
    group: str = "All",
    band: str | None = None,
) -> pd.DataFrame:
    """Daily delivered orders by city for the active sidebar filters."""
    where, params, join = _filter_sql(city, part, group, band)
    where = ["o.status = 'DELIVERED'", "o.is_since_launch", "o.week_num BETWEEN ? AND ?", *where]
    params = [weeks[0], weeks[1], *params]
    return con.execute(f"""
        SELECT o.city, CAST(o.effective_ts_ist AS DATE) AS date, COUNT(*) AS orders
        FROM orders_clean o
        {join}
        WHERE {' AND '.join(where)}
        GROUP BY 1, 2
        ORDER BY 2, 1
    """, params).df()


def city_weekly_novelty(con, city: str) -> pd.DataFrame:
    """Descriptive weekly night orders/user by experiment group for one city."""
    denom = con.execute("""
        SELECT e.experiment_group, COUNT(*) AS assigned_users
        FROM experiment_assignment e
        JOIN customers c ON c.customer_id = e.customer_id
        WHERE c.city = ?
        GROUP BY 1
    """, [city]).df()
    assigned = denom.set_index("experiment_group")["assigned_users"].to_dict()
    rows = con.execute("""
        SELECT o.week_num AS week,
               COUNT(*) FILTER (WHERE e.experiment_group = 'free_delivery') AS orders_treat,
               COUNT(*) FILTER (WHERE e.experiment_group = 'control') AS orders_control
        FROM orders_clean o
        JOIN experiment_assignment e ON e.customer_id = o.customer_id
        JOIN customers c ON c.customer_id = o.customer_id
        WHERE o.status = 'DELIVERED' AND o.is_night AND o.is_since_launch
          AND c.city = ?
        GROUP BY 1
        ORDER BY 1
    """, [city]).df()
    weeks = pd.DataFrame({"week": list(range(9, 17))})
    out = weeks.merge(rows, on="week", how="left").fillna({"orders_treat": 0, "orders_control": 0})
    treat_users = max(1, int(assigned.get("free_delivery", 0)))
    control_users = max(1, int(assigned.get("control", 0)))
    out["orders_per_user_treat"] = (out["orders_treat"] / treat_users).round(4)
    out["orders_per_user_control"] = (out["orders_control"] / control_users).round(4)
    out["lift_pct"] = (
        100.0 * (out["orders_per_user_treat"] / out["orders_per_user_control"].replace(0, pd.NA) - 1.0)
    ).astype(float).round(2)
    out["orders_treat"] = out["orders_treat"].astype(int)
    out["orders_control"] = out["orders_control"].astype(int)
    return out
