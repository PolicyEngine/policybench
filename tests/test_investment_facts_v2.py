"""Invented households with investments, businesses and rents."""

import re
from collections import Counter

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench import household_facts_v2 as record
from policybench import investment_facts_v2 as topic
from policybench.engine_situation_v2 import situation
from policybench.household_facts_v2 import Fact, Household
from policybench.investment_facts_v2 import (
    BDC,
    COMPANY,
    EARNINGS,
    FEDERAL,
    INTEREST,
    OTHER,
    PARTNER,
    PROPERTY,
    SHAREHOLDER,
    TRUST,
    WAGES,
    WORKS,
    sentences,
)

NAMES = {"a": "Ada", "b": "Ben", "c": "Cal"}
SERVICE = "sstb_self_employment_activity"
AMOUNTS = [spec.name for spec in topic.FACTS if spec.kind == "money"]
# The engine takes amounts by category but has no occupation or source text.
WORDS = {
    "self_employment_activity": "a baker",
    "sstb_self_employment_activity": "a lawyer",
    "partnership_activity": "construction",
    "miscellaneous_income_source": "a prize in a cooking contest",
}


def row(**changes):
    return {**dict.fromkeys(AMOUNTS, 0), WORKS: False, **changes}


def home(*rows, state="FL", married=False):
    people = tuple(NAMES)[: len(rows)]
    facts = {
        ("person", (person,), key): Fact(value, "assumed")
        for person, values in zip(people, rows, strict=True)
        for key, value in values.items()
    }
    couples = (("a", "b"),) if married else ()
    return Household("example", state, 2026, people, facts, married_to=couples)


def check(h):
    return record.check(h, (topic,))


def inputs(h):
    assert not check(h)
    return record.engine_inputs(h, (topic,))


def test_saver():
    h = home(row(taxable_interest_income=1500, us_govt_interest_person=500))
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Ada received $1,500 in interest apart from state and local bonds.",
        "Of that interest, $500 came from United States Treasury notes.",
    ]


def test_businesses():
    h = home(
        row(sstb_self_employment_income=3000, sstb_self_employment_activity="a lawyer"),
        row(partnership_income=450, partnership_activity="printing"),
        married=True,
    )
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Ada made $3,000 working independently as a lawyer.",
        "Ben made $450 from a partnership in printing.",
    ]
    values = inputs(h)
    assert values["person", ("a",), "is_self_employed"] is True
    assert values["person", ("b",), "is_self_employed"] is False
    assert values["person", ("b",), "passive_partnership_s_corp_income"] == 450


def test_sentences_that_close_a_gap():
    def settled(**changes):
        h = home(row(**changes))
        return " ".join(r.sentence for r in topic.ALWAYS if r.about(h))

    assert "paid or withheld state or city" not in settled(rental_income=9)
    assert "paid or withheld state or city" in settled(
        partnership_income=9, partnership_activity="printing"
    )
    sold = settled(long_term_capital_gains=9)
    assert "bought through a broker" in sold and "trade on a stock exchange" in sold
    assert "borrowed money to invest" in settled(qualified_dividend_income=9)
    assert "tax to another country" in settled(qualified_dividend_income=9)
    assert "bonus depreciation" in settled(rental_income=9)
    assert not settled()


def test_prize():
    prize = "a prize in a cooking contest"
    h = home(row(miscellaneous_income=20, miscellaneous_income_source=prize))
    assert not check(h)
    line = f"Ada received $20 from {prize}, which had nothing to do with work."
    assert sentences(h, NAMES) == [line]


@pytest.mark.parametrize("key", [spec.name for spec in topic.FACTS])
def test_one_change(key):
    base = {**dict.fromkeys(AMOUNTS, 10), **WORDS, OTHER: 30, PARTNER: 20, WORKS: True}
    base.update({WAGES: 0, PROPERTY: 0, INTEREST: 20})
    if key in (WAGES, PROPERTY):  # Those of one business only.
        base = row(partnership_income=20, partnership_activity="construction")
    if key == WORKS:
        base[EARNINGS] = 0
    change = {
        WORKS: False,
        "self_employment_activity": "a tailor",
        "sstb_self_employment_activity": "a musician",
        "partnership_activity": "printing",
        "miscellaneous_income_source": "an award for a short story",
    }
    first = home(row(**base))
    base[key] = change[key] if key in change else base[key] + 1
    second = home(row(**base))
    assert sentences(first, NAMES) != sentences(second, NAMES)
    assert (inputs(first) == inputs(second)) == (key in WORDS)


@given(
    st.fixed_dictionaries(
        {
            key: st.integers(-100000 if key in topic.SIGNED else 0, 100000)
            for key in AMOUNTS
        }
    )
)
def test_amounts(amounts):
    h = home(row(**amounts, **WORDS))
    printed = re.findall(r"\$[\d,]+", " ".join(sentences(h, NAMES)))
    assert Counter(printed) == Counter(f"${abs(n):,}" for n in amounts.values() if n)
    values = {key: value for (_, _, key), value in topic.engine_inputs(h).items()}
    # Ordinary dividends add the two classes, never the trust and company
    # portions again. Gross income adds the two businesses and the partnership.
    qualified = "qualified_dividend_income"
    assert values[qualified] + values[OTHER] == amounts[qualified] + amounts[OTHER]
    assert (
        values["self_employment_income_before_lsr"]
        + values["sstb_self_employment_income_before_lsr"]
        + values[PARTNER]
        == amounts["self_employment_income"]
        + amounts["sstb_self_employment_income"]
        + amounts[PARTNER]
    )
    for key, amount in amounts.items():
        assert values[topic.BEFORE.get(key, key)] == amount
    passive = amounts[PARTNER] + amounts[COMPANY]
    assert values["passive_partnership_s_corp_income"] == passive


