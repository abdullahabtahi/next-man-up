"""Turn the raw files into one tidy, checked history per team and season."""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from nextman import contracts
from nextman.sources import path_for


@dataclass(frozen=True)
class Season:
    year: int
    schedule: pd.DataFrame  # game, date, team, opponent, home, b2b; one row per team and game
    logs: pd.DataFrame  # game, date, team, player, name, min, load, shots, threes, made3, ast, reb
    reports: pd.DataFrame  # game, team, player, at, tip, status; every snapshot
    rosters: pd.DataFrame  # player, team, number, position
    tips: pd.Series  # game -> tip-off, Eastern time without a zone


@dataclass(frozen=True)
class TeamSeason:
    year: int
    team: int
    players: np.ndarray
    games: np.ndarray
    dates: np.ndarray
    minutes: np.ndarray  # games by players, 0 where he did not play
    load: np.ndarray  # shots + 0.44 free throws + turnovers + assists


def plays(shots: pd.Series, free_throws: pd.Series, turnovers: pd.Series, assists: pd.Series) -> pd.Series:
    """Plays a man ends or creates. Decides who has the ball."""
    return shots + 0.44 * free_throws + turnovers + assists


def tip_times(date: pd.Series, clock: pd.Series) -> pd.Series:
    """The report writes 07:30 (ET) without am or pm. Noon is noon; 11:00 is an 11pm tip out west.

    shortcut: a morning game abroad (one in 2026-27) reads as evening here. Tonight's sheets use exact times.
    """
    parts = clock.str.extract(r"(\d+):(\d+)").astype(float)
    hour = np.where(parts[0] == 12, 12, parts[0] + 12)
    return pd.to_datetime(date) + pd.to_timedelta(hour * 60 + parts[1], unit="m")


def load_season(folder: Path, year: int) -> Season:
    read = {kind: pd.read_parquet(path_for(folder, kind, year)) for kind in ("schedule", "logs", "reports")}
    contracts.check_season(year, **read)
    raw = read["schedule"]
    raw = raw[raw.season_type.astype(str).str.contains("regular", case=False)]
    sides = [("home", "away", 1), ("away", "home", 0)]
    schedule = pd.concat(
        pd.DataFrame(
            {
                "game": raw.game_id.astype(str),
                "date": pd.to_datetime(raw.game_date),
                "team": raw[f"{us}_team_id"].astype(int),
                "opponent": raw[f"{them}_team_id"].astype(int),
                "home": home,
            }
        )
        for us, them, home in sides
    ).sort_values(["team", "date"], ignore_index=True)
    schedule["b2b"] = (schedule.groupby("team").date.diff().dt.days == 1).astype(int)

    raw = read["logs"]
    raw = raw[raw.season_type.astype(str).str.contains("regular", case=False)]
    logs = pd.DataFrame(
        {
            "game": raw.game_id.astype(str),
            "team": raw.team_id.astype(int),
            "player": raw.player_id.astype(int),
            "name": raw.player_name,
            "min": pd.to_numeric(raw["min"]).fillna(0.0),
            "load": plays(raw.fga, raw.fta, raw.tov, raw.ast),
            "shots": raw.fga,
            "threes": raw.fg3a,
            "made3": raw.fg3m,
            "ast": raw.ast,
            "reb": raw.reb,
        }
    ).merge(schedule[["game", "team", "date"]], on=["game", "team"])

    raw = read["reports"].dropna(subset=["game_id"])
    raw = raw.assign(tip=tip_times(raw.game_date, raw.game_time), at=pd.to_datetime(raw.report_datetime))
    tips = raw.sort_values("at").drop_duplicates("game_id", keep="last").set_index("game_id").tip
    raw = raw.dropna(subset=["person_id", "current_status"])
    reports = pd.DataFrame(
        {
            "game": raw.game_id.astype(str),
            "team": raw.team_id.astype(int),
            "player": raw.person_id.astype(int),
            "at": raw["at"],
            "tip": raw.tip,
            "status": raw.current_status,
        }
    ).sort_values("at", kind="stable", ignore_index=True)
    return Season(year, schedule, logs, reports, load_rosters(folder, year), tips)


def load_rosters(folder: Path, year: int) -> pd.DataFrame:
    """Some seasons lack whole teams, so positions fall back to the season before. Never to a later one."""
    frames = []
    for distance, other in enumerate((year, year - 1)):
        path = path_for(folder, "rosters", other)
        if path.exists():
            raw = pd.read_parquet(path)
            frames.append(
                pd.DataFrame(
                    {
                        "player": raw.player_id.astype(int),
                        "team": raw.team_id.astype(int),
                        "number": raw.num.fillna("").astype(str),
                        "position": raw.position.fillna("").astype(str),
                        "distance": distance,
                    }
                )
            )
    return pd.concat(frames, ignore_index=True)


def positions(rosters: pd.DataFrame) -> dict[int, str]:
    first = rosters.sort_values("distance", kind="stable").drop_duplicates("player")
    return dict(zip(first.player, first.position, strict=True))


def team_seasons(season: Season) -> Iterator[TeamSeason]:
    for team, rows in season.logs.groupby("team"):
        games = rows[["game", "date"]].drop_duplicates().sort_values(["date", "game"])
        players = np.sort(rows.player.unique())

        def grid(column: str, rows=rows, games=games, players=players) -> np.ndarray:
            table = rows.pivot_table(index="game", columns="player", values=column, aggfunc="sum")
            return table.reindex(index=games.game, columns=players).fillna(0.0).to_numpy()

        yield TeamSeason(
            season.year,
            int(team),
            players,
            games.game.to_numpy(),
            games.date.to_numpy(),
            grid("min"),
            grid("load"),
        )


def status_at(reports: pd.DataFrame, cutoff: pd.Series | pd.Timestamp) -> dict[tuple[str, int], str]:
    """The last status each man had at or before the cutoff. Nothing later is read."""
    seen = reports[reports["at"] <= cutoff].drop_duplicates(["game", "player"], keep="last")
    return dict(zip(zip(seen.game, seen.player, strict=True), seen.status, strict=True))


def midnight(reports: pd.DataFrame) -> pd.Series:
    """The daily cutoff: the 12:00 or 12:30am ET report on the day of the game."""
    return reports.tip.dt.normalize() + pd.Timedelta(minutes=30)
