"""One small file says which lock of the accepted answers counts. MOCK records."""

import json

import pytest

from policybench.locked_lists import (
    FILENAME,
    RECEIPT,
    RETIRED,
    REVIEWED,
    LockError,
    Manifest,
    digest,
    read_lock,
    require_approved,
    require_sweep,
)
from policybench.outside_review import APPROVED, reviewed_line
from policybench.strict_records import RecordError
from tests.mock_lock import OLD, MockLock, review


@pytest.fixture
def mock(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    return MockLock(tmp_path)


def test_the_lock_that_counts_names_its_files(mock):
    lock = read_lock(mock.audit)
    manifest = Manifest(lock)
    place = manifest.named(digest(mock.record), "reference_readings.json")
    assert manifest.read(place) == mock.record
    assert Manifest(lock, (mock.work / "FREEZE.json").read_bytes()).pins
    require_sweep(lock, b"the first sweep", OLD)


def test_an_earlier_lock_is_refused(mock):
    """The first lock stays as whole as it was, and a correction's lock replaces it."""
    first = (mock.work / "FREEZE.json").read_bytes()
    mock.record = json.dumps({"engine": OLD, "households": [], "note": "new"}).encode()
    mock.put("FREEZE.first.json", first)
    mock.freeze({"households": {}})
    now = read_lock(mock.audit)
    assert digest(first) != now["freeze_sha256"]
    with pytest.raises(LockError, match="another lock counts"):
        Manifest(now, first)


@pytest.mark.parametrize("raw", [b"{}", b"[]", b"no JSON", b'{"steps": []}'])
def test_a_file_that_is_no_manifest_is_refused(mock, raw):
    lock = {**read_lock(mock.audit), "freeze_sha256": digest(raw)}
    with pytest.raises(LockError, match="isn't a lock's manifest"):
        Manifest(lock, raw)


def test_another_engines_sweep_is_refused(mock):
    """Both engines' sweeps have one form and one set of outputs, so only the sha256 and
    the engine's name tell them apart."""
    lock = read_lock(mock.audit)
    with pytest.raises(LockError, match="isn't policyengine-us 1.2.3's own sweep"):
        require_sweep(lock, b"the newer engine's sweep", OLD)
    with pytest.raises(LockError, match="locked_lists.json says policyengine-us 1.2.3"):
        require_sweep(lock, b"the first sweep", "policyengine-us 1.10.0")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"schema_version": True}, "wrong schema_version"),
        ({"schema_version": 1}, "wrong schema_version"),
        ({"review": {"packet": "~/lock-packet"}}, "wrong review"),
        ({"review": {"packet": "/lock-packet", "job": "mock-lock"}}, "wrong review"),
        ({"review": "approved"}, "wrong review"),
        ({"first_sweep": "computed.csv"}, "wrong first_sweep:"),
        ({"more_runs": None}, "wrong more_runs"),
        ({"more_runs": [{"asked": "~/a.json"}]}, "wrong more_runs"),
        ({"freeze": "/work/FREEZE.json"}, "wrong freeze:"),
        ({"freeze": "~/../FREEZE.json"}, "wrong freeze:"),
        ({"freeze_sha256": "FILL IN"}, "wrong freeze_sha256"),
        ({"worked_out_with": "1.2.3"}, "wrong worked_out_with"),
        ({"first_sweep_sha256": None}, "wrong first_sweep_sha256"),
        ({"note": "one more"}, "needs exactly"),
    ],
)
def test_a_lock_file_in_another_form_is_refused(mock, changes, message):
    mock.lock(**changes)
    with pytest.raises(LockError, match=message):
        read_lock(mock.audit)


