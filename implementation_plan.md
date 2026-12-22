# Zippto Night Owl — Implementation Plan

> **Note (22 Dec 2026):** this is the original working plan; the as-built repository uses a tidier layout (see the tree in `README.md`). The original plan's `sql/`, `tests/`, `reports/` and `app/dashboard.py` concepts were kept; scripts now live in the `nightowl/` package and run as `python -m nightowl.<module>`.

> **Design Philosophy:** Prioritize **analytical correctness, model accuracy, statistical rigor, and reproducible benchmarks** over UI polish. Use a single-source-of-truth **DuckDB + Parquet** analytical layer so SQL queries (for M3 & GitHub repo) and Python models (for M4 & Bonus) produce 100% identical numbers. Keep the dashboard/UI as a lightweight, functional Streamlit presentation layer.

---

## Feature List

| ID | Feature | Category | Priority |
| :--- | :--- | :--- | :--- |
| **F1** | Deterministic Data Cleaning & Dual-Engine Parity (DuckDB SQL + Python) | M1 Data Quality | P0 |
| **F2** | Data Quality Audit Report (Before/After Counts & Reconciliation) | M1 Data Quality | P0 |
| **F3** | Unit Economics & Margin Waterfall Engine (Hour-Band × City, Zero-Order Store-Nights) | M2 Unit Economics | P0 |
| **F4** | Exact SQL + Python Solver for All 12 Business Questions | M3 12 Questions | P0 |
| **F5** | Causal Experiment Readout (A/A Balance, Welch/Z/Bootstrap CIs, Novelty Decay) | M4 Experiment | P0 |
| **F6** | Daytime Halo & Cannibalization Model (DiD / Propensity-Matched Cohort) | Bonus 1 (+10) | P1 |
| **F7** | 4-Week Night Demand Forecasting Pipeline with Backtest Benchmarks | Bonus 2 (+10) | P1 |
| **F8** | Schema-Grounded "Ask the Data" NL-to-SQL Engine with Accuracy Eval Suite | Bonus 3 (+10) | P1 |
| **F9** | Lightweight Interactive Dashboard (Streamlit, Incognito-Ready, Filtered) | M5 Dashboard | P1 |
| **F10** | 1-Page CFO Memo, AI Judgment Log & Final Report Export | M6 & M7 | P0 |

---

## Architecture & Repository Layout

```text
indiaaiopen/
├── dataset/                        # Raw immutable inputs
├── data_processed/                 # Cleaned Parquet + DuckDB database (zippto.duckdb)
├── sql/
│   ├── 01_clean_orders.sql         # Canonical cleaning view/table
│   ├── 02_unit_economics.sql       # Margin build-up & store-night scaffolding
│   └── 03_12_questions.sql         # Exact queries for Q1–Q12
├── src/
│   ├── etl/clean.py                # Python cleaning + assertions + audit JSON
│   ├── economics/margin.py         # Unit economics & sensitivity simulator
│   ├── experiment/readout.py       # A/A test, ATE, CIs, novelty decay model
│   ├── models/
│   │   ├── halo_model.py           # Bonus 1: DiD daytime halo & habit formation
│   │   ├── demand_forecast.py      # Bonus 2: 4-week forecast + CV benchmarks
│   │   └── nl2sql_agent.py         # Bonus 3: Guardrailed NL2SQL + benchmark suite
│   └── utils/db.py                 # DuckDB connection & parity verifier
├── benchmarks/
│   ├── test_parity.py              # SQL vs Python exact-match assertions
│   ├── forecast_benchmark.py       # Rolling-origin CV: MAE, RMSE, WAPE, sMAPE
│   └── nl2sql_benchmark.py         # Gold-standard Q1–Q12 + adversarial eval
├── app/
│   └── dashboard.py                # Lightweight Streamlit dashboard + Ask the Data tab
├── reports/
│   ├── answer_table.md             # Q1–Q12 answers + SQL queries
│   ├── cfo_memo.md                 # 1-page executive decision memo
│   └── ai_judgment.md              # M7: AI wins, verification protocol, AI failure case
├── context.md
├── implementation_plan.md
└── changelog.md
```

---

## Phase-by-Phase Implementation Plan

