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

-- Q6a. Biggest comebacks: the winner was behind by 2 or more goals at some point.
--      Only matches whose goal rows are consistent with the final score (same number of goals, same last running score).
WITH comebacks AS (
    SELECT m.match_id, m.league_shortcut, m.season_start_year, m.matchday,
           m.home_team_id, m.away_team_id, m.home_goals_ft, m.away_goals_ft,
           CASE WHEN m.home_goals_ft > m.away_goals_ft THEN MAX(g.score_away_after - g.score_home_after)
                ELSE MAX(g.score_home_after - g.score_away_after) END AS deficit
    FROM fact_match m
    JOIN fact_goal g USING (match_id)
    WHERE m.is_finished AND m.home_goals_ft <> m.away_goals_ft
    GROUP BY m.match_id
    HAVING COUNT(*) = m.home_goals_ft + m.away_goals_ft
       AND MAX(g.score_home_after) = m.home_goals_ft
       AND MAX(g.score_away_after) = m.away_goals_ft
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

-- Q6b. How many comebacks from 2 or more goals down, by league (same consistent matches as Q6a).
WITH per_match AS (
    SELECT m.match_id, m.league_shortcut,
           (m.home_goals_ft > m.away_goals_ft AND MAX(g.score_away_after - g.score_home_after) >= 2)
        OR (m.away_goals_ft > m.home_goals_ft AND MAX(g.score_home_after - g.score_away_after) >= 2) AS comeback
    FROM fact_match m
    JOIN fact_goal g USING (match_id)
    WHERE m.is_finished AND m.home_goals_ft IS NOT NULL AND m.away_goals_ft IS NOT NULL
    GROUP BY m.match_id
    HAVING COUNT(*) = m.home_goals_ft + m.away_goals_ft
       AND MAX(g.score_home_after) = m.home_goals_ft
       AND MAX(g.score_away_after) = m.away_goals_ft
)
SELECT league_shortcut,
       COUNT(*) AS matches_checked,
       COUNT(*) FILTER (WHERE comeback) AS comebacks_from_2_down
FROM per_match
GROUP BY league_shortcut
ORDER BY league_shortcut;

-- Q7a. Late drama: goals after minute 85 that changed who was winning, drawing or losing (consistent matches only, as in Q6a).
--      Everything is computed in one pass over the goal rows, so there is no second join on the aggregated goals.
WITH goal_rows AS (
    SELECT g.match_id, g.goal_id, g.minute,
           g.score_home_after AS h, g.score_away_after AS a,
           m.league_shortcut, m.home_goals_ft AS home_ft, m.away_goals_ft AS away_ft
    FROM fact_goal g
    JOIN fact_match m USING (match_id)
    WHERE m.is_finished AND m.home_goals_ft IS NOT NULL AND m.away_goals_ft IS NOT NULL
), seq AS (
    SELECT *,
           COUNT(*) OVER (PARTITION BY match_id) AS n_goals,
           MAX(h)   OVER (PARTITION BY match_id) AS last_h,
           MAX(a)   OVER (PARTITION BY match_id) AS last_a,
           LAG(h, 1, 0::smallint) OVER w AS h_before,
           LAG(a, 1, 0::smallint) OVER w AS a_before
    FROM goal_rows
    WINDOW w AS (PARTITION BY match_id ORDER BY h + a, goal_id)
), late AS (
    SELECT league_shortcut,
           SIGN(h_before - a_before) AS state_before,
           SIGN(h - a) AS state_after,
           SIGN(home_ft - away_ft) AS state_final
    FROM seq
    WHERE minute > 85
      AND n_goals = home_ft + away_ft AND last_h = home_ft AND last_a = away_ft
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

-- Q8c. How many goals have no scorer id, by season (explains thin top-scorer tables).
SELECT m.season_start_year,
       COUNT(*) AS goals,
       COUNT(*) FILTER (WHERE g.scorer_id IS NULL OR g.scorer_id = 0) AS goals_without_scorer,
       ROUND(100.0 * COUNT(*) FILTER (WHERE g.scorer_id IS NULL OR g.scorer_id = 0) / COUNT(*), 1) AS pct_without_scorer
FROM fact_goal g
JOIN fact_match m USING (match_id)
GROUP BY m.season_start_year
ORDER BY m.season_start_year;

-- Q9a. Average attendance per stadium (recorded attendance from 1 to 90,000, stadiums with at least 20 such matches).
--      Values above 90,000 are typing errors (the biggest stadium holds about 81,000), see Q9c.
--      The same stadium is stored under several spellings (for example Allianz Arena and Allianz-Arena), so I group by city and the stadium name without spaces and hyphens.
SELECT MIN(v.stadium) AS stadium, v.city,
       COUNT(*) AS matches_with_attendance,
       ROUND(AVG(m.attendance)) AS avg_attendance,
       MAX(m.attendance) AS max_attendance
FROM fact_match m
JOIN dim_venue v USING (venue_id)
WHERE m.attendance BETWEEN 1 AND 90000
GROUP BY v.city, LOWER(REGEXP_REPLACE(v.stadium, '[^[:alnum:]]', '', 'g'))
HAVING COUNT(*) >= 20
ORDER BY avg_attendance DESC
LIMIT 15;

-- Q9b. Does a bigger crowd mean more home points? Correlation of attendance with home points, raw and relative to the stadium's own average.
WITH home_games AS (
    SELECT m.league_shortcut, m.attendance,
           v.city || '|' || LOWER(REGEXP_REPLACE(v.stadium, '[^[:alnum:]]', '', 'g')) AS stadium_key,
           CASE WHEN m.home_goals_ft > m.away_goals_ft THEN 3
                WHEN m.home_goals_ft = m.away_goals_ft THEN 1 ELSE 0 END AS home_points
    FROM fact_match m
    JOIN dim_venue v USING (venue_id)
    WHERE m.is_finished AND m.home_goals_ft IS NOT NULL AND m.attendance BETWEEN 1 AND 90000
), rel AS (
    SELECT *, attendance / AVG(attendance) OVER (PARTITION BY stadium_key) AS relative_attendance
    FROM home_games
)
SELECT league_shortcut,
       COUNT(*) AS matches_used,
       ROUND(CORR(attendance, home_points)::numeric, 3) AS corr_raw,
       ROUND(CORR(relative_attendance, home_points)::numeric, 3) AS corr_relative_to_stadium
FROM rel
GROUP BY league_shortcut
ORDER BY league_shortcut;

-- Q9c. Implausible attendance values (above 90,000), excluded from Q9a and Q9b.
SELECT m.match_id, m.league_shortcut, m.season_start_year, m.matchday,
       t.team_name AS home_team, v.stadium, m.attendance
FROM fact_match m
JOIN dim_team t ON t.team_id = m.home_team_id
LEFT JOIN dim_venue v ON v.venue_id = m.venue_id
WHERE m.attendance > 90000
ORDER BY m.attendance DESC;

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

-- Q13a. Longest unbeaten streaks (wins and draws in a row). The best streak of each team, the 10 longest overall. A streak ends when the team loses or when a season is missing in the data.
WITH ordered AS (
    SELECT team_id, league_shortcut, season_start_year, kickoff_utc, match_id, points,
           CASE WHEN season_start_year - LAG(season_start_year) OVER w > 1 THEN 1 ELSE 0 END AS gap_before
    FROM fact_team_match
    WINDOW w AS (PARTITION BY team_id ORDER BY kickoff_utc, match_id)
), runs AS (
    SELECT *, SUM(gap_before) OVER (PARTITION BY team_id ORDER BY kickoff_utc, match_id) AS run_id
    FROM ordered
), numbered AS (
    SELECT *,
           ROW_NUMBER() OVER (PARTITION BY team_id, run_id ORDER BY kickoff_utc, match_id)
         - ROW_NUMBER() OVER (PARTITION BY team_id, run_id, (points > 0) ORDER BY kickoff_utc, match_id) AS island
    FROM runs
), streaks AS (
    SELECT team_id, run_id, island,
           COUNT(*) AS matches,
           COUNT(*) FILTER (WHERE points = 3) AS wins,
           COUNT(*) FILTER (WHERE points = 1) AS draws,
           MIN(kickoff_utc)::date AS first_match,
           MAX(kickoff_utc)::date AS last_match,
           STRING_AGG(DISTINCT league_shortcut, '+') AS leagues
    FROM numbered
    WHERE points > 0
    GROUP BY team_id, run_id, island
), best AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY team_id ORDER BY matches DESC, first_match) AS rank_in_team
    FROM streaks
)
SELECT t.team_name, b.matches, b.wins, b.draws, b.first_match, b.last_match, b.leagues
FROM best b
JOIN dim_team t USING (team_id)
WHERE b.rank_in_team = 1
ORDER BY b.matches DESC, b.first_match
LIMIT 10;

