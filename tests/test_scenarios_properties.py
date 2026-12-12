"""Synthetic household contracts from the README and benchmark card.

* person_to_dict and person_from_dict preserve every JSON-safe person's facts.
* scenario_to_dict and scenario_from_dict preserve JSON-safe US and UK households.
* scenario_manifest and load_scenarios_from_manifest preserve nonempty lists
  of households in order, including unpadded decimal IDs. Padded IDs currently fail.
* split_scenarios partitions distinct IDs in input order, reserving the nearest
  whole count for each valid fraction independently of order and facts at fixed seed.
* round_uk_prompt_number and round_uk_prompt_rate preserve the displayed whole
  units and four significant figures respectively for finite household inputs.
* canonical_uk_scenario gives UK renters the same rounded facts and regional
  defaults after one or more passes and leaves US households alone.
* For numeric leaves, get_promptable_input_specs omits every name that
  is_excluded_prompt_input_name or is_prior_year_input_name rejects.
* For eligible positive-weight CPS rows, scenarios_from_cps_frame preserves
  each member's household, age group and filing role across disjoint samples.
* For the same rows, excluding load_excluded_household_ids from a first sample
  lets scenarios_from_cps_frame sample exactly the remaining households.
* For single-unit UK families, scenarios_from_uk_frames keeps every qualifying
  young person among the dependants even after their eighteenth birthday.
"""

import json
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from policybench import policyengine_runtime
from policybench import scenarios as sc
from policybench.scenarios import Person, Scenario

PROPERTY = settings(max_examples=200, deadline=None, derandomize=True)
SEEDS = st.integers(0, 2**32 - 1)
AMOUNTS = st.one_of(
    st.floats(-1e6, 1e6),
    st.integers(-1000, 1000).map(lambda n: n + 0.5),
)


@st.composite
def households(draw):
    uk = draw(st.booleans())
    household_id = draw(st.integers(1, 10**6))
    ages = draw(st.lists(st.integers(0, 17), max_size=3))
    return Scenario(
        id=f"scenario_{household_id:03d}",
        country="uk" if uk else "us",
        state=draw(st.sampled_from(sorted(sc.UK_REGION_BRMA))) if uk else "CA",
        filing_status=None if uk else ("head_of_household" if ages else "single"),
        adults=[
            Person(
                "adult1" if uk else "head",
                draw(st.integers(25, 90)),
                draw(st.floats(0, 1e6)),
                {
                    "self_employment_income": draw(AMOUNTS),
                    "is_disabled": draw(st.booleans()),
                },
            )
        ],
        children=[Person(f"child{i}", age, 0.0) for i, age in enumerate(ages, start=1)],
        tax_unit_inputs={} if uk else {"health_savings_account_ald": draw(AMOUNTS)},
        spm_unit_inputs={} if uk else {"was_calworks_recipient": draw(st.booleans())},
        household_inputs={
            "rent": draw(st.floats(0, 1e5)),
            "tenure_type": "RENT_PRIVATELY",
        },
        year=draw(st.integers(2024, 2030)),
        source_dataset="synthetic",
        metadata={
            "household_id": household_id,
            "notes": [None, draw(st.text(max_size=12))],
        },
    )


@PROPERTY
@given(households())
def test_json_round_trips(household):
    for person in household.all_people:
        row = sc.person_to_dict(person)
        assert sc.person_from_dict(row) == person
        decoded = json.loads(json.dumps(row, allow_nan=False))
        assert sc.person_from_dict(decoded) == person

    row = sc.scenario_to_dict(household)
    assert row == asdict(household)
    assert sc.scenario_from_dict(row) == household
    decoded = json.loads(json.dumps(row, allow_nan=False))
    assert sc.scenario_from_dict(decoded) == household


def _check_manifest(sample):
    with TemporaryDirectory() as directory:
        path = Path(directory) / "scenarios.csv"
        sc.scenario_manifest(sample).to_csv(path, index=False)
        assert sc.load_scenarios_from_manifest(path) == sample
        return sc.load_excluded_household_ids(path)


@PROPERTY
@given(st.lists(households(), min_size=1, max_size=4, unique_by=lambda h: h.id))
def test_manifest_keeps_facts_and_source_ids(sample):
    assert _check_manifest(sample) == {h.metadata["household_id"] for h in sample}


