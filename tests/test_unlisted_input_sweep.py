"""Tests for the unlisted-input sweep (policybench/unlisted_input_sweep.py).

Every test here runs on a small fake engine: FakeSimulation computes a handful of
tax and benefit variables from the situation dict with toy formulas shaped like the
engine's (the SALT deduction takes the larger of income and sales tax, a state's
tax reads the federal SALT deduction, county sets Maryland's local rate). The
real-engine checks are marked slow.
"""

from __future__ import annotations

import argparse
import copy
import gzip
import hashlib
import json
import os
import re
from enum import Enum
from fractions import Fraction
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from policybench import output_scope
from policybench import unlisted_input_sweep as sweep
from policybench.reference_readings import ReferenceReadingError
from policybench.scenarios import (
    Person,
    Scenario,
    is_excluded_prompt_input_name,
    scenario_manifest,
    scenario_to_dict,
)
from policybench.unlisted_input_sweep import _package_sha256 as real_package_sha256
from tests import release_20261220

ROOT = Path(__file__).resolve().parents[1]
RELEASE_AUDIT = ROOT / "reference_audit/2026-12-22-engine-upgrade"
YEAR = "2026"
INCOME_TAX_STATES = {"MD", "CA"}
NO_LOCAL_SALES_TAX_STATES = {"CT"}
MD_RATES = {
    "ALLEGANY_COUNTY_MD": 0.0303,
    "BALTIMORE_CITY_MD": 0.032,
    "WORCESTER_COUNTY_MD": 0.0225,
}
PROGRAMS = [
    "federal_income_tax_before_refundable_credits",
    "state_income_tax_before_refundable_credits",
    "snap",
    "ssi",
    "person_medicare_eligible",
]


class FakeCounty(Enum):
    UNKNOWN = "UNKNOWN"
    WORCESTER_COUNTY_MD = "Worcester County, MD"
    ALLEGANY_COUNTY_MD = "Allegany County, MD"
    BALTIMORE_CITY_MD = "Baltimore city, MD"
    ALPINE_COUNTY_CA = "Alpine County, CA"
    ALAMEDA_COUNTY_CA = "Alameda County, CA"
    ALBANY_COUNTY_NY = "Albany County, NY"
    KINGS_COUNTY_NY = "Kings County, NY"
    NASSAU_COUNTY_NY = "Nassau County, NY"


FIRST_COUNTY = {
    "MD": "ALLEGANY_COUNTY_MD",
    "CA": "ALAMEDA_COUNTY_CA",
    "NY": "ALBANY_COUNTY_NY",
}
NYC_COUNTIES = {"KINGS_COUNTY_NY"}
MCTD_ZONE_2 = {"NASSAU_COUNTY_NY"}
# A toy SNAP utility allowance region that reads the county directly, as New
# York's does: NYC and Nassau-Suffolk get higher allowances.
SNAP_REGION_BONUS = {"KINGS_COUNTY_NY": 300.0, "NASSAU_COUNTY_NY": 200.0}


class EnumResult(list):
    def decode_to_str(self):
        return np.array(self, dtype=object)


class Node(SimpleNamespace):
    """A parameter tree node: attributes for children, a value when called."""

    def __init__(self, value=None, **children):
        super().__init__(**children)
        self._value = value
        self.updates = []

    def __call__(self, instant):
        return self._value

    def update(self, period, value):
        self.updates.append((period, value))
        self._value = value


def fake_parameters(
    aggregate,
    refundable=("ny_refundable_credits", "ca_refundable_credits"),
    ca_refundable=("ca_eitc",),
):
    return Node(
        gov=Node(
            hhs=Node(
                medicare=Node(
                    eligibility=Node(
                        min_age=Node(65),
                        min_months_receiving_social_security_disability=Node(24),
                    )
                )
            ),
            irs=Node(
                deductions=Node(
                    itemized=Node(
                        interest=Node(
                            mortgage=Node(pre_tcja_origination_year=Node(2017))
                        )
                    )
                )
            ),
            states=Node(
                household=Node(
                    state_income_tax_before_refundable_credits=Node(list(aggregate)),
                    state_refundable_credits=Node(list(refundable)),
                ),
                ca=Node(
                    tax=Node(
                        income=Node(credits=Node(refundable=Node(list(ca_refundable))))
                    )
                ),
            ),
        )
    )


class FakeSystem:
    def __init__(self, aggregate=("md_income_tax_before_refundable_credits",)):
        self.aggregate = list(aggregate)
        self.parameters = fake_parameters(aggregate)
        names = [n[3:] for n in dir(FakeSimulation) if n.startswith("_v_")]
        self.variables = {name: SimpleNamespace() for name in names}
        self.variables["county"] = SimpleNamespace(possible_values=FakeCounty)
        self.variables["partnership_self_employment_net_earnings"] = SimpleNamespace()


class FakeSimulation:
    """Toy formulas over a PolicyBench situation; an input overrides its formula."""

    instances = 0
    state_salt_share = -0.05
    salt_cap = 10_000.0

    def __init__(self, tax_benefit_system, situation):
        type(self).instances += 1
        self.system = tax_benefit_system
        self.situation = situation
        self.people = list(situation["people"].values())
        self.tax_unit = next(iter(situation["tax_units"].values()))
        self.household = next(iter(situation["households"].values()))
        self.cache = {}

    def calculate(self, variable, period):
        assert str(period) == YEAR
        if variable not in self.cache:
            self.cache[variable] = getattr(self, f"_v_{variable}")()
        return self.cache[variable]

    # helpers
    def _person(self, name, default):
        return np.array(
            [float(p.get(name, {YEAR: default})[YEAR]) for p in self.people]
        )

    def _unit(self, node, name, formula):
        if name in node:
            return np.array([float(node[name][YEAR])])
        return np.array([float(formula())])

    def _sum(self, name):
        return float(self.calculate(name, YEAR).sum())

    @property
    def state(self):
        return self.household["state_code"][YEAR]

    # person variables
    def _v_age(self):
        return self._person("age", 0)

    def _v_employment_income(self):
        return self._person("employment_income", 0)

    def _v_social_security_disability(self):
        return self._person("social_security_disability", 0)

    def _v_social_security(self):
        return sum(
            self._person(f"social_security_{kind}", 0)
            for kind in ("dependents", "disability", "retirement", "survivors")
        )

    def _v_railroad_benefits(self):
        return self._person("railroad_benefits", 0)

    def _v_is_disabled(self):
        return self._person("is_disabled", False).astype(bool)

    def _v_weekly_hours_worked_before_lsr(self):
        return self._person("weekly_hours_worked_before_lsr", 0)

    def _v_months_receiving_social_security_disability(self):
        return self._person("months_receiving_social_security_disability", 0)

    def _v_meets_ssi_disability_criteria(self):
        return self._person("meets_ssi_disability_criteria", False).astype(bool)

    def _v_medicare_part_b_premium(self):
        enrolled = (self.calculate("age", YEAR) >= 65) & self.calculate(
            "takes_up_medicare_if_eligible", YEAR
        )
        modeled = np.where(enrolled, 2_000.0, 0.0)
        return np.array(
            [
                float(p["medicare_part_b_premium"][YEAR])
                if "medicare_part_b_premium" in p
                else modeled[i]
                for i, p in enumerate(self.people)
            ]
        )

    def _v_is_medicare_eligible(self):
        age = self.calculate("age", YEAR)
        months = self.calculate("months_receiving_social_security_disability", YEAR)
        return (age >= 65) | (months >= 24)

    # household
    def _v_county(self):
        if "county" in self.household:
            return EnumResult([self.household["county"][YEAR]])
        return EnumResult([FIRST_COUNTY.get(self.state, "UNKNOWN")])

    # tax unit
    def _v_adjusted_gross_income(self):
        return np.array(
            [self._sum("employment_income") + self._sum("social_security_disability")]
        )

    def _v_state_withheld_income_tax(self):
        agi = self._sum("adjusted_gross_income")
        rate = 0.05 if self.state in INCOME_TAX_STATES else 0.0
        return self._unit(
            self.tax_unit, "state_withheld_income_tax", lambda: rate * agi
        )

    def _v_state_sales_tax(self):
        return np.array([800.0])

    def _v_local_sales_tax(self):
        share = 0.0 if self.state in NO_LOCAL_SALES_TAX_STATES else 0.2
        # NY switches from a statewide rate to a county rate for supplied counties.
        if self.state == "NY" and "county" in self.household:
            share = 0.1
        return self._unit(
            self.tax_unit,
            "local_sales_tax",
            lambda: share * self._sum("state_sales_tax"),
        )

    def _v_local_income_tax(self):
        # NYC residents owe a toy 3% city tax.
        rate = 0.03 if self._sum("in_nyc") else 0.0
        return np.array([rate * self._sum("adjusted_gross_income")])

    def _v_salt_deduction(self):
        income = self._sum("state_withheld_income_tax") + self._sum("local_income_tax")
        sales = self._sum("state_sales_tax") + self._sum("local_sales_tax")
        real_estate = float(self.tax_unit.get("real_estate_taxes", {YEAR: 0})[YEAR])
        return np.array([min(self.salt_cap, max(income, sales) + real_estate)])

    def _v_first_home_mortgage_balance(self):
        return self._unit(self.tax_unit, "first_home_mortgage_balance", lambda: 0)

    def _v_second_home_mortgage_balance(self):
        return self._unit(self.tax_unit, "second_home_mortgage_balance", lambda: 0)

    def _v_first_home_mortgage_origination_year(self):
        return self._unit(
            self.tax_unit, "first_home_mortgage_origination_year", lambda: 0
        )

    def _v_second_home_mortgage_origination_year(self):
        return self._unit(
            self.tax_unit, "second_home_mortgage_origination_year", lambda: 0
        )

    def _mortgage_interest_and_points(self):
        return (
            self._sum("home_mortgage_interest_tax_unit")
            + self._person("home_mortgage_points", 0).sum()
            + self._person("second_residence_mortgage_points", 0).sum()
        )

    def _v_deductible_mortgage_interest_tax_unit(self):
        balance = pre_tcja = 0.0
        for prefix in ("first", "second"):
            loan = self._sum(f"{prefix}_home_mortgage_balance")
            balance += loan
            if 0 < self._sum(f"{prefix}_home_mortgage_origination_year") <= 2017:
                pre_tcja += loan
        cap = max(750_000.0, min(pre_tcja, 1_000_000.0))
        share = min(1.0, cap / balance) if balance > 0 else 1.0
        return np.array([self._mortgage_interest_and_points() * share])

    def _v_non_deductible_mortgage_interest_tax_unit(self):
        deductible = self._sum("deductible_mortgage_interest_tax_unit")
        return np.array([max(0.0, self._mortgage_interest_and_points() - deductible)])

    def _v_income_tax_before_refundable_credits(self):
        # The federal output's engine variable.
        agi = self._sum("adjusted_gross_income")
        medical = max(0.0, self._sum("medicare_part_b_premium") - 0.075 * agi)
        itemized = (
            self._sum("salt_deduction")
            + medical
            + self._sum("deductible_mortgage_interest_tax_unit")
        )
        return np.array([0.2 * max(0.0, agi - max(15_000.0, itemized))])

    def _v_in_nyc(self):
        county = self.calculate("county", YEAR).decode_to_str()[0]
        return self._unit(self.household, "in_nyc", lambda: county in NYC_COUNTIES)

    def _v_in_ny_mctd_zone_2(self):
        county = self.calculate("county", YEAR).decode_to_str()[0]
        return self._unit(
            self.household, "in_ny_mctd_zone_2", lambda: county in MCTD_ZONE_2
        )

    def _v_pre_subsidy_rent(self):
        return self._person("pre_subsidy_rent", 0)

    def _v_mn_renters_credit_qualifying_crp(self):
        return self._unit(
            self.tax_unit, "mn_renters_credit_qualifying_crp", lambda: False
        )

    def _v_takes_up_medicare_if_eligible(self):
        return self._person("takes_up_medicare_if_eligible", True).astype(bool)

    def _v_home_mortgage_interest_tax_unit(self):
        # As in the engine since #9605: the person-level input carries the interest.
        total = self._sum("home_mortgage_interest")
        total += self._person("second_residence_mortgage_interest", 0).sum()
        return np.array([total])

    def _v_home_mortgage_interest(self):
        return self._person("home_mortgage_interest", 0)

    def _v_md_local_income_tax_before_refundable_credits(self):
        if self.state != "MD":
            return np.array([0.0])
        county = self.calculate("county", YEAR).decode_to_str()[0]
        return np.array([MD_RATES[county] * self._sum("adjusted_gross_income")])

    def _v_nyc_income_tax_before_refundable_credits(self):
        return np.array([0.0])

    def _v_state_income_tax_before_refundable_credits(self):
        if self.state not in INCOME_TAX_STATES:
            return np.array([0.0])
        amount = 0.04 * self._sum("adjusted_gross_income")
        amount += self.state_salt_share * self._sum("salt_deduction")
        if "md_local_income_tax_before_refundable_credits" in self.system.aggregate:
            amount += self._sum("md_local_income_tax_before_refundable_credits")
        return np.array([max(0.0, amount)])

    def _v_state_refundable_credits(self):
        # Toy renter's credit of 10% of rent with a qualifying CRP.
        credit = 0.0
        if self.state == "MN" and self._sum("mn_renters_credit_qualifying_crp"):
            credit = 0.1 * self._sum("pre_subsidy_rent")
        return self._unit(self.tax_unit, "state_refundable_credits", lambda: credit)

    # benefits
    def _v_snap(self):
        hours = self.calculate("weekly_hours_worked_before_lsr", YEAR)
        ages = self.calculate("age", YEAR)
        adults = ages >= 18
        if (ages < 18).any() or (hours[adults] >= 20).all():
            county = self.calculate("county", YEAR).decode_to_str()[0]
            return np.array([1_200.0 + SNAP_REGION_BONUS.get(county, 0.0)])
        return np.array([0.0])

    def _v_ssi(self):
        return self.calculate("meets_ssi_disability_criteria", YEAR) * 5_000.0


class DivergingSimulation(FakeSimulation):
    """A state tax that rises twice as fast as an uncapped SALT deduction."""

    state_salt_share = 2.0
    salt_cap = float("inf")


@pytest.fixture(autouse=True)
def _reset_counter():
    FakeSimulation.instances = 0
    yield


@pytest.fixture(autouse=True)
def _reset_loaded_packages(monkeypatch):
    monkeypatch.setattr(sweep, "_LOADED_PACKAGE_DIGESTS", None)


@pytest.fixture(autouse=True)
def package_digests(monkeypatch):
    """Fake engines need stable identities without hashing the installed packages."""
    hashes = {
        "policybench": "bench",
        "policyengine_us": "us",
        "policyengine_core": "core",
    }
    monkeypatch.setattr(
        sweep, "_package_sha256", lambda name="policybench": hashes[name]
    )
    return hashes


def make_engine(simulation_class=FakeSimulation, **kwargs):
    return sweep.Engine(
        system=FakeSystem(),
        simulation_class=simulation_class,
        **kwargs,
    )


def make_scenario(
    sid="scenario_test",
    state="MD",
    income=120_000.0,
    *,
    head_inputs=None,
    spouse=None,
    children=(),
    tax_unit_inputs=None,
):
    adults = [
        Person("head", 45, income, dict(head_inputs or {"is_tax_unit_head": True}))
    ]
    if spouse is not None:
        adults.append(spouse)
    return Scenario(
        id=sid,
        state=state,
        filing_status="single" if spouse is None else "joint",
        adults=adults,
        children=list(children),
        tax_unit_inputs=dict(tax_unit_inputs or {}),
        year=2026,
    )


def make_job(scenario, estimate_ids=None, programs=PROGRAMS, combined=True):
    from policybench.spec import expand_programs_for_scenario

    ids = tuple(sweep.ESTIMATES_BY_ID if estimate_ids is None else estimate_ids)
    return sweep.HouseholdJob(
        scenario_json=json.dumps(scenario_to_dict(scenario)),
        variables=tuple(expand_programs_for_scenario(programs, scenario)),
        estimate_ids=ids,
        combined=combined,
    )


def readings_of(result, estimate, reading=None):
    return [
        r
        for r in result["readings"]
        if r["estimate"] == estimate and (reading is None or r["reading"] == reading)
    ]


# ---------------------------------------------------------------------------
# Override
# ---------------------------------------------------------------------------


def base_situation():
    return make_scenario().to_pe_household()


def test_override_sets_values_for_the_period_without_mutating_the_input():
    situation = base_situation()
    before = copy.deepcopy(situation)
    override = sweep.Override(
        people={"head": {"medicare_part_b_premium": 0.0}},
        tax_unit={"state_withheld_income_tax": 12.5},
        household={"county": "BALTIMORE_CITY_MD"},
    )
    out = override.apply(situation, YEAR)
    assert situation == before
    assert out["people"]["head"]["medicare_part_b_premium"] == {YEAR: 0.0}
    assert out["tax_units"]["tax_unit"]["state_withheld_income_tax"] == {YEAR: 12.5}
    assert out["households"]["household"]["county"] == {YEAR: "BALTIMORE_CITY_MD"}


def test_override_rejects_an_unknown_person():
    with pytest.raises(KeyError):
        sweep.Override(people={"ghost": {"x": 1}}).apply(base_situation(), YEAR)


def test_override_merge_rejects_conflicts_and_keeps_both_sides():
    a = sweep.Override(tax_unit={"local_sales_tax": 0.0})
    b = sweep.Override(tax_unit={"state_withheld_income_tax": 0.0})
    merged = a.merged(b)
    assert merged.tax_unit == {"local_sales_tax": 0.0, "state_withheld_income_tax": 0.0}
    with pytest.raises(ValueError):
        a.merged(sweep.Override(tax_unit={"local_sales_tax": 1.0}))
    with pytest.raises(ValueError):
        sweep.Override(people={"head": {"x": 1}}).merged(
            sweep.Override(people={"head": {"x": 2}})
        )


def test_override_key_is_canonical_across_number_types():
    assert (
        sweep.Override(tax_unit={"x": 0}).key()
        == sweep.Override(tax_unit={"x": 0.0}).key()
    )
    assert sweep.Override().is_empty()
    assert sweep.Override(tax_unit={"x": 1.0}).describe() == "tax_unit.x=1.00"


values = st.one_of(
    st.floats(min_value=-1e6, max_value=1e6, allow_nan=False), st.booleans()
)
variable_names = st.sampled_from(["a", "b", "c", "d"])
group_values = st.dictionaries(variable_names, values, max_size=3)


@settings(max_examples=60, deadline=None)
@given(tax_unit=group_values, household=group_values, head=group_values)
def test_override_apply_is_pure_and_idempotent(tax_unit, household, head):
    situation = base_situation()
    before = copy.deepcopy(situation)
    override = sweep.Override(
        people={"head": head} if head else {}, tax_unit=tax_unit, household=household
    )
    once = override.apply(situation, YEAR)
    assert situation == before
    assert override.apply(once, YEAR) == once


@settings(max_examples=60, deadline=None)
@given(a=group_values, b=group_values)
def test_override_merge_is_commutative_when_it_succeeds(a, b):
    left = sweep.Override(tax_unit=a)
    right = sweep.Override(tax_unit=b)
    try:
        ab = left.merged(right)
    except ValueError:
        with pytest.raises(ValueError):
            right.merged(left)
        return
    assert ab.key() == right.merged(left).key()


# ---------------------------------------------------------------------------
# Moves
# ---------------------------------------------------------------------------


def test_amount_moves_only_past_the_dollar_tolerance():
    assert not sweep.output_moved(100.0, 101.0, binary=False)
    assert sweep.output_moved(100.0, 101.01, binary=False)
    assert sweep.output_moved(100.0, 98.99, binary=False)


