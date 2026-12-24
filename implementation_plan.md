# Implementation Plan — CLI UX, Visual Outputs & Interactive Dashboard

**Project:** Zippto Night Owl Analytics (`zippto-night-owl`)  
**Scope:** Elevate terminal outputs, add approachable static visual outputs, and upgrade Streamlit dashboard & graph interactivity — **without breaking analytical parity, existing `results/*.json` contracts, or `tests/test_docs.py` scope gates.**

---

## 0. Non-Negotiable Constraints (Read Before Editing)

Every agent working on this plan must preserve these invariants:

1. **Zero analytical drift:** Do not alter cleaning logic, DuckDB views (`sql/*.sql`), or statistical calculations (`results/*.json`, `data/processed/cleaning_audit.json`). All `tests/test_parity.py` assertions must continue to pass.
2. **`reports/` and `results/` scope contract (`tests/test_docs.py`):**
   - `reports/` must contain **only** the 8 scoped `.md` files (plus optional `nl2sql.md`). **Never** write `.png`, `.svg`, `.html`, or subdirectories inside `reports/`.
   - `results/` must contain **only** the 7 scoped `.json`/`.csv` files.
   - Any code in `nightowl/*.py` matching `REPORTS / "..."` or `RESULTS / "..."` is regex-checked by `tests/test_docs.py`. Place all generated charts in a dedicated top-level **`figures/`** directory (`FIGURES_DIR = ROOT / "figures"` in `nightowl/config.py`).
3. **Windows console & environment:**
   - Keep `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` (or equivalent) so `₹`, `−`, and box-drawing characters never crash on Windows `cp1252`.
   - Use `.\env\Scripts\python.exe` in this workspace (or `uv run` in fresh clones). Keep `pyproject.toml` and `requirements.txt` in sync if any dependency (e.g., `rich`, `plotly`) is added.
4. **No live API key required:** The pipeline, visuals, tests, and dashboard must run cleanly offline without `GEMINI_API_KEY`.

---

## Phase 1 — Structured & Readable Terminal Outputs

**Problem:** Modules currently print raw Python dicts, unformatted `DataFrame.to_string()` dumps, and plain `=== HEADER ===` banners with no visual hierarchy, color, or progress feedback during long steps (`experiment` ~27s, `profile` ~16s, `clean` ~15s, `forecast` ~15s).

### 1.1 Create `nightowl/cli.py` (shared terminal presentation helper)
- **Dependency:** Add `rich>=13.7` to `pyproject.toml` and `requirements.txt` (with a clean stdlib fallback if `rich` is unavailable).
- **Capabilities to provide:**
  - `console`: Shared `rich.console.Console` configured for UTF-8 and safe non-TTY fallback (so CI logs and redirected files stay clean without ANSI garbage).
  - `step_banner(step_name, module_path)`: Clean panel/rule header for pipeline steps.
  - `status_badge(ok: bool)` / `verdict_panel(title, verdict, details)`: Consistent `[PASS]` (green) / `[FAIL]` (red) / `[WARN]` (yellow) formatting.
  - `kv_table(title, rows)` and `df_table(title, df, formats=...)`: Clean aligned tables with right-aligned numbers, `₹` currency formatting, and `%` formatting instead of raw dict prints.
  - `progress_spinner(label)` / `step_timer`: Live elapsed-time feedback for slow operations (bootstraps, PSM, rolling-origin backtests).

### 1.2 Upgrade CLI output in each `nightowl/` module
- **`nightowl/run_pipeline.py`:**
  - Add `--plain` / `--quiet` flags (and respect `NO_COLOR` / non-TTY) for CI or log-only runs.
  - Print a final **Pipeline Summary Table** at the end of `run.py` showing each step, status (`PASS`/`SKIP`), duration (s), and key artifacts written.
