"""Flatten raw OpenLigaDB JSON into tidy DataFrames (one per database table).

Every function here is pure (no database, no network), so it can be unit-tested.
Volunteer-entered fields can be missing: those become None (NULL), never a dropped match.
"""
import json
import re
from pathlib import Path

import pandas as pd

HALFTIME_TYPE_ID = 1   # "Halbzeitergebnis"
FULLTIME_TYPE_ID = 2   # "Endergebnis"
LEAGUE_TIER = {"bl1": 1, "bl2": 2}
SEASON_SUFFIX = re.compile(r"\s*\d{4}/\d{2,4}\s*$")

MATCH_COLUMNS = [
    "match_id", "league_shortcut", "season_start_year", "matchday", "kickoff_utc",
    "home_team_id", "away_team_id", "home_goals_ht", "away_goals_ht",
    "home_goals_ft", "away_goals_ft", "is_finished", "attendance", "venue_id",
    "last_update_utc",
]
GOAL_COLUMNS = [
    "goal_id", "match_id", "minute", "scorer_id", "scorer_name",
    "score_home_after", "score_away_after", "is_penalty", "is_own_goal", "is_overtime",
]
TEAM_COLUMNS = ["team_id", "team_name", "short_name", "icon_url"]
VENUE_COLUMNS = ["venue_id", "city", "stadium"]
LEAGUE_COLUMNS = ["league_shortcut", "league_name", "tier"]


def non_negative(value):
    """Return value as int, or None when it is missing or negative."""
    if value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None

RESULT_TYPE_BY_NAME = {
    "Halbzeitergebnis": 1,
    "Halbzeit": 1,
    "Endergebnis": 2,
}


def normalise_results(match_results):
    """Map result names to the standard type ids (1 = halftime, 2 = final).

    bl2 2010/11 stores both results with resultTypeID 0, so the name is used first.
    """
    fixed = []
    for r in match_results or []:
        type_id = RESULT_TYPE_BY_NAME.get(r.get("resultName"), r.get("resultTypeID"))
        fixed.append({**r, "resultTypeID": type_id})
    return fixed

def get_score(match_results, result_type_id):
    """Return (home, away) for one result type, or (None, None) if it is absent."""
    match_results = normalise_results(match_results)
    for result in match_results or []:
        if result.get("resultTypeID") == result_type_id:
            return non_negative(result.get("pointsTeam1")), non_negative(result.get("pointsTeam2"))
    return None, None


def parse_kickoff_utc(match):
    """Kickoff as a UTC timestamp; falls back to local time plus its zone if needed."""
    if match.get("matchDateTimeUTC"):
        return pd.Timestamp(match["matchDateTimeUTC"]).tz_convert("UTC")
    if match.get("matchDateTime"):
        return pd.Timestamp(match["matchDateTime"]).tz_localize("Europe/Berlin").tz_convert("UTC")
    return None


def parse_last_update(match):
    """lastUpdateDateTime has no timezone in the API; it is treated as UTC, consistently."""
    value = match.get("lastUpdateDateTime")
    if not value:
        return None
    stamp = pd.Timestamp(value)
    return stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")


def parse_match(match):
    """Turn one API match into one fact_match row (a dict)."""
    home_ht, away_ht = get_score(match.get("matchResults"), HALFTIME_TYPE_ID)
    home_ft, away_ft = get_score(match.get("matchResults"), FULLTIME_TYPE_ID)
    location = match.get("location") or {}
    return {
        "match_id": match["matchID"],
        "league_shortcut": match["leagueShortcut"],
        "season_start_year": match["leagueSeason"],
        "matchday": (match.get("group") or {}).get("groupOrderID"),
        "kickoff_utc": parse_kickoff_utc(match),
        "home_team_id": match["team1"]["teamId"],
        "away_team_id": match["team2"]["teamId"],
        "home_goals_ht": home_ht, "away_goals_ht": away_ht,
        "home_goals_ft": home_ft, "away_goals_ft": away_ft,
        "is_finished": bool(match.get("matchIsFinished")),
        "attendance": non_negative(match.get("numberOfViewers")),
        "venue_id": location.get("locationID"),
        "last_update_utc": parse_last_update(match),
    }


