"""Build the Claude Opus 5.6 and Claude Sonnet 5.6 release from a gated stage.

The stage must have passed the strict export (finish_claude56.py --step export). This
script checks it again from the committed records, then writes the pointer, the
version list, the annotations and the paper snapshot. docs/claude56/release.json holds
the release's facts, and the counts come from the build and its rulings, so nothing
here types a tag, a date, an engine version or a count.

It writes only to a clean checkout. If it stops after it began to write, it prints the
git commands that put the files back. See docs/claude56/design.md.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import csv
import datetime
import functools
import hashlib
import json
import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
os.environ["OPENBLAS_NUM_THREADS"] = "1"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import date_claude56_judge_verdicts as dating  # noqa: E402
import finish_claude56 as driver  # noqa: E402

# The treatment check is release-independent; reuse it unchanged.
from freeze_adds0928 import validate_treatment  # noqa: E402

# Reuse the manifest comparison release_20261006.py defines.
from release_20261006 import leaf_paths  # noqa: E402

from policybench.paper_results import count_word, payload_readings  # noqa: E402
from policybench.reference_exclusions import (  # noqa: E402
    ENGINE_DEFECT,
    LATER_LAW,
    UNLISTED_INPUT,
    exclusion_basis,
)
from policybench.reference_readings import ReferenceReadingError  # noqa: E402
from policybench.reference_record import exclusion_summary_note  # noqa: E402
from policybench.release_facts import refuse_marks, refuse_rehearsal  # noqa: E402
from policybench.saved_csv import read_csv  # noqa: E402

RUN = driver.RUN_NAME
NEW_MODELS = dict(driver.MODELS)
BOARD_MODELS = driver.BOARD_MODELS
ADJUDICATIONS = driver.ADJUDICATIONS
# The published annotations the adjudications and amendments are applied to.
ANNOTATION_CSVS = ("us_audit_row_annotations.csv", "us_case_notes.csv")
EXPLANATIONS = driver.REFERENCE_EXPLANATIONS.name
# The wording amendments record, as it is committed beside the adjudications.
COMMITTED_AMENDMENTS = f"us_{driver.AMENDMENTS}"
EXCLUSIONS = driver.EXCLUSIONS_NAME
READINGS = driver.READINGS_NAME
# The households never change; the references come from the release's build.
PINNED_REFERENCES = ("scenarios.csv", "scenarios.csv.meta.json")
SNAPSHOT = driver.SNAPSHOT_MANIFEST.parent
ANNOTATIONS = Path("annotations") / RUN
POINTER = Path("app/src/data.artifact.json")
VERSIONS = Path("app/src/data.versions.json")
# The version number of the board this release publishes, and how it scores.
NEW_VERSION = "1.2"
SEVERAL_ANSWERS = "More than one answer can be right"
APP_SNAPSHOT = Path("app/src/paperSnapshot.json")
# Every tracked file the freeze writes is one of these or in one of these folders.
# (The payload's copy in app/.cache is ignored by git.)
WRITTEN = (POINTER, VERSIONS, APP_SNAPSHOT, SNAPSHOT, ANNOTATIONS)
RESTORE = "\n".join(
    f"  {command} {' '.join(map(str, WRITTEN))}"
    for command in (
        "git restore --source=HEAD --staged --worktree --",
        "git clean -fd --",
    )
)


# How the manifest names each reason's counts.
REASON_FIELDS = {
    UNLISTED_INPUT: "by_unlisted_input",
    ENGINE_DEFECT: "by_engine_defect_root_cause",
    LATER_LAW: "by_later_law_root_cause",
}
MANIFEST_CHANGES = (
    ("audit_annotation_artifacts", "files"),
    ("audit_annotation_artifacts", "developer_adjudications"),
    ("audit_annotation_artifacts", "judge_provenance"),
    # The note counts the audited prediction rows, which the new models extend.
    ("audit_annotation_artifacts", "note"),
    ("committed_snapshot_artifacts", "model_serving_config.json"),
    ("committed_snapshot_artifacts", "us_impact_summary_by_model.csv"),
    ("committed_snapshot_artifacts", "us_reference_outputs.csv"),
    ("description",),
    ("files",),
    ("live_dashboard_artifact",),
    ("model_response_date",),
    ("published_dashboard_artifact",),
    # verify_exclusion_summary counts each of these again from the exclusion record.
    ("reference_exclusions", "file"),
    ("reference_exclusions", "outputs"),
    ("reference_exclusions", "scored_outputs_per_model"),
    ("reference_exclusions", "by_reason"),
    *(("reference_exclusions", field) for field in REASON_FIELDS.values()),
    ("reference_exclusions", "note"),
    # verify_readings_summary counts it again from the build's record.
    ("reference_readings",),
    # verify_frozen compares each of these with the build's sidecar.
    ("reference_output_refresh", "snapshot_date"),
    ("reference_output_refresh", "date"),
    ("reference_output_refresh", "regenerated_at_utc"),
    ("reference_output_refresh", "reference_csv_sha256"),
    ("reference_output_refresh", "policyengine_version"),
    ("reference_output_refresh", "policyengine_us_version"),
    ("reference_output_refresh", "policyengine_us_data_build_id"),
    ("reference_output_refresh", "policyengine_us_dataset"),
    ("reference_output_refresh", "policyengine_us_dataset_uri"),
    ("reference_output_refresh", "policyengine_us_data_artifact_sha256"),
    ("rendered_paper_artifacts",),
    ("reproducibility_notes",),
    ("scope", "models"),
    ("snapshot_date",),
    ("source_run_artifacts", RUN, "files"),
)
MANIFEST_PINNED = frozenset(
    {*(("source_run_artifacts", RUN, "files", name) for name in PINNED_REFERENCES)}
)


def read_json(path: Path) -> dict:
    """Read an object, with the filename retained in parse failures."""
    return json.loads(path.read_text())


def uncommitted_files() -> list[str]:
    """Every file git reports as changed, staged or untracked in this checkout."""
    status = driver.git_output("status", "--porcelain", "--untracked-files=all")
    driver.require(
        status.returncode == 0, f"git status failed: {status.stderr.decode().strip()}"
    )
    return status.stdout.decode().splitlines()


def require_clean_checkout() -> None:
    """The freeze writes only to a checkout with nothing uncommitted, so that every
    change git shows afterwards is the freeze's, and git can put it back."""
    changed = uncommitted_files()
    if changed:
        raise SystemExit(
            f"The freeze needs a clean checkout, and {len(changed)} files are not "
            f"committed: {changed[:8]}. Commit them or move them out of the checkout. "
            "If they are what an earlier freeze wrote before it stopped, put them back "
            f"with:\n{RESTORE}"
        )


@contextlib.contextmanager
def restorable_writes():
    """Say how to put the files back when the freeze stops after it began to write."""
    try:
        yield
    except BaseException:
        print(
            "The freeze stopped after it began to write, so the checkout holds part of "
            "a release. The checkout was clean before it, so these commands put back "
            f"every tracked file it wrote:\n{RESTORE}",
            file=sys.stderr,
        )
        raise


# Reviewable deterministic JSON, written in one step.
write_json = driver.write_json


def manifest_core_digest(manifest: dict) -> str:
    """Bind the frozen manifest independently of the final rendered paper."""
    core = {
        key: value
        for key, value in manifest.items()
        if key != "rendered_paper_artifacts"
    }
    text = json.dumps(core, indent=2, sort_keys=True) + "\n"
    return hashlib.sha256(text.encode()).hexdigest()


def well_formed_sha256(value) -> bool:
    """Whether ``value`` spells a sha256 digest: 64 lowercase hex digits."""
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def digest(path: Path) -> str:
    """Hash a file without holding its bytes in memory."""
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def judged_cases(audit: Path) -> list[str]:
    """The cases validate_verdicts requires a verdict for, from the manifest.

    A stage without a manifest has none; the receipt then fails to bind
    audit/cases.jsonl.
    """
    manifest = audit / "cases.jsonl"
    if not manifest.is_file():
        return []
    items = map(json.loads, manifest.read_text().splitlines())
    return [item["case_id"] for item in items if not item["parse_failure_only"]]


def verify_freezer_destinations(freezer) -> None:
    """freeze_snapshot must write into this checkout, and only there.

    Both modules find the checkout from their own file, so they agree unless
    another checkout's freeze_snapshot.py comes first on the import path; that
    freezer would overwrite the other checkout's tracked snapshot.
    """
    expected = {
        "ROOT": ROOT,
        "SNAPSHOT_DIR": ROOT / SNAPSHOT,
        "RUN_DEST": ROOT / SNAPSHOT / "runs" / RUN,
        "ANNOTATIONS_DEST": ROOT / ANNOTATIONS,
    }
    elsewhere = {
        name: str(getattr(freezer, name))
        for name, path in expected.items()
        if Path(getattr(freezer, name)).resolve() != path.resolve()
    }
    if elsewhere or freezer.RUN_LABEL != RUN:
        raise SystemExit(
            f"freeze_snapshot would write outside this checkout ({ROOT}): "
            f"{elsewhere or freezer.RUN_LABEL}"
        )


def release_spec(tag: str) -> dict:
    """docs/claude56/spec.json, once its days fit release.json's.

    release.json names the tag and the snapshot's day, and the tag carries that day.
    The spec names the days people's decisions were written: the ruled drops' between
    their last ruling and the snapshot, and the triage decisions' between their own
    day and the snapshot. Two waves of one day share a written day, because the
    record states one written day for each wave.
    """
    facts, spec = driver.FACTS, driver.load_spec()
    if tag != driver.RELEASE_TAG:
        raise SystemExit(f"{driver.FACTS_PATH} names {driver.RELEASE_TAG}, not {tag}")
    snapshot = facts.snapshot_date
    if facts.release_day != snapshot.replace("-", ""):
        raise SystemExit(
            f"{driver.FACTS_PATH}: the tag {tag} and the snapshot_date {snapshot} are "
            "of different days"
        )

    def written(decided: str | None, name: str) -> str:
        day = driver.utc_day(spec.get(name))
        if decided is None or day is None or not decided <= day <= snapshot:
            raise SystemExit(
                f"{driver.SPEC_PATH}'s {name} must be a day (YYYY-MM-DD) from the "
                f"decisions' own ({decided!r}) to the snapshot's ({snapshot}); it is "
                f"{spec.get(name)!r}"
            )
        return day

    ruled = driver.ruled_day(spec)
    ruled_written = (
        None if ruled is None else written(ruled, "ruled_adjudications_written_on")
    )
    if spec["triage_adjudications"]:
        decided = driver.utc_day(spec.get("triage_decided_on"))
        triage_written = written(decided, "triage_adjudications_written_on")
        if decided == ruled and triage_written != ruled_written:
            raise SystemExit(
                f"{driver.SPEC_PATH}: the ruled and the triage decisions are both of "
                f"{ruled}, so they need one written day, not {ruled_written} and "
                f"{triage_written}"
            )
    return spec