- **`nightowl/profile.py`:** Replace raw `print(f"rows=...")` dict dumps with a structured **Raw Data Summary** table and a **Reconciliation Checklist** (`[PASS]`/`[FAIL]` table).
- **`nightowl/clean.py`:** Replace plain `=== CLEANING AUDIT ===` lines with a **Row-Flow Funnel Table** (`340,249 raw → -3,702 dupes → -900 test → 335,647 clean`), status/source breakdown, and a highlighted **SQL ≡ Python Parity** badge.
- **`nightowl/questions.py`:** Render the 13 parity checks as a compact status grid and Q1–Q12 answers as a clean two-column summary table.
- **`nightowl/economics.py`:** Format the Night vs Day Margin Waterfall, Hour-Band table, City Night P&L, and Break-Even Sensitivity as currency/percentage-aligned tables with negative values highlighted in red.
- **`nightowl/experiment.py`:** Format A/A balance (highlighting the 3 `FAIL` rows clearly), ITT effects, Subgroup lifts, and Weekly Novelty Decay as aligned tables; wrap the 10,000-resample bootstrap in a progress spinner.
- **`nightowl/halo.py`:** Format Experimental DiD and PSM balance (SMD before → after) as side-by-side tables with clear "No Halo / No Cannibalisation" verdict panel.
- **`nightowl/forecast.py`:** Format the Backtest Leaderboard (highlighting lowest WAPE per series), Conformal Coverage, and 4-Week Forecast Summary as aligned tables.
- **`nightowl/nl2sql.py`:** Format the 15-question benchmark/selftest results with latency, attempts, and pass/fail badges.

**Acceptance Criteria (Phase 1):**
- `.\env\Scripts\python.exe run.py` completes with clean, aligned tables and zero `cp1252` encoding errors.
- `.\env\Scripts\python.exe run.py --plain` produces clean ASCII/plain-text logs suitable for CI.

---

## Phase 2 — Approachable & Readable Visual Outputs (`figures/`)

**Problem:** `matplotlib` is already in `pyproject.toml`, but the pipeline produces **zero charts**. Stakeholders reading `reports/` or `README.md` only see dense Markdown tables.

### 2.1 Add `FIGURES_DIR` and `nightowl/visuals.py`
- Update `nightowl/config.py`: add `FIGURES_DIR = ROOT / "figures"` and include it in `ensure_dirs()`.
- Create `nightowl/visuals.py` (runnable standalone via `python -m nightowl.visuals` and registered as the `"visuals"` step in `nightowl/run_pipeline.py` before `"report"`).
- **Design system for all charts (`matplotlib`):**
  - Consistent palette: Night (`#1F3B73` deep navy), Day (`#F2A541` warm amber), Positive/Gain (`#1B7F5C`), Negative/Loss (`#C0392B`), Neutral/CI (`#7F8C8D`).
  - Clean typography: 300 DPI PNGs, `16:9` / `16:10` aspect ratio, despine top/right axes, subtle horizontal gridlines, direct data labels on bars/points, and a clear **action-title + subtitle** (e.g., *"Night orders lose ₹24.36/order solely due to the ₹20.6L fixed store pool"*).
  - Source/scope footer on every chart (`Zippto Night Owl · Weeks 9–16 (unless noted) · n = 29,343 night orders`).

### 2.2 Six Core Executive Charts to Generate
1. **`figures/01_margin_waterfall.png`** (from `results/economics.json`):
   - Side-by-side / waterfall comparison of Night vs Day per-order economics: Net Revenue (`+₹110.87`) → Rider (`−₹58.00`) → Packaging (`−₹7.00`) = **Variable CM (`+₹45.87`)** → Fixed Store Pool (`−₹70.23`) = **Net CM (`−₹24.36`)** vs Day (`+₹94.88`).
2. **`figures/02_city_breakeven.png`** (from `results/economics.json`):
   - Two-panel chart: (Left) City Night CM/order (`Bengaluru −₹4.69`, `Mumbai −₹12.34`, `Gurugram −₹53.49`, `Hyderabad −₹54.67`); (Right) Actual vs Break-Even orders/store-night dumbbell/bar chart showing the ~50 orders/store-night threshold.
