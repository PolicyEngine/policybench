"""The board additions' release driver (scripts/finish_adds1125.py).

MOCK DATA: every run, incumbent row, payload row and gate record below is
synthetic. Base files (references, the adjudication record, the seed digest)
are read from git at the base commit. Nothing calls a provider, runs a gate
on a real run folder or computes a score.
"""

from __future__ import annotations

import ast
import atexit
import copy
import datetime as dt
import functools
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import finish_adds1125 as driver  # noqa: E402
import run_gates_adds1125 as gates  # noqa: E402
from restate_gpt61sol_adjudications import JUDGE_FIELDS  # noqa: E402

SNAPSHOT_PATH = driver.SNAPSHOT.relative_to(REPO)
FIVE = {
    "carbon": "gemini-4-carbon",
    "hydrogen": "gemini-4-hydrogen",
    "sol": "gpt-6.2-sol",
    "astra": "gpt-6.2-astra",
    "neon": "gemini-4-neon",
}


# The squash merge of #326, which froze release dashboard-data-20261203. Later
# releases move pyproject.toml, uv.lock and the committed references on, so
# this superseded release's tests read those files at this commit.
RELEASE_20261203_COMMIT = "b49840595777eadeeddacbb59c5d95596d77c149"


@functools.cache
def released_blob(path: Path) -> bytes:
    result = subprocess.run(
        [
            "git",
            "-C",
            str(REPO),
            "show",
            f"{RELEASE_20261203_COMMIT}:{path.as_posix()}",
        ],
        check=True,
        capture_output=True,
    )
    return result.stdout


@functools.cache
def released_checkout() -> Path:
    """Release 20261203's committed engine pins, references and pointer."""
    root = Path(tempfile.mkdtemp(prefix="policybench-adds1125-20261203-"))
    atexit.register(shutil.rmtree, root, ignore_errors=True)
    timing_path = REPO / driver.REFERENCE_AUDIT / "verification/sweep_timing.json"
    record = json.loads(timing_path.read_text())["publication_check"]
    built = [name for name in record["build_sha256"] if name != "builder"]
    extra = [Path(record["output"])] if isinstance(record.get("output"), str) else []
    files = [
        Path("pyproject.toml"),
        Path("uv.lock"),
        Path("app/src/data.artifact.json"),
        *(SNAPSHOT_PATH / name for name in driver.REFERENCE_FILES),
        driver.REFERENCE_AUDIT / "verification/sweep_timing.json",
        driver.REFERENCE_AUDIT / "scripts/build_references_upgrade.py",
        *extra,
        *(driver.REFERENCE_BUILD_DIR / name for name in built),
    ]
    for rel in files:
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(released_blob(rel))
    return root


def base_blob(path: Path) -> bytes:
    return driver.base_commit_blob(path)


