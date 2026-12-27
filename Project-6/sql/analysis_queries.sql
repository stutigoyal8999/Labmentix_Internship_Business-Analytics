-- analysis_queries.sql : all analysis queries, numbered as in the brief.

-- Q1a. Final table of every season, rebuilt from fact_match only
--      (3 points per win, 1 per draw; ranked by points, goal difference, goals scored).
SELECT s.league_shortcut, s.season_start_year, s.position, t.team_name,
       s.played, s.won, s.drawn, s.lost, s.goals_for, s.goals_against, s.goal_diff, s.points
FROM v_season_table s
JOIN dim_team t USING (team_id)
ORDER BY s.league_shortcut, s.season_start_year, s.position;

-- Q1b. Champion of every season.
SELECT s.league_shortcut, s.season_start_year, t.team_name AS champion, s.points, s.goal_diff
FROM v_season_table s
JOIN dim_team t USING (team_id)
WHERE s.position = 1
ORDER BY s.league_shortcut, s.season_start_year;

-- Q11. Every team-season where rebuilt points differ from the official table.
SELECT v.league_shortcut, v.season_start_year, t.team_name,
       v.official_points, v.computed_points, v.points_diff, v.explanation
FROM table_validation v
JOIN dim_team t USING (team_id)
WHERE v.points_diff <> 0
ORDER BY v.league_shortcut, v.season_start_year, t.team_name;

-- Q12a. Share of finished matches whose number of goal rows differs from the final score.
WITH goals_per_match AS (
    SELECT match_id, COUNT(*) AS n_goals FROM fact_goal GROUP BY match_id
)
SELECT COUNT(*) AS finished_matches,
       COUNT(*) FILTER (WHERE COALESCE(g.n_goals, 0) <> m.home_goals_ft + m.away_goals_ft) AS mismatching,
       ROUND(100.0 * COUNT(*) FILTER (WHERE COALESCE(g.n_goals, 0) <> m.home_goals_ft + m.away_goals_ft)
             / COUNT(*), 2) AS pct_mismatching
FROM fact_match m
LEFT JOIN goals_per_match g USING (match_id)
WHERE m.is_finished AND m.home_goals_ft IS NOT NULL;

-- Q12b. Where the mismatches come from: by season, and whether goal rows are missing or surplus.
WITH goals_per_match AS (
    SELECT match_id, COUNT(*) AS n_goals FROM fact_goal GROUP BY match_id
)
SELECT m.season_start_year,
       COUNT(*) FILTER (WHERE COALESCE(g.n_goals, 0) < m.home_goals_ft + m.away_goals_ft) AS fewer_goal_rows,
       COUNT(*) FILTER (WHERE COALESCE(g.n_goals, 0) > m.home_goals_ft + m.away_goals_ft) AS more_goal_rows
FROM fact_match m
LEFT JOIN goals_per_match g USING (match_id)
WHERE m.is_finished AND m.home_goals_ft IS NOT NULL
GROUP BY m.season_start_year
ORDER BY m.season_start_year;