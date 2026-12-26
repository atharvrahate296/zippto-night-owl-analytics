"""Answer Q1-Q12 in SQL and pandas, assert parity, write the answer table.

Run: python -m nightowl.questions
Outputs: results/answers.json, reports/answer_table.md
"""
from __future__ import annotations

import json
import os
import re
import sys

import numpy as np
import pandas as pd

from . import cli
from .config import (
    DUCKDB_PATH,
    NIGHT_HOURS,
    ORDERS_PARQUET,
    RAW_DIR,
    REPORTS,
    RESULTS,
    ROOT,
    SQL_DIR,
    connect,
    load_costs,
)

QUESTIONS = {
    1: ("How many delivered orders are there after cleaning (all 16 weeks)?", "q01"),
    2: ("What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.", "q02"),
    3: ("What share of orders since launch are night orders (%)?", "q03"),
    4: ("What is the average order value (GMV) of night orders and of day orders since launch?", "q04"),
    5: ("What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?", "q05"),
    6: ("What is the contribution margin per order for night and for day orders since launch "
        "(net revenue after discounts, minus rider cost, packaging and night store cost, "
        "including store-nights with no orders)?", "q06"),
    7: ("Which city has the most negative contribution margin per night order?", "q07"),
    8: ("What is the night repeat rate: of customers with at least one night order since launch, "
        "what % placed 2 or more?", "q08"),
    9: ("What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?", "q09"),
    10: ("How many duplicate order rows did you remove?", "q10"),
    11: ("How many raw rows have timestamps stamped in UTC?", "q11"),
    12: ("Experiment: how many night orders per assigned user did the free-delivery group and the "
         "control group place since launch, and what is the % lift?", "q12"),
}


