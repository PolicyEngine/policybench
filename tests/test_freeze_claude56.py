"""The freeze of the release that adds Claude Opus 5.6 and Claude Sonnet 5.6
(scripts/freeze_claude56.py).

MOCK DATA: every stage, receipt, ruling, answer and drop below is made up. The base
release's records are read from git at the base commit. Tags, days and engine versions
come from docs/claude56/release.json, so the tests hold whatever that file says.
"""

from __future__ import annotations

import copy
import dataclasses
import datetime
import hashlib
import io
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import freeze_claude56 as freeze  # noqa: E402
import freeze_snapshot  # noqa: E402

from policybench.reference_exclusions import (  # noqa: E402
    ENGINE_DEFECT,
    LATER_LAW,
    UNLISTED_INPUT,
)
from policybench.reference_record import builder_note  # noqa: E402
from policybench.release_facts import ReleaseFactsError  # noqa: E402
from tests.test_accepted_readings_in_run import payload_for, write_run  # noqa: E402

d = freeze.driver
DAY = d.FACTS.snapshot_date
SPEC = d.load_spec()
ENGINE = d.RELEASE_ENGINE
BASE_RECORDS = d.base_exclusion_record()["exclusions"]
BASE_VERSIONS = freeze.versions_before()
BASE_DESCRIPTION = next(
    item["description"]
    for item in BASE_VERSIONS["versions"]
    if item["id"] == BASE_VERSIONS["default"]
)


def day(offset: int) -> str:
    """The day ``offset`` days from the snapshot's."""
    moved = datetime.date.fromisoformat(DAY) + datetime.timedelta(days=offset)
    return moved.isoformat()


def stops(message: str):
    """The step stops, and its message holds ``message`` as written."""
    return pytest.raises(SystemExit, match=re.escape(message))


@pytest.fixture
def real_release(monkeypatch):
    """release.json as it reads on release day: no stand-ins."""
    facts = dataclasses.replace(d.FACTS, rehearsal=False)
    monkeypatch.setattr(d, "FACTS", facts)
    return facts


# --- What the release is ------------------------------------------------------


def test_the_board_gains_the_two_models():
    assert freeze.NEW_MODELS == {
        "opus": "claude-opus-5.6",
        "sonnet": "claude-sonnet-5.6",
    }
    assert freeze.BOARD_MODELS == d.BASE_MODELS + 2


def test_the_script_types_no_tag_day_or_engine():
    text = (ROOT / "scripts/freeze_claude56.py").read_text()
    # The one name that holds a day is a module this release reuses.
    text = text.replace("release_20261006", "")
    assert not re.findall(r"20\d{6}\b|20\d\d-\d\d-\d\d|\b\d+\.\d{2,}\.\d+\b", text)


def test_each_new_model_names_its_supervised_run(monkeypatch):
    pins = {
        "inputs": {
            slug: {"run": f"MOCK-runs/{slug}/run", "sha256": {}}
            for slug in freeze.NEW_MODELS
        }
    }
    monkeypatch.setattr(d, "head_blob", lambda _: json.dumps(pins).encode())
    assert freeze.evidence_runs() == {
        slug: f"MOCK-runs/{slug}" for slug in freeze.NEW_MODELS
    }
    pins["inputs"]["sonnet"]["run"] = "MOCK-runs/opus/run"
    with stops("does not name the supervised run of sonnet"):
        freeze.evidence_runs()


# --- Nothing is frozen from stand-ins, or into a checkout with other changes ---


@pytest.mark.parametrize(
    ("mode", "step"), [([], "the freeze stops"), (["--finalize"], "finalize stops")]
)
def test_a_rehearsal_is_never_frozen(mode, step, monkeypatch):
    facts = dataclasses.replace(d.FACTS, rehearsal=True)
    monkeypatch.setattr(d, "FACTS", facts)
    monkeypatch.setattr(d, "require_release_pins", lambda: pytest.fail("read on"))
    with stops(step):
        freeze.main(["--stage-dir", str(ROOT / "results/local/MOCK"), *mode])


def test_a_rehearsal_stage_can_be_checked(monkeypatch):
    """--dry-run writes nothing, so it runs on a rehearsal's stage."""
    facts = dataclasses.replace(d.FACTS, rehearsal=True)
    monkeypatch.setattr(d, "FACTS", facts)

    def reached():
        raise SystemExit("MOCK reached the build's check")

    monkeypatch.setattr(d, "require_release_pins", reached)
    with stops("MOCK reached the build's check"):
        freeze.main(["--stage-dir", str(ROOT / "results/local/MOCK"), "--dry-run"])


@pytest.mark.parametrize("mode", [[], ["--dry-run"], ["--finalize"]])
def test_every_mode_needs_the_built_upgrade(mode, real_release, monkeypatch):
    monkeypatch.setattr(freeze, "uncommitted_files", lambda: [])
    monkeypatch.setitem(d.AUDIT_SHA256, "final_actions", d.UNSET)
    with stops("upgrade isn't built yet"):
        freeze.main(["--stage-dir", str(ROOT / "results/local/MOCK"), *mode])


