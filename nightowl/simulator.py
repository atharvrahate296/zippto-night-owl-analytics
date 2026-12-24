"""Pure CFO footprint/pricing simulator math for the dashboard and tests.

Run tests: python -m pytest -q tests/test_simulator.py
Reads results/economics.json only through values passed in; writes nothing.
"""
from __future__ import annotations

from typing import Mapping

CITY_ORDER = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
STORES_PER_CITY = 4

PRESETS: dict[str, dict[str, int]] = {
    "Status Quo (16)": {"Bengaluru": 4, "Mumbai": 4, "Gurugram": 4, "Hyderabad": 4},
    "Halve Footprint (8)": {"Bengaluru": 2, "Mumbai": 2, "Gurugram": 2, "Hyderabad": 2},
    "Exit Gurugram & Hyderabad (8)": {"Bengaluru": 4, "Mumbai": 4, "Gurugram": 0, "Hyderabad": 0},
}


def city_variable_cm_per_order(
    base_variable_cm: float,
    current_aov: float,
    current_fee: float,
    target_aov: float,
    target_fee: float,
    discount_pct: float,
    refund_pct: float,
    goods_margin: float = 0.22,
) -> float:
    """Re-price variable CM/order for a target AOV and delivery fee."""
    disc = discount_pct / 100.0
    refund = refund_pct / 100.0
    goods_delta = goods_margin * (1.0 - disc) * (1.0 - refund) * (target_aov - current_aov)
    return float(base_variable_cm + goods_delta + (target_fee - current_fee))


def simulate_footprint(
    econ: dict,
    active_stores: Mapping[str, int],
    target_aov: float = 475.0,
    delivery_fee: float = 11.58,
    retention_pct: float = 100.0,
) -> dict:
    """Project night contribution margin under footprint/pricing levers.

    Fixed cost = active stores x 56 nights x Rs 2,300. Reducing a city's stores below
    4 retains ``retention_pct`` of its night demand; exiting (0 stores) keeps none.
    """
    city_rows = {r["city"]: r for r in econ["by_city_night"]}
    be_rows = {r["city"]: r for r in econ["breakeven_by_city"]}
    spine = econ["store_night_spine"]
    nights = int(spine["nights"])
    cost_per_store_night = float(spine["store_night_cost_total"]) / int(spine["spine_rows"])
    retention = max(0.0, min(100.0, float(retention_pct))) / 100.0

    baseline_cm = float(econ["waterfall"]["night"]["contribution_margin"])
    baseline_orders = int(econ["waterfall"]["night"]["delivered_orders"])
    baseline_fixed = float(spine["store_night_cost_total"])
    baseline_cm_order = float(econ["waterfall"]["night"]["cm_per_order"])

    cities: list[dict] = []
    total_orders = 0.0
    total_cm = 0.0
    total_fixed = 0.0
    for city in CITY_ORDER:
        c = city_rows[city]
        b = be_rows[city]
        stores = max(0, min(STORES_PER_CITY, int(active_stores.get(city, STORES_PER_CITY))))
        base_orders = float(c["night_delivered_orders"])
        if stores == 0:
            orders = 0.0
        elif stores < STORES_PER_CITY:
            orders = base_orders * retention
        else:
            orders = base_orders
        fixed = stores * nights * cost_per_store_night
        var_cm = city_variable_cm_per_order(
            base_variable_cm=float(b["variable_cm_per_order"]),
            current_aov=float(b["current_aov"]),
            current_fee=float(b["current_delivery_fee_per_order"]),
            target_aov=float(target_aov),
            target_fee=float(delivery_fee),
            discount_pct=float(b["discount_rate_pct"]),
            refund_pct=float(b["net_refund_rate_pct"]),
        )
        cm = orders * var_cm - fixed
        total_orders += orders
        total_cm += cm
        total_fixed += fixed
        store_nights = stores * nights
        cities.append({
            "city": city,
            "stores": stores,
            "retained_orders": round(orders, 2),
            "variable_cm_per_order": round(var_cm, 2),
            "fixed_cost": round(fixed, 2),
            "contribution_margin": round(cm, 2),
            "orders_per_store_night": round(orders / store_nights, 2) if store_nights else 0.0,
        })

    projected_cm_order = total_cm / total_orders if total_orders > 0 else 0.0
    return {
        "active_stores": int(sum(c["stores"] for c in cities)),
        "target_aov": float(target_aov),
        "delivery_fee": float(delivery_fee),
        "retention_pct": float(retention_pct),
        "baseline_cm": round(baseline_cm, 2),
        "baseline_cm_per_order": round(baseline_cm_order, 2),
        "baseline_orders": baseline_orders,
        "projected_cm": round(total_cm, 2),
        "projected_cm_per_order": round(projected_cm_order, 2),
        "projected_orders": round(total_orders, 2),
        "projected_fixed_cost": round(total_fixed, 2),
        "fixed_cost_saved": round(baseline_fixed - total_fixed, 2),
        "delta_vs_baseline": round(total_cm - baseline_cm, 2),
        "profitable": total_cm >= 0,
        "status": "PROFITABLE" if total_cm >= 0 else "LOSS-MAKING",
        "by_city": cities,
    }
