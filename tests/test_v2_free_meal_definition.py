"""The free and reduced-price school-meal definitions against policyengine-us
2.90.4, the engine the study's references come from (d2727, d2758).

The words. by_the_words() reads the two v2-pilot definitions from lists of
state programs recorded here with their legal citations (LAW_2026,
LAW_FROM_JULY_2026, LAW_ENGINE_OMITS), not from the engine's parameters. Each
citation says "opened" when the d2727 record or its check read the law (the
texts are in evidence/d2727/sources and runs/d2727-free-meals/check.md) and
"engine-cited" when it is the reference 2.90.4's parameter file gives and no
one in the d2727 record opened it; for those entries, agreement with the law
rests on the engine's own citation trace. The words give a set of answers,
one for each reading the facts and the law leave open: January to June 2026
(school year 2025-26: the 2025 HHS poverty guideline and the programs then in
force) and July to December (school year 2026-27: the 2026 guideline and the
programs that start then), each with and without the programs the law has and
the engine leaves out (Georgia's and Virginia's reduced-price coverage,
Washington's K-4 schools), at the income the law counts (7 CFR
245.6(a)(5)(ii)). The words count no Head Start route for anyone aged 5 to
17, because the definition treats them as K-12 students.

The rule. scripts/school_meal_exclusions.py (d2758) excludes each cell where a
reading the law leaves open can part from the engine.

(a) The law lists equal the engine's parameters at 2026-01-01 and at
    2026-07-01 but for LAW_ENGINE_OMITS; the guidelines are the engine's; no
    other state parameter feeds the tiers; the sets the source comment
    records (FREE_MEAL_STATES_2026) are the engine's.
(b) A grid: every state and D.C.; incomes at 100% to 300% of the 2026
    guideline, each federal and state limit exactly among them; five kinds of
    household (wages only; a child aged 4 beside one aged 10, with rental
    income; child support; alimony, which the engine leaves out; a sibling
    aged 18). For both outputs, every cell the rule keeps has the engine's
    answer as the words' only answer, and every cell it excludes meets the
    condition of each clause it names. Named cells hold each clause to a case.
(c) The batch simulation gives the reference path's answer, household by
    household, on a sample of the grid and of each set in (e) (a
    differential test). Only households that state the same formula
    variables share a batch, since policyengine-core turns a variable
    stated for one household into an input for every household in the
    simulation; a regression test holds that.
(d) The rule's field table against the engine: each counted field moves the
    engine's school-meal income by its amount and each other field leaves it
    alone; the Head Start income fields; SSI under the rule's cap; no modeled
    unemployment compensation where the rule finds none.
(e) The study's development households and the board's 100: the check of (b).
(f) Hypothesis: drawn households through the same check.
(g) At each limit exactly, the engine gives the inclusive answer the words
    give ("at or below", "up to").

Version. The module runs under policyengine-us 2.90.4. It skips under the
board's pin in pyproject.toml (CI and the pr249 environment install it) and
fails under any other version, so a moved study pin cannot pass silently.
"""

from __future__ import annotations

import importlib.metadata
import json
import math
import os
import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import school_meal_exclusions as rule  # noqa: E402
import tool_pilot_argon as pilot  # noqa: E402

pytest.importorskip("policyengine_us")
INSTALLED = importlib.metadata.version("policyengine-us")
BOARD_PIN = re.search(
    r'"policyengine-us==([^"]+)"', (ROOT / "pyproject.toml").read_text()
).group(1)
STUDY_PIN = pilot.FREE_MEAL_DEFINITION_ENGINE
if INSTALLED == BOARD_PIN and INSTALLED != STUDY_PIN:
    pytest.skip(
        f"policyengine-us {INSTALLED} is the board's pin; this module checks the "
        f"study's {STUDY_PIN}",
        allow_module_level=True,
    )
if INSTALLED != STUDY_PIN or rule.ENGINE_VERSION != STUDY_PIN:
    pytest.fail(
        f"policyengine-us {INSTALLED} is installed; the free-meals definition and "
        f"the d2758 rule were read from {STUDY_PIN} (rule: {rule.ENGINE_VERSION}). "
        "Re-read them against the new engine before moving the pin.",
        pytrace=False,
    )

import household_set as hs  # noqa: E402

from policybench.scenarios import (  # noqa: E402
    Person,
    Scenario,
    scenario_from_dict,
    scenario_to_dict,
)

pytestmark = pytest.mark.slow

FREE_OUTPUT, REDUCED_OUTPUT = rule.FREE_OUTPUT, rule.REDUCED_OUTPUT
OUTPUTS = (FREE_OUTPUT, REDUCED_OUTPUT)
FREE, REDUCED, PAID = "FREE", "REDUCED", "PAID"
STATES = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS "
    "MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY"
).split()

# The law ---------------------------------------------------------------------