def git(repo: Path, *args: str) -> str:
    # Newer versions of git tidy up in the background after a commit.
    quiet = "-c", "maintenance.auto=false", "-c", "gc.auto=0"
    who = "-c", "user.name=MOCK", "-c", "user.email=mock@example.test"
    done = subprocess.run(
        ["git", *quiet, *who, *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    """A MOCK repository that holds one file at each path the freeze writes."""
    for name in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"):
        monkeypatch.setenv(name, os.devnull)
    repo = tmp_path / "MOCK-checkout"
    for path in freeze.WRITTEN:
        target = repo / path if path.suffix else repo / path / "kept.txt"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"MOCK committed {path}\n")
    (repo / ".gitignore").write_text(".cache\n")
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--no-gpg-sign", "-m", "MOCK")
    monkeypatch.setattr(d, "ROOT", repo)
    return repo


def test_the_freeze_needs_a_clean_checkout(checkout):
    freeze.require_clean_checkout()
    ignored = checkout / "app/.cache/dashboard.json"
    ignored.parent.mkdir()
    ignored.write_text("MOCK")
    freeze.require_clean_checkout()
    tracked, untracked = checkout / freeze.POINTER, checkout / "MOCK/new.txt"
    tracked.write_text("MOCK edit\n")
    with stops("The freeze needs a clean checkout, and 1 files are not committed"):
        freeze.require_clean_checkout()
    git(checkout, "add", "-A")
    with stops("needs a clean checkout"):
        freeze.require_clean_checkout()
    git(checkout, "reset", "-q", "--hard")
    freeze.require_clean_checkout()
    untracked.parent.mkdir()
    untracked.write_text("MOCK")
    with stops("MOCK/new.txt"):
        freeze.require_clean_checkout()


def test_the_printed_commands_put_every_written_file_back(checkout):
    """The refusal names two git commands. Run them as printed, on a MOCK checkout
    a freeze left half written, and the checkout is clean again."""
    before = {p: p.read_text() for p in sorted(checkout.rglob("*.*")) if p.is_file()}
    for path in freeze.WRITTEN:
        if path.suffix:
            (checkout / path).write_text("MOCK half a release\n")
            continue
        (checkout / path / "kept.txt").unlink()
        (checkout / path / "added").mkdir()
        (checkout / path / "added/new.txt").write_text("MOCK\n")
    git(checkout, "add", "--", str(freeze.POINTER))
    with pytest.raises(SystemExit) as refused:
        freeze.require_clean_checkout()
    commands = [
        line.strip() for line in str(refused.value).splitlines() if "  git " in line
    ]
    assert len(commands) == 2
    for command in commands:
        git(checkout, *command.split()[1:])
    freeze.require_clean_checkout()
    after = {p: p.read_text() for p in sorted(checkout.rglob("*.*")) if p.is_file()}
    assert after == before


@pytest.mark.parametrize(
    "error", [SystemExit("MOCK"), OSError("MOCK"), KeyboardInterrupt()]
)
def test_a_freeze_that_stops_midway_says_how_to_undo_it(error, capsys):
    with pytest.raises(type(error)):
        with freeze.restorable_writes():
            raise error
    printed = capsys.readouterr()
    assert freeze.RESTORE in printed.err and not printed.out
    assert "git restore --source=HEAD --staged --worktree -- " in freeze.RESTORE
    with freeze.restorable_writes():
        pass
    assert capsys.readouterr() == ("", "")


# --- The days people decided on -----------------------------------------------


@pytest.fixture
def dated_spec(monkeypatch):
    """A MOCK spec whose drops were ruled two days before the snapshot."""
    held = {
        "ruled_decided_on": day(-2),
        "ruled_adjudications_written_on": day(-1),
        "triage_adjudications": [{"MOCK": "decision"}],
        "triage_decided_on": day(-1),
        "triage_adjudications_written_on": DAY,
    }
    monkeypatch.setattr(d, "load_spec", lambda: held)
    monkeypatch.setattr(d, "ruled_day", lambda spec: spec.get("ruled_decided_on"))
    monkeypatch.setattr(
        d,
        "FACTS",
        dataclasses.replace(
            d.FACTS, release_tag=f"dashboard-data-{DAY.replace('-', '')}"
        ),
    )
    monkeypatch.setattr(d, "RELEASE_TAG", d.FACTS.release_tag)
    return held


def test_the_spec_passes_with_its_days_in_order(dated_spec):
    assert freeze.release_spec(d.RELEASE_TAG) is dated_spec
    dated_spec["triage_adjudications"] = []
    dated_spec["triage_adjudications_written_on"] = "[LEAD: MOCK]"
    assert freeze.release_spec(d.RELEASE_TAG) is dated_spec
    # A release that drops nothing has no ruled day to give.
    dated_spec["ruled_decided_on"] = None
    dated_spec["ruled_adjudications_written_on"] = None
    assert freeze.release_spec(d.RELEASE_TAG) is dated_spec


@pytest.mark.parametrize(
    "written", [None, "[LEAD: MOCK]", "2026-13-01", day(-3), day(1)]
)
@pytest.mark.parametrize("wave", ["ruled", "triage"])
def test_a_written_day_falls_between_the_decision_and_the_snapshot(
    wave, written, dated_spec
):
    dated_spec[f"{wave}_adjudications_written_on"] = written
    with stops(f"{wave}_adjudications_written_on must be a day"):
        freeze.release_spec(d.RELEASE_TAG)


def test_two_waves_of_one_day_share_a_written_day(dated_spec):
    dated_spec["triage_decided_on"] = dated_spec["ruled_decided_on"]
    with stops("so they need one written day"):
        freeze.release_spec(d.RELEASE_TAG)
    dated_spec["triage_adjudications_written_on"] = day(-1)
    freeze.release_spec(d.RELEASE_TAG)


def test_the_tag_is_the_release_files_and_carries_the_snapshots_day(
    dated_spec, monkeypatch
):
    with stops(f"names {d.RELEASE_TAG}, not {d.BASE_TAG}"):
        freeze.release_spec(d.BASE_TAG)
    moved = dataclasses.replace(d.FACTS, snapshot_date=day(1))
    monkeypatch.setattr(d, "FACTS", moved)
    with stops("are of different days"):
        freeze.release_spec(d.RELEASE_TAG)


@pytest.mark.parametrize(
    ("window", "today", "message"),
    [
        (f"{day(-9)} to {DAY}", DAY, None),
        (f"{day(-9)} to {day(1)}", day(1), "must fall on or after the last answer's"),
        (f"{day(-9)} to {day(-1)}", day(-1), "no later than today's"),
        ("MOCK", DAY, "does not end on a day"),
    ],
)
def test_the_snapshots_day_follows_the_last_answer(window, today, message):
    if message is None:
        freeze.verify_snapshot_day(DAY, window, today)
        return
    with stops(message):
        freeze.verify_snapshot_day(DAY, window, today)


# --- What the version list says of the release ----------------------------------


def mock_drops() -> list[dict]:
    """d.NEW_EXCLUSIONS MOCK drops, at least three, of all three reasons. The new
    engine moves the first, so its value is the last engine's."""
    count = max(d.NEW_EXCLUSIONS, 3)
    reasons = [ENGINE_DEFECT, LATER_LAW] + [UNLISTED_INPUT] * (count - 2)
    return [
        {
            "scenario_id": f"scenario_{index:03d}",
            "variable": "MOCK",
            "reason_code": reason,
            "engine_version": ENGINE if index else d.BASE_ENGINE,
            **(
                {"unlisted_input": "MOCK input"}
                if reason == UNLISTED_INPUT
                else {"root_cause": f"MOCK {reason}"}
            ),
        }
        for index, reason in enumerate(reasons)
    ]


@pytest.fixture
def with_drops(monkeypatch):
    """A release that drops mock_drops() and returns nothing, whatever the rulings on
    disk say."""
    drops = mock_drops()
    records = [*BASE_RECORDS, *drops]
    monkeypatch.setattr(d, "NEW_EXCLUSIONS", len(drops))
    monkeypatch.setattr(d, "RELEASE_EXCLUSIONS", len(records))
    monkeypatch.setattr(d, "RELEASE_SCORED", d.BASE_OUTPUTS - len(records))
    monkeypatch.setattr(d, "returned_exclusions", dict)
    monkeypatch.setattr(d, "ruled_exclusions", lambda: copy.deepcopy(drops))
    moved = [{name: drops[0][name] for name in ("scenario_id", "variable")}]
    monkeypatch.setattr(d, "BUILT_REVISION", {"excluded_outputs_rechecked": moved})
    return records


MOCK_READINGS = [{"outputs": ["snap", "wic"]}, {"outputs": ["ssi"]}]


@pytest.mark.parametrize(
    ("several", "dropped", "text"),
    [
        (0, 0, "One right answer per question - 7 models"),
        (
            0,
            1,
            "One right answer per question, with one disputed answer left out - "
            "7 models",
        ),
        (
            0,
            40,
            "One right answer per question, with 40 disputed answers left out - "
            "7 models",
        ),
        (
            1,
            0,
            "More than one answer can be right for one question - 7 models",
        ),
        (
            1,
            1,
            "More than one answer can be right for one question, with one disputed "
            "answer left out - 7 models",
        ),
        (
            50,
            2,
            "More than one answer can be right for 50 questions, with two disputed "
            "answers left out - 7 models",
        ),
    ],
)
def test_a_version_is_described_from_its_counts(several, dropped, text):
    assert freeze.version_description(several, dropped, 7) == text


def test_the_base_board_stays_readable_under_its_own_number():
    """The base release's board keeps its number and is pinned to its own artifact, the
    new version is the default, and the older boards are untouched."""
    base = json.loads(d.base_commit_blob(freeze.VERSIONS))
    before = {item["id"]: item for item in base["versions"]}
    after = {item["id"]: item for item in BASE_VERSIONS["versions"]}
    assert BASE_VERSIONS["default"] == freeze.NEW_VERSION == "1.2"
    assert list(after) == ["1.2", *before]
    assert after["1.2"]["artifact"] == {"pointer": "live"}
    pinned = after[base["default"]]
    assert pinned["artifact"] == json.loads(d.base_commit_blob(freeze.POINTER))
    assert pinned["artifact"]["tag"].endswith(d.BASE_RELEASE.split()[-1])
    assert pinned["snapshotLabel"] == before[base["default"]]["snapshotLabel"]
    assert pinned["description"] == (
        "One right answer per question, with 143 disputed answers left out - 60 models"
    )
    assert {k: v for k, v in after.items() if k not in ("1.2", base["default"])} == {
        k: v for k, v in before.items() if k != base["default"]
    }


def test_the_checked_in_version_list_is_the_one_the_release_starts_from():
    """The freeze then rewrites the new version's description and snapshot day only."""
    listed = json.loads((ROOT / freeze.VERSIONS).read_text())
    ((text),) = [
        v["description"] for v in listed["versions"] if v["id"] == freeze.NEW_VERSION
    ]
    if text != BASE_DESCRIPTION:
        assert text == freeze.version_description(
            len(d.readings_outputs()), d.RELEASE_EXCLUSIONS, freeze.BOARD_MODELS
        )
    for versions in (listed, expected := copy.deepcopy(BASE_VERSIONS)):
        live = next(v for v in versions["versions"] if v["id"] == freeze.NEW_VERSION)
        del live["description"], live["snapshotLabel"]
    assert listed == expected


def test_the_version_list_changes_only_the_live_version():
    drops = mock_drops()

    def release(versions: dict) -> dict:
        return freeze.release_versions(versions, drops, MOCK_READINGS, DAY)

    released = release(BASE_VERSIONS)
    assert release(released) == released
    changed = [
        (new, old)
        for new, old in zip(released["versions"], BASE_VERSIONS["versions"])
        if new != old
    ]
    ((live, old),) = changed
    assert live["snapshotLabel"] == f"Snapshot {DAY}"
    assert live["description"] == freeze.version_description(
        3, len(drops), freeze.BOARD_MODELS
    )
    assert {k: live[k] for k in live if k not in ("description", "snapshotLabel")} == {
        k: old[k] for k in old if k not in ("description", "snapshotLabel")
    }


def test_an_edited_live_description_stops_the_freeze():
    edited = copy.deepcopy(BASE_VERSIONS)
    live = next(v for v in edited["versions"] if v["id"] == edited["default"])
    live["description"] += " MOCK"
    with stops(f"is neither the one version {freeze.NEW_VERSION} starts from nor"):
        freeze.release_versions(edited, [], [], DAY)
    # Nor may it carry another release's counts.
    live["description"] = freeze.version_description(4, 0, freeze.BOARD_MODELS)
    with stops("starts from nor this release's"):
        freeze.release_versions(edited, [], MOCK_READINGS, DAY)


# --- The engine behind each excluded output's value ------------------------------


@pytest.mark.parametrize(
    ("index", "engine"),
    [
        (0, ENGINE),
        (-1, d.BASE_ENGINE),
        (-1, BASE_RECORDS[0]["engine_version"]),
        (-1, "policyengine-us MOCK"),
    ],
)
def test_a_new_drop_keeps_the_value_of_the_engine_that_gave_it(
    index, engine, with_drops
):
    """The last engine where the sidecar says the new one moves it, and the new engine
    everywhere else."""
    drops = with_drops[-d.NEW_EXCLUSIONS :]
    freeze.verify_exclusion_engines(with_drops)
    drops[index]["engine_version"] = engine
    with stops("do not keep the values they were decided on"):
        freeze.verify_exclusion_engines(with_drops)


@pytest.mark.parametrize("returned", [0, 1, len(BASE_RECORDS)])
def test_a_returned_output_is_no_longer_counted(returned, with_drops, monkeypatch):
    gone = {d.spec_key(r): {"MOCK": 1} for r in BASE_RECORDS[:returned]}
    monkeypatch.setattr(d, "returned_exclusions", lambda: gone)
    freeze.verify_exclusion_engines(with_drops[returned:])
    if returned:
        with stops("do not keep the values they were decided on"):
            freeze.verify_exclusion_engines(with_drops)


# --- The answers the payload is scored on ----------------------------------------


@pytest.fixture
def accepted(tmp_path, monkeypatch):
    """A MOCK bundle whose households accept several answers, its sidecar, and the
    payload scored with them."""
    us = write_run(tmp_path / "bundle", 1)
    record = us / freeze.READINGS
    payload = payload_for(us)
    entries = json.loads(record.read_text())["households"]

    def install(households: list[dict] | None) -> None:
        """Write a record, or none, with the sidecar and the pin that name it."""
        revision = {}
        if households is None:
            record.unlink(missing_ok=True)
        else:
            record.write_text(json.dumps({"households": households}))
            revision["accepted_readings"] = {
                "sha256": freeze.digest(record),
                "households": len(households),
                "outputs": sum(len(entry["outputs"]) for entry in households),
            }
            monkeypatch.setitem(
                d.RELEASE_REFERENCE_SHA256, freeze.READINGS, freeze.digest(record)
            )
        write(us / d.META_NAME, json.dumps({"revisions": [revision]}))
        monkeypatch.setattr(d, "accepted_readings", lambda: households or [])

    install(entries)
    return SimpleNamespace(us=us, payload=payload, entries=entries, install=install)


def test_the_payload_is_scored_with_the_releases_accepted_answers(accepted):
    assert accepted.entries
    held = freeze.verify_accepted_answers(accepted.payload, accepted.us)
    assert held == accepted.entries


def test_a_record_of_no_household_stops_the_freeze(accepted):
    """Whether or not the payload shows several answers."""
    accepted.install([])
    without = {
        k: v
        for k, v in accepted.payload.items()
        if k not in ("referenceReadings", "readingPicks")
    }
    for payload in (accepted.payload, without):
        with stops("reference_readings.json: 'households' must be a nonempty list"):
            freeze.verify_accepted_answers(payload, accepted.us)


@pytest.mark.parametrize("lost", ["file", "file and pin", "sidecar's entry", "pin"])
def test_a_lost_record_of_accepted_answers_stops_the_freeze(
    lost, accepted, monkeypatch
):
    message = {
        "file": "is missing, and the reference sidecar names it",
        "file and pin": "the payload shows several accepted answers",
        "sidecar's entry": "the reference sidecar names no record",
        "pin": f"is not the {ENGINE} build's",
    }[lost]
    if lost == "file":
        (accepted.us / freeze.READINGS).unlink()
    elif lost == "file and pin":
        accepted.install(None)
    elif lost == "sidecar's entry":
        write(accepted.us / d.META_NAME, json.dumps({"revisions": [{}]}))
    else:
        monkeypatch.setitem(d.RELEASE_REFERENCE_SHA256, freeze.READINGS, d.UNSET)
    with stops(message):
        freeze.verify_accepted_answers(accepted.payload, accepted.us)


def test_a_payload_scored_with_other_answers_stops_the_freeze(accepted):
    """The record the release approved, beside a payload scored with one that gives
    another amount, or with none."""
    changed = copy.deepcopy(accepted.entries)
    changed[0]["rows"][-1]["values"][0] += 1000
    accepted.install(changed)
    with stops(f"The staged {freeze.READINGS}: "):
        freeze.verify_accepted_answers(accepted.payload, accepted.us)
    accepted.install(accepted.entries)
    without = {
        k: v
        for k, v in accepted.payload.items()
        if k not in ("referenceReadings", "readingPicks")
    }
    with stops(f"The staged {freeze.READINGS}: "):
        freeze.verify_accepted_answers(without, accepted.us)


def test_a_record_that_is_not_the_builds_stops_the_freeze(accepted, monkeypatch):
    monkeypatch.setattr(d, "accepted_readings", lambda: accepted.entries[:-1])
    with stops(f"is not the {ENGINE} build's"):
        freeze.verify_accepted_answers(accepted.payload, accepted.us)


def test_a_held_reference_keeps_its_value_unless_a_ruling_corrects_it(
    tmp_path, monkeypatch
):
    held = {"scenario_id": "MOCK", "variable": "snap", "reference": 100.0}
    path = Path("reference_audit/held_references.json")
    text = write(tmp_path / path, json.dumps({"records": [held]})).read_text()
    monkeypatch.setattr(freeze, "ROOT", tmp_path)
    monkeypatch.setattr(d, "base_commit_blob", lambda _: text.encode())
    corrected = {}
    monkeypatch.setattr(d, "corrected_references", lambda: corrected)

    def verify(value: float) -> None:
        rows = f"scenario_id,variable,value\nMOCK,snap,{value}\n"
        write(tmp_path / d.CSV_NAME, rows)
        freeze.verify_held_references(tmp_path)

    verify(100.0)
    with stops("Held reference changed: ('MOCK', 'snap'): 250.0"):
        verify(250.0)
    corrected["MOCK", "snap"] = {"new": 250.0}
    verify(250.0)
    with stops("Held reference changed: ('MOCK', 'snap'): 100.0"):
        verify(100.0)


# --- The manifest's exclusion summary: every reason, counted twice -------------


@pytest.fixture
def frozen_references(tmp_path, monkeypatch):
    """freeze_snapshot pointed at a MOCK run folder that holds the base release's
    references and three MOCK drops, one for each reason."""
    run = tmp_path / "run"
    run.mkdir()
    prefix = d.SNAPSHOT.relative_to(ROOT)
    for name in d.REFERENCE_FILES:
        (run / name).write_bytes(d.base_commit_blob(prefix / name))
    values = d.reference_values((run / d.CSV_NAME).read_bytes(), "MOCK")
    excluded = {d.spec_key(r) for r in BASE_RECORDS}
    scored = [k for k in values if k not in excluded and k[1] == "payroll_tax"][:3]
    assert len(scored) == 3
    drops = [
        {
            **drop,
            "scenario_id": key[0],
            "variable": key[1],
            "alternative_reading": "MOCK",
            "defect": "MOCK",
            "law": "MOCK",
            "upstream": "MOCK",
            "published": "MOCK",
            "frozen_value": values[key],
            "alternative_value": values[key] + 100,
            "decided_on": DAY,
            "decided_by": "developer",
        }
        for drop, key in zip(mock_drops(), scored)
    ]
    records = [*BASE_RECORDS, *drops]
    path = run / d.EXCLUSIONS_NAME
    path.write_text(json.dumps({**json.loads(path.read_text()), "exclusions": records}))
    annotations = tmp_path / "annotations"
    annotations.mkdir()
    (annotations / freeze.ADJUDICATIONS).write_text(
        json.dumps({"exclusion_decisions": []})
    )
    monkeypatch.setattr(freeze_snapshot, "RUN_DEST", run)
    monkeypatch.setattr(freeze_snapshot, "ANNOTATIONS_DEST", annotations)
    # Which outputs the decisions exclude is another gate's to check.
    monkeypatch.setattr(freeze_snapshot, "load_adjudications", lambda path: [])
    monkeypatch.setattr(
        freeze_snapshot,
        "verified_exclusion_keys",
        lambda *_: {d.spec_key(r) for r in json.loads(path.read_text())["exclusions"]},
    )
    monkeypatch.setattr(d, "RELEASE_EXCLUSIONS", len(records))
    return SimpleNamespace(run=run, records=records, path=path)


@pytest.mark.parametrize("left", [0, 1])
def test_the_summary_holds_where_most_exclusions_have_returned(
    left, frozen_references, monkeypatch
):
    """No excluded output, or one."""
    set_builder(frozen_references.run, builder_note(str(d.REFERENCE_AUDIT)))
    records = frozen_references.records[:left]
    held = json.loads(frozen_references.path.read_text())
    frozen_references.path.write_text(json.dumps({**held, "exclusions": records}))
    monkeypatch.setattr(d, "RELEASE_EXCLUSIONS", left)
    block = freeze_snapshot.reference_exclusions_block()
    assert block["outputs"] == sum(block["by_reason"].values()) == left
    assert block["file"] == (freeze.EXCLUSIONS if left else None)
    freeze.verify_exclusion_summary(block, records)
    other = None if left else freeze.EXCLUSIONS
    with stops("exclusion summary disagrees with the release's record: ['file']"):
        freeze.verify_exclusion_summary({**block, "file": other}, records)


def set_builder(run: Path, note: str) -> None:
    sidecar = run / d.META_NAME
    meta = json.loads(sidecar.read_text())
    meta["revisions"][-1]["builder"] = note
    sidecar.write_text(json.dumps(meta))


def test_the_summary_counts_all_three_reasons_apart(frozen_references):
    set_builder(frozen_references.run, builder_note(str(d.REFERENCE_AUDIT)))
    block = freeze_snapshot.reference_exclusions_block()
    records = frozen_references.records
    freeze.verify_exclusion_summary(block, records)
    count = Counter(r["reason_code"] for r in records)
    assert block["by_reason"] == dict(count) and len(count) == 3
    for reason, field in freeze.REASON_FIELDS.items():
        assert sum(block[field].values()) == count[reason]
    # A law published later is not an input the prompt leaves out.
    laws = {r["root_cause"] for r in records if r["reason_code"] == LATER_LAW}
    assert set(block["by_later_law_root_cause"]) == laws
    assert not laws & set(block["by_unlisted_input"])
    note = block["note"]
    assert f"{count[UNLISTED_INPUT]} outputs depend on an input" in note
    assert f"{count[ENGINE_DEFECT]} outputs rest on an engine that misapplies" in note
    assert f"{count[LATER_LAW]} outputs rest on a law or an official amount" in note
    for field in block:
        with stops(f"exclusion summary disagrees with the release's record: ['{field}"):
            freeze.verify_exclusion_summary({**block, field: 0}, records)
    # The summary of one record doesn't pass for another.
    with stops("exclusion summary disagrees"):
        freeze.verify_exclusion_summary(block, records[:-1])


def test_a_record_of_another_length_is_refused_even_if_it_adds_up(
    frozen_references, monkeypatch
):
    set_builder(frozen_references.run, builder_note(str(d.REFERENCE_AUDIT)))
    block = freeze_snapshot.reference_exclusions_block()
    monkeypatch.setattr(d, "RELEASE_EXCLUSIONS", len(frozen_references.records) - 1)
    with stops("exclusion summary disagrees with the release's record: "):
        freeze.verify_exclusion_summary(block, frozen_references.records)


def test_a_past_release_keeps_its_published_summary(frozen_references):
    """On the base release's own references, the freezer writes the summary the base
    release published, field for field."""
    base = json.loads(d.base_commit_blob(freeze.SNAPSHOT / "manifest.json"))
    held = json.loads(frozen_references.path.read_text())
    held["exclusions"] = BASE_RECORDS
    frozen_references.path.write_text(json.dumps(held))
    assert freeze_snapshot.reference_exclusions_block() == base["reference_exclusions"]


def test_the_manifest_may_change_every_reasons_counts_and_nothing_beside_them():
    def problems(block: str, field: str) -> list:
        return freeze.manifest_problems({block: {field: "base"}}, {block: {field: "x"}})

    fields = ("by_reason", "file", "note", "outputs")
    for field in (*freeze.REASON_FIELDS.values(), *fields):
        assert not problems("reference_exclusions", field)
        assert not freeze.manifest_problems(
            {"reference_exclusions": {}}, {"reference_exclusions": {field: {"x": 1}}}
        )
    assert problems("reference_exclusions", "MOCK")
    # The record of accepted answers is new to the manifest, and nothing else is.
    assert not freeze.manifest_problems({}, {"reference_readings": {"outputs": 3}})
    assert freeze.manifest_problems({}, {"MOCK": {"outputs": 3}})
    assert not problems("reference_output_refresh", "policyengine_us_version")
    assert problems("reference_output_refresh", "generated_at_utc")
    assert problems("reference_output_refresh", "row_count")
    assert problems("scope", "households")
    files = [
        {"source_run_artifacts": {freeze.RUN: {"files": {name: pin}}}}
        for name in ("scenarios.csv", d.CSV_NAME)
        for pin in ("base", "x")
    ]
    assert freeze.manifest_problems(files[0], files[1])
    assert not freeze.manifest_problems(files[2], files[3])


# --- The receipt ----------------------------------------------------------------


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


@pytest.fixture
def exported(tmp_path, monkeypatch):
    """A MOCK stage and a receipt that binds each file the freeze requires."""
    bundle = Path("publish") / freeze.RUN
    built = ("reference_exclusions.json", "final_actions.json")
    monkeypatch.setattr(
        d, "expected_upgrade_record", lambda: {"sha256": dict.fromkeys(built, "MOCK")}
    )
    monkeypatch.setattr(d, "verify_verdict_inventory", lambda audit: ("MOCK_case",))
    monkeypatch.setattr(freeze, "verify_run_gates_bound", lambda receipt: None)
    review = {"report_sha256": "1" * 64, "sent_sha256": "2" * 64}
    monkeypatch.setattr(d, "review_digests", lambda: dict(review))
    names = [
        bundle / "us" / name
        for name in (*d.REFERENCE_FILES, freeze.READINGS, "predictions.csv")
    ]
    names += [
        bundle / "annotations" / name
        for name in (freeze.ADJUDICATIONS, *freeze.ANNOTATION_CSVS, freeze.EXPLANATIONS)
    ]
    names += [
        Path("inputs") / slug / name
        for slug in freeze.NEW_MODELS
        for name in d.PINNED_INPUTS
    ]
    names += [Path(d.BUILD_COPY) / name for name in built]
    names += [Path("model-provenance.json"), Path("stage.json"), Path(d.PROMPT_CHANGES)]
    names += [Path(d.AMENDMENTS), Path(d.RESTATED), Path("audit/schema.json")]
    case = Path("audit/cases/MOCK_case")
    names += [
        case / name
        for name in (
            "verdict.json",
            "verdict.meta.json",
            "prompt.md",
            "claude.transcript.jsonl",
        )
    ]
    for name in names:
        write(tmp_path / name, f"MOCK {name}\n")
    listed = write(
        tmp_path / "audit/cases.jsonl",
        json.dumps({"case_id": "MOCK_case", "parse_failure_only": False}) + "\n",
    )
    names.append(listed.relative_to(tmp_path))
    payload = write(tmp_path / "payload.json", "{}")
    receipt = {
        "payload_sha256": freeze.digest(payload),
        "models": freeze.BOARD_MODELS,
        "partial": False,
        "rehearsal": d.FACTS.rehearsal,
        "release_tag": d.RELEASE_TAG,
        "base_tag": d.BASE_TAG,
        "base_sha256": d.BASE_SHA256,
        "review": dict(review),
        "files": {str(name): freeze.digest(tmp_path / name) for name in names},
    }

    def verify(change=None) -> dict:
        held = copy.deepcopy(receipt)
        if change is not None:
            change(held)
        write(tmp_path / "release-ready.json", json.dumps(held))
        return freeze.verify_receipt(tmp_path.resolve(), payload, d.RELEASE_TAG)

    return SimpleNamespace(verify=verify, stage=tmp_path, names=[str(n) for n in names])


def test_the_receipt_binds_every_file_the_freeze_reads(exported):
    assert exported.verify()["files"]
    for name in exported.names:
        with stops(f"does not bind: ['{name}']"):
            exported.verify(lambda held, name=name: held["files"].pop(name))


def test_a_file_changed_after_the_export_stops_the_freeze(exported):
    (exported.stage / d.BUILD_COPY / "final_actions.json").write_text("MOCK edit")
    with stops("changed since strict export: reference-build/final_actions.json"):
        exported.verify()


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        (
            {"rehearsal": not d.FACTS.rehearsal},
            "does not match payload.json in ['rehearsal']",
        ),
        ({"rehearsal": None}, "does not match payload.json in ['rehearsal']"),
        ({"payload_sha256": "0" * 64}, "in ['payload_sha256']"),
        ({"partial": 0}, "does not match payload.json in ['partial']"),
        ({"partial": True}, "does not match payload.json in ['partial']"),
        ({"models": d.BASE_MODELS}, "does not match payload.json in ['models']"),
        ({"release_tag": d.BASE_TAG}, "does not match payload.json in ['release_tag']"),
        ({"base_tag": d.RELEASE_TAG}, f"does not name {d.BASE_RELEASE} as its base"),
        ({"base_sha256": "0" * 64}, f"does not name {d.BASE_RELEASE} as its base"),
        ({"files": {}}, "missing staged evidence hashes"),
        # Another report, or a receipt that names none.
        (
            {"review": {"report_sha256": "3" * 64, "sent_sha256": "2" * 64}},
            "outside reader's review is",
        ),
        ({"review": None}, "outside reader's review is"),
    ],
)
def test_the_receipt_is_this_releases(changes, message, exported):
    with stops(message):
        exported.verify(lambda held: held.update(changes))


