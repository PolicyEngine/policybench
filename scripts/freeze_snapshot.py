"""Refreeze the manuscript snapshot from a completed full run.

This rebuilds ``paper/snapshot/<SNAPSHOT_DIR_NAME>/`` and its ``manifest.json``
from a finished run under ``results/``. It is deterministic and idempotent:
re-running it on the same source run produces byte-identical frozen artifacts
and the same manifest hashes.

The June 2026 refresh is US-only (Microcosm dataset, policyengine.py 4.16.1).
There is no UK leg in this refresh, so all UK artifacts are removed.

What it freezes (all paths relative to the repo root):

* ``paper/snapshot/<dir>/runs/<label>/`` — compact copies of the run:
  ``data.json.gz`` (extracted from the byte-pinned published dashboard and
  stored as a deterministic gzip: the plain export passed GitHub's 100 MB
  file limit at 40 models),
  ``predictions.csv.gz`` (deterministic gzip of the run's
  ``predictions.csv``), ``scenarios.csv`` (+ ``.meta.json``),
  ``reference_outputs.csv`` (+ ``.meta.json``), and ``analysis/`` CSVs
  (``metrics``, ``summary_by_model``, ``summary_by_variable``,
  ``usage_summary``, ``report.md``, and the legacy
  ``impact_summary_by_model.csv``).
* ``paper/snapshot/<dir>/us_*.csv`` — committed snapshot artifacts.
* ``paper/snapshot/<dir>/model_serving_config.json`` — the roster's serving
  treatments, using supervised-run fingerprints where available and the
  current registry otherwise.
* ``annotations/<run>/`` — frozen developer audit annotations the snapshot
  tests read: ``us_audit_row_annotations.csv`` (row-level),
  ``us_case_notes.csv`` (case-level), and
  ``us_case_reference_explanations.csv`` (reference narratives).
* ``paper/snapshot/<dir>/manifest.json`` — the full manifest.
* ``app/src/paperSnapshot.json`` — what the /paper page shows about the
  embedded manuscript (snapshot date, response window, and ``?v=`` keys taken
  from the rendered files' hashes), written from the manifest here and by
  ``--rendered-only``.

Run from the repo root::

    .venv/bin/python scripts/freeze_snapshot.py
"""

from __future__ import annotations

import csv
import errno
import gzip
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd

from policybench.adjudications import (
    NO_VERDICT_KEYS,
    AdjudicationError,
    excluded_case_keys,
    judge_ever_flagged,
    load_adjudications,
    unresolved_suspect_cases,
    verified_exclusion_keys,
    verify_adjudications_applied,
    verify_annotation_csv_bytes,
)
from policybench.analysis import (
    accepted_readings_in_run,
    refuse_reasoning_effort_override,
    render_markdown_report,
    score_single_prediction,
)
from policybench.full_run_export import reference_policyengine_bundles
from policybench.paper_results import (
    otherwise_set_references,
    payload_readings,
    reference_source_phrase,
    run_readings,
    whole_dollar_references,
)
from policybench.publish_dashboard import load_dashboard_json
from policybench.reference_exclusions import (
    ENGINE_DEFECT,
    LATER_LAW,
    UNLISTED_INPUT,
    exclusion_basis,
    exclusion_keys,
    load_reference_exclusions,
    read_reference_csv,
    scored_reference_for,
    verify_exclusions_against_reference,
)
from policybench.reference_readings import AcceptedReadings
from policybench.reference_record import (
    BUILDER_SCRIPT,
    WHOLE_DOLLARS_CAUSE,
    builder_folder,
    builder_note,
    exclusion_summary_note,
    exclusions_by_basis,
    exclusions_by_reason,
)
from policybench.saved_csv import read_csv
from policybench.snapshot_payload import (
    PAYLOAD_NAME,
    read_run_payload,
    write_run_payload,
)
from policybench.spec import net_income_sign_for_output

# ---------------------------------------------------------------------------
# Configuration for the September 2026 US-only Microcosm refresh (42-model
# board, September 22 references: regenerated under the publication rules).
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[1]

SNAPSHOT_DIR_NAME = "20260501"  # Stable id; reused across refreshes.
SNAPSHOT_DATE = "2026-09-22"
# A release driver with reviewed corrections supplies their bound provenance.
# It is kept separate from the count and evidence for judge-produced verdicts.
DEVELOPER_RESOLUTIONS: dict | None = None
# The response window runs from the first wave to the last answer. The first
# waves' rows carry no request timestamps, so the start is the run label's date
# (us_full_run_20260612); the end is derived from the predictions
# (model_response_window), never taken from the release date.
MODEL_RESPONSE_START = "2026-06-12"
# A driver may name the window it expects; the freeze refuses unless the
# predictions give the same one. None names no window.
MODEL_RESPONSE_DATE: str | None = None

RUN_LABEL = "us_full_run_20260612_policyengine_4_16_1_populace"
# Completed runs live under the main clone's gitignored results/local. A
# refreeze may run from that clone or from a worktree beside it.
_MAIN_CLONE = next(
    (
        candidate
        for candidate in (ROOT, (ROOT / "../../policybench").resolve())
        if (candidate / "results" / "local").is_dir()
    ),
    ROOT,
)
SOURCE_RUN = (_MAIN_CLONE / "results/local/adds202609/publish" / RUN_LABEL).resolve()
SOURCE_US = SOURCE_RUN / "us"
SOURCE_ANNOTATIONS = SOURCE_RUN / "annotations"

# The publication driver adds release metadata after exporting SOURCE_RUN. This
# is the exact payload uploaded as dashboard-data-20260922c (the 42-model board:
# the 39-model dashboard-data-20260905c board plus Claude Opus 5.5, GPT-6 Sol and
# GPT-6 Luna, on the September 22 references: references regenerated under the
# publication rules, and outputs excluded from scoring for every model, per
# reference_exclusions.json). Superseded tags: 20260922b (the same board and
# predictions while r33's fix was open: scenario_045 SNAP excluded for the child
# support defect r33, 53 exclusions, 1,931 scored outputs); 20260922 (before
# r33 was found: scenario_045 SNAP scored at $288, 52 exclusions, 1,932 scored
# outputs); 20260905c (39
# models, v1.1 references, eleven exclusions); 20260905 carried the judge's
# prompt_ambiguity verdict before adjudication; 20260905b scored all 1,984
# outputs.
PUBLISHED_DASHBOARD_SOURCE = SOURCE_RUN.parents[1] / "data-board42.json"
PUBLISHED_DASHBOARD_ARTIFACT = {
    "tag": "dashboard-data-20260922c",
    "asset": "dashboard-data.json",
    "url": (
        "https://github.com/PolicyEngine/policybench/releases/download/"
        "dashboard-data-20260922c/dashboard-data.json"
    ),
    "sha256": "01e7e72b3a6bdd2d3178ba32625ff769d5b81dc07541af6ea8da2c852774ddcc",
    "bytes": 116_100_222,
}

SNAPSHOT_DIR = ROOT / "paper" / "snapshot" / SNAPSHOT_DIR_NAME
RUN_DEST = SNAPSHOT_DIR / "runs" / RUN_LABEL
ANNOTATIONS_DEST = ROOT / "annotations" / RUN_LABEL
# Developer adjudications of non-final judge verdicts, committed beside the CSVs.
ADJUDICATIONS_NAME = "us_adjudications.json"
# Outputs removed from scoring for every model (policybench.reference_exclusions).
EXCLUSIONS_NAME = "reference_exclusions.json"
# The households scored under more than one reading (policybench.reference_readings).
READINGS_NAME = "reference_readings.json"
# The publish bundle omits this immutable reference-generation sidecar. Reuse
# the committed copy after checking the manifest's CSV and sidecar pins.
REFERENCE_META_SOURCE = RUN_DEST / "reference_outputs.csv.meta.json"
# An in-process release driver may bind a verified replacement build before
# freezing it. None retains the committed manifest's reference pins.
REFERENCE_PINS: dict[str, str] | None = None

# Supervised-run state is the strongest available evidence for the treatment a
# board row actually received. Older supervisor state files predate treatment
# fingerprints; those rows honestly remain registry-backed until rerun.
RUN_STATE_EVIDENCE = {
    "claude-opus-5.5": "results/local/adds202609/opus55/run/run_state.json",
    "gpt-6-sol": "results/local/adds202609/gpt6sol/run/run_state.json",
    "gpt-6-luna": "results/local/adds202609/gpt6luna/run/run_state.json",
    "claude-fable-5.1": "results/local/fable51/run/run_state.json",
    "gpt-6-astra": "results/local/newmodels/astra/run/run_state.json",
    "gemini-3.8-flash": "results/local/newmodels/gemini38flash/run/run_state.json",
    "gemini-3.5-flash-lite": (
        "results/local/newmodels/gemini35flashlite/run/run_state.json"
    ),
    "glm-5.3": "results/local/newmodels/glm53/run/run_state.json",
    "deepseek-v4-pro-0813": "results/local/newmodels/dsv4pro0813/run/run_state.json",
    "deepseek-v4-flash-0731": (
        "results/local/newmodels/dsv4flash0731/run/run_state.json"
    ),
    "kimi-k3": "results/local/kimik3/run/run_state.json",
    "qwen3.8-max": "results/local/qwen38/run/run_state.json",
    "ox-alpha": "results/local/oxalpha/run/run_state.json",
    "inkling": "results/local/inkling/run/run_state.json",
    "grok-4.5": "results/local/grok45/run/run_state.json",
    "grok-4.6": "results/local/grok46/run/run_state.json",
    "gemini-3.6-flash": "results/local/gemini36flash/run/run_state.json",
    "gemini-3.7-flash": "results/local/gemini37/run/run_state.json",
    "claude-opus-5": "results/local/opus5/run/run_state.json",
    "kimi-k2.6": "results/local/kimi_supervised/run_state.json",
}

# The unified failure-audit tree (main clone, gitignored): one case directory
# per (country, scenario, output) with the judge's verdict.json. Cases judged
# through the Claude Code runner carry a verdict.meta.json provenance sidecar;
# cases judged through the Codex runner carry the CLI's codex.log header.
AUDIT_CASES_DIR = _MAIN_CLONE / "results/local/unified_audit/audit/cases"
JUDGE_RUNNERS = {
    "claude": "Claude Code CLI (scripts/run_audit_claude.sh)",
    "codex": "Codex CLI (scripts/run_audit_codex.sh)",
    # Native Claude Code Workflow subagents, one per case, returning the audit
    # schema as structured output; the sidecar carries the same fields the
    # CLI runner writes (results/local/adds202609/judge_stages.py).
    "workflow": (
        "Claude Code Workflow subagents (results/local/adds202609/judge_stages.py)"
    ),
    # One case (scenario_020 federal tax, re-judged after its reference reverted)
    # was judged in the Claude Code session running the add, because Workflow
    # subagents and Subfleet Claude lanes had no capacity; its sidecar says so.
    "session": ("Claude Code main session (results/local/adds202609/judge_stages.py)"),
}


def verdict_provenance(case_dir: Path) -> dict | None:
    """The ``verdict.meta.json`` sidecar for a case, if it describes the
    case's current ``verdict.json``.

    Both runners write the sidecar with the verdict's sha256. A sidecar whose
    hash does not match (or that predates the hash field) belongs to an
    earlier verdict, most likely one the other runner has since replaced, and
    is ignored so a re-judged case cannot keep stale provenance.
    """
    meta_path = case_dir / "verdict.meta.json"
    verdict_path = case_dir / "verdict.json"
    if not meta_path.is_file() or not verdict_path.is_file():
        return None
    meta = json.loads(meta_path.read_text())
    if meta.get("verdict_sha256") != sha256_file(verdict_path):
        return None
    return meta


# A codex.log may stand in for a missing sidecar only when it was written
# alongside the current verdict: the Codex runner writes the log and, on
# success, the verdict within the same call.
LOG_FALLBACK_TOLERANCE_SECONDS = 600.0


def codex_log_describes_verdict(
    case_dir: Path, tolerance: float = LOG_FALLBACK_TOLERANCE_SECONDS
) -> bool:
    """Whether ``codex.log`` is evidence about the case's current verdict.

    Only when no sidecar exists at all (the Claude runner always wrote one, so
    a sidecar-less verdict can only come from the Codex runner) and the log's
    modification time sits within ``tolerance`` seconds of the verdict's. A
    log left beside a later verdict from the other runner, or one hours older
    than the verdict, describes an earlier attempt and proves nothing.
    """
    codex_log = case_dir / "codex.log"
    verdict_path = case_dir / "verdict.json"
    if not codex_log.is_file() or not verdict_path.is_file():
        return False
    if (case_dir / "verdict.meta.json").is_file():
        return False
    return abs(codex_log.stat().st_mtime - verdict_path.stat().st_mtime) <= tolerance


