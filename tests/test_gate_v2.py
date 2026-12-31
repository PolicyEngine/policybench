"""Only invented homes from the v2 question examples."""

import subprocess
import sys

import pytest

from policybench import answers_v2, gate_v2, household_facts_v2
from policybench.family_facts_v2 import CARE
from policybench.household_facts_v2 import Fact
from policybench.work_facts_v2 import TOOLS
from tests.test_question_v2 import (
    JOB,
    NAMES_OF_TWO,
    PARENT,
    PLACES,
    POWER,
    RENT,
    SCHOOL,
    carpenter,
    couple_on_medicare,
    parent_and_child,
    whole,
)


def worker():
    return whole(
        "TX",
        RENT | POWER,
        dict(
            age=32,
            pre_subsidy_rent=12000,
            employment_income=16000,
            weekly_hours_worked=32,
            weeks_worked=52,
        ),
    )


def test_light_import():
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, policybench.gate_v2\n"
            "assert not {'policyengine_us', 'litellm'} & sys.modules.keys()",
        ],
        check=True,
    )


def test_one_month_in_a_branch(monkeypatch):
    def answers(h, names, sim):
        branch = sim.get_branch("one_month")
        branch.calculate("ssi_resource_deeming_waiver", "2026-03")
        branch.calculate("employment_income_before_lsr", h.year)
        return {}

    monkeypatch.setattr(answers_v2, "values", answers)
    found = gate_v2.reads(parent_and_child(), NAMES_OF_TWO)
    assert set(found) == {"ssi_resource_deeming_waiver"}


def test_registers():
    from policyengine_us.system import system

    home = gate_v2._home(parent_and_child())
    supplied = {k for group in home.values() for row in group.values() for k in row}
    for topic in household_facts_v2.TOPICS:
        supplied.update(name for _, name in topic.INPUTS)
        for rule in topic.ALWAYS:
            supplied.update(name for _, name in rule.inputs)
    registered = gate_v2.COVERED.keys() | gate_v2.ESTIMATES.keys()
    assert registered <= system.variables.keys()
    assert not registered & supplied


def test_identifiers(monkeypatch):
    axes = gate_v2._axes

    def identical(people, count):
        return [axis | {"max": axis["min"]} for axis in axes(people, count)]

    monkeypatch.setattr(gate_v2, "_axes", identical)
    with pytest.raises(ValueError, match="Repeated person identifiers"):
        gate_v2.moves(parent_and_child(), NAMES_OF_TWO)


@pytest.mark.parametrize(
    "missing, value, answer",
    [
        ("pre_subsidy_rent", 30000, "snap"),
        ("takes_up_snap_if_eligible", False, "snap"),
        ("immigration_status", "UNDOCUMENTED", "snap"),
    ],
)
def test_missing_input(monkeypatch, missing, value, answer):
    inputs = household_facts_v2.engine_inputs

    def incomplete(h):
        return {k: v for k, v in inputs(h).items() if k[2] != missing}

    monkeypatch.setattr(household_facts_v2, "engine_inputs", incomplete)
    found = gate_v2.unsaid(worker(), {"a": "Maya"})
    assert any(
        m.trial.name == missing and m.trial.value == value and answer in m.changes
        for m in found
    )


def findings(h):
    names = {p: NAMES_OF_TWO[p] for p in h.people}
    return {
        (m.trial.name, m.trial.member, m.trial.value): tuple(m.changes)
        for m in gate_v2.unsaid(h, names)
    }


def test_settled_inputs_are_not_tried(monkeypatch):
    monkeypatch.setitem(PLACES, "IN", ("18097", "36003", "46204"))
    facts = dict(age=32, pre_subsidy_rent=12000, employment_income=16000) | JOB
    h = whole("IN", RENT | POWER, facts)
    assert "county" in gate_v2.reads(h, {"a": "Maya"})
    found, _ = gate_v2.moves(h, {"a": "Maya"})
    assert "county" not in {m.trial.name for m in found}


def test_nothing_unsaid():
    assert findings(couple_on_medicare()) == {}