def base_references(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for name in driver.REFERENCE_FILES:
        (directory / name).write_bytes(base_blob(SNAPSHOT_PATH / name))
    return directory


def spec() -> dict:
    return json.loads((REPO / driver.SPEC_PATH).read_text())


# --- The release's constants, recomputed where they can be ------------------


def test_the_release_names_its_tag_base_and_five_models():
    """The tag is the spec's, so a tag change at the freeze is one edit to
    RELEASE_TAG and one to the spec (review r1, r1-finish-5)."""
    assert driver.RELEASE_TAG == spec()["release_tag"]
    assert driver.RELEASE_TAG.startswith("dashboard-data-")
    assert driver.BASE_TAG == "dashboard-data-20261111"
    assert driver.BASE_COMMIT == "e61eea4ca98eee51473e86990f5788410d3e028c"
    assert driver.MODELS == FIVE
    assert (driver.BASE_MODELS, driver.BOARD_MODELS) == (52, 57)
    assert (driver.BASE_EXCLUSIONS, driver.NEW_EXCLUSIONS) == (50, 0)
    assert (driver.RELEASE_EXCLUSIONS, driver.RELEASE_SCORED) == (50, 1934)
    assert driver.JUDGE_TEMPLATE_VERSION == 2
    assert spec()["release_tag"] == driver.RELEASE_TAG
    assert spec()["base_tag"] == driver.BASE_TAG
    assert spec()["base_sha256"] == driver.BASE_SHA256
    # The one pin a triage decision recorded at design step 5 moves: every
    # other test that pairs the spec with release 20261111's record or
    # evidence reads a MOCK copy (docs/adds1125/design.md, "By hand"; review
    # r4, r4-round-diff-1).
    assert [
        (item["scenario_id"], item["variable"], item["adjudicated_on"])
        for item in spec()["triage_adjudications"]
    ] == [
        ("scenario_028", "state_refundable_credits", "2026-12-03"),
        ("scenario_122", "state_income_tax_before_refundable_credits", "2026-12-03"),
    ]
    # The tag is defined once in code: the freeze and the dating step read it.
    day = driver.RELEASE_TAG.removeprefix("dashboard-data-")
    for name in ("freeze_adds1125.py", "date_adds1125_judge_verdicts.py"):
        assert day not in (REPO / "scripts" / name).read_text(), name


def test_the_base_pins_are_release_20261111s_bytes():
    """Each reference file at the base commit has its pin; the exclusion
    record holds 50 records and spells as exclusions_text spells it; release
    20261203's committed snapshot holds the base's or this release's pins."""
    snapshot = released_checkout() / SNAPSHOT_PATH
    for name, pin in driver.BASE_REFERENCE_SHA256.items():
        assert hashlib.sha256(base_blob(SNAPSHOT_PATH / name)).hexdigest() == pin
        assert driver.digest(snapshot / name) in {
            pin,
            driver.RELEASE_REFERENCE_SHA256[name],
        }
    record = driver.base_exclusion_record()
    assert len(record["exclusions"]) == 50
    assert (
        hashlib.sha256(driver.exclusions_text(record).encode()).hexdigest()
        == driver.BASE_REFERENCE_SHA256["reference_exclusions.json"]
    )
    assert driver.digest(driver.SEED_DIGEST) == driver.SEED_DIGEST_SHA256
    pointer = json.loads(base_blob(Path("app/src/data.artifact.json")))
    assert (pointer["tag"], pointer["sha256"]) == (driver.BASE_TAG, driver.BASE_SHA256)


def release_references(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for name in driver.REFERENCE_FILES:
        if name in driver.UPGRADED_REFERENCE_FILES:
            (directory / name).write_bytes(
                (REPO / driver.REFERENCE_BUILD_DIR / name).read_bytes()
            )
        else:
            (directory / name).write_bytes(base_blob(SNAPSHOT_PATH / name))
    return directory


@pytest.mark.parametrize("name", list(driver.RELEASE_REFERENCE_SHA256))
def test_a_reference_file_that_is_not_the_bases_is_refused(tmp_path, name):
    """Both base (20261111) and upgraded (2.165.7) reference pins stop on one
    changed byte in any reference file."""
    base_dir = base_references(tmp_path / "base-refs")
    driver.verify_base_reference_pins(base_dir, "base reference")
    path = base_dir / name
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(
        SystemExit, match=f"{name} does not match its 20261111 base pin"
    ):
        driver.verify_base_reference_pins(base_dir, "base reference")

    rel_dir = release_references(tmp_path / "rel-refs")
    driver.verify_reference_pins(rel_dir, "staged reference")
    rel_path = rel_dir / name
    rel_path.write_bytes(rel_path.read_bytes() + b" ")
    with pytest.raises(SystemExit, match=f"{name} does not match its pin"):
        driver.verify_reference_pins(rel_dir, "staged reference")


def test_the_exclusion_pin_has_no_release_override():
    """finish_fable52 let the release's exclusion record replace the base's;
    this driver takes no such argument."""
    import inspect

    assert list(inspect.signature(driver.verify_reference_pins).parameters) == [
        "directory",
        "label",
    ]
    for removed in (
        "spec_records",
        "build_release_exclusions",
        "install_exclusions",
        "write_release_exclusions",
        "release_exclusions_sha256",
        "exclusion_entry",
        "exclusion_scope_problems",
        "adjudicate_exclusions",
    ):
        assert not hasattr(driver, removed), removed
    with pytest.raises(SystemExit):
        driver.parse_args(["--step", "install-exclusions", "--stage-dir", "x"])
    with pytest.raises(SystemExit):
        driver.parse_args(["--step", "adjudicate-exclusions", "--stage-dir", "x"])


# --- The upgraded engine and the 2026-12-03 audit's publication record --------

TIMING = driver.REFERENCE_AUDIT / "verification/sweep_timing.json"
BUILDER = driver.REFERENCE_AUDIT / "scripts/build_references_upgrade.py"
CSV_NAME, META_NAME, EXCLUSIONS_NAME = driver.BUILD_REFERENCE_FILES


@pytest.fixture
def engine_root(tmp_path):
    """A synthetic checkout root: copies of the committed files the engine-pin
    and publication-record gates read."""
    root = tmp_path / "root"
    record = json.loads((REPO / TIMING).read_text())["publication_check"]
    built = [name for name in record["build_sha256"] if name != "builder"]
    extra = [Path(record["output"])] if isinstance(record.get("output"), str) else []
    for relative in (
        Path("pyproject.toml"),
        Path("uv.lock"),
        BUILDER,
        TIMING,
        *extra,
        *(driver.REFERENCE_BUILD_DIR / name for name in built),
    ):
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if relative in (Path("pyproject.toml"), Path("uv.lock")):
            target.write_bytes(released_blob(relative))
        else:
            shutil.copyfile(REPO / relative, target)
    return root


def _edit_record(root: Path, edit) -> None:
    path = root / TIMING
    timing = json.loads(path.read_text())
    edit(timing["publication_check"])
    path.write_text(json.dumps(timing))


def test_the_build_pins_are_the_builds_own_files():
    """The 2026-12-03 build's three files match BUILD_REFERENCE_SHA256 and
    RELEASE_REFERENCE_SHA256, keeping release 20261111's exact 50 exclusions."""
    for name in driver.BUILD_REFERENCE_FILES:
        assert (
            driver.BUILD_REFERENCE_SHA256[name] == driver.RELEASE_REFERENCE_SHA256[name]
        )
        path = REPO / driver.REFERENCE_BUILD_DIR / name
        assert driver.digest(path) == driver.BUILD_REFERENCE_SHA256[name]
    build_exclusions = driver.release_exclusion_record()
    assert len(build_exclusions["exclusions"]) == 50
    assert (
        build_exclusions["exclusions"] == driver.base_exclusion_record()["exclusions"]
    )


def test_the_base_engine_and_publication_record_pass_on_the_committed_files(
    engine_root,
):
    driver.verify_base_engine(engine_root)
    record = driver.verify_publication_record(engine_root)
    assert {
        name: record["build_sha256"][name] for name in driver.BUILD_REFERENCE_FILES
    } == driver.BUILD_REFERENCE_SHA256
    # And on release 20261203's committed checkout, as prepare and every later
    # step read them.
    checkout = released_checkout()
    driver.verify_base_engine(checkout)
    driver.verify_publication_record(checkout)


def test_a_committed_sidecar_off_the_base_stops_the_base_engine_gate(engine_root):
    path = engine_root / driver.REFERENCE_BUILD_DIR / META_NAME
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(SystemExit, match="is off its pin"):
        driver.verify_base_engine(engine_root)


def _set(field, value):
    return lambda record: record.__setitem__(field, value)


def _pin(name, value):
    return lambda record: record["build_sha256"].__setitem__(name, value)


def _valid_newer_engine(root: Path, engine: str = "9.0.0"):
    """Populate a complete newer-engine publication check record and its bound
    output CSV matching the pinned build under ``root``."""
    import csv

    from policybench.reference_exclusions import (
        exclusion_keys,
        load_reference_exclusions,
    )

    ver = engine.replace(".", "_")
    rel = (
        "reference_audit/2026-12-03-engine-upgrade/verification/"
        f"publication_check_{ver}.csv"
    )
    out = root / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    build_dir = root / driver.REFERENCE_BUILD_DIR
    exclusions = load_reference_exclusions(build_dir)
    excl_keys = exclusion_keys(exclusions)
    release_ver = driver.RELEASE_ENGINE.removeprefix(driver.ENGINE_PREFIX)
    rows = [
        "scenario_id,state,variable,reference_engine,engine,reference_value,value,delta,same,scored"
    ]
    with (build_dir / CSV_NAME).open(encoding="utf-8", newline="") as src:
        for row in csv.DictReader(src):
            scored = (row["scenario_id"], row["variable"]) not in excl_keys
            val = repr(float(row["value"]))
            rows.append(
                f"{row['scenario_id']},XX,{row['variable']},{release_ver},{engine},"
                f"{val},{val},0.0,True,{scored}"
            )
    out.write_text("\n".join(rows) + "\n")
    out_sha = driver.digest(out)

    def edit(record):
        record.update(
            engine=engine,
            outputs=driver.BASE_OUTPUTS,
            same=driver.BASE_OUTPUTS,
            scored_outputs=driver.BASE_SCORED,
            scored_same=driver.BASE_SCORED,
            scored_differ=[],
            output=rel,
            output_sha256=out_sha,
            check_sweep={
                "builder_sha256": driver.REFERENCE_BUILDER_SHA256,
                "engine_install": {
                    "version": engine,
                    "files_verified": 100,
                    "editable": False,
                    "imported_from_package": True,
                    "fresh_bytecode_cache": True,
                },
            },
        )

    return edit


@pytest.mark.parametrize(
    "edit, accepted",
    [
        (_set("engine", "2.165.7"), True),
        (lambda r: r.update(engine="2.165.7", scored_differ=[]), True),
        (lambda r: r.update(engine="2.165.7", scored_differ=["moved"]), False),
        (lambda r: r.update(engine="2.165.7", scored_differ=None), False),
        # Unsupported newer-engine record without full sweep/output proof is refused.
        (
            lambda r: (
                r.update(engine="9.0.0", scored_differ=[]),
                r.pop("check_sweep", None),
                r.pop("output", None),
                r.pop("output_sha256", None),
            ),
            False,
        ),
        (lambda r: r.update(engine="9.0.0", scored_differ=[["scenario_122"]]), False),
        (lambda r: r.update(engine="9.0.0", scored_differ=None), False),
        (lambda r: (r.update(engine="9.0.0"), r.pop("scored_differ", None)), False),
        (_set("engine", "2.165.6"), False),
        (_set("engine", "2.60.0"), False),
        (_set("engine", "unknown"), False),
        (_pin(CSV_NAME, "0" * 64), False),
        (_pin(META_NAME, "0" * 64), False),
        (_pin(EXCLUSIONS_NAME, driver.BASE_REFERENCE_SHA256[EXCLUSIONS_NAME]), False),
        (_pin("builder", "0" * 64), False),
        (lambda r: r["build_sha256"].pop(CSV_NAME), False),
    ],
)
def test_the_publication_record_must_name_the_build_and_a_safe_engine(
    engine_root, edit, accepted
):
    _edit_record(engine_root, edit)
    if accepted:
        driver.verify_publication_record(engine_root)
    else:
        with pytest.raises(SystemExit):
            driver.verify_publication_record(engine_root)


def test_newer_engine_publication_record_requires_bound_sweep_and_output(engine_root):
    """A newer-engine check passes only with scored_same == 1934, a bound
    comparison output file on disk matching every pinned scored reference on
    the checked engine, and a verified non-editable check_sweep."""
    _edit_record(engine_root, _valid_newer_engine(engine_root, "9.0.0"))
    driver.verify_publication_record(engine_root)

    # Dropping or tampering any required sweep or CSV proof stops verification.
    csv_rel = (
        "reference_audit/2026-12-03-engine-upgrade/verification/"
        "publication_check_9_0_0.csv"
    )
    csv_path = engine_root / csv_rel

    def _rewrite_csv(transform):
        def tamper(record):
            csv_path.write_text(transform(csv_path.read_text()))
            record["output_sha256"] = driver.digest(csv_path)

        return tamper

    for tamper in (
        lambda r: r.update(scored_same=driver.BASE_SCORED - 1),
        lambda r: r.update(same=driver.BASE_OUTPUTS - 1),
        lambda r: r.pop("same"),
        lambda r: r.update(same=str(driver.BASE_OUTPUTS)),
        lambda r: r.update(output_sha256="0" * 64),
        lambda r: csv_path.unlink(),
        lambda r: r.pop("check_sweep"),
        lambda r: r["check_sweep"].update(builder_sha256="0" * 64),
        lambda r: r["check_sweep"]["engine_install"].update(editable=True),
        lambda r: r["check_sweep"]["engine_install"].update(version="8.9.9"),
        # Header-only CSV (even with matching sha256) must be refused.
        _rewrite_csv(lambda text: text.splitlines()[0] + "\n"),
        # CSV claiming a different engine must be refused.
        _rewrite_csv(lambda text: text.replace(",9.0.0,", ",8.9.9,")),
        # CSV with same=False / nonzero delta on a scored output must be refused.
        _rewrite_csv(lambda text: text.replace(",0.0,True,True", ",1.0,False,True", 1)),
        # Unchanged excluded row marked same=False with adjusted total must be refused.
        lambda r: (
            csv_path.write_text(
                csv_path.read_text().replace(",0.0,True,False", ",0.0,False,False", 1)
            ),
            r.update(
                same=driver.BASE_OUTPUTS - 1,
                output_sha256=driver.digest(csv_path),
            ),
        ),
        # Nonzero value difference (1e-10 vs 0.0) even with declared delta=0.0
        # and same=True must be refused.
        _rewrite_csv(
            lambda text: text.replace(
                ",9.0.0,0.0,0.0,0.0,True,True",
                ",9.0.0,0.0,1e-10,0.0,True,True",
                1,
            )
        ),
        # Coordinated tiny shift to BOTH reference_value and value away from
        # the pinned build (even with delta=0.0, same=True) must be refused.
        _rewrite_csv(
            lambda text: text.replace(
                ",9.0.0,0.0,0.0,0.0,True,True",
                ",9.0.0,1e-13,1e-13,0.0,True,True",
                1,
            )
        ),
    ):
        _edit_record(engine_root, _valid_newer_engine(engine_root, "9.0.0"))
        # Verify the reset fixture passes BEFORE applying each tamper so no
        # prior mutation masks a failure.
        driver.verify_publication_record(engine_root)
        _edit_record(engine_root, tamper)
        with pytest.raises(SystemExit, match="publication record disagrees"):
            driver.verify_publication_record(engine_root)


def test_the_publication_record_must_exist_and_its_build_must_be_committed(
    engine_root,
):
    built = engine_root / driver.REFERENCE_BUILD_DIR / EXCLUSIONS_NAME
    built.write_bytes(built.read_bytes() + b"\n")
    with pytest.raises(SystemExit, match="publication record disagrees"):
        driver.verify_publication_record(engine_root)
    _edit_record(engine_root, lambda record: record.clear())
    with pytest.raises(SystemExit, match="no publication_check record"):
        driver.verify_publication_record(engine_root)


def test_the_audits_builder_must_keep_its_pin(engine_root):
    path = engine_root / BUILDER
    path.write_text(path.read_text() + "# edited\n")
    with pytest.raises(SystemExit, match="builder is off its pin"):
        driver.verify_publication_record(engine_root)


@pytest.fixture
def base_timing_root(engine_root):
    """A synthetic timing record on the 2026-12-03 build with a known PyPI
    read on 2026-12-03T12:00:00Z, newest 2.165.7."""
    _edit_timing(
        engine_root,
        lambda t: (
            t["pypi"].update(
                read_at_utc="2026-12-03T12:00:00Z", newest_at_read="2.165.7"
            ),
            t["publication_check"].update(engine="2.165.7", scored_differ=[]),
        ),
    )
    return engine_root


def _read(stamp, newest="2.165.7"):
    def edit(timing):
        timing["pypi"].update(read_at_utc=stamp, newest_at_read=newest)

    return edit


def _edit_timing(root: Path, edit) -> None:
    path = root / TIMING
    timing = json.loads(path.read_text())
    edit(timing)
    path.write_text(json.dumps(timing))


@pytest.mark.parametrize(
    "edit, day, accepted",
    [
        (lambda timing: None, "2026-12-03", True),
        (lambda timing: None, "2026-12-02", True),
        (lambda timing: None, "2026-12-04", False),
        (lambda timing: None, "2026-12-10", False),
        (_read("2026-12-10T00:00:00Z"), "2026-12-10", True),
        (_read("2026-12-09T23:59:59Z"), "2026-12-10", False),
        (_read("2026-12-10T08:00:00Z", newest="2.166.0"), "2026-12-10", False),
        (_read("2026-12-10T12:00:00+00:00"), "2026-12-10", False),
        (_read(None), "2026-12-10", False),
        (_read("2026-12-10T12:00:00Z", newest=None), "2026-12-10", False),
        (lambda timing: timing.pop("pypi"), "2026-12-10", False),
    ],
)
def test_at_finalize_the_record_checks_pypis_newest_on_the_snapshot_day(
    base_timing_root, edit, day, accepted
):
    _edit_timing(base_timing_root, edit)
    driver.verify_publication_record(base_timing_root)
    if accepted:
        driver.verify_publication_record(base_timing_root, checked_on_or_after=day)
    else:
        with pytest.raises(SystemExit, match="does not check the newest"):
            driver.verify_publication_record(base_timing_root, checked_on_or_after=day)


@pytest.mark.parametrize(
    "scored_differ",
    [["scenario_122|state_refundable_credits"], None, "absent"],
    ids=["a moved scored output", "null", "no scored_differ"],
)
def test_at_finalize_a_record_on_the_bases_engine_must_move_no_scored_output(
    base_timing_root, scored_differ
):
    """A newer engine (MOCK 2.166.0) must record scored_differ == []; on the
    reference engine itself (2.165.7), absent or [] passes while None or a
    moved output stops."""

    def edit_newer(timing):
        record = timing["publication_check"]
        _valid_newer_engine(base_timing_root, "2.166.0")(record)
        if scored_differ == "absent":
            record.pop("scored_differ", None)
        else:
            record["scored_differ"] = scored_differ
        timing["pypi"].update(
            read_at_utc="2026-12-03T18:00:00Z", newest_at_read="2.166.0"
        )

    _edit_timing(base_timing_root, edit_newer)
    with pytest.raises(SystemExit, match="publication record disagrees"):
        driver.verify_publication_record(
            base_timing_root, checked_on_or_after="2026-12-03"
        )
    _edit_timing(
        base_timing_root,
        lambda timing: timing["publication_check"].update(scored_differ=[]),
    )
    record = driver.verify_publication_record(
        base_timing_root, checked_on_or_after="2026-12-03"
    )
    assert (record["engine"], record["scored_differ"]) == ("2.166.0", [])


# The spec's placeholder as the brief spells it, a literal (review r2,
# r2-round-diff-1: a case read from the spec becomes a real day once the lead
# fills it, and the test would then fail for the wrong reason).
SNAPSHOT_PLACEHOLDER = "[LEAD: the UTC day of the freeze, YYYY-MM-DD]"


@pytest.mark.parametrize(
    "day", [SNAPSHOT_PLACEHOLDER, "", "2026-11-1", "26 November 2026", 20261126]
)
def test_at_finalize_the_record_needs_a_real_day(base_timing_root, day):
    with pytest.raises(SystemExit, match="no day to hold the publication check to"):
        driver.verify_publication_record(base_timing_root, checked_on_or_after=day)


def test_every_later_step_rechecks_the_publication_record(tmp_path, monkeypatch):
    """stage_upgrade, which judge, adjudicate, provenance, triage and export
    call, verifies the installed 2.165.7 build and runs the engine and
    publication checks."""
    calls = []
    monkeypatch.setattr(driver, "verify_base_engine", lambda: calls.append("engine"))
    monkeypatch.setattr(
        driver, "verify_publication_record", lambda: calls.append("record")
    )
    driver.write_json(tmp_path / "stage.json", {})
    with pytest.raises(SystemExit, match="does not record the pinned"):
        driver.stage_upgrade(tmp_path)

    expected = driver.expected_upgrade_record()
    copy_dir = tmp_path / driver.BUILD_COPY
    copy_dir.mkdir()
    for name in driver.BUILD_REFERENCE_FILES:
        shutil.copyfile(REPO / driver.REFERENCE_BUILD_DIR / name, copy_dir / name)
    shutil.copyfile(
        REPO / driver.REFERENCE_AUDIT / "final_actions.json",
        copy_dir / "final_actions.json",
    )
    explanations = driver.build_upgraded_explanations(tmp_path)
    shutil.copyfile(explanations, copy_dir / driver.REFERENCE_EXPLANATIONS.name)

    # Without bound upgraded prompt hashes, stage_upgrade refuses.
    driver.write_json(tmp_path / "stage.json", {"references_installed": expected})
    with pytest.raises(SystemExit, match="does not bind the rebuilt upgraded"):
        driver.stage_upgrade(tmp_path)

    bound_prompts = {}
    for case in sorted(driver.UPGRADED_CASES):
        prompt = tmp_path / "audit" / "cases" / case / "prompt.md"
        prompt.parent.mkdir(parents=True, exist_ok=True)
        prompt.write_text(f"upgraded prompt for {case}\n")
        bound_prompts[case] = driver.digest(prompt)
    installed = {**expected, "upgraded_prompt_sha256": bound_prompts}
    driver.write_json(tmp_path / "stage.json", {"references_installed": installed})
    assert driver.stage_upgrade(tmp_path) == installed
    assert calls == ["engine", "record"]

    # Mutating a rebuilt upgraded prompt after install stops stage_upgrade.
    first_case = sorted(driver.UPGRADED_CASES)[0]
    (tmp_path / "audit" / "cases" / first_case / "prompt.md").write_text("stale\n")
    with pytest.raises(SystemExit, match="missing or off its bound"):
        driver.stage_upgrade(tmp_path)


def test_install_references_archives_stale_verdicts_and_resumes(tmp_path, monkeypatch):
    """install_references archives stale upgraded-case verdicts to
    rejected-verdicts/ BEFORE prepare_audit runs, leaves valid upgraded
    verdicts intact on retry, and main(--step install-references) allows
    resuming after a partial reference replacement."""
    import policybench.audit as audit_mod

    stage = tmp_path / "stage"
    bundle = stage / "publish" / driver.RUN_NAME
    (stage / "scoring").mkdir(parents=True)
    (bundle / "us").mkdir(parents=True)
    (bundle / "annotations").mkdir(parents=True)
    audit_dir = stage / "audit"

    grounding = tmp_path / "grounding.csv"
    grounding.write_text("scenario_id,variable,grounding\n")

    upgraded = sorted(driver.UPGRADED_CASES)
    rebuilt_text = {c: f"upgraded prompt bytes for {c}\n" for c in upgraded}
    rebuilt_sha = {
        c: hashlib.sha256(txt.encode("utf-8")).hexdigest()
        for c, txt in rebuilt_text.items()
    }

    # Case 0 has a stale pre-upgrade verdict; Case 1 already has a valid
    # upgraded verdict matching rebuilt_sha[upgraded[1]].
    for idx, cid in enumerate(upgraded):
        cdir = audit_dir / "cases" / cid
        cdir.mkdir(parents=True)
        if idx == 0:
            (cdir / "prompt.md").write_text("old 2.60.0 prompt\n")
            driver.write_json(cdir / "verdict.json", {"old": True})
            driver.write_json(
                cdir / "verdict.meta.json",
                {"prompt_sha256": hashlib.sha256(b"old 2.60.0 prompt\n").hexdigest()},
            )
        else:
            (cdir / "prompt.md").write_text(rebuilt_text[cid])
            driver.write_json(cdir / "verdict.json", {"upgraded": True})
            driver.write_json(
                cdir / "verdict.meta.json",
                {"prompt_sha256": rebuilt_sha[cid]},
            )

    # Build a complete prepared stage so the REAL _verify_install_inputs check
    # runs (no mock), with reference_outputs.csv ALREADY replaced on disk by its
    # 2.165.7 bytes while stage.json still records its 2.60.0 hash (simulating
    # crash mid-install before stage.json replacement).
    files: dict[str, str] = {}
    us_rel = f"publish/{driver.RUN_NAME}/us"
    for name in driver.REFERENCE_FILES:
        rel = f"{us_rel}/{name}"
        if name == CSV_NAME:
            (stage / rel).write_bytes(
                (REPO / driver.REFERENCE_BUILD_DIR / CSV_NAME).read_bytes()
            )
            files[rel] = driver.BASE_REFERENCE_SHA256[CSV_NAME]
        else:
            (stage / rel).write_text(f"staged {name}\n")
            files[rel] = driver.digest(stage / rel)
    pred_rel = f"{us_rel}/predictions.csv"
    (stage / pred_rel).write_text("model,scenario_id,variable,prediction\n")
    files[pred_rel] = driver.digest(stage / pred_rel)

    provenance: dict[str, dict] = {}
    for slug, model in driver.MODELS.items():
        idir = stage / "inputs" / slug
        idir.mkdir(parents=True)
        (idir / "predictions.csv").write_text(f"model\n{model}\n")
        fp = {"version": 3, "model": model}
        driver.write_json(idir / "run_state.json", {"treatment_fingerprint": fp})
        for name in driver.PINNED_INPUTS:
            rel = f"inputs/{slug}/{name}"
            files[rel] = driver.digest(stage / rel)
        provenance[model] = {
            "predictions_sha256": driver.digest(idir / "predictions.csv"),
            "treatment_fingerprint": fp,
        }
    driver.write_json(stage / "model-provenance.json", provenance)

    receipt = {
        "partial": False,
        "early": False,
        "seed": {},
        "files": files,
    }
    driver.write_json(stage / "stage.json", receipt)

    real_digest = driver.digest
    monkeypatch.setattr(
        driver,
        "digest",
        lambda p: driver.GROUNDING_SHA256 if p == grounding else real_digest(p),
    )
    monkeypatch.setattr(driver, "validate_stage_path", lambda *a: None)
    monkeypatch.setattr(driver, "verify_seed", lambda seed: None)
    monkeypatch.setattr(driver, "verify_base_engine", lambda: None)
    monkeypatch.setattr(driver, "verify_publication_record", lambda: None)
    monkeypatch.setattr(driver, "grounding_lookup", lambda p: {})
    monkeypatch.setattr(
        driver,
        "check_prompt_changes",
        lambda a, s: {"kept": [], "changed": [], "added": [], "removed": []},
    )
    monkeypatch.setattr(driver, "validate_verdicts", lambda *a, **k: [])

    monkeypatch.setattr(
        audit_mod,
        "build_audit_cases",
        lambda *a, **k: [SimpleNamespace(case_id=c) for c in upgraded],
    )
    monkeypatch.setattr(
        audit_mod,
        "render_case_prompt",
        lambda case_obj, **k: rebuilt_text[case_obj.case_id],
    )

    def fake_prepare_audit(country_dir, adir, **kw):
        # Verify stale verdict was ALREADY archived before prepare_audit ran.
        assert not (adir / "cases" / upgraded[0] / "verdict.json").exists()
        assert (adir / "cases" / upgraded[1] / "verdict.json").exists()
        for c in upgraded:
            (adir / "cases" / c / "prompt.md").write_text(rebuilt_text[c])
        return []

    monkeypatch.setattr(audit_mod, "prepare_audit", fake_prepare_audit)

    # Resuming through main() runs the REAL _verify_install_inputs and succeeds
    # even though CSV_NAME already holds its upgraded hash while stage.json
    # still recorded its base hash.
    driver.main(
        [
            "--step",
            "install-references",
            "--stage-dir",
            str(stage),
            "--grounding",
            str(grounding),
        ]
    )

    # Stale verdict was archived in <stage>/rejected-verdicts/, NOT dropped.
    archived = list((stage / "rejected-verdicts" / upgraded[0]).iterdir())
    assert archived and (archived[0] / "verdict.json").is_file()
    # Already-upgraded verdict stayed untouched.
    assert json.loads(
        (audit_dir / "cases" / upgraded[1] / "verdict.json").read_text()
    ) == {"upgraded": True}
    updated = json.loads((stage / "stage.json").read_text())
    assert updated["references_installed"]["upgraded_prompt_sha256"] == rebuilt_sha

    # Tampering a non-upgrade staged input still blocks install-references.
    (stage / pred_rel).write_text("tampered\n")
    with pytest.raises(SystemExit, match="staged input changed since prepare"):
        driver.main(
            [
                "--step",
                "install-references",
                "--stage-dir",
                str(stage),
                "--grounding",
                str(grounding),
            ]
        )


@pytest.mark.parametrize(
    "key",
    [
        "proposals",
        "record_edits",
        "derivation_insert",
        "decided_on",
        "wave_sentence",
        "adjudications",
        "restated_adjudications",
        "adjudications_written_on",
    ],
)
def test_the_spec_refuses_a_ruled_exclusions_keys(tmp_path, monkeypatch, key):
    path = tmp_path / "spec.json"
    path.write_text(json.dumps({**spec(), key: []}))
    monkeypatch.setattr(driver, "ROOT", tmp_path)
    monkeypatch.setattr(driver, "SPEC_PATH", Path("spec.json"))
    with pytest.raises(SystemExit, match="does not read"):
        driver.load_spec()


@pytest.mark.parametrize(
    "path", ["carbon/run", "x/carbon/run/extra", "/abs/carbon/run", "x/neon/run"]
)
def test_a_run_path_must_be_runs_slug_run(path):
    """The freeze's evidence check reads the slug and the run folder from
    <runs>/<slug>/run."""
    bad = spec()
    bad["runs"]["carbon"]["run"] = path
    with pytest.raises(SystemExit, match="carbon run"):
        driver.run_paths(bad)


def test_the_run_paths_are_the_specs():
    assert {s: str(p) for s, p in driver.run_paths().items()} == {
        "carbon": "carbon-runs/carbon/run",
        "hydrogen": "hydrogen-runs/hydrogen/run",
        "sol": "gpt62-runs/sol/run",
        "astra": "gpt62-runs/astra/run",
        "neon": "neon-runs/neon/run",
    }


# --- The run gates' record: committed, passing, on the pinned files -----------


def passing_record() -> dict:
    blocks = spec()["runs"]
    return {
        "note": "MOCK",
        "manifest_sha256": "0" * 64,
        "runs": {
            slug: {
                "model": model,
                "run": blocks[slug]["run"],
                "spec_block_sha256": gates.block_sha256(blocks[slug]),
                "files_sha256": {
                    "predictions.csv": f"{index}" * 64,
                    "run_state.json": f"{index + 5}" * 64,
                    "supervisor.log": "a" * 64,
                    "scenarios": "b" * 64,
                },
                "gates": {n: "pass" for n in gates.GATES if n != "10"},
                "card": "pass",
                "repriced_usd": 1.0,
                "unknown_calls_at_ceiling_usd": 0.0,
            }
            for index, (slug, model) in enumerate(FIVE.items())
        },
        "caps": {
            ruling: {
                "cap_usd": cap["cap_usd"],
                "models": sorted(cap["models"]),
                "runs_repriced_usd": 1.0,
                "unknown_calls_at_ceiling_usd": 0.0,
                "outside_runs_usd": cap["outside_runs_usd"],
                "bound_usd": 1.0,
                "verified_bound_usd": cap["verified_bound_usd"],
                "gate": "pass",
            }
            for ruling, cap in spec()["caps"].items()
        },
    }


@pytest.fixture
def committed(tmp_path, monkeypatch):
    """HEAD's blobs for the gate record, the spec and the input pins, served
    from a dict; the working-tree files are temp copies."""
    blobs = {}

    def head_blob(path):
        if path not in blobs:
            raise SystemExit(f"{path} is not committed at HEAD")
        return blobs[path]

    def commit(record=None, pins=None, spec_value=None):
        if record is not None:
            text = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode()
            blobs[driver.RUN_GATES_PATH] = text
            (tmp_path / "run_gates.json").write_bytes(text)
        if pins is not None:
            text = (json.dumps(pins, indent=2, sort_keys=True) + "\n").encode()
            blobs[driver.INPUT_PINS_PATH] = text
            (tmp_path / "input_pins.json").write_bytes(text)
        value = spec() if spec_value is None else spec_value
        text = (json.dumps(value, indent=2) + "\n").encode()
        blobs[driver.SPEC_PATH.as_posix()] = text
        (tmp_path / driver.SPEC_PATH).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / driver.SPEC_PATH).write_bytes(text)

    monkeypatch.setattr(driver, "head_blob", head_blob)
    monkeypatch.setattr(driver, "ROOT", tmp_path)
    monkeypatch.setattr(driver, "RUN_GATES", tmp_path / "run_gates.json")
    monkeypatch.setattr(driver, "INPUT_PINS", tmp_path / "input_pins.json")
    return commit


def pins_for(record) -> dict:
    return {
        "note": "MOCK",
        "inputs": {
            slug: {
                "run": run["run"],
                "sha256": {
                    name: run["files_sha256"][name] for name in driver.PINNED_INPUTS
                },
            }
            for slug, run in record["runs"].items()
        },
    }


def test_a_passing_committed_record_on_the_pinned_files_passes(committed):
    record = passing_record()
    committed(record, pins_for(record))
    assert driver.committed_run_gates() == record
    driver.verify_run_gate_pins()


@pytest.mark.parametrize(
    "fault",
    ["a gate failed", "the card failed", "a cap failed", "a gate is missing"],
)
def test_a_record_with_a_failed_gate_is_refused(committed, fault):
    record = passing_record()
    run = record["runs"]["neon"]
    if fault == "a gate failed":
        run["gates"]["7"] = "fail"
    elif fault == "the card failed":
        run["card"] = "fail"
    elif fault == "a cap failed":
        record["caps"]["d3251"]["gate"] = "fail"
    else:
        del run["gates"]["11"]
    committed(record, pins_for(record))
    with pytest.raises(SystemExit, match="failed run gate"):
        driver.committed_run_gates()
    with pytest.raises(SystemExit, match="failed run gate"):
        driver.verify_run_gate_pins()


def test_a_record_of_another_spec_is_refused(committed):
    record = passing_record()
    changed = spec()
    changed["runs"]["sol"]["spent_usd"] = 0.5  # MOCK
    committed(record, pins_for(record), changed)
    with pytest.raises(SystemExit, match="another spec"):
        driver.committed_run_gates()


def test_an_uncommitted_record_or_spec_is_refused(committed, tmp_path):
    record = passing_record()
    committed(record, pins_for(record))
    (tmp_path / "run_gates.json").write_text("{}\n")
    with pytest.raises(SystemExit, match="differs from its HEAD commit"):
        driver.committed_run_gates()
    committed(record, pins_for(record))
    (tmp_path / driver.SPEC_PATH).write_text("{}\n")
    with pytest.raises(SystemExit, match="differs from its HEAD commit"):
        driver.committed_run_gates()


def test_pins_of_files_the_gates_did_not_read_are_refused(committed):
    record = passing_record()
    pins = pins_for(record)
    pins["inputs"]["hydrogen"]["sha256"]["predictions.csv"] = "f" * 64
    committed(record, pins)
    with pytest.raises(SystemExit, match="did not gate"):
        driver.verify_run_gate_pins()


def test_prepare_refuses_run_folders_that_no_longer_give_the_record(
    committed, monkeypatch
):
    record = passing_record()
    committed(record, pins_for(record))
    rerun = copy.deepcopy(record)
    monkeypatch.setattr(
        driver,
        "run_gates_result",
        lambda root: {"record": rerun, "failures": [], "caps": {}},
    )
    driver.verify_run_gates(Path("runs"))
    rerun["runs"]["astra"]["files_sha256"]["predictions.csv"] = "e" * 64
    with pytest.raises(SystemExit, match="no longer give the record"):
        driver.verify_run_gates(Path("runs"))
    monkeypatch.setattr(
        driver,
        "run_gates_result",
        lambda root: {"record": record, "failures": ["neon gate 7"], "caps": {}},
    )
    with pytest.raises(SystemExit, match="neon gate 7"):
        driver.verify_run_gates(Path("runs"))


def test_the_run_gates_step_writes_the_record_and_stops_on_a_failure(
    committed, monkeypatch, tmp_path, capsys
):
    record = passing_record()
    caps = {  # MOCK figures
        "d3251": {
            "bound_usd": 11.0,
            "cap_usd": 120.0,
            "runs_repriced_usd": 10.0,
            "unknown_calls_at_ceiling_usd": 0.0,
            "outside_runs_usd": 1.0,
        }
    }
    result = {"record": record, "failures": [], "caps": caps}
    monkeypatch.setattr(driver, "run_gates_result", lambda root: result)
    driver.write_run_gates(SimpleNamespace(runs_root=tmp_path))
    assert json.loads((tmp_path / "run_gates.json").read_text()) == record
    assert "cap d3251: bound $11.000000 of $120.0" in capsys.readouterr().out
    result["failures"] = ["carbon gate 9 (pricing): MOCK"]
    with pytest.raises(SystemExit, match="carbon gate 9"):
        driver.write_run_gates(SimpleNamespace(runs_root=tmp_path))


@pytest.mark.parametrize(
    "edit",
    [
        lambda caps: caps["d3251"].update(outside_runs_usd=118.0),
        lambda caps: caps["d3214"].update(cap_usd=400.0),
        lambda caps: caps["d2873"].update(verified_bound_usd=None),
        lambda caps: caps["d2873"].update(models=["carbon"]),
        lambda caps: caps.update(d9999=dict(caps["d3251"])),
    ],
    ids=["outside spend", "cap", "verified bound", "runs", "a made-up ruling"],
)
def test_a_caps_edit_after_the_record_stops_export(committed, edit):
    """Review r1, r1-gates-7 and r1-finish-3: the record binds the spec's
    caps as it binds the run blocks, so a caps edit committed after prepare
    stops export and the freeze (verify_run_gate_pins)."""
    record = passing_record()
    changed = spec()
    edit(changed["caps"])
    committed(record, pins_for(record), changed)
    with pytest.raises(SystemExit, match="other caps"):
        driver.committed_run_gates()
    with pytest.raises(SystemExit, match="other caps"):
        driver.verify_run_gate_pins()


def test_a_record_of_caps_other_than_the_rulings_is_refused(committed):
    """A spec and record that agree on a cap Max did not rule still stop."""
    changed = spec()
    changed["caps"]["d3251"]["cap_usd"] = 400.0
    record = passing_record()
    record["caps"]["d3251"]["cap_usd"] = 400.0
    committed(record, pins_for(record), changed)
    with pytest.raises(SystemExit, match="not Max's rulings"):
        driver.committed_run_gates()


def test_the_run_gates_step_holds_the_run_paths_and_the_rulings(monkeypatch):
    """Review r1, r1-finish-6 and r1-gates-8: --step run-gates reads only
    <runs>/<slug>/run folders and passes Max's rulings to the gates."""
    seen = {}

    def run_gates(spec_value, models, runs_root, manifest, rulings=None):
        seen.update(rulings=rulings, models=models)
        return {"record": {}, "failures": [], "caps": {}}

    monkeypatch.setattr(gates, "run_gates", run_gates)
    driver.run_gates_result(Path("runs"))
    assert seen == {"rulings": gates.RULING_CAPS, "models": dict(FIVE)}
    bad = spec()
    bad["runs"]["neon"]["run"] = "../elsewhere/neon/run"
    monkeypatch.setattr(driver, "load_spec", lambda: bad)
    seen.clear()
    with pytest.raises(SystemExit, match="neon run"):
        driver.run_gates_result(Path("runs"))
    assert seen == {}


def test_pin_inputs_requires_the_gated_files(committed, monkeypatch, tmp_path):
    record = passing_record()
    committed(record)
    pins = pins_for(record)
    monkeypatch.setattr(driver, "input_pins_record", lambda root: pins)
    driver.pin_inputs(SimpleNamespace(runs_root=tmp_path))
    assert json.loads((tmp_path / "input_pins.json").read_text()) == pins
    pins["inputs"]["carbon"]["sha256"]["run_state.json"] = "d" * 64
    with pytest.raises(SystemExit, match="not the ones"):
        driver.pin_inputs(SimpleNamespace(runs_root=tmp_path))


def test_the_steps_that_need_runs_require_runs_root():
    for step in ("run-gates", "pin-inputs", "prepare"):
        with pytest.raises(SystemExit):
            driver.parse_args(["--step", step, "--stage-dir", "x"])
    args = driver.parse_args(["--step", "run-gates", "--runs-root", "r"])
    assert args.stage_dir is None


# --- Preparation: prepare_inputs folds five MOCK complete runs ----------------


def _mock_run_rows(reference: pd.DataFrame, model: str) -> pd.DataFrame:
    """A MOCK complete run of ``model``: every reference key, each answered
    with its reference value, with the runner's call provenance, usage and
    provider identity."""
    from policybench.config import MODELS as registry

    frame = reference[driver.KEY].copy()
    frame.insert(0, "model", model)
    frame["prediction"] = reference["value"].to_numpy()
    frame["explanation"] = 'MOCK answer, with "quotes".'
    frame["error"] = None
    frame["raw_response"] = '{"answer": 1}'
    frame["live_calls"] = 1
    frame["cache_hit_calls"] = 0
    frame["live_elapsed_seconds"] = 1.5
    frame["elapsed_seconds"] = 1.5
    frame["estimated_cost_usd"] = 0.001
    frame["total_tokens"] = 900
    frame["provider_resolved_model"] = driver.resolved_model_id(registry[model])
    frame["provider_response_id"] = [f"resp_mock_{i}" for i in range(len(frame))]
    return frame


def _prepare_and_check(root, count, value, missing, blank_model) -> None:
    import freeze_gpt61sol
    import freeze_snapshot as freezer

    from policybench.config import MODELS as registry

    snapshot = base_references(root / "snapshot")
    reference = pd.read_csv(snapshot / "reference_outputs.csv")
    assert len(reference) == driver.BASE_OUTPUTS
    annotations = root / "annotations"
    annotations.mkdir()
    for name in driver.ANNOTATION_FILES:
        (annotations / name).write_text(f"MOCK {name}\n")
    incumbents = [f"mock-incumbent-{index}" for index in range(count)]
    base = pd.concat(
        [
            reference[driver.KEY].assign(
                model=model,
                prediction=float(value),
                explanation='MOCK answer, with "quotes".',
                raw_response="{}",
                provider_resolved_model=model,
                prompt_tokens=100.0,
                completion_tokens=25.0,
                error=None,
            )
            for model in incumbents
        ],
        ignore_index=True,
    )[["model", *driver.KEY, *freezer.PREDICTION_EVIDENCE_COLUMNS[2:]]]
    sources = {}
    for slug, model in FIVE.items():
        frame = _mock_run_rows(reference, model)
        if model == blank_model:
            gaps = sorted(missing)
            frame.loc[gaps, "prediction"] = None
            frame.loc[gaps, "error"] = "budget_exhausted_at_ceiling: MOCK"
        run_dir = root / "runs" / driver.run_paths()[slug]
        run_dir.mkdir(parents=True)
        frame.to_csv(run_dir / "predictions.csv", index=False)
        state = {
            "model": model,
            "completed": 100,
            "total": 100,
            "stopped_reason": None,
            "treatment_fingerprint": {"model_id": registry[model]},
        }
        driver.write_json(run_dir / "run_state.json", state)
        sources[model] = run_dir / "predictions.csv"
    stage, checked = root / "stage", []
    args = SimpleNamespace(stage_dir=stage, partial=False)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(driver, "SNAPSHOT", snapshot)
        patch.setattr(driver, "ANNOTATIONS", annotations)
        patch.setattr(driver, "BOARD_MODELS", count + len(FIVE))
        patch.setattr(
            freeze_gpt61sol,
            "validate_treatment",
            lambda freezer, state, path, scenarios: checked.append(path),
        )
        runs = driver.discover_new_models(root / "runs")
        bundle, frames = driver.prepare_inputs(args, runs, base, reference)
    assert sorted(checked) == sorted(
        p.with_name("run_state.json") for p in sources.values()
    )
    assert sorted(frames) == sorted(FIVE.values())
    folded = pd.read_csv(bundle / "us/predictions.csv", low_memory=False)
    assert sorted(set(folded.model)) == sorted([*incumbents, *FIVE.values()])
    keys = set(reference[driver.KEY].itertuples(index=False, name=None))
    text = functools.partial(pd.read_csv, dtype=str, keep_default_na=False)
    restored = text(bundle / "us/predictions.csv")
    provenance = json.loads((stage / "model-provenance.json").read_text())
    for model, path in sources.items():
        rows = folded[folded.model == model]
        assert len(rows) == 1984 == driver.BASE_OUTPUTS
        assert set(rows[driver.KEY].itertuples(index=False, name=None)) == keys
        gaps = sorted(missing) if model == blank_model else []
        assert set(
            rows[rows.prediction.isna()][driver.KEY].itertuples(index=False, name=None)
        ) == {(reference.scenario_id[row], reference.variable[row]) for row in gaps}
        source = text(path).set_index(driver.KEY)
        mine = restored[restored.model == model].set_index(driver.KEY)
        assert mine[list(source.columns)].sort_index().equals(source.sort_index())
        assert provenance[model]["rows"] == 1984
        assert provenance[model]["households"] == 100
    excluded = {
        driver.spec_key(r) for r in driver.base_exclusion_record()["exclusions"]
    }
    assert excluded <= keys
    staged_base = pd.read_csv(io.StringIO(base.to_csv(index=False)))
    for model in incumbents:
        assert freezer._model_prediction_rows_sha256(
            folded, model
        ) == freezer._model_prediction_rows_sha256(staged_base, model)
    assert len(folded) == 1984 * (count + len(FIVE))


@example(count=1, value=0, missing={0, 1983}, blank_model="gemini-4-neon")
@settings(max_examples=3, deadline=None)
@given(
    count=st.integers(1, 2),
    value=st.integers(-10000, 10000),
    missing=st.sets(st.integers(0, driver.BASE_OUTPUTS - 1), max_size=8),
    blank_model=st.sampled_from(sorted(FIVE.values())),
)
def test_the_fold_adds_exactly_1984_rows_for_each_of_five_models(
    tmp_path_factory, count, value, missing, blank_model
):
    """prepare_inputs, for any incumbent count and any blank answers of any
    one new model: the fold keeps every incumbent row byte for byte and adds
    exactly 1,984 rows for each of the five models, on the reference key set,
    the blanks blank and every cell the run's own text. The base's record
    excludes 50 outputs from scoring, never from the fold."""
    root = tmp_path_factory.getbasetemp() / "adds1125-prepare"
    shutil.rmtree(root, ignore_errors=True)
    try:
        _prepare_and_check(root, count, value, missing, blank_model)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_discovery_refuses_a_missing_or_unfinished_run(tmp_path):
    from policybench.config import MODELS as registry

    for slug, model in FIVE.items():
        run_dir = tmp_path / driver.run_paths()[slug]
        run_dir.mkdir(parents=True)
        (run_dir / "predictions.csv").write_text("model\n")
        driver.write_json(
            run_dir / "run_state.json",
            {
                "model": model,
                "completed": 100,
                "total": 100,
                "stopped_reason": None,
                "treatment_fingerprint": {"model_id": registry[model]},
            },
        )
    assert [r.slug for r in driver.discover_new_models(tmp_path)] == list(FIVE)
    state = tmp_path / driver.run_paths()["sol"] / "run_state.json"
    driver.write_json(
        state, {**json.loads(state.read_text()), "completed": 99, "stopped_reason": "x"}
    )
    with pytest.raises(SystemExit, match="sol: 99/100"):
        driver.discover_new_models(tmp_path)


# --- Export: incumbents byte for byte, new rows costed -------------------------


def _row(model, **changes):
    return {
        "model": model,
        "condition": "no_tools",
        "n": driver.RELEASE_SCORED,
        "exact": 40.0,
        "score": 50.0,
        "costUsd": 1.25,
        "totalTokens": 1000,
        **changes,
    }


INCUMBENTS = ["mock-incumbent-a", "mock-incumbent-b"]


def _export(tmp_path, monkeypatch, stats):
    """_build_payload_in_scratch on ``stats`` (export_full_run's MOCK
    modelStats), against a MOCK base of two incumbents."""
    import policybench.dashboard_schema as schema
    import policybench.full_run_export as full_run_export

    bundle = tmp_path / "bundle"
    (bundle / "us").mkdir(parents=True, exist_ok=True)
    (bundle / "us/predictions.csv").write_text("model\n")
    live = {"countries": {"us": {"modelStats": [_row(m) for m in INCUMBENTS]}}}
    payload = {"countries": {"us": {"modelStats": copy.deepcopy(stats)}}}
    monkeypatch.setattr(full_run_export, "export_full_run", lambda *a, **k: payload)
    monkeypatch.setattr(schema, "validate_dashboard_payload", lambda *a, **k: [])
    monkeypatch.setattr(driver, "base_restoration_problems", lambda *a, **k: [])
    monkeypatch.setattr(driver, "BASE_MODELS", len(INCUMBENTS))
    monkeypatch.setattr(driver, "BOARD_MODELS", len(INCUMBENTS) + len(FIVE))
    monkeypatch.setattr(driver, "CARRIED_USAGE", {})
    return driver._build_payload_in_scratch(bundle, live)


def test_export_passes_byte_identical_incumbents_and_five_costed_rows(
    tmp_path, monkeypatch
):
    stats = [_row(m) for m in INCUMBENTS] + [_row(m) for m in FIVE.values()]
    payload = _export(tmp_path, monkeypatch, stats)
    assert len(payload["countries"]["us"]["modelStats"]) == 7


@pytest.mark.parametrize(
    "drift",
    [{"exact": 40.000001}, {"costUsd": 1.26}, {"rank": 3}, {"score": 50}],
    ids=["a score", "a cost", "an added key", "an int for a float"],
)
def test_export_refuses_incumbent_drift(tmp_path, monkeypatch, drift):
    stats = [_row(INCUMBENTS[0], **drift), _row(INCUMBENTS[1])]
    stats += [_row(m) for m in FIVE.values()]
    with pytest.raises(SystemExit, match="incumbent modelStats drift"):
        _export(tmp_path, monkeypatch, stats)


@pytest.mark.parametrize(
    "cost", [None, float("nan"), float("inf"), -0.01, 0, 0.0, True, "1.0"], ids=repr
)
@pytest.mark.parametrize("model", sorted(FIVE.values()))
def test_export_refuses_a_new_row_without_a_cost(tmp_path, monkeypatch, model, cost):
    stats = [_row(m) for m in INCUMBENTS]
    stats += [_row(m, costUsd=cost) if m == model else _row(m) for m in FIVE.values()]
    if cost is None:
        # export_full_run leaves costUsd out when it has none.
        for row in stats:
            if row["model"] == model:
                del row["costUsd"]
    with pytest.raises(SystemExit, match="carries no cost"):
        _export(tmp_path, monkeypatch, stats)


@settings(max_examples=40, deadline=None)
@given(
    added=st.sets(st.sampled_from(sorted(FIVE.values()))),
    moved=st.one_of(st.none(), st.sampled_from(INCUMBENTS)),
    delta=st.floats(1e-9, 10, allow_nan=False),
)
def test_export_takes_only_the_full_roster_with_every_incumbent_unmoved(
    tmp_path_factory, added, moved, delta
):
    """Hypothesis, on MOCK modelStats (export_full_run stubbed): export's
    roster and drift gates pass exactly when the roster is the incumbents
    plus all five additions and every incumbent's stats are the base's byte
    for byte. A roster missing any addition fails the model count; with the
    full roster, an incumbent moved by any amount fails the drift gate. The
    real exporter's effect on incumbents is not exercised here; the drift
    gate holds it on the real export (review r1, r1-tests-docs-9)."""
    stats = [_row(m, exact=40.0 + delta) if m == moved else _row(m) for m in INCUMBENTS]
    stats += [_row(m) for m in sorted(added)]
    tmp = tmp_path_factory.mktemp("export")
    try:
        with pytest.MonkeyPatch.context() as patch:
            if added == set(FIVE.values()) and moved is None:
                _export(tmp, patch, stats)
                return
            message = (
                "did not contain all"
                if added != set(FIVE.values())
                else "incumbent modelStats drift"
            )
            with pytest.raises(SystemExit, match=message):
                _export(tmp, patch, stats)
    finally:
        shutil.rmtree(tmp)


# --- The run gates' wiring, run (review r2, r2-gates-1) ------------------------
#
# MOCK: each step before the check under test is a stub that records its
# call, and the first step after it raises Reached, so each test shows the
# check stops the step on a failing record and lets a passing one on.


class Reached(Exception):
    """The step went past the check under test."""


def _reached(*args, **kwargs):
    raise Reached


def _prepare_stubs(monkeypatch, calls):
    for name in ("validate_stage_path", "verify_base_engine"):
        monkeypatch.setattr(driver, name, lambda *a, n=name, **kw: calls.append(n))
    monkeypatch.setattr(
        driver, "verify_publication_record", lambda *a: calls.append("record")
    )
    monkeypatch.setattr(
        driver, "discover_new_models", lambda root: calls.append("discover") or []
    )
    monkeypatch.setattr(driver, "resolve_base", _reached)


PREPARE_FLAGS = pytest.mark.parametrize(
    "flags",
    [[], ["--early"], ["--early", "--partial"]],
    ids=["release", "early", "partial"],
)


def _prepare(tmp_path, flags):
    driver.main(
        [
            "--step",
            "prepare",
            "--runs-root",
            str(tmp_path / "runs"),
            "--stage-dir",
            str(tmp_path / "stage"),
            *flags,
        ]
    )


@PREPARE_FLAGS
def test_prepare_stops_before_any_fold_on_a_failed_committed_record(
    committed, monkeypatch, tmp_path, flags
):
    record = passing_record()
    record["runs"]["hydrogen"]["gates"]["5"] = "fail"
    committed(record, pins_for(record))
    calls = []
    _prepare_stubs(monkeypatch, calls)
    rerun = {"record": record, "failures": [], "caps": {}}
    monkeypatch.setattr(driver, "run_gates_result", lambda root: rerun)
    with pytest.raises(SystemExit, match="failed run gate"):
        _prepare(tmp_path, flags)
    assert calls[-1] == "discover"
    assert not (tmp_path / "stage").exists()


@PREPARE_FLAGS
def test_prepare_stops_before_any_fold_when_the_gates_fail_again(
    committed, monkeypatch, tmp_path, flags
):
    record = passing_record()
    committed(record, pins_for(record))
    calls = []
    _prepare_stubs(monkeypatch, calls)
    rerun = {"record": record, "failures": ["neon gate 7 (MOCK)"], "caps": {}}
    monkeypatch.setattr(driver, "run_gates_result", lambda root: rerun)
    with pytest.raises(SystemExit, match="neon gate 7"):
        _prepare(tmp_path, flags)
    rerun["failures"] = []
    rerun["record"] = copy.deepcopy(record)
    rerun["record"]["runs"]["sol"]["files_sha256"]["supervisor.log"] = "e" * 64
    with pytest.raises(SystemExit, match="no longer give the record"):
        _prepare(tmp_path, flags)
    rerun["record"] = record
    with pytest.raises(Reached):
        _prepare(tmp_path, flags)


def _export_stubs(monkeypatch, calls):
    for name in (
        "require_combined_predictions",
        "verify_verdict_inventory",
        "stage_upgrade",
        "verify_snapshot_reference_pins",
        "verify_reference_pins",
        "verify_staged_explanations",
        "verify_parse_failure_flags",
        "verify_new_model_inputs",
        "verify_no_cache_replays",
    ):
        monkeypatch.setattr(driver, name, lambda *a, n=name, **kw: calls.append(n))
    monkeypatch.setattr(driver, "rejudged_cases", lambda stage: frozenset())
    monkeypatch.setattr(driver, "verify_judge_provenance", _reached)


def test_export_stops_on_pins_the_record_did_not_gate(committed, monkeypatch, tmp_path):
    record = passing_record()
    pins = pins_for(record)
    pins["inputs"]["sol"]["sha256"]["run_state.json"] = "f" * 64
    committed(record, pins)
    calls = []
    _export_stubs(monkeypatch, calls)
    args = SimpleNamespace(early=False, partial=False, stage_dir=tmp_path / "stage")
    with pytest.raises(SystemExit, match="did not gate"):
        driver.export(args, tmp_path / "bundle", {})
    committed(record, pins_for(record))
    with pytest.raises(Reached):
        driver.export(args, tmp_path / "bundle", {})
    assert calls[-2:] == ["verify_new_model_inputs", "verify_no_cache_replays"]


def test_export_stops_on_a_failed_committed_record(committed, monkeypatch, tmp_path):
    record = passing_record()
    record["caps"]["d3214"]["gate"] = "fail"
    committed(record, pins_for(record))
    _export_stubs(monkeypatch, [])
    args = SimpleNamespace(early=False, partial=False, stage_dir=tmp_path / "stage")
    with pytest.raises(SystemExit, match="failed run gate"):
        driver.export(args, tmp_path / "bundle", {})


@pytest.mark.parametrize("step", ["run-gates", "pin-inputs"])
def test_main_runs_the_run_gate_steps_without_a_stage(monkeypatch, tmp_path, step):
    seen = []
    monkeypatch.setattr(driver, "write_run_gates", lambda args: seen.append("gates"))
    monkeypatch.setattr(driver, "pin_inputs", lambda args: seen.append("pins"))
    driver.main(["--step", step, "--runs-root", str(tmp_path)])
    assert seen == ["gates" if step == "run-gates" else "pins"]


def test_export_binds_the_run_gate_record_in_its_receipt():
    """The freeze's verify_receipt refuses a receipt without this binding
    (test_the_receipt_check_holds_the_run_gate_record); export writes it."""
    source = (REPO / "scripts/finish_adds1125.py").read_text()
    assert (
        '"run_gates": {\n                    "path": RUN_GATES_PATH,\n'
        '                    "sha256": digest(RUN_GATES),' in source
    )


# --- No new model's row is a cache replay (review r2, r2-finish-1) -------------


def _staged_rows(stage: Path, edit=None) -> None:
    import pandas as pd

    for slug in FIVE:
        frame = pd.DataFrame(
            {
                "scenario_id": ["MOCK_000", "MOCK_000", "MOCK_001"],
                "live_calls": [1, 1, 2],
                "cache_hit_calls": [0, 0, 0],
            }
        )
        if edit is not None and slug == "astra":
            edit(frame)
        path = stage / "inputs" / slug / "predictions.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(path, index=False)


def test_staged_rows_without_cache_replays_pass(tmp_path):
    _staged_rows(tmp_path)
    driver.verify_no_cache_replays(tmp_path)


def _set(**columns):
    def edit(frame):
        for name, values in columns.items():
            if values is None:
                frame.drop(columns=name, inplace=True)
            else:
                frame[name] = values

    return edit


REPLAYED = _set(live_calls=[0, 0, 2], cache_hit_calls=[1, 1, 0])


def test_fable52s_provenance_check_takes_a_replayed_row(tmp_path):
    """Why the check below exists: verify_call_provenance (kept) needs only
    live + replay > 0."""
    import pandas as pd

    _staged_rows(tmp_path, REPLAYED)
    frame = pd.read_csv(tmp_path / "inputs/astra/predictions.csv")
    frame = frame.assign(live_elapsed_seconds=0.0, elapsed_seconds=1.0)
    driver.verify_call_provenance(frame, FIVE["astra"])


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (REPLAYED, "counts cache replays on 2 rows"),
        (_set(cache_hit_calls=[0, 0, 1]), "counts cache replays on 1 rows"),
        (_set(cache_hit_calls=None), "missing call provenance"),
        (_set(cache_hit_calls=[0, float("nan"), 0]), "counts cache replays on 1"),
        (_set(cache_hit_calls=[0, 0, -1]), "counts cache replays on 1 rows"),
        (_set(cache_hit_calls=[0, 0, 0.5]), "counts cache replays on 1 rows"),
        (_set(cache_hit_calls=["0", "0", "x"]), "counts cache replays on 1 rows"),
    ],
    ids=[
        "replayed household",
        "one replayed row",
        "no column",
        "blank",
        "negative",
        "fraction",
        "text",
    ],
)
def test_a_staged_cache_replay_is_refused(tmp_path, edit, message):
    _staged_rows(tmp_path, edit)
    with pytest.raises(SystemExit, match=message):
        driver.verify_no_cache_replays(tmp_path)


