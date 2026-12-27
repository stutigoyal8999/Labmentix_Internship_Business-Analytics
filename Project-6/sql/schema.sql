-- 01_schema.sql : Bundesliga Match Intelligence (PostgreSQL)
-- Safe to run more than once (CREATE TABLE IF NOT EXISTS).

-- ---------------------------------------------------------------- dimensions
CREATE TABLE IF NOT EXISTS dim_league (
    league_shortcut  VARCHAR(10)  PRIMARY KEY,
    league_name      VARCHAR(100) NOT NULL,
    tier             SMALLINT     NOT NULL CHECK (tier IN (1, 2))
);

CREATE TABLE IF NOT EXISTS dim_team (
    team_id     INT          PRIMARY KEY,
    team_name   VARCHAR(100) NOT NULL,
    short_name  VARCHAR(50),
    icon_url    VARCHAR(300)
);

CREATE TABLE IF NOT EXISTS dim_venue (
    venue_id  INT          PRIMARY KEY,
    city      VARCHAR(100),
    stadium   VARCHAR(150)
);

-- ---------------------------------------------------------------- facts
CREATE TABLE IF NOT EXISTS fact_match (
    match_id           INT          PRIMARY KEY,
    league_shortcut    VARCHAR(10)  NOT NULL REFERENCES dim_league (league_shortcut),
    season_start_year  SMALLINT     NOT NULL,
    matchday           SMALLINT     NOT NULL CHECK (matchday BETWEEN 1 AND 34),
    kickoff_utc        TIMESTAMPTZ  NOT NULL,
    home_team_id       INT          NOT NULL REFERENCES dim_team (team_id),
    away_team_id       INT          NOT NULL REFERENCES dim_team (team_id),
    home_goals_ht      SMALLINT     CHECK (home_goals_ht >= 0),
    away_goals_ht      SMALLINT     CHECK (away_goals_ht >= 0),
    home_goals_ft      SMALLINT     CHECK (home_goals_ft >= 0),
    away_goals_ft      SMALLINT     CHECK (away_goals_ft >= 0),
    is_finished        BOOLEAN      NOT NULL,
    attendance         INT          CHECK (attendance >= 0),
    venue_id           INT          REFERENCES dim_venue (venue_id),
    last_update_utc    TIMESTAMPTZ,
    CONSTRAINT ck_match_different_teams CHECK (home_team_id <> away_team_id),
    CONSTRAINT uq_match_fixture UNIQUE (league_shortcut, season_start_year, home_team_id, away_team_id)
);

CREATE TABLE IF NOT EXISTS fact_goal (
    goal_id           INT          PRIMARY KEY,
    match_id          INT          NOT NULL REFERENCES fact_match (match_id),
    minute            SMALLINT,
    scorer_id         INT,
    scorer_name       VARCHAR(100),
    score_home_after  SMALLINT     NOT NULL CHECK (score_home_after >= 0),
    score_away_after  SMALLINT     NOT NULL CHECK (score_away_after >= 0),
    is_penalty        BOOLEAN      NOT NULL,
    is_own_goal       BOOLEAN      NOT NULL,
    is_overtime       BOOLEAN      NOT NULL
);

-- ---------------------------------------------------------------- validation
CREATE TABLE IF NOT EXISTS table_validation (
    league_shortcut    VARCHAR(10) NOT NULL REFERENCES dim_league (league_shortcut),
    season_start_year  SMALLINT    NOT NULL,
    team_id            INT         NOT NULL REFERENCES dim_team (team_id),
    official_points    INT         NOT NULL,
    computed_points    INT         NOT NULL,
    points_diff        INT         NOT NULL,
    explanation        TEXT,                       -- documented reason for a non-zero diff
    PRIMARY KEY (league_shortcut, season_start_year, team_id),
    CONSTRAINT ck_points_diff CHECK (points_diff = computed_points - official_points)
);

-- ---------------------------------------------------------------- model outputs
CREATE TABLE IF NOT EXISTS elo_rating (
    team_id        INT          NOT NULL REFERENCES dim_team (team_id),
    match_id       INT          NOT NULL REFERENCES fact_match (match_id),
    rating_before  NUMERIC(8,2) NOT NULL,
    rating_after   NUMERIC(8,2) NOT NULL,
    k_factor       NUMERIC(6,2) NOT NULL,
    PRIMARY KEY (team_id, match_id)
);

