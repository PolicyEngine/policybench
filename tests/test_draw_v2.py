"""Invented survey rows only."""

import importlib.util
import json
import random
import subprocess
import sys
from collections import Counter
from datetime import date
from decimal import Decimal
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

from policybench import work_facts_v2 as work
from policybench.draw_v2 import (
    ASSUMPTIONS,
    INCOME,
    REASONS,
    LeftOut,
    choose,
    load_assumptions,
    names,
    record,
)
from policybench.fact_spec_v2 import person_facts, unit_facts
from policybench.household_facts_v2 import FACTS, Fact, Household, check, engine_inputs
from policybench.question_v2 import text

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/draw_homes_v2.py"
spec = importlib.util.spec_from_file_location("draw_homes", SCRIPT)
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)
INVENTED = Path(__file__).parent / "data" / "home_assumptions_v2.json"
A = load_assumptions(INVENTED)
UNSUPPORTED = (
    "is_pregnant",
    "farm_operations_income",
    "farm_rent_income",
    "estate_income",
)


def person(i=1, age=35, relation=1, role="HEAD", tax=1, **kw):
    return (
        dict(
            person_id=i,
            age=age,
            is_female=i == 1,
            A_LINENO=i,
            A_EXPRRP=relation,
            PRCITSHP=1,
            A_MARITL=7,
            person_tax_unit_id=tax,
            tax_unit_role_input=role,
        )
        | kw
    )


def rows(*people, i=1):
    people = people or (person(),)
    return {
        "household": dict(
            household_id=i,
            state_fips=8,
            household_weight=1,
            county_fips="08069",
            place_fips="27425",
            zip_code="80521",
            tract_geoid="08069000300",
            H_TENURE=3,
        ),
        "person": [{"PERIDNUM": f"{i}-{p['A_LINENO']}"} | p for p in people],
        "tax_unit": [
            {"tax_unit_id": t}
            for t in sorted({p["person_tax_unit_id"] for p in people})
        ],
        "spm_unit": [{}],
    }


def write_zips(path):
    """The tract of these homes, with more land in the first of two ZIP code areas."""
    path.write_text(
        "GEOID_ZCTA5_20|GEOID_TRACT_20|AREALAND_PART\n"
        "|08069000300|900\n80521|08069000300|500\n80526|08069000300|400\n"
    )
    return path


JOB = dict(weekly_hours_worked_before_lsr=40, weeks_worked=52)
WAGES = JOB | dict(employment_income_before_lsr=41000.55)


def complete(data):
    h = record(data, A, random.Random(3))
    assert not check(h)
    assert engine_inputs(h)
    assert text(h, names(h, random.Random(8)))
    assert all(f.source and f.kind != "unknown" for f in h.facts.values())
    return h, person_facts(h)


def test_worker():
    h, p = complete(
        rows(
            person(**WAGES, NOW_OWNGRP=1, traditional_401k_contributions_desired=40000)
        )
    )
    assert p["1"]["employment_income"] == 41001
    assert p["1"]["traditional_401k_contributions"] == 23000
    assert p["1"]["coverage"] == "job"
    assert not h.dependent_of and not h.parent_of and not h.married_to
    pay = h.facts["person", ("1",), "employment_income"]
    assert pay.kind == "imputed"
    assert pay.source == (
        "employment_income_before_lsr, in dollars of 2026 and rounded"
    )
    assert h.facts["person", ("1",), "age"].kind == "observed"
    assert h.facts["person", ("1",), "traditional_401k_contributions"].kind == "assumed"


def test_family():
    data = rows(
        person(2, 36, 4, "SPOUSE", A_MARITL=1, A_SPOUSE=1, NOW_GRP=1),
        person(A_MARITL=1, A_SPOUSE=2, NOW_OWNGRP=1, **WAGES),
        *(
            person(i, 6, 5, "DEPENDENT", parent_1_id=1, parent_2_id=2, NOW_GRP=1)
            for i in (3, 4)
        ),
    )
    data["spm_unit"][0]["spm_unit_pre_subsidy_childcare_expenses"] = 901
    h, p = complete(data)
    assert h.married_to == (("1", "2"),)
    assert h.parent_of == (("1", "3"), ("1", "4"), ("2", "3"), ("2", "4"))
    assert h.dependent_of == (("3", "1"), ("4", "1"))
    assert [r["relation"] for r in p.values()] == ["self", "spouse", "child", "child"]
    assert all(
        p[i]["coverage"] == "member" and p[i]["plan_holder"] == "1" for i in "234"
    )
    assert [p[i]["pre_subsidy_childcare_expenses"] for i in "34"] == [451, 450]


def test_partner():
    h, p = complete(
        rows(
            person(PECOHAB=2),
            person(2, 29, 13, tax=2, PECOHAB=1),
            person(3, 8, 12, "DEPENDENT", 2, parent_1_id=2, NOW_GRP=1),
        )
    )
    assert h.parent_of == (("2", "3"),) and h.dependent_of == (("3", "2"),)
    assert p["2"]["relation"] == "partner" and not h.married_to
    assert p["3"]["relation"] == "unrelated" and p["3"]["coverage"] == "outside"


def test_grandparent():
    h, p = complete(rows(person(age=61, A_MARITL=4), person(2, 10, 7, "DEPENDENT")))
    assert not h.parent_of and h.dependent_of == (("2", "1"),)
    assert p["2"]["relation"] == "grandchild"
    assert 2016 <= p["1"]["spouse_death_year"] <= 2025


def test_medicare():
    _, p = complete(
        rows(person(age=74, NOW_OWNGRP=1, social_security_retirement=13000))
    )
    assert p["1"]["medicare_part_b_premium"] == 2000
    assert p["1"]["coverage"] == "former"


def test_baby():
    h, p = complete(
        rows(person(NOW_MRK=1), person(2, 0, 5, "DEPENDENT", parent_1_id=1))
    )
    assert h.parent_of == (("1", "2"),) and h.dependent_of == (("2", "1"),)
    assert "months_old" not in p["2"] and p["2"]["schooling"] == "none"
    prompt = text(h, names(h, random.Random(8)))
    assert "born on January 1, 2026" in prompt
    assert "Fort Collins" in prompt and "Larimer County" in prompt
    assert p["1"]["coverage"] == "marketplace"


def test_student():
    h, p = complete(
        rows(
            person(age=50),
            person(
                2,
                20,
                5,
                "DEPENDENT",
                parent_1_id=1,
                A_HSCOL=2,
                A_FTPT=1,
                qualified_tuition_expenses=1000,
            ),
        )
    )
    assert h.dependent_of == (("2", "1"),)
    assert p["2"]["schooling"] == "college full time"
    assert p["2"]["american_opportunity_credit_claimed_prior_years"] == 2
    assert p["2"]["qualified_tuition_expenses"] == 1000


def test_business():
    data = rows(
        person(
            **JOB,
            self_employment_income_before_lsr=30000,
            rental_income=5000,
            real_estate_taxes=2000,
            home_mortgage_interest=6000,
            NOW_DIR=1,
        )
    )
    data["household"]["H_TENURE"] = 1
    data["tax_unit"][0].update(
        first_home_mortgage_balance=100000, first_home_mortgage_origination_year=2016
    )
    h, p = complete(data)
    assert p["1"]["primary_residence_value"] == 200000
    assert p["1"]["coverage"] == "direct"
    assert unit_facts(h, "household")[()]["household_rental_property_equity"] == 60000
    assert unit_facts(h, "spm_unit")[h.people]["mortgage_payments"] == 8597


def test_reasons():
    cases = {
        "spm units": rows() | {"spm_unit": [{}, {}]},
        "not a citizen": rows(person(PRCITSHP=5)),
        "foster child": rows(person(), person(2, 5, 11)),
        "apart": rows(person(A_MARITL=6)),
        "military": rows(person(A_MARITL=2)),
        "multiple claimants": rows(
            person(),
            person(2, 5, 5, "DEPENDENT", parent_1_id=1),
            person(3, 33, 12, tax=2),
            person(4, 9, 12, "DEPENDENT", 2, parent_1_id=3),
        ),
        "too large": rows(*(person(i) for i in range(1, 10))),
        "tax units": rows(person(), person(2, 22, 12)),
        "Philadelphia": rows(),
        "excluded place": rows(),
        "invalid rows": rows() | {"person": []},
        "check": rows(person(employment_income_before_lsr=1200)),
        "tiny earnings": rows(person(**WAGES, self_employment_income_before_lsr=1)),
    }
    cases["too young for a mortgage"] = rows(person(SPM_TENMORTSTATUS=1, age=25))
    cases["too young for a mortgage"]["household"]["H_TENURE"] = 1
    # A plan has one price for a family there, and the estimate is one for a person.
    cases["plan without a price"] = rows(person(NOW_MRK=1))
    cases["plan that can't be"] = rows(person(age=70, NOW_MRK=1))
    cases["plan without a price"]["household"].update(
        state_fips=36, county_fips="36083", place_fips="75484", zip_code="12180"
    )
    cases["Philadelphia"]["household"]["county_fips"] = "42101"
    cases["excluded place"]["household"]["place_fips"] = "06970"
    for key in UNSUPPORTED:
        cases[key] = rows(person(**{key: 1}))
    later = {
        "changes",
        "known fault",
        "open amount",
        "unsaid input",
        "same survey home",
        "duplicate text",
        "engine error",
    }
    assert set(cases) | later == set(REASONS)
    for reason, data in cases.items():
        with pytest.raises(LeftOut) as caught:
            record(data, A | {"excluded_places": ["Black Forest"]}, random.Random(0))
        assert caught.value.reason == reason
        if reason == "check":
            assert "weekly_hours_worked" in str(caught.value)