# --- Adjudication: no ruled wave; the triage wave alone ------------------------


def test_the_base_date_conventions_stay_without_a_triage_wave(monkeypatch):
    """MOCK: the committed spec with no triage decision, so a decision the
    lead records at design step 5 moves no pin here (review r4,
    r4-round-diff-1); test_the_release_names_its_tag_base_and_five_models
    pins the committed spec's empty list."""
    mock = {**spec(), "triage_adjudications": []}
    monkeypatch.setattr(driver, "load_spec", lambda: copy.deepcopy(mock))
    record = driver.base_adjudication_record()
    conventions = record["date_conventions"]
    assert driver.release_date_conventions(conventions) == conventions
    driver.verify_record_form(driver.record_text(record), record)
    assert driver.triage_adjudications(record, Path("cases")) == record
    assert driver.decided_cases() == frozenset()
    assert driver.triage_items() == []


def test_a_triage_wave_is_named_after_release_20261111s_last(monkeypatch):
    conventions = driver.base_adjudication_record()["date_conventions"]
    monkeypatch.setattr(
        driver,
        "load_spec",
        lambda: {**spec(), "triage_adjudications_written_on": "2026-11-28"},
    )
    wave = driver.DecisionWave("2026-11-27", affirms=True, resolves=False)
    out = driver.release_date_conventions(conventions, wave)
    assert "2026-10-14, 2026-11-01, 2026-11-11 or 2026-11-27)." in out
    assert (
        "on 2026-11-11 UTC. The 2026-11-27 wave's decisions keep scored outputs "
        "on cases this release's new models re-opened, affirming a reference "
        "the case's verdict flagged, and were written on 2026-11-28 UTC." in out
    )
    with pytest.raises(SystemExit, match="not a new day"):
        driver.release_date_conventions(
            conventions, driver.DecisionWave("2026-11-11", True, False)
        )
    with pytest.raises(SystemExit, match="precedes"):
        driver.release_date_conventions(
            conventions, driver.DecisionWave("2026-11-29", True, False)
        )


