"""Rebuild PolicyBench's US references on the newest policyengine-us (the seventh
engine upgrade, after release dashboard-data-20261206).

This builder sets the 2026 Minnesota joint minimum and extends the FY2026
SNAP hold to Arizona's standard medical deduction and California's standard
utility allowance before applying the archived conventions. Their original
assertions and the published module digests remain intact.

Rulings:
- Max, 2026-09-28: "we should be using the latest pe for this always!"
- Max, 2026-10-09: "yes i want to wait for hte fixed engine". A cell the new
  engine fixes is regenerated and its exclusion record removed (the #178
  precedent, cb312fd7).
- Rule 5: an excluded output keeps the value it was decided on; an excluded
  output that moves gets an excluded_rechecked entry.

Base (read from git, never from the checkout, whose snapshot holds whatever was
last installed): release 20261206 at BASE_COMMIT, i.e. its published references
and the 50-record exclusion record, each file pinned by sha256. No release is
being frozen with this build, so no release spec rules an exclusion: the
record this script edits is the base's own. The next board release installs
the build (reference_audit/2026-12-17-engine-upgrade/reference-build/); a release that
rules exclusions of its own applies them after installing it. The original
v1.1 frozen values (each change's "frozen") come from FROZEN_COMMIT.

Method: every output is computed on the installed policyengine-us with
reference_audit/2026-09-28/fixes/latest_final.py (the pre-freeze conventions and
the Maryland local-scope adapter), imported in place from --fixes-dir, with the
households built by reference_audit/2026-09-28/scripts/sweep.py's
build_situation. Every fix module's sha256 must equal the one the 2026-09-29
engine_upgrade revision records; latest_final.py, sweep.py and the sales tax
tables (r19_irs_sales_tax_2025.json, which latest_c_irs_sales_tax_2025.py reads
from its own directory) must each equal the bytes committed at BASE_COMMIT (the
tables as reference_audit/2026-09-22/fixes holds them).

A move is a change beyond the exact-match tolerance
(policybench.paper_results.moves_beyond_tolerance: more than $1 for an amount,
any change for a 0/1 flag), measured from the base's reference value. An
excluded output's reference is the value it was decided on, which can differ
from what the previous engine gave; such an output moves on every upgrade until
its record is removed, so each upgrade rechecks it. A scored output takes the
computed value; one that changes by $1 or less (more than EPS) is recorded as
engine_upgrade_within_1.

ACTIONS FILE (JSON; every list optional except where a move needs it):

  engine            "policyengine-us X.Y.Z"; must equal the installed release.
  previous_engine   Must equal the pinned base sidecar's last engine_upgrade
                    engine_version.
  date              UTC day of the build (YYYY-MM-DD): the revision's date, the
                    derivation's, and each new record's decided_on. The sidecar's
                    regenerated_at_utc must fall on it.
  draft             true for actions_from_cells.py's output; the builder
                    refuses a draft unless --allow-draft (rehearsals only).
  review, note      free text for reviewers; ignored.
  approved          [{scenario_id, variable, value, cause, basis}]: scored
                    outputs allowed to move; the engine must give value within
                    APPROVED_TOL (half a cent).
  regenerated_exclusions  [{scenario_id, variable, alternative_value,
                    tolerance, upstream, basis, target}]: excluded outputs
                    whose reference_engine_defect the new engine fixes.
                    alternative_value must be the record's; tolerance is at most
                    $1; upstream must name the fix ("to be filed" does not). The
                    engine must land within the tolerance of the audited
                    corrected value (a flag must equal it), which target says
                    how to know:
                      {"kind": "record"} (the default): the record's
                        alternative_value. Right when nothing else in the engine
                        has moved the output since the record was decided.
                      {"kind": "fix_modules", "modules": [file, ...],
                       "evidence": {"path", "sha256"}}: the record's audited fix
                        modules (reference_audit/2026-09-22/fixes, the bytes
                        committed at BASE_COMMIT, or this audit's own fixes/
                        as committed at HEAD), on a recent engine that still
                        has the defect. The evidence file (--evidence-request
                        mode, on that engine) gives the output there without and
                        with the modules; they must move it beyond the tolerance
                        (the defect was there), and the corrected value is the
                        target. On the new engine the builder applies the modules
                        again: they must move it by no more than the tolerance
                        (nothing is left to fix). A record decided on an older
                        engine needs this kind once other engine changes have
                        moved the output, because its alternative_value no longer
                        includes them.
                    The record is removed and the output scored at the engine
                    value.
  new_exclusions    [complete exclusion record]: scored outputs the new engine
                    moves onto an input the prompt does not state (for example
                    Indiana county). frozen_value must be the engine value
                    (within 1e-3), engine_version the new engine, decided_on the
                    date, and the alternative must differ beyond the tolerance.
  excluded_rechecked  [{scenario_id, variable, reason}]: excluded outputs that
                    move but stay excluded, keeping the decided value.

The builder refuses, listing every problem with exact engine values: an
unexplained move (scored or excluded), an approved output that does not move or
lands elsewhere, a regenerated output off its target or not an engine defect, a
new exclusion on an output that does not move, a rechecked output that does not
move, an entry on an unknown output, and an output named by two actions.

It writes to --out-dir:
  reference_outputs.csv   release 20261206's rows byte for byte, except each
                          changed row, whose value field is rewritten.
  reference_exclusions.json  release 20261206's record less the regenerated
                          records, with the new exclusions before the trailing
                          2026-09-29 audit record and one sentence appended to
                          the derivation naming the upgrade.
  reference_outputs.csv.meta.json  the base sidecar with the US bundle, csv
                          sha256 and regenerated_at_utc updated and a seventh
                          engine_upgrade revision appended; every earlier revision
                          is kept byte for byte.
  reference_traces.json   engine traces of every changed output.
  computed.csv            (also with --computed-csv, written before any refusal)
                          every output on the new engine, in sweep.py's columns.

Run (PYTHONPATH is the checkout; the fixes directory needs the sales tax tables):

  PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 PYTHONPATH=<checkout> \\
    <venv with policyengine-us X.Y.Z>/bin/python \\
    reference_audit/2026-12-17-engine-upgrade/scripts/build_references_upgrade.py \\
      --actions <actions.json> --out-dir <dir> [--fixes-dir <dir>] [--allow-draft]

or through scripts/sweep_timing.py run, which checks the engine first in the
same process.

EVIDENCE MODE (on a pre-fix engine, for "fix_modules" targets):

  ... build_references_upgrade.py --evidence-request <request.json> \\
      --evidence-out <evidence.json> [--fixes-dir <dir>]

The request is {"items": [{scenario_id, variable, modules: [file, ...]}]}. The
evidence file names the installed engine and every module's sha256, and gives
each item's engine_value (the pinned conventions alone) and corrected_value
(the conventions plus the modules, applied after them).
"""

from __future__ import annotations

