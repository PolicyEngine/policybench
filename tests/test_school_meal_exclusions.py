"""The d2758 school-meal exclusion rule's logic, on parameters written here.

These tests need no engine. tests/test_v2_free_meal_definition.py runs the
rule on policyengine-us 2.90.4's own parameter files and holds it to the
engine.

Invariants (each a property test below):
- With no clause allowed, the rule's engine and law readings coincide, so no
  cell is excluded: the rule's model of the engine agrees with itself.
- Adding a clause that only adds law readings (the records' programs,
  UNRECORDED, left-out and open income, losses, the former-foster reading) to
  any set of clauses never takes an exclusion away; one fixed excluded cell
  for each such clause gives the property a floor. The guideline-year,
  program-date, Head Start, status and float32 clauses replace a reading
  rather than add one, so the rule judges a cell by all of its applicable
  clauses together (causes() starts there).
- A household with no one aged 5 to 17 has no excluded cell, nor has one
  that states SNAP or TANF receipt, FDPIR or homelessness unless everyone
  aged 5 to 17 is the head or spouse (CHILDREN).
- Each set of clauses the rule reports excludes the cell on its own, and no
  smaller set does.
- The interval helpers agree with a brute-force check on a grid of points.

The last section holds the real records file to the 51-jurisdiction survey's
table (scripts/school_meal_survey_table.json, a copy of the part of
evidence/d2727/state-survey/survey.json the check needs): every survey row
the engine does not model is in the records, as a program the rule reads
both ways or with a reason it needs no clause, and a record is complete only
where a verifier of the survey examined every program row.
"""

from __future__ import annotations

import dataclasses
import hashlib
import itertools
import json
import sys
from pathlib import Path

import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import school_meal_exclusions as rule  # noqa: E402

FREE = rule.FREE_OUTPUT
REDUCED = rule.REDUCED_OUTPUT
ALWAYS = (False,)


def _series(january, july=None):
    out = [("0000-01-01", january)]
    if july is not None and july != january:
        out.append((rule.JULY, july))
    return out


# A small set of made-up states, one for each kind of program the parameter
# files can hold. These values exercise the logic only; the engine module
# (tests/test_v2_free_meal_definition.py) runs the rule on 2.90.4's own files.
STATE_PROGRAMS = {
    #      universal meals, universal breakfast, copay both, breakfast, lunch,
    #      free limit, breakfast limit; each (January, July)
    "AL": ((0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0)),
    # No program and a complete record, as for AL.
    "KS": ((0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0)),
    # Free breakfast for all, and a copay program a school gets only on a
    # condition (CONDITIONED).
    "AR": ((0, 0), (1, 1), (1, 1), (0, 0), (0, 0), (0, 0), (0, 0)),
    "GA": ((0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0)),
    "VA": ((0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0)),
    "WA": ((0, 0), (0, 0), (1, 1), (0, 0), (0, 0), (0, 0), (0, 0)),
    "CT": ((0, 0), (0, 1), (0, 1), (0, 0), (0, 0), (0, 0), (0, 0)),
    "MD": ((0, 0), (0, 0), (1, 1), (0, 0), (0, 0), (0, 0), (0, 0)),
    "ND": ((0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (2.25, 2.25), (0, 0)),
    "NH": ((0, 0), (0, 0), (0, 0), (1, 1), (0, 0), (0, 0), (0, 0)),
    "UT": ((0, 0), (0, 0), (0, 0), (0, 0), (1, 1), (0, 0), (0, 0)),
    "CA": ((1, 1), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0)),
    "PA": ((0, 0), (1, 1), (1, 1), (0, 0), (0, 0), (0, 0), (0, 0)),
    "HI": ((0, 0), (0, 0), (1, 1), (0, 0), (0, 0), (0, 3.0), (0, 0)),
    "OR": ((0, 0), (0, 0), (1, 1), (0, 0), (0, 0), (3.0, 3.0), (0, 0)),
    # No record has been completed for TX here (UNRECORDED).
    "TX": ((0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0)),
}
STATES = tuple(STATE_PROGRAMS)
# Programs the engine does not model, or models though a school must meet a
# condition to join them.
UNMODELED = {
    "GA": ("F3", "copay_both"),
    "VA": ("F4", "copay_both"),
    "WA": ("F6", "universal_meals"),
    "MD": ("U2", "universal_breakfast"),
    "OR": ("U3", "universal_breakfast"),
}
# Programs the engine models that a school gets only on a condition: the
# rule reads each with and without it.
CONDITIONED = {"AR": "copay_both", "UT": "copay_lunch"}


def make_records() -> dict:
    """A record for each made-up state, complete but for TX: a program for
    each parameter value the state has (on a condition where CONDITIONED
    says so), and the programs in UNMODELED."""
    kinds = list(rule.KIND_PARAMETER)
    records = {}
    for code, values in STATE_PROGRAMS.items():
        programs = []
        for kind, (january, july) in zip(kinds, values):
            periods = tuple(
                year for year, on in (("2025-26", january), ("2026-27", july)) if on
            )
            if periods:
                limit = kind in rule.LIMIT_KINDS
                conditioned = CONDITIONED.get(code) == kind
                programs.append(
                    rule.Program(
                        id=f"{code}-{kind}",
                        kind=kind,
                        share=float(july or january) if limit else None,
                        name=kind,
                        citation="made up",
                        cited="opened",
                        participation="condition" if conditioned else "all",
                        condition="a made-up condition" if conditioned else None,
                        periods=periods,
                        engine=rule.KIND_PARAMETER[kind],
                        engine_note=None,
                    )
                )
        if code in UNMODELED:
            clause, kind = UNMODELED[code]
            programs.append(
                rule.Program(
                    id=clause,
                    kind=kind,
                    share=None,
                    name=kind,
                    citation="made up",
                    cited="opened",
                    participation="condition",
                    condition="a made-up condition",
                    periods=("2025-26", "2026-27"),
                    engine=None,
                    engine_note="not modeled",
                )
            )
        records[code] = rule.Record(code, code != "TX", "made up", tuple(programs))
    return records


def make_parameters() -> rule.RuleParameters:
    state = {}
    for index, name in enumerate(rule.STATE_PARAMETERS):
        state[name] = {}
        for code, values in STATE_PROGRAMS.items():
            january, july = values[index]
            if "limit" in name:
                state[name][code] = _series(float(january), float(july))
            else:
                state[name][code] = _series(bool(january), bool(july))
    return rule.RuleParameters(
        state=state,
        federal={"FREE": [("2011-01-01", 1.3)], "REDUCED": [("2011-01-01", 1.85)]},
        guidelines={
            2025: {
                "CONTIGUOUS_US": (15_650, 5_500),
                "AK": (19_550, 6_880),
                "HI": (17_990, 6_330),
            },
            2026: {
                "CONTIGUOUS_US": (15_960, 5_680),
                "AK": (19_950, 7_100),
                "HI": (18_360, 6_530),
            },
        },
        head_start_ages=(3.0, 6.0),
        head_start_statutory=1.0,
        head_start_discretionary=1.3,
        modeled_ui=("al_ui", "nj_unemployment_insurance", "pa_uc"),
        ssi_individual_monthly=994.0,
        ssi_aged_threshold=65.0,
        sha256={},
        records=make_records(),
    )


PARAMETERS = make_parameters()


def household(
    state="AL",
    wages=0.0,
    child_ages=(10,),
    adult_age=40,
    adult_inputs=None,
    child_inputs=None,
    spm=None,
    household_inputs=None,
    hid="h",
):
    return {
        "id": hid,
        "country": "us",
        "state": state,
        "year": 2026,
        "adults": [
            {
                "name": "adult1",
                "age": adult_age,
                "employment_income": float(wages),
                "inputs": dict(adult_inputs or {}),
            }
        ],
        "children": [
            {
                "name": f"child{i}",
                "age": age,
                "employment_income": 0.0,
                "inputs": dict(child_inputs or {}) if i == 1 else {},
            }
            for i, age in enumerate(child_ages, start=1)
        ],
        "tax_unit_inputs": {},
        "spm_unit_inputs": dict(spm or {}),
        "household_inputs": dict(household_inputs or {}),
    }


def facts(**kwargs) -> rule.Facts:
    return rule.facts_from_scenario(household(**kwargs), PARAMETERS)


def causes(output=FREE, **kwargs):
    return rule.causes(facts(**kwargs), PARAMETERS, output)


def g(year, state="AL", size=2):
    return PARAMETERS.guideline(year, state, size)


# Examples: each clause alone -------------------------------------------------


def test_income_between_the_two_guideline_years_limits_is_guideline_year():
    # Size 2: 130% of the 2025 guideline ($27,495) is lower than 130% of the
    # 2026 one ($28,132). Take the midpoint of the gap.
    low, high = 1.30 * g(2025), 1.30 * g(2026)
    assert low < high
    found = causes(wages=(low + high) / 2)
    assert ("guideline-year",) in found
    assert all("guideline-year" in subset or "N5" in subset for subset in found)


def test_an_income_clear_of_every_limit_is_not_excluded():
    for share in (0.5, 1.1, 1.6, 2.1, 4.0):
        wages = share * g(2026)
        if any(abs(wages - s * g(y)) < 50 for s in (1.3, 1.85) for y in (2025, 2026)):
            continue
        assert causes(wages=wages) == [], share
        assert causes(REDUCED, wages=wages) == [], share


def test_a_july_program_is_program_date():
    # CT adds universal breakfast and copay coverage from 2026-07-01.
    found = causes(state="CT", wages=2.5 * g(2026))
    assert found == [("program-date",)]
    assert causes(REDUCED, state="CT", wages=2.5 * g(2026)) == []
    # In the reduced band the July copay moves both outputs.
    band = 1.6 * g(2026)
    assert ("program-date",) in causes(state="CT", wages=band)
    assert ("program-date",) in causes(REDUCED, state="CT", wages=band)


def test_georgia_virginia_and_washington_alternatives():
    band = 1.6 * g(2026)
    assert causes(state="GA", wages=band) == [("F3",)]
    assert causes(REDUCED, state="GA", wages=band) == [("F3",)]
    assert causes(state="VA", wages=band) == [("F4",)]
    assert causes(REDUCED, state="VA", wages=band) == [("F4",)]
    # WA already pays the reduced-price charge, so K-4 universal meals move
    # only the free output, and only above 185%.
    assert causes(state="WA", wages=band) == []
    assert causes(state="WA", wages=2.5 * g(2026)) == [("F6",)]
    assert causes(REDUCED, state="WA", wages=2.5 * g(2026)) == []
    # Outside the band (and the gaps) GA and VA are not excluded.
    assert causes(state="GA", wages=2.5 * g(2026)) == []
    assert causes(state="GA", wages=1.0 * g(2026)) == []


