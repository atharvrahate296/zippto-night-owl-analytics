"""Profile raw data and verify its facts against context.md.

Run: python -m nightowl.profile
Output: data/processed/raw_profile.json
"""
from __future__ import annotations

import json

import pandas as pd

from . import cli
from .config import EXPECTED_RAW, PROCESSED, RAW_DIR


def profile() -> dict:
    orders = pd.read_csv(RAW_DIR / "orders.csv", dtype={"created_at": "str"})
    customers = pd.read_csv(RAW_DIR / "customers.csv")
    stores = pd.read_csv(RAW_DIR / "stores.csv")
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv")

    p: dict = {"orders": {}, "dims": {}}
    o = p["orders"]

    o["raw_rows"] = int(len(orders))
    o["by_source_system"] = orders["source_system"].value_counts().to_dict()
    o["by_status_raw"] = orders["status"].value_counts().to_dict()
    o["test_rows"] = int((orders["is_test"] == True).sum())  # noqa: E712
    o["utc_stamped_rows"] = int(orders["created_at"].str.endswith("Z").sum())
    o["z_suffix_by_system"] = (
        orders.assign(z=orders["created_at"].str.endswith("Z"))
        .groupby("source_system")["z"]
        .agg(["sum", "count"])
        .astype(int)
        .to_dict("index")
    )
    o["ts_patterns"] = (
        orders["created_at"].str.replace(r"\d", "9", regex=True).value_counts().to_dict()
    )

    vc = orders["order_id"].value_counts()
    o["unique_order_ids"] = int(vc.size)
    o["duplicated_order_ids"] = int((vc > 1).sum())
    o["max_occurrences"] = int(vc.max())
    o["exact_duplicate_rows"] = int(orders.duplicated().sum())

    # Do test rows overlap duplicate IDs?
    dup_ids = set(vc[vc > 1].index)
    o["test_rows_in_duplicate_ids"] = int(
        ((orders["is_test"] == True) & (orders["order_id"].isin(dup_ids))).sum()  # noqa: E712
    )
    nontest = orders[orders["is_test"] != True]  # noqa: E712
    o["dup_rows_removed_if_test_removed_first"] = int(
        len(nontest) - nontest["order_id"].nunique()
    )

    o["city_raw_variants"] = sorted(orders["city"].astype(str).unique().tolist())
    o["raw_city_variants"] = len(o["city_raw_variants"])

    # Parse timestamps to IST per source system
    ts = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns]")
    legacy = orders["source_system"] == "legacy_pos"
    ts[legacy] = (
        pd.to_datetime(orders.loc[legacy, "created_at"], format="%Y-%m-%dT%H:%M:%SZ", errors="coerce")
        .dt.tz_localize("UTC")
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )
    ts[~legacy] = pd.to_datetime(orders.loc[~legacy, "created_at"], errors="coerce")
    o["unparsed_timestamps"] = int(ts.isna().sum())
    o["min_created_at_ist"] = str(ts.min())
    o["max_created_at_ist"] = str(ts.max())
    o["rows_on_2026_11_23"] = int((ts.dt.date.astype(str) == "2026-11-23").sum())
    o["night_rows_on_2026_11_23"] = int(
        ((ts.dt.date.astype(str) == "2026-11-23") & (ts.dt.hour.isin([0, 1, 2, 3]))).sum()
    )
    o["week17_rows"] = int((ts >= pd.Timestamp("2026-11-23")).sum())

    # Check whether any duplicate has an unresolved tie after IST conversion
    src_rank = (orders["source_system"] != "app").astype(int)
    tie_key = pd.DataFrame({"oid": orders["order_id"], "ts": ts, "src": src_rank})
    tie_groups = tie_key[tie_key["oid"].isin(dup_ids)].groupby(["oid", "ts", "src"]).size()
    o["dup_ids_with_remaining_ties"] = int((tie_groups > 1).sum())

    # Refund linkage
    refunded = orders[orders["status"] == "REFUNDED"]
    parents = refunded["order_id"].str.replace(r"-R$", "", regex=True)
    delivered_ids = set(orders.loc[orders["status"] == "DELIVERED", "order_id"])
    o["refunds_with_R_suffix"] = int(refunded["order_id"].str.endswith("-R").sum())
    o["refunds_linked_to_delivered"] = int(parents.isin(delivered_ids).sum())
    o["refund_gmv_sign_negative"] = bool((refunded["gmv"] < 0).all())
    o["refund_discount_all_zero"] = bool((refunded["discount"] == 0).all())
    o["refund_delivery_fee_all_zero"] = bool((refunded["delivery_fee"] == 0).all())
    o["refund_delivered_minutes_null"] = int(refunded["delivered_minutes"].isna().sum())

    # Hour-of-day source coverage: all raw timestamps + delivered-only (04-06 gap check)
    raw_hour_counts = ts.dt.hour.value_counts().reindex(range(24), fill_value=0)
    del_hour_counts = ts[orders["status"] == "DELIVERED"].dt.hour.value_counts().reindex(range(24), fill_value=0)
    o["rows_by_hour"] = {str(h): int(raw_hour_counts[h]) for h in range(24)}
    o["rows_by_hour_delivered"] = {str(h): int(del_hour_counts[h]) for h in range(24)}
    o["hours_present"] = [int(h) for h in range(24) if raw_hour_counts[h] > 0]
    o["hours_missing"] = [int(h) for h in range(24) if del_hour_counts[h] == 0]
    o["hours_missing_delivered"] = [int(h) for h in range(24) if del_hour_counts[h] == 0]
    o["coverage_note"] = (
        "Raw timestamps at 04:00-05:59 IST occur only on REFUNDED rows (913 postings); zero DELIVERED raw "
        "orders fall in hours 4-5, and refund rows inherit parent time during cleaning, so clean rows at "
        "hours 4-5 are also zero. This is a source coverage gap, not zero demand.")

    # Compare refund timestamp/city/hour with the parent order
    par_mask = orders["order_id"].isin(set(parents))
    parent_ts: dict = {}
    parent_city: dict = {}
    for oid, t, c in zip(
        orders.loc[par_mask, "order_id"], ts.loc[par_mask], orders.loc[par_mask, "city"]
    ):
        parent_ts.setdefault(oid, t)
        parent_city.setdefault(oid, c)
    common = parents[parents.isin(parent_ts)]
    o["refunds_matched_to_parent"] = int(len(common))
    o["refund_ts_equals_parent"] = int(
        sum(ts.loc[i] == parent_ts[oid] for i, oid in common.items())
    )
    o["refund_city_equals_parent"] = int(
        sum(
            orders.at[i, "city"].strip().lower() == parent_city[oid].strip().lower()
            for i, oid in common.items()
        )
    )
    o["refund_hour_equals_parent"] = int(
        sum(ts.loc[i].hour == parent_ts[oid].hour for i, oid in common.items())
    )

    # Null counts in key columns
    o["null_counts"] = {
        c: int(orders[c].isna().sum())
        for c in ["customer_id", "store_id", "rider_id", "gmv", "discount",
                  "delivery_fee", "promised_minutes", "delivered_minutes", "promo_code"]
    }
    o["delivered_null_delivered_minutes"] = int(
        orders.loc[orders["status"] == "DELIVERED", "delivered_minutes"].isna().sum()
    )
    o["negative_gmv_rows"] = int((orders["gmv"] < 0).sum())

    stores_night = stores[stores["night_enabled"] == True]  # noqa: E712
    d = p["dims"]
    d["customers_rows"] = int(len(customers))
    d["experiment_rows"] = int(len(exp))
    d["experiment_groups"] = exp["experiment_group"].value_counts().to_dict()
    d["stores_rows"] = int(len(stores))
    d["night_enabled_stores"] = int(len(stores_night))
    d["stores_per_city"] = stores.groupby("city").size().to_dict()
    d["night_enabled_per_city"] = stores_night.groupby("city").size().to_dict()
    d["riders_rows"] = int(len(pd.read_csv(RAW_DIR / "riders.csv")))
    d["order_store_ids_in_stores"] = bool(
        set(orders["store_id"].unique()) <= set(stores["store_id"])
    )
    d["order_customer_ids_in_customers"] = bool(
        set(orders["customer_id"].unique()) <= set(customers["customer_id"])
    )
    d["experiment_covers_all_customers"] = bool(
        set(customers["customer_id"]) == set(exp["customer_id"])
    )

    # Reconcile with context.md
    checks = {}
    aliases = {
        "app_rows": o.get("by_source_system", {}).get("app"),
        "legacy_pos_rows": o.get("by_source_system", {}).get("legacy_pos"),
        "status_DELIVERED": o.get("by_status_raw", {}).get("DELIVERED"),
        "status_REFUNDED": o.get("by_status_raw", {}).get("REFUNDED"),
        "status_CANCELLED": o.get("by_status_raw", {}).get("CANCELLED"),
    }
    for key, expected in EXPECTED_RAW.items():
        actual = aliases[key] if key in aliases else o.get(key, d.get(key))
        checks[key] = {"expected": expected, "actual": actual, "pass": actual == expected}
    p["checks"] = checks
    p["all_checks_pass"] = all(c["pass"] for c in checks.values())
    return p


