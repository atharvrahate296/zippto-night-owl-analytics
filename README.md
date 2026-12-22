# Zippto Night Owl — Analytics, Causal Readout & Forecasting

India AI Open · Round 2 (Data Analyst — Build). Did Zippto's late-night **Night Owl** (00:00–04:00 IST, launched 28 Sep 2026) burn cash or build habit? This repo settles it with a cleaned warehouse, exact SQL ↔ Python parity, unit economics, a 42,000-user experiment readout, and three bonus models.

**Verdict in one line:** Night Owl is operational and lifts night frequency (+14.85%, p < 1e-9) but loses **₹24.36 per night order** once the fixed ₹20.6 L store-night pool is loaded — the lift is novelty (week 16 = +0.9%, p = 0.79), there is no daytime halo, and demand is flat for the next 4 weeks (14,210 orders). Recommend **Conditional-Go** (restructure footprint and pricing, gate by week 20, else sunset). See [`cfo_memo.md`](cfo_memo.md).

---

## Deliverables map

| What | Where | Generator |
| :--- | :--- | :--- |
| 12-question answer table (with SQL) | [`answer_table.md`](answer_table.md) · [`answers.json`](answers.json) | `02_questions.sql` + `02_questions.py` |
| CFO decision memo (1 page) | [`cfo_memo.md`](cfo_memo.md) | hand-written from artifacts |
| Public report (answer table + memo + method) | [`report.md`](report.md) | composed from artifacts |
| Unit economics & margin waterfall / break-even | [`economics.md`](economics.md) · [`economics.json`](economics.json) | `03_economics.py` |
| Causal experiment readout (A/A, ITT, novelty, subgroups) | [`experiment.md`](experiment.md) · [`experiment.json`](experiment.json) | `04_experiment.py` |
| Bonus 1 — Daytime halo (DiD + PSM) | [`halo.md`](halo.md) · [`halo.json`](halo.json) | `05_halo.py` |
| Bonus 2 — 4-week night demand forecast | [`forecast.md`](forecast.md) · [`forecast.csv`](forecast.csv) · [`forecast.json`](forecast.json) | `06_forecast.py` |
| Bonus 3 — "Ask the Data" NL-to-SQL + gold benchmark | [`07_nl2sql.py`](07_nl2sql.py) | `07_nl2sql.py` |
| AI judgment log | [`ai_judgment.md`](ai_judgment.md) | hand-written |
| Live dashboard (thin Streamlit shell) | [`dashboard.py`](dashboard.py) | — |
| Build log | [`changelog.md`](changelog.md) | — |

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
- **Forecast:** 4-week total **14,210 night orders** (95% PI 13,332–15,088; −0.5% vs last 4 weeks). 4-week rolling-origin backtest mean WAPE: LightGBM 6.49%, MA14 6.54%, Ridge 6.80%, Holt-Winters 8.05%, Seasonal-naïve 8.51%; **Total series WAPE 3.05%** (MA14 selected for all 5 series, which also include Bengaluru, Mumbai, Gurugram, Hyderabad). Conformal coverage: 80% PI → 80.3%, 95% PI → 94.5%.
- **NL-to-SQL:** schema-grounded Gemini → single read-only DuckDB SELECT, self-correcting on SQL errors, 15-question gold set (12 official + 3 adversarial), alias-aware exact-match comparator. The harness is validated with `python 07_nl2sql.py --selftest` (stub generator: 15/15 through the same sandbox, comparator and scoring path, ~80 ms/question SQL execution). **No live Gemini benchmark is included in this commit** — no API key was available, so `nl2sql.md/json` is intentionally absent rather than populated with stub numbers; run `python 07_nl2sql.py` with `GEMINI_API_KEY` to generate it.

## Repository layout (flat by design — every script runs from the repo root)

```text
common.py            shared paths, constants, cost sheet, DuckDB connection
00_profile_raw.py    re-derives every raw-data fact in context.md (340,249 rows, 3,702 dupes, 102,224 UTC, ...)
01_clean.sql         canonical cleaning SQL (DuckDB views: orders_clean_sql, v_margin_lines, store_night_spine, dims)
01_clean.py          independent pandas cleaning + SQL↔Python cell parity + audit + promotes canonical orders_clean
02_questions.sql     Q1–Q12 as views q01..q12 + q12_lift
02_questions.py      pandas twin of every question, parity gate, writes answer_table.md + answers.json
03_economics.py      margin waterfall, hour bands, city night table, break-even sensitivity, SQL cross-check
04_experiment.py     A/A balance, ITT with bootstrap CIs, OLS/Poisson novelty, subgroups, adjusted ITT + CUPED
05_halo.py           experimental DiD + winsorised/log robustness + 1:1 caliper PSM
06_forecast.py       rolling-origin backtest (5 models × 5 series), conformal PIs, 4-week forecast
07_nl2sql.py         schema-grounded NL-to-SQL + sandbox + 15-question gold eval
dashboard.py         thin Streamlit app (reads artifacts + read-only DuckDB queries)
test_parity.py       pytest gate over cleaning + Q1–Q12 parity + key invariants
cfo_memo.md / ai_judgment.md / report.md / changelog.md
dataset/             raw immutable inputs (tracked so the repo is self-contained)
data_processed/      generated: zippto.duckdb, orders_clean.parquet, audit JSON (gitignored; rebuilt by 01_clean.py)
```

