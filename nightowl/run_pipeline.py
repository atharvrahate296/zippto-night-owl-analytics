"""Run the pipeline steps in order.

Run: python run.py  (or python -m nightowl.run_pipeline) [--plain] [--quiet]
"""
from __future__ import annotations

import argparse
import importlib
import json
import sys
import time
from pathlib import Path

from . import cli

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"

STEPS: list[tuple[str, str]] = [
    ("profile", "nightowl.profile"),
    ("clean", "nightowl.clean"),
    ("questions", "nightowl.questions"),
    ("economics", "nightowl.economics"),
    ("experiment", "nightowl.experiment"),
    ("halo", "nightowl.halo"),
    ("forecast", "nightowl.forecast"),
    ("visuals", "nightowl.visuals"),
    ("report", "nightowl.report"),
]

ARTIFACTS: dict[str, str] = {
    "profile": "data/processed/raw_profile.json",
    "clean": "data/processed/zippto.duckdb, orders_clean.parquet, cleaning_audit.json",
    "questions": "results/answers.json, reports/answer_table.md",
    "economics": "results/economics.json, reports/economics.md",
    "experiment": "results/experiment.json, reports/experiment.md",
    "halo": "results/halo.json, reports/halo.md",
    "forecast": "results/forecast.json, results/forecast.csv, reports/forecast.md",
    "visuals": "figures/01–06_*.png",
    "report": "reports/report.md",
}


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - optional headline source when running a subset
        return {}


def _signed_money(value: float) -> str:
    return f"{'−' if value < 0 else '+'}₹{abs(value):,.2f}"


def evidence_lines() -> list[str]:
    """Read generated artifacts and summarise the decision-grade findings."""
    lines: list[str] = []
    audit = _read_json(ROOT / "data" / "processed" / "cleaning_audit.json")
    if audit:
        cities = len(audit.get("clean_city_variants", []))
        lines.append(
            f"Data quality: {audit.get('raw_rows', 0):,} raw rows -> {audit.get('rows_after_cleaning', 0):,} clean; "
            f"{audit.get('duplicate_rows_removed', 0):,} duplicate rows removed, "
            f"{audit.get('utc_stamped_rows', 0):,} UTC timestamps converted; cities reconciled to {cities}."
        )
    econ = _read_json(RESULTS / "economics.json")
    night = econ.get("waterfall", {}).get("night", {})
    day = econ.get("waterfall", {}).get("day", {})
    be = econ.get("night_breakeven_overall", {})
    pool = econ.get("store_night_spine", {}).get("store_night_cost_total", 0.0)
    if night and be:
        lines.append(
            f"Unit economics: night CM {_signed_money(night['cm_per_order'])}/order vs day "
            f"{_signed_money(day['cm_per_order'])}; variable CM {_signed_money(be['night_var_cm_per_order'])}/order "
            f"before the ₹{pool / 1e5:.2f} L fixed store-night pool; break-even "
            f"{be['night_breakeven_orders_per_store_night']:.2f} vs "
            f"{be['night_current_orders_per_store_night']:.2f} current orders/store-night."
        )
    exp = _read_json(RESULTS / "experiment.json")
    itt = exp.get("itt", {})
    weekly = exp.get("novelty", {}).get("weekly", [])
    if itt and weekly:
        freq = itt["frequency"]
        cmu = itt["contribution_margin_per_user"]
        first, last = min(weekly, key=lambda r: r["week"]), max(weekly, key=lambda r: r["week"])
        lines.append(
            f"Experiment: frequency {freq['lift_pct']:+.2f}% (p={freq['welch']['p']:.1e}) but CM/assigned user "
            f"{_signed_money(cmu['diff'])} (treat {_signed_money(cmu['treat_mean'])} vs control "
            f"{_signed_money(cmu['control_mean'])}); week-{first['week']} lift {first['lift_pct']:+.1f}% fades "
            f"to {last['lift_pct']:+.1f}% by week {last['week']} (p={last['p']:.2f})."
        )
    halo = _read_json(RESULTS / "halo.json")
    did = halo.get("did", {}).get("day_orders", {})
    att = halo.get("psm", {}).get("att", {})
    if did and att:
        lines.append(
            f"Daytime halo: orders DiD {did['did_pp_relative']:+.2f}% (p={did['did_p']:.2f}) and PSM ATT "
            f"{att['att_post_day_orders']:+.3f} (p={att['p']:.2f}) — no halo or cannibalisation; the night lift is incremental."
        )
    fc = _read_json(RESULTS / "forecast.json")
    tot = next((r for r in fc.get("four_week_summary", []) if r.get("series") == "Total"), None)
    tot_series = fc.get("total_series_4wk", [])
    if tot and tot_series:
        lines.append(
            f"Forecast: {tot['yhat_4wk']:,.0f} night orders in weeks 17–20 "
            f"(80% PI {tot['lo80_4wk']:,.0f}–{tot['hi80_4wk']:,.0f}; {tot['vs_last_4wk_pct']:+.2f}% vs last 4 weeks); "
            f"Total backtest WAPE {tot_series[0]['WAPE_pct']:.2f}% ({tot_series[0]['model']})."
        )
    return lines