-- Q14. Rolling form: points from the last five matches after every match of one team in one season (the window also looks back into the previous season). Change the team name or the season in this query to look at another team.
WITH form AS (
    SELECT team_id, season_start_year, matchday, kickoff_utc, is_home, goals_for, goals_against, points,
           SUM(points) OVER w AS points_last_5,
           COUNT(*) OVER w AS matches_in_window
    FROM fact_team_match
    WHERE team_id = (SELECT team_id FROM dim_team WHERE team_name ILIKE '%Bayern%' ORDER BY team_id LIMIT 1)
    WINDOW w AS (PARTITION BY team_id ORDER BY kickoff_utc, match_id ROWS BETWEEN 4 PRECEDING AND CURRENT ROW)
)
SELECT t.team_name, f.season_start_year, f.matchday, f.kickoff_utc::date AS match_date,
       CASE WHEN f.is_home THEN 'home' ELSE 'away' END AS venue,
       f.goals_for || ':' || f.goals_against AS score,
       f.points, f.points_last_5, f.matches_in_window
FROM form f
JOIN dim_team t USING (team_id)
WHERE f.season_start_year = 2025
ORDER BY f.kickoff_utc;

-- Q15a. Promoted teams: their Elo rating at the end of their last 2. Bundesliga season against the points they collected in their first Bundesliga season.
WITH last_bl2 AS (
    SELECT DISTINCT ON (e.team_id, m.season_start_year)
           e.team_id, m.season_start_year, e.rating_after AS elo_end_of_bl2
    FROM elo_rating e
    JOIN fact_match m USING (match_id)
    WHERE m.league_shortcut = 'bl2'
    ORDER BY e.team_id, m.season_start_year, m.kickoff_utc DESC, m.match_id DESC
)
SELECT b.season_start_year AS first_bl1_season, t.team_name, l.elo_end_of_bl2,
       b.points AS bl1_points, b.position AS bl1_position,
       CASE WHEN b.position >= 16 THEN 'yes' ELSE 'no' END AS bottom_three
