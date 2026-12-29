"""Record the verdicts the Claude Opus 5.6 and Sonnet 5.6 release's
adjudications name.

Run it after the freeze is committed. The release restates the judge fields of
every decision on a case it re-opened, and may add decisions of its own. This
step:

- writes docs/claude56/judge_verdicts_<release day>.json: for each committed
  decision on a re-opened case, the verdict it names, read from the stage's
  verdict.json and its sha256-bound verdict.meta.json; each earlier decision a
  ruled exclusion replaced; and the exclusions decided on predictions alone;
- writes a cumulative copy of the verdict evidence in this release's
  reference_audit folder when the release has something to add: a wave of its
  own decisions, or an earlier wave the base release left without its commit.
  With neither it writes no copy.

Nothing here types a tag, a date or a commit. The release's facts come from
docs/claude56/release.json, and the published waves from the base release's
evidence as git holds it. The step refuses a rehearsal's facts, an uncommitted
record, and any verdict, prompt or grid that changed after the strict export.

Usage:
    python scripts/date_claude56_judge_verdicts.py --stage-dir STAGE
"""

from __future__ import annotations

import argparse
import copy
import datetime
import hashlib
import json
import re
import subprocess
import sys
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import finish_claude56 as driver  # noqa: E402
from date_adds0928_judge_verdicts import _evidence, _judge  # noqa: E402

from policybench.adjudications import verified_exclusion_keys  # noqa: E402
from policybench.reference_exclusions import (  # noqa: E402
    ENGINE_DEFECT,
    LATER_LAW,
    UNLISTED_INPUT,
)
from policybench.release_facts import (  # noqa: E402
    load_release_facts,
    refuse_rehearsal,
)

FACTS_PATH = "docs/claude56/release.json"
FACTS = load_release_facts(ROOT / FACTS_PATH)


def release_day_label(tag: str) -> str:
    """The eight digits of a release tag's day. The tag may end with a letter,
    so its last eight characters are not always the day."""
    match = re.fullmatch(r"dashboard-data-(\d{8})[a-z]?", tag)
    driver.require(match is not None, f"{tag!r} is not dashboard-data-YYYYMMDD[a-z]")
    return match.group(1)


OUT = ROOT / f"docs/claude56/judge_verdicts_{release_day_label(FACTS.release_tag)}.json"
# This release's cumulative copy. The folders of past audits never change.
EVIDENCE = (
    ROOT / "reference_audit" / FACTS.audit_dir / "verification/judge_verdicts.json"
)
# How an adjudication names each reason for leaving an output unscored.
REFERENCE_VERDICT = {
    UNLISTED_INPUT: "unlisted_input",
    ENGINE_DEFECT: "engine_defect",
    LATER_LAW: "later_law",
}


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", "--no-optional-locks", "-C", str(ROOT), *args],
        capture_output=True,
        text=True,
    )
    driver.require(
        result.returncode == 0,
        f"git {args[0]} failed at base commit {FACTS.base_commit[:12]}; fetch full "
        f"history: {result.stderr.strip()}",
    )
    return result.stdout


def base_evidence_path() -> Path:
    """The base release's verdict evidence: the newest audit folder's copy at
    the base commit. Folder names start with their day, so the last is newest."""
    names = git(
        "ls-tree", "-r", "--name-only", FACTS.base_commit, "reference_audit/"
    ).splitlines()
    found = [
        name
        for name in names
        if re.fullmatch(
            r"reference_audit/[^/]+/verification/judge_verdicts\.json", name
        )
    ]
    driver.require(bool(found), "the base release holds no judge verdict evidence")
    return Path(max(found))


@cache
def _base_evidence_text() -> str:
    return driver.base_commit_blob(base_evidence_path()).decode()


def base_evidence() -> dict:
    """The base release's evidence, read from git at its commit."""
    return json.loads(_base_evidence_text())


def base_waves() -> list[str]:
    """The published decision waves, oldest first."""
    waves = list(base_evidence()["wave_releases"])
    driver.require(
        bool(waves) and waves == sorted(waves), "the base release's waves are unordered"
    )
    return waves


def unfilled_waves() -> list[str]:
    """The base release's own waves, if it left any without a commit. A release
    can't name the commit that will publish it, so the next one does. An empty
    list is normal: the base release decided nothing."""
    base = base_evidence()["wave_releases"]
    unfilled = [wave for wave in base_waves() if base[wave].get("commit") is None]
    others = [wave for wave in unfilled if base[wave].get("release") != FACTS.base_tag]
    driver.require(
        not others,
        f"the evidence leaves waves {others} without a commit, and they are not "
        f"{FACTS.base_tag}'s",
    )
    return unfilled


