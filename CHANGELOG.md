# Changelog

All notable changes to this project are documented here by date.

## 2026-12-27

### Refactored
- Split the monolithic 2,027-line `app/dashboard.py` into focused, maintainable modules under `app/` (`styles.py`, `data.py`, `charts.py`, `nl2sql_ui.py`, and `tabs/overview.py`, `tabs/experiment.py`, `tabs/forecast.py`, `tabs/ask_data.py`), preserving all analytical logic, widget keys, and visual behaviour.

### Fixed
- Aligned `requirements.txt` with `uv.lock` via `uv export --frozen --no-hashes --no-emit-project` for reproducible Streamlit Community Cloud and devcontainer deployments.
- Removed `.github/workflows` from `.gitignore` so CI workflow definitions are properly tracked.
- Removed unused imports in `nightowl/forecast.py` and `nightowl/questions.py`, stripped the UTF-8 BOM from `nightowl/visuals.py`, and added `"unfiltered"` to `SCOPE_LABELS` in `nightowl/dashboard_ui.py`.

### Improved
- Added accessible `alt=` descriptions to dashboard charts and dataframes and updated the page/sidebar icon to `:material/nights_stay:`.
- Expanded `README.md` with a deliverables & entry-points table, Mermaid architecture diagram, modular `app/` layout, embedded executive figures, and updated setup/verification instructions.

## 2026-12-26

### Fixed
- Separated variable contribution margin from fully loaded contribution margin in the experiment readout: variable CM/user −₹12.73 (≈ −₹0.27 M) vs fully loaded −₹19.52 (≈ −₹0.41 M, including the constant ₹70.23/order fixed allocation), with the ₹0.39 M gross fee waiver, incremental orders and committed store-night pool stated explicitly.
- Replaced the misleading forecast `Total (sum of city forecasts)` wording with an honest coherence check: independent aggregate Total 14,210 vs bottom-up city sum 14,349.49 (gap −139.49).
- Corrected the halo narrative: naive difference (−0.002) and matched ATT (+0.002) are both effectively zero; removed the meaningless −1.2× ratio presentation while keeping the experimental DiD primary.
- Published Q6/Q7 delivered-only refund sensitivity alongside the canonical net-of-refunds answers (night −₹21.52 vs −₹24.36; day +₹97.17; Hyderabad remains worst) and documented the numerator/denominator convention.
- Documented and surfaced the 04:00–05:59 IST source coverage gap (not zero demand) in raw/clean diagnostics, economics reports and the dashboard warning.
- Fixed live Gemini failures from retired models (`gemini-2.5-flash` 404) and high-demand overload (`gemini-3.8-flash` 503): `nightowl.nl2sql.make_gemini_generator` now routes across current Flash candidates, falls back dynamically to discovered models, caches the working model, skips retired/rate-limited candidates on later calls, and returns an actionable authentication error for invalid keys. `GEMINI_MODEL` is also resolved from Streamlit secrets, **Test API key** performs a real routed generation and reports the model, and the prompt states standard output column aliases (with added adversarial aliases). Shipped a live benchmark in `results/nl2sql.json` and `reports/nl2sql.md`: **15/15** exact match (12/12 official, 3/3 adversarial, 100% execution, mean latency 8.1 s) on `gemini-3.5-flash-lite`, replacing the “No live benchmark shipped” notice on the dashboard with the live scorecard.
- Made the public report date dynamic and removed stale 22 December 2026/contradictory wording from generated reports and the CFO memo.

### Added
- Dashboard live KPIs for fully loaded CM/order, repeat rate (slice) and night repeat rate, with slice allocation caption and scope badges (`LIVE SLICE` vs `CANONICAL FULL-SAMPLE`), active filter strip, weekly brush Apply button, city click-through/reset, live fully loaded unit-economics columns, refund sensitivity expander and coverage-gap warning.
- Forecast tab coherence metric/expander, weekly coherence table and full 140-row CSV download; Ask-the-Data benchmark scorecard when `results/nl2sql.json` exists, explicit offline notice otherwise, payload validation and last-5 session history with clear.
- Streamlit cold-start fix: read-only-first `get_con()` verifies/creates `REQUIRED_VIEWS` via read-write only when needed, so deployment works without a prebuilt warehouse; artifact/query caches keyed by mtime and TTL.
- Added `tests/test_correctness.py` and `tests/test_dashboard.py`; updated `tests/test_project.py` AppTest contracts. CI now regenerates economics, experiment, halo, forecast and report before running the 21-test suite.