def test_a_flag_is_never_rounded():
    assert sweep.output_moved(0.0, 1.0, binary=True)
    assert not sweep.output_moved(1.0, 1.0, binary=True)
    assert sweep.output_moved(1.0, 0.9, binary=True)
    assert not sweep.reproduces(0.0, 0.4, binary=True)
    assert sweep.reproduces(1.0, 1.0, binary=True)
    for value, fits in ((0.0, True), (1.0, True), (0.4, False), (2.0, False)):
        assert sweep.is_answer("head_medicare_eligible", value) is fits
        assert sweep.is_answer("snap", value)


amounts = st.floats(min_value=-1e7, max_value=1e7, allow_nan=False)


@settings(max_examples=200, deadline=None)
@given(a=amounts, b=amounts, binary=st.booleans())
@example(a=2.64, b=1.64, binary=False)
@example(a=1.0, b=-1e-300, binary=False)
def test_moves_are_symmetric_and_never_reflexive(a, b, binary):
    assert sweep.output_moved(a, b, binary=binary) == sweep.output_moved(
        b, a, binary=binary
    )
    assert not sweep.output_moved(a, a, binary=binary)
    if not binary:
        # By the numbers as they are written: two floats' difference is rounded.
        apart = abs(Fraction(repr(a)) - Fraction(repr(b)))
        assert sweep.output_moved(a, b, binary=False) == (apart > 1)


def test_binary_outputs_follow_the_spec_metric_type():
    assert sweep.is_binary_output("head_medicare_eligible")
    assert sweep.is_binary_output("free_school_meals_eligible")
    assert not sweep.is_binary_output("snap")


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
@pytest.mark.parametrize("binary", [False, True])
def test_nonfinite_values_never_compare_equal(bad, binary):
    for a, b in [(bad, 0), (0, bad), (bad, bad)]:
        assert sweep.output_moved(a, b, binary=binary)
        assert not sweep.reproduces(a, b, binary=binary)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

REQUIRED = {
    "state_withheld_income_tax",
    "local_sales_tax",
    "medicare_part_b_premium",
    "county",
    "weekly_hours_worked_before_lsr",
    "mortgage_origination_year",
    "mn_renters_credit_qualifying_crp",
}


def test_registry_holds_the_audited_estimates_with_unique_readings():
    ids = [e.id for e in sweep.ESTIMATES]
    assert len(ids) == len(set(ids))
    assert REQUIRED <= set(ids)
    assert sweep.COMBINED_ESTIMATE not in ids
    for estimate in sweep.ESTIMATES:
        assert estimate.readings, estimate.id
        reading_ids = [r.id for r in estimate.readings]
        assert len(reading_ids) == len(set(reading_ids))
        for reading in estimate.readings:
            assert reading.kind in {sweep.LITERAL, sweep.ALTERNATIVE}
            assert reading.description
        for text in (
            estimate.engine_behavior,
            estimate.why_unlisted,
            estimate.found_in,
        ):
            assert text.strip()
        assert estimate.entity in {"person", "tax_unit", "spm_unit", "household"}


def test_state_withholding_has_the_literal_and_both_paid_readings():
    estimate = sweep.ESTIMATES_BY_ID["state_withheld_income_tax"]
    kinds = {r.id: r.kind for r in estimate.readings}
    assert kinds == {
        "zero": sweep.LITERAL,
        "liability": sweep.ALTERNATIVE,
        "net": sweep.ALTERNATIVE,
    }


def test_no_frozen_household_states_a_registered_input():
    run = Path(__file__).resolve().parents[1] / sweep.DEFAULT_RUN_DIR
    scenarios = pd.read_csv(run / "scenarios.csv")
    registered = {
        name for estimate in sweep.ESTIMATES for name in estimate.engine_inputs
    }
    for raw in scenarios["scenario_json"]:
        data = json.loads(raw)
        stated = set(data["tax_unit_inputs"]) | set(data["household_inputs"])
        stated |= set(data["spm_unit_inputs"])
        for person in data["adults"] + data["children"]:
            stated |= set(person["inputs"])
        assert not stated & registered, (data["id"], stated & registered)


def test_acknowledged_moves_are_scored_outputs_awaiting_a_ruling():
    """Each acknowledgement names a scored output of the frozen run and the decision
    it waits on; once a release excludes the output, the entry must go."""
    root = Path(__file__).resolve().parents[1]
    path = root / "reference_audit/unlisted_input_acknowledged.json"
    acknowledgements = sweep.load_acknowledgements(path)
    run = root / sweep.DEFAULT_RUN_DIR
    reference = pd.read_csv(run / "reference_outputs.csv")
    outputs = set(zip(reference["scenario_id"], reference["variable"]))
    excluded = {
        (e["scenario_id"], e["variable"])
        for e in json.loads((run / "reference_exclusions.json").read_text())[
            "exclusions"
        ]
    }
    meta = json.loads((run / "reference_outputs.csv.meta.json").read_text())
    from_law = sweep.law_engine_values(meta, excluded)
    for (sid, variable, estimate, _), entry in acknowledgements.items():
        assert (sid, variable) in outputs
        assert (sid, variable) not in excluded, (sid, variable)
        assert estimate == "*" or estimate in sweep.ESTIMATES_BY_ID
        # Each names who rules: a decision id, or the PolicyBench hub.
        assert re.match(
            r"(pending (d\d+|PolicyBench hub)|ruled d\d+)\b", entry["status"]
        ), entry["status"]
        # A ruling on what the law gives is spent once the engine gives it too.
        if entry["status"].startswith("ruled"):
            assert (sid, variable) in from_law, (sid, variable)


def test_registered_person_inputs_never_reach_a_prompt():
    for name in (
        "weekly_hours_worked_before_lsr",
        "takes_up_medicare_if_eligible",
        "county_fips",
    ):
        assert is_excluded_prompt_input_name(name)


def test_select_estimates_rejects_unknown_ids():
    assert sweep.select_estimates(None) == sweep.ESTIMATES
    assert [e.id for e in sweep.select_estimates(["county"])] == ["county"]
    with pytest.raises(SystemExit):
        sweep.select_estimates(["no_such_estimate"])


def test_repeated_estimates_keep_request_order_without_a_combined_reading():
    withholding = "state_withheld_income_tax"
    for order in (["county", withholding], [withholding, "county"]):
        options = [f"--estimate={name}" for name in order * 2]
        selected = sweep.select_estimates(sweep_args("run", "out", *options).estimate)
        assert [e.id for e in selected] == order

    repeated = sweep.select_estimates([withholding, withholding])
    job = make_job(make_scenario(), [e.id for e in repeated])
    result = sweep.sweep_household(job, make_engine())
    assert len(readings_of(result, withholding, "zero")) == 1
    assert not readings_of(result, sweep.COMBINED_ESTIMATE)


# ---------------------------------------------------------------------------
# One household on the fake engine
# ---------------------------------------------------------------------------


def test_household_baseline_and_withholding_readings_move_federal_tax():
    scenario = make_scenario(
        head_inputs={"is_tax_unit_head": True, "home_mortgage_interest": 20_000.0},
        tax_unit_inputs={"real_estate_taxes": 4_000.0},
    )
    result = sweep.sweep_household(
        make_job(scenario, ["state_withheld_income_tax"]), make_engine()
    )
    base = result["baseline"]["federal_income_tax_before_refundable_credits"]
    zero = readings_of(result, "state_withheld_income_tax", "zero")[0]
    assert not zero["noop"]
    assert zero["override"] == {"tax_unit": {"state_withheld_income_tax": 0.0}}
    # Itemized deductions: SALT of min(10,000, 6,000 + 4,000) plus 20,000 of
    # interest. Without withholding, SALT takes 960 of sales tax plus 4,000.
    assert base == pytest.approx(0.2 * (120_000 - 30_000))
    assert zero["outputs"]["federal_income_tax_before_refundable_credits"] == (
        pytest.approx(base + 0.2 * (10_000 - 4_960))
    )


def test_liability_reading_reaches_a_fixed_point_with_county_tax_added():
    scenario = make_scenario()
    engine = make_engine()
    result = sweep.sweep_household(
        make_job(scenario, ["state_withheld_income_tax"]), engine
    )
    reading = readings_of(result, "state_withheld_income_tax", "liability")[0]
    assert reading["converged"]
    last = reading["trace"][-1]
    assert abs(last["implied"] - last["withheld"]) < sweep.FIXED_POINT_TOLERANCE
    paid = reading["detail"]["paid"]
    # Re-simulating at the reported amount reproduces it: state tax at that SALT
    # deduction plus Allegany's county tax.
    situation = sweep.Override(tax_unit={"state_withheld_income_tax": paid}).apply(
        scenario.to_pe_household(), YEAR
    )
    sim = FakeSimulation(engine.system, situation)
    state = sim._sum("state_income_tax_before_refundable_credits")
    county = 0.0303 * 120_000
    assert state + county == pytest.approx(paid, abs=0.01)
    assert reading["detail"]["engine_value"] == pytest.approx(0.05 * 120_000)


def test_net_reading_subtracts_state_refundable_credits():
    scenario = make_scenario(tax_unit_inputs={"state_refundable_credits": 300.0})
    result = sweep.sweep_household(
        make_job(scenario, ["state_withheld_income_tax"]), make_engine()
    )
    liability = readings_of(result, "state_withheld_income_tax", "liability")[0]
    net = readings_of(result, "state_withheld_income_tax", "net")[0]
    assert net["converged"]
    paid = net["detail"]["paid"]
    assert paid < liability["detail"]["paid"]
    situation = sweep.Override(tax_unit={"state_withheld_income_tax": paid}).apply(
        scenario.to_pe_household(), YEAR
    )
    sim = FakeSimulation(FakeSystem(), situation)
    state = sim._sum("state_income_tax_before_refundable_credits")
    assert state + 0.0303 * 120_000 - 300.0 == pytest.approx(paid, abs=0.01)


def test_a_diverging_fixed_point_is_reported_not_hidden():
    scenario = make_scenario(income=60_000.0)
    result = sweep.sweep_household(
        make_job(scenario, ["state_withheld_income_tax"]),
        make_engine(DivergingSimulation),
    )
    reading = readings_of(result, "state_withheld_income_tax", "liability")[0]
    assert not reading["converged"]
    assert reading["iterations"] == sweep.MAX_FIXED_POINT_ITERATIONS
    # The reported amount is the one last simulated, not the next iterate.
    assert reading["detail"]["paid"] == reading["trace"][-1]["withheld"]
    assert (
        reading["override"]["tax_unit"]["state_withheld_income_tax"]
        == (reading["trace"][-1]["withheld"])
    )


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
@pytest.mark.parametrize("initial", [True, False])
def test_nonfinite_payment_stops_the_fixed_point_and_fails_the_gate(bad, initial):
    class InvalidCredit(FakeSimulation):
        def __init__(self, tax_benefit_system, situation):
            super().__init__(tax_benefit_system, situation)
            if "state_withheld_income_tax" in self.tax_unit:
                assert np.isfinite(self.tax_unit["state_withheld_income_tax"][YEAR])

        def _v_state_refundable_credits(self):
            supplied = "state_withheld_income_tax" in self.tax_unit
            return np.array([bad if initial or supplied else 0.0])

    job = make_job(make_scenario(), ["state_withheld_income_tax"], programs=["snap"])
    result = sweep.sweep_household(job, make_engine(InvalidCredit))
    net = readings_of(result, "state_withheld_income_tax", "net")[0]
    assert not net["converged"]
    assert net["iterations"] == (0 if initial else 1)
    assert (net["outputs"] is None) == initial
    report = sweep.evaluate([result], frame([result]), {})
    for detail in report.readings["detail"]:
        json.loads(detail, parse_constant=pytest.fail)
    summary = report.summary
    credit, payment = summary["nonfinite_values"]
    assert credit["source"] == "input"
    assert credit["variable"] == "state_refundable_credits"
    assert payment["source"] == "fixed_point"
    assert payment["variable"] == "state_withheld_income_tax"
    assert payment["reading"] == "net"
    assert sweep.exit_code(summary, strict=False, allow_baseline_mismatch=True) == 1


def test_nonfinite_trace_withholding_is_reported_once():
    job = make_job(make_scenario(), ["state_withheld_income_tax"], programs=["snap"])
    result = sweep.sweep_household(job, make_engine())
    net = readings_of(result, "state_withheld_income_tax", "net")[0]
    net["trace"][0]["withheld"] = np.nan
    summary = sweep.evaluate([result], frame([result]), {}).summary
    (invalid,) = summary["nonfinite_values"]
    assert invalid["source"] == "trace"
    assert invalid["variable"] == "0.withheld"
    assert invalid["reading"] == "net"
    assert invalid["value"] == "nan"
    assert sweep.exit_code(summary, strict=False, allow_baseline_mismatch=True) == 1


def test_readings_that_repeat_supplied_values_are_not_simulated():
    scenario = make_scenario(
        state="TX", tax_unit_inputs={"state_withheld_income_tax": 0}
    )
    result = sweep.sweep_household(
        make_job(scenario, ["state_withheld_income_tax"], combined=False),
        make_engine(),
    )
    withholding = readings_of(result, "state_withheld_income_tax")
    assert {r["reading"] for r in withholding} == {"zero", "liability", "net"}
    assert all(r["noop"] and r["outputs"] is None for r in withholding)
    assert result["simulations"] == 1


def test_computed_zero_local_sales_tax_still_needs_a_simulation():
    ct = sweep.sweep_household(
        make_job(make_scenario(state="CT"), ["local_sales_tax"]), make_engine()
    )
    (reading,) = readings_of(ct, "local_sales_tax")
    assert not reading["noop"]
    assert reading["outputs"] == ct["baseline"]
    assert ct["simulations"] == 2


@settings(max_examples=60, deadline=None)
@given(income=amounts, supplied=st.booleans(), changed=st.booleans())
def test_matching_the_reference_only_allows_skipping_supplied_inputs(
    income, supplied, changed
):
    scenario = make_scenario(income=income)
    situation = scenario.to_pe_household()
    if supplied:
        situation["households"]["household"]["county"] = {YEAR: FIRST_COUNTY["MD"]}
    engine = make_engine()
    ctx = sweep.HouseholdContext(
        scenario, situation, [], engine, baseline=engine.simulate(situation)
    )
    override = sweep.Override(
        people={"head": {"employment_income": income + int(changed)}},
        household={"county": FIRST_COUNTY["MD"]},
    )
    assert ctx.matches_reference(override) == (not changed)
    assert ctx.is_noop(override) == (supplied and not changed)


def test_part_b_reading_zeroes_only_people_with_a_modeled_premium():
    spouse = Person("spouse", 70, 0.0, {"is_tax_unit_spouse": True})
    scenario = make_scenario(spouse=spouse, income=30_000.0)
    result = sweep.sweep_household(
        make_job(scenario, ["medicare_part_b_premium"]), make_engine()
    )
    reading = readings_of(result, "medicare_part_b_premium")[0]
    assert reading["override"] == {
        "people": {"spouse": {"medicare_part_b_premium": 0.0}}
    }
    young = sweep.sweep_household(
        make_job(make_scenario(), ["medicare_part_b_premium"]), make_engine()
    )
    assert readings_of(young, "medicare_part_b_premium") == []


def test_forty_hours_applies_only_to_people_without_stated_hours():
    spouse = Person(
        "spouse",
        40,
        10_000.0,
        {"is_tax_unit_spouse": True, "hours_worked_last_week": 35},
    )
    scenario = make_scenario(spouse=spouse, income=0.0)
    result = sweep.sweep_household(
        make_job(scenario, ["weekly_hours_worked_before_lsr"]), make_engine()
    )
    reading = readings_of(result, "weekly_hours_worked_before_lsr")[0]
    assert reading["override"] == {
        "people": {"head": {"weekly_hours_worked_before_lsr": 40.0}}
    }
    assert result["baseline"]["snap"] == 0.0
    assert reading["outputs"]["snap"] == 1_200.0


def test_pre_tcja_reading_changes_deductible_interest_when_the_cap_binds():
    capped = make_scenario(
        head_inputs={"is_tax_unit_head": True, "home_mortgage_interest": 45_000.0},
        tax_unit_inputs={"first_home_mortgage_balance": 900_000.0},
    )
    result = sweep.sweep_household(
        make_job(capped, ["mortgage_origination_year"]), make_engine()
    )
    reading = readings_of(result, "mortgage_origination_year")[0]
    assert reading["override"] == {
        "tax_unit": {"first_home_mortgage_origination_year": 2017.0}
    }
    assert reading["detail"]["capped_interest"] == pytest.approx(
        45_000 * (1 - 750_000 / 900_000)
    )
    negative = make_scenario(
        head_inputs={"is_tax_unit_head": True, "home_mortgage_interest": -9_000.0},
        tax_unit_inputs={"first_home_mortgage_balance": 900_000.0},
    )
    # Negative interest: nothing is non-deductible, yet the share is below 1,
    # so the pre-TCJA cap still changes the deduction and must be simulated.
    moved = sweep.sweep_household(
        make_job(negative, ["mortgage_origination_year"]), make_engine()
    )
    (negative_reading,) = readings_of(moved, "mortgage_origination_year")
    assert negative_reading["detail"]["capped_interest"] == 0
    base = result["baseline"]["federal_income_tax_before_refundable_credits"]
    assert reading["outputs"]["federal_income_tax_before_refundable_credits"] < base


@pytest.mark.parametrize(
    "first, second, expected",
    [
        (0, 0, {}),
        (300_000, 0, {"first_home_mortgage_origination_year": 2017}),
        (0, 100_000, {"second_home_mortgage_origination_year": 2017}),
        (
            300_000,
            100_000,
            {
                "first_home_mortgage_origination_year": 2017,
                "second_home_mortgage_origination_year": 2017,
            },
        ),
    ],
)
def test_pre_tcja_sets_every_positive_balance_even_below_the_cap(
    first, second, expected
):
    scenario = make_scenario(
        tax_unit_inputs={
            "first_home_mortgage_balance": first,
            "second_home_mortgage_balance": second,
        },
    )
    result = sweep.sweep_household(
        make_job(scenario, ["mortgage_origination_year"]), make_engine()
    )
    readings = readings_of(result, "mortgage_origination_year")
    if expected:
        (reading,) = readings
        assert reading["override"] == {"tax_unit": expected}
        assert not reading["noop"]
    else:
        assert readings == []


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
def test_nonfinite_pre_tcja_year_fails_without_planning_a_mortgage_reading(bad):
    scenario = make_scenario(tax_unit_inputs={"first_home_mortgage_balance": 100_000})
    engine = make_engine()
    mortgage = engine.system.parameters.gov.irs.deductions.itemized.interest.mortgage
    mortgage.pre_tcja_origination_year.update(YEAR, bad)
    job = make_job(scenario, ["mortgage_origination_year"], programs=["snap"])
    result = sweep.sweep_household(job, engine)
    assert not result["readings"]
    summary = sweep.evaluate([result], frame([result]), {}).summary
    (invalid,) = summary["nonfinite_values"]
    assert invalid["source"] == "input"
    assert invalid["variable"] == "pre_tcja_origination_year"
    assert invalid["value"] == str(bad)
    assert sweep.exit_code(summary, strict=False, allow_baseline_mismatch=True) == 1


def test_pre_tcja_moves_tax_when_points_mask_the_interest_cap():
    # A 75% share of interest plus points equals the interest alone.
    scenario = make_scenario(
        head_inputs={
            "is_tax_unit_head": True,
            "home_mortgage_interest": 30_000.0,
            "home_mortgage_points": 10_000.0,
        },
        tax_unit_inputs={"first_home_mortgage_balance": 1_000_000.0},
    )
    deduction = "deductible_mortgage_interest_tax_unit"
    result = sweep.sweep_household(
        make_job(scenario, ["mortgage_origination_year"], programs=[FED, deduction]),
        make_engine(),
    )
    (reading,) = readings_of(result, "mortgage_origination_year")
    assert result["baseline"][deduction] == 30_000
    assert reading["detail"]["capped_interest"] == 10_000
    assert reading["outputs"][deduction] == 40_000
    assert reading["outputs"][FED] == result["baseline"][FED] - 2_000


