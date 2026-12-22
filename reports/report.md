# Zippto Night Owl — Public Report

**India AI Open · Round 2 (Data Analyst — Build)**  
_Generated from the repository artifacts on 22 December 2026._

This single document contains the three things the brief asks a reader to be able to check without logging in:

1. the **12-question answer table with the SQL behind every answer**, and
2. the **one-page CFO decision memo**,
3. a short method appendix pointing to the reproducible scripts for unit economics, the causal readout, and the three bonus models.

Every number below is produced by a script in this repository against `data/raw/` and reconciles across the SQL and pandas engines.

---

## Part 1 — CFO decision memo

# Zippto Night Owl — CFO Decision Memo

**To:** Chief Financial Officer, Zippto  
**From:** Data Analytics (Night Owl review)  
**Date:** 22 December 2026  
**Subject:** Night Owl after 8 weeks (weeks 9–16, launched 28 Sep 2026) — recommend **CONDITIONAL-GO (restructure, do not scale as run)**

---

## Recommendation

**Conditional-Go.** Night Owl is operationally working and has genuine incremental demand, but as currently run it loses money on every night order and the acquisition mechanic does not pay for itself. Keep night operations only under a restructured footprint and pricing; sunset if the 4-week gates below are missed.

| Decision gate (weeks 17–20) | Threshold | Status today |
| :--- | :--- | :--- |
| Night contribution margin per order | ≥ ₹0 | **−₹24.36** |
| Night orders per store-night | ≥ 50 (break-even at current AOV/fee) | **32.75** |
| Blanket free delivery | replaced by targeted / minimum-basket waiver | **live since week 9** |

---

## Three pieces of evidence

**1. Night is a loss-maker on a fully-loaded basis — the fixed store-night pool is the gap, not rider cost.**
Since launch, 29,343 delivered night orders generated ₹13.94 M GMV, ₹3.25 M net revenue after discounts, fees and refunds, and **−₹714,893 contribution margin (−₹24.36/order)** versus **+₹94.88/order** in the day. Variable contribution is positive at **+₹45.87/order**; the entire loss comes from the **₹20.6 L fixed night store cost** (16 stores × 56 nights × ₹2,300 = 896 store-nights, including zero-order store-nights) spread over too few orders. Break-even needs **50.14 orders/store-night** (we run 32.75) — or an AOV of ₹588 (we run ₹475), or an average delivery fee of ₹35.94 (we charge ₹11.58). Only Bengaluru (−₹4.69/order, 44.96 orders/store-night) and Mumbai (−₹12.34, 40.06) are near break-even; **Gurugram (−₹53.49) and Hyderabad (−₹54.67) run at 23 orders/store-night and lose ~₹55 on every order.**

**2. Free delivery lifts frequency, but the lift is novelty and the margin is negative.**
The 42,000-customer randomised test (ITT, full assigned-user denominator) shows free delivery raised night orders per assigned user by **+14.85%** (0.7467 vs 0.6501; 95% CI +10.1% to +19.9%, p < 1e-9) — but **not conversion** (+1.67%, p = 0.38) and **not AOV** (+0.21%, p = 0.71). The weekly lift decayed from **+37.9% in week 9 to +0.91% in week 16 (p = 0.79)**; the panel interaction is −0.0034 orders/user/week (p < 0.0001; Poisson rate ratio 0.9637/week). Because the promo waives the fee on every night order, contribution margin per order fell by **₹24.70** and contribution margin per assigned user fell by **₹19.52** (free ₹−26.73 vs control ₹−7.22) — about **₹0.41 M of contribution destroyed over the 8-week test** before counting the fixed store cost. The pre-launch A/A check flagged a small any-order-rate imbalance (86.8% vs 85.8%); regression-adjusted (+14.91%) and CUPED (+14.86%) estimates are unchanged, so the lift is real — the economics are not.

**3. There is no daytime halo, and demand is flat into the next 4 weeks.**
The experimental difference-in-differences on daytime orders per user is **+1.15% (p = 0.13; bootstrap CI includes 0)**; daytime AOV is flat, and the nominal daytime-GMV result is tail-driven (log1p DiD negative). Night is neither a halo nor cannibalising day. The 4-week forecast for weeks 17–20 is **14,210 night orders (95% PI 13,322–15,098), −0.5% vs the last 4 weeks** (Total series backtest WAPE 3.05%; weekly ≈ 3,552). Nothing in the demand signal will grow the volume line to break-even on its own.