@pytest.mark.parametrize(
    "prefix",
    [
        "",
        pytest.param(
            "0",
            marks=pytest.mark.xfail(
                strict=True,
                raises=ValueError,
                reason="finding: CSV inference strips leading zeros from scenario IDs",
            ),
        ),
    ],
)
@PROPERTY
@given(number=st.integers(0, 9_999_999))
def test_manifest_keeps_decimal_ids(prefix, number):
    household = Scenario(f"{prefix}{number}", "CA", "single", [Person("head", 30, 0.0)])
    _check_manifest([household])


@PROPERTY
@given(
    ids=st.lists(st.integers(0, 1000), unique=True, max_size=30),
    fraction=st.floats(0, 1, exclude_max=True),
    seed=SEEDS,
)
def test_protected_split(ids, fraction, seed):
    sample = [Scenario(str(i), "TX", "single", [Person("head", 30, 0.0)]) for i in ids]
    public, private = sc.split_scenarios(sample.copy(), fraction, seed)
    assert sc.split_scenarios(sample.copy(), fraction, seed) == (public, private)
    reserved = {h.id for h in private}
    assert len(reserved) == round(len(ids) * fraction)
    assert private == [h for h in sample if h.id in reserved]
    assert public == [h for h in sample if h.id not in reserved]

    changed = [replace(h, state="CA") for h in reversed(sample)]
    _, again = sc.split_scenarios(changed, fraction, seed)
    assert [h.id for h in again] == [h.id for h in reversed(private)]


def test_changing_seed_changes_protected_membership():
    sample = [
        Scenario(str(i), "TX", "single", [Person("head", 30, 0.0)]) for i in range(30)
    ]
    _, first = sc.split_scenarios(sample.copy(), 0.5, 0)
    _, second = sc.split_scenarios(sample.copy(), 0.5, 1)
    assert {h.id for h in first} != {h.id for h in second}


@PROPERTY
@given(households(), st.floats(-10, 10))
def test_canonical_prompt_facts(household, rate):
    field = "full_rate_vat_expenditure_rate"
    if household.country == "uk":
        household.household_inputs[field] = rate
    original = asdict(household)
    canonical = sc.canonical_uk_scenario(household)
    assert asdict(household) == original
    if household.country == "us":
        assert canonical == household
        return

    assert sc.canonical_uk_scenario(canonical) == canonical
    assert canonical.household_inputs["brma"] == sc.UK_REGION_BRMA[household.state]
    rent = household.household_inputs["rent"]
    assert canonical.household_inputs["rent"] == float(f"{rent:.0f}")
    assert canonical.household_inputs[field] == sc.round_uk_prompt_rate(rate)
    assert canonical.household_inputs[field] == float(f"{rate:.4g}")
    before, after = household.adults[0], canonical.adults[0]
    assert after.employment_income == float(f"{before.employment_income:.0f}")
    amount = before.inputs["self_employment_income"]
    assert after.inputs["self_employment_income"] == sc.round_uk_prompt_number(amount)
    assert after.inputs["self_employment_income"] == float(f"{amount:.0f}")


@contextmanager
def _synthetic_registry(names):
    # Only supply the external registry. Exercise the real discovery and filtering
    # code and keep cached synthetic specs out of other tests.
    leaf = SimpleNamespace(
        entity=SimpleNamespace(key="person"),
        value_type=float,
        is_input_variable=lambda: True,
    )
    system = SimpleNamespace(variables=dict.fromkeys(names, leaf))
    registry = SimpleNamespace(tax_benefit_system=system)
    sc.get_promptable_input_specs.cache_clear()
    try:
        with (
            patch.object(
                policyengine_runtime, "make_us_microsimulation", return_value=registry
            ),
            patch.object(
                policyengine_runtime,
                "materialize_certified_us_dataset",
                side_effect=AssertionError("The synthetic registry needs no dataset"),
            ),
        ):
            yield
    finally:
        sc.get_promptable_input_specs.cache_clear()