def test_each_unflagged_county_is_simulated_exactly_once():
    engine = make_engine()
    assert engine.counties("MD") == [
        "ALLEGANY_COUNTY_MD",
        "BALTIMORE_CITY_MD",
        "WORCESTER_COUNTY_MD",
    ]
    scenario = make_scenario(tax_unit_inputs={"real_estate_taxes": 0.0})
    result = sweep.sweep_household(make_job(scenario, ["county"]), engine)
    readings = readings_of(result, "county")
    assert [r["variant"] for r in readings] == engine.counties("MD")
    assert all(not reading["noop"] for reading in readings)
    assert result["simulations"] == FakeSimulation.instances == 4  # baseline + 3


def test_supplying_the_default_county_changes_sales_tax_for_an_itemizer():
    scenario = make_scenario(
        state="NY",
        head_inputs={"is_tax_unit_head": True, "home_mortgage_interest": 20_000},
    )
    result = sweep.sweep_household(
        make_job(scenario, ["county"], programs=[FED]), make_engine()
    )
    default = readings_of(result, "county")[0]
    assert default["variant"] == FIRST_COUNTY["NY"]
    assert not default["noop"]
    # Local tax drops from 20% to 10% of $800, raising federal tax by 20% of $80.
    assert default["outputs"][FED] == result["baseline"][FED] + 16
    # Albany moves without a flag. Only Kings and Nassau need held-flag reruns.
    assert result["simulations"] == FakeSimulation.instances == 1 + 3 + 2
    report = sweep.evaluate([result], frame([result]), {})
    moves = report.moves.set_index("variant")
    assert moves.loc[FIRST_COUNTY["NY"], "status"] == "scored"


def test_county_states_limits_the_county_reading():
    engine = make_engine(county_states=frozenset({"CA"}))
    result = sweep.sweep_household(make_job(make_scenario(), ["county"]), engine)
    assert readings_of(result, "county") == []


def test_nonfinite_held_flag_output_fails_the_gate():
    class InvalidHeld(FakeSimulation):
        def _v_local_income_tax(self):
            if "in_nyc" in self.household:
                return np.array([np.nan])
            return super()._v_local_income_tax()

    job = make_job(make_scenario(state="NY"), ["county"], programs=["local_income_tax"])
    result = sweep.sweep_household(job, make_engine(InvalidHeld))
    summary = sweep.evaluate([result], frame([result]), {}).summary
    assert summary["nonfinite_values"][0]["variable"] == "local_income_tax"
    assert summary["nonfinite_values"][0]["variant"] == "KINGS_COUNTY_NY"
    assert sweep.exit_code(summary, strict=True, allow_baseline_mismatch=False) == 1


def test_only_moves_the_locality_alone_explains_are_labeled_prompt_rules_out():
    engine = make_engine()
    assert {"in_nyc", "in_ny_mctd_zone_2"} <= set(engine.locality_flags)
    child = Person("child1", 8, 0.0, {})
    scenario = make_scenario(state="NY", income=80_000.0, children=[child])
    job = make_job(scenario, ["county"], programs=PROGRAMS + ["local_income_tax"])
    result = sweep.sweep_household(job, engine)
    assert result["baseline_localities"] == []
    by_county = {r["variant"]: r for r in readings_of(result, "county")}
    kings, nassau = by_county["KINGS_COUNTY_NY"], by_county["NASSAU_COUNTY_NY"]
    assert kings["localities"] == ["in_nyc"]
    assert nassau["localities"] == ["in_ny_mctd_zone_2"]
    # NYC tax moves only through in_nyc; SNAP's region reads the county itself.
    assert kings["locality_outputs"] == ["local_income_tax"]
    assert nassau["locality_outputs"] == []
    assert kings["outputs"]["local_income_tax"] == 2_400.0
    assert kings["outputs"]["snap"] == 1_500.0
    assert nassau["outputs"]["snap"] == 1_400.0
    reference = pd.Series(
        {(scenario.id, v): value for v, value in result["baseline"].items()}
    )
    report = sweep.evaluate([result], reference, {})
    moves = report.moves.set_index(["variable", "variant"])
    assert moves.loc[("local_income_tax", "KINGS_COUNTY_NY"), "status"] == (
        "prompt_rules_out"
    )
    assert moves.loc[("local_income_tax", "KINGS_COUNTY_NY"), "localities"] == "in_nyc"
    assert moves.loc[("snap", "KINGS_COUNTY_NY"), "status"] == "scored"
    assert moves.loc[("snap", "NASSAU_COUNTY_NY"), "status"] == "scored"
    assert report.summary["counts"]["scored"] == 1
    assert report.summary["counts"]["prompt_rules_out"] == 1
    summary = report.summary
    assert sweep.exit_code(summary, strict=True, allow_baseline_mismatch=False) == 2
    exclusions = {
        (scenario.id, name): {"reason_code": "reference_engine_defect"}
        for name in ("local_income_tax", "snap")
    }
    excluded = sweep.evaluate([result], reference, exclusions)
    assert set(excluded.moves["status"]) == {"excluded_other_reason"}


def test_crp_reading_applies_only_to_minnesota_renters():
    renter = {"is_tax_unit_head": True, "pre_subsidy_rent": 18_000.0}
    credit = "state_refundable_credits"
    mn = sweep.sweep_household(
        make_job(
            make_scenario(state="MN", head_inputs=renter),
            ["mn_renters_credit_qualifying_crp"],
            programs=[credit],
        ),
        make_engine(),
    )
    (reading,) = readings_of(mn, "mn_renters_credit_qualifying_crp")
    assert reading["override"] == {
        "tax_unit": {"mn_renters_credit_qualifying_crp": True}
    }
    assert reading["kind"] == sweep.ALTERNATIVE
    assert reading["detail"] == {"pre_subsidy_rent": 18_000.0}
    assert mn["baseline"][credit] == 0
    assert reading["outputs"][credit] == 1_800
    record = {
        "reason_code": "reference_depends_on_unlisted_input",
        "unlisted_input": (
            "a qualifying Certificate of Rent Paid (mn_renters_credit_qualifying_crp)"
        ),
    }
    key = (mn["scenario_id"], credit)
    for exclusions, status in (({key: record}, "excluded_same_input"), ({}, "scored")):
        report = sweep.evaluate([mn], frame([mn]), exclusions)
        assert report.moves["status"].tolist() == [status]
        assert report.moves["delta"].tolist() == [1_800]
    for scenario in (
        make_scenario(state="MN"),
        make_scenario(state="WI", head_inputs=renter),
    ):
        other = sweep.sweep_household(
            make_job(scenario, ["mn_renters_credit_qualifying_crp"]), make_engine()
        )
        assert readings_of(other, "mn_renters_credit_qualifying_crp") == []


def test_medicare_not_enrolled_reading_turns_take_up_off_for_eligible_people():
    spouse = Person("spouse", 70, 0.0, {"is_tax_unit_spouse": True})
    scenario = make_scenario(spouse=spouse, income=30_000.0)
    result = sweep.sweep_household(
        make_job(scenario, ["medicare_part_b_premium"]), make_engine()
    )
    zero, not_enrolled = readings_of(result, "medicare_part_b_premium")
    assert not_enrolled["reading"] == "not_enrolled"
    assert not_enrolled["kind"] == sweep.ALTERNATIVE
    assert not_enrolled["override"] == {
        "people": {"spouse": {"takes_up_medicare_if_eligible": False}}
    }
    assert not_enrolled["outputs"] == zero["outputs"]


def older_couple(head_inputs=None, spouse_inputs=None, *, head_age=70, spouse_age=68):
    return Scenario(
        id="scenario_test",
        state="MD",
        filing_status="joint",
        adults=[
            Person(
                "head", head_age, 0.0, {"is_tax_unit_head": True, **(head_inputs or {})}
            ),
            Person(
                "spouse",
                spouse_age,
                0.0,
                {"is_tax_unit_spouse": True, **(spouse_inputs or {})},
            ),
        ],
        children=[],
        tax_unit_inputs={},
        year=2026,
    )


def not_enrolled_override(scenario, engine=None):
    result = sweep.sweep_household(
        make_job(scenario, ["medicare_part_b_premium"]), engine or make_engine()
    )
    readings = readings_of(result, "medicare_part_b_premium", "not_enrolled")
    assert len(readings) <= 1
    return readings[0]["override"] if readings else None


def unenrolled(*names):
    return {
        "people": {name: {"takes_up_medicare_if_eligible": False} for name in names}
    }


@pytest.mark.parametrize(
    "benefit",
    [
        "social_security_retirement",
        "social_security_survivors",
        "social_security_dependents",
        "railroad_benefits",
    ],
)
def test_not_enrolled_leaves_benefit_recipients_at_65_enrolled(benefit):
    # 42 U.S.C. 426(a) entitles them to Part A, 42 CFR 407.17 enrolls them in
    # Part B unless they decline, and the prompt says to assume take-up.
    scenario = older_couple({benefit: 9_000.0}, {benefit: 4_000.0})
    assert not_enrolled_override(scenario) is None


def test_not_enrolled_tests_only_the_eligible_person_without_benefits():
    scenario = older_couple({"social_security_retirement": 9_000.0})
    assert not_enrolled_override(scenario) == unenrolled("spouse")


def test_not_enrolled_keeps_an_ssdi_recipient_enrolled_at_exactly_65():
    scenario = older_couple(
        {
            "social_security_disability": 12_000.0,
            "months_receiving_social_security_disability": 0,
        },
        head_age=65,
        spouse_age=65,
    )
    assert not_enrolled_override(scenario) == unenrolled("spouse")


def test_not_enrolled_tests_people_eligible_through_quarters_without_benefits():
    class QuartersSimulation(FakeSimulation):
        def _v_medicare_quarters_of_coverage(self):
            return self._person("medicare_quarters_of_coverage", 0)

        def _v_is_medicare_eligible(self):
            # Neither person qualifies by age alone.
            age = self.calculate("age", YEAR)
            quarters = self.calculate("medicare_quarters_of_coverage", YEAR)
            return (age >= 65) & (quarters >= 40)

    scenario = older_couple(
        {"medicare_quarters_of_coverage": 40},
        {"medicare_quarters_of_coverage": 39},
        head_age=67,
        spouse_age=67,
    )
    engine = make_engine(QuartersSimulation)
    engine.system.variables["medicare_quarters_of_coverage"] = SimpleNamespace()
    assert not_enrolled_override(scenario, engine) == unenrolled("head")


def test_not_enrolled_leaves_the_disability_route_enrolled():
    # 426(b): entitled after 24 months of disability benefits.
    disabled = {
        "social_security_disability": 12_000.0,
        "months_receiving_social_security_disability": 24,
    }
    scenario = older_couple(disabled, head_age=50, spouse_age=40)
    assert not_enrolled_override(scenario) is None


def test_not_enrolled_needs_current_disability_benefits_for_that_route():
    # Months of past receipt keep no one enrolled without SSDI being paid now.
    scenario = older_couple(
        {"social_security_retirement": 9_000.0},
        {"months_receiving_social_security_disability": 24},
    )
    assert not_enrolled_override(scenario) == unenrolled("spouse")


def test_not_enrolled_reads_the_thresholds_from_the_engine():
    engine = make_engine()
    rules = engine.system.parameters.gov.hhs.medicare.eligibility
    rules.min_age.update(YEAR, 69)
    scenario = older_couple({"social_security_retirement": 9_000.0}, head_age=68)
    assert not_enrolled_override(scenario, engine) == unenrolled("head", "spouse")

    engine = make_engine()
    rules = engine.system.parameters.gov.hhs.medicare.eligibility
    rules.min_months_receiving_social_security_disability.update(YEAR, 36)
    disabled = {
        "social_security_disability": 12_000.0,
        "months_receiving_social_security_disability": 24,
    }
    scenario = older_couple(disabled, head_age=50, spouse_age=40)
    assert not_enrolled_override(scenario, engine) == unenrolled("head")


@pytest.mark.parametrize(
    "threshold", ["min_age", "min_months_receiving_social_security_disability"]
)
def test_nonfinite_threshold_fails_without_planning_not_enrolled(threshold):
    scenario = older_couple(head_age=45, spouse_age=70)
    engine = make_engine()
    rules = engine.system.parameters.gov.hhs.medicare.eligibility
    getattr(rules, threshold).update(YEAR, np.nan)
    job = make_job(scenario, ["medicare_part_b_premium"], programs=["snap"])
    result = sweep.sweep_household(job, engine)
    assert not readings_of(result, "medicare_part_b_premium", "not_enrolled")
    summary = sweep.evaluate([result], frame([result]), {}).summary
    (invalid,) = summary["nonfinite_values"]
    assert invalid["source"] == "input"
    assert invalid["variable"] == f"gov.hhs.medicare.eligibility.{threshold}"
    assert invalid["value"] == "nan"
    assert sweep.exit_code(summary, strict=False, allow_baseline_mismatch=True) == 1


def test_not_enrolled_leaves_the_als_route_enrolled_where_the_engine_models_it():
    class AlsSimulation(FakeSimulation):
        def _v_has_als(self):
            return self._person("has_als", False).astype(bool)

        def _v_is_medicare_eligible(self):
            ssdi = self.calculate("social_security_disability", YEAR) > 0
            return super()._v_is_medicare_eligible() | (
                ssdi & self.calculate("has_als", YEAR)
            )

    als = {"social_security_disability": 12_000.0, "has_als": True}
    scenario = older_couple(als, head_age=50, spouse_age=40)
    engine = make_engine(AlsSimulation)
    engine.system.variables["has_als"] = SimpleNamespace()
    assert not_enrolled_override(scenario, engine) is None
    # Without an ALS route, zero months of SSDI leaves the head ineligible.
    assert not_enrolled_override(scenario) is None


def test_not_enrolled_tests_esrd_only_eligibility_despite_current_ssdi():
    class EsrdSimulation(FakeSimulation):
        def _v_meets_medicare_esrd_entitlement(self):
            return self._person("meets_medicare_esrd_entitlement", False).astype(bool)

        def _v_is_medicare_eligible(self):
            return super()._v_is_medicare_eligible() | self.calculate(
                "meets_medicare_esrd_entitlement", YEAR
            )

    scenario = older_couple(
        {
            "meets_medicare_esrd_entitlement": True,
            "social_security_disability": 12_000.0,
            "months_receiving_social_security_disability": 0,
        },
        head_age=50,
        spouse_age=40,
    )
    engine = make_engine(EsrdSimulation)
    engine.system.variables["meets_medicare_esrd_entitlement"] = SimpleNamespace()
    assert not_enrolled_override(scenario, engine) == unenrolled("head")


def test_locality_flags_are_discovered_from_the_installed_engine():
    flags = sweep.discover_locality_flags()
    assert {"in_nyc", "in_san_francisco", "in_denver"} <= set(flags)
    assert all(flag.startswith("in_") for flag in flags)
    # Indiana's state variables share the in_ prefix; none is a locality flag.
    assert "in_income_tax" not in flags


def test_ssdi_and_ssi_alternatives_target_the_right_people():
    head = {
        "is_tax_unit_head": True,
        "social_security_disability": 12_000.0,
    }
    spouse = Person(
        "spouse", 45, 0.0, {"is_tax_unit_spouse": True, "is_disabled": True}
    )
    scenario = make_scenario(head_inputs=head, income=0.0, spouse=spouse)
    result = sweep.sweep_household(
        make_job(
            scenario,
            [
                "months_receiving_social_security_disability",
                "meets_ssi_disability_criteria",
            ],
        ),
        make_engine(),
    )
    months = readings_of(result, "months_receiving_social_security_disability")[0]
    assert months["override"] == {
        "people": {"head": {"months_receiving_social_security_disability": 24}}
    }
    assert months["outputs"]["head_medicare_eligible"] == 1.0
    assert result["baseline"]["head_medicare_eligible"] == 0.0
    ssi = readings_of(result, "meets_ssi_disability_criteria")[0]
    assert ssi["override"] == {
        "people": {"spouse": {"meets_ssi_disability_criteria": True}}
    }
    assert ssi["outputs"]["ssi"] == 5_000.0


def test_combined_reading_applies_every_literal_reading_at_once():
    spouse = Person("spouse", 70, 0.0, {"is_tax_unit_spouse": True})
    scenario = make_scenario(spouse=spouse, income=90_000.0)
    result = sweep.sweep_household(make_job(scenario), make_engine())
    combined = readings_of(result, sweep.COMBINED_ESTIMATE)[0]
    assert combined["detail"]["parts"] == [
        "state_withheld_income_tax/zero",
        "local_sales_tax/zero",
        "medicare_part_b_premium/zero",
    ]
    assert combined["override"]["tax_unit"] == {
        "local_sales_tax": 0.0,
        "state_withheld_income_tax": 0.0,
    }
    assert combined["override"]["people"] == {
        "spouse": {"medicare_part_b_premium": 0.0}
    }


def test_combined_reading_is_skipped_when_one_literal_reading_or_none_applies():
    # Texas: no withholding estimate and no Medicare-age person, so only the local
    # sales tax reading changes anything and the combined reading would repeat it.
    result = sweep.sweep_household(make_job(make_scenario(state="TX")), make_engine())
    assert readings_of(result, sweep.COMBINED_ESTIMATE) == []


def test_identical_overrides_are_simulated_once():
    # Without refundable credits the net reading's fixed point is the liability's.
    scenario = make_scenario()
    result = sweep.sweep_household(
        make_job(scenario, ["state_withheld_income_tax"], combined=False),
        make_engine(),
    )
    liability = readings_of(result, "state_withheld_income_tax", "liability")[0]
    net = readings_of(result, "state_withheld_income_tax", "net")[0]
    assert liability["override"] == net["override"]
    # baseline + zero + the liability iterations; net reuses every one of them.
    assert result["simulations"] == 2 + liability["iterations"]
    assert FakeSimulation.instances == result["simulations"]


def test_reference_situation_uses_the_engine_names_and_the_fix_patch():
    """Scenario.to_pe_household renames manifest inputs to the engine's names and
    leaves out deleted ones; the fix module's patch runs on the result."""
    head = {"is_tax_unit_head": True, "partnership_se_income": 5_000.0}
    scenario = make_scenario(
        head_inputs=head, tax_unit_inputs={"first_home_mortgage_interest": 1.0}
    )

    def patch(situation, scenario):
        situation["tax_units"]["tax_unit"]["patched"] = {YEAR: 1}
        return situation

    situation = sweep.build_reference_situation(scenario, make_engine(), patch)
    head_inputs = situation["people"]["head"]
    assert "partnership_se_income" not in head_inputs
    assert head_inputs["partnership_self_employment_net_earnings"] == {YEAR: 5_000.0}
    tax_unit = situation["tax_units"]["tax_unit"]
    assert "first_home_mortgage_interest" not in tax_unit
    assert tax_unit["patched"] == {YEAR: 1}
    assert situation == patch(scenario.to_pe_household(), scenario)


def test_household_reports_local_taxes_for_the_scope_check():
    engine = make_engine(
        removed_local_components=("md_local_income_tax_before_refundable_credits",)
    )
    result = sweep.sweep_household(make_job(make_scenario(), ["county"]), engine)
    assert result["local_taxes"] == {
        "md_local_income_tax_before_refundable_credits": pytest.approx(0.0303 * 120_000)
    }
    assert result["removed_local_components"] == [
        "md_local_income_tax_before_refundable_credits"
    ]


# ---------------------------------------------------------------------------
# SALT paid: two system configurations, one amount
# ---------------------------------------------------------------------------


class StubSimulation:
    def __init__(self, values):
        self.values = values

    def calculate(self, variable, period):
        return np.array([self.values.get(variable, 0.0)])


