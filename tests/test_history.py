import pandas as pd
import pytest

from nextman import contracts
from nextman.history import load_rosters, load_season, midnight, plays, status_at, team_seasons, tip_times
from tests.conftest import write_season


def test_tip_times_read_the_reports_clock_as_afternoon():
    date = pd.Series(["2026-12-29"] * 4)
    tips = tip_times(date, pd.Series(["07:30 (ET)", "12:30 (ET)", "11:00 (ET)", "01:00 (ET)"]))
    assert [t.strftime("%H:%M") for t in tips] == ["19:30", "12:30", "23:00", "13:00"]


def test_status_never_reads_past_the_cutoff(season):
    known = status_at(season.reports, midnight(season.reports))
    final = status_at(season.reports, season.reports.tip)
    assert set(known.values()) == {"Questionable"}
    assert "Out" in final.values()


def test_reports_after_tip_are_ignored(season):
    late = season.reports.iloc[[0]].assign(at=lambda r: r.tip + pd.Timedelta(hours=1), status="Doubtful")
    reports = pd.concat([season.reports, late], ignore_index=True)
    assert "Doubtful" not in status_at(reports, reports.tip).values()


def test_team_grid_keeps_games_in_order(season):
    for team in team_seasons(season):
        assert (team.dates[1:] >= team.dates[:-1]).all()
        assert team.minutes.shape == (len(team.games), len(team.players))


def broken(folder, tmp_path, kind, change):
    write_season(tmp_path, 2025)
    path = next(tmp_path.glob(f"{kind}_2025.parquet"))
    change(pd.read_parquet(path)).to_parquet(path)
    return tmp_path


@pytest.mark.parametrize(
    ("kind", "change", "words"),
    [
        ("player_game_logs", lambda d: d.drop(columns="min"), "missing columns"),
        ("player_game_logs", lambda d: d.iloc[:0], "no rows"),
        ("player_game_logs", lambda d: pd.concat([d, d.head(1)]), "appears twice"),
        ("player_game_logs", lambda d: d.assign(min=400), "minutes outside"),
        ("nba_schedule", lambda d: pd.concat([d, d.head(1)]), "lists a game twice"),
        ("injury_report", lambda d: d.assign(current_status="Resting"), "unknown injury status"),
        ("injury_report", lambda d: d.assign(game_time="TBD"), "tip-off time"),
    ],
)
def test_bad_data_stops_the_build(folder, tmp_path, kind, change, words):
    with pytest.raises(contracts.ContractError, match=words):
        load_season(broken(folder, tmp_path, kind, change), 2025)


def test_free_throws_count_toward_the_plays_a_man_ends():
    assert plays(10, 5, 2, 3) == pytest.approx(17.2)


def test_the_cutoff_is_half_past_midnight(season):
    tip = pd.DataFrame({"tip": pd.to_datetime(["2025-01-08 19:00", "2025-01-08 12:00"])})
    assert midnight(tip).tolist() == [pd.Timestamp("2025-01-08 00:30")] * 2


def test_positions_never_come_from_a_later_season(tmp_path):
    for year, team in ((2025, 1), (2027, 2)):
        roster = pd.DataFrame({"player_id": [year], "team_id": [team], "num": ["1"], "position": ["G"]})
        roster.to_parquet(tmp_path / f"rosters_{year}.parquet")
    assert load_rosters(tmp_path, 2026).player.tolist() == [2025]
