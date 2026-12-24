# Zippto Night Owl — Problem Context & Specifications

## 1. Project & Submission Context
* **Event:** India AI Open · Round 2 (Data Analyst — Gen AI · Build).
* **Timeline:** 21 Dec 2026, 12:00 AM IST – **27 Dec 2026, 11:59 PM IST** (solo, no teams).
* **Evaluation Split:** **50% Project + 50% Live AI Walkthrough** (20-minute code & methodology defense).
* **Walkthrough Focus Areas:**
  * A specific data-cleaning decision and its impact.
  * Exact contribution margin calculation methodology.
  * Whether the experiment result could be wrong (threats to validity, novelty, Simpson's paradox, A/A balance).
* **Required Public Deliverables (No Login Required):**
  1. **Public GitHub Repo:** Created after 21 Dec, with commits across the 5 days; SQL/notebooks must match report numbers.
  2. **Live Dashboard:** Power BI, Looker Studio, Metabase, Tableau Public, or Streamlit (working filters, opens in incognito).
  3. **Public Report Doc:** Google Doc, Notion, or PDF in repo containing the **12-question answer table** (with queries) and **1-page CFO memo**.
  4. **3-Line Summary (max 600 chars):** What it does, how it's built, what you'd do next.

---

## 2. Business Problem Statement
* **Company:** Zippto, a 10-minute quick-commerce grocery app operating across **4 cities** (Bengaluru, Mumbai, Gurugram, Hyderabad).
* **Initiative:** Launched **Night Owl** delivery (**00:00–04:00 IST**) 8 weeks ago (**28 September 2026, 00:00 IST**, Week 9 of the 16-week dataset).
* **Experiment:** Randomly waived the delivery fee (`free_delivery` vs. `control`) for ~50% of users at launch.
* **Core Conflict:**
  * **CFO's hypothesis:** Late-night orders burn cash (₹58/order rider cost + ₹2,300/store/night fixed cost + waived delivery fees).
  * **Growth's hypothesis:** Late-night delivery builds customer habit, repeat orders, and daytime halo.
* **Goal:** Settle the debate rigorously with cleaned data, unit economics, causal experiment analysis, and predictive modeling.

---

## 3. Dataset Inventory & Verified Schema
All files live in `data/raw/`:

| File | Rows | Key Columns & Verified Observations |
| :--- | :--- | :--- |
| `orders.csv` | 340,249 raw | `order_id, customer_id, store_id, rider_id, city, created_at, source_system, status, gmv, discount, delivery_fee, promo_code, promised_minutes, delivered_minutes, is_test`. Date range: `2026-08-03` to `2026-11-23` (16 weeks). |
| `customers.csv` | 42,000 | `customer_id, city, signup_date` |
| `experiment_assignment.csv` | 42,000 | `customer_id, experiment_group` (`free_delivery`: 21,098; `control`: 20,902), `assigned_at` (`2026-09-28`) |
| `stores.csv` | 28 | `store_id, city, night_enabled` (7 stores/city; 4 `True`, 3 `False` → **16 night-enabled stores**) |
| `riders.csv` | 240 | `rider_id, city` |
| `cost_sheet.json` | 1 | `gross_margin_on_goods`: `0.22`, `packaging_cost_per_order`: `7.0`, `night_store_cost_per_store_per_night_inr`: `2300.0` |
| `cost_rider_by_hour.csv` | 24 | `hour` (0–23 IST) → `rider_cost_per_order`: `₹58` (hrs 0–3), `₹42` (hrs 4–5, 22–23), `₹34` (hrs 6–21) |

---

## 4. Known Data Quality Issues (Verified in `orders.csv`)
* **Mixed Timezones (`source_system`):**
  * `legacy_pos`: **102,224 rows** — all stamped in **UTC** (ISO format ending in `Z`). Must add `+05:30` to convert to **IST** before windowing.
  * `app`: **238,025 rows** — stamped in **IST**.
* **Duplicate `order_id`s:** **3,702** `order_id`s appear twice (max occurrence = 2; `336,547` unique `order_id`s):
  * `1,133` exact row duplicates.
  * `2,569` cross-system / dirty duplicates (same `order_id`, differing in `source_system`/`created_at` UTC vs. IST and/or `city` spelling).
* **City Spelling Variants (13 raw → 4 canonical):**
  * `Bengaluru`: `Bengaluru`, `bengaluru `, `Bangalore`, `BLR`
  * `Mumbai`: `Mumbai`, `mumbai`, `Bombay`
  * `Gurugram`: `Gurugram`, `gurugram`, `Gurgaon`
  * `Hyderabad`: `Hyderabad`, `hyderabad `, `Hyd`
* **Order Statuses & Refunds:**
  * `DELIVERED`: 321,328 raw rows | `REFUNDED`: 10,128 raw rows | `CANCELLED`: 8,793 raw rows.
  * Refunds are **separate negative-GMV rows** with `order_id` formatted as `<original_order_id>-R`, `discount=0.0`, `delivery_fee=0.0`, and blank `delivered_minutes`.
* **Test Orders:** `is_test == True` accounts for **917 raw rows** (must be excluded).

---

## 5. Core Definitions & Unit Economics Formulas
* **Night Window:** `00:00:00` to `03:59:59` IST (hour `0, 1, 2, 3`). Everything else (`04:00`–`23:59` IST) is **Day**.
* **Since Launch:** `created_at_ist >= '2026-09-28 00:00:00'` (Weeks 9–16, 56 nights).
* **Cleaned Delivered Orders:** Non-test (`is_test = False`), deduplicated by `order_id`, `status = 'DELIVERED'`.
* **Net GMV:** `SUM(DELIVERED.gmv) + SUM(linked REFUNDED.gmv)` (since `REFUNDED.gmv` is negative).
* **Net Revenue (per `cost_sheet.json`):** `0.22 * (GMV - discount) + delivery_fee` (and adjusted for refunds where applicable).
* **Contribution Margin:**
  * `Net Revenue - rider_cost_per_order(hour_ist) - packaging_cost (₹7) - allocated_night_store_cost`
  * **Night Store Cost Rule:** `₹2,300` per `night_enabled` store per night since launch (`16 stores × 56 nights × ₹2,300 = ₹2,060,800`), **including store-nights with 0 orders**.

---

## 6. Evaluation Rubric & The 12 Business Questions
### Rubric (100 Core + 30 Bonus)
* **M1 Data Quality (12)** | **M2 Unit Economics (18)** | **M3 12 Questions (20)** | **M4 Experiment Readout (20)** | **M5 Dashboard (12)** | **M6 CFO Memo (10)** | **M7 AI Judgment (8)** | **Bonus (+30):** Daytime halo analysis, 4-week night demand forecast, "Ask the Data" chat.

### The 12 Business Questions (`questions.md`)
1. Total cleaned **delivered orders** (all 16 weeks).
2. **Net GMV** (GMV minus refunds) by city since launch, ranked.
3. **Night order share (%)** since launch.
4. **AOV (GMV)** of night vs. day orders since launch.
5. **On-time %** (`delivered_minutes <= promised_minutes`) for night vs. day since launch.
6. **Contribution margin per order** for night vs. day since launch (including zero-order store-nights).
7. **City** with the most negative contribution margin per night order.
8. **Night repeat rate** (% of night customers since launch with ≥2 night orders).
9. **Refund rate** (`|refunded GMV| / GMV %`) for night vs. day since launch.
10. **Duplicate order rows** removed.
11. **Raw rows** with timestamps stamped in UTC.
12. **Experiment:** night orders per assigned user (`free_delivery` vs. `control`) since launch, and **% lift**.

---

## 7. Implementation & Current Status

* **Stack:** Python 3.11, DuckDB, pandas, statsmodels, scikit-learn, LightGBM, Streamlit, Altair, `rich`, `matplotlib`; dependencies pinned in `pyproject.toml` + `uv.lock` with a `requirements.txt` mirror for Streamlit Cloud.
* **Layout:** `nightowl/` (analysis package, run with `python -m nightowl.<module>`), `sql/` (DuckDB cleaning + Q1–Q12 views), `figures/` (generated static charts), `app/dashboard.py` (light-mode interactive Streamlit layer) with `.streamlit/config.toml` theme tokens, `tests/test_project.py` (three categorized priority tests), `data/raw/` (tracked inputs), `results/` and `reports/` (generated artifacts), `docs/` (only `problem_statement.md` and `METHODOLOGY.md`), `.env.example` (documented Gemini variables; `.env` is gitignored).
* **Run everything:** `.\env\Scripts\python.exe run.py` (this workspace's pre-provisioned `env/`; do not recreate `.venv/`) or `python run.py` in a uv clone. Flags: `--plain` (ASCII logs), `--quiet` (summary only), `--no-profile`, `--only …`, `--skip …`. The pipeline runs profile → clean → questions → economics → experiment → halo → forecast → visuals → report and prints a final summary table. `run.py` auto-re-executes with `env/` or `.venv/` if the current interpreter lacks dependencies.
* **Tests and dashboard:** `.\env\Scripts\python.exe -m pytest -q` (3 categorized priority tests: data quality/parity, analytics/dashboard, outputs/docs scope); `.\env\Scripts\python.exe -m nightowl.visuals` renders the six 300-DPI PNGs into `figures/`; `.\env\Scripts\python.exe -m streamlit run app/dashboard.py` launches the dashboard. Dashboard sidebar **Settings** accepts a session-only user Gemini key, otherwise the server default is resolved from `.env` (`GEMINI_API_KEY` / `GOOGLE_API_KEY` / `GEMINI_MODEL`), process environment or `.streamlit/secrets.toml`.
* **Deliverables produced:** `reports/` holds exactly the 8 scoped Markdown deliverables (`answer_table.md`, `cfo_memo.md`, `ai_judgment.md`, `report.md`, `economics.md`, `experiment.md`, `halo.md`, `forecast.md`); `results/` holds `answers.json`, `economics.json`, `experiment.json`, `halo.json`, `forecast.json`, `forecast.csv` (and optionally `nl2sql.json` after a live run); `figures/` holds `01_margin_waterfall.png` through `06_forecast_fan.png`.
* **Dashboard upgrades:** light palette (`.streamlit/config.toml` + injected light CSS: #F5F7FA canvas, white cards, #245B8A accent, keyed `card_*` containers and metric cards); sidebar filters for city, weeks 9–16, four hour bands (00–04, 04–06, 06–22, 22–24) and experiment group; Overview groups live KPIs, weekly trend with brush + legend isolation, margin waterfall with Night/Day toggle (values on hover, notes in expander), two-column CFO simulator (levers left, projected metrics + scenario chart right), daily city trend with 7-day average toggle and pan/zoom, city tables and method notes behind expanders, and a bottom Q1–Q12 browser with left question radio, question hero, tailored Altair preview chart, answer table or single-metric callout, Q12 ITT lift caption and SQL expander; Experiment pairs novelty decay and subgroup lift cards, with model adjustments/A/A balance and halo notes in expanders; Forecast has a controls card, interactive fan chart and model benchmark card, with tables/notes in expanders, and Ask-the-Data has a question card plus result card with single-row summary metrics, question-aware metric selection, bar/horizontal-bar/line preview chart, CSV download and SQL expander. Dashboard charts favour hover, toggles, brushing and expandable detail. Sidebar **Settings** adds an optional session-only Gemini key (never saved) that overrides the server default; server default resolves from `.env` via the stdlib loader in `nightowl/config.py`, process environment or `.streamlit/secrets.toml`. If live Gemini fails after retries (e.g. 503 high-demand), gold-set questions fall back to offline reference SQL with a note. Pure presentation/key-source helpers live in `nightowl/dashboard_ui.py` and read-only filter queries in `nightowl/dashboard_queries.py`. Terminal output uses `rich` tables/badges/timers via `nightowl/cli.py` with plain fallback.
* **Static figures and CLI:** `nightowl/visuals.py` writes six 300-DPI 16:9 PNGs into `figures/` using the shared light palette (`NIGHT=#245B8A`, `DAY=#E9A13B`, `POS=#2A9D8F`, `NEG=#D1495B`, `NEUTRAL=#7C8798`) with concise titles, direct labels and source footers. Analysis-module CLIs and `nightowl/run_pipeline.py` print headline metric strips, comparison bars and short insight panels via `nightowl/cli.py` (with `--plain` ASCII fallback) alongside existing tables and verdicts.
* **Bonus 3 (NL-to-SQL):** harness complete and self-tested (`--selftest`, 15/15 with a stub generator); live Gemini benchmark intentionally skipped (no API key), so `reports/nl2sql.md` and `results/nl2sql.json` are absent rather than populated with stub numbers. Configure `.env` from `.env.example` or use the dashboard Settings key to run live.
* **Deployment:** Streamlit Community Cloud is deployed by the user from the GitHub repo with main file `app/dashboard.py`; no live dashboard URL has been added to the README yet. Server default key can be set as a Streamlit app secret or users can enter their own key in Settings.
