"""Overview tab: live KPIs, weekly brushing, margin waterfall, CFO simulator, city detail, and Q1–Q12 browser."""
from __future__ import annotations

from html import escape as html_escape

import altair as alt
import pandas as pd
import streamlit as st

from app.charts import answer_column_config, question_chart
from app.data import (
    CITY_COLORS,
    CITY_ORDER,
    DAY,
    NEG,
    NEUTRAL,
    NIGHT,
    POS,
    chart_theme,
    city_daily_cached,
    filtered_unit_economics_cached,
    kpis_cached,
    money_text,
    pct_text,
    repeat_cached,
    unit_scope_cached,
    weekly_metrics_cached,
)
from app.nl2sql_ui import QUESTION_SQL
from nightowl.dashboard_ui import (
    CITY_OPTIONS,
    FULLY_LOADED_CM_HELP,
    INTEGER_LABELS,
    VARIABLE_CM_HELP,
    brushed_weeks,
    clamped_weeks,
    coverage_gap_notice,
    question_ids,
    question_label,
    relabel_answers,
    scope_badge,
    selected_city,
    waterfall_steps,
)
from nightowl.simulator import PRESETS, simulate_footprint


def _apply_brushed_weeks(lo: float, hi: float) -> None:
    st.session_state["filter_weeks"] = clamped_weeks(lo, hi)


def _reset_city() -> None:
    st.session_state["filter_city"] = "All"
    st.session_state.pop("_last_city_pick", None)
    st.session_state.pop("city_trend_chart", None)


def _render_live_kpis(
    city: str,
    weeks: tuple[int, int],
    band: str | None,
    band_label: str,
    group: str,
    db_mtime: float,
) -> pd.DataFrame:
    """Render the live-filtered KPI grid and fixed-pool allocation caption."""
    st.subheader("Live KPIs")
    k = kpis_cached(city, weeks, band, group, db_mtime)
    fed = filtered_unit_economics_cached(city, weeks, band, group, db_mtime)
    rr = repeat_cached(city, weeks, band, group, False, db_mtime)
    rr_night = repeat_cached(city, weeks, band, group, True, db_mtime)
    scope_meta = unit_scope_cached(city, weeks, band, db_mtime)
    total_delivered = int(fed["delivered_orders"].sum()) if len(fed) else 0
    var_cm_order = float(fed["variable_cm"].sum()) / total_delivered if total_delivered else None
    fully_loaded_cm_order = (
        float(fed["fully_loaded_cm"].sum()) / total_delivered if total_delivered else None
    )
    st.markdown(
        f"<div class='scope-strip'>{scope_badge('live')}"
        f"<span><b>City:</b> {html_escape(str(city))}</span>"
        f"<span><b>Weeks:</b> {weeks[0]}–{weeks[1]}</span>"
        f"<span><b>Hour band:</b> {html_escape(str(band_label))}</span>"
        f"<span><b>Group:</b> {html_escape(str(group))}</span></div>",
        unsafe_allow_html=True,
    )
    gap_notice = coverage_gap_notice(band, total_delivered)
    if gap_notice:
        st.warning(gap_notice)
    st.caption("Live KPIs update with the sidebar slice · hover the ⓘ on a card for its definition.")

    with st.container(key="kpi_row_volume"):
        r1 = st.columns(4, gap="medium")
        r1[0].metric("Delivered orders", f"{int(k['delivered_orders'] or 0):,}",
                     help="Cleaned, delivered orders in the active slice.")
        r1[1].metric("Net GMV", money_text(k["net_gmv"]),
                     help="Delivered GMV plus refund rows (net of refunds).")
        r1[2].metric("AOV", money_text(k["aov"]),
                     help="Average delivered order value (GMV).")
        r1[3].metric("Night share", pct_text(k["night_share_pct"]),
                     help="Night delivered orders (00:00–03:59 IST) as % of delivered orders in the slice.")
    with st.container(key="kpi_row_unit"):
        r2 = st.columns(4, gap="medium")
        r2[0].metric("Variable CM / order", money_text(var_cm_order, 2, signed=True),
                     help=VARIABLE_CM_HELP)
        r2[1].metric("Fully loaded CM / order", money_text(fully_loaded_cm_order, 2, signed=True),
                     help=FULLY_LOADED_CM_HELP)
        r2[2].metric("Repeat rate (slice)", pct_text(rr["repeat_rate_pct"]),
                     help="Customers with 2+ delivered orders of any time of day in the active slice, "
                          "as % of customers with 1+.")
        r2[3].metric("Night repeat rate", pct_text(rr_night["repeat_rate_pct"]),
                     help="Customers with 2+ delivered night orders (00:00–03:59 IST) in the active slice, "
                          "as % of night customers; matches Q8 at default filters.")
    with st.container(key="kpi_row_quality"):
        r3 = st.columns(4, gap="medium")
        r3[0].metric("On-time %", pct_text(k["on_time_pct"]),
                     help="Delivered within promised minutes, as % of delivered orders.")
        r3[1].metric("Refund rate", pct_text(k["refund_rate_pct"]),
                     help="Refunded GMV as % of delivered GMV.")

    if scope_meta["includes_night"]:
        store_nights = int(scope_meta["stores"]) * int(scope_meta["nights"])
        if scope_meta["alloc_denominator_orders"]:
            alloc_caption = (
                f"Fixed night-store pool in slice: {money_text(scope_meta['fixed_pool_scope'])} over "
                f"{store_nights:,} store-nights · allocated at "
                f"{money_text(scope_meta['fixed_cost_per_order'], 2)} per delivered order across all arms."
            )
        else:
            alloc_caption = (
                f"Fixed night-store pool in slice: {money_text(scope_meta['fixed_pool_scope'])} over "
                f"{store_nights:,} store-nights · no delivered orders in scope to allocate."
            )
    else:
        alloc_caption = "Day-only band: the fixed night-store pool is excluded (₹0 allocated)."
    st.caption(alloc_caption)
    return fed