def test_only_judged_cases_need_a_verdict(tmp_path):
    write(
        tmp_path / "cases.jsonl",
        "\n".join(
            json.dumps({"case_id": case, "parse_failure_only": case == "parse"})
            for case in ("judged", "parse")
        ),
    )
    assert freeze.judged_cases(tmp_path) == ["judged"]
    assert freeze.judged_cases(tmp_path / "MOCK") == []


# --- The dating step's checks run before the freeze writes -----------------------


def test_the_dating_steps_refusal_stops_the_freeze(monkeypatch, tmp_path):
    def refuse(stage, record):
        raise SystemExit(f"MOCK refusal of {record['MOCK']}")

    monkeypatch.setattr(freeze.dating, "dating_evidence", refuse)
    with stops("MOCK refusal of 1"):
        freeze.dating_preview(tmp_path, {"MOCK": 1})


def test_the_dry_run_says_what_the_dating_step_will_write(monkeypatch, tmp_path):
    restated = {
        "cases": {"a": {}, "b": {}},
        "superseded_decisions": {"a": {}},
        "exclusion_decisions": [{}, {}, {}],
    }
    published = {"MOCK": "published evidence"}
    monkeypatch.setattr(freeze.dating, "base_evidence", lambda: published)
    for evidence, says in ((published, "adds nothing to"), ({}, "adds to")):
        monkeypatch.setattr(
            freeze.dating,
            "dating_evidence",
            lambda stage, record, evidence=evidence: (restated, evidence),
        )
        said = freeze.dating_preview(tmp_path, {})
        assert "2 decisions on cases judged again, 1 that replace" in said
        assert "3 outputs excluded with no verdict" in said and says in said


