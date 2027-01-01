"""What each answer of the next US question counts, and where the engine has it."""

from dataclasses import dataclass
from typing import Literal

import numpy as np

from .fact_spec_v2 import person_facts


@dataclass(frozen=True)
class Answer:
    """The value is the sum of `variables`, and for a yes or no whether it is above
    zero. `people` is empty for an answer about the home. The question isn't asked in
    the states of `not_in`."""

    name: str
    words: str
    variables: tuple[str, ...]
    kind: Literal["money", "bool"] = "money"
    people: Literal["", "everybody", "under 6", "youth and mothers", "WIC"] = ""
    not_in: tuple[str, ...] = ()


# What some states pay back and the engine doesn't have, or that hangs on a fact that
# the question doesn't give.
LEFT_OUT = {
    "AL": "the credit for private school under the CHOOSE Act",
    "CT": "the rebate for older or disabled renters",
    "GA": "the refund in 2026 of income tax for 2024",
    "IA": "the rent reimbursement for older or disabled renters",
    "KS": "the homestead and property tax relief refunds",
    # Its amount goes by the stars of the child care center.
    "LA": "the school readiness credit",
    "MD": (
        "the property tax credits for homeowners and renters with low incomes and the "
        "credit for student loan debt"
    ),
    "ME": "the one-time affordability payment and the credit for student loan payments",
    # It goes by the home's taxable value and by a veteran's rating.
    "MI": (
        "the special way to work out the homestead credit for veterans and blind people"
    ),
    # It compares with the tax due in 2027, which the question doesn't give, and the
    # engine has no formula for it.
    "MN": "the special refund for a large rise in property tax",
    "MT": "the refund for homeowners who missed the homestead tax rate",
    # The question doesn't give the college's share of a bill.
    "NE": "the credit for community college property tax",
    "NH": "the relief from property tax for homeowners with low incomes",
    "NJ": "ANCHOR, Stay NJ and the Senior Freeze",
    # A fuel bill in dollars doesn't give the gallons and the share of biodiesel.
    "NY": (
        "the STAR credit, the energy rebate check and the credit for clean heating fuel"
    ),
    "OK": "the Parental Choice credit for private school",
    "PA": "the supplement to the property tax rebate",
    "SD": "the refund of sales tax and property tax for older or disabled people",
    "TN": (
        "the property tax relief for older or disabled homeowners, for veterans and "
        "for the widows and widowers of veterans"
    ),
    "WA": "the grant for property tax to widows and widowers of veterans",
    "WV": (
        "the credits for property tax on vehicles and for the property tax of disabled "
        "veterans"
    ),
    # The second is in the law, W.S. 39-11-109(c), and we found no money for it.
    "WY": "the property tax refund and the refund for older or disabled people",
}
# Whom a question about a person is asked about. The others can't get the benefit in any
# home, or depend on a state's school law (Head Start from age six).
ASKED = {
    "everybody": lambda row: True,
    "under 6": lambda row: row["age"] < 6,
    # Seven states' CHIP takes in mothers for a year after a birth.
    "youth and mothers": lambda row: (
        row["age"] < 20 or (row["is_female"] and row["age"] <= 55)
    ),
    "WIC": lambda row: row["age"] < 6 or (row["is_female"] and 12 <= row["age"] <= 55),
}


