import numpy as np
import pandas as pd
import pytest

from nextman import model
from nextman.features import FEATURES, training_frame
from nextman.history import load_season


@pytest.fixture(scope="module")
def frames(folder):
    return {year: training_frame(load_season(folder, year)) for year in (2024, 2025)}


def test_the_forecast_is_ordered_and_possible(frames):
    guess = model.train(frames[2024]).predict(frames[2025][FEATURES].to_numpy(float))
    assert (guess.low <= guess.minutes).all()
    assert (guess.minutes <= guess.high).all()
    assert guess.chance.between(0, 1).all()
    assert guess[["low", "high"]].stack().between(0, 48).all()


def test_training_twice_gives_the_same_forecast(frames):
    x = frames[2025][FEATURES].to_numpy(float)
    pd.testing.assert_frame_equal(model.train(frames[2024]).predict(x), model.train(frames[2024]).predict(x))


def test_a_backtest_never_trains_on_the_season_it_tests(frames):
    poisoned = {**frames, 2025: frames[2025].assign(actual=0.0)}
    honest = model.backtest(frames, [2025])
    np.testing.assert_array_equal(honest.chance, model.backtest(poisoned, [2025]).chance)


def test_the_report_counts_what_it_says(frames):
    result = model.report(model.backtest(frames, [2025]))
    assert result["names"] == len(frames[2025])
    assert sum(row[2] for row in result["fifths"]) == result["names"]
    assert 0 <= result["random_three"] <= 1


def test_random_three():
    assert model.random_three(10, 0) == 0
    assert model.random_three(4, 2) == 1
    assert model.random_three(5, 1) == pytest.approx(0.6)


def test_minutes_learn_only_from_men_who_played(frames):
    absent = frames[2024].assign(actual=0.0, usual=20.0)
    both = pd.concat([frames[2024], absent], ignore_index=True)
    x = frames[2025][FEATURES].to_numpy(float)
    np.testing.assert_array_equal(
        model.train(both).predict(x).minutes, model.train(frames[2024]).predict(x).minutes
    )


def test_about_one_in_ten_falls_below_the_range_and_one_in_ten_above(frames):
    guess, now = model.train(frames[2024]).predict(frames[2025][FEATURES].to_numpy(float)), frames[2025]
    played = (now.actual > 0).to_numpy()
    assert 0.03 < (now.actual.to_numpy() < guess.low)[played].mean() < 0.22
    assert 0.03 < (now.actual.to_numpy() > guess.high)[played].mean() < 0.22
