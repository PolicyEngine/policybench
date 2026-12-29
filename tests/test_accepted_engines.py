"""The accepted answers may come from an earlier engine than the references only once
every reading behind them ran again on the references' own, and gave the same amounts to
the last digit. The file that says so is made from the engines' own results, and checked
against them and the lock. MOCK records throughout."""

import importlib.util
import json
from itertools import product
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench.accepted_engines import (
    FILENAME,
    AcceptedEnginesError,
    accepted_engines,
    check_again,
    compared,
    comparison_text,
    form_problems,
    said,
)
from policybench.engine_readings import (
    asks,
    expected_readings,
    locked_runs,
    reading,
)
from policybench.locked_lists import Manifest, digest, read_lock
from policybench.strict_records import RecordError
from tests.mock_lock import (
    AMOUNTS,
    NEW,
    OLD,
    OUTPUTS,
    PAID,
    TOWN,
    MockLock,
    packed,
    result,
    stamp,
    table,
)


class Mock(MockLock):
    def write(self, check=None, **changes) -> dict:
        """The comparison in the audit folder, as the script writes it."""
        check = {**(check or self.compare()), **changes}
        (self.audit / FILENAME).write_text(comparison_text(check))
        return check

    def compare(self) -> dict:
        lock = read_lock(self.audit)
        return compared(lock, self.record, NEW, self.results(), rehearsal=False)[0]

    def light(self, engine=NEW, rehearsal=False) -> dict:
        return accepted_engines(self.audit, self.record, engine, rehearsal=rehearsal)

    def whole(self, references=None) -> None:
        check_again(self.audit, self.record, references or {}, rehearsal=False)


@pytest.fixture
def mock(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    return Mock(tmp_path)


def test_one_engine_needs_no_second_run(mock):
    found = mock.light(OLD)
    assert found == {"engine_version": OLD}
    assert said(found) == "worked out with policyengine-us 1.2.3"
    mock.write()
    # A file about another engine would speak of another release.
    with pytest.raises(AcceptedEnginesError, match="take it out"):
        mock.light(OLD)


def test_two_engines_are_both_said_once_every_reading_ran_again(mock):
    check = mock.write()
    assert (check["amounts"], check["largest_difference"]) == (9, 0.0)
    assert [len(entries) for entries in check["readings"].values()] == [3]
    found = mock.light()
    held = (mock.audit / FILENAME).read_bytes()
    again = {"engine_version": NEW, "readings": 3, "sha256": digest(held)}
    assert found == {"engine_version": OLD, "run_again": again}
    assert said(found) == (
        "worked out with policyengine-us 1.2.3 and run again on 1.10.0 with the same "
        "results"
    )
    mock.whole()


def test_the_readings_follow_from_the_lists_alone(mock):
    """The table has four combinations. Two differ only in a fact that no engine ran on,
    so there are three readings, and the fourth way to read the facts isn't one."""
    manifest = Manifest(read_lock(mock.audit))
    wanted = expected_readings(manifest, digest(mock.record), locked_runs(manifest))
    assert len(wanted) == 3 and {household for household, _ in wanted} == {"001"}


# --- The file by itself -------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        (
            {"largest_difference": 0.01},
            "largest_difference is 0.01, and it has to be 0",
        ),
        ({"largest_difference": 1e-9}, "it has to be 0"),
        ({"largest_difference": False}, "it has to be 0"),
        ({"readings": {}}, "it has no reading"),
        ({"readings": {"001": {}}}, "household 001 has no reading"),
        ({"readings": {"001": {"0" * 16: ["0" * 64]}}}, "needs a sha256 per engine"),
        ({"readings": {"001": {"one": ["0" * 64] * 2}}}, "needs a sha256 per engine"),
        ({"amounts": 2}, "amounts is 2, for 3 readings"),
        ({"amounts": True}, "amounts is True"),
        ({"schema_version": True}, "schema_version isn't 3"),
        ({"schema_version": 2}, "schema_version isn't 3"),
        ({"rehearsal": True}, "says rehearsal True, and release.json doesn't"),
        ({"rehearsal": 0}, "says rehearsal 0"),
        ({"freeze_sha256": "1" * 64}, "freeze_sha256 is 1111"),
        ({"reference_readings_sha256": "1" * 64}, "reference_readings_sha256 is 1111"),
        ({"freeze_sha256": "unknown"}, "freeze_sha256 isn't a sha256"),
        ({"run_again_on": "1.10.0"}, "run_again_on isn't an engine"),
        ({"run_again_on": OLD}, "both runs are on one engine"),
        ({"results": {OLD: [], NEW: []}}, "results needs a list of files"),
        ({"results": []}, "results name no file"),
        ({"results": [{}]}, "results needs a list of files"),
        ({"note": "all the same"}, "needs exactly"),
    ],
)
def test_a_file_in_another_form_or_about_something_else_stops(mock, changes, message):
    mock.write(**changes)
    with pytest.raises(AcceptedEnginesError, match=message):
        mock.light()