def test_random():
    rng = random.Random(87)
    counts = Counter()
    for _ in range(300):
        head = person(
            age=rng.randrange(18, 86),
            A_MARITL=rng.choice([4, 5, 6, 7, 7, 7]),
            PRCITSHP=rng.choice([1] * 8 + [4, 5]),
            NOW_OWNGRP=rng.randrange(2),
            employment_income_before_lsr=rng.randrange(90000),
            weeks_worked=rng.choice([0, 40, 52, 52]),
            weekly_hours_worked_before_lsr=40,
        )
        data = rows(
            head,
            *(
                person(
                    i,
                    rng.randrange(19),
                    rng.choice([5, 5, 7, 11]),
                    "DEPENDENT",
                    parent_1_id=1,
                )
                for i in range(2, rng.randrange(2, 6))
            ),
        )
        try:
            h = record(data, A, rng)
        except LeftOut as error:
            assert error.reason in REASONS
            counts[error.reason] += 1
        else:
            assert not check(h)
            counts["accepted"] += 1
    print(counts)
    assert counts["accepted"] > 30


def test_floors():
    pool = {
        i: {"state": "CO" if i < 10 else "TX", "a": i % 2, "b": i % 3}
        for i in range(20)
    }

    def pick(seed, data):
        return choose(data, {"a": 3, "b": 4}, 6, 2, random.Random(seed))

    ids = pick(8, pool)
    assert ids == pick(8, dict(reversed(list(pool.items()))))
    assert ids != pick(9, pool)
    assert len(set(ids)) == 6 and len({pool[i]["state"] for i in ids}) == 2
    assert sum(bool(pool[i]["a"]) for i in ids) >= 3
    assert sum(bool(pool[i]["b"]) for i in ids) >= 4
    with pytest.raises(ValueError, match="a short by 2"):
        choose(pool, {"a": 12}, 15, 1, random.Random(4))
    with pytest.raises(ValueError, match="states short by 1"):
        choose(pool, {}, 5, 3, random.Random(4))


def test_provenance_and_ties():
    data = rows(person(taxable_interest_income=250, **WAGES))
    for seed in range(60):
        estimate = seed * 10
        a = A | {"state_income_tax": lambda h, m: estimate}
        h = record(data, a, random.Random(seed))
        paid = unit_facts(h, "tax_unit")[h.people]["state_withheld_income_tax"]
        assert paid != estimate or not paid
        assert paid <= 820 if not estimate else paid > 0
        for (_, _, key), fact in h.facts.items():
            if fact.kind == "observed":
                assert key in {
                    "age",
                    "is_female",
                    "relation",
                    "marital_history",
                    "weekly_hours_worked",
                    "weeks_worked",
                    "county_fips",
                    "place_fips",
                }


def test_a_state_without_income_tax():
    data = rows(person(**WAGES))
    data["household"].update(state_fips=48, county_fips="48453", place_fips="")
    h = record(data, A, random.Random(3))
    assert not unit_facts(h, "tax_unit")[h.people]["state_withheld_income_tax"]


@pytest.mark.parametrize("age", [20, 24, 70])
def test_a_spouse_who_died(age):
    data = rows(person(age=age, A_MARITL=4))
    for seed in range(30):
        f = person_facts(record(data, A, random.Random(seed)))["1"]
        assert age - (2026 - f["spouse_death_year"]) >= 19


def test_light_import():
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, policybench.draw_v2; "
            "assert not {'litellm','policyengine_us'} & sys.modules.keys()",
        ],
        check=True,
    )


def test_store(tmp_path, monkeypatch, capsys):
    source = tmp_path / "small.h5"
    # Each home has pay of its own, since a second home with one text is left out.
    pay = "employment_income_before_lsr"
    inputs = [rows(person(**WAGES | {pay: 41000 + i}), i=i) for i in range(1, 10)]
    with pd.HDFStore(source, mode="w") as db:
        db["household"] = pd.DataFrame([r["household"] for r in inputs])
        db["person"] = pd.DataFrame(
            [
                r["person"][0]
                | dict(
                    person_household_id=i, person_tax_unit_id=i, person_spm_unit_id=i
                )
                for i, r in enumerate(inputs, 1)
            ]
        )
        for entity in ("tax_unit", "spm_unit"):
            db[entity] = pd.DataFrame({entity + "_id": range(1, 10)})
    exclude = tmp_path / "exclude"
    exclude.write_text("1\n")
    output = tmp_path / "out"
    args = [
        str(source),
        str(output),
        "--year",
        "2026",
        "--public-seed",
        "8",
        "--public-size",
        "3",
        "--secret-size",
        "3",
        "--exclude",
        str(exclude),
        "--zcta",
        str(write_zips(tmp_path / "zips")),
        "--pool",
        "4",
        "--assumptions",
        str(INVENTED),
    ]
    for change, reason in (
        ({0: str(tmp_path / "missing")}, "missing input"),
        ({1: str(SCRIPT.parent)}, "inside git"),
        ({}, "invented"),
    ):
        with pytest.raises(SystemExit):
            script.main([change.get(i, v) for i, v in enumerate(args)])
        assert reason in capsys.readouterr().err
    bad = tmp_path / "bad.json"
    bad.write_text('{"x": {"value": 1, "url": null, "date": null}}')
    with pytest.raises(ValueError, match="source"):
        load_assumptions(bad)
    monkeypatch.setattr(
        script, "load_assumptions", lambda *args, **kw: A | {"floors": {"default": 0}}
    )
    monkeypatch.setattr(script, "estimates", lambda: {})
    monkeypatch.setattr(script.secrets, "randbits", lambda bits: bits)
    originals = {}

    def answers(h, first):
        print("private", h.id)
        originals[h.id] = h
        return dict.fromkeys(script.asked(h, first), 1)

    monkeypatch.setattr(script, "key", answers)
    monkeypatch.setattr(script, "unsaid", lambda h, first: [])
    script.main(args)
    captured = capsys.readouterr()
    assert not captured.err
    assert json.loads(captured.out) == {"public": 3, "secret": 3}
    assert {p.name for p in output.iterdir()} == {"public", "secret"}
    for path in (output, *output.rglob("*")):
        assert path.stat().st_mode & 0o077 == 0
    assert {p.name for p in (output / "secret/work").iterdir()} == {
        "finished.json",
        "progress.txt",
        "public.jsonl",
        "secret.jsonl",
    }

    def read(root, label):
        return json.loads((root / label / "key.json").read_text())

    public, secret = [read(output, label) for label in ("public", "secret")]
    all_keys = public["homes"] + secret["homes"]
    assert len({item["id"] for item in all_keys} - {"1"}) == 6
    assert len({item["text"] for item in all_keys}) == 6
    for label, key in (("public", public), ("secret", secret)):
        assert key["manifest"]["pool"] == key["manifest"]["tried"] == 4
        folder = output / label
        assert {p.name for p in folder.iterdir()} - {"work"} == {
            "homes.json",
            "key.json",
        }
        records = json.loads((folder / "homes.json").read_text(), object_hook=decode)
        for item, answer in zip(records, key["homes"], strict=True):
            assert item["id"] == answer["id"]
            assert answer["answers"][item["names"]["1"].lower() + "_wic"] == 1
            assert "answers" not in item and "text" not in item
            first = item.pop("names")
            item["facts"] = {
                (e, tuple(m), k): Fact(**v) for e, m, k, v in item["facts"]
            }
            restored = Household(**item)
            assert restored == originals[restored.id]
            assert list(item["facts"]) == list(restored.facts)
            assert text(restored, first) == answer["text"]
    assert secret["manifest"]["nonzero"]["wic"] == 3
    assert secret["manifest"]["seed"] == 128
    with pytest.raises(SystemExit):
        script.main(args)
    assert "finished" in capsys.readouterr().err
    args[1] = str(tmp_path / "repeat")
    script.main(args)
    assert read(Path(args[1]), "secret") == secret
    args[1] = str(tmp_path / "other")
    monkeypatch.setattr(script.secrets, "randbits", lambda bits: 13)
    script.main(args)
    assert read(Path(args[1]), "secret")["homes"] != secret["homes"]


def test_metadata_and_lightweight_growth(tmp_path, monkeypatch):
    entries = json.loads(INVENTED.read_text())
    assert all(item["source"] == "invented for the tests" for item in entries.values())
    assert load_assumptions(ASSUMPTIONS, production=True).keys() == entries.keys()
    source = tmp_path / "growth.h5"
    data = rows(person(**WAGES, person_household_id=1, person_spm_unit_id=1))
    data["spm_unit"][0].update(
        spm_unit_id=1, spm_unit_pre_subsidy_childcare_expenses=20
    )
    with pd.HDFStore(source, mode="w") as db:
        for entity, table in data.items():
            db[entity] = pd.DataFrame([table] if entity == "household" else table)
    factors = {
        "employment_income_before_lsr": 2,
        "spm_unit_pre_subsidy_childcare_expenses": 3,
    }
    monkeypatch.setattr(script, "growth", lambda col, year: factors[col])
    zips = script.zip_codes(write_zips(tmp_path / "zips"))
    assert zips == {"08069000300": "80521"}
    del data["household"]["zip_code"]
    (result,) = script.households(source, 2025, set(), random.Random(2), zips)
    assert result["household"]["zip_code"] == "80521"
    assert result["person"][0]["employment_income_before_lsr"] == 82001.1000
    assert result["person"][0]["weekly_hours_worked_before_lsr"] == 40
    assert result["spm_unit"][0]["spm_unit_pre_subsidy_childcare_expenses"] == 60


