# Decision Log

Judgment calls made while turning the brief (`context.md`, `questions.md`) into numbers, why each was chosen, what else was considered, and how it affects results. Rules stated in `context.md` are treated as requirements, not decisions, and are not repeated here unless an interpretation was needed.

| ID | Decision | Alternatives considered | Impact |
| :--- | :--- | :--- | :--- |
| D-01 | `legacy_pos` timestamps ending in `Z` are UTC (+05:30 → IST); `app` is already IST | Treat all as IST; drop UTC rows | 102,224 rows shift 5.5 h; night/day split correct |
| D-02 | Deduplicate **before** removing test rows | Drop tests first (would remove 917 before dedupe) | Both documented facts hold: 3,702 duplicates removed and 917 test rows; 900 test rows left after dedupe |
| D-03 | On duplicate `order_id`, keep latest `created_at_ist`; ties break `app` before `legacy_pos` | Keep first row; keep `app` always | Documented rule; deterministic and identical in SQL and pandas |
| D-04 | Refund rows inherit the parent order's `effective_ts_ist` (and therefore `hour_ist`, `is_night`, `is_since_launch`, `week_num`) | Use refund row timestamp | Refund is attributed to the same night/day window as the order it reverses |
| D-05 | Night = hours 0–3 IST (`00:00–03:59:59`); hour bands 00–04, 04–06, 06–22, 22–24 | Hour buckets 00–06; night 22–04 | Aligns with brief's 00:00–04:00 window; 04–06 band is empty and shown as `n/a` |
| D-06 | Full fixed store-night pool (16 stores × 56 nights × ₹2,300 = ₹2,060,800) allocated to night; 896-row spine built with `generate_series` so zero-order store-nights are included | Allocate by order share across day; cost only active store-nights | Night CM −₹24.36/order vs day +₹94.88; including zero-order nights matters if a store-night has no sales in future data |
| D-07 | Contribution margin = `0.22 × (gmv − discount) + delivery_fee` (negative on refunds) − rider cost(hour) − ₹7 packaging − allocated store-night cost; rider/packaging charged on delivered rows only | Include fixed overhead; allocate overhead per order | Transparent, reconciles to cost sheet; variable night CM is positive (+₹45.87) and the fixed pool drives the loss |
| D-08 | Experiment effects are intent-to-treat (ITT) over all 42,000 assigned users | Per-protocol / per-ordering-user; exposure-based | Conversion and frequency denominators include zero-order users (21,098 free / 20,902 control) |
| D-09 | Report the failed pre-launch A/A balance openly and add OLS-adjusted and CUPED estimates as robustness | Ignore A/A; switch primary metric to one that balances | Any-order rate 86.8% vs 85.8% (p = 0.0018), signup cohort p = 0.041, tenure p = 0.009 fail; adjusted +14.91% and CUPED +14.86% agree with raw +14.85% |
| D-10 | Halo primary estimate is experimental DiD on user-weeks; PSM is a descriptive secondary contrast | PSM as primary; simple before/after adopters vs non-adopters | Randomised DiD avoids selection on adoption (PSM AUC 0.51); ATT +0.002 (p = 0.97) agrees with DiD +1.15% (p = 0.13) |
| D-11 | Daytime GMV halo is declared tail-driven, not real, after winsorising / dropping top users / log1p | Report the significant +₹38.53 (p = 0.018) at face value | Robustness: winsorised +₹31.29, drop top 100 +₹33.18, log1p −0.054; order-count DiD null → verdict "no halo" |
| D-12 | Forecast protocol: 56 days × 5 series, origins at day 28/35/42/49, 28-day horizon, five model families, selection by backtest WAPE only | Single train/test split; tune on holdout | Strictly out-of-sample scoring; per-series selection is Ridge (Bengaluru), LightGBM (Mumbai, Gurugram), MA14 (Hyderabad, Total) |
| D-13 | Ridge has no raw trend index and LightGBM is kept shallow (50 trees, 4 leaves, min_child 10); no hyperparameter tuning on holdout | Keep trend feature / deeper LightGBM and report them | Initial Ridge (trend) had WAPE 10.58%, LightGBM 150 trees 7.40%; revised models reach 6.80% / 6.49%; Aggregate Total is still only tied by MA14 (3.05%) and this is reported as "partially met" |
| D-14 | Split-conformal intervals, absolute residuals pooled per forecast week from backtest origins | Normal-theory intervals on residuals; Poisson intervals | Empirical holdout coverage 80.0% (nominal 80%) and 94.5% (nominal 95%) over 330 forecasts |
| D-15 | NL-to-SQL is harness-only in this submission; no live Gemini run and no stub outputs shipped | Ship selftest results as if model results; omit NL-to-SQL | No API key was available; `results/nl2sql.json` and `reports/nl2sql.md` are absent rather than misleading; 15/15 selftest validates the pipeline |
| D-16 | Headline recommendation is **Conditional-Go** with explicit week-20 gates, not scale or immediate sunset | Scale free delivery nationally; sunset now | Night demand is real but unprofitable and novelty-driven; gates CM/order ≥ ₹0 and ≥ 50 orders/store-night, else sunset; halving footprint yields +₹315,507 CM at current volume |
| D-17 | DuckDB + Parquet are the single source of truth after cleaning; all analyses read `orders_clean`, not raw CSV | Each module reads raw CSV and re-cleans | One cleaning contract; parity gate enforces agreement; SQL and Python stay aligned |
| D-18 | Dual-engine implementations (SQL + pandas) with cell-by-cell parity as a publish gate | SQL-only or pandas-only | Catches silent bugs (reserved word, missing empty band, merge errors); adds maintenance cost accepted for an analysis deliverable |
| D-19 | Repository uses a standard package layout (`nightowl/`, `sql/`, `data/raw`, `data/processed`, `reports/`, `results/`, `app/`, `tests/`, `docs/`) | Flat numbered scripts at root (initial layout) | Clear ownership, importable package, `python -m nightowl.<module>`, dashboard + tests can import shared config |
| D-20 | Generated reports are written by scripts; curated documents are checked against `results/*.json` by `tests/test_docs.py` | All documents hand-written; tests only on code | Prevents doc drift without making every sentence generated |

