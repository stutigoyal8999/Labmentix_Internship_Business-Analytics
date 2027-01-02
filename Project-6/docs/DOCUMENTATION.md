# Bundesliga Match Intelligence: Elo Ratings, Season Simulations and the Truth About Home Advantage

**Project 6, Labmentix Business Analytics internship**
**Author:** Stuti Goyal, MBA (Business Analytics), IILM University
**Live app:** [https://bundesliga-match-intelligence-stutigoyal.streamlit.app/](https://bundesliga-match-intelligence-stutigoyal.streamlit.app/)  
**Repository:** https://github.com/stutigoyal8999/Labmentix_Internship_Business-Analytics (folder `Project-6`)

## Contents

1. [Summary](#1-summary)
2. [Business questions](#2-business-questions)
3. [Data source and extraction](#3-data-source-and-extraction)
4. [Workflow and architecture](#4-workflow-and-architecture)
5. [Database design](#5-database-design)
6. [Data quality](#6-data-quality)
7. [Elo model and evaluation](#7-elo-model-and-evaluation)
8. [Monte Carlo season simulation](#8-monte-carlo-season-simulation)
9. [SQL analysis and key insights](#9-sql-analysis-and-key-insights)
10. [Query performance (EXPLAIN ANALYZE)](#10-query-performance-explain-analyze)
11. [Pipeline, error handling and tests](#11-pipeline-error-handling-and-tests)
12. [Streamlit app](#12-streamlit-app)
13. [Challenges and solutions](#13-challenges-and-solutions)
14. [Limitations and future work](#14-limitations-and-future-work)
15. [How to reproduce](#15-how-to-reproduce)

---

## 1. Summary

I built a complete data project around 16 seasons (2010/11 to 2025/26) of the 1. and 2. Bundesliga. The data comes from the free OpenLigaDB API. One command, `python -m src.pipeline`, downloads the data, loads it into PostgreSQL, checks it with 19 data-quality rules, fits an Elo rating model, runs 10,000 Monte Carlo simulations for every league-season and matchday, and writes everything to SQL tables. A seven-page Streamlit app reads those tables.

| Item | Result |
|---|---|
| Matches | 9,792 (32 league-seasons of 306 matches) |
| Goals | 27,888 stored, 95 broken goal rows quarantined |
| Official-table check | 18 team-seasons differ from the official table, all in the 2. Bundesliga 2010/11, and all documented |
| Data-quality rules | 19 rules, 12 pass, 7 fail, all 7 failures are WARN rules, 0 ERROR failures |
| Elo model (fitted on 2010 to 2018) | K = 15, home bonus 62.5 points, draw width 108 |
| Test result, 2019 to 2025 (4,284 matches) | Brier score 0.6138 for Elo, 0.6150 for plain Elo, 0.6506 for the naive baseline |
| Simulation | 10,000 seasons, 20,160 result rows |
| SQL queries | Q1 to Q18 as in the brief, plus bonus queries Q19a to Q19e |
| Tests | 57 pytest tests, all passing |

The three findings I find most interesting:

1. **Home advantage is real but modest, and the "ghost games" effect is weak.** The 1. Bundesliga home win rate averaged 44.7% over 16 seasons. It was 45.7% before COVID and 39.9% in the 388 matches played in mostly empty stadiums, a drop of 5.8 points that is only just beyond what chance would produce. The 2. Bundesliga shows no drop at all.
2. **Elo ratings carry real information.** The model beats the naive baseline in every one of the seven test seasons, and its probabilities are well calibrated. Even so, the favourite wins only 48.3% of matches, because football has many draws and upsets.
3. **The model is blind to league strength.** Promoted teams are mis-rated because both leagues share one rating pool. The correlation between a team's rating before promotion and its first Bundesliga points is 0.04. The clearest cases are Greuther Fürth 2012 (expected 58.1 points, collected 21) and Hertha 2011 (expected 60.2, collected 31).

## 2. Business questions

The brief asks for a decision-support view of Bundesliga football. I turned it into five questions:

1. How strong is each team at any point in time, and how does that strength change?
2. How likely is each team to win the title, finish in the top four, or be relegated, at any matchday of a season?
3. How big is home advantage, and did it disappear when stadiums were empty?
4. How good are the model's predictions, measured honestly on seasons it never saw?
5. How can I trust the data? Which parts are complete, and which are weak?

## 3. Data source and extraction

**Source.** OpenLigaDB (`api.openligadb.de`) is a free community API with no key. I use two endpoints:

| Endpoint | Content | Use |
|---|---|---|
| `getmatchdata/{league}/{season}` | All matches of a season with results, goals, venue and attendance | `fact_match`, `fact_goal`, dimensions |
| `getbltable/{league}/{season}` | The official final table | `table_validation` |

Leagues are `bl1` and `bl2`, seasons 2010 to 2025, so 2 × 16 = 32 league-seasons and 64 raw files (32 match files and 32 table files).

**Extraction rules** (`src/extract/fetch_raw.py`):
- One second between API calls.
- Every response is saved as a JSON file in `data/raw/`. A file that already exists is never downloaded again, so the raw layer is a permanent copy of the source.
- A failed call is retried up to 3 times (waiting 2 s, then 4 s, then 6 s). In incremental mode, if the API cannot be reached, the cached copy is used.
- A completeness report lists every league-season with its match count and how many matches are finished, and marks it complete only if all 306 are present and finished.

**Result.** Extraction of an empty cache downloads 64 files. On my real runs the second run reported "0 downloaded, 64 cached", and an incremental run reported "4 downloaded, 60 cached" (the newest season of both leagues, for both endpoints).

## 4. Workflow and architecture

![Pipeline flow](pipeline_flow.png)

| Stage | What it does | Writes to |
|---|---|---|
| schema | Creates tables, views and indexes if they do not exist | all tables |
| extract | Downloads raw JSON, with cache and pause | `data/raw/` |
| load | Parses the raw files and upserts them | `dim_league`, `dim_team`, `dim_venue`, `fact_match`, `fact_goal` |
| validate | Rebuilds every season table from the matches and compares it with the official table | `table_validation` |
| dq_core | Runs the 15 core rules. A failing ERROR rule closes the gate | `dq_results` |
| elo | Fits the model on 2010 to 2018, rates every match | `elo_rating`, `match_prediction`, `elo_params` |
| dq_marts | Runs the rules on the model tables | `dq_results` |
| simulate | 10,000 Monte Carlo seasons per league-season and matchday | `sim_results` |
| dq_marts (final) | Runs the rules again, now including `sim_results` | `dq_results` |

Design decisions:
- **Layers.** Raw files, then tidy tables, then model tables ("marts"). The raw layer is never changed, so I can rebuild everything from it.
- **Idempotent loads.** Every load is an upsert (`INSERT ... ON CONFLICT DO UPDATE`), so running the pipeline twice gives the same database.
- **Two modes.** Full mode rebuilds everything from the raw files. Incremental mode (the default) downloads only the newest season and loads only matches whose `last_update_utc` is newer than the stored watermark. If nothing changed, it skips the Elo and simulation stages.
- **Every step is logged** in `etl_run_log` with start, end, status, row counts, watermark and error message.
- **Models read only SQL tables** and the app reads only SQL, so the data lineage is always visible in the database.

## 5. Database design

![ER diagram](er_diagram.png)

The schema is a small star schema around `fact_match`, with model outputs and operational tables next to it. The full DDL is in `sql/schema.sql` and every column is described in [data_dictionary.md](data_dictionary.md).

| Group | Tables | Grain |
|---|---|---|
| Dimensions | `dim_league`, `dim_team`, `dim_venue` | One row per league, team or venue |
| Facts | `fact_match`, `fact_goal` | One row per match, one row per goal |
| Validation | `table_validation` | One row per team-season |
| Model outputs | `elo_rating`, `match_prediction`, `elo_params`, `sim_results` | Per team and match, per match, per parameter, per team-matchday |
| Operations | `etl_run_log`, `dq_results` | One row per pipeline step, one row per rule check |
| Views | `fact_team_match`, `v_season_table` | Two rows per finished match, one row per team-season |

Integrity is enforced by the database itself, not only by my code:
- Primary keys on every table and foreign keys on every reference.
- `CHECK` constraints: home team differs from away team, matchday between 1 and 34, goals and attendance not negative, probabilities between 0 and 1, and `points_diff = computed_points - official_points`.
- A unique constraint `uq_match_fixture` on (league, season, home team, away team), so the same fixture cannot be loaded twice.

Indexes (`sql/indexes.sql`): `ix_match_league_season_day`, `ix_goal_match`, `ix_elo_match`, `ix_dq_run`, and the two indexes `ix_match_home_kickoff` and `ix_match_away_kickoff` that I added after the EXPLAIN ANALYZE test (section 10).

The view `fact_team_match` turns every match into two rows, one per team, with goals for, goals against and points. Season tables, streaks and rolling form are all built on it.

## 6. Data quality

I check the data with 19 rules in `src/quality/rules.py`. Each run writes one row per rule into `dq_results`. There are two severities:

- **ERROR** rules protect the structure. If a core ERROR rule fails, the gate closes: the pipeline stops with exit code 2 and the model tables are not touched.
- **WARN** rules record known weaknesses of the source. They never stop the pipeline, because I cannot repair the source, but anyone can see how complete the data is.

| Stage | Severity | Rule | What it checks |
|---|---|---|---|
| core | ERROR | `season_has_306_matches` | Every league-season has 306 matches |
| core | ERROR | `team_season_17_home_17_away` | Every team plays 17 home and 17 away matches per season |
| core | ERROR | `finished_match_has_final_score` | Every finished match has a final score |
| core | ERROR | `validation_covers_every_team_season` | Every team-season has a row in `table_validation` |
| core | ERROR | `validation_exceptions_documented` | Every difference from the official table has an explanation |
| marts | ERROR | `elo_rating_in_range` | Ratings stay between 1000 and 2200 |
| marts | ERROR | `elo_two_rows_per_match` | Every rated match has exactly two Elo rows |
| marts | ERROR | `prediction_probabilities_sum_to_one` | Home, draw and away probabilities add up to 1 |
| marts | ERROR | `sim_title_probabilities_sum_to_one` | Title probabilities of every simulated table add up to 1 |
| core | WARN | `goal_rows_match_final_score` | Number of goal rows equals the goals in the final score |
| core | WARN | `goal_running_score_ends_at_final_score` | The last running score equals the final score |
| core | WARN | `goal_minute_known` | At most 5% of goals have no minute |
| core | WARN | `goal_minute_in_range` | Goal minutes lie between 0 and 120 |
| core | WARN | `goal_scorer_known` | At most 5% of goals have no scorer id |
| core | WARN | `halftime_score_present` | Finished matches also have a halftime score |
| core | WARN | `halftime_not_above_final` | Halftime score never exceeds the final score |
| core | WARN | `attendance_plausible` | Attendance is not above 90,000 |
| core | WARN | `attendance_recorded` | At most half of the matches have no attendance |
| core | WARN | `kickoff_in_season_window` | Kickoff lies inside the season window |

**Result of the real run:** all 9 ERROR rules pass, so the gate is open. Seven of the 10 WARN rules fail, and each failure is a weakness of the source that I met during the analysis:

| Failing WARN rule | Failed rows | Meaning |
|---|---|---|
| `goal_rows_match_final_score` | 282 of 9,792 matches (2.9%) | 239 of the 267 matches with too few goal rows are in 2010 and 2011, where the API has no goal list for many matches |
| `goal_running_score_ends_at_final_score` | 4 of 8,872 matches | The running score in the goal rows is stored the wrong way round or goes beyond the final score |
| `goal_minute_known` | 3,304 of 27,888 goals (11.8%) | The source gives no minute, in some seasons for a third of the goals |
| `goal_minute_in_range` | 1 goal | Goal 4441 has minute 901, most likely a typing error for 90+1 |
| `goal_scorer_known` | 3,349 goals (12.0%) | The source gives only the score for these goals |
| `attendance_plausible` | 1 match | 450,000 spectators for a Köln home match |
| `attendance_recorded` | 7,220 of 9,792 matches (73.7%) | The source leaves attendance empty for most seasons |

**Table validation.** For every league-season I rebuild the table from `fact_match` alone and compare the points with the official table from the API. Only the 18 team-seasons of the 2. Bundesliga 2010/11 differ, because the API returns an empty official table for that season. Each of the 18 rows carries an explanation in `table_validation.explanation`. Because the official table is empty there, the check for that season is that my champion and point totals agree with known football history. My rebuilt champions match the real champions in all 32 league-seasons.

**Quarantine.** 95 goal rows (0.34% of all goals) are not loaded into `fact_goal`: one goal has no score at all, and 94 have a running score of 0-0, which is a placeholder and not a goal. They are saved in `data/quarantine/rejected_goals.csv`, so nothing disappears silently.

![Data quality results](screenshots/dq_results.png)

## 7. Elo model and evaluation

**Model.** Every team has one rating that starts at 1500. After each match the winner takes points from the loser, and a bigger goal difference moves more points. A new team starts at the average rating of the teams already rated in its league. Before a match I add a home bonus to the home team's rating and convert the rating difference into three probabilities (home win, draw, away win) with an ordered-logit model. The draw width controls how likely a draw is.

**No leakage.** I fit the three settings only on the seasons 2010 to 2018 and test on 2019 to 2025 without changing anything. Every prediction uses only ratings from before that match. A pytest rewrites all later results and confirms that no earlier rating changes.

**Fitted settings:** K = 15, home bonus = 62.5 rating points, draw width = 108.

**Score.** I use the multiclass Brier score (0 is perfect, 0.667 is guessing one third each time). The naive baseline always predicts the home, draw and away shares of the training seasons.

| Model | Brier score, 4,284 test matches |
|---|---|
| Naive baseline | 0.6506 |
| Plain Elo (no goal-difference multiplier) | 0.6150 |
| Elo with goal-difference multiplier | **0.6138** |

The error of the Elo model is about 5.7% lower than the baseline. The goal multiplier helps only a little (0.0012).

| Evidence | Finding |
|---|---|
| Per season (Q17c) | Elo beats the baseline in every test season. The gap is between 0.031 (2021) and 0.048 (2023). Best season 2023 (0.5977), hardest 2024 (0.6307) |
| Overfitting | On the training seasons the model scored 0.6228, so it does not do worse on unseen seasons |
| Favourites (Q17a) | The favourite won 48.3%, the match was drawn in 25.4%, and the favourite lost in 26.3% |
| Calibration (Q17b) | In bands with more than 500 matches, predicted and observed shares are mostly within 3 points. Example: home win 50 to 60%: 54.6% predicted, 53.1% observed |
| Weak spots | Away teams given 20 to 30%: predicted 24.9%, observed 30.0% (1,360 matches). The home bonus fitted on 2010 to 2018 is probably a little too generous for recent seasons. Strong favourites (home win 60 to 70%) are slightly overrated: 64.5% predicted, 61.3% observed |
| Draws | 77% of all matches get a draw probability between 20 and 30%. The model is right about draws on average, but cannot tell which matches end level |

![Model report card](screenshots/app_6a_model_report_card.png)
![Calibration](screenshots/app_6b_model_report_card_calibration.png)

## 8. Monte Carlo season simulation

For a chosen league, season and matchday, the matches up to that day keep their real results. Every remaining match is played with random goals, 10,000 times.

- **Goals** are Poisson distributed. The mean goals of a team depend on the Elo difference (home bonus included): `log(mean goals) = a + b × (Elo difference) / 400`, with separate coefficients for the home and the away team. I fitted them on the training seasons only (IRLS regression) and stored them in `elo_params` (`goal_a_home`, `goal_b_home`, `goal_a_away`, `goal_b_away`).
- **Ratings** stay frozen at their value after the chosen matchday.
- **Table tie-break:** points, goal difference, goals scored, then a random draw.
- **Outputs per team:** `p_title` (first place), `p_top4`, `p_relegation` (bottom two places) and `expected_points`.
- **Speed.** The simulation is vectorised with matrix multiplication. One full run (32 league-seasons × matchdays 0 to 34 × 10,000 seasons) takes about 3 to 4 minutes on my laptop (195 s in the pipeline run) and writes 20,160 rows.
- **Reproducible.** The random generator is seeded for each (seed, league, season, matchday), so the same run gives the same numbers.

**Does it work? (Q19a to Q19e)**

| Check | Result |
|---|---|
| Bayern 2013 to 2022 | The simulation gave Bayern 0.80 to 0.98 before the season in each of these ten years, and Bayern won all ten. The average probability was 0.90, so about 9 titles were expected |
| Champion's probability over time (Q19b) | 0.655 before the season, 0.780 after matchday 10, 0.861 after matchday 20, 0.940 after matchday 25, 0.970 after matchday 30, 1.000 after matchday 34. A model without information would give every team about 0.056 |
| Fair test only | K, home bonus and goal model were fitted on 2010 to 2018, so 2019 to 2025 is the fair test. There the champion's average pre-season probability was 0.65, almost the same as the 0.655 over all 16 seasons |
| Leverkusen 2023/24 (Q19e) | Pre-season title chance 0.9%. After matchday 25 it jumped to 95%, and Bayern fell from 83% (matchday 10) to 5% (matchday 25) |
| Over-performers (Q19c) | Stuttgart 2023 (+35.8 points above expectation), Leverkusen 2023 (+35.2), Frankfurt in the 2. Bundesliga 2011 (+29.8) |
| Under-performers (Q19d) | Greuther Fürth 2012 (−37.1), Hertha 2011 (−29.2), Karlsruhe in the 2. Bundesliga 2016 (−28.0) |

The 2010 rows carry no information: all teams start at 1500, so every team has a title chance of about 1/18. This is why Dortmund's 0.0554 before 2010 looks so low.

![Title race](screenshots/app_4_title_race.png)

## 9. SQL analysis and key insights

All 18 queries from the brief are in `sql/analysis_queries.sql`, each numbered and explained. The bonus queries Q19a to Q19e (simulation checks) are at the end of the file. In the notebook `notebooks/api_exploration.ipynb`, every result has a Markdown cell with my insights. Here are the main ones.

### Home advantage and COVID (Q2, Q3, Q9)

- The 1. Bundesliga home win rate ranges from 38.6% (2024/25) to 49.0% (2016/17). With only 306 matches per season, one season's rate is uncertain by about ±5.5 points, so most changes from year to year are noise.
- Attendance cannot define the closed-doors period, because it is empty for most matches (Q3a: for example NULL in all 306 matches of 2023, 2024 and 2025). I therefore split the matches by **calendar period** (Q3c):

| Period (1. Bundesliga) | Matches | Home win rate |
|---|---|---|
| Before COVID | 2,966 | 45.7% |
| Transition | 12 | too small to read |
| Mostly empty stadiums (restart in May 2020 to June 2021) | 388 | 39.9% |
| Fans back (from July 2021) | 1,530 | 44.1% |

- The drop of 5.8 points is only just beyond what chance would produce with 388 matches (about ±5 points), so I read it as a hint, not as proof. The 2. Bundesliga shows no drop (43.1% before, 44.7% during, 43.5% after).
- Does a bigger crowd bring more home points? The raw correlation is weak (0.14 and 0.06). Relative to each stadium's own average it is about zero (−0.006 and −0.016). The weak raw link comes from strong clubs playing in bigger stadiums.

![Home advantage over the seasons](screenshots/app_5a_home_advantage_seasons.png)
![Ghost-game periods](screenshots/app_5b_home_advantage_ghost_games.png)

### Goals and drama (Q4 to Q10)

- Goals per match rose in the 1. Bundesliga from 2.75 to 2.93 (2010 to 2017) to 3.03 or higher since 2018, with the highest value (3.24) in 2025.
- Among goals with a known minute, the share grows during the match: 12.9% in the first quarter-hour and 19.7% between minute 76 and 90.
- The team leading at halftime wins 75.5% of the time in the 1. Bundesliga and loses only about 8%.
- Comebacks from 2 goals down are rare: 1.2% of the checked matches in the 1. Bundesliga and 1.0% in the 2. Bundesliga. The biggest comebacks are from 3 goals down, and there are 7 in 16 seasons.
- Late goals decide matches: in the 1. Bundesliga, 630 of 1,551 goals after minute 85 changed the result, and 92% of those were never reversed. That is about 36 match-deciding late goals per season.
- Lewandowski is top scorer in 8 of 16 seasons (peak 41 goals in 2020), Harry Kane in 2023, 2024 and 2025. Penalties are 5.9% of all goals.
- Dortmund has by far the biggest crowds: 78,067 on average over 83 matches with a recorded attendance.

### Records and form (Q13, Q14)

- Bayern's **53 matches without defeat** (3 November 2012 to 29 March 2014) reproduce the known Bundesliga record, which confirms that my query and my data are correct. Leverkusen follows with 35 and Dortmund with 31.
- Bayern's rolling form in 2025 never dropped below 10 of 15 points.

### Elo and promotion (Q15 to Q17)

- 32 teams were promoted in 15 seasons. They collected 35.8 points on average in their first Bundesliga season, and 11 of them (34.4%) finished in the bottom three.
- The Elo rating before promotion has a correlation of only 0.04 with those points, because a rating only compares a team with the teams of its own league.
- Bayern's highest rating is 1973.72 after matchday 31 of 2025/26 (25 April 2026). The ten highest ratings in the data set all belong to Bayern in that season.

![Team profile](screenshots/app_2_team_profile.png)

### Data completeness (Q11, Q12)

- 282 of 9,792 matches (2.88%) have a different number of goal rows than goals in the final score. 239 of the 267 matches with too few rows are from 2010 and 2011. From 2012 to 2025 only 43 of about 4,284 matches (about 1%) do not add up.
- For goals per match I therefore use the final score and not the goal rows, and for goal-level queries (Q6, Q7) I use only matches whose goal rows reproduce the final score.

## 10. Query performance (EXPLAIN ANALYZE)

I tested Q14 (rolling form of one team) with `EXPLAIN (ANALYZE, BUFFERS)`, seven runs each, before and after adding two indexes. The full plans are saved in `docs/explain_q14_before.txt` and `docs/explain_q14_after.txt`.

| | Before | After |
|---|---|---|
| Plan for the away side of the view | `Seq Scan` on `fact_match` | `Bitmap Index Scan` on `ix_match_away_kickoff` |
| Plan for the home side | Existing index `uq_match_fixture` | `Bitmap Index Scan` on `ix_match_home_kickoff` |
| Buffers (8 KB pages) read | 350 | 124 (65% fewer) |
| Median execution time | about 1.7 ms | about 0.8 ms |

The page count is the reliable number. Millisecond timings vary from run to run (a later repeat of the test gave smaller time gains), but the buffers are always 350 and 124. In absolute terms the gain is about one millisecond, because the table has only 9,792 matches. What matters is how the cost grows: without the index it grows with the whole table, with the index only with the matches of one team. I keep the indexes because my pipeline loads in batches and the extra insert cost is small.

A different kind of problem was the slow Q7a (section 13). There, the fix was to rewrite the query and not to add an index.

## 11. Pipeline, error handling and tests

**One command:** `python -m src.pipeline` (add `--mode full` to rebuild everything).

| Feature | How I did it |
|---|---|
| Raw layer | Every API response is saved in `data/raw/` and never changed |
| Idempotent loads | Upserts with `ON CONFLICT DO UPDATE`. Running twice does not change any row count |
| Incremental mode | Re-downloads the newest season only. Loads only matches with `last_update_utc` newer than the watermark stored in `etl_run_log`. Skips Elo and simulation when nothing changed (`--force-models` overrides) |
| Full mode | Uses all raw files, upserts every row, recomputes the models |
| Run log | Every stage writes a row to `etl_run_log` (status, rows, watermark, error), and the whole run is logged as `pipeline_full` or `pipeline_incremental` |
| Retries | Every stage gets 3 attempts (waits of 2 s and 4 s). A permanent error and a failed quality gate are never retried, because running the same check again cannot fix the data |
| Quality gate | A failing core ERROR rule stops the run before the model tables are touched. Exit codes: 0 success, 1 stage failed, 2 gate closed |
| Fallback | If the API cannot be reached, the cached raw files are used |
| Configuration | Database URL in `.env` (git-ignored), template in `.env.example` |

**Real runs on my laptop.**

| Run | Result |
|---|---|
| Full | extract "0 downloaded, 64 cached"; load 9,792 matches; validate 576 team-seasons, 18 with a points difference; dq_core "8 of 15 rules passed, gate open"; Elo test Brier 0.6138 in 28 s; dq_marts 4 of 4; simulate 20,160 rows in 194.9 s |
| Incremental | extract "4 downloaded, 60 cached"; load "0 matches changed"; models skipped; dq_marts (final) 4 of 4 |

("8 of 15" counts passed rules: the 5 ERROR rules and 3 WARN rules pass, and 7 WARN rules fail, which does not close the gate.)

![Full pipeline run](screenshots/pipeline_full_run.png)
![Incremental pipeline run](screenshots/pipeline_incremental_run.png)
![etl_run_log, part 1](screenshots/etl_run_log_1.png)
![etl_run_log, part 2](screenshots/etl_run_log_2.png)

**Tests: 57 pytest tests, all passing** (`python -m pytest`).

| File | Tests | What it covers |
|---|---|---|
| `tests/test_parse.py` | 3 | Parsing of the raw JSON, result types, goal rows |
| `tests/test_quality.py` | 13 | Every kind of rule on small test databases, gate behaviour |
| `tests/test_elo.py` | 10 | Rating update, probabilities, no leakage (rewriting later results changes nothing earlier), fitting |
| `tests/test_simulate.py` | 12 | Goal model, expected goals, table tie-breaks, simulation output, reproducibility |
| `tests/test_pipeline.py` | 16 | Retry logic, exit codes, closed gate, incremental watermark, skip logic |
| `tests/test_validation_explanation.py` | 3 | A difference caused by an empty official table explains itself, a real difference does not, an existing explanation is kept |

![pytest](screenshots/pytest_passed.png)

## 12. Streamlit app

The app is live at [https://bundesliga-match-intelligence-stutigoyal.streamlit.app/](https://bundesliga-match-intelligence-stutigoyal.streamlit.app/). To run it locally, start `python -m streamlit run app/main.py`. The app contains no business logic: every number comes from a SQL query on the PostgreSQL tables, cached with `@st.cache_data` (10 minutes), and the database connection is a cached resource. The sidebar shows the last successful pipeline run.

| Page | Content | Screenshot |
|---|---|---|
| Time Machine | Pick a league, season and matchday. Shows the table at that day, with expected points and title, top-4 and relegation chances | ![](screenshots/app_1_time_machine.png) |
| Team Profile | Elo history, peak rating, seasons and titles of one team | ![](screenshots/app_2_team_profile.png) |
| Match Predictor | Elo probabilities, Poisson probabilities, expected goals and a scoreline heatmap for any pairing | ![](screenshots/app_3_match_predictor.png) |
| Title Race | Title probability per team after every matchday | ![](screenshots/app_4_title_race.png) |
| Home Advantage | Home, draw and away shares per season, and the ghost-game periods | ![](screenshots/app_5a_home_advantage_seasons.png) |
| Model Report Card | Brier scores, per-season comparison and calibration | ![](screenshots/app_6a_model_report_card.png) |
| Data Health | Last run, every quality rule and its result | ![](screenshots/app_7_data_health.png) |

Example from my screenshots: for Bayern against Dortmund at the end of 2025/26 (ratings 1970 and 1825), the Elo model gives 64.0% / 22.1% / 14.0% for home win, draw and away win. The Poisson model gives 62.8% / 20.6% / 16.6%, with 2-0 as the most likely score (10.6%) and expected goals of 2.04 against 0.94.

**Deployment.** The live app runs on Streamlit Community Cloud from the folder `Project-6/app` of the GitHub repository. Because the cloud cannot reach the PostgreSQL on my laptop, the data lives in a free hosted PostgreSQL database (Neon). I filled it by running the same command as before, `python -m src.pipeline --mode full --skip-extract`, with `DATABASE_URL` pointing to the hosted database. The result was identical to my local run (8 of 15 core rules passed with the gate open, test Brier 0.6138, 20,160 simulation rows). The address of the database is stored in the secrets of Streamlit Cloud, not in the code.

![Pipeline run on the hosted database](screenshots/pipeline_hosted_run.png)

## 13. Challenges and solutions

These are the real problems I met, in the order I met them. For each one I describe what happened, how I found the cause, and what I changed.

### 13.1 Choosing the database: SQLite or PostgreSQL

**Problem.** My first idea was SQLite, because it needs no installation. The brief, however, asks for PostgreSQL features: `EXPLAIN ANALYZE` with buffers, window functions, `FILTER` clauses, `ON CONFLICT` upserts, identity columns and `TIMESTAMPTZ`.
**Solution.** I switched to PostgreSQL (version 19 on my Windows laptop) and created a dedicated user and database. I kept the code portable where I could, so the unit tests run on small test databases and the SQL of the project runs on PostgreSQL.

### 13.2 Being polite to a free API

**Problem.** OpenLigaDB is run by volunteers. Downloading 64 files in a loop without care could overload it, and any network error would waste the whole run.
**Solution.** One second between calls, up to three retries with growing waits, and a permanent raw cache in `data/raw/`. A file that exists is never downloaded again, so I can rebuild the database any number of times without touching the API. If the API is down, the pipeline falls back to the cached copy.

### 13.3 The empty 2. Bundesliga 2010/11

**Problem.** My first validation run reported no differences from the official tables. That looked perfect, but my champion list had only 31 rows instead of 32. The 2. Bundesliga 2010/11 had no rebuilt table at all, so it "agreed" with the official table by comparing zeros with zeros.
**Cause.** In that season the API stores the match results with `resultTypeID` 0 instead of the usual 1 (halftime) and 2 (final). My parser looked for the IDs, found none, and stored no scores. On top of that, the API's official table for that season is empty.
**Solution.** The parser now recognises results by their **name** ("Endergebnis" and "Halbzeit") and not by the ID (`normalise_results`). All 306 matches of that season now have scores. The 18 team-seasons are documented in `table_validation.explanation`, and a quality rule (`validation_exceptions_documented`) makes sure that every difference has an explanation. I kept the original evidence cells in the notebook on purpose, because they show the problem.
**Lesson.** A check that passes can mean the check had nothing to compare. I now count the rows on both sides.

### 13.4 Placeholder goals and goals without a score

**Problem.** `fact_goal` requires a running score (`NOT NULL`), but 95 goal rows broke that: one had no score at all, and 94 had a running score of 0-0, which cannot be a goal.
**Solution.** I did not weaken the constraint. Instead, those rows go to `data/quarantine/rejected_goals.csv` and are counted in the quality report. The matches with "more goal rows than goals" fell from 103 to 15 after this change.

### 13.5 Goal data that cannot add up

**Problem.** An early version of the comeback query (Q6a) listed "Wolfsburg 0-3 Dortmund, winner behind by 3", which is impossible. In some matches the running scores are stored the wrong way round. For 2010 and 2011 the API has no goal list for many matches at all.
**Solution.** For goal-level queries (Q6, Q7) I only use matches whose goal rows reproduce the final score. For goals per match I use the final score. I wrote the quality rules `goal_rows_match_final_score` and `goal_running_score_ends_at_final_score` to measure the problem on every run. I cannot repair the source, so I report it: 282 matches (2.9%) do not add up, 239 of the 267 short ones from 2010 and 2011.

### 13.6 Attendance: mostly empty, one typing error, many stadium names

**Problems.**
1. Attendance is NULL for 73.7% of the matches. My plan was to split "with fans" and "without fans" by attendance, but that is wrong: in 2019 it put 237 matches into the "no fans" group although most of that season was played in full stadiums.
2. One match has 450,000 spectators (1. FC Köln at home, 2. Bundesliga, match 24299). Köln's average would have been 53,546 instead of 47,539.
3. The same stadium appears under several names (Signal Iduna Park and spelling variants, Imtech Arena and Volksparkstadion in Hamburg).

**Solutions.**
1. I defined the ghost-game periods by **calendar date** (Q3c) and used attendance only where it is filled (Q9).
2. I found the outlier with a dedicated query (Q9c), excluded values above 90,000 from Q9a and Q9b, and added the rule `attendance_plausible`.
3. I merged spelling variants and reported the renamed stadiums transparently.

### 13.7 The query that never finished (Q7a)

**Problem.** Q7a (late goals that changed the result) ran for minutes and made the notebook hang.
**Cause.** I looked at the plan with `EXPLAIN`. The planner expected one row from a window-function subquery and therefore chose a nested loop that ran the expensive subquery over and over.
**Solution.** I rewrote the query so that each goal row is joined once, so that the expensive part is not repeated. It now finishes quickly. This was a bad plan caused by a wrong row estimate, so an index would not have helped. Q14 (section 10) was the opposite case: a real missing index, and the index was the right fix. I now check the plan first and then decide which kind of fix is needed.

### 13.8 SQL reserved words and swapped columns

**Problem.** Q5b failed because I used a reserved word as an alias, and Q6a showed home and away scores the wrong way round.
**Solution.** I renamed the alias. The swapped scores turned out to be a data problem and not a query bug (section 13.5). In both cases I compared the output with matches I know before trusting it.

### 13.9 Notebook environment problems

**Problems.** After closing and reopening VS Code, cells showed errors that I had already fixed. A SQL statement pasted into a Python cell gave a `SyntaxError`. A slow query made the notebook look frozen.
**Solutions.** I restarted the kernel, kept evidence cells from before a fix clearly labelled in Markdown, kept all SQL in the `.sql` file and read it from the notebook so that both always show the same code, and learned to look at the plan with `EXPLAIN` before running a heavy query.

### 13.10 Elo without cheating

**Problem.** A rating model can look good by accident if it sees the future. It is easy to fit the settings on all seasons and then report a good score.
**Solution.** The settings are fitted on 2010 to 2018 only, and 2019 to 2025 is the untouched test set. Each rating before a match uses only earlier matches. A pytest enforces this by rewriting all later results and checking that no earlier rating changes. The score on the training seasons (0.6228) and on the test seasons (0.6138) are similar, so I see no overfitting.

### 13.11 Promoted teams are mis-rated

**Problem.** The simulation was far too optimistic for newly promoted teams: Greuther Fürth 2012 had 58.1 expected points and collected 21, and Hertha 2011 had 60.2 and collected 31.
**Cause.** Both leagues share one rating pool without a league-strength offset. A team that dominates the 2. Bundesliga gets a high rating that says little about its strength in the 1. Bundesliga. Q15b confirms it: the correlation between rating before promotion and first-season points is only 0.04.
**What I did.** I did not hide the weakness. I measured it (Q15, Q19c, Q19d), explained it, and listed a league-strength offset as the next improvement (section 14). New teams start at 1500 in the first season and at the average rating of the already-rated teams of their league later, but that cannot replace a real league-strength offset.

### 13.12 Simulating 20,160 league tables fast enough

**Problem.** 10,000 simulations × 32 league-seasons × 35 matchdays in a plain Python loop would take hours.
**Solution.** I vectorised the simulation: all 10,000 random seasons of one matchday are drawn at once, and the tables are built with matrix multiplication. The tie-break (points, goal difference, goals scored, random draw) is done on whole arrays. The full run takes about 3 to 4 minutes. I seed the random generator per league, season and matchday so that results are reproducible.

### 13.13 Pipeline bugs found by testing, not by luck

**Problem.** Testing the incremental mode on a test database found a real bug. When a batch of changed matches had a column that was completely empty (for example a match with no results yet), pandas guessed the type `text` for the temporary staging table, and PostgreSQL refused to insert it into a `smallint` column (`DatatypeMismatch`).
**Solution.** The upsert helper now creates the staging table from the target table's own column types (`CREATE TABLE stg AS SELECT ... FROM target WHERE false`) before inserting. I also added tests for the watermark, for "nothing changed", for the closed gate and for the retry logic, because these are the places where silent bugs hide. A second small fix: one SQLite-based test could not parse `ON CONFLICT` after a plain `SELECT`, so the statement uses `WHERE true`.

### 13.14 Making the app and the data agree

**Problem.** A dashboard can show different numbers from the analysis if it contains its own logic.
**Solution.** The app has no business logic. It only runs SQL, and I tested it against the tables: the Time Machine's final table equals the view `v_season_table`, and the Match Predictor's Elo probabilities equal the stored `match_prediction` values. I also had to fix practical issues: `streamlit` was not on my PATH in PowerShell (I start the app with `python -m streamlit run app/main.py`), and the newer chart options need a recent Streamlit (I upgraded to 1.69).

### 13.15 Reading my own numbers honestly

**Problem.** Several results looked more exciting than they are: a 5.8-point drop in home wins without fans, Köln's inflated attendance, the late-goal share, the missing-goal timing.
**Solution.** For each result I wrote down the uncertainty next to the number: ±5 points for 388 matches, ±5.5 points for 306 matches, the share of goals without a minute (11.8%) as a caveat for every timing result, and "a hint, not proof" when the evidence is that thin. The documentation says what the data can and cannot show.

### 13.16 The pipeline worked on my laptop but closed the gate on a fresh database

**Problem.** When I filled the hosted database for the live app, the pipeline stopped at the quality gate: `validation_exceptions_documented` failed for 18 of 576 team-seasons, the model tables were not touched, and the run ended with exit code 2.
**Cause.** On my laptop, the explanation for the 18 differences of the 2. Bundesliga 2010/11 had been written once by hand with an `UPDATE` in a notebook cell. The pipeline never wrote it, so on an empty database the rule failed. My earlier tests did not catch this, because their test data had no empty official table.
**Solution.** The load step now explains by itself every difference that comes from an empty official table (all official points of that league-season are 0). Every other difference stays unexplained on purpose, so the gate still closes on a real problem, and an explanation that already exists is never overwritten. Three new tests cover these cases. I then ran the full pipeline on a fresh database, and it passed.
**Lesson.** A project is only reproducible if it runs from an empty database. I now test every step that way, and this is the reason the gate is a good design: it stopped bad data from reaching the models.

### 13.17 Deploying the app: two problems

**Problem 1.** The first deployment failed with `ModuleNotFoundError: No module named 'sqlalchemy'`. Streamlit Cloud reads the `requirements.txt` that sits next to the main file or in the repository root, and mine was one folder higher in `Project-6`. I first created the file in `app` with a wrong name (`requirement.txt`), so it was still ignored. **Fix:** a correctly named `Project-6/app/requirements.txt` that lists only what the app needs.
**Problem 2.** The app reads PostgreSQL, but the cloud machine cannot reach `localhost` on my laptop. **Fix:** a hosted PostgreSQL database (Neon), filled by the pipeline, and its address in the Streamlit Cloud secrets as `DATABASE_URL`. The code did not change, because the app already read the database address from an environment variable.

## 14. Limitations and future work

**Limitations**
1. **One rating pool for two leagues.** There is no league-strength offset, so promoted and relegated teams are mis-rated (Q15b, Q19c, Q19d).
2. **Frozen ratings in the simulation.** The rating does not change during the simulated rest of the season.
3. **Independent goals.** The Poisson goals of the two teams are independent of each other.
4. **No outside information.** There is no data on injuries, transfers, coaches or budgets.
5. **Tie-break.** The simulated table uses goal difference and goals scored but not the head-to-head record.
6. **Source quality.** Goal rows are incomplete for 2010 and 2011, 11.8% of the goals have no minute, and attendance is missing for 73.7% of the matches. Timing and scorer results are therefore lower bounds.
7. **Test period.** The first season (2010) carries no rating information, and the calendar periods for the COVID analysis are approximations.

**Future work**
- A league-strength offset for promoted teams (the biggest expected gain).
- Fit the home bonus per era, because home advantage looks lower in recent seasons.
- Add the 3. Liga (`bl3`) and the DFB-Pokal from the same API.
- Compare Elo with a team-attack-and-defence Poisson model.
- Run the pipeline on a schedule and send an alert when the gate closes.

## 15. How to reproduce

```powershell
cd Project-6
conda create -n bundesliga-env python=3.11 -y
conda activate bundesliga-env
pip install -r requirements.txt
pip install -U streamlit plotly
copy .env.example .env      # then edit DATABASE_URL in .env
python -m src.pipeline --mode full
python -m pytest
python -m streamlit run app/main.py
```

Live app: [https://bundesliga-match-intelligence-stutigoyal.streamlit.app/](https://bundesliga-match-intelligence-stutigoyal.streamlit.app/)

The SQL files are `sql/schema.sql` (tables and views), `sql/indexes.sql` (indexes) and `sql/analysis_queries.sql` (all analysis queries). The notebook `notebooks/api_exploration.ipynb` shows the exploration, the analysis queries with their insights, the data-quality evidence and the EXPLAIN ANALYZE test.

**Sources:** OpenLigaDB (https://www.openligadb.de/). Bundesliga record of 53 unbeaten matches: Guinness World Records and bundesliga.com, as cited in my notebook (Q13).