import argparse
import copy
import csv
import datetime
import hashlib
import importlib.util
import io
import json
import math
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RUN = "paper/snapshot/20260501/runs/us_full_run_20260612_policyengine_4_16_1_populace"
# The squash merge of PR #329 on main, whose tree holds release 20261206.
BASE_COMMIT = "4246d1217d4a58cdf409789c03567c9a30a80fdd"
BASE_TRACES = (
    "reference_audit/2026-12-06-engine-upgrade/reference-build/reference_traces.json"
)
BASE_TRACES_SHA256 = "43a037f223dfbf5f47d12b0ec77a33e1bdc24717b8dc1f245f3b2548c273657f"
BASE_SHA256 = {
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
}
# Re-freeze on the 24-model board (#121): the snapshot's last commit holding the
# v1.1 frozen references, the bundle the 2026-09-29 builder read as "frozen".
FROZEN_COMMIT = "f108a959d91567c050a99d4d1d583904b3d5a809"
FROZEN_SHA256 = "b9136a15e285f9c02ba78bee854b8a3af180e280485512642c829e8ffd7d2368"
FIXES_REL = "reference_audit/2026-09-28/fixes"
FIXES = ROOT / FIXES_REL
HARNESS_REL = "reference_audit/2026-09-28/scripts/sweep.py"
HARNESS = ROOT / HARNESS_REL
FIX_ENTRY = "latest_final"
SALES_TAX_TABLES = "r19_irs_sales_tax_2025.json"
SALES_TAX_REL = f"reference_audit/2026-09-22/fixes/{SALES_TAX_TABLES}"
SALES_TAX_SOURCE = ROOT / SALES_TAX_REL
# The audited root-cause fix modules (2026-09-22): a "fix_modules" target
# applies them after the conventions.
AUDIT_FIXES_REL = "reference_audit/2026-09-22/fixes"
AUDIT_FIXES = ROOT / AUDIT_FIXES_REL
# This audit's own fix modules, for defects found after 2026-09-22 (none so
# far: no regeneration here needs a "fix_modules" target). A module that is not
# committed at BASE_COMMIT under AUDIT_FIXES_REL is read from here, at the bytes
# committed at HEAD: commit it before the evidence or the build runs. A target
# names such a module's path (fix_location); scripts/freeze_snapshot.py's
# verify_regeneration_target_pins holds the published pin to it.
LOCAL_FIXES_REL = "reference_audit/2026-12-17-engine-upgrade/fixes"
LOCAL_FIXES = ROOT / LOCAL_FIXES_REL
EVIDENCE_KIND = "regeneration_evidence"
# A fix module loads a sibling as Path(__file__).with_name("<file>"); those
# siblings run too, so they are pinned with it (module_dependencies, from
# policybench.fix_module_closure, which refuses any other way of loading one).
TARGET_RECORD = "record"
TARGET_FIX_MODULES = "fix_modules"
YEAR = 2026
EPS = 1e-6
FROZEN_TOL = 1e-3
APPROVED_TOL = 0.005
MAX_REGENERATION_TOL = 1.0
# The trailing record of 20261206's exclusion record: the 2026-09-29 audit's
# exclusion, which tests/test_reference_upgrade.py requires last.
AUDIT_TAIL = ("scenario_023", "head_medicaid_eligible")
ENGINE_DEFECT = "reference_engine_defect"
# A regeneration claims a released upstream fix and must name it.
UNNAMED_UPSTREAM = frozenset({"", "to be filed", "none", "unknown"})
ACTION_KEYS = frozenset(
    {
        "engine",
        "previous_engine",
        "date",
        "draft",
        "review",
        "note",
        "approved",
        "regenerated_exclusions",
        "new_exclusions",
        "excluded_rechecked",
    }
)
MN_JOINT_FLOOR = {
    "parameter": "gov.states.mn.tax.income.credits.marriage.minimum_taxable_income",
    "period": "2026",
    "value": 48_000,
    "basis": "verification/fix_ports.md",
}
SNAP_HOLDS = (
    {
        "parameter": (
            "gov.usda.snap.income.deductions.excess_medical_expense.standard.AZ"
        ),
        "period": "2026-10-01/2026-12-31",
        "value": 145,
        "basis": "verification/fix_ports.md",
    },
    {
        "parameter": "gov.usda.snap.income.deductions.utility.standard.main.CA",
        "period": "2026-10-01/2026-12-31",
        "value": 663,
        "basis": "verification/fix_ports.md",
    },
)
RULE = (
    "A scored reference follows from the stated facts and from law published before "
    "the 2026-07-03 reference freeze."
)
ENGINE_RULE = (
    "References come from the newest policyengine-us release when PolicyBench begins "
    "the reference sweep; at publication PolicyBench checks that the newest release "
    "gives the same values."
)
UPGRADE_RULE = (
    "Max, 2026-09-28: 'we should be using the latest pe for this always!'; and "
    "2026-10-09, on waiting for the release that fixes the engine defects behind "
    "PolicyBench's exclusions: 'yes i want to wait for hte fixed engine'. An "
    "excluded output whose engine defect the new release fixes, landing on its "
    "audited corrected value, is regenerated and its exclusion record removed (the "
    "#178 precedent); every other excluded output keeps the value it was decided on."
)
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
}

Key = tuple[str, str]


class Refusal(SystemExit):
    """The builder refuses to write references."""


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def dump_record(value: dict) -> str:
    """The serialization of the sidecar and the exclusion record."""
    return json.dumps(value, indent=2) + "\n"


def words(n: int) -> str:
    return NUMBER_WORDS.get(n, str(n))


def key_of(item: dict) -> Key:
    return (str(item["scenario_id"]), str(item["variable"]))


def engine_number(engine: str) -> str:
    prefix = "policyengine-us "
    if not engine.startswith(prefix):
        raise Refusal(f"engine must read 'policyengine-us X.Y.Z', not {engine!r}")
    return engine.removeprefix(prefix)


def engine_older(older: str, newer: str) -> bool:
    """Whether one 'policyengine-us X.Y.Z' release precedes another."""

    def parts(engine: str) -> tuple[int, ...]:
        return tuple(int(p) for p in engine_number(engine).split("."))

    return parts(older) < parts(newer)


def beyond(variable: str, before: float, after: float) -> bool:
    """A move beyond the exact-match tolerance, as the paper counts it."""
    from policybench.paper_results import moves_beyond_tolerance

    return moves_beyond_tolerance(variable, before, after)


# --- Base ------------------------------------------------------------------


def git_blob(commit: str, path: str, root: Path = ROOT) -> bytes:
    result = subprocess.run(
        [
            "git",
            "-c",
            "gc.auto=0",
            "--no-optional-locks",
            "-C",
            str(root),
            "show",
            f"{commit}:{path}",
        ],
        capture_output=True,
    )
    if result.returncode:
        raise Refusal(
            f"cannot read {path} at {commit[:12]} (fetch full history): "
            f"{result.stderr.decode().strip()}"
        )
    return result.stdout


@dataclass
class Row:
    key: Key
    fields: list[str]
    raw: str

    @property
    def value(self) -> float:
        return float(self.fields[2])


@dataclass
class ReferenceCsv:
    header_raw: str
    header: list[str]
    rows: list[Row]

    def values(self) -> dict[Key, float]:
        return {row.key: row.value for row in self.rows}


def physical_lines(text: str) -> list[str]:
    """Split on '\\n' only, each piece keeping its terminator."""
    lines = text.split("\n")
    out = [line + "\n" for line in lines[:-1]]
    if lines[-1]:
        out.append(lines[-1])
    return out


def parse_reference_csv(text: str) -> ReferenceCsv:
    """Rows with their raw text, so an unchanged row is written byte for byte."""
    lines = physical_lines(text)
    reader = csv.reader(iter(lines))
    records, used = [], 0
    for fields in reader:
        records.append((fields, "".join(lines[used : reader.line_num])))
        used = reader.line_num
    (header, header_raw), body = records[0], records[1:]
    if header[:3] != ["scenario_id", "variable", "value"]:
        raise Refusal(f"unexpected reference header {header}")
    rows = [Row((f[0], f[1]), f, raw) for f, raw in body]
    if len({row.key for row in rows}) != len(rows):
        raise Refusal("the reference CSV lists an output twice")
    return ReferenceCsv(header_raw, header, rows)


def format_row(fields: list[str]) -> str:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerow(fields)
    return buffer.getvalue()


def render_reference_csv(reference: ReferenceCsv, new_values: dict[Key, float]) -> str:
    """The base CSV with each output in new_values rewritten at that value."""
    parts = [reference.header_raw]
    for row in reference.rows:
        if row.key in new_values:
            fields = list(row.fields)
            fields[2] = repr(float(new_values[row.key]))
            raw = format_row(fields)
            if not row.raw.endswith("\n"):
                raw = raw.removesuffix("\n")
            parts.append(raw)
        else:
            parts.append(row.raw)
    return "".join(parts)


@dataclass
class Base:
    reference: ReferenceCsv
    meta: dict
    exclusions: dict
    scenarios_csv: str
    frozen: dict[Key, float]


