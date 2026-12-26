"""Priority test suite for Zippto Night Owl: three categories, three top tests.

Categories
1. Data quality and parity: raw reconciliation, cleaning gate, Q1–Q12 SQL parity.
2. Analytics and dashboard: economics, experiment, forecast, simulator, live queries, UI.
3. Outputs and docs: scope contracts, figures, report links, documentation numbers.

Run: python -m pytest -q tests/test_project.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import duckdb
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nightowl.config import (  # noqa: E402
    AUDIT_JSON,
    DUCKDB_PATH,
    EXPECTED_RAW,
    FIGURES_DIR,
    ORDERS_PARQUET,
    RAW_DIR,
    REPORTS,
    RESULTS,
)
from nightowl.dashboard_queries import (  # noqa: E402
    city_daily_orders,
    filtered_kpis,
    filtered_unit_economics,
    repeat_rate,
)
from nightowl.dashboard_ui import (  # noqa: E402
    HOUR_BANDS,
    question_ids,
    question_label,
    question_sql_map,
    relabel_answers,
    resolve_api_key,
    resolve_server_api_key,
    resolve_server_model,
    waterfall_steps,
)
from nightowl.simulator import PRESETS, simulate_footprint  # noqa: E402

MINUS = "\u2212"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
pytestmark = pytest.mark.skipif(not DUCKDB_PATH.exists(), reason="run `python -m nightowl.clean` first")


@pytest.fixture(scope="module")
def con():
    connection = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    yield connection
    connection.close()


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Category 1: data quality and parity
# ---------------------------------------------------------------------------
def test_data_quality_and_parity(con) -> None:
    audit = _json(AUDIT_JSON)
    expected = _json(RESULTS / "answers.json")

    # Raw reconciliation: counts before cleaning
    raw = con.execute(
        f"SELECT COUNT(*) AS n, COUNT(*) FILTER (WHERE source_system = 'legacy_pos') AS utc, "
        f"COUNT(*) - COUNT(DISTINCT order_id) AS dupes "
        f"FROM read_csv('{(RAW_DIR / 'orders.csv').as_posix()}')"
    ).fetchone()
    assert raw == (EXPECTED_RAW["raw_rows"], EXPECTED_RAW["utc_stamped_rows"], EXPECTED_RAW["duplicated_order_ids"])

    # Cleaning gate and before/after counts
    assert audit["all_checks_pass"] is True and audit["parity"]["ok"] is True
    assert not {k: v for k, v in audit["checks"].items() if not v["pass"]}
    assert audit["parity"]["n_rows_py"] == audit["parity"]["n_rows_sql"] == 335_647
    assert con.execute("SELECT COUNT(*) FROM orders_clean").fetchone()[0] == 335_647
    assert con.execute(
        "SELECT COUNT(*) - COUNT(DISTINCT order_id), COUNT(*) FILTER (WHERE is_test), "
        "COUNT(DISTINCT city), MIN(week_num), MAX(week_num) FROM orders_clean"
    ).fetchone() == (0, 0, 4, 1, 16)
    assert len(pd.read_parquet(ORDERS_PARQUET)) == 335_647

    # Q1–Q12 SQL ↔ Python parity and headline values
    assert expected["parity_all_pass"] is True and expected["parity"]["12_lift"]["ok"] is True
    for i in range(1, 13):
        assert expected["parity"][str(i)]["ok"] is True, f"Q{i} parity failed"
        rows = expected["answers"][f"q{i:02d}"]["rows"]
        assert len(con.execute(f"SELECT * FROM q{i:02d}").df()) == len(rows)
    assert con.execute("SELECT delivered_orders FROM q01").fetchone()[0] == 316_981
    assert con.execute("SELECT night_order_share_pct FROM q03").fetchone()[0] == 16.89
    assert con.execute("SELECT cm_per_order FROM q06 WHERE order_window='night'").fetchone()[0] == -24.36
    assert con.execute("SELECT city FROM q07 ORDER BY cm_per_night_order LIMIT 1").fetchone()[0] == "Hyderabad"
    assert con.execute("SELECT night_repeat_rate_pct FROM q08").fetchone()[0] == 85.72
    assert con.execute("SELECT duplicate_order_rows_removed FROM q10").fetchone()[0] == 3_702
    assert con.execute("SELECT utc_stamped_raw_rows FROM q11").fetchone()[0] == 102_224
    assert abs(con.execute("SELECT lift_pct FROM q12_lift").fetchone()[0] - 14.85) < 0.01

    # Fixed night-store pool: 16 stores × 56 nights × ₹2,300 = ₹2,060,800
    rows, pool = con.execute(
        "SELECT COUNT(*), COUNT(*) * (SELECT night_store_cost_per_store_per_night_inr FROM cost_sheet) "
        "FROM store_night_spine"
    ).fetchone()
    assert (rows, pool) == (896, 2_060_800)


# ---------------------------------------------------------------------------
# Category 2: analytics and dashboard
# ---------------------------------------------------------------------------
def test_analytics_and_dashboard(con, monkeypatch) -> None:
    econ = _json(RESULTS / "economics.json")
    exp = _json(RESULTS / "experiment.json")
    halo = _json(RESULTS / "halo.json")
    fc = _json(RESULTS / "forecast.json")

    # Unit economics and experiment/forecast headline contracts
    assert econ["waterfall"]["night"]["cm_per_order"] == -24.36
    assert econ["waterfall"]["day"]["cm_per_order"] == 94.88
    assert econ["night_breakeven_overall"]["night_var_cm_per_order"] == 45.87
    assert econ["night_breakeven_overall"]["night_breakeven_orders_per_store_night"] == 50.14
    assert econ["night_breakeven_overall"]["night_current_orders_per_store_night"] == 32.75
    assert [r["delivered_orders"] for r in econ["by_hour_band"]] == [29_343, 0, 129_727, 14_656]
    assert min(econ["by_city_night"], key=lambda r: r["cm_per_night_order"])["city"] == "Hyderabad"
    assert round(exp["itt"]["frequency"]["lift_pct"], 2) == 14.85
    assert round(exp["adjusted_itt"]["cuped"]["lift_pct"], 2) == 14.86
    assert halo["verdict"]["did_day_orders_p"] > 0.05 and halo["verdict"]["psm_att_p"] > 0.05
    total_fc = next(r for r in fc["four_week_summary"] if r["series"] == "Total")
    assert total_fc["yhat_4wk"] == 14_210
    assert round(total_fc["lo80_4wk"]) == 13_763 and round(total_fc["hi80_4wk"]) == 14_657
    assert round(total_fc["lo95_4wk"]) == 13_322 and round(total_fc["hi95_4wk"]) == 15_098
    assert fc["conformal"]["backtest_coverage_80"] >= 0.79

    # Simulator: status quo stays near canonical baseline, halving footprint saves half the pool
    status_quo = simulate_footprint(econ, PRESETS["Status Quo (16)"], target_aov=475.0, delivery_fee=11.58)
    half = simulate_footprint(econ, PRESETS["Halve Footprint (8)"])
    assert status_quo["baseline_cm"] == pytest.approx(econ["waterfall"]["night"]["contribution_margin"])
    assert status_quo["projected_cm"] == pytest.approx(status_quo["baseline_cm"], abs=1_000)
    assert half["active_stores"] == 8
    assert half["fixed_cost_saved"] == pytest.approx(econ["store_night_spine"]["store_night_cost_total"] / 2)

    # Live dashboard queries: night band reproduces canonical Q5/Q6/Q8/Q9 numbers
    k = filtered_kpis(con, "All", (9, 16), None, "All", band="00-04")
    rr = repeat_rate(con, "All", (9, 16), None, "All", band="00-04")
    fed = filtered_unit_economics(con, "All", (9, 16), "night", "All")
    assert (k["delivered_orders"], k["night_share_pct"], k["aov"]) == (29_343, 100.0, 475)
    assert (k["on_time_pct"], k["refund_rate_pct"]) == (80.31, 2.72)
    assert (rr["customers"], rr["repeat_customers"], rr["repeat_rate_pct"]) == (8_968, 7_687, 85.72)
    assert round(fed["variable_cm"].sum() / fed["delivered_orders"].sum(), 2) == 45.87
    assert int(city_daily_orders(con, "Hyderabad", (9, 16), None, "All", band="00-04")["orders"].sum()) == 5_061
    with pytest.raises(ValueError):
        filtered_kpis(con, band="bad-band")

    # Pure dashboard helpers
    answers = _json(RESULTS / "answers.json")
    ids = question_ids(answers)
    assert ids == [f"q{i:02d}" for i in range(1, 13)] and len({question_label(q, answers) for q in ids}) == 12
    sql_map = question_sql_map(ROOT / "sql" / "business_questions.sql")
    assert all(f"q{i:02d}" in sql_map for i in range(1, 13)) and "q12_lift" in sql_map
    assert list(relabel_answers(pd.DataFrame([{"delivered_orders": 1}])).columns) == ["Delivered orders"]
    assert waterfall_steps(econ["waterfall"]["night"])[-1]["label"] == "Net CM"
    assert set(HOUR_BANDS.values()) == {None, "00-04", "04-06", "06-22", "22-24"}
    assert resolve_server_api_key({"GEMINI_API_KEY": " env-key "}) == "env-key"
    assert resolve_server_api_key({}, {"GOOGLE_API_KEY": "secret-key"}) == "secret-key"
    assert resolve_server_api_key({}, {}) is None
    assert resolve_api_key("own-key", "server-key") == ("own-key", "your session key")
    assert resolve_api_key("", "server-key") == ("server-key", "server default")
    assert resolve_api_key(None, None)[0] is None
    assert resolve_server_model({"GEMINI_MODEL": " gemini-test "}) == "gemini-test"
    assert resolve_server_model({}, {"GEMINI_MODEL": "from-secrets"}) == "from-secrets"
    assert resolve_server_model({}, {}) is None

    # Headless Streamlit smoke: default render, night-band KPI, Q8 browser, offline quick pick
    from streamlit.testing.v1 import AppTest

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr("nightowl.dashboard_ui.resolve_server_api_key", lambda *args, **kwargs: None)
    at = AppTest.from_file(str(ROOT / "app" / "dashboard.py"), default_timeout=180)
    at.run()
    assert not at.exception and [t.label for t in at.tabs] == ["Overview", "Experiment", "Forecast", "Ask the Data"]
    assert at.metric[0].value == "173,726" and at.metric[3].value == "16.89%"
    labels = [m.label for m in at.metric[:10]]
    assert labels == ["Delivered orders", "Net GMV", "AOV", "Night share", "Variable CM / order",
                      "Fully loaded CM / order", "Repeat rate (slice)", "Night repeat rate",
                      "On-time %", "Refund rate"]
    assert at.metric[5].value == "\u20b9+74.74" and at.metric[6].value == "84.40%"
    assert any("LIVE SLICE" in m.value for m in at.markdown)
    assert any("CANONICAL FULL-SAMPLE" in m.value for m in at.markdown)
    if (RESULTS / "nl2sql.json").exists():
        assert any("Latest benchmark scorecard" in m.value for m in at.markdown)
    else:
        assert any("No live benchmark shipped" in i.value for i in at.info)
    assert any("Forecast coherence" in c.value and "14,349.5" in c.value for c in at.caption)
    assert any(d.label == "Download 4-week forecast CSV" for d in at.get("download_button"))
    assert any(t.label == "Your Gemini API key (optional)" for t in at.text_input)
    assert any("key source" in c.value for c in at.caption)
    next(s for s in at.selectbox if s.label == "Hour band (IST)").set_value("00:00-03:59 Night")
    at.run()
    kpis = {m.label: m.value for m in at.metric[:10]}
    assert kpis["Delivered orders"] == "29,343" and kpis["Variable CM / order"] == "\u20b9+45.87"
    assert kpis["Fully loaded CM / order"] == "\u20b9-24.36"
    assert kpis["Repeat rate (slice)"] == "85.72%" and kpis["Night repeat rate"] == "85.72%"
    assert kpis["On-time %"] == "80.31%"
    next(s for s in at.selectbox if s.label == "Hour band (IST)").set_value("04:00-05:59")
    at.run()
    assert not at.exception
    assert any("coverage gap, not zero demand" in w.value for w in at.warning)
    assert {m.label: m.value for m in at.metric[:10]}["Delivered orders"] == "0"
    next(s for s in at.selectbox if s.label == "Hour band (IST)").set_value("All hours")
    at.run()
    picker = next(r for r in at.radio if r.label == "Select question")
    picker.set_value(picker.options[7])
    at.run()
    assert not at.exception and any("Night repeat rate (%)" in list(d.value.columns) for d in at.dataframe)
    next(p for p in at.pills if p.label == "Quick picks").set_value("Weekly experiment lift")
    at.run()
    assert not at.exception and any("Reference answer" in c.value for c in at.caption)
    assert any("SELECT" in c.value for c in at.code)

    # Live Gemini failure (e.g. 503) falls back to the offline reference answer
    monkeypatch.setattr("nightowl.dashboard_ui.resolve_server_api_key", lambda *args, **kwargs: "test-key")

    def failing_generator(*args, **kwargs):
        def generate(*a, **k):
            raise RuntimeError("503 UNAVAILABLE: high demand")
        return generate, {"model": "test-model"}

    monkeypatch.setattr("nightowl.nl2sql.make_gemini_generator", failing_generator)
    at_live = AppTest.from_file(str(ROOT / "app" / "dashboard.py"), default_timeout=180)
    at_live.run()
    next(p for p in at_live.pills if p.label == "Quick picks").set_value("Weekly experiment lift")
    at_live.run()
    assert not at_live.exception and any("Reference answer (live Gemini unavailable" in c.value for c in at_live.caption)
    assert any("SELECT" in c.value for c in at_live.code)


# ---------------------------------------------------------------------------
# Category 3: outputs, docs and scope contracts
# ---------------------------------------------------------------------------
def test_docs_outputs_and_scope() -> None:
    # Scoped docs and reports
    assert sorted(p.name for p in (ROOT / "docs").glob("*.md")) == ["METHODOLOGY.md", "problem_statement.md"]
    reports = {p.name for p in REPORTS.iterdir()}
    required_reports = {"answer_table.md", "economics.md", "experiment.md", "forecast.md",
                        "halo.md", "report.md"}
    optional_reports = {"ai_judgment.md", "cfo_memo.md", "nl2sql.md"}
    allowed_reports = required_reports | optional_reports
    assert required_reports <= reports <= allowed_reports
    assert all(p.suffix == ".md" for p in REPORTS.iterdir())
    assert not any(p.suffix.lower() in {".png", ".svg", ".jpg", ".jpeg"} for p in REPORTS.iterdir())

    # Results allowlist and report/result writers in package code
    allowed_results = {"answers.json", "economics.json", "experiment.json", "forecast.csv",
                       "forecast.json", "halo.json", "nl2sql.json"}
    required_results = allowed_results - {"nl2sql.json"}
    present_results = {p.name for p in RESULTS.iterdir()}
    assert required_results <= present_results <= allowed_results
    env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_MODEL"):
        assert name in env_example
    for py in (ROOT / "nightowl").glob("*.py"):
        code = py.read_text(encoding="utf-8")
        assert set(re.findall(r"REPORTS\s*/\s*[\"']([^\"']+)[\"']", code)) <= required_reports | optional_reports
        assert set(re.findall(r"RESULTS\s*/\s*[\"']([^\"']+)[\"']", code)) <= allowed_results

    # Static visuals: six non-empty 300-DPI PNGs in figures/
    expected_figures = ["01_margin_waterfall.png", "02_city_breakeven.png", "03_novelty_decay.png",
                        "04_subgroup_forest.png", "05_halo_did_psm.png", "06_forecast_fan.png"]
    assert sorted(p.name for p in FIGURES_DIR.glob("*.png")) == expected_figures
    for name in expected_figures:
        path = FIGURES_DIR / name
        assert path.stat().st_size > 20_000 and path.read_bytes()[:8] == PNG_SIGNATURE

    # Markdown links resolve and documented modules/paths exist
    docs = ["README.md", "CHANGELOG.md", "data/raw/README.md",
            *(f"docs/{p.name}" for p in sorted((ROOT / "docs").glob("*.md"))),
            *(f"reports/{p.name}" for p in sorted(REPORTS.glob("*.md")))]
    broken, seen_modules = [], set()
    for rel in docs:
        doc = ROOT / rel
        text = doc.read_text(encoding="utf-8")
        for match in re.finditer(r"\[[^\]]*\]\(([^)]+)\)", text):
            raw = match.group(1).strip()
            if raw.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target = raw.split("#")[0].split()[0].strip("<>")
            if target and not any(ch in target for ch in "*<>{}") and not (doc.parent / target).resolve().exists():
                broken.append(f"{rel} -> {target}")
        if rel == "README.md" or rel.startswith("docs/"):
            seen_modules.update(re.findall(r"-m nightowl\.([a-zA-Z_][a-zA-Z0-9_]*)", text))
            for path in re.findall(r"(app/dashboard\.py|tests/test_[a-z_]+\.py)", text):
                if not (ROOT / path).exists():
                    broken.append(f"{rel}: missing {path}")
            assert not re.findall(r"python(?:\.exe)?\s+(?:nightowl|tests|app)[/\\][\w./\\-]+", text)
    assert not broken, "broken docs references:\n  " + "\n  ".join(broken)
    assert {"profile", "clean", "questions", "economics", "experiment", "halo", "forecast",
            "report", "run_pipeline", "nl2sql"} <= seen_modules
    for rel in ("README.md", "data/raw/README.md", "reports/cfo_memo.md", "reports/ai_judgment.md",
                "docs/METHODOLOGY.md", "docs/problem_statement.md"):
        path = ROOT / rel
        if not path.exists():
            continue  # curated reports (memo, AI judgment) are optional
        text = path.read_text(encoding="utf-8")
        assert not any(tok in text for tok in ("dataset/", "data_processed", "from common")), rel
        assert not re.findall(r"\b0[0-7]_[a-z_]+\.(?:py|sql)\b", text), rel

    # Official brief preserved and generated reports cite generators
    brief = (ROOT / "docs/problem_statement.md").read_text(encoding="utf-8")
    for phrase in ("M1 Data quality:", "M7 AI judgment:", "Evaluation checklist"):
        assert phrase in brief
    for rel, mod in {
        "reports/answer_table.md": "nightowl/questions.py",
        "reports/economics.md": "nightowl/economics.py",
        "reports/experiment.md": "nightowl/experiment.py",
        "reports/halo.md": "nightowl/halo.py",
        "reports/forecast.md": "nightowl/forecast.py",
    }.items():
        head = "\n".join((ROOT / rel).read_text(encoding="utf-8").splitlines()[:4])
        assert "Auto-generated by" in head and mod in head
    report = (ROOT / "reports/report.md").read_text(encoding="utf-8")
    assert "Generated from the repository artifacts on 22 December 2026" not in report
    if "Generated from the repository artifacts on" in report:
        assert re.search(r"Generated from the repository artifacts on \d{1,2} [A-Z][a-z]+ \d{4}\.", report)
    assert "CFO Decision Memo" in report

    # README headline numbers agree with results/*.json
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for token in ("316,981", "16.89%", f"{MINUS}\u20b924.36", "85.72%", "+14.85%", "14,210",
                  "13,763\u201314,657", "13,322\u201315,098"):
        assert token in readme, f"README missing current headline token: {token!r}"
