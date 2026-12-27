"""Data-quality rules for the Bundesliga database.

Every rule is one SQL query that returns two numbers in this order:
    failed_rows, total_rows
A rule passes when failed_rows <= max_fail_share * total_rows (default: no failures allowed).

Severity:
    ERROR  the data is structurally wrong. The pipeline must stop before the marts (Elo, simulation) are loaded.
    WARN   a known or tolerated weakness of the source. It is recorded and shown, the pipeline continues.

Stage:
    core   checks on the loaded raw facts, run before the marts are built.
    marts  checks on the model outputs (Elo ratings, simulation results).
"""
from dataclasses import dataclass

MATCHES_PER_SEASON = 306      # 18 teams, each pair twice
GAMES_PER_TEAM_SIDE = 17      # 17 home and 17 away matches per team and season
ELO_MIN, ELO_MAX = 1000, 2200
MAX_PLAUSIBLE_ATTENDANCE = 90000   # the biggest stadium holds about 81,000


@dataclass(frozen=True)
class Rule:
    name: str
    table: str
    severity: str            # "ERROR" or "WARN"
    stage: str               # "core" or "marts"
    description: str
    sql: str                 # returns: failed_rows, total_rows
    max_fail_share: float = 0.0
    portable: bool = True    # False = uses PostgreSQL-only syntax


