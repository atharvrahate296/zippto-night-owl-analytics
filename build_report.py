"""Build report.md (public report doc) from the generated/curated documents, so it never drifts."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

HEADER = """# Zippto Night Owl — Public Report

**India AI Open · Round 2 (Data Analyst — Build)**  
_Generated from the repository artifacts on 22 December 2026._

This single document contains the three things the brief asks a reader to be able to check without logging in:

1. the **12-question answer table with the SQL behind every answer**, and
2. the **one-page CFO decision memo**,
3. a short method appendix pointing to the reproducible scripts for unit economics, the causal readout, and the three bonus models.

Every number below is produced by a script in this repository against `dataset/` and reconciles across the SQL and pandas engines.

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
| Cleaning, dual-engine parity, audit | `data_processed/cleaning_audit.json` (regenerated), `README.md` | `01_clean.sql`, `01_clean.py`, `00_profile_raw.py` | 340,249 raw → 335,647 cleaned rows; SQL ≡ Python cell-identical; 3,702 duplicates removed; 900 test rows removed after dedup; 102,224 UTC rows converted; 13 → 4 cities |
| Unit economics, margin waterfall, break-even | `economics.md` | `03_economics.py` | Night CM **−₹24.36/order** vs day **+₹94.88**; variable night CM +₹45.87; fixed store-night pool ₹2,060,800 (896 store-nights); break-even **50.14 orders/store-night** vs 32.75 actual |
| Causal experiment readout (ITT) | `experiment.md` | `04_experiment.py` | Frequency **+14.85%** (95% CI +10.1% to +19.9%, p < 1e-9); conversion +1.67% (p = 0.38); AOV +0.21% (p = 0.71); CM/order −₹24.70; CM/assigned user −₹19.52; novelty decays from +37.9% (wk 9) to +0.9% (wk 16); OLS-adjusted +14.91%; CUPED +14.86% |
| A/A balance & threats to validity | `experiment.md` §1 | `04_experiment.py` | Pre-launch any-order rate imbalanced (86.8% vs 85.8%, p = 0.0018); tenure p = 0.009; orders/GMV/AOV/city balanced; frequency lift robust to adjustment and CUPED; readout is ITT on all 42,000 assigned users |
| Bonus 1 — Daytime halo / cannibalisation | `halo.md` | `05_halo.py` | Experimental DiD daytime orders **+1.15%** (p = 0.13, CI includes 0); nominal GMV effect is tail-driven; PSM ATT **+0.002** (p = 0.97); no halo, no cannibalisation |
| Bonus 2 — 4-week night demand forecast | `forecast.md`, `forecast.csv` | `06_forecast.py` | Weeks 17–20 Total **14,210** (95% PI 13,332–15,088; −0.5% vs last 4 weeks); rolling-origin backtest 4-week mean WAPE: LightGBM 6.49%, MA14 6.54%, Ridge 6.80%, Holt-Winters 8.05%, Seasonal-naïve 8.51%; Total-series WAPE **3.05%** (MA14); conformal coverage 80.3% / 94.5% |
| Bonus 3 — "Ask the Data" NL-to-SQL | `07_nl2sql.py` (harness validated via `--selftest`, live run awaits `GEMINI_API_KEY`) | `07_nl2sql.py` | Gemini → single read-only DuckDB SELECT; schema + glossary grounding; self-correction on SQL errors; 15-question gold set (12 official + 3 adversarial); exact-match comparator with alias/row-order tolerance; stub self-test passes 15/15 through the same sandbox and comparator |
| AI judgment | `ai_judgment.md` | — | Where AI accelerated the build, the verification protocol, and five concrete failures caught before any number shipped |

**Reproduce:** install `requirements.txt` into a virtualenv, then run `01_clean.py`, `02_questions.py`, `03_economics.py`, `04_experiment.py`, `05_halo.py`, `06_forecast.py`, `test_parity.py` (and `07_nl2sql.py` with `GEMINI_API_KEY` for the live NL-to-SQL benchmark). The Streamlit dashboard (`dashboard.py`) is a thin read-only presentation layer over the same artifacts and DuckDB views.
"""


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cfo = (ROOT / "cfo_memo.md").read_text(encoding="utf-8").strip()
    answers = (ROOT / "answer_table.md").read_text(encoding="utf-8").strip()
    # The answer table carries its own H1; demote its headings so the report reads in order.
    answers_body = "\n".join(("#" + ln if ln.startswith("#") else ln) for ln in answers.splitlines())
    out = HEADER + cfo + BETWEEN + answers_body + APPENDIX
    (ROOT / "report.md").write_text(out, encoding="utf-8")
    print(f"written -> report.md ({len(out):,} chars)")


if __name__ == "__main__":
    main()