# 42 U.S.C. 1758(b)(1)(A): free meals at or below 130% of the poverty
# guideline, reduced-price meals at or below 185%; schools apply the
# guidelines for each July-to-June school year.
FEDERAL_FREE = 1.30
FEDERAL_REDUCED = 1.85
# The HHS poverty guidelines (first person, each additional person); test (a)
# holds them to gov/hhs/fpg.yaml.
GUIDELINES = {
    2025: {"CONTIGUOUS_US": (15_650, 5_500), "AK": (19_550, 6_880), "HI": (17_990, 6_330)},
    2026: {"CONTIGUOUS_US": (15_960, 5_680), "AK": (19_950, 7_100), "HI": (18_360, 6_530)},
}
OPENED = "opened"
CITED = "engine-cited"
KINDS = (
    "universal_meals",  # breakfast and lunch free for all students
    "universal_breakfast",  # breakfast free for all students
    "copay_both",  # both meals free for students who qualify for reduced price
    "copay_breakfast",  # breakfast only
    "copay_lunch",  # lunch only
)
# State programs in force for all of 2026. Each: state -> (citation, status).
LAW_2026 = {
    "universal_meals": {
        "CA": ("Cal. Educ. Code 49501.5 (AB 130, 2021)", CITED),
        "CO": ("C.R.S. 22-82.9-204 (HB 22-1414); opt-in", CITED),
        "MA": ("M.G.L. c. 69, 1C(a)(1) (St. 2023, c. 28)", CITED),
        "ME": ("20-A M.R.S. 6602(1)(H)-(I)", CITED),
        "MI": ("MCL 388.1630d", CITED),
        "MN": ("Minn. Stat. 124D.111, subd. 1c", CITED),
        "NM": ("N.M. Stat. 22-13C-4(A)", CITED),
        "NY": ("Education Law 915-a (L. 2025, ch. 56)", CITED),
        "VT": ("16 V.S.A. 1264(a)(1)(B), 4017", CITED),
    },
    "universal_breakfast": {
        "AR": ("A.C.A. 6-18-722(f) (Act 123 of 2025)", OPENED),
        "DC": ("D.C. Code 38-822.03(a)(1)", OPENED),
        "DE": ("14 Del. C. 4137C(b), (d) (85 Del. Laws c. 110; c. 65, sec. 33)", OPENED),
        # The statute pays schools "to the extent funds are available"; the
        # breakfast-free fact rests on the state's announcements (check F5).
        "PA": ("24 P.S. 13-1337.1(c.2) (Act 33 of 2023)", OPENED),
    },
    "copay_both": {
        "AR": ("A.C.A. 6-18-722(b)(1), (e)(2) (Act 656 of 2023)", CITED),
        "AZ": ("Laws 2025, ch. 233, sec. 31 and Laws 2026, ch. 126, sec. 31 (one-time grants)", CITED),
        "CO": ("C.R.S. 22-82.7-104(1), 22-82.9-105(1)", CITED),
        "DC": ("D.C. Code 38-822.03(b)(1)", CITED),
        "DE": ("14 Del. C. 4137A(b)", CITED),
        "HI": ("HRS 302A-404(b) (Act 139, SLH 2025)", CITED),
        "LA": ("La. R.S. 17:192(B)(3)", CITED),
        "MD": ("Md. Code, Educ. 7-602(d)-(e)", CITED),
        "ME": ("20-A M.R.S. 6602(1)(B), (D)", CITED),
        "MN": ("Minn. Stat. 124D.111, subds. 1, 4; 124D.1158", CITED),
        "NC": ("N.C. Gen. Stat. 115C-264(a1) (S.L. 2025-89)", CITED),
        "NJ": ("N.J.S.A. 18A:33-21.1 (P.L.2019, c.445)", CITED),
        "NM": ("Laws 2020, ch. 12 (HB 10), secs. 1(B), 2", CITED),
        "OH": ("Ohio Rev. Code 3313.819(B)", CITED),
        "OR": ("ORS 327.531, 327.535(6)", CITED),
        "PA": ("24 P.S. 13-1337.1(c.2) (Act 33 of 2023)", CITED),
        "RI": ("R.I. Gen. Laws 16-8-10, 16-8-10.1(a)", CITED),
        "SC": ("Provisos 1.109 (FY2025-26) and 1.103(A) (FY2026-27)", CITED),
        "TX": ("General Appropriations Act 2026-27, Art. VI, TDA riders 29, 31", CITED),
        "VT": ("16 V.S.A. 1264(c)", CITED),
        "WA": ("RCW 28A.235.160(7)", CITED),
    },
    "copay_breakfast": {
        # A reimbursement a school applies for (check N2); the wording's
        # participation statement takes the school as joining.
        "NH": ("RSA 189:11-a, VII(b)", OPENED),
    },
    "copay_lunch": {
        "UT": ("Utah Code 53F-2-423(1)(b), (2)", OPENED),
    },
    # Free meals up to this share of the guideline: state -> (share, citation,
    # status).
    "free_limit": {
        "ND": (2.25, "N.D. H.B. 1013 (2025), sec. 12", OPENED),
        "NJ": (2.24, "N.J.S.A. 18A:33-14a; P.L.2025, c.74 (FY2026)", OPENED),
        "OR": (3.0, "ORS 327.531(2)(a) (HB 2536, 2021)", OPENED),
    },
}
# Programs that begin with school year 2026-27 (or on 2026-07-01).
LAW_FROM_JULY_2026 = {
    "universal_breakfast": {
        "CT": ("P.A. 26-68, RISE funds (CSDE Operational Memorandum 13-26)", OPENED),
        "SC": ("FY2026-27 Appropriations Act, Part IB, Proviso 1.103(B)", OPENED),
    },
    "copay_both": {
        "CT": ("P.A. 26-68, RISE funds (CSDE Operational Memorandum 13-26)", OPENED),
        "NE": ("Neb. Rev. Stat. 79-10,139.04 (LB966, 2026)", OPENED),
        "SD": ("2026 S.D. Sess. Laws ch. 84 (HB 1082), secs. 2-3", OPENED),
    },
    "free_limit": {
        "HI": (3.0, "HRS 302A-404(c) (Act 139, SLH 2025)", OPENED),
    },
}
# Programs in law for 2026 that policyengine-us 2.90.4 leaves out (the rule's
# F3, F4 and F6). Each may or may not reach the household's school, so the
# words take each both ways.
LAW_ENGINE_OMITS = {
    "copay_both": {
        "GA": ("HB 68 (FY2026), item 155.4; the engine keeps GA false by reviewer decision", OPENED),
        "VA": ("2026 Appropriation Act, Item 125, para. 39: 'to reduce or eliminate'", OPENED),
    },
    "universal_meals": {
        "WA": ("RCW 28A.235.135: public schools serving grades K-4 with 30% or more eligible students", OPENED),
    },
}
# The income the law counts, for the fields the grid states (7 CFR
# 245.6(a)(5)(ii): "earnings, wages, welfare, pensions, support payments,
# unemployment compensation, social security and other cash income").
LAW_INCOME_FIELDS = {
    "employment_income": "earnings, wages",
    "rental_income": "other cash income",
    "child_support_received": "support payments",
    "alimony_income": "support payments",
}
# Computed benefits the law counts as income (welfare, SSI, unemployment).
COMPUTED_INCOME = ("tanf", "ssi", "total_unemployment_compensation")
# Stated inputs a computed total passes through: total_unemployment_compensation
# returns a nonzero stated unemployment_compensation in place of the modeled
# amount (variables/household/income/person/total_unemployment_compensation.py).
STATED_PARTS = {"unemployment_compensation": "total_unemployment_compensation"}
ENGINE_NAMES = {
    "universal_meals": "state_universal_free_meals",
    "universal_breakfast": "state_universal_free_breakfast",
    "copay_both": "state_covers_reduced_price_copay",
    "copay_breakfast": "state_covers_reduced_price_copay_breakfast_only",
    "copay_lunch": "state_covers_reduced_price_copay_lunch_only",
}
ENGINE_LIMIT_NAMES = ("state_free_income_limit", "state_free_income_limit_breakfast_only")
JULY_STATES = frozenset().union(*(set(v) for v in LAW_FROM_JULY_2026.values()))
STATUS_FLAGS = ("was_in_foster_care", "is_runaway_child", "is_migratory_child")


