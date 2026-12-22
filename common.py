"""Shared paths, analysis constants, and DuckDB helpers (Zippto Night Owl)."""
from __future__ import annotations

import json

import duckdb

from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATASET = ROOT / "dataset"
PROCESSED = ROOT / "data_processed"
DUCKDB_PATH = PROCESSED / "zippto.duckdb"
ORDERS_PARQUET = PROCESSED / "orders_clean.parquet"
AUDIT_JSON = PROCESSED / "cleaning_audit.json"

# --- Canonical analysis constants (context.md §5) ---
LAUNCH_TS = "2026-09-28 00:00:00"   # Night Owl launch, IST (week 9)
WEEK1_START = "2026-08-03"          # dataset day 0 (Monday) -> week_num 1..16
NIGHT_HOURS = (0, 1, 2, 3)          # 00:00:00-03:59:59 IST
CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]

# context.md documented raw-data facts (audit expectations)
EXPECTED_RAW = {
    "raw_rows": 340_249,
    "utc_stamped_rows": 102_224,      # legacy_pos rows, 'Z' suffix  (Q11)
    "legacy_pos_rows": 102_224,
    "app_rows": 238_025,
    "status_DELIVERED": 321_328,
    "status_REFUNDED": 10_128,
    "status_CANCELLED": 8_793,
    "test_rows": 917,
    "unique_order_ids": 336_547,
    "duplicated_order_ids": 3_702,    # duplicate rows to remove     (Q10)
    "exact_duplicate_rows": 1_133,
    "raw_city_variants": 13,
    "night_enabled_stores": 16,
}


def load_costs() -> dict:
    """Load the official unit-economics cost sheet."""
    return json.loads((DATASET / "cost_sheet.json").read_text())


def connect(read_only: bool = False) -> duckdb.DuckDBPyConnection:
    """Open (or create) the project DuckDB database."""
    PROCESSED.mkdir(exist_ok=True)
    return duckdb.connect(str(DUCKDB_PATH), read_only=read_only)