### Updated
- `README.md` and `docs/METHODOLOGY.md` for variable/fully loaded margin, forecast coherence, refund sensitivity, coverage gap, dashboard UX/cold-start, deployment notes and 21-test verification.
- `reports/cfo_memo.md` updated with the margin split, refund sensitivity, coverage gap and forecast coherence wording.

## 2026-12-25

### Added
- Added `.env.example` documenting `GEMINI_API_KEY`, `GOOGLE_API_KEY` and `GEMINI_MODEL`.
- Added dashboard sidebar **Settings** with a session-only Gemini API key override and server-default fallback.
- Added stdlib `.env` loading in `nightowl/config.py` and API-key source helpers in `nightowl/dashboard_ui.py`.
- Added a three-test categorized priority suite in `tests/test_project.py`.
- Added dashboard Q1–Q12 hero headers, tailored Altair preview charts, single-metric callouts and a Q12 ITT lift caption.
- Added Ask-the-Data single-row summary metrics, question-aware chart metric defaults, bar/horizontal-bar/line previews and CSV download.
- Added rich CLI metric strips, comparison bars and insight panels across analysis modules and the pipeline summary.
- Added a shared light-theme palette, decision titles, direct labels and source footers to the six static figures.

### Updated
- Updated dashboard UI with a refined light palette, grouped cards, clearer controls and tooltip/expander-based detail instead of static answer captions.
- Updated dashboard Ask-the-Data to fall back to offline reference SQL for gold-set questions when live Gemini fails (for example 503 high-demand errors).
- Updated `README.md` to a concise, current project summary with setup, dashboard key settings and verification steps.
- Updated `docs/METHODOLOGY.md`, `context.md` and `.github/workflows/ci.yml` for the three-test suite and Gemini key configuration.
- Updated dashboard Ask-the-Data captions and live-generator model override to use the resolved session/server key.
- Updated `README.md`, `context.md` and `docs/METHODOLOGY.md` for question previews, static chart styling and CLI summaries.
- Updated dashboard and CLI copy to lead with each query's answer, metric definition and decision takeaway.

### Removed
- Removed legacy individual test files in favor of the three categorized priority tests.

## 2026-12-24

- Added rich terminal output helpers (`nightowl/cli.py`) with plain ASCII fallback across module CLIs and pipeline steps.
- Added static chart generator (`nightowl/visuals.py`) rendering six 300-DPI PNGs into `figures/`, plus a pipeline `visuals` step.
- Added CFO footprint and pricing what-if simulator (`nightowl/simulator.py`) with quick presets.
- Added read-only DuckDB filter queries for the dashboard (`nightowl/dashboard_queries.py`).
- Added dashboard live KPIs, weekly charts, city trends, city novelty slices, forecast series sync, what-if lab, quick-pick questions, auto-chart preview and CSV download (`app/dashboard.py`).
- Added tests for charts, simulator math and dashboard queries (`tests/test_visuals.py`, `tests/test_simulator.py`, `tests/test_dashboard_queries.py`).
- Added light-mode Streamlit theme (`.streamlit/config.toml`) and pure presentation helpers (`nightowl/dashboard_ui.py`).
- Added live repeat-rate, variable-margin and hour-band filters, plus a Q1–Q12 answer/SQL browser in `app/dashboard.py` (`tests/test_dashboard_ui.py`, `tests/test_dashboard_app.py`).
- Updated dashboard queries with four hour bands, filtered KPIs, repeat rate and daily city orders (`nightowl/dashboard_queries.py`).
- Updated dashboard layout and copy for concise light-mode cards, help tooltips, expandable tables and immediate offline quick picks.
- Updated `nightowl/run_pipeline.py` with step banners, timings, `--plain`/`--quiet` flags and a final summary table.
- Updated `README.md`, `context.md`, `docs/METHODOLOGY.md` and `.github/workflows/ci.yml` for visuals, simulator, dashboard, test counts and the expanded test suite.
- Updated `pyproject.toml`, `requirements.txt` and `uv.lock` to add `rich`.

