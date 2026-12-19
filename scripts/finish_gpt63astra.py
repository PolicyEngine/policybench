"""Stage the corrected 59-model Astra board on December 6's pinned inputs.

The hub pins a fresh build and reviewed exclusions before continuation from v2.
See docs/gpt63astra/design.md for the d4067, d4254 and d4418 decisions.
"""

from __future__ import annotations

import argparse
import ctypes
import gzip
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

os.environ["OPENBLAS_NUM_THREADS"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from policybench import developer_resolutions as resolutions  # noqa: E402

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
    return str(shutil.copyfile(src_path, dst_path))


RUN_NAME = resolutions.RUN_NAME
SNAPSHOT = ROOT / "paper/snapshot/20260501/runs" / RUN_NAME
ANNOTATIONS = ROOT / "annotations" / RUN_NAME
BASE_TAG = "dashboard-data-20261206"
# The spec holds the single release tag. Freeze and dating import it here.
SPEC_PATH = Path("docs/gpt63astra/spec.json")
RELEASE_TAG = json.loads((ROOT / SPEC_PATH).read_text())["release_tag"]
# PR #329's wrapped US payload at BASE_COMMIT.
BASE_BYTES = 156_632_682
BASE_SHA256 = "b23b720c33b684a8c09060568396c9f022ae3a460a87ff30ca987bd9aa6d801b"
BASE_MODELS = 58
BASE_OUTPUTS = 1984
BASE_EXCLUSIONS = 50
BASE_SCORED = BASE_OUTPUTS - BASE_EXCLUSIONS
REFERENCE_AUDIT = Path("reference_audit/2026-12-18-engine-upgrade")
DECISIONS = REFERENCE_AUDIT / "decisions.json"
GRID_EVIDENCE = REFERENCE_AUDIT / "no_verdict_evidence.json"
GRID_EVIDENCE_SHA256 = (
    "d11622e346178c922d2ca6ef41be5444bf85756e1a047695ee5163c4955ccbbb"
)
NEW_EXCLUSIONS = len(json.loads((ROOT / DECISIONS).read_text())["ruled_exclusions"])
RELEASE_EXCLUSIONS = BASE_EXCLUSIONS + NEW_EXCLUSIONS
RELEASE_SCORED = BASE_OUTPUTS - RELEASE_EXCLUSIONS
MODELS = {
    "gpt63astra": "gpt-6.3-astra",
}
RUN_PATH = "gpt63-runs/astra/run"
BOARD_MODELS = BASE_MODELS + len(MODELS)
REFERENCE_FILES = (
    "reference_outputs.csv",
    "reference_outputs.csv.meta.json",
    "reference_exclusions.json",
    "scenarios.csv",
    "scenarios.csv.meta.json",
)
ANNOTATION_FILES = (
    "us_audit_row_annotations.csv",
    "us_case_notes.csv",
    "us_case_reference_explanations.csv",
    "us_adjudications.json",
)
JUDGE_MODEL = "claude-opus-5-5"
# Historical runner identity for retained Astra verdicts. Its work is complete.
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
JUDGE_PROVENANCE_PATH = "docs/gpt63astra/judge_provenance.json"
JUDGE_PROVENANCE = ROOT / JUDGE_PROVENANCE_PATH
DEVELOPER_RESOLUTIONS_PATH = "docs/gpt63astra/developer_resolutions.json"
DEVELOPER_RESOLUTIONS = ROOT / DEVELOPER_RESOLUTIONS_PATH
RESOLVED_CASES = resolutions.CASES
# The eleven run-folder gates' record (scripts/run_gates_gpt63astra.py), which
# --step run-gates writes from each run folder and the spec. prepare runs the
# gates again and requires this record as committed at HEAD; export requires
# it to pass on the run files INPUT_PINS pins.
RUN_GATES_PATH = "docs/gpt63astra/run_gates.json"
RUN_GATES = ROOT / RUN_GATES_PATH
# The frozen household manifest every run asked (each run's workload).
MANIFEST_PATH = Path("paper/snapshot/20260501/us_scenarios.csv")
# Repository data read by the freeze outside the staged bundle. Scoring's two
# immutable data files are checked against BASE_COMMIT by the consuming gate.
REPOSITORY_INPUT_FILES = (
    DECISIONS,
    GRID_EVIDENCE,
    REFERENCE_AUDIT / "additions.json",
    REFERENCE_AUDIT / "public_text.json",
    REFERENCE_AUDIT / "rulings.json",
    REFERENCE_AUDIT / "scripts/board_exclusions.py",
    REFERENCE_AUDIT / "draft_actions.json",
    Path(DEVELOPER_RESOLUTIONS_PATH),
    SPEC_PATH,
    Path("pyproject.toml"),
    Path("uv.lock"),
    REFERENCE_AUDIT / "verification/sweep_timing.json",
    Path("paper/snapshot/20260501/manifest.json"),
    Path("app/src/data.versions.json"),
)
BASE_REPOSITORY_INPUT_FILES = (
    Path("policybench/benchmark_specs.json"),
    Path("policybench/population_weights.json"),
)


def repository_input_hashes(root: Path | None = None) -> dict[str, str | None]:
    """Bind every mutable repository data input, including paper inventory.

    The optional rendered paper can be absent when the shared freezer falls
    back to the existing manifest. Bind absence too, so an added PDF or web
    file cannot change that choice after export.
    """
    root = ROOT if root is None else root
    for path in REPOSITORY_INPUT_FILES:
        require((root / path).is_file(), f"Repository input is missing: {path}")
    files = {str(path): digest(root / path) for path in REPOSITORY_INPUT_FILES}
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
# The event types an isolated judge's transcript may carry, the types the
# stage's 60 isolated transcripts carry: EVENT_TYPES in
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
# PR #329 installed the 2026-12-06 reference build on policyengine-us 2.173.0.
BASE_COMMIT = "4246d1217d4a58cdf409789c03567c9a30a80fdd"
BASE_REFERENCE_SHA256 = {
    "reference_outputs.csv": (
        "8da32dae825e9feca9e41ffd8f142532ffb817be7f6e2dcef798b9ea32fbdbc4"
    ),
    "reference_outputs.csv.meta.json": (
        "1f512a1055c0c3202d7d7b7959b604ca3556356816a955c2c7857923ec0937e9"
    ),
    "reference_exclusions.json": (
        "f697f535739c6287f0c376d6470495528acb18a7214921fd32767b021a418fda"
    ),
    "scenarios.csv": (
        "71b16212f0c0b3e5d13d8694ce57e362c23248665806c4d6dea7b23ef472858a"
    ),
    "scenarios.csv.meta.json": (
        "03a66e90b86e9bd0cc77f27520784bd581777762f749675dc716e24c1b8eaebb"
    ),
}
# The grounding the 20260929 stage (adds0928-v3) rendered into its prompts, and
# every stage after it through release 20261206's:
# results/local/unified_audit/grounding.csv in the main clone. Every seed
# prompt re-renders byte-identically from it and the committed snapshot, so a
# different grounding would silently invalidate carried-over verdicts.
GROUNDING_SHA256 = "b1e4a9bc74d762f410524a147efcda7d705c3afcfa3dc27f720fa60c54a7b55c"
# Overlay the December 6 judge provenance on that release's seed by case ID.
# Its 175 verdicts replace 174 cases and add one, giving 682 judgments.
SEED_DIGEST = ROOT / "docs/gpt63astra/seed_digest.csv"
SEED_DIGEST_SHA256 = "2023cc56097f2a64af76950807ef82c93e7fd19528d328e0c727fca3c08dfd6d"
# Each new model's supervised run as it finished, pinned outside the stage: the
# sha256 of the run directory's predictions.csv and run_state.json, which
# --step pin-inputs writes here. Export and the freeze read the file as
# committed at HEAD, and the stage's inputs/<slug>/ copies must be those bytes.
INPUT_PINS_PATH = "docs/gpt63astra/input_pins.json"
INPUT_PINS = ROOT / INPUT_PINS_PATH
PINNED_INPUTS = ("predictions.csv", "run_state.json")
# Incumbent usage the exporter cannot recompute from committed predictions:
# Fable 5's board rows were rebuilt from release 20260701 without their cost,
# token and latency fields (its original per-call rows are that release's
# claude-fable-5-predictions.csv.gz), so export_full_run reports none of its
# usage.
# The released values are carried over; the drift gate then checks every field.
CARRIED_USAGE = {
    "claude-fable-5": ("costUsd", "costPerHousehold", "totalTokens", "latencySeconds")
}
KEY = ["scenario_id", "variable"]
# The tree whose committed annotations render every seed prompt: release
# 20261206's own (PR #329's merge). Every judged case re-renders from it on
# the template version its sidecar records (tests/test_judge_template.py's
# committed-prompt invariant), so this is BASE_COMMIT.
SEED_RELEASE_COMMIT = BASE_COMMIT
REFERENCE_EXPLANATIONS = (
    Path("annotations") / RUN_NAME / "us_case_reference_explanations.csv"
)
# The cases whose reference explanation changed between the seed's rendering
# and the base. Both are release 20261206, so none: reworded_since_seed()
# derives the set from git and must find it empty.
REWORDED_SINCE_SEED: frozenset[str] = frozenset()
# The engine release 20261206's references were computed on (BASE_ENGINE) and
# the engine this release upgrades US scored references to (RELEASE_ENGINE,
# reference_audit/2026-12-18-engine-upgrade/). The upgraded sidecar's last
# revision names RELEASE_ENGINE, and pyproject.toml and uv.lock pin it
# (verify_engine_pins).
BASE_ENGINE = "policyengine-us 2.173.0"
ENGINE_PREFIX = "policyengine-us "
DRAFT = ROOT / REFERENCE_AUDIT / "draft_actions.json"
RELEASE_ENGINE = (
    json.loads(DRAFT.read_text())["engine"]
    if DRAFT.is_file()
    else ENGINE_PREFIX + "UNSET"
)
# Offline until the hub verifies and pins the reviewed build. A missing
# artifact must never silently inherit a December 17 digest.
UNSET = "UNSET: the lead fills this at finalization"
PIN_PATH = REFERENCE_AUDIT / "release_pins.json"
_PINS = json.loads((ROOT / PIN_PATH).read_text()) if (ROOT / PIN_PATH).is_file() else {}
REFERENCE_BUILDER_SHA256 = _PINS.get("REFERENCE_BUILDER_SHA256", UNSET)
COMPUTED_SHA256 = _PINS.get("COMPUTED_SHA256", UNSET)
REFERENCE_OUTPUTS_SHA256 = _PINS.get("REFERENCE_OUTPUTS_SHA256", UNSET)
REFERENCE_META_SHA256 = _PINS.get("REFERENCE_META_SHA256", UNSET)
REFERENCE_EXCLUSIONS_SHA256 = _PINS.get("REFERENCE_EXCLUSIONS_SHA256", UNSET)
REFERENCE_TRACES_SHA256 = _PINS.get("REFERENCE_TRACES_SHA256", UNSET)
UPGRADE_ACTIONS_SHA256 = _PINS.get("UPGRADE_ACTIONS_SHA256", UNSET)
BUILD_RECEIPT_SHA256 = _PINS.get("BUILD_RECEIPT_SHA256", UNSET)
PUBLICATION_CHECK_SHA256 = _PINS.get("PUBLICATION_CHECK_SHA256", UNSET)
UPGRADE_NARRATIVES_SCRIPT_SHA256 = _PINS.get("UPGRADE_NARRATIVES_SCRIPT_SHA256", UNSET)
UPGRADE_HAND_NARRATIVES_SHA256 = _PINS.get("UPGRADE_HAND_NARRATIVES_SHA256", UNSET)
UPGRADED_EXPLANATIONS_SHA256 = _PINS.get("UPGRADED_EXPLANATIONS_SHA256", UNSET)
DECISIONS_SHA256 = _PINS.get("DECISIONS_SHA256", UNSET)
IMPORTER_SHA256 = _PINS.get("IMPORTER_SHA256", UNSET)
ADDITIONS_SHA256 = _PINS.get("ADDITIONS_SHA256", UNSET)

LA_SNAP = ("scenario_077", "snap")
NJ_CREDIT = ("scenario_095", "state_refundable_credits")
UPGRADED_OUTPUTS = {
    ("scenario_064", "state_income_tax_before_refundable_credits"): 4499.41259765625,
    ("scenario_091", "state_income_tax_before_refundable_credits"): 790.9827270507812,
    NJ_CREDIT: 265.6000061035156,
    LA_SNAP: 288.0,
}
UPGRADED_CASES = frozenset(f"us__{s}__{v}" for s, v in UPGRADED_OUTPUTS)
UPGRADED_VARIABLES = frozenset(variable for _, variable in UPGRADED_OUTPUTS)
# December 6 predictions of zero on NJ_CREDIT. Only these exact hits are lost.
NJ_ZERO_MODELS = frozenset(
    {
        "claude-fable-5",
        "claude-fable-5.1",
        "claude-haiku-4.5",
        "claude-haiku-5.5",
        "claude-opus-4.7",
        "claude-opus-4.8",
        "claude-opus-5",
        "claude-opus-5.5",
        "claude-sonnet-4.6",
        "claude-sonnet-5",
        "claude-sonnet-5.5",
        "deepseek-v4-flash-0731",
        "deepseek-v4-pro-0813",
        "deepseek-v4.1-flash",
        "ergo-1.0",
        "gemini-3-flash-preview",
        "gemini-3.1-flash-lite-preview",
        "gemini-3.1-pro-preview",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.6-flash",
        "gemini-3.7-flash",
        "gemini-3.8-flash",
        "gemini-4-argon",
        "gemini-4-carbon",
        "glm-5.2",
        "glm-5.3",
        "gpt-5.4-mini",
        "gpt-5.4-nano",
        "gpt-5.5",
        "gpt-5.6-luna",
        "gpt-5.6-sol",
        "gpt-5.6-terra",
        "gpt-6-luna",
        "gpt-6-sol",
        "gpt-6.1-terra",
        "grok-4.3",
        "grok-4.5",
        "grok-4.6",
        "grok-4.7",
        "grok-build-0.1",
        "inkling",
        "kimi-k3",
        "minimax-m3",
        "muse-spark-1.3",
        "muse-wonder",
        "ox-alpha",
        "qwen-3.7-max",
        "qwen3.8-max",
    }
)
UPGRADED_REFERENCE_FILES = (
    "reference_outputs.csv",
    "reference_outputs.csv.meta.json",
    "reference_exclusions.json",
)
EXCLUSIONS_RECHECKED = 18
RELEASE_REFERENCE_SHA256 = {
    **BASE_REFERENCE_SHA256,
    "reference_outputs.csv": REFERENCE_OUTPUTS_SHA256,
    "reference_outputs.csv.meta.json": REFERENCE_META_SHA256,
    "reference_exclusions.json": REFERENCE_EXCLUSIONS_SHA256,
}


def release_pins() -> dict[str, str]:
    """Final audit inputs the lead must supply before a release stage."""
    return {
        "REFERENCE_BUILDER_SHA256": REFERENCE_BUILDER_SHA256,
        "COMPUTED_SHA256": COMPUTED_SHA256,
        "REFERENCE_OUTPUTS_SHA256": REFERENCE_OUTPUTS_SHA256,
        "REFERENCE_META_SHA256": REFERENCE_META_SHA256,
        "REFERENCE_EXCLUSIONS_SHA256": REFERENCE_EXCLUSIONS_SHA256,
        "REFERENCE_TRACES_SHA256": REFERENCE_TRACES_SHA256,
        "UPGRADE_ACTIONS_SHA256": UPGRADE_ACTIONS_SHA256,
        "BUILD_RECEIPT_SHA256": BUILD_RECEIPT_SHA256,
        "PUBLICATION_CHECK_SHA256": PUBLICATION_CHECK_SHA256,
        "UPGRADE_NARRATIVES_SCRIPT_SHA256": UPGRADE_NARRATIVES_SCRIPT_SHA256,
        "UPGRADE_HAND_NARRATIVES_SHA256": UPGRADE_HAND_NARRATIVES_SHA256,
        "UPGRADED_EXPLANATIONS_SHA256": UPGRADED_EXPLANATIONS_SHA256,
        "DECISIONS_SHA256": DECISIONS_SHA256,
        "IMPORTER_SHA256": IMPORTER_SHA256,
        "ADDITIONS_SHA256": ADDITIONS_SHA256,
    }


def require_release_pins() -> None:
    missing = [
        key
        for key, pin in release_pins().items()
        if not isinstance(pin, str) or not re.fullmatch("[0-9a-f]{64}", pin)
    ]
    require(not missing, f"{UNSET}: {', '.join(missing)}")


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


def write_json(path: Path, value: object) -> None:
    """Write a deterministic, finite JSON artifact."""
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")


def verify_base_reference_pins(directory: Path, label: str) -> None:
    """Every reference file in ``directory`` must equal its 20261206 pin."""
    for name, pin in BASE_REFERENCE_SHA256.items():
        path = directory / name
        require(
            path.is_file() and digest(path) == pin,
            f"{label} {name} does not match its 20261206 base pin",
        )


def verify_reference_pins(directory: Path, label: str) -> None:
    """Every reference file in ``directory`` must equal its 2026-12-18 pin.

    This release upgrades US scored references to RELEASE_ENGINE
    (reference_audit/2026-12-18-engine-upgrade/) and adds the ruled exclusions.
    The scenarios and their sidecar keep release 20261206's bytes. Every
    post-install step holds every staged reference file to
    RELEASE_REFERENCE_SHA256."""
    for name, pin in RELEASE_REFERENCE_SHA256.items():
        path = directory / name
        require(
            path.is_file() and digest(path) == pin,
            f"{label} {name} does not match its pin; install the committed "
            f"{RELEASE_ENGINE} reference build",
        )


def verify_staged_explanations(bundle: Path, *, upgraded: bool = True) -> None:
    """The bundle's reference explanations are the release's exact bytes.

    Before --step install-references (upgraded=False), they keep release
    20261206's bytes. After install-references (upgraded=True), they match
    UPGRADED_EXPLANATIONS_SHA256, produced deterministically from release
    20261206's explanations and the 2026-12-18 engine upgrade's hand-corrected
    narratives for the four moved outputs.
    """
    path = bundle / "annotations" / REFERENCE_EXPLANATIONS.name
    if upgraded:
        require(
            path.is_file() and digest(path) == UPGRADED_EXPLANATIONS_SHA256,
            f"staged {REFERENCE_EXPLANATIONS.name} does not match the "
            f"{RELEASE_ENGINE} upgrade pin; run --step install-references",
        )
        return
    require(
        path.is_file()
        and path.read_bytes() == base_commit_blob(REFERENCE_EXPLANATIONS),
        f"staged {REFERENCE_EXPLANATIONS.name} is not release 20261206's; "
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
    """Astra ran under astra/, while the stage keys inputs by gpt63astra."""
    spec = load_spec() if spec is None else spec
    runs = spec.get("runs")
    require(
        isinstance(runs, dict) and set(runs) == set(MODELS),
        f"{SPEC_PATH} must hold one run block for each of {sorted(MODELS)}",
    )
    paths = {}
    for slug in MODELS:
        named = runs[slug].get("run")
        require(named == RUN_PATH, f"{SPEC_PATH} names {named!r}, expected {RUN_PATH}")
        paths[slug] = Path(named)
    return paths


def discover_new_models(runs_root: Path) -> list[NewRun]:
    """Require every named run to be completed and unstopped, as before.

    The run is relative to --runs-root (results/local)."""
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
            "finished, written by scripts/finish_gpt63astra.py --step pin-inputs "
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
    """The eleven run-folder gates on every run (run_gates_gpt63astra), on the
    run folders run_paths allows (gpt63-runs/astra/run; review r1, r1-finish-6),
    with the spec's caps held to Max's rulings (RULING_CAPS; r1-gates-8)."""
    from run_gates_gpt63astra import RULING_CAPS, run_gates

    spec = load_spec()
    run_paths(spec)
    return run_gates(
        spec, dict(MODELS), runs_root, ROOT / MANIFEST_PATH, rulings=RULING_CAPS
    )


def write_run_gates(args) -> None:
    """--step run-gates: write RUN_GATES from the run folders and the spec,
    print each cap's bound, and stop if any gate fails. The lead commits the
    record; prepare and export read it as committed at HEAD."""
    result = run_gates_result(args.runs_root)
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
    write_json(RUN_GATES, result["record"])
    print(f"All eleven gates passed on {sorted(MODELS)}; commit {RUN_GATES_PATH}")


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def committed_run_gates() -> dict:
    """RUN_GATES as committed at HEAD, passing, on the spec committed at HEAD.

    The working-tree record and spec must be HEAD's, every gate of every run
    and every cap must pass (record_passes), each run's spec block must be
    the one the record names, and the record's caps must be the spec's: the
    same rulings, each with the spec's cap, runs, spend outside the runs and
    verified bound (review r1, r1-gates-7, r1-finish-3), which must be Max's
    rulings (RULING_CAPS). The lead may commit the spec again after prepare;
    a caps edit then stops export and the freeze here."""
    from run_gates_gpt63astra import (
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
            isinstance(caps[ruling], dict)
            # A null verified bound still has to be explicit in both files.
            and key in caps[ruling]
            and key in record["caps"][ruling]
            and record["caps"][ruling][key] == value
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
    require(not problems, f"{SPEC_PATH}'s caps are not Max's rulings: {problems}")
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
    which could be edited together with the stage it pins."""
    result = subprocess.run(
        [
            "git",
            "-c",
            "gc.auto=0",
            "--no-optional-locks",
            "-C",
            str(ROOT),
            "show",
            f"HEAD:{path}",
        ],
        capture_output=True,
    )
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
    run files, the bundle's predictions and references); model-provenance.json
    records each new model's predictions sha256 and treatment fingerprint.
    """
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
    import pandas as pd

    from policybench.full_run_export import PREDICTION_KEY_DTYPES

    require_combined_predictions(country_dir.parent)
    predictions = pd.read_csv(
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
    floats. In the GPT-6.1 Terra release it compared all 29 columns of that
    run. A bundle column the run lacks must be empty on the new model's rows.
    """
    import pandas as pd

    text = {"dtype": str, "keep_default_na": False}
    us = stage / "publish" / RUN_NAME / "us" / "predictions.csv"
    header = list(pd.read_csv(us, nrows=0, **text).columns)
    if "model" not in header:
        return [f"{us.name} has no model column"]
    parts: dict[str, list] = {}
    for chunk in pd.read_csv(us, chunksize=100_000, **text):
        for model in MODELS.values():
            rows = chunk[chunk["model"] == model]
            if len(rows):
                parts.setdefault(model, []).append(rows)
    found = []
    for slug, model in MODELS.items():
        source = pd.read_csv(stage / "inputs" / slug / "predictions.csv", **text)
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
    import pandas as pd

    for slug, model in MODELS.items():
        frame = pd.read_csv(stage / "inputs" / slug / "predictions.csv")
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
    import pandas as pd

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
    import pandas as pd

    for name in ("estimated_cost_usd", "total_tokens"):
        require(name in frame, f"missing {name}: {model}")
        present = frame[name].notna()
        numbers = pd.to_numeric(frame[name], errors="coerce")
        require(
            (np.isfinite(numbers[present]) & (numbers[present] >= 0)).all(),
            f"invalid {name}: {model}",
        )
    # Missing cost remains missing. full_run_export applies a price override
    # only to rows that recorded both token counts; it cannot infer one from
    # another row. The pinned source text survives the fold unchanged.


def verify_no_cache_replays(stage: Path) -> None:
    """No new model's staged row was answered from a response cache.

    Gate 3 forbids replays in the run folder. Enforce the same rule again
    on the staged predictions before export.
    """
    import pandas as pd

    for slug, model in MODELS.items():
        frame = pd.read_csv(stage / "inputs" / slug / "predictions.csv")
        require("cache_hit_calls" in frame, f"missing call provenance: {model}")
        hits = pd.to_numeric(frame["cache_hit_calls"], errors="coerce")
        replayed = int((hits != 0).sum())
        require(
            replayed == 0,
            f"{model}'s staged run counts cache replays on {replayed} rows; a "
            "board run replays nothing",
        )


def verify_engine_pins(engine: str, root: Path | None = None) -> None:
    """Hold both dependency declarations and the lock's package to the build.

    The lead updates the pin and resolves the lock separately. This check
    performs no package installation and leaves the test interpreter alone.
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
    """A stage.json that may become a release: prepare records both rehearsal
    flags, ``early`` (a fold and export without paid judging) and ``partial``
    (a scratch cohort rehearsal), and each must be the boolean False. A flag
    that is True, missing or anything else stops the step."""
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


def validate_stage_path(stage: Path, sources: list[Path]) -> None:
    """Allow only scratch outputs, disjoint from every read-only source."""
    stage = stage.resolve()
    scratch = (ROOT / "results/local").resolve()
    require(scratch in stage.parents, f"stage-dir must be below {scratch}")
    for source in [
        scratch / "gpt63-runs",
        scratch / "ergo-runs",
        scratch / "gpt63astra-stage/v1",
        scratch / "gpt63astra-stage/v2",
        *sources,
    ]:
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
    """The committed dashboard pointer (release 20261206 until the freeze)."""
    return json.loads((ROOT / "app/src/data.artifact.json").read_text())


def resolve_base(args):
    """Pin the live payload and its committed predictions/reference bundle."""
    import pandas as pd

    # Pandas 3 infers Arrow strings and expands repeated full raw responses
    # into large buffers. Object strings retain the CSV parser's deduplication,
    # as in the Pandas 2 environment used for the previous release.
    if hasattr(pd.options, "future") and hasattr(pd.options.future, "infer_string"):
        pd.options.future.infer_string = False

    verify_base_reference_pins(SNAPSHOT, "committed reference")
    pointer = live_pointer()
    require(
        pointer["tag"] == BASE_TAG and pointer["sha256"] == BASE_SHA256,
        "base pointer changed; review the base before staging",
    )
    opener = gzip.open if args.base_payload.suffix == ".gz" else open
    with opener(args.base_payload, "rb") as stream:
        raw = stream.read()
    live = json.loads(raw)
    if "countries" not in live:
        # The compact snapshot freezes the country payload without its wrapper.
        live = {"countries": {"us": live}}
        raw = json.dumps(live).encode()
    require(
        len(raw) == BASE_BYTES and hashlib.sha256(raw).hexdigest() == BASE_SHA256,
        "base payload SHA256 mismatch",
    )
    require(
        len(live["countries"]["us"]["modelStats"]) == BASE_MODELS,
        f"base must have {BASE_MODELS} models",
    )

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
            "base predictions differ from committed 20261206 snapshot",
        )
    print("Reading pinned base predictions", flush=True)
    # Rehearsals do not need repeated raw provider transcripts for incumbents.
    # Their full original CSV remains hash-pinned and untouched in the snapshot.
    usecols = (lambda column: column != "raw_response") if args.partial else None
    base = pd.read_csv(args.base_predictions, low_memory=True, usecols=usecols)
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


def base_commit_blob(path: Path) -> bytes:
    """A file as committed at BASE_COMMIT, whose tree holds release 20261206.

    The checkout must hold that commit: a shallow clone (CI's default) does
    not, so the CI test job checks out full history.
    """
    result = subprocess.run(
        [
            "git",
            "-c",
            "gc.auto=0",
            "--no-optional-locks",
            "-C",
            str(ROOT),
            "show",
            f"{BASE_COMMIT}:{path.as_posix()}",
        ],
        capture_output=True,
    )
    require(
        result.returncode == 0,
        f"cannot read {path} at base commit {BASE_COMMIT[:12]}; fetch full "
        f"history (git fetch --unshallow): {result.stderr.decode().strip()}",
    )
    return result.stdout


def verify_base_predictions(snapshot: Path) -> None:
    """The snapshot's predictions are release 20261206's.

    The pin is that release's own: the snapshot manifest as committed at
    BASE_COMMIT. The working tree's manifest could be edited together with
    the predictions it pins.
    """
    manifest = json.loads(
        base_commit_blob(Path("paper/snapshot/20260501/manifest.json"))
    )
    pin = manifest["source_run_artifacts"][RUN_NAME]["files"]["predictions.csv.gz"]
    require(
        digest(snapshot / "predictions.csv.gz") == pin,
        "committed base predictions fail release 20261206's manifest hash",
    )


def base_payload_from_commit() -> dict:
    """Release 20261206's payload, read from BASE_COMMIT and checked."""
    blob = base_commit_blob((SNAPSHOT / "data.json.gz").relative_to(ROOT))
    live = {"countries": {"us": json.loads(gzip.decompress(blob))}}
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


def base_adjudication_record() -> dict:
    """Release 20261206's adjudication record file, read from BASE_COMMIT.

    The working-tree copy is not a baseline: the freeze overwrites it, and a
    freeze that stops partway would leave the staged record in its place.
    """
    path = Path("annotations") / RUN_NAME / ADJUDICATIONS
    return json.loads(base_commit_blob(path))


def base_adjudications() -> list[dict]:
    """Release 20261206's adjudication entries, read from BASE_COMMIT."""
    from policybench.adjudications import parse_adjudications

    path = Path("annotations") / RUN_NAME / ADJUDICATIONS
    return parse_adjudications(base_adjudication_record(), f"{BASE_COMMIT[:12]}:{path}")


# --- The spec, and triage decisions (no ruled exclusion in this release) -----

# Release 20261206's date conventions: the waves they name (through
# 2026-12-03, last), and the end of the sentence on its last
# wave, after which a new wave's sentence goes.
DATE_CONVENTIONS_BASE = (
    "adjudicated_on names the audit wave that made the decision (2026-09-05, "
    "2026-09-22, 2026-09-29, 2026-10-05, 2026-10-06, 2026-10-10, 2026-10-14, "
    "2026-11-01, 2026-11-11 or 2026-12-03)."
)
DATE_CONVENTIONS_LAST_WAVE = " or 2026-12-03)"
DATE_CONVENTIONS_ANCHOR = (
    "resolving rows the judge gave a class outside the final set, "
    "and were written on 2026-12-03 UTC."
)


# Unknown fields could hide decisions or unverified input substitutions.
SPEC_KEYS = frozenset(
    {
        "note",
        "release_tag",
        "base_tag",
        "base_sha256",
        "snapshot_date",
        "rulings",
        "runs",
        "caps",
        "ruled_exclusions",
        "ruled_decided_on",
        "ruled_adjudications_written_on",
        "restated_adjudications",
        "triage_adjudications",
        "triage_decided_on",
        "triage_adjudications_written_on",
    }
)


def load_spec() -> dict:
    """docs/gpt63astra/spec.json, refused if it holds a key outside SPEC_KEYS."""
    spec = json.loads((ROOT / SPEC_PATH).read_text())
    require(isinstance(spec, dict), f"{SPEC_PATH} is not a JSON object")
    day = utc_day(spec.get("snapshot_date"))
    require(
        day is not None
        and spec.get("release_tag") == RELEASE_TAG
        and re.fullmatch(f"dashboard-data-{day.replace('-', '')}[a-z]?", RELEASE_TAG),
        f"{SPEC_PATH} release tag and snapshot date disagree",
    )
    stray = sorted(set(spec) - SPEC_KEYS)
    require(
        not stray,
        f"{SPEC_PATH} holds keys this release does not read: {stray}",
    )
    require(
        spec.get("base_tag") == BASE_TAG
        and spec.get("base_sha256") == BASE_SHA256
        and spec.get("ruled_exclusions") == str(DECISIONS)
        and all(
            key in spec["rulings"].get(ruling, "")
            for ruling, key in (
                ("d4418", "3becd14d"),
                ("d4254", "5a3402ee"),
                ("d4067", "561cce56"),
            )
        ),
        "wrong published base, decisions path or ruling authority",
    )
    return spec


def spec_key(item: dict) -> tuple[str, str]:
    return item["scenario_id"], item["variable"]


def base_exclusion_record() -> dict:
    """Release 20261206's exclusion record, read from BASE_COMMIT and pinned."""
    blob = base_commit_blob((SNAPSHOT / "reference_exclusions.json").relative_to(ROOT))
    require(
        hashlib.sha256(blob).hexdigest()
        == BASE_REFERENCE_SHA256["reference_exclusions.json"],
        "release 20261206's exclusion record does not match its pin",
    )
    return json.loads(blob)


def ruled_exclusions(root: Path | None = None) -> list[dict]:
    """Return only the reviewed additions. Validate the catalog independently
    against the pinned build inputs before trusting its count or membership.
    """
    import csv
    import runpy

    root = ROOT if root is None else root
    audit = root / REFERENCE_AUDIT
    for name, pin in {
        "decisions.json": DECISIONS_SHA256,
        "scripts/board_exclusions.py": IMPORTER_SHA256,
        "additions.json": ADDITIONS_SHA256,
        "final_actions.json": UPGRADE_ACTIONS_SHA256,
        "reference-build/computed.csv": COMPUTED_SHA256,
    }.items():
        path = audit / name
        require(path.is_file() and digest(path) == pin, f"{name} is off its pin")
    decisions = json.loads((root / DECISIONS).read_text())
    actions = json.loads((audit / "final_actions.json").read_text())
    historical = {spec_key(r) for r in base_exclusion_record()["exclusions"]}
    with (audit / "reference-build/computed.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    computed = {spec_key(row): float(row["recomputed"]) for row in rows}
    require(
        len(rows) == len(computed) == BASE_OUTPUTS
        and all(map(math.isfinite, computed.values()))
        and actions.get("decisions_sha256") == DECISIONS_SHA256
        and actions.get("engine") == RELEASE_ENGINE,
        "incomplete draft grid or wrong decision provenance",
    )
    validate = runpy.run_path(str(audit / "scripts/board_exclusions.py"))[
        "validate_decisions"
    ]
    try:
        validate(decisions, actions, computed, historical, audit / "additions.json")
    except ValueError as err:
        raise SystemExit(f"invalid ruled exclusions: {err}") from err
    additions = decisions["ruled_exclusions"]
    keys = {spec_key(r) for r in additions}
    require(
        len(keys) == len(additions) == NEW_EXCLUSIONS
        and keys.isdisjoint(historical)
        and UPGRADED_OUTPUTS.keys() - keys == {NJ_CREDIT, LA_SNAP},
        "missing, duplicate or incorrectly scored ruled exclusions",
    )
    return additions


def expected_exclusions(base: dict, additions: list[dict]) -> list[dict]:
    prior = base["exclusions"]
    require(
        len(prior) == BASE_EXCLUSIONS
        and spec_key(prior[-1]) == ("scenario_023", "head_medicaid_eligible"),
        "unexpected base exclusions or trailing audit record",
    )
    return [*prior[:-1], *additions, prior[-1]]


def release_exclusion_record() -> dict:
    """The builder must retain every prior decision and insert only ruled keys."""
    path = ROOT / REFERENCE_BUILD_DIR / EXCLUSIONS_NAME
    require(
        path.is_file() and digest(path) == RELEASE_REFERENCE_SHA256[EXCLUSIONS_NAME],
        f"{REFERENCE_BUILD_DIR / EXCLUSIONS_NAME} does not match its pin",
    )
    record = json.loads(path.read_text())
    base = base_exclusion_record()
    expected = expected_exclusions(base, ruled_exclusions())
    require(
        set(record) == set(base)
        and record.get("rule") == base["rule"]
        and record.get("schema_version") == base["schema_version"]
        and record.get("derivation", "").startswith(base["derivation"])
        and record["derivation"] != base["derivation"]
        and record.get("exclusions") == expected
        and len(expected) == RELEASE_EXCLUSIONS,
        "the exclusion record changes the base, ruling inventory or provenance",
    )
    return record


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
    """docs/gpt63astra/spec.json's triage_adjudications: the developer's decisions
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
    items = spec.get("triage_adjudications", [])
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
    """The adjudication of a triage decision, with the case's bound Opus 5.5
    verdict as its judge fields.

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


def judged_exclusions() -> list[dict]:
    from policybench.adjudications import NO_VERDICT_KEYS

    records = ruled_exclusions()
    keys = set(map(spec_key, records))
    require(NO_VERDICT_KEYS <= keys, "missing evidence-only exclusions")
    return [entry for entry in records if spec_key(entry) not in NO_VERDICT_KEYS]


def exclusion_entry(
    record: dict, case_dir: Path, previous: dict | None, current: dict | None
) -> dict:
    """Bind a ruled reading to a real verdict and preserve both histories."""
    from date_adds0928_judge_verdicts import _judge
    from release_20261006 import bound_verdict
    from restate_gpt61sol_adjudications import JUDGE_FIELDS

    verdict, meta = bound_verdict(case_dir)
    day = utc_day(meta["judged_at_utc"][:10])
    require(
        record["reason_code"] == "reference_depends_on_unlisted_input"
        and record.get("decided_by") == "developer"
        and re.fullmatch(r"d[0-9]+", record.get("decision", ""))
        and day,
        f"{case_dir.name}: missing ruling or verdict day",
    )
    judged = {
        "judge_model": _judge(meta),
        "judge_failure_source": verdict["case_failure_source"],
        "judge_failure_subtype": verdict["case_failure_subtype"],
        "judge_reference_suspect": bool(verdict.get("reference_suspect")),
        "judged_on_utc": day,
    }
    if previous is not None:
        require(
            current is not None and not previous.get("excluded_from_scoring"),
            f"{case_dir.name}: cannot replace an excluded decision",
        )
        # restate_gpt61sol_adjudications has already bound any changed
        # judgment. verify_restatements independently verifies that history.
        old = {k: v for k, v in current.items() if k in JUDGE_FIELDS}
        require(
            (old.get("judge_rejudged_on") or old.get("judged_on_utc")) == day
            and all(
                old[k] == judged[k]
                for k in (
                    "judge_model",
                    "judge_failure_source",
                    "judge_failure_subtype",
                )
            )
            and (
                bool(old.get("judge_reference_suspect"))
                == judged["judge_reference_suspect"]
                or (
                    old.get("judge_reference_suspect")
                    and old.get("judge_reference_suspect_source")
                )
            ),
            f"{case_dir.name}: restatement does not name the current verdict",
        )
        judged = old
    entry = {
        "country": "us",
        "scenario_id": record["scenario_id"],
        "variable": record["variable"],
        **judged,
        "adjudicated_failure_source": "prompt_ambiguity",
        "adjudicated_failure_subtype": judged["judge_failure_subtype"],
        "adjudicated_on": load_spec()["ruled_decided_on"],
        "adjudicator": "developer",
        "excluded_from_scoring": True,
        "reference_verdict": "unlisted_input",
        "reference_basis": record["unlisted_input"],
        "decision": record["decision"],
        "reasoning": (
            f"{record['decision']} excludes this output because the prompt leaves "
            f"{record['unlisted_input']} unsettled. Under the alternative reading "
            f"“{record['alternative_reading']}” the reference changes from "
            f"{record['frozen_value']} to {record['alternative_value']}."
        ),
    }
    if previous is not None:
        entry["previous_adjudication"] = previous
    return entry


def ruled_cases_by_id(base: dict[str, dict]) -> dict[str, dict]:
    spec = load_spec()
    records = {
        f"us__{s}__{v}": item
        for item in judged_exclusions()
        for s, v in [spec_key(item)]
    }
    listed = spec["restated_adjudications"]
    ids = [f"us__{s}__{v}" for s, v in map(spec_key, listed)]
    require(
        all(set(item) == set(KEY) for item in listed)
        and len(ids) == len(set(ids))
        and set(ids) == records.keys() & base.keys(),
        "ruled restatements disagree with the published scored decisions",
    )
    return records


def apply_ruled_exclusions(record: dict, cases_dir: Path) -> None:
    before = {case_id(item): item for item in base_adjudications()}
    current = {case_id(item): item for item in record["adjudications"]}
    require(
        list(current) == list(before) and len(current) == len(record["adjudications"]),
        "expected the complete restated base before adjudication",
    )
    for case, item in ruled_cases_by_id(before).items():
        current[case] = exclusion_entry(
            item, cases_dir / case, before.get(case), current.get(case)
        )
    record["adjudications"] = list(current.values())


def triage_adjudications(
    record: dict,
    cases_dir: Path,
    triage: list[dict] | tuple = (),
) -> dict:
    """``record`` (the staged adjudication record) with each ``triage`` item
    (triage_items) appended (triage_entry), and the date conventions naming
    the triage wave when there is one (release_date_conventions).

    Ruled exclusions are applied first, keeping the two decision sets disjoint."""
    import copy

    out = copy.deepcopy(record)
    by_key = {spec_key(entry) for entry in out["adjudications"]}
    wave = decision_wave(triage)
    appended = []
    for item in triage:
        k = spec_key(item)
        require(
            k not in by_key,
            f"{k}: a triage decision on a case that already has a decision; "
            "restating one is not supported",
        )
        appended.append(triage_entry(item, cases_dir / f"us__{k[0]}__{k[1]}"))
    out["adjudications"] = out["adjudications"] + appended
    out["date_conventions"] = release_date_conventions(out["date_conventions"], wave)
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


def release_date_conventions(conventions: str, wave: DecisionWave | None = None) -> str:
    """Preserve the ten published waves and append each actual UTC day once."""
    require(
        conventions.count(DATE_CONVENTIONS_BASE) == 1
        and conventions.count(DATE_CONVENTIONS_ANCHOR) == 1
        and DATE_CONVENTIONS_BASE.count(DATE_CONVENTIONS_LAST_WAVE) == 1,
        "the record's date conventions are not release 20261206's",
    )
    spec = load_spec()
    days = {}

    def add(day, field, description):
        written = utc_day(spec.get(field))
        require(
            utc_day(day) and day > "2026-12-03" and written and written >= day,
            f"invalid wave date or {field} for {day}",
        )
        prior, descriptions = days.setdefault(day, (written, []))
        require(prior == written, "one wave has conflicting written days")
        descriptions.append(description)

    if "ruled_decided_on" in spec:
        add(
            spec["ruled_decided_on"],
            "ruled_adjudications_written_on",
            "exclude outputs that depend on unlisted inputs",
        )
    if wave:
        how = []
        if wave.affirms:
            how.append("affirm flagged references")
        if wave.resolves:
            how.append("resolve open classes on scored outputs")
        require(bool(how), f"the {wave.day} wave decides nothing")
        add(wave.day, "triage_adjudications_written_on", " and ".join(how))
    if not days:
        return conventions
    ordered = sorted(days)
    waves = DATE_CONVENTIONS_BASE.replace(
        DATE_CONVENTIONS_LAST_WAVE,
        ", 2026-12-03"
        + "".join(f", {day}" for day in ordered[:-1])
        + f" or {ordered[-1]})",
    )
    sentences = "".join(
        f" The {day} wave's decisions {' and '.join(days[day][1])} "
        f"and were written on {days[day][0]} UTC."
        for day in ordered
    )
    return conventions.replace(DATE_CONVENTIONS_BASE, waves).replace(
        DATE_CONVENTIONS_ANCHOR, DATE_CONVENTIONS_ANCHOR + sentences
    )


def verify_written_days(
    entries: list[dict], spec: dict | None = None, *, today: str | None = None
) -> None:
    spec = load_spec() if spec is None else spec
    waves = {"triage": triage_items(spec)}
    if "ruled_decided_on" in spec:
        waves["ruled"] = judged_exclusions()
    for kind, items in waves.items():
        if not items:
            continue
        field = kind + "_adjudications_written_on"
        written = utc_day(spec.get(field))
        day = utc_day(spec.get(kind + "_decided_on"))
        require(
            day
            and written
            and day <= written
            and (today is None or written <= today)
            and all(i.get("decided_on", day) <= day for i in items),
            f"invalid decision or {field} date",
        )
        keys = set(map(spec_key, items))
        own = [entry for entry in entries if spec_key(entry) in keys]
        require(
            len(own) == len(keys) == len(set(map(spec_key, own))),
            f"incomplete or duplicate {kind} decisions",
        )
        for entry in own:
            judged = utc_day(
                entry.get("judge_rejudged_on") or entry.get("judged_on_utc")
            )
            require(
                entry["adjudicated_on"] == day and judged and judged <= written,
                f"{spec_key(entry)}: {field} precedes verdict or wrong wave",
            )


def adjudicate(args) -> None:
    """Continue from restated v2. Verify the whole wave before replacing a byte."""
    from policybench.adjudications import (
        no_verdict_decisions,
        parse_adjudications,
        verified_exclusion_keys,
    )

    stage = args.stage_dir
    stage_upgrade(stage)
    verify_developer_resolutions(stage)
    bundle = stage / "publish" / RUN_NAME
    path = bundle / "annotations" / ADJUDICATIONS
    cases = stage / "audit" / "cases"
    record = json.loads(path.read_text())
    require(
        path.read_text() == record_text(record), "noncanonical staged adjudications"
    )
    apply_ruled_exclusions(record, cases)
    triage = triage_items()
    staged = triage_adjudications(record, cases, triage)
    staged["exclusion_decisions"] = no_verdict_decisions(bundle / "us", cases)
    verify_record_form(
        record_text(staged), base_adjudication_record(), decision_wave(triage)
    )
    entries = parse_adjudications(staged, path)
    verify_written_days(entries, today=utc_today())
    verified_exclusion_keys(staged, bundle / "us", cases)
    reopened = rejudged_cases(stage)
    verify_adjudication_changes(
        base_adjudications(), entries, reopened, [], cases, triage=triage
    )
    verify_restatements(base_adjudications(), entries, reopened, cases)
    _atomic_write_bytes(path, record_text(staged).encode())
    print(
        f"Recorded {len(entries)} adjudications and "
        f"{len(staged['exclusion_decisions'])} decisions"
    )


def record_text(record: dict) -> str:
    """An adjudication record as the committed file spells it."""
    return json.dumps(record, indent=2, ensure_ascii=False) + "\n"


def verify_grid_evidence(decisions: list[dict]) -> None:
    """Compare four independently recomputed grids to the v2 evidence."""
    path = ROOT / GRID_EVIDENCE
    require(
        path.is_file() and digest(path) == GRID_EVIDENCE_SHA256,
        "the v2 no-verdict evidence changed",
    )
    projected = [
        {k: v for k, v in row.items() if k != "exclusion_sha256"} for row in decisions
    ]
    require(
        canonical(projected) == canonical(json.loads(path.read_text())),
        "no-verdict decisions differ from v2 evidence",
    )


def verify_record_form(text: str, base: dict, wave: DecisionWave | None = None) -> None:
    """The staged record's bytes are exactly its parsed content, and its top
    level other than the entries is release 20261206's, with this release's
    waves named in its date conventions (release_date_conventions).

    Duplicate keys, or any other bytes a parser drops, would ship in the
    frozen file unseen by the entry gate; so would a rewritten note or date
    convention.
    """
    record = json.loads(text)
    if load_spec().get("ruled_exclusions"):
        verify_grid_evidence(record.get("exclusion_decisions", []))
    require(
        text == record_text(record),
        "the staged adjudication record is not in the committed form (duplicate "
        "keys or other bytes the entry gate cannot see); write it with "
        "json.dumps(indent=2, ensure_ascii=False)",
    )
    expected = {k: v for k, v in base.items() if k != "adjudications"}
    expected["date_conventions"] = release_date_conventions(
        expected["date_conventions"], wave
    )
    require(
        record_text(
            {
                k: v
                for k, v in record.items()
                if k not in {"adjudications", "exclusion_decisions"}
            }
        )
        == record_text(expected),
        "the staged adjudication record changes its note, schema or date "
        "conventions beyond naming this release's waves; only entries may change",
    )


def verify_restatements(
    base: list[dict], staged: list[dict], rejudged: frozenset[str], cases_dir: Path
) -> None:
    """A re-opened entry's judge fields must be the restate script's.

    Where they differ from release 20261206's, the entry must name the case's
    current Opus 5.5 verdict (bound by its sidecar) as its judge, date it by
    that sidecar's UTC day, and keep the base entry's judge_previous with
    exactly one item appended: the replaced verdict, which is the one the base
    entry names (its judge, classes, flag and day are its seed verdict's, as
    the sha256-bound sidecar records it). A new entry must name the current
    judge too.
    """
    from restate_gpt61sol_adjudications import JUDGE_FIELDS, _utc_day, named_item

    before = {case_id(entry): entry for entry in base}
    wrong = []
    for entry in staged:
        case = case_id(entry)
        if case not in rejudged:
            continue
        original = before.get(case)
        judge = {k: v for k, v in entry.items() if k in JUDGE_FIELDS}
        if original is not None and judge == {
            k: v for k, v in original.items() if k in JUDGE_FIELDS
        }:
            continue
        verdict = cases_dir / case / "verdict.json"
        meta_path = verdict.with_name("verdict.meta.json")
        meta = json.loads(meta_path.read_text()) if meta_path.is_file() else {}
        bound = verdict.is_file() and meta.get("verdict_sha256") == digest(verdict)
        day = _utc_day(meta["judged_at_utc"]) if meta.get("judged_at_utc") else None
        problems = []
        if not bound or entry.get("judge_model") != JUDGE_MODEL:
            problems.append("judge is not the current Opus 5.5 verdict")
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
        if problems:
            wrong.append(f"{case}: {'; '.join(problems)}")
    require(
        not wrong,
        f"re-opened adjudications not restated by the restate script: {wrong[:4]}",
    )


def rejudged_cases(stage: Path) -> frozenset[str]:
    """All reopened cases, including the two with developer resolutions.

    The annotation rebuild must replace these cases' old wording too. Only
    _judgment_cases selects the subset with new judge provenance.

    load_seed re-derives prompt-changes.json from the stage's prompts and the
    seed stage.json binds, so the lists cannot drift from the stage.
    """
    load_seed(stage)
    changes = json.loads((stage / PROMPT_CHANGES).read_text())
    return frozenset(changes["changed"]) | frozenset(changes["added"])


def decided_cases(spec: dict | None = None) -> frozenset[str]:
    """The cases this release decides, as case ids (rejudged_cases' form).

    Review r2, N1: the spec's triage items and judged exclusions. Triage applies
    each decision in the staged record
    (apply_adjudications) whether or not a new model re-opened the case, so
    the case's substantive rows and its case note take the decided class,
    and its case note gains the adjudication sentence. Review r3, Q1: on a
    case a new model re-opened, it applies the decision to the rows and note
    collect_audit builds from the stage's new verdict; on a case the release
    keeps, to release 20261206's published rows and case note, which triage
    carries first (carry_kept_wording).
    """
    spec = load_spec() if spec is None else spec
    decisions = triage_items(spec) + judged_exclusions()
    return frozenset(f"us__{s}__{v}" for s, v in map(spec_key, decisions))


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


def load_amendments(stage: Path, rejudged: frozenset[str]) -> list[dict]:
    """The stage's wording-only amendments, each checked for shape and scope.

    Each names a case a new model re-opened, a wording field, the exact old
    text, the new text and the reason; a row annotation also names its model.
    An absent file lists none.
    """
    path = stage / AMENDMENTS
    if not path.exists():
        return []
    payload = json.loads(path.read_text())
    amendments = payload.get("amendments") if isinstance(payload, dict) else None
    require(isinstance(amendments, list), f"{AMENDMENTS}: 'amendments' is not a list")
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
            item["case_id"] in rejudged - RESOLVED_CASES,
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
    """Reconstruct the exact judged decisions from their source evidence."""
    problems = []
    for case, item in ruled_cases_by_id(before).items():
        if case not in after:
            problems.append(f"{case}: no ruled exclusion adjudication")
            continue
        expected = exclusion_entry(
            item, cases_dir / case, before.get(case), after[case]
        )
        if record_text(after[case]) != record_text(expected):
            problems.append(f"{case}: ruled adjudication differs from evidence")
    for item in triage:
        k = spec_key(item)
        case = f"us__{k[0]}__{k[1]}"
        if case not in after:
            problems.append(f"{case}: no staged triage decision")
            continue
        expected = triage_entry(item, cases_dir / case)
        if json.dumps(after[case], ensure_ascii=False) != json.dumps(
            expected, ensure_ascii=False
        ):
            problems.append(f"{case}: differs from the triage decision's entry")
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
    """A staged record differs from 20261206's only where it has a reason to.

    A ruled exclusion keeps its prior scored decision verbatim. Reconstruct
    each ruled replacement from the verdict and approved reading. For other
    entries only a case a new model re-opened may change, and only in
    its judge fields (the restate script's JUDGE_FIELDS) and in the reasoning
    wording the listed amendments change, exactly as they say. Every other
    field of every committed entry keeps its value and its place, key order
    included, and the committed entries keep their order. A new entry must be
    one the spec lists (a triage decision), and none may be dropped.
    Returns how many staged entries are new beyond those: always 0, since any
    is refused.

    """
    from restate_gpt61sol_adjudications import JUDGE_FIELDS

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
    require(len(base) == len(before), "duplicate published adjudication")
    require(len(staged) == len(after), "duplicate staged adjudication")
    exclusions = ruled_cases_by_id(before)
    ruled = ruled_adjudication_problems(before, after, cases_dir, triage)
    require(
        [case for case in after if case in before] == list(before),
        "Staged adjudications change the committed entry order",
    )
    for case in exclusions.keys() & before.keys() - rejudged:
        require(
            {k: v for k, v in before[case].items() if k in JUDGE_FIELDS}
            == {k: v for k, v in after.get(case, {}).items() if k in JUDGE_FIELDS},
            f"{case}: kept judge history changed",
        )
    triage_cases = {f"us__{k[0]}__{k[1]}" for k in map(spec_key, triage)}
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
    require(not ruled, f"Staged triage decisions: {ruled[:8]}")
    require(not triage_cases.intersection(exclusions), "triage overlaps exclusions")
    ruled_cases = set(triage_cases) | set(exclusions)
    before = {case: entry for case, entry in before.items() if case not in ruled_cases}
    after = {case: entry for case, entry in after.items() if case not in ruled_cases}
    dropped = sorted(set(before) - set(after))
    require(not dropped, f"Staged adjudications drop recorded decisions: {dropped}")
    new = sorted(set(after) - set(before))
    require(
        set(new) <= rejudged,
        "Staged adjudications add decisions on cases no new model "
        f"re-opened: {sorted(set(new) - rejudged)[:8]}",
    )
    # The only new decisions this release makes are the spec's triage
    # decisions (gated above as ruled_cases); any other would bypass the triage
    # restrictions, an affirmation of an unflagged reference among them.
    require(
        not new,
        "Staged adjudications add decisions the spec does not list: "
        f"{new[:8]}; a new decision goes in docs/gpt63astra/spec.json's "
        "triage_adjudications",
    )
    require(
        [case for case in after if case in before] == list(before),
        "Staged adjudications change the committed entry order",
    )
    grouped = _record_amendments(amendments)
    require(
        set(grouped) <= set(before),
        f"Wording amendments name cases with no recorded decision: "
        f"{sorted(set(grouped) - set(before))}",
    )
    changed = []
    for case, entry in before.items():
        if case in grouped:
            entry = {
                **entry,
                "reasoning": amend_text(
                    entry["reasoning"], grouped[case], f"{case} reasoning"
                ),
            }
        reopened = case in rejudged
        if serialized(after[case], reopened) != serialized(entry, reopened):
            changed.append(case)
    require(
        not changed,
        "Staged adjudications change recorded decisions beyond the re-judged "
        f"cases' judge fields and the listed wording amendments: {changed[:8]}",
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

    Checked in memory against release 20261206's record (from git) and the
    stage's verdicts; written back only when an amendment was not applied yet.
    ``triage`` lists the spec's triage decisions (triage_items).
    """
    from freeze_snapshot import verify_adjudications_keep_judge_verdicts

    from policybench.adjudications import parse_adjudications

    base_record = base_adjudication_record()
    base = base_adjudications()
    current = path.read_text()
    wave = decision_wave(triage)
    verify_record_form(current, base_record, wave)
    from policybench.adjudications import verified_exclusion_keys

    record = json.loads(current)
    verified_exclusion_keys(record, path.parent.parent / "us", cases_dir)
    verify_written_days(record["adjudications"], today=utc_today())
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
    verify_adjudication_changes(
        base, entries, rejudged, amendments, cases_dir, triage=triage
    )
    verify_restatements(base, entries, rejudged, cases_dir)
    verify_adjudications_keep_judge_verdicts(entries, cases_dir)
    if applied:
        pending = path.with_name(path.name + ".amending")
        pending.write_text(text)
        os.replace(pending, path)
    return entries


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


# Review r3, Q1: the two annotation files triage writes, under the names
# release 20261206 committed them, and the keys of their rows and notes.
ANNOTATION_CSV_NAMES = ("us_audit_row_annotations.csv", "us_case_notes.csv")
ROW_KEY = ["country", *KEY, "model"]
NOTE_KEY = ["country", *KEY]


def base_annotation_frames():
    """Release 20261206's row annotations and case notes as committed at
    BASE_COMMIT: the text it published for each verdict, its wording
    amendments applied.

    Read with the types triage's frames have, and every cell the file leaves
    empty as empty text, so apply_adjudications can write to them and
    annotation_csv_text spells them back as the files spell them.
    """
    import io

    import pandas as pd

    return tuple(
        pd.read_csv(
            io.BytesIO(base_commit_blob(Path("annotations") / RUN_NAME / name)),
            keep_default_na=False,
        )
        for name in ANNOTATION_CSV_NAMES
    )


def annotation_text_frame(frame):
    """``frame`` as triage writes it (annotation_csv_text), read back with
    every cell as its text: the form the kept-case gate compares."""
    import io

    import pandas as pd

    return pd.read_csv(
        io.StringIO(annotation_csv_text(frame)), dtype=str, keep_default_na=False
    )


def _frame_case_ids(frame) -> list[str]:
    """Each row's audit case id (case_id's form)."""
    return [
        "__".join(key)
        for key in frame[NOTE_KEY].astype(str).itertuples(index=False, name=None)
    ]


def carry_kept_wording(rows, cases, rejudged: frozenset[str]):
    """collect_audit's ``rows`` and ``cases`` (triage's column names), each
    case this release keeps carrying release 20261206's published wording.

    Review r3, Q1. collect_audit writes a row's annotation from its verdict's
    diagnosis and a case note from its rationale. A case outside
    ``rejudged`` keeps the seed's verdict byte for byte, and release
    20261206's committed files hold that verdict's text with the last 1,578
    wording amendments its committed us_wording-amendments.json lists,
    Terra's, applied (their 1,566 text amendments reword 1,406 rows and 76
    case notes on 117 cases; the other 12 name the reasoning field). So on
    such a case each row that release's committed files hold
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
            text if case in rejudged else published.get(found, text)
            for case, found, text in zip(
                _frame_case_ids(frame),
                frame[key].astype(str).itertuples(index=False, name=None),
                frame[column],
            )
        ]
    return rows, cases


def annotation_frames(collected: dict, rejudged: frozenset[str], decisions, amendments):
    """The row annotations and case notes triage writes and the freeze
    rebuilds (verify_annotation_amendments), from collect_audit's output.

    Review r3, Q1: each kept case first takes release 20261206's published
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
        rejudged,
    )
    rows, cases, _ = apply_adjudications(rows, cases, decisions)
    amend_annotations(rows, cases, amendments)
    return rows, cases


def kept_annotation_problems(
    rows, cases, rejudged: frozenset[str], decisions, *, limit: int = 8
) -> list[str]:
    """Where a case this release keeps does not carry the rows and case note
    release 20261206 published, beside this release's decisions.

    Review r3, Q1. Every case release 20261206's committed files hold
    (base_annotation_frames) outside ``rejudged`` is a kept case. Its case
    note and each row the files hold must equal theirs once this release's
    decisions on the kept cases are applied to them (apply_adjudications),
    cell for cell as triage writes them (annotation_text_frame) and in every
    column, but for the note's wrong_model_count, which must also count the
    rows the new models add. A kept case may hold a row the files lack only
    for a new model, which verify_reopened_by_predictions allows on a
    parse-failure-only case alone. The gate compares no re-opened case and
    no case the files lack. At most ``limit``.
    """
    from policybench.adjudications import apply_adjudications

    base_rows, base_cases = base_annotation_frames()
    kept = {case for case in _frame_case_ids(base_cases) if case not in rejudged}
    want_rows, want_notes, _ = apply_adjudications(
        base_rows.loc[[case in kept for case in _frame_case_ids(base_rows)]],
        base_cases.loc[[case in kept for case in _frame_case_ids(base_cases)]],
        [entry for entry in decisions if case_id(entry) in kept],
    )
    frames = {
        name: (annotation_text_frame(got), annotation_text_frame(want))
        for name, got, want in (
            ("row annotations", rows, want_rows),
            ("case notes", cases, want_notes),
        )
    }
    for name, (got, want) in frames.items():
        if list(got.columns) != list(want.columns):
            return [
                f"the {name}' columns {list(got.columns)} are not release "
                f"20261206's {list(want.columns)}"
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
            problems.append(f"{case} {key[3]}: a row release 20261206 does not hold")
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


def verify_kept_annotations(rows, cases, rejudged: frozenset[str], decisions) -> None:
    """Refuse unless every case this release keeps carries release
    20261206's published rows and case note beside this release's decisions
    (kept_annotation_problems)."""
    problems = kept_annotation_problems(rows, cases, rejudged, decisions)
    require(
        not problems,
        "a case this release keeps must carry the row annotations and case note "
        "release 20261206 published, with this release's decisions applied; "
        f"these differ: {problems}",
    )


def verify_staged_annotations(bundle: Path, rejudged: frozenset[str]) -> None:
    """Export's hold on the two annotation files triage wrote.

    Review r3, Q3. Check (a) lets a decided kept case's classes and case note
    differ from the base's, so export, as the freeze does, holds both files
    to the staged record (verify_adjudications_applied), and holds every kept
    case, the decided one included, to the rows and case note release
    20261206 published with this release's decisions applied
    (verify_kept_annotations).
    """
    import pandas as pd

    from policybench.adjudications import (
        load_adjudications,
        verify_adjudications_applied,
    )

    annotations = bundle / "annotations"
    decisions = load_adjudications(annotations / ADJUDICATIONS)
    rows, cases = (
        pd.read_csv(annotations / name, keep_default_na=False)
        for name in ANNOTATION_CSV_NAMES
    )
    verify_adjudications_applied(rows, cases, decisions)
    verify_kept_annotations(rows, cases, rejudged, decisions)


def resolve_live_base(args) -> dict:
    """The 20261206 payload an export compares the incumbents against.

    Before the freeze the live pointer and the committed snapshot are
    20261206's, and resolve_base checks all of them. After the freeze they are
    this release's own, so a re-export (after a fix to the staged annotations)
    reads the 20261206 run payload from BASE_COMMIT instead and checks that it
    rewraps to the 20261206 release asset (BASE_SHA256). Any other pointer is
    refused.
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

    OpenRouter reports its own id, the route after "openrouter/" (Muse
    Wonder's rows say "meta/muse-wonder"); a first-party provider reports the
    bare model id, the route's last segment (Gemini 4 Argon's rows say
    "gemini-4-argon").
    """
    if route.startswith("openrouter/"):
        return route.removeprefix("openrouter/")
    return route.split("/")[-1]


def prepare_inputs(args, runs, base, reference) -> tuple[Path, dict]:
    """Copy immutable inputs and fold full or explicitly partial cohorts."""
    import pandas as pd

    from policybench.config import MODELS as registry
    from policybench.config import PRICE_OVERRIDES_PER_1M
    from policybench.fold_board import fold_board

    stage = args.stage_dir
    frames = {}
    provenance = {}
    for run in runs:
        frame = pd.read_csv(run.predictions, low_memory=False)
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
        shutil.copyfile(run.predictions, target / "predictions.csv")
        shutil.copyfile(run.run_dir / "run_state.json", target / "run_state.json")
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
        shutil.copyfile(SNAPSHOT / name, scoring / name)
    if args.partial:
        selected.to_csv(scoring / "reference_outputs.csv", index=False)
        meta = json.loads((scoring / "reference_outputs.csv.meta.json").read_text())
        meta.update(
            reference_csv_sha256=digest(scoring / "reference_outputs.csv"),
            row_count=len(selected),
            partial=True,
        )
        write_json(scoring / "reference_outputs.csv.meta.json", meta)
        scenarios = pd.read_csv(scoring / "scenarios.csv")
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
    shutil.copyfile(stage / "fold/us/predictions.csv", us / "predictions.csv")
    if not args.partial:
        restore_run_row_text(us / "predictions.csv", runs)
    for name in REFERENCE_FILES:
        shutil.copyfile(scoring / name, us / name)
    annotations = bundle / "annotations"
    annotations.mkdir(exist_ok=True)
    for name in ANNOTATION_FILES:
        # Re-preparing must not overwrite a recorded stage adjudication.
        if not (annotations / name).exists():
            shutil.copyfile(ANNOTATIONS / name, annotations / name)
    write_json(stage / "model-provenance.json", provenance)
    return bundle, frames


def partial_scores(args, base, reference, frames) -> None:
    """Rank each addition against incumbents on its own completed households."""
    import pandas as pd

    from policybench.analysis import analyze_no_tools
    from policybench.reference_exclusions import (
        load_reference_exclusions,
        split_reference,
    )

    scored, _ = split_reference(reference, load_reference_exclusions(SNAPSHOT))
    scenarios = pd.read_csv(SNAPSHOT / "scenarios.csv")
    results = []
    for model, frame in frames.items():
        ids = set(frame.scenario_id)
        cohort = pd.concat([base[base.scenario_id.isin(ids)], frame], ignore_index=True)
        analysis = analyze_no_tools(
            scored[scored.scenario_id.isin(ids)],
            cohort,
            scenarios=scenarios[scenarios.scenario_id.isin(ids)],
        )
        stats = analysis["bounded_summary"].set_index("model")
        exact = float(stats.loc[model, "weighted_exact"])
        rank = 1 + int((stats.weighted_exact > exact).sum())
        result = {
            "label": "PARTIAL",
            "model": model,
            "households": len(ids),
            "scored_outputs": int(scored.scenario_id.isin(ids).sum()),
            "exact_percent": exact * 100,
            "rank": rank,
            "models": len(stats),
        }
        results.append(result)
        print(json.dumps(result))
    write_json(args.stage_dir / "partial-scores.json", results)


def seed_prompt_digests(audit: Path) -> dict[str, str]:
    """The sha256 of every prompt a case carries, keyed by case id."""
    return {
        case.name: digest(case / "prompt.md")
        for case in sorted((audit / "cases").glob("*"))
        if (case / "prompt.md").is_file()
    }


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
    """The seed digest as docs/gpt63astra/seed_digest.csv spells it."""
    rows = [
        f"{case},{item['prompt_sha256']},{item['verdict_sha256']}\n"
        for case, item in sorted(seed.items())
    ]
    return "case_id,prompt_sha256,verdict_sha256\n" + "".join(rows)


def verify_seed(seed: dict[str, dict[str, str]]) -> None:
    """The seed must be the 20261206 audit the committed digest records."""
    require(
        hashlib.sha256(seed_digest_text(seed).encode()).hexdigest()
        == SEED_DIGEST_SHA256,
        "the audit seed is not release 20261206's (see docs/gpt63astra/"
        "seed_digest.csv): its cases, prompts or verdicts differ",
    )


def load_seed(stage: Path) -> dict[str, dict[str, str]]:
    """The seed stage.json binds, checked against the committed digest.

    It also re-derives which cases are kept, changed and added from the
    stage's prompts and that seed, and refuses unless prompt-changes.json
    says the same: a kept case's prompt that drifts, a case moved between
    the lists, or a manifest whose wrong models the staged predictions do not
    bear out, stops every step that relies on them.
    """
    receipt = json.loads((stage / "stage.json").read_text())
    require(
        "seed" in receipt,
        "stage.json does not bind the audit seed; run --step bind-seed "
        "--audit-seed <the 20261206 audit>",
    )
    verify_seed(receipt["seed"])
    verify_prompt_changes(stage, receipt["seed"])
    return receipt["seed"]


def verify_prompt_changes(stage: Path, seed: dict[str, dict[str, str]]) -> None:
    """prompt-changes.json must be what the stage's prompts say against the seed.

    A case whose prompt is the seed's is kept, one whose prompt differs is
    changed and one the seed lacks is added; a new model must be among the
    wrong models of every changed or added case, and no seed case may vanish
    (check_prompt_changes, as prepare applies it). The staged predictions
    must agree (verify_reopened_by_predictions). Astra missed both Wisconsin
    outputs, so even those cases must meet the new-model rule.
    """
    evidence = verify_parse_failure_flags(stage)
    derived = check_prompt_changes(
        stage / "audit",
        {case: item["prompt_sha256"] for case, item in seed.items()},
    )
    recorded = json.loads((stage / PROMPT_CHANGES).read_text())
    differ = sorted(
        {
            case
            for key in ("kept", "changed", "added")
            for case in set(derived[key]) ^ set(recorded.get(key, []))
        }
    )
    require(
        not differ and recorded == {k: sorted(v) for k, v in derived.items()},
        f"{PROMPT_CHANGES} disagrees with the stage's prompts and the bound "
        f"seed on {len(differ)} cases: {differ[:8]}",
    )
    verify_reopened_by_predictions(stage, derived, evidence=evidence)
    if (stage / "audit" / resolutions.CANDIDATE).exists():
        verify_resolution_inventory(derived)


def verify_parse_failure_flags(stage: Path):
    """A parse-only case has no numeric prediction among its actual wrong rows."""
    import pandas as pd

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
    if (stage / "audit" / resolutions.CANDIDATE).exists():
        verify_resolution_grid(stage / "audit", wrong, manifest)
    return wrong, manifest


def verify_reopened_by_predictions(
    stage: Path, derived: dict[str, list], *, evidence: tuple | None = None
) -> None:
    """The manifest's claim that a new model re-opened a case must hold.

    cases.jsonl is editable, so re-score the staged predictions against the
    staged references with wrong_prediction_rows, the rule prepare_audit
    used to list each case's wrong models. A changed or added case must list
    the new model exactly when its prediction is wrong; any other case it
    gets wrong must be parse-failure-only as the manifest records it, so a
    kept case needs the new model's prediction right. The staged references
    are pinned (verify_reference_pins), and the rule scores every
    output, an excluded one included, so the exclusion record changes no
    case's wrong models.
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
    """bind-seed before prepare: check the seed, and the grounding when given,
    against their committed pins, and write nothing.

    finish_terra bound the seed into the reference-install.json its
    install-references step wrote before prepare, and prepare compared its own
    seed with that binding. This release installs nothing before prepare, and
    prepare checks the seed against the same committed digest and binds it
    in stage.json itself, so this step only lets the lead check the read-only
    sources before prepare starts.
    """
    require(args.audit_seed is not None, "bind-seed needs --audit-seed")
    seed = seed_digest(args.audit_seed)
    verify_seed(seed)
    if args.grounding is not None:
        require(
            digest(args.grounding) == GROUNDING_SHA256,
            "grounding differs from the one the 20260929 audit was rendered with",
        )
    print(
        f"The audit seed matches {SEED_DIGEST.relative_to(ROOT)}: {len(seed)} "
        "judged cases; prepare binds it"
    )


def bind_seed(args) -> None:
    """Bind the seed in the stage.json of a stage prepared before prepare did.

    The seed must match the committed digest, and the stage must agree with it
    case by case: every kept case keeps the seed's prompt and verdict bytes,
    every changed case's prompt differs, and no added case is a seed case.
    """
    receipt_path = args.stage_dir / "stage.json"
    require(receipt_path.is_file(), "bind-seed needs a prepared stage")
    receipt = json.loads(receipt_path.read_text())
    require("seed" not in receipt, "stage.json already binds its audit seed")
    require(args.audit_seed is not None, "bind-seed needs --audit-seed")
    seed = seed_digest(args.audit_seed)
    verify_seed(seed)
    changes = json.loads((args.stage_dir / PROMPT_CHANGES).read_text())
    cases = args.stage_dir / "audit" / "cases"
    differ = [
        case
        for case in changes["kept"]
        if case not in seed
        or not (cases / case / "verdict.json").is_file()
        or digest(cases / case / "prompt.md") != seed[case]["prompt_sha256"]
        or digest(cases / case / "verdict.json") != seed[case]["verdict_sha256"]
    ]
    differ += [
        case
        for case in changes["changed"]
        if case not in seed
        or digest(cases / case / "prompt.md") == seed[case]["prompt_sha256"]
    ]
    differ += [case for case in changes["added"] if case in seed]
    differ += sorted(set(seed) - {*changes["kept"], *changes["changed"]})
    require(
        not differ,
        f"the stage disagrees with the seed on {len(differ)} cases: {differ[:8]}",
    )
    receipt["seed"] = seed
    write_json(receipt_path, receipt)
    print(f"Bound the audit seed: {len(seed)} judged cases")


def reworded_since_seed() -> frozenset[str]:
    """The cases whose committed reference explanation differs between the
    seed's release (SEED_RELEASE_COMMIT) and the base (BASE_COMMIT).

    Refuses unless they are exactly REWORDED_SINCE_SEED, so a change to any
    other explanation since the seed stops prepare instead of re-opening a
    case nobody reviewed.
    """
    import io

    import pandas as pd

    def explanations(commit: str) -> dict[tuple[str, str], tuple]:
        result = subprocess.run(
            [
                "git",
                "-c",
                "gc.auto=0",
                "--no-optional-locks",
                "-C",
                str(ROOT),
                "show",
                f"{commit}:{REFERENCE_EXPLANATIONS}",
            ],
            capture_output=True,
        )
        require(
            result.returncode == 0,
            f"cannot read {REFERENCE_EXPLANATIONS} at {commit[:12]}: "
            f"{result.stderr.decode().strip()}",
        )
        frame = pd.read_csv(io.BytesIO(result.stdout), dtype=str, keep_default_na=False)
        return {
            (row.scenario_id, row.variable): tuple(row)
            for row in frame.itertuples(index=False)
        }

    before = explanations(SEED_RELEASE_COMMIT)
    after = explanations(BASE_COMMIT)
    require(set(before) == set(after), "explanation keys changed since the seed")
    derived = frozenset(
        f"us__{scenario}__{variable}"
        for (scenario, variable), row in after.items()
        if before[(scenario, variable)] != row
    )
    require(
        derived == REWORDED_SINCE_SEED,
        "reference explanations changed since the seed outside the pinned "
        f"set: {sorted(derived ^ REWORDED_SINCE_SEED)}",
    )
    return derived


def check_prompt_changes(audit: Path, seeded: dict[str, str]) -> dict[str, list]:
    """Only a case a new model joins, or one the base reworded since the
    seed, may change or appear.

    The seed's prompts re-render byte-identically from release 20261206's
    committed snapshot (SEED_RELEASE_COMMIT) and the pinned grounding, so an
    incumbent-only case whose prompt differs (or that is new) means an input
    changed under the carried-over verdicts, unless its reference explanation
    is one the base reworded since the seed (reworded_since_seed, which finds
    none: the seed's release is the base); that case is re-judged.
    Both Wisconsin cases also have an incorrect Astra prediction.
    """
    manifest = [
        json.loads(line) for line in (audit / "cases.jsonl").read_text().splitlines()
    ]
    prompts = {
        item["case_id"]: digest(audit / "cases" / item["case_id"] / "prompt.md")
        for item in manifest
        if not item["parse_failure_only"]
    }
    return classify_prompt_changes(manifest, prompts, seeded, reworded_since_seed())


def classify_prompt_changes(
    manifest: list[dict],
    prompts: dict[str, str],
    seeded: dict[str, str],
    reworded: frozenset[str],
) -> dict[str, list]:
    """check_prompt_changes' rule on a manifest and its prompts' sha256.

    Apply the same rule before and after installing references.
    """
    new_models = set(MODELS.values())
    changed, added, kept, offending = [], [], [], []
    for item in manifest:
        if item["parse_failure_only"]:
            continue
        case_id = item["case_id"]
        prompt = prompts[case_id]
        if seeded.get(case_id) == prompt:
            kept.append(case_id)
            continue
        (changed if case_id in seeded else added).append(case_id)
        if not new_models & set(item["wrong_models"]) and case_id not in reworded:
            offending.append(case_id)
    require(
        not offending,
        "incumbent-only case prompts changed against the seed (grounding, "
        f"references or annotations differ): {offending[:8]}",
    )
    # Adding a model cannot remove a wrong answer, so every judged seed case
    # must still be a case.
    vanished = sorted(set(seeded) - {*kept, *changed})
    require(not vanished, f"seed cases vanished from the audit: {vanished[:8]}")
    unrendered = sorted(reworded - set(changed))
    require(
        not unrendered,
        f"reworded cases whose prompts did not change: {unrendered[:8]}",
    )
    return {"kept": kept, "changed": changed, "added": added}


def prepare_cases(args, bundle) -> dict[str, dict[str, str]]:
    """Seed a private audit; changed prompts invalidate copied verdicts.

    Returns the seed digest, which main binds in stage.json.
    """
    from policybench.audit import prepare_audit

    require(
        args.audit_seed is not None and args.grounding is not None,
        "prepare needs --audit-seed and --grounding (read-only sources)",
    )
    require(
        digest(args.grounding) == GROUNDING_SHA256,
        "grounding differs from the one the 20260929 audit was rendered with",
    )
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
                    shutil.copyfile(source / name, target / name)
    lookup = grounding_lookup(args.grounding)
    prepare_audit(
        bundle / "us",
        audit,
        grounding_lookup=lookup,
        template_version=JUDGE_TEMPLATE_VERSION,
        prediction_reader=load_combined_predictions,
    )
    changes = check_prompt_changes(audit, seeded)
    write_json(
        args.stage_dir / "prompt-changes.json",
        {key: sorted(value) for key, value in changes.items()},
    )
    pending = validate_verdicts(audit, remove_invalid=True, seed=seed)
    write_json(args.stage_dir / "pending.json", pending)
    print(
        f"Prepared audit: {len(changes['kept'])} prompts unchanged, "
        f"{len(changes['changed'])} changed and {len(changes['added'])} new; "
        f"{len(pending)} cases need Opus 5.5"
    )
    return seed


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
    if case_id == resolutions.LA:
        shutil.copyfile(case / "prompt.md", target / "prompt.md")
        files.append(case / "codex.log")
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


# SHA256 of sorted "sha256  case/filename\n" rows for both prompt.md and
# verdict.json on the 680 retained cases of the completed v2 stage. This
# catches any unexpected re-rendering, including an exchanged wrong model.
V2_RETAINED_SHA256 = "6c39fdecb9198f9bee287f712cef4b5aecfaf902d04bfe303b7e2bc08a495011"


def verify_resolution_inventory(changes: dict) -> None:
    kept = set(changes["kept"])
    changed = set(changes["changed"])
    require(
        len(kept) == len(changes["kept"]) == 584
        and len(changed) == len(changes["changed"]) == 98
        and not kept & changed
        and not changes["added"]
        and RESOLVED_CASES <= changed,
        "expected 584 seed cases, 96 Astra judgments and two developer resolutions",
    )


def verify_retained_judgments(audit: Path, ids) -> None:
    cases = audit / "cases"
    retained = set(ids) - RESOLVED_CASES
    rows = []
    for case in sorted(retained):
        for name in ("prompt.md", "verdict.json"):
            path = cases / case / name
            require(path.is_file(), f"missing retained {case}/{name}")
            rows.append(f"{digest(path)}  {case}/{name}\n")
    require(
        len(retained) == 680
        and hashlib.sha256("".join(sorted(rows)).encode()).hexdigest()
        == V2_RETAINED_SHA256,
        "the retained prompts or judgments differ from the verified v2 inventory",
    )


def verify_resolution_grid(audit: Path, wrong, manifest: dict) -> None:
    """Check both complete sets of wrong answers against independently scored CSVs."""
    from policybench.case_annotations import _format_value

    predictions = {}
    for case in RESOLVED_CASES:
        _, scenario, variable = case.split("__")
        rows = wrong[(wrong.scenario_id == scenario) & (wrong.variable == variable)]
        value = resolutions.CORRECTIONS[case]["reference"]
        require(
            len(rows) == rows.model.nunique() == BOARD_MODELS
            and rows.value.eq(value).all(),
            f"{case}: expected 59 misses against {value}",
        )
        predictions[case] = {
            str(row.model): _format_value(
                row.prediction, country="us", variable=variable
            )
            for row in rows.itertuples()
        }
    try:
        candidate = resolutions.candidate(audit, manifest, predictions=predictions)
        require(
            (audit / resolutions.CANDIDATE).read_bytes()
            == resolutions.encode(candidate),
            "developer resolutions disagree with rescored predictions",
        )
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise SystemExit(f"invalid developer resolutions: {error}") from error


def resolution_files(stage: Path) -> list[Path]:
    try:
        return resolutions.files(stage)
    except (OSError, ValueError) as error:
        raise SystemExit(f"missing resolution history: {error}") from error


def verify_developer_resolutions(stage: Path) -> dict:
    """Require the staged evidence and repository provenance to agree exactly."""
    from policybench.audit import _load_manifest

    audit = stage / "audit"
    try:
        record = resolutions.reviewed(audit, _load_manifest(audit))
        require(
            DEVELOPER_RESOLUTIONS.read_bytes() == resolutions.encode(record),
            "repository developer resolutions differ from the approved evidence",
        )
        return record
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise SystemExit(f"invalid developer resolutions: {error}") from error


def review_resolutions(args) -> None:
    """Bind an independent review of the installed candidate before adjudication."""
    from policybench.audit import _load_manifest

    stage = args.stage_dir
    audit = stage / "audit"
    load_seed(stage)
    try:
        review = resolutions.read_review(args.review)
        record = resolutions.reviewed(audit, _load_manifest(audit), review)
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise SystemExit(f"invalid resolution review: {error}") from error
    _atomic_write_bytes(audit / resolutions.REVIEW, resolutions.encode(review))
    _atomic_write_bytes(DEVELOPER_RESOLUTIONS, resolutions.encode(record))
    verify_developer_resolutions(stage)
    print(f"Wrote {DEVELOPER_RESOLUTIONS_PATH} with two approved corrections")


def _judgment_cases(cases: Path, reopened: frozenset[str]) -> frozenset[str]:
    """Separate judge-produced entries from reopened, developer-resolved cases."""
    if reopened & RESOLVED_CASES or (cases.parent / resolutions.CANDIDATE).exists():
        require(
            RESOLVED_CASES <= reopened and len(reopened) == 98,
            "wrong developer-resolution inventory in provenance",
        )
        verify_developer_resolutions(cases.parent.parent)
    return reopened - RESOLVED_CASES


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
    if (audit / resolutions.CANDIDATE).exists():
        require(RESOLVED_CASES <= judged, "missing developer-resolution case")
        verify_retained_judgments(audit, judged)
        judged -= RESOLVED_CASES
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
    *,
    installing: bool = False,
) -> list[str]:
    """Validate schema, model coverage and each verdict's binding to its bytes.

    Every judged verdict's sidecar must carry the verdict's own sha256. A case
    whose prompt is the seed's (``seed``, as stage.json binds it) carries its
    seed verdict over: the verdict must be the seed's, byte for byte, and any
    prompt_sha256 its sidecar records must match. Every other verdict is new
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
    ``remove_invalid`` sets their verdicts aside. A carried-over verdict that
    fails is refused outright: a re-judge cannot restore it.
    """
    import jsonschema

    from policybench.audit import _load_manifest, template_version_problems
    from policybench.judge_template import recorded_template_version

    schema = json.loads((audit / "schema.json").read_text())
    manifest = _load_manifest(audit)
    resolved = frozenset()
    if installing or (audit / resolutions.CANDIDATE).exists():
        if not installing:
            verify_developer_resolutions(audit.parent)
        else:
            require(
                (audit / resolutions.CANDIDATE).read_bytes()
                == resolutions.encode(resolutions.candidate(audit, manifest)),
                "the installed developer resolution candidate is stale",
            )
        verify_verdict_inventory(audit)
        resolved = RESOLVED_CASES
    seed = seed or {}
    templates = dict(template_version_problems(audit))
    pending, refused = [], []
    for case_id, item in manifest.items():
        if item["parse_failure_only"] or case_id in resolved:
            continue
        path = audit / "cases" / case_id / "verdict.json"
        meta_path = path.with_name("verdict.meta.json")
        prompt = path.with_name("prompt.md")
        carried = (
            case_id in seed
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
                        "missing or mismatched Opus 5.5 provenance: "
                        + "; ".join(identity)
                    )
            if not carried:
                isolation = judge_isolation_problems(
                    path.parent, meta, prompt.read_bytes(), verdict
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
            if remove_invalid:
                set_aside(audit, case_id, f"invalid: {error}")
    require(
        not refused,
        f"{len(refused)} carried-over verdicts differ from the seed's; a stage "
        f"input changed after prepare: {refused[:4]}",
    )
    return sorted(pending)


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
    path: Path, effort: str | None, prompt: bytes, verdict: object
) -> list[str]:
    """Why a judge's transcript does not show an isolated judge; [] if it does.

    A Python port of the transcript checks in scripts/run_audit_claude.sh
    (extract_verdict): no tool call but StructuredOutput, no event of a type
    outside its EVENT_TYPES (JUDGE_EVENT_TYPES), no context attachment outside
    its ATTACHMENTS (JUDGE_ATTACHMENTS; so no skill listing and no
    credential_org record), a session context that is empty (no account e-mail
    or git status), no account data anywhere outside the prompt's own user
    message and the judge's own turns (account_data, outside_the_judge), no
    working directory inside a git repository, every assistant turn at the
    effort the sidecar records, when it records one (the sidecars of the
    stage's first 17 isolated verdicts record none), no advisor model, and
    user events that are exactly one text message, the case's ``prompt``
    (prompt.md's bytes, decoded as UTF-8), besides Claude Code's own nudge
    (JUDGE_PROMPT_NUDGE) and the results of the judge's StructuredOutput calls.
    It also requires exactly one accepted StructuredOutput call, whose input
    is the published ``verdict`` (verdict.json, parsed): any other call must
    be one the schema refused, which the judge then answered again.
    """
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return ["no transcript"]
    try:
        text = prompt.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    problems, calls, refused = [], [], set()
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
            if effort is not None and event.get("effort") != effort:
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
            elif part.get("type") == "tool_result" and part.get("is_error"):
                refused.add(part.get("tool_use_id"))

    structured = [part for part in calls if answer(part)]
    other = [part.get("name") or part.get("type") for part in calls if not answer(part)]
    if other:
        problems.append(f"tool calls {other}")
    accepted = [part for part in structured if part.get("id") not in refused]
    if len(accepted) != 1:
        problems.append(
            f"{len(accepted)} accepted StructuredOutput calls; exactly 1 is required"
        )
    elif json.dumps(accepted[0].get("input"), sort_keys=True) != json.dumps(
        verdict, sort_keys=True
    ):
        problems.append("its accepted StructuredOutput answer is not verdict.json")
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


