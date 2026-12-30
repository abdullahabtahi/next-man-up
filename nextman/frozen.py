"""Everything learned from finished seasons, frozen in the repository so no upstream change can move it."""

import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from nextman import compare, habits, marks, model
from nextman.features import FEATURES, Recent, new_regulars, training_frame
from nextman.history import Season, load_season, midnight, status_at, team_seasons

DATA = Path(__file__).parents[1] / "data"
TRAIN, TEST = range(2022, 2027), [2024, 2025, 2026]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ball_calls(season: Season) -> pd.DataFrame:
    """On every night a regular was newly out: was the man we would have named really first in load?"""
    known = status_at(season.reports, midnight(season.reports))
    final = status_at(season.reports, season.reports.tip)
    calls = []
    for team in team_seasons(season):
        for i in range(15, len(team.games)):
            key = [(team.games[i], int(p)) for p in team.players]
            early = np.array([known.get(k) == "Out" for k in key])
            truly = np.array([final.get(k) == "Out" for k in key])
            for star in new_regulars(Recent.before(team, i), truly):
                out = early.copy()
                out[star] = True
                if (man := marks.has_the_ball(team, i, out)) is not None:
                    top = float(team.load[i].max())
                    played = team.minutes[i, man] > 0
                    calls.append((season.year, team.dates[i], played, float(team.load[i, man]) == top))
    return pd.DataFrame(calls, columns=["season", "date", "played", "right"])


def chased(season: Season, tested: pd.DataFrame) -> pd.DataFrame:
    """Every man whose promise we would have crossed out: past games say 5+ minutes more than the forecast."""
    found = []
    for team in team_seasons(season):
        his = tested[(tested.team == team.team) & (tested.season == season.year)]
        where = {game: i for i, game in enumerate(team.games)}
        column = {int(p): k for k, p in enumerate(team.players)}
        for row in his.itertuples():
            past = marks.past_without(team, where[row.game], column[row.star], column[row.player])
            if past and past[0] - row.minutes >= 5 and row.actual > 0:
                found.append((past[0], row.minutes, row.usual, row.actual))
    return pd.DataFrame(found, columns=["past", "forecast", "usual", "actual"])


def _season(job: tuple[Path, int]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    season = load_season(*job)
    return training_frame(season), habits.with_answers(season), ball_calls(season)


def _against(job: tuple[Path, int, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    season = load_season(job[0], job[1])
    return chased(season, job[2]), compare.rivals(season, job[2]), compare.unlisted(season, job[2])


def evidence(tested: pd.DataFrame, balls: pd.DataFrame, crossed: pd.DataFrame, years: list[int]) -> dict:
    """Every number the site quotes comes from here, measured the way the live job works."""
    new = tested.groupby(model.NIGHT).new_regular.first()
    outs = tested.merge(
        tested.drop_duplicates(model.NIGHT)
        .groupby(["game", "team"])
        .size()
        .rename("regulars_out")
        .reset_index(),
        on=["game", "team"],
    )
    recent = balls[balls.season.isin(years)]
    return {
        "measured": "as known at midnight ET, 2023-24 to 2025-26, forecast only from earlier seasons",
        "all": model.report(tested),
        "by_season": {str(y): model.report(tested[tested.season == y]) for y in years},
        "one_regular_out": model.report(outs[outs.regulars_out == 1]),
        "two_or_more_out": model.report(outs[outs.regulars_out > 1]),
        "ball": {
            "named": len(recent),
            "right": round(float(recent.right.mean()), 3),
            "he_played": int(recent.played.sum()),
            "right_when_he_played": round(float(recent.right[recent.played].mean()), 3),
        },
        "crossed_out": {
            "names_who_played": len(crossed),
            "past_games_said": round(float(crossed.past.mean()), 1),
            "we_said": round(float(crossed.forecast.mean()), 1),
            "he_played": round(float(crossed.actual.mean()), 1),
            "we_were_closer": round(
                float(
                    ((crossed.forecast - crossed.actual).abs() < (crossed.past - crossed.actual).abs()).mean()
                ),
                3,
            ),
        },
        "sheets_with_a_new_absence": int((new > 0).sum()),
    }


def freeze(folder: Path, data: Path = DATA) -> dict:
    data.mkdir(exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        parts = list(pool.map(_season, [(folder, year) for year in TRAIN]))
        frames = dict(zip(TRAIN, (p[0] for p in parts), strict=True))
        tested = model.backtest(frames, TEST)
        against = list(pool.map(_against, [(folder, y, tested) for y in TEST]))
    crossed, listed = (pd.concat([a[k] for a in against], ignore_index=True) for k in (0, 2))
    training = pd.concat(frames.values(), ignore_index=True)
    keep = [*model.NIGHT, "season", "date", "player", "actual", *FEATURES]
    training[keep].to_parquet(data / "training.parquet", index=False, compression="zstd")
    pd.concat([p[1] for p in parts], ignore_index=True).to_parquet(data / "habits.parquet", index=False)
    found = evidence(tested, pd.concat([p[2] for p in parts], ignore_index=True), crossed, TEST)
    found["three_names"] = compare.summary(tested.join(pd.concat([a[1] for a in against])), listed)
    (data / "evidence.json").write_text(json.dumps(found, indent=1) + "\n")
    return found


def load(data: Path = DATA) -> tuple[model.Models, pd.DataFrame, dict[str, str]]:
    training = pd.read_parquet(data / "training.parquet")
    answered = pd.read_parquet(data / "habits.parquet")
    hashes = {name: digest(data / name) for name in ("training.parquet", "habits.parquet")}
    return model.train(training), answered, hashes
