"""Rebuild PolicyBench's US references on the release's policyengine-us, drop the
outputs the rulings remove from scoring, and take back and correct the ones they name.

docs/claude56/release.json names the engine, the base release and this folder.
Nothing here types a version, a date, a tag or a count.

Base (read from git at release.json's base commit, never from the checkout, whose
snapshot holds whatever was last installed): the references, the sidecar, the
exclusion record and the households, each at the sha256 that commit's snapshot
manifest gives. The manifest must name release.json's base tag and payload. The
original v1.1 frozen values (each change's "frozen") come from FROZEN_COMMIT.

Method: every output is computed on the installed policyengine-us with
reference_audit/2026-09-28/fixes/latest_final.py (the pre-freeze conventions and
the Maryland local-scope adapter), imported in place from --fixes-dir, with the
2026 Minnesota joint minimum and the FY2026 SNAP holds the last two upgrades
carry, then with the conventions ADDED_CONVENTIONS lists, from this folder's fixes/,
and with the households built by reference_audit/2026-09-28/scripts/sweep.py's
build_situation. Every September fix module's sha256 must equal the one the 2026-09-29
engine_upgrade revision records, and each added one's the sha256 its line gives.
latest_final.py, sweep.py and the sales tax tables (r19_irs_sales_tax_2025.json,
which latest_c_irs_sales_tax_2025.py reads from its own directory) must each equal
the bytes committed at the base commit.

What the build does with each output:

  Scored, and the engine gives the base's value to within one cent: the reference
  takes the engine's value.

  Scored, and it moves by more than one cent, or a yes/no answer flips: the build
  stops, unless rulings.json corrects that output by name.

  Corrected by a ruling: the reference takes the ruling's new value. The old value
  must be the base's, and the engine must give, to the cent, what the ruling says it
  gives. A ruling can also keep the base's value where the engine gives another one.
  The row then keeps its bytes, and the sidecar lists the output with the engine's
  value.

  Returned by a ruling: its record goes, whole, to the sidecar's
  returned_exclusions, and the output is scored like any other.

  Dropped by a ruling: it keeps the base's value, and its record gives the other
  reading's value. The evidence must start from the same value.

  Already dropped: it keeps the value it was decided on. If the engine gives another
  amount to the cent, the sidecar says so. If the engine's value also changed since
  the last engine, the build stops until rulings.json gives a person's reason for
  keeping it dropped.

One cent of its own movement is all an uncorrected reference may have. Whether the
engine gives a stated amount is another question: both are rounded to the cent and
have to be equal (policybench/cents.py).

A build computes the references. It doesn't compute the other accepted answers in
reference_readings.json, so that record has to say, as "engine", which engine they
were worked out with. A build on another engine stops, unless
verification/accepted_answers_check.json says that every reading behind them ran again
on this one with the same results (policybench/accepted_engines.py). The sidecar's
accepted_readings repeats the first as engine_version and the second under run_again.

ACTIONS FILE (JSON, written by board_exclusions.py). A draft names the engine, the
previous engine and the date and decides nothing. It runs with --allow-draft,
writes computed.csv and exits 1. A final file also pins the approved list, the
ruling record, its evidence, the readings, the engine's values for them, the public
wording and the readings record, and carries the records, rechecks, returns and
corrections that follow from them. The builder derives the final file again and
refuses any other.

It writes to --out-dir:
  reference_outputs.csv   the base's rows byte for byte, except the value field of
                          a row that moved by up to one cent or was corrected.
  reference_exclusions.json  the base's records less the returned ones, with the new
                          ones before the trailing 2026-09-29 audit record, or last
                          where that one has returned; the rule rulings.json gives;
                          and a derivation that names this upgrade.
  reference_readings.json  the audit folder's own, byte for byte, once every first
                          row is the new reference.
  reference_outputs.csv.meta.json  the base sidecar with the US bundle, csv sha256
                          and regenerated_at_utc updated and one engine_upgrade
                          revision appended. Every earlier revision keeps its bytes.
  reference_traces.json   engine traces of every changed output.
  computed.csv            (also with --computed-csv, written before any refusal)
                          every output on the new engine, in sweep.py's columns.

board_exclusions.release_drops then checks the written record against rulings.json.

Run it through sweep_timing.py run, which checks the engine first in the same
process, or directly:

  PYTHONPATH=<checkout> <venv with that engine>/bin/python \\
    build_references_upgrade.py --actions <final_actions.json> \\
      --list <the approved list> --out-dir <dir>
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
AUDIT = HERE.parent
ROOT = AUDIT.parents[1]
AUDIT_REL = f"reference_audit/{AUDIT.name}"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from policybench.accepted_engines import (  # noqa: E402
    AcceptedEnginesError,
    accepted_engines,
    said,
)
from policybench.cents import same_to_the_cent  # noqa: E402
from policybench.strict_records import RecordError  # noqa: E402


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


drops = load_module("board_exclusions_for_builder", HERE / "board_exclusions.py")
FACTS = drops.load_release_facts(drops.FACTS_PATH)
CENT = drops.CENT
key_of = drops.key_of

RUN_NAME = "us_full_run_20260612_policyengine_4_16_1_populace"
RUN = f"paper/snapshot/20260501/runs/{RUN_NAME}"
MANIFEST = "paper/snapshot/20260501/manifest.json"
BASE_COMMIT = FACTS.base_commit
BASE_FILES = (
    "reference_outputs.csv",
    "reference_outputs.csv.meta.json",
    "reference_exclusions.json",
    "scenarios.csv",
)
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
# The conventions this upgrade adds to the September ones, in the order they apply. To
# leave one out, delete its line: the build, the two evidence scripts, the sidecar's
# pins and the count of conventions all follow this list. Each is a module in
# ADDED_FIXES at the sha256 given here, so editing one means editing this file too, and
# every record that pins this file goes out of date with it.
ADDED_FIXES = AUDIT / "fixes"
ADDED_CONVENTIONS = {
    "latest_c_irs_local_sales_tax_2025": (
        "2fd2bb9d74c9c6a0fca89251689ba11d67750cd17547466cf2c647dbbb25bc2e"
    ),
    "latest_c_ar_published_2026": (
        "e587c57c571270c9f12a69153b58c688d6075327b7c5c62827931e2e5b91f89e"
    ),
}
HOLD_BASIS = "reference_audit/2026-12-18-engine-upgrade/verification/fix_ports.md"
MN_JOINT_FLOOR = {
    "parameter": "gov.states.mn.tax.income.credits.marriage.minimum_taxable_income",
    "period": "2026",
    "value": 48_000,
    "basis": HOLD_BASIS,
}
SNAP_HOLDS = (
    {
        "parameter": (
            "gov.usda.snap.income.deductions.excess_medical_expense.standard.AZ"
        ),
        "period": "2026-10-01/2026-12-31",
        "value": 145,
        "basis": HOLD_BASIS,
    },
    {
        "parameter": "gov.usda.snap.income.deductions.utility.standard.main.CA",
        "period": "2026-10-01/2026-12-31",
        "value": 663,
        "basis": HOLD_BASIS,
    },
)
YEAR = 2026
# The trailing record: the 2026-09-29 audit's exclusion, which
# tests/test_reference_upgrade.py requires last.
AUDIT_TAIL = ("scenario_023", "head_medicaid_eligible")
DRAFT_KEYS = {"engine", "previous_engine", "date", "draft"}
FINAL_KEYS = DRAFT_KEYS | {
    "rehearsal",
    "list_sha256",
    "decisions_sha256",
    "evidence_sha256",
    "public_text_sha256",
    "readings_sha256",
    "alternative_values_sha256",
    "reference_readings_sha256",
    "ruled_exclusions",
    "excluded_rechecked",
    "returned_exclusions",
    "corrected",
    "rule",
}
RULE = (
    "A scored reference follows from the stated facts and from law published before "
    "the 2026-07-03 reference freeze."
)
ENGINE_RULE = (
    "References come from the newest policyengine-us release when PolicyBench begins "
    "the reference sweep; at publication PolicyBench checks that the newest release "
    "gives the same values in that sweep. The sweep does not recompute the other "
    "accepted answers: accepted_readings names the engine they were worked out with "
    "and, where that isn't this one, the run that gave the same results on this one."
)
UPGRADE_RULE = (
    "Each board release uses the newest policyengine-us. A new engine that moves a "
    "scored reference by more than one cent stops this release, unless a ruling "
    "names that reference and corrects it or keeps its value. Every excluded output "
    "keeps the value it was decided on."
)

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


def counted(n: int, one: str, many: str) -> str:
    words = "no one two three four five six seven eight nine ten".split()
    return f"{words[n] if n < len(words) else n} {one if n == 1 else many}"


def sentence(text: str) -> str:
    return f" {text[:1].upper()}{text[1:]}"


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
    # Every output on the base's engine: its build's computed.csv.
    previous: dict[Key, float]
    explanations_sha256: str


def last_upgrade(meta: dict) -> dict:
    """The sidecar's last revision, which must be an engine upgrade."""
    revision = meta["revisions"][-1]
    if revision["kind"] != "engine_upgrade":
        raise Refusal("the base sidecar doesn't end with an engine upgrade")
    return revision


