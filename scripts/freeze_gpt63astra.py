"""Build the GPT-6.3 Astra release from a strictly gated stage.

Adapted from freeze_ergo.py. It configures the existing freezer in process
and never calls a release upload. Run only after finish_gpt63astra.py --step export
has written release-ready.json. The optional --dry-run validates inputs without
changing repository files. Both rebuild the payload from the bound bundle, as
export builds it, and refuse a staged payload that differs. After the
publication check, render and re-pin, --finalize validates their outputs and
atomically updates only the receipt.

The release adds GPT-6.3 Astra to release 20261206 and upgrades US scored
references from policyengine-us 2.173.0 to RELEASE_ENGINE
(reference_audit/2026-12-18-engine-upgrade/). The build preserves all 50
historical exclusions and incorporates the reviewed additions before pinning.
The engine pins, the publication record, the run gates and every staged
audit artifact pass their gates before any destination changes. Adjudications
must account for the ruled exclusions and triage decisions. The two corrected
cases have developer resolutions separate from judge-produced verdicts.
"""

from __future__ import annotations

import argparse
import copy
import csv
import datetime
import functools
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
os.environ["OPENBLAS_NUM_THREADS"] = "1"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import date_gpt63astra_judge_verdicts as dating  # noqa: E402
import finish_gpt63astra as driver  # noqa: E402

# The treatment check is release-independent; reuse it unchanged.
from freeze_adds0928 import validate_treatment  # noqa: E402

# Reuse the manifest comparison release_20261006.py defines.
from release_20261006 import leaf_paths  # noqa: E402

