"""Ask-the-Data NL-to-SQL query execution, fallback, and auto-charting helpers."""
from __future__ import annotations

import os
import re
import warnings

import altair as alt
import pandas as pd

from app.data import CHART_FONT, DAY, INK, NEG, NIGHT
from nightowl import nl2sql as nl2sql_mod
from nightowl.config import ROOT
from nightowl.dashboard_ui import question_sql_map

QUESTION_SQL = question_sql_map(ROOT / "sql" / "business_questions.sql")


def _normalise_question(text: str) -> str:
    return re.sub(r"^\s*q\s*\d+\s*[\.\:\-–]?\s*", "", str(text).strip(), flags=re.I).strip().lower()


def match_question_id(question: str, answers: dict) -> str | None:
    """Map a gold-set question string (with or without its Qn prefix) to q01..q12."""
    target = _normalise_question(question)
    for qid, qa in answers.get("answers", {}).items():
        if _normalise_question(qa.get("question", "")) == target:
            return qid
    return None


def column_label(name: str) -> str:
    """Human-readable column heading for Altair axes and metric callouts."""
    text = str(name).replace("_", " ").strip()
    text = re.sub(r"\bpct\b", "%", text, flags=re.I)
    for short in ("gmv", "aov", "cm", "itt", "id"):
        text = re.sub(rf"\b{short}\b", short.upper(), text, flags=re.I)
    return (text[:1].upper() + text[1:]) if text else str(name)


