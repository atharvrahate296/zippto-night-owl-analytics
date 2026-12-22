"""tests/test_parity.py — pytest gate: SQL ≡ Python parity for cleaning and Q1–Q12, plus key invariants.

Run from the repo root:  .venv\\Scripts\\python.exe -m pytest -q tests/test_parity.py
Requires data/processed/zippto.duckdb (run `python -m nightowl.clean` first).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nightowl.config import AUDIT_JSON, DUCKDB_PATH, EXPECTED_RAW, ORDERS_PARQUET, RAW_DIR

sys.stdout.reconfigure(encoding="utf-8", errors="replace")


@pytest.fixture(scope="module")
def con():
    assert DUCKDB_PATH.exists(), "run `python -m nightowl.clean` first"
    c = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    yield c
    c.close()


def test_audit_checks_pass():
    audit = json.loads(AUDIT_JSON.read_text(encoding="utf-8"))
    failed = {k: v for k, v in audit["checks"].items() if not v["pass"]}
    assert not failed, f"failed checks: {failed}"
    assert audit["all_checks_pass"] is True
    assert audit["parity"]["ok"] is True


def test_cleaning_parity_and_counts(con):
    audit = json.loads(AUDIT_JSON.read_text(encoding="utf-8"))
    assert audit["parity"]["ok"]
    assert audit["parity"]["n_rows_py"] == audit["parity"]["n_rows_sql"] == 335_647
    n = con.execute("SELECT COUNT(*) FROM orders_clean").fetchone()[0]
    assert n == 335_647
    assert con.execute("SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM orders_clean").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM orders_clean WHERE is_test").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(DISTINCT city) FROM orders_clean").fetchone()[0] == 4
    assert con.execute("SELECT MIN(week_num), MAX(week_num) FROM orders_clean").fetchone() == (1, 16)


def test_raw_facts_hold(con):
    raw = con.execute(
        f"SELECT COUNT(*) AS n, COUNT(*) FILTER (WHERE source_system = 'legacy_pos') AS utc, "
        f"COUNT(*) - COUNT(DISTINCT order_id) AS dupes "
        f"FROM read_csv('{(RAW_DIR / 'orders.csv').as_posix()}')"
    ).fetchone()
    assert raw[0] == EXPECTED_RAW["raw_rows"]
    assert raw[1] == EXPECTED_RAW["utc_stamped_rows"]
    assert raw[2] == EXPECTED_RAW["duplicated_order_ids"]


def test_parquet_matches_duckdb():
    df = pd.read_parquet(ORDERS_PARQUET)
    assert len(df) == 335_647
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    try:
        n = con.execute("SELECT COUNT(*) FROM orders_clean").fetchone()[0]
    finally:
        con.close()
    assert n == len(df)


def test_q1_q12_parity_answers_match(con):
    ans = json.loads((ROOT / "results/answers.json").read_text(encoding="utf-8"))
    assert ans["parity_all_pass"] is True
    for i in range(1, 13):
        q = ans["answers"][f"q{i:02d}"]
        assert ans["parity"][str(i)]["ok"] is True, f"Q{i} parity failed: {ans['parity'][str(i)]}"
        view = con.execute(f"SELECT * FROM q{i:02d}").df()
        exp = pd.DataFrame(q["rows"])
        assert len(view) == len(exp), f"Q{i} row count"
    # spot-check headline cells straight from the SQL views
    assert con.execute("SELECT delivered_orders FROM q01").fetchone()[0] == 316_981
    assert con.execute("SELECT night_order_share_pct FROM q03").fetchone()[0] == 16.89
    assert con.execute("SELECT cm_per_order FROM q06 WHERE order_window='night'").fetchone()[0] == -24.36
    assert con.execute("SELECT city FROM q07 ORDER BY cm_per_night_order LIMIT 1").fetchone()[0] == "Hyderabad"
    assert con.execute("SELECT night_repeat_rate_pct FROM q08").fetchone()[0] == 85.72
    assert con.execute("SELECT duplicate_order_rows_removed FROM q10").fetchone()[0] == 3_702
    assert con.execute("SELECT utc_stamped_raw_rows FROM q11").fetchone()[0] == 102_224
    lift = con.execute("SELECT lift_pct FROM q12_lift").fetchone()[0]
    assert lift == 14.85
    assert abs(ans["q12_lift_pct"] - 14.85) < 0.01


def test_night_store_cost_pool(con):
    rows, pool = con.execute(
        "SELECT COUNT(*), COUNT(*) * (SELECT night_store_cost_per_store_per_night_inr FROM cost_sheet) FROM store_night_spine"
    ).fetchone()
    assert rows == 896
    assert pool == 2_060_800
    # every store-night in the spine has at least one night delivered order in this dataset
    zero = con.execute("""
        SELECT COUNT(*) FROM store_night_spine sp
        LEFT JOIN (SELECT DISTINCT store_id, CAST(effective_ts_ist AS DATE) AS night_date
                   FROM orders_clean WHERE status='DELIVERED' AND is_night AND is_since_launch) o
          USING (store_id, night_date)
        WHERE o.store_id IS NULL
    """).fetchone()[0]
    assert zero == 0


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
