"""Data-driven manuscript values for the PolicyBench paper.

Every quantitative claim in ``paper/index.qmd`` reads from the single module
level instance ``r`` exposed here, mirroring the ``whatnut`` paper pattern. The
accessors return already-formatted strings (``f"{x:.1f}"``, ranges, model
names, leaderboards) computed from the FROZEN manuscript snapshot under
``paper/snapshot/20260501/`` and its ``manifest.json`` -- never from the live
``results/`` run output.

Sources, in order of authority:

* ``paper/snapshot/20260501/manifest.json`` -- snapshot/response dates, the
  US source-run label, PolicyEngine versions, the Microcosm dataset id, and the
  declared scope (households, output groups, models).
* ``paper/snapshot/20260501/runs/<us_label>/data.json.gz`` -- the frozen US
  dashboard payload: the frozen model roster, ``modelStats`` exact-match and
  within-1% scores, per-output ``programStats`` and ``failureModes``
  breakdowns, household and scored-output counts.
* ``paper/snapshot/20260501/model_serving_config.json`` -- the per-model
  serving treatments, their evidence kinds, and the registry commit.
* the frozen audit annotations dir (``manifest['audit_annotation_artifacts']``)
  -- the rows selected by the legacy threshold score, their adjudicated
  failure sources, and the developer adjudications that settle every
  reference-suspect flag.

The qmd imports ``r`` once in an ``#| echo: false`` setup cell and then every
inline number is a ```{python} r.field``` placeholder, so a future
snapshot refresh updates the prose with no edits to the manuscript text.
"""

from __future__ import annotations

import csv
import json
import math
import re
from collections import Counter
from collections.abc import Collection
from functools import cached_property
from pathlib import Path
from typing import Any

import pandas as pd

from policybench.accepted_engines import PREFIX
from policybench.accepted_engines import said as engines_said
from policybench.cents import same_to_the_cent
from policybench.output_scope import STATE_AGGREGATE
from policybench.publication_check import checked_build, checked_form, checked_table
from policybench.reference_exclusions import (
    ENGINE_DEFECT,
    LATER_LAW,
    UNLISTED_INPUT,
    exclusion_basis,
    exclusion_keys,
    load_reference_exclusions,
)
from policybench.reference_exclusions import FILENAME as EXCLUSIONS_FILENAME
from policybench.reference_readings import FILENAME as READINGS_FILENAME
from policybench.reference_readings import (
    AcceptedReadings,
    ReferenceReadingError,
    run_readings,
    verify_payload_readings,
)
from policybench.reference_record import (
    ANOTHER_REASON,
    FROM_ENGINE,
    FROM_WHOLE_DOLLARS,
    REASONS,
    exclusions_by_reason,
    is_correction,
    outputs_once,
    recorded_source,
    references_by_source,
    upgrade_folders,
)
from policybench.reviewed_files import approved_record
from policybench.saved_csv import read_csv
from policybench.snapshot_payload import read_run_payload
from policybench.spec import metric_type_for_output
from policybench.strict_records import read_record

# ``paper_results`` lives in ``policybench/``; the repo root is one level up.
ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_DIR = ROOT / "paper" / "snapshot" / "20260501"
# The frozen run's replayed households, traced from the disk caches, spend
# ledgers and smoke files (scripts/audit_latency_replays.py).
LATENCY_REPLAY_AUDIT = ROOT / "docs" / "latency_replay_audit" / "households.csv"

# The 2026-09-29 move from policyengine-us 1.755.4 to 2.15.17. Its audit,
# reference_audit/2026-09-28, holds the publication check, the sweep timing
# and the re-run sweeps below; they describe that upgrade, whichever upgrades
# follow it (the engine_upgrade_* accessors follow the last).
SEPTEMBER_UPGRADE_DATE = "2026-09-29"
UPGRADE_VERIFICATION = ROOT / "reference_audit" / "2026-09-28" / "verification"
# The sweep that rechecked every reference on the newest policyengine-us
# release when PolicyBench checked PyPI before publishing, with the fix module
# the references were built with.
PUBLICATION_CHECK_SWEEP = UPGRADE_VERIFICATION / "latest_final_2170.csv"
# When the reference sweep began, each release's PyPI upload time, and when
# PolicyBench read PyPI for the publication check.
SWEEP_TIMING = UPGRADE_VERIFICATION / "sweep_timing.json"
# What each exclusion sweep re-run on the reference engine moves.
RERUN_SWEEPS = UPGRADE_VERIFICATION / "rerun_sweeps.json"

# The phrase an upgrade's recheck reason uses for an output whose recorded
# defect the new engine fixes but whose reference rests on another one.
FURTHER_DEFECT = "rests on a further engine defect"
# A recheck of a new drop whose engine moved it to neither of its two values.
DEFECT_REMAINS = "this engine still has the defect"
# The phrase an upgrade's recheck uses for an output whose recorded defect the
# new engine fixes but whose reference the stated facts do not decide (as an
# earlier recheck found, e.g. scenario_080's SNAP on 2026-09-29): it stays
# excluded for an input the prompt does not state.
INDETERMINATE = "indeterminate on the stated facts"

# The past releases' upgrade audits, oldest first. The list is closed: a later
# release's audit is the one its own sidecar names (PaperResults.upgrade_audits).
# The snapshot sidecar's last engine_upgrade selects the published builder and
# timing record, even with a newer draft.
OCTOBER_UPGRADE_AUDITS = (
    "reference_audit/2026-10-09-engine-upgrade",
    "reference_audit/2026-10-12-engine-upgrade",
    "reference_audit/2026-10-22-engine-upgrade",
    "reference_audit/2026-12-03-engine-upgrade",
    "reference_audit/2026-12-06-engine-upgrade",
    "reference_audit/2026-12-12-engine-upgrade",
    "reference_audit/2026-12-17-engine-upgrade",
    "reference_audit/2026-12-18-engine-upgrade",
    "reference_audit/2026-12-20-engine-upgrade",
)
OCTOBER_UPGRADE_AUDIT = OCTOBER_UPGRADE_AUDITS[-1]
OCTOBER_SWEEP_TIMING = (
    ROOT / OCTOBER_UPGRADE_AUDIT / "verification" / "sweep_timing.json"
)


# What made-up answers score, inside an upgrade audit whose outputs accept several.
GUESSING_CONTROLS = "verification/guessing_controls.json"


def sweep_timing_path(audit: str) -> Path:
    """Where an upgrade audit keeps its sweep timing record."""
    if audit == OCTOBER_UPGRADE_AUDIT:
        return OCTOBER_SWEEP_TIMING
    return ROOT / audit / "verification" / "sweep_timing.json"


# The later-law root causes whose governing figure a state published. The abstract
# says "a state published" only while every later-law exclusion is one of these.
STATE_PUBLISHED_ROOT_CAUSES = frozenset({"la_2026_standard_deduction_unpublished"})

# How the paper names each engine defect an upgrade can fix, after the audits'
# own statements of them (reference_audit/2026-09-22/root_causes.json and
# reference_audit/2026-10-05-reference-adversary/proposed_changes.json). An
# upgrade that restores an output whose root cause has no name here stops the
# render, so a new fix is named before it is published.
ROOT_CAUSE_LABELS = {
    "az_standard_deduction_indexing": "Arizona's standard deduction indexing",
    "oh_medical_deduction_premiums": (
        "Ohio's medical deduction for health insurance premiums"
    ),
    "co_sales_tax_refund_surplus": "Colorado's 2026 sales tax refund",
    "ny_cdcc_606_c2": "New York's 2026 child and dependent care credit",
    "r01_ira_compensation": (
        "the IRA deduction's compensation limit and a dependent's contributions"
    ),
    "r02_ira_219g": "the IRA deduction's active-participant phase-out",
    "r03_estate_income": "estate income in gross income",
    "r05_nj_worker_ui": "New Jersey's worker unemployment and workforce contributions",
    "r06_wi_act15_before_refundable": (
        "Wisconsin's retirement income exclusion before refundable credits"
    ),
    "r07_idaho_health_premiums": "Idaho's subtraction for health insurance premiums",
    "r08_eitc_earned_income_deferrals": (
        "elective deferrals in the earned income behind the EITC and the "
        "refundable child tax credit"
    ),
    "r11_ca_itemized_conformity": "California's itemized deduction conformity",
    "r22_ma_part_a_loss_offset": "Massachusetts's Part A capital loss offset",
    "r30_snap_heat_and_eat_sua": "the heat-and-eat SNAP utility allowance",
    "r32_wi_capital_gain_distributions": (
        "Wisconsin's capital gain subtraction for distributions"
    ),
    # The 2026-10-12 audit's own fix module (not the 2026-09-22 audit's r33,
    # the Michigan child support cause): California adds back the federal
    # educator expense deduction (policyengine-us#10052).
    "r33_ca_educator_expense_addback": "California's educator expense addback",
}
# A fix module's file names the root cause it corrects: the cause, then an
# optional revision suffix (r02_ira_219g_v2.py corrects r02_ira_219g). A stem
# that is neither a named root cause nor an audit cause (rNN_...) is a
# convention or helper module, not a cause.
FIX_MODULE_STEM = re.compile(r"^(?P<stem>.+?)(?:_v\d+)?\.py$")
AUDIT_CAUSE = re.compile(r"^r\d+_")
# The same for the cause of a scored reference an upgrade changes.
CHANGE_CAUSE_LABELS = {
    "id_permanent_building_fund_tax": (
        "Idaho's $10 permanent building fund tax (Idaho Code 63-3082), which "
        "policyengine-us now counts in state income tax"
    ),
    # The 2026-10-22 audit's two scored changes (its README's table).
    # The paper's paragraph on that move states the breakfast laws' conditions,
    # which policyengine-us does not model.
    "state_universal_free_breakfast_10238": (
        "the free school breakfast that Pennsylvania (Act 33 of 2023) and "
        "Arkansas (Act 123 of 2025) give students at covered schools"
    ),
    "ca_snap_mce_no_net_income_test_10036": (
        "California's modified categorical eligibility for CalFresh, which has "
        "no net income test even for a household with an elderly or disabled "
        "member"
    ),
    # The 2026-12-03 audit's two scored changes (policyengine-us 2.60.0 -> 2.165.7).
    "ar_charitable_deduction_before_floor_11286": (
        "Arkansas's charitable deduction under Ark. Code 26-51-419(a)(1), "
        "which adopts IRC section 170 as of January 1, 2019 without the "
        "federal 0.5 percent floor"
    ),
    "mn_charitable_floor_10872": (
        "Minnesota's 1 percent charitable contribution floor under Minn. Stat. "
        "290.0122 subd. 4(a) (Laws 2026, ch. 128, art. 1, sec. 4, signed May "
        "27, 2026)"
    ),
    # The 2026-12-06 audit's two scored changes (policyengine-us 2.165.7 -> 2.173.0).
    "wi_medical_care_insurance_subtraction_11695": (
        "Wisconsin's 100 percent medical care insurance subtraction under "
        "Wis. Stat. 71.05(6)(b)19, 35, 38, and 42 (Schedule SB line 6)"
    ),
    # The December 17 audit carries forward both Wisconsin approvals.
    "wi_standard_deduction_11879": "Wisconsin's Form 1 standard deduction table",
    "la_snap_11908": "Louisiana SNAP eligibility and minimum benefit",
    "nj_childless_eitc_10525": (
        "New Jersey's earned income tax credit for childless filers over 64"
    ),
}
UPSTREAM_PR = re.compile(r"policyengine-us#(\d+)")

# The 2026-10-05 review of release dashboard-data-20260930. Each of its three
# audits recomputed every output on the reference engine under readings of an
# input the prompt never states. Each entry names the sweep's CSV, the column
# holding the reference system's own value (the sweep's baseline), and the
# columns holding the readings and checks it ran. The records the review added
# carry ``decided_on`` = REVIEW_DATE.
REVIEW_DATE = "2026-10-05"
# The day Max ruled on the reference adversary's records (d1022) and the
# Louisiana records (d994); each such record names its ruling in ``decision``.
RULING_DATE = "2026-10-06"
REVIEW_SWEEPS: dict[str, tuple[Path, str, tuple[str, ...]]] = {
    # State income tax in the federal SALT deduction
    # (reference_audit/2026-10-05/README.md).
    "salt_withholding": (
        ROOT
        / "reference_audit"
        / "2026-10-05"
        / "verification"
        / "sweep_salt_withholding.csv",
        "baseline",
        ("liability", "net", "zero"),
    ),
    # Medicare enrollment and the Part B premium in medical expenses
    # (reference_audit/2026-10-05-medicare-part-b/README.md).
    "medicare_part_b": (
        ROOT
        / "reference_audit"
        / "2026-10-05-medicare-part-b"
        / "verification"
        / "sweep_part_b.csv",
        "baseline",
        ("no_part_b", "not_enrolled", "not_enrolled_direct", "irmaa_from_2026_income"),
    ),
    # The optional employer pass-through of state paid-leave premiums
    # (reference_audit/2026-10-05-payroll/README.md).
    "payroll_optional_shares": (
        ROOT
        / "reference_audit"
        / "2026-10-05-payroll"
        / "verification"
        / "sweep_payroll_scope.csv",
        "final",
        ("scoped",),
    ),
}

