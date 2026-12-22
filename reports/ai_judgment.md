# Zippto Night Owl — AI Judgment (M7)

_What AI did, what was verified, and where it was wrong._

## 1. Where AI accelerated the work

- **Dual-engine pipeline scaffolding.** The DuckDB cleaning script (`sql/clean_orders.sql`), the independent pandas twin (`nightowl/clean.py`), the parity gate, and the dimension views were drafted by AI and then debugged against the real data — compressing what would be 1–2 days of ETL plumbing into a few hours.
- **Statistical implementation.** AI produced the first versions of the cluster-robust OLS/Poisson panel (`nightowl/experiment.py`), the 10,000-resample chunked user-level bootstrap, the 1:1 caliper propensity matching (`nightowl/halo.py`), the rolling-origin backtest and split-conformal intervals (`nightowl/forecast.py`).
- **Modeling and benchmark harness.** LightGBM/Ridge recursive forecasting with lag/rolling/calendar feature builders, the WAPE/RMSE/sMAPE benchmark tables, the rolling-origin design, and the 15-question NL-to-SQL gold set + read-only sandbox + alias-based result comparator (`nightowl/nl2sql.py`).
- **Narrative and inspection.** Turning JSON outputs into the CFO memo, answer table, and this document; drafting SQL for the 12 business questions.

AI was used as a pair-programmer and analyst-assistant on top of the written spec (`context.md`, `implementation_plan.md`); every number in the deliverables is computed by a script in this repo, not written from memory.

## 2. Verification protocol (what we actually checked)

1. **Raw-data reconciliation (`nightowl/profile.py`):** all documented raw facts re-derived from `data/raw/orders.csv`: 340,249 rows, app 238,025 / legacy_pos 102,224, status counts, 917 test rows, 336,547 unique order_ids, 3,702 duplicate ids, 13 city variants, 16 night-enabled stores, 42,000 experiment users with 21,098 / 20,902 split.
2. **SQL ≡ Python cleaning parity (`nightowl/clean.py`):** the DuckDB and pandas engines are compared **cell-by-cell on all 335,647 cleaned rows × 23 columns**; `PARITY PASS` and `ALL CHECKS PASS: True`. Canonical `orders_clean` is promoted from the SQL engine and exported to Parquet; DuckDB and Parquet are the single source of truth for SQL and Python answers.
3. **Q1–Q12 parity (`nightowl/questions.py`):** every question computed twice (DuckDB views in `sql/business_questions.sql` and independent pandas) and compared cell-by-cell — 13/13 result sets PASS. `results/answers.json` is the machine-readable contract; `reports/answer_table.md` shows the SQL behind each answer.
4. **Economics SQL cross-check (`nightowl/economics.py`):** hour-band aggregates recomputed from `v_margin_lines` and asserted equal to the pandas table (`PASS`).
5. **Experiment integrity (`nightowl/experiment.py`):** ITT denominator fixed at all 42,000 assigned users; refunds attached to parent orders by `parent_order_id`; cell means reconcile to the Q12 totals; A/A tests on pre-launch outcomes run before reading any treatment effect; adjusted OLS and CUPED re-estimate the headline effect (+14.91% / +14.86% vs raw +14.85%).
6. **Halo robustness (`nightowl/halo.py`):** DiD coefficient checked against a 10,000-resample bootstrap CI; the nominal daytime-GMV result re-tested with 99th-percentile winsorising, dropping the top 100 users, and log1p (all show it is a tail effect).
7. **Forecast honesty (`nightowl/forecast.py`):** every model re-fitted at 4 rolling origins and scored only on unseen days; conformal intervals checked for empirical coverage on the holdout (80% PI → 80.0%, 95% PI → 94.5%); per-series model selection is by lowest backtest WAPE, and the report states plainly that ML models only tie the 14-day moving average.
8. **NL-to-SQL harness (`nightowl/nl2sql.py --selftest`):** stub generator passes 15/15 through the same sandbox, comparator and scoring path; live Gemini results are written to `results/nl2sql.json` / `reports/nl2sql.md` when an API key is supplied.

## 3. Concrete failures caught during the build

