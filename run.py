#!/usr/bin/env python3
"""One-file entry point for the pipeline: python run.py [--no-profile | --only ... | --skip ...]"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

REQUIRED_MODULES = (
    "duckdb",
    "pandas",
    "pyarrow",
    "scipy",
    "statsmodels",
    "sklearn",
    "lightgbm",
    "matplotlib",
)

ENV_PYTHONS = (
    ROOT / "env" / "Scripts" / "python.exe",
    ROOT / ".venv" / "Scripts" / "python.exe",
    ROOT / "env" / "bin" / "python",
    ROOT / ".venv" / "bin" / "python",
)


def _missing_modules() -> list[str]:
    return [m for m in REQUIRED_MODULES if importlib.util.find_spec(m) is None]


def _reexec_with_project_python(missing: list[str]) -> bool:
    if os.environ.get("NIGHTOWL_REEXEC") == "1":
        return False
    current = Path(sys.executable).resolve()
    for candidate in ENV_PYTHONS:
        if candidate.exists() and candidate.resolve() != current:
            os.environ["NIGHTOWL_REEXEC"] = "1"
            os.execv(str(candidate), [str(candidate), str(Path(__file__).resolve()), *sys.argv[1:]])
    return False


def main() -> int:
    missing = _missing_modules()
    if missing:
        if _reexec_with_project_python(missing):
            return 0
        print("Missing Python packages: " + ", ".join(missing))
        print("Install the project dependencies from requirements.txt into your environment, then re-run `python run.py`.")
        print(r"  uv pip install --python .\env\Scripts\python.exe -r requirements.txt")
        return 1

    from nightowl.run_pipeline import main as run_pipeline

    run_pipeline()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