def previous_engine(base_meta: dict) -> str:
    """Read the release engine from the SHA-256 pinned December 6 sidecar."""
    revisions = base_meta["revisions"]
    if (
        sum(r["kind"] == "engine_upgrade" for r in revisions) != 6
        or revisions[-1]["kind"] != "engine_upgrade"
    ):
        raise Refusal("the base must end with the sixth engine upgrade")
    return revisions[-1]["engine_version"]


def load_base(root: Path = ROOT) -> Base:
    """Release 20261206's references at BASE_COMMIT, each file pinned."""
    blobs = {}
    for name, pin in BASE_SHA256.items():
        raw = git_blob(BASE_COMMIT, f"{RUN}/{name}", root)
        if sha256_bytes(raw) != pin:
            raise Refusal(f"{name} at {BASE_COMMIT[:12]} does not match its pin")
        blobs[name] = raw.decode()
    if sha256_bytes(git_blob(BASE_COMMIT, BASE_TRACES, root)) != BASE_TRACES_SHA256:
        raise Refusal("the base reference traces do not match their pin")
    frozen_raw = git_blob(FROZEN_COMMIT, f"{RUN}/reference_outputs.csv", root)
    if sha256_bytes(frozen_raw) != FROZEN_SHA256:
        raise Refusal("the v1.1 frozen references do not match their pin")
    return Base(
        reference=parse_reference_csv(blobs["reference_outputs.csv"]),
        meta=json.loads(blobs["reference_outputs.csv.meta.json"]),
        exclusions=json.loads(blobs["reference_exclusions.json"]),
        scenarios_csv=blobs["scenarios.csv"],
        frozen=parse_reference_csv(frozen_raw.decode()).values(),
    )


# --- The plan ----------------------------------------------------------------


@dataclass
class Plan:
    problems: list[str] = field(default_factory=list)
    new_values: dict[Key, float] = field(default_factory=dict)
    changed: list[dict] = field(default_factory=list)
    within: list[dict] = field(default_factory=list)
    rechecked: list[dict] = field(default_factory=list)
    regenerated: list[dict] = field(default_factory=list)
    new_records: list[dict] = field(default_factory=list)


def _entries(actions: dict, name: str) -> dict[Key, dict]:
    entries: dict[Key, dict] = {}
    for item in actions.get(name, []):
        k = key_of(item)
        if k in entries:
            raise Refusal(f"{name} lists {k} twice")
        entries[k] = item
    return entries


def validate_actions(actions: dict, *, allow_draft: bool = False) -> None:
    unknown = set(actions) - ACTION_KEYS
    if unknown:
        raise Refusal(f"unknown actions keys {sorted(unknown)}")
    for name in ("engine", "previous_engine", "date"):
        if not isinstance(actions.get(name), str) or not actions[name]:
            raise Refusal(f"actions must name {name}")
    datetime.date.fromisoformat(actions["date"])
    engine_number(actions["engine"])
    if actions.get("draft") and not allow_draft:
        raise Refusal(
            "the actions file is a draft (actions_from_cells.py output): review "
            "every judgment call and set draft to false, or pass --allow-draft "
            "for a rehearsal"
        )
    lists = (
        "approved",
        "regenerated_exclusions",
        "new_exclusions",
        "excluded_rechecked",
    )
    # No two lists may share an output.
    seen: dict[Key, str] = {}
    for name in lists:
        for k in _entries(actions, name):
            if k in seen:
                raise Refusal(f"{k} is in both {seen[k]} and {name}")
            seen[k] = name


def target_modules(entry: dict) -> tuple[str, ...]:
    """The fix modules a regeneration's target names (none for a record)."""
    target = entry.get("target") or {}
    modules = target.get("modules") if isinstance(target, dict) else None
    if isinstance(modules, list) and all(isinstance(m, str) for m in modules):
        return tuple(modules)
    return ()


def regeneration_target(
    k: Key,
    entry: dict,
    record: dict,
    value: float,
    tolerance: float,
    *,
    engine: str,
    evidence: dict[str, dict],
    module_pins: dict[str, str],
    module_values: dict[tuple[Key, tuple[str, ...]], float],
    module_deps: dict[str, list[str]] | None = None,
) -> tuple[dict | None, list[str]]:
    """The audited corrected value a regenerated output must land on, and how
    it is known (the entry's target), or the problems that stop it. Pure."""
    target = entry.get("target", {"kind": TARGET_RECORD})
    if not isinstance(target, dict):
        return None, [f"regenerated {k}: target is not an object"]
    kind = target.get("kind")
    if kind == TARGET_RECORD:
        if set(target) != {"kind"}:
            return None, [f"regenerated {k}: a record target takes no other fields"]
        return {
            "kind": TARGET_RECORD,
            "value": float(record["alternative_value"]),
            "engine": record["engine_version"],
        }, []
    if kind != TARGET_FIX_MODULES:
        return None, [f"regenerated {k}: unknown target kind {kind!r}"]
    modules = target_modules(entry)
    problems = []
    if set(target) != {"kind", "modules", "evidence"}:
        problems.append(
            f"regenerated {k}: a fix_modules target takes kind, modules and evidence"
        )
    if not modules or len(set(modules)) != len(modules):
        problems.append(f"regenerated {k}: the target names no modules, or one twice")
    unpinned = [m for m in modules if m not in module_pins]
    if unpinned:
        problems.append(f"regenerated {k}: unknown fix modules {unpinned}")
    ref = target.get("evidence")
    doc = evidence.get(ref.get("path")) if isinstance(ref, dict) else None
    if doc is None:
        problems.append(f"regenerated {k}: the target's evidence is not loaded")
    if problems:
        return None, problems
    variable = k[1]
    if not engine_older(doc["engine"], engine):
        problems.append(
            f"regenerated {k}: the evidence is computed on {doc['engine']}, not an "
            f"engine older than {engine}; it must come from one that still has the "
            "defect"
        )
    stale = [m for m in modules if doc["modules"].get(m) != module_pins[m]]
    if stale:
        problems.append(f"regenerated {k}: the evidence ran other bytes of {stale}")
    items = [
        item
        for item in doc["items"]
        if key_of(item) == k and tuple(item["modules"]) == modules
    ]
    if len(items) != 1:
        problems.append(
            f"regenerated {k}: the evidence has {len(items)} items for {list(modules)}"
        )
        return None, problems
    item = items[0]
    before, corrected = float(item["engine_value"]), float(item["corrected_value"])
    dependencies = []
    for m in modules:
        for d in (module_deps or {}).get(m, []):
            if d not in modules and d not in dependencies:
                dependencies.append(d)
    unpinned = [
        d
        for d in dependencies
        if d not in module_pins or doc["modules"].get(d) != module_pins[d]
    ]
    if unpinned:
        problems.append(
            f"regenerated {k}: the evidence does not pin the siblings its modules "
            f"load, as committed: {unpinned}"
        )
    if not (math.isfinite(before) and math.isfinite(corrected)):
        problems.append(f"regenerated {k}: the evidence's values are not finite")
        return None, problems
    if not beyond(variable, before, corrected):
        problems.append(
            f"regenerated {k}: on {doc['engine']} the modules move it only "
            f"{before!r} -> {corrected!r}, so the evidence shows no defect"
        )
    after = module_values.get((k, modules))
    if after is None:
        problems.append(f"regenerated {k}: the modules were not applied on {engine}")
    elif (
        not math.isfinite(after)
        or abs(after - value) > tolerance
        or beyond(variable, value, after)
    ):
        problems.append(
            f"regenerated {k}: the audited fix still moves it on {engine}: "
            f"{value!r} -> {after!r}"
        )
    if problems:
        return None, problems
    return {
        "kind": TARGET_FIX_MODULES,
        "value": corrected,
        "engine": doc["engine"],
        "engine_value": before,
        "modules": [module_pin(m, module_pins) for m in modules],
        "dependencies": [module_pin(d, module_pins) for d in dependencies],
        "evidence": ref["path"],
        "evidence_sha256": ref["sha256"],
        "value_with_modules": after,
    }, []


def module_pin(name: str, module_pins: dict[str, str]) -> dict:
    """A target's pin of one module: its name and sha256, and its path when it
    is this audit's own (LOCAL_FIXES_REL), where the freeze finds it."""
    pin = {"module": name, "sha256": module_pins[name]}
    if is_local_fix(name):
        pin["path"] = f"{LOCAL_FIXES_REL}/{name}"
    return pin