def previous_engine(meta: dict) -> str:
    return last_upgrade(meta)["engine_version"]


def previous_grid(meta: dict, root: Path = ROOT) -> dict[Key, float]:
    """The base engine's value for every output, from the build its sidecar names,
    at the sha256 that build's timing record gives."""
    revision = last_upgrade(meta)
    folder = PurePosixPath(revision["builder"].split(";")[0]).parents[1]
    timing = json.loads(
        git_blob(BASE_COMMIT, f"{folder}/verification/sweep_timing.json", root)
    )["final_build"]
    raw = git_blob(BASE_COMMIT, f"{folder}/reference-build/computed.csv", root)
    if (
        timing["engine"] != engine_number(revision["engine_version"])
        or timing["build_sha256"]["computed.csv"] != sha256_bytes(raw)
        or timing["build_sha256"]["reference_outputs.csv"]
        != meta["reference_csv_sha256"]
    ):
        raise Refusal(f"{folder}'s computed.csv isn't the base build's")
    return {
        key_of(row): float(row["recomputed"])
        for row in csv.DictReader(io.StringIO(raw.decode()))
    }


def base_manifest(root: Path = ROOT) -> dict:
    """The base commit's snapshot manifest, which must be release.json's base."""
    manifest = json.loads(git_blob(BASE_COMMIT, MANIFEST, root))
    artifact = manifest["published_dashboard_artifact"]
    if (artifact["tag"], artifact["sha256"]) != (FACTS.base_tag, FACTS.base_sha256):
        raise Refusal(
            f"{BASE_COMMIT[:12]} holds {artifact['tag']}, and release.json names "
            f"{FACTS.base_tag} (or another payload)"
        )
    return manifest