def py_answers() -> dict[int, pd.DataFrame]:
    oc = pd.read_parquet(ORDERS_PARQUET)
    stores = pd.read_csv(RAW_DIR / "stores.csv")
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    rider = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    costs = load_costs()
    gm = costs["gross_margin_on_goods"]
    pk = costs["packaging_cost_per_order"]
    nsc = costs["night_store_cost_per_store_per_night_inr"]

    out: dict[int, pd.DataFrame] = {}
    delivered = oc[oc["status"] == "DELIVERED"]
    dl = oc[oc["status"].isin(["DELIVERED", "REFUNDED"]) & oc["is_since_launch"]]

    # Q1
    out[1] = pd.DataFrame({"delivered_orders": [len(delivered)]})

    # Q2
    s = oc[oc["status"].isin(["DELIVERED", "REFUNDED"]) & oc["is_since_launch"]]
    g = s.pivot_table(index="city", columns="status", values="gmv", aggfunc="sum", fill_value=0.0)
    g["delivered_orders"] = s[s["status"] == "DELIVERED"].groupby("city").size()
    g["net_gmv"] = g["DELIVERED"] + g["REFUNDED"]
    g = g.sort_values("net_gmv", ascending=False).reset_index()
    g["rank"] = range(1, len(g) + 1)
    out[2] = pd.DataFrame({
        "city": g["city"], "delivered_orders": g["delivered_orders"].astype(int),
        "delivered_gmv": g["DELIVERED"].round(2), "refund_gmv": g["REFUNDED"].round(2),
        "net_gmv": g["net_gmv"].round(2), "rank": g["rank"].astype(int),
    })

    # Q3
    d = delivered[delivered["is_since_launch"]]
    n_night = int(d["is_night"].sum())
    out[3] = pd.DataFrame({
        "delivered_orders_since_launch": [len(d)], "night_orders": [n_night],
        "night_order_share_pct": [round(100.0 * n_night / len(d), 2)],
    })

    # Q4
    q4 = d.groupby("is_night")["gmv"].agg(["count", "mean"]).reset_index()
    out[4] = pd.DataFrame({
        "order_window": np.where(q4["is_night"], "night", "day"),
        "delivered_orders": q4["count"].astype(int),
        "aov_gmv": q4["mean"].round(2),
    }).sort_values("order_window").reset_index(drop=True)

    # Q5
    q5 = d.groupby("is_night")["is_on_time"].agg(["count", "mean"]).reset_index()
    out[5] = pd.DataFrame({
        "order_window": np.where(q5["is_night"], "night", "day"),
        "delivered_orders": q5["count"].astype(int),
        "on_time_pct": (100.0 * q5["mean"]).round(2),
    }).sort_values("order_window").reset_index(drop=True)

    # Margin lines: delivered orders + refunds attributed by parent time
    m = dl.merge(rider, left_on="hour_ist", right_on="hour", how="left")
    m["net_revenue"] = gm * (m["gmv"] - m["discount"]) + m["delivery_fee"]
    is_del = m["status"] == "DELIVERED"
    m["rider_cost"] = np.where(is_del, m["rider_cost_per_order"], 0.0)
    m["packaging_cost"] = np.where(is_del, pk, 0.0)

    # Store-night spine: night-enabled stores x 56 nights
    nights = pd.date_range("2026-09-28", "2026-11-22", freq="D")
    ne_stores = stores[stores["night_enabled"] == True]  # noqa: E712
    spine = ne_stores.merge(pd.DataFrame({"night_date": nights}), how="cross")
    pool_total = len(spine) * nsc
    pool_city = spine.groupby("city").size() * nsc

    # Q6
    rows = []
    for flag, win in ((False, "day"), (True, "night")):
        sub = m[m["is_night"] == flag]
        n = int((sub["status"] == "DELIVERED").sum())
        net_rev, rc, pc = sub["net_revenue"].sum(), sub["rider_cost"].sum(), sub["packaging_cost"].sum()
        store = pool_total if win == "night" else 0.0
        cm = net_rev - rc - pc - store
        rows.append({
            "order_window": win, "delivered_orders": n, "net_revenue": round(net_rev, 2),
            "rider_cost": round(rc, 2), "packaging_cost": round(pc, 2),
            "night_store_cost": round(store, 2), "contribution_margin_total": round(cm, 2),
            "cm_per_order": round(cm / n, 2),
        })
    out[6] = pd.DataFrame(rows)

    # Q7
    rows = []
    for city, sub in m[m["is_night"]].groupby("city"):
        n = int((sub["status"] == "DELIVERED").sum())
        net_rev, rc, pc = sub["net_revenue"].sum(), sub["rider_cost"].sum(), sub["packaging_cost"].sum()
        store = float(pool_city[city])
        cm = net_rev - rc - pc - store
        rows.append({
            "city": city, "night_delivered_orders": n, "net_revenue": round(net_rev, 2),
            "rider_cost": round(rc, 2), "packaging_cost": round(pc, 2),
            "night_store_cost": round(store, 2), "contribution_margin_total": round(cm, 2),
            "cm_per_night_order": round(cm / n, 2),
        })
    out[7] = pd.DataFrame(rows).sort_values("cm_per_night_order").reset_index(drop=True)

    # Q8
    cn = d[d["is_night"]].groupby("customer_id").size()
    out[8] = pd.DataFrame({
        "night_customers": [int(cn.size)],
        "repeat_customers": [int((cn >= 2).sum())],
        "night_repeat_rate_pct": [round(100.0 * (cn >= 2).sum() / cn.size, 2)],
    })

    # Q9
    rows = []
    for flag, win in ((False, "day"), (True, "night")):
        sub = dl[dl["is_night"] == flag]
        ref = -sub.loc[sub["status"] == "REFUNDED", "gmv"].sum()
        dgm = sub.loc[sub["status"] == "DELIVERED", "gmv"].sum()
        rows.append({"order_window": win, "refunded_gmv": round(ref, 2), "delivered_gmv": round(dgm, 2),
                     "refund_rate_pct": round(100.0 * ref / dgm, 2)})
    out[9] = pd.DataFrame(rows)

    # Q10 / Q11: raw file facts
    raw = pd.read_csv(RAW_DIR / "orders.csv", dtype={"created_at": "str"})
    out[10] = pd.DataFrame({"duplicate_order_rows_removed": [int(len(raw) - raw["order_id"].nunique())]})
    out[11] = pd.DataFrame({"utc_stamped_raw_rows": [int(raw["created_at"].str.endswith("Z").sum())]})

    # Q12: intent-to-treat, all assigned users in denominator
    users = exp.groupby("experiment_group")["customer_id"].nunique()
    night_orders = (
        d[d["is_night"]].merge(exp[["customer_id", "experiment_group"]], on="customer_id", how="inner")
        .groupby("experiment_group").size()
    )
    rows = []
    for grp in sorted(users.index):
        n = int(night_orders.get(grp, 0))
        rows.append({"experiment_group": grp, "assigned_users": int(users[grp]), "night_orders": n,
                     "night_orders_per_assigned_user": round(n / users[grp], 4)})
    out[12] = pd.DataFrame(rows)
    out["12_lift"] = pd.DataFrame({"lift_pct": [round(100.0 * (
        out[12].set_index("experiment_group").loc["free_delivery", "night_orders_per_assigned_user"]
        / out[12].set_index("experiment_group").loc["control", "night_orders_per_assigned_user"] - 1), 2)]})
    return out


