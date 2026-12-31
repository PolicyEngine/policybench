"""Checks that published note prose stays tied to committed evidence."""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import date, datetime, timezone
from fractions import Fraction
from functools import cache
from pathlib import Path

import pytest

from policybench.snapshot_payload import read_run_payload, run_payload_path

ROOT = Path(__file__).resolve().parents[1]
NOTES_DIR = ROOT / "app/src/notes"
RUN_DIR = (
    ROOT / "paper/snapshot/20260501/runs/"
    "us_full_run_20260612_policyengine_4_16_1_populace"
)
PREDICTIONS_PATH = RUN_DIR / "predictions.csv.gz"
REFERENCES_PATH = RUN_DIR / "reference_outputs.csv"
REFERENCE_META_PATH = RUN_DIR / "reference_outputs.csv.meta.json"
PATHWAYS_PATH = ROOT / "notes/data/snap_pathways_20260901.csv"
PATHWAYS_META_PATH = PATHWAYS_PATH.with_suffix(PATHWAYS_PATH.suffix + ".meta.json")
SENSITIVITY_PATH = ROOT / "sensitivity/data/claude-fable-5-1-thinking.json"
SENSITIVITY_NOTE_PATH = ROOT / "sensitivity/claude-thinking-2026-08.md"

CLAUDE_NOTE = "2026-09-01-claude-fable-5-1-added"
SNAP_NOTE = "2026-09-03-six-snap-households"
ASTRA_NOTE = "2026-09-05-gpt-6-astra-debuts-second"
SOL6_NOTE = "2026-09-22-gpt-6-sol-debuts-first"
AUDIT_NOTE = "2026-09-22-reference-audit"
EXCLUSIONS_PATH = RUN_DIR / "reference_exclusions.json"
ADJUDICATIONS_PATH = (
    ROOT
    / "annotations"
    / "us_full_run_20260612_policyengine_4_16_1_populace"
    / "us_adjudications.json"
)
CLAUDE_THINKING_SENSITIVITY_PATH = (
    ROOT / "sensitivity/data/claude-thinking-2026-08.json"
)
ASTRA_ROWS_PATH = ROOT / "notes/data/astra_vs_sol_20260905.csv"
TOP_MODELS = ("gpt-5.6-sol", "claude-fable-5.1", "kimi-k3")
# `{key}`, or `{key:words}`, which the app renders as a word for a whole
# number under ten (NotesContent.tsx).
PLACEHOLDER = re.compile(r"\{([A-Za-z][A-Za-z0-9]*)(?::words)?\}")

csv.field_size_limit(sys.maxsize)


def _load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as source:
        return json.load(source)


def _note(slug: str) -> dict:
    return _load_json(NOTES_DIR / f"{slug}.json")


SNAPSHOT_DIR = ROOT / "paper/snapshot/20260501"


@cache
def _payload_at(root: Path) -> dict:
    """The run payload of the snapshot tree under ``root`` (this checkout, or
    a commit's snapshot from ``_snapshot_root``)."""
    return read_run_payload(_in(root, RUN_DIR))


@cache
def _dashboard() -> dict:
    return _payload_at(ROOT)


@cache
def _frozen_release() -> str:
    manifest = _load_json(ROOT / "paper/snapshot/20260501/manifest.json")
    return manifest["published_dashboard_artifact"]["tag"]


def _in(root: Path, path: Path) -> Path:
    """A snapshot file as the tree under ``root`` holds it."""
    assert path.is_relative_to(SNAPSHOT_DIR), path
    return root / path.relative_to(ROOT)


@cache
def _snapshot_root(commit: str) -> Path:
    """A scratch tree holding paper/snapshot/20260501 exactly as ``commit`` has
    it, removed when the session exits. CI checks out full history."""
    import atexit
    import shutil
    import subprocess
    import tempfile

    def git(*args: str) -> bytes:
        shown = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True)
        assert shown.returncode == 0, (
            f"the snapshot at {commit[:8]} needs git history; fetch full "
            "history. " + shown.stderr.decode()
        )
        return shown.stdout

    snapshot = SNAPSHOT_DIR.relative_to(ROOT).as_posix()
    listed = git("ls-tree", "-r", "--name-only", commit, snapshot)
    root = Path(tempfile.mkdtemp(prefix=f"policybench-snapshot-{commit[:8]}-"))
    atexit.register(shutil.rmtree, root, ignore_errors=True)
    for name in listed.decode().splitlines():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(git("show", f"{commit}:{name}"))
    return root


def _release_tag(root: Path) -> str:
    """The tag the snapshot under ``root`` freezes, after checking that its
    manifest pins the payload the tree holds."""
    manifest = _load_json(_in(root, SNAPSHOT_DIR / "manifest.json"))
    payload = run_payload_path(_in(root, RUN_DIR))
    assert manifest["files"] == [
        {
            "path": payload.relative_to(_in(root, SNAPSHOT_DIR)).as_posix(),
            "sha256": _sha256_file(payload),
        }
    ]
    return manifest["published_dashboard_artifact"]["tag"]


# A note keeps the release its facts were checked against. Facts of a note on
# the frozen release are recomputed from this checkout's snapshot. A note on a
# superseded release whose freezing commit RELEASE_COMMITS names is recomputed
# from the snapshot that commit holds; an older one keeps the facts verified
# when its release was frozen (git history holds the run).
SUPERSEDED_RELEASES = {
    "dashboard-data-20260901c": "2026-09-01",
    "dashboard-data-20260905c": "2026-09-05",
    # Superseded by dashboard-data-20260922b, which excluded one more output
    # (scenario_045 SNAP, root cause r33) on the same 42-model snapshot.
    "dashboard-data-20260922": "2026-09-22",
    # Superseded by dashboard-data-20260922c, which regenerates that output
    # with r33's fix (policyengine-us#9586, merged 2026-09-24).
    "dashboard-data-20260922b": "2026-09-22",
    # Superseded by dashboard-data-20260929, which adds three models and moves
    # the references to policyengine-us 2.15.17.
    "dashboard-data-20260922c": "2026-09-22",
    # Superseded by dashboard-data-20260930, which adds GPT-6.1 Sol on the
    # same references and exclusions. Its note's facts are still recomputed,
    # from the snapshot its own commit holds (RELEASE_20260929_COMMIT).
    "dashboard-data-20260929": "2026-09-29",
    # Superseded by dashboard-data-20261006, which stops scoring eight tax
    # outputs on the same references, predictions and board snapshot. The
    # October 5 BBCE note's facts are still recomputed, from the snapshot its
    # commit holds (RELEASE_20260930_COMMIT).
    "dashboard-data-20260930": "2026-09-30",
    # Superseded by dashboard-data-20261010, which adds Claude Haiku 5.5 and
    # moves the references to the policyengine-us release that fixes engine
    # defects behind exclusions. Its note's facts are still recomputed, from
    # the snapshot its commit holds (RELEASE_20261006_COMMIT).
    "dashboard-data-20261006": "2026-09-30",
    # Superseded by dashboard-data-20261013, which adds Meta's Muse Wonder and
    # moves the references to policyengine-us 2.41.0. The October 10 note's
    # facts are still recomputed, from the snapshot its commit holds
    # (RELEASE_20261010_COMMIT).
    "dashboard-data-20261010": "2026-10-10",
    # Superseded by dashboard-data-20261013b, which re-judged five audit
    # verdicts on the same board: no model, answer, reference or exclusion
    # changed, and every payload section but the five cases' audit text is
    # release 20261013's (tests/test_release_20261013b.py). The Muse Wonder
    # note's facts are recomputed from release 20261013's commit
    # (RELEASE_20261013_COMMIT).
    "dashboard-data-20261013": "2026-10-13",
    # Superseded by dashboard-data-20261014, which adds Gemini 4 Argon and
    # Muse Spark 1.3 on the same references and exclusions. Release 20261013b
    # has no note of its own.
    "dashboard-data-20261013b": "2026-10-13",
    # Superseded by dashboard-data-20261027, which adds GPT-6.1 Terra and moves
    # the references to policyengine-us 2.60.0. The facts of its three notes
    # (October 14, 19 and 20) are still recomputed, from the snapshot its
    # commit holds (RELEASE_20261014_COMMIT).
    "dashboard-data-20261014": "2026-10-14",
    # Superseded by dashboard-data-20261111, which adds Claude Fable 5.2 and
    # stops scoring one Minnesota output on the same references. The October
    # 31 note's facts are still recomputed, from the snapshot its commit holds
    # (RELEASE_20261027_COMMIT).
    "dashboard-data-20261027": "2026-10-27",
    # Superseded by dashboard-data-20261203, which adds Gemini 4 Carbon,
    # Gemini 4 Hydrogen, Gemini 4 Neon, GPT-6.2 Sol and GPT-6.2 Astra and
    # moves the US references to policyengine-us 2.165.7.
    "dashboard-data-20261111": "2026-11-11",
    # Superseded by dashboard-data-20261206, which adds Amazon Ergo 1.0 and
    # moves the US references to policyengine-us 2.173.0.
    "dashboard-data-20261203": "2026-12-03",
    # Superseded by dashboard-data-20261219, which adds GPT-6.3 Astra, moves
    # the US references to policyengine-us 2.238.19, and excludes 93 outputs.
    "dashboard-data-20261206": "2026-12-06",
    # Superseded by dashboard-data-20261220, which adds Gemini Helium, moves
    # the US references to policyengine-us 2.239.12, and applies 12 queued
    # wording amendments.
    "dashboard-data-20261219": "2026-12-19",
    # Superseded by the release that adds Claude Opus 5.6 and Claude Sonnet 5.6, returns
    # the 143 outputs that this one left out, and accepts several answers to a question.
    "dashboard-data-20261220": "2026-12-20",
}
# The frozen release's board snapshot is its manifest's snapshot date.
CURRENT_RELEASE_SNAPSHOT = json.loads((SNAPSHOT_DIR / "manifest.json").read_text())[
    "snapshot_date"
]
# The commit that froze each superseded release whose notes' facts are
# recomputed from git: the merges of #182, #187, #202, #208, #217, #221 and
# #247.
RELEASE_20260929_COMMIT = "d616e67c33b6f80dabf5cb7329f069f9a1de069d"
RELEASE_20260930 = "dashboard-data-20260930"
RELEASE_20260930_COMMIT = "8b4c0ca146bb6f66deba6ce24009d49d70d92df2"
RELEASE_20261006_COMMIT = "9ce4ade8382962a9134860c23f56d92509b5e57f"
RELEASE_20261010 = "dashboard-data-20261010"
RELEASE_20261010_COMMIT = "5a8164a001efb27fa55f47fe7ea26666a0de31f8"
RELEASE_20261013 = "dashboard-data-20261013"
# The squash merge of #217, which froze release dashboard-data-20261013.
RELEASE_20261013_COMMIT = "bc305793c527531e7b3573dc789a436a7bc883d5"
# Release 20261013b: release 20261013's numbers with five audit verdicts
# re-judged (scripts/release_20261013b.py).
RELEASE_20261013B = "dashboard-data-20261013b"
RELEASE_20261014 = "dashboard-data-20261014"
# The squash merge of #221, which froze release dashboard-data-20261014 (#228
# later re-rendered the paper on it; no answer, reference or exclusion moved).
RELEASE_20261014_COMMIT = "bf845cbe4e92de495150c8660c35ea357d996a8c"
RELEASE_20261027 = "dashboard-data-20261027"
# The squash merge of #247, which froze release dashboard-data-20261027 (#209
# later re-rendered the paper on it; no answer, reference or exclusion moved).
RELEASE_20261027_COMMIT = "875fe1f6f59f4d584b500ca193b60838d3bdf14c"
# The squash merge of #260, which froze release dashboard-data-20261111.
RELEASE_20261111_COMMIT = "e61eea4ca98eee51473e86990f5788410d3e028c"
# The squash merge of #326, which froze release dashboard-data-20261203.
RELEASE_20261203_COMMIT = "b49840595777eadeeddacbb59c5d95596d77c149"
# The squash merge of #329, which froze release dashboard-data-20261206.
RELEASE_20261206_COMMIT = "4246d1217d4a58cdf409789c03567c9a30a80fdd"
# The squash merge of #425, which froze release dashboard-data-20261219.
RELEASE_20261219_COMMIT = "842eaa57e44a49ad6f8a317e8b7829b9f0c9f950"
# The squash merge of #426, which froze release dashboard-data-20261220.
RELEASE_20261220_COMMIT = "20fbbb33d9a0e6e46fa0e2ca2ab8385e570210a4"
RELEASE_COMMITS = {
    "dashboard-data-20260929": RELEASE_20260929_COMMIT,
    "dashboard-data-20260930": RELEASE_20260930_COMMIT,
    "dashboard-data-20261006": RELEASE_20261006_COMMIT,
    RELEASE_20261010: RELEASE_20261010_COMMIT,
    RELEASE_20261013: RELEASE_20261013_COMMIT,
    RELEASE_20261014: RELEASE_20261014_COMMIT,
    RELEASE_20261027: RELEASE_20261027_COMMIT,
    "dashboard-data-20261111": RELEASE_20261111_COMMIT,
    "dashboard-data-20261203": RELEASE_20261203_COMMIT,
    "dashboard-data-20261206": RELEASE_20261206_COMMIT,
    "dashboard-data-20261219": RELEASE_20261219_COMMIT,
    "dashboard-data-20261220": RELEASE_20261220_COMMIT,
}


def _paper_snapshot(release: str) -> dict:
    """app/src/paperSnapshot.json as ``release`` left it: at its commit when
    it is superseded, this checkout's while it is the frozen release."""
    import subprocess

    if release not in RELEASE_COMMITS:
        return _load_json(ROOT / "app/src/paperSnapshot.json")
    shown = subprocess.run(
        [
            "git",
            "-C",
            str(ROOT),
            "show",
            f"{RELEASE_COMMITS[release]}:app/src/paperSnapshot.json",
        ],
        capture_output=True,
    )
    assert shown.returncode == 0, shown.stderr.decode()
    return json.loads(shown.stdout)


def _release_root(release: str) -> Path:
    """A tree holding paper/snapshot/20260501 as ``release`` froze it: the
    snapshot of its commit when it is superseded, this checkout while it is
    the frozen release. Checks that the tree's manifest names the release."""
    if release in RELEASE_COMMITS:
        root = _snapshot_root(RELEASE_COMMITS[release])
    else:
        assert release == _frozen_release(), (
            f"{release} is superseded; add the commit that froze it to RELEASE_COMMITS"
        )
        root = ROOT
    assert _release_tag(root) == release
    return root


@cache
def _snap_predictions() -> dict[str, list[dict[str, str]]]:
    rows = {model: [] for model in TOP_MODELS}
    with gzip.open(PREDICTIONS_PATH, "rt", encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            if row["variable"] == "snap" and row["model"] in rows:
                rows[row["model"]].append(row)
    assert all(len(model_rows) == 100 for model_rows in rows.values())
    return rows


def _snap_references(path: Path = REFERENCES_PATH) -> dict[str, float]:
    with path.open(encoding="utf-8", newline="") as source:
        return {
            row["scenario_id"]: float(row["value"])
            for row in csv.DictReader(source)
            if row["variable"] == "snap"
        }


def _display_one_decimal(value: float) -> float:
    return float(f"{value:.1f}")


def _sensitivity_row(markdown: str, label: str) -> tuple[float, float]:
    match = re.search(
        rf"^\|\s*{re.escape(label)}\s*\|"
        r"\s*([0-9.]+)\s*\([^)]*\)\s*\|"
        r"\s*(?:\*\*)?([0-9.]+)(?:\*\*)?\s*\|",
        markdown,
        re.MULTILINE,
    )
    assert match is not None
    return float(match.group(1)), float(match.group(2))


def _note_body_text(note: dict) -> list[str]:
    """Return the prose in reading order, keeping each table field separate."""
    parts = list(note["paragraphs"])
    for block in note.get("blocks", []):
        kind = block.get("kind")
        if kind == "heading":
            extra = block.keys() - {"kind", "text"}
            parts.append(block["text"])
        elif kind == "paragraph":
            extra = block.keys() - {"kind", "lead", "text"}
            lead = block.get("lead")
            parts.append(f"{lead} {block['text']}" if lead else block["text"])
        elif kind == "table":
            extra = block.keys() - {"kind", "caption", "columns", "rows", "footnote"}
            parts.append(block["caption"])
            parts.extend(block["columns"])
            for row in block["rows"]:
                row_extra = row.keys() - {"cells", "strong"}
                assert not row_extra, (note["slug"], "unknown row keys", row_extra)
                parts.extend(row["cells"])
            if "footnote" in block:
                parts.append(block["footnote"])
        else:
            raise AssertionError((note["slug"], "unknown block kind", kind))
        assert not extra, (note["slug"], kind, "unknown block keys", extra)
    return parts


def _assert_note_placeholders(note: dict) -> None:
    placeholders = {
        key for part in _note_body_text(note) for key in PLACEHOLDER.findall(part)
    }
    facts = set(note["facts"])
    assert placeholders == facts, (note["slug"], placeholders ^ facts)


@pytest.mark.parametrize("path", sorted(NOTES_DIR.glob("*.json")))
def test_note_schema_and_placeholders(path: Path) -> None:
    note = _load_json(path)
    assert note["slug"] == path.stem
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", note["date"])
    if note["release"] == _frozen_release():
        assert note["boardSnapshot"] == CURRENT_RELEASE_SNAPSHOT
    else:
        assert note["boardSnapshot"] == SUPERSEDED_RELEASES[note["release"]]
    assert note["boardSnapshot"] <= note["date"] or note["release"] != _frozen_release()
    if note["release"] == _frozen_release() and not note.get("metaLabel"):
        bundle = _load_json(REFERENCE_META_PATH)["policyengine_bundles"]["us"]
        engine = f"{bundle['model_package']} {bundle['model_version']}"
        assert note["answerKeyEngine"] == engine
    assert note["paragraphs"]
    assert note["data"]
    _assert_note_placeholders(note)


def _recompute_against_frozen_snapshot(note: dict) -> bool:
    """Whether the note's facts are recomputed here: only when its release is
    the frozen snapshot's. A note on a superseded release keeps the facts that
    were verified when that release was frozen; the test then checks the
    release is one the repository has published."""
    if note["release"] == _frozen_release():
        return True
    assert note["release"] in SUPERSEDED_RELEASES, note["release"]
    return False


def test_claude_fable_note_facts() -> None:
    note = _note(CLAUDE_NOTE)
    if not _recompute_against_frozen_snapshot(note):
        return
    board_rows = [
        row for row in _dashboard()["modelStats"] if row["condition"] == "no_tools"
    ]
    target = next(row for row in board_rows if row["model"] == "claude-fable-5.1")
    sensitivity = _load_json(SENSITIVITY_PATH)
    sensitivity_exact = float(sensitivity["sensitivity"]["exact"])
    markdown = SENSITIVITY_NOTE_PATH.read_text(encoding="utf-8")
    fable5_board, fable5_auto = _sensitivity_row(markdown, "Claude Fable 5")

    derived = {
        "exactRate": _display_one_decimal(target["exact"]),
        "rank": 1 + sum(row["exact"] > target["exact"] for row in board_rows),
        "nModels": len(board_rows),
        "parsed": target["nParsed"],
        "answers": target["n"],
        "autoRate": _display_one_decimal(sensitivity_exact),
        "autoRank": 1 + sum(row["exact"] > sensitivity_exact for row in board_rows),
        "fable5AutoRate": fable5_auto,
        "fable5BoardRate": fable5_board,
        "boardGap": _display_one_decimal(target["exact"] - fable5_board),
    }
    assert note["facts"] == derived
    assert sensitivity["release"] == note["release"]


def _reference_monthly_minimum() -> float:
    entries = _dashboard()["scenarioPredictions"]["scenario_030"]["snap"].values()
    explanation = next(entry["referenceExplanation"] for entry in entries)
    match = re.search(r"minimum allotment of \$([0-9.]+) per month", explanation)
    assert match is not None
    return float(match.group(1))


def _mention_count(rows: list[dict[str, str]], pattern: str) -> int:
    regex = re.compile(pattern, re.IGNORECASE)
    return sum(bool(regex.search(row["explanation"] or "")) for row in rows)


def test_six_snap_households_note_facts() -> None:
    note = _note(SNAP_NOTE)
    if not _recompute_against_frozen_snapshot(note):
        return
    references = _snap_references()
    eligible_ids = {
        scenario_id for scenario_id, value in references.items() if value > 0
    }
    predictions = _snap_predictions()
    denied_by_model = {
        model: {
            row["scenario_id"]
            for row in rows
            if row["scenario_id"] in eligible_ids
            and row["prediction"]
            and float(row["prediction"]) == 0
        }
        for model, rows in predictions.items()
    }
    denied_sets = list(denied_by_model.values())
    assert denied_sets[1:] == denied_sets[:-1]
    denied_ids = sorted(denied_sets[0])
    denied_references = {references[scenario_id] for scenario_id in denied_ids}
    assert len(denied_references) == 1

    with PATHWAYS_PATH.open(encoding="utf-8", newline="") as source:
        pathways = list(csv.DictReader(source))
    assert len(pathways) == 100
    assert all(
        abs(float(row["snap_recomputed"]) - float(row["snap_reference"])) <= 1
        for row in pathways
    )
    assert sum(row["snap_eligible"] == "True" for row in pathways) == len(eligible_ids)
    categorical_rows = [
        row for row in pathways if row["pathway"].startswith("categorical_")
    ]
    categorical_income = [
        row
        for row in pathways
        if row["pathway"] in {"categorical_income", "categorical_both"}
    ]
    categorical_assets = [
        row for row in pathways if row["pathway"] == "categorical_assets"
    ]

    pathway_meta = _load_json(PATHWAYS_META_PATH)
    reference_meta = _load_json(REFERENCE_META_PATH)
    regexes = note["mentionRegexes"]
    derived = {
        "eligibleCount": len(eligible_ids),
        "deniedCount": len(denied_ids),
        "deniedScenarios": denied_ids,
        "referenceAnnual": round(next(iter(denied_references)), 2),
        "referenceMonthly": _reference_monthly_minimum(),
        "categoricalOnlyCount": len(categorical_rows),
        "categoricalIncomeCount": len(categorical_income),
        "categoricalAssetCount": len(categorical_assets),
        "solCategoricalMentions": _mention_count(
            predictions["gpt-5.6-sol"], regexes["categorical"]
        ),
        "solAssetMentions": _mention_count(
            predictions["gpt-5.6-sol"], regexes["assets"]
        ),
        "fableBbceMentions": _mention_count(
            predictions["claude-fable-5.1"], regexes["bbce"]
        ),
        "kimiCategoricalMentions": _mention_count(
            predictions["kimi-k3"], regexes["categorical"]
        ),
        "pathwayEngineVersion": pathway_meta["policyengine_us_version"],
        "referenceEngineVersion": reference_meta["policyengine_bundles"]["us"][
            "model_version"
        ],
    }
    assert note["facts"] == derived


def test_categorical_asset_error_statements() -> None:
    predictions = _snap_predictions()
    with PATHWAYS_PATH.open(encoding="utf-8", newline="") as source:
        asset_rows = {
            row["scenario_id"]: float(row["snap_reference"])
            for row in csv.DictReader(source)
            if row["pathway"] == "categorical_assets"
        }
    assert len(asset_rows) == 4

    errors: dict[str, list[float]] = {}
    for model in ("gpt-5.6-sol", "claude-fable-5.1"):
        model_predictions = {
            row["scenario_id"]: float(row["prediction"]) for row in predictions[model]
        }
        errors[model] = [
            abs(model_predictions[scenario_id] - reference) / reference
            for scenario_id, reference in asset_rows.items()
        ]

    sol_errors = errors["gpt-5.6-sol"]
    fable_errors = errors["claude-fable-5.1"]
    assert sum(error <= 0.01 for error in sol_errors) == 3
    assert sum(0.01 < error <= 0.10 for error in sol_errors) == 1
    assert sum(error <= 0.01 for error in fable_errors) == 4


def _judge_annotations() -> dict[tuple[str, str, str], dict[str, str]]:
    path = (
        ROOT
        / "annotations/us_full_run_20260612_policyengine_4_16_1_populace"
        / "us_audit_row_annotations.csv"
    )
    with path.open(encoding="utf-8", newline="") as source:
        return {
            (row["model"], row["scenario_id"], row["variable"]): row
            for row in csv.DictReader(source)
        }


def test_astra_note_facts() -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    from astra_vs_sol_rows import (
        ASTRA,
        CLUSTER_ESI,
        CLUSTER_MEDICARE,
        CLUSTER_OTHER,
        SOL,
        comparison_rows,
    )

    note = _note(ASTRA_NOTE)
    if not _recompute_against_frozen_snapshot(note):
        return
    payload = _dashboard()
    annotations = _judge_annotations()

    expected_rows = comparison_rows(payload, annotations)
    with ASTRA_ROWS_PATH.open(encoding="utf-8", newline="") as source:
        committed = list(csv.DictReader(source))
    assert [
        (r["scenario_id"], r["variable"], r["direction"], r["cluster"])
        for r in committed
    ] == [
        (r["scenario_id"], r["variable"], r["direction"], r["cluster"])
        for r in expected_rows
    ]

    board_rows = [r for r in payload["modelStats"] if r["condition"] == "no_tools"]
    by_model = {r["model"]: r for r in board_rows}

    def rank(model: str) -> int:
        return 1 + sum(r["exact"] > by_model[model]["exact"] for r in board_rows)

    both_right = both_wrong = 0
    for variables in payload["scenarioPredictions"].values():
        for models in variables.values():
            astra, sol = models.get(ASTRA), models.get(SOL)
            if not astra or not sol or astra.get("scored") is False:
                continue
            hits = (astra.get("exact") == 100, sol.get("exact") == 100)
            both_right += hits == (True, True)
            both_wrong += hits == (False, False)
    astra_only = [r for r in expected_rows if r["direction"] == "astra_only"]
    sol_only = [r for r in expected_rows if r["direction"] == "sol_only"]
    excluded = {
        (e["scenarioId"], e["variable"]) for e in payload["referenceExclusions"]
    }
    regex = re.compile(note["mentionRegexes"]["esi"], re.IGNORECASE)

    def mentions(model: str) -> int:
        return sum(
            bool(regex.search(row["annotation"] or ""))
            for key, row in annotations.items()
            if key[0] == model
        )

    derived = {
        "astraExact": _display_one_decimal(by_model[ASTRA]["exact"]),
        "astraRank": rank(ASTRA),
        "nModels": len(board_rows),
        "solExact": _display_one_decimal(by_model[SOL]["exact"]),
        "fableExact": _display_one_decimal(by_model["claude-fable-5.1"]["exact"]),
        "fableRank": rank("claude-fable-5.1"),
        "scoredOutputs": by_model[ASTRA]["n"],
        "totalOutputs": by_model[ASTRA]["n"] + len(excluded),
        "excludedOutputs": len(excluded),
        "bothRight": both_right,
        "bothWrong": both_wrong,
        "astraOnlyMisses": len(astra_only),
        "solOnlyMisses": len(sol_only),
        "esiRows": sum(r["cluster"] == CLUSTER_ESI for r in astra_only),
        "medicareRows": sum(r["cluster"] == CLUSTER_MEDICARE for r in astra_only),
        "otherRows": sum(r["cluster"] == CLUSTER_OTHER for r in astra_only),
        "astraEsiMentions": mentions(ASTRA),
        "solEsiMentions": mentions(SOL),
        "solEsiRows": sum(r["cluster"] == CLUSTER_ESI for r in sol_only),
    }
    assert note["facts"] == derived
    # The excluded Medicare row the note mentions is real and outside the rows.
    assert ("scenario_074", "head_medicare_eligible") in excluded
    assert not any(
        r["scenario_id"] == "scenario_074" and "medicare" in r["variable"]
        for r in expected_rows
    )


def _rank(exact: float, rows: list[dict]) -> int:
    """1 + rows with strictly higher exact, as the app's wouldRank does."""
    return 1 + sum(row["exact"] > exact for row in rows)


def _cost_per_household(row: dict) -> float:
    return float(f"{row['costUsd'] / 100:.4f}")


def _gpt6_sol_facts() -> dict:
    """The GPT-6 Sol note's facts, computed on the frozen snapshot."""
    board_rows = [
        row for row in _dashboard()["modelStats"] if row["condition"] == "no_tools"
    ]
    by_model = {row["model"]: row for row in board_rows}
    sol, opus, luna = (
        by_model["gpt-6-sol"],
        by_model["claude-opus-5.5"],
        by_model["gpt-6-luna"],
    )
    sol56, opus5 = by_model["gpt-5.6-sol"], by_model["claude-opus-5"]
    sensitivity = _load_json(CLAUDE_THINKING_SENSITIVITY_PATH)
    opus5_auto = float(
        sensitivity["runs"]["claude-opus-5-thinking"]["sensitivity"]["exact"]
    )
    meta = _load_json(REFERENCE_META_PATH)
    regenerated = {
        (change["scenario_id"], change.get("variable", "snap"))
        for revision in meta["revisions"]
        for change in revision["changed"]
    }
    derived = {
        "solExact": _display_one_decimal(sol["exact"]),
        "solRank": _rank(sol["exact"], board_rows),
        "nModels": len(board_rows),
        "solLead": _display_one_decimal(sol["exact"] - opus["exact"]),
        "opusExact": _display_one_decimal(opus["exact"]),
        "opusRank": _rank(opus["exact"], board_rows),
        "sol56Rank": _rank(sol56["exact"], board_rows),
        "sol56Exact": _display_one_decimal(sol56["exact"]),
        "lunaExact": _display_one_decimal(luna["exact"]),
        "lunaRank": _rank(luna["exact"], board_rows),
        "lunaCost": _cost_per_household(luna),
        "solCost": _cost_per_household(sol),
        "opusCost": _cost_per_household(opus),
        "opus5BoardExact": _display_one_decimal(opus5["exact"]),
        "opus5AutoExact": _display_one_decimal(opus5_auto),
        "opusGap": _display_one_decimal(opus["exact"] - opus5["exact"]),
        "scoredOutputs": opus["n"],
        "totalOutputs": sum(1 for _ in open(REFERENCES_PATH)) - 1,
        "regenerated": len(regenerated),
        "excluded": len(_load_json(EXCLUSIONS_PATH)["exclusions"]),
    }
    for row in (sol, opus, luna):
        assert row["nParsed"] == row["n"]
    return derived


def test_gpt6_sol_note_facts() -> None:
    note = _note(SOL6_NOTE)
    if not _recompute_against_frozen_snapshot(note):
        return
    assert note["facts"] == _gpt6_sol_facts()


def _reference_audit_facts() -> dict:
    """The reference audit note's facts, computed on the frozen snapshot."""
    exclusions = _load_json(EXCLUSIONS_PATH)["exclusions"]
    adjudications = _load_json(ADJUDICATIONS_PATH)["adjudications"]
    flagged = [a for a in adjudications if a.get("judge_reference_suspect") is True]
    verdicts = [a["reference_verdict"] for a in flagged]
    defects = [e for e in exclusions if e["reason_code"] == "reference_engine_defect"]
    root_causes = {cause for e in defects for cause in e["root_cause"].split("+")}
    meta = _load_json(REFERENCE_META_PATH)
    regenerated = {
        (change["scenario_id"], change.get("variable", "snap"))
        for revision in meta["revisions"]
        for change in revision["changed"]
    }
    board_rows = _dashboard()["modelStats"]
    derived = {
        "flagged": len(flagged),
        "affirmed": verdicts.count("affirmed"),
        "regeneratedFlagged": verdicts.count("regenerated"),
        "unlistedFlagged": verdicts.count("unlisted_input"),
        "defectFlagged": verdicts.count("engine_defect"),
        "engineVersion": meta["policyengine_bundles"]["us"]["model_version"],
        "totalOutputs": sum(1 for _ in open(REFERENCES_PATH)) - 1,
        "defectOutputs": len(defects),
        "defectHouseholds": len({e["scenario_id"] for e in defects}),
        "defectRootCauses": len(root_causes),
        # Each flagged engine-defect verdict is one of the excluded outputs.
        "defectUnflagged": len(defects) - verdicts.count("engine_defect"),
        "unlistedOutputs": sum(
            e["reason_code"] == "reference_depends_on_unlisted_input"
            for e in exclusions
        ),
        "regenerated": len(regenerated),
        "regeneratedSnap": sum(variable == "snap" for _, variable in regenerated),
        "upstreamFixed": sum(
            1
            for revision in meta["revisions"]
            if revision.get("kind") == "upstream_fix"
        ),
        "regeneratedByFix": len(
            {
                (change["scenario_id"], change["variable"])
                for revision in meta["revisions"]
                if revision.get("kind") == "upstream_fix"
                for change in revision["changed"]
            }
        ),
        "scoredOutputs": board_rows[0]["n"],
    }
    assert len(flagged) == sum(
        verdicts.count(v)
        for v in ("affirmed", "regenerated", "unlisted_input", "engine_defect")
    )
    assert {row["n"] for row in board_rows} == {derived["scoredOutputs"]}
    flagged_defects = {
        (a["scenario_id"], a["variable"])
        for a in flagged
        if a["reference_verdict"] == "engine_defect"
    }
    assert flagged_defects <= {(e["scenario_id"], e["variable"]) for e in defects}
    return derived


def test_reference_audit_note_facts() -> None:
    note = _note(AUDIT_NOTE)
    if not _recompute_against_frozen_snapshot(note):
        return
    assert note["facts"] == _reference_audit_facts()


BBCE_NOTE = "2026-10-05-five-snap-households-bbce"
# The note's earlier version, first published September 23 and replaced by
# the October 5 note; /notes/<this slug> redirects to the October 5 note
# (app/next.config.ts). Git history holds each of its versions.
BBCE_NOTE_EARLIER = "2026-09-23-five-snap-households-bbce"
BBCE_NOTE_EARLIER_PATH = f"app/src/notes/{BBCE_NOTE_EARLIER}.json"
# The commit that first published it (PR #175), counting the Michigan worker,
# and the commit of its next version (PR #177), which no longer counts them.
BBCE_NOTE_FIRST_COMMIT = "a6379216f6fd4bbc8d25e297db2bae1db1535a64"
BBCE_NOTE_REVISED_COMMIT = "ba886b4cfa69b631df59f49e277e4a6c22832116"
PATHWAYS_0922_PATH = ROOT / "notes/data/snap_pathways_20260922.csv"
PATHWAYS_0922_META_PATH = PATHWAYS_0922_PATH.with_suffix(
    PATHWAYS_0922_PATH.suffix + ".meta.json"
)
PATHWAYS_0930_PATH = ROOT / "notes/data/snap_pathways_20260930.csv"
PATHWAYS_0930_META_PATH = PATHWAYS_0930_PATH.with_suffix(
    PATHWAYS_0930_PATH.suffix + ".meta.json"
)
BBCE_ROWS_PATH = ROOT / "notes/data/bbce_households_20260930.csv"
BBCE_ROWS_META_PATH = BBCE_ROWS_PATH.with_suffix(BBCE_ROWS_PATH.suffix + ".meta.json")
BBCE_ASSET_ROWS_PATH = ROOT / "notes/data/bbce_asset_households_20260930.csv"
BBCE_ASSET_ROWS_META_PATH = BBCE_ASSET_ROWS_PATH.with_suffix(
    BBCE_ASSET_ROWS_PATH.suffix + ".meta.json"
)
# The modules the references' configuration composes (latest_final), and the
# sales tax table one of them reads, which the pathway meta pins.
REFERENCE_FIX_DIR = ROOT / "reference_audit/2026-09-28/fixes"
SALES_TAX_TABLE = ROOT / "reference_audit/2026-09-22/fixes/r19_irs_sales_tax_2025.json"
PREFACE_UNLISTED_STATUS = (
    "Treat any unlisted numeric input as 0 and any other unlisted household "
    "fact, boolean, or status input as false."
)
PREFACE_TAKE_UP = "Assume tax filing and program take-up when required."
PREFACE_NO_INFERENCE = (
    "Do not infer unlisted income, expenses, assets, benefit receipt, rent, "
    "or health coverage."
)
PREFACE_SENTENCES = (PREFACE_UNLISTED_STATUS, PREFACE_TAKE_UP, PREFACE_NO_INFERENCE)
STATE_NAMES = {
    "AZ": "Arizona",
    "CA": "California",
    "CO": "Colorado",
    "CT": "Connecticut",
    "MA": "Massachusetts",
    "MI": "Michigan",
    "MN": "Minnesota",
    "NC": "North Carolina",
    "NJ": "New Jersey",
    "NY": "New York",
    "PA": "Pennsylvania",
    "TX": "Texas",
    "VA": "Virginia",
    "WI": "Wisconsin",
}


def _sha256_file(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def _whole_or_cents(value: float) -> int | str:
    """A dollar amount as the note shows it: whole dollars as a number (the
    app adds thousands separators), otherwise a string with cents."""
    return int(value) if float(value).is_integer() else f"{value:,.2f}"


def _percent(numerator: int, denominator: int) -> int:
    """A share as a whole-number percentage, rounded half up."""
    from decimal import ROUND_HALF_UP, Decimal

    share = Decimal(100 * numerator) / Decimal(denominator)
    return int(share.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _month_day(iso_date: str) -> str:
    """A date as the note writes it: "July 3"."""
    day = date.fromisoformat(iso_date)
    return f"{day:%B} {day.day}"


def _named_models(text: str, display_names: dict[str, str]) -> set[str]:
    """Board models whose display name appears in the text as a whole name,
    so "Claude Opus 5" does not match inside "Claude Opus 5.5"."""
    return {
        model
        for model, name in display_names.items()
        if re.search(rf"(?<![\w.-]){re.escape(name)}(?!\.?[\w-])", text)
    }


def _snap_output_references(
    variable: str, path: Path = REFERENCES_PATH
) -> dict[str, float]:
    with path.open(encoding="utf-8", newline="") as source:
        return {
            row["scenario_id"]: float(row["value"])
            for row in csv.DictReader(source)
            if row["variable"] == variable
        }


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def _scenario_inputs(run_dir: Path = RUN_DIR) -> dict[str, dict]:
    """Each household's frozen scenario: people with their inputs, and units."""
    return {
        row["scenario_id"]: json.loads(row["scenario_json"])
        for row in _read_csv(run_dir / "scenarios.csv")
    }


def _person(scenario: dict, name: str) -> dict:
    """A person's inputs, with wages folded in as the prompt lists them."""
    person = next(
        p
        for group in ("adults", "children")
        for p in scenario[group]
        if p["name"] == name
    )
    return {
        "age": person["age"],
        "employment_income": person["employment_income"],
        **person["inputs"],
    }


def _household_block(prompt: str) -> str:
    """The listed household facts: from "Household:" to the requested outputs."""
    return prompt[prompt.index("Household:") : prompt.index("Provide the following")]


def _git_json(commit: str, path: str) -> dict:
    """A JSON file as a commit in the repository's history holds it."""
    import subprocess

    shown = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{commit}:{path}"], capture_output=True
    )
    assert shown.returncode == 0, (
        f"{path} at {commit[:8]} needs git history; fetch full history. "
        + shown.stderr.decode()
    )
    return json.loads(shown.stdout)


def _check_committed_rows(
    rows: list[dict],
    path: Path,
    meta_path: Path,
    households: list[str],
    patterns: dict[str, str],
    rows_release: str,
    root: Path,
) -> None:
    """The committed rows are the regenerated rows, from the payload of the
    snapshot under ``root`` and the committed pathway recomputation, with the
    note's own mention patterns. The rows record the release they were built
    on, ``rows_release``; when the tree is that release, its payload and its
    manifest's asset are the ones the meta pins."""
    assert _read_csv(path) == [
        {key: str(value) for key, value in row.items()} for row in rows
    ]
    meta = _load_json(meta_path)
    assert meta["households"] == households
    assert meta["mention_patterns"] == patterns
    assert meta["release"] == rows_release
    if _release_tag(root) == rows_release:
        # The rows come from the committed run payload; the release asset is
        # a different file carrying the same US payload, pinned by the
        # manifest.
        run_payload = run_payload_path(_in(root, RUN_DIR))
        assert meta["run_payload_sha256"] == _sha256_file(run_payload)
        manifest = _load_json(_in(root, SNAPSHOT_DIR / "manifest.json"))
        assert (
            meta["release_payload_sha256"]
            == manifest["published_dashboard_artifact"]["sha256"]
        )
    assert meta["pathways"] == PATHWAYS_0930_PATH.relative_to(ROOT).as_posix()
    assert meta["pathways_sha256"] == _sha256_file(PATHWAYS_0930_PATH)
    assert meta["rows"] == len(rows)


def _months(row: dict[str, str], column: str) -> list[float]:
    """A pathway row's monthly values, January to December."""
    values = [float(value) for value in row[column].split()]
    assert len(values) == 12
    return values


def test_bbce_households_note_facts() -> None:
    """The October 5 BBCE note: its facts recompute from the snapshot of its
    release, as the release's commit holds it, and the committed pathway
    recomputation on the references' engine, and every sentence is pinned
    beside its evidence. Its closing paragraph, on the later release, is
    test_bbce_note_describes_the_later_release's."""
    note = _note(BBCE_NOTE)
    assert note["date"] == "2026-10-05"
    assert not (NOTES_DIR / f"{BBCE_NOTE_EARLIER}.json").exists()
    # The links, whatever release is frozen: every note link resolves to a
    # note and none to the earlier slug, every repository link resolves to a
    # committed file, and the release and pull request links are the note's.
    links = {entry["label"]: entry["href"] for entry in note["data"]}
    blob = "https://github.com/PolicyEngine/policybench/blob/main/"
    for href in links.values():
        assert BBCE_NOTE_EARLIER not in href
        if href.startswith("/notes/"):
            assert (NOTES_DIR / f"{href.removeprefix('/notes/')}.json").is_file()
        if href.startswith(blob):
            assert (ROOT / href.removeprefix(blob)).is_file(), href
    assert links["Dashboard data release"] == (
        "https://github.com/PolicyEngine/policybench/releases/tag/" + note["release"]
    )
    for number, topic in (
        ("9162", "SNAP minimum rounding"),
        ("9586", "SNAP child support treatment"),
        ("9671", "SNAP farm rent"),
    ):
        assert links[f"policyengine-us #{number} ({topic})"] == (
            f"https://github.com/PolicyEngine/policyengine-us/pull/{number}"
        )
    # The September 29 release note links this one under its date (the
    # September 3 and September 22 notes' tests pin their links to it).
    release_links = {e["label"]: e["href"] for e in _note(RELEASE_NOTE)["data"]}
    assert (
        release_links[
            "Note on the SNAP households that qualify through BBCE "
            f"({_month_day(note['date'])})"
        ]
        == f"/notes/{BBCE_NOTE}"
    )
    # The note keeps release 20260930, and its facts recompute from that
    # release's snapshot whatever release is frozen. The later release's
    # facts are the closing paragraph's.
    assert note["release"] == RELEASE_20260930
    assert note["boardSnapshot"] == SUPERSEDED_RELEASES[note["release"]]
    later = _later_facts(note)
    assert {k: v for k, v in note["facts"].items() if k not in later} == (
        _bbce_facts_at(note["release"])
    )


# The opening of a closing paragraph that describes a later release.
LATER_RELEASE_OPENING = "A later release, "


def _bbce_note_facts(note: dict, root: Path) -> dict:
    """The BBCE note's facts, recomputed from the snapshot under ``root`` and
    the committed pathway recomputation, with every sentence but the closing
    later-release paragraph pinned beside its evidence. Every check holds on
    any release whose references, predictions and SNAP exclusions are the
    note's release's, so the later release's figures recompute here too."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from bbce_households_20260930 import (
        BBCE_PATTERN,
        asset_households,
        bbce_households,
        build,
    )

    from policybench.paper_results import MODEL_DISPLAY_NAMES

    links = {entry["label"]: entry["href"] for entry in note["data"]}
    blob = "https://github.com/PolicyEngine/policybench/blob/main/"
    run_dir = _in(root, RUN_DIR)
    references_path = _in(root, REFERENCES_PATH)
    payload = _payload_at(root)
    references = _snap_references(references_path)
    exclusions = _load_json(_in(root, EXCLUSIONS_PATH))["exclusions"]
    snap_exclusions = {
        e["scenario_id"]: e for e in exclusions if e["variable"] == "snap"
    }
    reference_meta = _load_json(_in(root, REFERENCE_META_PATH))
    upgrade = next(
        r for r in reference_meta["revisions"] if r.get("kind") == "engine_upgrade"
    )
    engine = upgrade["engine_version"].removeprefix("policyengine-us ")
    scenarios = _scenario_inputs(run_dir)
    paragraphs = [
        p for p in note["paragraphs"] if not p.startswith(LATER_RELEASE_OPENING)
    ]
    assert paragraphs == note["paragraphs"][: len(paragraphs)]
    text = " ".join(paragraphs)

    # Every sentence of the note is pinned in full beside the evidence for it,
    # so a changed claim or a moved placeholder fails; the check at the end
    # fails on any sentence left unpinned.
    pinned: list[str] = []

    def pin(*sentences: str) -> None:
        for sentence in sentences:
            assert text.count(sentence) == 1, sentence
            pinned.append(sentence)

    # The committed pathway recomputation is tied to these references: it
    # reproduces every scored SNAP reference, and it ran on the committed
    # scenarios and references with the modules the references were built
    # with, on the engine they were built on.
    pathways = _read_csv(PATHWAYS_0930_PATH)
    pathway_meta = _load_json(PATHWAYS_0930_META_PATH)
    assert len(pathways) == 100
    for row in pathways:
        scenario_id = row["scenario_id"]
        assert float(row["snap_reference"]) == references[scenario_id]
        assert (row["snap_scored"] == "True") == (scenario_id not in snap_exclusions)
        if row["snap_scored"] == "True":
            assert abs(float(row["snap_recomputed"]) - references[scenario_id]) <= 1
        assert (
            abs(sum(_months(row, "monthly_snap")) - float(row["snap_recomputed"]))
            < 0.01
        )
    assert pathway_meta["reference_csv_sha256"] == _sha256_file(references_path)
    assert pathway_meta["scenarios_sha256"] == _sha256_file(run_dir / "scenarios.csv")
    assert (
        pathway_meta["fix_module"] == "reference_audit/2026-09-28/fixes/latest_final.py"
    )
    assert pathway_meta["fix_modules_sha256"] == {
        **{
            path.name: _sha256_file(path)
            for path in sorted(REFERENCE_FIX_DIR.glob("*.py"))
        },
        SALES_TAX_TABLE.name: _sha256_file(SALES_TAX_TABLE),
    }
    for module in upgrade["fix_modules"]:
        assert pathway_meta["fix_modules_sha256"][module["module"]] == module["sha256"]
    assert (
        pathway_meta["policyengine_us_version"]
        == engine
        == reference_meta["policyengine_bundles"]["us"]["model_version"]
    )
    assert set(pathway_meta["excluded_snap_rows"]["households"]) == set(snap_exclusions)
    by_id = {row["scenario_id"]: row for row in pathways}
    rules = pathway_meta["engine_rules"]

    # The households: derived from the recomputation month by month, and
    # every model's answer for each, regenerated from the payload with the
    # note's mention patterns and compared with the committed rows.
    regexes = note["mentionRegexes"]
    assert regexes["bbce"] == BBCE_PATTERN
    # "Assets" is the September 3 note's pattern.
    previous = _note(SNAP_NOTE)
    assert regexes["assets"] == previous["mentionRegexes"]["assets"]
    built = build(payload, pathways)
    for path, meta_path in (
        (BBCE_ROWS_PATH, BBCE_ROWS_META_PATH),
        (BBCE_ASSET_ROWS_PATH, BBCE_ASSET_ROWS_META_PATH),
    ):
        built_rows, built_households, built_patterns = built[path]
        _check_committed_rows(
            built_rows,
            path,
            meta_path,
            built_households,
            built_patterns,
            note["release"],
            root,
        )
    rows, households, income_patterns = built[BBCE_ROWS_PATH]
    asset_rows, savings_households, asset_patterns = built[BBCE_ASSET_ROWS_PATH]
    assert households == bbce_households(pathways)
    assert savings_households == asset_households(pathways)
    assert income_patterns == {
        "mentions_categorical_eligibility": regexes["bbce"],
        "mentions_net_income_limit": regexes["netLimit"],
    }
    assert asset_patterns == {
        "mentions_categorical_eligibility": regexes["bbce"],
        "mentions_assets": regexes["assets"],
    }
    states = {s: payload["scenarios"][s]["state"] for s in households}
    assert states == {
        "scenario_013": "AZ",
        "scenario_027": "CT",
        "scenario_030": "TX",
        "scenario_073": "MI",
        "scenario_108": "WI",
    }
    arizona, couple_id, texas_id, michigan_id, wisconsin_id = households
    names = {s: STATE_NAMES[state] for s, state in states.items()}
    assert not set(households) & set(savings_households)

    # The correct amounts: the minimum benefit in each month the household
    # qualifies and $0 in each other month. Four qualify all year; the
    # Arizona household from March.
    income_group = [by_id[s] for s in households]
    eligible_months = {
        s: [
            i
            for i, p in enumerate(by_id[s]["pathway_by_month"].split())
            if p != "ineligible"
        ]
        for s in households
    }
    minimums = {
        value for row in income_group for value in _months(row, "monthly_min_allotment")
    }
    assert len(minimums) == 1
    minimum = minimums.pop()
    for scenario_id in households:
        row = by_id[scenario_id]
        snap = _months(row, "monthly_snap")
        assert snap == [
            minimum if i in eligible_months[scenario_id] else 0 for i in range(12)
        ]
        assert references[scenario_id] == minimum * len(eligible_months[scenario_id])
    full_year = [s for s in households if len(eligible_months[s]) == 12]
    assert full_year == [couple_id, texas_id, michigan_id, wisconsin_id]
    assert {references[s] for s in full_year} == {12 * minimum}
    reference_amount = 12 * minimum
    # March to December: months 3 to 12.
    assert eligible_months[arizona] == list(range(2, 12))
    # BBCE leaves the benefit formula in place: in 2.15.17, snap_normal_allotment
    # pays the larger of the minimum and the maximum allotment less the
    # expected contribution (30% of net income) to every eligible household,
    # whichever way it qualifies. At these incomes the formula pays nothing.
    assert (
        "normal_allotment = max_allotment - expected_contribution"
        in (rules["snap_normal_allotment"])
    )
    assert (
        "return max_(min_allotment, normal_allotment)"
        in (rules["snap_normal_allotment"])
    )
    for scenario_id in households:
        row = by_id[scenario_id]
        for i in eligible_months[scenario_id]:
            assert (
                _months(row, "monthly_expected_contribution")[i]
                >= _months(row, "monthly_max_allotment")[i]
            )
    # SNAP pays every eligible household of one or two people at least the
    # minimum, and larger households none (7 CFR 273.10(e)(2)(ii)(C)). New
    # Jersey, Maryland and DC set their own minimums. The engine sizes the
    # SNAP unit, which can leave out a member of the household: one household
    # of three (scenario_123, ineligible all year) has a SNAP unit of two, with
    # the two-person maximum allotment, and so the minimum.
    federal_minimum = [
        row for row in pathways if row["state"] not in {"NJ", "MD", "DC"}
    ]
    two_person_max = _months(by_id[couple_id], "monthly_max_allotment")
    for row in federal_minimum:
        small = int(row["household_size"]) <= 2
        unit_of_two = _months(row, "monthly_max_allotment") == two_person_max
        assert _months(row, "monthly_min_allotment") == (
            [minimum if small or unit_of_two else 0] * 12
        )
    assert {
        row["scenario_id"]
        for row in federal_minimum
        if int(row["household_size"]) > 2
        and _months(row, "monthly_min_allotment")[0] > 0
    } == {"scenario_123"}
    assert set(by_id["scenario_123"]["pathway_by_month"].split()) == {"ineligible"}
    for row in pathways:
        if int(row["household_size"]) <= 2:
            assert all(
                value == 0 or value >= floor
                for value, floor in zip(
                    _months(row, "monthly_snap"),
                    _months(row, "monthly_min_allotment"),
                    strict=True,
                )
            )
    # The minimum in these states under the law, and in the references. The
    # references follow law published before the reference freeze; USDA
    # published FY2027, which raises the minimum from October 2026, after
    # it. So the references hold the FY2026 schedule, the minimum among it,
    # for October to December 2026 (convention c_snap_hold_fy2026), and the
    # minimum is the same in every month of the recomputation above.
    hold = next(
        r
        for r in reference_meta["revisions"]
        if r.get("convention") == "c_snap_hold_fy2026"
    )
    freeze = re.search(
        r"law published before the (\d{4}-\d{2}-\d{2}) reference freeze", hold["rule"]
    )
    fy2027 = re.search(r"USDA published FY2027 on (\d{4}-\d{2}-\d{2})", hold["rule"])
    assert freeze is not None and fy2027 is not None
    assert freeze.group(1) < fy2027.group(1)
    # The engine upgrade keeps that cutoff for the references it rebuilt.
    assert (
        f"law published before the {freeze.group(1)} reference freeze"
        in upgrade["rule"]
    )
    assert freeze.group(1) < upgrade["date"]
    # Re-expressed for 2.15.17, as one of the references' modules (above),
    # the convention holds the minimum's published adjustment, with the
    # rest of the FY2027 schedule, from October to December 2026 only.
    import ast

    hold_module = "latest_c_snap_hold_fy2026.py"
    assert hold_module in {m["module"] for m in upgrade["fix_modules"]}
    assigned = {
        node.targets[0].id: node.value
        for node in ast.parse((REFERENCE_FIX_DIR / hold_module).read_text()).body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    }
    assert "gov.usda.snap.min_allotment.published_adjustment" in ast.literal_eval(
        assigned["HOLD_NODES"]
    )
    assert [ast.literal_eval(assigned[k].args[0]) for k in ("START", "STOP")] == [
        "2026-10-01",
        "2026-12-31",
    ]
    held_months = [9, 10, 11]
    # policyengine-us 2.15.17 as released, without the convention, pays each
    # of the five $1 a month more in each held month (the upgrade's sweep of
    # raw 2.15.17), and each qualifies in all three.
    sweep = {
        row["scenario_id"]: row
        for row in _read_csv(ROOT / "reference_audit/2026-09-28/sweep_moves.csv")
        if row["variable"] == "snap"
    }
    raw_gaps = set()
    for scenario_id in households:
        assert float(sweep[scenario_id]["reference"]) == references[scenario_id]
        assert set(held_months) <= set(eligible_months[scenario_id])
        raw = float(sweep[scenario_id]["raw_2_15_17"])
        raw_gaps.add((raw - references[scenario_id]) / len(held_months))
    (raw_gap,) = raw_gaps
    minimum_from_october = minimum + raw_gap
    # The engine's own parameters give the two minimums: 8% of the
    # one-person maximum, rounded to the dollar, plus the adjustment USDA's
    # FY2027 figures need (7 U.S.C. 2017(a); FY2026 $298 and $24, FY2027
    # $306 and $25, as USDA published them). Read from the installed engine
    # when it is the references' engine, which the repository pins.
    from importlib.metadata import PackageNotFoundError, version
    from importlib.util import find_spec

    try:
        installed = version("policyengine-us")
    except PackageNotFoundError:
        installed = None
    # The engine's minimum by fiscal year, read below when the installed
    # engine is the references'.
    engine_minimums: dict[int, int] | None = None
    if installed == engine:
        import yaml

        engine_dir = Path(find_spec("policyengine_us").origin).parent
        snap_dir = engine_dir / "parameters/gov/usda/snap"

        def _parameter(name: str) -> dict:
            return yaml.safe_load((snap_dir / name).read_text())

        (rate,) = _parameter("min_allotment/rate.yaml")["values"].values()
        one_person = _parameter("max_allotment.yaml")["main"]["CONTIGUOUS_US"][1]
        adjustment = _parameter("min_allotment/published_adjustment.yaml")[
            "CONTIGUOUS_US"
        ]
        # The adjustment is 0 from 2015 until FY2027, so a fiscal year without
        # its own entry takes 0.
        assert [k for k in adjustment if k.year < 2026] == [date(2015, 10, 1)]
        engine_minimums = {
            fiscal_year: round(rate * one_person[date(fiscal_year - 1, 10, 1)])
            + adjustment.get(date(fiscal_year - 1, 10, 1), 0)
            for fiscal_year in (2024, 2025, 2026, 2027)
        }
        assert engine_minimums[2026] == minimum
        assert engine_minimums[2027] == minimum_from_october
        assert one_person[date(2025, 10, 1)] == 298
        assert adjustment[date(2026, 10, 1)] == 1
        # The engine rounds 8% of the one-person maximum to the dollar, as
        # SNAP does (policyengine-us#9162).
        min_allotment_source = (
            engine_dir / "variables/gov/usda/snap/snap_min_allotment.py"
        ).read_text()
        assert "np.round(min_allotment.rate * relevant_max_allotment)" in (
            min_allotment_source
        )
    # None of the five is in a state with its own minimum or its own maximum.
    assert not {states[s] for s in households} & {"AK", "HI", "NJ", "MD", "DC"}
    pin(
        # USDA's minimum for households of one or two in the 48 states and DC
        # (fns.usda.gov/snap/allotment/cola), above.
        "SNAP pays every eligible household of one or two people at least a "
        "minimum benefit, which in these households' states is ${minimumMonthly} "
        "a month through September 2026 and ${minimumFromOctober} from October.",
        # PolicyBench scores every answer against the PolicyEngine reference
        # (the payload's groundTruth is the committed reference CSV), below.
        # The freeze date is the law cutoff the references follow, as the
        # convention's rule states it; the references themselves were rebuilt
        # on the engine upgrade's date, after it.
        "PolicyBench grades answers against references from PolicyEngine, the "
        "open-source tax and benefit model, and the references follow law "
        f"published before PolicyBench's {_month_day(freeze.group(1))} reference "
        "freeze.",
        f"USDA published the ${{minimumFromOctober}} minimum on "
        f"{_month_day(fy2027.group(1))}, so the references keep "
        "${minimumMonthly} through December and put each household at that "
        "minimum for each month it qualifies: ${referenceAmount} for 2026 for "
        "{fullYearCount:words} households, and ${azReference} for an "
        f"{names[arizona]} resident who qualifies from March.",
    )
    for scenario_id in households:
        for entry in payload["scenarioPredictions"][scenario_id]["snap"].values():
            assert entry["groundTruth"] == references[scenario_id]
            assert entry["scored"] is True

    # The ordinary tests. Every one has gross income above the ordinary gross
    # limit; the ones that pass the gross test anyway have a member the engine
    # treats as elderly or disabled, which exempts them from it, and fail the
    # net income test instead.
    snap_parameters = pathway_meta["snap_parameters"]
    assert len({p["gross_income_limit_fpg"] for p in snap_parameters.values()}) == 1
    snap_gross_limit = snap_parameters["2026-01-01"]["gross_income_limit_fpg"]
    assert (
        "return has_elderly_disabled | (income <= limit)"
        in (rules["meets_snap_gross_income_test"])
    )
    for row in income_group:
        assert float(row["gross_income_fpg_ratio_min"]) > snap_gross_limit
        exempt = row["elderly_or_disabled_months"] == "12"
        assert row["elderly_or_disabled_months"] in {"0", "12"}
        assert row["gross_income_test_months"] == ("12" if exempt else "0")
        for key in ("net_income_test_months", "asset_test_months"):
            assert row[key] in {"0", "12"}

    def failing(key: str) -> set[str]:
        return {row["scenario_id"] for row in income_group if row[key] == "0"}

    fail_gross = failing("gross_income_test_months")
    fail_net = failing("net_income_test_months")
    fail_assets = failing("asset_test_months")
    assert fail_gross == {texas_id}
    assert fail_net == set(households)
    assert fail_assets == {couple_id, arizona}
    exempt_from_gross = set(households) - fail_gross
    assert len(exempt_from_gross) == 4
    sizes = {s: int(by_id[s]["household_size"]) for s in households}
    assert set(sizes.values()) <= {1, 2}
    pin(
        # 7 CFR 273.10(e)(2)(ii)(C): "Except during an initial month, all
        # eligible one-person and two-person households shall receive minimum
        # monthly allotments equal to the minimum benefit". An initial month's
        # prorated allotment can fall below it (273.10(e)(2)(ii)(B)); the
        # references are full-year amounts with no proration, so $0 for the
        # year is the answer for a household that qualifies in no month (the
        # minimum checks above).
        "Each of the {householdCount:words} has one or two people, so an answer "
        "of $0 says the household does not qualify, and that answer could keep "
        "someone who qualifies from applying."
    )
    # The Texas resident with wages and financial assistance.
    texan = _person(scenarios[texas_id], "head")
    assert sizes[texas_id] == 1
    assert texan["employment_income"] > 0
    financial_assistance = texan["financial_assistance"]
    # The Connecticut couple on Social Security disability income, with savings
    # above the asset limit.
    couple = scenarios[couple_id]
    assert sizes[couple_id] == 2 and couple["filing_status"] == "joint"
    assert [p["name"] for p in couple["adults"]] == ["head", "spouse"]
    assert not couple["children"]
    couple_head = _person(couple, "head")
    assert couple_head["social_security_disability"] > 0
    savings = couple_head["bank_account_assets"]
    assert savings > 0 and not _person(couple, "spouse").get("bank_account_assets")
    # The disabled Michigan resident living alone: under 60 and on Social
    # Security disability income, so the engine's elderly or disabled member.
    alone = _person(scenarios[michigan_id], "head")
    assert sizes[michigan_id] == 1
    assert alone["age"] < 60 and alone["social_security_disability"] > 0
    # The surviving spouse in Wisconsin.
    widow = _person(scenarios[wisconsin_id], "head")
    assert sizes[wisconsin_id] == 1 and widow["is_surviving_spouse"] is True
    # The Arizona resident living alone, on Social Security retirement income
    # and a private pension (and $88 of dividends and gains), with savings.
    arizonan = _person(scenarios[arizona], "head")
    assert sizes[arizona] == 1 and arizonan["age"] >= 60
    income_like = re.compile(
        r"income|benefit|pension|social_security|dividend|interest|gain|alimony"
    )
    arizona_income = {
        key: value
        for key, value in arizonan.items()
        if value and income_like.search(key) and isinstance(value, float)
    }
    assert set(arizona_income) == {
        "social_security_retirement",
        "taxable_private_pension_income",
        "non_qualified_dividend_income",
        "non_sch_d_capital_gains",
    }
    assert (
        arizona_income["non_qualified_dividend_income"]
        + arizona_income["non_sch_d_capital_gains"]
        < 100
    )
    arizona_savings = arizonan["bank_account_assets"]
    pin(
        "All {householdCount:words} households have gross income above "
        "{snapGrossLimit}% of the guideline, but SNAP exempts households with an "
        "elderly or disabled member from its ordinary gross income test.",
        "Four of the {householdCount:words} have such a member: a "
        f"{names[couple_id]} couple on Social Security disability income, a "
        f"disabled {names[michigan_id]} resident living alone, an "
        f"{{wiAge}}-year-old surviving spouse in {names[wisconsin_id]}, and an "
        f"{{azAge}}-year-old {names[arizona]} resident on Social Security and a "
        "pension.",
        f"The fifth, a {{txAge}}-year-old {names[texas_id]} resident with wages "
        "and ${financialAssistance} of financial assistance, fails that test.",
        "The four exempt households fail SNAP's ordinary net income test "
        f"instead, and the {names[couple_id]} couple and the {names[arizona]} "
        "resident also hold ${ctSavings} and ${azSavings} in savings, above "
        "SNAP's asset limit.",
    )
    # "an {wiAge}-year-old" and "an {azAge}-year-old" read as "an 85-" and
    # "an 80-".
    assert str(widow["age"]).startswith("8") and str(arizonan["age"]).startswith("8")

    # The Michigan resident's premiums. The tests above follow the engine's
    # reading of the listed employer-sponsored insurance premiums, which it
    # documents as employer-paid. The recomputation also moves them into the
    # resident's own premiums, which SNAP counts as a medical expense of a
    # disabled member: among the five, only the Michigan resident lists any,
    # and then passes the net income test all year, qualifies through the
    # ordinary tests, and gets the same minimum.
    premiums = pathway_meta["employer_premiums_paid_by_household"]
    assert "employer-paid" in premiums["engine_documentation"]
    with_premiums = {
        scenario_id
        for scenario_id in households
        for person in [
            *scenarios[scenario_id]["adults"],
            *scenarios[scenario_id]["children"],
        ]
        if person["inputs"].get("employer_sponsored_insurance_premiums")
    }
    assert with_premiums == {michigan_id}
    assert set(premiums["households"]) & set(households) == {michigan_id}
    paid = premiums["households"][michigan_id]
    assert all(
        with_paid < as_listed
        for with_paid, as_listed in zip(
            (float(v) for v in paid["monthly_net_income_premiums_paid"].split()),
            (float(v) for v in paid["monthly_net_income"].split()),
            strict=True,
        )
    )
    assert paid["net_income_test_months_premiums_paid"] == 12
    assert by_id[michigan_id]["net_income_test_months"] == "0"
    assert set(paid["pathway_by_month_premiums_paid"].split()) == {"ordinary"}
    assert [float(v) for v in paid["monthly_snap_premiums_paid"].split()] == [
        minimum
    ] * 12
    for prompt in payload["scenarios"][michigan_id]["prompt"].values():
        assert "- employer sponsored insurance premiums: $" in _household_block(prompt)
    # GPT-5.5's exact answer for the Michigan resident takes that route: it
    # deducts medical premiums, passes the net income test, and applies the
    # minimum, with no word of categorical eligibility.
    predictions = payload["scenarioPredictions"]

    def explanation(scenario_id: str, model: str) -> str:
        return predictions[scenario_id]["snap"][model].get("explanation") or ""

    bbce_regex = re.compile(regexes["bbce"], re.IGNORECASE)
    gpt55 = explanation(michigan_id, "gpt-5.5")
    assert predictions[michigan_id]["snap"]["gpt-5.5"]["exact"] == 100
    assert (
        "allowable medical premiums/expenses reduce net income below the "
        "net-income limit" in gpt55
    )
    assert "minimum SNAP allotment of $24 per month" in gpt55
    assert not bbce_regex.search(gpt55)
    pin(
        f"The {names[michigan_id]} resident's prompt lists employer-sponsored "
        "insurance premiums, and PolicyEngine treats the employer as paying them.",
        "Had the resident paid them, SNAP would count them as a medical expense, "
        "and the household would pass the net income test and get the same "
        "minimum without BBCE.",
        f"GPT-5.5 gets the {names[michigan_id]} resident's amount right by that "
        "route: its explanation deducts medical premiums, puts net income below "
        "the net income limit, and applies the minimum.",
    )

    # The engine's BBCE rule, read from policyengine-us 2.15.17's code:
    # categorical eligibility through SSI, TANF cash, or the TANF-funded
    # non-cash benefit, for which a household qualifies on the state's income
    # and asset tests alone; nothing in it reads receipt of the benefit.
    bbce = pathway_meta["bbce_parameters"]
    assert bbce["snap_categorical_eligibility_programs"] == [
        "ssi",
        "is_tanf_non_cash_eligible",
        "tanf",
    ]
    categorical = rules["meets_snap_categorical_eligibility"]
    assert "parameters(period).gov.usda.snap.categorical_eligibility" in categorical
    assert "(add(spm_unit, period, spm_level_programs) > 0)" in categorical
    assert re.findall(r'spm_unit\("(\w+)"', rules["is_tanf_non_cash_eligible"]) == [
        "meets_tanf_non_cash_gross_income_test",
        "meets_tanf_non_cash_net_income_test",
        "meets_tanf_non_cash_asset_test",
    ]
    assert "return gross & net & asset" in rules["is_tanf_non_cash_eligible"]
    assert (
        "(normal_eligibility | categorical_eligibility)" in (rules["is_snap_eligible"])
    )
    # The three tests read income, assets, the state's limits and whether a
    # member is elderly or disabled; none of them, nor the gross limit and
    # the status they read, reads receipt of the benefit or an authorization.
    read_by_tests = set()
    for name in (
        "meets_tanf_non_cash_gross_income_test",
        "meets_tanf_non_cash_net_income_test",
        "meets_tanf_non_cash_asset_test",
        "tanf_non_cash_gross_income_limit",
        "is_tanf_non_cash_hheod",
    ):
        read_by_tests |= set(
            re.findall(r'spm_unit(?:\.household)?\(\s*"(\w+)"', rules[name])
        )
    assert read_by_tests == {
        "has_all_usda_elderly_disabled",
        "has_snap_elderly_disabled_member",
        "household_vehicles_owned",
        "household_vehicles_value",
        "is_tanf_non_cash_hheod",
        "snap_assets",
        "snap_dependent_care_deduction",
        "snap_earned_income",
        "snap_gross_test_income",
        "snap_net_income",
        "state_code_str",
        "tanf_non_cash_fpg",
        "tanf_non_cash_gross_income_limit",
    }
    # The rule's other routes read receipt of TANF cash and SSI, which no
    # household here lists (below).
    assert re.findall(r'(?:spm_unit|person)\(\s*"(\w+)"', categorical) == [
        "ssi",
        "receives_ssi",
        "receives_tanf",
    ]
    # The states' limits for the non-cash benefit through 2026: Arizona's
    # rises on March 1; no other changes.
    state_rules = bbce["state_tanf_non_cash"]
    assert list(state_rules) == ["2026-01-01", "2026-03-01", "2026-10-01"]
    income_states = sorted(set(states.values()))
    for instant, by_state in state_rules.items():
        for state in income_states:
            rule = by_state[state]
            assert (
                rule["gross_income_limit_fpg"]
                == rule["gross_income_limit_fpg_elderly_disabled"]
            )
            assert not rule["net_income_test_applies"]
            assert not rule["net_income_test_applies_elderly_disabled"]
            assert (rule["asset_limit"] is None) == (state != "TX")
        for state in set(by_state) - {"AZ"}:
            assert by_state[state] == state_rules["2026-01-01"][state]
    march = state_rules["2026-03-01"]
    high = max(march[s]["gross_income_limit_fpg"] for s in income_states)
    high_states = sorted(
        s for s in income_states if march[s]["gross_income_limit_fpg"] == high
    )
    assert high_states == ["AZ", "CT", "MI", "WI"]
    assert state_rules["2026-10-01"]["AZ"] == march["AZ"]
    az_before = state_rules["2026-01-01"]["AZ"]["gross_income_limit_fpg"]
    texas_limit = march["TX"]["gross_income_limit_fpg"]
    assert snap_gross_limit < texas_limit < az_before < high
    high_limit = round(100 * high)
    # Each household is eligible for the non-cash benefit in each month it
    # qualifies, under its state's gross limit then and over it otherwise,
    # and receives neither TANF cash nor SSI.
    tanf_references = _snap_output_references("tanf", references_path)
    ssi_references = _snap_output_references("ssi", references_path)
    for row in income_group:
        scenario_id = row["scenario_id"]
        months = eligible_months[scenario_id]
        assert row["tanf_non_cash_eligible_months"] == str(len(months))
        assert row["tanf_non_cash_gross_test_by_month"].split() == [
            "1" if i in months else "0" for i in range(12)
        ]
        assert float(row["tanf"]) == 0
        assert tanf_references[scenario_id] == 0
        assert ssi_references[scenario_id] == 0
        assert not re.search(
            r'"receives_(?:tanf|ssi)"', json.dumps(scenarios[scenario_id])
        )
        assert set(row["pathway_by_month"].split()) - {"ineligible"} <= {
            "categorical_income",
            "categorical_both",
        }
    # The Arizona resident's gross income falls between the old and the new
    # limit in every month, so the non-cash test fails in January and
    # February and holds from March.
    az_row = by_id[arizona]
    assert (
        az_before
        < float(az_row["tanf_non_cash_gross_ratio_min"])
        <= float(az_row["tanf_non_cash_gross_ratio_max"])
        < high
    )
    high_names = [STATE_NAMES[s] for s in high_states]
    texas = names[texas_id]
    assert set(income_states) - set(high_states) == {states[texas_id]}
    pin(
        "Each household qualifies only through broad-based categorical "
        "eligibility (BBCE).",
        # The ordinary tests BBCE loosens: the gross income limit (above), net
        # income after the allowed deductions, which include the excess
        # shelter deduction, and the asset test (the pathway columns count
        # all three).
        "Ordinarily, SNAP tests a household's gross income against "
        "{snapGrossLimit}% of the federal poverty guideline, its net income "
        "after deductions for costs such as housing, and its savings.",
        # The rule, 7 CFR 273.2(j)(2)(ii): every member "receive[s] or [is]
        # authorized to receive" the TANF-funded non-cash service.
        "Under BBCE, a state extends SNAP to households that receive a non-cash "
        "benefit funded by Temporary Assistance for Needy Families (TANF), or "
        "that the state has authorized to receive one.",
        f"{', '.join(high_names[:-1])}, and {high_names[-1]} open that benefit, "
        "and with it SNAP, to households with gross income up to "
        "{bbceGrossLimitHigh}% of the guideline, and "
        f"{texas} opens it to those up to {{bbceGrossLimitTx}}%.",
        f"{names[arizona]} raised its limit from {{azLimitBefore}}% to "
        "{bbceGrossLimitHigh}% starting with benefit month March 2026.",
        "None of these states tests net income for the non-cash benefit, and "
        f"only {texas} keeps an asset limit for it.",
        "Each household's gross income is under its state's BBCE limit, the "
        f"{names[arizona]} resident's from March.",
        # The single formula and the contributions above the maximum (above).
        "BBCE leaves SNAP's benefit formula in place, and at these incomes the "
        "formula pays nothing, so each household gets the minimum.",
    )
    # Arizona's raise, as the reference upgrade records it.
    az_change = next(
        c
        for c in upgrade["changed"]
        if (c["scenario_id"], c["variable"]) == (arizona, "snap")
    )
    az_limits = re.search(
        r"from (\d+)% to (\d+)% of poverty from benefit month 03/2026",
        az_change["basis"],
    )
    assert az_limits is not None
    assert (int(az_limits.group(1)), int(az_limits.group(2))) == (
        round(100 * az_before),
        high_limit,
    )
    assert az_change["regenerated"] == references[arizona]

    # The households held back by savings: they pass both income tests all
    # year, fail the asset test, qualify through BBCE, and get a benefit. Their
    # states drop the asset test for the non-cash benefit.
    held_back = [by_id[scenario_id] for scenario_id in savings_households]
    for row in held_back:
        assert row["gross_income_test_months"] == row["net_income_test_months"] == "12"
        assert row["asset_test_months"] == "0"
        assert row["tanf_non_cash_eligible_months"] == "12"
        assert float(row["snap_recomputed"]) > 0
        for by_state in state_rules.values():
            assert by_state[row["state"]]["asset_limit"] is None
        people = scenarios[row["scenario_id"]]["adults"]
        assert sum(p["inputs"].get("bank_account_assets", 0) for p in people) > 0
    asset_states = [STATE_NAMES[row["state"]] for row in held_back]
    pin(
        "PolicyBench also asks models about households in "
        f"{', '.join(asset_states[:-1])}, and {asset_states[-1]} that pass "
        "SNAP's income tests but hold savings above its asset limit, which BBCE "
        "removes in those states."
    )
    # One of them, in Pennsylvania, has its SNAP output excluded for an engine
    # defect not fixed upstream: the engine grants the heat-and-eat standard
    # utility allowance, which a 2025 law (P.L. 119-21) narrowed. Its corrected
    # value and the engine's are both above $0, so it qualifies either way;
    # the upgrade's recheck finds the defect still in 2.15.17.
    excluded_savings = [s for s in savings_households if s in snap_exclusions]
    assert excluded_savings == ["scenario_080"]
    pennsylvania = snap_exclusions["scenario_080"]
    assert by_id["scenario_080"]["state"] == "PA"
    assert by_id["scenario_080"]["snap_scored"] == "False"
    assert pennsylvania["reason_code"] == "reference_engine_defect"
    assert pennsylvania["root_cause"] == "r30_snap_heat_and_eat_sua"
    assert "heat-and-eat standard utility allowance" in pennsylvania["defect"]
    law_year = re.search(
        r"P\.L\. 119-21 sec\. \d+\(a\) \(approved (\d{4})-", pennsylvania["law"]
    )
    assert law_year is not None
    assert pennsylvania["frozen_value"] > 0 and pennsylvania["alternative_value"] > 0
    assert "excluded either way" in pennsylvania["note"]
    recheck = next(
        r
        for r in upgrade["excluded_outputs_rechecked"]
        if (r["scenario_id"], r["variable"]) == ("scenario_080", "snap")
    )
    assert recheck["value_on_2_15_17"] > 0
    assert "The r30 defect is unfixed in 2.15.17" in recheck["reason"]
    assert all(
        row["scored"] is False
        for row in asset_rows
        if row["scenario_id"] == "scenario_080"
    )
    pin(
        f"PolicyBench does not score the {STATE_NAMES['PA']} household's SNAP "
        "amount, because PolicyEngine grants it the heat-and-eat utility "
        f"allowance, which a {law_year.group(1)} law narrowed.",
        "With or without that allowance, the household qualifies for a benefit.",
    )

    # The answers. Answers that did not parse carry no value and no
    # explanation; every other answer has an explanation.
    board = [row for row in payload["modelStats"] if row["condition"] == "no_tools"]
    by_model = {row["model"]: row for row in board}
    display = {model: MODEL_DISPLAY_NAMES[model] for model in by_model}
    assert len(rows) == len(board) * len(households)
    assert len(asset_rows) == len(board) * len(savings_households)
    missing = [row for row in rows if row["prediction"] == ""]
    asset_missing = [row for row in asset_rows if row["prediction"] == ""]
    for row in [*missing, *asset_missing]:
        entry = predictions[row["scenario_id"]]["snap"][row["model"]]
        assert entry["parsed"] is False and not entry.get("explanation")
    returned = [row for row in rows if row["prediction"] != ""]
    asset_returned = [row for row in asset_rows if row["prediction"] != ""]
    explained = [
        row for row in rows if explanation(row["scenario_id"], row["model"]).strip()
    ]
    asset_explained = [
        row
        for row in asset_rows
        if explanation(row["scenario_id"], row["model"]).strip()
    ]
    # Every answer a model gives comes with an explanation, so the shares
    # above $0 and the explanation counts share their denominators.
    assert len(returned) == len(explained)
    assert len(asset_returned) == len(asset_explained)
    zero_rows = [row for row in rows if row["prediction"] == 0.0]
    above_zero = [row for row in rows if row["prediction"] not in ("", 0.0)]
    assert all(row["prediction"] > 0 for row in above_zero)
    # Most models answer $0 for each of the five, and most miss the amount.
    for scenario_id in households:
        zeros = sum(row["scenario_id"] == scenario_id for row in zero_rows)
        assert 2 * zeros > len(board), scenario_id
        hits_here = sum(
            row["within_1_dollar"] for row in rows if row["scenario_id"] == scenario_id
        )
        assert 2 * hits_here < len(board), scenario_id
    # The title holds for all five: each qualifies only through BBCE, with
    # gross income above SNAP's ordinary gross limit and under its state's
    # BBCE limit, which is higher.
    assert note["title"] == (
        "Most models answer $0 for households that qualify for SNAP under their "
        "states' higher income limits"
    )
    pin(
        "For each of {householdCount:words} households that qualify for SNAP "
        "food benefits, most of the {nModels} models on PolicyBench answer $0.",
        "Of the {answers} answers PolicyBench requests for these households, "
        "{zeroAnswers} come to $0 and {hits:words} match the reference.",
    )
    hits_by_model = {
        model: sum(row["within_1_dollar"] for row in rows if row["model"] == model)
        for model in by_model
    }

    # Most models answer above $0 for each household held back by savings.
    asset_above_zero = [row for row in asset_rows if row["prediction"] not in ("", 0.0)]
    assert all(row["prediction"] > 0 for row in asset_above_zero)
    for scenario_id in savings_households:
        above = sum(row["scenario_id"] == scenario_id for row in asset_above_zero)
        assert 2 * above > len(board), scenario_id
    pin(
        "When savings rather than income hold a household back, most models "
        "answer above $0.",
        "Of the answers models give for those {assetOnlyCount:words} households, "
        "{assetOnlyAbove0Share}% come in above $0, against {incomeAbove0Share}% "
        "for the {householdCount:words} held back by income.",
    )
    # The models that answer above $0 on every household held back by savings
    # and $0 on each household held back by income, among them the two
    # highest-ranked, which the prose names with their ranks.
    split_models = sorted(
        model
        for model in by_model
        if all(
            row["prediction"] not in ("", 0.0)
            for row in asset_rows
            if row["model"] == model
        )
        and all(row["prediction"] == 0.0 for row in rows if row["model"] == model)
    )
    named_split = ["gpt-5.6-sol", "gpt-6-luna"]
    assert set(named_split) <= set(split_models)
    split_ranks = sorted(_rank(by_model[m]["exact"], board) for m in split_models)
    assert [_rank(by_model[m]["exact"], board) for m in named_split] == split_ranks[:2]
    pin(
        "Of the {nModels} models, {splitModels} answer above $0 for each household "
        "held back by savings and $0 for each of the {householdCount:words} held "
        f"back by income, among them {display['gpt-5.6-sol']} and "
        f"{display['gpt-6-luna']}, #{{sol56Rank}} and #{{lunaRank}} on PolicyBench."
    )

    # The explanations. Every prompt asks for an explanation of each answer.
    # The BBCE pattern counts the name, "categorical eligibility", spaced or
    # hyphenated ("categorical-eligibility ceiling"), and a state's "expanded
    # categorical" limit; the net income pattern counts a net income limit or
    # test (or its 100%-of-poverty level), which none of the five states
    # applies under BBCE (above).
    for scenario in payload["scenarios"].values():
        for prompt in scenario["prompt"].values():
            assert (
                "a numeric `value` and a non-empty, specific, concise "
                "`explanation`" in prompt
            )
    assert regexes["netLimit"].startswith(r"\bnet[- ](?:income[- ])?(?:limit|test|")
    # Whatever joins the words, every explanation that calls a household
    # categorically eligible, or cites an expanded categorical limit, is
    # counted as mentioning BBCE.
    any_joiner = re.compile(
        r"categorical(?:ly)?\W*eligib|expanded\W+categorical", re.IGNORECASE
    )
    for row in [*rows, *asset_rows]:
        text_here = explanation(row["scenario_id"], row["model"])
        if any_joiner.search(text_here):
            assert bbce_regex.search(text_here), (row["model"], row["scenario_id"])
    income_mentions = [row for row in rows if row["mentions_categorical_eligibility"]]
    income_mention_zeros = [row for row in income_mentions if row["prediction"] == 0.0]
    asset_mentions = [
        row for row in asset_rows if row["mentions_categorical_eligibility"]
    ]
    # The households held back by income get the smaller share.
    assert len(asset_mentions) * len(explained) > len(income_mentions) * len(
        asset_explained
    )
    # The 13 explanations that mention BBCE and end at $0, read one by one:
    # those that write the household's income exceeds its state's BBCE limit,
    # with the words that say so, and the two that apply BBCE and leave out
    # the minimum.
    over_limit = {
        ("gemini-3.5-flash", arizona): (
            "exceeds the Broad-Based Categorical Eligibility threshold (185% of "
            "the Federal Poverty Level) for Arizona"
        ),
        ("gemini-3.8-flash", arizona): (
            "exceeds Arizona's broad-based categorical eligibility limit (185% FPL)"
        ),
        ("gpt-6-astra", arizona): (
            "Income exceeds Arizona's categorical-eligibility income limit"
        ),
        ("gpt-6.1-sol", arizona): (
            "Income exceeds Arizona's expanded categorical eligibility limit"
        ),
        (
            "claude-opus-4.7",
            texas_id,
        ): "TX uses BBCE at 165% FPL (~$2,072) — still over",
        ("grok-4.6", texas_id): (
            "well above both the 130 percent FPL regular gross-income test and "
            "Texas BBCE 165 percent FPL limit"
        ),
    }
    formula_only = {
        ("gemini-3-flash-preview", couple_id): (
            "passes the 200% FPL Broad-Based Categorical Eligibility threshold for "
            "Connecticut, but the benefit calculation (Max Allotment minus 30% of "
            "Net Income) results in zero"
        ),
        ("gemini-3.1-pro-preview", couple_id): (
            "Although the household meets categorical eligibility criteria, 30% of "
            "their net countable income exceeds the maximum SNAP benefit"
        ),
    }
    net_regex = re.compile(regexes["netLimit"], re.IGNORECASE)
    with_net = {
        (row["model"], row["scenario_id"])
        for row in income_mention_zeros
        if row["mentions_net_income_limit"]
    }
    for key, words in {**over_limit, **formula_only}.items():
        assert words in explanation(key[1], key[0]), key
    for key in formula_only:
        assert "minimum" not in explanation(key[1], key[0]).lower()
    zero_keys = {(row["model"], row["scenario_id"]) for row in income_mention_zeros}
    assert set(over_limit) | set(formula_only) <= zero_keys
    # Each of the 13 cites a net income limit, the BBCE limit, or the formula;
    # one Texas explanation cites both a net income limit and the BBCE limit,
    # so the three groups the prose counts (over the limit, a net income
    # limit only, the formula only) are disjoint and add up to the 13.
    assert zero_keys == with_net | set(over_limit) | set(formula_only)
    assert with_net & set(over_limit) == {("claude-opus-4.7", texas_id)}
    assert not with_net & set(formula_only)
    assert not set(over_limit) & set(formula_only)
    net_only = with_net - set(over_limit)
    assert len(over_limit) + len(net_only) + len(formula_only) == len(zero_keys)
    # PolicyEngine puts both under their state's limits (the non-cash gross
    # test above): Texas all year, Arizona from March.
    assert {s for _, s in over_limit} == {arizona, texas_id}
    assert by_id[texas_id]["tanf_non_cash_gross_test_months"] == "12"
    pin(
        "PolicyBench asks each model to explain every answer, and the "
        "explanations mention BBCE less often for the households held back by "
        "income.",
        "For the households held back by savings, {assetOnlyBbceMentions} of "
        "{assetOnlyExplanations} explanations mention BBCE, by name or as "
        "categorical eligibility, and {assetOnlyBbceAssets} of those also "
        "mention assets.",
        "For the {householdCount:words} held back by income, {incomeBbceMentions} "
        "of {explanations} explanations mention BBCE, and {incomeBbceZeros} of "
        "those still end at $0.",
        "Of those {incomeBbceZeros}, {incomeBbceZeroOverLimit:words} write that "
        "the household's income exceeds its state's BBCE limit: "
        f"{{overLimitAz:words}} for the {names[arizona]} resident and "
        f"{{overLimitTx:words}} for the {texas} resident.",
        "PolicyEngine puts both households under their states' limits, the "
        f"{names[arizona]} resident from March.",
        # "Another": the net-only group, disjoint from the over-limit group
        # (above). No state here tests net income under BBCE (above).
        "Another {netLimitOnly:words} cite a net income limit or test, though "
        "none of these households' states applies one under BBCE.",
        f"The last {{formulaOnly:words}}, from "
        f"{display['gemini-3-flash-preview']} and "
        f"{display['gemini-3.1-pro-preview']}, write that the {names[couple_id]} "
        "couple meets BBCE, then answer $0 because the benefit formula pays "
        "nothing, and neither applies the minimum.",
    )
    # The explanations that mention BBCE and answer above $0: those that match
    # the reference, and those that apply the minimum at twelve times one
    # monthly amount below this year's, $23, which every one of them writes
    # (or its $276 a year) beside the word minimum. $23 is the minimum the
    # engine gives for FY2024 and FY2025, through September 2025.
    above_mentions = [
        row for row in income_mentions if row["prediction"] not in ("", 0.0)
    ]
    assert len(income_mention_zeros) + len(above_mentions) == len(income_mentions)
    income_hits = [row for row in above_mentions if row["within_1_dollar"]]
    stale = [row for row in above_mentions if row["prediction"] < reference_amount]
    assert not any(row["within_1_dollar"] for row in stale)
    (stale_annual,) = {row["prediction"] for row in stale}
    fy2025_minimum = stale_annual / 12
    assert fy2025_minimum.is_integer() and fy2025_minimum < minimum
    fy2025_minimum = int(fy2025_minimum)
    for row in stale:
        stale_text = explanation(row["scenario_id"], row["model"])
        assert "minimum" in stale_text.lower(), row["model"]
        assert (
            f"${fy2025_minimum}" in stale_text or f"${int(stale_annual)}" in stale_text
        ), row["model"]
    if engine_minimums is not None:
        assert engine_minimums[2024] == engine_minimums[2025] == fy2025_minimum
    pin(
        "Of the {incomeBbceAbove0} that mention BBCE and answer above $0, "
        "{incomeBbceHits:words} match the reference, and {staleMinimum:words} "
        "apply the minimum at its amount through September 2025, "
        "${fy2025Minimum} a month, and answer ${fy2025MinimumAnnual}."
    )

    # GPT-6 Astra gets the most, each hit citing its state's high gross limit
    # for categorical eligibility, and answers $0 for the household that
    # fails the ordinary gross test and for the Arizona resident.
    best = max(hits_by_model.values())
    assert [m for m, h in hits_by_model.items() if h == best] == ["gpt-6-astra"]
    astra_hits = sorted(
        s for s in households if predictions[s]["snap"]["gpt-6-astra"]["exact"] == 100
    )
    assert len(astra_hits) == best
    for scenario_id in astra_hits:
        assert states[scenario_id] in high_states
        assert (
            f"{STATE_NAMES[states[scenario_id]]}'s {high_limit}%-of-poverty categorical"
        ) in explanation(scenario_id, "gpt-6-astra")
        assert bbce_regex.search(explanation(scenario_id, "gpt-6-astra"))
    astra_zeros = {
        s
        for s in households
        if predictions[s]["snap"]["gpt-6-astra"]["prediction"] == 0
    }
    assert astra_zeros == fail_gross | {arizona}
    assert set(astra_hits) | astra_zeros == set(households)
    # GPT-6.1 Sol: the Michigan and Wisconsin households, each citing the
    # state's categorical limit.
    sol61_hits = sorted(
        s for s in households if predictions[s]["snap"]["gpt-6.1-sol"]["exact"] == 100
    )
    assert sol61_hits == [michigan_id, wisconsin_id]
    assert "below Michigan's expanded categorical gross-income limit" in explanation(
        michigan_id, "gpt-6.1-sol"
    )
    assert (
        f"below Wisconsin's {high_limit}%-of-poverty categorical-eligibility limit"
        in explanation(wisconsin_id, "gpt-6.1-sol")
    )
    pin(
        f"{display['gpt-6-astra']} gets {{astraHits:words}} of the "
        "{householdCount:words} households right, more than any other model, and "
        "cites the state's BBCE limit of {bbceGrossLimitHigh}% of the guideline "
        "each time.",
        f"It answers $0 for the {texas} resident, the one household that fails "
        f"SNAP's ordinary gross income test, and for the {names[arizona]} resident.",
        f"{display['gpt-6.1-sol']} gets {{sol61Hits:words}} right, the "
        f"{names[michigan_id]} and {names[wisconsin_id]} households, citing each "
        "state's categorical eligibility limit.",
    )

    # Claude Opus 5.5: the minimum for the Wisconsin surviving spouse, citing
    # Wisconsin's BBCE and its gross limit; $0 for the Connecticut couple,
    # the Michigan resident and the Arizona resident, citing the net income
    # test, which their states drop under BBCE.
    opus_name = display["claude-opus-5.5"]
    opus = {
        s: predictions[s]["snap"]["claude-opus-5.5"]["prediction"] for s in households
    }
    assert opus[wisconsin_id] == reference_amount
    opus_108 = explanation(wisconsin_id, "claude-opus-5.5")
    assert "Wisconsin's broad-based categorical eligibility" in opus_108
    assert f"under {high_limit}% FPL" in opus_108
    for scenario_id in (couple_id, michigan_id, arizona):
        assert opus[scenario_id] == 0
        opus_text = explanation(scenario_id, "claude-opus-5.5")
        assert net_regex.search(opus_text) and "net income" in opus_text
        assert not bbce_regex.search(opus_text)
        for by_state in state_rules.values():
            assert by_state[states[scenario_id]]["net_income_test_applies"] is False
    pin(
        f"{opus_name} answers ${{opusOn108}} for the {names[wisconsin_id]} "
        f"surviving spouse, citing {names[wisconsin_id]}'s BBCE and its "
        "{bbceGrossLimitHigh}% limit.",
        f"For the {names[couple_id]} couple, the disabled {names[michigan_id]} "
        f"resident, and the {names[arizona]} resident, it answers $0, citing "
        "SNAP's ordinary net income test, which BBCE removes in all three states.",
    )

    # GPT-6 Sol leads the board; its answers and its BBCE mentions across the
    # whole board, one explanation for each household.
    sol6_name = display["gpt-6-sol"]
    assert _rank(by_model["gpt-6-sol"]["exact"], board) == 1
    sol6 = {s: predictions[s]["snap"]["gpt-6-sol"]["prediction"] for s in households}
    assert [s for s, v in sol6.items() if v != 0] == [texas_id]
    board_households = len(predictions)
    assert board_households == len(pathways) == len(payload["scenarios"])
    assert board_households == sum(
        bool(explanation(scenario_id, "gpt-6-sol").strip())
        for scenario_id in predictions
    )

    def bbce_mentions(model: str) -> int:
        entries = [variables["snap"][model] for variables in predictions.values()]
        assert len(entries) == board_households
        return sum(bool(bbce_regex.search(e.get("explanation") or "")) for e in entries)

    pin(
        f"{sol6_name}, which leads PolicyBench overall, answers $0 for "
        "{sol6ZeroCount:words} of the {householdCount:words} and mentions BBCE in "
        "{sol6BbceMentions:words} of its SNAP explanations for PolicyBench's "
        "{boardHouseholds} households."
    )

    # The Texas resident: three models compute an ordinary benefit from wages
    # alone; the engine counts the financial assistance (and not the
    # educational assistance) as income, which takes the household above the
    # ordinary gross and net limits and leaves BBCE as its only route.
    sonnet_name = display["claude-sonnet-5.5"]
    wages_only = ("gpt-6-sol", "claude-opus-5.5", "claude-sonnet-5.5")
    texas_answers = {
        m: predictions[texas_id]["snap"][m]["prediction"] for m in wages_only
    }
    assert texas_answers["claude-opus-5.5"] == texas_answers["claude-sonnet-5.5"]
    for model in wages_only:
        assert texas_answers[model] > 0
        assert abs(texas_answers[model] - reference_amount) > 1
        assert not any(
            row["within_1_dollar"]
            for row in rows
            if (row["model"], row["scenario_id"]) == (model, texas_id)
        )
    assert "30% of monthly wages after the 20% earned-income" in explanation(
        texas_id, "gpt-6-sol"
    )
    assert "financial and educational assistance are not counted" in explanation(
        texas_id, "claude-opus-5.5"
    )
    assert "I counted wages only and treated the assistance amounts as excluded" in (
        explanation(texas_id, "claude-sonnet-5.5")
    )
    for parameters in snap_parameters.values():
        sources = parameters["unearned_income_sources"]
        assert "financial_assistance" in sources
        assert "educational_assistance" not in sources
    row_030 = by_id[texas_id]
    ratio_030 = float(row_030["gross_income_fpg_ratio_min"])
    wages_030 = texan["employment_income"]
    wages_only_ratio = ratio_030 * wages_030 / (wages_030 + financial_assistance)
    assert wages_only_ratio < snap_gross_limit < ratio_030
    assert texas_id in fail_gross & fail_net
    # The prompt labels the money only "financial assistance".
    for prompt in payload["scenarios"][texas_id]["prompt"].values():
        lines = [
            line
            for line in _household_block(prompt).splitlines()
            if "financial" in line.lower()
        ]
        assert lines == [f"- financial assistance: ${financial_assistance:,.0f}"]
    texas_paragraph = next(p for p in note["paragraphs"] if "labels that money" in p)
    assert re.findall(r'"([^"]+)"', texas_paragraph) == ["financial assistance"]
    pin(
        f"{sol6_name}, {opus_name}, and {sonnet_name} miss the {texas} resident's "
        "amount because they count less income than PolicyEngine does.",
        f"{sol6_name} answers ${{sol6On030}}, and {opus_name} and {sonnet_name} "
        "each answer ${opusOn030}.",
        "All three compute an ordinary benefit from wages alone.",
        "PolicyEngine also counts the ${financialAssistance} of financial "
        "assistance as income, which puts the household above SNAP's ordinary "
        "limits and leaves BBCE as its only route.",
        # SNAP excludes educational assistance (7 CFR 273.9(c)(3)); the engine's
        # unearned income sources count financial assistance and leave
        # educational assistance out (above).
        'The prompt labels that money only "financial assistance", without '
        "naming its source, and SNAP counts some kinds of assistance as income "
        "but excludes others, such as educational assistance.",
    )

    # What the prompt says, in every household's prompt and every answer
    # contract's variant.
    all_prompts = [
        prompt
        for scenario in payload["scenarios"].values()
        for prompt in scenario["prompt"].values()
    ]
    assert len(all_prompts) == 2 * board_households
    for scenario in payload["scenarios"].values():
        assert set(scenario["prompt"]) == {"tool", "json"}
    for prompt in all_prompts:
        assert all(sentence in prompt for sentence in PREFACE_SENTENCES)
        assert not re.search("categorical", prompt, re.IGNORECASE)
        # "Non-cash" appears only in charitable non-cash donations.
        assert not re.search(
            "non-cash",
            prompt.replace("charitable non-cash donations", ""),
            re.IGNORECASE,
        )
        tanf_lines = [line for line in prompt.splitlines() if "TANF" in line]
        assert tanf_lines == [
            "- tanf: annual Temporary Assistance for Needy Families (TANF) "
            "benefit amount"
        ]
    # Every quotation in the prompt paragraph is the preface's own wording.
    prompt_paragraph = next(
        paragraph for paragraph in note["paragraphs"] if "program take-up" in paragraph
    )
    quotes = re.findall(r'"([^"]+)"', prompt_paragraph)
    assert len(quotes) == len(PREFACE_SENTENCES)
    for quote, sentence in zip(quotes, PREFACE_SENTENCES, strict=True):
        assert quote.rstrip(".,").lower() in sentence.lower()
    pin(
        # Each prompt's only TANF line asks for the TANF amount (above).
        "No prompt mentions the non-cash benefit, and each mentions TANF only "
        "to ask for the household's TANF amount.",
        "Every prompt tells the model to treat any unlisted household fact or "
        'status "as false", to assume "program take-up when required", and not '
        'to infer unlisted "benefit receipt".',
        # The quotations follow the preface's order (above). The sentence says
        # what the rules tell a model, not what models do: only one
        # explanation of a $0 answer mentions TANF (below).
        "The rules on unlisted statuses and benefit receipt tell a model the "
        # "Can": the preface assumes take-up "when required", and whether that
        # reaches a non-cash benefit the prompt never names is a reading.
        "household lacks the non-cash benefit, while the take-up rule can tell "
        "it the household takes that benefit up.",
        # The engine's code reads eligibility for the non-cash benefit, from
        # the state's income and asset tests, and no receipt (above).
        "PolicyEngine applies BBCE to any household eligible for the non-cash "
        "benefit, without checking whether the household receives it or holds "
        "the state's authorization to receive it.",
        # Each fails the net income test, one also the gross, and none
        # receives TANF cash or SSI (above).
        "A model that requires receipt or authorization falls back on SNAP's "
        "ordinary tests, and each of the {householdCount:words} fails at least "
        "one.",
    )
    # The one $0 explanation that mentions TANF says Texas has no BBCE, and
    # later that the household receives neither TANF nor SSI.
    tanf_regex = re.compile(regexes["tanf"], re.IGNORECASE)
    zero_tanf = [
        (row["model"], row["scenario_id"])
        for row in zero_rows
        if tanf_regex.search(explanation(row["scenario_id"], row["model"]))
    ]
    assert zero_tanf == [("claude-sonnet-4.6", texas_id)]
    zero_tanf_model, zero_tanf_household = zero_tanf[0]
    sonnet46 = explanation(zero_tanf_household, zero_tanf_model)
    assert f"{texas} does NOT have broad-based categorical eligibility (BBCE)" in (
        sonnet46
    )
    assert f"{texas} not having BBCE, the household is ineligible" in sonnet46
    assert (
        "households receiving TANF/SSI" in sonnet46 and "receives neither" in sonnet46
    )
    pin(
        "Among the explanations for the {zeroAnswers} answers of $0, TANF "
        f"appears in {{zeroTanfMentions:words}}: {display[zero_tanf_model]} "
        f"writes that {texas} has no BBCE and that the "
        f"{names[zero_tanf_household]} resident receives neither TANF nor "
        "Supplemental Security Income."
    )

    # The Arizona resident: every model answers $0. Exactly three models give
    # Arizona's limit as the one before March, two of them (above) as its
    # BBCE limit and one as its gross income limit, in whatever form they
    # write the percentage.
    assert all(predictions[arizona]["snap"][m]["prediction"] == 0 for m in by_model)
    before_limit = re.compile(
        rf"(?<![\d.]){round(100 * az_before)}(?:\.0+)?\s*(?:%|percent)",
        re.IGNORECASE,
    )
    cites_before = sorted(
        m for m in by_model if before_limit.search(explanation(arizona, m))
    )
    assert cites_before == [
        "gemini-3-flash-preview",
        "gemini-3.5-flash",
        "gemini-3.8-flash",
    ]
    for model in ("gemini-3.5-flash", "gemini-3.8-flash"):
        assert before_limit.search(over_limit[(model, arizona)])
    assert (
        "exceeds Arizona's gross income limit for a one-person household, which "
        "is 185% of the Federal Poverty Level"
    ) in explanation(arizona, "gemini-3-flash-preview")
    assert "encoded upstream after 1.755.4" in az_change["basis"]
    arizona_over_models = {m for m, s in over_limit if s == arizona}
    assert arizona_over_models == {
        "gpt-6-astra",
        "gpt-6.1-sol",
        "gemini-3.5-flash",
        "gemini-3.8-flash",
    }
    assert arizona_over_models & set(cites_before) == {
        "gemini-3.5-flash",
        "gemini-3.8-flash",
    }
    assert set(cites_before) - arizona_over_models == {"gemini-3-flash-preview"}
    arizona_over_names = [
        display[m]
        for m in (
            "gpt-6-astra",
            "gpt-6.1-sol",
            "gemini-3.5-flash",
            "gemini-3.8-flash",
        )
    ]
    pin(
        f"All {{nModels}} models answer $0 for the {names[arizona]} resident, "
        f"whose gross income falls between {names[arizona]}'s old and new BBCE "
        "limits.",
        # The references come from the upgrade's engine, which encodes the
        # raise (the upgrade's record of the Arizona change, above).
        "PolicyBench's references use policyengine-us {engineVersion}, which "
        "encodes the raise.",
        f"{', '.join(arizona_over_names[:-1])}, and {arizona_over_names[-1]} "
        "write that the resident's income exceeds Arizona's categorical "
        f"eligibility limit; {arizona_over_names[2]} and {arizona_over_names[3]}, "
        f"along with {display['gemini-3-flash-preview']}, give "
        f"{names[arizona]}'s limit as {{azLimitBefore}}%, the limit before March.",
    )

    # The corrections. The September 3 note counted six households: four of
    # this note's five, the Michigan worker, and a second Texas household.
    worker_id, second_texan_id = "scenario_045", "scenario_112"
    assert previous["facts"]["deniedScenarios"] == sorted(
        [*full_year, worker_id, second_texan_id]
    )
    assert previous["facts"]["deniedCount"] == len(previous["facts"]["deniedScenarios"])
    previous_text = " ".join(previous["paragraphs"])
    # Its $287.68 is the unrounded minimum the references carried until the
    # r28 regeneration, which applies policyengine-us#9162's rounding.
    fixes = {
        revision["root_cause"]: revision
        for revision in reference_meta["revisions"]
        if revision.get("kind") == "upstream_fix"
    }
    min_fix = fixes["r28_snap_min_allotment_rounding"]
    assert "rounded to the nearest whole dollar" in min_fix["rule"]
    assert "PolicyEngine/policyengine-us#9162 (merged" in min_fix["upstream"]
    frozen = {
        c["scenario_id"]: c["frozen"]
        for c in min_fix["changed"]
        if c["variable"] == "snap"
    }
    assert set(frozen) == {*full_year, worker_id}
    assert len(set(frozen.values())) == 1
    previous_reference = f"{next(iter(frozen.values())):.2f}"
    # Unrounded: twelve months of it are not a whole number of dollars.
    assert not (float(previous_reference) / 12).is_integer()
    assert float(previous_reference) == previous["facts"]["referenceAnnual"]
    assert snap_exclusions[second_texan_id]["frozen_value"] == next(
        iter(frozen.values())
    )
    # The Michigan worker: scored at $0 since the r33 regeneration with
    # policyengine-us#9586, which counts the child support in gross income as
    # Michigan does; on 2.15.17 the worker's gross income exceeds Michigan's
    # BBCE limit in every month.
    r33 = fixes["r33_snap_child_support_treatment"]
    assert "PolicyEngine/policyengine-us#9586 (merged" in r33["upstream"]
    assert (
        "counts legally obligated child support paid to nonhousehold members in "
        "gross income and deducts it when computing net income"
    ) in r33["rule"]
    assert "list Michigan among those states" in r33["rule"]
    assert worker_id not in snap_exclusions and references[worker_id] == 0
    worker_row = by_id[worker_id]
    assert worker_row["state"] == "MI"
    assert set(worker_row["pathway_by_month"].split()) == {"ineligible"}
    assert worker_row["tanf_non_cash_gross_test_months"] == "0"
    assert float(worker_row["tanf_non_cash_gross_ratio_min"]) > high
    worker = _person(scenarios[worker_id], "head")
    assert worker["employment_income"] > 0 and worker["child_support_expense"] > 0
    # The version of this note published September 23 counted the worker
    # among its households; its next version, and every later one, did not.
    first = _git_json(BBCE_NOTE_FIRST_COMMIT, BBCE_NOTE_EARLIER_PATH)
    revised = _git_json(BBCE_NOTE_REVISED_COMMIT, BBCE_NOTE_EARLIER_PATH)
    assert first["slug"] == BBCE_NOTE_EARLIER and first["date"] == "2026-09-23"
    assert first["facts"]["householdCount"] == len(full_year) + 1
    assert revised["facts"]["householdCount"] == len(full_year)
    worker_link = f"/?country=us&scenario={worker_id}#scenarios"
    assert worker_link in {entry["href"] for entry in first["data"]}
    assert worker_link not in {entry["href"] for entry in revised["data"]}
    import subprocess

    later_commits = subprocess.run(
        [
            "git",
            "-C",
            str(ROOT),
            "rev-list",
            f"{BBCE_NOTE_FIRST_COMMIT}..HEAD",
            "--",
            BBCE_NOTE_EARLIER_PATH,
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert BBCE_NOTE_REVISED_COMMIT in later_commits
    # Each later commit that holds a version (the October 5 commit deletes it).
    held = 0
    for commit in later_commits:
        shown = subprocess.run(
            ["git", "-C", str(ROOT), "show", f"{commit}:{BBCE_NOTE_EARLIER_PATH}"],
            capture_output=True,
        )
        if shown.returncode != 0:
            continue
        version_then = json.loads(shown.stdout)
        assert version_then["facts"]["householdCount"] == len(full_year), commit
        assert worker_link not in {e["href"] for e in version_then["data"]}, commit
        held += 1
    assert held >= 3
    # The second Texas household: its reference assumed hours of work the
    # prompt does not list, and PolicyBench excludes it.
    second_texan = snap_exclusions[second_texan_id]
    assert second_texan["reason_code"] == "reference_depends_on_unlisted_input"
    assert second_texan["unlisted_input"] == "weekly_hours_worked_before_lsr"
    assumed_hours = re.search(
        r"the reference assumed (\d+) hours a week", second_texan["alternative_reading"]
    )
    assert assumed_hours is not None
    assert payload["scenarios"][second_texan_id]["state"] == "TX"
    for prompt in payload["scenarios"][second_texan_id]["prompt"].values():
        assert "hours" not in _household_block(prompt)
        farm_rent_lines = [
            line
            for line in _household_block(prompt).splitlines()
            if "farm rent" in line
        ]
        assert farm_rent_lines == ["- farm rent income: $1,920"]
    assert "the models counted farm-rent income the rules exclude." in previous_text
    for parameters in pathway_meta["snap_parameters"].values():
        assert "rental_income" in parameters["unearned_income_sources"]
        assert "farm_rent_income" not in parameters["unearned_income_sources"]
    # eCFR 7 CFR 273.9(b)(2)(ii) counts rental income minus business costs
    # as unearned income; (b)(1)(ii) treats rental income as self-employment
    # income when property management averages at least 20 hours a week.
    # Verified against the eCFR versioner XML for section 273.9:
    # https://www.ecfr.gov/api/versioner/v1/full/2026-10-01/title-7.xml?part=273&section=273.9
    # policyengine-us #9671 (merged October 3) adds farm rent to SNAP's
    # unearned income after this release's engine, 2.15.17.
    # The prompt does not name the source of its financial assistance, so
    # these listed facts do not establish a gross-income consequence.
    # Under the prompt's rule for unlisted numbers (0 hours), the exclusion
    # record's alternative value is the engine's $0, and the September 3
    # note's three models answered $0.
    assert second_texan["alternative_value"] == 0
    for model in TOP_MODELS:
        assert (
            payload["scenarioPredictions"][second_texan_id]["snap"][model]["prediction"]
            == 0
        )
    zero_hours = (
        "At 0 hours, as the prompt's rule for unlisted numbers reads, PolicyEngine "
        "gives that household $0, the answer "
        f"{', '.join(display[m] for m in TOP_MODELS[:-1])}, and "
        f"{display[TOP_MODELS[-1]]} gave in the September 3 note."
    )
    farm_rent_correction = (
        "The September 3 note also says SNAP excludes that household's farm "
        "rent, but SNAP counts rent, farm rent included, net of the costs of "
        "doing business: as unearned income under 7 CFR 273.9(b)(2)(ii), or as "
        "earned income under 273.9(b)(1)(ii) when a household member averages "
        "at least 20 hours a week managing the property."
    )
    farm_rent_engine = (
        "PolicyEngine counts farm rent from policyengine-us #9671, which "
        "postdates the references' engine, {engineVersion}."
    )
    pin(zero_hours, farm_rent_correction, farm_rent_engine)
    assert (
        "does not list. "
        + zero_hours
        + " "
        + farm_rent_correction
        + " "
        + farm_rent_engine
    ) in next(p for p in paragraphs if p.startswith("This note corrects "))
    # What the September 3 note said about receipt and the asset test, and
    # the four states it named.
    sept3_states = ["Connecticut", "Michigan", "Texas", "Wisconsin"]
    assert (
        f"{', '.join(sept3_states[:-1])}, and {sept3_states[-1]} confer SNAP "
        "eligibility on households receiving a TANF-funded non-cash benefit"
    ) in previous_text
    assert "and the net-income and asset tests waived." in previous_text
    assert {names[s] for s in full_year} == set(sept3_states)
    texas_asset_limit = march["TX"]["asset_limit"]
    # How PolicyEngine computed that note's amounts: its references' engine,
    # 1.755.4, is the one the September 22 pathway recomputation ran, whose
    # categorical eligibility programs read eligibility for the non-cash
    # benefit; on it, each of the four full-year households reaches its
    # $287.68 through that route, eligible for the non-cash benefit all year,
    # with no TANF and no receipt input in its scenario (above).
    meta_0922 = _load_json(PATHWAYS_0922_META_PATH)
    assert (
        previous["facts"]["referenceEngineVersion"]
        == meta_0922["policyengine_us_version"]
    )
    assert meta_0922["bbce_parameters"]["snap_categorical_eligibility_programs"] == [
        "ssi",
        "is_tanf_non_cash_eligible",
        "tanf",
    ]
    rows_0922 = {row["scenario_id"]: row for row in _read_csv(PATHWAYS_0922_PATH)}
    for scenario_id in full_year:
        row = rows_0922[scenario_id]
        assert f"{float(row['snap_frozen']):.2f}" == previous_reference
        assert abs(float(row["snap_frozen_engine"]) - float(row["snap_frozen"])) < 0.01
        assert row["tanf_non_cash_eligible_months"] == "12"
        assert float(row["tanf"]) == 0
        for column in ("pathway_jan_sep", "pathway_oct_dec"):
            assert row[column] in {"categorical_income", "categorical_both"}
    # Four of its six are this note's four full-year households.
    assert set(previous["facts"]["deniedScenarios"]) & set(households) == set(full_year)
    # The worker is over Michigan's BBCE limit (above), which is the high
    # limit the note names.
    assert "MI" in high_states
    pin(
        f"This note corrects PolicyBench's {_month_day(previous['date'])} note.",
        "That note counted {sept3HouseholdCount:words} households, "
        "{fullYearCount:words} of them among the {householdCount:words} here, at "
        "${sept3Reference} each, an amount PolicyBench computed from "
        "PolicyEngine's unrounded minimum.",
        # r28's rule and policyengine-us#9162 (above), and 2.15.17's formula,
        # read above when it is installed.
        "SNAP rounds the minimum to the nearest dollar, and so does PolicyEngine "
        "(policyengine-us #9162).",
        "One of the {sept3HouseholdCount:words}, a Michigan worker who pays "
        "child support, does not qualify.",
        # r33's rule: a state like Michigan counts the child support in gross
        # income and deducts it when computing net income (7 CFR 273.9(d)(5));
        # policyengine-us#9586 does the same, and the worker's gross income is
        # then above the 200% limit in every month (above).
        "Michigan counts that child support in gross income and deducts it when "
        "computing net income, which puts the worker's gross income above "
        "Michigan's {bbceGrossLimitHigh}% BBCE limit; PolicyEngine subtracted it "
        "from gross income until policyengine-us #9586.",
        f"The version of this note published {_month_day(first['date'])} "
        "counted the worker among its households.",
        "PolicyBench no longer scores another of the "
        "{sept3HouseholdCount:words}, a second Texas household, whose "
        "reference assumed {assumedHours} hours of work a week that the prompt "
        "does not list.",
        # Its text says receipt; its amounts came from eligibility (above).
        f"The {_month_day(previous['date'])} note described BBCE as covering "
        "households that receive the non-cash benefit, but PolicyEngine computed "
        "that note's amounts by applying BBCE to every household eligible for that "
        "benefit.",
        f"It also said {', '.join(sept3_states[:-1])}, and {sept3_states[-1]} "
        f"waive the asset test, but {texas} keeps a ${{bbceAssetLimitTx}} asset "
        "limit.",
    )

    # The September 3 note links this one and points to it in its last
    # paragraph (test_september_3_note_describes_the_later_release pins it).
    previous_links = {entry["label"]: entry["href"] for entry in previous["data"]}
    assert (
        previous_links[f"Later note on these households ({_month_day(note['date'])})"]
        == f"/notes/{note['slug']}"
    )
    assert previous["paragraphs"][-1].startswith(
        f"A later note, published {_month_day(note['date'])}, corrects this one. "
    )

    # The models the prose names by hand, and no sentence left unpinned.
    assert _named_models(text, display) == {
        "gpt-5.5",
        zero_tanf_model,
        "gpt-5.6-sol",
        # The September 3 note's three models, named in the corrections.
        "claude-fable-5.1",
        "kimi-k3",
        "gpt-6-luna",
        "gemini-3-flash-preview",
        "gemini-3.1-pro-preview",
        "gpt-6-astra",
        "gpt-6.1-sol",
        "claude-opus-5.5",
        "gpt-6-sol",
        "claude-sonnet-5.5",
        "gemini-3.5-flash",
        "gemini-3.8-flash",
    }
    unpinned = text
    for sentence in pinned:
        unpinned = unpinned.replace(sentence, "", 1)
    assert not unpinned.strip(), unpinned

    # The data links name each household as the prose does, and count the
    # households of each group (every link resolves, above).
    household_links = {
        f"{texas} resident": texas_id,
        f"{names[couple_id]} couple": couple_id,
        f"Disabled {names[michigan_id]} resident": michigan_id,
        f"{names[wisconsin_id]} surviving spouse": wisconsin_id,
        f"{names[arizona]} resident": arizona,
    }
    assert sorted(household_links.values()) == households
    for label, scenario_id in household_links.items():
        assert links[label] == f"/?country=us&scenario={scenario_id}#scenarios"
    assert not any(re.search(r"scenario_\d", label) for label in links)
    assert not any(worker_id in href for href in links.values())
    number_words = {4: "four", 5: "five"}
    assert (
        links[
            f"Every model's answer for the {number_words[len(households)]} "
            "households held back by income"
        ]
        == blob + BBCE_ROWS_PATH.relative_to(ROOT).as_posix()
    )
    assert (
        links[
            f"Every model's answer for the {number_words[len(savings_households)]} "
            "households held back by savings"
        ]
        == blob + BBCE_ASSET_ROWS_PATH.relative_to(ROOT).as_posix()
    )
    assert links["SNAP pathways under the release's references"] == (
        blob + PATHWAYS_0930_PATH.relative_to(ROOT).as_posix()
    )
    assert links["Reference upgrade record"] == (
        blob + "reference_audit/2026-09-28/README.md"
    )
    assert (
        links["Exclusion record"] == blob + EXCLUSIONS_PATH.relative_to(ROOT).as_posix()
    )
    for label, slug in (
        (f"Six SNAP households note ({_month_day(previous['date'])})", SNAP_NOTE),
        ("Reference audit note (September 22)", AUDIT_NOTE),
        ("Release note for dashboard-data-20260929 (September 29)", RELEASE_NOTE),
    ):
        assert links[label] == f"/notes/{slug}"
        assert _note(slug)["slug"] == slug

    derived = {
        "householdCount": len(households),
        "nModels": len(board),
        "minimumMonthly": _whole_or_cents(minimum),
        "minimumFromOctober": _whole_or_cents(minimum_from_october),
        "referenceAmount": _whole_or_cents(reference_amount),
        "fullYearCount": len(full_year),
        "azReference": _whole_or_cents(references[arizona]),
        "answers": len(rows),
        "zeroAnswers": len(zero_rows),
        "hits": sum(row["within_1_dollar"] for row in rows),
        "snapGrossLimit": round(100 * snap_gross_limit),
        "bbceGrossLimitHigh": high_limit,
        "bbceGrossLimitTx": round(100 * texas_limit),
        "azLimitBefore": round(100 * az_before),
        "wiAge": widow["age"],
        "azAge": arizonan["age"],
        "txAge": texan["age"],
        "financialAssistance": _whole_or_cents(financial_assistance),
        "ctSavings": _whole_or_cents(savings),
        "azSavings": _whole_or_cents(arizona_savings),
        "zeroTanfMentions": len(zero_tanf),
        "assetOnlyCount": len(savings_households),
        "assetOnlyAbove0Share": _percent(len(asset_above_zero), len(asset_returned)),
        "incomeAbove0Share": _percent(len(above_zero), len(returned)),
        "sol56Rank": _rank(by_model["gpt-5.6-sol"]["exact"], board),
        "lunaRank": _rank(by_model["gpt-6-luna"]["exact"], board),
        "splitModels": len(split_models),
        "assetOnlyBbceMentions": len(asset_mentions),
        "assetOnlyExplanations": len(asset_explained),
        "assetOnlyBbceAssets": sum(row["mentions_assets"] for row in asset_mentions),
        "incomeBbceMentions": len(income_mentions),
        "explanations": len(explained),
        "incomeBbceZeros": len(income_mention_zeros),
        "incomeBbceZeroOverLimit": len(over_limit),
        "overLimitAz": sum(s == arizona for _, s in over_limit),
        "overLimitTx": sum(s == texas_id for _, s in over_limit),
        "netLimitOnly": len(net_only),
        "formulaOnly": len(formula_only),
        "incomeBbceAbove0": len(above_mentions),
        "incomeBbceHits": len(income_hits),
        "staleMinimum": len(stale),
        "fy2025Minimum": fy2025_minimum,
        "fy2025MinimumAnnual": _whole_or_cents(stale_annual),
        "astraHits": best,
        "sol61Hits": len(sol61_hits),
        "opusOn108": _whole_or_cents(opus[wisconsin_id]),
        "sol6ZeroCount": sum(value == 0 for value in sol6.values()),
        "sol6BbceMentions": bbce_mentions("gpt-6-sol"),
        "boardHouseholds": board_households,
        "sol6On030": _whole_or_cents(texas_answers["gpt-6-sol"]),
        "opusOn030": _whole_or_cents(texas_answers["claude-opus-5.5"]),
        "engineVersion": engine,
        "sept3HouseholdCount": previous["facts"]["deniedCount"],
        "sept3Reference": previous_reference,
        "assumedHours": int(assumed_hours.group(1)),
        "bbceAssetLimitTx": _whole_or_cents(texas_asset_limit),
    }
    return derived


@pytest.mark.slow
def test_snap_pathways_20260930_regenerates() -> None:
    """Rerun the pathway recomputation on the references' engine and compare it
    with the committed CSV and meta, which the BBCE note test reads.

    It runs on policyengine-us 2.15.17, which the repository pins, and skips
    on any other version; it is marked slow, so CI deselects it. Run it with

      OPENBLAS_NUM_THREADS=1 uv run pytest -m slow tests/test_notes.py \\
        -k 20260930_regenerates
    """
    from importlib.metadata import PackageNotFoundError, version

    committed_meta = _load_json(PATHWAYS_0930_META_PATH)
    needed = committed_meta["policyengine_us_version"]
    try:
        engine = version("policyengine-us")
    except PackageNotFoundError:
        pytest.skip("policyengine-us is not installed")
    if engine != needed:
        pytest.skip(f"needs policyengine-us {needed}, found {engine}")
    sys.path.insert(0, str(ROOT / "scripts"))
    from snap_pathways_20260930 import build, csv_text

    rows, meta = build()
    assert csv_text(rows) == PATHWAYS_0930_PATH.read_bytes().decode("utf-8")
    regenerated = json.loads(json.dumps(meta))
    for record in (regenerated, committed_meta):
        record.pop("generated_at_utc")
    assert regenerated == committed_meta


# The release that superseded dashboard-data-20260922 on the same snapshot,
# which the September 22 notes' closing paragraphs describe, and the interim
# release between them.
LATER_RELEASE = "dashboard-data-20260922c"
INTERIM_RELEASE = "dashboard-data-20260922b"


def _later_facts(note: dict) -> dict:
    return {k: v for k, v in note["facts"].items() if k.startswith("later")}


def test_september_22_notes_point_to_the_later_release() -> None:
    """The two September 22 notes keep the facts of their release and close
    with the figures of the release that replaced it, recomputed here while
    that release is the frozen one."""
    sol, audit = _note(SOL6_NOTE), _note(AUDIT_NOTE)
    opening = (
        f"A later release, {LATER_RELEASE}, corrects the reference for one "
        "output: the SNAP amount of a Michigan worker who pays child support."
    )
    interim = (
        f"An interim release, {INTERIM_RELEASE}, excluded that output while the "
        "fix was open."
    )
    for note in (sol, audit):
        assert note["release"] == "dashboard-data-20260922"
        assert note["paragraphs"][-1].startswith(opening + " ")
        assert note["paragraphs"][-1].endswith(" " + interim)
        assert not any(LATER_RELEASE in p for p in note["paragraphs"][:-1])
        links = {entry["label"]: entry["href"] for entry in note["data"]}
        assert links[f"Later release {LATER_RELEASE}"] == (
            "https://github.com/PolicyEngine/policybench/releases/tag/" + LATER_RELEASE
        )
    if _frozen_release() != LATER_RELEASE:
        return

    # The same exclusions as the notes' release: the interim release's one
    # extra exclusion is gone, and no exclusion postdates the notes.
    exclusions = _load_json(EXCLUSIONS_PATH)["exclusions"]
    assert len(exclusions) == sol["facts"]["excluded"]
    assert not [e for e in exclusions if e["decided_on"] > sol["date"]]
    payload = _dashboard()
    assert payload["scenarios"]["scenario_045"]["state"] == "MI"
    head = next(
        person
        for person in json.loads(
            next(
                row["scenario_json"]
                for row in csv.DictReader(
                    (RUN_DIR / "scenarios.csv").open(encoding="utf-8", newline="")
                )
                if row["scenario_id"] == "scenario_045"
            )
        )["adults"]
        if person["name"] == "head"
    )
    assert head["inputs"]["child_support_expense"] > 0 and head["employment_income"] > 0
    # The worker's SNAP reference is regenerated at $0 with the merged fix;
    # the notes' release had regenerated it at $288 with r28 alone.
    assert _snap_references()["scenario_045"] == 0
    meta = _load_json(REFERENCE_META_PATH)
    r33 = next(
        revision
        for revision in meta["revisions"]
        if revision.get("root_cause") == "r33_snap_child_support_treatment"
    )
    assert r33["kind"] == "upstream_fix" and "#9586" in r33["upstream"]
    assert "merged" in r33["upstream"]
    assert [
        (c["scenario_id"], c["variable"], c["regenerated"]) for c in r33["changed"]
    ] == [("scenario_045", "snap", 0.0)]

    # The audit note: one more root cause fixed upstream, every other count
    # the same.
    audit_now = _reference_audit_facts()
    assert _later_facts(audit) == {"laterUpstreamFixed": audit_now["upstreamFixed"]}
    assert audit_now["upstreamFixed"] - audit["facts"]["upstreamFixed"] == 1
    for key, value in audit_now.items():
        if key != "upstreamFixed":
            assert audit["facts"][key] == value, key
    assert audit["paragraphs"][-1] == (
        opening + " policyengine-us subtracted that child support from gross "
        "income, while Michigan counts it in gross income and deducts it only "
        "when computing net income. PolicyEngine fixed this after the audit "
        "(policyengine-us #9586), so the later release regenerates the output "
        "with the fix: counted in gross income, the worker's income exceeds "
        "Michigan's broad-based categorical eligibility limit, and the reference "
        "is $0 instead of $288. That makes {laterUpstreamFixed} root causes "
        "fixed upstream; every other count in this note stays the same. " + interim
    )
    assert {entry["label"]: entry["href"] for entry in audit["data"]}[
        "Later note on the SNAP households that qualify through BBCE (October 5)"
    ] == f"/notes/{BBCE_NOTE}"

    # The GPT-6 Sol note: the figures that moved, and every other figure the
    # same on the later release.
    sol_now = _gpt6_sol_facts()
    assert _later_facts(sol) == {
        "laterSolExact": sol_now["solExact"],
        "laterOpusExact": sol_now["opusExact"],
        "laterOpus5AutoExact": sol_now["opus5AutoExact"],
    }
    moved = {"solExact", "opusExact", "opus5AutoExact"}
    for key, value in sol_now.items():
        if key not in moved:
            assert sol["facts"][key] == value, key
    # "The other scores, gaps, ranks and costs": every unchanged figure is one
    # of those, apart from the model and output counts ("the same outputs ...
    # references ... outputs").
    unchanged = set(sol_now) - moved
    kinds = {"Exact": "score", "Lead": "gap", "Gap": "gap", "Rank": "rank"}
    kinds["Cost"] = "cost"
    assert {k for k in unchanged if not k.endswith(tuple(kinds))} == {
        "nModels",
        "totalOutputs",
        "scoredOutputs",
        "regenerated",
        "excluded",
    }
    assert {kinds[s] for k in unchanged for s in kinds if k.endswith(s)} == {
        "score",
        "gap",
        "rank",
        "cost",
    }
    assert sol["paragraphs"][-1] == (
        opening + " PolicyEngine had subtracted that child support from the "
        "worker's gross income; with its fix (policyengine-us #9586), the worker "
        "does not qualify, and the reference falls from $288 to $0. PolicyBench "
        "scores the same outputs on the later release as on this one, "
        "regenerates the same references and excludes the same outputs. On the "
        "later release, GPT-6 Sol scores {laterSolExact}%, Claude Opus 5.5 "
        "scores {laterOpusExact}% and Claude Opus 5 scores "
        "{laterOpus5AutoExact}% in its tool_choice auto re-run. The note's "
        "other scores, gaps, ranks and costs stay the same. " + interim
    )


def test_september_3_note_describes_the_later_release() -> None:
    """The September 3 note closes by pointing to the October 5 note, which
    corrects it, and by stating how PolicyBench scores its six households
    from release dashboard-data-20260922c on. No reference revision after
    that release changes any of their SNAP references, and no exclusion of
    any of them postdates it, up to release 20261220, whose references and
    exclusions for the six are therefore 20260922c's and recompute the
    paragraph's figures. The release after it scores the Texas household's
    amount again."""
    root = _release_root(RELEASE_20261220)
    previous, bbce = _note(SNAP_NOTE), _note(BBCE_NOTE)
    later_note = _month_day(bbce["date"])
    assert previous["paragraphs"][-1] == (
        f"A later note, published {later_note}, corrects this one. From release "
        f"{LATER_RELEASE} on, PolicyBench scores the SNAP amounts of "
        "{laterScoredCount:words} of these {deniedCount:words} households at "
        "${laterReference} each, and scores a Michigan worker who pays child "
        "support at $0: PolicyEngine counts that child support in gross "
        "income, as Michigan does (policyengine-us #9586), and the worker does not "
        "qualify. PolicyBench no longer scores a Texas household's SNAP amount, "
        "which PolicyEngine computed with hours of work the prompt does not list."
    )
    assert not any(LATER_RELEASE in p for p in previous["paragraphs"][:-1])
    links = {entry["label"]: entry["href"] for entry in previous["data"]}
    assert links[f"Later note on these households ({later_note})"] == (
        f"/notes/{BBCE_NOTE}"
    )
    assert links[f"Later release {LATER_RELEASE}"] == (
        "https://github.com/PolicyEngine/policybench/releases/tag/" + LATER_RELEASE
    )

    # Release 20260922c carries the audit's revisions, all dated September 22;
    # none of the later ones, the engine upgrade of 20260929 among them,
    # changes the six's SNAP references.
    audit_day = "2026-09-22"
    denied = previous["facts"]["deniedScenarios"]
    meta = _load_json(_in(root, REFERENCE_META_PATH))
    later = [r for r in meta["revisions"] if r["date"] > audit_day]
    assert "engine_upgrade" in {r.get("kind") for r in later}
    for revision in later:
        assert not {
            c["scenario_id"]
            for c in revision.get("changed", [])
            if c["variable"] == "snap"
        } & set(denied)
    snap_exclusions = {
        e["scenario_id"]: e
        for e in _load_json(_in(root, EXCLUSIONS_PATH))["exclusions"]
        if e["variable"] == "snap"
    }
    for scenario_id in set(denied) & set(snap_exclusions):
        assert snap_exclusions[scenario_id]["decided_on"] <= audit_day
    references = _snap_references(_in(root, REFERENCES_PATH))
    scored = [s for s in denied if s not in snap_exclusions]
    at_minimum = [s for s in scored if references[s] > 0]
    # Four of the six are scored at $288, the Michigan worker at $0, and the
    # second Texas household stays excluded (unlisted hours of work).
    assert {references[s] for s in at_minimum} == {previous["facts"]["laterReference"]}
    assert previous["facts"]["laterReference"] == 288
    assert previous["facts"]["laterScoredCount"] == len(at_minimum) == 4
    assert previous["facts"]["deniedCount"] == len(denied) == 6
    assert sorted(set(scored) - set(at_minimum)) == ["scenario_045"]
    assert references["scenario_045"] == 0
    assert sorted(set(denied) - set(scored)) == ["scenario_112"]
    assert snap_exclusions["scenario_112"]["unlisted_input"] == (
        "weekly_hours_worked_before_lsr"
    )
    payload = _payload_at(root)
    assert payload["scenarios"]["scenario_045"]["state"] == "MI"
    assert payload["scenarios"]["scenario_112"]["state"] == "TX"
    r33 = next(
        r
        for r in meta["revisions"]
        if r.get("root_cause") == "r33_snap_child_support_treatment"
    )
    assert "PolicyEngine/policyengine-us#9586 (merged" in r33["upstream"]
    assert [(c["scenario_id"], c["regenerated"]) for c in r33["changed"]] == [
        ("scenario_045", 0.0)
    ]


@pytest.mark.slow
def test_snap_pathways_20260922_regenerates() -> None:
    """Rerun the September 22 pathway recomputation and compare it with the
    committed CSV and meta, which the note test reads.

    It needs the engine version behind the references, which the repository's
    environment does not pin, so it skips elsewhere. Run it with

      PYTHONPATH=. <1.755.4 venv>/bin/python -m pytest -m slow \\
        tests/test_notes.py -k regenerates
    """
    from importlib.metadata import PackageNotFoundError, version

    # The pathway files belong to release dashboard-data-20260922b, which the
    # September 23 version of the BBCE note read; once a later release is
    # frozen, the committed references they were checked against are in git
    # history, not in the snapshot this test reads.
    if _frozen_release() != INTERIM_RELEASE:
        pytest.skip("the pathway files belong to a superseded release")
    committed_meta = _load_json(PATHWAYS_0922_META_PATH)
    needed = committed_meta["policyengine_us_version"]
    try:
        engine = version("policyengine-us")
    except PackageNotFoundError:
        pytest.skip("policyengine-us is not installed")
    if engine != needed:
        pytest.skip(f"needs policyengine-us {needed}, found {engine}")
    sys.path.insert(0, str(ROOT / "scripts"))
    from snap_pathways_20260922 import build, csv_text

    rows, meta = build()
    assert csv_text(rows) == PATHWAYS_0922_PATH.read_bytes().decode("utf-8")
    regenerated = json.loads(json.dumps(meta))
    for record in (regenerated, committed_meta):
        record.pop("generated_at_utc")
    assert regenerated == committed_meta


# ----- Release dashboard-data-20260929 --------------------------------------

RELEASE_NOTE = "2026-09-29-claude-sonnet-5-5-debuts-fifth"
ADDED_MODELS = ("claude-sonnet-5.5", "grok-4.7", "deepseek-v4.1-flash")
# Release dashboard-data-20260929 was frozen by the merge of #182. Its note's
# facts are recomputed from the snapshot that commit holds, read from git, so
# they stay checked against their own release after a later one is frozen
# (RELEASE_20260929_COMMIT, with the other releases' commits, is above).
RELEASE_20260929 = "dashboard-data-20260929"
SERVING_CONFIG_PATH = SNAPSHOT_DIR / "model_serving_config.json"
UPGRADE_README = ROOT / "reference_audit/2026-09-28/README.md"
UPGRADE_CLUSTERS = ROOT / "reference_audit/2026-09-28/clusters.json"
UPGRADE_ACTIONS = ROOT / "reference_audit/2026-09-28/final_actions.json"
# The one output the audit excluded outside the engine revision, and the probe
# that computed both readings of it on policyengine-us 2.15.17.
MEDICAID_EXCLUSION = ("scenario_023", "head_medicaid_eligible")
MEDICAID_PROBE_PATH = (
    ROOT / "reference_audit/2026-09-28/verification/probe_023_medicaid.json"
)
# The no-tools exact scores release dashboard-data-20260922c published, copied
# from its release asset by scripts/release_20260922c_scores.py. The asset's
# sha256 is the one app/src/data.artifact.json pinned at commit 3220a7a6.
PREVIOUS_RELEASE = "dashboard-data-20260922c"
PREVIOUS_SCORES_PATH = ROOT / "notes/data/release_20260922c_exact.csv"
PREVIOUS_SCORES_META_PATH = PREVIOUS_SCORES_PATH.with_suffix(".csv.meta.json")
PREVIOUS_ASSET_SHA256 = (
    "01e7e72b3a6bdd2d3178ba32625ff769d5b81dc07541af6ea8da2c852774ddcc"
)
# The verification sweep on the newest policyengine-us release when
# PolicyBench checked PyPI before publishing.
PUBLICATION_CHECK_PATH = (
    ROOT / "reference_audit/2026-09-28/verification/latest_final_2170.csv"
)
# policyengine-us upload times on PyPI, as the upgrade's timing record read
# them (reference_audit/2026-09-28/verification/sweep_timing.json, which
# tests/test_reference_upgrade.py checks against the sweep and the build).
SWEEP_TIMING = json.loads(
    (ROOT / "reference_audit/2026-09-28/verification/sweep_timing.json").read_text()
)
ENGINE_UPLOADED_UTC = {
    version: uploaded[11:16]
    for version, uploaded in SWEEP_TIMING["pypi"]["wheel_uploaded_at_utc"].items()
}
# When PolicyBench read PyPI for the publication check, and the newest
# release it found then.
PYPI_READ_AT_UTC = SWEEP_TIMING["pypi"]["read_at_utc"]
PYPI_NEWEST_AT_READ = SWEEP_TIMING["pypi"]["newest_at_read"]
ORDINALS = {
    1: "first",
    2: "second",
    3: "third",
    4: "fourth",
    5: "fifth",
    6: "sixth",
    7: "seventh",
    8: "eighth",
    9: "ninth",
    10: "tenth",
}
# The engine upgrade's scored changes, keyed by the household's state.
UPGRADE_CHANGES = {
    "NJ": ("scenario_008", "state_refundable_credits"),
    "AZ": ("scenario_013", "snap"),
    "PA": ("scenario_028", "reduced_price_school_meals_eligible"),
    "NY": ("scenario_082", "state_refundable_credits"),
}


def _snapshot_20260929_root() -> Path:
    """A scratch tree holding paper/snapshot/20260501 exactly as
    RELEASE_20260929_COMMIT has it."""
    return _snapshot_root(RELEASE_20260929_COMMIT)


def _at_20260929(path: Path) -> Path:
    """A snapshot file as release 20260929's commit holds it."""
    return _in(_snapshot_20260929_root(), path)


def _dashboard_20260929() -> dict:
    return _payload_at(_snapshot_20260929_root())


def _release_20260929_tag() -> str:
    """The tag release 20260929's manifest names, after checking that it pins
    the payload its commit holds."""
    manifest = _load_json(_at_20260929(SNAPSHOT_DIR / "manifest.json"))
    payload = run_payload_path(_at_20260929(RUN_DIR))
    assert manifest["files"] == [
        {
            "path": payload.relative_to(_at_20260929(SNAPSHOT_DIR)).as_posix(),
            "sha256": _sha256_file(payload),
        }
    ]
    assert manifest["snapshot_date"] == SUPERSEDED_RELEASES[RELEASE_20260929]
    return manifest["published_dashboard_artifact"]["tag"]


def _engine_upgrade() -> dict:
    meta = _load_json(_at_20260929(REFERENCE_META_PATH))
    return next(r for r in meta["revisions"] if r.get("kind") == "engine_upgrade")


def _board_rows() -> list[dict]:
    return [
        row
        for row in _dashboard_20260929()["modelStats"]
        if row["condition"] == "no_tools"
    ]


@cache
def _previous_release_scores() -> dict[str, float]:
    """Every model's exact score as release dashboard-data-20260922c published
    it, from the committed fixture, checked against its record."""
    import hashlib

    meta = _load_json(PREVIOUS_SCORES_META_PATH)
    assert meta["release"] == PREVIOUS_RELEASE
    assert meta["asset_sha256"] == PREVIOUS_ASSET_SHA256
    assert meta["pointer"].endswith("3220a7a62b6be83032e9313c9df539c619ad8932")
    assert (
        hashlib.sha256(PREVIOUS_SCORES_PATH.read_bytes()).hexdigest()
        == meta["output_sha256"]
    )
    with PREVIOUS_SCORES_PATH.open(encoding="utf-8", newline="") as source:
        scores = {row["model"]: float(row["exact"]) for row in csv.DictReader(source)}
    assert len(scores) == meta["rows"]
    return scores


def _models_moving_up(
    before: dict[str, float], after: dict[str, float]
) -> list[tuple[str, list[str]]]:
    """Each model that moves above others, in its new order, with the models it
    passes, in their old order. Every pair of models whose order changes is one
    riser and one model it passes, so every other pair keeps its order."""
    old = {m: i for i, m in enumerate(sorted(before, key=lambda m: -before[m]))}
    new = {m: i for i, m in enumerate(sorted(before, key=lambda m: -after[m]))}
    passes: dict[str, list[str]] = {}
    for riser in before:
        for passed in before:
            if old[riser] > old[passed] and new[riser] < new[passed]:
                passes.setdefault(riser, []).append(passed)
    # A model that passes one model is not itself passed by a third: each
    # change reads as risers moving up past the models just above them.
    assert not set(passes) & {m for passed in passes.values() for m in passed}
    return [
        (riser, sorted(passes[riser], key=old.__getitem__))
        for riser in sorted(passes, key=new.__getitem__)
    ]


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


@cache
def _exact_under(
    previous_release: bool, *, score_audit_exclusions: bool = False
) -> dict[str, float]:
    """Every board model's exact score, recomputed from this snapshot's
    predictions and weights on the current references or on the previous
    release's: the references with the engine upgrade's changes reverted to
    their previous values, scored without the exclusions it added or the
    audit's (final_actions.json audit_exclusions). With
    ``score_audit_exclusions``, the current references are scored with the
    audit's exclusions put back, which isolates the audit's effect."""
    import pandas as pd

    from policybench.scorer_vectors import canonical_filtered_scores
    from policybench.spec import output_group_id

    payload = _dashboard_20260929()
    reference = pd.read_csv(_at_20260929(REFERENCES_PATH))
    changes = _engine_upgrade()["changed"]
    added = {(c["scenario_id"], c["variable"]) for c in changes}
    excluded = {
        (e["scenario_id"], e["variable"])
        for e in _load_json(_at_20260929(EXCLUSIONS_PATH))["exclusions"]
    }
    audit = {
        (a["scenario_id"], a["variable"])
        for a in _load_json(UPGRADE_ACTIONS).get("audit_exclusions", [])
    }
    if previous_release:
        for change in changes:
            row = (reference["scenario_id"] == change["scenario_id"]) & (
                reference["variable"] == change["variable"]
            )
            assert row.sum() == 1
            reference.loc[row, "value"] = change["previous"]
        excluded -= added | audit
    elif score_audit_exclusions:
        excluded -= audit
    keys = zip(reference["scenario_id"], reference["variable"], strict=True)
    scored = reference[[key not in excluded for key in keys]]
    predictions = pd.DataFrame(
        [
            (model, scenario_id, variable, entry.get("prediction"))
            for scenario_id, outputs in payload["scenarioPredictions"].items()
            for variable, by_model in outputs.items()
            for model, entry in by_model.items()
        ],
        columns=["model", "scenario_id", "variable", "prediction"],
    )
    weights: dict[str, float] = {}
    for variable, weight in payload["globalWeights"]["household"].items():
        group = output_group_id(variable)
        weights[group] = weights.get(group, 0.0) + weight
    scores, _ = canonical_filtered_scores(
        scored, predictions, weights, set(weights), "all", "exact"
    )
    return scores


@cache
def _added_model_responses() -> dict[str, dict]:
    """Per added model: its answer rows in the frozen predictions, and the
    model names and system fingerprints the provider reported on them."""
    seen = {
        model: {"rows": 0, "resolved": set(), "fingerprints": set()}
        for model in ADDED_MODELS
    }
    with gzip.open(
        _at_20260929(PREDICTIONS_PATH), "rt", encoding="utf-8", newline=""
    ) as source:
        for row in csv.DictReader(source):
            record = seen.get(row["model"])
            if record is None:
                continue
            record["rows"] += 1
            record["resolved"].add(row["provider_resolved_model"])
            record["fingerprints"].add(row["provider_system_fingerprint"])
    return seen


def _matches(prediction: float | None, reference: float) -> bool:
    return prediction is not None and abs(prediction - reference) <= 1


def _release_20260929_facts() -> dict:
    """The release note's facts, computed on release 20260929's snapshot."""
    import math

    from policybench.paper_results import MODEL_DISPLAY_NAMES

    rows = _board_rows()
    by_model = {row["model"]: row for row in rows}
    sonnet, grok, flash = (by_model[m] for m in ADDED_MODELS)
    luna, sol = by_model["gpt-6-luna"], by_model["gpt-6-sol"]
    opus, sol56 = by_model["claude-opus-5.5"], by_model["gpt-5.6-sol"]
    serving = _load_json(_at_20260929(SERVING_CONFIG_PATH))["models"]
    meta = _load_json(_at_20260929(REFERENCE_META_PATH))
    upgrade = _engine_upgrade()
    exclusions = _load_json(_at_20260929(EXCLUSIONS_PATH))["exclusions"]
    excluded = {(e["scenario_id"], e["variable"]) for e in exclusions}
    changes = {(c["scenario_id"], c["variable"]): c for c in upgrade["changed"]}
    scored_changes = {
        key: change
        for key, change in changes.items()
        if key not in excluded and key in UPGRADE_CHANGES.values()
    }
    within_tolerance = [
        change
        for key, change in changes.items()
        if key not in excluded and key not in scored_changes
    ]
    # The verification sweep on the newest release when PolicyBench read PyPI.
    with PUBLICATION_CHECK_PATH.open(encoding="utf-8", newline="") as source:
        (check_engine,) = {row["engine"] for row in csv.DictReader(source)}
    assert check_engine == PYPI_NEWEST_AT_READ
    # The BBCE note's households on this release (its September 29 data
    # files): held back by income, the Arizona household among them, and held
    # back by savings.
    payload = _dashboard_20260929()
    income_held = _load_json(
        ROOT / "notes/data/bbce_households_20260929.csv.meta.json"
    )["households"]
    savings_held = _load_json(
        ROOT / "notes/data/bbce_asset_households_20260929.csv.meta.json"
    )["households"]
    assert UPGRADE_CHANGES["AZ"][0] in income_held
    bbce_states = [
        STATE_NAMES[payload["scenarios"][s]["state"]]
        for s in income_held
        if s != UPGRADE_CHANGES["AZ"][0]
    ]
    # The revision's own new exclusions: outputs it changed that left scoring.
    new_exclusions = [change for key, change in changes.items() if key in excluded]
    assert set(scored_changes) == set(UPGRADE_CHANGES.values())
    assert all(abs(c["regenerated"] - c["previous"]) <= 1 for c in within_tolerance)

    def before_after(state: str) -> tuple[int | str, int | str]:
        change = scored_changes[UPGRADE_CHANGES[state]]
        return (
            _whole_or_cents(change["previous"]),
            _whole_or_cents(change["regenerated"]),
        )

    # The incumbents: the models release 20260922c published, with the scores
    # it published, against their scores on this release's references.
    before = _previous_release_scores()
    incumbents = sorted(before)
    assert set(by_model) - set(incumbents) == set(ADDED_MODELS)
    after = {m: by_model[m]["exact"] for m in incumbents}
    drift = [after[m] - before[m] for m in incumbents]
    risers = _models_moving_up(before, after)
    # The audit's exclusion (final_actions.json audit_exclusions): the
    # California household head's Medicaid eligibility, with the head's MAGI
    # as a share of the poverty guideline from the probe behind it, and how
    # the incumbents had answered it.
    (audit,) = _load_json(UPGRADE_ACTIONS)["audit_exclusions"]
    medicaid = (audit["scenario_id"], audit["variable"])
    assert medicaid == MEDICAID_EXCLUSION and medicaid in excluded
    probe = _load_json(MEDICAID_PROBE_PATH)
    stated = probe["results"]["latest_final/stated_facts"]
    expansion = re.search(
        r"above the (\d+)% limit for the adult expansion group",
        audit["exclusion"]["alternative_reading"],
    )
    assert expansion is not None
    medicaid_answers = payload["scenarioPredictions"][medicaid[0]][medicaid[1]]
    medicaid_reference = next(
        e["frozen_value"]
        for e in exclusions
        if (e["scenario_id"], e["variable"]) == medicaid
    )
    # A 0/1 flag matches only when equal; the $1 tolerance is for amounts.
    matched = [
        m
        for m in incumbents
        if medicaid_answers[m].get("prediction") == medicaid_reference
    ]

    derived = {
        "nModels": len(rows),
        "sonnetExact": _display_one_decimal(sonnet["exact"]),
        "sonnetRank": _rank(sonnet["exact"], rows),
        "lunaExact": _display_one_decimal(luna["exact"]),
        "lunaRank": _rank(luna["exact"], rows),
        # "less than {gap} points ahead": the gap rounded up to hundredths.
        "lunaSonnetGapBelow": math.ceil((luna["exact"] - sonnet["exact"]) * 100) / 100,
        "grokExact": _display_one_decimal(grok["exact"]),
        "grokRank": _rank(grok["exact"], rows),
        "flashExact": _display_one_decimal(flash["exact"]),
        "flashRank": _rank(flash["exact"], rows),
        "solExact": _display_one_decimal(sol["exact"]),
        "opusExact": _display_one_decimal(opus["exact"]),
        "sol56Exact": _display_one_decimal(sol56["exact"]),
        "sonnetCost": _cost_per_household(sonnet),
        "lunaCost": _cost_per_household(luna),
        "flashCost": _cost_per_household(flash),
        "grokCost": _cost_per_household(grok),
        "grokTimeoutSeconds": serving["grok-4.7"]["request_timeout_seconds"],
        "flashAnswers": _added_model_responses()["deepseek-v4.1-flash"]["rows"],
        "previousEngine": upgrade["previous_engine_version"].removeprefix(
            "policyengine-us "
        ),
        "engineVersion": upgrade["engine_version"].removeprefix("policyengine-us "),
        "upstreamFixed": sum(
            1 for r in meta["revisions"] if r.get("kind") == "upstream_fix"
        ),
        "conventions": sum(
            1 for r in meta["revisions"] if r.get("kind", "convention") == "convention"
        ),
        "scoredChanges": len(scored_changes),
        "njBefore": before_after("NJ")[0],
        "njAfter": before_after("NJ")[1],
        "azBefore": before_after("AZ")[0],
        "azAfter": before_after("AZ")[1],
        "nyBefore": before_after("NY")[0],
        "nyAfter": before_after("NY")[1],
        "newExclusions": len(new_exclusions),
        "scoredOutputs": sonnet["n"],
        "totalOutputs": sum(1 for _ in open(_at_20260929(REFERENCES_PATH))) - 1,
        "engineUploadedUtc": ENGINE_UPLOADED_UTC[
            upgrade["engine_version"].removeprefix("policyengine-us ")
        ],
        "checkEngine": check_engine,
        "checkPypiReadUtc": PYPI_READ_AT_UTC[11:16],
        "bbceIncomeHeldStates": ", ".join(bbce_states[:-1]) + " and " + bbce_states[-1],
        "bbceIncomeHeldCount": len(bbce_states),
        "bbceAssetHeldCount": len(savings_held),
        "excluded": len(exclusions),
        "withinTolerance": len(within_tolerance),
        "rechecked": len(upgrade["excluded_outputs_rechecked"]),
        "incumbents": len(incumbents),
        "driftMin": round(min(drift), 2),
        "driftMax": round(max(drift), 2),
        "medicaidMatched": len(matched),
        "medicaidMissed": len(incumbents) - len(matched),
        "riserCount": len(risers),
        "medicaidIncomePercent": round(100 * stated["medicaid_income_level"]),
        "expansionLimitPercent": int(expansion.group(1)),
    }
    # Dated historical notes keep the display names used when written
    # (docs/benchmark_card.md, "Model display names"); October 2026 notes
    # predated the Flash-Lite hyphenation update.
    historical_names = {
        **MODEL_DISPLAY_NAMES,
        "gemini-3.1-flash-lite-preview": "Gemini 3.1 Flash Lite Preview",
    }
    for ordinal, (riser, passed) in zip(
        ("One", "Two", "Three", "Four", "Five"), risers, strict=True
    ):
        derived[f"riser{ordinal}"] = historical_names[riser]
        derived[f"riser{ordinal}Passed"] = _and([historical_names[m] for m in passed])
    # Grok 4.7's card records the timeout its onboarding probe ran past.
    from policybench.model_cards import MODEL_CARDS

    onboarding = re.search(
        r"A first attempt with a (\d+)s timeout", MODEL_CARDS["xai/grok-4.7"].notes
    )
    assert onboarding is not None
    derived["grokOnboardingTimeoutSeconds"] = int(onboarding.group(1))
    # Arizona's limits, as the reference sidecar records the change.
    arizona = re.search(
        r"from (\d+)% to (\d+)% of poverty from benefit month 03/2026",
        scored_changes[UPGRADE_CHANGES["AZ"]]["basis"],
    )
    assert arizona is not None
    derived["azLimitBefore"] = int(arizona.group(1))
    derived["azLimitAfter"] = int(arizona.group(2))
    assert len(risers) == 5
    assert {row["n"] for row in rows} == {derived["scoredOutputs"]}
    return derived


def test_release_20260929_note() -> None:
    """The September 29 release note: its facts recompute from release
    20260929's snapshot, as its commit holds it, and every sentence is pinned
    beside the evidence for it."""
    from policybench.model_cards import MODEL_CARDS
    from policybench.paper_results import MODEL_DISPLAY_NAMES, MODEL_RELEASE_DATES

    note = _note(RELEASE_NOTE)
    assert note["release"] == RELEASE_20260929
    facts = note["facts"]
    assert facts == _release_20260929_facts()
    text = " ".join(note["paragraphs"])
    pinned: list[str] = []

    def pin(*sentences: str) -> None:
        for sentence in sentences:
            assert text.count(sentence) == 1, sentence
            pinned.append(sentence)

    rows = _board_rows()
    by_model = {row["model"]: row for row in rows}
    display = {m: MODEL_DISPLAY_NAMES[m] for m in by_model}

    # The three additions are the models release 20260922c lacked, and it
    # published every other board model.
    previous = _previous_release_scores()
    assert set(by_model) - set(previous) == set(ADDED_MODELS)
    assert set(previous) <= set(by_model)
    assert len(previous) == facts["incumbents"] == 42
    # The title: Sonnet 5.5's rank as an ordinal, and the sidecar's engine.
    engine = _engine_upgrade()["engine_version"].removeprefix("policyengine-us ")
    ordinal = ORDINALS[facts["sonnetRank"]]
    assert note["title"] == (
        f"Claude Sonnet 5.5 debuts {ordinal} as the references move to "
        f"policyengine-us {engine}"
    )
    assert note["slug"] == f"{note['date']}-claude-sonnet-5-5-debuts-{ordinal}"
    assert facts["engineVersion"] == engine
    assert (
        _release_20260929_tag()
        == note["release"]
        == "dashboard-data-" + (note["date"].replace("-", ""))
    )
    ranked = sorted(rows, key=lambda row: -row["exact"])
    assert [row["model"] for row in ranked[:5]] == [
        "gpt-6-sol",
        "claude-opus-5.5",
        "gpt-5.6-sol",
        "gpt-6-luna",
        "claude-sonnet-5.5",
    ]
    # "About level": GPT-6 Luna leads Claude Sonnet 5.5 by under 0.1 points.
    assert 0 < by_model["gpt-6-luna"]["exact"] - by_model["claude-sonnet-5.5"]["exact"]
    assert (
        by_model["gpt-6-luna"]["exact"] - by_model["claude-sonnet-5.5"]["exact"] < 0.1
    )
    pin(
        "Claude Sonnet 5.5, Grok 4.7 and DeepSeek V4.1 Flash joined the board on "
        "2026-09-29, bringing it to {nModels} models.",
        "Claude Sonnet 5.5 gets {sonnetExact}% of answers right and ranks "
        "#{sonnetRank} of {nModels}.",
    )
    _assert_score_definition()
    pin(
        SCORE_DEFINITION,
        SCORE_WEIGHTING,
        "GPT-6 Luna, #{lunaRank}, also rounds to {lunaExact}% and sits about level "
        "with Claude Sonnet 5.5, less than {lunaSonnetGapBelow} points ahead.",
        "Grok 4.7 scores {grokExact}% (#{grokRank}) and DeepSeek V4.1 Flash "
        "{flashExact}% (#{flashRank}).",
        # The previous release's leader, recomputed on its references.
        "GPT-6 Sol still leads at {solExact}%, ahead of Claude Opus 5.5 "
        "({opusExact}%) and GPT-5.6 Sol ({sol56Exact}%).",
    )
    # "Still": release 20260922c published GPT-6 Sol first too.
    assert max(previous, key=previous.get) == "gpt-6-sol"

    # DeepSeek V4.1 Flash is priced at the standard (peak) list rate the
    # pricing page gives, wherever in the day its requests landed.
    from policybench.config import PRICE_OVERRIDES_PER_1M

    assert PRICE_OVERRIDES_PER_1M["deepseek-v4.1-flash"] == {
        "input": 0.30,
        "output": 1.20,
        "cache_read": 0.006,
    }
    config_source = re.sub(
        r"\s*#\s*", " ", (ROOT / "policybench/config.py").read_text()
    )
    assert "The row is priced at the peak list rate whenever the run happens" in (
        config_source
    )
    pin(
        "Claude Sonnet 5.5 costs ${sonnetCost} a household, against ${lunaCost} "
        "for GPT-6 Luna.",
        "DeepSeek V4.1 Flash costs ${flashCost} at DeepSeek's peak list "
        "price, and Grok 4.7 costs ${grokCost}.",
    )

    # Serving: the frozen configuration and the model cards' onboarding notes.
    serving = _load_json(_at_20260929(SERVING_CONFIG_PATH))["models"]
    for model in ("claude-sonnet-5.5", "claude-opus-5.5", "claude-fable-5.1"):
        assert serving[model]["answer_contract"] == "json"
        assert serving[model]["tool_choice"] is None
    sonnet_card = MODEL_CARDS["claude-sonnet-5-5"].notes
    assert "rejects forced tool use" in sonnet_card
    assert "as on Opus 5.5 and Fable 5.1" in sonnet_card
    assert "provider default (adaptive thinking" in sonnet_card
    assert serving["claude-sonnet-5.5"]["evidence"]["treatment_fingerprint"][
        "thinking"
    ] == {"mode": "provider_default"}
    assert serving["grok-4.7"]["answer_contract"] == "tool"
    assert serving["grok-4.7"]["tool_choice"] == "forced"
    assert "timed out on the whole-scenario probe" in MODEL_CARDS["xai/grok-4.7"].notes
    flash = _added_model_responses()["deepseek-v4.1-flash"]
    assert serving["deepseek-v4.1-flash"]["provider_id"] == "deepseek/deepseek-flash"
    assert flash["resolved"] == {"deepseek-flash"}
    assert len(flash["fingerprints"]) == 1 and "" not in flash["fingerprints"]
    assert MODEL_RELEASE_DATES["deepseek-v4.1-flash"] == "2026-09-10"
    registry = (ROOT / "policybench/paper_results.py").read_text()
    assert "api-docs.deepseek.com/news/news260910" in registry
    assert "live on the API as deepseek-flash" in registry
    pin(
        "Claude Sonnet 5.5's API rejects forced tool calls, as Claude Opus 5.5's and "
        "Claude Fable 5.1's do, so Claude Sonnet 5.5 answers as a JSON object and "
        "reasons with adaptive thinking, the provider default.",
        "Grok 4.7 answers through the forced tool call, and PolicyBench gives it a "
        "{grokTimeoutSeconds}-second request timeout, because the model ran past a "
        "{grokOnboardingTimeoutSeconds}-second timeout on PolicyBench's "
        "whole-household onboarding probe.",
        "DeepSeek serves V4.1 Flash under the alias deepseek-flash, and all "
        "{flashAnswers} of the row's answers report that alias and one system "
        "fingerprint; none reports a version.",
        "DeepSeek's September 10 release note identifies V4.1 Flash as the model "
        "behind that alias, so PolicyBench uses that name for the row.",
    )

    # The engine move, as the upgrade record states it, with each release's
    # PyPI upload time, and the check on the newest release when PolicyBench
    # read PyPI before publishing.
    readme = re.sub(r"\s+", " ", UPGRADE_README.read_text())
    check = facts["checkEngine"]
    assert (
        f"policyengine-us {engine}, the newest release when PolicyBench began "
        "sweeping the references on 2026-09-29 (uploaded "
        f"{facts['engineUploadedUtc']} UTC)"
    ) in readme
    assert (
        f"policyengine-us {check}, the newest release when PolicyBench checked "
        f"PyPI on {PYPI_READ_AT_UTC[:10]} at {facts['checkPypiReadUtc']} UTC, gives "
        f"the same value as {engine} for all {facts['totalOutputs']:,} outputs"
    ) in readme
    assert "are all in 2.15.17 and need no module" in readme
    assert "The nine publication conventions" in readme
    assert facts["conventions"] == 9
    manifest = _load_json(_at_20260929(SNAPSHOT_DIR / "manifest.json"))
    refresh = manifest["reference_output_refresh"]
    assert refresh["policyengine_us_version"] == facts["engineVersion"]
    # PolicyBench began sweeping on the day it rebuilt the references.
    assert refresh["regenerated_at_utc"][:10] == "2026-09-29"
    # The freeze the conventions hold: the references' first generation, and
    # the date the upgrade's rule names.
    assert refresh["generated_at_utc"][:10] == "2026-07-03"
    assert (
        "law published before the 2026-07-03 reference freeze"
        in (_engine_upgrade()["rule"])
    )
    # The check ran the conventions plus the Maryland output-scope adapter.
    with PUBLICATION_CHECK_PATH.open(encoding="utf-8", newline="") as source:
        assert {row["fix"] for row in csv.DictReader(source)} == {"latest_final"}
    final_module = (
        ROOT / "reference_audit/2026-09-28/fixes/latest_final.py"
    ).read_text()
    assert (
        'PARTS = ("latest_conventions", "latest_md_local_output_scope")' in final_module
    )
    assert "keeps Maryland county\nincome tax out of the state income tax output" in (
        final_module
    )
    pin(
        "In this release, PolicyBench also moves its scored references from "
        "policyengine-us {previousEngine} to {engineVersion}, the newest release when "
        "PolicyBench began sweeping the references on 2026-09-29 (PolicyEngine "
        "uploaded that version at {engineUploadedUtc} UTC).",
        "The newer version includes the {upstreamFixed:words} upstream fixes that "
        "PolicyBench applied as sandbox fixes for the September 22 references, and "
        "it encodes law the older version lacked.",
        "PolicyBench still builds each scored reference from the stated facts and from "
        "law that governments published before it froze the references on 2026-07-03, "
        "so it ported its {conventions:words} publication conventions to the new "
        "version.",
        "With those conventions and an adapter that keeps Maryland county tax out "
        "of state income tax, policyengine-us {checkEngine}, the newest release "
        f"when PolicyBench checked PyPI on {PYPI_READ_AT_UTC[:10]} at "
        "{checkPypiReadUtc} UTC, gives the same value as {engineVersion} for all "
        "{totalOutputs} outputs.",
    )

    # The four scored changes, each with the basis the sidecar records.
    changes = {
        state: next(
            c
            for c in _engine_upgrade()["changed"]
            if (c["scenario_id"], c["variable"]) == key
        )
        for state, key in UPGRADE_CHANGES.items()
    }
    payload = _dashboard_20260929()
    for state, (scenario_id, _) in UPGRADE_CHANGES.items():
        assert payload["scenarios"][scenario_id]["state"] == state
    assert (
        "2026-2028 (P.L.2026, c.26, approved June 30, 2026)" in (changes["NJ"]["basis"])
    )
    assert "7 CFR 245.6(a)(5)(ii)" in changes["PA"]["basis"]
    assert (
        "Child support received counts as household income" in (changes["PA"]["basis"])
    )
    assert (
        "policyengine-us added it to the school-meal income sources"
        in (changes["PA"]["basis"])
    )
    assert (changes["PA"]["previous"], changes["PA"]["regenerated"]) == (1.0, 0.0)
    assert "Empire State child credit phase-out rounding" in changes["NY"]["basis"]
    assert "policyengine-us#9425" in changes["NY"]["basis"]
    pin(
        "The new version changes {scoredChanges:words} scored references and moves "
        "another {withinTolerance:words} by less than $1.",
        "Under the child tax credit schedule for 2026 to 2028 that New Jersey approved "
        "on June 30, one household's state refundable credits rise from ${njBefore} to "
        "${njAfter}.",
        "Arizona raised the income limit for its broad-based categorical eligibility "
        "from {azLimitBefore}% to {azLimitAfter}% of the poverty guideline effective "
        "March, so an Arizona household's SNAP reference rises from ${azBefore} to "
        "${azAfter}.",
        "policyengine-us now counts the child support a household receives as "
        "school-meal income, so a Pennsylvania household no longer qualifies for "
        "reduced-price meals.",
        "With PolicyEngine's fix to the rounding in New York's Empire State child "
        "credit phase-out (policyengine-us #9425), a New York household's state "
        "refundable credits rise from ${nyBefore} to ${nyAfter}.",
    )

    # The new exclusions: federal income tax, the SALT refund reading. The
    # engine revision lists them; the one other exclusion decided that day is
    # the audit's (final_actions.json audit_exclusions), which it does not.
    revised = {(c["scenario_id"], c["variable"]) for c in _engine_upgrade()["changed"]}
    decided = [
        e
        for e in _load_json(_at_20260929(EXCLUSIONS_PATH))["exclusions"]
        if e["decided_on"] == note["date"]
    ]
    new = [e for e in decided if (e["scenario_id"], e["variable"]) in revised]
    (medicaid,) = [
        e for e in decided if (e["scenario_id"], e["variable"]) not in revised
    ]
    assert len(new) == facts["newExclusions"]
    # Every rechecked output is excluded, and its value moved on the new engine.
    excluded_keys = {
        (e["scenario_id"], e["variable"])
        for e in _load_json(_at_20260929(EXCLUSIONS_PATH))["exclusions"]
    }
    for record in _engine_upgrade()["excluded_outputs_rechecked"]:
        assert (record["scenario_id"], record["variable"]) in excluded_keys
        assert record["value_on_2_15_17"] != record["kept_value"]
    for exclusion in new:
        assert exclusion["variable"] == "federal_income_tax_before_refundable_credits"
        assert exclusion["reason_code"] == "reference_depends_on_unlisted_input"
        assert (
            "counts the whole refund in gross income"
            in (exclusion["alternative_reading"])
        )
        assert "26 U.S.C. 111(a)" in exclusion["alternative_reading"]
    # The audit's exclusion: the California household head's Medicaid
    # eligibility turns on the same unlisted input as the household's SNAP,
    # which the upgrade re-reviewed; the probe computed both readings.
    assert (medicaid["scenario_id"], medicaid["variable"]) == MEDICAID_EXCLUSION
    assert payload["scenarios"][MEDICAID_EXCLUSION[0]]["state"] == "CA"
    assert medicaid["reason_code"] == "reference_depends_on_unlisted_input"
    snap_exclusion = next(
        e
        for e in _load_json(_at_20260929(EXCLUSIONS_PATH))["exclusions"]
        if (e["scenario_id"], e["variable"]) == (MEDICAID_EXCLUSION[0], "snap")
    )
    assert (
        medicaid["unlisted_input"]
        == snap_exclusion["unlisted_input"]
        == "meets_ssi_disability_criteria"
    )
    assert any(
        (r["scenario_id"], r["variable"]) == (MEDICAID_EXCLUSION[0], "snap")
        for r in _engine_upgrade()["excluded_outputs_rechecked"]
    )
    (audit,) = _load_json(UPGRADE_ACTIONS)["audit_exclusions"]
    assert audit["flagged_by"] == "excl_snap_ssi_disability"
    assert audit["exclusion"] == medicaid
    assert "42 CFR 435.540(a)" in medicaid["alternative_reading"]
    assert "Working Disabled Program" in medicaid["alternative_reading"]
    assert "tests the broad is_disabled flag instead" in medicaid["alternative_reading"]
    probe = _load_json(MEDICAID_PROBE_PATH)["results"]
    assert (medicaid["frozen_value"], medicaid["alternative_value"]) == (1.0, 0.0)
    assert probe["latest_final/stated_facts"]["head_medicaid_eligible"] == 1.0
    assert probe["latest_final_wdp_ssa_definition/reading_a"][
        "head_medicaid_eligible"
    ] == (0.0)
    assert probe["latest_final_wdp_ssa_definition/reading_b"][
        "head_medicaid_eligible"
    ] == (1.0)
    # The head's only disability fact is the general flag.
    head = _person(
        _scenario_inputs(_at_20260929(RUN_DIR))[MEDICAID_EXCLUSION[0]], "head"
    )
    assert head["is_disabled"] is True
    assert not {k for k in head if "disab" in k or "ssi" in k} - {"is_disabled"}
    pin(
        "PolicyBench stops scoring {newExclusions:words} federal income tax outputs.",
        "policyengine-us {engineVersion} counts the whole of a listed state and "
        "local tax refund as income.",
        "Under federal law, a household counts the refund as income only to the extent "
        "that the household deducted the refunded tax in the year it paid that tax and "
        "owed less federal tax as a result. The prompts do not say whether the "
        "household did.",
        "PolicyBench also stops scoring one California household head's Medicaid "
        "eligibility, which it flagged when it re-reviewed the household's excluded "
        "SNAP output.",
        "On disability, the prompt says only that the head is disabled.",
        "The head's income, {medicaidIncomePercent}% of the poverty guideline, exceeds "
        "the {expansionLimitPercent}% limit for the adult expansion group, so the head "
        "can qualify for Medi-Cal, California's Medicaid program, only through a "
        "disability pathway.",
        "To qualify through Medi-Cal's Working Disabled Program, the head must meet "
        "SSI's definition of disability; the prompt does not say whether the head "
        "does, and policyengine-us {engineVersion} tests the general disability flag "
        "instead.",
        "PolicyBench already excludes the household's SNAP for the same unstated fact.",
        "PolicyBench now scores every model on {scoredOutputs} of its "
        "{totalOutputs} requested outputs and excludes {excluded}.",
        "It re-reviewed the {rechecked} excluded outputs whose values moved and keeps "
        "all of them excluded.",
    )

    # The incumbents' drift: every score rises, no one matched the federal
    # outputs now excluded, and every one matched Arizona's old reference.
    incumbents = sorted(previous)
    after = {m: by_model[m]["exact"] for m in incumbents}
    assert all(after[m] > previous[m] for m in incumbents)
    # The rise is the two causes' joint effect: the Medicaid exclusion by
    # itself lowers the rate of every incumbent that had matched that output,
    # so the note says "Together".
    medicaid_answers = payload["scenarioPredictions"][MEDICAID_EXCLUSION[0]][
        MEDICAID_EXCLUSION[1]
    ]
    medicaid_matched = [
        m
        for m in incumbents
        if medicaid_answers[m].get("prediction") == medicaid["frozen_value"]
    ]
    assert len(medicaid_matched) == facts["medicaidMatched"]
    medicaid_scored = _exact_under(False, score_audit_exclusions=True)
    assert all(after[m] < medicaid_scored[m] for m in medicaid_matched)
    for exclusion in new:
        key = (exclusion["scenario_id"], exclusion["variable"])
        previous = next(
            c["previous"]
            for c in _engine_upgrade()["changed"]
            if (c["scenario_id"], c["variable"]) == key
        )
        entries = payload["scenarioPredictions"][key[0]][key[1]]
        assert not any(
            _matches(entries[m].get("prediction"), previous) for m in incumbents
        )
    arizona = payload["scenarioPredictions"]["scenario_013"]["snap"]
    assert all(
        _matches(arizona[m].get("prediction"), changes["AZ"]["previous"])
        for m in incumbents
    )
    assert not any(
        _matches(arizona[m].get("prediction"), changes["AZ"]["regenerated"])
        for m in by_model
    )
    # The drift's two causes, as the drift baseline test rebuilds them.
    test_previous_release_scores_rebuild_from_this_snapshot()
    pin(
        "Together, the new references and the Medicaid exclusion lift every one "
        "of the {incumbents} earlier models, by {driftMin} to {driftMax} points.",
        "None of the {incumbents} matched any of the {newExclusions:words} federal "
        "outputs PolicyBench now excludes. All {incumbents} had matched the Arizona "
        "household's old ${azBefore} SNAP reference, and none matches the new one.",
        "On the Medicaid output, {medicaidMatched} of the {incumbents} had matched "
        "the reference and {medicaidMissed} had not.",
        "Among the {incumbents}, {riserCount:words} models move up in the order: "
        "{riserOne} moves above {riserOnePassed}, {riserTwo} above "
        "{riserTwoPassed}, {riserThree} above {riserThreePassed}, {riserFour} "
        "above {riserFourPassed}, and {riserFive} above {riserFivePassed}.",
        "Every other pair keeps its order.",
    )

    # The Arizona household in the BBCE note's terms: it qualifies only through
    # BBCE (the upgrade's investigation), and every model answers $0.
    clusters = _load_json(UPGRADE_CLUSTERS)
    cluster = next(
        c
        for c in (clusters["clusters"] if "clusters" in clusters else clusters.values())
        if isinstance(c, dict) and c.get("id") == "az_snap_bbce_200"
    )
    summary = cluster["investigation"]["summary"]
    assert "fails the net-income test" in summary and "it is ECE from March" in summary
    assert all(arizona[m].get("prediction") == 0 for m in by_model)
    # The October 5 BBCE note counts the Arizona household as a fifth held
    # back by income, beside the four in the states this note names, and its
    # data files give every model's answers, the three added models' among
    # them, for those five and for the households held back by savings.
    bbce = _note(BBCE_NOTE)
    assert bbce["date"] == "2026-10-05"
    assert f"/notes/{RELEASE_NOTE}" in {entry["href"] for entry in bbce["data"]}
    bbce_income = _load_json(BBCE_ROWS_META_PATH)["households"]
    bbce_savings = _load_json(BBCE_ASSET_ROWS_META_PATH)["households"]
    assert UPGRADE_CHANGES["AZ"][0] in bbce_income
    assert (
        len(bbce_income)
        == bbce["facts"]["householdCount"]
        == (facts["bbceIncomeHeldCount"] + 1)
    )
    assert (
        len(bbce_savings)
        == bbce["facts"]["assetOnlyCount"]
        == (facts["bbceAssetHeldCount"])
    )
    assert sorted(
        STATE_NAMES[_dashboard_20260929()["scenarios"][s]["state"]]
        for s in bbce_income
        if s != UPGRADE_CHANGES["AZ"][0]
    ) == sorted(facts["bbceIncomeHeldStates"].replace(" and ", ", ").split(", "))
    for path, households in (
        (BBCE_ROWS_PATH, bbce_income),
        (BBCE_ASSET_ROWS_PATH, bbce_savings),
    ):
        answered = {(row["model"], row["scenario_id"]) for row in _read_csv(path)}
        assert {(m, s) for m in by_model for s in households} <= answered
    pin(
        "The Arizona household has too much income to qualify for SNAP under the "
        "program's ordinary tests, so it qualifies only through broad-based "
        "categorical eligibility, and all {nModels} models answer $0 for it.",
        "PolicyBench's October 5 note on such households counts the Arizona household "
        "among five with too much income for the ordinary tests, the other "
        "{bbceIncomeHeldCount:words} in {bbceIncomeHeldStates}.",
        "That note's data list every model's answers for those five households and for "
        "the {bbceAssetHeldCount:words} that pass SNAP's income tests but hold savings "
        "above its asset limit. The data include the answers of the three models "
        "PolicyBench adds in this release.",
    )

    # The models the prose names, and no sentence left unpinned.
    assert _named_models(text, display) >= {
        "claude-sonnet-5.5",
        "grok-4.7",
        "deepseek-v4.1-flash",
        "gpt-6-luna",
        "gpt-6-sol",
        "claude-opus-5.5",
        "gpt-5.6-sol",
        "claude-fable-5.1",
    }
    unpinned = text
    for sentence in pinned:
        unpinned = unpinned.replace(sentence, "", 1)
    assert not unpinned.strip(), unpinned

    links = {entry["label"]: entry["href"] for entry in note["data"]}
    assert links["Dashboard data release"].endswith("/tag/" + note["release"])
    assert links["Claude Sonnet 5.5 model page"] == "/model/claude-sonnet-5.5"
    assert links["Grok 4.7 model page"] == "/model/grok-4.7"
    assert links["DeepSeek V4.1 Flash model page"] == "/model/deepseek-v4.1-flash"


def test_previous_release_scores_rebuild_from_this_snapshot() -> None:
    """The drift baseline is the previous release's own board. Every model's
    exact score, rebuilt from release 20260929's predictions (its commit's
    snapshot) with the upgrade and the audit exclusion reverted, equals the
    score release dashboard-data-20260922c published (the committed fixture of
    its asset's scores); the current scores rebuild to release 20260929's
    payload. So the note's drift comes from the reference revision and the
    audit exclusion alone."""
    after = _exact_under(False)
    for row in _board_rows():
        assert after[row["model"]] == pytest.approx(row["exact"], abs=1e-9)
    before = _exact_under(True)
    previous = _previous_release_scores()
    assert set(previous) == set(before) - set(ADDED_MODELS)
    for model, exact in previous.items():
        assert before[model] == pytest.approx(exact, abs=1e-9), model


BBCE_UPDATE_RELEASE = "dashboard-data-20260929"


def test_bbce_rows_20260929_regenerate() -> None:
    """The BBCE rows on release dashboard-data-20260929, which the September
    29 release note's facts count, regenerate from that release's payload as
    its commit holds it, with the mention patterns their metas record, and
    the metas pin that release."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from bbce_households_20260929 import (
        ASSET_HOUSEHOLDS,
        INCOME_HOUSEHOLDS,
        build,
        meta_path,
    )

    assert _release_20260929_tag() == BBCE_UPDATE_RELEASE
    payload = _dashboard_20260929()
    board = sorted(row["model"] for row in _board_rows())
    manifest = _load_json(_at_20260929(SNAPSHOT_DIR / "manifest.json"))
    built = build(payload)
    assert [households for _, households, _ in built.values()] == [
        INCOME_HOUSEHOLDS,
        ASSET_HOUSEHOLDS,
    ]
    for output, (rows, households, patterns) in built.items():
        assert _read_csv(output) == [
            {key: str(value) for key, value in row.items()} for row in rows
        ]
        meta = _load_json(meta_path(output))
        assert meta["release"] == BBCE_UPDATE_RELEASE
        assert meta["households"] == households
        assert meta["mention_patterns"] == patterns
        assert meta["rows"] == len(rows) == len(board) * len(households)
        assert meta["run_payload_sha256"] == _sha256_file(
            run_payload_path(_at_20260929(RUN_DIR))
        )
        assert (
            meta["release_payload_sha256"]
            == manifest["published_dashboard_artifact"]["sha256"]
        )


# ----- Release dashboard-data-20261006 --------------------------------------

RELEASE_20261006 = "dashboard-data-20261006"
EXCLUSIONS_NOTE = "2026-10-06-policybench-stops-scoring-eight-tax-outputs"
# The rulings of 2026-10-05 the release applies, and the audits behind them.
RELEASE_20261006_SPEC = ROOT / "docs/release_20261006/spec.json"
SALT_AUDIT = ROOT / "reference_audit/2026-10-05"
PART_B_AUDIT = ROOT / "reference_audit/2026-10-05-medicare-part-b"
PAYROLL_AUDIT = ROOT / "reference_audit/2026-10-05-payroll"
MEDICAID_031_AUDIT = ROOT / "reference_audit/2026-10-05-medicaid-031-annotations"
FEDERAL_INCOME_TAX = "federal_income_tax_before_refundable_credits"
STATE_INCOME_TAX = "state_income_tax_before_refundable_credits"
# The unlisted inputs the eight records name, by the words they open with.
SALT_INPUT = "state income tax withheld or paid during 2026"
PART_B_INPUT = "Medicare enrollment and a Medicare Part B premium paid during 2026"
PAYROLL_INPUT = (
    "whether the employer deducts the employee share of a state paid-leave or "
    "disability premium that the law lets it deduct but does not require"
)
# The words NotesContent.tsx renders for a `{key:words}` placeholder.
NUMBER_WORDS = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
)


def _no_tools_exact(payload: dict) -> dict[str, float]:
    return {
        row["model"]: row["exact"]
        for row in payload["modelStats"]
        if row["condition"] == "no_tools"
    }


def _new_exclusions() -> list[dict]:
    """The records release 20261006 adds to release 20260930's, in the
    record's order. Every earlier record is kept."""
    then = _load_json(_in(_release_root(RELEASE_20260930), EXCLUSIONS_PATH))
    now = _load_json(_in(_release_root(RELEASE_20261006), EXCLUSIONS_PATH))
    earlier = {(e["scenario_id"], e["variable"]) for e in then["exclusions"]}
    assert earlier <= {(e["scenario_id"], e["variable"]) for e in now["exclusions"]}
    return [
        e for e in now["exclusions"] if (e["scenario_id"], e["variable"]) not in earlier
    ]


def _readme(path: Path) -> str:
    return re.sub(r"\s+", " ", (path / "README.md").read_text())


def _list_with_and(items: list[str]) -> str:
    """Items joined with a serial comma, as the October 6 note writes lists."""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + ", and " + items[-1]


def _release_20261006_facts() -> dict:
    """The October 6 release note's facts, recomputed from release 20261006's
    snapshot and records, and from release 20260930's at its commit."""
    from policybench.paper_results import MODEL_DISPLAY_NAMES

    now_root = _release_root(RELEASE_20261006)
    then_root = _release_root(RELEASE_20260930)
    now, then = _payload_at(now_root), _payload_at(then_root)
    new = _new_exclusions()
    by_key = {(e["scenario_id"], e["variable"]): e for e in new}
    states = {
        e["scenario_id"]: now["scenarios"][e["scenario_id"]]["state"] for e in new
    }
    federal = [e for e in new if e["variable"] == FEDERAL_INCOME_TAX]
    state_tax = [e for e in new if e["variable"] == STATE_INCOME_TAX]
    payroll = [e for e in new if e["variable"] == "payroll_tax"]
    assert len(federal) + len(state_tax) + len(payroll) == len(new)

    def cents(value: float) -> int | str:
        return _whole_or_cents(round(value, 2))

    def matches(record: dict, value: float) -> list[str]:
        cell = now["scenarioPredictions"][record["scenario_id"]][record["variable"]]
        return sorted(
            m for m, e in cell.items() if _matches(e.get("prediction"), value)
        )

    board = [r for r in now["modelStats"] if r["condition"] == "no_tools"]
    previous_board = [r for r in then["modelStats"] if r["condition"] == "no_tools"]
    after, before = _no_tools_exact(now), _no_tools_exact(then)
    risers = _models_moving_up(before, after)
    exclusions = _load_json(_in(now_root, EXCLUSIONS_PATH))["exclusions"]
    classification = _load_json(PAYROLL_AUDIT / "program_classification.json")
    payroll_ids = {e["scenario_id"] for e in payroll}
    optional = [
        p
        for p in classification["programs"]
        if p["classification"] == "optional_employer_pass_through"
        and set(p["benchmark_outputs"]) & payroll_ids
    ]
    excluded_keys = {(e["scenario_id"], e["variable"]) for e in exclusions}
    mandatory = sorted(
        {
            scenario_id
            for p in classification["programs"]
            if p["classification"] == "mandatory_employee_withholding"
            for scenario_id in p["benchmark_outputs"]
            if (scenario_id, "payroll_tax") not in excluded_keys
        }
    )
    window = _load_json(_in(now_root, SNAPSHOT_DIR / "manifest.json"))[
        "model_response_date"
    ]
    previous_window = _load_json(_in(then_root, SNAPSHOT_DIR / "manifest.json"))[
        "model_response_date"
    ]
    start, end = window.split(" to ")
    previous_start, previous_end = previous_window.split(" to ")
    assert previous_start == start
    (engine,) = {e["engine_version"].removeprefix("policyengine-us ") for e in new}
    part_b = re.search(
        r"the 2026 standard premium of \$202\.90 a month, \$([\d,]+\.\d\d)",
        by_key[("scenario_114", STATE_INCOME_TAX)]["alternative_reading"],
    )
    assert part_b is not None
    engine_values = _load_json(MEDICAID_031_AUDIT / "verification/engine_values.json")
    parameters = engine_values["parameters"]
    derived = {
        "newExclusions": len(new),
        "newHouseholds": len(states),
        "scoredOutputs": board[0]["n"],
        "totalOutputs": sum(1 for _ in open(_in(now_root, REFERENCES_PATH))) - 1,
        "previousScoredOutputs": previous_board[0]["n"],
        "excluded": len(exclusions),
        "federalOutputs": len(federal),
        "engineVersion": engine,
        "va114Age": _person(
            _scenario_inputs(_in(now_root, RUN_DIR))["scenario_114"], "head"
        )["age"],
        "partBPremium": part_b.group(1),
        "payrollOutputs": len(payroll),
        "optionalPrograms": _list_with_and([p["program"] for p in optional]),
        "mandatoryScored": len(mandatory),
        "mandatoryStates": _list_with_and(
            sorted({STATE_NAMES[now["scenarios"][s]["state"]] for s in mandatory})
        ),
        "incomeTaxOutputs": len(federal) + len(state_tax),
        "payrollHits": sum(len(matches(e, e["frozen_value"])) for e in payroll),
        "payrollAltHits": sum(len(matches(e, e["alternative_value"])) for e in payroll),
        "riseMin": round(min(after[m] - before[m] for m in after), 2),
        "riseMax": round(max(after[m] - before[m] for m in after), 2),
        "solExact": _display_one_decimal(after["gpt-6-sol"]),
        "opusExact": _display_one_decimal(after["claude-opus-5.5"]),
        "sol56Exact": _display_one_decimal(after["gpt-5.6-sol"]),
        "sonnetExact": _display_one_decimal(after["claude-sonnet-5.5"]),
        "lunaExact": _display_one_decimal(after["gpt-6-luna"]),
        "responseStart": _month_day(start),
        "responseEnd": _month_day(end),
        "previousResponseEnd": _month_day(previous_end),
        "medicaidDisregard": int(
            parameters["senior_or_disabled.income.disregard.individual[CA] (monthly)"]
        ),
        "ssiExclusion": int(parameters["ssa.ssi.income.exclusions.general (monthly)"]),
    }
    for record in federal:
        number = record["scenario_id"].removeprefix("scenario_")
        derived[f"fed{number}Alt"] = cents(record["alternative_value"])
        derived[f"fed{number}Ref"] = cents(record["frozen_value"])
    (virginia,) = state_tax
    number = virginia["scenario_id"].removeprefix("scenario_")
    derived[f"va{number}Alt"] = cents(virginia["alternative_value"])
    derived[f"va{number}Ref"] = cents(virginia["frozen_value"])
    for record in payroll:
        state = states[record["scenario_id"]].lower()
        derived[f"{state}Alt"] = cents(record["alternative_value"])
        derived[f"{state}Ref"] = cents(record["frozen_value"])
        derived[f"{state}Hits"] = len(matches(record, record["frozen_value"]))
    # The first riser is Claude Sonnet 5.5, which the note names; the others
    # are named from the facts.
    (first, first_passed), *others = risers
    assert (first, first_passed) == ("claude-sonnet-5.5", ["gpt-6-luna"])
    # Dated historical notes keep the display names used when written
    # (docs/benchmark_card.md, "Model display names").
    historical_names = {
        **MODEL_DISPLAY_NAMES,
        "gemini-3.1-flash-lite-preview": "Gemini 3.1 Flash Lite Preview",
    }
    for ordinal, (riser, passed) in zip(("Two", "Three", "Four"), others, strict=True):
        derived[f"riser{ordinal}"] = historical_names[riser]
        derived[f"riser{ordinal}Passed"] = _and([historical_names[m] for m in passed])
    return derived


def test_release_20261006_note() -> None:
    """The October 6 release note: its facts recompute from release 20261006's
    snapshot and records and from release 20260930's at its commit, every
    sentence is pinned beside the evidence for it, and every link resolves."""
    from policybench.paper_results import MODEL_DISPLAY_NAMES

    note = _note(EXCLUSIONS_NOTE)
    facts = note["facts"]
    assert note["release"] == RELEASE_20261006
    assert facts == _release_20261006_facts()
    text = " ".join(note["paragraphs"])
    pinned: list[str] = []

    def pin(*sentences: str) -> None:
        for sentence in sentences:
            assert text.count(sentence) == 1, sentence
            pinned.append(sentence)

    now_root = _release_root(RELEASE_20261006)
    then_root = _release_root(RELEASE_20260930)
    now, then = _payload_at(now_root), _payload_at(then_root)
    spec = _load_json(RELEASE_20261006_SPEC)
    new = _new_exclusions()
    by_key = {(e["scenario_id"], e["variable"]): e for e in new}
    states = {s: now["scenarios"][s]["state"] for s, _ in by_key}
    names = {s: STATE_NAMES[state] for s, state in states.items()}
    scenarios = _scenario_inputs(_in(now_root, RUN_DIR))

    # The release: the rulings' eight records, decided that day on the
    # references' engine, on the same references, predictions and board.
    assert spec["release_tag"] == note["release"]
    assert spec["base_tag"] == RELEASE_20260930
    assert spec["base_commit"] == RELEASE_20260930_COMMIT
    assert note["release"] == "dashboard-data-" + note["date"].replace("-", "")
    assert sorted(by_key) == sorted(
        tuple(output)
        for proposal in spec["proposals"]
        for output in proposal["outputs"]
    )
    reference_meta = _load_json(_in(now_root, REFERENCE_META_PATH))
    engine = reference_meta["policyengine_bundles"]["us"]["model_version"]
    for record in new:
        assert record["decided_on"] == spec["decided_on"]
        assert record["reason_code"] == "reference_depends_on_unlisted_input"
        assert record["engine_version"] == f"policyengine-us {engine}"
    for name in (REFERENCES_PATH, PREDICTIONS_PATH):
        assert _sha256_file(_in(now_root, name)) == _sha256_file(_in(then_root, name))
    assert set(_no_tools_exact(now)) == set(_no_tools_exact(then))
    for root in (now_root, then_root):
        manifest = _load_json(_in(root, SNAPSHOT_DIR / "manifest.json"))
        assert manifest["snapshot_date"] == note["boardSnapshot"]
    references = {
        (row["scenario_id"], row["variable"]): float(row["value"])
        for row in _read_csv(_in(now_root, REFERENCES_PATH))
    }
    for key, record in by_key.items():
        assert record["frozen_value"] == references[key]
        for entry in now["scenarioPredictions"][key[0]][key[1]].values():
            assert entry["groundTruth"] == record["frozen_value"]
            assert entry["scored"] is False
        for entry in then["scenarioPredictions"][key[0]][key[1]].values():
            assert entry["scored"] is True
    # The exclusion rule the records apply.
    rule = _load_json(_in(now_root, EXCLUSIONS_PATH))["rule"]
    assert rule.startswith(
        "An output is excluded from scoring for every model when its reference "
        "depends on an input or definition that the certified household data "
        "never carried and the prompt therefore never stated"
    )

    # Which outputs, in which households.
    federal = [k for k in by_key if k[1] == FEDERAL_INCOME_TAX]
    state_tax = [k for k in by_key if k[1] == STATE_INCOME_TAX]
    payroll = [k for k in by_key if k[1] == "payroll_tax"]
    federal_ids = [s for s, _ in sorted(federal)]
    payroll_ids = [s for s, _ in sorted(payroll)]
    assert [states[s] for s in federal_ids] == ["CA", "MA", "VA"]
    assert state_tax == [("scenario_114", STATE_INCOME_TAX)]
    assert states["scenario_114"] == "VA"
    shared = [s for s in payroll_ids if s in federal_ids]
    payroll_others = [names[s] for s in payroll_ids if s not in federal_ids]
    assert [names[s] for s in shared] == ["Massachusetts"]
    title_word = NUMBER_WORDS[facts["newExclusions"]]
    assert note["title"] == (
        f"PolicyBench stops scoring {title_word} tax outputs whose references turn "
        "on facts the prompts never state"
    )
    assert note["slug"] == (
        f"{note['date']}-policybench-stops-scoring-{title_word}-tax-outputs"
    )
    pin(
        "PolicyBench stops scoring {newExclusions:words} tax outputs, in "
        "{newHouseholds:words} households, whose references turn on facts the "
        "prompts never state.",
        "The {newExclusions:words} cover federal income tax for households in "
        f"{_list_with_and([names[s] for s in federal_ids])}; the "
        f"{names['scenario_114']} household's state income tax; and payroll tax "
        f"for the {names[shared[0]]} household and households in "
        f"{_list_with_and(payroll_others)}.",
        "PolicyBench now scores every model on {scoredOutputs} of its {totalOutputs} "
        "requested outputs, down from {previousScoredOutputs}, and excludes "
        "{excluded}.",
    )
    assert facts["scoredOutputs"] + facts["excluded"] == facts["totalOutputs"]
    assert facts["previousScoredOutputs"] - facts["scoredOutputs"] == len(new)

    # The state income tax in SALT: the records, and the audit's statement
    # of the engine's mechanism and of the law.
    salt = _readme(SALT_AUDIT)
    assert (
        "These files hold for policyengine-us 2.15.17, the version that built the "
        "published references" in salt
    )
    assert (
        "Under 26 U.S.C. 164(a)(3) and (b)(5), a household deducts the state "
        "income tax it paid during the year"
    ) in salt
    for key in federal:
        record = by_key[key]
        state = names[key[0]]
        reading = record["alternative_reading"]
        assert record["unlisted_input"].startswith(SALT_INPUT)
        assert "a formula estimate on federal AGI" in record["unlisted_input"]
        assert reading.startswith(
            "The prompt lists no state income tax withheld or paid during 2026. "
        )
        assert (
            "The reference fills the state income tax part of the federal state "
            "and local tax deduction (26 U.S.C. 164(a)(3), (b)(5)) with "
            f"policyengine-us's formula estimate of {state} income tax withheld"
        ) in reading
        assert (
            f"Read as the household paying its 2026 {state} income tax during the "
            "year, the deduction takes that liability and the output is the "
            "alternative value."
        ) in reading
        assert "the household itemizes under both" in record["note"]
        for prompt in now["scenarios"][key[0]]["prompt"].values():
            assert not re.search(
                r"withh|income tax", _household_block(prompt), re.IGNORECASE
            )
    pin(
        "The {federalOutputs:words} federal outputs depend on the state income tax "
        "each household paid during 2026, which a household counts toward the federal "
        "deduction for state and local taxes and no prompt lists.",
        "policyengine-us {engineVersion}, the version behind the references, fills "
        "that amount with its own estimate of state income tax withholding, a formula "
        "on federal adjusted gross income.",
        "If each household paid its 2026 state income tax as the engine computes it, "
        "the outputs come to ${fed022Alt} in California, ${fed081Alt} in "
        "Massachusetts, and ${fed114Alt} in Virginia, against references of "
        "${fed022Ref}, ${fed081Ref}, and ${fed114Ref}.",
    )
    assert [names[s] for s in federal_ids] == [
        "California",
        "Massachusetts",
        "Virginia",
    ]

    # The Medicare Part B premium in the Virginia household.
    virginia = by_key[("scenario_114", STATE_INCOME_TAX)]
    virginia_federal = by_key[("scenario_114", FEDERAL_INCOME_TAX)]
    head = _person(scenarios["scenario_114"], "head")
    assert head["age"] == facts["va114Age"] >= 65
    assert virginia["unlisted_input"].startswith(PART_B_INPUT)
    assert (
        "policyengine-us treats every Medicare-eligible person as enrolled"
        in virginia["unlisted_input"]
    )
    reading = virginia["alternative_reading"]
    assert reading.startswith(
        "The prompt lists no Medicare enrollment and no Medicare Part B premium"
    )
    assert (
        f"policyengine-us treats the head (age {head['age']}, so Medicare-eligible) "
        "as enrolled because takes_up_medicare_if_eligible defaults to true"
    ) in reading
    assert "The household itemizes" in reading
    assert (
        "Virginia's itemized deductions, which start from the federal itemized "
        "deductions (va_itemized_deductions), carry it too."
    ) in reading
    assert (
        f"Read with no Part B premium paid, the deduction falls by "
        f"${facts['partBPremium']} and the output is the alternative value."
    ) in reading
    # The premium is $202.90 a month for 2026, as the engine models it for
    # scenario_031's head too.
    assert facts["partBPremium"] == f"{12 * 202.90:,.2f}"
    medicaid_values = _load_json(MEDICAID_031_AUDIT / "verification/engine_values.json")
    assert (
        f"{medicaid_values['readings']['modeled']['medicare_part_b_premium']:,.2f}"
        == facts["partBPremium"]
    )
    # Without the premium, both tax outputs are higher, and the federal
    # record names the premium beside the state income tax in SALT.
    assert virginia["alternative_value"] > virginia["frozen_value"]
    assert virginia_federal["unlisted_input"].startswith(SALT_INPUT)
    assert "; also " + PART_B_INPUT in virginia_federal["unlisted_input"]
    without_premium = re.search(
        r"Without it the output is \$([\d,]+\.\d\d) under the withholding estimate",
        virginia_federal["note"],
    )
    assert without_premium is not None
    assert (
        float(without_premium.group(1).replace(",", ""))
        > (virginia_federal["frozen_value"])
    )
    for prompt in now["scenarios"]["scenario_114"]["prompt"].values():
        assert not re.search(
            r"medicare|part b|premium", _household_block(prompt), re.IGNORECASE
        )
    pin(
        "The prompt for the Virginia household gives the head's age as {va114Age} and "
        "lists no Medicare enrollment or premium.",
        "policyengine-us treats everyone eligible for Medicare as enrolled and "
        "counts the standard Part B premium, ${partBPremium} for 2026, as a "
        "medical expense.",
        "The household itemizes, and Virginia starts its itemized deductions from the "
        "federal ones, so the household owes less Virginia income tax with the "
        "premium: without the premium, that output comes to ${va114Alt} rather than "
        "the reference's ${va114Ref}.",
        "The household also owes less federal income tax with the premium, and that "
        "output's exclusion record names both unstated facts.",
    )

    # The payroll outputs: the programs, classified from primary law, and the
    # records' readings.
    classification = _load_json(PAYROLL_AUDIT / "program_classification.json")
    assert classification["test"].startswith(
        "Who owes the contribution under the statute. "
        "mandatory_employee_withholding: the statute puts the contribution on the "
        "worker and requires the employer to withhold it."
    )
    payroll_readme = _readme(PAYROLL_AUDIT)
    assert (
        "find that the premium is the employer's and that the law requires no "
        "amount of the employee: the employee pays only what the employer chooses "
        "to deduct, from $0 up to a cap. The frozen references count the cap."
    ) in payroll_readme
    optional = [
        p
        for p in classification["programs"]
        if p["classification"] == "optional_employer_pass_through"
        and set(p["benchmark_outputs"]) & set(payroll_ids)
    ]
    assert sorted(s for p in optional for s in p["benchmark_outputs"]) == payroll_ids
    assert [p["key"] for p in optional] == [states[s] for s in payroll_ids]
    payroll_line = (
        "- payroll_tax: annual household employee-side payroll tax: employee "
        "Social Security tax, employee Medicare tax, Additional Medicare Tax, and "
        "mandatory employee state payroll taxes."
    )
    for key in payroll:
        record = by_key[key]
        assert record["unlisted_input"] == PAYROLL_INPUT + (
            ", which decides whether that share is a mandatory employee state "
            "payroll tax"
        )
        # Massachusetts's record names the published rates: a literal reading
        # of Acts 2026 c. 101 would let the employer deduct more in 2026
        # (reference_audit/2026-10-05-payroll/README.md).
        largest = (
            "counts the largest share Massachusetts's published 2026 rates let "
            "the employer deduct"
            if key[0] == "scenario_081"
            else "counts the largest share the employer may deduct"
        )
        assert largest in record["alternative_reading"]
        assert (
            "Read as the amount the law requires of the employee whatever the "
            "employer does, which is $0, the output is employee federal payroll "
            "tax alone: the alternative value"
        ) in record["alternative_reading"]
        for prompt in now["scenarios"][key[0]]["prompt"].values():
            assert payroll_line in prompt
    # The payroll outputs PolicyBench still scores with a state contribution
    # the law requires of the worker; New Jersey's is excluded for an engine
    # defect.
    excluded_keys = {
        (e["scenario_id"], e["variable"])
        for e in _load_json(_in(now_root, EXCLUSIONS_PATH))["exclusions"]
    }
    mandatory = [
        p
        for p in classification["programs"]
        if p["classification"] == "mandatory_employee_withholding"
    ]
    unscored = [
        s
        for p in mandatory
        for s in p["benchmark_outputs"]
        if (s, "payroll_tax") in excluded_keys
    ]
    assert unscored == ["scenario_008"]
    assert now["scenarios"]["scenario_008"]["state"] == "NJ"
    pin(
        "The {payrollOutputs:words} payroll outputs include an employee share of a "
        "state paid-leave or disability premium: {optionalPrograms}.",
        "Each of these states puts the premium on the employer, which may deduct up to "
        "a set share of it from wages but need not, so the state requires no amount of "
        "the employee.",
        "The prompts ask for mandatory employee state payroll taxes. The references "
        "include the largest share each state lets the employer deduct at that state's "
        "published 2026 rates, though the prompts do not say whether the employer "
        "does.",
        "Without that share, the outputs come to ${mnAlt} in Minnesota, ${coAlt} in "
        "Colorado, ${maAlt} in Massachusetts, and ${nyAlt} in New York, against "
        "references of ${mnRef}, ${coRef}, ${maRef}, and ${nyRef}.",
        "PolicyBench still scores the payroll outputs of {mandatoryScored:words} "
        "households in {mandatoryStates}, where each state puts the contribution on "
        "the worker and requires the employer to withhold it.",
    )
    assert [names[s] for s in payroll_ids] == [
        "Minnesota",
        "Colorado",
        "Massachusetts",
        "New York",
    ]

    # The answers on the eight outputs. A model's answer matches within $1,
    # the payload's own exact score.
    for key, record in by_key.items():
        cell = now["scenarioPredictions"][key[0]][key[1]]
        assert len(cell) == len(_no_tools_exact(now))
        frozen = {
            m
            for m, e in cell.items()
            if _matches(e.get("prediction"), record["frozen_value"])
        }
        alternative = {
            m
            for m, e in cell.items()
            if _matches(e.get("prediction"), record["alternative_value"])
        }
        assert frozen == {m for m, e in cell.items() if e["exact"] == 100}
        assert not frozen & alternative
        if key[1] != "payroll_tax":
            assert not frozen, key
    pin(
        "No model comes within $1 of the reference on any of the "
        "{incomeTaxOutputs:words} income tax outputs.",
        "On the {payrollOutputs:words} payroll outputs, {payrollHits} answers match "
        "the reference within $1: {mnHits:words} for Minnesota, {coHits} for "
        "Colorado, {maHits:words} for Massachusetts, and {nyHits:words} for New "
        "York.",
        "Another {payrollAltHits} match the amount without the state share.",
    )
    assert facts["payrollHits"] == sum(
        facts[f"{states[s].lower()}Hits"] for s in payroll_ids
    )

    # The board: every model rises; the order at the top, and every pair whose
    # order changes.
    after, before = _no_tools_exact(now), _no_tools_exact(then)
    board = [r for r in now["modelStats"] if r["condition"] == "no_tools"]
    previous_board = [r for r in then["modelStats"] if r["condition"] == "no_tools"]
    assert all(after[m] > before[m] for m in after)

    def rank_now(model: str) -> int:
        return _rank(after[model], board)

    def rank_then(model: str) -> int:
        return _rank(before[model], previous_board)

    for model, place in (("gpt-6-sol", 1), ("claude-opus-5.5", 2), ("gpt-5.6-sol", 3)):
        assert rank_now(model) == rank_then(model) == place
    assert (rank_then("gpt-6-luna"), rank_then("claude-sonnet-5.5")) == (4, 5)
    assert (rank_now("claude-sonnet-5.5"), rank_now("gpt-6-luna")) == (4, 5)
    assert ORDINALS[rank_now("claude-sonnet-5.5")] == "fourth"
    risers = _models_moving_up(before, after)
    assert len(risers) == 4
    for riser, passed in risers:
        # Each riser passes one model, the one just above it before.
        assert len(passed) == 1
        assert rank_now(riser) == rank_then(passed[0])
        assert rank_now(passed[0]) == rank_then(riser)
    pin(
        # The headline the board ranks by, as the September 29 note states it.
        "Every model's share of answers right rises by {riseMin} to {riseMax} points.",
    )
    _assert_score_definition()
    pin(
        SCORE_DEFINITION,
        SCORE_WEIGHTING,
        "GPT-6 Sol still leads at {solExact}%, ahead of Claude Opus 5.5 "
        "({opusExact}%) and GPT-5.6 Sol ({sol56Exact}%).",
        "Claude Sonnet 5.5 ({sonnetExact}%) passes GPT-6 Luna ({lunaExact}%) for "
        "fourth.",
        "Further down, {riserTwo} moves above {riserTwoPassed}, {riserThree} above "
        "{riserThreePassed}, and {riserFour} above {riserFourPassed}.",
        "Every other pair keeps its order.",
    )

    # The next prompt contract: its reviewed immutable source, the three
    # facts the records name as unlisted, and the gates for a later run.
    # This evidence was retrieved from PR 173's head and verified against
    # the complete document's SHA256 before it was recorded in the note.
    links = {entry["label"]: entry["href"] for entry in note["data"]}
    assert links["Draft prompt contract (policybench#173)"] == (
        "https://github.com/PolicyEngine/policybench/pull/173"
    )
    evidence = note["v2ContractEvidence"]
    assert evidence["pullRequest"] == 173
    assert evidence["commit"] == "41061fcaa1727a284e279fb763728dc3b36b8cbf"
    assert evidence["path"] == "docs/prompt_contract_v2.md"
    assert evidence["sha256"] == (
        "c532a028b562a7358480ffd872501a70f6d04842df640747983cc667565a8dc6"
    )
    assert evidence["version"] == "2.1.0"
    assert links["Draft v2 contract conventions (reviewed source)"] == (
        "https://github.com/PolicyEngine/policybench/blob/"
        f"{evidence['commit']}/{evidence['path']}"
        "#october-5-calculation-conventions"
    )
    assert evidence["excerpts"] == {
        "activation": (
            "`policybench.prompt_contract_v2` adds an **opt-in, unactivated "
            "household-fact\ncontract**"
        ),
        "salt": (
            "For each supplied tax unit, state the annual input\n"
            "`state_withheld_income_tax`, or follow the declared model's per-state "
            "AGI-based\nwithholding estimate and treat that estimate as paid "
            "during the year."
        ),
        "medicareEnrollment": (
            "Every person's text states `takes_up_medicare_if_eligible`: enrollment "
            "includes\nPart B and is assumed if eligible unless a supplied "
            "boolean overrides it."
        ),
        "medicarePremium": (
            "The annual enrollee payment `medicare_part_b_premium` is\n"
            "employee after-tax spending. When absent, it follows the declared "
            "model's\nstandard premium plus IRMAA, net of Medicare Savings "
            "Program support, and is\npaid only while enrolled."
        ),
        "employerChoice": (
            "For each person in MN Paid Leave, CO FAMLI, MA PFML, NY PFL/DBL, "
            "DE Paid Leave,\nME PFML, VT child-care contribution, or WA PFML, "
            "the prompt states whether\nthe employer withholds the employee share."
        ),
        "payrollScope": (
            "The v2 payroll definition covers all listed people's employee-side "
            "payroll\ntax, including dependent wages, mandatory state contributions, "
            "and optional\nemployee shares that the employer chooses to withhold "
            "under the stated\nconvention."
        ),
        "validation": (
            "Before activation, adapt the reference builder to the stated "
            "conventions and\nrun the complete sweep"
        ),
    }
    assert {by_key[k]["unlisted_input"].split(",")[0] for k in federal} == {SALT_INPUT}
    assert (
        "state in the payroll output's definition how these shares count, so a "
        "fresh run can score such households again"
    ) in payroll_readme
    pin(
        "PolicyBench has drafted its next prompt contract but not activated it "
        "(PolicyEngine/policybench#173).",
        "The draft states the state income tax each tax unit paid or a named "
        "convention for estimating withholding; each person's Medicare Part B "
        "enrollment and annual net premium; and whether each person's employer "
        "withholds the employee share of state paid-leave or disability premiums.",
        "The draft's payroll output definition covers optional employee shares only "
        "when the employer withholds them.",
        "PolicyBench can score these outputs in a later run, after it validates the "
        "draft's conventions with that run's reference builder and a fresh input "
        "sweep.",
    )
    assert (
        "whether its employer deducts the employee share of a state paid-leave or "
        "disability premium"
    ) in PAYROLL_INPUT.replace("the employer", "its employer")

    # The corrections. The model response window ends on the UTC date of the
    # last answer, which release 20260930 dated with its own snapshot date.
    import pandas as pd

    sys.path.insert(0, str(ROOT / "scripts"))
    from freeze_snapshot import model_response_window

    manifest = _load_json(_in(now_root, SNAPSHOT_DIR / "manifest.json"))
    previous_manifest = _load_json(_in(then_root, SNAPSHOT_DIR / "manifest.json"))
    completed = pd.read_csv(
        _in(now_root, PREDICTIONS_PATH),
        usecols=["request_completed_at"],
        dtype="float64",
        float_precision="round_trip",
    )["request_completed_at"].dropna()
    last_answer = datetime.fromtimestamp(completed.max(), tz=timezone.utc).date()
    start = manifest["model_response_date"].split(" to ")[0]
    assert manifest["model_response_date"] == (f"{start} to {last_answer.isoformat()}")
    assert manifest["model_response_date"] == model_response_window(
        _in(now_root, PREDICTIONS_PATH), spec["model_response_start"]
    )
    previous_end = previous_manifest["model_response_date"].split(" to ")[1]
    assert previous_end == previous_manifest["snapshot_date"] > last_answer.isoformat()
    assert RELEASE_20260930.endswith(previous_end.replace("-", ""))
    assert last_answer.year == date.fromisoformat(start).year == 2026
    # The paper page states the same window.
    assert _paper_snapshot(RELEASE_20261006)["responseWindow"] == (
        f"{facts['responseStart']} and {facts['responseEnd']}, {last_answer.year}"
    )
    # scenario_031's Medicaid text: the ledger's rewrites are the payload's
    # text now and were the previous release's, on a cell whose scores are
    # the same.
    medicaid = ("scenario_031", "head_medicaid_eligible")
    assert now["scenarios"][medicaid[0]]["state"] == "CA"
    assert _person(scenarios[medicaid[0]], "head")["age"] >= 65
    cell_now = now["scenarioPredictions"][medicaid[0]][medicaid[1]]
    cell_then = then["scenarioPredictions"][medicaid[0]][medicaid[1]]
    text_fields = {"annotation", "caseAnnotation", "referenceExplanation"}
    for model, entry in cell_now.items():
        assert {k: v for k, v in entry.items() if k not in text_fields} == {
            k: v for k, v in cell_then[model].items() if k not in text_fields
        }
    payload_field = {
        "case_annotation": "caseAnnotation",
        "explanation": "referenceExplanation",
        "annotation": "annotation",
    }
    rewrites = _load_json(MEDICAID_031_AUDIT / "rewrites.json")["rewrites"]
    assert len(rewrites) == 45
    for item in rewrites:
        assert (item["scenario_id"], item["variable"]) == medicaid
        field = payload_field[item["field"]]
        # A case-level text rides on every cell that carries the field: the
        # annotated rows for the case note, every row for the reference
        # explanation.
        carried = {m for m, entry in cell_now.items() if field in entry}
        assert carried == {m for m, entry in cell_then.items() if field in entry}
        models = [item["model"]] if "model" in item else sorted(carried)
        assert models
        for model in models:
            assert cell_now[model][field] == item["new"], (model, field)
            assert cell_then[model][field] == item["old"], (model, field)
    case_now = next(e for e in cell_now.values() if "caseAnnotation" in e)[
        "caseAnnotation"
    ]
    case_then = next(e for e in cell_then.values() if "caseAnnotation" in e)[
        "caseAnnotation"
    ]
    assert (
        "In place of SSI's $20 monthly general income exclusion, the engine applies "
        "California's $230 monthly disregard"
    ) in case_now
    assert (
        "Countable income is gross income minus health insurance premiums, "
        "including the Medicare Part B standard premium"
    ) in case_then
    # The engine's values: the disregard replaces SSI's exclusion and brings
    # countable income under the limit, which SSI's exclusion alone does not;
    # the premium does not enter it.
    summary = medicaid_values["summary"]
    assert summary["disregard_annual"] == 12 * facts["medicaidDisregard"]
    assert summary["countable_income"] < summary["income_limit"]
    assert summary["gross_less_ssi_general_exclusion_only"] > summary["income_limit"]
    readings = medicaid_values["readings"]
    countable = "medicaid_optional_senior_or_disabled_countable_income"
    assert readings["no_part_b"][countable] == readings["modeled"][countable]
    assert "It applies California's $230 monthly income disregard instead." in (
        _readme(MEDICAID_031_AUDIT)
    )
    pin(
        "In this release, PolicyBench corrects two statements without moving any "
        "score.",
        "PolicyBench now reports that it collected model responses from "
        "{responseStart} to {responseEnd}, 2026, ending on the UTC date of the "
        f"last answer; for release {RELEASE_20260930}, it gave "
        "{previousResponseEnd}, the date of that release.",
        "The audit text for a California household head's Medicaid eligibility now "
        "explains the head's income test as the engine applies it: with California's "
        "${medicaidDisregard} monthly income disregard in place of SSI's "
        "${ssiExclusion} general income exclusion, countable income falls under the "
        "limit.",
        "The earlier text said the engine subtracts a Medicare Part B premium from "
        "income, which it does not.",
    )

    # The models the prose names, and no sentence left unpinned.
    display = {m: MODEL_DISPLAY_NAMES[m] for m in after}
    assert _named_models(text, display) == {
        "gpt-6-sol",
        "claude-opus-5.5",
        "gpt-5.6-sol",
        "claude-sonnet-5.5",
        "gpt-6-luna",
    }
    unpinned = text
    for sentence in pinned:
        unpinned = unpinned.replace(sentence, "", 1)
    assert not unpinned.strip(), unpinned

    # The links: each household by description, each record and audit, the
    # release and the one before it.
    blob = "https://github.com/PolicyEngine/policybench/blob/main/"
    for href in links.values():
        if href.startswith("/notes/"):
            assert (NOTES_DIR / f"{href.removeprefix('/notes/')}.json").is_file()
        if href.startswith(blob):
            assert (ROOT / href.removeprefix(blob)).is_file(), href
    tag = "https://github.com/PolicyEngine/policybench/releases/tag/"
    assert links["Dashboard data release"] == tag + note["release"]
    assert links[f"Previous release {RELEASE_20260930}"] == tag + RELEASE_20260930
    for label, path in (
        ("Exclusion record", EXCLUSIONS_PATH),
        ("Developer adjudications", ADJUDICATIONS_PATH),
        ("Audit of the state income tax in the federal deduction", SALT_AUDIT),
        ("Audit of the Medicare Part B premium", PART_B_AUDIT),
        ("Audit of the state payroll contributions", PAYROLL_AUDIT),
        ("Correction of the Medicaid audit text", MEDICAID_031_AUDIT),
    ):
        target = path / "README.md" if path.is_dir() else path
        assert links[label] == blob + target.relative_to(ROOT).as_posix()
    household_links = {
        f"{names['scenario_022']} household (federal income tax)": "scenario_022",
        f"{names['scenario_081']} household": "scenario_081",
        f"{names['scenario_114']} household": "scenario_114",
        f"{names['scenario_032']} household": "scenario_032",
        f"{names['scenario_043']} household": "scenario_043",
        f"{names['scenario_082']} household": "scenario_082",
        "California household head (Medicaid eligibility)": medicaid[0],
    }
    assert sorted(set(household_links.values()) - {medicaid[0]}) == sorted(states)
    for label, scenario_id in household_links.items():
        assert links[label] == f"/?country=us&scenario={scenario_id}#scenarios"
    assert not any(re.search(r"scenario_\d", label) for label in links)
    assert len(links) == len(note["data"]) == 10 + len(household_links)


@cache
def _bbce_facts_at(release: str) -> dict:
    """The BBCE note's facts recomputed on ``release``'s snapshot."""
    return _bbce_note_facts(_note(BBCE_NOTE), _release_root(release))


def test_bbce_note_describes_the_later_release() -> None:
    """The October 5 BBCE note keeps release 20260930's facts and closes with
    the one that moves on release 20261006. Recomputed on release 20261006,
    every other fact of the note is the same, and the release changes no
    SNAP reference or answer."""
    note = _note(BBCE_NOTE)
    assert note["release"] == RELEASE_20260930
    assert note["paragraphs"][-1] == (
        f"{LATER_RELEASE_OPENING}{RELEASE_20261006}, stops scoring "
        "{laterExclusions:words} tax outputs and changes no SNAP reference or "
        "answer. On it, GPT-6 Luna is #{laterLunaRank} on PolicyBench, below "
        "Claude Sonnet 5.5, and every other figure in this note stays the same."
    )
    assert not any(RELEASE_20261006 in p for p in note["paragraphs"][:-1])
    links = {entry["label"]: entry["href"] for entry in note["data"]}
    assert links[f"Later release {RELEASE_20261006}"] == (
        "https://github.com/PolicyEngine/policybench/releases/tag/" + RELEASE_20261006
    )
    later_note = _note(EXCLUSIONS_NOTE)
    assert (
        links[f"Release note for {RELEASE_20261006} ({_month_day(later_note['date'])})"]
        == f"/notes/{EXCLUSIONS_NOTE}"
    )

    then = _bbce_facts_at(RELEASE_20260930)
    later = _bbce_facts_at(RELEASE_20261006)
    assert {key for key in then if later[key] != then[key]} == {"lunaRank"}
    assert _later_facts(note) == {
        "laterExclusions": len(_new_exclusions()),
        "laterLunaRank": later["lunaRank"],
    }
    assert later_note["facts"]["newExclusions"] == len(_new_exclusions())
    # The new tax exclusions are the only change, and none is a SNAP output.
    assert not [e for e in _new_exclusions() if e["variable"] == "snap"]
    now = _payload_at(_release_root(RELEASE_20261006))
    previous = _payload_at(_release_root(RELEASE_20260930))
    fields = ("prediction", "groundTruth", "scored", "exact", "explanation")
    for scenario_id, variables in now["scenarioPredictions"].items():
        for model, entry in variables["snap"].items():
            before = previous["scenarioPredictions"][scenario_id]["snap"][model]
            assert {k: entry.get(k) for k in fields} == {
                k: before.get(k) for k in fields
            }, (scenario_id, model)
    # GPT-6 Luna falls one place, below Claude Sonnet 5.5.
    board = [r for r in now["modelStats"] if r["condition"] == "no_tools"]
    exact = _no_tools_exact(now)
    assert later["lunaRank"] == then["lunaRank"] + 1
    assert _rank(exact["claude-sonnet-5.5"], board) == later["lunaRank"] - 1


# --- Release dashboard-data-20261010: Claude Haiku 5.5 and the engine move ----

(HAIKU_NOTE,) = sorted(
    path.stem for path in NOTES_DIR.glob("*-claude-haiku-5-5-joins-the-board.json")
)
HAIKU_SENSITIVITY = ROOT / "sensitivity/data/claude-haiku-5-5-thinking.json"


def _key_of(entry: dict) -> tuple[str, str]:
    return entry["scenario_id"], entry["variable"]


def _git_json(commit: str, path: str) -> dict:
    """A committed JSON file as ``commit`` has it."""
    import subprocess

    shown = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{commit}:{path}"], capture_output=True
    )
    assert shown.returncode == 0, shown.stderr.decode()
    return json.loads(shown.stdout)


@cache
def _results_at(release: str):
    """PaperResults over the snapshot ``release`` froze (_release_root)."""
    from policybench.paper_results import PaperResults

    return PaperResults(_in(_release_root(release), SNAPSHOT_DIR))


def _excluded_at(root: Path) -> set[tuple[str, str]]:
    return {
        (e["scenario_id"], e["variable"])
        for e in _load_json(_in(root, EXCLUSIONS_PATH))["exclusions"]
    }


@cache
def _release_20261010_scoring() -> dict:
    """What moves the earlier models' rates between release 20261006 and
    release 20261010, recomputed from that release's frozen predictions and
    weights at its commit: every model's exact rate on its scored references
    (``now``), the same with the restored outputs release 20261006 had
    excluded left unscored (``without``), those outputs (``newly_scored``) and
    how many models' answers the payload marks exact on each (``matched``)."""
    import pandas as pd

    from policybench.scorer_vectors import canonical_filtered_scores
    from policybench.spec import output_group_id

    excluded_at = _excluded_at
    root = _release_root(RELEASE_20261010)
    payload = _payload_at(root)
    reference = pd.read_csv(_in(root, REFERENCES_PATH))
    excluded = excluded_at(root)
    restored = _results_at(RELEASE_20261010).last_engine_upgrade.restored
    assert not restored & excluded
    newly_scored = sorted(restored & excluded_at(_release_root(RELEASE_20261006)))
    predictions = pd.DataFrame(
        [
            (model, scenario_id, variable, entry.get("prediction"))
            for scenario_id, outputs in payload["scenarioPredictions"].items()
            for variable, by_model in outputs.items()
            for model, entry in by_model.items()
        ],
        columns=["model", "scenario_id", "variable", "prediction"],
    )
    weights: dict[str, float] = {}
    for variable, weight in payload["globalWeights"]["household"].items():
        group = output_group_id(variable)
        weights[group] = weights.get(group, 0.0) + weight

    def board(unscored: set[tuple[str, str]]) -> dict[str, float]:
        keys = zip(reference["scenario_id"], reference["variable"], strict=True)
        scored = reference[[key not in unscored for key in keys]]
        scores, _ = canonical_filtered_scores(
            scored, predictions, weights, set(weights), "all", "exact"
        )
        return scores

    return {
        "now": board(excluded),
        "without": board(excluded | set(newly_scored)),
        "newly_scored": newly_scored,
        # The payload marks an answer's exact hit as 100.0, a miss as 0.0.
        "matched": {
            key: sum(
                entry["exact"] == 100.0
                for entry in payload["scenarioPredictions"][key[0]][key[1]].values()
            )
            for key in newly_scored
        },
    }


def _release_20261010_facts() -> dict:
    """The Claude Haiku 5.5 release note's facts, recomputed from release
    20261010's payload, sidecar and exclusion record at its commit, from
    release 20261006's payload at its commit, and from the sensitivity
    summary that commit holds."""
    r = _results_at(RELEASE_20261010)
    board = r.model_stats
    by_model = {row["model"]: row for row in board}
    ranks = {row["model"]: index + 1 for index, row in enumerate(board)}
    then = {
        row["model"]: row["exact"]
        for row in _payload_at(_release_root(RELEASE_20261006))["modelStats"]
        if row["condition"] == "no_tools"
    }
    fall = [exact - by_model[model]["exact"] for model, exact in then.items()]
    scoring = _release_20261010_scoring()
    rise = [scoring["without"][model] - exact for model, exact in then.items()]
    # At least half the newly scored outputs are answered within $1 by at most
    # this many models (the lower median, so it is a whole number of models).
    counts = sorted(scoring["matched"].values())
    half_at_most = counts[(len(counts) + 1) // 2 - 1]
    haiku, haiku45 = by_model["claude-haiku-5.5"], by_model["claude-haiku-4.5"]
    sensitivity = _git_json(
        RELEASE_20261010_COMMIT, HAIKU_SENSITIVITY.relative_to(ROOT).as_posix()
    )["sensitivity"]
    last = r.last_engine_upgrade
    changes = last.partition["scored_changes"]
    assert len(changes) == 1 and changes[0]["scenario_id"] == "scenario_076"

    def one(value: float) -> float:
        return float(f"{value:.1f}")

    return {
        "releaseDate": r.manifest["snapshot_date"],
        "nModels": len(board),
        "haikuExact": one(haiku["exact"]),
        "haikuRank": ranks["claude-haiku-5.5"],
        "haiku45Exact": one(haiku45["exact"]),
        "haiku45Rank": ranks["claude-haiku-4.5"],
        # The gain the note prints is the difference of the rates it prints.
        "haikuGain": one(one(haiku["exact"]) - one(haiku45["exact"])),
        "solExact": one(by_model["gpt-6-sol"]["exact"]),
        "opusExact": one(by_model["claude-opus-5.5"]["exact"]),
        "sol56Exact": one(by_model["gpt-5.6-sol"]["exact"]),
        "haikuCost": round(haiku["costPerHousehold"], 4),
        "haiku45Cost": round(haiku45["costPerHousehold"], 4),
        "haikuAutoExact": one(sensitivity["exact"]),
        "haikuAutoRank": _rank(sensitivity["exact"], board),
        "previousEngine": r.previous_policyengine_us_version,
        "engineVersion": r.policyengine_us_version,
        "restored": r.engine_upgrade_restored_count,
        "restoredRuled": r.engine_upgrade_restored_count - len(scoring["newly_scored"]),
        "restoredFixes": r.engine_upgrade_restored_fix_phrase,
        "adversaryOutputs": r.ruled_decision_count("d1022"),
        "louisianaOutputs": r.ruled_decision_count("d994"),
        "indianaOutputs": r.engine_upgrade_new_exclusion_count,
        "idahoBefore": f"{changes[0]['previous']:,.2f}",
        "idahoAfter": f"{changes[0]['regenerated']:,.2f}",
        "scoredOutputs": int(r.scored_outputs_per_model_fmt.replace(",", "")),
        "totalOutputs": int(r.total_outputs_per_model_fmt.replace(",", "")),
        "excluded": r.excluded_output_count,
        "incumbents": len(then),
        "fallMin": round(min(fall), 2),
        "fallMax": round(max(fall), 2),
        "newlyScored": len(scoring["newly_scored"]),
        "newlyScoredHalfAtMost": half_at_most,
        "newlyScoredUnmatched": sum(n == 0 for n in scoring["matched"].values()),
        "riseWithoutMin": round(min(rise), 2),
        "riseWithoutMax": round(max(rise), 2),
    }


def test_release_20261010_note() -> None:
    """The Claude Haiku 5.5 release note's facts are release 20261010's,
    recomputed from its payload, sidecar and exclusion record and from release
    20261006, each at its commit; and the direction its last paragraph states
    (every earlier model's rate falls, and would have risen without the newly
    scored outputs) holds. test_release_20261010_note_claims checks the rest of
    what its sentences say, on the recomputed facts."""
    note = _note(HAIKU_NOTE)
    facts = note["facts"]
    assert note["release"] == RELEASE_20261010
    assert note["boardSnapshot"] == facts["releaseDate"] == note["date"]
    assert note["slug"].startswith(note["date"])
    assert facts["engineVersion"] in note["title"]
    assert facts == _release_20261010_facts()
    assert 0 < facts["fallMin"] <= facts["fallMax"]
    assert 0 < facts["riseWithoutMin"] <= facts["riseWithoutMax"]


def test_release_20261010_note_claims() -> None:
    """What the Claude Haiku 5.5 release note's sentences claim holds on
    release 20261010, checked on the facts recomputed from its commit."""
    from policybench.analysis import metric_type_for_output, row_hit_scores
    from policybench.model_cards import card_for

    note = _note(HAIKU_NOTE)
    facts = _release_20261010_facts()
    r = _results_at(RELEASE_20261010)
    board = r.model_stats
    # Claude Haiku 5.5 is new, and the cheapest row with a recorded cost.
    assert facts["nModels"] == facts["incumbents"] + 1
    paid = [row for row in board if row["costUsd"] > 0]
    assert min(paid, key=lambda row: row["costPerHousehold"])["model"] == (
        "claude-haiku-5.5"
    )
    # GPT-6 Sol leads, ahead of Claude Opus 5.5 and GPT-5.6 Sol, in that order.
    assert [row["model"] for row in board[:3]] == [
        "gpt-6-sol",
        "claude-opus-5.5",
        "gpt-5.6-sol",
    ]
    # The recomputed board is the payload's, and the payload's exact marks are
    # the scorer's.
    scoring = _release_20261010_scoring()
    assert set(scoring["now"]) == {row["model"] for row in board}
    for row in board:
        assert scoring["now"][row["model"]] == pytest.approx(row["exact"], abs=1e-9)
    restored = r.last_engine_upgrade.restored
    assert 0 < facts["newlyScored"] <= facts["restored"] == len(restored)
    assert set(scoring["newly_scored"]) <= restored
    # The restored outputs release 20261006 still scored are exactly the
    # October 6 engine defects, which this release would otherwise exclude.
    defect_keys = {
        (e["scenario_id"], e["variable"])
        for e in r.ruled_records
        if e["reason_code"] == "reference_engine_defect"
    }
    assert restored - set(scoring["newly_scored"]) == defect_keys
    # The newly scored outputs cause the fall: nothing else an incumbent is
    # scored on moved. Every incumbent's answers and the household weights are
    # release 20261006's.
    then_payload = _payload_at(_release_root(RELEASE_20261006))
    assert r.dashboard["globalWeights"] == then_payload["globalWeights"]
    for scenario_id, outputs in then_payload["scenarioPredictions"].items():
        for variable, by_model in outputs.items():
            now = r.dashboard["scenarioPredictions"][scenario_id][variable]
            for model, entry in by_model.items():
                assert now[model]["prediction"] == entry["prediction"], (
                    scenario_id,
                    variable,
                    model,
                )
    assert facts["restoredRuled"] + facts["newlyScored"] == facts["restored"]
    # "the new version returns a value within $1 of the corrected amount
    # PolicyBench computed in its audits": every restored output's target holds
    # (record or fix modules).
    targets = r.engine_upgrade_restored_targets
    assert len(targets["record"]) + len(targets["fix_modules"]) == facts["restored"]
    # "Few models get right": half of them, by at most a tenth of the models.
    assert facts["newlyScoredHalfAtMost"] <= facts["nModels"] / 10
    counts = sorted(scoring["matched"].values())
    at_most = sum(n <= facts["newlyScoredHalfAtMost"] for n in counts)
    assert 2 * at_most >= len(counts)
    for (scenario_id, variable), matched in scoring["matched"].items():
        # "Within $1" is the scorer's exact rule for an amount output.
        assert metric_type_for_output(variable) == "amount"
        entries = r.dashboard["scenarioPredictions"][scenario_id][variable]
        assert len(entries) == facts["nModels"]
        assert all(entry["scored"] for entry in entries.values())
        assert {entry["exact"] for entry in entries.values()} <= {0.0, 100.0}
        assert matched == sum(
            row_hit_scores(variable, entry["groundTruth"], entry["prediction"])["exact"]
            for entry in entries.values()
        )
    # The four defects the adversary found are among the restored outputs,
    # and the other four of its eight, with Louisiana's two, stay excluded.
    ruled = r.ruled_records
    defects = [e for e in ruled if e["reason_code"] == "reference_engine_defect"]
    assert len(defects) == 4 and all(
        (e["scenario_id"], e["variable"]) in restored for e in defects
    )
    states = {
        e["scenario_id"]: r.dashboard["scenarios"][e["scenario_id"]]["state"]
        for e in ruled
    }
    assert sorted(states[e["scenario_id"]] for e in defects) == ["AZ", "CO", "NY", "OH"]
    kept = [e for e in ruled if e["reason_code"] != "reference_engine_defect"]
    assert Counter((states[e["scenario_id"]], e["decision"]) for e in kept) == Counter(
        {("PA", "d1022"): 2, ("MO", "d1022"): 2, ("LA", "d994"): 2}
    )
    assert facts["adversaryOutputs"] == 8 and facts["louisianaOutputs"] == 2
    # The four kept d1022 outputs are the federal and state income tax of one
    # Pennsylvania and one Missouri household, whose dependent has $45,000 of
    # wages and must file their own return.
    taxes = {
        "federal_income_tax_before_refundable_credits",
        "state_income_tax_before_refundable_credits",
    }
    scope = [e for e in kept if e["decision"] == "d1022"]
    by_household: dict[str, set[str]] = {}
    for e in scope:
        by_household.setdefault(e["scenario_id"], set()).add(e["variable"])
    assert len(by_household) == 2 and all(v == taxes for v in by_household.values())
    for e in scope:
        assert "$45,000 of wages must file their own" in e["alternative_reading"]
        assert "must file their own" in e["unlisted_input"]
    # Louisiana's two outputs are two households' state income tax; the record
    # names the price-index computation and the September 28 publication.
    louisiana = [e for e in kept if e["decision"] == "d994"]
    assert len({e["scenario_id"] for e in louisiana}) == 2
    for e in louisiana:
        assert e["variable"] == "state_income_tax_before_refundable_credits"
        assert "CPI-U" in e["alternative_reading"] and "CPI-U" in e["law"]
        assert "dated 2026-09-28" in e["published"]
    # The Indiana outputs are local income tax; the Idaho change is its
    # $10 permanent building fund tax.
    new = r.last_engine_upgrade.partition["new_exclusions"]
    assert {c["variable"] for c in new} == {"local_income_tax"}
    assert {r.dashboard["scenarios"][c["scenario_id"]]["state"] for c in new} == {"IN"}
    assert len({c["scenario_id"] for c in new}) == facts["indianaOutputs"]
    # "The prompt names no county": the record says so, and no prompt does.
    for c in new:
        (record,) = [e for e in r.reference_exclusions if _key_of(e) == _key_of(c)]
        assert record["unlisted_input"].startswith("county of residence")
        prompt = r.dashboard["scenarios"][c["scenario_id"]]["prompt"]
        assert "county" not in json.dumps(prompt).lower()
    (change,) = r.last_engine_upgrade.partition["scored_changes"]
    assert r.dashboard["scenarios"][change["scenario_id"]]["state"] == "ID"
    assert change["regenerated"] - change["previous"] == pytest.approx(10.0)
    assert "permanent building fund" in change["basis"]
    # The serving claims of the cost paragraph are the model card's.
    card = card_for("claude-haiku-5-5")
    assert card.answer_contract == "tool"
    assert "forced-tool probe returned no thinking block" in card.notes
    # "for a request without the forced tool, it returned one": the unforced
    # probe.
    assert "A request with no thinking parameter returns a thinking block" in (
        card.notes
    )
    # The probes themselves (docs/haiku55/serving_probes.json): neither request
    # sets thinking; the unforced one, with no tools, answered with a thinking
    # block (119 of its 123 output tokens, as the card says); the forced-tool
    # one answered with the tool call alone and no thinking tokens.
    probes = _load_json(ROOT / "docs/haiku55/serving_probes.json")["probes"]
    unforced, forced = probes["no_thinking_parameter"], probes["forced_tool"]
    for probe in (unforced, forced):
        assert (
            probe["status"] == 200 and probe["request"]["model"] == "claude-haiku-5-5"
        )
        assert not probe["request"]["has_thinking_parameter"]
    assert (
        unforced["request"]["tools"] == []
        and unforced["request"]["tool_choice"] is None
    )
    assert "thinking" in unforced["content_block_types"]
    usage = unforced["usage"]
    assert f"({usage['thinking_tokens']} of {usage['output_tokens']} output tokens" in (
        card.notes
    )
    assert forced["request"]["tool_choice"] == {"type": "tool", "name": "answer"}
    assert forced["content_block_types"] == ["tool_use"]
    assert forced["usage"]["thinking_tokens"] == 0
    # Where the source probes are on this machine, the fixture is theirs.
    source = Path("/Users/maxghenis/PolicyEngine/policybench/results/local/haiku55")
    for probe in (unforced, forced):
        path = source / probe["source"]
        if path.is_file():
            assert (
                hashlib.sha256(path.read_bytes()).hexdigest() == probe["source_sha256"]
            )
    assert "as Claude Opus 5's row does" in card.notes
    # "Under the same publication conventions": the note's move keeps every
    # convention module of the move before it. A later move may add some.
    upgrades = [
        x
        for x in r.reference_revisions
        if x.get("kind") == "engine_upgrade" and x["date"] <= note["date"]
    ]
    conventions = [
        {m["module"] for m in u["fix_modules"] if m["module"].startswith("latest_c")}
        for u in upgrades[-2:]
    ]
    assert conventions[0] == conventions[1] and conventions[0]
    assert facts["scoredOutputs"] == facts["totalOutputs"] - facts["excluded"]
    # Links resolve to committed paths.
    for entry in note["data"]:
        href = entry["href"]
        prefix = "https://github.com/PolicyEngine/policybench/blob/main/"
        if href.startswith(prefix):
            assert (ROOT / href.removeprefix(prefix)).exists(), href
    text = " ".join(note["paragraphs"])
    assert "{restoredFixes}" in text
    assert "newest" not in text


# --- Release dashboard-data-20261013: Muse Wonder and the move to 2.41.0 ------

(MUSE_NOTE,) = sorted(
    path.stem for path in NOTES_DIR.glob("*-muse-wonder-joins-the-board.json")
)
MUSE = "muse-wonder"


@cache
def _release_20261013_scoring() -> dict:
    """What moves the earlier models' rates between release 20261010 and the
    frozen release, recomputed from the frozen predictions and weights: every
    model's exact rate on this release's scored references (``now``), the same
    with the outputs the 2.41.0 upgrade restored left unscored (``without``),
    those outputs (``restored``) and how many models' answers the payload marks
    exact on each (``matched``)."""
    import pandas as pd

    from policybench.scorer_vectors import canonical_filtered_scores
    from policybench.spec import output_group_id

    root = _release_root(RELEASE_20261013)
    payload = _payload_at(root)
    reference = pd.read_csv(_in(root, REFERENCES_PATH))
    excluded = _excluded_at(root)
    restored = sorted(_results_at(RELEASE_20261013).last_engine_upgrade.restored)
    assert not set(restored) & excluded
    predictions = pd.DataFrame(
        [
            (model, scenario_id, variable, entry.get("prediction"))
            for scenario_id, outputs in payload["scenarioPredictions"].items()
            for variable, by_model in outputs.items()
            for model, entry in by_model.items()
        ],
        columns=["model", "scenario_id", "variable", "prediction"],
    )
    weights: dict[str, float] = {}
    for variable, weight in payload["globalWeights"]["household"].items():
        group = output_group_id(variable)
        weights[group] = weights.get(group, 0.0) + weight

    def board(unscored: set[tuple[str, str]]) -> dict[str, float]:
        keys = zip(reference["scenario_id"], reference["variable"], strict=True)
        scored = reference[[key not in unscored for key in keys]]
        scores, _ = canonical_filtered_scores(
            scored, predictions, weights, set(weights), "all", "exact"
        )
        return scores

    return {
        "now": board(excluded),
        "without": board(excluded | set(restored)),
        "restored": restored,
        # The payload marks an answer's exact hit as 100.0, a miss as 0.0.
        "matched": {
            key: sum(
                entry["exact"] == 100.0
                for entry in payload["scenarioPredictions"][key[0]][key[1]].values()
            )
            for key in restored
        },
    }


def _release_20261013_facts() -> dict:
    """The Muse Wonder release note's facts, recomputed from release 20261013's
    payload, sidecar and exclusion record at its commit and from release
    20261010's payload at its commit."""
    r = _results_at(RELEASE_20261013)
    board = r.model_stats
    by_model = {row["model"]: row for row in board}
    ranks = {row["model"]: index + 1 for index, row in enumerate(board)}
    by_score = sorted(board, key=lambda row: row["score"], reverse=True)
    then = _no_tools_exact(_payload_at(_release_root(RELEASE_20261010)))
    fall = [exact - by_model[model]["exact"] for model, exact in then.items()]
    scoring = _release_20261013_scoring()
    # At least half the restored outputs are answered within $1 by at most
    # this many models (the lower median, so it is a whole number of models).
    counts = sorted(scoring["matched"].values())
    half_at_most = counts[(len(counts) + 1) // 2 - 1]
    payload = r.dashboard

    def one(value: float) -> float:
        return float(f"{value:.1f}")

    return {
        "releaseDate": r.manifest["snapshot_date"],
        "nModels": len(board),
        "museExact": one(by_model[MUSE]["exact"]),
        "museRank": ranks[MUSE],
        "museBoundedRank": [row["model"] for row in by_score].index(MUSE) + 1,
        "solExact": one(by_model["gpt-6-sol"]["exact"]),
        "opusExact": one(by_model["claude-opus-5.5"]["exact"]),
        "sol56Exact": one(by_model["gpt-5.6-sol"]["exact"]),
        "previousEngine": r.previous_policyengine_us_version,
        "engineVersion": r.policyengine_us_version,
        "restored": r.engine_upgrade_restored_count,
        "restoredFixes": r.engine_upgrade_restored_fix_phrase,
        "scoredOutputs": int(r.scored_outputs_per_model_fmt.replace(",", "")),
        "totalOutputs": int(r.total_outputs_per_model_fmt.replace(",", "")),
        "excluded": r.excluded_output_count,
        "incumbents": len(then),
        "fallMin": round(min(fall), 2),
        "fallMax": round(max(fall), 2),
        "restoredHalfAtMost": half_at_most,
        "restoredUnmatched": sum(n == 0 for n in counts),
        "museRestored": sum(
            payload["scenarioPredictions"][key[0]][key[1]][MUSE]["exact"] == 100.0
            for key in scoring["restored"]
        ),
    }


def test_release_20261013_note() -> None:
    """The Muse Wonder release note's facts are release 20261013's,
    recomputed from its payload, sidecar and exclusion record at its commit
    and from release 20261010 at its commit; and the direction its last
    paragraph states (every earlier model's rate falls) holds.
    test_release_20261013_note_claims checks the rest of what its sentences
    say."""
    note = _note(MUSE_NOTE)
    facts = note["facts"]
    # Releases 20261013b and 20261014 superseded the note's release.
    assert note["release"] == RELEASE_20261013
    assert _frozen_release() != RELEASE_20261013
    assert note["boardSnapshot"] == facts["releaseDate"] == note["date"]
    assert note["slug"].startswith(note["date"])
    assert facts["engineVersion"] in note["title"]
    assert facts == _release_20261013_facts()
    assert 0 < facts["fallMin"] <= facts["fallMax"]


def test_release_20261013_note_claims() -> None:
    """What the Muse Wonder release note's sentences claim holds on the frozen
    release, checked on the facts recomputed from it."""
    from policybench.analysis import metric_type_for_output, row_hit_scores
    from policybench.model_cards import card_for
    from policybench.paper_results import MODEL_RELEASE_DATES

    note = _note(MUSE_NOTE)
    facts = _release_20261013_facts()
    root = _release_root(RELEASE_20261013)
    r = _results_at(RELEASE_20261013)
    board = r.model_stats
    then_payload = _payload_at(_release_root(RELEASE_20261010))
    then = _no_tools_exact(then_payload)
    # Muse Wonder is new, the day after Meta released it, and the only Meta row.
    assert MUSE not in then and facts["nModels"] == facts["incumbents"] + 1
    assert set(then) | {MUSE} == {row["model"] for row in board}
    released = date.fromisoformat(MODEL_RELEASE_DATES[MUSE])
    assert (date.fromisoformat(note["date"]) - released).days == 1
    serving = _load_json(_in(root, SNAPSHOT_DIR / "model_serving_config.json"))[
        "models"
    ]
    meta = [
        m for m, t in serving.items() if t["provider_id"].startswith("openrouter/meta/")
    ]
    assert meta == [MUSE]
    # GPT-6 Sol leads, ahead of Claude Opus 5.5 and GPT-5.6 Sol, in that order;
    # on the bounded score only GPT-6 Sol and Claude Opus 5.5 are ahead of it.
    assert [row["model"] for row in board[:3]] == [
        "gpt-6-sol",
        "claude-opus-5.5",
        "gpt-5.6-sol",
    ]
    by_score = sorted(board, key=lambda row: row["score"], reverse=True)
    assert [row["model"] for row in by_score[:3]] == [
        "gpt-6-sol",
        "claude-opus-5.5",
        MUSE,
    ]
    # The bounded score is the score that gives partial credit: a near miss on
    # an amount earns part of a point.
    assert row_hit_scores("snap", 1000.0, 990.0)["exact"] == 0.0
    from policybench.analysis import bounded_row_score

    assert 0.0 < bounded_row_score("snap", 1000.0, 990.0) < 1.0
    # The serving claims are the model card's: one OpenRouter endpoint, Meta's
    # own; only an automatic tool choice; the JSON contract; provider-default
    # reasoning, as for Claude Opus 5.5 and Claude Sonnet 5.5.
    card = card_for(serving[MUSE]["provider_id"])
    assert card.answer_contract == "json"
    assert "lists one endpoint, Meta's own" in card.notes
    assert "tool_choice 'auto' only" in card.notes
    assert "reasons at the provider default" in card.notes
    for claude in ("claude-opus-5.5", "claude-sonnet-5.5"):
        assert serving[claude]["answer_contract"] == "json"
    # The recomputed board is the payload's.
    scoring = _release_20261013_scoring()
    assert set(scoring["now"]) == {row["model"] for row in board}
    for row in board:
        assert scoring["now"][row["model"]] == pytest.approx(row["exact"], abs=1e-9)
    # "Without them, every earlier model would keep its share of answers right
    # from the previous release": leaving the restored outputs unscored gives
    # release 20261010.
    for model, exact in then.items():
        assert scoring["without"][model] == pytest.approx(exact, abs=1e-9), model
    # The restored outputs are all ones release 20261010 excluded (none was
    # still scored), and each lands within $1 of its audited corrected value.
    restored = set(scoring["restored"])
    assert len(restored) == facts["restored"]
    assert restored <= _excluded_at(_release_root(RELEASE_20261010))
    assert r.engine_upgrade_restored_ruled_count == 0
    targets = r.engine_upgrade_restored_targets
    assert len(targets["record"]) + len(targets["fix_modules"]) == facts["restored"]
    # "No reference PolicyBench already scored changes, and PolicyBench
    # excludes no new output": the release 20261010 references of every output
    # it scored are this release's, and every current exclusion was one of its
    # exclusions.
    partition = r.last_engine_upgrade.partition
    assert not partition["scored_changes"] and not partition["within_tolerance"]
    assert not partition["new_exclusions"]
    then_root = _release_root(RELEASE_20261010)
    then_excluded = _excluded_at(then_root)
    assert _excluded_at(root) <= then_excluded
    references = {
        (row["scenario_id"], row["variable"]): row["value"]
        for row in _read_csv(_in(root, REFERENCES_PATH))
    }
    for row in _read_csv(_in(then_root, REFERENCES_PATH)):
        key = (row["scenario_id"], row["variable"])
        if key not in then_excluded:
            assert references[key] == row["value"], key
    # The restored outputs cause the fall: every incumbent's answers and the
    # household weights are release 20261010's.
    assert r.dashboard["globalWeights"] == then_payload["globalWeights"]
    for scenario_id, outputs in then_payload["scenarioPredictions"].items():
        for variable, by_model in outputs.items():
            now = r.dashboard["scenarioPredictions"][scenario_id][variable]
            for model, entry in by_model.items():
                assert now[model]["prediction"] == entry["prediction"], (
                    scenario_id,
                    variable,
                    model,
                )
    # "Few models get right": half of them, by at most a tenth of the models.
    assert facts["restoredHalfAtMost"] <= facts["nModels"] / 10
    counts = sorted(scoring["matched"].values())
    assert 2 * sum(n <= facts["restoredHalfAtMost"] for n in counts) >= len(counts)
    for (scenario_id, variable), matched in scoring["matched"].items():
        # "Within $1" is the scorer's exact rule for an amount output.
        assert metric_type_for_output(variable) == "amount"
        entries = r.dashboard["scenarioPredictions"][scenario_id][variable]
        assert len(entries) == facts["nModels"]
        assert all(entry["scored"] for entry in entries.values())
        assert {entry["exact"] for entry in entries.values()} <= {0.0, 100.0}
        assert matched == sum(
            row_hit_scores(variable, entry["groundTruth"], entry["prediction"])["exact"]
            for entry in entries.values()
        )
    assert facts["scoredOutputs"] == facts["totalOutputs"] - facts["excluded"]
    # "The new version also includes PolicyEngine's fix for the heat-and-eat
    # utility allowance defect ... but PolicyBench keeps that output excluded
    # because the household's SNAP amount does not follow from the stated
    # facts": one
    # SNAP record lands on its corrected value and its recheck finds it
    # indeterminate on the stated facts; it is still excluded.
    from policybench.paper_results import INDETERMINATE

    landed = [
        item
        for item in r.last_engine_upgrade.rechecked
        if INDETERMINATE in item["reason"]
    ]
    assert [(i["scenario_id"], i["variable"]) for i in landed] == [
        ("scenario_080", "snap")
    ]
    assert ("scenario_080", "snap") in _excluded_at(root)
    assert (
        "#10033" in landed[0]["reason"]
        or "policyengine-us#10033" in (landed[0]["reason"])
    )
    # Links resolve to committed paths.
    for entry in note["data"]:
        href = entry["href"]
        prefix = "https://github.com/PolicyEngine/policybench/blob/main/"
        if href.startswith(prefix):
            assert (ROOT / href.removeprefix(prefix)).exists(), href
    text = " ".join(note["paragraphs"])
    assert "{restoredFixes}" in text
    assert "newest" not in text


# --- Release dashboard-data-20261014: Gemini 4 Argon and Muse Spark 1.3 --------

(ARGON_NOTE,) = sorted(
    path.stem for path in NOTES_DIR.glob("*-gemini-4-argon-joins-the-board.json")
)
ARGON = "gemini-4-argon"
SPARK = "muse-spark-1.3"
PUBLICATION_CHECK = ROOT / "reference_audit/2026-10-12-engine-upgrade/verification"


def _board_reasoning_households(model: str, root: Path = ROOT) -> int:
    """How many of the predictions' households returned reasoning tokens for
    ``model``, in the snapshot under ``root`` (this checkout by default)."""
    import pandas as pd

    predictions = pd.read_csv(
        _in(root, PREDICTIONS_PATH),
        usecols=["model", "scenario_id", "reasoning_tokens"],
    )
    rows = predictions[predictions["model"] == model]
    by_household = rows.groupby("scenario_id")["reasoning_tokens"].sum()
    return int((by_household > 0).sum())


def _release_20261014_facts() -> dict:
    """The Gemini 4 Argon release note's facts, recomputed from release
    20261014 at its commit, the publication check and the model card."""
    r = _results_at(RELEASE_20261014)
    board = r.model_stats
    by_model = {row["model"]: row for row in board}
    ranks = {row["model"]: index + 1 for index, row in enumerate(board)}
    by_score = sorted(board, key=lambda row: row["score"], reverse=True)
    timing = _load_json(PUBLICATION_CHECK / "sweep_timing.json")

    def one(value: float) -> float:
        return float(f"{value:.1f}")

    return {
        "releaseDate": r.manifest["snapshot_date"],
        "nModels": len(board),
        "argonExact": one(by_model[ARGON]["exact"]),
        "argonRank": ranks[ARGON],
        "flashExact": one(by_model["gemini-3.8-flash"]["exact"]),
        "flashRank": ranks["gemini-3.8-flash"],
        "sparkExact": one(by_model[SPARK]["exact"]),
        "sparkRank": ranks[SPARK],
        "museExact": one(by_model[MUSE]["exact"]),
        "museRank": ranks[MUSE],
        "sparkBoundedRank": [row["model"] for row in by_score].index(SPARK) + 1,
        "solExact": one(by_model["gpt-6-sol"]["exact"]),
        "opusExact": one(by_model["claude-opus-5.5"]["exact"]),
        "sol56Exact": one(by_model["gpt-5.6-sol"]["exact"]),
        "households": len(r.dashboard["scenarioPredictions"]),
        # The first forced run and the auto run are onboarding evidence, not
        # on the board; the model card records their counts (checked below).
        "forcedReasoning": 80,
        "boardReasoning": _board_reasoning_households(
            ARGON, _release_root(RELEASE_20261014)
        ),
        "autoReasoning": 82,
        "argonCost": f"{by_model[ARGON]['costUsd']:.2f}",
        "checkedEngine": timing["pypi"]["newest_at_read"],
        "engineVersion": r.policyengine_us_version,
        "scoredOutputs": int(r.scored_outputs_per_model_fmt.replace(",", "")),
        "totalOutputs": int(r.total_outputs_per_model_fmt.replace(",", "")),
        "incumbents": len(board) - 2,
    }


def test_release_20261014_note() -> None:
    """The Gemini 4 Argon release note's facts are release 20261014's,
    recomputed at its commit."""
    note = _note(ARGON_NOTE)
    facts = note["facts"]
    # Release 20261027 superseded the note's release.
    assert _frozen_release() != RELEASE_20261014
    assert note["release"] == RELEASE_20261014
    assert note["boardSnapshot"] == facts["releaseDate"] == note["date"]
    assert note["slug"].startswith(note["date"])
    assert facts == _release_20261014_facts()


def test_release_20261014_note_claims() -> None:
    """What the Gemini 4 Argon release note's sentences claim holds on release
    20261014 and release 20261013 at their commits (release 20261013b keeps
    the latter's numbers, tests/test_release_20261013b.py) and the model
    cards."""
    from policybench.config import PRICE_OVERRIDES_PER_1M
    from policybench.model_cards import card_for
    from policybench.paper_results import MODEL_RELEASE_DATES

    note = _note(ARGON_NOTE)
    facts = note["facts"]
    root = _release_root(RELEASE_20261014)
    r = _results_at(RELEASE_20261014)
    board = r.model_stats
    names = [row["model"] for row in board]
    then_root = _release_root(RELEASE_20261013)
    then = _no_tools_exact(_payload_at(then_root))
    # Two new rows on the previous board.
    assert set(names) == set(then) | {ARGON, SPARK}
    assert facts["nModels"] == len(then) + 2 == facts["incumbents"] + 2
    # Gemini 4 Argon reached the public API the day before the release, and
    # is the best Gemini row; Gemini 3.8 Flash was the best before it.
    released = date.fromisoformat(MODEL_RELEASE_DATES[ARGON])
    assert (
        f"released it on the Gemini API on {released:%B} {released.day}."
        in note["paragraphs"][1]
    )
    assert (date.fromisoformat(note["date"]) - released).days == 1
    gemini = [m for m in names if m.startswith("gemini")]
    assert gemini[0] == ARGON and gemini[1] == "gemini-3.8-flash"
    assert max((e, m) for m, e in then.items() if m.startswith("gemini"))[1] == (
        "gemini-3.8-flash"
    )
    # Muse Spark 1.3 is Meta's second row, behind Muse Wonder on answers
    # within $1, and Meta released it on September 2.
    serving = _load_json(_in(root, SNAPSHOT_DIR / "model_serving_config.json"))[
        "models"
    ]
    meta = sorted(
        m for m, t in serving.items() if t["provider_id"].startswith("openrouter/meta/")
    )
    assert meta == sorted([MUSE, SPARK])
    assert names.index(MUSE) < names.index(SPARK)
    assert MODEL_RELEASE_DATES[SPARK] == "2026-09-02"
    # The leaders are unchanged: GPT-6 Sol, Claude Opus 5.5, GPT-5.6 Sol.
    assert names[:3] == ["gpt-6-sol", "claude-opus-5.5", "gpt-5.6-sol"]
    # Gemini 4 Argon runs on the Gemini API like every Gemini row, on the
    # forced tool, with no reasoning parameter (Google's default).
    for model in gemini:
        assert serving[model]["provider_id"].startswith("gemini/"), model
    argon = card_for(serving[ARGON]["provider_id"])
    assert serving[ARGON]["answer_contract"] == argon.answer_contract == "tool"
    assert "The harness sends no thinkingConfig" in argon.notes
    assert "default thinking_level of medium" in argon.notes
    # The reasoning test: 80 forced against 82 auto, no significant
    # reduction; the board's own run reasoned on 85 (recomputed above from
    # the frozen predictions).
    assert (
        f"returned reasoning tokens on {facts['forcedReasoning']} and a "
        f"tool_choice auto run on {facts['autoReasoning']} (Fisher exact p = 0.86"
    ) in argon.notes
    assert f"reasoned on {facts['boardReasoning']}" in argon.notes
    assert "no statistically significant reduction" in argon.notes
    assert facts["households"] == 100
    # A forced tool suppresses Claude Opus 5's thinking.
    august = (ROOT / "sensitivity/claude-thinking-2026-08.md").read_text()
    assert "Forcing the tool suppresses Claude's thinking in practice" in august
    assert "Claude Opus 5 request three ways" in august
    # The introductory price, doubling on December 1.
    assert PRICE_OVERRIDES_PER_1M[ARGON]["input"] == 2.0
    assert PRICE_OVERRIDES_PER_1M[ARGON]["output"] == 10.0
    config = (ROOT / "policybench/config.py").read_text()
    assert "from 2026-12-01 they double to" in config
    # Muse Spark 1.3: one OpenRouter endpoint, Meta's own; forced tools
    # rejected; the JSON contract at Meta's default reasoning.
    spark = card_for(serving[SPARK]["provider_id"])
    assert serving[SPARK]["answer_contract"] == spark.answer_contract == "json"
    assert "OpenRouter lists one endpoint, Meta's own" in spark.notes
    assert "Meta rejects forced tool choices" in spark.notes
    assert "reasons at the provider default" in spark.notes
    # "PolicyBench keeps the same exclusions", and the sentences after it: the
    # references and exclusions are release 20261013's, and every earlier
    # model keeps its exact rate and bounded score.
    assert _read_csv(_in(root, REFERENCES_PATH)) == _read_csv(
        _in(then_root, REFERENCES_PATH)
    )
    assert _excluded_at(root) == _excluded_at(then_root)
    then_stats = {
        row["model"]: row
        for row in _payload_at(then_root)["modelStats"]
        if row["condition"] == "no_tools"
    }
    for row in board:
        if row["model"] in then_stats:
            assert row["exact"] == then_stats[row["model"]]["exact"], row["model"]
            assert row["score"] == then_stats[row["model"]]["score"], row["model"]
    # The publication check: the newest release gives 2.41.0's value for all
    # 1,984 outputs.
    # The latest check, the one sweep_timing.json records.
    timing = _load_json(PUBLICATION_CHECK / "sweep_timing.json")
    check = _read_csv(ROOT / timing["publication_check"]["output"])
    assert timing["publication_check"]["engine"] == facts["checkedEngine"]
    assert len(check) == facts["totalOutputs"]
    assert all(row["same"] == "True" and float(row["delta"]) == 0.0 for row in check)
    assert {(row["reference_engine"], row["engine"]) for row in check} == {
        (facts["engineVersion"], facts["checkedEngine"])
    }
    assert facts["scoredOutputs"] == facts["totalOutputs"] - r.excluded_output_count
    # Links resolve to committed paths.
    for entry in note["data"]:
        href = entry["href"]
        prefix = "https://github.com/PolicyEngine/policybench/blob/main/"
        if href.startswith(prefix):
            assert (ROOT / href.removeprefix(prefix)).exists(), href


AGOV_NOTE = "2026-10-19-america-gov-scores-level-with-gpt-5-5"
AGOV_ROWS_PATH = ROOT / "notes/data/america_gov_20261019.csv"


def _america_gov():
    sys.path.insert(0, str(ROOT / "scripts"))
    import america_gov_note

    return america_gov_note


def _at_release_20261014(monkeypatch, module) -> dict:
    """Release 20261014's payload, with the note script ``module`` reading that
    release's run directory (its references, exclusions and scenarios) at its
    commit: the October 19 and 20 notes' facts were computed on it."""
    root = _release_root(RELEASE_20261014)
    monkeypatch.setattr(module, "RUN_DIR", _in(root, RUN_DIR))
    return _payload_at(root)


def test_america_gov_note_facts(monkeypatch) -> None:
    """The America.gov note's facts recompute from its committed replies and
    release 20261014: the board's scoring of the first and retried views, the
    refusals, and the outputs whose v1 definitions name PolicyEngine."""
    agov = _america_gov()
    note = _note(AGOV_NOTE)
    assert note["release"] == RELEASE_20261014
    payload = _at_release_20261014(monkeypatch, agov)
    meta = _load_json(agov.META_PATH)
    assert meta["release"] == note["release"]
    assert hashlib.sha256(AGOV_ROWS_PATH.read_bytes()).hexdigest() == meta["sha256"]
    rows = agov.load_rows()
    assert len(rows) == meta["rows"]
    ref, _ = agov.references()
    global_weights = payload["globalWeights"]["household"]
    weights = agov.weights(ref, global_weights)
    replies = agov.view(rows, payload, meta, retried=True)
    missing = {key: value for key, value in ref.items() if replies.get(key) is None}
    # The row-repair bound: every unanswered output answered right. Its exact
    # score is the board's score, in rationals.
    best = replies | missing
    share = agov.rational_share(best, ref, agov.rational_weights(ref, global_weights))
    assert float(100 * share) == pytest.approx(agov.weighted_exact(best, ref, weights))
    # "At most": on or above the exact score, by less than a tenth of a point.
    bound = Fraction(str(note["facts"]["rowRepairMaxRate"])) / 100
    assert bound - Fraction(1, 1000) < share <= bound
    assert agov.facts(payload, rows, meta) == note["facts"]


def test_america_gov_rate_bound_keeps_an_exact_tenth() -> None:
    """The row-repair bound rounds up from the exact score, so a score exactly on
    a tenth of a point keeps that tenth. One household with two outputs weighted
    8.082 and 0.918, only the first right, scores 8.082 / 9 = 89.8% exactly; its
    float score reads 89.80000000000001, which a float ceiling turns into 89.9."""
    agov = _america_gov()
    ref = {("scenario_000", "snap"): 1200.0, ("scenario_000", "ssi"): 600.0}
    preds = {("scenario_000", "snap"): 1200.0, ("scenario_000", "ssi"): 0.0}
    global_weights = {"snap": 8.082, "ssi": 0.918}
    weights = agov.rational_weights(ref, global_weights)
    assert agov.rational_share(preds, ref, weights) == Fraction(898, 1000)
    assert agov.rate_upper_bound(preds, ref, global_weights) == 89.8
    # A second household, all right, counts equally: (0.898 + 1) / 2 = 94.9%.
    ref[("scenario_001", "snap")] = 300.0
    preds[("scenario_001", "snap")] = 300.0
    assert agov.rate_upper_bound(preds, ref, global_weights) == 94.9


def test_america_gov_rate_bound_rounds_up_above_a_tenth() -> None:
    """A score just above a tenth of a point takes the next tenth: weights 8.0821
    and 0.9179 give 8.0821 / 9 = 89.80111...%, so the bound reads 89.9."""
    agov = _america_gov()
    ref = {("scenario_000", "snap"): 1200.0, ("scenario_000", "ssi"): 600.0}
    preds = {("scenario_000", "snap"): 1200.0, ("scenario_000", "ssi"): 0.0}
    global_weights = {"snap": 8.0821, "ssi": 0.9179}
    weights = agov.rational_weights(ref, global_weights)
    assert agov.rational_share(preds, ref, weights) == Fraction(80821, 90000)
    assert agov.rate_upper_bound(preds, ref, global_weights) == 89.9


def test_america_gov_split_units_partition_the_prompt() -> None:
    """Each over-limit prompt went in as two halves that ask for its requested
    outputs exactly once, in order."""
    agov = _america_gov()
    meta = _load_json(agov.META_PATH)
    payload = _payload_at(_release_root(RELEASE_20261014))
    assert len(meta["split_units"]) == 6
    for sid, halves in meta["split_units"].items():
        prompt = payload["scenarios"][sid]["prompt"]["json"]
        assert len(prompt) > meta["message_limit_characters"]
        assert halves["a"] + halves["b"] == agov.requested(prompt)


def test_america_gov_note_quotes_are_verbatim() -> None:
    """The note's quote of America.gov's refusal to the Virginia household
    (scenario_119) is its first reply, verbatim. (test_america_gov_note_predicates
    checks its terms quote, and the how-it-works page behind its opening,
    against the data's metadata.)"""
    agov = _america_gov()
    note = _note(AGOV_NOTE)
    text = " ".join(note["paragraphs"])
    refusal = (
        "I cannot estimate or calculate federal or state tax, credit, payroll, "
        "or benefit amounts"
    )
    assert refusal in text
    first = [
        r
        for r in agov.load_rows()
        if r["unit"] == "scenario_119" and r["attempt"] == "1"
    ]
    assert len(first) == 1 and first[0]["outcome"] == "refused"
    assert first[0]["refusal_text"].startswith(refusal)


def test_america_gov_note_predicates(monkeypatch) -> None:
    """The America.gov note's claims beyond its numeric facts: who leads, the
    households it describes and America.gov's answers for them, the heaviest
    output, the over-limit prompts, the repeated refusals, and the America.gov
    pages behind its opening and its terms quote, as the data's metadata records
    them (fetched 2026-10-19)."""
    agov = _america_gov()
    note = _note(AGOV_NOTE)
    text = " ".join(note["paragraphs"])
    payload = _at_release_20261014(monkeypatch, agov)
    meta = _load_json(agov.META_PATH)
    ref, _ = agov.references()
    board = [r for r in payload["modelStats"] if r["condition"] == "no_tools"]

    # The note's ranks set America.gov against each board model's score as
    # the script computes it, which must match the score the release publishes.
    w = agov.weights(ref.keys(), payload["globalWeights"]["household"])
    computed = {
        model: agov.weighted_exact(predictions, ref, w)
        for model, predictions in agov.board_predictions(payload).items()
    }
    published = {r["model"]: r["exact"] for r in board}
    assert computed.keys() == published.keys()
    for model, score in computed.items():
        assert abs(score - published[model]) < 1e-9, model

    # "GPT-6 Sol leads".
    assert max(board, key=lambda r: r["exact"])["model"] == "gpt-6-sol"
    # "GPT-5.5, which OpenAI released in April, matches that score".
    from policybench.paper_results import MODEL_RELEASE_DATES

    assert MODEL_RELEASE_DATES["gpt-5.5"].startswith("2026-04-")
    facts = note["facts"]
    gpt55 = next(r for r in board if r["model"] == "gpt-5.5")
    assert round(gpt55["exact"], 1) == facts["agovExact"]
    # "falls between GPT-5.5 and GPT-6 Sol".
    assert facts["gpt55FedTaxRate"] < facts["fedTaxRate"] < facts["solFedTaxRate"]
    assert facts["gpt55StateTaxRate"] < facts["stateTaxRate"] < facts["solStateTaxRate"]
    # "It trails both on SNAP amounts and Medicaid eligibility".
    for name in ("Snap", "Medicaid"):
        rate = facts[f"{name.lower()}Rate"]
        assert rate < min(facts[f"gpt55{name}Rate"], facts[f"sol{name}Rate"])
    # "leads GPT-5.5 on two of those four outputs and trails it by at most 1.3
    # points on the others": each output's gap on the answers each gave.
    assert (
        "leads GPT-5.5 on {peLeads:words} of those {peOutputs:words} outputs and "
        "trails it by at most {peMaxGap} points on the others" in text
    )
    retried = agov.view(agov.load_rows(), payload, meta, retried=True)
    gpt55_predictions = agov.board_predictions(payload)["gpt-5.5"]
    gaps = [
        agov.group_rate(gpt55_predictions, ref, g, answered_only=True)
        - agov.group_rate(retried, ref, g, answered_only=True)
        for g in agov.POLICYENGINE_GROUPS
    ]
    assert len(gaps) == facts["peOutputs"]
    assert all(gap != 0 for gap in gaps)
    trailing = [gap for gap in gaps if gap > 0]
    assert len(gaps) - len(trailing) == facts["peLeads"]
    assert 0 < facts["peLeads"] < facts["peOutputs"]
    assert max(trailing) <= float(facts["peMaxGap"]) < max(trailing) + 0.1
    # The note quotes the board's prompts, and every prompt carries both phrases.
    for phrase in ("under PolicyEngine rules", "whether PolicyEngine returns"):
        assert f'"{phrase}' in text
        assert all(phrase in s["prompt"]["json"] for s in payload["scenarios"].values())
    # The note compares America.gov with models it names, each at its own rate.
    assert "median" not in text
    # "which PolicyBench weights most heavily".
    weights = payload["globalWeights"]["household"]
    assert max(weights, key=weights.get) == "person_medicaid_eligible"

    # The households the note describes.
    def household(sid: str) -> tuple:
        s = payload["scenarios"][sid]
        return s["state"], s["numAdults"], s["numChildren"]

    assert household("scenario_119") == ("VA", 1, 2)  # a single parent of two
    assert household("scenario_072") == ("MI", 2, 0)  # a couple
    assert household("scenario_004") == ("NY", 2, 0)  # a couple
    assert ref[("scenario_072", "snap")] == 0
    for adult in ("head", "spouse"):
        assert ref[("scenario_004", f"{adult}_medicaid_eligible")] == 0
        # "It called both adults in a New York couple eligible".
        assert retried[("scenario_004", f"{adult}_medicaid_eligible")] == 1

    # "PolicyEngine and 49 of the 50 models give $0" / "find neither eligible":
    # exactly 0.
    def exact_zeros(sid: str, variable: str) -> int:
        rows = payload["scenarioPredictions"][sid][variable].values()
        return sum(r.get("parsed") and r.get("prediction") == 0 for r in rows)

    assert exact_zeros("scenario_072", "snap") == note["facts"]["snap072Models"]
    for adult in ("head", "spouse"):
        assert (
            exact_zeros("scenario_004", f"{adult}_medicaid_eligible")
            == note["facts"]["medicaid004Models"]
        )
    # Both counts render as 49 on this run, so only the raw text shows which
    # sentence takes which.
    assert "PolicyEngine and {snap072Models} of the {nModels} models give $0" in text
    assert "PolicyEngine and {medicaid004Models} models find neither eligible" in text

    # "Six prompts run past the 8,000 characters": exactly these six.
    limit = meta["message_limit_characters"]
    over = sorted(
        sid
        for sid, s in payload["scenarios"].items()
        if len(s["prompt"]["json"]) > limit
    )
    assert over == sorted(meta["split_units"])

    # "repeated its refusal word for word on the other three": the three units
    # refused at every attempt.
    by_unit = agov.units(agov.load_rows())
    refused_every_time = [
        u
        for u, attempts in by_unit.items()
        if len(attempts) == 3 and all(not agov.answered(attempts[a]) for a in attempts)
    ]
    assert len(refused_every_time) == note["facts"]["refusedThrice"]
    for unit in refused_every_time:
        texts = {by_unit[unit][a][0]["refusal_text"] for a in (1, 2, 3)}
        assert len(texts) == 1
    # "answered two of those prompts in full ... on the other three": the units
    # answered on a retry and the units refused every time make up the first
    # refusals.
    answered_on_retry = [
        u
        for u, attempts in by_unit.items()
        if not agov.answered(attempts[1])
        and any(agov.answered(attempts[a]) for a in attempts if a > 1)
    ]
    assert len(answered_on_retry) == facts["answeredOnRetry"]
    assert len(answered_on_retry) + len(refused_every_time) == facts["firstRefusals"]
    # answeredOnRetry, peRefusals and peLeads all render as "two" on this run, so
    # only the raw text shows which fact paragraph 2 counts.
    assert (
        "answered {answeredOnRetry:words} of those prompts in full and repeated "
        "its refusal word for word on the other {refusedThrice:words}" in text
    )

    # "At least two ... cited PolicyEngine": two complete refusals do; the one
    # refusal cut off in capture does not in the text that was kept.
    truncated = set(meta["truncated_refusals"])
    first_refusals = [u for u, a in by_unit.items() if not agov.answered(a[1])]
    citing = [
        u for u in first_refusals if "PolicyEngine" in by_unit[u][1][0]["refusal_text"]
    ]
    assert len(citing) == note["facts"]["peRefusals"]
    # "At least two of America.gov's five refusals": P4 counts refused chats, so
    # it takes firstRefusals, not firstRefusalHouseholds, and peRefusals, not
    # answeredOnRetry or peLeads.
    assert (
        "At least {peRefusals:words} of America.gov's {firstRefusals:words} refusals"
        in text
    )
    # "refused prompts for five households": a split prompt's two halves
    # count once.
    assert "refused prompts for {firstRefusalHouseholds:words} households" in text
    assert len({u[:12] for u in first_refusals}) == facts["firstRefusalHouseholds"]
    assert truncated <= set(first_refusals) and not truncated & set(citing)

    # America.gov's own words. The opening attributes how it answers to its
    # how-it-works page, and the last paragraph quotes its terms.
    quotes = meta["site_quotes"]
    assert (
        "which says it answers questions with AI and information from "
        "government websites" in text
    )
    assert quotes["how_it_works"]["quote"] == (
        "Super Intelligence (SI) to find and explain information from official "
        "government sources"
    )
    assert "can be incomplete or wrong" in text
    assert quotes["terms"]["quote"].endswith("They can be incomplete or wrong")
    assert f"{limit:,} characters" in quotes["message_limit"]["quote"]

    # The data links resolve to files in this repository.
    prefix = "https://github.com/PolicyEngine/policybench/blob/main/"
    for link in note["data"]:
        if link["href"].startswith(prefix):
            assert (ROOT / link["href"][len(prefix) :]).exists(), link["href"]


TOOL_NOTE = "2026-10-20-given-a-policyengine-tool-three-models-score-above-99"


def _tool_pilot():
    sys.path.insert(0, str(ROOT / "scripts"))
    import tool_pilot_note

    return tool_pilot_note


def test_tool_pilot_note_facts(monkeypatch) -> None:
    """The tool-pilot note's facts recompute from its committed rows and
    release 20261014: both arms scored the board's way, the nonzero amounts, the
    remaining misses, costs, and the prompt labels a model can turn into the
    household input's name by lowercasing them and replacing spaces with
    underscores."""
    tool = _tool_pilot()
    note = _note(TOOL_NOTE)
    assert note["release"] == RELEASE_20261014
    payload = _at_release_20261014(monkeypatch, tool)
    meta = _load_json(tool.META_PATH)
    assert meta["release"] == note["release"]
    for path in (tool.ROWS_PATH, tool.HOUSEHOLDS_PATH, tool.MISSES_PATH):
        recorded = meta["files"][path.name]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == recorded["sha256"]
        with path.open(encoding="utf-8", newline="") as source:
            assert sum(1 for _ in csv.DictReader(source)) == recorded["rows"]
    assert tool.facts(payload) == note["facts"]
    excluded_labels = {"state", "tax year", "age", "gross wages and salaries"}
    prompt_labels = Counter()
    for scenario in payload["scenarios"].values():
        household = scenario["prompt"]["json"].split("Household:", 1)[1]
        household = household.split(
            "Provide the following policy quantities for this household:", 1
        )[0]
        prompt_labels.update(
            line[2:].partition(":")[0]
            for line in household.splitlines()
            if line.startswith("- ")
        )
    stated_facts = sum(
        count for label, count in prompt_labels.items() if label not in excluded_labels
    )
    assert stated_facts == note["facts"]["statedFacts"]


def test_tool_pilot_note_predicates(monkeypatch) -> None:
    """The tool-pilot note's claims beyond its numbers, on release 20261014."""
    tool = _tool_pilot()
    note = _note(TOOL_NOTE)
    payload = _at_release_20261014(monkeypatch, tool)
    ref = tool.references()
    board = [r for r in payload["modelStats"] if r["condition"] == "no_tools"]
    # "GPT-6 Sol, which leads the board".
    assert max(board, key=lambda r: r["exact"])["model"] == "gpt-6-sol"
    facts = note["facts"]
    by_model = {r["model"]: r for r in board}
    for model, short in (
        ("gpt-6-sol", "sol"),
        ("claude-opus-5.5", "opus"),
        ("gemini-4-argon", "argon"),
    ):
        # The no-tool scores are the board's published ones.
        assert facts[f"{short}BoardExact"] == _display_one_decimal(
            by_model[model]["exact"]
        )
        # The title's "above 99%", and "All three models cost more with the tool".
        assert facts[f"{short}ToolExact"] > 99
        assert float(facts[f"{short}ToolCost"]) > float(facts[f"{short}BoardCost"])
    rows = tool._read(tool.ROWS_PATH)
    misses = tool._read(tool.MISSES_PATH)
    for model in tool.RUNS:
        # Every scored output has a tool answer, and the misses file lists exactly
        # the scored outputs the tool arm got wrong.
        answers = tool.tool_predictions(rows, model)
        assert set(answers) <= set(ref) and len(answers) == len(ref)
        wrong = {k for k in ref if not tool.hit(ref, k, answers.get(k))}
        assert wrong == {
            (r["scenario_id"], r["variable"]) for r in misses if r["model"] == model
        }
        # "Most of the answers the models fix with the tool concern nonzero
        # dollar amounts."
        fixed, fixed_nonzero = tool.fixes(payload, model)
        assert fixed_nonzero > fixed / 2
    # "Only GPT-6 Sol turned right answers wrong, two of them."
    assert tool.right_to_wrong("gpt-6-sol") == note["facts"]["solFlips"] > 0
    assert tool.right_to_wrong("claude-opus-5.5") == 0
    assert tool.right_to_wrong("gemini-4-argon") == 0
    # Every remaining miss is one of the three kinds the note names.
    assert {r["kind"] for r in misses} <= set(tool.MISS_KINDS.values())
    # "PolicyBench shares the blame for two through its prompt labels": each
    # named label is in that household's prompt.
    text = " ".join(note["paragraphs"])
    labelled = [r for r in misses if r["prompt_label_note"]]
    assert len(labelled) == note["facts"]["labelMisses"]
    for r, label in zip(
        sorted(labelled, key=lambda r: r["model"]),
        ("employer sponsored insurance premiums", "disability benefits"),
    ):
        assert f'"{label}"' in text and f'"{label}"' in r["prompt_label_note"]
        prompt = payload["scenarios"][r["scenario_id"]]["prompt"]["json"]
        assert f"- {label}:" in prompt
    # "all eight calculation turns PolicyBench allows in the pilot" is the
    # runner's cap.
    sys.path.insert(0, str(ROOT / "scripts"))
    import tool_pilot_argon

    meta = _load_json(tool.META_PATH)
    assert (
        tool_pilot_argon.TOOL_TURN_CAP == meta["turn_cap"] == note["facts"]["turnCap"]
    )
    # "a model that describes a household exactly as PolicyBench does for the
    # reference gets the reference's answer": the recorded oracle check through
    # the tool path.
    oracle = {o["engine"]: o for o in meta["oracle"]}["reference_engine"]
    assert (
        oracle["reproduced_through_tool_path"] == oracle["scored_outputs"] == len(ref)
    )
    # The data links resolve to files in this repository.
    prefix = "https://github.com/PolicyEngine/policybench/blob/main/"
    for link in note["data"]:
        if link["href"].startswith(prefix):
            assert (ROOT / link["href"][len(prefix) :]).exists(), link["href"]


def test_no_board_model_declined_a_household_over_policyengine() -> None:
    """The America.gov note says no board model declined a household on PolicyEngine
    grounds. No board model left a household fully unanswered with text in its
    response, so none declined one on any ground; the households some models left
    fully unanswered hold no response text at all."""
    agov = _america_gov()
    note = _note(AGOV_NOTE)
    # The board the note describes: release 20261014's.
    predictions = _in(_release_root(RELEASE_20261014), PREDICTIONS_PATH)
    declined_in_words, no_text = agov.board_declined_households(predictions)
    assert declined_in_words == []
    assert no_text  # the check reaches the fully unanswered households
    text = " ".join(note["paragraphs"])
    assert "no model on the board declined a household on that ground" in text


def test_methodology_quotes_the_policyengine_named_definitions() -> None:
    """The methodology card quotes the US output definitions that name
    PolicyEngine; it must change when they do."""
    specs = _load_json(ROOT / "policybench/benchmark_specs.json")
    us_prompts = [
        output["prompt"]
        for output in specs["specs"]["policybench"]["countries"]["us"]
        if "prompt" in output
    ]
    naming = [p for p in us_prompts if "PolicyEngine" in p]
    assert len(naming) == 4
    assert sum("under PolicyEngine rules" in p for p in naming) == 2
    assert sum("PolicyEngine returns" in p for p in naming) == 2
    methodology = " ".join(
        (ROOT / "app/src/components/Methodology.tsx").read_text().split()
    )
    assert "Four output definitions in the current US prompts name" in methodology
    assert "&ldquo;under PolicyEngine rules,&rdquo;" in methodology
    assert "&ldquo;PolicyEngine returns&rdquo;" in methodology


# --- Release dashboard-data-20261027: GPT-6.1 Terra and the move to 2.60.0 ---

(TERRA_NOTE,) = sorted(
    path.stem for path in NOTES_DIR.glob("*-gpt-6-1-terra-joins-the-board.json")
)
TERRA = "gpt-6.1-terra"
TERRA_CHECK = ROOT / "reference_audit/2026-10-22-engine-upgrade/verification"
# The October 23 move's scored changes: one SNAP amount and three school-meal
# flags (reference_audit/2026-10-22-engine-upgrade/README.md).
TERRA_SNAP = ("scenario_031", "snap")
TERRA_MEALS = [
    ("scenario_028", "free_school_meals_eligible"),
    ("scenario_117", "free_school_meals_eligible"),
    ("scenario_123", "free_school_meals_eligible"),
]


def _exact_models(payload: dict, key: tuple[str, str]) -> set[str]:
    """The models whose answer the payload marks exact on output ``key``."""
    by_model = payload["scenarioPredictions"][key[0]][key[1]]
    return {model for model, entry in by_model.items() if entry.get("exact") == 100.0}


def _terra_sweep_timing() -> dict:
    """The publication record of the October 22 engine audit as release
    20261027 committed it: a later release's publication check rewrites the
    file in place."""
    return _git_json(
        RELEASE_20261027_COMMIT,
        (TERRA_CHECK / "sweep_timing.json").relative_to(ROOT).as_posix(),
    )


def _release_20261027_facts() -> dict:
    """The GPT-6.1 Terra release note's facts, recomputed from release
    20261027 and release 20261014 at their commits and the publication check
    release 20261027 committed."""
    r = _results_at(RELEASE_20261027)
    board = r.model_stats
    by_model = {row["model"]: row for row in board}
    ranks = {row["model"]: index + 1 for index, row in enumerate(board)}
    by_score = sorted(board, key=lambda row: row["score"], reverse=True)
    then_board = [
        row["model"]
        for row in _payload_at(_release_root(RELEASE_20261014))["modelStats"]
        if row["condition"] == "no_tools"
    ]
    then = _no_tools_exact(_payload_at(_release_root(RELEASE_20261014)))
    move = [by_model[model]["exact"] - exact for model, exact in then.items()]
    falls = [-delta for delta in move if delta < 0]
    rises = [delta for delta in move if delta > 0]
    (snap,) = [
        change
        for change in r.last_engine_upgrade.partition["scored_changes"]
        if (change["scenario_id"], change["variable"]) == TERRA_SNAP
    ]
    timing = _terra_sweep_timing()
    check = timing["publication_check"]
    # The check's engine was PyPI's newest when the release read PyPI; the
    # note dates that read, since newer releases follow within days.
    assert timing["pypi"]["newest_at_read"] == check["engine"]

    def one(value: float) -> float:
        return float(f"{value:.1f}")

    def cost(model: str) -> str:
        return f"{by_model[model]['costUsd']:.2f}"

    return {
        "snapshotDate": r.manifest["snapshot_date"],
        "nModels": len(board),
        "terraExact": one(by_model[TERRA]["exact"]),
        "terraRank": ranks[TERRA],
        "solExact": one(by_model["gpt-6-sol"]["exact"]),
        "opusExact": one(by_model["claude-opus-5.5"]["exact"]),
        "sol56Exact": one(by_model["gpt-5.6-sol"]["exact"]),
        "terraBoundedRank": [row["model"] for row in by_score].index(TERRA) + 1,
        "sol61Exact": one(by_model["gpt-6.1-sol"]["exact"]),
        "sol61Rank": ranks["gpt-6.1-sol"],
        "households": len(r.dashboard["scenarioPredictions"]),
        "terraCost": cost(TERRA),
        "sol61Cost": cost("gpt-6.1-sol"),
        "solCost": cost("gpt-6-sol"),
        "terra56Exact": one(by_model["gpt-5.6-terra"]["exact"]),
        "terra56Rank": ranks["gpt-5.6-terra"],
        "terra56Cost": cost("gpt-5.6-terra"),
        "previousEngine": r.previous_policyengine_us_version,
        "engineVersion": r.policyengine_us_version,
        "changed": r.engine_upgrade_scored_change_count,
        "snapMonthly": round(snap["regenerated"] / 12),
        "snap031": round(snap["regenerated"]),
        "scoredOutputs": int(r.scored_outputs_per_model_fmt.replace(",", "")),
        "totalOutputs": int(r.total_outputs_per_model_fmt.replace(",", "")),
        "checkedOn": timing["pypi"]["read_at_utc"][:10],
        "checkedEngine": check["engine"],
        "excludedMoved": len(check["excluded_differ"]),
        "incumbents": len(then),
        "fallers": len(falls),
        "fallMin": round(min(falls), 2),
        "fallMax": round(max(falls), 2),
        "risers": len(rises),
        "rise": round(max(rises), 2),
        "snapMatch": len(_exact_models(r.dashboard, TERRA_SNAP)),
        "sonnetThen": then_board.index("claude-sonnet-5.5") + 1,
        "sonnetNow": ranks["claude-sonnet-5.5"],
    }


def test_release_20261027_note() -> None:
    """The GPT-6.1 Terra release note's facts are release 20261027's,
    recomputed at its commit."""
    note = _note(TERRA_NOTE)
    facts = note["facts"]
    # Release 20261111 superseded the note's release.
    assert _frozen_release() != RELEASE_20261027
    assert note["release"] == RELEASE_20261027
    # The public board gained Terra on publication, after the snapshot's date.
    assert note["boardSnapshot"] == facts["snapshotDate"] < note["date"]
    assert note["slug"].startswith(note["date"])
    assert facts["engineVersion"] in note["title"]
    assert f"#{facts['terraRank']}" in note["title"]
    assert facts == _release_20261027_facts()


def test_release_20261027_note_claims() -> None:
    """What the GPT-6.1 Terra release note's sentences claim holds on release
    20261027 and release 20261014 at their commits, the October 23 move's
    sidecar revision, the publication check release 20261027 committed and
    the model cards."""
    from policybench.config import GPT_RESPONSES_MODELS, PRICE_OVERRIDES_PER_1M
    from policybench.model_cards import card_for
    from policybench.paper_results import MODEL_RELEASE_DATES

    note = _note(TERRA_NOTE)
    facts = note["facts"]
    text = " ".join(note["paragraphs"])
    root = _release_root(RELEASE_20261027)
    r = _results_at(RELEASE_20261027)
    board = r.model_stats
    names = [row["model"] for row in board]
    exact = {row["model"]: row["exact"] for row in board}
    then_root = _release_root(RELEASE_20261014)
    then = _no_tools_exact(_payload_at(then_root))
    then_names = sorted(then, key=then.get, reverse=True)
    # One new row on the previous board, released the day before the snapshot.
    assert set(names) == set(then) | {TERRA}
    assert facts["nModels"] == len(then) + 1 == facts["incumbents"] + 1
    released = date.fromisoformat(MODEL_RELEASE_DATES[TERRA])
    assert (date.fromisoformat(note["boardSnapshot"]) - released).days == 1
    assert MODEL_RELEASE_DATES["gpt-6.1-sol"] == "2026-09-29"
    # "Only GPT-6 Sol and Claude Opus 5.5 score higher", and GPT-5.6 Sol, at
    # the same rounded rate, trails by less than a tenth of a point.
    assert names[:4] == ["gpt-6-sol", "claude-opus-5.5", TERRA, "gpt-5.6-sol"]
    assert facts["sol56Exact"] == facts["terraExact"]
    assert 0 < exact[TERRA] - exact["gpt-5.6-sol"] < 0.1
    # GPT-5.6 Terra is the only other Terra row.
    assert [m for m in names if "terra" in m] == [TERRA, "gpt-5.6-terra"]
    # Run as GPT-6.1 Sol is: the Responses API, the forced tool, the
    # provider's default reasoning; reasoning on every household.
    serving = _load_json(_in(root, SNAPSHOT_DIR / "model_serving_config.json"))[
        "models"
    ]
    for model in (TERRA, "gpt-6.1-sol"):
        card = card_for(serving[model]["provider_id"])
        assert model in GPT_RESPONSES_MODELS
        assert serving[model]["answer_contract"] == card.answer_contract == "tool"
        assert "on the Responses API with provider-default reasoning" in card.notes
    assert _board_reasoning_households(TERRA, root) == facts["households"] == 100
    assert PRICE_OVERRIDES_PER_1M[TERRA]["input"] == 1.0
    assert PRICE_OVERRIDES_PER_1M[TERRA]["output"] == 5.0
    # The October 23 move: begun on the newest release, four scored changes
    # and nothing else; each change rests on law published before the freeze.
    last = r.last_engine_upgrade
    assert last.date == r.engine_upgrade_date == "2026-10-23"
    timing = _terra_sweep_timing()
    assert timing["reference_sweep"]["engine"] == facts["engineVersion"]
    assert timing["reference_sweep"]["first_output_at_utc"].startswith("2026-10-23")
    assert (
        "law published before the 2026-07-03 reference freeze"
        in (last.revision["rule"])
    )
    changes = {
        (change["scenario_id"], change["variable"]): change
        for change in last.partition["scored_changes"]
    }
    assert set(changes) == {TERRA_SNAP, *TERRA_MEALS}
    assert r.engine_upgrade_within_tolerance_count == 0
    assert r.engine_upgrade_new_exclusion_count == 0
    assert r.engine_upgrade_restored_count == 0
    # The Californian: elderly, living alone, $0 before, the $24 minimum now.
    snap = changes[TERRA_SNAP]
    assert (snap["previous"], snap["regenerated"]) == (0.0, 288.0)
    assert "this one-person household, an elderly member" in snap["basis"]
    assert "receives $24 a month (snap_min_allotment)" in snap["basis"]
    assert "applied the net income test to MCE households" in snap["basis"]
    assert "policyengine-us#10036" in snap["basis"]
    # The three households: two in Pennsylvania, one in Arkansas; lunch in the
    # paid tier, a free breakfast now; the laws' conditions not modeled.
    states = []
    for key in TERRA_MEALS:
        change = changes[key]
        assert (change["previous"], change["regenerated"]) == (0.0, 1.0)
        assert "lunch stays in the paid tier" in change["basis"]
        assert "policyengine-us#10238" in change["basis"]
        states.append(change["basis"].split(" Act ")[0])
        if states[-1] == "Pennsylvania":
            assert "reimbursed to the extent funds are available" in change["basis"]
            assert "without the funding condition" in change["basis"]
        else:
            assert "upon request" in change["basis"]
            assert "without the request condition" in change["basis"]
    assert sorted(states) == ["Arkansas", "Pennsylvania", "Pennsylvania"]
    # "PolicyBench excludes no new output and returns no excluded output to
    # scoring."
    assert _excluded_at(root) == _excluded_at(then_root)
    assert facts["scoredOutputs"] == facts["totalOutputs"] - r.excluded_output_count
    # The publication check: every scored output the same, one excluded moved.
    check = timing["publication_check"]
    rows = _read_csv(ROOT / check["output"])
    assert len(rows) == facts["totalOutputs"] == check["outputs"]
    assert check["scored_same"] == check["scored_outputs"] == facts["scoredOutputs"]
    assert check["scored_differ"] == []
    assert {(row["reference_engine"], row["engine"]) for row in rows} == {
        (facts["engineVersion"], facts["checkedEngine"])
    }
    excluded = _excluded_at(root)
    moved = {
        (row["scenario_id"], row["variable"]) for row in rows if row["same"] != "True"
    }
    assert len(moved) == facts["excludedMoved"] and moved <= excluded
    # The earlier models: the three that rise are the three that give the
    # Californian's new SNAP, and no model is exact on any school-meal flag.
    rises = {m for m, e in then.items() if exact[m] > e}
    assert len({round(exact[m] - then[m], 2) for m in rises}) == 1
    assert rises == _exact_models(r.dashboard, TERRA_SNAP)
    assert rises == {"gpt-5.5", "gpt-6-astra", "gpt-6.1-sol"}
    assert all(not _exact_models(r.dashboard, key) for key in TERRA_MEALS)
    assert TERRA not in _exact_models(r.dashboard, TERRA_SNAP)
    assert facts["fallers"] + facts["risers"] == facts["incumbents"]
    assert 0 < facts["fallMin"] <= facts["fallMax"]
    # Claude Sonnet 5.5 falls behind GPT-6.1 Terra and GPT-6 Astra.
    assert then_names.index("claude-sonnet-5.5") < then_names.index("gpt-6-astra")
    assert names.index(TERRA) < names.index("gpt-6-astra")
    assert names.index("gpt-6-astra") + 1 == names.index("claude-sonnet-5.5")
    assert "GPT-5.5, GPT-6 Astra and GPT-6.1 Sol, the three that rise" in text
    # Links resolve to committed paths.
    for entry in note["data"]:
        href = entry["href"]
        for prefix in (
            "https://github.com/PolicyEngine/policybench/blob/main/",
            "https://github.com/PolicyEngine/policybench/tree/main/",
        ):
            if href.startswith(prefix):
                assert (ROOT / href.removeprefix(prefix)).exists(), href


# --- Release dashboard-data-20261111: Claude Fable 5.2 and the d2180 exclusion --

(FABLE52_NOTE,) = sorted(
    path.stem for path in NOTES_DIR.glob("*-claude-fable-5-2-joins-the-board.json")
)
FABLE52 = "claude-fable-5.2"
RELEASE_20261111 = "dashboard-data-20261111"
FABLE52_DOCS = ROOT / "docs/fable52"
# The output Max's ruling d2180 (2026-11-01) takes out of scoring
# (docs/fable52/proposed_exclusions.json).
FABLE52_RULED = ("scenario_122", "state_refundable_credits")
# The 2026-11-11 triage decisions (docs/fable52/spec.json): the reference the
# judge flagged, which the decision affirms, and the two cases where the judge
# gave rows the class of a reference that rests on later law.
FABLE52_AFFIRMED = ("scenario_100", "state_refundable_credits")
FABLE52_LATER_LAW = [
    ("scenario_039", FEDERAL_INCOME_TAX),
    ("scenario_101", FEDERAL_INCOME_TAX),
]
# The Claude rows the note names beside the new one.
FABLE52_PEERS = ("claude-fable-5.1", "claude-opus-5.5", "claude-sonnet-5.5")


@cache
def _fable52_households():
    """Claude Fable 5.2's usage by household in release 20261111's frozen
    predictions: live calls, and the completion tokens, reasoning tokens and
    seconds of those calls together (each row carries its share of the
    household's), and the span from the first request's start to the last
    one's end."""
    import pandas as pd

    root = _release_root(RELEASE_20261111)
    predictions = pd.read_csv(
        _in(root, PREDICTIONS_PATH),
        usecols=[
            "model",
            "scenario_id",
            "live_calls",
            "completion_tokens",
            "reasoning_tokens",
            "elapsed_seconds",
            "request_started_at",
            "request_completed_at",
        ],
    )
    rows = predictions[predictions["model"] == FABLE52]
    return rows.groupby("scenario_id").agg(
        live_calls=("live_calls", "max"),
        completion_tokens=("completion_tokens", "sum"),
        reasoning_tokens=("reasoning_tokens", "sum"),
        elapsed_seconds=("elapsed_seconds", "sum"),
        started=("request_started_at", "min"),
        completed=("request_completed_at", "max"),
    )


def _fable52_rejudged() -> set[str]:
    """The cases this release re-judged (docs/fable52/judge_provenance.json)."""
    provenance = _load_json(FABLE52_DOCS / "judge_provenance.json")
    return {verdict["case_id"] for verdict in provenance["verdicts"]}


def _git_show_at(commit: str, rel_path: Path) -> bytes:
    import subprocess

    shown = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{commit}:{rel_path.as_posix()}"],
        capture_output=True,
    )
    assert shown.returncode == 0, shown.stderr.decode()
    return shown.stdout


def _fable52_flagged() -> list[dict]:
    """The committed decisions on re-judged cases whose verdict in release
    20261111 flags the reference as suspect: the entry records the flag and
    names no earlier judge run as its source (the record's date conventions)."""
    rejudged = _fable52_rejudged()
    adjudications = json.loads(
        _git_show_at(RELEASE_20261111_COMMIT, ADJUDICATIONS_PATH.relative_to(ROOT))
    )
    return [
        entry
        for entry in adjudications["adjudications"]
        if "__".join((entry["country"], *_key_of(entry))) in rejudged
        and entry["judge_reference_suspect"]
        and not entry.get("judge_reference_suspect_source")
    ]


def _fable52_later_law_models(entry: dict) -> list[str]:
    """The models whose rows the judge classed reference_later_law, as the
    triage decision's reasoning lists them."""
    listed = re.search(r"rows reference_later_law \(([^)]*)\)", entry["reasoning"])
    assert listed is not None
    return re.split(r", | and ", listed.group(1))


# The audit of the car-loan interest the prompts list (2026-11-11).
FABLE52_CAR_LOAN = ROOT / "reference_audit/2026-11-11-car-loan-interest"
# The households that took two calls, per call, from the run's request log.
FABLE52_ESCALATED = FABLE52_DOCS / "escalated_calls.json"
# The matched-effort sensitivity (2026-11-12) and its four comparisons, in the
# sensitivity note's order, by the note's fact prefix.
FABLE52_EFFORT_NOTE = ROOT / "sensitivity/claude-effort-2026-11.md"
FABLE52_EFFORT = ROOT / "sensitivity/data/claude-effort-2026-11.json"
FABLE52_EFFORT_COMPARISONS = {
    "fableMedium": "fable_medium_vs_fable_board_high",
    "opusHigh": "opus_high_vs_opus_board_medium",
    "atMedium": "at_medium_fable_vs_opus",
    "atHigh": "at_high_fable_vs_opus",
}


def _fable52_effort_facts() -> dict[str, str]:
    """Each comparison's difference (first minus second, in points of answers
    right) as a size at one decimal, and its 95% interval signed at one
    decimal, as the sensitivity note renders them; and the day each board row
    and the two effort runs ran, from their first request to their last
    response."""
    effort = _load_json(FABLE52_EFFORT)
    comparisons = effort["comparisons"]
    facts = {}
    for prefix, name in FABLE52_EFFORT_COMPARISONS.items():
        comparison = comparisons[name]
        facts[f"{prefix}Diff"] = f"{abs(comparison['difference_points']):.1f}"
        facts[f"{prefix}Lo"] = f"{comparison['ci95_low_points']:+.1f}"
        facts[f"{prefix}Hi"] = f"{comparison['ci95_high_points']:+.1f}"

    def day(run: dict) -> str:
        (only,) = {run["first_request_utc"][:10], run["last_response_utc"][:10]}
        return only

    runs = effort["runs"]
    (effort_day,) = {day(run["sensitivity"]) for run in runs.values()}
    facts["opusBoardRunOn"] = day(runs["claude-opus-5.5-effort-high"]["board"])
    facts["fableBoardRunOn"] = day(runs["claude-fable-5.2-effort-medium"]["board"])
    facts["effortRunOn"] = effort_day
    return facts


def _fable52_wording_reads() -> dict[str, dict[str, int]]:
    """The findings tables of the release's wording review
    (docs/fable52/wording_review.md): each read's cells and its P1, P2 and P3
    counts, from the table's total row, which must equal the sum of its unit
    rows."""
    lines = (FABLE52_DOCS / "wording_review.md").read_text().splitlines()
    reads = {}
    for name, heading in (
        ("first", "First read (cells Claude Fable 5.2 answered wrong):"),
        ("second", "Second read (cells Claude Fable 5.2 answered right):"),
    ):
        rows = []
        for line in lines[lines.index(heading) + 1 :]:
            if not line.strip():
                if rows:
                    break
                continue
            rows.append(
                [cell.strip().strip("*") for cell in line.strip("| ").split("|")]
            )
        header, _, *units, total = rows
        assert header == ["Batch", "Cells", "P1", "P2", "P3"]
        assert total[0] == "Total"
        counts = dict(zip(header[1:], map(int, total[1:]), strict=True))
        assert [sum(int(unit[i]) for unit in units) for i in range(1, 5)] == list(
            counts.values()
        ), name
        reads[name] = counts
    return reads


# The wording review's tally of the open questions that state another value,
# by the direction scoring their cells against it would move Claude Fable
# 5.2's share.
FABLE52_TALLY = re.compile(
    r"Of the (\d+) with a stated other value, scoring their cells against that "
    r"value would raise its score in (\d+), lower it in (\d+) and leave it "
    r"unchanged in (\d+)\."
)
# The record's net sentence after that tally: the stated values applied
# together, then without the car-loan question.
FABLE52_NET = re.compile(
    r"Applied together, the (\d+) would raise its score; without car-loan "
    r"interest, the other (\d+) would lower it\."
)


def _fable52_open_question_tally() -> dict[str, int]:
    """The tally sentence of docs/fable52/wording_review.md, whose three
    directions must add up to its total, and the net sentence after it, which
    sets the car-loan question apart from the rest."""
    review = (FABLE52_DOCS / "wording_review.md").read_text()
    (tally,) = FABLE52_TALLY.findall(review)
    total, rise, fall, same = map(int, tally)
    assert rise + fall + same == total
    (net,) = FABLE52_NET.findall(review)
    together, others = map(int, net)
    # The net sentence speaks of the same questions, so it must follow the
    # tally within its paragraph.
    tally_match = FABLE52_TALLY.search(review)
    net_match = FABLE52_NET.search(review)
    assert tally_match.end() < net_match.start()
    assert "\n" not in review[tally_match.end() : net_match.start()]
    assert together == total
    assert others == total - 1
    return {
        "valuedQuestions": total,
        "valuedRaise": rise,
        "valuedLower": fall,
        "valuedSame": same,
        "valuedWithoutCarLoan": others,
    }


def _fable52_car_loan_matches() -> dict[str, dict[str, int]]:
    """Each model's answers on the car-loan audit's moved scored outputs that
    match the reference or the changed value (the audit's
    verification/model_matches.csv)."""
    rows = _read_csv(FABLE52_CAR_LOAN / "verification/model_matches.csv")
    return {
        row["model"]: {
            "reference": int(row["matches_reference"]),
            "changed": int(row["matches_alternative"]),
        }
        for row in rows
    }


@cache
def _fable52_shares_with_the_ruled_output_scored() -> dict[str, float]:
    """Every model's share of answers right on release 20261111's predictions
    with d2180's output still scored: the release's references, its exclusion
    record less the ruled record, and the app's scorer."""
    import pandas as pd

    from policybench.scorer_vectors import canonical_filtered_scores
    from policybench.spec import output_group_id

    root = _release_root(RELEASE_20261111)
    payload = _payload_at(root)
    reference = pd.read_csv(_in(root, REFERENCES_PATH))
    unscored = _excluded_at(root) - {FABLE52_RULED}
    keys = zip(reference["scenario_id"], reference["variable"], strict=True)
    scored = reference[[key not in unscored for key in keys]]
    predictions = pd.DataFrame(
        [
            (model, scenario_id, variable, entry.get("prediction"))
            for scenario_id, outputs in payload["scenarioPredictions"].items()
            for variable, by_model in outputs.items()
            for model, entry in by_model.items()
        ],
        columns=["model", "scenario_id", "variable", "prediction"],
    )
    weights: dict[str, float] = {}
    for variable, weight in payload["globalWeights"]["household"].items():
        group = output_group_id(variable)
        weights[group] = weights.get(group, 0.0) + weight
    scores, _ = canonical_filtered_scores(
        scored, predictions, weights, set(weights), "all", "exact"
    )
    return scores


def _release_20261111_facts() -> dict:
    """The Claude Fable 5.2 release note's facts, recomputed from release
    20261111 at its commit, release 20261027 at its commit, the publication
    check, the release's spec, exclusion record and judge provenance, the
    adjudication record and the model card."""
    import math

    from policybench.model_cards import card_for

    root = _release_root(RELEASE_20261111)
    r = _results_at(RELEASE_20261111)
    board = r.model_stats
    by_model = {row["model"]: row for row in board}
    ranks = {row["model"]: index + 1 for index, row in enumerate(board)}
    by_score = sorted(board, key=lambda row: row["score"], reverse=True)
    then = _no_tools_exact(_payload_at(_release_root(RELEASE_20261027)))
    move = [by_model[model]["exact"] - exact for model, exact in then.items()]
    cells = r.dashboard["scenarioPredictions"][FABLE52_RULED[0]][FABLE52_RULED[1]]
    answers = [entry.get("prediction") for entry in cells.values()]
    (record,) = [
        entry
        for entry in _load_json(_in(root, EXCLUSIONS_PATH))["exclusions"]
        if _key_of(entry) == FABLE52_RULED
    ]
    assert record["alternative_value"] == round(record["alternative_value"])
    serving = _load_json(_in(root, SNAPSHOT_DIR / "model_serving_config.json"))[
        "models"
    ]
    # The onboarding probe is not on the board; the model card records its
    # counts.
    probe = re.search(
        r"drew a thinking block \(([\d,]+) of ([\d,]+) output tokens\)",
        card_for(serving[FABLE52]["provider_id"]).notes,
    )
    assert probe is not None
    # The card records the timeout the onboarding check suggested.
    suggested = re.search(
        r"so it suggested the (\d+)s class default",
        card_for(serving[FABLE52]["provider_id"]).notes,
    )
    assert suggested is not None
    households = _fable52_households()
    escalated_calls = _load_json(FABLE52_ESCALATED)
    timing = _load_json(TERRA_CHECK / "sweep_timing.json")
    check = timing["publication_check"]
    # The check's engine was PyPI's newest when the release read PyPI.
    assert timing["pypi"]["newest_at_read"] == check["engine"]
    provenance = _load_json(FABLE52_DOCS / "judge_provenance.json")
    (judged_on,) = {verdict["judged_at_utc"][:10] for verdict in provenance["verdicts"]}
    spec = _load_json(FABLE52_DOCS / "spec.json")
    triage = {_key_of(entry): entry for entry in spec["triage_adjudications"]}
    flagged = _fable52_flagged()
    decided = [
        entry
        for entry in flagged
        if entry["adjudicated_on"] < spec["triage_decided_on"]
    ]
    (later_law_each,) = {
        len(_fable52_later_law_models(triage[key])) for key in FABLE52_LATER_LAW
    }
    reads = _fable52_wording_reads()
    car_loan = _load_json(FABLE52_CAR_LOAN / "verification/headline.json")
    matches = _fable52_car_loan_matches()
    # The publication check's file marks scored the outputs release 20261027
    # scored, so it counts the ruled output among them.
    check_rows = _read_csv(ROOT / check["output"])

    def one(value: float) -> float:
        return float(f"{value:.1f}")

    def cost(model: str) -> str:
        return f"{by_model[model]['costUsd']:.2f}"

    return {
        "snapshotDate": r.manifest["snapshot_date"],
        "nModels": len(board),
        "fableExact": one(by_model[FABLE52]["exact"]),
        "fableRank": ranks[FABLE52],
        "sol56Exact": one(by_model["gpt-5.6-sol"]["exact"]),
        "astraExact": one(by_model["gpt-6-astra"]["exact"]),
        "astraRank": ranks["gpt-6-astra"],
        "solExact": one(by_model["gpt-6-sol"]["exact"]),
        "opusExact": one(by_model["claude-opus-5.5"]["exact"]),
        "terraExact": one(by_model[TERRA]["exact"]),
        "fableBoundedRank": [row["model"] for row in by_score].index(FABLE52) + 1,
        "probeThinking": int(probe.group(1).replace(",", "")),
        "probeOutput": int(probe.group(2).replace(",", "")),
        "escalated": int((households["live_calls"] > 1).sum()),
        "firstBudget": serving[FABLE52]["shared_completion_budget_tokens"],
        # The longest call, to the whole second.
        "longCallSeconds": round(
            max(
                call["seconds"]
                for household in escalated_calls["households"]
                for call in household["calls"]
            )
        ),
        "timeoutSeconds": serving[FABLE52]["request_timeout_seconds"],
        "defaultTimeoutSeconds": int(suggested.group(1)),
        "households": len(r.dashboard["scenarioPredictions"]),
        "fableCost": cost(FABLE52),
        "opusCost": cost("claude-opus-5.5"),
        "sonnetCost": cost("claude-sonnet-5.5"),
        "fable51Exact": one(by_model["claude-fable-5.1"]["exact"]),
        "fable51Rank": ranks["claude-fable-5.1"],
        "fable51Cost": cost("claude-fable-5.1"),
        **_fable52_effort_facts(),
        "engineVersion": r.policyengine_us_version,
        "crpAlt": round(record["alternative_value"]),
        "crpZero": sum(answer == 0 for answer in answers),
        "crpPositive": sum(answer is not None and answer > 0 for answer in answers),
        "crpNoAnswer": sum(answer is None for answer in answers),
        "scoredOutputs": int(r.scored_outputs_per_model_fmt.replace(",", "")),
        "totalOutputs": int(r.total_outputs_per_model_fmt.replace(",", "")),
        "excluded": r.excluded_output_count,
        "incumbents": len(then),
        # "by less than {moveBelow} points": the largest move rounded up to
        # hundredths.
        "moveBelow": math.ceil(max(abs(delta) for delta in move) * 100) / 100,
        "fallers": sum(delta < 0 for delta in move),
        "risers": sum(delta > 0 for delta in move),
        "checkedOn": timing["pypi"]["read_at_utc"][:10],
        "checkedEngine": check["engine"],
        "excludedMoved": len(check["excluded_differ"]),
        "checkedScored": sum(row["scored"] == "True" for row in check_rows),
        "rejudged": len(provenance["verdicts"]),
        "judgedOn": judged_on,
        "flagged": len(flagged),
        "flaggedDecided": len(decided),
        "flaggedExcluded": sum(
            bool(entry.get("excluded_from_scoring")) for entry in decided
        ),
        "flaggedAffirmed": sum(
            entry.get("reference_verdict") == "affirmed" for entry in decided
        ),
        "laterLawEach": later_law_each,
        "triageOutputs": len(triage),
        # The earlier models the new row's entry moves down one place.
        "fableBelow": len(board) - ranks[FABLE52],
        "secondReadCells": reads["second"]["Cells"],
        "firstReadQuestions": reads["first"]["P1"],
        "secondReadQuestions": reads["second"]["P1"],
        "secondReadFindings": reads["second"]["P2"],
        **_fable52_open_question_tally(),
        "carLoanScored": car_loan["scored_cells_moved"],
        # Answers on the moved scored outputs, across every model, that match
        # the reference or the value with the stated interest counted as
        # qualifying, and the new row's that match the changed value.
        "carLoanMatchReference": sum(m["reference"] for m in matches.values()),
        "carLoanMatchChanged": sum(m["changed"] for m in matches.values()),
        "carLoanFableChanged": matches[FABLE52]["changed"],
    }


def test_release_20261111_note() -> None:
    """The Claude Fable 5.2 release note's facts are release 20261111's,
    recomputed at its commit."""
    note = _note(FABLE52_NOTE)
    facts = note["facts"]
    assert _frozen_release() != RELEASE_20261111
    assert note["release"] == RELEASE_20261111
    # The public board gained Claude Fable 5.2 on publication, after the
    # snapshot's date.
    assert note["boardSnapshot"] == facts["snapshotDate"] < note["date"]
    assert note["slug"].startswith(note["date"])
    assert f"#{facts['fableRank']}" in note["title"]
    assert facts == _release_20261111_facts()


def test_release_20261111_note_claims() -> None:
    """What the Claude Fable 5.2 release note's sentences claim holds on release
    20261111 at its commit, release 20261027 at its commit, the exclusion
    record, the release's spec and judge provenance, the adjudication record,
    the publication check and the model cards."""
    import io
    import subprocess

    from policybench.annotation_taxonomy import FAILURE_SOURCE_VALUES
    from policybench.config import PRICE_OVERRIDES_PER_1M
    from policybench.model_cards import card_for
    from policybench.paper_results import (
        MODEL_DISPLAY_NAMES,
        MODEL_RELEASE_DATES,
    )

    note = _note(FABLE52_NOTE)
    assert _frozen_release() != RELEASE_20261111
    facts = note["facts"]
    text = " ".join(note["paragraphs"])
    root = _release_root(RELEASE_20261111)
    r = _results_at(RELEASE_20261111)
    board = r.model_stats
    names = [row["model"] for row in board]
    exact = {row["model"]: row["exact"] for row in board}
    then_root = _release_root(RELEASE_20261027)
    then = _no_tools_exact(_payload_at(then_root))
    then_names = sorted(then, key=then.get, reverse=True)
    # One new row on the previous board, released two days before the snapshot.
    assert set(names) == set(then) | {FABLE52}
    assert facts["nModels"] == len(then) + 1 == facts["incumbents"] + 1
    released = date.fromisoformat(MODEL_RELEASE_DATES[FABLE52])
    assert (date.fromisoformat(note["boardSnapshot"]) - released).days == 2
    # "behind GPT-5.6 Sol and ahead of GPT-6 Astra", and the leaders: GPT-6
    # Sol, Claude Opus 5.5, GPT-6.1 Terra.
    assert names[:6] == [
        "gpt-6-sol",
        "claude-opus-5.5",
        TERRA,
        "gpt-5.6-sol",
        FABLE52,
        "gpt-6-astra",
    ]
    # On the bounded score only GPT-6 Sol and Claude Opus 5.5 rank higher.
    by_score = sorted(board, key=lambda row: row["score"], reverse=True)
    assert [row["model"] for row in by_score[:3]] == [
        "gpt-6-sol",
        "claude-opus-5.5",
        FABLE52,
    ]
    # Claude Fable 5.1 is the only other Fable row that reasons at the
    # provider default on the JSON contract; Claude Fable 5 came before it.
    assert MODEL_RELEASE_DATES["claude-fable-5.1"] < MODEL_RELEASE_DATES[FABLE52]
    assert [m for m in names if m.startswith("claude-fable")] == [
        FABLE52,
        "claude-fable-5.1",
        "claude-fable-5",
    ]
    # The API rejects a forced tool call, as the three peers' do: the JSON
    # contract at the provider default, with no reasoning setting sent.
    serving = _load_json(_in(root, SNAPSHOT_DIR / "model_serving_config.json"))[
        "models"
    ]
    for model in (FABLE52, *FABLE52_PEERS):
        card = card_for(serving[model]["provider_id"])
        assert serving[model]["answer_contract"] == card.answer_contract == "json"
        assert serving[model]["tool_choice"] is None
        assert serving[model]["reasoning_setup"].startswith("provider default")
        assert "The API rejects forced tool use on this model" in card.notes, model
    # The sentence names the three peers, in the order the board names them.
    peers = [MODEL_DISPLAY_NAMES[model] for model in FABLE52_PEERS]
    assert (
        f"Claude Fable 5.2's API rejects forced tool calls, as {peers[0]}'s, "
        f"{peers[1]}'s and {peers[2]}'s do, so its row answers as a JSON object."
    ) in note["paragraphs"][1]
    card = card_for(serving[FABLE52]["provider_id"])
    assert "so the row reasons at the provider default" in card.notes
    fingerprint = serving[FABLE52]["evidence"]["treatment_fingerprint"]
    assert fingerprint["thinking"] == {"mode": "provider_default"}
    opus_fingerprint = serving["claude-opus-5.5"]["evidence"]["treatment_fingerprint"]
    assert opus_fingerprint["thinking"] == {"mode": "provider_default"}
    # Anthropic's default effort: high for this model, Fable 5.1 and Sonnet
    # 5.5, medium for Opus 5.5 (the card cites the effort docs it read).
    assert "The API's default effort is high" in card.notes
    assert "where Opus 5.5's and Haiku 5.5's is medium" in card.notes
    assert (
        "The API's default effort is high, as on Fable 5.1 and Sonnet 5.5, "
        "where Opus 5.5's and Haiku 5.5's is medium" in card.notes
    )
    # The opening gives the two rows it compares at their defaults, before
    # the definition; paragraph 1 gives the reason and the other two rows'
    # defaults, as the card does.
    assert (
        "Claude Fable 5.2 ran at Anthropic's default effort, high, and Claude "
        "Opus 5.5 defaults to medium. PolicyBench counts"
    ) in note["paragraphs"][0]
    assert (
        "PolicyBench sends none of the four rows a reasoning setting, and each "
        "runs at Anthropic's default effort; Claude Fable 5.1 and Claude Sonnet "
        "5.5 also default to high."
    ) in note["paragraphs"][1]
    # No Claude row records a reasoning token, so the new row's zero means
    # not counted; the card's probe drew a thinking block.
    import pandas as pd

    usage = pd.read_csv(
        _in(root, PREDICTIONS_PATH), usecols=["model", "reasoning_tokens"]
    )
    claude = usage[usage["model"].str.startswith("claude")]
    assert set(claude["model"]) == {m for m in names if m.startswith("claude")}
    assert claude["reasoning_tokens"].fillna(0).eq(0).all()
    households = _fable52_households()
    assert len(households) == facts["households"] == 100
    assert households["reasoning_tokens"].sum() == 0
    assert (
        "PolicyBench's usage records count reasoning tokens for no Claude row, so "
        "the zero they hold for Claude Fable 5.2 means not counted."
    ) in text
    assert "sent directly through Anthropic's SDK, drew a thinking block" in card.notes
    assert 0 < facts["probeThinking"] < facts["probeOutput"]
    # The households that took a second call are the ones whose answers
    # stopped at the starting budget, and each second call fit in twice the budget
    # (policybench/completion_budget.py doubles a budget up to the ceiling).
    from policybench.completion_budget import next_completion_budget

    again = households[households["live_calls"] > 1]
    once = households[households["live_calls"] == 1]
    assert set(households["live_calls"]) == {1, 2}
    assert len(again) == facts["escalated"]
    assert (again["completion_tokens"] > facts["firstBudget"]).all()
    assert (once["completion_tokens"] <= facts["firstBudget"]).all()
    assert (
        again["completion_tokens"] - facts["firstBudget"] <= 2 * facts["firstBudget"]
    ).all()
    assert fingerprint["initial_completion_budget_tokens"] == facts["firstBudget"]
    assert fingerprint["max_repair_rounds"] == 2
    assert (
        next_completion_budget(
            facts["firstBudget"], fingerprint["completion_budget_ceiling"]
        )
        == 2 * facts["firstBudget"]
    )
    assert next_completion_budget(128_000, 128_000) is None
    assert (
        "On {escalated:words} households the answer stopped at the row's starting "
        "budget of {firstBudget} output tokens, and PolicyBench asked again with "
        "twice the budget"
    ) in text
    # The timeout: this row's, and the three other Claude JSON rows', as the
    # serving config records them; the default the onboarding check
    # suggested, as the card and the runner give it.
    claude_json = {
        model
        for model, entry in serving.items()
        if model.startswith("claude") and entry["answer_contract"] == "json"
    }
    assert claude_json == {FABLE52, *FABLE52_PEERS}
    for model in claude_json:
        assert serving[model]["request_timeout_seconds"] == facts["timeoutSeconds"]
    assert fingerprint["request_timeout_seconds"] == facts["timeoutSeconds"]
    assert card.request_timeout_seconds == facts["timeoutSeconds"]
    assert (
        "The timeout is 600s, as on the other Claude JSON-contract rows (Fable "
        "5.1, Opus 5.5, Sonnet 5.5)"
    ) in card.notes
    # The runner's default, read from the constant's own definition (the
    # name appears in other calls too) and from the list it applies to.
    runner = (ROOT / "policybench/eval_no_tools.py").read_text()
    default = re.findall(
        r"^THINKING_CLAUDE_REQUEST_TIMEOUT_SECONDS = _env_int\(\s*"
        r'"POLICYBENCH_THINKING_CLAUDE_REQUEST_TIMEOUT_SECONDS", (\d+)\s*\)',
        runner,
        re.MULTILINE,
    )
    assert default == [str(facts["defaultTimeoutSeconds"])]
    (thinking_default,) = re.findall(
        r"^THINKING_DEFAULT_CLAUDE_MODELS = \(\n(.*?)^\)", runner, re.M | re.S
    )
    for model in claude_json:
        provider_id = serving[model]["provider_id"]
        assert f'"{provider_id}",' in thinking_default, model
    # The long second call: docs/fable52/escalated_calls.json gives each
    # two-call household's calls from the run's request log, and agrees with
    # the frozen snapshot, which holds each household's calls together.
    escalated_calls = _load_json(FABLE52_ESCALATED)
    assert escalated_calls["model"] == FABLE52
    by_household = {
        household["scenario_id"]: household["calls"]
        for household in escalated_calls["households"]
    }
    assert set(by_household) == set(again.index)
    assert escalated_calls["households_with_two_calls"] == facts["escalated"]
    assert escalated_calls["households_in_run"] == len(households)
    assert escalated_calls["calls_in_run"] == len(once) + 2 * len(again) == 106
    for scenario_id, (first, second) in by_household.items():
        snapshot = households.loc[scenario_id]
        # The first call ran out of its budget; the second had twice it.
        assert first["budget_tokens"] == first["completion_tokens"]
        assert first["budget_tokens"] == facts["firstBudget"]
        assert second["budget_tokens"] == 2 * facts["firstBudget"]
        assert second["completion_tokens"] <= second["budget_tokens"]
        tokens = first["completion_tokens"] + second["completion_tokens"]
        assert abs(tokens - snapshot["completion_tokens"]) < 0.5, scenario_id
        # Two one-decimal roundings: within a second of the snapshot's span
        # and of its summed seconds.
        seconds = first["seconds"] + second["seconds"]
        span = snapshot["completed"] - snapshot["started"]
        assert abs(seconds - span) < 1, scenario_id
        assert abs(seconds - snapshot["elapsed_seconds"]) < 1, scenario_id
    calls = [
        (call["seconds"], scenario_id, index)
        for scenario_id, pair in by_household.items()
        for index, call in enumerate(pair)
    ]
    # The longest is scenario_023's second call, whose household the loop
    # above checks against the snapshot's span.
    longest, long_household, long_index = max(calls)
    assert (long_household, long_index) == ("scenario_023", 1)
    assert round(longest) == facts["longCallSeconds"]
    # Past the default, inside the row's timeout, and no longer than the
    # household's two calls together.
    assert (
        facts["defaultTimeoutSeconds"]
        < facts["longCallSeconds"]
        < facts["timeoutSeconds"]
    )
    assert facts["longCallSeconds"] < again["elapsed_seconds"].max()
    assert "One of those second calls took {longCallSeconds} seconds" in text
    # The effort sensitivity: each model once at the other's default, on the
    # board's households, under a plan PolicyBench wrote before the first
    # call, beside the board; each comparison is first minus second, as the
    # note phrases it, and the note's figures are the sensitivity note's.
    effort = _load_json(FABLE52_EFFORT)
    assert effort["release"] == RELEASE_20261111
    runs = effort["runs"]
    assert {
        (run["model"], run["effort"], run["board_effort"]) for run in runs.values()
    } == {(FABLE52, "medium", "high"), ("claude-opus-5.5", "high", "medium")}
    assert not any("effort" in model for model in names)
    pairs = {
        "fableMedium": ("claude-fable-5.2-effort-medium", FABLE52, 1),
        "opusHigh": ("claude-opus-5.5-effort-high", "claude-opus-5.5", 1),
        "atMedium": ("claude-fable-5.2-effort-medium", "claude-opus-5.5", -1),
        "atHigh": (FABLE52, "claude-opus-5.5-effort-high", -1),
    }
    effort_note = " ".join(FABLE52_EFFORT_NOTE.read_text().split())
    for prefix, (first, second, sign) in pairs.items():
        comparison = effort["comparisons"][FABLE52_EFFORT_COMPARISONS[prefix]]
        assert (comparison["first"], comparison["second"]) == (first, second)
        assert comparison["households"] == facts["households"]
        # "above" for a positive difference, "below" for a negative one.
        assert sign * comparison["difference_points"] > 0, prefix
        signed = f"{sign * float(facts[f'{prefix}Diff']):+.1f}"
        assert (
            f"| {signed} | {facts[f'{prefix}Lo']} to {facts[f'{prefix}Hi']} |"
        ) in effort_note, prefix
    for phrase in (
        "PolicyBench ran each of the two models once more at the other's default",
        "This sensitivity changes no board row.",
        "Two runs on 2026-11-12, each over the board's 100 households and prompts",
        # The plan, its author and its runs, as the sensitivity note states them.
        "PolicyBench wrote the plan before the first call.",
        "The session that operated release dashboard-data-20261111, which runs on "
        "Claude Fable 5.2, wrote the plan and started both runs.",
        "one run per arm over all 100 households",
        "Each difference below is first minus second, in points of answers right",
        "as the 95% interval",
        # The limits beside the intervals, and the days the runs ran.
        "Each arm is one run. The intervals resample households; they do not "
        "measure how far a second run of the same arm would move.",
        "The runs behind each comparison were made on different dates: the Claude "
        f"Opus 5.5 board row on {facts['opusBoardRunOn']}, the Claude Fable 5.2 "
        f"board row on {facts['fableBoardRunOn']}, and both effort runs on "
        f"{facts['effortRunOn']}.",
    ):
        assert phrase in effort_note, phrase
    # The summary data hold the plan's terms and each run's first request and
    # last response ("publishes with the runs' times"); the plan's own file is
    # the sensitivity note's to link.
    assert effort["plan"]["summary"].startswith("fixed before the first call")
    for run in runs.values():
        for side in ("board", "sensitivity"):
            assert run[side]["first_request_utc"] < run[side]["last_response_utc"]
    assert facts["opusBoardRunOn"] < facts["fableBoardRunOn"] < facts["effortRunOn"]
    assert (
        "Claude Fable 5.2 at medium scores {fableMediumDiff} points above its "
        "board row (95% interval {fableMediumLo} to {fableMediumHi}), and Claude "
        "Opus 5.5 at high scores {opusHighDiff} points above its board row (95% "
        "interval {opusHighLo} to {opusHighHi}). At medium, Claude Fable 5.2 "
        "scores {atMediumDiff} points below Claude Opus 5.5 (95% interval "
        "{atMediumLo} to {atMediumHi}), and at high, Claude Fable 5.2 scores "
        "{atHighDiff} points below Claude Opus 5.5 (95% interval {atHighLo} to "
        "{atHighHi})."
    ) in text
    assert (
        "Claude Opus 5.5 each at the other's default effort, on the same "
        "{households} households, under a plan it wrote before the first call and "
        "publishes with the runs' times, and the runs change no board row."
    ) in text
    assert (
        "Each model ran once at each effort, and the intervals resample "
        "households, so they do not measure how far a repeated run would move; "
        "Claude Opus 5.5's board row ran on {opusBoardRunOn}, Claude Fable 5.2's "
        "on {fableBoardRunOn} and both effort runs on {effortRunOn}."
    ) in text
    # The prices: the config's, which cite Anthropic's model page.
    price = PRICE_OVERRIDES_PER_1M[FABLE52]
    assert (price["input"], price["output"]) == (8.0, 40.0)
    assert (
        f"At Anthropic's price of ${price['input']:g} per million input tokens and "
        f"${price['output']:g} per million output tokens, the {{households}} "
        "households cost ${fableCost}"
    ) in text
    assert "claude-fable-5-2: $8 / $40 per 1M input/output tokens" in (
        (ROOT / "policybench/config.py").read_text()
    )
    # The ruled exclusion: one record added to release 20261027's, a Minnesota
    # output whose $0 reference rests on an unstated Certificate of Rent Paid.
    excluded = _excluded_at(root)
    assert excluded - _excluded_at(then_root) == {FABLE52_RULED}
    # "no excluded output returns to scoring".
    assert _excluded_at(then_root) <= excluded
    assert facts["scoredOutputs"] == facts["totalOutputs"] - facts["excluded"]
    previous_scored = _results_at(RELEASE_20261027).scored_outputs_per_model_fmt
    assert int(previous_scored.replace(",", "")) == facts["scoredOutputs"] + 1
    assert (
        "requested outputs; PolicyBench excludes the other {excluded}, this one "
        "among them."
    ) in text
    (record,) = [
        entry
        for entry in _load_json(_in(root, EXCLUSIONS_PATH))["exclusions"]
        if _key_of(entry) == FABLE52_RULED
    ]
    assert record["reason_code"] == "reference_depends_on_unlisted_input"
    assert "Certificate of Rent Paid" in record["unlisted_input"]
    assert record["frozen_value"] == 0.0
    assert record["decided_on"] == "2026-11-01"
    assert "so PolicyBench stops scoring the output, under a ruling of November 1" in (
        text
    )
    assert record["engine_version"] == f"policyengine-us {facts['engineVersion']}"
    reading = record["alternative_reading"]
    assert "places the household in Minnesota and lists pre-subsidy rent" in reading
    assert "states no Certificate of Rent Paid" in reading
    assert "requires the owner or managing agent of a rented homestead" in reading
    assert "a boolean tax-unit input that defaults to false" in reading
    scenario = _payload_at(root)["scenarios"][FABLE52_RULED[0]]
    assert scenario["state"] == "MN"
    references = {
        (row["scenario_id"], row["variable"]): float(row["value"])
        for row in _read_csv(_in(root, REFERENCES_PATH))
    }
    assert references[FABLE52_RULED] == 0.0
    # The answers: $0, a positive amount that is not the amount with the
    # certificate, or none.
    cells = r.dashboard["scenarioPredictions"][FABLE52_RULED[0]][FABLE52_RULED[1]]
    assert len(cells) == facts["nModels"]
    assert (
        facts["crpZero"] + facts["crpPositive"] + facts["crpNoAnswer"]
        == facts["nModels"]
    )
    positive = [
        entry["prediction"]
        for entry in cells.values()
        if entry.get("prediction") is not None and entry["prediction"] > 0
    ]
    assert not any(abs(answer - facts["crpAlt"]) <= 1 for answer in positive)
    # The earlier models: the ones that answered $0 fall and the others rise,
    # each by less than the bound, and none passes another.
    zero = {m for m, entry in cells.items() if entry.get("prediction") == 0}
    assert {m for m, e in then.items() if exact[m] < e} == zero - {FABLE52}
    assert {m for m, e in then.items() if exact[m] > e} == set(then) - zero
    assert facts["fallers"] + facts["risers"] == facts["incumbents"]
    assert 0 < max(abs(exact[m] - e) for m, e in then.items()) < facts["moveBelow"]
    assert [m for m in names if m != FABLE52] == then_names
    # Claude Fable 5.2 also answered $0, so the exclusion removes one of its
    # right answers, and it ranks the same with the output scored.
    assert cells[FABLE52]["prediction"] == references[FABLE52_RULED] == 0.0
    assert cells[FABLE52]["exact"] == 100.0 and cells[FABLE52]["scored"] is False
    with_ruled = _fable52_shares_with_the_ruled_output_scored()
    assert set(with_ruled) == set(names)
    for model, share in then.items():
        assert abs(with_ruled[model] - share) < 1e-9, model
    assert with_ruled[FABLE52] > exact[FABLE52]
    order_with_ruled = sorted(with_ruled, key=with_ruled.get, reverse=True)
    assert (
        order_with_ruled.index(FABLE52) + 1
        == names.index(FABLE52) + 1
        == facts["fableRank"]
    )
    assert "so the exclusion removes one of its right answers, and it ranks" in text
    # Its entry moves each earlier model below it down one place, and the ones
    # above keep theirs.
    then_rank = {m: index + 1 for index, m in enumerate(then_names)}
    now_rank = {m: index + 1 for index, m in enumerate(names)}
    below = {m for m in then_names if then_rank[m] >= facts["fableRank"]}
    assert len(below) == facts["fableBelow"]
    for model in then_names:
        assert now_rank[model] == then_rank[model] + (model in below), model
    # The references are release 20261027's, on the same engine.
    assert _read_csv(_in(root, REFERENCES_PATH)) == _read_csv(
        _in(then_root, REFERENCES_PATH)
    )
    assert (
        facts["engineVersion"] == _results_at(RELEASE_20261027).policyengine_us_version
    )
    # The publication check: the release's scored outputs all the same, and
    # every output the check moves is one the release excludes.
    timing = _load_json(TERRA_CHECK / "sweep_timing.json")
    check = timing["publication_check"]
    rows = _read_csv(ROOT / check["output"])
    assert len(rows) == facts["totalOutputs"] == check["outputs"]
    assert check["scored_differ"] == []
    assert {(row["reference_engine"], row["engine"]) for row in rows} == {
        (facts["engineVersion"], facts["checkedEngine"])
    }
    moved = {
        (row["scenario_id"], row["variable"]) for row in rows if row["same"] != "True"
    }
    assert len(moved) == facts["excludedMoved"] and moved <= excluded
    assert len(rows) - len(excluded | moved) == facts["scoredOutputs"]
    # The check's file marks release 20261027's exclusions, so it scores the
    # ruled Minnesota output too, which the newer engine leaves unchanged.
    unscored = {
        (row["scenario_id"], row["variable"]) for row in rows if row["scored"] != "True"
    }
    assert unscored == _excluded_at(then_root)
    assert (
        facts["checkedScored"] == len(rows) - len(unscored) == check["scored_outputs"]
    )
    assert facts["checkedScored"] == facts["scoredOutputs"] + 1
    (ruled_row,) = [
        row for row in rows if (row["scenario_id"], row["variable"]) == FABLE52_RULED
    ]
    assert ruled_row["scored"] == ruled_row["same"] == "True"
    assert (
        "The check applied the previous release's exclusions, so its file counts "
        "{checkedScored} scored outputs, the Minnesota output among them."
    ) in text
    # The check postdates the model's release and the snapshot's date.
    assert facts["checkedOn"] >= note["boardSnapshot"]
    # The judge: Claude Opus 5.5 on every re-judged case, on one day.
    provenance = _load_json(FABLE52_DOCS / "judge_provenance.json")
    assert sum(provenance["counts"].values()) == facts["rejudged"]
    assert {
        tuple(verdict["judge_model_reported"]) for verdict in provenance["verdicts"]
    } == {("claude-opus-5-5",)}
    # Every re-judged case holds an answer Claude Fable 5.2 missed or did not
    # give ("the cases Claude Fable 5.2 joined").
    scenario_predictions = r.dashboard["scenarioPredictions"]
    for case_id in _fable52_rejudged():
        _, scenario_id, variable = case_id.split("__")
        assert scenario_predictions[scenario_id][variable][FABLE52]["exact"] != 100.0
    # The flags: no committed case note keeps one, so each sits on a decision.
    notes_csv = _git_show_at(
        RELEASE_20261111_COMMIT,
        ADJUDICATIONS_PATH.with_name("us_case_notes.csv").relative_to(ROOT),
    ).decode("utf-8")
    flags = {row["reference_suspect"] for row in csv.DictReader(io.StringIO(notes_csv))}
    assert flags == {"False"}
    spec = _load_json(FABLE52_DOCS / "spec.json")
    flagged = _fable52_flagged()
    for entry in flagged:
        assert facts["judgedOn"] in (
            entry.get("judged_on_utc"),
            entry.get("judge_rejudged_on"),
        )
    new = [e for e in flagged if e["adjudicated_on"] == spec["triage_decided_on"]]
    assert [_key_of(entry) for entry in new] == [FABLE52_AFFIRMED]
    assert facts["flagged"] == facts["flaggedDecided"] + len(new)
    # The earlier decisions on flagged references are exclusions or
    # affirmations, and the release keeps each.
    assert (
        facts["flaggedDecided"] == facts["flaggedExcluded"] + facts["flaggedAffirmed"]
    )
    for entry in flagged:
        if entry.get("excluded_from_scoring"):
            assert _key_of(entry) in excluded
        else:
            assert entry["reference_verdict"] == "affirmed"
            assert _key_of(entry) not in excluded
    # The three triage decisions keep their outputs scored: the Montana
    # reference affirmed, and the later-law rows resolved as model errors.
    triage = {_key_of(entry): entry for entry in spec["triage_adjudications"]}
    assert set(triage) == {FABLE52_AFFIRMED, *FABLE52_LATER_LAW}
    assert not set(triage) & excluded
    scenarios = _payload_at(root)["scenarios"]
    affirmed = triage[FABLE52_AFFIRMED]
    assert scenarios[FABLE52_AFFIRMED[0]]["state"] == "MT"
    assert affirmed["reference_verdict"] == "affirmed"
    assert affirmed["adjudicated_failure_source"] == "llm_error"
    assert "HB 268 never became law" in affirmed["reasoning"]
    assert (
        "the earned income tax credit, 20% of the federal credit"
        in (affirmed["reasoning"])
    )
    # The note's legal values are the decision's: HB 268 of 2023 died, and
    # for 2026 the reference is the earned income credit at 20%.
    assert "Montana's HB 268 (2023)" in affirmed["reasoning"]
    assert (
        "For 2026 the household's one Montana refundable credit is"
        in (affirmed["reasoning"])
    )
    assert (
        "The 2023 bill that proposed that credit never became law, and the "
        "reference is Montana's earned income credit, 20% of the federal one for "
        "2026, so PolicyBench affirmed it."
    ) in text
    assert sorted(scenarios[key[0]]["state"] for key in FABLE52_LATER_LAW) == [
        "TX",
        "VA",
    ]
    assert "reference_later_law" in FAILURE_SOURCE_VALUES
    for key in FABLE52_LATER_LAW:
        entry = triage[key]
        assert entry["adjudicated_failure_source"] == "llm_error"
        assert entry["reference_verdict"] is None
        assert len(_fable52_later_law_models(entry)) == facts["laterLawEach"]
        assert set(_fable52_later_law_models(entry)) <= set(names)
        assert "scheduled to return in 2026" in entry["reasoning"]
        assert "P.L. 119-21, enacted July 4, 2025" in entry["reasoning"]
        assert "before the July 3, 2026 reference freeze" in entry["reasoning"]
    assert (
        "A law of July 4, 2025, published before PolicyBench froze its references "
        "on 2026-07-03, made the current ones permanent"
    ) in text
    assert "Those answers apply the older rates and deductions that were due to" in (
        text
    )
    # Claude Fable 5.2 misses each of the three outputs, which stay scored, so
    # each decision keeps a reference its answer misses.
    for scenario_id, variable in triage:
        cell = scenario_predictions[scenario_id][variable][FABLE52]
        assert cell["scored"] is True and cell["exact"] != 100.0, scenario_id
    assert (
        "All {triageOutputs:words} outputs stay scored, and Claude Fable 5.2 "
        "misses each of them."
    ) in text
    assert "each keep a reference that Claude Fable 5.2's answer misses" in text
    # The operating session and the release driver (the design note's
    # disclosures), and the ruling's day against the model's release.
    design = (FABLE52_DOCS / "design.md").read_text()
    assert "An Opus 5.5 agent built this driver." in design
    assert "The session that carries the release runs on Claude Fable 5.2" in design
    assert "The release driver is `scripts/finish_fable52.py`" in design
    assert (released - date.fromisoformat(record["decided_on"])).days == 8
    assert "on November 1, eight days before Anthropic released Claude Fable 5.2" in (
        text
    )
    # The wording review: Claude Opus 5.5 readers, the judge's model, read the
    # judge's new texts on the re-judged cases, which Claude Fable 5.2
    # answered wrong, and GPT-6.1 Sol readers the texts on the other audit
    # cases, where it answered right; neither read saw the prompts, and the
    # release changes nothing on their findings; the record's tally of the
    # open questions that state another value.
    reads = _fable52_wording_reads()
    review = (FABLE52_DOCS / "wording_review.md").read_text()
    assert reads["first"]["Cells"] == facts["rejudged"]
    seed = {row["case_id"] for row in _read_csv(FABLE52_DOCS / "seed_digest.csv")}
    assert _fable52_rejudged() <= seed
    answered_right = {
        case_id
        for case_id in seed
        if scenario_predictions[case_id.split("__")[1]][case_id.split("__")[2]][
            FABLE52
        ]["exact"]
        == 100.0
    }
    assert answered_right == seed - _fable52_rejudged()
    assert len(answered_right) == facts["secondReadCells"]
    for phrase in (
        "Six Claude Opus 5.5 readers, the same model as the judge, split the "
        f"{facts['rejudged']} re-judged cells.",
        f"GPT-6.1 Sol readers read, in 14 batches, the {facts['secondReadCells']} "
        "judged cells Claude Fable 5.2 answered right",
        "Neither read saw the prompts.",
        "P1: a doubt about a reference or the prompt's completeness",
        "This release changes no reference and no scored output on these findings.",
        "The first read covered only cells Claude Fable 5.2 answered wrong, so "
        "acting on it alone would favour that model",
        # The open questions stay open: no decision and no date for one.
        "PolicyBench has decided none of the open questions for any model and has "
        "set no date for deciding them; a decision would draw on both reads "
        "together and take effect in a release after this one.",
        "PolicyBench has not rechecked the classifications that leaned on that "
        "rule, and a ruling would need that recheck first.",
        "PolicyBench has ruled on none of the open questions and has set no date "
        "for ruling. A ruling would apply to every model, and any change would "
        "take effect in a release after this one.",
        # Only the re-judged cells got new texts.
        f"For this release the judge wrote new texts for the {facts['rejudged']} "
        "cells Claude Fable 5.2 answered wrong",
        # The no-change rule holds where a change would raise the new row.
        "That holds for the four questions the errata check raised on scored "
        "cells too, although replacing the reference with the other reading's "
        "value in",
        "would raise Claude Fable 5.2's score",
        # The car-loan question is one of the first read's.
        f"| Car-loan interest | {facts['carLoanScored']} scored cells, listed in "
        "the next section; 4 more already unscored | First |",
        # GPT-6.1 Sol, an OpenAI model, tried to refute each of round one's
        # adjudications of the first read's P1s.
        "Claude Opus 5.5 adjudicators took 13 causes covering 21 of the first "
        f"read's {facts['firstReadQuestions']} P1s",
        "A GPT-6.1 Sol reviewer tried to refute each of the 14",
        "GPT-6.1 Sol is an OpenAI model.",
        # The tally's other values come from both reads and the errata check;
        # car-loan interest is one that would raise the new row's share.
        "| Errata check |",
        "Its score would rise for car-loan interest",
    ):
        assert phrase in review, phrase
    assert "Independent" not in text
    assert (
        "Readers running Claude Opus 5.5, the judge's model, then read the "
        "judge's new texts on the {rejudged} cases"
    ) in text
    assert (
        "PolicyBench changes no reference and no scored output on those questions "
        "in this release, because the first read covered only Claude Fable 5.2's "
        "misses. The questions stay open for every model, and PolicyBench has set "
        "no date for deciding them."
    ) in text
    assert facts["valuedQuestions"] == (
        facts["valuedRaise"] + facts["valuedLower"] + facts["valuedSame"]
    )
    assert facts["valuedWithoutCarLoan"] == facts["valuedQuestions"] - 1
    assert (
        "Across both reads and the errata check, the wording review record gives "
        "another value for {valuedQuestions} open questions; scoring their cells "
        "against that value would raise Claude Fable 5.2's share in "
        "{valuedRaise:words} of them, lower it in {valuedLower:words} and leave it "
        "unchanged in {valuedSame:words}. Together, the {valuedQuestions} values "
        "would raise Claude Fable 5.2's share; the {valuedWithoutCarLoan} other "
        "than the one on auto loan interest would lower it."
    ) in text
    # The last paragraph: who operated the release, built its script and
    # reviewed what could move its row, by model and lab, and what no model
    # from another lab has checked. The release's design note and the wording
    # review record state each part; the triage reviewers and the effort
    # plan's author rest on PolicyBench's own records, which the repository
    # does not hold, so the note words the reviewers as those records.
    for phrase in (
        "Claude Opus 5.5, an Anthropic model like the row's, reviewed the serving card",
        "Claude Opus 5.5 readers other than its builder reviewed the release "
        "driver in four rounds",
        "a Claude Opus 5.5 adjudicator proposed each of the three triage decisions "
        "from the law, and a second Claude Opus 5.5 reader tried to refute each "
        "and could not; no other lab's model reviewed them.",
        "no other lab's refutation has run on round two",
        # The release review's four rounds: two on 2026-11-12 (at 9e2ced44 and
        # 2c50d290) and two on 2026-11-13 (at e218e0ee and 697b22f1). The one
        # reader who then checked the fix commit is a check, not a round.
        "The release review ran in four rounds",
        "six Claude Opus 5.5 reviewers read the release at 9e2ced44",
        "four more Claude Opus 5.5 reviewers read the release at 2c50d290",
        "On 2026-11-13, three Claude Opus 5.5 reviewers read the release at e218e0ee",
        "three more Claude Opus 5.5 reviewers read the changes since the third "
        "round at 697b22f1",
        "On 2026-11-12, GPT-6.1 Sol, an OpenAI model, reviewed a text bundle of "
        "the effort sensitivity's plan, code change, note and summary data, the "
        "release note, the wording-review record",
        'Its verdict was "AGREE WITH CHANGES"',
    ):
        assert phrase in design, phrase
    for phrase in (
        "Claude Opus 5.5 checkers then verified each of the first read's 50 P2 "
        "findings",
        "Claude Opus 5.5 adjudicators took the ten second-read batches that hold a P1",
        "No refutation pass by another lab has run on this round.",
        f"The second read's {facts['secondReadFindings']} findings of the same "
        "level have had no separate check",
        "findings of false or unsupported statements",
        "On 2026-11-12, GPT-6.1 Sol reviewed, from a bundle of their text",
        "It asked for changes before publication. In response, this version states",
        "The brief also said answers match to the cent. That was wrong",
        "the brief for round one and for the adjudications of the first seven "
        "batches stated the cent rule",
    ):
        assert phrase in review, phrase
    last = note["paragraphs"][-1]
    for sentence in (
        "The session that operated this release runs on Claude Fable 5.2, the "
        "model the release adds, and it also wrote the effort sensitivity's plan "
        "and started its runs; a Claude Opus 5.5 agent built the script that runs "
        "the release's steps.",
        # The release script's four rounds and the release review's four are
        # the design note's.
        "PolicyBench's records show that reviewers running Claude Opus 5.5, an "
        "Anthropic model, reviewed the serving card, those decisions and the "
        "errata, reviewed the release script and the release itself in four "
        "rounds each, and adjudicated the second read's questions.",
        # GPT-6.1 Sol read drafts: the note, the review record and the effort
        # sensitivity each changed after its review, in part in response to it.
        "GPT-6.1 Sol, an OpenAI model, also tried to refute each Claude Opus 5.5 "
        "adjudication of the first read's questions and, on November 12, "
        "reviewed a text bundle holding drafts of this note, the review record "
        "and the effort sensitivity; it asked for changes, PolicyBench made "
        "changes in response, and GPT-6.1 Sol has not read the published "
        "versions.",
        "No model from a lab other than Anthropic has checked the "
        "{triageOutputs:words} decisions or the adjudications of the second "
        "read's questions, and no model has checked the second read's "
        "{secondReadFindings} findings of false or unsupported statements.",
        "The briefs for the second read and for the earlier adjudications said "
        "dollar answers had to match the reference to the cent, though "
        "PolicyBench counts an amount within $1 as right.",
    ):
        assert sentence in last, sentence
    # At most six sentences.
    assert len(re.split(r"(?<=\.)\s+(?=[A-Z])", last)) <= 6
    assert "approved" not in last
    # The car-loan audit: the prompts list auto loan interest and never say
    # whether the loan qualifies for the deduction; counting it as qualifying
    # moves the scored dollar outputs the note counts by more than $1; the
    # audit's board (a) is this board, and boards (b) and (c) give the note's
    # two alternatives.
    from policybench.analysis import BINARY_PROGRAMS
    from policybench.prompts import TASK_PREFACE

    car_loan = _load_json(FABLE52_CAR_LOAN / "verification/headline.json")
    readme = (FABLE52_CAR_LOAN / "README.md").read_text()
    assert (
        "The question stays open, together with the other open questions of the "
        "release's wording review"
    ) in readme
    assert "records; PolicyBench has set no date for deciding them." in readme
    # The README gives the record's reason for changing nothing: the question
    # came from the first read, which covered only Claude Fable 5.2's misses.
    assert (
        "changes no reference and no scored output on this question, because the "
        "wording review's first read, which raised it, covered only the cells "
        "Claude Fable 5.2 answered wrong, so acting on it alone would favour that "
        "model; the board is scoreboard (a)."
    ) in readme
    assert (
        "None says whether the loan qualifies for the federal deduction for "
        "qualified passenger vehicle loan interest, and the references treat it "
        "as not qualifying."
    ) in readme
    assert '"auto_loan_interest": "auto loan interest"' in (
        (ROOT / "policybench/prompts.py").read_text()
    )
    # The prompt's rule, as the audit quotes it, gives the references'
    # reading; the note quotes the same words.
    rule = (
        "any unlisted numeric input as 0 and any other unlisted household fact, "
        "boolean, or status input as false"
    )
    assert rule in TASK_PREFACE
    assert f"Treat {rule}." in readme
    assert (
        "One reading applies the prompt's rule that \"any other unlisted "
        'household fact, boolean, or status input" is false, and keeps the '
        "references."
    ) in review
    assert (
        f'Every prompt says to treat "{rule}", and that rule gives the '
        "references' reading."
    ) in text
    assert car_loan["engine"] == f"policyengine-us {facts['engineVersion']}"
    assert car_loan["scored_outputs_per_model"] == facts["scoredOutputs"]
    moved = pd.read_csv(FABLE52_CAR_LOAN / "verification/moved_cells.csv")
    moved = moved[moved["scored"]]
    assert len(moved) == facts["carLoanScored"]
    assert (moved["change"].abs() > 1).all()
    assert not set(moved["variable"]) & set(BINARY_PROGRAMS)
    assert not set(zip(moved["scenario_id"], moved["variable"])) & excluded
    by_board = car_loan["models"]
    assert set(by_board) == set(names)
    assert by_board[FABLE52]["a"] == {
        "share": round(exact[FABLE52], 3),
        "rank": facts["fableRank"],
    }
    # The answers on the moved scored outputs that match each value: the
    # per-model counts add up to the per-cell counts, the audit and the record
    # give the same totals, and the new row matches the changed value on more
    # of them than any other model.
    matches = _fable52_car_loan_matches()
    assert set(matches) == set(names)
    assert moved["models_matching_reference"].sum() == facts["carLoanMatchReference"]
    assert moved["models_matching_alternative"].sum() == facts["carLoanMatchChanged"]
    assert (
        f"Across the {facts['carLoanScored']} scored outputs, "
        f"{facts['carLoanMatchReference']} model answers match the reference and "
        f"{facts['carLoanMatchChanged']} match the alternative; no answer matches "
        "both."
    ) in readme
    assert (
        f"In the {facts['carLoanScored']} scored cells, "
        f"{facts['carLoanMatchReference']} model answers match only the reference "
        f"and {facts['carLoanMatchChanged']} only the other reading's value; "
        f"Claude Fable 5.2 matches the other reading in "
        f"{facts['carLoanFableChanged']} and the reference in "
        f"{matches[FABLE52]['reference']}."
    ) in review
    others = [m["changed"] for model, m in matches.items() if model != FABLE52]
    assert facts["carLoanFableChanged"] > max(others)
    # Scored against the changed values (the audit's board c), its share rises
    # by more than any other model's. Under (c) another model's share moves
    # further, downward, and with the outputs excluded (b) other shares rise
    # more, so the note claims the rise under (c) only.
    boards = pd.read_csv(FABLE52_CAR_LOAN / "verification/scoreboards.csv")
    boards = boards.set_index("model")
    rise = boards["share_c"] - boards["share_a"]
    assert rise.idxmax() == FABLE52 and rise[FABLE52] > 0
    assert (
        "With the interest counted as qualifying, policyengine-us {engineVersion} "
        "changes {carLoanScored} scored outputs by more than $1, and across the "
        "{nModels} models, {carLoanMatchReference} answers on those outputs match "
        "the reference and {carLoanMatchChanged} match the changed value. Claude "
        "Fable 5.2's answers match the changed value on {carLoanFableChanged:words} "
        "of them, the most of any model, so scoring them against the changed "
        "values would raise its share more than any other model's. The audit "
        "gives the board with those outputs excluded and with them scored against "
        "the changed values."
    ) in text
    assert {"share_b", "share_c"} <= set(boards.columns)
    # The correction line: #254 and #256 corrected eleven notes, dated
    # September 1 to October 31.
    corrected = set()
    for commit in ("03c80a41", "8180cde1"):
        shown = subprocess.run(
            [
                "git",
                "-C",
                str(ROOT),
                "diff",
                "--name-only",
                f"{commit}^",
                commit,
                "--",
                NOTES_DIR.relative_to(ROOT).as_posix(),
            ],
            capture_output=True,
        )
        assert shown.returncode == 0, shown.stderr.decode()
        corrected |= {Path(name).stem for name in shown.stdout.decode().split()}
    assert len(corrected) == 11
    # "No score moved": the two commits change notes, tests, a note script and
    # a design note, and no data or reference file.
    for commit in ("03c80a41", "8180cde1"):
        shown = subprocess.run(
            ["git", "-C", str(ROOT), "diff", "--name-only", f"{commit}^", commit],
            capture_output=True,
        )
        assert shown.returncode == 0, shown.stderr.decode()
        for name in shown.stdout.decode().split():
            assert name.startswith(
                ("app/src/notes/", "app/tests/", "tests/", "scripts/", "docs/")
            ), (commit, name)
    assert "where it defined the score by its $1 tolerance alone" in text
    assert "No score moved." in text
    assert min(corrected)[:10] == "2026-09-01" and max(corrected)[:10] == "2026-10-31"
    assert "PolicyBench has corrected eleven of its notes" in text
    assert "from September 1 to October 31" in text
    # Links resolve to committed paths.
    for entry in note["data"]:
        href = entry["href"]
        for prefix in (
            "https://github.com/PolicyEngine/policybench/blob/main/",
            "https://github.com/PolicyEngine/policybench/tree/main/",
        ):
            if href.startswith(prefix):
                assert (ROOT / href.removeprefix(prefix)).exists(), href


ADDS1125_NOTE = "2026-12-04-five-models-join-the-board"
RELEASE_20261203 = "dashboard-data-20261203"
ADDS1125_NEW_MODELS = (
    "gemini-4-hydrogen",
    "gpt-6.2-sol",
    "gpt-6.2-astra",
    "gemini-4-neon",
    "gemini-4-carbon",
)


def test_release_20261203_note() -> None:
    """The 2026-12-04 five-models release note's export, upgrade, blank-output,
    fast-household, incumbent-move, judge-provenance and link claims follow
    from the frozen dashboard-data-20261203 snapshot and release 20261111."""
    from policybench.analysis import row_hit_scores
    from policybench.paper_results import PaperResults

    note = _note(ADDS1125_NOTE)
    facts = note["facts"]
    if not _recompute_against_frozen_snapshot(note):
        return

    assert note["release"] == RELEASE_20261203
    assert note["boardSnapshot"] == facts["snapshotDate"] <= note["date"]
    assert note["slug"].startswith(note["date"])
    assert facts["engineVersion"] in note["title"]
    assert f"#{facts['hydrogenRank']}" in note["title"]

    r = PaperResults()
    board = r.model_stats
    by_model = {row["model"]: row for row in board}
    ranks = {row["model"]: index + 1 for index, row in enumerate(board)}
    by_score = sorted(board, key=lambda row: (-row["score"], row["model"]))
    bounded_ranks = {row["model"]: index + 1 for index, row in enumerate(by_score)}

    def one(v: float) -> float:
        return _display_one_decimal(v)

    def cost(model: str) -> str:
        return f"{by_model[model]['costUsd']:.2f}"

    assert facts["nModels"] == len(board) == 57
    assert facts["hydrogenExact"] == one(by_model["gemini-4-hydrogen"]["exact"])
    assert facts["hydrogenRank"] == ranks["gemini-4-hydrogen"] == 1
    assert facts["solExact"] == one(by_model["gpt-6-sol"]["exact"])
    assert facts["solRank"] == ranks["gpt-6-sol"] == 2
    assert facts["sol62Exact"] == one(by_model["gpt-6.2-sol"]["exact"])
    assert facts["sol62Rank"] == ranks["gpt-6.2-sol"] == 3
    assert facts["astra62Exact"] == one(by_model["gpt-6.2-astra"]["exact"])
    assert facts["astra62Rank"] == ranks["gpt-6.2-astra"] == 4
    assert facts["opusRank"] == ranks["claude-opus-5.5"] == 5
    assert facts["terraExact"] == one(by_model["gpt-6.1-terra"]["exact"])
    assert facts["terraRank"] == ranks["gpt-6.1-terra"]
    assert facts["sol61Exact"] == one(by_model["gpt-6.1-sol"]["exact"])
    assert facts["sol61Rank"] == ranks["gpt-6.1-sol"]
    assert facts["neonExact"] == one(by_model["gemini-4-neon"]["exact"])
    assert facts["neonRank"] == ranks["gemini-4-neon"]
    assert facts["neonBoundedRank"] == bounded_ranks["gemini-4-neon"]
    assert facts["carbonExact"] == one(by_model["gemini-4-carbon"]["exact"])
    assert facts["carbonRank"] == ranks["gemini-4-carbon"]
    assert facts["argonExact"] == one(by_model["gemini-4-argon"]["exact"])
    assert facts["argonRank"] == ranks["gemini-4-argon"]

    for key, model in (
        ("carbonCost", "gemini-4-carbon"),
        ("hydrogenCost", "gemini-4-hydrogen"),
        ("neonCost", "gemini-4-neon"),
        ("argonCost", "gemini-4-argon"),
        ("sol62Cost", "gpt-6.2-sol"),
        ("astra62Cost", "gpt-6.2-astra"),
        ("sol61Cost", "gpt-6.1-sol"),
        ("terraCost", "gpt-6.1-terra"),
    ):
        assert facts[key] == cost(model), (key, model)

    # Compare against superseded release dashboard-data-20261111.
    then_payload = _payload_at(_release_root("dashboard-data-20261111"))
    then_rows = [
        row for row in then_payload["modelStats"] if row["condition"] == "no_tools"
    ]
    then_order = [
        row["model"]
        for row in sorted(
            then_rows, key=lambda x: (-x["exact"], -x["score"], x["model"])
        )
    ]
    then_exact = {row["model"]: row["exact"] for row in then_rows}
    incumbent_order = [
        row["model"] for row in board if row["model"] not in ADDS1125_NEW_MODELS
    ]
    assert incumbent_order == then_order
    for model, old_exact in then_exact.items():
        assert by_model[model]["exact"] == pytest.approx(old_exact, abs=1e-12), model
    moves = [ranks[model] - (index + 1) for index, model in enumerate(then_order)]
    assert sum(delta > 0 for delta in moves) == facts["incumbentsMovedDown"] == 52
    assert max(moves) == facts["maxPlacesDown"] == 5

    # Blank / ceiling-exhausted outputs and Carbon fast-household + scenario_099 checks.
    excluded = {
        (e["scenario_id"], e["variable"])
        for e in _load_json(EXCLUSIONS_PATH)["exclusions"]
    }
    refs = {}
    with REFERENCES_PATH.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            refs[(row["scenario_id"], row["variable"])] = float(row["value"])
    exhausted_all: Counter[str] = Counter()
    exhausted_scored: Counter[str] = Counter()
    exhausted_hh: dict[str, set[str]] = {m: set() for m in ADDS1125_NEW_MODELS}
    fast_scored = fast_right = 0
    s099_reasoning = 0.0
    with gzip.open(PREDICTIONS_PATH, "rt", encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            model = row["model"]
            sid, var = row["scenario_id"], row["variable"]
            if model in ADDS1125_NEW_MODELS:
                fs = row.get("failure_source") or ""
                if fs:
                    assert fs == "budget_exhausted_at_ceiling", (model, fs)
                    exhausted_all[model] += 1
                    exhausted_hh[model].add(sid)
                    if (sid, var) not in excluded:
                        exhausted_scored[model] += 1
            if model == "gemini-4-carbon" and sid in {"scenario_003", "scenario_089"}:
                if (sid, var) not in excluded:
                    fast_scored += 1
                    if (
                        row_hit_scores(var, float(row["prediction"]), refs[(sid, var)])[
                            "exact"
                        ]
                        == 1.0
                    ):
                        fast_right += 1
            if model == "gemini-4-carbon" and sid == "scenario_099":
                s099_reasoning += float(row["reasoning_tokens"] or 0.0)
    assert exhausted_all["gemini-4-carbon"] == facts["carbonBlank"] == 32
    assert len(exhausted_hh["gemini-4-carbon"]) == facts["carbonBlankHouseholds"] == 2
    assert exhausted_scored["gemini-4-carbon"] == facts["carbonExhaustedScored"] == 32
    assert exhausted_all["gemini-4-neon"] == facts["neonBlank"] == 66
    assert len(exhausted_hh["gemini-4-neon"]) == facts["neonBlankHouseholds"] == 3
    assert exhausted_scored["gemini-4-neon"] == facts["neonExhaustedScored"] == 63
    for clean_model in ("gemini-4-hydrogen", "gpt-6.2-sol", "gpt-6.2-astra"):
        assert exhausted_all[clean_model] == 0
    assert (fast_scored, fast_right) == (
        facts["carbonFastScored"],
        facts["carbonFastRight"],
    )
    assert round(s099_reasoning) == 16_381

    # Engine upgrade 2.60.0 -> 2.165.7 and sweep timing.
    meta = _load_json(REFERENCE_META_PATH)
    last_rev = meta["revisions"][-1]
    assert last_rev["kind"] == "engine_upgrade"
    assert last_rev["engine_version"] == f"policyengine-us {facts['engineVersion']}"
    assert facts["previousEngine"] == r.previous_policyengine_us_version
    assert facts["changedScored"] == len(last_rev["changed"]) == 2
    assert (
        facts["excludedRechecked"] == len(last_rev["excluded_outputs_rechecked"]) == 16
    )
    assert facts["excluded"] == len(excluded) == 50
    scored_outputs = int(r.scored_outputs_per_model_fmt.replace(",", ""))
    total_outputs = int(r.total_outputs_per_model_fmt.replace(",", ""))
    assert facts["scoredOutputs"] == scored_outputs == 1934
    assert facts["totalOutputs"] == total_outputs == 1984
    by_chg = {(c["scenario_id"], c["variable"]): c for c in last_rev["changed"]}
    ar = by_chg[("scenario_117", "state_income_tax_before_refundable_credits")]
    mn = by_chg[("scenario_122", "state_income_tax_before_refundable_credits")]
    assert facts["arPrev"] == f"{ar['previous']:,.2f}"
    assert facts["arNew"] == f"{ar['regenerated']:,.2f}"
    assert facts["mnPrev"] == f"{mn['previous']:,.2f}"
    assert facts["mnNew"] == f"{mn['regenerated']:,.2f}"
    timing_path = (
        ROOT
        / "reference_audit/2026-12-03-engine-upgrade/verification/sweep_timing.json"
    )
    timing = _load_json(timing_path)
    lead = by_model["gemini-4-hydrogen"]["exact"] - by_model["gpt-6-sol"]["exact"]
    assert facts["hydrogenLeadPts"] == f"{lead:.2f}"
    assert facts["excludedMovedFromPrev"] == 2
    assert timing["reference_sweep"]["first_output_at_utc"][:10] == facts["upgradedOn"]
    assert timing["pypi"]["read_at_utc"][:10] == facts["checkedOn"]
    assert timing["pypi"]["newest_at_read"] == facts["checkedEngine"]
    assert timing["publication_check"]["engine"] == facts["checkedEngine"]
    assert timing["publication_check"]["same"] == facts["totalOutputs"]

    # Judge provenance and triage wave.
    prov = _load_json(ROOT / "docs/adds1125/judge_provenance.json")
    verdicts = prov["verdicts"]
    assert len(verdicts) == facts["rejudged"] == 174
    days = sorted({v["judged_at_utc"][:10] for v in verdicts})
    assert " and ".join(days) == facts["judgedOn"]
    assert prov["counts"]["isolated: setup-token 2"] == facts["oauthJudgeCases"]
    assert prov["counts"]["isolated: first-party api_key"] == facts["apiJudgeCases"]
    adjs = _load_json(ADJUDICATIONS_PATH)["adjudications"]
    wave_1203 = [a for a in adjs if a["adjudicated_on"] == "2026-12-03"]
    assert len(wave_1203) == facts["triageOutputs"] == 2

    # Links resolve to committed paths.
    for entry in note["data"]:
        href = entry["href"]
        for prefix in (
            "https://github.com/PolicyEngine/policybench/blob/main/",
            "https://github.com/PolicyEngine/policybench/tree/main/",
        ):
            if href.startswith(prefix):
                assert (ROOT / href.removeprefix(prefix)).exists(), href


ERGO_NOTE = "2026-12-06-amazon-ergo-joins-the-board"
RELEASE_20261206 = "dashboard-data-20261206"


def test_release_20261206_note() -> None:
    """The 2026-12-06 Amazon Ergo 1.0 release note's scores, within-1% gap,
    near-miss breakdown, engine upgrade, incumbent shifts, judge provenance,
    and link claims follow from the frozen dashboard-data-20261206 snapshot
    and release dashboard-data-20261203."""
    from policybench.analysis import BINARY_PROGRAMS
    from policybench.paper_results import OPEN_WEIGHT_MODELS, PaperResults
    from policybench.spec import output_group_id

    note = _note(ERGO_NOTE)
    facts = note["facts"]
    if not _recompute_against_frozen_snapshot(note):
        return

    assert note["release"] == RELEASE_20261206
    assert note["boardSnapshot"] == facts["snapshotDate"] <= note["date"]
    assert note["slug"].startswith(note["date"])
    assert facts["engineVersion"] in note["title"]

    r = PaperResults()
    board = r.model_stats
    by_model = {row["model"]: row for row in board}
    ranks = {row["model"]: index + 1 for index, row in enumerate(board)}
    by_w1 = sorted(
        board, key=lambda row: (-row["within1pct"], -row["exact"], row["model"])
    )
    w1_ranks = {row["model"]: index + 1 for index, row in enumerate(by_w1)}
    by_score = sorted(board, key=lambda row: (-row["score"], row["model"]))
    bounded_ranks = {row["model"]: index + 1 for index, row in enumerate(by_score)}

    def one(v: float) -> float:
        return _display_one_decimal(v)

    assert facts["nModels"] == len(board) == 58
    assert facts["openWeightModels"] == sum(
        row["model"] in OPEN_WEIGHT_MODELS for row in board
    )
    assert facts["ergoExact"] == one(by_model["ergo-1.0"]["exact"])
    assert facts["ergoRank"] == ranks["ergo-1.0"] == 21
    assert facts["ergoWithin1"] == one(by_model["ergo-1.0"]["within1pct"])
    assert facts["ergoWithin1Rank"] == w1_ranks["ergo-1.0"] == 15
    assert facts["ergoBoundedRank"] == bounded_ranks["ergo-1.0"] == 20
    gap = by_model["ergo-1.0"]["within1pct"] - by_model["ergo-1.0"]["exact"]
    assert facts["ergoGapPts"] == f"{gap:.2f}"
    # Largest within1pct - exact gap on the entire 58-model board.
    assert max(board, key=lambda row: row["within1pct"] - row["exact"])["model"] == (
        "ergo-1.0"
    )
    assert facts["kimiExact"] == one(by_model["kimi-k3"]["exact"])
    assert facts["kimiRank"] == ranks["kimi-k3"]
    assert facts["kimiWithin1"] == one(by_model["kimi-k3"]["within1pct"])
    assert facts["inklingExact"] == one(by_model["inkling"]["exact"])
    assert facts["inklingRank"] == ranks["inkling"]
    assert facts["hydrogenExact"] == one(by_model["gemini-4-hydrogen"]["exact"])
    assert facts["solExact"] == one(by_model["gpt-6-sol"]["exact"])
    assert facts["sol62Exact"] == one(by_model["gpt-6.2-sol"]["exact"])
    assert facts["astra62Exact"] == one(by_model["gpt-6.2-astra"]["exact"])
    assert facts["opusExact"] == one(by_model["claude-opus-5.5"]["exact"])
    astra_lead = (
        by_model["gpt-6.2-astra"]["exact"] - by_model["claude-opus-5.5"]["exact"]
    )
    assert facts["astra62LeadOpus"] == f"{astra_lead:.2f}"
    assert facts["opusRank"] == ranks["claude-opus-5.5"]
    assert facts["ergoCost"] == f"{by_model['ergo-1.0']['costUsd']:.2f}"
    assert facts["ergoCostPerHh"] == f"{by_model['ergo-1.0']['costUsd'] / 100:.4f}"
    assert facts["ergoMedianSeconds"] == f"{by_model['ergo-1.0']['latencySeconds']:.1f}"
    assert facts["ergoLiveMedianSeconds"] == "78.6"
    assert (
        facts["ergoLiveInitial"]
        + facts["smokeCacheHits"]
        + facts["ergoEscalated"]
        + facts["ergoRepairs"]
        == facts["ergoCalls"]
    )

    # Verify spec facts.
    spec = _load_json(ROOT / "docs/ergo/spec.json")["runs"]["ergo"]
    assert facts["ergoStartBudget"] == spec["initial_completion_budget_tokens"]
    assert facts["ergoEscalated"] == spec["escalations"]
    assert facts["ergoCeiling"] == spec["completion_budget_ceiling"]
    assert facts["ergoExtraKeys"] == spec["responses_with_extra_properties"]
    assert facts["ergoCalls"] == spec["ledger_records"]
    assert facts["smokeCacheHits"] == len(spec["smoke_cache_hits"])

    # Verify within-1% near-miss counts and nonzero dollar breakdown.
    sp = r.dashboard["scenarioPredictions"]
    near_by_var: Counter[str] = Counter()
    fed_close = 0
    for vmap in sp.values():
        for var, mmap in vmap.items():
            row = mmap["ergo-1.0"]
            if row.get("scored") is False:
                continue
            if row["within1pct"] == 100 and row["exact"] != 100:
                near_by_var[var] += 1
                if (
                    var == "federal_income_tax_before_refundable_credits"
                    and 4.0 <= abs(row["prediction"] - row["groundTruth"]) <= 10.10
                ):
                    fed_close += 1
    assert sum(near_by_var.values()) == facts["ergoWithin1NotExact"] == 26
    assert (
        near_by_var["federal_income_tax_before_refundable_credits"]
        == (facts["ergoNearMissFed"])
    )
    assert near_by_var["snap"] == facts["ergoNearMissSnap"]
    assert near_by_var["payroll_tax"] == facts["ergoNearMissPayroll"]
    assert (
        near_by_var["state_income_tax_before_refundable_credits"]
        == (facts["ergoNearMissState"])
    )
    assert near_by_var["federal_refundable_credits"] == facts["ergoNearMissFedCredit"]
    assert fed_close == facts["ergoFedCloseCount"] == 13

    gw = r.dashboard["globalWeights"]["household"]
    grouped: dict[str, float] = {}
    for var, weight in gw.items():
        grp = output_group_id(var)
        grouped[grp] = grouped.get(grp, 0.0) + weight

    def nonzero_dollar_rates(model: str) -> tuple[float, float]:
        w_tot = w_ex = w_1 = 0.0
        for vmap in sp.values():
            scored = [
                (var, mmap)
                for var, mmap in vmap.items()
                if output_group_id(var) in grouped
                and not any(item.get("scored") is False for item in mmap.values())
            ]
            gc: Counter[str] = Counter(output_group_id(var) for var, _ in scored)
            raw = {
                var: grouped[output_group_id(var)] / gc[output_group_id(var)]
                for var, _ in scored
            }
            denom = sum(raw.values())
            for var, mmap in scored:
                item = mmap[model]
                if (
                    output_group_id(var) not in BINARY_PROGRAMS
                    and item["groundTruth"] != 0
                ):
                    w = raw[var] / denom / 100.0
                    w_tot += w
                    w_ex += w * (item["exact"] / 100.0)
                    w_1 += w * (item["within1pct"] / 100.0)
        return 100.0 * w_ex / w_tot, 100.0 * w_1 / w_tot

    ergo_nz_ex, ergo_nz_w1 = nonzero_dollar_rates("ergo-1.0")
    _, kimi_nz_w1 = nonzero_dollar_rates("kimi-k3")
    assert facts["ergoNonzeroExact"] == one(ergo_nz_ex)
    assert facts["ergoNonzeroWithin1"] == one(ergo_nz_w1)
    assert facts["kimiNonzeroWithin1"] == one(kimi_nz_w1)
    assert facts["ergoNonzeroTrailKimi"] == f"{kimi_nz_w1 - ergo_nz_w1:.2f}"

    # Compare against superseded release dashboard-data-20261203.
    then_payload = _payload_at(_release_root("dashboard-data-20261203"))
    then_rows = [
        row for row in then_payload["modelStats"] if row["condition"] == "no_tools"
    ]
    then_order = [
        row["model"]
        for row in sorted(
            then_rows, key=lambda x: (-x["exact"], -x["score"], x["model"])
        )
    ]
    then_exact = {row["model"]: row["exact"] for row in then_rows}
    incumbent_order = [row["model"] for row in board if row["model"] != "ergo-1.0"]
    assert incumbent_order == then_order
    assert len(then_order) == facts["priorModels"] == 57
    moved_down = sum(ranks[model] > index + 1 for index, model in enumerate(then_order))
    assert moved_down == facts["incumbentsMovedDown"] == 37
    changed_exact = {
        model
        for model, old_exact in then_exact.items()
        if abs(by_model[model]["exact"] - old_exact) > 1e-12
    }
    assert changed_exact == {"gemini-4-neon", "claude-opus-5", "grok-4.3"}
    assert len(then_order) - len(changed_exact) == facts["unchangedIncumbents"] == 54
    assert facts["neonPrevExact"] == f"{then_exact['gemini-4-neon']:.2f}"
    assert facts["neonExact"] == f"{by_model['gemini-4-neon']['exact']:.2f}"
    assert facts["neonRank"] == ranks["gemini-4-neon"]
    assert facts["opus5PrevExact"] == f"{then_exact['claude-opus-5']:.2f}"
    assert facts["opus5Exact"] == f"{by_model['claude-opus-5']['exact']:.2f}"
    assert facts["opus5Rank"] == ranks["claude-opus-5"]
    assert facts["grok43PrevExact"] == f"{then_exact['grok-4.3']:.2f}"
    assert facts["grok43Exact"] == f"{by_model['grok-4.3']['exact']:.2f}"
    assert facts["grok43Rank"] == ranks["grok-4.3"]

    # Engine upgrade 2.165.7 -> 2.173.0 and 2.175.0 publication check.
    meta = _load_json(REFERENCE_META_PATH)
    last_rev = meta["revisions"][-1]
    assert last_rev["kind"] == "engine_upgrade"
    assert last_rev["engine_version"] == f"policyengine-us {facts['engineVersion']}"
    assert facts["previousEngine"] == r.previous_policyengine_us_version
    assert facts["changedScored"] == len(last_rev["changed"]) == 2
    assert (
        facts["excludedRechecked"] == len(last_rev["excluded_outputs_rechecked"]) == 18
    )
    excluded = _load_json(EXCLUSIONS_PATH)["exclusions"]
    assert facts["excluded"] == len(excluded) == 50
    by_chg = {(c["scenario_id"], c["variable"]): c for c in last_rev["changed"]}
    wi1 = by_chg[("scenario_064", "state_income_tax_before_refundable_credits")]
    wi2 = by_chg[("scenario_091", "state_income_tax_before_refundable_credits")]
    assert facts["wi1Prev"] == f"{wi1['previous']:,.2f}"
    assert facts["wi1New"] == f"{wi1['regenerated']:,.2f}"
    assert facts["wi2Prev"] == f"{wi2['previous']:,.2f}"
    assert facts["wi2New"] == f"{wi2['regenerated']:,.2f}"
    timing = _load_json(
        ROOT
        / "reference_audit/2026-12-06-engine-upgrade/verification/sweep_timing.json"
    )
    assert timing["reference_sweep"]["first_output_at_utc"][:10] == facts["upgradedOn"]
    assert timing["pypi"]["read_at_utc"][:10] == facts["checkedOn"]
    assert timing["pypi"]["newest_at_read"] == facts["checkedEngine"]
    assert timing["publication_check"]["engine"] == facts["checkedEngine"]
    assert timing["publication_check"]["same"] == facts["totalOutputs"]

    # Judge provenance.
    prov = _load_json(ROOT / "docs/ergo/judge_provenance.json")
    assert len(prov["verdicts"]) == facts["rejudged"] == 175
    assert {v["judged_at_utc"][:10] for v in prov["verdicts"]} == {facts["judgedOn"]}
    restated_cases = _load_json(ROOT / "docs/ergo/judge_verdicts_20261206.json")[
        "cases"
    ]
    adjs = {
        f"{a['country']}__{a['scenario_id']}__{a['variable']}": a
        for a in _load_json(ADJUDICATIONS_PATH)["adjudications"]
    }
    flagged = [cid for cid, v in restated_cases.items() if v["reference_suspect"]]
    assert len(flagged) == facts["flaggedCurrent"] == 7
    assert (
        sum(bool(adjs[cid].get("excluded_from_scoring")) for cid in flagged)
        == (facts["flaggedExcluded"])
    )
    assert (
        sum(adjs[cid].get("reference_verdict") == "affirmed" for cid in flagged)
        == (facts["flaggedAffirmed"])
    )

    # Links resolve to committed paths.
    for entry in note["data"]:
        href = entry["href"]
        for prefix in (
            "https://github.com/PolicyEngine/policybench/blob/main/",
            "https://github.com/PolicyEngine/policybench/tree/main/",
        ):
            if href.startswith(prefix):
                assert (ROOT / href.removeprefix(prefix)).exists(), href


HELIUM_NOTE = "2026-12-20-gemini-helium-joins-the-board"
RELEASE_20261220 = "dashboard-data-20261220"
CLAUDE_56_NOTE = "*-claude-opus-5-6-and-claude-sonnet-5-6-with-a-new-answer-key.json"


def test_release_20261220_note() -> None:
    """The 2026-12-20 Gemini Helium release note's scores, ranks, run telemetry,
    miss breakdown, policyengine-us 2.239.12 upgrade, judge provenance, queued
    wording clause, and committed links follow from the frozen
    dashboard-data-20261220 snapshot and dashboard-data-20261219."""
    from policybench.paper_results import PaperResults

    note = _note(HELIUM_NOTE)
    facts = note["facts"]
    if not _recompute_against_frozen_snapshot(note):
        return

    assert note["release"] == RELEASE_20261220
    assert note["boardSnapshot"] == facts["snapshotDate"] <= note["date"]
    assert note["slug"].startswith(note["date"])

    r = PaperResults()
    board = r.model_stats
    by_model = {row["model"]: row for row in board}
    ranks = {row["model"]: index + 1 for index, row in enumerate(board)}
    by_w1 = sorted(
        board, key=lambda row: (-row["within1pct"], -row["exact"], row["model"])
    )
    w1_ranks = {row["model"]: index + 1 for index, row in enumerate(by_w1)}
    by_score = sorted(board, key=lambda row: (-row["score"], row["model"]))
    bounded_ranks = {row["model"]: index + 1 for index, row in enumerate(by_score)}

    def one(v: float) -> float:
        return _display_one_decimal(v)

    assert facts["nModels"] == len(board) == 60
    assert facts["heliumExact"] == one(by_model["gemini-helium"]["exact"])
    assert facts["heliumRank"] == ranks["gemini-helium"] == 1
    assert facts["heliumWithin1"] == one(by_model["gemini-helium"]["within1pct"])
    assert facts["heliumWithin1Rank"] == w1_ranks["gemini-helium"] == 2
    assert facts["heliumBounded"] == f"{by_model['gemini-helium']['score']:.1f}"
    assert facts["heliumBoundedRank"] == bounded_ranks["gemini-helium"] == 2
    assert facts["solExact"] == one(by_model["gpt-6-sol"]["exact"])
    assert facts["solRank"] == ranks["gpt-6-sol"] == 2
    assert (
        facts["heliumLeadSol"]
        == f"{by_model['gemini-helium']['exact'] - by_model['gpt-6-sol']['exact']:.2f}"
    )
    assert facts["hydrogenExact"] == one(by_model["gemini-4-hydrogen"]["exact"])
    assert facts["hydrogenRank"] == ranks["gemini-4-hydrogen"] == 3
    helium_exact = by_model["gemini-helium"]["exact"]
    assert facts["heliumLeadHydrogen"] == (
        f"{helium_exact - by_model['gemini-4-hydrogen']['exact']:.2f}"
    )
    assert facts["hydrogenWithin1"] == one(by_model["gemini-4-hydrogen"]["within1pct"])
    assert facts["hydrogenBounded"] == f"{by_model['gemini-4-hydrogen']['score']:.1f}"
    assert facts["astra62Exact"] == one(by_model["gpt-6.2-astra"]["exact"])
    assert facts["astra62Rank"] == ranks["gpt-6.2-astra"] == 4
    assert facts["astra63Exact"] == one(by_model["gpt-6.3-astra"]["exact"])
    assert facts["astra63Rank"] == ranks["gpt-6.3-astra"] == 5
    assert facts["sol62Exact"] == one(by_model["gpt-6.2-sol"]["exact"])
    assert facts["sol62Rank"] == ranks["gpt-6.2-sol"] == 6
    assert facts["opusExact"] == one(by_model["claude-opus-5.5"]["exact"])
    assert facts["opusRank"] == ranks["claude-opus-5.5"] == 7
    assert facts["neonRank"] == ranks["gemini-4-neon"]
    assert facts["carbonRank"] == ranks["gemini-4-carbon"]
    assert facts["heliumCost"] == f"{by_model['gemini-helium']['costUsd']:.2f}"
    assert (
        facts["heliumCostPerHh"] == f"{by_model['gemini-helium']['costUsd'] / 100:.4f}"
    )
    assert (
        facts["heliumMedianSeconds"]
        == f"{by_model['gemini-helium']['latencySeconds']:.1f}"
    )
    assert facts["hydrogenCost"] == f"{by_model['gemini-4-hydrogen']['costUsd']:.2f}"
    assert (
        facts["hydrogenMedianSeconds"]
        == f"{by_model['gemini-4-hydrogen']['latencySeconds']:.1f}"
    )
    assert facts["solCost"] == f"{by_model['gpt-6-sol']['costUsd']:.2f}"
    assert facts["solMedianSeconds"] == f"{by_model['gpt-6-sol']['latencySeconds']:.1f}"

    # Scored hits and misses by output group.
    sp = r.dashboard["scenarioPredictions"]
    scored_count = hits = misses = 0
    miss_by_group: Counter[str] = Counter()
    for vmap in sp.values():
        for var, mmap in vmap.items():
            row = mmap["gemini-helium"]
            if row.get("scored") is False:
                continue
            scored_count += 1
            if row["exact"] == 100:
                hits += 1
            else:
                misses += 1
                miss_by_group[var] += 1
    assert scored_count == facts["scoredOutputs"] == 1841
    assert hits == facts["heliumExactHits"] == 1807
    assert misses == facts["heliumMisses"] == 34
    assert miss_by_group["state_refundable_credits"] == facts["heliumMissStateCredits"]
    assert (
        miss_by_group["state_income_tax_before_refundable_credits"]
        == facts["heliumMissStateTax"]
    )
    assert miss_by_group["free_school_meals_eligible"] == facts["heliumMissFreeMeals"]
    assert miss_by_group["snap"] == facts["heliumMissSnap"]
    assert (
        sum(v for k, v in miss_by_group.items() if k.endswith("_medicaid_eligible"))
        == facts["heliumMissMedicaid"]
    )
    assert (
        miss_by_group["federal_income_tax_before_refundable_credits"]
        == facts["heliumMissFedTax"]
    )

    # Compare incumbents against dashboard-data-20261219.
    then_payload = _payload_at(_release_root("dashboard-data-20261219"))
    then_rows = [
        row for row in then_payload["modelStats"] if row["condition"] == "no_tools"
    ]
    then_order = [
        row["model"]
        for row in sorted(
            then_rows, key=lambda x: (-x["exact"], -x["score"], x["model"])
        )
    ]
    then_exact = {row["model"]: row["exact"] for row in then_rows}
    incumbent_order = [row["model"] for row in board if row["model"] != "gemini-helium"]
    assert incumbent_order == then_order
    changed_exact = {
        model
        for model, old_exact in then_exact.items()
        if abs(by_model[model]["exact"] - old_exact) > 1e-12
    }
    assert changed_exact == {"claude-fable-5.2", "gpt-6-astra"}

    # Engine upgrade 2.238.19 -> 2.239.12 and PyPI check.
    meta = _load_json(REFERENCE_META_PATH)
    last_rev = meta["revisions"][-1]
    assert last_rev["kind"] == "engine_upgrade"
    assert last_rev["engine_version"] == f"policyengine-us {facts['engineVersion']}"
    assert facts["previousEngine"] == r.previous_policyengine_us_version
    assert (
        facts["excludedRechecked"] == len(last_rev["excluded_outputs_rechecked"]) == 18
    )
    excluded = _load_json(EXCLUSIONS_PATH)["exclusions"]
    assert facts["excluded"] == len(excluded) == 143
    assert (
        facts["excludedHouseholds"] == len({e["scenario_id"] for e in excluded}) == 62
    )
    (mt_chg,) = last_rev["changed"]
    assert (mt_chg["scenario_id"], mt_chg["variable"]) == ("scenario_100", "tanf")
    assert facts["mtTanfPrev"] == f"{mt_chg['previous']:,.2f}"
    assert facts["mtTanfNew"] == f"{mt_chg['regenerated']:,.2f}"
    timing = _load_json(
        ROOT
        / "reference_audit/2026-12-20-engine-upgrade/verification/sweep_timing.json"
    )
    assert (
        timing["pypi"]["wheel_uploaded_at_utc"][facts["engineVersion"]][11:16] + " UTC"
        == facts["uploadedUtc"]
    )
    assert timing["pypi"]["read_at_utc"][:10] == facts["checkedOn"]
    assert timing["pypi"]["read_at_utc"][11:16] + " UTC" == facts["checkedUtc"]
    assert timing["pypi"]["newest_at_read"] == facts["engineVersion"]

    # Judge provenance & adjudications.
    prov = _load_json(ROOT / "docs/helium/judge_provenance.json")
    assert len(prov["verdicts"]) == facts["newJudgments"] == 96
    assert {v["judged_at_utc"][:10] for v in prov["verdicts"]} == {facts["judgedOn"]}
    assert (
        facts["carriedJudgments"] + facts["newJudgments"] == facts["totalJudgedCases"]
    )
    assert facts["totalJudgedCases"] == 682
    adjs = _load_json(ADJUDICATIONS_PATH)["adjudications"]
    assert len(adjs) == facts["adjudications"] == 150

    # Links resolve to committed paths.
    for entry in note["data"]:
        href = entry["href"]
        for prefix in (
            "https://github.com/PolicyEngine/policybench/blob/main/",
            "https://github.com/PolicyEngine/policybench/tree/main/",
        ):
            if href.startswith(prefix):
                assert (ROOT / href.removeprefix(prefix)).exists(), href


def test_claude_5_6_release_note() -> None:
    """The release note's facts recompute from the frozen payload of its release and
    from the last release's. ``_release_root`` finds both, also once a later release
    has superseded this one."""
    from policybench.paper_results import MODEL_DISPLAY_NAMES

    paths = list(NOTES_DIR.glob(CLAUDE_56_NOTE))
    if _frozen_release() == RELEASE_20261220:
        assert paths == []
        pytest.skip("the note comes with the release that it is about")
    (path,) = paths
    note = _load_json(path)
    facts = note["facts"]
    now = _payload_at(_release_root(note["release"]))
    then = _payload_at(_release_root(RELEASE_20261220))

    def exact(payload: dict) -> dict[str, float]:
        rows = [r for r in payload["modelStats"] if r["condition"] == "no_tools"]
        return {r["model"]: r["exact"] for r in rows}

    def scored(payload: dict) -> list[tuple[str, str]]:
        return [
            (scenario_id, variable)
            for scenario_id, outputs in payload["scenarioPredictions"].items()
            for variable, by_model in outputs.items()
            if any(entry["scored"] for entry in by_model.values())
        ]

    def federal_share(payload: dict) -> float:
        """The share of the score that federal income tax makes up, in percent."""
        weights = payload["globalWeights"]["household"]
        by_household: dict[str, dict[str, float]] = {}
        for scenario_id, variable in scored(payload):
            groups = by_household.setdefault(scenario_id, {})
            group = re.sub(
                r"^(?:head|spouse|(?:child|dependent)\d+)_", "person_", variable
            )
            groups[group] = weights[group]
        shares = [
            groups.get(FEDERAL_INCOME_TAX, 0) / sum(groups.values())
            for groups in by_household.values()
        ]
        return 100 * sum(shares) / len(shares)

    board, earlier = exact(now), exact(then)
    order = sorted(board, key=lambda model: -board[model])
    assert set(board) - set(earlier) == {"claude-opus-5.6", "claude-sonnet-5.6"}
    assert set(earlier) <= set(board)
    outputs = [v for by in now["scenarioPredictions"].values() for v in by]
    before = [v for by in then["scenarioPredictions"].values() for v in by]
    assert "This release leaves out none" in " ".join(_note_body_text(note))
    assert len(scored(now)) == len(outputs) == len(before)

    recomputed = {
        "nModels": len(board),
        "earlierModels": len(earlier),
        "opusExact": f"{board['claude-opus-5.6']:.1f}",
        "opusRank": order.index("claude-opus-5.6") + 1,
        "sonnetExact": f"{board['claude-sonnet-5.6']:.1f}",
        "sonnetRank": order.index("claude-sonnet-5.6") + 1,
        "second": MODEL_DISPLAY_NAMES[order[1]],
        "secondExact": f"{board[order[1]]:.1f}",
        "households": len(now["scenarioPredictions"]),
        "totalOutputs": len(outputs),
        "earlierDrops": len(before) - len(scored(then)),
        "severalAnswers": len(
            {
                (entry["scenarioId"], variable)
                for entry in now["referenceReadings"]
                for variable in entry["acceptedValues"]
            }
        ),
        "meanBefore": f"{sum(earlier.values()) / len(earlier):.2f}",
        "meanAfter": f"{sum(board[model] for model in earlier) / len(earlier):.2f}",
        "fedBefore": f"{federal_share(then):.2f}",
        "fedNow": f"{federal_share(now):.2f}",
    }
    # The facts that remain are the texts of the note's links.
    labels = {"openFacts", "fullAccount", "disclosures"}
    assert {k: v for k, v in facts.items() if k not in labels} == recomputed
    prefix = "https://github.com/PolicyEngine/policybench/blob/main/"
    for entry in note["data"]:
        if entry["href"].startswith(prefix):
            assert (ROOT / entry["href"].removeprefix(prefix)).exists(), entry["href"]


SCORE_DEFINITION = (
    "PolicyBench counts a dollar amount as right when it falls within $1 of "
    "the reference PolicyEngine computes, and an eligibility answer as right "
    "when it matches."
)
# "Weighted by household impact" leaves out who weights, so each note says
# it in a sentence of its own, most often this one, after the definition.
# The October 20 note gives its weighted scores before the definition, so
# its sentence names PolicyBench and the six scores it covers.
SCORE_WEIGHTING = "It weights each answer by household impact."


def _assert_score_definition() -> None:
    """The headline exact score, as ``row_hit_scores`` computes it: a dollar
    amount hits within $1 of the reference, and an eligibility flag hits only
    when it matches."""
    from policybench.analysis import BINARY_PROGRAMS, row_hit_scores

    assert row_hit_scores("snap", 100.0, 101.0)["exact"] == 1.0
    assert row_hit_scores("snap", 100.0, 101.5)["exact"] == 0.0
    assert "person_medicaid_eligible" in BINARY_PROGRAMS
    assert row_hit_scores("person_medicaid_eligible", 1.0, 1.0)["exact"] == 1.0
    assert row_hit_scores("person_medicaid_eligible", 1.0, 0.0)["exact"] == 0.0


def _assert_note_wording(note: dict, path: Path) -> None:
    parts = [note["title"], *_note_body_text(note)]
    text = " ".join(parts)
    for phrase in (
        "answers within $1",
        "of answers within",
        "weighted by household impact",
    ):
        assert phrase not in text.lower(), (path.name, phrase)
    # A percentage or share within $1 covers dollar amounts only, so the
    # title or sentence that gives one names them.
    for part in parts:
        for sentence in re.split(r'(?<=[.!?])\s+|(?<=[.!?]["\u201d\u2019)])\s+', part):
            if re.search(
                r"(?:\{\w+(?::\w+)?\}|\b\d+(?:\.\d+)?)%|(?i:\bshares?\b)", sentence
            ) and re.search(r"[Ww]ithin (?:a |one )?(?:\$1\b|dollar\b)", sentence):
                assert re.search(r"\bamounts\b", sentence), (path.name, sentence)
    # A note that gives a score as answers right also says, in the same
    # words as every other note, what PolicyBench counts as right, and
    # says how it weights the answers.
    if "of answers right" in text:
        assert SCORE_DEFINITION in text, path.name
    if SCORE_DEFINITION in text:
        assert "weights each answer by household impact" in text, path.name
    # Paragraph 0 doubles as the page description and the list blurb, so
    # the news leads, and the definition and the weighting close it, after
    # every sentence that leans on an earlier one.
    opening = note["paragraphs"][0]
    if SCORE_DEFINITION in opening:
        assert opening.endswith(f"{SCORE_DEFINITION} {SCORE_WEIGHTING}"), path.name


def test_no_note_gives_the_score_as_answers_within_one_dollar():
    """PolicyBench scores eligibility flags by exact match, not within $1. So no
    note gives an all-outputs score as answers within $1. A title or sentence
    that gives a percentage or a share within $1, or within a dollar, also
    names the amounts that figure covers. A note that gives a score as answers
    right defines it and says how PolicyBench weights the answers."""
    _assert_score_definition()
    for path in sorted(NOTES_DIR.glob("*.json")):
        _assert_note_wording(_load_json(path), path)


BLOCK_NOTE_PATH = ROOT / "app/tests/fixtures/note-blocks.json"


@pytest.fixture
def block_note() -> dict:
    return _load_json(BLOCK_NOTE_PATH)


def test_note_blocks_pass_both_checks(block_note: dict) -> None:
    _assert_note_placeholders(block_note)
    _assert_note_wording(block_note, BLOCK_NOTE_PATH)


def test_note_blocks_reject_unused_fact(block_note: dict) -> None:
    block_note["facts"]["unused"] = 1
    with pytest.raises(AssertionError, match="unused"):
        _assert_note_placeholders(block_note)


def _append_block_text(note: dict, field: str, text: str) -> None:
    # Keep the fixture's placeholders so every original fact is still used.
    heading, paragraph, table, _ = note["blocks"]
    target, key = {
        "heading": (heading, "text"),
        "lead": (paragraph, "lead"),
        "text": (paragraph, "text"),
        "caption": (table, "caption"),
        "column": (table["columns"], 0),
        "cell": (table["rows"][0]["cells"], 0),
        "footnote": (table, "footnote"),
    }[field]
    target[key] += f" {text}"


@pytest.mark.parametrize(
    "field", ["heading", "lead", "text", "caption", "column", "cell", "footnote"]
)
def test_note_blocks_reject_unknown_placeholder(block_note: dict, field: str) -> None:
    _append_block_text(block_note, field, "{missing}")
    with pytest.raises(AssertionError, match="missing"):
        _assert_note_placeholders(block_note)


@pytest.mark.parametrize("field", ["caption", "heading", "cell"])
def test_note_blocks_require_amounts_within_one_dollar(
    block_note: dict, field: str
) -> None:
    _append_block_text(block_note, field, "37% within $1")
    with pytest.raises(AssertionError, match=r"37% within \$1"):
        _assert_note_wording(block_note, BLOCK_NOTE_PATH)


def test_note_blocks_reject_banned_phrase_in_cell(block_note: dict) -> None:
    _append_block_text(block_note, "cell", "answers within $1")
    with pytest.raises(AssertionError, match=r"answers within \$1"):
        _assert_note_wording(block_note, BLOCK_NOTE_PATH)


def test_note_blocks_read_lead_and_text_together(block_note: dict) -> None:
    paragraph = block_note["blocks"][1]
    paragraph["lead"] = "37% fall"
    paragraph["text"] = "within $1."
    with pytest.raises(AssertionError, match=r"37% fall within \$1"):
        _assert_note_wording(block_note, BLOCK_NOTE_PATH)


def test_note_blocks_check_table_fields_separately(block_note: dict) -> None:
    table = block_note["blocks"][2]
    table["columns"][1] = "Within $1"
    del table["footnote"]
    _assert_note_wording(block_note, BLOCK_NOTE_PATH)


def test_note_blocks_require_score_definition_and_weighting(block_note: dict) -> None:
    _append_block_text(block_note, "cell", "37% of answers right")
    with pytest.raises(AssertionError, match=BLOCK_NOTE_PATH.name):
        _assert_note_wording(block_note, BLOCK_NOTE_PATH)
    table = block_note["blocks"][2]
    table["footnote"] = SCORE_DEFINITION
    with pytest.raises(AssertionError, match=BLOCK_NOTE_PATH.name):
        _assert_note_wording(block_note, BLOCK_NOTE_PATH)
    table["footnote"] += f" {SCORE_WEIGHTING}"
    _assert_note_wording(block_note, BLOCK_NOTE_PATH)


def test_note_blocks_reject_unknown_kind(block_note: dict) -> None:
    block_note["blocks"].append({"kind": "sidebar"})
    with pytest.raises(AssertionError, match="sidebar"):
        _assert_note_placeholders(block_note)


@pytest.mark.parametrize("field", ["heading", "paragraph", "table", "row"])
def test_note_blocks_reject_unknown_key(block_note: dict, field: str) -> None:
    heading, paragraph, table, _ = block_note["blocks"]
    target = {
        "heading": heading,
        "paragraph": paragraph,
        "table": table,
        "row": table["rows"][0],
    }[field]
    target["subtitle"] = "More puzzles"
    with pytest.raises(AssertionError, match="subtitle"):
        _assert_note_placeholders(block_note)


# Wording that commits PolicyBench to a later decision on the open questions,
# which no ruling has scheduled.
FABLE52_PROMISES = (
    "will decide",
    "will rule",
    "will recheck",
    "in a later release",
    "to a later release",
    "for a later release",
    "next release",
    "later ruling",
    "will be decided",
    "will be ruled",
)


def test_release_20261111_texts_promise_no_decision() -> None:
    """None of the release note, the wording review record, the judge-text
    errata and the car-loan audit holds a phrase that promises a later decision
    (FABLE52_PROMISES), and the note, the record and the audit each say that
    PolicyBench has set no date for deciding the open questions. The errata
    state no such status, so only the phrase check covers them."""
    note = _note(FABLE52_NOTE)
    texts = {
        "note": " ".join([note["title"], *note["paragraphs"]]),
        "wording_review.md": (FABLE52_DOCS / "wording_review.md").read_text(),
        "judge_text_errata.md": (FABLE52_DOCS / "judge_text_errata.md").read_text(),
        "car-loan README.md": (FABLE52_CAR_LOAN / "README.md").read_text(),
    }
    for name, text in texts.items():
        flat = re.sub(r"\s+", " ", text).lower()
        for promise in FABLE52_PROMISES:
            assert promise not in flat, (name, promise)
    for name in ("note", "wording_review.md", "car-loan README.md"):
        assert "set no date for deciding them" in texts[name], name


def test_no_note_holds_a_lead_marker():
    """No note carries a placeholder left for the release's lead ("[LEAD" or
    "LEAD:") in its title, paragraphs, facts or links."""
    for path in sorted(NOTES_DIR.glob("*.json")):
        raw = path.read_text()
        for marker in ("[LEAD", "LEAD:"):
            assert marker not in raw, (path.name, marker)
