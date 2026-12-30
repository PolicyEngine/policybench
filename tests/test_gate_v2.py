"""Only invented homes from the v2 question examples."""

import subprocess
import sys

import pytest

from policybench import answers_v2, gate_v2, household_facts_v2
from tests.test_question_v2 import (
    NAMES_OF_TWO,
    POWER,
    RENT,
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
        branch.calculate("is_snap_work_registration_noncompliant", "2026-03")
        branch.calculate("employment_income_before_lsr", h.year)
        return {}

    monkeypatch.setattr(answers_v2, "values", answers)
    found = gate_v2.reads(parent_and_child(), NAMES_OF_TWO)
    assert set(found) == {"is_snap_work_registration_noncompliant"}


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


def test_nothing_unsaid():
    assert findings(couple_on_medicare()) == {}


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
        ("WA", "combined_sales_tax_rate", True),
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
