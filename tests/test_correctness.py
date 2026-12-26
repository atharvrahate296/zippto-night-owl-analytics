"""Analytical consistency and report-wording regression checks (Phase 1 + 3)."""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nightowl import report as report_mod  # noqa: E402
from nightowl.config import DUCKDB_PATH  # noqa: E402

RESULTS = ROOT / "results"
REPORTS = ROOT / "reports"
PROFILE = ROOT / "data" / "processed" / "raw_profile.json"


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def con():
    if not DUCKDB_PATH.exists():
        pytest.skip("run `python -m nightowl.clean` first")
    connection = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    yield connection
    connection.close()


# ---------------------------------------------------------------------------
# 1.1 Experiment: variable vs fully loaded contribution margin
# ---------------------------------------------------------------------------
def test_experiment_margin_reconciliation() -> None:
    exp = _json(RESULTS / "experiment.json")
    itt = exp["itt"]
    treated_users = exp["group_sizes"]["free_delivery"]

    var_user = itt["variable_cm_per_user"]
    full_user = itt["contribution_margin_per_user"]
    assert var_user["diff"] == pytest.approx(-12.7341, abs=1e-3)
    assert full_user["diff"] == pytest.approx(-19.5168, abs=1e-3)
    assert var_user["treat_mean"] == pytest.approx(25.71, abs=0.01)
    assert var_user["control_mean"] == pytest.approx(38.44, abs=0.01)
    assert len(var_user["diff_ci95_bootstrap"]) == 2
    assert var_user["diff_ci95_bootstrap"][0] < var_user["diff"] < var_user["diff_ci95_bootstrap"][1]

    # Per-user losses reconcile to diff x assigned treated users.
    assert itt["variable_cm_loss_treated_users_inr"] == pytest.approx(
        var_user["diff"] * treated_users, abs=0.1)
    assert itt["fully_loaded_cm_loss_treated_users_inr"] == pytest.approx(
        full_user["diff"] * treated_users, abs=0.1)
    assert itt["variable_cm_loss_treated_users_inr"] == pytest.approx(-268_664.30, abs=1.0)
    assert itt["fully_loaded_cm_loss_treated_users_inr"] == pytest.approx(-411_766.02, abs=1.0)

    # Fully loaded = variable minus the constant per-order fixed allocation,
    # so the per-user gap equals allocation x incremental orders/user.
    freq_diff = itt["frequency"]["treat_mean"] - itt["frequency"]["control_mean"]
    expected_gap = itt["store_alloc_per_order_inr"] * freq_diff
    assert full_user["diff"] == pytest.approx(var_user["diff"] - expected_gap, abs=0.02)

    assert itt["promo_fee_waived_counterfactual_inr"] == pytest.approx(393_850.0, abs=1.0)
    assert itt["incremental_orders_treat_vs_control"] == pytest.approx(2_037.57, abs=0.1)


def test_no_stale_experiment_claim_in_generated_text() -> None:
    # cfo_memo.md is an optional curated report; check it only when present.
    for rel in ("reports/experiment.md", "reports/cfo_memo.md", "reports/report.md"):
        path = ROOT / rel
        if not path.exists():
            continue
        assert "before counting the fixed store cost" not in _text(path).lower(), rel
    exp_md = _text(REPORTS / "experiment.md")
    assert "Economic impact split" in exp_md
    assert "Variable contribution margin per assigned user" in exp_md
    assert "committed footprint cost" in exp_md


# ---------------------------------------------------------------------------
# 1.2 Forecast: independent aggregate Total vs bottom-up city sum
# ---------------------------------------------------------------------------
def test_forecast_coherence_math_and_wording() -> None:
    fc = _json(RESULTS / "forecast.json")
    coh = fc["coherence"]
    total = next(r for r in fc["four_week_summary"] if r["series"] == "Total")
    cities = [r for r in fc["four_week_summary"] if r["series"] != "Total"]
    city_sum = sum(float(r["yhat_4wk"]) for r in cities)

    assert total["yhat_4wk"] == 14_210  # headline preserved
    assert coh["total_yhat_4wk"] == pytest.approx(14_210.0, abs=1e-6)
    assert city_sum == pytest.approx(coh["city_sum_yhat_4wk"], abs=0.02)
    assert coh["city_sum_yhat_4wk"] == pytest.approx(14_349.49, abs=0.02)
    assert coh["gap_orders"] == pytest.approx(
        coh["total_yhat_4wk"] - coh["city_sum_yhat_4wk"], abs=0.02)
    assert coh["gap_orders"] == pytest.approx(-139.49, abs=0.02)
    assert coh["gap_pct_of_total"] == pytest.approx(
        100.0 * coh["gap_orders"] / coh["total_yhat_4wk"], abs=0.02)
    assert "not constrained" in coh["method"].lower()

    weekly = coh["weekly"]
    assert len(weekly) == 4
    for row in weekly:
        assert row["gap_orders"] == pytest.approx(
            row["total_yhat_orders"] - row["city_sum_yhat_orders"], abs=0.11)
    assert sum(row["gap_orders"] for row in weekly) == pytest.approx(coh["gap_orders"], abs=0.2)

    forecast_md = _text(REPORTS / "forecast.md")
    assert "not constrained to sum" in forecast_md
    assert "Coherence note" in forecast_md
    assert "14,349.49" in forecast_md
    for rel in ("reports/forecast.md", "reports/report.md", "reports/cfo_memo.md"):
        path = ROOT / rel
        if path.exists():
            assert "Total (sum of city forecasts)" not in _text(path), rel