def test_a_summary_that_nothing_backs_stops(mock):
    """What the file was before: a count of readings, the same count, and a digest that
    nobody can look up."""
    summary = {
        "schema_version": 1,
        "rehearsal": False,
        "reference_readings_sha256": digest(mock.record),
        "worked_out_with": OLD,
        "run_again_on": NEW,
        "readings": 1,
        "same": 1,
        "largest_difference": 0.0,
        "finished_at_utc": "2026-01-02T03:04:05Z",
        "results_sha256": "0" * 64,
    }
    (mock.audit / FILENAME).write_text(json.dumps(summary))
    with pytest.raises(AcceptedEnginesError, match="needs exactly"):
        mock.light()


def test_another_engine_or_record_needs_its_own_run(mock):
    with pytest.raises(AcceptedEnginesError, match="run every reading again on that"):
        mock.light()
    mock.write()
    with pytest.raises(AcceptedEnginesError, match="run_again_on is"):
        mock.light("policyengine-us 1.10.1")
    with pytest.raises(AcceptedEnginesError, match="says rehearsal False"):
        mock.light(rehearsal=True)
    text = (mock.audit / FILENAME).read_text()
    (mock.audit / FILENAME).write_text(
        text.replace('"amounts"', '"amounts": 9, "amounts"')
    )
    with pytest.raises(RecordError, match="twice"):
        mock.light()
    mock.write()
    (mock.audit / "locked_lists.json").unlink()
    with pytest.raises(AcceptedEnginesError, match="nothing says which lock counts"):
        mock.light()


@pytest.mark.parametrize("named", [None, "", "1.2.3", 5, "policyengine-us latest"])
def test_a_record_has_to_name_its_engine(mock, named):
    raw = json.dumps({"engine": named, "households": []}).encode()
    with pytest.raises(AcceptedEnginesError, match="which engine they were worked out"):
        accepted_engines(mock.audit, raw, NEW, rehearsal=False)


# --- The file against the lock and the results ---------------------------------


@pytest.mark.parametrize("place", sorted(product(AMOUNTS, range(3))))
@pytest.mark.parametrize("by", [1e-9, 0.01, 5.0])
def test_one_amount_that_moves_on_the_newer_engine_stops(mock, place, by):
    """Every amount of every reading counts, the workings with the answers, however
    small the move is."""
    combination, output = place
    moved = {key: list(values) for key, values in AMOUNTS.items()}
    moved[combination][output] += by
    mock.put("new/a.json.gz", packed(result("1.10.0", moved)))
    check = mock.write()
    assert check["largest_difference"] > 0
    with pytest.raises(AcceptedEnginesError, match="1 of 3 readings moved"):
        mock.light()
    # Its digests and its difference put right by hand, it isn't what the results give.
    clean = {**check, "largest_difference": 0.0}
    clean["readings"] = {
        "001": {name: [old, old] for name, (old, _) in check["readings"]["001"].items()}
    }
    mock.write(clean)
    mock.light()
    with pytest.raises(
        AcceptedEnginesError, match="isn't what the lock and the results"
    ):
        mock.whole()


def test_a_reading_left_out_or_made_up_stops(mock):
    check = mock.write()
    readings = dict(check["readings"]["001"])
    name, pair = readings.popitem()
    mock.write({**check, "readings": {"001": readings}, "amounts": 6})
    mock.light()
    with pytest.raises(
        AcceptedEnginesError, match="it lacks 1 readings that the lists"
    ):
        mock.whole()
    more = {"001": {**readings, name: pair, "f" * 16: pair}}
    mock.write({**check, "readings": more})
    with pytest.raises(AcceptedEnginesError, match="has 1 others"):
        mock.whole()


