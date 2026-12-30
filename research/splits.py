"""Do past games without the star tell you who picks up his minutes?

A "with or without" split promises a man the gap between his minutes in games the star missed and in games
the star played. We compare that promise with what he then got.

A case: exactly one regular (25+ minutes) is newly out, and a listed teammate plays. Only earlier games count.
The rule, set before the first run: splits must miss by more than his plain last-10 average, by squared error,
even when 5 or more games stand behind them.

uv run python -m research.splits > research/results/splits.txt
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from nextman.features import RISE, WINDOW, Recent, available, new_regulars
from nextman.history import load_season, status_at, team_seasons

CACHE = Path(__file__).parents[1] / ".cache"
SEASONS = [2024, 2025, 2026, 2027]  # 2027 is the season under way
UNTIL = pd.Timestamp("2026-12-26")  # the last day in the published count, so it can be repeated exactly
COLUMNS = ["season", "absence", "games", "promised", "got", "split", "usual", "minutes"]
WITH_STAR = 3  # games together needed before a gap means anything


def cases(year: int) -> pd.DataFrame:
    season = load_season(CACHE, year)
    known = status_at(season.reports, season.reports.tip - pd.Timedelta(minutes=30))
    found = []
    for team in team_seasons(season):
        for i in range(WINDOW, len(team.games)):
            if team.dates[i] > UNTIL:
                break
            recent = Recent.before(team, i)
            out = np.array([known.get((team.games[i], int(p))) == "Out" for p in team.players])
            missing = np.flatnonzero(out & (recent.usual >= 25))
            fresh = new_regulars(recent, out)
            playing = [k for k in available(recent, out) if team.minutes[i, k] > 0]
            if len(missing) != 1 or len(fresh) != 1 or len(playing) < 5:
                continue
            star = team.minutes[:i, fresh[0]] > 0
            since = np.arange(i) >= star.argmax()  # ignore games before he joined the rotation
            for k in playing:
                his = team.minutes[:i, k]
                together, apart = star & (his > 0), ~star & since & (his > 0)
                if together.sum() >= WITH_STAR and apart.any():
                    beside, without = his[together].mean(), his[apart].mean()
                    absence = f"{team.games[i]}-{team.team}"
                    got = team.minutes[i, k]
                    promise, delivered = without - beside, got - beside
                    found.append(
                        (year, absence, apart.sum(), promise, delivered, without, recent.usual[k], got)
                    )
    return pd.DataFrame(found, columns=COLUMNS)


def interval(rows: pd.DataFrame) -> tuple[float, float]:
    """95% range for what men got, drawing whole absences because teammates share a night."""
    rng = np.random.default_rng(0)
    nights = rows.groupby("absence").got.agg(["sum", "size"]).to_numpy()
    draws = [nights[rng.integers(0, len(nights), len(nights))].sum(0) for _ in range(1000)]
    low, high = np.percentile([total / men for total, men in draws], [2.5, 97.5])
    return float(low), float(high)


def main() -> None:
    with ProcessPoolExecutor(4) as pool:
        rows = pd.concat(pool.map(cases, SEASONS), ignore_index=True)
    promised = rows[rows.promised >= RISE]
    print(f"Cases with a split to read: {len(rows)}. Data to {UNTIL.date()}.\n")
    print("When past games promise 5+ extra minutes:")
    for name, some in (("any history", promised), ("5+ games behind it", promised[promised.games >= 5])):
        low, high = interval(some)
        reached = (some.got >= some.promised).mean()
        print(
            f"  {name}: {len(some)} cases, promised {some.promised.mean():+.1f}, "
            f"got {some.got.mean():+.1f} [{low:+.1f}, {high:+.1f}], reached the promise {reached:.0%}"
        )
    print(f"  resting on only one or two past games: {(promised.games <= 2).mean():.0%}")
    for year, some in promised.groupby("season"):
        print(f"  {year - 1}-{year % 100}: promised {some.promised.mean():+.1f}, got {some.got.mean():+.1f}")
    deep = rows[rows.games >= 5]
    worse = ((deep.minutes - deep.split) ** 2).sum() / ((deep.minutes - deep.usual) ** 2).sum() - 1
    print(
        f"\nWith 5+ games behind it, a split's squared error is still {worse:.0%} above his last-10 average."
    )


if __name__ == "__main__":
    main()
