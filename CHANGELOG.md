# Changelog

All work was built in a single working session on **22 December 2026** (deadline 27 Dec 2026, 11:59 PM IST). The log below is organised by build phase in commit order; every phase ends with a green verification gate.

## Phase 0 — Foundation
- Verified the raw dataset against `context.md` with `nightowl/profile.py`: 340,249 raw rows, 238,025 `app` / 102,224 `legacy_pos` (UTC), status counts 321,328 / 10,128 / 8,793, 917 test rows, 336,547 unique `order_id`s, 3,702 duplicate IDs (1,133 exact, 2,569 dirty), 13 city spellings, 16 night-enabled stores, 42,000 assigned users (21,098 / 20,902).
- Flattened the repo to a root-level layout (scripts are numbered in run order) and pinned `requirements.txt`.

## Phase 1 — Cleaning & parity (M1)
- `sql/clean_orders.sql` (DuckDB) and `nightowl/clean.py` (pandas): IST parsing, city canonicalisation, dedup-first, refund linkage via `parent_order_id`, test removal, derived time/window/week/on-time columns.
- Cell-by-cell parity across all **335,647 cleaned rows × 23 columns**: PASS. Canonical `orders_clean` promoted from the SQL engine to DuckDB + Parquet.
- Audit: 3,702 duplicate rows removed, 900 test rows removed after dedup (917 raw), 102,224 UTC rows converted, 4 canonical cities, 29,343 night delivered orders since launch, `week_num` 1–16.

## Phase 2 — Unit economics & the 12 questions (M2, M3)
- `sql/business_questions.sql` + `nightowl/questions.py`: all 12 questions computed twice (SQL views `q01..q12`, `q12_lift` vs independent pandas); 13/13 parity PASS; generated `reports/answer_table.md` and `results/answers.json`.
- `nightowl/economics.py`: full margin waterfall night vs day, hour bands (00–04, 04–06, 06–22, 22–24), city night P&Ls, break-even sensitivity by city and pooled, store-night spine (16 × 56 = 896 store-nights, ₹2,060,800 pool); SQL cross-check PASS.
- Renamed the generated answer document to `reports/answer_table.md` to match the plan.

## Phase 3 — Experiment readout (M4)
- `nightowl/experiment.py`: A/A balance on pre-launch weeks 1–8; ITT effects (conversion, frequency, AOV, CM/order, CM/assigned user) with 10,000-resample bootstrap CIs and Welch/Mann-Whitney tests; regression-adjusted OLS and CUPED robustness; city and tenure subgroup lifts; weekly novelty decay with Poisson log-ratio CIs plus OLS/Poisson interaction tests.
- Documented the pre-launch any-order-rate imbalance honestly; headline +14.85% frequency lift confirmed by adjusted (+14.91%) and CUPED (+14.86%) estimates.

## Phase 4 — Bonus models
- **Bonus 1 (`nightowl/halo.py`):** experimental DiD on daytime orders/GMV/any-day/all orders with bootstrap CIs, winsorising / drop-top-100 / log1p robustness, and a 1:1 caliper PSM contrast (AUC 0.51, 7,773 pairs, all |SMD| < 0.02). Verdict: no daytime halo, no cannibalisation.
- **Bonus 2 (`nightowl/forecast.py`):** 56 days × 5 series (4 cities + Total), rolling origins at days 28/35/42/49, 28-day horizon, five model families (Seasonal-naïve, MA14, Holt-Winters damped, Ridge, LightGBM), WAPE/MAE/RMSE/sMAPE leaderboards, per-series selection by backtest WAPE, split-conformal 80%/95% intervals with empirical coverage (80.0% / 94.5%). Ridge/ML feature sets were revised after the backtest exposed trend-extrapolation bias; shallow LightGBM/MA14 tie at the top, and per-series selection picks Ridge (Bengaluru), LightGBM (Mumbai, Gurugram), MA14 (Hyderabad, Total).
- **Bonus 3 (`nightowl/nl2sql.py`):** schema- and glossary-grounded Gemini SQL generator, read-only DuckDB sandbox (single SELECT/WITH, DDL/DML and file readers blocked, row cap), up to 2 error-driven retries, 15-question gold set (12 official + 3 adversarial), alias-aware, row-order-insensitive comparator; `--selftest` stub passes 15/15 through the same harness.