def judge_isolation_problems(
    case: Path, meta: dict, prompt: bytes, verdict: object
) -> list[str]:
    """Every verdict judged for this release uses the hardened isolated runner."""
    problems = []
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
    problems += transcript_problems(
        case / "claude.transcript.jsonl", meta.get("judge_effort"), prompt, verdict
    )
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

    The record (JUDGE_PROVENANCE) lists each reopened case with a retained
    judgment once, with its verdict's and prompt's sha256, its group and whether its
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
    StructuredOutput answer the staged verdict.json. The record's note must
    be the one its entries give (provenance_note), so it states nothing the
    entries do not record.
    """
    rejudged = _judgment_cases(cases_dir, rejudged)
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
    wrong = []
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
        problems += judge_isolation_problems(case, meta, prompt, verdict)
        if problems:
            wrong.append(f"{entry['case_id']}: {'; '.join(problems)}")
    require(
        not wrong,
        f"{len(wrong)} new verdicts disagree with {JUDGE_PROVENANCE_PATH}: {wrong[:4]}",
    )


# The allowed provenance groups, by the account a sidecar declares. They
# include Max's 2026-09-30 pb-judge opt-in and the two Subfleet lanes earlier
# releases borrowed. The generated record states which groups judged this
# release's cases. The opt-in's token is declared two ways: by its opt-in
# (releases 20261013b and 20261014) and by where the launcher read it,
# agent-secret's pb-judge (releases 20261027 and 20261111); both name the
# same token hash.
PROVENANCE_GROUPS = {
    "claude setup-token login (token sha256 6a6daf56361b), Max 2026-09-30": (
        "isolated: setup-token 2"
    ),
    "claude setup-token login (token sha256 6a6daf56361b), agent-secret pb-judge": (
        "isolated: setup-token 2"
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
    return (
        f"Provenance of the {len(entries)} retained Astra judge verdicts in the stage "
        "that adds GPT-6.3 Astra and upgrades US scored references to "
        f"{RELEASE_ENGINE}. The developer resolutions for 077 SNAP and 095 "
        "refundable credits are recorded separately. Each entry gives "
        "its verdict's and prompt's "
        "sha256 and the fields its sidecar (verdict.meta.json) records. Judge "
        "model reported: "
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
    rejudged = _judgment_cases(cases_dir, rejudged)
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
    require(
        not validate_verdicts(args.stage_dir / "audit", seed=load_seed(args.stage_dir)),
        "missing or invalid verdicts; check v2 evidence",
    )
    # json.dumps(indent=1), as release 20260930's docs/gpt61sol record is.
    record = json.loads(
        json.dumps(judge_provenance_record(cases, rejudged), sort_keys=True)
    )
    with tempfile.TemporaryDirectory(
        prefix=".gpt63astra-judge-provenance-", dir=JUDGE_PROVENANCE.parent
    ) as scratch:
        candidate = Path(scratch) / JUDGE_PROVENANCE.name
        candidate.write_text(json.dumps(record, indent=1, allow_nan=False) + "\n")
        verify_judge_provenance(cases, rejudged, candidate)
        os.replace(candidate, JUDGE_PROVENANCE)
    print(f"Wrote {JUDGE_PROVENANCE_PATH}: {len(record['verdicts'])} verdicts")


def judge(args, bundle) -> None:
    raise SystemExit("Judging is spent. Restore the verified v2 evidence.")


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
    require(
        not validate_verdicts(audit, seed=load_seed(args.stage_dir)),
        "missing or invalid verdicts; check v2 evidence",
    )
    out = collect_audit(bundle / "us", audit)
    require(
        out["missing"].empty and out["hedged"].empty,
        "missing/hedged audit; review v2 evidence",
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
    rejudged = rejudged_cases(args.stage_dir)
    amendments = load_amendments(args.stage_dir, rejudged)
    stage_upgrade(args.stage_dir)
    decisions = stage_adjudications(
        annotations / ADJUDICATIONS,
        rejudged,
        amendments,
        audit / "cases",
        triage=triage_items(),
    )
    rows, cases = annotation_frames(out, rejudged, decisions, amendments)
    # An amendment may not touch the adjudication sentence a case note carries.
    verify_adjudications_applied(rows, cases, decisions)
    # Review r3, Q1: every kept case carries release 20261206's published
    # rows and case note, beside this release's decisions.
    verify_kept_annotations(rows, cases, rejudged, decisions)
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
    require(
        flags.empty and unresolved.empty,
        "triage required: inspect reference-flags.csv/unresolved-rows.csv; "
        "record evidence in staged us_adjudications.json and rerun triage",
    )
    print(f"Triage complete: {len(rows)} rows / {len(cases)} cases")


# Review r1, M9: the sections check (a) holds to release 20261206 whole.
# With the 2026-12-18 engine upgrade installed, policyengineBundles changes
# only at us.model_version. The other four sections stay identical.
BASE_RESTORED_SECTIONS = (
    "country",
    "scenarios",
    "policyengineBundles",
    "globalWeights",
    "referenceExclusions",
)

# Dashboard names mapped to the scorer's columns. Only errors use raw dollars.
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
HEATMAP_COLUMNS = {
    **HIT_COLUMNS,
    "score": "score",
    "thresholdScore": "threshold_score",
    "mae": "mae",
    "n": "n",
    "nParsed": "n_parsed",
    "coverage": "coverage",
    "accuracy": "accuracy",
}


def score_scale(field: str) -> int:
    return 1 if field in {"mae", "n", "nParsed"} else 100


@dataclass(frozen=True)
class ScoreChanges:
    stats: dict[str, dict[str, float]]
    heatmap: dict[tuple[str, str], dict[str, float]]
    cells: dict[tuple[str, str, str], dict[str, float]]


def score_changes(reference, predictions, scenarios, additions=()) -> ScoreChanges:
    """Rescore the same incumbent rows twice, independently of dashboard export."""
    import pandas as pd

    from policybench.analysis import (
        analyze_no_tools,
        bounded_row_score,
        row_hit_scores,
    )

    def cell_scores(variable, truth, answer):
        hits = row_hit_scores(variable, truth, answer)
        score = bounded_row_score(variable, truth, answer) * 100
        return {
            "groundTruth": truth,
            "error": answer - truth if pd.notna(answer) else None,
            "score": score,
            "boundedScore": score,
            "thresholdScore": hits["threshold_score"] * 100,
            **{field: hits[col] * 100 for field, col in HIT_COLUMNS.items()},
        }

    upgraded = reference.copy()
    models = set(predictions["model"])
    cells = {}
    for (scenario, variable), value in UPGRADED_OUTPUTS.items():
        selected = (reference.scenario_id == scenario) & (
            reference.variable == variable
        )
        old = reference.loc[selected, "value"].item()
        upgraded.loc[selected, "value"] = value
        answers = predictions.loc[
            (predictions.scenario_id == scenario) & (predictions.variable == variable)
        ].set_index("model")["prediction"]
        require(
            answers.index.is_unique and set(answers.index) == models,
            f"missing or duplicate predictions on {scenario}",
        )
        nj = (scenario, variable) == NJ_CREDIT
        if nj:
            require(
                set(answers[answers == 0].index) == NJ_ZERO_MODELS,
                "New Jersey zero predictions differ from the December 6 roster",
            )
        la = (scenario, variable) == LA_SNAP
        if la:
            require((answers.abs() <= 1).sum() == 53, "Louisiana hit roster changed")
        for model, answer in answers.items():
            before = cell_scores(variable, old, answer)
            after = cell_scores(variable, value, answer)
            delta = {k: v - before[k] for k, v in after.items() if v != before[k]}
            lost = (nj and model in NJ_ZERO_MODELS) or (la and abs(answer) <= 1)
            expected = -100 if lost else 0
            require(
                delta.get("exact", 0) == expected,
                f"unexpected exact change on {scenario} {variable} for {model}",
            )
            cells[scenario, variable, model] = delta

    from policybench.reference_exclusions import split_reference

    upgraded, _ = split_reference(upgraded, additions)
    before = analyze_no_tools(reference, predictions, scenarios=scenarios)
    after = analyze_no_tools(upgraded, predictions, scenarios=scenarios)

    def changes(table, index, columns):
        base = before[table].set_index(index)
        new = after[table].set_index(index)
        result = {}
        for key, row in base.iterrows():
            delta = {}
            for field, column in columns.items():
                a, b = row[column], new.at[key, column]
                if a == b or (pd.isna(a) and pd.isna(b)):
                    continue
                scale = score_scale(field)
                delta[field] = float(b * scale - a * scale)
            if delta:
                result[key] = delta
        return result

    return ScoreChanges(
        changes("model_summary", "model", MODEL_COLUMNS),
        changes("metrics", ["model", "variable"], HEATMAP_COLUMNS),
        cells,
    )


def expected_score_changes() -> ScoreChanges:
    """Use the base commit even when verifying a partially frozen snapshot."""
    import io

    import pandas as pd

    from policybench.reference_exclusions import split_reference

    def source(name):
        return io.BytesIO(base_commit_blob(SNAPSHOT.relative_to(ROOT) / name))

    reference, _ = split_reference(
        pd.read_csv(source(CSV_NAME)), base_exclusion_record()["exclusions"]
    )
    predictions = pd.read_csv(
        source("predictions.csv.gz"),
        compression="gzip",
        usecols=[*KEY, "model", "prediction"],
    )
    scenarios = pd.read_csv(source("scenarios.csv"))
    return score_changes(reference, predictions, scenarios, ruled_exclusions())


def score_drift(got: dict, base: dict, changes: dict[str, float]) -> list[str]:
    """Check nonzero deltas to a billionth of a point and lock all other bytes."""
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


def require_output_grid(
    country: dict, base: dict, models: set[str], *, upgraded: bool, additions=()
) -> None:
    """Check every model before any comparison selects just the incumbents."""
    heatmap = country.get("heatmap", [])
    for row in heatmap:
        require(
            row.get("condition") == "no_tools",
            f"heatmap {row['model']} {row['variable']} condition must be no_tools",
        )

    excluded = {spec_key(item): item for item in additions}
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
            truth = old["groundTruth"]
            if upgraded:
                truth = UPGRADED_OUTPUTS.get((scenario, variable), truth)
            decision = excluded.get((scenario, variable))
            for model, cell in cells.items():
                require(
                    cell.get("scored") is (False if decision else old["scored"])
                    and (
                        not decision
                        or (
                            cell.get("excludedReason") == decision["reason_code"]
                            and cell.get("excludedInput") == decision["unlisted_input"]
                        )
                    )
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
    keys = [(row["model"], row["variable"]) for row in heatmap]
    require(len(keys) == len(set(keys)), "duplicate heatmap row")
    require(set(keys) == expected, "heatmap model or variable keys changed")


def scored_output_groups(base: dict) -> dict[str, list[tuple[str, str]]]:
    """Group the committed scored outputs without using the scorer's helpers."""
    groups = {group: [] for group in base["globalWeights"]["household"]}
    for scenario, outputs in base["scenarioPredictions"].items():
        for variable, cells in outputs.items():
            if not next(iter(cells.values()))["scored"]:
                continue
            # In this US snapshot only person outputs expand (head, spouse,
            # childN or dependentN in place of the template's "person").
            group = variable
            if group not in groups:
                group = "person_" + variable.partition("_")[2]
            groups[group].append((scenario, variable))
    return groups