# --- Kept wording on release 20261111's committed files -----------------------
#
# Review r1 (r1-finish-2, r1-tests-docs-2): the carry and the kept-case gate
# (Fable 5.2's code, KEPT) on e61eea4c's committed annotation files, which
# hold d2180's decision sentence and the 2026-11-11 wave's decisions on top
# of the 2,448 committed wording amendments.

D2180_CASE = ("scenario_122", "state_refundable_credits")
SEED_AUDIT = Path.home() / "reviews/policybench-fable-5-2/worktree-results/stage/audit"


def _on(frame, scenario, variable):
    mask = (frame.scenario_id == scenario) & (frame.variable == variable)
    assert mask.sum() == 1
    return frame.index[mask][0]


def _amendment_undone(rows, cases):
    """A row whose committed annotation an amendment reworded, back at the
    words the amendment replaced (the first amendment whose row and words the
    committed file still holds; later rejudges rewrote or dropped some)."""
    record = json.loads(
        base_blob(Path("annotations") / driver.RUN_NAME / "us_wording-amendments.json")
    )
    for amendment in record["amendments"]:
        if amendment["field"] != "annotation":
            continue
        _, scenario, variable = amendment["case_id"].split("__")
        mask = (
            (rows.scenario_id == scenario)
            & (rows.variable == variable)
            & (rows.model == amendment["model"])
        )
        if mask.sum() != 1:
            continue
        at = rows.index[mask][0]
        if amendment["new"] in rows.at[at, "annotation"]:
            break
    else:
        pytest.fail("no committed row holds an amendment's words")
    rows.at[at, "annotation"] = rows.at[at, "annotation"].replace(
        amendment["new"], amendment["old"]
    )


