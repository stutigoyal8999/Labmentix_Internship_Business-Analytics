from src.transform.parse import normalise_results, parse_goals

def test_old_season_result_names_are_mapped():
    raw = [
        {"resultName": "Endergebnis", "resultTypeID": 0, "pointsTeam1": 3, "pointsTeam2": 2},
        {"resultName": "Halbzeit", "resultTypeID": 0, "pointsTeam1": 1, "pointsTeam2": 1},
    ]
    types = {r["resultName"]: r["resultTypeID"] for r in normalise_results(raw)}
    assert types == {"Endergebnis": 2, "Halbzeit": 1}


def test_normal_season_is_unchanged_and_none_is_safe():
    raw = [{"resultName": "Endergebnis", "resultTypeID": 2, "pointsTeam1": 1, "pointsTeam2": 0}]
    assert normalise_results(raw)[0]["resultTypeID"] == 2
    assert normalise_results(None) == []

def test_zero_zero_placeholder_and_missing_score_are_rejected():
    match = {"matchID": 1, "goals": [
        {"goalID": 10, "scoreTeam1": 0, "scoreTeam2": 0},
        {"goalID": 11, "scoreTeam1": None, "scoreTeam2": None},
        {"goalID": 12, "scoreTeam1": 1, "scoreTeam2": 0, "matchMinute": 5, "goalGetterName": "A"},
    ]}
    rejected = []
    rows = parse_goals(match, rejected)
    assert [r["goal_id"] for r in rows] == [12]
    assert [r["goal_id"] for r in rejected] == [10, 11]
    assert rejected[0]["reason"].startswith("placeholder")