RULES = [
    # ------------------------------------------------------------ ERROR, core
    Rule(
        "season_has_306_matches", "fact_match", "ERROR", "core",
        "Every league-season has exactly 306 matches (18 teams, each pair twice).",
        f"""
        SELECT COUNT(*) FILTER (WHERE n <> {MATCHES_PER_SEASON}), COUNT(*)
        FROM (SELECT league_shortcut, season_start_year, COUNT(*) AS n
              FROM fact_match GROUP BY league_shortcut, season_start_year) s
        """,
    ),
    Rule(
        "team_season_17_home_17_away", "fact_match", "ERROR", "core",
        "Every team plays 17 home and 17 away matches in each season.",
        f"""
        WITH team_games AS (
            SELECT league_shortcut, season_start_year, home_team_id AS team_id, 1 AS is_home FROM fact_match
            UNION ALL
            SELECT league_shortcut, season_start_year, away_team_id, 0 FROM fact_match
        ), per_team AS (
            SELECT league_shortcut, season_start_year, team_id,
                   SUM(is_home) AS home_games, SUM(1 - is_home) AS away_games
            FROM team_games GROUP BY league_shortcut, season_start_year, team_id
        )
        SELECT COUNT(*) FILTER (WHERE home_games <> {GAMES_PER_TEAM_SIDE} OR away_games <> {GAMES_PER_TEAM_SIDE}),
               COUNT(*)
        FROM per_team
        """,
    ),
    Rule(
        "finished_match_has_final_score", "fact_match", "ERROR", "core",
        "Every finished match has a final score for both teams.",
        """
        SELECT COUNT(*) FILTER (WHERE home_goals_ft IS NULL OR away_goals_ft IS NULL), COUNT(*)
        FROM fact_match WHERE is_finished
        """,
    ),
    Rule(
        "validation_covers_every_team_season", "table_validation", "ERROR", "core",
        "Every team-season in fact_match has a row in table_validation.",
        """
        SELECT COUNT(*) FILTER (WHERE v.team_id IS NULL), COUNT(*)
        FROM (SELECT DISTINCT league_shortcut, season_start_year, home_team_id AS team_id FROM fact_match) t
        LEFT JOIN table_validation v
               ON v.league_shortcut = t.league_shortcut
              AND v.season_start_year = t.season_start_year
              AND v.team_id = t.team_id
        """,
    ),
    Rule(
        "validation_exceptions_documented", "table_validation", "ERROR", "core",
        "Every team-season whose rebuilt points differ from the official table has an explanation.",
        """
        SELECT COUNT(*) FILTER (WHERE points_diff <> 0 AND (explanation IS NULL OR explanation = '')), COUNT(*)
        FROM table_validation
        """,
    ),
    # ------------------------------------------------------------ ERROR, marts
    Rule(
        "elo_rating_in_range", "elo_rating", "ERROR", "marts",
        f"Elo ratings stay between {ELO_MIN} and {ELO_MAX}.",
        f"""
        SELECT COUNT(*) FILTER (WHERE rating_before < {ELO_MIN} OR rating_before > {ELO_MAX}
                                   OR rating_after  < {ELO_MIN} OR rating_after  > {ELO_MAX}),
               COUNT(*)
        FROM elo_rating
        """,
    ),
    Rule(
        "elo_two_rows_per_match", "elo_rating", "ERROR", "marts",
        "Every rated match has exactly two Elo rows (one per team).",
        """
        SELECT COUNT(*) FILTER (WHERE n <> 2), COUNT(*)
        FROM (SELECT match_id, COUNT(*) AS n FROM elo_rating GROUP BY match_id) s
        """,
    ),
    Rule(
        "prediction_probabilities_sum_to_one", "match_prediction", "ERROR", "marts",
        "For every match the three outcome probabilities add up to 1 (within 0.001).",
        """
        SELECT COUNT(*) FILTER (WHERE ABS(p_home + p_draw + p_away - 1) > 0.001), COUNT(*)
        FROM match_prediction
        """,
    ),
    Rule(
        "sim_title_probabilities_sum_to_one", "sim_results", "ERROR", "marts",
        "For every simulated league table the title probabilities add up to 1 (within 0.001).",
        """
        SELECT COUNT(*) FILTER (WHERE ABS(total - 1) > 0.001), COUNT(*)
        FROM (SELECT SUM(p_title) AS total FROM sim_results
              GROUP BY league_shortcut, season_start_year, as_of_matchday) s
        """,
    ),
    # ------------------------------------------------------------ WARN, core
    Rule(
        "goal_rows_match_final_score", "fact_goal", "WARN", "core",
        "The number of goal rows equals the goals in the final score. Known gaps: the API has no goal list "
        "for many matches of 2010 and 2011.",
        """
        SELECT COUNT(*) FILTER (WHERE COALESCE(g.n, 0) <> m.home_goals_ft + m.away_goals_ft), COUNT(*)
        FROM fact_match m
        LEFT JOIN (SELECT match_id, COUNT(*) AS n FROM fact_goal GROUP BY match_id) g ON g.match_id = m.match_id
        WHERE m.is_finished AND m.home_goals_ft IS NOT NULL AND m.away_goals_ft IS NOT NULL
        """,
    ),
    Rule(
        "goal_running_score_ends_at_final_score", "fact_goal", "WARN", "core",
        "When the number of goal rows is right, the last running score equals the final score "
        "(catches running scores stored the wrong way round).",
        """
        SELECT COUNT(*) FILTER (WHERE g.last_home <> m.home_goals_ft OR g.last_away <> m.away_goals_ft), COUNT(*)
        FROM fact_match m
        JOIN (SELECT match_id, COUNT(*) AS n,
                     MAX(score_home_after) AS last_home, MAX(score_away_after) AS last_away
              FROM fact_goal GROUP BY match_id) g ON g.match_id = m.match_id
        WHERE m.is_finished AND g.n = m.home_goals_ft + m.away_goals_ft
        """,
    ),
    Rule(
        "goal_minute_known", "fact_goal", "WARN", "core",
        "At most 5% of the goals have no minute.",
        "SELECT COUNT(*) FILTER (WHERE minute IS NULL), COUNT(*) FROM fact_goal",
        max_fail_share=0.05,
    ),
    Rule(
        "goal_minute_in_range", "fact_goal", "WARN", "core",
        "Goal minutes lie between 0 and 120.",
        """
        SELECT COUNT(*) FILTER (WHERE minute < 0 OR minute > 120), COUNT(minute) FROM fact_goal
        """,
    ),
    Rule(
        "goal_scorer_known", "fact_goal", "WARN", "core",
        "At most 5% of the goals have no scorer id.",
        "SELECT COUNT(*) FILTER (WHERE scorer_id IS NULL OR scorer_id = 0), COUNT(*) FROM fact_goal",
        max_fail_share=0.05,
    ),
    Rule(
        "halftime_score_present", "fact_match", "WARN", "core",
        "Finished matches with a final score also have a halftime score.",
        """
        SELECT COUNT(*) FILTER (WHERE home_goals_ht IS NULL OR away_goals_ht IS NULL), COUNT(*)
        FROM fact_match WHERE is_finished AND home_goals_ft IS NOT NULL
        """,
    ),
    Rule(
        "halftime_not_above_final", "fact_match", "WARN", "core",
        "The halftime score is never higher than the final score.",
        """
        SELECT COUNT(*) FILTER (WHERE home_goals_ht > home_goals_ft OR away_goals_ht > away_goals_ft), COUNT(*)
        FROM fact_match
        WHERE home_goals_ht IS NOT NULL AND away_goals_ht IS NOT NULL
          AND home_goals_ft IS NOT NULL AND away_goals_ft IS NOT NULL
        """,
    ),
    Rule(
        "attendance_plausible", "fact_match", "WARN", "core",
        f"Recorded attendance is not above {MAX_PLAUSIBLE_ATTENDANCE:,} (typing errors such as 450,000).",
        f"""
        SELECT COUNT(*) FILTER (WHERE attendance > {MAX_PLAUSIBLE_ATTENDANCE}), COUNT(attendance)
        FROM fact_match
        """,
    ),
    Rule(
        "attendance_recorded", "fact_match", "WARN", "core",
        "At most half of the matches have no attendance. The source leaves it empty for most seasons.",
        "SELECT COUNT(*) FILTER (WHERE attendance IS NULL), COUNT(*) FROM fact_match",
        max_fail_share=0.5,
    ),
    Rule(
        "kickoff_in_season_window", "fact_match", "WARN", "core",
        "Kickoff lies between 1 July of the season year and 31 July of the next year.",
        """
        SELECT COUNT(*) FILTER (WHERE kickoff_utc < make_date(season_start_year, 7, 1)::timestamptz
                                   OR kickoff_utc >= make_date(season_start_year + 1, 8, 1)::timestamptz),
               COUNT(*)
        FROM fact_match
        """,
        portable=False,
    ),
]
