# Zippto Night Owl — CFO Decision Memo

**To:** Chief Financial Officer, Zippto  
**From:** Data Analytics (Night Owl review)  
**Date:** 22 December 2026  
**Subject:** Night Owl after 8 weeks (weeks 9–16, launched 28 Sep 2026) — recommend **CONDITIONAL-GO (restructure, do not scale as run)**

---

## Recommendation

**Conditional-Go.** Night Owl is operationally working and has genuine incremental demand, but as currently run it loses money on every night order and the acquisition mechanic does not pay for itself. Keep night operations only under a restructured footprint and pricing; sunset if the 4-week gates below are missed.

| Decision gate (weeks 17–20) | Threshold | Status today |
| :--- | :--- | :--- |
| Night contribution margin per order | ≥ ₹0 | **−₹24.36** |
| Night orders per store-night | ≥ 50 (break-even at current AOV/fee) | **32.75** |
| Blanket free delivery | replaced by targeted / minimum-basket waiver | **live since week 9** |

---

## Three pieces of evidence

**1. Night is a loss-maker on a fully-loaded basis — the fixed store-night pool is the gap, not rider cost.**
Since launch, 29,343 delivered night orders generated ₹13.94 M GMV, ₹3.25 M net revenue after discounts, fees and refunds, and **−₹714,893 contribution margin (−₹24.36/order)** versus **+₹94.88/order** in the day. Variable contribution is positive at **+₹45.87/order**; the entire loss comes from the **₹20.6 L fixed night store cost** (16 stores × 56 nights × ₹2,300 = 896 store-nights, including zero-order store-nights) spread over too few orders. Break-even needs **50.14 orders/store-night** (we run 32.75) — or an AOV of ₹588 (we run ₹475), or an average delivery fee of ₹35.94 (we charge ₹11.58). Only Bengaluru (−₹4.69/order, 44.96 orders/store-night) and Mumbai (−₹12.34, 40.06) are near break-even; **Gurugram (−₹53.49) and Hyderabad (−₹54.67) run at 23 orders/store-night and lose ~₹55 on every order.**

**2. Free delivery lifts frequency, but the lift is novelty and the margin is negative.**
The 42,000-customer randomised test (ITT, full assigned-user denominator) shows free delivery raised night orders per assigned user by **+14.85%** (0.7467 vs 0.6501; 95% CI +10.1% to +19.9%, p < 1e-9) — but **not conversion** (+1.67%, p = 0.38) and **not AOV** (+0.21%, p = 0.71). The weekly lift decayed from **+37.9% in week 9 to +0.91% in week 16 (p = 0.79)**; the panel interaction is −0.0034 orders/user/week (p < 0.0001; Poisson rate ratio 0.9637/week). Because the promo waives the fee on every night order, contribution margin per order fell by **₹24.70** and contribution margin per assigned user fell by **₹19.52** (free ₹−26.73 vs control ₹−7.22) — about **₹0.41 M of contribution destroyed over the 8-week test** before counting the fixed store cost. The pre-launch A/A check flagged a small any-order-rate imbalance (86.8% vs 85.8%); regression-adjusted (+14.91%) and CUPED (+14.86%) estimates are unchanged, so the lift is real — the economics are not.

**3. There is no daytime halo, and demand is flat into the next 4 weeks.**
The experimental difference-in-differences on daytime orders per user is **+1.15% (p = 0.13; bootstrap CI includes 0)**; daytime AOV is flat, and the nominal daytime-GMV result is tail-driven (log1p DiD negative). Night is neither a halo nor cannibalising day. The 4-week forecast for weeks 17–20 is **14,210 night orders (95% PI 13,322–15,098), −0.5% vs the last 4 weeks** (Total series backtest WAPE 3.05%; weekly ≈ 3,552). Nothing in the demand signal will grow the volume line to break-even on its own.

---

## What "Conditional-Go" means

1. **Cut the fixed footprint to match demand (the single biggest lever).** Halving night-enabled stores from 16 to 8 (2 per city) cuts the fixed pool from ₹20.6 L to ₹10.3 L and turns night CM from −₹714,893 to **+₹315,507 (+₹10.75/order)** if current volume and delivery times hold. If a full halving is not operationally feasible, **exit night operations in Gurugram and Hyderabad** first: their combined variable CM (₹4.73 L) is smaller than the ₹10.3 L fixed cost they consume, improving total night CM by **+₹0.56 M** vs status quo (still −₹1.58 L until footprint is closed further, because Bengaluru and Mumbai are only ~5 orders/store-night short of break-even).
2. **Stop blanket free delivery.** Replace it with a **minimum-basket waiver** (waive fee only above the break-even AOV of ~₹588), a capped promo budget, or a targeted offer for the **6–12 month tenure cohort** (highest lift, +20.75%) — never a permanent universal waiver on a negative-margin order.
3. **Run to gates and decide.** Operate weeks 17–20 under the restructured footprint and track weekly: orders/store-night, CM/order, AOV, refund rate. Require **CM/order ≥ 0 and orders/store-night ≥ 50** by the end of week 20 (baseline forecast 14,210 orders). If both are not met, **Sunset** night operations and redeploy the store-night budget to day-part growth (+₹94.88/order).

---

## Risks and what we would not do

- **Fixed-cost lumpiness:** the store-night decision is a nightly binary; a half-closed footprint that keeps the same 16-store roster saves nothing. Any exit must actually switch stores off at night.
- **Service quality:** night on-time is 80.3% (better than day 66.6%); consolidating stores can lengthen delivery times and raise refunds (night refund rate is already 2.72% vs 1.81% day). Watch on-time and refunds weekly.
- **Cost assumptions:** rider cost is hour-of-day specific from the cost sheet (₹58/order at night) and the 22% goods margin is a sheet input; if rider surcharge or discount depth worsens, break-even moves further away.
- **Novelty may continue to decay:** week-16 lift is statistically zero; do not budget any ongoing promo-driven volume.
- **What we would not do:** scale free delivery nationally, or fund night expansion on the hope of a daytime halo — the experimental DiD rules it out (and an observational night-adopter comparison, after propensity matching, also shows no daytime effect, ATT +0.002 orders/user, p = 0.97).

---

### Evidence map (all numbers reproducible from the repo)

| Claim | File |
| :--- | :--- |
| 29,343 night orders; −₹24.36/order; break-even 50.14 orders/store-night; city table | `reports/economics.md` / `results/economics.json` (`nightowl/economics.py`) |
| +14.85% frequency lift; novelty decay; CM/user −₹19.52; adjusted ITT | `reports/experiment.md` / `results/experiment.json` (`nightowl/experiment.py`) |
| Daytime DiD +1.15% (p=0.13); PSM ATT +0.002 (p=0.97) | `reports/halo.md` / `results/halo.json` (`nightowl/halo.py`) |
| 14,210 orders weeks 17–20; backtest WAPE 3.05% (Total); 95% PI | `reports/forecast.md` / `results/forecast.csv` (`nightowl/forecast.py`) |
| Q1–Q12 answers with SQL | `reports/answer_table.md` (`nightowl/questions.py` / `sql/business_questions.sql`) |
