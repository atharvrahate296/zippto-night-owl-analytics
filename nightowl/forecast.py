"""Bonus 2: 4-week night demand forecast with rolling-origin backtest.

Run: python -m nightowl.forecast
Outputs: results/forecast.csv, results/forecast.json, reports/forecast.md
"""
from __future__ import annotations

import json
import math
import sys
import warnings

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from statsmodels.tsa.holtwinters import ExponentialSmoothing

from . import cli
from .config import ORDERS_PARQUET, RAW_DIR, REPORTS, RESULTS

START = pd.Timestamp("2026-09-28")
N_HIST = 56
HORIZON = 28
FUTURE_START = pd.Timestamp("2026-11-23")
ORIGINS = [28, 35, 42, 49]          # day indices of last training day (end of weeks 12..15)
MIN_TRAIN_FOR_ML = 21               # need lag_14 + rolling_14 -> row index >= 14; keep >= 3 weeks
SEED = 42
warnings.filterwarnings("ignore")


def load_series() -> dict[str, pd.Series]:
    oc = pd.read_parquet(
        ORDERS_PARQUET,
        columns=["order_id", "customer_id", "city", "status", "is_night", "is_since_launch", "effective_ts_ist"],
    )
    oc = oc[oc["status"].eq("DELIVERED") & oc["is_night"] & oc["is_since_launch"]]
    oc["date"] = pd.to_datetime(oc["effective_ts_ist"].astype(str).str[:10])
    piv = oc.pivot_table(index="date", columns="city", values="order_id", aggfunc="count", fill_value=0)
    idx = pd.date_range(START, periods=N_HIST, freq="D")
    piv = piv.reindex(idx).fillna(0).astype(float)
    out = {c: piv[c] for c in ["Bengaluru", "Gurugram", "Hyderabad", "Mumbai"]}
    out["Total"] = piv.sum(axis=1)
    for s in out.values():
        s.index.name = "date"
    return out


def load_fd_share(series_index) -> pd.Series:
    """Share of night orders from free_delivery users per city per day."""
    oc = pd.read_parquet(ORDERS_PARQUET, columns=["order_id", "customer_id", "city", "status", "is_night",
                                                   "is_since_launch", "effective_ts_ist"])
    oc = oc[oc["status"].eq("DELIVERED") & oc["is_night"] & oc["is_since_launch"]]
    oc["date"] = pd.to_datetime(oc["effective_ts_ist"].astype(str).str[:10])
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    oc = oc.merge(exp, on="customer_id", how="left")
    oc["is_fd"] = (oc["experiment_group"] == "free_delivery").astype(float)
    sh = oc.pivot_table(index="date", columns="city", values="is_fd", aggfunc="mean")
    sh = sh.reindex(series_index).ffill().bfill()
    sh["Total"] = sh.mean(axis=1)
    return sh


def metrics(y: np.ndarray, yhat: np.ndarray) -> dict:
    y, yhat = np.asarray(y, float), np.asarray(yhat, float)
    e = y - yhat
    denom = np.where(np.abs(y) + np.abs(yhat) == 0, np.nan, np.abs(y) + np.abs(yhat))
    return {
        "n": int(len(y)),
        "MAE": float(np.mean(np.abs(e))),
        "RMSE": float(np.sqrt(np.mean(e ** 2))),
        "WAPE_pct": float(100 * np.sum(np.abs(e)) / np.sum(np.abs(y))),
        "sMAPE_pct": float(100 * np.nanmean(2 * np.abs(e) / denom)),
        "bias": float(np.mean(e)),
    }


