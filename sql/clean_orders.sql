-- sql/clean_orders.sql — Zippto Night Owl: canonical cleaning (DuckDB SQL engine)
-- Run from repo root:  duckdb data/processed/zippto.duckdb -c ".read sql/clean_orders.sql"
-- Produces table `orders_clean_sql` (Python twin: nightowl/clean.py -> `orders_clean_py`;
-- nightowl/clean.py runs both engines and asserts exact row-level parity).
--
-- Pipeline (identical order in both engines):
--   1. parse created_at -> created_at_ist   (legacy_pos is UTC 'Z' -> +05:30; app is IST)
--   2. canonicalise city                     (13 raw variants -> 4 cities)
--   3. deduplicate by order_id               (latest IST wins; tie -> 'app' preferred)
--   4. link refunds (-R suffix) to parent    (refund inherits parent order time)
--   5. drop test orders (is_test)
--   6. derive hour_ist, is_night, is_since_launch, week_num, is_on_time

CREATE OR REPLACE TABLE orders_clean_sql AS
WITH raw AS (
    SELECT * FROM read_csv('data/raw/orders.csv', header = true, columns = {
        'order_id': 'VARCHAR', 'customer_id': 'VARCHAR', 'store_id': 'VARCHAR', 'rider_id': 'VARCHAR',
        'city': 'VARCHAR', 'created_at': 'VARCHAR', 'source_system': 'VARCHAR', 'status': 'VARCHAR',
        'gmv': 'DOUBLE', 'discount': 'DOUBLE', 'delivery_fee': 'DOUBLE', 'promo_code': 'VARCHAR',
        'promised_minutes': 'BIGINT', 'delivered_minutes': 'DOUBLE', 'is_test': 'BOOLEAN'
    })
),
typed AS (
    SELECT
        *,
        CASE source_system
            WHEN 'legacy_pos' THEN strptime(created_at, '%Y-%m-%dT%H:%M:%SZ')
                                  + INTERVAL '5 hours 30 minutes'
            ELSE strptime(created_at, '%Y-%m-%d %H:%M:%S')
        END AS created_at_ist,
        CASE lower(trim(city))
            WHEN 'bengaluru' THEN 'Bengaluru'
            WHEN 'bangalore' THEN 'Bengaluru'
            WHEN 'blr'       THEN 'Bengaluru'
            WHEN 'mumbai'    THEN 'Mumbai'
            WHEN 'bombay'    THEN 'Mumbai'
            WHEN 'gurugram'  THEN 'Gurugram'
            WHEN 'gurgaon'   THEN 'Gurugram'
            WHEN 'hyderabad' THEN 'Hyderabad'
            WHEN 'hyd'       THEN 'Hyderabad'
        END AS city_canon
    FROM raw
),
ranked AS (
    SELECT
        *,
        row_number() OVER (
            PARTITION BY order_id
            ORDER BY created_at_ist DESC,
                     CASE source_system WHEN 'app' THEN 0 ELSE 1 END
        ) AS rn
    FROM typed
),
deduped AS (
    SELECT
        *,
        CASE WHEN status = 'REFUNDED' THEN regexp_replace(order_id, '-R$', '') ELSE NULL END AS parent_order_id
    FROM ranked
    WHERE rn = 1
),
attributed AS (
    -- refunds are separate '-R' rows stamped 6h after the parent order; for
    -- night/day, week and launch-window attribution they inherit the parent's order time
    SELECT d.*, COALESCE(p.created_at_ist, d.created_at_ist) AS effective_ts_ist
    FROM deduped d
    LEFT JOIN deduped p ON d.parent_order_id = p.order_id
),
final AS (
    SELECT
        order_id, customer_id, store_id, rider_id,
        city_canon AS city,
        created_at AS created_at_raw,
        created_at_ist,
        effective_ts_ist,
        source_system, status,
        gmv, discount, delivery_fee, promo_code,
        promised_minutes, delivered_minutes, is_test,
        parent_order_id,
        CAST(hour(effective_ts_ist) AS SMALLINT)                                    AS hour_ist,
        hour(effective_ts_ist) IN (0, 1, 2, 3)                                      AS is_night,
        effective_ts_ist >= TIMESTAMP '2026-09-28 00:00:00'                         AS is_since_launch,
        CAST(floor(date_diff('day', DATE '2026-08-03', CAST(effective_ts_ist AS DATE)) / 7.0) AS SMALLINT) + 1
                                                                                    AS week_num,
        CASE WHEN delivered_minutes IS NULL OR promised_minutes IS NULL THEN NULL
             ELSE delivered_minutes <= promised_minutes END                         AS is_on_time
    FROM attributed
    WHERE is_test = FALSE
)
SELECT * FROM final;
