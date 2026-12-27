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

-- Q5a. Halftime leaders: how often does the team that leads at halftime win, draw or lose?
SELECT league_shortcut,
       COUNT(*) AS matches_with_ht_leader,
       ROUND(100.0 * COUNT(*) FILTER (WHERE (home_goals_ht > away_goals_ht AND home_goals_ft > away_goals_ft)
                                         OR (away_goals_ht > home_goals_ht AND away_goals_ft > home_goals_ft)) / COUNT(*), 1) AS leader_won_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE home_goals_ft = away_goals_ft) / COUNT(*), 1) AS leader_drew_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE (home_goals_ht > away_goals_ht AND home_goals_ft < away_goals_ft)
                                         OR (away_goals_ht > home_goals_ht AND away_goals_ft < home_goals_ft)) / COUNT(*), 1) AS leader_lost_pct
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL AND away_goals_ft IS NOT NULL
  AND home_goals_ht IS NOT NULL AND away_goals_ht IS NOT NULL
  AND home_goals_ht <> away_goals_ht
GROUP BY league_shortcut
ORDER BY league_shortcut;

-- Q5b. Teams that were behind at halftime and still won: the 10 teams with the most such matches.
WITH behind_at_ht AS (
    SELECT home_team_id AS team_id, home_goals_ft > away_goals_ft AS won
    FROM fact_match
    WHERE is_finished AND home_goals_ht < away_goals_ht AND home_goals_ft IS NOT NULL
    UNION ALL
    SELECT away_team_id, away_goals_ft > home_goals_ft
    FROM fact_match
    WHERE is_finished AND away_goals_ht < home_goals_ht AND away_goals_ft IS NOT NULL
)
SELECT t.team_name,
       COUNT(*) AS times_behind_at_ht,
       COUNT(*) FILTER (WHERE won) AS won_anyway,
       ROUND(100.0 * COUNT(*) FILTER (WHERE won) / COUNT(*), 1) AS won_anyway_pct
FROM behind_at_ht
JOIN dim_team t USING (team_id)
GROUP BY t.team_name
ORDER BY won_anyway DESC, times_behind_at_ht DESC, t.team_name
LIMIT 10;

-- Q6a. Biggest comebacks: the winner was behind by 2 or more goals at some point (matches whose goal rows are complete).
WITH goals_per_match AS (
    SELECT match_id, COUNT(*) AS n_goals,
           MAX(score_away_after - score_home_after) AS max_home_deficit,
           MAX(score_home_after - score_away_after) AS max_away_deficit
    FROM fact_goal GROUP BY match_id
), comebacks AS (
    SELECT m.*,
           CASE WHEN m.home_goals_ft > m.away_goals_ft THEN g.max_home_deficit ELSE g.max_away_deficit END AS deficit
    FROM fact_match m
    JOIN goals_per_match g USING (match_id)
    WHERE m.is_finished AND m.home_goals_ft <> m.away_goals_ft
      AND g.n_goals = m.home_goals_ft + m.away_goals_ft
)
SELECT c.league_shortcut, c.season_start_year, c.matchday,
       th.team_name AS home_team, ta.team_name AS away_team,
       c.home_goals_ft || '-' || c.away_goals_ft AS final_score,
       c.deficit AS goals_behind_at_worst
FROM comebacks c
JOIN dim_team th ON th.team_id = c.home_team_id
JOIN dim_team ta ON ta.team_id = c.away_team_id
WHERE c.deficit >= 2
ORDER BY c.deficit DESC, ABS(c.home_goals_ft - c.away_goals_ft) DESC, c.season_start_year, c.match_id
LIMIT 10;

-- Q6b. How many comebacks from 2 or more goals down, by league (matches whose goal rows are complete).
WITH goals_per_match AS (
    SELECT match_id, COUNT(*) AS n_goals,
           MAX(score_away_after - score_home_after) AS max_home_deficit,
           MAX(score_home_after - score_away_after) AS max_away_deficit
    FROM fact_goal GROUP BY match_id
)
SELECT m.league_shortcut,
       COUNT(*) AS matches_checked,
       COUNT(*) FILTER (WHERE (m.home_goals_ft > m.away_goals_ft AND g.max_home_deficit >= 2)
                           OR (m.away_goals_ft > m.home_goals_ft AND g.max_away_deficit >= 2)) AS comebacks_from_2_down
FROM fact_match m
JOIN goals_per_match g USING (match_id)
WHERE m.is_finished AND m.home_goals_ft IS NOT NULL
  AND g.n_goals = m.home_goals_ft + m.away_goals_ft
GROUP BY m.league_shortcut
ORDER BY m.league_shortcut;

