"""Stage the board addition of Claude Opus 5.6 and Claude Sonnet 5.6.

Forked from scripts/finish_helium.py, so its release gates, seed binding, judge
identity and schema gates, provenance gates, export promotion and finalize
bindings remain in force. These things change besides the two new models:

- The scored references move to the newest policyengine-us. A scored answer may
  move by more than a cent only where reference_audit/<audit_dir>/rulings.json
  corrects it by name, with its old and new value; any other move stops here.
- Where a question leaves a fact open, an answer is right when it matches any of the
  accepted answers in the audit folder's reference_readings.json, all worked out with
  the engine the references come from, or run again on it with the same results. The
  outputs an earlier release dropped come
  back into scoring where rulings.json returns them.
- The answers the release drops must be exactly the approved ones. Every score is
  recounted from the saved answers, once with PolicyBench's own rule and once by
  policybench/recount.py, which shares no code with it.
- A decision on an output that returns, takes accepted answers or gets a corrected
  reference leaves the adjudication record, and the case is judged again.
- docs/claude56/spec.json lists the reference explanations it corrects and any
  written answer to a judge's new question about a decided case.

The release's tag, day, engine, base and list are read from
docs/claude56/release.json. While that file says "rehearsal", only a rehearsal
stage can be prepared or exported, and nothing can be frozen from one. All release
data stays in the scratch stage until the freeze. docs/claude56/design.md gives
the command sequence.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import ctypes
import gzip
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

os.environ["OPENBLAS_NUM_THREADS"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from policybench.accepted_engines import FILENAME as ACCEPTED_CHECK_FILE  # noqa: E402
from policybench.accepted_engines import (  # noqa: E402
    AcceptedEnginesError,
    accepted_engines,
    check_again,
)
from policybench.accepted_engines import said as engines_said  # noqa: E402
from policybench.carried_usage import CARRIED_USAGE  # noqa: E402
from policybench.cents import same_to_the_cent  # noqa: E402
from policybench.engine_readings import RECORD_NAME  # noqa: E402
from policybench.judge_answer import (  # noqa: E402
    answer_problems,
    form_sha256,
    other_models,
    system_prompt_sha256,
)
from policybench.locked_lists import FILENAME as LOCK_FILE  # noqa: E402
from policybench.locked_lists import (  # noqa: E402
    LockError,
    Manifest,
    read_lock,
    require_approved,
    require_sweep,
)
from policybench.publication_check import (  # noqa: E402
    checked_build,
    checked_form,
    checked_sweep,
    checked_table,
)
from policybench.reference_record import (  # noqa: E402
    FROM_ENGINE,
    FROM_WHOLE_DOLLARS,
    SOURCES,
    WHOLE_DOLLARS_CAUSE,
    outputs_once,
    reference_source,
    standing_corrections,
)
from policybench.release_facts import (  # noqa: E402
    PLACEHOLDER,
    load_release_facts,
    refuse_marks,
)
from policybench.reviewed_files import FILENAME as REVIEWED_FILE  # noqa: E402
from policybench.reviewed_files import (  # noqa: E402
    REPORT,
    SENT,
    Review,
    ReviewedFilesError,
    as_they_stand,
)
from policybench.saved_csv import read_csv  # noqa: E402
from policybench.strict_records import (  # noqa: E402
    RecordError,
    by_output,
    is_amount,
    read_record,
    same,
)

_CLONEFILE = None


if sys.platform == "darwin":
    try:
        _libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        _libc.clonefile.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32]
        _libc.clonefile.restype = ctypes.c_int
        _CLONEFILE = _libc.clonefile
    except (AttributeError, OSError):
        _CLONEFILE = None


def clone_or_copy(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> str:
    """Copy a file, using macOS APFS copy-on-write cloning when available."""
    src_path, dst_path = Path(src), Path(dst)
    if (
        _CLONEFILE is not None
        and src_path.is_file()
        and not src_path.is_symlink()
        and not (dst_path.exists() and os.path.samefile(src_path, dst_path))
    ):
        if dst_path.exists() or dst_path.is_symlink():
            dst_path.unlink()
        if _CLONEFILE(os.fsencode(src_path), os.fsencode(dst_path), 0) == 0:
            return str(dst_path)
    return str(shutil.copy2(src_path, dst_path))


def require(condition: bool, message: str) -> None:
    """Fail before an unsafe or incomplete stage can proceed."""
    if not condition:
        raise SystemExit(message)


def digest(path: Path) -> str:
    """Hash a file without retaining its contents in memory."""
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def write_whole(path: Path, contents: bytes) -> None:
    """Replace a file in one step, from a copy written beside it: a write that
    stops halfway leaves the old bytes, never half a file."""
    import tempfile

    handle, name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".writing"
    )
    pending = Path(name)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(contents)
        # mkstemp makes a private file; the ones here are read by other tools.
        pending.chmod(0o644)
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def write_text(path: Path, text: str) -> None:
    write_whole(path, text.encode())


def write_json(path: Path, value: object) -> None:
    """Write a deterministic, finite JSON artifact."""
    write_text(
        path, json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )


def object_pandas():
    """pandas, reading text columns as Python strings.

    pandas 3 infers Arrow strings and expands repeated raw responses into large
    buffers. Object strings keep the CSV parser's deduplication, and every release
    so far was built with them.
    """
    import pandas as pd

    if hasattr(pd.options, "future") and hasattr(pd.options.future, "infer_string"):
        pd.options.future.infer_string = False
    return pd


def git_output(*arguments: str) -> subprocess.CompletedProcess:
    """Read from this checkout's git history. The command starts no maintenance
    and takes no lock, so it can't disturb another checkout of the repository."""
    return subprocess.run(
        [
            "git",
            "-c",
            "gc.auto=0",
            "--no-optional-locks",
            "-C",
            str(ROOT),
            *arguments,
        ],
        capture_output=True,
    )


RUN_NAME = "us_full_run_20260612_policyengine_4_16_1_populace"
SNAPSHOT = ROOT / "paper/snapshot/20260501/runs" / RUN_NAME
ANNOTATIONS = ROOT / "annotations" / RUN_NAME
SNAPSHOT_MANIFEST = Path("paper/snapshot/20260501/manifest.json")
# The facts set on release day. Nothing below types a tag, a day or an engine.
FACTS_PATH = Path("docs/claude56/release.json")
FACTS = load_release_facts(ROOT / FACTS_PATH)
# The runs' expected figures, the spending caps, the triage decisions, corrected
# explanations and written answers.
SPEC_PATH = Path("docs/claude56/spec.json")
RELEASE_TAG = FACTS.release_tag
BASE_TAG = FACTS.base_tag
BASE_SHA256 = FACTS.base_sha256
# The commit on main whose tree holds the base release.
BASE_COMMIT = FACTS.base_commit
BASE_RELEASE = f"release {FACTS.base_day}"
ENGINE_PREFIX = "policyengine-us "
RELEASE_ENGINE = FACTS.engine


def base_commit_blob(path: Path | str) -> bytes:
    """A file as committed at BASE_COMMIT, whose tree holds the base release.

    The checkout must hold that commit: a shallow clone (CI's default) does
    not, so the CI test job checks out full history.
    """
    path = Path(path)
    result = git_output("show", f"{BASE_COMMIT}:{path.as_posix()}")
    require(
        result.returncode == 0,
        f"cannot read {path} at base commit {BASE_COMMIT[:12]}; fetch full "
        f"history (git fetch --unshallow): {result.stderr.decode().strip()}",
    )
    return result.stdout


REFERENCE_FILES = (
    "reference_outputs.csv",
    "reference_outputs.csv.meta.json",
    "reference_exclusions.json",
    "scenarios.csv",
    "scenarios.csv.meta.json",
)
# The reference files an engine upgrade rewrites; the two scenario files stay.
UPGRADED_REFERENCE_FILES = REFERENCE_FILES[:3]
# The accepted answers to questions that leave a fact open. The base release has no
# such file, and scoring reads one wherever it finds it.
READINGS_NAME = "reference_readings.json"
# What install-references writes into a stage.
RELEASE_REFERENCE_FILES = (*UPGRADED_REFERENCE_FILES, READINGS_NAME)


@dataclass(frozen=True)
class Base:
    """What the base release was, read from its own records at BASE_COMMIT."""

    payload_bytes: int
    models: int
    outputs: int
    exclusions: int
    engine: str
    reference_sha256: dict[str, str]
    annotation_sha256: dict[str, str]
    predictions_sha256: str


def read_base() -> Base:
    """The base release's counts and hashes. Its manifest, its pointer and
    release.json must all name the same payload."""
    manifest = json.loads(base_commit_blob(SNAPSHOT_MANIFEST))
    pointer = json.loads(base_commit_blob("app/src/data.artifact.json"))
    published = manifest["published_dashboard_artifact"]
    named = {
        "release.json": (BASE_TAG, BASE_SHA256),
        "the pointer": (pointer["tag"], pointer["sha256"]),
        "the snapshot manifest": (published["tag"], published["sha256"]),
    }
    require(
        len(set(named.values())) == 1 and pointer["bytes"] == published["bytes"],
        f"commit {BASE_COMMIT[:12]} doesn't hold the base release: {named}",
    )
    files = manifest["source_run_artifacts"][RUN_NAME]["files"]
    sidecar = base_commit_blob(
        (SNAPSHOT / "reference_outputs.csv.meta.json").relative_to(ROOT)
    )
    require(
        hashlib.sha256(sidecar).hexdigest() == files["reference_outputs.csv.meta.json"],
        f"{BASE_RELEASE}'s reference sidecar does not match its manifest",
    )
    revisions = json.loads(sidecar)["revisions"]
    require(
        not standing_corrections(revisions),
        f"{BASE_RELEASE} has corrected references that still stand; "
        "published_corrections has to list them too",
    )
    return Base(
        payload_bytes=pointer["bytes"],
        models=manifest["scope"]["models"],
        outputs=manifest["reference_output_refresh"]["row_count"],
        exclusions=manifest["reference_exclusions"]["outputs"],
        engine=revisions[-1]["engine_version"],
        reference_sha256={name: files[name] for name in REFERENCE_FILES},
        annotation_sha256=manifest["audit_annotation_artifacts"]["files"],
        predictions_sha256=files["predictions.csv.gz"],
    )


BASE = read_base()
BASE_BYTES = BASE.payload_bytes
BASE_MODELS = BASE.models
BASE_OUTPUTS = BASE.outputs
BASE_EXCLUSIONS = BASE.exclusions
BASE_SCORED = BASE_OUTPUTS - BASE_EXCLUSIONS
BASE_ENGINE = BASE.engine
BASE_REFERENCE_SHA256 = BASE.reference_sha256

# The engine upgrade and the ruled drops. Another set of scripts writes this
# folder; this one installs its reference-build/ and trusts it only where the
# files agree with each other, with the rulings and with HEAD.
REFERENCE_AUDIT = Path("reference_audit") / FACTS.audit_dir
AUDIT_SCRIPTS = REFERENCE_AUDIT / "scripts"
REFERENCE_BUILD_DIR = REFERENCE_AUDIT / "reference-build"
SWEEP_TIMING_PATH = REFERENCE_AUDIT / "verification/sweep_timing.json"
# Which outside reader's report approves the texts and lists that no other approved file
# names, with copies of the report and of what the reader was sent
# (policybench/reviewed_files.py).
REVIEWED_PATH = REFERENCE_AUDIT / REVIEWED_FILE
# Which lock of the accepted answers counts (policybench/locked_lists.py). Where they
# were worked out with another engine than RELEASE_ENGINE, that one's own sweep of the
# references is here, and so is the run of every reading on RELEASE_ENGINE
# (policybench/accepted_engines.py).
LOCK_PATH = REFERENCE_AUDIT / LOCK_FILE
LISTS_SWEEP_PATH = REFERENCE_AUDIT / "verification/lists_first_sweep.csv"
ACCEPTED_CHECK_PATH = REFERENCE_AUDIT / ACCEPTED_CHECK_FILE
RULINGS_PATH = REFERENCE_AUDIT / "rulings.json"
FINAL_ACTIONS_PATH = REFERENCE_AUDIT / "final_actions.json"
# check_defect_still_fixed.py's record on this release's engine: the engine defects
# behind earlier drops are still fixed. The paper reads it.
DEFECT_CHECK_PATH = (
    REFERENCE_AUDIT / f"evidence/pe{FACTS.engine_version}_defect_check.json"
)
# Two records that the release's lead makes and the paper reads: what made-up answers
# score, and the state taxes left out because the state's table isn't settled.
GUESSING_PATH = REFERENCE_AUDIT / "verification/guessing_controls.json"
STATE_TABLES_PATH = REFERENCE_AUDIT / "state_tables.json"
# Every file of the audit folder a pin is read from, by the name the pin has.
AUDIT_FILES = {
    "builder": AUDIT_SCRIPTS / "build_references_upgrade.py",
    "importer": AUDIT_SCRIPTS / "board_exclusions.py",
    "narratives": AUDIT_SCRIPTS / "narratives_upgrade.py",
    "sweep_timing": AUDIT_SCRIPTS / "sweep_timing.py",
    "values_script": AUDIT_SCRIPTS / "alternative_values.py",
    "defect_script": AUDIT_SCRIPTS / "check_defect_still_fixed.py",
    # What every script here builds the engine's changes with.
    "checked_reform": REFERENCE_AUDIT / "fixes/checked_reform.py",
    "rulings": RULINGS_PATH,
    "evidence": REFERENCE_AUDIT / "drops.json",
    "readings": REFERENCE_AUDIT / "readings.json",
    # The record of accepted answers the build copies.
    "accepted_readings": REFERENCE_AUDIT / READINGS_NAME,
    "alternative_values": REFERENCE_AUDIT / "evidence/alternative_values.json",
    "defect_check": DEFECT_CHECK_PATH,
    "public_text": REFERENCE_AUDIT / "public_text.json",
    "final_actions": FINAL_ACTIONS_PATH,
    "reviewed": REVIEWED_PATH,
    "review_report": REFERENCE_AUDIT / REPORT,
    "review_sent": REFERENCE_AUDIT / SENT,
    "lock": LOCK_PATH,
    "guessing": GUESSING_PATH,
    "state_tables": STATE_TABLES_PATH,
    "timing": SWEEP_TIMING_PATH,
    "computed.csv": REFERENCE_BUILD_DIR / "computed.csv",
    "reference_traces.json": REFERENCE_BUILD_DIR / "reference_traces.json",
    **{name: REFERENCE_BUILD_DIR / name for name in RELEASE_REFERENCE_FILES},
}
# Written only when the engine changed an explanation's own figures.
HAND_NARRATIVES_PATH = REFERENCE_AUDIT / "hand_corrected_narratives.json"
UNSET = "UNSET"


def audit_pin(name: str, root: Path | None = None) -> str:
    """The sha256 of one audit-folder file, or UNSET while it isn't written."""
    path = (ROOT if root is None else root) / AUDIT_FILES[name]
    return digest(path) if path.is_file() else UNSET


# Read when this script starts, so a file that changes while a step runs no
# longer matches. require_release_pins() holds each one to its copy at HEAD.
AUDIT_SHA256 = {name: audit_pin(name) for name in AUDIT_FILES}
RELEASE_REFERENCE_SHA256 = {
    **BASE_REFERENCE_SHA256,
    **{name: AUDIT_SHA256[name] for name in RELEASE_REFERENCE_FILES},
}


def strictly(read, *arguments):
    """What ``read`` returns, with a record that names something twice, or has true for
    an amount, stopping the step."""
    try:
        return read(*arguments)
    except RecordError as error:
        raise SystemExit(str(error)) from None


def _audit_json(path: Path) -> dict:
    """One of the audit folder's records, or {} while it isn't written."""
    path = ROOT / path
    if not path.is_file():
        return {}
    return strictly(read_record, path.read_bytes(), path.name)


def _built_revision() -> dict:
    """The sidecar entry the reference build added, or {} before the build."""
    sidecar = _audit_json(REFERENCE_BUILD_DIR / "reference_outputs.csv.meta.json")
    return (sidecar.get("revisions") or [{}])[-1]


BUILT_REVISION = _built_revision()
# How many answers the rulings drop, and how many earlier drops they score again.
# verify_upgrade holds the build to the lists themselves, line for line.
NEW_EXCLUSIONS = len(_audit_json(RULINGS_PATH).get("approved", []))
RETURNED_EXCLUSIONS = len(_audit_json(RULINGS_PATH).get("returned", []))
RELEASE_EXCLUSIONS = BASE_EXCLUSIONS - RETURNED_EXCLUSIONS + NEW_EXCLUSIONS
RELEASE_SCORED = BASE_OUTPUTS - RELEASE_EXCLUSIONS


def changed_cases(revision: dict) -> frozenset[str]:
    """The scored outputs whose reference a build changed: within a cent where the
    engine moved it, by any amount where the rulings correct it. The sidecar also
    lists the ones whose published value a ruling keeps where the engine gives another,
    if only by its last digits. Those didn't change."""
    return frozenset(
        f"us__{item['scenario_id']}__{item['variable']}"
        for item in revision.get("changed", [])
        if "authorities" not in item or item["previous"] != item["regenerated"]
    )


UPGRADED_CASES = changed_cases(BUILT_REVISION)
# Drops whose engine value differs from the value they were decided on.
EXCLUSIONS_RECHECKED = len(BUILT_REVISION.get("excluded_outputs_rechecked", []))

MODELS = {"opus": "claude-opus-5.6", "sonnet": "claude-sonnet-5.6"}
BOARD_MODELS = BASE_MODELS + len(MODELS)
ANNOTATION_FILES = (
    "us_audit_row_annotations.csv",
    "us_case_notes.csv",
    "us_case_reference_explanations.csv",
    "us_adjudications.json",
)
JUDGE_MODEL = "claude-opus-5-5"
# The one system prompt a judge may read: Claude Code 2.1.284's own, which all 96 of
# the base release's judges read (policybench.judge_answer.system_prompt_sha256 of
# their transcripts). Claude Code has changed it before with no change of version. The
# first judge that reads another one stops the judge step. Read that prompt, and put
# its sha256 here only if it asks nothing of a judge that this one doesn't.
JUDGE_SYSTEM_SHA256 = "7b9ee96d7b693a72bffea12ccec5a4658954794834a567738b9193d46e917b13"
# The effort every verdict of the last two releases was judged at
# (docs/gpt63astra/judge_provenance.json, docs/helium/judge_provenance.json).
JUDGE_EFFORT = "xhigh"
# The runner's settings that are this machine's: the login's declared account and
# the Claude Code program. Its others say what is judged and how.
JUDGE_MACHINE = ("AUDIT_ACCOUNT", "AUDIT_CLAUDE_BIN")
# The runner the judge step runs, as it names itself in each verdict's sidecar
# (judge_runner). Every verdict this release judges must have been written by it.
JUDGE_RUNNER = "scripts/run_audit_claude.sh"
# The judge template (policybench.judge_template) this driver renders new
# and re-opened cases on: v2, which drops v1's claim that the reference
# pipeline survived an adversarial review with its real bugs fixed (#210). A
# seed case keeps the version its sidecar records (v1 for the cases judged
# before template v2 was introduced), so the stage's audit mixes versions.
JUDGE_TEMPLATE_VERSION = 2
ADJUDICATIONS = "us_adjudications.json"
# Stage files export binds: the cases a new model re-opened, and the
# wording-only amendments a developer lists for them.
PROMPT_CHANGES = "prompt-changes.json"
AMENDMENTS = "wording-amendments.json"
# The published record of how each new verdict (a case a new model re-opened)
# was judged. Export requires it to describe the staged verdicts and binds its
# bytes in the receipt.
JUDGE_PROVENANCE_PATH = "docs/claude56/judge_provenance.json"
JUDGE_PROVENANCE = ROOT / JUDGE_PROVENANCE_PATH
# The eleven run-folder gates' record (scripts/run_gates_claude56.py), which
# --step run-gates writes from each run folder and the spec. prepare runs the
# gates again and requires this record as committed at HEAD; export requires
# it to pass on the run files INPUT_PINS pins.
RUN_GATES_PATH = "docs/claude56/run_gates.json"
RUN_GATES = ROOT / RUN_GATES_PATH
QUEUED_WORDING_PATH = Path("docs/queued_wording.json")
# The frozen household manifest every run asked (each run's workload).
MANIFEST_PATH = Path("paper/snapshot/20260501/us_scenarios.csv")
# Repository data read by the freeze outside the staged bundle. The freeze reads
# index 2, sweep_timing.json, by position.
REPOSITORY_INPUT_FILES = (
    Path("pyproject.toml"),
    Path("uv.lock"),
    SWEEP_TIMING_PATH,
    SNAPSHOT_MANIFEST,
    Path("app/src/data.versions.json"),
    QUEUED_WORDING_PATH,
    FACTS_PATH,
    SPEC_PATH,
    *(
        AUDIT_FILES[name]
        for name in (
            "rulings",
            "evidence",
            "readings",
            "accepted_readings",
            "alternative_values",
            "defect_check",
            "public_text",
            "final_actions",
            "builder",
            "importer",
            "narratives",
            "values_script",
            "defect_script",
            "checked_reform",
            "reviewed",
            "review_report",
            "review_sent",
            "lock",
            "guessing",
            "state_tables",
        )
    ),
)
# The audit folder's files that only some releases have. The export binds their absence
# too.
OPTIONAL_INPUT_FILES = (HAND_NARRATIVES_PATH, LISTS_SWEEP_PATH, ACCEPTED_CHECK_PATH)
BASE_REPOSITORY_INPUT_FILES = (
    Path("policybench/benchmark_specs.json"),
    Path("policybench/population_weights.json"),
)


def repository_input_hashes(root: Path | None = None) -> dict[str, str | None]:
    """Bind every mutable repository data input, including paper inventory.

    An audit file that this release doesn't need can be absent (OPTIONAL_INPUT_FILES).
    The optional rendered paper can be absent when the shared freezer falls
    back to the existing manifest. Bind absence too, so an added PDF or web
    file cannot change that choice after export.
    """
    root = ROOT if root is None else root
    for path in REPOSITORY_INPUT_FILES:
        require((root / path).is_file(), f"Repository input is missing: {path}")
    files = {str(path): digest(root / path) for path in REPOSITORY_INPUT_FILES}
    for path in OPTIONAL_INPUT_FILES:
        files[str(path)] = digest(root / path) if (root / path).is_file() else None
    paper = Path("app/public/paper")
    pdf = paper / "policybench.pdf"
    files[str(pdf)] = digest(root / pdf) if (root / pdf).is_file() else None
    web = root / paper / "web"
    files[str(paper / "web") + "/"] = "directory" if web.is_dir() else None
    files.update(
        {
            str(path.relative_to(root)): digest(path)
            for path in sorted(web.rglob("*"))
            if path.is_file()
        }
    )
    return files


# The record's keys, and each entry's: every one is checked, against the
# case's verdict, prompt or sidecar, the entries' tally, or the isolated flag.
JUDGE_PROVENANCE_KEYS = frozenset({"note", "counts", "verdicts"})
JUDGE_PROVENANCE_ENTRY_KEYS = frozenset(
    {
        "case_id",
        "group",
        "isolated",
        "judge_account_declared",
        "judge_effort",
        "judge_model_reported",
        "judged_at_utc",
        "judge_template_version",
        "prompt_sha256",
        "verdict_sha256",
    }
)
# The entry fields copied from the verdict's sidecar, an e-mail address in any
# of them withheld as WITHHELD_ADDRESS: the record is public.
JUDGE_SIDECAR_FIELDS = (
    "judge_effort",
    "judge_model_reported",
    "judged_at_utc",
    "judge_account_declared",
    "judge_template_version",
)
WITHHELD_ADDRESS = "<account withheld>"
# The context attachments an isolated judge's transcript may carry: ATTACHMENTS
# in scripts/run_audit_claude.sh, which a test keeps equal to this set.
JUDGE_ATTACHMENTS = frozenset(
    {
        "environment",
        "model",
        "date",
        "session_context",
        "total_tokens_reminder",
        "prompt_snapshot",
        "structured_output",
        "silent_turn_reminder",
    }
)
# The event types an isolated judge's transcript may carry, the types
# isolated transcripts have carried: EVENT_TYPES in
# scripts/run_audit_claude.sh, which a test keeps equal to this set.
JUDGE_EVENT_TYPES = frozenset(
    {
        "queue-operation",
        "user",
        "attachment",
        "atis-latch",
        "last-prompt",
        "assistant",
        "cost-state",
    }
)
# Account data an isolated judge's transcript may not carry outside the judged
# prompt's own user message and the judge's own words: an e-mail address in any
# key or string, or a key that names an account, at any depth. The runner's
# extract_verdict uses the same two patterns.
ACCOUNT_KEY = re.compile(r"email|account|credential|organi[sz]ation|gitstatus", re.I)
EMAIL_ADDRESS = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Claude Code's own nudge to a judge that answered in text, the one user text
# message an isolated judge's transcript may carry besides its prompt:
# PROMPT_NUDGE in scripts/run_audit_claude.sh, which a test keeps equal to this.
JUDGE_PROMPT_NUDGE = (
    "[structured-output-enforce] You MUST call the StructuredOutput tool to "
    "complete this request. Call this tool now."
)
# The audit grounding prepare_audit reads, the same file every release has used.
GROUNDING_SHA256 = "b1e4a9bc74d762f410524a147efcda7d705c3afcfa3dc27f720fa60c54a7b55c"
# The base release's own seed digest and the record of the verdicts it added.
# Together they name every judged case of its audit (published_seed_digest).
BASE_SEED_DIGEST = Path("docs/helium/seed_digest.csv")
BASE_JUDGE_PROVENANCE = Path("docs/helium/judge_provenance.json")
# The stage's copy of the grounding, so every later step can render the audit again.
GROUNDING_COPY = "grounding.csv"
# Where stage.json lists the cases whose grounding row the prompts leave out.
UNGROUNDED = "ungrounded_cases"
INPUT_PINS_PATH = "docs/claude56/input_pins.json"
INPUT_PINS = ROOT / INPUT_PINS_PATH
PINNED_INPUTS = ("predictions.csv", "run_state.json")
KEY = ["scenario_id", "variable"]
SEED_RELEASE_COMMIT = BASE_COMMIT
REFERENCE_EXPLANATIONS = (
    Path("annotations") / RUN_NAME / "us_case_reference_explanations.csv"
)
REWORDED_SINCE_SEED: frozenset[str] = frozenset()
CSV_NAME, META_NAME, EXCLUSIONS_NAME = UPGRADED_REFERENCE_FILES
# A stage's own copy of the installed build.
BUILD_COPY = "reference-build"
CENT = 0.01
# Room for the binary form of a cent, as in the audit folder's importer.
CENT_SLACK = 1e-9


def unwritten_audit_files() -> list[str]:
    """The audit-folder files no build has written yet."""
    return sorted(
        str(AUDIT_FILES[name]) for name, pin in AUDIT_SHA256.items() if pin == UNSET
    )


def require_audit_files() -> None:
    """Every file of the engine upgrade is there, as it was when this script
    started, and is the copy committed at HEAD."""
    missing = unwritten_audit_files()
    require(
        not missing,
        f"the {RELEASE_ENGINE} upgrade isn't built yet: {missing}",
    )
    for name, path in AUDIT_FILES.items():
        require(audit_pin(name) == AUDIT_SHA256[name], f"{path} changed during a step")
        require(
            hashlib.sha256(head_blob(str(path))).hexdigest() == AUDIT_SHA256[name],
            f"{path} differs from its HEAD commit; commit it",
        )


