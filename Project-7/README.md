# Climate and Air Quality Germany

Heatwaves, warming trends and air pollution in the 16 German state capitals, 2015 to 2025,
built from the Open-Meteo APIs with a Python pipeline, a PostgreSQL star schema and a
Streamlit app.

This is Project 7 of my Labmentix Business Analytics internship.

**Live app: https://climate-air-quality-stutigoyal.streamlit.app/**

![Live app, Overview page](docs/screenshots/live_app_overview.png)

Data source: Open-Meteo.com (licence CC BY 4.0). Air quality values are the CAMS European
air quality reanalysis (about 11 km grid) served by Open-Meteo. They are modelled values,
not station measurements.

## What is in the database

| Table | Rows | Content |
|---|---|---|
| dim_city | 16 | The 16 state capitals with coordinates |
| dim_date | 4,018 | Every day from 2015-01-01 to 2025-12-31 |
| fact_weather_daily | 64,288 | Daily temperature, rain, wind and sunshine per city |
| fact_air_hourly | 1,542,912 | Hourly PM10, PM2.5, NO2 and ozone per city |
| fact_air_daily | 64,288 | Daily means and the ozone 8-hour maximum, built from the hourly table by SQL |
| etl_run_log | grows | One row per pipeline step and run |
| dq_results | grows | One row per data quality rule and check |

docs/ER_diagram.png shows the relationships and docs/Data_dictionary.pdf describes every column.

## How the pipeline works

```
Open-Meteo APIs
      |  (Prefect flow, 32 extract tasks, 3 retries each)
      v
data/raw/openmeteo/*.json      raw layer, saved unchanged
      |
      v
load: upsert into dim_city, dim_date, fact_weather_daily, fact_air_hourly
      |
      v
data quality gate (14 staging rules)     an ERROR rule that fails stops the run
      |
      v
fact_air_daily built by SQL (sql/04_build_fact_air_daily.sql)
      |
      v
data quality gate (3 mart rules)
      |
      v
Streamlit app reads PostgreSQL only (cached queries)
```

Design decisions:

- **Raw layer first.** Every API response is stored as JSON before anything else happens.
  The database can be rebuilt from these files with no API call (`--skip-extract`).
- **Idempotent loads.** Every load is an upsert on the primary key. A second run reports
  all rows as unchanged.
- **Two modes.** `full` fetches all 11 years. `incremental` fetches the last 10 days before
  the run date, which overlaps the previous run so late corrections are picked up.
- **Run log.** Every step writes to `etl_run_log` with its start, end, status, row counts
  and any error text.
- **Quality gate.** 17 rules (13 ERROR, 4 WARN) write to `dq_results`. The list is in
  docs/Data_dictionary.pdf.
- **UTC and NULL.** All timestamps are UTC. A value that is missing in the source stays NULL.
- **Secrets.** The database URL is read from `.env`, which is not committed.

## Run it yourself (Windows, Anaconda PowerShell)

**1. Get the code and create the environment**

```powershell
git clone https://github.com/stutigoyal8999/Labmentix_Internship_Business-Analytics.git
cd Labmentix_Internship_Business-Analytics\Project-7
conda create -n climate-env python=3.11 -y
conda activate climate-env
pip install -r requirements.txt
```

**2. Create the database** (PostgreSQL 16 or newer), either natively:

```powershell
psql -U postgres -c "CREATE USER analyst WITH PASSWORD 'your_password';"
psql -U postgres -c "CREATE DATABASE climate OWNER analyst;"
```

or with Docker: `docker compose up -d` (user `analyst`, password `change_me`, database `climate`).

**3. Configure the connection.** Copy the example file and put your password in it:

```powershell
copy .env.example .env
```

`.env` must contain one line, `DATABASE_URL=postgresql+psycopg2://analyst:<password>@localhost:5432/climate`.

**4. Create the tables and run the whole pipeline with one command**

```powershell
python -m src.load.schema
python -m src.pipeline
```

The first run downloads 352 files (11 years, 16 cities, weather and air quality). It pauses
between requests and waits when the API answers 429 (too many requests), so it takes some
minutes. Files that are already valid are not downloaded again.

Other useful runs:

```powershell
python -m src.pipeline --mode incremental                       # last 10 days only
python -m src.pipeline --mode incremental --as-of 2026-01-01    # pretend today is 1 Jan 2026
python -m src.pipeline --skip-extract                           # rebuild from data/raw, no API
python -m src.quality.checks                                    # run the quality rules only
```