# ---------------------------------------------------------------------------
# 1.3 Halo: naive and matched differences both near zero
# ---------------------------------------------------------------------------
def test_halo_diagnostics_and_wording() -> None:
    halo = _json(RESULTS / "halo.json")
    att = halo["psm"]["att"]
    assert abs(att["att_post_day_orders"]) < 0.01
    assert abs(att["naive_diff_post_day_orders"]) < 0.01
    assert att["naive_minus_matched_orders"] == pytest.approx(-0.0043, abs=1e-3)
    assert att["selection_bias_ratio_meaningful"] is False
    assert "selection_bias_ratio" in att  # kept for backwards compatibility

    halo_md = _text(REPORTS / "halo.md")
    assert "far more daytime orders" not in halo_md.lower()
    assert "1.2×" not in halo_md and "-1.2x" not in halo_md.lower()
    assert "both effectively zero" in halo_md
    assert "experimental DiD in Section A remains the causal estimate" in halo_md
    for rel in ("reports/report.md", "reports/cfo_memo.md", "README.md"):
        path = ROOT / rel
        if path.exists():
            text = _text(path).lower()
            assert "far more daytime orders" not in text, rel


# ---------------------------------------------------------------------------
# 1.4 Refund sensitivity
# ---------------------------------------------------------------------------
def test_refund_sensitivity_math_and_city_ranking() -> None:
    econ = _json(RESULTS / "economics.json")
    rs = econ["refund_sensitivity"]
    night, day = rs["night"], rs["day"]

    assert night["cm_per_order_incl_refunds"] == -24.36
    assert night["cm_per_order_excl_refunds"] == -21.52
    assert day["cm_per_order_incl_refunds"] == 94.88
    assert day["cm_per_order_excl_refunds"] == 97.17
    for window in (night, day):
        orders = window["delivered_orders"]
        assert window["per_order_delta"] == pytest.approx(
            window["cm_per_order_excl_refunds"] - window["cm_per_order_incl_refunds"], abs=0.01)
        assert window["cm_per_order_incl_refunds"] == pytest.approx(
            window["contribution_margin_incl_refunds"] / orders, abs=0.01)
        assert window["cm_per_order_excl_refunds"] == pytest.approx(
            window["contribution_margin_excl_refunds"] / orders, abs=0.01)
        assert window["net_revenue_excl_refunds"] > window["net_revenue_incl_refunds"]

    cities = rs["by_city_night"]
    worst_incl = min(cities, key=lambda r: r["cm_per_order_incl_refunds"])
    worst_excl = min(cities, key=lambda r: r["cm_per_order_excl_refunds"])
    assert worst_incl["city"] == worst_excl["city"] == rs["worst_city_incl_refunds"] == "Hyderabad"
    assert worst_excl["cm_per_order_excl_refunds"] == -52.14
    assert worst_excl["rank_excl_refunds"] == worst_excl["rank_incl_refunds"] == 1
    assert rs["headline_decision_unchanged"] is True

    econ_md = _text(REPORTS / "economics.md")
    assert "Refund treatment sensitivity" in econ_md
    assert "numerator **includes attributed refund revenue**" in econ_md
    assert "Hyderabad" in econ_md
    answer_md = _text(REPORTS / "answer_table.md")
    assert "Refund treatment (Q6/Q7)" in answer_md
    assert "economics.md" in answer_md and "delivered orders only" in answer_md


# ---------------------------------------------------------------------------
# 1.5 Coverage gap at 04:00-05:59 IST
# ---------------------------------------------------------------------------
def test_coverage_gap_raw_and_clean(con) -> None:
    profile = _json(PROFILE)
    raw = profile["orders"]
    assert raw["hours_missing"] == [4, 5]
    assert raw["hours_missing_delivered"] == [4, 5]
    assert raw["rows_by_hour_delivered"]["4"] == 0 and raw["rows_by_hour_delivered"]["5"] == 0
    assert raw["rows_by_hour"]["4"] > 0 and raw["rows_by_hour"]["5"] > 0  # refund postings only
    assert "coverage gap" in raw["coverage_note"].lower()

    econ = _json(RESULTS / "economics.json")
    cov = econ["data_coverage"]
    assert cov["hours_missing"] == [4, 5]
    assert cov["rows_by_hour_clean_delivered"]["4"] == 0
    assert cov["rows_by_hour_clean_delivered"]["5"] == 0
    assert sum(cov["rows_by_hour_clean_delivered"].values()) == 316_981
    assert "coverage gap" in cov["note"].lower()
    assert con.execute(
        "SELECT COUNT(*) FROM orders_clean WHERE hour_ist IN (4, 5)"
    ).fetchone()[0] == 0
    band = next(r for r in econ["by_hour_band"] if r["hour_band"] == "04-06")
    assert band["delivered_orders"] == 0 and band["cm_per_order"] is None
    assert "Coverage note" in _text(REPORTS / "economics.md")