CREATE TABLE IF NOT EXISTS sim_results (
    league_shortcut    VARCHAR(10)  NOT NULL REFERENCES dim_league (league_shortcut),
    season_start_year  SMALLINT     NOT NULL,
    as_of_matchday     SMALLINT     NOT NULL,
    team_id            INT          NOT NULL REFERENCES dim_team (team_id),
    expected_points    NUMERIC(5,1) NOT NULL,
    p_title            NUMERIC(5,4) NOT NULL CHECK (p_title BETWEEN 0 AND 1),
    p_top4             NUMERIC(5,4) NOT NULL CHECK (p_top4 BETWEEN 0 AND 1),
    p_relegation       NUMERIC(5,4) NOT NULL CHECK (p_relegation BETWEEN 0 AND 1),
    n_sims             INT          NOT NULL CHECK (n_sims > 0),
    run_at             TIMESTAMPTZ  NOT NULL,
    PRIMARY KEY (league_shortcut, season_start_year, as_of_matchday, team_id)
);

CREATE TABLE IF NOT EXISTS elo_params (
    param_name   VARCHAR(50)   PRIMARY KEY,
    param_value  NUMERIC(14,6) NOT NULL,
    run_at       TIMESTAMPTZ   NOT NULL
);

CREATE TABLE IF NOT EXISTS match_prediction (
    match_id  INT          PRIMARY KEY REFERENCES fact_match (match_id),
    elo_diff  NUMERIC(8,2) NOT NULL,
    p_home    NUMERIC(6,5) NOT NULL CHECK (p_home BETWEEN 0 AND 1),
    p_draw    NUMERIC(6,5) NOT NULL CHECK (p_draw BETWEEN 0 AND 1),
    p_away    NUMERIC(6,5) NOT NULL CHECK (p_away BETWEEN 0 AND 1)
);

-- ---------------------------------------------------------------- shared tables
CREATE TABLE IF NOT EXISTS etl_run_log (
    run_id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pipeline_step   VARCHAR(100) NOT NULL,
    started_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    finished_at     TIMESTAMPTZ,
    status          VARCHAR(20)  NOT NULL CHECK (status IN ('RUNNING','SUCCESS','FAILED')),
    rows_extracted  INT,
    rows_loaded     INT,
    watermark       TEXT,
    error_message   TEXT
);

CREATE TABLE IF NOT EXISTS dq_results (
    check_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id       BIGINT REFERENCES etl_run_log (run_id),
    rule_name    VARCHAR(150) NOT NULL,
    table_name   VARCHAR(100) NOT NULL,
    severity     VARCHAR(10)  NOT NULL CHECK (severity IN ('ERROR','WARN')),
    passed       BOOLEAN      NOT NULL,
    failed_rows  INT          NOT NULL DEFAULT 0,
    checked_at   TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- views
-- Two rows per finished match (one per team): the base for tables, streaks and form.
CREATE OR REPLACE VIEW fact_team_match AS
SELECT match_id, league_shortcut, season_start_year, matchday, kickoff_utc,
       home_team_id AS team_id, away_team_id AS opponent_id, TRUE AS is_home,
       home_goals_ft AS goals_for, away_goals_ft AS goals_against,
       CASE WHEN home_goals_ft > away_goals_ft THEN 3
            WHEN home_goals_ft = away_goals_ft THEN 1 ELSE 0 END AS points,
       attendance
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL AND away_goals_ft IS NOT NULL
UNION ALL
SELECT match_id, league_shortcut, season_start_year, matchday, kickoff_utc,
       away_team_id, home_team_id, FALSE,
       away_goals_ft, home_goals_ft,
       CASE WHEN away_goals_ft > home_goals_ft THEN 3
            WHEN away_goals_ft = home_goals_ft THEN 1 ELSE 0 END,
       attendance
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL AND away_goals_ft IS NOT NULL;

-- Final table of every league-season, rebuilt from fact_match only.
CREATE OR REPLACE VIEW v_season_table AS
SELECT league_shortcut, season_start_year, team_id,
       COUNT(*)                                   AS played,
       COUNT(*) FILTER (WHERE points = 3)         AS won,
       COUNT(*) FILTER (WHERE points = 1)         AS drawn,
       COUNT(*) FILTER (WHERE points = 0)         AS lost,
       SUM(goals_for)                             AS goals_for,
       SUM(goals_against)                         AS goals_against,
       SUM(goals_for) - SUM(goals_against)        AS goal_diff,
       SUM(points)                                AS points,
       RANK() OVER (PARTITION BY league_shortcut, season_start_year
                    ORDER BY SUM(points) DESC,
                             SUM(goals_for) - SUM(goals_against) DESC,
                             SUM(goals_for) DESC) AS position
FROM fact_team_match
GROUP BY league_shortcut, season_start_year, team_id;