def test_maryland_and_oregon_breakfast_programs():
    # U2: free breakfast at Meals for Achievement schools, at any income.
    assert causes(state="MD", wages=2.5 * g(2026)) == [("U2",)]
    assert causes(REDUCED, state="MD", wages=2.5 * g(2026)) == []
    # U3: free breakfast at 70% sites; below OR's 300% limit the engine
    # already gives free meals.
    assert causes(state="OR", wages=3.5 * g(2026)) == [("U3",)]
    assert causes(state="OR", wages=2.5 * g(2026)) == []


def test_a_program_toggles_only_in_the_school_years_its_periods_name():
    # A made-up Kansas program a school joins on a condition, free breakfast
    # and lunch for all students, in one school year or both. January to June
    # 2026 is school year 2025-26, on the 2025 guideline; July to December is
    # 2026-27, on the 2026 guideline. The reading with the program must use
    # only the guideline of a school year its periods name.
    for periods, years in (
        (("2025-26",), {2025}),
        (("2026-27",), {2026}),
        (("2025-26", "2026-27"), {2025, 2026}),
    ):
        program = rule.Program(
            id="S-KS",
            kind="universal_meals",
            share=None,
            name="universal_meals",
            citation="made up",
            cited="opened",
            participation="condition",
            condition="a made-up condition",
            periods=periods,
            engine=None,
            engine_note="not modeled",
        )
        records = dict(PARAMETERS.records)
        records["KS"] = dataclasses.replace(records["KS"], programs=(program,))
        parameters = dataclasses.replace(PARAMETERS, records=records)
        f = rule.facts_from_scenario(
            household(state="KS", wages=2.5 * g(2026, "KS")), parameters
        )
        readings = rule._law_readings(
            f, parameters, frozenset({"S-KS", "guideline-year"})
        )
        with_program = {
            year
            for year in (2025, 2026)
            for programs, limits in readings
            if programs.universal_meals
            and limits.reduced == pytest.approx(1.85 * g(year, "KS"))
        }
        assert with_program == years, periods
        # Without the program, both school years are read.
        assert len([1 for programs, _ in readings if not programs.universal_meals]) == 2
        # Free in either half of 2026 parts from the engine's 0.
        assert rule.causes(f, parameters, FREE) == [("S-KS",)], periods
        assert rule.causes(f, parameters, REDUCED) == [], periods


def test_a_modeled_program_a_school_may_not_get_reads_both_ways():
    band, above = 1.6 * g(2026), 2.5 * g(2026)
    # UT pays the reduced-price lunch charge on a condition (an LEA may ask
    # parents to cover a shortfall). With it, lunch is free and breakfast at
    # the reduced price; without it, both are at the reduced price. Only the
    # free output moves.
    assert causes(state="UT", wages=band) == [("UT-copay_lunch",)]
    assert causes(REDUCED, state="UT", wages=band) == []
    assert causes(state="UT", wages=above) == []
    assert causes(REDUCED, state="UT", wages=above) == []
    # AR serves breakfast free to all and pays the reduced-price charge on a
    # condition. Without the copay program lunch is at the reduced price and
    # breakfast still free: only the reduced output moves.
    assert causes(state="AR", wages=band) == []
    assert causes(REDUCED, state="AR", wages=band) == [("AR-copay_both",)]
    assert causes(state="AR", wages=above) == []
    # The rule adds a program; it takes one away only on a condition: PA's
    # same two programs, with no condition, exclude nothing.
    assert causes(state="PA", wages=band) == []
    assert causes(REDUCED, state="PA", wages=band) == []
    # Washington as the records hold it: the copay program on a condition
    # (breakfast is a budget's allowable use) and the lunch mandate as a
    # program of its own, which the engine does not model apart from it.
    records = dict(PARAMETERS.records)
    copay, k4 = records["WA"].programs
    lunch = dataclasses.replace(k4, id="WA-lunch", kind="copay_lunch")
    records["WA"] = dataclasses.replace(
        records["WA"],
        programs=(
            dataclasses.replace(
                copay, participation="condition", condition="a made-up condition"
            ),
            lunch,
            k4,
        ),
    )
    split = dataclasses.replace(PARAMETERS, records=records)
    rule.check_records(split.records, split.state)
    f = rule.facts_from_scenario(household(state="WA", wages=band), split)
    readings = {
        (programs.copay_both, programs.copay_lunch)
        for programs, _ in rule._law_readings(
            f, split, frozenset({"WA-copay_both", "WA-lunch"})
        )
    }
    # Both meals covered (the engine), lunch only, and neither.
    assert readings == {(True, False), (True, True), (False, True), (False, False)}
    assert rule.causes(f, split, FREE) == [("WA-copay_both",)]
    assert rule.causes(f, split, REDUCED) == [("WA-copay_both",)]


def test_a_conditional_program_of_any_kind_reads_both_ways():
    # Free meals for all on a condition (Michigan's and Minnesota's programs,
    # which a school at or above the Community Eligibility Provision's
    # threshold joins only through that provision). Without the program the
    # federal limits apply: the free output moves above 130% of the guideline
    # and the reduced output from 130% to 185%.
    records = dict(PARAMETERS.records)
    (meals,) = records["CA"].programs
    records["CA"] = dataclasses.replace(
        records["CA"],
        programs=(
            dataclasses.replace(
                meals, participation="condition", condition="a made-up condition"
            ),
        ),
    )
    # A limit that starts in July, on a condition (Hawaii's 300% limit, which
    # reaches department schools only).
    copay, limit = records["HI"].programs
    assert limit.periods == ("2026-27",)
    records["HI"] = dataclasses.replace(
        records["HI"],
        programs=(
            copay,
            dataclasses.replace(
                limit, participation="condition", condition="a made-up condition"
            ),
        ),
    )
    conditional = dataclasses.replace(PARAMETERS, records=records)
    rule.check_records(conditional.records, conditional.state)

    def found(state, share, output=FREE):
        f = rule.facts_from_scenario(
            household(state=state, wages=share * g(2026, state)), conditional
        )
        return f, rule.causes(f, conditional, output)

    assert found("CA", 1.6)[1] == [(meals.id,)]
    assert found("CA", 1.6, REDUCED)[1] == [(meals.id,)]
    assert found("CA", 2.5)[1] == [(meals.id,)]
    assert found("CA", 2.5, REDUCED)[1] == []
    assert found("CA", 1.0)[1] == []
    # The engine reads January, when Hawaii's limit is not in effect, so the
    # reading without the limit is the engine's own: the condition adds no
    # clause set, and program-date still names the cell.
    f, sets = found("HI", 2.5)
    assert sets == [("program-date",)]
    assert not rule.can_differ(f, conditional, FREE, (limit.id,))
    july = {
        programs.free_limit
        for programs, limits in rule._law_readings(
            f, conditional, frozenset({limit.id, "program-date", "guideline-year"})
        )
        if limits.reduced == pytest.approx(1.85 * g(2026, "HI"))
    }
    assert july == {0.0, 3.0}
    # Without the condition, July has the limit in every reading.
    july = {
        programs.free_limit
        for programs, limits in rule._law_readings(
            f, PARAMETERS, frozenset({"program-date", "guideline-year"})
        )
        if limits.reduced == pytest.approx(1.85 * g(2026, "HI"))
    }
    assert july == {3.0}


def test_a_state_with_no_complete_record_is_unrecorded():
    # A program the record does not list can make the free output 1 and the
    # reduced output 0, and nothing else.
    assert causes(state="TX", wages=2.5 * g(2026)) == [("UNRECORDED",)]
    assert causes(REDUCED, state="TX", wages=1.6 * g(2026)) == [("UNRECORDED",)]
    assert causes(state="TX", wages=1.0 * g(2026)) == []
    assert causes(REDUCED, state="TX", wages=2.5 * g(2026)) == []
    # A state missing from the records reads the same way.
    bare = dataclasses.replace(
        PARAMETERS,
        records={k: v for k, v in PARAMETERS.records.items() if k != "AL"},
    )
    f = rule.facts_from_scenario(household(wages=2.5 * g(2026)), bare)
    assert rule.causes(f, bare, FREE) == [("UNRECORDED",)]


def test_income_the_law_may_not_count_in_full_is_u1():
    # Educational assistance the engine counts and the law excludes in whole
    # or part: wages at 128% of the guideline plus aid lifting the engine's
    # income to 160%.
    wages = 1.28 * g(2026)
    aid = 0.32 * g(2026)
    found = causes(wages=wages, adult_inputs={"educational_assistance": aid})
    # Medicaid's income leaves the aid out too (DCM).
    assert found == [("U1",), ("DCM",)]
    assert causes(
        REDUCED, wages=wages, adult_inputs={"educational_assistance": aid}
    ) == [
        ("U1",),
        ("DCM",),
    ]
    f = facts(wages=wages, adult_inputs={"educational_assistance": aid})
    assert f.counted == pytest.approx(wages + aid)
    assert (f.open_low, f.open_high) == (pytest.approx(-aid), 0.0)
    # Counted in full: social security.
    assert causes(wages=wages, adult_inputs={"social_security_retirement": aid}) == []
    # A minor's earnings are open (Manual pp. 29-30): a 16-year-old's wages
    # lift the engine's income from 101% to 141% of the size-3 guideline.
    scenario = household(wages=wages, child_ages=(10, 16))
    scenario["children"][1]["employment_income"] = 0.4 * g(2026, size=3)
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert f.open_fields == ("employment_income",)
    # Medicaid leaves out the income of a child who need not file (DCM).
    assert rule.causes(f, PARAMETERS, FREE) == [("U1",), ("DCM",)]
    # So are the earnings of a child aged 19 (Manual p. 29: "a child,
    # regardless of age").
    scenario["children"][1]["age"] = 19
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert f.open_fields == ("employment_income",)
    # An adult's wages are counted in full.
    scenario["children"][1]["employment_income"] = 0.0
    scenario["adults"][0]["employment_income"] = wages + 0.4 * g(2026, size=3)
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert f.open_fields == ()
    assert rule.causes(f, PARAMETERS, FREE) == []
    # So are the head's beside an adult who is neither head nor spouse; that
    # adult may be the household's child (Manual pp. 22-23, 29: a son or
    # daughter away at college is one), so a Dependent's earnings are open
    # at any age.
    scenario["adults"][0]["inputs"] = {"is_tax_unit_head": True}
    dependent = {
        "name": "dependent1",
        "age": 30,
        "employment_income": 9_000.0,
        "inputs": {"is_tax_unit_head": False, "is_tax_unit_spouse": False},
    }
    scenario["adults"].append(dependent)
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert f.open_fields == ("employment_income",)
    assert (f.open_low, f.open_high) == (pytest.approx(-9_000.0), 0.0)
    dependent["employment_income"] = 0.0
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert f.open_fields == ()


