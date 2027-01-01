"""Only invented homes from the v2 question examples."""

import subprocess
import sys

import pytest

from policybench import answers_v2, gate_v2, household_facts_v2, question_v2
from policybench.family_facts_v2 import CARE, OHIO_CARE
from policybench.household_facts_v2 import Fact
from policybench.spending_facts_v2 import PROPERTY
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

LAND, RENTED = PROPERTY
FOSTER_CARE = "ms_charitable_contributions_to_qualifying_foster_care_organizations"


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
    def answers(h, names, sim, kind):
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
        ("MS", ("28049", "36000", "39201")),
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
        ("MO", ("29019", "15670", "65201")),
        ("TX", PLACES["TX"]),
    ],
)
def test_nothing_unsaid_about_a_family(monkeypatch, state, place):
    monkeypatch.setitem(PLACES, state, place)
    parent = dict(age=32, pre_subsidy_rent=12000, employment_income=16000) | JOB
    child = dict(age=8, relation="child", schooling=SCHOOL)
    h = whole(state, RENT | POWER, parent, child, **PARENT)
    assert findings(h) == {}


def test_the_age_at_which_school_is_required(monkeypatch):
    """Head Start takes children up to that age. No state's is below five, except in
    Iowa's state preschool."""
    from policyengine_us.system import system

    age = "head_start_compulsory_school_age"
    assert min(gate_v2.others(system.variables[age])) == 5
    monkeypatch.setitem(PLACES, "TN", ("47037", "52006", "37201"))
    parent = dict(age=32, pre_subsidy_rent=12000, employment_income=9000) | JOB
    child = dict(age=5, relation="child", schooling=SCHOOL)
    h = whole("TN", RENT | POWER, parent, child, **PARENT)
    assert age in gate_v2.reads(h, NAMES_OF_TWO)
    assert findings(h) == {}


