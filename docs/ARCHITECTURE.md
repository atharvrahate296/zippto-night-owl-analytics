# Architecture

How the repository is organised, how data flows from raw inputs to the dashboard and public report, and where to add things.

## 1. Repository tree

```text
.
├── .github/workflows/ci.yml   # CI: profile → clean → questions → pytest → nl2sql selftest
├── README.md                  # front page: verdict, headline numbers, quick start
├── CHANGELOG.md               # build log by phase
├── requirements.txt           # pinned analysis stack (pip)
├── pyproject.toml             # project metadata + pytest config
├── .gitignore                 # ignores .venv, data/processed/, secrets
├── context.md                 # problem specification (source of truth for rules/facts)
├── questions.md               # verbatim 12 business questions
├── implementation_plan.md     # original plan (historical; annotated with as-built note)
├── docs/                      # reference documentation (this folder)
│   ├── README.md              # documentation index
│   ├── DATA_DICTIONARY.md     # raw schemas, cleaning rules, columns, metrics
│   ├── METHODOLOGY.md         # how each analysis and model works
│   ├── MODEL_CARD.md          # model inventory, metrics, limitations
│   ├── ARCHITECTURE.md        # this file
│   ├── DECISIONS.md           # decision log (judgment calls + impact)
│   └── TESTING.md             # verification gates and tests
├── data/
│   ├── raw/                   # tracked, immutable inputs (CSV, JSON + dataset README)
│   └── processed/             # gitignored build products (DuckDB, Parquet, audit JSON)
├── sql/
│   ├── clean_orders.sql       # cleaning views → orders_clean_sql
│   └── business_questions.sql # helper views + q01..q12, q12_lift
├── nightowl/                  # importable Python package (analysis code)
│   ├── __init__.py
│   ├── config.py              # paths, constants, load_costs(), connect()
│   ├── profile.py             # raw-data reconciliation
│   ├── clean.py               # pandas cleaning + parity gate + warehouse build
│   ├── questions.py           # pandas twin of Q1–Q12 + parity + report writer
│   ├── economics.py           # margin waterfall, bands, city P&L, break-even
│   ├── experiment.py          # A/A, ITT, adjusted ITT/CUPED, subgroups, novelty
│   ├── halo.py                # Bonus 1: DiD + robustness + PSM
│   ├── forecast.py            # Bonus 2: backtest, conformal PIs, forecast
│   ├── nl2sql.py              # Bonus 3: NL-to-SQL harness + gold set + selftest
│   ├── report.py              # composes reports/report.md
│   └── run_pipeline.py        # runs the pipeline in order
├── app/
│   └── dashboard.py           # Streamlit presentation layer (no analysis logic)
├── tests/
│   ├── test_parity.py         # data/statistics invariants and parity gates
│   └── test_docs.py           # docs ↔ results consistency + links + commands
├── reports/                   # human-readable outputs (curated + generated)
│   ├── answer_table.md        # generated
│   ├── economics.md           # generated
│   ├── experiment.md          # generated
│   ├── halo.md                # generated
│   ├── forecast.md            # generated
│   ├── report.md              # generated (memo + answer table + appendix)
│   ├── cfo_memo.md            # curated
│   └── ai_judgment.md         # curated
└── results/                   # machine-readable outputs (tracked contract)
    ├── answers.json
    ├── economics.json
    ├── experiment.json
    ├── halo.json
    ├── forecast.json
    └── forecast.csv
```

## 2. Data flow