def audit_judge_provenance(
    cases_dir: Path = AUDIT_CASES_DIR,
    log_tolerance: float = LOG_FALLBACK_TOLERANCE_SECONDS,
    *,
    case_ids: tuple[str, ...] | None = None,
) -> dict:
    """Tally which judge model produced each case verdict in the audit tree.

    Each runner writes a ``verdict.meta.json`` sidecar bound to its verdict by
    sha256 (the model requested and the model the CLI reported); only a
    sidecar that matches the case's current verdict counts. A case with no
    sidecar at all whose ``codex.log`` was written alongside the verdict is
    read from the log's ``model:`` line. Anything else, including a stale or
    hash-less sidecar beside an unrelated log, is counted under ``unknown``
    so the manifest cannot silently claim provenance it does not have.

    A release driver may provide its validated, receipt-bound manifest case
    IDs. The default retains the historical whole-tree tally unchanged.
    """
    if not cases_dir.is_dir():
        raise SystemExit(f"Audit case tree not found: {cases_dir}")
    by_judge: dict[str, dict] = {}
    judged = 0
    directories = (
        sorted(cases_dir.iterdir())
        if case_ids is None
        else [cases_dir / case for case in sorted(case_ids)]
    )
    for case_dir in directories:
        if not (case_dir / "verdict.json").is_file():
            continue
        judged += 1
        codex_log = case_dir / "codex.log"
        meta = verdict_provenance(case_dir)
        if meta is not None:
            judge = meta["judge_model_requested"]
            reported = meta.get("judge_model_reported") or []
            if judge in {"opus", "claude-opus-5"} and "claude-opus-5" in reported:
                judge = "claude-opus-5"
            if judge == "default" and len(reported) == 1:
                judge = reported[0]
            runner_text = str(meta.get("judge_runner", ""))
            runner_key = (
                "codex"
                if "run_audit_codex" in runner_text
                else "workflow"
                if "Workflow" in runner_text
                else "session"
                if "main session" in runner_text
                else "claude"
            )
            runner = JUDGE_RUNNERS[runner_key]
            day = str(meta.get("judged_at_utc", ""))[:10]
        elif codex_log_describes_verdict(case_dir, log_tolerance):
            match = re.search(r"^model: (\S+)$", codex_log.read_text(), re.M)
            judge = match.group(1) if match else "unknown"
            runner = JUDGE_RUNNERS["codex"]
            day = ""
        else:
            judge, runner, day = "unknown", "unknown", ""
        entry = by_judge.setdefault(
            judge,
            {"runner": runner, "runners": {runner}, "cases": 0, "judged_on_utc": []},
        )
        entry["runners"].add(runner)
        entry["cases"] += 1
        if day and day not in entry["judged_on_utc"]:
            entry["judged_on_utc"].append(day)
    for entry in by_judge.values():
        entry["judged_on_utc"].sort()
        # One judge model can be served by more than one runner (the Opus 5.5
        # add split its sweep between the CLI runner and Workflow subagents);
        # the field stays a string so the manifest shape does not change.
        entry["runner"] = " and ".join(sorted(entry.pop("runners")))
    return {
        "cases_judged": judged,
        "by_judge": dict(sorted(by_judge.items())),
        "note": (
            "Judge model per case: the verdict.meta.json sidecar bound to the "
            "case's verdict by sha256 (either runner), else, for a case with no "
            "sidecar, the codex.log model header when the log was written "
            "alongside the verdict (Codex runner before it wrote sidecars). "
            "Verdicts classify misses after scoring and change no score. Every "
            "judge model is also a board row."
        ),
    }


def reference_exclusions_block() -> dict:
    """Check every exclusion against its adjudication or verified grid evidence."""
    exclusions = load_reference_exclusions(RUN_DEST / EXCLUSIONS_NAME)
    path = ANNOTATIONS_DEST / ADJUDICATIONS_NAME
    excluded = exclusion_keys(exclusions)
    adjudicated = excluded_case_keys(load_adjudications(path))
    record = json.loads(path.read_text()) if path.exists() else {}
    if excluded & NO_VERDICT_KEYS or "exclusion_decisions" in record:
        try:
            adjudicated = verified_exclusion_keys(record, RUN_DEST, AUDIT_CASES_DIR)
        except AdjudicationError as exc:
            raise SystemExit(
                f"Exclusions and their grid evidence disagree: {exc}"
            ) from exc
    if excluded != adjudicated:
        raise SystemExit(
            "reference_exclusions.json and us_adjudications.json disagree on the "
            f"excluded outputs: only in exclusions {sorted(excluded - adjudicated)}, "
            f"only in adjudications {sorted(adjudicated - excluded)}"
        )
    reference = read_reference_csv(RUN_DEST / "reference_outputs.csv", exclusions)
    verify_exclusions_against_reference(reference, exclusions)
    name = EXCLUSIONS_NAME if exclusions else None
    scored = int(len(reference) - len(exclusions))
    if described_by_a_past_release():
        return past_exclusions_block(exclusions, name, scored)
    by_basis = exclusions_by_basis(exclusions)
    return {
        "file": name,
        "outputs": len(exclusions),
        "by_reason": exclusions_by_reason(exclusions),
        "by_unlisted_input": by_basis[UNLISTED_INPUT],
        "by_engine_defect_root_cause": by_basis[ENGINE_DEFECT],
        "by_later_law_root_cause": by_basis[LATER_LAW],
        "scored_outputs_per_model": scored,
        "note": exclusion_summary_note(exclusions),
    }


def reference_readings_block() -> dict:
    """The manifest's entry for the outputs with several accepted answers, empty
    where every output has one."""
    entries = run_readings(RUN_DEST)
    if not entries:
        return {}
    return {
        "reference_readings": {
            "file": READINGS_NAME,
            "households": len(entries),
            "outputs": sum(len(entry["outputs"]) for entry in entries),
            "note": (
                "Scored outputs that accept several answers, with the answer under "
                "each listed reading. Each model is scored on the one set of answers "
                "for a household that gives it the highest weighted exact-match rate "
                "there. "
                "reference_outputs.csv holds each output's first answer."
            ),
        }
    }


def references_beside_the_engines() -> tuple[int, int]:
    """How many scored references a ruling took from the whole dollars that the
    question shows, and how many it set to another value than the engine's for another
    reason."""
    sidecar = json.loads(REFERENCE_META_SOURCE.read_text())
    excluded = exclusion_keys(load_reference_exclusions(RUN_DEST / EXCLUSIONS_NAME))
    revisions = sidecar.get("revisions", [])
    return (
        len(whole_dollar_references(revisions, excluded)),
        len(otherwise_set_references(revisions, excluded)),
    )


def reference_source(engine: str) -> str:
    """Where the scored references come from, up to the name of the engine call: the
    paper's own words where some aren't from the engine's run, and otherwise the words
    every earlier manifest has."""
    whole_dollars, other = references_beside_the_engines()
    if not (whole_dollars or other):
        return "computes each scored reference output with"
    return reference_source_phrase(other, engine, whole_dollars)


def reference_answer_notes() -> list[str]:
    """What the reproducibility notes say of the scored answers that are not one value
    of the engine's own run: where to find those that a ruling worked out from the
    question's whole dollars or set to another value for another reason, each with its
    basis, and the outputs that accept several. Empty where there are none of these."""
    notes = []
    whole_dollars, other = references_beside_the_engines()
    if whole_dollars:
        reference, entry, gives = (
            ("reference", "entry", "the same amount")
            if whole_dollars == 1
            else ("references", "entries", "the same amounts")
        )
        notes.append(
            f"The reference sidecar names the scored {reference} worked out from the "
            f"question's whole dollars: its changed {entry} whose cause is "
            f"{WHOLE_DOLLARS_CAUSE!r}. The engine gives {gives}, to within half a "
            "cent, from the same whole dollars. The engine_value there is from its own "
            "run, on the household data with its cents. The basis says what else "
            "changed, if anything did."
        )
    if other:
        reference, entry, its = (
            ("reference that differs", "entry", "Its")
            if other == 1
            else ("references that differ", "entries", "Each one's")
        )
        notes.append(
            f"The reference sidecar names the scored {reference} from the engine's "
            f"value for another reason: its changed {entry} with an engine_value"
            f"{', and another cause than the whole dollars' if whole_dollars else ''}. "
            f"{its} basis gives the reason."
        )
    block = reference_readings_block().get("reference_readings")
    if block:
        households = "household" if block["households"] == 1 else "households"
        outputs, accept = (
            ("scored output", "accepts")
            if block["outputs"] == 1
            else ("scored outputs", "accept")
        )
        notes.append(
            f"{block['outputs']:,} {outputs} in {block['households']:,} {households} "
            f"{accept} several answers; the run's {READINGS_NAME} lists them."
        )
    return notes


def described_by_a_past_release() -> bool:
    """Whether the frozen references are a past release's: their sidecar's last
    engine upgrade was built in a folder of UPGRADE_BUILDERS, or by the earlier
    upgrade, or they have no engine upgrade. Those releases published the exclusion
    record under past_exclusions_block, and freeze again as they were."""
    sidecar = RUN_DEST / "reference_outputs.csv.meta.json"
    if not sidecar.exists():
        return True
    notes = [
        revision.get("builder")
        for revision in json.loads(sidecar.read_text()).get("revisions", [])
        if revision.get("kind") == "engine_upgrade"
    ]
    return not notes or notes[-1] in UPGRADE_BUILDERS or not builder_folder(notes[-1])


def past_exclusions_block(
    exclusions: list[dict], name: str | None, scored: int
) -> dict:
    """The description the releases up to UPGRADE_BUILDERS' last published. It counts
    the outputs that rest on later law among the unlisted inputs."""
    by_input: dict[str, int] = {}
    by_root_cause: dict[str, int] = {}
    for entry in exclusions:
        bucket = by_root_cause if entry["reason_code"] == ENGINE_DEFECT else by_input
        key = exclusion_basis(entry)
        bucket[key] = bucket.get(key, 0) + 1
    return {
        "file": name,
        "outputs": len(exclusions),
        "by_unlisted_input": dict(sorted(by_input.items())),
        "by_engine_defect_root_cause": dict(sorted(by_root_cause.items())),
        "scored_outputs_per_model": scored,
        "note": (
            "Outputs are removed from scoring for every model, symmetrically, "
            "when the reference depends on an input or definition the prompt "
            "never states (a careful reader could take the stated facts either "
            "way), or when the engine that produced the reference misapplies the "
            "law on facts the prompt states. Their rows stay in the payload with "
            "scored=false. An unlisted-input entry records the alternative "
            "reading and the reference under both readings; an engine-defect "
            "entry records the root cause, the law, the upstream issue, and the "
            "corrected value computed with the same engine version and a "
            "sandbox fix."
        ),
    }


def verify_adjudications_keep_judge_verdicts(
    entries: list[dict], cases_dir: Path = AUDIT_CASES_DIR
) -> None:
    """Refuse an adjudication whose recorded judge verdict is not the judge's.

    Each entry keeps the judge's class verbatim beside the adjudicated one, so
    ``judge_failure_source`` and ``judge_failure_subtype`` must equal the case's
    current ``verdict.json``. The annotations cannot supply them: by the time
    the records are built, apply_adjudications has written the adjudicated
    class into the case notes.
    """
    mismatched = []
    for entry in entries:
        verdict_path = (
            cases_dir
            / f"{entry['country']}__{entry['scenario_id']}__{entry['variable']}"
            / "verdict.json"
        )
        if not verdict_path.is_file():
            mismatched.append(
                f"{entry['scenario_id']}:{entry['variable']} (no verdict)"
            )
            continue
        verdict = json.loads(verdict_path.read_text())
        recorded = (entry["judge_failure_source"], entry["judge_failure_subtype"])
        judged = (verdict["case_failure_source"], verdict["case_failure_subtype"])
        # A flag an earlier judge run raised stays recorded, and then says so.
        flagged = bool(entry.get("judge_reference_suspect"))
        if flagged != bool(verdict.get("reference_suspect")) and not (
            flagged and entry.get("judge_reference_suspect_source")
        ):
            mismatched.append(
                f"{entry['scenario_id']}:{entry['variable']} records "
                f"judge_reference_suspect={flagged}, judge said "
                f"{bool(verdict.get('reference_suspect'))} and no earlier run is named"
            )
        if recorded != judged:
            mismatched.append(
                f"{entry['scenario_id']}:{entry['variable']} records {recorded}, "
                f"judge said {judged}"
            )
    if mismatched:
        raise SystemExit(
            "Adjudications must keep the judge's verdict verbatim: "
            + "; ".join(mismatched)
        )


