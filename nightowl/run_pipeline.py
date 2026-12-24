"""Run the pipeline steps in order.

Run: python run.py  (or python -m nightowl.run_pipeline) [--plain] [--quiet]
"""
from __future__ import annotations

import argparse
import importlib
import sys
import time

from . import cli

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
    cli.table(
        f"Pipeline Summary — {ran} step(s) run in {elapsed:.1f}s",
        ["Step", "Status", "Duration (s)", "Key artifacts"],
        rows,
        aligns={"Status": "center", "Duration (s)": "right"},
    )
    cli.verdict_panel(
        "Pipeline",
        "ALL STEPS PASS",
        [f"Completed {ran} step(s) in {elapsed:.1f}s", f"Figures: figures/01–06_*.png"],
        ok=True,
    )


if __name__ == "__main__":
    main()