def _render_trends_and_margin(
    city: str,
    weeks: tuple[int, int],
    band: str | None,
    group: str,
    db_mtime: float,
    econ: dict,
) -> None:
    """Render the weekly trend card (with brush selection) and canonical margin waterfall."""
    st.subheader("Trends & margin")
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        with st.container(border=True, key="card_weekly_trend"):
            st.markdown(f"**Weekly trend** &nbsp; {scope_badge('live')}", unsafe_allow_html=True)
            metric = st.segmented_control(
                "Metric", ["Orders", "Net GMV", "Night share %"],
                default="Orders", key="weekly_metric", label_visibility="collapsed",
            ) or "Orders"
            wm = weekly_metrics_cached(city, weeks, band, group, db_mtime)
            if len(wm):
                brush = alt.selection_interval(encodings=["x"], name="brush")
                if metric == "Night share %":
                    cdf = wm[["week_num", "night_share_pct"]].rename(columns={"night_share_pct": "value"})
                    base_ch = alt.Chart(cdf).encode(x=alt.X("week_num:O", title="Week"))
                    chart = base_ch.mark_line(point=alt.OverlayMarkDef(size=55, filled=True), color=NIGHT,
                                              strokeWidth=2.5).encode(
                        y=alt.Y("value:Q", title="Night share %"),
                        tooltip=[alt.Tooltip("week_num:O", title="Week"), alt.Tooltip("value:Q", format=".2f")],
                    ).add_params(brush).properties(height=265)
                else:
                    col_n, col_d = (("night_orders", "day_orders") if metric == "Orders"
                                    else ("night_net_gmv", "day_net_gmv"))
                    long = wm.melt(id_vars="week_num", value_vars=[col_n, col_d],
                                   var_name="window", value_name="value")
                    long["window"] = long["window"].map({col_n: "Night", col_d: "Day"})
                    legend_sel = alt.selection_point(fields=["window"], bind="legend")
                    chart = alt.Chart(long).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
                        x=alt.X("week_num:O", title="Week"),
                        y=alt.Y("value:Q", title=metric),
                        color=alt.Color("window:N", scale=alt.Scale(domain=["Night", "Day"], range=[NIGHT, DAY]),
                                        legend=alt.Legend(title=None, orient="top")),
                        opacity=alt.condition(legend_sel, alt.value(1), alt.value(0.22)),
                        tooltip=[alt.Tooltip("week_num:O", title="Week"), "window",
                                 alt.Tooltip("value:Q", format=",.2f")],
                    ).add_params(legend_sel, brush).properties(height=265)
                event = st.altair_chart(
                    chart_theme(chart), width="stretch", key="weekly_chart",
                    on_select="rerun", selection_mode=["brush"],
                    alt=f"Weekly {metric.lower()} trend across selected weeks",
                )
                rng = brushed_weeks(event)
                if rng:
                    lo_w, hi_w = clamped_weeks(*rng)
                    sub = wm[(wm["week_num"] >= lo_w) & (wm["week_num"] <= hi_w)]
                    if len(sub):
                        st.caption(
                            f"Selected weeks {int(sub['week_num'].min())}–{int(sub['week_num'].max())}: "
                            f"{int(sub[['night_orders', 'day_orders']].to_numpy().sum()):,} orders · "
                            f"net GMV ₹{(sub['night_net_gmv'] + sub['day_net_gmv']).sum():,.0f} · "
                            f"night share {100.0 * sub['night_orders'].sum() / max(1, (sub['night_orders'] + sub['day_orders']).sum()):.2f}%.")
                    st.button(
                        "Apply brushed weeks", key="apply_brushed_weeks",
                        on_click=_apply_brushed_weeks, args=(lo_w, hi_w),
                        icon=":material/date_range:",
                        help=f"Set the sidebar week slider to {lo_w}–{hi_w} and refresh all live slices.",
                    )
                else:
                    st.caption("Drag across weeks to brush a range · click a legend item to isolate it.")
                with st.expander("Weekly data table"):
                    st.dataframe(wm, hide_index=True, width="stretch", alt="Weekly orders, GMV, and night share")
            else:
                st.caption("No delivered orders in this slice.")

    with right:
        with st.container(border=True, key="card_waterfall"):
            wh_l, wh_r = st.columns([1.9, 1], gap="medium", vertical_alignment="bottom")
            wh_l.markdown(
                f"**Margin waterfall** &nbsp; {scope_badge('canonical')}  \n"
                "<span class='inline-hint'>₹ per delivered order · full-sample canonical · "
                "sidebar filters do not apply</span>",
                unsafe_allow_html=True,
            )
            wf = econ.get("waterfall", {})
            if wf:
                with wh_r:
                    wf_mode = st.segmented_control(
                        "Window", ["Night", "Day"],
                        default="Night", key="wf_window", label_visibility="collapsed",
                    ) or "Night"
                w = wf[wf_mode.lower()]
                wdf = pd.DataFrame(waterfall_steps(w))
                labels = ["Net revenue", "Rider", "Packaging", "Store pool", "Net CM"]
                wbase = alt.Chart(wdf).encode(
                    x=alt.X("label:N", sort=labels, title=None,
                            axis=alt.Axis(labelAngle=0, labelLimit=80, labelFontSize=11)))
                wbars = wbase.mark_bar(size=42, cornerRadius=4).encode(
                    y=alt.Y("low:Q", title="₹ per delivered order"), y2="high:Q",
                    color=alt.Color("type:N", scale=alt.Scale(domain=["Revenue", "Cost", "Net CM"],
                                                              range=[NIGHT, NEG, POS]), legend=None),
                    tooltip=[alt.Tooltip("label:N", title="Step"),
                             alt.Tooltip("value:Q", title="₹ / order", format="+,.2f")])
                st.altair_chart(
                    chart_theme(wbars.properties(height=265)), width="stretch",
                    alt=f"{wf_mode} unit-economics margin waterfall per delivered order",
                )
                st.caption("Hover the bars for values · switch Night / Day above.")
                with st.expander("Method & break-even detail"):
                    night_w, day_w = wf["night"], wf["day"]
                    st.markdown(
                        f"- Night **₹{night_w['cm_per_order']:,.2f}** per order "
                        f"(variable ₹{econ['night_breakeven_overall']['night_var_cm_per_order']:,.2f} − fixed pool "
                        f"₹{night_w['night_store_cost']:,.0f}).\n"
                        f"- Day **₹{day_w['cm_per_order']:,.2f}** per order.\n"
                        f"- Break-even **{econ['night_breakeven_overall']['night_breakeven_orders_per_store_night']:.2f}** "
                        f"vs current **{econ['night_breakeven_overall']['night_current_orders_per_store_night']:.2f}** "
                        f"orders/store-night · pool ₹{econ['store_night_spine']['store_night_cost_total']:,.0f} "
                        f"over {econ['store_night_spine']['spine_rows']} store-nights."
                    )


