"""What the published reference record says of itself, read from its own files.

Two things about the reference answers were once typed into the code for each
release: the audit folder whose builder made them, and what the exclusion record
holds. Both are in the files the release publishes. The reference sidecar's last
``engine_upgrade`` revision names its builder, and every excluded output carries its
reason. The snapshot freeze and the paper read them here, so a new release needs no
edit to either. The export, the judge's cases and the paper also read here which
references a ruling set, and where each of those comes from.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from fractions import Fraction

from policybench.cents import as_written, same_to_the_cent
from policybench.reference_exclusions import (
    ENGINE_DEFECT,
    LATER_LAW,
    UNLISTED_INPUT,
    exclusion_basis,
)
from policybench.spec import metric_type_for_output
from policybench.strict_records import RecordError, by_output, is_amount

BUILDER_SCRIPT = "scripts/build_references_upgrade.py"
# What every upgrade builder's note says after its own path: how it builds households.
BUILDER_HOUSEHOLDS = (
    "; households from policybench.scenarios.Scenario.to_pe_household through "
    "reference_audit/2026-09-28/scripts/sweep.py build_situation, as in the "
    "2026-09-29 upgrade"
)
_BUILDER_NOTE = re.compile(
    r"(reference_audit/\d{4}-\d{2}-\d{2}-[a-z0-9-]+)/"
    + re.escape(BUILDER_SCRIPT + BUILDER_HOUSEHOLDS)
)

# The reasons an output is excluded, in the order the public description gives them.
REASONS = (UNLISTED_INPUT, ENGINE_DEFECT, LATER_LAW)

# Where a reference that a ruling set comes from. FROM_ENGINE: the engine's own run.
# FROM_WHOLE_DOLLARS: the whole dollars that the question shows, where that run gives
# another amount only because it uses the household's amounts with their cents. The
# engine gives such a reference when it gets the same whole dollars. ANOTHER_REASON: the
# run gives another answer for any other reason, which is the entry's own ``basis``.
# "law" is the builder's word for that one. Often the law isn't the reason, and the
# engine needn't be wrong, so no published words say either of the group.
FROM_ENGINE, ANOTHER_REASON, FROM_WHOLE_DOLLARS = "engine", "law", "whole dollars"
SOURCES = (FROM_ENGINE, ANOTHER_REASON, FROM_WHOLE_DOLLARS)
# The cause of every whole-dollar reference, and of no other. The sidecar names a
# reference's cause and not its source, so this is how a reader of it tells them apart.
WHOLE_DOLLARS_CAUSE = "the question's whole dollars"


def builder_note(folder: str) -> str:
    """The ``builder`` note of the upgrade whose builder is in ``folder``."""
    return f"{folder}/{BUILDER_SCRIPT}{BUILDER_HOUSEHOLDS}"


def builder_folder(note: object) -> str | None:
    """The audit folder a ``builder`` note names, or None for any other note. The
    whole note must have the upgrade builders' form."""
    match = _BUILDER_NOTE.fullmatch(note) if isinstance(note, str) else None
    return match.group(1) if match else None


def upgrade_folders(revisions: Iterable[dict], known: Iterable[str]) -> tuple[str, ...]:
    """``known``, then each further audit folder the sidecar's engine upgrades name,
    in the sidecar's order."""
    folders = list(known)
    for revision in revisions:
        if revision.get("kind") != "engine_upgrade":
            continue
        folder = builder_folder(revision.get("builder"))
        if folder is not None and folder not in folders:
            folders.append(folder)
    return tuple(folders)


# What a sidecar's lists of outputs give of each: its amounts.
_AMOUNTS = re.compile(r"previous|regenerated|frozen|\w+_value|value_on_\w+")


