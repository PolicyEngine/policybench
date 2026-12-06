"""Record the verdicts the board additions' adjudications name.

Forked from scripts/date_fable52_judge_verdicts.py. The board additions
restate the judge fields of every decision on a case one of the five new
models re-opened. After the freeze commits the record, this step:

- writes docs/adds1125/judge_verdicts_<release day>.json: for each committed
  decision on a re-opened case, the verdict it names, read from the stage's
  verdict.json and its sha256-bound verdict.meta.json, as release 20261111's
  dating step did;
- fills release 20261111's two waves (2026-11-01 and 2026-11-11), which its
  evidence left without a commit, with the commit, pull request and day that
  published them (PR #260's squash merge, BASE_COMMIT), and gives each of
  their decisions the verdict that commit's record published ('published'),
  as the GPT-6.1 Terra release filled the 2026-10-14 wave
  (date_terra_judge_verdicts.fill_release and updated_evidence);
- adds this release's triage wave, if the spec lists triage decisions, with
  each decision's stage verdict.

Usage:
    python scripts/date_adds1125_judge_verdicts.py --stage-dir STAGE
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

import finish_adds1125 as driver  # noqa: E402
from date_adds0928_judge_verdicts import _evidence  # noqa: E402


def release_day_label(tag: str) -> str:
    """The eight digits of a release tag's day, dashboard-data-YYYYMMDD with
    an optional letter (the freeze's --tag form). Review r3 (r3-freeze-5):
    the tag's last eight characters are the day only without the letter."""
    match = re.fullmatch(r"dashboard-data-(\d{8})[a-z]?", tag)
    driver.require(match is not None, f"{tag!r} is not dashboard-data-YYYYMMDD[a-z]")
    return match.group(1)


# Named for the release tag's day (dashboard-data-YYYYMMDD[a-z]).
OUT = (
    ROOT / f"docs/adds1125/judge_verdicts_{release_day_label(driver.RELEASE_TAG)}.json"
)
EVIDENCE = ROOT / "reference_audit/2026-09-28/verification/judge_verdicts.json"
# Release 20261111's waves: release 20261014's seven, each naming the commit
# that published it, and its own two, which its evidence left unfilled
# (FILL_WAVES). This step fills them from BASE_COMMIT (fill_release).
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
]
FILL_WAVES = ("2026-11-01", "2026-11-11")
FILL_RELEASE = "dashboard-data-20261111"