# --- The whole freeze, in order, with every check stubbed -------------------------


@pytest.fixture
def stubbed(checkout, monkeypatch, real_release):
    """main() on a MOCK checkout and stage. Every check is a stub that notes its
    name, and the shared freezer writes one file where the real one would."""
    calls: list[str] = []

    def note(target, name, result=None):
        def called(*args, **kwargs):
            calls.append(name)
            return result(*args, **kwargs) if callable(result) else result

        monkeypatch.setattr(target, name, called, raising=False)

    snapshot = checkout / freeze.SNAPSHOT
    write(snapshot / "manifest.json", "{}\n")
    write(checkout / freeze.VERSIONS, '{"MOCK": "base versions"}\n')
    git(checkout, "add", "-A")
    git(checkout, "commit", "-q", "--no-gpg-sign", "-m", "MOCK manifest")
    # Ignored by git, as results/ is.
    stage = checkout / ".cache/stage"
    bundle = stage / "publish" / freeze.RUN
    stats = [
        {"model": model, "condition": "no_tools"}
        for model in ("MOCK incumbent", *freeze.NEW_MODELS.values())
    ]
    country = {"modelStats": stats}
    write(
        stage / f"data-board{freeze.BOARD_MODELS}.json",
        json.dumps({"countries": {"us": country}}),
    )
    for name in ("us_audit_row_annotations.csv", "us_case_notes.csv"):
        write(bundle / "annotations" / name, "MOCK\n1\n")
    write(bundle / "annotations" / freeze.ADJUDICATIONS, "{}")
    write(bundle / "us/predictions.csv", "model\nMOCK\n")
    write(stage / "release-ready.json", "{}")
    for slug, model in freeze.NEW_MODELS.items():
        state = {
            "model": model,
            "completed": 100,
            "total": 100,
            "stopped_reason": None,
            "treatment_fingerprint": {},
        }
        write(stage / "inputs" / slug / "run_state.json", json.dumps(state))

    monkeypatch.setattr(freeze, "ROOT", checkout)
    monkeypatch.setattr(freeze, "BOARD_MODELS", len(stats))
    monkeypatch.setattr(d, "BASE_MODELS", 1)
    write(
        stage / f"data-board{len(stats)}.json",
        json.dumps({"countries": {"us": country}}),
    )
    written = snapshot / "runs" / freeze.RUN / "predictions.csv.gz"

    def shared_freeze():
        calls.append("freezer.main")
        write(written, "MOCK frozen")

    freezer = SimpleNamespace(
        ANNOTATIONS_DEST=checkout / freeze.ANNOTATIONS,
        NUMBER_WORDS={9: "nine"},
        MODEL_RESPONSE_START="",
        MODEL_RESPONSE_DATE="",
        main=shared_freeze,
        load_adjudications=lambda path: [],
        model_response_window=lambda *_: f"{day(-9)} to {DAY}",
        reference_policyengine_bundles=lambda *_, **__: None,
        verify_adjudications_keep_judge_verdicts=lambda *_: None,
        _model_prediction_rows_sha256=lambda rows, model: "MOCK",
        _run_state_prediction_evidence=lambda *_: {"kind": "run_state"},
        gzip_deterministic=lambda src, dst, stored_name: write(dst, "MOCK frozen"),
    )
    monkeypatch.setitem(sys.modules, "freeze_snapshot", freezer)
    import policybench.adjudications
    import policybench.dashboard_schema

    note(policybench.dashboard_schema, "validate_dashboard_payload", [])
    note(policybench.adjudications, "verify_adjudications_applied")
    for name, result in {
        "require_release_pins": None,
        "require_combined_predictions": None,
        "release_exclusion_record": {"exclusions": []},
        "ruled_exclusions": [],
        "corrected_references": {},
        "accepted_answers_engines": {"engine_version": "MOCK engine"},
        "verify_new_model_inputs": None,
        "verify_no_cache_replays": None,
        "base_payload_from_commit": {},
        "verify_verdict_inventory": ("MOCK_case",),
        "rejudged_cases": frozenset(),
        "unkept_cases": frozenset(),
        "load_amendments": [],
        "utc_today": DAY,
    }.items():
        note(d, name, result)
    for name, result in {
        "verify_freezer_destinations": None,
        "verify_receipt": {"files": {}},
        "verify_repository_inputs": None,
        "release_spec": SPEC,
        "verify_upgrade": None,
        "verify_release_exclusions": "MOCK",
        "evidence_runs": {},
        "base_serving_config": {"models": {"MOCK incumbent": {}}},
        "verify_scored_outputs": None,
        "verify_accepted_answers": [],
        "verify_references": None,
        "verify_explanations": None,
        "verify_no_marks": None,
        "verify_held_references": None,
        "reference_engine_setup": {"convention_count": 9},
        "upgraded_reference_refresh": {},
        "rebuild_payload": None,
        "verify_verdicts": None,
        "verify_judge_provenance": None,
        "verify_adjudication_record": 0,
        "verify_annotation_amendments": None,
        "base_prediction_rows": None,
        "incumbent_evidence": {},
        "verify_fingerprint_fields": None,
        "validate_treatment": None,
        "verify_exclusion_engines": None,
        "release_versions": {"MOCK": "versions"},
        "dating_preview": "MOCK preview",
        "configure_freezer": None,
        "freeze_amendments": None,
        "verify_frozen": None,
    }.items():
        note(freeze, name, result)
    real_clean = freeze.require_clean_checkout
    note(freeze, "require_clean_checkout", real_clean)
    return SimpleNamespace(calls=calls, stage=stage, repo=checkout, freezer=freezer)


