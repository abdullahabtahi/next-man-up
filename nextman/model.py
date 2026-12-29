"""The forecast: chance of 5+ extra minutes, expected minutes and a likely range."""

from dataclasses import dataclass
from math import comb

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor

from nextman.features import FEATURES, RISE

COMMON = {"max_depth": 3, "learning_rate": 0.05, "min_samples_leaf": 50, "random_state": 0}
NIGHT = ["game", "team", "star"]


@dataclass(frozen=True)
class Models:
    chance: HistGradientBoostingClassifier
    minutes: HistGradientBoostingRegressor
    low: HistGradientBoostingRegressor
    high: HistGradientBoostingRegressor
    seasons: tuple[int, ...]

    def predict(self, features: np.ndarray) -> pd.DataFrame:
        low, middle, high = (m.predict(features) for m in (self.low, self.minutes, self.high))
        low, high = np.minimum(low, middle), np.maximum(high, middle)
        clip = lambda x: np.clip(x, 0, 48)  # noqa: E731
        return pd.DataFrame(
            {
                "chance": self.chance.predict_proba(features)[:, 1],
                "low": clip(low),
                "minutes": clip(middle),
                "high": clip(high),
            }
        )


def came_through(frame: pd.DataFrame) -> pd.Series:
    return frame.actual - frame.usual >= RISE


def train(frame: pd.DataFrame) -> Models:
    """Chance learns from everyone listed. Minutes learn only from men who got on the floor."""
    x, played = frame[FEATURES].to_numpy(float), frame[frame.actual > 0]
    xp, y = played[FEATURES].to_numpy(float), played.actual.to_numpy(float)
    regress = lambda **k: HistGradientBoostingRegressor(max_iter=150, **COMMON, **k).fit(xp, y)  # noqa: E731
    return Models(
        HistGradientBoostingClassifier(max_iter=120, **COMMON).fit(x, came_through(frame)),
        regress(),
        regress(loss="quantile", quantile=0.1),
        regress(loss="quantile", quantile=0.9),
        tuple(sorted(int(s) for s in frame.season.unique())),
    )


def backtest(frames: dict[int, pd.DataFrame], test: list[int]) -> pd.DataFrame:
    """Forecast each test season using only the seasons before it."""
    parts = []
    for season in test:
        past = pd.concat([f for year, f in frames.items() if year < season], ignore_index=True)
        now = frames[season].reset_index(drop=True)
        parts.append(pd.concat([now, train(past).predict(now[FEATURES].to_numpy(float))], axis=1))
    return pd.concat(parts, ignore_index=True)


def random_three(size: int, risers: int) -> float:
    """Chance that three teammates picked blindly include at least one riser."""
    return 1 - comb(size - risers, 3) / comb(size, 3)


def report(tested: pd.DataFrame) -> dict:
    """The numbers the product stands on, and the ones the gate reads."""
    tested = tested.assign(hit=came_through(tested))
    fifth = pd.qcut(tested.chance, 5, labels=False)
    table = tested.groupby(fifth).agg(said=("chance", "mean"), happened=("hit", "mean"), n=("hit", "size"))
    nights = [night for _, night in tested.groupby(NIGHT)]
    top = np.array([night.nlargest(3, "chance").hit.any() for night in nights], float)
    blind = np.array([random_three(len(night), int(night.hit.sum())) for night in nights])
    played = tested[tested.actual > 0]
    return {
        "sheets": len(nights),
        "names": len(tested),
        "fifths": [[round(a, 3), round(b, 3), int(n)] for a, b, n in table.itertuples(index=False)],
        "worst_gap": round(float((table.said - table.happened).abs().max()), 3),
        "top_three": round(float(top.mean()), 5),
        "random_three": round(float(blind.mean()), 5),
        "biggest_name": round(float(np.mean([n.nlargest(1, "chance").hit.any() for n in nights])), 5),
        "random_name": round(float(np.mean([n.hit.mean() for n in nights])), 5),
        "range_holds": round(float(played.actual.between(played.low, played.high).mean()), 3),
        "miss": round(float((played.actual - played.minutes).abs().mean()), 2),
        "miss_usual": round(float((played.actual - played.usual).abs().mean()), 2),
    }
