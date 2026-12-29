import pandas as pd
import pytest

from nextman import score


def sheet(**extra):
    men = [(11, 0.5, 20.0, True), (12, 0.4, 15.0, False), (13, 0.3, 30.0, False), (14, 0.1, 25.0, False)]
    players = [{"id": i, "c": c, "exact": u, "ball": b} for i, c, u, b in men] + [
        {"id": 15, "c": None, "ball": False}
    ]
    return {"id": "g-10", "game": "g", "ab": "AAA", "star_id": 10, "players": players, **extra}


def box(**minutes):
    rows = [("g", "AAA", int(k[1:]), float(m), float(m)) for k, m in minutes.items()]
    return pd.DataFrame(rows, columns=["game", "team_code", "player", "min", "load"])


def test_a_night_he_sat_is_graded_by_hand():
    grade = score.grade_sheet(sheet(), box(m11=26, m12=19, m13=36, m14=20, m15=22))
    assert grade["hits"] == [11, 13]  # +6 and +6; +4 does not count
    assert grade["biggest"] and grade["three"]
    assert (grade["said"], grade["happened"]) == (1.3, 2)
    assert grade["random_one"] == 0.5
    assert grade["random_three"] == 1.0
    assert grade["ball"] is False  # man 13 had the highest load


def test_exactly_five_extra_counts_and_not_playing_is_a_miss():
    grade = score.grade_sheet(sheet(), box(m12=20))
    assert grade["hits"] == [12]
    assert not grade["biggest"]


def test_a_night_he_played_is_listed_but_not_graded():
    grade = score.grade_sheet(sheet(), box(m10=3, m11=40))
    assert grade == {"id": "g-10", "sat": False, "star_minutes": 3.0}


def test_no_box_score_means_waiting():
    entries = [{"day": "2026-12-29", "forecast": {"sheets": [sheet(), sheet(id="h-10", game="h")]}}]
    card = score.scorecard(entries, box(m11=26, m13=36))
    assert (card["sheets"], card["graded"], card["waiting"], card["he_played"]) == (2, 1, 1, 0)
    assert card["three"] == 1.0
    assert card["team_nights"] == 1


def test_an_empty_record_claims_nothing():
    card = score.scorecard([], box(m11=26))
    assert card["graded"] == 0
    assert card["three"] is None


def test_said_against_happened_adds_up():
    entries = [{"day": "d", "forecast": {"sheets": [sheet()]}}]
    card = score.scorecard(entries, box(m11=26, m13=36))
    assert card["said"] == pytest.approx(1.3)
    assert card["happened"] == 2
