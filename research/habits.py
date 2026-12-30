"""Do teams settle a Questionable regular at a predictable time?

Settled means Out or Available two hours before tip, and unchanged at the last report. Every season is
predicted from earlier dates only. The rules were set before running:
  1. knowing the team cuts squared error by 5% or more, with the interval above zero
  2. the fifth we call likeliest to settle does so 25+ points more often than the least likely fifth
  3. a team's first half of a season ranks like its second half: correlation of 0.4 or more
  4. with team names shuffled, the gain disappears

uv run python -m research.habits > research/results/habits.txt
"""

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from nextman import frozen
from nextman.habits import FEATURES, add_history

SEASONS = [2024, 2025, 2026]
WITHOUT_TEAM = [f for f in FEATURES if f != "team_habit"]


def forecasts(cases: pd.DataFrame) -> pd.DataFrame:
    """Each season forecast twice, with and without knowing the team."""
    known = add_history(cases, cases)
    known = known[known.league.notna()]
    made = []
    for year in SEASONS:
        past, now = known[known.season < year], known[known.season == year].copy()
        for name, columns in (("base", WITHOUT_TEAM), ("team_aware", FEATURES)):
            model = make_pipeline(StandardScaler(), LogisticRegression())
            model.fit(past[columns].to_numpy(float), past.settled)
            now[name] = model.predict_proba(now[columns].to_numpy(float))[:, 1]
        made.append(now)
    return pd.concat(made, ignore_index=True)


def error_cut(rows: pd.DataFrame) -> tuple[float, float, float]:
    """Share of squared error removed by knowing the team, with a 95% range over months."""
    errors = pd.DataFrame(
        {
            "team": (rows.team_aware - rows.settled) ** 2,
            "base": (rows.base - rows.settled) ** 2,
            "month": rows.date.dt.to_period("M"),
        }
    )
    months = errors.groupby("month")[["team", "base"]].sum().to_numpy()
    rng = np.random.default_rng(0)
    draws = [months[rng.integers(0, len(months), len(months))].sum(0) for _ in range(1000)]
    low, high = np.percentile([1 - team / base for team, base in draws], [2.5, 97.5])
    return 1 - errors.team.sum() / errors.base.sum(), float(low), float(high)


def halves(rows: pd.DataFrame) -> float:
    """Rank correlation between a team's two halves of a season, averaged over seasons."""
    found = []
    for _, season in rows.groupby("season"):
        above = season.settled - season.settled.groupby(season.date.dt.to_period("M")).transform("mean")
        first = season.date <= season.date.quantile(0.5)
        sides = [above[side].groupby(season.team[side]).agg(["mean", "size"]) for side in (first, ~first)]
        both = sides[0].join(sides[1], suffixes=("_a", "_b")).query("size_a >= 5 and size_b >= 5")
        found.append(both.mean_a.corr(both.mean_b, method="spearman"))
    return float(np.mean(found))


def main() -> None:
    _, answered, _ = frozen.load()
    rows = forecasts(answered)
    cut, low, high = error_cut(rows)
    fifths = rows.groupby(pd.qcut(rows.team_aware, 5, labels=False)).settled.mean()
    shuffled = answered.assign(
        team=answered.groupby(answered.date.dt.to_period("M")).team.transform(
            lambda t: np.random.default_rng(0).permutation(t.to_numpy())
        )
    )
    print(f"Cases tested: {len(rows)}, 2023-24 to 2025-26")
    print(f"1. Error cut by knowing the team: {cut:.0%} [{low:.0%}, {high:.0%}]")
    steps = ", ".join(f"{x:.0%}" for x in fifths)
    print(f"2. Settled two hours before tip, least to most likely fifth: {steps}")
    print(f"3. First half of a season against the second, rank correlation: {halves(rows):.2f}")
    print(f"4. The same test with team names shuffled: {error_cut(forecasts(shuffled))[0]:.1%}")
    for name, some in (("under 8%", rows[rows.team_aware < 0.08]), ("over 30%", rows[rows.team_aware > 0.3])):
        print(f"Forecast {name}: settled {some.settled.mean():.0%} of {len(some)}")


if __name__ == "__main__":
    main()