## Reproduce from scratch

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt

.\.venv\Scripts\python.exe 00_profile_raw.py     # raw facts vs context.md
.\.venv\Scripts\python.exe 01_clean.py           # clean + parity + build data_processed/zippto.duckdb
.\.venv\Scripts\python.exe 02_questions.py       # Q1–Q12 parity -> answer_table.md / answers.json
.\.venv\Scripts\python.exe 03_economics.py       # -> economics.md / .json
.\.venv\Scripts\python.exe 04_experiment.py      # -> experiment.md / .json   (~25 s)
.\.venv\Scripts\python.exe 05_halo.py            # -> halo.md / .json
.\.venv\Scripts\python.exe 06_forecast.py        # -> forecast.md / .json / .csv
.\.venv\Scripts\python.exe test_parity.py        # or: pytest -q test_parity.py

# Bonus 3 (live Gemini; needs an API key):
$env:GEMINI_API_KEY = "..."
.\.venv\Scripts\python.exe 07_nl2sql.py          # -> nl2sql.md / .json
.\.venv\Scripts\python.exe 07_nl2sql.py --selftest   # validate harness with a stub generator (no key)

# Dashboard:
.\.venv\Scripts\streamlit.exe run dashboard.py
```

`01_clean.py` must run before the later scripts (it creates `zippto.duckdb`). The Streamlit app rebuilds the warehouse automatically on first run if `data_processed/zippto.duckdb` is missing.

## Key methodology decisions (identical in both engines unless noted)

1. **Order of cleaning:** parse IST (`legacy_pos` UTC `Z` +05:30; `app` already IST) → canonicalise 13 city spellings to 4 → **deduplicate first** (one row per `order_id`; keep latest `created_at_ist`, tie-break `app` < `legacy_pos`) → link refunds (`order_id` minus `-R` → `parent_order_id`) → drop `is_test` (900 rows left after dedup, 17 test rows were duplicates) → derive `hour_ist`, `is_night`, `is_since_launch`, `week_num`, `is_on_time`.
2. **Refund time inheritance:** refund rows carry the parent order's `effective_ts_ist`, so `hour_ist` / `is_night` / `is_since_launch` / `week_num` are inherited from the parent, not re-derived from the refund's own timestamp.
3. **Night store cost pool:** ₹2,300 × 16 night-enabled stores × 56 nights = **₹2,060,800**, built from a complete `store_night_spine` (896 rows), all allocated to the night window — including any zero-order store-night (city split: 4 stores × 56 nights = 224 store-nights × ₹2,300 = ₹515,200 per city).
4. **Contribution margin:** `net_revenue = 0.22 × (gmv − discount) + delivery_fee` (refund rows negative), minus `rider_cost(hour_ist)` (₹58 night, ₹42 shoulder, ₹34 day), minus packaging ₹7, minus allocated night store cost.
5. **Experiment:** ITT with the full 42,000 assigned-user denominator (21,098 free_delivery / 20,902 control); refunds attach to parent customers; bootstrap = 10,000 user-level resamples, seed 42; A/A imbalance is reported honestly and addressed with regression-adjusted OLS and CUPED.
6. **Forecast:** 56 days × 5 series; origins at day 28/35/42/49; 28-day horizon; split-conformal intervals from backtest absolute residuals, bucketed by horizon week; model per series chosen by lowest backtest WAPE only (no tuning on holdout).

Full problem specification: [`context.md`](context.md) · verbatim questions: [`questions.md`](questions.md) · plan: [`implementation_plan.md`](implementation_plan.md).

## Known limitations

- 56 days of history per series is short; ML ties the 14-day moving average and was configured for small-sample stability, not tuned.
- Pre-launch randomisation shows a small any-order-rate imbalance (86.8% vs 85.8%); headline frequency lift is unchanged under OLS (+14.91%) and CUPED (+14.86%).
- PSM is observational and reported only as a contrast to the experiment.
- NL-to-SQL accuracy depends on the model and the business glossary; the 15-question gold set is small and adversarial cases were authored by us.
- The night store cost is treated as a fixed pool for contribution margin; it is a nightly binary decision, so savings require actually switching stores off at night.
