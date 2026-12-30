"""An append-only record of every forecast. Each entry carries the hash of the one before it.

On its own the chain shows an entry was changed only to someone who kept an earlier hash. The
independent clock comes from the signed attestation GitHub makes of each entry once public.
"""

import hashlib
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

START = "0" * 64
NEEDED = {"day", "previous", "sealed_at", "code", "learned_from", "inputs", "grading", "forecast", "hash"}


class LedgerError(ValueError):
    """The record does not add up."""


def canonical(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()


def fingerprint(entry: dict) -> str:
    return hashlib.sha256(canonical({k: v for k, v in entry.items() if k != "hash"})).hexdigest()


def when(text: str) -> datetime:
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise LedgerError(f"{text}: a time without a zone proves nothing")
    return moment


def entries(folder: Path) -> list[dict]:
    found = []
    for path in sorted(folder.glob("????-??-??.json")):
        entry = json.loads(path.read_text(encoding="utf-8"))
        if not path.stem == entry["day"] == entry["forecast"]["day"]:
            raise LedgerError(f"{path.name}: the file, the entry and the forecast name different days")
        found.append(entry)
    return found


def seal(folder: Path, forecast: dict, record: dict) -> dict | None:
    """Write today's entry. The first sealed forecast of a day stands; a later run changes nothing."""
    folder.mkdir(parents=True, exist_ok=True)
    past = verify(folder)
    if any(entry["day"] == forecast["day"] for entry in past):
        return None
    entry = {
        "day": forecast["day"],
        "previous": past[-1]["hash"] if past else START,
        **record,
        "forecast": forecast,
    }
    entry["hash"] = fingerprint(entry)
    chain([*past, entry])  # an entry that would not verify is never written
    with tempfile.NamedTemporaryFile("w", dir=folder, suffix=".part", delete=False, encoding="utf-8") as file:
        file.write(json.dumps(entry, ensure_ascii=False, allow_nan=False, indent=1) + "\n")
    part = Path(file.name)
    try:
        os.link(part, folder / f"{forecast['day']}.json")  # appears whole or not at all, and never overwrites
    except FileExistsError:
        return None
    finally:
        part.unlink()
    return entry


def verify(folder: Path) -> list[dict]:
    """Recompute every hash and link, and check nothing was sealed after its game began."""
    return chain(entries(folder) if folder.exists() else [])


def chain(seen: list[dict]) -> list[dict]:
    previous, clock, last = START, "", ""
    for entry in seen:
        day = entry["day"]
        if missing := NEEDED - entry.keys():
            raise LedgerError(f"{day}: does not say its {', '.join(sorted(missing))}")
        if entry["previous"] != previous:
            raise LedgerError(f"{day}: does not follow the entry before it")
        if fingerprint(entry) != entry["hash"]:
            raise LedgerError(f"{day}: changed after it was sealed")
        if day <= last or (clock and when(entry["sealed_at"]) <= when(clock)):
            raise LedgerError(f"{day}: out of order with the entry before it")
        late = [
            s["star"] for s in entry["forecast"]["sheets"] if when(s["tip_utc"]) <= when(entry["sealed_at"])
        ]
        if late:
            raise LedgerError(f"{day}: sealed after tip-off for {late[0]}")
        previous, clock, last = entry["hash"], entry["sealed_at"], day
    return seen