def test_every_amount_of_the_file_is_brought_to_2026(tmp_path, monkeypatch):
    source = tmp_path / "growth.h5"
    person_ids = dict(person_household_id=1, person_spm_unit_id=1)
    data = rows(person(SPM_CAPHOUSESUB=100, **person_ids))
    data["tax_unit"][0]["health_savings_account_ald"] = 100
    data["spm_unit"][0]["spm_unit_id"] = 1
    with pd.HDFStore(source, mode="w") as db:
        for entity, table in data.items():
            db[entity] = pd.DataFrame([table] if entity == "household" else table)
    monkeypatch.setattr(script, "growth", lambda col, year: 2)
    zips = script.zip_codes(write_zips(tmp_path / "zips"))
    (result,) = script.households(source, 2024, set(), random.Random(2), zips)
    assert result["tax_unit"][0]["health_savings_account_ald"] == 200
    assert result["person"][0]["SPM_CAPHOUSESUB"] == 200


def test_people_of_excluded_homes(tmp_path):
    source = tmp_path / "copies.h5"
    people = [dict(person_household_id=i, PERIDNUM=b"a") for i in (1, 7)]
    people.append(dict(person_household_id=2, PERIDNUM=b"b"))
    with pd.HDFStore(source, mode="w") as db:
        db["person"] = pd.DataFrame(people)
    assert script.survey_people(source, {"1"}) == {"a"}
    assert script.survey_people(source, set()) == set()
    with pytest.raises(ValueError, match="1 excluded homes aren't in the file"):
        script.survey_people(source, {"1", "3,"})


def test_one_state_and_joint_floors():
    pool = {
        1: {"state": "CO", "a": 1, "b": 1},
        2: {"state": "CO", "b": 1, "c": 1},
        3: {"state": "CO", "a": 1, "d": 1},
        4: {"state": "CO", "c": 1},
        5: {"state": "CO", "d": 1},
    }
    for seed in range(20):
        result = choose(pool, dict.fromkeys("abcd", 1), 2, 1, random.Random(seed))
        assert set(result) == {2, 3}


def test_small_pools_against_every_choice():
    """The search finds a set exactly where there is one."""
    found = Counter()
    for seed in range(300):
        rng = random.Random(seed)
        n, size, states = rng.randint(4, 9), rng.randint(1, 4), rng.randint(0, 2)
        pool = {
            i: {"state": rng.choice("ABC")} | {q: rng.random() < 0.4 for q in "xyz"}
            for i in range(n)
        }
        floors = {q: rng.randint(0, 2) for q in "xyz"}
        extra = {i for i in pool if rng.random() < 0.3}
        fits = [
            set(some)
            for some in combinations(pool, size)
            if all(sum(pool[i][q] for i in some) >= k for q, k in floors.items())
            and len({pool[i]["state"] for i in some}) >= states
        ]
        try:
            assert set(choose(pool, floors, size, states, rng, extra)) in fits
        except ValueError:
            assert not fits
        found[bool(fits)] += 1
    assert min(found.values()) > 50


def test_a_small_set_with_real_floors():
    """One pass isn't enough for most of these sets of 60 homes."""
    real = load_assumptions()
    floors = script.scaled(real["floors"], 60)
    # About the shares among the answered homes of a trial with the ones that the draw
    # aims at, in percent.
    often = {
        "payroll_tax": 74,
        "federal_income_tax": 70,
        "state_income_tax": 47,
        "medicare": 26,
        "medicaid": 13,
        "snap": 13,
        "federal_refundable_credits": 12,
        "self_employment_tax": 12,
        "free_school_meals": 8,
        "premium_tax_credit": 7,
        "state_refundable_credits": 7,
    }
    for seed in range(8):
        rng = random.Random(seed)
        pool = {
            i: {"state": rng.randrange(50)}
            | {q: rng.randrange(100) < often.get(q, 5) for q in floors}
            for i in range(400)
        }
        picked = choose(pool, floors, 60, real["states"], rng)
        assert len(set(picked)) == 60
        assert len({pool[i]["state"] for i in picked}) >= real["states"]
        assert all(sum(pool[i][q] for i in picked) >= n for q, n in floors.items())


def test_floors_that_cant_be_met_together(monkeypatch):
    """Each fits alone. The search ends with an error and not after days."""
    monkeypatch.setattr("policybench.draw_v2.STEPS", 200)
    pool = {
        i: {"state": "CO", "a": i < 30, "b": i >= 30}
        | {q: i % (3 + n) == 0 for n, q in enumerate("cdefgh")}
        for i in range(60)
    }
    floors = dict.fromkeys("cdefgh", 2) | {"a": 7, "b": 6}
    with pytest.raises(ValueError, match="larger pool"):
        choose(pool, floors, 12, 1, random.Random(1))


def test_a_plan_that_somebody_bought():
    """The survey seldom has its price. One person holds it for a family."""
    data = rows(
        person(A_MARITL=1, A_SPOUSE=2, NOW_MRK=1),
        person(2, 36, 4, "SPOUSE", A_MARITL=1, A_SPOUSE=1, NOW_MRK=1),
        person(3, 6, 5, "DEPENDENT", parent_1_id=1, parent_2_id=2, NOW_MRK=1),
    )
    _, people = complete(data)
    assert [people[i]["coverage"] for i in "123"] == ["marketplace", "member", "member"]
    assert people["2"]["plan_holder"] == people["3"]["plan_holder"] == "1"
    assert people["1"]["health_insurance_premiums"] == 15000
    data["person"][1]["health_insurance_premiums"] = 700
    _, people = complete(data)
    assert people["1"]["plan_holder"] == people["3"]["plan_holder"] == "2"
    assert people["2"]["health_insurance_premiums"] == 700
    data["household"].update(state_fips=36, county_fips="36083", place_fips="75484")
    data["person"][1]["health_insurance_premiums"] = 30
    with pytest.raises(LeftOut) as stopped:
        record(data, A, random.Random(3))
    assert stopped.value.reason == "plan without a price"


def test_a_plan_that_the_survey_gives_a_grown_child_too():
    """He has a return of his own, so he pays for a plan of his own."""
    data = rows(
        person(1, 56, NOW_DIR=1, self_employment_income=50000, **JOB),
        person(2, 30, 5, tax=2, parent_1_id=1, NOW_DIR=1, **WAGES),
    )
    _, people = complete(data)
    for i in "12":
        assert people[i]["coverage"] == "direct"
        assert people[i]["health_insurance_premiums"] == 5000


def test_a_plan_beside_a_job_plan():
    spouses = dict(A_MARITL=1, NOW_MRK=1)
    data = rows(
        person(A_SPOUSE=2, NOW_OWNGRP=1, **spouses, **WAGES),
        person(2, 36, 4, "SPOUSE", A_SPOUSE=1, **spouses),
    )
    _, people = complete(data)
    assert [people[i]["coverage"] for i in "12"] == ["job", "marketplace"]


@pytest.mark.parametrize("child", [dict(age=6), dict(age=19)])
def test_a_plan_of_a_child_alone(child):
    child = dict(role="DEPENDENT", relation=5, parent_1_id=1, NOW_MRK=1) | child
    data = rows(person(NOW_OWNGRP=1, **WAGES), person(2, **child))
    with pytest.raises(LeftOut) as stopped:
        record(data, A, random.Random(3))
    assert stopped.value.reason == "plan that can't be"


def test_a_plan_beside_medicare():
    """It adds to Medicare, for that person alone, and costs what such plans cost."""
    spouses = dict(A_MARITL=1, NOW_DIR=1)
    data = rows(
        person(1, 74, A_SPOUSE=2, social_security_retirement=26000, **spouses),
        person(2, 62, 4, "SPOUSE", A_SPOUSE=1, **spouses),
    )
    _, people = complete(data)
    assert [people[i]["coverage"] for i in "12"] == ["direct", "direct"]
    premiums = [people[i]["health_insurance_premiums"] for i in "12"]
    assert premiums == [2400, 5000]
    data["person"][0] |= dict(NOW_DIR=2, NOW_MRK=1)
    with pytest.raises(LeftOut) as stopped:
        record(data, A, random.Random(3))
    assert stopped.value.reason == "plan that can't be"


def test_the_price_of_a_bought_plan():
    """For the three oldest children, and seldom that of the benchmark plan."""
    children = [
        person(i, age, 5, "DEPENDENT", parent_1_id=1, NOW_MRK=1)
        for i, age in ((2, 15), (3, 12), (4, 9), (5, 2))
    ]
    data = rows(person(NOW_MRK=1, **WAGES), *children)
    prices = {str(i): float(10**i) for i in range(1, 6)}
    a = A | {"plan_price": lambda h, m: prices[m[0]]}
    people = person_facts(record(data, a, random.Random(3)))
    assert people["1"]["health_insurance_premiums"] == 11110
    a |= {"price_range": [0.8, 1.2]}
    premiums = {
        person_facts(record(data, a, random.Random(s)))["1"][
            "health_insurance_premiums"
        ]
        for s in range(20)
    }
    assert len(premiums) > 15 and 8888 <= min(premiums) < max(premiums) <= 13332


def test_a_plan_of_ones_own_business():
    own = dict(self_employment_income=30000, NOW_OWNGRP=1, **JOB)
    _, people = complete(rows(person(**own)))
    assert people["1"]["coverage"] == "business"
    assert people["1"]["health_insurance_premiums"] == 5000
    data = rows(person(**own), person(2, 30, 5, tax=2, parent_1_id=1, NOW_GRP=1))
    with pytest.raises(LeftOut) as stopped:
        record(data, A, random.Random(3))
    assert stopped.value.reason == "plan that can't be"