def base_pins(manifest: dict | None = None) -> dict[str, str]:
    """The sha256 of each of the base release's reference files."""
    manifest = manifest or base_manifest()
    return manifest["source_run_artifacts"][RUN_NAME]["files"]


def load_base(root: Path = ROOT) -> Base:
    """The base release's reference files, each at its manifest's sha256."""
    manifest = base_manifest(root)
    pins = base_pins(manifest)
    blobs = {}
    for name in BASE_FILES:
        raw = git_blob(BASE_COMMIT, f"{RUN}/{name}", root)
        if sha256_bytes(raw) != pins[name]:
            raise Refusal(f"{name} at {BASE_COMMIT[:12]} does not match its pin")
        blobs[name] = raw.decode()
    frozen_raw = git_blob(FROZEN_COMMIT, f"{RUN}/reference_outputs.csv", root)
    if sha256_bytes(frozen_raw) != FROZEN_SHA256:
        raise Refusal("the v1.1 frozen references do not match their pin")
    meta = json.loads(blobs["reference_outputs.csv.meta.json"])
    return Base(
        reference=parse_reference_csv(blobs["reference_outputs.csv"]),
        meta=meta,
        exclusions=json.loads(blobs["reference_exclusions.json"]),
        scenarios_csv=blobs["scenarios.csv"],
        frozen=parse_reference_csv(frozen_raw.decode()).values(),
        previous=previous_grid(meta, root),
        explanations_sha256=manifest["audit_annotation_artifacts"]["files"][
            "us_case_reference_explanations.csv"
        ],
    )


def key_context(base: Base) -> dict:
    """What board_exclusions.final_actions needs to know about the base."""
    return {
        "base_values": base.reference.values(),
        "base_records": base.exclusions["exclusions"],
        "base_revision": last_upgrade(base.meta),
        "previous": base.previous,
    }


# --- The plan ----------------------------------------------------------------


