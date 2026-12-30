"""How much of the injury news is out by midnight Eastern, when the daily job stops reading?

A regular averages 25+ minutes over his team's last 10 games and played the last one. Missing means Out on
the final report before tip-off.

uv run python -m research.midnight > research/results/midnight.txt
"""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from nextman.features import REGULAR, WINDOW, Recent
from nextman.history import load_season, midnight, status_at, team_seasons

CACHE = Path(__file__).parents[1] / ".cache"
SEASONS = [2024, 2025, 2026]


def count(year: int) -> Counter:
    season, seen = load_season(CACHE, year), Counter()
    known = status_at(season.reports, midnight(season.reports))
    final = status_at(season.reports, season.reports.tip)
    for team in team_seasons(season):
        for i in range(WINDOW, len(team.games)):
            recent = Recent.before(team, i)
            for k in ((recent.usual >= REGULAR) & (recent.last > 0)).nonzero()[0]:
                key = (team.games[i], int(team.players[k]))
                missing = final.get(key) == "Out"
                seen["regulars"] += 1
                seen["missing"] += missing
                seen["ruled out by midnight"] += missing and known.get(key) == "Out"
                seen["listed by midnight"] += missing and key in known
    return seen


def main() -> None:
    with ProcessPoolExecutor(3) as pool:
        seasons = list(pool.map(count, SEASONS))
    for year, seen in zip(SEASONS, seasons, strict=True):
        print(f"{year - 1}-{year % 100}: {dict(seen)}")
    total = sum(seasons, Counter())
    missing, early = total["missing"], total["ruled out by midnight"]
    print(f"\nOf {missing} newly missing regulars:")
    print(f"  ruled out by midnight {early / missing:.0%}")
    print(f"  listed at all by midnight {total['listed by midnight'] / missing:.0%}")
    print(f"  ruled out later {1 - early / missing:.0%}")
    print(f"Share of prepared sheets whose man ends up out: {missing / total['regulars']:.1%}")


if __name__ == "__main__":
    main()
