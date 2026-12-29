"""A small made-up league, so the tests need no download."""

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from nextman import live
from nextman.history import Season, load_season
from nextman.sources import daily_path

TEAMS = {1: "Alphas", 2: "Bravos", 3: "Comets", 4: "Deltas"}
MEN = 10


def player(team: int, k: int) -> int:
    return team * 100 + k


def name(team: int, k: int) -> str:
    return f"Man{'abcdefghij'[k]} {TEAMS[team][:-1]}{'abcdefghij'[k]}"


def code(team: int) -> str:
    return TEAMS[team][:3].upper()


def write_season(folder: Path, year: int, games: int = 40, seed: int = 0) -> None:
    """Round-robin games every other day. Man 0 of each team is the regular who sometimes sits."""
    rng, start = np.random.default_rng(seed + year), pd.Timestamp(f"{year - 1}-10-20")
    pairs = [((1, 2), (3, 4)), ((1, 3), (2, 4)), ((1, 4), (2, 3))]
    schedule, logs, reports, number = [], [], [], 0
    for day in range(games):
        date = start + pd.Timedelta(days=2 * day)
        for home, away in pairs[day % 3]:
            number += 1
            game = f"{year}{number:05d}"
            schedule.append((game, "regular-season", date.strftime("%Y-%m-%d"), home, away))
            for team in (home, away):
                sits = day > 10 and rng.random() < 0.25
                for k in range(MEN):
                    minutes = 0 if k == 0 and sits else max(1, int(34 - 2.6 * k + rng.normal(0, 4)))
                    if k in (3, 4) and sits:
                        minutes += 8
                    if minutes:
                        shots = minutes // 3 + (4 if k == 1 else 0)
                        who = (game, team, player(team, k), name(team, k), minutes, "regular-season")
                        logs.append((*who, shots, k % 4, shots // 2, shots // 5, 2, 3, 4))
                for k in (0, 9):
                    ending = "Out" if k == 0 and sits else "Available"
                    early = team == 1 and day % 2  # team 1 often settles in the afternoon
                    for hours, status in (
                        (20, "Questionable"),
                        (3, ending if early else "Questionable"),
                        (1, ending),
                    ):
                        at = date + pd.Timedelta(hours=19 - hours)
                        reports.append((at, date.strftime("%Y-%m-%d"), "07:00 (ET)", status, game, team,
                                        float(player(team, k))))  # fmt: skip
    folder.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        schedule, columns=["game_id", "season_type", "game_date", "home_team_id", "away_team_id"]
    ).to_parquet(folder / f"nba_schedule_{year}.parquet")
    columns = "game_id team_id player_id player_name min season_type fga fta fg3a fg3m tov ast reb".split()
    pd.DataFrame(logs, columns=columns).to_parquet(folder / f"player_game_logs_{year}.parquet")
    columns = "report_datetime game_date game_time current_status game_id team_id person_id".split()
    pd.DataFrame(reports, columns=columns).to_parquet(folder / f"injury_report_{year}.parquet")
    roster = [(player(t, k), t, None if k == 5 else str(k), "GFC"[k % 3]) for t in TEAMS for k in range(MEN)]
    pd.DataFrame(roster, columns=["player_id", "team_id", "num", "position"]).to_parquet(
        folder / f"rosters_{year}.parquet"
    )


@pytest.fixture(scope="session")
def folder(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("league")
    for year in (2024, 2025):
        write_season(path, year)
    return path


@pytest.fixture(scope="session")
def season(folder) -> Season:
    return load_season(folder, 2025)


DAY = "2025-01-08"  # the day after the made-up season's 40th round


def table(headers: str, rows: list) -> dict:
    return {"resultSets": [{"headers": headers.split(), "rowSet": rows}]}


def write_daily(folder: Path, season_folder: Path, *, change=None) -> Path:
    """Today's raw files for a two-game slate that follows the made-up season."""
    logs = pd.read_parquet(season_folder / "player_game_logs_2025.parquet")
    past = pd.read_parquet(season_folder / "nba_schedule_2025.parquet")

    def game(number, day, home, away, clock="7:00 pm ET", postponed="N", hour=19):
        side = lambda t: {"teamId": t, "teamTricode": code(t), "teamCity": "Town", "teamName": TEAMS[t]}  # noqa: E731
        start = pd.Timestamp(f"{day}T{hour:02d}:00")
        return {
            "gameId": number, "gameDateEst": f"{day}T00:00:00Z", "gameStatusText": clock,
            "gameDateTimeEst": f"{start.isoformat()}Z", "postponedStatus": postponed,
            "gameDateTimeUTC": f"{(start + pd.Timedelta(hours=5)).isoformat()}Z",
            "homeTeam": side(home), "awayTeam": side(away),
        }  # fmt: skip

    logs["game_id"], past["game_id"] = "002" + logs.game_id, "002" + past.game_id
    games = [game(g.game_id, g.game_date, g.home_team_id, g.away_team_id, "Final") for g in past.itertuples()]
    games += [game("00299998", DAY, 1, 2), game("00299999", DAY, 3, 4, hour=22), game("00399999", DAY, 3, 4)]
    flipped = lambda t, k: ", ".join(reversed(name(t, k).split()))  # noqa: E731

    def line(team, who, status):
        at = {"report_datetime": f"{DAY}T00:00:00", "game_date": DAY}
        return {**at, "team": f"Town {TEAMS[team]}", "player_name": who, "current_status": status}

    listed = [(1, flipped(1, 0), "Questionable"), (2, flipped(2, 1), "Out"), (3, flipped(3, 0), "Probable")]
    report = {"slots": [{"rows": [line(*row) for row in [*listed, (1, "Nobody, Known", "Out")]]}]}
    dates = past.drop_duplicates("game_id").set_index("game_id").game_date
    people = [[player(t, k), flipped(t, k), name(t, k), t] for t in TEAMS for k in range(MEN)]
    logs = logs.assign(code=logs.team_id.map(code), date=logs.game_id.map(dates))
    box = "game_id team_id code player_id player_name date min fga fta fg3a fg3m tov ast reb".split()
    head = "GAME_ID TEAM_ID TEAM_ABBREVIATION PLAYER_ID PLAYER_NAME GAME_DATE "
    payloads = {
        "report": report,
        "schedule": {"leagueSchedule": {"gameDates": [{"games": games}]}},
        "players": table("PERSON_ID DISPLAY_LAST_COMMA_FIRST DISPLAY_FIRST_LAST TEAM_ID", people),
        "logs": table(head + "MIN FGA FTA FG3A FG3M TOV AST REB", logs[box].to_numpy().tolist()),
    }
    if change:
        change(payloads)
    for kind, payload in payloads.items():
        path = daily_path(folder, kind, 2025, DAY)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, default=int))
    for year in (2024, 2025):
        shutil.copy(season_folder / f"rosters_{year}.parquet", folder)
    return folder


@pytest.fixture(autouse=True)
def made_up_teams_play_uneven_minutes(monkeypatch):
    monkeypatch.setattr(live, "FULL", 150)
    monkeypatch.setattr(live, "GAP", 90)


@pytest.fixture
def daily(tmp_path, folder):
    return lambda change=None: live.load_slate(write_daily(tmp_path, folder, change=change), 2025, DAY)


@pytest.fixture(scope="session")
def learned(folder):
    from nextman import habits, model
    from nextman.features import training_frame

    seasons = [load_season(folder, year) for year in (2024, 2025)]
    answered = pd.concat([habits.with_answers(s) for s in seasons], ignore_index=True)
    return model.train(pd.concat([training_frame(s) for s in seasons])), answered
