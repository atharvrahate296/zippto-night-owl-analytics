# Data Dictionary

Reference for every input file in `data/raw/`, the cleaning contract that produces `data/processed/`, and the metric definitions used across the project. Source of truth for business rules: [`../context.md`](../context.md) and [`../questions.md`](../questions.md).

---

## 1. Raw inputs (`data/raw/`, tracked, immutable)

### 1.1 `orders.csv` — 340,249 rows

| Column | Type (clean) | Notes |
| :--- | :--- | :--- |
| `order_id` | VARCHAR | Unique order key; refund rows use `<parent_order_id>-R` |
| `customer_id` | VARCHAR | Joins `customers.csv` / `experiment_assignment.csv` |
| `store_id` | VARCHAR | Joins `stores.csv` |
| `rider_id` | VARCHAR | Joins `riders.csv` |
| `city` | VARCHAR → canonical | 13 raw spellings; canonical: `Bengaluru`, `Mumbai`, `Gurugram`, `Hyderabad` |
| `created_at` | VARCHAR → TIMESTAMP | `source_system = 'legacy_pos'`: UTC ISO string ending in `Z`; `app`: IST string |
| `source_system` | VARCHAR | `app` (238,025 rows) or `legacy_pos` (102,224 rows, all UTC) |
| `status` | VARCHAR | `DELIVERED` (321,328 raw), `REFUNDED` (10,128), `CANCELLED` (8,793) |
| `gmv` | DOUBLE | Gross order value; **negative on refund rows** |
| `discount` | DOUBLE | 0 on refund rows |
| `delivery_fee` | DOUBLE | 0 on refund rows |
| `promo_code` | VARCHAR | Nullable |
| `promised_minutes` | INTEGER | Promised delivery time |
| `delivered_minutes` | DOUBLE | Nullable (blank on refunds/cancellations) |
| `is_test` | BOOLEAN | 917 raw rows; must be excluded |

Raw facts verified by `nightowl/profile.py` against `context.md`:

| Fact | Value |
| :--- | ---: |
| Raw rows | 340,249 |
| `app` rows | 238,025 |
| `legacy_pos` rows (UTC, `Z` suffix) | 102,224 |
| `DELIVERED` / `REFUNDED` / `CANCELLED` raw rows | 321,328 / 10,128 / 8,793 |
| Test rows (`is_test = true`) | 917 |
| Unique `order_id`s | 336,547 |
| Duplicate `order_id` rows | 3,702 (1,133 exact, 2,569 dirty cross-system) |
| Raw city spellings | 13 → 4 canonical |
| Date span | 2026-08-03 → 2026-11-23 (16 weeks; week 1 starts Mon 2026-08-03) |

### 1.2 Dimension and assignment files

| File | Rows | Schema | Notes |
| :--- | ---: | :--- | :--- |
| `customers.csv` | 42,000 | `customer_id, city, signup_date` | `signup_date` is DATE; used for tenure at launch |
| `stores.csv` | 28 | `store_id, city, night_enabled` | 7 per city; 4 `night_enabled` per city → 16 night-enabled stores |
| `riders.csv` | 240 | `rider_id, city` | 60 per city |
| `experiment_assignment.csv` | 42,000 | `customer_id, experiment_group, assigned_at` | `free_delivery` 21,098 / `control` 20,902; assigned 2026-09-28 |
| `cost_sheet.json` | 1 | `gross_margin_on_goods: 0.22`, `packaging_cost_per_order: 7.0`, `night_store_cost_per_store_per_night_inr: 2300.0` | Loaded via `nightowl.config.load_costs()` |
| `cost_rider_by_hour.csv` | 24 | `hour` (0–23 IST), `rider_cost_per_order` | ₹58 for hours 0–3; ₹42 for 4–5 and 22–23; ₹34 for 6–21 |

