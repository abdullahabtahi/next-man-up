"""Read today's raw files into the same shape as a past season."""

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from nextman import contracts
from nextman.history import Season, load_rosters, plays
from nextman.sources import daily_path

FULL = 230  # a team plays 240 minutes; the least ever recorded after rounding is 232
GAP = 6  # both teams play the same minutes; after rounding they never differed by more than 5
NEEDED = {"GAME_ID", "GAME_DATE", "TEAM_ID", "TEAM_ABBREVIATION", "PLAYER_ID", "PLAYER_NAME", "MIN", "FGA",
          "FTA", "FG3A", "FG3M", "TOV", "AST", "REB"}  # fmt: skip


@dataclass(frozen=True)
class Slate:
    day: pd.Timestamp
    season: Season  # logs and schedule so far; reports hold only the slate's own day
    games: pd.DataFrame  # game, home, away, home_code, away_code, tip_utc, tip_et, postponed
    names: dict[int, str]
    teams: dict[int, int]  # player -> the team he is on today
    unreported: frozenset[int]  # teams whose injury report was not in at midnight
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


def match(name: str, team: list[tuple[str, int]]) -> int | None:
    """Find a man on his team's list, allowing for swapped order (Yang, Hansen) and short names (Chris)."""
    wanted = plain(name)
    for listed, player in team:
        if plain(listed) == wanted:
            return player
    last, _, first = wanted.partition(",")
    close = []
    for listed, player in team:
        family, _, given = plain(listed).partition(",")
        short = min(len(first), len(given))
        if (family, given) == (first, last) or (
            family == last and short >= 3 and first[:short] == given[:short]
        ):
            close.append(player)
    return close[0] if len(close) == 1 else None