def test_direct_certification_with_medicaid_is_dcm():
    # The five-point disregard alone: wages at 133% are 128% after it.
    assert causes(wages=1.33 * g(2026)) == [("DCM",)]
    assert causes(wages=1.40 * g(2026)) == []
    assert causes(REDUCED, wages=1.40 * g(2026)) == []
    # Child support counts for school meals, not for Medicaid: a household at
    # 200% has Medicaid income at 160%, so its children may be certified for
    # reduced-price meals (AL pays no copay, so the free output stays 0).
    support = {"child_support_received": 0.4 * g(2026)}
    f = facts(wages=1.6 * g(2026), adult_inputs=support)
    assert f.dcm_ratio_min == pytest.approx(1.55)
    # Child support is never MAGI: the highest ratio is the wages' on the
    # 2025 guideline. Being a loss nowhere, it takes nothing off the lowest.
    assert f.dcm_ratio_max == pytest.approx(1.6 * g(2026) / g(2025))
    assert f.dcm_fields == ()
    found = causes(REDUCED, wages=1.6 * g(2026), adult_inputs=support)
    assert found == [("DCM",)]
    assert causes(wages=1.6 * g(2026), adult_inputs=support) == []
    text = rule.documentation(f, found, PARAMETERS)
    assert "DCM direct certification with Medicaid" in text
    assert "between 155.0% of the 2026 guideline and 163.7% of the 2025 one" in text
    # Where even the highest Medicaid ratio is under 130%, Medicaid certifies
    # the children free or not at all, so the reduced-price output stays 0.
    mostly_support = {"child_support_received": 1.5 * g(2026)}
    f = facts(wages=1.0 * g(2026), adult_inputs=mostly_support)
    assert f.dcm_ratio_max < rule.DCM_FREE_SHARE
    assert causes(wages=1.0 * g(2026), adult_inputs=mostly_support) == [("DCM",)]
    assert causes(REDUCED, wages=1.0 * g(2026), adult_inputs=mostly_support) == []
    # In a state that pays the reduced-price charge, that makes meals free
    # (MD's universal breakfast, U2, can too once the engine's income passes
    # 185%).
    assert causes(
        state="MD",
        wages=1.6 * g(2026, "MD"),
        adult_inputs={"child_support_received": 0.4 * g(2026, "MD")},
    ) == [("U2",), ("DCM",)]
    # A traditional 401(k) contribution lowers wages for Medicaid; a gift to
    # charity does not lower adjusted gross income.
    assert causes(
        REDUCED,
        wages=2.0 * g(2026),
        adult_inputs={"traditional_401k_contributions_desired": 0.3 * g(2026)},
    ) == [("DCM",)]
    assert (
        causes(
            REDUCED,
            wages=2.0 * g(2026),
            adult_inputs={"charitable_cash_donations": 0.3 * g(2026)},
        )
        == []
    )
    # Health premiums outside an employer plan are deducted only by the
    # self-employed.
    premiums = {"other_health_insurance_premiums": 0.6 * g(2026)}
    assert causes(REDUCED, wages=2.5 * g(2026), adult_inputs=premiums) == []
    assert causes(REDUCED, adult_inputs={"self_employment_income": 2.5 * g(2026)}) == []
    assert causes(
        REDUCED, adult_inputs={"self_employment_income": 2.5 * g(2026), **premiums}
    ) == [("DCM",)]


def test_a_reduced_price_certification_under_a_states_higher_free_limit():
    """ND here makes meals free up to 225% of the guideline and pays no
    reduced-price copay. A child Medicaid certifies at the reduced price,
    in a household whose school-meal income is above 225%, gets free meals
    if the state's limit reads the certification and reduced-price meals if
    it reads the household's income. The engine gives neither."""
    base = g(2026, "ND")
    at_300 = {
        "state": "ND",
        "wages": 1.6 * base,
        "adult_inputs": {"child_support_received": 1.4 * base},
    }
    f = facts(**at_300)
    assert (f.dcm_ratio_min, f.dcm_ratio_max) == (
        pytest.approx(1.55),
        pytest.approx(1.6 * base / g(2025, "ND")),
    )
    assert causes(**at_300) == [("DCM",)]
    assert causes(REDUCED, **at_300) == [("DCM",)]
    # At 200% the household is under the state's limit by its own income:
    # both readings give free meals, as the engine does.
    at_200 = {**at_300, "adult_inputs": {"child_support_received": 0.4 * base}}
    assert causes(**at_200) == []
    assert causes(REDUCED, **at_200) == []
    # With no higher limit (AL), the two readings are one: the reduced price.
    in_al = {
        "wages": 1.6 * g(2026),
        "adult_inputs": {"child_support_received": 1.4 * g(2026)},
    }
    assert causes(**in_al) == []
    assert causes(REDUCED, **in_al) == [("DCM",)]


def three_generations(wages, spouse=False, dependent_wages=0.0, child_ages=(10,)):
    """A head aged 62 (and a spouse aged 60), a Dependent aged 30 and the
    children, in Kansas: check-3's N1 households."""
    scenario = household(
        state="KS", wages=wages, adult_age=62, child_ages=child_ages, hid="n1"
    )
    scenario["adults"][0]["name"] = "head"
    scenario["adults"][0]["inputs"] = {
        "is_tax_unit_head": True,
        "is_tax_unit_spouse": False,
    }
    others = [("dependent1", 30, False, dependent_wages)]
    if spouse:
        others.insert(0, ("spouse", 60, True, 0.0))
    for name, age, is_spouse, own_wages in others:
        scenario["adults"].append(
            {
                "name": name,
                "age": age,
                "employment_income": float(own_wages),
                "inputs": {"is_tax_unit_head": False, "is_tax_unit_spouse": is_spouse},
            }
        )
    return scenario


def test_a_child_beside_another_adult_may_have_a_household_without_the_head():
    """check-3's N1 households (42 CFR 435.603(f)(2)(i), (f)(3)(iii)): read
    as the Dependent's child, the child has a Medicaid household without the
    head, with no income, so Medicaid certifies it free. Kansas has no state
    program and its record here is complete, so DCM alone excludes."""
    assert PARAMETERS.records["KS"].complete
    assert PARAMETERS.records["KS"].programs == ()
    # Head 62 with $45,000 (165% of the size-3 guideline): the engine says
    # reduced price.
    scenario = three_generations(45_000.0)
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert f.dcm_head_out
    assert f.dcm_ratio_min == pytest.approx(-0.05)
    assert f.dcm_ratio_max == rule.INF
    found = rule.causes(f, PARAMETERS, FREE)
    assert found == [("DCM",)]
    assert rule.causes(f, PARAMETERS, REDUCED) == [("DCM",)]
    text = rule.documentation(f, found, PARAMETERS)
    assert 'reads "Child N" as a child of the head or spouse' in text
    assert "also lists an adult other than the head and spouse" in text
    assert "{other_adults}" not in text
    # The same with $80,000 (293%): the engine says neither.
    f = rule.facts_from_scenario(three_generations(80_000.0), PARAMETERS)
    assert rule.causes(f, PARAMETERS, FREE) == [("DCM",)]
    assert rule.causes(f, PARAMETERS, REDUCED) == [("DCM",)]
    # A head and spouse with $60,000 (182% of the size-4 guideline, between
    # the two years' reduced-price limits).
    f = rule.facts_from_scenario(three_generations(60_000.0, spouse=True), PARAMETERS)
    assert f.dcm_head_out and f.dcm_ratio_min == pytest.approx(-0.05)
    assert rule.causes(f, PARAMETERS, FREE) == [("DCM",)]
    assert rule.causes(f, PARAMETERS, REDUCED) == [("guideline-year",), ("DCM",)]
    # The Dependent's own income does not close the reading: the child may
    # be no listed adult's, alone in its household.
    f = rule.facts_from_scenario(
        three_generations(80_000.0, dependent_wages=60_000.0), PARAMETERS
    )
    assert f.dcm_ratio_min == pytest.approx(-0.05)
    assert rule.causes(f, PARAMETERS, FREE) == [("DCM",)]


def test_a_lone_head_or_couple_keeps_the_child_in_its_household():
    """The rule reads "Child N" as a child of the head or spouse: with no
    other adult listed, a child's Medicaid household holds the head (and
    spouse) wherever the head is at least DCM_PARENT_GAP years older than
    every listed child."""
    wages = 2.5 * g(2026, "KS")
    # A head of 22 is 12 years older than the child of 10: the stated ages
    # rule out a natural parent, so the rule also takes the household
    # without the head.
    f = facts(state="KS", wages=wages, adult_age=22)
    assert f.dcm_head_out and f.dcm_reasons == (rule.DCM_AGE_GAP,)
    for age in (23, 40, 70):
        f = facts(state="KS", wages=wages, adult_age=age)
        assert not f.dcm_head_out
        assert f.dcm_ratio_min == pytest.approx(2.5 - 0.05)
        assert f.dcm_ratio_max == pytest.approx(wages / g(2025, "KS"))
        assert rule.causes(f, PARAMETERS, FREE) == []
        assert rule.causes(f, PARAMETERS, REDUCED) == []
        text = rule._clause_text("DCM", f, PARAMETERS)
        assert 'reads "Child N" as a child of the head or spouse' in text
        assert "also lists an adult" not in text
    # A head and spouse with a child, and no other adult.
    scenario = household(state="KS", wages=2.5 * g(2026, "KS", size=3))
    scenario["adults"][0]["inputs"] = {"is_tax_unit_head": True}
    scenario["adults"].append(
        {
            "name": "spouse",
            "age": 38,
            "employment_income": 0.0,
            "inputs": {"is_tax_unit_spouse": True},
        }
    )
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert not f.dcm_head_out
    assert f.dcm_ratio_min == pytest.approx(2.5 - 0.05)
    assert rule.causes(f, PARAMETERS, FREE) == []
    # Another adult with no child listed opens no such reading either.
    scenario = three_generations(80_000.0, child_ages=())
    assert not rule.facts_from_scenario(scenario, PARAMETERS).dcm_head_out