@pytest.mark.parametrize("bad", [np.nan, np.inf])
def test_nonfinite_amount_cannot_be_cast_to_a_valid_flag(bad):
    variable = "free_school_meals_eligible"
    ctx = sweep.HouseholdContext(make_scenario(), {}, [variable], make_engine())
    values = ctx.outputs(StubSimulation({"free_school_meals": bad}))
    assert not np.isfinite(values[variable])


SALT_CONTEXTS = (
    sweep.HouseholdContext(make_scenario(), {}, [], make_engine()),
    sweep.HouseholdContext(
        make_scenario(),
        {},
        [],
        make_engine(
            aggregate_local_components=(
                "md_local_income_tax_before_refundable_credits",
                "nyc_income_tax_before_refundable_credits",
            ),
            remaining_local_components=(
                "md_local_income_tax_before_refundable_credits",
                "nyc_income_tax_before_refundable_credits",
                "nyc_refundable_credits",
            ),
        ),
    ),
)


@settings(max_examples=200, deadline=None)
@given(
    state=st.floats(min_value=0, max_value=1e5),
    md=st.floats(min_value=0, max_value=1e4),
    nyc=st.floats(min_value=0, max_value=1e4),
    refundable=st.floats(min_value=0, max_value=1e4),
    nyc_credits=st.floats(min_value=0, max_value=1e3),
    net=st.booleans(),
)
def test_salt_paid_is_the_same_with_or_without_the_scope_adapter(
    state, md, nyc, refundable, nyc_credits, net
):
    """With the adapter the state lists are state-only; without it they carry the
    local taxes and NYC's credits. Either way the amount paid is state tax plus
    Maryland county tax, less state refundable credits for the net reading."""
    common = {
        "md_local_income_tax_before_refundable_credits": md,
        "nyc_income_tax_before_refundable_credits": nyc,
        "nyc_refundable_credits": nyc_credits,
    }
    adapted, raw = SALT_CONTEXTS
    with_adapter = sweep.salt_income_tax_paid(
        adapted,
        StubSimulation(
            {
                **common,
                "state_income_tax_before_refundable_credits": state,
                "state_refundable_credits": refundable,
            }
        ),
        net=net,
    )
    without = sweep.salt_income_tax_paid(
        raw,
        StubSimulation(
            {
                **common,
                "state_income_tax_before_refundable_credits": state + md + nyc,
                "state_refundable_credits": refundable + nyc_credits,
            }
        ),
        net=net,
    )
    expected = max(0.0, state + md - (refundable if net else 0.0))
    assert with_adapter == pytest.approx(expected, abs=1e-6)
    assert without == pytest.approx(expected, abs=1e-6)


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------


def result_for(sid, baseline, readings, local_taxes=None):
    return {
        "scenario_id": sid,
        "state": "MD",
        "baseline": baseline,
        "local_taxes": local_taxes or {},
        "readings": readings,
        "simulations": 1 + len(readings),
        "aggregate_local_components": [],
        "removed_local_components": [],
        "remaining_local_components": [],
        "baseline_localities": [],
    }


def reading(
    estimate,
    name,
    outputs,
    kind=sweep.LITERAL,
    variant="",
    converged=True,
    localities=(),
    locality_outputs=(),
):
    return {
        "estimate": estimate,
        "reading": name,
        "kind": kind,
        "variant": variant,
        "override": {},
        "override_text": "",
        "noop": outputs is None,
        "converged": converged,
        "iterations": 1,
        "trace": [],
        "detail": {},
        "localities": list(localities),
        "locality_outputs": list(locality_outputs),
        "outputs": outputs,
    }


FED = "federal_income_tax_before_refundable_credits"
STATE = "state_income_tax_before_refundable_credits"


def frame(results):
    rows = {}
    for r in results:
        for variable, value in r["baseline"].items():
            rows[(r["scenario_id"], variable)] = value
    return pd.Series(rows)


def test_evaluate_marks_scored_excluded_and_acknowledged_moves():
    results = [
        result_for(
            "s1",
            {FED: 1_000.0, STATE: 500.0, "head_medicare_eligible": 0.0},
            [
                reading(
                    "state_withheld_income_tax",
                    "zero",
                    {FED: 1_400.0, STATE: 500.5, "head_medicare_eligible": 0.0},
                ),
                reading(
                    "months_receiving_social_security_disability",
                    "twenty_four_months",
                    {FED: 1_000.0, STATE: 500.0, "head_medicare_eligible": 1.0},
                    kind=sweep.ALTERNATIVE,
                ),
            ],
        ),
        result_for(
            "s2",
            {FED: 2_000.0},
            [reading("local_sales_tax", "zero", {FED: 2_002.0})],
        ),
        result_for(
            "s3",
            {FED: 3_000.0},
            [reading("county", "each_county", {FED: 3_050.0}, variant="X_MD")],
        ),
        result_for(
            "s4",
            {FED: 4_000.0},
            [
                reading(
                    "county",
                    "each_county",
                    {FED: 4_100.0},
                    variant="KINGS_COUNTY_NY",
                    localities=["in_nyc"],
                    locality_outputs=[FED],
                )
            ],
        ),
    ]
    exclusions = {
        ("s1", "head_medicare_eligible"): {
            "reason_code": "reference_depends_on_unlisted_input",
            "unlisted_input": "months_receiving_social_security_disability",
        },
        ("s2", FED): {"reason_code": "reference_engine_defect"},
    }
    known = {"status": "pending d999", "note": "The county awaits a ruling."}
    acknowledgements = {("s3", FED, "county", "*"): known}
    report = sweep.evaluate(results, frame(results), exclusions, acknowledgements)
    moves = report.moves.set_index(["scenario_id", "variable"])
    assert moves.loc[("s1", FED), "status"] == "scored"
    assert moves.loc[("s1", FED), "delta"] == pytest.approx(400.0)
    assert ("s1", STATE) not in moves.index  # 50 cents is within tolerance
    assert moves.loc[("s1", "head_medicare_eligible"), "status"] == (
        "excluded_same_input"
    )
    assert moves.loc[("s2", FED), "status"] == "excluded_other_reason"
    assert moves.loc[("s3", FED), "status"] == "acknowledged"
    assert moves.loc[("s3", FED), "acknowledged_status"] == "pending d999"
    assert moves.loc[("s4", FED), "status"] == "prompt_rules_out"
    assert report.summary["counts"] == {
        "scored": 1,
        "acknowledged": 1,
        "accepted": 0,
        "prompt_rules_out": 1,
        "excluded_same_input": 1,
        "excluded_other_reason": 1,
    }
    assert (
        sweep.exit_code(report.summary, strict=False, allow_baseline_mismatch=False)
        == 0
    )
    assert (
        sweep.exit_code(report.summary, strict=True, allow_baseline_mismatch=False) == 2
    )


def test_evaluate_marks_moves_to_an_accepted_answer():
    """An answer on one of the listed readings counts, so its move needs no record."""
    moves = {FED: 1_400.0, STATE: 700.0, "head_medicaid_eligible": 1.0}
    base = {FED: 1_000.0, STATE: 500.0, "head_medicaid_eligible": 0.0}
    results = [
        result_for(s, base, [reading("state_withheld_income_tax", "zero", moves)])
        for s in ("s1", "s2")
    ]
    outputs = [FED, "head_medicaid_eligible"]
    accepted = {
        "s1": sweep.AcceptedRows(outputs, [[1_000.0, 0.0], [1_401.0, 1.0]]),
        "s2": sweep.AcceptedRows(outputs, [[1_000.0, 0.0], [1_401.01, 1.0]]),
    }
    # The record says nothing of the state tax, so nothing clears until it is settled.
    report = sweep.evaluate(results, frame(results), {}, accepted=accepted)
    assert set(report.moves["status"]) == {"scored"}
    note = {"status": "pending d1234", "note": "x"}
    known = {(s, STATE, "*", "*"): note for s in ("s1", "s2")}
    report = sweep.evaluate(results, frame(results), {}, known, accepted=accepted)
    status = report.moves.set_index(["scenario_id", "variable"])["status"]
    assert status["s1", FED] == status["s1", "head_medicaid_eligible"] == "accepted"
    assert status["s1", STATE] == status["s2", STATE] == "acknowledged"
    # $1.01 from the nearest listed amount.
    assert status["s2", FED] == status["s2", "head_medicaid_eligible"] == "scored"
    assert report.summary["counts"]["accepted"] == 2
    assert report.summary["counts"]["scored"] == 2


@pytest.mark.parametrize(
    ("moves", "status"),
    [
        ({FED: 200.0, STATE: 200.0}, ["accepted", "accepted"]),
        # Each answer is on the list, and no reading has both.
        ({FED: 200.0, STATE: 100.0}, ["scored"]),
        ({FED: 100.0, STATE: 200.0}, ["scored"]),
        # Unmoved is within the tolerance: here it still has to fit the same row.
        ({FED: 200.0, STATE: 101.0}, ["scored"]),
        ({FED: 200.6, STATE: 199.4}, ["accepted", "accepted"]),
    ],
)
def test_one_accepted_combination_has_to_have_all_of_a_readings_answers(moves, status):
    base = {FED: 100.0, STATE: 100.0}
    results = [
        result_for("s1", base, [reading("state_withheld_income_tax", "zero", moves)])
    ]
    accepted = {
        "s1": sweep.AcceptedRows([FED, STATE], [[100.0, 100.0], [200.0, 200.0]])
    }
    report = sweep.evaluate(results, frame(results), {}, accepted=accepted)
    assert list(report.moves["status"]) == status
    code = sweep.exit_code(report.summary, strict=True, allow_baseline_mismatch=False)
    assert code == (2 if "scored" in status else 0)


@pytest.mark.parametrize(
    ("beside", "status"), [(100.9, "accepted"), (101.0005, "scored")]
)
def test_an_output_with_one_answer_has_to_be_right_beside_the_list(beside, status):
    """Within the tolerance of the engine's own $100.0005, $101.0005 is no move. It
    misses the published $100, so no model that answers so is right on everything."""
    base, moves = {FED: 100.0, STATE: 100.0005}, {FED: 200.0, STATE: beside}
    results = [
        result_for("s1", base, [reading("state_withheld_income_tax", "zero", moves)])
    ]
    published = pd.Series({("s1", FED): 100.0, ("s1", STATE): 100.0})
    accepted = {"s1": sweep.AcceptedRows([FED], [[100.0], [200.0]])}

    def statuses(exclusions=None, acknowledged=None):
        report = sweep.evaluate(
            results, published, exclusions or {}, acknowledged, accepted=accepted
        )
        return list(report.moves["status"])

    assert statuses() == [status]
    excluded = {("s1", STATE): {"reason_code": "reference_engine_defect"}}
    assert statuses(excluded) == ["accepted"]


def test_a_reading_that_lacks_an_output_clears_nothing():
    """What it doesn't say of the state tax can't be right, so its federal tax is no
    accepted answer, and the sweep fails and names what is missing."""
    accepted = {"s1": sweep.AcceptedRows([FED], [[100.0], [200.0]])}

    def swept(outputs, **more):
        entry = {**reading("state_withheld_income_tax", "zero", outputs), **more}
        results = [result_for("s1", {FED: 100.0, STATE: 100.0}, [entry])]
        summary = sweep.evaluate(results, frame(results), {}, accepted=accepted).summary
        code = sweep.exit_code(summary, strict=True, allow_baseline_mismatch=True)
        missing = [
            (entry["variable"], entry["value"], entry["reading"])
            for entry in summary["nonfinite_values"]
        ]
        counts = {k: v for k, v in summary["counts"].items() if v}
        return counts, missing, code

    assert swept({FED: 200.0, STATE: 100.0}) == ({"accepted": 1}, [], 0)
    lacks_state = (STATE, "missing", "zero")
    assert swept({FED: 200.0}) == ({"scored": 1}, [lacks_state], 1)
    both = [(FED, "missing", "zero"), lacks_state]
    for nothing in ({}, None):
        assert swept(nothing, noop=False) == ({}, both, 1)
    # One that changes nothing in the household isn't simulated.
    assert swept(None) == ({}, [], 0)


def test_a_move_is_measured_as_an_answer_is():
    for one, other, moved in (
        (1.64, 2.64, False),
        (255.26, 256.26, False),
        (100.0, 101.0000001, True),
        (0.0, 1.0, False),
        (float("nan"), 1.0, True),
    ):
        assert sweep.output_moved(one, other, binary=False) is moved
        assert sweep.output_moved(other, one, binary=False) is moved


def test_only_an_acknowledged_move_is_left_out_of_the_comparison():
    """An output that didn't move is compared whatever the list says. One the reading
    doesn't give fits no combination. What a locality flag moved is compared too: it
    has to be on the same row as the rest."""
    base, moves = {FED: 100.0, STATE: 100.0}, {FED: 200.0, STATE: 700.0}
    accepted = {
        "s1": sweep.AcceptedRows([FED, STATE], [[100.0, 100.0], [200.0, 200.0]])
    }
    one = reading("state_withheld_income_tax", "zero", moves)
    note = {"status": "pending d1234", "note": "x"}
    known = {("s1", STATE, "state_withheld_income_tax", "*"): note}

    def statuses(entry, acknowledged):
        results = [result_for("s1", base, [entry])]
        report = sweep.evaluate(
            results, frame(results), {}, acknowledged, accepted=accepted
        )
        return dict(zip(report.moves["variable"], report.moves["status"], strict=True))

    assert statuses(one, {}) == {FED: "scored", STATE: "scored"}
    assert statuses(one, known) == {FED: "accepted", STATE: "acknowledged"}
    for still in (100.0, 100.4):
        stays = {**one, "outputs": {FED: 200.0, STATE: still}}
        assert statuses(stays, known) == {FED: "scored"}
        every = {("s1", STATE, "*", "*"): note}
        assert statuses(stays, every) == {FED: "scored"}
    local = {**one, "localities": ["in_nyc"], "locality_outputs": [STATE]}
    assert statuses(local, {}) == {FED: "scored", STATE: "prompt_rules_out"}
    # Both amounts are on one row: the list accepts a household that lives there.
    local = {**local, "outputs": {FED: 200.0, STATE: 200.0}}
    assert statuses(local, {}) == {FED: "accepted", STATE: "prompt_rules_out"}
    short = {**one, "outputs": {FED: 200.0}}
    assert statuses(short, {}) == {FED: "scored"}


def test_evaluate_holds_a_reference_taken_from_the_law_to_the_engines_value():
    """The swept system has to give the engine's value. A move of that output needs a
    reason of its own: nobody has worked out what the law adds under the reading."""
    base, moves = {FED: 1_000.0, STATE: 100.0}, {FED: 1_400.0, STATE: 200.0}
    results = [
        result_for("s1", base, [reading("state_withheld_income_tax", "zero", moves)])
    ]
    published = pd.Series({("s1", FED): 1_945.0, ("s1", STATE): 100.0})
    rows = [[1_945.0, 100.0], [2_345.0, 200.0]]
    accepted = {"s1": sweep.AcceptedRows([FED, STATE], rows)}
    engine = {("s1", FED): 1_000.0}

    def statuses(acknowledged=None):
        report = sweep.evaluate(
            results,
            published,
            {},
            acknowledged,
            engine_values=engine,
            accepted=accepted,
        )
        assert not report.summary["baseline_scored_mismatches"]
        assert report.baseline.set_index("variable")["reference"][FED] == 1_945.0
        return dict(zip(report.moves["variable"], report.moves["status"], strict=True))

    assert statuses() == {FED: "scored", STATE: "scored"}
    note = {"status": "accepted d1234", "note": "26 U.S.C. 1 adds $945 here too"}
    known = {("s1", FED, "state_withheld_income_tax", "*"): note}
    assert statuses(known) == {FED: "acknowledged", STATE: "accepted"}
    # A note is what clears it: an entry without one clears nothing.
    known = {("s1", FED, "state_withheld_income_tax", "*"): {**note, "note": " "}}
    assert statuses(known) == {FED: "scored", STATE: "scored"}
    # However little the engine's value moves, the law's amount there isn't known.
    known = {("s1", FED, "state_withheld_income_tax", "*"): note}
    results[0]["readings"][0]["outputs"][FED] = 1_000.4
    assert statuses() == {FED: "scored", STATE: "scored"}
    assert statuses(known) == {FED: "acknowledged", STATE: "accepted"}
    # Where it doesn't move at all, its reference has to be the row's.
    results[0]["readings"][0]["outputs"][FED] = 1_000.0
    assert statuses() == statuses(known) == {STATE: "scored"}
    accepted = {"s1": sweep.AcceptedRows([FED, STATE], [rows[0], [1_945.0, 200.0]])}
    assert statuses() == {STATE: "accepted"}
    results[0]["readings"][0]["outputs"][FED] = 1_400.0
    # Without the ruling's record the difference is a mismatch and the move is open.
    plain = sweep.evaluate(results, published, {}, accepted=accepted)
    assert len(plain.summary["baseline_scored_mismatches"]) == 1
    assert set(plain.moves["status"]) == {"scored"}


@pytest.mark.parametrize("listed", [[], [FED], [FED, STATE]])
def test_a_reference_taken_from_the_law_never_moves_unseen(listed):
    """Whether it accepts several amounts, one beside an output with several, or one
    in a household that lists none, 80 cents need a note."""
    rows = {FED: (100.0, 200.0), STATE: (100.0, 101.5)}
    accepted = {}
    if listed:
        table = list(zip(*(rows[v] for v in listed), strict=True))
        accepted["s1"] = sweep.AcceptedRows(listed, table)
    published = pd.Series({("s1", FED): 100.0, ("s1", STATE): 100.0})
    note = {"status": "ruled d1234", "note": "The law adds $50 here too."}
    known = {("s1", STATE, "*", "*"): note}

    def swept(outputs, acknowledged=None, **more):
        entry = {**reading("state_withheld_income_tax", "zero", outputs), **more}
        report = sweep.evaluate(
            [result_for("s1", {FED: 100.0, STATE: 50.0}, [entry])],
            published,
            {},
            acknowledged,
            engine_values={("s1", STATE): 50.0},
            accepted=accepted,
        )
        status = dict(
            zip(report.moves["variable"], report.moves["status"], strict=True)
        )
        return status, sweep.exit_code(
            report.summary, strict=True, allow_baseline_mismatch=False
        )

    both, alone = {FED: 200.0, STATE: 50.8}, {FED: 100.0, STATE: 50.8}
    assert swept(both) == ({FED: "scored", STATE: "scored"}, 2)
    assert swept(alone) == ({STATE: "scored"}, 2)
    assert swept(alone, known) == ({STATE: "acknowledged"}, 0)
    fed, code = ("accepted", 0) if listed else ("scored", 2)
    assert swept(both, known) == ({FED: fed, STATE: "acknowledged"}, code)
    local = {"localities": ["in_nyc"], "locality_outputs": [STATE]}
    assert swept({FED: 100.0, STATE: 90.0}, **local) == ({STATE: "scored"}, 2)
    assert swept({FED: 100.0, STATE: 50.0}) == ({}, 0)


def test_law_engine_values_come_from_the_standing_corrections():
    def change(variable, **more):
        return {
            "scenario_id": "s1",
            "variable": variable,
            "to": 5.0,
            "authorities": ["26 U.S.C. 1"],
            **more,
        }

    meta = {
        "revisions": [
            {"kind": "engine_upgrade", "changed": [change("snap", engine_value=9.0)]},
            {
                "kind": "engine_upgrade",
                "changed": [
                    change(FED, engine_value=4.0),
                    change(STATE),
                    change("ssi", engine_value=3.0),
                ],
            },
        ]
    }
    assert sweep.law_engine_values(meta, [("s1", "ssi")]) == {("s1", FED): 4.0}
    assert sweep.law_engine_values({}, []) == {}