def fill_release() -> dict:
    """Release 20261111's waves' release as committed: the base commit, its
    pull request (the squash subject's "(#N)") and its UTC commit day, as
    date_terra_judge_verdicts.fill_release spelled the 2026-10-14 wave's."""
    import datetime
    import re
    import subprocess

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True
        ).stdout

    subject = git("show", "-s", "--format=%s", driver.BASE_COMMIT).strip()
    number = re.search(r"\(#(\d+)\)$", subject)
    driver.require(number is not None, f"{subject!r} names no pull request")
    when = datetime.datetime.fromisoformat(
        git("show", "-s", "--format=%cI", driver.BASE_COMMIT).strip()
    )
    return {
        "commit": driver.BASE_COMMIT,
        "release": FILL_RELEASE,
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
        "judge_model": meta["judge_model_requested"],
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
    """The waves the record names beyond release 20261111's, each with the UTC
    day its decisions were written.

    This release rules no exclusion, so it has no ruled wave (finish_fable52's
    decided_on). The only wave allowed is the triage wave
    (the spec's triage_decided_on, written on its
    triage_adjudications_written_on), only when the spec lists triage
    decisions, and its decisions are exactly theirs. Each written day must be
    a real YYYY-MM-DD day on or after its wave.

    Review r1, M14 (Z P3-5): the receipt does not bind the spec, so each day
    must also be the one the record's date conventions state for its wave
    (recorded_written_day): the frozen record took its sentence from the
    spec at the freeze, and the evidence must not name another day.
    """
    spec = driver.load_spec() if spec is None else spec
    days = {e["adjudicated_on"] for e in record["adjudications"]}
    waves = sorted(days - set(BASE_WAVES))
    expected = {}
    if spec.get("triage_adjudications"):
        expected[spec.get("triage_decided_on")] = (
            {driver.spec_key(item) for item in driver.triage_items(spec)},
            spec.get("triage_adjudications_written_on"),
        )
    driver.require(
        waves == sorted(expected),
        f"this release decides the waves {sorted(expected)} (the spec's triage "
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
    the record to them (freeze_adds1125.verify_judge_provenance). This step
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
            "judge_model": meta["judge_model_requested"],
            "case_failure_source": verdict["case_failure_source"],
            "case_failure_subtype": verdict["case_failure_subtype"],
            "reference_suspect": bool(verdict["reference_suspect"]),
            "judged_at_utc": meta["judged_at_utc"],
            "verdict_sha256": meta["verdict_sha256"],
        }
    driver.require(cases, "no committed decision is on a re-opened case")
    note = (
        f"The verdicts release {driver.RELEASE_TAG}'s adjudication entries "
        "name on the cases this release's new models re-opened: for each committed "
        "decision on such a case, the case's verdict in the exported stage, "
        "read by scripts/date_adds1125_judge_verdicts.py from verdict.json and "
        "its sha256-bound verdict.meta.json. The verdict each restatement "
        "replaced is release 20261111's entry (git show "
        f"{driver.BASE_COMMIT[:12]}:annotations/{driver.RUN_NAME}/"
        f"{driver.ADJUDICATIONS})."
    )
    for wave in new_waves(record):
        listed = sum(
            e["adjudicated_on"] == wave and case_id(e) in cases
            for e in record["adjudications"]
        )
        if listed == 1:
            note += f" The {wave} wave's decision is new and restates nothing."
        elif listed:
            note += (
                f" The {wave} wave's {listed} decisions are new and restate nothing."
            )
    return {
        "note": note,
        "release": driver.RELEASE_TAG,
        "base_commit": driver.BASE_COMMIT,
        "cases": dict(sorted(cases.items())),
    }


def base_evidence() -> dict:
    """Release 20261111's evidence, read from git at BASE_COMMIT. This step
    rewrites the working tree's copy; the base's has not changed since
    release 20261111 published it."""
    return json.loads(driver.base_commit_blob(EVIDENCE.relative_to(ROOT)))


def base_wave_releases(waves: dict) -> dict:
    """Release 20261111's waves, the two it left unfilled now filled
    (fill_release). Waves after them are this release's own, uncommitted,
    from an earlier pass; they are dropped and written again.

    Review r1, M14 (Z P3-3): each of release 20261014's seven waves must be
    release 20261111's record of it, commit, release, pull request and day,
    as its evidence file holds them at BASE_COMMIT; each FILL_WAVES wave must
    be that record (unfilled) or its filled form, from an earlier pass."""
    driver.require(
        list(waves)[: len(BASE_WAVES)] == BASE_WAVES,
        "the evidence's waves are not release 20261111's",
    )
    ours = [
        wave
        for wave in list(waves)[len(BASE_WAVES) :]
        if waves[wave].get("commit") is None
        and waves[wave].get("release") == driver.RELEASE_TAG
    ]
    driver.require(
        ours == list(waves)[len(BASE_WAVES) :],
        "the evidence names waves after release 20261111's that are not this release's",
    )
    base = base_evidence()["wave_releases"]
    driver.require(
        list(base) == BASE_WAVES, "release 20261111's evidence names other waves"
    )
    unfilled = [wave for wave in BASE_WAVES if base[wave].get("commit") is None]
    driver.require(
        unfilled == list(FILL_WAVES)
        and all(base[wave].get("release") == FILL_RELEASE for wave in FILL_WAVES),
        f"release 20261111's evidence leaves {unfilled} unfilled, not {FILL_WAVES}",
    )
    filled = fill_release()
    # Review r1 (r1-freeze-3): Terra's check, restored. Each wave's decisions
    # were written no later than the commit that published them.
    late = [
        wave
        for wave in FILL_WAVES
        if not base[wave].get("adjudications_written_on", "9999")
        <= filled["committed_on"]
    ]
    driver.require(
        not late,
        f"release 20261111's waves {late} were written after its release was "
        f"committed ({filled['committed_on']})",
    )
    changed = [
        wave
        for wave in BASE_WAVES
        if waves[wave] != base[wave]
        and not (wave in FILL_WAVES and waves[wave] == filled)
    ]
    driver.require(
        not changed,
        f"the evidence's records of release 20261111's waves {changed} are not "
        "that release's",
    )
    out = {wave: waves[wave] for wave in BASE_WAVES}
    out.update({wave: dict(filled) for wave in FILL_WAVES})
    return out


def fill_published(filled: dict) -> dict[str, dict]:
    """For each decision of release 20261111's FILL_WAVES, as BASE_COMMIT's
    record holds it, the verdict that release published, in the form
    date_terra_judge_verdicts.updated_evidence wrote for the 2026-10-14 wave.

    Review r1 (r1-freeze-3): a committed wave's release published the verdict
    each of its decisions reviewed (tests/test_adjudications.py), so filling
    a wave's commit fills its decisions' 'published' too. Release 20261111's
    evidence lists each of these cases, without a 'published'."""
    base = base_evidence()["cases"]
    published = {}
    for entry in driver.base_adjudication_record()["adjudications"]:
        if entry["adjudicated_on"] not in FILL_WAVES:
            continue
        case = case_id(entry)
        driver.require(
            case in base and "published" not in base[case],
            f"{case}: release 20261111's evidence does not list it unpublished",
        )
        published[case] = {
            "release": filled["release"],
            "commit": filled["commit"],
            "judge_model": entry["judge_model"],
            "case_failure_source": entry["judge_failure_source"],
            "case_failure_subtype": entry["judge_failure_subtype"],
            "judged_on_utc": entry.get("judged_on_utc"),
        }
    driver.require(
        published, f"release 20261111 published no {list(FILL_WAVES)} decision"
    )
    return published


def verify_base_cases(
    evidence: dict, ours: set[str], fills: dict[str, dict] | None = None
) -> None:
    """Review r1, M14 (Z P3-3): every case outside this release's waves is
    release 20261111's evidence for it, and so is the rest of the file
    beside the waves. A case this release's waves decide keeps release
    20261111's fields too, if it has any, besides the two this step writes:
    'current', the stage verdict, and 'published', which it drops. A case
    of the filled waves (``fills``, fill_published) may also carry the
    'published' an earlier pass of this step gave it, and nothing else
    (review r1, r1-freeze-3). The check reads every case of this release's
    waves that either file lists, so the evidence cannot drop one that
    carries other fields in release 20261111's evidence, and the step never
    recreates such a case without them (review r7, r7-round-diff-1)."""
    fills = fills or {}
    base = base_evidence()
    driver.require(
        {k: v for k, v in evidence.items() if k not in ("wave_releases", "cases")}
        == {k: v for k, v in base.items() if k not in ("wave_releases", "cases")},
        "the evidence's note or fields are not release 20261111's",
    )
    cases, before = evidence["cases"], base["cases"]
    changed = sorted(
        case
        for case in set(cases) | set(before)
        if case not in ours
        and cases.get(case) != before.get(case)
        and not (
            case in fills
            and cases.get(case) == {**before[case], "published": fills[case]}
        )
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
        f"the evidence's cases {changed[:8]} are not release 20261111's",
    )


def updated_evidence(evidence: dict, stage: Path, record: dict) -> dict:
    """The evidence, checked against this release and given its waves:
    release 20261111's waves are all published, its two unfilled ones now
    with PR #260's merge and each of their decisions with the verdict that
    merge published (fill_published); this release's waves join uncommitted,
    and each of their decisions gains the stage verdict it names
    ('current') in place of any 'published'."""
    evidence = copy.deepcopy(evidence)
    waves = base_wave_releases(evidence["wave_releases"])
    fills = fill_published(waves[FILL_WAVES[0]])
    new = new_waves(record)
    verify_base_cases(
        evidence,
        {case_id(e) for e in record["adjudications"] if e["adjudicated_on"] in new},
        fills,
    )
    for case, published in fills.items():
        evidence["cases"][case]["published"] = dict(published)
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


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stage-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    record = committed_record()
    # Review r2, N5 (R P3-5): both files' contents, every check run, before
    # either write, so a refusal leaves both files as they were.
    restated = restatements(args.stage_dir, record)
    evidence = updated_evidence(
        json.loads(EVIDENCE.read_text()), args.stage_dir, record
    )
    OUT.write_text(json.dumps(restated, indent=1) + "\n")
    EVIDENCE.write_text(json.dumps(evidence, indent=2) + "\n")
    print(f"Wrote {OUT.relative_to(ROOT)} and {EVIDENCE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