def fill_release() -> dict:
    """The base release as committed: its commit, the pull request its subject
    names, and its UTC day."""
    subject = git("show", "-s", "--format=%s", FACTS.base_commit).strip()
    number = re.search(r"\(#(\d+)\)$", subject)
    driver.require(number is not None, f"{subject!r} names no pull request")
    when = datetime.datetime.fromisoformat(
        git("show", "-s", "--format=%cI", FACTS.base_commit).strip()
    )
    return {
        "commit": FACTS.base_commit,
        "release": FACTS.base_tag,
        "pull_request": int(number.group(1)),
        "committed_on": when.astimezone(datetime.UTC).date().isoformat(),
    }


def case_id(entry: dict) -> str:
    return f"{entry['country']}__{entry['scenario_id']}__{entry['variable']}"


def bound_verdict(folder: Path) -> tuple[dict, dict]:
    raw = (folder / "verdict.json").read_bytes()
    meta = json.loads((folder / "verdict.meta.json").read_text())
    driver.require(
        meta["verdict_sha256"] == hashlib.sha256(raw).hexdigest(),
        f"{folder.name}: the sidecar does not bind this verdict",
    )
    return json.loads(raw), meta


def judge_disagreements(entry: dict, verdict: dict, meta: dict) -> list[str]:
    """Where a decision's judge fields depart from the verdict it names: the
    judge, the classes, the UTC day, and the reference flag. The flag may be
    set from an earlier run the verdict does not repeat, but only with its
    judge_reference_suspect_source saying so."""
    problems = []
    expected = {
        "judge_model": _judge(meta),
        "judge_failure_source": verdict["case_failure_source"],
        "judge_failure_subtype": verdict["case_failure_subtype"],
    }
    for field, value in expected.items():
        if entry.get(field) != value:
            problems.append(f"{field} {entry.get(field)!r} != {value!r}")
    day = entry.get("judge_rejudged_on") or entry.get("judged_on_utc")
    if day != meta["judged_at_utc"][:10]:
        problems.append(
            f"judged on {day!r}, the verdict on {meta['judged_at_utc'][:10]}"
        )
    flagged, now = (
        bool(entry.get("judge_reference_suspect")),
        bool(verdict["reference_suspect"]),
    )
    if flagged != now and not (
        flagged and not now and entry.get("judge_reference_suspect_source")
    ):
        problems.append(f"reference flag {flagged} != the verdict's {now}")
    return problems


def named_verdict(stage: Path, entry: dict) -> tuple[dict, dict]:
    """The stage verdict of a decision's case, which the decision must name."""
    case = case_id(entry)
    verdict, meta = bound_verdict(stage / "audit" / "cases" / case)
    wrong = judge_disagreements(entry, verdict, meta)
    driver.require(
        not wrong, f"{case}: the decision does not name its verdict: {wrong}"
    )
    return verdict, meta


def committed_record() -> dict:
    return json.loads((driver.ANNOTATIONS / driver.ADJUDICATIONS).read_text())


def entries_by_key(record: dict) -> dict[tuple[str, str], dict]:
    entries = {driver.spec_key(entry): entry for entry in record["adjudications"]}
    driver.require(
        len(entries) == len(record["adjudications"]), "duplicate dated decision"
    )
    return entries


def evidence_decisions(record: dict) -> dict[tuple[str, str], dict]:
    """The exclusions decided on predictions alone. No model answered these
    outputs with a wrong number, so no judge read them and none may be named."""
    decisions = record.get("exclusion_decisions", [])
    found = {driver.spec_key(item): item for item in decisions}
    driver.require(len(found) == len(decisions), "duplicate exclusion decision")
    driver.require(
        not found.keys() & entries_by_key(record).keys(),
        "an exclusion decided on predictions alone cannot also name a judge",
    )
    return found


def replaced_decisions(record: dict) -> dict[tuple[str, str], dict]:
    """The decisions this release replaced, by output: each entry whose
    previous_adjudication the base release's entry does not already hold. A new
    decision on an output whose earlier one left the record replaces none."""
    prior = {driver.spec_key(entry): entry for entry in driver.carried_adjudications()}
    return {
        key: entry
        for key, entry in entries_by_key(record).items()
        if entry.get("previous_adjudication")
        != prior.get(key, {}).get("previous_adjudication")
    }


