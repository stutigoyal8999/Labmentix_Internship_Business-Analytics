from src.transform.parse import normalise_results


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