def guideline(year: int, state: str, size: int) -> int:
    first, extra = GUIDELINES[year].get(state, GUIDELINES[year]["CONTIGUOUS_US"])
    return first + extra * (size - 1)


def law_states(kind: str, july: bool) -> set[str]:
    states = set(LAW_2026[kind])
    if july:
        states |= set(LAW_FROM_JULY_2026.get(kind, {}))
    return states


def law_limit(state: str, july: bool) -> float:
    entries = [LAW_2026["free_limit"].get(state)]
    if july:
        entries.append(LAW_FROM_JULY_2026["free_limit"].get(state))
    return max((entry[0] for entry in entries if entry), default=0.0)


def law_options(state: str, july: bool) -> list[dict[str, bool]]:
    options = [{kind: state in law_states(kind, july) for kind in KINDS}]
    for kind, states in LAW_ENGINE_OMITS.items():
        if state in states:
            options += [{**option, kind: True} for option in options]
    return options


def meals_by_the_words(income: float, g: float, option: dict, limit: float):
    """Breakfast and lunch under the definition's routes: federal free meals
    (130%), federal reduced price (185%), a state's higher free limit, universal
    meals or breakfast, and coverage of the reduced price for both meals or
    one."""
    if income <= FEDERAL_FREE * g:
        federal = FREE
    elif income <= FEDERAL_REDUCED * g:
        federal = REDUCED
    else:
        federal = PAID
    higher_limit = limit > 0 and income <= limit * g
    common = federal == FREE or higher_limit or option["universal_meals"]
    breakfast_free = (
        common
        or option["universal_breakfast"]
        or (federal == REDUCED and (option["copay_both"] or option["copay_breakfast"]))
    )
    lunch_free = common or (
        federal == REDUCED and (option["copay_both"] or option["copay_lunch"])
    )
    return (
        FREE if breakfast_free else federal,
        FREE if lunch_free else federal,
    )


@dataclass(frozen=True)
class Case:
    """What the words read: the state and size, whether a school-age child has
    a status of their own (foster, runaway, migrant) or not, categorical
    eligibility for the whole family (SNAP, TANF, FDPIR, homelessness), and the
    range of the income the law counts."""

    state: str
    size: int
    flagged: bool
    unflagged: bool
    categorical: bool
    low: float
    high: float


def by_the_words(output: str, case: Case, periods=("january_to_june", "july_to_december")):
    if not (case.flagged or case.unflagged):
        return {0}
    if case.categorical:
        return {int(output == FREE_OUTPUT)}
    answers = set()
    for period in periods:
        july = period == "july_to_december"
        g = guideline(2026 if july else 2025, case.state, case.size)
        limit = law_limit(case.state, july)
        cuts = {FEDERAL_FREE * g, FEDERAL_REDUCED * g} | ({limit * g} if limit else set())
        incomes = {case.low, case.high}
        for cut in cuts:
            if case.low <= cut <= case.high:
                incomes.add(cut)
            if case.low <= cut < case.high:
                incomes.add(min(cut + 0.01, case.high))
        for option in law_options(case.state, july):
            for income in incomes:
                meals = meals_by_the_words(income, g, option, limit)
                if output == FREE_OUTPUT:
                    answers.add(int(case.flagged or (case.unflagged and FREE in meals)))
                else:
                    answers.add(int(case.unflagged and REDUCED in meals))
    return answers


# The engine --------------------------------------------------------------------

ENGINE_VARIABLES = (
    "free_school_meals",
    "reduced_price_school_meals",
    "school_meal_countable_income",
    "head_start_gross_income",
    "snap",
    *COMPUTED_INCOME,
)
GROUPS = ("marital_units", "tax_units", "spm_units", "families", "households")


@lru_cache(maxsize=1)
def reference_system():
    return hs.reference_system()


@lru_cache(maxsize=1)
def parameters():
    return rule.load_parameters()