def test_the_medicaid_household_may_leave_out_an_adult_other_than_the_head():
    # With the head as the parent, another adult is in the household or out
    # of it. With no child listed, that is the only reading.
    scenario = household(wages=1.2 * g(2026), child_ages=())
    scenario["adults"][0]["inputs"]["is_tax_unit_head"] = True
    other_wages = 1.0 * g(2026, size=3)
    scenario["adults"].append(
        {
            "name": "adult2",
            "age": 70,
            "employment_income": other_wages,
            "inputs": {},
        }
    )
    low, high, _, head_out = rule._dcm_ratios(scenario, PARAMETERS, False)
    assert not head_out
    alone = 1.2 * g(2026) / g(2026, size=1)
    together = (1.2 * g(2026) + other_wages) / g(2026, size=2)
    assert low == pytest.approx(min(alone, together) - 0.05)
    assert high == pytest.approx(
        max(
            1.2 * g(2026) / g(2025, size=1),
            (1.2 * g(2026) + other_wages) / g(2025, size=2),
        )
    )
    # Beside a child, the other adult may also be the child's parent, in a
    # household without the head; the lowest ratio then has every subset of
    # the other adults, and cash support from the head is not bounded.
    scenario = household(wages=3.0 * g(2026))
    scenario["adults"][0]["inputs"]["is_tax_unit_head"] = True
    scenario["adults"].append(
        {
            "name": "adult2",
            "age": 30,
            "employment_income": 2.0 * g(2026),
            "inputs": {"self_employment_income": -0.5 * g(2026)},
        }
    )
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert f.dcm_head_out and f.dcm_ratio_max == rule.INF
    # The child alone has no income; with the other adult, a loss in full.
    assert f.dcm_ratio_min == pytest.approx(-0.05)
    scenario["adults"][1]["inputs"] = {}
    scenario["children"][0]["inputs"]["rental_income"] = -0.3 * g(2026)
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    # The child's loss counts in every reading; alone, over the guideline
    # for one person.
    assert f.dcm_ratio_min == pytest.approx(-0.3 * g(2026) / g(2026, size=1) - 0.05)
    # A pregnant member adds one to the family size of the lowest ratio, a
    # child as well as an adult; the highest ratio adds no one.
    scenario = household(wages=1.4 * g(2026), adult_inputs={"is_pregnant": True})
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert f.dcm_ratio_min == pytest.approx(1.4 * g(2026) / g(2026, size=3) - 0.05)
    assert f.dcm_ratio_max == pytest.approx(1.4 * g(2026) / g(2025))
    scenario = household(
        wages=1.4 * g(2026), child_ages=(16,), child_inputs={"is_pregnant": True}
    )
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert f.dcm_ratio_min == pytest.approx(1.4 * g(2026) / g(2026, size=3) - 0.05)
    # A child's income counts only to the highest ratio (a child expected to
    # file), and to the lowest only as a loss.
    scenario = household(wages=1.4 * g(2026), child_ages=(16,))
    scenario["children"][0]["employment_income"] = 0.2 * g(2026)
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert f.dcm_ratio_min == pytest.approx(1.35)
    assert f.dcm_ratio_max == pytest.approx(1.6 * g(2026) / g(2025))
    scenario["children"][0]["inputs"]["self_employment_income"] = -0.3 * g(2026)
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert f.dcm_ratio_min == pytest.approx(1.4 - 0.1 - 0.05)
    assert f.dcm_fields == ("employment_income", "self_employment_income")


def young_household(adults, children):
    """A Kansas household as the draw lists one with a head or spouse under
    18 (policybench/scenarios.py, _build_people_from_household): anyone
    under 18 among the children, the head or spouse too, named "head" or
    "spouse" (the prompt's heading), and both flags on every member. Each
    member is (name, age, wages, inputs)."""

    def member(name, age, wages=0.0, inputs=None):
        return {
            "name": name,
            "age": age,
            "employment_income": float(wages),
            "inputs": {
                "is_tax_unit_head": name == "head",
                "is_tax_unit_spouse": name == "spouse",
                **(inputs or {}),
            },
        }

    scenario = household(state="KS", child_ages=(), hid="young")
    scenario["adults"] = [member(*adult) for adult in adults]
    scenario["children"] = [member(*child) for child in children]
    return scenario


def test_a_head_under_18_listed_among_the_children_is_the_head():
    """check-6's household (C6-2): a head of 17 with no income, whom the draw
    lists among the children and the prompt heads "Head"; a Dependent of 45
    with $45,000 of Social Security (165% of the size-3 guideline, so reduced
    price in the engine); and a child of 6. The member of 17 is the head, so
    the Dependent is an adult other than the head and spouse: the child may
    be the Dependent's, in a Medicaid household without the head and with
    no income, which Medicaid certifies free (DCM). With $50,000 (183%) the
    income is 188% of the 2025 guideline, above 185%, so guideline-year
    names the reduced-price cell as well."""
    for amount, reduced in (
        (45_000.0, [("DCM",)]),
        (50_000.0, [("guideline-year",), ("DCM",)]),
    ):
        scenario = young_household(
            [("dependent1", 45, 0.0, {"social_security_retirement": amount})],
            [("head", 17), ("child1", 6)],
        )
        f = rule.facts_from_scenario(scenario, PARAMETERS)
        assert f.counted == pytest.approx(amount)
        assert f.open_fields == ()
        assert f.dcm_head_out
        assert f.dcm_ratio_min == pytest.approx(-0.05)
        assert f.dcm_ratio_max == rule.INF
        assert rule.causes(f, PARAMETERS, FREE) == [("DCM",)]
        assert rule.causes(f, PARAMETERS, REDUCED) == reduced
        assert [p["name"] for p in rule._head_and_spouse(scenario)] == ["head"]


def test_a_spouse_under_18_listed_among_the_children_is_the_spouse():
    """A head of 30 earning 100% of the size-3 guideline, a spouse of 17
    whom the draw lists among the children and the prompt heads "Spouse",
    and a child of 6; the spouse's income is 60% of the guideline, so the
    engine counts 160%: reduced price. The spouse's income is a spouse's,
    not a child's, so Medicaid counts it in full: the lowest ratio is 155%,
    and Medicaid certifies at most the reduced price, the engine's answer."""
    base = g(2026, "KS", 3)
    # Social Security survivors' benefits, which the law counts in full: no
    # reading parts from the engine.
    scenario = young_household(
        [("head", 30, 1.0 * base)],
        [("spouse", 17, 0.0, {"social_security_survivors": 0.6 * base}), ("child1", 6)],
    )
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert not f.dcm_head_out
    assert f.dcm_ratio_min == pytest.approx(1.6 - 0.05)
    assert f.dcm_ratio_max == pytest.approx(1.6 * base / g(2025, "KS", 3))
    assert f.dcm_fields == ()
    assert rule.causes(f, PARAMETERS, FREE) == []
    assert rule.causes(f, PARAMETERS, REDUCED) == []
    names = [p["name"] for p in rule._head_and_spouse(scenario)]
    assert names == ["head", "spouse"]
    # Wages: a member under 18 may be a child at school, whose earnings the
    # law counts only from regular work (U1), whatever the role.
    scenario = young_household(
        [("head", 30, 1.0 * base)], [("spouse", 17, 0.6 * base), ("child1", 6)]
    )
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert f.open_fields == ("employment_income",)
    assert (f.open_low, f.open_high) == (pytest.approx(-0.6 * base), 0.0)
    assert f.dcm_ratio_min == pytest.approx(1.6 - 0.05)
    assert rule.causes(f, PARAMETERS, FREE) == [("U1",)]
    assert rule.causes(f, PARAMETERS, REDUCED) == [("U1",)]


def test_a_flagged_child_and_no_flagged_adult_leave_no_adult_the_head():
    """A head of 17 with no income, listed among the children; an adult of
    40, whom the household does not flag, earning 160% of the size-3
    guideline; and a child of 6. The member of 17 is the head, not the first
    adult, so the adult is one other than the head and spouse: its earnings
    are open, since it may be the household's child (U1), and the child may
    be its own, in a Medicaid household without the head (DCM)."""
    wages = 1.6 * g(2026, "KS", 3)
    scenario = young_household(
        [("dependent1", 40, wages)], [("head", 17), ("child1", 6)]
    )
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert f.open_fields == ("employment_income",)
    assert (f.open_low, f.open_high) == (pytest.approx(-wages), 0.0)
    assert f.dcm_head_out and f.dcm_ratio_min == pytest.approx(-0.05)
    assert rule.causes(f, PARAMETERS, FREE) == [("U1",), ("DCM",)]
    assert rule.causes(f, PARAMETERS, REDUCED) == [("U1",), ("DCM",)]
    assert [p["name"] for p in rule._head_and_spouse(scenario)] == ["head"]
    # Where the household flags no one, the first adult is the head.
    scenario = household(state="KS", wages=wages, child_ages=(6, 10))
    assert rule._head_and_spouse(scenario) == scenario["adults"][:1]


# A head or spouse under 18 beside another adult with no other child listed,
# with the fields DCM names: check-7c's smallest C1 and C2 households,
# verify-7's part D and check-7a's Kansas rows 1 and 4 (round 4, the lead's
# call 28).
YOUNG_CORE = {
    "C1": (
        [("dependent1", 18, 0.0, {"social_security_disability": 10_820.0})],
        [("head", 17, 0.0, {"taxable_interest_income": 21_640.0})],
        ("social_security_disability", "taxable_interest_income"),
    ),
    "C2": (
        [("dependent1", 45)],
        [("head", 17, 0.0, {"social_security_survivors": 34_624.0})],
        ("social_security_survivors",),
    ),
    "verify-7 D": (
        [
            ("head", 18, 0.0, {"social_security_survivors": 45_000.0}),
            ("dependent1", 45),
        ],
        [("spouse", 17)],
        ("social_security_survivors",),
    ),
    "check-7a row 1": (
        [("dependent1", 45, 0.0, {"social_security_retirement": 10_000.0})],
        [("head", 17, 0.0, {"social_security_survivors": 25_000.0})],
        ("social_security_retirement", "social_security_survivors"),
    ),
    "check-7a row 4": (
        [
            ("head", 30, 30_000.0),
            ("dependent1", 50, 0.0, {"social_security_retirement": 15_000.0}),
        ],
        [("spouse", 17)],
        ("employment_income", "social_security_retirement"),
    ),
}


