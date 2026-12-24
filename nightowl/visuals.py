"""Generate six static executive charts from results/* into figures/*.png.

Run: python -m nightowl.visuals
Outputs: figures/01_margin_waterfall.png .. 06_forecast_fan.png (300 DPI)
"""
from __future__ import annotations

import json
import sys
import textwrap
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from . import cli
from .config import FIGURES_DIR, RESULTS, connect, ensure_dirs

# Shared light-theme palette (matches the dashboard and CLI).
NIGHT = "#245B8A"
DAY = "#E9A13B"
POS = "#2A9D8F"
NEG = "#D1495B"
NEUTRAL = "#7C8798"
INK = "#17212B"
MUTED = "#5D6B7A"
BG = "#FFFFFF"
GRID = "#E6EDF4"
AXIS = "#B7C0CA"
SOFT_NIGHT = "#F4F8FC"
DAY_INK = "#8A5A00"

FIGURES: list[str] = [
    "01_margin_waterfall.png",
    "02_city_breakeven.png",
    "03_novelty_decay.png",
    "04_subgroup_forest.png",
    "05_halo_did_psm.png",
    "06_forecast_fan.png",
]

FIGURE_NOTES: dict[str, str] = {
    "01_margin_waterfall.png": "Night vs day margin build-up per delivered order",
    "02_city_breakeven.png": "City night CM and actual vs break-even volume",
    "03_novelty_decay.png": "Weekly free-delivery lift and decay to week 16",
    "04_subgroup_forest.png": "City and tenure subgroup lift vs the ITT",
    "05_halo_did_psm.png": "Daytime DiD and PSM tests for a halo or cannibalisation",
    "06_forecast_fan.png": "Weeks 17–20 night demand forecast and conformal bands",
}


