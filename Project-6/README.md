# Bundesliga Match Intelligence

Elo ratings, Monte Carlo season simulations and the truth about home advantage, built on the OpenLigaDB API.

This is Project 6 of my Labmentix Business Analytics internship. I load 16 seasons (2010/11 to 2025/26) of the 1. and 2. Bundesliga into PostgreSQL, check the data with 19 quality rules, rate every team with an Elo model, simulate every season 10,000 times, and show the results in a seven-page Streamlit app.

**Live app:** [https://bundesliga-match-intelligence-stutigoyal.streamlit.app/](https://bundesliga-match-intelligence-stutigoyal.streamlit.app/)

The full report is in [docs/DOCUMENTATION.md](docs/DOCUMENTATION.md).

## Results in numbers

| Item | Value |
|---|---|
| Matches loaded | 9,792 (32 league-seasons of 306 matches) |
| Goals loaded | 27,888 (95 broken goal rows quarantined) |
| Data-quality rules | 19 (9 ERROR rules protect the structure and the model tables, 10 WARN rules record known weaknesses of the source) |
| Elo test result (2019 to 2025, 4,284 matches) | Brier 0.6138 against 0.6506 for the naive baseline |
| Simulation | 10,000 seasons for each of 32 league-seasons and matchdays 0 to 34, 20,160 rows |
| SQL queries | Q1 to Q18 from the brief, plus bonus queries Q19a to Q19e |
| Automated tests | 57 pytest tests |

## Project structure

```
Project-6/
  sql/            schema.sql, indexes.sql, analysis_queries.sql
  src/
    extract/      fetch_raw.py        API download with cache and 1 s pause
    transform/    parse.py            raw JSON to tidy tables
    load/         schema.py, upsert.py, load_raw.py, load_validation.py, run_log.py
    quality/      rules.py, runner.py, run.py     19 data-quality rules
    models/       elo.py, evaluate.py, run_elo.py, simulate.py, run_sim.py
    pipeline.py   one command for everything
  app/            Streamlit app (main.py, common.py, views/)
  tests/          57 pytest tests
  notebooks/      api_exploration.ipynb   exploration, analysis queries and insights
  docs/           DOCUMENTATION.md, data_dictionary.md, diagrams, screenshots
  data/raw/       cached API files        data/quarantine/   rejected goal rows
```

## Setup (Windows PowerShell)

1. Install PostgreSQL and create a database and user, for example database `capstone`, user `analyst`.
2. Create the environment and install the packages:

```powershell
conda create -n bundesliga-env python=3.11 -y
conda activate bundesliga-env
pip install -r requirements.txt
pip install -U streamlit plotly
```

3. Copy `.env.example` to `.env` and put the real password into `DATABASE_URL`. The file `.env` is git-ignored.

```
DATABASE_URL=postgresql+psycopg2://analyst:YOUR_PASSWORD@localhost:5432/capstone
```

## Run the pipeline

```powershell
python -m src.pipeline                      # incremental mode (default)
python -m src.pipeline --mode full          # rebuild everything from the raw files
python -m src.pipeline --mode full --refresh-raw   # download every raw file again first
python -m src.pipeline --skip-extract       # work offline with the files already in data/raw
```

The first run on an empty database takes about 5 minutes (most of it is the 10,000-season simulation). Exit codes: 0 success, 1 a stage failed, 2 the data-quality gate is closed.

## Run the tests

```powershell
python -m pytest
```

## Start the app

```powershell
python -m streamlit run app/main.py
```

The app only reads from PostgreSQL (SQL queries cached with `@st.cache_data`). It needs a recent Streamlit (I used 1.69).

## Pages of the app

The app is live at [https://bundesliga-match-intelligence-stutigoyal.streamlit.app/](https://bundesliga-match-intelligence-stutigoyal.streamlit.app/). It runs on Streamlit Community Cloud and reads from a hosted PostgreSQL database (Neon). Locally it reads the database in `.env`.

| Page | What it answers |
|---|---|
| Time Machine | The table and title chances of any league, season and matchday |
| Team Profile | Elo history, titles and seasons of one team |
| Match Predictor | Win, draw and loss probabilities and the most likely scorelines for any pairing |
| Title Race | How the title probabilities moved during a season |
| Home Advantage | Home win rate per season and the ghost-game (COVID) periods |
| Model Report Card | How well the Elo model predicted the test seasons |
| Data Health | Last pipeline run and the result of every data-quality rule |

## Data source

[OpenLigaDB](https://www.openligadb.de/) is a free community API and needs no key. I wait one second between calls and cache every raw response in `data/raw/`.