### Phase 1: Foundation, Cleaning & Parity Verification (M1 + M3 Setup)
1. **Build `sql/01_clean_orders.sql` & `src/etl/clean.py`:**
   * **Timezone Normalization:** Parse `created_at`. For `source_system = 'legacy_pos'` (all `...Z` UTC timestamps), add `+05:30` to convert to IST. Record raw UTC count (`102,224` expected) for Q11.
   * **City Canonicalization:** `TRIM()` + lowercase mapping to `Bengaluru`, `Mumbai`, `Gurugram`, `Hyderabad`.
   * **Test Order Removal:** Filter `is_test = FALSE` (audit exact count removed: `917` raw).
   * **Deduplication:** Partition by `order_id`, ordering deterministically (`app` preferred over `legacy_pos` if timestamps are identical in IST, else latest/canonical), keeping `rn = 1`. Record exact duplicate rows removed (`3,702` across all statuses; also track `DELIVERED`-only duplicates separately for full transparency).
   * **Refund Linkage:** Separate `status = 'REFUNDED'` rows, strip `-R` suffix (`REPLACE(order_id, '-R', '')`) to join back to parent `DELIVERED` orders. Keep `CANCELLED` excluded from delivered metrics but logged in audit.
   * **Derived Columns:** `hour_ist`, `is_night` (`hour_ist IN (0,1,2,3)`), `is_since_launch` (`created_at_ist >= '2026-09-28 00:00:00'`), `week_num` (1–16), `is_on_time` (`delivered_minutes <= promised_minutes`).
2. **Persist to DuckDB (`data_processed/zippto.duckdb`) & Parquet.**
3. **Run Parity Gate (`benchmarks/test_parity.py`):** Assert row counts, null checks, no duplicate `order_id`s, and 100% numeric equality between SQL and Python outputs.

### Phase 2: Unit Economics & The 12 Questions (M2 + M3)
1. **Store-Night Spine (`sql/02_unit_economics.sql`):**
   * Generate a complete Cartesian spine of `16 night_enabled stores × 56 nights (2026-09-28 to 2026-11-22)` = `896 store-nights`.
   * Left-join night delivered orders so zero-order store-nights still incur `₹2,300/night` (`₹2,060,800` total fixed night store cost).
2. **Margin Waterfall (`src/economics/margin.py`):**
   * Compute `GMV → Discount → Net Goods Margin (22% × (GMV - discount)) → + Delivery Fee → - Refund Impact → - Rider Cost (by hour_ist) → - Packaging (₹7) → - Night Store Cost`.
   * Aggregate by **hour band** (`00–04`, `04–06`, `06–22`, `22–24`) and **city**.
   * Add a **Break-Even Sensitivity Table**: what minimum night order volume/store/night, minimum AOV, or delivery fee level makes each city margin-positive?
3. **Generate `sql/03_12_questions.sql` & `reports/answer_table.md`:**
   * Verify every edge case in Q1–Q12 (e.g., whether Q6 refund adjustments apply to net revenue, Q10 duplicate scope, Q12 intent-to-treat denominator = all 42,000 assigned users).

### Phase 3: Causal Experiment Readout (M4)
1. **Randomisation / A/A Balance Check (`src/experiment/readout.py`):**
   * Test `free_delivery` (21,098) vs. `control` (20,902) on **pre-launch Weeks 1–8** (order count/user, GMV/user, AOV, city distribution, signup cohort) using Chi-square and Welch's t-test. Confirm `p > 0.05` across covariates.
2. **Primary ITT Treatment Effects (Weeks 9–16, Night Window):**
   * **Conversion** (% assigned users placing ≥1 night order): Two-proportion z-test + 95% Wilson/Wald CI.
   * **Frequency** (night orders / assigned user): Welch's t-test + Mann-Whitney U + 10,000-resample Bootstrap 95% CI.
   * **AOV & Contribution Margin per Order / per User:** Welch's t-test + Bootstrap CI (crucial because margin is skewed by zero-order users and fixed costs).
   * **Subgroup Heterogeneity:** Slice by city and customer tenure (`signup_date` cohort).
3. **Novelty Effect Analysis:**
   * Compute week-over-week treatment lift (`Week 9` through `Week 16`) with 95% CIs.
   * Fit an OLS / Poisson interaction model: `night_orders ~ treatment * week_since_launch` to test if the interaction slope is statistically negative (`p < 0.05`), quantifying whether lift decays after Weeks 9–10.

### Phase 4: High-Accuracy Bonus Models & Benchmarks (Bonus 1, 2, 3)

