"""What each state adds to SSI goes by where somebody lives and who helps them there.

SNAP counts that money, so these inputs could change its amount.
"""

import pytest

from policybench import gate_v2, question_v2
from policybench.household_facts_v2 import Fact, Household
from tests.test_gate_by_state_v2 import (
    CITIES,
    HOME,
    PLACES,
    POWER,
    RENT,
    found,
    named,
    whole,
    without,
)

APPROVED = "Nobody is approved for care or other services for which a state adds more."
CARE = {
    "AK": "ak_resides_in_assisted_living_home ak_ssp_excluded_institutional_setting",
    "AL": "al_ssp_care_setting al_ssp_living_arrangement",
    "CT": "ct_ssp_has_therapeutic_diet ct_ssp_lives_with_others "
    "ct_ssp_resides_in_boarding_home",
    "DC": "dc_ossp_in_adult_foster_care",
    "DE": "de_ssp_living_arrangement",
    "HI": "hi_oss_care_facility_type",
    "IA": "ia_ssa_category",
    "IL": "il_aabd_is_bedfast",
    "IN": "in_resides_in_licensed_residential_facility "
    "in_resides_in_unlicensed_residential_facility",
    "KY": "ky_ssp_category",
    "MA": "ma_state_living_arrangement",
    "MD": "md_paa_living_arrangement",
    "ME": "me_ssp_living_arrangement",
    "MT": "mt_ssp_payment_category",
    "NC": "nc_sa_care_setting",
    "NE": "ne_aabd_alternate_living_arrangement",
    "NH": "nh_ssp_has_essential_person",
    "NJ": "nj_ssp_care_setting",
    "NM": "is_in_adult_residential_care",
    "NY": "ny_ssp_care_setting",
    "OH": "oh_rss_certified",
    "OK": "ok_ssp_is_excluded",
    "PA": "pa_ssp_care_home",
    "RI": "ri_ssp_certified_residential_care",
    "VT": "vt_aabd_care_setting vt_aabd_ep_level",
    "WI": "wi_ssi_e_certified",
}


@pytest.fixture(autouse=True)
def places(monkeypatch):
    for state, place in CITIES.items():
        monkeypatch.setitem(PLACES, state, place)


def disabled(state):
    flags = "is_disabled", "meets_ssi_disability_criteria"
    flags = dict.fromkeys((*flags, "is_permanently_and_totally_disabled"), True)
    facts = dict(age=45, pre_subsidy_rent=4800, bank_account_assets=300)
    return whole(state, RENT | POWER, facts | flags)


@pytest.mark.parametrize("state", CARE)
def test_who_gets_ssi_at_home(monkeypatch, state):
    h, names = disabled(state), CARE[state].split()
    text = question_v2.text(h, named(h))
    assert HOME in text and APPROVED in text
    assert found(h) == set()
    without(monkeypatch, *names)
    assert found(h) == set(names)


def test_idaho_stays_open():
    """The engine gives Idaho's addition only to homes whose kind the record sets."""
    assert found(disabled("ID")) == {"id_aabd_living_arrangement"}


def people(state, *rows):
    facts = {
        ("person", (person,), key): Fact(value, "assumed")
        for person, row in zip("ab", rows, strict=False)
        for key, value in row.items()
    }
    return Household("x", state, 2026, tuple("ab"[: len(rows)]), facts)


@pytest.mark.parametrize("state, name", [(s, n) for s in CARE for n in CARE[s].split()])
def test_who_needs_help_or_shares_a_home(state, name):
    """Care at home can bring more money, and so can who else lives there."""
    alone, other = people(state, dict(age=45)), people(state, {}, {})
    helped = people(state, dict(is_incapable_of_self_care=True))
    assert gate_v2.covered(alone, name)
    assert gate_v2.covered(helped, name) == (name not in gate_v2.HELPED)
    assert gate_v2.covered(other, name) == (name not in gate_v2.ALONE)


def test_aid_to_the_blind():
    name = "mo_ssp_living_arrangement"
    assert gate_v2.covered(people("MO", dict(is_blind=False)), name)
    assert not gate_v2.covered(people("MO", dict(is_blind=True)), name)


@pytest.mark.parametrize(
    "state, name, parent, relation, settled",
    [
        ("IA", "ia_fip_reported_caretaker_role", 40, "child", True),
        ("IA", "ia_fip_reported_caretaker_role", 40, "stepchild", False),
        ("RI", "ri_works_is_case_head", 40, "child", True),
        ("RI", "ri_works_is_case_head", 18, "child", False),
    ],
)
def test_who_cares_for_a_child(state, name, parent, relation, settled):
    """The engine takes a stepparent for a parent, and can't tell who heads a case."""
    facts = {
        ("person", ("a",), "age"): Fact(parent, "assumed"),
        ("person", ("b",), "age"): Fact(41, "assumed"),
        ("person", ("c",), "age"): Fact(1, "assumed"),
        ("person", ("c",), "relation"): Fact(relation, "assumed"),
    }
    both = ("a", "c"), ("b", "c")
    h = Household("x", state, 2026, ("a", "b", "c"), facts, parent_of=both)
    assert gate_v2.covered(h, name) == settled


@pytest.mark.parametrize(
    "row, settled",
    [
        (dict(age=30), True),
        (dict(age=65), False),
        (dict(age=30, is_disabled=True), False),
        (dict(age=30, is_blind=True), False),
    ],
)
def test_iowas_cash_aid_beside_its_supplement(row, settled):
    name = "ia_fip_receives_state_supplementary_assistance"
    assert gate_v2.covered(people("IA", row), name) == settled