def load_audit_script(name: str):
    """One of the audit folder's scripts as a module, read from its file."""
    path = ROOT / AUDIT_FILES[name]
    require(path.is_file(), f"{AUDIT_FILES[name]} is missing")
    label = f"claude56_{path.stem}"
    if label not in sys.modules:
        spec = importlib.util.spec_from_file_location(label, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[label] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            del sys.modules[label]
            raise
    return sys.modules[label]


def moves_beyond_a_cent(variable: str, before: float, after: float) -> bool:
    """A scored answer's value moved: by more than a cent, or a yes/no flipped."""
    if variable.endswith("_eligible"):
        return before != after
    return not abs(after - before) <= CENT + CENT_SLACK


# --- The runs, the base release and the stage's inputs ------------------------


def verify_base_reference_pins(directory: Path, label: str) -> None:
    """Every reference file in ``directory`` must be the base release's, which has
    no accepted answers."""
    require(
        not (directory / READINGS_NAME).exists(),
        f"{label} {READINGS_NAME} is not {BASE_RELEASE}'s, which has none",
    )
    for name, pin in BASE_REFERENCE_SHA256.items():
        path = directory / name
        require(
            path.is_file() and digest(path) == pin,
            f"{label} {name} is not {BASE_RELEASE}'s",
        )


def verify_reference_pins(directory: Path, label: str) -> None:
    """Every reference file in ``directory`` must be this release's: the audit
    folder's build, its accepted answers included, and the base release's
    scenarios."""
    for name, pin in RELEASE_REFERENCE_SHA256.items():
        path = directory / name
        require(
            path.is_file() and digest(path) == pin,
            f"{label} {name} does not match its pin; install the committed "
            f"{RELEASE_ENGINE} reference build",
        )


def verify_staged_explanations(bundle: Path, *, upgraded: bool = True) -> None:
    """The bundle's reference explanations are the release's exact bytes."""
    path = bundle / "annotations" / REFERENCE_EXPLANATIONS.name
    if upgraded:
        require(
            path.is_file() and digest(path) == upgraded_explanations_sha256(),
            f"staged {REFERENCE_EXPLANATIONS.name} does not match this release's "
            f"explanations ({RELEASE_ENGINE} and {SPEC_PATH}'s wording); run --step "
            "install-references",
        )
        return
    require(
        path.is_file()
        and path.read_bytes() == base_commit_blob(REFERENCE_EXPLANATIONS),
        f"staged {REFERENCE_EXPLANATIONS.name} is not {BASE_RELEASE}'s; "
        "prepare a new stage",
    )


@dataclass(frozen=True)
class NewRun:
    slug: str
    model: str
    run_dir: Path
    predictions: Path
    state: dict


def run_paths(spec: dict | None = None) -> dict[str, Path]:
    """Each new model's run folder, relative to --runs-root, as the spec's run
    block names it: <runs>/<slug>/run, so the freeze's evidence check reads
    the slug and the run folder from it."""
    spec = load_spec() if spec is None else spec
    runs = spec.get("runs")
    require(
        isinstance(runs, dict) and set(runs) == set(MODELS),
        f"{SPEC_PATH} must hold one run block for each of {sorted(MODELS)}",
    )
    paths = {}
    for slug in MODELS:
        path = Path(str(runs[slug].get("run", "")))
        require(
            not path.is_absolute()
            and len(path.parts) == 3
            and path.parts[1:] == (slug, "run")
            and ".." not in path.parts,
            f"{SPEC_PATH}'s {slug} run is {runs[slug].get('run')!r}, not "
            f"<runs>/{slug}/run",
        )
        paths[slug] = path
    return paths


def discover_new_models(runs_root: Path) -> list[NewRun]:
    """Require every named run to be completed and unstopped, as before.

    Each run lives where the spec's run block says (run_paths), since a
    release's board run(s) may live in separate run roots."""
    found = []
    skipped = []
    paths = run_paths()
    for slug, expected in MODELS.items():
        directory = runs_root / paths[slug]
        state_path = directory / "run_state.json"
        if not state_path.is_file():
            skipped.append(f"{slug}: no run_state.json")
            continue
        state = json.loads(state_path.read_text())
        completed, total = state.get("completed"), state.get("total")
        reason = state.get("stopped_reason")
        predictions = directory / "predictions.csv"
        if (
            type(total) is not int
            or type(completed) is not int
            or total <= 0
            or completed != total
            or reason is not None
        ):
            skipped.append(f"{slug}: {completed}/{total}, stopped_reason={reason!r}")
        elif state.get("model") != expected:
            skipped.append(f"{slug}: unexpected model {state.get('model')!r}")
        elif not predictions.is_file():
            skipped.append(f"{slug}: no predictions.csv")
        else:
            found.append(NewRun(slug, expected, directory, predictions, state))
    require(not skipped, "refusing incomplete additions: " + "; ".join(skipped))
    return found


def input_pins_record(runs_root: Path) -> dict:
    """The record --step pin-inputs writes: the sha256 of each new model's
    finished run files, read from the run directory under ``runs_root``."""
    return {
        "note": (
            "The sha256 of each new model's supervised run files as the run "
            "finished, written by scripts/finish_claude56.py --step pin-inputs "
            "from the run directory. prepare copies them into the stage's "
            "inputs/<slug>/; export and the freeze refuse a staged copy that "
            "is not these bytes, and read this file as committed at HEAD."
        ),
        "inputs": {
            run.slug: {
                "run": str(run_paths()[run.slug]),
                "sha256": {name: digest(run.run_dir / name) for name in PINNED_INPUTS},
            }
            for run in discover_new_models(runs_root)
        },
    }


def pin_inputs(args) -> None:
    """Write INPUT_PINS from the finished runs; commit it before prepare.

    The run gates' record must be committed and passing first, and the pins
    must be the run files that record read (verify_run_gate_pins)."""
    committed_run_gates()
    record = input_pins_record(args.runs_root)
    gated = committed_run_gates()["runs"]
    for slug, item in record["inputs"].items():
        require(
            all(
                gated[slug]["files_sha256"].get(name) == pin
                for name, pin in item["sha256"].items()
            ),
            f"{slug}'s run files are not the ones {RUN_GATES_PATH} gated; run "
            "--step run-gates again and commit its record",
        )
    write_json(INPUT_PINS, record)
    print(f"Pinned {', '.join(PINNED_INPUTS)} of {sorted(MODELS)} in {INPUT_PINS_PATH}")


def run_gates_result(runs_root: Path) -> dict:
    """The eleven run-folder gates on every run (run_gates_claude56), on the
    run folders run_paths allows (<runs>/<slug>/run), with the spec's caps held
    to the ruled ones (RULING_CAPS)."""
    from run_gates_claude56 import RULING_CAPS, run_gates

    spec = load_spec()
    run_paths(spec)
    return run_gates(
        spec, dict(MODELS), runs_root, ROOT / MANIFEST_PATH, rulings=RULING_CAPS
    )


def write_run_gates(args) -> None:
    """--step run-gates: write RUN_GATES from the run folders and the spec,
    print each cap's bound, and stop if any gate fails. Commit the record;
    prepare and export read it as committed at HEAD."""
    result = run_gates_result(args.runs_root)
    write_json(RUN_GATES, result["record"])
    for ruling, bound in result["caps"].items():
        print(
            f"cap {ruling}: bound ${bound['bound_usd']:.6f} of ${bound['cap_usd']} "
            f"(runs repriced ${bound['runs_repriced_usd']:.6f}, unknown-cost calls "
            f"at their ceilings ${bound['unknown_calls_at_ceiling_usd']:.6f}, "
            f"outside the runs ${bound['outside_runs_usd']})"
        )
    require(
        not result["failures"],
        "run gates failed:\n" + "\n".join(result["failures"]),
    )
    print(f"All eleven gates passed on {sorted(MODELS)}; commit {RUN_GATES_PATH}")


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def committed_run_gates() -> dict:
    """RUN_GATES as committed at HEAD, passing, on the spec committed at HEAD.

    The working-tree record and spec must be HEAD's, every gate of every run
    and every cap must pass (record_passes), each run's spec block must be
    the one the record names, and the record's caps must be the spec's: the
    same rulings, each with the spec's cap, runs, spend outside the runs and
    verified bound, which must be the ruled caps (RULING_CAPS). The spec may be
    committed again after prepare; an edit of its caps then stops export and
    the freeze here."""
    from run_gates_claude56 import (
        RULING_CAPS,
        block_sha256,
        record_passes,
        ruling_cap_problems,
    )

    blob = head_blob(RUN_GATES_PATH)
    require(
        RUN_GATES.is_file() and RUN_GATES.read_bytes() == blob,
        f"{RUN_GATES_PATH} differs from its HEAD commit; commit it",
    )
    spec_blob = head_blob(SPEC_PATH.as_posix())
    require(
        (ROOT / SPEC_PATH).read_bytes() == spec_blob,
        f"{SPEC_PATH} differs from its HEAD commit; commit it",
    )
    record = json.loads(blob)
    require(
        record_passes(record),
        f"{RUN_GATES_PATH} records a failed run gate; no run may be folded",
    )
    spec = json.loads(spec_blob)
    refuse_marks(spec, str(SPEC_PATH), FACTS)
    require(
        set(record["runs"]) == set(MODELS)
        and all(
            record["runs"][slug].get("spec_block_sha256")
            == block_sha256(spec["runs"][slug])
            and record["runs"][slug].get("model") == model
            for slug, model in MODELS.items()
        ),
        f"{RUN_GATES_PATH} gated other runs or another spec than {SPEC_PATH}",
    )
    caps = spec.get("caps")
    require(
        isinstance(caps, dict)
        and set(record["caps"]) == set(caps)
        and all(
            isinstance(caps[ruling], dict) and record["caps"][ruling].get(key) == value
            for ruling in caps
            for key, value in (
                ("cap_usd", caps[ruling].get("cap_usd")),
                ("models", sorted(caps[ruling].get("models") or [])),
                ("outside_runs_usd", caps[ruling].get("outside_runs_usd")),
                ("verified_bound_usd", caps[ruling].get("verified_bound_usd")),
            )
        ),
        f"{RUN_GATES_PATH} bounded other caps than {SPEC_PATH} holds; run "
        "--step run-gates again and commit its record",
    )
    problems = ruling_cap_problems(caps, RULING_CAPS)
    require(not problems, f"{SPEC_PATH}'s caps are not the ruled ones: {problems}")
    return record


def verify_run_gates(runs_root: Path) -> None:
    """prepare: the gates pass again on the run folders, and their record is
    the committed one, byte for byte once canonical."""
    record = committed_run_gates()
    result = run_gates_result(runs_root)
    require(
        not result["failures"],
        "run gates failed:\n" + "\n".join(result["failures"]),
    )
    require(
        canonical(result["record"]) == canonical(record),
        f"the run folders no longer give the record {RUN_GATES_PATH} commits; "
        "run --step run-gates and review what changed",
    )


def verify_run_gate_pins() -> None:
    """export: the committed run-gate record passes, and the run files it
    gated are the ones INPUT_PINS pins (and so the stage's inputs/<slug>/)."""
    gated = committed_run_gates()["runs"]
    for slug, pins in committed_input_pins().items():
        require(
            all(
                gated[slug]["files_sha256"].get(name) == pin
                for name, pin in pins.items()
            ),
            f"{INPUT_PINS_PATH} pins {slug} run files {RUN_GATES_PATH} did not gate",
        )


def head_blob(path: str) -> bytes:
    """A repository file as committed at HEAD, never the working tree's copy,
    which could be edited together with the stage it pins.

    A rehearsal reads the working tree, so it needs no commit; nothing it writes
    can become a release.
    """
    if FACTS.rehearsal:
        found = ROOT / path
        require(found.is_file(), f"{path} is missing")
        return found.read_bytes()
    result = git_output("show", f"HEAD:{path}")
    require(
        result.returncode == 0,
        f"{path} is not committed at HEAD; commit it: {result.stderr.decode().strip()}",
    )
    return result.stdout


def committed_input_pins() -> dict[str, dict[str, str]]:
    """Each new model's pinned run-file sha256, as committed at HEAD.

    The working-tree file must be HEAD's too, so pins written and not yet
    committed are refused rather than silently ignored.
    """
    blob = head_blob(INPUT_PINS_PATH)
    require(
        INPUT_PINS.is_file() and INPUT_PINS.read_bytes() == blob,
        f"{INPUT_PINS_PATH} differs from its HEAD commit; commit it",
    )
    record = json.loads(blob)
    inputs = record.get("inputs") if isinstance(record, dict) else None
    require(
        isinstance(inputs, dict)
        and set(inputs) == set(MODELS)
        and all(
            isinstance(item, dict)
            and isinstance(item.get("sha256"), dict)
            and set(item["sha256"]) == set(PINNED_INPUTS)
            for item in inputs.values()
        ),
        f"{INPUT_PINS_PATH} does not pin {list(PINNED_INPUTS)} for {sorted(MODELS)}",
    )
    return {slug: item["sha256"] for slug, item in inputs.items()}


def verify_input_pins(stage: Path) -> None:
    """The stage's copies of each new model's run files are the pinned bytes."""
    for slug, pins in committed_input_pins().items():
        for name, pin in pins.items():
            path = stage / "inputs" / slug / name
            require(
                path.is_file() and digest(path) == pin,
                f"staged inputs/{slug}/{name} is not the run file "
                f"{INPUT_PINS_PATH} pins; prepare a new stage from the pinned run",
            )


def verify_prepared_inputs(stage: Path) -> None:
    """The prepare-time hashes in stage.json and model-provenance.json hold.

    stage.json records every file prepare copied or folded (each new model's
    run files, the bundle's predictions and references) and the accepted answers
    install-references adds; model-provenance.json records each new model's
    predictions sha256 and treatment fingerprint.
    """
    receipt = json.loads((stage / "stage.json").read_text())
    files = receipt.get("files") if isinstance(receipt, dict) else None
    require(isinstance(files, dict), "stage.json records no prepared files")
    us = Path("publish") / RUN_NAME / "us"
    expected = {str(us / name) for name in (*REFERENCE_FILES, "predictions.csv")}
    if "references_installed" in receipt:
        expected.add(str(us / READINGS_NAME))
    expected |= {
        str(Path("inputs") / slug / name) for slug in MODELS for name in PINNED_INPUTS
    }
    require(
        expected <= set(files),
        f"stage.json does not record {sorted(expected - set(files))}",
    )
    for name, pin in files.items():
        path = (stage / name).resolve()
        require(
            path.is_relative_to(stage.resolve())
            and path.is_file()
            and digest(path) == pin,
            f"staged input changed since prepare: {name}",
        )
    provenance = json.loads((stage / "model-provenance.json").read_text())
    require(
        isinstance(provenance, dict) and set(provenance) == set(MODELS.values()),
        f"model-provenance.json does not describe exactly {sorted(MODELS.values())}",
    )
    for slug, model in MODELS.items():
        inputs = stage / "inputs" / slug
        state = json.loads((inputs / "run_state.json").read_text())
        entry = provenance[model]
        fingerprint = state.get("treatment_fingerprint")
        require(
            isinstance(entry, dict)
            and entry.get("predictions_sha256") == digest(inputs / "predictions.csv")
            and entry.get("treatment_fingerprint") == fingerprint,
            f"model-provenance.json disagrees with the staged run of {model}",
        )


def require_combined_predictions(bundle: Path, *, require_file: bool = True) -> None:
    """Every release consumer reads the bound combined CSV without alternatives."""
    candidates = set(bundle.rglob("by_model"))
    candidates.add(bundle / "us/by_model")
    shadows = sorted(
        str(path.relative_to(bundle))
        for path in candidates
        if path.exists() or path.is_symlink()
    )
    require(not shadows, f"by_model would shadow combined predictions: {shadows}")
    if require_file:
        require(
            (bundle / "us/predictions.csv").is_file(),
            "missing combined predictions.csv",
        )


def load_combined_predictions(country_dir: Path):
    """Read only the bound CSV; reject shadows introduced during audit reads."""
    object_pandas()

    from policybench.full_run_export import PREDICTION_KEY_DTYPES

    require_combined_predictions(country_dir.parent)
    predictions = read_csv(
        country_dir / "predictions.csv", dtype=PREDICTION_KEY_DTYPES, low_memory=False
    )
    require_combined_predictions(country_dir.parent)
    return predictions


def new_model_row_differences(stage: Path, limit: int = 5) -> list[str]:
    """Where a new model's rows in the bundle's predictions are not its run's.

    Every column of the staged run file (inputs/<slug>/predictions.csv, which
    verify_input_pins pins) is compared cell by cell, as text, keyed by
    scenario and variable: the answers and also the cost, token and latency
    columns the payload's costUsd, totalTokens and latencySeconds come from.
    No column is exempt. prepare_inputs copies the run file, and fold_board
    reads it with read_csv and writes its concat with the base by to_csv.
    restore_run_row_text restores every source cell after that fold, including
    integer call counts that a concat with empty incumbent cells promotes to
    floats. A bundle column the run lacks must be empty on the new model's
    rows.
    """
    pd = object_pandas()

    text = {"dtype": str, "keep_default_na": False}
    us = stage / "publish" / RUN_NAME / "us" / "predictions.csv"
    header = list(pd.read_csv(us, nrows=0, **text).columns)
    if "model" not in header:
        return [f"{us.name} has no model column"]
    parts: dict[str, list] = {}
    for chunk in read_csv(us, chunksize=100_000, **text):
        for model in MODELS.values():
            rows = chunk[chunk["model"] == model]
            if len(rows):
                parts.setdefault(model, []).append(rows)
    found = []
    for slug, model in MODELS.items():
        source = read_csv(stage / "inputs" / slug / "predictions.csv", **text)
        folded = (
            pd.concat(parts[model]) if model in parts else pd.DataFrame(columns=header)
        )
        missing = [column for column in source.columns if column not in header]
        if missing or not set(KEY) <= set(source.columns):
            found.append(f"{model}: run columns {missing or KEY} not in the bundle")
            continue
        run = source.sort_values(KEY, kind="stable").reset_index(drop=True)
        board = folded.sort_values(KEY, kind="stable").reset_index(drop=True)
        if (
            run.duplicated(KEY).any()
            or len(run) != len(board)
            or not run[KEY].equals(board[KEY])
        ):
            found.append(
                f"{model}: the bundle holds {len(board)} rows; the run has "
                f"{len(run)} scenario and variable keys"
            )
            continue
        for column in header:
            if column in run.columns:
                differ = run[column] != board[column]
                what = "differs from the run"
            else:
                differ = board[column] != ""
                what = "is filled, and the run has no such column"
            if differ.any():
                first = board.loc[differ.idxmax(), KEY]
                found.append(
                    f"{model} {column} {what} on {int(differ.sum())} rows "
                    f"(first {'__'.join(first)})"
                )
    return found[:limit]


def verify_new_model_inputs(stage: Path) -> None:
    """Each new model's staged inputs are its pinned run, as prepare folded it.

    Its staged run files are the bytes INPUT_PINS (committed at HEAD) records,
    the prepare-time hashes in stage.json and model-provenance.json still
    hold, and its rows in the bundle's predictions are its run file's, every
    column, so its published cost, tokens and latency are the run's.
    """
    verify_input_pins(stage)
    verify_prepared_inputs(stage)
    object_pandas()

    for slug, model in MODELS.items():
        frame = read_csv(stage / "inputs" / slug / "predictions.csv")
        verify_call_provenance(frame, model)
        verify_usage(frame, model)
    differ = new_model_row_differences(stage)
    require(
        not differ,
        f"{sorted(MODELS.values())} rows in the bundle's predictions are not the "
        f"pinned run's: {differ}; prepare a new stage",
    )


def verify_call_provenance(frame, model: str) -> None:
    """Require the live/cache disclosure written by the post-#231 runner.

    Counts describe the request group and repeat across its rows. Times are
    each row's apportioned share, including only the successful attempt.
    The published elapsed_seconds keeps cache lookup time, as #228 states.
    """
    import numpy as np

    pd = object_pandas()

    names = ("live_calls", "cache_hit_calls", "live_elapsed_seconds", "elapsed_seconds")
    require(set(names) <= set(frame.columns), f"missing call provenance: {model}")
    values = {name: pd.to_numeric(frame[name], errors="coerce") for name in names}
    require(
        all(
            np.isfinite(value).all() and (value >= 0).all() for value in values.values()
        ),
        f"invalid call provenance: {model}",
    )
    live, replay = values["live_calls"], values["cache_hit_calls"]
    require(
        (live == np.floor(live)).all()
        and (replay == np.floor(replay)).all()
        and ((live + replay) > 0).all()
        and (values["live_elapsed_seconds"] <= values["elapsed_seconds"] + 1e-9).all()
        and ((live > 0) | (values["live_elapsed_seconds"] == 0)).all(),
        f"inconsistent call provenance: {model}",
    )


def verify_usage(frame, model: str) -> None:
    """Keep #230's missing-usage rule while accepting actual recorded costs."""
    import numpy as np

    pd = object_pandas()

    for name in ("estimated_cost_usd", "total_tokens"):
        require(name in frame, f"missing {name}: {model}")
        present = frame[name].notna()
        numbers = pd.to_numeric(frame[name], errors="coerce")
        require(
            (np.isfinite(numbers[present]) & (numbers[present] >= 0)).all(),
            f"invalid {name}: {model}",
        )


def verify_no_cache_replays(stage: Path) -> None:
    """No staged row may come from a response cache replay."""
    pd = object_pandas()

    for slug, model in MODELS.items():
        frame = read_csv(stage / "inputs" / slug / "predictions.csv")
        require("cache_hit_calls" in frame, f"missing call provenance: {model}")
        hits = pd.to_numeric(frame["cache_hit_calls"], errors="coerce")
        replayed = int((hits != 0).sum())
        require(
            replayed == 0,
            f"{model}'s staged run counts cache replays on {replayed} rows",
        )


def verify_engine_pins(engine: str, root: Path | None = None) -> None:
    """Hold both dependency declarations and the lock's package to the build.

    The release's own commit updates the pin and the lock. This check performs
    no package installation and leaves the test interpreter alone.
    """
    import tomllib

    root = ROOT if root is None else root
    version = engine.removeprefix("policyengine-us ")
    project = tomllib.loads((root / "pyproject.toml").read_text())
    pins = [
        p for p in project["project"]["dependencies"] if p.startswith("policyengine-us")
    ]
    require(
        pins == [f"policyengine-us=={version}"],
        f"pyproject policyengine-us pin disagrees with installed engine {engine}",
    )
    lock = tomllib.loads((root / "uv.lock").read_text())
    packages = [p for p in lock["package"] if p["name"] == "policyengine-us"]
    declarations = [
        d
        for p in lock["package"]
        for d in p.get("metadata", {}).get("requires-dist", [])
        if d.get("name") == "policyengine-us"
    ]
    require(
        len(packages) == 1
        and packages[0].get("version") == version
        and declarations
        and all(d.get("specifier") == f"=={version}" for d in declarations),
        f"uv.lock policyengine-us pin disagrees with installed engine {engine}",
    )


def restore_run_row_text(path: Path, runs: list[NewRun]) -> None:
    """Write new-model cells from their pinned source after pandas folding.

    Concatenating integer call counts with legacy empty cells promotes them
    to floats. The immutable run supplies the exact CSV text for every cell;
    the fold still has to supply exactly its model and output keys.
    """
    import csv

    csv.field_size_limit(sys.maxsize)
    source = {}
    for run in runs:
        with run.predictions.open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        keyed = {(row["scenario_id"], row["variable"]): row for row in rows}
        require(len(keyed) == len(rows), f"duplicate source keys: {run.model}")
        source[run.model] = keyed
    seen = {model: set() for model in source}
    pending = path.with_name(path.name + ".restoring")
    try:
        with path.open(newline="") as stream, pending.open("w", newline="") as out:
            reader = csv.DictReader(stream)
            header = reader.fieldnames
            require(header is not None, "folded predictions lack a header")
            writer = csv.DictWriter(
                out, fieldnames=header, lineterminator="\n", quoting=csv.QUOTE_ALL
            )
            writer.writeheader()
            for row in reader:
                model = row["model"]
                if model in source:
                    key = row["scenario_id"], row["variable"]
                    require(
                        key in source[model] and key not in seen[model],
                        f"fold changed output keys: {model}",
                    )
                    original = source[model][key]
                    require(
                        set(original) <= set(header), f"fold lost run columns: {model}"
                    )
                    row = {name: original.get(name, "") for name in header}
                    seen[model].add(key)
                writer.writerow(row)
        require(
            all(seen[model] == set(rows) for model, rows in source.items()),
            "fold lost new-model outputs",
        )
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def require_release_stage(receipt) -> None:
    """A stage.json that may become a release: prepare records both preview flags,
    ``early`` (a fold and export without paid judging) and ``partial`` (a cohort of
    households), and each must be the boolean False. A flag that is True, missing
    or anything else stops the step. ``rehearsal`` must say what release.json says,
    so a stage prepared on stand-in facts can't be finished on real ones, and the
    base must be the one release.json names."""
    flags = (
        {name: receipt.get(name, "missing") for name in ("early", "partial")}
        if isinstance(receipt, dict)
        else {"stage.json": type(receipt).__name__}
    )
    require(
        isinstance(receipt, dict) and all(value is False for value in flags.values()),
        f"early/partial stage cannot become a release ({flags}); prepare fresh "
        "full inputs",
    )
    require(
        receipt.get("rehearsal") is FACTS.rehearsal,
        f"the stage records rehearsal {receipt.get('rehearsal', 'missing')!r} and "
        f"{FACTS_PATH} says {FACTS.rehearsal}; prepare a new stage",
    )
    base = {"base_tag": BASE_TAG, "base_commit": BASE_COMMIT}
    prepared_on = {name: receipt.get(name, "missing") for name in base}
    require(
        prepared_on == base,
        f"the stage was prepared on another base release: {prepared_on}, and "
        f"{FACTS_PATH} names {base}; prepare a new stage",
    )


def validate_stage_path(stage: Path, sources: list[Path]) -> None:
    """Allow only scratch outputs, disjoint from every read-only source."""
    stage = stage.resolve()
    scratch = (ROOT / "results/local").resolve()
    require(scratch in stage.parents, f"stage-dir must be below {scratch}")
    for source in sources:
        source = source.resolve()
        require(
            source != stage
            and source not in stage.parents
            and stage not in source.parents,
            f"stage-dir overlaps input: {source}",
        )
    if stage.exists():
        require(
            not any(p.is_symlink() for p in stage.rglob("*")), "symlink in stage-dir"
        )


def validate_keys(frame, reference, model: str) -> None:
    """Row count alone cannot detect substituted or missing output keys."""
    require(set(frame.model) == {model}, f"unexpected model rows for {model}")
    require(not frame.duplicated(KEY).any(), f"duplicate prediction keys: {model}")
    expected = set(reference[KEY].itertuples(index=False, name=None))
    actual = set(frame[KEY].itertuples(index=False, name=None))
    require(actual == expected, f"prediction keys differ from reference: {model}")


def live_pointer() -> dict:
    """The committed dashboard pointer (the base release until the freeze)."""
    return json.loads((ROOT / "app/src/data.artifact.json").read_text())


def checked_base_payload(live: dict) -> dict:
    """The base release's payload: its bytes as published, and every model."""
    raw = json.dumps(live).encode()
    require(
        len(raw) == BASE_BYTES and hashlib.sha256(raw).hexdigest() == BASE_SHA256,
        "base payload SHA256 mismatch",
    )
    require(
        len(live["countries"]["us"]["modelStats"]) == BASE_MODELS,
        f"base must have {BASE_MODELS} models",
    )
    return live


def resolve_base(args):
    """Pin the live payload and its committed predictions/reference bundle."""
    object_pandas()
    verify_base_reference_pins(SNAPSHOT, "committed reference")
    pointer = live_pointer()
    require(
        pointer["tag"] == BASE_TAG and pointer["sha256"] == BASE_SHA256,
        "base pointer changed; review the base before staging",
    )
    opener = gzip.open if args.base_payload.suffix == ".gz" else open
    with opener(args.base_payload, "rb") as stream:
        live = json.loads(stream.read())
    if "countries" not in live:
        # The compact snapshot freezes the country payload without its wrapper.
        live = {"countries": {"us": live}}
    checked_base_payload(live)

    # An explicit alternative is allowed only if it has identical CSV bytes.
    def csv_digest(path):
        opener = gzip.open if path.suffix == ".gz" else open
        h = hashlib.sha256()
        with opener(path, "rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(block)
        return h.hexdigest()

    verify_base_predictions(SNAPSHOT)
    if args.base_predictions.resolve() != (SNAPSHOT / "predictions.csv.gz").resolve():
        require(
            csv_digest(args.base_predictions)
            == csv_digest(SNAPSHOT / "predictions.csv.gz"),
            f"base predictions differ from {BASE_RELEASE}'s committed snapshot",
        )
    print("Reading pinned base predictions", flush=True)
    # A partial preview does not need the incumbents' raw provider responses.
    # Their full original CSV remains hash-pinned and untouched in the snapshot.
    usecols = (lambda column: column != "raw_response") if args.partial else None
    base = read_csv(args.base_predictions, low_memory=True, usecols=usecols)
    from policybench.reference_exclusions import (
        load_reference_exclusions,
        read_reference_csv,
        split_reference,
    )

    exclusions = load_reference_exclusions(SNAPSHOT)
    reference = read_reference_csv(SNAPSHOT / "reference_outputs.csv", exclusions)
    require(
        len(reference) == BASE_OUTPUTS and reference.scenario_id.nunique() == 100,
        "unexpected reference universe",
    )
    require(
        base.model.nunique() == BASE_MODELS,
        f"base predictions must have {BASE_MODELS} models",
    )
    for model, frame in base.groupby("model"):
        validate_keys(frame, reference, model)
    require(
        len(exclusions) == BASE_EXCLUSIONS, f"expected {BASE_EXCLUSIONS} exclusions"
    )
    require(
        len(split_reference(reference, exclusions)[0]) == BASE_SCORED,
        f"expected {BASE_SCORED} scored outputs",
    )
    return base, reference, live


def verify_base_predictions(snapshot: Path) -> None:
    """The snapshot's predictions are the base release's.

    The pin is that release's own: the snapshot manifest as committed at
    BASE_COMMIT. The working tree's manifest could be edited together with
    the predictions it pins.
    """
    require(
        digest(snapshot / "predictions.csv.gz") == BASE.predictions_sha256,
        f"committed base predictions fail {BASE_RELEASE}'s manifest hash",
    )


def base_payload_from_commit() -> dict:
    """The base release's payload, read from BASE_COMMIT and checked."""
    blob = base_commit_blob((SNAPSHOT / "data.json.gz").relative_to(ROOT))
    return checked_base_payload(
        {"countries": {"us": json.loads(gzip.decompress(blob))}}
    )


def base_adjudication_record() -> dict:
    """The base release's adjudication record file, read from BASE_COMMIT.

    The working-tree copy is not a baseline: the freeze overwrites it, and a
    freeze that stops partway would leave the staged record in its place.
    """
    path = Path("annotations") / RUN_NAME / ADJUDICATIONS
    return json.loads(base_commit_blob(path))


def base_adjudications() -> list[dict]:
    """The base release's adjudication entries, read from BASE_COMMIT."""
    from policybench.adjudications import parse_adjudications

    path = Path("annotations") / RUN_NAME / ADJUDICATIONS
    return parse_adjudications(base_adjudication_record(), f"{BASE_COMMIT[:12]}:{path}")


def carried_adjudications() -> list[dict]:
    """The base release's decisions that still stand, in its order.

    A decision was made against one reference value. Where the output returns to
    scoring, takes any of several accepted answers or gets a corrected reference, its
    decision leaves the record and its case is judged again.
    """
    rescored = rescored_outputs()
    return [entry for entry in base_adjudications() if spec_key(entry) not in rescored]


def departed_decisions() -> int:
    """How many decisions the base release's record holds, on answers and on drops
    nobody missed, that this release takes out (carried_adjudications)."""
    record, rescored = base_adjudication_record(), rescored_outputs()
    held = [*record["adjudications"], *record.get("exclusion_decisions", [])]
    return sum(spec_key(entry) in rescored for entry in held)


# --- The spec, and the decisions this release makes --------------------------

# The keys docs/claude56/spec.json may hold. Any other key is refused rather than
# ignored: the release's tag, day, engine and base live in release.json alone, and
# the drops in the audit folder's rulings.json.
SPEC_KEYS = frozenset(
    {
        "note",
        "rulings",
        # The run gates' expected figures and spending caps.
        "runs",
        "caps",
        # The ruled drops: where they are, the day of the wave that records them,
        # the day their entries were written, and the drops that replace a
        # recorded decision.
        "ruled_exclusions",
        "ruled_decided_on",
        "ruled_adjudications_written_on",
        "restated_adjudications",
        # Decisions on re-opened cases whose verdict can't stand as it is.
        "triage_adjudications",
        "triage_decided_on",
        "triage_adjudications_written_on",
        # Reference explanations this release corrects.
        "wording",
        # Answers to a judge's new question about a decision that still stands.
        "resolutions",
    }
)
SPEC_LISTS = (
    "restated_adjudications",
    "triage_adjudications",
    "wording",
    "resolutions",
)
# The stage's record of the verdicts behind each restated decision.
RESTATED = "restated-adjudications.json"


def with_spec_defaults(spec: dict) -> dict:
    """The spec with each optional field it leaves out: the drops are
    rulings.json's, and every list is empty."""
    empty = {name: [] for name in SPEC_LISTS}
    return {"ruled_exclusions": str(RULINGS_PATH), **empty, **spec}


def load_spec() -> dict:
    """docs/claude56/spec.json with its optional fields filled in, refused if it
    holds a key outside SPEC_KEYS or, outside a rehearsal, any made-up or unwritten
    text."""
    spec = strictly(read_record, (ROOT / SPEC_PATH).read_bytes(), SPEC_PATH)
    require(isinstance(spec, dict), f"{SPEC_PATH} is not a JSON object")
    refuse_marks(spec, str(SPEC_PATH), FACTS)
    stray = sorted(set(spec) - SPEC_KEYS)
    require(
        not stray,
        f"{SPEC_PATH} holds keys this release does not read: {stray}; the tag, "
        f"day, engine and base are {FACTS_PATH}'s",
    )
    spec = with_spec_defaults(spec)
    require(
        all(isinstance(spec[name], list) for name in SPEC_LISTS),
        f"{SPEC_PATH}: {list(SPEC_LISTS)} must be lists",
    )
    require(
        spec["ruled_exclusions"] == str(RULINGS_PATH),
        f"{SPEC_PATH} takes its drops from {spec['ruled_exclusions']!r}, not "
        f"{RULINGS_PATH}",
    )
    return spec


def spec_key(item: dict) -> tuple[str, str]:
    return item["scenario_id"], item["variable"]


def outputs_by_key(
    items: list,
    fields: frozenset[str],
    label: str,
    optional: frozenset[str] = frozenset(),
) -> dict:
    """A spec list's items by output, each with exactly ``fields`` and any of
    ``optional``, none twice."""
    require(
        all(
            isinstance(item, dict) and set(item) - optional == fields for item in items
        ),
        f"{SPEC_PATH}'s {label} must be items with {sorted(fields)}",
    )
    found = {spec_key(item): item for item in items}
    require(
        len(found) == len(items),
        f"{SPEC_PATH}'s {label} names an output more than once",
    )
    return found


def unwritten(text) -> bool:
    """Whether a text is missing or still a person's to write."""
    return (
        not isinstance(text, str)
        or not text.strip()
        or PLACEHOLDER.search(text) is not None
    )


def base_exclusion_record() -> dict:
    """The base release's exclusion record, read from BASE_COMMIT and pinned."""
    blob = base_commit_blob((SNAPSHOT / "reference_exclusions.json").relative_to(ROOT))
    require(
        hashlib.sha256(blob).hexdigest()
        == BASE_REFERENCE_SHA256["reference_exclusions.json"],
        f"{BASE_RELEASE}'s exclusion record does not match its pin",
    )
    return json.loads(blob)


# Why a ruling scores a dropped output again: the readings record lists its accepted
# answers, a correction gives its reference, or the question's own text settles it at
# the base release's value.
BY_READINGS, BY_CORRECTION, BY_TEXT = "readings", "corrected", "settled"
RETURN_KEYS = frozenset({"scenario_id", "variable", "decision", "because"})
# The amounts that a correction's source follows from, with the engine's own value
# (reference_source). One that isn't the engine's also gives that value (engine_value).
SORTED_BY = (
    "with_cents",
    "on_whole_dollars",
    "engine_with_cents",
    "engine_on_whole_dollars",
)
CORRECTION_KEYS = frozenset(
    {
        "scenario_id",
        "variable",
        "decision",
        "old",
        "new",
        "source",
        "cause",
        "basis",
        "authorities",
        *SORTED_BY,
    }
)


def pinned_audit_file(name: str, pin: str) -> Path:
    """One of the audit folder's files, still at the bytes this script started on."""
    path = ROOT / AUDIT_FILES[name]
    require(
        path.is_file() and digest(path) == pin,
        f"{AUDIT_FILES[name]} does not match its pin",
    )
    return path


def release_rulings() -> dict:
    """rulings.json, at the bytes this script started on. One that doesn't put the
    exclusion record's new rule in words stops here."""
    path = pinned_audit_file("rulings", AUDIT_SHA256["rulings"])
    rulings = strictly(read_record, path.read_bytes(), path.name)
    require(
        isinstance(rulings, dict) and not unwritten(rulings.get("rule")),
        f"{RULINGS_PATH} needs a rule: the exclusion record's new one, in words. "
        f"{BASE_RELEASE}'s drops an answer that this release scores against several "
        "accepted ones",
    )
    return rulings


def ruled_items(
    name: str, fields: frozenset[str], optional: frozenset[str] = frozenset()
) -> dict[tuple[str, str], dict]:
    """One of rulings.json's lists by output: each item with exactly ``fields`` and
    any of ``optional``, sorted, none twice, and under a ruling the file holds."""
    rulings = release_rulings()
    items = rulings.get(name)
    require(
        isinstance(items, list)
        and all(
            isinstance(item, dict) and set(item) - optional == fields for item in items
        ),
        f"{RULINGS_PATH}'s {name} must be items with {sorted(fields)}",
    )
    found = {spec_key(item): item for item in items}
    require(
        [spec_key(item) for item in items] == sorted(found),
        f"{RULINGS_PATH}'s {name} must be sorted and name each output once",
    )
    unruled = sorted(
        key for key, item in found.items() if item["decision"] not in rulings["rulings"]
    )
    require(not unruled, f"{RULINGS_PATH}'s {name} gives no ruling for {unruled}")
    return found


def accepted_readings() -> list[dict]:
    """The households whose questions this release scores against several accepted
    answers, from the build's own record. A record that lists none stops here, as it
    does in the package's reader, which every later step scores with."""
    from policybench.reference_readings import (
        ReferenceReadingError,
        load_reference_readings,
    )

    path = pinned_audit_file(READINGS_NAME, RELEASE_REFERENCE_SHA256[READINGS_NAME])
    try:
        return load_reference_readings(path)
    except ReferenceReadingError as error:
        raise SystemExit(f"the accepted answers can't be read: {error}") from None


def accepted_answers_engines() -> dict:
    """The engine that the accepted answers were worked out with, as their record says,
    and where the references come from another one, the run that gave the same results
    there (policybench/accepted_engines.py). No sweep recomputes the answers beyond the
    references, so nothing else would show that they come from another engine."""
    path = pinned_audit_file(READINGS_NAME, RELEASE_REFERENCE_SHA256[READINGS_NAME])
    try:
        return accepted_engines(
            ROOT / REFERENCE_BUILD_DIR.parent,
            path.read_bytes(),
            RELEASE_ENGINE,
            rehearsal=FACTS.rehearsal,
        )
    except (AcceptedEnginesError, RecordError) as error:
        raise SystemExit(f"{AUDIT_FILES[READINGS_NAME]}: {error}") from None


def readings_outputs() -> set[tuple[str, str]]:
    """The outputs that take any of several accepted answers."""
    return {
        (entry["scenario_id"], variable)
        for entry in accepted_readings()
        for variable in entry["outputs"]
    }


def corrected_references() -> dict[tuple[str, str], dict]:
    """The references the rulings correct, by output, each with its old and new
    value, where the new one comes from and what it rests on.

    A correction changes its reference, by less than a cent where the approved amount
    isn't the engine's own to the last digit. It can also keep the published value,
    where the engine now gives another amount or other last digits
    (verify_corrections). The source is the one that the item's amounts give, and the
    whole dollars alone have their cause."""
    found = ruled_items("corrected", CORRECTION_KEYS, frozenset({"engine_value"}))
    before = base_reference_values() if found else {}

    def fits(key: tuple[str, str], item: dict) -> bool:
        numbers = [item["old"], item["new"], *(item[name] for name in SORTED_BY)]
        numbers += [item["engine_value"]] if "engine_value" in item else []
        laws = item["authorities"]

        def sourced() -> bool:
            # The engine's own value isn't in the item. verify_corrections has it.
            if item["source"] == FROM_ENGINE:
                return True
            return source_by_amounts(key, item, item["engine_value"]) == item["source"]

        return (
            all(type(n) in (int, float) and math.isfinite(n) for n in numbers)
            and item["old"] == before.get(key)
            and item["source"] in SOURCES
            and ("engine_value" in item) is (item["source"] != FROM_ENGINE)
            and (item["cause"] == WHOLE_DOLLARS_CAUSE)
            is (item["source"] == FROM_WHOLE_DOLLARS)
            and sourced()
            and isinstance(laws, list)
            and bool(laws)
            and not any(map(unwritten, [item["cause"], item["basis"], *laws]))
        )

    wrong = sorted(key for key, item in found.items() if not fits(key, item))
    require(
        not wrong,
        f"{RULINGS_PATH} corrects {wrong} without {BASE_RELEASE}'s own value, a new "
        "one (or that same value, where the engine gives another), the source that its "
        "amounts give, its cause, its basis or its authorities",
    )
    return found


def source_by_amounts(key: tuple[str, str], item: dict, engine: float) -> str | None:
    """Where a correction's amounts say its reference comes from, if the engine's own
    run gives ``engine``, or None where they name no source."""
    try:
        return reference_source(
            key[1], item["new"], engine, *(item[name] for name in SORTED_BY)
        )
    except ValueError:
        return None


def returned_exclusions() -> dict[tuple[str, str], dict]:
    """The outputs an earlier release dropped and this one scores again, by output,
    each with its ruling and why it returns."""
    found = ruled_items("returned", RETURN_KEYS)
    if not found:
        return {}
    before = {spec_key(item) for item in base_exclusion_record()["exclusions"]}
    stray = sorted(found.keys() - before)
    require(not stray, f"{RULINGS_PATH} returns outputs {BASE_RELEASE} scores: {stray}")
    listed, corrected = readings_outputs(), corrected_references()
    wrong = sorted(
        key
        for key, item in found.items()
        if item["because"]
        not in (
            [BY_READINGS] * (key in listed) + [BY_CORRECTION] * (key in corrected)
            or [BY_TEXT]
        )
    )
    require(
        not wrong,
        f"{RULINGS_PATH} returns {wrong} for another reason than the accepted answers "
        "and the corrections give",
    )
    return found


def rescored_outputs() -> set[tuple[str, str]]:
    """The outputs this release scores in another way than the base release: the
    returned ones, those with accepted answers and those with a corrected reference.
    A decision or a verdict of the base release on one doesn't carry over."""
    return {*returned_exclusions(), *readings_outputs(), *corrected_references()}


def release_exclusion_record() -> dict:
    """This release's exclusion record: the base release's records, unchanged and in
    order, less exactly the returned ones and with exactly the approved drops.

    The audit folder's own check (board_exclusions.release_drops) compares the
    built record with rulings.json and refuses a missing, extra, repeated, stale
    or substituted drop, whatever its reason.
    """
    path = pinned_audit_file(EXCLUSIONS_NAME, RELEASE_REFERENCE_SHA256[EXCLUSIONS_NAME])
    record, base = json.loads(path.read_text()), base_exclusion_record()
    added = load_audit_script("importer").release_drops(
        record["exclusions"], base["exclusions"], FACTS
    )
    returned, new = returned_exclusions(), {spec_key(item) for item in added}
    require(
        len(added) == NEW_EXCLUSIONS
        and len(returned) == RETURNED_EXCLUSIONS
        and len(record["exclusions"]) == RELEASE_EXCLUSIONS,
        f"the build drops {len(added)} answers and the rulings {NEW_EXCLUSIONS}; it "
        f"lists {len(record['exclusions'])} in all, and should list "
        f"{RELEASE_EXCLUSIONS}",
    )
    require(
        [item for item in record["exclusions"] if spec_key(item) not in new]
        == [item for item in base["exclusions"] if spec_key(item) not in returned],
        f"the build's earlier records are not {BASE_RELEASE}'s, less the returned ones",
    )
    rule = release_rulings()["rule"]
    require(
        rule.split() != base["rule"].split(),
        f"{RULINGS_PATH}'s rule is {BASE_RELEASE}'s, which drops answers that this "
        "release scores against several accepted ones",
    )
    require(
        set(record) == set(base)
        and record["rule"] == rule
        and all(
            record[name] == base[name]
            for name in base
            if name not in ("exclusions", "derivation", "rule")
        )
        and record["derivation"].startswith(base["derivation"])
        and record["derivation"] != base["derivation"],
        f"the {RELEASE_ENGINE} build changes more of {BASE_RELEASE}'s exclusion "
        "record than its list, its approved rule and the end of its derivation",
    )
    return record


@lru_cache(maxsize=1)
def _ruled_exclusions(_pins: tuple[str, ...]) -> tuple[dict, ...]:
    before = {spec_key(item) for item in base_exclusion_record()["exclusions"]}
    return tuple(
        item
        for item in release_exclusion_record()["exclusions"]
        if spec_key(item) not in before
    )


def ruled_exclusions() -> list[dict]:
    """The records of the answers this release drops, once they are exactly the
    approved ones. Each names its reason (reason_code), its ruling (decision) and
    the ruling's day (decided_on)."""
    names = (EXCLUSIONS_NAME, READINGS_NAME, "rulings", "evidence")
    return [dict(item) for item in _ruled_exclusions(tuple(map(audit_pin, names)))]


def output_case(key: tuple[str, str]) -> str:
    """An output's audit case id."""
    return f"us__{key[0]}__{key[1]}"


def ruled_day(spec: dict | None = None) -> str | None:
    """The day of the wave that records this release's drops: the day of the last
    ruling behind them. None when the release drops nothing."""
    spec = load_spec() if spec is None else spec
    days = sorted({item["decided_on"] for item in ruled_exclusions()})
    if not days:
        return None
    require(
        spec.get("ruled_decided_on") == days[-1],
        f"{SPEC_PATH}'s ruled_decided_on is {spec.get('ruled_decided_on')!r}; the "
        f"last ruling behind the drops is of {days[-1]}",
    )
    return days[-1]


def exclusions_text(doc: dict) -> str:
    """The exclusion record as the reference builder spells it."""
    return json.dumps(doc, indent=2) + "\n"


# A triage decision's fields, in the base record's entry order (an affirmed
# reference carries no excluded_from_scoring, as the base record's affirmations
# do not). A decision on a case whose verdict flags nothing carries no
# reference_verdict or reference_basis, as the base record's scenario_007 and
# scenario_008 decisions do not.
TRIAGE_FIELDS = (
    "country",
    "scenario_id",
    "variable",
    "judge_model",
    "judge_failure_source",
    "judge_failure_subtype",
    "adjudicated_failure_source",
    "adjudicated_failure_subtype",
    "adjudicated_on",
    "adjudicator",
    "judge_reference_suspect",
    "reference_verdict",
    "reference_basis",
    "reasoning",
    "judged_on_utc",
)
TRIAGE_ITEM_KEYS = frozenset(
    {
        "scenario_id",
        "variable",
        "adjudicated_failure_source",
        "adjudicated_failure_subtype",
        "adjudicated_on",
        "reference_verdict",
        "reference_basis",
        "reasoning",
    }
)


def triage_items(spec: dict | None = None) -> list[dict]:
    """docs/claude56/spec.json's triage_adjudications: the developer's decisions
    on re-opened cases whose verdict triage could not accept as it stands.
    Each keeps the output scored and gives the case's rows the decided final
    class. It either affirms a reference the case's verdict flagged
    (reference_verdict "affirmed", with its basis) or, where the verdict flags
    nothing, resolves rows the judge gave a class outside the final set (no
    reference verdict or basis, as the base record's scenario_007 decision).
    An exclusion is ruled, never a triage decision.

    These decisions form this release's triage wave: each is dated by the
    spec's triage_decided_on, which release_date_conventions requires to
    differ from every base wave's day. The spec starts with none."""
    spec = load_spec() if spec is None else spec
    items = spec["triage_adjudications"]
    require(
        isinstance(items, list)
        and all(isinstance(i, dict) and set(i) == TRIAGE_ITEM_KEYS for i in items),
        "the spec's triage_adjudications must be items with "
        f"{sorted(TRIAGE_ITEM_KEYS)}",
    )
    keys = [spec_key(item) for item in items]
    require(len(set(keys)) == len(keys), f"a triage decision is listed twice: {keys}")
    require(
        all(
            (
                item["reference_verdict"] == "affirmed"
                and isinstance(item["reference_basis"], str)
                and bool(item["reference_basis"].strip())
            )
            or (item["reference_verdict"] is None and item["reference_basis"] is None)
            for item in items
        ),
        "a triage decision may only affirm a reference, with its basis, or leave "
        "an unflagged reference without a verdict or basis; an exclusion is ruled",
    )
    if not items:
        return []
    day = spec.get("triage_decided_on")
    require(
        isinstance(day, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) is not None,
        f"{SPEC_PATH} names no triage_decided_on (YYYY-MM-DD), the wave its "
        "triage decisions are dated by",
    )
    wrong = sorted(spec_key(i) for i in items if i["adjudicated_on"] != day)
    require(
        not wrong,
        f"a triage decision is dated by this release's wave ({day}): {wrong}",
    )
    return sorted(items, key=spec_key)


# The classes triage accepts on a scored row (triage's own list).
TRIAGE_FINAL_SOURCES = frozenset(
    {"llm_error", "parse_contract_failure", "budget_exhausted_at_ceiling"}
)


def triage_entry(item: dict, case_dir: Path) -> dict:
    """The adjudication of a triage decision, with the case's bound verdict as
    its judge fields.

    The decision must answer what triage stops on in that verdict: an
    affirmation needs the verdict's reference flag, and a decision without a
    reference verdict needs an unflagged verdict whose case or rows carry a
    class outside the final set."""
    from date_adds0928_judge_verdicts import _judge
    from release_20261006 import bound_verdict

    verdict, meta = bound_verdict(case_dir)
    flagged = bool(verdict.get("reference_suspect"))
    affirms = item["reference_verdict"] == "affirmed"
    require(
        flagged == affirms,
        f"{case_dir.name}: a triage decision affirms the reference exactly when "
        f"the case's verdict flags it (flagged {flagged}, affirmed {affirms})",
    )
    open_classes = {verdict["case_failure_source"]} | {
        model["failure_source"] for model in verdict.get("models", [])
    }
    require(
        affirms or bool(open_classes - TRIAGE_FINAL_SOURCES),
        f"{case_dir.name}: the verdict leaves triage nothing to decide",
    )
    entry = {
        "country": "us",
        "scenario_id": item["scenario_id"],
        "variable": item["variable"],
        "judge_model": _judge(meta),
        "judge_failure_source": verdict["case_failure_source"],
        "judge_failure_subtype": verdict["case_failure_subtype"],
        "adjudicated_failure_source": item["adjudicated_failure_source"],
        "adjudicated_failure_subtype": item["adjudicated_failure_subtype"],
        "adjudicated_on": item["adjudicated_on"],
        "adjudicator": "developer",
        "judge_reference_suspect": flagged,
        "reference_verdict": item["reference_verdict"],
        "reference_basis": item["reference_basis"],
        "reasoning": item["reasoning"],
        "judged_on_utc": meta["judged_at_utc"][:10],
    }
    fields = TRIAGE_FIELDS
    if not affirms:
        fields = tuple(
            f
            for f in TRIAGE_FIELDS
            if f not in ("reference_verdict", "reference_basis")
        )
        entry = {name: entry[name] for name in fields}
    require(list(entry) == list(fields), "triage entry fields out of order")
    return entry


# How a drop's reason reads in an adjudication: the reference verdict each reason
# code takes, and the field of its record that says what the verdict rests on.
EXCLUSION_VERDICTS = {
    "reference_depends_on_unlisted_input": ("unlisted_input", "unlisted_input"),
    "reference_engine_defect": ("engine_defect", "law"),
    "reference_law_published_after_freeze": ("later_law", "published"),
}


def value_text(variable: str, value: float) -> str:
    """A reference value as a decision's reasoning states it."""
    if variable.endswith("_eligible"):
        return "eligible" if value else "not eligible"
    return f"{value:,.2f}"


def _sentence(text: str) -> str:
    text = text.strip()
    return text if text.endswith((".", "!", "?", "”")) else f"{text}."


def exclusion_reasoning(record: dict) -> str:
    """Why a drop's reference can't score an answer, from its own record."""
    before, after = (
        value_text(record["variable"], record[name])
        for name in ("frozen_value", "alternative_value")
    )
    verdict, _ = EXCLUSION_VERDICTS[record["reason_code"]]
    if verdict == "unlisted_input":
        return (
            f"{record['decision']} excludes this output because the prompt leaves "
            f"{record['unlisted_input']} unsettled. Under the alternative reading "
            f"“{record['alternative_reading']}” the reference changes from "
            f"{before} to {after}."
        )
    if verdict == "engine_defect":
        return (
            f"{record['decision']} excludes this output because the engine that "
            f"computed its reference has a defect. {_sentence(record['defect'])} "
            f"The reference is {before}; the corrected value is {after}."
        )
    return (
        f"{record['decision']} excludes this output because the figure that governs "
        "it was published after the reference freeze. The reference is "
        f"{before}; the value under the published figure is {after}. "
        f"{_sentence(record['alternative_reading'])}"
    )


def exclusion_entry(
    record: dict,
    case_dir: Path,
    day: str,
    previous: dict | None = None,
    current: dict | None = None,
) -> dict:
    """The adjudication of a dropped output that a judge has read: the case's
    bound verdict, the ruling, and any decision the ruling replaces, whole.

    ``record`` is the output's exclusion record and ``day`` its wave. With
    ``previous``, the base release's entry, ``current`` is that entry as this
    release restated it, whose judge fields already keep every earlier verdict.
    """
    from date_adds0928_judge_verdicts import _judge
    from release_20261006 import bound_verdict
    from restate_claude56_adjudications import JUDGE_FIELDS

    from policybench.adjudications import REFERENCE_VERDICTS

    verdict, meta = bound_verdict(case_dir)
    judged_on = utc_day(meta["judged_at_utc"][:10])
    require(
        record.get("decided_by") == "developer"
        and bool(record.get("decision"))
        and judged_on is not None,
        f"{case_dir.name}: missing ruling or verdict day",
    )
    judged = {
        "judge_model": _judge(meta),
        "judge_failure_source": verdict["case_failure_source"],
        "judge_failure_subtype": verdict["case_failure_subtype"],
        "judge_reference_suspect": bool(verdict.get("reference_suspect")),
        "judged_on_utc": judged_on,
    }
    if previous is not None:
        require(
            current is not None and not previous.get("excluded_from_scoring"),
            f"{case_dir.name}: cannot replace an excluded decision",
        )
        restated = {k: v for k, v in current.items() if k in JUDGE_FIELDS}
        flagged = bool(restated.get("judge_reference_suspect"))
        require(
            (restated.get("judge_rejudged_on") or restated.get("judged_on_utc"))
            == judged_on
            and all(
                restated.get(name) == judged[name]
                for name in (
                    "judge_model",
                    "judge_failure_source",
                    "judge_failure_subtype",
                )
            )
            and (
                flagged == judged["judge_reference_suspect"]
                or (flagged and bool(restated.get("judge_reference_suspect_source")))
            ),
            f"{case_dir.name}: restatement does not name the current verdict",
        )
        judged = restated
    kind, basis = EXCLUSION_VERDICTS[record["reason_code"]]
    entry = {
        "country": "us",
        "scenario_id": record["scenario_id"],
        "variable": record["variable"],
        **judged,
        "adjudicated_failure_source": REFERENCE_VERDICTS[kind],
        "adjudicated_failure_subtype": judged["judge_failure_subtype"],
        "adjudicated_on": day,
        "adjudicator": "developer",
        "excluded_from_scoring": True,
        "reference_verdict": kind,
        "reference_basis": record[basis],
        "decision": record["decision"],
        "reasoning": exclusion_reasoning(record),
    }
    if previous is not None:
        entry["previous_adjudication"] = previous
    return entry


def judged_cases(audit: Path) -> frozenset[str]:
    """The audit's cases a judge reads: those with a wrong value in them. A case
    with nothing but blanks, or an output nobody missed, has no verdict."""
    rows = map(json.loads, (audit / "cases.jsonl").read_text().splitlines())
    return frozenset(row["case_id"] for row in rows if not row["parse_failure_only"])


def expected_exclusion_entries(
    base: dict[str, dict], current: dict[str, dict], cases_dir: Path
) -> dict[str, dict]:
    """The adjudication each dropped output gets from this release, by case.

    A ruled drop some model missed with a value gets one, on the wave of the
    rulings. So does an earlier drop that no model had missed until now: it keeps
    its decision and its day, and previous_exclusion_decision keeps the evidence
    it was decided on. A drop nobody missed has no verdict, so it gets none here;
    policybench.adjudications.no_verdict_decisions records it. A returned output is
    no longer a drop, so it gets none either.
    """
    judged = judged_cases(cases_dir.parent)
    spec = load_spec()
    ruled = {output_case(spec_key(item)): item for item in ruled_exclusions()}
    listed = [
        output_case(key)
        for key in outputs_by_key(
            spec["restated_adjudications"],
            frozenset(KEY),
            "restated_adjudications",
        )
    ]
    replaced = sorted(ruled.keys() & judged & base.keys())
    require(
        sorted(listed) == replaced,
        f"{SPEC_PATH}'s restated_adjudications must name the drops that replace a "
        "recorded decision: "
        + json.dumps(
            [dict(zip(KEY, case.split("__")[1:], strict=True)) for case in replaced]
        ),
    )
    day = ruled_day(spec)
    entries = {
        case: exclusion_entry(
            ruled[case], cases_dir / case, day, base.get(case), current.get(case)
        )
        for case in sorted(ruled.keys() & judged)
    }
    records = {
        output_case(spec_key(item)): item
        for item in base_exclusion_record()["exclusions"]
    }
    returned = returned_exclusions()
    for item in base_adjudication_record().get("exclusion_decisions", []):
        case = output_case(spec_key(item))
        if case not in judged or spec_key(item) in returned:
            continue
        require(
            records[case].get("decision") == item["decision"]
            and records[case].get("decided_on") == item["decided_on"],
            f"{case}: its exclusion does not name the decision it was made under",
        )
        entries[case] = {
            **exclusion_entry(records[case], cases_dir / case, item["decided_on"]),
            "previous_exclusion_decision": item,
        }
    return entries


# --- A judge's new question about a decided case -----------------------------

RESOLUTION_KEYS = frozenset(
    {
        "scenario_id",
        "variable",
        "verdict_sha256",
        "reference_verdict",
        "reference_basis",
        "resolved_on",
    }
)


def resolution_items(spec: dict | None = None) -> dict[str, dict]:
    """The spec's written answers to a new verdict that flags the key on a decided
    case, by case. Each is bound to that verdict's sha256, so a re-judge needs a
    new one. An answer can only say that the reference stands: a wrong one is
    dropped by a ruling, or the key is built again."""
    spec = load_spec() if spec is None else spec
    items = outputs_by_key(spec["resolutions"], RESOLUTION_KEYS, "resolutions")
    for key, item in items.items():
        require(
            utc_day(item["resolved_on"]) is not None
            and re.fullmatch(r"[0-9a-f]{64}", str(item["verdict_sha256"])) is not None
            and (FACTS.rehearsal or not unwritten(item["reference_basis"])),
            f"{SPEC_PATH}'s resolution of {output_case(key)} needs the verdict's "
            "sha256, the basis in words and the UTC day it was written",
        )
        require(
            item["reference_verdict"] == "affirmed",
            f"{SPEC_PATH}'s resolution of {output_case(key)} may only say that the "
            f'reference is "affirmed", not {item["reference_verdict"]!r}; a wrong '
            "reference needs a ruling, or a new key",
        )
    return {output_case(key): item for key, item in items.items()}


def flagged_decisions(
    entries: list[dict], rejudged: frozenset[str], cases_dir: Path
) -> dict[str, dict]:
    """The recorded decisions whose case a new verdict flags, by case."""
    from release_20261006 import bound_verdict

    return {
        case_id(entry): entry
        for entry in entries
        if case_id(entry) in rejudged
        and bound_verdict(cases_dir / case_id(entry))[0].get("reference_suspect")
    }


def unscored_cases(entries: list[dict]) -> frozenset[str]:
    """The cases whose output is out of scoring: an earlier drop, or one of this
    release's."""
    return frozenset(
        output_case(spec_key(item)) for item in ruled_exclusions()
    ) | frozenset(
        case_id(entry) for entry in entries if entry.get("excluded_from_scoring")
    )


def unanswered_flags(
    entries: list[dict], rejudged: frozenset[str], cases_dir: Path
) -> dict[str, dict]:
    """The flagged decisions on scored outputs whose new verdict has no answer yet.

    What a decision said of its reference before doesn't answer a new verdict: it
    was written about an earlier one. Only an answer that names this verdict does.
    An output that isn't scored needs none."""
    unscored = unscored_cases(entries)
    return {
        case: entry
        for case, entry in flagged_decisions(entries, rejudged, cases_dir).items()
        if case not in unscored
        and digest(cases_dir / case / "verdict.json")
        not in {item["verdict_sha256"] for item in entry.get("reference_answers", [])}
    }


def verify_resolutions(
    entries: list[dict], rejudged: frozenset[str], cases_dir: Path
) -> dict[str, dict]:
    """The spec's resolutions, once they answer exactly the open questions."""
    items = resolution_items()
    open_cases = unanswered_flags(entries, rejudged, cases_dir)
    waiting = sorted(set(open_cases) - set(items))
    require(
        not waiting,
        "a new verdict says the key may be wrong on a case that is already decided: "
        f"{waiting}. The recorded decision stands and the new verdict is kept beside "
        f"it, but the question needs an answer in {SPEC_PATH}'s resolutions, for the "
        "verdict with this sha256: "
        + ", ".join(
            f"{case} {digest(cases_dir / case / 'verdict.json')}" for case in waiting
        ),
    )
    idle = sorted(set(items) - set(open_cases))
    require(
        not idle,
        f"{SPEC_PATH}'s resolutions answer no open question on {idle}",
    )
    stale = sorted(
        case
        for case, item in items.items()
        if digest(cases_dir / case / "verdict.json") != item["verdict_sha256"]
    )
    require(
        not stale,
        f"{SPEC_PATH}'s resolutions of {stale} answer another verdict than the "
        "case's own; read the new verdict and write a new answer",
    )
    return items


def resolved_entry(entry: dict, item: dict) -> dict:
    """A recorded decision with the answer to its new verdict added.

    Nothing recorded changes. An earlier reference verdict and its basis keep their
    words, and the answer goes beside them in ``reference_answers``. A decision that
    had judged no reference takes its first reference verdict from the answer too.
    """
    names = ("reference_verdict", "reference_basis")
    answer = {name: item[name] for name in ("verdict_sha256", *names)}
    return {
        **entry,
        **({} if entry.get(names[0]) else {name: item[name] for name in names}),
        "reference_answers": [
            *entry.get("reference_answers", []),
            {**answer, "answered_on": item["resolved_on"]},
        ],
    }


def dropped_entry(entry: dict) -> dict:
    """A flagged decision on an output an earlier release dropped, naming what the
    drop says of the reference. A decision that already names it stays as it is."""
    if not entry.get("excluded_from_scoring") or entry.get("reference_verdict"):
        return entry
    record = next(
        item
        for item in base_exclusion_record()["exclusions"]
        if spec_key(item) == spec_key(entry)
    )
    kind, basis = EXCLUSION_VERDICTS[record["reason_code"]]
    return {**entry, "reference_verdict": kind, "reference_basis": record[basis]}


def restated_entries(stage: Path, audit_seed: Path, base: list[dict]) -> list[dict]:
    """The base release's decisions that still stand (carried_adjudications), each
    naming its case's verdict in this stage.

    A case this release judged again takes the new verdict at the top level and
    keeps the replaced one in judge_previous. No decision changes, and the
    resolutions the spec lists are not in yet. A new flag on an output an earlier
    release dropped is answered by that drop (dropped_entry). The verdicts behind
    each entry go to the stage's restated-adjudications.json.
    """
    from restate_claude56_adjudications import check_seed, restate_entries

    cases_dir = stage / "audit/cases"
    rejudged = rejudged_cases(stage)
    changes = json.loads((stage / PROMPT_CHANGES).read_text())
    check_seed(cases_dir, audit_seed / "cases", changes["kept"])
    answered = verify_resolutions(base, rejudged, cases_dir)
    flagged = flagged_decisions(base, rejudged, cases_dir)
    evidence: dict[str, dict] = {}
    entries, lines = restate_entries(
        base,
        cases_dir,
        audit_seed / "cases",
        rejudged,
        frozenset(answered) | unscored_cases(base),
        evidence,
    )
    entries = [dropped_entry(e) if case_id(e) in flagged else e for e in entries]
    write_json(
        stage / RESTATED,
        {
            "note": (
                "The verdicts behind each decision on a re-opened case: 'replaced' "
                "is the base release's, now the last judge_previous item, and "
                "'current' is this release's, now the entry's judge fields. Each is "
                "read from verdict.json and its sha256-bound verdict.meta.json."
            ),
            "cases": evidence,
        },
    )
    for line in lines:
        print(f"restated {line}")
    for case, entry in sorted(flagged.items()):
        print(
            f"flagged again {case}: the decision of {entry['adjudicated_on']} stands, "
            "and the new verdict is kept beside it"
        )
    return entries


def release_adjudication_record(stage: Path, audit_seed: Path) -> dict:
    """The adjudication record this release publishes, built from the base
    release's: its decisions that still stand restated, the ruled drops, the drops a
    model missed for the first time, the spec's triage decisions, and the evidence
    behind each drop nobody missed.

    It reads nothing the step before it wrote into the record, so running
    adjudicate again after the spec changes gives the record the spec asks for.
    """
    import copy

    from policybench.adjudications import no_verdict_decisions

    cases_dir = stage / "audit/cases"
    record = copy.deepcopy(base_adjudication_record())
    before = {case_id(entry): entry for entry in carried_adjudications()}
    restated = restated_entries(stage, audit_seed, list(before.values()))
    current = {case_id(entry): entry for entry in restated}
    for case, item in resolution_items().items():
        current[case] = resolved_entry(current[case], item)
    current.update(expected_exclusion_entries(before, current, cases_dir))
    record["adjudications"] = list(current.values())
    record["exclusion_decisions"] = no_verdict_decisions(
        stage / "publish" / RUN_NAME / "us", cases_dir, record_nonzero=True
    )
    return triage_adjudications(record, cases_dir, triage_items())


def triage_adjudications(
    record: dict, cases_dir: Path, triage: list[dict] | tuple = ()
) -> dict:
    """``record`` with each ``triage`` item (triage_items) appended (triage_entry)
    and this release's waves named in its date conventions."""
    import copy

    out = copy.deepcopy(record)
    by_key = {spec_key(entry) for entry in out["adjudications"]}
    for item in triage:
        k = spec_key(item)
        require(
            k not in by_key,
            f"{k}: a triage decision on a case that already has a decision; the "
            f"recorded one stands, and {SPEC_PATH}'s resolutions answer a new "
            "question about it",
        )
        out["adjudications"].append(triage_entry(item, cases_dir / output_case(k)))
    out["date_conventions"] = release_date_conventions(
        out["date_conventions"], decision_wave(triage), entries=out["adjudications"]
    )
    return out


@dataclass(frozen=True)
class DecisionWave:
    """This release's triage wave (triage_items) and its UTC day: whether its
    decisions affirm a flagged reference (``affirms``) or resolve rows the
    judge gave a class outside the final set on an unflagged case
    (``resolves``)."""

    day: str
    affirms: bool
    resolves: bool


def decision_wave(triage) -> DecisionWave | None:
    """The DecisionWave of the release's triage decisions (``triage``, as
    triage_items lists them), or None when there are none, all dated by one
    day, their adjudicated_on."""
    days = {item["adjudicated_on"] for item in triage}
    require(len(days) <= 1, f"the triage decisions name several days: {days}")
    if not days:
        return None
    return DecisionWave(
        next(iter(days)),
        affirms=any(item["reference_verdict"] == "affirmed" for item in triage),
        resolves=any(item["reference_verdict"] is None for item in triage),
    )


def utc_day(value) -> str | None:
    """``value`` if it is a calendar day spelled YYYY-MM-DD, else None.

    A "[LEAD: ...]" placeholder, a blank or any other spelling is None."""
    import datetime

    if not isinstance(value, str) or re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) is None:
        return None
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return None
    return value


def utc_today() -> str:
    """Today's UTC date, spelled YYYY-MM-DD: the latest day a decision written
    now can name."""
    import datetime

    return datetime.datetime.now(datetime.UTC).date().isoformat()


def date_convention_waves(conventions: str) -> tuple[list[str], str, int]:
    """The waves a record's date conventions name, the text that lists them, and
    where the last wave's own sentence ends."""
    listed = re.search(
        r"adjudicated_on names the audit wave that made the decision "
        r"\(((?:\d{4}-\d{2}-\d{2}, )*\d{4}-\d{2}-\d{2} or \d{4}-\d{2}-\d{2})\)\.",
        conventions,
    )
    require(listed is not None, "the record's date conventions list no waves")
    waves = re.findall(r"\d{4}-\d{2}-\d{2}", listed.group(1))
    require(
        waves == sorted(set(waves)),
        f"the date conventions' waves are out of order: {waves}",
    )
    opening = f"The {waves[-1]} wave's decision"
    start = conventions.find(opening)
    end = conventions.find(" UTC.", start)
    require(
        conventions.count(opening) == 1 and end > start,
        f"the date conventions do not say when the {waves[-1]} wave was written",
    )
    return waves, listed.group(1), end + len(" UTC.")


def written_day(spec: dict, name: str, day: str) -> str:
    """The spec's written day ``name`` for the wave of ``day``."""
    written = utc_day(spec.get(name))
    require(
        written is not None,
        f"{SPEC_PATH} names no {name} (YYYY-MM-DD), the UTC day those decisions "
        f"were written (it reads {spec.get(name)!r})",
    )
    require(
        written >= day,
        f"{SPEC_PATH}'s {name} ({written}) precedes the decisions it records ({day})",
    )
    return written


EXCLUSION_PHRASES = {
    "reference_depends_on_unlisted_input": "that depend on unlisted inputs",
    "reference_engine_defect": "whose reference holds an engine defect",
    "reference_law_published_after_freeze": (
        "whose governing figure was published after the reference freeze"
    ),
}


def release_waves(wave: DecisionWave | None) -> dict[str, tuple[str, int, list[str]]]:
    """This release's waves: each one's day, the day its decisions were written,
    how many there are, and what they do."""
    spec = load_spec()
    waves: dict[str, tuple[str, int, list[str]]] = {}
    ruled = ruled_exclusions()
    if ruled:
        day = ruled_day(spec)
        reasons = [
            phrase
            for code, phrase in EXCLUSION_PHRASES.items()
            if any(item["reason_code"] == code for item in ruled)
        ]
        listed = (
            f"{', '.join(reasons[:-1])}, or {reasons[-1]}"
            if len(reasons) > 2
            else " or ".join(reasons)
        )
        what = [f"exclude outputs {listed}"]
        written = written_day(spec, "ruled_adjudications_written_on", day)
        waves[day] = (written, len(ruled), what)
    if wave is not None:
        how = []
        if wave.affirms:
            how.append("affirming a reference the case's verdict flagged")
        if wave.resolves:
            how.append("resolving rows the judge gave a class outside the final set")
        require(bool(how), f"the {wave.day} wave decides nothing")
        what = [
            "keep scored outputs on cases this release re-opened, " + " or ".join(how)
        ]
        written = written_day(spec, "triage_adjudications_written_on", wave.day)
        count = len(triage_items(spec))
        if wave.day in waves:
            earlier, ruled_count, ruled_what = waves[wave.day]
            require(
                earlier == written,
                f"the ruled and the triage decisions share the {wave.day} wave, so "
                f"they need one written day, not {earlier} and {written}",
            )
            count, what = count + ruled_count, ruled_what + what
        waves[wave.day] = (written, count, what)
    return waves


def release_date_conventions(
    conventions: str,
    wave: DecisionWave | None = None,
    *,
    entries: list[dict] | tuple = (),
) -> str:
    """The base release's date conventions with this release's waves named; the one
    definition the adjudicate step writes and the record gate expects.

    ``wave`` is this release's triage wave (decision_wave); the wave of the ruled
    drops comes from the build itself. Each new wave is added to the list and gets
    a sentence with the day its decisions were written, which the spec gives and
    which may not precede the wave. ``entries`` are the record's: two kinds need a
    sentence of their own, a drop that got its first verdict after it was decided,
    and a decision with an answer to a later verdict's question. The decisions this
    release takes out of the record get one too, since nothing else in it says so.
    """
    require(
        conventions == base_adjudication_record()["date_conventions"],
        f"the record's date conventions are not {BASE_RELEASE}'s",
    )
    known, listed, end = date_convention_waves(conventions)
    sentences, days = "", []
    for day, (written, count, what) in sorted(release_waves(wave).items()):
        require(
            utc_day(day) is not None and day > known[-1],
            f"the {day} wave is not a new day",
        )
        days.append(day)
        one = count == 1
        text = " and ".join(what)
        if one:
            text = (
                text.replace("exclude outputs", "excludes an output")
                .replace(
                    "that depend on unlisted inputs",
                    "that depends on an unlisted input",
                )
                .replace(
                    "keep scored outputs on cases", "keeps a scored output on a case"
                )
            )
        sentences += (
            f" The {day} wave's decision{'' if one else 's'} {text}, and "
            f"{'was' if one else 'were'} written on {written} UTC."
        )
    out = conventions[:end] + sentences + conventions[end:]
    if days:
        every = [*known, *days]
        out = out.replace(listed, f"{', '.join(every[:-1])} or {every[-1]}", 1)
    if any("previous_exclusion_decision" in entry for entry in entries):
        out += (
            " An output excluded before any model had missed it gets its first "
            "verdict when a later release's model does: judged_on_utc is that "
            "verdict's day, and previous_exclusion_decision keeps the evidence the "
            "exclusion was decided on."
        )
    if any("reference_answers" in entry for entry in entries):
        out += (
            " reference_answers keeps each answer a later release gave to a new "
            "verdict that questioned a decided case's reference: that verdict's "
            "sha256, what the answer rests on and the UTC day it was written "
            "(answered_on). The decision and its own basis keep their words."
        )
    left = departed_decisions()
    if left:
        one = left == 1
        out += (
            f" Release {FACTS.snapshot_date} took {left} earlier "
            f"decision{'' if one else 's'} out of this record, because "
            f"{'its output' if one else 'their outputs'} returned to scoring, took "
            "several accepted answers or got a corrected reference. "
            f"{BASE_RELEASE.capitalize()} still holds {'it' if one else 'them'}, and "
            "reference_outputs.csv.meta.json keeps the exclusion record of every "
            "output that returned."
        )
    return out


def verify_written_days(
    entries: list[dict], spec: dict | None = None, *, today: str | None = None
) -> None:
    """Each of this release's waves was written on or after the day of every
    verdict its decisions record and, with ``today``, no later than today.

    The record's date conventions say a recorded verdict can postdate
    adjudicated_on only up to the last day its wave's decisions were written, so a
    written day before a decision's verdict would make the record state something
    false. An entry's recorded verdict is dated by judge_rejudged_on when a later
    wave judged the case again and by judged_on_utc otherwise. The adjudicate step
    passes ``today``, the UTC date it runs; the freeze's record gate checks the
    verdict days again. A resolution's day is held to its verdict the same way.
    """
    spec = load_spec() if spec is None else spec
    dated = {
        "ruled_adjudications_written_on": {spec_key(i) for i in ruled_exclusions()},
        "triage_adjudications_written_on": {spec_key(i) for i in triage_items(spec)},
    }
    verdict_day = {
        spec_key(entry): entry.get("judge_rejudged_on") or entry.get("judged_on_utc")
        for entry in entries
    }
    checks = [
        (name, utc_day(spec.get(name)), spec.get(name), keys)
        for name, keys in dated.items()
        if keys
    ]
    checks += [
        ("resolutions", item["resolved_on"], None, {spec_key(item)})
        for item in resolution_items(spec).values()
    ]
    for name, written, raw, keys in checks:
        require(
            written is not None,
            f"{SPEC_PATH} names no {name} (YYYY-MM-DD) (it reads {raw!r})",
        )
        require(
            today is None or written <= today,
            f"{SPEC_PATH}'s {name} ({written}) falls after today's UTC date "
            f"({today}); set it to the day this step runs",
        )
        own = [(key, verdict_day[key]) for key in sorted(keys & verdict_day.keys())]
        undated = [key for key, day in own if utc_day(day) is None]
        require(
            not undated,
            f"a decision {name} dates names no day (YYYY-MM-DD) for the verdict "
            f"it records: {undated[:8]}",
        )
        late = [(key, day) for key, day in own if day > written]
        require(
            not late,
            f"{SPEC_PATH}'s {name} ({written}) precedes the day of a verdict "
            f"its wave's decisions record: {late[:8]}; the record would say a "
            "decision was written before the verdict it reviewed",
        )


def adjudicate(args) -> None:
    """Write the stage's adjudication record (after judge).

    The whole record is rebuilt from the base release's (release_adjudication_
    record), so the step can run again after the spec changes. Each written day
    must fall on or after the day of every verdict its decisions record and no
    later than today's UTC date (verify_written_days). When a check fails, the
    step writes nothing.
    """
    from policybench.adjudications import parse_adjudications

    require(args.audit_seed is not None, "adjudicate needs --audit-seed")
    path = args.stage_dir / "publish" / RUN_NAME / "annotations" / ADJUDICATIONS
    stage_upgrade(args.stage_dir)
    record = release_adjudication_record(args.stage_dir, args.audit_seed)
    verify_written_days(record["adjudications"], today=utc_today())
    parse_adjudications(record, path)
    write_text(path, record_text(record))
    base = {case_id(entry) for entry in carried_adjudications()}
    entries = record["adjudications"]
    print(
        f"Wrote {path}. Decisions: {len(entries)}, new: "
        f"{sum(case_id(e) not in base for e in entries)}, taken out: "
        f"{departed_decisions()}. Drops nobody missed, with their evidence: "
        f"{len(record['exclusion_decisions'])}"
    )


def record_text(record: dict) -> str:
    """An adjudication record as the committed file spells it."""
    return json.dumps(record, indent=2, ensure_ascii=False) + "\n"


def verify_record_form(text: str, base: dict, wave: DecisionWave | None = None) -> None:
    """The staged record's bytes are exactly its parsed content, and its top
    level other than the entries is the base release's, with this release's
    waves named in its date conventions (release_date_conventions).

    Duplicate keys, or any other bytes a parser drops, would ship in the
    frozen file unseen by the entry gate; so would a rewritten note or date
    convention. Nothing in it may still be made up or waiting to be written.
    """
    record = json.loads(text)
    refuse_marks(record, ADJUDICATIONS, FACTS)
    require(
        text == record_text(record),
        "the staged adjudication record is not in the committed form (duplicate "
        "keys or other bytes the entry gate cannot see); write it with "
        "json.dumps(indent=2, ensure_ascii=False)",
    )
    lists = {"adjudications", "exclusion_decisions"}
    expected = {k: v for k, v in base.items() if k not in lists}
    expected["date_conventions"] = release_date_conventions(
        expected["date_conventions"], wave, entries=record["adjudications"]
    )
    require(
        list(record) == list(base)
        and record_text({k: v for k, v in record.items() if k not in lists})
        == record_text(expected),
        "the staged adjudication record changes its note, schema or date "
        "conventions beyond naming this release's waves; only entries may change",
    )


def verify_restatements(
    base: list[dict], staged: list[dict], rejudged: frozenset[str], cases_dir: Path
) -> None:
    """A re-opened entry's judge fields must be the restatement's.

    The entry must name the case's current verdict (bound by its sidecar) as its
    judge, date it by that sidecar's UTC day, and keep the base entry's
    judge_previous with exactly one item appended: the replaced verdict, which is
    the one the base entry names (its judge, classes, flag and day are its seed
    verdict's, as the sha256-bound sidecar records it). A new entry must name the
    current judge too.
    """
    from restate_claude56_adjudications import _utc_day, named_item

    before = {case_id(entry): entry for entry in base}
    wrong = []
    for entry in staged:
        case = case_id(entry)
        if case not in rejudged:
            continue
        original = before.get(case)
        verdict = cases_dir / case / "verdict.json"
        meta_path = verdict.with_name("verdict.meta.json")
        meta = json.loads(meta_path.read_text()) if meta_path.is_file() else {}
        bound = verdict.is_file() and meta.get("verdict_sha256") == digest(verdict)
        day = _utc_day(meta["judged_at_utc"]) if meta.get("judged_at_utc") else None
        problems = []
        if not bound or entry.get("judge_model") != JUDGE_MODEL:
            problems.append(f"judge is not the current {JUDGE_MODEL} verdict")
        if original is not None:
            previous = original.get("judge_previous", [])
            restated = entry.get("judge_previous", [])
            if len(restated) != len(previous) + 1 or restated[:-1] != previous:
                problems.append("judge_previous is not the base's plus one item")
            elif restated[-1] != named_item(original):
                problems.append(
                    "the appended judge_previous item is not the verdict "
                    "the base entry names"
                )
            if (
                entry.get("judge_rejudged_on") != day
                or entry.get("judged_on_utc", day) != day
            ):
                problems.append(f"not dated by the current verdict's day {day}")
        elif entry.get("judged_on_utc") != day:
            problems.append(f"not dated by the current verdict's day {day}")
        if problems:
            wrong.append(f"{case}: {'; '.join(problems)}")
    require(
        not wrong,
        f"re-opened adjudications do not name their new verdict: {wrong[:4]}; run "
        "--step adjudicate",
    )


def rejudged_cases(stage: Path) -> frozenset[str]:
    """The cases this release judges: prompt-changes.json's changed and added.

    load_seed re-derives prompt-changes.json from the stage's prompts and the
    seed stage.json binds, so the lists cannot drift from the stage.
    """
    load_seed(stage)
    changes = json.loads((stage / PROMPT_CHANGES).read_text())
    return frozenset(changes["changed"]) | frozenset(changes["added"])


def settled_cases(stage: Path) -> frozenset[str]:
    """The base release's judged cases with no wrong answer left to judge, now that
    their outputs take accepted answers or a corrected reference."""
    load_seed(stage)
    return frozenset(json.loads((stage / PROMPT_CHANGES).read_text())["settled"])


def unkept_cases(stage: Path) -> frozenset[str]:
    """The cases whose published notes and row annotations don't carry over: those
    this release judges and those it settles."""
    return rejudged_cases(stage) | settled_cases(stage)


def decided_cases(spec: dict | None = None) -> frozenset[str]:
    """The cases this release decides, as case ids (rejudged_cases' form): the
    ruled drops and the spec's triage items.

    Triage applies each decision in the staged record (apply_adjudications)
    whether or not a new model re-opened the case, so the case's substantive rows
    and its note take the decided class, and the note gains the adjudication
    sentence. On a case a new model re-opened, it applies the decision to the rows
    and note collect_audit builds from the stage's new verdict; on a case the
    release keeps, to the base release's published rows and note, which triage
    carries first (carry_kept_wording).
    """
    spec = load_spec() if spec is None else spec
    decisions = [*ruled_exclusions(), *triage_items(spec)]
    return frozenset(map(output_case, map(spec_key, decisions)))


def case_id(entry: dict) -> str:
    """An adjudication entry's audit case id."""
    return f"{entry['country']}__{entry['scenario_id']}__{entry['variable']}"


# The only published wording an amendment may change, and where it lives: the
# decision's reasoning in the adjudication record, the case note, and one
# model's row annotation. None of them carries a class, an exclusion or a score.
AMENDABLE_FIELDS = {
    "reasoning": "adjudication record",
    "case_annotation": "case note",
    "annotation": "row annotation",
}


def pending_queued_amendments(tag: str = RELEASE_TAG) -> list[dict]:
    """Queued wording-only amendments from docs/queued_wording.json still pending
    for ``tag`` against the base release's decisions that still stand."""
    from policybench.queued_wording import (
        load_queue,
        pending_allowed,
        pending_amendments,
    )

    queue = load_queue(ROOT / QUEUED_WORDING_PATH)
    if pending_allowed(queue, tag):
        return []
    return pending_amendments(queue, carried_adjudications())


def queued_reworded_notes(tag: str = RELEASE_TAG) -> frozenset[str]:
    """Case ids whose case note changes only via pending queued wording amendments."""
    return frozenset(item["case_id"] for item in pending_queued_amendments(tag))


def stage_queued_amendments(stage: Path, tag: str = RELEASE_TAG) -> list[dict]:
    """Idempotently stage pending queued wording amendments before any own items."""
    queued = pending_queued_amendments(tag)
    if not queued:
        return []
    path = stage / AMENDMENTS
    existing = json.loads(path.read_text()) if path.exists() else {}
    current = existing.get("amendments") if isinstance(existing, dict) else []
    if not isinstance(current, list):
        current = []
    queued_serialized = {json.dumps(item, sort_keys=True) for item in queued}
    own = [
        item
        for item in current
        if json.dumps(item, sort_keys=True) not in queued_serialized
    ]
    queued_note = (
        f"Includes the {len(queued)} queued prompt_ambiguity wording-only "
        f"amendments from {QUEUED_WORDING_PATH.as_posix()}."
    )
    prev_note = existing.get("note") if isinstance(existing, dict) else ""
    if isinstance(prev_note, str) and prev_note.strip():
        note = (
            prev_note.strip()
            if queued_note in prev_note
            else f"{queued_note} {prev_note.strip()}"
        )
    else:
        note = queued_note
    write_json(path, {"note": note, "amendments": queued + own})
    return queued


def load_amendments(stage: Path, rejudged: frozenset[str]) -> list[dict]:
    """The stage's wording-only amendments, each checked for shape and scope.

    Each names a case a new model re-opened (or matches a pending queued wording
    amendment from docs/queued_wording.json exactly), a wording field, the exact
    old text, the new text and the reason; a row annotation also names its model.
    An absent file lists none.
    """
    path = stage / AMENDMENTS
    if not path.exists():
        return []
    payload = json.loads(path.read_text())
    refuse_marks(payload, AMENDMENTS, FACTS)
    amendments = payload.get("amendments") if isinstance(payload, dict) else None
    require(isinstance(amendments, list), f"{AMENDMENTS}: 'amendments' is not a list")
    queued_items = pending_queued_amendments()
    for item in amendments:
        require(isinstance(item, dict), f"{AMENDMENTS}: {item!r} is not an object")
        field = item.get("field")
        require(
            field in AMENDABLE_FIELDS,
            f"{AMENDMENTS}: field {field!r} is not wording; only "
            f"{sorted(AMENDABLE_FIELDS)} may be amended",
        )
        keys = {"case_id", "field", "old", "new", "reason"}
        if field == "annotation":
            keys.add("model")
        require(
            set(item) == keys,
            f"{AMENDMENTS}: an amendment of {field} has keys {sorted(keys)}, "
            f"not {sorted(item)}",
        )
        require(
            item["case_id"] in rejudged or item in queued_items,
            f"{AMENDMENTS}: {item['case_id']} was not re-judged in this stage",
        )
        for key in ("old", "new", "reason", *(("model",) if "model" in keys else ())):
            require(
                isinstance(item[key], str) and item[key].strip(),
                f"{AMENDMENTS}: {key} must be non-empty text: {item!r}",
            )
        require(
            item["old"] != item["new"],
            f"{AMENDMENTS}: an amendment changes nothing: {item!r}",
        )
    return amendments


def amend_text(text: str, amendments: list[dict], label: str) -> str:
    """``text`` with each amendment's old wording, found exactly once, replaced."""
    for item in amendments:
        count = text.count(item["old"])
        require(
            count == 1,
            f"{label}: the old text of a wording amendment occurs {count} times, "
            f"not once: {item['old'][:80]!r}",
        )
        text = text.replace(item["old"], item["new"])
    return text


def _record_amendments(amendments: list[dict]) -> dict[str, list[dict]]:
    """The amendments of the adjudication record, by case."""
    grouped: dict[str, list[dict]] = {}
    for item in amendments:
        if item["field"] == "reasoning":
            grouped.setdefault(item["case_id"], []).append(item)
    return grouped


def ruled_adjudication_problems(
    before: dict[str, dict],
    after: dict[str, dict],
    cases_dir: Path,
    triage: list[dict] | tuple = (),
) -> list[str]:
    """Where the staged entries of this release's own decisions differ from what
    the ruling, the spec and the verdict give."""
    expected = expected_exclusion_entries(before, after, cases_dir)
    for item in triage:
        case = output_case(spec_key(item))
        expected[case] = triage_entry(item, cases_dir / case)
    problems = []
    for case, entry in expected.items():
        if case not in after:
            problems.append(f"{case}: its decision is not staged")
        elif json.dumps(after[case], ensure_ascii=False) != json.dumps(
            entry, ensure_ascii=False
        ):
            problems.append(f"{case}: differs from its ruling or triage decision")
    return problems


def verify_adjudication_changes(
    base: list[dict],
    staged: list[dict],
    rejudged: frozenset[str],
    amendments: list[dict],
    cases_dir: Path,
    *,
    triage: list[dict] | tuple = (),
) -> int:
    """A staged record differs from the base release's only where it has a reason to.

    ``base`` holds the base release's decisions that still stand
    (carried_adjudications). One that left can't come back: it would be a new entry
    no source gives.

    Three kinds of entry may be new or replaced, each rebuilt here from its own
    source: a ruled drop, a drop a model missed for the first time, and a triage
    decision. Of the other committed entries, only a case a new model re-opened
    may change, and only in its judge fields (JUDGE_FIELDS), in the answer the
    spec's resolutions add to it, in what an earlier drop says of a newly flagged
    reference (dropped_entry) and in the reasoning wording the listed amendments
    change, exactly as they say. Every other field keeps its value and
    its place, key order included, and the committed entries keep their order.
    None may be dropped. Returns how many entries are new beyond the listed ones:
    always 0, since any is refused.
    """
    from restate_claude56_adjudications import JUDGE_FIELDS

    def serialized(entry: dict, rejudged_case: bool) -> str:
        # A re-opened case may rewrite its judge fields; nothing else may move.
        items = [
            [key, value]
            for key, value in entry.items()
            if not (rejudged_case and key in JUDGE_FIELDS)
        ]
        return json.dumps(items, ensure_ascii=False, allow_nan=False)

    before = {case_id(entry): entry for entry in base}
    after = {case_id(entry): entry for entry in staged}
    require(len(after) == len(staged), "a case is adjudicated twice")
    triage_cases = {output_case(spec_key(item)) for item in triage}
    require(
        triage_cases <= rejudged,
        "triage decisions name cases this stage did not re-open: "
        f"{sorted(triage_cases - rejudged)[:8]}",
    )
    require(
        not triage_cases & set(before),
        "a triage decision replaces a recorded decision: "
        f"{sorted(triage_cases & set(before))[:8]}",
    )
    dropped = sorted(set(before) - set(after))
    require(not dropped, f"Staged adjudications drop recorded decisions: {dropped}")
    own = {*triage_cases, *expected_exclusion_entries(before, after, cases_dir)}
    wrong = ruled_adjudication_problems(before, after, cases_dir, triage)
    require(not wrong, f"Staged decisions of this release: {wrong[:8]}")
    require(
        [case for case in after if case in before] == list(before),
        "Staged adjudications change the committed entry order",
    )
    flagged = flagged_decisions(base, rejudged, cases_dir)
    before = {case: entry for case, entry in before.items() if case not in own}
    after = {case: entry for case, entry in after.items() if case not in own}
    # Any other new decision would bypass the checks on rulings and triage.
    new = sorted(set(after) - set(before))
    require(
        not new,
        f"Staged adjudications add decisions the spec does not list: {new[:8]}; a "
        f"new decision goes in {SPEC_PATH}'s triage_adjudications",
    )
    grouped = _record_amendments(amendments)
    require(
        set(grouped) <= set(before),
        f"Wording amendments name cases with no recorded decision: "
        f"{sorted(set(grouped) - set(before))}",
    )
    answers = verify_resolutions(base, rejudged, cases_dir)
    changed = []
    for case, entry in before.items():
        if case in grouped:
            entry = {
                **entry,
                "reasoning": amend_text(
                    entry["reasoning"], grouped[case], f"{case} reasoning"
                ),
            }
        if case in flagged:
            entry = dropped_entry(entry)
        if case in answers:
            entry = resolved_entry(entry, answers[case])
        reopened = case in rejudged
        if serialized(after[case], reopened) != serialized(entry, reopened):
            changed.append(case)
    require(
        not changed,
        "Staged adjudications change recorded decisions beyond the re-judged "
        "cases' judge fields, the spec's resolutions and the listed wording "
        f"amendments: {changed[:8]}",
    )
    return len(new)


def stage_adjudications(
    path: Path,
    rejudged: frozenset[str],
    amendments: list[dict],
    cases_dir: Path,
    *,
    triage: list[dict] | tuple = (),
) -> list[dict]:
    """The staged record, with its listed reasoning amendments applied.

    Checked in memory against the base release's decisions that still stand (from
    git), the rulings and the stage's verdicts; written back only when an amendment
    was not applied yet. ``triage`` lists the spec's triage decisions (triage_items).
    """
    from freeze_snapshot import verify_adjudications_keep_judge_verdicts

    from policybench.adjudications import (
        parse_adjudications,
        verified_exclusion_keys,
    )

    base_record = base_adjudication_record()
    base = carried_adjudications()
    current = path.read_text()
    wave = decision_wave(triage)
    verify_record_form(current, base_record, wave)
    record = json.loads(current)
    grouped = _record_amendments(amendments)
    original = {case_id(entry): entry for entry in base}
    applied = False
    for entry in record["adjudications"]:
        case = case_id(entry)
        if case in grouped and case in original:
            wording = original[case]["reasoning"]
            if entry["reasoning"] == wording:
                entry["reasoning"] = amend_text(
                    wording, grouped[case], f"{case} reasoning"
                )
                applied = True
    text = record_text(record)
    verify_record_form(text, base_record, wave)
    entries = parse_adjudications(json.loads(text), path)
    dropped = verified_exclusion_keys(record, path.parent.parent / "us", cases_dir)
    require(
        len(dropped) == RELEASE_EXCLUSIONS,
        f"the record stands behind {len(dropped)} drops, not {RELEASE_EXCLUSIONS}",
    )
    verify_adjudication_changes(
        base, entries, rejudged, amendments, cases_dir, triage=triage
    )
    verify_restatements(base, entries, rejudged, cases_dir)
    verify_written_days(entries)
    verify_adjudications_keep_judge_verdicts(entries, cases_dir)
    if applied:
        write_text(path, text)
    return entries


# --- Annotations ------------------------------------------------------------


def amend_annotations(rows, cases, amendments: list[dict]) -> None:
    """Apply the listed case-note and row-annotation amendments in place.

    Each must find exactly one row, and its old text exactly once in it.
    """
    for item in amendments:
        if item["field"] == "reasoning":
            continue
        country, scenario, variable = item["case_id"].split("__", 2)
        frame = cases if item["field"] == "case_annotation" else rows
        mask = (
            (frame["country"].astype(str) == country)
            & (frame["scenario_id"].astype(str) == scenario)
            & (frame["variable"].astype(str) == variable)
        )
        if item["field"] == "annotation":
            mask &= frame["model"].astype(str) == item["model"]
        require(
            int(mask.sum()) == 1,
            f"a wording amendment of {item['case_id']} {item['field']} "
            f"matches {int(mask.sum())} rows; exactly one is required",
        )
        index = frame.index[mask][0]
        frame.loc[index, item["field"]] = amend_text(
            str(frame.loc[index, item["field"]]),
            [item],
            f"{item['case_id']} {item['field']}",
        )


def annotation_csv_text(frame) -> str:
    """The bytes triage writes for the row annotations or the case notes, and
    the freeze rebuilds: every column, in collect_audit's row order."""
    return frame.to_csv(index=False)


# the two annotation files triage writes, under the names
# the base release committed them, and the keys of their rows and notes.
ANNOTATION_CSV_NAMES = ("us_audit_row_annotations.csv", "us_case_notes.csv")
ROW_KEY = ["country", *KEY, "model"]
NOTE_KEY = ["country", *KEY]


def base_annotation_frames():
    """The base release's row annotations and case notes as committed at
    BASE_COMMIT: the text it published for each verdict, its wording
    amendments applied.

    Read with the types triage's frames have, and every cell the file leaves
    empty as empty text, so apply_adjudications can write to them and
    annotation_csv_text spells them back as the files spell them.
    """
    import io

    object_pandas()

    return tuple(
        read_csv(
            io.BytesIO(base_commit_blob(Path("annotations") / RUN_NAME / name)),
            keep_default_na=False,
        )
        for name in ANNOTATION_CSV_NAMES
    )


def annotation_text_frame(frame):
    """``frame`` as triage writes it (annotation_csv_text), read back with
    every cell as its text: the form the kept-case gate compares."""
    import io

    pd = object_pandas()

    return pd.read_csv(
        io.StringIO(annotation_csv_text(frame)), dtype=str, keep_default_na=False
    )


def _frame_case_ids(frame) -> list[str]:
    """Each row's audit case id (case_id's form)."""
    return [
        "__".join(key)
        for key in frame[NOTE_KEY].astype(str).itertuples(index=False, name=None)
    ]


def carry_kept_wording(rows, cases, unkept: frozenset[str]):
    """collect_audit's ``rows`` and ``cases`` (triage's column names), each
    case this release keeps carrying the base release's published wording.

    collect_audit writes a row's annotation from its verdict's diagnosis and a
    case note from its rationale. A case outside ``unkept`` (unkept_cases) keeps the
    seed's verdict byte for byte, and the base release's committed files hold that
    verdict's text with every wording amendment made since. So on such a case
    each row those files hold
    (base_annotation_frames, by country, scenario, output and model) takes
    their annotation, and the case note takes theirs without its
    adjudication sentence, which apply_adjudications then writes for each of
    this release's decisions. A row the files do not hold keeps the text
    collect_audit built: on a kept case, only a new model's row on a
    parse-failure-only case, which no prompt re-opens
    (verify_reopened_by_predictions). Every other column stays
    collect_audit's; verify_kept_annotations holds the result to the files.
    Returns copies.
    """
    from policybench.adjudications import _strip_adjudication_sentence

    base_rows, base_cases = base_annotation_frames()
    published_rows = dict(
        zip(
            base_rows[ROW_KEY].astype(str).itertuples(index=False, name=None),
            base_rows["annotation"],
        )
    )
    published_notes = dict(
        zip(
            base_cases[NOTE_KEY].astype(str).itertuples(index=False, name=None),
            map(_strip_adjudication_sentence, base_cases["case_annotation"]),
        )
    )
    rows, cases = rows.copy(), cases.copy()
    for frame, key, column, published in (
        (rows, ROW_KEY, "annotation", published_rows),
        (cases, NOTE_KEY, "case_annotation", published_notes),
    ):
        frame[column] = [
            text if case in unkept else published.get(found, text)
            for case, found, text in zip(
                _frame_case_ids(frame),
                frame[key].astype(str).itertuples(index=False, name=None),
                frame[column],
            )
        ]
    return rows, cases


def annotation_frames(collected: dict, unkept: frozenset[str], decisions, amendments):
    """The row annotations and case notes triage writes and the freeze
    rebuilds (verify_annotation_amendments), from collect_audit's output.

    each kept case first takes the base release's published
    wording (carry_kept_wording). apply_adjudications then gives each case
    ``decisions`` names its classes and its sentence, and amend_annotations
    replays the stage's listed amendments, which name re-opened cases only,
    finding each old wording exactly once.
    """
    from policybench.adjudications import apply_adjudications

    rows, cases = carry_kept_wording(
        collected["row"],
        collected["case"].rename(
            columns={
                "case_failure_source": "case_failure_sources",
                "case_failure_subtype": "case_failure_subtypes",
            }
        ),
        unkept,
    )
    rows, cases, _ = apply_adjudications(rows, cases, decisions)
    amend_annotations(rows, cases, amendments)
    return rows, cases


def kept_annotation_problems(
    rows, cases, unkept: frozenset[str], decisions, *, limit: int = 8
) -> list[str]:
    """Where a case this release keeps does not carry the rows and case note
    the base release published, beside this release's decisions.

    Every case the base release's committed files hold
    (base_annotation_frames) outside ``unkept`` is a kept case. Its case
    note and each row the files hold must equal theirs once this release's
    decisions on the kept cases are applied to them (apply_adjudications),
    cell for cell as triage writes them (annotation_text_frame) and in every
    column, but for the note's wrong_model_count, which must also count the
    rows the new models add, and the columns that say which value each note is
    about (ROW_VALUE_COLUMNS, CASE_VALUE_COLUMNS), which the base release's files
    don't have. A kept case may hold a row the files lack only
    for a new model, which verify_reopened_by_predictions allows on a
    parse-failure-only case alone. The gate compares no re-opened case and
    no case the files lack. At most ``limit``.
    """
    from policybench.adjudications import apply_adjudications
    from policybench.full_run_export import CASE_VALUE_COLUMNS, ROW_VALUE_COLUMNS

    base_rows, base_cases = base_annotation_frames()
    kept = {case for case in _frame_case_ids(base_cases) if case not in unkept}
    want_rows, want_notes, _ = apply_adjudications(
        base_rows.loc[[case in kept for case in _frame_case_ids(base_rows)]],
        base_cases.loc[[case in kept for case in _frame_case_ids(base_cases)]],
        [entry for entry in decisions if case_id(entry) in kept],
    )
    frames = {
        name: (annotation_text_frame(got), annotation_text_frame(want))
        for name, got, want in (
            (
                "row annotations",
                rows.drop(columns=list(ROW_VALUE_COLUMNS), errors="ignore"),
                want_rows,
            ),
            (
                "case notes",
                cases.drop(columns=list(CASE_VALUE_COLUMNS), errors="ignore"),
                want_notes,
            ),
        )
    }
    for name, (got, want) in frames.items():
        if list(got.columns) != list(want.columns):
            return [
                f"the {name}' columns {list(got.columns)} are not {BASE_RELEASE}'s "
                f"{list(want.columns)}"
            ]

    def grouped(frame, key) -> dict[tuple, list[dict]]:
        out: dict[tuple, list[dict]] = {}
        for record in frame.to_dict("records"):
            out.setdefault(tuple(record[k] for k in key), []).append(record)
        return out

    (got_rows, want_rows), (got_notes, want_notes) = frames.values()
    got_r, want_r = grouped(got_rows, ROW_KEY), grouped(want_rows, ROW_KEY)
    got_n, want_n = grouped(got_notes, NOTE_KEY), grouped(want_notes, NOTE_KEY)
    new_models = set(MODELS.values())
    problems: list[str] = []
    added: dict[str, int] = {}
    for key, found in got_r.items():
        case = "__".join(key[:3])
        if case not in kept or key in want_r:
            continue
        if key[3] in new_models and len(found) == 1:
            added[case] = added.get(case, 0) + 1
        else:
            problems.append(f"{case} {key[3]}: a row the base release does not hold")
    for key, (want, *_) in want_r.items():
        case, found = "__".join(key[:3]), got_r.get(key, [])
        if len(found) != 1:
            problems.append(f"{case} {key[3]}: {len(found)} rows, not one")
            continue
        problems += [
            f"{case} {key[3]} {column}"
            for column in want_rows.columns
            if found[0][column] != want[column]
        ]
    for key, (want, *_) in want_n.items():
        case, found = "__".join(key), got_n.get(key, [])
        if len(found) != 1:
            problems.append(f"{case} case note: {len(found)} notes, not one")
            continue
        want = {
            **want,
            "wrong_model_count": str(
                int(want["wrong_model_count"]) + added.get(case, 0)
            ),
        }
        problems += [
            f"{case} case note {column}"
            for column in want_notes.columns
            if found[0][column] != want[column]
        ]
    return problems[:limit]


def verify_kept_annotations(rows, cases, unkept: frozenset[str], decisions) -> None:
    """Refuse unless every case this release keeps carries the base release's
    published rows and case note beside this release's decisions
    (kept_annotation_problems)."""
    problems = kept_annotation_problems(rows, cases, unkept, decisions)
    require(
        not problems,
        "a case this release keeps must carry the row annotations and case note "
        "the base release published, with this release's decisions applied; "
        f"these differ: {problems}",
    )


def verify_staged_annotations(bundle: Path, unkept: frozenset[str]) -> None:
    """Export's hold on the two annotation files triage wrote.

    base_restoration_problems lets a decided kept case's classes and case note
    differ from the base's, so export, as the freeze does, holds both files to the
    staged record (verify_adjudications_applied), and holds every kept case, the
    decided one included, to the rows and case note the base release published
    with this release's decisions applied (verify_kept_annotations).
    """
    object_pandas()

    from policybench.adjudications import (
        load_adjudications,
        verify_adjudications_applied,
    )

    annotations = bundle / "annotations"
    decisions = load_adjudications(annotations / ADJUDICATIONS)
    rows, cases = (
        read_csv(annotations / name, keep_default_na=False)
        for name in ANNOTATION_CSV_NAMES
    )
    verify_adjudications_applied(rows, cases, decisions)
    verify_kept_annotations(rows, cases, unkept, decisions)


def resolve_live_base(args) -> dict:
    """The base release's payload an export compares the incumbents against.

    Before the freeze the live pointer and the committed snapshot are the base
    release's, and resolve_base checks all of them. After the freeze they are this
    release's own, so a re-export (after a fix to the staged annotations) reads
    the base release's payload from BASE_COMMIT instead and checks that it rewraps
    to the published asset (BASE_SHA256). Any other pointer is refused.
    """
    pointer = live_pointer()
    if pointer["tag"] == BASE_TAG:
        return resolve_base(args)[2]
    require(
        pointer["tag"] == RELEASE_TAG,
        "base pointer changed; review the base before staging",
    )
    return base_payload_from_commit()


def resolved_model_id(route: str) -> str:
    """The model id a provider's responses report for a registry route.

    OpenRouter reports its own id, the route after "openrouter/"; a first-party
    provider reports the bare model id, the route's last segment.
    """
    if route.startswith("openrouter/"):
        return route.removeprefix("openrouter/")
    return route.split("/")[-1]


def prepare_inputs(args, runs, base, reference) -> Path:
    """Copy immutable inputs, fold full or explicitly partial cohorts and return the
    stage's bundle."""
    pd = object_pandas()

    from policybench.config import MODELS as registry
    from policybench.config import PRICE_OVERRIDES_PER_1M
    from policybench.fold_board import fold_board

    stage = args.stage_dir
    frames = {}
    provenance = {}
    for run in runs:
        frame = read_csv(run.predictions, low_memory=False)
        verify_call_provenance(frame, run.model)
        verify_usage(frame, run.model)
        if args.partial:
            frame = frame.drop(columns=["raw_response"], errors="ignore")
        households = set(frame.scenario_id)
        require(
            len(households) == run.state["total"],
            f"state/CSV household mismatch: {run.model}",
        )
        require(
            households <= set(reference.scenario_id), f"unknown households: {run.model}"
        )
        validate_keys(
            frame, reference[reference.scenario_id.isin(households)], run.model
        )
        require(
            run.model in registry and run.model in PRICE_OVERRIDES_PER_1M,
            f"missing model registration/pricing: {run.model}",
        )
        if not args.partial:
            require(
                run.state["total"] == 100 and households == set(reference.scenario_id),
                f"full release requires 100 households: {run.model}",
            )
            require(
                not run.state.get("synthetic_partial"),
                "synthetic run state is partial only",
            )
            fingerprint = run.state.get("treatment_fingerprint")
            require(
                isinstance(fingerprint, dict)
                and fingerprint.get("model_id") == registry[run.model],
                f"missing/mismatched treatment fingerprint: {run.model}",
            )
            import freeze_snapshot as freezer
            from freeze_gpt61sol import validate_treatment

            validate_treatment(
                freezer,
                run.state,
                run.run_dir / "run_state.json",
                SNAPSHOT / "scenarios.csv",
            )
        for field in (
            "provider_resolved_model",
            "provider_response_id",
        ):
            require(
                field in frame and frame[field].notna().all(),
                f"missing {field}: {run.model}",
            )
        expected_provider = resolved_model_id(registry[run.model])
        require(
            set(frame.provider_resolved_model) == {expected_provider},
            f"unexpected provider-resolved model: {run.model}",
        )
        target = stage / "inputs" / run.slug
        target.mkdir(parents=True, exist_ok=True)
        clone_or_copy(run.predictions, target / "predictions.csv")
        clone_or_copy(run.run_dir / "run_state.json", target / "run_state.json")
        frames[run.model] = frame
        provenance[run.model] = {
            "households": len(households),
            "rows": len(frame),
            "predictions_sha256": digest(target / "predictions.csv"),
            "treatment_fingerprint": run.state.get("treatment_fingerprint"),
            "provider_resolved_models": sorted(
                frame.provider_resolved_model.dropna().unique()
            ),
            "provider_system_fingerprints": sorted(
                frame.get("provider_system_fingerprint", pd.Series(dtype=str))
                .dropna()
                .unique()
            ),
        }
    shared = set.intersection(*(set(frame.scenario_id) for frame in frames.values()))
    require(bool(shared), "no households completed by every addition")
    selected = (
        reference[reference.scenario_id.isin(shared)] if args.partial else reference
    )
    scoring = stage / "scoring"
    scoring.mkdir(exist_ok=True)
    for name in REFERENCE_FILES:
        clone_or_copy(SNAPSHOT / name, scoring / name)
    if args.partial:
        selected.to_csv(scoring / "reference_outputs.csv", index=False)
        meta = json.loads((scoring / "reference_outputs.csv.meta.json").read_text())
        meta.update(
            reference_csv_sha256=digest(scoring / "reference_outputs.csv"),
            row_count=len(selected),
            partial=True,
        )
        write_json(scoring / "reference_outputs.csv.meta.json", meta)
        scenarios = read_csv(scoring / "scenarios.csv")
        scenarios[scenarios.scenario_id.isin(shared)].to_csv(
            scoring / "scenarios.csv", index=False
        )
        exclusions = json.loads((scoring / "reference_exclusions.json").read_text())
        exclusions["exclusions"] = [
            e for e in exclusions["exclusions"] if e["scenario_id"] in shared
        ]
        write_json(scoring / "reference_exclusions.json", exclusions)
        base = base[base.scenario_id.isin(shared)]
    else:
        verify_base_reference_pins(scoring, "staged reference")
    base_path = stage / "base-predictions.csv"
    base.to_csv(base_path, index=False)
    additions = []
    for run in runs:
        path = stage / "inputs" / run.slug / "fold.csv"
        frames[run.model][frames[run.model].scenario_id.isin(shared)].to_csv(
            path, index=False
        )
        additions.append(path)
    result = fold_board(base_path, additions, scoring, stage / "fold", export=False)
    require(
        not result["excluded"] and result["models"] == BOARD_MODELS,
        f"fold refused additions: {result}",
    )
    bundle = stage / "publish" / RUN_NAME
    us = bundle / "us"
    us.mkdir(parents=True, exist_ok=True)
    require(
        not (us / "by_model").exists(), "by_model would shadow combined predictions"
    )
    clone_or_copy(stage / "fold/us/predictions.csv", us / "predictions.csv")
    if not args.partial:
        restore_run_row_text(us / "predictions.csv", runs)
    for name in REFERENCE_FILES:
        clone_or_copy(scoring / name, us / name)
    annotations = bundle / "annotations"
    annotations.mkdir(exist_ok=True)
    for name in ANNOTATION_FILES:
        # Re-preparing must not overwrite a recorded stage adjudication.
        if not (annotations / name).exists():
            clone_or_copy(ANNOTATIONS / name, annotations / name)
    write_json(stage / "model-provenance.json", provenance)
    return bundle


# --- The seed, and the cases this release re-opens ----------------------------


def seed_digest(audit: Path) -> dict[str, dict[str, str]]:
    """Each judged case's prompt and verdict sha256, keyed by case id."""
    seed = {}
    for case in sorted((audit / "cases").glob("*")):
        if not (case / "prompt.md").is_file():
            continue
        require((case / "verdict.json").is_file(), f"seed case unjudged: {case.name}")
        seed[case.name] = {
            "prompt_sha256": digest(case / "prompt.md"),
            "verdict_sha256": digest(case / "verdict.json"),
        }
    return seed


def seed_digest_text(seed: dict[str, dict[str, str]]) -> str:
    """The seed digest as a release's seed_digest.csv spells it."""
    rows = [
        f"{case},{item['prompt_sha256']},{item['verdict_sha256']}\n"
        for case, item in sorted(seed.items())
    ]
    return "case_id,prompt_sha256,verdict_sha256\n" + "".join(rows)


@lru_cache(maxsize=1)
def _published_seed_text() -> str:
    """The base release's audit as its own committed files describe it: the seed
    it started from, with every verdict it added or replaced."""
    import csv

    rows = csv.DictReader(base_commit_blob(BASE_SEED_DIGEST).decode().splitlines())
    seed = {
        row["case_id"]: {
            name: row[name] for name in ("prompt_sha256", "verdict_sha256")
        }
        for row in rows
    }
    for item in json.loads(base_commit_blob(BASE_JUDGE_PROVENANCE))["verdicts"]:
        seed[item["case_id"]] = {
            name: item[name] for name in ("prompt_sha256", "verdict_sha256")
        }
    judged = json.loads(base_commit_blob(SNAPSHOT_MANIFEST))
    judged = judged["audit_annotation_artifacts"]["judge_provenance"]["cases_judged"]
    require(
        len(seed) == judged,
        f"{BASE_RELEASE}'s files describe {len(seed)} judged cases, and its manifest "
        f"counts {judged}",
    )
    return seed_digest_text(seed)


def verify_seed(seed: dict[str, dict[str, str]]) -> None:
    """The seed must be the audit the base release published."""
    if seed_digest_text(seed) == _published_seed_text():
        return
    want = {
        line.split(",")[0]: line for line in _published_seed_text().splitlines()[1:]
    }
    have = {
        line.split(",")[0]: line for line in seed_digest_text(seed).splitlines()[1:]
    }
    differ = sorted(c for c in want.keys() | have.keys() if want.get(c) != have.get(c))
    require(
        False,
        f"the audit seed is not {BASE_RELEASE}'s: its cases, prompts or verdicts "
        f"differ on {len(differ)} cases: {differ[:8]}",
    )


def load_seed(stage: Path) -> dict[str, dict[str, str]]:
    """The seed stage.json binds, checked against the base release's own files.

    It also re-derives which cases are kept, changed and added from the
    stage's prompts and that seed, and refuses unless prompt-changes.json
    says the same: a kept case's prompt that drifts, a case moved between
    the lists, or a manifest whose wrong models the staged predictions do not
    bear out, stops every step that relies on them.
    """
    receipt = json.loads((stage / "stage.json").read_text())
    require(
        "seed" in receipt,
        "stage.json does not bind the audit seed; prepare a new stage with "
        "--audit-seed <the base release's audit>",
    )
    verify_seed(receipt["seed"])
    verify_prompt_changes(stage, receipt["seed"])
    return receipt["seed"]


def verify_prompt_changes(stage: Path, seed: dict[str, dict[str, str]]) -> None:
    """prompt-changes.json must be what the stage's prompts say against the seed.

    A case whose prompt is the seed's is kept, one whose prompt differs is changed
    and one the seed lacks is added. A new model must be among the wrong models of
    every changed or added case, unless this release leaves its engine facts out
    (ungrounded_cases), and no seed case may vanish (check_prompt_changes, as prepare
    applies it). Once this release's references are installed, a case they or a
    corrected explanation change may re-open without a new model, a case it scores
    in another way (rejudged_always) is changed whatever its prompt says, and only
    such a case may vanish: it is settled. The staged predictions must agree
    (verify_reopened_by_predictions).
    """
    evidence = verify_parse_failure_flags(stage)
    receipt = json.loads((stage / "stage.json").read_text())
    derived = check_prompt_changes(
        stage / "audit",
        {case: item["prompt_sha256"] for case, item in seed.items()},
        installed=references_installed(stage),
        ungrounded=frozenset(receipt.get(UNGROUNDED, [])),
    )
    recorded = json.loads((stage / PROMPT_CHANGES).read_text())
    differ = sorted(
        {
            case
            for key in ("kept", "changed", "added", "settled")
            for case in set(derived[key]) ^ set(recorded.get(key, []))
        }
    )
    require(
        not differ,
        f"{PROMPT_CHANGES} disagrees with the stage's prompts and the bound "
        f"seed on {len(differ)} cases: {differ[:8]}",
    )
    verify_reopened_by_predictions(stage, derived, evidence=evidence)


def verify_parse_failure_flags(stage: Path):
    """A parse-only case has no numeric prediction among its actual wrong rows."""
    pd = object_pandas()

    from policybench.audit import _case_id, _load_manifest
    from policybench.case_annotations import wrong_prediction_rows

    us = stage / "publish" / RUN_NAME / "us"
    require_combined_predictions(us.parent)
    wrong = wrong_prediction_rows(us, prediction_reader=load_combined_predictions)
    manifest = _load_manifest(stage / "audit")
    parse_only = {
        _case_id(us.name, str(scenario), str(variable)): bool(
            pd.to_numeric(rows["prediction"], errors="coerce").isna().all()
        )
        for (scenario, variable), rows in wrong.groupby(KEY, sort=False)
    }
    differ = [
        case
        for case, row in manifest.items()
        if case not in parse_only
        or row.get("parse_failure_only") is not parse_only[case]
    ]
    require(
        not differ,
        "audit parse_failure_only disagrees with staged predictions: "
        f"{sorted(differ)[:8]}",
    )
    return wrong, manifest


def verify_reopened_by_predictions(
    stage: Path, derived: dict[str, list], *, evidence: tuple | None = None
) -> None:
    """The manifest's claim that a new model re-opened a case must hold.

    cases.jsonl is editable, so re-score the staged predictions against the
    staged references and accepted answers with wrong_prediction_rows, the rule
    prepare_audit used to list each case's wrong models. A changed or added case
    must list the new model exactly when its prediction is wrong; any other case it
    gets wrong must be parse-failure-only as the manifest records it, so a
    kept case needs the new model's prediction right. The staged references
    are the installed build's (verify_reference_pins), and the rule scores every
    output, an excluded one included, so the exclusion record changes no case's
    wrong models.
    """
    from policybench.audit import _case_id

    us = stage / "publish" / RUN_NAME / "us"
    wrong, manifest = (
        verify_parse_failure_flags(stage) if evidence is None else evidence
    )
    reopened = {*derived["changed"], *derived["added"]}
    parse_only = {case for case, row in manifest.items() if row["parse_failure_only"]}
    differ = set()
    for model in MODELS.values():
        rows = wrong[wrong.model == model]
        missed = {
            _case_id(us.name, str(scenario), str(variable))
            for scenario, variable in zip(rows.scenario_id, rows.variable)
        }
        differ |= {
            case
            for case in reopened
            if (model in manifest[case]["wrong_models"]) != (case in missed)
        }
        differ |= missed - reopened - parse_only
    require(
        not differ,
        f"the audit manifest's wrong models disagree with the staged "
        f"predictions of {sorted(MODELS.values())} on {len(differ)} cases: "
        f"{sorted(differ)[:8]}",
    )


def check_seed(args) -> None:
    """--step bind-seed: check the read-only seed, and the grounding when given,
    against the base release's own files, and write nothing. prepare checks both
    again and binds the seed in stage.json."""
    require(args.audit_seed is not None, "bind-seed needs --audit-seed")
    seed = seed_digest(args.audit_seed)
    verify_seed(seed)
    if args.grounding is not None:
        verify_grounding(args.grounding)
    print(
        f"The audit seed is {BASE_RELEASE}'s: {len(seed)} judged cases; prepare "
        "binds it"
    )


def verify_grounding(path: Path) -> None:
    require(
        digest(path) == GROUNDING_SHA256,
        "grounding differs from the one every judged case was rendered with",
    )


def explanation_rows(raw: bytes) -> dict[tuple[str, str], tuple]:
    """Each output's row of a reference-explanations file, as text."""
    import io

    pd = object_pandas()
    frame = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False)
    return {
        (row.scenario_id, row.variable): tuple(row)
        for row in frame.itertuples(index=False)
    }


