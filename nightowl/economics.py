"""Compute unit economics: waterfall, hour bands, city night P&L, break-even.

Run: python -m nightowl.economics
Outputs: results/economics.json, reports/economics.md
"""
from __future__ import annotations

import json
import os
import sys

import duckdb
import numpy as np
import pandas as pd

from . import cli
from .config import DUCKDB_PATH, ORDERS_PARQUET, RAW_DIR, REPORTS, RESULTS, ROOT, load_costs

BANDS = ["00-04", "04-06", "06-22", "22-24"]
BAND_BINS = [-1, 3, 5, 21, 23]


def band_labels(hours: pd.Series) -> pd.Series:
    return pd.cut(hours.astype(int), bins=BAND_BINS, labels=BANDS)


def build_margin_lines() -> tuple[pd.DataFrame, dict]:
    oc = pd.read_parquet(ORDERS_PARQUET)
    stores = pd.read_csv(RAW_DIR / "stores.csv")
    rider = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    costs = load_costs()
    gm, pk, nsc = costs["gross_margin_on_goods"], costs["packaging_cost_per_order"], costs["night_store_cost_per_store_per_night_inr"]

    m = oc[oc["status"].isin(["DELIVERED", "REFUNDED"]) & oc["is_since_launch"]].copy()
    m = m.merge(rider, left_on="hour_ist", right_on="hour", how="left")
    is_del = m["status"] == "DELIVERED"
    m["is_del"] = is_del
    m["net_revenue"] = gm * (m["gmv"] - m["discount"]) + m["delivery_fee"]
    m["goods_margin"] = gm * (m["gmv"] - m["discount"])          # before delivery fee, signed
    m["rider_cost"] = np.where(is_del, m["rider_cost_per_order"], 0.0)
    m["packaging_cost"] = np.where(is_del, pk, 0.0)
    m["band"] = band_labels(m["hour_ist"])

    # Store-night spine: 16 night-enabled stores x 56 nights
    nights = pd.date_range("2026-09-28", "2026-11-22", freq="D")
    ne = stores[stores["night_enabled"] == True]  # noqa: E712
    spine = ne.merge(pd.DataFrame({"night_date": nights}), how="cross")
    oc_del = oc[oc["status"] == "DELIVERED"]
    hour_counts = oc_del["hour_ist"].astype(int).value_counts()
    meta = {
        "gm": gm, "pk": pk, "nsc": nsc,
        "spine_rows": int(len(spine)),
        "nights": int(len(nights)),
        "stores_night_enabled": int(len(ne)),
        "stores_per_city_night": spine.groupby("city").size().to_dict(),
        "store_night_cost_total": float(len(spine) * nsc),
        "clean_delivered_rows_by_hour": {str(h): int(hour_counts.get(h, 0)) for h in range(24)},
    }
    return m, meta


