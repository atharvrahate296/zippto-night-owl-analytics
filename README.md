# Zippto Night Owl — Analytics & Demand Forecasting

**Zippto Night Owl** evaluates whether Zippto's midnight-to-4:00 AM (`00:00–03:59` IST) 10-minute grocery delivery pilot is profitable, whether its 42,000-customer free-delivery test builds lasting demand, and how night volume will trend over the next four weeks.

**Verdict: Conditional-Go.** Night Owl generates genuine incremental demand (+14.85% order frequency, 85.72% repeat rate, 80.31% on-time delivery), but loses **−₹24.36 per order** once the ₹20.61 L fixed night-store pool is loaded. Halving the night-store footprint (16 → 8 stores) and replacing blanket free delivery with a minimum-basket waiver turns night contribution margin positive.

---

## Deliverables & Key Entry Points

| What to inspect | Where to look | Highlights |
| :--- | :--- | :--- |
| **Executive Report & CFO Memo** | [`reports/report.md`](reports/report.md) | One-page CFO decision memo, Q1–Q12 answer table with SQL, and method appendix |
| **Canonical Q1–Q12 Answers** | [`reports/answer_table.md`](reports/answer_table.md) | SQL ≡ pandas parity-verified answers to all 12 business questions |
| **Interactive Dashboard** | [`app/dashboard.py`](app/dashboard.py) | 4-tab Streamlit workspace: Overview, Experiment, Forecast, Ask the Data |
| **Methodology & Data Quality** | [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) | Cleaning rules, dual-engine parity gates, causal design, and conformal PIs |
| **Automated Verification** | [`tests/test_project.py`](tests/test_project.py) | 24 tests covering data parity, analytical contracts, and headless UI (`AppTest`) |

---

## Architecture & Pipeline

The project separates immutable raw data, dual-engine (DuckDB SQL + pandas) analytics, machine-readable outputs, and a modular read-only Streamlit UI:

```mermaid
flowchart LR
    Raw["data/raw/<br/>(orders, customers, stores, cost_sheet)"] --> Clean["nightowl/clean.py<br/>+ sql/clean_orders.sql"]
    Clean --> WH["data/processed/<br/>zippto.duckdb &amp; orders_clean.parquet"]
    WH --> Core["nightowl/ Analytics<br/>questions · economics · experiment<br/>halo · forecast · nl2sql"]
    Core --> Out["results/*.json, *.csv<br/>reports/*.md · figures/*.png"]
    WH --> UI["app/dashboard.py<br/>(Read-only Streamlit UI)"]
    Out --> UI
```

### Dashboard Module Structure (`app/`)

- [`app/dashboard.py`](app/dashboard.py): Slim entrypoint — page config, sidebar filters, Gemini API key settings, and tab routing.
- [`app/data.py`](app/data.py): Read-only DuckDB connection (`get_con()`, with automatic cold-start warehouse build), mtime-aware `@st.cache_data` loaders, and metric formatters.
- [`app/charts.py`](app/charts.py): Altair chart builders for the canonical Q1–Q12 browser.
- [`app/nl2sql_ui.py`](app/nl2sql_ui.py): "Ask the Data" NL-to-SQL execution, offline reference-SQL fallback, and auto-charting.
- [`app/styles.py`](app/styles.py): Light-mode CSS styling paired with [`.streamlit/config.toml`](.streamlit/config.toml).
- `app/tabs/`: Dedicated modules for `overview.py`, `experiment.py`, `forecast.py`, and `ask_data.py`.

---

## Executive Visuals

| Unit Economics Waterfall | Experiment Novelty Decay | 4-Week Demand Forecast |
| :---: | :---: | :---: |
| ![Night vs Day Margin Waterfall](figures/01_margin_waterfall.png) | ![Weekly Novelty Decay](figures/03_novelty_decay.png) | ![4-Week Night Demand Forecast](figures/06_forecast_fan.png) |

---

## Installation & Quick Start

### Option A: Setup & Run with `uv` (Recommended for Fresh Clones)

```powershell
# 1. Install uv (if not already installed)
pip install uv

# 2. Provision Python 3.11 and install pinned dependencies from pyproject.toml / uv.lock
uv sync --frozen

# 3. Launch the interactive dashboard
uv run streamlit run app/dashboard.py

# 4. Run the full analytical pipeline (optional — rebuilds warehouse & results)
uv run python run.py

# 5. Run the test suite
uv run pytest -q
```