## 2026-12-23

- Added a reports-folder contract to `tests/test_docs.py`: only the scoped Markdown deliverables are allowed (answer table, CFO memo, AI judgment, public report, economics, experiment, halo, forecast; optional live `nl2sql.md`).
- Audited all output writers in `nightowl/`: every generated report/result maps to a PS requirement; no extra report generator found, and stale `answers.md`/`.venv` docstrings were corrected.
- Added short module docstrings and trimmed non-essential comments across `nightowl/`, `run.py`, `app/dashboard.py`, `sql/` and `tests/` (kept only non-obvious "why" notes).
- Updated `context.md` with implementation/status notes and `README.md` with the local `env/` workflow, scoped docs/reports and verification commands.
- Added root `run.py` as a single-file pipeline entry point (no flags needed; optional `--no-profile`, `--only`, `--skip`; auto-uses `env/` or `.venv/` when available).
- Added the official Zippto Night Owl problem statement verbatim at `docs/problem_statement.md`.
- Reduced `docs/` to two submission-essential files: `problem_statement.md` and `METHODOLOGY.md`.
- Removed `docs/README.md`, `DATA_DICTIONARY.md`, `MODEL_CARD.md`, `ARCHITECTURE.md`, `DECISIONS.md` and `TESTING.md`.
- Added a data-quality ledger and verification gates to `docs/METHODOLOGY.md`.
- Added an MIT `LICENSE.md`.
- Migrated dependency management, environment setup and CI to `uv` (`pyproject.toml`, `uv.lock`, `uv sync --frozen`).
- Switched README commands to `uv sync` and `uv run`; kept `requirements.txt` for Streamlit Community Cloud.
- Reorganised `README.md` with headline results, deliverables map, setup/run/test/dashboard steps, repository layout and verification table.
- Updated README links, repository tree and `tests/test_docs.py` for the scoped docs folder.
- Rewrote `CHANGELOG.md` as a dated, bulleted change log.

## 2026-12-22

- Added raw-data profiling and reconciliation against `context.md` (`nightowl/profile.py`, 13 checks).
- Added DuckDB and pandas cleaning pipelines with cell-by-cell parity and audit (`nightowl/clean.py`, `sql/clean_orders.sql`).
- Added Q1–Q12 answers computed in SQL and pandas with parity checks (`nightowl/questions.py`, `sql/business_questions.sql`).
- Added unit economics, margin waterfall, hour bands, city night P&Ls, break-even sensitivity and SQL cross-check (`nightowl/economics.py`).
- Added experiment readout with A/A balance, ITT effects, bootstrap CIs, OLS/CUPED adjustment, subgroups and novelty decay (`nightowl/experiment.py`).
- Added bonus models: daytime halo DiD and PSM (`nightowl/halo.py`), 4-week demand forecast with conformal intervals (`nightowl/forecast.py`), and NL-to-SQL harness (`nightowl/nl2sql.py`).
- Added CFO memo (`reports/cfo_memo.md`), AI judgment (`reports/ai_judgment.md`), public report (`reports/report.md`) and Streamlit dashboard (`app/dashboard.py`).
- Added parity tests (`tests/test_parity.py`) and the pipeline runner (`nightowl/run_pipeline.py`).
- Restructured the repository into `nightowl/`, `sql/`, `data/raw`, `data/processed`, `app/`, `tests/`, `reports/`, `results/` and `docs/`.
- Removed the flat numbered-script layout and did not ship live NL-to-SQL output files (`nl2sql.md`, `nl2sql.json`).
- Added CI workflow (`.github/workflows/ci.yml`), docs-contract tests (`tests/test_docs.py`) and the initial `docs/` reference manual.
- Added README with deliverables, headline numbers, reproduce steps, methodology decisions and limitations.
