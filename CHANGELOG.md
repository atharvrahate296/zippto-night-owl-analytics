# Changelog

All notable changes to this project are documented here by date.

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