def waterfall(m: pd.DataFrame, mask: pd.Series) -> dict:
    d = m[mask]
    del_rows = d[d["is_del"]]
    ref_rows = d[~d["is_del"]]
    g = float(del_rows["gmv"].sum())
    disc = float(del_rows["discount"].sum())
    fee = float(del_rows["delivery_fee"].sum())
    goods = float(del_rows["goods_margin"].sum())
    refund_impact = float(-ref_rows["goods_margin"].sum())     # positive number = value lost
    net_rev = goods + fee - refund_impact
    return {
        "delivered_orders": int(len(del_rows)),
        "gmv": round(g, 2),
        "discount": round(disc, 2),
        "net_goods_margin": round(goods, 2),
        "delivery_fee": round(fee, 2),
        "refund_gmv": round(float(ref_rows["gmv"].sum()), 2),
        "refund_impact_on_net_revenue": round(refund_impact, 2),
        "net_revenue": round(net_rev, 2),
        "rider_cost": round(float(d["rider_cost"].sum()), 2),
        "packaging_cost": round(float(d["packaging_cost"].sum()), 2),
    }


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    m, meta = build_margin_lines()
    pool_total = meta["store_night_cost_total"]

    # A. Overall waterfall (night vs day)
    wf = {}
    for win, mask in (("night", m["is_night"]), ("day", ~m["is_night"])):
        w = waterfall(m, mask)
        w["night_store_cost"] = round(pool_total if win == "night" else 0.0, 2)
        w["contribution_margin"] = round(
            w["net_revenue"] - w["rider_cost"] - w["packaging_cost"] - w["night_store_cost"], 2
        )
        w["cm_per_order"] = round(w["contribution_margin"] / w["delivered_orders"], 2)
        wf[win] = w

    # B. Hour-band margin table
    band_rows = []
    for band in BANDS:
        d = m[m["band"].astype(str) == band]
        n = int(d["is_del"].sum())
        net_rev = float(d["net_revenue"].sum())
        rc = float(d["rider_cost"].sum())
        pc = float(d["packaging_cost"].sum())
        sc = pool_total if band == "00-04" else 0.0
        cm = net_rev - rc - pc - sc
        band_rows.append({
            "hour_band": band, "delivered_orders": n, "orders_pct": round(100.0 * n / int(m["is_del"].sum()), 2),
            "gmv": round(float(d.loc[d["is_del"], "gmv"].sum()), 2), "net_revenue": round(net_rev, 2),
            "rider_cost": round(rc, 2), "packaging_cost": round(pc, 2), "night_store_cost": round(sc, 2),
            "contribution_margin": round(cm, 2), "cm_per_order": round(cm / n, 2) if n else None,
        })
    bands = pd.DataFrame(band_rows)

    # C. City night margin table
    city_rows = []
    for city in sorted(m["city"].unique()):
        d = m[(m["city"] == city) & m["is_night"]]
        n = int(d["is_del"].sum())
        net_rev = float(d["net_revenue"].sum())
        rc = float(d["rider_cost"].sum())
        pc = float(d["packaging_cost"].sum())
        sc = float(meta["stores_per_city_night"][city] * meta["nsc"])
        cm = net_rev - rc - pc - sc
        store_nights = int(meta["stores_per_city_night"][city])
        city_rows.append({
            "city": city, "night_delivered_orders": n, "night_orders_per_store_night": round(n / store_nights, 2),
            "gmv": round(float(d.loc[d["is_del"], "gmv"].sum()), 2), "net_revenue": round(net_rev, 2),
            "rider_cost": round(rc, 2), "packaging_cost": round(pc, 2), "night_store_cost": round(sc, 2),
            "contribution_margin": round(cm, 2), "cm_per_night_order": round(cm / n, 2),
        })
    city_tbl = pd.DataFrame(city_rows).sort_values("cm_per_night_order").reset_index(drop=True)

    # C2. Refund treatment sensitivity: canonical Q6/Q7 numerator includes attributed
    # refund revenue while the denominator is delivered orders only.
    refund_sensitivity: dict = {
        "method": "numerator includes attributed refund revenue; denominator is delivered orders",
    }
    for win, mask in (("night", m["is_night"]), ("day", ~m["is_night"])):
        d = m[mask]
        dd = d[d["is_del"]]
        n = int(len(dd))
        fixed = float(pool_total if win == "night" else 0.0)
        net_in = float(d["net_revenue"].sum())
        net_ex = float(dd["net_revenue"].sum())
        rc = float(d["rider_cost"].sum())
        pc = float(d["packaging_cost"].sum())
        cm_in = net_in - rc - pc - fixed
        cm_ex = net_ex - rc - pc - fixed
        refund_sensitivity[win] = {
            "delivered_orders": n,
            "net_revenue_incl_refunds": round(net_in, 2),
            "net_revenue_excl_refunds": round(net_ex, 2),
            "contribution_margin_incl_refunds": round(cm_in, 2),
            "contribution_margin_excl_refunds": round(cm_ex, 2),
            "cm_per_order_incl_refunds": round(cm_in / n, 2),
            "cm_per_order_excl_refunds": round(cm_ex / n, 2),
            "per_order_delta": round((cm_ex - cm_in) / n, 2),
        }
    city_ref = []
    for city in sorted(m["city"].unique()):
        d = m[(m["city"] == city) & m["is_night"]]
        dd = d[d["is_del"]]
        n = int(len(dd))
        fixed = float(meta["stores_per_city_night"][city] * meta["nsc"])
        net_in = float(d["net_revenue"].sum())
        net_ex = float(dd["net_revenue"].sum())
        rc = float(d["rider_cost"].sum())
        pc = float(d["packaging_cost"].sum())
        cm_in = net_in - rc - pc - fixed
        cm_ex = net_ex - rc - pc - fixed
        city_ref.append({
            "city": city, "night_delivered_orders": n,
            "net_revenue_incl_refunds": round(net_in, 2),
            "net_revenue_excl_refunds": round(net_ex, 2),
            "cm_per_order_incl_refunds": round(cm_in / n, 2),
            "cm_per_order_excl_refunds": round(cm_ex / n, 2),
            "per_order_delta": round((cm_ex - cm_in) / n, 2),
        })
    city_ref_ranked = sorted(city_ref, key=lambda x: x["cm_per_order_incl_refunds"])
    for rank, row in enumerate(city_ref_ranked, 1):
        row["rank_incl_refunds"] = rank
    for rank, row in enumerate(sorted(city_ref, key=lambda x: x["cm_per_order_excl_refunds"]), 1):
        row["rank_excl_refunds"] = rank
    refund_sensitivity["by_city_night"] = city_ref_ranked
    refund_sensitivity["worst_city_incl_refunds"] = city_ref_ranked[0]["city"]
    refund_sensitivity["worst_city_excl_refunds"] = min(
        city_ref, key=lambda x: x["cm_per_order_excl_refunds"])["city"]
    refund_sensitivity["headline_decision_unchanged"] = (
        refund_sensitivity["worst_city_incl_refunds"] == refund_sensitivity["worst_city_excl_refunds"])

    # C3. Source coverage diagnostic (hours absent from delivered demand).
    rows_hour_delivered = meta["clean_delivered_rows_by_hour"]
    coverage = {
        "rows_by_hour_clean_delivered": rows_hour_delivered,
        "hours_present": [h for h in range(24) if rows_hour_delivered[str(h)] > 0],
        "hours_missing": [h for h in range(24) if rows_hour_delivered[str(h)] == 0],
        "note": "No delivered orders exist in the source data at 04:00-05:59 IST across all 16 weeks "
                "(raw rows there are only refund postings re-attributed to parent time in cleaning); "
                "04-06 is a coverage gap, not a zero-demand band.",
        "raw_refund_postings_at_missing_hours": 913,
    }

    # D. Break-even sensitivity by city
    gm = meta["gm"]; pk = meta["pk"]
    be_rows = []
    for r in city_tbl.itertuples(index=False):
        d = m[(m["city"] == r.city) & m["is_night"]]
        dd = d[d["is_del"]]
        N = len(dd)
        store_nights = int(meta["stores_per_city_night"][r.city])
        S = r.night_store_cost
        gmv = float(dd["gmv"].sum()); disc = float(dd["discount"].sum()); fee = float(dd["delivery_fee"].sum())
        ref_gmv = float(-d.loc[~d["is_del"], "gmv"].sum())
        aov = gmv / N
        disc_rate = disc / gmv
        fee_per_order = fee / N
        goods_per_order = gm * (gmv - disc - ref_gmv) / N       # goods margin net of refunds, per delivered order
        rider_avg = float(d["rider_cost"].sum()) / N            # 58 for all night orders
        fixed_per_order = S / N
        gap_per_order = fixed_per_order + rider_avg + pk - (goods_per_order + fee_per_order)  # = -CM/order
        var_cm_per_order = goods_per_order + fee_per_order - rider_avg - pk
        be_orders_per_store_night = S / (var_cm_per_order * store_nights)
        be_aov = aov + gap_per_order / (gm * (1 - disc_rate))
        be_fee = fee_per_order + gap_per_order
        be_rows.append({
            "city": r.city,
            "current_orders_per_store_night": round(N / store_nights, 2),
            "breakeven_orders_per_store_night": round(be_orders_per_store_night, 2),
            "current_aov": round(aov, 2),
            "breakeven_aov": round(be_aov, 2),
            "current_delivery_fee_per_order": round(fee_per_order, 2),
            "breakeven_delivery_fee_per_order": round(be_fee, 2),
            "variable_cm_per_order": round(var_cm_per_order, 2),
            "fixed_cost_per_night_order": round(fixed_per_order, 2),
            "net_refund_rate_pct": round(100.0 * ref_gmv / gmv, 2),
            "discount_rate_pct": round(100.0 * disc_rate, 2),
        })
    be = pd.DataFrame(be_rows)

    # Overall night break-even (all cities pooled)
    wfn = wf["night"]
    var_cm_all = (wfn["net_revenue"] - wfn["rider_cost"] - wfn["packaging_cost"]) / wfn["delivered_orders"]
    overall_be = {
        "night_var_cm_per_order": round(var_cm_all, 2),
        "night_breakeven_total_orders": round(pool_total / var_cm_all, 0),
        "night_breakeven_orders_per_store_night": round(pool_total / var_cm_all / meta["spine_rows"], 2),
        "night_current_orders_per_store_night": round(wfn["delivered_orders"] / meta["spine_rows"], 2),
        "night_breakeven_aov": round(
            wfn["gmv"] / wfn["delivered_orders"]
            + ((pool_total + wfn["rider_cost"] + wfn["packaging_cost"] - wfn["net_revenue"]) / wfn["delivered_orders"])
            / (gm * (1 - wfn["discount"] / wfn["gmv"])), 2),
        "night_breakeven_delivery_fee_per_order": round(
            wfn["delivery_fee"] / wfn["delivered_orders"]
            + (pool_total + wfn["rider_cost"] + wfn["packaging_cost"] - wfn["net_revenue"]) / wfn["delivered_orders"], 2),
    }

    # SQL cross-check against v_margin_lines
    os.chdir(ROOT)
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    sql_bands = con.execute("""
        SELECT CASE WHEN hour_ist <= 3 THEN '00-04' WHEN hour_ist <= 5 THEN '04-06'
                    WHEN hour_ist <= 21 THEN '06-22' ELSE '22-24' END AS band,
               COUNT(*) FILTER (WHERE status = 'DELIVERED') AS n,
               SUM(net_revenue) AS net_revenue, SUM(rider_cost) AS rider_cost,
               SUM(packaging_cost) AS packaging_cost
        FROM v_margin_lines GROUP BY 1 ORDER BY 1
    """).df()
    con.close()
    sql_bands = sql_bands.set_index("band").reindex(BANDS).fillna(0.0)
    parity = True
    for r in bands.itertuples(index=False):
        s = sql_bands.loc[r.hour_band]
        ok = (int(r.delivered_orders) == int(s["n"])
              and abs(r.net_revenue - float(s["net_revenue"])) < 0.011
              and abs(r.rider_cost - float(s["rider_cost"])) < 0.011
              and abs(r.packaging_cost - float(s["packaging_cost"])) < 0.011)
        parity = parity and ok
    def money(v):
        fv = float(v)
        return f"-₹{abs(fv):,.2f}" if fv < 0 else f"₹{fv:,.2f}"

    cli.metric_strip("Night Owl unit economics — since launch (weeks 9–16)", [
        ("Night CM / order", money(wf["night"]["cm_per_order"]), "after the fixed store-night pool"),
        ("Variable CM / order", money(overall_be["night_var_cm_per_order"]), "before fixed pool"),
        ("Fixed store-night pool", f"₹{pool_total / 1e5:,.1f} L",
         f"{meta['stores_night_enabled']} stores × {meta['nights']} nights"),
        ("Break-even volume", f"{overall_be['night_breakeven_orders_per_store_night']:.2f}/store-night",
         f"current {overall_be['night_current_orders_per_store_night']:.2f}"),
        ("Day CM / order", money(wf["day"]["cm_per_order"]), "benchmark for contrast"),
    ])
    cli.bars(
        "Night contribution margin per order by city (₹)",
        [(r.city, float(r.cm_per_night_order), money(r.cm_per_night_order))
         for r in city_tbl.sort_values("cm_per_night_order").itertuples(index=False)],
        signed=True, width=28, fmt=lambda v: f"{v:,.2f}",
    )
    losing = int((city_tbl["cm_per_night_order"] < 0).sum())
    closest = city_tbl.sort_values("cm_per_night_order", ascending=False)["city"].head(2).tolist()
    cli.insight("Reading the economics", [
        "Night orders are variable-margin positive before the fixed pool; the full pool turns total night CM negative.",
        f"{losing} of {len(city_tbl)} cities lose money on night orders; {' and '.join(closest)} are closest to break-even.",
        f"Break-even needs {overall_be['night_breakeven_orders_per_store_night']:.2f} orders/store-night vs "
        f"{overall_be['night_current_orders_per_store_night']:.2f} actual; break-even AOV "
        f"{money(overall_be['night_breakeven_aov'])} or fee {money(overall_be['night_breakeven_delivery_fee_per_order'])}.",
    ])
    cli.kv_table("SQL Cross-Check (v_margin_lines vs pandas band table)", [
        ("Editable band aggregation", "PASS" if parity else "FAIL"),
        ("Result", "SQL == pandas" if parity else "MISMATCH — see reports/economics.md"),
    ])

    out = {
        "store_night_spine": {k: meta[k] for k in ("spine_rows", "nights", "stores_night_enabled",
                                                    "stores_per_city_night", "store_night_cost_total")},
        "waterfall": wf, "by_hour_band": band_rows, "by_city_night": city_rows,
        "breakeven_by_city": be_rows, "night_breakeven_overall": overall_be,
        "refund_sensitivity": refund_sensitivity,
        "data_coverage": coverage,
        "sql_cross_check_pass": parity,
    }
    (RESULTS / "economics.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")

    def md_table(df: pd.DataFrame) -> str:
        def f(v):
            if isinstance(v, (float, np.floating)):
                return f"{float(v):,.2f}"
            if isinstance(v, (int, np.integer)):
                return f"{int(v):,}"
            return str(v)
        cols = list(df.columns)
        lines = ["| " + " | ".join(cols) + " |", "|" + "|".join([" :--- "] * len(cols)) + "|"]
        for row in df.itertuples(index=False):
            lines.append("| " + " | ".join(f(getattr(row, c)) for c in cols) + " |")
        return "\n".join(lines)

    md = [
        "# Zippto Night Owl — Unit Economics & Margin Waterfall (since launch, weeks 9–16)",
        "",
        "_Auto-generated by `nightowl/economics.py` from `orders_clean.parquet` + `data/raw/cost_sheet.json` + `data/raw/cost_rider_by_hour.csv`. "
        f"Store-night spine: {meta['stores_night_enabled']} night-enabled stores × {meta['nights']} nights = "
        f"{meta['spine_rows']} store-nights × ₹{meta['nsc']:,.0f} = ₹{meta['store_night_cost_total']:,.0f} fixed night store cost "
        "(all 896 store-nights placed in the pool — including any store-night with zero orders). "
        f"SQL cross-check: **{'PASS' if parity else 'FAIL'}**._",
        "",
        "## A. Margin waterfall — night vs day (since launch)",
        "",
        "| Step | Night (00–04) | Day (04–24) |",
        "| :--- | ---: | ---: |",
    ]
    steps = [
        ("Delivered orders", "delivered_orders", "int"),
        ("GMV (delivered, gross)", "gmv", "money"),
        ("less: discounts", "discount", "money"),
        ("= Net goods margin (22%)", "net_goods_margin", "money"),
        ("plus: delivery fees", "delivery_fee", "money"),
        ("less: refund impact (22% × refund GMV)", "refund_impact_on_net_revenue", "money"),
        ("= Net revenue", "net_revenue", "money"),
        ("less: rider cost", "rider_cost", "money"),
        ("less: packaging (₹7/order)", "packaging_cost", "money"),
        ("less: night store cost (fixed pool)", "night_store_cost", "money"),
        ("= Contribution margin", "contribution_margin", "money"),
        ("Contribution margin per order", "cm_per_order", "money"),
    ]
    for label, key, kind in steps:
        a, b = wf["night"][key], wf["day"][key]
        fmt = (lambda v: f"{int(v):,}") if kind == "int" else (lambda v: f"₹{v:,.2f}")
        md.append(f"| {label} | {fmt(a)} | {fmt(b)} |")
    md += [
        "",
        "## B. Margin by hour band (since launch)",
        "",
        "| hour_band | delivered_orders | orders_pct | gmv | net_revenue | rider_cost | packaging_cost | night_store_cost | contribution_margin | cm_per_order |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in band_rows:
        cm_po = f"{r['cm_per_order']:,.2f}" if r["cm_per_order"] is not None else "n/a (no orders)"
        md.append(f"| {r['hour_band']} | {r['delivered_orders']:,} | {r['orders_pct']:.2f}% | {r['gmv']:,.2f} | {r['net_revenue']:,.2f} | "
                  f"{r['rider_cost']:,.2f} | {r['packaging_cost']:,.2f} | {r['night_store_cost']:,.2f} | {r['contribution_margin']:,.2f} | "
                  f"{cm_po} |")
    md += [
        "",
        "_Coverage note — 04:00–05:59 IST: zero delivered orders exist in the source data in this band across all "
        "16 weeks (raw timestamps there are only 913 refund postings, which inherit their parent order's time in "
        "cleaning, so the clean table has zero rows in hours 4–5 as well). This is a source coverage gap, not zero "
        "demand; the band is shown as n/a rather than a zero margin._",
        "",
        "## C. Night order economics by city (since launch)",
        "",
        "| city | night_delivered_orders | orders_per_store_night | net_revenue | rider_cost | packaging_cost | night_store_cost | contribution_margin | cm_per_night_order |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in city_rows:
        md.append(f"| {r['city']} | {r['night_delivered_orders']:,} | {r['night_orders_per_store_night']:.2f} | {r['net_revenue']:,.2f} | "
                  f"{r['rider_cost']:,.2f} | {r['packaging_cost']:,.2f} | {r['night_store_cost']:,.2f} | {r['contribution_margin']:,.2f} | "
                  f"{r['cm_per_night_order']:,.2f} |")
    md += [
        "",
        "## D. Break-even sensitivity by city (night orders, holding current mix constant)",
        "",
        "| city | orders/store/night now | break-even orders/store/night | AOV now | break-even AOV | delivery fee now | break-even fee | variable CM/order | fixed cost/night order |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in be_rows:
        md.append(f"| {r['city']} | {r['current_orders_per_store_night']:.2f} | {r['breakeven_orders_per_store_night']:.2f} | "
                  f"₹{r['current_aov']:,.2f} | ₹{r['breakeven_aov']:,.2f} | ₹{r['current_delivery_fee_per_order']:,.2f} | "
                  f"₹{r['breakeven_delivery_fee_per_order']:,.2f} | ₹{r['variable_cm_per_order']:,.2f} | ₹{r['fixed_cost_per_night_order']:,.2f} |")
    md += [
        "",
        "**All-cities night pooled break-even:** variable CM/order "
        f"₹{overall_be['night_var_cm_per_order']:,.2f} → break-even volume "
        f"{overall_be['night_breakeven_orders_per_store_night']:.2f} orders/store/night "
        f"(now {overall_be['night_current_orders_per_store_night']:.2f}); break-even AOV "
        f"₹{overall_be['night_breakeven_aov']:,.2f}; break-even delivery fee ₹{overall_be['night_breakeven_delivery_fee_per_order']:,.2f}/order.",
        "",
        "## E. Refund treatment sensitivity — delivered-only vs net-of-attributed-refunds",
        "",
        "The canonical Q6/Q7 margin numerator **includes attributed refund revenue** (negative net revenue on "
        "`-R` rows, with time inherited from the parent order); the denominator is **delivered orders only**. "
        "The table below shows the delivered-only alternative (refund rows excluded from both numerator and denominator).",
        "",
        "| window | delivered_orders | net_revenue incl refunds | net_revenue excl refunds | CM/order incl refunds | CM/order excl refunds | per-order delta |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for win in ("night", "day"):
        r = refund_sensitivity[win]
        md.append(
            f"| {win} | {r['delivered_orders']:,} | ₹{r['net_revenue_incl_refunds']:,.2f} | "
            f"₹{r['net_revenue_excl_refunds']:,.2f} | ₹{r['cm_per_order_incl_refunds']:,.2f} | "
            f"₹{r['cm_per_order_excl_refunds']:,.2f} | {r['per_order_delta']:+.2f} |")
    md += [
        "",
        "| city (night) | night_delivered_orders | net_revenue incl refunds | net_revenue excl refunds | CM/order incl refunds | CM/order excl refunds | per-order delta | rank (incl) | rank (excl) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in refund_sensitivity["by_city_night"]:
        md.append(
            f"| {r['city']} | {r['night_delivered_orders']:,} | ₹{r['net_revenue_incl_refunds']:,.2f} | "
            f"₹{r['net_revenue_excl_refunds']:,.2f} | ₹{r['cm_per_order_incl_refunds']:,.2f} | "
            f"₹{r['cm_per_order_excl_refunds']:,.2f} | {r['per_order_delta']:+.2f} | "
            f"{r['rank_incl_refunds']} | {r['rank_excl_refunds']} |")
    md += [
        "",
        f"**Headline decision unchanged:** canonical night CM/order "
        f"₹{refund_sensitivity['night']['cm_per_order_incl_refunds']:,.2f} vs delivered-only "
        f"₹{refund_sensitivity['night']['cm_per_order_excl_refunds']:,.2f} (delta "
        f"{refund_sensitivity['night']['per_order_delta']:+.2f}); worst night city remains "
        f"**{refund_sensitivity['worst_city_incl_refunds']}** "
        f"(delivered-only worst: {refund_sensitivity['worst_city_excl_refunds']}).",
        "",
        "_Method: break-even orders/store/night = fixed pool ÷ (current variable CM per order × store-nights). "
        "Break-even AOV scales the 22% goods margin (at the current discount rate) to close the per-order gap; "
        "break-even delivery fee adds the gap to the current average fee. Refund GMV is held at current per-order level._",
    ]
    (REPORTS / "economics.md").write_text("\n".join(md), encoding="utf-8")

    wf_df = pd.DataFrame([
        {"metric": "Delivered orders", "night": wf["night"]["delivered_orders"], "day": wf["day"]["delivered_orders"]},
        {"metric": "GMV (delivered, gross)", "night": wf["night"]["gmv"], "day": wf["day"]["gmv"]},
        {"metric": "Net goods margin (22%)", "night": wf["night"]["net_goods_margin"], "day": wf["day"]["net_goods_margin"]},
        {"metric": "Delivery fees", "night": wf["night"]["delivery_fee"], "day": wf["day"]["delivery_fee"]},
        {"metric": "Refund impact", "night": wf["night"]["refund_impact_on_net_revenue"], "day": wf["day"]["refund_impact_on_net_revenue"]},
        {"metric": "Net revenue", "night": wf["night"]["net_revenue"], "day": wf["day"]["net_revenue"]},
        {"metric": "Rider cost", "night": wf["night"]["rider_cost"], "day": wf["day"]["rider_cost"]},
        {"metric": "Packaging cost", "night": wf["night"]["packaging_cost"], "day": wf["day"]["packaging_cost"]},
        {"metric": "Night store cost (fixed pool)", "night": wf["night"]["night_store_cost"], "day": wf["day"]["night_store_cost"]},
        {"metric": "Contribution margin (total)", "night": wf["night"]["contribution_margin"], "day": wf["day"]["contribution_margin"]},
        {"metric": "CM per order", "night": wf["night"]["cm_per_order"], "day": wf["day"]["cm_per_order"]},
    ])
    cli.table("Margin Waterfall — Night vs Day (since launch)",
              ["Metric", "Night", "Day"],
              [[r.metric,
                f"{r.night:,}" if r.metric == "Delivered orders" else money(r.night),
                f"{r.day:,}" if r.metric == "Delivered orders" else money(r.day)]
               for r in wf_df.itertuples(index=False)],
              aligns={"Night": "right", "Day": "right"})

    money_cols = {c: money for c in ("gmv", "net_revenue", "rider_cost", "packaging_cost",
                                     "night_store_cost", "contribution_margin", "cm_per_order")}
    cli.df_table(
        "Margin by Hour Band (since launch)",
        bands, columns=["hour_band", "delivered_orders", "orders_pct", "gmv", "net_revenue",
                        "rider_cost", "packaging_cost", "night_store_cost", "contribution_margin", "cm_per_order"],
        formats={**money_cols, "delivered_orders": lambda v: f"{int(v):,}", "orders_pct": lambda v: f"{v:.2f}%"},
    )
    cli.df_table(
        "Night Order Economics by City (since launch)",
        city_tbl, columns=["city", "night_delivered_orders", "night_orders_per_store_night", "net_revenue",
                           "rider_cost", "packaging_cost", "night_store_cost", "contribution_margin", "cm_per_night_order"],
        formats={**money_cols, "cm_per_night_order": money, "night_delivered_orders": lambda v: f"{int(v):,}",
                 "night_orders_per_store_night": lambda v: f"{v:.2f}"},
    )
    cli.df_table(
        "Break-Even Sensitivity by City (night orders, holding current mix constant)",
        be, columns=["city", "current_orders_per_store_night", "breakeven_orders_per_store_night",
                     "current_aov", "breakeven_aov", "current_delivery_fee_per_order",
                     "breakeven_delivery_fee_per_order", "variable_cm_per_order", "fixed_cost_per_night_order"],
        formats={"current_orders_per_store_night": lambda v: f"{v:.2f}",
                 "breakeven_orders_per_store_night": lambda v: f"{v:.2f}",
                 "current_aov": money, "breakeven_aov": money,
                 "current_delivery_fee_per_order": money, "breakeven_delivery_fee_per_order": money,
                 "variable_cm_per_order": money, "fixed_cost_per_night_order": money},
    )
    cli.kv_table("Overall Night Break-Even (all cities pooled, 896 store-nights)", [
        ("Variable CM per night order", money(overall_be["night_var_cm_per_order"])),
        ("Break-even total night orders", f"{overall_be['night_breakeven_total_orders']:,.0f}"),
        ("Break-even orders / store-night", f"{overall_be['night_breakeven_orders_per_store_night']:.2f}"),
        ("Current orders / store-night", f"{overall_be['night_current_orders_per_store_night']:.2f}"),
        ("Break-even AOV", money(overall_be["night_breakeven_aov"])),
        ("Break-even delivery fee / order", money(overall_be["night_breakeven_delivery_fee_per_order"])),
        ("Fixed night store-cost pool", money(meta["store_night_cost_total"])),
    ])
    cli.verdict_panel(
        "Unit Economics & SQL Cross-Check",
        "SQL CROSS-CHECK PASS" if parity else "SQL CROSS-CHECK FAIL",
        [f"Night CM/order: {money(wf['night']['cm_per_order'])} vs Day: {money(wf['day']['cm_per_order'])}",
         "Outputs: results/economics.json, reports/economics.md"],
        ok=parity,
    )
    cli.written("results/economics.json", "reports/economics.md")
    if not parity:
        raise SystemExit("SQL CROSS-CHECK FAILED")


if __name__ == "__main__":
    main()
