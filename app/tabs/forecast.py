"""Forecast tab: 4-week night demand forecast, conformal PIs, coherence check, and model benchmark."""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from app.data import (
    DAY,
    FORECAST_LINE,
    NEUTRAL,
    NIGHT,
    SERIES_OPTIONS,
    chart_theme,
    forecast_actuals,
    load_csv,
    load_json,
)
from nightowl.dashboard_ui import scope_badge


def render_forecast(city: str, db_mtime: float) -> None:
    """Render the Forecast tab."""
    st.markdown(f"### 4-week night demand forecast &nbsp; {scope_badge('canonical')}", unsafe_allow_html=True)
    st.caption("Canonical weeks 17–20 forecast · 23 Nov – 20 Dec 2026 · sidebar city selects the series; "
               "weeks/group do not apply. Scroll to zoom, drag to pan and hover for values.")
    fc = load_json("results/forecast.json") or {}
    fcf = load_csv("results/forecast.csv")
    if not (fc and fcf is not None):
        st.info("Forecast artifacts are unavailable. Run `python -m nightowl.forecast` to generate them.")
        return

    fw = pd.DataFrame(fc["four_week_summary"])
    fw["model"] = fw["series"].map(fc["selected_model_per_series"])
    tot = fw[fw["series"] == "Total"].iloc[0]
    coh = fc.get("coherence") or {}
    with st.container(key="kpi_row_forecast"):
        c1, c2, c3, c4 = st.columns(4, gap="medium")
        c1.metric("Total 4-week forecast", f"{tot['yhat_4wk']:,.0f}",
                  delta=f"{tot['vs_last_4wk_pct']:+.2f}% vs last 4 weeks")
        if coh:
            c2.metric("Bottom-up city sum", f"{coh['city_sum_yhat_4wk']:,.1f}",
                      delta=f"{coh['gap_orders']:+,.2f} vs independent Total", delta_color="off",
                      help="Sum of the four city forecasts; the independent aggregate Total model is not "
                           "constrained to equal this sum.")
        else:
            c2.metric("Bottom-up city sum", "—", delta="coherence unavailable", delta_color="off")
        c3.metric("95% prediction interval", f"{tot['lo95_4wk']:,.0f} – {tot['hi95_4wk']:,.0f}",
                  help="Conformal interval from rolling-origin backtest residuals.")
        c4.metric("Total-series backtest WAPE", f"{fc['total_series_4wk'][0]['WAPE_pct']:.2f}%",
                  delta=f"best: {fc['total_series_4wk'][0]['model']}", delta_color="off")
    if coh:
        st.caption(
            f"Forecast coherence: independent aggregate Total {coh['total_yhat_4wk']:,.1f} vs "
            f"bottom-up city sum {coh['city_sum_yhat_4wk']:,.1f} · gap "
            f"{coh['gap_orders']:+,.2f} orders ({coh['gap_pct_of_total']:+.2f}% of Total). "
            "Each series selects its own model; Total is not constrained to equal the city sum."
        )
    st.space("small")
    default_series = city if city != "All" else "Total"
    with st.container(border=True, key="card_forecast_controls"):
        st.markdown(f"**Forecast controls** &nbsp; {scope_badge('canonical')}", unsafe_allow_html=True)
        fcol1, fcol2, fcol3, fcol4, fcol5 = st.columns([1.4, 1.1, .8, .8, 1.2],
                                                         gap="medium",
                                                         vertical_alignment="bottom")
        with fcol1:
            series = st.selectbox("Series", SERIES_OPTIONS, index=SERIES_OPTIONS.index(default_series),
                                  key=f"fc_series_{default_series}",
                                  help="Starts on the sidebar city when one is selected.")
        with fcol2:
            granularity = st.segmented_control(
                "Granularity", ["Weekly", "Daily"],
                default="Weekly", key="fc_granularity",
            ) or "Weekly"
        with fcol3:
            show80 = st.checkbox("80% PI", value=True, key="fc_show80")
        with fcol4:
            show95 = st.checkbox("95% PI", value=True, key="fc_show95")
        with fcol5:
            st.caption(f"Model: **{fc['selected_model_per_series'][series]}**")

    act = forecast_actuals(series, granularity, db_mtime)
    if granularity == "Weekly":
        fw_s = pd.DataFrame(fc["weekly_forecast"])
        fw_s = fw_s[fw_s["series"] == series].copy()
        fdf = fw_s.rename(columns={"yhat_orders": "yhat"})[["week", "yhat", "lo80", "hi80", "lo95", "hi95",
                                                            "week_start"]].copy()
        fdf["date"] = pd.to_datetime(fdf["week_start"])
    else:
        fdf = fcf[fcf["series"] == series].copy()
        fdf["date"] = pd.to_datetime(fdf["date"])
    layers = []
    if len(act):
        layers.append(alt.Chart(act).mark_line(color=NIGHT, strokeWidth=2.4).encode(
            x=alt.X("date:T", title=None),
            y=alt.Y("actual:Q", title="Night orders", scale=alt.Scale(domainMin=0)),
            tooltip=[alt.Tooltip("date:T", title="Date"), alt.Tooltip("actual:Q", title="Actual", format=",.0f")]))
        if len(fdf):
            bridge = pd.DataFrame({"date": [act["date"].iloc[-1], fdf["date"].iloc[0]],
                                   "value": [float(act["actual"].iloc[-1]), float(fdf["yhat"].iloc[0])]})
            layers.append(alt.Chart(bridge).mark_line(color=FORECAST_LINE, strokeDash=[4, 4],
                                                      strokeWidth=1.8).encode(x="date:T", y="value:Q"))
    if len(fdf):
        if show95:
            layers.append(alt.Chart(fdf).mark_area(opacity=0.14, color=NEUTRAL).encode(
                x=alt.X("date:T", title=None), y=alt.Y("lo95:Q"), y2="hi95:Q"))
        if show80:
            layers.append(alt.Chart(fdf).mark_area(opacity=0.28, color=DAY).encode(
                x=alt.X("date:T", title=None), y=alt.Y("lo80:Q"), y2="hi80:Q"))
        fmark = alt.Chart(fdf).mark_line(color=FORECAST_LINE, strokeWidth=2.4, strokeDash=[6, 4],
                                         point=(granularity == "Weekly"))
        tip_fc = [alt.Tooltip("date:T", title="Date"), alt.Tooltip("yhat:Q", title="Forecast", format=",.1f")]
        layers.append(fmark.encode(
            x=alt.X("date:T", title=None), y=alt.Y("yhat:Q"),
            tooltip=tip_fc + ([alt.Tooltip("lo80:Q", format=",.1f"), alt.Tooltip("hi80:Q", format=",.1f"),
                               alt.Tooltip("lo95:Q", format=",.1f"), alt.Tooltip("hi95:Q", format=",.1f")]
                              if show80 or show95 else [])))
        if not len(act):
            layers[-1] = layers[-1].interactive()
    with st.container(border=True, key="card_forecast_chart"):
        if layers:
            fchart = alt.layer(*layers).resolve_scale(y="shared").interactive().properties(height=310)
            st.altair_chart(
                chart_theme(fchart), width="stretch",
                alt=f"{granularity} night demand forecast fan chart for {series}",
            )
            st.caption("Actuals are solid; forecast and prediction intervals are dashed.")
        else:
            st.caption("No forecast rows for this series.")

    st.space("small")
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        if coh:
            with st.expander("Forecast coherence · independent Total vs city sum"):
                st.caption(coh.get("method", ""))
                coh_summary = pd.DataFrame([
                    {"basis": "Aggregate Total model (independent)",
                     "yhat_4wk": coh["total_yhat_4wk"],
                     "gap_orders": 0.0},
                    {"basis": "Sum of four city models (bottom-up)",
                     "yhat_4wk": coh["city_sum_yhat_4wk"],
                     "gap_orders": coh["gap_orders"]},
                ])
                st.dataframe(coh_summary, hide_index=True, width="stretch",
                             alt="Forecast coherence comparison between aggregate Total and city sum")
                if coh.get("weekly"):
                    st.dataframe(pd.DataFrame(coh["weekly"]), hide_index=True, width="stretch",
                                 alt="Weekly forecast coherence breakdown")
        with st.expander("4-week summary by series"):
            st.dataframe(fw[["series", "model", "yhat_4wk", "lo80_4wk", "hi80_4wk", "lo95_4wk", "hi95_4wk",
                             "last_4wk_actual", "vs_last_4wk_pct"]],
                         hide_index=True, width="stretch",
                         alt="4-week forecast summary across Total and cities")
            st.caption("Rows are fitted independently per series; see the coherence diagnostic for the "
                       "bottom-up city sum versus the aggregate Total model.")
        with st.expander("Daily forecast preview"):
            st.dataframe(fcf[fcf["series"].isin(["Total", "Bengaluru", "Hyderabad"])].head(28),
                         hide_index=True, width="stretch", height=250,
                         alt="Daily forecast preview for Total, Bengaluru, and Hyderabad")
        st.download_button(
            "Download 4-week forecast CSV",
            data=fcf.to_csv(index=False).encode("utf-8"),
            file_name="zippto_night_forecast_weeks17-20.csv",
            mime="text/csv",
            key="forecast_download",
            help=f"Full {len(fcf)} rows: 5 series × 28 daily forecast horizons.",
        )
    with right:
        with st.container(border=True, key="card_model_benchmark"):
            st.markdown("**Model benchmark**")
            st.caption("Mean 4-week WAPE across series · lower is better.")
            ov = pd.DataFrame(fc["overall_4wk"]).sort_values("WAPE_pct")
            mbars = alt.Chart(ov).mark_bar(color=NIGHT, size=22, cornerRadius=4).encode(
                x=alt.X("WAPE_pct:Q", title="Mean 4-week WAPE (%)"),
                y=alt.Y("model:N", sort="ascending", title=None),
                tooltip=["model", "MAE", "RMSE", "WAPE_pct", "sMAPE_pct", "bias"])
            st.altair_chart(
                chart_theme(mbars.properties(height=210)), width="stretch",
                alt="Forecasting model benchmark by mean 4-week WAPE",
            )
    c = fc["conformal"]
    with st.expander("Model selection & conformal coverage"):
        st.markdown(
            f"- Selected model per series: `{fc['selected_model_per_series']}`.\n"
            f"- Holdout coverage: 80% PI → {100*c['backtest_coverage_80']:.1f}%; "
            f"95% PI → {100*c['backtest_coverage_95']:.1f}%.\n"
            "- Night demand is flat and low-seasonality; a 14-day moving average is a strong baseline."
        )