## Phase 5 — Decision documents, dashboard, packaging (M5, M6, M7)
- `reports/cfo_memo.md` (Conditional-Go recommendation with quantified gates and risks), `reports/ai_judgment.md` (AI acceleration, verification protocol, five concrete failures caught), `reports/report.md` (composed public report: answer table + memo + method appendix).
- `app/dashboard.py`: thin Streamlit app with city/week/day-part/experiment filters, the 12 answers, margin, experiment + novelty, halo, forecast with intervals, and an "Ask the Data" tab that uses live Gemini when a key is configured and falls back to reference SQL otherwise. Rebuilds the DuckDB warehouse on first run if absent.
- `tests/test_parity.py`: pytest gate covering audit checks, cleaning parity, raw facts, Parquet ↔ DuckDB parity, Q1–Q12 parity + spot-checked headline cells, and the 896-row ₹2,060,800 store-night pool.
- `README.md`: deliverable map, headline numbers, layout, reproduce steps, methodology decisions, limitations.
- Fixed the `nightowl/profile.py` reconciliation lookup so all 13 raw-fact checks resolve and print `ALL CHECKS PASS: True` (previously `app_rows` and the three status checks read the wrong nested keys and reported `None`).
- Pushed to GitHub (`origin/main`). At the user's direction the live Gemini NL-to-SQL run was skipped (no API key available); the harness is validated with `--selftest` and no `nl2sql.*` result files are shipped, so no stub numbers can be mistaken for model results.

## Phase 6 — Repository restructure
- Moved to a conventional layout: raw inputs `data/raw/` (formerly `dataset/`), generated warehouse in `data/processed/` (gitignored), SQL in `sql/` (`clean_orders.sql`, `business_questions.sql`), analysis code in the importable `nightowl/` package (`config.py`, `profile.py`, `clean.py`, `questions.py`, `economics.py`, `experiment.py`, `halo.py`, `forecast.py`, `nl2sql.py`, `report.py`, `run_pipeline.py`), Streamlit app in `app/dashboard.py`, tests in `tests/test_parity.py`, markdown documents in `reports/`, machine-readable outputs in `results/`, and `CHANGELOG.md` at the repo root.
- Modules are now run as `python -m nightowl.<module>` (or the whole pipeline with `python -m nightowl.run_pipeline`); dashboard imports `nightowl` directly and rebuilds via `python -m nightowl.clean` on a fresh clone.
- Re-ran the full pipeline at the new paths: all outputs regenerate identically under `reports/` and `results/` (forecast report refreshed with the mixed per-series model selection and regenerated conformal widths); test suite updated to `tests/test_parity.py`.

## Phase 7 — Documentation upgrade and docs contract
- Added `docs/` reference manual: `DATA_DICTIONARY.md` (raw schemas, cleaning contract, 23 `orders_clean` columns, warehouse views, metric definitions and edge cases), `METHODOLOGY.md` (design principles and methods for cleaning, Q1–Q12, economics, experiment, halo, forecast and NL-to-SQL, plus seeds), `MODEL_CARD.md` (inventory of all calculators/models with inputs, metrics and limitations), `ARCHITECTURE.md` (tree, data flow, module table, artifact map, extension guide, conventions), `DECISIONS.md` (20 logged judgment calls with alternatives and impact), `TESTING.md` (verification layers, tests, CI, known gaps) and an index at `docs/README.md`.
- Rewrote `README.md` to the current scope: added a Documentation section with table, updated the repo tree and `pytest -q` command, and fixed the 3-line summary of headline numbers against `results/*.json`.
- Updated `data/raw/README.md` to the new layout and added an as-built note to the historical `implementation_plan.md`.
- Added `tests/test_docs.py` (docs contract): curated numbers in README/memo/docs are checked against `results/*.json` and `data/processed/*.json`; every relative Markdown link resolves; every documented `-m nightowl.<module>` command, test and Streamlit path exists; the docs index is complete; generated reports cite their generator; legacy folder/script/import names are rejected in current docs.
- Added `.github/workflows/ci.yml` (profile → clean → questions → `pytest -q` → `nl2sql --selftest`) and this Phase 7 entry; re-ran the full test suite (11 passed: 6 parity + 5 docs).
- Reorganised `README.md` (23 Dec) into a standard project README: at-a-glance summary, table of contents, headline answers, bonus models, deliverables map, stepwise setup for PowerShell and macOS/Linux, full and partial pipeline commands, per-module command table, test/dashboard/live-NL2SQL instructions, repository tree, methodology decisions, documentation index, verification table and limitations. `tests/test_docs.py` still passes (5/5).