def developer_adjudications_block(cases_dir: Path = AUDIT_CASES_DIR) -> dict:
    """Summarize the committed adjudication record for the manifest."""
    path = ANNOTATIONS_DEST / ADJUDICATIONS_NAME
    entries = load_adjudications(path)
    verify_adjudications_keep_judge_verdicts(entries, cases_dir)
    separate = (
        json.loads(path.read_text()).get("exclusion_decisions")
        if path.exists()
        else None
    )
    return {
        "file": ADJUDICATIONS_NAME if entries else None,
        "cases": len(entries),
        **({"excluded_without_verdict": len(separate)} if separate else {}),
        "by_judge_verdict": dict(
            sorted(
                pd.Series([e["judge_failure_source"] for e in entries])
                .value_counts()
                .to_dict()
                .items()
            )
        )
        if entries
        else {},
        "by_reference_verdict": _count(
            e["reference_verdict"] for e in entries if e.get("reference_verdict")
        ),
        # A case any recorded judge verdict flagged: the current one, a verdict
        # a re-judge replaced (judge_previous), or an earlier run a
        # judge_reference_suspect_source names.
        "judge_flagged_by_reference_verdict": _count(
            e["reference_verdict"]
            for e in entries
            if judge_ever_flagged(e) and e.get("reference_verdict")
        ),
        "note": (
            "Judge verdicts outside the final classes (llm_error, "
            "parse_contract_failure) are resolved by a recorded developer "
            "adjudication that keeps the judge's verdict and reasoning beside "
            "the adjudicated class; applied to the bundle before export so the "
            "published payload and the frozen annotations agree. Every case the "
            "judge flagged reference-suspect carries a reference verdict "
            "(affirmed, regenerated, engine_defect, unlisted_input, later_law) "
            "that clears the flag; judge_reference_suspect records whether the "
            "case's current verdict flagged it, and "
            "judge_flagged_by_reference_verdict counts a case any recorded "
            "judge verdict flagged (the current one, a judge_previous item, or "
            "an earlier run its judge_reference_suspect_source names)."
        ),
    }


REQUEST_TIMESTAMP_COLUMNS = ("request_started_at", "request_completed_at")