def _d2180_sentence_dropped(rows, cases):
    from policybench.adjudications import adjudication_sentence

    (entry,) = [
        e
        for e in driver.base_adjudications()
        if (e["scenario_id"], e["variable"]) == D2180_CASE
    ]
    at = _on(cases, *D2180_CASE)
    sentence = adjudication_sentence(entry)
    assert sentence in cases.at[at, "case_annotation"]
    cases.at[at, "case_annotation"] = cases.at[at, "case_annotation"].replace(
        sentence, ""
    )


def _case_note_changed(rows, cases):
    cases.at[cases.index[0], "case_annotation"] += " MOCK edit."


def test_the_kept_gate_takes_release_20261111s_own_files():
    """With no case re-opened, the committed files pass the gate as they
    stand, with no decision and with the base's 67 decisions applied again
    (triage passes them)."""
    rows, cases = driver.base_annotation_frames()
    decisions = driver.base_adjudications()
    assert len(decisions) == 67
    assert driver.kept_annotation_problems(rows, cases, frozenset(), []) == []
    assert driver.kept_annotation_problems(rows, cases, frozenset(), decisions) == []
    driver.verify_kept_annotations(rows, cases, frozenset(), decisions)


@pytest.mark.parametrize(
    "fault", [_amendment_undone, _d2180_sentence_dropped, _case_note_changed]
)
def test_the_kept_gate_refuses_wording_off_release_20261111s(fault):
    rows, cases = driver.base_annotation_frames()
    fault(rows, cases)
    with pytest.raises(SystemExit, match="must carry the row annotations"):
        driver.verify_kept_annotations(
            rows, cases, frozenset(), driver.base_adjudications()
        )


