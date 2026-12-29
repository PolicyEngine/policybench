"""Sweep a frozen run's references against the engine's estimates of unlisted inputs.

A US reference is a policyengine-us calculation on the facts the prompt lists. Where
a rule needs an input the prompt never lists, the engine supplies one: a default, a
formula estimate, or an assumed county. The prompt tells models to "treat any
unlisted numeric input as 0 and any other unlisted household fact, boolean, or
status input as false" (``policybench.prompts.TASK_PREFACE``). An output whose
reference moves when such an estimate is replaced by that literal reading, or by a
documented alternative reading, rests on an input the prompt never states. That is
the test of the ``reference_depends_on_unlisted_input`` exclusion rule
(``reference_exclusions.json``).

The audits found each estimate on its own (r14's weekly hours on 2026-09-22, the
SALT withholding estimate and four others on 2026-10-05). ``ESTIMATES`` registers
them. ``run`` recomputes every output of a frozen run on the reference system that
built its references (a fix module, as ``reference_audit/2026-09-28/scripts/
sweep.py`` defines one), first as published and then under each registered reading,
and reports every output that moves: a flag that changes, an amount that changes by
more than the tolerance ($1 by default), or any change at all in the engine's amount
where a ruling took the scored one from elsewhere, for whatever reason.

Every simulation runs on one tax-benefit system per worker process: building the
2.15.17 system takes about 40 seconds and a household simulation about half a
second.

The swept system adds ``policybench.output_scope.reform`` to the fix module, so its
state income tax and state refundable credit outputs exclude local taxes and
credits as the benchmark defines them. The run checks that the adapter changes no
published reference: each local entry it removes must be zero for every household.

A county reading that switches on one of the engine's locality flags (in_nyc,
in_san_francisco, ...) makes an unlisted household fact true, which the prompt's
rule makes false. The county is simulated again with those flags held at their
reference values. A move that disappears is marked ``prompt_rules_out`` unless
an exclusion takes precedence. A surviving move is classified like any other.
``evaluate`` says when a scored output's move is cleared.

Usage (``docs/runbook.md``, "Reference-build gates"):

  uv run policybench unlisted-input-sweep \\
    --fix reference_audit/2026-09-28/fixes/latest_final.py \\
    --fix-support reference_audit/2026-09-22/fixes/r19_irs_sales_tax_2025.json \\
    --out-dir results/local/unlisted_input_sweep \\
    --acknowledged reference_audit/unlisted_input_acknowledged.json --strict

``--run-dir`` defaults to the frozen run,
``paper/snapshot/20260501/runs/us_full_run_20260612_policyengine_4_16_1_populace``.
"""

from __future__ import annotations

import argparse
import copy
import errno
import functools
import hashlib
import importlib.util
import io
import json
import math
import multiprocessing
import os
import re
import shutil
import stat
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from numbers import Real
from pathlib import Path
from typing import TYPE_CHECKING, Any

from policybench import output_scope
from policybench.saved_csv import read_csv

if TYPE_CHECKING:
    import pandas as pd

TOLERANCE = 1.0
BASELINE_TOLERANCE = 1e-3
VALUE_TOLERANCE = 1e-9
FIXED_POINT_TOLERANCE = 0.005
MAX_FIXED_POINT_ITERATIONS = 25
LITERAL = "literal"
ALTERNATIVE = "alternative"
COMBINED_ESTIMATE = "all_literal_readings"
COMBINED_READING = "all_literal"

# Local income taxes whose only route to the federal SALT deduction is the
# withholding estimate. In policyengine-us (2.15.17 through at least 2.173.0) the
# income-tax line of SALT is state_withheld_income_tax plus local_income_tax.
# md_withheld_income_tax carries an AGI-based estimate of Maryland county tax (the
# county's rate times AGI less the largest single standard deduction, or, for Anne
# Arundel and Frederick, the county's bracketed schedule); local_income_tax adds no
# Maryland entry, and the county liability variable feeds
# no SALT variable. Replacing the withholding estimate with what the household paid
# therefore has to add the county liability back. NYC tax (as nyc_income_tax, net
# of NYC refundable credits) and, from 2.173.0, Indiana county tax already reach
# SALT through local_income_tax, so they are not added.
SALT_VIA_WITHHOLDING_ONLY = ("md_local_income_tax_before_refundable_credits",)

# Each worker holds a tax-benefit system (1-2.5 GB). Four is the shared host's cap
# for local multi-process runs; pass --workers to change it.
DEFAULT_WORKERS = 4

DEFAULT_RUN_DIR = Path(
    "paper/snapshot/20260501/runs/us_full_run_20260612_policyengine_4_16_1_populace"
)


# ---------------------------------------------------------------------------
# Overrides and readings
# ---------------------------------------------------------------------------

_GROUPS = {
    "tax_unit": "tax_units",
    "spm_unit": "spm_units",
    "household": "households",
}


def _canonical(value: Any) -> Any:
    if isinstance(value, bool) or isinstance(value, str):
        return value
    if isinstance(value, int | float):
        return float(value)
    return value


def _same_value(a: Any, b: Any) -> bool:
    """Equal and of the same kind: 0.0 and False are different settings."""
    a, b = _canonical(a), _canonical(b)
    return type(a) is type(b) and a == b


@dataclass(frozen=True)
class Override:
    """Input values a reading sets on top of the household as built for the reference.

    ``people`` maps a person's name in the situation to ``{variable: value}``; the
    group fields map a variable to its value on the household's one unit. Values are
    for the scenario year.
    """

    people: dict[str, dict[str, Any]] = field(default_factory=dict)
    tax_unit: dict[str, Any] = field(default_factory=dict)
    spm_unit: dict[str, Any] = field(default_factory=dict)
    household: dict[str, Any] = field(default_factory=dict)

    def items(self) -> Iterable[tuple[str, str | None, str, Any]]:
        """(entity, person or None, variable, value) for every value set."""
        for name in sorted(self.people):
            for variable in sorted(self.people[name]):
                yield "person", name, variable, self.people[name][variable]
        for entity in _GROUPS:
            values = getattr(self, entity)
            for variable in sorted(values):
                yield entity, None, variable, values[variable]

    def is_empty(self) -> bool:
        return not any(True for _ in self.items())

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.people:
            out["people"] = {
                name: {k: _canonical(v) for k, v in sorted(values.items())}
                for name, values in sorted(self.people.items())
            }
        for entity in _GROUPS:
            values = getattr(self, entity)
            if values:
                out[entity] = {k: _canonical(v) for k, v in sorted(values.items())}
        return out

    def key(self) -> str:
        return json.dumps(self.as_dict(), sort_keys=True)

    def describe(self) -> str:
        parts = []
        for entity, person, variable, value in self.items():
            where = person if person is not None else entity
            shown = f"{value:.2f}" if isinstance(value, float) else str(value)
            parts.append(f"{where}.{variable}={shown}")
        return "; ".join(parts)

    def merged(self, other: Override) -> Override:
        """Both overrides at once; setting one variable to two values is an error."""
        people = {name: dict(values) for name, values in self.people.items()}
        for name, values in other.people.items():
            target = people.setdefault(name, {})
            for variable, value in values.items():
                if variable in target and not _same_value(target[variable], value):
                    raise ValueError(f"conflicting values for {name}.{variable}")
                target[variable] = value
        groups = {}
        for entity in _GROUPS:
            mine = dict(getattr(self, entity))
            for variable, value in getattr(other, entity).items():
                if variable in mine and not _same_value(mine[variable], value):
                    raise ValueError(f"conflicting values for {entity}.{variable}")
                mine[variable] = value
            groups[entity] = mine
        return Override(people=people, **groups)

    def apply(self, situation: dict, period: str) -> dict:
        """A copy of ``situation`` with these values set for ``period``."""
        out = copy.deepcopy(situation)
        for name, values in self.people.items():
            if name not in out["people"]:
                raise KeyError(f"no person {name!r} in the situation")
            for variable, value in values.items():
                out["people"][name][variable] = {period: value}
        for entity, plural in _GROUPS.items():
            values = getattr(self, entity)
            if not values:
                continue
            units = out[plural]
            if len(units) != 1:
                raise ValueError(f"expected one {entity}, found {len(units)}")
            unit = next(iter(units.values()))
            for variable, value in values.items():
                unit[variable] = {period: value}
        return out


@dataclass
class ReadingPlan:
    """One way to fill an unlisted input for one household."""

    override: Override
    variant: str = ""
    simulation: Any = None
    trace: list[dict[str, float]] = field(default_factory=list)
    converged: bool = True
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Reading:
    """A reading of an unlisted input.

    ``kind`` is ``literal`` for the prompt's own rule (unlisted numbers 0, unlisted
    facts false) and ``alternative`` for another reading the stated facts support,
    used where the engine already applies the literal one. ``plan`` returns the
    household's overrides (several for a reading with variants, none where the
    reading cannot apply). ``always`` marks one that applies to every household.
    """

    id: str
    kind: str
    description: str
    plan: Callable[[HouseholdContext], list[ReadingPlan]]
    always: bool = False


@dataclass(frozen=True)
class UnlistedEstimate:
    """An input the engine fills in that no PolicyBench prompt lists."""

    id: str
    engine_inputs: tuple[str, ...]
    entity: str
    engine_behavior: str
    why_unlisted: str
    found_in: str
    readings: tuple[Reading, ...]
    # Exact first clauses of frozen prose ``unlisted_input`` records.
    record_texts: tuple[str, ...] = ()

    def reading(self, reading_id: str) -> Reading:
        for reading in self.readings:
            if reading.id == reading_id:
                return reading
        raise KeyError(f"{self.id} has no reading {reading_id!r}")

    def describe(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "engine_inputs": list(self.engine_inputs),
            "entity": self.entity,
            "engine_behavior": self.engine_behavior,
            "why_unlisted": self.why_unlisted,
            "found_in": self.found_in,
            "record_texts": list(self.record_texts),
            "readings": [
                {"id": r.id, "kind": r.kind, "description": r.description}
                for r in self.readings
            ],
        }


# ---------------------------------------------------------------------------
# Household context
# ---------------------------------------------------------------------------


def discover_locality_flags() -> tuple[str, ...]:
    """Household flags that put a household in a locality with its own rules.

    policyengine-us defines them as ``in_*`` variables under ``variables/gov/local``
    (in_san_francisco, in_la, ...) and ``variables/household/demographic/geographic``
    (in_nyc, and in_ny_mctd_zone_2 for the Metropolitan Commuter Transportation
    District outside the city). Most are formulas of county; a few (in_denver,
    in_wilmington, in_yonkers) are inputs that default to false, which no county
    reading switches on. They are read from the installed source tree, so no system
    is built. The prompt states no locality, and its rule makes every unlisted
    household fact false.
    """
    spec = importlib.util.find_spec("policyengine_us")
    if spec is None or not spec.submodule_search_locations:
        return ()
    root = Path(next(iter(spec.submodule_search_locations))) / "variables"
    names = set()
    for pattern in ("gov/local/**/in_*.py", "household/demographic/geographic/in_*.py"):
        names.update(path.stem for path in root.glob(pattern))
    return tuple(sorted(names))


class Engine:
    """The swept tax-benefit system and how to simulate a situation on it."""

    def __init__(
        self,
        system: Any,
        simulation_class: Any,
        aggregate_local_components: Sequence[str] = (),
        removed_local_components: Sequence[str] = (),
        remaining_local_components: Sequence[str] | None = None,
        county_states: frozenset[str] | None = None,
        locality_flags: Sequence[str] | None = None,
    ):
        self.system = system
        self.simulation_class = simulation_class
        # Local taxes still in the swept state income tax aggregate.
        self.aggregate_local_components = tuple(aggregate_local_components)
        # Local entries the output-scope adapter removed from the state lists.
        self.removed_local_components = tuple(removed_local_components)
        # Local entries still in any state list (taxes and credits).
        self.remaining_local_components = tuple(
            aggregate_local_components
            if remaining_local_components is None
            else remaining_local_components
        )
        self.county_states = county_states
        if locality_flags is None:
            locality_flags = [
                name for name in discover_locality_flags() if self.has_variable(name)
            ]
        self.locality_flags = tuple(locality_flags)

    @property
    def remaining_local_credits(self) -> tuple[str, ...]:
        """Local credits the swept system still counts in state refundable credits."""
        return tuple(
            name
            for name in self.remaining_local_components
            if name not in output_scope.LOCAL_INCOME_TAX_COMPONENTS
            and name not in self.aggregate_local_components
        )

    def simulate(self, situation: dict) -> Any:
        return self.simulation_class(
            tax_benefit_system=self.system, situation=situation
        )

    def has_variable(self, name: str) -> bool:
        return name in self.system.variables

    def variable_entity(self, name: str) -> str:
        entity = getattr(self.system.variables[name], "entity", None)
        return getattr(entity, "key", "household")

    def parameter(self, path: str, instant: str) -> Any:
        node = self.system.parameters
        for part in path.split("."):
            node = getattr(node, part)
        return node(instant)

    def counties(self, state: str) -> list[str]:
        """Every county the engine knows in ``state``, in the engine's order.

        policyengine-us gives a household with no county its state's first county in
        this order (``first_county_in_state``: the alphabetically first value).
        """
        enum = self.system.variables["county"].possible_values
        members = [
            member
            for member in enum
            if member.name != "UNKNOWN" and str(member.value).endswith(f", {state}")
        ]
        return [member.name for member in sorted(members, key=lambda m: str(m.value))]