@pytest.mark.parametrize("name", sorted(YOUNG_CORE))
def test_a_head_or_spouse_under_18_beside_another_adult_leaves_dcm_open(name):
    """Where a head or spouse under 18 is listed beside another adult and no
    other child, 435.603(d)(2)(ii), (d)(2)(i) and the Manual's p. 37 reach
    the member's Medicaid household, and the facts settle no filing test,
    so DCM's range runs from five points below zero with no top: Medicaid
    may certify the member free, and DCM alone excludes both cells. Every
    member aged 5 to 17 is the head or spouse, so CHILDREN does too. The
    members' income fields are DCM's."""
    adults, children, fields = YOUNG_CORE[name]
    f = rule.facts_from_scenario(young_household(adults, children), PARAMETERS)
    assert f.dcm_head_out
    assert f.dcm_reasons == (rule.DCM_YOUNG_CORE,)
    assert f.dcm_ratio_min == pytest.approx(-0.05)
    assert f.dcm_ratio_max == rule.INF
    assert f.dcm_fields == fields
    assert f.school_age_core_only
    for output in rule.OUTPUTS:
        assert rule.causes(f, PARAMETERS, output) == [("DCM",), ("CHILDREN",)]
    text = rule._clause_text("DCM", f, PARAMETERS)
    assert "435.603(d)(2)(ii)" in text
    assert "so the rule leaves the range open" in text
    assert "{other_adults}" not in text


def test_a_head_and_spouse_too_young_to_be_a_childs_parents():
    """Where every head and spouse is less than 13 years older than a listed
    child, the stated ages rule out a natural parent among them, and the
    draw gives the label "Child N" by age: DCM also reads the child's
    household without them. check-7c's smallest AGE-GAP household (a head of
    19 with wages at 160% of the size-2 guideline and a child of 14): the
    child alone has no income, Medicaid may certify it free, and DCM
    excludes both cells; with a head of 27 the head may be the parent, the
    range is the head's household's (155% to 164%), and both cells are kept.
    The same with a head of 20 and a spouse of 19 beside a child of 8, and
    with a head of 40 and the same spouse."""
    pairs = (
        ([("head", 19, 1.6 * g(2026, "KS")), ("child1", 14)], 27, 2),
        ([("head", 20, 1.6 * g(2026, "KS", 3)), ("spouse", 19), ("child1", 8)], 40, 3),
    )
    for members, older, size in pairs:
        adults = [m for m in members if m[1] >= 18]
        children = [m for m in members if m[1] < 18]
        f = rule.facts_from_scenario(young_household(adults, children), PARAMETERS)
        assert f.dcm_reasons == (rule.DCM_AGE_GAP,)
        assert f.dcm_head_out
        assert f.dcm_ratio_min == pytest.approx(-0.05)
        assert f.dcm_ratio_max == rule.INF
        for output in rule.OUTPUTS:
            assert rule.causes(f, PARAMETERS, output) == [("DCM",)]
        text = rule._clause_text("DCM", f, PARAMETERS)
        assert "less than 13 years older" in text
        adults[0] = ("head", older, *adults[0][2:])
        f = rule.facts_from_scenario(young_household(adults, children), PARAMETERS)
        assert f.dcm_reasons == ()
        assert not f.dcm_head_out
        assert f.dcm_ratio_min == pytest.approx(1.6 - 0.05)
        assert f.dcm_ratio_max == pytest.approx(
            1.6 * g(2026, "KS", size) / g(2025, "KS", size)
        )
        for output in rule.OUTPUTS:
            assert rule.causes(f, PARAMETERS, output) == []


def test_a_child_stated_unrelated_to_the_head_has_a_household_without_it():
    """Call 39: where the words state that a listed child is not related to
    the head or spouse (the prompt prints "is related to head or spouse: no"
    under the child), it is not their child, and 42 CFR 435.603(f)(2)(i)
    sends it to (f)(3), whose household leaves them out. A head of 40 with
    wages that put the head's household just over 185% (191% of the size-2
    guideline less five points): the child alone has no income, Medicaid may
    certify it free, and DCM excludes both cells. With no such statement the
    head's household is the only reading, and both cells are kept."""
    wages = 1.91 * g(2026, "KS")
    unrelated = {"is_related_to_head_or_spouse": False}
    f = rule.facts_from_scenario(
        young_household([("head", 40, wages)], [("child1", 10, 0.0, unrelated)]),
        PARAMETERS,
    )
    assert f.dcm_reasons == (rule.DCM_UNRELATED,)
    assert f.dcm_head_out
    assert f.dcm_ratio_min == pytest.approx(-0.05)
    assert f.dcm_ratio_max == rule.INF
    for output in rule.OUTPUTS:
        assert rule.causes(f, PARAMETERS, output) == [("DCM",)]
    text = rule._clause_text("DCM", f, PARAMETERS)
    assert "a listed child is not related to the head or spouse" in text
    control = rule.facts_from_scenario(
        young_household([("head", 40, wages)], [("child1", 10)]), PARAMETERS
    )
    assert control.dcm_reasons == () and not control.dcm_head_out
    assert control.dcm_ratio_min == pytest.approx(1.91 - 0.05)
    assert control.dcm_ratio_max == pytest.approx(wages / g(2025, "KS"))
    for output in rule.OUTPUTS:
        assert rule.causes(control, PARAMETERS, output) == []


def test_a_dependent_stated_unrelated_changes_no_medicaid_reading():
    """Call 39: DCM certifies the children. A Dependent stated unrelated to
    the head or spouse, beside the head's own child, moves that adult's own
    Medicaid household, not the child's; beside a child the Dependent already
    brings the reading without the head and spouse (DCM_BESIDE_ADULT), with
    every subset of the other adults, so nothing changes."""
    unrelated = {"is_related_to_head_or_spouse": False}
    wages = 1.91 * g(2026, "KS", 3)
    stated = young_household(
        [("head", 40, wages), ("dependent1", 45, 0.0, unrelated)], [("child1", 10)]
    )
    control = young_household(
        [("head", 40, wages), ("dependent1", 45)], [("child1", 10)]
    )
    f = rule.facts_from_scenario(stated, PARAMETERS)
    assert f.dcm_reasons == (rule.DCM_BESIDE_ADULT,)
    assert f == rule.facts_from_scenario(control, PARAMETERS)
    for output in rule.OUTPUTS:
        assert rule.causes(f, PARAMETERS, output) == rule.causes(
            rule.facts_from_scenario(control, PARAMETERS), PARAMETERS, output
        )


def test_a_head_or_spouse_stated_unrelated_beside_a_school_age_member_stops():
    """Call 47: the prompt prints "is related to head or spouse: no" under
    Head or Spouse where that member states the flag False, and a reader may
    take a Spouse so stated for no spouse of the Head, which leaves a
    child's Medicaid household with one of the two. The rule does not take
    that reading, so it stops, naming the member and the flag, wherever
    someone is aged 5 to 17: a head stated unrelated beside a child of 10, a
    spouse beside the same child, and a spouse of 16 (listed among the
    children) with no other child. Where no one is aged 5 to 17 (the only
    statements on a head or spouse in one cached build), every answer is 0
    in every reading and the statement changes nothing: a head beside a
    child of 3, and a spouse in a couple with no child."""
    unrelated = {"is_related_to_head_or_spouse": False}
    wages = 1.91 * g(2026, "KS")
    stops = (
        ("head", [("head", 40, wages, unrelated)], [("child1", 10)]),
        (
            "spouse",
            [("head", 40, wages), ("spouse", 38, 0.0, unrelated)],
            [("child1", 10)],
        ),
        ("spouse", [("head", 40, wages)], [("spouse", 16, 0.0, unrelated)]),
    )
    for member, adults, children in stops:
        with pytest.raises(rule.UnclassifiedField) as stop:
            rule.facts_from_scenario(young_household(adults, children), PARAMETERS)
        message = str(stop.value)
        assert message.endswith("flag is_related_to_head_or_spouse"), message
        assert f": {member} is the head or spouse" in message, message
    quiet = (
        (
            [("head", 40, wages, unrelated)],
            [("head", 40, wages)],
            [("child1", 3)],
        ),
        (
            [("head", 40, wages), ("spouse", 38, 0.0, unrelated)],
            [("head", 40, wages), ("spouse", 38)],
            [],
        ),
    )
    for adults, unstated, children in quiet:
        f = rule.facts_from_scenario(young_household(adults, children), PARAMETERS)
        assert f == rule.facts_from_scenario(
            young_household(unstated, children), PARAMETERS
        )
        for output in rule.OUTPUTS:
            assert rule.causes(f, PARAMETERS, output) == []


BOARD_SET = (
    Path(__file__).resolve().parents[1]
    / "paper/snapshot/20260501/runs/us_full_run_20260612_policyengine_4_16_1_populace"
)


def test_the_loss_floor_bounds_readings_without_the_head():
    """Where DCM takes a household without the head and spouse, that reading
    reaches households smaller than the listed ones (a child alone, or with
    one parent or sibling), where a loss weighs more, so the lowest is also
    at most every member's loss and the household's own over the guideline
    for one person, less five points (round 4, call 43). Check-7c's
    h17/s30/none/d45 household: a head of 17 earning 135% of the size-3
    guideline, a spouse of 30 whose business loses a quarter of it, and a
    Dependent of 45. The young-core reading leaves the spouse out, so
    without the floor the lowest is -0.05; the floor puts it at the spouse's
    loss over the size-1 guideline. The board's scenario_064 (beside another
    adult): the Dependent of 27's pre-tax reductions of wages ($7,995) and
    traditional IRA contribution ($18), $8,013 in all, over the size-1
    guideline give -55.2%; without the floor, -42.0%."""
    base = g(2026, "KS", 3)
    scenario = young_household(
        [
            ("spouse", 30, 0.0, {"self_employment_income": -0.25 * base}),
            ("dependent1", 45),
        ],
        [("head", 17, 1.35 * base)],
    )
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert f.dcm_reasons == (rule.DCM_YOUNG_CORE,)
    assert f.dcm_ratio_min == pytest.approx(-0.25 * base / g(2026, "KS", 1) - 0.05)
    assert f.dcm_ratio_max == rule.INF
    board = {s["id"]: s for s in rule.load_set(BOARD_SET)}
    f = rule.facts_from_scenario(board["scenario_064"], PARAMETERS)
    assert f.dcm_reasons == (rule.DCM_BESIDE_ADULT,)
    assert f.dcm_ratio_min == pytest.approx(-0.55208, abs=5e-6)
    assert f.dcm_ratio_max == rule.INF