**Failure 1 — reserved keyword broke the question SQL.** `sql/business_questions.sql` used `window` as a column alias for night/day; DuckDB rejected it at parse time (`syntax error at or near ","`). Caught immediately because the script executes the SQL before comparing anything. Fix: renamed the alias to `order_window` in both engines; parity then passed 13/13. No number was produced from the broken query.

**Failure 2 — a band with zero orders silently disappeared from the SQL cross-check.** `nightowl/economics.py`'s SQL group-by omitted the 04:00–05:59 band because there are **no delivered orders at all** in those hours. The pandas table had the band with `cm_per_order = None`, and the parity lookup raised `KeyError: '04-06'`. Fix: reindex the SQL result to all four bands with zeros, and render the empty band as `n/a (no orders)`. This is a nice example of a parity test catching a shape mismatch rather than a number mismatch.

**Failure 3 — the A/A check failed, and that was signal, not noise.** Three of seven pre-launch balance tests came back significant (any-order rate 86.8% vs 85.8%, p = 0.0018; signup cohort p = 0.041; tenure p = 0.009), while mean orders/GMV/AOV and city mix were balanced. The first instinct was to look for a merge bug; checking the raw assignment showed it was a genuine randomisation wobble. Instead of waving it away, we added regression-adjusted and CUPED estimates of the primary frequency effect — both agree with the raw +14.85% lift (+14.91% / +14.86%), so the conclusion is robust. The memo and `reports/experiment.md` report the imbalance openly.

**Failure 4 — the first forecasting model was worse than a moving average.** The initial Ridge model extrapolated the raw `trend index` feature and forecast a rising trend, giving WAPE 10.58% with a +12-order bias; LightGBM with 150 trees fared little better (7.40%). The backtest exposed this. Fix: the linear model drops the non-extrapolable raw trend (Ridge α=50, WAPE 6.80; LightGBM with shallower 50-tree config 6.49), and the report states the honest result — no model materially beats the 14-day moving average (Total WAPE 3.05%), so the 14-day MA is the production model for the aggregate Total and Hyderabad series, with Ridge (Bengaluru) and LightGBM (Mumbai, Gurugram) marginally ahead on their series (per-series selection by backtest WAPE: 5.83–6.61% across the four cities). The original "model beats baselines" gate is therefore reported as **partially met** (beats Seasonal Naïve and Holt-Winters clearly; the best models only tie the 14-day MA, and the Total forecast is −0.5% vs the last 4 weeks either way).

**Failure 5 — the daytime-GMV "halo" was a tail artefact.** The first DiD run showed a significant +₹38.5/user daytime GMV effect (p = 0.018), which could have been written up as a halo. Robustness checks (winsorising at p99: +₹31; dropping top 100 users: +₹33; log1p DiD: −0.054) showed it came from a handful of high-value day orders, while the order-count DiD was insignificant (+1.15%, p = 0.13). The memo therefore reports **no halo**.

**Smaller issues caught by the parity/typing gates:** duplicate `city` column after canonicalisation in the pandas engine; `statsmodels` 0.15 result objects being label-indexed (changed to `.iloc`); pandas 3.1 `pd.cut` requiring `Timestamp` bins; the 04:00–05:59 empty band; `₹` crashing the Windows cp1252 console (UTF-8 reconfigure). Each was a crash or a failing assertion — none reached a reported number.

## 4. What a human still owns

- **Judgment calls:** dedup-before-test (so both documented facts hold: 3,702 duplicate rows removed and 917 test rows), refund-time inheritance, full fixed pool assigned to night, ITT denominator of all 42,000 users. These are documented in `context.md`/`reports/answer_table.md` and applied identically in both engines.
- **Limitations to keep in view:** the A/A imbalance noted above; the forecast is fit on only 56 days per city and ML hyperparameters were chosen for small-sample stability on a short pilot, not tuned on the holdout; PSM is observational and is reported only as a contrast to the experiment; NL-to-SQL accuracy is only as good as the model and the glossary — the gold set is small (15 questions) and the adversarial cases were chosen by us.
- **Reproducibility:** seed 42 everywhere; all modules run from the repo root in the uv-managed environment (`uv sync`, then `uv run python -m nightowl.run_pipeline`) and regenerate every artifact in the repo (see `README.md`).