def complete(minutes: pd.Series) -> pd.Series:
    """Is each box score whole? Minutes are indexed by game and team. A missing man shows even in overtime."""
    totals = minutes.groupby(level=[0, 1]).sum()
    return (totals >= FULL) & (totals.groupby(level=0).transform("max") - totals <= GAP)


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
    contracts.check_columns("daily logs", raw, NEEDED)
    if raw.duplicated(["GAME_ID", "TEAM_ID", "PLAYER_ID"]).any():
        raise contracts.ContractError("daily logs: a player appears twice in one box score")
    logs = pd.DataFrame(
        {
            "game": raw.GAME_ID.astype(str),
            "team": raw.TEAM_ID.astype(int),
            "player": raw.PLAYER_ID.astype(int),
            "name": raw.PLAYER_NAME,
            "min": pd.to_numeric(raw.MIN).fillna(0.0),
            "load": plays(raw.FGA, raw.FTA, raw.TOV, raw.AST),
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


EMPTY = pd.DataFrame(columns=["game", "team", "player", "at", "tip", "status"]).astype(
    {"at": "datetime64[us]", "tip": "datetime64[us]", "player": int, "team": int, "game": str}
)


def _reports(
    payload: dict, games: pd.DataFrame, players: pd.DataFrame, league: set[str]
) -> tuple[pd.DataFrame, set[int], list[str]]:
    """Reports up to midnight, the teams that had not filed by then, and names we could not place."""
    if games.empty:
        return EMPTY, set(), []
    day = games.day.iloc[0]
    rows = pd.DataFrame([row for slot in payload["slots"] for row in slot["rows"]])
    if rows.empty:
        raise contracts.ContractError("the injury report has no rows")
    rows["at"] = pd.to_datetime(rows.report_datetime)
    rows = rows[(pd.to_datetime(rows.game_date) == day) & (rows["at"] <= day + pd.Timedelta(minutes=30))]
    if rows.empty or rows["at"].max() < day:
        raise contracts.ContractError(f"no midnight injury report for {day:%Y-%m-%d}")
    sides = pd.concat(
        pd.DataFrame(
            {"team_name": games[f"{side}_name"], "game": games.game, "id": games[side], "tip": games.tip_et}
        )
        for side in ("home", "away")
    )
    if strangers := set(rows.team) - league:
        raise contracts.ContractError(f"the report names teams not on the schedule: {sorted(strangers)}")
    # A game moved after midnight is still on the report. It must not cost everyone else their sheets.
    moved = [f"{t} had a report but no game today" for t in sorted(set(rows.team) - set(sides.team_name))]
    rows = rows.merge(sides, left_on="team", right_on="team_name", suffixes=("_raw", ""))
    rows = rows.dropna(subset=["player_name", "current_status"])
    unreported = {int(t) for t in sides["id"]} - {int(t) for t in rows["id"]}
    if unknown := set(rows.current_status) - contracts.STATUSES:
        raise contracts.ContractError(f"unknown injury status {sorted(unknown)}")
    lists = {
        int(team): list(zip(group.DISPLAY_LAST_COMMA_FIRST, group.PERSON_ID.astype(int), strict=True))
        for team, group in players[players.TEAM_ID != 0].groupby("TEAM_ID")
    }
    found = [
        match(name, lists.get(int(team), [])) for name, team in zip(rows.player_name, rows["id"], strict=True)
    ]
    rows = rows.assign(player=found)
    lost = rows[rows.player.isna()].drop_duplicates(["player_name", "team_name"])
    warnings = moved + [
        f"{r.player_name} ({r.team_name}, {r.current_status}) is not in the player list"
        for r in lost.itertuples()
    ]
    rows = rows.dropna(subset=["player"])
    tidy = pd.DataFrame(
        {
            "game": rows.game,
            "team": rows["id"].astype(int),
            "player": rows.player.astype(int),
            "at": rows["at"],
            "tip": rows.tip,
            "status": rows.current_status,
        }
    )
    return tidy.sort_values("at", kind="stable", ignore_index=True), unreported, warnings


def load_slate(folder: Path, year: int, day: str) -> Slate:
    """Read one day. Anything unexpected in the files is a broken promise, not a crash."""
    try:
        return _load_slate(folder, year, day)
    except contracts.ContractError:
        raise
    except (KeyError, TypeError, AttributeError, ValueError, IndexError) as error:
        raise contracts.ContractError(f"today's files have a new shape: {error!r}") from error


def _load_slate(folder: Path, year: int, day: str) -> Slate:
    read = {kind: _read(folder, kind, year, day) for kind in ("report", "logs", "schedule", "players")}
    games, players = _games(read["schedule"]), _table(read["players"])
    if games.game.duplicated().any():
        raise contracts.ContractError("the schedule lists a game twice")
    played = set(_table(read["logs"]).GAME_ID.astype(str))
    calendar = games[~games.postponed | games.game.isin(played)]  # a postponed game never happened that day
    sides = [("home", "away", 1), ("away", "home", 0)]
    schedule = pd.concat(
        pd.DataFrame(
            {
                "game": calendar.game,
                "date": calendar.day,
                "team": calendar[us],
                "opponent": calendar[them],
                "home": h,
            }
        )
        for us, them, h in sides
    ).sort_values(["team", "date"], ignore_index=True)
    schedule["b2b"] = (schedule.groupby("team").date.diff().dt.days == 1).astype(int)
    when = pd.Timestamp(day)
    logs = _logs(read["logs"], schedule)
    tonight = games[games.day == when].reset_index(drop=True)
    reports, unreported, warnings = _reports(
        read["report"], tonight, players, {*games.home_name, *games.away_name}
    )
    season = Season(year, schedule, logs[logs.date < when], reports, load_rosters(folder, year),
                    tonight.set_index("game").tip_et)  # fmt: skip
    names = {**dict(zip(players.PERSON_ID, players.DISPLAY_FIRST_LAST, strict=True)),
             **dict(zip(logs.player, logs.name, strict=True))}  # fmt: skip
    teams = {int(p): int(t) for p, t in zip(players.PERSON_ID, players.TEAM_ID, strict=True) if t}
    return Slate(
        when,
        season,
        tonight,
        {int(k): v for k, v in names.items()},
        teams,
        frozenset(unreported),
        tuple(warnings),
    )


def waiting_for_box_score(slate: Slate, team: int) -> bool:
    """True if a game this team has already played is missing, or only partly in."""
    before = slate.season.schedule
    before = before[(before.team == team) & (before.date < slate.day)]
    whole = complete(slate.season.logs.set_index(["game", "team"])["min"])
    return not all(whole.get((game, team), False) for game in before.game)


def box_scores(folder: Path, year: int) -> pd.DataFrame:
    """Every complete box score of a season so far, with the team code used on the sheets."""
    if not daily_path(folder, "logs", year, "").exists():
        return pd.DataFrame(columns=["game", "day", "team_code", "player", "name", "min", "load"])  # not yet
    raw = _table(_read(folder, "logs", year, ""))
    contracts.check_columns("daily logs", raw, NEEDED)
    box = pd.DataFrame(
        {
            "game": raw.GAME_ID.astype(str),
            "day": raw.GAME_DATE.astype(str).str[:10],
            "team_code": raw.TEAM_ABBREVIATION,
            "player": raw.PLAYER_ID.astype(int),
            "name": raw.PLAYER_NAME,
            "min": pd.to_numeric(raw.MIN).fillna(0.0),
            "load": plays(raw.FGA, raw.FTA, raw.TOV, raw.AST),
        }
    )
    keys = ["game", "team_code"]
    whole = complete(box.set_index(keys)["min"])
    return box[whole.loc[pd.MultiIndex.from_frame(box[keys])].to_numpy()]
