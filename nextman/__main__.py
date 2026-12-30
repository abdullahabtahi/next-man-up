"""The daily job, one word at a time.

build    fetch today's data, forecast every game and seal it (does nothing if today is already sealed)
score    grade past sheets and write the files the site reads
verify   recompute every hash in the ledger
freeze   relearn from finished seasons and measure the evidence again (once a year)
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from nextman import frozen, habits, ledger, live, replays, score, sources, tonight
from nextman.contracts import ContractError
from nextman.history import load_season

ROOT = Path(__file__).parents[1]
CACHE, LEDGER, SITE = ROOT / ".cache", ROOT / "ledger", ROOT / "site" / "data"
WAIT = 75  # exit code: nothing is wrong, the data is simply not there yet
PATIENCE = pd.Timedelta(hours=2)  # wait for late box scores until this long before the first tip
Clock = Callable[[], pd.Timestamp]


def say(text: str) -> None:
    sys.stdout.write(text + "\n")


def season_of(day: str) -> int:
    date = pd.Timestamp(day)
    return date.year + (date.month >= 8)


def write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )


def commit() -> str:
    found = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)  # noqa: S607
    return found.stdout.strip() or "unknown"


def with_this_season(
    answered: pd.DataFrame, season: int, *, refresh: bool
) -> tuple[pd.DataFrame, list[sources.Source]]:
    """Teams change habits, so add this season's settled cases. Useful, never needed: a late or missing
    file must not cost anyone tonight's sheets."""
    try:
        used = sources.fetch(CACHE, [season], refresh=refresh, kinds=("reports", "schedule", "logs"))
        recent = habits.with_answers(load_season(CACHE, season))
    except (OSError, ContractError, sources.SourceError) as problem:
        say(f"team habits use past seasons only: {problem}")
        return answered, []
    return pd.concat([answered, recent], ignore_index=True), used


def first_tip(slate: live.Slate) -> pd.Timestamp:
    """A postponed game starts no clock."""
    return slate.games.tip_utc[~slate.games.postponed].min()


def right_now() -> pd.Timestamp:
    return pd.Timestamp(datetime.now(UTC).replace(microsecond=0))


def build(day: str, folder: Path = LEDGER, *, clock: Clock = right_now, refresh: bool = True) -> dict | None:
    """Fetch, forecast and seal one day. None if that day is already sealed."""
    if any(entry["day"] == day for entry in ledger.verify(folder)):
        say(f"{day} is already sealed")
        return None
    season = season_of(day)
    used = sources.fetch_daily(CACHE, season, day, refresh=refresh)
    used += sources.fetch(CACHE, [season - 1], kinds=("rosters",))
    used += sources.fetch(CACHE, [season], refresh=refresh, kinds=("rosters",))
    slate = live.load_slate(CACHE, season, day)
    if (behind := tonight.waiting(slate)) and clock() < first_tip(slate) - PATIENCE:
        raise sources.NotYet(f"last box score missing or partial: {', '.join(behind)}")
    models, answered, hashes = frozen.load()
    answered, extra = with_this_season(answered, season, refresh=refresh)
    forecast = tonight.build(slate, models, answered)
    sealed_at = clock()  # read last, so the stamp is never earlier than the forecast
    forecast["sheets"], late = tonight.started(forecast["sheets"], sealed_at)
    forecast["skipped"] += late
    record = {
        "sealed_at": sealed_at.isoformat(),
        "code": commit(),
        "learned_from": {"seasons": list(models.seasons), **hashes},
        "inputs": sources.as_records(used + extra),
        "grading": tonight.GRADING,
    }
    entry = ledger.seal(folder, forecast, record)
    if entry is None:
        say(f"{day} was sealed by another run")
        return None
    count = f"{len(forecast['sheets'])} sheets, {len(forecast['skipped'])} skipped"
    say(f"{day}: {count}, sealed {entry['hash'][:12]}")
    return entry


def publish(day: str, folder: Path = LEDGER, site: Path = SITE) -> dict:
    """Write what the site reads: the newest sealed day, the scorecard and the evidence."""
    past = ledger.verify(folder)
    seasons = {season_of(day), *(season_of(entry["day"]) for entry in past)}
    logs = pd.concat([live.box_scores(CACHE, year) for year in sorted(seasons)], ignore_index=True)
    card = score.scorecard(past, logs)
    newest = past[-1] if past else None
    write(site / "tonight.json", None if newest is None else {
        **newest["forecast"], "sealed_at": newest["sealed_at"], "hash": newest["hash"]})  # fmt: skip
    write(site / "score.json", {k: v for k, v in card.items() if k != "grades"})
    write(site / "season.json", score.finished(past, card, logs))
    write(site / "evidence.json", json.loads((frozen.DATA / "evidence.json").read_text()))
    say(f"graded {card['graded']} of {card['sheets']} sheets, {card['waiting']} waiting")
    return card


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="nextman", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("job", choices=["freeze", "build", "score", "verify"])
    parser.add_argument("--day", help="slate date in US Eastern time, YYYY-MM-DD (default: today)")
    args = parser.parse_args(argv)
    day = args.day or f"{right_now().tz_convert(ZoneInfo('America/New_York')):%Y-%m-%d}"
    try:
        if args.job == "freeze":
            sources.fetch(CACHE, [*frozen.TRAIN, frozen.TRAIN[-1] + 1])
            found = frozen.freeze(CACHE)
            write(SITE / "replays.json", replays.build(CACHE))
            say(f"{found['all']['sheets']} past sheets, worst gap {found['all']['worst_gap']}")
        elif args.job == "build":
            build(day, LEDGER)
        elif args.job == "score":
            for year in {season_of(day), *(season_of(entry["day"]) for entry in ledger.verify(LEDGER))}:
                try:
                    sources.fetch_daily(CACHE, year, day, kinds=("logs",))
                except sources.NotYet:
                    say(f"no box scores for {year} yet")  # normal before a season starts
            publish(day, LEDGER, SITE)
        else:
            say(f"{len(ledger.verify(LEDGER))} sealed days, chain intact")
    except sources.NotYet as wait:
        say(f"waiting: {wait}")
        return WAIT
    except (sources.SourceError, ContractError, ledger.LedgerError) as problem:
        sys.stderr.write(f"stopped: {problem}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
