# PhonePe Pulse: Data Visualization and Exploration

An interactive Tableau Public dashboard that explores PhonePe Pulse digital payments data across Indian states and districts, from 2018 Q1 to 2022 Q4.

**Live dashboard:** https://public.tableau.com/app/profile/stuti.goyal3131/viz/PhonePePulseDashboard_17963828339150/Overview

![Overview dashboard](screenshots/dashboard_overview.png)

![Rankings and Mix dashboard](screenshots/dashboard_rankings.png)

---

## Project Overview

PhonePe Pulse publishes aggregated data on how India pays digitally. This project merges the six extracted tables into analysis-ready datasets and presents them as a two-page, filterable geo-visualization with growth rates, KPIs, rankings and transaction mix.

Inspired by: https://www.phonepe.com/pulse/explore/transaction/2022/4/

## Tools Used

- **Python (pandas) in Jupyter**: merging, standardising and validating the data
- **Tableau Public**: relationships between tables, calculated fields, parameters, dashboards
- **Git and GitHub**: version control for the whole project
- **VS Code**: notebook and terminal work

## Dataset

Six CSV files (aggregated and map tables for transactions and users, plus top-N tables), covering 20 quarters, 36 states and union territories, and 732 districts. Source: PhonePe Pulse public data.

| Processed table | Rows | Used for |
|---|---|---|
| `state_quarter.csv` | 720 | Map, KPIs, trend, growth, CAGR, top states |
| `district_quarter.csv` | 14,640 | Top districts |
| `txn_type.csv` | 3,594 | Transaction type breakdown |
| `brand.csv` | 6,732 | Phone brand analysis (2018 Q1 to 2022 Q1 only) |
| `top_txn.csv` | 5,920 | Cleaned and available in the data model |
| `top_user.csv` | 5,920 | Cleaned and available in the data model |

## Data Preparation (`notebooks/merge_prep.ipynb`)

- Dropped the leftover index column and standardised state and district names (for example, "dadra-&-nagar-haveli-&-daman-&-diu" became "Dadra and Nagar Haveli and Daman and Diu").
- Built a `period` ("2022 Q4") and a `period_date` field in every table.
- Merged transactions and registered users at state-quarter and district-quarter level.
- **Accuracy checks:** transaction totals from the aggregated tables tie to the map tables in all 720 state-quarters, and user totals tie wherever both exist.
- Every Tableau figure was cross-checked against a pandas recomputation (CAGR, top states, top districts, transaction types, phone brands).

Two data rules shaped the dashboard:
- **Registered users is a running total per quarter.** It is only ever shown for a single quarter and never summed across quarters.
- **Ranking tables overlap the map tables**, so they are never added together. Rankings are computed in Tableau from the complete state and district tables, which is what lets the Top N dropdown work.

## Dashboards

**Overview**
- KPI cards: total transactions, total amount, registered users, average transaction value, CAGR 2018 to 2022
- India map shaded by the selected metric
- Growth Trend line (all 20 quarters) and Growth Rate bars (quarter-on-quarter or year-on-year)

**Rankings & Mix**
- Top States and Top Districts for the selected metric
- Transaction type breakdown
- Phone brand ranking with share of users or user count

## The 10 Dropdowns

1. Year
2. Quarter
3. States (drill-down across the dashboard)
4. Metric (Transactions, Amount, Registered Users, Average Transaction Value)
5. Growth Basis (Quarter-on-Quarter, Year-on-Year)
6. Top N (5, 10, 15)
7. Transaction Type
8. Brand Period
9. Brand Measure (Share of users, User count)
10. District (compare chosen districts)

## Key Insights (2022 Q4 unless stated)

**Scale and growth**
- PhonePe processed **12.03 billion transactions worth Rs 18.91 trillion** in 2022 Q4, up from 134 million transactions in 2018 Q1, roughly **90 times** growth.
- The latest quarter grew **14.1% over the previous quarter** and **81.6% over the same quarter a year earlier**. Year-on-year growth has cooled from above 400% in early 2019 to about 82%, which is the normal shape of a maturing market.
- CAGR from 2018 to 2022: transactions **145.6%**, amount **150.8%**, registered users **43.5%**. Usage has grown much faster than the user base, so people are paying more often, not just joining.
- Average transaction value grew only **2.1% a year** (Rs 1,572 in 2022 Q4). Growth is driven by volume, not by larger payments.

**Where the activity is**
- The top five states (Telangana, Maharashtra, Karnataka, Madhya Pradesh, Rajasthan) account for about **55% of all transactions**, and the top ten for about **80%**.
- Transaction leaders and user leaders differ. Telangana is first by transactions but sixth by registered users, while Uttar Pradesh is second by users but sixth by transactions. Registered users and active usage are different stories.
- Activity is concentrated in metro districts. Hyderabad alone is about 62% of Telangana's transactions, and Bengaluru Urban about 64% of Karnataka's.

**What people pay for**
- Merchant payments are the most frequent type (about 55% of transactions, around Rs 560 each).
- Peer-to-peer transfers are only about 37% of transactions but about **77% of the money**, at roughly Rs 3,270 each.
- Recharge and bill payments are about 8% of transactions.

**Phone brands (2022 Q1, the last quarter with brand data)**
- Xiaomi (23.7%), Vivo (20.7%) and Samsung (17.7%) together hold about 62% of registered users. Apple has 2.9%.

*Figures describe PhonePe's own network, not all of India's digital payments.*

## Evaluation Checklist

| Requirement | Where it is covered |
|---|---|
| Geo map | India map on Overview, with state drill-down |
| 10+ dropdowns | The ten dropdowns listed above |
| Data accuracy | Merge checks plus pandas cross-checks of every chart |
| Filter and drill-down | Year, Quarter, State and District filters |
| Top users and top transactions | Top States and Top Districts for Transactions or Registered Users |
| Growth and trends | Growth Trend, Growth Rate (QoQ/YoY), CAGR |
| KPIs | Five KPI cards |
| Layers | Map metric (transaction value, volume, users) with state and district levels |

## Limitations

- Brand data stops at 2022 Q1, so that chart uses its own period dropdown.
- Registered users cannot be split by transaction type, so that chart uses transactions when Registered Users is selected.
- District names are shown with their state because the same district name exists in more than one state.

## Project Structure

```
Project-4/
├── data/
│   ├── raw/
│   └── processed/
├── notebooks/
│   └── merge_prep.ipynb
├── dashboard/
│   └── phonepe_dashboard.twbx
├── screenshots/
├── docs/
└── README.md
```

## How to Use

1. Open the live dashboard link above in any browser.
2. Or open `dashboard/phonepe_dashboard.twbx` in Tableau Public Desktop (free).
3. To reproduce the data, run `notebooks/merge_prep.ipynb` from the `notebooks` folder.

## Author

Stuti Goyal