def reworded_since_seed() -> frozenset[str]:
    """The cases whose committed reference explanation differs between the
    seed's release (SEED_RELEASE_COMMIT) and the base (BASE_COMMIT).

    Refuses unless they are exactly REWORDED_SINCE_SEED, so a change to any
    other explanation since the seed stops prepare instead of re-opening a
    case nobody reviewed.
    """

    def explanations(commit: str) -> dict[tuple[str, str], tuple]:
        result = git_output("show", f"{commit}:{REFERENCE_EXPLANATIONS}")
        require(
            result.returncode == 0,
            f"cannot read {REFERENCE_EXPLANATIONS} at {commit[:12]}: "
            f"{result.stderr.decode().strip()}",
        )
        return explanation_rows(result.stdout)

    before = explanations(SEED_RELEASE_COMMIT)
    after = explanations(BASE_COMMIT)
    require(set(before) == set(after), "explanation keys changed since the seed")
    derived = frozenset(
        output_case(key) for key, row in after.items() if before[key] != row
    )
    require(
        derived == REWORDED_SINCE_SEED,
        "reference explanations changed since the seed outside the pinned "
        f"set: {sorted(derived ^ REWORDED_SINCE_SEED)}",
    )
    return derived


def rejudged_always() -> frozenset[str]:
    """The cases this release judges again whatever their prompts say: the outputs it
    scores in another way than the base release (rescored_outputs). The verdict there
    was given on another reference, on one answer where several now count, or on an
    output that wasn't scored."""
    return frozenset(map(output_case, rescored_outputs()))


