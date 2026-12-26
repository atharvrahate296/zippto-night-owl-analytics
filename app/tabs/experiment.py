"""Experiment tab: ITT metrics, novelty decay, subgroup forest plot, A/A balance, and daytime halo."""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from app.data import DAY, NEUTRAL, NIGHT, chart_theme, city_novelty_cached, money_text
from nightowl.dashboard_ui import scope_badge


def render_experiment(city: str, db_mtime: float, exp: dict, halo: dict) -> None:
    """Render the Experiment tab."""
    st.markdown(f"### Free-delivery experiment &nbsp; {scope_badge('canonical')}", unsafe_allow_html=True)
    st.caption("Canonical both-arm 42,000-user experiment; city highlights subgroup/novelty view; "
               "weeks/group do not restrict the ITT.")
    if exp:
        itt = exp["itt"]
        with st.container(key="kpi_row_experiment"):
            c1, c2, c3, c4 = st.columns(4, gap="medium")
            c1.metric("Frequency lift", f"{itt['frequency']['lift_pct']:+.2f}%",
                      delta=f"treat {itt['frequency']['treat_mean']:.4f} vs control {itt['frequency']['control_mean']:.4f}",
                      help="Night orders per assigned user, free_delivery vs control (ITT).")
            c2.metric("Conversion lift", f"{itt['conversion']['lift_pct']:+.2f}%",
                      delta=f"{itt['conversion']['treat_pct']:.2f}% vs {itt['conversion']['control_pct']:.2f}%",
                      help="Share of assigned users placing at least one order.")
            c3.metric("AOV difference", f"₹{itt['aov']['treat_mean'] - itt['aov']['control_mean']:+.2f}",
                      delta=f"p={itt['aov']['welch']['p']:.3f}", help="Welch test on delivered order value.")
            c4.metric("Fully loaded CM / user",
                      money_text(itt["contribution_margin_per_user"]["diff"], 2, signed=True),
                      delta=f"treat ₹{itt['contribution_margin_per_user']['treat_mean']:.2f} vs "
                            f"control ₹{itt['contribution_margin_per_user']['control_mean']:.2f}",
                      delta_color="inverse",
                      help="Contribution margin per assigned user including the fixed night-store "
                           f"allocation (₹{itt.get('store_alloc_per_order_inr', 0.0):.2f}/order).")
        vcm = itt.get("variable_cm_per_user")
        if vcm:
            st.caption(
                f"Variable CM/user: {money_text(vcm['diff'], 2, signed=True)} · fully loaded CM/user: "
                f"{money_text(itt['contribution_margin_per_user']['diff'], 2, signed=True)} "
                f"(includes the committed fixed-store allocation of ₹{itt.get('store_alloc_per_order_inr', 0.0):.2f}/order)."
            )

        st.space("small")
        left, right = st.columns([1.15, 1], gap="large")
        with left:
            with st.container(border=True, key="card_novelty"):
                st.markdown(f"**Novelty decay** &nbsp; {scope_badge('canonical')}", unsafe_allow_html=True)
                nov_metric = st.segmented_control(
                    "Metric", ["Frequency lift %", "Orders per user: treat vs control"],
                    default="Frequency lift %", key="novelty_metric", label_visibility="collapsed",
                ) or "Frequency lift %"
                if city != "All":
                    wdf = city_novelty_cached(city, db_mtime).copy()
                    wdf["week_num"] = wdf["week"]
                    st.caption(f"City subgroup view: **{city}** · hover for values.")
                else:
                    wdf = pd.DataFrame(exp["novelty"]["weekly"]).sort_values("week").copy()
                    wdf["week_num"] = wdf["week"]
                tip_cols = [c for c in ["week", "orders_treat", "orders_control", "orders_per_user_treat",
                                        "orders_per_user_control", "lift_pct", "p"] if c in wdf.columns]
                nearest = alt.selection_point(nearest=True, on="pointerover", fields=["week"], empty=False)
                if nov_metric == "Frequency lift %":
                    nbase = alt.Chart(wdf).encode(x=alt.X("week:O", title="Week"))
                    nlayers = []
                    if "lift_ci95_low_pct" in wdf.columns and wdf["lift_ci95_low_pct"].notna().any():
                        nlayers.append(nbase.mark_area(opacity=0.16, color=NIGHT).encode(
                            y=alt.Y("lift_ci95_low_pct:Q", title="Frequency lift %"),
                            y2="lift_ci95_high_pct:Q"))
                        nlayers.append(nbase.mark_line(color=NIGHT, strokeWidth=2, opacity=0.32).encode(
                            y="lift_ci95_high_pct:Q"))
                        nlayers.append(nbase.mark_line(color=NIGHT, strokeWidth=2, opacity=0.32).encode(
                            y="lift_ci95_low_pct:Q"))
                    nlayers.append(nbase.mark_line(color=NIGHT, strokeWidth=2.5).encode(y="lift_pct:Q"))
                    nlayers.append(nbase.mark_point(size=65, filled=True, color=NIGHT).encode(
                        y="lift_pct:Q", tooltip=tip_cols).add_params(nearest))
                    nlayers.append(alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(
                        strokeDash=[4, 4], color=NEUTRAL).encode(y="y:Q"))
                    nlayers.append(alt.Chart(wdf).mark_rule(color=NEUTRAL, strokeDash=[4, 4]).encode(
                        x="week:O",
                        opacity=alt.condition(nearest, alt.value(0.75), alt.value(0)),
                    ))
                else:
                    nlong = wdf.melt(id_vars=["week"], value_vars=["orders_per_user_treat",
                                                                     "orders_per_user_control"],
                                     var_name="group", value_name="orders_per_user")
                    nlong["group"] = nlong["group"].map({
                        "orders_per_user_treat": "free_delivery (treat)", "orders_per_user_control": "control"})
                    nbase = alt.Chart(nlong).encode(x=alt.X("week:O", title="Week"))
                    nlayers = [
                        nbase.mark_line(strokeWidth=2.2).encode(
                            y=alt.Y("orders_per_user:Q", title="Night orders per assigned user"),
                            color=alt.Color("group:N", scale=alt.Scale(
                                domain=["free_delivery (treat)", "control"], range=[NIGHT, DAY]),
                                legend=alt.Legend(title=None, orient="top"))),
                        nbase.mark_point(size=65, filled=True).encode(
                            y="orders_per_user:Q",
                            color=alt.Color("group:N", scale=alt.Scale(
                                domain=["free_delivery (treat)", "control"], range=[NIGHT, DAY]),
                                legend=None),
                            tooltip=[alt.Tooltip("week:O", title="Week"), "group",
                                     alt.Tooltip("orders_per_user:Q", format=".4f")],
                        ).add_params(nearest),
                        alt.Chart(nlong).mark_rule(color=NEUTRAL, strokeDash=[4, 4]).encode(
                            x="week:O",
                            opacity=alt.condition(nearest, alt.value(0.75), alt.value(0)),
                        ),
                    ]
                st.altair_chart(
                    chart_theme(alt.layer(*nlayers).properties(height=265)), width="stretch",
                    alt="Weekly experiment novelty decay across weeks 9 to 16",
                )
                st.caption("Hover for values · the vertical rule follows the pointer.")
                with st.expander("Weekly novelty table"):
                    show_cols = [c for c in ["week", "orders_treat", "orders_control", "orders_per_user_treat",
                                             "orders_per_user_control", "lift_pct", "lift_ci95_low_pct",
                                             "lift_ci95_high_pct", "p"] if c in wdf.columns]
                    st.dataframe(wdf[show_cols], hide_index=True, width="stretch",
                                 alt="Weekly novelty decay metrics by experiment arm")
        with right:
            with st.container(border=True, key="card_subgroups"):
                sh_l, sh_r = st.columns([1.7, 1], gap="medium", vertical_alignment="bottom")
                sh_l.markdown(f"**Subgroup frequency lift** &nbsp; {scope_badge('canonical')}",
                              unsafe_allow_html=True)
                with sh_r:
                    show_ref = st.toggle("Overall ITT reference", value=True, key="subgroup_ref")
                gaps = exp.get("subgroups", {})
                srows = []
                for sl in ("city", "tenure"):
                    for r in gaps.get(sl, []):
                        srows.append({"slice": sl, "subgroup": r["subgroup"], "lift_pct": r["lift_pct"],
                                      "lo": r["lift_ci95_low_pct"], "hi": r["lift_ci95_high_pct"],
                                      "freq_treat": r["freq_treat"], "freq_control": r["freq_control"]})
                sdf = pd.DataFrame(srows)
                sdf["selected"] = sdf["subgroup"].str.lower() == city.lower() if city != "All" else False
                shover = alt.selection_point(on="pointerover", fields=["subgroup"], empty=False)
                serr = alt.Chart(sdf).mark_rule(strokeWidth=2, opacity=0.72).encode(
                    y=alt.Y("subgroup:N", title=None, sort=None), x="lo:Q", x2="hi:Q",
                    color=alt.condition(alt.datum.selected, alt.value(DAY), alt.value(NIGHT)))
                spts = alt.Chart(sdf).mark_point(filled=True).encode(
                    y=alt.Y("subgroup:N", title=None, sort=None),
                    x=alt.X("lift_pct:Q", title="Frequency lift %"),
                    color=alt.condition(alt.datum.selected, alt.value(DAY), alt.value(NIGHT)),
                    size=alt.condition(alt.datum.selected, alt.value(230), alt.value(85)),
                    opacity=alt.condition(shover, alt.value(1), alt.value(0.82)),
                    tooltip=["slice", "subgroup", "freq_treat", "freq_control", "lift_pct", "lo", "hi"])
                slayers = [serr, spts]
                if show_ref:
                    overall_lift = float(exp["itt"]["frequency"]["lift_pct"])
                    slayers.append(alt.Chart(pd.DataFrame({"x": [overall_lift]})).mark_rule(
                        color=NIGHT, strokeDash=[5, 5]).encode(x="x:Q"))
                slayers.append(alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(
                    strokeDash=[3, 3], color=NEUTRAL).encode(x="x:Q"))
                st.altair_chart(
                    chart_theme(alt.layer(*slayers).add_params(shover).properties(height=265)),
                    width="stretch",
                    alt="Subgroup frequency lift forest plot with 95% confidence intervals",
                )
                hint = "Hover a row for estimates and CI."
                if city != "All":
                    hint += f" **{city}** is highlighted."
                st.caption(hint)

        with st.expander("Model adjustments & A/A balance"):
            adj = exp.get("adjusted_itt", {})
            if adj:
                st.caption(f"Adjusted frequency lift: OLS +{adj['regression_adjusted']['treat_effect_lift_pct']:.2f}% · "
                           f"CUPED +{adj['cuped']['lift_pct']:.2f}% (p={adj['cuped']['p']:.2e}).")
            st.markdown("**A/A balance (pre-launch weeks 1–8)**")
            aat = pd.DataFrame(exp["aa_balance"]["tests"])
            st.dataframe(aat[["covariate", "test", "stat", "p", "mean_treat", "mean_control", "pass_p_gt_0.05"]],
                         hide_index=True, width="stretch",
                         alt="Pre-launch A/A balance checks across covariates")

    st.space("medium")
    st.subheader("Daytime halo & cannibalisation")
    if halo:
        d = halo["did"]
        with st.container(key="kpi_row_halo"):
            c1, c2, c3 = st.columns(3, gap="medium")
            c1.metric("Daytime orders DiD", f"{d['day_orders']['did_coef']:+.4f}",
                      delta=f"p={d['day_orders']['did_p']:.3f}",
                      help="Experimental difference-in-differences coefficient on daytime orders.")
            c2.metric("Daytime GMV DiD", f"₹{d['day_gmv']['did_coef']:+.2f}",
                      delta=f"p={d['day_gmv']['did_p']:.3f}",
                      help="Difference-in-differences on daytime GMV; read alongside robustness checks.")
            c3.metric("PSM ATT (day orders/user)", f"{halo['psm']['att']['att_post_day_orders']:+.3f}",
                      delta=f"p={halo['psm']['att']['p']:.3f}",
                      help="Observational matched contrast alongside the randomised DiD.")
        st.caption("Hover the ⓘ icons for test definitions.")
        with st.expander("Halo test notes"):
            st.markdown(
                "- **DiD** compares the change in daytime outcomes after launch against the control arm.\n"
                "- **PSM ATT** matches treated and control users on pre-launch observables and is observational.\n"
                "- **GMV sensitivity:** check winsorising, dropping top users and log transforms before relying "
                "on a GMV conclusion."
            )