@dataclass
class Plan:
    problems: list[str] = field(default_factory=list)
    new_values: dict[Key, float] = field(default_factory=dict)
    # Scored outputs that moved, each by one cent or less or by a ruling, and the ones
    # whose value a ruling keeps against the engine's.
    changed: list[dict] = field(default_factory=list)
    rechecked: list[dict] = field(default_factory=list)
    new_records: list[dict] = field(default_factory=list)

    @property
    def corrected(self) -> list[dict]:
        """The changes a ruling names. Only those cite an authority."""
        return [change for change in self.changed if "authorities" in change]

    @property
    def kept(self) -> list[dict]:
        """The corrections that keep the base's value against the engine's."""
        return [c for c in self.corrected if c["regenerated"] == c["previous"]]


def validate_actions(actions: dict, *, allow_draft: bool = False) -> None:
    draft = actions.get("draft")
    keys = DRAFT_KEYS if draft is True else FINAL_KEYS
    if draft not in (True, False) or set(actions) != keys:
        raise Refusal(f"the actions file must hold exactly {sorted(keys)}")
    datetime.date.fromisoformat(actions["date"])
    if not engine_older(actions["previous_engine"], actions["engine"]):
        raise Refusal(
            f"{actions['engine']} does not come after {actions['previous_engine']}"
        )
    if draft:
        if not allow_draft:
            raise Refusal("a draft decides nothing; pass --allow-draft for a sweep")
        return
    if AUDIT.name != FACTS.audit_dir:
        raise Refusal(
            f"release.json puts the build in {FACTS.audit_dir}, not {AUDIT.name}"
        )
    if actions["engine"] != FACTS.engine:
        raise Refusal(
            f"the actions name {actions['engine']}, and release.json {FACTS.engine}"
        )
    if actions["rehearsal"] is not FACTS.rehearsal:
        raise Refusal("the actions and release.json disagree on whether this is real")


def plan_upgrade(base: Base, actions: dict, computed: dict[Key, float]) -> Plan:
    """Decide every output's value and record. Never raises on a move: it collects
    every problem instead. Pure: no engine, no files."""
    plan = Plan()
    engine = actions["engine"]
    board = base.reference.values()
    before = {key_of(r) for r in base.exclusions["exclusions"]}
    returned = {key_of(r): r for r in actions.get("returned_exclusions", [])}
    excluded = before - set(returned)
    corrected = {key_of(r): r for r in actions.get("corrected", [])}
    added = {key_of(r): r for r in actions.get("ruled_exclusions", [])}
    rechecked = {key_of(r): r for r in actions.get("excluded_rechecked", [])}
    if set(computed) != set(board):
        plan.problems.append(
            "computed outputs differ from the key's: "
            f"{sorted(set(computed) ^ set(board))[:5]}"
        )
    if actions["previous_engine"] != previous_engine(base.meta):
        plan.problems.append(
            f"previous_engine is {actions['previous_engine']}, not "
            f"{previous_engine(base.meta)}"
        )
    for name, entries, allowed in (
        ("returned_exclusions", returned, before),
        ("corrected", corrected, set(board) - excluded - set(added)),
        ("ruled_exclusions", added, set(board) - before),
        ("excluded_rechecked", rechecked, excluded | set(added)),
    ):
        for k in sorted(set(entries) - allowed):
            plan.problems.append(f"{name} can't name {k}")
    for row in base.reference.rows:
        k = row.key
        if k not in computed:
            continue
        value, old = float(computed[k]), board[k]
        if not math.isfinite(value):
            plan.problems.append(f"{k}: the engine gives a non-finite value {value!r}")
            continue
        if k in added:
            # It leaves the score at the value it was decided on.
            if added[k]["frozen_value"] != old:
                plan.problems.append(f"the record for {k} isn't at the key's {old!r}")
            plan.new_records.append(copy.deepcopy(added[k]))
        if k in excluded or k in added:
            if actions["draft"]:
                if not same_to_the_cent(k[1], base.previous[k], value):
                    plan.problems.append(
                        f"{k} is already dropped, and its engine value went from "
                        f"{base.previous[k]!r} to {value!r}"
                    )
            elif same_to_the_cent(k[1], old, value) == (k in rechecked):
                said = "say" if k in rechecked else "do not say"
                plan.problems.append(
                    f"{k} is dropped at {old!r}, the engine gives {value!r}, and the "
                    f"actions {said} it differs"
                )
            elif k in rechecked:
                plan.rechecked.append(
                    {
                        "scenario_id": k[0],
                        "variable": k[1],
                        "kept_value": old,
                        f"value_on_{engine_number(engine).replace('.', '_')}": value,
                        "reason": rechecked[k]["reason"],
                    }
                )
        elif k in corrected:
            item = corrected[k]
            gives = item.get("engine_value", item["new"])
            if item["old"] != old or not same_to_the_cent(k[1], gives, value):
                plan.problems.append(
                    f"the correction for {k} starts from {item['old']!r} and says the "
                    f"engine gives {gives!r}; the key is {old!r} and the engine gives "
                    f"{value!r}"
                )
                continue
            # A value a ruling keeps isn't written again, so its row keeps its bytes.
            if not drops.keeps_value(item):
                plan.new_values[k] = float(item["new"])
            plan.changed.append(
                {
                    "scenario_id": k[0],
                    "variable": k[1],
                    "frozen": float(base.frozen[k]),
                    "previous": old,
                    "regenerated": float(item["new"]),
                    "cause": item["cause"],
                    "basis": item["basis"],
                    "authorities": list(item["authorities"]),
                    **({"engine_value": value} if item["source"] == "law" else {}),
                }
            )
        elif drops.moved(k[1], old, value):
            plan.problems.append(
                f"{k} is scored and moves by more than one cent: {old!r} -> {value!r}. "
                + (
                    "Unless the rulings drop or correct it, the build will stop"
                    if actions["draft"]
                    else "No ruling corrects it"
                )
            )
        elif value != old:
            plan.new_values[k] = value
            plan.changed.append(
                {
                    "scenario_id": k[0],
                    "variable": k[1],
                    "frozen": float(base.frozen[k]),
                    "previous": old,
                    "regenerated": value,
                    # The label tests/test_reference_upgrade.py knows for a move
                    # inside the exact-match dollar.
                    "cause": drops.WITHIN_A_CENT,
                    "basis": f"Moves by one cent or less on {engine}.",
                }
            )
    plan.new_records.sort(key=key_of)
    return plan