def _formula_inputs(situation: dict) -> frozenset:
    """The variables with a formula (or adds or subtracts) that a situation
    states, with their periods. policyengine-core makes a variable stated for
    any entity an input for that entity's whole population, with the default
    value elsewhere (simulation_builder.py add_variable_value and
    finalize_variables_init), so a household that states such a variable
    would replace the formula of every household batched with it. A pure
    input left unstated takes its default anyway."""
    variables = reference_system().variables
    stated = set()
    for plural in ("people", *GROUPS):
        for data in situation[plural].values():
            for name, value in data.items():
                if name == "members":
                    continue
                variable = variables.get(name)
                if variable is None or not variable.is_input_variable():
                    periods = tuple(sorted(value)) if isinstance(value, dict) else ()
                    stated.add((name, periods))
    return frozenset(stated)


def simulate(scenarios, variables=ENGINE_VARIABLES) -> list[dict[str, float]]:
    """Each household's variables, summed over its entities. Households that
    state the same formula variables share one simulation, each under its
    own prefix, so each gets what its own simulation gives."""
    situations = [hs.situation_for(scenario) for scenario in scenarios]
    batches: dict[frozenset, list[int]] = {}
    for index, situation in enumerate(situations):
        batches.setdefault(_formula_inputs(situation), []).append(index)
    out: list = [None] * len(scenarios)
    for indices in batches.values():
        values = _simulate_batch([situations[i] for i in indices], variables)
        for index, value in zip(indices, values):
            out[index] = value
    return out


def _simulate_batch(situations, variables) -> list[dict[str, float]]:
    from policyengine_us import Simulation

    merged = {"people": {}, **{group: {} for group in GROUPS}}
    for index, situation in enumerate(situations):
        prefix = f"s{index}_"
        for name, data in situation["people"].items():
            merged["people"][prefix + name] = data
        for group in GROUPS:
            for key, data in situation[group].items():
                merged[group][prefix + key] = {
                    **data,
                    "members": [prefix + member for member in data["members"]],
                }
    simulation = Simulation(tax_benefit_system=reference_system(), situation=merged)
    out = [dict.fromkeys(variables, 0.0) for _ in situations]
    for variable in variables:
        values = simulation.calculate(variable, hs.YEAR)
        entity = reference_system().variables[variable].entity.key
        ids = simulation.populations[entity].ids
        assert len(ids) == len(values), variable
        for entity_id, value in zip(ids, values):
            index = int(str(entity_id).split("_", 1)[0][1:])
            out[index][variable] += float(value)
    return out


def reference_value(scenario, output: str) -> int:
    """The output by the ground-truth path household_set uses."""
    from policyengine_us import Simulation

    from policybench.ground_truth import _extract_person_value, _pe_variable_for_output

    simulation = Simulation(
        tax_benefit_system=reference_system(), situation=hs.situation_for(scenario)
    )
    result = simulation.calculate(_pe_variable_for_output(output, "us"), hs.YEAR)
    value = float(_extract_person_value(result, scenario, output))
    assert value in (0.0, 1.0)
    return int(value)


def engine_answers(values: dict) -> dict[str, int]:
    return {
        FREE_OUTPUT: int(values["free_school_meals"] > 0),
        REDUCED_OUTPUT: int(values["reduced_price_school_meals"] > 0),
    }


# Households and the check ------------------------------------------------------


def _people(data: dict) -> list[dict]:
    return list(data.get("adults", [])) + list(data.get("children", []))


def _groups(data: dict) -> dict:
    merged = {}
    for entity in ("tax_unit_inputs", "spm_unit_inputs", "household_inputs"):
        merged.update(data.get(entity) or {})
    return merged


def stated_categorical(data: dict) -> bool:
    groups = _groups(data)
    return (
        groups.get("receives_snap") is True
        or groups.get("receives_tanf") is True
        or groups.get("is_homeless") is True
        or bool(groups.get("fdpir"))
    )


def school_age_flags(data: dict) -> tuple[bool, bool]:
    flagged = unflagged = False
    for person in _people(data):
        if 5 <= int(person["age"]) <= 17:
            status = any((person.get("inputs") or {}).get(f) is True for f in STATUS_FLAGS)
            flagged |= status
            unflagged |= not status
    return flagged, unflagged


def clause_conditions(data: dict, facts: rule.Facts) -> dict[str, bool]:
    """Whether each clause's trigger is in the household: read from the stated
    facts (state, ages, fields) and, for the income clauses, the income range
    the rule takes (its counted income, the SSI cap, left-out and loss amounts)."""
    p = parameters()
    state = data["state"]
    size = len(_people(data))
    ages = [int(person["age"]) for person in _people(data)]
    persons = [
        {"employment_income": person.get("employment_income", 0.0), **(person.get("inputs") or {})}
        for person in _people(data)
    ]
    cap = facts.ssi_people * 12 * p.ssi_individual_monthly
    engine_high = math.inf if facts.modeled_ui else facts.counted + cap
    law_low = facts.counted + min(0.0, facts.left_out_low)
    law_high = (
        math.inf
        if (facts.modeled_ui or facts.ssi_people)
        else facts.counted + cap + facts.left_out_high - facts.counted_losses
    )
    shares = {FEDERAL_FREE, FEDERAL_REDUCED} | {
        law_limit(state, july) for july in (False, True)
    }
    engine = p.programs(state, rule.JANUARY)
    shares |= {engine.free_limit, engine.free_limit_breakfast}
    shares.discard(0.0)

    def meets(low, high, a, b):  # [low, high] meets (a, b]
        return high > a and low <= b

    g25, g26 = guideline(2025, state, size), guideline(2026, state, size)
    gap = any(meets(law_low - 1, law_high + 1, s * g25, s * g26) for s in shares)
    engine_limits = [
        s * g26
        for s in (FEDERAL_FREE, FEDERAL_REDUCED, engine.free_limit, engine.free_limit_breakfast)
        if s
    ]
    head_start_limits = [p.head_start_statutory * g26, p.head_start_discretionary * g26]
    near = any(
        meets(facts.counted - 1, engine_high + 1, limit - 1, limit) or abs(facts.counted - limit) <= 1
        for limit in engine_limits
    ) or (
        facts.head_start_age
        and any(abs(facts.head_start_income - limit) <= 1 for limit in head_start_limits)
    )
    return {
        "guideline-year": gap,
        "program-date": state in JULY_STATES,
        "F3": state == "GA",
        "F4": state == "VA",
        "F6": state == "WA",
        "F2": bool(facts.left_out_fields) or facts.ssi_people > 0,
        "LOSS": any(
            name in rule.COUNTED and isinstance(value, (int, float)) and not isinstance(value, bool) and value < 0
            for person in persons
            for name, value in person.items()
        ),
        "F1": any(3 <= age < 6 for age in ages),
        "F1-status": any(person.get(flag) is True for person in persons for flag in STATUS_FLAGS),
        "N5": near,
    }


