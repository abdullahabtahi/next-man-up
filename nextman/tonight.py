"""Prepare a sheet for every regular playing tonight, as if he were out."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from nextman import habits, marks
from nextman.contracts import ContractError
from nextman.features import REGULAR, WINDOW, Recent, available, letters, rows
from nextman.history import TeamSeason, positions, status_at, team_seasons
from nextman.live import Slate, waiting_for_box_score
from nextman.model import Models

GRADING = "graded only if he plays 0 minutes; a name comes through with 5+ minutes above his usual"


@dataclass(frozen=True)
class Context:
    slate: Slate
    models: Models
    position: dict[int, str]
    number: dict[int, str]
    status: dict[tuple[str, int], str]
    advice: dict[tuple[str, int], float]


def settle_chances(slate: Slate, answered: pd.DataFrame) -> dict[tuple[str, int], float]:
    """Chance each Questionable regular is settled two hours before tip."""
    cases = habits.questionable(slate.season)
    if cases.empty:
        return {}
    cases = habits.add_history(cases, answered)
    chance = habits.train(answered, slate.season.year).predict_proba(cases[habits.FEATURES].fillna(
        {"league": answered.settled.mean()}).to_numpy(float))[:, 1]  # fmt: skip
    return {(g, int(p)): round(float(c), 2) for g, p, c in zip(cases.game, cases.player, chance, strict=True)}


def context(slate: Slate, models: Models, answered: pd.DataFrame) -> Context:
    now = slate.season.rosters[slate.season.rosters.distance == 0]
    cutoff = slate.day + pd.Timedelta(minutes=30)
    return Context(
        slate,
        models,
        positions(slate.season.rosters),
        dict(zip(now.player, now.number, strict=True)),
        status_at(slate.season.reports, cutoff),
        settle_chances(slate, answered),
    )


def _names(ctx: Context, team: TeamSeason, i: int, out: np.ndarray, star: int) -> list[dict]:
    who, day = available(Recent.before(team, i), out), ctx.slate.day
    guess = ctx.models.predict(rows(team, i, out, who, letters(team, ctx.position)))
    recent, ball = Recent.before(team, i), marks.has_the_ball(team, i, out)
    listed = []
    for k, g in zip(who, guess.itertuples(), strict=True):
        man, past = int(team.players[k]), marks.past_without(team, i, star, int(k))
        listed.append(
            {
                "id": man,
                "n": ctx.slate.names[man],
                "j": ctx.number.get(man, ""),
                "pos": ctx.position.get(man, ""),
                "u": round(float(recent.usual[k])),
                "exact": round(float(recent.usual[k]), 3),
                "e": round(g.minutes),
                "lo": round(g.low),
                "hi": round(g.high),
                "c": round(g.chance, 3),
                "s": round(past[0]) if past else None,
                "k": past[1] if past else 0,
                "ball": bool(k == ball),
                "x": marks.does(ctx.slate.season.logs, man, day),
            }
        )
    listed.sort(key=lambda p: -p["c"])
    for k in marks.unknowns(team, i, out):
        man = int(team.players[k])
        listed.append({"id": man, "n": ctx.slate.names[man], "j": ctx.number.get(man, ""),
                       "pos": ctx.position.get(man, ""), "c": None, "ball": False,
                       "x": marks.does(ctx.slate.season.logs, man, day)})  # fmt: skip
    return listed


def team_sheets(ctx: Context, game: pd.Series, side: str) -> list[dict]:
    other = "away" if side == "home" else "home"
    team = next((t for t in team_seasons(ctx.slate.season) if t.team == game[side]), None)
    if team is None or len(team.games) < WINDOW:
        return []
    i, recent = len(team.games), Recent.before(team, len(team.games))
    status = np.array([ctx.status.get((game.game, int(p)), "") for p in team.players], dtype=object)
    here = np.array([ctx.slate.teams.get(int(p)) == team.team for p in team.players])
    out = (status == "Out") | ~here  # a traded man is as gone as an injured one
    fresh = here & (recent.usual >= REGULAR) & (recent.last > 0)
    made = []
    for star in np.flatnonzero(fresh):
        gone = out.copy()
        gone[star] = True
        names = _names(ctx, team, i, gone, int(star))
        if sum(p["c"] is not None for p in names) < 5:
            continue
        man = int(team.players[star])
        others = [int(p) for p in team.players[np.flatnonzero(fresh & (status == "Out"))] if int(p) != man]
        made.append(
            {
                "id": f"{game.game}-{man}",
                "game": game.game,
                "team": game[f"{side}_name"],
                "opp": game[f"{other}_name"],
                "ab": game[f"{side}_code"],
                "oab": game[f"{other}_code"],
                "home": int(side == "home"),
                "tip": game.tip_et.strftime("%-I:%M%p").lower(),
                "tip_utc": game.tip_utc.isoformat(),
                "star": ctx.slate.names[man],
                "star_id": man,
                "starpos": ctx.position.get(man, ""),
                "usual": round(float(recent.usual[star])),
                "status": str(status[star]),
                "wait": ctx.advice.get((game.game, man)),
                "also_out": [ctx.slate.names[p] for p in others],
                "players": names,
            }
        )
    return sorted(made, key=lambda s: -s["usual"])


def build(slate: Slate, models: Models, answered: pd.DataFrame, now: pd.Timestamp) -> dict:
    """All of tonight's sheets, and a reason for every game or team that gets none."""
    ctx, sheets, skipped = context(slate, models, answered), [], []
    for _, game in slate.games.iterrows():
        label = f"{game.away_code} at {game.home_code}"
        if game.postponed:
            skipped.append({"what": label, "why": "postponed"})
        elif not game.clock_known:
            skipped.append({"what": label, "why": "tip-off time not known"})
        elif now >= game.tip_utc:
            skipped.append({"what": label, "why": "started before today's sheets were ready"})
        else:
            for side in ("away", "home"):
                if waiting_for_box_score(slate, game[side]):
                    skipped.append({"what": game[f"{side}_name"], "why": "last box score not in yet"})
                else:
                    sheets.extend(team_sheets(ctx, game, side))
    if not len(slate.games):
        skipped.append({"what": "tonight", "why": "no regular-season games"})
    check(sheets)
    return {
        "day": f"{slate.day:%Y-%m-%d}",
        "known_at": "midnight ET",
        "sheets": sheets,
        "skipped": skipped,
        "warnings": list(slate.warnings),
    }


def check(sheets: list[dict]) -> None:
    """A last look at the forecast itself. A strange one stops the build."""
    for sheet in sheets:
        known = [p for p in sheet["players"] if p["c"] is not None]
        if any(p["id"] == sheet["star_id"] for p in sheet["players"]):
            raise ContractError(f"{sheet['star']} is listed as his own replacement")
        if not all(0 < p["c"] < 1 and 0 <= p["lo"] <= p["e"] <= p["hi"] <= 48 for p in known):
            raise ContractError(f"impossible forecast on the sheet for {sheet['star']}")
        if not 0.08 <= np.mean([p["c"] for p in known]) <= 0.55:
            raise ContractError(f"the sheet for {sheet['star']} is far outside anything seen before")