ANSWERS = (
    Answer(
        "federal_income_tax",
        "Federal income tax after nonrefundable credits and before refundable credits. "
        "Include the alternative minimum tax and the net investment income tax. Leave "
        "out self-employment tax and Additional Medicare Tax.",
        ("income_tax_before_refundable_credits",),
    ),
    Answer(
        "federal_refundable_credits",
        "Refundable credits against federal income tax. Leave out the premium tax "
        "credit, which has a line of its own.",
        ("income_tax_refundable_credits",),
    ),
    Answer(
        "payroll_tax",
        "What is taken out of wages for Social Security, for Medicare and for state "
        "programs such as disability insurance or paid leave, and all Additional "
        "Medicare Tax. Leave out what employers pay and self-employment tax.",
        ("spm_unit_payroll_tax",),
    ),
    Answer(
        "self_employment_tax",
        "Self-employment tax. Leave out Additional Medicare Tax.",
        ("self_employment_tax",),
    ),
    Answer(
        "state_income_tax",
        "State income tax after nonrefundable credits and before refundable credits. "
        "Include surtaxes, minimum taxes, state taxes on capital gains and any other "
        "tax due with the return. Leave out local taxes, payroll taxes, tax on "
        "purchases, penalties and what people owe for having no health insurance.",
        ("state_income_tax_before_refundable_credits",),
    ),
    Answer(
        "state_refundable_credits",
        "Refundable state tax credits. Include what the state pays back on a separate "
        "form for property tax, rent, sales tax or heating, or to people with low "
        "earnings. Leave out three things: relief that is meant to come off a property "
        "tax bill, even if the home got it as a refund because the bill was already "
        "paid; refunds after a disaster; and any credit, rebate or other payment of a "
        "county or city other than Washington, DC, even if the state pays it out.",
        ("state_refundable_credits", "state_property_tax_refunds"),
    ),
    Answer(
        "local_income_tax",
        "Income and wage taxes of the county, city and any other local district where "
        "the home is, before any refundable local credit.",
        ("local_income_tax_before_refundable_credits",),
        # The engine lacks local taxes on wages, profits or interest here, or a home's
        # district can't be told from its place.
        not_in=("AL", "CO", "IA", "KS", "KY", "MI", "OH", "OR", "PA", "WV"),
    ),
    Answer("snap", "Food benefits from SNAP.", ("snap",)),
    Answer(
        "ssi",
        "Federal Supplemental Security Income of everybody together. Leave out what "
        "the state adds.",
        ("ssi",),
    ),
    Answer(
        "tanf",
        "Cash from the state's program under Temporary Assistance for Needy Families, "
        "whatever its name. Leave out food benefits.",
        ("tanf",),
    ),
    Answer(
        "premium_tax_credit",
        "The federal premium tax credit if everybody who qualifies for it had the "
        "benchmark silver plan of the health insurance Marketplace all year, in place "
        # The form tests the limit of 400 percent with the exact income first.
        "of any plan that they bought. For the share of income that people pay, drop "
        "the decimals of income as a percentage of the poverty line, as Form 8962 "
        "does.",
        ("assigned_aca_ptc",),
    ),
    Answer(
        "free_school_meals",
        "Does a child in the home get school breakfast or lunch for free?",
        ("free_school_meals",),
        "bool",
    ),
    Answer(
        "reduced_price_school_meals",
        "Does a child in the home get school breakfast or lunch at a reduced price "
        "above zero?",
        ("reduced_price_school_meals",),
        "bool",
    ),
    Answer(
        "wic",
        "Is {name} eligible for WIC?",
        ("is_wic_eligible",),
        "bool",
        "WIC",
    ),
    Answer(
        "medicaid",
        "Is {name} eligible for Medicaid? Help that only pays Medicare's costs doesn't "
        "count.",
        ("is_medicaid_eligible",),
        "bool",
        "everybody",
    ),
    Answer(
        "chip",
        "Is {name} eligible for the Children's Health Insurance Program? Coverage for "
        "which the family pays the full price doesn't count.",
        ("is_chip_eligible",),
        "bool",
        "youth and mothers",
    ),
    Answer(
        "medicare",
        "Is {name} eligible for Medicare?",
        ("is_medicare_eligible",),
        "bool",
        "everybody",
    ),
    Answer(
        "head_start",
        "Is {name} eligible for Head Start's preschool program?",
        ("is_head_start_eligible",),
        "bool",
        "under 6",
    ),
    Answer(
        "early_head_start",
        "Is {name} eligible for Early Head Start?",
        ("is_early_head_start_eligible",),
        "bool",
        "under 6",
    ),
)


