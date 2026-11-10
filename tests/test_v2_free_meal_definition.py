"""The v2-pilot free-meals definition (d2727) against the engine it was read
from, policyengine-us 2.90.4.

(a) The state sets recorded beside the definition (FREE_MEAL_STATES_2026,
FREE_MEAL_INCOME_LIMITS_2026) equal the engine's school-meal parameters for
2026, and the programs the engine dates 2026-07-01 are exactly the ones named
here as waiting on d2754.
(b) On a grid of households (every state and D.C.; one adult and one child aged
10; income at 100%, 160% and 250% of the 2026 poverty guideline) the reference
equals an independent function written from the definition's words.
(c) A Hypothesis property does the same for drawn households, including incomes
in the gap between a limit's share of the 2025 and the 2026 guideline.

The wording leaves two engine conventions to Max (d2754): the engine counts
only the state programs in effect on 2026-01-01 and compares 2026 income with
the 2026 guideline all year, while the law adds programs that start with school
year 2026-27 and applies the 2025-based school-year guidelines until June 2026.
The words therefore give one answer for January to June 2026 and another for
July to December. Each case where either differs from the engine is an
expected difference pending d2754, named with its reason; every other case
must agree with both, and a named case that stops differing fails.

The engine runs only with policyengine-us 2.90.4 installed; the module skips
under the board's 2.41.0 (CI and the study's pr249 environment).
"""

from __future__ import annotations

import importlib.metadata
import sys
from functools import lru_cache
from pathlib import Path

import pytest
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import tool_pilot_argon as pilot  # noqa: E402

pytest.importorskip("policyengine_us")
if importlib.metadata.version("policyengine-us") != pilot.FREE_MEAL_DEFINITION_ENGINE:
    pytest.skip(
        "the free-meals definition was read from policyengine-us "
        f"{pilot.FREE_MEAL_DEFINITION_ENGINE}",
        allow_module_level=True,
    )

import household_set as hs  # noqa: E402

from policybench.scenarios import Person, Scenario  # noqa: E402

pytestmark = pytest.mark.slow

OUTPUT = "free_school_meals_eligible"
STATES = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS "
    "MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY"
).split()
FEDERAL_FREE = 1.30  # 42 U.S.C. 1758(b)(1)(A)
FEDERAL_REDUCED = 1.85
# The HHS poverty guidelines (first person, each additional person), as
# gov/hhs/fpg.yaml holds them; test (a) checks them against the engine.
GUIDELINES = {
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
}
# Programs the law starts with school year 2026-27 (or on 2026-07-01). The
# engine reads every parameter at 2026-01-01, so they are not in its 2026
# answer; the definition will say so only if Max rules yes on d2754.
JULY_2026_REASONS = {
    "CT": "P.A. 26-68 RISE funds (CSDE OM 13-26): from SY 2026-27 breakfast is "
    "free to all students and lunch to reduced-price students",
    "SC": "FY2026-27 Proviso 1.103(B): from SY 2026-27 one free breakfast a day "
    "for every public school student not otherwise free",
    "NE": "LB966 (2026), Neb. Rev. Stat. 79-10,139.04: reduced-price students pay "
    "nothing, school years 2026-27 to 2031-32",
    "SD": "2026 S.D. Sess. Laws ch. 84 (HB 1082): no charge to reduced-price "
    "students from July 1, 2026",
    "HI": "Act 139, SLH 2025, HRS 302A-404(c): free meals to 300% of poverty "
    "from SY 2026-27",
}
JULY_2026_ADDITIONS = {
    "state_universal_free_breakfast": {"CT", "SC"},
    "state_covers_reduced_price_copay": {"CT", "NE", "SD"},
    "state_free_income_limit": {"HI": 3.0},
}
GUIDELINE_YEAR_REASON = (
    "guideline year: income above the limit's share of the 2025 guideline that "
    "schools apply until June 2026, and within it of the 2026 guideline the "
    "engine applies all year"
)
# The grid's expected differences pending d2754, by name: all from July 2026
# programs (no grid income falls in a guideline-year gap). CT and NE at 160%
# are not among them: the engine gives that household SNAP ($288 for 2026, the
# minimum benefit), so it is categorically eligible for free meals in every
# reading.
GRID_EXPECTED_DIFFERENCES = {
    ("CT", 2.50): JULY_2026_REASONS["CT"],
    ("SC", 2.50): JULY_2026_REASONS["SC"],
    ("SD", 1.60): JULY_2026_REASONS["SD"],
    ("HI", 2.50): JULY_2026_REASONS["HI"],
}
BOOLEAN_PARAMETERS = tuple(pilot.FREE_MEAL_STATES_2026)
LIMIT_PARAMETERS = tuple(pilot.FREE_MEAL_INCOME_LIMITS_2026)