def test_every_school_age_member_the_head_or_spouse_is_children():
    """check-7b's household: a head of 54 with $23,219 of Social Security
    and a spouse of 17, in Kansas (no program) and California (free meals
    for all, here as in the engine). The definitions ask whether "the
    household's children" get the meals and treat everyone aged 5 to 17 as
    at school; with the spouse the only member that age, a reader may answer
    0 or answer for the spouse, so CHILDREN excludes both cells, even with
    SNAP receipt stated. With a child of 6 listed too, nothing is excluded."""
    head = ("head", 54, 0.0, {"social_security_retirement": 23_219.0})
    for state in ("KS", "CA"):
        alone = young_household([head], [("spouse", 17)])
        alone["state"] = state
        f = rule.facts_from_scenario(alone, PARAMETERS)
        assert f.school_age_core_only
        assert f.dcm_reasons == ()
        for output in rule.OUTPUTS:
            found = rule.causes(f, PARAMETERS, output)
            assert found == [("CHILDREN",)], (state, output, found)
        text = rule.documentation(f, [("CHILDREN",)], PARAMETERS)
        assert rule.CLAUSES["CHILDREN"].split(":")[0] in text
        alone["spm_unit_inputs"] = {"receives_snap": True}
        f = rule.facts_from_scenario(alone, PARAMETERS)
        assert f.categorical
        for output in rule.OUTPUTS:
            assert rule.causes(f, PARAMETERS, output) == [("CHILDREN",)]
        beside = young_household([head], [("spouse", 17), ("child1", 6)])
        beside["state"] = state
        f = rule.facts_from_scenario(beside, PARAMETERS)
        assert not f.school_age_core_only
        for output in rule.OUTPUTS:
            assert rule.causes(f, PARAMETERS, output) == [], (state, output)


def test_income_the_engine_leaves_out_is_f2():
    found = causes(wages=0.0, adult_inputs={"alimony_income": 60_000.0})
    assert found == [("F2",)]
    # A part of a stated amount adds nothing: overtime inside wages.
    assert (
        causes(wages=1.0 * g(2026), adult_inputs={"fsla_overtime_premium": 30_000.0})
        == []
    )
    # Without its parent it is left-out income.
    assert causes(wages=0.0, adult_inputs={"fsla_overtime_premium": 60_000.0}) == [
        ("F2",)
    ]


def test_an_input_a_stated_parent_overrides_is_left_out():
    # employment_income is always stated, so the engine ignores
    # employment_income_before_lsr; the law may count it.
    f = facts(wages=10_000.0, adult_inputs={"employment_income_before_lsr": 5_000.0})
    assert f.counted == 10_000.0
    assert f.left_out_fields == ("employment_income_before_lsr",)
    assert f.head_start_income == 10_000.0
    # Without its parent, the engine adds it.
    f = facts(adult_inputs={"self_employment_income_before_lsr": 5_000.0})
    assert f.counted == 5_000.0 and f.left_out_fields == ()
    assert f.head_start_income == 5_000.0
    f = facts(
        adult_inputs={
            "self_employment_income": 7_000.0,
            "self_employment_income_before_lsr": 5_000.0,
        }
    )
    assert f.counted == 7_000.0 and f.head_start_income == 7_000.0
    assert f.left_out_fields == ("self_employment_income_before_lsr",)


def test_a_counted_loss_is_loss():
    wages = 1.85 * g(2026) + 2_000
    found = causes(REDUCED, wages=wages, adult_inputs={"rental_income": -4_000.0})
    assert ("LOSS",) in found


def test_a_head_start_age_child_beside_a_school_age_child_is_f1():
    # Wages at 95% of the guideline (Head Start eligible), rental income lifting
    # school-meal income to 168%: the engine gives free meals to the unit.
    size3 = g(2026, size=3)
    found = causes(
        wages=0.95 * size3, child_ages=(4, 10), adult_inputs={"rental_income": 20_000}
    )
    assert found == [("F1",)]
    assert causes(
        REDUCED,
        wages=0.95 * size3,
        child_ages=(4, 10),
        adult_inputs={"rental_income": 20_000},
    ) == [("F1",)]
    # A five-year-old is both Head Start age and school age.
    assert causes(
        wages=0.95 * g(2026), child_ages=(5,), adult_inputs={"rental_income": 20_000}
    ) == [("F1",)]
    # Head Start income above the guideline and no SSI: no spread.
    assert causes(wages=1.6 * size3, child_ages=(4, 10)) == []


def test_possible_ssi_with_a_head_start_age_child_is_f1():
    size3 = g(2026, size=3)
    found = causes(wages=1.7 * size3, child_ages=(4, 10), adult_age=70)
    assert ("F1",) in found


def test_a_status_flag_off_the_school_age_child_is_f1_status():
    found = causes(wages=2.5 * g(2026), adult_inputs={"was_in_foster_care": True})
    assert found == [("F1-status",)]
    # On the only school-age child, the law makes that child free too, if
    # the child is a foster child now; a former one qualifies by income.
    assert causes(wages=2.5 * g(2026), child_inputs={"was_in_foster_care": True}) == [
        ("FOSTER",)
    ]
    # A runaway child has no such second reading.
    assert causes(wages=2.5 * g(2026), child_inputs={"is_runaway_child": True}) == []


def test_an_income_at_an_engine_limit_is_n5_or_guideline_year():
    found = causes(REDUCED, wages=1.85 * g(2026))
    assert ("N5",) in found
    assert ("guideline-year",) in found


def test_stated_receipt_or_homelessness_excludes_nothing():
    band = 1.6 * g(2026)
    for spm in ({"receives_snap": True}, {"receives_tanf": True}, {"fdpir": 100.0}):
        for output in rule.OUTPUTS:
            assert causes(output, state="GA", wages=band, spm=spm) == []
    assert causes(state="GA", wages=band, household_inputs={"is_homeless": True}) == []


def test_no_one_aged_5_to_17_excludes_nothing():
    for ages in ((), (3,), (18,), (2, 4)):
        for output in rule.OUTPUTS:
            assert (
                causes(output, state="GA", wages=1.6 * g(2026), child_ages=ages) == []
            )


def test_an_unclassified_field_stops_the_rule():
    with pytest.raises(rule.UnclassifiedField):
        facts(adult_inputs={"lottery_jackpot": 1.0})
    with pytest.raises(rule.UnclassifiedField):
        facts(adult_inputs={"is_wizard": True})
    with pytest.raises(rule.UnclassifiedField):
        facts(spm={"spm_unit_mystery": 2.0})


def test_the_inputs_traced_through_the_engine_have_their_classes():
    """Call 38 (runs/d2758-round4/probes/b8/engine-readings.md): five inputs
    the draw prints. is_military and the SSTB wage limit change nothing; a
    casualty loss may lower Medicaid's income; the unrecaptured section 1250
    gain, a tax-unit input, is part of a member's long-term capital gain; and
    (call 49) the Form 4952 election is part of the member's own qualified
    dividends or long-term capital gain, and income the engine leaves out
    where the member states neither."""
    wages = 1.6 * g(2026, "KS")
    control = facts(state="KS", wages=wages)
    for inputs in (
        {"is_military": True},
        {"sstb_w2_wages_from_qualified_business": 5_000.0},
    ):
        assert facts(state="KS", wages=wages, adult_inputs=inputs) == control, inputs
    elected = {"investment_income_elected_form_4952": 5_000.0}
    alone = facts(state="KS", wages=wages, adult_inputs=elected)
    assert alone.counted == control.counted
    assert (alone.left_out_low, alone.left_out_high) == (0.0, 5_000.0)
    assert alone.left_out_fields == ("investment_income_elected_form_4952",)
    assert alone.dcm_ratio_min == control.dcm_ratio_min
    # DCM's highest ratio is to the 2025 guideline.
    assert alone.dcm_ratio_max == pytest.approx(
        control.dcm_ratio_max + 5_000.0 / g(2025, "KS")
    )
    for parent in ("qualified_dividend_income", "long_term_capital_gains"):
        # Beside either parent, smaller than the election, it adds nothing.
        stated = {parent: 1_000.0}
        assert facts(
            state="KS", wages=wages, adult_inputs={**stated, **elected}
        ) == facts(state="KS", wages=wages, adult_inputs=stated), parent
    lost = facts(state="KS", wages=wages, adult_inputs={"casualty_loss": 5_000.0})
    assert lost.counted == control.counted and lost.left_out_high == 0.0
    assert lost.dcm_ratio_min == pytest.approx(
        control.dcm_ratio_min - 5_000.0 / g(2026, "KS")
    )
    assert lost.dcm_ratio_max == control.dcm_ratio_max
    assert lost.dcm_fields == ("casualty_loss",)

    def with_gain(adult_inputs=None):
        scenario = household(state="KS", wages=wages, adult_inputs=adult_inputs)
        scenario["tax_unit_inputs"] = {"unrecaptured_section_1250_gain": 5_000.0}
        return rule.facts_from_scenario(scenario, PARAMETERS)

    alone = with_gain()
    assert (alone.left_out_low, alone.left_out_high) == (0.0, 5_000.0)
    assert alone.left_out_fields == ("unrecaptured_section_1250_gain",)
    gains = {"long_term_capital_gains": 8_000.0}
    assert with_gain(gains) == facts(state="KS", wages=wages, adult_inputs=gains)