FROM v_season_table b
JOIN last_bl2 l ON l.team_id = b.team_id AND l.season_start_year = b.season_start_year - 1
JOIN dim_team t ON t.team_id = b.team_id
WHERE b.league_shortcut = 'bl1'
ORDER BY b.season_start_year, b.points DESC;

-- Q15b. Promoted teams in total: how many, average points, and how strongly the Elo rating before promotion is linked to the points in the first Bundesliga season.
WITH last_bl2 AS (
    SELECT DISTINCT ON (e.team_id, m.season_start_year)
           e.team_id, m.season_start_year, e.rating_after AS elo_end_of_bl2
    FROM elo_rating e
    JOIN fact_match m USING (match_id)
    WHERE m.league_shortcut = 'bl2'
    ORDER BY e.team_id, m.season_start_year, m.kickoff_utc DESC, m.match_id DESC
), promoted AS (
    SELECT b.points, b.position, l.elo_end_of_bl2
    FROM v_season_table b
    JOIN last_bl2 l ON l.team_id = b.team_id AND l.season_start_year = b.season_start_year - 1
    WHERE b.league_shortcut = 'bl1'
)
SELECT COUNT(*) AS promoted_teams,
       ROUND(AVG(points), 1) AS avg_first_season_points,
       ROUND(AVG(elo_end_of_bl2)::numeric, 0) AS avg_elo_before_promotion,
       ROUND(CORR(elo_end_of_bl2, points)::numeric, 2) AS correlation_elo_points,
       COUNT(*) FILTER (WHERE position >= 16) AS finished_bottom_three,
       ROUND(100.0 * COUNT(*) FILTER (WHERE position >= 16) / NULLIF(COUNT(*), 0), 1) AS pct_bottom_three
