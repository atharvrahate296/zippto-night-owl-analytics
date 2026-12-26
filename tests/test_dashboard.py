"""Dashboard query/helper correctness and headless Streamlit checks (Phase 2 + 3)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nightowl.config import DUCKDB_PATH  # noqa: E402
from nightowl.dashboard_queries import (  # noqa: E402
    filtered_kpis,
    filtered_unit_economics,
    repeat_rate,
    unit_economics_scope,
)
from nightowl.dashboard_ui import (  # noqa: E402
    COVERAGE_GAP_MESSAGE,
    FULLY_LOADED_CM_HELP,
    VARIABLE_CM_HELP,
    benchmark_issues,
    benchmark_summary,
    brushed_weeks,
    clamped_weeks,
    coverage_gap_notice,
    scope_badge,
    selected_city,
)

RESULTS = ROOT / "results"


@pytest.fixture(scope="module")
def con():
    if not DUCKDB_PATH.exists():
        pytest.skip("run `python -m nightowl.clean` first")
    connection = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    yield connection
    connection.close()


# ---------------------------------------------------------------------------
# 2.1 Query helpers: fixed-pool allocation and repeat rate scopes
# ---------------------------------------------------------------------------
def test_fully_loaded_cm_default_and_night(con) -> None:
    default_scope = unit_economics_scope(con, "All", (9, 16), None, None)
    assert default_scope["stores"] == 16 and default_scope["nights"] == 56
    assert default_scope["fixed_pool_scope"] == pytest.approx(2_060_800.0)
    assert default_scope["alloc_denominator_orders"] == 173_726
    assert default_scope["includes_night"] is True

    default = filtered_unit_economics(con, "All", (9, 16), None, "All", None)
    orders = int(default["delivered_orders"].sum())
    assert orders == 173_726
    assert float(default["fixed_cost_allocated"].sum()) == pytest.approx(2_060_800.0, abs=0.05)
    assert float(default["variable_cm"].sum()) / orders == pytest.approx(86.60, abs=0.02)
    assert float(default["fully_loaded_cm"].sum()) / orders == pytest.approx(74.74, abs=0.02)

    night_scope = unit_economics_scope(con, "All", (9, 16), None, "00-04")
    assert night_scope["alloc_denominator_orders"] == 29_343
    assert night_scope["fixed_cost_per_order"] == pytest.approx(70.2314, abs=1e-3)
    night = filtered_unit_economics(con, "All", (9, 16), None, "All", "00-04")
    n_orders = int(night["delivered_orders"].sum())
    assert n_orders == 29_343
    assert float(night["fixed_cost_allocated"].sum()) == pytest.approx(2_060_800.0, abs=0.05)
    assert float(night["variable_cm"].sum()) / n_orders == pytest.approx(45.87, abs=0.02)
    assert float(night["fully_loaded_cm"].sum()) / n_orders == pytest.approx(-24.36, abs=0.02)


def test_day_only_bands_carry_zero_fixed_pool(con) -> None:
    for band in ("04-06", "06-22", "22-24"):
        scope = unit_economics_scope(con, "All", (9, 16), None, band)
        assert scope["includes_night"] is False
        assert scope["fixed_pool_scope"] == 0.0
        assert scope["fixed_cost_per_order"] == 0.0
        df = filtered_unit_economics(con, "All", (9, 16), None, "All", band)
        if len(df):
            assert float(df["fixed_cost_allocated"].sum()) == 0.0
            assert (df["fully_loaded_cm"] == df["variable_cm"]).all()
        else:
            assert band == "04-06"
            assert "fully_loaded_cm" in df.columns

    # Explicit night part behaves like the 00-04 band; day part excludes the pool.
    night_part = unit_economics_scope(con, "All", (9, 16), "night", None)
    day_part = unit_economics_scope(con, "All", (9, 16), "day", None)
    assert night_part["fixed_pool_scope"] == pytest.approx(2_060_800.0)
    assert night_part["alloc_denominator_orders"] == 29_343
    assert day_part["fixed_pool_scope"] == 0.0


def test_allocation_scales_by_city_weeks_and_group(con) -> None:
    hyd = filtered_unit_economics(con, "Hyderabad", (9, 16), None, "All", "00-04")
    hyd_scope = unit_economics_scope(con, "Hyderabad", (9, 16), None, "00-04")
    assert hyd_scope["stores"] == 4 and hyd_scope["fixed_pool_scope"] == pytest.approx(515_200.0)
    assert hyd_scope["alloc_denominator_orders"] == 5_061
    assert int(hyd["delivered_orders"].sum()) == 5_061
    assert float(hyd["fixed_cost_allocated"].sum()) == pytest.approx(515_200.0, abs=0.05)
    assert float(hyd["fully_loaded_cm"].sum()) / 5_061 == pytest.approx(-54.67, abs=0.02)

    wk = filtered_unit_economics(con, "All", (9, 12), None, "All", "00-04")
    wk_scope = unit_economics_scope(con, "All", (9, 12), None, "00-04")
    assert wk_scope["nights"] == 28
    assert wk_scope["fixed_pool_scope"] == pytest.approx(1_030_400.0)
    assert wk_scope["alloc_denominator_orders"] == 15_063
    assert float(wk["fixed_cost_allocated"].sum()) == pytest.approx(1_030_400.0, abs=0.05)
    assert float(wk["fully_loaded_cm"].sum()) / 15_063 == pytest.approx(-23.12, abs=0.02)

    # Group filter restricts orders/CM but allocates at the all-arms per-order rate.
    free = filtered_unit_economics(con, "All", (9, 16), None, "free_delivery", "00-04")
    free_scope = unit_economics_scope(con, "All", (9, 16), None, "00-04")
    assert int(free["delivered_orders"].sum()) == 15_754
    expected_alloc = 15_754 * free_scope["fixed_cost_per_order"]
    assert expected_alloc == pytest.approx(1_106_425.49, abs=0.05)
    assert float(free["fixed_cost_allocated"].sum()) == pytest.approx(expected_alloc, abs=0.05)
    assert float(free["fixed_cost_allocated"].sum()) < free_scope["fixed_pool_scope"]
    assert float(free["variable_cm"].sum()) / 15_754 == pytest.approx(34.43, abs=0.02)
    assert float(free["fully_loaded_cm"].sum()) / 15_754 == pytest.approx(-35.80, abs=0.02)


def test_zero_order_and_gap_slices_do_not_crash(con) -> None:
    gap = filtered_unit_economics(con, "All", (9, 16), None, "All", "04-06")
    assert gap.empty
    assert {"fixed_pool_scope", "fixed_cost_allocated", "fully_loaded_cm",
            "fully_loaded_cm_per_order"} <= set(gap.columns)
    k = filtered_kpis(con, "All", (9, 16), None, "All", "04-06")
    assert k["delivered_orders"] == 0
    assert k["net_gmv"] is None and k["aov"] is None and k["night_share_pct"] is None
    rr = repeat_rate(con, "All", (9, 16), None, "All", "04-06")
    assert rr == {"customers": 0, "repeat_customers": 0, "repeat_rate_pct": None}


def test_repeat_rate_all_orders_vs_night_only(con) -> None:
    default = repeat_rate(con, "All", (9, 16), None, "All", None)
    assert (default["customers"], default["repeat_customers"]) == (37_580, 31_717)
    assert default["repeat_rate_pct"] == pytest.approx(84.40)

    night = repeat_rate(con, "All", (9, 16), None, "All", None, night_only=True)
    assert (night["customers"], night["repeat_customers"]) == (8_968, 7_687)
    assert night["repeat_rate_pct"] == pytest.approx(85.72)
    assert repeat_rate(con, "All", (9, 16), None, "All", "00-04") == night
    # Night-only flag on a day-only band is empty rather than an error.
    assert repeat_rate(con, "All", (9, 16), None, "All", "06-22", night_only=True)["customers"] == 0


# ---------------------------------------------------------------------------
# Pure UI helpers
# ---------------------------------------------------------------------------
def test_brush_and_city_event_parsers() -> None:
    assert clamped_weeks(9, 16) == (9, 16)
    assert clamped_weeks(4.2, 19.8) == (9, 16)
    assert clamped_weeks(14, 10) == (10, 14)
    assert clamped_weeks(None, 12) == (9, 16)
    assert clamped_weeks(float("nan"), 12) == (9, 16)
    assert clamped_weeks(10, 15, min_week=9, max_week=12) == (10, 12)

    assert brushed_weeks({"selection": {"brush": {"week_num": [11, 14]}}}) == (11.0, 14.0)
    assert brushed_weeks(SimpleNamespace(selection={"brush": {"week_num": [14, 11]}})) == (11.0, 14.0)
    assert brushed_weeks({"selection": {}}) is None
    assert brushed_weeks({"selection": {"brush": {"week_num": [1]}}}) is None
    assert brushed_weeks(None) is None

    assert selected_city({"selection": {"city_pick": {"city": ["Mumbai"]}}}) == "Mumbai"
    assert selected_city(SimpleNamespace(selection={"city_pick": {"city": "Hyderabad"}})) == "Hyderabad"
    assert selected_city({"selection": {"city_pick": {"city": {"city": ["Gurugram"]}}}}) == "Gurugram"
    assert selected_city({"selection": {}}) is None
    assert selected_city({"selection": {"city_pick": {"city": []}}}) is None
    assert selected_city(None) is None


def test_scope_badges_help_and_coverage_notice() -> None:
    assert "LIVE SLICE" in scope_badge("live")
    assert "CANONICAL FULL-SAMPLE" in scope_badge("canonical")
    assert "CUSTOM" in scope_badge("custom")
    assert "attributed refunds" in VARIABLE_CM_HELP and "fixed night-store pool is excluded" in VARIABLE_CM_HELP
    assert "attributed refunds" in FULLY_LOADED_CM_HELP and "fixed night-store pool" in FULLY_LOADED_CM_HELP
    assert "Day-only bands exclude" in FULLY_LOADED_CM_HELP

    assert coverage_gap_notice("04-06", 0) == COVERAGE_GAP_MESSAGE
    assert coverage_gap_notice("04-06", 5) is None
    assert coverage_gap_notice("00-04", 0) is None
    assert coverage_gap_notice(None, 0) is None


def test_benchmark_summary_and_validation() -> None:
    valid = {
        "mode": "LIVE Gemini",
        "model": "gemini-test",
        "timestamp_utc": "2026-12-26T00:00:00Z",
        "n_questions": 2,
        "execution_success_rate_pct": 100.0,
        "exact_match_rate_pct": 50.0,
        "official_12_match_rate_pct": 100.0,
        "adversarial_match_rate_pct": 0.0,
        "mean_latency_ms": 1200.0,
        "results": [
            {"id": "q01", "kind": "official", "exec_ok": True, "matched": True},
            {"id": "adv_01", "kind": "adversarial", "exec_ok": True, "matched": False},
        ],
    }
    summary = benchmark_summary(valid)
    assert summary is not None
    assert summary["mode"] == "LIVE Gemini" and summary["n_questions"] == 2
    assert summary["exact_match_rate_pct"] == 50.0
    assert benchmark_issues(valid) == []
    assert benchmark_summary(None) is None and benchmark_summary({}) is None

    bad_kind = json.loads(json.dumps(valid))
    bad_kind["results"][0]["kind"] = "mystery"
    assert any("unknown kind" in issue for issue in benchmark_issues(bad_kind))

    bad_bool = json.loads(json.dumps(valid))
    bad_bool["results"][0]["matched"] = "yes"
    assert any("non-boolean status" in issue for issue in benchmark_issues(bad_bool))

    leaked = dict(valid)
    leaked["model"] = "secret-key-123"
    assert any("leaks a configured secret" in issue
               for issue in benchmark_issues(leaked, secret_values=("secret-key-123",)))


def test_forecast_csv_is_full_5_series_x_28_days() -> None:
    fcf = pd.read_csv(RESULTS / "forecast.csv")
    assert len(fcf) == 140
    assert sorted(fcf["series"].unique()) == ["Bengaluru", "Gurugram", "Hyderabad", "Mumbai", "Total"]
    assert (fcf.groupby("series").size() == 28).all()
    dates = pd.to_datetime(fcf["date"])
    assert dates.min() == pd.Timestamp("2026-11-23")
    assert dates.max() == pd.Timestamp("2026-12-20")


# ---------------------------------------------------------------------------
# Headless Streamlit checks
# ---------------------------------------------------------------------------
def _apptest(monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr("nightowl.dashboard_ui.resolve_server_api_key", lambda *a, **k: None)
    import streamlit as st

    st.cache_data.clear()
    at = AppTest.from_file(str(ROOT / "app" / "dashboard.py"), default_timeout=180)
    at.run()
    return at


def test_dashboard_filter_updates_city_band_and_reset(monkeypatch) -> None:
    at = _apptest(monkeypatch)
    assert not at.exception
    next(s for s in at.selectbox if s.label == "City").set_value("Hyderabad")
    next(s for s in at.selectbox if s.label == "Hour band (IST)").set_value("00:00-03:59 Night")
    at.run()
    assert not at.exception
    kpis = {m.label: m.value for m in at.metric[:10]}
    assert kpis["Delivered orders"] == "5,061"
    assert kpis["Fully loaded CM / order"] == "\u20b9-54.67"
    assert kpis["Night share"] == "100.00%"
    assert any("Hyderabad" in m.value and "LIVE SLICE" in m.value for m in at.markdown)

    reset_btn = next(b for b in at.button if b.key == "reset_city_btn")
    reset_btn.click().run()
    assert not at.exception
    assert next(s for s in at.selectbox if s.label == "City").value == "All"


def test_benchmark_card_absent_and_present(monkeypatch) -> None:
    import streamlit as st

    target = RESULTS / "nl2sql.json"
    backup = target.read_bytes() if target.exists() else None
    payload = {
        "mode": "LIVE Gemini",
        "model": "gemini-test",
        "timestamp_utc": "2026-12-26T00:00:00Z",
        "n_questions": 15,
        "execution_success_rate_pct": 100.0,
        "exact_match_rate_pct": 93.3,
        "official_12_match_rate_pct": 100.0,
        "adversarial_match_rate_pct": 66.7,
        "mean_latency_ms": 1234.0,
        "results": [
            {"id": f"q{i:02d}", "kind": "official", "exec_ok": True, "matched": True,
             "attempts": 1, "latency_ms": 1200.0, "question": f"Question {i}"}
            for i in range(1, 13)
        ] + [
            {"id": "adv_01", "kind": "adversarial", "exec_ok": True, "matched": True,
             "attempts": 1, "latency_ms": 1300.0, "question": "Adversarial 1"},
            {"id": "adv_02", "kind": "adversarial", "exec_ok": True, "matched": True,
             "attempts": 1, "latency_ms": 1400.0, "question": "Adversarial 2"},
            {"id": "adv_03", "kind": "adversarial", "exec_ok": True, "matched": False,
             "attempts": 2, "latency_ms": 1500.0, "question": "Adversarial 3"},
        ],
    }
    try:
        if target.exists():
            target.unlink()
        at = _apptest(monkeypatch)
        assert not at.exception
        assert any("No live benchmark shipped" in i.value for i in at.info)

        target.write_text(json.dumps(payload), encoding="utf-8")
        st.cache_data.clear()
        at_live = _apptest(monkeypatch)
        assert not at_live.exception
        assert not any("No live benchmark shipped" in i.value for i in at_live.info)
        metrics = {m.label: m.value for m in at_live.metric}
        assert metrics["Execution success"] == "100.0%"
        assert metrics["Exact match"] == "93.3%"
        assert metrics["Official Q1\u2013Q12"] == "100.0%"
        assert metrics["Adversarial"] == "66.7%"
        assert metrics["Mean latency"] == "1,234 ms"
        assert any("LIVE Gemini" in m.value for m in at_live.markdown)
        assert not any("Benchmark payload validation warning" in w.value for w in at_live.warning)
    finally:
        if backup is not None:
            target.write_bytes(backup)
        elif target.exists():
            target.unlink()
        st.cache_data.clear()
