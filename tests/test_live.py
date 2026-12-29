import pytest

from nextman import live
from nextman.contracts import ContractError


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