def test_the_field_classes_do_not_overlap():
    classes = {
        "counted": set(rule.COUNTED),
        "left_out": set(rule.LEFT_OUT),
        "components": set(rule.COMPONENTS),
        "not_income": set(rule.NOT_INCOME),
    }
    for (a, x), (b, y) in itertools.combinations(classes.items(), 2):
        assert not x & y, (a, b, x & y)
    flags = (
        rule.SSI_STATUS_FLAGS
        | rule.STATUS_FLAGS
        | rule.RECEIPT_FLAGS
        | rule.HEAD_START_FLAGS
        | rule.OTHER_FLAGS
    )
    assert not flags & set().union(*classes.values())
    assert set(rule.LAW_INCOME) == set(rule.SCHOOL_MEAL_SOURCES)
    assert rule.MINOR_EARNINGS <= set(rule.SCHOOL_MEAL_SOURCES)
    assert set(rule.factor_order(PARAMETERS)) >= set(rule.STATIC_FACTORS)
    incomes = set(rule.COUNTED) | rule.LEFT_OUT | set(rule.COMPONENTS)
    assert set(rule.DCM_COUNTED) <= incomes
    assert rule.DCM_NOT_COUNTED <= incomes - set(rule.DCM_COUNTED)
    assert rule.DCM_NOT_DEDUCTIONS <= rule.NOT_INCOME
    assert rule.DCM_SELF_EMPLOYED_ONLY <= rule.NOT_INCOME - rule.DCM_NOT_DEDUCTIONS
    assert rule.HEAD_START_COUNTED <= set(rule.COUNTED) | rule.LEFT_OUT
    assert set(rule.OVERRIDDEN_BY) <= set(rule.COUNTED)
    assert set(rule.OVERRIDDEN_BY.values()) <= set(rule.COUNTED)
    assert set(rule.COUNTED.values()) <= set(rule.SCHOOL_MEAL_SOURCES)


def test_the_documentation_names_each_clause_and_the_left_out_fields():
    # GA, reduced-price band, alimony that can lift income past 185%: the
    # reduced-price cell is excluded by F3 or by F2 alone.
    f = facts(
        state="GA", wages=1.6 * g(2026), adult_inputs={"alimony_income": 20_000.0}
    )
    found = rule.causes(f, PARAMETERS, REDUCED)
    assert found == [("F3",), ("F2",)]
    text = rule.documentation(f, found, PARAMETERS)
    assert text.startswith("d2758 rule")
    assert "F3; or F2" in text
    assert "F3 GA copay_both: made up; condition: a made-up condition" in text
    assert rule.CLAUSES["F2"].split(":")[0] in text
    assert "alimony_income" in text
    assert "{fields}" not in text and "{state}" not in text
    f = facts(
        state="TX",
        wages=1.28 * g(2026),
        adult_inputs={"educational_assistance": 0.32 * g(2026)},
    )
    found = rule.causes(f, PARAMETERS, FREE)
    text = rule.documentation(f, found, PARAMETERS)
    assert "UNRECORDED TX" in text and "20 U.S.C. 1087uu" in text
    entry = rule.exclusions([household(state="GA", wages=1.6 * g(2026))], PARAMETERS)
    assert {e["variable"] for e in entry} == set(rule.OUTPUTS)
    for e in entry:
        assert set(e) >= {"scenario_id", "variable", "documentation"}
        assert e["documentation"].strip()


def test_the_records_must_match_the_engines_parameters():
    rule.check_records(PARAMETERS.records, PARAMETERS.state)
    records = dict(PARAMETERS.records)
    records["AL"] = rule.Record(
        "AL",
        True,
        "made up",
        (
            rule.Program(
                "AL-x",
                "copay_both",
                None,
                "x",
                "made up",
                "opened",
                "all",
                None,
                ("2025-26", "2026-27"),
                "state_covers_reduced_price_copay",
                None,
            ),
        ),
    )
    with pytest.raises(ValueError, match="copay_both"):
        rule.check_records(records, PARAMETERS.state)


def test_load_records_refuses_other_files(tmp_path):
    # Another file: the pinned one with its first record marked not complete.
    # Every record is complete, so the mark to flip is always there.
    text = rule.RECORDS_FILE.read_text()
    changed = text.replace('"complete": true', '"complete": false', 1)
    assert changed != text
    path = tmp_path / "records.json"
    path.write_text(changed)
    with pytest.raises(ValueError, match="is not the d2758 records file"):
        rule.load_records(path)
    records, digest = rule.load_records()
    assert digest == rule.RECORDS_SHA256
    assert sorted(records) == sorted(rule.JURISDICTIONS)


def test_load_records_refuses_a_complete_record_without_a_verified_verdict(
    tmp_path, monkeypatch
):
    # Even with the pin moved to it, a file that marks complete a record with
    # a program row no verifier examined is refused (the lead's calls 4 and 8,
    # d2758 round 4). Every record is complete since pass 5, so the test makes
    # one that is not: Colorado's, on the basis "no-verifier".
    data = json.loads(rule.RECORDS_FILE.read_text())
    state = "CO"
    data["jurisdictions"][state]["verdict"]["basis"] = "no-verifier"
    data["jurisdictions"][state]["complete"] = True
    path = tmp_path / "records.json"
    path.write_text(json.dumps(data, indent=1) + "\n")
    monkeypatch.setattr(
        rule, "RECORDS_SHA256", hashlib.sha256(path.read_bytes()).hexdigest()
    )
    with pytest.raises(ValueError, match=f"malformed record {state}"):
        rule.load_records(path)


def test_load_parameters_refuses_other_files(tmp_path):
    for relative in rule.PARAMETER_SHA256:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("description: not the engine's\n")
    with pytest.raises(ValueError, match="is not policyengine-us 2.90.4's"):
        rule.load_parameters(tmp_path)


# The records against the survey ------------------------------------------------

SURVEY_TABLE_FILE = rule.RECORDS_FILE.with_name("school_meal_survey_table.json")
# What a verdict's source must name for each basis.
BASIS_NAMES = {
    "verifier-holds": "verifier HOLDS",
    "verifier-in-part": "verifier IN_PART",
    "none-found-verifier": "verifier HOLDS",
    "no-verifier": "No verifier examined",
}
# What a program's verdict says where a verifier of the survey examined it.
VERIFIED = ("verifier HOLDS", "verifier IN_PART")
# A program a verifier left IN_PART on a note, not on the student's charge:
# the verifier held the cell, so the program has no reading without it (the
# lead's call 6, d2758 round 4).
HELD_CELLS = {"AR-copay"}


def _records_and_table():
    records = json.loads(rule.RECORDS_FILE.read_text(encoding="utf-8"))
    data = SURVEY_TABLE_FILE.read_bytes()
    return records, json.loads(data), hashlib.sha256(data).hexdigest()


def _reads_both_ways(program: dict) -> bool:
    return program["engine"] is None or program["participation"] == "condition"


def test_the_records_name_the_survey_table_they_fold_in():
    records, table, digest = _records_and_table()
    survey = records["survey"]
    assert survey["table_copy"] == "scripts/school_meal_survey_table.json"
    assert survey["table_copy_sha256"] == digest
    assert survey["table"] == table["source"]
    assert survey["table_sha256"] == table["source_sha256"]
    assert sorted(table["jurisdictions"]) == sorted(rule.JURISDICTIONS)
    assert sorted(records["jurisdictions"]) == sorted(rule.JURISDICTIONS)


def test_every_survey_row_is_in_the_records():
    # A row of the survey's table that the engine does not model is in its
    # jurisdiction's record as a program the rule reads both ways, or with a
    # reason it needs no clause. A row the engine models is a program with an
    # engine entry. Each item the first sweep set aside is there too.
    records, table, _ = _records_and_table()
    problems = []
    for state, rows in table["jurisdictions"].items():
        record = records["jurisdictions"][state]
        programs, reasons = record["programs"], record["no_clause"]
        for survey_row in rows["programs"]:
            name = survey_row["name"]
            as_program = [p for p in programs if name in p["survey"]]
            as_reason = [r for r in reasons if r["survey"] == name]
            if survey_row["engine"].startswith("yes"):
                if not any(p["engine"] is not None for p in as_program):
                    problems.append((state, name, "a modeled row, no modeled program"))
            elif not (any(_reads_both_ways(p) for p in as_program) or as_reason):
                problems.append((state, name, "neither read both ways nor reasoned"))
            if as_program and as_reason:
                problems.append((state, name, "both a program and a reason"))
        for index in range(len(rows["mentioned_not_counted"])):
            if not any(item.get("set_aside") == index for item in programs + reasons):
                problems.append((state, index, "a set-aside item not in the record"))
        if rows["none_found"] and any(p["engine"] is not None for p in programs):
            problems.append((state, "none found", "yet a modeled program"))
    assert problems == []


def test_every_program_and_reason_stands_on_the_survey():
    records, table, _ = _records_and_table()
    for state, record in records["jurisdictions"].items():
        rows = table["jurisdictions"][state]
        names = {survey_row["name"] for survey_row in rows["programs"]}
        asides = range(len(rows["mentioned_not_counted"]))
        for program in record["programs"]:
            assert program["verdict"].strip(), (state, program["id"])
            assert set(program["survey"]) <= names, (state, program["id"])
            # A row of the table, an item the first sweep set aside, or an
            # item a later pass found.
            assert (
                program["survey"]
                or program.get("set_aside") in asides
                or program.get("pass_item")
            ), (state, program["id"])
        for item in record["no_clause"]:
            assert item["class"] in rule.NO_CLAUSE_CLASSES, (state, item)
            assert item["reason"].strip() and item["verdict"].strip(), (state, item)
            grounds = [
                item["survey"] in names,
                item["set_aside"] in asides,
                bool(item.get("pass_item")),
            ]
            assert sum(grounds) == 1, (state, item)


def test_a_record_is_complete_only_on_a_verified_verdict():
    records, table, _ = _records_and_table()
    loaded, _ = rule.load_records()
    for state, record in records["jurisdictions"].items():
        verdict, rows = record["verdict"], table["jurisdictions"][state]
        basis = verdict["basis"]
        assert basis in rule.VERDICT_BASES, state
        # The verdict names its source.
        assert BASIS_NAMES[basis] in verdict["source"], state
        assert record["complete"] == (basis in rule.COMPLETE_BASES), state
        # A record is complete only where a verifier examined every program
        # row; an incomplete one has a row no verifier examined (the lead's
        # call 8, d2758 round 4).
        examined = [
            any(words in program["verdict"] for words in VERIFIED)
            for program in record["programs"]
        ]
        assert record["complete"] == all(examined), state
        if basis.startswith("none-found"):
            assert rows["none_found"], state
            assert all(p["engine"] is None for p in record["programs"]), state
        if basis == "verifier-in-part":
            # What the verifier left open is a program the rule reads both ways.
            assert any(_reads_both_ways(p) for p in record["programs"]), state
        for program in record["programs"]:
            # A row a verifier left IN_PART on the student's charge is read
            # both ways.
            if "verifier IN_PART" in program["verdict"]:
                assert _reads_both_ways(program) or program["id"] in HELD_CELLS, (
                    state,
                    program["id"],
                )
        assert loaded[state].complete == record["complete"], state
        assert (loaded[state].basis, loaded[state].verdict) == (
            basis,
            verdict["source"],
        ), state
    # Pass 5's verifiers examined Colorado's and Pennsylvania's last rows
    # (d2758 round 4, the lead's call 14), so every record is complete.
    incomplete = sorted(s for s, r in loaded.items() if not r.complete)
    assert incomplete == []