def outputs_once(revision: dict) -> dict:
    """``revision``, a sidecar's entry, once each of its lists names an output once and
    gives numbers for its amounts, and only a ruling's correction has the engine's value
    beside it. Every reader turns these lists into dictionaries or sets, which would
    keep one of two entries, and count true as 1."""
    label = f"the sidecar's {revision.get('kind')} entry of {revision.get('date')}"
    for name, items in revision.items():
        named = [
            isinstance(item, dict) and {"scenario_id", "variable"} <= item.keys()
            for item in (items if isinstance(items, list) else [])
        ]
        if not any(named):
            continue
        if not all(named):
            raise RecordError(f"{label}, in {name}, has an entry that names no output")
        by_output(items, f"{label}, in {name},")
        for item in items:
            wrong = sorted(
                field
                for field, value in item.items()
                if _AMOUNTS.fullmatch(field) and not is_amount(value)
            )
            if wrong:
                raise RecordError(
                    f"{label}, in {name}, gives {item['scenario_id']} "
                    f"{item['variable']} no number for {wrong}"
                )
            if "engine_value" in item and not is_correction(item):
                raise RecordError(
                    f"{label}, in {name}, gives {item['scenario_id']} "
                    f"{item['variable']} an engine_value and no authorities, so no "
                    "ruling keeps it apart from the engine"
                )
    return revision


def is_correction(change: dict) -> bool:
    """Whether a sidecar's ``changed`` entry is a reference a ruling corrected. Such
    an entry lists its ``authorities``; an engine's own move has none."""
    return "authorities" in change


def _moves(variable: str, before: float, after: float) -> bool:
    """Whether an engine moves an answer by more than a cent, or flips a yes or no."""
    if metric_type_for_output(variable) == "binary":
        return before != after
    return not abs(after - before) <= 0.01 + 1e-9


# How far the engine's amount on the question's whole dollars may lie from a reference
# that the release says it worked out from those. The paper, the card and the manifest
# all say "to within half a cent", so every such pair is held to this.
HALF_A_CENT = Fraction(1, 200)


def within_half_a_cent(variable: str, one: float, other: float) -> bool:
    """Whether two answers to ``variable`` are the same amount in dollars and cents and
    at most half a cent apart, or the same yes or no. Two amounts that round to the same
    cent can be almost a whole one apart."""
    return same_to_the_cent(variable, one, other) and (
        abs(as_written(one) - as_written(other)) <= HALF_A_CENT
    )


def reference_source(
    variable: str,
    reference: float,
    engine: float,
    with_cents: float,
    on_whole_dollars: float,
    engine_with_cents: float,
    engine_on_whole_dollars: float,
) -> str:
    """Where a reference comes from, worked out from amounts alone (``SOURCES``).

    ``engine`` is what the release's engine gives in its own run, on the household's
    amounts with their cents. The other four are about the calculation behind the
    accepted answers, which an earlier engine may have made. ``with_cents`` and
    ``on_whole_dollars`` are what it gives from those same amounts and from the whole
    dollars that the question shows. ``engine_with_cents`` and
    ``engine_on_whole_dollars`` are what that engine gives by itself from each.

    A reference comes from the whole dollars where the calculation gives it there and
    gives its engine's own number with the cents, both to the last digit. So nothing but
    the cents is between the two. That engine then has to give the reference as well, to
    within half a cent, on the whole dollars, and the release's engine may give at most
    a cent more or less than it with the cents. Otherwise no source can be named, and
    this raises: a person has to look at the answer.
    """
    if reference == engine:
        return FROM_ENGINE
    if with_cents == engine_with_cents != reference == on_whole_dollars:
        if not within_half_a_cent(variable, reference, engine_on_whole_dollars):
            raise ValueError(
                f"only the cents set the reference {reference!r} apart from the "
                f"engine's {engine_with_cents!r}, and on whole dollars the engine "
                f"gives {engine_on_whole_dollars!r}"
            )
        if _moves(variable, engine_with_cents, engine):
            raise ValueError(
                f"only the cents set the reference {reference!r} apart from the "
                f"{engine_with_cents!r} of the engine behind the accepted answers, and "
                f"the release's engine gives {engine!r}"
            )
        return FROM_WHOLE_DOLLARS
    return (
        FROM_ENGINE if same_to_the_cent(variable, reference, engine) else ANOTHER_REASON
    )


def keeps_the_digits(change: dict) -> bool:
    """Whether a ruling holds a reference at the value it has, which the engine gives in
    other last digits. Nothing changes, so the reference isn't one that was corrected,
    and its engine gives it to the cent."""
    return (
        is_correction(change)
        and "engine_value" not in change
        and "previous" in change
        and change["previous"] == change["regenerated"]
    )