NUMBER_WORDS = {
    0: "no",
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


def _series(parts: list[str]) -> str:
    """'a', 'a and b', or 'a, b and c'."""
    if len(parts) <= 2:
        return " and ".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


# The new engine-defect exclusions whose defect the release's engine fixes, by what
# still keeps each out.
FIXED_UNSTATED = f"{ENGINE_DEFECT}: fixed, a fact left open"
FIXED_FURTHER = f"{ENGINE_DEFECT}: fixed, a further defect"


def _new_exclusion_lead(total: int, moved: int, again: int = 0, engine="") -> str:
    """How many outputs a ruled upgrade excludes, how many changed value, and for how
    many (``again``) the new engine gives another value than the one they keep."""
    outputs = f"{count_word(total)} {'output' if total == 1 else 'outputs'}"
    if again:
        lead = (
            _new_exclusion_lead(total, moved)
            if moved
            else f"The release excludes {outputs}, which "
            f"{'keeps the value it was' if total == 1 else 'keep the values they were'}"
            " scored on."
        )
        some = "each" if again == total else f"{count_word(again)} of them"
        which = "it" if total == 1 else some
        return f"{lead} policyengine-us {engine} gives {which} another value."
    if not moved:
        stayed = "value" if total == 1 else "values"
        return f"The release excludes {outputs}, whose {stayed} stayed the same."
    return (
        f"The release excludes {count_word(moved)} "
        f"{'output' if moved == 1 else 'outputs'} whose values changed and "
        f"{count_word(total - moved)} whose values stayed the same."
    )


def _new_exclusion_reasons(by_reason: dict[str, int], engine: str) -> str:
    """Why those outputs left scoring, with each reason's count where there is more
    than one."""

    def why(reason: str, count: int, prompts: str) -> str:
        one = count == 1
        if reason == UNLISTED_INPUT:
            return f"{'depends' if one else 'depend'} on facts {prompts} open"
        rests = "rests" if one else "rest"
        defects = "a defect" if one else "defects"
        if reason == ENGINE_DEFECT:
            return f"{rests} on {defects} that policyengine-us {engine} still has"
        if reason in (FIXED_UNSTATED, FIXED_FURTHER):
            still = (
                f"but still {why(UNLISTED_INPUT, count, prompts)}"
                if reason == FIXED_UNSTATED
                else f"and on {'a further one' if one else 'further ones'} it still has"
            )
            return f"{rests} on {defects} that policyengine-us {engine} fixes {still}"
        return (
            f"{rests} on law or an official amount published after the reference freeze"
        )

    if len(by_reason) == 1:
        ((reason, count),) = by_reason.items()
        one = count == 1
        subject = "Its reference" if one else "Their references"
        prompts = "the prompt leaves" if one else "the prompts leave"
        return f"{subject} {why(reason, count, prompts)}."
    parts = [
        f"{count_word(count)} {why(reason, count, 'the prompts leave')}"
        for reason, count in by_reason.items()
    ]
    return f"Of these, {_series(parts)}."


def uploaded_phrase(uploaded: str, day: str) -> str:
    """When a wheel went up, as the timing sentences state it: the clock time,
    and the date too when the upload was not on ``day`` (the sweep's)."""
    clock = uploaded[11:16]
    if uploaded[:10] == day:
        return f"uploaded {clock} UTC"
    return f"uploaded {uploaded[:10]} at {clock} UTC"


def count_word(n: int) -> str:
    """A count as the paper writes it: a word up to ten, digits above."""
    return NUMBER_WORDS.get(n, f"{n:,}")


def moves_beyond_tolerance(variable: str, before: float, after: float) -> bool:
    """Whether a value change leaves the exact-match tolerance: more than $1
    for an amount output, any change for a 0/1 flag."""
    from policybench.analysis import within_dollars

    if metric_type_for_output(variable) == "amount":
        return not within_dollars(before, after)[0]
    return after != before


def partition_rerun_sweep_moves(
    summary: dict, excluded: frozenset[tuple[str, str]] | set[tuple[str, str]]
) -> dict[str, list[tuple[str, str, str]]]:
    """Split what the re-run sweeps move (verification/rerun_sweeps.json).

    Each listed move is (sweep, scenario_id, variable), compared with the
    sweep's own baseline (the same calculation without its fix or reading):
    scored outputs beyond the exact-match tolerance, scored outputs moved
    within it, and excluded outputs.
    """
    groups: dict[str, list[tuple[str, str, str]]] = {
        "scored_beyond_tolerance": [],
        "scored_within_tolerance": [],
        "excluded": [],
    }
    for sweep in summary["sweeps"]:
        for move in sweep["moves"]:
            if move["recomputed"] == move["baseline"]:
                continue
            key = (sweep["sweep"], move["scenario_id"], move["variable"])
            if (move["scenario_id"], move["variable"]) in excluded:
                groups["excluded"].append(key)
            elif moves_beyond_tolerance(
                move["variable"], move["baseline"], move["recomputed"]
            ):
                groups["scored_beyond_tolerance"].append(key)
            else:
                groups["scored_within_tolerance"].append(key)
    return groups


def partition_review_sweep_moves(
    moves: list[tuple[str, str, str, float, float]],
    excluded_before: frozenset[tuple[str, str]] | set[tuple[str, str]],
    excluded_now: frozenset[tuple[str, str]] | set[tuple[str, str]],
) -> dict[str, list[tuple[str, str, str]]]:
    """Split what the 2026-10-05 review's sweeps move.

    Each move is (sweep, scenario_id, variable, baseline, recomputed) for one
    reading or check whose value differs from the sweep's baseline. A move of
    an output excluded before the review is ``excluded_before``; of an output
    the review excluded, ``newly_excluded``; of an output still scored,
    ``scored_beyond_tolerance`` or ``scored_within_tolerance``. Every move
    lands in exactly one group, keyed (sweep, scenario_id, variable).
    """
    groups: dict[str, list[tuple[str, str, str]]] = {
        "excluded_before": [],
        "newly_excluded": [],
        "scored_beyond_tolerance": [],
        "scored_within_tolerance": [],
    }
    for sweep, scenario_id, variable, baseline, recomputed in moves:
        output = (scenario_id, variable)
        key = (sweep, scenario_id, variable)
        if output in excluded_before:
            groups["excluded_before"].append(key)
        elif output in excluded_now:
            groups["newly_excluded"].append(key)
        elif moves_beyond_tolerance(variable, baseline, recomputed):
            groups["scored_beyond_tolerance"].append(key)
        else:
            groups["scored_within_tolerance"].append(key)
    if sum(len(group) for group in groups.values()) != len(moves):
        raise AssertionError("review sweep partition lost or duplicated a move")
    return groups


def partition_engine_upgrade_changes(
    changes: list[dict],
    excluded: frozenset[tuple[str, str]] | set[tuple[str, str]],
    restored: frozenset[tuple[str, str]] | set[tuple[str, str]] = frozenset(),
) -> dict[str, list[dict]]:
    """Split an engine upgrade's changed outputs into four disjoint groups.

    ``excluded`` is the exclusion record once the upgrade was decided, and
    ``restored`` the outputs whose engine defects the upgrade fixes, scored at
    the new engine's values (those a published board excluded return to
    scoring; any a ruling decided while still scored stay scored). A change to
    an excluded output is a new exclusion; a
    change to a restored output is a restoration. Any other change is scored,
    and moves beyond the exact-match tolerance ($1 for an amount, any change
    for a 0/1 flag) or within it. Every change lands in exactly one group, so
    the four counts add up to the revision's changed list.
    """
    both = set(excluded) & set(restored)
    if both:
        raise ValueError(f"outputs both excluded and restored: {sorted(both)}")
    partition: dict[str, list[dict]] = {
        "scored_changes": [],
        "within_tolerance": [],
        "new_exclusions": [],
        "restored": [],
    }
    for change in changes:
        key = (change["scenario_id"], change["variable"])
        if key in excluded:
            partition["new_exclusions"].append(change)
            continue
        if key in restored:
            partition["restored"].append(change)
            continue
        beyond = moves_beyond_tolerance(
            change["variable"], change["previous"], change["regenerated"]
        )
        partition["scored_changes" if beyond else "within_tolerance"].append(change)
    if sum(len(group) for group in partition.values()) != len(changes):
        raise AssertionError(
            "engine upgrade partition lost or duplicated a change: "
            f"{ {name: len(group) for name, group in partition.items()} } "
            f"of {len(changes)}"
        )
    return partition


def engine_version_number(label: str) -> str:
    """'policyengine-us 2.15.17' -> '2.15.17' (a bare version is returned as is)."""
    return label.removeprefix("policyengine-us ")


def engine_version_key(version: str) -> tuple[int, ...]:
    """Numeric sort key of a policyengine-us release, so 2.4.0 < 2.15.17."""
    return tuple(int(part) for part in engine_version_number(version).split("."))


def engine_version_count_phrase(counts: dict[str, int]) -> str:
    """'52 computed with policyengine-us 1.755.4, 12 with 2.15.17': one clause
    per engine, oldest release first, for any number of engines."""
    ordered = sorted(counts, key=engine_version_key)
    clauses = [f"{counts[version]:,} with {version}" for version in ordered]
    if clauses:
        clauses[0] = (
            f"{counts[ordered[0]]:,} computed with policyengine-us {ordered[0]}"
        )
    return ", ".join(clauses)


def restored_split_sentence(restored: int, ruled: int, ruling_date: str) -> str:
    """Two sentences on the outputs an engine upgrade fixes: ``restored - ruled``
    that earlier releases excluded return to scoring at the new version's
    values, and ``ruled`` that rulings on ``ruling_date`` decided while they
    were still scored stay scored at them."""
    if not 0 <= ruled <= restored:
        raise ValueError(f"{ruled} ruled of {restored} fixed outputs")
    if not restored:
        return ""
    returned = restored - ruled
    defects = "defect" if restored == 1 else "defects"
    noun = "output" if restored == 1 else "outputs"
    lead = f"The move fixes the engine {defects} behind {count_word(restored)} {noun}."
    if not ruled:
        if restored == 1:
            return (
                f"{lead} An earlier release excluded it, and it returns to "
                "scoring at the new version's values."
            )
        return (
            f"{lead} Earlier releases excluded them, and they return to scoring "
            "at the new version's values."
        )
    if not returned:
        them, were, stay = (
            ("it", "it was", "it stays")
            if ruled == 1
            else ("them", "they were", "they stay")
        )
        return (
            f"{lead} The {ruling_date} rulings decided {them} while {were} still "
            f"scored, and {stay} scored at the new version's values."
        )
    which = "which returns" if returned == 1 else "which return"
    stays = "stays" if ruled == 1 else "stay"
    return (
        f"{lead} Earlier releases excluded {count_word(returned)} of them, {which} "
        f"to scoring at the new version's values; the other {count_word(ruled)}, "
        f"ruled on {ruling_date} while still scored, {stays} scored at those values."
    )


def restored_split_clause(restored: int, ruled: int, ruling_date: str) -> str:
    """The upgrades table's form of ``restored_split_sentence``: a verb phrase
    finishing "The move from policyengine-us X ...", with numerals as the rest
    of that cell writes counts. It names the ``restored`` outputs whose engine
    defects the upgrade fixes and, in parentheses, splits them as the sentence
    does: ``restored - ruled`` that earlier releases excluded return to
    scoring, and ``ruled`` that rulings on ``ruling_date`` decided while they
    were still scored stay scored. A lone output in either group is "one", not
    "1". With nothing fixed, it says the move returns no excluded output."""
    if not 0 <= ruled <= restored:
        raise ValueError(f"{ruled} ruled of {restored} fixed outputs")
    if not restored:
        return "returns no excluded output to scoring"
    returned = restored - ruled
    defects = "defect" if restored == 1 else "defects"
    noun = "output" if restored == 1 else "outputs"
    lead = f"fixes the engine {defects} behind {restored} {noun}"
    if not ruled:
        excluded = (
            "an earlier release excluded it, and it returns"
            if restored == 1
            else "earlier releases excluded them, and they return"
        )
        return f"{lead} ({excluded} to scoring at the new version's values)"
    if not returned:
        decided = (
            "it while it was still scored, and it stays"
            if ruled == 1
            else "them while they were still scored, and they stay"
        )
        return (
            f"{lead} (the {ruling_date} rulings decided {decided} scored at the new "
            "version's values)"
        )
    back = "one that earlier releases excluded returns"
    if returned > 1:
        back = f"{returned} that earlier releases excluded return"
    kept = f"the one ruled on {ruling_date} while still scored stays"
    if ruled > 1:
        kept = f"the {ruled} ruled on {ruling_date} while still scored stay"
    return f"{lead} ({back} to scoring at the new version's values; {kept} scored)"


def fixed_or_restored(ruled: int) -> str:
    """What the sentence naming an upgrade's fixes calls its outputs: "fixed"
    once rulings decided any of them while still scored, since those never
    left scoring, and "restored" when every one returns to scoring."""
    if ruled < 0:
        raise ValueError(f"{ruled} ruled outputs")
    return "fixed" if ruled else "restored"


# Why a question has several accepted answers, in every place that says it.
SEVERAL_ANSWERS_BECAUSE = (
    "the prompt or the question leaves a fact open, because a printed table or a "
    "rounding gives another amount than the exact rates, or because SNAP's amounts "
    "from October 2026, published after the reference freeze, count beside the earlier "
    "ones"
)


def several_answers_sentence(outputs: int, households: int) -> str:
    """How many scored outputs accept several answers, and how a model is scored on
    them."""
    if not outputs:
        return "Each scored output has one accepted answer."
    if outputs == 1:
        lead = "One scored output accepts several answers"
    else:
        where = "one household" if households == 1 else f"{households:,} households"
        lead = f"{_sentence_count(outputs)} scored outputs in {where} accept several "
        lead += "answers"
    return (
        f"{lead}, because {SEVERAL_ANSWERS_BECAUSE}. Each valid combination of "
        "readings gives one set of answers for the household, and PolicyBench scores a "
        "model on the set that gives it the highest weighted exact-match rate there. "
        "Every other score keeps that set."
    )


GUESSING_WAYS = ("accepting", "least row", "single answers only")
# The five made-up runs the scoring rule asks for, and what each has to say.
GUESSES = (
    "blank",
    "zeros, all no",
    "zeros, all yes",
    "zeros, fair yes/no guesses",
    "random amounts, fair yes/no guesses",
)
GUESSING_TRIALS = 1000


# The file inside a release's upgrade audit that says which accepted answers come from a
# state's tax table, by their place in the record of accepted answers and not by its
# words. Facts and readings count from 0, as they do there.
#   reference_readings_sha256  the record it is about
#   tax_methods  [[household, fact, ["schedule", "table", ...], apart], ...]: each open
#       fact about how a state's income tax is worked out, what each reading of it uses,
#       and whether its table is ever more than $1 from the first reading's schedule
#       with the other facts alike. The file says so because the record keeps one row
#       for all combinations with the same answers, and can lack the two that show it.
#   other_facts  {household: [fact, ...]}: each other fact that moves a state income tax
#   unsettled  [output, ...]: the state income taxes left out because nothing public at
#       the freeze settled what the state's tax table for the year gives. An earlier
#       release excluded each for another reason, which its exclusion record gives.
STATE_TABLES = "state_tables.json"
STATE_TABLE_FIELDS = {
    "reference_readings_sha256",
    "tax_methods",
    "other_facts",
    "unsettled",
}
# What a way of working out a state's income tax can move by itself. A fact that moves a
# benefit is about something else.
STATE_OUTPUTS = {STATE_AGGREGATE, "state_refundable_credits", "local_income_tax"}
# What it can also move, where the household deducts the state income tax it owes.
FEDERAL_OUTPUTS = {
    "federal_income_tax_before_refundable_credits",
    "federal_refundable_credits",
}


def _is_a_states_own(entry: dict, i: int) -> bool:
    """Whether the outputs that fact ``i`` moves can be a state tax method's. One that
    moves a federal answer too does so through the deduction for state tax. So with
    every other fact alike, it somewhere moves the state tax and no federal answer. The
    federal tax table never does: it moves a state's tax only through the federal."""
    outputs, moved = entry["outputs"], set(entry["facts"][i]["outputs"])
    federal = moved & FEDERAL_OUTPUTS
    if not moved <= STATE_OUTPUTS | FEDERAL_OUTPUTS or not federal <= set(outputs):
        return False
    if not federal:
        return True
    at, others = outputs.index(STATE_AGGREGATE), [outputs.index(v) for v in federal]
    alike: dict[tuple, dict[tuple, set[float]]] = {}
    for row in entry["rows"]:
        picks, values = row["readings"], row["values"]
        same = alike.setdefault((*picks[:i], *picks[i + 1 :]), {})
        same.setdefault(tuple(values[k] for k in others), set()).add(values[at])
    return any(len(state) > 1 for same in alike.values() for state in same.values())


def _state_tax_methods(
    readings: list[dict], sha256: str, named: dict
) -> dict[tuple[str, int], tuple[list[str], bool]]:
    """The tax methods a ``STATE_TABLES`` file names, once it fits the record: it says
    of every fact that moves a state income tax whether it is one, and of no other."""
    if set(named) != STATE_TABLE_FIELDS:
        raise ValueError(f"{STATE_TABLES} needs exactly {sorted(STATE_TABLE_FIELDS)}")
    if named["reference_readings_sha256"] != sha256:
        raise ValueError(f"{STATE_TABLES} is about other accepted answers")
    moves = {
        (entry["scenario_id"], i): fact
        for entry in readings
        for i, fact in enumerate(entry["facts"])
        if STATE_AGGREGATE in fact["outputs"]
    }
    entries = {entry["scenario_id"]: entry for entry in readings}
    told = Counter((home, fact) for home, fact, *_ in named["tax_methods"])
    told.update(
        (home, i) for home, facts in named["other_facts"].items() for i in facts
    )
    # True and false would find facts 1 and 0.
    unread = [place for place in told if type(place[1]) is not int]
    if unread:
        raise ValueError(f"{STATE_TABLES} counts a fact as {unread[:5]}, not a number")
    methods = {(home, fact): tuple(how) for home, fact, *how in named["tax_methods"]}
    unnamed, unknown = moves.keys() - told.keys(), told.keys() - moves.keys()
    problems = {
        "it leaves out these, which move a state income tax": unnamed,
        "it names these, which move no state income tax": unknown,
        "it names these twice": {place for place, n in told.items() if n > 1},
        "these aren't a state's tax method, or have other readings": {
            place
            for place, how in methods.items()
            if place in moves
            and (
                not _is_a_states_own(entries[place[0]], place[1])
                or [type(part) for part in how] != [list, bool]
                or len(how[0]) != len(moves[place]["readings"])
                or how[0][0] != "schedule"
                or set(how[0]) != {"schedule", "table"}
            )
        },
    }
    if any(problems.values()):
        said = "; ".join(f"{k}: {sorted(v)[:5]}" for k, v in problems.items() if v)
        raise ValueError(f"{STATE_TABLES} doesn't fit the accepted answers: {said}")
    return methods


def state_table_outputs(readings: list[dict], sha256: str, named: dict) -> list[str]:
    """The households whose state income tax accepts two amounts more than $1 apart
    where one open fact differs: whether the tax comes from the state's rate schedule,
    as in the reference, or from its tax table. ``named`` is what a ``STATE_TABLES``
    file says of the record ``readings``, whose file has this ``sha256``. It says of
    which households that is so, and the rows have to agree as far as they can tell."""
    methods = _state_tax_methods(readings, sha256, named)
    entries = {entry["scenario_id"]: entry for entry in readings}
    wrong = []
    for (home, i), (ways, apart) in methods.items():
        entry = entries[home]
        facts, outputs = entry["facts"], entry["outputs"]
        at = outputs.index(STATE_AGGREGATE)
        tables = {k for k, way in enumerate(ways) if way == "table"}
        others = facts[:i] + facts[i + 1 :]
        # The table's row and the schedule's agree on all that the method doesn't move,
        # and so do the rows kept in place of either.
        still = [k for k, v in enumerate(outputs) if v not in facts[i]["outputs"]]
        alike: dict[tuple, dict[int, float]] = {}
        near: dict[tuple, set[float]] = {}
        for row in entry["rows"]:
            picks, values = row["readings"], row["values"]
            alike.setdefault((*picks[:i], *picks[i + 1 :]), {})[picks[i]] = values[at]
            near.setdefault(tuple(values[k] for k in still), set()).add(values[at])
        shown = any(
            moves_beyond_tolerance(STATE_AGGREGATE, amounts[0], amounts[k])
            for amounts in alike.values()
            for k in tables & amounts.keys()
            if 0 in amounts
        )
        possible = any(
            moves_beyond_tolerance(STATE_AGGREGATE, min(amounts), max(amounts))
            for amounts in near.values()
        )
        # Every combination has its own row, so there is no other to know of.
        whole = len(alike) == math.prod(len(fact["readings"]) for fact in others)
        whole = whole and all(
            {0, *tables} <= amounts.keys() for amounts in alike.values()
        )
        if apart != shown and (shown or whole or not possible):
            wrong.append((home, i))
    if wrong:
        raise ValueError(
            f"{STATE_TABLES} doesn't fit the accepted answers: whether the table is "
            f"more than $1 from the schedule is wrong for {sorted(wrong)[:5]}"
        )
    found = {home for (home, _), (_, apart) in methods.items() if apart}
    return [home for home in entries if home in found]


def unsettled_state_tables(named: dict, excluded) -> list[str]:
    """The households of the outputs a ``STATE_TABLES`` file calls unsettled. Each has
    to be a state income tax among ``excluded``, and named once."""
    outputs = [tuple(x) for x in named["unsettled"]]
    wrong = [x for x in outputs if x not in excluded or x[1:] != (STATE_AGGREGATE,)]
    if wrong or len(outputs) != len(set(outputs)):
        raise ValueError(f"{STATE_TABLES} doesn't fit the release: {wrong[:5]}")
    return [scenario_id for scenario_id, _ in outputs]


def state_table_sentence(
    outputs: int, unsettled: Collection[str] = (), *, accepted: bool = True
) -> str:
    """What a release does with a state income tax output that the state's printed table
    and its rate schedule answer differently, and for how many outputs the two are more
    than $1 apart. ``accepted`` is false for a release with one answer to every
    question. ``unsettled`` has the state of each output that stays excluded because of
    its table too."""
    if not accepted:
        return (
            "A state income tax output is not scored where a state's tax table and its "
            "rate schedule differ by more than $1."
        )
    told = (
        "PolicyBench accepts a state's income tax from its rate schedule and from its "
        "printed table or schedule. "
    )
    if outputs:
        told += (
            f"The two differ by more than $1 for {count_word(outputs)} "
            f"output{'' if outputs == 1 else 's'} here."
        )
    else:
        told += "The two never differ by more than $1 here."
    if unsettled:
        states = sorted(set(unsettled))
        left_out = f"outputs, for households in {_ordinal_join(states)}, are"
        if len(unsettled) == 1:
            left_out = f"output, for a household in {states[0]}, is"
        told += (
            f" {count_word(len(unsettled)).capitalize()} more {left_out} not scored. "
            f"An earlier release excluded {'it' if len(unsettled) == 1 else 'each'} "
            "for another reason, which its exclusion record gives. There is a further "
            f"reason: {'the' if len(states) == 1 else 'each'} state's return calls for "
            "a tax table, and when PolicyBench froze the references, nothing public "
            "settled what the 2026 table gives."
        )
    return told


def check_guessing_record(record: dict, several: int) -> dict:
    """The controls of a ``guessing_controls.json``, once the record is known to be
    whole: every guess under every way of scoring, gains that are the differences they
    name, no fixed reading that scores more than the best one, and as many outputs with
    several answers as the release has."""
    problems = []
    controls = record.get("controls", {})
    if record.get("trials") != GUESSING_TRIALS:
        problems.append(f"{record.get('trials')} trials, not {GUESSING_TRIALS}")
    if set(controls) != {*GUESSES, "shares"}:
        problems.append(f"guesses {sorted(controls)}")

    def number(value: Any) -> bool:
        return type(value) in (int, float) and math.isfinite(value)

    for guess in GUESSES:
        scores = controls.get(guess, {})
        for way in GUESSING_WAYS:
            score, optional = scores.get(way), way == GUESSING_WAYS[-1]
            if way not in scores or (score is None and not optional):
                problems.append(f"no score for {guess!r}, {way}")
            elif score is not None and not (number(score) and 0 <= score <= 100):
                problems.append(f"{guess!r}, {way} is {score!r}")
            elif guess == "blank" and score:
                problems.append(f"blank answers score {score} ({way})")
            elif way != GUESSING_WAYS[0] and number(scores.get(GUESSING_WAYS[0])):
                if f"gain over {way}" not in scores:
                    problems.append(f"{guess!r} gives no gain over {way}")
                    continue
                gain = scores[f"gain over {way}"]
                least = None if score is None else scores[GUESSING_WAYS[0]] - score
                if least is None or not number(gain):
                    same = gain is least
                else:
                    same = abs(gain - least) < 1e-9
                # The best reading of a household is never worse than a fixed one. With
                # fewer outputs a score can go either way.
                if not same or (not optional and min(gain, least) < 0):
                    problems.append(f"{guess!r} gains {gain!r} over {way}")
    # Whether leaving those outputs out empties a household is the same for them all.
    out = GUESSING_WAYS[-1]
    if len({controls.get(guess, {}).get(out) is None for guess in GUESSES}) > 1:
        problems.append(f"only some guesses have a score for {out!r}")
    shares = controls.get("shares", {})
    for share in (
        "mean weight where yes and no both count",
        "mean weight of amounts that can match $0",
    ):
        value = shares.get(share)
        if not (number(value) and 0 <= value <= 100):
            problems.append(f"the {share} is {value!r}")
    if shares.get("of them accept several") != several:
        problems.append(
            f"{shares.get('of them accept several')!r} outputs with several answers, "
            f"where the release has {several}"
        )
    if problems:
        raise ValueError("the guessing controls aren't whole: " + "; ".join(problems))
    return controls


def always_zero_weighted_rates(
    scored: pd.DataFrame, scenarios: pd.DataFrame, readings: list[dict]
) -> dict[str, float]:
    """Weighted exact and within-1% rates of a predictor that always answers zero.
    ``scored`` is the reference without its excluded outputs, and ``readings`` the
    households with several accepted answers. Household ids are text in both tables.

    Computed through the canonical household-impact-weighting path
    (``weighted_hit_rate_scores_by_model`` over the headline-filtered reference
    outputs) -- the same aggregation that produces every model's
    ``exact``/``within1pct`` field in the leaderboard. Because the weighting
    down-weights zero-reference outputs, this baseline sits well below the unweighted
    zero share, which is why the weighted exact rate is not compressed and still
    discriminates between models.
    """
    import numpy as np

    from policybench.analysis import (
        accepted_readings_for,
        weighted_hit_rate_scores_by_model,
    )
    from policybench.spec import get_output_ids, output_group_id

    headline = set(get_output_ids("us", "headline"))
    ground_truth = scored[
        scored["variable"].map(output_group_id).isin(headline)
    ].reset_index(drop=True)
    market = dict(
        zip(
            scenarios["scenario_id"],
            pd.to_numeric(scenarios["total_income"], errors="coerce").fillna(0.0),
        )
    )

    predictions = ground_truth[["scenario_id", "variable"]].copy()
    predictions["model"] = "Always zero"
    predictions["prediction"] = np.zeros(len(ground_truth))
    rates = weighted_hit_rate_scores_by_model(
        ground_truth,
        predictions,
        market,
        country="us",
        # The baseline gets its best reading of each household, as models do.
        accepted=accepted_readings_for(
            ground_truth, predictions, readings, market, country="us"
        ),
    )
    return {
        "exact": float(rates["weighted_exact"].mean()) * 100,
        "within1pct": float(rates["weighted_within_1pct"].mean()) * 100,
    }


def check_always_zero(controls: dict, ours: float, path: Path) -> None:
    """The controls of the record at ``path`` are about the key that ``ours``, what
    always answering zero scores by the package, was worked out on."""
    theirs = controls["zeros, all no"]["accepting"]
    if abs(ours - theirs) > 1e-6:
        raise ValueError(f"always zero scores {ours} here and {theirs} in {path}")


def guessing_controls_sentence(controls: dict) -> str:
    """What made-up answers score where outputs accept several answers. ``controls``
    gives each guess's percentage under three ways of scoring (``GUESSING_WAYS``). The
    last is None where leaving those outputs out would empty a household."""

    def scores(guess: str) -> list[str]:
        values = [controls[guess][way] for way in GUESSING_WAYS]
        if None in values[:2]:
            raise ValueError(f"the guessing controls give no score for {guess!r}")
        return [f"{value:.1f}%" for value in values if value is not None]

    zeros, coins = scores("zeros, all no"), scores("zeros, fair yes/no guesses")
    ways = [
        "against the accepted answers",
        "against one fixed reading of each household (the one with the lowest value "
        "for its alphabetically first output, then its second, and so on)",
        "with the outputs that accept several answers left out",
    ]
    told = _ordinal_join([f"{score} {way}" for score, way in zip(zeros, ways)])
    averages = _ordinal_join(coins)
    both = controls["shares"]["mean weight where yes and no both count"]
    return (
        "Accepting several answers can also reward a guess, so PolicyBench scored "
        "made-up answers with a second scorer. Zero for every amount and no to every "
        f"eligibility question scores {told}. With zero for every amount and a coin "
        "toss for each eligibility question, the averages over 1,000 trials are "
        f"{averages}. "
        "Eligibility questions that accept both yes and no hold "
        f"{both:.1f}% of the average household's weight."
    )


def returned_outputs_sentence(
    several: int, corrected: int, kept: int, settled: int, whole_dollars: int = 0
) -> str:
    """How many outputs that earlier releases excluded a release scores again:
    ``several`` that accept several answers, and those with one answer. The release
    changes that answer (``corrected``), keeps the published one against its engine's
    (``kept``), works it out from the question's whole dollars (``whole_dollars``), or
    leaves it as it was (``settled``)."""
    one = corrected + kept + settled + whole_dollars
    total = several + one
    if not total:
        return "The release returns no excluded output to scoring."
    how = [
        clause
        for count, clause in (
            (corrected, "which the release changes"),
            (kept, "whose published value the release keeps"),
            (
                whole_dollars,
                "which the release works out from the question's whole dollars",
            ),
            (settled, "which the prompt settles"),
        )
        if count
    ]
    if total == 1:
        lead = "The release returns one excluded output to scoring."
        if several:
            return f"{lead} It accepts several answers."
        return f"{lead} It has one answer, {how[0]}."
    lead = f"The release returns {count_word(total)} excluded outputs to scoring."
    if not one:
        return f"{lead} Each accepts several answers."
    if not several:
        kinds = "Each has one answer"
    else:
        accept = "accepts" if several == 1 else "accept"
        have = "has" if one == 1 else "have"
        kinds = (
            f"Of these, {count_word(several)} {accept} several answers and "
            f"{count_word(one)} {have} one answer"
        )
    if len(how) == 1:
        return f"{lead} {kinds}, {how[0]}."
    if whole_dollars:
        clauses = [
            f"{verb} {count_word(count)}{after}"
            for count, verb, after in (
                (corrected, "changes", ""),
                (kept, "keeps the published value of", ""),
                (whole_dollars, "works out", " from the question's whole dollars"),
            )
            if count
        ]
        rest = f", and the prompt settles {count_word(settled)}" if settled else ""
        said = _ordinal_join(clauses)
        return f"{lead} {kinds}. Of those {count_word(one)}, the release {said}{rest}."
    those = f"of those {count_word(one)}"
    values = "value" if kept == 1 else "values"
    others = "other" if (settled or kept) == 1 else "others"
    split = f"The release changes {count_word(corrected)} {those}"
    if not corrected:
        split = (
            f"The release keeps the published {values} of {count_word(kept)} {those}"
        )
    elif not settled:
        split = f"{split} and keeps the published {values} of the {others}"
    elif kept:
        split = f"{split} and keeps the published {values} of {count_word(kept)} more"
    if settled:
        split = f"{split}, and the prompt settles the {others}"
    return f"{lead} {kinds}. {split}."


def keeps_published_value(change: dict) -> bool:
    """Whether a correction leaves the published value as it was, to the last digit."""
    return "previous" in change and change["previous"] == change["regenerated"]


# The most reasons a sentence lists. More than that are for the sidecar.
MOST_CAUSES = 5


def _stated_causes(corrections: list[dict]) -> str:
    """'for this reason: a', 'for these reasons: a (two) and b (one)', or where they
    are found, if there are too many for a sentence."""
    causes = Counter(change["cause"] for change in corrections)
    if len(causes) == 1:
        return f"for this reason: {next(iter(causes))}"
    if len(causes) > MOST_CAUSES:
        return "each for the reason that the reference sidecar gives for it"
    listed = _series([f"{cause} ({count_word(n)})" for cause, n in causes.items()])
    return f"for these reasons: {listed}"


def _split_causes(moved: list[dict]) -> str:
    """Why some of the references that a release changes do, as a sentence of its own
    after the one that counts them all."""
    if len({change["cause"] for change in moved}) > MOST_CAUSES:
        return (
            f"For {count_word(len(moved))} of them the reference sidecar gives the "
            "reason."
        )
    changes = "changes" if len(moved) == 1 else "change"
    causes = _stated_causes(moved)
    return f"{_sentence_count(len(moved))} of them {changes} {causes}."


def corrected_references_sentence(
    corrections: list[dict],
    engine: str,
    references: int,
    changes: list[dict] | None = None,
) -> str:
    """How many references a release corrects, why, and whether its engine gives the
    corrected value (``engine_value`` is there where it doesn't). A reference kept at
    its published value against the engine's is not corrected, and has its own sentence.
    So have the ones worked out from the question's whole dollars, and the ones that no
    ruling set and only the engine moved. Where there are any, the first sentence says
    how many of all the ``references`` change, those included, and the next ones split
    that number up. It has to be the number of references with another value in all of
    the release's ``changes``, the corrections if not given, where any other value
    counts, however near. No sentence says why the engine and the
    reference differ for more than one of them, unless its cause does: the reasons have
    nothing in common. And none says that a value was wrong, since the old one can be an
    accepted answer now."""
    whole = [c for c in corrections if recorded_source(c) == FROM_WHOLE_DOLLARS]
    others = [c for c in corrections if recorded_source(c) != FROM_WHOLE_DOLLARS]
    moved = [change for change in others if not keeps_published_value(change)]
    # One that the engine gives, at its published value, neither changes nor is kept
    # against anything.
    kept = [
        change
        for change in others
        if keeps_published_value(change) and recorded_source(change) == ANOTHER_REASON
    ]
    # Counted from the values alone, whatever the reasons say.
    every = corrections if changes is None else changes
    differing = [change for change in every if not keeps_published_value(change)]
    differ = len(differing)
    # What the engine moved and no ruling set. A list of corrections has none.
    engines = [] if changes is None else differing
    engines = [change for change in engines if not is_correction(change)]
    changed = len(moved) + len(whole) + len(engines)
    if changed != differ:
        raise ValueError(
            f"{differ} references have another value than the published one, "
            f"and {len(moved)} that rulings change, {len(whole)} from whole dollars "
            f"and {len(engines)} that only the engine moves don't add up to that"
        )
    if not (moved or kept or whole or engines):
        return "The release changes no reference."
    of_all = f"The release changes {count_word(changed)} of the {references:,} "
    parts = []
    total, other = len(moved), sum("engine_value" in change for change in moved)
    if moved and (whole or engines):
        parts.append(f"{of_all}references. {_split_causes(moved)}")
        if other == total:
            given = "another value" if total == 1 else "another value for each"
        elif not other:
            given = "that value" if total == 1 else "each of those values"
        else:
            given = (
                f"{count_word(total - other)} of those values, and another value for "
                f"the other {count_word(other)}"
            )
        parts.append(f"policyengine-us {engine} gives {given}.")
    elif moved:
        changes = "reference" if total == 1 else "references"
        parts.append(
            f"The release changes {count_word(total)} {changes}, "
            f"{_stated_causes(moved)}."
        )
        value = "the new value" if total == 1 else "each new value"
        if other == total:
            given = "another value" if total == 1 else "another value for each"
        elif not other:
            given = value
        else:
            given = (
                f"{count_word(total - other)} of the new values, and another "
                f"value for the other {count_word(other)}"
            )
        parts.append(f"policyengine-us {engine} gives {given}.")
    if kept:
        one = len(kept) == 1
        parts.append(
            f"The release {'also ' if moved else ''}keeps {count_word(len(kept))} "
            f"published {'reference' if one else 'references'} that policyengine-us "
            f"{engine} doesn't give, {_stated_causes(kept)}."
        )
    if whole:
        one, count = len(whole) == 1, count_word(len(whole))
        where = "question shows" if one else "questions show"
        shown = f"the whole dollars that the {where}"
        if engines:
            lead = "The release" if moved else f"{of_all}references. It"
            parts.append(f"{lead} works out {count} of them from {shown}.")
        elif moved:
            rest = "one" if one else f"{count} of the {count_word(changed)}"
            parts.append(f"The release works out the other {rest} from {shown}.")
        else:
            which = {1: "it", 2: "both"}.get(len(whole), f"all {count}")
            verb = "works it out" if one else f"works out {which}"
            parts.append(f"{of_all}references, and {verb} from {shown}.")
        parts.append(
            f"policyengine-us {engine} gives the same "
            f"{'amount' if one else 'amounts'}, to within half a cent, when it gets "
            "the same whole dollars. Its own run uses the household data with its "
            f"cents, which no model saw, and gives {'another' if one else 'others'}."
        )
        # The engine's own run left the published amount too, so the cents aren't the
        # whole story of the move.
        twice = sum(
            not same_to_the_cent(c["variable"], c["previous"], c["engine_value"])
            and abs(c["previous"] - c["engine_value"]) > 0.01
            for c in whole
        )
        if twice:
            which = "It" if one else f"{_sentence_count(twice)} of them"
            parts.append(
                f"{which} also {'moves' if twice == 1 else 'move'} for another reason, "
                "which the reference sidecar gives."
            )
    if engines:
        one = len(engines) == 1
        why = (
            f"because policyengine-us {engine} gives "
            f"{'another value' if one else 'other values'}"
        )
        if moved or whole:
            rest = f"{count_word(len(engines))} of the {count_word(changed)}"
            parts.append(f"The other {rest} {'changes' if one else 'change'} {why}.")
        else:
            parts.insert(0, f"{of_all}references, {why}.")
    return " ".join(parts)


# How a sidecar's reason starts for an excluded output whose engine value a move
# left where it was, so nobody looked at it again.
RECOMPUTED_ONLY = "Recomputed on "

# Why an excluded output is excluded: for one output, and for several.
EXCLUDED_BECAUSE = {
    UNLISTED_INPUT: (
        "depends on an input the prompt does not state",
        "depend on an input the prompt does not state",
    ),
    ENGINE_DEFECT: (
        "rests on an engine defect",
        "rest on an engine defect",
    ),
    LATER_LAW: (
        "rests on law or an official amount published after the reference freeze",
        "rest on law or an official amount published after the reference freeze",
    ),
}


def still_excluded_sentence(by_reason: dict[str, int]) -> str:
    """How many outputs that earlier releases excluded stay excluded, and why."""
    counts = {reason: count for reason, count in by_reason.items() if count}
    total = sum(counts.values())
    if not total:
        return "No output that an earlier release excluded stays excluded."
    if total == 1:
        ((reason, _),) = counts.items()
        return (
            "One output that an earlier release excluded stays excluded, because its "
            f"reference {EXCLUDED_BECAUSE[reason][0]}."
        )
    lead = (
        f"{_sentence_count(total)} outputs that earlier releases excluded stay excluded"
    )
    if len(counts) == 1:
        ((reason, _),) = counts.items()
        return f"{lead}, because their references {EXCLUDED_BECAUSE[reason][1]}."
    parts = [
        f"{count_word(count)} {EXCLUDED_BECAUSE[reason][count != 1]}"
        for reason, count in counts.items()
    ]
    return f"{lead}: {_series(parts)}."


def _key(entry: dict) -> tuple[str, str]:
    return entry["scenario_id"], entry.get("variable", "snap")


def otherwise_set_references(
    revisions: list[dict], excluded: Collection[tuple[str, str]] = ()
) -> dict[tuple[str, str], dict]:
    """The scored references that a ruling set to another value than the engine's for
    another reason than the question's whole dollars, each with the change that did.
    The value can be the one already published. ``standing_corrections`` says which
    still hold."""
    return references_by_source(revisions, excluded)[ANOTHER_REASON]


def whole_dollar_references(
    revisions: list[dict], excluded: Collection[tuple[str, str]] = ()
) -> dict[tuple[str, str], dict]:
    """The scored references worked out from the whole dollars that the question shows,
    each with the change that set it. The engine gives the same amount from the same
    whole dollars, and another one from the household data with its cents."""
    return references_by_source(revisions, excluded)[FROM_WHOLE_DOLLARS]


def reference_source_phrase(other: int, engine: str, whole_dollars: int = 0) -> str:
    """What PolicyBench does to get its scored references, ``whole_dollars`` of them
    from the whole dollars that the question shows and ``other`` of them at another
    value than the engine's for other reasons, up to the name of the engine call that
    computes the rest."""
    if not (other or whole_dollars):
        return "computes each scored reference with"
    parts = []
    if whole_dollars:
        references = "reference" if whole_dollars == 1 else "references"
        shown = "question shows" if whole_dollars == 1 else "questions show"
        parts.append(
            f"works out {count_word(whole_dollars)} scored {references} from the whole "
            f"dollars that the {shown}"
        )
    if other:
        what = "" if whole_dollars else f" scored reference{'' if other == 1 else 's'}"
        each = "for a reason" if other == 1 else "each for a reason"
        parts.append(
            f"sets {count_word(other)}{what} to another value than policyengine-us "
            f"{engine}'s, {each} that the reference sidecar gives"
        )
    return f"{', '.join(parts)}, and computes each of the others with"


def payload_readings(
    payload: dict, run_dir: Path, sidecar: dict | None = None
) -> list[dict]:
    """``run_readings``, refused where the payload was scored with another record."""
    entries = run_readings(run_dir, sidecar)
    if entries:
        verify_payload_readings(payload, run_dir)
    elif payload.get("referenceReadings") or payload.get("readingPicks"):
        raise ReferenceReadingError(
            f"{run_dir}: the payload shows several accepted answers, and the run's "
            "record has none"
        )
    return entries


def exclusions_in_place(
    exclusions: list[dict], revisions: list[dict], date: str, *, include_day: bool
) -> list[dict]:
    """The exclusion records in place just before ``date`` (UTC day) or, with
    ``include_day``, at its end: records decided by then and not yet removed.

    ``exclusions`` is the current record. A revision that takes outputs off it
    lists each with the record it removes (``record``): in
    ``regenerated_exclusions`` where the engine fixes the defect, in
    ``returned_exclusions`` where a ruling scores the output again. So the
    record as it stood at any earlier date can be rebuilt: a record a later
    revision removed was still in place.
    """

    def by_then(day: str) -> bool:
        return day <= date if include_day else day < date

    history = [(record, None) for record in exclusions] + [
        (entry["record"], revision["date"])
        for revision in revisions
        for name in ("regenerated_exclusions", "returned_exclusions")
        for entry in revision.get(name, [])
    ]
    return [
        record
        for record, removed_on in history
        if by_then(record["decided_on"])
        and (removed_on is None or not by_then(removed_on))
    ]


class EngineUpgrade:
    """One ``engine_upgrade`` revision of the reference sidecar, with the
    exclusion record as it stood around it.

    ``excluded_before`` holds the outputs excluded when the upgrade began:
    records decided before its date and not removed before it. ``excluded``
    holds those excluded once it was decided: records decided by the end of
    its date and not removed by then. A record decided after the upgrade never
    counts here, and a record a later revision removed still does.
    ``restored`` holds the outputs whose engine defects the upgrade fixes (its
    ``regenerated_exclusions``): those a published board excluded return to
    scoring, and any a ruling decided while still scored stay scored.
    ``returned`` holds the outputs a ruling scores again with the upgrade (its
    ``returned_exclusions``): no engine fix is behind them. ``corrections`` are
    the references a ruling corrected with it (``is_correction``).
    """

    def __init__(
        self,
        revision: dict,
        excluded_before: frozenset[tuple[str, str]],
        excluded: frozenset[tuple[str, str]],
    ):
        self.revision = outputs_once(revision)
        self.excluded_before = excluded_before
        self.excluded = excluded
        self.restored = frozenset(
            _key(entry) for entry in revision.get("regenerated_exclusions", [])
        )
        self.returned = frozenset(
            _key(entry) for entry in revision.get("returned_exclusions", [])
        )
        if self.restored & self.returned:
            raise ValueError(
                f"the {self.date} upgrade lists outputs both as an engine fix and as "
                f"a return: {sorted(self.restored & self.returned)}"
            )

    def __repr__(self) -> str:
        return (
            f"EngineUpgrade({self.date}: {self.previous_engine_version} -> "
            f"{self.engine_version})"
        )

    @property
    def date(self) -> str:
        return self.revision["date"]

    @property
    def engine_version(self) -> str:
        return engine_version_number(self.revision["engine_version"])

    @property
    def previous_engine_version(self) -> str:
        return engine_version_number(self.revision["previous_engine_version"])

    @property
    def changes(self) -> list[dict]:
        return self.revision["changed"]

    @property
    def corrections(self) -> list[dict]:
        """The references a ruling corrected. Each is scored, whether or not it
        was before the upgrade."""
        return [change for change in self.changes if is_correction(change)]

    @cached_property
    def partition(self) -> dict[str, list[dict]]:
        """The changes that no ruling made, split into scored changes beyond the
        exact-match tolerance, scored changes within it, new exclusions and
        restorations. Refuses a change to an output excluded both before and
        after the upgrade: an excluded output keeps the value it was decided
        on (rule 5)."""
        kept = (self.excluded_before & self.excluded) - self.restored
        touched = sorted(kept & {_key(change) for change in self.changes})
        if touched:
            raise ValueError(
                f"the {self.date} upgrade changes outputs it kept excluded: {touched}"
            )
        return partition_engine_upgrade_changes(
            [change for change in self.changes if not is_correction(change)],
            self.excluded - self.excluded_before,
            self.restored,
        )

    @property
    def scored_change_count(self) -> int:
        return len(self.partition["scored_changes"])

    @property
    def within_tolerance_count(self) -> int:
        return len(self.partition["within_tolerance"])

    @property
    def new_exclusion_count(self) -> int:
        # The changed partition counts only exclusions whose values moved.
        # A ruled reading can also remove a completely unchanged reference.
        if "decisions_sha256" in self.revision.get("provenance", {}):
            return len(self.revision["new_exclusions"])
        return len(self.partition["new_exclusions"])

    @property
    def restored_count(self) -> int:
        return len(self.restored)

    @property
    def rechecked(self) -> list[dict]:
        """Excluded outputs whose value moves on the new engine; each stays
        excluded with the value it was decided on."""
        return self.revision.get("excluded_outputs_rechecked", [])

    @property
    def rechecked_count(self) -> int:
        return len(self.rechecked)

    def rechecked_value(self, record: dict) -> float:
        """A rechecked output's value on the new engine (``value_on_<ver>``)."""
        return record["value_on_" + self.engine_version.replace(".", "_")]


def engine_upgrades_from(
    revisions: list[dict], exclusions: list[dict]
) -> list[EngineUpgrade]:
    """The sidecar's engine upgrades, oldest first, each with the exclusion
    record as it stood around it (``exclusions_in_place``). Refuses a chain
    in which an upgrade does not start from the engine the one before it
    moved to."""

    def in_place(date: str, include_day: bool) -> frozenset[tuple[str, str]]:
        return frozenset(
            _key(record)
            for record in exclusions_in_place(
                exclusions, revisions, date, include_day=include_day
            )
        )

    upgrades = []
    for revision in revisions:
        if revision.get("kind") != "engine_upgrade":
            continue
        before = in_place(revision["date"], False)
        after = in_place(revision["date"], True)
        if "decisions_sha256" in revision.get("provenance", {}):
            # A ruling may predate the final sweep. Its release boundary is
            # the revision that first applies it, even on a later UTC day.
            records = revision["new_exclusions"]
            added = {_key(item) for item in records}
            if len(added) != len(records) or not added <= after:
                raise ValueError("invalid ruled exclusion inventory")
            before = before - added
        upgrades.append(EngineUpgrade(revision, before, after))
    for before, after in zip(upgrades, upgrades[1:]):
        if after.previous_engine_version != before.engine_version:
            raise ValueError(
                f"the {after.date} upgrade does not start from "
                f"{before.engine_version}, the engine the {before.date} upgrade "
                f"moved to: {after.previous_engine_version}"
            )
    return upgrades


def references_as_of(
    references: dict[tuple[str, str], float], revisions: list[dict], date: str
) -> dict[tuple[str, str], float]:
    """The references as they stood at the end of ``date``: ``references``
    with every later revision's changes undone, newest first. Refuses a change
    whose regenerated value is not where the later references stand."""
    values = dict(references)
    for revision in reversed(revisions):
        if revision["date"] <= date:
            continue
        for change in reversed(revision.get("changed", [])):
            key = _key(change)
            if abs(values[key] - change["regenerated"]) > 1e-6:
                raise ValueError(
                    f"{key}: the {revision['date']} revision does not end at "
                    f"the later reference ({change['regenerated']} != {values[key]})"
                )
            values[key] = change["previous"]
    return values


# Human-readable model names for the frozen roster, following each model's
# current official provider display name (retired models keep their last
# official provider display name; immutable artifact keys never change).
# Mirrors app/src/modelMeta.ts MODEL_LABELS; update both together. Aliases
# that do not appear here fall back to a humanized form of the PolicyBench id.
MODEL_DISPLAY_NAMES = {
    "gpt-6-astra": "GPT-6 Astra",
    "gpt-6-sol": "GPT-6 Sol",
    "gpt-6.1-sol": "GPT-6.1 Sol",
    "gpt-6.1-terra": "GPT-6.1 Terra",
    "gpt-6-luna": "GPT-6 Luna",
    "gpt-5.6-sol": "GPT-5.6 Sol",
    "gpt-5.6-terra": "GPT-5.6 Terra",
    "gpt-5.6-luna": "GPT-5.6 Luna",
    "claude-fable-5.2": "Claude Fable 5.2",
    "claude-fable-5.1": "Claude Fable 5.1",
    "claude-opus-5.6": "Claude Opus 5.6",
    "claude-sonnet-5.6": "Claude Sonnet 5.6",
    "claude-opus-5.5": "Claude Opus 5.5",
    "claude-sonnet-5.5": "Claude Sonnet 5.5",
    "claude-fable-5": "Claude Fable 5",
    "claude-sonnet-5": "Claude Sonnet 5",
    "ox-alpha": "GLM-5.3-Flash (preview)",
    "grok-4.5": "Grok 4.5",
    "grok-4.6": "Grok 4.6",
    "grok-4.7": "Grok 4.7",
    "deepseek-v4-pro": "DeepSeek V4 Pro",
    "deepseek-v4-pro-0813": "DeepSeek V4 Pro 0813",
    "deepseek-v4-flash-0731": "DeepSeek V4 Flash 0731",
    "deepseek-v4.1-flash": "DeepSeek V4.1 Flash",
    "claude-opus-5": "Claude Opus 5",
    "gemini-3.8-flash": "Gemini 3.8 Flash",
    "gemini-3.7-flash": "Gemini 3.7 Flash",
    "gemini-3.5-flash-lite": "Gemini 3.5 Flash-Lite",
    "gemini-3.6-flash": "Gemini 3.6 Flash",
    "kimi-k3": "Kimi K3",
    "kimi-k2.6": "Kimi K2.6",
    "glm-5.3": "GLM-5.3",
    "glm-5.2": "GLM-5.2",
    "minimax-m3": "MiniMax M3",
    "qwen-3.7-max": "Qwen3.7-Max",
    "qwen3.8-max": "Qwen3.8-Max",
    "inkling": "Inkling",
    "muse-wonder": "Muse Wonder",
    "muse-spark-1.3": "Muse Spark 1.3",
    "ergo-1.0": "Ergo 1.0",
    "gemini-4-argon": "Gemini 4 Argon",
    "gemini-4-carbon": "Gemini Carbon",
    "gemini-4-hydrogen": "Gemini Hydrogen",
    "gemini-4-neon": "Gemini Neon",
    "gemini-helium": "Gemini Helium",
    "gpt-6.2-astra": "GPT-6.2 Astra",
    "gpt-6.3-astra": "GPT-6.3 Astra",
    "gpt-6.2-sol": "GPT-6.2 Sol",
    "grok-build-0.1": "Grok Build 0.1",
    "claude-opus-4.8": "Claude Opus 4.8",
    "claude-opus-4.7": "Claude Opus 4.7",
    "claude-sonnet-4.6": "Claude Sonnet 4.6",
    "claude-haiku-5.5": "Claude Haiku 5.5",
    "claude-haiku-4.5": "Claude Haiku 4.5",
    "grok-4.3": "Grok 4.3",
    "gpt-5.5": "GPT-5.5",
    "gpt-5.4-mini": "GPT-5.4 mini",
    "gpt-5.4-nano": "GPT-5.4 nano",
    "gemini-3.1-pro-preview": "Gemini 3.1 Pro Preview",
    "gemini-3.5-flash": "Gemini 3.5 Flash",
    "gemini-3-flash-preview": "Gemini 3 Flash Preview",
    "gemini-3.1-flash-lite-preview": "Gemini 3.1 Flash-Lite Preview",
}

_PENDING_MODEL_NAMES: dict[str, str] = {}

# Human-readable labels for the amount outputs the prose names by hand. Person
# eligibility flags and the remaining amount outputs fall back to a humanized
# form of the variable id (see ``_humanize_variable``).
OUTPUT_DISPLAY_NAMES = {
    "federal_income_tax_before_refundable_credits": (
        "federal income tax before refundable credits"
    ),
    "state_income_tax_before_refundable_credits": (
        "state income tax before refundable credits"
    ),
    "state_refundable_credits": "state refundable credits",
    "federal_refundable_credits": "federal refundable credits",
    "local_income_tax": "local income tax",
    "payroll_tax": "payroll tax",
    "self_employment_tax": "self-employment tax",
    "snap": "SNAP",
    "ssi": "SSI",
    "tanf": "TANF",
}

# Population-construction figures for the certified Microcosm build this run
# used (populace-us-2024-5da5a95-20260611, populace_us_2024). These describe
# the upstream dataset, not the 100-household snapshot, so they cannot be read
# from the frozen run payload. They are computed once from the dataset and are
# reproducible at build time via, from the repo root::
#
#     from policybench import scenarios
#     df, _, _ = scenarios.load_certified_us_person_frame()
#     df["is_adult"] = df["age"] >= 18
#     n_people, n_households = len(df), df["household_id"].nunique()
#     n_eligible = len(scenarios._eligible_households(df))
#
# Loading the dataset and building a full US Simulation is too heavy to run on
# every paper render, so the verified values are pinned here against the build
# id in the manifest. ``test`` is intentionally omitted -- this module stays
# importable without a test dependency, per the task spec.
MICROCOSM_PEOPLE = 160_858
MICROCOSM_HOUSEHOLDS = 75_112
MICROCOSM_ELIGIBLE_HOUSEHOLDS = 63_128
# compat: populace alias, remove after next release (the three lines below)
POPULACE_PEOPLE = MICROCOSM_PEOPLE
POPULACE_HOUSEHOLDS = MICROCOSM_HOUSEHOLDS
POPULACE_ELIGIBLE_HOUSEHOLDS = MICROCOSM_ELIGIBLE_HOUSEHOLDS


def _humanize_variable(variable: str) -> str:
    """Fallback readable label for an output id not in the curated map."""
    text = variable.replace("person_", "").replace("_eligible", " eligibility")
    return text.replace("_", " ")


def _ordinal_join(items: list[str]) -> str:
    """Join a list as 'a, b, and c' (Oxford comma)."""
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return f"{', '.join(items[:-1])}, and {items[-1]}"


# The annotation classes that describe an excluded output.
EXCLUDED_CLASSES = (
    "prompt_ambiguity",
    "reference_engine_defect",
    "reference_later_law",
)


def _sentence_count(value: int) -> str:
    """Format a small count as a word when it opens a sentence."""
    words = (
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
        "ten",
    )
    rendered = words[value] if 0 <= value < len(words) else f"{value:,}"
    return rendered.capitalize()


class PaperResults:
    """Lazy accessors over the frozen snapshot, manifest, and audit.

    Each underlying artifact is loaded once on first access via
    ``cached_property``. Accessors return formatted strings ready to drop into
    the manuscript prose.
    """

    def __init__(self, snapshot_dir: Path | None = None):
        """``snapshot_dir`` reads another tree's paper/snapshot/20260501 (a
        superseded release's snapshot from git, in the note tests); the
        annotations, audits and sensitivity summaries still come from this
        checkout."""
        self.snapshot_dir = SNAPSHOT_DIR if snapshot_dir is None else snapshot_dir

    # ----- raw artifact loaders ------------------------------------------
    @cached_property
    def manifest(self) -> dict:
        return json.loads((self.snapshot_dir / "manifest.json").read_text())

    @cached_property
    def us_run_label(self) -> str:
        return self.manifest["source_run_labels"]["us"]

    @cached_property
    def dashboard(self) -> dict:
        return read_run_payload(self.snapshot_dir / "runs" / self.us_run_label)

    @cached_property
    def serving_config(self) -> dict:
        return json.loads((self.snapshot_dir / "model_serving_config.json").read_text())

    @cached_property
    def reference_meta(self) -> dict:
        run_dir = self.snapshot_dir / "runs" / self.us_run_label
        meta = json.loads((run_dir / "reference_outputs.csv.meta.json").read_text())
        return meta["policyengine_bundles"]["us"]

    @cached_property
    def sample_bundle(self) -> dict:
        """Runtime metadata of the scenario draw: the certified dataset build
        the benchmark households were sampled from."""
        run_dir = self.snapshot_dir / "runs" / self.us_run_label
        meta = json.loads((run_dir / "scenarios.csv.meta.json").read_text())
        return meta["policyengine_bundles"]["us"]

    @cached_property
    def model_stats(self) -> list[dict]:
        """No-tools model rows, ranked by the exact-match headline metric.

        Exact match is the headline metric. Because the public
        leaderboard is household-impact-weighted, the weighting down-weights the
        zero-reference outputs a hedge-to-zero model gets for free, so the
        weighted exact rate is not compressed near the unweighted zero share and
        discriminates between models about as well as within-1%. The
        ``within1pct`` field remains on every row as the near-miss companion.
        """
        rows = [
            row
            for row in self.dashboard["modelStats"]
            if row.get("condition") == "no_tools"
        ]
        return sorted(rows, key=lambda row: row["exact"], reverse=True)

    @cached_property
    def program_stats(self) -> list[dict]:
        """Per-output rows, ranked easiest-to-hardest by exact match."""
        return sorted(
            self.dashboard["programStats"],
            key=lambda row: row["exact"],
            reverse=True,
        )

    @cached_property
    def _audit_rows(self) -> list[dict]:
        annotation_dir = ROOT / self.manifest["audit_annotation_artifacts"]["path"]
        path = annotation_dir / "us_audit_row_annotations.csv"
        with path.open(newline="") as handle:
            return list(csv.DictReader(handle))

    @cached_property
    def _scenario_prediction_rows(self) -> list[dict]:
        """Flatten the frozen dashboard's model-scenario-output rows."""
        rows = []
        for scenario_id, variable_map in self.dashboard["scenarioPredictions"].items():
            for variable, model_map in variable_map.items():
                for model, result in model_map.items():
                    rows.append(
                        {
                            "model": model,
                            "scenario_id": scenario_id,
                            "variable": variable,
                            **result,
                        }
                    )
        return rows

    @staticmethod
    def _prediction_row_key(row: dict) -> tuple[str, str, str]:
        return row["model"], row["scenario_id"], row["variable"]

    @cached_property
    def reference_exclusions(self) -> list[dict]:
        """Outputs removed from scoring for every model (frozen record)."""
        return load_reference_exclusions(
            self.snapshot_dir / "runs" / self.us_run_label / EXCLUSIONS_FILENAME
        )

    @cached_property
    def reference_readings(self) -> list[dict]:
        """Households with several accepted answers (frozen record; [] for none)."""
        return run_readings(self.snapshot_dir / "runs" / self.us_run_label)

    def accepted_answers(
        self, scored_reference: pd.DataFrame, predictions: pd.DataFrame
    ) -> AcceptedReadings | None:
        """The answers each model in ``predictions`` is scored on, picked as the
        board picks them, or None where every output has one. ``scored_reference``
        has the excluded outputs removed."""
        from policybench.analysis import accepted_readings_in_run

        if not self.reference_readings:
            return None
        return accepted_readings_in_run(
            self.snapshot_dir / "runs" / self.us_run_label,
            scored_reference,
            predictions,
        )

    @cached_property
    def several_answer_keys(self) -> frozenset[tuple[str, str]]:
        """Scored outputs that accept several answers."""
        keys = frozenset(
            (entry["scenario_id"], variable)
            for entry in self.reference_readings
            for variable in entry["outputs"]
        )
        if keys & self._excluded_output_keys:
            raise ValueError(
                "outputs both excluded and accepted with several answers: "
                f"{sorted(keys & self._excluded_output_keys)}"
            )
        return keys

    @property
    def several_answer_count(self) -> int:
        return len(self.several_answer_keys)

    @property
    def several_answer_household_count(self) -> int:
        return len({scenario_id for scenario_id, _ in self.several_answer_keys})

    @property
    def several_answers_sentence(self) -> str:
        """How many scored outputs accept several answers; never empty."""
        return several_answers_sentence(
            self.several_answer_count, self.several_answer_household_count
        )

    @cached_property
    def _excluded_output_keys(self) -> frozenset[tuple[str, str]]:
        return frozenset(exclusion_keys(self.reference_exclusions))

    def _is_excluded(self, row: dict) -> bool:
        return (row["scenario_id"], row["variable"]) in self._excluded_output_keys

    @cached_property
    def _scored_prediction_rows(self) -> list[dict]:
        """Frozen rows that carry a score (excluded outputs left out)."""
        return [
            row
            for row in self._scenario_prediction_rows
            if row.get("scored", True) and not self._is_excluded(row)
        ]

    @cached_property
    def _audit_row_keys(self) -> frozenset[tuple[str, str, str]]:
        """Annotated rows on scored outputs (the legacy-threshold audit universe)."""
        rows = [row for row in self._audit_rows if not self._is_excluded(row)]
        keys = frozenset(self._prediction_row_key(row) for row in rows)
        if len(keys) != len(rows):
            raise ValueError("Frozen audit annotations contain duplicate row keys")
        return keys

    @cached_property
    def _excluded_output_annotation_rows(self) -> list[dict]:
        """Annotated rows on excluded outputs, kept as description, not scored."""
        return [row for row in self._audit_rows if self._is_excluded(row)]

    @cached_property
    def _legacy_threshold_row_keys(self) -> frozenset[tuple[str, str, str]]:
        return frozenset(
            self._prediction_row_key(row)
            for row in self._scored_prediction_rows
            if row["thresholdScore"] < 100
        )

    @cached_property
    def _exact_match_miss_row_keys(self) -> frozenset[tuple[str, str, str]]:
        return frozenset(
            self._prediction_row_key(row)
            for row in self._scored_prediction_rows
            if row["exact"] < 100
        )

    @cached_property
    def _below_full_bounded_score_row_keys(
        self,
    ) -> frozenset[tuple[str, str, str]]:
        return frozenset(
            self._prediction_row_key(row)
            for row in self._scored_prediction_rows
            if row["boundedScore"] < 100
        )

    @cached_property
    def _stats_by_model(self) -> dict[str, dict]:
        return {row["model"]: row for row in self.model_stats}

    # ----- provenance / scope --------------------------------------------
    @property
    def snapshot_date(self) -> str:
        return self.manifest["snapshot_date"]

    @property
    def model_response_date(self) -> str:
        return self.manifest["model_response_date"]

    @property
    def policyengine_version(self) -> str:
        """policyengine.py version the reference sidecar records for provenance;
        the references themselves come from policyengine_us.Simulation."""
        return self.manifest["reference_output_refresh"]["policyengine_version"]

    @property
    def policyengine_us_version(self) -> str:
        return self.manifest["reference_output_refresh"]["policyengine_us_version"]

    @property
    def reference_rebuilt_date(self) -> str:
        """UTC date the frozen references were last regenerated."""
        refresh = self.manifest["reference_output_refresh"]
        return (refresh.get("regenerated_at_utc") or refresh["generated_at_utc"])[:10]

    # The dataset accessors describe the households' source: the certified
    # build the scenario draw sampled (and the population weights use). The
    # manifest's reference_output_refresh records the reference runtime's
    # default dataset instead, which computing a household's references never
    # reads and which can be a later build.
    @property
    def dataset_id(self) -> str:
        """Microcosm dataset name, e.g. ``populace_us_2024``."""
        return self.sample_bundle["default_dataset"]

    @property
    def dataset_build_id(self) -> str:
        """Certified Microcosm build id, e.g. ``populace-us-2024-5da5a95-20260611``."""
        return self.sample_bundle["certified_data_build_id"]

    @property
    def dataset_uri(self) -> str:
        return self.sample_bundle["default_dataset_uri"]

    @property
    def dataset_label(self) -> str:
        """Short human label for the data source used in prose ('Microcosm')."""
        return "Microcosm"

    @property
    def n_models(self) -> int:
        return len(self.model_stats)

    @property
    def n_models_fmt(self) -> str:
        return str(self.n_models)

    @property
    def serving_evidence_pinned_counts(self) -> dict[str, int]:
        """Count usable fingerprint evidence separately for each serving field."""
        fingerprint_keys = {
            "answer contract": "answer_contract",
            "request shape": "chunk_size",
            "tool choice": "tool_choice_mode",
            "completion ceiling": "completion_budget_ceiling",
        }
        counts = dict.fromkeys(
            self.serving_config["evidence_field_labels"]["run_state"], 0
        )
        for row in self.serving_config["models"].values():
            evidence = row["evidence"]
            if evidence["kind"] != "run_state":
                continue
            fingerprint = evidence["treatment_fingerprint"]
            for label in counts:
                key = fingerprint_keys[label]
                if key not in evidence["fields"] or key not in fingerprint:
                    continue
                if label == "tool choice" and "legacy_tool_choice_label" in evidence:
                    continue
                counts[label] += 1
        return counts

    @property
    def serving_evidence_caption(self) -> str:
        field_labels = self.serving_config["evidence_field_labels"]
        fields_by_count: dict[int, list[str]] = {}
        for label, count in self.serving_evidence_pinned_counts.items():
            fields_by_count.setdefault(count, []).append(label)
        fingerprint_counts = "; ".join(
            f"{_ordinal_join(labels)} for {_sentence_count(count).lower()} rows"
            for count, labels in fields_by_count.items()
        )
        registry_fields = _ordinal_join(field_labels["registry_for_run_state"])
        registry_count = sum(
            row["evidence"]["kind"] == "registry"
            for row in self.serving_config["models"].values()
        )
        # Newer fingerprints also pin the reasoning setup and timeout, so the
        # registry supplies them only for the rows whose fingerprint omits them.
        registry_keys = {
            "reasoning setup": "reasoning_setup",
            "timeouts": "request_timeout_seconds",
        }
        run_state_rows = [
            row
            for row in self.serving_config["models"].values()
            if row["evidence"]["kind"] == "run_state"
        ]
        fully_pinned = sum(
            all(
                registry_keys[label] not in row["registry_derived"]
                for label in field_labels["registry_for_run_state"]
            )
            for row in run_state_rows
        )
        if not fully_pinned:
            return (
                f"Supervised-run fingerprints pin {fingerprint_counts}. "
                f"{registry_fields.capitalize()} for every row, and all fields for "
                f"the other {registry_count} rows, are the harness registry as "
                "frozen in the snapshot's serving-configuration file."
            )
        other_fingerprinted = len(run_state_rows) - fully_pinned
        return (
            f"Supervised-run fingerprints pin {fingerprint_counts}; "
            f"{registry_fields} for {_sentence_count(fully_pinned).lower()} rows. "
            f"{registry_fields.capitalize()} for the other "
            f"{_sentence_count(other_fingerprinted).lower()} fingerprinted rows, "
            f"and all fields for the other {registry_count} rows, are the harness "
            "registry as frozen in the snapshot's serving-configuration file."
        )

    @cached_property
    def federal_state_joint_accuracy(self) -> pd.DataFrame:
        """Frozen federal/state credit marginals and their household-level joint."""

        def hit_within_10(truth: float, pred: float | None) -> bool:
            if pred is None or pd.isna(pred):
                return False
            if truth == 0:
                return abs(pred) <= 1.0
            return abs(pred - truth) / abs(truth) <= 0.10

        rows = []
        excluded = self._excluded_output_keys
        for scenario_id, variables in self.dashboard["scenarioPredictions"].items():
            # A household with either credit output excluded stays out, which
            # keeps the table on the scored universe.
            if (scenario_id, "federal_refundable_credits") in excluded or (
                scenario_id,
                "state_refundable_credits",
            ) in excluded:
                continue
            federal = variables.get("federal_refundable_credits", {})
            state = variables.get("state_refundable_credits", {})
            for model in federal:
                if model not in state:
                    continue
                # Against the amount the board scored the model under.
                fed_hit, state_hit = (
                    hit_within_10(
                        cell.get("acceptedValue", cell["groundTruth"]),
                        cell.get("prediction"),
                    )
                    for cell in (federal[model], state[model])
                )
                rows.append(
                    {
                        "model": model,
                        "fed_hit": fed_hit,
                        "state_hit": state_hit,
                        "both_hit": fed_hit and state_hit,
                    }
                )
        summary = (
            pd.DataFrame(rows)
            .groupby("model")[["fed_hit", "state_hit", "both_hit"]]
            .mean()
            .reset_index()
            # Ties on the joint rate are broken by model id so the table, the
            # exception list, and the prose order identically on every platform.
            .sort_values(
                ["both_hit", "model"], ascending=[False, True], kind="mergesort"
            )
        )
        for column in ("fed_hit", "state_hit", "both_hit"):
            summary[column] = (summary[column] * 100).round(1)
        summary["model"] = summary["model"].map(self.model_name)
        summary.columns = [
            "Model",
            "Federal within 10%",
            "State within 10%",
            "Joint within 10%",
        ]
        return summary

    @property
    def joint_credit_accuracy_exceptions(self) -> list[str]:
        """Models whose joint credit hit rate equals at least one marginal."""
        table = self.federal_state_joint_accuracy
        exceptions = (table["Joint within 10%"] == table["Federal within 10%"]) | (
            table["Joint within 10%"] == table["State within 10%"]
        )
        return table.loc[exceptions, "Model"].tolist()

    @property
    def joint_credit_accuracy_note(self) -> str:
        note = (
            "The joint hit rate can be no higher than either marginal and is "
            "strictly lower than both for every model"
        )
        if self.joint_credit_accuracy_exceptions:
            note += " except " + _ordinal_join(self.joint_credit_accuracy_exceptions)
        return note + "."

    @property
    def n_households(self) -> int:
        return self.manifest["scope"]["households"]["us"]

    @property
    def n_households_fmt(self) -> str:
        return f"{self.n_households:,}"

    def _benchmark_people(self) -> list[dict]:
        """Every person in the frozen US scenarios, with their prompt inputs."""
        run_dir = self.snapshot_dir / "runs" / self.us_run_label
        scenarios = read_csv(run_dir / "scenarios.csv")
        people = []
        for text in scenarios["scenario_json"]:
            scenario = json.loads(text)
            people += scenario.get("adults", []) + scenario.get("children", [])
        return people

    @property
    def benchmark_person_count(self) -> int:
        return len(self._benchmark_people())

    @property
    def disabled_person_count(self) -> int:
        """People the prompt lists with the general ``is disabled`` fact."""
        return sum(
            bool(person.get("inputs", {}).get("is_disabled"))
            for person in self._benchmark_people()
        )

    @property
    def program_disability_input_count(self) -> int:
        """People carrying any program-specific disability input (the paper
        says none do)."""
        inputs = (
            "meets_ssi_disability_criteria",
            "months_receiving_social_security_disability",
            "is_permanently_and_totally_disabled",
            "retired_on_total_disability",
            "is_incapable_of_self_care",
            "is_permanently_disabled_veteran",
            "is_surviving_spouse_of_disabled_veteran",
            "is_surviving_child_of_disabled_veteran",
        )
        return sum(
            any(person.get("inputs", {}).get(name) for name in inputs)
            for person in self._benchmark_people()
        )

    @property
    def n_output_groups(self) -> int:
        return self.manifest["scope"]["output_groups"]["us"]

    @property
    def n_output_groups_fmt(self) -> str:
        return str(self.n_output_groups)

    @property
    def n_scored_outputs(self) -> int:
        """Scored output rows per model in the frozen snapshot (e.g. 1,984).

        Person-level eligibility outputs expand per person, so this exceeds
        ``n_households * n_output_groups``.
        """
        return int(self.model_stats[0]["n"])

    @property
    def n_scored_outputs_fmt(self) -> str:
        return f"{self.n_scored_outputs:,}"

    @property
    def n_canonical_rows(self) -> int:
        """Total scored model-output rows across every model (n x models)."""
        return sum(int(row["n"]) for row in self.model_stats)

    @property
    def n_canonical_rows_fmt(self) -> str:
        return f"{self.n_canonical_rows:,}"

    @cached_property
    def parse_contract_failure_counts(self) -> Counter:
        """Missing or unparseable frozen dashboard rows, counted by model."""
        counts: Counter = Counter()
        for row in self._scored_prediction_rows:
            if row.get("failureSource") == "parse_contract_failure":
                counts[row["model"]] += 1
        return counts

    @property
    def parse_contract_failure_count(self) -> int:
        return sum(self.parse_contract_failure_counts.values())

    @property
    def parse_contract_failure_count_fmt(self) -> str:
        return f"{self.parse_contract_failure_count:,}"

    @property
    def parse_contract_failure_pct_fmt(self) -> str:
        pct = 100 * self.parse_contract_failure_count / self.n_canonical_rows
        return f"{pct:.1f}"

    @property
    def parse_contract_failure_breakdown_fmt(self) -> str:
        """Model-level parse failures, descending, with readable names."""
        items = [
            f"{self.model_name(model)} ({count:,})"
            for model, count in self.parse_contract_failure_counts.most_common()
        ]
        return _ordinal_join(items)

    @cached_property
    def token_ceiling_blank_counts(self) -> Counter:
        """Frozen rows left blank at the output-token ceiling, counted by model."""
        counts: Counter = Counter()
        for row in self._scored_prediction_rows:
            if row.get("failureSource") == "budget_exhausted_at_ceiling":
                counts[row["model"]] += 1
        return counts

    @property
    def token_ceiling_blank_count_fmt(self) -> str:
        return f"{self.token_ceiling_blank_counts.total():,}"

    @cached_property
    def no_parsable_answer_counts(self) -> Counter:
        """Frozen rows with no parsable value, whichever class they have, by model.

        Refuses a class for blank answers that the paper doesn't name.
        """
        counts: Counter = Counter()
        for row in self._scored_prediction_rows:
            if row.get("prediction") is None:
                counts[row["model"]] += 1
        named = self.parse_contract_failure_counts + self.token_ceiling_blank_counts
        if counts != named:
            raise ValueError(f"blank answers {counts} aren't the two classes {named}")
        return counts

    @property
    def no_parsable_answer_count(self) -> int:
        return self.no_parsable_answer_counts.total()

    @property
    def no_parsable_answer_count_fmt(self) -> str:
        return f"{self.no_parsable_answer_count:,}"

    @property
    def no_parsable_answer_pct_fmt(self) -> str:
        return f"{100 * self.no_parsable_answer_count / self.n_canonical_rows:.1f}"

    @property
    def no_parsable_answer_breakdown_fmt(self) -> str:
        """Models with blank or unparsable answers, descending, with readable names."""
        items = [
            f"{self.model_name(model)} ({count:,})"
            for model, count in self.no_parsable_answer_counts.most_common()
        ]
        return _ordinal_join(items)

    @cached_property
    def explanation_missing_counts(self) -> Counter:
        """Frozen rows with a parsed numeric value but no explanation, by model."""
        counts: Counter = Counter()
        for row in self._scored_prediction_rows:
            if row.get("prediction") is None:
                continue
            if not str(row.get("explanation") or "").strip():
                counts[row["model"]] += 1
        return counts

    @property
    def explanation_missing_count(self) -> int:
        return sum(self.explanation_missing_counts.values())

    @property
    def explanation_missing_count_fmt(self) -> str:
        return f"{self.explanation_missing_count:,}"

    @property
    def explanation_missing_breakdown_fmt(self) -> str:
        items = [
            f"{self.model_name(model)} ({count:,})"
            for model, count in self.explanation_missing_counts.most_common()
        ]
        return _ordinal_join(items)

    @property
    def contract_violation_count_fmt(self) -> str:
        """Rows short of the numeric-plus-explanation contract, either way."""
        return f"{self.no_parsable_answer_count + self.explanation_missing_count:,}"

    @cached_property
    def blank_raw_response_counts(self) -> Counter:
        """Frozen prediction rows whose raw_response is empty, by model.

        Claude Fable 5's board rows were rebuilt from the 20260701 release
        without their raw payloads (that release's
        claude-fable-5-predictions.csv.gz asset keeps them), and some parse
        failures never captured one; the manuscript states the preservation
        rule with these exceptions rather than as absolute.
        """
        run_dir = self.snapshot_dir / "runs" / self.us_run_label
        frame = read_csv(
            run_dir / "predictions.csv.gz", usecols=["model", "raw_response"]
        )
        blank = frame["raw_response"].isna() | (
            frame["raw_response"].astype(str).str.strip() == ""
        )
        return Counter(frame.loc[blank, "model"].value_counts().to_dict())

    @property
    def blank_raw_response_note(self) -> str:
        """Prose clause naming the rows without a retained raw response."""
        items = [
            f"{self.model_name(model)} ({count:,} rows)"
            for model, count in self.blank_raw_response_counts.most_common()
        ]
        if not items:
            return "every row carries its raw provider response"
        return "no raw payload is retained for " + _ordinal_join(items)

    # ----- latency: untimed rows and cache replays -------------------------
    @cached_property
    def household_latencies(self) -> pd.Series:
        """Each frozen household's summed request time, by (model, scenario)."""
        from policybench.analysis import household_latency_seconds

        run_dir = self.snapshot_dir / "runs" / self.us_run_label
        frame = read_csv(
            run_dir / "predictions.csv.gz",
            usecols=["model", "scenario_id", "elapsed_seconds"],
        )
        return household_latency_seconds(frame)

    def _published_latency(self, model_id: str) -> float | None:
        value = self._stats_by_model.get(model_id, {}).get("latencySeconds")
        return None if value is None or pd.isna(value) else float(value)

    @cached_property
    def untimed_latency_models(self) -> list[str]:
        """Models none of whose frozen rows records a request time."""
        timed = self.household_latencies.groupby("model").count()
        return sorted(timed[timed == 0].index)

    @cached_property
    def replayed_latency_models(self) -> list[str]:
        """Models whose median household is a cache replay, not a call."""
        from policybench.analysis import REPLAYED_HOUSEHOLD_SECONDS

        median = self.household_latencies.groupby("model").median()
        return sorted(median[median < REPLAYED_HOUSEHOLD_SECONDS].index)

    @cached_property
    def latency_dash_models(self) -> list[str]:
        """Models the cost-and-latency table shows without a latency.

        A model is dashed when its frozen rows give no latency of a second or
        more and its published modelStats carries none either; Claude Fable
        5's rows are untimed but its published latency comes from its
        original run's per-call rows, so it is not dashed.
        """
        from policybench.analysis import REPLAYED_HOUSEHOLD_SECONDS

        dashed = []
        for model in sorted(
            set(self.untimed_latency_models) | set(self.replayed_latency_models)
        ):
            published = self._published_latency(model)
            if published is None or published < REPLAYED_HOUSEHOLD_SECONDS:
                dashed.append(model)
        return dashed

    @cached_property
    def subsecond_household_counts(self) -> Counter:
        """Households summing to under a second, by model."""
        from policybench.analysis import REPLAYED_HOUSEHOLD_SECONDS

        latency = self.household_latencies
        fast = latency[latency < REPLAYED_HOUSEHOLD_SECONDS]
        return Counter(fast.groupby("model").size().to_dict())

    @cached_property
    def zero_cost_models(self) -> list[str]:
        """Models every one of whose frozen rows records a charge of zero."""
        run_dir = self.snapshot_dir / "runs" / self.us_run_label
        frame = read_csv(
            run_dir / "predictions.csv.gz", usecols=["model", "total_cost_usd"]
        )
        cost = frame.groupby("model")["total_cost_usd"]
        recorded = cost.count() == cost.size()
        zero = cost.apply(lambda values: bool((values == 0).all()))
        return sorted(recorded[recorded & zero].index)

    @property
    def zero_cost_models_fmt(self) -> str:
        return _ordinal_join([self.model_name(m) for m in self.zero_cost_models])

    @property
    def batch_latency_models_fmt(self) -> str:
        """Dashed models whose rows carry no request time (the batch run)."""
        dashed = [
            m for m in self.latency_dash_models if m in self.untimed_latency_models
        ]
        return _ordinal_join([self.model_name(m) for m in dashed])

    @property
    def replayed_latency_models_fmt(self) -> str:
        dashed = [
            m for m in self.latency_dash_models if m in self.replayed_latency_models
        ]
        return _ordinal_join([self.model_name(m) for m in dashed])

    @property
    def replayed_latency_range_fmt(self) -> str:
        """Fewest to most replayed households among the dashed replay models."""
        counts = [
            self.subsecond_household_counts[m]
            for m in self.latency_dash_models
            if m in self.replayed_latency_models
        ]
        low, high = min(counts), max(counts)
        return f"{low}" if low == high else f"{low} to {high}"

    @cached_property
    def _other_subsecond_models(self) -> list[str]:
        """Shown models with some households under a second."""
        return sorted(
            m
            for m, n in self.subsecond_household_counts.items()
            if n and m not in self.latency_dash_models
        )

    @property
    def other_subsecond_household_count(self) -> int:
        return sum(
            self.subsecond_household_counts[m] for m in self._other_subsecond_models
        )

    @property
    def other_subsecond_model_count(self) -> int:
        return len(self._other_subsecond_models)

    @property
    def other_subsecond_model_count_fmt(self) -> str:
        return count_word(self.other_subsecond_model_count)

    @property
    def untraced_subsecond_count(self) -> int:
        return self.other_subsecond_household_count - self.traced_other_subsecond_count

    @property
    def untraced_subsecond_count_fmt(self) -> str:
        return count_word(self.untraced_subsecond_count)

    @cached_property
    def subsecond_median_shift_seconds(self) -> float:
        """Largest rise in a shown model's median when its sub-second
        households are dropped: how far the replays lower a published median."""
        from policybench.analysis import REPLAYED_HOUSEHOLD_SECONDS

        latency = self.household_latencies
        shifts = []
        for model in self._other_subsecond_models:
            households = latency.loc[model].dropna()
            kept = households[households >= REPLAYED_HOUSEHOLD_SECONDS]
            shifts.append(float(kept.median() - households.median()))
        return max(shifts) if shifts else 0.0

    @property
    def subsecond_median_shift_fmt(self) -> str:
        """The shift rounded up to a tenth, so the prose's "no more than"
        bound holds for the unrounded value."""
        import math

        return f"{math.ceil(self.subsecond_median_shift_seconds * 10) / 10:.1f}"

    @cached_property
    def latency_replay_audit(self) -> pd.DataFrame:
        """The audited replayed households (docs/latency_replay_audit)."""
        return read_csv(LATENCY_REPLAY_AUDIT)

    @property
    def traced_other_subsecond_count(self) -> int:
        """Of the shown models' sub-second households, those the audit traced
        to an earlier request on the same household."""
        audit = self.latency_replay_audit
        traced = audit[
            (audit["replay"] == "full")
            & audit["model"].isin(self._other_subsecond_models)
        ]
        return len(traced)

    @property
    def partial_replay_count(self) -> int:
        """Households whose first recorded call is a replay and whose later
        calls reached the provider."""
        return int((self.latency_replay_audit["replay"] == "partial").sum())

    # ----- Microcosm dataset construction ---------------------------------
    @property
    def microcosm_people_fmt(self) -> str:
        return f"{MICROCOSM_PEOPLE:,}"

    @property
    def microcosm_households_fmt(self) -> str:
        return f"{MICROCOSM_HOUSEHOLDS:,}"

    @property
    def microcosm_eligible_households_fmt(self) -> str:
        return f"{MICROCOSM_ELIGIBLE_HOUSEHOLDS:,}"

    @property
    def microcosm_eligible_pct_fmt(self) -> str:
        return f"{100 * MICROCOSM_ELIGIBLE_HOUSEHOLDS / MICROCOSM_HOUSEHOLDS:.1f}"

    @property
    def microcosm_excluded_pct_fmt(self) -> str:
        excluded = MICROCOSM_HOUSEHOLDS - MICROCOSM_ELIGIBLE_HOUSEHOLDS
        return f"{100 * excluded / MICROCOSM_HOUSEHOLDS:.1f}"

    # compat: populace alias, remove after next release (the five lines below)
    populace_people_fmt = microcosm_people_fmt
    populace_households_fmt = microcosm_households_fmt
    populace_eligible_households_fmt = microcosm_eligible_households_fmt
    populace_eligible_pct_fmt = microcosm_eligible_pct_fmt
    populace_excluded_pct_fmt = microcosm_excluded_pct_fmt

    # ----- zero inflation ------------------------------------------------
    @cached_property
    def _reference_values(self) -> list[float]:
        """Reference values of the scored outputs (excluded outputs left out,
        as they are from every published score)."""
        from policybench.reference_exclusions import scored_reference_for

        run_dir = self.snapshot_dir / "runs" / self.us_run_label
        scored, _ = scored_reference_for(run_dir / "reference_outputs.csv")
        return [float(value) for value in scored["value"]]

    @property
    def zero_share(self) -> float:
        values = self._reference_values
        return sum(1 for value in values if value == 0) / len(values)

    @property
    def zero_share_pct_fmt(self) -> str:
        return f"{100 * self.zero_share:.0f}"

    # ----- always-zero baseline (household-impact-weighted) --------------
    @cached_property
    def _always_zero_weighted_rates(self) -> dict[str, float]:
        """``always_zero_weighted_rates`` of the frozen snapshot."""
        from policybench.reference_exclusions import scored_reference_for

        run_dir = self.snapshot_dir / "runs" / self.us_run_label
        readings = payload_readings(self.dashboard, run_dir)
        # The scored reference: excluded outputs are out of the baseline as
        # they are out of every model's score.
        ids = {"scenario_id": str}
        scored, _ = scored_reference_for(run_dir / "reference_outputs.csv", dtype=ids)
        scenarios = read_csv(run_dir / "scenarios.csv", dtype=ids)
        return always_zero_weighted_rates(scored, scenarios, readings)

    @property
    def installed_readings_sha256(self) -> str:
        """The sha256 of the record of accepted answers that counts: the one the last
        revision to install a record names, whether or not it moved the engine."""
        named = [
            revision["accepted_readings"]["sha256"]
            for revision in self.reference_revisions
            if "accepted_readings" in revision
        ]
        return named[-1]

    @property
    def state_table_sentence(self) -> str:
        """What this release does where a state's tax table and its rates differ, by
        its own record of accepted answers and its ``STATE_TABLES``. Each output named
        there has to be one that the release before left out too."""
        from us import states

        if not self.several_answer_count:
            return state_table_sentence(0, accepted=False)
        named = approved_record(ROOT / self.engine_upgrade_audit_dir, STATE_TABLES)
        installed = self.installed_readings_sha256
        outputs = state_table_outputs(self.reference_readings, installed, named)
        unsettled = unsettled_state_tables(
            named,
            {_key(e) for e in self.reference_exclusions}
            & self.engine_upgrades[-2].excluded,
        )
        path = self.snapshot_dir / "runs" / self.us_run_label / "scenarios.csv"
        codes = read_csv(path).set_index("scenario_id")["state"]
        names = [getattr(states, codes[household]).name for household in unsettled]
        return state_table_sentence(len(outputs), names) if named["tax_methods"] else ""

    @property
    def guessing_controls_sentence(self) -> str:
        """What guessing earns, from the last upgrade's
        ``verification/guessing_controls.json``. Empty where no output accepts several
        answers. The record has to be about this release's accepted answers, and its
        always-zero score has to be the one the package gives."""
        if not self.several_answer_count:
            return ""
        path = ROOT / self.engine_upgrade_audit_dir / GUESSING_CONTROLS
        record = approved_record(
            ROOT / self.engine_upgrade_audit_dir, GUESSING_CONTROLS
        )
        installed = self.installed_readings_sha256
        if record["reference_readings_sha256"] != installed:
            raise ValueError(f"{path} is about other accepted answers")
        controls = check_guessing_record(record, self.several_answer_count)
        check_always_zero(controls, self._always_zero_weighted_rates["exact"], path)
        return guessing_controls_sentence(controls)

    @property
    def always_zero_exact_fmt(self) -> str:
        """Household-impact-weighted exact rate of the always-zero baseline."""
        return f"{self._always_zero_weighted_rates['exact']:.1f}"

    @property
    def always_zero_within1_fmt(self) -> str:
        """Household-impact-weighted within-1% rate of the always-zero baseline."""
        return f"{self._always_zero_weighted_rates['within1pct']:.1f}"

    @property
    def top_exact_margin_fmt(self) -> str:
        """Points by which the top model's exact rate beats always-zero."""
        margin = (
            self._stats_by_model[self.top_model_id]["exact"]
            - self._always_zero_weighted_rates["exact"]
        )
        return f"{margin:.1f}"

    # ----- model helpers -------------------------------------------------
    def model_name(self, model_id: str) -> str:
        return MODEL_DISPLAY_NAMES.get(
            model_id, _PENDING_MODEL_NAMES.get(model_id, model_id)
        )

    def _score_fmt(self, model_id: str) -> str:
        """Headline exact-match rate for a model, formatted to one decimal."""
        return f"{self._stats_by_model[model_id]['exact']:.1f}"

    def _within1_fmt(self, model_id: str) -> str:
        """Companion within-1% rate for a model, formatted to one decimal."""
        return f"{self._stats_by_model[model_id]['within1pct']:.1f}"

    @property
    def top_model_id(self) -> str:
        return self.model_stats[0]["model"]

    @property
    def top_model(self) -> str:
        return self.model_name(self.top_model_id)

    @property
    def top_score_fmt(self) -> str:
        return self._score_fmt(self.top_model_id)

    @property
    def bottom_model_id(self) -> str:
        return self.model_stats[-1]["model"]

    @property
    def bottom_model(self) -> str:
        return self.model_name(self.bottom_model_id)

    @property
    def bottom_score_fmt(self) -> str:
        return self._score_fmt(self.bottom_model_id)

    @property
    def opus48_score_fmt(self) -> str:
        return self._score_fmt("claude-opus-4.8")

    @property
    def opus47_score_fmt(self) -> str:
        return self._score_fmt("claude-opus-4.7")

    @property
    def opus_gap_fmt(self) -> str:
        """Exact-match points by which Opus 4.7 leads Opus 4.8 (headline)."""
        gap = (
            self._stats_by_model["claude-opus-4.7"]["exact"]
            - self._stats_by_model["claude-opus-4.8"]["exact"]
        )
        return f"{gap:.1f}"

    def model_score_fmt(self, model_id: str) -> str:
        """Headline exact-match rate for any roster model, one decimal."""
        return self._score_fmt(model_id)

    def model_within1_fmt(self, model_id: str) -> str:
        """Companion within-1% rate for any roster model, one decimal."""
        return self._within1_fmt(model_id)

    @property
    def top3_summary(self) -> str:
        """'Model A (x.x), Model B (y.y), and Model C (z.z)' on exact match."""
        parts = [
            f"{self.model_name(row['model'])} ({row['exact']:.1f}% exact; "
            f"{row['within1pct']:.1f}% within-1%)"
            for row in self.model_stats[:3]
        ]
        return _ordinal_join(parts)

    @cached_property
    def exact_leaderboard(self) -> list[tuple[int, str, str, str]]:
        """Ranked (rank, model name, exact %, within-1% %) tuples.

        Ordered by the headline exact-match rate, with the within-1% companion
        column preserved alongside.
        """
        rows = []
        for index, row in enumerate(self.model_stats, start=1):
            rows.append(
                (
                    index,
                    self.model_name(row["model"]),
                    f"{row['exact']:.1f}",
                    f"{row['within1pct']:.1f}",
                )
            )
        return rows

    # ----- hardest outputs -----------------------------------------------
    def _output_name(self, variable: str) -> str:
        return OUTPUT_DISPLAY_NAMES.get(variable, _humanize_variable(variable))

    @cached_property
    def hardest_programs_rows(self) -> list[dict]:
        """Output rows ranked hardest-first by within-1% hit rate."""
        return sorted(
            self.dashboard["programStats"],
            key=lambda row: row["within1pct"],
        )

    def hardest_programs(self, n: int = 5) -> str:
        """'a, b, c, d, and e' -- the n hardest outputs by within-1%."""
        names = [
            self._output_name(row["variable"]) for row in self.hardest_programs_rows[:n]
        ]
        return _ordinal_join(names)

    @cached_property
    def hardest_programs_by_score_rows(self) -> list[dict]:
        """Output rows ranked hardest-first by the bounded continuous score.

        This is the ordering shown in the ``us_hardest`` manuscript table, which
        sorts ``programStats`` by ``score``. The prose that describes the hardest
        outputs "by bounded score" must read from this ranking, not from the
        within-1% ranking in ``hardest_programs_rows``, because the two orderings
        differ (payroll tax, for instance, is bottom-three on within-1% but not
        on bounded score).
        """
        return sorted(self.dashboard["programStats"], key=lambda row: row["score"])

    def hardest_programs_by_score(self, n: int = 5) -> str:
        """'a, b, c, d, and e' -- the n hardest outputs by bounded score."""
        names = [
            self._output_name(row["variable"])
            for row in self.hardest_programs_by_score_rows[:n]
        ]
        return _ordinal_join(names)

    @property
    def hardest_program(self) -> str:
        return self._output_name(self.hardest_programs_rows[0]["variable"])

    @property
    def hardest_program_within1_fmt(self) -> str:
        return f"{self.hardest_programs_rows[0]['within1pct']:.1f}"

    @property
    def hardest_three_programs(self) -> str:
        return self.hardest_programs(3)

    @property
    def hardest_five_by_score(self) -> str:
        """The five hardest outputs by bounded score (matches ``us_hardest``)."""
        return self.hardest_programs_by_score(5)

    # ----- audit ---------------------------------------------------------
    @property
    def audit_annotated_row_count(self) -> int:
        return len(self._audit_row_keys)

    @property
    def audit_annotated_row_count_fmt(self) -> str:
        return f"{self.audit_annotated_row_count:,}"

    # ----- outputs excluded from scoring -----------------------------------
    @property
    def excluded_output_count(self) -> int:
        return len(self.reference_exclusions)

    @property
    def excluded_output_count_fmt(self) -> str:
        return f"{self.excluded_output_count:,}"

    @property
    def excluded_output_phrase(self) -> str:
        words = {
            0: "no",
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
        count = self.excluded_output_count
        return f"{words.get(count, str(count))} output{'s' if count != 1 else ''}"

    @property
    def excluded_outputs_by_input(self) -> dict[str, int]:
        """Unlisted-input exclusions, counted by the input they turn on."""
        counts: dict[str, int] = {}
        for entry in self.reference_exclusions:
            if entry["reason_code"] != UNLISTED_INPUT:
                continue
            counts[entry["unlisted_input"]] = counts.get(entry["unlisted_input"], 0) + 1
        return counts

    @property
    def excluded_outputs_by_root_cause(self) -> dict[str, int]:
        """Engine-defect exclusions, counted by root cause."""
        counts: dict[str, int] = {}
        for entry in self.reference_exclusions:
            if entry["reason_code"] != ENGINE_DEFECT:
                continue
            key = exclusion_basis(entry)
            counts[key] = counts.get(key, 0) + 1
        return counts

    @property
    def unlisted_input_exclusion_count(self) -> int:
        return sum(self.excluded_outputs_by_input.values())

    @property
    def engine_defect_exclusion_count(self) -> int:
        return sum(self.excluded_outputs_by_root_cause.values())

    @property
    def later_law_exclusion_count_word(self) -> str:
        return count_word(self.later_law_exclusion_count)

    @property
    def excluded_output_households_fmt(self) -> str:
        return f"{len({e['scenario_id'] for e in self.reference_exclusions}):,}"

    @property
    def excluded_output_households_phrase(self) -> str:
        words = {
            0: "no",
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
        count = len({e["scenario_id"] for e in self.reference_exclusions})
        return f"{words.get(count, str(count))} household{'s' if count != 1 else ''}"

    @property
    def scored_outputs_per_model(self) -> int:
        return len(self._reference_values)

    @property
    def scored_outputs_per_model_fmt(self) -> str:
        return f"{self.scored_outputs_per_model:,}"

    @property
    def total_outputs_per_model(self) -> int:
        """Every question a model is asked, scored or not. Each has a reference."""
        return len(self._reference_values) + self.excluded_output_count

    @property
    def total_outputs_per_model_fmt(self) -> str:
        return f"{self.total_outputs_per_model:,}"

    @property
    def excluded_output_annotation_row_count(self) -> int:
        return len(self._excluded_output_annotation_rows)

    @property
    def excluded_output_annotation_row_count_fmt(self) -> str:
        return f"{self.excluded_output_annotation_row_count:,}"

    @property
    def prompt_ambiguity_row_count(self) -> int:
        return sum(
            1
            for row in self._excluded_output_annotation_rows
            if row["failure_source"] == "prompt_ambiguity"
        )

    @property
    def prompt_ambiguity_row_count_fmt(self) -> str:
        return f"{self.prompt_ambiguity_row_count:,}"

    @cached_property
    def audit_judge_provenance(self) -> dict:
        """Manifest tally of which judge model produced each audit verdict."""
        return self.manifest["audit_annotation_artifacts"]["judge_provenance"]

    @property
    def audit_case_count_fmt(self) -> str:
        return f"{self.audit_judge_provenance['cases_judged']:,}"

    @property
    def audit_opus_judged_case_count_fmt(self) -> str:
        entry = self.audit_judge_provenance["by_judge"]["claude-opus-5"]
        return f"{entry['cases']:,}"

    @property
    def audit_opus55_judged_case_count_fmt(self) -> str:
        entry = self.audit_judge_provenance["by_judge"]["claude-opus-5-5"]
        return f"{entry['cases']:,}"

    @property
    def audit_sol_judged_case_count_fmt(self) -> str:
        entry = self.audit_judge_provenance["by_judge"]["gpt-5.6-sol"]
        return f"{entry['cases']:,}"

    @cached_property
    def audit_developer_adjudications(self) -> dict:
        """Manifest summary of recorded developer adjudications."""
        return self.manifest["audit_annotation_artifacts"]["developer_adjudications"]

    @property
    def audit_flagged_by_verdict(self) -> dict[str, int]:
        """Judge-flagged cases by the developer's reference verdict."""
        return self.audit_developer_adjudications.get(
            "judge_flagged_by_reference_verdict", {}
        )

    @property
    def audit_flagged_case_count(self) -> int:
        return sum(self.audit_flagged_by_verdict.values())

    def audit_flagged_count(self, verdict: str) -> int:
        return self.audit_flagged_by_verdict.get(verdict, 0)

    @property
    def engine_defect_unflagged_count(self) -> int:
        """Engine-defect exclusions no judge flagged: the fix sweeps found them.
        Refuses a manifest that counts more flagged ones than there are."""
        excluded = self.engine_defect_exclusion_count
        flagged = self.audit_flagged_count("engine_defect")
        if flagged > excluded:
            raise ValueError(
                f"the manifest counts {flagged} flagged engine defects, and the "
                f"exclusion record holds {excluded}"
            )
        return excluded - flagged

    @property
    def snap_engine_defect_exclusion_count(self) -> int:
        """SNAP outputs excluded for an engine defect (the SNAP rounding defects)."""
        return sum(
            1
            for e in self.reference_exclusions
            if e["reason_code"] == ENGINE_DEFECT and e["variable"] == "snap"
        )

    @cached_property
    def fable51_auto_uplift_fmt(self) -> str:
        """Claude Fable 5.1's tool_choice auto sensitivity minus its board row."""
        summary = json.loads(
            (
                ROOT / "sensitivity" / "data" / "claude-fable-5-1-thinking.json"
            ).read_text()
        )
        return f"{summary['delta_exact']:.1f}"

    @property
    def excluded_output_households_by_reason(self) -> dict[str, int]:
        """Households with an output each reason excludes, a reason with none
        included."""
        households: dict[str, set[str]] = {reason: set() for reason in REASONS}
        for entry in self.reference_exclusions:
            households[entry["reason_code"]].add(entry["scenario_id"])
        return {reason: len(ids) for reason, ids in households.items()}

    @cached_property
    def reference_revisions(self) -> list[dict]:
        """Revisions recorded in the frozen reference sidecar (oldest first), each
        with every output once in its lists."""
        run_dir = self.snapshot_dir / "runs" / self.us_run_label
        path = run_dir / "reference_outputs.csv.meta.json"
        meta = read_record(path.read_bytes(), path)
        return [outputs_once(revision) for revision in meta.get("revisions", [])]

    @property
    def regenerated_reference_keys(self) -> set[tuple[str, str]]:
        """Scored outputs a convention or an upstream fix regenerated.

        These are the September 22 regenerations, made on the engine version
        before the first upgrade; each engine upgrade's own changes are counted
        by ``engine_upgrades`` (the last one's by the ``engine_upgrade_*``
        properties).
        """
        return {
            (change["scenario_id"], change.get("variable", "snap"))
            for revision in self.reference_revisions
            if revision.get("kind", "convention") in {"convention", "upstream_fix"}
            for change in revision["changed"]
        }

    @cached_property
    def frozen_references(self) -> dict[tuple[str, str], float]:
        """The frozen reference for every output, scored or excluded."""
        run_dir = self.snapshot_dir / "runs" / self.us_run_label
        frozen = read_csv(run_dir / "reference_outputs.csv")
        return {
            (row.scenario_id, row.variable): float(row.value)
            for row in frozen.itertuples(index=False)
        }

    def references_as_of(self, date: str) -> dict[tuple[str, str], float]:
        """The references as they stood at the end of ``date`` (UTC day)."""
        return references_as_of(self.frozen_references, self.reference_revisions, date)

    def _exclusions_in_place(self, date: str, *, include_day: bool) -> list[dict]:
        """Exclusion records in place just before ``date`` or, with
        ``include_day``, at its end, whatever later releases added or removed."""
        return exclusions_in_place(
            self.reference_exclusions,
            self.reference_revisions,
            date,
            include_day=include_day,
        )

    @property
    def _exclusions_after_last_upgrade(self) -> list[dict]:
        """The exclusion record the last upgrade left: here, the current one."""
        return self.reference_exclusions

    @cached_property
    def engine_upgrades(self) -> list[EngineUpgrade]:
        """Every engine upgrade the sidecar records, oldest first."""
        return engine_upgrades_from(self.reference_revisions, self.reference_exclusions)

    @property
    def engine_upgrade_count(self) -> int:
        return len(self.engine_upgrades)

    @property
    def last_engine_upgrade(self) -> EngineUpgrade | None:
        """The upgrade behind the current references."""
        return self.engine_upgrades[-1] if self.engine_upgrades else None

    def engine_upgrade_on(self, date: str) -> EngineUpgrade:
        """The engine upgrade dated ``date`` (UTC day)."""
        matches = [u for u in self.engine_upgrades if u.date == date]
        if len(matches) != 1:
            raise ValueError(
                f"no engine_upgrade revision dated {date}, or more than one: "
                f"{[u.date for u in self.engine_upgrades]}"
            )
        return matches[0]

    def engine_upgrade_to(self, version: str) -> EngineUpgrade:
        """The engine upgrade that moved the references to ``version``."""
        version = engine_version_number(version)
        matches = [u for u in self.engine_upgrades if u.engine_version == version]
        if len(matches) != 1:
            raise ValueError(
                f"no engine_upgrade revision to {version}, or more than one: "
                f"{[u.engine_version for u in self.engine_upgrades]}"
            )
        return matches[0]

    @property
    def september_upgrade(self) -> EngineUpgrade:
        """The 2026-09-29 move from policyengine-us 1.755.4 to 2.15.17, which
        reference_audit/2026-09-28 records, however many upgrades follow."""
        return self.engine_upgrade_on(SEPTEMBER_UPGRADE_DATE)

    @property
    def engine_upgrade_revision(self) -> dict | None:
        """The sidecar revision that moved the references to the current
        engine: the last engine upgrade."""
        last = self.last_engine_upgrade
        return None if last is None else last.revision

    @property
    def previous_policyengine_us_version(self) -> str:
        """policyengine-us version behind the references before the last
        upgrade: that revision's own previous_engine_version."""
        last = self.last_engine_upgrade
        return (
            self.policyengine_us_version
            if last is None
            else (last.previous_engine_version)
        )

    @property
    def engine_upgrade_date(self) -> str:
        """UTC date PolicyBench rebuilt the references on the current engine:
        the sidecar's ``regenerated_at_utc`` day, which is also the last
        upgrade's own ``date`` (tests/test_paper_results.py checks they agree)."""
        if self.last_engine_upgrade is None:
            return ""
        return self.reference_rebuilt_date

    @property
    def engine_upgrade_partition(self) -> dict[str, list[dict]]:
        """The last upgrade's changed outputs, split into scored changes beyond
        the exact-match tolerance, scored changes within it, new exclusions and
        restorations."""
        last = self.last_engine_upgrade
        if last is None:
            return partition_engine_upgrade_changes([], frozenset())
        return last.partition

    @property
    def engine_upgrade_scored_change_count(self) -> int:
        """Scored references the last upgrade moved beyond the exact-match
        tolerance."""
        return len(self.engine_upgrade_partition["scored_changes"])

    @property
    def engine_upgrade_within_tolerance_count(self) -> int:
        """Scored references the last upgrade moved within the $1 tolerance."""
        return len(self.engine_upgrade_partition["within_tolerance"])

    @property
    def engine_upgrade_new_exclusion_count(self) -> int:
        """Outputs scored before the last upgrade that it removed from scoring."""
        last = self.last_engine_upgrade
        return 0 if last is None else last.new_exclusion_count

    @property
    def engine_upgrade_restored_count(self) -> int:
        """Outputs whose engine defects the last upgrade fixes (its
        ``regenerated_exclusions``): those a published board excluded return
        to scoring, and those the 2026-10-06 rulings decided while still
        scored (``engine_upgrade_restored_ruled_count``) stay scored."""
        last = self.last_engine_upgrade
        return 0 if last is None else last.restored_count

    @property
    def engine_upgrade_restored_count_word(self) -> str:
        return count_word(self.engine_upgrade_restored_count)

    @property
    def engine_upgrade_restored_ruled_count(self) -> int:
        """Fixed outputs the 2026-10-06 rulings had decided to exclude. No
        published board excluded them: they were still scored when the rulings
        came, so they stay scored rather than return to scoring."""
        last = self.last_engine_upgrade
        if last is None:
            return 0
        ruled = {_key(record) for record in self.ruled_records}
        return sum(
            _key(entry) in ruled for entry in last.revision["regenerated_exclusions"]
        )

    @property
    def engine_upgrade_restored_split_sentence(self) -> str:
        """The last upgrade's fixed outputs, split by whether a published board
        had excluded them (they return to scoring) or the 2026-10-06 rulings
        decided them while they were still scored (they stay scored)."""
        return restored_split_sentence(
            self.engine_upgrade_restored_count,
            self.engine_upgrade_restored_ruled_count,
            RULING_DATE,
        )

    @property
    def engine_upgrade_restored_split_clause(self) -> str:
        """The same split as a clause for the upgrades table, after "The move
        from policyengine-us X". Where the engine fixes none, and a ruling returns
        outputs to scoring, it claims only the first."""
        if (
            self.engine_upgrade_returned_count
            and not self.engine_upgrade_restored_count
        ):
            return "fixes no engine defect behind an excluded output"
        return restored_split_clause(
            self.engine_upgrade_restored_count,
            self.engine_upgrade_restored_ruled_count,
            RULING_DATE,
        )

    @cached_property
    def upgrade_audits(self) -> tuple[str, ...]:
        """The upgrade audits' folders, oldest first: the past releases', then each
        one the sidecar's engine upgrades name."""
        return upgrade_folders(self.reference_revisions, OCTOBER_UPGRADE_AUDITS)

    @cached_property
    def engine_upgrade_timing(self) -> dict | None:
        """The last upgrade's sweep timing record, when that upgrade is one
        of ``upgrade_audits``' builds and the record is written (None before)."""
        last = self.last_engine_upgrade
        if last is None:
            return None
        builder = str(last.revision.get("builder", ""))
        audit = builder.split(";")[0].strip().split("/scripts/")[0]
        if audit not in self.upgrade_audits:
            return None
        path = sweep_timing_path(audit)
        if not path.is_file():
            return None
        timing = json.loads(path.read_text())
        if timing["reference_sweep"]["engine"] != last.engine_version:
            raise ValueError(
                f"{path} times policyengine-us "
                f"{timing['reference_sweep']['engine']}, not {last.engine_version}"
            )
        return timing

    @property
    def engine_upgrade_timing_sentence(self) -> str:
        """When the last upgrade's sweep began and what the publication check
        found, from its timing record; empty until the record is written. The check
        sweeps the references alone, so where the upgrade's outputs accept other
        answers too, the sentence says which engine those were worked out with, and
        which one gave the same results."""
        timing = self.engine_upgrade_timing
        if timing is None:
            return ""
        engine = timing["reference_sweep"]["engine"]
        began = timing["reference_sweep"]["first_output_at_utc"][:10]
        uploaded = uploaded_phrase(
            timing["pypi"]["wheel_uploaded_at_utc"][engine], began
        )
        read_at = timing["pypi"]["read_at_utc"]
        check = timing.get("publication_check")
        if check is None or check["engine"] != timing["pypi"]["newest_at_read"]:
            raise ValueError(
                f"the timing record of the move to {engine} records no "
                "publication check"
            )
        audit = ROOT / self.engine_upgrade_audit_dir
        compared = checked_form(audit, check, engine)
        if compared:
            checked_table(ROOT, Path(self.engine_upgrade_audit_dir), check)
        when = f"PolicyBench checked PyPI on {read_at[:10]} at {read_at[11:16]} UTC"
        if not compared:
            checked = f"It was still the newest release when {when}."
        elif check["same"] == check["outputs"]:
            checked = (
                f"policyengine-us {check['engine']}, the newest release when {when}, "
                f"gives the same value as {engine} for all {check['outputs']:,} "
                "outputs under the same conventions and adapter."
            )
        else:
            moved = len(check["excluded_differ"])
            checked = (
                f"policyengine-us {check['engine']}, the newest release when {when}, "
                f"gives the same value as {engine} for all "
                f"{check['scored_outputs']:,} scored outputs under the same "
                f"conventions and adapter, and moves {count_word(moved)} of the "
                "excluded outputs, which keep the values they were decided on."
            )
        accepted = self.last_engine_upgrade.revision.get("accepted_readings")
        if accepted and compared:
            checked += (
                " The check does not recompute the other accepted answers, which were "
                f"{engines_said(accepted)}."
            )
        elif accepted and "run_again" in accepted:
            checked += f" The other accepted answers were {engines_said(accepted)}."
        return (
            f"policyengine-us {engine} was the newest release when PolicyBench began "
            f"sweeping the references on {began} ({uploaded}). {checked}"
        )

    @property
    def engine_upgrade_check_scope_sentence(self) -> str:
        """Why the publication check's scored count differs from this
        snapshot's, when engine_upgrade_timing_sentence states a count that
        does: the check scores the outputs its reference build scores, which
        include each output excluded since that
        build. Empty when the counts agree or the sentence states none."""
        if not self.engine_upgrade_timing_sentence:
            return ""
        timing = self.engine_upgrade_timing
        engine = timing["reference_sweep"]["engine"]
        check = timing["publication_check"]
        # The timing sentence states the scored count only in its last branch.
        if check["engine"] == engine or check["same"] == check["outputs"]:
            return ""
        counted = check["scored_outputs"]
        scored = self.scored_outputs_per_model
        if counted == scored:
            return ""
        build = checked_build(ROOT, Path(self.engine_upgrade_audit_dir), check)
        built = exclusion_keys(load_reference_exclusions(build / EXCLUSIONS_FILENAME))
        since = [
            e
            for e in self.reference_exclusions
            if (e["scenario_id"], e["variable"]) not in built
        ]
        if not built <= self._excluded_output_keys or counted != scored + len(since):
            raise ValueError(
                f"the publication check scores {counted:,} outputs, not this "
                f"snapshot's {scored:,} and the {len(since)} excluded since its "
                "build; state why before publishing"
            )
        days = _series(sorted({e["decided_on"] for e in since}))
        outputs = (
            "the output" if len(since) == 1 else f"the {count_word(len(since))} outputs"
        )
        return (
            f"The check counts as scored the {counted:,} outputs the {engine} "
            f"reference build scores: the {scored:,} this snapshot scores and "
            f"{outputs} excluded on {days}."
        )

    @property
    def engine_upgrade_publication_sentence(self) -> str:
        """The timing and publication-check scope sentences joined into one
        inline string, non-empty whenever a timing record exists (Quarto
        renders an empty inline expression as literal template source)."""
        return " ".join(
            part
            for part in (
                self.engine_upgrade_timing_sentence,
                self.engine_upgrade_check_scope_sentence,
            )
            if part
        )

    @property
    def engine_upgrade_restored_fixes(self) -> list[tuple[str, int, list[str]]]:
        """The defects the last upgrade fixes behind its fixed outputs (those
        that return to scoring and any still scored alike): each one's name,
        how many outputs it fixes and the upstream pull requests its
        regenerated_exclusions entries name (not the related ones), in the
        sidecar's order. A record with several root causes names
        each, and so does a fix-modules target whose modules correct a cause
        the record does not name (scenario_099's educator expense addback,
        policyengine-us#10052). Outputs whose causes are the same or one
        within the other, under the same pull requests, are one fix (the two
        Wisconsin outputs of #10026); other outputs with the same causes are
        one fix too, with the union of their pull requests. Outputs join
        transitively, so the groups do not depend on the sidecar's order."""
        return [
            (_series([ROOT_CAUSE_LABELS[c] for c in g["causes"]]), g["count"], g["prs"])
            for g in self.engine_upgrade_restored_fix_groups
        ]

    @property
    def engine_upgrade_restored_fix_groups(self) -> list[dict]:
        """engine_upgrade_restored_fixes before naming: each group's root
        causes and pull requests (first-seen order) and how many outputs."""
        last = self.last_engine_upgrade
        items: list[tuple[list[str], list[str]]] = []
        for entry in [] if last is None else last.revision["regenerated_exclusions"]:
            causes = entry["record"]["root_cause"].split("+")
            if entry["target"]["kind"] == "fix_modules":
                for module in entry["target"]["modules"]:
                    match = FIX_MODULE_STEM.match(module["module"])
                    stem = match.group("stem") if match else ""
                    named = stem in ROOT_CAUSE_LABELS or AUDIT_CAUSE.match(stem)
                    if named and stem not in causes:
                        causes.append(stem)
            unnamed = [c for c in causes if c not in ROOT_CAUSE_LABELS]
            if unnamed:
                raise ValueError(f"no paper name for the root causes {unnamed}")
            prs = UPSTREAM_PR.findall(entry["upstream"].split("; related")[0])
            if not prs:
                raise ValueError(f"{_key(entry)} names no upstream pull request")
            items.append((causes, prs))

        def joins(one: tuple[list[str], list[str]], other) -> bool:
            if one[0] == other[0]:
                return True
            nested = set(one[0]) <= set(other[0]) or set(other[0]) <= set(one[0])
            return set(one[1]) == set(other[1]) and nested

        # Join outputs transitively (union-find), so the groups do not depend
        # on the sidecar's order; each group then lists its causes and pull
        # requests in first-seen order.
        parent = list(range(len(items)))

        def root(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for i in range(len(items)):
            for j in range(i):
                if joins(items[i], items[j]):
                    parent[root(i)] = root(j)
        groups: list[dict] = []
        by_root: dict[int, dict] = {}
        for i, (causes, prs) in enumerate(items):
            group = by_root.get(root(i))
            if group is None:
                group = {"causes": [], "prs": [], "count": 0}
                by_root[root(i)] = group
                groups.append(group)
            group["causes"] += [c for c in causes if c not in group["causes"]]
            group["prs"] += [p for p in prs if p not in group["prs"]]
            group["count"] += 1
        return groups

    @property
    def engine_upgrade_restored_fix_phrase(self) -> str:
        """The fixes behind the fixed outputs as one series, each with the
        upstream pull requests it names and, past one, how many outputs."""
        parts = []
        for label, count, prs in self.engine_upgrade_restored_fixes:
            numbers = ", ".join(f"#{pr}" for pr in prs)
            outputs = "" if count == 1 else f"; {count_word(count)} outputs"
            parts.append(f"{label} (policyengine-us {numbers}{outputs})")
        return _series(parts)

    @property
    def engine_upgrade_restored_sentence(self) -> str:
        """One sentence naming the fixes behind all the outputs the last
        upgrade fixes. When the 2026-10-06 rulings decided some of them while
        still scored, those never left scoring, so the sentence calls them all
        "fixed"; when every one of them returns to scoring, "restored" holds
        and it says that."""
        phrase = self.engine_upgrade_restored_fix_phrase
        if not phrase:
            return ""
        kind = fixed_or_restored(self.engine_upgrade_restored_ruled_count)
        return f"The {kind} outputs take the upstream fixes for {phrase}."

    @property
    def engine_upgrade_audit_dir(self) -> str:
        """The audit folder whose builder made the last upgrade, as its
        sidecar revision names the builder (``<audit>/scripts/...``)."""
        last = self.last_engine_upgrade
        builder = "" if last is None else str(last.revision.get("builder", ""))
        head = builder.split(";")[0].strip()
        if "/scripts/" not in head:
            raise ValueError(f"the last upgrade's builder names no audit: {builder!r}")
        return head.split("/scripts/")[0]

    @property
    def engine_upgrade_change_summary_sentence(self) -> str:
        """What the last upgrade did to the scored references and to scoring:
        the scored references it moved beyond and within the dollar tolerance,
        and the outputs it removed from scoring. The references a ruling
        corrected have their own sentence, and this one sets them apart. One the
        ruling keeps at its published value didn't change, so it isn't among them."""
        beyond = self.engine_upgrade_scored_change_count
        within = self.engine_upgrade_within_tolerance_count
        removed = self.engine_upgrade_new_exclusion_count
        corrected = self.engine_upgrade_corrected_count
        whole = self.engine_upgrade_whole_dollar_count
        lead = "The move changes"
        apart = []
        if corrected:
            apart.append(
                "the reference that a ruling changes"
                if corrected == 1
                else "the references that rulings change"
            )
        if whole:
            those = "the one" if whole == 1 else "the ones"
            if not corrected:
                those = f"the reference{'' if whole == 1 else 's'}"
            apart.append(f"{those} worked out from the questions' whole dollars")
        if apart:
            lead = f"Apart from {' and '.join(apart)}, the move changes"
        if not (beyond or within or removed):
            return (
                f"{lead} no scored reference, by any amount, and removes "
                "no output from scoring."
            )
        references = "reference" if beyond == 1 else "references"
        # "no output", as the sentence above says it; counts as words.
        outputs = "output" if removed in (0, 1) else "outputs"
        within_words = count_word(within) if within else "none"
        return (
            f"{lead} {count_word(beyond)} scored {references} beyond the "
            f"dollar tolerance and {within_words} within it, and removes "
            f"{count_word(removed)} {outputs} from scoring."
        )

    @property
    def engine_upgrade_change_details(self) -> str:
        """The change summary with the sentences naming the returned outputs, the
        corrected and the changed references and the new exclusions, where there
        are any: one non-empty string, so the paper never renders an empty
        inline expression."""
        last = self.last_engine_upgrade
        parts = [
            self.engine_upgrade_returned_sentence if last and last.returned else "",
            self.engine_upgrade_corrected_sentence if last and last.corrections else "",
            self.engine_upgrade_change_summary_sentence,
            self.engine_upgrade_scored_change_sentence,
            self.engine_upgrade_new_exclusion_sentence,
        ]
        return " ".join(part for part in parts if part)

    @cached_property
    def engine_upgrade_returned_counts(self) -> dict[str, int]:
        """The excluded outputs the last upgrade's rulings score again: those
        that accept ``several`` answers, and those with one answer, which the
        rulings ``corrected``, ``kept`` as published against the engine's or worked
        out from the question's ``whole_dollars`` (there only with a count), or the
        prompt ``settled``. Refuses an output whose listed reason isn't what the
        readings record and the corrections show.
        Once a later release installs another readings record, the upgrade's own
        list says which outputs accepted several answers."""
        last = self.last_engine_upgrade
        counts = {"several": 0, "corrected": 0, "kept": 0, "settled": 0}
        if last is None or not last.returned:
            return counts
        returned = last.revision["returned_exclusions"]
        installed = [
            revision["accepted_readings"]
            for revision in self.reference_revisions
            if "accepted_readings" in revision
        ]
        # Before any release installs a record, the run's own list is empty.
        if last.revision.get("accepted_readings") == (installed or [None])[-1]:
            several = self.several_answer_keys
        else:
            several = {_key(e) for e in returned if e["because"] == "readings"}
        corrected = {_key(change): change for change in last.corrections}
        for entry in returned:
            key, because = _key(entry), entry["because"]
            kinds = {
                "readings": key in several,
                "corrected": key in corrected,
            }
            kinds["settled"] = not any(kinds.values())
            if not kinds.get(because):
                raise ValueError(
                    f"{key} is scored again because {because!r}, which the readings "
                    "record and the corrections don't show"
                )
            source = kinds["corrected"] and recorded_source(corrected[key])
            if kinds["readings"]:
                counts["several"] += 1
            elif source == FROM_WHOLE_DOLLARS:
                counts["whole_dollars"] = counts.get("whole_dollars", 0) + 1
            elif kinds["corrected"] and keeps_published_value(corrected[key]):
                counts["kept" if source == ANOTHER_REASON else "settled"] += 1
            else:
                counts[because] += 1
        return counts

    @property
    def engine_upgrade_returned_count(self) -> int:
        """Excluded outputs the last upgrade's rulings score again. No engine fix
        is behind them (``engine_upgrade_restored_count`` counts those)."""
        return sum(self.engine_upgrade_returned_counts.values())

    @property
    def engine_upgrade_returned_with_one_answer_count(self) -> int:
        counts = self.engine_upgrade_returned_counts
        return sum(counts.values()) - counts["several"]

    @property
    def engine_upgrade_returned_sentence(self) -> str:
        """How many excluded outputs are scored again, and with how many answers;
        never empty."""
        return returned_outputs_sentence(**self.engine_upgrade_returned_counts)

    @property
    def engine_upgrade_corrected_count(self) -> int:
        """References the last upgrade's rulings moved to another value, without the
        ones worked out from the question's whole dollars."""
        return sum(
            not keeps_published_value(change)
            and recorded_source(change) in (FROM_ENGINE, ANOTHER_REASON)
            for change in self._engine_upgrade_corrections
        )

    @property
    def engine_upgrade_whole_dollar_count(self) -> int:
        """References the last upgrade works out from the question's whole dollars."""
        return sum(
            recorded_source(change) == FROM_WHOLE_DOLLARS
            for change in self._engine_upgrade_corrections
        )

    @property
    def _engine_upgrade_corrections(self) -> list[dict]:
        last = self.last_engine_upgrade
        return [] if last is None else last.corrections

    @property
    def engine_upgrade_corrected_sentence(self) -> str:
        """How many references the last upgrade's rulings corrected or kept against
        its engine, and why; never empty."""
        last = self.last_engine_upgrade
        if last is None:
            return corrected_references_sentence([], "", self.total_outputs_per_model)
        engine = f"{PREFIX}{last.engine_version}"
        ran = last.revision.get("accepted_readings") or {}
        shown = {ran.get("engine_version")}
        shown.add(ran.get("run_again", {}).get("engine_version"))
        whole = [recorded_source(c) == FROM_WHOLE_DOLLARS for c in last.corrections]
        if any(whole) and engine not in shown:
            raise ValueError(
                f"the sidecar works out {sum(whole)} references from whole dollars and "
                f"has no run of {engine} on them, so nothing shows that it gives them"
            )
        return corrected_references_sentence(
            last.corrections,
            last.engine_version,
            self.total_outputs_per_model,
            last.changes,
        )

    @cached_property
    def otherwise_set_references(self) -> dict[tuple[str, str], dict]:
        """The scored references that a ruling set to another value than the engine's
        for another reason than the question's whole dollars, each with the change that
        did."""
        return otherwise_set_references(
            self.reference_revisions, self._excluded_output_keys
        )

    @cached_property
    def whole_dollar_references(self) -> dict[tuple[str, str], dict]:
        """The scored references worked out from the question's whole dollars, each
        with the change that set it."""
        return whole_dollar_references(
            self.reference_revisions, self._excluded_output_keys
        )

    @property
    def reference_source_phrase(self) -> str:
        """Where the scored references come from, before the name of the engine call;
        never empty."""
        return reference_source_phrase(
            len(self.otherwise_set_references),
            self.policyengine_us_version,
            len(self.whole_dollar_references),
        )

    @property
    def still_excluded_by_reason(self) -> dict[str, int]:
        """Outputs excluded before the last upgrade that it leaves excluded."""
        last = self.last_engine_upgrade
        before = frozenset() if last is None else last.excluded_before
        return exclusions_by_reason(
            entry
            for entry in self._exclusions_after_last_upgrade
            if _key(entry) in before
        )

    @property
    def still_excluded_count(self) -> int:
        return sum(self.still_excluded_by_reason.values())

    @property
    def still_excluded_sentence(self) -> str:
        """How many outputs that earlier releases excluded stay excluded, and why;
        never empty."""
        return still_excluded_sentence(self.still_excluded_by_reason)

    def upgrade_view(self, version: str) -> "PaperResults":
        """These accessors as of the engine upgrade to ``version``: a view of
        the same snapshot whose last_engine_upgrade is that move, so the
        engine_upgrade_* sentences describe it (the paper's paragraph and
        table row on an earlier October move). Accessors that read the
        current exclusion record or engine still describe the current
        snapshot."""
        return _UpgradeView(self.snapshot_dir, self.engine_upgrade_to(version))

    @property
    def engine_upgrade_restored_targets(self) -> dict[str, list[dict]]:
        """The last upgrade's fixed outputs by how their corrected value is
        known (the sidecar's ``target.kind``): ``record`` for the value the
        exclusion record carries, ``fix_modules`` for the value the audit's
        fix modules give on a later engine that still has the defect. Refuses,
        as the builder's regeneration_target does, an entry whose engine value
        is not within its tolerance of its target (a flag must equal it), a
        tolerance above $1, a ``record`` target that is not the record's value,
        and a ``fix_modules`` target whose modules did not move the output
        beyond the exact-match tolerance on that engine (no defect there)."""
        last = self.last_engine_upgrade
        targets: dict[str, list[dict]] = {"record": [], "fix_modules": []}
        for entry in [] if last is None else last.revision["regenerated_exclusions"]:
            target, key = entry["target"], _key(entry)
            if target["kind"] not in targets:
                raise ValueError(f"{key} has an unknown target kind {target['kind']!r}")
            tolerance = entry["tolerance"]
            if not 0 <= tolerance <= 1:
                raise ValueError(f"{key} is fixed on a tolerance of {tolerance}")
            variable = entry["variable"]
            if abs(
                entry["regenerated"] - target["value"]
            ) > tolerance or moves_beyond_tolerance(
                variable, target["value"], entry["regenerated"]
            ):
                raise ValueError(f"{key} is fixed off its target")
            if target["kind"] == "record":
                if target["value"] != entry["record"]["alternative_value"]:
                    raise ValueError(f"{key}'s target is not its record's value")
            elif not moves_beyond_tolerance(
                variable, target["engine_value"], target["value"]
            ):
                raise ValueError(f"{key}'s fix modules move nothing there")
            targets[target["kind"]].append(entry)
        return targets

    @property
    def engine_upgrade_restored_target_sentence(self) -> str:
        """How the fixed outputs' corrected values are known: by the
        exclusion record, or by the audit's fix modules on a later engine."""
        targets = self.engine_upgrade_restored_targets
        by_record, by_modules = targets["record"], targets["fix_modules"]
        total = len(by_record) + len(by_modules)
        if not total:
            return ""
        if not by_modules:
            subject = "It lands" if total == 1 else "Each lands"
            carries = "its exclusion record carries"
            return f"{subject} within $1 of the corrected value {carries}."
        engines = sorted({e["target"]["engine"] for e in by_modules})
        if len(engines) != 1:
            raise ValueError(f"fix-module targets name several engines: {engines}")
        some = bool(by_record)
        if len(by_modules) == 1:
            modules = (
                f"{'The other one' if some else 'It'} is held"
                f"{' instead' if some else ''} to the value the audit's fix "
                f"modules give on {engines[0]}, an engine that still has the "
                "defect; it lands within $1 of it."
            )
        else:
            subject = f"The other {count_word(len(by_modules))}" if some else "They"
            modules = (
                f"{subject} are held{' instead' if some else ''} to the values "
                f"the audit's fix modules give on {engines[0]}, an engine that "
                "still has the defects; each lands within $1 of its own."
            )
        if not some:
            return modules
        if len(by_record) == 1:
            landing = "one lands within $1 of the corrected value its record carries"
        else:
            landing = (
                f"{count_word(len(by_record))} land within $1 of the corrected "
                "values their exclusion records carry"
            )
        return f"Of the {count_word(total)}, {landing}. {modules}"

    @property
    def engine_upgrade_scored_change_sentence(self) -> str:
        """One sentence naming what the last upgrade changed in the scored
        references beyond the tolerance."""
        last = self.last_engine_upgrade
        changes = [] if last is None else last.partition["scored_changes"]
        parts = []
        for change in changes:
            cause = change["cause"]
            if cause not in CHANGE_CAUSE_LABELS:
                raise ValueError(f"no paper name for the change cause {cause!r}")
            prs = UPSTREAM_PR.findall(change["basis"])
            numbers = f" (policyengine-us #{prs[-1]})" if prs else ""
            part = f"{CHANGE_CAUSE_LABELS[cause]}{numbers}"
            if part not in parts:
                parts.append(part)
        if not parts:
            return ""
        noun = "reference follows" if len(changes) == 1 else "references follow"
        return f"The changed scored {noun} {_series(parts)}."

    @property
    def engine_upgrade_new_exclusions_by_reason(self) -> dict[str, int]:
        """The outputs a ruled upgrade removed from scoring, counted by reason. An
        upgrade that applied no rulings has none to count."""
        last = self.last_engine_upgrade
        if last is None or "decisions_sha256" not in last.revision.get(
            "provenance", {}
        ):
            return {}
        added = {_key(item) for item in last.revision["new_exclusions"]}
        records = [e for e in self._exclusions_after_last_upgrade if _key(e) in added]
        if len(records) != last.new_exclusion_count:
            raise ValueError("the exclusion record lacks outputs the upgrade excluded")
        return {n: c for n, c in exclusions_by_reason(records).items() if c}

    @property
    def engine_upgrade_new_exclusions_recomputed(self) -> frozenset[tuple[str, str]]:
        """The outputs the last upgrade both excluded and rechecked: its engine gives
        each another value than the one it was scored on and keeps."""
        revision = self.last_engine_upgrade.revision
        added = {_key(item) for item in revision["new_exclusions"]}
        rechecked = revision.get("excluded_outputs_rechecked", [])
        return frozenset(added & {_key(item) for item in rechecked})

    @property
    def _engine_upgrade_new_exclusion_groups(self) -> dict[str, int]:
        """The new exclusions by reason, those whose engine defect the last upgrade's
        engine fixes (engine_defect_landed_keys) counted apart."""
        groups = dict(self.engine_upgrade_new_exclusions_by_reason)
        again = self.engine_upgrade_new_exclusions_recomputed
        if not again or ENGINE_DEFECT not in groups:
            return groups
        fixed = {
            FIXED_UNSTATED: len(again & self.engine_defect_fixed_kept_keys),
            FIXED_FURTHER: len(again & self.engine_defect_further_defect_keys),
        }
        groups[ENGINE_DEFECT] -= sum(fixed.values())
        return {reason: count for reason, count in (groups | fixed).items() if count}

    @property
    def engine_upgrade_new_exclusion_sentence(self) -> str:
        """What the last upgrade removed from scoring, and why. An upgrade that
        applied rulings gets its counts, with each reason's where there is more than
        one; an earlier upgrade gets the inputs behind its exclusions."""
        last = self.last_engine_upgrade
        by_reason = self.engine_upgrade_new_exclusions_by_reason
        if by_reason:
            moved = len(last.partition["new_exclusions"])
            again = len(self.engine_upgrade_new_exclusions_recomputed)
            engine = last.engine_version
            lead = _new_exclusion_lead(sum(by_reason.values()), moved, again, engine)
            reasons = self._engine_upgrade_new_exclusion_groups
            return f"{lead} {_new_exclusion_reasons(reasons, engine)}"
        if last is None or not last.partition["new_exclusions"]:
            return ""
        added = {_key(change) for change in last.partition["new_exclusions"]}
        inputs = []
        for record in self._exclusions_after_last_upgrade:
            if _key(record) in added:
                text = record.get("unlisted_input")
                if not text:
                    raise ValueError(f"{_key(record)} names no unlisted input")
                if text not in inputs:
                    inputs.append(text)
        count = len(added)
        noun = "output that leaves" if count == 1 else "outputs that leave"
        verb = "depends" if count == 1 else "depend"
        return (
            f"The {count_word(count)} {noun} scoring {verb} on an input no prompt "
            f"states: {_series(inputs)}."
        )

    @property
    def engine_upgrade_scored_change_count_word(self) -> str:
        return count_word(self.engine_upgrade_scored_change_count)

    @property
    def engine_upgrade_new_exclusion_count_word(self) -> str:
        return count_word(self.engine_upgrade_new_exclusion_count)

    @property
    def excluded_outputs_by_engine_version(self) -> dict[str, int]:
        """Excluded outputs by the policyengine-us version that computed the
        value each keeps, oldest first."""
        counts = Counter(
            engine_version_number(entry["engine_version"])
            for entry in self.reference_exclusions
        )
        return {
            version: counts[version]
            for version in sorted(counts, key=engine_version_key)
        }

    @property
    def excluded_outputs_by_engine_version_phrase(self) -> str:
        """'52 computed with policyengine-us 1.755.4, 12 with 2.15.17', for
        however many engines the excluded outputs' values come from."""
        return engine_version_count_phrase(self.excluded_outputs_by_engine_version)

    @property
    def excluded_outputs_by_engine_sentence(self) -> str:
        """Which engine computed the value each excluded output keeps; never
        empty."""
        counts = self.excluded_outputs_by_engine_version
        total = sum(counts.values())
        if not total:
            return "No output is excluded from scoring."
        if total == 1:
            return (
                "The one excluded output keeps the value it was decided on, computed "
                f"with policyengine-us {next(iter(counts))}."
            )
        if len(counts) == 1:
            return (
                f"The {total:,} excluded outputs keep the values they were decided "
                f"on, computed with policyengine-us {next(iter(counts))}."
            )
        return (
            f"The {total:,} excluded outputs keep the values they were decided on "
            f"({self.excluded_outputs_by_engine_version_phrase})."
        )

    @property
    def excluded_outputs_on_previous_engine_count(self) -> int:
        return self.excluded_outputs_by_engine_version.get(
            self.previous_policyengine_us_version, 0
        )

    @property
    def excluded_outputs_on_reference_engine_count(self) -> int:
        return self.excluded_outputs_by_engine_version.get(
            self.policyengine_us_version, 0
        )

    @cached_property
    def publication_check_policyengine_us_version(self) -> str:
        """policyengine-us release of the sweep that rechecked every reference
        before publication (reference_audit/2026-09-28/verification)."""
        with PUBLICATION_CHECK_SWEEP.open(newline="") as source:
            engines = {row["engine"] for row in csv.DictReader(source)}
        if len(engines) != 1:
            raise ValueError(f"{PUBLICATION_CHECK_SWEEP} mixes engines: {engines}")
        return engines.pop()

    @cached_property
    def sweep_timing(self) -> dict:
        """reference_audit/2026-09-28/verification/sweep_timing.json."""
        return json.loads(SWEEP_TIMING.read_text())

    @property
    def reference_engine_uploaded_utc(self) -> str:
        """PyPI upload time (UTC, HH:MM) of the wheel the 2026-09-29 reference
        sweep began on (sweep_timing.json's reference_sweep engine, 2.15.17),
        however many upgrades follow it."""
        engine = self.sweep_timing["reference_sweep"]["engine"]
        self.engine_upgrade_to(engine)  # refuses a timing record of no upgrade
        return self.sweep_timing["pypi"]["wheel_uploaded_at_utc"][engine][11:16]

    @property
    def publication_check_pypi_read_date(self) -> str:
        """UTC day PolicyBench read PyPI for the publication check."""
        pypi = self.sweep_timing["pypi"]
        if pypi["newest_at_read"] != self.publication_check_policyengine_us_version:
            raise ValueError(
                f"{SWEEP_TIMING} names {pypi['newest_at_read']} as newest, but the "
                f"check ran {self.publication_check_policyengine_us_version}"
            )
        return pypi["read_at_utc"][:10]

    @property
    def publication_check_pypi_read_utc(self) -> str:
        """Time (UTC, HH:MM) PolicyBench read PyPI for the publication check."""
        return self.sweep_timing["pypi"]["read_at_utc"][11:16]

    @cached_property
    def rerun_sweeps(self) -> dict:
        """reference_audit/2026-09-28/verification/rerun_sweeps.json."""
        return json.loads(RERUN_SWEEPS.read_text())

    @cached_property
    def _rerun_sweep_upgrade(self) -> EngineUpgrade:
        """The upgrade to the engine the re-run sweeps ran on (2.15.17)."""
        return self.engine_upgrade_to(self.rerun_sweeps["engine"])

    @cached_property
    def _excluded_while_rerun_engine_was_reference(self) -> frozenset:
        """Outputs excluded while the re-run sweeps' engine was the reference
        engine, at the latest: the current record, or, once a later upgrade
        moved the references on, the record just before that upgrade."""
        upgrades = self.engine_upgrades
        index = upgrades.index(self._rerun_sweep_upgrade)
        if index + 1 == len(upgrades):
            return self._excluded_output_keys
        return upgrades[index + 1].excluded_before

    @cached_property
    def rerun_sweep_partition(self) -> dict[str, list[tuple[str, str, str]]]:
        return partition_rerun_sweep_moves(
            self.rerun_sweeps, self._excluded_while_rerun_engine_was_reference
        )

    @property
    def rerun_sweep_september_22_count(self) -> int:
        """Sweeps of the September 22 audit re-run on the reference engine."""
        return sum(
            1
            for sweep in self.rerun_sweeps["sweeps"]
            if sweep["september_22_root_cause"] is not None
        )

    @property
    def rerun_sweep_september_22_count_word(self) -> str:
        return NUMBER_WORDS[self.rerun_sweep_september_22_count]

    @property
    def rerun_sweep_new_count(self) -> int:
        """Sweeps first run on the reference engine."""
        return sum(
            1
            for sweep in self.rerun_sweeps["sweeps"]
            if sweep["september_22_root_cause"] is None
        )

    @property
    def rerun_sweep_scored_beyond_tolerance_count(self) -> int:
        return len(self.rerun_sweep_partition["scored_beyond_tolerance"])

    @property
    def rerun_sweep_scored_within_tolerance_count(self) -> int:
        return len(self.rerun_sweep_partition["scored_within_tolerance"])

    @property
    def rerun_sweep_scored_within_tolerance_count_word(self) -> str:
        return NUMBER_WORDS[self.rerun_sweep_scored_within_tolerance_count]

    @cached_property
    def rerun_sweep_new_excluded_outputs(self) -> list[tuple[str, str]]:
        """Outputs that a sweep first run on the reference engine moves
        beyond the exact-match tolerance, against its own baseline, and that
        the exclusion record did not hold before that engine's upgrade."""
        held_before = self._rerun_sweep_upgrade.excluded_before
        return sorted(
            {
                (move["scenario_id"], move["variable"])
                for sweep in self.rerun_sweeps["sweeps"]
                if sweep["september_22_root_cause"] is None
                for move in sweep["moves"]
                if (move["scenario_id"], move["variable"]) not in held_before
                and moves_beyond_tolerance(
                    move["variable"], move["baseline"], move["recomputed"]
                )
            }
        )

    @property
    def rerun_sweep_new_excluded_count_word(self) -> str:
        return NUMBER_WORDS[len(self.rerun_sweep_new_excluded_outputs)]

    # ----- the 2026-10-05 review of release dashboard-data-20260930 ----------
    @property
    def review_date(self) -> str:
        return REVIEW_DATE

    @cached_property
    def _excluded_at_review(self) -> list[dict]:
        """Exclusion records in place once the review decided, whatever
        records later releases added or removed."""
        return self._exclusions_in_place(REVIEW_DATE, include_day=True)

    @cached_property
    def review_exclusions(self) -> list[dict]:
        """Exclusion records the 2026-10-05 review added."""
        return [
            entry
            for entry in self._excluded_at_review
            if entry.get("decided_on") == REVIEW_DATE
        ]

    @property
    def review_exclusion_keys(self) -> frozenset[tuple[str, str]]:
        return frozenset(exclusion_keys(self.review_exclusions))

    @property
    def excluded_before_review_keys(self) -> frozenset[tuple[str, str]]:
        """Outputs excluded before the review: every record in place once it
        decided that it did not add."""
        return frozenset(exclusion_keys(self._excluded_at_review)) - (
            self.review_exclusion_keys
        )

    @property
    def review_new_exclusion_count(self) -> int:
        return len(self.review_exclusions)

    @property
    def review_new_exclusion_count_word(self) -> str:
        return NUMBER_WORDS[self.review_new_exclusion_count]

    @cached_property
    def ruled_records(self) -> list[dict]:
        """The records the 2026-10-06 rulings decided, in (scenario, variable)
        order: those in the exclusion record, and those a later engine upgrade
        took off it, by an engine fix (regenerated_exclusions) or by a ruling
        (returned_exclusions), which keep the removed record."""
        current = [
            record
            for record in self.reference_exclusions
            if record.get("decided_on") == RULING_DATE
        ]
        removed = [
            entry["record"]
            for upgrade in self.engine_upgrades
            for name in ("regenerated_exclusions", "returned_exclusions")
            for entry in upgrade.revision.get(name, [])
            if entry.get("record", {}).get("decided_on") == RULING_DATE
        ]
        records = sorted(current + removed, key=_key)
        unnamed = [_key(record) for record in records if not record.get("decision")]
        if unnamed:
            raise ValueError(f"2026-10-06 records name no ruling: {unnamed}")
        return records

    @property
    def ruling_date(self) -> str:
        return RULING_DATE

    @property
    def ruled_exclusion_count(self) -> int:
        return len(self.ruled_records)

    @property
    def ruled_exclusion_count_word(self) -> str:
        return count_word(self.ruled_exclusion_count)

    def ruled_decision_count(self, decision: str) -> int:
        """Records one ruling (d1022 or d994) decided."""
        return sum(record["decision"] == decision for record in self.ruled_records)

    def ruled_decision_count_word(self, decision: str) -> str:
        return count_word(self.ruled_decision_count(decision))

    @property
    def ruled_regenerated_count(self) -> int:
        """Ruled records whose defect a later engine upgrade fixes."""
        return len(self._ruled_removed_keys("regenerated_exclusions"))

    @property
    def ruled_returned_count(self) -> int:
        """Ruled records a later ruling scores again, with no engine fix."""
        return len(self._ruled_removed_keys("returned_exclusions"))

    def _ruled_removed_keys(self, name: str) -> set[tuple[str, str]]:
        """Outputs whose ruled record a later engine upgrade's ``name`` list took
        off the exclusion record."""
        current = {
            _key(record)
            for record in self.reference_exclusions
            if record.get("decided_on") == RULING_DATE
        }
        return {
            _key(entry["record"])
            for upgrade in self.engine_upgrades
            for entry in upgrade.revision.get(name, [])
            if entry.get("record", {}).get("decided_on") == RULING_DATE
        } - current

    @property
    def ruled_regenerated_count_word(self) -> str:
        return count_word(self.ruled_regenerated_count)

    @property
    def ruled_kept_count(self) -> int:
        return (
            self.ruled_exclusion_count
            - self.ruled_regenerated_count
            - self.ruled_returned_count
        )

    @property
    def ruled_kept_count_word(self) -> str:
        return count_word(self.ruled_kept_count)

    @property
    def ruled_exclusion_engine_version(self) -> str:
        """policyengine-us version the ruled records were computed on."""
        versions = {record["engine_version"] for record in self.ruled_records}
        if len(versions) != 1:
            raise ValueError(f"the 2026-10-06 records name several engines: {versions}")
        return engine_version_number(versions.pop())

    @property
    def review_exclusion_engine_version(self) -> str:
        """policyengine-us version the review's records were computed on."""
        versions = {entry["engine_version"] for entry in self.review_exclusions}
        if len(versions) != 1:
            raise ValueError(f"review records mix engine versions: {versions}")
        return versions.pop().removeprefix("policyengine-us ")

    @property
    def review_sweep_count(self) -> int:
        return len(REVIEW_SWEEPS)

    @property
    def review_sweep_count_word(self) -> str:
        return NUMBER_WORDS[self.review_sweep_count]

    @cached_property
    def review_sweep_rows(self) -> dict[str, pd.DataFrame]:
        """Each review sweep's CSV: every output, its frozen reference, the
        sweep's baseline and its value under each reading."""
        return {name: read_csv(path) for name, (path, _, _) in REVIEW_SWEEPS.items()}

    def _review_sweep_moves(
        self, sweep: str | None = None
    ) -> list[tuple[str, str, str, float, float]]:
        """(sweep, scenario_id, variable, baseline, recomputed) for every
        reading or check that changes an output's value from the baseline."""
        moves = []
        for name, (_, baseline_column, readings) in REVIEW_SWEEPS.items():
            if sweep is not None and name != sweep:
                continue
            frame = self.review_sweep_rows[name]
            for row in frame.itertuples(index=False):
                baseline = float(getattr(row, baseline_column))
                for reading in readings:
                    recomputed = float(getattr(row, reading))
                    if recomputed != baseline:
                        moves.append(
                            (name, row.scenario_id, row.variable, baseline, recomputed)
                        )
        return moves

    @cached_property
    def review_sweep_partition(self) -> dict[str, list[tuple[str, str, str]]]:
        return partition_review_sweep_moves(
            self._review_sweep_moves(),
            self.excluded_before_review_keys,
            frozenset(exclusion_keys(self._excluded_at_review)),
        )

    def review_sweep_moved_outputs(self, sweep: str) -> list[tuple[str, str]]:
        """Outputs a review sweep moves beyond the exact-match tolerance under
        any of its readings, against its own baseline."""
        return sorted(
            {
                (scenario_id, variable)
                for _, scenario_id, variable, baseline, recomputed in (
                    self._review_sweep_moves(sweep)
                )
                if moves_beyond_tolerance(variable, baseline, recomputed)
            }
        )

    def review_sweep_moved_count(self, sweep: str) -> int:
        return len(self.review_sweep_moved_outputs(sweep))

    def review_sweep_moved_count_word(self, sweep: str) -> str:
        return NUMBER_WORDS[self.review_sweep_moved_count(sweep)]

    def review_sweep_moved_household_count_word(self, sweep: str) -> str:
        """Households whose outputs a review sweep moves beyond tolerance."""
        households = {s for s, _ in self.review_sweep_moved_outputs(sweep)}
        return NUMBER_WORDS[len(households)]

    def review_sweep_newly_excluded_count(self, sweep: str) -> int:
        """Outputs the sweep moves that were scored before the review."""
        return sum(
            output not in self.excluded_before_review_keys
            for output in self.review_sweep_moved_outputs(sweep)
        )

    def review_sweep_newly_excluded_count_word(self, sweep: str) -> str:
        return NUMBER_WORDS[self.review_sweep_newly_excluded_count(sweep)]

    def review_sweep_already_excluded_count_word(self, sweep: str) -> str:
        """Outputs the sweep moves that were already excluded."""
        return NUMBER_WORDS[
            self.review_sweep_moved_count(sweep)
            - self.review_sweep_newly_excluded_count(sweep)
        ]

    @property
    def review_newly_excluded_moved_outputs(self) -> list[tuple[str, str]]:
        return sorted(
            {(s, v) for _, s, v in self.review_sweep_partition["newly_excluded"]}
        )

    @property
    def review_already_excluded_moved_outputs(self) -> list[tuple[str, str]]:
        """Outputs excluded before the review that its sweeps also move."""
        return sorted(
            {(s, v) for _, s, v in self.review_sweep_partition["excluded_before"]}
        )

    @property
    def review_already_excluded_moved_count_word(self) -> str:
        return NUMBER_WORDS[len(self.review_already_excluded_moved_outputs)]

    @property
    def review_still_scored_moves_phrase(self) -> str:
        """'no output that is still scored', or how many still-scored outputs
        the review's sweeps move by any amount."""
        moved = {
            (s, v)
            for group in ("scored_beyond_tolerance", "scored_within_tolerance")
            for _, s, v in self.review_sweep_partition[group]
        }
        count = len(moved)
        if count in (0, 1):
            return f"{NUMBER_WORDS[count]} output that is still scored"
        return f"{NUMBER_WORDS.get(count, str(count))} outputs that are still scored"

    @property
    def review_scored_before_count(self) -> int:
        """References scored before the review, which every review sweep's
        baseline reproduces (refuses a sweep whose baseline misses one, or
        whose reference column is not the frozen reference as it stood at the
        review)."""
        reference = self.references_as_of(REVIEW_DATE)
        scored_before = set(reference) - self.excluded_before_review_keys
        for name, (_, baseline_column, _) in REVIEW_SWEEPS.items():
            frame = self.review_sweep_rows[name]
            rows = {
                (row.scenario_id, row.variable): (
                    float(row.reference),
                    float(getattr(row, baseline_column)),
                )
                for row in frame.itertuples(index=False)
            }
            if set(rows) != set(reference):
                raise ValueError(f"review sweep {name} does not cover every output")
            for key in scored_before:
                swept_reference, baseline = rows[key]
                # The sweeps copied the reference through a reader that could change
                # its last digit. Their own baseline has every digit.
                copied = math.isclose(swept_reference, reference[key], rel_tol=1e-14)
                if not copied or baseline != reference[key]:
                    raise ValueError(
                        f"review sweep {name}'s baseline does not reproduce {key}"
                    )
        return len(scored_before)

    @property
    def review_scored_before_count_fmt(self) -> str:
        return f"{self.review_scored_before_count:,}"

    @cached_property
    def review_adjudications(self) -> list[dict]:
        """The developer adjudications the review recorded."""
        annotation_dir = ROOT / self.manifest["audit_annotation_artifacts"]["path"]
        record = json.loads((annotation_dir / "us_adjudications.json").read_text())
        return [
            entry
            for entry in record["adjudications"]
            if entry.get("adjudicated_on") == REVIEW_DATE
        ]

    @property
    def review_judge_flagged_count(self) -> int:
        """Review outputs a judge had flagged reference-suspect (the paper
        says none had)."""
        return sum(
            bool(entry.get("judge_reference_suspect"))
            for entry in self.review_adjudications
        )

    @property
    def engine_upgrade_rechecked_count(self) -> int:
        """Excluded outputs whose value moved on the last upgrade's engine and
        were re-reviewed; they stay excluded."""
        last = self.last_engine_upgrade
        return 0 if last is None else last.rechecked_count

    @property
    def engine_upgrade_rechecked_sentence(self) -> str:
        """The excluded outputs whose value on the last upgrade's engine wasn't the
        one they kept; never empty, and in the past tense, because a later release
        may score one again. A release lists every difference above $1, or, where
        any it lists is smaller, every amount that isn't the same to the cent. It
        says PolicyBench looked at them again only where someone did: an entry marked
        RECOMPUTED_ONLY has the value the engine before gave, and its reason carried
        over."""
        last = self.last_engine_upgrade
        moved = [] if last is None else last.rechecked
        if not moved:
            if last is not None and not self._exclusions_after_last_upgrade:
                return "The move leaves no output excluded."
            return "No excluded output's value differed from the one it kept."
        beyond = all(
            moves_beyond_tolerance(
                item["variable"], item["kept_value"], last.rechecked_value(item)
            )
            for item in moved
        )
        amount = "more than $1" if beyond else "a cent or more"
        reviewed = sum(not item["reason"].startswith(RECOMPUTED_ONLY) for item in moved)
        if reviewed < len(moved):
            engine = f"on policyengine-us {last.engine_version}"
            kept = (
                f"The one excluded output whose value {engine} differed from the one "
                f"it kept by {amount} stayed excluded."
                if len(moved) == 1
                else f"The {len(moved)} excluded outputs whose values {engine} "
                f"differed from the ones they kept by {amount} stayed excluded."
            )
            if not reviewed:
                return kept
            values = "value" if reviewed == 1 else "values"
            return (
                f"{kept} PolicyBench re-reviewed the {count_word(reviewed)} whose "
                f"{values} this move changed."
            )
        if len(moved) == 1:
            return (
                "PolicyBench re-reviewed the one excluded output whose value differed "
                f"from the one it kept by {amount}; it stayed excluded."
            )
        return (
            f"PolicyBench re-reviewed the {len(moved)} excluded outputs whose values "
            f"differed from the ones they kept by {amount}; all stayed excluded."
        )

    def _regenerated_keys_of_kind(self, kind: str) -> set[tuple[str, str]]:
        return {
            (change["scenario_id"], change.get("variable", "snap"))
            for revision in self.reference_revisions
            if revision.get("kind", "convention") == kind
            for change in revision["changed"]
        }

    @property
    def regenerated_reference_count(self) -> int:
        return len(self.regenerated_reference_keys)

    @property
    def regenerated_snap_reference_count(self) -> int:
        return sum(1 for _, v in self.regenerated_reference_keys if v == "snap")

    @property
    def regenerated_reference_household_count(self) -> int:
        return len({scenario_id for scenario_id, _ in self.regenerated_reference_keys})

    @property
    def regenerated_non_snap_reference_count(self) -> int:
        return sum(
            1 for _, variable in self.regenerated_reference_keys if variable != "snap"
        )

    @property
    def regenerated_by_upstream_fix_count(self) -> int:
        """References regenerated with a fix merged upstream after the freeze."""
        return len(self._regenerated_keys_of_kind("upstream_fix"))

    @property
    def regenerated_by_convention_count(self) -> int:
        return len(self._regenerated_keys_of_kind("convention"))

    @property
    def upstream_fixed_root_causes(self) -> list[str]:
        return sorted(
            r["root_cause"]
            for r in self.reference_revisions
            if r.get("kind") == "upstream_fix"
        )

    @property
    def upstream_fixed_root_cause_count(self) -> int:
        return len(self.upstream_fixed_root_causes)

    @property
    def upstream_fix_prs_fmt(self) -> str:
        """The policyengine-us pull requests behind the upstream fixes, in order."""
        prs = sorted(
            {
                int(match)
                for r in self.reference_revisions
                if r.get("kind") == "upstream_fix"
                for match in re.findall(r"policyengine-us#(\d+)", r["upstream"])
            }
        )
        labels = [f"#{n}" for n in prs]
        return (
            ", ".join(labels[:-1]) + f" and {labels[-1]}"
            if len(labels) > 1
            else "".join(labels)
        )

    @property
    def regenerated_references_by_source(self) -> dict[str, int]:
        """Regenerated references per convention or upstream fix (may be none)."""
        return {
            revision.get("convention") or revision.get("root_cause"): len(
                revision["changed"]
            )
            for revision in self.reference_revisions
        }

    @property
    def publication_convention_count(self) -> int:
        """Conventions in the reference sidecar, including any that moved no output."""
        return sum(
            1
            for r in self.reference_revisions
            if r.get("kind", "convention") == "convention"
        )

    @property
    def later_law_exclusion_count(self) -> int:
        return sum(
            1 for e in self.reference_exclusions if e["reason_code"] == LATER_LAW
        )

    @property
    def later_law_publication_phrase(self) -> str:
        """What the later-law exclusions rest on: an amount a state published, while
        that holds for each of them."""
        causes = {
            exclusion_basis(e)
            for e in self.reference_exclusions
            if e["reason_code"] == LATER_LAW
        }
        if causes <= STATE_PUBLISHED_ROOT_CAUSES:
            return "an amount a state published after the freeze"
        return "law or an official amount published after the freeze"

    @cached_property
    def engine_defect_landed_keys(self) -> dict[str, frozenset[tuple[str, str]]]:
        """Engine-defect records still excluded although the recorded defect
        is fixed on the last upgrade's engine, split by how and why each stays
        excluded:

        - ``unlisted_input``: the engine computes the record's corrected value or a
          prior audit's fix-module corrected value (``upgrade_fix_evidence``), and
          the record stays excluded for an unlisted input or indeterminate stated
          facts. The recheck says so, or the record's note does where an earlier
          release published it.
        - ``unlisted_input_moved``: the total moved under another unlisted-input
          rule, and ``defect_still_fixed_evidence`` on the last upgrade's engine
          verifies ``defect_present is False`` on the record's root cause with
          an ``engine_value`` matching the recheck's value on that engine.
        - ``further_defect``: the engine computes the corrected value, and the
          recheck found the reference rests on a further engine defect not fixed
          there.

        The engine computes a value when it gives that amount to the cent. An upgrade
        from before the readings record listed only moves beyond the exact-match
        tolerance, so there it is within a dollar.
        """
        last = self.last_engine_upgrade
        kinds: dict[str, set] = {
            "unlisted_input": set(),
            "unlisted_input_moved": set(),
            "further_defect": set(),
        }
        if last is None:
            return {k: frozenset(v) for k, v in kinds.items()}
        records = {
            _key(entry): entry
            for entry in self._exclusions_after_last_upgrade
            if entry["reason_code"] == ENGINE_DEFECT
        }
        to_the_cent = "accepted_readings" in last.revision

        def gives(variable: str, value: float, engine_value: float) -> bool:
            if to_the_cent:
                return same_to_the_cent(variable, value, engine_value)
            return not moves_beyond_tolerance(variable, value, engine_value)

        field = "value_on_" + last.engine_version.replace(".", "_")
        still_fixed = self.defect_still_fixed_evidence
        for item in last.rechecked:
            key = _key(item)
            if key not in records or field not in item:
                continue
            record = records[key]
            recheck_val = float(item[field])
            targets = [float(record["alternative_value"])]
            targets += self.upgrade_fix_evidence.get(key, [])
            matched_corrected = any(
                gives(item["variable"], target, recheck_val) for target in targets
            )
            matched_still_fixed = False
            if not matched_corrected and key in still_fixed:
                ev = still_fixed[key]
                ev_cause = ev.get("root_cause")
                causes = set(exclusion_basis(record).split("+"))
                if (
                    ev.get("defect_present") is False
                    and isinstance(ev_cause, str)
                    and ev_cause in causes
                    and gives(item["variable"], float(ev["engine_value"]), recheck_val)
                ):
                    matched_still_fixed = True
            if not (matched_corrected or matched_still_fixed):
                if key not in last.excluded_before and (
                    DEFECT_REMAINS not in item["reason"]
                ):
                    raise ValueError(
                        f"{key} moved to neither its kept nor its corrected value, "
                        "and its recheck doesn't say the defect remains"
                    )
                continue
            if INDETERMINATE in item["reason"] or (
                key in last.excluded_before
                and "(unlisted input)" in record.get("note", "")
            ):
                bucket = (
                    "unlisted_input" if matched_corrected else "unlisted_input_moved"
                )
                kinds[bucket].add(key)
            elif FURTHER_DEFECT in item["reason"] and matched_corrected:
                kinds["further_defect"].add(key)
            else:
                raise ValueError(
                    f"{key} lands on its corrected value but its recheck names "
                    "neither an unstated input nor a further engine defect"
                )
        return {k: frozenset(v) for k, v in kinds.items()}

    @cached_property
    def upgrade_fix_evidence(self) -> dict[tuple[str, str], list[float]]:
        """Per output, the corrected values the upgrade audits' committed
        fix-module evidence gives (each audit's evidence/ folder,
        ``upgrade_audits``): ``regeneration_evidence`` computed on an
        engine that still has the defect, kept only where the modules moved the
        output beyond the exact-match tolerance there."""
        found: dict[tuple[str, str], list[float]] = {}
        paths = [
            path
            for audit in self.upgrade_audits
            for path in sorted((ROOT / audit / "evidence").glob("*.json"))
        ]
        for path in paths:
            doc = json.loads(path.read_text())
            if doc.get("kind") != "regeneration_evidence":
                continue
            for item in doc["items"]:
                if moves_beyond_tolerance(
                    item["variable"], item["engine_value"], item["corrected_value"]
                ):
                    found.setdefault(_key(item), []).append(item["corrected_value"])
        return found

    @cached_property
    def defect_still_fixed_evidence(self) -> dict[tuple[str, str], dict]:
        """Per output, committed ``defect_still_fixed_evidence`` generated on
        the last upgrade's engine verifying a previously fixed defect remains
        absent when another unlisted-input rule moved the total.

        Requires a committed generator script whose sha256 matches
        ``generator_sha256`` and ``defect_present is False``.
        """
        import hashlib

        found: dict[tuple[str, str], dict] = {}
        last = self.last_engine_upgrade
        if last is None:
            return found
        last_engine = f"policyengine-us {last.engine_version}"
        paths = [
            path
            for audit in self.upgrade_audits
            for path in sorted((ROOT / audit / "evidence").glob("*.json"))
        ]
        for path in paths:
            doc = json.loads(path.read_text())
            if (
                doc.get("kind") != "defect_still_fixed_evidence"
                or doc.get("engine") != last_engine
            ):
                continue
            gen_rel = doc.get("generator")
            gen_sha = doc.get("generator_sha256")
            if not (isinstance(gen_rel, str) and isinstance(gen_sha, str)):
                continue
            gen_path = ROOT / gen_rel
            if (
                not gen_path.is_file()
                or hashlib.sha256(gen_path.read_bytes()).hexdigest() != gen_sha
            ):
                continue
            conv_rel = doc.get("conventions")
            conv_sha = doc.get("conventions_sha256")
            if not (isinstance(conv_rel, str) and isinstance(conv_sha, str)):
                continue
            conv_path = ROOT / conv_rel
            if (
                not conv_path.is_file()
                or hashlib.sha256(conv_path.read_bytes()).hexdigest() != conv_sha
            ):
                continue
            for item in doc.get("items", []):
                if item.get("defect_present") is False:
                    found[_key(item)] = item
        return found

    @property
    def engine_defect_fixed_kept_exact_keys(self) -> frozenset[tuple[str, str]]:
        """Engine-defect records computed at their corrected values on the last
        upgrade's engine that stay excluded for an unlisted input."""
        return self.engine_defect_landed_keys["unlisted_input"]

    @property
    def engine_defect_fixed_kept_moved_keys(self) -> frozenset[tuple[str, str]]:
        """Engine-defect records whose recorded defect remains fixed on the
        last upgrade's engine while another unlisted-input rule moved the total."""
        return self.engine_defect_landed_keys["unlisted_input_moved"]

    @property
    def engine_defect_fixed_kept_keys(self) -> frozenset[tuple[str, str]]:
        """Engine-defect records whose defect the last upgrade's engine fixes
        and which stay excluded for an input the prompt does not state."""
        return (
            self.engine_defect_fixed_kept_exact_keys
            | self.engine_defect_fixed_kept_moved_keys
        )

    @property
    def engine_defect_further_defect_keys(self) -> frozenset[tuple[str, str]]:
        """Engine-defect records whose recorded defect the last upgrade's
        engine fixes but whose reference rests on a further defect it does
        not fix, so they stay excluded."""
        return self.engine_defect_landed_keys["further_defect"]

    @property
    def engine_defect_fixed_kept_count(self) -> int:
        return len(self.engine_defect_fixed_kept_keys)

    @property
    def engine_defect_further_defect_count(self) -> int:
        return len(self.engine_defect_further_defect_keys)

    @property
    def engine_defect_fixed_kept_sentence(self) -> str:
        """What the paper says of the fixed-but-kept records; empty for none."""
        count = self.engine_defect_fixed_kept_count
        if count == 0:
            return ""
        exact = len(self.engine_defect_fixed_kept_exact_keys)
        moved = len(self.engine_defect_fixed_kept_moved_keys)
        if moved == 0:
            if count == 1:
                which = (
                    "it" if self.engine_defect_exclusion_count == 1 else "one of them"
                )
                return (
                    f"policyengine-us {self.policyengine_us_version} computes {which} "
                    "at its corrected value; it stays excluded because it also "
                    "moves under an input the prompt does not state."
                )
            amount = (
                f"all {count_word(count)}"
                if count == self.engine_defect_exclusion_count
                else f"{count_word(count)} of them"
            )
            return (
                f"policyengine-us {self.policyengine_us_version} computes {amount} at "
                "their corrected values; they stay excluded because each also moves "
                "under an input the prompt does not state."
            )
        exact_phrase = (
            "one of them at its corrected value"
            if exact == 1
            else f"{count_word(exact)} of them at their corrected values"
        )
        moved_phrase = (
            "keeps the recorded defect fixed on one more whose total moved under "
            "another unlisted-input rule"
            if moved == 1
            else f"keeps the recorded defects fixed on {count_word(moved)} more "
            "whose totals moved under other unlisted-input rules"
        )
        all_phrase = (
            f"all {count_word(count)}"
            if count == self.engine_defect_exclusion_count
            else f"those {count_word(count)}"
        )
        return (
            f"policyengine-us {self.policyengine_us_version} computes {exact_phrase} "
            f"and {moved_phrase}; {all_phrase} stay excluded because each also moves "
            "under an input the prompt does not state."
        )

    @property
    def engine_defect_further_defect_sentence(self) -> str:
        """What the paper says of the records kept for a further defect; empty
        for none."""
        count = self.engine_defect_further_defect_count
        if count == 0:
            return ""
        version = self.policyengine_us_version
        if count == 1:
            return (
                f"policyengine-us {version} computes one more at its recorded "
                "corrected value, but its reference rests on a further engine "
                f"defect, found on {version} and not fixed there, so it stays "
                "excluded."
            )
        return (
            f"policyengine-us {version} computes {count_word(count)} more at their "
            "recorded corrected values, but each reference rests on a further "
            f"engine defect, found on {version} and not fixed there, so they stay "
            "excluded."
        )

    @property
    def engine_defect_unfixed_count(self) -> int:
        """Engine-defect exclusions whose recorded defect the current engine
        has."""
        return (
            self.engine_defect_exclusion_count
            - self.engine_defect_fixed_kept_count
            - self.engine_defect_further_defect_count
        )

    @property
    def engine_defect_present_count(self) -> int:
        """Engine-defect exclusions whose reference rests on a defect the
        current engine has: the recorded one, or a further one."""
        return (
            self.engine_defect_unfixed_count + self.engine_defect_further_defect_count
        )

    @property
    def engine_defect_unfixed_root_cause_count(self) -> int:
        """Distinct root causes behind the unfixed engine-defect exclusions."""
        landed = (
            self.engine_defect_fixed_kept_keys | self.engine_defect_further_defect_keys
        )
        causes: set[str] = set()
        for entry in self.reference_exclusions:
            if entry["reason_code"] == ENGINE_DEFECT and _key(entry) not in landed:
                causes.update(exclusion_basis(entry).split("+"))
        return len(causes)

    @property
    def engine_defect_present_root_cause_count(self) -> int:
        """The unfixed root causes and the further defects, each a cause."""
        last = self.last_engine_upgrade
        reasons = {
            item["reason"]
            for item in ([] if last is None else last.rechecked)
            if _key(item) in self.engine_defect_further_defect_keys
        }
        return self.engine_defect_unfixed_root_cause_count + len(reasons)

    @property
    def engine_defect_unfixed_sentence(self) -> str:
        """Whether the reference engine still has the recorded defects behind
        the engine-defect exclusions; never empty."""
        if not self.engine_defect_exclusion_count:
            return "No output is excluded for an engine defect."
        version = self.policyengine_us_version
        unfixed = self.engine_defect_unfixed_count
        if self.engine_defect_exclusion_count == 1:
            has = "still has" if unfixed else "no longer has"
            return f"policyengine-us {version} {has} the recorded defect behind it."
        if not unfixed:
            return (
                f"policyengine-us {version} no longer has the recorded defect "
                "behind any of them."
            )
        causes = self.engine_defect_unfixed_root_cause_count
        if causes == 1:
            some = "one" if unfixed == 1 else str(unfixed)
            return (
                f"policyengine-us {version} still has the defect behind {some} of them."
            )
        return (
            f"policyengine-us {version} still has the defect behind {unfixed} of "
            f"them, across {causes} root causes."
        )

    @property
    def engine_defect_record_sentence(self) -> str:
        """The engine-defect exclusions the record holds now, and whether the reference
        engine still has their defects; never empty."""
        count = self.engine_defect_exclusion_count
        if not count:
            return "No output is excluded for an engine defect now."
        households = self.excluded_output_households_by_reason[ENGINE_DEFECT]
        exclusions = "exclusion" if count == 1 else "exclusions"
        causes = self.engine_defect_root_cause_count
        return (
            f"The exclusion record holds {count} engine-defect {exclusions} in "
            f"{households} household{'' if households == 1 else 's'} across {causes} "
            f"root cause{'' if causes == 1 else 's'}, and "
            f"{self.engine_defect_unflagged_count} of them had never been flagged (an "
            "output such a defect moves that was already excluded for an unlisted "
            f"input keeps that record). {self.engine_defect_unfixed_sentence}"
        )

    @property
    def excluded_classes_passage(self) -> str:
        """What the annotation classes for excluded outputs mean, and how many outputs
        and rows have them, in Markdown; never empty. With no output excluded, no row
        may still have one of them."""
        if not self.reference_exclusions:
            left = Counter(row["failure_source"] for row in self._audit_rows)
            odd = {name: left[name] for name in EXCLUDED_CLASSES if left[name]}
            if odd:
                raise ValueError(f"no output is excluded, and rows have {odd}")
            return (
                "Three further classes describe excluded outputs: "
                f"{_ordinal_join([f'`{name}`' for name in EXCLUDED_CLASSES])}. No "
                "output is excluded from scoring in this snapshot, so no row has one "
                "of them. Where an answer depends on a fact or a choice the prompt "
                "never states, PolicyBench accepts the answer under each supported "
                "reading."
            )
        return (
            "Three further classes describe excluded outputs. An excluded output is "
            "removed for every model. Its removal can change scores and ranks because "
            "the remaining outputs receive more weight. `prompt_ambiguity` marks an "
            "excluded output whose reference depends on a fact or a choice the prompt "
            f"never states ({self.unlisted_input_exclusion_count} in this snapshot), "
            "so a careful reader could take the stated facts either way. For some "
            "outputs like these, PolicyBench instead accepts the answer under each "
            "supported reading. The exclusion record identifies alternatives "
            "calculated with PolicyEngine and alternatives derived directly from law. "
            f"`reference_engine_defect` {self.engine_defect_class_sentence} "
            "`reference_later_law` marks an excluded output whose reference rests on "
            "an amount a state published after the freeze "
            f"({self.later_law_exclusion_count} in this snapshot). Together they "
            f"remove {self.excluded_output_phrase} in "
            f"{self.excluded_output_households_phrase}, and of the "
            f"{self.excluded_output_annotation_row_count_fmt} annotated rows on those "
            f"outputs, {self.excluded_descriptive_row_count:,} carry one of these "
            "classes as a description of an unscored output, and the rest are answers "
            "that never parsed or exhausted their output ceiling."
        )

    @property
    def scored_outputs_passage(self) -> str:
        """How many of its outputs each model is scored on, and which record says so,
        in Markdown; never empty."""
        if self.reference_exclusions:
            return (
                f"Every model is scored on {self.scored_outputs_per_model_fmt} of its "
                f"{self.total_outputs_per_model_fmt} requested outputs. The exclusion "
                f"record (`{EXCLUSIONS_FILENAME}`) travels with the frozen run and "
                "the manifest pins it."
            )
        told = (
            f"Every model is scored on all {self.total_outputs_per_model_fmt} of its "
            "requested outputs."
        )
        if self.several_answer_count:
            told += (
                f" The record of accepted answers (`{READINGS_FILENAME}`) travels with "
                "the frozen run and the manifest pins it."
            )
        return told

    @property
    def excluded_outputs_passage(self) -> str:
        """What became of the excluded outputs in the last upgrade; never empty. With
        none excluded, one sentence says so."""
        if not self.reference_exclusions:
            return "No output is excluded from scoring."
        return (
            f"{self.engine_upgrade_rechecked_sentence} {self.still_excluded_sentence} "
            f"{self.excluded_outputs_by_engine_sentence}"
        )

    @property
    def engine_defect_class_sentence(self) -> str:
        """What the reference_engine_defect class marks, with the records the
        reference engine fixes but keeps excluded (an unstated input, or a
        further defect), where there are any; never empty."""
        count = self.engine_defect_exclusion_count
        if not count:
            return (
                "marks an output where the engine version behind the kept value "
                "misapplies the law on stated facts, and no output is excluded for "
                "one now."
            )
        outputs = "one output" if count == 1 else f"{count} outputs"
        lead = (
            f"marks the {outputs} where the engine version behind the kept value "
            "misapplies the law on stated facts."
        )
        parts = [
            lead,
            self.engine_defect_fixed_kept_sentence,
            self.engine_defect_further_defect_sentence,
        ]
        return " ".join(part for part in parts if part)

    @property
    def abstract_exclusion_sentence(self) -> str:
        """The abstract's account of what PolicyBench excludes from scoring:
        the outputs resting on engine defects the reference engine still has
        (when any do), on an input the prompt does not state, and on law or an
        amount published after the freeze."""
        present = self.engine_defect_present_count
        unstated = self.unstated_input_exclusion_total
        later = self.later_law_exclusion_count
        if not (present or unstated or later):
            return "PolicyBench excludes no output from scoring."
        groups = [
            (count, number, one, many)
            for count, number, one, many in (
                (
                    present,
                    f"{present}",
                    "reference rests on an engine defect the audits found and "
                    "upstream has not fixed",
                    "references rest on engine defects the audits found and upstream "
                    "has not fixed",
                ),
                (
                    unstated,
                    f"{unstated}",
                    "reference depends on an input the prompt does not state",
                    "references depend on an input the prompt does not state",
                ),
                (
                    later,
                    count_word(later),
                    f"reference rests on {self.later_law_publication_phrase}",
                    f"references rest on {self.later_law_publication_phrase}",
                ),
            )
            if count
        ]
        parts = []
        for index, (count, number, one, many) in enumerate(groups):
            noun = "" if index else ("output " if count == 1 else "outputs ")
            words = (
                f"one {noun}whose {one}"
                if count == 1
                else f"{number} {noun}whose {many}"
            )
            # The last of three has no article, as in "the one, the 50, and four".
            parts.append(words if index == 2 else f"the {words}")
        listed = (
            f"{parts[0]}, {parts[1]}, and {parts[2]}"
            if len(parts) == 3
            else (" and ".join(parts))
        )
        lead = f"PolicyBench excludes from scoring, for every model, {listed}."
        if present:
            return lead
        return (
            f"{lead} No excluded output rests on an engine defect the audits found "
            f"that policyengine-us {self.policyengine_us_version} still has."
        )

    @property
    def engine_defect_limitation_lead(self) -> str:
        """The limitations list's lead on reference-engine defects, with those behind
        an excluded output. A reference that differs from the engine's value is no sign
        of one, so none is counted here."""
        present = self.engine_defect_present_count
        causes = self.engine_defect_present_root_cause_count
        if present:
            one = present == 1
            outputs = (
                "one output, recorded as an engine-defect exclusion, rests"
                if one
                else f"{present} outputs, recorded as engine-defect exclusions, rest"
            )
            return (
                f"the reference engine carries known defects: {outputs} on "
                f"{'one root cause' if causes == 1 else f'{causes} root causes'} that "
                "the audits found in policyengine-us "
                f"{self.september_upgrade.previous_engine_version} or later "
                f"releases and that {self.policyengine_us_version} does not fix, "
                f"and {'is' if one else 'are'} excluded until a reference version "
                f"built on a fixed engine restores {'it' if one else 'them'}"
            )
        unknown = "the reference engine can carry defects the audits have not found"
        if not self.reference_exclusions:
            return unknown
        return (
            f"{unknown}: policyengine-us {self.policyengine_us_version} no longer has "
            "any defect the audits recorded behind an excluded output"
        )

    @property
    def unstated_input_exclusion_total(self) -> int:
        """Excluded outputs that depend on an input the prompt does not state:
        the unlisted-input records, and the engine-defect records whose defect
        is fixed and which stay excluded for such an input."""
        return self.unlisted_input_exclusion_count + self.engine_defect_fixed_kept_count

    @property
    def engine_defect_root_cause_count(self) -> int:
        """Distinct root causes behind the engine-defect exclusions."""
        causes: set[str] = set()
        for entry in self.reference_exclusions:
            if entry["reason_code"] == ENGINE_DEFECT:
                causes.update(exclusion_basis(entry).split("+"))
        return len(causes)

    @property
    def excluded_descriptive_row_count(self) -> int:
        """Annotated rows on excluded outputs that carry a descriptive class."""
        return sum(
            1
            for row in self._excluded_output_annotation_rows
            if row["failure_source"] in EXCLUDED_CLASSES
        )

    @property
    def audit_adjudicated_case_count_fmt(self) -> str:
        return f"{self.audit_developer_adjudications['cases']:,}"

    @property
    def audit_adjudicated_case_phrase(self) -> str:
        """'one case' / 'two cases', for prose."""
        count = self.audit_developer_adjudications["cases"]
        words = {0: "no", 1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}
        noun = "case" if count == 1 else "cases"
        return f"{words.get(count, str(count))} {noun}"

    @property
    def audit_selection_rule(self) -> str:
        """Describe the rule after verifying it against the frozen row sets."""
        if self._audit_row_keys != self._legacy_threshold_row_keys:
            raise ValueError(
                "Frozen annotations do not equal the legacy-threshold audit universe"
            )
        return "rows whose legacy threshold score is below 1"

    @property
    def exact_match_miss_count(self) -> int:
        return len(self._exact_match_miss_row_keys)

    @property
    def exact_match_miss_count_fmt(self) -> str:
        return f"{self.exact_match_miss_count:,}"

    @property
    def annotated_exact_miss_count(self) -> int:
        return len(self._audit_row_keys & self._exact_match_miss_row_keys)

    @property
    def annotated_exact_miss_count_fmt(self) -> str:
        return f"{self.annotated_exact_miss_count:,}"

    @property
    def annotated_exact_hit_count(self) -> int:
        return len(self._audit_row_keys - self._exact_match_miss_row_keys)

    @property
    def annotated_exact_hit_count_fmt(self) -> str:
        return f"{self.annotated_exact_hit_count:,}"

    @property
    def unannotated_below_full_bounded_score_count(self) -> int:
        return len(self._below_full_bounded_score_row_keys - self._audit_row_keys)

    @property
    def unannotated_below_full_bounded_score_count_fmt(self) -> str:
        return f"{self.unannotated_below_full_bounded_score_count:,}"

    @property
    def wrong_row_count(self) -> int:
        """Backward-compatible alias for the legacy-threshold annotation count."""
        return self.audit_annotated_row_count

    @property
    def wrong_row_count_fmt(self) -> str:
        """Backward-compatible formatted legacy-threshold annotation count."""
        return self.audit_annotated_row_count_fmt

    @cached_property
    def _audit_source_counts(self) -> Counter:
        return Counter(row["failure_source"] for row in self._audit_rows)

    @cached_property
    def _audit_reference_suspect_counts(self) -> Counter:
        return Counter(
            row["reference_suspect"].strip().lower() for row in self._audit_rows
        )

    @property
    def audit_llm_error_only(self) -> bool:
        """True iff each annotated row is sourced to ``llm_error``."""
        counts = self._audit_source_counts
        return set(counts) == {"llm_error"}

    @property
    def audit_llm_error_count_fmt(self) -> str:
        return f"{self._audit_source_counts.get('llm_error', 0):,}"

    @property
    def audit_reference_bug_count(self) -> int:
        """Number of annotated rows flagged as reference-suspect (true)."""
        return self._audit_reference_suspect_counts.get("true", 0)

    @property
    def audit_zero_reference_bugs(self) -> bool:
        """True iff no annotated row is flagged reference-suspect."""
        return self.audit_reference_bug_count == 0

    @property
    def audit_reference_bug_count_fmt(self) -> str:
        return f"{self.audit_reference_bug_count:,}"

    @cached_property
    def _failure_subtype_counts(self) -> Counter:
        return Counter(row["failure_subtype"] for row in self._audit_rows)

    def top_failure_subtypes(self, n: int = 3) -> str:
        """Most common audited failure subtypes, humanized and joined."""
        humanized = {
            "taxable_income_or_deductions": "taxable income or deductions",
            "thresholds_rates": "thresholds and rates",
            "categorical_eligibility": "categorical eligibility",
            "credit_phaseout": "credit phase-outs",
            "payroll_tax_base": "the payroll-tax base",
            "state_local_rule": "state and local rules",
            "health_coverage": "health-coverage eligibility",
        }
        top = [name for name, _ in self._failure_subtype_counts.most_common(n)]
        return _ordinal_join(
            [humanized.get(name, name.replace("_", " ")) for name in top]
        )


# Module-level singleton, imported by the paper as ``from
# policybench.paper_results import r``.


class _UpgradeView(PaperResults):
    """PaperResults whose last engine upgrade is a given one (upgrade_view)."""

    def __init__(self, snapshot_dir: Path, upgrade: EngineUpgrade):
        super().__init__(snapshot_dir)
        self._upgrade = upgrade

    @property
    def last_engine_upgrade(self) -> EngineUpgrade:
        return self._upgrade

    @cached_property
    def _exclusions_after_last_upgrade(self) -> list[dict]:
        """The record at the end of the move's day, before later moves cut it."""
        return self._exclusions_in_place(self._upgrade.date, include_day=True)


r = PaperResults()


# Public release date per model: the first day any member of the public could
# use it (paid tiers count; trusted-tester previews do not). Compiled
# 2026-09-01 from vendor announcements and contemporaneous press; per-model
# sources follow each entry.
MODEL_RELEASE_DATES: dict[str, str] = {
    # platform.claude.com/docs/en/models/fable-5-1/overview ("Released
    # September 1, 2026")
    "claude-fable-5.1": "2026-09-01",
    # platform.claude.com/docs/en/models/fable-5-2/overview ("Released
    # November 9, 2026"); Models API created_at 2026-11-09
    # (api.anthropic.com/v1/models, read 2026-11-09)
    "claude-fable-5.2": "2026-11-09",
    # Models API created_at 2026-09-21 (api.anthropic.com/v1/models, read
    # 2026-09-22)
    "claude-opus-5.5": "2026-09-21",
    # platform.claude.com/docs/en/models/sonnet-5-5/overview ("Released
    # September 28, 2026"); Models API created_at 2026-09-28
    # (api.anthropic.com/v1/models, read 2026-09-28)
    "claude-sonnet-5.5": "2026-09-28",
    # Both overviews report a December 21, 2026 release, matching the Models
    # API created_at dates (read 2026-12-21).
    # https://platform.claude.com/docs/en/models/opus-5-6/overview
    # https://platform.claude.com/docs/en/models/sonnet-5-6/overview
    "claude-opus-5.6": "2026-12-21",
    "claude-sonnet-5.6": "2026-12-21",
    # platform.claude.com/docs/en/models/haiku-5-5/overview ("Released
    # October 7, 2026"); Models API created_at 2026-10-07
    # (api.anthropic.com/v1/models, read 2026-10-08)
    "claude-haiku-5.5": "2026-10-07",
    # anthropic.com/news/claude-fable-5-mythos-5 (2026-06-09)
    "claude-fable-5": "2026-06-09",
    # announced and available 2026-07-24 (fortune.com, bloomberg.com,
    # 9to5google.com all dated 2026-07-24)
    "claude-opus-5": "2026-07-24",
    # anthropic.com/news/claude-sonnet-5 (2026-06-30)
    "claude-sonnet-5": "2026-06-30",
    # anthropic.com/news/claude-opus-4-8; macrumors.com 2026-05-28
    "claude-opus-4.8": "2026-05-28",
    # github.blog/changelog/2026-04-16-claude-opus-4-7-is-generally-available
    "claude-opus-4.7": "2026-04-16",
    # anthropic.com/news/claude-haiku-4-5 (2025-10-15)
    "claude-haiku-4.5": "2025-10-15",
    # anthropic.com/news/claude-sonnet-4-6 (2026-02-17)
    "claude-sonnet-4.6": "2026-02-17",
    # techcrunch.com 2025-12-17 gemini-3-flash launch
    "gemini-3-flash-preview": "2025-12-17",
    # blog.google gemini-3-1-pro; 9to5google.com 2026-02-19
    "gemini-3.1-pro-preview": "2026-02-19",
    # blog.google gemini-3-5 (2026-05-19, Google I/O)
    "gemini-3.5-flash": "2026-05-19",
    # 9to5google.com 2026-07-21 gemini-3-6-flash launch
    "gemini-3.6-flash": "2026-07-21",
    # blog.google/innovation-and-ai/models-and-research/gemini-models/
    # gemini-3-6-flash-3-5-flash-lite-3-5-flash-cyber (2026-07-21, launched
    # beside 3.6 Flash; 9to5google.com 2026-07-21)
    "gemini-3.5-flash-lite": "2026-07-21",
    # blog.google/innovation-and-ai/models-and-research/gemini-models/
    # 3-8-flash-and-3-8-flash-cyber (2026-09-02); 9to5google.com and
    # theregister.com 2026-09-02
    "gemini-3.8-flash": "2026-09-02",
    # blog.google/products/gemini/gemini-3-7-flash (2026-08-13)
    "gemini-3.7-flash": "2026-08-13",
    # ai.google.dev/gemini-api/docs/changelog ("October 13, 2026": Gemini 4
    # Argon, gemini-4-argon, generally available) and blog.google/
    # innovation-and-ai/models-and-research/gemini-models/
    # introducing-gemini-4-argon (2026-10-13: the paid tier of the Gemini
    # API, and Google AI Pro and Ultra subscribers in the Gemini app), both
    # read 2026-10-13. Google announced the model on 2026-09-30 for Fairwind
    # Program cyber partners only (techcrunch.com 2026-09-30); that day is
    # excluded under the public-availability rule.
    "gemini-4-argon": "2026-10-13",
    # aistudio.google.com/docs/changelog ("November 10, 2026": Gemini 4
    # Carbon, gemini-4-carbon, generally available) and blog.google/
    # innovation-and-ai/models-and-research/gemini-models/
    # gemini-4-carbon-now-available (2026-11-10: the API in Google AI Studio
    # "for all paying developers and enterprises", and Google AI Ultra
    # subscribers in the Gemini app), both read 2026-11-13. The post says
    # Google had released the model two weeks earlier to cybersecurity
    # defenders through its Fairwind Program; that partner-only period is
    # excluded under the public-availability rule.
    "gemini-4-carbon": "2026-11-10",
    # aistudio.google.com/docs/changelog ("November 12, 2026": Gemini 4
    # Hydrogen, gemini-4-hydrogen, generally available, on the free tier and
    # the paid tier) and blog.google/innovation-and-ai/models-and-research/
    # gemini-models/introducing-gemini-4-hydrogen (2026-11-12: "Starting
    # today" in the Gemini API and the Gemini app), both read 2026-11-13.
    "gemini-4-hydrogen": "2026-11-12",
    # Google lists Gemini Helium as generally available on 2026-12-18
    # (aistudio.google.com/docs/changelog) and announced its rollout that day
    # in "Introducing Gemini Helium" (blog.google/innovation-and-ai/
    # models-and-research/gemini-models/introducing-gemini-helium), both read
    # 2026-12-18.
    "gemini-helium": "2026-12-18",
    # aistudio.google.com/docs/changelog ("November 18, 2026": Gemini 4 Neon,
    # gemini-4-neon, generally available, on the paid tier) and blog.google/
    # innovation-and-ai/models-and-research/gemini-models/
    # introducing-gemini-4-neon (2026-11-18: "rolling out today in the Gemini
    # API in Google AI Studio"), both read 2026-11-19.
    "gemini-4-neon": "2026-11-18",
    # blog.google gemini-3-1-flash-lite; siliconangle.com 2026-03-03
    "gemini-3.1-flash-lite-preview": "2026-03-03",
    # openai.com/index/introducing-gpt-5-4-mini-and-nano; 9to5mac 2026-03-17
    "gpt-5.4-mini": "2026-03-17",
    "gpt-5.4-nano": "2026-03-17",
    # en.wikipedia.org/wiki/GPT-5.5 (2026-04-23; API 04-24)
    "gpt-5.5": "2026-04-23",
    # techcrunch.com 2026-07-09 gpt-5-6 family GA (trusted-partner preview
    # 2026-06-26 excluded under the public-availability rule)
    "gpt-5.6-sol": "2026-07-09",
    "gpt-5.6-terra": "2026-07-09",
    "gpt-5.6-luna": "2026-07-09",
    # unveiled and released as a limited preview for trusted partners
    # 2026-09-03 (cnbc.com 2026-09-03), released to paid users the following
    # day (en.wikipedia.org/wiki/GPT-6_Astra citing Japan Today 2026-09-04);
    # the trusted-partner day is excluded under the public-availability rule
    "gpt-6-astra": "2026-09-04",
    # openai.com/index/introducing-gpt-6-sol-and-luna (2026-09-22; API and
    # ChatGPT availability the same day per techcrunch.com 2026-09-22)
    "gpt-6-sol": "2026-09-22",
    # OpenAI announced GPT-6.1 Sol at DevDay on 2026-09-29 (API id gpt-6.1-sol).
    "gpt-6.1-sol": "2026-09-29",
    # OpenAI announced GPT-6.1 Terra on 2026-10-26, in ChatGPT, Codex and the
    # API (id gpt-6.1-terra) the same day (x.com/OpenAI/status/
    # 2114780711664398349; 9to5mac.com 2026-10-26).
    "gpt-6.1-terra": "2026-10-26",
    # developers.openai.com/api/docs/changelog dates the release of GPT-6.2
    # Astra and GPT-6.2 Sol (API ids gpt-6.2-astra and gpt-6.2-sol) 2026-11-17;
    # an announcement of that day in OpenAI's Developer Community forum
    # (community.openai.com/t/gpt-6-2-astra-and-sol-are-now-available/1417531)
    # opens both in the API and, for Plus, Pro, Enterprise and Edu users, in
    # ChatGPT Work and Codex. Both read 2026-11-17.
    "gpt-6.2-astra": "2026-11-17",
    "gpt-6.2-sol": "2026-11-17",
    # OpenAI's API changelog records the release of GPT-6.3 Astra on 2026-12-11
    # (https://developers.openai.com/api/docs/changelog). See also OpenAI's
    # launch announcement (https://openai.com/index/introducing-gpt-6-3-astra/).
    # Both read 2026-12-11.
    "gpt-6.3-astra": "2026-12-11",
    "gpt-6-luna": "2026-09-22",
    # piunikaweb.com 2026-04-17 SuperGrok beta (paid public tier)
    "grok-4.3": "2026-04-17",
    # x.ai/news/grok-4-5; techcrunch.com 2026-07-08
    "grok-4.5": "2026-07-08",
    # x.ai/news/grok-4-6 (2026-08-12)
    "grok-4.6": "2026-08-12",
    # x.ai/news/grok-4-7 (2026-09-21; the post puts the model in Cursor, Grok
    # Build and the Grok API that day). The API's language-models record
    # carries created 2026-09-02; like grok-4.6's (created 2026-08-06), that
    # predates the public launch and is not a release date.
    "grok-4.7": "2026-09-21",
    # API public beta per secondary trackers (bighatgroup.com xai-weekly
    # 2026-06-03); no vendor-dated announcement exists
    "grok-build-0.1": "2026-05-29",
    # api-docs.deepseek.com/news/news260424 (MIT weights same day)
    "deepseek-v4-pro": "2026-04-24",
    "deepseek-v4-flash": "2026-04-24",
    # dated checkpoints huggingface.co/deepseek-ai/DeepSeek-V4-Flash-0731 and
    # DeepSeek-V4-Pro-0813 (MIT weights; the 0813 card calls itself the
    # official V4 Pro release superseding the preview); checkpoint dates per
    # unsloth.ai/docs/models/deepseek-v4 (2026-07-31, 2026-08-13)
    "deepseek-v4-flash-0731": "2026-07-31",
    "deepseek-v4-pro-0813": "2026-08-13",
    # api-docs.deepseek.com/news/news260910 ("DeepSeek-V4.1-Flash Release
    # 2026/09/10", live on the API as deepseek-flash; MIT weights at
    # huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash, created 2026-09-10)
    "deepseek-v4.1-flash": "2026-09-10",
    # verdent.ai kimi-k2.6 guide; huggingface.co/moonshotai/Kimi-K2.6
    "kimi-k2.6": "2026-04-20",
    # simonwillison.net/2026/Jul/16/kimi-k3 (API launch; weights announced
    # for 2026-07-27, not yet published at the snapshot date)
    "kimi-k3": "2026-07-16",
    # felloai.com glm-5-2 (API 2026-06-13; MIT weights 2026-06-16/17)
    "glm-5.2": "2026-06-13",
    # Z.ai API and coding tiers 2026-08-14 (cellcog.ai glm-5-3-for-ai-agents;
    # elsolitario.org 2026-08-14); OpenRouter listing 2026-08-18; weights on
    # Hugging Face 2026-08-28 under the GLM-5.3 License after a safety review
    "glm-5.3": "2026-08-14",
    # techtimes.com 2026-06-01; weights on Hugging Face by 2026-06-07
    "minimax-m3": "2026-06-01",
    # yottalabs.ai qwen-3-7-max (2026-05-19); CLOSED — API-only, no weights
    "qwen-3.7-max": "2026-05-19",
    # marktechpost.com 2026-08-03 (GA on QwenCloud + OpenRouter); the
    # 2026-07-19 WAIC preview was Qoder-platform-only, excluded under the
    # first-paid-public-availability rule. Weights promised but not yet
    # published as of 2026-08-03 — closed until they appear.
    "qwen3.8-max": "2026-08-03",
    # techcrunch.com 2026-07-15; weights on Hugging Face the same day
    # under Apache 2.0 (Thinking Machines Lab's first from-scratch model)
    "inkling": "2026-07-15",
    # techcrunch.com 2026-10-12 ("Meta releases its first frontier model,
    # Muse Wonder") and venturebeat.com the same day; on Meta's Model API
    # (muse-wonder-1.0) and OpenRouter (meta/muse-wonder, listed
    # 2026-10-12) from launch. Proprietary: no weights. Muse Wonder Full,
    # released alongside it, is limited to Muse Code subscriptions and has
    # no API, so the board cannot run it.
    "muse-wonder": "2026-10-12",
    # research.meta.ai/blog/introducing-muse-spark-1-3 (2026-09-02: "available
    # today in Muse Code and in Meta Model API"); datanorth.ai 2026-09-03;
    # OpenRouter lists meta/muse-spark-1.3 from 2026-09-02. Proprietary: no
    # weights.
    "muse-spark-1.3": "2026-09-02",
    # aboutamazon.com/amazon-ergo (Amazon's launch post, "Published: December
    # 01, 2026") and the Bedrock model card (docs.aws.amazon.com/bedrock/
    # latest/userguide/model-card-amazon-ergo-1-0.html, model launch date
    # December 1, 2026), both read 2026-12-02; on Amazon Bedrock from launch.
    # Both pages name its license, the Amazon Ergo Open-Weights License.
    "ergo-1.0": "2026-12-01",
    # openrouter.ai/stealth/ox-alpha ("released on August 20, 2026" as a
    # stealth preview; the 2026-09-01 table carried 08-21 from the listing's
    # first observed day). After the row's run Z.ai identified the preview as
    # GLM-5.3-Flash (same page, 2026-08-26). The row keeps its preview label.
    "ox-alpha": "2026-08-20",
}

# Models whose weights are publicly downloadable. GLM-5.3's weights shipped
# 2026-08-28 under the GLM-5.3 License (MIT-style with a security-review
# condition for the largest Model-as-a-Service providers), two weeks after
# its API launch; the dated DeepSeek V4 checkpoints and DeepSeek V4.1 Flash
# (huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash, 2026-09-10) are MIT.
# Ox Alpha is not marked: the preview checkpoint itself was never
# published, and Z.ai's later identification of it as GLM-5.3-Flash is
# not a weights release of that row.
# Qwen 3.7 Max and 3.8 Max
# are API-only as of 2026-08-03 (3.8's weights are promised but unpublished);
# Kimi K3's weights shipped on Hugging Face 2026-07-26/27 under a custom
# license; Inkling's shipped day one (2026-07-15) under Apache 2.0; Amazon
# Ergo 1.0's weights shipped day one (2026-12-01) on Hugging Face
# (huggingface.co/Amazon-FMR/Ergo) under the Amazon Ergo Open-Weights License.
OPEN_WEIGHT_MODELS: frozenset[str] = frozenset(
    {
        "deepseek-v4-pro",
        "deepseek-v4-flash",
        "deepseek-v4-flash-0731",
        "deepseek-v4-pro-0813",
        "deepseek-v4.1-flash",
        "kimi-k2.6",
        "kimi-k3",
        "glm-5.2",
        "glm-5.3",
        "minimax-m3",
        "inkling",
        "ergo-1.0",
    }
)
