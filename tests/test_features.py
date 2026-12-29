from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from nextman.features import FEATURES, Recent, available, new_regulars, rows, training_frame
from nextman.history import load_season, midnight, team_seasons

REAL = Path(__file__).parents[1] / "feasibility" / "dl"


def one(season):
    return next(team_seasons(season))


def test_nothing_from_tonight_or_later_changes_a_feature(season):
    team, i = one(season), 20
    out = np.zeros(len(team.players), bool)
    out[0] = True
    who, group = available(Recent.before(team, i), out), np.array(["G"] * len(team.players))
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
