"""Which amount of 2026 the key uses where policyengine-us works one out."""

import csv
import re
from itertools import pairwise
from pathlib import Path

import pytest

from policybench import answers_v2, engine_situation_v2
from policybench.answers_v2 import STEPS, Projected, key
from policybench.engine_situation_v2 import (
    UNPROJECTED,
    december_system,
    in_files,
    looked_up,
    moved,
    published_system,
    situation,
)
from policybench.household_facts_v2 import engine_inputs
from tests.test_question_v2 import JOB, NAMES, PARENT, PLACES, POWER, RENT, whole


@pytest.fixture(autouse=True)
def places(monkeypatch):
    for state, place in {
        "AR": ("05119", "41000", "72201"),
        "CA": ("06037", "44000", "90012"),
        "CO": ("08031", "20000", "80202"),
        "DC": ("11001", "50000", "20001"),
        "ID": ("16001", "08830", "83702"),
        "IL": ("17031", "14000", "60601"),
        "UT": ("49035", "67000", "84101"),
    }.items():
        monkeypatch.setitem(PLACES, state, place)


def renter(state, wages, paid, **facts):
    return whole(
        state,
        RENT | POWER | dict(state_withheld_income_tax=paid),
        dict(age=35, pre_subsidy_rent=9600, employment_income=wages) | JOB | facts,
    )


def test_the_list():
    path = Path(answers_v2.__file__).with_name("amounts_2026_v2.csv")
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    names = [row["parameter"] for row in rows]
    assert names == sorted(set(names)) == sorted(looked_up())
    assert {row["start"] for row in rows} == {"2026-01-01", "2026-10-01"}
    assert all(row["address"].startswith("https://") for row in rows)


def amounts(engine, date):
    from policyengine_core.parameters import Parameter

    return {
        p.name: p(date)
        for p in engine.parameters.get_descendants()
        if isinstance(p, Parameter)
    }


def test_amounts_that_somebody_looked_up():
    """They hold in every system, from their first day and to the end of the year."""
    from policyengine_us.system import system

    systems = [published_system(), *(published_system(steps=n) for n in STEPS)]
    engine = {day: amounts(system, day) for day in ("2026-09-30", "2026-12-31")}
    for each in systems:
        found = {day: amounts(each, day) for day in engine}
        for name, (start, amount) in looked_up().items():
            assert found["2026-12-31"][name] == amount, name
            before = found["2026-09-30"][name]
            # Until October the allowances for utilities are those of last year.
            old = engine["2026-09-30"][name]
            assert before == (amount if start == "2026-01-01" else old), name
    december = amounts(december_system(), "2026-03-01")
    assert all(december[n] == amount for n, (_, amount) in looked_up().items())


@pytest.mark.parametrize(
    "file, engine, steps, expected",
    [
        (100, 104, 0, 100),
        (100, 104, 1, 104),
        (100, 104, 2, 108),
        (100, 104, -1, 96),
        (100, 250, -1, 0),
        (-100, -104, -1, -96),
        (0.5, float("inf"), 2, float("inf")),
        (0.5, float("inf"), -1, 0.5),
        (False, True, 2, True),
        (False, True, -1, False),
    ],
)
def test_steps(file, engine, steps, expected):
    assert moved(file, engine, steps) == expected


def test_the_other_amounts_move():
    from policyengine_us.system import system

    day = "2026-10-01"
    engine, file, low, high = (
        amounts(each, day)
        for each in (
            system,
            published_system(),
            *(published_system(steps=n) for n in STEPS),
        )
    )
    assert STEPS == (-2, 3)
    # Idaho's rate starts higher each year, and there is no table for 2026 yet.
    idaho = "gov.states.id.tax.income.main.single[1].threshold"
    assert file[idaho] == 4811 < engine[idaho]
    assert high[idaho] == pytest.approx(3 * engine[idaho] - 2 * 4811)
    assert low[idaho] == pytest.approx(3 * 4811 - 2 * engine[idaho])
    # Hawaii's allowances for each size of household move like those for one.
    utility = "gov.usda.snap.income.deductions.utility.single."
    size, one = (
        utility + n for n in ("by_household_size.electricity.HI.1", "phone.HI")
    )
    steps = [each[size] / file[size] - 1 for each in (low, high)]
    assert steps == pytest.approx([-2 * 0.0353, 3 * 0.0353])
    assert steps == pytest.approx(
        [e[one] / file[one] - 1 for e in (low, high)], abs=4e-4
    )
    cap = "gov.states.mi.tax.income.credits.homestead_property_tax.cap"
    assert engine[cap] == file[cap] == 1900
    assert (low[cap], high[cap]) == pytest.approx((1700, 2200))
    # What the engine doesn't project is the same everywhere.
    known = looked_up() | UNPROJECTED
    same = [n for n in engine if n not in known and engine[n] == file[n]]
    assert len(same) > len(engine) / 2
    assert all(low[n] == high[n] == file[n] for n in same)