@pytest.mark.parametrize(
    "state, place",
    [
        ("AK", ("02020", "03000", "99501")),
        ("AL", ("01073", "07000", "35203")),
        ("CT", ("09003", "37000", "06103")),
        ("GA", ("13117", "none", "30040")),
        ("OH", ("39049", "18000", "43215")),
        ("VA", ("51760", "67000", "23219")),
    ],
)
def test_nothing_unsaid_elsewhere(monkeypatch, state, place):
    monkeypatch.setitem(PLACES, state, place)
    wages = dict(employment_income=40000) | JOB
    h = whole(state, RENT | POWER, dict(age=32, pre_subsidy_rent=12000) | wages)
    assert findings(h) == {}


@pytest.mark.parametrize(
    "state, place",
    [
        ("IL", ("17031", "14000", "60601")),
        ("IN", ("18097", "36003", "46204")),
        ("TX", PLACES["TX"]),
    ],
)
def test_nothing_unsaid_about_a_family(monkeypatch, state, place):
    monkeypatch.setitem(PLACES, state, place)
    parent = dict(age=32, pre_subsidy_rent=12000, employment_income=16000) | JOB
    child = dict(age=8, relation="child", schooling=SCHOOL)
    h = whole(state, RENT | POWER, parent, child, **PARENT)
    assert findings(h) == {}


@pytest.mark.parametrize(
    "state, name, fact, value",
    [
        ("AL", "net_premium_tax_credit", "coverage", "marketplace"),
        ("NY", "nyc_unincorporated_business_credit", "partnership_income", 9),
        ("OH", "cost_of_attending_college", "schooling", "college full time"),
        ("OH", "oh_educator_expense_deduction_person", "educator_expense", 9),
        ("OH", "oh_educator_expense_deduction_person", TOOLS, 9),
        ("VA", "va_educator_expenses", TOOLS, 9),
        ("TX", "spm_unit_pre_subsidy_childcare_expenses", CARE, 9),
    ],
)
def test_settled_unless_a_fact_says_more(state, name, fact, value):
    def home(value):
        facts = {
            ("household", (), "county_fips"): Fact("36061", "assumed"),
            ("person", ("a",), fact): Fact(value, "assumed"),
        }
        return household_facts_v2.Household("x", state, 2026, ("a",), facts)

    none = "none" if isinstance(value, str) else 0
    assert gate_v2.covered(home(none), name)
    assert not gate_v2.covered(home(value), name)


def test_a_carpenter():
    """Whether his work counts as a trade in the sense of section 199A."""
    tax = ("federal_income_tax",)
    assert findings(carpenter()) == {
        ("business_is_qualified", "a", False): tax,
        ("self_employment_income_would_be_qualified", "a", False): tax,
    }


@pytest.mark.parametrize(
    "state,name,expected",
    [
        # Local sales taxes that the engine doesn't have, official ones, and none.
        ("TX", "combined_sales_tax_rate", False),
        ("WA", "combined_sales_tax_rate", False),
        ("MA", "combined_sales_tax_rate", True),
        ("CO", "ca_refundable_credits", True),
        ("CO", "co_other_additions", True),
        ("CO", "or_other_additions", True),
        ("CO", "gambling_winnings", False),
    ],
)
def test_covered(state, name, expected):
    h = household_facts_v2.Household("x", state, 2026, ("a",))
    assert gate_v2.covered(h, name) is expected


def test_a_child_with_another_relative():
    name = "in_out_of_home_care_facility"
    ages = {
        ("person", (p,), "age"): Fact(n, "assumed") for p, n in (("a", 62), ("b", 9))
    }

    def home(state, *pairs):
        people = ("a", "b")
        return household_facts_v2.Household("x", state, 2026, people, ages, pairs)

    assert not gate_v2.covered(home("CA"), name)
    assert gate_v2.covered(home("CA", ("a", "b")), name)
    assert gate_v2.covered(home("TX"), name)