WRITES = {"freezer.main", "freeze_amendments", "verify_frozen"}


def test_every_check_runs_before_the_first_write(stubbed, capsys):
    freeze.main(["--stage-dir", str(stubbed.stage)])
    calls = stubbed.calls
    first = calls.index("freezer.main")
    assert not WRITES & set(calls[:first]) and set(calls[first:]) == WRITES
    assert calls[first - 1] == "require_clean_checkout"
    assert calls.index("require_clean_checkout") < calls.index("require_release_pins")
    assert calls.index("require_release_pins") < calls.index("verify_receipt")
    for name in (
        "verify_no_marks",
        "verify_accepted_answers",
        "verify_exclusion_engines",
        "release_versions",
        "dating_preview",
        "upgraded_reference_refresh",
    ):
        assert calls.index(name) < first
    assert freeze.RESTORE in capsys.readouterr().out
    receipt = json.loads((stubbed.stage / "release-ready.json").read_text())
    assert set(receipt["repository_postfreeze"]) == {
        str(freeze.SNAPSHOT / "manifest.json"),
        str(freeze.VERSIONS),
    }
    changed = {line[3:] for line in freeze.uncommitted_files()}
    assert changed and all(
        any(Path(name).is_relative_to(path) for path in freeze.WRITTEN)
        for name in changed
    )


def test_a_dry_run_writes_nothing(stubbed, capsys):
    freeze.main(["--stage-dir", str(stubbed.stage), "--dry-run"])
    assert not WRITES & set(stubbed.calls)
    assert freeze.uncommitted_files() == []
    assert "The freeze itself would stop" not in capsys.readouterr().out
    write(stubbed.repo / "MOCK.txt", "MOCK")
    freeze.main(["--stage-dir", str(stubbed.stage), "--dry-run"])
    assert "would stop here: 1 files are not committed" in capsys.readouterr().out


def test_the_snapshots_day_is_release_jsons(stubbed, monkeypatch, capsys):
    """The spec can't hold the day, so every mode reads it from release.json."""
    assert "snapshot_date" not in SPEC
    freeze.main(["--stage-dir", str(stubbed.stage), "--dry-run"])
    printed = capsys.readouterr().out
    assert f"snapshot {DAY}; nothing written" in printed
    assert "in households: 0, worked out with MOCK engine; " in printed
    days = []
    monkeypatch.setattr(freeze, "finalize", lambda *args: days.append(args[-1]))
    freeze.main(["--stage-dir", str(stubbed.stage), "--finalize"])
    assert days == [DAY]


def test_a_freeze_that_fails_midway_can_be_undone(stubbed, capsys):
    def broken():
        write(stubbed.repo / freeze.SNAPSHOT / "half.json", "MOCK")
        raise OSError("MOCK the disk filled up")

    stubbed.freezer.main = broken
    with pytest.raises(OSError, match="MOCK the disk"):
        freeze.main(["--stage-dir", str(stubbed.stage)])
    assert freeze.uncommitted_files()
    printed = capsys.readouterr().err
    assert freeze.RESTORE in printed
    for line in freeze.RESTORE.splitlines():
        git(stubbed.repo, *line.split()[1:])
    assert freeze.uncommitted_files() == []


def test_a_change_during_the_checks_stops_the_first_write(stubbed, monkeypatch):
    def changes(*_):
        write(stubbed.repo / "MOCK-from-elsewhere.txt", "MOCK")
        return "MOCK preview"

    monkeypatch.setattr(freeze, "dating_preview", changes)
    with stops("MOCK-from-elsewhere.txt"):
        freeze.main(["--stage-dir", str(stubbed.stage)])
    assert not WRITES & set(stubbed.calls)
    assert [line[3:] for line in freeze.uncommitted_files()] == [
        "MOCK-from-elsewhere.txt"
    ]


# --- What a stage holds, on a small made-up one ---------------------------------------


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.fixture
def small_stage(tmp_path, monkeypatch):
    """A MOCK stage whose reference files, record and explanations are the release's,
    beside a committed snapshot that still holds the base release's."""
    bundle = tmp_path / "stage/publish" / freeze.RUN
    us, run = bundle / "us", tmp_path / "snapshot/runs" / freeze.RUN
    upgraded = set(d.UPGRADED_REFERENCE_FILES)
    texts = {
        name: ("MOCK base\n", "MOCK release\n" if name in upgraded else "MOCK base\n")
        for name in d.BASE_REFERENCE_SHA256
    }
    for name, (before, after) in texts.items():
        write(us / name, after)
        write(run / name, before)
    write(run.parents[1] / "us_reference_outputs.csv", "MOCK base\n")
    words = "MOCK explanations\n"
    write(bundle / "annotations" / freeze.EXPLANATIONS, words)
    write(tmp_path / "stage" / d.BUILD_COPY / freeze.EXPLANATIONS, words)
    bound = str(Path("publish") / freeze.RUN / "us" / freeze.EXCLUSIONS)
    files = {bound: sha("MOCK release\n")}
    write(tmp_path / "stage/stage.json", json.dumps({"files": files}))
    pins = [{name: sha(pair[i]) for name, pair in texts.items()} for i in (0, 1)]
    write(us / freeze.READINGS, "MOCK readings\n")
    pins[1][freeze.READINGS] = sha("MOCK readings\n")
    monkeypatch.setattr(d, "BASE_REFERENCE_SHA256", pins[0])
    monkeypatch.setattr(d, "RELEASE_REFERENCE_SHA256", pins[1])
    monkeypatch.setitem(vars(d), "UPGRADED_EXPLANATIONS_SHA256", sha(words))
    explained = sha(
        d.base_commit_blob(freeze.ANNOTATIONS / freeze.EXPLANATIONS).decode()
    )
    manifest = {
        "source_run_artifacts": {freeze.RUN: {"files": dict(pins[0])}},
        "committed_snapshot_artifacts": {
            "us_reference_outputs.csv": sha("MOCK base\n")
        },
        "audit_annotation_artifacts": {"files": {freeze.EXPLANATIONS: explained}},
    }
    return SimpleNamespace(
        root=tmp_path / "stage",
        us=us,
        run=run,
        annotations=bundle / "annotations",
        manifest=manifest,
        receipt={"files": files},
        bound=bound,
    )


def test_a_staged_exclusion_record_that_is_not_the_release_s_is_refused(small_stage):
    stage, record = small_stage, "MOCK release\n"

    def verify() -> str:
        return freeze.verify_release_exclusions(stage.root, stage.receipt, record)

    assert verify() == sha(record)
    write(stage.us / freeze.EXCLUSIONS, "MOCK: one drop left out\n")
    with stops(f"Staged {freeze.EXCLUSIONS} is not the {ENGINE} build's record"):
        verify()
    write(stage.us / freeze.EXCLUSIONS, record)
    stage.receipt["files"] = {}
    with stops("Strict export receipt does not bind"):
        verify()
    stage.receipt["files"] = {stage.bound: sha(record)}
    for prepared in (
        {"files": {}},
        {"files": stage.receipt["files"], "exclusions_installed": {"MOCK": 1}},
    ):
        write(stage.root / "stage.json", json.dumps(prepared))
        with stops("exclusion record, or records an exclusion install"):
            verify()
    d.RELEASE_REFERENCE_SHA256[freeze.EXCLUSIONS] = "0" * 64
    with stops("does not match its pin"):
        verify()


def test_a_reference_file_or_pin_that_is_not_the_release_s_is_refused(small_stage):
    stage, manifest = small_stage, small_stage.manifest

    def verify() -> None:
        freeze.verify_references(stage.us, stage.run, manifest, sha("MOCK release\n"))

    verify()
    households = next(
        name
        for name in d.BASE_REFERENCE_SHA256
        if name not in d.UPGRADED_REFERENCE_FILES
    )
    for name in (d.CSV_NAME, d.META_NAME, freeze.EXCLUSIONS, households):
        for folder, whose in ((stage.us, "Staged"), (stage.run, "Committed")):
            held = (folder / name).read_text()
            write(folder / name, "MOCK: a value moved\n")
            with stops(f"{whose} {name} changed"):
                verify()
            write(folder / name, held)
        pins = manifest["source_run_artifacts"][freeze.RUN]["files"]
        held = pins[name]
        pins[name] = "0" * 64
        with stops(f"Manifest pin for {name} is"):
            verify()
        pins[name] = held
    for part, name in (
        (manifest["committed_snapshot_artifacts"], "us_reference_outputs.csv"),
        (manifest["audit_annotation_artifacts"]["files"], freeze.EXPLANATIONS),
    ):
        held = part[name]
        part[name] = "0" * 64
        with stops(f"Manifest pin for {name} is neither"):
            verify()
        part[name] = held
    write(stage.run.parents[1] / "us_reference_outputs.csv", "MOCK: moved\n")
    with stops("Committed us_reference_outputs.csv changed"):
        verify()