def parse_goals(match, rejected=None):
    """Turn the goals list of one match into fact_goal rows.

    A goal without a running score cannot be stored (score columns are NOT NULL) and
    cannot be repaired, so it is appended to `rejected` instead of being dropped silently.
    """
    rows = []
    for goal in match.get("goals") or []:
        if goal.get("scoreTeam1") is None or goal.get("scoreTeam2") is None:
            if rejected is not None:
                rejected.append({"goal_id": goal.get("goalID"), "match_id": match["matchID"],
                                 "reason": "missing running score"})
            continue
        if goal["scoreTeam1"] == 0 and goal["scoreTeam2"] == 0:
            if rejected is not None:
                rejected.append({"goal_id": goal.get("goalID"), "match_id": match["matchID"],
                                 "reason": "placeholder row (running score 0-0)"})
            continue
        name = goal.get("goalGetterName")
        rows.append({
            "goal_id": goal["goalID"],
            "match_id": match["matchID"],
            "minute": non_negative(goal.get("matchMinute")),
            "scorer_id": goal.get("goalGetterID") or None,
            "scorer_name": name[:100] if name else None,
            "score_home_after": goal["scoreTeam1"],
            "score_away_after": goal["scoreTeam2"],
            "is_penalty": bool(goal.get("isPenalty")),
            "is_own_goal": bool(goal.get("isOwnGoal")),
            "is_overtime": bool(goal.get("isOvertime")),
        })
    return rows


def parse_team(team):
    """One team object -> one dim_team row."""
    return {"team_id": team["teamId"], "team_name": team["teamName"],
            "short_name": team.get("shortName"), "icon_url": team.get("teamIconUrl")}


def parse_venue(match):
    """The location of a match -> a dim_venue row, or None when there is no location."""
    location = match.get("location") or {}
    if location.get("locationID") is None:
        return None
    return {"venue_id": location["locationID"], "city": location.get("locationCity"),
            "stadium": location.get("locationStadium")}


def parse_season(matches):
    """Parse one league-season (list of API matches) into row lists per table."""
    out = {"matches": [], "goals": [], "teams": [], "venues": [], "rejected_goals": []}
    for match in matches:
        out["matches"].append(parse_match(match))
        out["goals"].extend(parse_goals(match, out["rejected_goals"]))
        out["teams"].extend([parse_team(match["team1"]), parse_team(match["team2"])])
        venue = parse_venue(match)
        if venue:
            out["venues"].append(venue)
    return out


def league_row(matches):
    """dim_league row from the first match of a season (season suffix removed from the name)."""
    first = matches[0]
    shortcut = first["leagueShortcut"]
    return {"league_shortcut": shortcut,
            "league_name": SEASON_SUFFIX.sub("", first["leagueName"])[:100],
            "tier": LEAGUE_TIER[shortcut]}


def nullable(df):
    """Replace pandas missing markers with None so PostgreSQL stores NULL."""
    return df.astype(object).where(df.notna(), None)


def parse_raw_dir(raw_dir, leagues, seasons):
    """Read every raw match file and return one DataFrame per table.

    Files are read oldest to newest, so the newest team name wins in dim_team.
    Goals that cannot be stored come back separately in "rejected_goals".
    """
    raw_dir = Path(raw_dir)
    matches, goals, teams, venues, leagues_out, rejected = [], [], [], [], [], []
    for league in leagues:
        for season in seasons:
            path = raw_dir / f"{league}_{season}.json"
            if not path.exists():
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            if not data:
                continue
            parsed = parse_season(data)
            matches += parsed["matches"]; goals += parsed["goals"]
            teams += parsed["teams"]; venues += parsed["venues"]
            rejected += parsed["rejected_goals"]
            leagues_out.append(league_row(data))
    frames = {
        "dim_league": pd.DataFrame(leagues_out, columns=LEAGUE_COLUMNS).drop_duplicates("league_shortcut", keep="last"),
        "dim_team": pd.DataFrame(teams, columns=TEAM_COLUMNS).drop_duplicates("team_id", keep="last"),
        "dim_venue": pd.DataFrame(venues, columns=VENUE_COLUMNS).drop_duplicates("venue_id", keep="last"),
        "fact_match": pd.DataFrame(matches, columns=MATCH_COLUMNS).drop_duplicates("match_id", keep="last"),
        "fact_goal": pd.DataFrame(goals, columns=GOAL_COLUMNS).drop_duplicates("goal_id", keep="last"),
        "rejected_goals": pd.DataFrame(rejected, columns=["goal_id", "match_id", "reason"]),
    }
    return {name: nullable(df) for name, df in frames.items()}
