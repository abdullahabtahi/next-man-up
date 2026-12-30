import io
import json
import urllib.error
from types import SimpleNamespace

import pandas as pd
import pytest

from nextman import __main__ as run
from nextman import frozen, marks, sources
from nextman.history import team_seasons
from tests.conftest import DAY, write_daily

MORNING = pd.Timestamp(f"{DAY}T14:00:00Z")


class Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(sources.time, "sleep", lambda _: None)

    def serve(*replies):
        waiting = list(replies)

        def opened(request, timeout):
            reply = waiting.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return Reply(reply)

        monkeypatch.setattr(sources.urllib.request, "urlopen", opened)

    return serve


def missing(code):
    return urllib.error.HTTPError("u", code, "no", None, None)


def test_a_download_is_tried_again_and_its_checksum_kept(quick, tmp_path):
    quick(missing(500), b'{"a": 1}')
    found = sources._keep("logs", 2027, "http://x/a.json", tmp_path / "a.json", refresh=True)
    assert found.bytes == 8
    assert len(found.sha256) == 64


def test_a_broken_download_never_replaces_a_good_file(quick, tmp_path):
    path = tmp_path / "a.json"
    path.write_text('{"good": 1}')
    quick(b'{"cut', b'{"cut', b'{"cut')
    with pytest.raises(sources.SourceError, match="could not download"):
        sources._keep("logs", 2027, "http://x/a.json", path, refresh=True)
    assert path.read_text() == '{"good": 1}'


def test_a_file_that_is_not_out_yet_is_not_an_error(quick, tmp_path):
    quick(missing(404))
    with pytest.raises(sources.NotYet):
        sources._keep("report", 2027, "http://x/a.json", tmp_path / "a.json", refresh=True)


@pytest.fixture
def offline(monkeypatch, tmp_path, folder, learned):
    cache = write_daily(tmp_path / "cache_", folder) if (tmp_path / "cache_").mkdir() is None else None
    monkeypatch.setattr(run, "CACHE", cache)
    monkeypatch.setattr(run, "LEDGER", tmp_path / "ledger")
    monkeypatch.setattr(run, "SITE", tmp_path / "site")
    monkeypatch.setattr(sources, "fetch_daily", lambda *a, **k: [])
    monkeypatch.setattr(sources, "fetch", lambda *a, **k: [])
    monkeypatch.setattr(frozen, "load", lambda: (*learned, {"training.parquet": "x"}))
    return tmp_path


def test_a_day_is_built_once_sealed_and_published(offline):
    entry = run.build(DAY, offline / "ledger", clock=lambda: MORNING)
    assert entry["forecast"]["sheets"]
    assert entry["sealed_at"] == MORNING.isoformat()
    assert run.build(DAY, offline / "ledger", clock=lambda: MORNING) is None
    card = run.publish(DAY, offline / "ledger", offline / "site")
    assert card["waiting"] == card["sheets"] > 0
    shown = json.loads((offline / "site" / "tonight.json").read_text())
    assert shown["hash"] == entry["hash"]


def test_games_that_tip_while_we_forecast_are_dropped_and_the_seal_says_when(offline, monkeypatch):
    """The first game tips at midnight UTC. Forecasting starts before that and ends after."""
    now = [pd.Timestamp("2025-01-08T23:59:58Z")]
    forecast = run.tonight.build

    def slow(*args):
        now[0] = pd.Timestamp("2025-01-09T00:00:03Z")
        return forecast(*args)

    monkeypatch.setattr(run.tonight, "build", slow)
    entry = run.build(DAY, offline / "ledger", clock=lambda: now[0])
    assert entry["sealed_at"] == "2025-01-09T00:00:03+00:00"
    assert {s["game"] for s in entry["forecast"]["sheets"]} == {"00299999"}
    late = {"what": "ALP and BRA", "why": "started before today's sheets were ready"}
    assert late in entry["forecast"]["skipped"]


def test_an_early_run_waits_for_a_late_box_score_but_not_forever(offline, monkeypatch):
    monkeypatch.setattr(run.tonight, "waiting", lambda slate: ["Town Alphas"])
    with pytest.raises(sources.NotYet, match="Town Alphas"):
        run.build(DAY, offline / "ledger", clock=lambda: MORNING)
    late = pd.Timestamp("2025-01-08T22:30:00Z")
    entry = run.build(DAY, offline / "ledger", clock=lambda: late)
    assert {"what": "Town Alphas", "why": "last box score not in yet"} in entry["forecast"]["skipped"]


def test_the_command_says_wait_stop_or_done(offline, monkeypatch, capsys):
    monkeypatch.setattr(run, "build", lambda *a, **k: (_ for _ in ()).throw(sources.NotYet("soon")))
    assert run.main(["build", "--day", DAY]) == run.WAIT
    monkeypatch.setattr(run, "build", lambda *a, **k: (_ for _ in ()).throw(sources.SourceError("down")))
    assert run.main(["build", "--day", DAY]) == 1
    assert "stopped: down" in capsys.readouterr().err
    assert run.main(["verify"]) == 0


@pytest.mark.parametrize(
    ("day", "season"), [("2026-10-20", 2027), ("2027-04-11", 2027), ("2026-04-01", 2026)]
)
def test_season_names_its_ending_year(day, season):
    assert run.season_of(day) == season