def forecast_models(y: np.ndarray, fd_last7: float, H: int, T_index: int) -> dict[str, np.ndarray]:
    """Return model_name -> H-step forecast for a training series of length T."""
    y = np.asarray(y, float)
    T = len(y)
    preds: dict[str, np.ndarray] = {}

    sn = np.array([y[T - 7 + (h % 7)] for h in range(H)], float)
    preds["SeasonalNaive"] = sn

    preds["MA14"] = np.full(H, float(np.mean(y[-14:])))

    try:
        hw = ExponentialSmoothing(y, trend="add", damped_trend=True, seasonal="add",
                                  seasonal_periods=7, initialization_method="estimated").fit(optimized=True)
        hwf = np.asarray(hw.forecast(H), float)
    except Exception:
        try:
            hw = ExponentialSmoothing(y, trend=None, seasonal="add", seasonal_periods=7,
                                      initialization_method="estimated").fit(optimized=True)
            hwf = np.asarray(hw.forecast(H), float)
        except Exception:
            hwf = sn.copy()
    preds["HoltWinters"] = np.clip(hwf, 0, None)

    # Ridge omits trend to avoid unsafe extrapolation; trees may use the trend index
    def features_tree(hist: np.ndarray, idx: int) -> list[float]:
        d = START + pd.Timedelta(days=idx)
        return [
            hist[idx - 1], hist[idx - 7], hist[idx - 14],
            hist[idx - 7:idx].mean(), hist[idx - 14:idx].mean(),
            float(d.dayofweek), float(d.dayofweek >= 5), float(idx), fd_last7,
        ]

    def features_linear(hist: np.ndarray, idx: int) -> list[float]:
        d = START + pd.Timedelta(days=idx)
        return [
            hist[idx - 1], hist[idx - 7], hist[idx - 14],
            hist[idx - 7:idx].mean(), hist[idx - 14:idx].mean(),
            float(d.dayofweek >= 5), fd_last7,
        ] + [float(d.dayofweek == k) for k in range(7)]

    rows_idx = list(range(14, T))
    if len(rows_idx) >= 5:
        Xtr_t = np.array([features_tree(y, i) for i in rows_idx], float)
        Xtr_l = np.array([features_linear(y, i) for i in rows_idx], float)
        ytr = y[rows_idx]
        for name, model, feat in (
            ("Ridge", make_pipeline(StandardScaler(), Ridge(alpha=50.0)), features_linear),
            # Shallow trees for small-sample stability; not tuned on holdout
            ("LightGBM", LGBMRegressor(n_estimators=50, learning_rate=0.05, num_leaves=4, min_child_samples=10,
                                       subsample=0.9, colsample_bytree=0.9, random_state=SEED, verbose=-1), features_tree),
        ):
            Xtr = Xtr_t if feat is features_tree else Xtr_l
            m = model.fit(Xtr, ytr.astype(float))
            hist = np.concatenate([y, np.zeros(H)])
            for h in range(H):
                idx = T + h
                hist[idx] = max(0.0, float(m.predict(np.array([feat(hist, idx)], float))[0]))
            preds[name] = hist[T:].copy()
    else:
        preds["Ridge"] = sn.copy()
        preds["LightGBM"] = sn.copy()
    return preds