@pytest.mark.parametrize("age, most", [(19, 1), (22, 36), (50, 120)])
def test_disability_payments(age, most):
    data = rows(person(age=age, social_security_disability=7000))
    for seed in range(40):
        people = person_facts(record(data, A, random.Random(seed)))
        assert people["1"]["is_permanently_and_totally_disabled"]
        assert people["1"]["meets_ssi_disability_criteria"]
        assert 1 <= people["1"]["months_receiving_social_security_disability"] <= most


@pytest.mark.parametrize("school, level", [(0, "none"), (1, "high"), (None, "high")])
def test_a_teenager_who_left_school(school, level):
    data = rows(person(), person(2, 17, 5, "DEPENDENT", parent_1_id=1))
    data["person"][1]["A_HSCOL"] = school
    _, people = complete(data)
    assert level in people["2"]["schooling"]


def test_crumbs_that_no_column_has():
    """The rule for less than $50 holds for amounts of the home and the return too."""
    data = rows(
        person(**WAGES, NOW_OWNGRP=1, pre_subsidy_rent=9000, SPM_CAPHOUSESUB=6),
        person(2, 4, 5, "DEPENDENT", parent_1_id=1),
    )
    data["household"].update(H_TENURE=2, household_vehicles_owned=1)
    data["household"].update(auto_loan_balance=900, auto_loan_interest=3)
    data["household"]["household_vehicles_value"] = 5000
    data["tax_unit"][0]["health_savings_account_ald"] = 2
    spm = data["spm_unit"][0]
    spm["receives_housing_assistance"] = True
    spm["spm_unit_pre_subsidy_childcare_expenses"] = 3
    h, people = complete(data)
    assert unit_facts(h, "spm_unit")[h.people]["housing_assistance"] == 0
    assert people["2"]["pre_subsidy_childcare_expenses"] == 0
    assert people["1"]["auto_loan_balance"] == people["1"]["auto_loan_interest"] == 0
    assert people["1"]["health_savings_account_deposits"] == 0
    # The text says that care let the adults work.
    spm["spm_unit_pre_subsidy_childcare_expenses"] = 3000
    _, people = complete(data)
    assert people["2"]["pre_subsidy_childcare_expenses"] == 3000
    data["person"][0]["employment_income_before_lsr"] = 0
    _, people = complete(data)
    assert people["2"]["pre_subsidy_childcare_expenses"] == 0


def test_two_cars_worth_less_than_a_loan():
    """Each is worth half, so neither is a new car that somebody owes $5,000 on."""
    data = rows()
    data["household"].update(household_vehicles_owned=2, household_vehicles_value=9000)
    data["household"].update(auto_loan_balance=5000, auto_loan_interest=300)
    for seed in range(20):
        people = person_facts(record(data, A, random.Random(seed)))
        assert people["1"]["car_loan"] == "used"


def test_a_car_worth_less_than_its_loan():
    data = rows()
    data["household"].update(household_vehicles_owned=1, household_vehicles_value=1500)
    data["household"].update(auto_loan_balance=24000, auto_loan_interest=900)
    h, people = complete(data)
    assert people["1"]["car_loan"] == "used"
    worth = h.facts["household", (), "household_vehicles_value"]
    assert "2026" not in worth.source


def test_names_and_savings():
    data = rows(
        person(**WAGES, NOW_OWNGRP=1, health_insurance_premiums=700),
        person(2, 8, 5, "DEPENDENT", parent_1_id=1, NOW_GRP=1),
        person(3, 6, 5, "DEPENDENT", parent_1_id=1, NOW_GRP=1),
    )
    a = A | {"high_deductible": 1, "saves": 1, "pretax": 1}
    h = record(data, a, random.Random(1))
    first = names(h, random.Random(1))
    assert len(set(first.values())) == 3
    assert first == names(h, random.Random(1)) != names(h, random.Random(2))
    f = person_facts(h)["1"]
    assert f["high_deductible_plan"] is True
    assert person_facts(h)["2"]["high_deductible_plan"] is False
    assert 0 < f["health_savings_account_payroll_contributions"] <= 8000
    assert f["pre_tax_health_insurance_premiums"] == 700
    assert f["health_insurance_premiums"] == 0


def test_crumbs_of_the_imputation():
    crumbs = dict(traditional_ira_contributions_desired=1, qualified_dividend_income=49)
    _, people = complete(rows(person(**WAGES, **crumbs, taxable_interest_income=50)))
    assert people["1"]["traditional_ira_contributions"] == 0
    assert people["1"]["qualified_dividend_income"] == 0
    assert people["1"]["taxable_interest_income"] == 50


def test_estimates_and_assets():
    data = rows(
        person(age=71, taxable_interest_income=100, non_qualified_dividend_income=50)
    )
    a = A | {
        "federal_interest": {"chance": 1, "share": 0.5},
        "medicare_part_b_premium": lambda h, m: 1234,
        "state_income_tax": {("1", ("1",)): 0},
    }
    h = record(data, a, random.Random(0))
    f = person_facts(h)["1"]
    assert f["medicare_part_b_premium"] == 1234
    assert f["bank_account_assets"] == 2500
    assert f["bond_assets"] == 1250
    assert f["stock_assets"] == 1000
    # Nothing is taken out of the income of somebody without a job or a tax to pay.
    assert unit_facts(h, "tax_unit")[h.people]["state_withheld_income_tax"] == 0


def decode(obj):
    if set(obj) == {"Decimal"}:
        return Decimal(obj["Decimal"])
    if set(obj) == {"date"}:
        return date.fromisoformat(obj["date"])
    return obj


def test_tags_and_weights():
    for value in (Decimal("12.50"), date(2026, 1, 1)):
        tagged = json.dumps(value, default=script.scalar)
        assert json.loads(tagged) == {type(value).__name__: str(value)}
        assert json.loads(tagged, object_hook=decode) == value
    weights = {1: 1, 2: 0, 3: 1e30, 4: 1, 5: 1e40}
    assert script.weighted_order(weights, {"5"}, random.Random(3)) == [3, 4, 1]


def test_tips_and_hours():
    for hours, active in ((20, False), (21, True)):
        data = rows(
            person(
                employment_income_before_lsr=12000,
                tip_income=50,
                weekly_hours_worked_before_lsr=hours,
                weeks_worked=50,
                partnership_income=100,
            )
        )
        h = record(data, A | {"works": 1}, random.Random(2))
        f = person_facts(h)["1"]
        assert f["works_in_the_business"] is active
        assert work.CODE not in f
        code = work.TIPPED[f[work.JOB]]
        assert engine_inputs(h)["person", ("1",), work.CODE] == code


def test_before_simulation(monkeypatch):
    monkeypatch.setattr(script, "simulation", lambda *args: pytest.fail("simulation"))
    for key in UNSUPPORTED:
        with pytest.raises(LeftOut, match=key):
            script.candidate(rows(person(age=70, **{key: 1})), A, 1)
    for key in ("social_security_dependents", "social_security_survivors"):
        with pytest.raises(LeftOut, match="spouse"):
            script.candidate(rows(person(age=70, **{key: 100})), A, 1)
    for income in (WAGES, {"taxable_interest_income": 100}):
        child = person(2, 17, 5, "DEPENDENT", parent_1_id=1, **income)
        with pytest.raises(LeftOut, match="claimed"):
            script.candidate(rows(person(age=70), child), A, 1)
    child = person(
        2, 17, 5, "DEPENDENT", parent_1_id=1, **JOB, employment_income_before_lsr=500
    )
    _, facts = complete(rows(person(), child))
    assert facts["2"][work.PAY] == 500


def test_simulation_budget(monkeypatch):
    calls = []

    def simulate(h, estimate=False):
        calls.append(h.id)

        def calculate(key, year):
            assert year == 2026
            return [100, 100]

        return SimpleNamespace(calculate=calculate)

    monkeypatch.setattr(script, "simulation", simulate)
    monkeypatch.setattr(script, "key", lambda *args: {"state_income_tax": 0})
    data = rows(person(age=71), person(2, 72, 12, tax=2))
    script.candidate(data, A, 4)
    assert len(calls) == 2
    data["household"].update(
        state_fips=48, county_fips="48453", place_fips="", zip_code="78701"
    )
    script.candidate(data, A, 4)
    assert len(calls) == 4

    for error, reason in [
        (script.Changes("1_medicaid"), "changes"),
        (script.KnownFault("tn_tenncare"), "known fault"),
        (script.Projected("state_income_tax"), "open amount"),
    ]:
        monkeypatch.setattr(script, "key", Mock(side_effect=error))
        with pytest.raises(LeftOut) as caught:
            script.candidate(data, A, 4)
        assert caught.value.reason == reason


def test_whole_home():
    """One whole home with the engine."""
    data = rows(person(age=71))
    data["household"].update(
        state_fips=48, county_fips="48453", place_fips="", zip_code="78701"
    )
    h, first, answers = script.candidate(data, A, 4)
    assert list(answers) == list(script.asked(h, first))
    assert answers["state_income_tax"] == 0


def arguments(output, **changes):
    output.mkdir(exist_ok=True)
    exclude = output / "excluded"
    exclude.write_text("")
    given = dict(
        file=INVENTED,
        assumptions=INVENTED,
        year=2026,
        output=output,
        again=None,
        exclude=exclude,
        zcta=write_zips(output / "zips"),
        public_seed=1,
        public_size=2,
        secret_size=2,
        pool=2,
    )
    return SimpleNamespace(**given | changes)


def plant(monkeypatch, homes):
    """A national file of invented homes, and an engine that gives 1 for everything."""

    def stream(path, year, excluded, rng, zips):
        for home in homes:
            if str(home["household"]["household_id"]) not in excluded:
                yield home

    monkeypatch.setattr(script, "households", stream)
    monkeypatch.setattr(script, "survey_people", lambda path, excluded: set())
    monkeypatch.setattr(script, "estimates", lambda: {})
    monkeypatch.setattr(
        script, "key", lambda h, first: dict.fromkeys(script.asked(h, first), 1)
    )
    monkeypatch.setattr(script, "unsaid", lambda h, first: [])