def plan_upgrade(
    base: Base,
    actions: dict,
    computed: dict[Key, float],
    *,
    evidence: dict[str, dict] | None = None,
    module_pins: dict[str, str] | None = None,
    module_values: dict[tuple[Key, tuple[str, ...]], float] | None = None,
    module_deps: dict[str, list[str]] | None = None,
) -> Plan:
    """Decide every output's value and record; never raise on a move, collect
    every problem instead. Pure: no engine, no files. A "fix_modules" target
    reads its evidence (loaded and pinned by the caller), the modules' pins and
    their values on the new engine from the keyword arguments."""
    evidence = evidence or {}
    module_pins = module_pins or {}
    module_values = module_values or {}
    plan = Plan()
    engine = actions["engine"]
    date = actions["date"]
    board = base.reference.values()
    records = {key_of(r): r for r in base.exclusions["exclusions"]}
    excluded = set(records)
    approved = _entries(actions, "approved")
    regenerated = _entries(actions, "regenerated_exclusions")
    added = _entries(actions, "new_exclusions")
    rechecked = _entries(actions, "excluded_rechecked")
    if set(computed) != set(board):
        missing = sorted(set(board) - set(computed))[:5]
        extra = sorted(set(computed) - set(board))[:5]
        plan.problems.append(
            f"computed outputs differ: missing {missing} extra {extra}"
        )
    for name, entries in (
        ("approved", approved),
        ("regenerated_exclusions", regenerated),
        ("new_exclusions", added),
        ("excluded_rechecked", rechecked),
    ):
        for k in entries:
            if k not in board:
                plan.problems.append(f"{name} names {k}, which is not a reference")
    previous = previous_engine(base.meta)
    if actions["previous_engine"] != previous:
        plan.problems.append(
            f"previous_engine is {actions['previous_engine']}, not {previous}"
        )

    def change(k: Key, value: float, cause: str, basis: str) -> dict:
        return {
            "scenario_id": k[0],
            "variable": k[1],
            "frozen": float(base.frozen[k]),
            "previous": board[k],
            "regenerated": value,
            "cause": cause,
            "basis": basis,
        }

    within_basis = (
        f"Moves by $1 or less on {engine}; no score changes at the exact-match "
        "tolerance."
    )
    for row in base.reference.rows:
        k = row.key
        if k not in computed:
            continue
        value, old = float(computed[k]), board[k]
        if not math.isfinite(value):
            plan.problems.append(f"{k}: the engine gives a non-finite value {value!r}")
            continue
        moves = beyond(k[1], old, value)
        if k in excluded:
            for name, entries in (("approved", approved), ("new_exclusions", added)):
                if k in entries:
                    plan.problems.append(f"{name} names {k}, which is excluded")
            record = records[k]
            if k in regenerated:
                entry = regenerated[k]
                alternative = float(record["alternative_value"])
                tolerance = float(entry.get("tolerance", -1))
                if not math.isfinite(tolerance):
                    tolerance = -1.0
                if record["reason_code"] != ENGINE_DEFECT:
                    plan.problems.append(
                        f"regenerated {k} is {record['reason_code']}, not an engine "
                        "defect"
                    )
                    continue
                if abs(float(entry["alternative_value"]) - alternative) > EPS:
                    plan.problems.append(
                        f"regenerated {k}: alternative_value "
                        f"{entry['alternative_value']} is not the record's "
                        f"{alternative}"
                    )
                    continue
                if not 0 <= tolerance <= MAX_REGENERATION_TOL:
                    plan.problems.append(
                        f"regenerated {k}: tolerance {tolerance} outside [0, "
                        f"{MAX_REGENERATION_TOL}]"
                    )
                    continue
                target, problems = regeneration_target(
                    k,
                    entry,
                    record,
                    value,
                    tolerance,
                    engine=engine,
                    evidence=evidence,
                    module_pins=module_pins,
                    module_values=module_values,
                    module_deps=module_deps,
                )
                if problems:
                    plan.problems.extend(problems)
                    continue
                # A flag must equal its target; an amount must land within the
                # tolerance, which is at most the exact-match $1.
                aim = target["value"]
                if abs(value - aim) > tolerance or beyond(k[1], aim, value):
                    plan.problems.append(
                        f"regenerated {k} misses its audited target: engine "
                        f"{value!r}, target {aim!r} +/- {tolerance} "
                        f"({target['kind']})"
                    )
                    continue
                if not str(entry.get("basis", "")).strip():
                    plan.problems.append(f"regenerated {k} has no basis")
                    continue
                upstream = str(entry.get("upstream", "")).strip()
                if upstream.lower() in UNNAMED_UPSTREAM:
                    plan.problems.append(
                        f"regenerated {k} names no upstream fix ({upstream!r})"
                    )
                    continue
                if abs(value - old) > EPS:
                    plan.new_values[k] = value
                    plan.changed.append(
                        change(k, value, "regenerated_upstream_fix", entry["basis"])
                    )
                plan.regenerated.append(
                    {
                        "scenario_id": k[0],
                        "variable": k[1],
                        "root_cause": record["root_cause"],
                        "decided_on": record["decided_on"],
                        "kept_value": old,
                        f"value_on_{engine_number(engine).replace('.', '_')}": value,
                        "audited_alternative_value": alternative,
                        "target": target,
                        "regenerated": value,
                        "tolerance": tolerance,
                        "upstream": entry["upstream"],
                        "basis": entry["basis"],
                        "record": copy.deepcopy(record),
                    }
                )
                continue
            # Stays excluded: keeps the value it was decided on (rule 5).
            if moves:
                if k not in rechecked:
                    plan.problems.append(
                        f"excluded output moved without a recheck: {k}: "
                        f"{old!r} -> {value!r}"
                    )
                elif not str(rechecked[k].get("reason", "")).strip():
                    plan.problems.append(f"rechecked {k} has no reason")
                else:
                    plan.rechecked.append(
                        {
                            "scenario_id": k[0],
                            "variable": k[1],
                            "kept_value": old,
                            f"value_on_{engine_number(engine).replace('.', '_')}": (
                                value
                            ),
                            "reason": rechecked[k]["reason"],
                        }
                    )
            elif k in rechecked:
                plan.problems.append(
                    f"rechecked {k} does not move: {old!r} -> {value!r}"
                )
            continue
        # Scored in the base.
        for name, entries in (
            ("regenerated_exclusions", regenerated),
            ("excluded_rechecked", rechecked),
        ):
            if k in entries:
                plan.problems.append(f"{name} names {k}, which is scored")
        if k in added:
            record = added[k]
            problems = new_exclusion_problems(record, value, old, engine, date)
            if problems:
                plan.problems.extend(f"new exclusion {k}: {p}" for p in problems)
                continue
            plan.new_values[k] = value
            plan.new_records.append(copy.deepcopy(record))
            plan.changed.append(
                change(
                    k,
                    value,
                    f"excluded_{record['reason_code']}",
                    f"Newly excluded from scoring on {record['decided_on']} "
                    "(reference_exclusions.json): "
                    + str(
                        record.get("unlisted_input")
                        or record.get("root_cause")
                        or record["alternative_reading"]
                    ),
                )
            )
            continue
        if k in approved:
            entry = approved[k]
            if not moves:
                plan.problems.append(
                    f"approved {k} does not move: {old!r} -> {value!r}"
                )
                continue
            if not math.isfinite(float(entry["value"])) or (
                abs(value - float(entry["value"])) > APPROVED_TOL
            ):
                plan.problems.append(
                    f"approved {k}: engine {value!r} != approved {entry['value']!r}"
                )
                continue
            if (
                not str(entry.get("cause", "")).strip()
                or not str(entry.get("basis", "")).strip()
            ):
                plan.problems.append(f"approved {k} needs a cause and a basis")
                continue
            plan.new_values[k] = value
            plan.changed.append(change(k, value, entry["cause"], entry["basis"]))
            continue
        if moves:
            plan.problems.append(f"unreviewed move {k}: {old!r} -> {value!r}")
            continue
        if abs(value - old) > EPS:
            plan.new_values[k] = value
            plan.within.append(
                change(k, value, "engine_upgrade_within_1", within_basis)
            )
    plan.new_records.sort(key=key_of)
    return plan


