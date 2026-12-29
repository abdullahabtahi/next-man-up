"""Rebuild last season's late-news nights with the live pipeline and only what was known at midnight."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from nextman import compare, frozen, habits, marks, model
from nextman.features import Recent, available, letters, rows
from nextman.history import Season, TeamSeason, load_season, midnight, positions, status_at, team_seasons

YEAR = 2026
PICKED = "chosen before the forecasts were rebuilt: one regular newly out, final news within 3 hours of tip"


def moved_on(season: Season, team: int, date: pd.Timestamp) -> set[int]:
    """Men whose latest game before this night was for another team."""
    before = season.logs[season.logs.date < date].sort_values("date").drop_duplicates("player", keep="last")
    return set(before.player[before.team != team].astype(int))


def players(
    season: Season, team: TeamSeason, i: int, out: np.ndarray, star: int, models: model.Models, facts: dict
) -> list[dict]:
    who, date = available(Recent.before(team, i), out), pd.Timestamp(team.dates[i])
    guess = models.predict(rows(team, i, out, who, letters(team, facts["position"])))
    recent, ball = Recent.before(team, i), marks.has_the_ball(team, i, out)
    known = []
    for k, g in zip(who, guess.itertuples(), strict=True):
        past, man = marks.past_without(team, i, star, int(k)), int(team.players[k])
        actual = float(team.minutes[i, k])
        known.append(
            {
                "id": man, "n": facts["name"][man], "j": facts["number"].get(man, ""),
                "pos": facts["position"].get(man, ""), "u": round(float(recent.usual[k])),
                "e": round(g.minutes), "lo": round(g.low), "hi": round(g.high), "c": round(g.chance, 3),
                "s": round(past[0]) if past else None, "k": past[1] if past else 0, "ball": bool(k == ball),
                "x": marks.does(season.logs, man, date), "a": round(actual),
                "up": bool(actual - recent.usual[k] >= 5),
            }
        )  # fmt: skip
    known.sort(key=lambda p: -p["c"])
    for k in marks.unknowns(team, i, out):
        man = int(team.players[k])
        known.append({"id": man, "n": facts["name"][man], "j": facts["number"].get(man, ""), "ball": False,
                      "pos": facts["position"].get(man, ""), "c": None, "a": round(float(team.minutes[i, k])),
                      "x": marks.does(season.logs, man, date)})  # fmt: skip
    return known


def build(folder: Path, data: Path = frozen.DATA) -> dict:
    season, wanted = load_season(folder, YEAR), json.loads((data / "replay_nights.json").read_text())
    training = pd.read_parquet(data / "training.parquet")
    models = model.train(training[training.season < YEAR])
    answered = pd.read_parquet(data / "habits.parquet")
    cases = habits.add_history(answered[answered.season == YEAR], answered)
    settle = habits.train(answered, YEAR).predict_proba(cases[habits.FEATURES].to_numpy(float))[:, 1]
    wait = {(g, int(p)): round(float(c), 2) for g, p, c in zip(cases.game, cases.player, settle, strict=True)}
    now = season.rosters[season.rosters.distance == 0]
    facts = {
        "position": positions(season.rosters),
        "number": dict(zip(now.player, now.number, strict=True)),
        "name": dict(zip(season.logs.player, season.logs.name, strict=True)),
    }
    known, teams = (
        status_at(season.reports, midnight(season.reports)),
        {t.team: t for t in team_seasons(season)},
    )
    star_id = {name: man for man, name in facts["name"].items()}
    made = []
    for night in wanted["nights"]:
        game, team_id = night["id"].split("-")
        team = teams[int(team_id)]
        i = int(np.flatnonzero(team.games == game)[0])
        man = star_id[night["star"]]
        star = int(np.flatnonzero(team.players == man)[0])
        gone = moved_on(season, team.team, pd.Timestamp(team.dates[i]))
        out = np.array([known.get((game, int(p))) == "Out" or int(p) in gone for p in team.players])
        out[star] = True
        listed = players(season, team, i, out, star, models, facts)
        ball = next((p for p in listed if p["ball"]), None)
        column = int(np.flatnonzero(team.players == ball["id"])[0]) if ball else 0
        shown = np.isin(team.players, [p["id"] for p in listed])
        off = compare.surprise(team.minutes, i, shown)
        made.append(
            {**night, "wait": wait.get((game, man)), "players": listed,
             "off": {"n": facts["name"][int(team.players[off[0]])], "x": off[1]} if off else None,
             "ballok": bool(ball and team.load[i, column] == team.load[i].max())}
        )  # fmt: skip
    return {"start": wanted["start"], "how": PICKED, "nights": made}