def reworked_cases() -> frozenset[str]:
    """The cases whose content this release changes itself. A reference that moved
    within a cent, or an explanation the spec corrects, has its case judged again if a
    model missed the output and the prompt shows the change. An output it scores in
    another way has its case judged again whenever a model missed it
    (rejudged_always)."""
    return (
        UPGRADED_CASES
        | {output_case(key) for key in corrected_explanations()}
        | rejudged_always()
    )


def check_prompt_changes(
    audit: Path,
    seeded: dict[str, str],
    *,
    installed: bool = False,
    ungrounded: frozenset[str] = frozenset(),
) -> dict[str, list]:
    """Only a case a new model joins, or one this release's own references and
    explanations change, may change or appear.

    The seed's prompts re-render byte-identically from the base release's
    committed snapshot and the pinned grounding, so an incumbent-only case whose
    prompt differs (or that is new) means an input changed under the carried-over
    verdicts. ``ungrounded`` are the cases whose row of the grounding this release
    leaves out (ungrounded_cases). Their prompts change from prepare on, and none of
    them is kept. ``installed`` says the stage holds this release's references: only
    then may a case in reworked_cases re-open without a new model, and only then are
    those in rejudged_always judged again or settled.
    """
    manifest = [
        json.loads(line) for line in (audit / "cases.jsonl").read_text().splitlines()
    ]
    prompts = {
        item["case_id"]: digest(audit / "cases" / item["case_id"] / "prompt.md")
        for item in manifest
        if not item["parse_failure_only"]
    }
    reworded = reworded_since_seed() | (reworked_cases() if installed else ungrounded)
    again = rejudged_always() if installed else frozenset()
    changes = classify_prompt_changes(manifest, prompts, seeded, reworded, again)
    carried = sorted(ungrounded.intersection(changes["kept"]))
    require(
        not carried,
        "a carried verdict's case has no engine facts in its prompt any more: "
        f"{carried[:8]}",
    )
    return changes


