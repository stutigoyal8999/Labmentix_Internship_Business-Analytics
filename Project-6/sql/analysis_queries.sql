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

-- Q2a. Home win %, draw % and away win % per league and season (finished matches with a final score).
SELECT league_shortcut, season_start_year, COUNT(*) AS matches,
       ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft > away_goals_ft) / COUNT(*), 1) AS home_win_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft = away_goals_ft) / COUNT(*), 1) AS draw_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft < away_goals_ft) / COUNT(*), 1) AS away_win_pct
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL AND away_goals_ft IS NOT NULL
GROUP BY league_shortcut, season_start_year
ORDER BY league_shortcut, season_start_year;

-- Q2b. The season with the lowest home win rate in each league.
WITH rates AS (
    SELECT league_shortcut, season_start_year,
           ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft > away_goals_ft) / COUNT(*), 1) AS home_win_pct
    FROM fact_match
    WHERE is_finished AND home_goals_ft IS NOT NULL AND away_goals_ft IS NOT NULL
    GROUP BY league_shortcut, season_start_year
)
SELECT DISTINCT ON (league_shortcut) league_shortcut, season_start_year, home_win_pct
FROM rates
ORDER BY league_shortcut, home_win_pct ASC;

-- Q3a. How often is attendance missing (NULL) or zero, by season? Checks whether NULL can mean "closed doors".
SELECT season_start_year,
       COUNT(*) FILTER (WHERE attendance IS NULL) AS attendance_null,
       COUNT(*) FILTER (WHERE attendance = 0)     AS attendance_zero,
       COUNT(*)                                   AS matches
FROM fact_match
WHERE league_shortcut = 'bl1'
GROUP BY season_start_year
ORDER BY season_start_year;

-- Q3b. Home win rate with fans (attendance > 0) vs without (0 or NULL), for 2019/20, 2020/21 and 2021/22.
SELECT league_shortcut, season_start_year,
       CASE WHEN attendance IS NULL OR attendance = 0 THEN 'no fans (0/NULL)' ELSE 'fans' END AS crowd,
       COUNT(*) AS matches,
       ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft > away_goals_ft) / COUNT(*), 1) AS home_win_pct,
       ROUND(AVG(home_goals_ft - away_goals_ft), 2) AS avg_home_goal_diff
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL AND away_goals_ft IS NOT NULL
  AND season_start_year BETWEEN 2019 AND 2021
GROUP BY league_shortcut, season_start_year, crowd
ORDER BY league_shortcut, season_start_year, crowd;

-- Q3c. Home advantage by calendar period instead of attendance (attendance is mostly NULL, see Q3a).
--      The periods are approximations from public events: restart without fans on 16 May 2020, fans back from July 2021.
SELECT league_shortcut,
       CASE WHEN kickoff_utc < '2020-03-01' THEN '1 before COVID (until Feb 2020)'
            WHEN kickoff_utc < '2020-05-16' THEN '2 transition (Mar to mid May 2020)'
            WHEN kickoff_utc < '2021-07-01' THEN '3 mostly empty stadiums (to Jun 2021)'
            ELSE '4 fans back (from Jul 2021)' END AS period,
       COUNT(*) AS matches,
       ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft > away_goals_ft) / COUNT(*), 1) AS home_win_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft = away_goals_ft) / COUNT(*), 1) AS draw_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft < away_goals_ft) / COUNT(*), 1) AS away_win_pct,
       ROUND(AVG(home_goals_ft - away_goals_ft), 2) AS avg_home_goal_diff
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL AND away_goals_ft IS NOT NULL
GROUP BY 1, 2
ORDER BY 1, 2;

-- Q4a. Goals per match per league and season (from the final scores).
SELECT league_shortcut, season_start_year, COUNT(*) AS matches,
       SUM(home_goals_ft + away_goals_ft) AS goals,
       ROUND(AVG(home_goals_ft + away_goals_ft), 2) AS goals_per_match
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL AND away_goals_ft IS NOT NULL
GROUP BY league_shortcut, season_start_year
ORDER BY league_shortcut, season_start_year;

-- Q4b. Goals by 15-minute bucket (goals without a minute are counted separately).
SELECT g.bucket, COUNT(*) AS goals,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct_of_goals
FROM (
    SELECT CASE WHEN minute IS NULL THEN '99 unknown'
                WHEN minute <= 15 THEN '01 0-15'
                WHEN minute <= 30 THEN '02 16-30'
                WHEN minute <= 45 THEN '03 31-45'
                WHEN minute <= 60 THEN '04 46-60'
                WHEN minute <= 75 THEN '05 61-75'
                WHEN minute <= 90 THEN '06 76-90'
                ELSE '07 90+' END AS bucket
    FROM fact_goal
) g
GROUP BY g.bucket
ORDER BY g.bucket;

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