def king_county(monkeypatch, place):
    from tests.test_question_v2 import JOB, PLACES

    zip_code = "98027" if place == "none" else "98101"
    monkeypatch.setitem(PLACES, "WA", ("53033", place, zip_code))
    return whole(
        "WA",
        POWER | dict(tenure="OWNED_OUTRIGHT", heating_type="ELECTRICITY"),
        dict(age=41, primary_residence_value=800000, real_estate_taxes=22000)
        | dict(employment_income=130000, **JOB),
    )


def test_king_county(monkeypatch):
    rate = "combined_sales_tax_rate"
    outside = king_county(monkeypatch, "none")
    seattle = king_county(monkeypatch, "63000")
    assert gate_v2.covered(seattle, rate)
    # The state's file for the county outside its cities. The county's mean is higher.
    assert gate_v2.outside_rate(outside) == (pytest.approx(0.103),)
    assert gate_v2.outside_rate(worker()) == (0.05, 0.10)
    assert any(name == rate for name, _, _ in findings(outside))
    assert all(name != rate for name, _, _ in findings(seattle))


def test_missing_adult_wages(monkeypatch):
    h = parent_and_child()
    home = gate_v2._home(h)
    del home["people"]["a"]["employment_income"]
    monkeypatch.setattr(gate_v2, "_home", lambda h: home)
    assert "employment_income" in gate_v2.reads(h, NAMES_OF_TWO)
    assert {p for name, p, _ in findings(h) if name == "employment_income"} == {"a"}


def test_holder_checks(monkeypatch):
    from policyengine_us.tools.general import has_input_for_period

    h = worker()
    home = gate_v2._home(h)
    del home["people"]["a"]["gambling_winnings"]
    monkeypatch.setattr(gate_v2, "_home", lambda h: home)

    def formula(h, names, sim):
        for branch, name in (
            (sim, "gambling_winnings"),
            (sim.get_branch("alternative"), "casualty_loss"),
        ):
            if has_input_for_period(branch, name, h.year):
                branch.calculate(name, h.year)
        sim.get_holder("income_tax")
        return {}

    monkeypatch.setattr(answers_v2, "values", formula)
    assert set(gate_v2.reads(h, {"a": "Maya"})) == {
        "gambling_winnings",
        "casualty_loss",
    }


HOURS = "medicaid_community_engagement_community_service_hours"


def test_monthly_hours():
    from policyengine_us.system import system

    choices = gate_v2.others(system.variables[HOURS])
    assert min(choices) < 80 < max(choices)


def test_untried_input(monkeypatch):
    monkeypatch.setattr(gate_v2, "moves", lambda h, names: ([], ["gambling_winnings"]))
    assert findings(worker()) == {("gambling_winnings", "", None): ()}


def nebraska(monkeypatch):
    from tests.test_question_v2 import PLACES

    monkeypatch.setitem(PLACES, "NE", ("31055", "37000", "68102"))
    return whole(
        "NE",
        RENT | POWER,
        dict(age=32, pre_subsidy_rent=12000, employment_income=15600)
        | dict(weekly_hours_worked=20, weeks_worked=52),
    )


def test_late_hours(monkeypatch):
    h = nebraska(monkeypatch)
    home = gate_v2._home(h)
    del home["people"]["a"][HOURS]
    monkeypatch.setattr(gate_v2, "_home", lambda h: home)
    assert HOURS not in gate_v2.reads(h, {"a": "Maya"})
    assert findings(h) == {(HOURS, "", None): ()}


def test_nebraska(monkeypatch):
    """The text rules out what could count in place of work for Medicaid."""
    assert not findings(nebraska(monkeypatch))


def test_missing_month(monkeypatch):
    name = "is_snap_work_registration_noncompliant"
    h = worker()
    home = gate_v2._home(h)
    home["people"]["a"][name] = {"2026-02": False}

    def answers(h, names, sim):
        sim.calculate(name, "2026-02")
        sim.get_branch("spring").calculate(name, "2026-03")
        return {}

    monkeypatch.setattr(answers_v2, "values", answers)
    monkeypatch.setattr(gate_v2, "_home", lambda h: home)
    assert name in gate_v2.reads(h, {"a": "Maya"})