@dataclass
class Checked:
    scenario_id: str
    output: str
    engine: int
    words: set
    causes: list
    categorical: bool


def check_households(dicts, values, law_ranges) -> list[Checked]:
    """For each household and output: the engine's answer, the words' answers
    and the rule's clauses. Fails if the rule keeps a cell whose words have
    another answer, or names a clause whose trigger the household lacks."""
    p = parameters()
    checked = []
    for data, value, (low, high) in zip(dicts, values, law_ranges):
        facts = rule.facts_from_scenario(data, p)
        flagged, unflagged = school_age_flags(data)
        categorical = (
            stated_categorical(data) or value["snap"] > 0 or value["tanf"] > 0
        )
        case = Case(data["state"], len(_people(data)), flagged, unflagged, categorical, low, high)
        engine = engine_answers(value)
        conditions = clause_conditions(data, facts)
        for output in OUTPUTS:
            found = rule.causes(facts, p, output)
            words = by_the_words(output, case)
            if not found:
                assert words == {engine[output]}, (data["id"], output, engine[output], words, case)
            for subset in found:
                missing = [name for name in subset if not conditions[name]]
                assert not missing, (data["id"], output, subset, missing)
            checked.append(
                Checked(str(data["id"]), output, engine[output], words, found, categorical)
            )
    return checked


def report(name: str, payload) -> None:
    folder = os.environ.get("POLICYBENCH_FREE_MEAL_REPORT")
    if folder:
        path = Path(folder) / f"{name}.json"
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def summarize(checked: list[Checked]) -> dict:
    out = {}
    for output in OUTPUTS:
        rows = [c for c in checked if c.output == output]
        excluded = [c for c in rows if c.causes]
        out[output] = {
            "cells": len(rows),
            "excluded": len(excluded),
            "excluded_where_the_words_agree": sum(
                1 for c in excluded if c.words == {c.engine}
            ),
            "by_clause": {
                name: sum(1 for c in excluded if any(name in s for s in c.causes))
                for name in rule.FACTORS
            },
        }
    return out


# (a) ----------------------------------------------------------------------------


def _parameters_at(instant: str):
    return reference_system().parameters(instant).gov.usda.school_meals


def _states_on(node) -> set[str]:
    return {state for state in STATES if bool(node[state])}


def _limits_on(node) -> dict[str, float]:
    return {state: float(node[state]) for state in STATES if float(node[state]) > 0}


def test_every_law_entry_has_a_citation():
    for table in (LAW_2026, LAW_FROM_JULY_2026, LAW_ENGINE_OMITS):
        for kind, entries in table.items():
            assert kind in KINDS or kind == "free_limit", kind
            for state, entry in entries.items():
                assert state in STATES, (kind, state)
                assert entry[-1] in (OPENED, CITED), (kind, state)
                assert entry[-2].strip(), (kind, state)
    for kind, entries in LAW_ENGINE_OMITS.items():
        assert not set(entries) & law_states(kind, True), kind


@pytest.mark.parametrize("instant,july", [("2026-01-01", False), ("2026-07-01", True)])
def test_the_law_lists_are_the_engines_but_for_the_omitted_programs(instant, july):
    meals = _parameters_at(instant)
    for kind, name in ENGINE_NAMES.items():
        engine = _states_on(getattr(meals, name))
        assert engine == law_states(kind, july), (instant, kind)
        assert not engine & set(LAW_ENGINE_OMITS.get(kind, {})), (instant, kind)
    limits = _limits_on(meals.state_free_income_limit)
    assert limits == pytest.approx(
        {state: law_limit(state, july) for state in STATES if law_limit(state, july)}
    ), instant
    assert _limits_on(meals.state_free_income_limit_breakfast_only) == {}, instant
    assert float(meals.income.limit.FREE) == pytest.approx(FEDERAL_FREE)
    assert float(meals.income.limit.REDUCED) == pytest.approx(FEDERAL_REDUCED)


def test_the_source_comments_recorded_sets_are_the_engines_for_2026():
    meals = _parameters_at("2026-01-01")
    for name, states in pilot.FREE_MEAL_STATES_2026.items():
        assert _states_on(getattr(meals, name)) == set(states), name
    for name, limits in pilot.FREE_MEAL_INCOME_LIMITS_2026.items():
        assert _limits_on(getattr(meals, name)) == pytest.approx(limits), name


def test_no_other_state_parameter_feeds_the_school_meal_tiers():
    meals = _parameters_at("2026-01-01")
    found = {name for name in meals._children if name.startswith("state_")}
    assert found == set(ENGINE_NAMES.values()) | set(ENGINE_LIMIT_NAMES)
    assert set(rule.STATE_PARAMETERS) == found