def verify_snapshot_day(snapshot_date: str, window: str, today: str) -> None:
    """The snapshot's day is on or after the last answer's UTC date (the end of the
    model response window) and no later than today's UTC date. main checks it before
    any write, in the dry run too."""
    parts = window.split(" to ") if isinstance(window, str) else []
    end = driver.utc_day(parts[-1]) if len(parts) == 2 else None
    if end is None:
        raise SystemExit(f"The model response window does not end on a day: {window!r}")
    if not end <= snapshot_date <= today:
        raise SystemExit(
            f"{driver.FACTS_PATH}'s snapshot_date ({snapshot_date}) must fall on or "
            f"after the last answer's UTC date ({end}) and no later than today's UTC "
            f"date ({today})"
        )


# The treatment fingerprint policybench.supervisor writes for each run.
FINGERPRINT_VERSION = 3


def verify_fingerprint_fields(freezer, state: dict, state_path: Path) -> None:
    """The run state's treatment fingerprint is version 3 with exactly its fields.

    The shared check in validate_treatment also takes versions 1 and 2, a
    fingerprint without a version and fields it does not compare. Each new run was
    made by a supervisor that writes version 3, so any other fingerprint stops here,
    before validate_treatment compares the values with the model's card.
    """
    fingerprint = state["treatment_fingerprint"]
    from policybench.config import MODELS
    from policybench.model_cards import openrouter_routing_for

    fields = (
        freezer.LEGACY_TREATMENT_FINGERPRINT_FIELDS
        | freezer.V2_TREATMENT_FINGERPRINT_FIELDS
        | freezer.V3_TREATMENT_FINGERPRINT_FIELDS
    )
    model = state.get("model")
    if model in MODELS and openrouter_routing_for(MODELS[model]) is not None:
        fields = fields | {"openrouter_provider"}
    version = fingerprint.get("fingerprint_version")
    if type(version) is not int or version != FINGERPRINT_VERSION:
        raise SystemExit(
            f"{state_path}: the treatment fingerprint's version is {version!r}, "
            f"not the supervisor's {FINGERPRINT_VERSION}"
        )
    if set(fingerprint) != fields:
        raise SystemExit(
            f"{state_path}: the treatment fingerprint holds "
            f"{sorted(set(fingerprint) - fields)} beyond and lacks "
            f"{sorted(fields - set(fingerprint))} of version "
            f"{FINGERPRINT_VERSION}'s fields"
        )


def verify_frozen_bindings(manifest: dict) -> None:
    """After the freeze, the app's pointer is the frozen manifest's live dashboard
    artifact, and each frozen annotation file is at the manifest's pin. finalize runs
    this, so an edit between the freeze and finalize stops the release."""
    live = manifest.get("live_dashboard_artifact")
    live = live if isinstance(live, dict) else {}
    path = ROOT / POINTER
    pointer = read_json(path) if path.is_file() else {}
    keys = ("tag", "asset", "url", "sha256", "bytes")
    differ = [k for k in keys if live.get(k) is None or pointer.get(k) != live[k]]
    if differ:
        raise SystemExit(
            f"{POINTER} is not the frozen manifest's live_dashboard_artifact: "
            f"{differ}; re-freeze this stage"
        )
    annotations = manifest.get("audit_annotation_artifacts")
    annotations = annotations if isinstance(annotations, dict) else {}
    files = annotations.get("files")
    if annotations.get("path") != str(ANNOTATIONS) or not (
        isinstance(files, dict) and files
    ):
        raise SystemExit(
            f"The frozen manifest pins no annotation files at {ANNOTATIONS}"
        )
    moved = [
        name
        for name, pin in sorted(files.items())
        if not (ROOT / ANNOTATIONS / name).is_file()
        or digest(ROOT / ANNOTATIONS / name) != pin
    ]
    if moved:
        raise SystemExit(
            f"Frozen annotation files differ from the manifest's pins: {moved}; "
            "re-freeze this stage"
        )


def verify_upgrade(stage: Path) -> dict:
    """Check the stage's installed references again: stage.json records a full release
    stage (not early, not partial) and the pinned build, and every staged scoring file
    is at its pin."""
    prepared = read_json(stage / "stage.json")
    driver.require_release_stage(prepared)
    installed = driver.stage_upgrade(stage)
    driver.verify_reference_pins(stage / "scoring", "Staged scoring")
    return installed


def verify_held_references(source_us: Path) -> None:
    """Every held-reference decision still names the value being published. The held
    records keep the base release's bytes, and the staged references still give each
    held dollar value, or the value a ruling of this release corrects it to: a held
    record stops applying where its reference changes (policybench/held_references.py).
    """
    path = Path("reference_audit/held_references.json")
    committed = driver.base_commit_blob(path)
    current = ROOT / path
    if not current.is_file() or current.read_bytes() != committed:
        raise SystemExit("held_references.json changed from the base release")
    with (source_us / driver.CSV_NAME).open(newline="") as stream:
        references = {
            (row["scenario_id"], row["variable"]): float(row["value"])
            for row in csv.DictReader(stream)
        }
    corrected = driver.corrected_references()
    for record in json.loads(committed)["records"]:
        key = driver.spec_key(record)
        value = references.get(key)
        held = corrected[key]["new"] if key in corrected else record["reference"]
        if value is None or abs(value - held) > 0.005:
            raise SystemExit(f"Held reference changed: {key}: {value!r}")


def reference_engine_setup(freezer, source_us: Path) -> dict:
    """Read the staged sidecar's engine setup with the freezer's own checks.

    freeze_snapshot reads the builder from the sidecar's last upgrade and requires
    that the script committed in the folder it names is the one that ran. This
    read-only step puts the freezer's input path back afterwards.
    """
    previous_meta = freezer.REFERENCE_META_SOURCE
    try:
        freezer.REFERENCE_META_SOURCE = source_us / driver.META_NAME
        return freezer.read_reference_engine_setup()
    finally:
        freezer.REFERENCE_META_SOURCE = previous_meta


def verify_verdicts(stage: Path) -> None:
    """Every judged verdict passes the driver's own check against the bound seed, and
    every prompt is what the pinned sources give.

    The receipt binds hashes only. A kept verdict edited after the export, with its
    receipt entry rewritten, must still be the seed's byte for byte, and every new one
    must be bound to its prompt and its judge. Without ``remove_invalid``,
    validate_verdicts changes nothing.
    """
    seed = driver.load_seed(stage)
    driver.verify_rendered_audit(stage, seed)
    pending = driver.validate_verdicts(stage / "audit", seed=seed)
    if pending:
        raise SystemExit(
            f"{len(pending)} staged verdicts fail validation: {pending[:8]}; "
            "run judge and export again"
        )


def verify_receipt(stage: Path, payload_path: Path, tag: str) -> dict:
    """The strict export receipt must bind this payload and all staged evidence."""
    receipt = read_json(stage / "release-ready.json")
    want = {
        "payload_sha256": digest(payload_path),
        "models": BOARD_MODELS,
        "partial": False,
        "release_tag": tag,
        "rehearsal": driver.FACTS.rehearsal,
    }
    # A flag must be the boolean itself, not a 0 that equals it.
    differ = [
        name
        for name, value in want.items()
        if type(receipt.get(name)) is not type(value) or receipt[name] != value
    ]
    if differ:
        raise SystemExit(
            f"Strict export receipt does not match {payload_path.name} in {differ} "
            f"(release tag {tag!r}, rehearsal {driver.FACTS.rehearsal}); export again "
            f"after {driver.FACTS_PATH} or the payload changes"
        )
    if (
        receipt.get("base_tag") != driver.BASE_TAG
        or receipt.get("base_sha256") != driver.BASE_SHA256
    ):
        raise SystemExit(
            f"Strict export receipt does not name {driver.BASE_RELEASE} as its base "
            f"({receipt.get('base_tag')!r}, {receipt.get('base_sha256')!r})"
        )
    review = driver.review_digests()
    if receipt.get("review") != review:
        raise SystemExit(
            f"Strict export receipt was made under {receipt.get('review')!r}, and the "
            f"outside reader's review is {review!r} now; export again"
        )
    if not receipt.get("files"):
        raise SystemExit("Strict export receipt is missing staged evidence hashes")
    for name, expected in receipt["files"].items():
        source = (stage / name).resolve()
        if (
            not source.is_relative_to(stage)
            or not source.is_file()
            or digest(source) != expected
        ):
            raise SystemExit(f"Staged evidence changed since strict export: {name}")
    driver.verify_verdict_inventory(stage / "audit")
    bundle = Path("publish") / RUN
    required = [bundle / "us" / name for name in driver.REFERENCE_FILES]
    required += [bundle / "us" / READINGS]
    required += [bundle / "us/predictions.csv", bundle / "annotations" / ADJUDICATIONS]
    required += [bundle / "annotations" / name for name in ANNOTATION_CSVS]
    required += [bundle / "annotations" / EXPLANATIONS]
    # Each new model's pinned run files, and the prepare-time hashes.
    required += [
        Path("inputs") / slug / name
        for slug in NEW_MODELS
        for name in driver.PINNED_INPUTS
    ]
    # The build install-references copied into the stage.
    required += [
        Path(driver.BUILD_COPY) / name
        for name in driver.expected_upgrade_record()["sha256"]
    ]
    required += [Path("model-provenance.json")]
    # What the adjudication and verdict gates allow rests on these.
    required += [Path(driver.PROMPT_CHANGES), Path("stage.json")]
    required += [
        Path(name)
        for name in (driver.AMENDMENTS, driver.RESTATED)
        if (stage / name).exists()
    ]
    # Every judged case's audit evidence, as validate_verdicts reads it: an
    # unbound verdict or sidecar could be edited and re-hashed after export.
    # So could the transcript the provenance gate reads for an isolated judge.
    required += [Path("audit/cases.jsonl"), Path("audit/schema.json")]
    for case in judged_cases(stage / "audit"):
        directory = Path("audit/cases") / case
        required += [
            directory / name for name in ("verdict.json", "verdict.meta.json")
        ] + [directory / "prompt.md"]
        if (stage / directory / "claude.transcript.jsonl").is_file():
            required.append(directory / "claude.transcript.jsonl")
    unbound = [str(p) for p in required if str(p) not in receipt["files"]]
    if unbound:
        raise SystemExit(f"Strict export receipt does not bind: {unbound}")
    verify_run_gates_bound(receipt)
    return receipt