@pytest.mark.skipif(
    not (SEED_AUDIT / "cases").is_dir(), reason="needs release 20261111's audit seed"
)
def test_kept_cases_carry_release_20261111s_wording_on_the_bound_seed():
    """(local) Fable 5.2's review r3 Q1 test on this release's base: on the
    bound seed, with every case kept, the carry and release 20261111's
    decisions rebuild e61eea4c's committed annotation files byte for byte,
    and the kept-case gate passes them."""
    from policybench.audit import collect_audit

    driver.verify_seed(driver.seed_digest(SEED_AUDIT))
    collected = collect_audit(Path("us"), SEED_AUDIT)
    decisions = driver.base_adjudications()
    built = driver.annotation_frames(collected, frozenset(), decisions, [])
    for frame, name in zip(built, driver.ANNOTATION_CSV_NAMES, strict=True):
        assert driver.annotation_csv_text(frame).encode() == base_blob(
            Path("annotations") / driver.RUN_NAME / name
        ), name
    assert driver.kept_annotation_problems(*built, frozenset(), decisions) == []


# --- Kept code: identical to Fable 5.2's driver --------------------------------

# Functions this release keeps from finish_fable52.py unchanged, up to the
# base's tag (20261027 there, 20261111 here) and the release's folder name.
# (The seven functions intentionally updated for the 2026-12-03 policyengine-us
# 2.165.7 upgrade — verify_staged_explanations, resolve_base, prepare_inputs,
# base_restoration_problems, build_payload, verify_base_engine, stage_upgrade —
# are covered by direct tests in this module.)
KEPT = (
    "require",
    "digest",
    "write_json",
    "head_blob",
    "committed_input_pins",
    "verify_input_pins",
    "verify_prepared_inputs",
    "require_combined_predictions",
    "load_combined_predictions",
    "new_model_row_differences",
    "verify_new_model_inputs",
    "verify_call_provenance",
    "verify_usage",
    "verify_engine_pins",
    "restore_run_row_text",
    "require_release_stage",
    "validate_stage_path",
    "validate_keys",
    "base_commit_blob",
    "verify_base_predictions",
    "base_payload_from_commit",
    "base_adjudication_record",
    "base_adjudications",
    "spec_key",
    "base_exclusion_record",
    "exclusions_text",
    "triage_items",
    "triage_entry",
    "decision_wave",
    "utc_day",
    "utc_today",
    "record_text",
    "verify_record_form",
    "verify_restatements",
    "rejudged_cases",
    "case_id",
    "load_amendments",
    "amend_text",
    "stage_adjudications",
    "amend_annotations",
    "carry_kept_wording",
    "kept_annotation_problems",
    "verify_kept_annotations",
    "verify_staged_annotations",
    "resolved_model_id",
    "seed_digest",
    "verify_seed",
    "load_seed",
    "verify_prompt_changes",
    "verify_parse_failure_flags",
    "check_seed",
    "bind_seed",
    "prepare_cases",
    "judge_identity_problems",
    "verify_verdict_inventory",
    "validate_verdicts",
    "transcript_problems",
    "verify_judge_provenance",
    "judge_provenance_record",
    "judge",
    "triage",
    "incumbent_drift",
    "payload_text",
    "export_stage",
)


def _functions(path: Path, rename: dict[str, str]) -> dict[str, str]:
    source = path.read_text()
    for old, new in rename.items():
        source = source.replace(old, new)
    out = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                node.body = body[1:] or [ast.Pass()]
            out[node.name] = ast.dump(node)
    return out


@pytest.mark.parametrize("name", KEPT)
def test_kept_code_is_fable52s(name):
    """Every gate this release keeps is Fable 5.2's code, docstrings aside,
    once the base's tag and the folder names are read as Fable's; and before
    that renaming, the function holds neither Fable's base tag nor its
    folder name, which the renaming would hide (review r1,
    r1-tests-docs-11)."""
    rename = {"20261111": "20261027", "adds1125": "fable52"}
    mine = _functions(REPO / "scripts/finish_adds1125.py", rename)
    theirs = _functions(REPO / "scripts/finish_fable52.py", {})
    assert mine[name] == theirs[name]
    own = _functions(REPO / "scripts/finish_adds1125.py", {})[name]
    assert "20261027" not in own and "fable52" not in own


# --- Verdicts: a bound sidecar and the template version its case requires -----
#
# Ported from test_finish_fable52.py: MOCK verdicts, sidecars and the isolated
# judge's transcript shape. validate_verdicts is Fable 5.2's code (KEPT); these
# hold it to the five new models.

NEW = FIVE["neon"]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verdict(models, source="llm_error"):
    return {
        "reference_suspect": False,
        "reference_bug_hypothesis": "",
        "case_failure_source": source,
        "case_failure_subtype": "thresholds_rates",
        "rationale": "The models applied an outdated threshold.",
        "models": [
            {
                "model": m,
                "failure_source": source,
                "failure_subtype": "thresholds_rates",
                "diagnosis": "The model used the prior year's threshold.",
            }
            for m in models
        ],
    }


def _event(kind, **fields):
    return {"type": kind, **fields}


def _attachment(kind, **fields):
    return _event("attachment", attachment={"type": kind, **fields})


def _clean_transcript(prompt, models, effort="xhigh"):
    call = {
        "type": "tool_use",
        "id": "call-1",
        "name": "StructuredOutput",
        "input": _verdict(list(models)),
    }
    result = {"type": "tool_result", "tool_use_id": "call-1", "content": "done"}
    return [
        _event("user", message={"content": prompt}),
        _attachment("environment", snapshot={"isGitRepo": False}),
        _attachment("model"),
        _attachment("session_context", context={}),
        _attachment("date"),
        _attachment("prompt_snapshot"),
        _event("assistant", effort=effort, message={"content": [{"type": "text"}]}),
        _event("assistant", effort=effort, message={"content": [call]}),
        _attachment("structured_output"),
        _event("user", message={"content": [result]}),
    ]


def write_verdict(case, verdict, **meta):
    path = case / "verdict.json"
    driver.write_json(path, verdict)
    driver.write_json(
        case / "verdict.meta.json",
        {
            k: v
            for k, v in {
                "verdict_sha256": _sha(path),
                "prompt_sha256": _sha(case / "prompt.md"),
                "judge_runner": "scripts/run_audit_claude.sh",
                "judge_model_requested": driver.JUDGE_MODEL,
                "judge_model_reported": [driver.JUDGE_MODEL],
                "judged_at_utc": "2026-11-26T12:00:00+00:00",
                "judge_template_version": driver.JUDGE_TEMPLATE_VERSION,
                "judge_isolation": {"tools": "none (--tools '')"},
                "judge_auth": {"method": "oauth_token", "account": None, "org": None},
                "judge_account_declared": (
                    "claude setup-token login (token sha256 6a6daf56361b), "
                    "Max 2026-09-30"
                ),
                "judge_effort": "xhigh",
                **meta,
            }.items()
            if v is not None
        },
    )
    models = [m["model"] for m in verdict["models"]]
    events = _clean_transcript((case / "prompt.md").read_text(), models)
    events[7]["message"]["content"][0]["input"] = verdict
    (case / "claude.transcript.jsonl").write_text(
        "".join(json.dumps(event) + "\n" for event in events)
    )