@pytest.mark.parametrize(
    "state, name, fact, value",
    [
        ("AL", "net_premium_tax_credit", "coverage", "marketplace"),
        ("MO", "mo_tanf_parent_1_is_biological_or_adoptive", "relation", "stepchild"),
        ("MS", FOSTER_CARE, "charitable_cash_donations", 9),
        ("NY", "nyc_unincorporated_business_credit", "partnership_income", 9),
        ("OH", "cost_of_attending_college", "schooling", "college full time"),
        ("OH", "oh_educator_expense_deduction_person", "educator_expense", 9),
        ("OH", "oh_educator_expense_deduction_person", TOOLS, 9),
        ("VA", "va_educator_expenses", TOOLS, 9),
        ("OH", "spm_unit_pre_subsidy_childcare_expenses", CARE, 9),
        ("ND", "nd_tanf_work_child_care_expenses", CARE, 9),
        ("ND", "nd_tanf_reported_real_estate_equity", LAND, 9),
        ("NM", "nm_works_countable_non_liquid_resources", RENTED, 9),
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


def poor_family(monkeypatch, state, place, wages=0, care=0, **facts):
    monkeypatch.setitem(PLACES, state, place)
    parent = dict(age=30, pre_subsidy_rent=7200, bank_account_assets=500)
    pay = dict(employment_income=wages) | JOB if wages else {}
    child = dict(age=4, relation="child") | {CARE: care}
    return whole(state, RENT | POWER | facts, parent | pay, child, **PARENT)


def test_a_formula_that_gives_nothing():
    from policyengine_us.system import system

    blank = {k for k, v in system.variables.items() if gate_v2._blank(v, 2026)}
    assert blank >= {
        "ia_fip_available_real_estate_equity",
        "nd_tanf_work_child_care_expenses",
        "nm_works_countable_non_liquid_resources",
        "oh_owf_verified_private_child_care",
    }
    # Minus one stands for no entry, and the others are worked out.
    assert not blank & {
        "household_size",
        "income_tax",
        "is_tanf_enrolled",
        "ri_works_verified_dependent_care_expenses",
        "vt_renter_credit_months_rented",
    }


@pytest.mark.parametrize(
    "state, place, pay",
    [
        ("CO", ("08069", "27425", "80521"), 16000),
        # With less the family gets cash aid, and known_faults_v2 leaves it out.
        ("NY", ("36055", "63000", "14604"), 30000),
        ("TX", PLACES["TX"], 16000),
    ],
)
def test_nothing_unsaid_about_child_care(monkeypatch, state, place, pay):
    """Nobody helps to pay for it, and what a state would ask for doesn't matter."""
    h = poor_family(monkeypatch, state, place, pay, 3600)
    assert findings(h) == {}


def test_a_childs_ssi_beside_a_brother(monkeypatch):
    """If the brother gets SNAP, no part of his mother's pay is set aside for him (20
    CFR 416.1142(a)(8), 416.1163(b)). SSI is then lower and SNAP starts, so the home has
    two sets of answers that fit together."""
    monkeypatch.setitem(PLACES, "OH", ("39049", "18000", "43215"))
    mother = dict(age=36, pre_subsidy_rent=14100, employment_income=43500) | JOB
    conditions = "is_disabled", "meets_ssi_disability_criteria"
    conditions = *conditions, "is_permanently_and_totally_disabled"
    children = [dict(age=n, relation="child", schooling=SCHOOL) for n in (9, 7)]
    links = dict(
        parent_of=(("a", "b"), ("a", "c")), dependent_of=(("b", "a"), ("c", "a"))
    )
    children[0] |= dict.fromkeys(conditions, True)
    h = whole("OH", RENT | POWER, mother, *children, **links)
    names = dict(a="Ana", b="Ben", c="Carl")
    assert any(
        m.trial.name == "ssi_receives_public_income_maintenance"
        and {"ssi", "snap"} <= set(m.changes)
        for m in gate_v2.unsaid(h, names)
    )


def test_colorado_takes_nothing_off_a_high_bill(monkeypatch):
    """A provider in the state's program can't charge more than the county's rate. This
    family isn't in it, and SNAP takes off all that it pays."""
    from policyengine_us import Simulation

    pueblo = "08101", "62000", "81003"
    h = poor_family(monkeypatch, "CO", pueblo, 24000, 24000)

    def paid(home):
        sim = Simulation(situation=home, tax_benefit_system=gate_v2.published_system())
        return sim.calculate("childcare_expenses", 2026)[0]

    home = gate_v2._home(h)
    assert paid(home) == 24000
    for unit in home["spm_units"].values():
        del unit["regular_child_care_charges_providers_absorb"]
    assert paid(home) < 24000
    assert findings(h) == {}


def test_ohio_counts_what_care_costs(monkeypatch):
    from policyengine_us import Simulation

    h = poor_family(monkeypatch, "OH", ("39049", "18000", "43215"), 9600, 3600)
    system = gate_v2.published_system()

    def income(home):
        sim = Simulation(situation=home, tax_benefit_system=system)
        return sim.calculate("oh_owf_countable_income", "2026-06")[0]

    home = gate_v2._home(h)
    assert income(home) == 0
    for unit in home["spm_units"].values():
        del unit[OHIO_CARE]
    assert income(home) == (800 - 250) / 2
    monkeypatch.setattr(gate_v2, "_home", lambda h: home)
    assert any(name == OHIO_CARE for name, _, _ in findings(h))


@pytest.mark.parametrize(
    "state, place, name",
    [
        ("IA", ("19153", "21000", "50309"), "ia_fip_available_real_estate_equity"),
        ("MS", ("28049", "36000", "39201"), "ms_tanf_reported_real_estate_equity"),
    ],
)
def test_property_that_a_state_asks_for_by_another_name(
    monkeypatch, state, place, name
):
    def tried(**facts):
        h = poor_family(monkeypatch, state, place, **facts)
        return {found for found, _, _ in findings(h)}

    assert name in tried(**{LAND: 60000})
    assert name not in tried()


def test_money_by_the_published_rules_and_yes_or_no_by_december(monkeypatch):
    read = []

    def answers(h, names, sim, kind):
        # California raises its cash aid in October.
        aid = sim.tax_benefit_system.parameters.gov.states.ca.cdss.tanf.cash
        january = aid.monthly_payment("2026-01-01")
        read.append((kind, january.region1.non_exempt["2"]))
        return {}

    monkeypatch.setattr(answers_v2, "values", answers)
    gate_v2.reads(parent_and_child(), NAMES_OF_TWO)
    assert read == [("money", 930), ("bool", 947)]


def test_a_carpenter():
    """The text says what he does, and the law says that it counts as a trade (26
    U.S.C. 199A(d))."""
    assert findings(carpenter()) == {}


def test_what_makes_a_rental_a_business():
    """The gate takes that as settled only as long as the text says it (Rev. Proc.
    2019-38, section 3.03)."""
    shared = RENT | POWER | dict(household_rental_property_equity=90000)
    h = whole("TX", shared, dict(age=40, pre_subsidy_rent=7200, rental_income=9000))
    words = question_v2.text(h, {"a": "Ann"})
    for fact in (
        "to another family as its home",
        "pay the taxes, insurance and repairs",
        "more than 250 hours every year",
        "a log of each job with its date, its hours and who did it",
        "books of its own",
        "If the owners file a tax return, it includes the statement that the rental "
        "meets the IRS's safe harbor",
    ):
        assert fact in words
    assert findings(h) == {}


def test_what_counts_as_a_partners_property():
    """It counts for at least ten years after the purchase (26 U.S.C. 199A(b)(6))."""
    row = dict(partnership_income=275000, partnership_activity="printing")
    row |= dict(age=40, pre_subsidy_rent=18000)
    h = whole("TX", RENT | POWER, row | {"unadjusted_basis_qualified_property": 200000})
    words = question_v2.text(h, {"a": "Ann"})
    assert (
        "was $200,000. It bought all of them after 2017, still uses them and writes"
        in words
    )


def test_what_a_partner_got_for_work():
    """Pay for work isn't business income, and a share of the profit is."""
    row = dict(partnership_income=57000, partnership_activity="construction")
    row |= dict(partnership_self_employment_net_earnings=21000)
    row |= dict(age=40, pre_subsidy_rent=12000, works_in_the_business=True)
    h = whole("TX", RENT | POWER, JOB | row)
    name = "partnership_s_corp_income_would_be_qualified"
    assert {found for found, _, _ in findings(h)} == {name}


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
        ("TX", "spm_unit_pre_subsidy_childcare_expenses", True),
    ],
)
def test_covered(state, name, expected):
    h = household_facts_v2.Household("x", state, 2026, ("a",))
    assert gate_v2.covered(h, name) is expected


