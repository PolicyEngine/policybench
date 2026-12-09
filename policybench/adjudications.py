"""Developer adjudications of judge verdicts.

The failure-audit judge may return a case as ``prompt_ambiguity`` or another
class outside the final set (``llm_error``, ``parse_contract_failure``). Such a
case is not publishable as-is: :mod:`policybench.annotation_validation` lists
its rows as unresolved. The developer resolves it by recording an adjudication
in ``annotations/<run>/<country>_adjudications.json`` beside the annotation
CSVs. Each entry keeps the judge's verdict verbatim next to the adjudicated
class and the reasoning, so the override stays auditable, and this module
applies the entries to the row annotations and case notes deterministically.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from policybench.annotation_taxonomy import (
    FAILURE_SOURCE_VALUES,
    FAILURE_SUBTYPE_VALUES,
)

CASE_KEY = ["country", "scenario_id", "variable"]
REQUIRED_FIELDS = (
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
    "reasoning",
)
FINAL_SOURCES = frozenset({"llm_error", "parse_contract_failure"})
# Row classes an adjudication leaves alone: a parse failure stays a parse
# failure, and a ceiling exhaustion is the run data's own record (collect_audit
# and the dashboard export force it onto its row), not a judge's verdict.
NON_SUBSTANTIVE_SOURCES = frozenset(
    {"parse_contract_failure", "budget_exhausted_at_ceiling"}
)
# A developer may affirm a judge's (or override a judge's) verdict as prompt
# ambiguity, or record a reference engine defect, only when the output is also
# removed from scoring for every model (see policybench.reference_exclusions);
# an ambiguous or defective reference is never scored.
AFFIRMABLE_WITH_EXCLUSION = frozenset(
    {"prompt_ambiguity", "reference_engine_defect", "reference_later_law"}
)
# The developer's verdict on a case's reference, recorded whenever the case
# carried a reference-suspect flag. Applying it clears the flag: "affirmed"
# keeps the output scored against the reference; "engine_defect" and
# "unlisted_input" go with an exclusion of the matching reason code.
REFERENCE_VERDICTS = {
    "affirmed": None,
    # The flagged reference was replaced by a regenerated one under a recorded
    # convention (the reference sidecar's revisions); the output stays scored.
    "regenerated": None,
    "engine_defect": "reference_engine_defect",
    "unlisted_input": "prompt_ambiguity",
    "later_law": "reference_later_law",
}


class AdjudicationError(ValueError):
    """An adjudication file is malformed or does not match the annotations."""


def load_adjudications(path: Path) -> list[dict]:
    """Read and validate an adjudication file; an absent file means none."""
    if not path.exists():
        return []
    return parse_adjudications(json.loads(path.read_text()), path)


def parse_adjudications(payload: dict, path: Path | str) -> list[dict]:
    """Validate an adjudication record already in memory.

    ``path`` only names the record in error messages, so a record can be
    checked before it is written anywhere.
    """
    entries = payload.get("adjudications")
    if not isinstance(entries, list):
        raise AdjudicationError(f"{path}: 'adjudications' must be a list")
    seen: set[tuple[str, str, str]] = set()
    for entry in entries:
        missing = [field for field in REQUIRED_FIELDS if not entry.get(field)]
        if missing:
            raise AdjudicationError(f"{path}: entry missing {missing}: {entry}")
        adjudicated = entry["adjudicated_failure_source"]
        excluded = bool(entry.get("excluded_from_scoring", False))
        if adjudicated in AFFIRMABLE_WITH_EXCLUSION:
            if not excluded:
                raise AdjudicationError(
                    f"{path}: adjudicated_failure_source {adjudicated!r} requires "
                    "excluded_from_scoring: true (an ambiguous output is not scored)"
                )
        elif adjudicated not in FINAL_SOURCES:
            raise AdjudicationError(
                f"{path}: adjudicated_failure_source must be final, got {adjudicated!r}"
            )
        elif excluded:
            raise AdjudicationError(
                f"{path}: excluded_from_scoring is only valid with "
                f"{' or '.join(sorted(AFFIRMABLE_WITH_EXCLUSION))}, got {adjudicated!r}"
            )
        verdict = entry.get("reference_verdict")
        if verdict is not None:
            if verdict not in REFERENCE_VERDICTS:
                raise AdjudicationError(
                    f"{path}: unknown reference_verdict {verdict!r}"
                )
            expected = REFERENCE_VERDICTS[verdict]
            if expected is None:
                if excluded or adjudicated not in FINAL_SOURCES:
                    raise AdjudicationError(
                        f"{path}: an {verdict} reference keeps the output scored "
                        f"with a final class, got {adjudicated!r}, excluded={excluded}"
                    )
            elif adjudicated != expected:
                raise AdjudicationError(
                    f"{path}: reference_verdict {verdict!r} requires "
                    f"adjudicated_failure_source {expected!r}, got {adjudicated!r}"
                )
            if not entry.get("reference_basis"):
                raise AdjudicationError(
                    f"{path}: reference_verdict needs reference_basis (the law or "
                    f"evidence the verdict rests on): {entry}"
                )
        if "judge_reference_suspect" in entry and not isinstance(
            entry["judge_reference_suspect"], bool
        ):
            raise AdjudicationError(
                f"{path}: judge_reference_suspect must be true or false: {entry}"
            )
        if entry.get("judge_reference_suspect") and not verdict:
            raise AdjudicationError(
                f"{path}: a case the judge flagged needs a reference_verdict: {entry}"
            )
        if verdict is not None:
            pass
        elif adjudicated in ("reference_engine_defect", "reference_later_law"):
            raise AdjudicationError(
                f"{path}: {adjudicated} requires a reference_verdict"
            )
        for field in ("judge_failure_source",):
            if entry[field] not in FAILURE_SOURCE_VALUES:
                raise AdjudicationError(f"{path}: unknown {field} {entry[field]!r}")
        for field in ("judge_failure_subtype", "adjudicated_failure_subtype"):
            if entry[field] not in FAILURE_SUBTYPE_VALUES:
                raise AdjudicationError(f"{path}: unknown {field} {entry[field]!r}")
        key = tuple(entry[column] for column in CASE_KEY)
        if key in seen:
            raise AdjudicationError(f"{path}: duplicate adjudication for {key}")
        seen.add(key)
    return entries


_ADJUDICATION_MARKER = "Developer adjudication ("
# Where an adjudication block starts: the marker at the start of a case note
# or after any whitespace. apply_adjudications separates the block from the
# note's prose with a space; a later note amendment may make that a newline,
# a CRLF or other whitespace.
_ADJUDICATION_BLOCK = re.compile(r"(?<!\S)" + re.escape(_ADJUDICATION_MARKER))


def _adjudication_block_start(note: str) -> int:
    """Where the first adjudication block of ``note`` starts, or -1."""
    match = _ADJUDICATION_BLOCK.search(note)
    return -1 if match is None else match.start()


def _strip_adjudication_sentence(note: str) -> str:
    """Drop a previously appended adjudication block so a revision replaces it.

    The note loses its first block (:func:`_adjudication_block_start`),
    everything after it, and the whitespace that separates it from the prose.
    A note apply_adjudications wrote therefore loses exactly the sentence it
    appended, leading space included.
    """
    start = _adjudication_block_start(note)
    return note if start < 0 else note[:start].rstrip()


_REFERENCE_VERDICT_PHRASES = {
    "affirmed": "Reference affirmed",
    "regenerated": "Reference regenerated",
    "engine_defect": "Reference is an engine defect; output excluded from scoring",
    "unlisted_input": (
        "Reference depends on an unlisted input; output excluded from scoring"
    ),
    "later_law": (
        "Reference depends on law published after the reference freeze; output "
        "excluded from scoring"
    ),
}


def adjudication_sentence(entry: dict) -> str:
    """The sentence a case note carries once ``entry`` has been applied."""
    sentence = (
        f" Developer adjudication ({entry['adjudicated_on']}): the judge "
        f"({entry['judge_model']}) returned {entry['judge_failure_source']}; "
        f"adjudicated {entry['adjudicated_failure_source']} "
        f"({entry['adjudicated_failure_subtype']}). {entry['reasoning']}"
    )
    verdict = entry.get("reference_verdict")
    if verdict:
        sentence += (
            f" {_REFERENCE_VERDICT_PHRASES[verdict]} ({entry['reference_basis']})."
        )
    return sentence


def adjudication_note_problem(note: str, entry: dict | None) -> str | None:
    """How a case note breaks the adjudication rule, or None if it keeps it.

    ``entry`` is the record's decision on the note's case, or None when the
    record decides no adjudication for it. A decided case's note holds
    exactly one adjudication block, and that block starts with
    ``adjudication_sentence(entry)``, reasoning included. Any whitespace may
    separate the block from the prose before it, and a release's own note
    amendment may add text after the sentence. An undecided case's note holds
    no block, so the note of a decision that leaves the record cannot keep
    its old one.

    The marker (``Developer adjudication (``) may appear nowhere else in the
    note: not in the prose, not after the sentence, and not glued to the text
    before it. Only the current sentence itself may hold more than its own
    header (its free-text reasoning or reference basis may quote the marker,
    for example). So a second block, a stale one with an earlier date or
    judge attribution, and a copy of the current one fail however they are
    separated.

    Limits: the marker is literal and case-sensitive, so a block reworded
    away from it is not recognized. Text after the sentence that holds no
    marker passes as amendment prose, so the tail of an older sentence of
    which the current one is a prefix cannot be told apart from it. The rule
    sees the note it is given: pandas' default CSV reader ends a field at a
    NUL, so a caller that reads a published file must also refuse NULs
    (:func:`verify_annotation_csv_bytes`).
    """
    if entry is None:
        blocks = note.count(_ADJUDICATION_MARKER)
        if blocks:
            return (
                f"holds {blocks} adjudication block(s), but the record decides "
                "no adjudication for the case (a dropped decision's stale block?)"
            )
        return None
    start = _adjudication_block_start(note)
    sentence = adjudication_sentence(entry).strip()
    if start < 0 or not note.startswith(sentence, start):
        return (
            "does not carry the recorded adjudication sentence as its first "
            "adjudication block (revised record not re-applied, or a stale "
            "block before it?)"
        )
    end = start + len(sentence)
    stray = [
        match.start()
        for match in re.finditer(re.escape(_ADJUDICATION_MARKER), note)
        if match.start() < start or match.end() > end
    ]
    if stray:
        return (
            f"holds {1 + len(stray)} adjudication blocks; only the recorded "
            "adjudication sentence may carry one (a stale or competing block?)"
        )
    return None


def _case_mask(frame: pd.DataFrame, entry: dict) -> pd.Series:
    mask = pd.Series(True, index=frame.index)
    for column in CASE_KEY:
        mask &= frame[column].astype(str) == str(entry[column])
    return mask


def apply_adjudications(
    rows: pd.DataFrame,
    cases: pd.DataFrame,
    adjudications: list[dict],
) -> tuple[pd.DataFrame, pd.DataFrame, list[dict]]:
    """Return adjudicated copies of the row annotations and case notes.

    An adjudication is a case-level decision: every substantive row of the
    case (anything but a :data:`NON_SUBSTANTIVE_SOURCES` row, which keeps its
    class) takes the adjudicated source and subtype, so re-applying a
    revised record updates rows an earlier application already rewrote. The
    case note's ``case_failure_sources`` and
    ``case_failure_subtypes`` take the adjudicated class, and the case
    annotation gains a sentence recording the adjudication. The third return
    value reports what changed per adjudication.
    """
    rows = rows.copy()
    cases = cases.copy()
    report: list[dict] = []
    for entry in adjudications:
        row_mask = _case_mask(rows, entry) & ~rows["failure_source"].astype(str).isin(
            NON_SUBSTANTIVE_SOURCES
        )
        case_mask = _case_mask(cases, entry)
        if not case_mask.any():
            raise AdjudicationError(
                f"adjudication targets an unknown case: {[entry[c] for c in CASE_KEY]}"
            )
        before = rows.loc[row_mask, ["failure_source", "failure_subtype"]].copy()
        rows.loc[row_mask, "failure_source"] = entry["adjudicated_failure_source"]
        rows.loc[row_mask, "failure_subtype"] = entry["adjudicated_failure_subtype"]
        changed = int(
            (before != rows.loc[row_mask, ["failure_source", "failure_subtype"]])
            .any(axis=1)
            .sum()
        )
        if entry.get("reference_verdict"):
            # The developer's verdict resolves the judge's reference-suspect
            # flag on every row of the case, parse failures included.
            if "reference_suspect" in rows.columns:
                rows.loc[_case_mask(rows, entry), "reference_suspect"] = False
            if "reference_suspect" in cases.columns:
                cases.loc[case_mask, "reference_suspect"] = False
        cases.loc[case_mask, "case_failure_sources"] = entry[
            "adjudicated_failure_source"
        ]
        cases.loc[case_mask, "case_failure_subtypes"] = entry[
            "adjudicated_failure_subtype"
        ]
        sentence = adjudication_sentence(entry)
        notes = cases.loc[case_mask, "case_annotation"].astype(str)
        cases.loc[case_mask, "case_annotation"] = [
            _strip_adjudication_sentence(note).rstrip() + sentence for note in notes
        ]
        report.append(
            {
                "case": [entry[c] for c in CASE_KEY],
                "rows_rewritten": changed,
                "from": entry["judge_failure_source"],
                "to": entry["adjudicated_failure_source"],
            }
        )
    return rows, cases, report


def verify_adjudications_applied(
    rows: pd.DataFrame,
    cases: pd.DataFrame,
    adjudications: list[dict],
) -> None:
    """Raise unless the annotations agree with the complete adjudication record.

    For every entry: no substantive row of the case (anything but a
    :data:`NON_SUBSTANTIVE_SOURCES` row, which apply_adjudications leaves
    alone) still carries the judge's non-final verdict, and every one carries
    the adjudicated source and subtype; the case note carries the adjudicated
    source and subtype, and exactly one adjudication block, which starts with
    the exact adjudication sentence, reasoning included
    (:func:`adjudication_note_problem`). Every other case's note holds no
    adjudication block. A revised record therefore fails verification until
    it is re-applied, a record edited to disagree with the rows fails closed,
    and a case note cannot publish a stale or competing block, or keep the
    block of a decision that left the record.
    """
    for entry in adjudications:
        key = [entry[c] for c in CASE_KEY]
        row_mask = _case_mask(rows, entry)
        case_mask = _case_mask(cases, entry)
        if not case_mask.any() or not row_mask.any():
            raise AdjudicationError(f"adjudicated case missing from annotations: {key}")
        case_rows = rows.loc[row_mask]
        substantive = case_rows[
            ~case_rows["failure_source"].astype(str).isin(NON_SUBSTANTIVE_SOURCES)
        ]
        # A recorded ceiling exhaustion is run data even when the judge also
        # chose that class for the case.
        stray = substantive[
            substantive["failure_source"].astype(str) == entry["judge_failure_source"]
        ]
        affirmed = entry["judge_failure_source"] == entry["adjudicated_failure_source"]
        if (
            entry["judge_failure_source"] not in FINAL_SOURCES
            and not affirmed
            and not stray.empty
        ):
            raise AdjudicationError(
                f"{len(stray)} rows of {key} still carry the judge's "
                f"{entry['judge_failure_source']} verdict"
            )
        off_source = substantive[
            substantive["failure_source"].astype(str)
            != entry["adjudicated_failure_source"]
        ]
        off_subtype = substantive[
            substantive["failure_subtype"].astype(str)
            != entry["adjudicated_failure_subtype"]
        ]
        if not off_source.empty or not off_subtype.empty:
            raise AdjudicationError(
                f"{len(off_source)} rows of {key} carry a source other than "
                f"{entry['adjudicated_failure_source']!r} and {len(off_subtype)} a "
                f"subtype other than {entry['adjudicated_failure_subtype']!r}"
            )
        sources = set(cases.loc[case_mask, "case_failure_sources"].astype(str))
        subtypes = set(cases.loc[case_mask, "case_failure_subtypes"].astype(str))
        if sources != {entry["adjudicated_failure_source"]} or subtypes != {
            entry["adjudicated_failure_subtype"]
        }:
            raise AdjudicationError(
                f"case note for {key} carries {sources}/{subtypes}, expected "
                f"{entry['adjudicated_failure_source']!r}/"
                f"{entry['adjudicated_failure_subtype']!r}"
            )
        if entry.get("reference_verdict"):
            for frame, mask, label in (
                (rows, row_mask, "rows"),
                (cases, case_mask, "case note"),
            ):
                if "reference_suspect" not in frame.columns:
                    continue
                flags = frame.loc[mask, "reference_suspect"].map(_truthy)
                if flags.any():
                    raise AdjudicationError(
                        f"{label} of {key} still carry reference_suspect after "
                        "the reference verdict"
                    )
        for note in cases.loc[case_mask, "case_annotation"].map(_note_text):
            problem = adjudication_note_problem(note, entry)
            if problem:
                raise AdjudicationError(f"case note for {key} {problem}")
    # A frame with no case notes publishes no adjudication block.
    if "case_annotation" not in cases.columns:
        return
    decided = {tuple(str(entry[c]) for c in CASE_KEY) for entry in adjudications}
    for key, note in zip(
        cases[CASE_KEY].astype(str).itertuples(index=False, name=None),
        cases["case_annotation"].map(_note_text),
    ):
        if key in decided:
            continue
        problem = adjudication_note_problem(note, None)
        if problem:
            raise AdjudicationError(f"case note for {list(key)} {problem}")


def verify_annotation_csv_bytes(path: Path) -> None:
    """Raise if an annotation CSV holds a NUL byte.

    pandas' default (C) CSV reader ends a field at a NUL, so the text after
    one, such as a stale adjudication block, never reaches the frames that
    verify_adjudications_applied checks, while the freeze publishes the file
    byte for byte. No annotation CSV on main has held a NUL, so any NUL is
    refused.
    """
    count = path.read_bytes().count(b"\x00")
    if count:
        raise AdjudicationError(
            f"{path} holds {count} NUL byte(s); pandas' CSV reader would hide "
            "the text after each from verify_adjudications_applied"
        )


def _note_text(value: object) -> str:
    """A case note as text: an empty note that ``pd.read_csv`` read as missing
    is empty. (Under pandas 3's string dtype, ``astype(str)`` keeps a missing
    value as NaN rather than the string "nan".)"""
    return "" if pd.isna(value) else str(value)


def _truthy(value: object) -> bool:
    return str(value).strip().lower() in {"true", "1", "yes"}


def unresolved_suspect_cases(
    cases: pd.DataFrame, adjudications: list[dict]
) -> list[tuple[str, str, str]]:
    """Cases still flagged reference-suspect with no developer reference verdict.

    A frozen snapshot may not carry one: every flag the judge raises is settled
    by an adjudication that affirms the reference or excludes the output.
    """
    if "reference_suspect" not in cases.columns:
        return []
    decided = {
        tuple(str(e[c]) for c in CASE_KEY)
        for e in adjudications
        if e.get("reference_verdict")
    }
    flagged = cases.loc[cases["reference_suspect"].map(_truthy), CASE_KEY]
    return [
        tuple(str(v) for v in row)
        for row in flagged.itertuples(index=False)
        if tuple(str(v) for v in row) not in decided
    ]


def excluded_case_keys(adjudications: list[dict]) -> set[tuple[str, str]]:
    """Cases the record removes from scoring (must equal the exclusion record)."""
    return {
        (str(e["scenario_id"]), str(e["variable"]))
        for e in adjudications
        if e.get("excluded_from_scoring")
    }


def judge_ever_flagged(entry: dict) -> bool:
    """Whether any judge verdict the entry records flagged the case's reference.

    The record keeps every verdict a re-judge replaced (judge_previous) and a
    flag an earlier run raised (judge_reference_suspect_source, at the top level
    or on the judge_previous item it belongs to), so a case a later verdict no
    longer flags still counts as judge-flagged.
    """
    verdicts = [entry, *entry.get("judge_previous", [])]
    return any(
        bool(item.get("judge_reference_suspect"))
        or bool(item.get("judge_reference_suspect_source"))
        for item in verdicts
    )