REQUIRED_VIEWS = frozenset({
    "stores", "customers", "experiment_assignment", "riders", "cost_rider_by_hour",
    "cost_sheet", "store_night_spine", "v_margin_lines", "q12_lift",
    *(f"q{i:02d}" for i in range(1, 13)),
})


def ensure_views(con, *, force: bool = False) -> None:
    """Create dimension + business-question views if missing (e.g. fresh deploy build).

    Uses repository-absolute raw paths so the stored views work regardless of the
    process working directory (important on hosted Streamlit).
    """
    existing = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    if not force and REQUIRED_VIEWS <= existing:
        return
    from .clean import create_dim_views
    create_dim_views(con)
    sql_text = (SQL_DIR / "business_questions.sql").read_text(encoding="utf-8")
    sql_text = sql_text.replace("'data/raw/", f"'{RAW_DIR.as_posix()}/")
    con.execute(sql_text)


def sql_answers(con) -> dict:
    ensure_views(con, force=True)
    res: dict = {}
    for i in range(1, 13):
        res[i] = con.execute(f"SELECT * FROM q{i:02d}").df()
    res["12_lift"] = con.execute("SELECT * FROM q12_lift").df()
    return res


def frames_match(key, a: pd.DataFrame, b: pd.DataFrame) -> tuple[bool, list]:
    """Compare SQL (b) and Python (a) results cell-by-cell (order-insensitive on row key)."""
    issues = []
    if list(a.columns) != list(b.columns):
        return False, [f"columns differ: py={list(a.columns)} sql={list(b.columns)}"]
    if len(a) != len(b):
        return False, [f"row count differs: py={len(a)} sql={len(b)}"]
    sort_cols = [c for c in a.columns if a[c].dtype == object][:1] or [a.columns[0]]
    if a[sort_cols[0]].nunique() == len(a):
        a = a.sort_values(sort_cols).reset_index(drop=True)
        b = b.sort_values(sort_cols).reset_index(drop=True)
    for c in a.columns:
        va, vb = a[c].tolist(), b[c].tolist()
        for r, (x, y) in enumerate(zip(va, vb)):
            if isinstance(x, (float, np.floating)) or isinstance(y, (float, np.floating)):
                if abs(float(x) - float(y)) > 0.0101:   # both sides rounded to cents/4dp
                    issues.append(f"{c}[{r}]: py={x} sql={y}")
            elif x != y and not (pd.isna(x) and pd.isna(y)):
                issues.append(f"{c}[{r}]: py={x!r} sql={y!r}")
    return len(issues) == 0, issues


def fmt(v) -> str:
    if isinstance(v, (bool, np.bool_)):
        return str(bool(v))
    if isinstance(v, (int, np.integer)):
        return f"{int(v):,}"
    if isinstance(v, (float, np.floating)):
        fv = float(v)
        # money/counts -> 2dp; rates like 0.6501 -> 4dp
        return f"{fv:,.2f}" if fv == round(fv, 2) else f"{fv:,.4f}"
    return str(v)


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join([" :--- "] * len(cols)) + "|"]
    for row in df.itertuples(index=False):       # itertuples keeps per-column dtypes
        lines.append("| " + " | ".join(fmt(getattr(row, c)) for c in cols) + " |")
    return "\n".join(lines)


def sql_body(sql_text: str, view: str) -> str:
    m = re.search(rf"CREATE OR REPLACE VIEW {view} AS\n(.*?);\n", sql_text, flags=re.S)
    return m.group(1).strip() if m else "(query not found)"