@dataclass
class HouseholdContext:
    scenario: Any
    situation: dict
    variables: list[str]
    engine: Engine
    baseline: Any = None
    simulations: int = 0
    _cache: dict[str, Any] = field(default_factory=dict)
    nonfinite_inputs: list[dict[str, str]] = field(default_factory=list)

    @property
    def year(self) -> int:
        return int(self.scenario.year)

    @property
    def period(self) -> str:
        return str(self.scenario.year)

    @property
    def person_names(self) -> list[str]:
        return list(self.situation["people"])

    def _input(self, variable: str, value: float, person: str | None = None) -> float:
        # A comparison or a boolean conversion can hide a bad planning input.
        if not math.isfinite(value):
            entry = {"variable": variable, "value": str(value)}
            if person is not None:
                entry["person"] = person
            self.nonfinite_inputs.append(entry)
        return value

    def total(self, simulation: Any, variable: str) -> float:
        return self._input(
            variable, float(simulation.calculate(variable, self.year).sum())
        )

    def by_person(self, simulation: Any, variable: str) -> dict[str, float]:
        values = simulation.calculate(variable, self.year)
        return {
            name: self._input(variable, float(values[index]), name)
            for index, name in enumerate(self.person_names)
        }

    def _baseline_value(self, entity: str, person: str | None, variable: str) -> Any:
        values = self.baseline.calculate(variable, self.year)
        if hasattr(values, "decode_to_str"):
            values = values.decode_to_str()
        index = self.person_names.index(person) if entity == "person" else 0
        value = values[index]
        if isinstance(value, str):
            return value
        return self._input(variable, float(value), person)

    def matches_reference(self, override: Override) -> bool:
        """Whether every override value equals the supplied or computed baseline."""
        for entity, person, variable, value in override.items():
            current = self._baseline_value(entity, person, variable)
            if isinstance(current, str) or isinstance(value, str):
                if str(current) != str(value):
                    return False
            elif abs(float(current) - float(value)) > VALUE_TOLERANCE:
                return False
        return True

    def is_noop(self, override: Override) -> bool:
        """Skip simulation only when the situation already supplies every setting.

        Some formulas, including sales-tax geography, distinguish an explicit
        input from a calculated default even when their values match.
        """
        for entity, person, variable, value in override.items():
            if entity == "person":
                unit = self.situation["people"][person]
            else:
                (unit,) = self.situation[_GROUPS[entity]].values()
            supplied = unit.get(variable, {})
            if self.period not in supplied or not _same_value(
                supplied[self.period], value
            ):
                return False
        return True

    def simulate(self, override: Override, *, cache: bool = True) -> Any:
        """The household under ``override``. Kept for reuse unless ``cache`` is off
        (the county reading's hundreds of variants keep only their outputs)."""
        if self.is_noop(override):
            return self.baseline
        key = override.key()
        if key in self._cache:
            return self._cache[key]
        self.simulations += 1
        simulation = self.engine.simulate(override.apply(self.situation, self.period))
        if cache:
            self._cache[key] = simulation
        return simulation

    def outputs(self, simulation: Any) -> dict[str, float]:
        from policybench.ground_truth import (
            _aggregation_for_output,
            _extract_person_value,
            _pe_variable_for_output,
        )

        values = {}
        for variable in self.variables:
            pe_variable = _pe_variable_for_output(variable, self.scenario.country)
            calculated = simulation.calculate(pe_variable, self.year)
            # The any_positive aggregation would turn a nonfinite sum into 0 or 1.
            if (
                _aggregation_for_output(variable, self.scenario.country)
                == "any_positive"
            ):
                amount = float(calculated.sum())
                if not math.isfinite(amount):
                    values[variable] = amount
                    continue
            values[variable] = float(
                _extract_person_value(calculated, self.scenario, variable)
            )
        return values


# ---------------------------------------------------------------------------
# Readings
# ---------------------------------------------------------------------------


def _zero_on_tax_unit(variable: str) -> Callable[[HouseholdContext], list[ReadingPlan]]:
    def plan(ctx: HouseholdContext) -> list[ReadingPlan]:
        return [
            ReadingPlan(
                Override(tax_unit={variable: 0.0}),
                detail={"engine_value": ctx.total(ctx.baseline, variable)},
            )
        ]

    return plan


def _zero_on_people(variable: str) -> Callable[[HouseholdContext], list[ReadingPlan]]:
    def plan(ctx: HouseholdContext) -> list[ReadingPlan]:
        values = ctx.by_person(ctx.baseline, variable)
        people = {name: {variable: 0.0} for name, value in values.items() if value}
        if not people:
            return []
        return [ReadingPlan(Override(people=people), detail={"engine_value": values})]

    return plan


def salt_income_tax_paid(
    ctx: HouseholdContext, simulation: Any, *, net: bool = False
) -> float:
    """The state income tax a household pays during the year if it pays its liability.

    The engine's state income tax before refundable credits, less any local tax the
    swept system's state aggregate still adds, plus the local tax whose only route
    to SALT is the withholding estimate (Maryland county tax). ``net`` also
    subtracts state refundable credits, less any local credit the swept system still
    counts in them. Floored at zero.

    It inherits the engine aggregate's entries; Washington's, for example, adds its
    capital gains and millionaires taxes.
    """
    amount = ctx.total(simulation, output_scope.STATE_AGGREGATE)
    for name in ctx.engine.aggregate_local_components:
        amount -= ctx.total(simulation, name)
    for name in SALT_VIA_WITHHOLDING_ONLY:
        if ctx.engine.has_variable(name):
            amount += ctx.total(simulation, name)
    if net:
        amount -= ctx.total(simulation, "state_refundable_credits")
        for name in ctx.engine.remaining_local_credits:
            amount += ctx.total(simulation, name)
    return max(0.0, amount) if math.isfinite(amount) else amount


def _withholding_fixed_point(
    net: bool,
) -> Callable[[HouseholdContext], list[ReadingPlan]]:
    def plan(ctx: HouseholdContext) -> list[ReadingPlan]:
        estimate = ctx.total(ctx.baseline, "state_withheld_income_tax")
        withheld = salt_income_tax_paid(ctx, ctx.baseline, net=net)
        trace = []
        converged = False
        override = Override(tax_unit={"state_withheld_income_tax": withheld})
        simulation = None
        # A state's tax can read federal tax or the federal SALT deduction, so the
        # amount paid is iterated until it reproduces itself.
        for _ in range(MAX_FIXED_POINT_ITERATIONS):
            if not math.isfinite(withheld):
                break
            override = Override(tax_unit={"state_withheld_income_tax": withheld})
            simulation = ctx.simulate(override)
            implied = salt_income_tax_paid(ctx, simulation, net=net)
            trace.append({"withheld": withheld, "implied": implied})
            if abs(implied - withheld) < FIXED_POINT_TOLERANCE:
                converged = True
                break
            withheld = implied
        return [
            ReadingPlan(
                override,
                simulation=simulation,
                trace=trace,
                converged=converged,
                detail={
                    "engine_value": estimate,
                    "paid": override.tax_unit["state_withheld_income_tax"],
                },
            )
        ]

    return plan


def _stated_hours_alternative(
    hours: float,
) -> Callable[[HouseholdContext], list[ReadingPlan]]:
    target = "weekly_hours_worked_before_lsr"

    def plan(ctx: HouseholdContext) -> list[ReadingPlan]:
        # Stated usual hours reach the target through PE_INPUT_ALIASES; a person
        # without them keeps the engine default.
        people = {
            name: {target: hours}
            for name, person in ctx.situation["people"].items()
            if target not in person
        }
        if not people:
            return []
        return [ReadingPlan(Override(people=people))]

    return plan


def _people_flag_alternative(
    variable: str,
    value: Any,
    when: Callable[[HouseholdContext], dict[str, bool]],
) -> Callable[[HouseholdContext], list[ReadingPlan]]:
    def plan(ctx: HouseholdContext) -> list[ReadingPlan]:
        people = {name: {variable: value} for name, hit in when(ctx).items() if hit}
        if not people:
            return []
        return [ReadingPlan(Override(people=people))]

    return plan


def _receives_ssdi(ctx: HouseholdContext) -> dict[str, bool]:
    values = ctx.by_person(ctx.baseline, "social_security_disability")
    return {name: value > 0 for name, value in values.items()}


def _is_medicare_eligible(ctx: HouseholdContext) -> dict[str, bool]:
    values = ctx.by_person(ctx.baseline, "is_medicare_eligible")
    return {name: bool(value) for name, value in values.items()}


def _not_enrolled_automatically(ctx: HouseholdContext) -> dict[str, bool]:
    """Medicare-eligible people to test with take-up turned off.

    The prompt assumes take-up, so keep people automatically enrolled in
    Part B (42 CFR 407.17) if the baseline entitles them to Part A at 65 or
    older while receiving Social Security or Railroad Retirement benefits
    (42 U.S.C. 426(a)), or on SSDI after 24 months of receipt or with ALS
    where modeled (426(b) and (h)). Test everyone else eligible, including
    those who qualify through quarters of coverage without benefit payments.
    """
    instant = f"{ctx.period}-01-01"

    def threshold(name: str) -> float:
        path = f"gov.hhs.medicare.eligibility.{name}"
        return ctx._input(path, float(ctx.engine.parameter(path, instant)))

    min_age = threshold("min_age")
    min_months = threshold("min_months_receiving_social_security_disability")
    if not math.isfinite(min_age) or not math.isfinite(min_months):
        return dict.fromkeys(ctx.person_names, False)

    age = ctx.by_person(ctx.baseline, "age")
    benefits = ctx.by_person(ctx.baseline, "social_security")
    railroad = ctx.by_person(ctx.baseline, "railroad_benefits")
    disability = ctx.by_person(ctx.baseline, "social_security_disability")
    months = ctx.by_person(ctx.baseline, "months_receiving_social_security_disability")
    als = (
        ctx.by_person(ctx.baseline, "has_als")
        if ctx.engine.has_variable("has_als")
        else {}
    )
    result = {}
    for name, eligible in _is_medicare_eligible(ctx).items():
        at_age = age[name] >= min_age and (benefits[name] > 0 or railroad[name] > 0)
        on_disability = disability[name] > 0 and (
            months[name] >= min_months or bool(als.get(name, False))
        )
        result[name] = eligible and not (at_age or on_disability)
    return result


def _mn_renter_holds_crp(ctx: HouseholdContext) -> list[ReadingPlan]:
    if ctx.scenario.state != "MN":
        return []
    rent = sum(ctx.by_person(ctx.baseline, "pre_subsidy_rent").values())
    if rent <= 0:
        return []
    return [
        ReadingPlan(
            Override(tax_unit={"mn_renters_credit_qualifying_crp": True}),
            detail={"pre_subsidy_rent": rent},
        )
    ]


def _is_disabled(ctx: HouseholdContext) -> dict[str, bool]:
    values = ctx.by_person(ctx.baseline, "is_disabled")
    return {name: bool(value) for name, value in values.items()}


def _pre_tcja_mortgage(ctx: HouseholdContext) -> list[ReadingPlan]:
    # The federal share applies to interest plus points. Hawaii and New York
    # also read the years directly, so try every positive-balance mortgage.
    raw_year = ctx.engine.parameter(
        "gov.irs.deductions.itemized.interest.mortgage.pre_tcja_origination_year",
        f"{ctx.period}-01-01",
    )
    if not math.isfinite(ctx._input("pre_tcja_origination_year", float(raw_year))):
        return []
    year = int(raw_year)
    values = {}
    for prefix in ("first", "second"):
        if ctx.total(ctx.baseline, f"{prefix}_home_mortgage_balance") > 0:
            values[f"{prefix}_home_mortgage_origination_year"] = year
    if not values:
        return []
    capped = ctx.total(ctx.baseline, "non_deductible_mortgage_interest_tax_unit")
    return [
        ReadingPlan(
            Override(tax_unit=values),
            detail={"capped_interest": capped, "origination_year": year},
        )
    ]