`data/raw/README.md` is the original dataset note (paths updated for this repo's layout).

---

## 2. Cleaning contract (`sql/clean_orders.sql` ≡ `nightowl/clean.py`)

Both engines apply the same deterministic steps in this order, then are compared cell-by-cell on all rows × columns (`PARITY PASS` required) before `orders_clean` is promoted from the SQL output.

| Step | Rule | Effect |
| :--- | :--- | :--- |
| 1. Parse timestamps to IST | `legacy_pos` (`Z`): UTC + 05:30 → naive IST. `app`: already naive IST. | 102,224 rows shifted to IST |
| 2. Canonicalise city | Trim + lowercase, map spelling variants: Bengaluru/Bangalore/BLR, Mumbai/Bombay, Gurugram/Gurgaon, Hyderabad/Hyd | 13 → 4 cities |
| 3. Deduplicate | `ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY created_at_ist DESC, app-first, row order)` keep `rn = 1` | Removes **3,702** rows (340,249 → 336,547). 17 of the removed rows were test rows. |
| 4. Link refunds | For `status = 'REFUNDED'`, `parent_order_id = regexp_replace(order_id, '-R$', '')`; parent must exist (0 orphans) | Refund rows copy parent `effective_ts_ist`, so time windows inherit from the parent |
| 5. Drop test rows | `is_test = FALSE` | Removes **900** rows after dedup (917 raw; 17 were duplicates) |
| 6. Derive columns | `hour_ist`, `is_night`, `is_since_launch`, `week_num`, `is_on_time`, `effective_ts_ist` | See §3 |

Final canonical table `orders_clean`: **335,647 rows** (DELIVERED 316,981; REFUNDED 10,005; CANCELLED 8,661), exported to `data/processed/orders_clean.parquet`.

---

## 3. `orders_clean` columns

| Column | Type | Definition / meaning |
| :--- | :--- | :--- |
| `order_id` | VARCHAR | Unique row key (refund rows end in `-R`) |
| `customer_id` | VARCHAR | Customer key |
| `store_id` | VARCHAR | Store key |
| `rider_id` | VARCHAR | Rider key |
| `city` | VARCHAR | Canonical city |
| `created_at_raw` | VARCHAR | Original timestamp string |
| `created_at_ist` | TIMESTAMP | Parsed timestamp converted to IST |
| `effective_ts_ist` | TIMESTAMP | Order time for time windows: `created_at_ist` for normal rows, **parent's** `created_at_ist` for `REFUNDED` rows |
| `source_system` | VARCHAR | `app` or `legacy_pos` |
| `status` | VARCHAR | `DELIVERED`, `REFUNDED`, `CANCELLED` |
| `gmv` | DOUBLE | Gross order value; negative for refunds |
| `discount` | DOUBLE | Discount amount (0 on refunds) |
| `delivery_fee` | DOUBLE | Delivery fee charged (0 on refunds) |
| `promo_code` | VARCHAR | Promo code, nullable |
| `promised_minutes` | INTEGER | Promised delivery minutes |
| `delivered_minutes` | DOUBLE | Actual delivery minutes, nullable |
| `is_test` | BOOLEAN | Always false in the canonical table (kept for audit) |
| `parent_order_id` | VARCHAR | Refund rows only: parent `order_id`; null otherwise |
| `hour_ist` | INTEGER | Hour of `effective_ts_ist` (0–23) |
| `is_night` | BOOLEAN | `hour_ist IN (0, 1, 2, 3)` → 00:00–03:59:59 IST |
| `is_since_launch` | BOOLEAN | `effective_ts_ist >= 2026-09-28 00:00:00` (week 9 onward) |
| `week_num` | INTEGER | `floor((date(effective_ts_ist) - 2026-08-03) / 7) + 1`, 1–16 |
| `is_on_time` | BOOLEAN (nullable) | `CASE WHEN delivered_minutes IS NULL OR promised_minutes IS NULL THEN NULL ELSE delivered_minutes <= promised_minutes END` |

Invariants checked by `nightowl.clean` and `tests/test_parity.py`: 0 duplicate `order_id`, 0 test rows, 4 cities, 0 refunds without a parent, 0 orders with customers missing from `customers.csv`, `week_num` 1–16, 29,343 delivered night orders over 56 distinct nights since launch.

---

## 4. Warehouse objects (`data/processed/zippto.duckdb`)

Created by `nightowl.clean` (SQL file `sql/clean_orders.sql`):

| Object | Type | Grain / purpose |
| :--- | :--- | :--- |
| `orders_clean` | TABLE | Canonical 335,647 cleaned rows (promoted from SQL-engine output) |
| `orders_clean_sql`, `orders_clean_py` | TABLE | The two engine outputs kept for the parity audit |
| `stores`, `customers`, `experiment_assignment`, `riders`, `cost_rider_by_hour` | VIEW | Typed views over `data/raw/*.csv` |
| `cost_sheet` | VIEW | Single-row view over `cost_sheet.json` |
| `night_calendar` | VIEW | 56 dates, 2026-09-28 … 2026-11-22 |
| `store_night_spine` | VIEW | 16 night-enabled stores × 56 nights = **896 store-nights**, built via `generate_series` so zero-order store-nights are included |
| `store_night_activity` | VIEW | Spine left-joined to delivered night orders: `night_delivered_orders`, `night_delivered_gmv` per store-night (zero-order rows preserved) |
| `v_margin_lines` | VIEW | Delivered + refund rows since launch with `net_revenue = gm*(gmv − discount) + delivery_fee`; refund rows keep their negative `net_revenue` and get zero rider/packaging cost |

Added by `nightowl.questions` from `sql/business_questions.sql`:

| Object | Type | Purpose |
| :--- | :--- | :--- |
| `q01` … `q12` | VIEW | SQL result for each business question (column aliases match `reports/answer_table.md`) |
| `q12_lift` | VIEW | ITT lift % computed from `q12` |

The DuckDB file is read-only at query time for the dashboard and tests.

---

## 5. Metric definitions and edge cases

| Metric | Definition |
| :--- | :--- |
| Delivered orders | `status = 'DELIVERED'` |
| Net GMV | `SUM(gmv)` over `status IN ('DELIVERED','REFUNDED')` and `is_since_launch` (refund `gmv` is negative) |
| Night / Day | `is_night = TRUE` (00:00–03:59 IST) vs `NOT is_night` (04:00–23:59 IST) |
| Since launch | `is_since_launch = TRUE`: `effective_ts_ist >= 2026-09-28 00:00:00` |
| AOV | `AVG(gmv)` over delivered orders |
| On-time % | `100 * AVG(is_on_time)` over delivered orders |
| Refund rate | `100 * (-SUM(gmv) WHERE status='REFUNDED') / SUM(gmv WHERE status='DELIVERED')`, split by `is_night` (inherited from parent) |
| Net goods margin | `0.22 × (gmv − discount)` (negative on refund rows) |
| Net revenue | `net_goods_margin + delivery_fee` (summed over delivered and attributed refund rows) |
| Rider cost | `rider_cost_per_order(hour_ist)` on delivered rows only; 0 on refund/cancel rows |
| Packaging | ₹7 per delivered order |
| Night store cost pool | 896 store-nights × ₹2,300 = **₹2,060,800**, allocated in full to the night window (₹515,200 per city = 224 store-nights); day window gets 0 |
| Contribution margin (CM) | `net_revenue − rider_cost − packaging_cost − allocated_night_store_cost` |
| Night repeat rate | Among customers with ≥ 1 delivered night order since launch, % with ≥ 2 |
| ITT night orders per assigned user | Delivered night orders since launch placed by a group's users ÷ **all** assigned users in that group (including zero-order users) |

**Reserved-word gotcha:** `window` is a reserved keyword in DuckDB; the night/day label alias is `order_window` everywhere.

**Empty hour band gotcha:** there are no delivered orders in 04:00–05:59 IST; the 4-band economics table renders that band as `n/a (no orders)` and reindexes SQL results to all four bands before comparing.

---

## 6. Generated audit artifacts (`data/processed/`, gitignored)

| File | Written by | Contents |
| :--- | :--- | :--- |
| `raw_profile.json` | `nightowl.profile` | Raw counts, dimension checks, null analysis, context.md reconciliation (`all_checks_pass: true`) |
| `cleaning_audit.json` | `nightowl.clean` | Before/after reconciliation, per-week counts, parity block, 20 boolean checks (`all_checks_pass: true`) |
| `zippto.duckdb` | `nightowl.clean` + `nightowl.questions` | Analytical warehouse described in §4 |
| `orders_clean.parquet` | `nightowl.clean` | Canonical `orders_clean` export used by all pandas analyses |