def recorded_source(change: dict) -> str:
    """Where the sidecar says a reference that a ruling set comes from. One that isn't
    the engine's own has the engine's value beside it (``engine_value``), and the cause
    tells the whole dollars from any other reason."""
    if "engine_value" not in change:
        return FROM_ENGINE
    if change["cause"] == WHOLE_DOLLARS_CAUSE:
        return FROM_WHOLE_DOLLARS
    return ANOTHER_REASON


def references_by_source(
    revisions: Iterable[dict], excluded: Collection[tuple[str, str]] = ()
) -> dict[str, dict[tuple[str, str], dict]]:
    """The references that ``standing_corrections`` finds, by where each comes from."""
    found: dict[str, dict[tuple[str, str], dict]] = {source: {} for source in SOURCES}
    for key, change in standing_corrections(revisions, excluded).items():
        found[recorded_source(change)][key] = change
    return found


def standing_corrections(
    revisions: Iterable[dict], excluded: Collection[tuple[str, str]] = ()
) -> dict[tuple[str, str], dict]:
    """The scored references that rest on a ruling's correction now, each with the
    change that made it, whichever revision that was.

    A correction holds while its value is the one in the key. The sidecar lists every
    move of a reference, so a later change to the same one ends the correction or
    replaces it. A value that isn't the engine's own has that one beside it. It is
    ruled on again by every engine upgrade while the engine still gives another one.
    An upgrade that doesn't list it means the engine now gives the reference. An entry
    that only keeps the digits (``keeps_the_digits``) changes none of this.
    ``excluded`` is the outputs the key no longer scores.
    """
    standing: dict[tuple[str, str], dict] = {}
    for revision in map(outputs_once, revisions):
        if revision.get("kind") == "engine_upgrade":
            standing = {k: v for k, v in standing.items() if "engine_value" not in v}
        for change in revision.get("changed", []):
            if keeps_the_digits(change):
                continue
            key = change["scenario_id"], change["variable"]
            standing.pop(key, None)
            if is_correction(change) and key not in excluded:
                standing[key] = change
    return standing


def exclusions_by_basis(exclusions: Iterable[dict]) -> dict[str, dict[str, int]]:
    """For each reason, how many outputs each input or root cause excludes."""
    counts: dict[str, dict[str, int]] = {reason: {} for reason in REASONS}
    for entry in exclusions:
        if entry["reason_code"] not in counts:
            raise ValueError(f"unknown reason_code {entry['reason_code']!r}")
        bucket = counts[entry["reason_code"]]
        basis = exclusion_basis(entry)
        bucket[basis] = bucket.get(basis, 0) + 1
    return {reason: dict(sorted(bucket.items())) for reason, bucket in counts.items()}


def exclusions_by_reason(exclusions: Iterable[dict]) -> dict[str, int]:
    """How many outputs each reason excludes, a reason with none included."""
    return {
        reason: sum(bucket.values())
        for reason, bucket in exclusions_by_basis(exclusions).items()
    }


def _outputs(count: int, one: str, many: str) -> str:
    if count == 0:
        return f"No output {one}"
    return f"1 output {one}" if count == 1 else f"{count:,} outputs {many}"


def exclusion_summary_note(exclusions: Iterable[dict]) -> str:
    """The manifest's description of the exclusion record, with each reason's count."""
    counts = exclusions_by_reason(exclusions)
    if not any(counts.values()):
        return "No output is excluded. Every model is scored on every output."
    return " ".join(
        (
            "Outputs are removed from scoring for every model, symmetrically, for one "
            "of three reasons.",
            _outputs(counts[UNLISTED_INPUT], "depends", "depend")
            + " on an input or definition the prompt never states (a careful reader "
            "could take the stated facts either way).",
            _outputs(counts[ENGINE_DEFECT], "rests", "rest")
            + " on an engine that misapplies the law on facts the prompt states.",
            _outputs(counts[LATER_LAW], "rests", "rest")
            + " on a law or an official amount published after the references were "
            "frozen.",
            "Their rows stay in the payload with scored=false. An unlisted-input entry "
            "records the other reading and the reference under both readings; an "
            "engine-defect entry records the root cause, the law, the upstream issue "
            "and the corrected value; a later-law entry records what was published, "
            "the law and the value under it.",
        )
    )