def guideline(year: int, state: str, size: int) -> int:
    first, extra = GUIDELINES[year].get(state, GUIDELINES[year]["CONTIGUOUS_US"])
    return first + extra * (size - 1)


def _programs(states: dict, limits: dict) -> dict:
    merged: dict[str, float] = {}
    for table in limits.values():
        for state, value in table.items():
            merged[state] = max(merged.get(state, 0.0), value)
    return {
        "all_students": set(states["state_universal_free_meals"])
        | set(states["state_universal_free_breakfast"]),
        "reduced_price": set(states["state_covers_reduced_price_copay"])
        | set(states["state_covers_reduced_price_copay_breakfast_only"])
        | set(states["state_covers_reduced_price_copay_lunch_only"]),
        "limits": merged,
    }


JANUARY = _programs(pilot.FREE_MEAL_STATES_2026, pilot.FREE_MEAL_INCOME_LIMITS_2026)
JULY = _programs(
    {
        name: set(states) | JULY_2026_ADDITIONS.get(name, set())
        for name, states in pilot.FREE_MEAL_STATES_2026.items()
    },
    {
        name: {**limits, **JULY_2026_ADDITIONS.get(name, {})}
        for name, limits in pilot.FREE_MEAL_INCOME_LIMITS_2026.items()
    },
)
# Each reading of the words: the state programs and the guideline year. The
# engine's reading is the one d2754 would state.
READINGS = {
    "engine": (JANUARY, 2026),
    "january_to_june": (JANUARY, 2025),
    "july_to_december": (JULY, 2026),
}


def income_limit(programs: dict, state: str) -> float:
    """The highest share of the guideline at which some meal is free: 130%
    (federal free meals), 185% where a state makes a meal free for students who
    qualify for reduced-price meals, or a state's own higher limit."""
    limit = max(FEDERAL_FREE, programs["limits"].get(state, 0.0))
    if state in programs["reduced_price"]:
        limit = max(limit, FEDERAL_REDUCED)
    return limit


def free_by_the_words(
    reading: str,
    state: str,
    income: float,
    size: int,
    categorical: bool,
    school_age: bool,
) -> int:
    """The definition's words: 1 if someone is aged 5 to 17 and breakfast or
    lunch, or both, is at no charge, through federal free-meal eligibility
    (categorical, or income at or below 130% of the poverty guideline) or a
    state program that makes breakfast, or breakfast and lunch, free for all
    students, makes a meal free for students who qualify for reduced-price
    meals (income at or below 185%), or makes meals free up to a higher
    income limit. The school takes part in every state program open to it."""
    programs, year = READINGS[reading]
    if not school_age:
        return 0
    if categorical or state in programs["all_students"]:
        return 1
    return int(income <= income_limit(programs, state) * guideline(year, state, size))


