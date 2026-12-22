# Model Card

Inventory of every deterministic calculator and statistical / ML model in the repository. **Project:** Zippto Night Owl analytics (India AI Open, Round 2). **Version:** 1.0.0 · 22 December 2026. **Owner:** Data Analytics. **Intended use:** internal decision support for the Night Owl late-night pilot, not automated decisioning.

For derivation details see [`METHODOLOGY.md`](METHODOLOGY.md); for the judgment calls see [`DECISIONS.md`](DECISIONS.md); for verification see [`TESTING.md`](TESTING.md).

## Summary

| # | Component | Type | Code | Primary artifact | Status |
| :---: | :--- | :--- | :--- | :--- | :--- |
| M0 | Cleaning + parity gate | Deterministic ETL (SQL + pandas) | `sql/clean_orders.sql`, `nightowl/clean.py` | `orders_clean`, `data/processed/cleaning_audit.json` | Production |
| M1 | Q1–Q12 answer calculators | Deterministic (SQL + pandas) | `sql/business_questions.sql`, `nightowl/questions.py` | `reports/answer_table.md`, `results/answers.json` | Production |
| M2 | Unit economics + break-even | Deterministic P&L model | `nightowl/economics.py` | `reports/economics.md`, `results/economics.json` | Production |
| M3 | Experiment ITT estimator | Statistical inference | `nightowl/experiment.py` | `reports/experiment.md`, `results/experiment.json` | Production |
| M4 | Daytime halo / cannibalisation | Quasi-experimental DiD + PSM | `nightowl/halo.py` | `reports/halo.md`, `results/halo.json` | Production |
| M5 | 4-week night demand forecast | Time-series / ML ensemble | `nightowl/forecast.py` | `reports/forecast.md`, `results/forecast.json`, `results/forecast.csv` | Production |
| M6 | NL-to-SQL harness | LLM + guarded SQL executor | `nightowl/nl2sql.py` | `results/nl2sql.json` (live run only) | Harness validated; live benchmark not run |

---

## M0 — Cleaning and parity gate

- **Purpose:** turn 340,249 messy raw order rows into a single canonical table under documented, testable rules.
- **Inputs:** `data/raw/orders.csv`; `data/raw/cost_sheet.json` (for cost views).
- **Method:** parse IST → canonicalise city → dedupe first → link refunds → drop tests → derive columns. Two independent engines (DuckDB `orders_clean_sql`, pandas `orders_clean_py`) compared cell-by-cell with a `FULL OUTER JOIN` on `order_id`.
- **Output:** 335,647 rows × 23 columns (`DELIVERED` 316,981 / `REFUNDED` 10,005 / `CANCELLED` 8,661), promoted from the SQL engine to DuckDB + Parquet.
- **Validation:** raw profile 13/13 facts pass; cleaning parity across all 23 columns (335,647 rows) and 20/20 audit checks pass; invariants asserted in `tests/test_parity.py`.
- **Limitations:** rule-based cleaning only; the dedupe tie-break assumes `app` is newer than `legacy_pos` when timestamps tie; refund time is inherited from the parent by design.

## M1 — Q1–Q12 answer calculators

- **Purpose:** answer the 12 business questions with reproducible, dual-engine results.
- **Inputs:** `orders_clean` (DuckDB + Parquet), `data/raw/cost_sheet.json`, `data/raw/stores.csv`, `data/raw/experiment_assignment.csv`.
- **Method:** each question is a SQL view `q01..q12` plus `q12_lift`; an independent pandas implementation computes the same answer; rows are compared order-insensitively with numeric tolerance.
- **Output:** `results/answers.json` (contract) and `reports/answer_table.md` (human-readable answer, table and SQL).
- **Validation:** 13/13 parity checks pass (`parity_all_pass: true`), spot-checked cells in `tests/test_parity.py`.
- **Limitations:** answers are descriptive; Q6/Q7 depend on the fixed-cost allocation decision (see D-06); Q12 is ITT on all assigned users.

## M2 — Unit economics and break-even

