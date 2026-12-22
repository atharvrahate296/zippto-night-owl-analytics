Your problem statement · Data Analyst (Gen AI) · Build

# Zippto Night Owl: are late-night orders making or losing money?

⤓ Dataset
⤓ The 12 questions

## Overview

Zippto, a 10-minute grocery app, launched midnight-to-4 AM delivery in 4 cities 8 weeks ago, and waived the delivery fee for a random half of users. The CFO thinks nights burn cash. Growth says they build a habit. Settle it with data.

## You get

Dataset: download it from https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797833337810-zippto_night_owl_v1.1.zip (also the "Dataset" button above). The 12 questions are listed below and in questions.md inside the dataset.

About 300,000 orders over 16 weeks (orders with promo codes and refunds, customers, stores, riders, experiment assignment) with real-world mess, a cost sheet (rider cost per order by hour, night store costs, packaging), and the 12 business questions below (also in questions.md in the dataset).

## The 12 business questions

Night = orders placed 00:00 to 04:00 IST; everything else is day. Since launch = orders on or after 28 September 2026, 00:00 IST. Answer on cleaned, delivered orders. Put each answer and its query in your answer table.

How many delivered orders are there after cleaning (all 16 weeks)?

Net GMV (GMV minus refunds) by city since launch, ranked.

Share of orders since launch that are night orders (%).

Average order value (GMV) of night and of day orders since launch.

On-time % (delivered within the promised minutes) for night and day orders since launch.

Contribution margin per order for night and day orders since launch (net revenue after discounts, minus rider, packaging and night store cost, including store-nights with no orders).

Which city has the most negative contribution margin per night order?

Night repeat rate: of customers with a night order since launch, what % placed 2 or more?

Refund rate (refunded GMV as % of GMV) for night and day orders since launch.

How many duplicate order rows did you remove?

How many raw rows have timestamps in UTC?

Experiment: night orders per assigned user in the free-delivery and control groups since launch, and the % lift.

## Submit

Your repo must be public on GitHub, created after the brief unlocks. The report doc must be a public link (a PDF in your repo, a public Google Doc, or similar).

A report doc, a live dashboard link (Power BI, Looker Studio, Metabase, Tableau Public or Streamlit), and your SQL or notebook in a repo.

## Core requirements

Mandatory

M1 Data quality: every issue, rows affected and the fix (duplicates, city spellings, UTC and IST mixed, which matters for a midnight window, refunds as negative rows, test orders), with counts before and after.

M2 Unit economics: contribution margin per order (GMV → net revenue after discounts → minus rider, packaging and store costs) by hour band and city. Are night orders margin-positive?

M3 The 12 questions: answers with their queries, in the answer table.

M4 Experiment readout: free delivery versus control. Check the randomisation, measure the effect on conversion, frequency, AOV and margin, with significance and confidence intervals, and check for a novelty effect over the weeks.

M5 Dashboard: orders, GMV, AOV, margin per order, repeat rate, on-time %, filtered by city, hour band, week and experiment group, with drill-down.

M6 CFO memo (1 page): the decision, 3 pieces of evidence and the risks.

M7 AI judgment: where AI helped, how you checked it, and one place it was wrong.

## Bonus

Do night users order more during the day too? A 4-week night demand forecast. An "ask the data" chat.

## Evaluation checklist

| Area | What we look for | Points |
| :--- | :--- | :--- |
| Data quality | Finds the planted issues, fixes them correctly | 12 |
| Unit economics | Correct margin build-up, right conclusion | 18 |
| 12 questions | Checked against our answer key | 20 |
| Experiment analysis | Sound method, honest uncertainty | 20 |
| Dashboard | Correct numbers, useful filters | 12 |
| CFO memo | Clear decision backed by evidence | 10 |
| AI judgment | Specific and honest | 8 |
| Bonus | Any bonus analysis | +30 |

Walkthrough will ask about: a cleaning decision, how you computed margin, and whether the experiment result could be wrong. .