def classify_prompt_changes(
    manifest: list[dict],
    prompts: dict[str, str],
    seeded: dict[str, str],
    reworded: frozenset[str],
    again: frozenset[str] = frozenset(),
) -> dict[str, list]:
    """check_prompt_changes' rule on a manifest and its prompts' sha256. ``again``
    are the cases judged again whatever their prompts say."""
    new_models = set(MODELS.values())
    changed, added, kept, offending = [], [], [], []
    for item in manifest:
        if item["parse_failure_only"]:
            continue
        case = item["case_id"]
        prompt = prompts[case]
        if seeded.get(case) == prompt and case not in again:
            kept.append(case)
            continue
        (changed if case in seeded else added).append(case)
        if not new_models & set(item["wrong_models"]) and case not in reworded | again:
            offending.append(case)
    require(
        not offending,
        "incumbent-only case prompts changed against the seed (grounding, "
        f"references or annotations differ): {offending[:8]}",
    )
    # Adding a model can't remove a wrong answer. Only accepted answers and a
    # corrected reference can turn every wrong answer to an output right, so any
    # other judged case that vanishes means an input is wrong, and its verdict and
    # decision would vanish with it.
    vanished = sorted(set(seeded) - {*kept, *changed})
    lost = [case for case in vanished if case not in again]
    require(
        not lost,
        f"judged cases of {BASE_RELEASE} vanished from the audit, and their verdicts "
        f"with them: {lost[:8]}",
    )
    return {"kept": kept, "changed": changed, "added": added, "settled": vanished}


def prepare_cases(args, bundle) -> dict[str, dict[str, str]]:
    """Seed a private audit; changed prompts invalidate copied verdicts.

    Returns the seed digest, which main binds in stage.json.
    """
    from policybench.audit import prepare_audit

    require(
        args.audit_seed is not None and args.grounding is not None,
        "prepare needs --audit-seed and --grounding (read-only sources)",
    )
    verify_grounding(args.grounding)
    require_combined_predictions(bundle)
    audit = args.stage_dir / "audit"
    # Compare against the read-only seed so a retried
    # prepare cannot mistake its own earlier rendering for the seed.
    seed = seed_digest(args.audit_seed)
    verify_seed(seed)
    seeded = {case: item["prompt_sha256"] for case, item in seed.items()}
    if not audit.exists():
        for source in sorted((args.audit_seed / "cases").glob("*")):
            if not (source / "prompt.md").is_file():
                continue
            target = audit / "cases" / source.name
            target.mkdir(parents=True)
            for name in ("prompt.md", "verdict.json", "verdict.meta.json", "codex.log"):
                if (source / name).is_file():
                    clone_or_copy(source / name, target / name)
    clone_or_copy(args.grounding, args.stage_dir / GROUNDING_COPY)
    prepare_audit(
        bundle / "us",
        audit,
        grounding_lookup=grounding_lookup(args.grounding, rescored_outputs()),
        template_version=JUDGE_TEMPLATE_VERSION,
        prediction_reader=load_combined_predictions,
    )
    ungrounded = frozenset(ungrounded_cases(args.grounding))
    changes = check_prompt_changes(audit, seeded, ungrounded=ungrounded)
    write_json(
        args.stage_dir / "prompt-changes.json",
        {key: sorted(value) for key, value in changes.items()},
    )
    pending = validate_verdicts(audit, remove_invalid=True, seed=seed)
    write_json(args.stage_dir / "pending.json", pending)
    print(
        f"Prepared audit: {len(changes['kept'])} prompts unchanged, "
        f"{len(changes['changed'])} changed and {len(changes['added'])} new; "
        f"{len(ungrounded)} rows of the grounding left out; "
        f"{len(pending)} cases need a verdict from {JUDGE_MODEL}"
    )
    return seed


# --- The judge ----------------------------------------------------------------


def pinned_answers(stage: Path):
    """Every model's answers from their pinned sources: the base release's from its
    commit, and each new model's from the run files INPUT_PINS names."""
    pd = object_pandas()

    from policybench.full_run_export import PREDICTION_KEY_DTYPES

    verify_input_pins(stage)
    columns = {
        "usecols": lambda column: column != "raw_response",
        "dtype": PREDICTION_KEY_DTYPES,
        "low_memory": False,
    }
    runs = [stage / "inputs" / slug / "predictions.csv" for slug in MODELS]
    return pd.concat(
        [
            base_snapshot_frame("predictions.csv.gz", **columns),
            *(read_csv(path, **columns) for path in runs),
        ],
        ignore_index=True,
    )


def release_prompt(
    case, seed: dict[str, dict[str, str]], again: frozenset[str] = frozenset()
) -> str:
    """The prompt a judged case has in this release: the ``seed``'s own where the
    case still renders to it, because its verdict then stands, and otherwise the case
    on this release's template. No verdict stands on a case judged ``again``."""
    from policybench.audit import render_case_prompt
    from policybench.judge_template import JUDGE_TEMPLATE_HEADERS

    stands = {} if case.case_id in again else seed.get(case.case_id, {})
    kept = stands.get("prompt_sha256")
    for version in JUDGE_TEMPLATE_HEADERS:
        prompt = render_case_prompt(case, template_version=version)
        if text_sha256(prompt) == kept:
            return prompt
    return render_case_prompt(case, template_version=JUDGE_TEMPLATE_VERSION)


def verify_rendered_audit(stage: Path, seed: dict[str, dict[str, str]]) -> None:
    """Everything the judge reads in the stage is what its pinned sources give.

    The runner reads the answer form (schema.json), the case list (cases.jsonl) and
    each case's prompt.md. All three are built again here, and must be the stage's
    bytes. Their sources are the pinned answers (pinned_answers), the installed
    build's references and accepted answers with the base release's scenarios, this
    release's reference explanations, the grounding less the rows this release leaves
    out (verify_ungrounded) and the published ``seed`` (release_prompt). A hash
    saved in the stage proves nothing: it can be edited together with the file it
    describes. The stage's own annotation files hold nothing these three show.
    """
    from policybench.audit import AUDIT_OUTPUT_SCHEMA, build_audit_cases

    bundle, audit = stage / "publish" / RUN_NAME, stage / "audit"
    verify_reference_pins(bundle / "us", "staged reference")
    verify_staged_explanations(bundle)
    grounding = stage / GROUNDING_COPY
    require(grounding.is_file(), f"the stage has no {GROUNDING_COPY}; prepare again")
    verify_grounding(grounding)
    verify_ungrounded(stage, grounding)
    answers = pinned_answers(stage)
    cases = build_audit_cases(
        bundle / "us",
        grounding_lookup=grounding_lookup(grounding, rescored_outputs()),
        prediction_reader=lambda _: answers,
    )
    rows = {case.case_id: case.to_manifest_row() for case in cases}
    again = rejudged_always()
    want = {
        "schema.json": json.dumps(AUDIT_OUTPUT_SCHEMA, indent=2),
        "cases.jsonl": "".join(json.dumps(row) + "\n" for row in rows.values()),
    }
    for case in cases:
        if not rows[case.case_id]["parse_failure_only"]:
            want[f"cases/{case.case_id}/prompt.md"] = release_prompt(case, seed, again)
    found = {
        *(str(path.relative_to(audit)) for path in audit.glob("cases/*/prompt.md")),
        *(name for name in ("schema.json", "cases.jsonl") if (audit / name).is_file()),
    }
    differ = sorted(found ^ want.keys()) + sorted(
        name
        for name in found & want.keys()
        if (audit / name).read_bytes() != want[name].encode()
    )
    require(
        not differ,
        "the audit is not what the pinned answers, references, explanations and "
        f"grounding give on {len(differ)} files: {differ[:8]}; prepare a new stage",
    )


def set_aside(audit: Path, case_id: str, reason: str) -> None:
    """Move a case's verdict, sidecar and judge evidence out of the audit.

    They go to <stage>/rejected-verdicts/<case>/<UTC time>/ with the judge's
    envelope, log and transcript, so a re-judge never destroys the verdict it
    replaces or the record of how it was made.
    """
    from datetime import datetime, timezone

    case = audit / "cases" / case_id
    names = (
        "verdict.json",
        "verdict.meta.json",
        "claude.json",
        "claude.log",
        "claude.transcript.jsonl",
    )
    files = [case / name for name in names]
    if not any(path.exists() for path in files[:2]):
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = audit.parent / "rejected-verdicts" / case_id / stamp
    target.mkdir(parents=True)
    (target / "reason.txt").write_text(reason + "\n")
    for path in files:
        if path.exists():
            os.replace(path, target / path.name)


def judge_identity_problems(meta: dict) -> list[str]:
    """Why a sidecar does not show this release's judge; [] if it does.

    The judge step requests JUDGE_MODEL through JUDGE_RUNNER, which records
    the request, the models the CLI reports having used (that model alone),
    itself, and the moment the verdict was written as an ISO 8601 timestamp
    in UTC (judged_at_utc).
    """
    from datetime import datetime, timedelta

    problems = []
    if meta.get("judge_model_requested") != JUDGE_MODEL:
        problems.append(
            f"judge_model_requested {meta.get('judge_model_requested')!r}; "
            f"expected {JUDGE_MODEL!r}"
        )
    if meta.get("judge_model_reported") != [JUDGE_MODEL]:
        problems.append(
            f"judge_model_reported {meta.get('judge_model_reported')!r}; "
            f"expected {[JUDGE_MODEL]!r}"
        )
    if meta.get("judge_runner") != JUDGE_RUNNER:
        problems.append(
            f"judge_runner {meta.get('judge_runner')!r}; expected {JUDGE_RUNNER!r}"
        )
    stamp = meta.get("judged_at_utc")
    try:
        moment = datetime.fromisoformat(stamp) if isinstance(stamp, str) else None
    except ValueError:
        moment = None
    if moment is None or moment.utcoffset() != timedelta(0):
        problems.append(f"judged_at_utc {stamp!r} is not an ISO 8601 timestamp in UTC")
    return problems


def verify_verdict_inventory(audit: Path) -> tuple[str, ...]:
    """Refuse verdicts outside the manifest's judged case directories.

    Parse-only cases have no judge, so their directories cannot contribute
    verdicts either. The release receipt binds this manifest and every listed
    judged case; no other directory may become published provenance.
    """
    manifest = audit / "cases.jsonl"
    judged = (
        {
            item["case_id"]
            for item in map(json.loads, manifest.read_text().splitlines())
            if not item["parse_failure_only"]
        }
        if manifest.is_file()
        else set()
    )
    cases = audit / "cases"
    linked = sorted(
        str(path.relative_to(cases))
        for path in cases.rglob("*")
        if path.is_symlink() and path.is_dir()
    )
    require(
        not linked, f"audit case directory symlinks are not permitted: {linked[:8]}"
    )
    verdicts = {
        str(path.parent.relative_to(cases))
        for path in cases.rglob("verdict.json")
        if path.is_file()
    }
    if cases.is_dir():
        # Include direct symlinked directories, which rglob does not recurse
        # into but the shared whole-tree tally would otherwise discover.
        verdicts.update(
            str(directory.relative_to(cases))
            for directory in cases.iterdir()
            if (directory / "verdict.json").is_file()
        )
    extra = sorted(verdicts - judged)
    require(
        not extra,
        "verdict-bearing directories are not manifest-listed judged cases: "
        f"{extra[:8]}",
    )
    return tuple(sorted(judged))


def validate_verdicts(
    audit: Path,
    remove_invalid: bool = False,
    seed: dict[str, dict[str, str]] | None = None,
    reasons: dict[str, str] | None = None,
    again: frozenset[str] | None = None,
) -> list[str]:
    """Validate schema, model coverage and each verdict's binding to its bytes.

    Every judged verdict's sidecar must carry the verdict's own sha256. A case
    whose prompt is the seed's (``seed``, as stage.json binds it) carries its
    seed verdict over: the verdict must be the seed's, byte for byte, and any
    prompt_sha256 its sidecar records must match. A case judged ``again``
    (rejudged_always, once the stage holds this release's references) carries
    nothing over, whatever its prompt says, and the seed's own verdict is refused
    there. Every other verdict is new
    and must record the sha256 of the prompt it judged and template
    JUDGE_TEMPLATE_VERSION. Every judged case's prompt must begin with the
    header of the version its sidecar records
    (policybench.audit.template_version_problems), so a new verdict's sidecar
    cannot claim v2 for a prompt rendered on another version. Every new
    verdict, and any verdict naming a new model, also needs this release's
    judge identity (judge_identity_problems): a case re-opened because the
    installed build moved its reference is held to it even when only
    incumbents answered it wrong. Every non-carried verdict also needs the
    hardened runner's isolation, token authentication and a transcript bound
    to its prompt and answer (judge_isolation_problems). Returns the pending cases;
    ``remove_invalid`` sets their verdicts aside, and ``reasons`` is filled with what
    is wrong with each. A carried-over verdict that fails is refused outright: a
    re-judge cannot restore it.
    """
    import jsonschema

    from policybench.audit import template_version_problems
    from policybench.judge_template import recorded_template_version

    schema = json.loads((audit / "schema.json").read_text())
    manifest = {
        item["case_id"]: item
        for item in map(json.loads, (audit / "cases.jsonl").read_text().splitlines())
    }
    seed = seed or {}
    if again is None:
        staged = (audit.parent / "stage.json").is_file()
        installed = staged and references_installed(audit.parent)
        again = rejudged_always() if installed else frozenset()
    forms = judge_forms(audit)
    templates = dict(template_version_problems(audit))
    pending, refused = [], []
    for case_id, item in manifest.items():
        if item["parse_failure_only"]:
            continue
        path = audit / "cases" / case_id / "verdict.json"
        meta_path = path.with_name("verdict.meta.json")
        prompt = path.with_name("prompt.md")
        carried = (
            case_id in seed
            and case_id not in again
            and prompt.is_file()
            and digest(prompt) == seed[case_id]["prompt_sha256"]
        )
        try:
            blob = path.read_bytes()
            verdict = json.loads(blob)
            jsonschema.validate(verdict, schema)
            names = [m["model"] for m in verdict["models"]]
            if len(names) != len(set(names)) or set(names) != set(item["wrong_models"]):
                raise ValueError("wrong model coverage")
            meta = json.loads(meta_path.read_text()) if meta_path.is_file() else {}
            if not isinstance(meta, dict):
                raise ValueError("verdict provenance is not an object")
            if meta.get("verdict_sha256") != hashlib.sha256(blob).hexdigest():
                raise ValueError("the sidecar is not bound to this verdict")
            if case_id in templates:
                raise ValueError(f"judge template: {templates[case_id]}")
            bound = meta.get("prompt_sha256")
            if carried:
                if hashlib.sha256(blob).hexdigest() != seed[case_id]["verdict_sha256"]:
                    raise ValueError("a carried-over verdict is not the seed's")
                if bound is not None and bound != digest(prompt):
                    raise ValueError("verdict is bound to a different prompt")
            elif (
                hashlib.sha256(blob).hexdigest()
                == seed.get(case_id, {}).get("verdict_sha256")
                and case_id in again
            ):
                raise ValueError(
                    f"the verdict is still {BASE_RELEASE}'s, and this release "
                    "scores the output in another way"
                )
            elif bound != digest(prompt):
                raise ValueError("a new verdict is not bound to this prompt")
            elif recorded_template_version(meta) != JUDGE_TEMPLATE_VERSION:
                # A new or re-opened case is rendered on this release's
                # template, and its judge must have read that version: the
                # sidecar records it, and the prompt's header (checked above)
                # is that version's.
                raise ValueError(
                    f"a new verdict is not on judge template v{JUDGE_TEMPLATE_VERSION}"
                )
            # Every verdict judged for this release, whichever models it names:
            # a case the installed build re-opened may list incumbents alone.
            if not carried or set(names) & set(MODELS.values()):
                identity = judge_identity_problems(meta)
                if identity:
                    raise ValueError(
                        f"missing or mismatched {JUDGE_MODEL} provenance: "
                        + "; ".join(identity)
                    )
            if not carried:
                isolation = judge_isolation_problems(
                    path.parent, meta, prompt.read_bytes(), verdict, forms.get(case_id)
                )
                if isolation:
                    raise ValueError(
                        "missing or invalid judge isolation: " + "; ".join(isolation)
                    )
        except (OSError, ValueError, jsonschema.ValidationError) as error:
            if carried:
                refused.append(f"{case_id} ({error})")
                continue
            pending.append(case_id)
            if reasons is not None:
                reasons[case_id] = str(error) if path.is_file() else "no verdict"
            if remove_invalid:
                set_aside(audit, case_id, f"invalid: {error}")
    require(
        not refused,
        f"{len(refused)} carried-over verdicts differ from the seed's; a stage "
        f"input changed after prepare: {refused[:4]}",
    )
    return sorted(pending)


def require_verdicts(stage: Path) -> None:
    """Every judged case has a valid verdict, or the step stops and says which ones
    don't and why."""
    reasons: dict[str, str] = {}
    pending = validate_verdicts(stage / "audit", seed=load_seed(stage), reasons=reasons)
    listed = "; ".join(f"{case} ({reasons.get(case)})" for case in pending[:4])
    require(
        not pending,
        f"missing or invalid verdicts; run judge. {len(pending)} cases: {listed}",
    )


def account_data(value, at: str, keys: bool = True) -> list[str]:
    """Where ``value`` carries an e-mail address or a key naming an account.

    Any key that matches ACCOUNT_KEY (unless ``keys`` is false), and any key
    or string that holds an e-mail address (EMAIL_ADDRESS), at any depth;
    ``at`` names ``value``.
    """
    hits = []
    if isinstance(value, dict):
        for key, item in value.items():
            where = f"{at}.{key}"
            if keys and ACCOUNT_KEY.search(str(key)):
                hits.append(f"key {where}")
            if EMAIL_ADDRESS.search(str(key)):
                hits.append(f"an e-mail address in key {where}")
            hits += account_data(item, where, keys)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            hits += account_data(item, f"{at}[{index}]", keys)
    elif isinstance(value, str) and EMAIL_ADDRESS.search(value):
        hits.append(f"an e-mail address at {at}")
    return hits


def outside_the_judge(event: dict, prompt: str | None) -> dict:
    """``event`` without the judged prompt's own user message or the judge's
    words: the text of a user event that is exactly ``prompt``, and the content
    of an assistant turn. The account-data rule reads everything else."""
    message = event.get("message")
    if isinstance(message, dict) and (
        event.get("type") == "assistant"
        or (
            event.get("type") == "user"
            and prompt is not None
            and message.get("content") == prompt
        )
    ):
        rest = {key: value for key, value in message.items() if key != "content"}
        return {**event, "message": rest}
    return event


def transcript_problems(
    path: Path, effort: str, prompt: bytes, verdict: object, form: str | None
) -> list[str]:
    """Why a judge's transcript does not show an isolated judge; [] if it does.

    A Python port of the transcript checks in scripts/run_audit_claude.sh
    (extract_verdict): no tool call but StructuredOutput, no event of a type
    outside its EVENT_TYPES (JUDGE_EVENT_TYPES), no context attachment outside
    its ATTACHMENTS (JUDGE_ATTACHMENTS; so no skill listing and no
    credential_org record), a session context that is empty (no account e-mail
    or git status), no account data anywhere outside the prompt's own user
    message and the judge's own turns (account_data, outside_the_judge), no
    working directory inside a git repository, every assistant turn at
    ``effort``, no advisor model, and
    user events that are exactly one text message, the case's ``prompt``
    (prompt.md's bytes, decoded as UTF-8), besides Claude Code's own nudge
    (JUDGE_PROMPT_NUDGE) and the result of the judge's StructuredOutput call.
    It also requires the one answer policybench.judge_answer describes: a single
    StructuredOutput call in the judge's own turn, on the case's form (``form``,
    its sha256), whose input is the published ``verdict`` (verdict.json, parsed).
    Every turn, and every reminder of its model, must name JUDGE_MODEL.
    """
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return ["no transcript"]
    try:
        text = prompt.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    problems, calls, events = [], [], []
    # The user events: text messages (the prompt) and everything else (which
    # may only answer the judge's own StructuredOutput calls, by id).
    texts, others, answers = [], [], set()

    def answer(part: dict) -> bool:
        return part.get("type") == "tool_use" and part.get("name") == "StructuredOutput"

    for number, line in enumerate(lines, 1):
        try:
            event = json.loads(line)
        except ValueError:
            problems.append(f"transcript line {number} is not JSON")
            continue
        if not isinstance(event, dict):
            problems.append(f"transcript line {number} is not an event")
            continue
        events.append(event)
        if event.get("type") not in JUDGE_EVENT_TYPES:
            problems.append(f"an event of type {event.get('type')!r}")
        problems += account_data(outside_the_judge(event, text), f"line {number}")
        if event.get("type") == "attachment":
            attachment = event.get("attachment") or {}
            kind = attachment.get("type")
            if kind not in JUDGE_ATTACHMENTS:
                problems.append(f"a {kind!r} attachment")
            if kind == "environment" and (attachment.get("snapshot") or {}).get(
                "isGitRepo"
            ):
                problems.append("a working directory inside a git repository")
            context = attachment.get("context")
            if kind == "session_context" and context != {}:
                carried = sorted(context) if isinstance(context, dict) else context
                problems.append(f"a session context carrying {carried!r}")
        if event.get("type") == "assistant":
            if event.get("effort") != effort:
                problems.append(f"a turn at effort {event.get('effort')!r}")
            if event.get("advisorModel"):
                problems.append(f"advisor model {event.get('advisorModel')!r}")
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if event.get("type") == "user":
            if not isinstance(content, str):
                others.append(content)
            elif not (event.get("isMeta") is True and content == JUDGE_PROMPT_NUDGE):
                texts.append(content)
        for part in content if isinstance(content, list) else []:
            if not isinstance(part, dict):
                continue
            if str(part.get("type", "")).endswith("tool_use"):
                calls.append(part)
                if event.get("type") == "assistant" and answer(part):
                    answers.add(part.get("id"))

    other = [part.get("name") or part.get("type") for part in calls if not answer(part)]
    if other:
        problems.append(f"tool calls {other}")
    problems += answer_problems(events, verdict, form)
    if named := other_models(events, {JUDGE_MODEL}):
        problems.append(
            f"its turns or model reminders name {named}, not {JUDGE_MODEL} alone"
        )
    if len(texts) != 1:
        problems.append(f"{len(texts)} user text messages; only the prompt is allowed")
    elif text is None or texts[0] != text:
        problems.append("its user message is not prompt.md")
    if not all(
        isinstance(content, list)
        and content
        and all(
            isinstance(part, dict)
            and part.get("type") == "tool_result"
            and part.get("tool_use_id") in answers
            for part in content
        )
        for content in others
    ):
        problems.append("a user event that is not a StructuredOutput call's result")
    return problems


def judge_answer_forms(audit: Path) -> dict[str, dict]:
    """The answer form scripts/run_audit_claude.sh gives each case's judge:
    schema.json, held to the models the case lists."""
    schema = json.loads((audit / "schema.json").read_text())
    forms = {}
    for line in (audit / "cases.jsonl").read_text().splitlines():
        item = json.loads(line)
        form = copy.deepcopy(schema)
        listed = form["properties"]["models"]
        listed["minItems"] = listed["maxItems"] = len(item["wrong_models"])
        listed["items"]["properties"]["model"]["enum"] = list(item["wrong_models"])
        forms[item["case_id"]] = form
    return forms


def judge_forms(audit: Path) -> dict[str, str]:
    """The sha256 of each case's answer form."""
    return {case: form_sha256(form) for case, form in judge_answer_forms(audit).items()}


def judge_isolation_problems(
    case: Path, meta: dict, prompt: bytes, verdict: object, form: str | None
) -> list[str]:
    """Every verdict judged for this release uses the hardened isolated runner, at
    JUDGE_EFFORT in its sidecar and in every turn of its transcript, and gave its
    judge the approved system prompt (JUDGE_SYSTEM_SHA256) and the case's own answer
    form (``form``, from judge_forms)."""
    problems = []
    if form is None or meta.get("judge_schema_sha256") != form:
        problems.append(
            f"the judge read another answer form: {meta.get('judge_schema_sha256')!r}, "
            f"and the case's is {form!r}"
        )
    if meta.get("judge_effort") != JUDGE_EFFORT:
        problems.append(
            f"judged at effort {meta.get('judge_effort')!r}, not {JUDGE_EFFORT!r}"
        )
    if "judge_isolation" not in meta:
        problems.append("the verdict is not isolated (sidecar lacks judge_isolation)")
    auth = meta.get("judge_auth")
    if not isinstance(auth, dict) or auth.get("method") not in (
        "oauth_token",
        "api_key",
    ):
        problems.append(
            "the sidecar does not record an isolated token or first-party API key "
            f"login (judge_auth method oauth_token/api_key): {auth!r}"
        )
    transcript = case / "claude.transcript.jsonl"
    problems += transcript_problems(transcript, JUDGE_EFFORT, prompt, verdict, form)
    try:
        read = system_prompt_sha256(
            [json.loads(line) for line in transcript.read_text().splitlines()]
        )
    except (OSError, ValueError, AttributeError):
        return problems  # transcript_problems has said why it can't be read
    if read != [JUDGE_SYSTEM_SHA256]:
        problems.append(f"the judge read another system prompt: {read}")
    return problems


def withhold_addresses(value):
    """``value`` with every e-mail address in it replaced by WITHHELD_ADDRESS."""
    if not isinstance(value, str):
        return value
    return EMAIL_ADDRESS.sub(WITHHELD_ADDRESS, value)


def verify_judge_provenance(
    cases_dir: Path, rejudged: frozenset[str], record_path: Path
) -> None:
    """The published judge provenance must describe the staged new verdicts.

    The record (JUDGE_PROVENANCE) lists every case this release judged, each
    once, with its verdict's and prompt's sha256, its group and whether its
    judge ran isolated, and its sidecar's judge_effort, judge_model_reported,
    judged_at_utc and judge_account_declared (JUDGE_SIDECAR_FIELDS), an
    e-mail address in any of them withheld as WITHHELD_ADDRESS. The record and
    each entry carry exactly their listed keys (JUDGE_PROVENANCE_KEYS,
    JUDGE_PROVENANCE_ENTRY_KEYS), its counts are the tally of the entries'
    groups, and it names no e-mail address anywhere, for it is public. Each
    entry's hashes must be the staged verdict's and prompt's, and its other
    fields its sidecar's. Its group must be PROVENANCE_GROUPS' group for the
    sidecar's declared account; an unlisted account is refused. Every entry
    must be isolated: its sidecar records
    judge_isolation from scripts/run_audit_claude.sh's hardened runner, and
    its group says "isolated: ". Every verdict's sidecar must record a token login
    (judge_auth.method oauth_token), and its transcript,
    claude.transcript.jsonl, must pass the runner's transcript checks
    (transcript_problems), its prompt and verdict included: the one user
    text message must be the staged prompt.md, and the one accepted
    StructuredOutput answer the staged verdict.json. Every transcript must record
    the approved system prompt alone (JUDGE_SYSTEM_SHA256). The record's note must
    be the one its entries give (provenance_note), so it states nothing the
    entries do not record.
    """
    record = json.loads(record_path.read_text())
    entries = record.get("verdicts") if isinstance(record, dict) else None
    require(
        isinstance(entries, list) and all(isinstance(e, dict) for e in entries),
        f"{JUDGE_PROVENANCE_PATH} lists no verdicts",
    )
    require(
        set(record) == JUDGE_PROVENANCE_KEYS,
        f"{JUDGE_PROVENANCE_PATH} has keys {sorted(record)}; expected "
        f"{sorted(JUDGE_PROVENANCE_KEYS)}",
    )
    addresses = account_data(record, "record", keys=False)
    require(
        not addresses,
        f"{JUDGE_PROVENANCE_PATH} is public and names {addresses[:4]}; withhold "
        f"each e-mail address as {WITHHELD_ADDRESS!r}",
    )
    named = [entry.get("case_id") for entry in entries]
    require(
        len(named) == len(set(named)) and set(named) == set(rejudged),
        f"{JUDGE_PROVENANCE_PATH} does not list each re-opened case once: "
        f"{sorted(set(named) ^ set(rejudged))[:4]}",
    )
    tally: dict = {}
    for entry in entries:
        group = entry.get("group")
        tally[group] = tally.get(group, 0) + 1
    require(
        record["counts"] == tally,
        f"{JUDGE_PROVENANCE_PATH} counts {record['counts']!r} are not the tally "
        f"of its entries' groups {tally!r}",
    )
    require(
        record["note"] == provenance_note(entries),
        f"{JUDGE_PROVENANCE_PATH}'s note is not the one its entries give "
        f"(provenance_note): {record['note']!r}",
    )
    wrong, forms = [], judge_forms(cases_dir.parent)
    for entry in entries:
        case = cases_dir / entry["case_id"]
        try:
            meta = json.loads((case / "verdict.meta.json").read_text())
            verdict = json.loads((case / "verdict.json").read_text())
            prompt = (case / "prompt.md").read_bytes()
            problems = []
            if entry.get("verdict_sha256") != digest(case / "verdict.json"):
                problems.append("the record names another verdict")
            if entry.get("prompt_sha256") != hashlib.sha256(prompt).hexdigest():
                problems.append("the record names another prompt")
        except (OSError, ValueError) as error:
            wrong.append(f"{entry['case_id']}: {error}")
            continue
        if set(entry) != JUDGE_PROVENANCE_ENTRY_KEYS:
            problems.append(f"the entry has keys {sorted(entry)}")
        meta = meta if isinstance(meta, dict) else {}
        for field in JUDGE_SIDECAR_FIELDS:
            expected = withhold_addresses(meta.get(field))
            if entry.get(field) != expected:
                problems.append(
                    f"its {field} {entry.get(field)!r} is not the sidecar's "
                    f"{expected!r}"
                )
        isolated = "judge_isolation" in meta
        group = entry.get("group")
        if not isinstance(group, str) or group.startswith("isolated: ") != isolated:
            problems.append(f"its group {group!r} disagrees with its isolation")
        declared = meta.get("judge_account_declared")
        if not isinstance(declared, str) or declared not in PROVENANCE_GROUPS:
            problems.append("no provenance group for the sidecar's declared account")
        elif group != PROVENANCE_GROUPS[declared]:
            problems.append(
                f"its group {group!r} is not the declared account's group "
                f"{PROVENANCE_GROUPS[declared]!r}"
            )
        if entry.get("isolated") is not isolated:
            problems.append(
                f"the record says isolated={entry.get('isolated')!r} but the "
                f"sidecar {'records' if isolated else 'lacks'} judge_isolation"
            )
        problems += judge_isolation_problems(
            case, meta, prompt, verdict, forms.get(entry["case_id"])
        )
        if problems:
            wrong.append(f"{entry['case_id']}: {'; '.join(problems)}")
    require(
        not wrong,
        f"{len(wrong)} new verdicts disagree with {JUDGE_PROVENANCE_PATH}: {wrong[:4]}",
    )


# The allowed provenance groups, by the account a sidecar declares, as earlier
# releases published them. The generated record states which groups judged this
# release's cases. The first token is declared two ways, by the day it was allowed
# and by where the launcher read it; both name the same token hash.
PROVENANCE_GROUPS = {
    "claude setup-token login (token sha256 6a6daf56361b), Max 2026-09-30": (
        "isolated: setup-token 2"
    ),
    "claude setup-token login (token sha256 6a6daf56361b), agent-secret pb-judge": (
        "isolated: setup-token 2"
    ),
    "claude setup-token login (token sha256 3a37ea5b266a), agent-secret pb-judge-2": (
        "isolated: setup-token 3"
    ),
    "claude api_key login (first-party ANTHROPIC_API_KEY), Max 2026-12-03": (
        "isolated: first-party api_key"
    ),
    "claude:max@axiom.org (subfleet lane claude-18)": (
        "isolated: subfleet lane claude-18"
    ),
    "claude:max@farness.ai (subfleet lane claude-10)": (
        "isolated: subfleet lane claude-10"
    ),
    "claude setup-token login (token sha256 84cc097cb914), subfleet lane claude-4": (
        "isolated: subfleet lane claude-4"
    ),
    "claude setup-token login (token sha256 202951f3d7a0), subfleet lane claude-7": (
        "isolated: subfleet lane claude-7"
    ),
    "claude setup-token login (token sha256 810bcb842d83), subfleet lane claude-9": (
        "isolated: subfleet lane claude-9"
    ),
}


def _tally_phrase(entries: list[dict], field: str, label) -> str:
    """How many ``entries`` give each spelling (``label``) of ``field``, in
    the spellings' order; "none" when there are no entries."""
    counts: dict[str, int] = {}
    for entry in entries:
        spelled = label(entry.get(field))
        counts[spelled] = counts.get(spelled, 0) + 1
    if not counts:
        return "none"
    return ", ".join(
        f"{spelled} ({count})" for spelled, count in sorted(counts.items())
    )


def _reported_models(value) -> str:
    if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
        return " and ".join(value)
    return "none reported" if value in (None, []) else repr(value)


def provenance_note(entries: list[dict]) -> str:
    """The judge provenance record's note, every claim in it read from
    ``entries``.

    It says what the record lists and what verify_judge_provenance checks of
    each entry, and tallies what the entries' sidecar fields record: the
    judge model each reports, the effort and judge template each records, and
    whether each judge ran isolated. The logins are the record's counts, by
    the group of the account each sidecar declares. It states no schedule,
    concurrency or retry history, which no record carries.
    """
    names = " and ".join(MODELS.values())
    return (
        f"Provenance of the new judge verdicts ({len(entries)}) in the stage "
        f"that adds {names} on {RELEASE_ENGINE}. A case was judged because one of "
        "them joined it, or because the release returned its output to scoring, "
        "accepts several answers to it, or changed its reference or its "
        "explanation. Each entry gives its verdict's and "
        "prompt's sha256 and the fields its sidecar (verdict.meta.json) records. "
        "Judge model reported: "
        f"{_tally_phrase(entries, 'judge_model_reported', _reported_models)}. "
        "Effort recorded: "
        + _tally_phrase(
            entries,
            "judge_effort",
            lambda value: value if isinstance(value, str) else "none recorded",
        )
        + ". Judge template: "
        + _tally_phrase(
            entries,
            "judge_template_version",
            lambda value: f"v{value}" if isinstance(value, int) else "none recorded",
        )
        + ". Isolation: "
        + _tally_phrase(
            entries,
            "isolated",
            lambda value: "isolated" if value is True else "not isolated",
        )
        + ". An isolated entry's sidecar records the isolation "
        f"{JUDGE_RUNNER} ran its judge under (judge_isolation) and a token or "
        "first-party API key login (judge_auth method oauth_token or api_key), "
        "and its transcript passes the runner's checks. Counts are by the "
        "group of the account each sidecar declares."
    )


def judge_provenance_record(cases_dir: Path, rejudged: frozenset[str]) -> dict:
    """The record verify_judge_provenance checks, built from the sidecars."""
    entries = []
    for case_id in sorted(rejudged):
        case = cases_dir / case_id
        meta = json.loads((case / "verdict.meta.json").read_text())
        declared = meta.get("judge_account_declared")
        require(
            declared in PROVENANCE_GROUPS,
            f"{case_id}: no provenance group for the declared account",
        )
        require("judge_isolation" in meta, f"{case_id}: the verdict is not isolated")
        entry = {
            "case_id": case_id,
            "group": PROVENANCE_GROUPS[declared],
            "isolated": True,
            **{
                field: withhold_addresses(meta.get(field))
                for field in JUDGE_SIDECAR_FIELDS
            },
            "verdict_sha256": digest(case / "verdict.json"),
            "prompt_sha256": digest(case / "prompt.md"),
        }
        entries.append(entry)
    counts: dict[str, int] = {}
    for entry in entries:
        counts[entry["group"]] = counts.get(entry["group"], 0) + 1
    return {"note": provenance_note(entries), "counts": counts, "verdicts": entries}


def write_judge_provenance(args) -> None:
    """Verify a candidate from the sidecars, then replace JUDGE_PROVENANCE."""
    import tempfile

    cases = args.stage_dir / "audit" / "cases"
    rejudged = rejudged_cases(args.stage_dir)
    require_verdicts(args.stage_dir)
    # json.dumps(indent=1), the form every published record has.
    record = json.loads(
        json.dumps(judge_provenance_record(cases, rejudged), sort_keys=True)
    )
    with tempfile.TemporaryDirectory(
        prefix=".claude56-judge-provenance-", dir=JUDGE_PROVENANCE.parent
    ) as scratch:
        candidate = Path(scratch) / JUDGE_PROVENANCE.name
        candidate.write_text(json.dumps(record, indent=1, allow_nan=False) + "\n")
        verify_judge_provenance(cases, rejudged, candidate)
        os.replace(candidate, JUDGE_PROVENANCE)
    print(f"Wrote {JUDGE_PROVENANCE_PATH}: {len(rejudged)} verdicts")