def new_exclusion_problems(
    record: dict, value: float, old: float, engine: str, date: str
) -> list[str]:
    from policybench.reference_exclusions import (
        REASON_CODES,
        REQUIRED_FIELDS_BY_REASON,
    )

    variable = record["variable"]
    if record.get("reason_code") not in REASON_CODES:
        return [f"unknown reason_code {record.get('reason_code')!r}"]
    missing = [
        name
        for name in REQUIRED_FIELDS_BY_REASON[record["reason_code"]]
        if record.get(name) in (None, "")
    ]
    if missing:
        return [f"record missing {missing}"]
    problems = []
    if not beyond(variable, old, value):
        problems.append(f"the output does not move: {old!r} -> {value!r}")
    if abs(float(record["frozen_value"]) - value) > FROZEN_TOL:
        problems.append(f"frozen_value {record['frozen_value']!r} != engine {value!r}")
    if not beyond(
        variable, float(record["frozen_value"]), float(record["alternative_value"])
    ):
        problems.append("the alternative is within the exact-match tolerance")
    if record["engine_version"] != engine:
        problems.append(f"engine_version {record['engine_version']!r} != {engine!r}")
    if record["decided_on"] != date:
        problems.append(f"decided_on {record['decided_on']!r} != {date!r}")
    return problems


# --- Records -------------------------------------------------------------------


def upgrade_sentence(plan: Plan, actions: dict) -> str:
    """The derivation's sentence naming the upgrade."""
    engine, date = actions["engine"], actions["date"]
    number = engine_number(engine)
    parts = [
        f" On {date} the references moved from {actions['previous_engine']} to"
        f" {engine} with the same pre-freeze conventions"
        " (reference_audit/2026-12-17-engine-upgrade), and every output was"
        " recomputed there."
    ]
    n = len(plan.regenerated)
    if n == 1:
        parts.append(
            " The new engine fixes the defect behind one excluded output, which"
            " lands within $1 of its audited corrected value, so its record was"
            " removed and the output is scored again (the reference sidecar's seventh"
            " engine_upgrade revision lists it under regenerated_exclusions)."
        )
    elif n:
        parts.append(
            f" The new engine fixes the defects behind {words(n)} excluded outputs,"
            " each landing within $1 of its audited corrected value, so their"
            " records were removed and the outputs are scored again (the reference"
            " sidecar's seventh engine_upgrade revision lists them under"
            " regenerated_exclusions)."
        )
    n = len(plan.new_records)
    if n == 1:
        parts.append(
            " One scored output the new engine moved was excluded that day; its"
            f" record is computed on {number}."
        )
    elif n:
        parts.append(
            f" {words(n).capitalize()} scored outputs the new engine moved were"
            f" excluded that day; their records are computed on {number}."
        )
    n = len(plan.rechecked)
    if n == 1:
        parts.append(
            " Of the excluded outputs that stay excluded, one moved; it was"
            " re-reviewed and keeps the value it was decided on"
            " (excluded_outputs_rechecked)."
        )
    elif n:
        parts.append(
            f" Of the excluded outputs that stay excluded, {words(n)} moved; each"
            " was re-reviewed and keeps the value it was decided on"
            " (excluded_outputs_rechecked)."
        )
    else:
        parts.append(
            " No excluded output that stays excluded moved; each keeps the value it"
            " was decided on."
        )
    return "".join(parts)


def upgrade_exclusions(base_exclusions: dict, plan: Plan, actions: dict) -> dict:
    """The base record less the regenerated, the new records before the
    trailing audit record, and the derivation naming the upgrade."""
    doc = copy.deepcopy(base_exclusions)
    gone = {key_of(r) for r in plan.regenerated}
    records = [r for r in doc["exclusions"] if key_of(r) not in gone]
    tail = records[-1:] if records and key_of(records[-1]) == AUDIT_TAIL else []
    body = records[: len(records) - len(tail)]
    doc["exclusions"] = body + copy.deepcopy(plan.new_records) + tail
    doc["derivation"] = doc["derivation"] + upgrade_sentence(plan, actions)
    return doc


def upgrade_revision(
    plan: Plan,
    actions: dict,
    *,
    bundle: dict,
    fix_modules: list[dict],
    provenance: dict,
) -> dict:
    engine = actions["engine"]
    return {
        "date": actions["date"],
        "kind": "engine_upgrade",
        "root_cause": "engine_upgrade_policyengine_us_"
        + engine_number(engine).replace(".", "_"),
        "outputs": "every scored output",
        "rule": f"{RULE} {ENGINE_RULE} {UPGRADE_RULE}",
        "engine_version": engine,
        "previous_engine_version": actions["previous_engine"],
        "policyengine_py": (
            f"policyengine {bundle.get('policyengine_version')}, provenance only: its "
            "certified US bundle is policyengine-us "
            f"{bundle.get('bundled_model_version')}"
        ),
        "fix_modules": fix_modules,
        "parameter_holds": [MN_JOINT_FLOOR.copy(), *(h.copy() for h in SNAP_HOLDS)],
        "builder": (
            "reference_audit/2026-12-17-engine-upgrade/scripts/"
            "build_references_upgrade.py; households from "
            "policybench.scenarios.Scenario.to_pe_household through "
            "reference_audit/2026-09-28/scripts/sweep.py build_situation, as in the "
            "2026-09-29 upgrade"
        ),
        "provenance": provenance,
        "excluded_outputs_untouched": True,
        "excluded_outputs_rechecked": plan.rechecked,
        "regenerated_exclusions": plan.regenerated,
        "new_exclusions": [
            {
                "scenario_id": r["scenario_id"],
                "variable": r["variable"],
                "reason_code": r["reason_code"],
                "frozen_value": r["frozen_value"],
                "alternative_value": r["alternative_value"],
                "decided_on": r["decided_on"],
            }
            for r in plan.new_records
        ],
        "changed": plan.changed + plan.within,
    }


def upgrade_meta(
    base_meta: dict, revision: dict, *, csv_sha256: str, bundle: dict, now: str
) -> dict:
    meta = copy.deepcopy(base_meta)
    meta["policyengine_bundles"]["us"] = bundle
    meta["reference_csv_sha256"] = csv_sha256
    meta["regenerated_at_utc"] = now
    meta["revisions"].append(revision)
    return meta


def verify_outputs(
    base: Base,
    plan: Plan,
    csv_text: str,
    exclusions: dict,
    meta: dict,
) -> None:
    """The written records agree: the loader accepts the exclusion record, every
    excluded output carries its frozen value, every unchanged row keeps its
    bytes, and every earlier revision is kept as it was."""
    import tempfile

    import pandas as pd

    from policybench.reference_exclusions import (
        load_reference_exclusions,
        verify_exclusions_against_reference,
    )

    def check(condition: bool, message: str) -> None:
        if not condition:
            raise Refusal(f"written records disagree: {message}")

    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "reference_exclusions.json"
        path.write_text(dump_record(exclusions))
        loaded = load_reference_exclusions(path)
    verify_exclusions_against_reference(pd.read_csv(io.StringIO(csv_text)), loaded)
    written = parse_reference_csv(csv_text)
    check(
        [r.key for r in written.rows] == [r.key for r in base.reference.rows],
        "row order",
    )
    for old, new in zip(base.reference.rows, written.rows):
        if old.key in plan.new_values:
            check(new.value == plan.new_values[old.key], f"{old.key} value")
        else:
            check(new.raw == old.raw, f"{old.key} bytes")
    check(meta["revisions"][:-1] == base.meta["revisions"], "earlier revisions")
    check(
        sum(r["kind"] == "engine_upgrade" for r in meta["revisions"]) == 7
        and meta["revisions"][-1]["kind"] == "engine_upgrade",
        "the last revision must be the seventh engine upgrade",
    )
    check(
        dump_record({"r": meta["revisions"][:-1]})
        == dump_record({"r": base.meta["revisions"]}),
        "earlier revision bytes",
    )


