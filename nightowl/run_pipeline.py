"""Run the full reproducible pipeline in order.

Usage (from the repo root):
    python -m nightowl.run_pipeline              # profile -> clean -> questions -> economics -> experiment -> halo -> forecast -> report
    python -m nightowl.run_pipeline --no-profile # skip the raw-profile reconciliation
    python -m nightowl.run_pipeline --only economics,experiment

The live NL-to-SQL benchmark is intentionally not part of the default run because it needs
GEMINI_API_KEY; run `python -m nightowl.nl2sql` separately when a key is configured.
"""
from __future__ import annotations

import argparse
import importlib
import sys
import time

STEPS: list[tuple[str, str]] = [
    ("profile", "nightowl.profile"),
    ("clean", "nightowl.clean"),
    ("questions", "nightowl.questions"),
    ("economics", "nightowl.economics"),
    ("experiment", "nightowl.experiment"),
    ("halo", "nightowl.halo"),
    ("forecast", "nightowl.forecast"),
    ("report", "nightowl.report"),
]


def main() -> None:
    ap = argparse.ArgumentParser(description="Run the Zippto Night Owl analysis pipeline.")
    ap.add_argument("--only", default=None, help="comma-separated step names (e.g. clean,questions,report)")
    ap.add_argument("--skip", default="", help="comma-separated step names to skip")
    ap.add_argument("--no-profile", action="store_true", help="skip the raw-data profile step")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    only = {s.strip() for s in args.only.split(",") if s.strip()} if args.only else None
    skip = {s.strip() for s in args.skip.split(",") if s.strip()}
    if args.no_profile:
        skip.add("profile")

    t_all = time.time()
    for name, module_path in STEPS:
        if name in skip or (only is not None and name not in only):
            continue
        mod = importlib.import_module(module_path)
        print(f"\n{'=' * 78}\n>>> {name}  ({module_path})\n{'=' * 78}", flush=True)
        t0 = time.time()
        mod.main()
        print(f">>> {name} done in {time.time() - t0:.1f}s", flush=True)
    print(f"\nPipeline finished in {time.time() - t_all:.1f}s")


if __name__ == "__main__":
    main()