### Option B: Pre-provisioned Workspace (`env/`)

```powershell
# Launch the interactive dashboard
.\env\Scripts\python.exe -m streamlit run app/dashboard.py

# Run the full analytical pipeline
.\env\Scripts\python.exe run.py

# Rebuild DuckDB warehouse only (auto-runs on first dashboard load if missing)
.\env\Scripts\python.exe -m nightowl.clean
```

### Individual Pipeline Modules

| Command | Output / Purpose |
| :--- | :--- |
| `python -m nightowl.run_pipeline` | Full end-to-end orchestrator (also invoked by [`run.py`](run.py)) |
| `python -m nightowl.profile` | Raw data profiling (`data/processed/raw_profile.json`) |
| `python -m nightowl.clean` | Cleaned warehouse (`zippto.duckdb`, `orders_clean.parquet`, `cleaning_audit.json`) |
| `python -m nightowl.questions` | Canonical Q1–Q12 answers (`reports/answer_table.md`, `results/answers.json`) |
| `python -m nightowl.economics` | Margin waterfall & break-even (`results/economics.json`) |
| `python -m nightowl.experiment` | Causal ITT readout, novelty & subgroups (`results/experiment.json`) |
| `python -m nightowl.halo` | Daytime DiD & 1:1 PSM halo check (`results/halo.json`) |
| `python -m nightowl.forecast` | 4-week demand forecast & conformal PIs (`results/forecast.json`, `results/forecast.csv`) |
| `python -m nightowl.report` | Assembles `reports/report.md` from the CFO memo and answer table |
| `python -m nightowl.visuals` | Six 300-DPI charts (`figures/01_margin_waterfall.png` … `06_forecast_fan.png`) |
| `python -m nightowl.nl2sql --selftest` | 15/15 NL-to-SQL sandbox self-test (live Gemini run requires `GEMINI_API_KEY`) |

---

## Key Results Summary (Weeks 9–16, Since Launch)

| # | Business Question | Answer |
| :---: | :--- | :--- |
| Q1 | Delivered orders after cleaning (all 16 weeks) | **316,981** |
| Q2 | Net GMV by city since launch | **Bengaluru ₹3.21 Cr** > Mumbai ₹2.92 Cr > Gurugram ₹1.70 Cr > Hyderabad ₹1.68 Cr |
| Q3 | Night share of delivered orders | **16.89%** (29,343 of 173,726) |
| Q4 | AOV — night vs. day | **₹475.08** vs. **₹575.30** |
| Q5 | On-time % — night vs. day | **80.31%** vs. **66.58%** |
| Q6 | Contribution margin per order — night vs. day | **−₹24.36** vs. **+₹94.88** |
| Q7 | Worst city by night CM per order | **Hyderabad −₹54.67** (Gurugram −₹53.49, Mumbai −₹12.34, Bengaluru −₹4.69) |
| Q8 | Night repeat rate (≥ 2 night orders) | **85.72%** (7,687 of 8,968) |
| Q9 | Refund rate — night vs. day | **2.72%** vs. **1.81%** |
| Q10 | Duplicate order rows removed | **3,702** |
| Q11 | Raw rows stamped in UTC (`legacy_pos`) | **102,224** |
| Q12 | Night orders per assigned user (ITT) | **0.7467 free_delivery vs. 0.6501 control → +14.85% lift** |

### Supporting Analytical Details

- **Unit economics & break-even:** 29,343 delivered night orders generated ₹13.94 M GMV and ₹3.25 M net revenue, yielding **+₹45.87/order** variable contribution margin before the **₹2,060,800** fixed store-night pool (16 stores × 56 nights × ₹2,300), resulting in **−₹714,893** total CM (**−₹24.36/order**). Break-even requires **50.14 orders/store-night** (actual 32.75), ₹588.40 AOV, or ₹35.94 delivery fee.
- **Refund treatment sensitivity:** Canonical Q6/Q7 margins include attributed refund revenue in the numerator with delivered orders in the denominator. Excluding refunds from both gives **−₹21.52/order** night CM and **+₹97.17/order** day CM; Hyderabad remains worst (−₹52.14).
- **Experiment margin & novelty:** `free_delivery` waived ₹393,850 in delivery fees; variable CM/assigned user fell **−₹12.73** (~−₹0.27 M), and fully loaded CM/assigned user fell **−₹19.52** (~−₹0.41 M). Weekly lift decayed from **+37.85% (Week 9)** to **+0.91% (Week 16, *p* = 0.79)**.
- **Coverage gap (`04:00–05:59` IST):** Zero delivered orders exist in this window across all 16 weeks (raw rows there are refund postings inheriting parent timestamps); reported as `n/a` with an explicit dashboard notice.