def test_arkansas_brackets_are_the_published_ones():
    """https://www.dfa.arkansas.gov/wp-content/uploads/2026_TaxBrackets.pdf"""
    for system in (published_system(), december_system()):
        main = system.parameters("2026-01-01").gov.states.ar.tax.income.rates.main
        assert main.rate.thresholds[1:5] == [5800, 11500, 16500, 27200]
        assert main.high_income.threshold == 97500


def test_a_home_with_a_projected_amount_is_refused():
    # Idaho takes 5.3% of what is above $4,811 in 2025 and above more in 2026.
    with pytest.raises(Projected, match="^state_income_tax [0-9.]+ or [0-9.]+$"):
        key(renter("ID", 40000, 1100), NAMES)


def test_a_sum_that_is_rounded(monkeypatch):
    """Two amounts can round to one answer and the published one to another."""
    base = {"snap": 1104.0, "maya_medicaid": 1.0}
    seen = []

    def answers(h, names, simulation, kind=None):
        steps = simulation["tax_benefit_system"]
        seen.append((steps, kind))
        return {"snap": {-2: 1104.0, 3: 1107.0}[steps]} if kind is None else {}

    monkeypatch.setattr(answers_v2, "values", answers)
    monkeypatch.setattr(engine_situation_v2, "published_system", lambda steps=0: steps)
    monkeypatch.setattr(engine_situation_v2, "december_system", lambda steps=0: steps)
    monkeypatch.setattr("policyengine_us.Simulation", lambda **given: given)
    found = answers_v2.projected(None, None, {"spm_units": {}}, base, base)
    assert found == {"snap": (1104, 1107)}
    assert seen == [(-2, None), (-2, "bool"), (3, None), (3, "bool")]


def test_january_and_december_are_both_compared(monkeypatch):
    """The premium tax credit follows January's Medicaid."""
    january = {"maya_medicaid": 1.0, "snap": 0.0}

    def answers(h, names, simulation, kind=None):
        steps = simulation["tax_benefit_system"]
        gone = steps == 3 and kind is None
        return {"maya_medicaid": 0.0 if gone else 1.0}

    monkeypatch.setattr(answers_v2, "values", answers)
    monkeypatch.setattr(engine_situation_v2, "published_system", lambda steps=0: steps)
    monkeypatch.setattr(engine_situation_v2, "december_system", lambda steps=0: steps)
    monkeypatch.setattr("policyengine_us.Simulation", lambda **given: given)
    data = {"spm_units": {}}
    moving = answers_v2.projected(None, None, data, january, january)
    assert moving == {"maya_medicaid": (1, 0)}


def test_a_home_with_published_amounts_stays():
    # Illinois: 4.95% of $30,000 less the exemption of $2,925.
    found = key(renter("IL", 30000, 1350), NAMES)
    assert found["state_income_tax"] == pytest.approx(0.0495 * 27075, abs=0.01)


def test_an_amount_that_stays():
    # The District's standard deduction stays at $15,000: 4% of $10,000 and 6% of
    # the next $20,000.
    found = key(renter("DC", 45000, 1600), NAMES)
    assert found["state_income_tax"] == pytest.approx(1600, abs=0.01)


def test_only_a_strict_key_refuses():
    h = renter("ID", 40000, 1100)
    found = key(h, NAMES, strict=False)
    data = situation(h, engine_inputs(h), published_system().variables)
    moving = answers_v2.projected(h, NAMES, data, found, found)
    assert list(moving) == ["state_income_tax"]


def test_arkansas_deduction():
    """The state's instructions have $2,540, and the engine projects $2,520."""
    # Both $47,500 and $47,550 are in one row of the tax table, but not $47,480.
    found = key(renter("AR", 50020, 1400), NAMES, strict=False)
    tax = 5700 * 0.02 + 5000 * 0.03 + 10700 * 0.034 + (47450 - 27200) * 0.037
    assert found["state_income_tax"] == round(tax) - 29


def test_arkansas_additional_credit():
    """$5 less than $60 above $27,300 of net income. It began to fall at $26,500."""
    found = key(renter("AR", 29890, 700), NAMES, strict=False)
    tax = 5700 * 0.02 + 5000 * 0.03 + 10700 * 0.034 + (27350 - 27200) * 0.037
    assert found["state_income_tax"] == round(tax) - 29 - 55


def published(h):
    from policyengine_us import Simulation

    system = published_system()
    data = situation(h, engine_inputs(h), system.variables)
    return Simulation(situation=data, tax_benefit_system=system)


def test_californias_credits_have_a_later_end():
    """At $33,000 the published amounts give $24.34 of earned income credit and no
    young child credit. With the 2025 limit of $32,901 neither credit was due."""
    mother = dict(age=35, pre_subsidy_rent=9600, employment_income=33000) | JOB
    child = dict(age=3, relation="child")
    h = whole("CA", RENT | POWER, mother, child, **PARENT)
    sim = published(h)
    # The last $505 phases out from 2 * 6998 - 505 / (0.34 * 0.85) to 34051.
    assert sim.calculate("ca_eitc", 2026)[0] == pytest.approx(24.3439, abs=0.001)
    assert sim.calculate("ca_yctc", 2026)[0] == 0.0000
    with pytest.raises(Projected, match="state_refundable_credits"):
        key(h, NAMES)