def keys(output):
    return [
        json.loads((output / label / "key.json").read_text()) for label in script.SETS
    ]


ANY = A | {"floors": {}}


def test_duplicate_text_and_progress(tmp_path, monkeypatch):
    plant(monkeypatch, [rows(i=i) for i in range(1, 7)])
    monkeypatch.setattr(script, "text", lambda h, n: "same" if int(h.id) <= 2 else h.id)
    clock = iter([0, 59, 60, 61, 90, 120])
    monkeypatch.setattr(script, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    script.draw(arguments(tmp_path), ANY)
    progress = tmp_path / "secret/work/progress.txt"
    assert progress.read_text() == "secret tried 1 kept 0\n"
    for key in keys(tmp_path):
        assert key["manifest"]["left_out"]["duplicate text"] == 1
        assert key["manifest"]["tried"] == 3
        assert key["manifest"]["pool"] == 2


def test_homes_that_the_gate_refuses(tmp_path, monkeypatch):
    plant(monkeypatch, [rows(person(age=30 + i), i=i) for i in range(1, 9)])
    move = SimpleNamespace(trial=SimpleNamespace(name="block_geoid"))
    monkeypatch.setattr(
        script, "unsaid", lambda h, first: [move, move] if int(h.id) % 2 else []
    )
    refused = script.attempt(rows(i=3), ANY, 1)
    assert refused == {"id": "3", "left_out": "unsaid input", "inputs": ["block_geoid"]}
    script.draw(arguments(tmp_path), ANY)
    public, secret = keys(tmp_path)
    chosen = {int(home["id"]) for key in (public, secret) for home in key["homes"]}
    assert chosen == {2, 4, 6, 8}
    assert sum(k["manifest"]["left_out"]["unsaid input"] for k in (public, secret)) > 0
    for path in (tmp_path / "public").iterdir():
        assert "block_geoid" not in path.read_text()


def test_same_but_for_the_names(monkeypatch):
    plant(monkeypatch, [])
    found = []
    for name in ("Anna", "Beth"):
        monkeypatch.setattr(script, "names", lambda h, rng, name=name: {"1": name})
        found.append(script.attempt(rows(), ANY, 1))
    first, second = found
    assert first["text"] != second["text"]
    assert first["nameless"] == second["nameless"]


def test_copies_of_a_survey_home(tmp_path, monkeypatch):
    homes = [rows(person(age=30 + i), i=i) for i in range(1, 9)]
    for i, home in enumerate(homes):
        home["person"][0]["PERIDNUM"] = i // 2
    plant(monkeypatch, homes)
    script.draw(arguments(tmp_path), ANY)
    public, secret = keys(tmp_path)
    for key in (public, secret):
        assert key["manifest"]["left_out"]["same survey home"] >= 1
    chosen = [int(home["id"]) for key in (public, secret) for home in key["homes"]]
    assert len({(i - 1) // 2 for i in chosen}) == 4


def test_copies_of_an_excluded_home(tmp_path, monkeypatch):
    homes = [rows(person(age=30 + i), i=i) for i in range(1, 8)]
    homes[6]["person"][0]["PERIDNUM"] = homes[0]["person"][0]["PERIDNUM"]
    plant(monkeypatch, homes)
    monkeypatch.setattr(script, "survey_people", lambda path, excluded: {"1-1"})
    args = arguments(tmp_path)
    args.exclude.write_text("1\n")
    script.draw(args, ANY)
    public, secret = keys(tmp_path)
    chosen = {home["id"] for key in (public, secret) for home in key["homes"]}
    assert len(chosen) == 4 and not chosen & {"1", "7"}


@pytest.mark.parametrize("error", [OSError, MemoryError])
def test_a_fault_of_the_computer(tmp_path, monkeypatch, error):
    """It isn't one of the home, so a later start tries the home again."""
    homes = [rows(person(age=30 + i), i=i) for i in range(1, 7)]
    plant(monkeypatch, homes)
    whole, count = script.attempt, []

    def attempt(*args):
        count.append(1)
        if len(count) == 2:
            raise error
        return whole(*args)

    monkeypatch.setattr(script, "attempt", attempt)
    with pytest.raises(error):
        script.draw(arguments(tmp_path), ANY)
    script.draw(arguments(tmp_path), ANY)
    for key in keys(tmp_path):
        assert key["manifest"]["left_out"]["engine error"] == 0


def test_an_error_that_cant_be_written(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "open", Mock(side_effect=OSError(28, "disk full")))
    script.note_error(tmp_path)


def test_goes_on_after_a_stop(tmp_path, monkeypatch):
    homes = [rows(person(age=30 + i), i=i) for i in range(1, 7)]
    plant(monkeypatch, homes)
    monkeypatch.setattr(script.secrets, "randbits", lambda bits: 5)
    script.draw(arguments(tmp_path / "whole"), ANY)

    whole, tried = script.attempt, []

    def stopped(home, assumed, seed):
        tried.append(home["household"]["household_id"])
        if len(tried) == 4:
            raise KeyboardInterrupt
        return whole(home, assumed, seed)

    monkeypatch.setattr(script, "attempt", stopped)
    args = arguments(tmp_path / "stopped")
    with pytest.raises(KeyboardInterrupt):
        script.draw(args, ANY)
    log = tmp_path / "stopped/secret/work/secret.jsonl"
    log.write_text(log.read_text()[:-9])  # The stop cut the last line off.
    monkeypatch.setattr(script.secrets, "randbits", pytest.fail)
    script.draw(args, ANY)
    assert tried == [1, 2, 3, 4, 3, 4]
    assert keys(tmp_path / "stopped") == keys(tmp_path / "whole")

    with pytest.raises(ValueError, match="other settings"):
        script.draw(arguments(tmp_path / "stopped", public_seed=2), ANY)


def test_engine_error(tmp_path, monkeypatch):
    homes = [rows(person(age=30 + i), i=i) for i in range(1, 30)]
    plant(monkeypatch, homes)
    works = script.key

    def broken(h, first):
        if int(h.id) == 2:
            raise RuntimeError("private")
        return works(h, first)

    monkeypatch.setattr(script, "key", broken)
    script.draw(arguments(tmp_path / "one"), ANY)
    public, _ = keys(tmp_path / "one")
    assert public["manifest"]["left_out"]["engine error"] == 1
    assert "private" in (tmp_path / "one/secret/work/errors.txt").read_text()

    monkeypatch.setattr(script, "key", Mock(side_effect=RuntimeError("private")))
    with pytest.raises(RuntimeError):
        script.draw(arguments(tmp_path / "all"), ANY)
    log = (tmp_path / "all/secret/work/public.jsonl").read_text()
    assert len(log.splitlines()) == 11


def test_a_stop_at_every_file(tmp_path, monkeypatch):
    """Two journals begin, and four results and the last mark are written."""
    plant(monkeypatch, [rows(person(age=30 + i), i=i) for i in range(1, 7)])
    monkeypatch.setattr(script.secrets, "randbits", lambda bits: 5)
    script.draw(arguments(tmp_path / "whole"), ANY)
    replace, count = Path.replace, []

    def stopped(path, target):
        count.append(target)
        if len(count) == stop:
            raise KeyboardInterrupt
        return replace(path, target)

    for stop in range(1, 8):
        args = arguments(tmp_path / str(stop))
        with monkeypatch.context() as patch:
            patch.setattr(Path, "replace", stopped)
            count.clear()
            with pytest.raises(KeyboardInterrupt):
                script.draw(args, ANY)
        assert not (args.output / script.WORK / script.DONE).exists()
        script.draw(args, ANY)
        assert keys(args.output) == keys(tmp_path / "whole")
        assert (args.output / script.WORK / script.DONE).exists()


def test_a_secret_failure_stays_secret(tmp_path, monkeypatch, capsys):
    """An error between two secret homes, seen by the command's own caller."""
    homes = [rows(person(age=30 + i), i=i) for i in range(1, 7)]
    plant(monkeypatch, homes)
    stream = script.households

    def failing(path, year, excluded, rng, zips):
        yield from stream(path, year, excluded, rng, zips)
        if excluded:
            raise KeyError("a secret tract")

    monkeypatch.setattr(script, "households", failing)
    monkeypatch.setattr(script, "load_assumptions", lambda *a, **kw: ANY)
    given = arguments(tmp_path / "in")
    output = tmp_path / "out"
    args = [str(given.file), str(output), "--year", "2026", "--public-seed", "1"]
    args += ["--public-size", "2", "--secret-size", "2", "--pool", "5"]
    args += ["--exclude", str(given.exclude), "--zcta", str(given.zcta)]
    with pytest.raises(SystemExit) as caught:
        script.main(args)
    said = str(caught.value) + "".join(capsys.readouterr())
    assert "tract" not in said and "KeyError" not in said
    for path in output.rglob("*"):
        if path.is_file() and "a secret tract" in path.read_text():
            assert path == output / script.WORK / "errors.txt"
    assert not list((output / "public").iterdir())
    assert "a secret tract" in (output / script.WORK / "errors.txt").read_text()


def test_a_tract_without_a_zip_code():
    data = rows()
    data["household"]["zip_code"] = ""
    with pytest.raises(LeftOut) as caught:
        record(data, A, random.Random(3))
    assert caught.value.reason == "check"


def test_a_home_outside_every_place():
    data = rows()
    data["household"]["place_fips"] = ""
    h, _ = complete(data)
    assert h.facts["household", (), "place_fips"].value == "none"


def test_help_with_the_rent():
    data = rows(person(pre_subsidy_rent=9000, SPM_CAPHOUSESUB=9500))
    data["household"]["H_TENURE"] = 2
    for receives, amount in ((True, 9000), (False, 0)):
        data["spm_unit"][0]["receives_housing_assistance"] = receives
        h, _ = complete(data)
        assert unit_facts(h, "spm_unit")[h.people]["housing_assistance"] == amount


@pytest.mark.parametrize("cars", [0, 1])
def test_the_home_has_the_car_loan(cars):
    data = rows()
    data["household"].update(
        auto_loan_balance=8000,
        auto_loan_interest=500,
        household_vehicles_owned=cars,
        household_vehicles_value=9000 * cars,
    )
    _, people = complete(data)
    assert people["1"]["auto_loan_balance"] == 8000 * cars
    assert people["1"]["car_loan"] == ("none" if not cars else people["1"]["car_loan"])
    assert (people["1"]["car_loan"] != "none") == bool(cars)


def test_amounts_that_other_facts_rule_out():
    imputed = dict(
        fsla_overtime_premium=300,
        unreimbursed_business_employee_expenses=80,
        educator_expense=50,
        unadjusted_basis_qualified_property=60,
        w2_wages_from_qualified_business=70,
    )
    h, people = complete(rows(person(**imputed, weeks_worked=9)))
    for key in (*imputed, "weeks_worked"):
        assert people["1"][key] == 0
        assert h.facts["person", ("1",), key].kind == "assumed"
    _, people = complete(
        rows(person(**WAGES | dict(weekly_hours_worked_before_lsr=45), **imputed))
    )
    assert people["1"]["fsla_overtime_premium"] == 0
    assert people["1"]["educator_expense"] == 50
    assert people["1"]["unreimbursed_business_employee_expenses"] == 0
    # Federal law on overtime covers most other jobs, but no taxi company's drivers.
    long = WAGES | dict(weekly_hours_worked_before_lsr=45, fsla_overtime_premium=2158)
    _, people = complete(rows(person(**long)))
    assert people["1"]["fsla_overtime_premium"] == 2158
    # The rate for overtime holds some tips, and the hours count a business too.
    driver = {work.TIPS: 700, work.CODE: work.TIPPED["taxi driver"]}
    barista = {work.TIPS: 700, work.CODE: work.TIPPED["barista"]}
    for other in (driver, barista, dict(self_employment_income_before_lsr=3000)):
        _, people = complete(rows(person(**long, **other)))
        assert people["1"]["fsla_overtime_premium"] == 0
    # The text gives a person one employer, and one business its wages and property.
    _, people = complete(rows(person(**WAGES, **imputed, tip_income=700)))
    assert people["1"]["educator_expense"] == 0
    assert people["1"]["unreimbursed_business_employee_expenses"] == 80
    amounts = list(imputed)[-2:]
    for other, kept in ({}, True), ({"rental_income": 900}, False):
        owner = person(partnership_income=9000, **imputed, **other)
        h, people = complete(rows(owner))
        for key in amounts:
            assert people["1"][key] == (imputed[key] if kept else 0)
            assert key in h.facts["person", ("1",), key].source


def test_medical_costs_beside_medicare():
    h, people = complete(rows(person(age=70, other_medical_expenses=400)))
    assert people["1"]["medicare_part_b_premium"] == 2000


def test_an_owner_without_property_tax():
    data = rows(person())
    data["household"]["H_TENURE"] = 1
    _, people = complete(data)
    assert people["1"]["primary_residence_value"] == 300000
    assert people["1"]["real_estate_taxes"] == 3000
    data["household"]["H_TENURE"] = 3
    data["person"][0]["real_estate_taxes"] = 900
    _, people = complete(data)
    assert people["1"]["real_estate_taxes"] == 0


def test_a_partnership_that_sells_a_service():
    law = person(partnership_income=9000, business_is_sstb=True)
    with pytest.raises(LeftOut, match="partnership"):
        record(rows(law), A, random.Random(3))


@pytest.mark.parametrize("status", [1, 2])
def test_the_survey_says_who_has_a_mortgage(status):
    data = rows(person(SPM_TENMORTSTATUS=status))
    data["household"]["H_TENURE"] = 1
    if status == 2:
        # The file's imputation has one where the survey says that there's none.
        data["person"][0]["home_mortgage_interest"] = 900
        data["tax_unit"][0]["first_home_mortgage_balance"] = 90000
        data["tax_unit"][0]["first_home_mortgage_origination_year"] = 2016
    h, people = complete(data)
    home, bills = (unit_facts(h, unit) for unit in ("household", "spm_unit"))
    loan = unit_facts(h, "tax_unit")[h.people]
    if status == 1:
        assert home[()]["tenure"] == "OWNED_WITH_MORTGAGE"
        assert loan["first_home_mortgage_balance"] == 150000
        assert loan["first_home_mortgage_origination_year"] == 2018
        assert people["1"]["home_mortgage_interest"] == 6000
        # 264 months are left at 4% a year: 150,000 x 0.04 / (1 - (1 + 0.04/12)^-264).
        assert bills[h.people]["mortgage_payments"] == 10263
        assert 1500 <= bills[h.people]["homeowners_insurance"] <= 1509
    else:
        assert home[()]["tenure"] == "OWNED_OUTRIGHT"
        assert not loan["first_home_mortgage_balance"]
        assert not bills[h.people]["mortgage_payments"]
        assert 2500 <= bills[h.people]["homeowners_insurance"] <= 2509


def test_a_young_owner_with_a_mortgage():
    data = rows(person(SPM_TENMORTSTATUS=1, age=25))
    data["household"]["H_TENURE"] = 1
    # The test's one year is 2018, when the owner was 17.
    with pytest.raises(LeftOut) as stopped:
        complete(data)
    assert stopped.value.reason == "too young for a mortgage"


def test_a_tenant_without_a_mortgage():
    data = rows(person(pre_subsidy_rent=9000, home_mortgage_interest=900))
    data["household"]["H_TENURE"] = 2
    data["tax_unit"][0].update(
        first_home_mortgage_balance=100000, first_home_mortgage_origination_year=2016
    )
    h, people = complete(data)
    assert people["1"]["home_mortgage_interest"] == 0
    assert not unit_facts(h, "tax_unit")[h.people]["first_home_mortgage_balance"]
    assert not unit_facts(h, "spm_unit")[h.people]["homeowners_insurance"]


def test_bills_come_from_the_brackets():
    fuels = {"ELECTRICITY": None, "NATURAL_GAS": "gas_expense", "WOOD": "wood_expense"}
    for fuel, key in fuels.items():
        a = A | {"heating": {"default": {fuel: 1}}, "included": 0}
        h = record(rows(), a, random.Random(3))
        bills = unit_facts(h, "spm_unit")[h.people]
        assert 12 * 50 <= bills["pre_subsidy_electricity_expense"] <= 12 * 69
        assert bills["water_expense"] + bills["sewage_expense"] in (0, *range(300, 310))
        assert (bills["phone_expense"], bills["trash_expense"]) == (500, 80)
        for other in ("gas_expense", "wood_expense", "bottled_gas_expense"):
            assert bool(bills[other]) == (other == key)


def test_spouses_share_the_limit_for_health_savings():
    """The first has a family's plan and the return's 8,000, which is the limit here."""
    data = rows(
        person(A_MARITL=1, A_SPOUSE=2, NOW_OWNGRP=1, **WAGES),
        person(2, 36, 4, "SPOUSE", A_MARITL=1, A_SPOUSE=1, NOW_OWNGRP=1, **WAGES),
        person(3, 6, 5, "DEPENDENT", parent_1_id=1, parent_2_id=2, NOW_GRP=1),
    )
    data["tax_unit"][0]["health_savings_account_ald"] = 9999
    for seed in range(9):
        people = person_facts(record(data, A, random.Random(seed)))
        kinds = ("deposits", "payroll_contributions")
        saved = [people[i][f"health_savings_account_{k}"] for i in "12" for k in kinds]
        assert sum(saved) == 8000


@pytest.mark.parametrize(
    "facts, saved",
    [
        (dict(NOW_DIR=1), 900),
        (dict(NOW_DIR=1, health=99999), 4000),
        (dict(NOW_DIR=1, health=99999, age=56), 4500),
        ({}, 0),
        (dict(NOW_DIR=1, age=70), 0),
    ],
)
def test_health_savings_on_the_return(facts, saved):
    facts = dict(facts)
    amount = facts.pop("health", 900)
    data = rows(person(**facts))
    data["tax_unit"][0]["health_savings_account_ald"] = amount
    _, people = complete(data)
    assert people["1"]["health_savings_account_deposits"] == saved
    assert people["1"]["high_deductible_plan"] == bool(saved)


@pytest.mark.parametrize("code, kind", [(105, "observed"), (0, "assumed")])
def test_a_tipped_job(code, kind):
    data = rows(person(**WAGES, tip_income=700, treasury_tipped_occupation_code=code))
    h, people = complete(data)
    assert h.facts["person", ("1",), "tipped_occupation"].kind == kind
    if code:
        assert people["1"]["tipped_occupation"] == "cook in a restaurant"


def test_floors_name_every_question():
    assumed = load_assumptions(ASSUMPTIONS, production=True)
    names = {question.name for question in script.ANSWERS}
    assert assumed["floors"].keys() == names
    assert all(0 < n <= 120 for n in assumed["floors"].values())
    assert script.scaled({"snap": 30, "tanf": 9, "ssi": 0}, 60) == {
        "snap": 15,
        "tanf": 5,
        "ssi": 0,
    }


def test_every_state_has_real_shares():
    from policybench.household_facts_v2 import STATES

    real = load_assumptions(ASSUMPTIONS, production=True)
    tables = [v for v in real.values() if isinstance(v, dict) and "WY" in v]
    assert len(tables) == 9
    for table in tables:
        assert table.keys() == set(STATES)
    for key, brackets in real["brackets"].items():
        assert all(low <= high for low, high in brackets)
        for row in real[key].values():
            for shares in row.values() if isinstance(row, dict) else [row]:
                assert len(shares) == len(brackets)
                assert sum(shares) == pytest.approx(1, abs=0.001)
    for state in ("CO", "HI", "TX", "VT"):
        data = rows()
        data["household"].update(
            {
                "CO": {},
                "HI": dict(state_fips=15, county_fips="15003", place_fips=""),
                "TX": dict(state_fips=48, county_fips="48453", place_fips=""),
                "VT": dict(state_fips=50, county_fips="50023", place_fips=""),
            }[state]
        )
        tables = {k: A[k] for k in ("state_income_tax", "medicare_part_b_premium")}
        for seed in range(5):
            assert record(data, real | tables, random.Random(seed)).state == state


@pytest.mark.parametrize(
    "benefit,young,old,low,high",
    [
        ("tanf", 0, 17, 0, 12984),
        ("chip", 0, 18, 28132, 86560),
        ("head_start", 3, 5, 0, 28132),
        ("reduced_price_school_meals", 5, 18, 28132, 40034),
    ],
)
def test_rare_bounds(benefit, young, old, low, high):
    def fits(age, pay, **plan):
        adult = person(employment_income=99999, employment_income_before_lsr=pay)
        return benefit in script.possible(rows(adult, person(2, age=age, **plan)))

    assert fits(young, low)
    assert fits(old, high - 1)
    assert not fits(young - 1, low)
    assert not fits(old + 1, low)
    assert not fits(old, high)
    if low:
        assert not fits(young, low - 1)
    if benefit == "chip":
        for plan in ("NOW_GRP", "NOW_OWNGRP", "NOW_DIR", "NOW_MRK"):
            assert not fits(young, low, **{plan: 1})


@pytest.mark.parametrize(
    "facts, pay, fits",
    [
        (dict(age=65), 11999, True),
        (dict(age=65), 12000, False),
        (dict(age=64), 0, False),
        (dict(age=9, meets_ssi_disability_criteria=True), 0, True),
        (dict(age=30, is_blind=True), 0, True),
        (dict(age=30, SSI_VAL=9000), 0, True),
        (dict(age=30, social_security_disability=9000), 0, True),
        (dict(age=30, social_security_disability=9000), 9000, False),
    ],
)
def test_rare_ssi(facts, pay, fits):
    # What the others in the home have doesn't count for this first look.
    rich = person(employment_income=99999, employment_income_before_lsr=99999)
    one = person(2, employment_income=pay, employment_income_before_lsr=pay, **facts)
    assert ("ssi" in script.possible(rows(rich, one))) == fits


def test_rare_income():
    amounts = {f.name for f in FACTS if f.entity == "person" and f.kind == "money"}
    assert amounts.issuperset(INCOME)
    adult = person(employment_income=28000, rental_income=-500, NOW_DIR=1)
    child = person(2, age=5, child_support_received=132)
    assert script.possible(rows(adult, child)) == {"chip", "reduced_price_school_meals"}


def test_rare_choice():
    pool = {
        i: {"state": "CO" if i < 10 else "TX", "a": i % 2, "b": i % 3}
        for i in range(20)
    }
    picked = choose(pool, {"a": 3, "b": 4}, 6, 2, random.Random(8))
    assert picked == [19, 14, 17, 16, 9, 13]
    extra = {17, 18, 19}
    pool[19]["chip"] = True
    for seed in range(10):
        rng = random.Random(seed)
        assert extra.isdisjoint(choose(pool, {"a": 2}, 6, 2, rng, extra))
        picked = choose(pool, {"chip": 1, "b": 2}, 6, 2, rng, extra)
        assert len(set(picked)) == 6 and extra.intersection(picked) == {19}


def test_rare_real_floors():
    from time import monotonic

    real = load_assumptions()
    floors = real["floors"]
    shares = {
        "payroll_tax": 77,
        "federal_income_tax": 71,
        "state_income_tax": 58,
        "medicare": 24,
        "medicaid": 23,
        "snap": 21,
        "federal_refundable_credits": 18,
        "self_employment_tax": 17,
        "state_refundable_credits": 14,
        "free_school_meals": 9,
        "local_income_tax": 7,
        "premium_tax_credit": 6,
        "ssi": 6,
        "wic": 5,
        "early_head_start": 4,
    }
    rng = random.Random(42)
    pool = {i: {"state": i % 50} for i in range(600)}
    for q, share in shares.items():
        for i in rng.sample(range(600), share * 6):
            pool[i][q] = True
    for q in script.RARE:
        for _ in range(2 * floors[q]):
            pool[len(pool)] = {"state": rng.randrange(50), q: True}
    extra = set(pool) - set(range(600))
    for i in sorted(extra):
        for q, share in shares.items():
            if rng.randrange(100) < share:
                pool[i][q] = True
    start = monotonic()
    picked = choose(pool, floors, 120, real["states"], rng, extra)
    assert monotonic() - start < 10
    assert len(set(picked)) == 120
    assert len({pool[i]["state"] for i in picked}) >= 25
    for q, n in floors.items():
        assert sum(q in pool[i] for i in picked) >= n
    # With enough plain homes for each floor, nobody needs an extra one.
    for q in script.RARE:
        for i in rng.sample(range(600), floors[q]):
            pool[i][q] = True
    assert extra.isdisjoint(choose(pool, floors, 120, real["states"], rng, extra))


def test_rare_phases(tmp_path, monkeypatch):
    homes = [
        rows(
            person(age=35 if i <= 3 else 8, employment_income=22000 if i >= 8 else 0),
            i=i,
        )
        for i in range(1, 13)
    ]
    plant(monkeypatch, homes)
    monkeypatch.setattr(script.secrets, "randbits", lambda bits: 5)
    tried = []

    def attempt(home, assumed, seed):
        i = home["household"]["household_id"]
        tried.append((seed, i))
        if i == 4:
            return {"id": str(i), "left_out": "check"}
        return {
            "id": str(i),
            "home": {"state": "CO"},
            "text": str(i),
            "nameless": str(i),
            "answers": {},
            "left_out": None,
            "nonzero": [] if i in (2, 3, 5) else ["chip" if i >= 8 else "tanf"],
        }

    monkeypatch.setattr(script, "attempt", attempt)
    assumed = A | {"floors": {"tanf": 1, "chip": 1}, "states": 1}
    whole = tmp_path / "whole"
    script.draw(arguments(whole), assumed)
    assert [i for seed, i in tried if seed == 1] == [1, 2, 4, 5, 6, 8, 9]
    done = json.loads((whole / script.WORK / script.DONE).read_text())
    for label, key in zip(script.SETS, keys(whole), strict=True):
        counts = done["phases"][label]
        assert counts == {
            "tried": 2,
            "pool": 2,
            "extra_tried": 5 if label == "public" else 6,
            "extra_pool": 4 if label == "public" else 5,
        }
        assert counts.items() <= key["manifest"].items()
        assert key["manifest"]["left_out"]["check"] == 1
        picked = {"tanf": 0, "chip": 1} if label == "public" else {"tanf": 1, "chip": 1}
        assert key["manifest"]["extra_nonzero"] == picked
        assert key["manifest"]["extra_picked"] == sum(picked.values())
        log = (whole / script.WORK / f"{label}.jsonl").read_text().splitlines()
        assert len(log) == 1 + counts["tried"] + counts["extra_tried"]

    def stop(home, assumed, seed):
        if seed == 1 and home["household"]["household_id"] == 9:
            raise KeyboardInterrupt
        return attempt(home, assumed, seed)

    for size in (2, 5):
        args = arguments(tmp_path / str(size))
        monkeypatch.setattr(script, "attempt", stop)
        with pytest.raises(KeyboardInterrupt):
            script.draw(args, assumed)
        monkeypatch.setattr(script, "attempt", attempt)
        args.pool = size
        script.draw(args, assumed)
        if size == 5:
            whole = tmp_path / "larger"
            script.draw(arguments(whole, pool=size), assumed)
        assert keys(args.output) == keys(whole)


def test_rare_full_pool(tmp_path, monkeypatch):
    plant(monkeypatch, [rows(person(age=30 + i), i=i) for i in range(1, 7)])
    monkeypatch.setattr(script, "possible", pytest.fail)
    script.draw(arguments(tmp_path), A | {"floors": {"tanf": 1}, "states": 1})
    for key in keys(tmp_path):
        assert key["manifest"]["extra_tried"] == key["manifest"]["extra_pool"] == 0


def test_rare_overlapping_extras():
    pool = {i: {"state": "CO"} for i in range(6)}
    pool[4]["chip"] = True
    pool[5].update(chip=True, tanf=True)
    for seed in range(10):
        picked = choose(pool, {"chip": 1, "tanf": 1}, 3, 1, random.Random(seed), {4, 5})
        assert set(picked) & {4, 5} == {5}


def test_rare_extras_that_only_a_swap_spares():
    """Q covers b and c once it stands for E. Only then can P stand for D. One pass
    left D in at three of these orders."""
    hits = {"D": "gab", "E": "hc", "X": "ghz", "Y": "z", "Z": "z", "P": "a", "Q": "bc"}
    pool = {i: {"state": "CO"} | dict.fromkeys(q, True) for i, q in hits.items()}
    floors = dict.fromkeys("ghabcz", 1)
    for seed in range(200):
        picked = choose(pool, floors, 3, 0, random.Random(seed), set("DEXYZ"))
        assert set(picked) != {"D", "Q", "X"}


SECRET = 987654321987654321


@pytest.fixture
def prior(tmp_path, monkeypatch):
    homes = [rows(person(age=30 + i), i=i) for i in range(1, 10)]
    plant(monkeypatch, homes)
    stream = script.households

    def shuffled(path, year, excluded, rng, zips):
        available = list(stream(path, year, excluded, rng, zips))
        rng.shuffle(available)
        return available

    monkeypatch.setattr(script, "households", shuffled)
    monkeypatch.setattr(script, "load_assumptions", lambda *a, **kw: ANY)
    monkeypatch.setattr(script.secrets, "randbits", lambda bits: SECRET)
    old = tmp_path / "old"
    script.draw(arguments(old, pool=3), ANY)
    monkeypatch.setattr(script.secrets, "randbits", pytest.fail)
    return old


def again_args(old, output):
    inputs = arguments(old.parent / "inputs")
    args = [str(INVENTED), str(output), "--again", str(old)]
    args += ["--year", "2026", "--pool", "3", "--public-seed", "1"]
    args += ["--public-size", "2", "--secret-size", "2"]
    args += ["--exclude", str(inputs.exclude), "--zcta", str(inputs.zcta)]
    return args + ["--assumptions", str(INVENTED)]


def files(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def log_rows(root, label):
    path = root / script.WORK / f"{label}.jsonl"
    return list(map(json.loads, path.read_text().splitlines()))


def test_again(prior, tmp_path, capsys):
    for output in (tmp_path / "second", tmp_path / "third"):
        before = files(prior)
        script.main(again_args(prior, output))
        assert files(prior) == before
        said = capsys.readouterr()
        assert json.loads(said.out) == {"public": 2, "secret": 2}
        assert not said.err
        public = b"".join(files(output / "public").values())
        secret_hash = script.digest(prior / "secret/key.json")
        for hidden in (str(SECRET), secret_hash):
            assert hidden.encode() not in public
            assert hidden not in said.out
            assert hidden not in json.dumps(log_rows(output, "public")[0])
        for label, old, new in zip(script.SETS, keys(prior), keys(output), strict=True):
            expected = script.digest(prior / label / "key.json")
            assert log_rows(output, label)[0]["repeats"] == expected
            assert new["manifest"].pop("repeats") == expected
            if prior.name == "old":
                assert {"repeats", "again"}.isdisjoint(log_rows(prior, label)[0])
                assert "repeats" not in old["manifest"]
            old["manifest"].pop("repeats", None)
            assert new == old
            assert (output / label / "homes.json").read_bytes() == before[
                Path(label, "homes.json")
            ]
        prior = output


def test_again_changed_answers(prior, tmp_path, monkeypatch):
    output = tmp_path / "new"
    original = script.key
    picked = {home["id"] for home in keys(prior)[0]["homes"]}
    refused = min(picked)
    move = SimpleNamespace(trial=SimpleNamespace(name="block_geoid"))
    monkeypatch.setattr(
        script, "unsaid", lambda h, first: [move] if h.id == refused else []
    )

    def changed(h, first):
        return dict.fromkeys(original(h, first), 2 if int(h.id) % 2 else 3)

    monkeypatch.setattr(script, "key", changed)
    script.draw(arguments(output, again=prior, pool=3), ANY)
    now = {home["id"] for home in keys(output)[0]["homes"]}
    assert now != picked
    assert refused not in now
    old = log_rows(prior, "public")[1:]
    new = log_rows(output, "public")[1:]
    assert any(r["id"] == refused and r["left_out"] == "unsaid input" for r in new)
    # Public picks get no random number in the secret draw, so its order can change.
    for before, after in zip(old, new, strict=False):
        assert before["id"] == after["id"]
    for label in script.SETS:
        for row in log_rows(output, label)[1:]:
            if not row["left_out"]:
                assert set(row["answers"].values()) == {2 if int(row["id"]) % 2 else 3}


@pytest.mark.parametrize("label", script.SETS)
@pytest.mark.parametrize(
    "field",
    [
        "public_seed",
        "null_seed",
        "size",
        "national_sha256",
        "zcta_sha256",
        "exclude_sha256",
        "source_year",
        "floors",
        "states",
        "pool",
    ],
)
def test_again_mismatch(prior, tmp_path, monkeypatch, capsys, field, label):
    planted = SECRET + 1
    if field == "size":
        path = prior / script.WORK / script.DONE
        data = json.loads(path.read_text())
        data[label] = planted
    else:
        path = prior / label / "key.json"
        data = json.loads(path.read_text())
        if field == "public_seed" and label == "public":
            field = "seed"
        if field == "null_seed":
            data["manifest"]["seed"] = None
        else:
            data["manifest"][field] = planted
    path.write_text(json.dumps(data))
    before = files(prior)
    output = tmp_path / "new"
    monkeypatch.setattr(script, "attempt", pytest.fail)
    with pytest.raises(SystemExit) as caught:
        script.main(again_args(prior, output))
    assert files(prior) == before
    errors = (output / script.WORK / "errors.txt").read_text()
    assert "The earlier draw had other settings" in errors
    for number in (SECRET, planted):
        assert str(number) not in errors
    said = str(caught.value) + "".join(capsys.readouterr())
    assert str(SECRET) not in said and str(planted) not in said


@pytest.mark.parametrize("field", ["versions", "code_sha256", "assumptions_sha256"])
def test_again_allowed(prior, tmp_path, field):
    for label in script.SETS:
        path = prior / label / "key.json"
        data = json.loads(path.read_text())
        data["manifest"][field] = "different"
        path.write_text(json.dumps(data))
    script.draw(arguments(tmp_path / "new", again=prior, pool=4), ANY)


def test_again_folder(prior, tmp_path, capsys):
    link = tmp_path / "link"
    link.symlink_to(prior, target_is_directory=True)
    for output in (prior, prior / "new", link / "new"):
        with pytest.raises(SystemExit):
            script.main(again_args(prior, output))
        assert "outside the earlier draw" in capsys.readouterr().err
    (prior / script.WORK / script.DONE).unlink()
    with pytest.raises(SystemExit):
        script.main(again_args(prior, tmp_path / "new"))
    assert "must be finished" in capsys.readouterr().err


def test_again_resume(prior, tmp_path, monkeypatch):
    args = arguments(tmp_path / "new", again=prior, pool=3)
    attempt = script.attempt

    def stop(home, assumed, seed):
        if seed == SECRET:
            raise KeyboardInterrupt
        return attempt(home, assumed, seed)

    monkeypatch.setattr(script, "attempt", stop)
    with pytest.raises(KeyboardInterrupt):
        script.draw(args, ANY)
    monkeypatch.setattr(script, "attempt", attempt)
    other = tmp_path / "copy"
    for path, content in files(prior).items():
        (other / path).parent.mkdir(parents=True, exist_ok=True)
        (other / path).write_bytes(content)
    for folder in (None, other):
        args.again = folder
        with pytest.raises(ValueError, match="The earlier start had other settings"):
            script.draw(args, ANY)
    args.again = prior
    script.draw(args, ANY)
    assert [k["homes"] for k in keys(args.output)] == [k["homes"] for k in keys(prior)]


def test_by_state(tmp_path, monkeypatch):
    homes = [rows(person(age=30 + i), i=i) for i in range(1, 10)]
    del homes[0]["household"]["state_fips"]
    homes[1]["household"].update(state_fips=48, county_fips="48453", place_fips="")
    met, duplicate, unknown = [rows(i=i) for i in (10, 11, 12)]
    met["person"][0]["PERIDNUM"] = homes[2]["person"][0]["PERIDNUM"]
    unknown["household"]["state_fips"] = 72
    homes[3:3] = [met, duplicate, unknown]
    plant(monkeypatch, homes)
    monkeypatch.setattr(script, "text", lambda h, n: "3" if h.id == "11" else h.id)
    attempt = script.attempt

    def rare(home, assumed, seed):
        row = attempt(home, assumed, seed)
        row["nonzero"] = ["tanf"] if int(row["id"]) >= 4 else []
        return row

    monkeypatch.setattr(script, "attempt", rare)
    monkeypatch.setattr(script, "possible", lambda home: {"tanf"})
    script.draw(arguments(tmp_path), A | {"floors": {"tanf": 1}})
    log = log_rows(tmp_path, "public")[1:]
    assert [row["state"] for row in log] == [None, "TX", "CO", "CO", None, "CO", "CO"]
    assert log[0]["left_out"] and log[4]["left_out"]
    public, secret = keys(tmp_path)
    rejected = public["manifest"]["left_out"]
    assert rejected["same survey home"] == rejected["duplicate text"] == 1
    counts = public["manifest"]["by_state"]
    assert list(counts) == ["CO", "TX", "unknown"]
    assert counts == {
        "CO": {"tried": 5, "passed": 3},
        "TX": {"tried": 1, "passed": 1},
        "unknown": {"tried": 2, "passed": 0},
    }
    for key in (public, secret):
        m = key["manifest"]
        states = m["by_state"].values()
        assert sum(s["tried"] for s in states) == m["tried"] + m["extra_tried"]
        assert sum(s["passed"] for s in states) == m["pool"] + m["extra_pool"]


def test_again_capitals(prior, capsys):
    upper = prior.with_name(prior.name.upper())
    if not upper.exists():
        pytest.skip("case-sensitive filesystem")
    with pytest.raises(SystemExit):
        script.main(again_args(prior, upper / "new"))
    assert "outside the earlier draw" in capsys.readouterr().err