-- Q7a. Late drama: goals after minute 85 that changed who was winning, drawing or losing (matches whose goal rows are complete).
WITH complete_matches AS (
    SELECT m.match_id, m.league_shortcut, m.home_goals_ft, m.away_goals_ft
    FROM fact_match m
    JOIN (SELECT match_id, COUNT(*) AS n_goals FROM fact_goal GROUP BY match_id) g USING (match_id)
    WHERE m.is_finished AND g.n_goals = m.home_goals_ft + m.away_goals_ft
), seq AS (
    SELECT fg.match_id, fg.minute, fg.score_home_after AS h, fg.score_away_after AS a,
           LAG(fg.score_home_after, 1, 0::smallint) OVER w AS h_before,
           LAG(fg.score_away_after, 1, 0::smallint) OVER w AS a_before
    FROM fact_goal fg
    WINDOW w AS (PARTITION BY fg.match_id ORDER BY fg.score_home_after + fg.score_away_after, fg.goal_id)
), late AS (
    SELECT c.league_shortcut, s.*,
           SIGN(s.h_before - s.a_before) AS state_before,
           SIGN(s.h - s.a) AS state_after,
           SIGN(c.home_goals_ft - c.away_goals_ft) AS state_final
    FROM seq s
    JOIN complete_matches c USING (match_id)
    WHERE s.minute > 85
)
SELECT league_shortcut,
       COUNT(*) AS goals_after_85,
       COUNT(*) FILTER (WHERE state_before <> state_after) AS changed_the_result,
       COUNT(*) FILTER (WHERE state_before <> state_after AND state_after = state_final) AS decided_the_result,
       ROUND(100.0 * COUNT(*) FILTER (WHERE state_before <> state_after) / COUNT(*), 1) AS pct_changed_result
FROM late
GROUP BY league_shortcut
ORDER BY league_shortcut;

-- Q8a. Top 10 scorers per league and season (own goals excluded, ties share a rank).
WITH scorers AS (
    SELECT m.league_shortcut, m.season_start_year, g.scorer_id,
           MAX(g.scorer_name) AS scorer_name,
           COUNT(*) AS goals,
           COUNT(*) FILTER (WHERE g.is_penalty) AS penalty_goals
    FROM fact_goal g
    JOIN fact_match m USING (match_id)
    WHERE NOT g.is_own_goal AND g.scorer_id IS NOT NULL AND g.scorer_id <> 0
    GROUP BY m.league_shortcut, m.season_start_year, g.scorer_id
), ranked AS (
    SELECT *, RANK() OVER (PARTITION BY league_shortcut, season_start_year ORDER BY goals DESC) AS rnk
    FROM scorers
)
SELECT league_shortcut, season_start_year, rnk, scorer_name, goals, penalty_goals
FROM ranked
WHERE rnk <= 10
ORDER BY league_shortcut, season_start_year, rnk, scorer_name;

-- Q8b. Share of goals scored from the penalty spot, per league and season (own goals excluded).
SELECT m.league_shortcut, m.season_start_year,
       COUNT(*) AS goals,
       COUNT(*) FILTER (WHERE g.is_penalty) AS penalty_goals,
       ROUND(100.0 * COUNT(*) FILTER (WHERE g.is_penalty) / COUNT(*), 1) AS penalty_pct
FROM fact_goal g
JOIN fact_match m USING (match_id)
WHERE NOT g.is_own_goal
GROUP BY m.league_shortcut, m.season_start_year
ORDER BY m.league_shortcut, m.season_start_year;

-- Q9a. Average attendance per stadium (only matches with a recorded attendance above 0, stadiums with at least 20 such matches).
SELECT v.stadium, v.city,
       COUNT(*) AS matches_with_attendance,
       ROUND(AVG(m.attendance)) AS avg_attendance,
       MAX(m.attendance) AS max_attendance
FROM fact_match m
JOIN dim_venue v USING (venue_id)
WHERE m.attendance > 0
GROUP BY v.stadium, v.city
HAVING COUNT(*) >= 20
ORDER BY avg_attendance DESC
LIMIT 15;

-- Q9b. Does a bigger crowd mean more home points? Correlation of attendance with home points, raw and relative to the stadium's own average.
WITH home_games AS (
    SELECT m.league_shortcut, m.venue_id, m.attendance,
           CASE WHEN m.home_goals_ft > m.away_goals_ft THEN 3
                WHEN m.home_goals_ft = m.away_goals_ft THEN 1 ELSE 0 END AS home_points
    FROM fact_match m
    WHERE m.is_finished AND m.home_goals_ft IS NOT NULL AND m.attendance > 0 AND m.venue_id IS NOT NULL
), rel AS (
    SELECT *, attendance / AVG(attendance) OVER (PARTITION BY venue_id) AS relative_attendance
    FROM home_games
)
SELECT league_shortcut,
       COUNT(*) AS matches_used,
       ROUND(CORR(attendance, home_points)::numeric, 3) AS corr_raw,
       ROUND(CORR(relative_attendance, home_points)::numeric, 3) AS corr_relative_to_stadium
FROM rel
GROUP BY league_shortcut
ORDER BY league_shortcut;

-- Q10a. The 10 single matchdays with the most goals.
SELECT league_shortcut, season_start_year, matchday,
       COUNT(*) AS matches,
       SUM(home_goals_ft + away_goals_ft) AS goals,
       ROUND(AVG(home_goals_ft + away_goals_ft), 2) AS goals_per_match
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL AND away_goals_ft IS NOT NULL
GROUP BY league_shortcut, season_start_year, matchday
HAVING COUNT(*) >= 8
ORDER BY goals DESC, league_shortcut, season_start_year, matchday
LIMIT 10;

-- Q10b. Goals per match by matchday number (averaged over all seasons), to see whether some matchdays are systematically high scoring.
SELECT league_shortcut, matchday,
       COUNT(*) AS matches,
       ROUND(AVG(home_goals_ft + away_goals_ft), 2) AS goals_per_match
FROM fact_match
WHERE is_finished AND home_goals_ft IS NOT NULL AND away_goals_ft IS NOT NULL
GROUP BY league_shortcut, matchday
ORDER BY league_shortcut, matchday;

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

