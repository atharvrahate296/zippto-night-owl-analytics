"""Shared terminal output helpers: rich tables/badges with a plain ASCII fallback.

Usage: import this module in analysis modules and the pipeline runner.
State: call ``configure(plain=True, quiet=False)`` once (the pipeline does this from
``--plain`` / ``--quiet``); respects the ``NO_COLOR`` environment variable.
"""
from __future__ import annotations

import math
import os
import sys
import time
from contextlib import contextmanager
from typing import Any, Callable, Iterable, Mapping, Sequence

try:  # keep rupee/minus/box characters from crashing on Windows cp1252 consoles
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover - captured streams may not support reconfigure
    pass

try:  # rich is optional at runtime: fall back to plain aligned text
    from rich import box
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text

    _HAS_RICH = True
except Exception:  # pragma: no cover - exercised only when rich is absent
    _HAS_RICH = False
    box = None  # type: ignore[assignment]
    Console = None  # type: ignore[assignment]
    Panel = None  # type: ignore[assignment]
    Table = None  # type: ignore[assignment]
    Text = None  # type: ignore[assignment]

_STATE: dict[str, Any] = {"plain": False, "quiet": False, "console": None}

_ASCII_REPLACEMENTS = {
    "₹": "Rs ",
    "−": "-",
    "–": "-",
    "—": "-",
    "≥": ">=",
    "≤": "<=",
    "→": "->",
    "←": "<-",
    "×": "x",
    "±": "+/-",
    "≡": "==",
    "·": "-",
    "…": "...",
    "’": "'",
    "“": '"',
    "”": '"',
    "•": "*",
}

_GOOD = {"PASS", "OK", "PROFITABLE", "YES"}
_BAD = {"FAIL", "LOSS-MAKING"}
_WARN = {"WARN", "SKIP", "MIXED"}


def configure(plain: bool | None = None, quiet: bool | None = None) -> None:
    """Set output mode for this process (no environment variables are modified)."""
    if plain is not None:
        _STATE["plain"] = bool(plain)
    if quiet is not None:
        _STATE["quiet"] = bool(quiet)


def is_plain() -> bool:
    return bool(_STATE["plain"]) or not _HAS_RICH


def is_quiet() -> bool:
    return bool(_STATE["quiet"])


def _ascii(value: Any) -> str:
    text = str(value)
    for src, dst in _ASCII_REPLACEMENTS.items():
        text = text.replace(src, dst)
    return text.encode("ascii", "replace").decode("ascii")


def _console():
    if _STATE["console"] is None:
        tty = bool(getattr(sys.stdout, "isatty", lambda: False)())
        _STATE["console"] = Console(
            highlight=False, emoji=False, soft_wrap=False,
            no_color=os.environ.get("NO_COLOR") is not None or not tty,
            width=None if tty else 120,
        )
    return _STATE["console"]


def _text(value: Any) -> str:
    return "—" if value is None else str(value)


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    try:
        import pandas as pd  # local import keeps cli import lightweight

        return bool(pd.isna(value))
    except Exception:
        return False


def line(text: Any = "") -> None:
    """Print a single plain line (suppressed in --quiet mode)."""
    if is_quiet():
        return
    if is_plain():
        print(_ascii(text))
    else:
        _console().print(Text(str(text)))


def info(message: Any) -> None:
    if is_quiet():
        return
    if is_plain():
        print(f"[INFO] {_ascii(message)}")
    else:
        _console().print(Text(f"[INFO] {message}", style="cyan"))


def success(message: Any) -> None:
    if is_quiet():
        return
    if is_plain():
        print(f"[OK] {_ascii(message)}")
    else:
        _console().print(Text(f"[OK] {message}", style="bold green"))


def warn(message: Any) -> None:
    if is_quiet():
        return
    if is_plain():
        print(f"[WARN] {_ascii(message)}")
    else:
        _console().print(Text(f"[WARN] {message}", style="yellow"))


