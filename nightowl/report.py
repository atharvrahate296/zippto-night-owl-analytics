"""Assemble reports/report.md from the memo and answer table.

Run: python -m nightowl.report
Output: reports/report.md
"""
from __future__ import annotations

import sys
from pathlib import Path

from . import cli

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"

HEADER = """# Zippto Night Owl — Public Report

**India AI Open · Round 2 (Data Analyst — Build)**  
_Generated from the repository artifacts on 22 December 2026._

This single document contains the three things the brief asks a reader to be able to check without logging in:

1. the **12-question answer table with the SQL behind every answer**, and
2. the **one-page CFO decision memo**,
3. a short method appendix pointing to the reproducible scripts for unit economics, the causal readout, and the three bonus models.

Every number below is produced by a script in this repository against `data/raw/` and reconciles across the SQL and pandas engines.

---

## Part 1 — CFO decision memo

"""

BETWEEN = """

---

## Part 2 — Answers to the 12 business questions (with SQL)

"""

APPENDIX = """

---

## Part 3 — Method appendix (what is where)

| Analysis | Document | Scripts | Key result |
| :--- | :--- | :--- | :--- |
| Cleaning, dual-engine parity, audit | `data/processed/cleaning_audit.json` (regenerated), `README.md` | `sql/clean_orders.sql`, `nightowl/clean.py`, `nightowl/profile.py` | 340,249 raw → 335,647 cleaned rows; SQL ≡ Python cell-identical; 3,702 duplicates removed; 900 test rows removed after dedup; 102,224 UTC rows converted; 13 → 4 cities |
| Unit economics, margin waterfall, break-even | `reports/economics.md` | `nightowl/economics.py` | Night CM **−₹24.36/order** vs day **+₹94.88**; variable night CM +₹45.87; fixed store-night pool ₹2,060,800 (896 store-nights); break-even **50.14 orders/store-night** vs 32.75 actual |
| Causal experiment readout (ITT) | `reports/experiment.md` | `nightowl/experiment.py` | Frequency **+14.85%** (95% CI +10.1% to +19.9%, p < 1e-9); conversion +1.67% (p = 0.38); AOV +0.21% (p = 0.71); CM/order −₹24.70; CM/assigned user −₹19.52; novelty decays from +37.9% (wk 9) to +0.9% (wk 16); OLS-adjusted +14.91%; CUPED +14.86% |
| A/A balance & threats to validity | `reports/experiment.md` §1 | `nightowl/experiment.py` | Pre-launch any-order rate imbalanced (86.8% vs 85.8%, p = 0.0018); tenure p = 0.009; orders/GMV/AOV/city balanced; frequency lift robust to adjustment and CUPED; readout is ITT on all 42,000 assigned users |
| Bonus 1 — Daytime halo / cannibalisation | `reports/halo.md` | `nightowl/halo.py` | Experimental DiD daytime orders **+1.15%** (p = 0.13, CI includes 0); nominal GMV effect is tail-driven; PSM ATT **+0.002** (p = 0.97); no halo, no cannibalisation |
| Bonus 2 — 4-week night demand forecast | `reports/forecast.md`, `results/forecast.csv` | `nightowl/forecast.py` | Weeks 17–20 Total **14,210** (80% PI 13,763–14,657; 95% PI 13,322–15,098; −0.49% vs last 4 weeks); backtest 4-week mean WAPE: LightGBM 6.49%, MA14 6.54%, Ridge 6.80%, Holt-Winters 8.05%, Seasonal-naïve 8.51%; Total-series WAPE **3.05%**; per-series selection: Ridge (Bengaluru), LightGBM (Mumbai, Gurugram), MA14 (Hyderabad, Total); conformal coverage 80.0% / 94.5% |
| Bonus 3 — "Ask the Data" NL-to-SQL | `nightowl/nl2sql.py` (harness validated via `--selftest`, live run awaits `GEMINI_API_KEY`) | `nightowl/nl2sql.py` | Gemini → single read-only DuckDB SELECT; schema + glossary grounding; self-correction on SQL errors; 15-question gold set (12 official + 3 adversarial); exact-match comparator with alias/row-order tolerance; stub self-test passes 15/15 through the same sandbox and comparator |
| AI judgment | `reports/ai_judgment.md` | — | Where AI accelerated the build, the verification protocol, and five concrete failures caught before any number shipped |

**Reproduce:** from the repo root run `python run.py` (or `.\env\Scripts\python.exe run.py` in the pre-provisioned environment) to execute profile → clean → questions → economics → experiment → halo → forecast → report and refresh every artifact. Individual steps remain available as `python -m nightowl.profile`, `python -m nightowl.clean`, `python -m nightowl.questions`, `python -m nightowl.economics`, `python -m nightowl.experiment`, `python -m nightowl.halo`, `python -m nightowl.forecast`, `python -m nightowl.report` and `python -m nightowl.nl2sql --selftest`; a live NL-to-SQL benchmark needs `GEMINI_API_KEY`. The Streamlit dashboard (`app/dashboard.py`) is launched with `python -m streamlit run app/dashboard.py`; it is a thin read-only presentation layer over the same artifacts and DuckDB views. With uv instead of a local environment, run `uv sync` once and prefix commands with `uv run` (for example `uv run python run.py`).
"""


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cfo = (REPORTS / "cfo_memo.md").read_text(encoding="utf-8").strip()
    answers = (REPORTS / "answer_table.md").read_text(encoding="utf-8").strip()
    # Demote headings so the answer table nests under the report's Part 2
    answers_body = "\n".join(("#" + ln if ln.startswith("#") else ln) for ln in answers.splitlines())
    out = HEADER + cfo + BETWEEN + answers_body + APPENDIX
    (REPORTS / "report.md").write_text(out, encoding="utf-8")
    cli.metric_strip("Public Report Assembly", [
        ("CFO memo", f"{len(cfo):,} chars", "reports/cfo_memo.md"),
        ("Answer table", f"{len(answers):,} chars", "reports/answer_table.md"),
        ("Assembled report", f"{len(out):,} chars", "reports/report.md"),
        ("Sections", "CFO memo + Q1–Q12", "generated from artifacts"),
    ])
    cli.success(f"public report assembled ({len(out):,} chars)")
    cli.written("reports/report.md")


if __name__ == "__main__":
    main()
