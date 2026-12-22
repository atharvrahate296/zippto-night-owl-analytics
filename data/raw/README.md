# Zippto Night Owl dataset (v1.1)

India AI Open, Round 2, Data Analyst (Build). These files are the immutable raw inputs for the project and are tracked in git. Do not edit them in place; all cleaning happens downstream (`sql/clean_orders.sql` + `nightowl/clean.py`).

- `orders.csv` — about 340,000 raw order rows over 16 weeks (from 3 August 2026), with promo codes, delivery fees, promised and delivered minutes, refunds (negative rows, status `REFUNDED`) and real-world mess: duplicates, city spellings, UTC and IST timestamps mixed (`source_system`), test orders.
- `customers.csv`, `stores.csv`, `riders.csv` — dimensions.
- `experiment_assignment.csv` — each customer's group (`free_delivery` or `control`) for the night free-delivery experiment.
- `cost_sheet.json`, `cost_rider_by_hour.csv` — margin, packaging, night store and rider costs.

The 12 business questions and their definitions are in [`../../questions.md`](../../questions.md); the full problem specification is [`../../context.md`](../../context.md). Column-by-column schemas, cleaning rules and metric definitions are in [`../../docs/DATA_DICTIONARY.md`](../../docs/DATA_DICTIONARY.md).

v1.1 adds `questions.md` (now at the repo root) and this note; the data files are unchanged from v1.