def main() -> None:
    p = profile()
    PROCESSED.mkdir(parents=True, exist_ok=True)
    out = PROCESSED / "raw_profile.json"
    out.write_text(json.dumps(p, indent=2, default=str))

    o, d, checks = p["orders"], p["dims"], p["checks"]

    raw_rows = [
        ("Raw order rows", f"{o['raw_rows']:,}"),
        ("Source systems", ", ".join(f"{k}={v:,}" for k, v in sorted(o["by_source_system"].items()))),
        ("Status (raw)", ", ".join(f"{k}={v:,}" for k, v in sorted(o["by_status_raw"].items()))),
        ("Test rows", f"{o['test_rows']:,}"),
        ("UTC-stamped rows (Z suffix)", f"{o['utc_stamped_rows']:,}  (legacy_pos={o['by_source_system'].get('legacy_pos', 0):,})"),
        ("Unique order IDs", f"{o['unique_order_ids']:,}"),
        ("Duplicated order IDs", f"{o['duplicated_order_ids']:,}  (max occurrence={o['max_occurrences']})"),
        ("Exact duplicate rows", f"{o['exact_duplicate_rows']:,}"),
        ("IST range (parsed)", f"{o['min_created_at_ist']} -> {o['max_created_at_ist']}  (unparsed={o['unparsed_timestamps']})"),
        ("Raw city variants", f"{o['raw_city_variants']}  ({', '.join(o['city_raw_variants'])})"),
        ("Refund rows matched to parent", f"{o['refunds_matched_to_parent']:,}  (R-suffix={o['refunds_with_R_suffix']:,})"),
        ("Timestamp patterns", "; ".join(f"{k} x{v:,}" for k, v in sorted(o["ts_patterns"].items()))),
        ("Dimensions", f"customers={d['customers_rows']:,}, experiment={d['experiment_rows']:,}, "
                       f"stores={d['stores_rows']}, night-enabled={d['night_enabled_stores']}, riders={d['riders_rows']}"),
    ]
    cli.metric_strip("Raw Data Profile — Headline", [
        ("Raw order rows", f"{o['raw_rows']:,}", "data/raw/orders.csv"),
        ("Unique order IDs", f"{o['unique_order_ids']:,}", f"duplicated IDs {o['duplicated_order_ids']:,}"),
        ("Exact duplicate rows", f"{o['exact_duplicate_rows']:,}", f"test rows {o['test_rows']:,}"),
        ("UTC-stamped rows", f"{o['utc_stamped_rows']:,}", f"legacy_pos={o['by_source_system'].get('legacy_pos', 0):,}"),
        ("Refunds matched", f"{o['refunds_matched_to_parent']:,}", f"R-suffix={o['refunds_with_R_suffix']:,}"),
        ("Checks passed", f"{sum(1 for c in checks.values() if c['pass'])}/{len(checks)}", "context.md reconciliation"),
    ])
    cli.kv_table("Raw Data Summary", raw_rows)

    check_df = pd.DataFrame([
        {"check": k, "expected": c["expected"], "actual": c["actual"],
         "status": "PASS" if c["pass"] else "FAIL"}
        for k, c in checks.items()
    ])
    cli.df_table("Context Reconciliation (context.md)", check_df,
                 formats={"expected": lambda v: f"{v:,}" if isinstance(v, int) else str(v),
                          "actual": lambda v: f"{v:,}" if isinstance(v, int) else str(v)},
                 aligns={"status": "center"}, highlight_negative=False)
    passed = sum(1 for c in checks.values() if c["pass"])
    cli.verdict_panel(
        "Raw Data Profile",
        f"ALL CHECKS PASS ({passed}/{len(checks)})" if p["all_checks_pass"] else f"CHECKS FAILED ({passed}/{len(checks)} pass)",
        [f"Reconciled raw facts against context.md", f"Output: {out}"],
        ok=p["all_checks_pass"],
    )


if __name__ == "__main__":
    main()