# --- Records -------------------------------------------------------------------


def upgrade_sentence(plan: Plan, actions: dict) -> str:
    """The derivation's sentences naming the upgrade."""
    n = len(ADDED_CONVENTIONS)
    more = f" and {counted(n, 'more', 'more')}" if n else ""
    parts = [
        f" On {actions['date']} the references moved from"
        f" {actions['previous_engine']} to {actions['engine']} with the same"
        f" pre-freeze conventions{more} ({AUDIT_REL}), and every output was recomputed"
        " there."
    ]
    n = len(plan.corrected) - len(plan.kept)
    if n:
        parts.append(
            sentence(
                counted(
                    n,
                    "reference was changed that day; its entry in the sidecar gives",
                    "references were changed that day; their entries in the sidecar"
                    " give",
                )
                + " the reason and what it rests on. No other scored reference moved"
                " by more than one cent."
            )
        )
    else:
        parts.append(" No scored reference moved by more than one cent.")
    n = len(plan.kept)
    if n:
        parts.append(
            sentence(
                counted(
                    n,
                    "scored reference keeps its value where the engine now gives"
                    " another; its entry in the sidecar gives",
                    "scored references keep their values where the engine now gives"
                    " others; their entries in the sidecar give",
                )
                + " the reason and what it rests on."
            )
        )
    n = len(actions["returned_exclusions"])
    if n:
        parts.append(
            sentence(
                counted(
                    n,
                    "excluded output went back in the score that day; the sidecar's"
                    " returned_exclusions gives its removed record and ruling.",
                    "excluded outputs went back in the score that day; the sidecar's"
                    " returned_exclusions gives their removed records and rulings.",
                )
            )
        )
    n = len(plan.new_records)
    if n:
        parts.append(
            sentence(
                counted(
                    n,
                    "more output left the score that day; its record gives",
                    "more outputs left the score that day; their records give",
                )
                + " the reason, the other reading and the ruling."
            )
        )
    n = len(plan.rechecked)
    if n:
        parts.append(
            sentence(
                counted(
                    n,
                    "excluded output differs",
                    "excluded outputs differ",
                )
                + " on the new engine from the decided value by a cent or more;"
                " each stays excluded at its decided value"
                " (excluded_outputs_rechecked)."
            )
        )
    if FACTS.rehearsal:
        parts.append(f" {drops.STAND_IN}: a rehearsal's build.")
    return "".join(parts)


