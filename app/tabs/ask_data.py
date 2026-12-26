"""Ask-the-Data tab: NL-to-SQL benchmark scorecard, query explorer, auto-charting, and session history."""
from __future__ import annotations

from html import escape as html_escape

import pandas as pd
import streamlit as st

from app.data import chart_theme, get_con, load_json
from app.nl2sql_ui import (
    answer_question,
    build_result_chart,
    column_label,
    format_result_value,
    pick_metric_column,
    prepare_result_frame,
)
from nightowl import nl2sql as nl2sql_mod
from nightowl.dashboard_ui import benchmark_issues, benchmark_summary, scope_badge


def _clear_nl_history() -> None:
    st.session_state["nl_history"] = []
    st.session_state["nl_answer"] = None


def _remember_nl_answer(answer: dict) -> None:
    df = answer.get("df")
    rows = df.head(200).to_dict("records") if df is not None else None
    entry = {
        "question": answer.get("question", ""),
        "note": answer.get("note", ""),
        "sql": answer.get("sql"),
        "rows": rows,
    }
    hist = list(st.session_state.get("nl_history") or [])
    hist.append(entry)
    st.session_state["nl_history"] = hist[-5:]


def render_ask_data(
    active_key: str | None,
    server_key: str | None,
    server_model: str | None,
    key_source: str,
) -> None:
    """Render the Ask-the-Data tab."""
    st.markdown(f"### Natural-language SQL explorer &nbsp; {scope_badge('unfiltered')}", unsafe_allow_html=True)
    st.caption("Not filtered by sidebar; queries run against the read-only DuckDB sandbox with a row cap. "
               f"Active key source: {key_source}. Without a key, gold-set questions return reference SQL.")
    con = get_con()
    nl = load_json("results/nl2sql.json")
    sample = pd.DataFrame([{"id": g["id"], "kind": g["kind"], "question": g["question"]}
                           for g in nl2sql_mod.load_gold_expected(con)])
    if sample.empty:
        sample = pd.DataFrame(columns=["id", "kind", "question"])

    if nl:
        secret_values = tuple(sorted({v for v in (active_key, server_key) if v}))
        issues = benchmark_issues(nl, secret_values=secret_values)
        if issues:
            st.warning("Benchmark payload validation warning: " + "; ".join(issues))
        summary = benchmark_summary(nl) or {}
        mode_label = summary.get("mode") or "unknown mode"
        if str(mode_label).upper().startswith("SELFTEST"):
            st.info("Benchmark artifact is a harness self-test, not a live Gemini run. "
                    "Run `python -m nightowl.nl2sql` with an API key for a live benchmark.")
        st.markdown(
            f"**Latest benchmark scorecard** &nbsp; {scope_badge('canonical')}  \n"
            f"<span class='inline-hint'>{html_escape(str(mode_label))} · "
            f"{html_escape(str(summary.get('model', '')))} · "
            f"{html_escape(str(summary.get('timestamp_utc', '')))}</span>",
            unsafe_allow_html=True,
        )

        def _rate_text(v) -> str:
            return f"{float(v):.1f}%" if v is not None else "—"

        with st.container(key="kpi_row_benchmark"):
            s1, s2, s3, s4, s5 = st.columns(5, gap="medium")
            s1.metric("Execution success", _rate_text(summary.get("execution_success_rate_pct")),
                      help=f"{summary.get('n_questions', 0)} gold questions executed in the read-only sandbox.")
            s2.metric("Exact match", _rate_text(summary.get("exact_match_rate_pct")),
                      help="All gold questions: alias-aware, row-order-insensitive exact match.")
            s3.metric("Official Q1–Q12", _rate_text(summary.get("official_12_match_rate_pct")))
            s4.metric("Adversarial", _rate_text(summary.get("adversarial_match_rate_pct")))
            lat = summary.get("mean_latency_ms")
            s5.metric("Mean latency", f"{float(lat):,.0f} ms" if lat is not None else "—")
        nl_df = pd.DataFrame(nl.get("results") or [])
        with st.expander(f"Per-question benchmark results · {summary.get('n_questions', len(nl_df))} questions",
                         expanded=False):
            show_cols = [c for c in ("id", "kind", "exec_ok", "matched", "attempts", "latency_ms", "question")
                         if c in nl_df.columns]
            st.dataframe(nl_df[show_cols] if show_cols else nl_df,
                         hide_index=True, width="stretch",
                         alt="Per-question NL-to-SQL benchmark results")
    else:
        st.info("No live benchmark shipped; run `python -m nightowl.nl2sql` with GEMINI_API_KEY / "
                "GOOGLE_API_KEY to generate `results/nl2sql.json` and `reports/nl2sql.md`.")

    st.space("small")
    api_key = active_key

    quick_picks = {
        "Night CM/order by city": next((q for q in sample["question"] if "most negative contribution margin per night order" in q), ""),
        "Weekly experiment lift": next((q for q in sample["question"] if q.lower().startswith("experiment:")), ""),
        "Refund rate night vs day": next((q for q in sample["question"] if "refund rate" in q.lower()), ""),
        "Night store-night pool": next((q for q in sample["question"] if "store-night" in q.lower()), ""),
    }
    quick_picks = {k: v for k, v in quick_picks.items() if v}
    if "nl_answer" not in st.session_state:
        st.session_state["nl_answer"] = None

    with st.container(border=True, key="card_ask"):
        picked = st.pills("Quick picks", list(quick_picks.keys()), selection_mode="single", key="ask_quick_pick")
        if picked and picked != st.session_state.get("_applied_quick_pick"):
            st.session_state["ask_question_input"] = quick_picks[picked]
            st.session_state["_applied_quick_pick"] = picked
            ans = answer_question(quick_picks[picked], api_key, con, server_model)
            st.session_state["nl_answer"] = ans
            _remember_nl_answer(ans)
        st.caption("Pick a quick question to run immediately, or type your own below and press Ask.")
        with st.form("ask_form"):
            q = st.text_input("Your question", key="ask_question_input",
                              placeholder="e.g. What is the night refund rate since launch?")
            pick = st.selectbox("…or choose a gold-set question",
                                ["—"] + sample["question"].tolist() if len(sample) else ["—"])
            submitted = st.form_submit_button("Ask")
        if submitted:
            question = q.strip() or (pick if pick != "—" else "")
            if not question:
                st.warning("Type a question first.")
            else:
                ans = answer_question(question, api_key, con, server_model)
                st.session_state["nl_answer"] = ans
                _remember_nl_answer(ans)
        st.caption(f"Sandbox: read-only DuckDB `SELECT` with a {nl2sql_mod.ROW_CAP:,}-row cap; "
                   "sidebar filters do not apply.")

    a = st.session_state.get("nl_answer")
    if a:
        with st.container(border=True, key="card_answer"):
            st.markdown(f"**{a['question']}**")
            st.caption(a.get("note", ""))
            if a.get("explanation"):
                st.markdown(f"_{a['explanation']}_")
            if a.get("df") is not None:
                df = a["df"]
                st.dataframe(df, hide_index=True, width="stretch",
                             alt=f"Query result table for {a['question']}")
                numeric_cols = [c for c in df.columns
                                if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])]
                if len(df) == 1 and numeric_cols:
                    st.markdown("**Result summary**")
                    with st.container(key="kpi_row_ask"):
                        for start in range(0, len(numeric_cols), 4):
                            chunk = numeric_cols[start:start + 4]
                            slots = st.columns(len(chunk), gap="medium")
                            for slot, col in zip(slots, chunk):
                                slot.metric(column_label(col), format_result_value(col, df.iloc[0][col]))
                elif 2 <= len(df) <= 30 and numeric_cols:
                    plot, x_col, metric_choices, temporal = prepare_result_frame(df)
                    if x_col and metric_choices:
                        default_metric = pick_metric_column(
                            metric_choices, a.get("question", "")) or metric_choices[0]
                        if len(metric_choices) == 1:
                            y_col = metric_choices[0]
                        else:
                            y_col = st.selectbox(
                                "Chart metric", metric_choices,
                                index=metric_choices.index(default_metric),
                                format_func=column_label, key="auto_chart_metric",
                            )
                        st.markdown("**Preview chart**")
                        chart = build_result_chart(plot, x_col, y_col, temporal)
                        st.altair_chart(chart_theme(chart), width="stretch",
                                        alt=f"Preview chart of {column_label(y_col)}")
                st.download_button("Download result CSV", df.to_csv(index=False).encode("utf-8"),
                                   file_name="ask_the_data_result.csv", mime="text/csv", key="ask_download")
            if a.get("sql"):
                with st.expander("View SQL query", expanded=False):
                    st.code(a["sql"], language="sql")

    hist = st.session_state.get("nl_history") or []
    if hist:
        st.space("small")
        with st.container(border=True, key="card_nl_history"):
            hh_l, hh_r = st.columns([3.5, 1], gap="medium", vertical_alignment="bottom")
            hh_l.markdown(f"**Session history** · last {len(hist)} question(s)")
            hh_r.button("Clear history", key="clear_nl_history", on_click=_clear_nl_history)
            for h in reversed(hist):
                title = f"{h.get('question', '')} · {h.get('note', '')}"[:160]
                with st.expander(title, expanded=False):
                    if h.get("sql"):
                        st.code(h["sql"], language="sql")
                    if h.get("rows"):
                        st.dataframe(pd.DataFrame(h["rows"]), hide_index=True, width="stretch",
                                     alt="Saved query result rows")