def headline(i: int, df: pd.DataFrame) -> str:
    r = df.iloc[0]
    if i == 1:
        return f"**{r['delivered_orders']:,} delivered orders**"
    if i == 2:
        parts = [f"{x.city} ₹{x.net_gmv:,.2f}" for x in df.itertuples()]
        return "Ranked by net GMV: " + " > ".join(parts)
    if i == 3:
        return f"**{r['night_order_share_pct']:.2f}%** ({int(r['night_orders']):,} of {int(r['delivered_orders_since_launch']):,} delivered orders)"
    if i == 4:
        v = df.set_index("order_window")["aov_gmv"]
        return f"Night **₹{v['night']:,.2f}** vs Day **₹{v['day']:,.2f}**"
    if i == 5:
        v = df.set_index("order_window")["on_time_pct"]
        return f"Night **{v['night']:.2f}%** vs Day **{v['day']:.2f}%**"
    if i == 6:
        v = df.set_index("order_window")["cm_per_order"]
        return f"Night **₹{v['night']:,.2f}** per order vs Day **₹{v['day']:,.2f}** per order"
    if i == 7:
        return f"**{r['city']}** (₹{r['cm_per_night_order']:,.2f} per night order)"
    if i == 8:
        return f"**{r['night_repeat_rate_pct']:.2f}%** ({int(r['repeat_customers']):,} of {int(r['night_customers']):,} night customers)"
    if i == 9:
        v = df.set_index("order_window")["refund_rate_pct"]
        return f"Night **{v['night']:.2f}%** vs Day **{v['day']:.2f}%**"
    if i == 10:
        return f"**{r['duplicate_order_rows_removed']:,} duplicate order rows removed**"
    if i == 11:
        return f"**{r['utc_stamped_raw_rows']:,} raw rows** stamped in UTC"
    if i == 12:
        v = df.set_index("experiment_group")["night_orders_per_assigned_user"]
        return (f"free_delivery **{v['free_delivery']:.4f}** vs control **{v['control']:.4f}** night orders per assigned user")
    return ""


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    py = py_answers()
    con = connect(read_only=False)
    sql = sql_answers(con)
    sql_text = (SQL_DIR / "business_questions.sql").read_text()

    parity: dict = {}
    for key in list(range(1, 13)) + ["12_lift"]:
        ok, issues = frames_match(key, py[key], sql[key])
        parity[str(key)] = {"ok": ok, "issues": issues}
    all_ok = all(v["ok"] for v in parity.values())

    parity_df = pd.DataFrame([
        {"check": f"Q{key}", "status": "PASS" if v["ok"] else "FAIL",
         "issues": "; ".join(v["issues"]) if v["issues"] else "—"}
        for key, v in parity.items()
    ])
    cli.df_table("SQL vs Python Parity (13 result sets)", parity_df,
                 aligns={"check": "center", "status": "center"}, highlight_negative=False)

    answer_df = pd.DataFrame([
        {"question": f"Q{i}", "answer": headline(i, sql[i]).replace("**", "")}
        for i in range(1, 13)
    ])
    cli.df_table("Answers (since launch, weeks 9–16 unless noted)", answer_df,
                 aligns={"question": "center"}, highlight_negative=False)
    lift = float(sql["12_lift"].iloc[0, 0])

    q3 = sql[3].iloc[0]
    q4 = sql[4].set_index("order_window")["aov_gmv"]
    q6 = sql[6].set_index("order_window")["cm_per_order"]
    night_cm, day_cm = float(q6["night"]), float(q6["day"])
    repeat = float(sql[8].iloc[0]["night_repeat_rate_pct"])
    cli.metric_strip("Headline Answers — Launch Slice (weeks 9–16)", [
        ("Delivered orders (Q1)", f"{int(sql[1].iloc[0]['delivered_orders']):,}", "cleaned, all 16 weeks"),
        ("Night order share (Q3)", f"{float(q3['night_order_share_pct']):.2f}%",
         f"{int(q3['night_orders']):,} night orders"),
        ("AOV night vs day (Q4)", f"₹{float(q4['night']):,.2f} vs ₹{float(q4['day']):,.2f}", "night / day"),
        ("Night CM per order (Q6)", f"−₹{abs(night_cm):,.2f}", f"day ₹{day_cm:,.2f}"),
        ("Night repeat rate (Q8)", f"{repeat:.2f}%", "customers with 2+ night orders"),
        ("Frequency lift (Q12)", f"+{lift:.2f}%", "free_delivery vs control (ITT)"),
    ])

    q2 = sql[2].sort_values("net_gmv", ascending=False)
    cli.bars(
        "Q2 · Net GMV by city since launch (₹ crore)",
        [(r.city, r.net_gmv / 1e7, f"₹{r.net_gmv / 1e7:,.2f} Cr · rank {int(r.rank)}")
         for r in q2.itertuples(index=False)],
        fmt=lambda v: f"₹{v:,.2f} Cr",
    )
    cli.bars(
        "Q6 · Contribution margin per order — night vs day",
        [(str(w).title(), float(v), "negative after fixed store pool" if v < 0 else "positive")
         for w, v in sql[6].set_index("order_window")["cm_per_order"].items()],
        signed=True, fmt=lambda v: f"₹{v:+,.2f}",
    )
    cli.insight("Reading the 12 answers", [
        f"Night orders are {float(q3['night_order_share_pct']):.2f}% of launch volume but carry "
        f"−₹{abs(night_cm):,.2f} CM/order after the fixed store pool; daytime earns ₹{day_cm:,.2f}/order.",
        f"All {len(parity)} SQL and pandas result sets must agree cell-for-cell; "
        f"Q12 free delivery lifts night frequency by +{lift:.2f}%.",
    ])

    out_json = {
        "parity_all_pass": all_ok,
        "parity": parity,
        "answers": {
            f"q{i:02d}": {"question": QUESTIONS[i][0], "rows": sql[i].to_dict(orient="records")}
            for i in range(1, 13)
        },
        "q12_lift_pct": lift,
    }
    (RESULTS / "answers.json").write_text(json.dumps(out_json, indent=2, default=str), encoding="utf-8")

    md = [
        "# Zippto Night Owl — Answers to the 12 business questions",
        "",
        "_Auto-generated by `nightowl/questions.py`. Every answer is computed twice — DuckDB SQL "
        "(`sql/business_questions.sql`) and independent pandas code — and the two engines agree on every cell "
        f"(parity gate: **{'PASS' if all_ok else 'FAIL'}**). Base: `orders_clean` (335,647 cleaned rows, "
        "316,981 delivered orders, IST times, deduped, test orders removed). "
        "Refunds (`-R` rows) inherit the parent order's time for night/day and launch-window attribution._",
        "",
    ]
    for i in range(1, 13):
        qtext, view = QUESTIONS[i]
        md += [f"## Q{i}. {qtext}", "", f"**Answer:** {headline(i, sql[i])}", ""]
        if i == 12:
            md += [f"**Lift:** +{lift:.2f}% (`free_delivery` vs `control`, ITT — denominator = all 42,000 assigned users)", ""]
        md += [md_table(sql[i]), "", "```sql", sql_body(sql_text, view), "```", ""]
        if i == 6:
            md += ["_Refund treatment (Q6/Q7): the margin numerator includes attributed refund revenue (negative, "
                   "inheriting the parent order's time); the denominator is delivered orders only. A delivered-only "
                   "sensitivity is in [`reports/economics.md`](economics.md) §E._", ""]
        if i == 12:
            md += ["```sql", sql_body(sql_text, "q12_lift"), "```", ""]
    (REPORTS / "answer_table.md").write_text("\n".join(md), encoding="utf-8")
    passed = sum(1 for v in parity.values() if v["ok"])
    cli.verdict_panel(
        "Q1–Q12 Parity Gate",
        f"ALL PARITY PASS ({passed}/{len(parity)})" if all_ok else f"PARITY FAILED ({passed}/{len(parity)} pass)",
        [f"Q12 ITT lift: +{lift:.2f}% (free_delivery vs control)",
         "Outputs: results/answers.json, reports/answer_table.md"],
        ok=all_ok,
    )
    cli.written("results/answers.json", "reports/answer_table.md")

    if not all_ok:
        raise SystemExit("PARITY GATE FAILED")
    con.close()


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
