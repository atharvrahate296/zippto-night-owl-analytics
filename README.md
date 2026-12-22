# Zippto Night Owl — Analytics, Causal Readout & Forecasting

India AI Open · Round 2 (Data Analyst — Build). Did Zippto's late-night **Night Owl** (00:00–04:00 IST, launched 28 Sep 2026) burn cash or build habit? This repo settles it with a cleaned warehouse, exact SQL ↔ Python parity, unit economics, a 42,000-user experiment readout, and three bonus models.

**Verdict in one line:** Night Owl is operational and lifts night frequency (+14.85%, p < 1e-9) but loses **₹24.36 per night order** once the fixed ₹20.6 L store-night pool is loaded — the lift is novelty (week 16 = +0.9%, p = 0.79), there is no daytime halo, and demand is flat for the next 4 weeks (14,210 orders). Recommend **Conditional-Go** (restructure footprint and pricing, gate by week 20, else sunset). See [`reports/cfo_memo.md`](reports/cfo_memo.md).

---

## Deliverables map

| What | Where | Generator |
| :--- | :--- | :--- |
| 12-question answer table (with SQL) | [`reports/answer_table.md`](reports/answer_table.md) · [`results/answers.json`](results/answers.json) | `sql/business_questions.sql` + `nightowl/questions.py` |
| CFO decision memo (1 page) | [`reports/cfo_memo.md`](reports/cfo_memo.md) | hand-written from artifacts |
| Public report (answer table + memo + method) | [`reports/report.md`](reports/report.md) | `nightowl/report.py` |
| Unit economics & margin waterfall / break-even | [`reports/economics.md`](reports/economics.md) · [`results/economics.json`](results/economics.json) | `nightowl/economics.py` |
| Causal experiment readout (A/A, ITT, novelty, subgroups) | [`reports/experiment.md`](reports/experiment.md) · [`results/experiment.json`](results/experiment.json) | `nightowl/experiment.py` |
| Bonus 1 — Daytime halo (DiD + PSM) | [`reports/halo.md`](reports/halo.md) · [`results/halo.json`](results/halo.json) | `nightowl/halo.py` |
| Bonus 2 — 4-week night demand forecast | [`reports/forecast.md`](reports/forecast.md) · [`results/forecast.csv`](results/forecast.csv) · [`results/forecast.json`](results/forecast.json) | `nightowl/forecast.py` |
| Bonus 3 — "Ask the Data" NL-to-SQL + gold benchmark | [`nightowl/nl2sql.py`](nightowl/nl2sql.py) | `nightowl/nl2sql.py` |
| AI judgment log | [`reports/ai_judgment.md`](reports/ai_judgment.md) | hand-written |
| Live dashboard (thin Streamlit shell) | [`app/dashboard.py`](app/dashboard.py) | — |
| Build log | [`CHANGELOG.md`](CHANGELOG.md) | — |

## Documentation

Reference docs live in [`docs/`](docs/README.md):

