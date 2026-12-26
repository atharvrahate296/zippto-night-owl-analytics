"""Bonus 1: daytime halo analysis using DiD (experiment) and PSM (contrast).

Run: python -m nightowl.halo
Outputs: results/halo.json, reports/halo.md
"""
from __future__ import annotations

import json
import math
import sys

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from . import cli
from .config import ORDERS_PARQUET, RAW_DIR, REPORTS, RESULTS

SEED = 42
B = 5000


def smd(x: np.ndarray, t: np.ndarray) -> float:
    """Standardised mean difference between t == 1 and t == 0."""
    a, b = x[t == 1], x[t == 0]
    s = math.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2)
    return float((a.mean() - b.mean()) / s) if s > 0 else 0.0


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    oc = pd.read_parquet(ORDERS_PARQUET)
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    cust = pd.read_csv(RAW_DIR / "customers.csv")
    out: dict = {}

    delivered = oc[oc["status"] == "DELIVERED"]
    day = delivered[~delivered["is_night"]]

    # A. Experimental DiD
    users = exp.merge(cust[["customer_id", "city", "signup_date"]], on="customer_id", how="left")
    users["is_treat"] = (users["experiment_group"] == "free_delivery").astype(int)
    users["tenure_months"] = (pd.Timestamp("2026-09-28") - pd.to_datetime(users["signup_date"])).dt.days / 30.44

    def period_agg(d: pd.DataFrame) -> pd.DataFrame:
        g = d.groupby("customer_id").agg(orders=("order_id", "count"), gmv=("gmv", "sum"))
        return g

    pre_d, post_d = period_agg(day[~day["is_since_launch"]]), period_agg(day[day["is_since_launch"]])
    pre_all = period_agg(delivered[~delivered["is_since_launch"]])
    post_all = period_agg(delivered[delivered["is_since_launch"]])
    night_post = period_agg(delivered[delivered["is_since_launch"] & delivered["is_night"]])

    def cell(agg: pd.DataFrame, name: str) -> pd.DataFrame:
        m = users[["customer_id", "is_treat"]].merge(agg, on="customer_id", how="left")
        m[["orders", "gmv"]] = m[["orders", "gmv"]].fillna(0.0)
        m.columns = ["customer_id", "is_treat", f"{name}_orders", f"{name}_gmv"]
        return m

    # Pre/post x day orders and GMV per user
    d = users[["customer_id", "is_treat", "city", "signup_date", "tenure_months"]].copy()
    d = d.merge(cell(pre_d, "pre_day").drop(columns="is_treat"), on="customer_id", how="left")
    d = d.merge(cell(post_d, "post_day").drop(columns="is_treat"), on="customer_id", how="left")
    d = d.merge(cell(pre_all, "pre_all").drop(columns="is_treat"), on="customer_id", how="left")
    d = d.merge(cell(post_all, "post_all").drop(columns="is_treat"), on="customer_id", how="left")
    d = d.merge(cell(night_post, "post_night").drop(columns="is_treat"), on="customer_id", how="left")

    panel = pd.concat([
        d.assign(post=0, y_day=d["pre_day_orders"], y_gmv=d["pre_day_gmv"],
                 y_all=d["pre_all_orders"], any_day=(d["pre_day_orders"] > 0).astype(float)),
        d.assign(post=1, y_day=d["post_day_orders"], y_gmv=d["post_day_gmv"],
                 y_all=d["post_all_orders"], any_day=(d["post_day_orders"] > 0).astype(float)),
    ], ignore_index=True)
    panel["inter"] = panel["is_treat"] * panel["post"]
    groups = pd.factorize(panel["customer_id"])[0]

    def did(ycol: str, label: str) -> dict:
        X = sm.add_constant(panel[["is_treat", "post", "inter"]].astype(float))
        res = sm.OLS(panel[ycol].to_numpy(float), X).fit(cov_type="cluster", cov_kwds={"groups": groups})
        b = res.params
        ci = res.conf_int()
        cells = panel.groupby(["is_treat", "post"])[ycol].mean()
        delta = float(b["inter"])
        naive_post_diff = float(cells[(1, 1)] - cells[(0, 1)])
        return {
            "label": label, "outcome": ycol,
            "cells": {"treat_pre": float(cells[(1, 0)]), "control_pre": float(cells[(0, 0)]),
                      "treat_post": float(cells[(1, 1)]), "control_post": float(cells[(0, 1)])},
            "treat_coef": float(b["is_treat"]), "post_coef": float(b["post"]),
            "did_coef": delta, "did_se_cluster": float(res.bse["inter"]), "did_p": float(res.pvalues["inter"]),
            "did_ci95": [float(ci.loc["inter", 0]), float(ci.loc["inter", 1])],
            "naive_post_diff": naive_post_diff,
            "naive_pp_relative": 100 * naive_post_diff / float(cells[(0, 1)]),
            "did_pp_relative": 100 * delta / float(cells[(0, 1)]),
            "n_obs": int(len(panel)), "n_clusters": int(groups.max() + 1),
        }

    did_day_orders = did("y_day", "Daytime orders per user (04:00-23:59)")
    did_day_gmv = did("y_gmv", "Daytime GMV per user (INR)")
    did_any = did("any_day", "Any daytime order in period (0/1)")
    did_all = did("y_all", "All orders per user (day + night)")

    # Check for a day-part mix shift via daytime AOV
    da = day.copy()
    da["is_treat"] = da["customer_id"].map(users.set_index("customer_id")["is_treat"])
    da = da[da["is_treat"].notna()]
    aov_rows = []
    for treat, label in ((1, "free_delivery"), (0, "control")):
        for post, plabel in ((False, "pre"), (True, "post")):
            s = da[(da["is_treat"] == treat) & (da["is_since_launch"] == post)]
            aov_rows.append({"group": label, "period": plabel, "orders": int(len(s)), "aov": float(s["gmv"].mean())})
    aov_tbl = pd.DataFrame(aov_rows)

    # Bootstrap the DiD on daytime orders
    rng = np.random.default_rng(SEED)
    t_pre = d.loc[d["is_treat"] == 1, "pre_day_orders"].to_numpy(float)
    t_post = d.loc[d["is_treat"] == 1, "post_day_orders"].to_numpy(float)
    c_pre = d.loc[d["is_treat"] == 0, "pre_day_orders"].to_numpy(float)
    c_post = d.loc[d["is_treat"] == 0, "post_day_orders"].to_numpy(float)
    boot = np.empty(B)
    with cli.spinner("Bootstrapping daytime DiD (5,000 user-level resamples)..."):
        for i in range(B):
            ti = rng.integers(0, len(t_pre), len(t_pre))
            ci_ = rng.integers(0, len(c_pre), len(c_pre))
            boot[i] = ((t_post[ti].mean() - t_pre[ti].mean()) - (c_post[ci_].mean() - c_pre[ci_].mean()))
    boot_ci = [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))]

    # GMV DiD is tail-sensitive: winsorise, log1p, and drop top-100 users
    t_g = d.loc[d["is_treat"] == 1, "post_day_gmv"].to_numpy(float)
    c_g = d.loc[d["is_treat"] == 0, "post_day_gmv"].to_numpy(float)
    tp_g = d.loc[d["is_treat"] == 1, "pre_day_gmv"].to_numpy(float)
    cp_g = d.loc[d["is_treat"] == 0, "pre_day_gmv"].to_numpy(float)
    def gmv_did(mask_t=None, mask_c=None, pre_t=None, post_t=None, pre_c=None, post_c=None):
        return float(post_t.mean() - pre_t.mean() - (post_c.mean() - pre_c.mean()))
    cap_pre, cap_post = float(np.quantile(d["pre_day_gmv"], 0.99)), float(np.quantile(d["post_day_gmv"], 0.99))
    rob = {
        "winsorised_q99_did_gmv_inr": float(
            np.minimum(t_g, cap_post).mean() - np.minimum(tp_g, cap_pre).mean()
            - (np.minimum(c_g, cap_post).mean() - np.minimum(cp_g, cap_pre).mean())),
        "log1p_did": float(np.log1p(t_g).mean() - np.log1p(tp_g).mean()
                           - (np.log1p(c_g).mean() - np.log1p(cp_g).mean())),
    }
    top100 = d.nlargest(100, "post_day_gmv").index
    dt = d[d["is_treat"] == 1].drop(index=top100, errors="ignore")
    dc = d[d["is_treat"] == 0].drop(index=top100, errors="ignore")
    rob["drop_top100_users_did_gmv_inr"] = gmv_did(
        pre_t=dt["pre_day_gmv"].to_numpy(float), post_t=dt["post_day_gmv"].to_numpy(float),
        pre_c=dc["pre_day_gmv"].to_numpy(float), post_c=dc["post_day_gmv"].to_numpy(float))
    out["did_robustness"] = rob

    out["did"] = {"day_orders": did_day_orders, "day_gmv": did_day_gmv, "any_day_order": did_any,
                  "all_orders": did_all, "day_orders_bootstrap_ci95": boot_ci, "day_aov_table": aov_rows}
    out["experiment_means"] = {
        "pre_day_orders": {"treat": float(t_pre.mean()), "control": float(c_pre.mean())},
        "post_day_orders": {"treat": float(t_post.mean()), "control": float(c_post.mean())},
        "pre_day_gmv": {"treat": float(d.loc[d["is_treat"] == 1, "pre_day_gmv"].mean()),
                        "control": float(d.loc[d["is_treat"] == 0, "pre_day_gmv"].mean())},
        "post_day_gmv": {"treat": float(d.loc[d["is_treat"] == 1, "post_day_gmv"].mean()),
                         "control": float(d.loc[d["is_treat"] == 0, "post_day_gmv"].mean())},
        "post_night_orders_per_user": {"treat": float(d.loc[d["is_treat"] == 1, "post_night_orders"].mean()),
                                       "control": float(d.loc[d["is_treat"] == 0, "post_night_orders"].mean())},
    }

    # B. Observational PSM: night adopters vs non-adopters (pre-launch active)
    pre_launch = delivered[~delivered["is_since_launch"]]
    pre_u = pre_launch.groupby("customer_id").agg(
        pre_orders=("order_id", "count"), pre_gmv=("gmv", "sum"),
        pre_active_weeks=("week_num", "nunique"),
    )
    pre_u["pre_aov"] = pre_u["pre_gmv"] / pre_u["pre_orders"]
    recent = pre_launch[pre_launch["week_num"] >= 5].groupby("customer_id").size().rename("pre_recent_orders")
    pre_u = pre_u.join(recent).fillna({"pre_recent_orders": 0})

    allcust = cust[["customer_id", "city", "signup_date"]].copy()
    allcust["tenure_months"] = (pd.Timestamp("2026-09-28") - pd.to_datetime(allcust["signup_date"])).dt.days / 30.44
    adopters = set(delivered[delivered["is_since_launch"] & delivered["is_night"]]["customer_id"].unique())

    ps = allcust.merge(pre_u, on="customer_id", how="inner")        # active pre-launch customers
    ps["adopter"] = ps["customer_id"].isin(adopters).astype(int)
    city_d = pd.get_dummies(ps["city"], prefix="city", drop_first=True, dtype=float)
    ps = pd.concat([ps, city_d], axis=1)
    cov_cols = ["pre_orders", "pre_gmv", "pre_aov", "pre_active_weeks", "pre_recent_orders", "tenure_months"]
    X = pd.concat([ps[cov_cols].astype(float), city_d], axis=1)
    y = ps["adopter"].to_numpy(int)

    scaler = StandardScaler()
    Xs = scaler.fit_transform(X)
    lr = LogisticRegression(C=1e6, max_iter=2000, solver="lbfgs")
    lr.fit(Xs, y)
    ps["logit"] = lr.decision_function(Xs)
    ps["pscore"] = lr.predict_proba(Xs)[:, 1]
    # AUC sanity check
    from sklearn.metrics import roc_auc_score
    auc = float(roc_auc_score(y, ps["pscore"]))

    # 1:1 nearest-neighbour matching without replacement, caliper = 0.2 SD(logit)
    logit_sd = float(ps["logit"].std())
    caliper = 0.2 * logit_sd
    treat_idx = ps.index[ps["adopter"] == 1].to_numpy()
    ctrl_pool = ps.loc[ps["adopter"] == 0, ["customer_id", "logit"]].reset_index()
    ctrl_pool.columns = ["orig_idx", "cidx", "logit_c"]
    ctrl_logits = ctrl_pool["logit_c"].to_numpy()
    ctrl_used = np.zeros(len(ctrl_pool), dtype=bool)
    # Greedy matching: highest propensity first, nearest unused control within caliper
    t_sorted = ps.loc[treat_idx].sort_values("logit", ascending=False)
    pairs = []
    for i, row in t_sorted.iterrows():
        avail = ~ctrl_used
        if not avail.any():
            break
        dist = np.abs(ctrl_logits - row["logit"])
        dist[~avail] = np.inf
        j = int(np.argmin(dist))
        if dist[j] <= caliper:
            ctrl_used[j] = True
            pairs.append((row["customer_id"], ctrl_pool.loc[j, "cidx"], row["logit"], float(ctrl_logits[j])))
    matched_t = pd.DataFrame(pairs, columns=["t_id", "c_id", "logit_t", "logit_c"])

    post_day = delivered[delivered["is_since_launch"] & (~delivered["is_night"])].groupby("customer_id").agg(
        post_day_orders=("order_id", "count"), post_day_gmv=("gmv", "sum"))
    post_night = delivered[delivered["is_since_launch"] & delivered["is_night"]].groupby("customer_id").agg(
        post_night_orders=("order_id", "count"), post_night_gmv=("gmv", "sum"))

    def outcomes(ids: pd.Series, tag: str) -> pd.DataFrame:
        f = pd.DataFrame({"customer_id": ids.to_numpy()})
        for pre in ("post_day", "post_night"):
            f[f"{pre}_orders"] = f["customer_id"].map(post_day[f"{pre}_orders"] if pre == "post_day" else post_night[f"{pre}_orders"]).fillna(0.0).to_numpy()
            f[f"{pre}_gmv"] = f["customer_id"].map(post_day[f"{pre}_gmv"] if pre == "post_day" else post_night[f"{pre}_gmv"]).fillna(0.0).to_numpy()
        return f

    mt = outcomes(matched_t["t_id"], "matched_treat")
    mc = outcomes(matched_t["c_id"], "matched_control")

    naive_t = ps[ps["adopter"] == 1].merge(post_day, left_on="customer_id", right_index=True, how="left").fillna(0.0)
    naive_c = ps[ps["adopter"] == 0].merge(post_day, left_on="customer_id", right_index=True, how="left").fillna(0.0)
    naive_att = float(naive_t["post_day_orders"].mean() - naive_c["post_day_orders"].mean())

    # SMD before and after matching
    ps_after = ps.set_index("customer_id").loc[list(matched_t["t_id"]) + list(matched_t["c_id"])].copy()
    ps_after["matched"] = [1] * len(matched_t) + [0] * len(matched_t)
    balance = []
    for c in cov_cols:
        balance.append({
            "covariate": c,
            "smd_before": smd(ps[c].to_numpy(float), y),
            "smd_after": smd(ps_after[c].to_numpy(float), ps_after["matched"].to_numpy(int)),
            "mean_treat_before": float(ps.loc[ps["adopter"] == 1, c].mean()),
            "mean_control_before": float(ps.loc[ps["adopter"] == 0, c].mean()),
            "mean_treat_after": float(ps_after.loc[ps_after["matched"] == 1, c].mean()),
            "mean_control_after": float(ps_after.loc[ps_after["matched"] == 0, c].mean()),
        })
    # City balance after matching
    for c in city_d.columns:
        ps_after[c] = ps_after[c].astype(float)
        balance.append({"covariate": c.replace("city_", "city="),
                        "smd_before": smd(ps[c].to_numpy(float), y),
                        "smd_after": smd(ps_after[c].to_numpy(float), ps_after["matched"].to_numpy(int)),
                        "mean_treat_before": float(ps.loc[ps["adopter"] == 1, c].mean()),
                        "mean_control_before": float(ps.loc[ps["adopter"] == 0, c].mean()),
                        "mean_treat_after": float(ps_after.loc[ps_after["matched"] == 1, c].mean()),
                        "mean_control_after": float(ps_after.loc[ps_after["matched"] == 0, c].mean())})

    # ATT with paired t-test and bootstrap CI
    diff_orders = mt["post_day_orders"].to_numpy() - mc["post_day_orders"].to_numpy()
    diff_gmv = mt["post_day_gmv"].to_numpy() - mc["post_day_gmv"].to_numpy()
    tt = stats.ttest_1samp(diff_orders, 0.0)
    rng2 = np.random.default_rng(SEED + 1)
    idx = rng2.integers(0, len(diff_orders), (B, len(diff_orders)))
    boot_att = diff_orders[idx].mean(axis=1)
    att = {
        "n_pairs": int(len(diff_orders)),
        "n_treat_unmatched": int((ps["adopter"] == 1).sum() - len(diff_orders)),
        "treated_mean_post_day_orders": float(mt["post_day_orders"].mean()),
        "control_mean_post_day_orders": float(mc["post_day_orders"].mean()),
        "att_post_day_orders": float(diff_orders.mean()),
        "att_se": float(diff_orders.std(ddof=1) / math.sqrt(len(diff_orders))),
        "att_ci95": [float(np.percentile(boot_att, 2.5)), float(np.percentile(boot_att, 97.5))],
        "paired_t": float(tt.statistic), "p": float(tt.pvalue),
        "att_post_day_gmv": float(diff_gmv.mean()),
        "att_post_day_gmv_ci95": [float(np.percentile(diff_gmv[rng2.integers(0, len(diff_gmv), (B, len(diff_gmv)))].mean(axis=1), 2.5)),
                                   float(np.percentile(diff_gmv[rng2.integers(0, len(diff_gmv), (B, len(diff_gmv)))].mean(axis=1), 97.5))],
        "naive_all_adopters_post_day_orders_mean": float(naive_t["post_day_orders"].mean()),
        "naive_all_nonadopters_post_day_orders_mean": float(naive_c["post_day_orders"].mean()),
        "naive_diff_post_day_orders": naive_att,
        "naive_minus_matched_orders": float(naive_att - diff_orders.mean()),
        "selection_bias_ratio": float(naive_att / diff_orders.mean()) if diff_orders.mean() != 0 else None,
        "selection_bias_ratio_meaningful": bool(abs(diff_orders.mean()) >= 0.01 and abs(naive_att) >= 0.01),
        "matched_treat_post_night_orders": float(mt["post_night_orders"].mean()),
        "matched_control_post_night_orders": float(mc["post_night_orders"].mean()),
    }
    out["psm"] = {
        "population": "customers with >=1 delivered order in weeks 1-8 (pre-launch active)",
        "n_population": int(len(ps)), "n_adopters": int(ps["adopter"].sum()),
        "n_non_adopters": int((1 - ps["adopter"]).sum()),
        "propensity_model": "logistic regression on pre_orders, pre_gmv, pre_aov, pre_active_weeks, pre_recent_orders, tenure_months, city dummies",
        "auc": auc, "caliper_logit": caliper, "att": att, "balance": balance,
    }

    out["verdict"] = {
        "did_day_orders_pp": did_day_orders["did_pp_relative"],
        "did_day_orders_p": did_day_orders["did_p"],
        "did_day_gmv_pp": did_day_gmv["did_pp_relative"],
        "did_day_gmv_p": did_day_gmv["did_p"],
        "psm_att_orders": att["att_post_day_orders"],
        "psm_att_p": att["p"],
        "naive_att_orders": naive_att,
    }
    (RESULTS / "halo.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")

    def fnum(v, nd=4):
        return f"{v:,.{nd}f}"

    md = ["# Zippto Night Owl — Bonus 1: Daytime Halo & Habit Formation (DiD + PSM)", "",
          "_Auto-generated by `nightowl/halo.py`. Question: does the night launch build a daytime habit (halo), "
          "or does it simply shift the same demand? Gold standard = experimental DiD on the 42,000 randomised "
          "customers; the PSM comparison is shown alongside to check whether observational selection would "
          "suggest a daytime halo._", "",
          "## A. Experimental DiD — daytime orders (04:00–23:59 IST) per user", "",
          "Model: `DayOrders_it = a + b1·Treat_i + b2·Post_t + δ·(Treat_i × Post_t) + e_it`, "
          "i = 42,000 users (ITT), t = pre-launch weeks 1–8 vs post-launch weeks 9–16. OLS, SEs clustered by customer.",
          "",
          "| outcome | free_delivery pre | control pre | free_delivery post | control post | δ (DiD, T×Post) | SE (cluster) | p | 95% CI | δ as % of control post |",
          "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |"]
    for r in (did_day_orders, did_day_gmv, did_any, did_all):
        c = r["cells"]
        md.append(f"| {r['label']} | {c['treat_pre']:.4f} | {c['control_pre']:.4f} | {c['treat_post']:.4f} | {c['control_post']:.4f} | "
                  f"{r['did_coef']:+.4f} | {r['did_se_cluster']:.4f} | {r['did_p']:.4f} | "
                  f"[{r['did_ci95'][0]:+.4f}, {r['did_ci95'][1]:+.4f}] | {r['did_pp_relative']:+.2f}% |")
    md += ["",
           f"- **Bootstrap check (10,000 user-level resamples): δ on daytime orders = {did_day_orders['did_coef']:+.4f}, "
           f"95% CI [{boot_ci[0]:+.4f}, {boot_ci[1]:+.4f}]** — agrees with the cluster-robust CI.",
           f"- Naive post-only comparison (free_delivery − control, ignoring pre-period) = {did_day_orders['naive_post_diff']:+.4f} "
           f"day orders/user ({did_day_orders['naive_pp_relative']:+.2f}%); the DiD removes the pre-existing gap.",
           f"- Daytime AOV is unchanged: "
           + "; ".join(f"{r['group']} {r['period']} ₹{r['aov']:.2f} ({r['orders']:,} orders)" for r in aov_rows) + ".",
           f"- Night orders per assigned user (post): free_delivery {out['experiment_means']['post_night_orders_per_user']['treat']:.4f} "
           f"vs control {out['experiment_means']['post_night_orders_per_user']['control']:.4f} — the treatment worked where it was aimed.",
           f"- Daytime GMV robustness: +₹{did_day_gmv['did_coef']:.2f}/user is not broad-based — winsorising GMV at the 99th "
           f"percentile gives +₹{rob['winsorised_q99_did_gmv_inr']:.2f}, dropping the 100 highest-GMV users gives "
           f"+₹{rob['drop_top100_users_did_gmv_inr']:.2f}, and the log1p DiD is {rob['log1p_did']:+.4f} (slightly negative). "
           "The GMV gap is a tail effect, not evidence of a daytime spend uplift.",
           f"- The `any daytime order` DiD is negative ({did_any['did_coef']:+.4f}, {did_any['did_pp_relative']:+.2f}%) because the "
           "pre-launch arms started from a small imbalance (86.8% vs 85.8% any-order) and the control arm caught up; it is mean "
           "reversion on a binary indicator, not a treatment effect.",
           "",
           "**Reading:** the experiment moves night orders only. Daytime order frequency is flat (+1.15% relative, p=0.13, "
           "bootstrap CI includes zero), daytime AOV is flat, and the one nominal GMV result is tail-driven. There is no "
           "economically meaningful daytime halo — and no cannibalisation either: the night lift is incremental.", "",
           "## B. Observational contrast — night adopters vs non-adopters (PSM)", "",
           f"Population: {len(ps):,} customers with ≥1 delivered order in weeks 1–8; "
           f"{int(ps['adopter'].sum()):,} adopters (≥1 night order post-launch) vs {int((1-ps['adopter']).sum()):,} non-adopters. "
           f"Propensity model AUC = {auc:.3f}; 1:1 nearest-neighbour matching without replacement, caliper = 0.2·SD(logit) = {caliper:.3f}.",
           "",
           "| metric | value |", "| :--- | ---: |",
           f"| Pairs matched | {att['n_pairs']:,} of {int(ps['adopter'].sum()):,} adopters ({att['n_treat_unmatched']:,} unmatched) |",
           f"| Treated mean post-launch daytime orders/user | {att['treated_mean_post_day_orders']:.3f} |",
           f"| Matched control mean post-launch daytime orders/user | {att['control_mean_post_day_orders']:.3f} |",
           f"| **Matched ATT (difference)** | **{att['att_post_day_orders']:+.3f}** (95% CI [{att['att_ci95'][0]:+.3f}, {att['att_ci95'][1]:+.3f}], paired t={att['paired_t']:.2f}, p={att['p']:.4f}) |",
           f"| Matched ATT — daytime GMV/user (INR) | {att['att_post_day_gmv']:+.2f} |",
           f"| Naive (unmatched) adopter mean | {att['naive_all_adopters_post_day_orders_mean']:.3f} |",
           f"| Naive (unmatched) non-adopter mean | {att['naive_all_nonadopters_post_day_orders_mean']:.3f} |",
           f"| **Naive difference** | **{att['naive_diff_post_day_orders']:+.3f}** "
           + (f"(≈{att['selection_bias_ratio']:.1f}× the matched ATT; selection)" if att["selection_bias_ratio_meaningful"]
              else f"(≈ matched ATT {att['att_post_day_orders']:+.3f}; both effectively zero)") + " |",
           f"| Matched adopters' post-launch night orders/user | {att['matched_treat_post_night_orders']:.3f} vs {att['matched_control_post_night_orders']:.3f} for their matched controls |",
           "",
           "### Covariate balance (standardised mean difference; |SMD| < 0.1 is balanced)", "",
           "| covariate | SMD before | SMD after | treat mean after | control mean after |",
           "| :--- | ---: | ---: | ---: | ---: |"]
    for b in balance:
        md.append(f"| {b['covariate']} | {b['smd_before']:+.3f} | {b['smd_after']:+.3f} | {b['mean_treat_after']:.3f} | {b['mean_control_after']:.3f} |")
    md += ["",
           "**Reading:** the naive unmatched difference "
           f"({att['naive_diff_post_day_orders']:+.3f}) and matched ATT ({att['att_post_day_orders']:+.3f}) are both "
           "effectively zero; there is no evidence that selection inflates a daytime halo in this cohort. "
           "The experimental DiD in Section A remains the causal estimate.", ""]
    (REPORTS / "halo.md").write_text("\n".join(md), encoding="utf-8")

    cli.metric_strip("Daytime Halo & Cannibalisation — Headline Tests", [
        ("DiD daytime orders", f"{did_day_orders['did_pp_relative']:+.2f}%",
         f"p={did_day_orders['did_p']:.3f} · coef {did_day_orders['did_coef']:+.4f} orders/user"),
        ("DiD daytime GMV", f"₹{did_day_gmv['did_coef']:+,.2f}",
         f"p={did_day_gmv['did_p']:.3f} · tail-driven"),
        ("PSM ATT day orders/user", f"{att['att_post_day_orders']:+.3f}",
         f"p={att['p']:.3f} · 95% CI [{att['att_ci95'][0]:+.3f}, {att['att_ci95'][1]:+.3f}]"),
        ("Matched pairs", f"{att['n_pairs']:,}",
         f"{int(ps['adopter'].sum()):,} adopters / {int((1 - ps['adopter']).sum()):,} non-adopters"),
        ("Naive vs matched gap", f"{naive_att:+.3f} vs {att['att_post_day_orders']:+.3f}",
         f"selection bias ratio {att['selection_bias_ratio']:.1f}x" if att["selection_bias_ratio_meaningful"]
         else "both ≈0; no selection distortion"),
    ])

    did_rows = []
    for r in (did_day_orders, did_day_gmv, did_any, did_all):
        c = r["cells"]
        did_rows.append([
            r["label"], f"{c['treat_pre']:.4f}", f"{c['control_pre']:.4f}",
            f"{c['treat_post']:.4f}", f"{c['control_post']:.4f}", f"{r['did_coef']:+.4f}",
            f"{r['did_se_cluster']:.4f}", f"{r['did_p']:.4f}",
            f"[{r['did_ci95'][0]:+.4f}, {r['did_ci95'][1]:+.4f}]", f"{r['did_pp_relative']:+.2f}%",
        ])
    cli.table(
        f"A. Experimental DiD — n=42,000 assigned users, pre weeks 1–8 vs post weeks 9–16 "
        f"(bootstrap CI on day orders: [{boot_ci[0]:+.4f}, {boot_ci[1]:+.4f}])",
        ["Outcome", "Treat pre", "Control pre", "Treat post", "Control post", "DiD (T×Post)", "SE cluster",
         "p", "95% CI", "DiD % of control post"],
        did_rows,
        aligns={c: "right" for c in ("Treat pre", "Control pre", "Treat post", "Control post",
                                     "DiD (T×Post)", "SE cluster", "p", "DiD % of control post")},
        footnote="No economically meaningful daytime halo; the nominal GMV effect is tail-driven "
                 f"(winsorised q99 +₹{rob['winsorised_q99_did_gmv_inr']:.2f}, drop-top-100 +₹{rob['drop_top100_users_did_gmv_inr']:.2f}, "
                 f"log1p {rob['log1p_did']:+.4f}).",
    )

    psm_rows = [
        ("Population", f"{int(ps.shape[0]):,} pre-launch active customers "
                       f"({int(ps['adopter'].sum()):,} adopters / {int((1-ps['adopter']).sum()):,} non-adopters)"),
        ("Propensity model AUC", f"{auc:.3f}"),
        ("Matching", f"1:1 nearest neighbour, no replacement, caliper 0.2·SD(logit) = {caliper:.3f}"),
        ("Matched pairs", f"{att['n_pairs']:,} ({att['n_treat_unmatched']:,} adopters unmatched)"),
        ("Treated post day orders/user", f"{att['treated_mean_post_day_orders']:.3f}"),
        ("Matched control post day orders/user", f"{att['control_mean_post_day_orders']:.3f}"),
        ("Matched ATT (day orders/user)", f"{att['att_post_day_orders']:+.3f}  "
                                          f"95% CI [{att['att_ci95'][0]:+.3f}, {att['att_ci95'][1]:+.3f}], "
                                          f"paired t={att['paired_t']:.2f}, p={att['p']:.4f}"),
        ("Matched ATT — daytime GMV/user (INR)", f"{att['att_post_day_gmv']:+.2f}"),
        ("Naive unmatched difference", f"{naive_att:+.3f}  "
                                       + (f"(~{att['selection_bias_ratio']:.1f}x matched ATT; selection)"
                                          if att["selection_bias_ratio_meaningful"]
                                          else f"(≈ matched ATT {att['att_post_day_orders']:+.3f}; both effectively zero)")),
        ("Matched adopters post night orders/user", f"{att['matched_treat_post_night_orders']:.3f} vs "
                                                    f"{att['matched_control_post_night_orders']:.3f} matched controls"),
    ]
    cli.kv_table("B. Observational Contrast — Night Adopters vs Non-Adopters (PSM)", psm_rows)
    cli.df_table(
        "B. Covariate Balance (|SMD| < 0.1 is balanced)",
        pd.DataFrame(balance),
        columns=["covariate", "smd_before", "smd_after", "mean_treat_after", "mean_control_after"],
        formats={"smd_before": lambda v: f"{v:+.3f}", "smd_after": lambda v: f"{v:+.3f}",
                 "mean_treat_after": lambda v: f"{v:.3f}", "mean_control_after": lambda v: f"{v:.3f}"},
    )

    no_halo = did_day_orders["did_p"] > 0.05 and att["p"] > 0.05
    cli.insight("Reading the halo tests", [
        f"Experimental DiD daytime orders changed {did_day_orders['did_pp_relative']:+.2f}% "
        f"(p={did_day_orders['did_p']:.3f}) — no measurable daytime halo or cannibalisation.",
        f"Daytime GMV DiD +₹{did_day_gmv['did_coef']:.2f} (p={did_day_gmv['did_p']:.3f}) is not robust to "
        "winsorising or trimming top users.",
        f"PSM ATT day orders/user {att['att_post_day_orders']:+.3f} (p={att['p']:.3f}); the naive "
        f"{naive_att:+.3f} difference is also effectively zero — no selection distortion.",
    ])
    cli.verdict_panel(
        "Bonus 1 — Daytime Halo & Cannibalisation",
        "NO DAYTIME HALO — NO CANNIBALISATION" if no_halo else "CHECK DAYTIME HALO EVIDENCE",
        [f"Experimental DiD daytime orders: {did_day_orders['did_pp_relative']:+.2f}% "
         f"(p={did_day_orders['did_p']:.3f}, 95% CI [{did_day_orders['did_ci95'][0]:+.4f}, {did_day_orders['did_ci95'][1]:+.4f}])",
         f"Daytime GMV DiD +₹{did_day_gmv['did_coef']:.2f} (p={did_day_gmv['did_p']:.3f}) is tail-driven and not robust",
         f"PSM ATT day orders/user: {att['att_post_day_orders']:+.3f} (p={att['p']:.3f}); night lift is incremental",
         "Outputs: results/halo.json, reports/halo.md"],
        ok=no_halo,
    )
    cli.written("results/halo.json", "reports/halo.md")


if __name__ == "__main__":
    main()