def judge(args, bundle) -> None:
    """Run one Claude CLI judge at a time and retry missing/hedged cases.

    What is judged, and how, is this script's to say. Before each pass the audit is
    rendered again from its pinned sources (verify_rendered_audit), and of the
    caller's AUDIT_ settings only JUDGE_MACHINE's are kept.

    A runner that stops, for a usage limit or anything else, leaves every verdict
    it finished in the stage, so the step ends with what is left and how to go on.
    """
    from policybench.audit import collect_audit

    audit = args.stage_dir / "audit"
    seed = load_seed(args.stage_dir)
    environment = {
        name: value
        for name, value in os.environ.items()
        if name in JUDGE_MACHINE or not name.startswith("AUDIT_")
    }
    for _ in range(3):
        verify_rendered_audit(args.stage_dir, seed)
        validate_verdicts(audit, remove_invalid=True, seed=seed)
        try:
            subprocess.run(
                ["bash", str(ROOT / JUDGE_RUNNER), str(audit)],
                cwd=ROOT,
                env={
                    **environment,
                    "AUDIT_MODEL": JUDGE_MODEL,
                    "AUDIT_EFFORT": JUDGE_EFFORT,
                    "AUDIT_PARALLEL": "1",
                    "AUDIT_SYSTEM_SHA256": JUDGE_SYSTEM_SHA256,
                    "AUDIT_PYTHON": sys.executable,
                },
                check=True,
            )
        except subprocess.CalledProcessError as stopped:
            left = validate_verdicts(audit, seed=seed)
            raise SystemExit(
                f"{JUDGE_RUNNER} stopped with exit code {stopped.returncode}; "
                f"{len(left)} cases still need a verdict: {left[:8]}. The finished "
                "verdicts are kept. Find the cause in the case's claude.log, then "
                "run --step judge again"
            ) from stopped
        pending = validate_verdicts(audit, remove_invalid=True, seed=seed)
        out = collect_audit(bundle / "us", audit)
        for hedged in out["hedged"].case_id:
            set_aside(audit, hedged, "hedged")
        if not pending and out["missing"].empty and out["hedged"].empty:
            return
    raise SystemExit(
        "audit missing/hedged after three passes; resume judge after investigation"
    )


def triage(args, bundle) -> None:
    """Collect, carry each kept case's published wording, apply recorded
    decisions, and stop for unresolved flags."""
    from policybench.adjudications import (
        verified_exclusion_keys,
        verify_adjudications_applied,
    )
    from policybench.audit import collect_audit
    from policybench.reference_exclusions import (
        exclusion_keys,
        load_reference_exclusions,
    )

    audit = args.stage_dir / "audit"
    require_verdicts(args.stage_dir)
    out = collect_audit(bundle / "us", audit)
    require(
        out["missing"].empty and out["hedged"].empty, "missing/hedged audit; run judge"
    )
    counts = out["row"].groupby(KEY).size()
    require(
        all(
            int(r.wrong_model_count) == counts[(r.scenario_id, r.variable)]
            for r in out["case"].itertuples()
        ),
        "case wrong_model_count disagrees with collected rows",
    )
    annotations = bundle / "annotations"
    rejudged, unkept = rejudged_cases(args.stage_dir), unkept_cases(args.stage_dir)
    stage_queued_amendments(args.stage_dir)
    amendments = load_amendments(args.stage_dir, rejudged)
    stage_upgrade(args.stage_dir)
    decisions = stage_adjudications(
        annotations / ADJUDICATIONS,
        rejudged,
        amendments,
        audit / "cases",
        triage=triage_items(),
    )
    rows, cases = annotation_frames(out, unkept, decisions, amendments)
    # An amendment may not touch the adjudication sentence a case note carries.
    verify_adjudications_applied(rows, cases, decisions)
    # every kept case carries the base release's published
    # rows and case note, beside this release's decisions.
    verify_kept_annotations(rows, cases, unkept, decisions)
    excluded = exclusion_keys(load_reference_exclusions(bundle / "us"))
    require(
        excluded
        == verified_exclusion_keys(
            json.loads((annotations / ADJUDICATIONS).read_text()),
            bundle / "us",
            audit / "cases",
        ),
        "adjudication exclusions differ from frozen scoring exclusions",
    )
    flags = cases[cases.reference_suspect.astype(bool)]
    scored = ~rows[KEY].apply(tuple, axis=1).isin(excluded)
    unresolved = rows[
        scored
        & ~rows.failure_source.isin(
            [
                "llm_error",
                "parse_contract_failure",
                "budget_exhausted_at_ceiling",
            ]
        )
    ]
    flags.to_csv(args.stage_dir / "reference-flags.csv", index=False)
    unresolved.to_csv(args.stage_dir / "unresolved-rows.csv", index=False)
    for name, frame in zip(ANNOTATION_CSV_NAMES, (rows, cases), strict=True):
        (annotations / name).write_text(annotation_csv_text(frame), encoding="utf-8")
    open_cases = sorted({*_frame_case_ids(flags), *_frame_case_ids(unresolved)})
    require(
        flags.empty and unresolved.empty,
        f"triage required on {open_cases}: "
        "read reference-flags.csv and unresolved-rows.csv in the stage, and write each "
        f"decision in {SPEC_PATH}'s triage_adjudications, with triage_decided_on and "
        "triage_adjudications_written_on. Its resolutions take only the decisions "
        "that --step adjudicate names, with the sha256 of the verdict and "
        "resolved_on. Then run --step adjudicate and --step triage again",
    )
    print(f"Triage complete: {len(rows)} rows / {len(cases)} cases")


# --- The payload, checked against the base release ---------------------------
#
# These things may change an incumbent's published figures here: a ruled drop takes
# an output out of every model's score, a returned output comes back in, an output
# takes any of several accepted answers, a scored reference moves (within a cent, or
# to its corrected value), and a new verdict rewords a case's notes. On each output
# they touch, every figure is worked out again from the stored answers and must be
# exactly what the payload shows; everything else must be the base release's bytes.

BASE_RESTORED_SECTIONS = (
    "country",
    "scenarios",
    "policyengineBundles",
    "globalWeights",
    "referenceExclusions",
)
HIT_COLUMNS = {
    "exact": "exact",
    "within1pct": "within_1pct",
    "within5pct": "within_5pct",
    "within10pct": "within_10pct",
}
MODEL_COLUMNS = {
    **{name: f"weighted_{column}" for name, column in HIT_COLUMNS.items()},
    "score": "bounded_score",
    "boundedScore": "bounded_score",
    "amountAccuracy": "amount_accuracy",
    "participationAccuracy": "participation_accuracy",
    "aggregateScore": "aggregate_score",
    "equalScore": "equal_score",
    "outputGroupScore": "mean_score",
    "mae": "mean_mae",
    "mape": "mean_mape",
    "n": "total_n",
    "nParsed": "parsed_n",
    "coverage": "mean_coverage",
    "accuracy": "mean_accuracy",
}


def score_scale(field: str) -> int:
    return 1 if field in {"mae", "n", "nParsed"} else 100


@lru_cache(maxsize=1)
def moved_references() -> dict[tuple[str, str], float]:
    """The scored references this release changes, by output: moves of a cent or less
    and the rulings' corrections, which verify_reference_moves holds them to."""
    if not UPGRADED_CASES:
        return {}
    path = ROOT / AUDIT_FILES[CSV_NAME]
    before = base_reference_values()
    after = reference_values(path.read_bytes(), f"the {RELEASE_ENGINE} build")
    frame = read_csv(path)
    read = zip(frame.scenario_id, frame.variable, frame.value, strict=True)
    return {(s, v): x for s, v, x in read if before[s, v] != after[s, v]}


def cell_scores(variable: str, value: float, answer: float | None) -> dict:
    """One answer's figures in the payload, scored against ``value``."""
    from policybench.analysis import bounded_row_score, row_hit_scores

    hits = row_hit_scores(variable, value, answer)
    score = bounded_row_score(variable, value, answer) * 100
    return {
        "error": None if answer is None else answer - value,
        "score": score,
        "boundedScore": score,
        "thresholdScore": hits["threshold_score"] * 100,
        **{field: hits[column] * 100 for field, column in HIT_COLUMNS.items()},
    }


def scored_value(cell: dict) -> float:
    """What a payload cell's answer is scored against: the accepted answer its model
    is scored on, where that isn't the reference, and otherwise the reference."""
    return cell.get("acceptedValue", cell["groundTruth"])


def rescored_cell(
    variable: str, before: dict, truth: float, accepted: float | None
) -> dict:
    """The base release's cell as this release should show it once the output's
    reference is ``truth`` and the answer is scored against ``accepted``, where that
    isn't the reference: the same answer and texts, in the exporter's order, with
    every score worked out again."""
    scores = cell_scores(
        variable, truth if accepted is None else accepted, before["prediction"]
    )
    cell = {}
    for name, old in before.items():
        if name in ("excludedReason", "excludedInput"):
            continue
        cell[name] = scores.get(name, old)
        if name == "within10pct" and accepted is not None:
            cell["acceptedValue"] = accepted
    return {**cell, "groundTruth": truth, "scored": True}


def base_snapshot_frame(name: str, **options):
    """One of the base release's snapshot CSVs, read from its commit, so a freeze
    that stopped partway can't stand in for it."""
    import io

    object_pandas()
    if name.endswith(".gz"):
        options["compression"] = "gzip"
    source = io.BytesIO(base_commit_blob(SNAPSHOT.relative_to(ROOT) / name))
    return read_csv(source, **options)


def score_drift(got: dict, base: dict, changes: dict[str, float]) -> list[str]:
    """The fields of ``got`` that are not ``base`` plus ``changes``: a changed
    figure is held to a billionth of a point, and every other to its bytes."""
    if list(got) != list(base) or not changes.keys() <= base.keys():
        return ["fields"]
    drift = []
    for key, old in base.items():
        new = got[key]
        if key in changes:
            if (
                type(new) not in (int, float)
                or type(old) not in (int, float)
                or not math.isclose(new - old, changes[key], rel_tol=0, abs_tol=1e-9)
            ):
                drift.append(key)
        elif json.dumps(new, allow_nan=False) != json.dumps(old, allow_nan=False):
            drift.append(key)
    return drift


def excluded_cell_fields(item: dict) -> dict[str, str]:
    """What the payload says on each answer to an output ``item`` drops."""
    from policybench.reference_exclusions import exclusion_basis

    return {
        "excludedReason": item["reason_code"],
        "excludedInput": exclusion_basis(item),
    }


def require_output_grid(
    country: dict,
    base: dict,
    models: set[str],
    *,
    exclusions: list[dict],
    moved: dict | None = None,
    listed: set[tuple[str, str]] | frozenset = frozenset(),
) -> None:
    """Every model has one cell on every output, with the reference, answer and
    scoring status it should have.

    ``exclusions`` is the whole exclusion record of the side checked: an output is
    scored exactly when it isn't there. ``moved`` gives the references that aren't
    ``base``'s, and only an output in ``listed`` may be scored against another
    accepted answer than its reference."""
    moved = {} if moved is None else moved
    for row in country.get("heatmap", []):
        require(
            row.get("condition") == "no_tools",
            f"heatmap {row['model']} {row['variable']} condition must be no_tools",
        )
    excluded = {spec_key(item): excluded_cell_fields(item) for item in exclusions}
    grid = country.get("scenarioPredictions", {})
    committed = base["scenarioPredictions"]
    require(grid.keys() == committed.keys(), "scenarioPredictions households changed")
    for scenario, outputs in committed.items():
        require(
            grid[scenario].keys() == outputs.keys(),
            f"scenarioPredictions outputs changed for {scenario}",
        )
        for variable, previous in outputs.items():
            cells = grid[scenario][variable]
            label = f"scenarioPredictions {scenario} {variable}"
            require(cells.keys() == models, f"{label} model keys changed")
            old = next(iter(previous.values()))
            truth = moved.get((scenario, variable), old["groundTruth"])
            dropped = excluded.get((scenario, variable), {})
            for model, cell in cells.items():
                require(
                    cell.get("scored") is not bool(dropped)
                    and {k: v for k, v in cell.items() if k.startswith("excluded")}
                    == dropped
                    and ("acceptedValue" not in cell or (scenario, variable) in listed)
                    and cell.get("groundTruth") == truth
                    and (
                        model not in previous
                        or cell["prediction"] == previous[model]["prediction"]
                    ),
                    f"{label} {model} reference, prediction or scoring status changed",
                )
    expected = {
        (model, variable)
        for model in models
        for variable in base["globalWeights"]["household"]
    }
    keys = [(row["model"], row["variable"]) for row in country.get("heatmap", [])]
    require(len(keys) == len(set(keys)), "duplicate heatmap row")
    require(set(keys) == expected, "heatmap model or variable keys changed")


def payload_group(variable: str, country: dict) -> str:
    """The output group a payload counts ``variable`` in. Only the person outputs
    expand: head, spouse, childN or dependentN in place of the template's "person"."""
    if variable in country["globalWeights"]["household"]:
        return variable
    return "person_" + variable.partition("_")[2]


def scored_output_groups(base: dict) -> dict[str, list[tuple[str, str]]]:
    """The scored outputs by output group, worked out without the scorer."""
    groups = {group: [] for group in base["globalWeights"]["household"]}
    for scenario, outputs in base["scenarioPredictions"].items():
        for variable, cells in outputs.items():
            if next(iter(cells.values()))["scored"]:
                groups[payload_group(variable, base)].append((scenario, variable))
    return groups


def require_exact_changes(country: dict, base: dict, groups: dict) -> None:
    """Every model's hit rates are its answers' household-weighted average,
    worked out from the payload's cells and weights without the scorer."""
    from collections import defaultdict
    from statistics import fmean

    from policybench.recount import is_hit

    weights = base["globalWeights"]["household"]
    households = defaultdict(dict)
    binary = {row["variable"] for row in base["programStats"] if "accuracy" in row}
    for group, outputs in groups.items():
        by_household = defaultdict(list)
        for scenario, variable in outputs:
            by_household[scenario].append(variable)
        for scenario, variables in by_household.items():
            households[scenario][group] = variables

    for row in country["modelStats"]:
        model = row["model"]
        results = {field: [] for field in HIT_COLUMNS}
        for scenario, remaining in households.items():
            total = math.fsum(weights[g] for g in remaining)
            if total <= 0:
                continue
            hits = {field: [] for field in HIT_COLUMNS}
            for group, variables in remaining.items():
                unit = weights[group] / len(variables) / total
                for variable in variables:
                    cell = country["scenarioPredictions"][scenario][variable][model]
                    answer, truth = cell["prediction"], scored_value(cell)
                    if answer is None:
                        continue
                    error = abs(answer - truth)
                    exact = is_hit(variable, truth, answer)
                    if exact:
                        hits["exact"].append(unit)
                    for pct in (1, 5, 10):
                        hit = (
                            exact
                            if group in binary or truth == 0
                            else error / abs(truth) <= pct / 100
                        )
                        if hit:
                            hits[f"within{pct}pct"].append(unit)
            for field in results:
                results[field].append(math.fsum(hits[field]))
        for field, rates in results.items():
            require(
                rates
                and math.isclose(
                    row[field], 100 * fmean(rates), rel_tol=0, abs_tol=1e-9
                ),
                f"{model}.{field} disagrees with independent household weighting",
            )


def verify_new_grid(bundle: Path, country: dict, restored: dict) -> None:
    """Score every model's saved answers again on this release's references, outputs
    and accepted answers: the board's figures and its failure slices must be the
    same."""
    from policybench.analysis import analyze_no_tools, build_failure_modes_payload
    from policybench.reference_exclusions import split_reference
    from policybench.reference_readings import AcceptedReadings

    pd = object_pandas()
    reference = base_snapshot_frame(CSV_NAME)
    for (sid, var), value in moved_references().items():
        selected = (reference.scenario_id == sid) & (reference.variable == var)
        require(selected.sum() == 1, f"missing or repeated reference {sid} {var}")
        reference.loc[selected, "value"] = value
    scored, _ = split_reference(reference, release_exclusion_record()["exclusions"])
    predictions = read_csv(
        bundle / "us/predictions.csv", usecols=[*KEY, "model", "prediction"]
    )
    require(
        len(predictions) == BOARD_MODELS * BASE_OUTPUTS
        and not predictions.duplicated([*KEY, "model"]).any()
        and len(scored) == RELEASE_SCORED,
        "incomplete or duplicate scored grid",
    )
    for sid, var, model, answer in predictions[
        [*KEY, "model", "prediction"]
    ].itertuples(index=False, name=None):
        previous = restored["scenarioPredictions"][sid][var][model]
        current = country["scenarioPredictions"][sid][var][model]
        require(
            previous["prediction"] == (None if pd.isna(answer) else answer)
            and previous["parsed"] == current["parsed"] == bool(pd.notna(answer)),
            f"scenarioPredictions {sid} {var} {model} differs from saved row",
        )
    scenarios = base_snapshot_frame("scenarios.csv")
    readings = accepted_readings()
    analysis = analyze_no_tools(
        scored, predictions, scenarios=scenarios, reference_readings=readings
    )
    accepted = (
        AcceptedReadings(readings, analysis["reading_picks"]) if readings else None
    )
    summary = analysis["model_summary"].set_index("model")
    for row in country["modelStats"]:
        model = row["model"]
        for field, column in MODEL_COLUMNS.items():
            value = summary.at[model, column] * score_scale(field)
            require(
                math.isclose(row[field], value, rel_tol=0, abs_tol=1e-9),
                f"{model}.{field} disagrees with independent scoring",
            )
    require(
        country["failureModes"]
        == build_failure_modes_payload(
            scored, predictions, scenarios, accepted=accepted
        ),
        "failureModes disagree with the saved predictions and this release's "
        "references",
    )
    require(
        country.get("readingPicks", {})
        == ({} if accepted is None else accepted.other_picks()),
        "readingPicks disagree with the saved predictions and this release's "
        "accepted answers",
    )


def direct_program_stats(
    variable: str, outputs: list[dict], models: set[str], *, binary: bool
) -> dict:
    """One output group's row from the raw answers, unparsed answers counted as
    misses.

    Each model has the same grid, so the hit and bounded averages use all cells.
    MAE and MAPE instead average model means over eligible answers. MAE is None when
    there are none.
    """
    from statistics import fmean

    from policybench.recount import is_hit

    n = len(outputs) * len(models)
    parsed = 0
    exact = 0
    within = {1: 0, 5: 0, 10: 0}
    scores, maes, mapes = [], [], []
    for model in models:
        errors, relative = [], []
        for cells in outputs:
            cell = cells[model]
            truth, answer = scored_value(cell), cell["prediction"]
            if answer is None:
                continue
            parsed += 1
            error = abs(answer - truth)
            errors.append(error)
            hit = answer == truth if binary else is_hit(variable, truth, answer)
            exact += hit
            if binary or truth == 0:
                scores.append(float(answer == truth))
                for pct in within:
                    within[pct] += hit
            else:
                fraction = error / abs(truth)
                relative.append(fraction)
                scores.append(max(0, 1 - fraction))
                for pct in within:
                    within[pct] += fraction <= pct / 100
        if errors:
            maes.append(fmean(errors))
        if relative:
            mapes.append(fmean(relative))

    row = {
        "variable": variable,
        "score": 100 * math.fsum(scores) / n,
        "exact": 100 * exact / n,
        "within1pct": 100 * within[1] / n,
        "within5pct": 100 * within[5] / n,
        "thresholdScore": 25 * (exact + sum(within.values())) / n,
        "mae": fmean(maes) if maes else None,
        "n": n,
        "nParsed": parsed,
    }
    if mapes:
        row["mape"] = 100 * fmean(mapes)
    if binary:
        row["accuracy"] = row["exact"]
    row["within10pct"] = 100 * within[10] / n
    row["coverage"] = 100 * parsed / n
    return row


def require_heatmap_rates(country: dict, groups: dict) -> None:
    """Recompute every heatmap row directly from the model's answers."""
    binary = {r["variable"] for r in country["programStats"] if "accuracy" in r}
    for row in country["heatmap"]:
        model, variable = row["model"], row["variable"]
        outputs = [country["scenarioPredictions"][s][v] for s, v in groups[variable]]
        label = f"heatmap {model} {variable} disagrees with scenarioPredictions"
        # One model's row is its unweighted rate, unparsed answers and yes/no
        # outputs included.
        expected = direct_program_stats(
            variable, outputs, {model}, binary=variable in binary
        )
        expected.update(model=model, condition="no_tools")
        if "mape" not in row:
            expected.pop("mape", None)
        fields = row.keys() ^ expected.keys()
        require(not fields, f"{label} on fields {sorted(fields)}")
        tolerances = {k: 0.0 for k, v in expected.items() if type(v) is float}
        drift = score_drift(row, {k: expected[k] for k in row}, tolerances)
        require(not drift, f"{label} on {drift}")


def require_program_stats(
    country: dict, base: dict, restored: dict, groups: dict, models: set[str]
) -> None:
    """Recompute every output group's row; a group whose references, accepted answers
    and scored outputs are unchanged must also match the base references' figures."""
    rows = country.get("programStats", [])
    previous = restored.get("programStats", [])
    require(
        len(rows) == len(previous) == len(base["programStats"]),
        "programStats row count changed",
    )
    old_groups = scored_output_groups(base)
    touched = moved_references().keys() | readings_outputs()
    for got, old, committed in zip(rows, previous, base["programStats"], strict=True):
        variable = committed["variable"]
        outputs = [country["scenarioPredictions"][s][v] for s, v in groups[variable]]
        expected = direct_program_stats(
            variable, outputs, models, binary="accuracy" in committed
        )
        tolerances = {k: 0.0 for k, v in expected.items() if type(v) is float}
        drift = score_drift(got, expected, tolerances)
        if old_groups[variable] == groups[variable] and not touched & set(
            groups[variable]
        ):
            drift.extend(score_drift(got, old, tolerances))
        require(not drift, f"programStats {variable} disagrees on {drift}")


def released_exclusion_payload(base: list[dict]) -> list[dict]:
    """The payload's exclusion list: the base release's items, byte for byte, less
    the returned ones and with each ruled drop where the release's record puts it."""
    from policybench.analysis import _reference_exclusion_payload

    ruled = {spec_key(item) for item in ruled_exclusions()}
    published = {(item["scenarioId"], item["variable"]): item for item in base}
    record = release_exclusion_record()["exclusions"]
    return [
        _reference_exclusion_payload(item)
        if spec_key(item) in ruled
        else published[spec_key(item)]
        for item in record
    ]


def require_exclusion_counts(country: dict, base: dict) -> None:
    """Every reason's count of drops is the base release's, less the returned ones
    and plus the ruled ones."""
    returned = returned_exclusions()
    want = Counter(
        item["reasonCode"]
        for item in base["referenceExclusions"]
        if (item["scenarioId"], item["variable"]) not in returned
    )
    want.update(item["reason_code"] for item in ruled_exclusions())
    got = Counter(item["reasonCode"] for item in country["referenceExclusions"])
    require(
        got == want and sum(got.values()) == RELEASE_EXCLUSIONS,
        f"the payload's drops by reason are {dict(got)}, and {BASE_RELEASE}'s less "
        f"the returned ones and with the ruled ones make {dict(want)}",
    )


def same_weights(got, want) -> bool:
    """Whether two globalWeights tables give every group the same weight in every
    view, in any order, give or take the last bits of the arithmetic."""

    def number(value) -> bool:
        return type(value) in (int, float) and math.isfinite(value)

    return (
        isinstance(got, dict)
        and got.keys() == want.keys()
        and all(
            isinstance(got[view], dict)
            and got[view].keys() == want[view].keys()
            and all(
                number(got[view][group])
                and math.isclose(got[view][group], weight, rel_tol=1e-12, abs_tol=1e-15)
                for group, weight in want[view].items()
            )
            for view in want
        )
    )


def base_restoration_problems(
    scoped: dict,
    live: dict,
    incumbents: set[str],
    reopened: frozenset[str] = frozenset(),
    *,
    decided: frozenset[str] = frozenset(),
    reworded_notes: frozenset[str] = frozenset(),
    upgraded: frozenset[str] | None = None,
    explanations: dict[tuple[str, str], str] | None = None,
    limit: int = 8,
) -> list[str]:
    """Where the payload is not the base release's outside modelStats.

    Checks country, scenarios, policyengineBundles, globalWeights and
    referenceExclusions, every incumbent's heatmap row, and every incumbent's
    scenarioPredictions cell.

    Three kinds of case let annotation fields differ, all as case ids
    (unkept_cases' form):
    - ``reopened``: every annotation field (TEXT_CELL_FIELDS | CLASS_CELL_FIELDS)
    - ``decided`` (outside ``reopened``): CLASS_CELL_FIELDS | {"caseAnnotation"}
    - ``reworded_notes`` (outside both): {"caseAnnotation"}

    ``upgraded`` is None on the base release's references: nothing else may
    differ. On this release's references it is the set of moved outputs, empty
    when none moved. The engine's version, the ruled drops' own fields and the
    reference ``explanations`` this release corrects may then differ, each only as
    this release's files say. On an output whose reference moved, or that returned
    or takes accepted answers, a cell keeps the base's answer and texts, and its
    scores are the ones that answer earns now (rescored_cell). A heatmap row whose
    group holds a touched output is left to require_heatmap_rates, which works out
    every row. At most ``limit``.
    """
    from release_20261006 import CLASS_CELL_FIELDS, TEXT_CELL_FIELDS

    def text(value) -> str:
        return json.dumps(value, allow_nan=False)

    installed = upgraded is not None
    require(
        upgraded == UPGRADED_CASES if installed else not explanations,
        "this release's references come with the changes they explain, and the base "
        "release's with none",
    )
    explanations = explanations or {}
    scope_us, base_us = scoped["countries"]["us"], live["countries"]["us"]
    problems = []
    excluded, moved, listed, rescored = {}, {}, {}, set()
    if installed:
        excluded = {spec_key(i): excluded_cell_fields(i) for i in ruled_exclusions()}
        moved = moved_references()
        listed = {
            (entry["scenario_id"], variable): {
                row["values"][k] for row in entry["rows"]
            }
            for entry in accepted_readings()
            for k, variable in enumerate(entry["outputs"])
        }
        rescored = rescored_outputs() | moved.keys()
    touched = {
        payload_group(variable, base_us) for _, variable in {*excluded, *rescored}
    }
    for section in BASE_RESTORED_SECTIONS:
        got, want = scope_us.get(section), base_us.get(section)
        if section == "referenceExclusions" and installed:
            want = released_exclusion_payload(want)
        if section == "policyengineBundles" and installed:
            want = {
                **want,
                "us": {
                    **want["us"],
                    "model_version": RELEASE_ENGINE.removeprefix(ENGINE_PREFIX),
                },
            }
        if section == "globalWeights" and installed:
            # The payload lists the groups in the order its scored outputs first
            # name them, and a drop can change which comes first.
            if not same_weights(got, want):
                problems.append(f"{section} changed")
        elif text(got) != text(want):
            problems.append(f"{section} changed")

    def heatmap(country: dict) -> dict:
        return {
            (row["model"], row["variable"]): row
            for row in country.get("heatmap", [])
            if row["model"] in incumbents
        }

    scope_rows, base_rows = heatmap(scope_us), heatmap(base_us)
    for model, variable in sorted(set(scope_rows) | set(base_rows)):
        got_row = scope_rows.get((model, variable))
        want_row = base_rows.get((model, variable))
        if variable in touched and None not in (got_row, want_row):
            continue
        if text(got_row) != text(want_row):
            problems.append(f"heatmap {model} {variable} changed")

    def cells(country: dict) -> dict:
        return {
            (scenario, variable, model): cell
            for scenario, variables in country.get("scenarioPredictions", {}).items()
            for variable, models in variables.items()
            for model, cell in models.items()
            if model in incumbents
        }

    rejudged_fields = TEXT_CELL_FIELDS | CLASS_CELL_FIELDS
    decided_fields = CLASS_CELL_FIELDS | {"caseAnnotation"}
    scope_cells, base_cells = cells(scope_us), cells(base_us)
    for key in sorted(set(scope_cells) | set(base_cells)):
        scenario, variable, model = key
        got, want = scope_cells.get(key), base_cells.get(key)
        case = f"us__{scenario}__{variable}"
        exempt: frozenset[str] = frozenset()
        if case in reopened:
            exempt |= rejudged_fields
        elif case in decided:
            exempt |= decided_fields
        elif case in reworded_notes:
            exempt |= frozenset({"caseAnnotation"})
        if want is not None and (scenario, variable) in explanations:
            want = {**want, "referenceExplanation": explanations[scenario, variable]}
        if want is not None and (scenario, variable) in excluded:
            fields = {**excluded[scenario, variable]}
            want = {**want, "scored": False}
            # The exporter writes the exclusion fields before the optional text.
            names = list(want)
            place = names.index("within10pct") + 1
            names[place:place] = fields
            want = {name: {**want, **fields}[name] for name in names}
        scores: dict[str, float] = {}
        if (scenario, variable) in rescored and None not in (got, want):
            truth = moved.get((scenario, variable), want["groundTruth"])
            other = got.get("acceptedValue")
            if other is not None and (
                other == truth or other not in listed.get((scenario, variable), ())
            ):
                problems.append(f"scenarioPredictions {key} takes no accepted answer")
                continue
            want = rescored_cell(variable, want, truth, other)
            scores = {
                name: 0.0
                for name in cell_scores(variable, truth, None)
                if type(want[name]) is float
            }
        if exempt and None not in (got, want):
            got = {k: v for k, v in got.items() if k not in exempt}
            want = {k: v for k, v in want.items() if k not in exempt}
        if scores:
            if score_drift(got, want, scores):
                problems.append(f"scenarioPredictions {key} disagrees with scorer")
        elif text(got) != text(want):
            problems.append(
                f"scenarioPredictions {scenario} {variable} {model} changed"
            )
    return problems[:limit]


@contextlib.contextmanager
def base_releases_reader():
    """Every saved file read as the base release's export read it: by pandas' own
    reader with the caller's options alone, which can give a long decimal a last bit
    away from the number written. Nothing of policybench/saved_csv.py works meanwhile:
    each module that has its ``read_csv`` gets the plain one, and gives it back."""
    import pandas as pd

    from policybench import saved_csv

    exact = saved_csv.read_csv

    def plain(source, **options):
        return pd.read_csv(source, **options)

    def swap(old, new):
        for module in list(sys.modules.values()):
            if getattr(module, "__dict__", {}).get("read_csv") is old:
                module.read_csv = new

    swap(exact, plain)
    try:
        yield
    finally:
        swap(plain, exact)


def export_on_base_references(
    bundle: Path, live: dict, *, base_reader: bool = False
) -> dict:
    """release_20261006.export_payload on a scratch copy of the bundle with the
    base release's five reference files and explanations put back (from git at
    BASE_COMMIT). On them, no incumbent's figure may differ. ``base_reader`` reads the
    files as that release did."""
    import tempfile

    from release_20261006 import EXPORT_INPUTS, export_payload

    with tempfile.TemporaryDirectory(dir=bundle.parent, prefix="base-refs-") as scratch:
        copy_root = Path(scratch) / bundle.name
        for rel in EXPORT_INPUTS:
            (copy_root / rel).parent.mkdir(parents=True, exist_ok=True)
            clone_or_copy(bundle / rel, copy_root / rel)
        for name in REFERENCE_FILES:
            write_whole(
                copy_root / "us" / name,
                base_commit_blob(SNAPSHOT.relative_to(ROOT) / name),
            )
        write_whole(
            copy_root / "annotations" / REFERENCE_EXPLANATIONS.name,
            base_commit_blob(REFERENCE_EXPLANATIONS),
        )
        reader = base_releases_reader() if base_reader else contextlib.nullcontext()
        with reader:
            return export_payload(copy_root, live, require_failure_annotations=False)


def with_exact_digits(published, as_then, today):
    """``published`` with each decimal as this release's reader gives it, where the
    published one is proven.

    ``as_then`` and ``today`` are the same content, exported by today's code from the
    same saved text: with the base release's reader, and with this one's. A published
    decimal that is exactly the one ``as_then`` has at its place gives way to the one
    that ``today`` has there, if only the last bits part the two. No other gap to the
    published one is allowed, however small, and a reader that moves a figure by more
    changes something real. Everything else stays as published, so it shows as another
    number in every comparison."""
    if all(isinstance(x, dict) for x in (published, as_then, today)):
        return {
            name: with_exact_digits(value, as_then[name], today[name])
            if name in as_then and name in today
            else value
            for name, value in published.items()
        }
    if all(isinstance(x, list) for x in (published, as_then, today)):
        if len(published) == len(as_then) == len(today):
            return list(map(with_exact_digits, published, as_then, today))
    if type(published) is type(as_then) is type(today) is float:
        last_bits = math.isclose(as_then, today, rel_tol=1e-12, abs_tol=1e-12)
        return today if published == as_then and last_bits else published
    return published


def base_with_exact_digits(live: dict, as_then: dict, today: dict) -> dict:
    """The base release's payload with today's digits in each model's row, heatmap row
    and cell and in each household's facts (``with_exact_digits``). ``as_then`` and
    ``today`` are its US board exported on its own references
    (export_on_base_references) with either reader."""
    base = live["countries"]["us"]

    def by_name(country: dict, table: str) -> dict:
        rows = country.get(table, [])
        return {(row["model"], row.get("variable")): row for row in rows}

    exact = {}
    for table in {"modelStats", "heatmap"} & base.keys():
        then, now = by_name(as_then, table), by_name(today, table)
        exact[table] = [
            with_exact_digits(row, then.get(name), now.get(name))
            for name, row in by_name(base, table).items()
        ]
    for section in {"scenarioPredictions", "scenarios"} & base.keys():
        exact[section] = with_exact_digits(
            base[section], as_then.get(section), today.get(section)
        )
    return {
        **live,
        "countries": {**live["countries"], "us": {**base, **exact}},
    }


def incumbent_drift(stats: list[dict], previous: dict[str, dict]) -> list[str]:
    """Incumbents whose modelStats entry is not byte-identical to the base's.

    Serialized as the payload serializes it, so key order counts as well as
    values. A missing incumbent counts as drift.
    """
    exported = {row["model"]: row for row in stats}
    return sorted(
        model
        for model, row in previous.items()
        if model not in exported
        or json.dumps(exported[model], allow_nan=False)
        != json.dumps(row, allow_nan=False)
    )


def require_new_model_costs(stats: list[dict]) -> None:
    """Each new model's board row carries its cost, a costUsd above zero that is
    the spend the run gates verified (the spec's spent_usd) to under half a cent.
    Export prints the two side by side."""
    from run_gates_claude56 import cost_matches

    rows = {row["model"]: row for row in stats}
    spec_runs = load_spec().get("runs") or {}
    wrong = []
    for slug, model in MODELS.items():
        cost = rows.get(model, {}).get("costUsd")
        gated = (spec_runs.get(slug) or {}).get("spent_usd")
        print(f"{model}: costUsd {cost!r}, the spec's gated spend {gated!r}")
        if not (
            isinstance(cost, int | float)
            and not isinstance(cost, bool)
            and cost > 0
            and isinstance(gated, int | float)
            and cost_matches(cost, gated)
        ):
            wrong.append(f"{model}: {cost!r}, not {gated!r}")
    require(
        not wrong,
        f"a new model's row does not carry its gated cost (costUsd): {wrong}",
    )


def payload_text(payload: dict) -> str:
    """The bytes export writes for a payload, and the freeze rebuilds.

    freeze_snapshot reassembles these exact default-json bytes from the
    compact country payload. Pretty-printing here breaks its release hash.
    """
    return json.dumps(payload, allow_nan=False)


def build_payload(
    bundle: Path,
    live: dict,
    *,
    partial: bool = False,
    early: bool = False,
    outputs: dict[str, bytes] | None = None,
    reopened: frozenset[str] = frozenset(),
    decided: frozenset[str] = frozenset(),
    reworded_notes: frozenset[str] = frozenset(),
    upgraded: frozenset[str] | None = None,
) -> dict:
    """Compute and validate every export in a disposable copy of its inputs.

    ``reopened`` names the cases this release re-judged or settled (unkept_cases),
    ``decided`` the cases it decides (decided_cases) and ``reworded_notes`` the
    queued notes applied outside both (queued_reworded_notes). ``upgraded`` is
    None when the bundle still holds the base release's references; once this
    release's are installed it is UPGRADED_CASES, which is empty when no reference
    moved. base_restoration_problems says what each lets differ. A
    caller that leaves them all out holds every case to the base."""
    import tempfile

    from release_20261006 import EXPORT_INPUTS

    require_combined_predictions(bundle)
    with tempfile.TemporaryDirectory(prefix="export-claude56-") as scratch:
        working = Path(scratch) / bundle.name
        for relative in EXPORT_INPUTS:
            target = working / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            clone_or_copy(bundle / relative, target)
        # EXPORT_INPUTS are the base release's files, and it has no accepted answers.
        # Scoring reads a record it finds, and scores without one it doesn't.
        readings = bundle / "us" / READINGS_NAME
        if upgraded is None:
            require(
                not readings.exists(),
                f"the stage holds {READINGS_NAME} beside {BASE_RELEASE}'s references",
            )
        else:
            require(
                readings.is_file()
                and digest(readings) == RELEASE_REFERENCE_SHA256[READINGS_NAME],
                f"the stage's {READINGS_NAME} is missing or off its pin; run --step "
                "install-references",
            )
            clone_or_copy(readings, working / "us" / READINGS_NAME)
        payload = _build_payload_in_scratch(
            working,
            live,
            partial=partial,
            early=early,
            reopened=reopened,
            decided=decided,
            reworded_notes=reworded_notes,
            upgraded=upgraded,
        )
        if outputs is not None:
            generated = [working / "us/data.json"]
            generated.extend((working / "us/analysis").rglob("*"))
            outputs.update(
                {
                    str(p.relative_to(working)): p.read_bytes()
                    for p in generated
                    if p.is_file()
                }
            )
    return payload