def _render_cfo_simulator(econ: dict) -> None:
    """Render the interactive CFO footprint and pricing what-if simulator."""
    st.markdown(f"### CFO what-if lab &nbsp; {scope_badge('canonical')}", unsafe_allow_html=True)
    st.caption("Sidebar filters do not apply · adjust the footprint and pricing levers against the "
               "canonical full-sample night baseline.")
    ctrl_col, out_col = st.columns([1, 1.25], gap="large")
    with ctrl_col:
        with st.container(border=True, key="card_levers"):
            st.markdown("**Levers**")
            preset = st.pills("Quick presets", list(PRESETS.keys()), selection_mode="single",
                              default="Status Quo (16)", key="cfo_preset")
            preset = preset or "Status Quo (16)"
            seed = PRESETS[preset]
            st.caption("Active night stores per city (0–4)")
            p1, p2 = st.columns(2, gap="medium")
            p3, p4 = st.columns(2, gap="medium")
            stores_input: dict[str, int] = {}
            stores_input["Bengaluru"] = p1.slider("Bengaluru", 0, 4, seed["Bengaluru"], key=f"st_blr_{preset}")
            stores_input["Mumbai"] = p2.slider("Mumbai", 0, 4, seed["Mumbai"], key=f"st_mum_{preset}")
            stores_input["Gurugram"] = p3.slider("Gurugram", 0, 4, seed["Gurugram"], key=f"st_gur_{preset}")
            stores_input["Hyderabad"] = p4.slider("Hyderabad", 0, 4, seed["Hyderabad"], key=f"st_hyd_{preset}")
            st.caption("Pricing & demand")
            s1, s2 = st.columns(2, gap="medium")
            target_aov = s1.slider("Target AOV (₹)", 450, 650, 475, step=5, key="cfo_aov")
            delivery_fee = s2.slider("Delivery fee (₹)", 0.0, 50.0, 11.58, step=0.5, key="cfo_fee")
            retention = st.slider("Demand retention when consolidating (%)", 50, 100, 100, step=5,
                                  key="cfo_ret")

    with out_col:
        if econ.get("by_city_night") and econ.get("breakeven_by_city"):
            sim = simulate_footprint(econ, stores_input, target_aov=target_aov,
                                     delivery_fee=delivery_fee, retention_pct=retention)
            with st.container(key="kpi_row_cfo"):
                m1, m2 = st.columns(2, gap="medium")
                m1.metric("Projected Night CM", money_text(sim["projected_cm"], signed=True),
                          delta=f"{sim['delta_vs_baseline']:+,.0f} vs baseline")
                m2.metric("Projected CM / order", money_text(sim["projected_cm_per_order"], 2, signed=True),
                          delta=f"{sim['projected_cm_per_order'] - sim['baseline_cm_per_order']:+.2f} vs baseline")
                m3, m4 = st.columns(2, gap="medium")
                m3.metric("Fixed store cost saved", money_text(sim["fixed_cost_saved"]),
                          delta=f"active stores: {sim['active_stores']}/16")
                m4.metric("Break-even status", "Profit" if sim["profitable"] else "Loss",
                          delta=f"orders retained: {sim['projected_orders']:,.0f} / {sim['baseline_orders']:,}",
                          delta_color="normal" if sim["profitable"] else "inverse",
                          help="Profit when projected night contribution margin is zero or positive.")
            with st.container(border=True, key="card_cfo_scenario"):
                st.markdown("**Scenario vs baseline**")
                before_after = pd.DataFrame([
                    {"scenario": "Actual baseline", "night_cm": sim["baseline_cm"]},
                    {"scenario": "Simulated lever set", "night_cm": sim["projected_cm"]},
                ])
                ba_chart = alt.Chart(before_after).mark_bar(size=58, cornerRadius=4).encode(
                    x=alt.X("scenario:N", title=None),
                    y=alt.Y("night_cm:Q", title="Night contribution margin (₹)"),
                    color=alt.Color("scenario:N", scale=alt.Scale(
                        domain=["Actual baseline", "Simulated lever set"],
                        range=[NEUTRAL, POS if sim["profitable"] else NEG]), legend=None),
                    tooltip=["scenario", alt.Tooltip("night_cm:Q", format=",.2f")],
                ).properties(height=195)
                st.altair_chart(
                    chart_theme(ba_chart), width="stretch",
                    alt="Simulated night contribution margin compared against baseline",
                )
                st.caption("Hover bars for values.")
            with st.expander("Simulated city detail"):
                st.dataframe(pd.DataFrame(sim["by_city"]), hide_index=True, width="stretch",
                             alt="Simulated night economics by city")
            with st.expander("How the model works"):
                st.caption("Each active store costs ₹2,300/night × 56 nights. Reducing stores below 4 in a city "
                           "retains the demand-retention share of that city's night orders; 0 stores exits the city. "
                           "Target AOV scales the 22% net goods margin after city discount/refund rates; the "
                           "delivery fee adds per order.")


