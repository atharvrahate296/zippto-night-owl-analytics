# Zippto Night Owl — Analytics, Causal Inference & Demand Forecasting

**India AI Open · Round 2 (Data Analyst — Build)**

Did Zippto's late-night **Night Owl** pilot (00:00–04:00 IST, launched 28 September 2026) burn cash or build habit? This repository answers that with a cleaned DuckDB warehouse, exact SQL ↔ Python parity, fully-loaded unit economics, a 42,000-user causal experiment readout, and three bonus models (daytime halo, 4-week demand forecast, NL-to-SQL).

> **Recommendation: Conditional-Go.** Night Owl creates genuine incremental night demand (frequency **+14.85%**, p < 1e-9) but loses **₹24.36 per night order** once the fixed ₹20.6 L store-night pool is loaded. The lift is novelty (week 16: +0.9%, p = 0.79), there is no daytime halo, and demand is flat for the next 4 weeks (14,210 orders). Restructure the footprint and pricing, gate at week 20, otherwise sunset. Full memo: [`reports/cfo_memo.md`](reports/cfo_memo.md).

| | |
| :--- | :--- |
| **Verdict** | Conditional-Go — halve the night-store footprint, replace blanket free delivery with targeted / minimum-basket waivers, gate at week 20 |
| **Data** | 340,249 raw orders → 335,647 cleaned rows, 4 cities, 16 weeks (weeks 9–16 since launch) |
| **Experiment** | 42,000 assigned users: 21,098 `free_delivery` vs 20,902 `control`, intent-to-treat |
| **Stack** | Python 3.11 · DuckDB · pandas · statsmodels · scikit-learn · LightGBM · Streamlit (uv lockfile for fresh clones) |
| **Quality gates** | SQL ≡ Python parity on cleaning + Q1–Q12 · 11 pytest checks · docs and reports scope contract · CI |
| **Public report** | [`reports/report.md`](reports/report.md) (CFO memo + answer table + method appendix) |

---

## Table of contents

