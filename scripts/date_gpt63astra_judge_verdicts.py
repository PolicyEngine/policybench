"""Record the verdicts the GPT-6.3 Astra release's adjudications name.

Forked from scripts/date_ergo_judge_verdicts.py. The release restates the
judge fields of decisions on cases GPT-6.3 Astra re-opened. After the freeze
commits the record, this step:

- writes docs/gpt63astra/judge_verdicts_<release day>.json: for each committed
  decision on a re-opened case, the verdict it names, read from the stage's
  verdict.json and its sha256-bound verdict.meta.json, as release 20261206's
  dating step did;
- keeps all ten published waves intact in a cumulative copy under the new audit,
- adds the ruled exclusions and triage with each decision's stage verdict,
- records the two approved developer resolutions and four grid decisions
  separately, without giving any of them a judge for the new decision.

Usage:
    python scripts/date_gpt63astra_judge_verdicts.py --stage-dir STAGE
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import finish_gpt63astra as driver  # noqa: E402
from date_adds0928_judge_verdicts import _evidence, _judge  # noqa: E402

from policybench.adjudications import (  # noqa: E402
    NO_VERDICT_KEYS,
    verified_exclusion_keys,
)


def release_day_label(tag: str) -> str:
    """The eight digits of a release tag's day, dashboard-data-YYYYMMDD with
    an optional letter (the freeze's --tag form). Review r3 (r3-freeze-5):
    the tag's last eight characters are the day only without the letter."""
    match = re.fullmatch(r"dashboard-data-(\d{8})[a-z]?", tag)
    driver.require(match is not None, f"{tag!r} is not dashboard-data-YYYYMMDD[a-z]")
    return match.group(1)


# Named for the release tag's day (dashboard-data-YYYYMMDD[a-z]).
OUT = (
    ROOT
    / f"docs/gpt63astra/judge_verdicts_{release_day_label(driver.RELEASE_TAG)}.json"
)
BASE_EVIDENCE = ROOT / "reference_audit/2026-09-28/verification/judge_verdicts.json"
EVIDENCE = ROOT / driver.REFERENCE_AUDIT / "verification/judge_verdicts.json"
# All ten waves are already dated. Ergo added no triage wave.
BASE_WAVES = [
    "2026-09-05",
    "2026-09-22",
    "2026-09-29",
    "2026-10-05",
    "2026-10-06",
    "2026-10-10",
    "2026-10-14",
    "2026-11-01",
    "2026-11-11",
    "2026-12-03",
]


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


def committed_record() -> dict:
    return json.loads((driver.ANNOTATIONS / driver.ADJUDICATIONS).read_text())


def new_waves(record: dict, spec: dict | None = None) -> dict[str, str]:
    """The waves the record names beyond release 20261206's, each with the UTC
    day its decisions were written.

    A shared decision day joins ruled exclusions and scored triage only if
    they also share a written day. The four decisions without verdicts live
    outside these waves. A restatement must retain its complete base entry.

    Each day must also be the one the frozen record states for its wave
    (recorded_written_day), in addition to the export receipt's spec binding.
    """
    spec = driver.load_spec() if spec is None else spec
    days = {e["adjudicated_on"] for e in record["adjudications"]}
    waves = sorted(days - set(BASE_WAVES))
    expected = {}
    entries = {driver.spec_key(e): e for e in record["adjudications"]}
    driver.require(
        len(entries) == len(record["adjudications"]), "duplicate dated decision"
    )
    if spec.get("ruled_exclusions"):
        ruled = {driver.spec_key(item): item for item in driver.ruled_exclusions()}
        driver.require(
            NO_VERDICT_KEYS <= ruled.keys()
            and not NO_VERDICT_KEYS.intersection(entries),
            "the four grid decisions cannot be attributed to a judge",
        )
        judged = ruled.keys() - NO_VERDICT_KEYS
        prior = {driver.spec_key(e): e for e in driver.base_adjudications()}
        restated = [driver.spec_key(e) for e in spec["restated_adjudications"]]
        driver.require(
            len(restated) == len(set(restated))
            and set(restated) == judged.intersection(prior)
            and {
                key for key, item in entries.items() if "previous_adjudication" in item
            }
            == set(restated)
            and all(
                entries[key]["previous_adjudication"] == prior[key] for key in restated
            ),
            "the ruled restatements must preserve the base adjudications",
        )
        wave = driver.utc_day(spec.get("ruled_decided_on"))
        driver.require(
            wave is not None
            and all(
                entries.get(key, {}).get("excluded_from_scoring") is True
                and entries[key].get("reference_verdict") == "unlisted_input"
                and entries[key].get("decision") == ruled[key]["decision"]
                and entries[key].get("adjudicator") == "developer"
                for key in judged
            ),
            "missing or incorrectly attributed ruled adjudications",
        )
        expected[wave] = (judged, spec.get("ruled_adjudications_written_on"))
    if spec.get("triage_adjudications"):
        wave = driver.utc_day(spec.get("triage_decided_on"))
        day = spec.get("triage_adjudications_written_on")
        triage = {driver.spec_key(item) for item in driver.triage_items(spec)}
        earlier, written = expected.get(wave, (set(), day))
        driver.require(
            wave is not None
            and written == day
            and not triage.intersection(earlier)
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
    written = {}
    for wave in waves:
        outputs, day = expected[wave]
        decided = {
            driver.spec_key(e)
            for e in record["adjudications"]
            if e["adjudicated_on"] == wave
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
        written[wave] = day
    return written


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

    Review r2, N4 (G P3-2): export writes the record's path and sha256 into
    the stage's release-ready.json ("judge_provenance"), and the freeze holds
    the record to them (freeze_gpt63astra.verify_judge_provenance). This step
    reads the record from the working tree, so it holds the bytes it parses
    to the same sha256: a stale or edited record stops here, whatever cases
    it names. The freeze and finalize rewrite the receipt and keep that
    entry.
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
    the cases restatements restates.

    Review r2, N4 (R P3-4): when the list is empty this step stops
    (require(cases), kept by ruling). The freeze's dry run prints the same
    list from the staged record, which the freeze commits byte for byte, and
    rejudged_cases, which the provenance record must name, so the lead learns
    of the stop before the freeze writes."""
    return sorted({case_id(entry) for entry in record["adjudications"]} & reopened)


def restatements(stage: Path, record: dict) -> dict:
    """The current verdict of each committed decision on a re-opened case."""
    reopened = {entry["case_id"] for entry in bound_provenance(stage)["verdicts"]}
    driver.require(
        not reopened.intersection(driver.RESOLVED_CASES),
        "a developer resolution cannot count as a judge verdict",
    )
    restated = set(reopened_decisions(record, reopened))
    cases = {}
    for entry in record["adjudications"]:
        case = case_id(entry)
        if case not in restated:
            continue
        verdict, meta = bound_verdict(stage / "audit" / "cases" / case)
        wrong = judge_disagreements(entry, verdict, meta)
        driver.require(
            not wrong, f"{case}: the decision does not name its verdict: {wrong}"
        )
        cases[case] = {
            "judge_model": _judge(meta),
            "case_failure_source": verdict["case_failure_source"],
            "case_failure_subtype": verdict["case_failure_subtype"],
            "reference_suspect": bool(verdict["reference_suspect"]),
            "judged_at_utc": meta["judged_at_utc"],
            "verdict_sha256": meta["verdict_sha256"],
        }
    driver.require(cases, "no committed decision is on a re-opened case")
    note = (
        f"Release {driver.RELEASE_TAG} retains the stage verdicts in cases. "
        "Each is bound by verdict.meta.json and the strict export receipt. "
        "The superseded_decisions section preserves earlier adjudications "
        f"from {driver.BASE_COMMIT[:12]}. The exclusion_decisions section "
        "records four decisions based on predictions alone. The developer "
        "resolved 077 SNAP and 095 refundable credits independently of the "
        "prior judge verdicts. See developer_resolutions for the review."
    )
    new_waves(record)
    prior = base_evidence()["cases"]
    replaced = {
        case_id(item): {
            "previous_adjudication": item["previous_adjudication"],
            "previous_evidence": prior.get(case_id(item)),
        }
        for item in record["adjudications"]
        if "previous_adjudication" in item
    }
    return {
        "note": note,
        "release": driver.RELEASE_TAG,
        "base_commit": driver.BASE_COMMIT,
        "cases": dict(sorted(cases.items())),
        "superseded_decisions": replaced,
        "exclusion_decisions": record["exclusion_decisions"],
        "developer_resolutions": driver.verify_developer_resolutions(stage),
    }


def base_evidence() -> dict:
    """Release 20261206's evidence, kept read-only at its historical path."""
    return json.loads(driver.base_commit_blob(BASE_EVIDENCE.relative_to(ROOT)))


def base_wave_releases(waves: dict) -> dict:
    """Keep the complete published history and replace only our own draft."""
    driver.require(
        list(waves)[: len(BASE_WAVES)] == BASE_WAVES,
        "the evidence's waves are not release 20261206's",
    )
    ours = [
        wave
        for wave in list(waves)[len(BASE_WAVES) :]
        if waves[wave].get("commit") is None
        and waves[wave].get("release") == driver.RELEASE_TAG
    ]
    driver.require(
        ours == list(waves)[len(BASE_WAVES) :],
        "the evidence names waves after release 20261206's that are not this release's",
    )
    base = base_evidence()["wave_releases"]
    driver.require(
        list(base) == BASE_WAVES, "release 20261206's evidence names other waves"
    )
    driver.require(
        all(
            base[wave].get("commit") and waves[wave] == base[wave]
            for wave in BASE_WAVES
        ),
        "the evidence changed a published wave of release 20261206",
    )
    return base


def verify_base_cases(evidence: dict, ours: set[str]) -> None:
    """Review r1, M14 (Z P3-3): every case outside this release's waves is
    release 20261206's evidence for it, and so is the rest of the file
    beside the waves. A case this release's waves decide keeps release
    20261206's fields too, if it has any, besides the two this step writes:
    'current', the stage verdict, and 'published', which it drops.
    The check reads every case of this release's
    waves that either file lists, so the evidence cannot drop one that
    carries other fields in release 20261206's evidence, and the step never
    recreates such a case without them (review r7, r7-round-diff-1)."""
    base = base_evidence()
    driver.require(
        {k: v for k, v in evidence.items() if k not in ("wave_releases", "cases")}
        == {k: v for k, v in base.items() if k not in ("wave_releases", "cases")},
        "the evidence's note or fields are not release 20261206's",
    )
    cases, before = evidence["cases"], base["cases"]
    changed = sorted(
        case
        for case in set(cases) | set(before)
        if case not in ours and cases.get(case) != before.get(case)
    )
    written = ("current", "published")
    changed += sorted(
        case
        for case in ours & (set(cases) | set(before))
        if {k: v for k, v in cases.get(case, {}).items() if k not in written}
        != {k: v for k, v in before.get(case, {}).items() if k not in written}
    )
    driver.require(
        not changed,
        f"the evidence's cases {changed[:8]} are not release 20261206's",
    )


def updated_evidence(evidence: dict, stage: Path, record: dict) -> dict:
    """Preserve published waves and append the ruled and triage decisions."""
    evidence = copy.deepcopy(evidence)
    waves = base_wave_releases(evidence["wave_releases"])
    new = new_waves(record)
    verify_base_cases(
        evidence,
        {case_id(e) for e in record["adjudications"] if e["adjudicated_on"] in new},
    )
    for wave, written in new.items():
        waves[wave] = {
            "commit": None,
            "release": driver.RELEASE_TAG,
            "pull_request": None,
            "adjudications_written_on": written,
        }
        for entry in record["adjudications"]:
            if entry["adjudicated_on"] != wave:
                continue
            case = case_id(entry)
            verdict, meta = bound_verdict(stage / "audit" / "cases" / case)
            wrong = judge_disagreements(entry, verdict, meta)
            driver.require(
                not wrong, f"{case}: the decision does not name its verdict: {wrong}"
            )
            found = evidence["cases"].setdefault(case, {})
            found["current"] = _evidence("stage", (verdict, meta))
            found.pop("published", None)
    evidence["wave_releases"] = dict(sorted(waves.items()))
    return evidence


def verify_dating_inputs(stage: Path, record: dict, receipt: dict) -> None:
    """A verdict and sidecar edited together after freezing must still fail."""
    audit = stage / "audit"
    us = stage / "publish" / driver.RUN_NAME / "us"
    required = [
        audit / "cases.jsonl",
        *driver.resolution_files(stage),
        us / "predictions.csv",
        us / "reference_outputs.csv",
        us / "reference_exclusions.json",
    ]
    for case in driver.RESOLVED_CASES:
        required.append(audit / "cases" / case / "prompt.md")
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
    """Replay the evidence checks before freezing and when dating the commit."""
    receipt = json.loads((stage / "release-ready.json").read_bytes())
    bundle = stage / "publish" / driver.RUN_NAME
    path = bundle / "annotations" / driver.ADJUDICATIONS
    driver.require(
        receipt.get("release_tag") == driver.RELEASE_TAG
        and path.read_text() == driver.record_text(record)
        and driver.digest(path) == receipt["files"].get(str(path.relative_to(stage))),
        "adjudications do not match the strict export",
    )
    for name in (driver.DEVELOPER_RESOLUTIONS_PATH, str(driver.SPEC_PATH)):
        driver.require(
            driver.digest(ROOT / name) == receipt["repository_inputs"].get(name),
            f"{name} changed after strict export",
        )
    verify_dating_inputs(stage, record, receipt)
    driver.verify_written_days(record["adjudications"])
    driver.verify_grid_evidence(record["exclusion_decisions"])
    verified_exclusion_keys(record, bundle / "us", stage / "audit/cases")
    restated = restatements(stage, record)
    driver.require(
        restated["developer_resolutions"]["review"]["reviewed_on"]
        <= driver.load_spec()["snapshot_date"],
        "developer review postdates the snapshot",
    )
    driver.require(
        BASE_EVIDENCE.read_bytes()
        == driver.base_commit_blob(BASE_EVIDENCE.relative_to(ROOT)),
        "the historical ten-wave record changed",
    )
    # The cumulative copy may already contain this release's draft. Recheck
    # all published waves and untouched cases against git on every run.
    prior = EVIDENCE if EVIDENCE.exists() else BASE_EVIDENCE
    evidence = updated_evidence(json.loads(prior.read_bytes()), stage, record)
    return restated, evidence


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stage-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    driver.require_release_pins()
    record = committed_record()
    path = driver.ANNOTATIONS / driver.ADJUDICATIONS
    driver.require(
        path.read_bytes() == driver.head_blob(str(path.relative_to(ROOT)))
        and path.read_text() == driver.record_text(record),
        "commit the frozen adjudications before dating",
    )
    # Review r2, N5 (R P3-5): both files' contents, every check run, before
    # either write, so a refusal leaves both files as they were.
    restated, evidence = dating_evidence(args.stage_dir.resolve(), record)
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(restated, indent=1) + "\n")
    EVIDENCE.write_text(json.dumps(evidence, indent=2) + "\n")
    print(f"Wrote {OUT.relative_to(ROOT)} and {EVIDENCE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