def verify_run_gates_bound(receipt: dict) -> None:
    """The receipt binds the run gates' record as committed at HEAD, and
    driver.verify_run_gate_pins checks that record: every gate and cap passed on the
    spec's run blocks, and the committed input pins name the run files it gated. This
    reads no run folder."""
    gates = {"path": driver.RUN_GATES_PATH, "sha256": digest(driver.RUN_GATES)}
    if receipt.get("run_gates") != gates:
        raise SystemExit(
            f"Strict export receipt does not bind {driver.RUN_GATES_PATH} as "
            f"committed ({receipt.get('run_gates')!r}); export again"
        )
    driver.verify_run_gate_pins()


def repository_input_changes(
    receipt: dict, current: dict, *, accept_postrender: bool = True
) -> list[str]:
    """Names differing from export and the accepted freeze or render outputs.

    Keep removed render outputs in the inventory so their recorded absence
    remains bound even when they were added after export.
    """
    bound = receipt.get("repository_inputs")
    if not isinstance(bound, dict) or not bound:
        raise SystemExit("Strict export receipt does not bind repository inputs")
    postfreeze = receipt.get("repository_postfreeze", {})
    postrender = receipt.get("repository_postrender", {})
    if not isinstance(postfreeze, dict) or not isinstance(postrender, dict):
        raise SystemExit("Strict export receipt has malformed repository output hashes")
    names = set(bound) | set(current)
    if accept_postrender:
        names |= set(postrender)
    return sorted(
        name
        for name in names
        if (
            (accept_postrender and name in postrender)
            and current.get(name) != postrender[name]
        )
        or (
            not (accept_postrender and name in postrender)
            and (
                name not in bound or name not in current or current[name] != bound[name]
            )
            and not (
                name in {str(SNAPSHOT / "manifest.json"), str(VERSIONS)}
                and name in postfreeze
                and current.get(name) == postfreeze[name]
            )
        )
    )


def version_description(several: int, dropped: int, models: int) -> str:
    """A version's line in the version list: how it scores and how many models it has.

    ``several`` counts the questions that accept more than one answer, and ``dropped``
    the disputed answers no model is scored on.
    """
    if several:
        questions = "question" if several == 1 else "questions"
        rule = f"{SEVERAL_ANSWERS} for {count_word(several)} {questions}"
    else:
        rule = "One right answer per question"
    answers = "answer" if dropped == 1 else "answers"
    left_out = (
        f", with {count_word(dropped)} disputed {answers} left out" if dropped else ""
    )
    return f"{rule}{left_out} - {models} models"


def versions_before() -> dict:
    """The version list this release starts from, made from the base release's.

    This release changes how an answer is scored, so its board gets a version of its
    own. The base release's board keeps its number and is pinned to its own artifact,
    so a reader can still open it. The new version starts with its rule alone;
    release_versions adds the counts at the freeze.
    """
    out = json.loads(driver.base_commit_blob(VERSIONS))
    at = [i for i, item in enumerate(out["versions"]) if item["id"] == out["default"]]
    if len(at) != 1 or out["versions"][at[0]].get("artifact") != {"pointer": "live"}:
        raise SystemExit(
            f"{driver.BASE_RELEASE}'s default version is not the live-pointer version"
        )
    if NEW_VERSION in {item["id"] for item in out["versions"]}:
        raise SystemExit(f"{driver.BASE_RELEASE} already lists version {NEW_VERSION}")
    old = out["versions"][at[0]]
    dropped = len(driver.base_exclusion_record()["exclusions"])
    out["versions"][at[0] : at[0] + 1] = [
        {
            **old,
            "id": NEW_VERSION,
            "label": NEW_VERSION,
            "description": f"{SEVERAL_ANSWERS} where a question leaves a fact open - "
            f"{driver.BASE_MODELS} models",
        },
        {
            **old,
            "artifact": json.loads(driver.base_commit_blob(POINTER)),
            "description": version_description(0, dropped, driver.BASE_MODELS),
        },
    ]
    out["default"] = NEW_VERSION
    return out


def verify_repository_inputs(receipt: dict) -> None:
    """Check every repository file the release reads before any of them changes.

    Scoring data and the version list's earlier entries keep the base release's values.
    The dependency files, the audit folder's inputs, the manifest and the rendered
    paper must be the ones the export read. A completed freeze records the two files it
    replaces, and finalize records the publication check and the rendered paper.
    """
    for name in driver.BASE_REPOSITORY_INPUT_FILES:
        path = ROOT / name
        if not path.is_file() or path.read_bytes() != driver.base_commit_blob(name):
            raise SystemExit(f"Repository input changed from the base release: {name}")
    versions = read_json(ROOT / VERSIONS)
    base_versions = versions_before()
    preserved = copy.deepcopy(versions)
    for row in preserved.get("versions", []):
        if row.get("id") == base_versions["default"]:
            original = next(
                item
                for item in base_versions["versions"]
                if item["id"] == base_versions["default"]
            )
            for key in ("description", "snapshotLabel"):
                row[key] = original[key]
    if preserved != base_versions:
        raise SystemExit(
            "Historical data.versions.json entries changed from the base release"
        )
    bound = receipt.get("repository_inputs")
    if not isinstance(bound, dict) or not bound:
        raise SystemExit("Strict export receipt does not bind repository inputs")
    current = driver.repository_input_hashes(ROOT)
    changed = repository_input_changes(receipt, current)
    if changed:
        raise SystemExit(f"Repository inputs changed since strict export: {changed}")


def finalize(stage: Path, receipt: dict, freezer, snapshot_date: str) -> None:
    """Check the publication check's record and the rendered paper, then bind both.

    The committed references and the predictions asset must still be what the freeze
    wrote. The publication check must have rewritten sweep_timing.json since the
    export, and must have read PyPI's newest policyengine-us on or after
    ``snapshot_date``, which must be the day the frozen manifest states.
    """
    manifest_name = str(SNAPSHOT / "manifest.json")
    timing_name = str(driver.SWEEP_TIMING_PATH)
    pdf_name = "app/public/paper/policybench.pdf"
    web = "app/public/paper/web/"
    # The export binds the absence of these too, as None.
    optional = {pdf_name, *map(str, driver.OPTIONAL_INPUT_FILES)}

    def allowed(name: str) -> bool:
        return name in {timing_name, manifest_name, pdf_name} or name.startswith(web)

    def sha256(value) -> bool:
        return (
            isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None
        )

    def hashes(value) -> bool:
        if not isinstance(value, dict):
            return False
        return all(
            isinstance(name, str)
            and (
                (name == web and pin in (None, "directory"))
                or (name != web and sha256(pin))
                or (pin is None and (name in optional or name.startswith(web)))
            )
            for name, pin in value.items()
        )

    bound = receipt.get("repository_inputs")
    postfreeze = receipt.get("repository_postfreeze")
    required = {str(name) for name in driver.REPOSITORY_INPUT_FILES}
    if (
        not hashes(bound)
        or not (required | optional | {web}).issubset(bound)
        or any(not sha256(bound[name]) for name in required)
        or not hashes(postfreeze)
        or set(postfreeze) != {manifest_name, str(VERSIONS)}
        or not sha256(receipt.get("postfreeze_manifest_core"))
        or not sha256(receipt.get("predictions_asset_sha256"))
    ):
        raise SystemExit(
            "Finalize requires a completed freeze with well-formed repository_inputs, "
            "repository_postfreeze, postfreeze_manifest_core and "
            "predictions_asset_sha256; re-freeze this stage"
        )
    # Before any other repository read, on every finalize.
    verify_committed_references(ROOT / SNAPSHOT)
    # The asset to upload, and the frozen predictions it was compared with, are still
    # what the freeze wrote.
    asset = "predictions.csv.gz"
    for path in (stage / asset, ROOT / SNAPSHOT / "runs" / RUN / asset):
        if not path.is_file() or digest(path) != receipt["predictions_asset_sha256"]:
            raise SystemExit(
                f"{path.name} at {path.parent} is not the predictions asset the "
                "freeze wrote; re-freeze this stage"
            )
    postrender = receipt.get("repository_postrender", {})
    if not hashes(postrender) or any(not allowed(name) for name in postrender):
        raise SystemExit("Strict export receipt has malformed repository render hashes")
    driver.require_release_stage(read_json(stage / "stage.json"))
    current = driver.repository_input_hashes(ROOT)
    changed = repository_input_changes(receipt, current, accept_postrender=False)
    forbidden = [name for name in changed if not allowed(name)]
    if forbidden:
        raise SystemExit(f"Finalize refuses repository changes: {forbidden}")
    if driver.utc_day(snapshot_date) is None:
        raise SystemExit(
            f"Finalize needs a snapshot_date (YYYY-MM-DD): {snapshot_date!r}"
        )
    if timing_name not in changed:
        raise SystemExit(
            f"Finalize requires the publication check's record: {timing_name} is "
            "unchanged since export; run sweep_timing.py check as "
            "docs/claude56/design.md says, then finalize"
        )
    # The publication check rewrote sweep_timing.json. Check its new record against the
    # build, and that it read PyPI's newest release on or after the snapshot's day.
    driver.stage_upgrade(stage)
    driver.verify_publication_record(checked_on_or_after=snapshot_date)
    manifest = read_json(ROOT / manifest_name)
    if manifest_core_digest(manifest) != receipt["postfreeze_manifest_core"]:
        raise SystemExit("Manifest core changed since the completed freeze")
    if manifest.get("snapshot_date") != snapshot_date:
        raise SystemExit(
            f"snapshot_date {snapshot_date!r} is not the day the frozen manifest "
            f"states ({manifest.get('snapshot_date')!r})"
        )
    verify_frozen_bindings(manifest)
    if manifest.get("rendered_paper_artifacts") != freezer.rendered_paper_artifacts():
        raise SystemExit("Rendered paper differs from the manifest pins")
    expected = (
        json.dumps(freezer.app_paper_snapshot(manifest), indent=2, sort_keys=True)
        + "\n"
    )
    app_snapshot = ROOT / "app/src/paperSnapshot.json"
    if not app_snapshot.is_file() or app_snapshot.read_bytes() != expected.encode():
        raise SystemExit("app/src/paperSnapshot.json differs from the manifest")
    accepted = {name: current.get(name) for name in changed}
    candidate = {**receipt, "repository_postrender": accepted}
    # Reuse the base-release and historical-version gates with the new bindings.
    verify_repository_inputs(candidate)
    pending = stage / "release-ready.json.finalizing"
    try:
        write_json(pending, candidate)
        os.replace(pending, stage / "release-ready.json")
    finally:
        pending.unlink(missing_ok=True)
    print(f"Finalized publication and rendered paper bindings in {stage}")


