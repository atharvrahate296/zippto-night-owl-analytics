"""nightowl/profile.py — raw-data profiler: verifies every data fact documented in context.md.

Run:    .venv\\Scripts\\python.exe -m nightowl.profile
Writes: data/processed/raw_profile.json  and prints a readable summary.
"""
from __future__ import annotations

import json

import pandas as pd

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

    # dedup-order sensitivity: do test rows overlap duplicate ids?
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

    # timestamp parse & range (per system, converted to naive IST)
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

    # dedup tie-determinism: after IST conversion, any duplicate id with >1 row
    # sharing identical (created_at_ist, source_system)?
    src_rank = (orders["source_system"] != "app").astype(int)  # app=0, legacy=1
    tie_key = pd.DataFrame({"oid": orders["order_id"], "ts": ts, "src": src_rank})
    tie_groups = tie_key[tie_key["oid"].isin(dup_ids)].groupby(["oid", "ts", "src"]).size()
    o["dup_ids_with_remaining_ties"] = int((tie_groups > 1).sum())

    # refunds linkage
    refunded = orders[orders["status"] == "REFUNDED"]
    parents = refunded["order_id"].str.replace(r"-R$", "", regex=True)
    delivered_ids = set(orders.loc[orders["status"] == "DELIVERED", "order_id"])
    o["refunds_with_R_suffix"] = int(refunded["order_id"].str.endswith("-R").sum())
    o["refunds_linked_to_delivered"] = int(parents.isin(delivered_ids).sum())
    o["refund_gmv_sign_negative"] = bool((refunded["gmv"] < 0).all())
    o["refund_discount_all_zero"] = bool((refunded["discount"] == 0).all())
    o["refund_delivery_fee_all_zero"] = bool((refunded["delivery_fee"] == 0).all())
    o["refund_delivered_minutes_null"] = int(refunded["delivered_minutes"].isna().sum())

    # refund vs parent alignment (attribution: refund row's own ts/city/hour vs parent)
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

    # nulls in key columns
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

    # expected-value reconciliation against context.md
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
    print("=== RAW DATA PROFILE ===")
    print(f"rows={o['raw_rows']:,}  source={o['by_source_system']}")
    print(f"status={o['by_status_raw']}  test={o['test_rows']}")
    print(f"UTC-stamped={o['utc_stamped_rows']:,}  z_by_system={o['z_suffix_by_system']}")
    print(f"unique_order_ids={o['unique_order_ids']:,}  dup_ids={o['duplicated_order_ids']:,}  "
          f"exact_dupes={o['exact_duplicate_rows']:,}  max_occ={o['max_occurrences']}")
    print(f"test_in_dup_ids={o['test_rows_in_duplicate_ids']}  "
          f"dup_removed_if_test_first={o['dup_rows_removed_if_test_removed_first']}  "
          f"dup_ids_with_ties_after_ist={o['dup_ids_with_remaining_ties']}")
    print(f"ts_patterns={o['ts_patterns']}")
    print(f"range IST: {o['min_created_at_ist']} -> {o['max_created_at_ist']}  "
          f"unparsed={o['unparsed_timestamps']}  11-23 rows={o['rows_on_2026_11_23']} "
          f"(night={o['night_rows_on_2026_11_23']}, week17={o['week17_rows']})")
    print(f"cities({o['raw_city_variants']})={o['city_raw_variants']}")
    print(f"refunds: R_suffix={o['refunds_with_R_suffix']} linked={o['refunds_linked_to_delivered']} "
          f"neg_gmv={o['refund_gmv_sign_negative']} matched={o['refunds_matched_to_parent']}")
    print(f"refund_vs_parent: same_ts={o['refund_ts_equals_parent']} "
          f"same_city={o['refund_city_equals_parent']} same_hour={o['refund_hour_equals_parent']}")
    print(f"nulls={o['null_counts']} delivered_null_minutes={o['delivered_null_delivered_minutes']}")
    print(f"dims={d}")
    print("--- context.md reconciliation ---")
    for k, c in checks.items():
        mark = "PASS" if c["pass"] else "FAIL"
        print(f"[{mark}] {k}: expected={c['expected']} actual={c['actual']}")
    print(f"ALL CHECKS PASS: {p['all_checks_pass']}")
    print(f"written -> {out}")


if __name__ == "__main__":
    main()