def test_the_accepted_answers_are_the_releases_and_committed_with_their_pin(
    small_stage,
):
    stage, name = small_stage, freeze.READINGS
    pins = stage.manifest["source_run_artifacts"][freeze.RUN]["files"]

    def verify() -> None:
        freeze.verify_references(
            stage.us, stage.run, stage.manifest, sha("MOCK release\n")
        )

    verify()
    committed = write(stage.run / name, "MOCK readings\n")
    with stops(f"Committed {name} and its manifest pin must both be this release's"):
        verify()
    pins[name] = sha("MOCK readings\n")
    verify()
    write(committed, "MOCK: another list\n")
    with stops(f"Committed {name} and its manifest pin must both be"):
        verify()
    pins[name] = sha("MOCK: another list\n")
    with stops(f"Committed {name} and its manifest pin must both be"):
        verify()
    committed.unlink()
    with stops(f"the file is absent and the pin {pins[name]}"):
        verify()
    del pins[name]
    verify()
    write(stage.us / name, "MOCK: another list\n")
    with stops(f"Staged {name} changed"):
        verify()
    (stage.us / name).unlink()
    with stops(f"Staged {name} changed"):
        verify()


def test_an_edited_explanation_is_refused(small_stage):
    stage, name = small_stage, freeze.EXPLANATIONS
    freeze.verify_explanations(stage.annotations, stage=stage.root)
    write(stage.annotations / name, "MOCK explanations, edited\n")
    with stops(f"Staged {name} is not what the {ENGINE} build and"):
        freeze.verify_explanations(stage.annotations, stage=stage.root)
    write(stage.annotations / name, "MOCK explanations\n")
    write(stage.root / d.BUILD_COPY / name, "MOCK explanations, edited\n")
    with stops(f"Staged {name} differs from {d.BUILD_COPY}/{name}"):
        freeze.verify_explanations(stage.annotations, stage=stage.root)


def test_the_verdicts_and_what_the_judge_read_are_checked_again(monkeypatch, tmp_path):
    """The driver's two checks, on this stage and against its own seed."""
    calls, pending = [], []
    monkeypatch.setattr(d, "load_seed", lambda stage: {"MOCK": stage})
    monkeypatch.setattr(d, "verify_rendered_audit", lambda *args: calls.append(args))

    def validate(audit, *, seed):
        calls.append((audit, seed))
        return pending

    monkeypatch.setattr(d, "validate_verdicts", validate)
    freeze.verify_verdicts(tmp_path)
    seed = {"MOCK": tmp_path}
    assert calls == [(tmp_path, seed), (tmp_path / "audit", seed)]
    pending.append("MOCK_case")
    with stops("1 staged verdicts fail validation"):
        freeze.verify_verdicts(tmp_path)


@pytest.mark.parametrize("mark", ["[LEAD: MOCK rewrite]", "STAND-IN: MOCK text"])
@pytest.mark.parametrize(
    "where",
    [
        "amendment",
        "note",
        "restated",
        "decision",
        "reading",
        "narrative",
        "explanation",
    ],
)
def test_unwritten_text_stops_the_freeze(where, mark, tmp_path, monkeypatch):
    """Wherever a person writes it: an amendment or that file's note, a decision or the
    record behind a restated one, an accepted answer's source, or an explanation
    corrected by hand."""
    stage, annotations = tmp_path / "stage", tmp_path / "annotations"
    monkeypatch.setattr(freeze, "ROOT", tmp_path)
    monkeypatch.setattr(d, "HAND_NARRATIVES_PATH", Path("hand.json"))
    amendments = {"note": "MOCK", "amendments": [{"new": "MOCK wording"}]}
    files = {
        "amendment": (stage / d.AMENDMENTS, amendments),
        "restated": (stage / d.RESTATED, {"cases": {"MOCK": ["MOCK verdict"]}}),
        "decision": (annotations / freeze.ADJUDICATIONS, {"adjudications": []}),
        "reading": (tmp_path / "us" / freeze.READINGS, {"source": "MOCK source"}),
        "narrative": (tmp_path / "hand.json", {"MOCK|output": "MOCK words"}),
    }
    for path, held in files.values():
        write(path, json.dumps(held))
    text = write(annotations / freeze.EXPLANATIONS, "MOCK header\nMOCK words\n")

    def check(rehearsal: bool = False) -> None:
        facts = dataclasses.replace(d.FACTS, rehearsal=rehearsal)
        monkeypatch.setattr(d, "FACTS", facts)
        freeze.verify_no_marks(stage, annotations)

    check()
    if where == "explanation":
        path = write(text, f"MOCK header\n{mark}\n")
    else:
        path = files["amendment" if where == "note" else where][0]
        held = path.read_text()
        write(path, held.replace("MOCK", mark) if "MOCK" in held else f'["{mark}"]')
    if where == "note":
        write(path, json.dumps({**amendments, "note": mark}))
    with pytest.raises(ReleaseFactsError, match=f"^{re.escape(path.name)}: "):
        check()
    check(rehearsal=True)


@pytest.fixture
def small_record(tmp_path, monkeypatch):
    """The base release's record cut to two decisions, one drop and one scored case,
    in a MOCK release that decides nothing."""
    record = d.base_adjudication_record()
    dropped = {d.spec_key(item): item for item in BASE_RECORDS}
    entries = record["adjudications"]
    drop = next(e for e in entries if d.spec_key(e) in dropped)
    scored = next(e for e in entries if not e.get("excluded_from_scoring"))
    base = {
        **{k: v for k, v in record.items() if k != "exclusion_decisions"},
        "adjudications": [e for e in entries if e in (drop, scored)],
    }
    us = tmp_path / "us"
    listed = {**d.base_exclusion_record(), "exclusions": [dropped[d.spec_key(drop)]]}
    write(us / freeze.EXCLUSIONS, json.dumps(listed))
    write(tmp_path / "cases.jsonl", "")
    monkeypatch.setattr(d, "base_adjudication_record", lambda: copy.deepcopy(base))
    departed: set = set()
    monkeypatch.setattr(
        d, "base_adjudications", lambda: copy.deepcopy(base["adjudications"])
    )
    monkeypatch.setattr(d, "rescored_outputs", lambda: departed)
    monkeypatch.setattr(d, "returned_exclusions", lambda: dict.fromkeys(departed, {}))
    monkeypatch.setattr(d, "ruled_exclusions", lambda: [])
    monkeypatch.setattr(d, "triage_items", lambda spec=None: [])
    monkeypatch.setattr(d, "resolution_items", lambda spec=None: {})

    def verify(change=None) -> int:
        held = copy.deepcopy(base)
        if change is not None:
            change(held["adjudications"])
        held["date_conventions"] = d.release_date_conventions(
            held["date_conventions"],
            d.decision_wave(d.triage_items()),
            entries=held["adjudications"],
        )
        staged = write(tmp_path / freeze.ADJUDICATIONS, d.record_text(held))
        return freeze.verify_adjudication_record(
            staged, us, frozenset(), [], tmp_path / "cases"
        )

    return SimpleNamespace(verify=verify, us=us, drop=drop, departed=departed)


def test_the_decision_on_a_returned_output_leaves_the_record(small_record):
    """An output the release scores again takes its record and its decision with it."""
    key = d.spec_key(small_record.drop)
    small_record.departed.add(key)
    path = small_record.us / freeze.EXCLUSIONS
    write(path, json.dumps({**json.loads(path.read_text()), "exclusions": []}))
    with stops("Staged adjudications add decisions the spec does not list"):
        small_record.verify()

    def without(entries):
        entries[:] = [e for e in entries if d.spec_key(e) != key]

    assert small_record.verify(without) == 0


def test_a_decision_the_release_does_not_list_is_refused(small_record):
    """An added, edited or dropped decision, or a drop the record doesn't hold."""
    assert small_record.verify() == 0

    def added(entries):
        scored = next(e for e in entries if not e.get("excluded_from_scoring"))
        entries.append({**scored, "scenario_id": "MOCK_scenario"})

    def reasoned(entries):
        entries[0]["reasoning"] += " MOCK: a sentence nobody listed."

    for change, message in (
        (added, "Staged adjudications add decisions the spec does not list"),
        (reasoned, "Staged adjudications change recorded decisions beyond"),
        (
            lambda entries: entries.pop(0),
            "Staged adjudications drop recorded decisions",
        ),
    ):
        with stops(message):
            small_record.verify(change)
    held = json.loads((small_record.us / freeze.EXCLUSIONS).read_text())
    extra = next(r for r in BASE_RECORDS if r not in held["exclusions"])
    held["exclusions"].append(extra)
    write(small_record.us / freeze.EXCLUSIONS, json.dumps(held))
    with pytest.raises((SystemExit, ValueError), match="disagree on"):
        small_record.verify()