def test_the_guidelines_are_the_engines():
    for year, groups in GUIDELINES.items():
        fpg = reference_system().parameters(f"{year}-01-01").gov.hhs.fpg
        for group, (first, extra) in groups.items():
            assert float(fpg.first_person[group]) == first, (year, group)
            assert float(fpg.additional_person[group]) == extra, (year, group)
    p = parameters()
    for year in (2025, 2026):
        for state in ("AL", "AK", "HI"):
            assert p.guideline(year, state, 3) == guideline(year, state, 3)


# (b) ----------------------------------------------------------------------------

SHARES = (1.00, 1.30, 1.60, 1.85, 2.00, 2.24, 2.25, 2.50, 3.00)
# Each kind of household: the children's ages, and how its income splits.
KINDS_OF_HOUSEHOLD = {
    "wages": ((10,), {"employment_income": 1.0}),
    "preschool": ((4, 10), {"employment_income": 0.6, "rental_income": 0.4}),
    "support": ((10,), {"employment_income": 0.5, "child_support_received": 0.5}),
    "alimony": ((10,), {"employment_income": 0.7, "alimony_income": 0.3}),
    "older": ((10, 18), {"employment_income": 1.0}),
}


def grid_household(kind: str, state: str, share: float) -> Scenario:
    ages, parts = KINDS_OF_HOUSEHOLD[kind]
    total = share * guideline(2026, state, 1 + len(ages))
    amounts = {field: round(total * part, 2) for field, part in parts.items()}
    # Wages take the rounding remainder, so the parts add to the total.
    amounts["employment_income"] = round(total - sum(
        v for f, v in amounts.items() if f != "employment_income"
    ), 2)
    inputs = {f: v for f, v in amounts.items() if f != "employment_income"}
    return Scenario(
        id=f"{kind}_{state}_{share:.2f}",
        state=state,
        filing_status=None,
        adults=[Person("adult1", 40, amounts["employment_income"], inputs)],
        children=[Person(f"child{i}", age, 0.0) for i, age in enumerate(ages, start=1)],
    )


def law_income(scenario: Scenario, value: dict) -> float:
    stated = 0.0
    for person in scenario.all_people:
        stated += person.employment_income
        for field, amount in person.inputs.items():
            assert field in LAW_INCOME_FIELDS, field
            stated += float(amount)
    return stated + sum(value[name] for name in COMPUTED_INCOME)


@lru_cache(maxsize=1)
def grid():
    scenarios = [
        grid_household(kind, state, share)
        for kind in KINDS_OF_HOUSEHOLD
        for state in STATES
        for share in SHARES
    ]
    return scenarios, simulate(scenarios)


@lru_cache(maxsize=1)
def grid_checked():
    scenarios, values = grid()
    dicts = [scenario_to_dict(s) for s in scenarios]
    ranges = [(law_income(s, v),) * 2 for s, v in zip(scenarios, values)]
    return {c.scenario_id + "|" + c.output: c for c in check_households(dicts, values, ranges)}


def test_the_engine_leaves_out_alimony_and_counts_the_rest():
    scenarios, values = grid()
    for scenario, value in zip(scenarios, values):
        alimony = sum(p.inputs.get("alimony_income", 0.0) for p in scenario.all_people)
        assert value["school_meal_countable_income"] == pytest.approx(
            law_income(scenario, value) - alimony, abs=0.02
        ), scenario.id


def test_outside_the_rule_the_words_and_the_engine_agree_on_the_grid():
    checked = list(grid_checked().values())
    assert len(checked) == 2 * len(STATES) * len(SHARES) * len(KINDS_OF_HOUSEHOLD)
    summary = summarize(checked)
    report("grid", summary)
    # The rule keeps most of the grid: it is not a blanket exclusion.
    for output in OUTPUTS:
        assert summary[output]["excluded"] < summary[output]["cells"] / 2, summary


NAMED = {
    # (household, output): the rule's clause sets.
    ("wages_GA_1.60", FREE_OUTPUT): [("F3",)],
    ("wages_GA_1.60", REDUCED_OUTPUT): [("F3",)],
    ("wages_VA_1.60", FREE_OUTPUT): [("F4",)],
    ("wages_VA_1.60", REDUCED_OUTPUT): [("F4",)],
    ("wages_WA_2.50", FREE_OUTPUT): [("F6",)],
    ("wages_WA_2.50", REDUCED_OUTPUT): [],
    ("wages_CT_2.50", FREE_OUTPUT): [("program-date",)],
    ("wages_SD_1.60", FREE_OUTPUT): [("program-date",)],
    ("wages_HI_2.50", FREE_OUTPUT): [("program-date",)],
    ("preschool_AL_1.60", FREE_OUTPUT): [("F1",)],
    ("preschool_AL_1.60", REDUCED_OUTPUT): [("F1",)],
    ("alimony_AL_1.60", FREE_OUTPUT): [("F2",)],
    ("alimony_AL_1.60", REDUCED_OUTPUT): [("F2",)],
    ("wages_AL_1.30", FREE_OUTPUT): [("guideline-year",), ("N5",)],
    ("wages_AL_1.60", FREE_OUTPUT): [],
    ("wages_AL_1.60", REDUCED_OUTPUT): [],
    ("wages_AL_2.50", FREE_OUTPUT): [],
}


@pytest.mark.parametrize("key", sorted(NAMED), ids=lambda k: f"{k[0]}-{k[1][:4]}")
def test_named_cells(key):
    household, output = key
    checked = grid_checked()[f"{household}|{output}"]
    assert checked.causes == NAMED[key], (key, checked)
    if NAMED[key] and not checked.categorical:
        # The exclusion is real: some reading of the words parts from the engine.
        assert checked.words != {checked.engine}, checked


# (c) ----------------------------------------------------------------------------


def test_the_batch_simulation_is_the_reference_path():
    scenarios, values = grid()
    sample = list(range(0, len(scenarios), 97))
    for index in sample:
        engine = engine_answers(values[index])
        for output in OUTPUTS:
            assert reference_value(scenarios[index], output) == engine[output], (
                scenarios[index].id,
                output,
            )