def test_frozen_evidence_matches_the_frozen_table():
    _, answered, hashes = frozen.load()
    found = json.loads((frozen.DATA / "evidence.json").read_text())
    assert len(answered) > 5000
    assert set(hashes) == {"training.parquet", "habits.parquet"}
    assert found["all"]["worst_gap"] <= 0.05
    assert found["all"]["top_three"] - found["all"]["random_three"] >= 0.10
    assert found["ball"]["right_when_he_played"] >= 0.60


def test_nothing_a_browser_cannot_read_is_ever_written(tmp_path):
    with pytest.raises(ValueError, match="JSON"):
        run.write(tmp_path / "x.json", {"number": float("nan")})


def test_the_evidence_is_counted_correctly_on_a_table_small_enough_to_check():
    """Two nights, five men each. Night b has two regulars out, so it appears as two sheets."""
    base = {"season": 2025, "usual": 20.0, "low": 10.0, "minutes": 20.0, "high": 30.0, "new_regular": 30.0}
    rows = []
    for game, star, gains in (
        ("a", 1, [9, 0, 0, 0, 0]),
        ("b", 1, [0, 0, 0, 9, 9]),
        ("b", 2, [0, 0, 0, 9, 9]),
    ):
        for k, gain in enumerate(gains):
            rows.append(
                {**base, "game": game, "team": 7, "star": star, "chance": 0.5 - k / 10, "actual": 20.0 + gain}
            )
    balls = pd.DataFrame(
        {"season": [2025, 2025, 2025], "played": [True, True, False], "right": [True, False, False]}
    )
    crossed = pd.DataFrame({"past": [30.0], "forecast": [20.0], "usual": [18.0], "actual": [22.0]})
    found = frozen.evidence(pd.DataFrame(rows).assign(season=2025), balls, crossed, [2025])
    assert found["one_regular_out"]["sheets"] == 1
    assert found["two_or_more_out"]["sheets"] == 2
    assert found["one_regular_out"]["top_three"] == 1.0
    assert found["two_or_more_out"]["top_three"] == 0.0
    assert found["two_or_more_out"]["random_three"] == 0.9
    assert (found["ball"]["right"], found["ball"]["right_when_he_played"]) == (0.333, 0.5)
    assert found["crossed_out"]["we_were_closer"] == 1.0


def test_only_names_we_would_cross_out_are_counted_as_crossed_out(season):
    team = next(team_seasons(season))
    games = [i for i in range(20, len(team.games)) if team.minutes[i, 1] > 0]
    tested = pd.DataFrame({
        "game": [team.games[i] for i in games], "team": team.team, "season": 2025,
        "star": int(team.players[0]), "player": int(team.players[1]), "minutes": 27.0, "usual": 30.0,
        "actual": 30.0})  # fmt: skip
    past = [marks.past_without(team, i, 0, 1) for i in games]
    expected = sum(1 for found in past if found and found[0] - 27.0 >= 5)
    assert 0 < sum(1 for found in past if found and found[0] >= 27.0)
    assert len(frozen.chased(season, tested)) == expected < sum(1 for f in past if f and f[0] >= 27.0)


def test_last_seasons_sheets_are_still_graded_after_the_summer(offline, monkeypatch):
    run.build(DAY, offline / "ledger", clock=lambda: MORNING)
    asked, real = [], run.live.box_scores
    monkeypatch.setattr(run.live, "box_scores", lambda folder, year: asked.append(year) or real(folder, year))
    card = run.publish("2025-10-01", offline / "ledger", offline / "site")
    assert asked == [2025, 2026]
    assert card["waiting"] == card["sheets"]


def test_scoring_before_a_season_starts_is_not_an_error(offline, monkeypatch):
    monkeypatch.setattr(sources, "fetch_daily", lambda *a, **k: (_ for _ in ()).throw(sources.NotYet("soon")))
    assert run.main(["score", "--day", "2025-10-01"]) == 0
    assert (offline / "site" / "score.json").exists()  # in the scratch folder, never the real site


def test_ball_calls_are_right_only_when_he_led_his_team(season, monkeypatch):
    monkeypatch.setattr(marks, "has_the_ball", lambda team, i, out: int(team.load[i].argmax()))
    assert frozen.ball_calls(season).right.all()
    monkeypatch.setattr(marks, "has_the_ball", lambda team, i, out: int(team.load[i].argmin()))
    assert not frozen.ball_calls(season).right.any()


def test_missing_season_files_cost_the_habits_line_not_the_sheets(offline, monkeypatch, capsys):
    """Only rosters are essential. The rest of the season's tidy files often arrive late."""
    asked = []

    def fetch(folder, seasons, *, refresh=False, kinds):
        asked.append(kinds)
        if "reports" in kinds:
            raise sources.NotYet("not published yet")
        return []

    monkeypatch.setattr(sources, "fetch", fetch)
    assert run.build(DAY, offline / "ledger", clock=lambda: MORNING)["forecast"]["sheets"]
    assert "team habits use past seasons only" in capsys.readouterr().out
    assert asked[:2] == [("rosters",), ("rosters",)]


def test_a_postponed_early_game_does_not_end_the_wait():
    games = pd.DataFrame(
        {
            "tip_utc": pd.to_datetime(["2025-01-08T18:00Z", "2025-01-09T00:00Z"]),
            "postponed": [True, False],
        }
    )
    assert run.first_tip(SimpleNamespace(games=games)) == pd.Timestamp("2025-01-09T00:00Z")