@pytest.fixture
def small_audit(tmp_path, monkeypatch):
    """A MOCK audit of two cases, one the base release published and one judged for
    this release, with the annotation files triage writes for them."""
    from policybench.audit import collect_audit, prepare_audit

    us, audit = tmp_path / "bundle/us", tmp_path / "audit"
    us.mkdir(parents=True)
    outputs = pd.DataFrame(
        {"scenario_id": ["s0", "s1"], "variable": "snap", "value": [100.0, 300.0]}
    )
    outputs.to_csv(us / d.CSV_NAME, index=False)
    outputs[d.KEY].assign(
        model="MOCK", prediction=5.0, explanation="MOCK", error=None
    ).to_csv(us / "predictions.csv", index=False)
    cases = prepare_audit(us, audit, template_version=d.JUDGE_TEMPLATE_VERSION)
    for case in cases:
        verdict = {
            "reference_suspect": False,
            "reference_bug_hypothesis": "",
            "case_failure_source": "llm_error",
            "case_failure_subtype": "thresholds_rates",
            "rationale": "MOCK: the model used the wrong limit.",
            "models": [
                {
                    "model": "MOCK",
                    "diagnosis": f"MOCK: it missed {case.scenario_id}.",
                    "failure_source": "llm_error",
                    "failure_subtype": "thresholds_rates",
                }
            ],
        }
        write(audit / "cases" / case.case_id / "verdict.json", json.dumps(verdict))
    new = next(case.case_id for case in cases if case.scenario_id == "s1")
    # The base release published the first case only, in words since reworded.
    collected = collect_audit(us, audit)
    published = (
        collected["row"].query("scenario_id == 's0'").copy(),
        collected["case"]
        .rename(
            columns={
                "case_failure_source": "case_failure_sources",
                "case_failure_subtype": "case_failure_subtypes",
            }
        )
        .query("scenario_id == 's0'")
        .copy(),
    )
    published[0]["annotation"] = "MOCK: the published wording."
    monkeypatch.setattr(
        d, "base_annotation_frames", lambda: tuple(f.copy() for f in published)
    )
    annotations = us.parent / "annotations"
    write(annotations / freeze.ADJUDICATIONS, json.dumps({"adjudications": []}))
    rejudged = frozenset({new})
    frames = d.annotation_frames(collected, rejudged, [], [])
    names = ("us_audit_row_annotations.csv", "us_case_notes.csv")
    for name, frame in zip(names, frames, strict=True):
        write(annotations / name, d.annotation_csv_text(frame))

    def verify() -> None:
        freeze.verify_annotation_amendments(annotations, [], audit, rejudged)

    return SimpleNamespace(verify=verify, annotations=annotations, audit=audit)


def test_the_value_a_miss_was_judged_against_is_held_to_the_audit(small_audit):
    """The judge read s1's miss against another accepted answer than its reference.
    The rows say which, and a file that doesn't, or names another, is refused."""
    path = small_audit.audit / "cases.jsonl"
    cases = [json.loads(line) for line in path.read_text().splitlines()]
    for case in cases:
        if case["scenario_id"] == "s1":
            case["scored_against"] = {"MOCK": "$250.00"}
    write(path, "".join(json.dumps(case) + "\n" for case in cases))
    references = {"s0": "$100.00", "s1": "$300.00"}
    against = {"s0": "", "s1": "$250.00"}
    by_model = {"s0": "", "s1": json.dumps({"MOCK": "$250.00"})}
    for name, columns in (
        ("us_case_notes.csv", ("case_judged_reference", "case_scored_against")),
        ("us_audit_row_annotations.csv", ("judged_reference", "scored_against")),
    ):
        with stops(f"Staged {name} is not what triage builds"):
            small_audit.verify()
        text = (small_audit.annotations / name).read_text()
        notes = pd.read_csv(io.StringIO(text), keep_default_na=False)
        named = by_model if columns[0].startswith("case") else against
        for column, values in zip(columns, (references, named), strict=True):
            notes[column] = notes["scenario_id"].map(values)
        write(small_audit.annotations / name, d.annotation_csv_text(notes))
    small_audit.verify()
    held = (small_audit.annotations / name).read_text()
    write(small_audit.annotations / name, held.replace("$250.00", "$260.00"))
    with stops(f"Staged {name} is not what triage builds") as refused:
        small_audit.verify()
    assert "scored_against" in str(refused.value)


@pytest.mark.parametrize(
    "name, old, new, named",
    [
        ("us_audit_row_annotations.csv", "it missed s1", "it met s1", "annotation"),
        ("us_audit_row_annotations.csv", "the published", "an edited", "annotation"),
        ("us_audit_row_annotations.csv", "llm_error", "benchmark_issue", "source"),
        ("us_case_notes.csv", "the wrong limit", "the right limit", "case_annotation"),
    ],
)
def test_an_edited_annotation_is_refused(small_audit, name, old, new, named):
    small_audit.verify()
    path = small_audit.annotations / name
    held = path.read_text()
    assert old in held
    write(path, held.replace(old, new, 1))
    with stops(f"Staged {name} is not what triage builds") as refused:
        small_audit.verify()
    assert named in str(refused.value)


@pytest.fixture
def small_payload(tmp_path, monkeypatch):
    """A MOCK bundle, and the payload a MOCK build makes from it."""
    bundle = tmp_path / "publish" / freeze.RUN
    answers = write(bundle / "us/predictions.csv", "MOCK,97.5\n")
    outside = write(tmp_path / "inputs/MOCK.csv", "MOCK\n")

    def build(folder: Path, live: dict, **_) -> dict:
        model, score = (folder / "us/predictions.csv").read_text().strip().split(",")
        row = {"model": model, "exact": float(score)}
        return {"countries": {"us": {"modelStats": [row]}}, "live": live}

    def on_a_copy(folder: Path, live: dict, **kwargs) -> dict:
        assert not folder.is_relative_to(tmp_path)
        assert kwargs["reopened"] == {"MOCK settled"}
        assert {path.name for path in folder.iterdir()} == {"us"}
        return build(folder, live, **kwargs)

    for name, result in {
        "build_payload": on_a_copy,
        "unkept_cases": lambda stage: frozenset({"MOCK settled"}),
        "decided_cases": frozenset,
        "queued_reworded_notes": frozenset,
    }.items():
        monkeypatch.setattr(d, name, result)
    payload = write(tmp_path / "payload.json", d.payload_text(build(bundle, {})))
    receipt = {
        "files": {
            str(path.relative_to(tmp_path)): freeze.digest(path)
            for path in (answers, outside)
        }
    }

    def verify() -> None:
        freeze.rebuild_payload(tmp_path, receipt, payload, {})

    return SimpleNamespace(verify=verify, payload=payload, answers=answers)


def test_an_edited_payload_is_refused(small_payload):
    """A payload edited after the export, whose own hash was written again."""
    small_payload.verify()
    held = small_payload.payload.read_text()
    write(small_payload.payload, held.replace("97.5", "98.5"))
    with stops("is not what export builds from the bound bundle") as refused:
        small_payload.verify()
    assert "payload.countries.us.modelStats[0 MOCK].exact" in str(refused.value)
    write(small_payload.payload, held + "\n")
    with stops("its serialization"):
        small_payload.verify()
    write(small_payload.payload, held)
    write(small_payload.answers, "MOCK,98.5\n")
    with stops("Staged evidence changed since strict export"):
        small_payload.verify()


# --- What the freezer wrote -------------------------------------------------------


@pytest.fixture
def frozen(tmp_path, monkeypatch):
    """A MOCK frozen snapshot that states the release, and verify_frozen on it."""
    stage, snapshot, annotations = (
        tmp_path / name for name in ("stage", "snapshot", "annotations")
    )
    staged = stage / "publish" / freeze.RUN / "annotations"
    record = {
        "adjudications": [
            {"reference_verdict": "unlisted_input"},
            {"reference_verdict": "later_law"},
            {"reasoning": "MOCK, no reference verdict"},
        ],
        "exclusion_decisions": [{"MOCK": 1}],
    }
    for folder in (staged, annotations):
        for name in (*freeze.ANNOTATION_CSVS, freeze.EXPLANATIONS):
            write(folder / name, "MOCK\n")
        write(folder / freeze.ADJUDICATIONS, json.dumps(record))
    write(annotations / freeze.COMMITTED_AMENDMENTS, "MOCK amendments")
    write(snapshot / "model_serving_config.json", "{}")
    pins = dict.fromkeys(d.RELEASE_REFERENCE_SHA256, "MOCK pin")
    monkeypatch.setattr(d, "RELEASE_REFERENCE_SHA256", pins)
    monkeypatch.setitem(vars(d), "UPGRADED_EXPLANATIONS_SHA256", "MOCK explanations")
    monkeypatch.setattr(d, "verify_record_form", lambda *_: None)
    monkeypatch.setattr(d, "triage_items", lambda: [])
    monkeypatch.setattr(freeze, "verify_committed_references", lambda path: None)
    monkeypatch.setattr(freeze, "committed_amendments", lambda _: b"MOCK amendments")
    monkeypatch.setattr(freeze, "serving_problems", lambda *_: [])
    monkeypatch.setattr(freeze, "manifest_problems", lambda *_: [])
    monkeypatch.setattr(freeze, "verify_exclusion_summary", lambda *_: None)
    refresh = {"policyengine_us_version": "MOCK engine", "date": "MOCK day"}
    monkeypatch.setattr(freeze, "upgraded_reference_refresh", lambda _: dict(refresh))
    artifact = dict.fromkeys(("tag", "asset", "url", "sha256", "bytes"), "MOCK")
    manifest = {
        "snapshot_date": DAY,
        "scope": {"models": freeze.BOARD_MODELS},
        "model_response_date": "MOCK window",
        "reference_exclusions": {},
        "reference_readings": {
            "file": freeze.READINGS,
            "households": 2,
            "outputs": 3,
            "note": "MOCK",
        },
        "published_dashboard_artifact": artifact,
        "live_dashboard_artifact": {**artifact, "derivation": "MOCK"},
        "source_run_artifacts": {freeze.RUN: {"files": dict(pins)}},
        "committed_snapshot_artifacts": {"us_reference_outputs.csv": "MOCK pin"},
        "reference_output_refresh": {**refresh, "snapshot_date": DAY},
        "audit_annotation_artifacts": {
            "files": {freeze.EXPLANATIONS: "MOCK explanations"},
            "judge_provenance": {"cases_judged": 7},
            "developer_adjudications": {
                "cases": 3,
                "excluded_without_verdict": 1,
                "by_reference_verdict": {"later_law": 1, "unlisted_input": 1},
            },
        },
    }

    def verify(change=None) -> None:
        held = copy.deepcopy(manifest)
        if change is not None:
            change(held)
        write(snapshot / "manifest.json", json.dumps(held))
        freeze.verify_frozen(
            stage=stage,
            snapshot=snapshot,
            annotations=annotations,
            exclusions_sha256="MOCK pin",
            exclusions=[],
            readings=MOCK_READINGS,
            judged=7,
            pointer=artifact,
            window="MOCK window",
            snapshot_date=DAY,
            previous_serving={},
            incumbents=set(),
            runs={},
        )

    return SimpleNamespace(verify=verify, annotations=annotations)