@pytest.mark.parametrize(
    "name",
    sorted(sc.EXCLUDED_INPUT_VARIABLES)
    + [prefix + "income" for prefix in sc.EXCLUDED_INPUT_PREFIXES]
    + ["income" + suffix for suffix in sc.EXCLUDED_INPUT_SUFFIXES]
    + ["last_year_income", "income_last_year", "income_last_year_adjusted"],
)
def test_only_promptable_leaves_survive(name):
    allowed = {
        "hourly_wage",
        "employment_income_before_lsr",
        "employee_pension_contributions_reported",
    }
    assert sc.is_excluded_prompt_input_name(name)
    if "last_year" in name:
        assert sc.is_prior_year_input_name(name)
    with _synthetic_registry(allowed | {name}):
        specs = sc.get_promptable_input_specs()
    assert {spec.source_name for spec in specs} == allowed
    for spec in specs:
        assert not sc.is_excluded_prompt_input_name(spec.output_name)
        assert not sc.is_prior_year_input_name(spec.output_name)


@st.composite
def cps_frames(draw):
    rows = []
    for hid in draw(st.lists(st.integers(1, 999), min_size=2, max_size=5, unique=True)):
        joint = draw(st.booleans())
        dependents = draw(st.lists(st.integers(0, 22), max_size=3))
        status = "JOINT" if joint else ("HEAD_OF_HOUSEHOLD" if dependents else "SINGLE")
        adults = [draw(st.integers(35, 80)) for _ in range(2 if joint else 1)]
        for index, age in enumerate(adults + dependents):
            # Encode a unique identifier as wages so even twins are distinguishable.
            pid = 10 * hid + index
            rows.append(
                dict(
                    person_id=pid,
                    household_id=hid,
                    tax_unit_id=hid + 1000,
                    spm_unit_id=hid + 2000,
                    family_id=hid + 3000,
                    household_weight=1.0,
                    state_code="TX",
                    filing_status=status,
                    age=age,
                    employment_income=float(pid),
                    is_tax_unit_head=index == 0,
                    is_tax_unit_spouse=joint and index == 1,
                )
            )
    return pd.DataFrame(rows[::-1])


@PROPERTY
@given(cps_frames(), SEEDS)
def test_cps_households_and_manifest_exclusions(frame, seed):
    ids = set(frame.household_id)
    with _synthetic_registry({"employment_income_before_lsr"}):
        first = sc.scenarios_from_cps_frame(frame, n=len(ids) // 2, seed=seed)
        excluded = _check_manifest(first)
        assert excluded == {h.metadata["household_id"] for h in first}
        rest = sc.scenarios_from_cps_frame(
            frame, n=len(ids) - len(first), seed=seed, excluded_household_ids=excluded
        )

    assert len(first) == len(ids) // 2
    assert Counter(h.metadata["household_id"] for h in first + rest) == Counter(ids)
    for household in first + rest:
        source = frame[frame.household_id == household.metadata["household_id"]]
        assert household.filing_status == source.filing_status.iloc[0].lower()
        couple = ("head", "spouse") if household.filing_status == "joint" else None
        assert household.marital_couple() == couple
        assert all(p.age >= 18 for p in household.adults)
        assert all(p.age < 18 for p in household.children)
        assert Counter(
            (
                p.employment_income,
                p.age,
                p.inputs["is_tax_unit_head"],
                p.inputs["is_tax_unit_spouse"],
            )
            for p in household.all_people
        ) == Counter(
            (r.person_id, r.age, r.is_tax_unit_head, r.is_tax_unit_spouse)
            for r in source.itertuples()
        )


@pytest.mark.parametrize("age", range(16, 20))
def test_qualifying_young_people_stay_dependants(age):
    people = pd.DataFrame(
        dict(
            person_id=[1, 2],
            person_household_id=[42, 42],
            person_benunit_id=[17, 17],
            age=[45, age],
            is_child_or_QYP=[False, True],
            current_education=["NONE", "POST_SECONDARY"],
        )
    )
    homes = pd.DataFrame([dict(household_id=42, household_weight=1.0, region="WALES")])
    (household,) = sc.scenarios_from_uk_frames(people, homes, n=1)
    assert [p.age for p in household.adults] == [45]
    assert [p.age for p in household.children] == [age]
    situation = household.to_pe_uk_situation()
    child = situation["people"][household.children[0].name]
    assert child["is_claimant_or_partner"] == {str(household.year): False}