@dataclass
class Written:
    csv_text: str
    exclusions: dict
    meta: dict
    traces: dict


def write_outputs(
    out_dir: Path,
    base: Base,
    plan: Plan,
    actions: dict,
    *,
    bundle: dict,
    fix_modules: list[dict],
    provenance: dict,
    traces: dict,
    now: str,
) -> Written:
    if now[:10] != actions["date"]:
        raise Refusal(
            f"regenerated_at_utc {now} does not fall on the actions date "
            f"{actions['date']}; pass --regenerated-at or redate the actions"
        )
    csv_text = render_reference_csv(base.reference, plan.new_values)
    exclusions = upgrade_exclusions(base.exclusions, plan, actions)
    revision = upgrade_revision(
        plan, actions, bundle=bundle, fix_modules=fix_modules, provenance=provenance
    )
    meta = upgrade_meta(
        base.meta,
        revision,
        csv_sha256=sha256_bytes(csv_text.encode()),
        bundle=bundle,
        now=now,
    )
    verify_outputs(base, plan, csv_text, exclusions, meta)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "reference_outputs.csv").write_text(csv_text)
    (out / "reference_exclusions.json").write_text(dump_record(exclusions))
    (out / "reference_outputs.csv.meta.json").write_text(dump_record(meta))
    (out / "reference_traces.json").write_text(json.dumps(traces, indent=1))
    return Written(csv_text, exclusions, meta, traces)


def write_computed(path: Path, base: Base, computed: dict[Key, float], states) -> None:
    """Every output on the new engine, in sweep.py's columns."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as sink:
        writer = csv.writer(sink, lineterminator="\n")
        writer.writerow(
            [
                "fix",
                "scenario_id",
                "state",
                "variable",
                "frozen",
                "recomputed",
                "delta",
                "moved",
            ]
        )
        for row in base.reference.rows:
            if row.key not in computed:
                continue
            value = float(computed[row.key])
            writer.writerow(
                [
                    FIX_ENTRY,
                    row.key[0],
                    states.get(row.key[0], ""),
                    row.key[1],
                    repr(row.value),
                    repr(value),
                    repr(value - row.value),
                    beyond(row.key[1], row.value, value),
                ]
            )


# --- Engine ------------------------------------------------------------------


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def fix_module_pins(base_meta: dict, fixes_dir: Path) -> list[dict]:
    """The modules latest_final.py composes, each the bytes the 2026-09-29
    revision pins, plus latest_final.py and the sales tax tables: the list the
    base's last engine_upgrade revision (2026-12-06) pins, which must be exactly
    that."""
    upgrades = [r for r in base_meta["revisions"] if r["kind"] == "engine_upgrade"]
    first = upgrades[0]
    expected = [e["module"] for e in first["fix_modules"]]
    expected += [f"{FIX_ENTRY}.py", SALES_TAX_TABLES]
    if [e["module"] for e in upgrades[-1].get("fix_modules", [])] != expected:
        raise Refusal(
            "the base's last engine_upgrade revision does not pin the 2026-09-29 "
            "modules plus latest_final.py and the sales tax tables"
        )
    entries = []
    for entry in first["fix_modules"]:
        path = fixes_dir / entry["module"]
        if not path.is_file() or sha256(path) != entry["sha256"]:
            raise Refusal(f"{path} is not the module the 2026-09-29 upgrade pins")
        entries.append(
            {
                "module": entry["module"],
                "path": f"reference_audit/2026-09-28/fixes/{entry['module']}",
                "sha256": entry["sha256"],
            }
        )
    # Pinned to the bytes committed at the base commit, not to FIXES: imported
    # in place, fixes_dir is FIXES and that comparison would be with itself.
    entry_path = fixes_dir / f"{FIX_ENTRY}.py"
    committed = git_blob(BASE_COMMIT, f"{FIXES_REL}/{FIX_ENTRY}.py")
    if not entry_path.is_file() or sha256(entry_path) != sha256_bytes(committed):
        raise Refusal(
            f"{entry_path} is not {FIX_ENTRY}.py as committed at {BASE_COMMIT[:12]}"
        )
    entries.append(
        {
            "module": f"{FIX_ENTRY}.py",
            "path": f"reference_audit/2026-09-28/fixes/{FIX_ENTRY}.py",
            "sha256": sha256(entry_path),
        }
    )
    tables = fixes_dir / SALES_TAX_TABLES
    if not tables.is_file():
        raise Refusal(
            f"{tables} is missing: latest_c_irs_sales_tax_2025.py reads it from its "
            f"own directory; copy {SALES_TAX_SOURCE.relative_to(ROOT)} beside the "
            "fixes"
        )
    committed_tables = git_blob(BASE_COMMIT, SALES_TAX_REL)
    if sha256(tables) != sha256_bytes(committed_tables) or sha256(
        SALES_TAX_SOURCE
    ) != sha256_bytes(committed_tables):
        raise Refusal(f"{tables} is not {SALES_TAX_REL} as committed")
    entries.append(
        {
            "module": SALES_TAX_TABLES,
            "path": f"reference_audit/2026-09-22/fixes/{SALES_TAX_TABLES}",
            "sha256": sha256(tables),
        }
    )
    return entries


def harness_pin(path: Path = HARNESS) -> dict:
    """sweep.py, whose build_situation builds every household, must be the
    bytes committed at the base commit."""
    committed = git_blob(BASE_COMMIT, HARNESS_REL)
    if not Path(path).is_file() or sha256(path) != sha256_bytes(committed):
        raise Refusal(f"{path} is not {HARNESS_REL} as committed at {BASE_COMMIT[:12]}")
    return {"path": HARNESS_REL, "sha256": sha256_bytes(committed)}


def hold_schedule_minimum(parameters):
    """Carry the 2025 joint floor through 2026, as the archived guard requires."""
    # policyengine-us #11929 takes $49,000 from the October 1, 2026 M1MA
    # draft, after the July 3 freeze. Keep the 2025 line 7 value alongside
    # the existing cap hold. The other three Minnesota checks still apply.
    marriage = parameters.gov.states.mn.tax.income.credits.marriage
    marriage.minimum_taxable_income.update(
        period=MN_JOINT_FLOOR["period"], value=MN_JOINT_FLOOR["value"]
    )
    return parameters


def hold_snap_fy2026(parameters, snap):
    """Extend the September 28 hold to two leaves absent from HOLD_NODES."""
    for hold in SNAP_HOLDS:
        path = hold["parameter"]
        try:
            leaf = snap._node(parameters, path)
        except KeyError as error:
            raise Refusal(f"missing SNAP parameter {path}") from error
        snap._hold_leaf(leaf)
        if leaf(snap.FY2026_LAST_DAY) != hold["value"]:
            raise Refusal(f"{path} September 30 value differs from the recorded hold")
    return parameters


def ported_reform(fixes_dir: Path):
    """Set the floor, extend the SNAP hold, then run every pinned fix and assertion."""
    original = load_module(f"upgrade_{FIX_ENTRY}", fixes_dir / f"{FIX_ENTRY}.py")
    snap = load_module("upgrade_snap_hold", fixes_dir / "latest_c_snap_hold_fy2026.py")

    class Ported(original.reform):
        def apply(self):
            self.modify_parameters(hold_schedule_minimum)
            self.modify_parameters(lambda p: hold_snap_fy2026(p, snap))
            original.reform.apply(self)

    return Ported


def compute_outputs(system, scenarios, programs, build_situation) -> dict[Key, float]:
    from policyengine_us import Simulation

    from policybench.ground_truth import _extract_person_value, _pe_variable_for_output
    from policybench.scenarios import scenario_from_dict
    from policybench.spec import expand_programs_for_scenario

    computed = {}
    for _, srow in scenarios.iterrows():
        scenario = scenario_from_dict(json.loads(srow["scenario_json"]))
        situation = build_situation(scenario)
        if scenario.id == "scenario_066":
            head = next(iter(situation["people"].values()))
            assert "weekly_hours_worked_before_lsr" in head, "builder hours mapping"
        sim = Simulation(tax_benefit_system=system, situation=situation)
        for variable in expand_programs_for_scenario(programs, scenario):
            pe_variable = _pe_variable_for_output(variable, "us")
            computed[(scenario.id, variable)] = float(
                _extract_person_value(
                    sim.calculate(pe_variable, YEAR), scenario, variable
                )
            )
    return computed


def module_dependencies(name: str, read) -> list[str]:
    """The sibling files a fix module loads, transitively, in discovery order;
    ``read(file)`` gives a file's bytes (as committed at BASE_COMMIT). Refuses
    a module whose closure cannot be established
    (policybench.fix_module_closure)."""
    from policybench.fix_module_closure import ClosureError, dependency_closure

    try:
        return dependency_closure(name, read)
    except ClosureError as error:
        raise Refusal(str(error)) from None


def fix_location(name: str) -> tuple[str, bytes]:
    """An audited fix file's repository path and committed bytes: under
    AUDIT_FIXES_REL as committed at BASE_COMMIT, or, for a module this audit
    adds (absent there), under LOCAL_FIXES_REL as committed at HEAD."""
    try:
        return f"{AUDIT_FIXES_REL}/{name}", git_blob(
            BASE_COMMIT, f"{AUDIT_FIXES_REL}/{name}"
        )
    except Refusal:
        pass
    try:
        return f"{LOCAL_FIXES_REL}/{name}", git_blob(
            "HEAD", f"{LOCAL_FIXES_REL}/{name}"
        )
    except Refusal:
        raise Refusal(
            f"{name} is neither in {AUDIT_FIXES_REL} at {BASE_COMMIT[:12]} nor "
            f"committed at HEAD in {LOCAL_FIXES_REL}"
        ) from None


def is_local_fix(name: str) -> bool:
    """Whether a fix module is this audit's own (fix_location); a name found
    in neither place is not."""
    try:
        return fix_location(name)[0].startswith(LOCAL_FIXES_REL + "/")
    except Refusal:
        return False


def committed_fix(name: str) -> bytes:
    """An audited fix file's committed bytes (fix_location)."""
    return fix_location(name)[1]