---

## What "Conditional-Go" means

1. **Cut the fixed footprint to match demand (the single biggest lever).** Halving night-enabled stores from 16 to 8 (2 per city) cuts the fixed pool from ₹20.6 L to ₹10.3 L and turns night CM from −₹714,893 to **+₹315,507 (+₹10.75/order)** if current volume and delivery times hold. If a full halving is not operationally feasible, **exit night operations in Gurugram and Hyderabad** first: their combined variable CM (₹4.73 L) is smaller than the ₹10.3 L fixed cost they consume, improving total night CM by **+₹0.56 M** vs status quo (still −₹1.58 L until footprint is closed further, because Bengaluru and Mumbai are only ~5 orders/store-night short of break-even).
2. **Stop blanket free delivery.** Replace it with a **minimum-basket waiver** (waive fee only above the break-even AOV of ~₹588), a capped promo budget, or a targeted offer for the **6–12 month tenure cohort** (highest lift, +20.75%) — never a permanent universal waiver on a negative-margin order.
3. **Run to gates and decide.** Operate weeks 17–20 under the restructured footprint and track weekly: orders/store-night, CM/order, AOV, refund rate. Require **CM/order ≥ 0 and orders/store-night ≥ 50** by the end of week 20 (baseline forecast 14,210 orders). If both are not met, **Sunset** night operations and redeploy the store-night budget to day-part growth (+₹94.88/order).

---

## Risks and what we would not do

- **Fixed-cost lumpiness:** the store-night decision is a nightly binary; a half-closed footprint that keeps the same 16-store roster saves nothing. Any exit must actually switch stores off at night.
- **Service quality:** night on-time is 80.3% (better than day 66.6%); consolidating stores can lengthen delivery times and raise refunds (night refund rate is already 2.72% vs 1.81% day). Watch on-time and refunds weekly.
- **Cost assumptions:** rider cost is hour-of-day specific from the cost sheet (₹58/order at night) and the 22% goods margin is a sheet input; if rider surcharge or discount depth worsens, break-even moves further away.
- **Novelty may continue to decay:** week-16 lift is statistically zero; do not budget any ongoing promo-driven volume.
- **What we would not do:** scale free delivery nationally, or fund night expansion on the hope of a daytime halo — the experimental DiD rules it out (and an observational night-adopter comparison, after propensity matching, also shows no daytime effect, ATT +0.002 orders/user, p = 0.97).

---

### Evidence map (all numbers reproducible from the repo)

| Claim | File |
| :--- | :--- |
| 29,343 night orders; −₹24.36/order; break-even 50.14 orders/store-night; city table | `reports/economics.md` / `results/economics.json` (`nightowl/economics.py`) |
| +14.85% frequency lift; novelty decay; CM/user −₹19.52; adjusted ITT | `reports/experiment.md` / `results/experiment.json` (`nightowl/experiment.py`) |
| Daytime DiD +1.15% (p=0.13); PSM ATT +0.002 (p=0.97) | `reports/halo.md` / `results/halo.json` (`nightowl/halo.py`) |
| 14,210 orders weeks 17–20; backtest WAPE 3.05% (Total); 95% PI | `reports/forecast.md` / `results/forecast.csv` (`nightowl/forecast.py`) |
| Q1–Q12 answers with SQL | `reports/answer_table.md` (`nightowl/questions.py` / `sql/business_questions.sql`) |

---

## Part 2 — Answers to the 12 business questions (with SQL)

## Zippto Night Owl — Answers to the 12 business questions

_Auto-generated by `nightowl/questions.py`. Every answer is computed twice — DuckDB SQL (`sql/business_questions.sql`) and independent pandas code — and the two engines agree on every cell (parity gate: **PASS**). Base: `orders_clean` (335,647 cleaned rows, 316,981 delivered orders, IST times, deduped, test orders removed). Refunds (`-R` rows) inherit the parent order's time for night/day and launch-window attribution._

### Q1. How many delivered orders are there after cleaning (all 16 weeks)?

**Answer:** **316,981 delivered orders**

| delivered_orders |
| :--- |
| 316,981 |

```sql
SELECT COUNT(*) AS delivered_orders
FROM orders_clean
WHERE status = 'DELIVERED'
```

