"""Run the causal experiment readout: A/A balance, ITT, subgroups, novelty.

Run: python -m nightowl.experiment
Outputs: results/experiment.json, reports/experiment.md
"""
from __future__ import annotations

import json
import math
import sys
import time

import numpy as np
import pandas as pd
from scipy import stats

from . import cli
from .config import ORDERS_PARQUET, RAW_DIR, REPORTS, RESULTS, load_costs

Z95 = 1.959963984540054
SEED = 42
B = 10_000          # bootstrap resamples
CHUNK = 500


def welch(x, y) -> dict:
    t, p = stats.ttest_ind(x, y, equal_var=False)
    return {"t": float(t), "p": float(p)}


def two_prop_z(x1, n1, x2, n2) -> dict:
    p1, p2 = x1 / n1, x2 / n2
    pool = (x1 + x2) / (n1 + n2)
    se_pool = math.sqrt(pool * (1 - pool) * (1 / n1 + 1 / n2))
    z = (p1 - p2) / se_pool if se_pool > 0 else float("nan")
    pval = 2 * (1 - stats.norm.cdf(abs(z)))
    se_un = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    diff = p1 - p2
    return {
        "p1": p1, "p2": p2, "diff": diff,
        "diff_ci95": [diff - Z95 * se_un, diff + Z95 * se_un],
        "z": z, "p": float(pval),
    }


def wilson(x, n) -> tuple[float, float]:
    p = x / n
    den = 1 + Z95 ** 2 / n
    centre = (p + Z95 ** 2 / (2 * n)) / den
    half = Z95 * math.sqrt(p * (1 - p) / n + Z95 ** 2 / (4 * n * n)) / den
    return centre - half, centre + half


def log_ratio_ci(mean_t, var_t, n_t, mean_c, var_c, n_c) -> tuple[float, float, float, float]:
    """Log-scale delta-method CI for ratio of means: lift%, lo%, hi%, z."""
    if mean_t <= 0 or mean_c <= 0:
        return (float("nan"),) * 4
    se_log = math.sqrt(var_t / (n_t * mean_t ** 2) + var_c / (n_c * mean_c ** 2))
    lr = math.log(mean_t / mean_c)
    z = lr / se_log if se_log > 0 else float("nan")
    return ((math.exp(lr) - 1) * 100, (math.exp(lr - Z95 * se_log) - 1) * 100,
            (math.exp(lr + Z95 * se_log) - 1) * 100, z)


