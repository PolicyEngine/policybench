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
        for _, inputs in topic.ALWAYS:
            supplied.update(name for _, name in inputs)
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


def test_florida():
    assert findings(couple_on_medicare()) == {
        ("homeowners_insurance", "spm_unit_0", 1200): ("snap",),
        ("homeowners_insurance", "spm_unit_0", 30000): ("snap",),
    }


def test_texas():
    tax = ("federal_income_tax",)
    both = ("federal_income_tax", "premium_tax_credit")
    plan = "self_employed_health_insurance_plan_business"
    access = "self_employed_health_insurance_employer_plan_eligible"
    assert findings(carpenter()) == {
        ("business_is_qualified", "a", False): tax,
        ("self_employment_income_would_be_qualified", "a", False): tax,
        ("is_medicaid_1115_mec_adult", "a", True): (
            "premium_tax_credit",
            "maya_medicaid",
        ),
        (access, "a", True): both,
        (plan, "a", "SCHEDULE_F"): both,
        (plan, "a", "PARTNERSHIP"): both,
        (plan, "a", "S_CORPORATION"): both,
    }