FROM promoted;

-- Q16a. The 10 highest Elo ratings ever reached, one per team. The date is the match after which the peak was reached.
WITH peaks AS (
    SELECT DISTINCT ON (e.team_id)
           e.team_id, e.rating_after AS peak_rating, m.kickoff_utc::date AS reached_on,
           m.league_shortcut, m.season_start_year, m.matchday
    FROM elo_rating e
    JOIN fact_match m USING (match_id)
    ORDER BY e.team_id, e.rating_after DESC, m.kickoff_utc
)
SELECT t.team_name, p.peak_rating, p.reached_on, p.league_shortcut, p.season_start_year, p.matchday
FROM peaks p
JOIN dim_team t USING (team_id)
ORDER BY p.peak_rating DESC, p.reached_on
LIMIT 10;

-- Q16b. The 10 highest single ratings in the whole data set (a strong team can appear several times in a row).
SELECT t.team_name, e.rating_after AS rating, m.kickoff_utc::date AS match_date,
       m.league_shortcut, m.season_start_year, m.matchday
FROM elo_rating e
JOIN fact_match m USING (match_id)
JOIN dim_team t ON t.team_id = e.team_id
ORDER BY e.rating_after DESC, m.kickoff_utc
LIMIT 10;

-- Q17a. How often does the Elo favourite win? Test seasons only (2019 onwards). The favourite is the team with the higher rating before the match, home bonus included.
WITH test AS (
    SELECT m.match_id, p.elo_diff,
           CASE WHEN p.elo_diff > 0 THEN 'home' ELSE 'away' END AS favourite,
           CASE WHEN m.home_goals_ft > m.away_goals_ft THEN 'home'
                WHEN m.home_goals_ft < m.away_goals_ft THEN 'away'
                ELSE 'draw' END AS result
    FROM match_prediction p
    JOIN fact_match m USING (match_id)
    WHERE m.season_start_year >= 2019 AND m.is_finished AND p.elo_diff <> 0
)
SELECT COUNT(*) AS matches,
       ROUND(100.0 * COUNT(*) FILTER (WHERE result = favourite) / COUNT(*), 1) AS favourite_won_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE result = 'draw') / COUNT(*), 1) AS drawn_pct,
       ROUND(100.0 * COUNT(*) FILTER (WHERE result NOT IN (favourite, 'draw')) / COUNT(*), 1) AS favourite_lost_pct
FROM test;