def format_result_value(name: str, value) -> str:
    """Format one numeric Ask-the-Data result for a metric callout or chart label."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "—"
    v = float(value)
    low = str(name).lower()
    if any(k in low for k in ("pct", "rate", "share")) and not any(k in low for k in ("gmv", "revenue", "fee")):
        return f"−{abs(v):,.2f}%" if v < 0 else f"{v:,.2f}%"
    if any(k in low for k in ("gmv", "revenue", "cost", "margin", "aov", "fee", "price")) or low.startswith("cm_"):
        return f"−₹{abs(v):,.2f}" if v < 0 else f"₹{v:,.2f}"
    if "orders_per" in low or "per_assigned" in low or "frequency" in low:
        return f"−{abs(v):,.4f}" if v < 0 else f"{v:,.4f}"
    if abs(v - round(v)) < 1e-9:
        iv = int(round(v))
        return f"−{abs(iv):,}" if iv < 0 else f"{iv:,}"
    return f"−{abs(v):,.2f}" if v < 0 else f"{v:,.2f}"


def pick_metric_column(columns, question: str) -> str | None:
    """Pick the numeric column that best answers a question from a result set."""
    cols = [str(c) for c in columns]
    if not cols:
        return None
    if len(cols) == 1:
        return cols[0]
    q = re.sub(r"\s+", " ", str(question).lower())
    q_tokens = set(re.findall(r"[a-z0-9]+", q))
    asks_derived = any(k in q for k in (
        "rate", "share", "percent", "%", "lift", "average", "per ", "aov", "margin", "value",
    ))

    def score(col: str, index: int) -> float:
        name = col.lower()
        phrase = name.replace("_", " ")
        toks = re.findall(r"[a-z0-9]+", phrase)
        sc = 0.0
        if phrase and phrase in q:
            sc += 6.0
        expanded = phrase.replace("cm ", "contribution margin ", 1) if "cm " in phrase else phrase
        if expanded != phrase and expanded in q:
            sc += 6.0
        for tok in toks:
            if len(tok) <= 2:
                continue
            if tok in q_tokens or f"{tok}s" in q_tokens:
                sc += 1.5
        derived = any(k in name for k in ("pct", "rate", "share", "per_", "aov", "lift", "margin"))
        if derived and asks_derived:
            sc += 2.5
        if any(k in q_tokens for k in ("cm", "margin", "contribution")):
            if "cm" in name or "margin" in name:
                sc += 2.5
            if name.endswith("_total") and not any(k in q for k in ("total", "pool")):
                sc -= 1.5
        if "refund" in q and "refund" in name:
            sc += 1.5
        if "repeat" in q and "repeat" in name:
            sc += 1.5
        if any(k in q for k in ("on-time", "on time", "promised")) and "on_time" in name:
            sc += 2.5
        if any(k in q for k in ("net gmv", "net revenue")) and "net_" in name:
            sc += 1.5
        if name in ("rank", "index", "row_number") or name.endswith("_id"):
            sc -= 8.0
        if name == "delivered_orders" and any(k in q for k in (
            "rate", "share", "percent", "%", "margin", "aov", "average", "value",
        )):
            sc -= 0.5
        return sc + (len(cols) - index) * 0.001

    return max(cols, key=lambda c: score(c, cols.index(c)))


def _is_temporal_series(series: pd.Series, name: str) -> bool:
    if pd.api.types.is_datetime64_any_dtype(series):
        return True
    low = str(name).lower()
    if pd.api.types.is_numeric_dtype(series):
        return any(h in low for h in ("week", "date", "month", "year", "hour", "period"))
    sample = series.dropna().astype(str).head(12)
    if len(sample) >= 2:
        lows = sample.str.lower()
        if not lows.isin(["day", "night", "control", "free_delivery"]).all():
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                parsed = pd.to_datetime(sample, errors="coerce")
            if parsed.notna().mean() >= 0.8:
                return True
    return False


def prepare_result_frame(df: pd.DataFrame):
    """Split any result table into an x axis and plottable numeric metrics."""
    plot = df.copy()
    numeric_cols = [c for c in plot.columns
                    if pd.api.types.is_numeric_dtype(plot[c]) and not pd.api.types.is_bool_dtype(plot[c])]
    non_num = [c for c in plot.columns if c not in numeric_cols]
    if not numeric_cols:
        return plot, None, [], False
    if non_num:
        x_col = non_num[0]
        temporal = _is_temporal_series(plot[x_col], x_col)
        if temporal and not pd.api.types.is_datetime64_any_dtype(plot[x_col]):
            parsed = pd.to_datetime(plot[x_col], errors="coerce")
            if parsed.notna().all():
                plot[x_col] = parsed
        if temporal:
            plot = plot.sort_values(x_col).reset_index(drop=True)
        return plot, x_col, numeric_cols, temporal
    if len(numeric_cols) >= 2 and len(plot) >= 3:
        candidate = numeric_cols[0]
        values = plot[candidate]
        monotonic_int = (
            pd.api.types.is_integer_dtype(values)
            and values.is_unique
            and (values.diff().dropna() > 0).all()
        )
        if _is_temporal_series(values, candidate) or monotonic_int:
            plot = plot.sort_values(candidate).reset_index(drop=True)
            return plot, candidate, numeric_cols[1:], True
    plot["_row"] = [str(i + 1) for i in range(len(plot))]
    return plot, "_row", numeric_cols, False


def _preview_bar_color(label, value) -> str:
    low = str(label).lower()
    if any(k in low for k in ("night", "free_delivery", "treat")):
        return NIGHT
    if any(k in low for k in ("day", "control")):
        return DAY
    return NEG if float(value) < 0 else NIGHT


def build_result_chart(plot: pd.DataFrame, x_col: str, y_col: str, temporal: bool):
    """Choose a bar, horizontal bar or time-series chart for an Ask-the-Data result."""
    values = plot[y_col].astype(float)
    lo, hi = float(values.min()), float(values.max())
    extra_numeric = [c for c in plot.columns
                     if c != x_col and c != y_col and pd.api.types.is_numeric_dtype(plot[c])
                     and not str(c).startswith("_")]
    x_is_numeric = pd.api.types.is_numeric_dtype(plot[x_col])
    if pd.api.types.is_datetime64_any_dtype(plot[x_col]):
        x_tooltip_type = "temporal"
    else:
        x_tooltip_type = "quantitative" if x_is_numeric else "nominal"
    tooltip = [alt.Tooltip(field=x_col, type=x_tooltip_type, title=column_label(x_col))]
    for c in [y_col, *extra_numeric]:
        fmt = ",.4f" if ("per_" in str(c).lower() or "orders_per" in str(c).lower()) else ",.2f"
        tooltip.append(alt.Tooltip(field=c, type="quantitative", title=column_label(c), format=fmt))

    if temporal:
        if pd.api.types.is_datetime64_any_dtype(plot[x_col]):
            x_type = "temporal"
        elif x_is_numeric:
            x_type = "quantitative"
        else:
            x_type = "ordinal"
        base = alt.Chart(plot).encode(
            x=alt.X(field=x_col, type=x_type, title=column_label(x_col)),
            y=alt.Y(field=y_col, type="quantitative", title=column_label(y_col),
                    scale=alt.Scale(zero=False, nice=True)),
        )
        line = base.mark_line(color=NIGHT, strokeWidth=2.4)
        points = base.mark_point(size=58, filled=True, color=NIGHT).encode(tooltip=tooltip)
        return alt.layer(line, points).properties(height=260)

    if lo >= 0:
        domain_min, domain_max = 0.0, (hi * 1.22 if hi > 0 else 1.0)
    elif hi <= 0:
        domain_min, domain_max = lo * 1.24, max(abs(lo) * 0.08, 1.0)
    else:
        span = hi - lo
        domain_min, domain_max = lo - span * 0.16, hi + span * 0.16

    data = plot.copy()
    data["_bar_color"] = [_preview_bar_color(lbl, val) for lbl, val in zip(data[x_col], values)]
    data["_label"] = [format_result_value(y_col, v) for v in values]
    long_labels = max((len(str(v)) for v in data[x_col]), default=0) > 12 or len(data) > 6
    color = alt.Color("_bar_color:N", scale=None, legend=None)
    if long_labels:
        y_enc = alt.Y(field=x_col, type="nominal", sort=None, title=None,
                      axis=alt.Axis(labelAngle=0, labelLimit=190))
        x_enc = alt.X(field=y_col, type="quantitative", title=column_label(y_col),
                      scale=alt.Scale(domain=[domain_min, domain_max]))
        bars = alt.Chart(data).mark_bar(cornerRadius=4, size=26).encode(
            y=y_enc, x=x_enc, color=color, tooltip=tooltip,
        )
        labels = []
        pos = data[values >= 0]
        neg = data[values < 0]
        if not pos.empty:
            labels.append(alt.Chart(pos).mark_text(
                fontSize=12, fontWeight="bold", font=CHART_FONT, color=INK, align="left", dx=6,
            ).encode(
                y=alt.Y(field=x_col, type="nominal", sort=None),
                x=alt.X(field=y_col, type="quantitative",
                        scale=alt.Scale(domain=[domain_min, domain_max])),
                text="_label:N",
            ))
        if not neg.empty:
            labels.append(alt.Chart(neg).mark_text(
                fontSize=12, fontWeight="bold", font=CHART_FONT, color=INK, align="right", dx=-6,
            ).encode(
                y=alt.Y(field=x_col, type="nominal", sort=None),
                x=alt.X(field=y_col, type="quantitative",
                        scale=alt.Scale(domain=[domain_min, domain_max])),
                text="_label:N",
            ))
        height = max(150, min(300, 34 * len(data) + 72))
        return alt.layer(bars, *labels).properties(height=height)

    x_enc = alt.X(field=x_col, type="nominal", sort=None, title=None,
                  axis=alt.Axis(labelAngle=0, labelLimit=160))
    y_enc = alt.Y(field=y_col, type="quantitative", title=column_label(y_col),
                  scale=alt.Scale(domain=[domain_min, domain_max]))
    bars = alt.Chart(data).mark_bar(cornerRadius=4, size=58).encode(
        x=x_enc, y=y_enc, color=color, tooltip=tooltip,
    )
    labels = []
    pos = data[values >= 0]
    neg = data[values < 0]
    if not pos.empty:
        labels.append(alt.Chart(pos).mark_text(
            fontSize=12, fontWeight="bold", font=CHART_FONT, color=INK, dy=-10,
        ).encode(
            x=alt.X(field=x_col, type="nominal", sort=None),
            y=alt.Y(field=y_col, type="quantitative",
                    scale=alt.Scale(domain=[domain_min, domain_max])),
            text="_label:N",
        ))
    if not neg.empty:
        labels.append(alt.Chart(neg).mark_text(
            fontSize=12, fontWeight="bold", font=CHART_FONT, color=INK, dy=14,
        ).encode(
            x=alt.X(field=x_col, type="nominal", sort=None),
            y=alt.Y(field=y_col, type="quantitative",
                    scale=alt.Scale(domain=[domain_min, domain_max])),
            text="_label:N",
        ))
    return alt.layer(bars, *labels).properties(height=240)


def reference_answer(question: str, con, note: str) -> dict | None:
    """Run the offline reference SQL for a gold-set question, if one is known."""
    mod = nl2sql_mod
    g = next((x for x in mod.load_gold_expected(con) if x["question"].lower() == question.lower()), None)
    if not g:
        return None
    view_name = f"q{int(g['id'][1:]):02d}" if g["id"].startswith("Q") else None
    ref_sql = g.get("gold_sql") or QUESTION_SQL.get(view_name or "")
    if not ref_sql and view_name:
        view_row = con.execute("SELECT sql FROM duckdb_views() WHERE view_name = ?", [view_name]).fetchone()
        view_sql = view_row[0] if view_row and view_row[0] else None
        if view_sql:
            match = re.search(r"\bAS\s+((?:SELECT|WITH)\b.*)$", view_sql,
                              flags=re.IGNORECASE | re.DOTALL)
            ref_sql = match.group(1) if match else view_sql
    if not ref_sql:
        return {"question": question, "sql": None, "df": None,
                "note": f"{note} No reference SQL is available for this question."}
    try:
        df = mod.run_sandboxed(con, ref_sql)
        return {"question": question, "sql": ref_sql, "df": df, "note": note}
    except Exception as e:  # noqa: BLE001
        return {"question": question, "sql": ref_sql, "df": None,
                "note": f"{note} Preview failed: {e}"}


def answer_question(question: str, api_key: str | None, con, model_name: str | None = None) -> dict:
    """Run one Ask-the-Data question through live Gemini or the offline reference fallback."""
    mod = nl2sql_mod
    if not api_key:
        fallback = reference_answer(question, con, "Reference answer (no API key configured — live Gemini disabled).")
        if fallback:
            return fallback
        return {"question": question, "sql": None, "df": None,
                "note": "No API key configured. Pick a gold-set question for the reference answer, "
                        "or add a key in sidebar Settings / set GEMINI_API_KEY to enable live SQL generation."}

    generate, state = mod.make_gemini_generator(
        api_key, model_name or os.environ.get("GEMINI_MODEL")
    )
    feedback, last_sql, last_err = None, None, None
    for attempt in range(1, mod.MAX_ATTEMPTS + 1):
        try:
            sql_raw, expl = generate(question, feedback)
            last_sql = sql_raw
            sql = mod.strip_sql(sql_raw)
            df = mod.run_sandboxed(con, sql)
            return {"question": question, "sql": sql, "explanation": expl, "df": df,
                    "note": f"{state['model']} · attempt {attempt}"}
        except Exception as e:  # noqa: BLE001
            last_err = str(e)
            feedback = f"Error: {last_err}\nSQL attempted: {last_sql or ''}"
    fallback = reference_answer(
        question, con,
        f"Reference answer (live Gemini unavailable after {mod.MAX_ATTEMPTS} attempts; showing offline result).",
    )
    if fallback:
        return fallback
    return {"question": question, "sql": last_sql, "df": None,
            "note": f"Failed after retries: {last_err}"}