def test_a_reading_that_did_not_run_stops(mock):
    """The newer engine's file lacks one of the three, or has the one that the lists
    don't take instead."""
    some = dict(AMOUNTS)
    some[1, 0] = some.pop((1, 1))
    mock.put("new/a.json.gz", packed(result("1.10.0", some)))
    lock = read_lock(mock.audit)
    with pytest.raises(ValueError, match="1 of 3 readings have no result on 1.10.0"):
        compared(lock, mock.record, NEW, mock.results(), rehearsal=False)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"stamp": stamp("1.2.3")}, "comes from 1.2.3, not 1.10.0"),
        ({"failed": ["001"]}, "something in it failed"),
        ({"households": {}}, "other households than were asked for"),
    ],
)
def test_a_result_of_another_run_stops(mock, change, message):
    mock.put("new/a.json.gz", packed(result("1.10.0", **change)))
    with pytest.raises(ValueError, match=message):
        mock.compare()


RULE, OTHER = "a" * 64, "b" * 64
RIGHT = {"state_credit": RULE}


@pytest.mark.parametrize(
    ("lists", "newer"),
    [
        (RIGHT, None),
        (RIGHT, {}),
        (RIGHT, {**RIGHT, "one_more": RULE}),
        (RIGHT, {"state_credit": OTHER}),
        (RIGHT, {"another_name": RULE}),
        (None, RIGHT),
    ],
)
def test_a_run_with_other_corrections_is_another_reading(mock, lists, newer):
    """The amounts are the same throughout. Without the lists' corrections, with one
    more or with another version of one, a run doesn't stand for theirs."""
    mock.put("shown/a.json.gz", packed(result("1.2.3", corrections=lists)))
    mock.put("new/a.json.gz", packed(result("1.10.0", corrections=newer)))
    mock.freeze(table())
    with pytest.raises(ValueError, match="3 of 3 readings have no result on 1.10.0"):
        mock.compare()
    mock.put("new/a.json.gz", packed(result("1.10.0", corrections=lists)))
    assert mock.write()["amounts"] == 9
    mock.whole()


def test_a_comparison_stops_once_a_run_without_the_corrections_takes_its_place(mock):
    mock.put("shown/a.json.gz", packed(result("1.2.3", corrections=RIGHT)))
    mock.put("new/a.json.gz", packed(result("1.10.0", corrections=RIGHT)))
    mock.freeze(table())
    check = mock.write()
    mock.put("new/a.json.gz", packed(result("1.10.0")))
    mock.write({**check, "results": mock.results()})
    with pytest.raises(AcceptedEnginesError, match="3 of 3 readings have no result"):
        mock.whole()


def test_an_older_run_without_the_corrections_does_not_get_in_the_way(mock):
    """The new engine ran on the household before the law was put right on it, and gave
    other amounts. Both runs can stand in the comparison: one counts."""
    mock.put("shown/a.json.gz", packed(result("1.2.3", corrections=RIGHT)))
    mock.freeze(table())
    before = {key: [1.0, *values[1:]] for key, values in AMOUNTS.items()}
    mock.put("new/a.json.gz", packed(result("1.10.0", before)))
    old = mock.results()
    mock.put("new/b.json", (mock.work / "new/a.json").read_bytes())
    mock.put("new/b.json.gz", packed(result("1.10.0", corrections=RIGHT)))
    both, lock = [*old, mock.entry("new/b")], read_lock(mock.audit)
    check, moves, _ = compared(lock, mock.record, NEW, both, rehearsal=False)
    assert not moves and check["amounts"] == 9
    with pytest.raises(ValueError, match="3 of 3 readings have no result"):
        compared(lock, mock.record, NEW, old, rehearsal=False)


def test_a_file_of_several_runs_gives_each_household_its_own_stamp(mock):
    """One household was run again with the law put right, and its new results stand in
    the file of the first run."""

    def mixed(version: str, own: dict) -> bytes:
        return packed(result(version, corrected={"001": {"stamp": own}}))

    mock.put("shown/a.json.gz", mixed("1.2.3", stamp("1.2.3", RIGHT)))
    mock.freeze(table())
    with pytest.raises(ValueError, match="3 of 3 readings have no result"):
        mock.compare()
    mock.put("new/a.json.gz", packed(result("1.10.0", corrections=RIGHT)))
    mock.write()
    mock.whole()
    mock.put("new/a.json.gz", mixed("1.10.0", stamp("1.2.3", RIGHT)))
    with pytest.raises(ValueError, match="comes from 1.2.3, not 1.10.0"):
        mock.compare()


