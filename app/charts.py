"""Altair chart builders and column formatting for the Q1–Q12 browser."""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from app.data import CHART_FONT, DAY, INK, NEG, NIGHT, POS
from nightowl.dashboard_ui import (
    INTEGER_LABELS,
    MONEY_LABELS,
    PERCENT_LABELS,
    RATE_LABELS,
)


def answer_column_config(df: pd.DataFrame) -> dict:
    """Return Streamlit column_config formatting for relabeled Q1–Q12 tables."""
    cfg: dict = {}
    for col in df.columns:
        if col in MONEY_LABELS:
            cfg[col] = st.column_config.NumberColumn(format="%.2f")
        elif col in PERCENT_LABELS:
            cfg[col] = st.column_config.NumberColumn(format="%.2f")
        elif col in INTEGER_LABELS:
            cfg[col] = st.column_config.NumberColumn(format="%d")
        elif col in RATE_LABELS:
            cfg[col] = st.column_config.NumberColumn(format="%.4f")
    return cfg


def _two_group_bars(
    df: pd.DataFrame,
    label_col: str,
    label_title: str,
    value_col: str,
    y_title: str,
    color_map: dict[str, str],
    *,
    label_fmt: str = "{:,.2f}",
    y_min: float | None = None,
    y_max: float | None = None,
    tooltip: list | None = None,
    height: int = 205,
):
    """Vertical comparison bars with value labels and a zero baseline when needed."""
    cats = list(color_map)
    data = df.copy()
    values = data[value_col].astype(float)
    fmt = label_fmt if callable(label_fmt) else (lambda v, f=label_fmt: f.format(v))
    data["_label"] = [fmt(v) for v in values]
    lo, hi = float(values.min()), float(values.max())
    domain_min = y_min if y_min is not None else (lo * 1.36 if lo < 0 else 0.0)
    domain_max = y_max if y_max is not None else (hi * 1.24 if hi > 0 else 1.0)
    if domain_max <= domain_min:
        domain_max = domain_min + 1.0
    base = alt.Chart(data).encode(
        x=alt.X(f"{label_col}:N", sort=cats, title=None,
                axis=alt.Axis(labelAngle=0, labelLimit=160)),
        y=alt.Y(f"{value_col}:Q", title=y_title,
                scale=alt.Scale(domain=[domain_min, domain_max])),
    )
    bars = base.mark_bar(cornerRadius=4, size=58).encode(
        color=alt.Color(f"{label_col}:N",
                        scale=alt.Scale(domain=cats, range=[color_map[c] for c in cats]),
                        legend=None),
        tooltip=[alt.Tooltip(f"{label_col}:N", title=label_title), *(tooltip or [])],
    )
    pos = data[data[value_col].astype(float) >= 0]
    neg = data[data[value_col].astype(float) < 0]
    label_layers = []
    if not pos.empty:
        label_layers.append(
            alt.Chart(pos).mark_text(fontSize=12, fontWeight="bold", font=CHART_FONT, color=INK, dy=-10).encode(
                x=alt.X(f"{label_col}:N", sort=cats), y=f"{value_col}:Q", text="_label:N",
            )
        )
    if not neg.empty:
        label_layers.append(
            alt.Chart(neg).mark_text(fontSize=12, fontWeight="bold", font=CHART_FONT, color=INK, dy=14).encode(
                x=alt.X(f"{label_col}:N", sort=cats), y=f"{value_col}:Q", text="_label:N",
            )
        )
    return alt.layer(bars, *label_layers).properties(height=height)


def _two_window_bars(rows: pd.DataFrame, value_col: str, y_title: str,
                     label_fmt: str, tooltip: list, *, y_max: float | None = None):
    """Bar comparison for night vs day answer rows."""
    data = rows.copy()
    data["window"] = data["order_window"].str.title()
    color_map = {"Day": DAY, "Night": NIGHT}
    return _two_group_bars(
        data, "window", "Window", value_col, y_title, color_map,
        label_fmt=label_fmt, y_max=y_max, tooltip=tooltip,
    )