def _each_county(ctx: HouseholdContext) -> list[ReadingPlan]:
    states = ctx.engine.county_states
    if states is not None and ctx.scenario.state not in states:
        return []
    return [
        ReadingPlan(Override(household={"county": county}), variant=county)
        for county in ctx.engine.counties(ctx.scenario.state)
    ]


ESTIMATES: tuple[UnlistedEstimate, ...] = (
    UnlistedEstimate(
        id="state_withheld_income_tax",
        engine_inputs=("state_withheld_income_tax",),
        entity="tax_unit",
        engine_behavior=(
            "The income-tax line of the federal SALT deduction is "
            "state_withheld_income_tax plus local_income_tax, and it counts when it "
            "exceeds general sales tax. state_withheld_income_tax adds per-state "
            "*_withheld_income_tax estimates from federal AGI "
            "(parameters/gov/states/household/state_withheld_income_tax.yaml). "
            "Most estimate each person's tax from their own AGI; Montana's taxes "
            "the tax unit's AGI on its filing-status schedule and splits the "
            "result by AGI share, and Maryland's adds a county estimate (Anne "
            "Arundel and Frederick on bracketed schedules). On 2.173.0 the CO, "
            "IA, MO, MT, OR, UT and VT formulas read it, and more states' "
            "formulas read SALT."
        ),
        why_unlisted=(
            "No prompt states state income tax withheld or paid during the year "
            "(26 U.S.C. 164(a)(3), (b)(5))."
        ),
        found_in="reference_audit 2026-10-05 (PR #191)",
        record_texts=("state income tax withheld or paid during 2026",),
        readings=(
            Reading(
                id="zero",
                kind=LITERAL,
                description=(
                    "No state income tax was withheld or paid (unlisted numeric "
                    "input = 0); SALT takes local income tax or general sales tax."
                ),
                plan=_zero_on_tax_unit("state_withheld_income_tax"),
                always=True,
            ),
            Reading(
                id="liability",
                kind=ALTERNATIVE,
                description=(
                    "The household pays its own state income tax before refundable "
                    "credits during the year, with its Maryland county liability in "
                    "place of the county estimate, iterated to a fixed point."
                ),
                plan=_withholding_fixed_point(net=False),
                always=True,
            ),
            Reading(
                id="net",
                kind=ALTERNATIVE,
                description=(
                    "As liability, net of state refundable credits and floored at 0."
                ),
                plan=_withholding_fixed_point(net=True),
                always=True,
            ),
        ),
    ),
    UnlistedEstimate(
        id="local_sales_tax",
        engine_inputs=("local_sales_tax",),
        entity="tax_unit",
        engine_behavior=(
            "local_sales_tax follows the IRS sales tax worksheet with "
            "local_sales_tax_rate, the combined rate where the household lives less "
            "the state rate. On 2.15.17 it was 0.2 times state_sales_tax. On "
            "2.173.0, in New York, Virginia and the Streamlined Sales Tax states "
            "with local taxes, a household with no county or place takes the "
            "state's population-weighted combined rate, an estimate of its "
            "locality; elsewhere the local rate is 0. CT, DC, IN, KY, MA, MD, ME, "
            "MI, NJ and RI have no local sales tax "
            "(variables/gov/local/tax/sales/)."
        ),
        why_unlisted="No prompt states a locality or a local sales tax rate.",
        found_in="reference_audit 2026-10-05 (variants.py no_local_sales)",
        readings=(
            Reading(
                id="zero",
                kind=LITERAL,
                description="No local general sales tax (unlisted numeric input = 0).",
                plan=_zero_on_tax_unit("local_sales_tax"),
                always=True,
            ),
        ),
    ),
    UnlistedEstimate(
        id="medicare_part_b_premium",
        engine_inputs=("medicare_part_b_premium", "takes_up_medicare_if_eligible"),
        entity="person",
        engine_behavior=(
            "takes_up_medicare_if_eligible defaults to true, so every "
            "Medicare-eligible person is medicare_enrolled and, on 2.173.0, "
            "medicare_part_b_enrolled, and is charged a modeled "
            "medicare_part_b_premium, net of Medicare Savings Program or Medicaid "
            "buy-in coverage. medical_expense_health_insurance_premiums adds it "
            "unless a direct health_insurance_premiums input is set, which no "
            "frozen household does."
        ),
        why_unlisted=(
            "No prompt states Medicare enrollment or a Part B premium, and the "
            "prompt says not to infer unlisted expenses or health coverage."
        ),
        found_in="reference_audit 2026-10-05 (variants.py no_part_b)",
        record_texts=(
            "Medicare enrollment and a Medicare Part B premium paid during 2026",
        ),
        readings=(
            Reading(
                id="zero",
                kind=LITERAL,
                description="No Part B premium is paid (unlisted expense = 0).",
                plan=_zero_on_people("medicare_part_b_premium"),
            ),
            Reading(
                id="not_enrolled",
                kind=ALTERNATIVE,
                description=(
                    "The reading sets takes_up_medicare_if_eligible to false for "
                    "each person tested, so the engine treats them as not enrolled "
                    "in Medicare (medicare_enrolled is false). People stay enrolled "
                    "if the baseline entitles them to Part A at 65 or older while "
                    "receiving Social Security or Railroad Retirement benefits "
                    "(42 U.S.C. 426(a)), or on SSDI after 24 months of receipt or "
                    "with ALS where the engine models it (426(b) and (h)). "
                    "42 CFR 407.17 enrolls them in Part B unless they decline, "
                    "and the prompt says to assume take-up (PolicyBench hub "
                    "reference call, 2026-12-18). People eligible without benefit "
                    "payments, for example through quarters of coverage, are not "
                    "enrolled automatically, so the reading tests them. "
                    "The prompt lists no health coverage but also "
                    "says to assume program take-up, so this is an alternative "
                    "reading, not the literal one."
                ),
                plan=_people_flag_alternative(
                    "takes_up_medicare_if_eligible", False, _not_enrolled_automatically
                ),
            ),
        ),
    ),
    UnlistedEstimate(
        id="county",
        engine_inputs=("county",),
        entity="household",
        engine_behavior=(
            "A household with no county takes its state's alphabetically first "
            "county (first_county_in_state): Allegany County for Maryland, whose "
            "county rate then sets the county withholding estimate and liability. "
            "County also sets locality flags (in_nyc, in_san_francisco and others) "
            "and county-level program rules."
        ),
        why_unlisted="Prompts state the state, never the county.",
        found_in=(
            "reference_audit 2026-09-28 (latest_md_local_output_scope) and 2026-10-05"
        ),
        record_texts=("county of residence (Indiana county income tax)",),
        readings=(
            Reading(
                id="each_county",
                kind=ALTERNATIVE,
                description=(
                    "Each county of the household's state, supplied explicitly; "
                    "the default county is supplied too, since some formulas "
                    "(sales-tax geography among them) treat a supplied county "
                    "differently from the default. A county that switches on a "
                    "locality flag (living in NYC or San Francisco) makes an "
                    "unlisted fact true, which the prompt's rule makes false, so "
                    "each moved output is recomputed in that county with the "
                    "flags held false. A move that disappears is marked "
                    "prompt_rules_out unless an exclusion takes precedence. "
                    "A surviving move, such as a change due to a SNAP region, "
                    "is classified like any other. It is scored unless an "
                    "exclusion or acknowledgement covers its output."
                ),
                plan=_each_county,
            ),
        ),
    ),
    UnlistedEstimate(
        id="weekly_hours_worked_before_lsr",
        engine_inputs=("weekly_hours_worked_before_lsr",),
        entity="person",
        engine_behavior=(
            "SNAP's work rules read weekly_hours_worked_before_lsr, and on 2.173.0 "
            "so do TANF rules in HI, MA, MT, DC and OK (some through "
            "weekly_hours_worked), Georgia's overtime deduction, Hawaii's "
            "temporary disability insurance and state child care rules. Stated "
            "usual hours reach it through PE_INPUT_ALIASES; otherwise the default "
            "is 0 (the literal reading; it was 40 before upstream #9261)."
        ),
        why_unlisted="Most prompts list no hours worked.",
        found_in="reference_audit 2026-09-22 root cause r14 (weekly hours)",
        readings=(
            Reading(
                id="forty_hours",
                kind=ALTERNATIVE,
                description=(
                    "A person with no stated hours works 40 hours a week (the "
                    "1.755.4 default and the 22c board's reading)."
                ),
                plan=_stated_hours_alternative(40.0),
            ),
        ),
    ),
    UnlistedEstimate(
        id="mortgage_origination_year",
        engine_inputs=(
            "first_home_mortgage_origination_year",
            "second_home_mortgage_origination_year",
        ),
        entity="tax_unit",
        engine_behavior=(
            "An origination year of 0 (the default) takes the post-TCJA "
            "acquisition-debt cap ($750,000; $375,000 married filing separately) "
            "for the mortgage interest deduction. A year in or before 2017 "
            "(pre_tcja_origination_year) takes the $1,000,000 cap ($500,000 "
            "married filing separately), and one in or before 1987 is "
            "grandfathered. The Hawaii and New York mortgage interest "
            "deductions read the same origination years."
        ),
        why_unlisted=(
            "Prompts list mortgage balances and interest, never when the mortgage "
            "was taken out (26 U.S.C. 163(h)(3)(F))."
        ),
        found_in="reference_audit 2026-10-05 follow-up",
        readings=(
            Reading(
                id="pre_tcja",
                kind=ALTERNATIVE,
                description=(
                    "Each mortgage with a positive balance originated in 2017, "
                    "the engine's last pre-TCJA origination year, so the "
                    "$1,000,000 cap ($500,000 married filing separately) applies "
                    "federally and the Hawaii and New York deductions see a "
                    "pre-TCJA loan."
                ),
                plan=_pre_tcja_mortgage,
            ),
        ),
    ),
    UnlistedEstimate(
        id="months_receiving_social_security_disability",
        engine_inputs=("months_receiving_social_security_disability",),
        entity="person",
        engine_behavior=(
            "The input defaults to 0, so Medicare's under-65 route (24 months of "
            "SSDI entitlement) is closed (the literal reading)."
        ),
        why_unlisted="Prompts list SSDI income, never how long it has been received.",
        found_in=(
            "reference_exclusions.json (head_medicare_eligible records, 2026-09-05)"
        ),
        readings=(
            Reading(
                id="twenty_four_months",
                kind=ALTERNATIVE,
                description=(
                    "A person with listed SSDI income has received it for 24 "
                    "months. Take-up stays as the engine sets it, so a person "
                    "this makes eligible is enrolled, as 42 CFR 407.17 enrolls "
                    "them in Part B automatically."
                ),
                plan=_people_flag_alternative(
                    "months_receiving_social_security_disability", 24, _receives_ssdi
                ),
            ),
        ),
    ),
    UnlistedEstimate(
        id="meets_ssi_disability_criteria",
        engine_inputs=("meets_ssi_disability_criteria",),
        entity="person",
        engine_behavior=(
            "The input defaults to false (the literal reading), so a person listed "
            "as disabled does not meet SSI's disability criterion."
        ),
        why_unlisted=(
            "Prompts say a person is disabled, never whether the disability meets "
            "the Social Security definition."
        ),
        found_in="reference_exclusions.json (snap and ssi records, 2026-09-05)",
        readings=(
            Reading(
                id="disabled_meets_criteria",
                kind=ALTERNATIVE,
                description="A person listed as disabled meets SSI's criterion.",
                plan=_people_flag_alternative(
                    "meets_ssi_disability_criteria", True, _is_disabled
                ),
            ),
        ),
    ),
    UnlistedEstimate(
        id="mn_renters_credit_qualifying_crp",
        engine_inputs=("mn_renters_credit_qualifying_crp",),
        entity="tax_unit",
        engine_behavior=(
            "Minnesota's renter's credit requires a qualifying Certificate of Rent "
            "Paid; the tax-unit input defaults to false (the literal reading), so "
            "no Minnesota renter gets the credit."
        ),
        why_unlisted=(
            "Prompts list rent, never whether the landlord furnished a CRP "
            "(Minn. Stat. 290.0693 subd. 4)."
        ),
        found_in="reference_audit 2026-10-29-mn-renters-crp (decision d2180)",
        readings=(
            Reading(
                id="holds_crp",
                kind=ALTERNATIVE,
                description=(
                    "A Minnesota household that lists rent holds a qualifying CRP."
                ),
                plan=_mn_renter_holds_crp,
            ),
        ),
    ),
)

ESTIMATES_BY_ID = {estimate.id: estimate for estimate in ESTIMATES}