def test_a_lock_with_two_kinds_of_run_for_a_household_stops(mock):
    mock.put("shown/b.json", json.dumps(mock.asked).encode())
    mock.put("shown/b.json.gz", packed(result("1.2.3", corrections=RIGHT)))
    mock.freeze(table())
    with pytest.raises(ValueError, match="household 001 with corrections and without"):
        mock.compare()


@pytest.mark.parametrize("held", [["state_credit"], {"state_credit": "new"}, "rule"])
def test_corrections_need_a_sha256_each(mock, held):
    mock.put("new/a.json.gz", packed(result("1.10.0", corrections=held)))
    with pytest.raises(ValueError, match="001: its corrections need a sha256 each"):
        mock.compare()


# --- Which run a result comes from ---------------------------------------------------


def test_a_result_fits_the_request_that_it_was_made_from_alone(mock):
    """The request has another amount than the engine was asked for, and everything
    else about the two files is right."""
    asked = json.loads((mock.work / "new/a.json").read_text())
    asked["001#first"]["facts"][1]["states"][0]["ops"][0][3] += 777
    mock.put("new/a.json", json.dumps(asked).encode())
    with pytest.raises(ValueError, match="001#first wasn't worked out from what this"):
        mock.compare()


def test_a_stamp_that_was_changed_afterwards_does_not_fit_its_results(mock):
    doc = result("1.10.0")
    doc["stamp"]["key_sha256"] = "0" * 64
    mock.put("new/a.json.gz", packed(doc))
    with pytest.raises(ValueError, match="made in another way .*key_sha256"):
        mock.compare()
    doc = result("1.10.0")
    doc["stamp"]["note"] = "MOCK: one more word"
    mock.put("new/a.json.gz", packed(doc))
    with pytest.raises(ValueError, match="or not in the run that its stamp names"):
        mock.compare()


@pytest.mark.parametrize(
    "name",
    ["key", "builder", "states", "script", "repo_commit", "added", "held"],
)
def test_a_run_made_another_way_than_the_locks_results_stops(mock, name):
    """On another key, with another builder, other conventions or another script. The
    results fit their own stamp and give the same amounts."""
    values = {"repo_commit": "1" * 40, "added": {"a table": "0" * 64}, "held": 7}
    field = name if name in values else f"{name}_sha256"
    other = stamp("1.10.0", **{field: values.get(name, "0" * 64)})
    mock.put("new/a.json.gz", packed(result("1.10.0", stamp=other)))
    with pytest.raises(ValueError, match=f"made in another way .*: {field}"):
        mock.compare()


def test_a_lock_whose_results_do_not_say_how_they_were_made_stops(mock):
    mock.put(
        "shown/a.json.gz", packed(result("1.2.3", stamp=stamp("1.2.3", held=None)))
    )
    mock.pin()
    with pytest.raises(ValueError, match="1 kinds of run, or don't say"):
        mock.compare()
    mock.put("shown/a.json.gz", packed(result("1.2.3")))
    other = stamp("1.2.3", builder_sha256="0" * 64)
    mock.put("shown/b.json", json.dumps(mock.asked).encode())
    mock.put("shown/b.json.gz", packed(result("1.2.3", stamp=other)))
    mock.pin()
    with pytest.raises(ValueError, match="2 kinds of run"):
        mock.compare()


def test_the_lists_engine_is_taken_from_the_lock_alone(mock):
    """An answer and a working are gone from the later engine's results. The older one's
    can't lose them too: its files are the lock's, and the comparison can't name any."""
    short = {key: values[:1] for key, values in AMOUNTS.items()}
    mock.put("new/a.json.gz", packed(result("1.10.0", short, OUTPUTS[:1])))
    mock.put("new/old.json", (mock.work / "new/a.json").read_bytes())
    mock.put("new/old.json.gz", packed(result("1.2.3", short, OUTPUTS[:1])))
    with pytest.raises(ValueError, match="other amounts on the two engines"):
        mock.compare()
    lock, both = read_lock(mock.audit), [mock.entry("new/a"), mock.entry("new/old")]
    with pytest.raises(ValueError, match="comes from 1.2.3, not 1.10.0"):
        compared(lock, mock.record, NEW, both, rehearsal=False)