@pytest.mark.parametrize(
    ("path", "named"),
    [
        (("snapshot_date",), "snapshot_date"),
        (("scope", "models"), "scope.models"),
        (("model_response_date",), "model_response_date"),
        (("reference_output_refresh", "snapshot_date"), "refresh.snapshot_date"),
        (("reference_output_refresh", "date"), "refresh.date"),
        (
            ("audit_annotation_artifacts", "judge_provenance", "cases_judged"),
            "cases_judged",
        ),
        *(
            (
                ("audit_annotation_artifacts", "developer_adjudications", field),
                f"developer_adjudications.{field}",
            )
            for field in ("cases", "excluded_without_verdict", "by_reference_verdict")
        ),
        (
            ("source_run_artifacts", freeze.RUN, "files", d.CSV_NAME),
            f"source_run_artifacts {d.CSV_NAME}",
        ),
        (
            ("audit_annotation_artifacts", "files", freeze.EXPLANATIONS),
            f"files.{freeze.EXPLANATIONS}",
        ),
    ],
)
def test_the_frozen_manifest_states_the_release(path, named, frozen):
    frozen.verify()

    def change(manifest):
        for key in path[:-1]:
            manifest = manifest[key]
        manifest[path[-1]] = "MOCK wrong"

    with pytest.raises(SystemExit, match="does not state the release") as refused:
        frozen.verify(change)
    assert named in str(refused.value)


def test_the_frozen_manifest_counts_the_accepted_answers(frozen):
    counts = {"file": freeze.READINGS, "households": 2, "outputs": 3}
    block = {**counts, "note": "MOCK"}
    freeze.verify_readings_summary({"reference_readings": block}, MOCK_READINGS)
    one = {**counts, "households": 1, "outputs": 1}
    freeze.verify_readings_summary({"reference_readings": one}, MOCK_READINGS[1:])
    message = "reference_readings disagrees with the release's record"
    for name in counts:
        wrong = {"reference_readings": {**block, name: 9}}
        with stops(message):
            freeze.verify_readings_summary(wrong, MOCK_READINGS)
    with stops(message):
        freeze.verify_readings_summary({}, MOCK_READINGS)
    for manifest in ({}, {"reference_readings": one}):
        with stops(f"{freeze.READINGS} lists no household with several answers"):
            freeze.verify_readings_summary(manifest, [])
    with stops(message):
        frozen.verify(lambda held: held.update(reference_readings=one))


def test_a_frozen_annotation_that_is_not_the_staged_one_is_refused(frozen):
    write(frozen.annotations / freeze.ANNOTATION_CSVS[0], "MOCK other\n")
    with stops(f"The frozen {freeze.ANNOTATION_CSVS[0]} is not the staged one"):
        frozen.verify()


# --- Finalize -----------------------------------------------------------------------


TIMING = str(d.SWEEP_TIMING_PATH)
MANIFEST = str(freeze.SNAPSHOT / "manifest.json")
PDF, WEB = "app/public/paper/policybench.pdf", "app/public/paper/web/"


@pytest.fixture(params=["there", "absent"])
def finalizing(request, tmp_path, monkeypatch):
    """A MOCK frozen checkout, its receipt and finalize() on them."""
    monkeypatch.setattr(freeze, "ROOT", tmp_path)
    stage = tmp_path / "stage"
    asset = "predictions.csv.gz"
    for folder in (stage, tmp_path / freeze.SNAPSHOT / "runs" / freeze.RUN):
        write(folder / asset, "MOCK rows")
    write(stage / "stage.json", "{}")
    manifest = {"snapshot_date": DAY, "rendered_paper_artifacts": {"MOCK": 1}}
    write(tmp_path / MANIFEST, json.dumps(manifest))
    write(
        tmp_path / freeze.APP_SNAPSHOT,
        json.dumps({"MOCK": "app"}, indent=2, sort_keys=True) + "\n",
    )
    # The inventory as the export writes it, on a checkout with every file that a
    # release needs. The audit files that only some need are there or not: a release
    # whose answers and references come from one engine has no comparison of two.
    tree = tmp_path / "exported"
    there = d.OPTIONAL_INPUT_FILES if request.param == "there" else ()
    for name in (*d.REPOSITORY_INPUT_FILES, *there, Path(PDF), Path(WEB, "index.html")):
        write(tree / name, "MOCK")
    bound = d.repository_input_hashes(tree)
    absent = {name for name, pin in bound.items() if pin is None}
    assert absent == {str(n) for n in d.OPTIONAL_INPUT_FILES if n not in there}
    current = {**bound, TIMING: "1" * 64, MANIFEST: "2" * 64, PDF: "3" * 64}
    receipt = {
        "repository_inputs": bound,
        "repository_postfreeze": {MANIFEST: "4" * 64, str(freeze.VERSIONS): "0" * 64},
        "postfreeze_manifest_core": freeze.manifest_core_digest(manifest),
        "predictions_asset_sha256": freeze.digest(stage / asset),
    }
    monkeypatch.setattr(freeze, "verify_committed_references", lambda path: None)
    monkeypatch.setattr(freeze, "verify_frozen_bindings", lambda manifest: None)
    monkeypatch.setattr(freeze, "verify_repository_inputs", lambda receipt: None)
    monkeypatch.setattr(d, "require_release_stage", lambda receipt: None)
    monkeypatch.setattr(d, "stage_upgrade", lambda stage: {})
    checked = []
    monkeypatch.setattr(
        d,
        "verify_publication_record",
        lambda checked_on_or_after: checked.append(checked_on_or_after),
    )
    monkeypatch.setattr(d, "repository_input_hashes", lambda root: dict(current))
    freezer = SimpleNamespace(
        rendered_paper_artifacts=lambda: {"MOCK": 1},
        app_paper_snapshot=lambda manifest: {"MOCK": "app"},
    )

    def run(snapshot_date=DAY):
        freeze.finalize(stage, receipt, freezer, snapshot_date)
        return json.loads((stage / "release-ready.json").read_text())

    return SimpleNamespace(
        run=run, receipt=receipt, current=current, checked=checked, stage=stage
    )


def test_finalize_binds_the_publication_check_and_the_paper(finalizing):
    receipt = finalizing.run()
    assert set(receipt["repository_postrender"]) == {TIMING, MANIFEST, PDF}
    assert finalizing.checked == [DAY]


@pytest.mark.parametrize("finalizing", ["absent"], indirect=True)
def test_an_optional_file_that_appears_after_the_export_stops_finalize(finalizing):
    """Its absence is bound, and no other file may be absent."""
    name = str(freeze.driver.OPTIONAL_INPUT_FILES[0])
    finalizing.current[name] = "9" * 64
    with stops(f"Finalize refuses repository changes: ['{name}']"):
        finalizing.run()
    finalizing.current[name] = None
    finalizing.receipt["repository_inputs"]["uv.lock"] = None
    with stops("Finalize requires a completed freeze with well-formed"):
        finalizing.run()


def test_finalize_needs_the_publication_check_run_after_the_export(finalizing):
    finalizing.current[TIMING] = finalizing.receipt["repository_inputs"][TIMING]
    with stops(f"{TIMING} is unchanged since export"):
        finalizing.run()


def test_finalize_refuses_any_other_change(finalizing):
    finalizing.current["uv.lock"] = "9" * 64
    with stops("Finalize refuses repository changes: ['uv.lock']"):
        finalizing.run()


def test_finalize_needs_a_completed_freeze_and_its_own_asset(finalizing):
    write(finalizing.stage / "predictions.csv.gz", "MOCK other rows")
    with stops("is not the predictions asset the freeze wrote"):
        finalizing.run()
    del finalizing.receipt["postfreeze_manifest_core"]
    with stops("Finalize requires a completed freeze"):
        finalizing.run()


def test_finalize_holds_the_manifest_to_the_snapshots_day(finalizing):
    with stops("is not the day the frozen manifest states"):
        finalizing.run(day(-1))
    finalizing.receipt["postfreeze_manifest_core"] = "0" * 64
    with stops("Manifest core changed since the completed freeze"):
        finalizing.run()


# --- The routed incumbent's saved run -------------------------------------------------


def test_the_routed_incumbents_run_is_checked_before_any_write(tmp_path, monkeypatch):
    serving = freeze.base_serving_config()
    model = "ergo-1.0"
    old = serving["models"][model]["evidence"]
    pins = json.loads(d.base_commit_blob(Path("docs/ergo/input_pins.json")))["inputs"][
        "ergo"
    ]
    assert pins["sha256"]["predictions.csv"] == old["source_predictions_sha256"]
    checkout = tmp_path / "worktrees/release"
    monkeypatch.setattr(freeze, "ROOT", checkout)
    monkeypatch.setattr(
        d, "base_commit_blob", lambda _: json.dumps({"inputs": {"ergo": pins}}).encode()
    )
    source = checkout / "results/local" / pins["run"]
    source.mkdir(parents=True)
    frame = pd.DataFrame(
        [
            dict.fromkeys(freeze_snapshot.PREDICTION_EVIDENCE_COLUMNS, "1")
            | {"model": model}
        ]
    )

    def evidence():
        return freeze.incumbent_evidence(
            freeze_snapshot, serving, frame, d.SNAPSHOT / "scenarios.csv"
        )

    with stops("ergo-1.0 requires the original pinned"):
        evidence()
    state = write(
        source / "run_state.json",
        json.dumps(
            {"model": model, "treatment_fingerprint": old["treatment_fingerprint"]}
        ),
    )
    frame.to_csv(source / "predictions.csv", index=False)
    for name in pins["sha256"]:
        pins["sha256"][name] = freeze.digest(source / name)
    assert evidence() == {model: str(state)}
    # A stage makes results/local here, and the run stays in the main clone's.
    main_clone = tmp_path / "policybench/results/local" / pins["run"]
    main_clone.parent.mkdir(parents=True)
    source.rename(main_clone)
    assert evidence() == {model: str(main_clone / "run_state.json")}
    main_clone.rename(source)
    frame.loc[0, "prediction"] = "9"
    with stops("ergo-1.0 predictions differ from the stage"):
        evidence()
    state.write_text("{}")
    with stops("ergo-1.0 requires the original pinned"):
        evidence()