def require_exact_changes(
    country: dict, base: dict, restored: dict, groups: dict
) -> None:
    """Weight the corrected grid directly, including partial person groups."""
    from collections import defaultdict
    from statistics import fmean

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
                    cell = restored["scenarioPredictions"][scenario][variable][model]
                    answer = cell["prediction"]
                    if answer is None:
                        continue
                    truth = UPGRADED_OUTPUTS.get(
                        (scenario, variable), cell["groundTruth"]
                    )
                    error = abs(answer - truth)
                    exact = answer == truth if group in binary else error <= 1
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


# Independent December 18 calculations. Bind each table to the exact new
# exclusion keys. The 50 historical exclusions are fixed by the base pin.
EXPECTED_SCORE_TABLES = {
    # Before the California 022 reading.
    "5c265d1e5df7847b3a22fd518b86487905cb21d35428a64c7ae798993d0fe4a0": [
        ("gemini-4-hydrogen", 98.1151),
        ("gpt-6-sol", 98.1035),
        ("gpt-6.2-astra", 97.8961),
        ("gpt-6.3-astra", 97.8225),
    ],
    # With California 022 excluded.
    "288bf2e558442204944e51dbf890a5405112a7d97fc2f17565360f28cdcfe061": [
        ("gpt-6-sol", 98.1819),
        ("gemini-4-hydrogen", 98.1761),
        ("gpt-6.2-astra", 97.9746),
        ("gpt-6.3-astra", 97.9009),
    ],
}