def upgrade_exclusions(base_exclusions: dict, plan: Plan, actions: dict) -> dict:
    """The base record less the returned outputs, with the new records before the
    trailing audit record, the ruled rule, and the derivation naming the upgrade."""
    doc = copy.deepcopy(base_exclusions)
    records = doc["exclusions"]
    if not records or key_of(records[-1]) != AUDIT_TAIL:
        raise Refusal(f"the base record doesn't end with {AUDIT_TAIL}")
    returned = {key_of(item) for item in actions["returned_exclusions"]}
    kept = [record for record in records if key_of(record) not in returned]
    tail = [record for record in kept if key_of(record) == AUDIT_TAIL]
    doc["exclusions"] = (
        kept[: len(kept) - len(tail)] + copy.deepcopy(plan.new_records) + tail
    )
    if actions["rule"] is not None:
        doc["rule"] = actions["rule"]
    doc["derivation"] = doc["derivation"] + upgrade_sentence(plan, actions)
    return doc


def engines_of(raw: bytes, engine: str) -> dict:
    """The engine that the readings record's answers were worked out with, and where
    that isn't ``engine``, the references' own, the run that gave the same results
    there."""
    try:
        return accepted_engines(AUDIT, raw, engine, rehearsal=FACTS.rehearsal)
    except (AcceptedEnginesError, RecordError) as error:
        raise Refusal(f"{drops.ACCEPTED_NAME}: {error}") from None


def accepted_summary(raw: bytes, engine: str) -> dict:
    """The readings record a build carries, as its sidecar names it."""
    accepted = drops.parse(raw, drops.ACCEPTED_NAME)
    return {
        "sha256": sha256_bytes(raw),
        "households": len(accepted["households"]),
        "outputs": len(drops.accepted_outputs(accepted)),
        **engines_of(raw, engine),
    }


def upgrade_revision(
    plan: Plan,
    actions: dict,
    *,
    accepted_raw: bytes,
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
        # scripts/freeze_snapshot.py's UPGRADE_BUILDERS knows this sentence.
        "builder": (
            f"{AUDIT_REL}/scripts/"
            "build_references_upgrade.py; households from "
            "policybench.scenarios.Scenario.to_pe_household through "
            "reference_audit/2026-09-28/scripts/sweep.py build_situation, as in the "
            "2026-09-29 upgrade"
        ),
        "provenance": provenance,
        "excluded_outputs_untouched": True,
        "excluded_outputs_rechecked": plan.rechecked,
        "regenerated_exclusions": [],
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
        "returned_exclusions": copy.deepcopy(actions["returned_exclusions"]),
        "accepted_readings": accepted_summary(accepted_raw, engine),
        "changed": plan.changed,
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
    actions: dict,
    csv_text: str,
    exclusions: dict,
    meta: dict,
    accepted_raw: bytes,
) -> None:
    """The written records agree: the loader accepts the exclusion record, every
    excluded output carries its frozen value, every unchanged row keeps its bytes,
    every earlier revision is kept as it was, no value moved by more than a cent
    except the corrected ones, the readings record starts from the new references,
    and the new and the returned drops are the approved ones."""
    import tempfile

    from policybench.reference_exclusions import split_reference_csv
    from policybench.reference_readings import verify_readings_against_reference

    def check(condition: bool, message: str) -> None:
        if not condition:
            raise Refusal(f"written records disagree: {message}")

    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "reference_outputs.csv"
        path.write_text(csv_text)
        path.with_name("reference_exclusions.json").write_text(dump_record(exclusions))
        scored, _, loaded = split_reference_csv(path)
    check(
        sha256_bytes(accepted_raw) == actions["reference_readings_sha256"],
        "the readings record isn't the one the actions name",
    )
    accepted = drops.parse(accepted_raw, drops.ACCEPTED_NAME)
    drops.accepted_outputs(accepted)
    verify_readings_against_reference(scored, accepted["households"])
    written = parse_reference_csv(csv_text)
    check(
        [r.key for r in written.rows] == [r.key for r in base.reference.rows],
        "row order",
    )
    corrected = {key_of(item): item["new"] for item in actions["corrected"]}
    for old, new in zip(base.reference.rows, written.rows):
        if old.key in plan.new_values:
            check(new.value == plan.new_values[old.key], f"{old.key} value")
        else:
            check(new.raw == old.raw, f"{old.key} bytes")
        if old.key in corrected:
            check(new.value == corrected[old.key], f"{old.key} isn't as corrected")
        else:
            check(not drops.moved(old.key[1], old.value, new.value), f"{old.key} moved")
    left = {key_of(record) for record in loaded}
    check(
        [item["record"] for item in meta["revisions"][-1]["returned_exclusions"]]
        == sorted(
            (r for r in base.exclusions["exclusions"] if key_of(r) not in left),
            key=key_of,
        ),
        "the returned records aren't the ones that left",
    )
    check(
        dump_record({"r": meta["revisions"][:-1]})
        == dump_record({"r": base.meta["revisions"]}),
        "earlier revision bytes",
    )
    drops.release_drops(loaded, base.exclusions["exclusions"], FACTS)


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
    accepted_raw: bytes,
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
        plan,
        actions,
        accepted_raw=accepted_raw,
        bundle=bundle,
        fix_modules=fix_modules,
        provenance=provenance,
    )
    meta = upgrade_meta(
        base.meta,
        revision,
        csv_sha256=sha256_bytes(csv_text.encode()),
        bundle=bundle,
        now=now,
    )
    verify_outputs(base, plan, actions, csv_text, exclusions, meta, accepted_raw)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "reference_outputs.csv").write_text(csv_text)
    (out / "reference_exclusions.json").write_text(dump_record(exclusions))
    (out / "reference_outputs.csv.meta.json").write_text(dump_record(meta))
    (out / drops.ACCEPTED_NAME).write_bytes(accepted_raw)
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