1. [Headline results](#headline-results)
2. [Bonus models](#bonus-models)
3. [Deliverables map](#deliverables-map)
4. [Quick start](#quick-start)
5. [Repository layout](#repository-layout)
6. [Methodology decisions](#methodology-decisions)
7. [Documentation](#documentation)
8. [Verification](#verification)
9. [Limitations and notes](#limitations-and-notes)

---

## Headline results

All figures are since launch (weeks 9–16, 28 Sep – 22 Nov 2026) unless noted. Every number below is computed by the repository and checked against `results/*.json` by the test suite.

| # | Question | Answer |
| :---: | :--- | :--- |
| Q1 | Delivered orders after cleaning (all 16 weeks) | **316,981** |
| Q2 | Net GMV by city since launch | **Bengaluru ₹3.21 Cr** > Mumbai ₹2.92 Cr > Gurugram ₹1.70 Cr > Hyderabad ₹1.68 Cr |
| Q3 | Night share of delivered orders | **16.89%** (29,343 of 173,726) |
| Q4 | AOV — night vs day | **₹475.08** vs **₹575.30** |
| Q5 | On-time % — night vs day | **80.31%** vs **66.58%** |
| Q6 | Contribution margin per order — night vs day | **−₹24.36** vs **+₹94.88** |
| Q7 | Worst city by night contribution margin per order | **Hyderabad −₹54.67** (Gurugram −₹53.49, Mumbai −₹12.34, Bengaluru −₹4.69) |
| Q8 | Night repeat rate (≥ 2 night orders) | **85.72%** (7,687 of 8,968) |
| Q9 | Refund rate — night vs day | **2.72%** vs **1.81%** |
| Q10 | Duplicate order rows removed | **3,702** |
| Q11 | Raw rows stamped in UTC (`legacy_pos`) | **102,224** |
| Q12 | Night orders per assigned user (ITT) | **0.7467 free_delivery vs 0.6501 control → +14.85% lift** |

**Unit economics in one paragraph.** Night generated ₹13.94 M GMV and ₹3.25 M net revenue from 29,343 delivered orders, but the full ₹2,060,800 fixed store-night pool (16 stores × 56 nights × ₹2,300 = 896 store-nights) turns a positive **+₹45.87/order** variable contribution into **−₹714,893 total contribution margin**. Break-even needs **50.14 orders/store-night** (actual 32.75), an AOV of ₹588.40 (actual ₹475.08), or a delivery fee of ₹35.94 (actual ₹11.58). Only Bengaluru (−₹4.69/order) and Mumbai (−₹12.34) are close; Gurugram and Hyderabad lose ~₹54 per night order.

## Bonus models

| Bonus | Result | Evidence |
| :--- | :--- | :--- |
| **1 — Daytime halo & cannibalisation** | **No halo, no cannibalisation.** Experimental DiD on daytime orders/user **+1.15% (p = 0.13, 95% CI includes 0)**; PSM ATT **+0.002 (p = 0.97)** → night demand is incremental. The nominal daytime-GMV effect (+₹38.53, p = 0.018) is tail-driven and ruled out by robustness checks (winsorising, drop-top-100, log1p). | [`reports/halo.md`](reports/halo.md) · [`results/halo.json`](results/halo.json) |
| **2 — 4-week night demand forecast** | Weeks 17–20 total **14,210 night orders** (80% PI 13,763–14,657; 95% PI 13,322–15,098; **−0.49%** vs last 4 weeks; by city: Bengaluru 4,895, Mumbai 4,455, Gurugram 2,584, Hyderabad 2,416). 4-week rolling-origin mean WAPE: LightGBM **6.49%**, MA14 6.54%, Ridge 6.80%, Holt-Winters 8.05%, Seasonal-naïve 8.51%; Total-series WAPE **3.05%**. Per-series production model by lowest backtest WAPE: Ridge (Bengaluru), LightGBM (Mumbai, Gurugram), MA14 (Hyderabad, Total). Conformal coverage: 80% PI → 80.0%, 95% PI → 94.5%. | [`reports/forecast.md`](reports/forecast.md) · [`results/forecast.csv`](results/forecast.csv) · [`results/forecast.json`](results/forecast.json) |
| **3 — "Ask the Data" NL-to-SQL** | Schema-grounded Gemini → single read-only DuckDB `SELECT`, self-correcting on SQL errors, 15-question gold set (12 official + 3 adversarial), alias-aware, row-order-insensitive comparator. Harness validated with `uv run python -m nightowl.nl2sql --selftest` (stub generator: **15/15** through the same sandbox, comparator and scoring path). **No live Gemini benchmark is shipped** — no API key was available, so `nl2sql.*` outputs are intentionally absent rather than filled with stub numbers. | [`nightowl/nl2sql.py`](nightowl/nl2sql.py) |

## Deliverables map

| Deliverable | Location | Produced by |
| :--- | :--- | :--- |
| 12-question answer table with SQL | [`reports/answer_table.md`](reports/answer_table.md) · [`results/answers.json`](results/answers.json) | `sql/business_questions.sql` + `nightowl/questions.py` |
| CFO decision memo (1 page) | [`reports/cfo_memo.md`](reports/cfo_memo.md) | curated from artifacts |
| Public report (memo + answer table + method) | [`reports/report.md`](reports/report.md) | `nightowl/report.py` |
| Unit economics, margin waterfall, break-even | [`reports/economics.md`](reports/economics.md) · [`results/economics.json`](results/economics.json) | `nightowl/economics.py` |
| Experiment readout (A/A, ITT, novelty, subgroups, OLS/CUPED) | [`reports/experiment.md`](reports/experiment.md) · [`results/experiment.json`](results/experiment.json) | `nightowl/experiment.py` |
| Bonus 1 — daytime halo (DiD + PSM) | [`reports/halo.md`](reports/halo.md) · [`results/halo.json`](results/halo.json) | `nightowl/halo.py` |
| Bonus 2 — 4-week forecast (backtest, intervals) | [`reports/forecast.md`](reports/forecast.md) · [`results/forecast.csv`](results/forecast.csv) · [`results/forecast.json`](results/forecast.json) | `nightowl/forecast.py` |
| Bonus 3 — NL-to-SQL harness | [`nightowl/nl2sql.py`](nightowl/nl2sql.py) | — |
| Official problem statement (verbatim) | [`docs/problem_statement.md`](docs/problem_statement.md) | final brief as published |
| Methodology and verification reference | [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) | supporting reference for M1–M4 and walkthrough |
| AI judgment log | [`reports/ai_judgment.md`](reports/ai_judgment.md) | curated |
| Dashboard (thin Streamlit presentation layer) | [`app/dashboard.py`](app/dashboard.py) | — |
| Build log | [`CHANGELOG.md`](CHANGELOG.md) | — |

---

## Quick start

### This workspace (pre-provisioned `env/`)

All dependencies are already installed in `env/` (Python 3.11). Use that interpreter directly — do not create or recreate `.venv/`, and avoid bare `uv sync` / `uv run` here because `uv` expects `.venv/` (if you do use uv, set `UV_PROJECT_ENVIRONMENT=env` first).

**Whole pipeline from one file:**

```powershell
.\env\Scripts\python.exe run.py
```

`run.py` switches to the repository root, runs `profile → clean → questions → economics → experiment → halo → forecast → report`, and writes every artifact. Optional flags: `--no-profile`, `--only report`, `--skip experiment,halo`. A plain `python run.py` also works when that Python has the dependencies, or automatically re-executes with `env/` (or `.venv/`) if present.

**Tests, harness, dashboard:**

```powershell
.\env\Scripts\python.exe -m pytest -q                            # 11 tests: 6 parity/invariant + 5 docs-contract
.\env\Scripts\python.exe -m nightowl.nl2sql --selftest          # stub generator, 15/15, writes nothing
.\env\Scripts\python.exe -m streamlit run app/dashboard.py      # local dashboard at http://localhost:8501
```

No API key is required for the core pipeline, tests or dashboard; Gemini is optional for a live NL-to-SQL benchmark. Streamlit Community Cloud installs from `requirements.txt` (kept in sync with `pyproject.toml` / `uv.lock`).

### Fresh clone (uv install path)

**Prerequisites:** [uv](https://docs.astral.sh/uv/), Git, and PowerShell or a POSIX shell. uv provisions Python 3.11+, creates `.venv/` and installs every pinned dependency — no manual virtualenv, pip or conda setup is needed.

**1. Install uv**

**Windows (PowerShell)**

```powershell
winget install --id=astral-sh.uv -e
# Alternative if winget is unavailable:
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**macOS / Linux**

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
# or: brew install uv
```

Open a new terminal after installing so `uv` is on `PATH`, then confirm with `uv --version`.

**2. Clone and install**

```powershell
git clone https://github.com/atharvrahate296/zippto-night-owl-analytics.git
cd zippto-night-owl-analytics
uv sync
```

`uv sync` reads `pyproject.toml` and `uv.lock`, downloads Python 3.11 if necessary, creates `.venv/` and installs every pinned dependency. Re-run `uv sync` after pulling changes.

**3. Reproduce everything**

```powershell
uv run python run.py
# equivalent: uv run python -m nightowl.run_pipeline
```

Expected wall-clock on a laptop is about 1.5–2 minutes (the experiment bootstrap is the slowest step at ~25 s). All commands run from the repository root. `nightowl.clean` must run before any analysis module: it builds the canonical warehouse (`data/processed/zippto.duckdb`) and Parquet export. On this workspace's `env/` setup, replace `uv run python` with `.\env\Scripts\python.exe` in every command below.

**4. Run individual modules**

| Command | What it does | Writes |
| :--- | :--- | :--- |
| `python -m nightowl.profile` | Re-derives every raw-data fact in `context.md` (13 checks) | `data/processed/raw_profile.json` |
| `python -m nightowl.clean` | Runs DuckDB + pandas cleaning, cell-by-cell parity gate, audit; promotes `orders_clean` | `data/processed/zippto.duckdb`, `orders_clean.parquet`, `cleaning_audit.json` |
| `python -m nightowl.questions` | Answers Q1–Q12 in SQL and pandas, asserts parity | `reports/answer_table.md`, `results/answers.json` |
| `python -m nightowl.economics` | Margin waterfall, hour bands, city night P&Ls, break-even, SQL cross-check | `reports/economics.md`, `results/economics.json` |
| `python -m nightowl.experiment` | A/A balance, ITT effects, bootstrap CIs, adjusted OLS/CUPED, subgroups, novelty decay | `reports/experiment.md`, `results/experiment.json` |
| `python -m nightowl.halo` | Experimental DiD + robustness checks + 1:1 caliper PSM | `reports/halo.md`, `results/halo.json` |
| `python -m nightowl.forecast` | Rolling-origin backtest (5 models × 5 series), conformal intervals, 4-week forecast | `reports/forecast.md`, `results/forecast.json`, `results/forecast.csv` |
| `python -m nightowl.report` | Composes the public report from the memo + answer table | `reports/report.md` |

(With `env/`, prefix each command with `.\env\Scripts\python.exe`; in a uv clone, prefix with `uv run`.)

### Dashboard

```powershell
.\env\Scripts\python.exe -m streamlit run app/dashboard.py
# uv clone: uv run streamlit run app/dashboard.py
```

Then open the local URL Streamlit prints (typically `http://localhost:8501`). The dashboard is a thin presentation layer: headline numbers come from `results/*.json` and `reports/`, while city / week / day-part / experiment filters query `orders_clean` read-only. If `data/processed/zippto.duckdb` is missing on a fresh clone, the app rebuilds it automatically with `python -m nightowl.clean` on first load. The "Ask the Data" tab uses live Gemini when a key is configured and otherwise falls back to offline reference SQL.

**Deploy on Streamlit Community Cloud (optional):** create an app from `atharvrahate296/zippto-night-owl-analytics`, branch `main`, **main file path `app/dashboard.py`**. Add `GEMINI_API_KEY` under app secrets only if you want the live NL-to-SQL tab; everything else works without it. Streamlit Cloud installs from `requirements.txt` (kept in sync with `pyproject.toml` / `uv.lock`).

### Optional: live NL-to-SQL benchmark

**Windows (PowerShell)**

```powershell
$env:GEMINI_API_KEY = "your-key"
.\env\Scripts\python.exe -m nightowl.nl2sql
```

**macOS / Linux**

```bash
export GEMINI_API_KEY="your-key"
uv run python -m nightowl.nl2sql
```

This runs the 15-question gold set against Gemini and writes `reports/nl2sql.md` and `results/nl2sql.json`. The model defaults to `gemini-2.5-flash` with fallbacks to `gemini-2.0-flash` and `gemini-2.5-pro`; override with `GEMINI_MODEL`. Without a key the rest of the project is unaffected; no live benchmark output is shipped.

---

## Repository layout

```text
.
├── README.md · CHANGELOG.md · LICENSE.md · pyproject.toml · uv.lock · requirements.txt · .gitignore
├── run.py                    # one-file pipeline entry point (`python run.py`)
├── context.md · questions.md · implementation_plan.md  # problem spec, verbatim questions, original plan
├── .github/workflows/ci.yml  # CI: profile → clean → questions → pytest → nl2sql selftest
├── docs/                     # submission documentation (kept to two files)
│   ├── problem_statement.md  # official problem statement, verbatim
│   └── METHODOLOGY.md        # cleaning, margin, experiment, bonus methods + verification gates
├── data/
│   ├── raw/                  # tracked immutable inputs: orders.csv, customers.csv, stores.csv,
│   │                         #   riders.csv, experiment_assignment.csv, cost_sheet.json, cost_rider_by_hour.csv
│   └── processed/            # gitignored build products: zippto.duckdb, orders_clean.parquet, audit + profile JSON
├── sql/
│   ├── clean_orders.sql      # cleaning views: orders_clean_sql, v_margin_lines, store_night_spine, dims
│   └── business_questions.sql # Q1–Q12 as views q01..q12 + q12_lift
├── nightowl/                 # importable analysis package (run as `python -m nightowl.<module>`)
│   ├── config.py             # paths, constants, cost-sheet loader, DuckDB connection
│   ├── profile.py            # raw-data reconciliation against context.md
│   ├── clean.py              # pandas cleaning + SQL↔Python parity + audit, promotes orders_clean
│   ├── questions.py          # pandas twin of Q1–Q12, parity gate, report/result writers
│   ├── economics.py          # margin waterfall, hour bands, city night P&L, break-even, SQL cross-check
│   ├── experiment.py         # A/A balance, ITT + bootstrap, OLS/Poisson novelty, subgroups, OLS/CUPED
│   ├── halo.py               # Bonus 1: experimental DiD + robustness + 1:1 caliper PSM
│   ├── forecast.py           # Bonus 2: rolling-origin backtest (5 models × 5 series), conformal PIs
│   ├── nl2sql.py             # Bonus 3: schema-grounded NL-to-SQL, read-only sandbox, 15-question gold eval
│   ├── report.py             # composes reports/report.md from memo + answer table
│   └── run_pipeline.py       # runs the pipeline in order
├── app/
│   └── dashboard.py          # Streamlit dashboard (reads results/ + reports/ + read-only DuckDB)
├── tests/
│   ├── test_parity.py        # audit checks, cleaning parity, raw facts, Parquet ↔ DuckDB, Q1–Q12 invariants
│   └── test_docs.py          # docs contract: curated numbers ↔ results/*.json, links, commands
├── reports/                  # human-readable markdown (curated + generated)
│   ├── answer_table.md · cfo_memo.md · ai_judgment.md · economics.md
│   ├── experiment.md · halo.md · forecast.md · report.md
└── results/                  # machine-readable outputs (tracked contract)
    ├── answers.json · economics.json · experiment.json · halo.json
    └── forecast.json · forecast.csv
```

Generated files (`data/processed/`, `reports/economics.md`, `experiment.md`, `halo.md`, `forecast.md`, `answer_table.md`, `report.md`, and `results/*`) are reproduced by the pipeline; `data/raw/` is never modified.

---

## Methodology decisions

Full rationale and alternatives are in [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md); the short version:

1. **Cleaning order.** Parse IST (`legacy_pos` UTC `Z` +05:30; `app` already IST) → canonicalise 13 city spellings to 4 → **deduplicate first** (one row per `order_id`; keep latest `created_at_ist`, tie-break `app` before `legacy_pos`) → link refunds (`order_id` minus `-R` → `parent_order_id`) → drop `is_test` (900 rows left after dedup; 17 test rows were duplicates) → derive `hour_ist`, `is_night`, `is_since_launch`, `week_num`, `is_on_time`.
2. **Refund time inheritance.** Refund rows carry the parent order's `effective_ts_ist`, so `hour_ist` / `is_night` / `is_since_launch` / `week_num` are inherited from the parent, not re-derived from the refund's own timestamp.
3. **Night store cost pool.** ₹2,300 × 16 night-enabled stores × 56 nights = **₹2,060,800**, built from a complete `store_night_spine` (896 rows) and allocated entirely to the night window, including any zero-order store-night (city split: 224 store-nights × ₹2,300 = ₹515,200 per city).
4. **Contribution margin.** `net_revenue = 0.22 × (gmv − discount) + delivery_fee` (negative on refund rows), minus `rider_cost(hour_ist)` (₹58 night, ₹42 shoulder, ₹34 day), minus ₹7 packaging, minus allocated night store cost.
5. **Experiment.** ITT with the full 42,000 assigned-user denominator (21,098 `free_delivery` / 20,902 `control`); refunds attach to parent customers; bootstrap = 10,000 user-level resamples, seed 42; the pre-launch A/A imbalance is reported openly and addressed with regression-adjusted OLS and CUPED (+14.91% / +14.86% vs raw +14.85%).
6. **Forecast.** 56 days × 5 series (4 cities + Total); rolling origins at day 28/35/42/49; 28-day horizon; split-conformal intervals from backtest absolute residuals, bucketed by horizon week; per-series model selected by lowest backtest WAPE only (no tuning on holdout).

Full problem specification: [`docs/problem_statement.md`](docs/problem_statement.md) (verbatim official brief) · [`context.md`](context.md) (annotated specification) · verbatim questions: [`questions.md`](questions.md) · original working plan (historical; see layout above for the as-built tree): [`implementation_plan.md`](implementation_plan.md).

## Documentation

The `docs/` folder is intentionally limited to the two submission-essential documents:

The codebase keeps module docstrings to a few lines (purpose, run command, outputs) and comments only where the reasoning is non-obvious (e.g. refund time inheritance, dedupe tie-break, nullable on-time handling).

| Document | Read it for |
| :--- | :--- |
| [`docs/problem_statement.md`](docs/problem_statement.md) | The official Zippto Night Owl problem statement, preserved word-for-word from the competition page (overview, 12 questions, submission requirements, M1–M7, bonus and evaluation checklist) |
| [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) | Supporting reference for the walkthrough: data-quality ledger, cleaning and parity gate, Q1–Q12, unit-economics formula, experiment validity threats, bonus models, reproducibility and verification gates |

## Verification

Commands below use the workspace `env/`; in a fresh uv clone use `uv run python …` / `uv run pytest -q` instead.

| Gate | Command | Expected |
| :--- | :--- | :--- |
| Raw reconciliation | `.\env\Scripts\python.exe -m nightowl.profile` | 13/13 checks pass (`ALL CHECKS PASS: True`) |
| Cleaning + parity | `.\env\Scripts\python.exe -m nightowl.clean` | 335,647 rows × 23 columns identical in DuckDB and pandas; 20/20 audit checks pass |
| Q1–Q12 parity | `.\env\Scripts\python.exe -m nightowl.questions` | 13/13 result sets match (`ALL PARITY PASS: True`) |
| Economics cross-check | `.\env\Scripts\python.exe -m nightowl.economics` | Hour-band SQL equals pandas (`sql_cross_check_pass: true`) |
| Tests | `.\env\Scripts\python.exe -m pytest -q` | 11 passed (6 parity + 5 docs/reports contract) |
| Reports scope | `.\env\Scripts\python.exe -m pytest -q tests/test_docs.py` | `reports/` contains only the 8 scoped Markdown deliverables (plus optional live `nl2sql.md`) |
| NL-to-SQL harness | `.\env\Scripts\python.exe -m nightowl.nl2sql --selftest` | 15/15 exact matches, no files written |
| CI | GitHub Actions (`.github/workflows/ci.yml`) | `uv sync --frozen` → profile → clean → questions → pytest → selftest on push / PR to `main` |

Details and known gaps: [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md#10-verification-gates).

## Limitations and notes

- **Short history.** 56 days per forecast series is short; shallow LightGBM/Ridge tie the 14-day moving average and were configured for small-sample stability, not tuned on the holdout.
- **Experiment imbalance.** Pre-launch randomisation shows a small any-order-rate imbalance (86.8% vs 85.8%); the headline frequency lift is unchanged under OLS (+14.91%) and CUPED (+14.86%).
- **Halo evidence.** PSM is observational and reported only as a contrast to the randomised DiD experiment.
- **NL-to-SQL scope.** Accuracy depends on the model and the business glossary; the 15-question gold set is small, and the adversarial cases were authored by the project team. No live benchmark numbers are shipped.
- **Cost assumptions.** Contribution margin treats the night store cost as a fixed nightly pool; savings require actually switching stores off at night. The 22% goods margin, ₹7 packaging and rider rates come from `data/raw/cost_sheet.json` and `cost_rider_by_hour.csv`, not accounting actuals.
- **Data provenance.** The raw dataset is the provided Zippto Night Owl v1.1 extract; see [`data/raw/README.md`](data/raw/README.md). Analyses are decision support for the pilot, not automated pricing or operational control.

## License

MIT — see [`LICENSE.md`](LICENSE.md).