def exclusion_digest(additions: list[dict]) -> str:
    keys = sorted(map(spec_key, additions))
    require(len(keys) == len(set(keys)), "duplicate key in ranking exclusions")
    return hashlib.sha256(canonical(keys).encode()).hexdigest()


def require_score_table(stats: list[dict], additions: list[dict]) -> None:
    pin = exclusion_digest(additions)
    top = EXPECTED_SCORE_TABLES.get(pin)
    require(
        top,
        f"supply an expected-score table for the exact exclusion set (sha256 {pin})",
    )
    ranked = sorted(stats, key=lambda row: (-row["exact"], -row["score"], row["model"]))
    require(
        [(r["model"], round(r["exact"], 4)) for r in ranked[:4]] == top,
        "ranking or exact score disagrees with independent December 18 table",
    )


def verify_new_grid(
    bundle: Path, country: dict, restored: dict, additions: list[dict]
) -> None:
    """Rebuild all models' metrics and failure slices from the raw saved rows."""
    import io

    import pandas as pd

    from policybench.analysis import analyze_no_tools, build_failure_modes_payload
    from policybench.reference_exclusions import split_reference

    def read_base(name):
        return pd.read_csv(
            io.BytesIO(base_commit_blob(SNAPSHOT.relative_to(ROOT) / name))
        )

    reference = read_base(CSV_NAME)
    for (sid, var), value in UPGRADED_OUTPUTS.items():
        selected = (reference.scenario_id == sid) & (reference.variable == var)
        require(selected.sum() == 1, f"missing or repeated reference {sid} {var}")
        reference.loc[selected, "value"] = value
    scored, _ = split_reference(
        reference, expected_exclusions(base_exclusion_record(), additions)
    )
    predictions = pd.read_csv(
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
    for (sid, var), old_hits in ((LA_SNAP, 54), (NJ_CREDIT, 49)):
        rows = predictions[
            (predictions.scenario_id == sid) & (predictions.variable == var)
        ]
        require(
            len(rows) == BOARD_MODELS
            and (rows.prediction.abs() <= 1).sum() == old_hits
            and not ((rows.prediction - UPGRADED_OUTPUTS[sid, var]).abs() <= 1).any(),
            f"{sid} unexpected hit transition",
        )
    scenarios = read_base("scenarios.csv")
    summary = analyze_no_tools(scored, predictions, scenarios=scenarios)[
        "model_summary"
    ].set_index("model")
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
        == build_failure_modes_payload(scored, predictions, scenarios),
        "failureModes disagree with saved predictions and corrected references",
    )
    require_score_table(country["modelStats"], additions)