@pytest.mark.parametrize(
    "state, name",
    [
        ("CA", "in_out_of_home_care_facility"),
        ("MI", "mi_ssp_living_arrangement"),
        ("MO", "mo_tanf_is_non_parent_caretaker"),
    ],
)
def test_a_child_with_another_relative(state, name):
    ages = {
        ("person", (p,), "age"): Fact(n, "assumed") for p, n in (("a", 62), ("b", 9))
    }

    def home(state, *pairs, **relation):
        facts = ages | {
            ("person", (p,), "relation"): Fact(r, "assumed")
            for p, r in relation.items()
        }
        people = "a", "b", "c"
        return household_facts_v2.Household("x", state, 2026, people, facts, pairs)

    assert not gate_v2.covered(home(state), name)
    assert gate_v2.covered(home(state, ("a", "b")), name)
    # A stepfather isn't the child's parent, and a mother beside him is.
    assert not gate_v2.covered(home(state, ("a", "b"), b="stepchild"), name)
    assert gate_v2.covered(home(state, ("a", "b"), ("c", "b"), b="stepchild"), name)
    assert gate_v2.covered(home("TX"), name)


@pytest.mark.parametrize(
    "job, settled",
    [("waiter in a restaurant", True), ("hotel porter", True), ("bartender", False)],
)
def test_tips_and_the_business_of_the_employer(monkeypatch, job, settled):
    monkeypatch.setitem(PLACES, "FL", ("12073", "70600", "32301"))
    pay = dict(employment_income=30000, tip_income=9000, tipped_occupation=job) | JOB
    h = whole("FL", RENT | POWER, dict(age=33, pre_subsidy_rent=10200) | pay)
    assert f"as a {job}." in question_v2.text(h, {"a": "Maya"})
    found = {m.trial.name for m in gate_v2.unsaid(h, {"a": "Maya"})}
    assert found == (set() if settled else {"business_is_sstb"})
    assert gate_v2.covered(carpenter(), "business_is_sstb")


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
    assert gate_v2.outside_rate(worker()) == (0.05, 0.10, 0.15)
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

    def formula(h, names, sim, kind):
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

    def answers(h, names, sim, kind):
        sim.calculate(name, "2026-02")
        sim.get_branch("spring").calculate(name, "2026-03")
        return {}

    monkeypatch.setattr(answers_v2, "values", answers)
    monkeypatch.setattr(gate_v2, "_home", lambda h: home)
    assert name in gate_v2.reads(h, {"a": "Maya"})