def _render_city_economics(
    city: str,
    weeks: tuple[int, int],
    band: str | None,
    group: str,
    db_mtime: float,
    fed: pd.DataFrame,
    econ: dict,
) -> None:
    """Render daily city order trends and unit-economics / break-even detail tables."""
    st.markdown(f"### City economics &nbsp; {scope_badge('live')}", unsafe_allow_html=True)
    with st.container(border=True, key="card_city_trend"):
        head_l, head_r = st.columns([2.5, 1], gap="medium", vertical_alignment="bottom")
        head_l.markdown(
            f"**Daily delivered orders by city** &nbsp; {scope_badge('live')}  \n"
            "<span class='inline-hint'>Live slice · click a city to filter · hover for values</span>",
            unsafe_allow_html=True,
        )
        cs = city_daily_cached(city, weeks, band, group, db_mtime)
        if len(cs):
            long_city = cs.rename(columns={"date": "date", "orders": "orders"})
            long_city["date"] = pd.to_datetime(long_city["date"])
            with head_r:
                use_ma = st.toggle("7-day rolling average", value=False, key="trend_ma")
            if use_ma:
                long_city["orders"] = long_city.groupby("city")["orders"].transform(
                    lambda s: s.rolling(7, min_periods=1).mean())
            nearest = alt.selection_point(nearest=True, on="pointerover", fields=["date"], empty=False)
            city_sel = alt.selection_point(name="city_pick", fields=["city"], on="click",
                                           clear="doubleclick", empty=True)
            cbase = alt.Chart(long_city).encode(
                x=alt.X("date:T", title=None),
                y=alt.Y("orders:Q", title="Delivered orders" + (" (7-day avg)" if use_ma else "")),
                color=alt.Color("city:N", scale=alt.Scale(domain=CITY_ORDER, range=CITY_COLORS),
                                legend=alt.Legend(title=None, orient="top")),
            )
            clines = cbase.mark_line(strokeWidth=2).encode(
                opacity=alt.condition(city_sel, alt.value(1), alt.value(0.2)),
                tooltip=[alt.Tooltip("date:T", title="Date"), "city", alt.Tooltip("orders:Q", format=",.2f")])
            cpoints = cbase.mark_point(size=42, filled=True).encode(
                opacity=alt.condition(nearest, alt.value(1), alt.value(0.55)),
                size=alt.condition(nearest, alt.value(80), alt.value(38)),
                tooltip=[alt.Tooltip("date:T", title="Date"), "city", alt.Tooltip("orders:Q", format=",.2f")],
            )
            crule = alt.Chart(long_city).mark_rule(color=NEUTRAL, strokeDash=[4, 4]).encode(
                x="date:T",
                opacity=alt.condition(nearest, alt.value(0.75), alt.value(0)),
            )
            city_chart = (clines + cpoints + crule).add_params(nearest, city_sel).interactive().properties(height=270)
            city_event = st.altair_chart(
                chart_theme(city_chart), width="stretch", key="city_trend_chart",
                on_select="rerun", selection_mode="city_pick",
                alt="Daily delivered orders by city",
            )
            picked_city = selected_city(city_event)
            if picked_city and picked_city != st.session_state.get("_last_city_pick"):
                if picked_city in CITY_OPTIONS and picked_city != "All":
                    st.session_state["_last_city_pick"] = picked_city
                    st.session_state["_pending_city"] = picked_city
                    st.rerun()
            elif not picked_city:
                st.session_state["_last_city_pick"] = None
            st.caption("Click any city line or point to set the sidebar city filter; double-click to clear.")
            if city != "All":
                st.button("Reset city to All", key="reset_city_btn", on_click=_reset_city,
                          icon=":material/location_off:")
        else:
            st.caption("No delivered orders in this slice.")

    t1, t2 = st.columns(2, gap="large")
    with t1:
        with st.expander("Canonical night economics by city · full-sample"):
            if econ.get("by_city_night"):
                cdf = pd.DataFrame(econ["by_city_night"])
                st.dataframe(cdf[["city", "night_delivered_orders", "night_orders_per_store_night",
                                  "contribution_margin", "cm_per_night_order"]],
                             hide_index=True, width="stretch",
                             alt="Canonical night economics by city",
                             column_config={
                                 "city": "City",
                                 "night_delivered_orders": "Night orders",
                                 "night_orders_per_store_night": "Orders / store-night",
                                 "contribution_margin": st.column_config.NumberColumn("Night CM (₹)", format="%.0f"),
                                 "cm_per_night_order": st.column_config.NumberColumn("CM / order (₹)", format="%.2f"),
                             })
        with st.expander("Live filtered unit economics"):
            if len(fed):
                st.dataframe(fed[["city", "delivered_orders", "net_revenue", "variable_cm",
                                  "variable_cm_per_order", "fixed_cost_allocated", "fully_loaded_cm",
                                  "fully_loaded_cm_per_order"]],
                             hide_index=True, width="stretch",
                             alt="Live filtered unit economics by city",
                             column_config={
                                 "city": "City",
                                 "delivered_orders": "Delivered orders",
                                 "net_revenue": st.column_config.NumberColumn("Net revenue (₹)", format="%.2f"),
                                 "variable_cm": st.column_config.NumberColumn("Variable CM (₹)", format="%.2f"),
                                 "variable_cm_per_order": st.column_config.NumberColumn(
                                     "Variable CM / order (₹)", format="%.2f"),
                                 "fixed_cost_allocated": st.column_config.NumberColumn(
                                     "Fixed pool allocated (₹)", format="%.2f"),
                                 "fully_loaded_cm": st.column_config.NumberColumn(
                                     "Fully loaded CM (₹)", format="%.2f"),
                                 "fully_loaded_cm_per_order": st.column_config.NumberColumn(
                                     "Fully loaded CM / order (₹)", format="%.2f"),
                             })
                st.caption("Net revenue includes attributed refunds; denominators are delivered orders. "
                           "Fully loaded CM subtracts this slice's fixed night-store pool allocation.")
            else:
                st.caption("No delivered/refunded orders in this filter slice.")
        with st.expander("Refund treatment sensitivity · canonical"):
            rs = econ.get("refund_sensitivity") or {}
            if rs.get("night") and rs.get("day"):
                st.caption(rs.get("method", ""))
                r_rows = []
                for win in ("night", "day"):
                    rw = rs[win]
                    r_rows.append({
                        "window": win.title(),
                        "delivered_orders": rw["delivered_orders"],
                        "cm_per_order_incl_refunds": rw["cm_per_order_incl_refunds"],
                        "cm_per_order_excl_refunds": rw["cm_per_order_excl_refunds"],
                        "per_order_delta": rw["per_order_delta"],
                    })
                st.dataframe(pd.DataFrame(r_rows), hide_index=True, width="stretch",
                             alt="Refund sensitivity comparison for night and day")
                if rs.get("by_city_night"):
                    city_rs = pd.DataFrame(rs["by_city_night"])
                    st.dataframe(city_rs[["city", "cm_per_order_incl_refunds",
                                          "cm_per_order_excl_refunds", "per_order_delta"]],
                                 hide_index=True, width="stretch",
                                 alt="Refund sensitivity by city for night orders")
                st.caption("Headline decision unchanged: Hyderabad remains the worst night city under both "
                           "delivered-only and net-of-refunds treatment.")
    with t2:
        with st.expander("Break-even sensitivity by city · canonical full-sample"):
            if econ.get("breakeven_by_city"):
                bdf = pd.DataFrame(econ["breakeven_by_city"])
                st.dataframe(bdf[["city", "current_orders_per_store_night", "breakeven_orders_per_store_night",
                                  "breakeven_aov", "breakeven_delivery_fee_per_order"]],
                             hide_index=True, width="stretch",
                             alt="Break-even sensitivity thresholds by city",
                             column_config={
                                 "city": "City",
                                 "current_orders_per_store_night": st.column_config.NumberColumn(
                                     "Current orders / store-night", format="%.2f"),
                                 "breakeven_orders_per_store_night": st.column_config.NumberColumn(
                                     "Break-even orders / store-night", format="%.2f"),
                                 "breakeven_aov": st.column_config.NumberColumn("Break-even AOV (₹)", format="%.0f"),
                                 "breakeven_delivery_fee_per_order": st.column_config.NumberColumn(
                                     "Break-even fee (₹)", format="%.2f"),
                             })