def error(message: Any) -> None:
    if is_plain():
        print(f"[ERROR] {_ascii(message)}", file=sys.stderr)
    else:
        _console().print(Text(f"[ERROR] {message}", style="bold red"), stderr=True)


def blank() -> None:
    if not is_quiet():
        print()


def section(title: str, subtitle: str | None = None) -> None:
    """Print a section heading."""
    if is_quiet():
        return
    if is_plain():
        print(f"\n-- {_ascii(title)} --")
        if subtitle:
            print(_ascii(subtitle))
    else:
        _console().print(Text(f"\n{title}", style="bold cyan"))
        if subtitle:
            _console().print(Text(subtitle, style="dim"))


def step_banner(step_name: str, module_path: str | None = None, subtitle: str | None = None) -> None:
    """Print the pipeline-step banner."""
    if is_quiet():
        return
    if is_plain():
        suffix = f" ({module_path})" if module_path else ""
        print(f"\n=== {_ascii(step_name.upper())}{suffix} ===")
        if subtitle:
            print(_ascii(subtitle))
        return
    head = Text(step_name.upper(), style="bold white")
    if module_path:
        head.append(f"  {module_path}", style="dim")
    panel = Panel(head, border_style="cyan", box=box.ROUNDED, padding=(0, 1),
                  subtitle=subtitle if subtitle else None)
    _console().print(panel)


def status_badge(ok: bool, warn: bool = False) -> str:
    """Return a bracketed status token: [PASS], [FAIL], or [WARN]."""
    if warn:
        return "[WARN]"
    return "[PASS]" if ok else "[FAIL]"


def _string_style(value: str) -> str:
    token = value.strip().upper()
    if token in _GOOD:
        return "bold green"
    if token in _BAD:
        return "bold red"
    if token in _WARN:
        return "bold yellow"
    if value.startswith("-") and any(ch.isdigit() for ch in value):
        return "red"
    return ""


def _normalise_aligns(headers: Sequence[str], aligns: Mapping[str, str] | None = None) -> list[str]:
    aligns = aligns or {}
    out = []
    for i, h in enumerate(headers):
        a = aligns.get(str(h))
        if a is None:
            a = "left"
        out.append({"l": "left", "r": "right", "c": "center"}.get(a, a))
    return out


def table(
    title: str | None,
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
    *,
    aligns: Mapping[str, str] | None = None,
    highlight_negative: bool = True,
    footnote: str | None = None,
) -> None:
    """Print an aligned table in rich (or ASCII) form."""
    if is_quiet():
        return
    headers = [str(h) for h in headers]
    body = [[_text(c) for c in row] for row in rows]
    col_aligns = _normalise_aligns(headers, aligns)

    if is_plain():
        if title:
            print(f"\n{_ascii(title)}")
        if not body:
            print("  (no rows)")
        else:
            widths = [len(_ascii(h)) for h in headers]
            for row in body:
                for i, cell in enumerate(row[: len(widths)]):
                    widths[i] = max(widths[i], len(_ascii(cell)))
            def fmt_row(cells: Sequence[str]) -> str:
                padded = []
                for i, w in enumerate(widths):
                    cell = _ascii(cells[i]) if i < len(cells) else ""
                    padded.append(cell.rjust(w) if col_aligns[i] == "right" else
                                  cell.center(w) if col_aligns[i] == "center" else cell.ljust(w))
                return "  ".join(padded).rstrip()
            print("  " + fmt_row(headers))
            print("  " + "  ".join("-" * w for w in widths))
            for row in body:
                print("  " + fmt_row(row))
        if footnote:
            print(_ascii(footnote))
        return

    t = Table(
        box=box.SIMPLE_HEAVY, header_style="bold", pad_edge=False, show_lines=False,
    )
    for i, h in enumerate(headers):
        t.add_column(Text(h), justify=col_aligns[i], no_wrap=False, overflow="fold")
    for row in body:
        cells = []
        for i, cell in enumerate(row):
            style = _string_style(cell) if highlight_negative else ""
            cells.append(Text(cell, style=style) if style else Text(cell))
        t.add_row(*cells)
    console = _console()
    if title:
        console.print(Text(title, style="bold"))
    if body:
        console.print(t)
    else:
        console.print(Text("  (no rows)", style="dim"))
    if footnote:
        console.print(Text(footnote, style="dim"))


