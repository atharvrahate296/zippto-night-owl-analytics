-- sql/business_questions.sql — Zippto Night Owl: the 12 business questions (DuckDB SQL engine)
-- Run from repo root:  duckdb data/processed/zippto.duckdb -c ".read sql/business_questions.sql"
-- Then: SELECT * FROM q01; ... SELECT * FROM q12;
--
-- Requires canonical `orders_clean` + dim views (created by nightowl/clean.py).
-- Views created: cost_sheet, v_margin_lines, night_calendar, store_night_spine,
--                store_night_activity, q01 .. q12, q12_lift
-- Conventions:
--   * "delivered orders"  = orders_clean WHERE status='DELIVERED' (deduped, non-test, IST)
--   * "since launch"      = is_since_launch (effective_ts_ist >= 2026-09-28 00:00 IST)
--   * refunds (-R rows) inherit the parent order's time -> is_night / is_since_launch
--   * margin constants come from data/raw/cost_sheet.json + data/raw/cost_rider_by_hour.csv
--     (cost_sheet via read_json_auto below so numbers are never hard-coded)

-- ---------------------------------------------------------------------------
-- Reference / helper views
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW cost_sheet AS
SELECT * FROM read_json_auto('data/raw/cost_sheet.json');

-- 16 night-enabled stores x 56 nights (2026-09-28 .. 2026-11-22) = 896 store-nights,
-- including store-nights with zero orders (fixed cost still incurred).
CREATE OR REPLACE VIEW night_calendar AS
SELECT CAST(d AS DATE) AS night_date
FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) AS t(d);

CREATE OR REPLACE VIEW store_night_spine AS
SELECT s.store_id, s.city, c.night_date
FROM stores s
CROSS JOIN night_calendar c
WHERE s.night_enabled;

CREATE OR REPLACE VIEW store_night_activity AS
SELECT
    sp.store_id, sp.city, sp.night_date,
    COUNT(o.order_id) FILTER (WHERE o.status = 'DELIVERED') AS night_delivered_orders,
    COALESCE(SUM(o.gmv) FILTER (WHERE o.status = 'DELIVERED'), 0) AS night_delivered_gmv
FROM store_night_spine sp
LEFT JOIN orders_clean o
       ON o.store_id = sp.store_id
      AND o.status = 'DELIVERED'
      AND o.is_night
      AND o.is_since_launch
      AND CAST(o.effective_ts_ist AS DATE) = sp.night_date
GROUP BY ALL;

-- One row per delivered order + refund row (since launch) with margin build-up:
--   net revenue = gm*(gmv - discount) + delivery_fee   (refund rows: gm*gmv, negative)
--   rider cost  = cost_rider_by_hour(hour_ist)          (delivered rows only)
--   packaging   = packaging_cost_per_order              (delivered rows only)
--   night store cost is a fixed pool (store_night_spine x night cost), applied in q06/q07
CREATE OR REPLACE VIEW v_margin_lines AS
SELECT
    o.order_id, o.city, o.is_night, o.status, o.hour_ist, o.store_id, o.customer_id,
    o.effective_ts_ist,
    (SELECT gross_margin_on_goods FROM cost_sheet) * (o.gmv - o.discount) + o.delivery_fee AS net_revenue,
    CASE WHEN o.status = 'DELIVERED' THEN cr.rider_cost_per_order ELSE 0 END AS rider_cost,
    CASE WHEN o.status = 'DELIVERED'
         THEN (SELECT packaging_cost_per_order FROM cost_sheet) ELSE 0 END   AS packaging_cost,
    o.gmv, o.discount, o.delivery_fee
FROM orders_clean o
LEFT JOIN cost_rider_by_hour cr ON cr.hour = o.hour_ist
WHERE o.status IN ('DELIVERED', 'REFUNDED')
  AND o.is_since_launch;

-- ---------------------------------------------------------------------------
-- Q1. Total cleaned delivered orders (all 16 weeks)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW q01 AS
SELECT COUNT(*) AS delivered_orders
FROM orders_clean
WHERE status = 'DELIVERED';

-- ---------------------------------------------------------------------------
-- Q2. Net GMV (GMV minus refunds) by city since launch, ranked
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW q02 AS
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
ORDER BY net_gmv DESC;