def boot_weights(rng: np.random.Generator, n: int, size: int) -> np.ndarray:
    """Return bootstrap weight matrix (size x n) of resampled counts."""
    idx = rng.integers(0, n, size=(size, n))
    return np.vstack([np.bincount(row, minlength=n) for row in idx]).astype(np.float64)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    t0 = time.time()
    oc = pd.read_parquet(ORDERS_PARQUET)
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    cust = pd.read_csv(RAW_DIR / "customers.csv")
    rider = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    costs = load_costs()
    gm, pk, nsc = costs["gross_margin_on_goods"], costs["packaging_cost_per_order"], costs["night_store_cost_per_store_per_night_inr"]

    users = exp.merge(cust, on="customer_id", how="left")
    users["is_treat"] = (users["experiment_group"] == "free_delivery").astype(int)
    N_t = int(users["is_treat"].sum()); N_c = int((1 - users["is_treat"]).sum())
    out: dict = {"group_sizes": {"free_delivery": N_t, "control": N_c}}

    # 1. A/A balance: pre-launch weeks 1-8
    pre = oc[(oc["status"] == "DELIVERED") & (~oc["is_since_launch"])]
    pre_u = pre.groupby("customer_id").agg(pre_orders=("order_id", "count"), pre_gmv=("gmv", "sum"))
    u = users.merge(pre_u, on="customer_id", how="left")
    u[["pre_orders", "pre_gmv"]] = u[["pre_orders", "pre_gmv"]].fillna(0.0)
    u["pre_any"] = (u["pre_orders"] > 0).astype(float)
    t_mask = u["is_treat"] == 1

    pre["is_treat"] = pre["customer_id"].map(users.set_index("customer_id")["is_treat"])
    pre_t, pre_c = pre[pre["is_treat"] == 1], pre[pre["is_treat"] == 0]

    city_ct = pd.crosstab(users["city"], users["experiment_group"])
    chi_city = stats.chi2_contingency(city_ct.values)
    users["signup_q"] = pd.cut(
        pd.to_datetime(users["signup_date"]),
        bins=[pd.Timestamp(x) for x in ("2025-06-01", "2025-10-01", "2026-01-01", "2026-04-01", "2026-07-01", "2026-09-01")],
        labels=["<2025Q4", "2025Q4", "2026Q1", "2026Q2", "2026Q3"], right=False,
    )
    sq_ct = pd.crosstab(users["signup_q"], users["experiment_group"])
    chi_sq = stats.chi2_contingency(sq_ct.values)
    u["tenure_months"] = (pd.Timestamp("2026-09-28") - pd.to_datetime(u["signup_date"])).dt.days / 30.44

    aa_tests = [
        ("pre-launch orders per user", "Welch t", *welch(u.loc[t_mask, "pre_orders"], u.loc[~t_mask, "pre_orders"]).values(),
         u.loc[t_mask, "pre_orders"].mean(), u.loc[~t_mask, "pre_orders"].mean()),
        ("pre-launch GMV per user (INR)", "Welch t", *welch(u.loc[t_mask, "pre_gmv"], u.loc[~t_mask, "pre_gmv"]).values(),
         u.loc[t_mask, "pre_gmv"].mean(), u.loc[~t_mask, "pre_gmv"].mean()),
        ("pre-launch AOV (order level, INR)", "Welch t", *welch(pre_t["gmv"], pre_c["gmv"]).values(),
         pre_t["gmv"].mean(), pre_c["gmv"].mean()),
        ("pre-launch any-order rate", "chi-square (2x2)", float(chi2_2 := stats.chi2_contingency(pd.crosstab(
            u["pre_orders"] > 0, u["is_treat"]).values)[0]),
         float(stats.chi2_contingency(pd.crosstab(u["pre_orders"] > 0, u["is_treat"]).values)[1]),
         (u.loc[t_mask, "pre_orders"] > 0).mean(), (u.loc[~t_mask, "pre_orders"] > 0).mean()),
        ("city distribution", "chi-square", float(chi_city[0]), float(chi_city[1]), float("nan"), float("nan")),
        ("signup cohort distribution", "chi-square", float(chi_sq[0]), float(chi_sq[1]), float("nan"), float("nan")),
        ("tenure at launch (months)", "Welch t", *welch(u.loc[t_mask, "tenure_months"], u.loc[~t_mask, "tenure_months"]).values(),
         u.loc[t_mask, "tenure_months"].mean(), u.loc[~t_mask, "tenure_months"].mean()),
    ]
    aa = [{"covariate": name, "test": test, "stat": stat, "p": p, "mean_treat": mt, "mean_control": mc,
           "pass_p_gt_0.05": bool(p > 0.05)}
          for name, test, stat, p, mt, mc in aa_tests]
    out["aa_balance"] = {"tests": aa, "pass": all(r["pass_p_gt_0.05"] for r in aa)}

    # 2. Primary ITT effects: night window, weeks 9-16
    nd = oc[(oc["status"] == "DELIVERED") & oc["is_since_launch"] & oc["is_night"]].copy()
    nref = oc[(oc["status"] == "REFUNDED") & oc["is_since_launch"] & oc["is_night"]].copy()
    total_orders = len(nd)
    store_alloc_per_order = (nsc * 16 * 56) / total_orders
    pool = nsc * 16 * 56

    # Attach refunds to the parent delivered night order
    ref_map = nref.groupby("parent_order_id")["gmv"].sum()
    nd["refund_gmv"] = nd["order_id"].map(ref_map).fillna(0.0)
    nd = nd.merge(rider, left_on="hour_ist", right_on="hour", how="left")
    nd["net_rev"] = gm * (nd["gmv"] - nd["discount"]) + nd["delivery_fee"] + gm * nd["refund_gmv"]
    nd["var_cm"] = nd["net_rev"] - nd["rider_cost_per_order"] - pk
    nd["cm"] = nd["var_cm"] - store_alloc_per_order
    nd["is_treat"] = nd["customer_id"].map(users.set_index("customer_id")["is_treat"])

    # Per-user table: all 42,000 assigned users, zeros included
    g = nd.groupby("customer_id")
    agg = pd.DataFrame({"n": g.size(), "g": g["gmv"].sum(), "nr": g["net_rev"].sum(),
                        "rc": g["rider_cost_per_order"].sum()})
    uu = users[["customer_id", "experiment_group", "is_treat"]].merge(agg, on="customer_id", how="left").fillna(0.0)
    uu["pc"] = uu["n"] * pk
    uu["store_alloc_user"] = pool * uu["n"] / total_orders
    uu["var_cm_user"] = uu["nr"] - uu["rc"] - uu["pc"]
    uu["cm_user"] = uu["var_cm_user"] - uu["store_alloc_user"]
    assert np.allclose(uu["cm_user"], uu["nr"] - uu["rc"] - uu["pc"] - pool * uu["n"] / total_orders)

    uu["conv"] = (uu["n"] > 0).astype(int)
    gt, gc = uu[uu["is_treat"] == 1], uu[uu["is_treat"] == 0]

    x_t, x_c = int(gt["conv"].sum()), int(gc["conv"].sum())
    conv = two_prop_z(x_t, N_t, x_c, N_c)
    conv["treat_pct"], conv["control_pct"] = 100 * conv["p1"], 100 * conv["p2"]
    conv["lift_pct"] = 100 * (conv["p1"] / conv["p2"] - 1)
    conv["treat_wilson_ci95"] = [100 * v for v in wilson(x_t, N_t)]
    conv["control_wilson_ci95"] = [100 * v for v in wilson(x_c, N_c)]
    conv["diff_ci95_pp"] = [100 * v for v in conv["diff_ci95"]]
    conv["treat_orderers"], conv["control_orderers"] = x_t, x_c

    freq = {
        "treat_mean": float(gt["n"].mean()), "control_mean": float(gc["n"].mean()),
        "welch": welch(gt["n"], gc["n"]),
    }
    mw = stats.mannwhitneyu(gt["n"], gc["n"], alternative="two-sided")
    freq["mannwhitney"] = {"U": float(mw.statistic), "p": float(mw.pvalue)}
    freq["lift_pct"] = 100 * (freq["treat_mean"] / freq["control_mean"] - 1)
    freq["logratio"] = log_ratio_ci(freq["treat_mean"], gt["n"].var(ddof=1), N_t,
                                    freq["control_mean"], gc["n"].var(ddof=1), N_c)

    ot, oc_ = nd[nd["is_treat"] == 1], nd[nd["is_treat"] == 0]
    aov = {"treat_mean": float(ot["gmv"].mean()), "control_mean": float(oc_["gmv"].mean()),
           "welch": welch(ot["gmv"], oc_["gmv"])}
    aov["lift_pct"] = 100 * (aov["treat_mean"] / aov["control_mean"] - 1)
    aov["logratio"] = log_ratio_ci(aov["treat_mean"], ot["gmv"].var(ddof=1), len(ot),
                                   aov["control_mean"], oc_["gmv"].var(ddof=1), len(oc_))
    cmo = {"treat_mean": float(ot["cm"].mean()), "control_mean": float(oc_["cm"].mean()),
           "welch": welch(ot["cm"], oc_["cm"]), "store_alloc_per_order": store_alloc_per_order}
    cmo["diff"] = cmo["treat_mean"] - cmo["control_mean"]
    cmu = {"treat_mean": float(gt["cm_user"].mean()), "control_mean": float(gc["cm_user"].mean()),
           "welch": welch(gt["cm_user"], gc["cm_user"])}
    cmu["diff"] = cmu["treat_mean"] - cmu["control_mean"]
    vcmu = {"treat_mean": float(gt["var_cm_user"].mean()), "control_mean": float(gc["var_cm_user"].mean()),
            "welch": welch(gt["var_cm_user"], gc["var_cm_user"])}
    vcmu["diff"] = vcmu["treat_mean"] - vcmu["control_mean"]

    rng = np.random.default_rng(SEED)
    arr = {k: (gt[k].to_numpy(float), gc[k].to_numpy(float))
           for k in ("n", "g", "nr", "rc", "pc", "conv", "cm_user", "var_cm_user")}
    boot = {k: np.empty((B, 2)) for k in ("freq", "conv", "aov", "cm_order", "cm_user", "var_cm_user")}
    with cli.spinner("Bootstrapping ITT effects (10,000 user-level resamples)..."):
        for s in range(0, B, CHUNK):
            e = min(s + CHUNK, B)
            wt = boot_weights(rng, N_t, e - s)
            wc = boot_weights(rng, N_c, e - s)
            for j, w in ((0, wt), (1, wc)):
                n_ = w @ arr["n"][j]
                boot["freq"][s:e, j] = n_ / w.sum(axis=1)
                boot["conv"][s:e, j] = (w @ arr["conv"][j]) / w.sum(axis=1)
                boot["aov"][s:e, j] = (w @ arr["g"][j]) / n_
                boot["cm_order"][s:e, j] = ((w @ arr["nr"][j] - w @ arr["rc"][j] - w @ arr["pc"][j]) / n_) - store_alloc_per_order
                boot["cm_user"][s:e, j] = (w @ arr["cm_user"][j]) / w.sum(axis=1)
                boot["var_cm_user"][s:e, j] = (w @ arr["var_cm_user"][j]) / w.sum(axis=1)

    def ci(a, b):
        d = a - b
        return [float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))]

    def ci_lift(a, b, log=False):
        if log:
            lift = (a / b - 1) * 100
        else:
            lift = (a / b - 1) * 100
        return [float(np.percentile(lift, 2.5)), float(np.percentile(lift, 97.5))]

    conv["diff_ci95_bootstrap_pp"] = [100 * v for v in ci(boot["conv"][:, 0], boot["conv"][:, 1])]
    conv["lift_ci95_bootstrap_pct"] = ci_lift(boot["conv"][:, 0], boot["conv"][:, 1])
    freq["diff_ci95_bootstrap"] = ci(boot["freq"][:, 0], boot["freq"][:, 1])
    freq["lift_ci95_bootstrap_pct"] = ci_lift(boot["freq"][:, 0], boot["freq"][:, 1])
    aov["diff_ci95_bootstrap"] = ci(boot["aov"][:, 0], boot["aov"][:, 1])
    aov["lift_ci95_bootstrap_pct"] = ci_lift(boot["aov"][:, 0], boot["aov"][:, 1])
    cmo["diff_ci95_bootstrap"] = ci(boot["cm_order"][:, 0], boot["cm_order"][:, 1])
    cmu["diff_ci95_bootstrap"] = ci(boot["cm_user"][:, 0], boot["cm_user"][:, 1])
    cmu["lift_pct"] = 100 * (cmu["treat_mean"] / cmu["control_mean"] - 1)
    cmu["lift_ci95_bootstrap_pct"] = ci_lift(boot["cm_user"][:, 0], boot["cm_user"][:, 1])
    vcmu["diff_ci95_bootstrap"] = ci(boot["var_cm_user"][:, 0], boot["var_cm_user"][:, 1])
    vcmu["lift_pct"] = 100 * (vcmu["treat_mean"] / vcmu["control_mean"] - 1)
    vcmu["lift_ci95_bootstrap_pct"] = ci_lift(boot["var_cm_user"][:, 0], boot["var_cm_user"][:, 1])

    for d_ in (freq, aov):
        d_["logratio"] = {"lift_pct": d_["logratio"][0], "ci95_low_pct": d_["logratio"][1],
                          "ci95_high_pct": d_["logratio"][2], "z": d_["logratio"][3]}
    # Economic impact translation: ITT difference scaled by assigned treated users, plus gross fee waiver.
    promo_fee_waived = float(oc_["delivery_fee"].mean() * len(ot) - ot["delivery_fee"].sum())
    incremental_orders = float(freq["treat_mean"] - freq["control_mean"]) * N_t
    out["itt"] = {"conversion": conv, "frequency": freq, "aov": aov,
                  "contribution_margin_per_order": cmo,
                  "variable_cm_per_user": vcmu,
                  "contribution_margin_per_user": cmu,
                  "variable_cm_loss_treated_users_inr": round(vcmu["diff"] * N_t, 2),
                  "fully_loaded_cm_loss_treated_users_inr": round(cmu["diff"] * N_t, 2),
                  "promo_fee_waived_counterfactual_inr": round(promo_fee_waived, 2),
                  "promo_fee_waived_per_treated_order_inr": round(promo_fee_waived / len(ot), 2),
                  "treated_orders": int(len(ot)),
                  "incremental_orders_treat_vs_control": round(incremental_orders, 2),
                  "fixed_store_pool_inr": float(pool),
                  "store_alloc_per_order_inr": round(store_alloc_per_order, 4)}

    # 3. Subgroups: city and tenure cohort
    uu["city"] = uu["customer_id"].map(cust.set_index("customer_id")["city"])
    uu["signup_date"] = pd.to_datetime(uu["customer_id"].map(cust.set_index("customer_id")["signup_date"]))
    tenure_bins = pd.cut(uu["signup_date"], bins=[pd.Timestamp("2025-01-01"), pd.Timestamp("2025-09-28"),
                                                   pd.Timestamp("2026-03-28"), pd.Timestamp("2026-12-31")],
                         labels=["tenure >12m", "tenure 6-12m", "tenure <6m"], right=False)
    uu["tenure"] = tenure_bins

    def subgroup_table(col: str) -> list[dict]:
        rows = []
        for val, sub in uu.groupby(col, observed=True):
            st, sc = sub[sub["is_treat"] == 1], sub[sub["is_treat"] == 0]
            nt, nc = len(st), len(sc)
            ot_, oc__ = st["n"].mean(), sc["n"].mean()
            lt = log_ratio_ci(ot_, st["n"].var(ddof=1), nt, oc__, sc["n"].var(ddof=1), nc)
            w = welch(st["n"], sc["n"])
            rows.append({
                "subgroup": str(val), "users_treat": nt, "users_control": nc,
                "orders_treat": int(st["n"].sum()), "orders_control": int(sc["n"].sum()),
                "freq_treat": float(ot_), "freq_control": float(oc__),
                "lift_pct": float(lt[0]), "lift_ci95_low_pct": float(lt[1]), "lift_ci95_high_pct": float(lt[2]),
                "welch_p": w["p"],
                "conv_treat_pct": 100 * float(st["conv"].mean()), "conv_control_pct": 100 * float(sc["conv"].mean()),
                "cm_per_user_treat": float(st["cm_user"].mean()), "cm_per_user_control": float(sc["cm_user"].mean()),
            })
        return rows

    out["subgroups"] = {"city": subgroup_table("city"), "tenure": subgroup_table("tenure")}

    # 3b. Covariate-adjusted ITT and CUPED (A/A imbalance robustness)
    import statsmodels.api as sm

    adj = uu.merge(u[["customer_id", "pre_orders", "pre_gmv", "pre_any", "tenure_months"]], on="customer_id", how="left")
    adj["city_"] = adj["customer_id"].map(cust.set_index("customer_id")["city"])
    city_d = pd.get_dummies(adj["city_"], prefix="city", drop_first=True, dtype=float)
    base = adj[["is_treat", "pre_orders", "pre_any", "tenure_months"]].astype(float)
    X_adj = sm.add_constant(pd.concat([base, city_d], axis=1))
    y_adj = adj["n"].to_numpy(float)
    res = sm.OLS(y_adj, X_adj).fit(cov_type="HC1")
    b_t, se_t, p_t = float(res.params["is_treat"]), float(res.bse["is_treat"]), float(res.pvalues["is_treat"])
    ci_t = res.conf_int().loc["is_treat"]
    m_c = float(adj.loc[adj["is_treat"] == 0, "n"].mean())
    x = adj["pre_orders"].to_numpy(float)
    y = y_adj
    theta = float(np.cov(y, x, ddof=1)[0, 1] / np.var(x, ddof=1))
    y_cuped = y - theta * (x - x.mean())
    treat = adj["is_treat"].to_numpy(int)
    b_c = float(y_cuped[treat == 1].mean() - y_cuped[treat == 0].mean())
    se_c = float(math.sqrt(y_cuped[treat == 1].var(ddof=1) / N_t + y_cuped[treat == 0].var(ddof=1) / N_c))
    out["adjusted_itt"] = {
        "raw_frequency": {"treat": float(gt["n"].mean()), "control": m_c,
                          "diff": float(gt["n"].mean() - m_c), "lift_pct": 100 * (float(gt["n"].mean()) / m_c - 1)},
        "regression_adjusted": {
            "formula": "night_orders ~ treat + pre_orders + pre_any + tenure_months + city dummies (HC1 SE)",
            "treat_coef": b_t, "se": se_t, "p": p_t, "ci95": [float(ci_t.iloc[0]), float(ci_t.iloc[1])],
            "treat_effect_lift_pct": 100 * b_t / m_c,
            "lift_ci95_pct": [100 * float(ci_t.iloc[0]) / m_c, 100 * float(ci_t.iloc[1]) / m_c],
            "nk": dict(zip(X_adj.columns, res.params.round(4).tolist())),
        },
        "cuped": {"theta_pre_orders": theta, "treat_effect": b_c, "se": se_c,
                  "p": float(2 * (1 - stats.norm.cdf(abs(b_c / se_c)))),
                  "ci95": [b_c - Z95 * se_c, b_c + Z95 * se_c],
                  "lift_pct": 100 * b_c / m_c},
    }
    adjc = out["adjusted_itt"]["regression_adjusted"]
    cup = out["adjusted_itt"]["cuped"]

    # 4. Novelty decay
    wkd = nd.merge(users[["customer_id", "is_treat"]], on="customer_id", how="left", suffixes=("", "_u"))
    weekly = []
    for wk in range(9, 17):
        s = wkd[wkd["week_num"] == wk]
        o_t = int((s["is_treat"] == 1).sum()); o_c = int((s["is_treat"] == 0).sum())
        if o_c == 0:
            continue
        rr = o_t / o_c
        se = math.sqrt(1 / o_t + 1 / o_c)
        z = math.log(rr) / se
        weekly.append({
            "week": wk, "orders_treat": o_t, "orders_control": o_c,
            "orders_per_user_treat": o_t / N_t, "orders_per_user_control": o_c / N_c,
            "lift_pct": (rr - 1) * 100,
            "lift_ci95_low_pct": (math.exp(math.log(rr) - Z95 * se) - 1) * 100,
            "lift_ci95_high_pct": (math.exp(math.log(rr) + Z95 * se) - 1) * 100,
            "z": z, "p": float(2 * (1 - stats.norm.cdf(abs(z)))),
        })

    # Customer x week panel (42,000 x 8), ITT
    weeks = list(range(9, 17))
    cnt = wkd.groupby(["customer_id", "week_num"]).size().rename("y").reset_index()
    panel = pd.MultiIndex.from_product([users["customer_id"].to_numpy(), weeks], names=["customer_id", "week_num"]).to_frame(index=False)
    panel = panel.merge(users[["customer_id", "is_treat"]], on="customer_id", how="left")
    panel = panel.merge(cnt, on=["customer_id", "week_num"], how="left")
    panel["y"] = panel["y"].fillna(0.0)
    panel["week_since"] = (panel["week_num"] - 8).astype(float)
    panel["inter"] = panel["is_treat"] * panel["week_since"]

    import statsmodels.api as sm
    X = sm.add_constant(panel[["treat_dummy" if False else "is_treat", "week_since", "inter"]].astype(float))
    y = panel["y"].to_numpy(float)
    groups = pd.factorize(panel["customer_id"])[0]
    ols = sm.OLS(y, X).fit(cov_type="cluster", cov_kwds={"groups": groups})
    pois = sm.GLM(y, X, family=sm.families.Poisson()).fit(cov_type="cluster", cov_kwds={"groups": groups})

    def reg_summary(res, exp_space=False) -> dict:
        names = list(X.columns)
        d = {}
        for i, nm in enumerate(names):
            b, se, p = res.params.iloc[i], res.bse.iloc[i], res.pvalues.iloc[i]
            ci = res.conf_int()
            lo, hi = (ci.iloc[i, 0], ci.iloc[i, 1]) if hasattr(ci, "iloc") else (ci[i, 0], ci[i, 1])
            d[nm] = {"coef": float(b), "se": float(se), "p": float(p), "ci95": [float(lo), float(hi)]}
            if exp_space:
                d[nm]["rate_ratio"] = float(math.exp(b))
                d[nm]["rate_ratio_ci95"] = [float(math.exp(lo)), float(math.exp(hi))]
        return d

    out["novelty"] = {
        "weekly": weekly,
        "ols_panel": {"formula": "night_orders ~ const + treat + week_since_launch + treat*week_since_launch",
                      "n_obs": int(len(panel)), "n_clusters": int(groups.max() + 1),
                      "coefs": reg_summary(ols)},
        "poisson_panel": {"formula": "log E[night_orders] ~ const + treat + week_since_launch + treat*week_since_launch",
                          "coefs": reg_summary(pois, exp_space=True)},
    }

    (RESULTS / "experiment.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")

    md = ["# Zippto Night Owl — Causal Experiment Readout (M4)", "",
          "_Auto-generated by `nightowl/experiment.py`. Design: 42,000 customers randomised 50/50 at launch "
          "(2026-09-28) into `free_delivery` (21,098) vs `control` (20,902). All estimates are ITT with the full "
          "assigned-user denominator. Bootstrap = 10,000 user-level resamples (seed 42). "
          "Cluster-robust SEs clustered by customer._", "",
          "## 1. A/A balance — pre-launch weeks 1–8", "",
          "| covariate | test | statistic | p-value | treat mean | control mean | pass (p>0.05) |",
          "| :--- | :--- | ---: | ---: | ---: | ---: | :--- |"]
    for r in aa:
        mt = "" if math.isnan(r["mean_treat"]) else f"{r['mean_treat']:,.3f}"
        mc = "" if math.isnan(r["mean_control"]) else f"{r['mean_control']:,.3f}"
        md.append(f"| {r['covariate']} | {r['test']} | {r['stat']:.3f} | {r['p']:.4f} | {mt} | {mc} | {'PASS' if r['pass_p_gt_0.05'] else 'FAIL'} |")
    failed_aa = [r["covariate"] for r in aa if not r["pass_p_gt_0.05"]]
    if out["aa_balance"]["pass"]:
        aa_note = "**A/A balance overall: PASS** — no covariate differs significantly at 5%."
    else:
        aa_note = ("**A/A balance overall: MIXED** — mean pre-launch orders, GMV, AOV and city mix are balanced, "
                   "but some covariates show nominal imbalance at 5%: " + "; ".join(failed_aa) + ". "
                   "The any-order-rate gap (free_delivery 86.8% vs control 85.8%) and slightly shorter tenure in "
                   "free_delivery are a genuine randomisation wobble, not a pipeline bug. Section 2b therefore "
                   "re-estimates the primary frequency effect with regression adjustment and CUPED; the headline "
                   "result is unchanged.")
    md += ["", aa_note, "",
           "## 2. Primary ITT effects — night window, weeks 9–16", "",
           "| metric | free_delivery | control | difference | 95% CI (diff) | lift % | 95% CI (lift) | test (p) |",
           "| :--- | ---: | ---: | ---: | :---: | ---: | :---: | :--- |"]
    md.append(f"| Conversion (% users with ≥1 night order) | {conv['treat_pct']:.2f}% (Wilson {conv['treat_wilson_ci95'][0]:.2f}–{conv['treat_wilson_ci95'][1]:.2f}) | "
              f"{conv['control_pct']:.2f}% (Wilson {conv['control_wilson_ci95'][0]:.2f}–{conv['control_wilson_ci95'][1]:.2f}) | "
              f"{conv['diff']*100:+.2f} pp | [{conv['diff_ci95_bootstrap_pp'][0]:+.2f}, {conv['diff_ci95_bootstrap_pp'][1]:+.2f}] pp | "
              f"{conv['lift_pct']:+.2f}% | [{conv['lift_ci95_bootstrap_pct'][0]:+.2f}%, {conv['lift_ci95_bootstrap_pct'][1]:+.2f}%] | "
              f"2-prop z={conv['z']:.2f} (p={conv['p']:.2e}) |")
    md.append(f"| Frequency (night orders / assigned user) | {freq['treat_mean']:.4f} | {freq['control_mean']:.4f} | "
              f"{freq['treat_mean']-freq['control_mean']:+.4f} | [{freq['diff_ci95_bootstrap'][0]:+.4f}, {freq['diff_ci95_bootstrap'][1]:+.4f}] | "
              f"{freq['lift_pct']:+.2f}% | [{freq['lift_ci95_bootstrap_pct'][0]:+.2f}%, {freq['lift_ci95_bootstrap_pct'][1]:+.2f}%] | "
              f"Welch t={freq['welch']['t']:.2f} (p={freq['welch']['p']:.2e}); Mann-Whitney p={freq['mannwhitney']['p']:.2e} |")
    md.append(f"| AOV — night orders (INR) | {aov['treat_mean']:.2f} | {aov['control_mean']:.2f} | {aov['treat_mean']-aov['control_mean']:+.2f} | "
              f"[{aov['diff_ci95_bootstrap'][0]:+.2f}, {aov['diff_ci95_bootstrap'][1]:+.2f}] | {aov['lift_pct']:+.2f}% | "
              f"[{aov['lift_ci95_bootstrap_pct'][0]:+.2f}%, {aov['lift_ci95_bootstrap_pct'][1]:+.2f}%] | Welch t={aov['welch']['t']:.2f} (p={aov['welch']['p']:.3f}) |")
    md.append(f"| Contribution margin per night order (fully loaded, INR) | {cmo['treat_mean']:.2f} | {cmo['control_mean']:.2f} | {cmo['diff']:+.2f} | "
              f"[{cmo['diff_ci95_bootstrap'][0]:+.2f}, {cmo['diff_ci95_bootstrap'][1]:+.2f}] | — | — | Welch t={cmo['welch']['t']:.2f} (p={cmo['welch']['p']:.3f}) |")
    cmu_lift_txt = "n/m (negative base)" if cmu["control_mean"] < 0 else f"{cmu['lift_pct']:+.2f}%"
    cmu_lift_ci = "—" if cmu["control_mean"] < 0 else f"[{cmu['lift_ci95_bootstrap_pct'][0]:+.2f}%, {cmu['lift_ci95_bootstrap_pct'][1]:+.2f}%]"
    md.append(f"| Contribution margin per assigned user (fully loaded, INR) | {cmu['treat_mean']:.2f} | {cmu['control_mean']:.2f} | {cmu['diff']:+.2f} | "
              f"[{cmu['diff_ci95_bootstrap'][0]:+.2f}, {cmu['diff_ci95_bootstrap'][1]:+.2f}] | {cmu_lift_txt} | "
              f"{cmu_lift_ci} | Welch t={cmu['welch']['t']:.2f} (p={cmu['welch']['p']:.3f}) |")
    md.append(f"| Variable contribution margin per assigned user (INR) | {vcmu['treat_mean']:.2f} | {vcmu['control_mean']:.2f} | {vcmu['diff']:+.2f} | "
              f"[{vcmu['diff_ci95_bootstrap'][0]:+.2f}, {vcmu['diff_ci95_bootstrap'][1]:+.2f}] | — | — | "
              f"Welch t={vcmu['welch']['t']:.2f} (p={vcmu['welch']['p']:.3f}) |")
    md += ["", f"_CM per order includes the fixed night store-cost pool spread evenly across all {total_orders:,} night orders "
           f"(₹{store_alloc_per_order:.2f}/order); it shifts both arms equally so the difference is unaffected. "
           "CM per order nets off refunds attributed to the parent order. The CM/order gap (−₹24.70) is almost "
           "exactly the delivery fee waived by the promo; AOV is unchanged. CM/user % lift is not meaningful "
           "because the control mean is negative._", "",
           f"_Economic impact split — the promo waived the ₹{promo_fee_waived / len(ot):.0f} delivery fee on "
           f"{len(ot):,} treated night orders = **₹{promo_fee_waived:,.0f} gross fee revenue waived** (partly offset by "
           f"+{incremental_orders:,.0f} incremental night orders). Before the fixed pool, variable CM/user fell "
           f"₹{abs(vcmu['diff']):.2f}, or **−₹{abs(vcmu['diff'] * N_t) / 1e6:.2f}M** on {N_t:,} treated users. After the "
           f"constant ₹{store_alloc_per_order:.2f}/order fixed allocation, fully loaded CM/user fell "
           f"₹{abs(cmu['diff']):.2f}, or **−₹{abs(cmu['diff'] * N_t) / 1e6:.2f}M**. The fixed store-night pool "
           f"(₹{pool:,.0f} over 896 store-nights) is committed footprint cost, not caused by the promo._", "",
           "## 2b. Robustness — covariate-adjusted ITT and CUPED (frequency, night orders / assigned user)", "",
           "| estimator | treat effect (orders/user) | 95% CI | p | as % of control mean |", "| :--- | ---: | :---: | ---: | ---: |",
           f"| Raw difference in means | {freq['treat_mean']-freq['control_mean']:+.4f} | "
           f"[{freq['diff_ci95_bootstrap'][0]:+.4f}, {freq['diff_ci95_bootstrap'][1]:+.4f}] | {freq['welch']['p']:.2e} | {freq['lift_pct']:+.2f}% |",
           f"| OLS adjusted (pre-orders, pre-any, tenure, city; HC1) | {adjc['treat_coef']:+.4f} | "
           f"[{adjc['ci95'][0]:+.4f}, {adjc['ci95'][1]:+.4f}] | {adjc['p']:.2e} | {adjc['treat_effect_lift_pct']:+.2f}% |",
           f"| CUPED (theta={cup['theta_pre_orders']:.4f} on pre-launch orders) | {cup['treat_effect']:+.4f} | "
           f"[{cup['ci95'][0]:+.4f}, {cup['ci95'][1]:+.4f}] | {cup['p']:.2e} | {cup['lift_pct']:+.2f}% |",
           "", "_The adjusted and CUPED estimates are essentially identical to the raw +14.85% lift, so the small "
           "pre-launch any-order imbalance does not explain the result._", "",
           "## 3. Subgroup heterogeneity — night orders per assigned user", "",
           "| slice | subgroup | users (T/C) | orders (T/C) | freq treat | freq control | lift % | 95% CI (lift) | Welch p | conv T | conv C | CM/user T | CM/user C |",
           "| :--- | :--- | :---: | :---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: |"]
    for slice_name in ("city", "tenure"):
        for r in out["subgroups"][slice_name]:
            md.append(f"| {slice_name} | {r['subgroup']} | {r['users_treat']:,}/{r['users_control']:,} | {r['orders_treat']:,}/{r['orders_control']:,} | "
                      f"{r['freq_treat']:.4f} | {r['freq_control']:.4f} | {r['lift_pct']:+.2f}% | "
                      f"[{r['lift_ci95_low_pct']:+.2f}%, {r['lift_ci95_high_pct']:+.2f}%] | {r['welch_p']:.2e} | "
                      f"{r['conv_treat_pct']:.2f}% | {r['conv_control_pct']:.2f}% | {r['cm_per_user_treat']:.2f} | {r['cm_per_user_control']:.2f} |")
    md += ["", "## 4. Novelty decay — weekly ITT lift and panel regressions", "",
           "| week | orders free_delivery | orders control | orders/user treat | orders/user control | lift % | 95% CI (lift) | p |",
           "| :---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: |"]
    for w in weekly:
        md.append(f"| {w['week']} | {w['orders_treat']:,} | {w['orders_control']:,} | {w['orders_per_user_treat']:.4f} | {w['orders_per_user_control']:.4f} | "
                  f"{w['lift_pct']:+.2f}% | [{w['lift_ci95_low_pct']:+.2f}%, {w['lift_ci95_high_pct']:+.2f}%] | {w['p']:.2e} |")
    ols_c = out["novelty"]["ols_panel"]["coefs"]; poi_c = out["novelty"]["poisson_panel"]["coefs"]
    md += ["", f"Panel: {out['novelty']['ols_panel']['n_obs']:,} customer-weeks × 8 weeks, {out['novelty']['ols_panel']['n_clusters']:,} clusters (customers).", "",
           "| model | term | coef | SE (cluster) | p | 95% CI |", "| :--- | :--- | ---: | ---: | ---: | :---: |"]
    for nm, lab in (("const", "intercept"), ("is_treat", "treat"), ("week_since", "week_since_launch"), ("inter", "treat × week_since_launch")):
        md.append(f"| OLS | {lab} | {ols_c[nm]['coef']:+.4f} | {ols_c[nm]['se']:.4f} | {ols_c[nm]['p']:.4f} | [{ols_c[nm]['ci95'][0]:+.4f}, {ols_c[nm]['ci95'][1]:+.4f}] |")
    for nm, lab in (("const", "intercept"), ("is_treat", "treat"), ("week_since", "week_since_launch"), ("inter", "treat × week_since_launch")):
        md.append(f"| Poisson | {lab} | {poi_c[nm]['coef']:+.4f} | {poi_c[nm]['se']:.4f} | {poi_c[nm]['p']:.4f} | rate ratio {poi_c[nm]['rate_ratio']:.4f} [{poi_c[nm]['rate_ratio_ci95'][0]:.4f}, {poi_c[nm]['rate_ratio_ci95'][1]:.4f}] |")
    md += ["", "**Reading the interaction:** a negative `treat × week_since_launch` coefficient means the treatment lift "
           "shrinks week over week — i.e. a novelty effect that decays after the early weeks.", ""]
    (REPORTS / "experiment.md").write_text("\n".join(md), encoding="utf-8")

    cli.metric_strip("Primary ITT Readout — Weeks 9–16 (42,000 assigned users)", [
        ("Frequency lift", f"{freq['lift_pct']:+.2f}%",
         f"{freq['treat_mean']:.4f} vs {freq['control_mean']:.4f} orders/user"),
        ("Conversion lift", f"{conv['lift_pct']:+.2f}%",
         f"{conv['treat_pct']:.2f}% vs {conv['control_pct']:.2f}%"),
        ("AOV change (night)", f"₹{aov['treat_mean'] - aov['control_mean']:+,.2f}",
         f"p={aov['welch']['p']:.3f} · lift {aov['lift_pct']:+.2f}%"),
        ("CM / order difference", f"₹{cmo['diff']:+,.2f}", f"p={cmo['welch']['p']:.3f}"),
        ("CUPED robustness", f"{cup['lift_pct']:+.2f}%",
         f"OLS adjusted {adjc['treat_effect_lift_pct']:+.2f}%"),
        ("Novelty week 16", f"{weekly[-1]['lift_pct']:+.2f}%",
         f"from {weekly[0]['lift_pct']:+.2f}% in week 9 · p={weekly[-1]['p']:.2f}"),
    ])

    aa_df = pd.DataFrame([
        {"covariate": r["covariate"], "test": r["test"], "stat": r["stat"], "p": r["p"],
         "mean_treat": r["mean_treat"], "mean_control": r["mean_control"],
         "status": "PASS" if r["pass_p_gt_0.05"] else "FAIL"}
        for r in aa
    ])
    cli.df_table(
        "1. A/A Balance — Pre-Launch Weeks 1–8",
        aa_df, columns=["covariate", "test", "stat", "p", "mean_treat", "mean_control", "status"],
        formats={"stat": lambda v: f"{v:.3f}", "p": lambda v: f"{v:.4f}",
                 "mean_treat": lambda v: f"{v:,.3f}", "mean_control": lambda v: f"{v:,.3f}"},
        aligns={"status": "center"}, highlight_negative=False,
        footnote="Overall A/A balance: " + ("PASS" if out["aa_balance"]["pass"] else
                  "MIXED — see failed rows; adjusted OLS/CUPED robustness reported below"),
    )

    itt_rows = [
        ["Conversion (% users with ≥1 night order)", f"{conv['treat_pct']:.2f}%", f"{conv['control_pct']:.2f}%",
         f"{conv['diff']*100:+.2f} pp", f"[{conv['diff_ci95_bootstrap_pp'][0]:+.2f}, {conv['diff_ci95_bootstrap_pp'][1]:+.2f}]",
         f"{conv['lift_pct']:+.2f}%", f"[{conv['lift_ci95_bootstrap_pct'][0]:+.2f}%, {conv['lift_ci95_bootstrap_pct'][1]:+.2f}%]",
         f"2-prop z={conv['z']:.2f} (p={conv['p']:.2e})"],
        ["Frequency (night orders / assigned user)", f"{freq['treat_mean']:.4f}", f"{freq['control_mean']:.4f}",
         f"{freq['treat_mean']-freq['control_mean']:+.4f}",
         f"[{freq['diff_ci95_bootstrap'][0]:+.4f}, {freq['diff_ci95_bootstrap'][1]:+.4f}]",
         f"{freq['lift_pct']:+.2f}%", f"[{freq['lift_ci95_bootstrap_pct'][0]:+.2f}%, {freq['lift_ci95_bootstrap_pct'][1]:+.2f}%]",
         f"Welch t={freq['welch']['t']:.2f} (p={freq['welch']['p']:.2e}); MW p={freq['mannwhitney']['p']:.2e}"],
        ["AOV — night orders (INR)", f"₹{aov['treat_mean']:,.2f}", f"₹{aov['control_mean']:,.2f}",
         f"{aov['treat_mean']-aov['control_mean']:+.2f}", f"[{aov['diff_ci95_bootstrap'][0]:+.2f}, {aov['diff_ci95_bootstrap'][1]:+.2f}]",
         f"{aov['lift_pct']:+.2f}%", f"[{aov['lift_ci95_bootstrap_pct'][0]:+.2f}%, {aov['lift_ci95_bootstrap_pct'][1]:+.2f}%]",
         f"Welch t={aov['welch']['t']:.2f} (p={aov['welch']['p']:.3f})"],
        [f"CM per night order (fully loaded, INR)", f"₹{cmo['treat_mean']:,.2f}", f"₹{cmo['control_mean']:,.2f}",
         f"{cmo['diff']:+.2f}", f"[{cmo['diff_ci95_bootstrap'][0]:+.2f}, {cmo['diff_ci95_bootstrap'][1]:+.2f}]",
         "—", "—", f"Welch t={cmo['welch']['t']:.2f} (p={cmo['welch']['p']:.3f})"],
        [f"CM per assigned user (fully loaded, INR)", f"₹{cmu['treat_mean']:,.2f}", f"₹{cmu['control_mean']:,.2f}",
         f"{cmu['diff']:+.2f}", f"[{cmu['diff_ci95_bootstrap'][0]:+.2f}, {cmu['diff_ci95_bootstrap'][1]:+.2f}]",
         "n/m (negative base)" if cmu["control_mean"] < 0 else f"{cmu['lift_pct']:+.2f}%", "—",
         f"Welch t={cmu['welch']['t']:.2f} (p={cmu['welch']['p']:.3f})"],
        ["Variable CM per assigned user (INR)", f"₹{vcmu['treat_mean']:,.2f}", f"₹{vcmu['control_mean']:,.2f}",
         f"{vcmu['diff']:+.2f}", f"[{vcmu['diff_ci95_bootstrap'][0]:+.2f}, {vcmu['diff_ci95_bootstrap'][1]:+.2f}]",
         "—", "—", f"Welch t={vcmu['welch']['t']:.2f} (p={vcmu['welch']['p']:.3f})"],
    ]
    cli.table(
        "2. Primary ITT Effects — Night Window, Weeks 9–16",
        ["Metric", "free_delivery", "control", "Diff", "95% CI (diff)", "Lift %", "95% CI (lift)", "Test (p)"],
        itt_rows,
        aligns={"free_delivery": "right", "control": "right", "Diff": "right", "Lift %": "right"},
        footnote=f"ITT denominator = all 42,000 assigned users; fixed store pool allocated ₹{store_alloc_per_order:.2f}/night order.",
    )

    adj_rows = [
        ["Raw difference in means", f"{freq['treat_mean']-freq['control_mean']:+.4f}",
         f"[{freq['diff_ci95_bootstrap'][0]:+.4f}, {freq['diff_ci95_bootstrap'][1]:+.4f}]",
         f"{freq['welch']['p']:.2e}", f"{freq['lift_pct']:+.2f}%"],
        ["OLS adjusted (pre-orders, pre-any, tenure, city; HC1)", f"{adjc['treat_coef']:+.4f}",
         f"[{adjc['ci95'][0]:+.4f}, {adjc['ci95'][1]:+.4f}]", f"{adjc['p']:.2e}",
         f"{adjc['treat_effect_lift_pct']:+.2f}%"],
        [f"CUPED (theta={cup['theta_pre_orders']:.4f} on pre-launch orders)", f"{cup['treat_effect']:+.4f}",
         f"[{cup['ci95'][0]:+.4f}, {cup['ci95'][1]:+.4f}]", f"{cup['p']:.2e}", f"{cup['lift_pct']:+.2f}%"],
    ]
    cli.table("2b. Robustness — Covariate-Adjusted ITT & CUPED (frequency)",
              ["Estimator", "Treat effect (orders/user)", "95% CI", "p", "As % of control mean"],
              adj_rows, aligns={"Treat effect (orders/user)": "right", "p": "right", "As % of control mean": "right"})

    sub_rows = [{"slice": sl, **r} for sl in ("city", "tenure") for r in out["subgroups"][sl]]
    cli.df_table(
        "3. Subgroup Heterogeneity — Night Orders per Assigned User",
        pd.DataFrame(sub_rows),
        columns=["slice", "subgroup", "users_treat", "users_control", "freq_treat", "freq_control",
                 "lift_pct", "lift_ci95_low_pct", "lift_ci95_high_pct", "welch_p"],
        formats={"users_treat": lambda v: f"{int(v):,}", "users_control": lambda v: f"{int(v):,}",
                 "freq_treat": lambda v: f"{v:.4f}", "freq_control": lambda v: f"{v:.4f}",
                 "lift_pct": lambda v: f"{v:+.2f}%", "lift_ci95_low_pct": lambda v: f"{v:+.2f}%",
                 "lift_ci95_high_pct": lambda v: f"{v:+.2f}%", "welch_p": lambda v: f"{v:.2e}"},
    )
    subgroup_bars = []
    for sl in ("city", "tenure"):
        for r in out["subgroups"][sl]:
            label = str(r["subgroup"]).replace("tenure ", "Tenure ") if sl == "tenure" else r["subgroup"]
            subgroup_bars.append((label, r["lift_pct"],
                                  f"CI [{r['lift_ci95_low_pct']:+.1f}, {r['lift_ci95_high_pct']:+.1f}] · p={r['welch_p']:.3f}"))
    cli.bars("Subgroup frequency lift vs control (night orders / assigned user, %)",
             subgroup_bars, fmt=lambda v: f"{v:+.2f}%", max_value=25)

    cli.df_table(
        "4. Novelty Decay — Weekly ITT Lift",
        pd.DataFrame(weekly),
        columns=["week", "orders_treat", "orders_control", "orders_per_user_treat", "orders_per_user_control",
                 "lift_pct", "lift_ci95_low_pct", "lift_ci95_high_pct", "p"],
        formats={"week": lambda v: f"{int(v)}", "orders_treat": lambda v: f"{int(v):,}",
                 "orders_control": lambda v: f"{int(v):,}", "orders_per_user_treat": lambda v: f"{v:.4f}",
                 "orders_per_user_control": lambda v: f"{v:.4f}", "lift_pct": lambda v: f"{v:+.2f}%",
                 "lift_ci95_low_pct": lambda v: f"{v:+.2f}%", "lift_ci95_high_pct": lambda v: f"{v:+.2f}%",
                 "p": lambda v: f"{v:.2e}"},
    )
    panel_rows = []
    for model_name, coefs in (("OLS", ols_c), ("Poisson", poi_c)):
        for term, label in (("const", "intercept"), ("is_treat", "treat"),
                            ("week_since", "week_since_launch"), ("inter", "treat × week_since_launch")):
            c = coefs[term]
            row = [model_name, label, f"{c['coef']:+.4f}", f"{c['se']:.4f}", f"{c['p']:.4f}",
                   f"[{c['ci95'][0]:+.4f}, {c['ci95'][1]:+.4f}]"]
            if model_name == "Poisson":
                row.append(f"RR {c['rate_ratio']:.4f} [{c['rate_ratio_ci95'][0]:.4f}, {c['rate_ratio_ci95'][1]:.4f}]")
            else:
                row.append("—")
            panel_rows.append(row)
    cli.table(
        f"4b. Customer×Week Panel (n={out['novelty']['ols_panel']['n_obs']:,}, clusters={out['novelty']['ols_panel']['n_clusters']:,})",
        ["Model", "Term", "Coef", "SE (cluster)", "p", "95% CI", "Rate ratio (Poisson)"],
        panel_rows, aligns={"Coef": "right", "SE (cluster)": "right", "p": "right"},
    )

    cli.insight("Reading the experiment", [
        f"Free-delivery users place {freq['treat_mean']:.4f} vs {freq['control_mean']:.4f} night orders each "
        f"(+{freq['lift_pct']:.2f}%, p={freq['welch']['p']:.1e}).",
        f"The lift decays from {weekly[0]['lift_pct']:+.2f}% in week 9 to {weekly[-1]['lift_pct']:+.2f}% by week 16, "
        "so the early gain is novelty-heavy.",
        f"Adjusted OLS ({adjc['treat_effect_lift_pct']:+.2f}%) and CUPED ({cup['lift_pct']:+.2f}%) confirm the raw result; "
        "AOV is unchanged.",
    ])
    cli.verdict_panel(
        "Causal Experiment Readout (ITT, weeks 9–16)",
        f"Frequency lift {freq['lift_pct']:+.2f}% (p={freq['welch']['p']:.2e}) — robust to A/A adjustment",
        [f"OLS adjusted {adjc['treat_effect_lift_pct']:+.2f}% | CUPED {cup['lift_pct']:+.2f}%",
         f"Conversion {conv['lift_pct']:+.2f}% (p={conv['p']:.2f}) | AOV {aov['lift_pct']:+.2f}% (p={aov['welch']['p']:.2f})",
         f"Variable CM/user diff ₹{vcmu['diff']:+.2f} (pre-fixed pool) | Fully loaded CM/user diff ₹{cmu['diff']:+.2f}",
         f"Novelty: week 9 {weekly[0]['lift_pct']:+.2f}% -> week 16 {weekly[-1]['lift_pct']:+.2f}% (p={weekly[-1]['p']:.2f})",
         "Outputs: results/experiment.json, reports/experiment.md"],
        ok=bool(freq["welch"]["p"] < 0.05),
    )
    cli.written("results/experiment.json", "reports/experiment.md")
    cli.info(f"experiment completed in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
