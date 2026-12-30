import json

import numpy as np
import pandas as pd
import pytest

from nextman import ledger, tonight
from nextman.contracts import ContractError
from tests.conftest import DAY, code, name

MORNING = pd.Timestamp(f"{DAY}T14:00:00Z")


@pytest.fixture
def forecast(daily, learned):
    return tonight.build(daily(), *learned)


def test_every_healthy_regular_gets_a_sheet_and_nobody_replaces_himself(forecast):
    stars = {s["star"] for s in forecast["sheets"]}
    assert {name(1, 0), name(1, 1), name(3, 0), name(4, 1)} <= stars
    assert all(s["usual"] >= 25 for s in forecast["sheets"])
    assert all(s["star_id"] not in {p["id"] for p in s["players"]} for s in forecast["sheets"])


def test_a_man_already_out_is_on_no_other_sheet(forecast):
    gone = name(2, 1)
    others = [s for s in forecast["sheets"] if s["ab"] == "BRA" and s["star"] != gone]
    assert others
    assert all(gone not in {p["n"] for p in s["players"]} and gone in s["also_out"] for s in others)


def test_a_traded_man_is_treated_as_gone(daily, learned):
    def trade(payloads):
        for row in payloads["players"]["resultSets"][0]["rowSet"]:
            if row[2] == name(1, 2):
                row[3] = 4

    sheets = [s for s in tonight.build(daily(trade), *learned)["sheets"] if s["ab"] == "ALP"]
    assert sheets
    assert all(name(1, 2) != s["star"] and name(1, 2) not in {p["n"] for p in s["players"]} for s in sheets)


def test_names_are_ordered_by_chance_and_carry_a_possible_range(forecast):
    for sheet in forecast["sheets"]:
        chances = [p["c"] for p in sheet["players"] if p["c"] is not None]
        assert chances == sorted(chances, reverse=True)
        assert all(p["lo"] <= p["e"] <= p["hi"] for p in sheet["players"] if p["c"] is not None)


def test_every_game_without_a_sheet_says_why(daily, learned):
    def postpone(payloads):
        games = payloads["schedule"]["leagueSchedule"]["gameDates"][0]["games"]
        games[-3]["postponedStatus"] = "Y"
        games[-2]["gameStatusText"] = "TBD"

    result = tonight.build(daily(postpone), *learned)
    assert result["sheets"] == []
    assert [s["why"] for s in result["skipped"]] == ["postponed", "tip-off time not known"]


def test_games_that_have_begun_are_split_off(forecast):
    left, reasons = tonight.started(forecast["sheets"], pd.Timestamp("2025-01-09T00:00:00Z"))
    assert {s["game"] for s in left} == {"00299999"}
    assert [r["why"] for r in reasons] == ["started before today's sheets were ready"]


def test_the_forecast_can_be_sealed_as_it_is(forecast, tmp_path):
    made = {"sealed_at": MORNING.isoformat(), "code": "c", "learned_from": {}, "inputs": [], "grading": "g"}
    entry = ledger.seal(tmp_path, forecast, made)
    assert json.loads(json.dumps(entry)) == entry


def test_a_strange_forecast_stops_the_build(forecast):
    forecast["sheets"][0]["players"][0]["c"] = 1.0
    with pytest.raises(ContractError, match="impossible"):
        tonight.check(forecast["sheets"])


def test_a_day_without_games_builds_an_empty_slate(daily, learned):
    def rest(payloads):
        games = payloads["schedule"]["leagueSchedule"]["gameDates"][0]["games"]
        del games[-3:]

    result = tonight.build(daily(rest), *learned)
    assert result["sheets"] == []
    assert result["skipped"] == [{"what": "any team", "why": "no regular-season games today"}]


def same(a, b):
    return json.dumps(a["sheets"], sort_keys=True) == json.dumps(b["sheets"], sort_keys=True)


def test_news_after_midnight_changes_nothing(daily, learned, forecast):
    """The most important test here: live, the evening's news must not reach the forecast."""

    def evening(payloads):
        row = dict(
            payloads["report"]["slots"][0]["rows"][0], current_status="Out", report_datetime=f"{DAY}T17:30:00"
        )
        payloads["report"]["slots"].append({"rows": [row]})

    assert same(tonight.build(daily(evening), *learned), forecast)


