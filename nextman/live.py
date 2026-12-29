"""Read today's raw files into the same shape as a past season."""

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from nextman import contracts
from nextman.history import Season, load_rosters
from nextman.sources import daily_path


@dataclass(frozen=True)
class Slate:
    day: pd.Timestamp
    season: Season  # logs and schedule so far; reports hold only the slate's own day
    games: pd.DataFrame  # game, home, away, home_code, away_code, tip_utc, tip_et, postponed
    names: dict[int, str]
    teams: dict[int, int]  # player -> the team he is on today
    warnings: tuple[str, ...]


def _read(folder: Path, kind: str, season: int, day: str) -> dict:
    return json.loads(daily_path(folder, kind, season, day).read_text())


def _table(payload: dict) -> pd.DataFrame:
    table = payload["resultSets"][0]
    return pd.DataFrame(table["rowSet"], columns=table["headers"])


def plain(name: str) -> str:
    """Cenac Jr., Christopher and Cenac, Christopher are the same man."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z,]", "", re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", text))


def _games(payload: dict) -> pd.DataFrame:
    rows = [
        {
            "game": g["gameId"],
            "day": pd.Timestamp(g["gameDateEst"][:10]),
            "home": int(g["homeTeam"]["teamId"]),
            "away": int(g["awayTeam"]["teamId"]),
            "home_code": g["homeTeam"]["teamTricode"],
            "away_code": g["awayTeam"]["teamTricode"],
            "home_name": f"{g['homeTeam']['teamCity']} {g['homeTeam']['teamName']}",
            "away_name": f"{g['awayTeam']['teamCity']} {g['awayTeam']['teamName']}",
            "tip_utc": pd.Timestamp(g["gameDateTimeUTC"]),
            "tip_et": pd.Timestamp(g["gameDateTimeEst"]).tz_localize(None),
            "clock_known": bool(re.search(r"\d{1,2}:\d{2}|Final", g["gameStatusText"] or "")),
            "postponed": g.get("postponedStatus") not in ("N", "", None),
        }
        for date in payload["leagueSchedule"]["gameDates"]
        for g in date["games"]
        if g["gameId"].startswith("002")  # regular season only: the evidence covers nothing else
    ]
    return pd.DataFrame(rows).sort_values(["tip_utc", "game"], ignore_index=True)


def _logs(payload: dict, schedule: pd.DataFrame) -> pd.DataFrame:
    raw = _table(payload)
    contracts.check_columns(
        "daily logs", raw, {"GAME_ID", "TEAM_ID", "PLAYER_ID", "PLAYER_NAME", "MIN", "FGA"}
    )
    if raw.duplicated(["GAME_ID", "TEAM_ID", "PLAYER_ID"]).any():
        raise contracts.ContractError("daily logs: a player appears twice in one box score")
    logs = pd.DataFrame(
        {
            "game": raw.GAME_ID.astype(str),
            "team": raw.TEAM_ID.astype(int),
            "player": raw.PLAYER_ID.astype(int),
            "name": raw.PLAYER_NAME,
            "min": pd.to_numeric(raw.MIN).fillna(0.0),
            "load": raw.FGA + 0.44 * raw.FTA + raw.TOV + raw.AST,
            "shots": raw.FGA,
            "threes": raw.FG3A,
            "made3": raw.FG3M,
            "ast": raw.AST,
            "reb": raw.REB,
        }
    )
    if not logs["min"].between(0, 75).all():
        raise contracts.ContractError("daily logs: minutes outside 0 to 75")
    return logs.merge(schedule[["game", "team", "date"]], on=["game", "team"])


def _reports(payload: dict, games: pd.DataFrame, players: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    rows = pd.DataFrame([row for slot in payload["slots"] for row in slot["rows"]])
    if rows.empty:
        raise contracts.ContractError("the injury report has no rows yet")
    rows = rows.dropna(subset=["player_name", "current_status"])
    if unknown := set(rows.current_status) - contracts.STATUSES:
        raise contracts.ContractError(f"unknown injury status {sorted(unknown)}")
    sides = pd.concat(
        games.rename(columns={side: "team"})[["game", "team", "tip_et", "day"]].assign(
            team_name=games[f"{side}_name"]
        )
        for side in ("home", "away")
    )
    rows["day"] = pd.to_datetime(rows.game_date)
    rows = rows.merge(sides, left_on=["day", "team"], right_on=["day", "team_name"], suffixes=("_raw", ""))
    current = players[players.TEAM_ID != 0]
    listed = zip(current.DISPLAY_LAST_COMMA_FIRST, current.TEAM_ID, current.PERSON_ID, strict=True)
    known = {(plain(name), int(team)): int(player) for name, team, player in listed}
    rows["player"] = [known.get((plain(n), int(t))) for n, t in zip(rows.player_name, rows.team, strict=True)]
    lost = rows[rows.player.isna()].drop_duplicates(["player_name", "team_name"])
    warnings = [f"{r.player_name} ({r.team_name}, {r.current_status}) is not in the player list" for r in
                lost.itertuples()]  # fmt: skip
    rows = rows.dropna(subset=["player"])
    tidy = pd.DataFrame(
        {
            "game": rows.game,
            "team": rows.team.astype(int),
            "player": rows.player.astype(int),
            "at": pd.to_datetime(rows.report_datetime),
            "tip": rows.tip_et,
            "status": rows.current_status,
        }
    )
    return tidy.sort_values("at", kind="stable", ignore_index=True), warnings


def load_slate(folder: Path, year: int, day: str) -> Slate:
    read = {kind: _read(folder, kind, year, day) for kind in ("report", "logs", "schedule", "players")}
    games, players = _games(read["schedule"]), _table(read["players"])
    sides = [("home", "away", 1), ("away", "home", 0)]
    schedule = pd.concat(
        pd.DataFrame(
            {"game": games.game, "date": games.day, "team": games[us], "opponent": games[them], "home": h}
        )
        for us, them, h in sides
    ).sort_values(["team", "date"], ignore_index=True)
    schedule["b2b"] = (schedule.groupby("team").date.diff().dt.days == 1).astype(int)
    when = pd.Timestamp(day)
    logs = _logs(read["logs"], schedule)
    tonight = games[games.day == when].reset_index(drop=True)
    reports, warnings = _reports(read["report"], tonight, players)
    season = Season(year, schedule, logs[logs.date < when], reports, load_rosters(folder, year),
                    tonight.set_index("game").tip_et)  # fmt: skip
    names = {**dict(zip(players.PERSON_ID, players.DISPLAY_FIRST_LAST, strict=True)),
             **dict(zip(logs.player, logs.name, strict=True))}  # fmt: skip
    teams = {int(p): int(t) for p, t in zip(players.PERSON_ID, players.TEAM_ID, strict=True) if t}
    return Slate(when, season, tonight, {int(k): v for k, v in names.items()}, teams, tuple(warnings))


def waiting_for_box_score(slate: Slate, team: int) -> bool:
    """True if a game this team has already played is missing from the logs."""
    before = slate.season.schedule
    before = before[(before.team == team) & (before.date < slate.day)]
    played = set(slate.season.logs.game[slate.season.logs.team == team])
    return bool(np.any([game not in played for game in before.game]))


def box_scores(folder: Path, year: int) -> pd.DataFrame:
    """Every box score so far, with the team code used on the sheets."""
    raw = _table(_read(folder, "logs", year, ""))
    return pd.DataFrame(
        {
            "game": raw.GAME_ID.astype(str),
            "team_code": raw.TEAM_ABBREVIATION,
            "player": raw.PLAYER_ID.astype(int),
            "min": pd.to_numeric(raw.MIN).fillna(0.0),
            "load": raw.FGA + 0.44 * raw.FTA + raw.TOV + raw.AST,
        }
    )
