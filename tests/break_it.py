"""Put known mistakes back into a scratch copy, one at a time, and check that a test catches each.

Run by hand after changing the pipeline: uv run python tests/break_it.py
"""

import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parents[1]
EVENING = "pd.Timedelta(hours=23)"
# what goes wrong, file, the right code, the wrong code
MISTAKES = [
    ("slate-day box used", "live", "logs[logs.date < when]", "logs[logs.date <= when]"),
    ("partial box accepted", "live", "whole.get((game, team), False)", "(game, team) in whole.index"),
    ("postponed counted as played", "live", "calendar = games[~games.postponed | games.game.isin(played)]", "calendar = games"),
    ("a report may only name teams playing", "live", "{*games.home_name, *games.away_name}", "{*tonight.home_name, *tonight.away_name}"),
    ("unfiled team not marked", "live", "frozenset(unreported)", "frozenset()"),
    ("yesterday report accepted", "live", "rows[\"at\"].max() < day", "False"),
    ("guesses between two men", "live", "return close[0] if len(close) == 1 else None", "return close[0] if close else None"),
    ("short names guessed", "live", "short >= 3", "short >= 1"),
    ("half box graded", "live", "return box[whole.loc[", "return box if len(box) else box[whole.loc["),
    ("star need not have played", "tonight", "(recent.last > 0)", "(recent.last >= 0)"),
    ("traded man still listed", "tonight", "| ~here", ""),
    ("missing box ignored", "tonight", "if name in behind:", "if False:"),
    ("star not out", "tonight", "gone[star] = True", "pass"),
    ("lower sanity band", "tonight", "0.08 <=", "0.0 <="),
    ("late games kept", "tonight", "<= now}", "< now - pd.Timedelta(hours=5)}"),
    ("reported inverted", "tonight", "\"reported\": team.team not in", "\"reported\": team.team in"),
    ("eligibility 5", "features", "(recent.usual >= 10))", "(recent.usual >= 5))"),
    ("position inverted", "features", "position == position[k]", "position != position[k]"),
    ("without needs 1", "features", "games.sum() >= 2", "games.sum() >= 1"),
    ("new_all counts all", "features", "usual[new].sum()", "usual[out].sum()"),
    ("new ignores last", "features", "new = out & (recent.last > 0)", "new = out"),
    ("training sees final report", "features", "early = np.array([known", "early = np.array([final"),
    ("training cutoff", "features", "midnight(season.reports)", "season.reports.tip"),
    ("past guard", "marks", ".sum() < 3", ".sum() < 0"),
    ("ball lead", "marks", ">= CLEAR_LEAD", ">= 0"),
    ("before star joined", "marks", "np.arange(first[0], i)", "np.arange(0, i)"),
    ("minutes learn from absent", "model", "frame[frame.actual > 0]", "frame"),
    ("backtest leaks season", "model", "if year < season", "if year <= season"),
    ("top four in evidence", "model", "night.nlargest(3", "night.nlargest(4"),
    ("top four graded", "score", "order[:3]", "order[:4]"),
    ("moved game graded", "score", "box.day.iloc[0] != entry[\"day\"]", "False"),
    ("graded though he played", "score", "if star > 0", "if star > 99"),
    ("ball always right", "score", ">= float(box.load.max())", ">= 0"),
    ("one-regular split", "frozen", "outs.regulars_out == 1", "outs.regulars_out >= 1"),
    ("ball when played", "frozen", "recent.right[recent.played]", "recent.right"),
    ("crossed-out selection", "frozen", ">= 5 and row.actual", ">= 0 and row.actual"),
    ("sealed_at constant", "__main__", "sealed_at = clock()  #", "sealed_at = pd.Timestamp(\"2025-01-08T14:00:00Z\")  #"),
    ("never waits", "__main__", "- PATIENCE", "- pd.Timedelta(days=9)"),
    ("late seal ok", "ledger", "when(s[\"tip_utc\"]) <= when(entry[\"sealed_at\"])", "False"),
    ("order", "ledger", "if day <= last or (clock and when(entry[\"sealed_at\"]) <= when(clock)):", "if False:"),
    ("tamper", "ledger", "if fingerprint(entry) != entry[\"hash\"]:", "if False:"),
    ("never refreshes", "sources", "if refresh or not path.exists():", "if not path.exists():"),
    ("graded against his last game", "tonight", "\"exact\": round(float(recent.usual[k]), 3)", "\"exact\": round(float(recent.last[k]), 3)"),
    ("overtime hides a missing man", "live", "totals <= GAP", "totals <= 99"),
    ("moved game stops the night", "live", "set(rows.team) - league", "set(rows.team) - set(sides.team_name)"),
    ("half a box counts as whole", "live", "FULL = 230", "FULL = 100"),
    ("last night's box not checked", "live", "(before.date < slate.day)", "(before.date < slate.day - pd.Timedelta(days=2))"),
    ("morning report hides a missing one", "live", "pd.Timedelta(minutes=30)", "pd.Timedelta(hours=12)"),
    ("training cutoff at 8am", "history", "pd.Timedelta(minutes=30)", "pd.Timedelta(hours=8)"),
    ("last season never graded", "__main__", "{season_of(day), *(season_of(entry[\"day\"]) for entry in past)}", "{season_of(day)}"),
    ("every ball call right in the card", "score", "\"ball_right\": int(sum(balls))", "\"ball_right\": len(balls)"),
    ("past games looked up backwards", "tonight", "marks.past_without(team, i, star, int(k))", "marks.past_without(team, i, int(k), star)"),
    ("no upper range", "tonight", "\"hi\": round(g.high)", "\"hi\": round(g.minutes)"),
    ("lower range too high", "model", "quantile=0.1)", "quantile=0.4)"),
    ("ball evidence always right", "frozen", "float(team.load[i, man]) == top", "True"),
    ("free throws ignored", "history", "0.44 * free_throws", "0 * free_throws"),
    ("late games vanish unexplained", "__main__", "    forecast[\"skipped\"] += late\n", ""),
]  # fmt: skip


