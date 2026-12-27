# Data dictionary

Database: PostgreSQL. DDL: `sql/01_schema.sql`. "Source" shows where a column comes from: **API** is OpenLigaDB, **derived** is calculated by my code.

## dim_league
One row per league.

| Column | Type | Key | Description |
|---|---|---|---|
| league_shortcut | VARCHAR(10) | PK | `bl1` (1. Bundesliga) or `bl2` (2. Bundesliga) |
| league_name | VARCHAR(100) | | Full league name |
| tier | SMALLINT | | 1 or 2 (CHECK) |

## dim_team
One row per team.

| Column | Type | Key | Description |
|---|---|---|---|
| team_id | INT | PK | Team id from the API |
| team_name | VARCHAR(100) | | Full team name |
| short_name | VARCHAR(50) | | Short name |
| icon_url | VARCHAR(300) | | URL of the club badge |

## dim_venue
One row per stadium location.

| Column | Type | Key | Description |
|---|---|---|---|
| venue_id | INT | PK | Location id from the API |
| city | VARCHAR(100) | | City |
| stadium | VARCHAR(150) | | Stadium name. The same stadium can appear under several names (renamed or spelled differently) |

## fact_match
One row per match. 9,792 rows (32 league-seasons × 306).

| Column | Type | Key | Description |
|---|---|---|---|
| match_id | INT | PK | Match id from the API |
| league_shortcut | VARCHAR(10) | FK | League |
| season_start_year | SMALLINT | | Year in which the season starts (2010 means 2010/11) |
| matchday | SMALLINT | | 1 to 34 (CHECK) |
| kickoff_utc | TIMESTAMPTZ | | Kickoff time in UTC |
| home_team_id | INT | FK | Home team |
| away_team_id | INT | FK | Away team, different from the home team (CHECK) |
| home_goals_ht, away_goals_ht | SMALLINT | | Halftime score (result type "Halbzeit"). NULL if missing |
| home_goals_ft, away_goals_ft | SMALLINT | | Final score (result type "Endergebnis") |
| is_finished | BOOLEAN | | The API flag `matchIsFinished` |
| attendance | INT | | Spectators. NULL for 73.7% of matches. One known typing error (450,000) |
| venue_id | INT | FK | Stadium location |
| last_update_utc | TIMESTAMPTZ | | When the API last changed the match. The incremental load compares it with the watermark |

Unique constraint `uq_match_fixture` on (league_shortcut, season_start_year, home_team_id, away_team_id).

## fact_goal
One row per goal. 27,888 rows. 95 broken rows are kept out (see `data/quarantine/rejected_goals.csv`).

| Column | Type | Key | Description |
|---|---|---|---|
| goal_id | INT | PK | Goal id from the API |
| match_id | INT | FK | Match |
| minute | SMALLINT | | Match minute. NULL for 11.8% of goals. One value (901) is a typing error |
| scorer_id | INT | | Scorer id from the API. NULL for 12.0% of goals |
| scorer_name | VARCHAR(100) | | Scorer name |
| score_home_after | SMALLINT | | Home goals after this goal (running score) |
| score_away_after | SMALLINT | | Away goals after this goal (running score) |
| is_penalty | BOOLEAN | | Penalty goal |
| is_own_goal | BOOLEAN | | Own goal |
| is_overtime | BOOLEAN | | Stoppage-time flag. The source can store a stoppage-time goal as minute 90 with this flag |

## table_validation
One row per team-season. Compares my rebuilt points with the official table.

| Column | Type | Key | Description |
|---|---|---|---|
| league_shortcut, season_start_year, team_id | | PK | Team-season |
| official_points | INT | | Points in the official table from the API |
| computed_points | INT | | Points rebuilt from `fact_match` (3 / 1 / 0) |
| points_diff | INT | | `computed_points - official_points` (CHECK) |
| explanation | TEXT | | Reason for a non-zero difference. Filled for all 18 exceptions (2. Bundesliga 2010/11) |

## elo_rating
Two rows per rated match, one per team.

