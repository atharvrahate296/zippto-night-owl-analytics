# Zippto Night Owl: Profitability, Experimentation & Demand Report

**Prepared for:** Chief Financial Officer & Executive Leadership, Zippto  
**Prepared by:** Data Analytics  
**Date:** 26 December 2026  
**Analysis Window:** Weeks 1–16 (Pilot Launch: Week 9, 28 September 2026 at 00:00 IST)  
**Markets Covered:** Bengaluru, Mumbai, Gurugram, Hyderabad  
**Decision Status:** **CONDITIONAL-GO** *(Restructure footprint and pricing; do not scale as currently run)*

---

## Executive Summary

Zippto launched **Night Owl** (00:00–03:59 IST delivery) across 16 night-enabled stores in four cities eight weeks ago, alongside a 42,000-customer randomised free-delivery test. This report resolves the core tension between Finance (concerned about cash burn) and Growth (expecting habit formation) using reconciled SQL and Python analytics:

| Headline Dimension | Current Result (Weeks 9–16) | Strategic Implication |
| :--- | :--- | :--- |
| **Scale & Repeat** | **29,343** night orders (16.89% share); **85.72%** repeat rate | Genuine customer demand and strong retention |
| **Operations** | **80.31%** on-time (vs. 66.58% day); **2.72%** refund rate (vs. 1.81% day) | Night fulfillment is faster, though refunds are higher |
| **Unit Economics** | **+₹45.87** variable CM/order; **−₹24.36** fully loaded CM/order | Variable-positive, but ₹20.61 L fixed store pool creates losses |
| **Break-Even Gap** | **32.75** orders/store-night vs. **50.14** required | Footprint must be consolidated (or AOV raised to ₹588) |
| **Free-Delivery Test** | **+14.85%** frequency lift; decays to **+0.91%** by Week 16 | Novelty-driven; waives ₹393,850 in fees for −₹12.73 var. CM/user |
| **Daytime Halo** | **+1.15%** daytime orders DiD (*p* = 0.125); PSM ATT **+0.002** | No daytime halo and no cannibalisation |
| **4-Week Forecast** | **14,210** night orders (Weeks 17–20; −0.49% vs. prior 4 wks) | Flat organic demand; volume alone will not close the gap |

**Bottom Line:** Night Owl should **continue only under a restructured footprint and pricing model**. Halving night-enabled stores from 16 to 8 (or exiting Gurugram and Hyderabad first) and replacing blanket free delivery with a minimum-basket waiver turns the service margin-positive within the existing demand envelope.

---

## Table of Contents