-- Q17b. Calibration on the test seasons: when the model says 60-70 percent, does it happen about 65 percent of the time? One row per outcome and probability band.
WITH test AS (
    SELECT p.p_home, p.p_draw, p.p_away,
           (m.home_goals_ft > m.away_goals_ft)::int AS home_win,
           (m.home_goals_ft = m.away_goals_ft)::int AS draw,
           (m.home_goals_ft < m.away_goals_ft)::int AS away_win
    FROM match_prediction p
    JOIN fact_match m USING (match_id)
    WHERE m.season_start_year >= 2019 AND m.is_finished
), long AS (
    SELECT 'home win' AS outcome, p_home AS p, home_win AS hit FROM test
    UNION ALL SELECT 'draw', p_draw, draw FROM test
    UNION ALL SELECT 'away win', p_away, away_win FROM test
)
SELECT outcome,
       LEAST(FLOOR(p * 10), 9)::int * 10 AS band_from_pct,
       LEAST(FLOOR(p * 10), 9)::int * 10 + 10 AS band_to_pct,
       COUNT(*) AS matches,
       ROUND(100.0 * AVG(p), 1) AS mean_predicted_pct,
       ROUND(100.0 * AVG(hit), 1) AS observed_pct
FROM long
GROUP BY outcome, LEAST(FLOOR(p * 10), 9)::int
ORDER BY outcome DESC, band_from_pct;

-- Q17c. Multiclass Brier score by season (lower is better), Elo model against the naive baseline of the training seasons. Test seasons start in 2019.
WITH shares AS (
    SELECT AVG((home_goals_ft > away_goals_ft)::int) AS s_home,
           AVG((home_goals_ft = away_goals_ft)::int) AS s_draw,
           AVG((home_goals_ft < away_goals_ft)::int) AS s_away
    FROM fact_match
    WHERE is_finished AND season_start_year <= 2018
), scored AS (
    SELECT m.season_start_year,
           POWER(p.p_home - (m.home_goals_ft > m.away_goals_ft)::int, 2)
         + POWER(p.p_draw - (m.home_goals_ft = m.away_goals_ft)::int, 2)
         + POWER(p.p_away - (m.home_goals_ft < m.away_goals_ft)::int, 2) AS brier_elo,
           POWER(s.s_home - (m.home_goals_ft > m.away_goals_ft)::int, 2)
         + POWER(s.s_draw - (m.home_goals_ft = m.away_goals_ft)::int, 2)
         + POWER(s.s_away - (m.home_goals_ft < m.away_goals_ft)::int, 2) AS brier_baseline
    FROM match_prediction p
    JOIN fact_match m USING (match_id)
    CROSS JOIN shares s
    WHERE m.is_finished
)
SELECT season_start_year,
       COUNT(*) AS matches,
       ROUND(AVG(brier_elo)::numeric, 4) AS brier_elo,
       ROUND(AVG(brier_baseline)::numeric, 4) AS brier_baseline
FROM scored
WHERE season_start_year >= 2019
GROUP BY season_start_year
UNION ALL
SELECT 9999, COUNT(*), ROUND(AVG(brier_elo)::numeric, 4), ROUND(AVG(brier_baseline)::numeric, 4)
FROM scored
WHERE season_start_year >= 2019
ORDER BY season_start_year;


-- Q18. Speed of Q14. The notebook (section 8) runs EXPLAIN (ANALYZE, BUFFERS) in front of Q14 before and after these two indexes. The plans are saved in docs/explain_q14_before.txt and docs/explain_q14_after.txt.
CREATE INDEX IF NOT EXISTS ix_match_home_kickoff ON fact_match (home_team_id, kickoff_utc);
CREATE INDEX IF NOT EXISTS ix_match_away_kickoff ON fact_match (away_team_id, kickoff_utc);
ANALYZE fact_match;

-- Q19a. How much title probability did the simulation give the eventual champion? (bl1, one row per season)
SELECT t.season_start_year AS season,
       d.team_name AS champion,
       MAX(s.p_title) FILTER (WHERE s.as_of_matchday = 0)  AS before_season,
       MAX(s.p_title) FILTER (WHERE s.as_of_matchday = 10) AS after_md_10,
       MAX(s.p_title) FILTER (WHERE s.as_of_matchday = 17) AS after_md_17,
       MAX(s.p_title) FILTER (WHERE s.as_of_matchday = 25) AS after_md_25