def question_chart(qid: str, qa: dict, answers: dict):
    """Question-specific Altair visual built from one canonical answer's rows."""
    rows = pd.DataFrame(qa.get("rows", []))
    if rows.empty:
        return None

    if qid == "q02":
        data = rows.sort_values("net_gmv", ascending=True).copy()
        data["net_cr"] = data["net_gmv"] / 1e7
        data["_label"] = data["net_cr"].map(lambda v: f"₹{v:.2f} Cr")
        cities = data["city"].tolist()
        base = alt.Chart(data).encode(
            y=alt.Y("city:N", sort=cities, title=None),
            x=alt.X("net_cr:Q", title="Net GMV since launch (₹ crore)",
                    scale=alt.Scale(domain=[0, float(data["net_cr"].max()) * 1.3])),
        )
        bars = base.mark_bar(color=NIGHT, cornerRadius=4, size=22).encode(
            tooltip=[alt.Tooltip("city:N", title="City"),
                     alt.Tooltip("delivered_orders:Q", title="Delivered orders", format=","),
                     alt.Tooltip("delivered_gmv:Q", title="Delivered GMV (₹)", format=",.0f"),
                     alt.Tooltip("refund_gmv:Q", title="Refund GMV (₹)", format=",.0f"),
                     alt.Tooltip("net_gmv:Q", title="Net GMV (₹)", format=",.0f")])
        labels = base.mark_text(align="left", dx=5, color=INK, fontWeight="bold",
                                font=CHART_FONT, fontSize=12).encode(text="_label:N")
        return (bars + labels).properties(height=200)

    if qid == "q03":
        r = rows.iloc[0]
        total = float(r["delivered_orders_since_launch"])
        night = float(r["night_orders"])
        data = pd.DataFrame({
            "window": ["Night (00:00–03:59)", "Day (04:00–23:59)"],
            "orders": [night, total - night],
        })
        data["share_pct"] = 100.0 * data["orders"] / total
        data["_label"] = data["share_pct"].map(lambda v: f"{v:.2f}%")
        cats = data["window"].tolist()
        base = alt.Chart(data).encode(
            y=alt.Y("window:N", sort=cats, title=None),
            x=alt.X("share_pct:Q", title="Share of delivered orders since launch (%)",
                    scale=alt.Scale(domain=[0, 116]),
                    axis=alt.Axis(values=[0, 20, 40, 60, 80, 100])),
        )
        bars = base.mark_bar(cornerRadius=4, size=24).encode(
            color=alt.Color("window:N", scale=alt.Scale(domain=cats, range=[NIGHT, DAY]),
                            legend=None),
            tooltip=[alt.Tooltip("window:N", title="Window"),
                     alt.Tooltip("orders:Q", title="Delivered orders", format=","),
                     alt.Tooltip("share_pct:Q", title="Share (%)", format=".2f")])
        labels = base.mark_text(align="left", dx=5, color=INK, fontWeight="bold",
                                font=CHART_FONT, fontSize=12).encode(text="_label:N")
        return (bars + labels).properties(height=175)

    if qid == "q04":
        return _two_window_bars(
            rows, "aov_gmv", "Average order value (₹)", "₹{:,.2f}",
            [alt.Tooltip("delivered_orders:Q", title="Delivered orders", format=",")],
        )

    if qid == "q05":
        return _two_window_bars(
            rows, "on_time_pct", "On-time delivery rate (%)", "{:.2f}%",
            [alt.Tooltip("delivered_orders:Q", title="Delivered orders", format=",")],
            y_max=100,
        )

    if qid == "q06":
        data = rows.copy()
        data["window"] = data["order_window"].str.title()
        return _two_group_bars(
            data, "window", "Window", "cm_per_order", "Contribution margin per order (₹)",
            {"Day": DAY, "Night": NIGHT},
            label_fmt=lambda v: (f"−₹{abs(v):,.2f}" if v < 0 else f"₹{v:,.2f}"),
            tooltip=[alt.Tooltip("net_revenue:Q", title="Net revenue (₹)", format=",.0f"),
                     alt.Tooltip("rider_cost:Q", title="Rider cost (₹)", format=",.0f"),
                     alt.Tooltip("packaging_cost:Q", title="Packaging cost (₹)", format=",.0f"),
                     alt.Tooltip("night_store_cost:Q", title="Fixed store pool (₹)", format=",.0f")],
        )

    if qid == "q07":
        data = rows.sort_values("cm_per_night_order", ascending=True).copy()
        data["_label"] = data["cm_per_night_order"].map(
            lambda v: f"−₹{abs(v):,.2f}" if v < 0 else f"₹{v:,.2f}")
        worst = data.iloc[0]["city"]
        cities = data["city"].tolist()
        lo = float(data["cm_per_night_order"].min())
        base = alt.Chart(data).encode(
            y=alt.Y("city:N", sort=cities, title=None),
            x=alt.X("cm_per_night_order:Q", title="Night contribution margin per order (₹)",
                    scale=alt.Scale(domain=[lo * 1.36, 4])),
        )
        bars = base.mark_bar(cornerRadius=4, size=22).encode(
            color=alt.Color("city:N", scale=alt.Scale(
                domain=cities,
                range=[NEG if c == worst else "#D9E2F1" for c in cities]), legend=None),
            tooltip=[alt.Tooltip("city:N", title="City"),
                     alt.Tooltip("night_delivered_orders:Q", title="Night orders", format=","),
                     alt.Tooltip("contribution_margin_total:Q", title="Night CM (₹)", format=",.0f"),
                     alt.Tooltip("cm_per_night_order:Q", title="CM / order (₹)", format=",.2f")])
        labels = base.mark_text(align="right", dx=-5, color=INK, fontWeight="bold",
                                font=CHART_FONT, fontSize=12).encode(text="_label:N")
        return (bars + labels).properties(height=200)

    if qid == "q08":
        r = rows.iloc[0]
        total_c = int(r["night_customers"])
        repeat_c = int(r["repeat_customers"])
        repeat_pct = float(r["night_repeat_rate_pct"])
        one_pct = max(0.0, 100.0 - repeat_pct)
        data = pd.DataFrame({
            "group": ["Night customers", "Night customers"],
            "segment": ["Repeat (2+ nights)", "One-time (1 night)"],
            "start": [0.0, repeat_pct], "end": [repeat_pct, 100.0],
            "pct": [repeat_pct, one_pct],
            "customers": [repeat_c, max(0, total_c - repeat_c)],
        })
        data["mid"] = (data["start"] + data["end"]) / 2
        data["_label"] = data["pct"].map(lambda v: f"{v:.2f}%")
        segs = data["segment"].tolist()
        base = alt.Chart(data).encode(
            y=alt.Y("group:N", title=None, axis=alt.Axis(labels=False, ticks=False, domain=False)),
            x=alt.X("start:Q", title="Share of night customers (%)",
                    scale=alt.Scale(domain=[0, 100])),
            x2="end:Q",
        )
        bars = base.mark_bar(height=42, cornerRadius=4).encode(
            color=alt.Color("segment:N", scale=alt.Scale(
                domain=segs, range=[POS, "#E3EAF4"]),
                legend=alt.Legend(title=None, orient="top")),
            tooltip=[alt.Tooltip("segment:N", title="Customer group"),
                     alt.Tooltip("customers:Q", title="Customers", format=","),
                     alt.Tooltip("pct:Q", title="Share (%)", format=".2f")])
        labels = alt.Chart(data).mark_text(fontSize=12, fontWeight="bold", font=CHART_FONT).encode(
            y=alt.Y("group:N", title=None),
            x=alt.X("mid:Q", scale=alt.Scale(domain=[0, 100])),
            text="_label:N",
            color=alt.Color("segment:N", scale=alt.Scale(
                domain=segs, range=["#FFFFFF", "#24364F"]), legend=None),
        )
        return (bars + labels).properties(height=120)

    if qid == "q09":
        return _two_window_bars(
            rows, "refund_rate_pct", "Refund rate (% of delivered GMV)", "{:.2f}%",
            [alt.Tooltip("refunded_gmv:Q", title="Refunded GMV (₹)", format=",.0f"),
             alt.Tooltip("delivered_gmv:Q", title="Delivered GMV (₹)", format=",.0f")],
        )

    if qid == "q12":
        by_group = rows.set_index("experiment_group")
        order = [g for g in ("free_delivery", "control") if g in by_group.index]
        data = pd.DataFrame({
            "group": ["free_delivery (treat)" if g == "free_delivery" else "control" for g in order],
            "_rate": [float(by_group.loc[g, "night_orders_per_assigned_user"]) for g in order],
            "_users": [int(by_group.loc[g, "assigned_users"]) for g in order],
            "_orders": [int(by_group.loc[g, "night_orders"]) for g in order],
        })
        return _two_group_bars(
            data, "group", "Experiment group", "_rate", "Night orders per assigned user",
            {"free_delivery (treat)": NIGHT, "control": DAY},
            label_fmt="{:.4f}",
            tooltip=[alt.Tooltip("_users:Q", title="Assigned users", format=","),
                     alt.Tooltip("_orders:Q", title="Night orders", format=",")],
            height=200,
        )
    return None