def fix_path(name: str, fixes_dir: Path = AUDIT_FIXES) -> Path:
    """Where a fix module is read from: ``fixes_dir`` for the 2026-09-22
    audit's modules, LOCAL_FIXES for this audit's own."""
    return (LOCAL_FIXES if is_local_fix(name) else Path(fixes_dir)) / name


def audit_module_pins(names, fixes_dir: Path = AUDIT_FIXES) -> dict[str, str]:
    """Each named audited fix module's sha256, and each sibling it loads
    (module_dependencies): the bytes committed at BASE_COMMIT under
    reference_audit/2026-09-22/fixes, or, for a module this audit adds, the
    bytes committed at HEAD under LOCAL_FIXES_REL (fix_location); and nothing
    else.

    A module loads its siblings from its own directory
    (Path(__file__).with_name), so each must be pinned from there: a sibling
    whose name resolves to the other folder (a local module loading a name
    the 2026-09-22 audit also has, say) is refused, since the pin would name
    a file other than the one that runs."""
    names = sorted(set(names))
    for name in list(names):
        home = PurePosixPath(fix_location(name)[0]).parent
        for dependency in module_dependencies(name, committed_fix):
            where = PurePosixPath(fix_location(dependency)[0]).parent
            if where != home:
                raise Refusal(
                    f"{name} loads {dependency} from {home}, but that name is "
                    f"pinned from {where}: a fix module's siblings must be "
                    "committed beside it"
                )
            if dependency not in names:
                names.append(dependency)
    pins = {}
    for name in sorted(set(names)):
        if Path(name).name != name or not name.endswith((".py", ".json")):
            raise Refusal(f"a fix module is a file name ending in .py, not {name!r}")
        rel, blob = fix_location(name)
        path = fix_path(name, fixes_dir)
        committed = sha256_bytes(blob)
        if not path.is_file() or sha256(path) != committed:
            where = BASE_COMMIT[:12] if rel.startswith(AUDIT_FIXES_REL) else "HEAD"
            raise Refusal(f"{path} is not {rel} as committed at {where}")
        pins[name] = committed
    return pins


def fix_module_parts(names, fixes_dir: Path = AUDIT_FIXES) -> tuple[list, list]:
    """The Reform classes and household patches of the named fix modules, in
    order (sweep.py's fix interface: a module defines reform, patch or both)."""
    reforms, patches = [], []
    for name in names:
        module = load_module(
            f"upgrade_fix_{Path(name).stem}", fix_path(name, fixes_dir)
        )
        reform = getattr(module, "reform", None)
        patch = getattr(module, "patch", None)
        if reform is None and patch is None:
            raise Refusal(f"{name} defines neither reform nor patch")
        if reform is not None:
            reforms.append(reform)
        if patch is not None:
            patches.append(patch)
    return reforms, patches


def corrected_system(final, reforms):
    """The pinned conventions, then each fix module's reform, as one system."""
    from policyengine_core.reforms import Reform
    from policyengine_us import CountryTaxBenefitSystem

    parts = (final, *reforms)

    class corrected(Reform):
        def apply(self):
            for part in parts:
                part.apply(self)

    return CountryTaxBenefitSystem(reform=corrected)


def compute_items(system, scenarios, keys, build_situation, patches=()) -> dict:
    """The named outputs on a system, households built as compute_outputs
    builds them and then edited by each patch in order."""
    from policyengine_us import Simulation

    from policybench.ground_truth import _extract_person_value, _pe_variable_for_output
    from policybench.scenarios import scenario_from_dict

    by_id = scenarios.set_index("scenario_id")
    out = {}
    for scenario_id in sorted({k[0] for k in keys}):
        scenario = scenario_from_dict(
            json.loads(by_id.loc[scenario_id, "scenario_json"])
        )
        situation = build_situation(scenario)
        for patch in patches:
            situation = patch(copy.deepcopy(situation), scenario)
        sim = Simulation(tax_benefit_system=system, situation=situation)
        for k in sorted(k for k in keys if k[0] == scenario_id):
            pe_variable = _pe_variable_for_output(k[1], "us")
            out[k] = float(
                _extract_person_value(sim.calculate(pe_variable, YEAR), scenario, k[1])
            )
    return out


def module_values_on(final, scenarios, requests, build_situation) -> dict:
    """Each (output, modules) request's value with the conventions and the
    modules applied, one system per module list."""
    values = {}
    by_modules: dict[tuple[str, ...], list[Key]] = {}
    for k, modules in requests:
        by_modules.setdefault(tuple(modules), []).append(k)
    for modules, keys in sorted(by_modules.items()):
        reforms, patches = fix_module_parts(modules)
        system = corrected_system(final, reforms)
        for k, value in compute_items(
            system, scenarios, keys, build_situation, patches
        ).items():
            values[(k, modules)] = value
    return values


def load_evidence(ref: dict) -> dict:
    """An evidence file a target names, at its pinned sha256."""
    if not isinstance(ref, dict) or set(ref) != {"path", "sha256"}:
        raise Refusal(f"a target's evidence is {{path, sha256}}, not {ref!r}")
    path = ROOT / ref["path"]
    if not path.is_file() or sha256(path) != ref["sha256"]:
        raise Refusal(f"{ref['path']} is missing or not the evidence its sha256 pins")
    doc = json.loads(path.read_text())
    if not isinstance(doc, dict) or doc.get("kind") != EVIDENCE_KIND:
        raise Refusal(f"{ref['path']} is not {EVIDENCE_KIND}")
    engine_number(doc.get("engine", ""))
    if not isinstance(doc.get("modules"), dict) or not isinstance(
        doc.get("items"), list
    ):
        raise Refusal(f"{ref['path']} lacks its modules or items")
    return doc


