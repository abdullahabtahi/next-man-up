"""When does a team settle a Questionable regular? Evidence: feasibility/lineupshock/settle_asof.py."""

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from nextman.history import Season, midnight, status_at

FEATURES = ["league", "tip_hour", "home", "b2b", "usual", "team_habit"]
SETTLED = {"Out", "Available"}
PULL = 15  # imaginary league-average cases added to every team


def usual_minutes(logs: pd.DataFrame) -> pd.DataFrame:
    played = logs[logs["min"] > 0].sort_values(["player", "date"])
    usual = played.groupby("player")["min"].transform(lambda m: m.rolling(10, min_periods=3).mean())
    return pd.DataFrame({"player": played.player, "seen": played.date, "usual": usual}).sort_values("seen")


def questionable(season: Season) -> pd.DataFrame:
    """Regulars (20+ minutes) listed Questionable at midnight ET, with what is known before the game."""
    known = status_at(season.reports, midnight(season.reports))
    keys = [key for key, status in known.items() if status == "Questionable"]
    cases = pd.DataFrame(keys, columns=["game", "player"]).astype({"player": int})
    team = season.reports.drop_duplicates(["game", "player"], keep="last")[["game", "player", "team", "tip"]]
    cases = cases.merge(team, on=["game", "player"]).merge(season.schedule, on=["game", "team"])
    cases = pd.merge_asof(
        cases.sort_values("date"),
        usual_minutes(season.logs),
        left_on="date",
        right_on="seen",
        by="player",
        allow_exact_matches=False,
    )
    recent = (cases.date - cases.seen).dt.days <= 30
    cases = cases[(cases.usual >= 20) & recent].copy()
    cases["tip_hour"], cases["season"] = cases.tip.dt.hour, season.year
    return cases


def with_answers(season: Season) -> pd.DataFrame:
    """Settled means: Out or Available two hours before tip, and unchanged at the last report."""
    cases, reports = questionable(season), season.reports
    early = status_at(reports, reports.tip - pd.Timedelta(hours=2))
    final = status_at(reports, reports.tip)
    pairs = list(zip(cases.game, cases.player, strict=True))
    settled = [early.get(p) in SETTLED and early.get(p) == final.get(p) for p in pairs]
    gap = reports.tip - reports["at"]
    late = reports[(gap >= pd.Timedelta(hours=2)) & (gap <= pd.Timedelta(hours=5))]
    covered = set(zip(late.game, late.player, strict=True))
    return cases.assign(settled=np.array(settled, float))[[p in covered for p in pairs]]


def add_history(cases: pd.DataFrame, answered: pd.DataFrame) -> pd.DataFrame:
    """League rate so far and the team's distance from it. Earlier days only; last season counts half."""
    day, season, team = (answered[c].to_numpy() for c in ("date", "season", "team"))
    settled, made = answered.settled.to_numpy(), []
    for date, year, his in zip(cases.date.to_numpy(), cases.season, cases.team, strict=True):
        weight = np.where(season == year, 1.0, np.where(season == year - 1, 0.5, 0.0)) * (day < date)
        if weight.sum() <= 50:
            made.append((np.nan, 0.0))
            continue
        league = (weight * settled).sum() / weight.sum()
        own = weight * (team == his)
        made.append((league, (own * (settled - league)).sum() / (own.sum() + PULL)))
    return cases.assign(**dict(zip(("league", "team_habit"), np.array(made).reshape(-1, 2).T, strict=True)))


def train(answered: pd.DataFrame, before: int) -> object:
    past = add_history(answered, answered)
    past = past[(past.season < before) & past.league.notna()]
    model = make_pipeline(StandardScaler(), LogisticRegression())
    return model.fit(past[FEATURES].to_numpy(float), past.settled)