def direct_program_stats(
    variable: str, outputs: list[dict], models: set[str], *, binary: bool
) -> dict:
    """Rebuild the dashboard row from raw answers, including unparsed misses.

    Each model has the same grid, so the hit and bounded averages use all
    cells. MAE and MAPE instead average model means over eligible answers.
    """
    from statistics import fmean

    n = len(outputs) * len(models)
    parsed = 0
    exact = 0
    within = {1: 0, 5: 0, 10: 0}
    scores, maes, mapes = [], [], []
    for model in models:
        errors, relative = [], []
        for cells in outputs:
            cell = cells[model]
            truth, answer = cell["groundTruth"], cell["prediction"]
            if answer is None:
                continue
            parsed += 1
            error = abs(answer - truth)
            errors.append(error)
            hit = answer == truth if binary else error <= 1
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
        "mae": fmean(maes),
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
        require(
            any(cells[model]["prediction"] is not None for cells in outputs),
            f"{label}: undefined mae",
        )
        # A single-model program mean is that model's unweighted heatmap
        # rate, including unparsed misses and binary flags.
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
    """Keep the December 6 reference baseline at the same 59-model roster."""
    rows = country.get("programStats", [])
    previous = restored.get("programStats", [])
    require(
        len(rows) == len(previous) == len(base["programStats"]),
        "programStats row count changed",
    )
    old_groups = scored_output_groups(base)
    for got, old, committed in zip(rows, previous, base["programStats"], strict=True):
        variable = committed["variable"]
        outputs = [country["scenarioPredictions"][s][v] for s, v in groups[variable]]
        expected = direct_program_stats(
            variable, outputs, models, binary="accuracy" in committed
        )
        tolerances = {k: 0.0 for k, v in expected.items() if type(v) is float}
        drift = score_drift(got, expected, tolerances)
        if (
            variable not in UPGRADED_VARIABLES
            and old_groups[variable] == groups[variable]
        ):
            drift.extend(score_drift(got, old, tolerances))
        require(not drift, f"programStats {variable} disagrees on {drift}")