```text
data/raw/orders.csv ──┐
data/raw/cost_sheet.json ──┤
data/raw/stores.csv, customers.csv, experiment_assignment.csv, riders.csv, cost_rider_by_hour.csv
                      │
        ┌─────────────┴─────────────┐
        │  nightowl.clean           │  reads sql/clean_orders.sql + pandas twin
        │  parity gate (23 cols)    │
        └─────────────┬─────────────┘
                      ▼
        data/processed/zippto.duckdb  (orders_clean TABLE; orders_clean_sql/py kept for audit;
                      │                dims + v_margin_lines + store_night_spine VIEWs)
        data/processed/orders_clean.parquet
        data/processed/cleaning_audit.json
                      │
   ┌──────────────┬───┴───────────┬───────────────┬────────────────┬──────────────┐
   ▼              ▼               ▼               ▼                ▼              ▼
questions     economics       experiment        halo           forecast        nl2sql (optional)
   │              │               │               │                │              │
   ▼              ▼               ▼               ▼                ▼              ▼
results/       results/        results/        results/        results/        results/
answers.json   economics.json  experiment.json halo.json       forecast.json   nl2sql.json
reports/       reports/        reports/        reports/        reports/        reports/
answer_table.md economics.md   experiment.md   halo.md         forecast.md     nl2sql.md
   │
   └──────────────┬──────────────────────────────────────────────────────────────
                  ▼
        nightowl.report + curated cfo_memo.md / ai_judgment.md
                  ▼
        reports/report.md
                  │
                  ▼
        app/dashboard.py  (reads results/ + reports/ + read-only DuckDB for filters)
```

`app/dashboard.py` never computes an analysis metric itself: headline numbers come from `results/*.json`; only filtered views (city/week/day-part/experiment slices) query `orders_clean` read-only.

## 3. Module responsibilities

| Module | Depends on | Writes | Reads | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `nightowl.config` | — | — | `data/raw/cost_sheet.json` | Single place for paths and constants (`LAUNCH_TS`, `NIGHT_HOURS`, `WEEK1_START`, `EXPECTED_RAW`). |
| `nightowl.profile` | config | `data/processed/raw_profile.json` | `data/raw/orders.csv` + dims | Re-derives every raw fact in `context.md`; 13 checks. |
| `nightowl.clean` | config, `sql/clean_orders.sql` | `zippto.duckdb`, `orders_clean.parquet`, `cleaning_audit.json` | `data/raw/*` | Runs SQL engine and pandas engine, compares, promotes SQL output. Uses `os.chdir(ROOT)` so SQL relative paths work. |
| `nightowl.questions` | config, DuckDB, Parquet | `results/answers.json`, `reports/answer_table.md`, views `q01..q12` | `sql/business_questions.sql` | Parity between SQL views and pandas. |
| `nightowl.economics` | config, Parquet, DuckDB | `results/economics.json`, `reports/economics.md` | costs, stores, rider hours | SQL cross-check on hour bands. |
| `nightowl.experiment` | config, Parquet | `results/experiment.json`, `reports/experiment.md` | assignment, customers, costs | Slowest step (~25 s: bootstrap + panels). |
| `nightowl.halo` | config, Parquet | `results/halo.json`, `reports/halo.md` | assignment, customers | DiD + PSM. |
| `nightowl.forecast` | config, Parquet | `results/forecast.json`, `results/forecast.csv`, `reports/forecast.md` | orders, experiment assignment | 5 models × 5 series × 4 origins. |
| `nightowl.nl2sql` | config, DuckDB | `results/nl2sql.json`, `reports/nl2sql.md` (live only) | `results/answers.json` | `--selftest` writes nothing. Needs `GEMINI_API_KEY` for live run. |
| `nightowl.report` | config | `reports/report.md` | `reports/cfo_memo.md`, `reports/answer_table.md` | Purely compositional. |
| `nightowl.run_pipeline` | all modules | — | — | Runs steps in order; `--only`, `--skip`, `--no-profile`. |
| `app.dashboard` | `nightowl.config`, `nightowl.nl2sql`, `results/`, DuckDB | — | warehouse | Rebuilds warehouse via `python -m nightowl.clean` if missing. |

All modules use relative imports (`from .config import ...`) and are executed with `python -m nightowl.<module>` from the repo root (the package root must be on `sys.path`; `app/dashboard.py` and `tests/*` insert the repo root themselves).

## 4. Artifact map