def select_estimates(ids: Sequence[str] | None) -> tuple[UnlistedEstimate, ...]:
    if not ids:
        return ESTIMATES
    ids = tuple(dict.fromkeys(ids))
    unknown = [i for i in ids if i not in ESTIMATES_BY_ID]
    if unknown:
        raise SystemExit(
            f"Unknown estimate(s): {', '.join(unknown)}. "
            f"Registered: {', '.join(ESTIMATES_BY_ID)}"
        )
    return tuple(ESTIMATES_BY_ID[i] for i in ids)


def combined_literal_plan(
    ctx: HouseholdContext, estimates: Sequence[UnlistedEstimate]
) -> list[ReadingPlan]:
    """Combine literal readings when at least two change baseline input values.

    Some estimates only matter together. The federal SALT deduction falls back to
    the local sales tax estimate only once the withholding estimate is gone.
    """
    override = Override()
    parts = []
    for estimate in estimates:
        for reading in estimate.readings:
            if reading.kind != LITERAL:
                continue
            plans = reading.plan(ctx)
            if len(plans) > 1 or any(p.variant or p.simulation for p in plans):
                raise ValueError(
                    f"literal reading {estimate.id}/{reading.id} must be one override"
                )
            for plan in plans:
                if ctx.matches_reference(plan.override):
                    continue
                override = override.merged(plan.override)
                parts.append(f"{estimate.id}/{reading.id}")
    if len(parts) < 2:
        return []
    return [ReadingPlan(override, detail={"parts": parts})]


# ---------------------------------------------------------------------------
# One household
# ---------------------------------------------------------------------------


def build_reference_situation(scenario, engine: Engine, patch=None) -> dict:
    """The situation the reference builder simulates for ``scenario``.

    ``Scenario.to_pe_household`` passes each input under the engine's name
    (``PE_INPUT_RENAMES``) and leaves out the inputs the engine deleted
    (``PE_DROPPED_INPUTS``), as the reference builder's households do; the fix
    module's ``patch``, if any, runs on the result.
    """
    situation = scenario.to_pe_household()
    if patch is not None:
        situation = patch(copy.deepcopy(situation), scenario)
    return situation


@dataclass(frozen=True)
class HouseholdJob:
    scenario_json: str
    variables: tuple[str, ...]
    estimate_ids: tuple[str, ...]
    combined: bool = True
    tolerance: float = TOLERANCE

    @property
    def scenario_id(self) -> str:
        return json.loads(self.scenario_json)["id"]

    def checkpoint_spec(self) -> dict[str, Any]:
        """The requested work, in the same form it takes on disk."""
        return {
            "scenario_json_sha256": hashlib.sha256(
                self.scenario_json.encode()
            ).hexdigest(),
            "estimate_ids": list(self.estimate_ids),
            "combined": self.combined,
            "tolerance": self.tolerance,
            "variables": list(self.variables),
        }


def _reading_record(
    estimate_id: str,
    reading_id: str,
    kind: str,
    plan: ReadingPlan,
    noop: bool,
    outputs: dict[str, float] | None,
    localities: Sequence[str] = (),
    locality_outputs: Sequence[str] = (),
) -> dict[str, Any]:
    return {
        "estimate": estimate_id,
        "reading": reading_id,
        "kind": kind,
        "variant": plan.variant,
        "override": plan.override.as_dict(),
        "override_text": plan.override.describe(),
        "noop": noop,
        "converged": plan.converged,
        "iterations": len(plan.trace),
        "trace": plan.trace,
        "detail": plan.detail,
        "localities": list(localities),
        "locality_outputs": list(locality_outputs),
        "outputs": outputs,
    }


def sweep_household(job: HouseholdJob, engine: Engine, patch=None) -> dict[str, Any]:
    """The reference and every applicable reading for one household."""
    from policybench.scenarios import scenario_from_dict

    started = time.perf_counter()
    scenario = scenario_from_dict(json.loads(job.scenario_json))
    situation = build_reference_situation(scenario, engine, patch)
    ctx = HouseholdContext(
        scenario=scenario,
        situation=situation,
        variables=list(job.variables),
        engine=engine,
    )
    ctx.baseline = engine.simulate(copy.deepcopy(situation))
    baseline_outputs = ctx.outputs(ctx.baseline)
    scope_components = dict.fromkeys(
        engine.removed_local_components + engine.remaining_local_components
    )
    local_taxes = {
        name: float(ctx.baseline.calculate(name, ctx.year).sum())
        for name in scope_components
        if engine.has_variable(name)
    }

    def localities_on(simulation: Any) -> set[str]:
        return {
            flag for flag in engine.locality_flags if ctx.total(simulation, flag) > 0
        }

    baseline_localities = localities_on(ctx.baseline)
    nonfinite_held = []

    def moved(variable: str, value: float) -> bool:
        return output_moved(
            baseline_outputs[variable],
            value,
            binary=is_binary_output(variable),
            tolerance=job.tolerance,
        )

    def locality_only(
        plan: ReadingPlan, switched_on: Sequence[str], values: dict[str, float]
    ) -> list[str]:
        """Outputs whose move is the switched-on locality's doing alone.

        The reading is simulated again with every flag it switched on held at its
        reference value; an output that then stays put moved only through the
        locality's own rules. One that still moves (NY SNAP's utility allowance
        region reads the county directly) depends on the county itself.
        """
        if not switched_on or any(
            engine.variable_entity(f) != "household" for f in switched_on
        ):
            return []
        changed = [v for v, value in values.items() if moved(v, value)]
        if not changed:
            return []
        held = plan.override.merged(Override(household={f: False for f in switched_on}))
        held_values = ctx.outputs(ctx.simulate(held, cache=False))
        for name, value in held_values.items():
            if not is_answer(name, value):
                nonfinite_held.append(
                    {"variable": name, "value": str(value), "variant": plan.variant}
                )
        return sorted(v for v in changed if not moved(v, held_values[v]))

    estimates = [ESTIMATES_BY_ID[i] for i in job.estimate_ids]
    readings = []
    output_cache: dict[str, tuple[dict[str, float], list[str], list[str]]] = {}

    def record_reading(estimate_id: str, reading_id: str, kind: str, plan: ReadingPlan):
        noop = ctx.is_noop(plan.override)
        outputs = None
        localities: list[str] = []
        locality_outputs: list[str] = []
        # No simulation exists if the initial fixed-point input was nonfinite.
        if not noop and (plan.converged or plan.simulation is not None):
            key = plan.override.key()
            if key not in output_cache:
                simulation = plan.simulation or ctx.simulate(
                    plan.override, cache=not plan.variant
                )
                values = ctx.outputs(simulation)
                switched_on = sorted(localities_on(simulation) - baseline_localities)
                only = locality_only(plan, switched_on, values)
                output_cache[key] = (values, switched_on, only)
            outputs, localities, locality_outputs = output_cache[key]
        readings.append(
            _reading_record(
                estimate_id,
                reading_id,
                kind,
                plan,
                noop,
                outputs,
                localities,
                locality_outputs,
            )
        )

    for estimate in estimates:
        for reading in estimate.readings:
            for plan in reading.plan(ctx):
                record_reading(estimate.id, reading.id, reading.kind, plan)
    if job.combined:
        for plan in combined_literal_plan(ctx, estimates):
            record_reading(COMBINED_ESTIMATE, COMBINED_READING, LITERAL, plan)

    return {
        "scenario_id": scenario.id,
        "state": scenario.state,
        "baseline": baseline_outputs,
        "local_taxes": local_taxes,
        "nonfinite_inputs": ctx.nonfinite_inputs,
        "nonfinite_held": nonfinite_held,
        "baseline_localities": sorted(baseline_localities),
        "readings": readings,
        "simulations": 1 + ctx.simulations,
        "aggregate_local_components": list(engine.aggregate_local_components),
        "removed_local_components": list(engine.removed_local_components),
        "remaining_local_components": list(engine.remaining_local_components),
        "seconds": round(time.perf_counter() - started, 3),
    }


# ---------------------------------------------------------------------------
# Worker processes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EngineConfig:
    fix_path: str | None
    output_scope_adapter: bool = True
    county_states: tuple[str, ...] | None = None


def load_fix_module(path: str | Path):
    """Import a fix module (``reform`` and/or ``patch(situation, scenario)``)."""
    path = Path(path)
    digest = hashlib.sha1(str(path).encode()).hexdigest()[:8]
    name = f"policybench_fix_{path.stem}_{digest}"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def fix_sources(
    fix_path: Path, meta: dict, swept: dict[str, str | None]
) -> dict[str, str]:
    """What a fix module rests on outside its own folder: file names and hashes, from
    ``sources(meta, swept)`` in ``<fix>_sources.py`` beside it, or nothing where there
    is no such file. ``swept`` holds the hashes of the files the sweep has read. It
    stops a sweep whose references, exclusions, engine or files aren't the ones the fix
    is for. It runs in the parent process, so it must not load the engine.
    """
    path = fix_path.with_name(f"{fix_path.stem}_sources.py")
    if not path.exists():
        return {}
    try:
        return load_fix_module(path).sources(meta, swept)
    except (OSError, KeyError, ValueError) as error:
        raise SystemExit(f"{path.name}: {error}") from error


def compose_reform(fix_reform, adapter: bool):
    """The fix module's reform, then the output-scope adapter.

    Returns the composed Reform subclass and a dict that receives, when the system
    is built, the local entries of every scoped list as the fix leaves them. They
    are recorded before the adapter runs, and also when it is disabled.
    """
    from policyengine_core.reforms import Reform

    seen: dict[str, list[str]] = {}

    class composed(Reform):
        def apply(self):
            if fix_reform is not None:
                fix_reform.apply(self)
            # The engine can apply a reform more than once; a later pass sees the
            # lists the adapter already scoped, so keep the first observation.
            seen.setdefault(
                "listed", output_scope.all_listed_local_components(self.parameters)
            )
            if adapter:
                self.modify_parameters(output_scope.remove_local_components)

    return composed, seen


def build_engine(config: EngineConfig) -> tuple[Engine, Any]:
    from policyengine_us import CountryTaxBenefitSystem, Simulation

    fix_reform = patch = None
    if config.fix_path:
        module = load_fix_module(config.fix_path)
        fix_reform = getattr(module, "reform", None)
        patch = getattr(module, "patch", None)
    reform, seen = compose_reform(fix_reform, config.output_scope_adapter)
    system = CountryTaxBenefitSystem(reform=reform)
    listed = list(seen.get("listed", ()))
    aggregate = output_scope.listed_local_components(system.parameters)
    remaining = output_scope.all_listed_local_components(system.parameters)
    removed = [name for name in listed if name not in remaining]
    engine = Engine(
        system=system,
        simulation_class=Simulation,
        aggregate_local_components=aggregate,
        removed_local_components=removed,
        remaining_local_components=remaining,
        county_states=(
            frozenset(config.county_states)
            if config.county_states is not None
            else None
        ),
    )
    return engine, patch


_WORKER: dict[str, Any] = {}


def _init_worker(config: EngineConfig) -> None:
    engine, patch = build_engine(config)
    _WORKER["engine"] = engine
    _WORKER["patch"] = patch


def _run_job(job: HouseholdJob) -> dict[str, Any]:
    return sweep_household(job, _WORKER["engine"], _WORKER["patch"])


def _print_progress(done: int, total: int, result: dict[str, Any]) -> None:
    print(
        f"[{done}/{total}] {result['scenario_id']} {result['state']}: "
        f"{result['simulations']} simulations in {result['seconds']:.0f} s",
        file=sys.stderr,
        flush=True,
    )


def run_jobs(
    jobs: Sequence[HouseholdJob],
    config: EngineConfig,
    workers: int,
    progress: Callable[[int, int, dict[str, Any]], None] | None = _print_progress,
) -> list[dict[str, Any]]:
    """Run every job, building the system once per worker process.

    Results come back in completion order; ``evaluate`` sorts them.
    """
    results = []
    if not jobs:
        return results

    def collect(result: dict[str, Any]) -> None:
        results.append(result)
        if progress is not None:
            progress(len(results), len(jobs), result)

    if workers <= 1:
        _init_worker(config)
        for job in jobs:
            collect(_run_job(job))
        return results
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    context = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(
        max_workers=workers,
        mp_context=context,
        initializer=_init_worker,
        initargs=(config,),
    ) as pool:
        futures = [pool.submit(_run_job, job) for job in jobs]
        for future in as_completed(futures):
            collect(future.result())
    return results


# ---------------------------------------------------------------------------
# Comparison and report
# ---------------------------------------------------------------------------


def is_binary_output(variable: str) -> bool:
    from policybench.spec import metric_type_for_output

    return metric_type_for_output(variable) == "binary"


def is_answer(variable: str, value: float) -> bool:
    """Whether a calculated value can be an answer: a finite amount, or 0 or 1 for a
    flag, as the scorer has it."""
    return value in (0, 1) if is_binary_output(variable) else math.isfinite(value)