# Properties -------------------------------------------------------------------

# Clauses that only add law readings (programs, a wider law income, the
# former-foster reading, the reading with no child of the household).
ADDITIVE = (
    "F3",
    "F4",
    "F6",
    "U2",
    "U3",
    "AR-copay_both",
    "UT-copay_lunch",
    "UNRECORDED",
    "F2",
    "U1",
    "LOSS",
    "DCM",
    "FOSTER",
    "CHILDREN",
)
COUNTED_SAMPLE = (
    "rental_income",
    "social_security_retirement",
    "veterans_benefits",
    "educational_assistance",
)
LEFT_SAMPLE = ("alimony_income", "farm_operations_income", "short_term_capital_gains")
DEDUCTION_SAMPLE = (
    "traditional_401k_contributions_desired",
    "employer_sponsored_insurance_premiums",
    "other_health_insurance_premiums",
    "charitable_cash_donations",
)


@st.composite
def drawn(draw):
    state = draw(st.sampled_from(STATES))
    ages = tuple(draw(st.lists(st.integers(0, 18), min_size=0, max_size=3)))
    size = 1 + len(ages)
    base = PARAMETERS.guideline(2026, state, size)
    shares = (1.0, 1.3, 1.6, 1.85, 2.0, 2.24, 2.25, 2.5, 3.0)
    if draw(st.booleans()):
        wages = draw(st.sampled_from(shares)) * base + draw(
            st.sampled_from((-1, 0, 1, 0.4))
        )
    else:
        wages = float(draw(st.integers(0, int(4 * base))))
    adult_inputs = {}
    if draw(st.booleans()):
        adult_inputs[draw(st.sampled_from(COUNTED_SAMPLE))] = float(
            draw(st.integers(-5_000, 20_000))
        )
    if draw(st.booleans()):
        adult_inputs[draw(st.sampled_from(LEFT_SAMPLE))] = float(
            draw(st.integers(-10_000, 30_000))
        )
    if draw(st.booleans()):
        adult_inputs["was_in_foster_care"] = True
    if draw(st.booleans()):
        adult_inputs["weeks_unemployed"] = 10.0
    if draw(st.booleans()):
        adult_inputs[draw(st.sampled_from(DEDUCTION_SAMPLE))] = float(
            draw(st.integers(0, 15_000))
        )
    child_inputs = {}
    if draw(st.booleans()):
        child_inputs[
            draw(st.sampled_from(("was_in_foster_care", "is_runaway_child")))
        ] = True
    if draw(st.booleans()):
        child_inputs["employment_income"] = float(draw(st.integers(0, 15_000)))
    adult_age = draw(st.sampled_from((30, 40, 70)))
    return household(
        state=state,
        wages=wages,
        child_ages=ages,
        adult_age=adult_age,
        adult_inputs=adult_inputs,
        child_inputs=child_inputs,
    )


@settings(max_examples=300, deadline=None, derandomize=True)
@given(drawn(), st.sampled_from(rule.OUTPUTS))
def test_with_no_clause_nothing_is_excluded(scenario, output):
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    assert not rule.can_differ(f, PARAMETERS, output, ())
    # The status spread is the engine's own behavior, not a law reading: with
    # it alone, a cell differs only if a status flag is stated.
    if not f.any_status_flag:
        assert not rule.can_differ(f, PARAMETERS, output, ("F1-status",))


@settings(max_examples=300, deadline=None, derandomize=True)
@given(
    drawn(),
    st.sampled_from(rule.OUTPUTS),
    st.sets(st.sampled_from(rule.factor_order(PARAMETERS))),
    st.sets(st.sampled_from(ADDITIVE), min_size=1),
)
def test_an_added_reading_never_removes_an_exclusion(scenario, output, base, added):
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    excluded = rule.can_differ(f, PARAMETERS, output, base)
    # How often the property asserts: hypothesis's statistics count these.
    event("the base excludes" if excluded else "the base keeps")
    if excluded:
        assert rule.can_differ(f, PARAMETERS, output, set(base) | set(added))


@settings(max_examples=300, deadline=None, derandomize=True)
@given(
    drawn(),
    st.sampled_from(rule.OUTPUTS),
    st.sets(st.sampled_from(ADDITIVE), min_size=1),
)
def test_an_added_reading_never_removes_a_reported_exclusion(scenario, output, added):
    # The base is each clause set the rule reports, so every draw the rule
    # excludes asserts.
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    found = rule.causes(f, PARAMETERS, output)
    event("the rule excludes" if found else "the rule keeps")
    for subset in found:
        assert rule.can_differ(f, PARAMETERS, output, set(subset) | set(added))


# One cell the rule excludes through each additive clause, from the examples
# above. The two properties before this assert only on a draw the rule
# excludes, and nothing fails if hypothesis draws none, so these fixed cells
# are the floor: each must be excluded through its clause, and must stay
# excluded under every added reading.
FLOOR = {
    "F3": (FREE, {"state": "GA", "wages": 1.6 * g(2026)}),
    "F4": (FREE, {"state": "VA", "wages": 1.6 * g(2026)}),
    "F6": (FREE, {"state": "WA", "wages": 2.5 * g(2026)}),
    "U2": (FREE, {"state": "MD", "wages": 2.5 * g(2026)}),
    "U3": (FREE, {"state": "OR", "wages": 3.5 * g(2026)}),
    "AR-copay_both": (REDUCED, {"state": "AR", "wages": 1.6 * g(2026)}),
    "UT-copay_lunch": (FREE, {"state": "UT", "wages": 1.6 * g(2026)}),
    "UNRECORDED": (FREE, {"state": "TX", "wages": 2.5 * g(2026)}),
    "F2": (FREE, {"wages": 0.0, "adult_inputs": {"alimony_income": 60_000.0}}),
    "U1": (
        FREE,
        {
            "wages": 1.2 * g(2026),
            "adult_inputs": {"educational_assistance": 0.3 * g(2026)},
        },
    ),
    "LOSS": (
        REDUCED,
        {
            "wages": 1.85 * g(2026) + 2_000,
            "adult_inputs": {"rental_income": -4_000.0},
        },
    ),
    "DCM": (
        REDUCED,
        {
            "wages": 1.6 * g(2026),
            "adult_inputs": {"child_support_received": 0.4 * g(2026)},
        },
    ),
    "FOSTER": (
        FREE,
        {"wages": 2.5 * g(2026), "child_inputs": {"was_in_foster_care": True}},
    ),
    # A scenario, not facts() keywords: check-7b's household.
    "CHILDREN": (
        REDUCED,
        young_household(
            [("head", 54, 0.0, {"social_security_retirement": 23_219.0})],
            [("spouse", 17)],
        ),
    ),
}


@pytest.mark.parametrize("clause", ADDITIVE)
def test_an_added_reading_never_removes_a_fixed_exclusion(clause):
    output, kwargs = FLOOR[clause]
    if "adults" in kwargs:
        f = rule.facts_from_scenario(kwargs, PARAMETERS)
    else:
        f = facts(**kwargs)
    found = rule.causes(f, PARAMETERS, output)
    assert any(clause in subset for subset in found), found
    for subset in found:
        for added in [(name,) for name in ADDITIVE] + [ADDITIVE]:
            clauses = set(subset) | set(added)
            assert rule.can_differ(f, PARAMETERS, output, clauses), (subset, added)


@settings(max_examples=150, deadline=None, derandomize=True)
@given(drawn(), st.sampled_from(rule.OUTPUTS))
def test_each_reported_clause_set_is_minimal_and_enough(scenario, output):
    f = rule.facts_from_scenario(scenario, PARAMETERS)
    found = rule.causes(f, PARAMETERS, output)
    assert bool(found) == rule.can_differ(f, PARAMETERS, output)
    applicable = set(rule.applicable_factors(f, PARAMETERS))
    for subset in found:
        assert set(subset) <= applicable
        assert rule.can_differ(f, PARAMETERS, output, subset)
        for size in range(len(subset)):
            for smaller in itertools.combinations(subset, size):
                assert not rule.can_differ(f, PARAMETERS, output, smaller)
    if not f.school_age or (f.categorical and not f.school_age_core_only):
        assert found == []


ENDPOINTS = st.sampled_from(
    (-3.0, -1.0, 0.0, 0.5, 1.0, 2.0, 3.5, 5.0, rule.INF, -rule.INF)
)


@st.composite
def intervals(draw):
    lo, hi = sorted((draw(ENDPOINTS), draw(ENDPOINTS)))
    return (lo, draw(st.booleans()), hi, draw(st.booleans()))


def _contains(interval, x):
    lo, lo_open, hi, hi_open = interval
    above = x > lo or (x == lo and not lo_open)
    below = x < hi or (x == hi and not hi_open)
    return above and below


GRID = [x / 4 for x in range(-24, 25)]


@settings(max_examples=300, deadline=None, derandomize=True)
@given(intervals(), intervals())
def test_interval_intersection_matches_points(a, b):
    both = rule._intersect(a, b)
    for x in GRID:
        assert _contains(both, x) == (_contains(a, x) and _contains(b, x))
    if any(_contains(a, x) and _contains(b, x) for x in GRID):
        assert not rule._empty(both)


def test_pieces_cover_the_line_once():
    pieces = list(rule._pieces([1.0, 2.0, 2.0, 5.0]))
    for x in GRID + [1.0, 2.0, 5.0]:
        hits = [piece for piece, _ in pieces if _contains(piece, x)]
        assert len(hits) == 1, x
    for piece, point in pieces:
        assert _contains(piece, point)


def test_rule_is_deterministic():
    scenarios = [
        household(state=s, wages=w * g(2026, s), hid=f"{s}{w}")
        for s in STATES
        for w in (1.0, 1.6, 2.5)
    ]
    assert rule.exclusions(scenarios, PARAMETERS) == rule.exclusions(
        scenarios, PARAMETERS
    )