def fix_module_pins(base_meta: dict, fixes_dir: Path) -> list[dict]:
    """The modules latest_final.py composes, each the bytes the 2026-09-29
    revision pins, plus latest_final.py and the sales tax tables: the list the
    base's last engine_upgrade revision pins, which must be exactly that. The
    conventions this upgrade adds follow."""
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
                "path": f"{FIXES_REL}/{entry['module']}",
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
            "path": f"{FIXES_REL}/{FIX_ENTRY}.py",
            "sha256": sha256(entry_path),
        }
    )
    tables = fixes_dir / SALES_TAX_TABLES
    if not tables.is_file():
        raise Refusal(
            f"{tables} is missing: latest_c_irs_sales_tax_2025.py reads it from its "
            f"own directory; copy {SALES_TAX_REL} beside the fixes"
        )
    committed_tables = git_blob(BASE_COMMIT, SALES_TAX_REL)
    if sha256(tables) != sha256_bytes(committed_tables) or sha256(
        SALES_TAX_SOURCE
    ) != sha256_bytes(committed_tables):
        raise Refusal(f"{tables} is not {SALES_TAX_REL} as committed")
    entries.append(
        {
            "module": SALES_TAX_TABLES,
            "path": SALES_TAX_REL,
            "sha256": sha256(tables),
        }
    )
    return entries + added_fix_pins()