def broken(folder: Path, edits: list[tuple[str, str, str]]) -> str:
    """Name the first test that fails with these edits, or say that none did."""
    for part in ("nextman", "tests", "ledger"):
        shutil.copytree(ROOT / part, folder / part, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "pyproject.toml", folder)
    for part in ("data", "site"):
        (folder / part).symlink_to(ROOT / part)
    for file, right, wrong in edits:
        path = folder / "nextman" / f"{file}.py"
        code = path.read_text()
        if right not in code:
            return "NOT FOUND: update this list"
        path.write_text(code.replace(right, wrong))
    command = [sys.executable, "-m", "pytest", "-x", "-p", "no:cacheprovider", "--no-cov"]
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "OMP_NUM_THREADS": "1"}
    ran = subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True)  # noqa: S603
    failed = [
        line.split("::")[-1].split(" ")[0] for line in ran.stdout.splitlines() if line.startswith("FAILED")
    ]
    return f"caught by {failed[0]}" if failed else "MISSED"


def main() -> int:
    wanted = sys.argv[1:]  # name some to run only those
    cases = [(name, [(file, right, wrong)]) for name, file, right, wrong in MISTAKES]
    # Evening news is blocked twice, so both locks must be opened to see the test fail.
    cases.append(("evening news reaches the forecast", [
        ("live", "pd.Timedelta(minutes=30)", EVENING),
        ("tonight", "pd.Timedelta(minutes=30)", EVENING),
    ]))  # fmt: skip
    cases = [case for case in cases if not wanted or case[0] in wanted]
    with tempfile.TemporaryDirectory() as scratch, ThreadPoolExecutor(6) as pool:
        folders = [Path(scratch) / str(i) for i in range(len(cases))]
        for folder in folders:
            folder.mkdir()
        results = list(pool.map(broken, folders, [edits for _, edits in cases]))
    for (name, _), result in zip(cases, results, strict=True):
        sys.stdout.write(f"{name:36s} {result}\n")
    return int(any(not r.startswith("caught") for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