def base_restoration_problems(
    scoped: dict,
    live: dict,
    incumbents: set[str],
    reopened: frozenset[str] = frozenset(),
    *,
    decided: frozenset[str] = frozenset(),
    upgraded: frozenset[str] = frozenset(),
    changes: ScoreChanges | None = None,
    additions=(),
    limit: int = 8,
) -> list[str]:
    """Where the release payload is not release 20261206's outside modelStats.

    Review r1, M9. Checks country, scenarios, policyengineBundles, globalWeights
    and referenceExclusions, every incumbent's heatmap row, and every
    incumbent's scenarioPredictions cell against release 20261206.

    Three kinds of case let fields differ, all as case ids (rejudged_cases'
    form):
    - ``reopened``: every annotation field (TEXT_CELL_FIELDS | CLASS_CELL_FIELDS)
    - ``decided`` (outside ``reopened``): CLASS_CELL_FIELDS | {"caseAnnotation"}
    - ``upgraded``: the US engine version, independently scored changes
      for the four approved outputs, and their reference explanations.
    Every other case keeps every field byte-for-byte. At most ``limit``.
    """
    from release_20261006 import CLASS_CELL_FIELDS, TEXT_CELL_FIELDS

    def text(value) -> str:
        return json.dumps(value, allow_nan=False)

    scope_us, base_us = scoped["countries"]["us"], live["countries"]["us"]
    problems = []
    excluded = {spec_key(item): item for item in additions}
    for section in BASE_RESTORED_SECTIONS:
        got, want = scope_us.get(section), base_us.get(section)
        if section == "referenceExclusions" and additions:
            from policybench.analysis import _reference_exclusion_payload

            want = [*want[:-1], *map(_reference_exclusion_payload, additions), want[-1]]
        if section == "policyengineBundles" and upgraded:
            want = {
                **want,
                "us": {
                    **want["us"],
                    "model_version": RELEASE_ENGINE.removeprefix(ENGINE_PREFIX),
                },
            }
        if text(got) != text(want):
            problems.append(f"{section} changed")

    require(
        (not upgraded and changes is None)
        or (upgraded == UPGRADED_CASES and changes is not None),
        "expected the four approved cases and their independent score changes",
    )

    def heatmap(country: dict) -> dict:
        return {
            (row["model"], row["variable"]): row
            for row in country["heatmap"]
            if row["model"] in incumbents
        }

    scope_rows, base_rows = heatmap(scope_us), heatmap(base_us)
    for model, variable in sorted(set(scope_rows) | set(base_rows)):
        got_row = scope_rows.get((model, variable))
        want_row = base_rows.get((model, variable))
        delta = changes.heatmap.get((model, variable), {}) if changes else {}
        if delta and got_row is not None and want_row is not None:
            if score_drift(got_row, want_row, delta):
                problems.append(f"heatmap {model} {variable} disagrees with scorer")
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
        if case in upgraded:
            exempt |= {"referenceExplanation"}
        if (scenario, variable) in excluded and want is not None:
            rule = excluded[scenario, variable]
            want = {
                **want,
                "scored": False,
                "excludedReason": rule["reason_code"],
                "excludedInput": rule["unlisted_input"],
            }
            # The exporter inserts exclusion columns before optional text.
            names = list(want)
            names.remove("excludedReason")
            names.remove("excludedInput")
            pos = names.index("within10pct") + 1
            names[pos:pos] = ["excludedReason", "excludedInput"]
            want = {name: want[name] for name in names}
        if exempt and None not in (got, want):
            got = {k: v for k, v in got.items() if k not in exempt}
            want = {k: v for k, v in want.items() if k not in exempt}
        if changes and case in upgraded and got is not None and want is not None:
            delta = changes.cells.get(key)
            if delta is not None and not score_drift(got, want, delta):
                continue
            problems.append(f"scenarioPredictions {key} disagrees with scorer")
        elif text(got) != text(want):
            problems.append(
                f"scenarioPredictions {scenario} {variable} {model} changed"
            )
    return problems[:limit]


