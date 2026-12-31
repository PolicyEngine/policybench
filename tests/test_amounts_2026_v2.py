"""Which amount of 2026 the key uses where policyengine-us works one out."""

import csv
from pathlib import Path

import pytest

from policybench import answers_v2
from policybench.answers_v2 import Projected, key
from policybench.engine_situation_v2 import (
    december_system,
    published_system,
    settled,
    situation,
)
from policybench.household_facts_v2 import engine_inputs
from tests.test_question_v2 import JOB, NAMES, PLACES, POWER, RENT, whole


@pytest.fixture(autouse=True)
def places(monkeypatch):
    for state, place in {
        "AR": ("05119", "41000", "72201"),
        "DC": ("11001", "50000", "20001"),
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
    from policyengine_core.parameters import Parameter
    from policyengine_us.system import system

    path = Path(answers_v2.__file__).with_name("amounts_2026_v2.csv")
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert {row["use"] for row in rows} == {"engine", "file"}
    assert all(row["why"] and row["address"].startswith("https://") for row in rows)

    def amounts(engine):
        return {
            p.name: p("2026-10-01")
            for p in engine.parameters.get_descendants()
            if isinstance(p, Parameter)
        }

    engine, published, open_ones = map(
        amounts, (system, published_system(), published_system(projected=True))
    )
    for row in rows:
        names = [n for n in engine if n.startswith(row["parameter"])]
        assert {settled(n) for n in names} == {row["use"]}, row["parameter"]
        same = [n for n in names if published[n] == engine[n]]
        assert (same == names) == (row["use"] == "engine"), row["parameter"]
        assert all(open_ones[n] == published[n] for n in names)
    left = {n for n in engine if published[n] != open_ones[n]}
    assert all(settled(n) is None for n in left)
    assert "gov.states.ri.tax.income.credits.property_tax.max_amount" in left


def test_arkansas_brackets_are_the_published_ones():
    """https://www.dfa.arkansas.gov/wp-content/uploads/2026_TaxBrackets.pdf"""
    for system in (published_system(), december_system()):
        main = system.parameters("2026-01-01").gov.states.ar.tax.income.rates.main
        assert main.rate.thresholds[1:5] == [5800, 11500, 16500, 27200]
        assert main.high_income.threshold == 97500


def test_a_home_with_a_projected_amount_is_refused():
    # Arkansas's standard deduction of 2026 is $2,540. This engine projects $2,520,
    # and its file ends with the $2,470 of 2025. $27,549 and $27,499 are in different
    # rows of the tax table.
    with pytest.raises(Projected, match="^state_income_tax$"):
        key(renter("AR", 30019, 600), NAMES)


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
    h = renter("AR", 30019, 600)
    found = key(h, NAMES, strict=False)
    data = situation(h, engine_inputs(h), published_system().variables)
    assert answers_v2.projected(h, NAMES, data, found) == ["state_income_tax"]
