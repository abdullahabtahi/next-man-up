import json

import pytest

from nextman import ledger


def day(date, tip="23:00", at="14:00"):
    sheet = {"star": "Man", "tip_utc": f"{date}T{tip}:00+00:00"}
    return {"day": date, "sheets": [sheet]}, record(f"{date}T{at}:00+00:00")


def record(sealed_at):
    return {"sealed_at": sealed_at, "code": "c", "learned_from": {}, "inputs": [], "grading": "g"}


@pytest.fixture
def chain(tmp_path):
    for date in ("2026-12-29", "2026-12-30", "2026-12-31"):
        assert ledger.seal(tmp_path, *day(date))
    return tmp_path


def rewrite(folder, date, change):
    path = folder / f"{date}.json"
    entry = json.loads(path.read_text())
    change(entry)
    path.write_text(json.dumps(entry))


def test_an_honest_chain_verifies(chain):
    assert [e["day"] for e in ledger.verify(chain)] == ["2026-12-29", "2026-12-30", "2026-12-31"]


def test_the_first_sealed_forecast_stands(chain):
    before = (chain / "2026-12-31.json").read_text()
    assert ledger.seal(chain, *day("2026-12-31", at="15:00")) is None
    assert (chain / "2026-12-31.json").read_text() == before


def test_editing_a_forecast_is_caught(chain):
    rewrite(chain, "2026-12-30", lambda e: e["forecast"]["sheets"][0].update(star="Other"))
    with pytest.raises(ledger.LedgerError, match="changed after"):
        ledger.verify(chain)


def test_editing_and_resealing_one_day_breaks_the_next_link(chain):
    def forge(entry):
        entry["forecast"]["sheets"][0]["star"] = "Other"
        entry["hash"] = ledger.fingerprint(entry)

    rewrite(chain, "2026-12-30", forge)
    with pytest.raises(ledger.LedgerError, match="2026-12-31: does not follow"):
        ledger.verify(chain)


def test_removing_a_day_is_caught(chain):
    (chain / "2026-12-30.json").unlink()
    with pytest.raises(ledger.LedgerError, match="does not follow"):
        ledger.verify(chain)


def test_a_forecast_is_never_sealed_after_tip(tmp_path):
    with pytest.raises(ledger.LedgerError, match="sealed after tip-off"):
        ledger.seal(tmp_path, *day("2026-12-29", tip="13:00"))
    assert list(tmp_path.iterdir()) == []


def test_a_clock_set_back_or_a_renamed_file_is_caught(chain):
    forecast, _ = day("2027-01-01")
    with pytest.raises(ledger.LedgerError, match="out of order"):
        ledger.seal(chain, forecast, record("2026-12-30T10:00:00+00:00"))
    (chain / "2026-12-31.json").rename(chain / "2027-01-02.json")
    with pytest.raises(ledger.LedgerError, match="different days"):
        ledger.verify(chain)


def test_days_cannot_be_added_behind_the_chain(chain):
    with pytest.raises(ledger.LedgerError, match="out of order"):
        ledger.seal(chain, *day("2026-12-01"))


def test_an_entry_must_say_what_made_it_and_when_with_a_zone(tmp_path):
    forecast, made = day("2026-12-29")
    for part in ("code", "inputs", "learned_from", "grading"):
        with pytest.raises(ledger.LedgerError, match=part):
            ledger.seal(tmp_path, forecast, {k: v for k, v in made.items() if k != part})
    with pytest.raises(ledger.LedgerError, match="without a zone"):
        ledger.seal(tmp_path, forecast, record("2026-12-29T14:00:00"))
    assert not list(tmp_path.glob("*.json"))