def export_on_base_references(bundle: Path, live: dict) -> dict:
    """release_20261006.export_payload on a scratch copy of the bundle with
    release 20261206's five reference files and reference explanations put back
    (from git at BASE_COMMIT): the upgrade's scope export, proving zero
    incumbent drift on release 20261206's references."""
    import tempfile

    from release_20261006 import EXPORT_INPUTS, export_payload

    with tempfile.TemporaryDirectory(dir=bundle.parent, prefix="base-refs-") as scratch:
        copy_root = Path(scratch) / bundle.name
        for rel in EXPORT_INPUTS:
            (copy_root / rel).parent.mkdir(parents=True, exist_ok=True)
            clone_or_copy(bundle / rel, copy_root / rel)
        for name in REFERENCE_FILES:
            (copy_root / "us" / name).write_bytes(
                base_commit_blob(SNAPSHOT.relative_to(ROOT) / name)
            )
        (copy_root / "annotations" / REFERENCE_EXPLANATIONS.name).write_bytes(
            base_commit_blob(REFERENCE_EXPLANATIONS)
        )
        return export_payload(copy_root, live, require_failure_annotations=False)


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
    """Each new model's board row carries its cost: a finite costUsd above
    zero, since Astra is a paid model whose run gates 2 and 9
    verified spend (review r1, r1-finish-4). PR #273's
    require_published_costs (freeze_snapshot.py) is not on main, so this is
    its check for the new row; the incumbents' rows are release
    20261206's byte for byte (incumbent_drift). Export prints each new row's
    cost beside the spec's gated spend for the lead to compare."""
    import math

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
            and math.isfinite(cost)
            and cost > 0
        ):
            wrong.append(f"{model}: {cost!r}")
    require(
        not wrong,
        f"a new model's row carries no cost (costUsd): {wrong}; every new row "
        "must, as PR #273's require_published_costs would require",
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
    upgraded: frozenset[str] = frozenset(),
) -> dict:
    """Compute and validate every export in a disposable copy of its inputs.

    ``reopened`` names the cases this release re-judged (rejudged_cases),
    ``decided`` the cases it decides (decided_cases), and ``upgraded`` the
    scored outputs moved by the 2026-12-18 engine upgrade (UPGRADED_CASES);
    base_restoration_problems lets their fields differ from the base's as its
    docstring says. All three are empty by default, so a caller that leaves
    them out holds every case to the base."""
    import tempfile

    from release_20261006 import EXPORT_INPUTS

    require_combined_predictions(bundle)
    with tempfile.TemporaryDirectory(prefix="export-gpt63astra-") as scratch:
        working = Path(scratch) / bundle.name
        for relative in EXPORT_INPUTS:
            target = working / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            clone_or_copy(bundle / relative, target)
        payload = _build_payload_in_scratch(
            working,
            live,
            partial=partial,
            early=early,
            reopened=reopened,
            decided=decided,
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
    upgraded: frozenset[str] = frozenset(),
) -> dict:
    """The payload export writes, built from ``bundle``; the one definition.

    export_full_run's US payload must hold all 59 models. For a release, its
    roster must be the base's incumbents plus Astra, Fable 5's
    usage is carried from ``live`` (CARRIED_USAGE), every model is scored on
    RELEASE_SCORED outputs, and every new model's row carries a cost
    (require_new_model_costs). With ``upgraded`` (the 2026-12-18 engine
    upgrade), putting release 20261206's references back reproduces every
    incumbent's modelStats byte for byte (export_on_base_references).
    Independent rescoring fixes every permitted score change, and
    base_restoration_problems holds every unaffected section, heatmap row, and
    cell to release 20261206 byte for byte. Without ``upgraded``, every
    incumbent's modelStats must equal release 20261206 byte for byte.
    """
    from policybench.dashboard_schema import validate_dashboard_payload
    from policybench.full_run_export import export_full_run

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
        scored = {row["model"]: row["n"] for row in stats}
        expected_n = RELEASE_SCORED if upgraded else BASE_SCORED
        require(
            set(scored.values()) == {expected_n},
            f"every model must be scored on {expected_n} outputs: {scored}",
        )
        require_new_model_costs(stats)
        changes = None
        additions = ruled_exclusions() if upgraded else []
        if upgraded:
            restored = export_on_base_references(bundle, live)["countries"]["us"]
            require(
                len(restored["modelStats"]) == BOARD_MODELS
                and {r["model"] for r in restored["modelStats"]} == models,
                "scope export lost a model",
            )
            require_output_grid(restored, base, models, upgraded=False)
            require_output_grid(
                country, restored, models, upgraded=True, additions=additions
            )
            base_drift = incumbent_drift(restored["modelStats"], previous)
            require(
                not base_drift,
                f"with release 20261206's references put back, incumbent "
                f"modelStats drift: {base_drift}",
            )
            groups = scored_output_groups(base)
            # Verify the calculation on December 6 and the restored roster
            # before applying it to the upgraded references.
            for source in (base, restored):
                require_heatmap_rates(source, groups)
            groups = scored_output_groups(country)
            require_heatmap_rates(country, groups)
            require_exact_changes(country, base, restored, groups)
            require_program_stats(country, base, restored, groups, models)
            verify_new_grid(bundle, country, restored, additions)
            del restored
            changes = expected_score_changes()
            by_model = {row["model"]: row for row in stats}
            drift = [
                f"{model}.{field}"
                for model, prev in previous.items()
                for field in score_drift(
                    by_model[model], prev, changes.stats.get(model, {})
                )
            ]
            require(
                not drift, f"incumbent modelStats disagree with scorer: {drift[:8]}"
            )
        else:
            require_output_grid(country, base, models, upgraded=False)
            drift = incumbent_drift(stats, previous)
            require(not drift, f"incumbent modelStats drift: {drift}")
        restored = base_restoration_problems(
            payload,
            live,
            set(previous),
            reopened,
            decided=decided,
            upgraded=upgraded,
            changes=changes,
            additions=additions,
        )
        require(
            not restored,
            f"the payload is not release 20261206's outside modelStats: {restored}",
        )
    errors = validate_dashboard_payload(payload, require_failure_annotations=not early)
    require(not errors, f"payload validation failed: {errors[:8]}")
    if partial:
        payload["stage2Status"] = (
            "PARTIAL — incomplete household cohorts; release gates were skipped"
        )
    return payload


def verify_snapshot_reference_pins(snapshot: Path) -> None:
    """Committed snapshot references equal release 20261206's before the freeze
    and this release's upgraded pins after the freeze."""
    if live_pointer()["tag"] == RELEASE_TAG:
        verify_reference_pins(snapshot, "committed reference")
    else:
        verify_base_reference_pins(snapshot, "committed reference")