def format_cell(value: Any, spec: Any = None) -> str:
    """Format a DataFrame cell using a callable, format spec, or default string."""
    if _is_missing(value):
        return "—"
    if spec is None:
        if isinstance(value, bool):
            return "PASS" if value else "FAIL"
        if isinstance(value, float):
            return f"{value:,.2f}" if value == round(value, 2) else f"{value:,.4f}"
        if hasattr(value, "item"):
            try:
                return format_cell(value.item(), None)
            except Exception:
                pass
        return str(value)
    if callable(spec):
        return str(spec(value))
    try:
        return format(value, str(spec))
    except Exception:
        return str(value)


def df_table(
    title: str | None,
    df: Any,
    *,
    columns: Sequence[str] | None = None,
    formats: Mapping[str, Any] | None = None,
    max_rows: int | None = None,
    aligns: Mapping[str, str] | None = None,
    highlight_negative: bool = True,
    footnote: str | None = None,
) -> None:
    """Print a pandas DataFrame as an aligned table with per-column formatting."""
    if is_quiet():
        return
    cols = list(columns) if columns is not None else list(df.columns)
    formats = formats or {}
    frame = df if max_rows is None else df.head(max_rows)
    rows = []
    for record in frame[cols].itertuples(index=False, name=None):
        rows.append([format_cell(v, formats.get(c)) for c, v in zip(cols, record)])
    computed_aligns: dict[str, str] = {}
    for c in cols:
        if aligns and c in aligns:
            computed_aligns[c] = aligns[c]
        else:
            series = frame[c]
            try:
                is_num = bool(series.dtype.kind in "iufc")
            except Exception:
                is_num = False
            computed_aligns[c] = "right" if is_num else "left"
    table(title, [str(c) for c in cols], rows, aligns=computed_aligns,
          highlight_negative=highlight_negative, footnote=footnote)


def kv_table(title: str | None, rows: Iterable[Sequence[Any]],
             headers: Sequence[str] = ("Metric", "Value"), *,
             aligns: Mapping[str, str] | None = None) -> None:
    """Two-or-more column key/value summary table."""
    table(title, list(headers), rows, aligns=aligns or {})


def verdict_panel(title: str, verdict: str, details: Sequence[str] = (), ok: bool = True) -> None:
    """Highlight a final verdict with supporting detail lines."""
    if is_quiet():
        return
    if is_plain():
        print(f"\n== {_ascii(title)}: {_ascii(verdict)} ==")
        for d in details:
            print(f"  - {_ascii(d)}")
        return
    style = "bold green" if ok else "bold red"
    body = Text(verdict, style=style)
    for d in details:
        body.append("\n")
        body.append(str(d), style="")
    panel = Panel(body, title=Text(title, style="bold"), title_align="left",
                  border_style="green" if ok else "red", box=box.ROUNDED)
    _console().print(panel)


def written(*paths: Any) -> None:
    """Print the standard artifacts-written footer."""
    if is_quiet():
        return
    joined = ", ".join(str(p) for p in paths)
    if is_plain():
        print(f"written -> {_ascii(joined)}")
    else:
        _console().print(Text(f"written -> {joined}", style="dim green"))


@contextmanager
def spinner(label: str):
    """Show a live status spinner for slow work (no-op in plain/quiet mode)."""
    if is_quiet() or is_plain():
        yield
        return
    with _console().status(Text(label), spinner="dots"):
        yield


@contextmanager
def step_timer():
    """Yield a mutable timer dict; ``elapsed`` is filled when the block exits."""
    holder = {"elapsed": 0.0, "t0": time.perf_counter()}
    try:
        yield holder
    finally:
        holder["elapsed"] = time.perf_counter() - holder["t0"]