def ruled_outputs(record: dict, spec: dict) -> set[tuple[str, str]]:
    """The ruled exclusions a judge's verdict stands behind, once every one is
    recorded as ruled and each decision it replaced is kept whole. A release that
    rules none has none, and may replace no decision."""
    ruled = {driver.spec_key(item): item for item in driver.ruled_exclusions()}
    entries = entries_by_key(record)
    evidence = evidence_decisions(record)
    judged = ruled.keys() - evidence.keys()
    prior = {driver.spec_key(entry): entry for entry in driver.carried_adjudications()}
    restated = [driver.spec_key(item) for item in spec["restated_adjudications"]]
    driver.require(
        len(restated) == len(set(restated))
        and set(restated) == judged & prior.keys() == replaced_decisions(record).keys()
        and all(
            entries[key]["previous_adjudication"] == prior[key] for key in restated
        ),
        "the ruled exclusions must keep each decision they replace",
    )
    wrong = sorted(
        key
        for key in judged
        if entries.get(key, {}).get("excluded_from_scoring") is not True
        or entries[key].get("reference_verdict")
        != REFERENCE_VERDICT.get(ruled[key].get("reason_code"))
        or entries[key].get("decision") != ruled[key]["decision"]
        or entries[key].get("adjudicator") != "developer"
    )
    wrong += sorted(
        key
        for key in ruled.keys() & evidence.keys()
        if evidence[key].get("decision") != ruled[key]["decision"]
    )
    driver.require(
        not wrong, f"missing or incorrectly attributed ruled exclusions: {wrong[:8]}"
    )
    return set(judged)


def new_waves(record: dict, spec: dict | None = None) -> dict[str, str]:
    """The waves the record names beyond the published ones, each with the UTC
    day its decisions were written.

    A release decides two kinds of thing: the ruled exclusions and the triage
    decisions its spec lists. They may share a wave only if they also share a
    written day. Each written day must be a real day on or after its wave and
    the one the record's date conventions state (recorded_written_day). A
    release that decides nothing has no wave.
    """
    spec = driver.load_spec() if spec is None else spec
    entries = entries_by_key(record)
    evidence_decisions(record)
    published = set(base_waves())
    waves = sorted({e["adjudicated_on"] for e in entries.values()} - published)
    expected: dict[str, tuple[set, str | None]] = {}
    ruled = ruled_outputs(record, spec)
    if ruled:
        wave = driver.utc_day(spec.get("ruled_decided_on"))
        driver.require(
            wave is not None, "the spec names no day (YYYY-MM-DD) in ruled_decided_on"
        )
        expected[wave] = (ruled, spec.get("ruled_adjudications_written_on"))
    if spec["triage_adjudications"]:
        wave = driver.utc_day(spec.get("triage_decided_on"))
        driver.require(
            wave is not None, "the spec names no day (YYYY-MM-DD) in triage_decided_on"
        )
        day = spec.get("triage_adjudications_written_on")
        triage = {driver.spec_key(item) for item in driver.triage_items(spec)}
        earlier, written = expected.get(wave, (set(), day))
        driver.require(
            written == day
            and not triage & ruled
            and not any(
                entries.get(key, {}).get("excluded_from_scoring") for key in triage
            ),
            "triage cannot overlap exclusions or contradict the ruled date",
        )
        expected[wave] = (earlier | triage, day)
    driver.require(
        waves == sorted(expected),
        f"this release decides the waves {sorted(expected)} (ruled and triage "
        f"decisions), but the record names {waves}",
    )
    found = {}
    for wave in waves:
        outputs, day = expected[wave]
        decided = {
            key for key, entry in entries.items() if entry["adjudicated_on"] == wave
        }
        driver.require(
            decided == outputs,
            f"the {wave} wave decides {sorted(decided)}, not the spec's "
            f"{sorted(outputs)}",
        )
        driver.require(
            driver.utc_day(day) is not None,
            f"the spec names no day (YYYY-MM-DD) the {wave} wave's decisions were "
            f"written: {day!r}",
        )
        driver.require(wave <= day, f"the {wave} wave was written before it")
        recorded = recorded_written_day(record, wave)
        driver.require(
            recorded == day,
            f"the record's date conventions say the {wave} wave's decisions were "
            f"written on {recorded!r} and the spec says {day!r}: the spec changed "
            "since the freeze, or the record is not the frozen one",
        )
        found[wave] = day
    return found