FROM v_season_table t
JOIN dim_team d ON d.team_id = t.team_id
JOIN sim_results s ON s.league_shortcut = t.league_shortcut
                  AND s.season_start_year = t.season_start_year
                  AND s.team_id = t.team_id
WHERE t.league_shortcut = 'bl1' AND t.position = 1
GROUP BY t.season_start_year, d.team_name
ORDER BY t.season_start_year;

-- Q19b. On average, how much title probability did the eventual champion have after each matchday? (bl1)
SELECT s.as_of_matchday AS matchday,
       COUNT(*) AS seasons,
       ROUND(AVG(s.p_title), 3) AS avg_p_title_of_champion,
       ROUND(MIN(s.p_title), 3) AS lowest,
       ROUND(MAX(s.p_title), 3) AS highest
FROM v_season_table t
JOIN sim_results s ON s.league_shortcut = t.league_shortcut
                  AND s.season_start_year = t.season_start_year
                  AND s.team_id = t.team_id
WHERE t.league_shortcut = 'bl1' AND t.position = 1
  AND s.as_of_matchday IN (0, 5, 10, 15, 20, 25, 30, 34)
GROUP BY s.as_of_matchday
ORDER BY s.as_of_matchday;

-- Q19c. Who finished with the most points above the pre-season expectation? (bl1 and bl2, top 10)
SELECT t.league_shortcut, t.season_start_year AS season, d.team_name,
       s.expected_points AS expected_before_season, t.points AS actual_points,
       t.points - s.expected_points AS difference, t.position
FROM v_season_table t
JOIN dim_team d ON d.team_id = t.team_id
JOIN sim_results s ON s.league_shortcut = t.league_shortcut
                  AND s.season_start_year = t.season_start_year
                  AND s.team_id = t.team_id
WHERE s.as_of_matchday = 0
ORDER BY difference DESC
LIMIT 10;

-- Q19d. Who finished with the most points below the pre-season expectation? (bl1 and bl2, bottom 10)
SELECT t.league_shortcut, t.season_start_year AS season, d.team_name,
       s.expected_points AS expected_before_season, t.points AS actual_points,
       t.points - s.expected_points AS difference, t.position
FROM v_season_table t
JOIN dim_team d ON d.team_id = t.team_id
JOIN sim_results s ON s.league_shortcut = t.league_shortcut
                  AND s.season_start_year = t.season_start_year
                  AND s.team_id = t.team_id
WHERE s.as_of_matchday = 0
ORDER BY difference ASC
LIMIT 10;

-- Q19e. Title race of one season after selected matchdays: title probability per team (bl1, 2023/24)
SELECT d.team_name,
       MAX(s.p_title) FILTER (WHERE s.as_of_matchday = 0)  AS md_0,
       MAX(s.p_title) FILTER (WHERE s.as_of_matchday = 5)  AS md_5,
       MAX(s.p_title) FILTER (WHERE s.as_of_matchday = 10) AS md_10,
       MAX(s.p_title) FILTER (WHERE s.as_of_matchday = 15) AS md_15,
       MAX(s.p_title) FILTER (WHERE s.as_of_matchday = 20) AS md_20,
       MAX(s.p_title) FILTER (WHERE s.as_of_matchday = 25) AS md_25,
       MAX(s.p_title) FILTER (WHERE s.as_of_matchday = 30) AS md_30,
       MAX(s.p_title) FILTER (WHERE s.as_of_matchday = 34) AS md_34
FROM sim_results s
JOIN dim_team d ON d.team_id = s.team_id
WHERE s.league_shortcut = 'bl1' AND s.season_start_year = 2023
GROUP BY d.team_name
HAVING MAX(s.p_title) >= 0.05
ORDER BY MAX(s.p_title) DESC, d.team_name;