def test_a_stated_formula_variable_does_not_reach_another_household():
    """Self-employment income stated beside one household's
    self_employment_income_before_lsr: batched, each household keeps what
    its own simulation gives."""
    alone = _probe("self_employment_income_before_lsr", 1_000.0)
    other = _probe("self_employment_income", 5_000.0)
    together = simulate([alone, other])
    assert together[0] == simulate([alone])[0]
    assert together[1] == simulate([other])[0]
    assert together[0]["school_meal_countable_income"] == pytest.approx(101_000.0)


# (d) ----------------------------------------------------------------------------


def _probe(
    field,
    amount: float,
    wages: float = 100_000.0,
    state: str = "TX",
    beside: dict | None = None,
):
    """A household of one adult and a child aged 10, with ``field`` stated on
    the entity the engine defines it for (and the adult's ``beside`` inputs);
    None if the engine has no such variable."""
    person_inputs = dict(beside or {})
    groups = {"tax_unit": {}, "spm_unit": {}, "household": {}}
    if field is not None:
        variable = reference_system().variables.get(hs.RENAME.get(field, field))
        if variable is None:
            return None
        entity = variable.entity.key
        (person_inputs if entity == "person" else groups[entity])[field] = amount
    suffix = "".join(f"_with_{name}" for name in sorted(beside or {}))
    return Scenario(
        id=f"probe_{field}_{wages:.0f}{suffix}",
        state=state,
        filing_status=None,
        adults=[Person("adult1", 40, wages, person_inputs)],
        children=[Person("child1", 10, 0.0)],
        tax_unit_inputs=groups["tax_unit"],
        spm_unit_inputs=groups["spm_unit"],
        household_inputs=groups["household"],
    )


def test_the_rules_field_table_is_the_engines():
    """Each field the rule classes, stated at $1,000 beside $100,000 of wages
    and beside none, and each input a stated parent overrides, stated beside
    that parent: the engine's school-meal income and Head Start income move
    exactly as the rule's counted income and Head Start income do. Every
    person states employment_income (Scenario.to_pe_household), so the
    employment_income_before_lsr probes are overridden ones already."""
    from policybench.scenarios import PE_DROPPED_INPUTS

    p = parameters()
    fields = sorted(
        set(rule.COUNTED) | rule.LEFT_OUT | set(rule.COMPONENTS) | rule.NOT_INCOME
    )
    probes, missing = [], []
    for wages in (100_000.0, 0.0):
        base = _probe(None, 0.0, wages)
        probes.append((base, base))
        for field in fields:
            scenario = _probe(field, 1_000.0, wages)
            if scenario is None:
                missing.append(field)
            else:
                probes.append((base, scenario))
        for child, parent in sorted(rule.OVERRIDDEN_BY.items()):
            with_parent = _probe(parent, 1_000.0, wages)
            both = _probe(child, 1_000.0, wages, beside={parent: 1_000.0})
            if with_parent is not None and both is not None:
                probes.append((with_parent, both))
    dropped = set().union(*PE_DROPPED_INPUTS.values())
    assert set(missing) <= dropped, sorted(set(missing) - dropped)
    unique = {s.id: s for pair in probes for s in pair}
    values = dict(zip(unique, simulate(list(unique.values()))))
    mismatches = []
    for base, scenario in probes:
        b, v = values[base.id], values[scenario.id]
        adult = base.adults[0]
        if adult.inputs.get("employment_income", adult.employment_income) > 10_000:
            assert b["snap"] == 0 and b["tanf"] == 0, ("SNAP or TANF", base.id)
        facts_base = rule.facts_from_scenario(scenario_to_dict(base), p)
        facts = rule.facts_from_scenario(scenario_to_dict(scenario), p)
        # Computed benefits (SSI, TANF, UI) are not stated fields: take them
        # out of the engine's income before comparing.
        computed = sum(v[name] - b[name] for name in COMPUTED_INCOME)
        # A stated part of a computed total is a stated field, which the rule
        # counts: take only the rest as computed.
        for part in STATED_PARTS:
            computed -= scenario.adults[0].inputs.get(part, 0.0) - base.adults[
                0
            ].inputs.get(part, 0.0)
        moved = v["school_meal_countable_income"] - b["school_meal_countable_income"]
        expected = facts.counted - facts_base.counted
        if abs(moved - computed - expected) > 0.01:
            mismatches.append(("school meals", scenario.id, moved, computed, expected))
        moved = v["head_start_gross_income"] - b["head_start_gross_income"]
        expected = facts.head_start_income - facts_base.head_start_income
        if abs(moved - expected) > 0.01:
            mismatches.append(("head start", scenario.id, moved, expected))
    # Every mismatch at once, so one run names them all.
    assert not mismatches, mismatches


def test_ssi_stays_under_the_rules_cap():
    cap = 12 * parameters().ssi_individual_monthly
    scenarios = [
        Scenario(
            id=f"ssi_{state}",
            state=state,
            filing_status=None,
            adults=[Person("adult1", 70, 0.0), Person("adult2", 72, 0.0)],
            children=[Person("child1", 10, 0.0)],
        )
        for state in ("AL", "CA", "NJ", "NY")
    ]
    for scenario, value in zip(scenarios, simulate(scenarios)):
        assert 0 < value["ssi"] <= 2 * cap + 0.01, (scenario.id, value["ssi"])