def verify_release_exclusions(stage: Path, receipt: dict, text: str) -> str:
    """The stage scores on the release's exclusion record: the base release's records,
    unchanged, less the returned ones, and the approved drops
    (driver.release_exclusion_record).

    ``text`` is that record as the builder spells it. The staged record must be those
    bytes, the receipt must bind them, and stage.json must record them as part of the
    installed build. Returns the record's sha256.
    """
    bound = str(Path("publish") / RUN / "us" / EXCLUSIONS)
    expected = hashlib.sha256(text.encode()).hexdigest()
    if expected != driver.RELEASE_REFERENCE_SHA256[EXCLUSIONS]:
        raise SystemExit(
            f"The {driver.RELEASE_ENGINE} {EXCLUSIONS} does not match its pin"
        )
    staged = stage / bound
    if not staged.is_file() or staged.read_bytes() != text.encode():
        raise SystemExit(
            f"Staged {EXCLUSIONS} is not the {driver.RELEASE_ENGINE} build's record; "
            "run --step install-references"
        )
    if receipt["files"].get(bound) != expected:
        raise SystemExit(
            f"Strict export receipt does not bind {driver.RELEASE_ENGINE}'s "
            f"{EXCLUSIONS}"
        )
    prepared = read_json(stage / "stage.json")
    recorded = prepared.get("files")
    if (
        "exclusions_installed" in prepared
        or not isinstance(recorded, dict)
        or recorded.get(bound) != expected
    ):
        raise SystemExit(
            f"stage.json does not record {driver.RELEASE_ENGINE}'s exclusion "
            "record, or records an exclusion install; run --step install-references"
        )
    return expected


def verify_scored_outputs(country: dict, exclusions: list[dict]) -> None:
    """The payload publishes the release's exclusions and scores what remains.

    Its referenceExclusions name the record's outputs, in the record's order,
    and it scores every model on the outputs left. The rebuild checks the
    whole payload; this names the two counts the release states.
    """
    published = [
        (item.get("scenarioId"), item.get("variable"))
        for item in country.get("referenceExclusions", [])
    ]
    expected = [driver.spec_key(record) for record in exclusions]
    if len(expected) != driver.RELEASE_EXCLUSIONS:
        raise SystemExit(
            f"The release's exclusion record lists {len(expected)} outputs; "
            f"the release excludes {driver.RELEASE_EXCLUSIONS}"
        )
    if published != expected:
        differ = sorted(set(published) ^ set(expected)) or ["their order"]
        raise SystemExit(
            f"The payload's {len(published)} excluded outputs are not the "
            f"release's {len(expected)}: {differ[:8]}"
        )
    scored = {row["model"]: row.get("n") for row in country["modelStats"]}
    count = driver.RELEASE_SCORED
    off = {model: n for model, n in scored.items() if n != count}
    if off:
        raise SystemExit(f"Every model must be scored on {count} outputs: {off}")


def verify_accepted_answers(country: dict, source_us: Path) -> list[dict]:
    """The payload is scored with the release's record of accepted answers.

    The staged record is the one the staged sidecar names and the build's own, and the
    payload publishes it. A record that is missing, unnamed or another's is refused, so
    a question with several right answers is never scored on the first one alone. So is
    one that lists no household (run_readings). Returns the record's households.
    """
    try:
        entries = payload_readings(country, source_us)
    except ReferenceReadingError as error:
        raise SystemExit(f"The staged {READINGS}: {error}") from None
    record = source_us / READINGS
    pin = driver.RELEASE_REFERENCE_SHA256[READINGS]
    found = digest(record) if record.is_file() else None
    if found != pin or entries != driver.accepted_readings():
        raise SystemExit(
            f"The staged {READINGS} is not the {driver.RELEASE_ENGINE} build's; run "
            "--step install-references and export again"
        )
    return entries


def verify_judge_provenance(
    stage: Path, receipt: dict, rejudged: frozenset[str]
) -> None:
    """The judge provenance record is the one export bound, and still true.

    The record is a repository file (driver.JUDGE_PROVENANCE), so the receipt
    binds it apart from the stage's files. Its bytes must be the ones export
    hashed, and it must still describe the staged new verdicts and their
    transcripts, as export checked.
    """
    bound = receipt.get("judge_provenance")
    if (
        not isinstance(bound, dict)
        or bound.get("path") != driver.JUDGE_PROVENANCE_PATH
        or not driver.JUDGE_PROVENANCE.is_file()
        or bound.get("sha256") != digest(driver.JUDGE_PROVENANCE)
    ):
        raise SystemExit(
            f"{driver.JUDGE_PROVENANCE_PATH} is not the judge provenance record "
            "the strict export bound; export again"
        )
    driver.verify_judge_provenance(
        stage / "audit" / "cases", rejudged, driver.JUDGE_PROVENANCE
    )


def dating_preview(stage: Path, record: dict) -> str:
    """What the dating step will write from the record the freeze commits.

    dating.dating_evidence runs every check that step makes, so a record it would
    refuse stops the freeze, dry run included, before anything is written.
    """
    restated, evidence = dating.dating_evidence(stage, record)
    dropped = len(restated["exclusion_decisions"])
    return (
        f"Dating step: {len(restated['cases'])} decisions on cases judged again, "
        f"{len(restated['superseded_decisions'])} that replace an earlier one and "
        f"{dropped} outputs excluded with no verdict; "
        + (
            "it adds to the published evidence"
            if evidence != dating.base_evidence()
            else "it adds nothing to the published evidence"
        )
    )


def verify_references(
    source_us: Path,
    frozen_run: Path,
    manifest: dict,
    exclusions_sha256: str,
) -> None:
    """The staged references are the release's, and the committed ones are the base
    release's (before the freeze) or this release's (after it). The households keep the
    base release's bytes."""
    pins = manifest["source_run_artifacts"][RUN]["files"]

    def matches(path: Path, allowed: set[str]) -> bool:
        return path.is_file() and digest(path) in allowed

    for name, base_pin in driver.BASE_REFERENCE_SHA256.items():
        release_pin = driver.RELEASE_REFERENCE_SHA256[name]
        if name == EXCLUSIONS:
            staged, committed = {exclusions_sha256}, {base_pin, exclusions_sha256}
            reason = "it is not the release's record"
            whose = f"neither {driver.BASE_RELEASE}'s nor this release's"
        elif name in driver.UPGRADED_REFERENCE_FILES:
            staged, committed = {release_pin}, {base_pin, release_pin}
            reason = f"it is not the {driver.RELEASE_ENGINE} upgrade's file"
            whose = f"neither {driver.BASE_RELEASE}'s nor {driver.RELEASE_ENGINE}'s"
        else:
            staged, committed = {base_pin}, {base_pin}
            reason = f"the households keep {driver.BASE_RELEASE}'s bytes"
            whose = f"not {driver.BASE_RELEASE}'s"
        if not matches(source_us / name, staged):
            raise SystemExit(f"Staged {name} changed: {reason}")
        if not matches(frozen_run / name, committed):
            raise SystemExit(f"Committed {name} changed: it is {whose}")
        if pins.get(name) not in committed:
            raise SystemExit(f"Manifest pin for {name} is {whose}")
    # The base release has no record of accepted answers. This release's is committed
    # and pinned together, or not at all.
    release_pin = driver.RELEASE_REFERENCE_SHA256[READINGS]
    if not matches(source_us / READINGS, {release_pin}):
        raise SystemExit(
            f"Staged {READINGS} changed: it is not the {driver.RELEASE_ENGINE} "
            "upgrade's file"
        )
    committed = frozen_run / READINGS
    held = digest(committed) if committed.is_file() else None
    if held not in {None, release_pin} or pins.get(READINGS) != held:
        raise SystemExit(
            f"Committed {READINGS} and its manifest pin must both be this release's, "
            f"or both absent as in {driver.BASE_RELEASE}: the file is "
            f"{held or 'absent'} and the pin {pins.get(READINGS) or 'absent'}"
        )
    csv_allowed = {
        driver.BASE_REFERENCE_SHA256[driver.CSV_NAME],
        driver.RELEASE_REFERENCE_SHA256[driver.CSV_NAME],
    }
    if not matches(frozen_run.parents[1] / "us_reference_outputs.csv", csv_allowed):
        raise SystemExit(
            "Committed us_reference_outputs.csv changed: it is neither "
            f"{driver.BASE_RELEASE}'s nor {driver.RELEASE_ENGINE}'s"
        )
    if (
        manifest["committed_snapshot_artifacts"].get("us_reference_outputs.csv")
        not in csv_allowed
    ):
        raise SystemExit(
            "Manifest pin for us_reference_outputs.csv is neither "
            f"{driver.BASE_RELEASE}'s nor {driver.RELEASE_ENGINE}'s"
        )
    base_explanations = hashlib.sha256(
        driver.base_commit_blob(ANNOTATIONS / EXPLANATIONS)
    ).hexdigest()
    explanations_allowed = {base_explanations, driver.UPGRADED_EXPLANATIONS_SHA256}
    if (
        manifest["audit_annotation_artifacts"]["files"].get(EXPLANATIONS)
        not in explanations_allowed
    ):
        raise SystemExit(
            f"Manifest pin for {EXPLANATIONS} is neither {driver.BASE_RELEASE}'s "
            f"nor {driver.RELEASE_ENGINE}'s"
        )


def verify_explanations(staged_annotations: Path, *, stage: Path | None = None) -> None:
    """The staged explanations are the ones the release publishes: the build's, with the
    corrections the spec lists."""
    staged = staged_annotations / EXPLANATIONS
    if not staged.is_file() or digest(staged) != driver.UPGRADED_EXPLANATIONS_SHA256:
        raise SystemExit(
            f"Staged {EXPLANATIONS} is not what the {driver.RELEASE_ENGINE} build and "
            f"{driver.SPEC_PATH} give"
        )
    if stage is not None:
        built = stage / driver.BUILD_COPY / EXPLANATIONS
        if not built.is_file() or staged.read_bytes() != built.read_bytes():
            raise SystemExit(
                f"Staged {EXPLANATIONS} differs from {driver.BUILD_COPY}/{EXPLANATIONS}"
            )