- **Purpose:** explain where Night Owl margin goes and what would have to change to break even.
- **Inputs:** `orders_clean.parquet`, `data/raw/cost_rider_by_hour.csv`, `data/raw/stores.csv`, `data/raw/cost_sheet.json`.
- **Method:** `net_revenue = 0.22 × (gmv − discount) + delivery_fee`; `CM = net_revenue − rider_cost(hour_ist) − ₹7 packaging − allocated night store cost`. Night store cost pool = 896 store-nights × ₹2,300 = ₹2,060,800, allocated entirely to night (₹515,200 per city). Break-even is solved for orders/store-night, AOV and delivery fee.
- **Output:** night CM −₹714,893 (−₹24.36/order) vs day +₹13,699,482 (+₹94.88/order); variable night CM +₹45.87; break-even 50.14 orders/store-night vs 32.75 actual, AOV ₹588.40 vs ₹475.08, delivery fee ₹35.94 vs ₹11.58.
- **Validation:** Hour-band table recomputed in DuckDB from `v_margin_lines` and asserted equal (`sql_cross_check_pass: true`); store-night pool asserted in tests.
- **Limitations:** the 22% goods margin, ₹7 packaging and ₹2,300 store-night cost are planning inputs, not observed costs; store-night cost is a nightly binary decision; no overhead, marketing or rider-wage fixed costs are included.

## M3 — Experiment readout (ITT)

- **Purpose:** estimate the causal effect of free night delivery on customer behaviour and contribution margin.
- **Inputs:** `orders_clean.parquet`, `data/raw/experiment_assignment.csv` (42,000 users: 21,098 `free_delivery`, 20,902 `control`), `data/raw/customers.csv` (tenure), cost sheet.
- **Population:** all assigned users, regardless of ordering (ITT); weeks 9–16 post-launch, weeks 1–8 pre-launch.
- **Method:** Welch t-tests and two-proportion z-tests; 10,000-resample user-level bootstrap CIs (seed 42); A/A balance on pre-launch outcomes; OLS with HC1 SEs and CUPED as robustness to imbalance; city/tenure subgroup lifts; weekly lift and OLS/Poisson panel with customer-clustered SEs for novelty decay.
- **Outputs:** frequency +14.85% (Welch p = 1.66e-10; bootstrap CI +10.13% to +19.88%), conversion +1.67% (p = 0.377), AOV +0.21% (p = 0.707), CM/order −₹24.70, CM/user −₹19.52; adjusted OLS +14.91% (p = 1.47e-10), CUPED +14.86% (p = 1.62e-10); weekly lift +37.85% (week 9) → +0.91% (week 16, p = 0.788); interaction −0.0034 orders/user/week (p < 0.001), Poisson rate ratio 0.9637/week.
- **Validation:** A/A tests run before treatment readout; 3/7 pre-launch tests fail (any-order rate p = 0.0018, signup cohort p = 0.041, tenure p = 0.0088) and are reported openly; adjusted/CUPED confirm the headline.
- **Limitations:** one 8-week experiment; no long-run follow-up; A/A imbalance means raw estimates rely on the adjustment as robustness; the bootstrap covers user sampling uncertainty, not model uncertainty.

## M4 — Daytime halo and cannibalisation

- **Purpose:** test whether night free delivery creates daytime habit (halo) or shifts daytime demand (cannibalisation).
- **Inputs:** `orders_clean.parquet`, `data/raw/experiment_assignment.csv`, `data/raw/customers.csv`.
- **Method:**
  - **Primary:** experimental DiD on 42,000 users × 16 weeks (84,000 user-weeks), outcome `~ treat + post + treat × post`, customer-clustered SEs; 10,000-resample bootstrap CI; robustness for daytime GMV (p99 winsorising, drop top 100 users, log1p).
  - **Secondary (descriptive contrast):** 1:1 caliper PSM among 36,244 pre-launch-active customers, 7,775 night adopters vs non-adopters, logit propensity, caliper 0.2·SD(logit), greedy matching, paired t-test.
- **Outputs:** daytime orders DiD +1.15% (SE 0.0255, p = 0.125; bootstrap CI includes 0); daytime GMV +₹38.53 (p = 0.018) but winsorised +₹31.29, drop-top-100 +₹33.18, log1p −0.054 (tail-driven); any-daytime-order −1.01pp (p = 0.012); all orders +3.33% (p < 0.001); PSM ATT +0.002 orders/user (CI −0.093 to +0.099, p = 0.968), prevalence AUC 0.511, 7,773 pairs, all |SMD| < 0.02. **Verdict:** no halo, no cannibalisation.
- **Limitations:** PSM is observational (AUC 0.51 shows adoption is near-random on pre-behaviour, but unobserved confounding cannot be ruled out); the DiD relies on parallel trends, supported by pre-period means but not testable under treatment.

## M5 — 4-week night demand forecast