RUN = driver.RUN_NAME
NEW_MODELS = dict(driver.MODELS)
BOARD_MODELS = driver.BOARD_MODELS
ADJUDICATIONS = "us_adjudications.json"
# The published annotations the adjudications and amendments are applied to.
ANNOTATION_CSVS = ("us_audit_row_annotations.csv", "us_case_notes.csv")
# The reference narratives are the 2026-12-18 engine upgrade's rewritten bytes.
EXPLANATIONS = "us_case_reference_explanations.csv"
# The wording amendments record, as it is committed beside the adjudications.
COMMITTED_AMENDMENTS = f"us_{driver.AMENDMENTS}"
EXCLUSIONS = "reference_exclusions.json"
# The references that keep release 20261206's pins unchanged (scenarios and
# their sidecar; the three upgraded reference files follow RELEASE_REFERENCE_SHA256).
PINNED_REFERENCES = ("scenarios.csv", "scenarios.csv.meta.json")
SNAPSHOT = Path("paper/snapshot/20260501")
ANNOTATIONS = Path("annotations") / RUN
POINTER = Path("app/src/data.artifact.json")
VERSIONS = Path("app/src/data.versions.json")
# The engines release 20261206's exclusion records were decided on, in the
# order the live version's description counts them by name.
BASE_EXCLUSION_ENGINES = (
    "policyengine-us 1.755.4",
    "policyengine-us 2.15.17",
    "policyengine-us 2.38.6",
    "policyengine-us 2.60.0",
)
# The hub pins the engine for every new exclusion in the audited build.
RELEASE_EXCLUSION_ENGINES = (*BASE_EXCLUSION_ENGINES, driver.RELEASE_ENGINE)
EXCLUSION_ENGINES = frozenset(RELEASE_EXCLUSION_ENGINES)
# Manifest paths the freeze may change from release 20261206's; every other
# leaf must equal that release's manifest, read from git at BASE_COMMIT.
MANIFEST_CHANGES = (
    ("audit_annotation_artifacts", "files"),
    ("audit_annotation_artifacts", "developer_adjudications"),
    ("audit_annotation_artifacts", "judge_provenance"),
    ("audit_annotation_artifacts", "developer_resolutions"),
    # The note counts the audited prediction rows, which the addition extends.
    ("audit_annotation_artifacts", "note"),
    ("committed_snapshot_artifacts", "model_serving_config.json"),
    ("committed_snapshot_artifacts", "us_impact_summary_by_model.csv"),
    ("committed_snapshot_artifacts", "us_reference_outputs.csv"),
    ("description",),
    ("files",),
    ("live_dashboard_artifact",),
    ("model_response_date",),
    ("published_dashboard_artifact",),
    # Only these three fields can move. Verify their exact new values against
    # the pinned build, independently of freeze_snapshot's manifest generator.
    ("reference_exclusions", "outputs"),
    ("reference_exclusions", "scored_outputs_per_model"),
    ("reference_exclusions", "by_unlisted_input"),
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
# Pins under those paths that must stay release 20261206's all the same.
MANIFEST_PINNED = frozenset(
    {*(("source_run_artifacts", RUN, "files", name) for name in PINNED_REFERENCES)}
)


def read_json(path: Path) -> dict:
    """Read an object, with the filename retained in parse failures."""
    return json.loads(path.read_text())


def write_json(path: Path, value: dict) -> None:
    """Write reviewable deterministic JSON."""
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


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
    return [
        item["case_id"]
        for item in items
        if not item["parse_failure_only"]
        and item["case_id"] not in driver.RESOLVED_CASES
    ]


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
    """docs/gpt63astra/spec.json, with what the freeze reads from it checked.

    The snapshot date comes from the spec alone, and so does the day the
    ruled and triage decisions were written. A spec that
    lacks one of them, or still holds its "[LEAD: ...]" placeholder for one,
    stops the freeze here, before any gate reads it: each must be a real day
    spelled YYYY-MM-DD (driver.utc_day). The spec must also name the release
    this freeze builds and the base the driver pins.
    """
    spec = driver.load_spec()
    if driver.utc_day(spec.get("snapshot_date")) is None:
        raise SystemExit(
            f"{driver.SPEC_PATH} names no snapshot_date (YYYY-MM-DD): "
            f"{spec.get('snapshot_date')!r}"
        )
    ruled_written = driver.utc_day(spec.get("ruled_adjudications_written_on"))
    decided = driver.utc_day(spec.get("ruled_decided_on"))
    if (
        not ruled_written
        or not decided
        or not decided <= ruled_written <= spec["snapshot_date"]
    ):
        raise SystemExit(
            f"{driver.SPEC_PATH} needs ruled_adjudications_written_on between "
            "the ruling and the snapshot"
        )
    if dating.release_day_label(tag) != spec["snapshot_date"].replace("-", ""):
        raise SystemExit("The snapshot date and release tag disagree")
    triage_written = spec.get("triage_adjudications_written_on")
    if spec.get("triage_adjudications") and driver.utc_day(triage_written) is None:
        raise SystemExit(
            f"{driver.SPEC_PATH} names no triage_adjudications_written_on "
            "(YYYY-MM-DD), the UTC day the triage wave's decisions were "
            "written; the record's date conventions state it (it reads "
            f"{triage_written!r})"
        )
    if spec.get("triage_adjudications") and (
        triage_written > spec["snapshot_date"]
        or (spec["triage_decided_on"] == decided and ruled_written != triage_written)
    ):
        raise SystemExit("Inconsistent triage and ruled decision dates")
    named = {
        "release_tag": tag,
        "base_tag": driver.BASE_TAG,
        "base_sha256": driver.BASE_SHA256,
    }
    differ = {
        field: spec.get(field)
        for field, value in named.items()
        if spec.get(field) != value
    }
    if differ:
        raise SystemExit(
            f"{driver.SPEC_PATH} names another release or base than this freeze "
            f"builds ({named}): {differ}"
        )
    return spec


def verify_snapshot_day(snapshot_date: str, window: str, today: str) -> None:
    """The spec's snapshot day is the freeze's: on or after the end of the
    model response window (the last answer's UTC date) and no later than
    today's UTC date (review r3, r3-freeze-4).

    release_spec takes any real day, so an earlier-day typo would publish a
    snapshot label that predates the last answer. main checks the day once it
    has dated the window, before any write, in the dry run too.
    """
    parts = window.split(" to ") if isinstance(window, str) else []
    end = driver.utc_day(parts[-1]) if len(parts) == 2 else None
    if end is None:
        raise SystemExit(f"The model response window does not end on a day: {window!r}")
    if not end <= snapshot_date <= today:
        raise SystemExit(
            f"{driver.SPEC_PATH}'s snapshot_date ({snapshot_date}) must fall on "
            f"or after the last answer's UTC date ({end}) and no later than "
            f"today's UTC date ({today}): set it to the day the freeze runs"
        )


# Astra's supervisor at 84f4f47c writes the direct version 3 fingerprint.
FINGERPRINT_VERSION = 3


def verify_fingerprint_fields(freezer, state: dict, state_path: Path) -> None:
    """The run state's treatment fingerprint is version 3 with exactly its
    fields (review r3, r3-freeze-2).

    validate_treatment's shared check (freeze_snapshot's
    _validate_treatment_fingerprint) also takes versions 1 and 2, a
    fingerprint without a version label (read as 1) and fields it does not
    compare. Astra ran by a supervisor that writes
    version 3, so any other fingerprint stops the freeze here, before
    validate_treatment compares the values with the card.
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
    """After the freeze, the app's pointer is the frozen manifest's live
    dashboard artifact, and each frozen annotation file is the manifest's pin
    (review r3, r3-freeze-6). finalize runs it, so a pointer or an annotation
    file edited between the freeze and finalize stops the release before the
    receipt binds the render."""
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
    """Re-gate the stage's installed 2026-12-18 engine upgrade.

    stage.json must record a release stage (early=False, partial=False) and the
    pinned 2026-12-18 reference build (driver.stage_upgrade), and every staged
    scoring file must match RELEASE_REFERENCE_SHA256.
    """
    prepared = read_json(stage / "stage.json")
    driver.require_release_stage(prepared)
    installed = driver.stage_upgrade(stage)
    driver.verify_reference_pins(stage / "scoring", "Staged scoring")
    return installed


def verify_held_references(source_us: Path) -> None:
    """Every held-reference decision still names the value being published.

    The held records keep the base release's bytes, including each earlier
    decision's engine and date, and the staged references must still give
    each held dollar value; this release revises no held value.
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
    for record in json.loads(committed)["records"]:
        key = driver.spec_key(record)
        value = references.get(key)
        if value is None or abs(value - record["reference"]) > 0.005:
            raise SystemExit(f"Held reference changed: {key}: {value!r}")


def reference_engine_setup(freezer, source_us: Path) -> dict:
    """Read the staged sidecar's engine setup with the freezer's own gates.

    The shared freezer already lists the staged 2026-12-18 builder
    (freeze_snapshot.UPGRADE_BUILDERS), so this adds none, and every
    fix-module, dependency and regeneration-target check still runs. This
    read-only preflight restores the freezer's input path afterwards.
    """
    previous_meta = freezer.REFERENCE_META_SOURCE
    try:
        freezer.REFERENCE_META_SOURCE = source_us / driver.META_NAME
        return freezer.read_reference_engine_setup()
    finally:
        freezer.REFERENCE_META_SOURCE = previous_meta


def verify_verdicts(stage: Path) -> None:
    """Every judged verdict passes the driver's own gate against the bound seed.

    Export validates verdicts before it writes the receipt, but the receipt
    only binds hashes: a kept verdict edited afterwards, its sidecar and
    receipt entry re-hashed, must still be the seed's byte for byte, and every
    new one bound to its prompt and its Opus 5.5 judge. Without
    ``remove_invalid`` validate_verdicts changes nothing.
    """
    pending = driver.validate_verdicts(stage / "audit", seed=driver.load_seed(stage))
    if pending:
        raise SystemExit(
            f"{len(pending)} staged verdicts fail validation: {pending[:8]}; "
            "review the bound audit evidence before exporting again"
        )


def verify_receipt(stage: Path, payload_path: Path, tag: str) -> dict:
    """The strict export receipt must bind this payload and all staged evidence."""
    receipt = read_json(stage / "release-ready.json")
    if (
        receipt.get("payload_sha256") != digest(payload_path)
        or receipt.get("models") != BOARD_MODELS
        or receipt.get("partial") is not False
        or receipt.get("release_tag") != tag
    ):
        raise SystemExit(
            f"Strict export receipt does not match {payload_path.name} "
            f"(release tag {tag!r}; re-export after changing RELEASE_TAG)"
        )
    if (
        receipt.get("base_tag") != driver.BASE_TAG
        or receipt.get("base_sha256") != driver.BASE_SHA256
    ):
        raise SystemExit(
            "Strict export receipt does not name release 20261206 as its base "
            f"({receipt.get('base_tag')!r}, {receipt.get('base_sha256')!r})"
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
    driver.verify_developer_resolutions(stage)
    bundle = Path("publish") / RUN
    required = [bundle / "us" / name for name in driver.REFERENCE_FILES]
    required += [bundle / "us/predictions.csv", bundle / "annotations" / ADJUDICATIONS]
    required += [bundle / "annotations" / name for name in ANNOTATION_CSVS]
    required += [bundle / "annotations" / EXPLANATIONS]
    # Each new model's pinned run files, and the prepare-time hashes.
    required += [
        Path("inputs") / slug / name
        for slug in NEW_MODELS
        for name in driver.PINNED_INPUTS
    ]
    required += [
        Path(driver.BUILD_COPY) / name
        for name in (*driver.BUILD_REFERENCE_FILES, "final_actions.json", EXPLANATIONS)
    ]
    required += [Path("model-provenance.json")]
    # What the adjudication and verdict gates allow rests on these.
    required += [Path(driver.PROMPT_CHANGES), Path("stage.json")]
    if (stage / driver.AMENDMENTS).exists():
        required.append(Path(driver.AMENDMENTS))
    # Every judged case's audit evidence, as validate_verdicts reads it: an
    # unbound verdict or sidecar could be edited and re-hashed after export.
    # So could the transcript the provenance gate reads for an isolated judge.
    required += [Path("audit/cases.jsonl"), Path("audit/schema.json")]
    required += [path.relative_to(stage) for path in driver.resolution_files(stage)]
    required += [
        Path("audit/cases") / case / "prompt.md" for case in driver.RESOLVED_CASES
    ]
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
    """The receipt binds the run gates' record export required, at the bytes
    committed at HEAD (a repository file, so outside "files"), and
    driver.verify_run_gate_pins holds that committed record: every gate and
    cap passed, on the spec's run blocks and caps, and the committed input
    pins name the run files it gated. It reads no run folder; prepare reran
    the gates on them (review r1, r1-freeze-9)."""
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


def verify_repository_inputs(receipt: dict) -> None:
    """Bind every repository data read before any release destination changes.

    Scoring data and historical versions retain BASE_COMMIT's values. The
    dependency files, build timing record, existing manifest and rendered
    paper are exact export-time inputs. A completed freeze records the two
    files it replaces. Finalization binds the checked publication record and
    rendered outputs. Both retain the original export hashes.
    """
    for name in driver.BASE_REPOSITORY_INPUT_FILES:
        path = ROOT / name
        if not path.is_file() or path.read_bytes() != driver.base_commit_blob(name):
            raise SystemExit(f"Repository input changed from the base release: {name}")
    versions = read_json(ROOT / VERSIONS)
    base_versions = json.loads(driver.base_commit_blob(VERSIONS))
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
    """Validate publication and render changes, then atomically bind them.

    Once the receipt shows a completed freeze, the committed references must
    still be the release's (verify_committed_references, review r1, M13), and
    the predictions asset the lead uploads must still be the one the freeze
    wrote and compared with the frozen predictions (the receipt's
    predictions_asset_sha256; review r1, r1-freeze-9). The publication check
    must have rewritten sweep_timing.json since export: every check run
    rewrites its PyPI read, so an unchanged record means the check did not
    run, or stopped before it wrote. Its new record must pass the driver's
    record gate and check PyPI's newest policyengine-us, read on or after
    ``snapshot_date`` (the spec's), which must be the day the frozen manifest
    states (review r1, r1-freeze-7): a spec committed after the freeze with
    an earlier day cannot loosen the currency rule.
    """
    manifest_name = str(SNAPSHOT / "manifest.json")
    timing_name = str(driver.REFERENCE_AUDIT / "verification/sweep_timing.json")
    pdf_name = "app/public/paper/policybench.pdf"
    web = "app/public/paper/web/"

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
                or (pin is None and (name == pdf_name or name.startswith(web)))
            )
            for name, pin in value.items()
        )

    bound = receipt.get("repository_inputs")
    postfreeze = receipt.get("repository_postfreeze")
    required = {str(name) for name in driver.REPOSITORY_INPUT_FILES}
    if (
        not hashes(bound)
        or not (required | {pdf_name, web}).issubset(bound)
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
    # Review r1, M13: the committed references, as verify_frozen held them
    # after the freeze, on every finalize and before any other repository read.
    verify_committed_references(ROOT / SNAPSHOT)
    # Review r1, r1-freeze-9: the asset the lead uploads, and the frozen
    # predictions it was compared with, are still what the freeze wrote.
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
            f"Finalize needs the spec's snapshot_date (YYYY-MM-DD): {snapshot_date!r}"
        )
    if timing_name not in changed:
        raise SystemExit(
            f"Finalize requires the publication check's record: {timing_name} is "
            "unchanged since export; run sweep_timing.py check as "
            "docs/gpt63astra/design.md says, then finalize"
        )
    # The publication check rewrote sweep_timing.json: driver.stage_upgrade
    # gates its new record again (driver.verify_publication_record), with the
    # base's engine pins, and the record must check the newest engine on PyPI,
    # read on or after the snapshot day.
    driver.stage_upgrade(stage)
    driver.verify_publication_record(checked_on_or_after=snapshot_date)
    manifest = read_json(ROOT / manifest_name)
    if manifest_core_digest(manifest) != receipt["postfreeze_manifest_core"]:
        raise SystemExit("Manifest core changed since the completed freeze")
    if manifest.get("snapshot_date") != snapshot_date:
        raise SystemExit(
            f"The spec's snapshot_date {snapshot_date!r} is not the day the frozen "
            f"manifest states ({manifest.get('snapshot_date')!r})"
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


def verify_base_exclusions(stage: Path, receipt: dict, text: str) -> str:
    """The stage scores on the audited upgrade's complete exclusion record.

    ``text`` is that record spelled by exclusions_text (pinned by
    driver.RELEASE_REFERENCE_SHA256[EXCLUSIONS]). The staged record must be
    those bytes, the receipt must bind them, and stage.json must record them
    and record no separate exclusion install. Returns the record's sha256.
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
            f"Staged {EXCLUSIONS} is not the {driver.RELEASE_ENGINE} record; "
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


def dating_preview(record_path: Path, rejudged: frozenset[str]) -> str:
    """Whether the record the freeze commits holds a decision on a re-opened
    case, as the dating step will find it. It reads and writes nothing else.

    Fable 5.2's review r2, N4 (G P3-2, R P3-4). The freeze commits the staged
    record byte for byte (verify_frozen), and verify_judge_provenance has
    held the provenance record's cases to ``rejudged``, so
    date_gpt63astra_judge_verdicts.restatements will read these decisions and
    these cases (dating.reopened_decisions). When the record holds none, that
    step stops at require(cases) before it writes either file, after the
    freeze has written. The dry run warns the lead before the freeze.
    """
    cases = dating.reopened_decisions(
        read_json(record_path), rejudged - driver.RESOLVED_CASES
    )
    if not cases:
        return (
            "Dating step: the record the freeze commits holds no decision on a "
            "re-opened case, and date_gpt63astra_judge_verdicts.py stops on that "
            '("no committed decision is on a re-opened case") before it writes '
            "either file. Resolve this before the freeze."
        )
    return (
        "Dating step: the record the freeze commits holds decisions on "
        f"{len(cases)} re-opened case{'' if len(cases) == 1 else 's'}, which "
        f"date_gpt63astra_judge_verdicts.py restates: {', '.join(cases)}"
    )


def verify_references(
    source_us: Path,
    frozen_run: Path,
    manifest: dict,
    exclusions_sha256: str,
) -> None:
    """Staged references match RELEASE_REFERENCE_SHA256; committed snapshot
    references and manifest pins are release 20261206's (before this freeze)
    or this release's upgraded pins (after this freeze). Scenarios and their
    sidecar stay pinned to release 20261206."""
    pins = manifest["source_run_artifacts"][RUN]["files"]

    def matches(path: Path, allowed: set[str]) -> bool:
        return path.is_file() and digest(path) in allowed

    for name, base_pin in driver.BASE_REFERENCE_SHA256.items():
        release_pin = driver.RELEASE_REFERENCE_SHA256[name]
        if name == EXCLUSIONS:
            staged, committed = {exclusions_sha256}, {base_pin, exclusions_sha256}
            reason = "it is not the release's record"
            whose = "neither release 20261206's nor this release's"
        elif name in driver.UPGRADED_REFERENCE_FILES:
            staged, committed = {release_pin}, {base_pin, release_pin}
            reason = f"it is not the {driver.RELEASE_ENGINE} upgrade's file"
            whose = f"neither release 20261206's nor {driver.RELEASE_ENGINE}'s"
        else:
            staged, committed = {base_pin}, {base_pin}
            reason = "scenarios keep release 20261206's bytes"
            whose = "not release 20261206's"
        if not matches(source_us / name, staged):
            raise SystemExit(f"Staged {name} changed: {reason}")
        if not matches(frozen_run / name, committed):
            raise SystemExit(f"Committed {name} changed: it is {whose}")
        if pins.get(name) not in committed:
            raise SystemExit(f"Manifest pin for {name} is {whose}")
    csv_allowed = {
        driver.BASE_REFERENCE_SHA256[driver.CSV_NAME],
        driver.RELEASE_REFERENCE_SHA256[driver.CSV_NAME],
    }
    if not matches(frozen_run.parents[1] / "us_reference_outputs.csv", csv_allowed):
        raise SystemExit(
            "Committed us_reference_outputs.csv changed: it is neither release "
            f"20261206's nor {driver.RELEASE_ENGINE}'s"
        )
    if (
        manifest["committed_snapshot_artifacts"].get("us_reference_outputs.csv")
        not in csv_allowed
    ):
        raise SystemExit(
            "Manifest pin for us_reference_outputs.csv is neither release "
            f"20261206's nor {driver.RELEASE_ENGINE}'s"
        )
    base_explanations = hashlib.sha256(
        driver.base_commit_blob(ANNOTATIONS / EXPLANATIONS)
    ).hexdigest()
    explanations_allowed = {base_explanations, driver.UPGRADED_EXPLANATIONS_SHA256}
    if manifest["audit_annotation_artifacts"]["files"].get(EXPLANATIONS) not in (
        explanations_allowed
    ):
        raise SystemExit(
            f"Manifest pin for {EXPLANATIONS} is neither release 20261206's "
            f"nor {driver.RELEASE_ENGINE}'s"
        )


def verify_explanations(staged_annotations: Path, *, stage: Path | None = None) -> None:
    """Explanations match the pinned 2026-12-18 engine upgrade's bytes."""
    staged = staged_annotations / EXPLANATIONS
    if not staged.is_file() or digest(staged) != driver.UPGRADED_EXPLANATIONS_SHA256:
        raise SystemExit(
            f"Staged {EXPLANATIONS} does not match the {driver.RELEASE_ENGINE} "
            "upgrade pin"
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
    """The staged record changes release 20261206's only as the release says.

    These are triage's own gates (driver.stage_adjudications), run again. The
    baseline is release 20261206's record in git (BASE_COMMIT), never the
    working-tree copy this freeze overwrites. Every new or replaced entry
    must match the ruling or the listed triage decision. A re-opened case may
    rewrite its judge fields, restated as the restate script does, and its
    reasoning exactly as the listed wording amendments say. Nothing else in
    any committed entry may change, and no entry may go. The record excludes
    exactly the outputs the staged exclusion record lists. The staged file's
    bytes must be exactly its parsed content, with release 20261206's note,
    and its date conventions with the waves the release adds named
    (driver.release_date_conventions). Each wave the release adds was
    written on or after the day of every verdict its decisions record
    (driver.verify_written_days). Returns how many staged decisions, beyond
    the spec's, the committed record lacks. The receipt binds the
    staged record, prompt-changes.json and the amendments, and export writes
    it only after triage applied them.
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
    base = driver.base_adjudications()
    added = driver.verify_adjudication_changes(
        base, after, rejudged, amendments, cases_dir, triage=triage
    )
    driver.verify_restatements(base, after, rejudged, cases_dir)
    driver.verify_written_days(after)
    record = read_json(staged)
    dating.new_waves(record)
    decided = verified_exclusion_keys(record, source_us, cases_dir)
    excluded = exclusion_keys(load_reference_exclusions(source_us))
    if decided != excluded:
        raise SystemExit(
            "Staged adjudications and the staged exclusion record disagree on "
            f"the excluded outputs: {sorted(decided ^ excluded)[:8]}; the release "
            f"excludes release 20261206's {driver.BASE_EXCLUSIONS} and the "
            f"spec's {driver.NEW_EXCLUSIONS}"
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

    The receipt binds the payload only by a hash that sits beside it, so a
    payload edited after export (the additions' scores, an incumbent's cost, a
    case's classes) with its receipt rehashed passes every other gate.
    Export's own build (driver.build_payload, against release 20261206 as
    ``live``) runs again on a scratch copy of the bundle files the receipt
    binds, each checked against its receipt hash, and its bytes must equal the
    staged payload's. That build scores every model on the release's outputs
    and repeats export's checks, with the cases this release re-judged
    (driver.rejudged_cases) and the cases it decides (driver.decided_cases)
    as export passed them: every new row carries its cost, every incumbent's
    modelStats is release 20261206's, byte for byte, and so is the rest of
    what the incumbents share with it, outside the annotation fields those
    cases let differ (driver.base_restoration_problems).
    The copy is the bundle's: export_full_run writes data.json, us/data.json
    and us/analysis/ into the bundle it reads, and its data.json lacks the
    carried usage, so a rebuild in place would rewrite the stage.
    """
    bundle = Path("publish") / RUN
    with tempfile.TemporaryDirectory(prefix="freeze-gpt63astra-") as scratch:
        copy_root = Path(scratch) / RUN
        for name, expected in receipt["files"].items():
            if not Path(name).is_relative_to(bundle):
                continue
            target = copy_root / Path(name).relative_to(bundle)
            target.parent.mkdir(parents=True, exist_ok=True)
            driver.clone_or_copy(stage / name, target)
            if digest(target) != expected:
                raise SystemExit(f"Staged evidence changed since strict export: {name}")
        # Review r1, M9, and review r2, N1: export's base_restoration_problems
        # check, with the cases this release re-judged and the cases it
        # decides, as export passed them.
        rebuilt = driver.payload_text(
            driver.build_payload(
                copy_root,
                live,
                reopened=driver.rejudged_cases(stage),
                decided=driver.decided_cases(),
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
    """Release 20261206's predictions, read from git at BASE_COMMIT.

    Never the working-tree copy, which the freezer rewrites from the stage: a
    freeze that stopped partway would compare the staged rows with themselves.
    """
    import io

    import pandas as pd

    path = SNAPSHOT / "runs" / RUN / "predictions.csv.gz"
    return pd.read_csv(
        io.BytesIO(driver.base_commit_blob(path)), compression="gzip", low_memory=False
    )


def base_serving_config() -> dict:
    """Release 20261206's serving configuration, read from git at BASE_COMMIT."""
    return json.loads(driver.base_commit_blob(SNAPSHOT / "model_serving_config.json"))


def incumbent_evidence(
    freezer, previous: dict, rows, scenarios: Path
) -> dict[str, str]:
    """Preflight the routed incumbent before freeze_snapshot writes anything.

    The shared freezer requires the source state and predictions for every
    routed model, even when merge_serving retains its published evidence.
    Use the original input pins from #329 and check against this stage.
    """
    import pandas as pd

    model = "ergo-1.0"
    pin = json.loads(driver.base_commit_blob(Path("docs/ergo/input_pins.json")))[
        "inputs"
    ]["ergo"]
    directory = ROOT / "results/local" / pin["run"]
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
    check = freezer._run_state_prediction_evidence(path, rows, model, pd.read_csv)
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
    annotations: Path, amendments: list[dict], audit: Path, rejudged: frozenset[str]
) -> None:
    """The staged row annotations and case notes are what triage builds from
    the verdicts, release 20261206's published wording, the staged
    adjudications and the listed amendments, in every column.

    This rebuilds both frames as triage builds them (driver.annotation_frames):
    collect_audit folds each verdict into its rows (the model's failure class
    and diagnosis) and its case note (the case's classes, flag, hypothesis and
    rationale); review r3, Q1: each case outside ``rejudged`` then takes the
    row annotations and case note release 20261206 published
    (driver.carry_kept_wording); the staged adjudication record, whose
    reasoning verify_adjudication_record has already replayed, sets each
    decided case's classes and appends its sentence to the case note; and
    amend_annotations replays the listed amendments in order, finding each
    old wording exactly once when it applies it. Each staged file must be the
    rebuilt frame's bytes as triage writes them (driver.annotation_csv_text),
    so this refuses a failure class, flag or count edited on a case no
    adjudication decides as surely as unlisted wording, even beside a listed
    fragment. The rebuilt frames must then pass triage's kept-case gate
    (driver.verify_kept_annotations).
    """
    from policybench.adjudications import load_adjudications
    from policybench.audit import collect_audit

    decisions = load_adjudications(annotations / ADJUDICATIONS)
    rows, cases = driver.annotation_frames(
        collect_audit(annotations.parent / "us", audit),
        rejudged,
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
                "release 20261206's published wording, the staged adjudications "
                "and the listed wording amendments; it "
                f"differs at {differ or ['its row order or serialization']}; run "
                "triage and export again"
            )
    driver.verify_kept_annotations(rows, cases, rejudged, decisions)


def amendments_text(record: dict) -> str:
    """The wording amendments record as the committed file spells it."""
    return json.dumps(record, indent=1, ensure_ascii=False)


def committed_amendments(stage: Path) -> bytes:
    """The wording amendments record this freeze commits.

    Release 20261206's committed record (from git at BASE_COMMIT) lists the
    amendments earlier releases' re-opened cases needed, and this freeze
    never replaces the record. (Review r3, Q8: release 20261206's committed
    files still show the old text of the 14 amendments it lists for release
    20261013b's five cases; the carry, driver.carry_kept_wording, keeps the
    files' text as they hold it.) With no stage list, or an empty one, the
    freeze commits it unchanged. A stage list
    (driver.load_amendments checks each item names a case a new model
    re-opened) follows the earlier amendments, in its own order, and the note
    says which items are this release's; a note the stage list carries
    follows it.
    """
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
            f"Release 20261206's {COMMITTED_AMENDMENTS} is not in its committed "
            "form; cannot append this release's wording amendments"
        )
    earlier = len(record["amendments"])
    note = (
        f"{record['note']} The last {len(added)} (after the first {earlier}) "
        "are for cases a new model re-opened (finish_gpt63astra.py "
        "load_amendments)."
    )
    if isinstance(listed.get("note"), str) and listed["note"].strip():
        note += " " + listed["note"].strip()
    merged = {"note": note, "amendments": record["amendments"] + added}
    return amendments_text(merged).encode()


def freeze_amendments(stage: Path, destination: Path) -> None:
    """Commit the wording amendments record beside the adjudication record.

    freeze_snapshot rebuilds the annotations directory from the stage and so
    removes the committed record; this writes it back (committed_amendments).
    """
    (destination / COMMITTED_AMENDMENTS).write_bytes(committed_amendments(stage))


def evidence_runs() -> dict[str, str]:
    """The supervised run each new model's frozen serving evidence names.

    The evidence names the source directory even when its name differs
    from the slug used for staged inputs.
    """
    record = json.loads(driver.head_blob(driver.INPUT_PINS_PATH))
    runs = {}
    for slug in NEW_MODELS:
        named = (record.get("inputs") or {}).get(slug, {}).get("run")
        run = PurePosixPath(named or "")
        if named != driver.RUN_PATH:
            raise SystemExit(
                f"{driver.INPUT_PINS_PATH} must name {driver.RUN_PATH} for {slug}"
            )
        runs[slug] = run.parent.as_posix()
    return runs


def serving_problems(
    serving: dict, previous: dict, incumbents: set[str], runs: dict[str, str]
) -> list[str]:
    """Where a serving configuration is not the release's.

    Its models are the incumbents and the addition. Every incumbent's row is
    release 20261206's (``previous``), every field. Each new model's evidence
    is its run state and names its supervised run. The evidence summary is the
    tally of the rows' evidence kinds.
    """
    models = serving.get("models")
    if not isinstance(models, dict):
        return ["no models"]
    problems = []
    expected = set(incumbents) | set(NEW_MODELS.values())
    if set(models) != expected:
        problems.append(f"roster differs on {sorted(set(models) ^ expected)[:8]}")
    problems += [
        f"{model} is not release 20261206's row"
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

    The old rows already have frozen evidence. They are release 20261206's,
    kept field for field after the incumbents' predictions were checked
    identical, instead of being silently downgraded when this checkout lacks
    the historical run directories. Each new model keeps the freezer's row,
    whose evidence must be its run state and is made to name its supervised
    run. The evidence summary is recounted.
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


def count_exclusions(text: str, exclusions: list[dict]) -> str:
    """The live version's description with the exclusions counted by engine
    and the reference engine upgraded from BASE_ENGINE (2.173.0) to
    RELEASE_ENGINE.

    Release 20261206's 50 exclusion records stay unchanged (decided on
    1.755.4, 2.15.17, 2.38.6 and 2.60.0). The reference engine and the
    re-review clause (excluded outputs that move on the new engine) update to
    RELEASE_ENGINE. Applying this to its own result changes nothing.
    """
    engines = list(RELEASE_EXCLUSION_ENGINES)
    numbers = [engine.removeprefix("policyengine-us ") for engine in engines]
    counts = {
        engine: sum(r["engine_version"] == engine for r in exclusions)
        for engine in engines
    }
    if sum(counts.values()) != len(exclusions):
        raise SystemExit("an exclusion record names an engine the description omits")
    fixed = len(BASE_EXCLUSION_ENGINES)
    pattern = (
        r"the \d+ excluded outputs keep the values they were decided on: "
        + ", ".join(
            (r"\d+ from policyengine-us " if i == 0 else r"\d+ from ")
            + re.escape(number)
            for i, number in enumerate(numbers[:fixed])
        )
        + "".join(rf"(?:, \d+ from {re.escape(number)})?" for number in numbers[fixed:])
    )
    if len(re.findall(pattern, text)) != 1:
        raise SystemExit("the version description changed form")
    described = [
        f"{counts[engine]} from "
        + (engine if i == 0 else engine.removeprefix("policyengine-us "))
        for i, engine in enumerate(engines)
        if i < fixed or counts[engine]
    ]
    counted = (
        f"the {len(exclusions)} excluded outputs keep the values they were decided on: "
        + ", ".join(described)
    )
    text = re.sub(pattern, lambda _: counted, text)
    previous = driver.BASE_ENGINE.removeprefix("policyengine-us ")
    current = driver.RELEASE_ENGINE.removeprefix("policyengine-us ")
    versions = rf"(?:{re.escape(previous)}|{re.escape(current)})"
    text, changed = re.subn(
        rf"^Scored reference outputs from policyengine-us {versions} \(",
        f"Scored reference outputs from {driver.RELEASE_ENGINE} (",
        text,
    )
    if changed != 1:
        raise SystemExit("the version description names an unexpected reference engine")
    rechecked = driver.EXCLUSIONS_RECHECKED
    clause = (
        f", and the {rechecked} that move on {current} were re-reviewed "
        "and stay excluded"
        if rechecked
        else ""
    )
    text, changed = re.subn(
        rf"({re.escape(counted)})(?:, and the \d+ that move on {versions} "
        r"were re-reviewed and stay excluded)?\); same household facts",
        lambda match: match[1] + clause + "); same household facts",
        text,
    )
    if changed != 1:
        raise SystemExit("the version description has an unexpected re-review shape")
    return text


def release_versions(
    versions: dict, exclusions: list[dict], snapshot_date: str
) -> dict:
    """The version list with the live version describing this release.

    The live version is the default one, and its artifact is the live
    pointer. Its description counts the excluded outputs by the engine each
    record was decided on and ends with the board's model count; its snapshot
    label carries the spec's snapshot date. The record's engines must be
    exactly RELEASE_EXCLUSION_ENGINES. Nothing else changes, and applying this
    to its own result changes nothing.

    Review r1, M12: the description this writes starts from release
    20261206's, read from git at BASE_COMMIT. Export binds the working tree's
    data.versions.json only by hash, and verify_repository_inputs frees the
    live description, so the working tree's must be release 20261206's text
    or the text this function makes of it (a second freeze); a word added,
    dropped or changed anywhere else refuses the freeze.
    """
    out = copy.deepcopy(versions)
    live = [item for item in out["versions"] if item["id"] == out["default"]]
    if len(live) != 1 or live[0].get("artifact") != {"pointer": "live"}:
        raise SystemExit("The default version is not the one live-pointer version")
    engines = {record["engine_version"] for record in exclusions}
    counts = Counter(
        r["engine_version"] for r in driver.base_exclusion_record()["exclusions"]
    )
    counts[driver.RELEASE_ENGINE] += driver.NEW_EXCLUSIONS
    if (
        engines != EXCLUSION_ENGINES
        or Counter(r["engine_version"] for r in exclusions) != counts
    ):
        raise SystemExit(
            "The live version description must count the published and new "
            f"exclusions by decision engine: {dict(counts)}"
        )
    base = json.loads(driver.base_commit_blob(VERSIONS))
    original = [item for item in base["versions"] if item["id"] == base["default"]]
    if len(original) != 1 or original[0]["id"] != live[0]["id"]:
        raise SystemExit("The live version is not release 20261206's live version")
    description, changed = re.subn(
        r" - \d+ models$",
        f" - {BOARD_MODELS} models",
        count_exclusions(original[0]["description"], exclusions),
    )
    if changed != 1:
        raise SystemExit("Live version description has an unexpected model-count shape")
    if live[0].get("description") not in (original[0]["description"], description):
        raise SystemExit(
            "The live version description is neither release 20261206's nor "
            "this release's; restore release 20261206's text in "
            f"{VERSIONS} and export again"
        )
    live[0].update(description=description, snapshotLabel=f"Snapshot {snapshot_date}")
    return out


def manifest_problems(before: dict, after: dict) -> list[tuple]:
    """The manifest leaves that differ outside what the release may change.

    A leaf may differ only under a MANIFEST_CHANGES path, and never at a
    MANIFEST_PINNED one: the pinned references and the reference explanations
    keep release 20261206's hashes.
    """
    return [
        path
        for path in leaf_paths(before, after)
        if path in MANIFEST_PINNED
        or not any(path[: len(prefix)] == prefix for prefix in MANIFEST_CHANGES)
    ]


def upgraded_reference_refresh(stage: Path) -> dict:
    """The exact reference_output_refresh leaves the retained sidecar writes
    to the manifest, verified before and after freezing."""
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
    """The committed references match this release's upgraded pins: the frozen
    run's five reference files (driver.verify_reference_pins ->
    RELEASE_REFERENCE_SHA256) and the snapshot's us_reference_outputs.csv."""
    driver.verify_reference_pins(snapshot / "runs" / RUN, "frozen reference")
    path = snapshot / "us_reference_outputs.csv"
    csv_pin = driver.RELEASE_REFERENCE_SHA256[driver.CSV_NAME]
    if not path.is_file() or digest(path) != csv_pin:
        raise SystemExit(
            "Frozen us_reference_outputs.csv does not match "
            f"{driver.RELEASE_ENGINE}'s pin"
        )


def resolution_summary() -> dict:
    """Identify the two reviewed corrections without crediting a judge."""
    return {
        "path": driver.DEVELOPER_RESOLUTIONS_PATH,
        "sha256": digest(driver.DEVELOPER_RESOLUTIONS),
        "cases": sorted(driver.RESOLVED_CASES),
    }


def verify_exclusion_summary(block: dict, exclusions: list[dict]) -> None:
    """Recompute the only movable exclusion leaves from reviewed records."""
    from policybench.reference_exclusions import ENGINE_DEFECT, exclusion_basis

    counts = Counter(
        exclusion_basis(item)
        for item in exclusions
        if item["reason_code"] != ENGINE_DEFECT
    )
    if (
        block.get("by_unlisted_input") != dict(counts)
        or len(exclusions) != driver.RELEASE_EXCLUSIONS
        or block.get("outputs") != len(exclusions)
        or block.get("scored_outputs_per_model")
        != driver.BASE_OUTPUTS - len(exclusions)
    ):
        raise SystemExit("Frozen exclusion summary disagrees with the reviewed build")


def verify_frozen(
    *,
    stage: Path,
    snapshot: Path,
    annotations: Path,
    exclusions_sha256: str,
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
            f"The frozen {COMMITTED_AMENDMENTS} is not release 20261206's "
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
    excluded = manifest["reference_exclusions"]
    summary = manifest["audit_annotation_artifacts"]
    staged_record = read_json(staged_annotations / ADJUDICATIONS)
    verify_exclusion_summary(excluded, driver.release_exclusion_record()["exclusions"])
    stated = {
        "developer_resolutions": (
            summary.get("developer_resolutions"),
            resolution_summary(),
        ),
        "cases_judged": (summary["judge_provenance"]["cases_judged"], 584 + 96),
        "excluded_without_verdict": (
            summary["developer_adjudications"].get("excluded_without_verdict"),
            len(staged_record["exclusion_decisions"]),
        ),
        "adjudicated_cases": (
            summary["developer_adjudications"]["cases"],
            len(staged_record["adjudications"]),
        ),
        "snapshot_date": (manifest["snapshot_date"], snapshot_date),
        "scope.models": (manifest["scope"]["models"], BOARD_MODELS),
        "model_response_date": (manifest["model_response_date"], window),
        "reference_exclusions.outputs": (
            excluded["outputs"],
            driver.RELEASE_EXCLUSIONS,
        ),
        "reference_exclusions.scored_outputs_per_model": (
            excluded["scored_outputs_per_model"],
            driver.RELEASE_SCORED,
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
        manifest["audit_annotation_artifacts"]["files"].get(EXPLANATIONS),
        driver.UPGRADED_EXPLANATIONS_SHA256,
    )
    refresh = upgraded_reference_refresh(stage)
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
    freezer.DEVELOPER_RESOLUTIONS = resolution_summary()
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
    driver.require_release_pins()
    if not re.fullmatch(r"dashboard-data-\d{8}[a-z]?", args.tag):
        parser.error("--tag must be dashboard-data-YYYYMMDD[a-z]")
    stage = args.stage_dir.resolve()
    if not stage.is_relative_to(ROOT):
        parser.error("--stage-dir must be inside this checkout")
    import freeze_snapshot as freezer
    import pandas as pd

    if hasattr(pd.options, "future") and hasattr(pd.options.future, "infer_string"):
        pd.options.future.infer_string = False

    from policybench.dashboard_schema import validate_dashboard_payload

    verify_freezer_destinations(freezer)
    payload_path = stage / f"data-board{BOARD_MODELS}.json"
    driver.require_combined_predictions(stage / "publish" / RUN)
    receipt = verify_receipt(stage, payload_path, args.tag)
    if args.finalize:
        spec = release_spec(args.tag)
        finalize(stage, receipt, freezer, spec["snapshot_date"])
        return
    verify_repository_inputs(receipt)
    spec = release_spec(args.tag)
    verify_upgrade(stage)
    snapshot_date = spec["snapshot_date"]
    # Historical entries and approved additions come from one pinned build.
    exclusions = driver.release_exclusion_record()
    exclusions_text = driver.exclusions_text(exclusions)
    exclusions_sha256 = verify_base_exclusions(stage, receipt, exclusions_text)
    # The new models' run files are the committed pins' and its bundle rows
    # are its run file's, every column: its cost, tokens and latency included.
    driver.verify_new_model_inputs(stage)
    # No staged row was answered from a response cache (review r2,
    # r2-finish-1).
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
    # The incumbents' frozen serving evidence is release 20261206's, from git.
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
    staged_annotations = source_run / "annotations"
    verify_references(
        source_us,
        frozen_run,
        read_json(snapshot / "manifest.json"),
        exclusions_sha256,
    )
    verify_explanations(staged_annotations, stage=stage)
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
    del payload, stats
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
        staged_annotations, amendments, stage / "audit", rejudged
    )
    previous_rows = base_prediction_rows()
    staged_rows = pd.read_csv(source_us / "predictions.csv", low_memory=False)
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
            state_path, staged_rows, model, pd.read_csv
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
        pd.read_csv(staged_annotations / "us_audit_row_annotations.csv"),
        pd.read_csv(staged_annotations / "us_case_notes.csv"),
        adjudications,
    )
    freezer.verify_adjudications_keep_judge_verdicts(adjudications, cases_dir)
    # Exercise the actual dating code before a single repository write.
    dating.dating_evidence(stage, read_json(staged_annotations / ADJUDICATIONS))
    pointer = release_pointer(args.tag, payload_path, payload_hash)
    versions_path = ROOT / VERSIONS
    versions = release_versions(
        read_json(versions_path), exclusions["exclusions"], snapshot_date
    )
    if args.dry_run:
        print(
            f"Validated local release inputs: {args.tag}, {BOARD_MODELS} models, "
            f"{payload_hash}; references upgraded to {driver.RELEASE_ENGINE}; "
            f"{driver.RELEASE_EXCLUSIONS} exclusions ({driver.NEW_EXCLUSIONS} new); "
            f"{added} adjudications added beyond the spec's; {len(amendments)} wording "
            f"amendments; model responses {window}; snapshot {snapshot_date}; "
            "nothing written"
        )
        print(dating_preview(staged_annotations / ADJUDICATIONS, rejudged))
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
    write_json(ROOT / POINTER, pointer)
    write_json(versions_path, versions)
    freezer.ANNOTATIONS_DEST.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(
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
    print("Next: publication check, render the paper, re-pin, --finalize, run tests.")


if __name__ == "__main__":
    main()