3. **`figures/03_novelty_decay.png`** (from `results/experiment.json`):
   - Weekly ITT frequency lift (%) from Week 9 (`+37.85%`) to Week 16 (`+0.91%`, n.s.) with shaded 95% Poisson CI band, zero-effect dashed line, and annotated p-values.
4. **`figures/04_subgroup_forest.png`** (from `results/experiment.json`):
   - Forest plot of frequency lift (%) + 95% CI across City (`Bengaluru`, `Gurugram`, `Hyderabad`, `Mumbai`) and Tenure (`<6m`, `6–12m`, `>12m`) with overall ITT vertical reference line (`+14.85%`).
5. **`figures/05_halo_did_psm.png`** (from `results/halo.json`):
   - Pre/Post (Weeks 1–8 vs 9–16) slope chart for Treatment vs Control daytime orders/user (DiD `+1.15%`, p = 0.13) paired with PSM matched ATT (`+0.002`, p = 0.97) — visually proving no halo and no cannibalisation.
6. **`figures/06_forecast_fan.png`** (from `results/forecast.json` & `results/forecast.csv`):
   - Historical 8-week daily/weekly night orders (Weeks 9–16) seamlessly connected to the 4-week forecast (Weeks 17–20: `14,210` total) with **80% and 95% split-conformal prediction bands**, plus a small inset/panel of City 4-week forecasts vs last 4 weeks actuals.

### 2.3 Surface Visuals Safely
- Embed relative links to `figures/*.png` in `README.md` (e.g., an **Executive Visuals** section or collapsible gallery) and/or `reports/report.md` (ensure `tests/test_docs.py` link-check passes for relative paths to `figures/*.png`).
- **Do not** place images inside `reports/` directly so `test_docs_and_reports_are_submission_scoped` continues to pass.

**Acceptance Criteria (Phase 2):**
- `.\env\Scripts\python.exe -m nightowl.visuals` generates all 6 PNGs in `figures/` in < 5 seconds.
- Every chart has legible labels, zero overlapping text, and numbers matching `results/*.json`.

---

## Phase 3 — Dashboard & Graph Interactivity (`app/dashboard.py`)

**Problem:** Currently in `app/dashboard.py`:
- Sidebar filters (`City`, `Weeks`, `Day-part`, `Experiment group`) only affect the top 6 KPIs, the weekly bar chart, and the daily city `st.line_chart` on Tab 1. All other tables and Tabs 2–4 ignore them.
- Charts are mostly static/minimal Altair specs without zoom/pan, brush selection, legend click-filtering, or interactive toggles.
- There is no interactive "What-If" simulator for the CFO memo's operational levers (footprint halving, city exits, AOV/delivery-fee changes).

### 3.1 Global Styling, Navigation & Filter Architecture
- **KPI Delta & Context Cards:** Upgrade Tab 1 KPIs to show comparison deltas (e.g. Night vs Day or Filtered vs Overall) and clearly badge which sections are **Live-Filtered (DuckDB)** vs **Full-Sample Causal/Forecast Benchmarks**.
- **Wire Sidebar Filters Where Methodologically Valid:**
  - **Tab 1 (Executive & Unit Economics):** Add a live DuckDB-backed **Filtered Unit Economics & City P&L** view that responds to `City`, `Weeks`, `Day-part`, and `Experiment group` (computing net revenue, rider cost, packaging, and variable CM dynamically from `orders_clean` + `cost_rider_by_hour` + `cost_sheet`), while keeping the canonical since-launch fixed-pool break-even clearly labeled.
  - **Tab 2 (Experiment & Novelty):** Highlight the selected `City` in the Subgroup Forest Plot and filter/annotate the Weekly Novelty chart by `City` (via live DuckDB query when `City != "All"`).
  - **Tab 3 (4-Week Forecast):** Sync the `City` sidebar filter (or tab selector) to switch the Forecast Fan Chart between `Total`, `Bengaluru`, `Mumbai`, `Gurugram`, and `Hyderabad`.