def export(args, bundle, live) -> dict:
    """Export into scratch, preserve incumbent statistics, and gate release."""
    require_combined_predictions(bundle)
    if not args.early:
        verify_verdict_inventory(args.stage_dir / "audit")
    rehearsal = args.early or args.partial
    if not rehearsal:
        stage_upgrade(args.stage_dir)
        verify_snapshot_reference_pins(SNAPSHOT)
        verify_reference_pins(bundle / "us", "staged reference")
    # Review r1, M7: export binds these bytes into release-ready.json.
    verify_staged_explanations(bundle, upgraded=not rehearsal)
    if not args.early:
        verify_parse_failure_flags(args.stage_dir)
        verify_new_model_inputs(args.stage_dir)
        verify_no_cache_replays(args.stage_dir)
        # The runs passed the eleven run-folder gates on exactly the files
        # the stage folded.
        verify_run_gate_pins()
        verify_judge_provenance(
            args.stage_dir / "audit" / "cases",
            rejudged_cases(args.stage_dir),
            JUDGE_PROVENANCE,
        )
    outputs = {}
    rehearsal = args.early or args.partial
    reopened = frozenset() if rehearsal else rejudged_cases(args.stage_dir)
    decided = frozenset() if rehearsal else decided_cases()
    upgraded = frozenset() if rehearsal else UPGRADED_CASES
    if not rehearsal:
        # Review r3, Q3 and Q1: the annotation files the decided and the
        # re-opened cases' fields come from.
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
        decided=decided,
        upgraded=upgraded,
    )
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
        destination.write_bytes(contents)
    path.write_text(payload_text(payload))
    # Keep the freeze input identical to the gated payload, including Fable usage.
    clone_or_copy(path, bundle / "data.json")
    ranked = sorted(stats, key=lambda s: (-s["exact"], -s["score"], s["model"]))
    for index, row in enumerate(ranked, 1):
        if row["model"] in MODELS.values():
            print(
                f"{'PARTIAL common cohort' if args.partial else 'STAGED'} "
                f"{row['model']}: exact={row['exact']:.6f}% "
                f"rank={index}/{BOARD_MODELS} n={row['n']}"
            )
    if not args.early:
        pinned = [p for p in (bundle / "annotations").iterdir() if p.is_file()]
        reviewed_on = verify_developer_resolutions(args.stage_dir)["review"][
            "reviewed_on"
        ]
        require(
            reviewed_on <= load_spec()["snapshot_date"],
            "developer review postdates the snapshot",
        )
        pinned += resolution_files(args.stage_dir)
        pinned += [
            bundle / "us" / name for name in (*REFERENCE_FILES, "predictions.csv")
        ]
        pinned += [p for p in (args.stage_dir / "inputs").rglob("*") if p.is_file()]
        pinned += [
            args.stage_dir / "reference-build" / name
            for name in (
                *BUILD_REFERENCE_FILES,
                "final_actions.json",
                REFERENCE_EXPLANATIONS.name,
            )
            if (args.stage_dir / "reference-build" / name).is_file()
        ]
        # The cases the new models re-opened, the listed wording amendments and the
        # seed binding decide what the adjudication and verdict gates allow;
        # stage.json and model-provenance.json hold the prepare-time hashes.
        pinned += [
            path
            for path in (
                args.stage_dir / PROMPT_CHANGES,
                args.stage_dir / AMENDMENTS,
                args.stage_dir / "stage.json",
                args.stage_dir / "model-provenance.json",
            )
            if path.is_file()
        ]
        pinned += [
            p
            for p in (args.stage_dir / "audit").rglob("*")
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
        write_json(
            args.stage_dir / "release-ready.json",
            {
                "release_tag": RELEASE_TAG,
                "base_tag": BASE_TAG,
                "base_sha256": BASE_SHA256,
                "payload_sha256": digest(path),
                "models": BOARD_MODELS,
                "partial": False,
                "files": {
                    str(p.relative_to(args.stage_dir)): digest(p) for p in pinned
                },
                # A repository file, so outside "files", which binds stage files.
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


# --- Engine upgrade, 2026-12-18 ---------------------------------
# Install the committed build and rebuild the four approved explanations.
# Reopen only cases whose prompts change.

CSV_NAME = "reference_outputs.csv"
META_NAME = "reference_outputs.csv.meta.json"
EXCLUSIONS_NAME = "reference_exclusions.json"
# The reference files the 2026-12-18 build wrote and its publication check
# pins by sha256.
BUILD_REFERENCE_FILES = (CSV_NAME, META_NAME, EXCLUSIONS_NAME)
BUILD_REFERENCE_SHA256 = {
    name: RELEASE_REFERENCE_SHA256[name] for name in BUILD_REFERENCE_FILES
}
# The committed copy of that build, which sweep_timing.py check reads.
REFERENCE_BUILD_DIR = REFERENCE_AUDIT / "reference-build"
BUILD_COPY = "reference-build"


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


def verify_base_engine(root: Path | None = None) -> None:
    """The upgraded build's engine is RELEASE_ENGINE, and the project pins it.

    The committed upgrade sidecar's last revision (pinned by
    BUILD_REFERENCE_SHA256) must name RELEASE_ENGINE, and pyproject.toml and
    uv.lock must pin that release (verify_engine_pins).
    """
    root = ROOT if root is None else root
    require_release_pins()
    audit = root / REFERENCE_AUDIT
    for name, pin in {
        "verification/build_receipt.json": BUILD_RECEIPT_SHA256,
        "final_actions.json": UPGRADE_ACTIONS_SHA256,
        "reference-build/reference_traces.json": REFERENCE_TRACES_SHA256,
        "reference-build/computed.csv": COMPUTED_SHA256,
        "scripts/narratives_upgrade.py": UPGRADE_NARRATIVES_SCRIPT_SHA256,
        "hand_corrected_narratives.json": UPGRADE_HAND_NARRATIVES_SHA256,
    }.items():
        path = audit / name
        require(path.is_file() and digest(path) == pin, f"{name} is off its pin")
    receipt = json.loads((audit / "verification/build_receipt.json").read_text())
    require(
        receipt.get("version") == RELEASE_ENGINE.removeprefix(ENGINE_PREFIX)
        and receipt.get("editable") is False
        and receipt.get("imported_from_package") is True
        and type(receipt.get("files_verified")) is int
        and receipt["files_verified"] > 0
        and receipt.get("problems") == [],
        "invalid build receipt",
    )
    meta_path = root / REFERENCE_BUILD_DIR / META_NAME
    require(
        meta_path.is_file() and digest(meta_path) == BUILD_REFERENCE_SHA256[META_NAME],
        f"the committed {REFERENCE_BUILD_DIR / META_NAME} is off its pin",
    )
    revisions = json.loads(meta_path.read_text()).get("revisions") or []
    require(
        revisions[:-1]
        == json.loads(base_commit_blob(SNAPSHOT.relative_to(ROOT) / META_NAME))[
            "revisions"
        ]
        and sum(r.get("kind") == "engine_upgrade" for r in revisions) == 7
        and revisions[-1].get("kind") == "engine_upgrade"
        and revisions[-1].get("previous_engine_version") == BASE_ENGINE,
        "expected the seventh engine upgrade on the December 6 base",
    )
    require(
        revisions[-1].get("engine_version") == RELEASE_ENGINE,
        f"the committed upgrade's last revision is not on {RELEASE_ENGINE}",
    )
    changed = revisions[-1].get("changed", [])
    require(
        isinstance(changed, list)
        and len(changed) == len(UPGRADED_OUTPUTS)
        and {(r["scenario_id"], r["variable"]): r["regenerated"] for r in changed}
        == UPGRADED_OUTPUTS,
        "the committed upgrade disagrees with the four approved outputs",
    )
    rechecked = revisions[-1].get("excluded_outputs_rechecked")
    rechecked_n = len(rechecked) if isinstance(rechecked, list) else rechecked
    require(
        isinstance(rechecked, list) and len(rechecked) == EXCLUSIONS_RECHECKED,
        f"the committed upgrade rechecked {rechecked_n!r} "
        f"exclusions, expected {EXCLUSIONS_RECHECKED}",
    )
    additions = ruled_exclusions(root)
    fields = (
        "scenario_id",
        "variable",
        "reason_code",
        "frozen_value",
        "alternative_value",
        "decided_on",
    )
    expected = [{k: item[k] for k in fields} for item in additions]
    require(
        revisions[-1].get("new_exclusions") == expected
        and revisions[-1].get("provenance", {}).get("decisions_sha256")
        == DECISIONS_SHA256
        and revisions[-1].get("provenance", {}).get("importer_sha256")
        == IMPORTER_SHA256
        and revisions[-1].get("regenerated_exclusions") == [],
        "seventh upgrade disagrees with ruled decisions",
    )
    verify_engine_pins(RELEASE_ENGINE, root=root)


def _atomic_write_bytes(path: Path, blob: bytes) -> None:
    """Write ``blob`` to ``path`` via a unique sibling temp file and os.replace
    so overlapping or interrupted writes never truncate or leave a partial file."""
    import tempfile

    fd, tmp_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".installing"
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(blob)
        os.replace(tmp_path, path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _upgrade_target_hashes() -> dict[str, str]:
    """Files that install-references atomically replaces with the pinned build."""
    return {
        **{
            f"publish/{RUN_NAME}/us/{name}": RELEASE_REFERENCE_SHA256[name]
            for name in UPGRADED_REFERENCE_FILES
        },
        f"publish/{RUN_NAME}/annotations/{REFERENCE_EXPLANATIONS.name}": (
            UPGRADED_EXPLANATIONS_SHA256
        ),
    }


def _verify_install_inputs(stage: Path) -> None:
    """Verify prepared stage inputs before or while resuming install-references.

    Holds every non-upgraded input and model-provenance.json strictly to its
    prepare-time hash, while allowing files that install-references atomically
    replaces to hold either their recorded receipt hash or their target RELEASE_ENGINE
    pin so an interrupted install can resume cleanly.
    """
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
    """Validate that a newer-engine publication comparison CSV covers all 1,984
    outputs of the pinned build, keeps exact arithmetic consistency between
    ``value``, ``reference_value``, ``delta``, and ``same`` on every row, and
    matches every one of the release’s scored references exactly on
    ``expected_engine``."""
    import csv

    import pandas as pd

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
        pinned_map = {k: v for k, v in all_ref_map.items() if k not in excl_keys}
        frame = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    except Exception:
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
        if delta != new_val - ref_val:
            return False
        if (row.same == "True") != (delta == 0.0):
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
    """The 2026-12-18 audit's publication check record agrees with its build.

    The record must name RELEASE_ENGINE (with scored_differ absent when PyPI's
    newest is still RELEASE_ENGINE, or empty []) or a newer engine with
    scored_differ == [], the build's three reference files
    (BUILD_REFERENCE_SHA256), the committed builder (REFERENCE_BUILDER_SHA256),
    and every build file at the committed reference-build/'s bytes.

    With ``checked_on_or_after`` (the spec's snapshot_date, which --finalize
    passes), the record must also come from a check run on or after that day
    of the newest release on PyPI: its engine must equal pypi.newest_at_read,
    and pypi.read_at_utc must be a UTC stamp on or after that day.
    """
    root = ROOT if root is None else root
    audit = root / REFERENCE_AUDIT
    builder = audit / "scripts/build_references_upgrade.py"
    require(
        builder.is_file() and digest(builder) == REFERENCE_BUILDER_SHA256,
        f"the {REFERENCE_AUDIT.name} builder is off its pin",
    )
    require_release_pins()
    timing_path = audit / "verification/sweep_timing.json"
    require(
        timing_path.is_file() and digest(timing_path) == PUBLICATION_CHECK_SHA256,
        "publication timing record is off its pin",
    )
    timing = json.loads(timing_path.read_text())
    record = timing.get("publication_check")
    require(
        isinstance(record, dict) and isinstance(record.get("build_sha256"), dict),
        "sweep_timing.json holds no publication_check record with build hashes",
    )
    recorded = record["build_sha256"]
    checked = ENGINE_PREFIX + str(record.get("engine"))
    build = root / REFERENCE_BUILD_DIR
    same_engine_ok = checked == RELEASE_ENGINE and (
        "scored_differ" not in record or record.get("scored_differ") == []
    )
    output_rel = record.get("output")
    output_sha = record.get("output_sha256")
    sweep = record.get("check_sweep")
    install = sweep.get("engine_install") if isinstance(sweep, dict) else None
    newer_engine_ok = (
        engine_older(RELEASE_ENGINE, checked)
        and record.get("scored_differ") == []
        and record.get("scored_outputs") == RELEASE_SCORED
        and record.get("scored_same") == RELEASE_SCORED
        and type(record.get("outputs")) is int
        and record["outputs"] == BASE_OUTPUTS
        and type(record.get("same")) is int
        and isinstance(output_rel, str)
        and isinstance(output_sha, str)
        and (root / output_rel).is_file()
        and digest(root / output_rel) == output_sha
        and isinstance(sweep, dict)
        and sweep.get("builder_sha256") == REFERENCE_BUILDER_SHA256
        and isinstance(install, dict)
        and install.get("version") == str(record.get("engine"))
        and install.get("editable") is False
        and install.get("imported_from_package") is True
        and install.get("fresh_bytecode_cache") is True
        and type(install.get("files_verified")) is int
        and install["files_verified"] > 0
        and _verify_newer_engine_comparison_csv(
            root / output_rel,
            build,
            str(record.get("engine")),
            record["same"],
        )
    )
    require(
        (same_engine_ok or newer_engine_ok)
        and all(
            recorded.get(name) == BUILD_REFERENCE_SHA256[name]
            for name in BUILD_REFERENCE_FILES
        )
        and recorded.get("computed.csv") == COMPUTED_SHA256
        and recorded.get("builder") == REFERENCE_BUILDER_SHA256
        and all(
            (build / name).is_file() and digest(build / name) == pin
            for name, pin in recorded.items()
            if name != "builder"
        ),
        f"the audit's publication record disagrees with {RELEASE_ENGINE}'s "
        "references, engine or builder, or with the committed reference-build/; "
        "rerun sweep_timing.py check as docs/gpt63astra/design.md says",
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
            "sweep_timing.py check as docs/gpt63astra/design.md says",
        )
    return record


def grounding_lookup(path: Path) -> dict[tuple[str, str], str]:
    """The audit grounding by output, as prepare_audit takes it."""
    import pandas as pd

    grounding = pd.read_csv(path)
    return {
        (str(r.scenario_id), str(r.variable)): str(r.grounding)
        for r in grounding.itertuples()
    }


def expected_upgrade_record() -> dict:
    """The references_installed record stage.json binds for this release."""
    return {
        "audit": str(REFERENCE_AUDIT),
        "engine_version": RELEASE_ENGINE,
        "upgraded_cases": sorted(UPGRADED_CASES),
        "decisions_sha256": DECISIONS_SHA256,
        "sha256": {
            **BUILD_REFERENCE_SHA256,
            "final_actions.json": UPGRADE_ACTIONS_SHA256,
            REFERENCE_EXPLANATIONS.name: UPGRADED_EXPLANATIONS_SHA256,
        },
    }


def build_upgraded_explanations(scratch: Path) -> Path:
    """Deterministically rewrite us_case_reference_explanations.csv from release
    20261206's committed explanations and the pinned 2026-12-18 narratives."""
    audit = ROOT / REFERENCE_AUDIT
    script = audit / "scripts/narratives_upgrade.py"
    hand = audit / "hand_corrected_narratives.json"
    require(
        script.is_file() and digest(script) == UPGRADE_NARRATIVES_SCRIPT_SHA256,
        f"{script.relative_to(ROOT)} is off its pin",
    )
    require(
        hand.is_file() and digest(hand) == UPGRADE_HAND_NARRATIVES_SHA256,
        f"{hand.relative_to(ROOT)} is off its pin",
    )
    base_csv = scratch / "base_explanations.csv"
    base_csv.write_bytes(base_commit_blob(REFERENCE_EXPLANATIONS))
    out_csv = scratch / REFERENCE_EXPLANATIONS.name
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    subprocess.run(
        [
            sys.executable,
            str(script),
            "--references",
            str(ROOT / REFERENCE_BUILD_DIR),
            "--explanations",
            str(base_csv),
            "--hand-corrected",
            str(hand),
            "--out",
            str(out_csv),
        ],
        cwd=ROOT,
        env=env,
        check=True,
    )
    require(
        out_csv.is_file() and digest(out_csv) == UPGRADED_EXPLANATIONS_SHA256,
        f"rebuilt {REFERENCE_EXPLANATIONS.name} does not match pin "
        f"{UPGRADED_EXPLANATIONS_SHA256}",
    )
    return out_csv


def prepare_resolution_history(audit: Path, rebuilt: dict) -> None:
    """Protect all retained judgments before prepare_audit can remove any.

    V2 already set aside NJ. LA is still present unless this installation is
    resuming. A different changed prompt requires a new decision.
    """
    from policybench.audit import _judged_prompt

    cases = audit / "cases"
    ids = {
        case
        for case, obj in rebuilt.items()
        if not obj.to_manifest_row()["parse_failure_only"]
    }
    require(
        RESOLVED_CASES <= ids
        and {p.name for p in cases.iterdir() if p.is_dir()} == ids,
        "the substantive case inventory changed since v2",
    )
    verify_retained_judgments(audit, ids)
    for case in sorted(ids - RESOLVED_CASES):
        path = cases / case
        require(
            _judged_prompt(rebuilt[case], path, (path / "verdict.json").read_bytes())
            is not None,
            f"{case}: additional prompt changed since v2",
        )
    la = cases / resolutions.LA
    require(
        not any((cases / resolutions.NJ).glob("verdict*")),
        "expected the NJ judgment already set aside in v2",
    )
    try:
        resolutions.original(
            resolutions.archive(audit.parent, resolutions.NJ), resolutions.NJ
        )
        if (la / "verdict.json").is_file():
            require(
                not (audit.parent / "rejected-verdicts" / resolutions.LA).exists(),
                "duplicate LA judgment history",
            )
            resolutions.original(la, resolutions.LA)
            set_aside(audit, resolutions.LA, "d4418: superseded by the $288 correction")
        resolutions.original(
            resolutions.archive(audit.parent, resolutions.LA), resolutions.LA
        )
    except (KeyError, OSError, TypeError, ValueError) as error:
        raise SystemExit(f"invalid superseded evidence: {error}") from error


def install_references(args) -> None:
    """Install the committed 2026-12-18 engine upgrade (RELEASE_ENGINE)
    in place on a prepared stage, preserving every unchanged verdict byte for
    byte and re-opening only the cases whose prompts change."""
    import tempfile

    import pandas as pd

    from policybench.audit import (
        build_audit_cases,
        prepare_audit,
        render_case_prompt,
    )

    if hasattr(pd.options, "future") and hasattr(pd.options.future, "infer_string"):
        pd.options.future.infer_string = False

    stage = args.stage_dir
    require(args.grounding is not None, "install-references requires --grounding")
    require(
        digest(args.grounding) == GROUNDING_SHA256,
        "grounding differs from the one the 20260929 audit was rendered with",
    )
    receipt_path = stage / "stage.json"
    require(receipt_path.is_file(), "install-references needs a prepared stage")
    receipt = json.loads(receipt_path.read_text())
    require_release_stage(receipt)
    require("seed" in receipt, "stage.json does not bind the audit seed")
    seed = receipt["seed"]
    verify_seed(seed)
    _verify_install_inputs(stage)
    verify_base_engine()
    verify_publication_record()

    build = ROOT / REFERENCE_BUILD_DIR
    actions = ROOT / REFERENCE_AUDIT / "final_actions.json"
    for name, pin in BUILD_REFERENCE_SHA256.items():
        path = build / name
        require(path.is_file() and digest(path) == pin, f"{path} is off its pin")
    require(
        actions.is_file() and digest(actions) == UPGRADE_ACTIONS_SHA256,
        f"{actions} is off its pin",
    )
    release_exclusion_record()

    bundle = stage / "publish" / RUN_NAME
    audit = stage / "audit"
    with tempfile.TemporaryDirectory(prefix="gpt63astra-narratives-") as scratch:
        explanations_path = build_upgraded_explanations(Path(scratch))
        explanations_bytes = explanations_path.read_bytes()

    sources = {name: (build / name).read_bytes() for name in BUILD_REFERENCE_FILES}
    sources["final_actions.json"] = actions.read_bytes()
    sources[REFERENCE_EXPLANATIONS.name] = explanations_bytes

    copy_dir = stage / BUILD_COPY
    copy_dir.mkdir(exist_ok=True)
    for name, blob in sources.items():
        _atomic_write_bytes(copy_dir / name, blob)
    for target in (stage / "scoring", bundle / "us"):
        for name in UPGRADED_REFERENCE_FILES:
            _atomic_write_bytes(target / name, sources[name])
    (bundle / "annotations").mkdir(exist_ok=True)
    _atomic_write_bytes(
        bundle / "annotations" / REFERENCE_EXPLANATIONS.name,
        explanations_bytes,
    )

    for name in UPGRADED_REFERENCE_FILES:
        receipt["files"][f"publish/{RUN_NAME}/us/{name}"] = RELEASE_REFERENCE_SHA256[
            name
        ]
    exp_key = f"publish/{RUN_NAME}/annotations/{REFERENCE_EXPLANATIONS.name}"
    receipt["files"][exp_key] = UPGRADED_EXPLANATIONS_SHA256

    # Compute each upgraded case's rebuilt prompt hash in memory BEFORE
    # prepare_audit runs so stale verdicts are archived into rejected-verdicts/
    # via set_aside rather than deleted by prepare_audit._drop_verdict, while
    # already-upgraded verdicts whose prompt_sha256 matches stay untouched.
    lookup = grounding_lookup(args.grounding)
    rebuilt_cases = {
        case_obj.case_id: case_obj
        for case_obj in build_audit_cases(
            bundle / "us",
            grounding_lookup=lookup,
            prediction_reader=load_combined_predictions,
        )
    }
    prepare_resolution_history(audit, rebuilt_cases)
    upgraded_prompts: dict[str, str] = {}
    for case in sorted(UPGRADED_CASES):
        require(
            case in rebuilt_cases,
            f"upgraded case {case} missing from rebuilt audit cases",
        )
        prompt_bytes = render_case_prompt(
            rebuilt_cases[case], template_version=JUDGE_TEMPLATE_VERSION
        ).encode("utf-8")
        prompt_sha = hashlib.sha256(prompt_bytes).hexdigest()
        upgraded_prompts[case] = prompt_sha

    prepare_audit(
        bundle / "us",
        audit,
        grounding_lookup=lookup,
        template_version=JUDGE_TEMPLATE_VERSION,
        prediction_reader=load_combined_predictions,
    )
    for case, expected_sha in upgraded_prompts.items():
        prompt_path = audit / "cases" / case / "prompt.md"
        require(
            prompt_path.is_file() and digest(prompt_path) == expected_sha,
            f"upgraded case {case} prompt.md disagrees with its rebuilt hash",
        )

    seeded = {case: item["prompt_sha256"] for case, item in seed.items()}
    changes = check_prompt_changes(audit, seeded)
    write_json(
        stage / PROMPT_CHANGES,
        {key: sorted(value) for key, value in changes.items()},
    )
    verify_resolution_inventory(changes)
    manifest = {case: obj.to_manifest_row() for case, obj in rebuilt_cases.items()}
    candidate = resolutions.candidate(audit, manifest)
    _atomic_write_bytes(audit / resolutions.CANDIDATE, resolutions.encode(candidate))
    receipt["files"][f"audit/{resolutions.CANDIDATE}"] = digest(
        audit / resolutions.CANDIDATE
    )
    verify_prompt_changes(stage, seed)
    pending = validate_verdicts(audit, seed=seed, installing=True)
    require(not pending, f"missing or invalid retained judgments: {pending[:8]}")
    write_json(stage / "pending.json", pending)

    # Record references_installed only after prompts are rebuilt and stale
    # verdicts quarantined, binding the rebuilt upgraded prompt hashes.
    upgrade_record = {
        **expected_upgrade_record(),
        "upgraded_prompt_sha256": upgraded_prompts,
    }
    receipt["references_installed"] = upgrade_record
    pending_receipt = receipt_path.with_name("stage.json.installing")
    try:
        write_json(pending_receipt, receipt)
        os.replace(pending_receipt, receipt_path)
    finally:
        pending_receipt.unlink(missing_ok=True)

    print(
        f"Installed {RELEASE_ENGINE} into {stage}: {len(changes['kept'])} kept, "
        f"{len(changes['changed'])} changed, {len(changes['added'])} new; "
        "96 retained Astra judgments and two resolutions requiring independent "
        f"review of {audit / resolutions.CANDIDATE}"
    )


def stage_upgrade(stage: Path) -> dict:
    """Require the pinned 2026-12-18 engine upgrade to be installed in ``stage``.

    Verifies stage.json's references_installed record, every retained copy
    under stage/reference-build/, every upgraded case's rebuilt prompt hash,
    the committed engine pins (verify_base_engine) and the 2026-12-18 audit's
    publication record (verify_publication_record).
    """
    path = stage / "stage.json"
    require(path.is_file(), "stage lacks stage.json; run --step prepare")
    receipt = json.loads(path.read_text())
    expected = expected_upgrade_record()
    installed = receipt.get("references_installed")
    require(
        isinstance(installed, dict)
        and {k: v for k, v in installed.items() if k != "upgraded_prompt_sha256"}
        == expected,
        f"the stage does not record the pinned {RELEASE_ENGINE} reference "
        "build; run --step install-references",
    )
    bound_prompts = installed.get("upgraded_prompt_sha256")
    require(
        isinstance(bound_prompts, dict)
        and sorted(bound_prompts) == sorted(UPGRADED_CASES),
        "stage.json's references_installed does not bind the rebuilt upgraded "
        "case prompts; run --step install-references",
    )
    audit = stage / "audit"
    for case, expected_prompt_sha in bound_prompts.items():
        prompt_path = audit / "cases" / case / "prompt.md"
        require(
            isinstance(expected_prompt_sha, str)
            and prompt_path.is_file()
            and digest(prompt_path) == expected_prompt_sha,
            f"upgraded case {case}'s prompt.md is missing or off its bound "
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
    require(
        (audit / resolutions.CANDIDATE).is_file()
        and receipt["files"].get(f"audit/{resolutions.CANDIDATE}")
        == digest(audit / resolutions.CANDIDATE),
        "missing or altered developer resolutions from install-references",
    )
    verify_base_engine()
    verify_publication_record()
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
    parser.add_argument("--review", type=Path, help="Independent approval JSON")
    parser.add_argument("--grounding", type=Path)
    parser.add_argument(
        "--early", action="store_true", help="fold and export without paid judging"
    )
    parser.add_argument(
        "--partial",
        action="store_true",
        help="scratch-only cohort rehearsal; requires --early",
    )
    parser.add_argument(
        "--step",
        choices=(
            "run-gates",
            "pin-inputs",
            "prepare",
            "install-references",
            "review-resolutions",
            "bind-seed",
            "judge",
            "adjudicate",
            "provenance",
            "triage",
            "export",
        ),
        default="prepare",
        help=f"run-gates writes the run folders' gate record to {RUN_GATES_PATH} "
        "(no stage); pin-inputs writes the finished runs' file hashes to "
        f"{INPUT_PINS_PATH} (no stage); install-references installs the "
        f"committed {RELEASE_ENGINE} build into a prepared stage; bind-seed, "
        "before prepare, checks the audit seed (and --grounding) against their "
        "pins and writes nothing, and on a stage prepared before prepare bound "
        "the seed, binds it",
    )
    args = parser.parse_args(argv)
    if args.partial and not args.early:
        parser.error("--partial requires --early")
    if args.early and args.step != "prepare":
        parser.error("--early only applies to prepare")
    if args.step in ("prepare", "pin-inputs", "run-gates") and not args.runs_root:
        parser.error(f"{args.step} requires --runs-root")
    if (args.step == "review-resolutions") != (args.review is not None):
        parser.error("--review is required only for review-resolutions")
    if args.step == "install-references" and not args.grounding:
        parser.error("install-references requires --grounding")
    if args.step not in ("pin-inputs", "run-gates"):
        if args.stage_dir is None:
            parser.error(f"{args.step} requires --stage-dir")
        args.stage_dir = args.stage_dir.resolve()
    return args


def export_stage(args, bundle: Path) -> None:
    """Validate CLI triage and export together before promoting their outputs."""
    import tempfile

    stage = args.stage_dir
    with tempfile.TemporaryDirectory(
        prefix="export-stage-gpt63astra-", dir=stage.parent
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


def main(argv=None) -> None:
    args = parse_args(argv)
    if args.step == "run-gates":
        write_run_gates(args)
        return
    if args.step == "pin-inputs":
        pin_inputs(args)
        return
    sources = [SNAPSHOT, ANNOTATIONS, args.base_predictions, args.base_payload]
    sources += [p for p in (args.audit_seed, args.grounding) if p is not None]
    if args.runs_root is not None:
        # --runs-root may be results/local itself, also the parent of the stage.
        sources.append(args.runs_root / Path(RUN_PATH).parts[0])
    if args.step != "bind-seed" or (args.stage_dir / "stage.json").exists():
        require_release_pins()
    if args.step == "judge":
        judge(args, None)
    validate_stage_path(args.stage_dir, sources)
    stage = args.stage_dir
    bundle = stage / "publish" / RUN_NAME
    receipt_path = stage / "stage.json"
    if args.step == "bind-seed" and not receipt_path.exists():
        check_seed(args)
        return
    if args.step == "prepare":
        if not args.partial:
            verify_base_engine()
            verify_publication_record()
        runs = discover_new_models(args.runs_root)
        # The eleven run-folder gates pass again on these folders, and their
        # record is the one committed at HEAD.
        verify_run_gates(args.runs_root)
        print("All copied run states qualify; resolving 20261206 base", flush=True)
        base, reference, live = resolve_base(args)
        print("Base verified; folding copied additions", flush=True)
        stage.mkdir(parents=True, exist_ok=True)
        require(
            not receipt_path.exists(),
            "stage already prepared; use a fresh stage-dir "
            "or resume judge/triage/export",
        )
        bundle, frames = prepare_inputs(args, runs, base, reference)
        verify_staged_explanations(bundle, upgraded=False)
        if args.partial:
            partial_scores(args, base, reference, frames)
        seed = None
        if args.early:
            if not args.partial:
                write_json(receipt_path, {"early": True, "partial": False, "files": {}})
            export(args, bundle, live)
        else:
            seed = prepare_cases(args, bundle)
        inputs = [p for p in (stage / "inputs").rglob("*") if p.is_file()]
        inputs += [
            bundle / "us" / name for name in (*REFERENCE_FILES, "predictions.csv")
        ]
        receipt = {
            "partial": args.partial,
            "early": args.early,
            "base_tag": BASE_TAG,
            "base_commit": BASE_COMMIT,
            "files": {str(p.relative_to(stage)): digest(p) for p in inputs},
        }
        if seed is not None:
            receipt["seed"] = seed
        write_json(receipt_path, receipt)
    else:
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
                    digest(stage / name) == expected,
                    f"staged input changed: {name}; prepare a new stage",
                )
            # Review r1, M7: stage.json names every input prepare staged, and the
            # prepare-time hashes in it and in model-provenance.json hold.
            verify_prepared_inputs(stage)
        if args.step != "export":
            (stage / "release-ready.json").unlink(missing_ok=True)
        # A stage that records finish_fable52's exclusion install came from
        # another driver.
        require(
            "exclusions_installed" not in receipt,
            "separate exclusion installs are incompatible with the pinned "
            "reference build",
        )
        if args.step == "install-references":
            install_references(args)
            return
        if args.step != "bind-seed":
            stage_upgrade(stage)
        # Review r1, M7: at every later step the scoring source and the bundle
        # keep their code-held pins: the 2026-12-18 upgraded references and
        # explanations.
        verify_reference_pins(stage / "scoring", "staged scoring")
        verify_reference_pins(bundle / "us", "staged reference")
        verify_staged_explanations(bundle)
        if args.step == "bind-seed":
            bind_seed(args)
        elif args.step == "review-resolutions":
            review_resolutions(args)
        elif args.step == "adjudicate":
            adjudicate(args)
        elif args.step == "provenance":
            write_judge_provenance(args)
        elif args.step == "triage":
            triage(args, bundle)
        else:
            export_stage(args, bundle)


if __name__ == "__main__":
    main()