def verify_adjudication_record(
    staged: Path,
    source_us: Path,
    rejudged: frozenset[str],
    amendments: list[dict],
    cases_dir: Path,
) -> int:
    """The staged record changes the base release's only as the release says.

    These are the adjudicate and triage steps' own checks, run again against the base
    release's record in git, never the working tree's copy that this freeze overwrites.
    The decisions on the outputs this release scores in another way are gone
    (driver.carried_adjudications); no other entry may go. A new entry is a ruled drop,
    a drop a model missed for the first time or a listed triage decision. A case judged
    again may change its judge fields, the answer the spec's resolutions add and the
    wording the listed amendments change.
    The record's bytes are its parsed content, its date conventions name this
    release's waves, and each wave was written on or after the day of every verdict it
    records. The record excludes exactly the outputs the staged exclusion record lists.
    Returns how many decisions are new beyond the listed ones.
    """
    from policybench.adjudications import load_adjudications, verified_exclusion_keys
    from policybench.reference_exclusions import (
        exclusion_keys,
        load_reference_exclusions,
    )

    triage = driver.triage_items()
    driver.verify_record_form(
        staged.read_text(),
        driver.base_adjudication_record(),
        driver.decision_wave(triage),
    )
    after = load_adjudications(staged)
    base = driver.carried_adjudications()
    added = driver.verify_adjudication_changes(
        base, after, rejudged, amendments, cases_dir, triage=triage
    )
    driver.verify_restatements(base, after, rejudged, cases_dir)
    driver.verify_written_days(after)
    record = read_json(staged)
    decided = verified_exclusion_keys(record, source_us, cases_dir)
    excluded = exclusion_keys(load_reference_exclusions(source_us))
    if decided != excluded:
        raise SystemExit(
            "Staged adjudications and the staged exclusion record disagree on "
            f"the excluded outputs: {sorted(decided ^ excluded)[:8]}; the release "
            f"excludes {driver.RELEASE_EXCLUSIONS}: {driver.BASE_RELEASE}'s "
            f"{driver.BASE_EXCLUSIONS}, less the {driver.RETURNED_EXCLUSIONS} it "
            f"scores again, and the {driver.NEW_EXCLUSIONS} its rulings drop"
        )
    return added


def payload_differences(
    rebuilt, staged, path: str = "payload", limit: int = 5
) -> list[str]:
    """The first ``limit`` paths at which two parsed JSON values differ.

    Key order counts, as it does in the bytes: the paths are empty exactly
    when the two values serialize to the same JSON. A list item that names a
    model is labelled with it.
    """
    found: list[str] = []

    def walk(a, b, at: str) -> None:
        if len(found) >= limit:
            return
        if isinstance(a, dict) and isinstance(b, dict):
            for key in a:
                if key in b:
                    walk(a[key], b[key], f"{at}.{key}")
                else:
                    found.append(f"{at}.{key} (only rebuilt)")
            found.extend(f"{at}.{key} (only staged)" for key in b if key not in a)
            if a.keys() == b.keys() and list(a) != list(b):
                found.append(f"{at} (key order)")
        elif isinstance(a, list) and isinstance(b, list):
            for index, (x, y) in enumerate(zip(a, b)):
                name = x.get("model") if isinstance(x, dict) else None
                label = f"{index} {name}" if isinstance(name, str) else index
                walk(x, y, f"{at}[{label}]")
            if len(a) != len(b):
                found.append(f"{at} (length {len(a)} rebuilt, {len(b)} staged)")
        elif json.dumps(a) != json.dumps(b):
            found.append(at)

    walk(rebuilt, staged, path)
    return found[:limit]


def rebuild_payload(
    stage: Path,
    receipt: dict,
    payload_path: Path,
    live: dict,
) -> None:
    """The staged payload must be what export builds from the bound bundle.

    The receipt binds the payload only by a hash beside it, so a payload edited after
    the export, with its receipt rewritten, passes every other check. Export's own build
    (driver.build_payload) runs again on a scratch copy of the bundle files the receipt
    binds, each checked against its hash, and its bytes must equal the staged payload's.
    That build repeats export's own checks: every score worked out twice, and every
    earlier model's figures the base release's once its key is put back. It works on a
    copy because the build writes into the folder it reads.
    """
    bundle = Path("publish") / RUN
    with tempfile.TemporaryDirectory(prefix="freeze-claude56-") as scratch:
        copy_root = Path(scratch) / RUN
        for name, expected in receipt["files"].items():
            if not Path(name).is_relative_to(bundle):
                continue
            target = copy_root / Path(name).relative_to(bundle)
            target.parent.mkdir(parents=True, exist_ok=True)
            driver.clone_or_copy(stage / name, target)
            if digest(target) != expected:
                raise SystemExit(f"Staged evidence changed since strict export: {name}")
        rebuilt = driver.payload_text(
            driver.build_payload(
                copy_root,
                live,
                reopened=driver.unkept_cases(stage),
                decided=driver.decided_cases(),
                reworded_notes=driver.queued_reworded_notes(),
                upgraded=driver.UPGRADED_CASES,
            )
        )
    staged = payload_path.read_bytes()
    if rebuilt.encode() != staged:
        differ = payload_differences(json.loads(rebuilt), json.loads(staged))
        raise SystemExit(
            f"Staged {payload_path.name} is not what export builds from the "
            f"bound bundle; it differs at {differ or ['its serialization']}; "
            "export again"
        )


def base_prediction_rows():
    """The base release's predictions, read from git. The freezer rewrites the working
    tree's copy from the stage, so after a freeze that stopped partway the staged rows
    would be compared with themselves."""
    import io

    path = SNAPSHOT / "runs" / RUN / "predictions.csv.gz"
    return read_csv(
        io.BytesIO(driver.base_commit_blob(path)), compression="gzip", low_memory=False
    )


def base_serving_config() -> dict:
    """The base release's serving configuration, read from git."""
    return json.loads(driver.base_commit_blob(SNAPSHOT / "model_serving_config.json"))


def incumbent_evidence(
    freezer, previous: dict, rows, scenarios: Path
) -> dict[str, str]:
    """Check the routed incumbent's run before freeze_snapshot writes anything.

    The shared freezer requires the source state and predictions of every routed
    model, even when merge_serving keeps its published evidence. They are read at the
    pins committed when that model was released, and compared with this stage.
    """
    model = "ergo-1.0"
    pin = json.loads(driver.base_commit_blob(Path("docs/ergo/input_pins.json")))[
        "inputs"
    ]["ergo"]
    # The run is saved in this checkout or in the main clone beside it. The stage
    # makes results/local here, so freezer._MAIN_CLONE may name this checkout.
    directory = ROOT / "results/local" / pin["run"]
    if not directory.is_dir():
        directory = (ROOT / "../../policybench/results/local").resolve() / pin["run"]
    for name in driver.PINNED_INPUTS:
        path = directory / name
        driver.require(
            path.is_file() and digest(path) == pin["sha256"][name],
            f"{model} requires the original pinned {path}",
        )
    path = directory / "run_state.json"
    state = read_json(path)
    evidence = previous["models"][model]["evidence"]
    driver.require(
        state.get("model") == model
        and state.get("treatment_fingerprint") == evidence["treatment_fingerprint"],
        f"{model} treatment differs from the base",
    )
    validate_treatment(freezer, state, path, scenarios)
    check = freezer._run_state_prediction_evidence(path, rows, model)
    driver.require(
        check["kind"] == "run_state", f"{model} predictions differ from the stage"
    )
    return {model: str(path)}


def annotation_differences(
    rebuilt_text: str, staged: Path, key: list[str], limit: int = 4
) -> list[str]:
    """The first ``limit`` places where a staged annotation CSV is not the
    rebuilt one: a column set or order, a row only one side has, or a cell
    (named by its case, model and column). Empty when the two parse to the
    same cells, so only the row order or the serialization differs."""
    import io

    import pandas as pd

    def read(source) -> pd.DataFrame:
        return pd.read_csv(source, dtype=str, keep_default_na=False)

    try:
        rebuilt, published = read(io.StringIO(rebuilt_text)), read(staged)
    except ValueError:
        return ["its serialization"]
    if list(rebuilt.columns) != list(published.columns):
        return [
            f"its columns {list(published.columns)} differ from {list(rebuilt.columns)}"
        ]

    def by_key(frame: pd.DataFrame) -> dict[tuple, dict]:
        return {tuple(row[k] for k in key): row for row in frame.to_dict("records")}

    found = []
    if published.duplicated(key).any():
        found.append(f"duplicate {key} rows")
    built, staged_rows = by_key(rebuilt), by_key(published)
    for item in sorted(set(built) | set(staged_rows)):
        name = "__".join(item)
        if item not in staged_rows or item not in built:
            side = "rebuilt" if item in built else "staged"
            found.append(f"{name} (only {side})")
            continue
        found += [
            f"{name} {column}"
            for column in rebuilt.columns
            if built[item][column] != staged_rows[item][column]
        ]
    return found[:limit]


def verify_annotation_amendments(
    annotations: Path, amendments: list[dict], audit: Path, unkept: frozenset[str]
) -> None:
    """The staged row annotations and case notes are what triage builds, in every
    column, from the verdicts, the base release's published wording, the staged
    adjudications and the listed amendments.

    This builds both frames as triage does (driver.annotation_frames) and requires the
    staged files to be those bytes, so a failure class, flag or count edited after
    triage is refused as surely as unlisted wording. The rebuilt frames must then pass
    triage's check on the cases outside ``unkept`` (driver.verify_kept_annotations):
    those this release neither judges nor settles.
    """
    from policybench.adjudications import load_adjudications
    from policybench.audit import collect_audit

    decisions = load_adjudications(annotations / ADJUDICATIONS)
    rows, cases = driver.annotation_frames(
        collect_audit(annotations.parent / "us", audit),
        unkept,
        decisions,
        amendments,
    )
    for name, rebuilt, key in (
        ("us_case_notes.csv", cases, driver.KEY),
        ("us_audit_row_annotations.csv", rows, [*driver.KEY, "model"]),
    ):
        text = driver.annotation_csv_text(rebuilt)
        if text.encode() != (annotations / name).read_bytes():
            differ = annotation_differences(text, annotations / name, ["country", *key])
            raise SystemExit(
                f"Staged {name} is not what triage builds from the verdicts, "
                f"{driver.BASE_RELEASE}'s published wording, the staged adjudications "
                "and the listed wording amendments; it "
                f"differs at {differ or ['its row order or serialization']}; run "
                "triage and export again"
            )
    driver.verify_kept_annotations(rows, cases, unkept, decisions)


def amendments_text(record: dict) -> str:
    """The wording amendments record as the committed file spells it."""
    return json.dumps(record, indent=1, ensure_ascii=False)


def committed_amendments(stage: Path) -> bytes:
    """The wording amendments record this freeze commits: the base release's, with the
    stage's list after it. The note says which items are this release's, and a note the
    stage's list carries follows. With no stage list the record is unchanged."""
    base = driver.base_commit_blob(ANNOTATIONS / COMMITTED_AMENDMENTS)
    source = stage / driver.AMENDMENTS
    listed = json.loads(source.read_text()) if source.exists() else {}
    added = listed.get("amendments") or []
    if not added:
        return base
    record = json.loads(base)
    if amendments_text(record).encode() != base or list(record) != [
        "note",
        "amendments",
    ]:
        raise SystemExit(
            f"{driver.BASE_RELEASE}'s {COMMITTED_AMENDMENTS} is not in its committed "
            "form; cannot append this release's wording amendments"
        )
    earlier = len(record["amendments"])
    note = (
        f"{record['note']} The last {len(added)} (after the first {earlier}) "
        f"are release {driver.RELEASE_TAG}'s wording amendments "
        "(finish_claude56.py load_amendments)."
    )
    if isinstance(listed.get("note"), str) and listed["note"].strip():
        note += " " + listed["note"].strip()
    merged = {"note": note, "amendments": record["amendments"] + added}
    return amendments_text(merged).encode()


