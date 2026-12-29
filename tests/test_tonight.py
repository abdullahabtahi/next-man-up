import json

import pandas as pd
import pytest

from nextman import ledger, tonight
from nextman.contracts import ContractError
from tests.conftest import DAY, name

MORNING = pd.Timestamp(f"{DAY}T14:00:00Z")


@pytest.fixture
def forecast(daily, learned):
    return tonight.build(daily(), *learned, MORNING)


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

    sheets = [s for s in tonight.build(daily(trade), *learned, MORNING)["sheets"] if s["ab"] == "ALP"]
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

    result = tonight.build(daily(postpone), *learned, MORNING)
    assert result["sheets"] == []
    assert [s["why"] for s in result["skipped"]] == ["postponed", "tip-off time not known"]


def test_no_sheet_once_the_game_has_started(daily, learned):
    between = pd.Timestamp("2025-01-09T01:00:00Z")
    result = tonight.build(daily(), *learned, between)
    assert {s["game"] for s in result["sheets"]} == {"00299999"}
    assert result["skipped"][0]["why"] == "started before today's sheets were ready"


def test_the_forecast_can_be_sealed_as_it_is(forecast, tmp_path):
    entry = ledger.seal(tmp_path, forecast, {"sealed_at": MORNING.isoformat()})
    assert json.loads(json.dumps(entry)) == entry


def test_a_strange_forecast_stops_the_build(forecast):
    forecast["sheets"][0]["players"][0]["c"] = 1.0
    with pytest.raises(ContractError, match="impossible"):
        tonight.check(forecast["sheets"])