def main() -> None:
    ap = argparse.ArgumentParser(description="Run the Zippto Night Owl analysis pipeline.")
    ap.add_argument("--only", default=None, help="comma-separated step names (e.g. clean,questions,report)")
    ap.add_argument("--skip", default="", help="comma-separated step names to skip")
    ap.add_argument("--no-profile", action="store_true", help="skip the raw-data profile step")
    ap.add_argument("--plain", action="store_true", help="ASCII/plain logs without color or box drawing")
    ap.add_argument("--quiet", action="store_true", help="only print the final pipeline summary table")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cli.configure(plain=args.plain, quiet=args.quiet)

    only = {s.strip() for s in args.only.split(",") if s.strip()} if args.only else None
    skip = {s.strip() for s in args.skip.split(",") if s.strip()}
    if args.no_profile:
        skip.add("profile")

    t_all = time.time()
    rows: list[list[str]] = []
    ran = 0
    for name, module_path in STEPS:
        if name in skip or (only is not None and name not in only):
            rows.append([name, "SKIP", "0.0", "—"])
            continue
        mod = importlib.import_module(module_path)
        cli.step_banner(name, module_path)
        t0 = time.time()
        status = "PASS"
        try:
            mod.main()
        except BaseException:
            status = "FAIL"
            rows.append([name, status, f"{time.time() - t0:.1f}", ARTIFACTS.get(name, "—")])
            raise
        finally:
            if status == "PASS":
                rows.append([name, status, f"{time.time() - t0:.1f}", ARTIFACTS.get(name, "—")])
        ran += 1

    elapsed = time.time() - t_all
    cli.configure(plain=args.plain, quiet=False)
    cli.section("Pipeline summary", f"{ran} step(s) completed in {elapsed:.1f}s")
    cli.table(
        f"Pipeline Summary — {ran} step(s) run in {elapsed:.1f}s",
        ["Step", "Status", "Duration (s)", "Key artifacts"],
        rows,
        aligns={"Status": "center", "Duration (s)": "right"},
    )
    evidence = evidence_lines()
    if evidence:
        cli.insight("What the data says", evidence, tone="info")
    cli.verdict_panel(
        "Pipeline",
        "ALL STEPS PASS",
        [f"Completed {ran} step(s) in {elapsed:.1f}s",
         "Artifacts: results/*.json & forecast.csv · reports/*.md · figures/01–06_*.png",
         "Dashboard: app/dashboard.py · Tests: .\\env\\Scripts\\python.exe -m pytest -q"],
        ok=True,
    )


if __name__ == "__main__":
    main()
