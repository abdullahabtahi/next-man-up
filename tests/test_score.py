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
    rows = [("g", "d", "AAA", int(k[1:]), f"Man {k[1:]}", float(m), float(m)) for k, m in minutes.items()]
    return pd.DataFrame(rows, columns=["game", "day", "team_code", "player", "name", "min", "load"])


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
    entries = [{"day": "d", "forecast": {"sheets": [sheet(), sheet(id="h-10", game="h")]}}]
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


def test_a_game_moved_to_another_day_is_void():
    card = score.scorecard([{"day": "earlier", "forecast": {"sheets": [sheet()]}}], box(m11=26))
    assert (card["moved"], card["graded"], card["waiting"]) == (1, 0, 0)


def test_the_ball_is_not_judged_when_he_did_not_play():
    assert score.grade_sheet(sheet(), box(m12=20))["ball"] is None
    assert score.grade_sheet(sheet(), box(m11=40, m12=20))["ball"] is True


def test_graded_sheets_come_back_as_replays():
    entries = [{"day": "d", "forecast": {"sheets": [sheet()]}}]
    logs = box(m11=26, m13=36)
    done = score.finished(entries, score.scorecard(entries, logs), logs)
    assert [(p["a"], p["up"]) for p in done[0]["players"][:3]] == [(26, True), (0, False), (36, True)]
    assert done[0]["date"] == "d"


def test_a_fourth_name_coming_through_does_not_count_as_our_top_three():
    names = [{"id": i, "c": 0.9 - i / 10, "exact": 10.0, "u": 10, "ball": False} for i in range(5)]
    grade = score.grade_sheet(
        {**sheet(), "star_id": 99, "players": names}, box(m0=10, m1=10, m2=10, m3=30, m4=10)
    )
    assert (grade["biggest"], grade["three"], grade["hits"]) == (False, False, [3])


def test_the_scorecard_counts_wrong_ball_calls_as_wrong():
    entries = [{"day": "d", "forecast": {"sheets": [sheet()]}}]
    wrong, right = (score.scorecard(entries, box(m11=a, m13=b)) for a, b in ((26, 36), (36, 26)))
    assert [(c["ball_named"], c["ball_right"]) for c in (wrong, right)] == [(1, 0), (1, 1)]


def test_the_biggest_jump_from_an_unlisted_man_is_owned_up_to():
    before = pd.concat([box(m11=20, m16=4).assign(game=f"g{i}", day=f"a{i}") for i in range(3)])
    entries = [{"day": "d", "forecast": {"sheets": [sheet()]}}]
    for tonight, owned in ((box(m11=26, m16=21), {"n": "Man 16", "x": 17}), (box(m11=45, m16=21), None)):
        logs = pd.concat([before, tonight], ignore_index=True)
        assert score.finished(entries, score.scorecard(entries, logs), logs)[0]["off"] == owned