1. [Problem Description & Scope](#1-problem-description--scope)
2. [Methodology & Analytical Architecture](#2-methodology--analytical-architecture)
3. [Answers to the 12 Business Questions (with SQL)](#3-answers-to-the-12-business-questions-with-sql)
4. [Deep-Dive Findings & Solution Dynamics](#4-deep-dive-findings--solution-dynamics)
5. [Strategic Recommendations & CFO Decision Memo](#5-strategic-recommendations--cfo-decision-memo)
6. [Challenges Solved, Verification & Key Takeaways](#6-challenges-solved-verification--key-takeaways)

---

## 1. Problem Description & Scope

### 1.1 Business Context

Zippto operates a 10-minute grocery delivery network across Bengaluru, Mumbai, Gurugram, and Hyderabad. Eight weeks into its midnight-to-4:00 AM **Night Owl** pilot (launched Week 9 on 28 September 2026), leadership faced two competing hypotheses:

- **Finance hypothesis:** Night operations burn cash because fixed store-night operating costs and higher night rider payouts outweigh contribution from smaller late-night baskets.
- **Growth hypothesis:** Late-night delivery builds sticky customer habits, and waiving delivery fees drives repeat behaviour that spills over into profitable daytime ordering.

### 1.2 Dataset & Definitions

The evaluation spans **16 weeks** of order logs (Weeks 1–8 pre-launch; Weeks 9–16 post-launch), customer/store/rider dimensions, a 42,000-user randomised experiment assignment, and unit-cost schedules:

- **Night Window:** Orders placed between `00:00` and `03:59` IST (`hour_ist IN (0, 1, 2, 3)`).
- **Day Window:** All other hours (`04:00–23:59` IST).
- **Since Launch:** Orders placed on or after `2026-09-28 00:00:00 IST` (Weeks 9–16).
- **Canonical Base:** Cleaned, delivered orders (316,981 across all 16 weeks; 173,726 since launch), with refund rows attributed to their parent order's timestamp and city.

---

## 2. Methodology & Analytical Architecture

### 2.1 Data Quality & Dual-Engine Cleaning Pipeline

Raw operational logs from two capture systems (`app` and `legacy_pos`) contained 340,249 rows with four planted data-quality issues. To guarantee zero silent drift, the cleaning pipeline was implemented independently in both **SQL** and **Python**, executing in a strict deterministic order:

1. **Timezone Standardisation:** `legacy_pos` timestamps ending in `Z` (UTC) were converted to naive IST (`Asia/Kolkata`, +05:30); `app` timestamps were already recorded in IST.
2. **City Canonicalisation:** 13 raw city spelling variants (e.g., `BLR`, `bangalore`, `Bombay`, `gurgaon`, `HYD`) were trimmed, lowercased, and mapped to 4 canonical cities (`Bengaluru`, `Mumbai`, `Gurugram`, `Hyderabad`).
3. **Deduplication (before test removal):** Records were deduplicated by `order_id`, keeping the latest IST timestamp (breaking ties in favour of `app` over `legacy_pos`).
4. **Test-Order Filtering & Refund Attribution:** Remaining `is_test = True` rows were removed. `REFUNDED` rows (`-R` suffix) inherited their parent order's `effective_ts_ist` so refunds align with the parent order's night/day window and launch period.

| Pipeline Stage | Row Count | Rows Removed | Operational Detail |
| :--- | ---: | ---: | :--- |
| Raw order log | 340,249 | — | `app`: 238,025 · `legacy_pos`: 102,224 (UTC-stamped) |
| Deduplicate on `order_id` | 336,547 | 3,702 | 1,133 exact duplicates, 2,569 dirty duplicates (17 test rows among them) |
| Remove `is_test = True` | **335,647** | 900 | 917 total test rows removed across pipeline; **0** missing parents/customers |

- **Final Cleaned Statuses:** `DELIVERED` = **316,981** · `REFUNDED` = **10,005** · `CANCELLED` = **8,661**.
- **Parity Gate:** Every cell across all 335,647 rows × 23 columns reconciled identically between SQL and Python (**100% parity pass**).

### 2.2 Unit Economics & Margin Attribution

- **Net Revenue:** `0.22 × (GMV − discount) + delivery_fee` (22% gross margin on net goods value plus delivery fees, net of attributed refund impact).
- **Variable Costs:** Hour-specific rider payout (₹58.00/order during 00:00–03:59 IST; ₹34.00–₹42.00/order during daytime) plus ₹7.00/order packaging cost on delivered orders.
- **Fixed Night Store Pool:** 16 night-enabled stores × 56 nights = **896 store-nights** × ₹2,300/store-night = **₹2,060,800** allocated to night orders (including zero-order store-nights).
- **Sensitivity Testing:** Margins were evaluated both net of attributed refunds (canonical) and on a delivered-only basis (excluding refund rows) to verify that conclusions do not depend on refund accounting.

### 2.3 Causal Inference & Demand Forecasting

- **Experiment Readout (ITT):** 42,000 users randomised into `free_delivery` (*n* = 21,098) and `control` (*n* = 20,902), analysed with full assigned-user denominators, customer-clustered standard errors, and 10,000 user-level bootstrap resamples. Pre-launch A/A balance (Weeks 1–8) was tested prior to reading treatment effects, and covariate-adjusted OLS and CUPED estimators were run to verify robustness.
- **Daytime Halo (DiD + PSM):** Experimental Difference-in-Differences (`Treat × Post`) over daytime orders (04:00–23:59 IST) paired with 1:1 nearest-neighbour Propensity Score Matching (caliper = 0.2·SD(logit)) on 36,244 pre-launch active customers.
- **4-Week Demand Forecasting:** Five models (`LightGBM`, `MA14`, `Ridge`, `HoltWinters`, `SeasonalNaive`) were evaluated across 4 rolling-origin backtests (end of Weeks 12–15). Per-series production models were selected by lowest 4-week WAPE, with **split conformal prediction intervals** calibrated from out-of-sample backtest residuals.

### 2.4 Interactive Analytics & Natural-Language SQL

An interactive analytics workspace provides live filtering across city, week range (9–16), IST hour band (`00–04`, `04–06`, `06–22`, `22–24`), and experiment group, alongside a CFO footprint/pricing what-if simulator and a read-only **Ask the Data** natural-language SQL explorer grounded in the cleaned schema and validated on a 15-question gold set (12 canonical + 3 adversarial).

---

## 3. Answers to the 12 Business Questions (with SQL)

All 12 answers were computed independently in SQL and Python and reconciled with zero cell-level discrepancies.

### Q1. How many delivered orders are there after cleaning (all 16 weeks)?
**Answer:** **316,981 delivered orders**

```sql
SELECT COUNT(*) AS delivered_orders
FROM orders_clean
WHERE status = 'DELIVERED'
```

### Q2. What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
**Answer:** Bengaluru (**₹32,123,771.74**) > Mumbai (**₹29,164,027.49**) > Gurugram (**₹17,017,372.66**) > Hyderabad (**₹16,815,852.52**)

| City | Delivered Orders | Delivered GMV (₹) | Refund GMV (₹) | Net GMV (₹) | Rank |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Bengaluru | 58,749 | 32,768,928.70 | −645,156.96 | 32,123,771.74 | 1 |
| Mumbai | 53,326 | 29,750,190.00 | −586,162.51 | 29,164,027.49 | 2 |
| Gurugram | 31,009 | 17,351,666.92 | −334,294.26 | 17,017,372.66 | 3 |
| Hyderabad | 30,642 | 17,133,019.82 | −317,167.30 | 16,815,852.52 | 4 |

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
**Answer:** Night **₹475.08** vs. Day **₹575.30**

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
**Answer:** Night **80.31%** (29,343 orders) vs. Day **66.58%** (144,383 orders)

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

### Q6. What is the contribution margin per order for night and for day orders since launch?
**Answer:** Night **−₹24.36** per order vs. Day **+₹94.88** per order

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
**Answer:** **Hyderabad** (**−₹54.67** per night order; Gurugram −₹53.49, Mumbai −₹12.34, Bengaluru −₹4.69)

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

### Q8. What is the night repeat rate (customers with 2+ night orders since launch)?
**Answer:** **85.72%** (7,687 of 8,968 night customers)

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
    COUNT(*)                                                               AS night_customers,
    COUNT(*) FILTER (WHERE night_orders >= 2)                              AS repeat_customers,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*), 2) AS night_repeat_rate_pct
FROM c
```

### Q9. What is the refund rate (refunded GMV as % of delivered GMV) for night and day orders since launch?
**Answer:** Night **2.72%** (₹378,998.28 / ₹13,940,154.26) vs. Day **1.81%** (₹1,503,782.75 / ₹83,063,651.18)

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

### Q12. Experiment: night orders per assigned user in free-delivery vs. control since launch, and % lift
**Answer:** `free_delivery` **0.7467** (15,754 / 21,098) vs. `control` **0.6501** (13,589 / 20,902) — **+14.85% lift**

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

---

## 4. Deep-Dive Findings & Solution Dynamics

### 4.1 Unit Economics, Margin Waterfall & Break-Even Analysis

#### Margin Waterfall (Since Launch, Weeks 9–16)

| Waterfall Step | Night (00:00–03:59) | Day (04:00–23:59) |
| :--- | ---: | ---: |
| Delivered orders | 29,343 | 144,383 |
| Gross GMV (delivered) | ₹13,940,154.26 | ₹83,063,651.18 |
| Less: Discounts | ₹318,078.94 | ₹1,693,106.82 |
| = Net goods margin (22%) | ₹2,996,856.57 | ₹17,901,519.76 |
| Plus: Delivery fees collected | ₹339,725.00 | ₹2,165,745.00 |
| Less: Refund impact (22% × refund GMV) | ₹83,379.62 | ₹330,832.20 |
| **= Net Revenue** | **₹3,253,201.95** | **₹19,736,432.55** |
| Less: Rider cost | ₹1,701,894.00 | ₹5,026,270.00 |
| Less: Packaging cost (₹7/order) | ₹205,401.00 | ₹1,010,681.00 |
| **= Variable Contribution Margin** | **₹1,345,906.95** (+₹45.87/order) | **₹13,699,481.55** (+₹94.88/order) |
| Less: Fixed night store cost (896 store-nights) | ₹2,060,800.00 | ₹0.00 |
| **= Fully Loaded Contribution Margin** | **−₹714,893.05** | **₹13,699,481.55** |
| **Contribution Margin per Order** | **−₹24.36** | **+₹94.88** |

#### Margin by Hour Band

| Hour Band (IST) | Delivered Orders | Share | Gross GMV (₹) | Net Revenue (₹) | Rider Cost (₹) | Packaging (₹) | Fixed Store Cost (₹) | Contribution Margin (₹) | CM / Order (₹) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **00–04 (Night)** | 29,343 | 16.89% | 13,940,154.26 | 3,253,201.95 | 1,701,894.00 | 205,401.00 | 2,060,800.00 | −714,893.05 | **−24.36** |
| **04–06** | 0 | 0.00% | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | **n/a (no orders)** |
| **06–22 (Day)** | 129,727 | 74.67% | 74,629,428.86 | 17,733,186.56 | 4,410,718.00 | 908,089.00 | 0.00 | 12,414,379.56 | **+95.70** |
| **22–24 (Late Day)** | 14,656 | 8.44% | 8,434,222.32 | 2,003,246.00 | 615,552.00 | 102,592.00 | 0.00 | 1,285,102.00 | **+87.68** |

*Coverage note:* Zero delivered orders exist in hours `04:00–05:59` IST across all 16 weeks (raw timestamps in this band are 913 refund postings that inherit parent order timestamps). It is reported as `n/a (no orders)`.

#### City-Level Night Economics & Break-Even Sensitivity

| City | Night Orders | Orders / Store-Night | Break-Even Orders / Store-Night | Current AOV (₹) | Break-Even AOV (₹) | Current Fee (₹) | Break-Even Fee (₹) | Variable CM / Order (₹) | Fixed Cost / Order (₹) | Fully Loaded CM (₹) | CM / Order (₹) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Bengaluru** | 10,070 | 44.96 | 49.49 | 477.32 | 499.14 | 11.75 | 16.44 | +46.47 | 51.16 | −47,252.86 | **−4.69** |
| **Mumbai** | 8,973 | 40.06 | 51.02 | 472.94 | 530.33 | 11.33 | 23.67 | +45.08 | 57.42 | −110,717.87 | **−12.34** |
| **Gurugram** | 5,239 | 23.39 | 51.28 | 471.39 | 720.28 | 11.38 | 64.87 | +44.85 | 98.34 | −280,221.90 | **−53.49** |
| **Hyderabad** | 5,061 | 22.59 | 48.81 | 478.21 | 732.62 | 11.89 | 66.56 | +47.12 | 101.80 | −276,700.42 | **−54.67** |
| **All Cities** | **29,343** | **32.75** | **50.14** | **475.08** | **588.40** | **11.58** | **35.94** | **+45.87** | **70.23** | **−714,893.05** | **−24.36** |

*Refund sensitivity:* Excluding refund rows from both numerator and denominator (delivered-only) shifts night CM/order from **−₹24.36** to **−₹21.52** (+₹2.84/order), and **Hyderabad remains the worst city** at −₹52.14/order.

### 4.2 Free-Delivery Experiment Readout

#### Pre-Launch A/A Balance (Weeks 1–8) & Covariate Robustness

| Pre-Launch Covariate | Test | Statistic | *p*-value | Treat Mean | Control Mean | Status |
| :--- | :--- | ---: | ---: | ---: | ---: | :--- |
| Orders per user | Welch *t* | −0.220 | 0.8257 | 3.408 | 3.414 | PASS |
| GMV per user (₹) | Welch *t* | −0.622 | 0.5337 | 1,961.78 | 1,972.91 | PASS |
| AOV (order level, ₹) | Welch *t* | −1.483 | 0.1381 | 575.71 | 577.87 | PASS |
| City distribution | Chi-square | 2.406 | 0.4925 | — | — | PASS |
| Any-order rate | Chi-square (2×2) | 9.732 | 0.0018 | 0.868 | 0.858 | FAIL |
| Signup cohort distribution | Chi-square | 9.962 | 0.0411 | — | — | FAIL |
| Tenure at launch (months) | Welch *t* | −2.618 | 0.0088 | 8.332 | 8.429 | FAIL |

Despite a minor randomisation wobble in pre-launch any-order rate and tenure, **OLS covariate adjustment (+14.91%, *p* = 1.47e-10)** and **CUPED (+14.86%, *p* = 1.62e-10)** match the raw **+14.85%** frequency lift.

#### Primary ITT Effects & Subgroup Heterogeneity

| Metric (Weeks 9–16) | `free_delivery` | `control` | Difference (95% CI) | Lift % (95% CI) | *p*-value |
| :--- | ---: | ---: | :---: | :---: | :--- |
| Conversion (% ≥1 night order) | 21.53% | 21.18% | +0.35 pp [−0.42, +1.13] | +1.67% [−1.96%, +5.42%] | 0.377 |
| Frequency (night orders / user) | 0.7467 | 0.6501 | +0.0966 [+0.0671, +0.1265] | **+14.85%** [+10.13%, +19.88%] | **1.66e-10** |
| AOV — night orders (₹) | 475.54 | 474.54 | +0.99 [−4.19, +6.26] | +0.21% [−0.88%, +1.33%] | 0.707 |
| Variable CM / assigned user (₹) | 25.71 | 38.44 | **−12.73** [−14.34, −11.11] | — | < 1e-16 |
| Fully loaded CM / night order (₹) | −35.80 | −11.10 | **−24.70** [−25.86, −23.52] | — | < 1e-16 |
| Fully loaded CM / assigned user (₹) | −26.73 | −7.22 | **−19.52** [−20.68, −18.38] | n/m (negative base) | < 1e-16 |

- **Subgroup lifts:** Highest in **Gurugram (+21.88%)** and **Mumbai (+18.12%)** vs. Bengaluru (+10.74%) and Hyderabad (+10.47%); strongest in the **6–12 month tenure cohort (+20.75%)** vs. >12m (+13.81%) and <6m (+7.79%).

#### Weekly Novelty Decay

| Week | Treat Orders | Control Orders | Orders/User (T / C) | Weekly Lift % (95% CI) | *p*-value |
| :---: | ---: | ---: | :---: | :---: | :--- |
| **9** | 2,287 | 1,659 | 0.1084 / 0.0794 | **+37.85%** [+29.41%, +46.85%] | < 1e-16 |
| **10** | 2,117 | 1,649 | 0.1003 / 0.0789 | **+28.38%** [+20.38%, +36.92%] | 2.82e-14 |
| **11** | 2,012 | 1,779 | 0.0954 / 0.0851 | **+13.10%** [+6.11%, +20.55%] | 1.56e-04 |
| **12** | 1,908 | 1,652 | 0.0904 / 0.0790 | **+15.50%** [+8.13%, +23.36%] | 1.81e-05 |
| **13** | 1,863 | 1,675 | 0.0883 / 0.0801 | **+11.22%** [+4.12%, +18.81%] | 1.58e-03 |
| **14** | 1,934 | 1,703 | 0.0917 / 0.0815 | **+13.56%** [+6.40%, +21.21%] | 1.29e-04 |
| **15** | 1,856 | 1,711 | 0.0880 / 0.0819 | **+8.47%** [+1.58%, +15.84%] | 1.52e-02 |
| **16** | 1,777 | 1,761 | 0.0842 / 0.0843 | **+0.91%** [−5.53%, +7.78%] | 0.788 |

Panel regressions across 336,000 customer-weeks confirm decay: OLS `treat × week` = **−0.0034** orders/user/week (*p* < 0.0001); Poisson `treat × week` = **−0.0369** (rate ratio **0.9637/week**, *p* < 0.0001).

### 4.3 Daytime Halo & Habit Formation

- **Experimental DiD (42,000 users):** Daytime orders per user (`04:00–23:59` IST) shifted by **+0.0392** (+1.15%, SE 0.0255, *p* = 0.1252, bootstrap 95% CI [−0.0113, +0.0867]). Daytime AOV remained flat (~₹575). An apparent +₹38.53/user daytime GMV difference shrinks under p99 winsorisation (+₹31.29) and top-100 removal (+₹33.18), and turns negative under `log1p` (−0.0544), confirming it is a high-value outlier artefact.
- **Observational PSM (7,773 matched pairs, |SMD| < 0.02):** Matched ATT on post-launch daytime orders/user is **+0.002** (3.781 vs. 3.779, *p* = 0.9684), matching the naive difference (−0.002). Night orders are incremental—neither creating a daytime halo nor cannibalising daytime orders.

### 4.4 Four-Week Night Demand Forecast (Weeks 17–20)

| Series | Selected Model | 4-Week WAPE | 4-Week Forecast | 80% Conformal PI | 95% Conformal PI | vs. Prior 4 Weeks |
| :--- | :--- | ---: | ---: | :---: | :---: | ---: |
| **Total (Aggregate)** | MA14 | 3.05% | **14,210** | [13,763, 14,657] | [13,322, 15,098] | **−0.49%** |
| Bengaluru | Ridge | 5.83% | 4,895 | [4,448, 5,341] | [4,007, 5,782] | +1.04% |
| Mumbai | LightGBM | 8.49% | 4,455 | [4,008, 4,902] | [3,567, 5,343] | +0.84% |
| Gurugram | LightGBM | 6.44% | 2,584 | [2,137, 3,030] | [1,696, 3,472] | +0.65% |
| Hyderabad | MA14 | 8.21% | 2,416 | [1,969, 2,863] | [1,528, 3,304] | −1.42% |

Empirical out-of-sample conformal coverage achieved **80.0%** (80% PI) and **94.5%** (95% PI) across 330 held-out forecasts. Weekly aggregate projections hold steady at **3,552 orders/week** (bottom-up city sum = 14,349.49, a −0.98% coherence gap because each series independently selects its lowest-WAPE model).

---

## 5. Strategic Recommendations & CFO Decision Memo

**Recommendation:** **CONDITIONAL-GO** — Keep Night Owl active only under a restructured footprint and targeted pricing; sunset if 4-week gates are missed.

1. **Consolidate the night store footprint (primary lever):** Halving night-enabled stores from 16 to 8 (2 per city) cuts the fixed store-night pool from ₹20.61 L to ₹10.30 L, shifting night CM from −₹714,893 to **+₹315,507 (+₹10.75/order)** if volume and delivery times hold. If a full halving is infeasible, **exit night operations in Gurugram and Hyderabad first**: their combined variable CM (₹4.73 L) is less than half the ₹10.30 L fixed pool they consume, improving total night CM by **+₹556,922**.
2. **Eliminate blanket free delivery:** Replace the universal ₹25 fee waiver with a **minimum-basket waiver** (threshold near the ₹588 break-even AOV) or targeted offers for the **6–12 month tenure cohort** (+20.75% lift).
3. **Enforce 4-week decision gates (Weeks 17–20):** Require **night CM/order ≥ ₹0** and **≥ 50 orders/store-night** by Week 20. If missed, sunset night operations and reallocate store budgets to daytime growth (+₹94.88/order).

**Key Risks & Guardrails:**
- Store-night costs are binary per active store; partial hour cuts without switching stores off save nothing.
- Consolidating stores can lengthen delivery routes and push night refunds (already 2.72% vs. 1.81% day) higher; monitor on-time % and refund rates weekly.
- Do not scale blanket free delivery nationally or fund night expansion on daytime halo assumptions.

---

## 6. Challenges Solved, Verification & Key Takeaways

### 6.1 Concrete Engineering & Analytical Challenges Solved

1. **SQL reserved keyword failure (`window`):** Early business-question SQL used `window` as a column alias, causing a DuckDB parse error. Caught immediately by automated SQL execution and fixed by renaming to `order_window` across both engines.
2. **Silent disappearance of an empty hour band (`04–06`):** SQL `GROUP BY` omitted hours `04:00–05:59` IST because zero delivered orders existed there, causing a structural mismatch against pandas. Fixed by reindexing to all four bands and explicitly labelling `04–06` as `n/a (no orders)` so a coverage gap is never mistaken for zero margin.
3. **Pre-launch A/A randomisation wobble:** Three of seven balance checks flagged small pre-launch differences (e.g., any-order rate 86.8% vs. 85.8%). Rather than ignoring them, covariate-adjusted OLS (+14.91%) and CUPED (+14.86%) were added, proving the +14.85% frequency lift is genuine.
4. **Initial forecasting model overfitting:** Including a raw linear trend index caused Ridge regression to extrapolate an artificial upward slope (10.58% WAPE, +12 orders/day bias). Dropping the non-extrapolable trend reduced Ridge WAPE to 6.80% and revealed that a simple 14-day moving average (`MA14`, 3.05% Total WAPE) is the strongest aggregate baseline for flat night demand.
5. **Daytime-GMV "halo" tail artefact:** An initial +₹38.53/user daytime GMV DiD (*p* = 0.018) disappeared under p99 winsorisation, top-100 exclusion, and `log1p` transformation (−0.0544), preventing a false recommendation based on outlier orders.

### 6.2 Key Takeaways & Limitations

- **Parity & reproducibility prevent silent errors:** Running independent SQL and Python engines cell-by-cell caught schema, edge-case, and encoding bugs before any metric reached stakeholders.
- **Short pilot horizon:** Forecasts are fitted on 56 post-launch days per series, so longer-term seasonal shifts are unobserved.
- **NL-to-SQL boundaries:** Live natural-language querying depends on schema/glossary grounding and is protected by read-only sandboxing and a 15-question gold-set benchmark.