def expected_differences(
    state: str, income: float, size: int, categorical: bool, school_age: bool
) -> dict[str, str]:
    """The readings whose answer may differ from the engine's pending d2754,
    each with its reason."""
    marks = {}
    if not school_age or categorical or state in JANUARY["all_students"]:
        return marks
    limit = income_limit(JANUARY, state)
    if (
        limit * guideline(2025, state, size)
        < income
        <= limit * guideline(2026, state, size)
    ):
        marks["january_to_june"] = GUIDELINE_YEAR_REASON
    if state in JULY_2026_REASONS:
        args = (state, income, size, categorical, school_age)
        if free_by_the_words("july_to_december", *args) != free_by_the_words(
            "engine", *args
        ):
            marks["july_to_december"] = JULY_2026_REASONS[state]
    return marks


@lru_cache(maxsize=1)
def reference_system():
    return hs.reference_system()


def engine_answer(scenario) -> tuple[int, bool]:
    """The reference for the output, by the ground-truth path household_set
    uses, and whether SNAP or TANF (the household's categorical routes here)
    is positive in the same simulation."""
    from policyengine_us import Simulation

    from policybench.ground_truth import _extract_person_value, _pe_variable_for_output

    simulation = Simulation(
        tax_benefit_system=reference_system(), situation=hs.situation_for(scenario)
    )
    result = simulation.calculate(_pe_variable_for_output(OUTPUT, "us"), hs.YEAR)
    value = float(_extract_person_value(result, scenario, OUTPUT))
    assert value in (0.0, 1.0)
    categorical = bool(
        simulation.calculate("snap", hs.YEAR).sum() > 0
        or simulation.calculate("tanf", hs.YEAR).sum() > 0
    )
    return int(value), categorical


def household(state: str, income: float, child_ages: list[int]) -> Scenario:
    return Scenario(
        id=f"{state}_{income:.0f}",
        state=state,
        filing_status=None,
        adults=[Person("adult1", 40, float(income))],
        children=[
            Person(f"child{index}", age, 0.0)
            for index, age in enumerate(child_ages, start=1)
        ],
    )


def check(state: str, income: float, child_ages: list[int]) -> dict[str, str]:
    """The engine against each reading of the words; returns the expected
    differences that held."""
    size = 1 + len(child_ages)
    school_age = any(5 <= age <= 17 for age in child_ages)
    value, categorical = engine_answer(household(state, income, child_ages))
    args = (state, income, size, categorical, school_age)
    case = (state, income, child_ages, categorical)
    # The recorded sets and the conventions d2754 would state give the engine's
    # answer for every household.
    assert value == free_by_the_words("engine", *args), case
    marks = expected_differences(*args)
    for reading in ("january_to_june", "july_to_december"):
        differs = free_by_the_words(reading, *args) != value
        assert differs == (reading in marks), (case, reading, marks)
    return marks


# (a) ------------------------------------------------------------------------


def _parameters_at(instant: str):
    return reference_system().parameters(instant).gov.usda.school_meals


def _states_on(node, states=STATES) -> set[str]:
    return {state for state in states if bool(node[state])}


def _limits_on(node) -> dict[str, float]:
    return {state: float(node[state]) for state in STATES if float(node[state]) > 0}


def test_the_recorded_state_sets_are_the_engines_for_2026():
    """FREE_MEAL_STATES_2026 and FREE_MEAL_INCOME_LIMITS_2026 equal the engine's
    parameters at 2026-01-01, the instant it reads for the year."""
    school_meals = _parameters_at("2026-01-01")
    for name in BOOLEAN_PARAMETERS:
        assert _states_on(getattr(school_meals, name)) == set(
            pilot.FREE_MEAL_STATES_2026[name]
        ), name
    for name in LIMIT_PARAMETERS:
        assert _limits_on(getattr(school_meals, name)) == pytest.approx(
            pilot.FREE_MEAL_INCOME_LIMITS_2026[name]
        ), name
    assert float(school_meals.income.limit.FREE) == pytest.approx(FEDERAL_FREE)
    assert float(school_meals.income.limit.REDUCED) == pytest.approx(FEDERAL_REDUCED)