### Q2. What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.

**Answer:** Ranked by net GMV: Bengaluru ₹32,123,771.74 > Mumbai ₹29,164,027.49 > Gurugram ₹17,017,372.66 > Hyderabad ₹16,815,852.52

| city | delivered_orders | delivered_gmv | refund_gmv | net_gmv | rank |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Bengaluru | 58,749 | 32,768,928.70 | -645,156.96 | 32,123,771.74 | 1 |
| Mumbai | 53,326 | 29,750,190.00 | -586,162.51 | 29,164,027.49 | 2 |
| Gurugram | 31,009 | 17,351,666.92 | -334,294.26 | 17,017,372.66 | 3 |
| Hyderabad | 30,642 | 17,133,019.82 | -317,167.30 | 16,815,852.52 | 4 |

```sql
SELECT
    city,
    COUNT(*) FILTER (WHERE status = 'DELIVERED')                      AS delivered_orders,
    ROUND(SUM(gmv) FILTER (WHERE status = 'DELIVERED'), 2)            AS delivered_gmv,
    ROUND(SUM(gmv) FILTER (WHERE status = 'REFUNDED'), 2)             AS refund_gmv,
    ROUND(SUM(gmv), 2)                                                AS net_gmv,
    RANK() OVER (ORDER BY SUM(gmv) DESC)                              AS rank
FROM orders_clean
WHERE status IN ('DELIVERED', 'REFUNDED')
  AND is_since_launch
GROUP BY city
ORDER BY net_gmv DESC
```

### Q3. What share of orders since launch are night orders (%)?

**Answer:** **16.89%** (29,343 of 173,726 delivered orders)

| delivered_orders_since_launch | night_orders | night_order_share_pct |
| :--- | :--- | :--- |
| 173,726 | 29,343 | 16.89 |

```sql
SELECT
    COUNT(*)                                                          AS delivered_orders_since_launch,
    COUNT(*) FILTER (WHERE is_night)                                  AS night_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_night) / COUNT(*), 2)     AS night_order_share_pct
FROM orders_clean
WHERE status = 'DELIVERED'
  AND is_since_launch
```

### Q4. What is the average order value (GMV) of night orders and of day orders since launch?

**Answer:** Night **₹475.08** vs Day **₹575.30**

| order_window | delivered_orders | aov_gmv |
| :--- | :--- | :--- |
| day | 144,383 | 575.30 |
| night | 29,343 | 475.08 |

```sql
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS order_window,
    COUNT(*)                                       AS delivered_orders,
    ROUND(AVG(gmv), 2)                             AS aov_gmv
FROM orders_clean
WHERE status = 'DELIVERED'
  AND is_since_launch
GROUP BY 1
ORDER BY 1
```

### Q5. What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?

**Answer:** Night **80.31%** vs Day **66.58%**

| order_window | delivered_orders | on_time_pct |
| :--- | :--- | :--- |
| day | 144,383 | 66.58 |
| night | 29,343 | 80.31 |

```sql
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS order_window,
    COUNT(*)                                                                  AS delivered_orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2)         AS on_time_pct
FROM orders_clean
WHERE status = 'DELIVERED'
  AND is_since_launch
GROUP BY 1
ORDER BY 1
```

### Q6. What is the contribution margin per order for night and for day orders since launch (net revenue after discounts, minus rider cost, packaging and night store cost, including store-nights with no orders)?

**Answer:** Night **₹-24.36** per order vs Day **₹94.88** per order

| order_window | delivered_orders | net_revenue | rider_cost | packaging_cost | night_store_cost | contribution_margin_total | cm_per_order |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| day | 144,383 | 19,736,432.55 | 5,026,270.00 | 1,010,681.00 | 0.00 | 13,699,481.55 | 94.88 |
| night | 29,343 | 3,253,201.95 | 1,701,894.00 | 205,401.00 | 2,060,800.00 | -714,893.05 | -24.36 |