@pytest.mark.parametrize("spec", topic.REQUIRED, ids=lambda spec: spec.name)
def test_missing(spec):
    person = row()
    del person[spec.name]
    assert check(home(person)) == [f"a is missing {spec.name}."]


@pytest.mark.parametrize(
    "key,changes",
    [
        (FEDERAL, {INTEREST: 1, FEDERAL: 2}),
        (TRUST, {OTHER: 3, TRUST: 2, BDC: 2}),
        (BDC, {OTHER: 1, BDC: 2}),
        (
            EARNINGS,
            {PARTNER: 2, EARNINGS: 3, WORKS: True, "partnership_activity": "printing"},
        ),
        (EARNINGS, {PARTNER: 2, EARNINGS: 1, "partnership_activity": "printing"}),
        (WORKS, {WORKS: True}),
        (SHAREHOLDER, {SHAREHOLDER: -1}),
        *((k, {k: 1}) for k in (WAGES, PROPERTY)),
        ("rental_income", {"rental_income": -1}),
        *((k, {k: -1, "partnership_activity": "printing"}) for k in (PARTNER, COMPANY)),
        *(
            (kind, {income: 1, kind: word})
            for income, kind, word in (
                ("self_employment_income", "self_employment_activity", "a lawyer"),
                ("self_employment_income", "self_employment_activity", "a farmer"),
                (topic.SERVICE, "sstb_self_employment_activity", "a baker"),
                (topic.MISC, "miscellaneous_income_source", "an estate"),
            )
        ),
        *(
            (
                k,
                {
                    k: 1,
                    "self_employment_income": 50,
                    "self_employment_activity": "a baker",
                },
            )
            for k in (WAGES, PROPERTY)
        ),
        *((k, {k: v}) for k, v in WORDS.items()),
        *((k, {source: 1}) for k, sources in topic.TEXT.items() for source in sources),
    ],
)
def test_problem(key, changes):
    errors = check(home(row(**changes)))
    assert len(errors) == 1 and errors[0].startswith(("a ", "person ('a',) "))
    assert key in errors[0]


@pytest.mark.parametrize("key", [WAGES, PROPERTY])
@pytest.mark.parametrize("other", ["self_employment_income", COMPANY, "rental_income"])
def test_two_businesses_and_one_amount(key, other):
    words = {"partnership_activity": "printing"}
    if other == "self_employment_income":
        words["self_employment_activity"] = "a carpenter"
    person = row(**words, **{PARTNER: 10000, other: 400000})
    assert not check(home(person))
    errors = check(home(person | {key: 160000}))
    assert errors == [f"a has {key} for more than one business."]


def test_the_word_decides_what_the_work_is():
    kinds = [set(topic.KINDS[key]) for key in ("self_employment_activity", SERVICE)]
    assert not kinds[0] & kinds[1]


def test_shareholder():
    person = row(s_corp_shareholder_medicare_wages=500)
    assert inputs(home(person))["person", ("a",), "is_self_employed"] is True
    errors = topic.problems(home({**person, "employment_income": 400}))
    assert errors == [f"a has {SHAREHOLDER} above employment_income."]


def test_input_types():
    from policyengine_us.system import system

    for (entity, _, key), value in inputs(home(row(), row(), married=True)).items():
        variable = system.variables[key]
        assert variable.entity.key == entity
        assert type(value) is variable.value_type


def simulation(h, wages=0):
    from policyengine_us import Simulation
    from policyengine_us.system import system

    values = inputs(h)
    for person in h.people:
        values["person", (person,), "age"] = 42
    values["person", ("a",), "employment_income"] = wages
    return Simulation(situation=situation(h, values, system.variables))


BAKER = row(self_employment_income=20000, self_employment_activity="a baker")


@pytest.mark.parametrize(
    "person,tax",
    [
        (BAKER, 2825.9100),  # 20,000 x 0.9235 x 0.153
        (row(rental_income=20000), 0.0000),
    ],
)
def test_self_employment(person, tax):
    sim = simulation(home(person))
    actual = sim.calculate("self_employment_tax", 2026)[0]
    assert actual == pytest.approx(tax, abs=0.001)


def test_dividends():
    person = row(
        qualified_dividend_income=1000,
        non_qualified_dividend_income=400,
        qualified_reit_and_ptp_income=100,
    )
    sim = simulation(home(person))
    assert sim.calculate("irs_gross_income", 2026)[0] == 1400.0000


def test_partnership():
    person = row(
        partnership_income=30000,
        partnership_activity="printing",
        works_in_the_business=True,
        partnership_self_employment_net_earnings=10000,
    )
    sim = simulation(home(person))
    assert sim.calculate("irs_gross_income", 2026)[0] == 30000.0000
    # Only 10,000 x 0.9235 x 0.153.
    tax = sim.calculate("self_employment_tax", 2026)[0]
    assert tax == pytest.approx(1412.9550, abs=0.001)


def test_rent():
    person = row(rental_income=50000)
    sim = simulation(home(person, row(), married=True), wages=300000)
    tax = sim.calculate("net_investment_income_tax", 2026)[0]
    assert tax == 1900.0000  # 50,000 x 0.038


@pytest.mark.parametrize(
    "state,monthly",
    [
        ("FL", 1666.6667),  # 20,000 / 12
        ("CA", 1000.0000),  # less 40%, with or without costs
        ("GA", 1666.6667),  # 40% off only with a cost
    ],
)
def test_snap(state, monthly):
    sim = simulation(home(BAKER, state=state))
    counted = sim.calculate("snap_earned_income", "2026-01")[0]
    assert counted == pytest.approx(monthly, abs=0.001)
