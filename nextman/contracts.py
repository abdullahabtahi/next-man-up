"""What the data must look like. Anything else stops the build before it can reach a coach."""

import pandas as pd

STATUSES = {"Out", "Doubtful", "Questionable", "Probable", "Available"}
COLUMNS = {
    "schedule": {"game_id", "season_type", "game_date", "home_team_id", "away_team_id"},
    "logs": {
        "game_id", "team_id", "player_id", "player_name", "min", "season_type",
        "fga", "fta", "fg3a", "fg3m", "tov", "ast", "reb",
    },
    "reports": {
        "report_datetime", "game_date", "game_time", "current_status", "game_id", "team_id", "person_id",
    },
}  # fmt: skip


class ContractError(ValueError):
    """The data broke a promise the forecast depends on."""


def check_columns(name: str, frame: pd.DataFrame, needed: set[str]) -> None:
    if missing := needed - set(frame.columns):
        raise ContractError(f"{name}: missing columns {sorted(missing)}")
    if frame.empty:
        raise ContractError(f"{name}: no rows")


def check_season(year: int, schedule: pd.DataFrame, logs: pd.DataFrame, reports: pd.DataFrame) -> None:
    problems = []
    for name, frame in (("schedule", schedule), ("logs", logs), ("reports", reports)):
        check_columns(f"{year} {name}", frame, COLUMNS[name])
    if schedule.game_id.duplicated().any():
        problems.append("schedule lists a game twice")
    if logs.duplicated(["game_id", "team_id", "player_id"]).any():
        problems.append("a player appears twice in one box score")
    minutes = pd.to_numeric(logs["min"], errors="coerce").fillna(0)
    if not minutes.between(0, 75).all():
        problems.append("minutes outside 0 to 75")
    if unknown := set(reports.current_status.dropna()) - STATUSES:
        problems.append(f"unknown injury status {sorted(unknown)}")
    if not reports.game_time.dropna().str.match(r"\d{1,2}:\d{2}").all():
        problems.append("a tip-off time could not be read")
    if problems:
        raise ContractError(f"{year}: " + "; ".join(problems))


def check_fresh(reports: pd.DataFrame, slate: pd.Timestamp) -> None:
    """Tonight's sheet needs the midnight report of the day itself."""
    latest = reports["at"].max()
    if pd.isna(latest) or latest < slate.normalize():
        raise ContractError(f"latest injury report is {latest}, older than midnight ET on {slate:%Y-%m-%d}")