def _build_payload_in_scratch(
    bundle: Path,
    live: dict,
    *,
    partial: bool = False,
    early: bool = False,
    reopened: frozenset[str] = frozenset(),
    decided: frozenset[str] = frozenset(),
    reworded_notes: frozenset[str] = frozenset(),
    upgraded: frozenset[str] | None = None,
) -> dict:
    """The payload export writes, built from ``bundle``; the one definition.

    export_full_run's US payload must hold all BOARD_MODELS models. For a release,
    its roster must be the base's incumbents plus the additions, one model's usage
    is carried from ``live`` (CARRIED_USAGE), every model is scored on the same
    outputs, and every new model's row carries a cost (require_new_model_costs).

    On the base release's references every incumbent's modelStats is the base's, byte
    for byte: read as that release read its files, and then with today's reader, whose
    digits every comparison uses (export_on_base_references, base_with_exact_digits).
    The payload itself is on them until this release's are installed (``upgraded`` is
    not None). Then every score is
    worked out again from the stored answers and must be the payload's, and every
    field no score decides must be the base's (verify_release_scores). A second count,
    which shares no code with the scorer, reads the saved files and must agree on
    every score, output count and cell (policybench.recount).
    """
    from policybench.dashboard_schema import validate_dashboard_payload
    from policybench.full_run_export import export_full_run

    object_pandas()
    require_combined_predictions(bundle)
    payload = export_full_run(bundle, countries=["us"], skip_app_data=True)
    country = payload["countries"]["us"]
    stats = country["modelStats"]
    require(
        len(stats) == BOARD_MODELS,
        f"export did not contain all {BOARD_MODELS} models",
    )
    base = live["countries"]["us"]
    previous = {m["model"]: m for m in base["modelStats"]}
    if not partial:
        require(
            len(previous) == BASE_MODELS and not set(previous) & set(MODELS.values()),
            f"base must hold the {BASE_MODELS} incumbents only",
        )
        models = set(previous) | set(MODELS.values())
        require(
            {s["model"] for s in stats} == models,
            "export roster is not the incumbents plus the additions",
        )
        for model, keys in CARRIED_USAGE.items():
            row = next(s for s in stats if s["model"] == model)
            for key in keys:
                row[key] = previous[model][key]
        installed = upgraded is not None
        expected_n = RELEASE_SCORED if installed else BASE_SCORED
        miscounted = {row["model"]: row["n"] for row in stats if row["n"] != expected_n}
        require(
            not miscounted,
            f"every model must be scored on {expected_n} outputs: {miscounted}",
        )
        require_new_model_costs(stats)
        explanations = readings_sha256 = None
        # The board on the base release's references, as today's code exports it: the
        # payload itself, until this release's references are installed.
        restored = country
        if installed:
            restored = export_on_base_references(bundle, live)["countries"]["us"]
        as_then = export_on_base_references(bundle, live, base_reader=True)
        live = base_with_exact_digits(live, as_then["countries"]["us"], restored)
        base = live["countries"]["us"]
        previous = {m["model"]: m for m in base["modelStats"]}
        del as_then
        if installed:
            verify_release_scores(bundle, payload, live, restored)
            explanations = changed_explanations()
            readings_sha256 = RELEASE_REFERENCE_SHA256[READINGS_NAME]
        else:
            require_output_grid(
                country,
                base,
                models,
                exclusions=base_exclusion_record()["exclusions"],
            )
            drift = incumbent_drift(stats, previous)
            require(not drift, f"incumbent modelStats drift: {drift}")
        verify_recount(country, bundle / "us", readings_sha256)
        restored = base_restoration_problems(
            payload,
            live,
            set(previous),
            reopened,
            decided=decided,
            reworded_notes=reworded_notes,
            upgraded=upgraded,
            explanations=explanations,
        )
        require(
            not restored,
            f"the payload is not {BASE_RELEASE}'s outside modelStats: {restored}",
        )
    errors = validate_dashboard_payload(payload, require_failure_annotations=not early)
    require(not errors, f"payload validation failed: {errors[:8]}")
    if partial:
        payload["stage2Status"] = (
            "PARTIAL — incomplete household cohorts; release gates were skipped"
        )
    return payload


def unscored_fields(row: dict) -> str:
    """A board row with the figures scoring decides left blank, in its own order:
    the cost, tokens, latency and the rest that no reference can move."""
    return json.dumps(
        {name: None if name in MODEL_COLUMNS else row[name] for name in row},
        allow_nan=False,
    )


def published_corrections() -> list[dict]:
    """The references the rulings correct to the engine's own answer, as the payload
    lists them, without the ones that only keep their last digits. The others that they
    set are in published_differences. The payload also lists an earlier release's
    corrections that still stand; ``read_base`` refuses a base with any, because this
    list leaves them out."""
    return [
        {"scenarioId": scenario, "variable": variable, "source": FROM_ENGINE}
        for (scenario, variable), item in sorted(corrected_references().items())
        if item["source"] == FROM_ENGINE and item["old"] != item["new"]
    ]


def published_differences() -> list[dict]:
    """The references that the rulings set and the engine's own run doesn't give, as
    the payload's referenceDifferences lists them: each with its source and its basis,
    as the ruling words it."""
    return [
        {
            "scenarioId": scenario,
            "variable": variable,
            "source": "whole dollars"
            if item["source"] == FROM_WHOLE_DOLLARS
            else "another reason",
            "basis": item["basis"],
        }
        for (scenario, variable), item in sorted(corrected_references().items())
        if item["source"] != FROM_ENGINE
    ]


def verify_release_scores(
    bundle: Path, payload: dict, live: dict, restored: dict
) -> None:
    """Every published figure follows from the stored answers and this release's
    references, accepted answers and drops, and no other field of an incumbent's
    row changes. The payload lists the corrected references as the rulings do.
    ``restored`` is the US board on the base release's references
    (export_on_base_references)."""
    from policybench.reference_readings import (
        ReferenceReadingError,
        verify_payload_readings,
    )

    country, base = payload["countries"]["us"], live["countries"]["us"]
    previous = {m["model"]: m for m in base["modelStats"]}
    models = set(previous) | set(MODELS.values())
    require_exclusion_counts(country, base)
    try:
        verify_payload_readings(country, bundle / "us")
    except ReferenceReadingError as error:
        raise SystemExit(str(error)) from error
    require(
        country.get("referenceCorrections", []) == published_corrections(),
        f"the payload's referenceCorrections are not {RULINGS_PATH}'s corrections",
    )
    require(
        country.get("referenceDifferences", []) == published_differences(),
        f"the payload's referenceDifferences are not the ones that {RULINGS_PATH} sets "
        "and the engine doesn't give, each with its basis",
    )
    require(
        len(restored["modelStats"]) == BOARD_MODELS
        and {r["model"] for r in restored["modelStats"]} == models,
        "the export on the base references lost a model",
    )
    require_output_grid(
        restored, base, models, exclusions=base_exclusion_record()["exclusions"]
    )
    require_output_grid(
        country,
        restored,
        models,
        exclusions=release_exclusion_record()["exclusions"],
        moved=moved_references(),
        listed=readings_outputs(),
    )
    drift = incumbent_drift(restored["modelStats"], previous)
    require(
        not drift,
        f"with {BASE_RELEASE}'s references put back, incumbent modelStats drift: "
        f"{drift}",
    )
    groups = scored_output_groups(base)
    # The direct count must first reproduce the published figures.
    for source in (base, restored):
        require_heatmap_rates(source, groups)
    groups = scored_output_groups(country)
    require_heatmap_rates(country, groups)
    require_exact_changes(country, base, groups)
    require_program_stats(country, base, restored, groups, models)
    verify_new_grid(bundle, country, restored)
    by_model = {row["model"]: row for row in country["modelStats"]}
    drift = sorted(
        model
        for model, row in previous.items()
        if unscored_fields(by_model[model]) != unscored_fields(row)
    )
    require(
        not drift,
        f"a field no score decides is not {BASE_RELEASE}'s in the rows of {drift}",
    )


def verify_recount(
    country: dict, folder: Path, readings_sha256: str | None = None
) -> None:
    """policybench.recount, which imports none of the scorer's code, must get the
    payload's scores, output counts and cells from the saved files, and the new
    models' cost and tokens. ``readings_sha256`` is the pin of the accepted answers;
    without it, a folder that holds any is refused."""
    from policybench.recount import RecountError, verify_board

    try:
        verify_board(
            country,
            folder,
            usage_of=tuple(MODELS.values()),
            readings_sha256=readings_sha256,
        )
    except RecountError as error:
        raise SystemExit(str(error)) from error


def changed_explanations() -> dict[tuple[str, str], str]:
    """The reference explanations this release changes, as the payload shows them."""
    column = load_audit_script("narratives").FIELDS.index("explanation")
    before = explanation_rows(base_commit_blob(REFERENCE_EXPLANATIONS))
    after = explanation_rows(release_explanations())
    return {
        key: str(row[column]).strip()
        for key, row in after.items()
        if before[key][column] != row[column]
    }


def verify_snapshot_reference_pins(snapshot: Path) -> None:
    """Committed snapshot references equal the base release's before the freeze
    and this release's after it."""
    if live_pointer()["tag"] == RELEASE_TAG:
        verify_reference_pins(snapshot, "committed reference")
    else:
        verify_base_reference_pins(snapshot, "committed reference")


def verify_queued_wording(bundle: Path, payload: dict) -> None:
    """The texts this release publishes hold what docs/queued_wording.json asks
    of it."""
    from policybench.queued_wording import load_queue, queue_problems

    pd = object_pandas()
    annotations = bundle / "annotations"
    rows_name, notes_name = ANNOTATION_CSV_NAMES
    notes = pd.read_csv(annotations / notes_name, dtype=str, keep_default_na=False)
    problems = queue_problems(
        load_queue(ROOT / QUEUED_WORDING_PATH),
        record_entries=json.loads((annotations / ADJUDICATIONS).read_text())[
            "adjudications"
        ],
        case_notes={
            f"{r.country}__{r.scenario_id}__{r.variable}": r.case_annotation
            for r in notes.itertuples(index=False)
        },
        pointer_tag=RELEASE_TAG,
        payload=payload,
        published=[
            (annotations / name).read_text(encoding="utf-8")
            for name in (notes_name, rows_name, REFERENCE_EXPLANATIONS.name)
        ],
    )
    require(
        not problems, f"queued wording check failed on {RELEASE_TAG}: {problems[:8]}"
    )


def export(args, bundle, live) -> dict:
    """Export into scratch, preserve incumbent statistics, and gate release."""
    require_combined_predictions(bundle)
    # An early or partial export is a look at the fold, before any reference is
    # installed or case judged. It can't become a release.
    preview = args.early or args.partial
    if not args.early:
        verify_verdict_inventory(args.stage_dir / "audit")
    if not preview:
        stage_upgrade(args.stage_dir)
        verify_snapshot_reference_pins(SNAPSHOT)
        verify_reference_pins(bundle / "us", "staged reference")
    verify_staged_explanations(bundle, upgraded=not preview)
    if not args.early:
        verify_parse_failure_flags(args.stage_dir)
        verify_new_model_inputs(args.stage_dir)
        verify_no_cache_replays(args.stage_dir)
        verify_rendered_audit(args.stage_dir, load_seed(args.stage_dir))
        # The runs passed the eleven run-folder gates on exactly the files the
        # stage folded.
        verify_run_gate_pins()
        verify_judge_provenance(
            args.stage_dir / "audit" / "cases",
            rejudged_cases(args.stage_dir),
            JUDGE_PROVENANCE,
        )
    outputs = {}
    reopened = frozenset() if preview else unkept_cases(args.stage_dir)
    if not preview:
        # The annotation files the decided and the re-opened cases' fields come
        # from.
        from policybench.adjudications import verified_exclusion_keys

        verified_exclusion_keys(
            json.loads((bundle / "annotations" / ADJUDICATIONS).read_text()),
            bundle / "us",
            args.stage_dir / "audit" / "cases",
        )
        verify_staged_annotations(bundle, reopened)
    payload = build_payload(
        bundle,
        live,
        partial=args.partial,
        early=args.early,
        outputs=outputs,
        reopened=reopened,
        decided=frozenset() if preview else decided_cases(),
        reworded_notes=frozenset() if preview else queued_reworded_notes(),
        upgraded=None if preview else UPGRADED_CASES,
    )
    if not preview:
        verify_queued_wording(bundle, payload)
    repository_inputs = None if args.early else repository_input_hashes()
    stats = payload["countries"]["us"]["modelStats"]
    path = args.stage_dir / (
        f"PARTIAL-data-board{BOARD_MODELS}.json"
        if args.partial
        else f"data-board{BOARD_MODELS}.json"
    )
    outputs["us/data.json"] = json.dumps(payload["countries"]["us"]).encode()
    for relative, contents in outputs.items():
        destination = bundle / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        write_whole(destination, contents)
    write_text(path, payload_text(payload))
    # Keep the freeze input identical to the gated payload, carried usage included.
    clone_or_copy(path, bundle / "data.json")
    ranked = sorted(stats, key=lambda s: (-s["exact"], -s["score"], s["model"]))
    label = "PARTIAL common cohort" if args.partial else "STAGED"
    if FACTS.rehearsal:
        label = f"REHEARSAL {label}"
    for index, row in enumerate(ranked, 1):
        if row["model"] in MODELS.values():
            print(
                f"{label} {row['model']}: exact={row['exact']:.6f}% "
                f"rank={index}/{BOARD_MODELS} n={row['n']}"
            )
    if not args.early:
        write_json(
            args.stage_dir / "release-ready.json",
            {
                "release_tag": RELEASE_TAG,
                "rehearsal": FACTS.rehearsal,
                "base_tag": BASE_TAG,
                "base_sha256": BASE_SHA256,
                "payload_sha256": digest(path),
                "models": BOARD_MODELS,
                "partial": False,
                "files": {
                    str(p.relative_to(args.stage_dir)): digest(p)
                    for p in receipt_files(args.stage_dir, bundle)
                },
                # A repository file, so outside "files", which binds stage files.
                "review": review_digests(),
                "judge_provenance": {
                    "path": JUDGE_PROVENANCE_PATH,
                    "sha256": digest(JUDGE_PROVENANCE),
                },
                "run_gates": {
                    "path": RUN_GATES_PATH,
                    "sha256": digest(RUN_GATES),
                },
                "repository_inputs": repository_inputs,
            },
        )
    return payload


def receipt_files(stage: Path, bundle: Path) -> list[Path]:
    """The stage files the receipt binds: the annotations, references, answers,
    run files and installed build the payload came from, the records that say what
    the adjudication and verdict gates allow, and every judged case's evidence."""
    files = [p for p in (bundle / "annotations").iterdir() if p.is_file()]
    files += [
        bundle / "us" / name
        for name in (*REFERENCE_FILES, READINGS_NAME, "predictions.csv")
    ]
    files += [p for p in (stage / "inputs").rglob("*") if p.is_file()]
    files += [
        stage / BUILD_COPY / name
        for name in sorted(expected_upgrade_record()["sha256"])
    ]
    files += [
        path
        for path in (
            stage / PROMPT_CHANGES,
            stage / AMENDMENTS,
            stage / RESTATED,
            stage / "stage.json",
            stage / "model-provenance.json",
        )
        if path.is_file()
    ]
    files += [
        p
        for p in (stage / "audit").rglob("*")
        if p.is_file()
        and p.name
        in {
            "verdict.json",
            "verdict.meta.json",
            "prompt.md",
            "claude.transcript.jsonl",
            "cases.jsonl",
            "schema.json",
        }
    ]
    return files


# --- The engine upgrade and the ruled drops ----------------------------------
#
# PolicyBench scores against the newest policyengine-us. The audit folder
# (REFERENCE_AUDIT) holds the build: every reference computed on RELEASE_ENGINE and
# the ones the rulings correct, the exclusion record less the returned drops and with
# the approved ones, the accepted answers, and the check that the newest release on
# PyPI still gives every scored output the same value in the reference sweep. That
# check leaves out the other accepted answers, which verify_readings holds to
# RELEASE_ENGINE. --step install-references puts the build into the stage, corrects the
# explanations the spec lists, sets aside only the verdicts whose prompts changed or
# whose output is scored in another way, and re-runs prepare_audit in place.


def engine_older(older: str, newer: str) -> bool:
    """Whether one 'policyengine-us X.Y.Z' release precedes another."""

    def parts(engine) -> tuple[int, ...] | None:
        if not isinstance(engine, str) or not engine.startswith(ENGINE_PREFIX):
            return None
        try:
            return tuple(int(p) for p in engine.removeprefix(ENGINE_PREFIX).split("."))
        except ValueError:
            return None

    a, b = parts(older), parts(newer)
    return a is not None and b is not None and a < b


def reference_values(raw: bytes, label: str) -> dict[tuple[str, str], float]:
    """Each output's value in a reference CSV, every output once and finite."""
    import csv

    rows = list(csv.DictReader(raw.decode().splitlines()))
    values = {spec_key(row): float(row["value"]) for row in rows}
    require(
        len(rows) == len(values) == BASE_OUTPUTS
        and all(map(math.isfinite, values.values())),
        f"{label} does not give each of {BASE_OUTPUTS} outputs one finite value",
    )
    return values


def swept_values(raw: bytes, label: object) -> dict[tuple[str, str], float]:
    """What an engine's own sweep of the references gives for every output."""
    import csv
    import io

    rows = list(csv.DictReader(io.StringIO(raw.decode(), newline="")))
    values = {spec_key(row): float(row["recomputed"]) for row in rows}
    require(
        len(rows) == len(values) == BASE_OUTPUTS
        and all(map(math.isfinite, values.values())),
        f"{label} does not cover every output once",
    )
    return values


def computed_values(root: Path | None = None) -> dict[tuple[str, str], float]:
    """What RELEASE_ENGINE gives for every output, from the build's own sweep."""
    path = AUDIT_FILES["computed.csv"]
    return swept_values(((ROOT if root is None else root) / path).read_bytes(), path)


def base_reference_values() -> dict[tuple[str, str], float]:
    raw = base_commit_blob((SNAPSHOT / CSV_NAME).relative_to(ROOT))
    return reference_values(raw, f"{BASE_RELEASE}'s references")


def dropped_outputs() -> set[tuple[str, str]]:
    """Every output the release doesn't score: the base release's drops, less the
    returned ones, and its own."""
    earlier = {spec_key(item) for item in base_exclusion_record()["exclusions"]}
    return (earlier - returned_exclusions().keys()) | set(
        map(spec_key, ruled_exclusions())
    )


def verify_reference_moves(root: Path | None = None) -> None:
    """No scored answer moves by more than a cent, on the engine or in the file,
    unless the rulings correct it.

    Every other output this release scores is held to its published value, in the
    engine's own sweep and in the reference file. A corrected one is held to its
    ruling (verify_corrections). The outputs the file does change must be the ones
    its sidecar lists. A dropped output, earlier or this release's, keeps the value
    it was decided on in the file, and verify_rechecked_exclusions asks for a reason
    where the engine gives another.
    """
    root = ROOT if root is None else root
    before = base_reference_values()
    after = reference_values(
        (root / AUDIT_FILES[CSV_NAME]).read_bytes(), f"the {RELEASE_ENGINE} build"
    )
    engine = computed_values(root)
    require(
        before.keys() == after.keys() == engine.keys(),
        f"the {RELEASE_ENGINE} build covers other outputs than {BASE_RELEASE}",
    )
    dropped, corrected = dropped_outputs(), corrected_references()
    both = sorted(dropped & corrected.keys())
    require(not both, f"{RULINGS_PATH} corrects outputs this release drops: {both}")
    for label, values in (("engine", engine), ("reference file", after)):
        moved = sorted(
            key
            for key in before.keys() - dropped - corrected.keys()
            if moves_beyond_a_cent(key[1], before[key], values[key])
        )
        require(
            not moved,
            f"the {RELEASE_ENGINE} {label} moves scored answers by more than a cent "
            f"and no ruling corrects them ({len(moved)}): "
            + ", ".join(f"{k} {before[k]!r} -> {values[k]!r}" for k in moved[:8]),
        )
    kept = sorted(key for key in dropped if before[key] != after[key])
    require(not kept, f"the build changes excluded references: {kept[:8]}")
    changed = {output_case(key) for key in before if before[key] != after[key]}
    require(
        changed == UPGRADED_CASES,
        "the build's sidecar does not list the references it changed: "
        f"{sorted(changed ^ UPGRADED_CASES)[:8]}",
    )
    verify_corrections(corrected, after, engine)


def verify_corrections(corrected: dict, after: dict, engine: dict) -> None:
    """The build writes each corrected reference as its ruling gives it, its source
    follows from its amounts and the engine's own value, and the sidecar gives both
    values and what the correction rests on, once for each. The cause there tells a
    reference worked out from the question's whole dollars from the others that the
    engine doesn't give. A move of a cent or less to the engine's own value is the
    build's to make, and no ruling's, and so is an answer that keeps the engine's own
    value: the importer refuses such corrections too."""
    strictly(outputs_once, BUILT_REVISION)
    needless = sorted(
        key
        for key, item in corrected.items()
        if item["new"] == engine[key]
        and not moves_beyond_a_cent(key[1], item["old"], item["new"])
    )
    require(
        not needless,
        f"{RULINGS_PATH} corrects {needless} by a cent or less, or not at all, to the "
        "engine's own value, which needs no correction",
    )
    astray = sorted(k for k, item in corrected.items() if after[k] != item["new"])
    require(not astray, f"the build doesn't give the corrected references of {astray}")

    # Where the accepted answers were worked out with the references' engine, its run
    # behind them and this one are one run, and give one amount.
    one_run = "run_again" not in accepted_answers_engines()

    def as_ruled(key: tuple[str, str], item: dict) -> bool:
        given = item["new"] if item["source"] == FROM_ENGINE else item["engine_value"]
        sourced = source_by_amounts(key, item, engine[key]) == item["source"]
        fits = not one_run or item["engine_with_cents"] == engine[key]
        return sourced and fits and same_to_the_cent(key[1], given, engine[key])

    wrong = sorted(k for k, item in corrected.items() if not as_ruled(k, item))
    require(
        not wrong,
        f"the engine doesn't give what {RULINGS_PATH}'s corrections say it does: "
        + ", ".join(f"{key} {engine[key]!r}" for key in wrong),
    )
    listed = {
        spec_key(item): item
        for item in BUILT_REVISION.get("changed", [])
        if "authorities" in item
    }
    want = {
        key: {
            "previous": item["old"],
            "regenerated": item["new"],
            **{name: item[name] for name in ("cause", "basis", "authorities")},
            **({} if item["source"] == FROM_ENGINE else {"engine_value": engine[key]}),
        }
        for key, item in corrected.items()
    }
    off = sorted(
        key
        for key in listed.keys() | want.keys()
        if key not in listed
        or key not in want
        or not same({name: listed[key].get(name) for name in want[key]}, want[key])
        or ("engine_value" in listed[key]) is not ("engine_value" in want[key])
    )
    require(
        not off, f"the build's sidecar does not give the rulings' corrections: {off}"
    )


def verify_readings() -> None:
    """The build's accepted answers are the approved record byte for byte, fit its
    references and hold on the same engine, and the sidecar says how and keeps the
    record of every exclusion that returned."""
    from policybench.reference_exclusions import split_reference_csv
    from policybench.reference_readings import verify_readings_against_reference

    require(
        audit_pin(READINGS_NAME)
        == AUDIT_SHA256["accepted_readings"]
        == RELEASE_REFERENCE_SHA256[READINGS_NAME],
        f"{AUDIT_FILES[READINGS_NAME]} is not a copy of "
        f"{AUDIT_FILES['accepted_readings']}",
    )
    entries = accepted_readings()
    scored, _, _ = split_reference_csv(ROOT / AUDIT_FILES[CSV_NAME])
    try:
        verify_readings_against_reference(scored, entries)
    except ValueError as error:
        raise SystemExit(
            f"the accepted answers don't fit the build's references: {error}"
        ) from None
    records = {spec_key(i): i for i in base_exclusion_record()["exclusions"]}
    want = {
        "accepted_readings": {
            "sha256": RELEASE_REFERENCE_SHA256[READINGS_NAME],
            "households": len(entries),
            "outputs": len(readings_outputs()),
            **accepted_answers_engines(),
        },
        "returned_exclusions": [
            {
                **dict(zip(KEY, key, strict=True)),
                "because": item["because"],
                "decision": item["decision"],
                "record": records[key],
            }
            for key, item in returned_exclusions().items()
        ],
    }
    wrong = sorted(
        name for name in want if not same(BUILT_REVISION.get(name), want[name])
    )
    require(
        not wrong,
        f"the build's sidecar has the wrong {' and '.join(wrong)} for its own files",
    )


def verify_rechecked_exclusions(revision: dict, root: Path | None = None) -> None:
    """The sidecar explains every drop whose engine value isn't, to the cent, the
    value it was decided on, and only those. That covers this release's drops too:
    the engine may have fixed the defect behind one since its reference was published.

    Each entry gives the value the record keeps, the engine's own value and the
    reason, which must be the published key's, the build's sweep's and the
    approved actions'."""
    before, engine = base_reference_values(), computed_values(root)
    want = {
        key
        for key in dropped_outputs()
        if not same_to_the_cent(key[1], before[key], engine[key])
    }
    listed = revision.get("excluded_outputs_rechecked")
    require(
        isinstance(listed, list)
        and len(listed) == len(want)
        and {spec_key(item) for item in listed} == want,
        f"the build rechecks {len(listed or [])} drops, and "
        f"{len(want)} have another engine value than the one they were decided on",
    )
    actions = _audit_json(
        FINAL_ACTIONS_PATH if root is None else root / FINAL_ACTIONS_PATH
    )
    ruled = strictly(
        by_output, actions.get("excluded_rechecked", []), FINAL_ACTIONS_PATH.name
    )
    reasons = {key: item["reason"] for key, item in ruled.items()}
    on_engine = "value_on_" + FACTS.engine_version.replace(".", "_")
    wrong = sorted(
        key
        for key, item in ((spec_key(item), item) for item in listed)
        if not same(item.get("kept_value"), before[key])
        or not same(item.get(on_engine), engine[key])
        or not str(item.get("reason") or "").strip()
        or item["reason"] != reasons.get(key)
    )
    require(
        not wrong,
        "the build's rechecks give another value or reason than the published key, "
        f"the engine's sweep and {FINAL_ACTIONS_PATH.name}: {wrong[:8]}",
    )


def require_own_timing(timing: dict) -> None:
    """The timing record isn't a rehearsal's, unless this is one. The record keeps
    that flag through its final build and its publication check."""
    require(
        FACTS.rehearsal or not timing.get("rehearsal"),
        f"{SWEEP_TIMING_PATH} is a rehearsal's; the release needs its own",
    )


def require_release_pins() -> None:
    """The audit folder's files describe one build of this release.

    Each must be the copy at HEAD. The sidecar must name the script, the rulings,
    the evidence, the list and the base it was built from, and the timing record's
    final build must name the same files.
    """
    require_audit_files()
    provenance = BUILT_REVISION.get("provenance") or {}
    want = {
        "builder_sha256": AUDIT_SHA256["builder"],
        "actions_sha256": AUDIT_SHA256["final_actions"],
        "decisions_sha256": AUDIT_SHA256["rulings"],
        "importer_sha256": AUDIT_SHA256["importer"],
        "evidence_sha256": AUDIT_SHA256["evidence"],
        "public_text_sha256": AUDIT_SHA256["public_text"],
        "readings_sha256": AUDIT_SHA256["readings"],
        "reference_readings_sha256": AUDIT_SHA256["accepted_readings"],
        "alternative_values_sha256": AUDIT_SHA256["alternative_values"],
        "list_sha256": FACTS.list_sha256,
        "base_commit": BASE_COMMIT,
    }
    wrong = sorted(
        name for name, value in want.items() if provenance.get(name) != value
    )
    require(not wrong, f"the build's sidecar was made from other files: {wrong}")
    require(
        FACTS.rehearsal or not provenance.get("rehearsal"),
        "the build is a rehearsal's; the release needs its own",
    )
    timing = _audit_json(SWEEP_TIMING_PATH)
    require_own_timing(timing)
    final = timing.get("final_build") or {}
    built = ("computed.csv", *RELEASE_REFERENCE_FILES, "reference_traces.json")
    require(
        ENGINE_PREFIX + str(final.get("engine")) == RELEASE_ENGINE
        and final.get("builder_sha256") == AUDIT_SHA256["builder"]
        and final.get("checked_reform_sha256") == AUDIT_SHA256["checked_reform"]
        and final.get("actions_sha256") == AUDIT_SHA256["final_actions"]
        and final.get("build_sha256") == {name: AUDIT_SHA256[name] for name in built},
        f"{SWEEP_TIMING_PATH}'s final build is not the committed reference-build/",
    )


def verify_defect_check(root: Path | None = None) -> None:
    """The engine defects behind earlier drops are still fixed on RELEASE_ENGINE.

    The record must come from the committed script, builder, base release and build,
    cover every output an earlier release dropped for an engine defect, and give the
    build's own value for it. ``conventions`` and ``defect_present`` are what the
    paper reads to say so (PaperResults.defect_still_fixed_evidence). Where the
    script has a rule for the defect, the record gives the household's figures and
    they show the rule at work; elsewhere it says nothing about the defect.
    """
    from policybench.reference_exclusions import ENGINE_DEFECT

    root = ROOT if root is None else root
    record = _audit_json(DEFECT_CHECK_PATH)
    # The record's own path isn't taken for it: only this module sets the conventions.
    builder = load_audit_script("builder")
    conventions = f"{builder.FIXES_REL}/{builder.FIX_ENTRY}.py"
    want = {
        "kind": "defect_still_fixed_evidence",
        "engine": RELEASE_ENGINE,
        "generator": str(AUDIT_FILES["defect_script"]),
        "generator_sha256": AUDIT_SHA256["defect_script"],
        "builder_sha256": AUDIT_SHA256["builder"],
        "checked_reform_sha256": AUDIT_SHA256["checked_reform"],
        "base_commit": BASE_COMMIT,
        "computed_csv_sha256": AUDIT_SHA256["computed.csv"],
        "conventions": conventions,
        "conventions_sha256": digest(root / conventions),
    }
    wrong = sorted(name for name, value in want.items() if record.get(name) != value)
    require(
        not wrong,
        f"{DEFECT_CHECK_PATH} is not a check of this build: {wrong}; rerun "
        "check_defect_still_fixed.py",
    )
    require(
        FACTS.rehearsal or not record.get("rehearsal"),
        f"{DEFECT_CHECK_PATH} is a rehearsal's; the release needs its own",
    )
    defects = {
        spec_key(item): item["root_cause"]
        for item in base_exclusion_record()["exclusions"]
        if item["reason_code"] == ENGINE_DEFECT
    }
    listed = record.get("items") or []
    items = {spec_key(item): item for item in listed}
    computed = computed_values(root)
    require(
        len(listed) == len(items)
        and {key: item.get("root_cause") for key, item in items.items()} == defects
        and all(
            same(item.get("engine_value"), computed[k]) for k, item in items.items()
        ),
        f"{DEFECT_CHECK_PATH} does not cover every output an earlier release dropped "
        "for an engine defect, at the build's values",
    )
    rules = load_audit_script("defect_script").RULES

    def shown_fixed(item: dict) -> bool:
        figures = item.get("figures")
        if item["root_cause"] not in rules:
            return figures is None and item.get("defect_present") is None
        names, applied = rules[item["root_cause"]]
        return (
            item.get("defect_present") is False
            and isinstance(figures, dict)
            and set(figures) == set(names)
            and all(map(is_amount, figures.values()))
            and applied(figures)
        )

    unfixed = sorted(key for key, item in items.items() if not shown_fixed(item))
    require(
        not unfixed,
        f"{DEFECT_CHECK_PATH} does not say the defect is gone for {unfixed}",
    )


def verify_base_engine(root: Path | None = None) -> None:
    """The build is on RELEASE_ENGINE, follows the base release's engine, moves no
    scored answer the rulings don't correct, and the project pins it.

    In a rehearsal the project may still pin the base release's engine, since the
    pins change with the release's own commit.
    """
    root = ROOT if root is None else root
    meta_path = root / AUDIT_FILES[META_NAME]
    require(
        meta_path.is_file()
        and digest(meta_path) == RELEASE_REFERENCE_SHA256[META_NAME],
        f"the committed {AUDIT_FILES[META_NAME]} is off its pin",
    )
    sidecar = strictly(read_record, meta_path.read_bytes(), meta_path.name)
    before = json.loads(base_commit_blob((SNAPSHOT / META_NAME).relative_to(ROOT)))
    revisions = sidecar.get("revisions") or [{}]
    require(
        revisions[:-1] == before["revisions"]
        and revisions[-1].get("engine_version") == RELEASE_ENGINE
        and revisions[-1].get("previous_engine_version") == BASE_ENGINE,
        f"the build's sidecar does not add one upgrade, from {BASE_ENGINE} to "
        f"{RELEASE_ENGINE}",
    )
    verify_reference_moves(root)
    verify_rechecked_exclusions(revisions[-1], root)
    engine = RELEASE_ENGINE
    if FACTS.rehearsal:
        try:
            verify_engine_pins(BASE_ENGINE, root=root)
            engine = BASE_ENGINE
        except SystemExit:
            pass
    verify_engine_pins(engine, root=root)


def _upgrade_target_hashes() -> dict[str, str]:
    """What the staged files install-references replaces must become."""
    return {
        **{
            f"publish/{RUN_NAME}/us/{name}": RELEASE_REFERENCE_SHA256[name]
            for name in RELEASE_REFERENCE_FILES
        },
        f"publish/{RUN_NAME}/annotations/{REFERENCE_EXPLANATIONS.name}": (
            upgraded_explanations_sha256()
        ),
    }


def _verify_install_inputs(stage: Path) -> None:
    """Verify prepared stage inputs before or while resuming install-references."""
    receipt = json.loads((stage / "stage.json").read_text())
    files = receipt.get("files") if isinstance(receipt, dict) else None
    require(isinstance(files, dict), "stage.json records no prepared files")
    us = Path("publish") / RUN_NAME / "us"
    expected = {str(us / name) for name in (*REFERENCE_FILES, "predictions.csv")}
    expected |= {
        str(Path("inputs") / slug / name) for slug in MODELS for name in PINNED_INPUTS
    }
    require(
        expected <= set(files),
        f"stage.json does not record {sorted(expected - set(files))}",
    )
    upgrade_targets = _upgrade_target_hashes()
    for name, pin in files.items():
        path = (stage / name).resolve()
        allowed = {pin}
        if name in upgrade_targets:
            allowed.add(upgrade_targets[name])
        require(
            path.is_relative_to(stage.resolve())
            and path.is_file()
            and digest(path) in allowed,
            f"staged input changed since prepare: {name}",
        )
    provenance = json.loads((stage / "model-provenance.json").read_text())
    require(
        isinstance(provenance, dict) and set(provenance) == set(MODELS.values()),
        f"model-provenance.json does not describe exactly {sorted(MODELS.values())}",
    )
    for slug, model in MODELS.items():
        inputs = stage / "inputs" / slug
        state = json.loads((inputs / "run_state.json").read_text())
        entry = provenance[model]
        fingerprint = state.get("treatment_fingerprint")
        require(
            isinstance(entry, dict)
            and entry.get("predictions_sha256") == digest(inputs / "predictions.csv")
            and entry.get("treatment_fingerprint") == fingerprint,
            f"model-provenance.json disagrees with staged inputs/{slug}",
        )


def _verify_newer_engine_comparison_csv(
    csv_path: Path,
    build_dir: Path,
    expected_engine: str,
    expected_total_same: int,
) -> bool:
    """Whether a newer engine's comparison file covers every output of the
    committed build, keeps ``value``, ``reference_value``, ``delta`` and ``same``
    consistent on every row, marks as scored exactly the outputs this release scores,
    and gives each of those the build's value on ``expected_engine``. A corrected
    reference is the rulings' value, and an output that isn't scored has a reference
    that nothing here approves, so every row, scored or not, starts from what
    RELEASE_ENGINE gave in the build's own sweep. The file has one value for each
    output, so it says nothing of an output's other accepted answers."""
    import csv

    pd = object_pandas()
    corrected = corrected_references().keys()

    from policybench.reference_exclusions import (
        exclusion_keys,
        load_reference_exclusions,
        read_reference_csv,
    )

    required_cols = {
        "scenario_id",
        "variable",
        "reference_engine",
        "engine",
        "reference_value",
        "value",
        "delta",
        "same",
        "scored",
    }
    try:
        exclusions = load_reference_exclusions(build_dir)
        # Validate CSV exclusion-key spelling via the shared #310 guard.
        read_reference_csv(build_dir / "reference_outputs.csv", exclusions)
        excl_keys = exclusion_keys(exclusions)
        with (build_dir / "reference_outputs.csv").open(
            encoding="utf-8", newline=""
        ) as src:
            all_ref_map = {
                (r["scenario_id"], r["variable"]): float(r["value"])
                for r in csv.DictReader(src)
            }
        with (build_dir / "computed.csv").open(encoding="utf-8", newline="") as src:
            computed = [
                ((r["scenario_id"], r["variable"]), float(r["recomputed"]))
                for r in csv.DictReader(src)
            ]
        swept = dict(computed)
        pinned_map = {
            k: swept[k] if k in corrected else v
            for k, v in all_ref_map.items()
            if k not in excl_keys
        }
        frame = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    except Exception:
        return False
    if len(computed) != len(swept) or swept.keys() != all_ref_map.keys():
        return False
    if not required_cols.issubset(frame.columns) or len(frame) != BASE_OUTPUTS:
        return False
    if frame.duplicated(subset=["scenario_id", "variable"]).any():
        return False
    release_ver = RELEASE_ENGINE.removeprefix(ENGINE_PREFIX)
    if set(frame["reference_engine"]) != {release_ver}:
        return False
    if set(frame["engine"]) != {expected_engine}:
        return False
    seen_all: set[tuple[str, str]] = set()
    seen_scored: set[tuple[str, str]] = set()
    same_count = 0
    for row in frame.itertuples(index=False):
        key = (row.scenario_id, row.variable)
        if key not in all_ref_map or key in seen_all:
            return False
        seen_all.add(key)
        if row.same not in {"True", "False"} or row.scored not in {"True", "False"}:
            return False
        try:
            ref_val = float(row.reference_value)
            new_val = float(row.value)
            delta = float(row.delta)
        except (TypeError, ValueError):
            return False
        if not (
            math.isfinite(ref_val) and math.isfinite(new_val) and math.isfinite(delta)
        ):
            return False
        if ref_val != swept[key] or delta != new_val - ref_val:
            return False
        if (row.same == "True") != (new_val == ref_val):
            return False
        if row.same == "True":
            same_count += 1
        if row.scored == "True":
            if key not in pinned_map or row.same != "True":
                return False
            seen_scored.add(key)
            if not (ref_val == pinned_map[key] and new_val == ref_val and delta == 0.0):
                return False
        else:
            if key in pinned_map:
                return False
    return (
        seen_all == set(all_ref_map)
        and seen_scored == set(pinned_map)
        and len(seen_scored) == RELEASE_SCORED
        and same_count == expected_total_same
    )


