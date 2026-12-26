# Methodology

How each result in this repository is produced, verified and bounded. It is the supporting reference for the M1–M4 walkthrough questions (a cleaning decision, the contribution-margin build-up, and whether the experiment result could be wrong). Every number quoted here is emitted by the module named in the section header into `results/*.json` and `reports/*.md`; the full brief is preserved in [`problem_statement.md`](problem_statement.md), and the submission deliverables are indexed in the [root README](../README.md).

## Contents

1. [Design principles](#1-design-principles)
2. [Cleaning and parity gate](#2-cleaning-and-parity-gate-nightowlcleanpy--sqlclean_orderssql)
3. [The 12 business questions](#3-the-12-business-questions-nightowlquestionspy--sqlbusiness_questionssql)
4. [Unit economics](#4-unit-economics-nightowleconomicspy)
5. [Causal experiment readout](#5-causal-experiment-readout-nightowlexperimentpy)
6. [Bonus 1 — Daytime halo and cannibalisation](#6-bonus-1--daytime-halo-and-cannibalisation-nightowlhalopy)
7. [Bonus 2 — Four-week night demand forecast](#7-bonus-2--four-week-night-demand-forecast-nightowlforecastpy)
8. [Bonus 3 — NL-to-SQL engine](#8-bonus-3--nl-to-sql-engine-nightowlnl2sqlpy)
9. [Reproducibility and seeds](#9-reproducibility-and-seeds)

---

## 1. Design principles

1. **Single source of truth.** DuckDB (`data/processed/zippto.duckdb`) and its Parquet export of `orders_clean` feed both SQL and Python analyses. No module re-reads raw orders after cleaning.
2. **Dual-engine parity.** Cleaning and all 12 questions are implemented twice — as DuckDB SQL and as independent pandas code — and compared cell-by-cell. A report is only published if parity passes.
3. **Generated, not transcribed.** Reports (`reports/*.md`) and machine-readable outputs (`results/*.json/.csv`) are written by the analysis modules. Curated documents (`cfo_memo.md`, `ai_judgment.md`) are written by hand but checked against `results/*.json` by `tests/test_project.py`.
4. **ITT and honest uncertainty.** Experiment estimates use the full assigned-user denominator with bootstrap confidence intervals; A/A failures and tail-driven results are reported, not hidden.
5. **Out-of-sample evaluation only.** Forecast models are scored on rolling-origin unseen days; model selection uses backtest WAPE only, never the holdout for tuning.

## 2. Cleaning and parity gate (`nightowl/clean.py` + `sql/clean_orders.sql`)

1. **IST parsing.** `legacy_pos` timestamps are UTC strings ending in `Z`; add +05:30. `app` timestamps are already IST.
2. **City canonicalisation.** 13 raw spellings → Bengaluru, Mumbai, Gurugram, Hyderabad.
3. **Dedupe first.** One row per `order_id`: latest IST timestamp, tie-break `app` before `legacy_pos`. Removes 3,702 rows (17 of which are also test rows).
4. **Refund linkage.** `parent_order_id = order_id` with a trailing `-R` removed. Refund rows inherit the parent's `effective_ts_ist` so night/day and since-launch attribution use the order time. Zero orphans.
5. **Drop tests.** Removes the remaining 900 test rows (917 raw in total).
6. **Derive** `hour_ist`, `is_night` (00–03), `is_since_launch` (≥ 2026-09-28 00:00 IST), `week_num` (1–16 from Mon 2026-08-03), `is_on_time` (`delivered_minutes <= promised_minutes`, null when missing).

**Parity gate.** `orders_clean_py` (pandas) and `orders_clean_sql` (DuckDB) are compared with a `FULL OUTER JOIN` on `order_id`: row counts, column lists and per-column `IS DISTINCT FROM` counts must all be zero mismatches across 335,647 rows × 23 columns. Only then is `orders_clean` promoted from the SQL output, exported to Parquet, and used downstream. Audit checks (20 assertions) are written to `data/processed/cleaning_audit.json`.

**Impact of the main cleaning decisions:** failing to convert UTC would shift 102,224 rows by 5.5 hours and move night orders into day; deduping after test removal would break the documented 3,702/917 counts; re-deriving refund night/day from the refund's own timestamp would misclassify refunds posted after midnight.

### Data-quality ledger (M1)

| Issue | Rows affected | Fix | Before → after |
| :--- | ---: | :--- | :--- |
| Duplicate `order_id` rows | 3,702 extra rows (1,133 exact duplicates) | Keep latest `created_at_ist` per `order_id`; ties break `app` before `legacy_pos` | 340,249 raw rows → 336,547 deduplicated rows |
| City spellings | 13 variants (e.g. `BLR`, `Bangalore`, `Bombay`, `Gurgaon`, trailing spaces) | Map to `Bengaluru`, `Mumbai`, `Gurugram`, `Hyderabad` | 13 → 4 cities |
| UTC vs IST timestamps | 102,224 `legacy_pos` rows ending in `Z` | Add +05:30 to UTC rows; `app` rows already IST | All timestamps on one IST clock |
| Refund rows | 10,128 raw `-R` rows (10,005 after cleaning) | Link `parent_order_id`; inherit parent `effective_ts_ist` | 10,128 matched raw / 0 orphan refunds after cleaning |
| Test orders | 917 raw (17 also duplicates) | Drop `is_test` rows after deduplication | 917 dropped: 17 with dedupe + 900 after dedupe |
| Missing `delivered_minutes` | 18,921 non-delivered rows | Not applicable to on-time %; delivered rows have 0 missing values | On-time computed on delivered orders only |
| Orders without customer record | 917 test rows (`C_TEST_QA`) | Removed with test orders | 0 missing customers in cleaned orders |

Result: **335,647 cleaned rows × 23 columns**, status split `DELIVERED` 316,981 / `REFUNDED` 10,005 / `CANCELLED` 8,661, source split `app` 235,529 / `legacy_pos` 100,118, effective IST range 2026-08-03 06:00:31 → 2026-11-22 23:59:33, and 20/20 cleaning-audit checks pass.

## 3. The 12 business questions (`nightowl/questions.py` + `sql/business_questions.sql`)

Each question is a DuckDB view `q01..q12` (plus `q12_lift`) and an independent pandas computation over `orders_clean.parquet`. `nightowl.questions` executes the views, compares them cell-by-cell with the pandas frames (numeric tolerance, row-order-insensitive), and writes `reports/answer_table.md` (answer, result table, SQL for each question) and `results/answers.json`.

| # | Metric | SQL view | Note |
| :---: | :--- | :---: | :--- |
| 1 | Delivered orders after cleaning (all 16 weeks) | `q01` | 316,981 |
| 2 | Net GMV by city since launch, ranked | `q02` | `SUM(gmv)` over DELIVERED + REFUNDED, since launch |
| 3 | Night share of delivered orders since launch | `q03` | 16.89% (29,343 / 173,726) |
| 4 | AOV night vs day | `q04` | Delivered orders only |
| 5 | On-time % night vs day | `q05` | `AVG(is_on_time)` as 0/1 |
| 6 | Contribution margin per order night vs day | `q06` | Full ₹2,060,800 fixed pool assigned to night; store-night spine built for all 896 store-nights |
| 7 | Worst city by night CM/order | `q07` | City fixed cost = 224 store-nights × ₹2,300 = ₹515,200 |
| 8 | Night repeat rate | `q08` | Customers with ≥ 1 night delivery; % with ≥ 2 |
| 9 | Refund rate night vs day | `q09` | Refund GMV ÷ delivered GMV, split by inherited `is_night` |
| 10 | Duplicate rows removed | `q10` | Computed from raw `orders.csv` |
| 11 | Raw rows stamped in UTC | `q11` | Raw rows whose `created_at` ends with `Z` (= 102,224 `legacy_pos` rows) |
| 12 | ITT night orders per assigned user and lift | `q12`, `q12_lift` | Denominator = all 42,000 assigned users; lift = rate ratio − 1 |

## 4. Unit economics (`nightowl/economics.py`)

**Margin build-up per order** (delivered + attributed refund rows since launch, `v_margin_lines`):

```text
net_revenue = 0.22 × (gmv − discount) + delivery_fee          (negative on refund rows)
CM          = net_revenue − rider_cost(hour_ist) − ₹7 packaging − allocated_night_store_cost
```

- `rider_cost(hour_ist)` from `cost_rider_by_hour.csv` (₹58 at 00–03, ₹42 at 04–05 and 22–23, ₹34 otherwise), charged on delivered rows only.
- **Fixed night store cost pool:** 16 night-enabled stores × 56 nights × ₹2,300 = **₹2,060,800**; the full pool goes to the night window, ₹515,200 per city. Zero-order store-nights are represented in the spine (in this dataset every store-night happens to have at least one night order; the `store_night_activity` view preserves zeros for future data).
- Outputs: waterfall by night/day, hour-band table (00–04, 04–06, 06–22, 22–24), city night P&Ls, break-even sensitivity by city and pooled (required orders/store-night, AOV and delivery fee to reach zero CM).
- **Refund convention and sensitivity:** the canonical margin numerator includes attributed refund revenue (negative net revenue on refund rows, with time inherited from the parent order); the denominator is delivered orders only. The alternative delivered-only view (refunds excluded from both numerator and denominator) gives night CM/order **−₹21.52** and day **+₹97.17**, and Hyderabad remains the worst night city (**−₹52.14** vs **−₹54.67** net of refunds). Both views are published in `results/economics.json["refund_sensitivity"]` and §E of `reports/economics.md`; Q6/Q7 remain the canonical net-of-refunds answers.
- **Coverage gap (04:00–05:59 IST):** zero delivered orders exist in the source data in this band across all 16 weeks; raw timestamp rows there are only refund postings (913), which inherit parent order time in cleaning, so `orders_clean` also has zero rows at hours 4–5. This is a source coverage gap, not zero demand: the band is reported as `n/a` rather than a zero margin, and `results/economics.json["data_coverage"]` / `data/processed/raw_profile.json` record the missing hours.
- **Cross-check:** hour-band aggregates are recomputed in DuckDB from `v_margin_lines` and asserted equal to the pandas table (`sql_cross_check_pass: true` in `results/economics.json`).

**Headline results:** night CM −₹714,893 (−₹24.36/order) vs day +₹13,699,482 (+₹94.88/order); night variable CM +₹45.87/order; night break-even 50.14 orders/store-night vs 32.75 actual, break-even AOV ₹588.40 vs ₹475.08, break-even delivery fee ₹35.94 vs ₹11.58.

## 5. Causal experiment readout (`nightowl/experiment.py`)

**Design.** 42,000 customers randomised at launch (2026-09-28): `free_delivery` 21,098 vs `control` 20,902. All estimates are intent-to-treat (ITT) over all assigned users. Treatment = night delivery fee waived (all 15,754 free-delivery night orders carry fee 0; control night orders carry ₹25; daytime fee is ₹15 in both arms). Bootstrap: 10,000 user-level resamples, seed 42, chunked; panel models cluster SEs by customer.

**Steps**

1. **A/A balance on pre-launch weeks 1–8** (Welch t-tests and chi-square tests): orders/user, GMV/user, AOV, any-order rate, city mix, signup cohort, tenure at launch. Result: 4 of 7 pass; any-order rate (86.82% vs 85.77%, p = 0.0018), signup cohort (p = 0.041) and tenure (8.33 vs 8.43 months, p = 0.0088) fail. This is genuine randomisation wobble and is reported in every summary.
2. **ITT effects (weeks 9–16, night orders):**
   - Conversion (≥ 1 night order): two-proportion z-test + bootstrap CI.
   - Frequency (night orders per assigned user): Welch t, Mann-Whitney U, log-ratio CI, bootstrap CI.
   - AOV, contribution margin per order (fully loaded, with the constant fixed cost allocated per delivered night order), fully loaded CM per assigned user and variable CM per assigned user (before the fixed allocation).
3. **Robustness to the A/A imbalance:** OLS with HC1 SEs controlling for pre-launch orders, pre-launch any-order flag, tenure and city dummies; CUPED using pre-launch orders as the covariate. Both confirm the raw lift.
4. **Subgroups:** city and tenure bands with bootstrap CIs.
5. **Novelty decay:** weekly lift (week 9 … 16) with Poisson log-ratio CIs; panel regressions `night_orders ~ treat × week_since_launch` (OLS with cluster-robust SEs; Poisson with cluster-robust SEs).

**Headline results:** frequency +14.85% (0.7467 vs 0.6501; 95% CI +10.1% to +19.9%, Welch p = 1.66e-10; bootstrap CI [+10.13%, +19.88%]); conversion +1.67% (p = 0.377); AOV +0.21% (p = 0.707); CM/order −₹24.70 (≈ waived fee); CM/assigned user −₹19.52 (free −₹26.73 vs control −₹7.22). **Margin split:** the fully loaded CM/user figure includes the constant ₹70.23/order fixed store-night allocation (the difference is unaffected because both arms carry the same per-order allocation); before that allocation variable CM/user fell **−₹12.73** (treat ₹25.71 vs control ₹38.44), or **−₹0.27 M** on 21,098 treated users, versus the fully loaded **−₹0.41 M**. The promo waived **₹393,850** gross fees on 15,754 treated night orders, partly offset by **+2,038** incremental night orders; the **₹2,060,800** pool over 896 store-nights is committed footprint cost, not a promo cost. Adjusted OLS +14.91% (p = 1.47e-10), CUPED +14.86% (p = 1.62e-10). Weekly lift falls from +37.85% (week 9) to +0.91% (week 16, p = 0.788); OLS interaction −0.0034 orders/user/week (p < 0.001), Poisson rate ratio 0.9637 per week. Highest subgroup lift: Gurugram +21.88%, tenure 6–12 months +20.75%.

**Threats to validity addressed:** A/A imbalance (adjusted + CUPED), novelty decay (weekly panel), metric choice (CM/user alongside frequency), positivity (denominator includes zero-order users). **Remaining limitations:** single 8-week experiment, no long-run follow-up beyond week 16, no data on rider allocation costs beyond the hourly sheet.

## 6. Bonus 1 — Daytime halo and cannibalisation (`nightowl/halo.py`)

**Question.** Does night free delivery build daytime habit (halo) or shift demand from daytime (cannibalisation)?

**Primary design — experimental difference-in-differences (DiD).** Panel of 42,000 users × 16 weeks (weeks 1–8 pre vs 9–16 post), regressing each user-week outcome on `treat + post + treat × post` with cluster-robust SEs by customer (84,000 user-weeks). Outcomes: daytime orders/user, daytime GMV/user, any-daytime-order (0/1), all orders/user, daytime AOV. Bootstrap CI for the daytime-orders coefficient. Robustness for daytime GMV: winsorise at p99, drop top 100 users, log1p DiD.

**Secondary contrast — propensity-score matching (descriptive only).** Population: pre-launch active customers (≥ 1 delivered order in weeks 1–8; n = 36,244). Adopter = ≥ 1 delivered night order post-launch (n = 7,775). Logit propensity on pre-orders, pre-GMV, pre-AOV, pre-active weeks, recent pre-orders, tenure months and city dummies; 1:1 nearest-neighbour without replacement, caliper 0.2·SD(logit propensity), greedy descending propensity. Balance checked with standardised mean differences (all |SMD| < 0.02 after matching). 7,773 matched pairs; paired t-test on post daytime orders.

**Headline results:** daytime orders DiD **+0.0392/user (+1.15%, SE 0.0255, p = 0.125; bootstrap CI includes 0)**; daytime GMV DiD +₹38.53 (p = 0.018) but tail-driven (winsorised +₹31.29, drop-top-100 +₹33.18, log1p DiD −0.054); any-daytime-order DiD −1.01pp (p = 0.012, mean reversion from pre imbalance); all orders DiD +0.136 (+3.33%, p < 0.001, i.e. the night orders themselves). PSM: naive diff −0.002, ATT **+0.002 orders/user (CI −0.093 to +0.099, p = 0.968)** — both effectively zero; the observational selection ratio is not meaningful and is not presented as a halo; propensity AUC 0.511 (pre-launch behaviour barely predicts night adoption). **Verdict: no daytime halo, no cannibalisation — night demand is incremental; the experimental DiD is the causal estimate.**

## 7. Bonus 2 — Four-week night demand forecast (`nightowl/forecast.py`)

**Target.** Daily delivered night orders (00:00–04:00 IST) for 5 series: Bengaluru, Mumbai, Gurugram, Hyderabad and Total. History = 56 days (2026-09-28 … 2026-11-22); forecast horizon = 28 days (2026-11-23 … 2026-12-20, weeks 17–20).

**Protocol.** Rolling-origin backtest with origins at day indices 28, 35, 42, 49 (end of weeks 12–15); at each origin every model is fitted on data up to that day and scored on the unseen days of weeks 13–16 that fall inside its 28-day horizon. Final model for each series is fitted on all 56 days and forecast 28 days ahead.

**Models (5)**

| Model | Specification |
| :--- | :--- |
| `SeasonalNaive` | Same weekday last week (`y[t−7]`) |
| `MA14` | Mean of the last 14 days (flat 28-day forecast) |
| `HoltWinters` | Damped additive trend + additive weekly seasonality (statsmodels) |
| `Ridge` | Recursive multi-step regression on lags 1/7/14, rolling 7/14-day means, weekend flag, weekday one-hots and 7-day free-delivery share; `Ridge(alpha=50)` after `StandardScaler`; **no raw trend index** (a linear trend cannot be extrapolated safely 4 weeks out) |
| `LightGBM` | Recursive multi-step regression on lags 1/7/14, rolling 7/14-day means, numeric day-of-week, weekend flag, trend index and 7-day free-delivery share; shallow 50 trees, 4 leaves, min 10 samples/leaf, learning rate 0.05, subsample/colsample 0.9, seed 42; shallow settings chosen for small-sample stability, not tuned on the holdout |

**Metrics.** MAE, RMSE, WAPE (%) = `Σ|y − ŷ| / Σy`, sMAPE (%), bias. Leaderboard below is the 4-week horizon averaged across the five series.

**Prediction intervals.** Split conformal: absolute residuals from all backtest origins are pooled per forecast week (horizon days 1–7, 8–14, 15–21, 22–28), and the 80th / 95th empirical quantile gives the half-width. Coverage on the 330 held-out forecasts: **80.0%** (nominal 80%) and **94.5%** (nominal 95%).

**Headline results.** 4-week mean WAPE: LightGBM **6.49%**, MA14 6.54%, Ridge 6.80%, Holt-Winters 8.05%, Seasonal-naïve 8.51%. Total series 4-week WAPE: MA14 **3.05%** (RMSE 23.04), Ridge 3.05%, LightGBM 3.09%. Selected production model per series (lowest backtest WAPE): Ridge → Bengaluru; LightGBM → Mumbai, Gurugram; MA14 → Hyderabad, Total. Forecast: **Total 14,210** (80% PI 13,763–14,657; 95% PI 13,322–15,098; −0.49% vs last 4 weeks), flat at 3,552.5/week.

**Honest limitation.** With 56 days of history, ML only ties the moving average; no model materially beats the 14-day MA at the Total level. The forecast report states this plainly.

**Coherence check.** Each series selects its own lowest-WAPE model; the aggregate `Total` series is fitted independently and is not constrained to equal the sum of the four city models. The bottom-up city sum is **14,349.49** vs aggregate Total **14,210** (gap **−139.49 orders**, −0.98%); weekly gaps are −57.2, −32.1, −23.4 and −26.7. The gap is published in `results/forecast.json["coherence"]`, `reports/forecast.md` §8 and the dashboard Forecast tab, with no claim that Total is a city sum.

## 8. Bonus 3 — NL-to-SQL engine (`nightowl/nl2sql.py`)

**Status.** Validated in both modes. The deterministic stub generator passes `--selftest` **15/15** without writing files. The live Gemini benchmark shipped in `results/nl2sql.json` and `reports/nl2sql.md` scored **15/15 exact match** (12/12 official, 3/3 adversarial, 100% execution, 3 self-correction retries, mean latency 8,127 ms) on `gemini-3.5-flash-lite`. Copy `.env.example` to `.env` (or set environment variables / Streamlit secrets) and enter `GEMINI_API_KEY` to refresh it; dashboard users can also supply a session-only key under **Settings**. When `results/nl2sql.json` is present the dashboard shows a top-line scorecard (execution, exact/official/adversarial match, latency) and validates kinds/statuses; otherwise it states explicitly that no live benchmark is shipped. The Ask-the-Data offline fallback is always labeled **Reference answer**, and session history keeps the last five questions/results with a clear control.

**Design**

- **Schema-grounded prompt:** full column lists for `orders_clean`, dimensions, helper views (`v_margin_lines`, `store_night_spine`) and a 15-rule business glossary (dedup/test-first cleaning, IST, refund parent-time inheritance, night window, margin formula, fixed store-night pool, ITT rule, reserved word `window`, the `store_night_spine` join trap, standard output column aliases, banned readers). Output is JSON `{"sql", "explanation"}` with temperature 0.
- **Read-only sandbox:** read-only DuckDB connection; SQL is stripped of fences, limited to one statement starting with `SELECT`/`WITH`; DDL/DML, `PRAGMA`, `ATTACH`, `COPY`, `INSTALL`, `SET`, `CALL` and file-reader table functions (`read_csv`, `read_parquet`, …) are blocked outside string literals; results are wrapped in `LIMIT 10,000`.
- **Self-correction:** up to 3 attempts in total (initial + 2 retries); only SQL/sandbox errors are fed back to the model. A query that executes but returns a wrong value is scored as a mismatch and not retried.
- **Gold set (15):** the 12 official questions plus 3 adversarial cases — store-night spine size including zero-order nights (896), night-attributed refund rows since launch via parent time, cancelled orders since launch. Expected answers come from `results/answers.json` and reference SQL.
- **Comparator:** project the generated result onto expected columns by normalised name/alias (extra columns ignored), align rows order-insensitively (exact assignment for ≤ 6 rows), compare numerically with rounding tolerance (0.005 for values ≥ 1, 0.0005 for rates). Q7 accepts either the single worst city or the full ranking; Q12 accepts either the ITT table or the lift number.
- **Metrics when run live:** execution success %, exact-match % (all / official Q1–Q12 / adversarial), mean and median latency, retries used.

**Model choice and fallback:** a configured `GEMINI_MODEL` is tried first, then current Flash candidates (`gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3.5-flash`, …), with dynamic `models.list()` discovery as a last resort. Retired models (404 `NOT_FOUND`), high-demand/overload (503 `UNAVAILABLE`), rate limits (429 `RESOURCE_EXHAUSTED`) and transient network errors switch to the next candidate and cache the working model; auth errors (invalid key) fail fast with an actionable message. Model override comes from `GEMINI_MODEL` in `.env`, process environment or Streamlit secrets. In the dashboard, **Settings** accepts a session-only user API key and falls back to the server default from `.env`, environment variables or Streamlit secrets; **Test API key** performs a real routed generation and reports the model used.

## 9. Reproducibility and seeds

- **Toolchain:** Python 3.11 provisioned and managed by [uv](https://docs.astral.sh/uv/); dependencies pinned in [`../pyproject.toml`](../pyproject.toml) + [`../uv.lock`](../uv.lock) (with [`../requirements.txt`](../requirements.txt) kept as a pip-format mirror for hosts such as Streamlit Community Cloud).
- **Run everything:** `python run.py` (or `uv sync` once, then `uv run python -m nightowl.run_pipeline`) runs profile → clean → questions → economics → experiment → halo → forecast → visuals → report. Skip slow or optional steps with `--skip` / `--only` / `--no-profile`; use `--plain` for ASCII logs or `--quiet` for the summary table only. Tests: `uv run pytest -q`. NL-to-SQL harness: `uv run python -m nightowl.nl2sql --selftest` (no files written) or `uv run python -m nightowl.nl2sql` with `GEMINI_API_KEY` to refresh the live benchmark with automatic model fallback.
- **Environment configuration:** copy `.env.example` to `.env` to set `GEMINI_API_KEY`, optional `GOOGLE_API_KEY` fallback and optional `GEMINI_MODEL`. `nightowl.config.load_dotenv` loads `.env` without overriding existing process variables; `.env` and `.streamlit/secrets.toml` are gitignored. The dashboard sidebar **Settings** accepts a session-only user API key that overrides the server default; otherwise it uses environment variables or Streamlit secrets.
- Fixed seeds: bootstrap and splits seed 42 everywhere; LightGBM `random_state=42`; deterministic ordering in SQL and Python.
- `data/raw/` is tracked; `data/processed/` is gitignored and rebuilt by `python -m nightowl.clean` (the dashboard also rebuilds it automatically on first run if missing).
- All reports show the generator command and the output files; `reports/` is limited by a test allowlist to the scoped deliverables (answer table, CFO memo, AI judgment, public report, economics, experiment, halo, forecast; optional live `nl2sql.md`). `tests/test_project.py`, `tests/test_correctness.py` and `tests/test_dashboard.py` guard numbers, invariants, report wording, links and output scope.

### Visual outputs and dashboard layer

- `python -m nightowl.visuals` renders six static 300-DPI 16:9 charts into `figures/` from `results/*.json` plus `orders_clean` history for the forecast fan, using the shared light palette (night #245B8A, day #E9A13B, positive #2A9D8F, negative #D1495B, neutral #7C8798) with concise decision titles, direct labels and source footers; no images are written to `reports/` or `results/`.
- Terminal output uses `nightowl/cli.py` (rich tables, badges, timers, spinners, headline metric strips, comparison bars and insight panels) with an automatic plain-ASCII fallback for non-TTY logs, `NO_COLOR`, or missing `rich`; each analysis module prints a headline strip and reading notes around its detailed tables and verdict.
- `app/dashboard.py` is a light-mode (`.streamlit/config.toml` plus injected light CSS: #F5F7FA canvas, white keyed `card_*` containers and metric cards, #245B8A accent) read-only Streamlit layer over `results/*.json`, `results/forecast.csv` and DuckDB, split into Overview, Experiment, Forecast and Ask the Data tabs. Sidebar filters (city, weeks 9–16, four hour bands: 00–04/04–06/06–22/22–24, experiment group) drive a visible active-filter strip and ten live KPIs (delivered orders, net GMV, AOV, night share, variable CM/order, fully loaded CM/order with slice allocation caption, repeat rate (slice), night repeat rate, on-time %, refund rate), weekly metric charts, filtered fully loaded unit-economics tables and daily city trends; `LIVE SLICE` and `CANONICAL FULL-SAMPLE` badges keep scopes explicit, and the 04–06 band shows an explicit coverage-gap warning. Overview groups KPIs, trends/waterfall cards, a two-column CFO what-if lab (levers beside projected metrics and scenario chart), a daily city trend card with city click-through/reset, expandable city tables including refund treatment sensitivity, and a Q1–Q12 Business questions browser in its own card at the bottom (left selector, question hero, tailored preview chart, answer table or single-metric callout, Q12 ITT lift caption and SQL expander); Experiment pairs variable-vs-fully-loaded ITT margin, novelty and subgroup cards with expandable model/A-A and halo notes; Forecast uses a controls card, fan chart card, model benchmark card and coherence diagnostic/CSV download with expandable tables/notes; Ask-the-Data has benchmark scorecard/offline notice, a question card, result card with single-row summary metrics, question-aware default chart metric, bar/horizontal-bar/line preview chart, CSV download, SQL expander and last-5 session history. Charts favour hover tooltips, toggles, brushing with an Apply button and expanders, while static figures carry concise direct labels and source footers. `get_con()` opens read-only first and only switches to read-write to ensure `REQUIRED_VIEWS` (Q1–Q12, margin and store-night helpers) exist, so a cold Streamlit Cloud start from `data/raw/orders.csv` works without a prebuilt warehouse; cached artifact/query wrappers key on warehouse/artifact mtime with a 300-second TTL. Sidebar **Settings** lets each session enter an optional Gemini API key (session-only, overrides the server default) or fall back to `GEMINI_API_KEY` / `GOOGLE_API_KEY` from `.env`, process environment or `.streamlit/secrets.toml`; if live Gemini fails after retries (including 503 high-demand errors), gold-set questions fall back to offline reference SQL with a note.
- `nightowl/simulator.py` holds pure CFO what-if math (active stores per city, target AOV, delivery fee, demand retention), `nightowl/dashboard_queries.py` holds the read-only filter queries and `nightowl/dashboard_ui.py` holds pure presentation helpers (including API-key source resolution); all three are unit-tested without a browser, and the priority suite adds headless `AppTest` smoke checks for the rendered dashboard.

## 10. Verification gates

| Gate | Command | Expected |
| :--- | :--- | :--- |
| Raw reconciliation | `uv run python -m nightowl.profile` | 13/13 checks pass (`ALL CHECKS PASS: True`) |
| Cleaning + parity | `uv run python -m nightowl.clean` | 335,647 rows × 23 columns identical in DuckDB and pandas; 20/20 audit checks pass |
| Q1–Q12 parity | `uv run python -m nightowl.questions` | 13/13 result sets match (`ALL PARITY PASS: True`) |
| Economics cross-check | `uv run python -m nightowl.economics` | Hour-band SQL equals pandas (`sql_cross_check_pass: true`) |
| Static visuals | `uv run python -m nightowl.visuals` | Six non-zero 300-DPI PNGs in `figures/`, none in `reports/` |
| Tests | `uv run pytest -q` | **23 passed**: category contracts, analytical correctness, Gemini routing and dashboard regressions |
| NL-to-SQL harness | `uv run python -m nightowl.nl2sql --selftest` | 15/15 exact matches, no files written |
| NL-to-SQL live benchmark | `uv run python -m nightowl.nl2sql` (needs API key) | 15/15 exact matches on `gemini-3.5-flash-lite`; writes `results/nl2sql.json` + `reports/nl2sql.md` |
| CI | `.github/workflows/ci.yml` | `uv sync --frozen` → profile → clean → questions → economics → experiment → halo → forecast → report → pytest → visuals → selftest on push / PR to `main` |

`tests/test_project.py` groups the priority checks into three tests: **data quality and parity** covers raw reconciliation, cleaning audit, Parquet ↔ DuckDB equality and Q1–Q12 SQL ↔ Python parity; **analytics and dashboard** covers unit economics, experiment/forecast headline contracts, simulator math, filtered DuckDB queries (hour bands and repeat rate), pure dashboard helpers, API-key source resolution and headless Streamlit rendering/key settings; **outputs and docs scope** checks curated headline numbers, relative links, documented paths, generated-report generator citations, scoped `reports/`/`results/` allowlists, `.env.example` variables and static figures. `tests/test_correctness.py` covers the experiment variable/fully-loaded split, forecast coherence math and labels, halo diagnostics/wording, refund sensitivity, raw/clean coverage gap, the dynamic report date helper and Gemini model fallback/authentication routing; `tests/test_dashboard.py` covers fixed-pool allocation across city/week/band/group slices, repeat-rate scopes, zero-row handling, brush/city event parsers, scope badges, benchmark validation/scorecard present/absent and filter interaction through `AppTest`. Known gaps: statistical routines (bootstrap, DiD, PSM) have no synthetic-data unit tests, generated reports are checked for generator identity and dynamic date format rather than exact timestamp equality, the dashboard layout is smoke-checked through Streamlit's script runner and `AppTest` rather than pixel tests, the live Gemini benchmark is a single 15-question run on one model (kept out of CI because it needs an API key; model-routing fallback is unit-tested offline), external live deployment URLs are not committed until deployment, and cost assumptions are not reconciled to accounting actuals.