def test_tonights_own_box_score_changes_nothing(daily, learned, forecast):
    def already_played(payloads):
        table = payloads["logs"]["resultSets"][0]
        for row in [r for r in table["rowSet"] if r[1] in (1, 2)][:20]:
            table["rowSet"].append(["00299998", *row[1:]])

    def unique(payloads):
        already_played(payloads)
        rows = payloads["logs"]["resultSets"][0]["rowSet"]
        rows[:] = list({(r[0], r[1], r[3]): r for r in rows}.values())

    assert same(tonight.build(daily(unique), *learned), forecast)


def test_a_night_with_nobody_questionable_still_builds(daily, learned):
    def settled(payloads):
        for row in payloads["report"]["slots"][0]["rows"]:
            row["current_status"] = "Out"

    result = tonight.build(daily(settled), *learned)
    assert result["sheets"]
    assert all(s["wait"] is None for s in result["sheets"])


def test_a_team_that_had_not_filed_is_marked(daily, learned, forecast):
    assert {s["ab"]: s["reported"] for s in forecast["sheets"]} == {
        "ALP": True, "BRA": True, "COM": True, "DEL": False}  # fmt: skip


def test_only_a_man_who_played_last_time_gets_a_sheet(daily, learned):
    def rested(payloads):
        rows = payloads["logs"]["resultSets"][0]["rowSet"]
        last = max(r[0] for r in rows if r[1] == 1)
        rows[:] = [r for r in rows if not (r[0] == last and r[4] == name(1, 1))]

    stars = {s["star"] for s in tonight.build(daily(rested), *learned)["sheets"]}
    assert name(1, 1) not in stars
    assert name(1, 2) in stars


def test_a_postponed_game_in_the_past_blocks_nobody(daily, learned):
    def called_off(payloads):
        games = payloads["schedule"]["leagueSchedule"]["gameDates"][0]["games"]
        games.append(dict(games[0], gameId="00299990", postponedStatus="Y"))

    assert "ALP" in {s["ab"] for s in tonight.build(daily(called_off), *learned)["sheets"]}


def test_one_strange_sheet_does_not_stop_the_night(daily, learned, monkeypatch):
    monkeypatch.setattr(tonight, "usual_enough", lambda sheet: sheet["star"] != name(1, 0))
    result = tonight.build(daily(), *learned)
    assert result["sheets"]
    assert {"what": name(1, 0), "why": "far outside anything tested"} in result["skipped"]


def test_the_sanity_band_is_checked_at_both_ends():
    sheet = lambda c: {"players": [{"c": c}, {"c": c}, {"c": None}]}  # noqa: E731
    assert [tonight.usual_enough(sheet(c)) for c in (0.05, 0.1, 0.6, 0.8)] == [False, True, True, False]


def test_a_game_moved_after_midnight_costs_nobody_else_a_sheet(daily, learned):
    def move(payloads):
        game = next(
            g
            for g in payloads["schedule"]["leagueSchedule"]["gameDates"][0]["games"]
            if g["gameId"] == "00299998"
        )
        game.update(gameDateEst="2025-02-20T00:00:00Z", gameDateTimeEst="2025-02-20T19:00:00Z",
                    gameDateTimeUTC="2025-02-21T00:00:00Z")  # fmt: skip

    result = tonight.build(daily(move), *learned)
    assert {s["ab"] for s in result["sheets"]} == {"COM", "DEL"}
    assert "Town Alphas had a report but no game today" in result["warnings"]


def test_each_number_on_a_sheet_is_the_one_it_claims_to_be(daily, learned, forecast):
    logs = daily().season.logs
    grid = logs.pivot_table(index="date", columns="player", values="min", aggfunc="sum").fillna(0)
    checked = 0
    for sheet in forecast["sheets"]:
        star = grid[sheet["star_id"]]
        dates = (
            logs[logs.team_code == sheet["ab"]].date
            if "team_code" in logs
            else logs[logs.team == next(t for t in (1, 2, 3, 4) if code(t) == sheet["ab"])].date
        )
        played = grid.loc[sorted(dates.unique())]
        for man in (p for p in sheet["players"] if p["c"] is not None):
            last = played[man["id"]].tail(10)
            assert man["exact"] == round(last[last > 0].mean(), 3)  # what the grade is measured against
            without = played[man["id"]][(star.loc[played.index] == 0) & (played[man["id"]] > 0)]
            if man["s"] is not None:
                assert (man["s"], man["k"]) == (round(float(without.mean())), len(without))
                checked += 1
    assert checked > 5
    known = [p for s in forecast["sheets"] for p in s["players"] if p["c"] is not None]
    assert np.mean([p["lo"] < p["e"] for p in known]) > 0.9
    assert np.mean([p["hi"] > p["e"] for p in known]) > 0.9
