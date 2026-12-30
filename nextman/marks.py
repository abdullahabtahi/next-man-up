"""The marks beside a name: a promise we don't believe, has the ball, what he does."""

import numpy as np
import pandas as pd

from nextman.features import Recent, available
from nextman.history import TeamSeason

CLEAR_LEAD = 3.0  # plays ahead of the next man before anyone gets the ball
LOAD_WINDOW = 15


def past_without(team: TeamSeason, i: int, star: int, man: int) -> tuple[float, int] | None:
    """His average in games the star missed since the star joined: what most tools would show."""
    first = np.flatnonzero(team.minutes[:i, star] > 0)
    if not len(first):
        return None
    past = np.arange(first[0], i)
    on_floor, star_in = team.minutes[past, man] > 0, team.minutes[past, star] > 0
    without = past[on_floor & ~star_in]
    if not len(without) or (on_floor & star_in).sum() < 3:
        return None
    return float(team.minutes[without, man].mean()), len(without)


def has_the_ball(team: TeamSeason, i: int, out: np.ndarray) -> int | None:
    """The man left who usually shoots and creates the most, if he is clearly ahead."""
    start = max(0, i - LOAD_WINDOW)
    played = (team.minutes[start:i] > 0).sum(0)
    usual = np.where(played >= 4, team.load[start:i].sum(0) / np.maximum(played, 1), 0.0)
    minutes = np.where(played >= 4, team.minutes[start:i].sum(0) / np.maximum(played, 1), 0.0)
    left = np.flatnonzero(~out & (played >= 4) & (minutes >= 10))
    if len(left) < 5:
        return None
    order = left[np.argsort(-usual[left], kind="stable")]
    return int(order[0]) if usual[order[0]] - usual[order[1]] >= CLEAR_LEAD else None


def unknowns(team: TeamSeason, i: int, out: np.ndarray) -> list[int]:
    """Men who play real minutes but too rarely of late to forecast."""
    window = team.minutes[max(0, i - 10) : i]
    played = (window > 0).sum(0)
    when_on = window.sum(0) / np.maximum(played, 1)
    known = set(available(Recent.before(team, i), out).tolist())
    rare = np.flatnonzero(~out & (played > 0) & (played < 4) & (when_on >= 10))
    return [int(k) for k in rare if k not in known]


def does(logs: pd.DataFrame, player: int, before: pd.Timestamp) -> dict | None:
    """Last ten games for volume, season to date for three-point accuracy."""
    his = logs[(logs.player == player) & (logs.date < before) & (logs["min"] > 0)].sort_values("date")
    last, threes = his.tail(10), his.threes.sum()
    if len(last) < 3:
        return None
    return {
        "g": len(last),
        "fga": round(float(last.shots.mean()), 1),
        "tpa": round(float(last.threes.mean()), 1),
        "tp": round(float(100 * his.made3.sum() / threes)) if threes >= 50 else None,
        "ast": round(float(last.ast.mean()), 1),
        "reb": round(float(last.reb.mean()), 1),
    }