### 3.2 Interactive Graphs (Altair Interactive Selections / Plotly)
Upgrade every chart from static `mark_bar`/`st.line_chart` to rich interactive visualizations (using `altair` interactive selections or `plotly` — `altair` is already imported and bundled with Streamlit, so sticking to `altair` or adding `plotly` are both viable; `altair` keeps dependencies minimal):
- **Tab 1 — Weekly Orders & Night Share Chart:**
  - Add **metric toggle** (`Orders` vs `Net GMV` vs `Night Share %`), **legend click-to-isolate** (`alt.selection_point(fields=["window"], bind="legend")`), and **interval brush** (`alt.selection_interval(encodings=["x"])`) that dynamically updates a summary caption/table below the chart.
- **Tab 1 — Daily City Trend (replace `st.line_chart`):**
  - Replace `st.line_chart(piv)` with an interactive multi-series Altair/Plotly chart featuring **pan & zoom** (`.interactive()`), **hover crosshair rule** showing all 4 cities' values on the hovered date, and **7-day rolling average toggle**.
- **Tab 1 — Interactive Margin Waterfall Chart:**
  - Replace the 2-bar CM/order chart with a true **step-by-step Margin Waterfall** (Net Revenue → Rider → Packaging → Fixed Store Pool → Net CM) with rich hover tooltips.
- **Tab 2 — Novelty Decay & Subgroup Plots:**
  - Add **hover crosshair + multi-field tooltips** (orders treat/control, lift %, 95% CI bounds, p-value, significance badge) and **metric toggle** (`Frequency Lift %` vs `Orders per User: Treat vs Control`).
  - Add interactive **highlight on hover** and **reference-line toggles** (show/hide overall ITT +14.85% line) on the Subgroup Forest Plot.
- **Tab 3 — Forecast Fan Chart:**
  - Add **Series selector** (`Total`, `Bengaluru`, `Mumbai`, `Gurugram`, `Hyderabad`), **Granularity toggle** (`Daily` vs `Weekly`), **Confidence band toggles** (`80% PI`, `95% PI`), and **interactive zoom/pan** combining historical actuals (Weeks 9–16) with the 4-week forecast (Weeks 17–20).
  - Add a **Model Comparison Bar/Dot Chart** alongside the backtest leaderboard so users can visually compare WAPE/MAE/Bias across `LightGBM`, `MA14`, `Ridge`, `HoltWinters`, and `SeasonalNaive`.

### 3.3 New Interactive Decision Simulator ("CFO What-If Lever Lab" on Tab 1)
- Add an interactive expander/section on Tab 1: **CFO Footprint & Pricing Simulator** with sliders/toggles grounded in `results/economics.json`:
  - **Active night stores per city** (`0–4` per city, or quick presets: `Status Quo (16)`, `Halve Footprint (8)`, `Exit Gurugram & Hyderabad (8)`).
  - **Target AOV (₹)** slider (`₹450–₹650`, default `₹475`).
  - **Average Delivery Fee (₹)** slider (`₹0–₹50`, default `₹11.58`).
  - **Demand retention assumption (%)** slider (`50%–100%`) when consolidating stores.
- Dynamically compute and display: **Projected Night CM (₹)**, **Projected CM/order (₹)**, **Fixed Store Cost Saved (₹)**, and **Break-Even Status** (`PROFITABLE` vs `LOSS-MAKING`) with a live before-vs-after bar comparison.

### 3.4 Upgrade Tab 4 ("Ask the Data")
- Add **quick-pick pill buttons** for popular questions (e.g., *"Night CM/order by city"*, *"Weekly novelty decay"*, *"Worst night stores"*).
- Add **Auto-Chart Preview** below the SQL result table when the returned DataFrame has 2–20 rows and a numeric column (bar/line chart with download CSV button).