def recorded_written_day(record: dict, wave: str) -> str | None:
    """The day the record's date conventions say the wave's decisions were
    written, or None if they name it in no such sentence or in more than one.

    The sentence runs from "The <wave> wave's decision" (decisions for more
    than one) to the first " UTC.", as driver.release_date_conventions
    writes it, and ends "was written on <day> UTC." ("were" for more than
    one). tests/test_adjudications.py parses the same sentence. A span that
    reaches another wave's sentence names no day of this wave's.
    """
    conventions = record.get("date_conventions")
    opening = f"The {wave} wave's decision"
    if not isinstance(conventions, str) or conventions.count(opening) != 1:
        return None
    start = conventions.index(opening)
    end = conventions.find(" UTC.", start)
    if end < 0 or re.search(
        r"The \d{4}-\d{2}-\d{2} wave's", conventions[start + len(opening) : end]
    ):
        return None
    found = re.fullmatch(
        re.escape(opening) + r"s? .+ (?:was|were) written on (\d{4}-\d{2}-\d{2}) UTC\.",
        conventions[start : end + len(" UTC.")],
        re.DOTALL,
    )
    return found.group(1) if found else None


def bound_provenance(stage: Path) -> dict:
    """The judge provenance record the stage's strict export bound.

    Export writes the record's path and sha256 into the stage's
    release-ready.json. This step reads the record from the working tree, so it
    holds the bytes it parses to the same sha256: a stale or edited record
    stops here, whatever cases it names.
    """
    receipt_path = stage / "release-ready.json"
    driver.require(
        receipt_path.is_file(),
        "the stage holds no release-ready.json; run this step on the exported "
        "stage after the freeze",
    )
    receipt = json.loads(receipt_path.read_text())
    bound = receipt.get("judge_provenance") if isinstance(receipt, dict) else None
    path = driver.JUDGE_PROVENANCE
    raw = path.read_bytes() if path.is_file() else None
    driver.require(
        isinstance(bound, dict)
        and bound.get("path") == driver.JUDGE_PROVENANCE_PATH
        and raw is not None
        and bound.get("sha256") == hashlib.sha256(raw).hexdigest(),
        f"{driver.JUDGE_PROVENANCE_PATH} is not the judge provenance record the "
        "stage's release-ready.json binds; restore the record export bound",
    )
    return json.loads(raw)


def reopened_decisions(record: dict, reopened: set[str] | frozenset[str]) -> list[str]:
    """The cases of ``record``'s decisions that this release re-opened, sorted:
    the cases restatements restates. The list is empty when every re-opened case is
    undecided or its decision left the record. The freeze's dry run prints it from
    the staged record first."""
    return sorted({case_id(entry) for entry in record["adjudications"]} & reopened)


