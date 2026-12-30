"""Hold our three names against the ways a coach could pick three without us, on the same absences."""

import numpy as np
import pandas as pd

from nextman import marks
from nextman.features import RISE, WINDOW
from nextman.history import Season, team_seasons
from nextman.model import NIGHT, came_through

DRAWS = 200


def rivals(season: Season, tested: pd.DataFrame) -> pd.DataFrame:
    """One row per listed name: what past games without the star promise him, on two yardsticks."""
    found = []
    for team in team_seasons(season):
        his = tested[(tested.team == team.team) & (tested.season == season.year)]
        where = {game: i for i, game in enumerate(team.games)}
        column = {int(p): k for k, p in enumerate(team.players)}
        for row in his.itertuples():
            i, star, man = where[row.game], column[row.star], column[row.player]
            past = marks.past_without(team, i, star, man)
            both = (team.minutes[:i, star] > 0) & (team.minutes[:i, man] > 0)
            found.append(
                (
                    row.Index,
                    past[0] - row.usual if past else 0.0,
                    past[0] - team.minutes[:i, man][both].mean() if past else 0.0,
                )
            )
    return pd.DataFrame(found, columns=["row", "over_usual", "over_with_star"]).set_index("row")


def jumps(minutes: np.ndarray, i: int) -> np.ndarray:
    """Minutes above usual in game i. A man with no recent game is returning, not jumping: he never counts."""
    window = minutes[max(0, i - WINDOW) : i]
    played = (window > 0).sum(0)
    usual = window.sum(0) / np.maximum(played, 1)
    return np.where((minutes[i] > 0) & (played > 0), minutes[i] - usual, -99.0)


def surprise(minutes: np.ndarray, i: int, listed: np.ndarray) -> tuple[int, int] | None:
    """The man whose minutes jumped the most in game i, and by how much, if we never listed him."""
    gain = jumps(minutes, i)
    top = int(gain.argmax())
    return None if listed[top] or gain[top] < RISE else (top, round(float(gain[top])))


def unlisted(season: Season, tested: pd.DataFrame) -> pd.DataFrame:
    """One row per absence: was the man whose minutes rose the most on our list?"""
    found = []
    mine = tested[tested.season == season.year]
    for team in team_seasons(season):
        where = {game: i for i, game in enumerate(team.games)}
        for key, sheet in mine[mine.team == team.team].groupby(NIGHT):
            i = where[key[0]]
            gain = jumps(team.minutes, i)
            listed = np.isin(team.players, sheet.player)
            found.append((*key, bool(listed[gain.argmax()]), bool((gain[~listed] >= RISE).any())))
    return pd.DataFrame(found, columns=[*NIGHT, "biggest_listed", "missed_one"])


def caught(score: np.ndarray, hit: np.ndarray, rng: np.random.Generator) -> float:
    """Chance that the three highest scores include a riser. Ties are broken at random, many times over."""
    if len(np.unique(score)) == len(score):
        return float(hit[np.argsort(-score)[:3]].any())
    luck = rng.random((DRAWS, len(score)))
    order = np.lexsort((luck, np.broadcast_to(-score, luck.shape)), axis=1)[:, :3]
    return float(hit[order].any(1).mean())


def picks(tested: pd.DataFrame) -> pd.DataFrame:
    """For each absence, how likely each method's three names were to include one who came through."""
    rng = np.random.default_rng(0)
    sat_out = tested.last1 == 0  # a fair rival skips men who did not play last time
    table = tested.assign(hit=came_through(tested), least=-tested.usual, active=-tested.usual - 99 * sat_out)
    ways = {"ours": "chance", "past_games": "over_usual", "past_games_with_star": "over_with_star",
            "least_used": "least", "least_used_active": "active"}  # fmt: skip
    rows = []
    for _, sheet in table.groupby(NIGHT):
        hit = sheet.hit.to_numpy()
        found = {way: caught(sheet[column].to_numpy(float), hit, rng) for way, column in ways.items()}
        rows.append(
            {"game": sheet.game.iloc[0], "team": sheet.team.iloc[0], "date": sheet.date.iloc[0], **found}
        )
    return pd.DataFrame(rows)


def edge(table: pd.DataFrame, other: str, draws: int = 2000) -> list[float]:
    """Our lead over another method, with a 95% interval that resamples whole days."""
    gap = (table.ours - table[other]).groupby(table.date).agg(["sum", "size"])
    days, rng = gap.to_numpy(), np.random.default_rng(1)
    again = [days[rng.integers(0, len(days), len(days))].sum(0) for _ in range(draws)]
    low, high = np.percentile([s / n for s, n in again], [2.5, 97.5])
    return [round(float(v), 3) for v in (gap["sum"].sum() / gap["size"].sum(), low, high)]


def summary(tested: pd.DataFrame, listed: pd.DataFrame) -> dict:
    table = picks(tested)
    best = max(
        ("past_games", "past_games_with_star"), key=lambda way: table[way].mean()
    )  # its fairer version
    alone = table[table.groupby(["game", "team"]).ours.transform("size") == 1]  # one regular newly out
    return {
        "ours": round(float(table.ours.mean()), 5),
        "past_games": round(float(table[best].mean()), 5),
        "least_used": round(float(table.least_used.mean()), 5),
        "least_used_active": round(float(table.least_used_active.mean()), 5),
        "lead_over_past_games": edge(table, best),
        "lead_over_least_used": edge(table, "least_used"),
        "lead_over_least_used_active": edge(table, "least_used_active"),
        "one_regular_out": {
            **{
                way: round(float(alone[name].mean()), 5)
                for way, name in (
                    ("ours", "ours"),
                    ("past_games", best),
                    ("least_used", "least_used"),
                    ("least_used_active", "least_used_active"),
                )
            },
            "lead_over_least_used": edge(alone, "least_used"),
            "lead_over_least_used_active": edge(alone, "least_used_active"),
        },
        "biggest_riser_was_listed": round(float(listed.biggest_listed.mean()), 5),
        "someone_unlisted_came_through": round(float(listed.missed_one.mean()), 5),
    }