def test_illinois_cash_aid():
    """The $816.90 grant plus $2.90 for utilities, $57.25 for personal needs and
    $48.50 for shelter gives $925.55 each. Less $720.50, each gets $205.05 a month."""
    person = dict(age=70, marital_history="married", medicare_part_b_premium=0)
    couple = person | dict(pre_subsidy_rent=9000), person | dict(relation="spouse")
    h = whole("IL", RENT | POWER, *couple, married_to=(("a", "b"),))
    aid = published(h).calculate("il_aabd_person", "2026-01")
    assert aid == pytest.approx([205.0500, 205.0500], abs=0.001)
    assert key(h, NAMES, strict=False)["snap"] == pytest.approx(2151, abs=1)


@pytest.mark.parametrize(("state", "pension"), [("CO", 19200), ("UT", 15100)])
def test_a_rebate_that_follows_prices(state, pension):
    """Colorado's limit for 2025 is $19,094. Utah pays more below $15,034."""
    person = dict(age=70, pre_subsidy_rent=9600, medicare_part_b_premium=2434.80)
    person["taxable_private_pension_income"] = pension
    with pytest.raises(Projected, match="state_refundable_credits"):
        key(whole(state, RENT | POWER, person), NAMES)


# Programs that no question asks about, and what employers pay.
NOT_ASKED = (
    "calibration",
    "gov.aca.enrollment",
    "gov.aca.spending",
    "gov.bls",
    "gov.contrib",
    "gov.ed",
    "gov.fcc",
    "gov.hhs.medicaid.cost_share",
    "gov.hhs.medicaid.eligibility.long_term_care",
    "gov.hud",
    "gov.irs.payroll.federal_unemployment",
    "gov.local.ca",
    "gov.local.ny.mctd",
    "gov.ssa.cola_history",
    "gov.states.ut.dwf.heat",
    "gov.territories",
    "gov.usda.csfp",
    "gov.usda.wic",
)
NOT_ASKED_WORDS = set(
    "aeo c4k caps cca ccap ccdf ccdp ccfa ccfap ccpp ccs ccsp ccw ceap "
    "child_care_subsidy csfp dart default_rate dot eap eceap employer_rate erdc fap "
    "fcc fera fpp general_relief heap hic homestead_exemption iccp iqd leap lieap "
    "lifeline liheap meap pfa pfae pi poc premium rides "
    "school_district_homestead_exemption shares sr sra unemployment_insurance use_tax "
    "wccc wheap".split()
)


def test_amounts_that_nobody_projects():
    """An amount that is from 2024 or 2025 and has no entry for 2026 may be an old
    one. Each is looked up, open, or named in the file with the reason."""
    from policyengine_us.system import system

    engine = {day: amounts(system, day) for day in ("2026-01-01", "2026-12-31")}
    known = looked_up() | UNPROJECTED
    path = Path(__file__).with_name("fixtures") / "amounts_without_index_v2.csv"
    with path.open(encoding="utf-8", newline="") as file:
        reasons = {row["parameter"]: row["reason"] for row in csv.DictReader(file)}
    assert all(reasons.values()) and list(reasons) == sorted(reasons)
    unknown, seen = [], set()
    for p in in_files():
        history = sorted((v.instant_str, v.value) for v in p.values_list)
        last, value = history[-1]
        if last >= "2026" or isinstance(value, bool | str | list | dict | None):
            continue
        changed = {b[0][:4] for a, b in pairwise(history) if a[1] != b[1]}
        changed.add(history[0][0][:4])
        if not changed & {"2024", "2025"} or p.name in known:
            continue
        if any(found[p.name] != value for found in engine.values()):
            continue
        if p.name.startswith(NOT_ASKED) or NOT_ASKED_WORDS & set(p.name.split(".")):
            continue
        # A row covers the whole of a scale, a table or a program. One with a state's
        # page covers no table by state.
        parts = re.split(r"(?=[.\[])", p.name)
        names = ("".join(parts[:n]) for n in range(len(parts), 0, -1))
        row = next((name for name in names if name in reasons), None)
        rest, reason = p.name[len(row or "") :], reasons.get(row, "")
        page = "https://" in reason and "usda.gov" not in reason
        if row is None or (page and re.match(r"\.[A-Z]{2}\b", rest)):
            unknown.append(f"{p.name} {value} since {last}")
        seen.add(row)
    assert not unknown
    assert set(reasons) <= seen


def test_maryland_care_credit():
    """A couple below the published limit for the refund, $94,350, and above the
    engine's projection, $93,500."""
    limits = published_system().parameters("2026-06-01").gov.states.md.tax.income
    refundable = limits.credits.cdcc.eligibility.refundable_agi_cap
    assert (refundable.JOINT, refundable.SINGLE) == (94350, 62900)