def output_moved(
    baseline: float, value: float, *, binary: bool, tolerance: float = TOLERANCE
) -> bool:
    """A flag moves when it changes; an amount when it moves past the tolerance, by
    the scorer's own rule: $1.64 to $2.64 is a dollar."""
    from policybench.analysis import within_dollars

    if not math.isfinite(baseline) or not math.isfinite(value):
        return True
    if binary:
        return baseline != value
    return not within_dollars(baseline, value, tolerance)[0]


def reproduces(reference: float, value: float, *, binary: bool) -> bool:
    if not math.isfinite(reference) or not math.isfinite(value):
        return False
    if binary:
        return reference == value
    return abs(value - reference) <= BASELINE_TOLERANCE


class AcceptedRows:
    """The combinations of answers a household's record accepts, one column of values
    for each output."""

    def __init__(self, outputs: Sequence[str], rows: Sequence[Sequence[float]]):
        import numpy as np

        table = np.array([[float(v) for v in row] for row in rows])
        self.outputs = tuple(outputs)
        # Some households have hundreds of thousands of rows and far fewer amounts.
        self._columns = {
            output: np.unique(table[:, k], return_inverse=True)
            for k, output in enumerate(self.outputs)
        }
        self._rows = len(table)

    def has(self, values: dict[str, float | None]) -> bool:
        """Whether one row has all of these answers: a flag the same, an amount
        within $1, as an answer has to be. An output given as None isn't looked at,
        and one that isn't given fits no row."""
        import numpy as np

        from policybench.analysis import exact_hits

        fits = np.ones(self._rows, dtype=bool)
        for output, (amounts, at) in self._columns.items():
            if output not in values:
                return False
            if values[output] is not None:
                fits &= exact_hits(output, amounts, float(values[output]))[at]
        return bool(fits.any())


def accepted_rows(
    run_dir: Path, sidecar: dict | None = None
) -> dict[str, AcceptedRows]:
    """Every accepted combination of each household with several, from the run's
    record. ``sidecar`` is the parsed one of the references being swept."""
    from policybench.reference_readings import run_readings

    return {
        str(entry["scenario_id"]): AcceptedRows(
            entry["outputs"], [row["values"] for row in entry["rows"]]
        )
        for entry in run_readings(run_dir, sidecar)
    }


def law_engine_values(
    meta: dict, excluded: Iterable[tuple[str, str]]
) -> dict[tuple[str, str], float]:
    """The engine's own value of each scored reference that its own run doesn't give,
    whether the reason is the question's whole dollars or another. The sweep runs on the
    household data with its cents, so it reproduces that value, and every such reference
    is held to the stricter rule that these docstrings give for the law's."""
    from policybench.reference_record import standing_corrections

    standing = standing_corrections(meta.get("revisions", []), set(excluded))
    return {
        key: float(change["engine_value"])
        for key, change in standing.items()
        if "engine_value" in change
    }


def exclusion_names_inputs(
    record: dict | None, inputs: Iterable[str], record_texts: Iterable[str] = ()
) -> bool:
    """Whether an exclusion record's ``unlisted_input`` names an estimate's input.

    A name containing an underscore can appear as a token anywhere in the
    record. A bare name such as ``county`` must be the entire field. For prose,
    match the clause before the first comma exactly against ``record_texts``.
    """
    if not record:
        return False
    text = str(record.get("unlisted_input") or "")
    if text.partition(",")[0] in record_texts:
        return True
    tokens = set(re.findall(r"[A-Za-z0-9_]+", text))
    return any(text == name or ("_" in name and name in tokens) for name in inputs)


def _acknowledgement_key(entry: dict) -> tuple[str, str, str, str]:
    return (
        entry["scenario_id"],
        entry["variable"],
        entry["estimate"],
        entry.get("reading", "*"),
    )


def _in_words(note: Any) -> bool:
    return isinstance(note, str) and any(map(str.isalpha, note))


def load_acknowledgements(path: str | Path | None) -> dict[tuple, dict]:
    """Scored moves already under review (a pending decision or ruling), by key.

    The file is ``{"acknowledged": [{"scenario_id", "variable", "estimate",
    "reading" (optional; any reading if absent), "status", "note"}]}``. An
    ``estimate`` of ``"*"`` covers every reading of the output. The note says why, in
    words.
    """
    if not path:
        return {}
    entries = json.loads(Path(path).read_text(encoding="utf-8"))["acknowledged"]
    out = {}
    for entry in entries:
        missing = {"scenario_id", "variable", "estimate", "status"} - set(entry)
        if missing:
            raise SystemExit(
                f"acknowledgement {entry} is missing {', '.join(sorted(missing))}"
            )
        if not _in_words(entry.get("note")):
            raise SystemExit(f"acknowledgement {entry} needs a note in words")
        out[_acknowledgement_key(entry)] = entry
    return out


def _acknowledgement_for(
    acknowledgements: dict[tuple, dict],
    sid: str,
    variable: str,
    estimate: str,
    reading: str,
) -> dict | None:
    for key in (
        (sid, variable, estimate, reading),
        (sid, variable, estimate, "*"),
        (sid, variable, "*", "*"),
    ):
        if key in acknowledgements:
            return acknowledgements[key]
    return None