def verify_publication_record(
    root: Path | None = None, *, checked_on_or_after: str | None = None
) -> dict:
    """The audit folder's publication check agrees with its build.

    The record must name RELEASE_ENGINE, still the newest on PyPI and with nothing
    compared, or a newer engine that gives every output this release scores the same
    value in the reference sweep. Either has exactly the form that sweep_timing.py
    writes (checked_form), and names the build's files and its builder, each at the
    committed bytes. The check runs before the freeze with
    ``--snapshot`` naming the build itself, and again after it. It doesn't recompute
    the other accepted answers: accepted_answers_engines says where those come from.

    With ``checked_on_or_after`` (release.json's snapshot_date, which --finalize
    passes), the record must also come from a check run on or after that day
    of the newest release on PyPI: its engine must equal pypi.newest_at_read,
    and pypi.read_at_utc must be a UTC stamp on or after that day.
    """
    root = ROOT if root is None else root
    timing = strictly(
        read_record, (root / SWEEP_TIMING_PATH).read_bytes(), SWEEP_TIMING_PATH
    )
    require_own_timing(timing)
    record = timing.get("publication_check")
    require(
        isinstance(record, dict) and isinstance(record.get("build_sha256"), dict),
        "sweep_timing.json holds no publication_check record with build hashes",
    )
    recorded = record["build_sha256"]
    checked = ENGINE_PREFIX + str(record.get("engine"))
    audit, table = REFERENCE_BUILD_DIR.parent, None
    try:
        compared = checked_form(root / audit, record, FACTS.engine_version)
        build = checked_build(root, audit, record)
        if compared:
            table = checked_table(root, audit, record)
            checked_sweep(root, record, table)
    except (OSError, KeyError, ValueError) as error:
        raise SystemExit(f"{SWEEP_TIMING_PATH}: {error}") from error
    sweep = record.get("check_sweep")
    install = sweep.get("engine_install") if isinstance(sweep, dict) else None
    newer_engine_ok = (
        compared
        and engine_older(RELEASE_ENGINE, checked)
        and record.get("scored_same") == RELEASE_SCORED
        and type(record.get("outputs")) is int
        and record["outputs"] == BASE_OUTPUTS
        and type(record.get("same")) is int
        and table is not None
        and isinstance(sweep, dict)
        and sweep.get("builder_sha256") == AUDIT_SHA256["builder"]
        and sweep.get("checked_reform_sha256") == AUDIT_SHA256["checked_reform"]
        and isinstance(install, dict)
        and install.get("version") == str(record.get("engine"))
        and install.get("editable") is False
        and install.get("imported_from_package") is True
        and install.get("fresh_bytecode_cache") is True
        and type(install.get("files_verified")) is int
        and install["files_verified"] > 0
        and _verify_newer_engine_comparison_csv(
            table,
            build,
            str(record.get("engine")),
            record["same"],
        )
    )
    files = ("computed.csv", *RELEASE_REFERENCE_FILES)
    require(
        (newer_engine_ok or not compared)
        # The two sweeps are compared on the outputs this release scores, with one
        # value for each.
        and record.get("scored_outputs") == RELEASE_SCORED
        and set(recorded) >= {"builder", *files}
        and recorded["builder"] == AUDIT_SHA256["builder"]
        and all(recorded[name] == AUDIT_SHA256[name] for name in files)
        and all(
            (build / name).is_file() and digest(build / name) == pin
            for name, pin in recorded.items()
            if name != "builder"
        ),
        f"the audit's publication record disagrees with {RELEASE_ENGINE}'s "
        "references, engine, builder or scored answers, or with the committed "
        "reference-build/; rerun sweep_timing.py check as docs/claude56/design.md "
        "says",
    )
    if root == ROOT and compared:
        require(
            head_blob(record["output"]) == (root / record["output"]).read_bytes(),
            f"{record['output']} differs from its HEAD commit; commit it",
        )
    if checked_on_or_after is not None:
        require(
            utc_day(checked_on_or_after) is not None,
            f"no day to hold the publication check to: {checked_on_or_after!r}",
        )
        pypi = timing.get("pypi")
        pypi = pypi if isinstance(pypi, dict) else {}
        read = pypi.get("read_at_utc")
        stamped = (
            isinstance(read, str)
            and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", read) is not None
            and utc_day(read[:10]) is not None
        )
        require(
            pypi.get("source") == "https://pypi.org/pypi/policyengine-us/json"
            and isinstance(pypi.get("newest_at_read"), str)
            and str(record.get("engine")) == pypi["newest_at_read"]
            and stamped
            and read[:10] >= checked_on_or_after,
            "the audit's publication record does not check the newest "
            f"policyengine-us on or after {checked_on_or_after}: it checked "
            f"{record.get('engine')!r}, and PyPI's newest was "
            f"{pypi.get('newest_at_read')!r} when it read PyPI at {read!r}; rerun "
            "sweep_timing.py check as docs/claude56/design.md says",
        )
    return record


def grounding_lookup(
    path: Path, left_out: Collection[tuple[str, str]]
) -> dict[tuple[str, str], str]:
    """The audit grounding by output, as prepare_audit takes it, without the rows of
    ``left_out``: the outputs this release scores in another way (rescored_outputs).

    A row holds the engine's figures behind the published reference, and the prompt
    tells the judge that every diagnosis must agree with them. On an output whose
    reference is corrected, or that takes several answers, they would argue for a
    value the answer isn't scored against. The file itself stays as it was.

    Every render of the audit comes through here: prepare_cases, install_references
    and verify_rendered_audit, which the judge step and the freeze call. No carried
    verdict loses its facts. Every other output keeps its row word for word, and an
    output left out is always judged again (rejudged_always)."""
    object_pandas()

    grounding = read_csv(path)
    rows = {
        (str(r.scenario_id), str(r.variable)): str(r.grounding)
        for r in grounding.itertuples()
    }
    return {key: text for key, text in rows.items() if key not in left_out}


def ungrounded_cases(path: Path) -> list[str]:
    """The cases whose row of the grounding file this release leaves out."""
    rescored = rescored_outputs()
    held = grounding_lookup(path, ()).keys()
    return sorted(output_case(key) for key in held & rescored)


def verify_ungrounded(stage: Path, grounding: Path) -> None:
    """The rows left out are the ones prepare left out, which stage.json records. A
    ruling added or withdrawn since then needs a new stage: prepare has already
    dropped the verdicts of the cases it left without their facts."""
    recorded = json.loads((stage / "stage.json").read_text()).get(UNGROUNDED)
    now = ungrounded_cases(grounding)
    require(
        recorded == now,
        f"stage.json's {UNGROUNDED} aren't the grounding rows the rulings leave out "
        f"now: {sorted({*(recorded or [])} ^ {*now})[:8]}; prepare a new stage",
    )


# --- Corrected explanations --------------------------------------------------

WORDING_KEYS = frozenset({"scenario_id", "variable", "old_sha256", "new", "reason"})
# What the new text answers: 0 or 1 on a yes/no output, and the text's own words for it
# on an amount. The text's opening sentence gives the answer too, in a form the audit
# folder's script can read, and the two have to agree with the reference.
WORDING_SIDE = "states"
# The sha256 of each published explanation known to be wrong. This release corrects
# both.
KNOWN_CORRECTIONS = frozenset(
    {
        "1b1643a7aeaed832a20cdfc9c172e7e2e97cd7bc2cf83f9ce24d87ebbc4bf9e8",
        "d8b7a41f3c2a092c6f9872dfbe3cc84ec9c9381b5f4b4baa88fd339ac7d2390c",
    }
)


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def corrected_explanations(spec: dict | None = None) -> dict[tuple[str, str], dict]:
    """The reference explanations the spec corrects, by output.

    Each item names the output, the sha256 of the published text it replaces, the
    new text, what that text answers and the reason. The
    KNOWN_CORRECTIONS must be among them. A text still to be written stops a
    release; a rehearsal leaves the published one in place.
    """
    spec = load_spec() if spec is None else spec
    items = outputs_by_key(
        spec["wording"], WORDING_KEYS, "wording", frozenset({WORDING_SIDE})
    )
    missing = sorted(KNOWN_CORRECTIONS - {str(i["old_sha256"]) for i in items.values()})
    require(
        not missing,
        f"{SPEC_PATH}'s wording replaces no text with these sha256s: {missing}",
    )
    waiting = sorted(key for key, item in items.items() if unwritten(item["new"]))
    require(
        FACTS.rehearsal or not waiting,
        f"{SPEC_PATH}'s wording has no text yet for {waiting}",
    )
    for key, item in items.items():
        require(
            re.fullmatch(r"[0-9a-f]{64}", str(item["old_sha256"])) is not None
            and isinstance(item["reason"], str)
            and bool(item["reason"].strip()),
            f"{SPEC_PATH}'s wording of {key} needs the old text's sha256 and a reason",
        )
        require(
            text_sha256(str(item["new"])) != item["old_sha256"],
            f"{SPEC_PATH}'s wording of {key} changes nothing",
        )
        side = item.get(WORDING_SIDE)
        flag = key[1].endswith("_eligible")
        written = type(side) is int and side in (0, 1) if flag else type(side) is str
        require(
            key in waiting or written,
            f"{SPEC_PATH}'s wording of {key} needs {WORDING_SIDE!r}: 0 or 1 on a "
            f"yes/no output, the text's own words for its answer on an amount; it is "
            f"{side!r}",
        )
    return {key: item for key, item in items.items() if key not in waiting}


def correct_explanations(
    text: str,
    items: dict[tuple[str, str], dict],
    moved: dict[tuple[str, str], float] | None = None,
) -> str:
    """An explanations file with each item's text in place of the one it names;
    every other row keeps its bytes. ``moved`` has the release's value for each output
    whose reference changed, which is the one a new text has to state."""
    moved = moved or {}
    narratives = load_audit_script("narratives")
    header, body = narratives.parse_rows(text)
    column = narratives.FIELDS.index("explanation")
    value = narratives.FIELDS.index("reference_value")
    parts, seen = [header], set()
    for fields, raw in body:
        key = (fields[1], fields[2])
        item = items.get(key)
        if item is None:
            parts.append(raw)
            continue
        require(key not in seen, f"the explanations list {key} twice")
        seen.add(key)
        require(
            text_sha256(fields[column]) == item["old_sha256"],
            f"{SPEC_PATH}'s wording of {key} replaces a text the base release "
            "doesn't hold",
        )
        require(
            item["new"].split() != fields[column].split(),
            f"{SPEC_PATH}'s wording of {key} changes only the spacing",
        )
        reference = moved.get(key, float(fields[value]))
        require(
            narratives.states_value(
                item["new"], key[1], reference, item.get(WORDING_SIDE)
            ),
            f"{SPEC_PATH}'s wording of {key} doesn't state the reference, {reference}, "
            f"in its opening sentence and in what {WORDING_SIDE!r} gives. It can open "
            f"with {narratives.answer_sentence(key[1], reference)!r}",
        )
        fields = [*fields]
        fields[column] = item["new"]
        line = narratives.builder.format_row(fields)
        parts.append(line if raw.endswith("\n") else line.removesuffix("\n"))
    require(
        seen == set(items),
        f"{SPEC_PATH}'s wording names outputs with no explanation: "
        f"{sorted(set(items) - seen)}",
    )
    return "".join(parts)


@lru_cache(maxsize=4)
def _release_explanations(_pins: tuple[str, ...]) -> bytes:
    changed = BUILT_REVISION.get("changed", [])
    traces = _audit_json(AUDIT_FILES["reference_traces.json"])
    hand = _audit_json(HAND_NARRATIVES_PATH)
    if hand:
        require(
            head_blob(str(HAND_NARRATIVES_PATH))
            == (ROOT / HAND_NARRATIVES_PATH).read_bytes(),
            f"{HAND_NARRATIVES_PATH} differs from its HEAD commit; commit it",
        )
        refuse_marks(hand, HAND_NARRATIVES_PATH.name, FACTS)
    # The corrections go in first, since each names the published text. The rows whose
    # reference changed are then restated with the corrected words.
    corrected = corrected_explanations()
    twice = []
    for key, item in sorted(corrected.items()):
        words = hand.get("|".join(key), item["new"])
        if (words.get("text") if isinstance(words, dict) else words) != item["new"]:
            twice.append(key)
    require(
        not twice,
        f"{HAND_NARRATIVES_PATH} and {SPEC_PATH}'s wording give {twice} two texts",
    )
    moved = {spec_key(item): float(item["regenerated"]) for item in changed}
    text = correct_explanations(
        base_commit_blob(REFERENCE_EXPLANATIONS).decode(), corrected, moved
    )
    text, _ = load_audit_script("narratives").carry(
        text,
        changed,
        traces,
        hand,
        written=frozenset("|".join(key) for key in corrected.keys() & moved.keys()),
    )
    return text.encode()


def release_explanations() -> bytes:
    """us_case_reference_explanations.csv as this release publishes it: the base
    release's file, the rows whose reference changed restated by the audit folder's
    own script, and the spec's corrections."""
    paths = (
        ROOT / SPEC_PATH,
        ROOT / HAND_NARRATIVES_PATH,
        *(ROOT / AUDIT_FILES[name] for name in ("narratives", META_NAME)),
        ROOT / AUDIT_FILES["reference_traces.json"],
    )
    return _release_explanations(
        tuple(digest(path) if path.is_file() else UNSET for path in paths)
    )


def upgraded_explanations_sha256() -> str:
    """The sha256 every step after install-references holds the explanations to."""
    return hashlib.sha256(release_explanations()).hexdigest()


def __getattr__(name: str):
    # The freeze and the tests read this pin by name. It depends on the spec, so it
    # is worked out when asked for.
    if name == "UPGRADED_EXPLANATIONS_SHA256":
        return upgraded_explanations_sha256()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def review_digests() -> dict:
    """The outside reader's report and the list of what the reader was sent, as a stage
    and an export bind them. The list has the sha256 of each text, table and control."""
    return {
        "report_sha256": AUDIT_SHA256["review_report"],
        "sent_sha256": AUDIT_SHA256["review_sent"],
    }


def expected_upgrade_record() -> dict:
    """The references_installed record stage.json binds for this release."""
    return {
        "review": review_digests(),
        "audit": str(REFERENCE_AUDIT),
        "engine_version": RELEASE_ENGINE,
        "accepted_answers_engines": accepted_answers_engines(),
        "upgraded_cases": sorted(UPGRADED_CASES),
        "corrected_explanations": sorted(map(output_case, corrected_explanations())),
        "rescored_cases": sorted(rejudged_always()),
        "rulings_sha256": AUDIT_SHA256["rulings"],
        "sha256": {
            **{
                name: RELEASE_REFERENCE_SHA256[name] for name in RELEASE_REFERENCE_FILES
            },
            FINAL_ACTIONS_PATH.name: AUDIT_SHA256["final_actions"],
            REFERENCE_EXPLANATIONS.name: upgraded_explanations_sha256(),
        },
    }


def verify_paper_records() -> None:
    """What made-up answers score is recorded for the key and the accepted answers this
    release installs, and what the paper says of the states' tax tables can be told
    from its records. The paper refuses others too, but it is rendered once the board
    is frozen, and undoing a freeze is far more work than making a record again."""
    from policybench.paper_results import (
        always_zero_weighted_rates,
        check_always_zero,
        check_guessing_record,
        state_table_outputs,
        unsettled_state_tables,
    )
    from policybench.reference_exclusions import scored_reference_for

    readings = accepted_readings()
    several = sum(len(entry["outputs"]) for entry in readings)
    guesses = _audit_json(GUESSING_PATH)
    require(
        guesses.get("reference_readings_sha256") == AUDIT_SHA256["accepted_readings"],
        f"{GUESSING_PATH} is missing or about other accepted answers; make it again",
    )
    dropped, before = (
        {spec_key(item) for item in record["exclusions"]}
        for record in (release_exclusion_record(), base_exclusion_record())
    )
    # The build's references, less what its exclusion record drops.
    ids = {"scenario_id": str}
    scored, _ = scored_reference_for(ROOT / AUDIT_FILES[CSV_NAME], dtype=ids)
    scenarios = base_snapshot_frame("scenarios.csv", dtype=ids)
    try:
        controls = check_guessing_record(guesses, several)
        zero = always_zero_weighted_rates(scored, scenarios, readings)["exact"]
        check_always_zero(controls, zero, GUESSING_PATH)
        tables = _audit_json(STATE_TABLES_PATH)
        state_table_outputs(readings, AUDIT_SHA256["accepted_readings"], tables)
        # The paper says an earlier release already left out each of these.
        unsettled_state_tables(tables, dropped & before)
    except ValueError as error:
        raise SystemExit(str(error)) from None


def verify_reviewed() -> None:
    """The rulings, and the texts and lists that no other approved file names, are the
    ones the outside reader approved, and are committed: the corrected explanations, in
    the spec and in the audit folder, the words of the drops, the lock of the accepted
    answers, the lists of tax methods, what made-up answers score, and the run of the
    accepted answers' readings on another engine. The reader's report is what the
    reader's own job delivered on exactly the files in its packet
    (policybench/reviewed_files.py). A release calls this before every step, prepare and
    the freeze included, and the freeze again before it publishes."""
    audit = REVIEWED_PATH.parent
    try:
        review = Review(ROOT / audit, rehearsal=FACTS.rehearsal)
        spec = load_spec()
        names = review.check_files(spec)
        review.check_originals(spec)
        # A rehearsal's made-up record says that nobody read the files. A release takes
        # none, whatever its flag says.
        record = read_record((ROOT / REVIEWED_PATH).read_bytes(), REVIEWED_FILE)
        refuse_marks(record, REVIEWED_FILE, FACTS)
    except (ReviewedFilesError, RecordError) as error:
        raise SystemExit(str(error)) from None
    for name in names:
        path = audit / name
        require(
            head_blob(path) == (ROOT / path).read_bytes(),
            f"{path} differs from its HEAD commit; commit it",
        )


def write_review_files(packet: Path) -> None:
    """Puts each file under review into the packet for the outside reader, as it stands
    and at its place in the checkout, and prints its sha256. The packet's SENT.sha256
    lists these with everything else in it. It approves nothing."""
    for place, raw in as_they_stand(ROOT / REVIEWED_PATH.parent, load_spec()).items():
        path = packet / "files/W" / place
        path.parent.mkdir(parents=True, exist_ok=True)
        write_whole(path, raw)
        print(hashlib.sha256(raw).hexdigest(), path)


@lru_cache(maxsize=4)
def _second_run_holds(files: tuple[str, ...], whole: tuple) -> None:
    """The run of the accepted answers' readings on RELEASE_ENGINE, worked out again
    from the lock and the engines' own results, which takes some seconds. ``files`` are
    the sha256 of the record, the lock and the run, so that one step does it once."""
    try:
        check_again(
            ROOT / REFERENCE_AUDIT,
            (ROOT / AUDIT_FILES["accepted_readings"]).read_bytes(),
            dict(whole),
            rehearsal=FACTS.rehearsal,
        )
    except (AcceptedEnginesError, RecordError) as error:
        raise SystemExit(str(error)) from None


def verify_lock() -> None:
    """The accepted answers are the ones of the lock that counts, which an outside
    reader approved by its sha256 (policybench/outside_review.py), the engine that they
    were worked out with is the lock's, and so is that engine's own sweep of the
    references, which every correction names an amount of. Where RELEASE_ENGINE is
    another one, every reading behind the answers ran again on it and gave the same
    amounts, by the two engines' own results."""
    audit, engines = ROOT / REFERENCE_AUDIT, accepted_answers_engines()
    again = "run_again" in engines
    sweep = LISTS_SWEEP_PATH if again else AUDIT_FILES["computed.csv"]
    require(
        (ROOT / sweep).is_file(),
        f"{sweep} is missing: it is {engines['engine_version']}'s own sweep of the "
        "references, which the accepted answers were worked out with",
    )
    raw = (ROOT / sweep).read_bytes()
    require(head_blob(str(sweep)) == raw, f"{sweep} differs from its HEAD commit")
    locked = True
    try:
        lock = read_lock(audit)
        require_approved(lock, rehearsal=FACTS.rehearsal)
        require_sweep(lock, raw, engines["engine_version"])
        manifest = Manifest(lock)
        try:
            manifest.named(AUDIT_SHA256["accepted_readings"], RECORD_NAME)
        except LockError as error:
            if not FACTS.rehearsal:
                raise
            # A rehearsal can have made-up accepted answers, which no lock names.
            print(f"REHEARSAL: {error}")
            locked = False
    except (LockError, RecordError) as error:
        raise SystemExit(str(error)) from None
    corrected, own = corrected_references(), swept_values(raw, sweep)
    astray = sorted(
        key
        for key, item in corrected.items()
        if item["engine_with_cents"] != own.get(key)
    )
    require(
        not astray,
        f"{RULINGS_PATH} says that {engines['engine_version']} gives other amounts "
        f"than its sweep has, for {astray[:8]}",
    )
    if locked and again:
        _second_run_holds(
            (AUDIT_SHA256["accepted_readings"], digest(ROOT / LOCK_PATH))
            + (digest(ROOT / ACCEPTED_CHECK_PATH),),
            tuple(
                (key, item["new"])
                for key, item in sorted(corrected.items())
                if item["source"] == FROM_WHOLE_DOLLARS
            ),
        )


def verify_upgrade() -> None:
    """Everything a stage installs is one committed, approved build that moves only
    what the rulings correct, and the spec has every text this release needs."""
    load_spec()
    # A missing review has a message of its own, before the list of unwritten files.
    verify_reviewed()
    require_release_pins()
    release_exclusion_record()
    verify_base_engine()
    verify_readings()
    verify_lock()
    verify_defect_check()
    verify_paper_records()
    verify_publication_record()


def install_references(args) -> None:
    """Install the committed build in place on a prepared stage, keeping every
    unchanged verdict byte for byte and re-opening only the cases whose prompts
    change and those whose output is scored in another way (rejudged_always)."""
    from policybench.audit import build_audit_cases, prepare_audit

    object_pandas()
    stage = args.stage_dir
    require(args.grounding is not None, "install-references requires --grounding")
    verify_grounding(args.grounding)
    receipt_path = stage / "stage.json"
    require(receipt_path.is_file(), "install-references needs a prepared stage")
    receipt = json.loads(receipt_path.read_text())
    require_release_stage(receipt)
    require("seed" in receipt, "stage.json does not bind the audit seed")
    seed = receipt["seed"]
    verify_seed(seed)
    _verify_install_inputs(stage)
    verify_upgrade()
    verify_ungrounded(stage, args.grounding)

    bundle = stage / "publish" / RUN_NAME
    audit = stage / "audit"
    sources = {
        name: (ROOT / AUDIT_FILES[name]).read_bytes()
        for name in RELEASE_REFERENCE_FILES
    }
    sources[FINAL_ACTIONS_PATH.name] = (ROOT / FINAL_ACTIONS_PATH).read_bytes()
    sources[REFERENCE_EXPLANATIONS.name] = release_explanations()

    copy_dir = stage / BUILD_COPY
    copy_dir.mkdir(exist_ok=True)
    for name, blob in sources.items():
        write_whole(copy_dir / name, blob)
    for target in (stage / "scoring", bundle / "us"):
        for name in RELEASE_REFERENCE_FILES:
            write_whole(target / name, sources[name])
    (bundle / "annotations").mkdir(exist_ok=True)
    write_whole(
        bundle / "annotations" / REFERENCE_EXPLANATIONS.name,
        sources[REFERENCE_EXPLANATIONS.name],
    )
    receipt["files"].update(_upgrade_target_hashes())

    lookup = grounding_lookup(args.grounding, rescored_outputs())
    rebuilt = {
        case.case_id: case
        for case in build_audit_cases(
            bundle / "us",
            grounding_lookup=lookup,
            prediction_reader=load_combined_predictions,
        )
        if not case.to_manifest_row()["parse_failure_only"]
    }
    # A case whose reference or explanation changed is judged again if any model
    # missed it. An output nobody missed has no case, and a move the prompt's two
    # decimals don't show leaves the case and its verdict as they were, unless the
    # output is scored in another way: there the seed's verdict never stands.
    again = rejudged_always()
    prompts: dict[str, str] = {}
    for case in sorted(reworked_cases() & rebuilt.keys()):
        prompts[case] = text_sha256(release_prompt(rebuilt[case], seed, again))
        seeded = seed.get(case, {})
        if case not in again and prompts[case] == seeded.get("prompt_sha256"):
            continue
        verdict = audit / "cases" / case / "verdict.json"
        if verdict.is_file():
            try:
                meta = json.loads(verdict.with_name("verdict.meta.json").read_text())
                judged = meta.get("prompt_sha256")
            except (OSError, ValueError, AttributeError):
                judged = None
            if judged != prompts[case] or digest(verdict) == seeded.get(
                "verdict_sha256"
            ):
                set_aside(
                    audit,
                    case,
                    "install-references: this release changes the case's reference "
                    "value, its accepted answers, its scoring or its explanation",
                )
    # prepare_audit deletes the folder of a case it no longer lists.
    for case in sorted(again & seed.keys() - rebuilt.keys()):
        set_aside(
            audit,
            case,
            "install-references: every answer given to the case's output is now right",
        )

    prepare_audit(
        bundle / "us",
        audit,
        grounding_lookup=lookup,
        template_version=JUDGE_TEMPLATE_VERSION,
        prediction_reader=load_combined_predictions,
    )
    for case, expected_sha in prompts.items():
        prompt_path = audit / "cases" / case / "prompt.md"
        require(
            prompt_path.is_file() and digest(prompt_path) == expected_sha,
            f"reworked case {case} prompt.md disagrees with its rebuilt hash",
        )

    seeded = {case: item["prompt_sha256"] for case, item in seed.items()}
    ungrounded = frozenset(receipt[UNGROUNDED])
    changes = check_prompt_changes(audit, seeded, installed=True, ungrounded=ungrounded)
    write_json(
        stage / PROMPT_CHANGES,
        {key: sorted(value) for key, value in changes.items()},
    )
    pending = validate_verdicts(audit, remove_invalid=True, seed=seed, again=again)
    write_json(stage / "pending.json", pending)
    receipt["references_installed"] = {
        **expected_upgrade_record(),
        "reworked_prompt_sha256": prompts,
    }
    write_json(receipt_path, receipt)
    print(
        f"Installed {RELEASE_ENGINE} into {stage}: {len(changes['kept'])} kept, "
        f"{len(changes['changed'])} changed, {len(changes['added'])} new, "
        f"{len(changes['settled'])} settled; pending verdicts ({len(pending)}): "
        f"{pending}"
    )
    print(
        f"Accepted answers: {len(readings_outputs())} outputs take several, "
        f"{engines_said(accepted_answers_engines())}. The publication check doesn't "
        "recompute them."
    )


def references_installed(stage: Path) -> bool:
    """Whether the stage records this release's references as installed."""
    receipt = json.loads((stage / "stage.json").read_text())
    return isinstance(receipt, dict) and "references_installed" in receipt


def stage_upgrade(stage: Path) -> dict:
    """Require this release's references to be installed in ``stage``."""
    path = stage / "stage.json"
    require(path.is_file(), "stage lacks stage.json; run --step prepare")
    receipt = json.loads(path.read_text())
    verify_upgrade()
    expected = expected_upgrade_record()
    installed = receipt.get("references_installed")
    require(
        not isinstance(installed, dict)
        or installed.get("review") == expected["review"],
        "the stage was installed under another review of the release's own files; run "
        "--step install-references",
    )
    require(
        isinstance(installed, dict)
        and {k: v for k, v in installed.items() if k != "reworked_prompt_sha256"}
        == expected,
        f"the stage does not record the pinned {RELEASE_ENGINE} reference "
        "build; run --step install-references",
    )
    bound_prompts = installed.get("reworked_prompt_sha256")
    require(
        isinstance(bound_prompts, dict)
        and set(bound_prompts) == reworked_cases() & judged_cases(stage / "audit"),
        "stage.json's references_installed does not bind the prompts this release "
        "rebuilt; run --step install-references",
    )
    audit = stage / "audit"
    for case, expected_prompt_sha in bound_prompts.items():
        prompt_path = audit / "cases" / case / "prompt.md"
        require(
            isinstance(expected_prompt_sha, str)
            and prompt_path.is_file()
            and digest(prompt_path) == expected_prompt_sha,
            f"reworked case {case}'s prompt.md is missing or off its bound "
            "hash; run --step install-references",
        )
    copy_dir = stage / BUILD_COPY
    for name, pin in expected["sha256"].items():
        copied = copy_dir / name
        require(
            copied.is_file() and digest(copied) == pin,
            f"staged {BUILD_COPY}/{name} is missing or off its pin; run "
            "--step install-references",
        )
    return installed


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs-root", type=Path)
    parser.add_argument("--stage-dir", type=Path)
    parser.add_argument(
        "--base-predictions", type=Path, default=SNAPSHOT / "predictions.csv.gz"
    )
    parser.add_argument("--base-payload", type=Path, default=SNAPSHOT / "data.json.gz")
    parser.add_argument("--audit-seed", type=Path)
    parser.add_argument("--grounding", type=Path)
    parser.add_argument("--packet", type=Path, help="the outside reader's folder")
    parser.add_argument(
        "--rehearsal",
        action="store_true",
        help=f"prepare a stage on {FACTS_PATH}'s stand-in facts; the stage says so "
        "and can never be frozen",
    )
    parser.add_argument(
        "--early", action="store_true", help="fold and export without paid judging"
    )
    parser.add_argument(
        "--partial",
        action="store_true",
        help="a scratch-only look at part of the households; requires --early",
    )
    parser.add_argument(
        "--step",
        choices=(
            "run-gates",
            "pin-inputs",
            "review-files",
            "bind-seed",
            "prepare",
            "install-references",
            "judge",
            "provenance",
            "adjudicate",
            "triage",
            "export",
        ),
        default="prepare",
        help=f"run-gates writes the run folders' gate record to {RUN_GATES_PATH} "
        "(no stage); pin-inputs writes the finished runs' file hashes to "
        f"{INPUT_PINS_PATH} (no stage); review-files puts each file that the outside "
        "reader has to approve into --packet (no stage); "
        "bind-seed, before prepare, checks the audit seed (and --grounding) and writes "
        "nothing",
    )
    args = parser.parse_args(argv)
    if args.partial and not args.early:
        parser.error("--partial requires --early")
    if args.early and args.step != "prepare":
        parser.error("--early only applies to prepare")
    if args.rehearsal and args.step != "prepare":
        parser.error("--rehearsal only applies to prepare; the stage remembers it")
    if args.step == "prepare" and args.rehearsal is not FACTS.rehearsal:
        parser.error(
            f"{FACTS_PATH} holds a rehearsal's stand-ins; prepare needs --rehearsal"
            if FACTS.rehearsal
            else f"{FACTS_PATH} holds the release's own facts; drop --rehearsal"
        )
    if args.step in ("prepare", "pin-inputs", "run-gates") and not args.runs_root:
        parser.error(f"{args.step} requires --runs-root")
    if args.step in ("bind-seed", "adjudicate") and args.audit_seed is None:
        parser.error(f"{args.step} requires --audit-seed")
    if (args.step == "review-files") is not (args.packet is not None):
        parser.error("review-files, and no other step, takes --packet")
    if args.step not in ("pin-inputs", "run-gates", "bind-seed", "review-files"):
        if args.stage_dir is None:
            parser.error(f"{args.step} requires --stage-dir")
        args.stage_dir = args.stage_dir.resolve()
    return args


def export_stage(args, bundle: Path) -> None:
    """Validate CLI triage and export together before promoting their outputs."""
    import tempfile

    stage = args.stage_dir
    with tempfile.TemporaryDirectory(
        prefix="export-stage-claude56-", dir=stage.parent
    ) as scratch:
        working = Path(scratch) / stage.name
        shutil.copytree(stage, working, copy_function=clone_or_copy)
        candidate_args = argparse.Namespace(**{**vars(args), "stage_dir": working})
        candidate_bundle = working / bundle.relative_to(stage)
        triage(candidate_args, candidate_bundle)
        export(candidate_args, candidate_bundle, resolve_live_base(candidate_args))
        generated = [
            working / "reference-flags.csv",
            working / "unresolved-rows.csv",
            working / f"data-board{BOARD_MODELS}.json",
            candidate_bundle / "data.json",
            candidate_bundle / "us/data.json",
            candidate_bundle / "annotations/us_audit_row_annotations.csv",
            candidate_bundle / "annotations/us_case_notes.csv",
            *sorted((candidate_bundle / "us/analysis").rglob("*")),
        ]
        # Triage also rewrites stage files the receipt binds, such as the
        # adjudication record when it applies the listed reasoning amendments.
        # Promote every bound file whose accepted bytes differ from the stage's,
        # so the stage holds exactly the bytes the receipt names.
        accepted = working / "release-ready.json"
        bound = json.loads(accepted.read_text())["files"] if accepted.is_file() else {}
        generated += [
            working / name
            for name in sorted(bound)
            if working / name not in generated
            and (
                not (stage / name).is_file()
                or digest(stage / name) != digest(working / name)
            )
        ]
        # The receipt describes the accepted annotation and payload bytes.
        # Keep it last when promoting the complete validated output set.
        generated.append(accepted)
        for source in generated:
            if source.is_file():
                destination = stage / source.relative_to(working)
                destination.parent.mkdir(parents=True, exist_ok=True)
                os.replace(source, destination)


def prepare(args) -> None:
    """Check every source, then fold the additions into a fresh stage and seed its
    audit with the base release's verdicts."""
    stage = args.stage_dir
    bundle = stage / "publish" / RUN_NAME
    receipt_path = stage / "stage.json"
    if not args.partial:
        verify_upgrade()
    runs = discover_new_models(args.runs_root)
    # The eleven run-folder gates pass again on these folders, and their record is
    # the one committed at HEAD.
    verify_run_gates(args.runs_root)
    if not args.early:
        # Folding takes minutes; a wrong seed or grounding is found first.
        require(
            args.audit_seed is not None and args.grounding is not None,
            "prepare needs --audit-seed and --grounding (read-only sources)",
        )
        check_seed(args)
    print(f"All copied run states qualify; resolving {BASE_RELEASE}", flush=True)
    base, reference, live = resolve_base(args)
    print("Base verified; folding copied additions", flush=True)
    stage.mkdir(parents=True, exist_ok=True)
    require(
        not receipt_path.exists(),
        "stage already prepared; use a fresh stage-dir or resume judge/triage/export",
    )
    bundle = prepare_inputs(args, runs, base, reference)
    verify_staged_explanations(bundle, upgraded=False)
    flags = {
        "partial": args.partial,
        "early": args.early,
        "rehearsal": FACTS.rehearsal,
    }
    seed = None
    if args.early:
        if not args.partial:
            write_json(receipt_path, {**flags, "files": {}})
        export(args, bundle, live)
    else:
        seed = prepare_cases(args, bundle)
    inputs = [p for p in (stage / "inputs").rglob("*") if p.is_file()]
    inputs += [bundle / "us" / name for name in (*REFERENCE_FILES, "predictions.csv")]
    receipt = {
        **flags,
        "base_tag": BASE_TAG,
        "base_commit": BASE_COMMIT,
        "files": {str(p.relative_to(stage)): digest(p) for p in inputs},
    }
    if seed is not None:
        receipt["seed"] = seed
        receipt[UNGROUNDED] = ungrounded_cases(args.grounding)
    write_json(receipt_path, receipt)


def main(argv=None) -> None:
    args = parse_args(argv)
    if FACTS.rehearsal:
        print(f"REHEARSAL: {FACTS_PATH} holds stand-ins", flush=True)
    if args.step == "run-gates":
        write_run_gates(args)
        return
    if args.step == "pin-inputs":
        pin_inputs(args)
        return
    if args.step == "review-files":
        write_review_files(args.packet)
        return
    if args.step == "bind-seed":
        check_seed(args)
        return
    sources = [SNAPSHOT, ANNOTATIONS, args.base_predictions, args.base_payload]
    sources += [
        p for p in (args.runs_root, args.audit_seed, args.grounding) if p is not None
    ]
    validate_stage_path(args.stage_dir, sources)
    if args.step == "prepare":
        prepare(args)
        return
    stage = args.stage_dir
    bundle = stage / "publish" / RUN_NAME
    receipt_path = stage / "stage.json"
    require(
        receipt_path.is_file(),
        f"{args.step} needs a prepared stage; run --step prepare",
    )
    receipt = json.loads(receipt_path.read_text())
    require_release_stage(receipt)
    if args.step == "export":
        require_combined_predictions(bundle, require_file=False)
    if args.step == "install-references":
        _verify_install_inputs(stage)
    else:
        for name, expected in receipt["files"].items():
            require(
                (stage / name).is_file() and digest(stage / name) == expected,
                f"staged input missing or changed: {name}; prepare a new stage",
            )
        # stage.json names every input prepare staged, and the prepare-time hashes
        # in it and in model-provenance.json hold.
        verify_prepared_inputs(stage)
    if args.step != "export":
        (stage / "release-ready.json").unlink(missing_ok=True)
    if args.step == "install-references":
        install_references(args)
        return
    stage_upgrade(stage)
    # At every later step the scoring source and the bundle keep their pins: this
    # release's references and explanations.
    verify_reference_pins(stage / "scoring", "staged scoring")
    verify_reference_pins(bundle / "us", "staged reference")
    verify_staged_explanations(bundle)
    if args.step == "adjudicate":
        adjudicate(args)
    elif args.step == "provenance":
        write_judge_provenance(args)
    elif args.step == "judge":
        judge(args, bundle)
    elif args.step == "triage":
        triage(args, bundle)
    else:
        export_stage(args, bundle)


if __name__ == "__main__":
    main()