def added_fix_pins() -> list[dict]:
    """The modules ADDED_CONVENTIONS names, each the bytes its line pins."""
    entries = []
    for name, pinned in ADDED_CONVENTIONS.items():
        path = ADDED_FIXES / f"{name}.py"
        if not path.is_file() or sha256(path) != pinned:
            raise Refusal(f"{path} is not the module ADDED_CONVENTIONS pins")
        entries.append(
            {
                "module": path.name,
                "path": f"{AUDIT_REL}/fixes/{path.name}",
                "sha256": pinned,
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


def hold_schedule_minimum(parameters):
    """Carry the 2025 joint floor through 2026, as the archived guard requires."""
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
    """Set the floor, extend the SNAP hold, run every pinned fix and assertion, then
    the conventions this upgrade adds."""
    added = [
        load_module(f"upgrade_{Path(pin['module']).stem}", ADDED_FIXES / pin["module"])
        for pin in added_fix_pins()
    ]
    original = load_module(f"upgrade_{FIX_ENTRY}", fixes_dir / f"{FIX_ENTRY}.py")
    snap = load_module("upgrade_snap_hold", fixes_dir / "latest_c_snap_hold_fy2026.py")

    class Ported(original.reform):
        def apply(self):
            self.modify_parameters(hold_schedule_minimum)
            self.modify_parameters(lambda p: hold_snap_fy2026(p, snap))
            original.reform.apply(self)
            for module in added:
                module.reform.apply(self)

    return Ported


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


def check_installed(actions: dict, installed: dict[str, str]) -> None:
    """The engine that runs is the one named, and a final build's core is too."""
    engine = engine_number(actions["engine"])
    if installed["policyengine-us"] != engine:
        raise Refusal(
            f"need policyengine-us {engine}, have {installed['policyengine-us']}"
        )
    if not actions["draft"] and installed["policyengine-core"] != FACTS.core_version:
        raise Refusal(
            f"release.json names policyengine-core {FACTS.core_version}, and "
            f"{installed['policyengine-core']} is installed"
        )


def main(argv: list[str] | None = None) -> None:
    from importlib.metadata import version

    import pandas as pd

    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--actions", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--list")
    parser.add_argument("--fixes-dir", default=str(FIXES))
    parser.add_argument("--computed-csv")
    parser.add_argument("--regenerated-at")
    parser.add_argument("--allow-draft", action="store_true")
    args = parser.parse_args(argv)

    actions_path = Path(args.actions)
    actions = drops.parse(actions_path.read_bytes(), actions_path.name)
    validate_actions(actions, allow_draft=args.allow_draft)
    if not actions["draft"] and not args.list:
        parser.error("a final build takes --list, the approved list")
    check_installed(
        actions,
        {name: version(name) for name in ("policyengine-us", "policyengine-core")},
    )

    base = load_base()
    # A first sweep runs before the evidence and the rulings are written.
    inputs = None if actions["draft"] else drops.read_inputs(AUDIT)
    if inputs:
        # Before the sweep, which takes long and writes computed.csv.
        drops.accepted_outputs(inputs.accepted)
        engines_of(inputs.accepted_raw, actions["engine"])
    list_raw = Path(args.list).read_bytes() if args.list else b""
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
    if not actions["draft"]:
        expected = drops.final_actions(
            inputs,
            list_raw,
            FACTS,
            actions["date"],
            **key_context(base),
            computed=computed,
        )
        if actions != expected:
            differ = sorted(k for k in expected if actions[k] != expected[k])
            raise Refusal(
                f"{actions_path} differs from what the rulings give in {differ}"
            )
    plan = plan_upgrade(base, actions, computed)
    if actions["draft"]:
        raise Refusal(
            "a draft never writes references. This sweep found:\n  "
            + "\n  ".join(plan.problems or ["no move of more than one cent"])
        )
    if plan.problems:
        raise Refusal("refusing to write references:\n  " + "\n  ".join(plan.problems))

    traces = trace_outputs(system, scenarios, plan.changed, harness.build_situation)
    now = (
        args.regenerated_at or datetime.datetime.now(datetime.timezone.utc).isoformat()
    )
    provenance = {
        "builder_sha256": sha256(Path(__file__)),
        "harness": harness_pinned["path"],
        "harness_sha256": harness_pinned["sha256"],
        "actions_sha256": sha256(actions_path),
        "decisions_sha256": actions["decisions_sha256"],
        "importer_sha256": sha256(HERE / "board_exclusions.py"),
        "evidence_sha256": actions["evidence_sha256"],
        "public_text_sha256": actions["public_text_sha256"],
        "readings_sha256": actions["readings_sha256"],
        "alternative_values_sha256": actions["alternative_values_sha256"],
        "reference_readings_sha256": actions["reference_readings_sha256"],
        "list_sha256": actions["list_sha256"],
        "base_commit": BASE_COMMIT,
        "policyengine_core": version("policyengine-core"),
        **({"rehearsal": True} if FACTS.rehearsal else {}),
    }
    written = write_outputs(
        out,
        base,
        plan,
        actions,
        bundle=policyengine_release_bundle("us"),
        fix_modules=fix_modules,
        provenance=provenance,
        accepted_raw=inputs.accepted_raw,
        traces=traces,
        now=now,
    )
    if FACTS.rehearsal:
        print(f"{drops.STAND_IN}: release.json holds a rehearsal's facts")
    print(f"sha256 {written.meta['reference_csv_sha256']}")
    print(
        f"{len(plan.changed) - len(plan.corrected)} moved by a cent or less, "
        f"{len(plan.corrected) - len(plan.kept)} corrected, "
        f"{len(plan.kept)} kept against the engine, "
        f"{len(plan.new_records)} new exclusions, "
        f"{len(actions['returned_exclusions'])} exclusions returned, "
        f"{len(plan.rechecked)} exclusions with another engine value, "
        f"{len(written.exclusions['exclusions'])} exclusion records; "
        "the other accepted answers, which no sweep recomputes, were "
        f"{said(written.meta['revisions'][-1]['accepted_readings'])}"
    )
    for c in plan.changed:
        print(
            f"  {c['scenario_id']} {c['variable']:46s} {c['previous']:>11.4f} -> "
            f"{c['regenerated']:>11.4f}"
        )


if __name__ == "__main__":
    main()