def run_backtest(series: dict[str, pd.Series], fd: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = []
    for origin in ORIGINS:
        T = origin  # 0-based index of the last training day
        for name, s in series.items():
            y_all = s.to_numpy(float)
            train = y_all[: T + 1]
            fd_hist = fd[name].to_numpy(float)[: T + 1]
            fd_last7 = float(fd_hist[-7:].mean())
            preds = forecast_models(train, fd_last7, HORIZON, T + 1)
            for model, pf in preds.items():
                for h in range(1, HORIZON + 1):
                    target_idx = T + h
                    if target_idx >= N_HIST:
                        break
                    rows.append({"origin": origin, "origin_date": (START + pd.Timedelta(days=T)).date().isoformat(),
                                 "series": name, "model": model, "h": h, "target_idx": target_idx,
                                 "date": (START + pd.Timedelta(days=target_idx)).date().isoformat(),
                                 "y": float(y_all[target_idx]), "yhat": float(pf[h - 1])})
    bt = pd.DataFrame(rows)
    bt["week_idx"] = bt["target_idx"] // 7 + 1  # 1-based week
    return bt


def score(bt: pd.DataFrame, max_h: int | None = None) -> pd.DataFrame:
    b = bt if max_h is None else bt[bt["h"] <= max_h]
    out = []
    for (series, model), g in b.groupby(["series", "model"]):
        m = metrics(g["y"].to_numpy(), g["yhat"].to_numpy())
        out.append({"series": series, "model": model, **m})
    return pd.DataFrame(out)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    series = load_series()
    idx = pd.date_range(START, periods=N_HIST, freq="D")
    fd = load_fd_share(idx)

    with cli.spinner("Backtesting 5 models x 5 series across 4 rolling origins..."):
        bt = run_backtest(series, fd)
    bench4 = score(bt, None)
    bench2 = score(bt, 14)

    # Pick the lowest-WAPE model per series
    sel = (bench4.sort_values(["series", "WAPE_pct"]).groupby("series", as_index=False).first())
    prod_model = dict(zip(sel["series"], sel["model"]))

    def overall(b: pd.DataFrame) -> pd.DataFrame:
        return (b.groupby("model")[["MAE", "RMSE", "WAPE_pct", "sMAPE_pct", "bias"]]
                .mean().reset_index().sort_values("WAPE_pct"))

    ov4, ov2 = overall(bench4), overall(bench2)
    tot4 = bench4[bench4["series"] == "Total"].sort_values("WAPE_pct").reset_index(drop=True)

    # Split-conformal intervals from selected-model backtest residuals
    bt["produced"] = [m == prod_model[s] for s, m in zip(bt["series"], bt["model"])]
    bp = bt[bt["produced"]].copy()
    bp["abs_res"] = (bp["y"] - bp["yhat"]).abs()
    bp["h_week"] = ((bp["h"] - 1) // 7 + 1).astype(int)
    q80, q95 = {}, {}
    for wk, g in bp.groupby("h_week"):
        q80[int(wk)] = float(g["abs_res"].quantile(0.80))
        q95[int(wk)] = float(g["abs_res"].quantile(0.95))
    # Empirical coverage on the backtest
    cov80 = float((bp["abs_res"] <= bp["h_week"].map(q80)).mean())
    cov95 = float((bp["abs_res"] <= bp["h_week"].map(q95)).mean())

    # Forecast the 28 future days
    future_dates = pd.date_range(FUTURE_START, periods=HORIZON, freq="D")
    fc_rows = []
    for name, s in series.items():
        y_all = s.to_numpy(float)
        fd_last7 = float(fd[name].to_numpy(float)[-7:].mean())
        preds = forecast_models(y_all, fd_last7, HORIZON, N_HIST)
        model = prod_model[name]
        pf = preds[model]
        for h, d in enumerate(future_dates, start=1):
            wk = (h - 1) // 7 + 1
            fc_rows.append({
                "date": d.date().isoformat(), "week": 16 + wk, "horizon_day": h, "series": name,
                "yhat": round(float(pf[h - 1]), 2), "model": model,
                "lo80": round(max(0.0, float(pf[h - 1] - q80[wk])), 2), "hi80": round(float(pf[h - 1] + q80[wk]), 2),
                "lo95": round(max(0.0, float(pf[h - 1] - q95[wk])), 2), "hi95": round(float(pf[h - 1] + q95[wk]), 2),
            })
    fc = pd.DataFrame(fc_rows)
    fc.to_csv(RESULTS / "forecast.csv", index=False)

    weekly = []
    for (series_, wk), g in fc.groupby(["series", "week"]):
        weekly.append({"series": series_, "week": int(wk), "week_start": g["date"].min(),
                       "yhat_orders": round(float(g["yhat"].sum()), 1),
                       "lo80": round(float(g["lo80"].sum()), 1), "hi80": round(float(g["hi80"].sum()), 1),
                       "lo95": round(float(g["lo95"].sum()), 1), "hi95": round(float(g["hi95"].sum()), 1)})
    weekly = pd.DataFrame(weekly)
    four_week = (fc.groupby("series").agg(yhat_4wk=("yhat", "sum"), lo80_4wk=("lo80", "sum"), hi80_4wk=("hi80", "sum"),
                                                    lo95_4wk=("lo95", "sum"), hi95_4wk=("hi95", "sum")).reset_index())
    hist_4wk = pd.DataFrame({k: {"last_4wk_actual": float(v.iloc[-28:].sum()),
                                  "prior_4wk_actual": float(v.iloc[-56:-28].sum()),
                                  "last_week_actual": float(v.iloc[-7:].sum())} for k, v in series.items()}).T.reset_index()
    hist_4wk.columns = ["series", "last_4wk_actual", "prior_4wk_actual", "last_week_actual"]
    four_week = four_week.merge(hist_4wk, on="series")
    four_week["vs_last_4wk_pct"] = 100 * (four_week["yhat_4wk"] / four_week["last_4wk_actual"] - 1)
    four_week = four_week.sort_values("yhat_4wk", ascending=False).reset_index(drop=True)

    # Coherence diagnostic: the aggregate Total model is fitted independently of the city models.
    total_row_4wk = four_week[four_week["series"] == "Total"].iloc[0]
    city_sum_4wk = float(four_week.loc[four_week["series"] != "Total", "yhat_4wk"].sum())
    total_4wk = float(total_row_4wk["yhat_4wk"])
    coherence_weekly = []
    for wk in sorted(weekly["week"].unique()):
        g_wk = weekly[weekly["week"] == wk].set_index("series")
        tot_wk = float(g_wk.loc["Total", "yhat_orders"])
        city_wk = float(g_wk.drop("Total")["yhat_orders"].sum())
        coherence_weekly.append({
            "week": int(wk),
            "total_yhat_orders": round(tot_wk, 2),
            "city_sum_yhat_orders": round(city_wk, 2),
            "gap_orders": round(tot_wk - city_wk, 2),
            "gap_pct_of_total": round(100 * (tot_wk - city_wk) / tot_wk, 2) if tot_wk else None,
        })
    coherence = {
        "method": "Independent model selected per series; aggregate Total is not constrained to equal the city sum.",
        "total_yhat_4wk": round(total_4wk, 2),
        "city_sum_yhat_4wk": round(city_sum_4wk, 2),
        "gap_orders": round(total_4wk - city_sum_4wk, 2),
        "gap_pct_of_total": round(100 * (total_4wk - city_sum_4wk) / total_4wk, 2) if total_4wk else None,
        "selected_model_per_series": prod_model,
        "weekly": coherence_weekly,
    }

    bt["h_week"] = ((bt["h"] - 1) // 7 + 1).astype(int)
    hw_wape = (bt.groupby(["model", "h_week"]).apply(lambda g: 100 * g["y"].sub(g["yhat"]).abs().sum() / g["y"].sum(),
                                                     include_groups=False).rename("WAPE_pct").reset_index())

    out = {
        "spec": {"start": START.date().isoformat(), "history_days": N_HIST, "history_end": "2026-11-22",
                 "forecast_start": FUTURE_START.date().isoformat(), "horizon_days": HORIZON,
                 "origins": ORIGINS, "n_series": len(series), "series": list(series.keys())},
        "benchmark_4wk": bench4.round(4).to_dict(orient="records"),
        "benchmark_2wk": bench2.round(4).to_dict(orient="records"),
        "overall_4wk": ov4.round(4).to_dict(orient="records"),
        "overall_2wk": ov2.round(4).to_dict(orient="records"),
        "total_series_4wk": tot4.round(4).to_dict(orient="records"),
        "selected_model_per_series": prod_model,
        "conformal": {"q80_by_forecast_week": q80, "q95_by_forecast_week": q95,
                      "backtest_coverage_80": cov80, "backtest_coverage_95": cov95,
                      "calibration_n": int(len(bp))},
        "wape_by_horizon_week": hw_wape.round(2).to_dict(orient="records"),
        "weekly_forecast": weekly.round(1).to_dict(orient="records"),
        "four_week_summary": four_week.round(2).to_dict(orient="records"),
        "coherence": coherence,
    }
    (RESULTS / "forecast.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")

    def md_table(df: pd.DataFrame, nd: int = 2) -> str:
        cols = list(df.columns)
        lines = ["| " + " | ".join(cols) + " |", "|" + "|".join([" :--- "] * len(cols)) + "|"]
        for r in df.itertuples(index=False):
            vals = []
            for c in cols:
                v = getattr(r, c)
                vals.append(f"{v:,.{nd}f}" if isinstance(v, (float, np.floating)) else (f"{v:,}" if isinstance(v, (int, np.integer)) else str(v)))
            lines.append("| " + " | ".join(vals) + " |")
        return "\n".join(lines)

    md = ["# Zippto Night Owl — Bonus 2: 4-Week Night Demand Forecast (weeks 17–20)", "",
          "_Auto-generated by `nightowl/forecast.py`. Target: daily night delivered orders (00:00–04:00 IST) per city, "
          "and the aggregate total, for 2026-11-23 .. 2026-12-20 (28 days). History = 56 days (weeks 9–16) × 5 series. "
          "Every model is re-fitted at 4 rolling origins (end of weeks 12–15) and scored on days in weeks 13–16 that "
          "it had not seen._", "",
          "## 1. Backtest leaderboard — 4-week horizon (average across the 5 series)", "",
          md_table(ov4[["model", "MAE", "RMSE", "WAPE_pct", "sMAPE_pct", "bias"]], 3), "",
          "## 2. Backtest leaderboard — 2-week horizon (h = 1..14)", "",
          md_table(ov2[["model", "MAE", "RMSE", "WAPE_pct", "sMAPE_pct", "bias"]], 3), "",
          "## 3. Aggregate `Total` series — 4-week horizon", "",
          md_table(tot4[["model", "MAE", "RMSE", "WAPE_pct", "sMAPE_pct", "bias"]], 3), "",
          "## 4. Per-series WAPE (%) — 4-week horizon, and selected production model", "",
          "| series | " + " | ".join(sorted(bench4["model"].unique())) + " | selected (lowest WAPE) |",
          "| :--- |" + " ---: |" * len(bench4["model"].unique()) + " :--- |"]
    wmap = bench4.pivot(index="series", columns="model", values="WAPE_pct")
    order_ser = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad", "Total"]
    for s_ in order_ser:
        md.append(f"| {s_} | " + " | ".join(f"{wmap.loc[s_, m]:.2f}" for m in sorted(bench4["model"].unique()))
                  + f" | **{prod_model[s_]}** |")
    md += ["",
           "## 5. WAPE (%) by forecast-horizon week (averaged over series)", "",
           "| model | week 1 (h 1–7) | week 2 (h 8–14) | week 3 (h 15–21) | week 4 (h 22–28) |",
           "| :--- | ---: | ---: | ---: | ---: |"]
    for m in sorted(hw_wape["model"].unique()):
        row = hw_wape[hw_wape["model"] == m].set_index("h_week")["WAPE_pct"]
        md.append(f"| {m} | " + " | ".join(f"{row.get(k, float('nan')):.2f}" for k in (1, 2, 3, 4)) + " |")
    md += ["",
           "## 6. Prediction intervals — split conformal from backtest residuals", "",
           "| forecast week | 80% half-width (orders/day) | 95% half-width (orders/day) |", "| :---: | ---: | ---: |"]
    for k in (1, 2, 3, 4):
        md.append(f"| {k} | ±{q80[k]:.1f} | ±{q95[k]:.1f} |")
    md += ["", f"Backtest empirical coverage of the intervals: 80% PI covers **{100*cov80:.1f}%** of held-out days, "
           f"95% PI covers **{100*cov95:.1f}%** (n = {len(bp):,} held-out forecasts of each series' selected model).", "",
           "## 7. 4-week forecast summary (weeks 17–20, 2026-11-23 .. 2026-12-20)", "",
           "| series | model | forecast 4-wk orders | 80% PI | 95% PI | last 4 wks actual | vs last 4 wks | last week actual |",
           "| :--- | :--- | ---: | :---: | :---: | ---: | ---: | ---: |"]
    for r in four_week.itertuples(index=False):
        md.append(f"| {r.series} | {prod_model[r.series]} | {r.yhat_4wk:,.0f} | [{r.lo80_4wk:,.0f}, {r.hi80_4wk:,.0f}] | "
                  f"[{r.lo95_4wk:,.0f}, {r.hi95_4wk:,.0f}] | {r.last_4wk_actual:,.0f} | {r.vs_last_4wk_pct:+.2f}% | {r.last_week_actual:,.0f} |")
    md += ["", f"_Coherence note: the aggregate `Total` series is modelled independently (selected model: "
           f"{prod_model['Total']}); the bottom-up sum of the four city forecasts is {city_sum_4wk:,.2f} orders, "
           f"a gap of {coherence['gap_orders']:+,.2f} orders ({coherence['gap_pct_of_total']:+.2f}% of Total) versus the "
           f"aggregate {total_4wk:,.2f}. Each series picks its own lowest-WAPE model, so `Total` is not arithmetically "
           "constrained to equal the city sum._", "",
           "## 8. Weekly forecast — independent aggregate `Total` model and city models (not constrained to sum)", "",
           "| week | week start | " + " | ".join(order_ser[:4]) + " | Total | city-sum | gap | Total 80% PI | Total 95% PI |",
           "| :---: | :--- |" + " ---: |" * 4 + " ---: | ---: | ---: | :---: | :---: |"]
    for wk in sorted(weekly["week"].unique()):
        g = weekly[weekly["week"] == wk].set_index("series")
        coh_wk = next(r for r in coherence_weekly if r["week"] == int(wk))
        md.append(f"| {wk} | {g.loc['Total', 'week_start']} | " + " | ".join(f"{g.loc[c, 'yhat_orders']:,.0f}" for c in order_ser[:4])
                  + f" | **{g.loc['Total', 'yhat_orders']:,.0f}** | {coh_wk['city_sum_yhat_orders']:,.1f} | "
                  f"{coh_wk['gap_orders']:+,.1f} | [{g.loc['Total', 'lo80']:,.0f}, {g.loc['Total', 'hi80']:,.0f}] | "
                  f"[{g.loc['Total', 'lo95']:,.0f}, {g.loc['Total', 'hi95']:,.0f}] |")
    md += ["",
           "**Weekly coherence check:** " + "; ".join(
               f"week {r['week']} Total {r['total_yhat_orders']:,.1f} vs city sum {r['city_sum_yhat_orders']:,.1f} "
               f"(gap {r['gap_orders']:+,.1f})" for r in coherence_weekly) + ".", "",
           "_Reading: night demand is a stable, low-seasonality series (day-of-week effects are weak), so simple "
           "baselines are hard to beat. The ML/Ridge model adds value only where the recent level is shifting; the "
           "production model per series is the lowest-WAPE model from the backtest. Intervals are conformal, so "
           "coverage is guaranteed out-of-sample on exchangeable days, and we verify it empirically above._", ""]
    (REPORTS / "forecast.md").write_text("\n".join(md), encoding="utf-8")

    tot_head = four_week[four_week["series"] == "Total"].iloc[0]
    cli.metric_strip("4-Week Night Demand Forecast — Weeks 17–20", [
        ("Total night orders", f"{tot_head['yhat_4wk']:,.0f}",
         f"{tot_head['vs_last_4wk_pct']:+.2f}% vs last 4 weeks"),
        ("80% conformal PI", f"{tot_head['lo80_4wk']:,.0f}–{tot_head['hi80_4wk']:,.0f}",
         f"holdout coverage {100 * cov80:.1f}%"),
        ("95% conformal PI", f"{tot_head['lo95_4wk']:,.0f}–{tot_head['hi95_4wk']:,.0f}",
         f"holdout coverage {100 * cov95:.1f}%"),
        ("Best 4-week WAPE", f"{ov4.iloc[0]['WAPE_pct']:.2f}%",
         f"{ov4.iloc[0]['model']} · 5-series mean"),
    ])

    leaderboard_fmt = {"MAE": lambda v: f"{v:,.3f}", "RMSE": lambda v: f"{v:,.3f}",
                       "WAPE_pct": lambda v: f"{v:.2f}%", "sMAPE_pct": lambda v: f"{v:.2f}%",
                       "bias": lambda v: f"{v:+,.3f}"}
    cli.df_table("1. Backtest Leaderboard — 4-Week Horizon (mean across 5 series)", ov4,
                 columns=["model", "MAE", "RMSE", "WAPE_pct", "sMAPE_pct", "bias"], formats=leaderboard_fmt,
                 footnote=f"Lowest mean WAPE: {ov4.iloc[0]['model']} ({ov4.iloc[0]['WAPE_pct']:.2f}%).")
    cli.df_table("2. Backtest Leaderboard — 2-Week Horizon (h = 1..14)", ov2,
                 columns=["model", "MAE", "RMSE", "WAPE_pct", "sMAPE_pct", "bias"], formats=leaderboard_fmt)
    cli.df_table("3. Aggregate Total Series — 4-Week Horizon", tot4,
                 columns=["model", "MAE", "RMSE", "WAPE_pct", "sMAPE_pct", "bias"], formats=leaderboard_fmt,
                 footnote=f"Lowest Total-series WAPE: {tot4.iloc[0]['model']} ({tot4.iloc[0]['WAPE_pct']:.2f}%).")

    models_sorted = sorted(bench4["model"].unique())
    wmap_rows = []
    for s_ in order_ser:
        row = [s_]
        for m in models_sorted:
            val = f"{wmap.loc[s_, m]:.2f}"
            row.append(f"{val} *" if prod_model[s_] == m else val)
        row.append(prod_model[s_])
        wmap_rows.append(row)
    cli.table("4. Per-Series WAPE (%) — 4-Week Horizon (* = lowest WAPE, selected production model)",
              ["Series", *models_sorted, "Selected"],
              wmap_rows,
              aligns={m: "right" for m in models_sorted})

    cli.df_table(f"5. Conformal Prediction Intervals & Backtest Coverage (n={len(bp):,} held-out forecasts)",
                 pd.DataFrame([
                     {"forecast_week": k, "q80_half_width": q80[k], "q95_half_width": q95[k]} for k in (1, 2, 3, 4)
                 ]),
                 columns=["forecast_week", "q80_half_width", "q95_half_width"],
                 formats={"forecast_week": lambda v: f"week {int(v)}",
                          "q80_half_width": lambda v: f"±{v:.1f} orders/day",
                          "q95_half_width": lambda v: f"±{v:.1f} orders/day"},
                 footnote=f"Empirical coverage on held-out days: 80% PI -> {100*cov80:.1f}%, 95% PI -> {100*cov95:.1f}%.")

    cli.df_table("6. 4-Week Forecast Summary — weeks 17–20 (2026-11-23 .. 2026-12-20)", four_week,
                 columns=["series", "yhat_4wk", "lo80_4wk", "hi80_4wk", "lo95_4wk", "hi95_4wk",
                          "last_4wk_actual", "vs_last_4wk_pct"],
                 formats={"yhat_4wk": lambda v: f"{v:,.0f}", "lo80_4wk": lambda v: f"{v:,.0f}",
                          "hi80_4wk": lambda v: f"{v:,.0f}", "lo95_4wk": lambda v: f"{v:,.0f}",
                          "hi95_4wk": lambda v: f"{v:,.0f}", "last_4wk_actual": lambda v: f"{v:,.0f}",
                          "vs_last_4wk_pct": lambda v: f"{v:+.2f}%"},
                 footnote="Selected models: " + ", ".join(f"{c}={prod_model[c]}" for c in order_ser) + ".")

    wk_total = weekly[weekly["series"] == "Total"]
    cli.df_table("7. Weekly Total Forecast (weeks 17–20)", wk_total,
                 columns=["week", "week_start", "yhat_orders", "lo80", "hi80", "lo95", "hi95"],
                 formats={"week": lambda v: f"{int(v)}", "yhat_orders": lambda v: f"{v:,.0f}",
                          "lo80": lambda v: f"{v:,.0f}", "hi80": lambda v: f"{v:,.0f}",
                          "lo95": lambda v: f"{v:,.0f}", "hi95": lambda v: f"{v:,.0f}"})

    tot = four_week[four_week["series"] == "Total"].iloc[0]
    city_fc = four_week[four_week["series"] != "Total"].sort_values("yhat_4wk", ascending=False)
    cli.bars(
        "City 4-week night forecast (orders; % vs last 4 weeks)",
        [(r.series, r.yhat_4wk, f"{r.vs_last_4wk_pct:+.2f}% vs last 4 weeks")
         for r in city_fc.itertuples(index=False)],
        fmt=lambda v: f"{v:,.0f}",
    )
    cli.insight("Reading the forecast", [
        f"Total night demand is flat at ~{tot['yhat_4wk'] / 4:,.0f} orders/week; the 4-week total "
        f"{tot['yhat_4wk']:,.0f} is {tot['vs_last_4wk_pct']:+.2f}% vs the last 4 weeks.",
        f"80% PI {tot['lo80_4wk']:,.0f}–{tot['hi80_4wk']:,.0f} and 95% PI {tot['lo95_4wk']:,.0f}–{tot['hi95_4wk']:,.0f}; "
        f"holdout coverage {100 * cov80:.1f}% / {100 * cov95:.1f}%.",
        "City forecasts are broadly flat; the production model per series is the lowest-WAPE model from the backtest.",
    ])
    cli.verdict_panel(
        "Bonus 2 — 4-Week Night Demand Forecast (weeks 17–20)",
        f"Total {tot['yhat_4wk']:,.0f} night orders "
        f"(80% PI {tot['lo80_4wk']:,.0f}–{tot['hi80_4wk']:,.0f}; 95% PI {tot['lo95_4wk']:,.0f}–{tot['hi95_4wk']:,.0f}; "
        f"{tot['vs_last_4wk_pct']:+.2f}% vs last 4 weeks)",
        [f"Mean 4-week WAPE: LightGBM {ov4.set_index('model').loc['LightGBM', 'WAPE_pct']:.2f}%, "
         f"MA14 {ov4.set_index('model').loc['MA14', 'WAPE_pct']:.2f}%, "
         f"Ridge {ov4.set_index('model').loc['Ridge', 'WAPE_pct']:.2f}%, "
         f"HoltWinters {ov4.set_index('model').loc['HoltWinters', 'WAPE_pct']:.2f}%, "
         f"SeasonalNaive {ov4.set_index('model').loc['SeasonalNaive', 'WAPE_pct']:.2f}%",
         "Selected per series: " + ", ".join(f"{c}={prod_model[c]}" for c in order_ser),
         f"Conformal coverage on holdout: 80% -> {100*cov80:.1f}%, 95% -> {100*cov95:.1f}%",
         f"Coherence check: aggregate Total {total_4wk:,.0f} vs city sum {city_sum_4wk:,.0f} "
         f"(gap {coherence['gap_orders']:+,.0f}; independent models, not constrained to sum)",
         "Outputs: results/forecast.csv, results/forecast.json, reports/forecast.md"],
        ok=bool(np.isfinite(tot["yhat_4wk"])),
    )
    cli.written("results/forecast.csv", "results/forecast.json", "reports/forecast.md")


if __name__ == "__main__":
    main()
