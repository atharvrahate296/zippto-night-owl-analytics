"""Shared paths, analysis constants, and DuckDB helpers (Zippto Night Owl)."""
from __future__ import annotations

import json
import os
from pathlib import Path

import duckdb

# Repository layout
ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"            # immutable inputs (tracked)
SQL_DIR = ROOT / "sql"                      # cleaning + question views
PROCESSED = ROOT / "data" / "processed"    # generated warehouse (gitignored)
REPORTS = ROOT / "reports"                  # markdown deliverables
RESULTS = ROOT / "results"                  # JSON/CSV outputs
FIGURES_DIR = ROOT / "figures"              # generated static charts (PNG)
FIGURES = FIGURES_DIR                       # alias used by the pipeline

DUCKDB_PATH = PROCESSED / "zippto.duckdb"
ORDERS_PARQUET = PROCESSED / "orders_clean.parquet"
AUDIT_JSON = PROCESSED / "cleaning_audit.json"
RAW_PROFILE_JSON = PROCESSED / "raw_profile.json"

# Analysis constants (context.md section 5)
LAUNCH_TS = "2026-09-28 00:00:00"   # launch, IST (week 9)
WEEK1_START = "2026-08-03"          # day 0 (Monday)
NIGHT_HOURS = (0, 1, 2, 3)          # 00:00-03:59 IST
CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]

# Raw-data facts from context.md, checked by the audit
EXPECTED_RAW = {
    "raw_rows": 340_249,
    "utc_stamped_rows": 102_224,      # Q11
    "legacy_pos_rows": 102_224,
    "app_rows": 238_025,
    "status_DELIVERED": 321_328,
    "status_REFUNDED": 10_128,
    "status_CANCELLED": 8_793,
    "test_rows": 917,
    "unique_order_ids": 336_547,
    "duplicated_order_ids": 3_702,    # Q10
    "exact_duplicate_rows": 1_133,
    "raw_city_variants": 13,
    "night_enabled_stores": 16,
}


def load_dotenv(path: Path | None = None) -> None:
    """Load simple KEY=VALUE pairs from .env without overriding existing env vars."""
    env_path = path or (ROOT / ".env")
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and value and key not in os.environ:
            os.environ[key] = value


load_dotenv()


def ensure_dirs() -> None:
    """Create generated directories."""
    for d in (PROCESSED, REPORTS, RESULTS, FIGURES_DIR):
        d.mkdir(parents=True, exist_ok=True)


def load_costs() -> dict:
    """Load cost_sheet.json."""
    return json.loads((RAW_DIR / "cost_sheet.json").read_text())


def connect(read_only: bool = False) -> duckdb.DuckDBPyConnection:
    """Open the project DuckDB database."""
    PROCESSED.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(DUCKDB_PATH), read_only=read_only)