def restatements(stage: Path, record: dict) -> dict:
    """The current verdict of each committed decision on a re-opened case."""
    reopened = {entry["case_id"] for entry in bound_provenance(stage)["verdicts"]}
    driver.require(reopened, "the judge provenance record names no verdict")
    evidence = evidence_decisions(record)
    restated = set(reopened_decisions(record, reopened))
    carried = {case_id(entry) for entry in driver.carried_adjudications()}
    lost = sorted((carried & reopened) - restated)
    driver.require(
        not lost,
        f"the record lacks a decision that still stands on re-opened cases: {lost[:8]}",
    )
    cases = {}
    for entry in record["adjudications"]:
        case = case_id(entry)
        if case not in restated:
            continue
        verdict, meta = named_verdict(stage, entry)
        cases[case] = {
            "judge_model": _judge(meta),
            "case_failure_source": verdict["case_failure_source"],
            "case_failure_subtype": verdict["case_failure_subtype"],
            "reference_suspect": bool(verdict["reference_suspect"]),
            "judged_at_utc": meta["judged_at_utc"],
            "verdict_sha256": meta["verdict_sha256"],
        }
    waves = new_waves(record)
    prior = base_evidence()["cases"]
    note = (
        f"The verdicts release {FACTS.release_tag}'s adjudication entries name on "
        "the cases this release re-opened: for each committed decision on such a "
        "case, the case's verdict in the exported stage, read by "
        "scripts/date_claude56_judge_verdicts.py from verdict.json and its "
        "sha256-bound verdict.meta.json. The verdict each restatement replaced is "
        f"release {FACTS.base_day}'s entry (git show {FACTS.base_commit[:12]}:"
        f"annotations/{driver.RUN_NAME}/{driver.ADJUDICATIONS}). "
        "superseded_decisions keeps each earlier decision a ruled exclusion "
        "replaced, with the evidence for it. exclusion_decisions lists the "
        "outputs excluded on the predictions alone, which no judge read."
    )
    for wave in waves:
        listed = sum(
            entry["adjudicated_on"] == wave and case_id(entry) in cases
            for entry in record["adjudications"]
        )
        if listed:
            note += (
                f" The {wave} wave's decisions are this release's own; {listed} "
                f"{'is' if listed == 1 else 'are'} listed here."
            )
    left = driver.departed_decisions()
    if left:
        note += (
            f" {left} of release {FACTS.base_day}'s decisions "
            f"{'is' if left == 1 else 'are'} no longer in the record, because this "
            f"release scores {'its output' if left == 1 else 'their outputs'} in "
            "another way, so nothing here restates "
            f"{'it' if left == 1 else 'them'}."
        )
    return {
        "note": note,
        "release": FACTS.release_tag,
        "base_commit": FACTS.base_commit,
        "cases": dict(sorted(cases.items())),
        "superseded_decisions": {
            case_id(entry): {
                "previous_adjudication": entry["previous_adjudication"],
                "previous_evidence": prior.get(case_id(entry)),
            }
            for _, entry in sorted(replaced_decisions(record).items())
        },
        "exclusion_decisions": list(evidence.values()),
    }


def fill_published(filled: dict, waves: list[str]) -> dict[str, dict]:
    """For each decision of the base release's unfilled ``waves``, the verdict
    that release published. A committed wave's release published the verdict
    each of its decisions reviewed, so filling the wave's commit fills its
    decisions' 'published' too."""
    base = base_evidence()["cases"]
    published = {}
    for entry in driver.base_adjudication_record()["adjudications"]:
        if entry["adjudicated_on"] not in waves:
            continue
        case = case_id(entry)
        driver.require(
            case in base and "published" not in base[case],
            f"{case}: the base release's evidence does not list it unpublished",
        )
        published[case] = {
            "release": filled["release"],
            "commit": filled["commit"],
            "judge_model": entry["judge_model"],
            "case_failure_source": entry["judge_failure_source"],
            "case_failure_subtype": entry["judge_failure_subtype"],
            "judged_on_utc": entry.get("judged_on_utc"),
        }
    driver.require(bool(published), f"the base release published no {waves} decision")
    return published


def newly_judged(record: dict) -> list[dict]:
    """Published exclusions that had no verdict and now have one, because a new
    model answered with a wrong number. Each keeps its decision and its day. A
    decision this release took out of the record can't come back this way."""
    held = {case_id(entry) for entry in driver.carried_adjudications()}
    rescored = driver.rescored_outputs()
    before = {
        driver.spec_key(item): item
        for item in driver.base_adjudication_record().get("exclusion_decisions", [])
        if driver.spec_key(item) not in rescored
    }
    found = [
        entry
        for entry in record["adjudications"]
        if case_id(entry) not in held and entry["adjudicated_on"] in base_waves()
    ]
    wrong = [
        case_id(entry)
        for entry in found
        if (item := before.get(driver.spec_key(entry))) is None
        or entry["adjudicated_on"] != item["decided_on"]
        or entry.get("decision") != item["decision"]
        or entry.get("excluded_from_scoring") is not True
    ]
    driver.require(
        not wrong,
        f"entries {wrong[:8]} join a published wave, and no published exclusion "
        "stands behind them",
    )
    return found


