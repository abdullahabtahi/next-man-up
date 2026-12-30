"""Download the public dataset and record exactly what was used."""

import hashlib
import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

BASE = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download"
KINDS = {
    "reports": "nba_stats_injury_report/injury_report",
    "schedule": "nba_stats_schedules/nba_schedule",
    "rosters": "nba_stats_rosters/rosters",
    "logs": "nba_stats_player_game_logs/player_game_logs",
}
FIRST_SEASON = 2022  # first season with injury reports

# The same project's raw store lands around 8am ET. The tidy files above often land after tip-off.
RAW = "https://raw.githubusercontent.com/sportsdataverse/hoopR-nba-stats-raw/main/nba_stats/json"
DAILY = {
    "report": "injury_report/{season}/{day}.json",
    "logs": "leaguegamelog/{season}/regular-season_p.json",
    "schedule": "scheduleleaguev2/{season}.json",
    "players": "commonallplayers/{season}.json",
}


class SourceError(RuntimeError):
    """The dataset could not be downloaded intact."""


class NotYet(SourceError):
    """The file does not exist yet. Normal early in the day: try again later."""


@dataclass(frozen=True)
class Source:
    kind: str
    season: int
    url: str
    sha256: str
    bytes: int
    fetched_at: str


def path_for(folder: Path, kind: str, season: int) -> Path:
    return folder / f"{Path(KINDS[kind]).name}_{season}.parquet"


def _whole(url: str, body: bytes) -> None:
    if url.endswith(".parquet"):
        if body[:4] != b"PAR1" or body[-4:] != b"PAR1":
            raise SourceError(f"{url} is not a complete parquet file")
        return
    try:
        json.loads(body)
    except ValueError as error:
        raise SourceError(f"{url} is not complete JSON") from error


def _download(url: str, tries: int = 3, wait: float = 2.0) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "next-man-up/0.1"})  # noqa: S310
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(request, timeout=60) as reply:  # noqa: S310
                body = reply.read()
            _whole(url, body)
            return body
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise NotYet(f"not published yet: {url}") from error
            failure = error
        except (urllib.error.URLError, TimeoutError, SourceError, ConnectionError) as error:
            failure = error
        if attempt < tries:
            time.sleep(wait * attempt)
    raise SourceError(f"could not download {url}: {failure}") from failure


def _keep(kind: str, season: int, url: str, path: Path, *, refresh: bool) -> Source:
    if refresh or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(path.suffix + ".part")
        part.write_bytes(_download(url))
        part.replace(path)  # a broken download never replaces a good file
    body = path.read_bytes()
    stamp = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(timespec="seconds")
    return Source(kind, season, url, hashlib.sha256(body).hexdigest(), len(body), stamp)


def fetch(
    folder: Path, seasons: range | list[int], *, refresh: bool = False, kinds: tuple[str, ...] = tuple(KINDS)
) -> list[Source]:
    """The tidy season files. Used for past seasons and for slow-moving facts such as positions."""
    return [
        _keep(
            kind, year, f"{BASE}/{KINDS[kind]}_{year}.parquet", path_for(folder, kind, year), refresh=refresh
        )
        for year in seasons
        for kind in kinds
    ]


def daily_path(folder: Path, kind: str, season: int, day: str) -> Path:
    return folder / "daily" / DAILY[kind].format(season=season, day=day)


def fetch_daily(
    folder: Path, season: int, day: str, *, refresh: bool = True, kinds: tuple[str, ...] = tuple(DAILY)
) -> list[Source]:
    """Everything tonight's sheet needs, fresh on every run. Fetched side by side to stay quick."""

    def one(kind: str) -> Source:
        url = f"{RAW}/{DAILY[kind].format(season=season, day=day)}"
        return _keep(kind, season, url, daily_path(folder, kind, season, day), refresh=refresh)

    with ThreadPoolExecutor(len(kinds)) as pool:
        return list(pool.map(one, kinds))


def as_records(found: list[Source]) -> list[dict]:
    return [asdict(source) for source in found]