def test_accepted_rows_read_the_runs_record(tmp_path):
    assert sweep.accepted_rows(tmp_path) == {}
    record = {
        "households": [
            {
                "scenario_id": "s1",
                "facts": [
                    {
                        "fact": "Who paid the premium isn't stated.",
                        "outputs": [FED],
                        "readings": [
                            {"text": "The employer", "source": "26 U.S.C. 106(a)"},
                            {"text": "The worker", "source": "26 U.S.C. 213"},
                        ],
                    }
                ],
                "outputs": [FED],
                "rows": [
                    {"readings": [0], "values": [1_000.0]},
                    {"readings": [1], "values": [900.0]},
                ],
            }
        ]
    }
    path = tmp_path / "reference_readings.json"
    path.write_text(json.dumps(record))
    # A record the references being swept don't name is no record of theirs.
    with pytest.raises(ReferenceReadingError, match="names no record"):
        sweep.accepted_rows(tmp_path)
    named = {
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "households": 1,
        "outputs": 1,
    }
    meta = {"revisions": [{"accepted_readings": named}]}
    (rows,) = sweep.accepted_rows(tmp_path, meta).values()
    assert rows.outputs == (FED,)
    assert rows.has({FED: 900.0}) and rows.has({FED: 1_001.0})
    assert not rows.has({FED: 950.0}) and not rows.has({})
    (tmp_path / "reference_outputs.csv.meta.json").write_text(json.dumps(meta))
    assert set(sweep.accepted_rows(tmp_path)) == {"s1"}
    path.unlink()
    with pytest.raises(ReferenceReadingError, match="is missing"):
        sweep.accepted_rows(tmp_path, meta)


def test_evaluate_flags_baseline_mismatches_on_scored_outputs_only():
    results = [result_for("s1", {FED: 1_000.0, STATE: 10.0}, [])]
    reference = pd.Series({("s1", FED): 1_000.5, ("s1", STATE): 99.0})
    exclusions = {("s1", STATE): {"reason_code": "reference_engine_defect"}}
    report = sweep.evaluate(results, reference, exclusions)
    assert report.summary["baseline_scored_mismatches"] == [
        {
            "scenario_id": "s1",
            "variable": FED,
            "reference": 1_000.5,
            "baseline": 1_000.0,
        }
    ]
    assert report.summary["baseline_excluded_mismatches"] == 1
    summary = report.summary
    assert sweep.exit_code(summary, strict=False, allow_baseline_mismatch=False) == 1
    assert sweep.exit_code(summary, strict=False, allow_baseline_mismatch=True) == 0


@pytest.mark.parametrize("bad", [np.nan, np.inf])
@pytest.mark.parametrize("source", ["baseline", "reading"])
@pytest.mark.parametrize("excluded", [True, False])
@pytest.mark.parametrize("variable", [FED, "head_medicare_eligible"])
def test_nonfinite_outputs_always_fail_the_gate(bad, source, excluded, variable):
    key = ("s1", variable)
    exclusions = {key: {"reason_code": "excluded"}} if excluded else {}
    result = result_for(
        "s1",
        {variable: bad if source == "baseline" else 0.0},
        [
            reading(
                "local_sales_tax",
                "zero",
                {variable: bad if source == "reading" else 0.0},
            )
        ],
    )
    report = sweep.evaluate([result], pd.Series({key: 0.0}), exclusions)
    assert report.moves.empty
    assert report.readings["outputs_moved"].tolist() == [0]
    summary = report.summary
    assert not any(summary["counts"].values())
    (invalid,) = summary["nonfinite_values"]
    assert invalid["scenario_id"] == "s1"
    assert invalid["variable"] == variable
    assert invalid["source"] == source
    assert invalid["value"] == str(bad)
    if source == "reading":
        assert invalid["estimate"] == "local_sales_tax"
        assert invalid["reading"] == "zero"
    for allow in (True, False):
        assert sweep.exit_code(summary, strict=True, allow_baseline_mismatch=allow) == 1


@pytest.mark.parametrize("source", ["baseline", "reading"])
@pytest.mark.parametrize("bad", [0.4, 0.6, 2.0, -1.0])
def test_a_flag_other_than_zero_or_one_fails_the_gate(bad, source):
    flag = "head_medicare_eligible"
    base, value = (bad, 0.0) if source == "baseline" else (0.0, bad)
    entry = reading("local_sales_tax", "zero", {flag: value})
    result = result_for("s1", {flag: base}, [entry])
    report = sweep.evaluate([result], pd.Series({("s1", flag): 0.0}), {})
    (invalid,) = report.summary["nonfinite_values"]
    assert (invalid["source"], invalid["value"]) == (source, str(bad))
    assert report.moves.empty
    for allow in (True, False):
        code = sweep.exit_code(
            report.summary, strict=False, allow_baseline_mismatch=allow
        )
        assert code == 1


@pytest.mark.parametrize("amount", [np.inf, np.float32(np.inf)])
def test_nonfinite_detail_identifies_the_nested_key_path(amount):
    row = reading("local_sales_tax", "zero", {"snap": 0.0})
    row["detail"] = {"nested": [{"rent": amount}]}
    result = result_for("s1", {"snap": 0.0}, [row])
    (invalid,) = sweep._nonfinite_values(result)
    assert invalid["source"] == "detail"
    assert invalid["variable"] == "nested.0.rent"
    assert invalid["value"] == "inf"
    assert invalid["estimate"] == "local_sales_tax"
    assert invalid["reading"] == "zero"


@pytest.mark.parametrize("failure", ["scope_violations", "unconverged"])
def test_scope_and_convergence_gates_fail_independently(failure):
    local_taxes = {"nyc_income_tax_before_refundable_credits": 250.0}
    results = [
        result_for(
            "s1",
            {FED: 1.0},
            [
                reading(
                    "state_withheld_income_tax",
                    "liability",
                    {FED: 1.0},
                    converged=failure != "unconverged",
                )
            ],
            local_taxes=local_taxes if failure == "scope_violations" else {},
        )
    ]
    summary = sweep.evaluate(results, frame(results), {}).summary
    if failure == "scope_violations":
        assert summary["scope_violations"] == [
            {"scenario_id": "s1", "local_taxes": local_taxes}
        ]
        assert summary["unconverged"] == []
    else:
        assert summary["scope_violations"] == []
        assert summary["unconverged"] == [
            {
                "scenario_id": "s1",
                "estimate": "state_withheld_income_tax",
                "reading": "liability",
            }
        ]
    assert sweep.exit_code(summary, strict=False, allow_baseline_mismatch=False) == 1


def test_exclusion_names_inputs_matches_the_record_text():
    record = {"unlisted_input": "weekly_hours_worked_before_lsr and whether ..."}
    assert sweep.exclusion_names_inputs(record, ["weekly_hours_worked_before_lsr"])
    assert not sweep.exclusion_names_inputs(record, ["county"])
    assert not sweep.exclusion_names_inputs(None, ["county"])
    assert sweep.exclusion_names_inputs({"unlisted_input": "county"}, ["county"])
    fips = {"unlisted_input": "county_fips"}
    assert not sweep.exclusion_names_inputs(fips, ["county"])
    assert not sweep.exclusion_names_inputs(record, ["weekly_hours_worked"])
    prose = {"unlisted_input": "state income tax withheld or paid during 2026, ..."}
    inputs, texts = sweep._estimate_inputs("state_withheld_income_tax")
    assert sweep.exclusion_names_inputs(prose, inputs, texts)
    assert not sweep.exclusion_names_inputs(prose, inputs)


@pytest.mark.parametrize(
    "estimate, text",
    [
        ("medicare_part_b_premium", "Medicare enrollment date"),
        ("county", "county sales tax rate"),
        ("county", "county of residence (Indiana county income tax) rate"),
        ("state_withheld_income_tax", "state income tax withheld or paid during 2025"),
    ],
)
def test_exclusion_rejects_partial_prose_matches(estimate, text):
    assert not sweep.exclusion_names_inputs(
        {"unlisted_input": text}, *sweep._estimate_inputs(estimate)
    )


def test_exact_estimates_named_by_frozen_exclusions():
    """Check all records, including those naming multiple estimates or none. They are
    release 20261220's: a later one returns those outputs to scoring."""
    records = release_20261220.exclusions()
    assert len(records) == 143
    named = {
        (record["scenario_id"], record["variable"]): {
            e.id
            for e in sweep.ESTIMATES
            if sweep.exclusion_names_inputs(record, *sweep._estimate_inputs(e.id))
        }
        for record in records
    }
    ssdi = "months_receiving_social_security_disability"
    ssi = "meets_ssi_disability_criteria"
    hours = "weekly_hours_worked_before_lsr"
    withheld = "state_withheld_income_tax"
    premium = "medicare_part_b_premium"
    crp = "mn_renters_credit_qualifying_crp"
    assert {key: ids for key, ids in named.items() if ids} == {
        ("scenario_007", "head_medicare_eligible"): {ssdi},
        ("scenario_073", "head_medicare_eligible"): {ssdi},
        ("scenario_074", "head_medicare_eligible"): {ssdi},
        ("scenario_079", "head_medicare_eligible"): {ssdi},
        ("scenario_084", "head_medicare_eligible"): {ssdi},
        ("scenario_023", "snap"): {ssi},
        ("scenario_057", "snap"): {ssi},
        ("scenario_100", "snap"): {ssi},
        ("scenario_057", "ssi"): {ssi},
        ("scenario_064", "ssi"): {ssi},
        ("scenario_067", "ssi"): {ssi},
        ("scenario_023", "head_medicaid_eligible"): {ssi},
        ("scenario_056", "snap"): {hours},
        ("scenario_112", "snap"): {hours},
        ("scenario_022", FED): {withheld},
        ("scenario_081", FED): {withheld},
        ("scenario_114", FED): {withheld, premium},
        ("scenario_114", STATE): {premium},
        ("scenario_015", "local_income_tax"): {"county"},
        ("scenario_067", "local_income_tax"): {"county"},
        ("scenario_122", "state_refundable_credits"): {crp},
    }


def test_acknowledgements_require_the_key_fields(tmp_path):
    path = tmp_path / "ack.json"
    path.write_text(json.dumps({"acknowledged": [{"scenario_id": "s1"}]}))
    with pytest.raises(SystemExit):
        sweep.load_acknowledgements(path)
    path.write_text(
        json.dumps(
            {
                "acknowledged": [
                    {
                        "scenario_id": "s1",
                        "variable": FED,
                        "estimate": "county",
                        "status": "pending",
                        "note": "The county awaits a ruling.",
                    }
                ]
            }
        )
    )
    acknowledgements = sweep.load_acknowledgements(path)
    assert ("s1", FED, "county", "*") in acknowledgements
    assert sweep.load_acknowledgements(None) == {}
    assert sweep._acknowledgement_for(acknowledgements, "s1", FED, "county", "x")
    assert not sweep._acknowledgement_for(acknowledgements, "s1", FED, "other", "x")
    every = {("s1", FED, "*", "*"): {"status": "pending d963"}}
    assert sweep._acknowledgement_for(every, "s1", FED, "other", "x") == {
        "status": "pending d963"
    }


@pytest.mark.parametrize("note", [True, 1, None, " ", "...", "\u200b", ["x"]])
def test_an_acknowledgement_needs_a_note_in_words(tmp_path, note):
    entry = {"scenario_id": "s1", "variable": FED, "estimate": "*", "status": "x"}
    path = tmp_path / "ack.json"
    for wordless in ({**entry, "note": note}, entry):
        path.write_text(json.dumps({"acknowledged": [wordless]}))
        with pytest.raises(SystemExit, match="needs a note in words"):
            sweep.load_acknowledgements(path)
        moved = reading("county", "each_county", {FED: 9.0})
        results = [result_for("s1", {FED: 0.0}, [moved])]
        known = {("s1", FED, "*", "*"): wordless}
        report = sweep.evaluate(results, frame(results), {}, known)
        assert list(report.moves["status"]) == ["scored"]


def test_scope_lists_must_agree_across_workers():
    a = result_for("s1", {}, [])
    b = dict(a, removed_local_components=["nyc_income_tax_before_refundable_credits"])
    assert sweep.scope_lists([a, a]) == {key: [] for key in sweep.SCOPE_KEYS}
    assert sweep.scope_lists([b])["removed_local_components"] == [
        "nyc_income_tax_before_refundable_credits"
    ]
    with pytest.raises(RuntimeError):
        sweep.scope_lists([a, b])


@settings(max_examples=100, deadline=None)
@given(
    deltas=st.lists(
        st.floats(min_value=-50, max_value=50, allow_nan=False), min_size=1, max_size=6
    ),
    excluded=st.lists(st.booleans(), min_size=6, max_size=6),
)
def test_every_move_row_is_a_real_move_with_a_consistent_status(deltas, excluded):
    variables = [f"v{i}" for i in range(len(deltas))]
    baseline = {v: 100.0 for v in variables}
    outputs = {v: 100.0 + d for v, d in zip(variables, deltas)}
    results = [
        result_for("s1", baseline, [reading("local_sales_tax", "zero", outputs)])
    ]
    exclusions = {
        ("s1", v): {"reason_code": "reference_engine_defect"}
        for v, flag in zip(variables, excluded)
        if flag
    }
    report = sweep.evaluate(results, frame(results), exclusions)
    moved = {v for v, d in zip(variables, deltas) if abs(d) > 1.0}
    assert set(report.moves["variable"]) == moved
    for _, row in report.moves.iterrows():
        assert row["scored"] == (("s1", row["variable"]) not in exclusions)
        assert (row["status"] == "scored") == row["scored"]
        assert abs(row["delta"]) > 1.0


# ---------------------------------------------------------------------------
# Jobs, workers and the fix module
# ---------------------------------------------------------------------------


def test_build_jobs_puts_the_most_counties_first(monkeypatch):
    monkeypatch.setattr(
        sweep, "_county_count", lambda state: {"MD": 24, "CA": 58}.get(state, 0)
    )
    scenarios = scenario_manifest(
        [make_scenario("a", "TX"), make_scenario("b", "MD"), make_scenario("c", "CA")]
    )
    reference = pd.Series({(sid, FED): 0.0 for sid in ("a", "b", "c")})
    jobs = sweep.build_jobs(
        scenarios, reference, [FED, STATE], sweep.ESTIMATES, county_states=None
    )
    ids = [json.loads(j.scenario_json)["id"] for j in jobs]
    assert ids == ["c", "b", "a"]
    assert all(j.variables == (FED,) for j in jobs)
    md_only = sweep.build_jobs(
        scenarios, reference, [FED], sweep.ESTIMATES, county_states=frozenset({"MD"})
    )
    assert [json.loads(j.scenario_json)["id"] for j in md_only] == ["b", "a", "c"]


def test_run_jobs_builds_one_system_per_worker(monkeypatch):
    calls = {}

    class Done:
        def __init__(self, value):
            self.value = value

        def result(self):
            return self.value

    class FakePool:
        def __init__(self, max_workers, mp_context, initializer, initargs):
            calls.update(
                workers=max_workers,
                method=mp_context.get_start_method(),
                initializer=initializer,
                initargs=initargs,
                submitted=[],
            )

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def submit(self, fn, job):
            calls["submitted"].append((fn, job))
            return Done(
                {"scenario_id": job, "state": "MD", "simulations": 1, "seconds": 0}
            )

    monkeypatch.setattr(sweep, "ProcessPoolExecutor", FakePool)
    monkeypatch.setattr(sweep, "as_completed", lambda futures: reversed(futures))
    seen = []
    config = sweep.EngineConfig(fix_path=None)
    out = sweep.run_jobs(
        ["j1", "j2"], config, workers=3, progress=lambda d, t, r: seen.append((d, t))
    )
    assert [r["scenario_id"] for r in out] == ["j2", "j1"]
    assert seen == [(1, 2), (2, 2)]
    assert calls["workers"] == 3
    assert calls["method"] == "spawn"
    assert calls["initializer"] is sweep._init_worker
    assert calls["initargs"] == (config,)
    assert [fn for fn, _ in calls["submitted"]] == [sweep._run_job] * 2


def test_run_jobs_in_process_uses_the_same_worker_setup(monkeypatch):
    built = []

    def fake_build(config):
        built.append(config)
        return make_engine(), None

    monkeypatch.setattr(sweep, "build_engine", fake_build)
    job = make_job(make_scenario(), ["local_sales_tax"])
    out = sweep.run_jobs([job], sweep.EngineConfig(fix_path=None), workers=1)
    assert len(built) == 1
    assert out[0]["scenario_id"] == "scenario_test"


def test_fix_dir_and_module_load_with_their_support_files(tmp_path):
    fixes = tmp_path / "fixes"
    fixes.mkdir()
    (fixes / "part.py").write_text("VALUE = 7\n")
    (fixes / "notes.txt").write_text("not copied\n")
    (fixes / "main_fix.py").write_text(
        "import importlib.util, json\n"
        "from pathlib import Path\n"
        "spec = importlib.util.spec_from_file_location("
        "'part', Path(__file__).with_name('part.py'))\n"
        "part = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(part)\n"
        "TABLE = json.loads(Path(__file__).with_name('table.json').read_text())\n"
        "reform = None\n"
        "def patch(situation, scenario):\n"
        "    return situation\n"
    )
    support = tmp_path / "elsewhere" / "table.json"
    support.parent.mkdir()
    support.write_text(json.dumps({"rate": 0.2}))
    path = sweep.assemble_fix_dir(fixes / "main_fix.py", [support], tmp_path / "out")
    assert sorted(p.name for p in path.parent.iterdir()) == [
        "main_fix.py",
        "part.py",
        "table.json",
    ]
    module = sweep.load_fix_module(path)
    assert module.part.VALUE == 7
    assert module.TABLE == {"rate": 0.2}
    assert module.reform is None and callable(module.patch)


def test_composed_reform_runs_the_fix_then_removes_local_taxes():
    applied = []

    class FixReform:
        @staticmethod
        def apply(system):
            applied.append("fix")

    class FakeReformSystem:
        def __init__(self):
            self.parameters = fake_parameters(
                [
                    "md_income_tax_before_refundable_credits",
                    "ny_income_tax_before_refundable_credits",
                    "nyc_income_tax_before_refundable_credits",
                ]
            )

        def modify_parameters(self, fn):
            self.parameters = fn(self.parameters)

    composed, seen = sweep.compose_reform(FixReform, adapter=True)
    system = FakeReformSystem()
    composed.apply(system)
    # A second pass sees the scoped lists; the record keeps what the fix left.
    composed.apply(system)
    assert applied == ["fix", "fix"]
    assert seen["listed"] == ["nyc_income_tax_before_refundable_credits"]
    aggregate = system.parameters.gov.states.household
    assert aggregate.state_income_tax_before_refundable_credits("2026-01-01") == [
        "md_income_tax_before_refundable_credits",
        "ny_income_tax_before_refundable_credits",
    ]

    unadapted, seen = sweep.compose_reform(None, adapter=False)
    system = FakeReformSystem()
    unadapted.apply(system)
    assert seen["listed"] == ["nyc_income_tax_before_refundable_credits"]
    assert "nyc_income_tax_before_refundable_credits" in (
        system.parameters.gov.states.household.state_income_tax_before_refundable_credits(
            "2026-01-01"
        )
    )


# ---------------------------------------------------------------------------
# The command
# ---------------------------------------------------------------------------


def write_run(tmp_path, scenarios, engine, exclusions=(), *, programs=PROGRAMS):
    run = tmp_path / "run"
    run.mkdir()
    scenario_manifest(scenarios).to_csv(run / "scenarios.csv", index=False)
    rows = []
    for scenario in scenarios:
        job = make_job(scenario, [], programs=programs, combined=False)
        result = sweep.sweep_household(job, engine)
        for variable, value in result["baseline"].items():
            rows.append(
                {"scenario_id": scenario.id, "variable": variable, "value": value}
            )
    pd.DataFrame(rows).to_csv(run / "reference_outputs.csv", index=False)
    (run / "reference_outputs.csv.meta.json").write_text(
        json.dumps({"programs": programs})
    )
    (run / "reference_exclusions.json").write_text(
        json.dumps({"exclusions": list(exclusions)})
    )
    return run