def test_no_modeled_unemployment_compensation_where_the_rule_finds_none():
    p = parameters()
    scenarios, expected = [], []
    for state in STATES:
        for weeks in sorted({w for _, w in rule.MODELED_UI_WEEKS.values()}):
            scenario = Scenario(
                id=f"ui_{state}_{weeks}",
                state=state,
                filing_status=None,
                adults=[Person("adult1", 40, 30_000.0, {weeks: 10.0})],
                children=[Person("child1", 10, 0.0)],
            )
            facts = rule.facts_from_scenario(scenario_to_dict(scenario), p)
            if not facts.modeled_ui:
                scenarios.append(scenario)
    for scenario, value in zip(scenarios, simulate(scenarios)):
        assert value["total_unemployment_compensation"] == 0, scenario.id
    assert len(scenarios) > len(STATES)


# (e) ----------------------------------------------------------------------------

BOARD_SET = (
    ROOT
    / "paper/snapshot/20260501/runs/us_full_run_20260612_policyengine_4_16_1_populace"
)


def _study_sets() -> list[Path]:
    paths = [BOARD_SET]
    extra = os.environ.get("POLICYBENCH_FREE_MEAL_SETS", "")
    paths += [Path(p) for p in extra.split(os.pathsep) if p]
    return paths


def real_law_range(facts: rule.Facts, value: dict) -> tuple[float, float]:
    """The law's income for a household whose fields the field table classes:
    the engine's school-meal income plus the left-out amounts (each between
    zero and its stated amount), losses netted or not, and state supplementary
    payments, unbounded, where SSI is possible."""
    engine = value["school_meal_countable_income"]
    low = engine + facts.left_out_low
    high = engine + facts.left_out_high - facts.counted_losses
    if facts.ssi_people:
        high = math.inf
    return low, high


@pytest.mark.parametrize("path", _study_sets(), ids=lambda p: p.name)
def test_outside_the_rule_the_words_and_the_engine_agree_for_study_households(path):
    dicts = rule.load_set(path)
    scenarios = [scenario_from_dict(d) for d in dicts]
    values = simulate(scenarios)
    p = parameters()
    ranges = [
        real_law_range(rule.facts_from_scenario(d, p), v) for d, v in zip(dicts, values)
    ]
    checked = check_households(dicts, values, ranges)
    summary = summarize(checked)
    report(f"set-{path.name}", summary)
    assert len(checked) == 2 * len(dicts)
    # A differential sample: the batches give the reference path's answers.
    for index in range(0, len(scenarios), 10):
        engine = engine_answers(values[index])
        for output in OUTPUTS:
            assert reference_value(scenarios[index], output) == engine[output], (
                scenarios[index].id,
                output,
            )


# (f) ----------------------------------------------------------------------------


@st.composite
def drawn_households(draw):
    state = draw(st.sampled_from(STATES))
    ages = tuple(draw(st.lists(st.integers(0, 18), min_size=1, max_size=3)))
    size = 1 + len(ages)
    if draw(st.booleans()):
        share = draw(st.sampled_from(SHARES))
    else:
        share = draw(st.integers(0, 350)) / 100
    total = share * guideline(2026, state, size)
    kind = draw(st.sampled_from(("employment_income", "rental_income", "child_support_received", "alimony_income")))
    part = draw(st.sampled_from((0.0, 0.25, 0.5)))
    inputs = {kind: round(total * part, 2)} if kind != "employment_income" and part else {}
    wages = round(total - sum(inputs.values()), 2)
    return Scenario(
        id=f"drawn_{state}_{share}",
        state=state,
        filing_status=None,
        adults=[Person("adult1", 40, wages, inputs)],
        children=[Person(f"child{i}", age, 0.0) for i, age in enumerate(ages, start=1)],
    )


@settings(
    max_examples=25,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(drawn_households())
def test_outside_the_rule_the_words_and_the_engine_agree_for_drawn_households(scenario):
    value = simulate([scenario])[0]
    for output in OUTPUTS:
        assert reference_value(scenario, output) == engine_answers(value)[output]
    income = law_income(scenario, value)
    check_households([scenario_to_dict(scenario)], [value], [(income, income)])


# (g) ----------------------------------------------------------------------------


def test_at_each_limit_exactly_the_engine_is_inclusive():
    """A parent and a child aged 10 with wages at 130%, 185% and the state's
    free limit of the 2026 guideline exactly, in each state with no July 2026
    program and none the engine leaves out, and with SNAP not taken up, so no
    categorical route decides the answer: the engine gives the words'
    July-to-December answer (the 2026 guideline the engine uses all year).
    The engine compares a float32 ratio with float32 limits
    (school_meal_tier.py); the words compare the stated amount with the limit
    in dollars."""
    omitted = set().union(*(set(v) for v in LAW_ENGINE_OMITS.values()))
    scenarios = []
    for state in STATES:
        if state in JULY_STATES | omitted:
            continue
        g = guideline(2026, state, 2)
        for share in sorted({FEDERAL_FREE, FEDERAL_REDUCED, law_limit(state, False)} - {0.0}):
            wages = round(share * g, 2)
            # The setup is the case it claims: the wages sit at the limit.
            assert wages <= share * g and share * g - wages < 0.005, (state, share)
            scenarios.append(
                Scenario(
                    id=f"limit_{state}_{share:.2f}",
                    state=state,
                    filing_status=None,
                    adults=[Person("adult1", 40, wages)],
                    children=[Person("child1", 10, 0.0)],
                    spm_unit_inputs={"takes_up_snap_if_eligible": False},
                )
            )
    checked = 0
    for scenario, value in zip(scenarios, simulate(scenarios)):
        assert value["snap"] == 0, scenario.id
        if value["tanf"] > 0:
            continue
        income = law_income(scenario, value)
        case = Case(scenario.state, 2, False, True, False, income, income)
        engine = engine_answers(value)
        for output in OUTPUTS:
            assert by_the_words(output, case, ("july_to_december",)) == {engine[output]}, (
                scenario.id,
                output,
                engine[output],
            )
        checked += 1
    report("limits", {"households": len(scenarios), "checked": checked})
    assert checked >= 40, (checked, len(scenarios))