def asked(h, names) -> dict[str, tuple[Answer, str, str]]:
    """The keys to fill in, in order, with the answer, the person and the words."""
    found = {}
    for answer in ANSWERS:
        if h.state in answer.not_in:
            continue
        if not answer.people:
            words = answer.words
            if answer.name == "state_refundable_credits" and h.state in LEFT_OUT:
                words += f" Leave out {LEFT_OUT[h.state]}."
            found[answer.name] = answer, "", words
            continue
        for person, row in person_facts(h).items():
            if not ASKED[answer.people](row):
                continue
            key = f"{names[person].lower()}_{answer.name}"
            if key in found:
                raise ValueError(f"Two people have the name {names[person]}.")
            found[key] = answer, person, answer.words.format(name=names[person])
    return found


class Changes(ValueError):
    """An answer for the year rests on a yes or no that is another in December."""


class KnownFault(ValueError):
    """The year's answers depend on a known fault in the engine."""


class Projected(ValueError):
    """An answer rests on an amount of 2026 that is only projected."""


def values(h, names, simulation, kind=None) -> dict[str, float]:
    """Read one simulation, optionally restricted to one kind of answer."""
    variables = simulation.tax_benefit_system.variables

    def value(answer, person):
        total = 0.0
        for name in answer.variables:
            month = variables[name].definition_period == "month"
            last = month and answer.kind == "bool"
            found = simulation.calculate(name, f"{h.year}-12" if last else h.year)
            found = np.asarray(found, dtype=float)
            total += found[h.people.index(person)] if person else found.sum()
        return float(total > 0) if answer.kind == "bool" else float(total)

    return {
        key: value(a, person)
        for key, (a, person, _) in asked(h, names).items()
        if kind is None or a.kind == kind
    }


def eligibility(h, names, data, *, steps=0) -> dict[str, float]:
    """Read just the yes or no answers from the December system."""
    from policyengine_us import Simulation

    from .engine_situation_v2 import december_data, december_system

    system = december_system(steps=steps)
    december = Simulation(situation=december_data(data), tax_benefit_system=system)
    return values(h, names, december, "bool")


# How far an amount may turn out from the last published one, in steps of the engine's
# projection. Amounts can also fall: New Jersey's for utilities did in October 2026,
# by 1.2 steps. A jump goes beyond any range: Wisconsin's rose from $553 to $930 that
# year. So whoever finds an amount puts it on the list.
STEPS = (-2, 3)


def projected(h, names, data, january, found) -> dict[str, tuple[float, float]]:
    """The answers that move with amounts of 2026 that nobody has published, each with
    the key's value and another one.

    An answer can rest on a sum that is rounded, so the engine's own projection isn't
    enough: the two sums can round to one number and the published one to another.
    """
    from policyengine_us import Simulation

    from .engine_situation_v2 import published_system

    moves = {}
    for steps in STEPS:
        system = published_system(steps=steps)
        simulation = Simulation(situation=data, tax_benefit_system=system)
        for base, other in (
            (january, values(h, names, simulation)),
            (found, eligibility(h, names, data, steps=steps)),
        ):
            for name, value in other.items():
                if abs(base[name] - value) > 0.5:
                    moves.setdefault(name, (base[name], value))
    return moves


def key(h, names, *, strict=True) -> dict[str, float]:
    """Annual amounts under published rules and eligibility under December rules.

    The engine has one Medicaid and one CHIP answer for the year, by January's rules,
    and the premium tax credit follows it. A home with another one in December is
    refused, and with `strict` also a home whose answers rest on a known fault or on
    an amount that is only projected.
    """
    from policyengine_us import Simulation

    from .engine_situation_v2 import published_system, situation
    from .household_facts_v2 import engine_inputs
    from .known_faults_v2 import found as faults

    system = published_system()
    data = situation(h, engine_inputs(h), system.variables)
    simulation = Simulation(situation=data, tax_benefit_system=system)
    if strict and (problems := faults(h, simulation)):
        raise KnownFault(", ".join(problems))
    january = values(h, names, simulation)
    found = january | eligibility(h, names, data)
    for name, (answer, _, _) in asked(h, names).items():
        if answer.name in ("medicaid", "chip") and found[name] != january[name]:
            raise Changes(name)
    if strict and (moved := projected(h, names, data, january, found)):
        raise Projected(
            ", ".join(f"{name} {a:.2f} or {b:.2f}" for name, (a, b) in moved.items())
        )
    return found