- **Purpose:** forecast daily night delivered orders for weeks 17–20 (2026-11-23 … 2026-12-20) per city and in total, with calibrated intervals.
- **Inputs:** `orders_clean.parquet` (delivered, night, since launch), daily free-delivery share.
- **Series:** 5 (Bengaluru, Mumbai, Gurugram, Hyderabad, Total); 56 days of history per series.
- **Models:** `SeasonalNaive` (y[t−7]); `MA14` (mean of last 14 days); `HoltWinters` (damped additive trend + additive weekly seasonality); `Ridge` (alpha = 50, scaled; lags 1/7/14, rolling 7/14 means, weekend flag, weekday one-hots, 7-day free-delivery share; **no trend index**); `LightGBM` (50 trees, lr 0.05, 4 leaves, min_child_samples 10, subsample/colsample 0.9, seed 42; adds numeric day-of-week, weekend flag and trend index). Ridge/LightGBM are recursive multi-step.
- **Protocol:** rolling-origin backtest at day indices 28, 35, 42, 49; score unseen days inside a 28-day horizon (also reported for h = 1..14). Model per series selected by lowest backtest WAPE only.
- **Intervals:** split conformal, absolute backtest residuals pooled per forecast week (1–7, 8–14, 15–21, 22–28), 80th / 95th empirical quantiles.
- **Outputs / metrics (4-week mean WAPE across series):** LightGBM 6.490%, MA14 6.543%, Ridge 6.797%, HoltWinters 8.053%, SeasonalNaive 8.506%. Total series 4-week WAPE: MA14 3.050%, Ridge 3.052%, LightGBM 3.093%, SeasonalNaive 4.091%, HoltWinters 5.182%. Selected: Ridge → Bengaluru; LightGBM → Mumbai, Gurugram; MA14 → Hyderabad, Total. **Total forecast 14,210** (80% PI 13,763–14,657; 95% PI 13,322–15,098; −0.49% vs last 4 weeks; 3,552.5/week). Conformal coverage on 330 holdout forecasts: 80.0% / 94.5%.
- **Validation:** strictly out-of-sample scoring; coverage checked empirically; no hyperparameter tuning on the holdout.
- **Limitations:** 56 days is short; ML ties the 14-day moving average at the aggregate level; conformal residuals come from only four backtest origins; no holiday, weather, promo-calendar or competitor features; free-delivery share is a feature, not a causal driver.

## M6 — NL-to-SQL harness ("Ask the Data")

- **Purpose:** translate natural-language business questions into one read-only DuckDB query and score it against a gold set.
- **Inputs:** `orders_clean` and helper views; schema and glossary embedded in the prompt (`nightowl/nl2sql.py`).
- **Method:** Gemini call with temperature 0 → JSON `{sql, explanation}`; SQL sanitised and executed on a read-only connection; one `SELECT`/`WITH` statement only; DDL/DML, `PRAGMA`, `ATTACH`, `COPY`, `INSTALL`, `SET`, `CALL` and file readers blocked; results capped at 10,000 rows; up to 3 attempts for SQL/sandbox errors.
- **Gold set:** 15 questions (12 official + 3 adversarial: spine size, night-attributed refunds, cancelled orders). Comparator projects on expected columns (alias-aware), is row-order-insensitive, numerically tolerant, and accepts single-city or full-ranking answers for Q7 and table or lift for Q12.
- **Validation:** `python -m nightowl.nl2sql --selftest` with the stub generator: 15/15 execution and exact match through the same sandbox, comparator and scoring path. **Live benchmark not run** (no API key); `results/nl2sql.json` and `reports/nl2sql.md` are intentionally absent.
- **Limitations:** model choice (`gemini-2.5-flash` → `gemini-2.0-flash` → `gemini-2.5-pro`, override `GEMINI_MODEL`) affects accuracy; 15 questions is a small gold set and the adversarial cases were authored by the project team; SQL correctness on questions outside the gold set is not measured.

---

## Cross-cutting limitations

1. **Decision support only.** Outputs assume the cost sheet (22% margin, ₹7 packaging, ₹2,300 store-night, hourly rider rates) and the documented business rules; changing a cost input changes the margin verdict.
2. **One pilot, short history.** Eight post-launch weeks and 56 days limit novelty and forecast inference.
3. **All revenue is observational for daytime.** Only the night free-delivery experiment is randomised; halo conclusions lean on DiD (PSM is contrast only).
4. **No model writes back to production.** Nothing here prices, waives fees, or switches stores automatically; gates are reviewed by the CFO.

## Maintenance

- Retrain / re-fit: `python -m nightowl.forecast` (deterministic, seed 42).
- Re-run all analyses: `python -m nightowl.run_pipeline`.
- Change any headline number: update the generator, rerun, then update curated docs; `tests/test_docs.py` fails if curated numbers drift from `results/*.json`.
