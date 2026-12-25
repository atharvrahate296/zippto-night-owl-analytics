"""Clean raw orders in pandas and DuckDB, assert parity, write the canonical warehouse.

Run: python -m nightowl.clean
Outputs: data/processed/zippto.duckdb, orders_clean.parquet, cleaning_audit.json
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd

from . import cli
from .config import (
    AUDIT_JSON,
    EXPECTED_RAW,
    LAUNCH_TS,
    NIGHT_HOURS,
    ORDERS_PARQUET,
    PROCESSED,
    RAW_DIR,
    ROOT,
    SQL_DIR,
    WEEK1_START,
    connect,
)

CITY_MAP = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}

FINAL_COLS = [
    "order_id", "customer_id", "store_id", "rider_id", "city",
    "created_at_raw", "created_at_ist", "effective_ts_ist", "source_system", "status",
    "gmv", "discount", "delivery_fee", "promo_code", "promised_minutes",
    "delivered_minutes", "is_test", "parent_order_id",
    "hour_ist", "is_night", "is_since_launch", "week_num", "is_on_time",
]


def load_raw() -> pd.DataFrame:
    return pd.read_csv(
        RAW_DIR / "orders.csv",
        dtype={"created_at": "str", "promo_code": "str", "city": "str", "order_id": "str"},
    )


def parse_ist(df: pd.DataFrame) -> pd.Series:
    """Parse created_at to naive IST (legacy_pos is UTC, app is already IST)."""
    legacy = df["source_system"] == "legacy_pos"
    ts = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
    ts[legacy] = (
        pd.to_datetime(df.loc[legacy, "created_at"], format="%Y-%m-%dT%H:%M:%SZ", utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )
    ts[~legacy] = pd.to_datetime(df.loc[~legacy, "created_at"], format="%Y-%m-%d %H:%M:%S")
    if ts.isna().any():
        raise ValueError(f"{int(ts.isna().sum())} timestamps failed to parse")
    return ts


def canonical_city(s: pd.Series) -> pd.Series:
    out = s.str.strip().str.lower().map(CITY_MAP)
    if out.isna().any():
        raise ValueError(f"unmapped city variants: {sorted(s[out.isna()].unique())}")
    return out


def clean_python(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    audit: dict = {}
    df = raw.copy()

    # Raw-data facts
    audit["raw_rows"] = int(len(df))
    audit["raw_by_source_system"] = {k: int(v) for k, v in df["source_system"].value_counts().items()}
    audit["raw_by_status"] = {k: int(v) for k, v in df["status"].value_counts().items()}
    audit["utc_stamped_rows"] = int(df["created_at"].str.endswith("Z").sum())  # Q11
    audit["raw_city_variants"] = int(df["city"].nunique())
    raw_vc = df["order_id"].value_counts()
    audit["unique_order_ids_raw"] = int(raw_vc.size)
    audit["duplicated_order_ids_raw"] = int((raw_vc > 1).sum())
    df["_raw_exact_dup"] = df.duplicated(keep="first")          # byte-identical extra rows
    audit["exact_duplicate_rows_raw"] = int(df["_raw_exact_dup"].sum())
    n_test_raw = int(df["is_test"].sum())
    audit["test_rows_in_raw"] = n_test_raw

    # Parse timestamps to naive IST
    df["created_at_ist"] = parse_ist(df)

    # Canonicalise city names
    df["city_canon"] = canonical_city(df["city"])

    # Deduplicate: latest IST wins; ties prefer app over legacy_pos
    df["_src_rank"] = (df["source_system"] != "app").astype(int)
    df = df.sort_values(
        ["order_id", "created_at_ist", "_src_rank"],
        ascending=[True, False, True],
        kind="mergesort",
    )
    dup_mask = df.duplicated(subset=["order_id"], keep="first")
    removed_dups = df[dup_mask]
    audit["duplicate_rows_removed"] = int(dup_mask.sum())  # Q10
    audit["duplicate_rows_exact_raw"] = int(removed_dups["_raw_exact_dup"].sum())
    audit["duplicate_rows_dirty"] = int(dup_mask.sum() - removed_dups["_raw_exact_dup"].sum())
    audit["test_rows_removed_as_duplicate"] = int(removed_dups["is_test"].sum())
    kept = df[~dup_mask].copy()
    audit["rows_after_dedup"] = int(len(kept))

    # Link refunds to parent; refunds inherit the parent's time
    kept["parent_order_id"] = np.where(
        kept["status"] == "REFUNDED",
        kept["order_id"].str.replace(r"-R$", "", regex=True),
        None,
    )
    ts_by_order = kept.set_index("order_id")["created_at_ist"]
    parent_ts = kept["parent_order_id"].map(ts_by_order)
    audit["refund_rows_after_dedup"] = int((kept["status"] == "REFUNDED").sum())
    audit["refund_parents_missing_after_dedup"] = int(
        ((kept["status"] == "REFUNDED") & parent_ts.isna()).sum()
    )
    kept["effective_ts_ist"] = parent_ts.fillna(kept["created_at_ist"])

    # Drop test orders
    n_test_after_dedup = int(kept["is_test"].sum())
    kept = kept[~kept["is_test"]].copy()
    audit["test_rows_filtered_after_dedup"] = n_test_after_dedup
    audit["test_rows_removed_total"] = n_test_raw
    audit["rows_after_cleaning"] = int(len(kept))

    # Derived columns use effective (parent) time
    eff = kept["effective_ts_ist"]
    kept["hour_ist"] = eff.dt.hour.astype("int16")
    kept["is_night"] = eff.dt.hour.isin(list(NIGHT_HOURS))
    kept["is_since_launch"] = eff >= pd.Timestamp(LAUNCH_TS)
    kept["week_num"] = (((eff.dt.normalize() - pd.Timestamp(WEEK1_START)).dt.days // 7) + 1).astype("int16")

    both = kept["delivered_minutes"].notna() & kept["promised_minutes"].notna()
    on_time = pd.Series(pd.NA, index=kept.index, dtype="boolean")
    on_time.loc[both] = (
        kept.loc[both, "delivered_minutes"] <= kept.loc[both, "promised_minutes"]
    )
    kept["is_on_time"] = on_time

    kept = kept.drop(columns=["city"]).rename(
        columns={"created_at": "created_at_raw", "city_canon": "city"}
    )
    final = kept[FINAL_COLS].reset_index(drop=True).copy()
    # Nullable text as object + None so DuckDB writes SQL NULL
    final["promo_code"] = final["promo_code"].astype(object).where(final["promo_code"].notna(), None)
    final["parent_order_id"] = final["parent_order_id"].astype(object)

    # Summary facts
    audit["clean_by_status"] = {k: int(v) for k, v in final["status"].value_counts().items()}
    audit["clean_by_source_system"] = {k: int(v) for k, v in final["source_system"].value_counts().items()}
    audit["clean_city_variants"] = sorted(final["city"].unique().tolist())
    audit["clean_source_utc_rows"] = int(final["created_at_raw"].str.endswith("Z").sum())
    audit["delivered_orders_clean"] = int((final["status"] == "DELIVERED").sum())
    audit["night_delivered_since_launch"] = int(
        ((final["status"] == "DELIVERED") & final["is_night"] & final["is_since_launch"]).sum()
    )
    audit["week_num_range"] = [int(final["week_num"].min()), int(final["week_num"].max())]
    audit["effective_ts_range"] = [str(final["effective_ts_ist"].min()), str(final["effective_ts_ist"].max())]
    night_dates = final.loc[
        (final["status"] == "DELIVERED") & final["is_night"] & final["is_since_launch"], "effective_ts_ist"
    ].dt.date.nunique()
    audit["night_delivered_distinct_dates_since_launch"] = int(night_dates)
    audit["refund_rows_clean"] = int((final["status"] == "REFUNDED").sum())
    audit["cancelled_rows_clean"] = int((final["status"] == "CANCELLED").sum())
    audit["refund_parents_missing_clean"] = int(
        ((final["status"] == "REFUNDED") & final["parent_order_id"].isna()).sum()
    )
    audit["missing_customers_after_clean"] = int(
        (~final["customer_id"].isin(pd.read_csv(RAW_DIR / "customers.csv")["customer_id"])).sum()
    )
    audit["clean_by_week"] = {int(k): int(v) for k, v in final["week_num"].value_counts().sort_index().items()}
    return final, audit


def run_sql_engine(con) -> None:
    os.chdir(ROOT)  # SQL uses repo-relative data/raw/orders.csv
    con.execute((SQL_DIR / "clean_orders.sql").read_text())


def check_parity(con) -> dict:
    cols_py = [r[0] for r in con.execute("DESCRIBE orders_clean_py").fetchall()]
    cols_sql = [r[0] for r in con.execute("DESCRIBE orders_clean_sql").fetchall()]
    n_py = con.execute("SELECT COUNT(*) FROM orders_clean_py").fetchone()[0]
    n_sql = con.execute("SELECT COUNT(*) FROM orders_clean_sql").fetchone()[0]

    col_mismatches: dict[str, int] = {}
    for c in cols_py:
        q = f"""
            SELECT COUNT(*) FROM orders_clean_py a
            FULL OUTER JOIN orders_clean_sql b USING (order_id)
            WHERE a.order_id IS NULL OR b.order_id IS NULL
               OR a.{c} IS DISTINCT FROM b.{c}
        """
        col_mismatches[c] = int(con.execute(q).fetchone()[0])
    ok = (
        cols_py == cols_sql
        and n_py == n_sql
        and all(v == 0 for v in col_mismatches.values())
    )
    return {
        "ok": bool(ok),
        "n_rows_py": int(n_py),
        "n_rows_sql": int(n_sql),
        "columns_identical": cols_py == cols_sql,
        "col_mismatches": {k: v for k, v in col_mismatches.items() if v},
    }


def create_dim_views(con) -> None:
    ds = RAW_DIR.as_posix()
    specs = {
        "stores": f"columns={{'store_id':'VARCHAR','city':'VARCHAR','night_enabled':'BOOLEAN'}}",
        "customers": f"columns={{'customer_id':'VARCHAR','city':'VARCHAR','signup_date':'DATE'}}",
        "experiment_assignment": f"columns={{'customer_id':'VARCHAR','experiment_group':'VARCHAR','assigned_at':'DATE'}}",
        "riders": f"columns={{'rider_id':'VARCHAR','city':'VARCHAR'}}",
        "cost_rider_by_hour": f"columns={{'hour':'INTEGER','rider_cost_per_order':'DOUBLE'}}",
    }
    for name, cols in specs.items():
        con.execute(
            f"CREATE OR REPLACE VIEW {name} AS "
            f"SELECT * FROM read_csv('{ds}/{name}.csv', header=true, {cols})"
        )
    con.execute(
        f"CREATE OR REPLACE VIEW cost_sheet AS "
        f"SELECT * FROM read_json_auto('{ds}/cost_sheet.json')"
    )


def main() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    raw = load_raw()
    final, audit = clean_python(raw)

    con = connect()
    con.register("final_df", final)
    con.execute("CREATE OR REPLACE TABLE orders_clean_py AS SELECT * FROM final_df")
    run_sql_engine(con)

    parity = check_parity(con)
    audit["parity"] = parity

    # Reconcile against facts documented in context.md
    checks = {
        "raw_rows": (EXPECTED_RAW["raw_rows"], audit["raw_rows"]),
        "utc_stamped_rows (Q11)": (EXPECTED_RAW["utc_stamped_rows"], audit["utc_stamped_rows"]),
        "test_rows_raw": (EXPECTED_RAW["test_rows"], audit["test_rows_in_raw"]),
        "unique_order_ids_raw": (EXPECTED_RAW["unique_order_ids"], audit["unique_order_ids_raw"]),
        "duplicated_order_ids_raw": (EXPECTED_RAW["duplicated_order_ids"], audit["duplicated_order_ids_raw"]),
        "duplicate_rows_removed (Q10)": (EXPECTED_RAW["duplicated_order_ids"], audit["duplicate_rows_removed"]),
        "exact_duplicate_rows_raw": (EXPECTED_RAW["exact_duplicate_rows"], audit["exact_duplicate_rows_raw"]),
        "raw_city_variants": (EXPECTED_RAW["raw_city_variants"], audit["raw_city_variants"]),
        "legacy_pos_raw": (EXPECTED_RAW["legacy_pos_rows"], audit["raw_by_source_system"].get("legacy_pos", 0)),
        "app_raw": (EXPECTED_RAW["app_rows"], audit["raw_by_source_system"].get("app", 0)),
        "DELIVERED_raw": (EXPECTED_RAW["status_DELIVERED"], audit["raw_by_status"].get("DELIVERED", 0)),
        "REFUNDED_raw": (EXPECTED_RAW["status_REFUNDED"], audit["raw_by_status"].get("REFUNDED", 0)),
        "CANCELLED_raw": (EXPECTED_RAW["status_CANCELLED"], audit["raw_by_status"].get("CANCELLED", 0)),
        "clean_city_variants == 4": (4, len(audit["clean_city_variants"])),
        "night_delivered_distinct_dates == 56": (56, audit["night_delivered_distinct_dates_since_launch"]),
        "no_refund_without_parent": (0, audit["refund_parents_missing_clean"]),
        "no_missing_customers": (0, audit["missing_customers_after_clean"]),
        "no_test_rows_left": (0, int(final["is_test"].sum())),
        "no_dup_order_ids_left": (0, int(final["order_id"].duplicated().sum())),
        "parity_sql_eq_python": (True, parity["ok"]),
    }
    audit["checks"] = {
        k: {"expected": e, "actual": int(a) if isinstance(a, (np.integer, int)) and not isinstance(a, bool) else a,
            "pass": bool(e == a)}
        for k, (e, a) in checks.items()
    }
    audit["all_checks_pass"] = all(c["pass"] for c in audit["checks"].values())

    AUDIT_JSON.write_text(json.dumps(audit, indent=2, default=str))

    cli.metric_strip("Cleaning Funnel — Headline", [
        ("Raw order rows", f"{audit['raw_rows']:,}", "data/raw/orders.csv"),
        ("After deduplication", f"{audit['rows_after_dedup']:,}", f"removed {audit['duplicate_rows_removed']:,} (Q10)"),
        ("Cleaned orders", f"{audit['rows_after_cleaning']:,}",
         f"removed {audit['test_rows_filtered_after_dedup']:,} test rows"),
        ("Delivered (Q1)", f"{audit['delivered_orders_clean']:,}",
         f"clean cities {len(audit['clean_city_variants'])}"),
        ("UTC-stamped rows", f"{audit['utc_stamped_rows']:,}", "Q11 raw rows"),
        ("SQL parity", "PASS" if parity["ok"] else "FAIL",
         f"{parity['n_rows_py']:,} vs {parity['n_rows_sql']:,} rows"),
    ])
    funnel = [
        ("Raw orders", f"{audit['raw_rows']:,}", "—", "data/raw/orders.csv"),
        ("Deduplicate on order_id", f"{audit['rows_after_dedup']:,}", f"{audit['duplicate_rows_removed']:,}",
         f"Q10 removed; {audit['duplicate_rows_exact_raw']:,} exact, {audit['duplicate_rows_dirty']:,} dirty; "
         f"test rows among them: {audit['test_rows_removed_as_duplicate']}"),
        ("Drop test orders", f"{audit['rows_after_cleaning']:,}", f"{audit['test_rows_filtered_after_dedup']:,}",
         f"is_test=True; total test rows removed across funnel: {audit['test_rows_removed_total']:,}"),
        ("Cleaned orders (canonical)", f"{audit['rows_after_cleaning']:,}", "—", "orders_clean / orders_clean.parquet"),
    ]
    cli.table("Cleaning Row-Flow Funnel", ["Stage", "Rows", "Removed", "Note"], funnel,
              aligns={"Rows": "right", "Removed": "right"})

    breakdown = [
        ("Raw by status", ", ".join(f"{k}={v:,}" for k, v in sorted(audit["raw_by_status"].items()))),
        ("Raw by source", ", ".join(f"{k}={v:,}" for k, v in sorted(audit["raw_by_source_system"].items()))),
        ("Clean by status", ", ".join(f"{k}={v:,}" for k, v in sorted(audit["clean_by_status"].items()))),
        ("Clean by source", ", ".join(f"{k}={v:,}" for k, v in sorted(audit["clean_by_source_system"].items()))),
        ("Clean cities", f"{len(audit['clean_city_variants'])} ({', '.join(audit['clean_city_variants'])})"),
        ("Delivered orders (Q1)", f"{audit['delivered_orders_clean']:,}"),
        ("Night delivered since launch", f"{audit['night_delivered_since_launch']:,} over "
                                         f"{audit['night_delivered_distinct_dates_since_launch']} distinct nights"),
        ("UTC-stamped rows", f"{audit['utc_stamped_rows']:,}  (Q11)"),
        ("Refunds (clean)", f"{audit['refund_rows_clean']:,}  (parents missing: {audit['refund_parents_missing_clean']})"),
        ("Week range", f"{audit['week_num_range'][0]}–{audit['week_num_range'][1]}"),
        ("Effective IST range", f"{audit['effective_ts_range'][0]} -> {audit['effective_ts_range'][1]}"),
    ]
    cli.kv_table("Status & Source Breakdown", breakdown)

    parity_rows = [
        ("Rows (Python vs SQL)", f"{parity['n_rows_py']:,} vs {parity['n_rows_sql']:,}"),
        ("Columns identical", "PASS" if parity["columns_identical"] else "FAIL"),
        ("Mismatched columns", ", ".join(f"{k}={v}" for k, v in parity["col_mismatches"].items()) or "none"),
        ("SQL == Python parity", "PASS" if parity["ok"] else "FAIL"),
    ]
    cli.kv_table("SQL == Python Parity Gate", parity_rows)

    failed = {k: c for k, c in audit["checks"].items() if not c["pass"]}
    if failed:
        cli.df_table("Failed context.md Checks", pd.DataFrame([
            {"check": k, "expected": c["expected"], "actual": c["actual"], "status": "FAIL"}
            for k, c in failed.items()
        ]), aligns={"status": "center"}, highlight_negative=False)
    passed = len(audit["checks"]) - len(failed)
    cli.verdict_panel(
        "Cleaning & Parity Gate",
        f"ALL CHECKS PASS ({passed}/{len(audit['checks'])})" if audit["all_checks_pass"] else f"CHECKS FAILED ({passed}/{len(audit['checks'])} pass)",
        [f"Parity gate: {'PASS' if parity['ok'] else 'FAIL'} — "
         f"{parity['n_rows_py']:,} rows Python vs {parity['n_rows_sql']:,} rows SQL",
         f"Audit written: {AUDIT_JSON}"],
        ok=bool(audit["all_checks_pass"] and parity["ok"]),
    )

    if not parity["ok"]:
        raise SystemExit("PARITY GATE FAILED — not promoting canonical table")

    # Promote the verified result to the canonical table + Parquet
    con.execute("CREATE OR REPLACE TABLE orders_clean AS SELECT * FROM orders_clean_sql")
    con.execute(f"COPY orders_clean TO '{ORDERS_PARQUET.as_posix()}' (FORMAT PARQUET)")
    create_dim_views(con)
    n = con.execute("SELECT COUNT(*) FROM orders_clean").fetchone()[0]
    cli.success(f"canonical table orders_clean written: {n:,} rows")
    cli.written("data/processed/zippto.duckdb", "data/processed/orders_clean.parquet",
                "data/processed/cleaning_audit.json")
    con.close()


if __name__ == "__main__":
    main()