def _audit(root: Path, wrong_models, version=2) -> Path:
    from policybench.audit import AUDIT_OUTPUT_SCHEMA
    from policybench.judge_template import template_header

    case = root / "cases/us__s1__snap"
    case.mkdir(parents=True)
    (case / "prompt.md").write_text(template_header(version) + "\nMOCK question.\n")
    driver.write_json(root / "schema.json", AUDIT_OUTPUT_SCHEMA)
    (root / "cases.jsonl").write_text(
        json.dumps(
            {
                "case_id": case.name,
                "wrong_models": wrong_models,
                "parse_failure_only": False,
            }
        )
        + "\n"
    )
    return case


@pytest.fixture(params=[[NEW], sorted(FIVE.values())], ids=["neon", "all-five"])
def audit(tmp_path, request):
    root = tmp_path / "audit"
    case = _audit(root, request.param)
    verdict = _verdict(request.param)
    write_verdict(case, verdict)
    return root, case, verdict


def _seed(case: Path) -> dict:
    return {
        case.name: {
            "prompt_sha256": _sha(case / "prompt.md"),
            "verdict_sha256": _sha(case / "verdict.json"),
        }
    }


def test_a_bound_v2_verdict_on_the_new_models_passes(audit):
    assert driver.JUDGE_TEMPLATE_VERSION == 2
    assert driver.validate_verdicts(audit[0]) == []


def test_a_new_verdict_without_its_sidecar_is_pending_and_set_aside(audit):
    root, case, _ = audit
    (case / "verdict.meta.json").unlink()
    assert driver.validate_verdicts(root) == [case.name]
    assert driver.validate_verdicts(root, remove_invalid=True) == [case.name]
    assert not (case / "verdict.json").exists()


def test_a_carried_verdict_without_its_sidecar_is_refused(audit):
    root, case, _ = audit
    seed = _seed(case)
    (case / "verdict.meta.json").unlink()
    with pytest.raises(SystemExit, match="carried-over verdicts differ"):
        driver.validate_verdicts(root, seed=seed)


@pytest.mark.parametrize("version", [1, 3, None])
def test_a_new_verdict_on_another_template_version_is_pending(audit, version):
    root, case, verdict = audit
    write_verdict(case, verdict, judge_template_version=version)
    assert driver.validate_verdicts(root) == [case.name]


def test_a_reopened_case_cannot_pass_on_a_v1_prompt(audit):
    from policybench.judge_template import template_header

    root, case, verdict = audit
    (case / "prompt.md").write_text(template_header(1) + "\nMOCK question.\n")
    write_verdict(case, verdict)
    assert driver.validate_verdicts(root) == [case.name]


def test_a_verdict_sidecar_that_does_not_bind_its_verdict_is_pending(audit):
    root, case, verdict = audit
    write_verdict(case, verdict)
    verdict["rationale"] += " Changed."
    driver.write_json(case / "verdict.json", verdict)
    assert driver.validate_verdicts(root) == [case.name]


def test_carried_verdicts_keep_the_seeds_bytes(audit):
    root, case, verdict = audit
    seed = _seed(case)
    assert driver.validate_verdicts(root, seed=seed) == []
    verdict["rationale"] += " Changed."
    write_verdict(case, verdict)
    with pytest.raises(SystemExit, match="carried-over verdicts differ"):
        driver.validate_verdicts(root, seed=seed)


def test_triage_refuses_a_stage_with_a_pending_verdict(audit, tmp_path, monkeypatch):
    """Review r1, r1-tests-docs-8: a new verdict without its bound sidecar is
    pending (validate_verdicts), and triage refuses the stage before it reads
    the bundle."""
    root, case, _ = audit
    assert root == tmp_path / "audit"
    (case / "verdict.meta.json").unlink()
    monkeypatch.setattr(driver, "load_seed", lambda stage: {})
    with pytest.raises(SystemExit, match="missing or invalid verdicts; run judge"):
        driver.triage(SimpleNamespace(stage_dir=tmp_path), tmp_path / "no-bundle")


# --- The record's allowed changes and the triage wave's day (review r3) -------
#
# Review r3 (r3-tests-docs-2): verify_adjudication_changes,
# ruled_adjudication_problems and verify_written_days are Fable 5.2's code with
# its ruled wave cut out, so KEPT leaves them out, and Fable's tests test
# Fable's versions. These port Fable's two blocks to release 20261111's record
# (driver.base_adjudication_record, read from git at BASE_COMMIT). The triage
# decision, its case, its verdict and every edit below are MOCK.

TRIAGE_DAY = "2026-11-26"
TRIAGE_ITEM = {
    "scenario_id": "scenario_950",
    "variable": "mock_output",
    "adjudicated_failure_source": "llm_error",
    "adjudicated_failure_subtype": "thresholds_rates",
    "adjudicated_on": TRIAGE_DAY,
    "reference_verdict": "affirmed",
    "reference_basis": "MOCK: the reference's basis",
    "reasoning": "MOCK: the developer affirms the flagged reference.",
}
TRIAGE_KEY = (TRIAGE_ITEM["scenario_id"], TRIAGE_ITEM["variable"])
TRIAGE_CASE = "us__scenario_950__mock_output"
# Identity fields: editing one moves the entry to another case.
IDENTITY = ("country", "scenario_id", "variable")
JSON_VALUES = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(max_size=8),
    lambda children: (
        st.lists(children, max_size=3)
        | st.dictionaries(st.text(max_size=5), children, max_size=3)
    ),
    max_leaves=6,
)


@functools.cache
def _base_record_text() -> str:
    return json.dumps(driver.base_adjudication_record())


def base_entries() -> list[dict]:
    """Release 20261111's 67 decisions, parsed, a fresh copy each call."""
    from policybench.adjudications import parse_adjudications

    return parse_adjudications(json.loads(_base_record_text()), "MOCK base")


def triage_spec(written=TRIAGE_DAY, item=TRIAGE_ITEM) -> dict:
    """A MOCK spec with one triage decision and its two days."""
    return {
        "triage_adjudications": [dict(item)],
        "triage_decided_on": item["adjudicated_on"],
        "triage_adjudications_written_on": written,
    }


def mock_case(cases: Path, name=TRIAGE_CASE, judged_at="2026-11-26T09:00:00+00:00"):
    """A MOCK case with a bound verdict that flags its reference."""
    case = cases / name
    case.mkdir(parents=True)
    verdict = _verdict([NEW])
    verdict["reference_suspect"] = True
    path = case / "verdict.json"
    driver.write_json(path, verdict)
    driver.write_json(
        case / "verdict.meta.json",
        {
            "verdict_sha256": _sha(path),
            "judge_model_requested": driver.JUDGE_MODEL,
            "judge_model_reported": [driver.JUDGE_MODEL],
            "judged_at_utc": judged_at,
        },
    )
    return case


@pytest.fixture
def decided(tmp_path):
    """The base's decisions, a MOCK case for the triage decision and the
    entry triage_entry builds for it."""
    cases = tmp_path / "cases"
    mock_case(cases)
    triage = driver.triage_items(triage_spec())
    return SimpleNamespace(
        base=base_entries(),
        cases=cases,
        triage=triage,
        entry=driver.triage_entry(triage[0], cases / TRIAGE_CASE),
    )


def changes(decided, staged, rejudged=(), amendments=(), triage=()):
    return driver.verify_adjudication_changes(
        decided.base,
        staged,
        frozenset(rejudged),
        list(amendments),
        decided.cases,
        triage=triage,
    )


def test_the_base_record_passes_as_it_stands(decided):
    assert len(decided.base) == 67
    every = {driver.case_id(entry) for entry in decided.base}
    assert changes(decided, base_entries()) == 0
    assert changes(decided, base_entries(), rejudged=every) == 0


def test_the_triage_decision_passes_as_triage_entry_builds_it(decided):
    staged = base_entries() + [decided.entry]
    assert changes(decided, staged, {TRIAGE_CASE}, triage=decided.triage) == 0
    after = {driver.case_id(e): e for e in staged}
    assert driver.ruled_adjudication_problems({}, after, decided.cases, ()) == []
    assert (
        driver.ruled_adjudication_problems({}, after, decided.cases, decided.triage)
        == []
    )


@pytest.mark.parametrize("reopened", [False, True])
def test_a_dropped_decision_is_refused(decided, reopened):
    staged = base_entries()
    dropped = driver.case_id(staged.pop(10))
    rejudged = {dropped} if reopened else ()
    with pytest.raises(
        SystemExit, match=re.escape(f"drop recorded decisions: ['{dropped}']")
    ):
        changes(decided, staged, rejudged)


@pytest.mark.parametrize("move", [(3, 4), (0, 66), (66, 0)])
def test_a_reordered_record_is_refused(decided, move):
    staged = base_entries()
    staged.insert(move[1], staged.pop(move[0]))
    every = {driver.case_id(entry) for entry in staged}
    for rejudged in ((), every):
        with pytest.raises(SystemExit, match="change the committed entry order"):
            changes(decided, staged, rejudged)


def _swap_adjacent(entry: dict, names: list[str]) -> dict:
    """``entry`` with the first two adjacent ``names`` swapped in key order."""
    keys = list(entry)
    for a, b in zip(keys, keys[1:], strict=False):
        if a in names and b in names:
            i = keys.index(a)
            keys[i], keys[i + 1] = keys[i + 1], keys[i]
            return {key: entry[key] for key in keys}
    raise AssertionError("no two adjacent fields to swap")


NON_JUDGE_EDITS = {
    "the reasoning": lambda e: e.update(reasoning=e["reasoning"] + " MOCK edit."),
    "the decided subtype": lambda e: e.update(adjudicated_failure_subtype="MOCK"),
    "the decision day": lambda e: e.update(adjudicated_on="2026-11-26"),
    "the reference basis": lambda e: e.update(reference_basis="MOCK basis"),
    "an added field": lambda e: e.update(x_mock="MOCK"),
    "a dropped field": lambda e: e.pop("reference_basis"),
}


@pytest.mark.parametrize("edit", sorted(NON_JUDGE_EDITS))
@pytest.mark.parametrize("reopened", [False, True])
def test_a_moved_decision_field_is_refused_on_any_case(decided, edit, reopened):
    """Only a re-opened case's judge fields may change: a decision field
    edited, added or dropped stops the record, re-opened or not."""
    staged = base_entries()
    NON_JUDGE_EDITS[edit](staged[10])
    rejudged = {driver.case_id(staged[10])} if reopened else ()
    with pytest.raises(SystemExit, match="beyond the re-judged cases' judge fields"):
        changes(decided, staged, rejudged)


@pytest.mark.parametrize("reopened", [False, True])
def test_a_decision_fields_key_order_is_held(decided, reopened):
    staged = base_entries()
    names = [k for k in staged[10] if k not in JUDGE_FIELDS]
    staged[10] = _swap_adjacent(staged[10], names)
    rejudged = {driver.case_id(staged[10])} if reopened else ()
    with pytest.raises(SystemExit, match="beyond the re-judged cases' judge fields"):
        changes(decided, staged, rejudged)


def test_a_reopened_cases_judge_fields_may_be_restated(decided):
    staged = base_entries()
    entry = staged[10]
    present = sorted(JUDGE_FIELDS & set(entry))
    assert present
    for name in present:
        entry[name] = f"MOCK restated {name}"
    entry["judge_reference_suspect_source"] = "MOCK added judge field"
    case = driver.case_id(entry)
    assert changes(decided, staged, {case}) == 0
    with pytest.raises(SystemExit, match="beyond the re-judged cases' judge fields"):
        changes(decided, staged)


@settings(max_examples=150, deadline=None)
@given(data=st.data(), reopened=st.booleans())
def test_any_edit_of_a_recorded_decision_stands_exactly_on_a_reopened_judge_field(
    tmp_path_factory, data, reopened
):
    """For every entry, field and new value: the edit passes when the case is
    re-opened and the field is a judge field, and stops the record otherwise."""
    base = base_entries()
    staged = base_entries()
    index = data.draw(st.integers(0, len(staged) - 1))
    entry = staged[index]
    name = data.draw(st.sampled_from([k for k in entry if k not in IDENTITY]))
    value = data.draw(JSON_VALUES)
    assume(json.dumps(value) != json.dumps(entry[name]))
    entry[name] = value
    rejudged = frozenset({driver.case_id(entry)} if reopened else ())
    cases = tmp_path_factory.mktemp("no-cases")
    try:
        if reopened and name in JUDGE_FIELDS:
            assert (
                driver.verify_adjudication_changes(base, staged, rejudged, [], cases)
                == 0
            )
        else:
            with pytest.raises(SystemExit, match="beyond the re-judged"):
                driver.verify_adjudication_changes(base, staged, rejudged, [], cases)
    finally:
        shutil.rmtree(cases)


def test_a_new_decision_on_a_case_no_new_model_reopened_is_refused(decided):
    staged = base_entries() + [decided.entry]
    with pytest.raises(
        SystemExit, match="add decisions on cases no new model re-opened"
    ):
        changes(decided, staged)


