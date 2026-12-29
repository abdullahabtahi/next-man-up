from dataclasses import replace

import numpy as np
import pandas as pd

from nextman import habits, marks
from nextman.history import load_season, team_seasons


def team_with(season, minutes, load=None):
    team = next(team_seasons(season))
    minutes = np.array(minutes, float)
    men = minutes.shape[1]
    return replace(team, minutes=minutes, load=minutes if load is None else np.array(load, float),
                   players=np.arange(men))  # fmt: skip


def test_past_without_counts_only_games_since_the_star_joined(season):
    team = team_with(season, [[0, 40], [30, 20], [30, 20], [30, 20], [0, 28], [0, 30]])
    assert marks.past_without(team, 6, star=0, man=1) == (29.0, 2)
    assert marks.past_without(team, 4, star=0, man=1) is None


def test_past_without_needs_three_games_together(season):
    team = team_with(season, [[30, 20], [30, 20], [0, 28], [0, 30]])
    assert marks.past_without(team, 4, star=0, man=1) is None


def test_the_ball_needs_a_clear_lead_and_skips_the_missing(season):
    load = np.tile([30, 24, 22, 8, 7, 6], (15, 1))
    team, everyone = team_with(season, np.full((15, 6), 30.0), load), np.zeros(6, bool)
    assert marks.has_the_ball(team, 15, everyone) == 0
    assert marks.has_the_ball(team, 15, np.arange(6) == 0) is None  # 24 against 22 is not a clear lead


def test_rarely_used_men_are_named_not_forecast(season):
    minutes = np.full((12, 7), 25.0)
    minutes[:, 6] = 0
    minutes[-2:, 6] = 22
    team = team_with(season, minutes)
    assert marks.unknowns(team, 12, np.zeros(7, bool)) == [6]


def test_what_he_does_stops_before_tonight(season):
    man, day = 101, season.logs.date.sort_values().iloc[len(season.logs) // 2]
    changed = season.logs.assign(shots=lambda d: d.shots.where(d.date < day, 99))
    assert marks.does(season.logs, man, day) == marks.does(changed, man, day)
    assert marks.does(season.logs, man, season.logs.date.min()) is None


def test_team_habits_read_earlier_days_only(folder):
    seen = pd.concat([habits.with_answers(load_season(folder, y)) for y in (2024, 2025)], ignore_index=True)
    day = seen.date[seen.season == 2025].median()
    flipped = seen.assign(settled=seen.settled.where(seen.date < day, 1 - seen.settled))
    before = seen[seen.date <= day]
    a, b = (habits.add_history(before, answered) for answered in (seen, flipped))
    pd.testing.assert_series_equal(a.team_habit, b.team_habit)
    assert a.league.notna().any()
