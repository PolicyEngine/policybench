"""Which amount of 2026 the key uses where policyengine-us works one out."""

import csv
from pathlib import Path

import pytest

from policybench import answers_v2, engine_situation_v2
from policybench.answers_v2 import STEPS, Projected, key
from policybench.engine_situation_v2 import (
    december_system,
    looked_up,
    moved,
    published_system,
    situation,
)
from policybench.household_facts_v2 import engine_inputs
from tests.test_question_v2 import JOB, NAMES, PLACES, POWER, RENT, whole


@pytest.fixture(autouse=True)
def places(monkeypatch):
    for state, place in {
        "AR": ("05119", "41000", "72201"),
        "DC": ("11001", "50000", "20001"),
        "ID": ("16001", "08830", "83702"),
        "IL": ("17031", "14000", "60601"),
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
    assert STEPS == (-1, 2)
    # Idaho's rate starts higher each year, and there is no table for 2026 yet.
    idaho = "gov.states.id.tax.income.main.single[1].threshold"
    assert file[idaho] == 4811 < engine[idaho]
    assert high[idaho] == pytest.approx(2 * engine[idaho] - 4811)
    assert low[idaho] == pytest.approx(2 * 4811 - engine[idaho])
    # What the engine doesn't project is the same everywhere.
    known = looked_up()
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
        return {"snap": {-1: 1104.0, 2: 1107.0}[steps]} if kind is None else {}

    monkeypatch.setattr(answers_v2, "values", answers)
    monkeypatch.setattr(engine_situation_v2, "published_system", lambda steps=0: steps)
    monkeypatch.setattr(engine_situation_v2, "december_system", lambda steps=0: steps)
    monkeypatch.setattr("policyengine_us.Simulation", lambda **given: given)
    found = answers_v2.projected(None, None, {"spm_units": {}}, base, base)
    assert found == {"snap": (1104, 1107)}
    assert seen == [(-1, None), (-1, "bool"), (2, None), (2, "bool")]


def test_january_and_december_are_both_compared(monkeypatch):
    """The premium tax credit follows January's Medicaid."""
    january = {"maya_medicaid": 1.0, "snap": 0.0}

    def answers(h, names, simulation, kind=None):
        steps = simulation["tax_benefit_system"]
        gone = steps == 2 and kind is None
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
    # Both $47,530 and $47,550 are in one row of the tax table, but not $47,480.
    found = key(renter("AR", 50020, 1400), NAMES, strict=False)
    tax = 5700 * 0.02 + 5000 * 0.03 + 10700 * 0.034 + (47450 - 27200) * 0.037
    assert found["state_income_tax"] == round(tax) - 29


def test_maryland_care_credit():
    """A couple below the published limit for the refund, $94,350, and above the
    engine's projection, $93,500."""
    limits = published_system().parameters("2026-06-01").gov.states.md.tax.income
    refundable = limits.credits.cdcc.eligibility.refundable_agi_cap
    assert (refundable.JOINT, refundable.SINGLE) == (94350, 62900)
