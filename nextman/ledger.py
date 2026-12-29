"""An append-only record of every forecast. Each entry carries the hash of the one before it.

On its own the chain shows an entry was changed only to someone who kept an earlier hash. The
independent clock comes from the signed attestation GitHub makes of each entry once public.
"""

import hashlib
import json
from datetime import datetime
from pathlib import Path

START = "0" * 64


class LedgerError(ValueError):
    """The record does not add up."""


def canonical(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()


def fingerprint(entry: dict) -> str:
    return hashlib.sha256(canonical({k: v for k, v in entry.items() if k != "hash"})).hexdigest()


def when(text: str) -> datetime:
    return datetime.fromisoformat(text)


def entries(folder: Path) -> list[dict]:
    return [json.loads(path.read_text()) for path in sorted(folder.glob("????-??-??.json"))]


def seal(folder: Path, forecast: dict, record: dict) -> dict | None:
    """Write today's entry. The first sealed forecast of a day stands; a later run changes nothing."""
    folder.mkdir(parents=True, exist_ok=True)
    past = verify(folder)
    if any(entry["day"] == forecast["day"] for entry in past):
        return None
    if past and past[-1]["day"] > forecast["day"]:
        raise LedgerError(f"cannot seal {forecast['day']} after {past[-1]['day']}")
    entry = {
        "day": forecast["day"],
        "previous": past[-1]["hash"] if past else START,
        **record,
        "forecast": forecast,
    }
    entry["hash"] = fingerprint(entry)
    with (folder / f"{forecast['day']}.json").open("x", encoding="utf-8") as file:  # never overwrites
        file.write(json.dumps(entry, ensure_ascii=False, allow_nan=False, indent=1) + "\n")
    return entry


def verify(folder: Path) -> list[dict]:
    """Recompute every hash and link, and check nothing was sealed after its game began."""
    previous, seen = START, entries(folder) if folder.exists() else []
    for entry in seen:
        day = entry["day"]
        if entry["previous"] != previous:
            raise LedgerError(f"{day}: does not follow the entry before it")
        if fingerprint(entry) != entry["hash"]:
            raise LedgerError(f"{day}: changed after it was sealed")
        late = [
            s["star"] for s in entry["forecast"]["sheets"] if when(s["tip_utc"]) <= when(entry["sealed_at"])
        ]
        if late:
            raise LedgerError(f"{day}: sealed after tip-off for {late[0]}")
        previous = entry["hash"]
    return seen