def sweep_command(run, out):
    return [
        "policybench",
        "unlisted-input-sweep",
        "--run-dir",
        str(run),
        "--out-dir",
        str(out),
        "--workers",
        "1",
    ]


def sweep_args(run, out, *options):
    parser = argparse.ArgumentParser()
    sweep.add_arguments(parser)
    return parser.parse_args([*sweep_command(run, out)[2:], *options])


@pytest.mark.parametrize("bad", ["nan", "inf", "-inf", "-0.01"])
def test_invalid_tolerance_refused_by_parser_and_run(tmp_path, capsys, bad):
    parser = argparse.ArgumentParser()
    sweep.add_arguments(parser)
    argv = ["--out-dir", str(tmp_path)]
    with pytest.raises(SystemExit) as raised:
        parser.parse_args([*argv, f"--tolerance={bad}"])
    assert raised.value.code == 2
    assert "finite and nonnegative" in capsys.readouterr().err
    args = parser.parse_args([*argv, "--tolerance=0"])
    assert args.tolerance == 0
    args.tolerance = float(bad)
    with pytest.raises(SystemExit, match="finite and nonnegative"):
        sweep.run(args)


@pytest.mark.parametrize("amount", [0.0, 123.45, np.nan, np.inf, None])
def test_report_describes_the_actual_scope_check(tmp_path, monkeypatch, amount):
    component = "nyc_income_tax_before_refundable_credits"

    class LocalTax(FakeSimulation):
        def _v_local_income_tax(self):
            return np.array([670.55])

        def _v_nyc_income_tax_before_refundable_credits(self):
            return np.array([amount])

    engine = make_engine(LocalTax, removed_local_components=[component])
    if amount is None:
        del engine.system.variables[component]
    run = write_run(
        tmp_path,
        [make_scenario(state="IN")],
        engine,
        programs=PROGRAMS + ["local_income_tax"],
    )
    monkeypatch.setattr(sweep, "build_engine", lambda _: (engine, None))
    out = tmp_path / "out"
    args = sweep_args(
        run,
        out,
        "--estimate",
        "local_sales_tax",
        "--strict",
        "--allow-baseline-mismatch",
    )
    assert sweep.run(args) == (0 if amount == 0 else 1)
    text = (out / "report.md").read_text()
    summary = json.loads((out / "summary.json").read_text(), parse_constant=pytest.fail)
    assert "Baseline reproduces every scored reference: yes" in text
    assert "6 matching, 0 mismatched, 0 missing" in text
    assert "This invocation: 1 household, 2 simulations" in text
    assert "Restored from checkpoints: 0 households, 0 simulations" in text
    assert "Fixed points converged: none attempted" in text
    if amount == 0:
        baseline = pd.read_csv(out / "baseline.csv").set_index("variable")
        assert baseline.loc["local_income_tax", "baseline"] == 670.55
        assert (
            "Baseline amounts of local entries removed from or remaining in "
            "the scoped state lists: zero in every household"
        ) in text
        assert "Local taxes and credits at baseline" not in text
        assert "No moves observed" in text
        assert not summary["scope_violations"]
    else:
        assert "zero in every household" not in text
        shown = amount if amount is not None else "missing"
        assert f"scenario_test {component} = {shown}" in text
        assert summary["scope_violations"]
    if amount is None or np.isfinite(amount):
        assert "Nonfinite values: none" in text
        assert summary["nonfinite_values"] == []
    else:
        assert "Nonfinite values: 1" in text
        (invalid,) = summary["nonfinite_values"]
        assert invalid["variable"] == component
        assert invalid["source"] == "scope"
        assert invalid["value"] == str(amount)


def test_empty_program_expansion_has_no_reading_results(tmp_path, monkeypatch):
    class EarlyHeadStart(FakeSimulation):
        def _v_is_early_head_start_eligible(self):
            return self.calculate("age", YEAR) < 3

    engine = make_engine(EarlyHeadStart)
    scenarios = [
        make_scenario("scenario_000"),
        make_scenario("scenario_008", children=[Person("child1", 2, 0, {})]),
    ]
    run = write_run(
        tmp_path, scenarios, engine, programs=["person_early_head_start_eligible"]
    )
    out = tmp_path / "out"
    monkeypatch.setattr(sweep, "build_engine", lambda _: (engine, None))
    assert sweep.run(sweep_args(run, out, "--estimate", "local_sales_tax")) == 0
    readings = pd.read_csv(out / "readings.csv").set_index("scenario_id")
    assert readings["has_outputs"].to_dict() == {
        "scenario_000": False,
        "scenario_008": True,
    }
    (counts,) = json.loads((out / "summary.json").read_text())["per_reading"]
    assert counts["households_planned"] == 2
    assert counts["households_changed"] == counts["simulated_variants"] == 1
    assert (
        "| local_sales_tax | zero | literal | 1 | 1 |"
        in (out / "report.md").read_text()
    )


@pytest.mark.parametrize(
    "tolerance, code, text",
    [(129.0444, 2, "129.0444"), (129.04449, 0, "129.04449"), (1.0, 2, "1")],
)
def test_report_preserves_the_strict_threshold(
    tmp_path, monkeypatch, capsys, tolerance, code, text
):
    class SmallMove(FakeSimulation):
        def _v_snap(self):
            return np.array(
                [129.04443359375 if "local_sales_tax" in self.tax_unit else 0]
            )

    engine = make_engine(SmallMove)
    run = write_run(tmp_path, [make_scenario()], engine, programs=["snap"])
    out = tmp_path / "out"
    monkeypatch.setattr(sweep, "build_engine", lambda _: (engine, None))
    args = sweep_args(
        run,
        out,
        "--estimate",
        "local_sales_tax",
        "--strict",
        "--tolerance",
        str(tolerance),
    )
    assert sweep.run(args) == code
    threshold = f"more than ${text} for amounts"
    assert threshold in (out / "report.md").read_text()
    assert threshold in capsys.readouterr().out


@pytest.mark.parametrize(
    "estimate, variable, inputs",
    [
        (
            "months_receiving_social_security_disability",
            "social_security_disability",
            {"head": np.nan, "spouse": -np.inf},
        ),
        ("mortgage_origination_year", "first_home_mortgage_balance", {None: np.nan}),
        ("local_sales_tax", "local_sales_tax", {None: np.nan}),
    ],
)
def test_nonfinite_planning_inputs_fail_and_are_retried_on_resume(
    tmp_path, monkeypatch, estimate, variable, inputs
):
    scenario = make_scenario(
        spouse=Person("spouse", 45, 0, {"is_tax_unit_spouse": True})
    )
    engine = make_engine()
    run = write_run(tmp_path, [scenario], engine, programs=["snap"])
    out = tmp_path / "out"
    args = sweep_args(run, out, "--estimate", estimate, "--resume")
    monkeypatch.setattr(sweep, "build_engine", lambda _: (engine, None))
    with monkeypatch.context() as bad:
        bad.setattr(
            FakeSimulation,
            f"_v_{variable}",
            lambda self: np.array(list(inputs.values())),
        )
        if variable == "local_sales_tax":
            # Keep the reading detail finite. Only _baseline_value sees the NaN
            # when the combined plan compares the override with the baseline.
            bad.setattr(sweep.HouseholdContext, "total", lambda *args: 0.0)
        assert sweep.run(args) == 1
    summary = json.loads((out / "summary.json").read_text(), parse_constant=pytest.fail)
    invalid = summary["nonfinite_values"]
    assert len(invalid) == len(inputs)
    assert all(v["source"] == "input" and v["variable"] == variable for v in invalid)
    assert {v.get("person"): v["value"] for v in invalid} == {
        person: str(value) for person, value in inputs.items()
    }
    assert f"Nonfinite values: {len(inputs)}" in (out / "report.md").read_text()
    checkpoint = out / "households" / f"{scenario.id}.json"
    saved = json.loads(checkpoint.read_text(), parse_constant=pytest.fail)
    assert len(saved["nonfinite_values"]) == len(inputs)
    before = FakeSimulation.instances
    assert sweep.run(args) == 0
    assert FakeSimulation.instances > before


def test_overflowing_rent_detail_fails_and_is_saved_as_strict_json(
    tmp_path, monkeypatch
):
    scenario = make_scenario(
        state="MN", spouse=Person("spouse", 45, 0, {"is_tax_unit_spouse": True})
    )
    engine = make_engine()
    run = write_run(tmp_path, [scenario], engine, programs=["snap"])
    out = tmp_path / "out"
    args = sweep_args(run, out, "--estimate", "mn_renters_credit_qualifying_crp")
    monkeypatch.setattr(sweep, "build_engine", lambda _: (engine, None))
    monkeypatch.setattr(
        FakeSimulation, "_v_pre_subsidy_rent", lambda self: np.array([1e308, 1e308])
    )
    assert sweep.run(args) == 1
    summary = json.loads((out / "summary.json").read_text(), parse_constant=pytest.fail)
    (invalid,) = summary["nonfinite_values"]
    assert invalid["source"] == "detail"
    assert invalid["variable"] == "pre_subsidy_rent"
    assert invalid["value"] == "inf"
    (detail,) = pd.read_csv(out / "readings.csv")["detail"]
    assert json.loads(detail, parse_constant=pytest.fail) == {"pre_subsidy_rent": "inf"}
    checkpoint = out / "households" / f"{scenario.id}.json"
    assert "result" not in json.loads(
        checkpoint.read_text(), parse_constant=pytest.fail
    )


@pytest.mark.parametrize("source", ["baseline", "reading"])
def test_nonfinite_results_are_reported_and_retried_on_resume(
    tmp_path, monkeypatch, source
):
    scenario = make_scenario()
    engine = make_engine()
    exclusions = [
        {"scenario_id": scenario.id, "variable": "snap", "reason_code": "excluded"}
    ]
    run = write_run(tmp_path, [scenario], engine, exclusions)
    out = tmp_path / "out"
    args = sweep_args(
        run,
        out,
        "--estimate",
        "local_sales_tax",
        "--resume",
        "--allow-baseline-mismatch",
    )
    monkeypatch.setattr(sweep, "build_engine", lambda _: (engine, None))
    sweep_household = sweep.sweep_household

    def failed_household(job, engine, patch):
        result = sweep_household(job, engine, patch)
        outputs = (
            result["baseline"]
            if source == "baseline"
            else result["readings"][0]["outputs"]
        )
        outputs["snap"] = np.nan
        return result

    monkeypatch.setattr(sweep, "sweep_household", failed_household)
    assert sweep.run(args) == 1
    summary = json.loads((out / "summary.json").read_text(), parse_constant=pytest.fail)
    assert summary["nonfinite_values"][0]["source"] == source
    assert pd.read_csv(out / "moves.csv").empty
    assert not any(summary["counts"].values())
    report = (out / "report.md").read_text()
    assert "Nonfinite values: 1" in report
    if source == "baseline":
        assert "Every reference row recomputed: NO" in report
    json.loads((out / "households.json").read_text(), parse_constant=pytest.fail)
    checkpoint = out / "households" / f"{scenario.id}.json"
    json.loads(checkpoint.read_text(), parse_constant=pytest.fail)
    monkeypatch.setattr(sweep, "sweep_household", sweep_household)
    assert sweep.run(args) == 0
    assert (
        json.loads((out / "summary.json").read_text())["run"]["fresh_households"] == 1
    )


def test_command_writes_every_artifact_and_gates_on_scored_moves(
    tmp_path, monkeypatch, capsys
):
    from policybench.cli import main

    engine = make_engine()
    scenarios = [
        make_scenario(
            "scenario_a", "MD", tax_unit_inputs={"real_estate_taxes": 4_000.0}
        ),
        make_scenario(
            "scenario_b",
            "TX",
            income=40_000.0,
            tax_unit_inputs={"state_withheld_income_tax": 0},
        ),
    ]
    run = write_run(tmp_path, scenarios, engine)
    monkeypatch.setattr(sweep, "build_engine", lambda config: (engine, None))
    monkeypatch.setattr(sweep, "_county_count", lambda state: 3)
    out = tmp_path / "out"
    argv = sweep_command(run, out)
    monkeypatch.setattr("sys.argv", argv)
    main()
    for name in (
        "moves.csv",
        "readings.csv",
        "baseline.csv",
        "values.csv.gz",
        "summary.json",
        "households.json",
        "report.md",
    ):
        assert (out / name).exists(), name
    summary = json.loads((out / "summary.json").read_text())
    assert summary["baseline_scored_mismatches"] == []
    assert summary["counts"]["scored"] >= 1
    assert summary["run"]["fix_id"] == "baseline"
    assert {e["id"] for e in summary["estimates"]} == set(sweep.ESTIMATES_BY_ID)
    # The supplied zero makes all three withholding readings no-ops in Texas.
    readings = pd.read_csv(out / "readings.csv")
    values = pd.read_csv(out / "values.csv.gz")
    households = json.loads((out / "households.json").read_text())
    texas = next(h for h in households if h["scenario_id"] == "scenario_b")
    withholding = "state_withheld_income_tax"
    texan = readings[readings["state"] == "TX"]
    assert texan.loc[texan["estimate"] == withholding, "noop"].tolist() == [True] * 3
    assert set(values.loc[values["estimate"] == withholding, "scenario_id"]) == {
        "scenario_a"
    }
    assert all(r["estimate"] != withholding for r in texas["readings"])
    moves = pd.read_csv(out / "moves.csv")
    # Both households have no stated hours.
    assert set(
        moves[moves["estimate"] == "state_withheld_income_tax"]["scenario_id"]
    ) == {"scenario_a"}
    assert set(
        moves[moves["estimate"] == "weekly_hours_worked_before_lsr"]["variable"]
    ) == {"snap"}
    assert "Scored outputs that move" in capsys.readouterr().out

    monkeypatch.setattr("sys.argv", argv + ["--strict"])
    with pytest.raises(SystemExit) as raised:
        main()
    assert raised.value.code == 2

    acknowledged = tmp_path / "ack.json"
    acknowledged.write_text(
        json.dumps(
            {
                "acknowledged": [
                    {
                        "scenario_id": row.scenario_id,
                        "variable": row.variable,
                        "estimate": row.estimate,
                        "status": "pending",
                        "note": "It awaits a ruling.",
                    }
                    for row in moves.itertuples()
                ]
            }
        )
    )
    monkeypatch.setattr(
        "sys.argv", argv + ["--strict", "--acknowledged", str(acknowledged)]
    )
    main()


def test_resume_after_a_different_run_preserves_the_scored_move(tmp_path, monkeypatch):
    from policybench.cli import main

    engine = make_engine()
    scenario = make_scenario(
        "scenario_007",
        "ID",
        head_inputs={"is_tax_unit_head": True, "social_security_disability": 12_000.0},
    )
    run = write_run(tmp_path, [scenario], engine)
    monkeypatch.setattr(sweep, "build_engine", lambda config: (engine, None))
    out = tmp_path / "out"
    argv = sweep_command(run, out) + ["--strict", "--estimate"]
    ssdi = argv + ["months_receiving_social_security_disability"]
    monkeypatch.setattr("sys.argv", ssdi)
    with pytest.raises(SystemExit) as fresh:
        main()
    assert fresh.value.code == 2
    artifacts = {
        name: pd.read_csv(out / name)
        for name in ("baseline.csv", "readings.csv", "values.csv.gz", "moves.csv")
    }
    assert artifacts["moves.csv"]["variable"].tolist() == ["head_medicare_eligible"]

    # Overwrite the same household with a different job that finds no move.
    monkeypatch.setattr("sys.argv", argv + ["local_sales_tax"])
    main()
    assert pd.read_csv(out / "moves.csv").empty

    monkeypatch.setattr("sys.argv", ssdi + ["--resume"])
    with pytest.raises(SystemExit) as resumed:
        main()
    assert resumed.value.code == 2
    for name, expected in artifacts.items():
        pd.testing.assert_frame_equal(pd.read_csv(out / name), expected)


@pytest.mark.parametrize(
    "field, token",
    [
        ("seconds", "NaN"),
        ("seconds", "Infinity"),
        ("seconds", "-Infinity"),
        ("seconds", "1e999"),
        ("snap", "1e999"),
        ("withheld", "1e999"),
        ("withheld", "1" + "0" * 309),
        ("a reading without its answer", ""),
    ],
)
def test_an_invalid_checkpoint_is_simulated_again(tmp_path, monkeypatch, field, token):
    scenario = make_scenario()
    engine = make_engine()
    run = write_run(tmp_path, [scenario], engine, programs=["snap"])
    out = tmp_path / "out"
    args = sweep_args(run, out, "--estimate", "state_withheld_income_tax", "--resume")
    monkeypatch.setattr(sweep, "build_engine", lambda _: (engine, None))
    assert sweep.run(args) == 0
    checkpoint = out / "households" / f"{scenario.id}.json"
    saved = json.loads(checkpoint.read_text())
    result = saved["result"]
    if field == "withheld":
        net = readings_of(result, "state_withheld_income_tax", "net")[0]
        net["trace"][0]["withheld"] = "broken"
    elif field == "snap":
        result["baseline"]["snap"] = "broken"
    elif not token:
        del readings_of(result, "state_withheld_income_tax", "net")[0]["outputs"][
            "snap"
        ]
        saved["result_sha256"] = sweep._result_sha256(result)
    else:
        # Also reject overflow and invalid constants outside the scanned fields.
        result["seconds"] = "broken"
    checkpoint.write_text(json.dumps(saved).replace('"broken"', token))
    before = FakeSimulation.instances
    assert sweep.run(args) == 0
    assert FakeSimulation.instances > before
    json.loads(checkpoint.read_text(), parse_constant=pytest.fail)


def test_always_marks_the_readings_that_every_household_has():
    """This one works its stated hours, and nothing else about it applies."""
    head = {"is_tax_unit_head": True, "hours_worked_last_week": 40}
    engine = make_engine(county_states=frozenset({"MD"}))
    job = make_job(make_scenario(state="TX", head_inputs=head), combined=False)
    given = sweep.sweep_household(job, engine)["readings"]
    assert [(r["estimate"], r["reading"]) for r in given] == [
        (estimate.id, reading.id)
        for estimate in sweep.ESTIMATES
        for reading in estimate.readings
        if reading.always
    ]


@pytest.mark.parametrize(
    ("estimates", "lost", "sealed"),
    [
        # Every household has these, whatever the saved file says of itself.
        (["local_sales_tax"], "local_sales_tax", True),
        (["local_sales_tax", "state_withheld_income_tax"], "local_sales_tax", True),
        (["state_withheld_income_tax"], "state_withheld_income_tax", True),
        # Not every household has these, but the saved sha256 is of one that did.
        (["county"], "county", False),
        (["weekly_hours_worked_before_lsr"], "weekly_hours_worked_before_lsr", False),
        (
            ["local_sales_tax", "state_withheld_income_tax"],
            sweep.COMBINED_ESTIMATE,
            False,
        ),
        # A reading that is there and doesn't say what it moved.
        (["local_sales_tax"], None, False),
    ],
)
def test_a_restored_household_has_every_reading_it_was_asked_for(
    tmp_path, monkeypatch, estimates, lost, sealed
):
    """MOCK: any setting moves federal tax from $100 to $120. A saved household that
    lost a reading is simulated again, so the move still stops --strict."""

    class MovedTax(FakeSimulation):
        def _v_income_tax_before_refundable_credits(self):
            given = {*self.tax_unit, *self.household, *self.people[0]}
            return np.array([120.0 if given & set(sweep.ESTIMATES_BY_ID) else 100.0])

    engine = make_engine(MovedTax)
    run = write_run(tmp_path, [make_scenario()], engine, programs=[FED])
    out = tmp_path / "out"
    options = [option for name in estimates for option in ("--estimate", name)]
    args = sweep_args(run, out, *options, "--strict", "--resume")
    monkeypatch.setattr(sweep, "build_engine", lambda _: (engine, None))

    def exit_code_and_restored():
        code = sweep.run(args)
        summary = json.loads((out / "summary.json").read_text())
        return code, summary["run"]["restored_households"]

    assert exit_code_and_restored() == (2, 0)
    assert exit_code_and_restored() == (2, 1)
    path = out / "households" / "scenario_test.json"
    saved = json.loads(path.read_text())
    readings = saved["result"]["readings"]
    if lost is None:
        readings[0].update(noop=True, outputs=None)
    else:
        del readings[[reading["estimate"] for reading in readings].index(lost)]
    if sealed:
        saved["result_sha256"] = sweep._result_sha256(saved["result"])
    path.write_text(json.dumps(saved))
    assert exit_code_and_restored() == (2, 0)


