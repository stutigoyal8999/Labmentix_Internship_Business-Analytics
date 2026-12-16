# Tourism Experience Analytics: Classification, Prediction and Recommendation

**Live app:** https://tourism-analytics-stuti.streamlit.app/

An end-to-end analytics project on 49,208 tourist visits to 30 attractions in Indonesia (Bali, Malang and Yogyakarta). It cleans and merges ten raw tables, explores visitor behaviour, predicts attraction ratings and visit mode, recommends attractions, and serves everything in a Streamlit app.

## What the app does

| Page | What it shows |
|---|---|
| Popular attractions | Most visited attractions coloured by rating, popularity vs satisfaction, hotspot map, seasonality and yearly trend |
| Regions and segments | Top origin countries and regions, visit-mode mix by continent, a segment explorer for each type of traveller |
| Recommendations | Ranked suggestions from country and visit mode, or from attractions already visited |
| Visit-mode prediction | Probability of Couples, Family, Friends, Solo or Business for a described visit |

## Results

| Task | Best model | Result on unseen test data |
|---|---|---|
| Rating prediction (regression) | LightGBM, tuned | R² 0.142, RMSE 0.918, MAE 0.715 (baseline R² -0.001) |
| Visit-mode prediction (classification) | LightGBM, tuned | Accuracy 59.1%, macro-F1 0.464, weighted-F1 0.571 |
| Attraction recommendation | Hybrid (popularity + item CF + content) | MAP@5 0.533, hit rate@5 81% (popularity alone: 0.464, 77%) |
| New-user recommendation | Country + visit-mode popularity | Hit rate@5 68.3% (global popularity: 63.7%) |

Ratings are hard to predict from visit and visitor attributes alone, because most of the variation is individual taste. The models still beat their baselines, and I report where they do not (for example, SVD and ALS lose to simpler methods on this thin data).

## Key findings

- **Hotspots:** Sacred Monkey Forest Sanctuary takes 25% of all visits. Bali has 87.5% of visits.
- **Problem area:** Kuta Beach is the worst-rated large hotspot (3.41 stars across 2,641 visits). Beaches average 3.85 stars, the weakest major attraction type.
- **Strongest attractions:** Waterbom Bali (4.65 stars) and Bromo Tengger Semeru (4.61 stars) are rated highest.
- **Visitors:** Australia is the largest source market (26% of travellers), then the UK, the US, Indonesia and Singapore.
- **Seasonality:** August is the busiest month and February the quietest; the dry season has 54% of visits.
- **Traveller types:** Couples are 41% of visits; Water Parks are 61% Family; Western Europe skews to Couples.
- **Disruption:** Visits peaked in 2016 (11,772), fell 54% by 2019, and almost disappeared after 2020 (491 visits in 2020, 34 in 2021, 239 in 2022).

## Data and methods

- **Data:** ten Excel tables (transactions, users, cities, countries, regions, continents, visit modes, attraction types, attractions, and extra attraction data).
- **Cleaning:** placeholders and inconsistent country names fixed; 3,722 duplicate visits removed; wrong attraction locations in the source (Bali mapped to Africa) corrected with area and coordinates. Every step is logged in `data/processed/cleaning_log.csv`.
- **Leakage control:** one stratified 80/20 split, made before any target-based feature. Attraction and country average ratings use 5-fold out-of-fold means.
- **Metrics:** R², RMSE, MAE for ratings; accuracy, macro-precision, macro-recall and macro-F1 for visit mode (Business is only about 1% of visits, so macro metrics matter); precision, recall, MAP and hit rate at 5 for recommendations.

## Project structure

```
Project-5/
├── app.py                  Streamlit app
├── requirements.txt        pinned dependencies
├── data/
│   ├── raw/                original Excel files
│   └── processed/          cleaned data, cleaning log, results tables
├── models/                 saved models and lookup files used by the app
└── notebooks/
    ├── data_preparation.ipynb
    ├── eda.ipynb
    ├── regression.ipynb
    ├── classification.ipynb
    └── recommendation.ipynb
```

## Run it locally

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## Limitations

- The data covers 30 attractions in one country, and about 79% of travellers have a single visit, so personalised recommendations are only modestly better than popularity.
- Business travellers are about 1% of visits, so that class is predicted poorly (16% recall).
- Visits span 2013 to 2022, including the pandemic collapse, so trends reflect that period.