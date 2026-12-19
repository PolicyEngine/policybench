"""Wording amendments queued for a later board release.

``docs/queued_wording.json`` lists wording-only amendments of the decision
reasoning in the adjudication record that a later board release must apply.
Each item has the shape of an entry in a release stage's
``wording-amendments.json`` (``case_id``, ``field``, ``old``, ``new``,
``reason``), so a release driver can add the items to its stage's list. A stage
amendment applies only to a case the release re-judges; a queued one applies
whether or not the release re-judges its case. Triage rebuilds a case note's
adjudication sentence from the reasoning (``apply_adjudications``), so the case
note and the payload follow the record.

The queue names the release it follows (``queued_after``) and any later
release that carried it forward with a stated reason (``deferred_by``). While
the live pointer (``app/src/data.artifact.json``) names one of those releases,
an amendment may be pending. Once the pointer names any other release, no
record entry, case note or payload cell may hold a queued old text.
"""

from __future__ import annotations

import json
from collections.abc import Iterator

from policybench.adjudications import adjudication_sentence

QUEUE_KEYS = frozenset({"note", "queued_after", "deferred_by", "amendments"})
# A release stage's wording-amendments.json entry for the record's reasoning
# (finish_ergo.load_amendments). A queue item may amend only the reasoning,
# because triage rebuilds the case note's adjudication sentence from the
# reasoning.
AMENDMENT_KEYS = frozenset({"case_id", "field", "old", "new", "reason"})
QUEUED_FIELDS = frozenset({"reasoning"})
DEFERRAL_KEYS = frozenset({"release", "reason"})


class QueuedWordingError(ValueError):
    """The queue file is malformed."""


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def parse_queue(payload: object) -> dict:
    """``payload`` (the parsed queue file), checked for shape."""
    if not isinstance(payload, dict) or set(payload) != QUEUE_KEYS:
        raise QueuedWordingError(
            f"the queue must have exactly the keys {sorted(QUEUE_KEYS)}"
        )
    if not _text(payload["note"]) or not _text(payload["queued_after"]):
        raise QueuedWordingError("note and queued_after must be non-empty text")
    deferrals = payload["deferred_by"]
    if not isinstance(deferrals, list):
        raise QueuedWordingError("deferred_by must be a list")
    for item in deferrals:
        if not isinstance(item, dict) or set(item) != DEFERRAL_KEYS:
            raise QueuedWordingError(
                f"a deferral must have exactly the keys {sorted(DEFERRAL_KEYS)}: "
                f"{item!r}"
            )
        if not _text(item["release"]) or not _text(item["reason"]):
            raise QueuedWordingError(
                f"a deferral needs a release and a reason: {item!r}"
            )
    amendments = payload["amendments"]
    if not isinstance(amendments, list) or not amendments:
        raise QueuedWordingError("amendments must be a non-empty list")
    seen = set()
    for item in amendments:
        if not isinstance(item, dict) or set(item) != AMENDMENT_KEYS:
            raise QueuedWordingError(
                f"an amendment must have exactly the keys {sorted(AMENDMENT_KEYS)}: "
                f"{item!r}"
            )
        if not all(_text(item[key]) for key in AMENDMENT_KEYS):
            raise QueuedWordingError(
                f"every amendment field must be non-empty text: {item!r}"
            )
        if item["field"] not in QUEUED_FIELDS:
            raise QueuedWordingError(
                f"a queue item may amend only {sorted(QUEUED_FIELDS)}: {item!r}"
            )
        if item["old"] in item["new"] or item["new"] in item["old"]:
            raise QueuedWordingError(
                "old and new must not contain each other, or a case's state is "
                f"ambiguous: {item!r}"
            )
        key = (item["case_id"], item["old"])
        if key in seen:
            raise QueuedWordingError(
                f"the queue lists {item['case_id']} twice for one text"
            )
        seen.add(key)
    return payload


def load_queue(path) -> dict:
    """The queue file at ``path``, after ``parse_queue`` checks its shape."""
    with open(path, encoding="utf-8") as stream:
        return parse_queue(json.load(stream))


def queued_amendments(queue: dict) -> list[dict]:
    """Copies of the queued amendments, in a release stage's entry shape."""
    return [dict(item) for item in queue["amendments"]]


def pending_amendments(queue: dict, record_entries: list[dict]) -> list[dict]:
    """The queued amendments a release still has to apply to ``record_entries``.

    Pass the base release's record. An amendment is pending while its case's
    reasoning holds the old text. Once a release has applied it, or the
    decision has left the record, a later release skips it, so the repository
    keeps the queue file as the queue's record.
    """
    by_case = {case_id(entry): entry for entry in record_entries}
    return [
        dict(item)
        for item in queue["amendments"]
        if item["case_id"] in by_case
        and item["old"] in by_case[item["case_id"]]["reasoning"]
    ]