```sql
WITH pool AS (
    SELECT (SELECT COUNT(*) FROM store_night_spine)
           * (SELECT night_store_cost_per_store_per_night_inr FROM cost_sheet) AS night_store_cost
),
w AS (
    SELECT
        CASE WHEN is_night THEN 'night' ELSE 'day' END AS order_window,
        COUNT(*) FILTER (WHERE status = 'DELIVERED')            AS delivered_orders,
        SUM(net_revenue)                                        AS net_revenue,
        SUM(rider_cost)                                         AS rider_cost,
        SUM(packaging_cost)                                     AS packaging_cost
    FROM v_margin_lines
    GROUP BY 1
),
m AS (
    SELECT
        w.*,
        p.night_store_cost,
        CASE WHEN w.order_window = 'night' THEN p.night_store_cost ELSE 0 END AS allocated_night_store_cost
    FROM w CROSS JOIN pool p
)
SELECT
    order_window,
    delivered_orders,
    ROUND(net_revenue, 2)                                         AS net_revenue,
    ROUND(rider_cost, 2)                                          AS rider_cost,
    ROUND(packaging_cost, 2)                                      AS packaging_cost,
    ROUND(allocated_night_store_cost, 2)                          AS night_store_cost,
    ROUND(net_revenue - rider_cost - packaging_cost
          - allocated_night_store_cost, 2)                        AS contribution_margin_total,
    ROUND((net_revenue - rider_cost - packaging_cost
          - allocated_night_store_cost) / delivered_orders, 2)    AS cm_per_order
FROM m
ORDER BY order_window
```

### Q7. Which city has the most negative contribution margin per night order?

**Answer:** **Hyderabad** (₹-54.67 per night order)

| city | night_delivered_orders | net_revenue | rider_cost | packaging_cost | night_store_cost | contribution_margin_total | cm_per_night_order |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Hyderabad | 5,061 | 567,464.58 | 293,538.00 | 35,427.00 | 515,200.00 | -276,700.42 | -54.67 |
| Gurugram | 5,239 | 575,513.10 | 303,862.00 | 36,673.00 | 515,200.00 | -280,221.90 | -53.49 |
| Mumbai | 8,973 | 987,727.13 | 520,434.00 | 62,811.00 | 515,200.00 | -110,717.87 | -12.34 |
| Bengaluru | 10,070 | 1,122,497.14 | 584,060.00 | 70,490.00 | 515,200.00 | -47,252.86 | -4.69 |

```sql
WITH pool AS (
    SELECT sp.city,
           COUNT(*) * (SELECT night_store_cost_per_store_per_night_inr FROM cost_sheet) AS night_store_cost
    FROM store_night_spine sp
    GROUP BY sp.city
),
w AS (
    SELECT
        city,
        COUNT(*) FILTER (WHERE status = 'DELIVERED') AS night_delivered_orders,
        SUM(net_revenue)                             AS net_revenue,
        SUM(rider_cost)                              AS rider_cost,
        SUM(packaging_cost)                          AS packaging_cost
    FROM v_margin_lines
    WHERE is_night
    GROUP BY city
)
SELECT
    w.city,
    w.night_delivered_orders,
    ROUND(w.net_revenue, 2)          AS net_revenue,
    ROUND(w.rider_cost, 2)           AS rider_cost,
    ROUND(w.packaging_cost, 2)       AS packaging_cost,
    ROUND(p.night_store_cost, 2)     AS night_store_cost,
    ROUND(w.net_revenue - w.rider_cost - w.packaging_cost - p.night_store_cost, 2) AS contribution_margin_total,
    ROUND((w.net_revenue - w.rider_cost - w.packaging_cost - p.night_store_cost)
          / w.night_delivered_orders, 2) AS cm_per_night_order
FROM w
JOIN pool p USING (city)
ORDER BY cm_per_night_order ASC
```

### Q8. What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?

**Answer:** **85.72%** (7,687 of 8,968 night customers)

| night_customers | repeat_customers | night_repeat_rate_pct |
| :--- | :--- | :--- |
| 8,968 | 7,687 | 85.72 |

```sql
WITH c AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM orders_clean
    WHERE status = 'DELIVERED'
      AND is_night
      AND is_since_launch
    GROUP BY customer_id
)
SELECT
    COUNT(*)                                                        AS night_customers,
    COUNT(*) FILTER (WHERE night_orders >= 2)                       AS repeat_customers,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*), 2) AS night_repeat_rate_pct
FROM c
```

### Q9. What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?

**Answer:** Night **2.72%** vs Day **1.81%**

| order_window | refunded_gmv | delivered_gmv | refund_rate_pct |
| :--- | :--- | :--- | :--- |
| day | 1,503,782.75 | 83,063,651.18 | 1.81 |
| night | 378,998.28 | 13,940,154.26 | 2.72 |