def test_a_missing_file_a_changed_one_and_an_unnamed_one_stop(mock):
    lock = read_lock(mock.audit)
    manifest = Manifest(lock)
    with pytest.raises(LockError, match="doesn't name"):
        manifest.read(mock.work / "new/a.json")
    with pytest.raises(LockError, match="names 0 files"):
        manifest.named("0" * 64, "reference_readings.json")
    mock.put("chain/record/reference_readings.json", b"changed since")
    with pytest.raises(LockError, match="isn't as the lock has it"):
        manifest.read(mock.work / "chain/record/reference_readings.json")
    (mock.work / "FREEZE.json").unlink()
    with pytest.raises(LockError, match="isn't at ~/work/FREEZE.json"):
        Manifest(lock)
    text = (mock.audit / FILENAME).read_text()
    twice = '"freeze": "~/work/OTHER.json", "freeze":'
    (mock.audit / FILENAME).write_text(text.replace('"freeze":', twice))
    with pytest.raises(RecordError, match="twice"):
        read_lock(mock.audit)
    (mock.audit / FILENAME).unlink()
    with pytest.raises(LockError, match="nothing says which lock counts"):
        read_lock(mock.audit)


# --- Who approved it --------------------------------------------------------------


@pytest.mark.parametrize("old", RETIRED)
def test_a_lock_whose_lists_were_corrected_since_is_refused_by_name(mock, old):
    """It is as whole as it was, and somebody left it in the file."""
    mock.lock(freeze_sha256=old)
    with pytest.raises(LockError, match="names a lock that no longer counts: it holds"):
        read_lock(mock.audit)


def test_an_outside_reader_approved_this_very_lock(mock):
    lock = read_lock(mock.audit)
    require_approved(lock, rehearsal=False)
    require_approved({**lock, "review": None}, rehearsal=True)
    with pytest.raises(LockError, match="names no outside review of the lock"):
        require_approved({**lock, "review": None}, rehearsal=False)
    # The reader of a lock gives three verdicts, and approves the lock with all of them.
    line = reviewed_line(lock["freeze_sha256"], REVIEWED)
    said = f"{APPROVED}\nFREEZE: APPROVE\nSCORE RUN: APPROVE\n\n{line}\n\nMore.\n"
    review(mock.home, mock.home / "lock-packet", "mock-lock", said)
    require_approved(lock, rehearsal=False)
    said = said.replace("SCORE RUN: APPROVE", "SCORE RUN: REQUEST_CHANGES")
    review(mock.home, mock.home / "lock-packet", "mock-lock", said)
    with pytest.raises(LockError, match="has 'SCORE RUN: REQUEST_CHANGES'"):
        require_approved(lock, rehearsal=False)
    # The report is about another manifest, with this one's sha256 somewhere in it.
    said = (
        f"{APPROVED}\n\n{reviewed_line('0' * 64, REVIEWED)}\n{lock['freeze_sha256']}\n"
    )
    review(mock.home, mock.home / "lock-packet", "mock-lock", said)
    with pytest.raises(LockError, match="has to say once what it approves"):
        require_approved(lock, rehearsal=False)


@pytest.mark.parametrize(
    ("left", "message"),
    [
        ({"engine": "1.10.0"}, "the receipt of ~/work/computed.csv has"),
        ({"first_output_sha256": "0" * 64}, "the receipt of ~/work/computed.csv has"),
        (None, "its receipt computed.csv.draft.json is gone"),
    ],
)
def test_the_older_sweep_is_the_one_that_its_own_run_left_a_receipt_for(
    mock, left, message
):
    """The newer engine's sweep has the same form. A sha256 of it in our own file shows
    nothing: the run of the older engine wrote down what it made."""
    lock, name = read_lock(mock.audit), f"computed.csv{RECEIPT}"
    if left is None:
        (mock.work / name).unlink()
    else:
        held = json.loads((mock.work / name).read_text())
        mock.put(name, json.dumps({**held, **left}).encode())
    with pytest.raises(LockError, match=message):
        require_approved(lock, rehearsal=True)


def test_a_sweep_that_changed_since_its_receipt_stops(mock):
    lock = read_lock(mock.audit)
    mock.put("computed.csv", b"the newer engine's sweep")
    with pytest.raises(LockError, match="own first sweep, and the receipt"):
        require_approved(lock, rehearsal=True)
    given = {**lock, "first_sweep_sha256": digest(b"the newer engine's sweep")}
    with pytest.raises(LockError, match="own first sweep, and the receipt"):
        require_approved(given, rehearsal=True)
