-- 02_indexes.sql : baseline indexes on columns used for joins and filters.
-- The unique constraint uq_match_fixture already indexes (league, season, home, away).
-- The two indexes for the rolling-form query (query 14) are at the end of this file.
-- They were added after the EXPLAIN ANALYZE comparison in the notebook (query 18).

CREATE INDEX IF NOT EXISTS ix_match_league_season_day
    ON fact_match (league_shortcut, season_start_year, matchday);
CREATE INDEX IF NOT EXISTS ix_goal_match      ON fact_goal (match_id);
CREATE INDEX IF NOT EXISTS ix_elo_match       ON elo_rating (match_id);
CREATE INDEX IF NOT EXISTS ix_dq_run          ON dq_results (run_id);

CREATE INDEX IF NOT EXISTS ix_match_home_kickoff ON fact_match (home_team_id, kickoff_utc);
CREATE INDEX IF NOT EXISTS ix_match_away_kickoff ON fact_match (away_team_id, kickoff_utc);