```sql
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS order_window,
    ROUND(-SUM(CASE WHEN status = 'REFUNDED'  THEN gmv ELSE 0 END), 2)                AS refunded_gmv,
    ROUND( SUM(CASE WHEN status = 'DELIVERED' THEN gmv ELSE 0 END), 2)                AS delivered_gmv,
    ROUND(100.0 * -SUM(CASE WHEN status = 'REFUNDED'  THEN gmv ELSE 0 END)
                /  SUM(CASE WHEN status = 'DELIVERED' THEN gmv ELSE 0 END), 2)        AS refund_rate_pct
FROM orders_clean
WHERE status IN ('DELIVERED', 'REFUNDED')
  AND is_since_launch
GROUP BY 1
ORDER BY 1
```

### Q10. How many duplicate order rows did you remove?

**Answer:** **3,702 duplicate order rows removed**

| duplicate_order_rows_removed |
| :--- |
| 3,702 |

```sql
SELECT COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_order_rows_removed
FROM read_csv('data/raw/orders.csv', header = true, columns = {
    'order_id': 'VARCHAR', 'customer_id': 'VARCHAR', 'store_id': 'VARCHAR', 'rider_id': 'VARCHAR',
    'city': 'VARCHAR', 'created_at': 'VARCHAR', 'source_system': 'VARCHAR', 'status': 'VARCHAR',
    'gmv': 'DOUBLE', 'discount': 'DOUBLE', 'delivery_fee': 'DOUBLE', 'promo_code': 'VARCHAR',
    'promised_minutes': 'BIGINT', 'delivered_minutes': 'DOUBLE', 'is_test': 'BOOLEAN'
})
```

### Q11. How many raw rows have timestamps stamped in UTC?

**Answer:** **102,224 raw rows** stamped in UTC

| utc_stamped_raw_rows |
| :--- |
| 102,224 |

```sql
SELECT COUNT(*) AS utc_stamped_raw_rows
FROM read_csv('data/raw/orders.csv', header = true, columns = {
    'order_id': 'VARCHAR', 'customer_id': 'VARCHAR', 'store_id': 'VARCHAR', 'rider_id': 'VARCHAR',
    'city': 'VARCHAR', 'created_at': 'VARCHAR', 'source_system': 'VARCHAR', 'status': 'VARCHAR',
    'gmv': 'DOUBLE', 'discount': 'DOUBLE', 'delivery_fee': 'DOUBLE', 'promo_code': 'VARCHAR',
    'promised_minutes': 'BIGINT', 'delivered_minutes': 'DOUBLE', 'is_test': 'BOOLEAN'
})
WHERE created_at LIKE '%Z'
```

### Q12. Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift?

**Answer:** free_delivery **0.7467** vs control **0.6501** night orders per assigned user

**Lift:** +14.85% (`free_delivery` vs `control`, ITT — denominator = all 42,000 assigned users)

| experiment_group | assigned_users | night_orders | night_orders_per_assigned_user |
| :--- | :--- | :--- | :--- |
| control | 20,902 | 13,589 | 0.6501 |
| free_delivery | 21,098 | 15,754 | 0.7467 |

```sql
WITH users AS (
    SELECT experiment_group, COUNT(*) AS assigned_users
    FROM experiment_assignment
    GROUP BY experiment_group
),
noct AS (
    SELECT e.experiment_group, COUNT(*) AS night_orders
    FROM orders_clean o
    JOIN experiment_assignment e USING (customer_id)
    WHERE o.status = 'DELIVERED'
      AND o.is_night
      AND o.is_since_launch
    GROUP BY e.experiment_group
)
SELECT
    u.experiment_group,
    u.assigned_users,
    COALESCE(n.night_orders, 0)                                            AS night_orders,
    ROUND(COALESCE(n.night_orders, 0) * 1.0 / u.assigned_users, 4)         AS night_orders_per_assigned_user
FROM users u
LEFT JOIN noct n USING (experiment_group)
ORDER BY u.experiment_group
```

```sql
SELECT ROUND(100.0 * (MAX(CASE WHEN experiment_group = 'free_delivery' THEN rate END)
                    / MAX(CASE WHEN experiment_group = 'control'       THEN rate END) - 1), 2) AS lift_pct
FROM (
    SELECT experiment_group,
           night_orders * 1.0 / assigned_users AS rate
    FROM q12
)
```