**5. Run the SQL analysis.** sql/03_analysis_queries.sql holds tasks 1 to 16. Results are
saved as CSV files in docs/query_results/.

```powershell
python -m src.analysis.run_queries            # all tasks
python -m src.analysis.run_queries --task 7   # one task
python -m src.analysis.task16                 # EXPLAIN ANALYZE before and after the materialized view
```

**6. Start the app**

```powershell
python -m streamlit run app/streamlit_app.py
```

**7. Run the tests**

```powershell
python -m pytest
```

There are 62 tests. They use a temporary schema for the database tests. The app page tests
run when the real database holds data and are skipped otherwise. The tests include SQL results
that I calculated by hand on a small data set, a test that the second load changes no rows, and
a check that the app never calls the API.

## The Streamlit app

The sidebar has the filters city, year range and pollutant. Pages:

1. **Overview**: hottest day, number of heatwaves, cleanest and most polluted city, hot days per year.
2. **Heatwave Calendar**: calendar heatmap of the daily maximum for one year and city, heatwave days outlined, and a table of all heatwaves.
3. **Warming stripes**: one stripe per year from annual mean anomalies, with the trend, its R squared and a warning that 11 years are too few for a climate trend.
4. **City comparison**: hot days, frost days, rain, sunshine and PM2.5 for all 16 cities, plus a radar chart.
5. **Air quality**: daily values with the WHO guideline line and the days above it.
6. **Weather vs pollution**: scatter plot with a regression line calculated in SQL, filtered by rain days and wind range.
7. **Data health**: the run log, the latest result of every quality rule and a completeness heatmap.

The footer of every page reads "Source: Open-Meteo.com". Screenshots are in docs/screenshots/.

### Live deployment

The app runs on Streamlit Community Cloud at https://climate-air-quality-stutigoyal.streamlit.app/.
The database is a free Neon PostgreSQL project, filled by running this same pipeline against it
with `python -m src.pipeline --skip-extract` (same row counts as the local database). The
connection string is a Streamlit secret called `DATABASE_URL` and is never in GitHub. The deployed
app installs only `app/requirements.txt`. Two things differ online: the free database sleeps after a few
minutes, so the first load after a quiet period can take a few seconds, and the Data health page
shows the run log of the online database (the load run), not the full local run log.

## Findings in short

- The highest daily maximum in the data is 39.4 degrees Celsius (Mainz on 30 June 2019 and Hamburg on 20 July 2022).
- 200 heatwaves (3 or more days at 30 degrees or above) occurred across the 16 cities. In June to August, 2018 had the most hot days across all cities (250), followed by 2019 (248) and 2022 (221).
- Berlin has the highest average PM2.5 (11.9 micrograms per cubic metre) and Kiel the lowest (9.0).
- Wind and particulate matter are negatively correlated, and rain days are cleaner than dry days.
- Every city shows a warming slope in the annual means, but with only 11 years and low R squared values this describes the period and is not evidence of a long-term trend.
- A materialized view made the rolling 8-hour ozone query about 199 times faster (7,393 ms to 37 ms) and a one-city, one-year lookup about 2,200 times faster (448.6 ms to 0.2 ms). The timings are from my laptop.

## Limitations

- **Modelled data.** The air quality values come from a reanalysis model on a coarse grid, not from station sensors. The weather values are also modelled. Sunshine hours look higher than the station figures I know of (I have not checked this against station records), so I compare cities with each other and not with official figures.
- **One point per city.** Each city is a single coordinate, so city-wide variation is not captured.
- **Short period.** 11 years cannot support climate trend statements.
- **Correlation only.** Wind, rain and pollution all change with the season, so the scatter plots do not show cause.
- **One data quality warning.** The rule "PM2.5 is not above PM10" fails on 6,646 hourly rows. It is a WARN rule, so it is reported and the pipeline continues.

## Folder structure

```
Project-7/
  app/            Streamlit app (streamlit_app.py, common.py, db.py, queries.py, charts.py, views/)
  src/            extract/, transform/, load/, quality/, analysis/, config.py, pipeline.py
  sql/            01_schema, 02_indexes, 03_analysis_queries, 04_build_fact_air_daily, 05_task16_mv_o3_max8h
  tests/          pytest tests
  notebooks/      API exploration notebook
  docs/           ER diagram, data dictionary, query results, screenshots
  data/raw/       raw JSON from the API (not committed)
  logs/           extract and pipeline logs (not committed)
```

## Author

Stuti Goyal