---

## Details on the most consequential calls

### D-02 / D-03: Deduplicate first, latest timestamp wins

`context.md` states both "3,702 duplicate order rows" and "917 test rows" and requires deduplication before other cleaning. In the raw data 17 test rows are duplicates, so dropping tests first would remove 917 and leave only 3,685 duplicate rows, contradicting the documented duplicate count. Keeping dedupe first preserves both facts: 3,702 rows removed (1,133 exact, 2,569 dirty cross-system) and 900 test rows removed afterwards (917 raw). When an `order_id` appears in both `app` and `legacy_pos` with the same timestamp, `app` is treated as the newer system and kept. The rule is implemented identically in `sql/clean_orders.sql` and `nightowl/clean.py` and verified across all 335,647 rows.

### D-04: Refund time inheritance

Refunds are separate negative rows whose `order_id` is `<parent>-R`, often created after midnight or even days later. Deriving `is_night` or `is_since_launch` from the refund's own timestamp would move refunds into a different window from the order they reverse and distort Q9 and contribution margin. Refund rows therefore copy the parent's `effective_ts_ist`; `parent_order_id` is also stored. Zero refunds lack a parent.

### D-06: The fixed night-cost pool

The store-night cost is incurred per store per night as a binary decision: if a night-enabled store is open at night, it costs ₹2,300 whether it takes 0 or 100 orders. `store_night_spine` is therefore generated for all 16 night-enabled stores × 56 nights = 896 store-nights (₹2,060,800), independent of observed orders, and the full pool is assigned to the night window (₹515,200 per city). Day operations carry no night store cost. The economics section also reports the sensitivity levers: break-even requires 50.14 orders/store-night (actual 32.75), an AOV of ₹588.40 (actual ₹475.08), or a delivery fee of ₹35.94 (actual ₹11.58). In this dataset every store-night had at least one night delivery; the `store_night_activity` view preserves zero-order nights for future data.

