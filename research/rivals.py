"""How much of the model's lead would a simpler method keep?

Every method names three men for each of the same absences, and learns only from earlier seasons. This reads
the frozen table in data/, so it needs no download.

uv run python -m research.rivals > research/results/rivals.txt
"""

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from nextman import frozen
from nextman.compare import caught
from nextman.features import FEATURES
from nextman.model import NIGHT, backtest, came_through

SEASONS = [2024, 2025, 2026]
SIMPLE = ["usual", "played_last", "trend", "same_position"]
NAMES = {
    "chance": "Our model",
    "logistic": "Logistic regression, same 12 inputs",
    "simple": "Logistic regression, 4 inputs",
    "active": "Least used, among men who played last game",
    "least": "Least used",
}


def simple_inputs(rows: pd.DataFrame) -> pd.DataFrame:
    """What a coach could write on a napkin."""
    return rows.assign(
        played_last=(rows.last1 > 0).astype(float),
        trend=rows.last3 / rows.usual,
        same_position=(rows.missing_same_position > 0).astype(float),
    )


def learned(rows: pd.DataFrame, columns: list[str]) -> pd.Series:
    parts = []
    for year in SEASONS:
        past, now = rows[rows.season < year], rows[rows.season == year]
        model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000))
        model.fit(past[columns], came_through(past))
        parts.append(pd.Series(model.predict_proba(now[columns])[:, 1], index=now.index))
    return pd.concat(parts)


def lead(gap: pd.Series, dates: pd.Series) -> str:
    """Our lead in points, with a 95% range that draws whole days."""
    days, rng = gap.groupby(dates).agg(["sum", "size"]).to_numpy(), np.random.default_rng(1)
    draws = [days[rng.integers(0, len(days), len(days))].sum(0) for _ in range(2000)]
    low, high = np.percentile([100 * total / n for total, n in draws], [2.5, 97.5])
    return f"{100 * gap.mean():+.1f} [{low:+.1f}, {high:+.1f}]"


def main() -> None:
    table = simple_inputs(pd.read_parquet(frozen.DATA / "training.parquet"))
    ours = backtest({year: rows for year, rows in table.groupby("season")}, SEASONS)
    rows = ours.assign(hit=came_through(ours), least=-ours.usual, active=-ours.usual - 99 * (ours.last1 == 0))
    everything = pd.concat([table[table.season < SEASONS[0]], rows], ignore_index=True)
    rows = everything.assign(logistic=learned(everything, FEATURES), simple=learned(everything, SIMPLE))
    rows, rng = rows[rows.season.isin(SEASONS)], np.random.default_rng(0)
    nights = pd.DataFrame(
        {"date": n.date.iloc[0], **{way: caught(n[way].to_numpy(), n.hit.to_numpy(), rng) for way in NAMES}}
        for _, n in rows.groupby(NIGHT)
    )
    print(f"At least one of three names came through, over {len(nights)} absences, 2023-24 to 2025-26\n")
    for way, name in NAMES.items():
        behind = "" if way == "chance" else f"   our lead {lead(nights.chance - nights[way], nights.date)}"
        print(f"{name:44s}{nights[way].mean():.1%}{behind}")


if __name__ == "__main__":
    main()