| Document | Read it for |
| :--- | :--- |
| [`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md) | Raw schemas, cleaning rules, every `orders_clean` column, warehouse objects, metric definitions and edge cases |
| [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) | How cleaning, Q1–Q12, unit economics, the experiment, halo, forecast and NL-to-SQL work; seeds and reproducibility |
| [`docs/MODEL_CARD.md`](docs/MODEL_CARD.md) | Inventory of every calculator and model: inputs, outputs, metrics, intended use, limitations |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Repository tree, data flow, module responsibilities, artifact map, extension guide |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | Decision log: judgment calls, alternatives considered, impact on numbers, open business questions |
| [`docs/TESTING.md`](docs/TESTING.md) | Verification gates, test coverage, docs-consistency checks, CI, known gaps |

## Headline numbers (all since launch, weeks 9–16, unless noted)

| # | Question | Answer |
| :--- | :--- | :--- |
| Q1 | Delivered orders after cleaning (16 weeks) | **316,981** |
| Q2 | Net GMV by city | **Bengaluru ₹3.21 Cr** > Mumbai ₹2.92 Cr > Gurugram ₹1.70 Cr > Hyderabad ₹1.68 Cr |
| Q3 | Night share of delivered orders | **16.89%** (29,343 of 173,726) |
| Q4 | AOV night vs day | **₹475.08** vs **₹575.30** |
| Q5 | On-time % night vs day | **80.31%** vs **66.58%** |
| Q6 | Contribution margin per order night vs day | **−₹24.36** vs **+₹94.88** |
| Q7 | Worst city by night CM/order | **Hyderabad −₹54.67** (Gurugram −₹53.49, Mumbai −₹12.34, Bengaluru −₹4.69) |
| Q8 | Night repeat rate (≥ 2 night orders) | **85.72%** (7,687 of 8,968) |
| Q9 | Refund rate night vs day | **2.72%** vs **1.81%** |
| Q10 | Duplicate order rows removed | **3,702** |
| Q11 | Raw rows stamped in UTC | **102,224** |
| Q12 | Night orders per assigned user (ITT) | **0.7467 free_delivery vs 0.6501 control → +14.85% lift** |

**Bonus models at a glance**

- **Halo:** experimental DiD on daytime orders/user **+1.15% (p = 0.13, 95% CI includes 0)**; PSM ATT **+0.002 (p = 0.97)** → no daytime halo and no cannibalisation; night lift is incremental.
- **Forecast:** 4-week total **14,210 night orders** (80% PI 13,763–14,657; 95% PI 13,322–15,098; −0.49% vs last 4 weeks; by city: Bengaluru 4,895, Mumbai 4,455, Gurugram 2,584, Hyderabad 2,416). 4-week rolling-origin backtest mean WAPE: LightGBM **6.49%**, MA14 6.54%, Ridge 6.80%, Holt-Winters 8.05%, Seasonal-naïve 8.51%; Total-series WAPE **3.05%**. Per-series production model by lowest backtest WAPE: Ridge (Bengaluru), LightGBM (Mumbai, Gurugram), MA14 (Hyderabad, Total). Conformal coverage: 80% PI → 80.0%, 95% PI → 94.5%.
- **NL-to-SQL:** schema-grounded Gemini → single read-only DuckDB SELECT, self-correcting on SQL errors, 15-question gold set (12 official + 3 adversarial), alias-aware exact-match comparator. The harness is validated with `python -m nightowl.nl2sql --selftest` (stub generator: 15/15 through the same sandbox, comparator and scoring path). **No live Gemini benchmark is included in this commit** — no API key was available, so `nl2sql.*` is intentionally absent rather than populated with stub numbers; run `python -m nightowl.nl2sql` with `GEMINI_API_KEY` to generate `reports/nl2sql.md` and `results/nl2sql.json`.

## Repository layout

```text
.
├── README.md · CHANGELOG.md · requirements.txt · .gitignore · pyproject.toml
├── context.md · questions.md · implementation_plan.md  # problem spec, verbatim questions, original plan
├── docs/                     # reference documentation (index: docs/README.md)
│   ├── README.md · DATA_DICTIONARY.md · METHODOLOGY.md · MODEL_CARD.md
│   └── ARCHITECTURE.md · DECISIONS.md · TESTING.md
├── data/
│   ├── raw/                  # immutable inputs, tracked: orders.csv, customers.csv, stores.csv, riders.csv,
│   │                         #   experiment_assignment.csv, cost_sheet.json, cost_rider_by_hour.csv
│   └── processed/            # generated, gitignored: zippto.duckdb, orders_clean.parquet, audit + profile JSON
├── sql/
│   ├── clean_orders.sql      # canonical cleaning views (orders_clean_sql, v_margin_lines, store_night_spine, dims)
│   └── business_questions.sql # Q1–Q12 as views q01..q12 + q12_lift
├── nightowl/                 # analysis package (run as `python -m nightowl.<module>`)
│   ├── config.py             # paths, constants, cost sheet loader, DuckDB connection
│   ├── profile.py            # re-derives every raw-data fact in context.md
│   ├── clean.py              # pandas cleaning + SQL↔Python cell parity + audit, promotes orders_clean
│   ├── questions.py          # pandas twin of Q1–Q12, parity gate, writes reports/ + results/
│   ├── economics.py          # margin waterfall, hour bands, city night table, break-even, SQL cross-check
│   ├── experiment.py         # A/A balance, ITT + bootstrap, OLS/Poisson novelty, subgroups, adjusted ITT/CUPED
│   ├── halo.py               # Bonus 1: experimental DiD + robustness + 1:1 caliper PSM
│   ├── forecast.py           # Bonus 2: rolling-origin backtest (5 models × 5 series), conformal PIs
│   ├── nl2sql.py             # Bonus 3: schema-grounded NL-to-SQL, read-only sandbox, 15-question gold eval
│   ├── report.py             # composes reports/report.md from the memo + answer table
│   └── run_pipeline.py       # runs the whole pipeline in order
├── app/
│   └── dashboard.py          # thin Streamlit app (reads reports/ + results/ + read-only DuckDB)
├── tests/
│   ├── test_parity.py        # pytest gate: audit, cleaning parity, raw facts, Parquet ↔ DuckDB, Q1–Q12
│   └── test_docs.py          # docs contract: curated numbers ↔ results/*.json, links, commands, index
├── reports/                  # human-readable markdown (curated + generated)
│   ├── answer_table.md · cfo_memo.md · ai_judgment.md · economics.md
│   ├── experiment.md · halo.md · forecast.md · report.md
└── results/                  # machine-readable outputs (JSON / CSV)
    ├── answers.json · economics.json · experiment.json · halo.json
    └── forecast.json · forecast.csv
```

## Reproduce from scratch

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt

# Full pipeline (profile -> clean -> questions -> economics -> experiment -> halo -> forecast -> report):
.\.venv\Scripts\python.exe -m nightowl.run_pipeline

# Or run steps individually:
.\.venv\Scripts\python.exe -m nightowl.profile       # raw facts vs context.md
.\.venv\Scripts\python.exe -m nightowl.clean         # clean + parity -> data/processed/zippto.duckdb
.\.venv\Scripts\python.exe -m nightowl.questions     # Q1–Q12 parity -> reports/answer_table.md, results/answers.json
.\.venv\Scripts\python.exe -m nightowl.economics     # -> reports/economics.md, results/economics.json
.\.venv\Scripts\python.exe -m nightowl.experiment    # -> reports/experiment.md, results/experiment.json   (~25 s)
.\.venv\Scripts\python.exe -m nightowl.halo          # -> reports/halo.md, results/halo.json
.\.venv\Scripts\python.exe -m nightowl.forecast      # -> reports/forecast.md, results/forecast.json/.csv
.\.venv\Scripts\python.exe -m nightowl.report        # -> reports/report.md

# Tests (all: parity + docs contract):
.\.venv\Scripts\python.exe -m pytest -q

# Bonus 3 (live Gemini; needs an API key):
$env:GEMINI_API_KEY = "..."
.\.venv\Scripts\python.exe -m nightowl.nl2sql           # -> reports/nl2sql.md, results/nl2sql.json
.\.venv\Scripts\python.exe -m nightowl.nl2sql --selftest  # validate harness with a stub generator (no key)

# Dashboard:
.\.venv\Scripts\streamlit.exe run app/dashboard.py
```

`nightowl.clean` must run before the later modules (it creates `data/processed/zippto.duckdb`). The Streamlit app rebuilds the warehouse automatically on first run if the database is missing; on Streamlit Community Cloud set the main file path to `app/dashboard.py`.

## Key methodology decisions (identical in both engines unless noted)

1. **Order of cleaning:** parse IST (`legacy_pos` UTC `Z` +05:30; `app` already IST) → canonicalise 13 city spellings to 4 → **deduplicate first** (one row per `order_id`; keep latest `created_at_ist`, tie-break `app` < `legacy_pos`) → link refunds (`order_id` minus `-R` → `parent_order_id`) → drop `is_test` (900 rows left after dedup, 17 test rows were duplicates) → derive `hour_ist`, `is_night`, `is_since_launch`, `week_num`, `is_on_time`.
2. **Refund time inheritance:** refund rows carry the parent order's `effective_ts_ist`, so `hour_ist` / `is_night` / `is_since_launch` / `week_num` are inherited from the parent, not re-derived from the refund's own timestamp.
3. **Night store cost pool:** ₹2,300 × 16 night-enabled stores × 56 nights = **₹2,060,800**, built from a complete `store_night_spine` (896 rows), all allocated to the night window — including any zero-order store-night (city split: 4 stores × 56 nights = 224 store-nights × ₹2,300 = ₹515,200 per city).
4. **Contribution margin:** `net_revenue = 0.22 × (gmv − discount) + delivery_fee` (refund rows negative), minus `rider_cost(hour_ist)` (₹58 night, ₹42 shoulder, ₹34 day), minus packaging ₹7, minus allocated night store cost.
5. **Experiment:** ITT with the full 42,000 assigned-user denominator (21,098 free_delivery / 20,902 control); refunds attach to parent customers; bootstrap = 10,000 user-level resamples, seed 42; A/A imbalance is reported honestly and addressed with regression-adjusted OLS and CUPED.
6. **Forecast:** 56 days × 5 series (4 cities + Total); origins at day 28/35/42/49; 28-day horizon; split-conformal intervals from backtest absolute residuals, bucketed by horizon week; model per series chosen by lowest backtest WAPE only (no tuning on holdout).

Full problem specification: [`context.md`](context.md) · verbatim questions: [`questions.md`](questions.md) · original plan (pre-restructure; see layout above for the as-built tree): [`implementation_plan.md`](implementation_plan.md).

## Known limitations

- 56 days of history per series is short; shallow LightGBM/Ridge tie the 14-day moving average and were configured for small-sample stability, not tuned on the holdout.
- Pre-launch randomisation shows a small any-order-rate imbalance (86.8% vs 85.8%); headline frequency lift is unchanged under OLS (+14.91%) and CUPED (+14.86%).
- PSM is observational and reported only as a contrast to the experiment.
- NL-to-SQL accuracy depends on the model and the business glossary; the 15-question gold set is small and adversarial cases were authored by us.
- The night store cost is treated as a fixed pool for contribution margin; it is a nightly binary decision, so savings require actually switching stores off at night.