def _utc_date(seconds: float) -> date:
    """The UTC calendar date of a Unix time, on any machine's clock.

    Floor division, not ``datetime.fromtimestamp``, whose microsecond rounding
    can carry a time just before midnight into the next day.
    """
    return date(1970, 1, 1) + timedelta(days=int(seconds // 86_400))


def model_response_window(
    predictions: Path, start: str, expected: str | None = None
) -> str:
    """The ``'<start> to <end>'`` window the predictions' answers fall in.

    ``end`` is the UTC date of the latest ``request_completed_at`` (Unix
    seconds) the predictions record, whatever the release is called and
    wherever it is frozen. Rows without timestamps (the first waves, which
    predate the columns, and the batch adapter's) cannot move it. ``start`` is
    configured, since those first waves recorded no time. Every timestamp the
    predictions do record must fall inside the window, by UTC date. Refuses
    predictions that time no answer, and an ``expected`` window that differs.
    """
    columns = list(REQUEST_TIMESTAMP_COLUMNS)
    missing = set(columns) - set(pd.read_csv(predictions, nrows=0).columns)
    if missing:
        raise SystemExit(
            f"{predictions} has no {', '.join(sorted(missing))} column; "
            "cannot date the model response window"
        )
    # round_trip keeps every recorded digit: the default parser can round a
    # time just before UTC midnight up to midnight and so onto the next day.
    frame = read_csv(
        predictions, usecols=columns, dtype="float64", float_precision="round_trip"
    )
    completed = frame["request_completed_at"].dropna()
    if completed.empty:
        raise SystemExit(
            f"{predictions} times no answer; cannot date the model response window"
        )
    first, end = date.fromisoformat(start), _utc_date(completed.max())
    timed = frame.to_numpy()
    earliest, latest = _utc_date(np.nanmin(timed)), _utc_date(np.nanmax(timed))
    if earliest < first:
        raise SystemExit(
            f"{predictions} records a request on {earliest}, before the "
            f"configured model response start {start}"
        )
    if latest > end:
        raise SystemExit(
            f"{predictions} records a request on {latest}, after its last "
            f"answer ({end})"
        )
    window = f"{first.isoformat()} to {end.isoformat()}"
    if expected is not None and expected != window:
        raise SystemExit(
            f"The configured model response window ({expected}) is not the "
            f"predictions' ({window}): the window ends on the last answer's "
            "UTC date, not the release date"
        )
    return window


def _response_window_phrase(window: str) -> str:
    """'2026-06-12 to 2026-09-22' -> 'June 12 and September 22, 2026'."""
    start, end = (date.fromisoformat(part.strip()) for part in window.split(" to "))
    first = f"{start:%B} {start.day}"
    if start.year != end.year:
        first += f", {start.year}"
    return f"{first} and {end:%B} {end.day}, {end.year}"


def _count(values) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[str(value)] = counts.get(str(value), 0) + 1
    return dict(sorted(counts.items()))


# Legacy household-equal impact metric (removed from the package in #58 but
# still frozen for parity with prior snapshots).
HOUSEHOLD_IMPACT_SCORE_FLOOR = 0.3

ANALYSIS_CSVS = (
    "metrics.csv",
    "summary_by_model.csv",
    "summary_by_variable.csv",
    "usage_summary.csv",
    "impact_summary_by_model.csv",
)

CASE_NOTE_SUPPLEMENTS = (
    {
        "country": "us",
        "scenario_id": "scenario_048",
        "variable": "head_medicare_eligible",
        "wrong_model_count": 1,
        "case_failure_sources": "llm_error",
        "case_failure_subtypes": "other",
        "reference_suspect": False,
        "reference_bug_hypothesis": "",
        "case_annotation": (
            "The model identified the age-based Medicare eligibility pathway "
            "but encoded its eligible conclusion as 0. The required binary "
            "value is 1."
        ),
    },
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


SUPPORTED_TREATMENT_FINGERPRINT_VERSIONS = (1, 2, 3)
LEGACY_TREATMENT_FINGERPRINT_FIELDS = {
    "model_id",
    "answer_contract",
    "tool_choice_mode",
    "chunk_size",
    "prompt_contract_version",
    "completion_budget_ceiling",
}
V2_TREATMENT_FINGERPRINT_FIELDS = {
    "fingerprint_version",
    "initial_completion_budget_tokens",
    "thinking",
    "request_timeout_seconds",
}
V3_TREATMENT_FINGERPRINT_FIELDS = {"max_repair_rounds"}


def _validate_treatment_fingerprint(
    fingerprint: dict,
    expected: dict,
    *,
    model: str,
    run_state_path: Path,
) -> tuple[int, bool]:
    # Every release freezer runs this check (through
    # freeze_adds0928.validate_treatment, which the later freezers import)
    # before it writes the snapshot, the serving config or the app pointer.
    refuse_reasoning_effort_override("A release freeze's treatment check")
    fingerprint_version = fingerprint.get("fingerprint_version", 1)
    if fingerprint_version not in SUPPORTED_TREATMENT_FINGERPRINT_VERSIONS:
        raise SystemExit(
            f"Unsupported treatment fingerprint version for {model} "
            f"in {run_state_path}: {fingerprint_version!r}"
        )

    required_fields = set(LEGACY_TREATMENT_FINGERPRINT_FIELDS)
    if fingerprint_version >= 2:
        required_fields.update(V2_TREATMENT_FINGERPRINT_FIELDS)
    if fingerprint_version >= 3:
        required_fields.update(V3_TREATMENT_FINGERPRINT_FIELDS)
    missing_fields = required_fields - set(fingerprint)
    if missing_fields:
        raise SystemExit(
            f"Incomplete treatment fingerprint for {model} in {run_state_path}: "
            f"missing {sorted(missing_fields)}"
        )

    comparable_fields = set(fingerprint) & set(expected)
    actual = {key: fingerprint.get(key) for key in comparable_fields}
    legacy_tool_choice = (
        fingerprint_version == 1
        and expected["answer_contract"] == "json"
        and actual.get("tool_choice_mode") == "forced"
        and expected["tool_choice_mode"] is None
    )
    if legacy_tool_choice:
        actual["tool_choice_mode"] = None
    disagreements = {
        key: (actual[key], expected_value)
        for key, expected_value in expected.items()
        if key in comparable_fields
        if actual[key] != expected_value
    }
    # OpenRouter routing is in a fingerprint (supervisor._treatment_fingerprint)
    # and in the expected treatment only when the card sets it, so the
    # shared-field comparison above would pass a routed run against an unrouted
    # registry entry, or the reverse. Compare it explicitly, as
    # supervisor._validate_resume does: present on one side only disagrees.
    stored_routing = fingerprint.get("openrouter_provider")
    expected_routing = expected.get("openrouter_provider")
    if stored_routing != expected_routing:
        disagreements["openrouter_provider"] = (stored_routing, expected_routing)
    if disagreements:
        raise SystemExit(
            f"Run-state treatment disagrees with registry for {model}: {disagreements}"
        )
    return fingerprint_version, legacy_tool_choice


PREDICTION_EVIDENCE_COLUMNS = (
    "scenario_id",
    "variable",
    "prediction",
    "explanation",
    "raw_response",
    "provider_resolved_model",
    "prompt_tokens",
    "completion_tokens",
    "error",
)
PREDICTION_EVIDENCE_NUMERIC_COLUMNS = {
    "prediction",
    "prompt_tokens",
    "completion_tokens",
}


def _canonical_prediction_value(value: object, column: str) -> object:
    if pd.isna(value):
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
    if column in PREDICTION_EVIDENCE_NUMERIC_COLUMNS:
        number = float(pd.to_numeric(value, errors="raise"))
        if column != "prediction" and number.is_integer():
            return int(number)
        return number
    return str(value).strip()


def _model_prediction_rows(frame: pd.DataFrame, model: str) -> list[tuple]:
    columns = list(PREDICTION_EVIDENCE_COLUMNS)
    missing_columns = set(["model", *columns]) - set(frame.columns)
    if missing_columns:
        raise ValueError(f"missing columns {sorted(missing_columns)}")
    selected = frame.loc[frame["model"] == model, columns]
    rows = [
        tuple(
            _canonical_prediction_value(value, column)
            for column, value in zip(columns, row, strict=True)
        )
        for row in selected.itertuples(index=False, name=None)
    ]
    return sorted(
        rows,
        key=lambda row: json.dumps(
            row,
            ensure_ascii=False,
            separators=(",", ":"),
        ),
    )


def _model_prediction_rows_sha256(frame: pd.DataFrame, model: str) -> str:
    rows = _model_prediction_rows(frame, model)
    canonical = json.dumps(
        rows,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode()
    return sha256_bytes(canonical)


def _prediction_rows_match(
    source_predictions: pd.DataFrame,
    frozen_predictions: pd.DataFrame,
    model: str,
) -> bool:
    return _model_prediction_rows_sha256(
        source_predictions,
        model,
    ) == _model_prediction_rows_sha256(frozen_predictions, model)


def _run_state_prediction_evidence(
    run_state_path: Path,
    frozen_predictions: pd.DataFrame,
    model: str,
    read=read_csv,
) -> dict:
    """Whether the run's own predictions.csv holds the frozen rows of a model.

    ``read`` is the reader that the caller read ``frozen_predictions`` with. The
    scripts of releases before this one read them with pandas' own, which can give a
    long decimal another last bit than the package's.
    """
    source_path = run_state_path.with_name("predictions.csv")
    compared_columns = list(PREDICTION_EVIDENCE_COLUMNS)
    frozen_rows_sha256 = _model_prediction_rows_sha256(frozen_predictions, model)
    if not source_path.is_file():
        return {
            "compared_columns": compared_columns,
            "frozen_rows_sha256": frozen_rows_sha256,
            "kind": "registry",
            "source_predictions_sha256": None,
            "source_rows_sha256": None,
            "rows_match": False,
            "note": (
                "Source predictions.csv is missing beside run_state.json; "
                "serving fields fall back to the registry."
            ),
        }

    source_sha256 = sha256_file(source_path)
    try:
        source_predictions = read(source_path, low_memory=False)
        source_rows_sha256 = _model_prediction_rows_sha256(
            source_predictions,
            model,
        )
        rows_match = source_rows_sha256 == frozen_rows_sha256
    except (OSError, ValueError, TypeError) as error:
        return {
            "compared_columns": compared_columns,
            "frozen_rows_sha256": frozen_rows_sha256,
            "kind": "registry",
            "source_predictions_sha256": source_sha256,
            "source_rows_sha256": None,
            "rows_match": False,
            "note": (
                "Source predictions.csv could not be compared with the frozen "
                f"rows ({type(error).__name__}); serving fields fall back to "
                "the registry."
            ),
        }
    if not rows_match:
        return {
            "compared_columns": compared_columns,
            "frozen_rows_sha256": frozen_rows_sha256,
            "kind": "registry",
            "source_predictions_sha256": source_sha256,
            "source_rows_sha256": source_rows_sha256,
            "rows_match": False,
            "note": (
                "Source predictions.csv rows do not match the frozen model rows; "
                "serving fields fall back to the registry."
            ),
        }
    return {
        "compared_columns": compared_columns,
        "frozen_rows_sha256": frozen_rows_sha256,
        "kind": "run_state",
        "source_predictions_sha256": source_sha256,
        "source_rows_sha256": source_rows_sha256,
        "rows_match": True,
    }


def _owned_by_another_account(path: Path) -> bool:
    """Whether ``path`` exists and an account other than the freezer owns it."""
    return path.exists() and path.stat().st_uid != os.geteuid()


def _can_rewrite_in_place(path: Path) -> bool:
    """Whether ``copy_exact`` can rewrite ``path`` in place and then hash it.

    The freeze hashes every file it installs, so an in-place rewrite needs
    both read and write access. ``copy_exact`` checks this before every
    in-place write, and ``check_committed_artifacts_writable`` uses it to
    refuse another account's committed CSV, which only an in-place rewrite
    can replace.
    """
    return os.access(path, os.R_OK | os.W_OK)


def _rewrite_in_place(src: Path, dst: Path) -> None:
    """Overwrite ``dst`` with ``src``'s bytes, keeping its inode, owner and mode.

    Raises ``PermissionError`` before writing anything when the freezer could
    not hash ``dst`` afterwards (``_can_rewrite_in_place``).
    """
    if not _can_rewrite_in_place(dst):
        raise PermissionError(
            errno.EACCES,
            "The freeze cannot both read and write this file, so it cannot "
            "rewrite it in place and hash it",
            str(dst),
        )
    dst.write_bytes(src.read_bytes())


def copy_exact(src: Path, dst: Path) -> None:
    """Copy a file byte-for-byte, atomically where possible, else in place.

    A new destination, or one the freezer owns, is replaced atomically: the
    copy goes to a sibling temporary file, which gets ``dst``'s group and its
    permission bits plus owner read (so the freezer can hash what it
    installed), is synced and is then moved over ``dst``. A failed copy on
    this path leaves ``dst``'s bytes unchanged.

    ``dst`` is rewritten in place instead, keeping its owner, group and mode,
    when it exists and one of these holds: another user owns it; the folder
    refuses the temporary file or the move; or the freezer cannot give the
    temporary file ``dst``'s group, because it is not in that group. An
    in-place rewrite needs both read and write access to ``dst``
    (``_can_rewrite_in_place``), or the write or the hash read after it would
    fail. Without that access, the group case installs the copy atomically
    without ``dst``'s group (it takes the group a new file in that folder
    gets), and the other cases raise ``PermissionError`` before writing
    anything. Only a ``PermissionError`` from those steps falls back; other
    errors propagate. The in-place write is not atomic. The temporary file is
    always removed.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    if _owned_by_another_account(dst):
        _rewrite_in_place(src, dst)
        return
    temporary_path = dst.with_name(f".freeze-{uuid4().hex}.tmp")
    try:
        temporary = temporary_path.open("xb")
    except PermissionError:
        if not dst.exists():
            raise
        _rewrite_in_place(src, dst)
        return
    try:
        with temporary, src.open("rb") as source:
            if dst.exists():
                dst_stat = dst.stat()
                if os.fstat(temporary.fileno()).st_gid != dst_stat.st_gid:
                    try:
                        os.fchown(temporary.fileno(), -1, dst_stat.st_gid)
                    except PermissionError:
                        # The freezer is not in dst's group, so only an
                        # in-place write keeps that group. Without read and
                        # write access to dst that write or the hash read
                        # would fail, so install the copy atomically instead.
                        if _can_rewrite_in_place(dst):
                            _rewrite_in_place(src, dst)
                            return
                mode = stat.S_IMODE(dst_stat.st_mode) | stat.S_IRUSR
                temporary_path.chmod(mode)
            shutil.copyfileobj(source, temporary)
            temporary.flush()
            os.fsync(temporary.fileno())
        try:
            os.replace(temporary_path, dst)
        except PermissionError:
            if not dst.exists():
                raise
            _rewrite_in_place(src, dst)
    finally:
        temporary_path.unlink(missing_ok=True)


def gzip_deterministic(src: Path, dst: Path, *, stored_name: str) -> None:
    """Gzip ``src`` to ``dst`` reproducibly (mtime=0, max compression).

    Mirrors the format of the prior frozen ``predictions.csv.gz`` (the original
    filename is embedded and the mtime is zeroed) so repeated freezes hash the
    same.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    raw = src.read_bytes()
    with open(dst, "wb") as fileobj:
        gz = gzip.GzipFile(
            filename=stored_name,
            mode="wb",
            fileobj=fileobj,
            mtime=0,
            compresslevel=9,
        )
        try:
            gz.write(raw)
        finally:
            gz.close()


def household_impact_summary_by_model(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    floor_share: float = HOUSEHOLD_IMPACT_SCORE_FLOOR,
    accepted: AcceptedReadings | None = None,
) -> pd.DataFrame:
    """Reconstruct the legacy ``impact_summary_by_model.csv`` metric.

    This is the exact computation removed from ``policybench.analysis`` in #58,
    re-expressed against the still-present public helpers
    ``score_single_prediction`` and ``net_income_sign_for_output``. Each
    household contributes equally; within a household every requested output row
    gets a blended ``floor_share / K`` equal floor plus ``(1 - floor_share)``
    times its absolute reference-value share. Answers are compared with the
    amounts of each model's ``accepted`` reading; the weights stay the reference's.
    """
    if floor_share < 0 or floor_share > 1:
        raise ValueError("floor_share must be between 0 and 1.")

    models = pd.DataFrame({"model": sorted(predictions["model"].dropna().unique())})
    expected = ground_truth.assign(_join_key=1).merge(
        models.assign(_join_key=1),
        on="_join_key",
    )
    expected = expected.drop(columns="_join_key")
    merged = expected.merge(
        predictions[["model", "scenario_id", "variable", "prediction"]],
        on=["model", "scenario_id", "variable"],
        how="left",
    )
    if accepted is not None:
        merged = accepted.score_against(merged)

    base_weights = ground_truth.copy()
    base_weights["net_income_sign"] = base_weights["variable"].map(
        net_income_sign_for_output
    )
    default_abs_value = (base_weights["value"] * base_weights["net_income_sign"]).abs()
    if "impact_weight" in base_weights.columns:
        explicit_weight = pd.to_numeric(
            base_weights["impact_weight"],
            errors="coerce",
        ).abs()
        base_weights["abs_value"] = explicit_weight.fillna(default_abs_value)
    else:
        base_weights["abs_value"] = default_abs_value
    base_weights["total_variables"] = base_weights.groupby("scenario_id")[
        "variable"
    ].transform("size")
    base_weights["abs_total"] = base_weights.groupby("scenario_id")[
        "abs_value"
    ].transform("sum")
    base_weights["weight"] = np.where(
        base_weights["abs_total"] > 0,
        floor_share / base_weights["total_variables"]
        + (1 - floor_share) * base_weights["abs_value"] / base_weights["abs_total"],
        1 / base_weights["total_variables"],
    )

    merged = merged.merge(
        base_weights[["scenario_id", "variable", "weight", "total_variables"]],
        on=["scenario_id", "variable"],
        how="left",
    )
    merged["row_score"] = [
        score_single_prediction(variable, y_true, y_pred)
        for variable, y_true, y_pred in zip(
            merged["variable"],
            merged["value"],
            merged["prediction"],
        )
    ]
    merged["weighted_row_score"] = merged["row_score"] * merged["weight"]

    household_scores = (
        merged.groupby(["model", "scenario_id"])
        .agg(
            impact_score=("weighted_row_score", "sum"),
            equal_weight_score=("row_score", "mean"),
            parsed_variables=("prediction", lambda s: int(s.notna().sum())),
            total_variables=("total_variables", "first"),
        )
        .reset_index()
    )
    household_scores["coverage"] = (
        household_scores["parsed_variables"] / household_scores["total_variables"]
    )
    household_scores["floor_share"] = floor_share

    return (
        household_scores.groupby("model")
        .agg(
            mean_impact_score=("impact_score", "mean"),
            mean_household_score=("equal_weight_score", "mean"),
            mean_household_coverage=("coverage", "mean"),
            households=("scenario_id", "nunique"),
            total_variables=("total_variables", "sum"),
            parsed_variables=("parsed_variables", "sum"),
            floor_share=("floor_share", "first"),
        )
        .reset_index()
        .sort_values("mean_impact_score", ascending=False)
    )


def regenerate_analysis(dest_dir: Path) -> None:
    """Run the analyze CLI into ``dest_dir`` and add the impact summary.

    The analyze CLI is deterministic and reproduces the run's standard analysis
    CSVs exactly. ``impact_summary_by_model.csv`` is no longer produced by the
    package, so it is computed here. The run payload is written separately
    (``data.json.gz``, the byte-exact country payload of the published
    dashboard, gzipped deterministically), so the CLI's dashboard export is
    routed to a throwaway path.
    """
    import subprocess
    import sys

    dest_dir.mkdir(parents=True, exist_ok=True)
    throwaway = dest_dir / "_analyze_dashboard.json"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "policybench.cli",
            "analyze",
            "-g",
            str(RUN_DEST / "reference_outputs.csv"),
            "-p",
            str(RUN_DEST / "predictions.csv.gz"),
            "-s",
            str(RUN_DEST / "scenarios.csv"),
            "-o",
            str(dest_dir),
            "--app-data-output",
            str(throwaway),
            # The staged sidecar predates reference_csv_sha256; the analyze CLI
            # verifies the staged CSV against the same pin the freeze validated.
            "--reference-digest",
            sha256_file(RUN_DEST / "reference_outputs.csv"),
        ],
        cwd=ROOT,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    throwaway.unlink(missing_ok=True)

    report_tables = {
        key: read_csv(dest_dir / filename)
        for key, filename in {
            "metrics": "metrics.csv",
            "model_summary": "summary_by_model.csv",
            "variable_summary": "summary_by_variable.csv",
            "usage_summary": "usage_summary.csv",
        }.items()
    }
    report_tables["bounded_summary"] = report_tables["model_summary"][
        ["model", "bounded_score", "amount_accuracy", "participation_accuracy"]
    ].sort_values("model")
    country_payload = read_run_payload(RUN_DEST)
    published_model_costs = {
        row["model"]: row["costUsd"]
        for row in country_payload["modelStats"]
        if row["condition"] == "no_tools"
    }
    (dest_dir / "report.md").write_text(
        render_markdown_report(
            report_tables, published_model_costs=published_model_costs
        ),
        encoding="utf-8",
    )

    # Score the same outputs as every other published metric: the frozen
    # reference minus the outputs reference_exclusions.json removes for every
    # model (the record was copied beside the reference CSV above).
    ids = {"scenario_id": str}
    ground_truth, _ = scored_reference_for(
        RUN_DEST / "reference_outputs.csv", dtype=ids
    )
    predictions = read_csv(RUN_DEST / "predictions.csv.gz", dtype=ids)
    impact = household_impact_summary_by_model(
        ground_truth,
        predictions,
        accepted=accepted_readings_in_run(RUN_DEST, ground_truth, predictions),
    )
    impact.to_csv(dest_dir / "impact_summary_by_model.csv", index=False)


def validate_run_inputs() -> tuple[dict, bytes]:
    """Validate the pinned dashboard and reference inputs before any write."""
    published_bytes = PUBLISHED_DASHBOARD_SOURCE.read_bytes()
    if len(published_bytes) != PUBLISHED_DASHBOARD_ARTIFACT["bytes"]:
        raise SystemExit(
            "Published dashboard byte count does not match the frozen release pin."
        )
    if sha256_bytes(published_bytes) != PUBLISHED_DASHBOARD_ARTIFACT["sha256"]:
        raise SystemExit(
            "Published dashboard hash does not match the frozen release pin."
        )

    publish_reference = SOURCE_US / "reference_outputs.csv"
    if REFERENCE_PINS is None:
        manifest = json.loads((SNAPSHOT_DIR / "manifest.json").read_text())
        reference_pins = manifest["source_run_artifacts"][RUN_LABEL]["files"]
    else:
        reference_pins = REFERENCE_PINS
    reference_digest = reference_pins["reference_outputs.csv"]
    if sha256_file(publish_reference) != reference_digest:
        raise SystemExit(
            "Publish reference outputs differ from the committed manifest pin; "
            "cannot pair metadata."
        )
    reference_metadata_bytes = REFERENCE_META_SOURCE.read_bytes()
    if (
        sha256_bytes(reference_metadata_bytes)
        != reference_pins["reference_outputs.csv.meta.json"]
    ):
        raise SystemExit("Reference metadata differs from the committed manifest pin.")
    reference_policyengine_bundles(
        (
            RUN_DEST / "reference_outputs.csv"
            if REFERENCE_PINS is None
            else publish_reference
        ),
        "us",
        require_digest=True,
        manifest_reference_sha256=reference_digest,
    )

    # Extract the country payload with the same default JSON serialization the
    # dashboard exporter and snapshot recombination test use.
    dashboard = load_dashboard_json(published_bytes)
    country_payload = dashboard["countries"]["us"]
    recombined = json.dumps({"countries": {"us": country_payload}}).encode("utf-8")
    if recombined != published_bytes:
        raise SystemExit(
            "Extracted country payload does not recombine to the published artifact."
        )
    # The pinned sidecar says whether the references came with a readings record, and
    # which. The bundle may have none of its own.
    payload_readings(country_payload, SOURCE_US, json.loads(reference_metadata_bytes))
    record = SOURCE_US / READINGS_NAME
    found = sha256_file(record) if record.exists() else None
    if found != reference_pins.get(READINGS_NAME):
        raise SystemExit(
            f"Publish {READINGS_NAME} is {found or 'missing'}, and the reference "
            f"pins say {reference_pins.get(READINGS_NAME) or 'the run has none'}."
        )
    return country_payload, reference_metadata_bytes


def freeze_run(
    validated: tuple[dict, bytes] | None = None,
) -> dict[str, str]:
    """Freeze the compact run artifacts and return their file->sha256 map."""
    if validated is None:
        country_payload, reference_metadata_bytes = validate_run_inputs()
    else:
        country_payload, reference_metadata_bytes = validated

    if RUN_DEST.exists():
        shutil.rmtree(RUN_DEST)
    RUN_DEST.mkdir(parents=True, exist_ok=True)
    write_run_payload(RUN_DEST, json.dumps(country_payload))

    # predictions.csv -> deterministic gzip.
    gzip_deterministic(
        SOURCE_US / "predictions.csv",
        RUN_DEST / "predictions.csv.gz",
        stored_name="predictions.csv",
    )

    # scenarios + reference outputs (+ meta) + the scoring exclusion record.
    for name in ("scenarios.csv", "scenarios.csv.meta.json", "reference_outputs.csv"):
        copy_exact(SOURCE_US / name, RUN_DEST / name)
    exclusions_source = SOURCE_US / EXCLUSIONS_NAME
    if exclusions_source.exists():
        copy_exact(exclusions_source, RUN_DEST / EXCLUSIONS_NAME)
    if (SOURCE_US / READINGS_NAME).exists():
        copy_exact(SOURCE_US / READINGS_NAME, RUN_DEST / READINGS_NAME)
    (RUN_DEST / "reference_outputs.csv.meta.json").write_bytes(reference_metadata_bytes)

    # analysis/ CSVs + report.md.
    analysis_dest = RUN_DEST / "analysis"
    regenerate_analysis(analysis_dest)

    files: dict[str, str] = {}
    for name in ANALYSIS_CSVS:
        files[f"analysis/{name}"] = sha256_file(analysis_dest / name)
    files["analysis/report.md"] = sha256_file(analysis_dest / "report.md")
    for name in (
        PAYLOAD_NAME,
        "predictions.csv.gz",
        "reference_outputs.csv",
        "reference_outputs.csv.meta.json",
        "scenarios.csv",
        "scenarios.csv.meta.json",
    ):
        files[name] = sha256_file(RUN_DEST / name)
    if (RUN_DEST / EXCLUSIONS_NAME).exists():
        files[EXCLUSIONS_NAME] = sha256_file(RUN_DEST / EXCLUSIONS_NAME)
    if (RUN_DEST / READINGS_NAME).exists():
        files[READINGS_NAME] = sha256_file(RUN_DEST / READINGS_NAME)

    return dict(sorted(files.items()))


def _committed_artifact_sources() -> dict[str, Path]:
    """Map each US committed snapshot artifact to the run file it copies."""
    return {
        "us_scenarios.csv": RUN_DEST / "scenarios.csv",
        "us_reference_outputs.csv": RUN_DEST / "reference_outputs.csv",
        "us_impact_summary_by_model.csv": RUN_DEST
        / "analysis"
        / "impact_summary_by_model.csv",
    }


def check_committed_artifacts_writable() -> None:
    """Refuse, before any write, a committed CSV the freeze could not rewrite.

    ``copy_exact`` can replace another account's file only by rewriting it in
    place, which needs both read and write access so the freeze can hash it
    afterwards (``_can_rewrite_in_place``). Checking those files first makes
    such a freeze fail before the stale artifacts are removed and the active
    run is rebuilt. Files the freezer owns are not checked: ``copy_exact``
    replaces them atomically, unless their folder refuses the temporary file
    or the move, which this check does not detect.
    """
    for committed_name in _committed_artifact_sources():
        destination = SNAPSHOT_DIR / committed_name
        if _owned_by_another_account(destination) and not _can_rewrite_in_place(
            destination
        ):
            raise PermissionError(
                errno.EACCES,
                "The freeze cannot both read and write another account's "
                "committed artifact",
                str(destination),
            )


def freeze_committed_artifacts() -> dict[str, str]:
    """Copy the US committed snapshot artifacts and return their hashes."""
    committed: dict[str, str] = {}
    for committed_name, src in _committed_artifact_sources().items():
        copy_exact(src, SNAPSHOT_DIR / committed_name)
        committed[committed_name] = sha256_file(SNAPSHOT_DIR / committed_name)
    serving_config_name = "model_serving_config.json"
    freeze_serving_configuration(SNAPSHOT_DIR / serving_config_name)
    committed[serving_config_name] = sha256_file(SNAPSHOT_DIR / serving_config_name)
    return committed


def _serving_registry_commit(payload: dict) -> str:
    """Keep the published registry pin when the serving evidence is unchanged."""
    committed_path = (SNAPSHOT_DIR / "model_serving_config.json").relative_to(ROOT)
    committed = subprocess.run(
        ["git", "show", f"HEAD:{committed_path.as_posix()}"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if committed.returncode == 0:
        previous = json.loads(committed.stdout)
        previous_commit = previous.pop("registry_commit")
        current = {
            key: value for key, value in payload.items() if key != "registry_commit"
        }
        if previous == current:
            return previous_commit
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def freeze_serving_configuration(destination: Path) -> None:
    """Pin effective serving treatments and their best available evidence."""
    refuse_reasoning_effort_override("The serving-configuration freeze")
    from policybench.config import MODELS, PROGRAMS
    from policybench.eval_no_tools import (
        REASONING_EFFORT_OVERRIDES,
        THINKING_CLAUDE_MAX_COMPLETION_TOKENS_CAP,
        THINKING_DEFAULT_CLAUDE_MODELS,
        _first_request_variables,
        _initial_completion_budget_tokens,
        _max_repair_rounds,
        _request_timeout_seconds,
        _thinking_configuration,
    )
    from policybench.model_cards import (
        PROMPT_CONTRACT_VERSION,
        answer_contract_for,
        card_for,
        completion_budget_ceiling_for,
        explanation_chunk_size_for,
        openrouter_routing_for,
    )
    from policybench.scenarios import load_scenarios_from_manifest
    from policybench.spec import expand_programs_for_scenario

    country_payload = read_run_payload(RUN_DEST)
    frozen_models = sorted(
        row["model"]
        for row in country_payload["modelStats"]
        if row["condition"] == "no_tools"
    )
    missing = set(frozen_models) - set(MODELS)
    if missing:
        raise SystemExit(
            f"Frozen models missing from the current registry: {sorted(missing)}"
        )

    scenarios = load_scenarios_from_manifest(RUN_DEST / "scenarios.csv")
    if not scenarios:
        raise SystemExit("Frozen serving configuration has no scenarios.")
    first_scenario_variables = expand_programs_for_scenario(PROGRAMS, scenarios[0])
    frozen_predictions = read_csv(
        RUN_DEST / "predictions.csv.gz",
        low_memory=False,
    )
    if "model" not in frozen_predictions.columns:
        raise SystemExit("Frozen predictions.csv.gz is missing the 'model' column.")
    csv_models = {str(m) for m in frozen_predictions["model"].dropna().unique()}
    routed_in_dashboard = {
        m for m in frozen_models if openrouter_routing_for(MODELS[m]) is not None
    }
    routed_in_csv = {
        m for m in csv_models if openrouter_routing_for(MODELS.get(m, m)) is not None
    }
    if routed_in_dashboard != routed_in_csv:
        raise SystemExit(
            "Routed models disagree between dashboard payload and frozen "
            f"predictions.csv.gz (dashboard={sorted(routed_in_dashboard)}, "
            f"csv={sorted(routed_in_csv)})"
        )

    models = {}
    evidence_counts = {"run_state": 0, "registry": 0}
    for model in frozen_models:
        provider_id = MODELS[model]
        answer_contract = answer_contract_for(provider_id)
        chunk_size = explanation_chunk_size_for(provider_id)
        card = card_for(provider_id)
        first_request_variables = _first_request_variables(
            provider_id,
            first_scenario_variables,
            include_explanations=True,
        )
        initial_completion_budget_tokens = _initial_completion_budget_tokens(
            provider_id,
            first_request_variables,
        )
        thinking = _thinking_configuration(provider_id)
        request_timeout_seconds = _request_timeout_seconds(provider_id, env={})

        if model in THINKING_DEFAULT_CLAUDE_MODELS:
            if answer_contract != "tool":
                raise SystemExit(
                    "Thinking-default Claude model is not on the tool contract: "
                    f"{model}"
                )
            reasoning_setup = "thinking does not engage under forced tool call"
            shared_budget = THINKING_CLAUDE_MAX_COMPLETION_TOKENS_CAP
        elif provider_id in REASONING_EFFORT_OVERRIDES:
            effort = REASONING_EFFORT_OVERRIDES[provider_id]
            reasoning_setup = f"reasoning effort pinned to {effort!r}"
            shared_budget = None
        elif card is not None and card.thinking_budget:
            shared_budget = (
                card.completion_token_cap
                if card.completion_token_cap is not None
                else THINKING_CLAUDE_MAX_COMPLETION_TOKENS_CAP
            )
            reasoning_setup = f"provider default; {shared_budget:,}-token shared budget"
        else:
            reasoning_setup = "provider default"
            shared_budget = None

        if chunk_size is None:
            request_shape = "whole scenario"
        else:
            plural = "" if chunk_size == 1 else "s"
            request_shape = f"{chunk_size} output{plural}/request"

        tool_choice = "forced" if answer_contract == "tool" else None
        evidence = {"kind": "registry"}
        registry_derived = {
            "answer_contract",
            "provider_id",
            "reasoning_setup",
            "request_shape",
            "request_timeout_seconds",
            "shared_completion_budget_tokens",
            "tool_choice",
        }
        routing = openrouter_routing_for(provider_id)
        run_state_relative = RUN_STATE_EVIDENCE.get(model)
        if run_state_relative is None:
            if routing is not None:
                raise SystemExit(
                    f"Missing run-state evidence mapping for routed model "
                    f"{model} (expected openrouter_provider={routing!r})"
                )
        else:
            run_state_path = _MAIN_CLONE / run_state_relative
            if not run_state_path.is_file():
                if routing is not None:
                    raise SystemExit(
                        f"Missing run_state.json for routed model {model}: "
                        f"{run_state_path}"
                    )
            else:
                run_state = json.loads(run_state_path.read_text())
                if run_state.get("model") != model:
                    raise SystemExit(
                        f"Run-state model mismatch for {model}: "
                        f"{run_state.get('model')!r} in {run_state_path}"
                    )
                fingerprint = run_state.get("treatment_fingerprint")
                if fingerprint is None:
                    if routing is not None:
                        raise SystemExit(
                            f"Missing treatment fingerprint for routed model "
                            f"{model} in {run_state_path}"
                        )
                else:
                    if not isinstance(fingerprint, dict):
                        raise SystemExit(
                            f"Invalid treatment fingerprint for {model} in "
                            f"{run_state_path}"
                        )
                    # Reject conflicting recorded OpenRouter routing before
                    # considering any registry fallback (for example when
                    # predictions.csv is absent beside run_state.json).
                    stored_routing = fingerprint.get("openrouter_provider")
                    if stored_routing != routing:
                        raise SystemExit(
                            f"Run-state treatment disagrees with registry for "
                            f"{model}: {{'openrouter_provider': "
                            f"({stored_routing!r}, {routing!r})}}"
                        )
                    prediction_evidence = _run_state_prediction_evidence(
                        run_state_path,
                        frozen_predictions,
                        model,
                    )
                    if prediction_evidence["kind"] == "run_state":
                        expected = {
                            "model_id": provider_id,
                            "answer_contract": answer_contract,
                            "chunk_size": chunk_size,
                            "tool_choice_mode": tool_choice,
                            "prompt_contract_version": PROMPT_CONTRACT_VERSION,
                            "completion_budget_ceiling": (
                                completion_budget_ceiling_for(provider_id)
                            ),
                            "initial_completion_budget_tokens": (
                                initial_completion_budget_tokens
                            ),
                            "thinking": thinking,
                            "request_timeout_seconds": request_timeout_seconds,
                            "max_repair_rounds": _max_repair_rounds(env={}),
                        }
                        # As in the supervisor's fingerprint: only a routed
                        # card's treatment names its OpenRouter routing.
                        if routing is not None:
                            expected["openrouter_provider"] = routing
                        fingerprint_version, legacy_tool_choice = (
                            _validate_treatment_fingerprint(
                                fingerprint,
                                expected,
                                model=model,
                                run_state_path=run_state_path,
                            )
                        )
                        run_dir = Path(run_state_relative).parts[2]
                        evidence = {
                            **prediction_evidence,
                            "run": run_dir,
                            "fields": sorted(fingerprint),
                            "treatment_fingerprint": fingerprint,
                        }
                        if legacy_tool_choice:
                            evidence["legacy_tool_choice_label"] = "forced"

                        pinned_serving_fields = {
                            "answer_contract",
                            "provider_id",
                            "request_shape",
                            "tool_choice",
                        }
                        if fingerprint_version >= 2:
                            pinned_serving_fields.update(
                                {
                                    "reasoning_setup",
                                    "request_timeout_seconds",
                                    "shared_completion_budget_tokens",
                                }
                            )
                        registry_derived -= pinned_serving_fields
                    else:
                        if routing is not None:
                            detail = prediction_evidence.get(
                                "note", prediction_evidence
                            )
                            raise SystemExit(
                                "Run-state prediction evidence failed for "
                                f"routed model {model}: {detail}"
                            )
                        evidence = prediction_evidence

        evidence_counts[evidence["kind"]] += 1
        models[model] = {
            "answer_contract": answer_contract,
            "evidence": evidence,
            "provider_id": provider_id,
            "reasoning_setup": reasoning_setup,
            "request_shape": request_shape,
            "request_timeout_seconds": request_timeout_seconds,
            "registry_derived": sorted(registry_derived),
            "shared_completion_budget_tokens": shared_budget,
            "tool_choice": tool_choice,
        }

    payload = {
        "evidence_field_labels": {
            "registry_for_run_state": ["reasoning setup", "timeouts"],
            "run_state": [
                "answer contract",
                "request shape",
                "tool choice",
                "completion ceiling",
            ],
        },
        "evidence_summary": evidence_counts,
        "models": models,
        "sources": [
            "policybench.config.MODELS",
            "policybench.model_cards",
            "policybench.eval_no_tools",
        ],
    }
    payload["registry_commit"] = _serving_registry_commit(payload)
    destination.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def freeze_annotations() -> dict[str, str]:
    """Freeze audit annotations under the path the snapshot tests read.

    The publish bundle already uses the validator's committed names and column
    contract, so copy all three files byte-for-byte.
    """
    # The committed adjudication record lives beside the annotation CSVs and
    # is the one file here that the publish bundle does not carry: keep it.
    adjudications_path = ANNOTATIONS_DEST / ADJUDICATIONS_NAME
    adjudications_text = (
        adjudications_path.read_text() if adjudications_path.exists() else None
    )
    if ANNOTATIONS_DEST.exists():
        shutil.rmtree(ANNOTATIONS_DEST)
    ANNOTATIONS_DEST.mkdir(parents=True, exist_ok=True)
    if adjudications_text is not None:
        adjudications_path.write_text(adjudications_text)

    for name in (
        "us_audit_row_annotations.csv",
        "us_case_notes.csv",
        "us_case_reference_explanations.csv",
    ):
        copy_exact(SOURCE_ANNOTATIONS / name, ANNOTATIONS_DEST / name)
        # The checks below read the copies with pandas, which ends a field at
        # a NUL; the freeze publishes them byte for byte.
        verify_annotation_csv_bytes(ANNOTATIONS_DEST / name)

    # Every developer adjudication must already be applied upstream (the
    # bundle feeds the published payload), so the frozen copies carry the
    # adjudicated classes; refuse to freeze a bundle that disagrees with the
    # committed record.
    adjudications = load_adjudications(adjudications_path)
    frozen_cases = read_csv(ANNOTATIONS_DEST / "us_case_notes.csv")
    verify_adjudications_applied(
        read_csv(ANNOTATIONS_DEST / "us_audit_row_annotations.csv"),
        frozen_cases,
        adjudications,
    )
    # A snapshot carries no open reference question: every case the judge
    # flagged reference-suspect has a developer reference verdict (affirmed,
    # or excluded as an engine defect or an unlisted input).
    unresolved = unresolved_suspect_cases(frozen_cases, adjudications)
    if unresolved:
        raise SystemExit(
            f"{len(unresolved)} reference-suspect case(s) have no developer "
            f"reference verdict: {unresolved}"
        )

    # The publish bundle added an Ox Alpha row annotation without its matching
    # case note. Add that deterministic aggregate note before hashing.
    case_notes_path = ANNOTATIONS_DEST / "us_case_notes.csv"
    with case_notes_path.open(newline="") as fileobj:
        present = {
            (row["scenario_id"], row["variable"]) for row in csv.DictReader(fileobj)
        }
    missing = [
        note
        for note in CASE_NOTE_SUPPLEMENTS
        if (note["scenario_id"], note["variable"]) not in present
    ]
    if missing:
        with case_notes_path.open("a", newline="") as fileobj:
            writer = csv.DictWriter(fileobj, fieldnames=CASE_NOTE_SUPPLEMENTS[0])
            writer.writerows(missing)

    files = {
        "us_audit_row_annotations.csv": sha256_file(
            ANNOTATIONS_DEST / "us_audit_row_annotations.csv"
        ),
        "us_case_notes.csv": sha256_file(ANNOTATIONS_DEST / "us_case_notes.csv"),
        "us_case_reference_explanations.csv": sha256_file(
            ANNOTATIONS_DEST / "us_case_reference_explanations.csv"
        ),
    }
    if adjudications:
        files[ADJUDICATIONS_NAME] = sha256_file(adjudications_path)
    return files


def remove_stale_artifacts() -> None:
    """Remove the prior May (US+UK) run dirs and UK committed artifacts."""
    runs_dir = SNAPSHOT_DIR / "runs"
    if runs_dir.exists():
        for child in runs_dir.iterdir():
            if child.is_dir() and child.name != RUN_LABEL:
                shutil.rmtree(child)
    for stale in (
        "uk_scenarios.csv",
        "uk_reference_outputs.csv",
        "uk_impact_summary_by_model.csv",
    ):
        (SNAPSHOT_DIR / stale).unlink(missing_ok=True)


def read_reference_refresh() -> dict[str, str | int]:
    """Read the real PE bundle versions from the run's reference meta."""
    meta = json.loads(REFERENCE_META_SOURCE.read_text())
    bundle = meta["policyengine_bundles"]["us"]
    # ``date`` is when the references were generated (the sidecar's own
    # timestamp), not when the snapshot was published: the reference CSV is
    # byte-identical across freezes until it is regenerated, and a
    # regeneration (the 2026-09-29 engine upgrade) records regenerated_at_utc.
    regenerated = meta.get("regenerated_at_utc")
    refresh = {
        "date": (regenerated or meta["generated_at_utc"])[:10],
        "generated_at_utc": meta["generated_at_utc"],
        "snapshot_date": SNAPSHOT_DATE,
        "reference_csv_sha256": sha256_file(RUN_DEST / "reference_outputs.csv"),
        "row_count": len(read_csv(RUN_DEST / "reference_outputs.csv")),
        "policyengine_version": bundle["policyengine_version"],
        "policyengine_us_version": bundle["model_version"],
        "policyengine_us_data_build_id": bundle["certified_data_build_id"],
        "policyengine_us_dataset": bundle["default_dataset"],
        "policyengine_us_dataset_uri": bundle["default_dataset_uri"],
        "policyengine_us_data_artifact_sha256": bundle[
            "certified_data_artifact_sha256"
        ],
    }
    if regenerated:
        refresh["regenerated_at_utc"] = regenerated
    return refresh


NUMBER_WORDS = {
    1: "one",
    2: "two",
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
    10: "ten",
    11: "eleven",
    12: "twelve",
}
# The engine upgrade's modules: the publication conventions re-expressed for
# the new engine (latest_c_*.py), the module composing them, and the adapter
# that keeps Maryland county income tax out of the state income tax output.
CONVENTION_MODULE_PREFIX = "latest_c_"
CONVENTIONS_COMPOSER = "latest_conventions.py"
OUTPUT_SCOPE_ADAPTERS = ("latest_md_local_output_scope.py",)
# The scenario builder's alias the upgrade records: stated usual weekly hours
# also reach the input SNAP's work rules read.
STATED_HOURS_INPUT = "weekly_hours_worked_before_lsr"
# The later builder pins the same household construction, composing the
# inherited conventions through latest_final.py and pinning its sales-tax
# table alongside the modules.
UPGRADE_SUPPORT_MODULES = {"latest_final.py", "r19_irs_sales_tax_2025.json"}
# Where each pinned module's bytes are committed: the conventions, composer,
# adapter and latest_final.py under the 2026-09-28 fixes, the sales-tax table
# under the 2026-09-22 ones. An entry without a path (the 2026-09-29 form)
# names a 2026-09-28 fix.
UPGRADE_FIXES_DIR = "reference_audit/2026-09-28/fixes"
UPGRADE_MODULE_PATHS = {
    "r19_irs_sales_tax_2025.json": (
        "reference_audit/2026-09-22/fixes/r19_irs_sales_tax_2025.json"
    ),
}
# The past releases' later builder notes, oldest first. Each builder builds
# households as the 2026-09-29 upgrade did and pins the same inherited setup. The
# sidecar retains all earlier revisions, so their notes must remain valid. The list
# is closed: a release after these is recognized by its own sidecar
# (upgrade_builder_folder), and adds nothing here.
UPGRADE_BUILDERS = tuple(
    builder_note(f"reference_audit/{folder}")
    for folder in (
        "2026-10-09-engine-upgrade",
        "2026-10-12-engine-upgrade",
        "2026-10-22-engine-upgrade",
        "2026-12-03-engine-upgrade",
        "2026-12-06-engine-upgrade",
        "2026-12-12-engine-upgrade",
        "2026-12-17-engine-upgrade",
        "2026-12-18-engine-upgrade",
        "2026-12-20-engine-upgrade",
    )
)
UPGRADE_BUILDER = UPGRADE_BUILDERS[-1]


def upgrade_builder_folder(upgrade: dict) -> str | None:
    """The audit folder whose builder made an ``engine_upgrade`` revision, or None
    when its note is not a later upgrade builder's.

    A past release's note is enough. After those, the revision has to come from the
    builder it names: the sha256 it recorded (provenance.builder_sha256) must be that
    of the script committed in the folder.
    """
    note = upgrade.get("builder")
    if note in UPGRADE_BUILDERS:
        return note.split("/scripts/")[0]
    folder = builder_folder(note)
    if folder is None:
        return None
    provenance = upgrade.get("provenance")
    pinned = provenance.get("builder_sha256") if isinstance(provenance, dict) else None
    committed = committed_sha256(f"{folder}/{BUILDER_SCRIPT}")
    if committed is None or pinned != committed:
        raise SystemExit(
            f"the engine_upgrade revision says {folder}/{BUILDER_SCRIPT} built it at "
            f"sha256 {pinned!r}, but the committed script is {committed}"
        )
    return folder


def read_reference_engine_setup() -> dict[str, int]:
    """What each scored reference depends on beyond the engine and the
    household's inputs, as the sidecar's engine_upgrade revision pins it.

    Raises when the revision's modules or builder note are not the ones the
    manifest's reproducibility note describes, so the note cannot drift from
    the record.
    """
    meta = json.loads(REFERENCE_META_SOURCE.read_text())
    if not isinstance(meta, dict):
        raise SystemExit("the reference sidecar must be an object")
    revisions = meta.get("revisions", [])
    if not isinstance(revisions, list) or any(
        not isinstance(revision, dict) for revision in revisions
    ):
        raise SystemExit("the reference sidecar revisions must be a list of objects")
    upgrades = [
        revision for revision in revisions if revision.get("kind") == "engine_upgrade"
    ]
    if not upgrades or revisions[-1] is not upgrades[-1]:
        raise SystemExit("the reference sidecar needs a final engine_upgrade revision")
    upgrade = upgrades[-1]
    fix_modules = upgrade.get("fix_modules")
    if not isinstance(fix_modules, list):
        raise SystemExit("engine_upgrade fix_modules must be a list of module objects")
    for index, entry in enumerate(fix_modules):
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("module"), str)
            or not entry["module"].strip()
        ):
            raise SystemExit(
                f"engine_upgrade fix_modules[{index}] needs a nonempty string module"
            )
    modules = [entry["module"] for entry in fix_modules]
    twice = sorted({m for m in modules if modules.count(m) > 1})
    if twice:
        raise SystemExit(f"engine_upgrade fix_modules lists {twice} more than once")
    conventions = [m for m in modules if m.startswith(CONVENTION_MODULE_PREFIX)]
    others = sorted(set(modules) - set(conventions))
    expected = {CONVENTIONS_COMPOSER, *OUTPUT_SCOPE_ADAPTERS}
    if others not in (sorted(expected), sorted(expected | UPGRADE_SUPPORT_MODULES)):
        raise SystemExit(f"unexpected engine_upgrade fix_modules: {others}")
    builder = upgrade.get("builder", "")
    if not isinstance(builder, str):
        raise SystemExit("the engine_upgrade builder note must be a string")
    inherited_builder = (
        upgrade_builder_folder(upgrade) is not None
        and set(others) == expected | UPGRADE_SUPPORT_MODULES
        and any(
            isinstance(previous.get("builder"), str)
            and STATED_HOURS_INPUT in previous["builder"]
            for previous in upgrades[:-1]
        )
    )
    if STATED_HOURS_INPUT not in builder and not inherited_builder:
        raise SystemExit("the engine_upgrade builder note names no stated-hours alias")
    verify_fix_module_pins(
        fix_modules,
        upgrades[:-1] if inherited_builder else [],
        upgrade_builder_folder(upgrade) if inherited_builder else None,
    )
    verify_regeneration_target_pins(upgrade)
    return {
        "convention_count": len(conventions),
        "output_scope_adapter_count": len(OUTPUT_SCOPE_ADAPTERS),
    }


# The repository this script is committed in: where the fix modules' bytes
# are read, even when a test points ROOT at a scratch copy.
SOURCE_REPOSITORY = Path(__file__).resolve().parents[1]


def committed_sha256(path: str) -> str | None:
    """The sha256 of a file's bytes as committed at HEAD, or None."""
    shown = subprocess.run(
        ["git", "show", f"HEAD:{path}"],
        cwd=SOURCE_REPOSITORY,
        check=False,
        capture_output=True,
    )
    return sha256_bytes(shown.stdout) if shown.returncode == 0 else None


def verify_fix_module_pins(
    fix_modules: list[dict], earlier: list[dict], folder: str | None = None
) -> None:
    """Each module the final engine_upgrade revision pins is the file its path
    names, at the bytes committed there, so the published reproduction pin is
    the one that ran: the path is the module's (UPGRADE_MODULE_PATHS, else
    under UPGRADE_FIXES_DIR) and the sha256 the committed file's. A later
    upgrade that inherits the conventions (``earlier``, the upgrades before
    it) also keeps the earlier upgrades' modules at their earlier pins, and
    their convention set. It may add conventions of its own, each committed in
    its audit ``folder``'s fixes/."""
    known = {
        item["module"]: item.get("path", f"{UPGRADE_FIXES_DIR}/{item['module']}")
        for previous in earlier
        for item in previous.get("fix_modules") or []
        if isinstance(item, dict)
        and str(item.get("module")).startswith(CONVENTION_MODULE_PREFIX)
    }
    own = {
        entry["module"]: entry["path"]
        for entry in fix_modules
        if folder is not None
        and entry["module"].startswith(CONVENTION_MODULE_PREFIX)
        and entry["module"] not in known
        and entry.get("path") == f"{folder}/fixes/{entry['module']}"
    }
    paths = {**UPGRADE_MODULE_PATHS, **known, **own}
    for entry in fix_modules:
        module = entry["module"]
        expected = paths.get(module, f"{UPGRADE_FIXES_DIR}/{module}")
        path = entry.get("path", expected)
        if path != expected:
            raise SystemExit(
                f"engine_upgrade fix_modules {module} names path {path!r}, "
                f"not {expected}"
            )
        pinned = entry.get("sha256")
        if not isinstance(pinned, str) or pinned != committed_sha256(path):
            raise SystemExit(
                f"engine_upgrade fix_modules {module} pins sha256 {pinned!r}, not the "
                f"bytes committed at {path}"
            )
    pins = {entry["module"]: entry["sha256"] for entry in fix_modules}
    for previous in earlier:
        before = previous.get("fix_modules")
        if not isinstance(before, list) or not all(
            isinstance(item, dict) and isinstance(item.get("module"), str)
            for item in before
        ):
            raise SystemExit("an earlier engine_upgrade's fix_modules are malformed")
        for item in before:
            if pins.get(item["module"]) != item.get("sha256"):
                raise SystemExit(
                    f"engine_upgrade fix_modules {item['module']} is not the earlier "
                    "upgrade's pin it inherits"
                )
    if earlier:
        inherited = {
            item["module"]
            for item in earlier[-1]["fix_modules"]
            if item["module"].startswith(CONVENTION_MODULE_PREFIX)
        }
        latest = {m for m in pins if m.startswith(CONVENTION_MODULE_PREFIX)}
        if inherited != latest - set(own):
            raise SystemExit(
                "the engine_upgrade conventions are not the earlier upgrade's: "
                f"{sorted(inherited ^ (latest - set(own)))}"
            )


# Where an engine upgrade's regeneration targets find the audited fix modules
# they apply (a "fix_modules" target; build_references_upgrade.py).
AUDIT_FIXES_DIR = "reference_audit/2026-09-22/fixes"


def verify_regeneration_target_pins(upgrade: dict) -> None:
    """Each regenerated output held to the audit's fix modules publishes the
    bytes that ran: every module and sibling its target pins is the file
    committed under AUDIT_FIXES_DIR (or at the path it names, in an upgrade
    audit's own fixes/), and its evidence file is the committed
    one. The builder and driver check this before the install; the freeze
    checks what the published sidecar says."""
    for entry in upgrade.get("regenerated_exclusions", []):
        target = entry.get("target") or {}
        if target.get("kind") != "fix_modules":
            continue
        key = f"{entry.get('scenario_id')}|{entry.get('variable')}"
        pins = [*target.get("modules", []), *target.get("dependencies", [])]
        if not target.get("modules"):
            raise SystemExit(f"regenerated {key}: a fix_modules target pins no module")
        for item in pins:
            # A module an upgrade audit adds after 2026-09-22 names its own
            # path, in that audit's fixes/ (the 2026-10-12 builder's
            # fix_location); every other module is under AUDIT_FIXES_DIR.
            path = item.get("path") or f"{AUDIT_FIXES_DIR}/{item.get('module')}"
            if not re.fullmatch(
                r"reference_audit/[0-9a-z-]+/fixes/"
                + re.escape(str(item.get("module"))),
                path,
            ):
                raise SystemExit(
                    f"regenerated {key}: {item.get('module')} names path {path!r}, "
                    "not an audit's fixes/ directory"
                )
            committed = committed_sha256(path)
            if committed is None or item.get("sha256") != committed:
                raise SystemExit(
                    f"regenerated {key}: {item.get('module')} is not pinned at the "
                    f"bytes committed at {path}"
                )
        evidence = target.get("evidence")
        committed = committed_sha256(evidence) if isinstance(evidence, str) else None
        if committed is None or target.get("evidence_sha256") != committed:
            raise SystemExit(
                f"regenerated {key}: its evidence {evidence!r} is not pinned at the "
                "committed bytes"
            )


def read_household_dataset() -> dict[str, str]:
    """The certified dataset build the benchmark households were drawn from.

    The scenario draw records it in scenarios.csv.meta.json. The reference
    sidecar's bundle names the reference runtime's default dataset instead,
    which computing a household's references never reads: each reference comes
    from ``policyengine_us.Simulation`` on the household's own listed inputs.
    """
    meta = json.loads((RUN_DEST / "scenarios.csv.meta.json").read_text())
    bundle = meta["policyengine_bundles"]["us"]
    return {
        "source": f"runs/{RUN_LABEL}/scenarios.csv.meta.json",
        "policyengine_us_data_build_id": bundle["certified_data_build_id"],
        "policyengine_us_dataset": bundle["default_dataset"],
        "policyengine_us_dataset_uri": bundle["default_dataset_uri"],
        "policyengine_us_data_artifact_sha256": bundle[
            "certified_data_artifact_sha256"
        ],
    }


def prompt_payload_sha256() -> str:
    """Hash the snapshot prompts exactly as the snapshot test recomputes them."""
    data = read_run_payload(RUN_DEST)
    prompts = {
        scenario_id: scenario.get("prompt")
        for scenario_id, scenario in sorted(data["scenarios"].items())
    }
    payload = json.dumps(prompts, separators=(",", ":"), sort_keys=True).encode()
    return sha256_bytes(payload)


def build_manifest(
    run_files: dict[str, str],
    committed: dict[str, str],
    annotation_files: dict[str, str],
    response_window: str,
) -> dict:
    reference_refresh = read_reference_refresh()
    engine_setup = read_reference_engine_setup()
    household_dataset = read_household_dataset()
    data_json_sha = run_files[PAYLOAD_NAME]
    country_payload = read_run_payload(RUN_DEST)
    model_count = sum(
        row["condition"] == "no_tools" for row in country_payload["modelStats"]
    )
    annotation_row_count = len(
        read_csv(ANNOTATIONS_DEST / "us_audit_row_annotations.csv")
    )

    population_weight_path = ROOT / "policybench" / "population_weights.json"
    pointer = json.loads((ROOT / "app" / "src" / "data.artifact.json").read_text())

    return {
        "description": (
            f"The {SNAPSHOT_DATE} scored manuscript snapshot reports the "
            "household-impact-weighted exact-match rate as its headline metric."
        ),
        "snapshot_date": SNAPSHOT_DATE,
        "policy_period": {"us": "tax year 2026"},
        "live_dashboard_note": (
            "The live dashboard payload is a published release asset; the "
            "committed pointer app/src/data.artifact.json must reference the "
            "artifact pinned under live_dashboard_artifact. The separate "
            "published_dashboard_artifact freezes the combined export of the "
            "source run data.json files listed under source_run_artifacts. A "
            "later publication may advance the live entry without changing "
            "the frozen pin."
        ),
        "source_run_labels": {"us": RUN_LABEL},
        "source_run_artifacts": {
            "note": (
                "Compact copies of run outputs used to verify this snapshot. "
                "The run data.json retains parsed scenario predictions, "
                "explanations, summaries, heatmaps, and PolicyEngine runtime "
                "metadata used by the dashboard. predictions.csv.gz is a "
                "deterministic gzip of the run's raw provider responses."
            ),
            RUN_LABEL: {
                "path": f"paper/snapshot/{SNAPSHOT_DIR_NAME}/runs/{RUN_LABEL}",
                "prompt_payload_sha256": prompt_payload_sha256(),
                "files": run_files,
            },
        },
        "committed_snapshot_artifacts": committed,
        "rendered_paper_artifacts": _existing_rendered_paper_artifacts(),
        "reproducibility_notes": [
            "The top-level scenario, reference-output, and impact-summary CSVs "
            "are byte-identical to the corresponding compact source-run "
            "artifacts copied under "
            f"paper/snapshot/{SNAPSHOT_DIR_NAME}/runs/.",
            "Model responses were collected in waves between "
            f"{_response_window_phrase(response_window)}, as models were "
            "added to the board; each model's full 100-household run is a "
            "single consistent wave. PolicyBench "
            f"{reference_source(reference_refresh['policyengine_us_version'])} "
            "policyengine_us.Simulation from "
            f"policyengine-us {reference_refresh['policyengine_us_version']}, "
            "using the household's own listed inputs, the "
            f"{NUMBER_WORDS[engine_setup['convention_count']]} publication "
            "conventions, the Maryland output-scope adapter and the scenario "
            "builder's stated-hours alias, as the reference sidecar's "
            "engine_upgrade revision pins them (fix_modules, builder); "
            f"policyengine.py {reference_refresh['policyengine_version']} is "
            "recorded for provenance only. The households were drawn from the "
            "certified PolicyEngine US populace dataset "
            f"({household_dataset['policyengine_us_data_build_id']}, "
            f"{household_dataset['policyengine_us_dataset']}), as "
            "scenarios.csv.meta.json records (household_dataset); the "
            "reference_output_refresh dataset fields name the reference "
            "runtime's default dataset, which reference computation does not "
            "read.",
            *reference_answer_notes(),
            "Canonical prediction files include parser recovery. Later "
            "waves ran under the resumable supervised runner, which retries "
            "failed or timed-out scenarios in bounded rounds; every model's "
            "canonical file covers all 100 households.",
            "Raw provider responses are retained in the compressed source-run "
            "predictions.csv.gz file wherever the transport exposed them; "
            "Claude Fable 5's rows, rebuilt from release dashboard-data-20260701 "
            "without their raw payloads (that release's "
            "claude-fable-5-predictions.csv.gz asset keeps them), and 64 Kimi "
            "K3 parse failures carry none. The separate "
            "LiteLLM cache remains "
            "local-only because it is a generated request cache, not the "
            "canonical snapshot artifact.",
            "The frozen scenarios.csv source_dataset column carries a stale "
            "enhanced_cps_2024 label from the pre-#77 scenario generator; the "
            "run metadata (scenarios.csv.meta.json) records the "
            "populace_us_2024 build actually loaded.",
            "Model APIs and upstream model aliases may change after the "
            f"recorded {response_window} response window, so exact "
            "reruns can diverge even with the committed household inputs, "
            "reference outputs, parsed dashboard export, and analysis "
            "summaries.",
        ],
        "scope": {
            "households": {"us": len(country_payload["scenarios"])},
            "output_groups": {"us": len(country_payload["programStats"])},
            "models": model_count,
            "condition": (
                "No tools, no web access; structured responses carrying a "
                "numeric answer and an explanation for every requested "
                "output, sent whole-scenario or in one- or three-output "
                "subsets per model as recorded in model_serving_config.json."
            ),
        },
        "model_response_date": response_window,
        "reference_output_refresh": reference_refresh,
        "household_dataset": household_dataset,
        "files": [
            {
                "path": f"runs/{RUN_LABEL}/{PAYLOAD_NAME}",
                "sha256": data_json_sha,
            }
        ],
        "response_retry_artifacts": {
            "path": f"paper/snapshot/{SNAPSHOT_DIR_NAME}/response_retries",
            "note": (
                "No separate whole-response retry artifacts exist for this "
                "snapshot; the supervised runner's bounded per-scenario retry "
                "rounds are folded into each model's canonical predictions."
            ),
            "files": {},
        },
        "row_repair_artifacts": {
            "path": f"paper/snapshot/{SNAPSHOT_DIR_NAME}/row_repairs",
            "note": (
                "No bulk row-repair artifacts exist for this snapshot; "
                "row-level repairs are folded into each model's canonical "
                "predictions."
            ),
            "files": {},
        },
        "audit_annotation_artifacts": {
            "path": f"annotations/{RUN_LABEL}",
            "note": (
                "Model-assisted, developer-adjudicated row and case audit "
                f"annotations for the {annotation_row_count:,} prediction "
                "rows selected because their legacy threshold score was below "
                "1. This audit universe is not identical to the exact-match "
                "or bounded-score miss sets. "
                + (
                    "Judge-produced diagnoses cover unchanged substantive cases. "
                    "The developer resolved 077 SNAP and 095 New Jersey refundable "
                    "credits against corrected references under separate independent "
                    "review. The four exclusions without substantive misses carry "
                    "prediction-grid evidence in us_adjudications.json. Excluded "
                    "misses retain annotations, including the parse failure for 074. "
                    if DEVELOPER_RESOLUTIONS is not None
                    else "The annotations were produced "
                    "under the decisive-diagnosis contract "
                    "(per-model diagnoses grounded in engine facts; hedged "
                    "verdicts mechanically rejected and re-judged). Row-level "
                    "failure_source values on scored outputs are llm_error for "
                    "substantive misses, parse_contract_failure for missing or "
                    "unparseable answers, and budget_exhausted_at_ceiling for "
                    "answers left blank after reaching the model's output-token "
                    "ceiling (excluded-output rows carry descriptive exclusion "
                    "classes unless unparsed or ceiling-exhausted); zero rows "
                    "are reference-suspect. "
                )
                + "Case notes are "
                "stored as us_case_notes.csv with case_failure_sources / "
                "case_failure_subtypes columns. Reference narratives the "
                "judge and dashboard display are frozen as "
                "us_case_reference_explanations.csv. Judge provenance per "
                "case is tallied under judge_provenance."
            ),
            "files": annotation_files,
            "judge_provenance": audit_judge_provenance(),
            "developer_adjudications": developer_adjudications_block(),
            **(
                {"developer_resolutions": DEVELOPER_RESOLUTIONS}
                if DEVELOPER_RESOLUTIONS is not None
                else {}
            ),
        },
        "reference_exclusions": reference_exclusions_block(),
        **reference_readings_block(),
        "population_weight_artifact": {
            "path": "policybench/population_weights.json",
            "sha256": sha256_file(population_weight_path),
            "note": (
                "Output weights for the household and aggregate scoring views. "
                "US weights use the certified PolicyEngine US populace dataset "
                "with formula-owned benchmark output inputs cleared before "
                "calculation. These weights are fixed for scoring the "
                "100-household snapshot."
            ),
        },
        "published_dashboard_artifact": PUBLISHED_DASHBOARD_ARTIFACT,
        "live_dashboard_artifact": {
            "tag": pointer["tag"],
            "asset": pointer["asset"],
            "url": pointer["url"],
            "sha256": pointer["sha256"],
            "bytes": pointer["bytes"],
            "derivation": (
                "At freeze time the live artifact equals the frozen "
                "published_dashboard_artifact: the combined export of the "
                "source-run data.json listed under source_run_artifacts. "
                "Annotation-class republishes may advance this entry ahead "
                "of the frozen pin without changing any score."
            ),
        },
    }


# Served paper artifacts the manifest pins under ``rendered_paper_artifacts``.
PUBLIC_PAPER_DIR = ROOT / "app" / "public" / "paper"
PUBLIC_PAPER_PDF = PUBLIC_PAPER_DIR / "policybench.pdf"
PUBLIC_PAPER_WEB_DIR = PUBLIC_PAPER_DIR / "web"
# What the /paper page shows about the embedded manuscript: the snapshot date
# and response window it names and the ``?v=`` keys on the manuscript URLs,
# derived from the manifest instead of kept by hand in page.tsx.
APP_PAPER_SNAPSHOT = ROOT / "app" / "src" / "paperSnapshot.json"


def rendered_paper_artifacts() -> dict:
    """Compute the ``rendered_paper_artifacts`` block from the served files.

    Reads the published manuscript under ``app/public/paper/`` (the PDF and every
    file in the ``web/`` bundle) and returns the block with fresh sha256 hashes.
    Deterministic and idempotent: re-running on the same rendered output yields
    the same block. The web ``files`` map is keyed by each file's path relative
    to ``web/`` with POSIX separators, matching the committed manifest contract
    that ``tests/test_snapshot_artifacts.py`` verifies.
    """
    if not PUBLIC_PAPER_PDF.exists():
        raise SystemExit(
            f"Rendered PDF not found: {PUBLIC_PAPER_PDF.relative_to(ROOT)}. "
            "Render the paper before re-pinning rendered hashes."
        )
    if not PUBLIC_PAPER_WEB_DIR.exists():
        raise SystemExit(
            f"Rendered web bundle not found: {PUBLIC_PAPER_WEB_DIR.relative_to(ROOT)}."
        )

    web_files = {
        path.relative_to(PUBLIC_PAPER_WEB_DIR).as_posix(): sha256_file(path)
        for path in PUBLIC_PAPER_WEB_DIR.rglob("*")
        if path.is_file()
    }
    return {
        "pdf": {
            "path": str(PUBLIC_PAPER_PDF.relative_to(ROOT).as_posix()),
            "sha256": sha256_file(PUBLIC_PAPER_PDF),
        },
        "web": {
            "path": str(PUBLIC_PAPER_WEB_DIR.relative_to(ROOT).as_posix()),
            "files": dict(sorted(web_files.items())),
        },
    }


def app_paper_snapshot(manifest: dict) -> dict:
    """The /paper page's view of the manifest: dates and cache keys.

    The keys are the first 12 hex digits of the served ``index.html`` and PDF
    hashes the manifest pins, so they change whenever a render changes either
    served file.
    """
    rendered = manifest["rendered_paper_artifacts"]
    return {
        "pdfVersion": rendered["pdf"]["sha256"][:12],
        "responseWindow": _response_window_phrase(manifest["model_response_date"]),
        "snapshotDate": manifest["snapshot_date"],
        "webVersion": rendered["web"]["files"]["index.html"][:12],
    }


def write_app_paper_snapshot(manifest: dict) -> None:
    APP_PAPER_SNAPSHOT.write_text(
        json.dumps(app_paper_snapshot(manifest), indent=2, sort_keys=True) + "\n"
    )


def _existing_rendered_paper_artifacts() -> dict:
    """Return the rendered-paper block currently recorded in the manifest."""
    current = json.loads((SNAPSHOT_DIR / "manifest.json").read_text())
    return current["rendered_paper_artifacts"]


def repin_rendered_paper_artifacts() -> dict:
    """Rewrite ONLY the ``rendered_paper_artifacts`` block from served files.

    Loads the committed manifest, replaces that single block with freshly
    computed hashes from ``app/public/paper/``, and writes it back using the same
    serialization the full freeze uses (``indent=2``, ``sort_keys=True``,
    trailing newline). Every other manifest block is preserved byte-for-byte, so
    the finalized snapshot blocks and their passing tests are untouched.
    """
    manifest_path = SNAPSHOT_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    block = rendered_paper_artifacts()
    manifest["rendered_paper_artifacts"] = block
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    write_app_paper_snapshot(manifest)
    return block


def main() -> None:
    refuse_reasoning_effort_override("The snapshot freeze")
    if not SOURCE_RUN.exists():
        raise SystemExit(f"Source run not found: {SOURCE_RUN}")
    if not PUBLISHED_DASHBOARD_SOURCE.exists():
        raise SystemExit(f"Published dashboard not found: {PUBLISHED_DASHBOARD_SOURCE}")
    if not REFERENCE_META_SOURCE.exists():
        raise SystemExit(f"Reference metadata not found: {REFERENCE_META_SOURCE}")
    # Dated from the rows freeze_run gzips into the snapshot, before any write.
    response_window = model_response_window(
        SOURCE_US / "predictions.csv", MODEL_RESPONSE_START, MODEL_RESPONSE_DATE
    )

    validated_run = validate_run_inputs()
    # Cleanup below is the first write; refuse an unwritable committed CSV first.
    check_committed_artifacts_writable()
    remove_stale_artifacts()
    run_files = freeze_run(validated_run)
    committed = freeze_committed_artifacts()
    annotation_files = freeze_annotations()

    manifest = build_manifest(run_files, committed, annotation_files, response_window)
    # Pin the rendered-paper block to the served files. Falls back to the block
    # already recorded in the manifest when the paper has not been rendered yet.
    try:
        manifest["rendered_paper_artifacts"] = rendered_paper_artifacts()
    except SystemExit:
        manifest["rendered_paper_artifacts"] = _existing_rendered_paper_artifacts()

    (SNAPSHOT_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    )
    write_app_paper_snapshot(manifest)

    print(f"Froze snapshot run: {RUN_LABEL}")
    print(f"  run dir:      {RUN_DEST.relative_to(ROOT)}")
    print(f"  annotations:  {ANNOTATIONS_DEST.relative_to(ROOT)}")
    print(f"  committed:    {', '.join(sorted(committed))}")
    print(f"  manifest:     {(SNAPSHOT_DIR / 'manifest.json').relative_to(ROOT)}")


if __name__ == "__main__":
    import sys

    # ``--rendered-only`` re-pins just the rendered-paper hashes from
    # app/public/paper/ without re-freezing the run data (which needs results/
    # and would rewrite the finalized snapshot blocks). The full freeze remains
    # the default.
    if "--rendered-only" in sys.argv[1:]:
        block = repin_rendered_paper_artifacts()
        n_web = len(block["web"]["files"])
        print("Re-pinned rendered_paper_artifacts from app/public/paper")
        print(f"  pdf sha256:   {block['pdf']['sha256']}")
        print(f"  web files:    {n_web}")
        print(f"  app snapshot: {APP_PAPER_SNAPSHOT.relative_to(ROOT)}")
        print(f"  manifest:     {(SNAPSHOT_DIR / 'manifest.json').relative_to(ROOT)}")
    else:
        main()