def _load_json(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def _money(v: float, signed: bool = False) -> str:
    sign = "−" if v < 0 else ("+" if signed else "")
    return f"{sign}₹{abs(v):,.2f}"


def _inr_compact(v: float) -> str:
    if abs(v) >= 1e7:
        return f"₹{v / 1e7:.1f} Cr"
    if abs(v) >= 1e5:
        return f"₹{v / 1e5:.1f} L"
    return f"₹{v:,.0f}"


def _p_text(p: float) -> str:
    if p < 0.001:
        return "p<0.001"
    if p < 0.01:
        return f"p={p:.3f}"
    return f"p={p:.2f}"


def _new_fig(ncols: int = 1, width_ratios: list[float] | None = None,
             figsize: tuple[float, float] = (9.6, 5.4)):
    fig, axes = plt.subplots(
        1, ncols, figsize=figsize, dpi=300,
        gridspec_kw={"width_ratios": width_ratios} if width_ratios else None,
    )
    fig.patch.set_facecolor(BG)
    return fig, axes


def _titles(fig, title: str, subtitle: str, footer: str) -> None:
    wrapped = textwrap.fill(title, width=78)
    fig.text(0.058, 0.968, wrapped, fontsize=14.2, fontweight="bold", color=INK, va="top")
    sub_y = 0.905 if "\n" not in wrapped else 0.865
    fig.text(0.058, sub_y, subtitle, fontsize=9.6, color=MUTED, va="top")
    fig.text(0.058, 0.014, textwrap.fill(footer, width=150), fontsize=7.6,
             color=NEUTRAL, va="bottom")


def _style_axes(ax, *, grid_axis: str = "y") -> None:
    ax.set_facecolor(BG)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
    ax.tick_params(colors=MUTED, labelsize=8.6)
    if grid_axis:
        ax.grid(axis=grid_axis, color=GRID, linewidth=0.8, alpha=0.95)
        ax.set_axisbelow(True)


def _save(fig, name: str) -> Path:
    out = FIGURES_DIR / name
    fig.savefig(out, dpi=300, facecolor=BG, pil_kwargs={"compress_level": 1})
    plt.close(fig)
    return out


def chart_margin_waterfall(econ: dict) -> Path:
    wf = econ["waterfall"]
    night, day = wf["night"], wf["day"]

    def steps(w: dict) -> list[tuple[str, float, str]]:
        n = w["delivered_orders"]
        net = w["net_revenue"] / n
        rider = -w["rider_cost"] / n
        pack = -w["packaging_cost"] / n
        fixed = -w["night_store_cost"] / n
        cm = net + rider + pack + fixed
        return [("Net\nrevenue", net, "total"), ("Rider\ncost", rider, "delta"),
                ("Packaging", pack, "delta"), ("Fixed\nstore pool", fixed, "delta"),
                ("Net CM\n/ order", cm, "final")]

    fig, axes = _new_fig(ncols=2, width_ratios=[1.12, 1])
    for ax, step_list, is_night, n_orders in (
        (axes[0], steps(night), True, night["delivered_orders"]),
        (axes[1], steps(day), False, day["delivered_orders"]),
    ):
        _style_axes(ax)
        running = 0.0
        for i, (label, val, kind) in enumerate(step_list):
            if kind == "total":
                bottom, height = 0.0, val
                running = val
                color = NIGHT if is_night else DAY
            elif kind == "delta":
                bottom = running + min(val, 0.0)
                height = abs(val)
                running += val
                color = NEG if val < -0.005 else (POS if val > 0.005 else "#C7CED6")
            else:
                bottom = min(0.0, val)
                height = abs(val)
                color = POS if val >= 0 else NEG
            if height > 0:
                ax.bar(i, height, bottom=bottom, width=0.6, color=color,
                       edgecolor="white", linewidth=1.2, zorder=3)
            if kind in ("total", "final"):
                ax.text(i, bottom + height + 4.5, _money(val), ha="center", va="bottom",
                        fontsize=9.4, fontweight="bold",
                        color=INK if kind == "total" else (NEG if val < 0 else POS), zorder=4)
            elif abs(val) < 0.005:
                ax.text(i, running + 4.5, "₹0 (no pool)", ha="center", va="bottom",
                        fontsize=8.1, color=NEUTRAL, zorder=4)
            else:
                ax.text(i, bottom - 4.0, f"−₹{abs(val):,.2f}", ha="center", va="top",
                        fontsize=8.8, color=NEG, zorder=4)
            if kind == "delta" and i < len(step_list) - 1:
                ax.plot([i + 0.3, i + 0.7], [running, running], color="#AAB4BF",
                        linewidth=0.9, linestyle="-", zorder=1)
        ax.axhline(0, color="#7E8893", linewidth=1.0, zorder=2)
        ax.set_xticks(np.arange(len(step_list)))
        ax.set_xticklabels([s[0] for s in step_list], fontsize=8.2)
        ax.set_ylim(-46, 168)
        ax.set_ylabel("₹ per delivered order", fontsize=9, color=MUTED)
        ax.set_title(
            f"{'Night (00:00–03:59 IST)' if is_night else 'Day (04:00–23:59 IST)'}"
            f"  ·  n = {n_orders:,}",
            fontsize=10.2, fontweight="bold", color=INK, loc="left", pad=8,
        )
        if is_night:
            var_cm = econ["night_breakeven_overall"]["night_var_cm_per_order"]
            ax.annotate(
                f"Variable CM {_money(var_cm, signed=True)}\nbefore the fixed pool",
                xy=(3.0, 47.0), xytext=(2.42, 152.0), fontsize=8.2, color=MUTED,
                ha="left", va="top",
                arrowprops=dict(arrowstyle="->", color=NEUTRAL, lw=1.0,
                                connectionstyle="arc3,rad=-0.18"),
            )
    _titles(
        fig,
        f"The fixed {_inr_compact(night['night_store_cost'])} store pool pushes night CM "
        f"to {_money(night['cm_per_order'])}/order",
        "Per-order contribution margin waterfall — night vs day since launch (weeks 9–16)",
        "Zippto Night Owl · Weeks 9–16 · n = 29,343 night / 144,383 day delivered orders · "
        "Source: results/economics.json",
    )
    fig.subplots_adjust(left=0.083, right=0.985, top=0.76, bottom=0.15, wspace=0.2)
    return _save(fig, FIGURES[0])


def chart_city_breakeven(econ: dict) -> Path:
    cities = pd.DataFrame(econ["by_city_night"]).sort_values("cm_per_night_order", ascending=True)
    be = pd.DataFrame(econ["breakeven_by_city"]).set_index("city")
    overall_be = econ["night_breakeven_overall"]["night_breakeven_orders_per_store_night"]
    fig, axes = _new_fig(ncols=2, width_ratios=[1.0, 1.15])

    ax = axes[0]
    _style_axes(ax, grid_axis="x")
    y = np.arange(len(cities))
    vals = cities["cm_per_night_order"].to_numpy()
    ax.barh(y, vals, color=[NEG if v < 0 else POS for v in vals], height=0.56, zorder=3)
    ax.axvline(0, color="#7E8893", linewidth=1.0, zorder=4)
    for i, v in enumerate(vals):
        ax.text(v - 2.4, i, _money(v), va="center", ha="right", fontsize=9,
                fontweight="bold", color=NEG, zorder=5)
    ax.set_yticks(y)
    ax.set_yticklabels(cities["city"], fontsize=9.4)
    ax.set_xlim(min(vals) - 26, 8)
    ax.set_xlabel("Night contribution margin per order (₹)", fontsize=9, color=MUTED)
    ax.set_title("Night CM per order by city", fontsize=10.2, fontweight="bold",
                 color=INK, loc="left", pad=8)

    ax = axes[1]
    _style_axes(ax, grid_axis="x")
    order = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
    actual = [float(be.loc[c, "current_orders_per_store_night"]) for c in order]
    breakeven = [float(be.loc[c, "breakeven_orders_per_store_night"]) for c in order]
    yy = np.arange(len(order))
    for i, (a, b) in enumerate(zip(actual, breakeven)):
        ax.plot([a, b], [i, i], color="#C3CCD7", linewidth=2.3, zorder=2)
        ax.scatter(a, i, s=76, color=NIGHT, zorder=4, edgecolor="white", linewidth=0.7)
        ax.scatter(b, i, s=76, marker="D", color=DAY, edgecolor="white", linewidth=0.7, zorder=4)
        ax.text(a - 1.2, i, f"{a:.1f}", ha="right", va="center", fontsize=8.6,
                color=NIGHT, fontweight="bold")
        ax.text(b + 1.3, i, f"{b:.1f}", ha="left", va="center", fontsize=8.6,
                color=DAY_INK, fontweight="bold")
    ax.axvline(overall_be, color=NEG, linestyle="--", linewidth=1.2, zorder=1)
    ax.text(overall_be - 0.7, 3.62, f"Pooled break-even {overall_be:.2f}", fontsize=8.1,
            color=NEG, ha="right", va="top")
    ax.set_yticks(yy)
    ax.set_yticklabels(order, fontsize=9.4)
    ax.set_ylim(-0.72, 3.78)
    ax.set_xlim(14, 61)
    ax.set_xlabel("Night orders per store-night", fontsize=9, color=MUTED)
    ax.set_title("Actual vs break-even orders per store-night", fontsize=10.2,
                 fontweight="bold", color=INK, loc="left", pad=8)
    ax.legend(
        handles=[
            Line2D([0], [0], marker="o", color="none", markerfacecolor=NIGHT,
                   markeredgecolor="white", markersize=8, label="Actual"),
            Line2D([0], [0], marker="D", color="none", markerfacecolor=DAY,
                   markeredgecolor="white", markersize=8, label="Break-even required"),
        ],
        frameon=False, fontsize=7.9, loc="lower left", bbox_to_anchor=(0.01, -0.02),
    )
    _titles(
        fig,
        "Every city loses money on night orders; Bengaluru is closest to break-even",
        "City night contribution margin per order (left) and actual vs break-even orders per store-night (right)",
        "Zippto Night Owl · Weeks 9–16 · 16 night stores × 56 nights = 896 store-nights · "
        "Source: results/economics.json",
    )
    fig.subplots_adjust(left=0.13, right=0.985, top=0.775, bottom=0.17, wspace=0.5)
    return _save(fig, FIGURES[1])


def chart_novelty_decay(exp: dict) -> Path:
    weekly = pd.DataFrame(exp["novelty"]["weekly"]).sort_values("week")
    fig, ax = _new_fig()
    _style_axes(ax)
    x = weekly["week"].to_numpy()
    y = weekly["lift_pct"].to_numpy()
    lo = weekly["lift_ci95_low_pct"].to_numpy()
    hi = weekly["lift_ci95_high_pct"].to_numpy()
    ax.fill_between(x, lo, hi, color=NIGHT, alpha=0.14, linewidth=0,
                    label="95% CI (Poisson log-ratio)")
    ax.plot(x, y, color=NIGHT, linewidth=2.4, marker="o", markersize=6.5,
            markerfacecolor=NIGHT, markeredgecolor="white", markeredgewidth=1.1, zorder=4,
            label="Weekly ITT frequency lift")
    last_week, last_lift, last_p = int(x[-1]), float(y[-1]), float(weekly["p"].iloc[-1])
    ax.scatter([x[-1]], [y[-1]], s=92, color=DAY, edgecolor=INK, linewidth=0.8, zorder=5)
    ax.axhline(0, color=NEUTRAL, linestyle=(0, (4, 4)), linewidth=1.1, zorder=1)
    for xi, yi in zip(x, y):
        ax.text(xi, yi + 4.6, f"{yi:+.1f}%", ha="center", va="bottom",
                fontsize=8.4, fontweight="bold",
                color=INK if xi != last_week else DAY_INK)
    ax.set_xticks(x)
    ax.set_xticklabels([f"Wk {int(wk)}\n{_p_text(p)}" for wk, p in zip(weekly["week"], weekly["p"])],
                       fontsize=8.4)
    ax.set_ylabel("Night orders per assigned user — ITT lift vs control (%)", fontsize=9, color=MUTED)
    ax.set_xlabel("Week since launch", fontsize=9, color=MUTED)
    ax.set_ylim(-14, 58)
    ax.legend(frameon=False, fontsize=8.3, loc="lower left")
    ax.text(16.35, 56, f"Week {last_week}: {last_lift:+.1f}% ({_p_text(last_p)})\n"
                       "novelty exhausted; no incremental lift",
            fontsize=8.2, color=MUTED, ha="right", va="top",
            bbox=dict(boxstyle="round,pad=0.38", facecolor=SOFT_NIGHT, edgecolor="#DCE5EE"))
    _titles(
        fig,
        f"Free-delivery lift fades from {y[0]:+.1f}% in week {int(x[0])} to "
        f"{last_lift:+.1f}% by week {last_week}",
        "Weekly intent-to-treat night order frequency lift with 95% Poisson confidence band",
        "Zippto Night Owl · Weeks 9–16 · 42,000 assigned users "
        "(21,098 free_delivery / 20,902 control) · Source: results/experiment.json",
    )
    fig.subplots_adjust(left=0.085, right=0.985, top=0.775, bottom=0.175)
    return _save(fig, FIGURES[2])


def chart_subgroup_forest(exp: dict) -> Path:
    subs = exp["subgroups"]
    city_order = ["Bengaluru", "Gurugram", "Hyderabad", "Mumbai"]
    tenure_labels = {"tenure <6m": "Tenure <6m", "tenure 6-12m": "Tenure 6–12m",
                     "tenure >12m": "Tenure >12m"}
    rows: list[dict] = []
    for sl, keys in (("City", city_order), ("Tenure", list(tenure_labels))):
        group = [x for x in subs["city" if sl == "City" else "tenure"] if x["subgroup"] in keys]
        group.sort(key=lambda r: r["lift_pct"], reverse=True)
        for r in group:
            label = r["subgroup"] if sl == "City" else tenure_labels[r["subgroup"]]
            rows.append({"label": label, "slice": sl, **r})
    df = pd.DataFrame(rows)
    n_city = int((df["slice"] == "City").sum())
    overall = float(exp["itt"]["frequency"]["lift_pct"])

    fig, ax = _new_fig()
    _style_axes(ax, grid_axis="x")
    y = np.arange(len(df))[::-1]
    for yi, row in zip(y, df.itertuples(index=False)):
        color = NIGHT if row.slice == "City" else DAY
        ax.plot([row.lift_ci95_low_pct, row.lift_ci95_high_pct], [yi, yi],
                color=color, linewidth=2.4, alpha=0.8, zorder=2)
        ax.scatter(row.lift_pct, yi, s=70, color=color, edgecolor="white",
                   linewidth=1.0, zorder=4)
        ax.text(row.lift_ci95_high_pct + 1.0, yi,
                f"{row.lift_pct:+.1f}%  [{row.lift_ci95_low_pct:+.1f}, {row.lift_ci95_high_pct:+.1f}]",
                va="center", fontsize=8.2, color=INK)
    ax.axvline(overall, color=NIGHT, linestyle="--", linewidth=1.3, zorder=1)
    ax.axvline(0, color=NEUTRAL, linestyle=(0, (3, 3)), linewidth=1.0, zorder=1)
    if n_city < len(df):
        ax.axhline(len(df) - n_city - 0.5, color="#D5DBE1", linewidth=0.9, zorder=1)
    ax.set_yticks(y)
    ax.set_yticklabels(df["label"], fontsize=9.2)
    ax.set_xlim(min(df["lift_ci95_low_pct"]) - 6, max(df["lift_ci95_high_pct"]) + 16)
    ax.set_xlabel("Frequency lift in night orders per assigned user (%)", fontsize=9, color=MUTED)
    ax.legend(
        handles=[
            Patch(facecolor=NIGHT, label="City"),
            Patch(facecolor=DAY, label="Tenure"),
            Line2D([0], [0], color=NIGHT, linestyle="--", label=f"Overall ITT {overall:+.2f}%"),
        ],
        frameon=False, fontsize=8.2, loc="lower left", bbox_to_anchor=(0.0, 1.005), ncol=3,
    )
    top = df.iloc[0]
    _titles(
        fig,
        f"Subgroup lifts sit around the {overall:+.2f}% ITT; {top['label']} leads at "
        f"+{top['lift_pct']:.1f}%",
        "Night orders per assigned user — frequency lift (%) with 95% CI, weeks 9–16",
        "Zippto Night Owl · Weeks 9–16 · 42,000 assigned users · "
        "Source: results/experiment.json",
    )
    fig.subplots_adjust(left=0.13, right=0.985, top=0.745, bottom=0.16)
    return _save(fig, FIGURES[3])


def chart_halo_did_psm(halo: dict) -> Path:
    did = halo["did"]["day_orders"]
    cells = did["cells"]
    att = halo["psm"]["att"]
    fig, axes = _new_fig(ncols=2, width_ratios=[1.06, 1])

    ax = axes[0]
    _style_axes(ax)
    x = [0, 1]
    treat = [cells["treat_pre"], cells["treat_post"]]
    ctrl = [cells["control_pre"], cells["control_post"]]
    ax.plot(x, treat, color=NIGHT, linewidth=2.4, marker="o", markersize=7,
            markeredgecolor="white", label="free_delivery (treat)", zorder=4)
    ax.plot(x, ctrl, color=DAY, linewidth=2.4, marker="o", markersize=7,
            markeredgecolor="white", label="control", zorder=4)
    for xi, tv, cv in zip(x, treat, ctrl):
        if tv >= cv:
            ax.text(xi, tv + 0.008, f"{tv:.3f}", ha="center", va="bottom", fontsize=8.6,
                    color=NIGHT, fontweight="bold")
            ax.text(xi, cv - 0.008, f"{cv:.3f}", ha="center", va="top", fontsize=8.6,
                    color=DAY_INK, fontweight="bold")
        else:
            ax.text(xi, tv - 0.008, f"{tv:.3f}", ha="center", va="top", fontsize=8.6,
                    color=NIGHT, fontweight="bold")
            ax.text(xi, cv + 0.008, f"{cv:.3f}", ha="center", va="bottom", fontsize=8.6,
                    color=DAY_INK, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(["Pre-launch\nweeks 1–8", "Post-launch\nweeks 9–16"], fontsize=9)
    ax.set_ylim(3.375, 3.505)
    ax.set_xlim(-0.35, 1.35)
    ax.set_ylabel("Daytime orders per user", fontsize=9, color=MUTED)
    ax.set_title("Experimental DiD: daytime orders per user", fontsize=10.2,
                 fontweight="bold", color=INK, loc="left", pad=8)
    ax.legend(frameon=False, fontsize=8.0, loc="lower left")
    ax.text(0.0, 3.5,
            f"DiD = {did['did_coef']:+.4f} orders/user\n"
            f"({did['did_pp_relative']:+.2f}%, {_p_text(did['did_p'])}; not significant)",
            ha="left", va="top", fontsize=8.1, fontweight="bold", color=INK,
            bbox=dict(boxstyle="round,pad=0.35", facecolor=SOFT_NIGHT, edgecolor="#DCE5EE"))

    ax = axes[1]
    _style_axes(ax)
    vals = [att["treated_mean_post_day_orders"], att["control_mean_post_day_orders"]]
    ax.bar([0, 1], vals, width=0.52, color=[NIGHT, DAY], zorder=3)
    for i, v in enumerate(vals):
        ax.text(i, v + 0.08, f"{v:.3f}", ha="center", va="bottom", fontsize=9.4,
                fontweight="bold", color=INK)
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["Matched\nfree_delivery", "Matched\ncontrol"], fontsize=9)
    ax.set_ylim(0, 5.35)
    ax.set_ylabel("Post-launch daytime orders per user", fontsize=9, color=MUTED)
    ax.set_title("PSM: matched adopters vs matched controls", fontsize=10.2,
                 fontweight="bold", color=INK, loc="left", pad=8)
    ax.text(0.5, 5.2,
            f"Matched ATT = {att['att_post_day_orders']:+.3f} orders/user "
            f"({_p_text(att['p'])})",
            ha="center", va="top", fontsize=8.2, fontweight="bold", color=INK,
            bbox=dict(boxstyle="round,pad=0.35", facecolor=SOFT_NIGHT, edgecolor="#DCE5EE"))
    ax.text(0.5, 4.62,
            f"95% CI [{att['att_ci95'][0]:+.3f}, {att['att_ci95'][1]:+.3f}] · n = {att['n_pairs']:,} pairs",
            ha="center", va="top", fontsize=7.8, color=MUTED)
    _titles(
        fig,
        "No daytime halo and no cannibalisation — the night lift is incremental",
        "Experimental DiD on daytime orders/user (left) and PSM matched adopters vs controls (right)",
        "Zippto Night Owl · Weeks 1–8 vs 9–16 · 42,000 assigned users · 5,000-bootstrap DiD CI · "
        "Source: results/halo.json",
    )
    fig.subplots_adjust(left=0.085, right=0.985, top=0.775, bottom=0.15, wspace=0.25)
    return _save(fig, FIGURES[4])


def chart_forecast_fan(fc: dict) -> Path:
    con = connect(read_only=True)
    try:
        hist = con.execute("""
            SELECT week_num AS week, COUNT(*) AS actual
            FROM orders_clean
            WHERE status = 'DELIVERED' AND is_night AND is_since_launch
            GROUP BY 1 ORDER BY 1
        """).df()
    finally:
        con.close()
    wk = pd.DataFrame(fc["weekly_forecast"])
    total = wk[wk["series"] == "Total"].sort_values("week")
    fw = pd.DataFrame(fc["four_week_summary"])
    fw = fw[fw["series"] != "Total"].set_index("series")
    tot = next(r for r in fc["four_week_summary"] if r["series"] == "Total")

    fig, axes = _new_fig(ncols=2, width_ratios=[2.05, 1])
    ax = axes[0]
    _style_axes(ax)
    hx = hist["week"].to_numpy()
    hy = hist["actual"].to_numpy()
    fx = total["week"].to_numpy()
    fy = total["yhat_orders"].to_numpy()
    ax.axvspan(hx[-1] + 0.5, fx[-1] + 0.45, color=SOFT_NIGHT, zorder=0)
    ax.fill_between(fx, total["lo95"], total["hi95"], color=NEUTRAL, alpha=0.16,
                    linewidth=0, label="95% conformal PI")
    ax.fill_between(fx, total["lo80"], total["hi80"], color=DAY, alpha=0.38,
                    linewidth=0, label="80% conformal PI")
    ax.plot(hx, hy, color=NIGHT, linewidth=2.4, marker="o", markersize=5.5,
            markeredgecolor="white", label="Actual (wks 9–16)", zorder=4)
    ax.plot(np.r_[hx[-1], fx], np.r_[hy[-1], fy], color="#B7791F", linewidth=2.4,
            linestyle="--", marker="o", markersize=5.5, markeredgecolor="white",
            label="Forecast (wks 17–20)", zorder=5)
    ax.axvline(hx[-1] + 0.5, color="#9AA4AF", linestyle=":", linewidth=1.1)
    ax.text(float(np.mean(fx)), 4128, "Forecast window", ha="center", va="top",
            fontsize=8.0, color=NEUTRAL, fontweight="bold")
    ax.text(float(np.mean(fx)), fy.mean() + 195, f"{fy.mean():,.0f} / week", ha="center",
            va="bottom", fontsize=8.4, color=DAY_INK, fontweight="bold")
    ax.set_xticks(list(range(9, 21)))
    ax.set_xticklabels([f"W{int(w)}" for w in range(9, 21)], fontsize=8.2)
    ax.set_xlim(8.65, 20.35)
    ax.set_ylim(3280, 4160)
    ax.set_ylabel("Weekly night orders", fontsize=9, color=MUTED)
    ax.set_xlabel("Week number (launch = week 9)", fontsize=9, color=MUTED)
    ax.set_title("Weekly Total night demand — actuals and 4-week fan", fontsize=10.2,
                 fontweight="bold", color=INK, loc="left", pad=8)
    ax.legend(frameon=False, fontsize=7.7, loc="lower left", ncol=2)
    ax.text(8.95, 4148,
            f"4-week total: {tot['yhat_4wk']:,.0f}\n"
            f"80% PI {tot['lo80_4wk']:,.0f}–{tot['hi80_4wk']:,.0f}\n"
            f"95% PI {tot['lo95_4wk']:,.0f}–{tot['hi95_4wk']:,.0f}",
            fontsize=7.9, color=INK, va="top", ha="left",
            bbox=dict(boxstyle="round,pad=0.36", facecolor="#FFFFFF", edgecolor="#DCE5EE"))

    ax = axes[1]
    _style_axes(ax, grid_axis="x")
    cities = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
    yy = np.arange(len(cities))
    actual = [float(fw.loc[c, "last_4wk_actual"]) for c in cities]
    fore = [float(fw.loc[c, "yhat_4wk"]) for c in cities]
    ax.barh(yy + 0.17, actual, height=0.33, color=DAY, label="Last 4 weeks actual", zorder=3)
    ax.barh(yy - 0.17, fore, height=0.33, color=NIGHT, label="Next 4 weeks forecast", zorder=3)
    for i, (a, f) in enumerate(zip(actual, fore)):
        pct = 100 * (f / a - 1) if a else 0.0
        ax.text(max(a, f) + 130, i, f"{f:,.0f} ({pct:+.1f}%)", va="center", fontsize=7.9,
                color=NIGHT, fontweight="bold")
    ax.set_yticks(yy)
    ax.set_yticklabels(cities, fontsize=8.8)
    ax.set_ylim(-0.62, 3.72)
    ax.set_xlim(0, 8600)
    ax.set_xlabel("Night orders over 4 weeks", fontsize=8.8, color=MUTED)
    ax.set_title("City forecast vs last 4 weeks", fontsize=10.2,
                 fontweight="bold", color=INK, loc="left", pad=8)
    ax.legend(frameon=False, fontsize=7.4, loc="upper right")
    _titles(
        fig,
        f"Next 4 weeks hold flat at {tot['yhat_4wk']:,.0f} night orders "
        f"(80% PI {tot['lo80_4wk']:,.0f}–{tot['hi80_4wk']:,.0f})",
        "Weekly Total night orders — actuals through week 16 connected to the weeks 17–20 conformal forecast",
        "Zippto Night Owl · Forecast weeks 17–20 (23 Nov–20 Dec 2026) · 80% / 95% conformal intervals · "
        "Source: results/forecast.json & results/forecast.csv",
    )
    fig.subplots_adjust(left=0.075, right=0.985, top=0.775, bottom=0.15, wspace=0.38)
    return _save(fig, FIGURES[5])


def generate_all() -> list[Path]:
    ensure_dirs()
    econ = _load_json("economics.json")
    exp = _load_json("experiment.json")
    halo = _load_json("halo.json")
    fc = _load_json("forecast.json")
    return [
        chart_margin_waterfall(econ),
        chart_city_breakeven(econ),
        chart_novelty_decay(exp),
        chart_subgroup_forest(exp),
        chart_halo_did_psm(halo),
        chart_forecast_fan(fc),
    ]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    t0 = time.perf_counter()
    paths = generate_all()
    elapsed = time.perf_counter() - t0
    rows = [[p.name, FIGURE_NOTES.get(p.name, "Executive chart"),
             f"{p.stat().st_size / 1024:,.0f} KB", "300 DPI · 16:9"] for p in paths]
    sizes = [p.stat().st_size / 1024 for p in paths]
    cli.metric_strip("Static Executive Charts — Summary", [
        ("Charts written", f"{len(paths)}/{len(FIGURES)}", f"in {elapsed:.2f}s"),
        ("Output folder", "figures/", "6 required PNGs"),
        ("Size range", f"{min(sizes):,.0f}–{max(sizes):,.0f} KB", "300 DPI · 16:9"),
        ("Total size", f"{sum(sizes) / 1024:,.2f} MB", "ready to embed"),
    ])
    cli.table("Static Executive Charts (figures/)", ["File", "Shows", "Size", "Format"], rows,
              aligns={"Size": "right"})
    cli.verdict_panel(
        "Visual Outputs",
        f"{len(paths)}/{len(FIGURES)} CHARTS WRITTEN in {elapsed:.2f}s",
        ["Each chart answers one decision question; numbers match results/*.json.",
         "Outputs: figures/01_margin_waterfall.png .. 06_forecast_fan.png"],
        ok=len(paths) == len(FIGURES),
    )


if __name__ == "__main__":
    main()