def test_readings_that_the_lock_has_no_result_of_come_from_the_runs_beside_it(mock):
    """The lists' scripts put one reading together from others. It ran by itself, on the
    same engine, and locked_lists.json names that run."""
    two = {key: AMOUNTS[key] for key in list(AMOUNTS)[:2]}
    mock.put("shown/a.json.gz", packed(result("1.2.3", two)))
    mock.freeze(table())
    with pytest.raises(ValueError, match="1 of 3 readings have no result on 1.2.3"):
        mock.compare()

    def beside(**changes) -> None:
        mock.put("new/more.json", (mock.work / "new/a.json").read_bytes())
        mock.put("new/more.json.gz", packed(result("1.2.3", **changes)))
        mock.lock(more_runs=[mock.entry("new/more")])

    beside()
    assert mock.write()["amounts"] == 9
    mock.whole()
    # It lacks an output that the lock has of this household.
    beside(amounts={(1, 1): AMOUNTS[1, 1][:2]}, outputs=OUTPUTS[:2])
    with pytest.raises(ValueError, match="lacks ..\\+working.., which the lock has"):
        mock.compare()
    # It gives a reading of the lock's own another amount.
    beside(amounts={**AMOUNTS, (0, 0): [100.26, 0.0, 7.0]})
    with pytest.raises(ValueError, match="two amounts for snap: 100.25 in .*shown/a"):
        mock.compare()
    beside()
    mock.put("new/more.json.gz", packed(result("1.2.3", note="run once more")))
    with pytest.raises(ValueError, match="new/more.json.gz is missing or was changed"):
        mock.compare()


@pytest.mark.parametrize(
    ("step", "said", "message"),
    [
        ("record", {"read": "0" * 64}, "made from other files than the lock's"),
        ("record", {"wrote": "0" * 64}, "record/done.json doesn't say that it wrote"),
        ("table", {"wrote": "0" * 64}, "table/done.json doesn't say that it wrote"),
        ("table", {"gave": 1}, "table/done.json doesn't say that it wrote"),
        ("record", {"gave": False}, None),
    ],
)
def test_each_step_wrote_and_read_the_very_files_of_the_lock(mock, step, said, message):
    path = f"chain/{step}/done.json"
    done = json.loads((mock.work / path).read_text())
    for name, value in said.items():
        done[name] = value if name == "gave" else dict.fromkeys(done[name], value)
    mock.done(step, **done)
    mock.pin()
    if message is None:
        mock.compare()
        return
    with pytest.raises(ValueError, match=message):
        mock.compare()


def test_two_results_that_disagree_stop_the_script_and_both_are_named(mock, capsys):
    """The second file holds the same readings and outputs, so it adds nothing and would
    be left out. It gives another amount."""
    root = Path(__file__).resolve().parents[1]
    path = root / "reference_audit/2026-12-22-engine-upgrade/scripts/compare_engines.py"
    spec = importlib.util.spec_from_file_location("compare_engines", path)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    record = mock.work / "chain/record/reference_readings.json"
    names = [f"{mock.work}/new/{name}" for name in ("a.json", "a.json.gz", "b.json")]
    given = ["--record", str(record), "--audit", str(mock.audit), "--engine", "1.10.0"]
    given += ["--results", *names[:2], "--results", names[2], f"{names[2]}.gz"]
    mock.put("new/b.json", (mock.work / "new/a.json").read_bytes())
    mock.put("new/b.json.gz", packed(result("1.10.0")))
    script.main(given)
    check = json.loads((mock.audit / FILENAME).read_text())
    assert [entry["gave"] for entry in check["results"]] == ["~/work/new/a.json.gz"]
    assert "3 readings, 9 amounts, the same on" in capsys.readouterr().out
    other = {**AMOUNTS, (0, 1): [90.75, 0.0, 7.0]}
    mock.put("new/b.json.gz", packed(result("1.10.0", other)))
    with pytest.raises(SystemExit, match="new/a.json.gz, and 90.75 in ~/work/new/b"):
        script.main(given)


def test_a_reading_without_corrections_keeps_its_name():
    """The comparison for the first lists names its readings by it."""
    states = [asks(PAID["states"][1]), asks(TOWN["states"][1])]
    plain = reading("001", states, {})
    assert plain == ("001", "020c3d6e9b3fe214")
    assert len({plain, *(reading("001", states, {"rule": x}) for x in "ab")}) == 3