def test_the_july_2026_programs_are_the_ones_named_for_d2754():
    """What the engine adds at 2026-07-01 is exactly JULY_2026_ADDITIONS, and it
    drops nothing, so the expected differences cover every program that starts
    within 2026."""
    january = _parameters_at("2026-01-01")
    july = _parameters_at("2026-07-01")
    for name in BOOLEAN_PARAMETERS:
        added = _states_on(getattr(july, name)) - _states_on(getattr(january, name))
        dropped = _states_on(getattr(january, name)) - _states_on(getattr(july, name))
        assert added == JULY_2026_ADDITIONS.get(name, set()), name
        assert not dropped, name
    for name in LIMIT_PARAMETERS:
        before, after = (
            _limits_on(getattr(january, name)),
            _limits_on(getattr(july, name)),
        )
        changed = {s: v for s, v in after.items() if before.get(s) != v}
        assert changed == pytest.approx(JULY_2026_ADDITIONS.get(name, {})), name
        assert set(before) <= set(after), name
    assert set(JULY_2026_REASONS) == set().union(
        *(set(v) for v in JULY_2026_ADDITIONS.values())
    )


def test_no_other_state_parameter_feeds_the_school_meal_tiers():
    """The definition covers every state parameter in gov.usda.school_meals; a
    new one would need its own clause."""
    school_meals = _parameters_at("2026-01-01")
    state_parameters = {
        name for name in school_meals._children if name.startswith("state_")
    }
    assert state_parameters == set(BOOLEAN_PARAMETERS) | set(LIMIT_PARAMETERS)


def test_the_guidelines_are_the_engines():
    for year, groups in GUIDELINES.items():
        fpg = reference_system().parameters(f"{year}-01-01").gov.hhs.fpg
        for group, (first, extra) in groups.items():
            assert float(fpg.first_person[group]) == first, (year, group)
            assert float(fpg.additional_person[group]) == extra, (year, group)


# (b) ------------------------------------------------------------------------


@pytest.mark.parametrize("share", [1.00, 1.60, 2.50])
@pytest.mark.parametrize("state", STATES)
def test_the_reference_follows_the_words_on_the_grid(state, share):
    income = share * guideline(2026, state, 2)
    marks = check(state, income, [10])
    expected = GRID_EXPECTED_DIFFERENCES.get((state, share))
    if expected is None:
        assert not marks, (state, share, marks)
    else:
        assert marks == {"july_to_december": expected}, (state, share, marks)


def test_a_household_with_no_one_aged_5_to_17_gets_0():
    for state in ("CA", "PA", "DC"):
        assert check(state, 10_000.0, [3]) == {}


# (c) ------------------------------------------------------------------------

THRESHOLDS = (FEDERAL_FREE, FEDERAL_REDUCED, 2.24, 2.25, 3.0)


def _near_a_threshold(state: str, income: float, size: int) -> bool:
    """Within $3 of a limit under either guideline year, where the engine's
    float32 ratio and the words' exact comparison can part."""
    return any(
        abs(income - share * guideline(year, state, size)) < 3
        for share in THRESHOLDS
        for year in (2025, 2026)
    )


@st.composite
def drawn_households(draw):
    state = draw(st.sampled_from(STATES))
    child_ages = draw(st.lists(st.integers(5, 17), min_size=1, max_size=3))
    size = 1 + len(child_ages)
    in_gap = draw(st.booleans())
    if in_gap:
        # Between the deciding limit's share of the 2025 and 2026 guidelines.
        limit = income_limit(JANUARY, state)
        low = limit * guideline(2025, state, size)
        high = limit * guideline(2026, state, size)
        income = float(draw(st.integers(int(low) + 1, int(high))))
    else:
        income = float(draw(st.integers(0, 4 * guideline(2026, state, size))))
    assume(not _near_a_threshold(state, income, size))
    return state, income, child_ages


@settings(
    max_examples=40,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)
@given(drawn_households())
def test_the_reference_follows_the_words_for_drawn_households(case):
    state, income, child_ages = case
    check(state, income, child_ages)