def write_evidence(request_path: Path, out_path: Path, fixes_dir: Path) -> dict:
    """Evidence mode: each requested output on the installed engine, with the
    pinned conventions alone and with its fix modules after them."""
    from importlib.metadata import version

    import pandas as pd

    request = json.loads(Path(request_path).read_text())
    items = request.get("items") if isinstance(request, dict) else None
    if not isinstance(items, list) or not items:
        raise Refusal('an evidence request is {"items": [...]} with one or more')
    base = load_base()
    board = base.reference.values()
    requests = []
    for item in items:
        k, modules = key_of(item), tuple(item.get("modules") or ())
        if k not in board or not modules:
            raise Refusal(f"evidence request {k}: not a reference, or no modules")
        requests.append((k, modules))
    if len(set(requests)) != len(requests):
        raise Refusal("an evidence request names an item twice")
    pins = audit_module_pins([m for _, modules in requests for m in modules])
    fix_module_pins(base.meta, fixes_dir)
    harness_pinned = harness_pin()
    harness = load_module("upgrade_sweep_harness", HARNESS)
    final = ported_reform(fixes_dir)

    from policyengine_us import CountryTaxBenefitSystem

    scenarios = pd.read_csv(io.StringIO(base.scenarios_csv))
    plain = compute_items(
        CountryTaxBenefitSystem(reform=final),
        scenarios,
        [k for k, _ in requests],
        harness.build_situation,
    )
    corrected = module_values_on(final, scenarios, requests, harness.build_situation)
    doc = {
        "kind": EVIDENCE_KIND,
        "engine": f"policyengine-us {version('policyengine-us')}",
        "policyengine_core": version("policyengine-core"),
        "computed_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "builder_sha256": sha256(Path(__file__)),
        "harness_sha256": harness_pinned["sha256"],
        "conventions": f"{FIXES_REL}/{FIX_ENTRY}.py",
        "base_commit": BASE_COMMIT,
        "modules": pins,
        "items": [
            {
                "scenario_id": k[0],
                "variable": k[1],
                "modules": list(modules),
                "engine_value": plain[k],
                "corrected_value": corrected[(k, modules)],
            }
            for k, modules in requests
        ],
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(dump_record(doc))
    return doc


def trace_outputs(system, scenarios, items, build_situation) -> dict:
    import types

    sys.modules.setdefault("litellm", types.ModuleType("litellm"))
    from policyengine_us import Simulation

    from policybench.case_reference_explanations import _find_target_tree, _render_trace
    from policybench.ground_truth import _pe_variable_for_output
    from policybench.scenarios import scenario_from_dict

    by_id = scenarios.set_index("scenario_id")
    traces = {}
    for item in items:
        scenario = scenario_from_dict(
            json.loads(by_id.loc[item["scenario_id"], "scenario_json"])
        )
        sim = Simulation(tax_benefit_system=system, situation=build_situation(scenario))
        sim.trace = True
        pe_variable = _pe_variable_for_output(item["variable"], "us")
        sim.calculate(pe_variable, YEAR)
        tree = _find_target_tree(sim.tracer.trees, pe_variable)
        traces[f"{item['scenario_id']}|{item['variable']}"] = {
            "pe_variable": pe_variable,
            "trace": "\n".join(_render_trace(tree)) if tree else "",
        }
    return traces


def main(argv: list[str] | None = None) -> None:
    from importlib.metadata import version

    import pandas as pd

    parser = argparse.ArgumentParser()
    parser.add_argument("--actions")
    parser.add_argument("--out-dir")
    parser.add_argument("--fixes-dir", default=str(FIXES))
    parser.add_argument("--computed-csv")
    parser.add_argument("--regenerated-at")
    parser.add_argument("--allow-draft", action="store_true")
    parser.add_argument("--evidence-request")
    parser.add_argument("--evidence-out")
    args = parser.parse_args(argv)

    if args.evidence_request or args.evidence_out:
        if not (args.evidence_request and args.evidence_out) or args.actions:
            parser.error("evidence mode takes --evidence-request and --evidence-out")
        doc = write_evidence(
            Path(args.evidence_request),
            Path(args.evidence_out),
            Path(args.fixes_dir).resolve(),
        )
        print(f"{doc['engine']}: {len(doc['items'])} items")
        for item in doc["items"]:
            print(
                f"  {item['scenario_id']} {item['variable']:46s} "
                f"{item['engine_value']:>11.2f} -> {item['corrected_value']:>11.2f}  "
                f"{'+'.join(item['modules'])}"
            )
        return
    if not (args.actions and args.out_dir):
        parser.error("a build takes --actions and --out-dir")

    actions_path = Path(args.actions)
    actions = json.loads(actions_path.read_text())
    validate_actions(actions, allow_draft=args.allow_draft)
    engine = engine_number(actions["engine"])
    installed = version("policyengine-us")
    if installed != engine:
        raise Refusal(f"need policyengine-us {engine}, have {installed}")

    base = load_base()
    fixes_dir = Path(args.fixes_dir).resolve()
    fix_modules = fix_module_pins(base.meta, fixes_dir)
    harness_pinned = harness_pin()
    harness = load_module("upgrade_sweep_harness", HARNESS)
    final = ported_reform(fixes_dir)

    from policyengine_us import CountryTaxBenefitSystem

    from policybench.policyengine_runtime import policyengine_release_bundle

    system = CountryTaxBenefitSystem(reform=final)
    scenarios = pd.read_csv(io.StringIO(base.scenarios_csv))
    computed = compute_outputs(
        system, scenarios, base.meta["programs"], harness.build_situation
    )
    states = dict(zip(scenarios["scenario_id"], scenarios["state"]))
    out = Path(args.out_dir)
    write_computed(
        Path(args.computed_csv or out / "computed.csv"), base, computed, states
    )
    targets = [
        entry
        for entry in actions.get("regenerated_exclusions", [])
        if isinstance(entry.get("target"), dict)
        and entry["target"].get("kind") == TARGET_FIX_MODULES
    ]
    evidence = {
        entry["target"]["evidence"]["path"]: load_evidence(entry["target"]["evidence"])
        for entry in targets
        if isinstance(entry["target"].get("evidence"), dict)
    }
    named = sorted({m for entry in targets for m in target_modules(entry)})
    module_pins = audit_module_pins(named)
    module_deps = {m: module_dependencies(m, committed_fix) for m in named}
    module_values = module_values_on(
        final,
        scenarios,
        [(key_of(entry), target_modules(entry)) for entry in targets],
        harness.build_situation,
    )
    plan = plan_upgrade(
        base,
        actions,
        computed,
        evidence=evidence,
        module_pins=module_pins,
        module_values=module_values,
        module_deps=module_deps,
    )
    if plan.problems:
        raise Refusal("refusing to write references:\n  " + "\n  ".join(plan.problems))

    traces = trace_outputs(
        system, scenarios, plan.changed + plan.within, harness.build_situation
    )
    now = (
        args.regenerated_at or datetime.datetime.now(datetime.timezone.utc).isoformat()
    )
    provenance = {
        "builder_sha256": sha256(Path(__file__)),
        "harness": harness_pinned["path"],
        "harness_sha256": harness_pinned["sha256"],
        "actions_sha256": sha256(actions_path),
        "base_commit": BASE_COMMIT,
        "policyengine_core": version("policyengine-core"),
    }
    written = write_outputs(
        out,
        base,
        plan,
        actions,
        bundle=policyengine_release_bundle("us"),
        fix_modules=fix_modules,
        provenance=provenance,
        traces=traces,
        now=now,
    )
    print(f"sha256 {written.meta['reference_csv_sha256']}")
    print(
        f"{len(plan.changed)} reviewed changes, {len(plan.within)} within $1, "
        f"{len(plan.regenerated)} regenerated exclusions, {len(plan.new_records)} new "
        f"exclusions, {len(plan.rechecked)} excluded outputs rechecked, "
        f"{len(written.exclusions['exclusions'])} exclusion records"
    )
    for c in plan.changed + plan.within:
        print(
            f"  {c['scenario_id']} {c['variable']:46s} {c['previous']:>11.2f} -> "
            f"{c['regenerated']:>11.2f}  {c['cause']}"
        )


if __name__ == "__main__":
    main()