-- ---------------------------------------------------------------------------
-- Q3. Night share of delivered orders since launch (%)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW q03 AS
SELECT
    COUNT(*)                                                          AS delivered_orders_since_launch,
    COUNT(*) FILTER (WHERE is_night)                                  AS night_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_night) / COUNT(*), 2)     AS night_order_share_pct
FROM orders_clean
WHERE status = 'DELIVERED'
  AND is_since_launch;

-- ---------------------------------------------------------------------------
-- Q4. Average order value (GMV) of night vs day orders since launch
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW q04 AS
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS order_window,
    COUNT(*)                                       AS delivered_orders,
    ROUND(AVG(gmv), 2)                             AS aov_gmv
FROM orders_clean
WHERE status = 'DELIVERED'
  AND is_since_launch
GROUP BY 1
ORDER BY 1;

-- ---------------------------------------------------------------------------
-- Q5. On-time % (delivered_minutes <= promised_minutes) night vs day since launch
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW q05 AS
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS order_window,
    COUNT(*)                                                                  AS delivered_orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2)         AS on_time_pct
FROM orders_clean
WHERE status = 'DELIVERED'
  AND is_since_launch
GROUP BY 1
ORDER BY 1;

-- ---------------------------------------------------------------------------
-- Q6. Contribution margin per order, night vs day, since launch
--     (net revenue after discounts & refunds, minus rider cost, packaging and
--      the full night store-cost pool including store-nights with zero orders)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW q06 AS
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
ORDER BY order_window;

-- ---------------------------------------------------------------------------
-- Q7. City with the most negative contribution margin per night order
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW q07 AS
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
ORDER BY cm_per_night_order ASC;

-- ---------------------------------------------------------------------------
-- Q8. Night repeat rate: % of night customers (since launch) with >= 2 night orders
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW q08 AS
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
FROM c;

-- ---------------------------------------------------------------------------
-- Q9. Refund rate (|refunded GMV| / delivered GMV %) night vs day since launch
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW q09 AS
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
ORDER BY 1;

-- ---------------------------------------------------------------------------
-- Q10. Duplicate order rows removed  (raw 340,249 rows -> 336,547 unique order_ids)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW q10 AS
SELECT COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_order_rows_removed
FROM read_csv('data/raw/orders.csv', header = true, columns = {
    'order_id': 'VARCHAR', 'customer_id': 'VARCHAR', 'store_id': 'VARCHAR', 'rider_id': 'VARCHAR',
    'city': 'VARCHAR', 'created_at': 'VARCHAR', 'source_system': 'VARCHAR', 'status': 'VARCHAR',
    'gmv': 'DOUBLE', 'discount': 'DOUBLE', 'delivery_fee': 'DOUBLE', 'promo_code': 'VARCHAR',
    'promised_minutes': 'BIGINT', 'delivered_minutes': 'DOUBLE', 'is_test': 'BOOLEAN'
});

-- ---------------------------------------------------------------------------
-- Q11. Raw rows with timestamps stamped in UTC (created_at ends with 'Z')
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW q11 AS
SELECT COUNT(*) AS utc_stamped_raw_rows
FROM read_csv('data/raw/orders.csv', header = true, columns = {
    'order_id': 'VARCHAR', 'customer_id': 'VARCHAR', 'store_id': 'VARCHAR', 'rider_id': 'VARCHAR',
    'city': 'VARCHAR', 'created_at': 'VARCHAR', 'source_system': 'VARCHAR', 'status': 'VARCHAR',
    'gmv': 'DOUBLE', 'discount': 'DOUBLE', 'delivery_fee': 'DOUBLE', 'promo_code': 'VARCHAR',
    'promised_minutes': 'BIGINT', 'delivered_minutes': 'DOUBLE', 'is_test': 'BOOLEAN'
})
WHERE created_at LIKE '%Z';

-- ---------------------------------------------------------------------------
-- Q12. Experiment (ITT): night orders per assigned user, free_delivery vs control,
--      and % lift.  Denominator = ALL assigned users (42,000), not just orderers.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW q12 AS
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
ORDER BY u.experiment_group;

CREATE OR REPLACE VIEW q12_lift AS
SELECT ROUND(100.0 * (MAX(CASE WHEN experiment_group = 'free_delivery' THEN rate END)
                    / MAX(CASE WHEN experiment_group = 'control'       THEN rate END) - 1), 2) AS lift_pct
FROM (
    SELECT experiment_group,
           night_orders * 1.0 / assigned_users AS rate
    FROM q12
);