def updated_evidence(evidence: dict, stage: Path, record: dict) -> dict:
    """The base release's evidence with whatever this release adds: the commit
    and published verdicts of a wave the base left unfilled, and this release's
    own waves and newly judged exclusions, each with the stage verdict it names
    ('current'). Every other wave and case stays as published."""
    driver.require(
        evidence == base_evidence(),
        "the evidence to update is not the base release's published copy",
    )
    evidence = copy.deepcopy(evidence)
    waves, cases = evidence["wave_releases"], evidence["cases"]
    unfilled = unfilled_waves()
    if unfilled:
        filled = fill_release()
        late = [
            wave
            for wave in unfilled
            if not waves[wave].get("adjudications_written_on", "9999")
            <= filled["committed_on"]
        ]
        driver.require(
            not late,
            f"waves {late} were written after {FACTS.base_tag} was committed "
            f"({filled['committed_on']})",
        )
        for case, published in fill_published(filled, unfilled).items():
            cases[case]["published"] = published
        waves.update({wave: dict(filled) for wave in unfilled})
    new = new_waves(record)
    for wave, written in new.items():
        waves[wave] = {
            "commit": None,
            "release": FACTS.release_tag,
            "pull_request": None,
            "adjudications_written_on": written,
        }
    ours = [e for e in record["adjudications"] if e["adjudicated_on"] in new]
    for entry in [*ours, *newly_judged(record)]:
        found = cases.setdefault(case_id(entry), {})
        found["current"] = _evidence("stage", named_verdict(stage, entry))
        found.pop("published", None)
    evidence["wave_releases"] = dict(sorted(waves.items()))
    return evidence


def verify_dating_inputs(stage: Path, record: dict, receipt: dict) -> None:
    """Every file the dates rest on is the one the strict export bound. A
    verdict and its sidecar edited together would still bind each other."""
    audit = stage / "audit"
    us = stage / "publish" / driver.RUN_NAME / "us"
    required = [
        audit / "cases.jsonl",
        us / "predictions.csv",
        us / "reference_outputs.csv",
        us / "reference_exclusions.json",
    ]
    for entry in record["adjudications"]:
        folder = audit / "cases" / case_id(entry)
        required.extend(
            folder / name for name in ("verdict.json", "verdict.meta.json", "prompt.md")
        )
    for path in required:
        name = str(path.relative_to(stage))
        driver.require(
            path.resolve().is_relative_to(stage)
            and path.is_file()
            and receipt["files"].get(name) == driver.digest(path),
            f"dating evidence changed after strict export: {name}",
        )


def dating_evidence(stage: Path, record: dict) -> tuple[dict, dict]:
    """Both files' contents, with every check run. The freeze calls this before
    it writes, so a record this step would refuse is never committed."""
    stage = stage.resolve()
    receipt = json.loads((stage / "release-ready.json").read_bytes())
    bundle = stage / "publish" / driver.RUN_NAME
    path = bundle / "annotations" / driver.ADJUDICATIONS
    driver.require(
        receipt.get("release_tag") == FACTS.release_tag
        and path.read_text() == driver.record_text(record)
        and driver.digest(path) == receipt["files"].get(str(path.relative_to(stage))),
        "adjudications do not match the strict export",
    )
    for name in (FACTS_PATH, str(driver.SPEC_PATH)):
        driver.require(
            driver.digest(ROOT / name) == receipt["repository_inputs"].get(name),
            f"{name} changed after strict export",
        )
    verify_dating_inputs(stage, record, receipt)
    driver.verify_written_days(record["adjudications"])
    verified_exclusion_keys(record, bundle / "us", stage / "audit/cases")
    restated = restatements(stage, record)
    base = base_evidence_path()
    driver.require(
        (ROOT / base).is_file()
        and (ROOT / base).read_bytes() == driver.base_commit_blob(base),
        f"{base} is a past audit's record and has changed; restore it",
    )
    return restated, updated_evidence(base_evidence(), stage, record)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=" ".join(__doc__.split("\n\n")[0].split())
    )
    parser.add_argument("--stage-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    refuse_rehearsal(FACTS, "dating the judge verdicts")
    record = committed_record()
    path = driver.ANNOTATIONS / driver.ADJUDICATIONS
    driver.require(
        path.read_bytes() == driver.head_blob(str(path.relative_to(ROOT)))
        and path.read_text() == driver.record_text(record),
        "commit the frozen adjudications before dating",
    )
    # Every check runs before either write, so a refusal leaves both files as
    # they were.
    restated, evidence = dating_evidence(args.stage_dir, record)
    adds = evidence != base_evidence()
    driver.require(
        adds or not EVIDENCE.exists(),
        f"{EVIDENCE.relative_to(ROOT)} exists, and this release adds nothing to the "
        "published evidence; remove the file",
    )
    OUT.write_text(json.dumps(restated, indent=1) + "\n")
    print(f"Wrote {OUT.relative_to(ROOT)}")
    if not adds:
        print("No wave to add or fill, so no cumulative evidence file is written")
        return
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(json.dumps(evidence, indent=2) + "\n")
    print(f"Wrote {EVIDENCE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
