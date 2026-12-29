import json

import pytest

from nextman import ledger


def day(date, tip="23:00", at="14:00"):
    sheet = {"star": "Man", "tip_utc": f"{date}T{tip}:00+00:00"}
    return {"day": date, "sheets": [sheet]}, {"sealed_at": f"{date}T{at}:00+00:00"}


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


def test_a_forecast_sealed_after_tip_is_refused_by_the_check(tmp_path):
    ledger.seal(tmp_path, *day("2026-12-29", tip="13:00"))
    with pytest.raises(ledger.LedgerError, match="sealed after tip-off"):
        ledger.verify(tmp_path)


def test_days_cannot_be_added_behind_the_chain(chain):
    with pytest.raises(ledger.LedgerError, match="cannot seal"):
        ledger.seal(chain, *day("2026-12-01"))