def _estimate_inputs(
    estimate_id: str, parts: Sequence[str] = ()
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """An estimate's engine inputs and record texts (every part's, if combined)."""
    if estimate_id == COMBINED_ESTIMATE:
        estimates = [ESTIMATES_BY_ID[part.split("/")[0]] for part in parts]
    else:
        estimates = [ESTIMATES_BY_ID[estimate_id]]
    inputs = tuple(name for e in estimates for name in e.engine_inputs)
    record_texts = tuple(text for e in estimates for text in e.record_texts)
    return inputs, record_texts


@dataclass
class SweepReport:
    baseline: pd.DataFrame
    moves: pd.DataFrame
    readings: pd.DataFrame
    values: pd.DataFrame
    summary: dict[str, Any]


BASELINE_COLUMNS = [
    "scenario_id",
    "state",
    "variable",
    "reference",
    "baseline",
    "reproduces",
    "scored",
    "excluded_reason",
]
MOVE_COLUMNS = [
    "scenario_id",
    "state",
    "variable",
    "estimate",
    "reading",
    "kind",
    "variant",
    "reference",
    "baseline",
    "value",
    "delta",
    "status",
    "scored",
    "excluded_reason",
    "exclusion_names_input",
    "acknowledged_status",
    "localities",
    "override",
]


def _nonfinite_detail(value: Any, path: str = "") -> Iterable[tuple[str, float]]:
    """Yield invalid amounts with their keys and list indices in a detail or trace."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _nonfinite_detail(item, f"{path}.{key}" if path else key)
    elif isinstance(value, list | tuple):
        for index, item in enumerate(value):
            yield from _nonfinite_detail(item, f"{path}.{index}")
    elif isinstance(value, Real) and not math.isfinite(value):
        yield path, value


def _nonfinite_values(result: dict[str, Any]) -> Iterable[dict[str, str]]:
    """Invalid calculations, including those in a restored household. A flag that is
    neither 0 nor 1 is one of them, and so is an output that a reading lacks."""
    for entry in result.get("nonfinite_inputs", ()):
        yield {"source": "input", **entry}
    for entry in result.get("nonfinite_held", ()):
        yield {"source": "held_flags", **entry}
    for source, values in (
        ("baseline", result["baseline"]),
        ("scope", result["local_taxes"]),
    ):
        for name, value in values.items():
            if not is_answer(name, value):
                yield {"source": source, "variable": name, "value": str(value)}
    for reading in result["readings"]:
        context = {k: reading[k] for k in ("estimate", "reading", "variant")}
        # The fixed-point diagnostic below owns the payment and each implied amount.
        for path, value in _nonfinite_detail(reading["detail"]):
            if path == "paid":
                continue
            yield {"source": "detail", "variable": path, "value": str(value), **context}
        for index, step in enumerate(reading["trace"]):
            for path, value in _nonfinite_detail(step):
                if path == "implied":
                    continue
                yield {
                    "source": "trace",
                    "variable": f"{index}.{path}",
                    "value": str(value),
                    **context,
                }
        outputs = reading["outputs"] or {}
        invalid = {k: str(v) for k, v in outputs.items() if not is_answer(k, v)}
        # A reading that changes nothing isn't simulated. Nor is one whose first payment
        # isn't a number, which the convergence gate reports.
        if outputs or (reading["converged"] and not reading["noop"]):
            lacks = result["baseline"].keys() - outputs.keys()
            invalid |= dict.fromkeys(sorted(lacks), "missing")
        for name, value in invalid.items():
            yield {"source": "reading", "variable": name, "value": value, **context}
        if "paid" in reading["detail"]:
            payment = reading["detail"]["paid"]
            for amount in [payment, *(step["implied"] for step in reading["trace"])]:
                if not math.isfinite(amount):
                    yield {
                        "source": "fixed_point",
                        "variable": "state_withheld_income_tax",
                        "value": str(amount),
                        **context,
                    }


def evaluate(
    results: Sequence[dict[str, Any]],
    reference: pd.Series,
    exclusions: dict[tuple[str, str], dict],
    acknowledgements: dict[tuple, dict] | None = None,
    tolerance: float = TOLERANCE,
    engine_values: dict[tuple[str, str], float] | None = None,
    accepted: dict[str, AcceptedRows] | None = None,
) -> SweepReport:
    """Compare every reading with the reference as recomputed, and that with the CSV.

    ``reference`` is the published values indexed by (scenario_id, variable). A move
    is measured against the recomputed reference (the swept system's own baseline),
    so it shows what the reading alone does.

    ``engine_values`` holds the engine's own value of each reference a ruling took
    from the law or from anywhere else, which are treated alike here; the swept system
    has to reproduce that one. ``accepted`` holds the combinations of
    answers accepted for each household with several.

    Under one reading, each scored output of a household is in one of four cases:

    - It didn't move, or only within the tolerance: its answer is the reading's, or
      the scored one where that is the law's.
    - It moved, and the scored amount is the engine's: its answer is the reading's.
    - It moved, and the scored amount is the law's. Any change of the engine's amount
      is a move then, because nobody has worked out what the law gives there. Until
      the move is acknowledged, no list clears anything the reading moves.
    - It moved and is acknowledged, with a note in words: it is dealt with by itself.

    A move of the engine's amount is ``accepted`` when one accepted combination has
    the answers of the first two cases together, by the scorer's own rule, and every
    other scored output, which accepts one answer, still gets that one. So an
    output that didn't move is always compared, acknowledged or not. So is one that a
    locality flag moved, though its own move of the engine's amount is
    ``prompt_rules_out``. What nothing clears is ``scored``, and ``--strict`` fails.
    """
    import pandas as pd

    from policybench.analysis import exact_hits

    acknowledgements = acknowledgements or {}
    engine_values = engine_values or {}
    accepted = accepted or {}
    baseline_rows = []
    move_rows = []
    reading_rows = []
    value_rows = []
    for result in sorted(results, key=lambda r: r["scenario_id"]):
        sid = result["scenario_id"]
        for variable, value in sorted(result["baseline"].items()):
            key = (sid, variable)
            record = exclusions.get(key)
            published = float(reference[key])
            binary = is_binary_output(variable)
            baseline_rows.append(
                {
                    "scenario_id": sid,
                    "state": result["state"],
                    "variable": variable,
                    "reference": published,
                    "baseline": value,
                    "reproduces": reproduces(
                        engine_values.get(key, published), value, binary=binary
                    ),
                    "scored": record is None,
                    "excluded_reason": record["reason_code"] if record else "",
                }
            )
        for reading in result["readings"]:
            moved_here = 0
            parts = reading["detail"].get("parts", ())
            inputs, record_texts = _estimate_inputs(reading["estimate"], parts)
            outputs = reading["outputs"]
            if outputs:
                rows = accepted.get(sid)
                compared = outputs.keys() & result["baseline"].keys()
                law = {v for v in compared if (sid, v) in engine_values}
                moved, acks = set(), {}
                for variable in compared:
                    value, base = outputs[variable], result["baseline"][variable]
                    binary = is_binary_output(variable)
                    if variable in law:
                        stayed = value == base
                    else:
                        stayed = not output_moved(
                            base, value, binary=binary, tolerance=tolerance
                        )
                    if stayed:
                        continue
                    moved.add(variable)
                    ack = _acknowledgement_for(
                        acknowledgements,
                        sid,
                        variable,
                        reading["estimate"],
                        reading["reading"],
                    )
                    if ack is not None and _in_words(ack.get("note")):
                        acks[variable] = ack
                answers = {v: outputs[v] for v in compared}
                answers |= {v: float(reference[sid, v]) for v in law}
                answers |= dict.fromkeys(acks)
                one_row = (
                    rows is not None
                    and compared == result["baseline"].keys()
                    and not (law & moved) - acks.keys()
                    and rows.has(answers)
                    and all(
                        exact_hits(v, [float(reference[sid, v])], answers[v])[0]
                        for v in compared - acks.keys() - set(rows.outputs)
                        if (sid, v) not in exclusions
                    )
                )
                for variable, value in sorted(outputs.items()):
                    if variable not in result["baseline"]:
                        # The coverage gate reports the missing comparison.
                        continue
                    base = result["baseline"][variable]
                    value_rows.append(
                        {
                            "scenario_id": sid,
                            "variable": variable,
                            "estimate": reading["estimate"],
                            "reading": reading["reading"],
                            "variant": reading["variant"],
                            "baseline": base,
                            "value": value,
                        }
                    )
                    if not is_answer(variable, base) or not is_answer(variable, value):
                        # A failed calculation provides no measurable change.
                        continue
                    if variable not in moved:
                        continue
                    moved_here += 1
                    key = (sid, variable)
                    record = exclusions.get(key)
                    names_input = exclusion_names_inputs(record, inputs, record_texts)
                    ack = acks.get(variable)
                    if record is not None:
                        status = (
                            "excluded_same_input"
                            if names_input
                            else "excluded_other_reason"
                        )
                    elif (
                        variable in reading.get("locality_outputs", ())
                        and variable not in law
                    ):
                        status = "prompt_rules_out"
                    elif ack is not None:
                        status = "acknowledged"
                    elif one_row and variable in rows.outputs:
                        status = "accepted"
                    else:
                        status = "scored"
                    move_rows.append(
                        {
                            "scenario_id": sid,
                            "state": result["state"],
                            "variable": variable,
                            "estimate": reading["estimate"],
                            "reading": reading["reading"],
                            "kind": reading["kind"],
                            "variant": reading["variant"],
                            "reference": float(reference[key]),
                            "baseline": base,
                            "value": value,
                            "delta": value - base,
                            "status": status,
                            "scored": record is None,
                            "excluded_reason": record["reason_code"] if record else "",
                            "exclusion_names_input": names_input,
                            "acknowledged_status": ack["status"] if ack else "",
                            "localities": ";".join(reading["localities"]),
                            "override": reading["override_text"],
                        }
                    )
            reading_rows.append(
                {
                    "scenario_id": sid,
                    "state": result["state"],
                    "estimate": reading["estimate"],
                    "reading": reading["reading"],
                    "kind": reading["kind"],
                    "variant": reading["variant"],
                    "noop": reading["noop"],
                    "has_outputs": bool(outputs),
                    "converged": reading["converged"],
                    "iterations": reading["iterations"],
                    "outputs_moved": moved_here,
                    "localities": ";".join(reading["localities"]),
                    "override": reading["override_text"],
                    "detail": json.dumps(_json_safe(reading["detail"]), sort_keys=True),
                }
            )

    baseline = pd.DataFrame(baseline_rows, columns=BASELINE_COLUMNS)
    moves = pd.DataFrame(move_rows, columns=MOVE_COLUMNS)
    readings = pd.DataFrame(reading_rows)
    values = pd.DataFrame(value_rows)
    summary = summarize(results, baseline, moves, readings)
    return SweepReport(baseline, moves, readings, values, summary)


def summarize(
    results: Sequence[dict[str, Any]],
    baseline: pd.DataFrame,
    moves: pd.DataFrame,
    readings: pd.DataFrame,
) -> dict[str, Any]:

    mismatched = baseline.loc[~baseline["reproduces"] & baseline["scored"]]
    scope = []
    scope_details = []
    for result in results:
        amounts = result["local_taxes"]
        components = (
            result["removed_local_components"] + result["remaining_local_components"]
        )
        failed = False
        for name in sorted(set(components).union(amounts)):
            amount = amounts.get(name)
            if amount == 0:
                continue
            scope_details.append(
                {
                    "scenario_id": result["scenario_id"],
                    "component": name,
                    "amount": amount,
                }
            )
            if amount is None or not math.isfinite(amount) or abs(amount) > 0.005:
                failed = True
        if failed:
            scope.append({"scenario_id": result["scenario_id"], "local_taxes": amounts})
    unconverged = readings[~readings["converged"]] if not readings.empty else readings
    per_reading = []
    if not readings.empty:
        grouped = readings.groupby(["estimate", "reading", "kind"], sort=True)
        for (estimate, reading, kind), frame in grouped:
            active = frame[frame["has_outputs"]]
            these = moves[
                (moves["estimate"] == estimate) & (moves["reading"] == reading)
            ]
            per_reading.append(
                {
                    "estimate": estimate,
                    "reading": reading,
                    "kind": kind,
                    "households_planned": int(frame["scenario_id"].nunique()),
                    "households_changed": int(active["scenario_id"].nunique()),
                    "simulated_variants": int(len(active)),
                    "outputs_moved": int(
                        these[["scenario_id", "variable"]].drop_duplicates().shape[0]
                    ),
                    "scored_outputs_moved": int(
                        these[these["status"] == "scored"][["scenario_id", "variable"]]
                        .drop_duplicates()
                        .shape[0]
                    ),
                }
            )
    by_output = []
    if not moves.empty:
        for (sid, variable), frame in moves.groupby(
            ["scenario_id", "variable"], sort=True
        ):
            by_output.append(
                {
                    "scenario_id": sid,
                    "variable": variable,
                    "status": _strongest_status(frame["status"]),
                    "excluded_reason": frame["excluded_reason"].iloc[0],
                    "estimates": sorted(set(frame["estimate"])),
                    "localities": sorted(
                        {
                            flag
                            for text in frame["localities"].fillna("")
                            for flag in str(text).split(";")
                            if flag
                        }
                    ),
                    "readings": sorted(set(frame["estimate"] + "/" + frame["reading"])),
                    "reference": float(frame["reference"].iloc[0]),
                    "baseline": float(frame["baseline"].iloc[0]),
                    "min_value": float(frame["value"].min()),
                    "max_value": float(frame["value"].max()),
                }
            )
    return {
        "outputs": int(len(baseline)),
        "scored_outputs": int(baseline["scored"].sum()) if len(baseline) else 0,
        "households": int(len(results)),
        "simulations": int(sum(r["simulations"] for r in results)),
        "baseline_scored_mismatches": mismatched[
            ["scenario_id", "variable", "reference", "baseline"]
        ].to_dict("records"),
        "baseline_excluded_mismatches": int(
            (~baseline["reproduces"] & ~baseline["scored"]).sum()
        )
        if len(baseline)
        else 0,
        "scope_violations": scope,
        "scope_details": scope_details,
        "nonfinite_values": [
            {"scenario_id": result["scenario_id"], **entry}
            for result in results
            for entry in _nonfinite_values(result)
        ],
        "fixed_points": sum(
            "paid" in reading["detail"]
            for result in results
            for reading in result["readings"]
        ),
        "unconverged": unconverged[["scenario_id", "estimate", "reading"]].to_dict(
            "records"
        )
        if len(unconverged)
        else [],
        "per_reading": per_reading,
        "moved_outputs": by_output,
        "counts": {
            status: sum(1 for o in by_output if o["status"] == status)
            for status in _STATUS_ORDER
        },
    }


# Strongest first: an output's status is the strongest of its moves. A move is
# scored unless the output is excluded or ``evaluate`` clears it.
_STATUS_ORDER = (
    "scored",
    "acknowledged",
    "accepted",
    "prompt_rules_out",
    "excluded_other_reason",
    "excluded_same_input",
)


def _strongest_status(statuses: Iterable[str]) -> str:
    present = set(statuses)
    for status in _STATUS_ORDER:
        if status in present:
            return status
    return ""


def _exact(value: float) -> str:
    """The shortest text that reads back as ``value`` (1, not 1.0; 129.0444)."""
    text = f"{value:g}"
    return text if float(text) == value else repr(value)


def render_markdown(summary: dict[str, Any], moves: pd.DataFrame) -> str:
    meta = summary["run"]
    matching = summary["baseline_scored_matching"]
    mismatched = len(summary["baseline_scored_mismatches"])
    missing = len(summary["baseline_scored_missing"])
    reproduction = "yes" if matching else "none expected"
    if mismatched or missing:
        reproduction = "NO"
    coverage = "yes" if summary["outputs"] else "none expected"
    if summary["reference_rows_not_recomputed"] or any(
        v["source"] == "baseline" for v in summary["nonfinite_values"]
    ):
        coverage = "NO"
    convergence = "yes" if summary["fixed_points"] else "none attempted"
    if summary["unconverged"]:
        convergence = "NO"
    removed = ", ".join(meta["removed_local_components"]) or "none"
    remaining = ", ".join(meta["remaining_local_components"]) or "none"
    scope = "no local components listed or removed"
    if meta["removed_local_components"] or meta["remaining_local_components"]:
        scope = "zero in every household"
        if summary["scope_details"]:
            scope = "see amounts below"
        if summary["scope_violations"]:
            scope = "FAILED"
    selected = ", ".join(e["id"] for e in summary["estimates"])
    scenarios = ", ".join(meta["scenario_ids"] or []) or "all"
    states = meta["county_states"]

    def work(prefix):
        households = meta[f"{prefix}_households"]
        simulations = meta[f"{prefix}_simulations"]
        return (
            f"{households} household{'s' if households != 1 else ''}, "
            f"{simulations} simulation{'s' if simulations != 1 else ''}"
        )

    lines = [
        "# Unlisted-input sweep",
        "",
        f"- Engine: policyengine-us {meta['policyengine_us']} "
        f"(policyengine-core {meta['policyengine_core']})",
        f"- Swept system: `{meta['fix_id']}`"
        + (" + `policybench_output_scope`" if meta["output_scope_adapter"] else ""),
        f"- Manifest: {meta['scenarios']}",
        f"- Selected scenarios: {scenarios}",
        f"- Selected estimates: {selected}",
        f"- County filter: {states if states == 'all' else ', '.join(states)}",
        f"- Combined literal reading enabled: {meta['combined_literal_reading']}",
        f"- Baseline rows returned: {summary['outputs']} "
        f"({summary['scored_outputs']} scored)",
        f"- This invocation: {work('fresh')} ({meta['seconds']:.1f} s elapsed, "
        f"worker limit {meta['workers']})",
        f"- Restored from checkpoints: {work('restored')}",
        f"- Movement threshold: more than ${_exact(meta['tolerance'])} for amounts, "
        "any change for flags and for references that aren't from the engine's own run",
        "",
        "## Gates",
        "",
        f"- Baseline reproduces every scored reference: {reproduction} "
        f"({matching} matching, {mismatched} mismatched, {missing} missing)",
        f"- Every reference row recomputed: {coverage} (within the selection, "
        "including restored results)",
        f"- Nonfinite values: {len(summary['nonfinite_values']) or 'none'} "
        "(a flag other than 0 or 1 counts as one, and so does an output that a "
        "reading lacks)",
        f"- Fixed points converged: {convergence}",
        "- Baseline amounts of local entries removed from or remaining in "
        f"the scoped state lists: {scope} (tolerance $0.005)",
        f"  - Removed by the adapter: {removed}",
        f"  - Still listed: {remaining}",
    ]
    for entry in summary["scope_details"]:
        amount = entry["amount"] if entry["amount"] is not None else "missing"
        lines.append(f"  - {entry['scenario_id']} {entry['component']} = {amount}")
    lines += [
        f"- Scored outputs that move without an acknowledgement or a "
        f"prompt exception: {summary['counts']['scored']}",
        f"- Scored outputs that move only to an accepted answer: "
        f"{summary['counts']['accepted']}",
        f"- Status prompt_rules_out: {summary['counts']['prompt_rules_out']} outputs",
        f"- Strict mode: {meta['strict']}",
        f"- Baseline mismatch allowed: {meta['allow_baseline_mismatch']}",
        f"- Exit code: {summary['exit_code']}",
        "",
        "## Readings",
        "",
        "| Estimate | Reading | Kind | Households with results | "
        "Variants with results | Outputs moved | Status scored |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for row in summary["per_reading"]:
        lines.append(
            f"| {row['estimate']} | {row['reading']} | {row['kind']} | "
            f"{row['households_changed']} | {row['simulated_variants']} | "
            f"{row['outputs_moved']} | {row['scored_outputs_moved']} |"
        )
    lines += ["", "## Outputs that move", ""]
    if not summary["moved_outputs"]:
        lines.append("No moves observed in the available finite comparisons.")
    else:
        lines += [
            "| Output | Strongest status | Published | Recomputed | "
            "Range of moved values | Readings that moved the output |",
            "|---|---|---:|---:|---|---|",
        ]
        for row in summary["moved_outputs"]:
            status = row["status"]
            if row["excluded_reason"]:
                status += f" ({row['excluded_reason']})"
            elif row["status"] == "prompt_rules_out":
                status += f" ({', '.join(row['localities'])})"
            lines.append(
                f"| {row['scenario_id']} {row['variable']} | {status} | "
                f"{row['reference']:,.2f} | {row['baseline']:,.2f} | "
                f"{row['min_value']:,.2f} to "
                f"{row['max_value']:,.2f} | {', '.join(row['readings'])} |"
            )
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Command
# ---------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _package_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "not installed"


def assemble_fix_dir(fix: Path, support: Sequence[Path], destination: Path) -> Path:
    """Copy the fix module's directory and support files into ``destination``.

    Fix modules load their parts and data files from their own directory
    (``Path(__file__).with_name``); the 2026-09-28 sales tax convention reads
    ``r19_irs_sales_tax_2025.json``, which lives in the 2026-09-22 directory.
    """
    destination.mkdir(parents=True, exist_ok=True)
    for path in sorted(fix.parent.iterdir()):
        if path.is_file() and path.suffix in {".py", ".json"}:
            shutil.copy2(path, destination / path.name)
    for path in support:
        shutil.copy2(path, destination / path.name)
    return destination / fix.name


@functools.lru_cache(maxsize=1)
def _county_states() -> dict[str, int]:
    """How many counties the installed engine's County enum has per state.

    Read from the enum's source with a pattern, so the parent process, which only
    orders the jobs, never imports policyengine_us (about 1 GB). Each worker
    enumerates the counties from its own system (``Engine.counties``).
    """
    spec = importlib.util.find_spec("policyengine_us")
    if spec is None or not spec.submodule_search_locations:
        return {}
    root = Path(next(iter(spec.submodule_search_locations)))
    path = root / "variables/household/demographic/geographic/county/county_enum.py"
    if not path.exists():  # pragma: no cover - the engine moved the enum
        return {}
    counts: dict[str, int] = {}
    for match in re.finditer(r'= "[^"\n]*, ([A-Z]{2})"', path.read_text("utf-8")):
        counts[match.group(1)] = counts.get(match.group(1), 0) + 1
    return counts


def _county_count(state: str) -> int:
    return _county_states().get(state, 0)


def build_jobs(
    scenarios: pd.DataFrame,
    reference: pd.Series,
    programs: Sequence[str],
    estimates: Sequence[UnlistedEstimate],
    county_states: frozenset[str] | None,
    combined: bool = True,
    tolerance: float = TOLERANCE,
) -> list[HouseholdJob]:
    """One job per household, longest first so the pool's tail is short."""
    from policybench.scenarios import scenario_from_dict
    from policybench.spec import expand_programs_for_scenario

    estimate_ids = tuple(e.id for e in estimates)
    jobs = []
    for _, row in scenarios.iterrows():
        scenario = scenario_from_dict(json.loads(row["scenario_json"]))
        variables = tuple(
            v
            for v in expand_programs_for_scenario(list(programs), scenario)
            if (scenario.id, v) in reference.index
        )
        cost = 1
        if "county" in estimate_ids and (
            county_states is None or scenario.state in county_states
        ):
            cost += _county_count(scenario.state)
        jobs.append(
            (
                cost,
                scenario.id,
                HouseholdJob(
                    row["scenario_json"], variables, estimate_ids, combined, tolerance
                ),
            )
        )
    jobs.sort(key=lambda item: (-item[0], item[1]))
    return [job for _, _, job in jobs]


def _folder_sha256(folder: Path) -> str:
    """Hash package paths, file contents and both the text and targets of links."""
    digest = hashlib.sha256()
    active: set[Path] = set()

    def visit(path: Path, relative: Path) -> None:
        if path.is_symlink():
            digest.update(b"link\0" + os.fsencode(relative) + b"\0")
            digest.update(os.fsencode(os.readlink(path)) + b"\0")
            try:
                path = Path(os.path.realpath(path, strict=True))
            except (FileNotFoundError, NotADirectoryError):
                digest.update(b"missing\0")
                return
            except OSError as exc:
                if exc.errno != errno.ELOOP:
                    raise
                digest.update(b"cycle\0")
                return
        mode = os.stat(path).st_mode
        if stat.S_ISDIR(mode):
            # Only ancestors are cycles. Walk a shared target under each alias.
            if path in active:
                digest.update(b"cycle\0")
                return
            active.add(path)
            for child in sorted(path.iterdir()):
                if child.name != "__pycache__":
                    visit(child, relative / child.name)
            active.remove(path)
        elif stat.S_ISREG(mode):
            digest.update(b"file\0" + os.fsencode(relative) + b"\0")
            digest.update(_sha256(path).encode())
        else:
            digest.update(b"special\0" + os.fsencode(relative) + b"\0")

    # The package folder itself may be a link (an editable or linked install).
    visit(folder.resolve(strict=True), Path())
    return digest.hexdigest()


def _package_sha256(name: str = "policybench") -> str:
    """Identify the installed code and data without importing the engine."""
    spec = importlib.util.find_spec(name)
    if spec is None or len(spec.submodule_search_locations or ()) != 1:
        raise SystemExit(f"Cannot identify a single package folder for {name}")
    (folder,) = spec.submodule_search_locations
    return _folder_sha256(Path(folder))


def _package_digests() -> dict[str, str]:
    return {
        f"{name}_sha256": _package_sha256(name)
        for name in ("policybench", "policyengine_us", "policyengine_core")
    }


_LOADED_PACKAGE_DIGESTS: dict[str, str] | None = None


def _check_loaded_packages(current: dict[str, str]) -> None:
    """Imported modules can outlive a sweep, including serial engine runs."""
    global _LOADED_PACKAGE_DIGESTS
    if _LOADED_PACKAGE_DIGESTS is None:
        _LOADED_PACKAGE_DIGESTS = current.copy()
        return
    if not _LOADED_PACKAGE_DIGESTS:
        raise SystemExit(
            "Package verification failed during a previous sweep. "
            "Run the sweep in a fresh process."
        )
    changed = [
        key.removesuffix("_sha256")
        for key, digest in current.items()
        if _LOADED_PACKAGE_DIGESTS[key] != digest
    ]
    if changed:
        raise SystemExit(
            f"Packages changed since the first sweep in this process: "
            f"{', '.join(changed)}. Run the sweep in a fresh process."
        )


def _package_change_error(initial: dict[str, str]) -> str | None:
    """A worker can load different files from the ones the parent fingerprinted."""
    try:
        final = _package_digests()
    except (OSError, SystemExit) as exc:
        return f"Could not verify packages after the sweep: {exc}"
    changed = [
        key.removesuffix("_sha256")
        for key, digest in initial.items()
        if final[key] != digest
    ]
    if changed:
        return f"Packages changed during the sweep: {', '.join(changed)}"
    return None


def _reject_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON number: {value}")


def _parse_finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        _reject_constant(text)
    return value


def _parse_finite_int(text: str) -> int:
    value = int(text)
    try:
        float(value)
    except OverflowError:
        _reject_constant(text)
    return value


def _result_sha256(result: dict[str, Any]) -> str:
    """The same before a result is saved and after it is read again."""
    text = json.dumps(result, default=_json_default, allow_nan=False, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


class Checkpoint:
    """Each finished household's result, saved as it arrives, for ``--resume``.

    A directory can hold households from several runs, so each file carries the
    fingerprint of the run and the spec of the job that produced it, and a resume
    reuses only the files whose both match. It also has the result's own sha256, so a
    household that lost a reading or an amount since is simulated again.
    ``_fingerprint.json`` records the latest run for inspection; nothing reads it back.
    """

    def __init__(
        self, folder: Path, fingerprint: dict[str, Any], jobs: Sequence[HouseholdJob]
    ):
        self.folder = folder
        self.fingerprint = fingerprint
        self.jobs = {job.scenario_id: job.checkpoint_spec() for job in jobs}
        self.folder.mkdir(parents=True, exist_ok=True)
        self._write("_fingerprint", fingerprint)

    def _metadata(self, sid: str) -> dict[str, Any]:
        return {"fingerprint": self.fingerprint, "job": self.jobs[sid]}

    def _write(self, name: str, data: dict[str, Any]) -> None:
        target = self.folder / f"{name}.json"
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(data, default=_json_default, allow_nan=False), "utf-8"
        )
        os.replace(tmp, target)

    def save(self, result: dict[str, Any], *, error: str | None = None) -> None:
        sid = result["scenario_id"]
        saved = self._metadata(sid)
        # Keep diagnostics for failed calculations without reusing them as jobs.
        if error:
            saved["error"] = error
        if invalid := list(_nonfinite_values(result)):
            saved["nonfinite_values"] = invalid
        elif not error:
            saved |= {"result_sha256": _result_sha256(result), "result": result}
        self._write(sid, saved)

    def _has_every_reading(self, sid: str, result: dict[str, Any]) -> bool:
        """Whether a result has each reading that the job asks of every household."""
        given = {(r["estimate"], r["reading"]) for r in result["readings"]}
        return all(
            (estimate, reading.id) in given
            for estimate in self.jobs[sid]["estimate_ids"]
            for reading in ESTIMATES_BY_ID[estimate].readings
            if reading.always
        )

    def load(self) -> dict[str, dict[str, Any]]:
        done = {}
        for sid in self.jobs:
            path = self.folder / f"{sid}.json"
            try:
                saved = json.loads(
                    path.read_text("utf-8"),
                    parse_constant=_reject_constant,
                    parse_float=_parse_finite_float,
                    parse_int=_parse_finite_int,
                )
            except (FileNotFoundError, ValueError):
                continue
            if not isinstance(saved, dict):
                continue
            result, digest = saved.pop("result", None), saved.pop("result_sha256", None)
            if (
                saved == self._metadata(sid)
                and isinstance(result, dict)
                and result.get("scenario_id") == sid
                and digest == _result_sha256(result)
                and self._has_every_reading(sid, result)
                and not any(_nonfinite_values(result))
            ):
                done[sid] = result
        return done


def _resolve(run_dir: Path, explicit: str | None, name: str) -> Path:
    return Path(explicit) if explicit else run_dir / name


# BytesIO has no filename for pandas to inspect. Match compound suffixes first.
_CSV_COMPRESSION = {
    ".tar.gz": "tar",
    ".tar.bz2": "tar",
    ".tar.xz": "tar",
    ".tar": "tar",
    ".gz": "gzip",
    ".bz2": "bz2",
    ".zip": "zip",
    ".xz": "xz",
    ".zst": "zstd",
}


def _csv_compression(path: Path) -> str | None:
    name = path.name.lower()
    for suffix, method in _CSV_COMPRESSION.items():
        if name.endswith(suffix):
            return method
    return None


def _load_inputs(
    scenarios_path: Path, reference_path: Path
) -> tuple[pd.DataFrame, pd.Series, dict[str, str]]:
    """Hash the bytes we parse and validate all identities before filtering."""

    manifest_bytes = scenarios_path.read_bytes()
    reference_bytes = reference_path.read_bytes()
    digests = {
        "scenarios_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "reference_sha256": hashlib.sha256(reference_bytes).hexdigest(),
    }
    scenarios = read_csv(
        io.BytesIO(manifest_bytes),
        compression=_csv_compression(scenarios_path),
        dtype={"scenario_id": str},
    )
    reference = read_csv(
        io.BytesIO(reference_bytes),
        compression=_csv_compression(reference_path),
        dtype={"scenario_id": str, "variable": str},
    )
    for path, rows, keys in (
        (scenarios_path, scenarios, ["scenario_id"]),
        (reference_path, reference, ["scenario_id", "variable"]),
    ):
        for key in keys:
            if key not in rows or rows[key].fillna("").str.strip().eq("").any():
                raise SystemExit(f"Missing {key} in {path}")
        duplicates = rows.duplicated(keys)
        if duplicates.any():
            key = tuple(rows.loc[duplicates, keys].iloc[0])
            raise SystemExit(f"Duplicate {', '.join(keys)} in {path}: {key}")

    if scenarios["scenario_json"].isna().any():
        raise SystemExit(f"Missing scenario_json in {scenarios_path}")
    scenarios["data"] = scenarios["scenario_json"].map(json.loads)
    for sid, data in zip(scenarios["scenario_id"], scenarios["data"]):
        if sid != data.get("id"):
            raise SystemExit(
                f"Scenario manifest row id mismatch: expected {sid}, "
                f"found {data.get('id')} in scenario_json."
            )
    return scenarios, reference.set_index(["scenario_id", "variable"])["value"], digests


def _tolerance(raw: str | float) -> float:
    value = float(raw)
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError("tolerance must be finite and nonnegative")
    return value


def run(args) -> int:
    """The ``unlisted-input-sweep`` command. Returns the process exit code."""
    global _LOADED_PACKAGE_DIGESTS
    try:
        args.tolerance = _tolerance(args.tolerance)
    except (argparse.ArgumentTypeError, TypeError, ValueError) as exc:
        raise SystemExit(f"Invalid --tolerance: {exc}") from exc
    started = time.perf_counter()
    run_dir = Path(args.run_dir)
    scenarios_path = _resolve(run_dir, args.scenarios, "scenarios.csv")
    reference_path = _resolve(run_dir, args.reference, "reference_outputs.csv")
    meta_path = Path(f"{reference_path}.meta.json")
    exclusions_path = _resolve(run_dir, args.exclusions, "reference_exclusions.json")
    for path in (scenarios_path, reference_path, meta_path):
        if not path.exists():
            raise SystemExit(f"Missing {path}")

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    programs = meta["programs"]
    accepted = accepted_rows(reference_path.parent, meta)
    scenarios, reference, input_digests = _load_inputs(scenarios_path, reference_path)
    exclusions = {}
    exclusions_digest = None
    if exclusions_path.exists():
        exclusions_bytes = exclusions_path.read_bytes()
        exclusions_digest = hashlib.sha256(exclusions_bytes).hexdigest()
        for record in json.loads(exclusions_bytes)["exclusions"]:
            exclusions[(record["scenario_id"], record["variable"])] = record
    acknowledgements = load_acknowledgements(args.acknowledged)
    county_states = None
    if args.county_states not in (None, "all"):
        county_states = frozenset(
            s.strip().upper() for s in args.county_states.split(",")
        )
        if "" in county_states:
            raise SystemExit("--county-states requires a nonempty state code or 'all'")
        unknown = county_states - {data["state"] for data in scenarios["data"]}
        if unknown:
            raise SystemExit(f"Unknown --county-states: {', '.join(sorted(unknown))}")
    if args.scenario:
        unknown = set(args.scenario) - set(scenarios["scenario_id"])
        if unknown:
            raise SystemExit(f"Unknown scenario ids: {', '.join(sorted(unknown))}")
        scenarios = scenarios[scenarios["scenario_id"].isin(args.scenario)]
    if (scenarios["country"] != "us").any():
        raise SystemExit("The unlisted-input sweep covers US scenarios only")
    scope_year = int(output_scope.SCOPE_INSTANT[:4])
    years = {int(data.get("year", scope_year)) for data in scenarios["data"]}
    if years != {scope_year}:
        raise SystemExit(
            f"Scenario years {sorted(years)}: the output-scope adapter rewrites the "
            f"{scope_year} lists only"
        )

    estimates = select_estimates(args.estimate)
    package_digests = _package_digests()
    _check_loaded_packages(package_digests)
    jobs = build_jobs(
        scenarios,
        reference,
        programs,
        estimates,
        county_states,
        combined=not args.no_combined,
        tolerance=args.tolerance,
    )
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fix = Path(args.fix) if args.fix else None
    support = [Path(p) for p in args.fix_support or []]
    workers = args.workers or DEFAULT_WORKERS
    with tempfile.TemporaryDirectory(prefix="unlisted_input_sweep_fix_") as tmp:
        fix_files = {}
        rests_on = {}
        fix_path = None
        if fix is not None:
            fix_path = assemble_fix_dir(fix, support, Path(tmp))
            fix_files = {
                p.name: _sha256(p) for p in sorted(Path(tmp).iterdir()) if p.is_file()
            }
            swept = {**input_digests, "exclusions_sha256": exclusions_digest}
            rests_on = fix_sources(fix_path, meta, swept)
        config = EngineConfig(
            fix_path=str(fix_path) if fix_path else None,
            output_scope_adapter=not args.no_output_scope_adapter,
            county_states=tuple(sorted(county_states)) if county_states else None,
        )
        checkpoint = Checkpoint(
            out_dir / "households",
            {
                "policyengine_us": _package_version("policyengine-us"),
                "policyengine_core": _package_version("policyengine-core"),
                **package_digests,
                **input_digests,
                "fix": fix.name if fix else None,
                "fix_files_sha256": fix_files,
                "fix_sources_sha256": rests_on,
                "output_scope_adapter": not args.no_output_scope_adapter,
                "estimates": [e.id for e in estimates],
                "county_states": sorted(county_states) if county_states else "all",
                "combined": not args.no_combined,
                "tolerance": args.tolerance,
            },
            jobs,
        )
        done = checkpoint.load() if args.resume else {}
        todo = [job for job in jobs if job.scenario_id not in done]
        worker_limit = min(max(1, workers), len(todo))
        print(
            f"policyengine-us {_package_version('policyengine-us')}; "
            f"households to simulate: {len(todo)}, restored: {len(done)}; "
            f"estimates selected: {len(estimates)}; worker limit: {worker_limit}",
            flush=True,
        )

        fresh = []

        def progress(count: int, total: int, result: dict[str, Any]) -> None:
            checkpoint.save(result)
            fresh.append(result)
            _print_progress(count, total, result)

        try:
            run_jobs(todo, config, workers, progress)
        finally:
            # Also check partial work if a worker failed after some saves.
            if error := _package_change_error(package_digests):
                # Restoring the files cannot undo imports made during this sweep.
                _LOADED_PACKAGE_DIGESTS = {}
                for result in fresh:
                    checkpoint.save(result, error=error)
                print(error, file=sys.stderr)
                (out_dir / "report.md").write_text(
                    f"# Sweep failed\n\n{error}\n", "utf-8"
                )
                (out_dir / "summary.json").write_text(
                    json.dumps({"exit_code": 1, "error": error}) + "\n", "utf-8"
                )
        if error:
            return 1
        results = list(done.values()) + fresh
    scope = scope_lists(results)

    report = evaluate(
        results,
        reference,
        exclusions,
        acknowledgements,
        args.tolerance,
        law_engine_values(meta, exclusions),
        accepted,
    )
    summary = report.summary
    # Count only actual baseline values, including those restored from disk.
    expected = set(reference.index)
    if args.scenario:
        selected = set(args.scenario)
        expected = {key for key in expected if key[0] in selected}
    actual = set(zip(report.baseline["scenario_id"], report.baseline["variable"]))
    missing = sorted(expected - actual)
    summary["reference_rows_not_recomputed"] = [list(key) for key in missing]
    summary["baseline_scored_missing"] = [
        list(key) for key in missing if key not in exclusions
    ]
    summary["baseline_scored_matching"] = summary["scored_outputs"] - len(
        summary["baseline_scored_mismatches"]
    )
    summary["run"] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "policyengine_us": _package_version("policyengine-us"),
        "policyengine_core": _package_version("policyengine-core"),
        **package_digests,
        **input_digests,
        "fix": str(fix) if fix else None,
        "fix_id": fix.stem if fix else "baseline",
        "fix_files_sha256": fix_files,
        "fix_sources_sha256": rests_on,
        "output_scope_adapter": not args.no_output_scope_adapter,
        **scope,
        "scenarios": str(scenarios_path),
        "scenario_ids": args.scenario,
        "strict": args.strict,
        "allow_baseline_mismatch": args.allow_baseline_mismatch,
        "reference": str(reference_path),
        "exclusions": str(exclusions_path) if exclusions_digest else None,
        "exclusions_sha256": exclusions_digest,
        "acknowledged": args.acknowledged,
        "tolerance": args.tolerance,
        "county_states": sorted(county_states) if county_states else "all",
        "combined_literal_reading": not args.no_combined,
        "fresh_households": len(fresh),
        "fresh_simulations": sum(r["simulations"] for r in fresh),
        "restored_households": len(done),
        "restored_simulations": sum(r["simulations"] for r in done.values()),
        "workers": worker_limit,
        "seconds": round(time.perf_counter() - started, 1),
    }
    summary["estimates"] = [e.describe() for e in estimates]
    summary["exit_code"] = exit_code(
        summary,
        strict=args.strict,
        allow_baseline_mismatch=args.allow_baseline_mismatch,
    )

    report.moves.to_csv(out_dir / "moves.csv", index=False)
    report.readings.to_csv(out_dir / "readings.csv", index=False)
    report.baseline.to_csv(out_dir / "baseline.csv", index=False)
    report.values.to_csv(out_dir / "values.csv.gz", index=False)
    (out_dir / "summary.json").write_text(
        json.dumps(
            _json_safe(summary),
            indent=1,
            sort_keys=True,
            default=_json_default,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )
    (out_dir / "households.json").write_text(
        json.dumps(
            _json_safe(
                [
                    {k: v for k, v in r.items() if k != "readings"}
                    | {
                        "readings": [
                            {k: v for k, v in reading.items() if k != "outputs"}
                            for reading in r["readings"]
                            if not reading["noop"]
                        ]
                    }
                    for r in sorted(results, key=lambda r: r["scenario_id"])
                ]
            ),
            indent=1,
            sort_keys=True,
            default=_json_default,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )
    markdown = render_markdown(summary, report.moves)
    (out_dir / "report.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    return summary["exit_code"]


SCOPE_KEYS = (
    "aggregate_local_components",
    "removed_local_components",
    "remaining_local_components",
)


def scope_lists(results: Sequence[dict[str, Any]]) -> dict[str, list[str]]:
    """The local entries the swept system removed from, or keeps in, its state lists.

    Every worker builds the same system, so every household reports the same lists.
    """
    lists = {tuple(tuple(r[key]) for key in SCOPE_KEYS) for r in results}
    if len(lists) > 1:
        raise RuntimeError(f"workers built different systems: {sorted(lists)}")
    if not lists:
        return {key: [] for key in SCOPE_KEYS}
    return {key: list(values) for key, values in zip(SCOPE_KEYS, lists.pop())}


def exit_code(
    summary: dict[str, Any], *, strict: bool, allow_baseline_mismatch: bool
) -> int:
    """1 when the sweep itself fails a gate; 2 when --strict finds scored moves."""
    if summary["baseline_scored_mismatches"] and not allow_baseline_mismatch:
        return 1
    if (
        summary["scope_violations"]
        or summary["unconverged"]
        or summary["nonfinite_values"]
    ):
        return 1
    if summary.get("reference_rows_not_recomputed"):
        return 1
    if strict and summary["counts"]["scored"]:
        return 2
    return 0


def _json_safe(value: Any) -> Any:
    """Keep failed calculations legible in JSON without emitting NaN or Infinity."""
    if isinstance(value, Real) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_json_safe(v) for v in value]
    return value


def _json_default(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    raise TypeError(f"not JSON serializable: {type(value).__name__}")


def add_arguments(parser) -> None:
    parser.add_argument(
        "--fix",
        default=None,
        help=(
            "Fix module defining the reference system (reform and/or "
            "patch(situation, scenario)), e.g. "
            "reference_audit/2026-09-28/fixes/latest_final.py"
        ),
    )
    parser.add_argument(
        "--fix-support",
        action="append",
        default=None,
        help="Extra file the fix module reads from its directory (repeatable)",
    )
    parser.add_argument(
        "--run-dir",
        default=str(DEFAULT_RUN_DIR),
        help="Frozen run directory with scenarios.csv, reference_outputs.csv, "
        "its .meta.json and reference_exclusions.json",
    )
    parser.add_argument("--scenarios", default=None, help="Override scenarios.csv")
    parser.add_argument(
        "--reference", default=None, help="Override reference_outputs.csv"
    )
    parser.add_argument(
        "--exclusions", default=None, help="Override reference_exclusions.json"
    )
    parser.add_argument("--out-dir", required=True)
    parser.add_argument(
        "--estimate",
        action="append",
        default=None,
        help=f"Registered estimate to sweep (repeatable; default all): "
        f"{', '.join(ESTIMATES_BY_ID)}",
    )
    parser.add_argument(
        "--scenario", action="append", default=None, help="Restrict to a scenario id"
    )
    parser.add_argument(
        "--county-states",
        default="all",
        help="States whose counties the county estimate sweeps: 'all' (default) "
        "or a comma-separated list such as MD",
    )
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--tolerance", type=_tolerance, default=TOLERANCE)
    parser.add_argument(
        "--acknowledged",
        default=None,
        help="JSON of scored moves already under review, so --strict passes them",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 2 when any scored output moves without an exclusion or "
        "acknowledgement",
    )
    parser.add_argument(
        "--allow-baseline-mismatch",
        action="store_true",
        help="Do not fail when the recomputed reference differs from the CSV "
        "(previewing a new engine)",
    )
    parser.add_argument(
        "--no-output-scope-adapter",
        action="store_true",
        help="Sweep the fix module's system without policybench.output_scope",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Reuse the households a stopped run with the same inputs saved under "
        "<out-dir>/households/",
    )
    parser.add_argument(
        "--no-combined",
        action="store_true",
        help="Skip the reading that combines literal changes to baseline values",
    )