def test_checkpoint_write_rejects_nonfinite_metadata(tmp_path):
    job = make_job(make_scenario())
    checkpoint = sweep.Checkpoint(tmp_path, {}, [job])
    result = result_for(job.scenario_id, {"snap": 0.0}, [])
    result["seconds"] = np.nan
    with pytest.raises(ValueError):
        checkpoint.save(result)


def test_checkpoint_requires_both_the_fingerprint_and_job(tmp_path):
    job = make_job(make_scenario("scenario_a"), ["county"], combined=False)
    checkpoint = sweep.Checkpoint(tmp_path, {"policybench_sha256": "current"}, [job])
    result = result_for("scenario_a", {FED: 10}, [])
    checkpoint.save(result)
    assert checkpoint.load() == {"scenario_a": result}
    path = tmp_path / "scenario_a.json"
    saved = json.loads(path.read_text())
    assert saved["job"] == {
        "scenario_json_sha256": hashlib.sha256(job.scenario_json.encode()).hexdigest(),
        "estimate_ids": ["county"],
        "combined": False,
        "tolerance": sweep.TOLERANCE,
        "variables": list(job.variables),
    }
    # A different household with the same id is a different job even if the
    # directory fingerprint matches.
    changed = make_job(
        make_scenario("scenario_a", income=0), ["county"], combined=False
    )
    assert sweep.Checkpoint(tmp_path, checkpoint.fingerprint, [changed]).load() == {}
    for stale in (
        {**saved, "fingerprint": {"policybench_sha256": "old"}},
        {**saved, "job": {**saved["job"], "combined": True}},
        result,  # Legacy files have no metadata.
    ):
        path.write_text(json.dumps(stale))
        assert checkpoint.load() == {}


def test_package_digest_changes_with_any_code_or_spec_file(tmp_path):
    package = tmp_path / "policybench"
    package.mkdir()
    for name in ("unlisted_input_sweep.py", "scenarios.py", "benchmark_specs.json"):
        (package / name).write_text("{}")
    digests = [sweep._folder_sha256(package)]
    assert digests == [sweep._folder_sha256(package)]
    for name in ("scenarios.py", "benchmark_specs.json"):
        (package / name).write_text("{ }")
        digests.append(sweep._folder_sha256(package))
    (package / "new.py").write_text("")
    digests.append(sweep._folder_sha256(package))
    assert len(set(digests)) == 4


def test_engine_digest_covers_paths_and_data_but_skips_bytecode(tmp_path, monkeypatch):
    engine = tmp_path / "fake_engine"
    engine.mkdir()
    (engine / "__init__.py").write_text("raise AssertionError('imported engine')")
    parameters = engine / "parameters"
    parameters.mkdir()
    rate = parameters / "rate.yaml"
    rate.write_text("rate: 1")
    cache = parameters / "__pycache__"
    cache.mkdir()
    bytecode = cache / "code.pyc"
    bytecode.write_bytes(b"old")
    monkeypatch.syspath_prepend(str(tmp_path))
    original = real_package_sha256("fake_engine")
    bytecode.write_bytes(b"new")
    assert sweep._folder_sha256(engine) == original
    rate.write_text("rate: 2")
    changed = sweep._folder_sha256(engine)
    assert changed != original
    rate.rename(parameters / "other.yaml")
    renamed = sweep._folder_sha256(engine)
    assert renamed != changed
    assert real_package_sha256("fake_engine") == renamed


@pytest.mark.parametrize("directory", [True, False])
def test_digest_records_link_text_and_target_contents(tmp_path, directory):
    package = tmp_path / "package"
    package.mkdir()
    entry = package / "entry"
    if directory:
        entry.mkdir()
    source = entry / "formula.py" if directory else entry
    source.write_text("x = 1")
    original = sweep._folder_sha256(package)
    target = entry.rename(tmp_path / "copy")
    entry.symlink_to(target, target_is_directory=directory)
    linked = sweep._folder_sha256(package)
    assert linked != original
    other = target.rename(tmp_path / "other")
    missing = sweep._folder_sha256(package)
    assert missing != linked
    assert sweep._folder_sha256(package) == missing
    entry.unlink()
    entry.symlink_to(other, target_is_directory=directory)
    relinked = sweep._folder_sha256(package)
    assert relinked != linked  # Same contents, different link text.
    external = other / "formula.py" if directory else other
    external.write_text("x = 2")
    assert sweep._folder_sha256(package) != relinked


def test_digest_records_direct_and_linked_fifos_without_reading(tmp_path, monkeypatch):
    package = tmp_path / "package"
    package.mkdir()
    # Fail immediately instead of blocking on a FIFO if the guard regresses.
    monkeypatch.setattr(sweep, "_sha256", lambda path: pytest.fail(f"Reading {path}"))
    empty = sweep._folder_sha256(package)
    os.mkfifo(package / "pipe")
    direct = sweep._folder_sha256(package)
    assert direct != empty

    target = tmp_path / "external"
    os.mkfifo(target)
    (package / "link").symlink_to(target)
    both = sweep._folder_sha256(package)
    assert both != direct
    assert both != empty
    assert sweep._folder_sha256(package) == both


@pytest.mark.parametrize("target", [".", "loop"])
def test_digest_terminates_on_directory_link_cycles(tmp_path, target):
    package = tmp_path / "package"
    package.mkdir()
    (package / "loop").symlink_to(target, target_is_directory=True)
    first = sweep._folder_sha256(package)
    assert sweep._folder_sha256(package) == first
    (package / "formula.py").write_text("x = 1")
    assert sweep._folder_sha256(package) != first


def test_digest_tells_a_dangling_link_from_a_link_to_an_empty_folder(tmp_path):
    package = tmp_path / "package"
    package.mkdir()
    target = tmp_path / "target"
    target.mkdir()
    (package / "entry").symlink_to(target, target_is_directory=True)
    empty = sweep._folder_sha256(package)
    target.rmdir()
    assert sweep._folder_sha256(package) != empty


def test_digest_reads_through_a_linked_package_folder(tmp_path):
    package = tmp_path / "package"
    package.mkdir()
    (package / "formula.py").write_text("x = 1")
    linked = tmp_path / "linked"
    linked.symlink_to(package, target_is_directory=True)
    assert sweep._folder_sha256(linked) == sweep._folder_sha256(package)
    (package / "formula.py").write_text("x = 2")
    assert sweep._folder_sha256(linked) == sweep._folder_sha256(package)


@pytest.mark.parametrize(
    "package", ["policybench", "policyengine_us", "policyengine_core"]
)
def test_resume_recomputes_after_an_engine_digest_change(
    tmp_path, monkeypatch, package, package_digests
):
    from policybench.cli import main

    engine = make_engine()
    run = write_run(tmp_path, [make_scenario()], engine)
    out = tmp_path / "out"
    argv = sweep_command(run, out) + ["--estimate", "local_sales_tax", "--resume"]
    monkeypatch.setattr("sys.argv", argv)
    monkeypatch.setattr(sweep, "build_engine", lambda config: (engine, None))
    main()
    first = FakeSimulation.instances
    main()
    assert FakeSimulation.instances == first
    package_digests[package] = "changed"
    # A fresh CLI process can load the changed package and recompute stale jobs.
    monkeypatch.setattr(sweep, "_LOADED_PACKAGE_DIGESTS", None)
    main()
    assert FakeSimulation.instances > first
    summary = json.loads((out / "summary.json").read_text())
    for name, digest in package_digests.items():
        assert summary["run"][f"{name}_sha256"] == digest


def test_serial_rerun_refuses_changed_packages(tmp_path, monkeypatch, package_digests):
    engine = make_engine()
    run = write_run(tmp_path, [make_scenario()], engine)
    monkeypatch.setattr(sweep, "build_engine", lambda _: (engine, None))
    options = ["--estimate", "local_sales_tax"]
    assert sweep.run(sweep_args(run, tmp_path / "first", *options)) == 0
    before = FakeSimulation.instances
    package_digests["policyengine_us"] = "changed"
    package_digests["policybench"] = "changed"
    out = tmp_path / "second"
    with pytest.raises(SystemExit, match="fresh process") as refused:
        sweep.run(sweep_args(run, out, *options))
    assert "policyengine_us" in str(refused.value)
    assert "policybench" in str(refused.value)
    assert "policyengine_core" not in str(refused.value)
    assert FakeSimulation.instances == before
    assert not out.exists()


@pytest.mark.parametrize(
    "package", ["policybench", "policyengine_us", "policyengine_core"]
)
def test_package_change_during_run_invalidates_fresh_checkpoints(
    tmp_path, monkeypatch, capsys, package, package_digests
):
    engine = make_engine()
    run = write_run(tmp_path, [make_scenario(s) for s in ("a", "b", "c")], engine)
    out = tmp_path / "out"
    args = sweep_args(run, out, "--estimate", "local_sales_tax", "--resume")
    monkeypatch.setattr(sweep, "build_engine", lambda _: (engine, None))
    args.scenario = ["a"]
    assert sweep.run(args) == 0

    original = package_digests[package]

    def change_package(config):
        package_digests[package] = "changed"
        return engine, None

    args.scenario = None
    monkeypatch.setattr(sweep, "build_engine", change_package)
    assert sweep.run(args) == 1
    error = capsys.readouterr().err
    assert package in error and "changed" in error
    failure = json.loads((out / "summary.json").read_text())
    assert failure["exit_code"] == 1
    assert package in failure["error"]
    assert failure["error"] in (out / "report.md").read_text()
    for sid in ("b", "c"):
        saved = json.loads((out / "households" / f"{sid}.json").read_text())
        assert "result" not in saved
        assert package in saved["error"]

    package_digests[package] = original
    monkeypatch.setattr(sweep, "build_engine", lambda _: (engine, None))
    first = FakeSimulation.instances
    with pytest.raises(SystemExit, match="fresh process"):
        sweep.run(args)
    assert FakeSimulation.instances == first

    monkeypatch.setattr(sweep, "_LOADED_PACKAGE_DIGESTS", None)
    assert sweep.run(args) == 0
    assert FakeSimulation.instances - first == 4
    meta = json.loads((out / "summary.json").read_text())["run"]
    assert meta["fresh_households"] == 2
    assert meta["restored_households"] == 1


def test_resume_uses_the_manifest_and_reference_bytes_that_were_parsed(
    tmp_path, monkeypatch
):
    engine = make_engine()
    run = write_run(
        tmp_path, [make_scenario()], engine, programs=["person_medicare_eligible"]
    )
    manifest = run / "scenarios.csv"
    reference = run / "reference_outputs.csv"
    reference_bytes = reference.read_bytes()
    exclusions = run / "reference_exclusions.json"
    exclusions_digest = hashlib.sha256(exclusions.read_bytes()).hexdigest()
    original = {
        "scenarios_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "reference_sha256": hashlib.sha256(reference_bytes).hexdigest(),
    }
    changed = make_scenario(
        head_inputs={"is_tax_unit_head": True, "social_security_disability": 12_000}
    )
    out = tmp_path / "out"
    args = sweep_args(
        run,
        out,
        "--estimate",
        "months_receiving_social_security_disability",
        "--resume",
        "--strict",
    )
    monkeypatch.setattr(sweep, "build_engine", lambda _: (engine, None))
    build_jobs = sweep.build_jobs

    def replace_files(*args, **kwargs):
        jobs = build_jobs(*args, **kwargs)
        scenario_manifest([changed]).to_csv(manifest, index=False)
        reference.write_bytes(reference_bytes + b"\n")
        exclusions.write_bytes(exclusions.read_bytes() + b"\n")
        return jobs

    monkeypatch.setattr(sweep, "build_jobs", replace_files)
    assert sweep.run(args) == 0
    meta = json.loads((out / "summary.json").read_text())["run"]
    fingerprint = json.loads((out / "households/_fingerprint.json").read_text())
    for key, digest in original.items():
        assert meta[key] == fingerprint[key] == digest
    assert meta["exclusions_sha256"] == exclusions_digest

    monkeypatch.setattr(sweep, "build_jobs", build_jobs)
    reference.write_bytes(reference_bytes)
    first = FakeSimulation.instances
    assert sweep.run(args) == 2
    assert FakeSimulation.instances > first
    assert pd.read_csv(out / "moves.csv")["variable"].tolist() == [
        "head_medicare_eligible"
    ]


def test_command_resumes_from_the_households_a_stopped_run_saved(tmp_path, monkeypatch):
    from policybench.cli import main

    engine = make_engine()
    scenarios = [
        make_scenario(
            "scenario_a", "MD", tax_unit_inputs={"real_estate_taxes": 4_000.0}
        ),
        make_scenario("scenario_b", "TX", income=40_000.0),
    ]
    run = write_run(tmp_path, scenarios, engine)
    monkeypatch.setattr(sweep, "_county_count", lambda state: 3)
    out = tmp_path / "out"
    fixes = tmp_path / "fixes"
    fixes.mkdir()
    for name in ("one.py", "two.py"):
        (fixes / name).write_text("reform = None\n")
    argv = sweep_command(run, out) + ["--fix", str(fixes / "one.py")]
    monkeypatch.setattr(sweep, "build_engine", lambda config: (engine, None))
    monkeypatch.setattr("sys.argv", argv)
    main()
    saved = sorted(p.name for p in (out / "households").iterdir())
    assert saved == ["_fingerprint.json", "scenario_a.json", "scenario_b.json"]
    household = json.loads((out / "households/scenario_a.json").read_text())
    assert household["fingerprint"]["policybench_sha256"] == sweep._package_sha256()
    first = pd.read_csv(out / "moves.csv")

    # A stopped run left one household: the resume runs only the other.
    (out / "households" / "scenario_b.json").unlink()
    built = []

    def counting_build(config):
        built.append(config)
        return engine, None

    monkeypatch.setattr(sweep, "build_engine", counting_build)
    monkeypatch.setattr("sys.argv", argv + ["--resume"])
    main()
    assert len(built) == 1
    pd.testing.assert_frame_equal(pd.read_csv(out / "moves.csv"), first)
    summary = json.loads((out / "summary.json").read_text())
    assert summary["run"]["fresh_households"] == 1
    assert summary["run"]["restored_households"] == 1
    restored = household["result"]["simulations"]
    assert summary["run"]["restored_simulations"] == restored
    assert summary["run"]["fresh_simulations"] == summary["simulations"] - restored

    # Everything saved: nothing runs, not even a system build.
    built.clear()
    main()
    assert built == []
    pd.testing.assert_frame_equal(pd.read_csv(out / "moves.csv"), first)
    summary = json.loads((out / "summary.json").read_text())
    assert summary["run"]["fresh_households"] == 0
    assert summary["run"]["fresh_simulations"] == 0
    assert summary["run"]["restored_households"] == 2
    assert summary["run"]["restored_simulations"] == summary["simulations"]
    assert summary["run"]["workers"] == 0
    text = (out / "report.md").read_text()
    assert "This invocation: 0 households, 0 simulations" in text
    assert (
        f"Restored from checkpoints: 2 households, {summary['simulations']} simulations"
        in text
    )
    assert "Baseline reproduces every scored reference: yes" in text

    # Narrowing the selection reuses only the selected household.
    monkeypatch.setattr("sys.argv", argv + ["--resume", "--scenario", "scenario_b"])
    main()
    assert built == []
    assert set(pd.read_csv(out / "baseline.csv")["scenario_id"]) == {"scenario_b"}
    assert json.loads((out / "summary.json").read_text())["households"] == 1

    # Both modules were copied in both runs, so the file hashes are identical.
    argv = sweep_command(run, out) + ["--fix", str(fixes / "two.py"), "--resume"]
    monkeypatch.setattr("sys.argv", argv)
    main()
    assert len(built) == 1
    assert Path(built.pop().fix_path).name == "two.py"

    # A new requested output must be simulated and appear in the baseline.
    reference = run / "reference_outputs.csv"
    extra = {"scenario_id": "scenario_a", "variable": "local_income_tax", "value": 0}
    pd.concat([pd.read_csv(reference), pd.DataFrame([extra])]).to_csv(
        reference, index=False
    )
    (run / "reference_outputs.csv.meta.json").write_text(
        json.dumps({"programs": PROGRAMS + ["local_income_tax"]})
    )
    main()
    assert len(built) == 1
    baseline = pd.read_csv(out / "baseline.csv").set_index(["scenario_id", "variable"])
    assert baseline.loc[("scenario_a", "local_income_tax"), "baseline"] == 0
    summary = json.loads((out / "summary.json").read_text())
    assert summary["reference_rows_not_recomputed"] == []


def test_a_resumed_sweep_reuses_nothing_from_a_fix_that_rests_on_other_files(
    tmp_path, monkeypatch, capsys
):
    """``<fix>_sources.py`` is asked before a saved household is read, with the
    references' own sidecar and the hashes of the files being swept."""
    from policybench.cli import main

    engine = make_engine()
    run = write_run(tmp_path, [make_scenario("scenario_b", "TX", income=1.0)], engine)
    out, fixes = tmp_path / "out", tmp_path / "fixes"
    fixes.mkdir()
    (fixes / "one.py").write_text("reform = None\n")
    pin = tmp_path / "pin.txt"
    pin.write_text("first")
    (fixes / "one_sources.py").write_text(
        "from pathlib import Path\n"
        "def sources(meta, swept):\n"
        f"    text = Path({str(pin)!r}).read_text()\n"
        "    if text == 'wrong':\n"
        "        raise ValueError('another build')\n"
        "    programs = str(len(meta['programs']))\n"
        "    return {'pin.txt': text, 'programs': programs, **swept}\n"
    )
    swept = {
        f"{name}_sha256": hashlib.sha256((run / file).read_bytes()).hexdigest()
        for name, file in (
            ("scenarios", "scenarios.csv"),
            ("reference", "reference_outputs.csv"),
            ("exclusions", "reference_exclusions.json"),
        )
    }
    built = []

    def counting_build(config):
        built.append(config)
        return engine, None

    monkeypatch.setattr(sweep, "build_engine", counting_build)
    argv = [*sweep_command(run, out), "--fix", str(fixes / "one.py"), "--resume"]
    monkeypatch.setattr("sys.argv", argv)
    for text, times in (("first", 1), ("first", 1), ("second", 2)):
        pin.write_text(text)
        main()
        assert len(built) == times
        summary = json.loads((out / "summary.json").read_text())["run"]
        assert summary["fix_sources_sha256"] == {
            "pin.txt": text,
            "programs": str(len(PROGRAMS)),
            **swept,
        }
    pin.write_text("wrong")
    with pytest.raises(SystemExit, match="one_sources.py: another build"):
        main()
    assert len(built) == 2
    assert sweep.fix_sources(tmp_path / "plain.py", {}, {}) == {}


