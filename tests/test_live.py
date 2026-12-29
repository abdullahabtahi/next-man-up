import pandas as pd
import pytest

from nextman import live
from nextman.contracts import ContractError
from tests.conftest import DAY, write_daily


def test_a_slate_reads_real_tip_times_and_regular_games_only(daily):
    slate = daily()
    assert list(slate.games.game) == ["00299998", "00299999"]
    assert [f"{t:%d %H:%M %Z}" for t in slate.games.tip_utc] == ["09 00:00 UTC", "09 03:00 UTC"]


def test_a_name_we_cannot_match_is_reported_not_dropped_quietly(daily):
    assert daily().warnings == ("Nobody, Known (Town Alphas, Out) is not in the player list",)


@pytest.mark.parametrize(
    "a, b", [("Cenac Jr., Christopher", "Cenac, Christopher"), ("Dončić, Luka", "Doncic, Luka")]
)
def test_names_match_through_suffixes_and_accents(a, b):
    assert live.plain(a) == live.plain(b)


def test_different_men_stay_different():
    assert live.plain("Williams, Jalen") != live.plain("Williams, Jaylin")


def test_an_empty_report_or_a_new_status_stops_the_build(daily):
    with pytest.raises(ContractError, match="no rows"):
        daily(lambda p: p["report"].update(slots=[]))
    with pytest.raises(ContractError, match="unknown injury status"):
        daily(lambda p: p["report"]["slots"][0]["rows"][0].update(current_status="Resting"))


def test_a_missing_box_score_is_noticed(daily):
    def lose_last_game(payloads):
        rows = payloads["logs"]["resultSets"][0]["rowSet"]
        last = max(r[0] for r in rows if r[1] == 1)
        rows[:] = [r for r in rows if r[0] != last]

    slate = daily(lose_last_game)
    assert live.waiting_for_box_score(slate, 1)
    assert not live.waiting_for_box_score(daily(), 1)


def test_half_a_box_score_does_not_count(daily):
    def cut(payloads):
        rows = payloads["logs"]["resultSets"][0]["rowSet"]
        last = max(r[0] for r in rows if r[1] == 1)
        his = [r for r in rows if r[0] == last and r[1] == 1]
        rows[:] = [r for r in rows if r not in his[3:]]

    assert live.waiting_for_box_score(daily(cut), 1)


@pytest.mark.parametrize(
    ("name", "found"),
    [
        ("Yang, Hansen", 1),
        ("Cenac Jr., Christopher", 2),
        ("Williams, Jaylin", 4),
        ("Williams, Jayl", 4),
        ("Cenac, Ch", None),
        ("Smith, Jale", None),
        ("No, One", None),
    ],
)
def test_a_man_is_found_under_swapped_or_short_names_but_never_guessed(name, found):
    team = [("Hansen, Yang", 1), ("Cenac Jr., Chris", 2), ("Williams, Jalen", 3), ("Williams, Jaylin", 4)]
    team += [("Smith, Jalen", 5), ("Smith, Jaleel", 6)]
    assert live.match(name, team) == found


def test_a_changed_file_stops_with_a_reason(daily):
    with pytest.raises(ContractError, match="new shape"):
        daily(lambda p: p["schedule"].pop("leagueSchedule"))
    with pytest.raises(ContractError, match="missing columns"):
        daily(lambda p: p["logs"]["resultSets"][0]["headers"].__setitem__(8, "FTX"))
    with pytest.raises(ContractError, match="lists a game twice"):
        daily(
            lambda p: p["schedule"]["leagueSchedule"]["gameDates"].append(
                p["schedule"]["leagueSchedule"]["gameDates"][0]
            )
        )


def test_yesterdays_report_is_not_todays(daily):
    def old(payloads):
        for row in payloads["report"]["slots"][0]["rows"]:
            row["report_datetime"] = "2025-01-07T00:00:00"

    with pytest.raises(ContractError, match="no midnight injury report"):
        daily(old)


def test_only_complete_box_scores_are_graded(tmp_path, folder):
    def cut(payloads):
        rows = payloads["logs"]["resultSets"][0]["rowSet"]
        last = max(r[0] for r in rows if r[1] == 1)
        rows[:] = [r for r in rows if not (r[0] == last and r[1] == 1 and r[3] != 101)]

    whole = live.box_scores(write_daily(tmp_path / "a", folder), 2025)
    part = live.box_scores(write_daily(tmp_path / "b", folder, change=cut), 2025)
    lost = set(whole.game + whole.team_code) - set(part.game + part.team_code)
    assert len(lost) == 1
    assert next(iter(lost)).endswith("ALP")


def test_a_box_score_must_be_whole_even_in_overtime(monkeypatch):
    monkeypatch.undo()  # the real limits, not the made-up league's
    man = lambda game, team, minutes: {"game": game, "team": team, "min": minutes}  # noqa: E731
    rows = [man("a", 1, 240), man("a", 2, 236), man("overtime", 1, 265), man("overtime", 2, 235)]
    rows += [man("half", 1, 150), man("half", 2, 150)]
    whole = live.complete(pd.DataFrame(rows).set_index(["game", "team"])["min"])
    assert whole[whole].index.tolist() == [("a", 1), ("a", 2), ("overtime", 1)]


def test_last_nights_missing_box_score_is_noticed(daily):
    def lose(payloads):
        rows = payloads["logs"]["resultSets"][0]["rowSet"]
        last = max(r[0] for r in rows if r[1] == 1)
        rows[:] = [r for r in rows if r[0] != last]

    assert not live.waiting_for_box_score(daily(), 1)
    assert live.waiting_for_box_score(daily(lose), 1)


def test_a_report_filed_in_the_morning_still_counts_as_missing_at_midnight(daily):
    def late(payloads):
        row = dict(
            payloads["report"]["slots"][0]["rows"][0], team="Town Deltas", report_datetime=f"{DAY}T09:30:00"
        )
        payloads["report"]["slots"].append({"rows": [row]})

    assert daily(late).unreported == frozenset({4})


def test_a_season_that_has_not_begun_has_no_box_scores(tmp_path):
    assert live.box_scores(tmp_path, 2030).empty