---

## Part 3 — Method appendix (what is where)

| Analysis | Document | Scripts | Key result |
| :--- | :--- | :--- | :--- |
| Cleaning, dual-engine parity, audit | `data/processed/cleaning_audit.json` (regenerated), `README.md` | `sql/clean_orders.sql`, `nightowl/clean.py`, `nightowl/profile.py` | 340,249 raw → 335,647 cleaned rows; SQL ≡ Python cell-identical; 3,702 duplicates removed; 900 test rows removed after dedup; 102,224 UTC rows converted; 13 → 4 cities |
| Unit economics, margin waterfall, break-even | `reports/economics.md` | `nightowl/economics.py` | Night CM **−₹24.36/order** vs day **+₹94.88**; variable night CM +₹45.87; fixed store-night pool ₹2,060,800 (896 store-nights); break-even **50.14 orders/store-night** vs 32.75 actual |
| Causal experiment readout (ITT) | `reports/experiment.md` | `nightowl/experiment.py` | Frequency **+14.85%** (95% CI +10.1% to +19.9%, p < 1e-9); conversion +1.67% (p = 0.38); AOV +0.21% (p = 0.71); CM/order −₹24.70; CM/assigned user −₹19.52; novelty decays from +37.9% (wk 9) to +0.9% (wk 16); OLS-adjusted +14.91%; CUPED +14.86% |
| A/A balance & threats to validity | `reports/experiment.md` §1 | `nightowl/experiment.py` | Pre-launch any-order rate imbalanced (86.8% vs 85.8%, p = 0.0018); tenure p = 0.009; orders/GMV/AOV/city balanced; frequency lift robust to adjustment and CUPED; readout is ITT on all 42,000 assigned users |
| Bonus 1 — Daytime halo / cannibalisation | `reports/halo.md` | `nightowl/halo.py` | Experimental DiD daytime orders **+1.15%** (p = 0.13, CI includes 0); nominal GMV effect is tail-driven; PSM ATT **+0.002** (p = 0.97); no halo, no cannibalisation |
| Bonus 2 — 4-week night demand forecast | `reports/forecast.md`, `results/forecast.csv` | `nightowl/forecast.py` | Weeks 17–20 Total **14,210** (80% PI 13,763–14,657; 95% PI 13,322–15,098; −0.49% vs last 4 weeks); backtest 4-week mean WAPE: LightGBM 6.49%, MA14 6.54%, Ridge 6.80%, Holt-Winters 8.05%, Seasonal-naïve 8.51%; Total-series WAPE **3.05%**; per-series selection: Ridge (Bengaluru), LightGBM (Mumbai, Gurugram), MA14 (Hyderabad, Total); conformal coverage 80.0% / 94.5% |
| Bonus 3 — "Ask the Data" NL-to-SQL | `nightowl/nl2sql.py` (harness validated via `--selftest`, live run awaits `GEMINI_API_KEY`) | `nightowl/nl2sql.py` | Gemini → single read-only DuckDB SELECT; schema + glossary grounding; self-correction on SQL errors; 15-question gold set (12 official + 3 adversarial); exact-match comparator with alias/row-order tolerance; stub self-test passes 15/15 through the same sandbox and comparator |
| AI judgment | `reports/ai_judgment.md` | — | Where AI accelerated the build, the verification protocol, and five concrete failures caught before any number shipped |

**Reproduce:** from the repo root run `python run.py` (or `.\env\Scripts\python.exe run.py` in the pre-provisioned environment) to execute profile → clean → questions → economics → experiment → halo → forecast → report and refresh every artifact. Individual steps remain available as `python -m nightowl.profile`, `python -m nightowl.clean`, `python -m nightowl.questions`, `python -m nightowl.economics`, `python -m nightowl.experiment`, `python -m nightowl.halo`, `python -m nightowl.forecast`, `python -m nightowl.report` and `python -m nightowl.nl2sql --selftest`; a live NL-to-SQL benchmark needs `GEMINI_API_KEY`. The Streamlit dashboard (`app/dashboard.py`) is launched with `python -m streamlit run app/dashboard.py`; it is a thin read-only presentation layer over the same artifacts and DuckDB views. With uv instead of a local environment, run `uv sync` once and prefix commands with `uv run` (for example `uv run python run.py`).