def test_a_new_decision_the_spec_does_not_list_is_refused(decided):
    """A decision on a re-opened case that no triage item lists: an
    affirmation that bypasses triage's restrictions."""
    staged = base_entries() + [decided.entry]
    with pytest.raises(SystemExit, match="add decisions the spec does not list"):
        changes(decided, staged, {TRIAGE_CASE})


def test_a_triage_decision_on_a_case_no_new_model_reopened_is_refused(decided):
    staged = base_entries() + [decided.entry]
    with pytest.raises(
        SystemExit, match="triage decisions name cases this stage did not re-open"
    ):
        changes(decided, staged, triage=decided.triage)


def test_a_triage_decision_that_replaces_a_recorded_one_is_refused(decided):
    staged = base_entries()
    entry = staged[10]
    case = driver.case_id(entry)
    mock_case(decided.cases, case)
    item = {**TRIAGE_ITEM, "scenario_id": entry["scenario_id"]}
    item["variable"] = entry["variable"]
    triage = driver.triage_items(triage_spec(item=item))
    with pytest.raises(SystemExit, match="a triage decision replaces a recorded"):
        changes(decided, staged, {case}, triage=triage)


def test_a_listed_triage_decision_missing_from_the_record_is_refused(decided):
    with pytest.raises(
        SystemExit,
        match=re.escape(f"Staged triage decisions: ['{TRIAGE_CASE}: no staged"),
    ):
        changes(decided, base_entries(), {TRIAGE_CASE}, triage=decided.triage)


TRIAGE_EDITS = {
    "the reasoning": lambda e: e.update(reasoning=e["reasoning"] + " MOCK edit."),
    "the decided source": lambda e: e.update(
        adjudicated_failure_source="parse_contract_failure"
    ),
    "the basis": lambda e: e.update(reference_basis="MOCK other basis"),
    "the decision day": lambda e: e.update(adjudicated_on="2026-11-27"),
    "the adjudicator": lambda e: e.update(adjudicator="MOCK adjudicator"),
    "the judge": lambda e: e.update(judge_model="claude-opus-5"),
    "the judge's subtype": lambda e: e.update(judge_failure_subtype="MOCK"),
    "the judged day": lambda e: e.update(judged_on_utc="2026-11-25"),
    "an added field": lambda e: e.update(x_mock="MOCK"),
    "a dropped field": lambda e: e.pop("reference_basis"),
}


@pytest.mark.parametrize("edit", [*sorted(TRIAGE_EDITS), "the key order"])
def test_a_triage_decision_off_its_built_entry_is_refused(decided, edit):
    """Each field of the triage entry, its key order included, is what
    triage_entry builds from the spec's item and the case's bound verdict."""
    entry = copy.deepcopy(decided.entry)
    if edit == "the key order":
        entry = _swap_adjacent(entry, list(entry))
    else:
        TRIAGE_EDITS[edit](entry)
    assert json.dumps(entry) != json.dumps(decided.entry)
    staged = base_entries() + [entry]
    after = {driver.case_id(e): e for e in staged}
    assert driver.ruled_adjudication_problems(
        {}, after, decided.cases, decided.triage
    ) == [f"{TRIAGE_CASE}: differs from the triage decision's entry"]
    with pytest.raises(SystemExit, match="differs from the triage decision's entry"):
        changes(decided, staged, {TRIAGE_CASE}, triage=decided.triage)


def _amendment(entry: dict, **changes) -> dict:
    old = entry["reasoning"][:48]
    assert entry["reasoning"].count(old) == 1
    return {
        "case_id": driver.case_id(entry),
        "field": "reasoning",
        "old": old,
        "new": "MOCK amended wording",
        "reason": "MOCK reason",
        **changes,
    }


def test_a_listed_reasoning_amendment_is_the_only_wording_change(decided):
    staged = base_entries()
    entry = staged[10]
    case = driver.case_id(entry)
    amendment = _amendment(entry)
    # Not applied: the record keeps the old wording the amendment changes.
    with pytest.raises(SystemExit, match="beyond the re-judged"):
        changes(decided, staged, {case}, [amendment])
    entry["reasoning"] = entry["reasoning"].replace(amendment["old"], amendment["new"])
    assert changes(decided, staged, {case}, [amendment]) == 0
    # Applied, but not listed.
    with pytest.raises(SystemExit, match="beyond the re-judged"):
        changes(decided, staged, {case})
    # Applied otherwise than it says.
    entry["reasoning"] += " MOCK"
    with pytest.raises(SystemExit, match="beyond the re-judged"):
        changes(decided, staged, {case}, [amendment])


def test_an_amendment_of_a_case_without_a_recorded_decision_is_refused(decided):
    staged = base_entries() + [decided.entry]
    amendment = _amendment(decided.entry)
    with pytest.raises(
        SystemExit, match="Wording amendments name cases with no recorded decision"
    ):
        changes(decided, staged, {TRIAGE_CASE}, [amendment], triage=decided.triage)


def _dated(key, judged, rejudged=None) -> dict:
    """A MOCK entry for ``key`` whose recorded verdict is dated ``judged``
    (judged_on_utc), or ``rejudged`` (judge_rejudged_on) when given."""
    entry = {"country": "us", "scenario_id": key[0], "variable": key[1]}
    if judged is not None:
        entry["judged_on_utc"] = judged
    if rejudged is not None:
        entry["judge_rejudged_on"] = rejudged
    return entry


OTHER_KEY = ("scenario_067", "ssi")


@pytest.mark.parametrize(
    "judged, rejudged, written, today, message",
    [
        ("2026-11-26", None, "2026-11-26", "2026-11-26", None),
        ("2026-11-25", None, "2026-11-27", None, None),
        ("2026-11-27", "2026-11-25", "2026-11-26", None, None),
        ("2026-11-27", None, "2026-11-26", None, "precedes the day of a verdict"),
        ("2026-11-20", "2026-11-27", "2026-11-26", None, "precedes the day"),
        ("2026-11-26", None, "2026-11-28", "2026-11-27", "falls after today's UTC"),
        (None, None, "2026-11-26", None, "names no day"),
        ("[LEAD: day]", None, "2026-11-26", None, "names no day"),
    ],
)
def test_the_triage_wave_is_written_after_its_verdicts_and_by_today(
    judged, rejudged, written, today, message
):
    """A decision outside the wave (release 20261111's, judged later than
    the written day here) never counts."""
    spec = triage_spec(written=written)
    entries = [
        _dated(OTHER_KEY, "2026-12-31"),
        _dated(TRIAGE_KEY, judged, rejudged),
    ]
    if message is None:
        driver.verify_written_days(entries, spec, today=today)
    else:
        with pytest.raises(SystemExit, match=message):
            driver.verify_written_days(entries, spec, today=today)


@pytest.mark.parametrize(
    "written", ["[LEAD: the UTC day the triage decisions were written]", "", None]
)
def test_a_triage_wave_without_a_written_day_is_refused(written):
    spec = triage_spec(written=written)
    with pytest.raises(SystemExit, match="names no triage_adjudications_written_on"):
        driver.verify_written_days([_dated(TRIAGE_KEY, TRIAGE_DAY)], spec)


def test_with_no_triage_decision_no_written_day_is_needed():
    """This release rules no exclusion, so with no triage wave (MOCK spec)
    nothing is dated, and no written day is read."""
    late = [_dated(OTHER_KEY, "2026-12-31"), _dated(TRIAGE_KEY, None)]
    for spec in ({"triage_adjudications": []}, {}):
        driver.verify_written_days(late, spec, today="2026-11-26")


DAYS = st.dates(min_value=dt.date(2026, 11, 1), max_value=dt.date(2026, 12, 31))


@settings(max_examples=150, deadline=None)
@given(
    judged=DAYS,
    rejudged=st.none() | DAYS,
    written=DAYS,
    today=st.none() | DAYS,
    other=DAYS,
)
@example(
    judged=dt.date(2026, 11, 27),
    rejudged=None,
    written=dt.date(2026, 11, 26),
    today=None,
    other=dt.date(2026, 11, 1),
)
def test_the_triage_wave_is_accepted_exactly_when_its_days_order(
    judged, rejudged, written, today, other
):
    """Accepted exactly when the triage entry's recorded verdict (its
    judge_rejudged_on when present, else judged_on_utc) falls on or before
    the written day and, with ``today``, the written day on or before
    today."""
    spec = triage_spec(written=written.isoformat())
    entries = [
        _dated(OTHER_KEY, other.isoformat()),
        _dated(
            TRIAGE_KEY,
            judged.isoformat(),
            None if rejudged is None else rejudged.isoformat(),
        ),
    ]
    day = judged if rejudged is None else rejudged
    on = None if today is None else today.isoformat()
    if today is not None and written > today:
        with pytest.raises(SystemExit, match="falls after today's UTC date"):
            driver.verify_written_days(entries, spec, today=on)
    elif day > written:
        with pytest.raises(SystemExit, match="precedes the day of a verdict"):
            driver.verify_written_days(entries, spec, today=on)
    else:
        driver.verify_written_days(entries, spec, today=on)


@pytest.fixture
def triage_stage(tmp_path, monkeypatch):
    """A MOCK stage holding release 20261111's record and the MOCK triage
    case, its verdict judged 2026-11-26; stage_upgrade is stubbed (its own
    tests run it)."""
    stage = tmp_path / "stage"
    path = stage / "publish" / driver.RUN_NAME / "annotations" / driver.ADJUDICATIONS
    path.parent.mkdir(parents=True)
    path.write_bytes(
        base_blob(Path("annotations") / driver.RUN_NAME / driver.ADJUDICATIONS)
    )
    mock_case(stage / "audit" / "cases")
    monkeypatch.setattr(driver, "stage_upgrade", lambda stage: None)
    return stage, path


@pytest.mark.parametrize(
    "written, today, message",
    [
        ("2026-11-27", "2026-11-26", "falls after today's UTC date"),
        ("2026-11-27", "2026-11-27", None),
        ("2026-11-26", "2026-11-26", None),
    ],
)
def test_adjudicate_holds_the_written_day_and_writes_nothing_on_a_stop(
    triage_stage, monkeypatch, written, today, message
):
    """The adjudicate step runs verify_written_days with today's UTC date
    (MOCK) before it writes; on a stop the staged record keeps its bytes."""
    stage, path = triage_stage
    monkeypatch.setattr(driver, "load_spec", lambda: triage_spec(written=written))
    monkeypatch.setattr(driver, "utc_today", lambda: today)
    before = path.read_bytes()
    if message is not None:
        with pytest.raises(SystemExit, match=message):
            driver.adjudicate(SimpleNamespace(stage_dir=stage))
        assert path.read_bytes() == before
        return
    driver.adjudicate(SimpleNamespace(stage_dir=stage))
    record = json.loads(path.read_text())
    assert record["adjudications"][:-1] == json.loads(before)["adjudications"]
    entry = record["adjudications"][-1]
    assert driver.spec_key(entry) == TRIAGE_KEY
    assert entry["judged_on_utc"] == "2026-11-26"
    assert f"written on {written} UTC" in record["date_conventions"]


def test_adjudicate_stops_on_a_verdict_judged_after_the_written_day(
    triage_stage, monkeypatch
):
    """The MOCK verdict is re-judged 2026-11-27, after the written day."""
    stage, path = triage_stage
    case = stage / "audit" / "cases" / TRIAGE_CASE
    shutil.rmtree(case)
    mock_case(stage / "audit" / "cases", judged_at="2026-11-27T01:00:00+00:00")
    monkeypatch.setattr(driver, "load_spec", lambda: triage_spec(written=TRIAGE_DAY))
    monkeypatch.setattr(driver, "utc_today", lambda: "2026-11-27")
    before = path.read_bytes()
    with pytest.raises(SystemExit, match="precedes the day of a verdict"):
        driver.adjudicate(SimpleNamespace(stage_dir=stage))
    assert path.read_bytes() == before


def test_judge_isolation_accepts_first_party_api_key_and_rejects_unlisted_methods(
    tmp_path,
):
    """d3512 opt-in first-party api_key verdicts pass judge_isolation_problems
    and PROVENANCE_GROUPS while claude.ai and api_key_helper stay refused."""
    declared = "claude api_key login (first-party ANTHROPIC_API_KEY), Max 2026-12-03"
    assert driver.PROVENANCE_GROUPS[declared] == "isolated: first-party api_key"

    case = _audit(tmp_path, [NEW])
    verdict = _verdict([NEW])
    write_verdict(
        case,
        verdict,
        judge_auth={"method": "api_key", "account": None, "org": None},
        judge_account_declared=declared,
    )
    meta = json.loads((case / "verdict.meta.json").read_text())
    prompt = (case / "prompt.md").read_bytes()

    assert driver.judge_isolation_problems(case, meta, prompt, verdict) == []

    for bad_method in ("claude.ai", "api_key_helper", None):
        bad_meta = {
            **meta,
            "judge_auth": {"method": bad_method, "account": None, "org": None},
        }
        problems = driver.judge_isolation_problems(case, bad_meta, prompt, verdict)
        assert any("oauth_token/api_key" in p for p in problems), (bad_method, problems)