| Column | Type | Key | Description |
|---|---|---|---|
| team_id | INT | PK, FK | Team |
| match_id | INT | PK, FK | Match |
| rating_before | NUMERIC(8,2) | | Rating before the match |
| rating_after | NUMERIC(8,2) | | Rating after the match |
| k_factor | NUMERIC(6,2) | | Effective K of this update: K (15) times the goal-difference multiplier |

## match_prediction
One row per match, from the Elo model.

| Column | Type | Key | Description |
|---|---|---|---|
| match_id | INT | PK, FK | Match |
| elo_diff | NUMERIC(8,2) | | Home rating plus home bonus minus away rating |
| p_home, p_draw, p_away | NUMERIC(6,5) | | Outcome probabilities, between 0 and 1, sum to 1 |

## elo_params
Fitted parameters of the models.

| param_name | Description |
|---|---|
| k | Elo K (15) |
| home_bonus | Home bonus in rating points (62.5) |
| draw_width | Draw width of the ordered-logit model (108) |
| start_rating | Starting rating of the first season (1500) |
| use_goal_mult | 1 if the goal-difference multiplier is used |
| train_first_season, train_last_season | Training seasons (2010 and 2018) |
| brier_train, brier_test, brier_baseline_test, brier_test_plain_elo | Brier scores (test: 0.6138 for Elo, 0.6506 baseline, 0.6150 plain Elo) |
| favourite_won_share_test | Share of test matches won by the favourite (0.483) |
| baseline_p_home, baseline_p_draw, baseline_p_away | Outcome shares of the training seasons used by the naive baseline |
| goal_a_home, goal_b_home, goal_a_away, goal_b_away | Intercepts and slopes of the Poisson goal model for the home and the away team (written by the simulation step) |

Columns: `param_name` VARCHAR(50) PK, `param_value` NUMERIC(14,6), `run_at` TIMESTAMPTZ.

## sim_results
One row per team, league-season and matchday. 20,160 rows.

| Column | Type | Key | Description |
|---|---|---|---|
| league_shortcut, season_start_year | | PK | League-season |
| as_of_matchday | SMALLINT | PK | Matches up to this matchday are real, 0 means before the season |
| team_id | INT | PK, FK | Team |
| expected_points | NUMERIC(5,1) | | Average final points over the simulations |
| p_title | NUMERIC(5,4) | | Share of simulations in which the team finishes first |
| p_top4 | NUMERIC(5,4) | | Share of simulations in which the team finishes in the top four |
| p_relegation | NUMERIC(5,4) | | Share of simulations in which the team finishes in the bottom two places |
| n_sims | INT | | Number of simulations (10,000) |
| run_at | TIMESTAMPTZ | | Time of the run |

## etl_run_log
One row per pipeline step.

| Column | Type | Description |
|---|---|---|
| run_id | BIGINT identity, PK | Run id |
| pipeline_step | VARCHAR(100) | Step name, for example `load_fact_match`, `pipeline_full` |
| started_at, finished_at | TIMESTAMPTZ | Start and end |
| status | VARCHAR(20) | `RUNNING`, `SUCCESS` or `FAILED` |
| rows_extracted, rows_loaded | INT | Row counts of the step |
| watermark | TEXT | Latest `last_update_utc` loaded. The next incremental run starts after it |
| error_message | TEXT | Error text of a failed step |

## dq_results
One row per rule check.

| Column | Type | Description |
|---|---|---|
| check_id | BIGINT identity, PK | Id |
| run_id | BIGINT, FK | Pipeline run (`etl_run_log`) |
| rule_name | VARCHAR(150) | Rule name |
| table_name | VARCHAR(100) | Table that was checked |
| severity | VARCHAR(10) | `ERROR` or `WARN` |
| passed | BOOLEAN | Result |
| failed_rows | INT | Number of rows that broke the rule |
| checked_at | TIMESTAMPTZ | Time of the check |

## Views

| View | Grain | Description |
|---|---|---|
| fact_team_match | Two rows per finished match | One row per team with `team_id`, `opponent_id`, `is_home`, `goals_for`, `goals_against`, `points` (3/1/0) and `attendance`. Base for tables, streaks and form |
| v_season_table | One row per team-season | Played, won, drawn, lost, goals, goal difference, points and position, rebuilt from `fact_match`. Tie-break: points, goal difference, goals scored |