def verify_no_marks(stage: Path, annotations: Path) -> None:
    """No hand-written text the freeze publishes still holds stand-in or placeholder
    text: the wording amendments, the decisions and the record behind the restated
    ones, the facts and sources of the accepted answers, and the explanations, with the
    narratives corrected by hand."""
    for path in (
        stage / driver.AMENDMENTS,
        stage / driver.RESTATED,
        annotations / ADJUDICATIONS,
        annotations.parent / "us" / READINGS,
        ROOT / driver.HAND_NARRATIVES_PATH,
    ):
        if path.exists():
            refuse_marks(read_json(path), path.name, driver.FACTS)
    lines = (annotations / EXPLANATIONS).read_text().splitlines()
    refuse_marks(lines, EXPLANATIONS, driver.FACTS)


def freeze_amendments(stage: Path, destination: Path) -> None:
    """Commit the wording amendments record beside the adjudication record.

    freeze_snapshot rebuilds the annotations directory from the stage and so
    removes the committed record; this writes it back (committed_amendments).
    """
    (destination / COMMITTED_AMENDMENTS).write_bytes(committed_amendments(stage))


def evidence_runs() -> dict[str, str]:
    """The supervised run each new model's frozen serving evidence names.

    Its runs root and slug, read from the input pins as committed at HEAD
    (``run`` there is ``<runs root>/<slug>/run``): the same record the staged
    run files are checked against.
    """
    record = json.loads(driver.head_blob(driver.INPUT_PINS_PATH))
    runs = {}
    for slug in NEW_MODELS:
        named = (record.get("inputs") or {}).get(slug, {}).get("run")
        run = PurePosixPath(named or "")
        if len(run.parts) != 3 or run.parts[1:] != (slug, "run"):
            raise SystemExit(
                f"{driver.INPUT_PINS_PATH} does not name the supervised run of "
                f"{slug} as <runs root>/{slug}/run: {named!r}"
            )
        runs[slug] = run.parent.as_posix()
    return runs


def serving_problems(
    serving: dict, previous: dict, incumbents: set[str], runs: dict[str, str]
) -> list[str]:
    """Where a serving configuration is not the release's.

    Its models are the incumbents and the new ones. Every incumbent's row is the base
    release's (``previous``), every field. Each new model's evidence is its run state
    and names its supervised run. The evidence summary is the tally of the rows'
    evidence kinds.
    """
    models = serving.get("models")
    if not isinstance(models, dict):
        return ["no models"]
    problems = []
    expected = set(incumbents) | set(NEW_MODELS.values())
    if set(models) != expected:
        problems.append(f"roster differs on {sorted(set(models) ^ expected)[:8]}")
    problems += [
        f"{model} is not {driver.BASE_RELEASE}'s row"
        for model in sorted(set(incumbents) & set(models))
        if json.dumps(models[model], sort_keys=True)
        != json.dumps(previous["models"][model], sort_keys=True)
    ]
    for slug, model in NEW_MODELS.items():
        evidence = (models.get(model) or {}).get("evidence") or {}
        if evidence.get("kind") != "run_state":
            problems.append(f"{model} has no run-state evidence")
        elif evidence.get("run") != runs[slug]:
            problems.append(
                f"{model}'s evidence names run {evidence.get('run')!r}; "
                f"expected {runs[slug]!r}"
            )
    counts = {"run_state": 0, "registry": 0}
    for treatment in models.values():
        kind = (treatment.get("evidence") or {}).get("kind")
        counts[kind] = counts.get(kind, 0) + 1
    if serving.get("evidence_summary") != counts:
        problems.append(
            f"evidence_summary {serving.get('evidence_summary')!r} is not the "
            f"rows' tally {counts!r}"
        )
    return problems


def merge_serving(
    serving: dict, previous: dict, incumbents: set[str], runs: dict[str, str]
) -> dict:
    """The release's serving configuration, from the freezer's (``serving``).

    Every incumbent keeps the base release's row, field for field, instead of losing
    evidence this checkout doesn't hold. Each new model keeps the freezer's row, whose
    evidence must be its run state and is made to name its supervised run. The evidence
    summary is counted again.
    """
    merged = copy.deepcopy(serving)
    models = merged["models"]
    for model in incumbents:
        models[model] = copy.deepcopy(previous["models"][model])
    for slug, model in NEW_MODELS.items():
        evidence = models[model]["evidence"]
        if evidence["kind"] != "run_state":
            raise SystemExit(f"Missing frozen run-state evidence for {model}")
        evidence["run"] = runs[slug]
    counts = {"run_state": 0, "registry": 0}
    for treatment in models.values():
        counts[treatment["evidence"]["kind"]] += 1
    merged["evidence_summary"] = counts
    problems = serving_problems(merged, previous, incumbents, runs)
    if problems:
        raise SystemExit(f"Frozen serving configuration: {problems[:8]}")
    return merged


def release_pointer(tag: str, payload_path: Path, payload_hash: str) -> dict:
    """The dashboard pointer the freeze commits: the staged payload as the
    release asset dashboard-data.json under ``tag``."""
    return {
        "version": 1,
        "repo": "PolicyEngine/policybench",
        "tag": tag,
        "asset": "dashboard-data.json",
        "url": (
            "https://github.com/PolicyEngine/policybench/releases/download/"
            f"{tag}/dashboard-data.json"
        ),
        "sha256": payload_hash,
        "bytes": payload_path.stat().st_size,
    }


def verify_exclusion_engines(exclusions: list[dict]) -> None:
    """Each excluded output keeps a value of the engine it was decided on.

    The base release's records keep theirs, less the ones this release scores again. A
    new drop's value is the new engine's, or the last one's where the sidecar says the
    new engine moves it.
    """
    returned = driver.returned_exclusions()
    moved = {
        driver.spec_key(item)
        for item in driver.BUILT_REVISION.get("excluded_outputs_rechecked", [])
    }
    counts = Counter(record["engine_version"] for record in exclusions)
    expected = Counter(
        record["engine_version"]
        for record in driver.base_exclusion_record()["exclusions"]
        if driver.spec_key(record) not in returned
    )
    expected += Counter(
        driver.BASE_ENGINE if driver.spec_key(r) in moved else driver.RELEASE_ENGINE
        for r in driver.ruled_exclusions()
    )
    if counts != expected:
        raise SystemExit(
            "The excluded outputs do not keep the values they were decided on: the "
            f"release's come from {dict(expected)}, and the record's from "
            f"{dict(counts)}"
        )


def release_versions(
    versions: dict, exclusions: list[dict], readings: list[dict], snapshot_date: str
) -> dict:
    """The version list with the live version describing this release.

    The live version is the default one, and its artifact is the live pointer. Its
    description counts the questions that accept several answers, the disputed answers
    left out and the board's models (version_description), and its snapshot label
    carries the snapshot's day. Nothing else changes, and applying this to its own
    result changes nothing.

    The working tree's description must be the one this release starts from
    (versions_before) or the one this function writes, so a word added, dropped or
    changed anywhere else stops the freeze.
    """
    out = copy.deepcopy(versions)
    live = [item for item in out["versions"] if item["id"] == out["default"]]
    if len(live) != 1 or live[0].get("artifact") != {"pointer": "live"}:
        raise SystemExit("The default version is not the one live-pointer version")
    base = versions_before()
    original = [item for item in base["versions"] if item["id"] == base["default"]]
    if len(original) != 1 or original[0]["id"] != live[0]["id"]:
        raise SystemExit(f"The live version is not version {NEW_VERSION}")
    several = sum(len(entry["outputs"]) for entry in readings)
    description = version_description(several, len(exclusions), BOARD_MODELS)
    if live[0].get("description") not in (original[0]["description"], description):
        raise SystemExit(
            f"The live version's description is neither the one version {NEW_VERSION} "
            f"starts from nor this release's; put {original[0]['description']!r} back "
            f"in {VERSIONS} and export again"
        )
    live[0].update(description=description, snapshotLabel=f"Snapshot {snapshot_date}")
    return out


def manifest_problems(before: dict, after: dict) -> list[tuple]:
    """The manifest leaves that differ outside what the release may change: every one
    not under a MANIFEST_CHANGES path, and the households' files wherever they are."""
    return [
        path
        for path in leaf_paths(before, after)
        if path in MANIFEST_PINNED
        or not any(path[: len(prefix)] == prefix for prefix in MANIFEST_CHANGES)
    ]


def upgraded_reference_refresh(stage: Path) -> dict:
    """The reference_output_refresh fields the manifest must state, read from the
    stage's copy of the build's sidecar."""
    meta = read_json(stage / driver.BUILD_COPY / driver.META_NAME)
    regenerated = meta.get("regenerated_at_utc")
    try:
        if not isinstance(regenerated, str) or not re.match(
            r"\d{4}-\d{2}-\d{2}T", regenerated
        ):
            raise ValueError
        timestamp = datetime.datetime.fromisoformat(regenerated)
        if timestamp.utcoffset() != datetime.timedelta(0):
            raise ValueError
    except ValueError:
        raise SystemExit(
            "The installed engine upgrade's regenerated_at_utc must be a "
            "nonempty ISO timestamp in UTC"
        ) from None
    bundle = meta["policyengine_bundles"]["us"]
    fields = {
        "policyengine_version": "policyengine_version",
        "policyengine_us_version": "model_version",
        "policyengine_us_data_build_id": "certified_data_build_id",
        "policyengine_us_dataset": "default_dataset",
        "policyengine_us_dataset_uri": "default_dataset_uri",
        "policyengine_us_data_artifact_sha256": "certified_data_artifact_sha256",
    }
    invalid = [
        field
        for field in fields.values()
        if not isinstance(bundle.get(field), str) or not bundle[field].strip()
    ]
    if invalid:
        raise SystemExit(
            "The installed engine upgrade's reference bundle metadata is "
            f"incomplete or malformed: {invalid}"
        )
    return {
        "date": regenerated[:10],
        "regenerated_at_utc": regenerated,
        "reference_csv_sha256": driver.RELEASE_REFERENCE_SHA256[driver.CSV_NAME],
        **{name: bundle[field] for name, field in fields.items()},
    }


