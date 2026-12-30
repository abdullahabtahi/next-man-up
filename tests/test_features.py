from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from nextman.features import FEATURES, Recent, alike, available, new_regulars, rows, training_frame
from nextman.history import load_season, midnight, team_seasons

REAL = Path(__file__).parents[1] / ".cache"


def one(season):
    return next(team_seasons(season))


def test_nothing_from_tonight_or_later_changes_a_feature(season):
    team, i = one(season), 20
    out = np.zeros(len(team.players), bool)
    out[0] = True
    who, group = available(Recent.before(team, i), out), np.ones((len(team.players),) * 2, bool)
    scrambled = team.minutes.copy()
    scrambled[i:] = np.random.default_rng(1).integers(0, 48, scrambled[i:].shape)
    before = rows(team, i, out, who, group)
    after = rows(replace(team, minutes=scrambled), i, out, who, group)
    np.testing.assert_array_equal(before, after)


def test_news_after_midnight_changes_only_who_the_star_is(season):
    """Men ruled out after midnight must still be listed as available, because live we would not know."""
    evening = season.reports["at"] > midnight(season.reports)
    changed = season.reports.copy()
    changed.loc[evening & (changed.player % 100 == 9), "status"] = "Out"
    a = training_frame(season)
    b = training_frame(replace(season, reports=changed))
    both = a.merge(b, on=["game", "team", "star", "player"], suffixes=("", "_b"))
    assert len(both) == len(a)
    np.testing.assert_array_equal(both[FEATURES], both[[f"{c}_b" for c in FEATURES]])


def test_a_regular_long_gone_is_not_news(season):
    team, i = one(season), 20
    minutes = team.minutes.copy()
    minutes[i - 1, 0] = 0
    out = np.zeros(len(team.players), bool)
    out[0] = True
    assert 0 in new_regulars(Recent.before(replace(team, minutes=np.maximum(minutes, 1)), i), out)
    assert 0 not in new_regulars(Recent.before(replace(team, minutes=minutes), i), out)


def test_the_missing_man_is_never_his_own_replacement(season):
    frame = training_frame(season)
    assert len(frame) > 100
    assert (frame.star != frame.player).all()
    assert (frame.new_regular >= 25).all()


@pytest.mark.skipif(not (REAL / "injury_report_2026.parquet").exists(), reason="real data not downloaded")
def test_real_season_has_the_shape_the_evidence_used():
    frame = training_frame(load_season(REAL, 2026))
    assert 6500 < len(frame) < 8500
    assert frame.groupby(["game", "team", "star"]).ngroups > 700
    assert pd.notna(frame[FEATURES]).all().all()


def test_eligibility_and_role_features_are_what_they_say(season):
    team, i = one(season), 20
    minutes = np.zeros_like(team.minutes[:, :6])
    minutes[:i] = [30, 28, 20, 12, 8, 30]
    minutes[i - 1, 5] = 0  # a regular who already missed the last game
    small = replace(team, minutes=minutes, players=np.arange(6))
    group = alike(small, dict(enumerate("GFGFGC")))
    out = np.array([True, False, False, False, False, True])
    recent = Recent.before(small, i)
    assert list(available(recent, out)) == [1, 2, 3]  # eight minutes a game is too few
    made = pd.DataFrame(rows(small, i, out, np.array([1, 2]), group), columns=FEATURES)
    assert list(made.missing_regular) == [60, 60]
    assert list(made.missing_same_position) == [0, 30]  # only man 2 shares a position with man 0
    assert list(made.missing_all) == [60, 60]
    assert list(made.new_regular) == list(made.new_all) == [30, 30]  # the long-gone man is not news
    assert list(made.without_avg) == list(made.usual)  # never seen without both, so nothing is claimed


def test_one_past_game_without_him_is_not_enough_to_claim_anything(season):
    team, i = one(season), 20
    minutes = np.zeros_like(team.minutes[:, :3])
    minutes[:i] = [30, 20, 20]
    minutes[5] = [0, 40, 40]
    small, who = replace(team, minutes=minutes, players=np.arange(3)), np.array([1])
    out = np.array([True, False, False])
    one_game = pd.DataFrame(rows(small, i, out, who, np.ones((3, 3), bool)), columns=FEATURES)
    assert (one_game.without_n[0], one_game.without_avg[0]) == (1, one_game.usual[0])
    minutes[6] = [0, 36, 40]
    two_games = pd.DataFrame(rows(small, i, out, who, np.ones((3, 3), bool)), columns=FEATURES)
    assert (two_games.without_n[0], two_games.without_avg[0]) == (2, 38)


def test_a_forward_center_shares_a_position_with_a_center_and_a_forward():
    team = SimpleNamespace(players=np.array([1, 2, 3, 4, 5]))
    same = alike(team, {1: "C", 2: "F-C", 3: "F", 4: "G", 5: ""})
    assert same[0].tolist() == [True, True, False, False, False]
    assert same[1].tolist() == [True, True, True, False, False]
    assert not same[4].any()  # an unknown position matches nobody
