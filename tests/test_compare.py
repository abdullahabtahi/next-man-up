import numpy as np
import pandas as pd
import pytest

from nextman import compare
from nextman.features import training_frame
from nextman.history import team_seasons


@pytest.fixture(scope="module")
def tested(season):
    return training_frame(season).assign(chance=0.5)


def test_what_past_games_promise_is_his_average_without_the_star_minus_his_usual(season, tested):
    promised = compare.rivals(season, tested)
    assert list(promised.index) == sorted(tested.index) or set(promised.index) == set(tested.index)
    row = next(r for r in tested.itertuples() if promised.over_usual[r.Index] != 0)
    logs = season.logs[(season.logs.team == row.team) & (season.logs.date < row.date)]
    grid = logs.pivot_table(index="date", columns="player", values="min", aggfunc="sum").fillna(0)
    without = grid[row.player][(grid[row.star] == 0) & (grid[row.player] > 0)]
    together = grid[row.player][(grid[row.star] > 0) & (grid[row.player] > 0)]
    assert promised.over_usual[row.Index] == pytest.approx(without.mean() - row.usual)
    assert promised.over_with_star[row.Index] == pytest.approx(without.mean() - together.mean())


def test_a_riser_who_is_not_on_the_list_is_noticed(season, tested):
    whole = compare.unlisted(season, tested)
    game, team = whole.game[0], whole.team[0]
    side = next(t for t in team_seasons(season) if t.team == team)
    i = list(side.games).index(game)
    gain = compare.jumps(side.minutes, i)
    top = side.players[gain.argmax()]
    without_him = tested[(tested.player != top)]
    assert not compare.unlisted(season, without_him).biggest_listed[0]


def test_each_method_is_judged_on_its_own_three_names():
    men = [
        (0.9, 0, 30, 9),
        (0.8, 0, 29, 0),
        (0.7, 0, 28, 0),
        (0.1, 9, 27, 0),
        (0.1, 8, 26, 0),
        (0.1, 7, 25, 0),
    ]
    sheet = pd.DataFrame(
        [{"game": "g", "team": 1, "star": 9, "date": "d", "chance": c, "over_usual": p, "over_with_star": p,
          "usual": float(u), "last1": u, "actual": u + gain} for c, p, u, gain in men])  # fmt: skip
    caught = compare.picks(sheet).iloc[0]
    assert (caught.ours, caught.past_games, caught.least_used) == (1, 0, 0)
    assert compare.edge(compare.picks(sheet), "past_games") == [1.0, 1.0, 1.0]


def test_the_fair_rival_skips_men_who_sat_out_last_time():
    men = [(8, 0, 0), (9, 0, 0), (10, 0, 0), (20, 20, 9), (21, 21, 0), (22, 22, 0)]  # usual, last game, gain
    sheet = pd.DataFrame(
        [{"game": "g", "team": 1, "star": 9, "date": "d", "chance": 0.5, "over_usual": 0, "over_with_star": 0,
          "usual": float(u), "last1": float(last), "actual": u + gain} for u, last, gain in men])  # fmt: skip
    caught = compare.picks(sheet).iloc[0]
    assert (caught.least_used, caught.least_used_active) == (0, 1)


def test_ties_are_settled_by_the_average_of_many_draws_not_one_lucky_draw():
    hit = np.array([True, False, False, False])
    chance = compare.caught(np.zeros(4), hit, np.random.default_rng(3))
    assert chance == pytest.approx(0.75, abs=0.1)
    assert 0 < chance < 1
    assert compare.caught(np.array([9.0, 0, 0, 0]), hit, np.random.default_rng(3)) == 1


def test_a_man_back_from_injury_is_returning_not_jumping():
    minutes = np.array([[20.0, 30.0, 0.0]] * 10 + [[27.0, 30.0, 33.0]])
    nobody = np.zeros(3, bool)
    assert compare.surprise(minutes, 10, nobody) == (0, 7)  # man 2 played 33, but had no recent game
    assert compare.surprise(minutes, 10, np.array([True, False, False])) is None