def test_an_answer_that_one_engine_lacks_stops_and_a_working_more_does_not(mock):
    cut = {key: values[:1] for key, values in AMOUNTS.items()}
    mock.put("new/a.json.gz", packed(result("1.10.0", cut, OUTPUTS[:1])))
    with pytest.raises(ValueError, match="other amounts on the two engines"):
        mock.compare()
    more = {key: [*values, 1.0] for key, values in AMOUNTS.items()}
    mock.put("new/a.json.gz", packed(result("1.10.0", more, [*OUTPUTS, "+more"])))
    assert mock.write()["amounts"] == 9
    mock.whole()


def test_a_result_file_that_changed_since_stops(mock):
    mock.write()
    raw = (mock.work / "new/a.json.gz").read_bytes()
    mock.put("new/a.json.gz", packed(result("1.10.0", note="run once more")))
    with pytest.raises(AcceptedEnginesError, match="new/a.json.gz is missing or was"):
        mock.whole()
    mock.put("new/a.json.gz", raw)
    mock.whole()
    # The first engine's file is the lock's own: another one doesn't stand for it, even
    # where the comparison names its sha256.
    mock.put("shown/a.json.gz", packed(result("1.2.3", note="run once more")))
    with pytest.raises(ValueError, match="shown/a.json.gz isn't as the lock has it"):
        mock.compare()


def test_new_lists_need_a_new_comparison(mock):
    """A correction adds a combination, so there are new lists, a new record and a new
    lock. The old comparison is about none of them."""
    mock.write()
    mock.record = json.dumps({"engine": OLD, "households": [], "note": "2"}).encode()
    mock.freeze(table(((0, 0, 0), (1, 0, 0), (1, 1, 0))))
    with pytest.raises(AcceptedEnginesError, match="freeze_sha256 is .*, not"):
        mock.light()
    # The added reading never ran on either engine.
    with pytest.raises(ValueError, match="1 of 3 readings have no result on 1.2.3"):
        mock.compare()


def test_a_whole_dollar_reference_has_to_come_out_on_the_newer_engine(mock):
    mock.write()
    mock.whole({("scenario_001", "snap"): 90.499})
    for reference in (
        {("scenario_001", "snap"): 90.49},
        {("scenario_002", "snap"): 90.5},
    ):
        with pytest.raises(
            AcceptedEnginesError, match="gives an amount more than half a cent from"
        ):
            mock.whole(reference)


def test_a_whole_dollar_reference_comes_out_to_within_half_a_cent(mock, monkeypatch):
    """The paper says so of each. $99.996 and $100.002 are both $100.00."""
    check, gave = mock.write(), {("001", "MOCK reading"): {"snap": 99.996}}
    monkeypatch.setattr(
        "policybench.accepted_engines.compared", lambda *a, **k: (check, None, gave)
    )
    mock.whole({("scenario_001", "snap"): 100.001})
    with pytest.raises(AcceptedEnginesError, match="more than half a cent from these"):
        mock.whole({("scenario_001", "snap"): 100.002})


@given(
    st.dictionaries(st.sampled_from(sorted(AMOUNTS)), st.integers(-1, 1), max_size=3),
    st.sampled_from([0.0, 1e-12, 0.005, 1.0]),
)
def test_only_a_run_without_any_move_has_the_form(moves, by):
    """For any moves of any readings: the file has the form where nothing moved, and
    only there."""
    old = {key: list(values) for key, values in AMOUNTS.items()}
    new = {
        key: [values[0] + moves.get(key, 0) * by, *values[1:]]
        for key, values in old.items()
    }
    digests = {
        f"{i:016x}": [digest(json.dumps(x[key]).encode()) for x in (old, new)]
        for i, key in enumerate(old)
    }
    names = ("asked_sha256", "gave_sha256")
    results = [{"asked": "~/a", "gave": "~/b"} | dict.fromkeys(names, "0" * 64)]
    check = {
        "schema_version": 3,
        "rehearsal": False,
        "freeze_sha256": "0" * 64,
        "reference_readings_sha256": "0" * 64,
        "worked_out_with": OLD,
        "run_again_on": NEW,
        "results": results,
        "amounts": 9,
        "largest_difference": max(abs(new[k][0] - old[k][0]) for k in old),
        "readings": {"001": digests},
    }
    assert (form_problems(check, rehearsal=False) == []) is (old == new)