### Bonus Analyses

- **Daytime halo & cannibalisation:** Experimental DiD on daytime orders is **+1.15% (*p* = 0.13)** and 1:1 matched PSM ATT is **+0.002 (*p* = 0.97)** — confirming no daytime halo and no cannibalisation.
- **4-week night demand forecast (Weeks 17–20):** Aggregate `Total` projects **14,210 night orders** (80% PI **13,763–14,657**; 95% PI **13,322–15,098**; −0.49% vs. prior 4 weeks; Total WAPE 3.05%, empirical coverage 80.0% / 94.5%). Bottom-up city sum is 14,349.49 (−0.98% coherence gap).
- **"Ask the Data" (NL-to-SQL):** Schema-grounded Gemini → read-only DuckDB `SELECT` with error self-correction, 15/15 gold-set parity, and offline reference-SQL fallback when no API key is configured.

---

## Dashboard & Deployment

[`app/dashboard.py`](app/dashboard.py) is a read-only Streamlit workspace over `results/` and DuckDB (`read_only=True` connection), featuring:
- **Sidebar filters:** City, Weeks (9–16), IST Hour Band, Experiment Group, and optional session-only Gemini API key in **Settings**.
- **Four tabs:** **Overview** (live KPIs, weekly brushing, margin waterfall, CFO footprint/pricing simulator, city tables, Q1–Q12 browser), **Experiment** (ITT metrics, novelty decay, subgroup plot, A/A balance), **Forecast** (daily/weekly fan chart with 80%/95% PIs and model benchmark), and **Ask the Data** (NL-to-SQL explorer with CSV export).
- **Cloud deployment:** [`requirements.txt`](requirements.txt) is exported directly from [`uv.lock`](uv.lock) for exact reproducibility on Streamlit Community Cloud. On cold start, `app/dashboard.py` builds `data/processed/zippto.duckdb` from tracked `data/raw/orders.csv` automatically. Add `GEMINI_API_KEY` in Cloud secrets to enable live NL-to-SQL (or use offline gold-set fallback without a key).

---

## Verification & Repository Layout

```powershell
uv run pytest -q
```

- **Tests:** [`tests/test_project.py`](tests/test_project.py), [`tests/test_correctness.py`](tests/test_correctness.py), and [`tests/test_dashboard.py`](tests/test_dashboard.py) verify SQL ≡ Python parity (335,647 rows × 23 columns and Q1–Q12), analytical correctness, Gemini routing, and headless Streamlit rendering.

```text
.
├── run.py                     # Full pipeline entry point
├── app/
│   ├── dashboard.py           # Streamlit entrypoint & sidebar routing
│   ├── data.py                # DuckDB connection, cached loaders & formatters
│   ├── charts.py              # Q1–Q12 Altair chart builders
│   ├── nl2sql_ui.py           # Ask-the-Data execution, fallback & auto-charting
│   ├── styles.py              # Light-theme CSS styling
│   └── tabs/                  # Modular tab renderers (overview, experiment, forecast, ask_data)
├── nightowl/                  # Core analytics, simulator, queries & NL-to-SQL
├── sql/                       # Cleaning SQL & Q1–Q12 views
├── data/raw/                  # Immutable input datasets
├── docs/                      # Problem statement & methodology
├── reports/
│   ├── report.md              # Standalone executive & technical report (with CFO memo)
│   └── answer_table.md        # Canonical Q1–Q12 answers & SQL
├── results/                   # Machine-readable JSON/CSV outputs
├── figures/                   # Six 300-DPI executive charts
└── tests/                     # Automated test suite (24 tests)
```

## License

MIT — see [`LICENSE.md`](LICENSE.md).