### D-09: A/A imbalance

The pre-launch balance checks show the randomisation was not perfectly balanced: any-order rate 86.82% vs 85.77% (p = 0.0018), signup cohort p = 0.041, tenure 8.33 vs 8.43 months (p = 0.0088); mean orders, GMV, AOV and city mix pass. Inspecting raw assignment confirmed a genuine randomisation wobble, not a merge bug. Rather than picking a metric that balances, the report discloses the failure and re-estimates the headline frequency effect two ways: OLS with pre-launch orders, pre-launch any-order flag, tenure and city dummies (HC1 SEs) gives +14.91% (p = 1.47e-10) and CUPED using pre-launch orders gives +14.86% (p = 1.62e-10), both consistent with the raw +14.85%. The novelty-decay panel is unaffected in direction; the economics conclusion does not depend on the imbalance.

### D-13: Forecast revisions after the backtest

The first Ridge model included a raw day index as a feature. On the rolling backtest it extrapolated the recent upward level and predicted a rising trend, with WAPE 10.58% and a positive bias; a 150-tree LightGBM scored 7.40%. Both were replaced before any forecast was published: Ridge drops the trend index (alpha = 50, scaled), LightGBM is constrained (50 trees, 4 leaves, min_child_samples 10). The revised 4-week mean WAPE is LightGBM 6.49%, MA14 6.54%, Ridge 6.80%, Holt-Winters 8.05%, Seasonal-naïve 8.51%, and Total-series WAPE 3.05% for MA14 vs 3.09% for LightGBM. The honest conclusion is that with 56 days of data ML only ties a 14-day moving average at the aggregate level; the project reports the "model beats baseline" goal as partially met rather than claiming a win.

### D-15: Why no NL-to-SQL benchmark numbers ship

The NL-to-SQL harness is complete: schema/glossary prompt, read-only sandbox, retry loop, 15-question gold set and alias-aware comparator. A stub generator passes 15/15 (`python -m nightowl.nl2sql --selftest`), which validates plumbing only. No `GEMINI_API_KEY` was available in the build environment, and shipping stub scores as if they were model results would be misleading. Live results are one command away when a key is configured, and the dashboard's Ask-the-Data tab falls back to reference SQL plus a schema note when no key is present.

### D-16: Conditional-Go rather than scale or sunset

Night Owl generates genuine incremental night orders (frequency lift +14.85%, not cannibalising day, no daytime halo) and on-time performance is better at night (80.3% vs 66.6%). But it loses ₹714,893 over 8 weeks at the current footprint, the lift decays to zero by week 16, and demand is flat for weeks 17–20 (14,210 orders). Scaling would multiply the loss; immediate sunset would forgo a plausible operational fix. The memo therefore recommends a 4-week Conditional-Go: halve night-enabled stores (CM turns +₹315,507 at current volume) or exit Gurugram + Hyderabad first (+₹0.56 M), replace blanket free delivery with a minimum-basket/targeted waiver, and gate at week 20 on CM/order ≥ ₹0 and ≥ 50 orders/store-night, otherwise sunset.

---

## Open questions for the business (not answerable from the data)

- Are rider costs fully variable, or is there a minimum shift guarantee not captured in `cost_rider_by_hour.csv`?
- Can stores actually be switched off at night without breaching lease or staffing constraints? (Fixed-cost savings depend on this.)
- Is the 22% goods margin gross of wastage and payment fees?
- Does management value night order growth for strategic reasons (competitive presence, rider utilisation) beyond the 8-week contribution margin?