@pytest.mark.parametrize(
    "fault", ["another amount", "another exclusion", "no exclusions"]
)
def test_a_release_sweep_takes_only_its_builds_references_and_exclusions(
    tmp_path, monkeypatch, capsys, fault
):
    """The release's own ``board_release_sources.py``, on a MOCK build. The run keeps
    the build's sidecar. One amount is a law's, so the baseline is held to the engine's
    own value and would let any other through."""
    import policybench
    from policybench.cli import main

    engine = make_engine()
    run = write_run(tmp_path, [make_scenario("s1", "TX", income=1.0)], engine)
    key, record = run / "reference_outputs.csv", run / "reference_exclusions.json"
    rows = pd.read_csv(key).set_index("variable")
    change = {
        "scenario_id": "s1",
        "variable": "snap",
        "authorities": ["MOCK"],
        "engine_value": rows.loc["snap", "value"],
    }

    def publish(amount):
        rows.loc["snap", "value"] = amount
        rows.reset_index().to_csv(key, index=False)

    publish(change["engine_value"] + 12)
    fixes, root = tmp_path / "fixes", tmp_path / "checkout"
    fixes.mkdir()
    (fixes / "one.py").write_text("reform = None\n")
    source = RELEASE_AUDIT / "fixes/board_release_sources.py"
    (fixes / "one_sources.py").write_bytes(source.read_bytes())
    pins = {}
    for name in ("build_references_upgrade.py", "board_exclusions.py"):
        path = root / RELEASE_AUDIT.relative_to(ROOT) / "scripts" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
        pins[name] = hashlib.sha256(name.encode()).hexdigest()
    revision = {
        "kind": "engine_upgrade",
        "engine_version": f"policyengine-us {version('policyengine-us')}",
        "changed": [change],
        "fix_modules": [],
        "provenance": {
            "builder_sha256": pins["build_references_upgrade.py"],
            "importer_sha256": pins["board_exclusions.py"],
            "harness": str(path.relative_to(root)),
            "harness_sha256": pins["board_exclusions.py"],
            "policyengine_core": version("policyengine-core"),
        },
    }
    meta = {
        "programs": PROGRAMS,
        "reference_csv_sha256": hashlib.sha256(key.read_bytes()).hexdigest(),
        "revisions": [revision],
    }
    Path(f"{key}.meta.json").write_text(json.dumps(meta))
    build = path.parents[1] / "reference-build"
    build.mkdir()
    for file in (Path(f"{key}.meta.json"), record):
        (build / file.name).write_bytes(file.read_bytes())
    monkeypatch.setattr(policybench, "__file__", str(root / "policybench/__init__.py"))
    built = []

    def counting_build(config):
        built.append(config)
        return engine, None

    monkeypatch.setattr(sweep, "build_engine", counting_build)
    argv = [*sweep_command(run, tmp_path / "out"), "--fix", str(fixes / "one.py")]
    monkeypatch.setattr("sys.argv", [*argv, "--resume"])
    main()
    assert len(built) == 1
    if fault == "another amount":
        publish(50_000.0)
    elif fault == "another exclusion":
        entry = {"scenario_id": "s1", "variable": "ssi", "reason_code": "MOCK"}
        record.write_text(json.dumps({"exclusions": [entry]}))
    else:
        record.unlink()
    what = "outputs.csv" if fault == "another amount" else "exclusions.json"
    with pytest.raises(SystemExit, match=f"reference_{what} .* isn't the build's"):
        main()
    assert len(built) == 1


@pytest.mark.parametrize("source", ["unplanned", "worker", "empty"])
def test_command_fails_when_a_reference_row_is_not_recomputed(
    tmp_path, monkeypatch, capsys, source
):
    from policybench.cli import main

    engine = make_engine()
    run = write_run(tmp_path, [make_scenario("scenario_a", "TX")], engine)
    reference = pd.read_csv(run / "reference_outputs.csv")
    missing = "tanf" if source == "unplanned" else "snap"
    if source == "unplanned":
        extra = {"scenario_id": "scenario_a", "variable": missing, "value": 0.0}
        pd.concat([reference, pd.DataFrame([extra])]).to_csv(
            run / "reference_outputs.csv", index=False
        )
    else:
        if source == "empty":
            reference[reference["variable"] == missing].to_csv(
                run / "reference_outputs.csv", index=False
            )
        # The job requests SNAP, but the worker returns no SNAP baseline.
        sweep_household = sweep.sweep_household

        def incomplete_household(job, engine, patch):
            result = sweep_household(job, engine, patch)
            del result["baseline"][missing]
            if source == "worker":
                for reading in result["readings"]:
                    if reading["outputs"] is not None:
                        del reading["outputs"][missing]
            return result

        monkeypatch.setattr(sweep, "sweep_household", incomplete_household)
    monkeypatch.setattr(sweep, "build_engine", lambda config: (engine, None))
    monkeypatch.setattr(sweep, "_county_count", lambda state: 0)
    out = tmp_path / "out"
    argv = sweep_command(run, out) + ["--estimate", "local_sales_tax"]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as raised:
        main()
    assert raised.value.code == 1
    summary = json.loads((out / "summary.json").read_text())
    assert summary["reference_rows_not_recomputed"] == [["scenario_a", missing]]
    assert not summary["baseline_scored_mismatches"]
    assert not summary["scope_violations"]
    assert not summary["unconverged"]
    assert not summary["counts"]["scored"]
    assert "Every reference row recomputed: NO" in capsys.readouterr().out
    text = (out / "report.md").read_text()
    assert "Baseline reproduces every scored reference: NO" in text
    assert f"{summary['scored_outputs']} matching, 0 mismatched, 1 missing" in text
    assert summary["baseline_scored_missing"] == [["scenario_a", missing]]
    if source == "worker":
        monkeypatch.setattr("sys.argv", argv + ["--resume"])
        monkeypatch.setattr(sweep, "build_engine", lambda _: pytest.fail("recomputed"))
        with pytest.raises(SystemExit) as resumed:
            main()
        assert resumed.value.code == 1
        assert "Every reference row recomputed: NO" in capsys.readouterr().out


def test_frozen_manifest_and_reference_have_unique_matching_ids():
    run = ROOT / sweep.DEFAULT_RUN_DIR
    scenarios, reference, _ = sweep._load_inputs(
        run / "scenarios.csv", run / "reference_outputs.csv"
    )
    assert len(scenarios) == scenarios["scenario_id"].nunique() == 100
    assert set(scenarios["scenario_id"]) == set(reference.index.get_level_values(0))


@pytest.mark.parametrize("scenarios_suffix", ["", ".gz"])
@pytest.mark.parametrize("reference_suffix", ["", ".gz"])
def test_csv_overrides_hash_the_original_bytes(
    tmp_path, monkeypatch, scenarios_suffix, reference_suffix
):
    engine = make_engine()
    run = write_run(tmp_path, [make_scenario()], engine)
    out = tmp_path / "out"
    monkeypatch.setattr(sweep, "build_engine", lambda _: (engine, None))

    def override(filename, suffix):
        data = (run / filename).read_bytes()
        path = tmp_path / (filename + suffix)
        path.write_bytes(gzip.compress(data) if suffix else data)
        return path

    scenarios = override("scenarios.csv", scenarios_suffix)
    reference = override("reference_outputs.csv", reference_suffix)
    Path(f"{reference}.meta.json").write_bytes(
        (run / "reference_outputs.csv.meta.json").read_bytes()
    )
    args = sweep_args(
        run,
        out,
        "--scenarios",
        str(scenarios),
        "--reference",
        str(reference),
        "--estimate",
        "local_sales_tax",
    )
    assert sweep.run(args) == 0
    meta = json.loads((out / "summary.json").read_text())["run"]
    assert (
        meta["scenarios_sha256"] == hashlib.sha256(scenarios.read_bytes()).hexdigest()
    )
    assert (
        meta["reference_sha256"] == hashlib.sha256(reference.read_bytes()).hexdigest()
    )


def test_a_sweep_of_references_that_lost_their_record_is_refused(tmp_path):
    """The sidecar the sweep reads is the one beside the references it is given."""
    run = write_run(tmp_path, [make_scenario()], make_engine())
    path = run / "reference_outputs.csv.meta.json"
    named = {"sha256": "MOCK", "households": 1, "outputs": 1}
    meta = json.loads(path.read_text())
    meta["revisions"] = [{"accepted_readings": named}]
    path.write_text(json.dumps(meta))
    with pytest.raises(ReferenceReadingError, match="is missing, and the reference"):
        sweep.run(sweep_args(run, tmp_path / "out"))


@pytest.mark.parametrize(
    "filename, key",
    [
        ("scenarios.csv", "scenario_id"),
        ("reference_outputs.csv", "scenario_id"),
        ("reference_outputs.csv", "variable"),
    ],
)
@pytest.mark.parametrize("value", ["", "  \t ", None])
def test_missing_or_blank_identity_is_refused(tmp_path, filename, key, value):
    run = write_run(tmp_path, [make_scenario()], make_engine())
    path = run / filename
    rows = pd.read_csv(path)
    if value is None:
        del rows[key]
    else:
        rows.loc[0, key] = value
        if filename == "scenarios.csv":
            data = json.loads(rows.loc[0, "scenario_json"])
            data["id"] = value
            rows.loc[0, "scenario_json"] = json.dumps(data)
    rows.to_csv(path, index=False)
    with pytest.raises(SystemExit, match=f"Missing .*{key}"):
        sweep._load_inputs(run / "scenarios.csv", run / "reference_outputs.csv")


def test_numeric_looking_ids_stay_distinct(tmp_path, monkeypatch):
    engine = make_engine()
    run = write_run(tmp_path, [make_scenario("007"), make_scenario("7")], engine)
    out = tmp_path / "out"
    monkeypatch.setattr(sweep, "build_engine", lambda _: (engine, None))
    assert sweep.run(sweep_args(run, out, "--estimate", "local_sales_tax")) == 0
    baseline = pd.read_csv(out / "baseline.csv", dtype={"scenario_id": str})
    assert set(baseline["scenario_id"]) == {"007", "7"}


@pytest.mark.parametrize(
    "issue, message",
    [
        ("duplicate", "Duplicate scenario_id.*scenario_b"),
        ("mismatch", "scenario_b.*scenario_c.*scenario_json"),
        ("reference", "Duplicate scenario_id, variable.*scenario_b"),
    ],
)
def test_command_checks_identity_before_selection(
    tmp_path, monkeypatch, issue, message
):
    from policybench.cli import main

    scenarios = [make_scenario("scenario_a"), make_scenario("scenario_b")]
    run = write_run(tmp_path, scenarios, make_engine())
    path = run / ("reference_outputs.csv" if issue == "reference" else "scenarios.csv")
    rows = pd.read_csv(path)
    if issue == "mismatch":
        data = json.loads(rows.loc[1, "scenario_json"])
        data["id"] = "scenario_c"
        rows.loc[1, "scenario_json"] = json.dumps(data)
    else:
        rows = pd.concat([rows, rows.tail(1)])
    rows.to_csv(path, index=False)
    argv = sweep_command(run, tmp_path / "out") + ["--scenario", "scenario_a"]
    monkeypatch.setattr("sys.argv", argv)
    monkeypatch.setattr(sweep, "build_engine", lambda _: pytest.fail("built engine"))
    with pytest.raises(SystemExit, match=message):
        main()


@pytest.mark.parametrize(
    "selection, message",
    [
        (["--scenario", "x", "--scenario", "y"], "Unknown.*scenario.*x, y"),
        (["--county-states", "md,CA,TX"], "--county-states.*CA, TX"),
        (["--county-states", ""], "--county-states requires a nonempty state code"),
        (["--county-states", "  "], "--county-states requires a nonempty state code"),
        (
            ["--county-states", "MD,,TX"],
            "--county-states requires a nonempty state code",
        ),
    ],
)
def test_command_refuses_partial_or_empty_selections(
    tmp_path, monkeypatch, selection, message
):
    from policybench.cli import main

    run = write_run(tmp_path, [make_scenario("scenario_a", "MD")], make_engine())
    argv = sweep_command(run, tmp_path / "out") + ["--scenario", "scenario_a"]
    monkeypatch.setattr("sys.argv", argv + selection)
    monkeypatch.setattr(sweep, "build_engine", lambda _: pytest.fail("built engine"))
    with pytest.raises(SystemExit, match=message):
        main()


def test_county_selection_trims_and_uppercases_state_codes(tmp_path, monkeypatch):
    engine = make_engine()
    run = write_run(
        tmp_path, [make_scenario("a", "MD"), make_scenario("b", "CA")], engine
    )
    out = tmp_path / "out"
    args = sweep_args(run, out, "--estimate", "county", "--county-states", " md ")
    monkeypatch.setattr(
        sweep,
        "build_engine",
        lambda config: (make_engine(county_states=config.county_states), None),
    )
    assert sweep.run(args) == 0
    assert set(pd.read_csv(out / "readings.csv")["state"]) == {"MD"}
    assert json.loads((out / "summary.json").read_text())["run"]["county_states"] == [
        "MD"
    ]


def test_missing_household_fails_only_the_unfiltered_sweep(tmp_path, monkeypatch):
    from policybench.cli import main

    engine = make_engine()
    households = [make_scenario("scenario_a", "MD"), make_scenario("scenario_b", "TX")]
    run = write_run(tmp_path, households, engine)
    scenario_manifest(households[:1]).to_csv(run / "scenarios.csv", index=False)
    out = tmp_path / "out"
    argv = sweep_command(run, out) + ["--estimate", "local_sales_tax"]
    monkeypatch.setattr(sweep, "build_engine", lambda config: (engine, None))
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as raised:
        main()
    assert raised.value.code == 1
    summary = json.loads((out / "summary.json").read_text())
    assert summary["reference_rows_not_recomputed"] == [
        ["scenario_b", variable]
        for variable in sorted(make_job(households[1]).variables)
    ]
    monkeypatch.setattr("sys.argv", argv + ["--scenario", "scenario_a"])
    main()
    summary = json.loads((out / "summary.json").read_text())
    assert not summary["reference_rows_not_recomputed"]


def test_command_refuses_scenarios_outside_the_scoped_year(tmp_path, monkeypatch):
    from policybench.cli import main

    engine = make_engine()
    scenario = make_scenario("scenario_a", "TX")
    run = write_run(tmp_path, [scenario], engine)
    manifest = pd.read_csv(run / "scenarios.csv")
    data = json.loads(manifest.loc[0, "scenario_json"])
    data["year"] = 2025
    manifest.loc[0, "scenario_json"] = json.dumps(data)
    manifest.to_csv(run / "scenarios.csv", index=False)
    monkeypatch.setattr(
        "sys.argv",
        [
            "policybench",
            "unlisted-input-sweep",
            "--run-dir",
            str(run),
            "--out-dir",
            str(tmp_path / "out"),
        ],
    )
    with pytest.raises(SystemExit, match="Scenario years"):
        main()


def test_command_rejects_a_run_without_its_reference(tmp_path, monkeypatch):
    from policybench.cli import main

    monkeypatch.setattr(
        "sys.argv",
        [
            "policybench",
            "unlisted-input-sweep",
            "--run-dir",
            str(tmp_path),
            "--out-dir",
            str(tmp_path / "out"),
        ],
    )
    with pytest.raises(SystemExit, match="Missing"):
        main()


# ---------------------------------------------------------------------------
# Real engine (slow)
# ---------------------------------------------------------------------------

FIX = ROOT / "reference_audit/2026-12-18-engine-upgrade/fixes/board_release.py"
SALES_TABLE = ROOT / "reference_audit/2026-09-22/fixes/r19_irs_sales_tax_2025.json"


@pytest.fixture(scope="module")
def real_engine(tmp_path_factory):
    fix = sweep.assemble_fix_dir(FIX, [SALES_TABLE], tmp_path_factory.mktemp("fix"))
    return sweep.build_engine(
        sweep.EngineConfig(fix_path=str(fix), county_states=("MD",))
    )


@pytest.mark.slow
def test_real_engine_reproduces_the_recorded_unlisted_input_exclusions(real_engine):
    """On the published reference system the sweep reproduces every scored
    reference of these households and finds the recorded weekly-hours, SSDI
    and renter's credit exclusions as excluded for the same input."""
    engine, patch = real_engine
    # The fix module removes Maryland county tax itself, so the adapter removes the
    # other local entries the installed engine lists for 2026.
    installed = [
        name
        for path in output_scope.SCOPED_LISTS
        for name in output_scope.local_components(
            output_scope.installed_parameter_list(path)
        )
        if name != "md_local_income_tax_before_refundable_credits"
    ]
    assert list(engine.removed_local_components) == installed
    assert engine.aggregate_local_components == ()
    assert engine.remaining_local_components == ()
    assert {"in_nyc", "in_san_francisco"} <= set(engine.locality_flags)
    run = ROOT / sweep.DEFAULT_RUN_DIR
    scenarios = pd.read_csv(run / "scenarios.csv")
    scenarios = scenarios[
        scenarios["scenario_id"].isin(
            ["scenario_007", "scenario_056", "scenario_068", "scenario_122"]
        )
    ]
    reference = pd.read_csv(run / "reference_outputs.csv").set_index(
        ["scenario_id", "variable"]
    )["value"]
    meta = json.loads((run / "reference_outputs.csv.meta.json").read_text())
    exclusions = {
        (e["scenario_id"], e["variable"]): e
        for e in json.loads((run / "reference_exclusions.json").read_text())[
            "exclusions"
        ]
    }
    jobs = sweep.build_jobs(
        scenarios, reference, meta["programs"], sweep.ESTIMATES, frozenset({"MD"})
    )
    results = [sweep.sweep_household(job, engine, patch) for job in jobs]
    report = sweep.evaluate(results, reference, exclusions)
    assert report.summary["baseline_scored_mismatches"] == []
    assert report.summary["scope_violations"] == []
    moved = {
        (o["scenario_id"], o["variable"]): o["status"]
        for o in report.summary["moved_outputs"]
    }
    assert moved[("scenario_007", "head_medicare_eligible")] == "excluded_same_input"
    assert moved[("scenario_056", "snap")] == "excluded_same_input"
    crp = report.moves[
        (report.moves["scenario_id"] == "scenario_122")
        & (report.moves["variable"] == "state_refundable_credits")
        & (report.moves["reading"] == "holds_crp")
    ]
    assert crp["status"].tolist() == ["excluded_same_input"]
    assert crp["delta"].tolist() == pytest.approx([1_921], abs=0.01)
    county = [r for r in results if r["scenario_id"] == "scenario_068"][0]
    assert len(readings_of(county, "county")) == 24


@pytest.mark.slow
def test_real_engine_keeps_county_rules_scored_inside_flagged_counties(real_engine):
    """scenario_118 (NY, SNAP): in NYC and in Nassau or Suffolk the county turns on a
    locality flag, but SNAP's utility allowance region reads the county itself, so
    the SNAP move is not attributed to the locality."""
    engine, patch = real_engine
    ny_engine = sweep.Engine(
        system=engine.system,
        simulation_class=engine.simulation_class,
        aggregate_local_components=engine.aggregate_local_components,
        removed_local_components=engine.removed_local_components,
        remaining_local_components=engine.remaining_local_components,
        county_states=frozenset({"NY"}),
        locality_flags=engine.locality_flags,
    )
    run = ROOT / sweep.DEFAULT_RUN_DIR
    scenarios = pd.read_csv(run / "scenarios.csv")
    scenarios = scenarios[scenarios["scenario_id"] == "scenario_118"]
    reference = pd.read_csv(run / "reference_outputs.csv").set_index(
        ["scenario_id", "variable"]
    )["value"]
    meta = json.loads((run / "reference_outputs.csv.meta.json").read_text())
    (job,) = sweep.build_jobs(
        scenarios,
        reference,
        meta["programs"],
        [sweep.ESTIMATES_BY_ID["county"]],
        frozenset({"NY"}),
        combined=False,
    )
    result = sweep.sweep_household(job, ny_engine, patch)
    by_county = {r["variant"]: r for r in readings_of(result, "county")}
    kings, nassau = by_county["KINGS_COUNTY_NY"], by_county["NASSAU_COUNTY_NY"]
    assert kings["localities"] == ["in_nyc"]
    assert nassau["localities"] == ["in_ny_mctd_zone_2"]
    base_snap = result["baseline"]["snap"]
    assert kings["outputs"]["snap"] > base_snap + 1
    assert nassau["outputs"]["snap"] > base_snap + 1
    assert "snap" not in kings["locality_outputs"]
    assert "snap" not in nassau["locality_outputs"]
    assert "local_income_tax" in kings["locality_outputs"]