def verify_committed_references(snapshot: Path) -> None:
    """The committed references are at this release's pins: the frozen run's reference
    files, its accepted answers included, and the snapshot's us_reference_outputs.csv.
    """
    driver.verify_reference_pins(snapshot / "runs" / RUN, "frozen reference")
    path = snapshot / "us_reference_outputs.csv"
    csv_pin = driver.RELEASE_REFERENCE_SHA256[driver.CSV_NAME]
    if not path.is_file() or digest(path) != csv_pin:
        raise SystemExit(
            "Frozen us_reference_outputs.csv does not match "
            f"{driver.RELEASE_ENGINE}'s pin"
        )


def verify_exclusion_summary(block: dict, exclusions: list[dict]) -> None:
    """Count the manifest's description of the exclusion record again, for every
    reason, from the record itself."""
    counted = {
        reason: Counter(
            exclusion_basis(item)
            for item in exclusions
            if item["reason_code"] == reason
        )
        for reason in REASON_FIELDS
    }
    by_reason = {reason: sum(counts.values()) for reason, counts in counted.items()}
    expected = {
        "file": EXCLUSIONS if exclusions else None,
        "outputs": len(exclusions),
        "scored_outputs_per_model": driver.BASE_OUTPUTS - len(exclusions),
        "by_reason": by_reason,
        **{REASON_FIELDS[reason]: dict(counts) for reason, counts in counted.items()},
        "note": exclusion_summary_note(exclusions),
    }
    wrong = sorted(name for name, value in expected.items() if block.get(name) != value)
    if (
        wrong
        or len(exclusions) != driver.RELEASE_EXCLUSIONS
        or sum(by_reason.values()) != len(exclusions)
    ):
        raise SystemExit(
            "The frozen exclusion summary disagrees with the release's record: "
            f"{wrong or len(exclusions)}"
        )


def verify_readings_summary(manifest: dict, readings: list[dict]) -> None:
    """The manifest names the record of accepted answers and counts it."""
    if not readings:
        raise SystemExit(f"{READINGS} lists no household with several answers")
    expected = {
        "file": READINGS,
        "households": len(readings),
        "outputs": sum(len(entry["outputs"]) for entry in readings),
    }
    block = manifest.get("reference_readings", {})
    if {name: block[name] for name in block if name != "note"} != expected:
        raise SystemExit(
            "The frozen manifest's reference_readings disagrees with the release's "
            f"record: {block}, not {expected}"
        )


def verify_frozen(
    *,
    stage: Path,
    snapshot: Path,
    annotations: Path,
    exclusions_sha256: str,
    exclusions: list[dict],
    readings: list[dict],
    judged: int,
    pointer: dict,
    window: str,
    snapshot_date: str,
    previous_serving: dict,
    incumbents: set[str],
    runs: dict[str, str],
) -> None:
    """What the freezer wrote is the release, checked file by file."""
    staged_annotations = stage / "publish" / RUN / "annotations"
    verify_committed_references(snapshot)
    copied = (ADJUDICATIONS, *ANNOTATION_CSVS, EXPLANATIONS)
    frozen = sorted(path.name for path in annotations.iterdir() if path.is_file())
    if frozen != sorted((*copied, COMMITTED_AMENDMENTS)):
        raise SystemExit(f"Frozen annotation files are not the release's: {frozen}")
    for name in copied:
        if (annotations / name).read_bytes() != (
            staged_annotations / name
        ).read_bytes():
            raise SystemExit(f"The frozen {name} is not the staged one")
    driver.verify_record_form(
        (annotations / ADJUDICATIONS).read_text(),
        driver.base_adjudication_record(),
        driver.decision_wave(driver.triage_items()),
    )
    if (annotations / COMMITTED_AMENDMENTS).read_bytes() != committed_amendments(stage):
        raise SystemExit(
            f"The frozen {COMMITTED_AMENDMENTS} is not {driver.BASE_RELEASE}'s "
            "record with the stage's list appended"
        )
    serving = serving_problems(
        read_json(snapshot / "model_serving_config.json"),
        previous_serving,
        incumbents,
        runs,
    )
    if serving:
        raise SystemExit(f"Frozen serving configuration: {serving[:8]}")
    manifest = read_json(snapshot / "manifest.json")
    base = json.loads(driver.base_commit_blob(SNAPSHOT / "manifest.json"))
    outside = manifest_problems(base, manifest)
    if outside:
        named = [".".join(map(str, path)) for path in outside[:8]]
        raise SystemExit(f"The frozen manifest changes outside the release: {named}")
    artifact = {key: pointer[key] for key in ("tag", "asset", "url", "sha256", "bytes")}
    live = manifest["live_dashboard_artifact"]
    verify_exclusion_summary(manifest["reference_exclusions"], exclusions)
    verify_readings_summary(manifest, readings)
    audit = manifest["audit_annotation_artifacts"]
    decided = audit["developer_adjudications"]
    record = read_json(annotations / ADJUDICATIONS)
    stated = {
        "snapshot_date": (manifest["snapshot_date"], snapshot_date),
        "scope.models": (manifest["scope"]["models"], BOARD_MODELS),
        "model_response_date": (manifest["model_response_date"], window),
        "judge_provenance.cases_judged": (
            audit["judge_provenance"]["cases_judged"],
            judged,
        ),
        "developer_adjudications.cases": (
            decided["cases"],
            len(record["adjudications"]),
        ),
        "developer_adjudications.excluded_without_verdict": (
            decided.get("excluded_without_verdict", 0),
            len(record.get("exclusion_decisions", [])),
        ),
        "developer_adjudications.by_reference_verdict": (
            decided["by_reference_verdict"],
            dict(
                Counter(
                    entry["reference_verdict"]
                    for entry in record["adjudications"]
                    if entry.get("reference_verdict")
                )
            ),
        ),
        "published_dashboard_artifact": (
            manifest["published_dashboard_artifact"],
            artifact,
        ),
        "live_dashboard_artifact": ({key: live.get(key) for key in artifact}, artifact),
        f"source_run_artifacts {EXCLUSIONS}": (
            manifest["source_run_artifacts"][RUN]["files"].get(EXCLUSIONS),
            exclusions_sha256,
        ),
    }
    stated.update(
        {
            f"source_run_artifacts {name}": (
                manifest["source_run_artifacts"][RUN]["files"].get(name),
                pin,
            )
            for name, pin in driver.RELEASE_REFERENCE_SHA256.items()
        }
    )
    stated["committed_snapshot_artifacts.us_reference_outputs.csv"] = (
        manifest["committed_snapshot_artifacts"].get("us_reference_outputs.csv"),
        driver.RELEASE_REFERENCE_SHA256[driver.CSV_NAME],
    )
    stated[f"audit_annotation_artifacts.files.{EXPLANATIONS}"] = (
        audit["files"].get(EXPLANATIONS),
        driver.UPGRADED_EXPLANATIONS_SHA256,
    )
    refresh = {**upgraded_reference_refresh(stage), "snapshot_date": snapshot_date}
    stated.update(
        {
            f"reference_output_refresh.{name}": (
                manifest["reference_output_refresh"].get(name),
                value,
            )
            for name, value in refresh.items()
        }
    )
    wrong = {name: got for name, (got, want) in stated.items() if got != want}
    if wrong:
        raise SystemExit(f"The frozen manifest does not state the release: {wrong}")