def pending_allowed(queue: dict, pointer_tag: str) -> bool:
    """Whether the release ``pointer_tag`` may still publish the old text."""
    releases = {queue["queued_after"]} | {d["release"] for d in queue["deferred_by"]}
    return pointer_tag in releases


def case_id(entry: dict) -> str:
    """An adjudication entry's audit case id (``us__scenario_007__snap``)."""
    return f"{entry['country']}__{entry['scenario_id']}__{entry['variable']}"


def payload_strings(payload: object) -> Iterator[str]:
    """Every string in a parsed JSON payload, object keys included.

    ``json.loads`` has already decoded every escape, so a queued text matches
    however the payload spelled it.
    """
    stack = [payload]
    while stack:
        value = stack.pop()
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            stack.extend(value)
            stack.extend(value.values())
        elif isinstance(value, list):
            stack.extend(value)


def queue_problems(
    queue: dict,
    *,
    record_entries: list[dict],
    case_notes: dict[str, str],
    pointer_tag: str,
    payload: object = None,
    published: list[str] | None = None,
) -> list[str]:
    """Where the committed files break the queue's rule.

    ``record_entries`` are the adjudication record's entries, ``case_notes``
    maps a case id to its case note, ``payload`` is the parsed snapshot
    payload, and ``published`` holds the raw text of each annotation CSV the
    release publishes (both checked only once the pointer has moved on). The
    CSV check searches the raw text: CSV quoting only doubles a quote
    character, so a field that holds a queued text puts it in the file with
    its quotes doubled, whatever a parser would make of the field. The search
    may also match across a field boundary; that refuses too, and no driver
    writes such a file.

    A queued case's reasoning holds one copy of the old text, one copy of the
    new text, or neither. Its case note carries the decision's adjudication
    sentence and agrees with the record on the old text. The queue leaves the
    rest of a note's adjudication structure to the driver's
    ``verify_adjudications_applied``, which treats every case alike: a
    decided case's note holds exactly one adjudication block, which starts
    with the sentence, and an undecided case's note holds none.
    A record entry or case note that holds a queued old text belongs to a
    queued case. Once the pointer names a release the queue does not allow as
    pending, no record entry, case note, annotation CSV field or payload
    string publishes a queued old text.
    """
    problems = []
    by_case = {case_id(entry): entry for entry in record_entries}
    may_pend = pending_allowed(queue, pointer_tag)
    queued = {}
    for item in queue["amendments"]:
        queued.setdefault(item["old"], set()).add(item["case_id"])
        case, old, new = item["case_id"], item["old"], item["new"]
        entry = by_case.get(case)
        reasoning = entry["reasoning"] if entry is not None else ""
        count = reasoning.count(old)
        if count > 1:
            problems.append(f"{case}: the reasoning holds the old text {count} times")
        if reasoning.count(new) > 1:
            problems.append(
                f"{case}: the reasoning holds the new text {reasoning.count(new)} times"
            )
        if count and new in reasoning:
            problems.append(
                f"{case}: the reasoning holds both the old and the new text"
            )
        note = case_notes.get(case)
        if entry is not None and note is None:
            problems.append(
                f"{case}: the record decides the case but it has no case note"
            )
        if (
            entry is not None
            and note is not None
            and adjudication_sentence(entry).strip() not in note
        ):
            problems.append(
                f"{case}: the case note does not carry the decision's "
                "adjudication sentence"
            )
        if note is not None and (old in note) != bool(count):
            problems.append(
                f"{case}: the case note and the record disagree on the queued text"
            )
        if not may_pend and (count or (note is not None and old in note)):
            problems.append(
                f"{case}: release {pointer_tag} still publishes the queued old text "
                f"{old[:60]!r}; apply the amendment or name {pointer_tag} in "
                "deferred_by with a reason"
            )
    for old, cases in queued.items():
        unqueued = sorted(
            case
            for case, entry in by_case.items()
            if old in entry["reasoning"] and case not in cases
        )
        if unqueued:
            problems.append(
                f"the record holds a queued old text in unqueued cases: {unqueued}"
            )
        unqueued_notes = sorted(
            case
            for case, note in case_notes.items()
            if old in note and case not in cases
        )
        if unqueued_notes:
            problems.append(
                "the case notes hold a queued old text in unqueued cases: "
                f"{unqueued_notes}"
            )
    if not may_pend and payload is not None:
        hits = dict.fromkeys(queued, 0)
        for text in payload_strings(payload):
            for old in hits:
                hits[old] += text.count(old)
        for old, count in hits.items():
            if count:
                problems.append(
                    f"release {pointer_tag}'s payload publishes the queued old text "
                    f"{old[:60]!r} {count} times"
                )
    if not may_pend and published is not None:
        for old in queued:
            forms = {old, old.replace('"', '""')}
            count = sum(text.count(form) for text in published for form in forms)
            if count:
                problems.append(
                    f"release {pointer_tag}'s annotation files publish the queued "
                    f"old text {old[:60]!r} {count} times"
                )
    return problems