| Artifact | Producer | Consumers |
| :--- | :--- | :--- |
| `data/raw/*` | provided dataset (immutable) | profile, clean, economics, experiment, halo, forecast, nl2sql |
| `data/processed/zippto.duckdb` | `nightowl.clean`, `nightowl.questions` | economics (SQL cross-check), nl2sql, dashboard, test_parity, test_docs |
| `data/processed/orders_clean.parquet` | `nightowl.clean` | questions, economics, experiment, halo, forecast, nl2sql |
| `data/processed/cleaning_audit.json`, `raw_profile.json` | profile, clean | test_parity, test_docs, humans |
| `results/answers.json` | questions | report (answer table), nl2sql (expected answers), test_parity, test_docs |
| `results/economics.json`, `experiment.json`, `halo.json`, `forecast.json/.csv` | respective modules | report, dashboard, test_docs |
| `reports/answer_table.md`, `economics.md`, `experiment.md`, `halo.md`, `forecast.md` | respective modules | report (answer table), dashboard captions, humans |
| `reports/cfo_memo.md` | hand-written | report, humans |
| `reports/ai_judgment.md` | hand-written | humans |
| `reports/report.md` | `nightowl.report` | public submission document |
| `docs/*.md` | hand-written | humans |

## 5. Run order and timing

Recommended: `python -m nightowl.run_pipeline` (profile → clean → questions → economics → experiment → halo → forecast → report). Approximate wall-clock on a laptop: profile ~2 s, clean ~17 s, questions ~2 s, economics ~2 s, experiment ~25 s, halo ~10 s, forecast ~15–30 s, report <1 s.

`nl2sql` is not part of the default pipeline because the live run needs `GEMINI_API_KEY`. `--selftest` is always safe and writes nothing.

## 6. Extension guide

**Add or change a business question**
1. Edit the business rule in `context.md`/`questions.md` first.
2. Add a view in `sql/business_questions.sql` and a pandas twin in `nightowl/questions.py` (`QUESTIONS` mapping).
3. Run `python -m nightowl.questions` and confirm PARITY PASS; update `nightowl/report.py` if the answer table needs a new callout.
4. If the question is also a gold NL-to-SQL question, add it to `nightowl/nl2sql.py` and extend reference SQL; rerun `--selftest`.
5. Add a spot-check assertion in `tests/test_parity.py` and a docs check in `tests/test_docs.py` if it appears in the README.

**Change a cost assumption**
1. Edit `data/raw/cost_sheet.json` (do not hard-code in Python).
2. Re-run `clean` (views reference the sheet), then `questions`, `economics`, `experiment`, `report`.
3. Update the curated memo/README only if the headline changes; `test_docs.py` will flag stale numbers.

**Add a forecast model**
1. Add a `preds[name]` entry in `nightowl/forecast.py` inside the model loop; keep it causal (only history up to `idx`).
2. Re-run `forecast`; the backtest table, per-series selection and conformal intervals update automatically.
3. Add a row to `docs/MODEL_CARD.md` and mention it in `reports/forecast.md` only if it changes the selection.

**Add a docs page**
1. Create `docs/<NAME>.md`, add it to the `docs/README.md` index and to the tree in this file.
2. Link it from the README documentation section.
3. `tests/test_docs.py` checks that relative links resolve and that referenced files exist.

## 7. Conventions

- **Generated vs curated.** Files whose header says "Auto-generated by `nightowl.<module>`" must be regenerated, never hand-edited. Curated documents (`README.md`, `docs/*.md`, `reports/cfo_memo.md`, `reports/ai_judgment.md`, `CHANGELOG.md`) may be edited by hand but are checked against `results/*.json`.
- **Paths.** Use constants from `nightowl.config`; avoid hard-coded paths in Python. SQL files reference `data/raw/...` relative to the repo root (modules `chdir(ROOT)` before running SQL).
- **Console output on Windows.** Modules call `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` so `₹` and `—` print on cp1252 consoles.
- **Determinism.** Seed 42 for bootstrap/splits/LightGBM; stable sorts and explicit tie-breaks.
- **Git hygiene.** Never commit `data/processed/`, `.venv/`, or secrets; raw inputs (`data/raw/`) and result contracts (`results/`) are tracked.