#### 4A. Bonus 1 — Daytime Halo & Habit Formation (`src/models/halo_model.py`)
* **Question:** Do night users order more during the day too, or is it cannibalization?
* **Model:** Difference-in-Differences (DiD) using the **experimental assignment** (`free_delivery` vs. `control`, which avoids selection bias) across **Pre-Launch (Weeks 1–8) vs. Post-Launch (Weeks 9–16)** on **Daytime Orders (`04:00–23:59 IST`) per user**:
  $$\text{DayOrders}_{it} = \alpha + \beta_1 \text{Treat}_i + \beta_2 \text{Post}_t + \delta (\text{Treat}_i \times \text{Post}_t) + \epsilon_{it}$$
* **Benchmark / Robustness:** Report $\delta$ with cluster-robust SEs (clustered by `customer_id`), plus a Propensity-Score Matched (PSM) observational comparison (night adopters vs. matched non-adopters) to contrast experimental vs. observational bias.

#### 4B. Bonus 2 — 4-Week Night Demand Forecast (`src/models/demand_forecast.py`)
* **Granularity:** Daily night orders (`00:00–04:00 IST`) per **city** (and aggregate total) for the next 28 days (Weeks 17–20).
* **Feature Engineering:** Day-of-week (`dow`), weekend flag, lagged demand (`lag_1, lag_7, lag_14`), rolling 7-day & 14-day means, trend index (`days_since_launch`), city one-hot, active `free_delivery` share.
* **Model Suite & Selection (Benchmarked via Rolling-Origin Time-Series CV on Weeks 13–16):**
  1. **Baseline 1:** Seasonal Naive (`y_{t-7}`).
  2. **Baseline 2:** 14-Day Moving Average.
  3. **Model 3:** Holt-Winters Exponential Smoothing (additive/multiplicative weekly seasonality).
  4. **Model 4:** Ridge / LightGBM / GradientBoosting Regressor with calendar + lag features + conformal/quantile prediction intervals (80% & 95% PI).
* **Accuracy Benchmarks (`benchmarks/forecast_benchmark.py`):**
  * Evaluate all 4 models on **MAE, RMSE, WAPE, and sMAPE** across a 2-week and 4-week rolling holdout.
  * Select the lowest-WAPE model per city / overall and log exact benchmark table in the report.

#### 4C. Bonus 3 — "Ask the Data" NL-to-SQL Engine (`src/models/nl2sql_agent.py`)
* **Architecture:** Schema-grounded DuckDB SQL generator with read-only execution sandbox, automatic column/value glossary (`night_enabled`, IST rules, `REFUNDED` `-R` join rule), and self-correction retry (max 2 retries on SQL error).
* **Accuracy Benchmark (`benchmarks/nl2sql_benchmark.py`):**
  * **Gold Eval Set (15 queries):** The 12 official business questions + 3 adversarial questions (e.g., store-nights with 0 orders, UTC boundary orders, cancelled vs. refunded).
  * **Metrics:** Execution Success Rate (%), Exact Numerical Match Rate vs. `03_12_questions.sql` (%), Latency (ms).

### Phase 5: Lightweight Dashboard, CFO Memo & Submission Prep (M5, M6, M7)
1. **Streamlit App (`app/dashboard.py`):**
   * Clean, fast, read-only DuckDB-backed dashboard with global filters (`City`, `Hour Band`, `Week 1–16`, `Experiment Group`) and city/store drill-down.
   * Tabs: (1) Executive Overview & Unit Economics, (2) Experiment & Novelty Readout, (3) 4-Week Forecast & Benchmarks, (4) Ask the Data Chat.
   * Deploy publicly (Streamlit Community Cloud) and verify in incognito mode.
2. **1-Page CFO Memo (`reports/cfo_memo.md`):**
   * Clear Go / Conditional-Go / Sunset recommendation, 3 quantified pieces of evidence, and explicit risks (e.g., fixed store cost drag, novelty decay, rider utilization).
3. **AI Judgment (`reports/ai_judgment.md`):**
   * Document where AI accelerated work, exact verification checks used (`test_parity.py`), and one concrete failure case caught during audit.

---

## Verification & Benchmark Gates
* [ ] `benchmarks/test_parity.py`: 100% match between `sql/03_12_questions.sql` and Python outputs.
* [ ] `benchmarks/forecast_benchmark.py`: Forecasting model beats Seasonal Naive & Moving Average on WAPE and RMSE.
* [ ] `benchmarks/nl2sql_benchmark.py`: ≥90% execution validity and exact numerical match on Q1–Q12.
* [ ] Incognito check on GitHub repo, live dashboard URL, and public report doc before `27 Dec, 11:59 PM IST`.