def configure_freezer(
    freezer,
    *,
    snapshot_date: str,
    source_run: Path,
    payload_path: Path,
    pointer: dict,
    evidence_paths: dict[str, str],
    cases_dir: Path,
    judged_case_ids: tuple[str, ...],
    previous_serving: dict,
    incumbents: set[str],
    runs: dict[str, str],
) -> None:
    """Point freeze_snapshot at the stage and this release.

    Read-only input paths are all in this checkout. They override defaults
    that captured the old audit directory when freeze_snapshot was imported.
    """
    freezer.SNAPSHOT_DATE = snapshot_date
    freezer.SOURCE_RUN = source_run
    freezer.SOURCE_US = source_run / "us"
    freezer.SOURCE_ANNOTATIONS = source_run / "annotations"
    freezer.REFERENCE_META_SOURCE = source_run / "us/reference_outputs.csv.meta.json"
    freezer.REFERENCE_PINS = dict(driver.RELEASE_REFERENCE_SHA256)
    freezer.PUBLISHED_DASHBOARD_SOURCE = payload_path
    freezer.PUBLISHED_DASHBOARD_ARTIFACT = {
        key: pointer[key] for key in ("tag", "asset", "url", "sha256", "bytes")
    }
    freezer.RUN_STATE_EVIDENCE = evidence_paths
    freezer.AUDIT_CASES_DIR = cases_dir
    freezer.audit_judge_provenance = functools.partial(
        freezer.audit_judge_provenance, cases_dir=cases_dir, case_ids=judged_case_ids
    )
    freezer.developer_adjudications_block = functools.partial(
        freezer.developer_adjudications_block, cases_dir=cases_dir
    )
    original_freeze_serving = freezer.freeze_serving_configuration

    def freeze_serving(destination: Path) -> None:
        original_freeze_serving(destination)
        serving = merge_serving(
            read_json(destination), previous_serving, incumbents, runs
        )
        serving["registry_commit"] = freezer._serving_registry_commit(serving)
        write_json(destination, serving)

    freezer.freeze_serving_configuration = freeze_serving


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stage-dir", type=Path, required=True)
    parser.add_argument("--tag", default=driver.RELEASE_TAG)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true")
    modes.add_argument("--finalize", action="store_true")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"dashboard-data-\d{8}[a-z]?", args.tag):
        parser.error("--tag must be dashboard-data-YYYYMMDD[a-z]")
    stage = args.stage_dir.resolve()
    if not stage.is_relative_to(ROOT):
        parser.error("--stage-dir must be inside this checkout")
    if not args.dry_run:
        refuse_rehearsal(driver.FACTS, "finalize" if args.finalize else "the freeze")
        if not args.finalize:
            require_clean_checkout()
    driver.require_release_pins()
    import freeze_snapshot as freezer

    driver.object_pandas()
    from policybench.dashboard_schema import validate_dashboard_payload

    verify_freezer_destinations(freezer)
    payload_path = stage / f"data-board{BOARD_MODELS}.json"
    driver.require_combined_predictions(stage / "publish" / RUN)
    receipt = verify_receipt(stage, payload_path, args.tag)
    if args.finalize:
        release_spec(args.tag)
        finalize(stage, receipt, freezer, driver.FACTS.snapshot_date)
        return
    verify_repository_inputs(receipt)
    release_spec(args.tag)
    verify_upgrade(stage)
    snapshot_date = driver.FACTS.snapshot_date
    # The base release's exclusions, less the returned ones, and the approved drops.
    exclusions = driver.release_exclusion_record()
    exclusions_text = driver.exclusions_text(exclusions)
    exclusions_sha256 = verify_release_exclusions(stage, receipt, exclusions_text)
    # The new models' run files are the committed pins' and its bundle rows
    # are its run file's, every column: its cost, tokens and latency included.
    driver.verify_new_model_inputs(stage)
    # No staged row was answered from a response cache.
    driver.verify_no_cache_replays(stage)
    runs = evidence_runs()
    payload_hash = digest(payload_path)
    payload = read_json(payload_path)
    recombined = json.dumps({"countries": {"us": payload["countries"]["us"]}})
    if recombined.encode() != payload_path.read_bytes():
        raise SystemExit("Payload does not recombine to the freeze format")
    errors = validate_dashboard_payload(payload, require_failure_annotations=True)
    if errors:
        raise SystemExit(f"Strict dashboard gate failed: {errors[:5]}")
    stats = payload["countries"]["us"]["modelStats"]
    model_names = {row["model"] for row in stats}
    if len(stats) != BOARD_MODELS or any(
        row["condition"] != "no_tools" for row in stats
    ):
        raise SystemExit(
            f"Release must contain exactly {BOARD_MODELS} no-tools model rows"
        )

    snapshot = ROOT / SNAPSHOT
    frozen_run = snapshot / "runs" / RUN
    # The incumbents' frozen serving evidence is the base release's, from git.
    previous_serving = base_serving_config()
    incumbents = set(previous_serving["models"]) - set(NEW_MODELS.values())
    if len(incumbents) != driver.BASE_MODELS or model_names != incumbents | set(
        NEW_MODELS.values()
    ):
        raise SystemExit(
            f"Frozen incumbent roster and staged {BOARD_MODELS}-model roster disagree"
        )
    verify_scored_outputs(payload["countries"]["us"], exclusions["exclusions"])
    source_run = stage / "publish" / RUN
    source_us = source_run / "us"
    readings = verify_accepted_answers(payload["countries"]["us"], source_us)
    staged_annotations = source_run / "annotations"
    verify_references(
        source_us,
        frozen_run,
        read_json(snapshot / "manifest.json"),
        exclusions_sha256,
    )
    verify_explanations(staged_annotations, stage=stage)
    verify_no_marks(stage, staged_annotations)
    verify_held_references(source_us)
    # The freezer reads the references' engine setup and provenance from the
    # staged sidecar. Check both before the freeze writes any destination, the
    # pointer included; reference_engine_setup restores the freezer's input
    # path, so a dry run leaves its configuration alone.
    setup = reference_engine_setup(freezer, source_us)
    if setup["convention_count"] not in freezer.NUMBER_WORDS:
        raise SystemExit(
            "The staged references name an unsupported publication convention "
            f"count: {setup['convention_count']}"
        )
    upgraded_reference_refresh(stage)
    freezer.reference_policyengine_bundles(
        source_us / driver.CSV_NAME,
        "us",
        require_digest=True,
        manifest_reference_sha256=driver.RELEASE_REFERENCE_SHA256[driver.CSV_NAME],
    )
    del payload, stats, recombined
    # Export's own build (build_payload), on a scratch copy of the bundle.
    base = driver.base_payload_from_commit()
    rebuild_payload(stage, receipt, payload_path, base)
    del base
    verify_verdicts(stage)
    # Only these manifest cases have passed both the receipt binding and the
    # verdict gate. A directory discovered later cannot enter the tally.
    judged_case_ids = driver.verify_verdict_inventory(stage / "audit")
    rejudged = driver.rejudged_cases(stage)
    verify_judge_provenance(stage, receipt, rejudged)
    amendments = driver.load_amendments(stage, rejudged)
    cases_dir = stage / "audit" / "cases"
    added = verify_adjudication_record(
        staged_annotations / ADJUDICATIONS,
        source_us,
        rejudged,
        amendments,
        cases_dir,
    )
    if added:
        raise SystemExit(
            f"Staged adjudications add {added} decisions the spec does not list"
        )
    verify_annotation_amendments(
        staged_annotations, amendments, stage / "audit", driver.unkept_cases(stage)
    )
    previous_rows = base_prediction_rows()
    staged_rows = read_csv(source_us / "predictions.csv", low_memory=False)
    for model in sorted(incumbents):
        if freezer._model_prediction_rows_sha256(previous_rows, model) != (
            freezer._model_prediction_rows_sha256(staged_rows, model)
        ):
            raise SystemExit(f"Incumbent prediction evidence changed: {model}")
    del previous_rows

    evidence_paths = incumbent_evidence(
        freezer, previous_serving, staged_rows, source_us / "scenarios.csv"
    )
    for slug, model in NEW_MODELS.items():
        state_path = stage / "inputs" / slug / "run_state.json"
        state = read_json(state_path)
        if (
            state.get("model") != model
            or state.get("completed") != 100
            or state.get("total") != 100
            or state.get("stopped_reason") is not None
            or not isinstance(state.get("treatment_fingerprint"), dict)
        ):
            raise SystemExit(
                f"Missing completed run or treatment evidence: {state_path}"
            )
        verify_fingerprint_fields(freezer, state, state_path)
        validate_treatment(freezer, state, state_path, source_us / "scenarios.csv")
        evidence = freezer._run_state_prediction_evidence(
            state_path, staged_rows, model
        )
        if evidence["kind"] != "run_state":
            raise SystemExit(
                f"Run-state prediction evidence failed for {model}: {evidence}"
            )
        evidence_paths[model] = str(state_path)
    del staged_rows
    # The freezer dates the response window from these rows: from the run
    # label's start to the last answer. Refuse here,
    # before the pointer is written, rather than partway through the freeze.
    window = freezer.model_response_window(
        source_us / "predictions.csv",
        freezer.MODEL_RESPONSE_START,
        freezer.MODEL_RESPONSE_DATE,
    )
    verify_snapshot_day(snapshot_date, window, driver.utc_today())

    adjudications = freezer.load_adjudications(staged_annotations / ADJUDICATIONS)
    from policybench.adjudications import verify_adjudications_applied

    verify_adjudications_applied(
        read_csv(staged_annotations / "us_audit_row_annotations.csv"),
        read_csv(staged_annotations / "us_case_notes.csv"),
        adjudications,
    )
    freezer.verify_adjudications_keep_judge_verdicts(adjudications, cases_dir)
    pointer = release_pointer(args.tag, payload_path, payload_hash)
    versions_path = ROOT / VERSIONS
    verify_exclusion_engines(exclusions["exclusions"])
    versions = release_versions(
        read_json(versions_path), exclusions["exclusions"], readings, snapshot_date
    )
    # The dating step reads the frozen record after the freeze. Run its checks now.
    preview = dating_preview(stage, read_json(staged_annotations / ADJUDICATIONS))
    if args.dry_run:
        by_reason = Counter(r["reason_code"] for r in driver.ruled_exclusions())
        print(
            f"Validated local release inputs: {args.tag}, {BOARD_MODELS} models, "
            f"{payload_hash}; references upgraded to {driver.RELEASE_ENGINE}; "
            f"excluded outputs: {driver.RELEASE_EXCLUSIONS} "
            f"({driver.RETURNED_EXCLUSIONS} returned to scoring, "
            f"{driver.NEW_EXCLUSIONS} new: {dict(by_reason)}); "
            f"corrected references: {len(driver.corrected_references())}; "
            "outputs that accept several answers: "
            f"{sum(len(entry['outputs']) for entry in readings)}, in households: "
            f"{len(readings)}, "
            f"{driver.engines_said(driver.accepted_answers_engines())}; "
            f"{added} adjudications added beyond the spec's; {len(amendments)} wording "
            f"amendments; model responses {window}; snapshot {snapshot_date}; "
            "nothing written"
        )
        print(preview)
        if changed := uncommitted_files():
            print(
                f"The freeze itself would stop here: {len(changed)} files are not "
                f"committed: {changed[:8]}"
            )
        return

    configure_freezer(
        freezer,
        snapshot_date=snapshot_date,
        source_run=source_run,
        payload_path=payload_path,
        pointer=pointer,
        evidence_paths=evidence_paths,
        cases_dir=cases_dir,
        judged_case_ids=judged_case_ids,
        previous_serving=previous_serving,
        incumbents=incumbents,
        runs=runs,
    )
    # The checks above take minutes, so look again just before the first write.
    require_clean_checkout()
    with restorable_writes():
        write_json(ROOT / POINTER, pointer)
        write_json(versions_path, versions)
        freezer.ANNOTATIONS_DEST.mkdir(parents=True, exist_ok=True)
        driver.clone_or_copy(
            staged_annotations / ADJUDICATIONS,
            freezer.ANNOTATIONS_DEST / ADJUDICATIONS,
        )
        freezer.main()
        freeze_amendments(stage, freezer.ANNOTATIONS_DEST)
        # The freezer copies the staged references, exclusions and annotations
        # byte for byte and builds the manifest and the serving rows; confirm it.
        verify_frozen(
            stage=stage,
            snapshot=snapshot,
            annotations=freezer.ANNOTATIONS_DEST,
            exclusions_sha256=exclusions_sha256,
            exclusions=exclusions["exclusions"],
            readings=readings,
            judged=len(judged_case_ids),
            pointer=pointer,
            window=window,
            snapshot_date=snapshot_date,
            previous_serving=previous_serving,
            incumbents=incumbents,
            runs=runs,
        )
        cache = ROOT / "app/.cache" / f"dashboard-data-{payload_hash[:16]}.json"
        cache.parent.mkdir(parents=True, exist_ok=True)
        driver.clone_or_copy(payload_path, cache)
        asset = stage / "predictions.csv.gz"
        freezer.gzip_deterministic(
            source_us / "predictions.csv", asset, stored_name="predictions.csv"
        )
        if asset.read_bytes() != (frozen_run / "predictions.csv.gz").read_bytes():
            raise SystemExit("The predictions asset is not the frozen predictions")
        receipt["predictions_asset_sha256"] = digest(asset)
        receipt["repository_postfreeze"] = {
            str(name): digest(ROOT / name)
            for name in (SNAPSHOT / "manifest.json", VERSIONS)
        }
        receipt["postfreeze_manifest_core"] = manifest_core_digest(
            read_json(snapshot / "manifest.json")
        )
        pending_receipt = stage / "release-ready.json.freezing"
        write_json(pending_receipt, receipt)
        os.replace(pending_receipt, stage / "release-ready.json")
    print(f"Built {args.tag} locally; payload and predictions remain in {stage}")
    print(f"To undo the freeze before it is committed:\n{RESTORE}")
    print(
        "Next: commit the freeze, date the verdicts, run the publication check, commit "
        "both records, render the paper, pin it, then --finalize "
        "(docs/claude56/design.md)."
    )


if __name__ == "__main__":
    main()