def _render_business_questions(answers: dict) -> None:
    """Render the interactive Q1–Q12 canonical answer and SQL browser."""
    st.markdown(f"### Business questions &nbsp; {scope_badge('canonical')}", unsafe_allow_html=True)
    with st.container(border=True, key="card_questions"):
        st.caption("Canonical full-sample since-launch answers (weeks 9–16); sidebar filters do not change "
                   "these. Pick a question to inspect its answer table and reference SQL.")
        qids = question_ids(answers)
        if qids:
            left_q, right_q = st.columns([1.25, 2], gap="large")
            with left_q:
                labels = [question_label(qid, answers) for qid in qids]
                label = st.radio("Select question", labels, key="question_picker")
            qid = qids[labels.index(label)]
            qa = answers["answers"][qid]
            with right_q:
                st.markdown(
                    f'<div class="question-hero"><span class="question-badge">Q{int(qid[1:])}</span>'
                    f'<span class="question-title">{html_escape(str(qa["question"]))}</span></div>',
                    unsafe_allow_html=True,
                )
                chart = question_chart(qid, qa, answers)
                if chart is not None:
                    st.altair_chart(chart_theme(chart), width="stretch",
                                    alt=f"Canonical chart for {qa['question']}")
                shown = relabel_answers(pd.DataFrame(qa["rows"]))
                if shown.shape == (1, 1):
                    col = shown.columns[0]
                    value = shown.iloc[0, 0]
                    value_text = f"{int(value):,}" if col in INTEGER_LABELS and pd.notna(value) else str(value)
                    st.metric(col, value_text)
                else:
                    st.dataframe(shown, hide_index=True, width="stretch",
                                 alt=f"Answer table for {qa['question']}",
                                 column_config=answer_column_config(shown))
                if qid == "q12" and answers.get("q12_lift_pct") is not None:
                    st.caption(f"ITT lift: **+{answers['q12_lift_pct']:.2f}%** night orders per assigned user "
                               "(free_delivery vs control).")
                sql_parts = []
                if qid in QUESTION_SQL:
                    sql_parts.append((f"{qid} view", QUESTION_SQL[qid]))
                if qid == "q12" and "q12_lift" in QUESTION_SQL:
                    sql_parts.append(("q12_lift view", QUESTION_SQL["q12_lift"]))
                if sql_parts:
                    with st.expander("SQL query"):
                        for name, sql in sql_parts:
                            st.caption(name)
                            st.code(sql, language="sql")


def render_overview(
    city: str,
    weeks: tuple[int, int],
    band: str | None,
    band_label: str,
    group: str,
    db_mtime: float,
    answers: dict,
    econ: dict,
) -> None:
    """Render the Overview tab."""
    fed = _render_live_kpis(city, weeks, band, band_label, group, db_mtime)
    st.space("medium")
    _render_trends_and_margin(city, weeks, band, group, db_mtime, econ)
    st.space("medium")
    _render_cfo_simulator(econ)
    st.space("medium")
    _render_city_economics(city, weeks, band, group, db_mtime, fed, econ)
    st.space("medium")
    _render_business_questions(answers)