# ---------------------------------------------------------------------------
# 1.6 Dynamic report date helper
# ---------------------------------------------------------------------------
def test_report_header_and_main_date_are_deterministic(monkeypatch, tmp_path) -> None:
    fixed = datetime(2026, 12, 26, tzinfo=timezone.utc)
    header = report_mod.report_header(fixed)
    assert "Generated from the repository artifacts on 26 December 2026." in header
    assert header.startswith("# Zippto Night Owl")

    (tmp_path / "cfo_memo.md").write_text("# CFO Decision Memo\n\nMemo body", encoding="utf-8")
    (tmp_path / "answer_table.md").write_text("# Answers\n\n| a |\n| --- |\n| 1 |", encoding="utf-8")
    monkeypatch.setattr(report_mod, "REPORTS", tmp_path)
    report_mod.main(now=fixed)
    written = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "Generated from the repository artifacts on 26 December 2026." in written
    assert "CFO Decision Memo" in written and "## Part 2" in written

    # reports/report.md may be either the assembled public report (with a dynamic
    # generated date) or a curated report authored separately. Never allow the
    # stale hard-coded assembly date, and validate the generated header when present.
    report = _text(REPORTS / "report.md")
    assert "22 December 2026" not in report
    if "Generated from the repository artifacts on" in report:
        assert re.search(r"Generated from the repository artifacts on \d{1,2} [A-Z][a-z]+ \d{4}\.", report)


def test_report_main_preserves_existing_report_when_sources_missing(monkeypatch, tmp_path) -> None:
    sentinel = "# Curated report\n\nDo not overwrite this report.\n"
    (tmp_path / "report.md").write_text(sentinel, encoding="utf-8")
    (tmp_path / "answer_table.md").write_text("# Answers\n", encoding="utf-8")
    # cfo_memo.md is intentionally absent (curated report is shipped instead).
    monkeypatch.setattr(report_mod, "REPORTS", tmp_path)
    report_mod.main(now=datetime(2026, 12, 26, tzinfo=timezone.utc))
    assert (tmp_path / "report.md").read_text(encoding="utf-8") == sentinel


# ---------------------------------------------------------------------------
# Bonus 3: Gemini model routing / fallback
# ---------------------------------------------------------------------------
def test_gemini_generator_skips_retired_and_overloaded_models(monkeypatch) -> None:
    import google.genai

    from nightowl import nl2sql

    calls: list[str] = []

    class FakeModels:
        def generate_content(self, model, contents, config):
            calls.append(model)
            if model == "gemini-3.8-flash":
                raise RuntimeError("ServerError 503 UNAVAILABLE: model is experiencing high demand")
            if model == "gemini-2.5-flash":
                raise RuntimeError("ClientError 404 NOT_FOUND: model is no longer available to new users")
            return SimpleNamespace(text='{"sql": "SELECT 1 AS ok", "explanation": "constant"}')

        def list(self):
            return []

    class FakeClient:
        def __init__(self, api_key):
            self.models = FakeModels()

    monkeypatch.setattr(google.genai, "Client", FakeClient)

    gen, state = nl2sql.make_gemini_generator("test-key", "gemini-3.8-flash")
    assert gen("How many orders?") == ("SELECT 1 AS ok", "constant")
    assert state["model"] == "gemini-3.5-flash-lite"
    assert state["unavailable"] == {"gemini-3.8-flash"}
    assert calls == ["gemini-3.8-flash", "gemini-3.5-flash-lite"]

    # The working model is cached as the first choice on the next call.
    calls.clear()
    gen("Next question")
    assert calls == ["gemini-3.5-flash-lite"]

    # A retired configured model also falls through to a current model.
    calls.clear()
    gen_old, state_old = nl2sql.make_gemini_generator("test-key", "gemini-2.5-flash")
    gen_old("Question")
    assert state_old["model"] == "gemini-3.5-flash-lite"
    assert "gemini-2.5-flash" in state_old["unavailable"]
    assert calls == ["gemini-2.5-flash", "gemini-3.5-flash-lite"]


def test_gemini_generator_auth_error_is_actionable(monkeypatch) -> None:
    import google.genai

    from nightowl import nl2sql

    class AuthModels:
        def generate_content(self, **kwargs):
            raise RuntimeError("ClientError 400 API_KEY_INVALID: API key not valid")

        def list(self):
            return []

    class FakeClient:
        def __init__(self, api_key):
            self.models = AuthModels()

    monkeypatch.setattr(google.genai, "Client", FakeClient)
    gen, state = nl2sql.make_gemini_generator("bad-key")
    with pytest.raises(RuntimeError, match="authentication failed"):
        gen("How many orders?")
    assert state["model"] is None