**Acceptance Criteria (Phase 3):**
- `.\env\Scripts\python.exe -m streamlit run app/dashboard.py` loads with zero warnings/exceptions across all 4 tabs.
- Changing sidebar filters updates KPIs, live unit-economics view, city trend, and forecast/experiment highlights cleanly.
- Every chart supports hover tooltips and interactive exploration (pan/zoom, legend filter, or toggles).

---

## Phase 4 — Dependency Sync, Tests & Documentation

1. **Dependencies:** Update `pyproject.toml`, `requirements.txt`, and `uv.lock` (if `rich` or `plotly` is added).
2. **Tests:**
   - Add `tests/test_visuals.py` (or extend `tests/test_parity.py`) to verify `nightowl.visuals` produces all 6 expected PNG files with non-zero size.
   - Add unit tests for any new dashboard calculation helpers (e.g., simulator math, filtered DuckDB queries) so business logic in `app/dashboard.py` is tested without needing a running browser.
   - Re-run `.\env\Scripts\python.exe -m pytest -q` (must pass 100%, including `tests/test_docs.py`).
3. **Documentation:**
   - Update `README.md` (add `visuals` step to pipeline table, add `figures/` to repo layout, and link the key charts).
   - Update `CHANGELOG.md` with the UI/UX, visuals, and dashboard interactivity release notes.

---

## Suggested Execution Order for Agents

| Step | Owner / Focus | Command to Verify |
| :--- | :--- | :--- |
| 1 | `nightowl/config.py` + `nightowl/cli.py` + `pyproject.toml` | `.\env\Scripts\python.exe -c "import nightowl.cli"` |
| 2 | Update `nightowl/{profile,clean,questions,economics,experiment,halo,forecast,nl2sql,run_pipeline}.py` | `.\env\Scripts\python.exe run.py` & `run.py --plain` |
| 3 | `nightowl/visuals.py` + `figures/*.png` + wire into `run_pipeline.py` | `.\env\Scripts\python.exe -m nightowl.visuals` |
| 4 | `app/dashboard.py` (filters, interactive charts, CFO simulator, Tab 4 auto-chart) | `.\env\Scripts\python.exe -m streamlit run app/dashboard.py` |
| 5 | Tests + `README.md` + `CHANGELOG.md` | `.\env\Scripts\python.exe -m pytest -q` & `nl2sql --selftest` |

---

## Follow-up (2026-12-24): Light-Mode Dashboard Redesign & Abstraction

**Goal:** make the Streamlit dashboard visually clean, light-mode and more useful without changing analytical outputs.

1. **Native light theme:** add `.streamlit/config.toml` (`base = "light"`, navy primary, soft grey canvas, white cards, dark text); drop injected metric CSS and rely on native bordered metrics/containers.
2. **Clear layout & abstraction:** keep the app as a thin view; move reusable presentation helpers (`nightowl/dashboard_ui.py`) and read-only filtered queries/KPIs (`nightowl/dashboard_queries.py`) out of `app/dashboard.py`. Four focused tabs (Overview, Experiment, Forecast, Ask the Data), concise labels and help tooltips instead of long captions.
3. **M5 completeness:** sidebar filters = city, week range, four analytical hour bands (00–04, 04–06, 06–22, 22–24 + All), experiment group; live KPIs = orders, net GMV, AOV, variable CM/order, night share, repeat rate, on-time %, refund rate; live tables/trends use the same slice.
4. **12-question browser:** replace the 3-column card grid with a Q1–Q12 selector + formatted answer table + per-question SQL (parsed from `sql/business_questions.sql`) + Q12 ITT lift note.
5. **Verification:** unit tests for new query helpers/UI helpers + `AppTest` smoke test; full `pytest -q`; update `CHANGELOG.md`, `context.md`, `docs/METHODOLOGY.md`, `README.md`.
