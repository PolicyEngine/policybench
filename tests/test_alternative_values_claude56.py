"""The engine's values for the other readings behind this release's drops.

The engine here is a MOCK of the two things about the real one that a reading has to
allow for: an input given for one person gives the others the variable's default,
and a changed parameter stays in the system it was changed in.
"""

from __future__ import annotations

import copy
import dataclasses
import importlib.util
import json
import sys
from argparse import Namespace
from pathlib import Path

import pytest

from policybench.release_facts import ReleaseFactsError, load_release_facts

ROOT = Path(__file__).resolve().parents[1]
REAL = load_release_facts(ROOT / "docs/claude56/release.json")
AUDIT = ROOT / "reference_audit" / REAL.audit_dir
PATH = AUDIT / "scripts/alternative_values.py"


def load():
    spec = importlib.util.spec_from_file_location("claude56_alternative_values", PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


values = load()
Refusal = values.Refusal
RATE = "gov.mock.rate[1].threshold"


class Household:
    """A simulation of the MOCK engine. Tax is a tenth of all wages plus the system's
    parameter. A person's group is CHILD under 5 and ADULT otherwise, unless given."""

    def __init__(self, system, situation):
        self.system, self.situation = system, situation
        self.people = situation["people"]

    def held(self, variable, when, default, formula):
        key = str(when)
        given = [key in p.get(variable, {}) for p in self.people.values()]
        if any(given):
            # The engine's own rule: whoever is left out gets the default.
            return [p.get(variable, {}).get(key, default) for p in self.people.values()]
        return [formula(p) for p in self.people.values()]

    def calculate(self, variable, when, decode_enums=False):
        self.system.ran.append((variable, self.system.parameters[RATE]))
        if variable == "wages":
            return self.held("wages", when, 0.0, lambda p: 0.0)
        if variable == "group":
            return self.held(
                "group",
                when,
                "NONE",
                lambda p: "CHILD" if p["age"]["2026"] < 5 else "ADULT",
            )
        if variable == "deaf_input":
            return [0.0 for _ in self.people]
        assert variable == "tax"
        children = sum(g == "CHILD" for g in self.calculate("group", "2026-01"))
        wages = sum(self.calculate("wages", 2026))
        return wages / 10 + self.system.parameters[RATE] - 5 * children


class Mock:
    """What compute() needs of the engine."""

    def __init__(self):
        self.systems = []
        year = {"2026": 1_000.0}
        self.situation = {
            "people": {
                "head": {"age": {"2026": 40}, "wages": year},
                "child": {"age": {"2026": 2}, "wages": {"2026": 0.0}},
            },
            "tax_units": {"tax_unit": {"members": ["head", "child"]}},
        }

    def system(self):
        made = Namespace(parameters={RATE: 100.0}, ran=[])
        self.systems.append(made)
        return made

    def household(self, scenario_id):
        return scenario_id, copy.deepcopy(self.situation)

    def simulate(self, system, situation):
        return Household(system, situation)

    def value(self, sim, scenario, variable):
        return float(sim.calculate(variable, 2026))

    def parameter(self, system, name, month):
        return system.parameters[name]

    def set_parameter(self, system, name, value):
        system.parameters[name] = float(value)


def reading(household="scenario_900", inputs=(), parameters=(), **more):
    return {
        "scenario_id": household,
        "mechanism": "mock",
        "reading": "other",
        "outputs": ["tax"],
        "inputs": list(inputs),
        "parameters": list(parameters),
        **more,
    }


def given(of, variable, value, period="year"):
    return {"of": of, "variable": variable, "value": value, "period": period}


MOVE = {"name": RATE, "was": 100.0, "value": 90.0}


@pytest.fixture
def engine():
    return Mock()


def test_an_input_changes_only_its_own_run(engine):
    rows, problems = values.compute(
        [reading(inputs=[given("head", "wages", 3_000.0)])], engine
    )
    assert problems == []
    (row,) = rows
    assert (row["unchanged"], row["other"]) == (195.0, 395.0)
    assert engine.situation["people"]["head"]["wages"] == {"2026": 1_000.0}


def test_a_person_the_reading_leaves_out_must_keep_their_own_value(engine):
    """The child's group comes from her age. Given for the head alone, the engine
    drops hers to the default, and her credit goes with it."""
    alone = [given("head", "group", "ADULT", "month")]
    rows, problems = values.compute([reading(inputs=alone)], engine)
    assert rows == [] and len(problems) == 12
    assert (
        "changes child's for 2026-01 from 'CHILD' to the default 'NONE'"
        in (problems[0])
    )
    assert "list child's own value in the reading too" in problems[0]
    both = [*alone, given("child", "group", "CHILD", "month")]
    rows, problems = values.compute([reading(inputs=both)], engine)
    assert problems == [] and rows[0]["other"] == rows[0]["unchanged"]


def test_an_input_the_engine_ignores_is_refused(engine):
    rows, problems = values.compute(
        [reading(inputs=[given("head", "deaf_input", 7.0)])], engine
    )
    assert rows == [] and "was given as 7.0, and the engine holds 0.0" in problems[0]


def test_a_parameter_change_reaches_no_other_reading(engine):
    """Listed first, it still runs last, and each one gets an engine of its own."""
    order = [
        reading("scenario_901", parameters=[MOVE]),
        reading("scenario_902", inputs=[given("head", "wages", 2_000.0)]),
        reading("scenario_903", parameters=[{**MOVE, "value": 80.0}]),
        reading("scenario_904", inputs=[given("head", "wages", 0.0)]),
    ]
    rows, problems = values.compute(order, engine)
    assert problems == []
    assert {r["scenario_id"][-3:]: (r["unchanged"], r["other"]) for r in rows} == {
        "901": (195.0, 185.0),
        "902": (195.0, 295.0),
        "903": (195.0, 175.0),
        "904": (195.0, 95.0),
    }
    held = [{rate for _, rate in system.ran} for system in engine.systems]
    assert held == [{100.0}, {100.0, 90.0}, {100.0, 80.0}]


@pytest.mark.parametrize("fault", ["another value", "did not take"])
def test_a_parameter_that_is_not_as_the_reading_says_is_refused(engine, fault):
    change = {**MOVE, "was": 99.0} if fault == "another value" else MOVE
    if fault == "did not take":
        engine.set_parameter = lambda *_: None
    rows, problems = values.compute([reading(parameters=[change])], engine)
    step = "was" if fault == "another value" else "value"
    assert rows == []
    assert f"{RATE} is [100.0] over 2026" in problems[0] and f"({step})" in problems[0]


def test_a_unit_the_household_lacks_is_refused(engine):
    with pytest.raises(Refusal, match="no single 'spouse'; it has"):
        values.compute([reading(inputs=[given("spouse", "wages", 1.0)])], engine)


def test_every_month_of_a_monthly_input_is_set(engine):
    situation = values.with_inputs(
        engine.situation, [given("child", "group", "NONE", "month")]
    )
    group = situation["people"]["child"]["group"]
    assert len(group) == 12 and set(group.values()) == {"NONE"}
    assert "group" not in engine.situation["people"]["child"]


def test_a_value_off_the_key_is_named():
    k = ("scenario_900", "tax")
    row = {"scenario_id": k[0], "variable": k[1], "unchanged": 195.0201}
    assert values.key_problems([row], {k: 195.02}) == []
    assert "the key is 195.01" in values.key_problems([row], {k: 195.01})[0]


# --- readings.json -----------------------------------------------------------

SCORED = {("scenario_900", "tax"), ("scenario_900", "credit")}


def held(*readings, **more):
    doc = {"schema_version": 1, "rehearsal": True, "note": "MOCK"}
    return {**doc, "readings": list(readings), **more}


def test_whole_readings_pass():
    one = reading(inputs=[given("head", "wages", 1.0)], outputs=["tax", "credit"])
    assert values.reading_problems(held(one), SCORED) == []
    other = reading(inputs=[given("head", "group", "NONE", "month")])
    assert values.reading_problems(held(other), SCORED) == []


@pytest.mark.parametrize(
    "doc, message",
    [
        (held(extra=1), "must hold exactly"),
        (held(reading(more=1)), "reading 0 must hold exactly"),
        (held(reading()), "changes something"),
        (held(reading(parameters=[MOVE], outputs=[])), "names its outputs"),
        (held(reading(parameters=[MOVE], mechanism=" ")), "needs its mechanism"),
        (
            held(reading(parameters=[MOVE]), reading(parameters=[MOVE])),
            "in more than one reading",
        ),
        (held(reading("scenario_901", parameters=[MOVE])), "not an output the key"),
        (held(reading(parameters=[{**MOVE, "value": 100.0}])), "and changes"),
        (held(reading(parameters=[{"name": RATE}])), "a parameter holds"),
        (held(reading(inputs=[given("head", "wages", None)])), "an input holds"),
        (held(reading(inputs=[given("head", "wages", 1.0, "week")])), "year or month"),
        (
            held(reading(inputs=[given("head", "wages", x) for x in (1.0, 2.0)])),
            "given twice",
        ),
    ],
)
def test_faulty_readings_are_refused(doc, message):
    assert message in " ".join(values.reading_problems(doc, SCORED))


# --- The script itself, up to the engine -------------------------------------


@pytest.fixture
def ready(monkeypatch, tmp_path):
    """main() with the engine's versions, its households and its run replaced."""
    state = Namespace(
        out=tmp_path / "evidence/alternative_values.json",
        versions={
            "policyengine-us": REAL.engine_version,
            "policyengine-core": REAL.core_version,
        },
        off=0.0,
    )
    base = values.builder.load_base()
    key = base.reference.values()
    dropped = {values.builder.key_of(r) for r in base.exclusions["exclusions"]}
    state.key = next(k for k, v in key.items() if k not in dropped and v > 100)
    state.held = held(reading(state.key[0], parameters=[MOVE], outputs=[state.key[1]]))

    def compute(readings, engine):
        state.ran = readings
        value = key[state.key]
        row = {"scenario_id": state.key[0], "variable": state.key[1]}
        row |= {"mechanism": "mock", "reading": "other"}
        return [{**row, "unchanged": value + state.off, "other": value + 50}], []

    monkeypatch.setattr(values, "installed_versions", lambda: state.versions)
    monkeypatch.setattr(values, "Engine", lambda base: None)
    monkeypatch.setattr(values, "compute", compute)
    monkeypatch.setattr(values.drops, "read_input", lambda name: (state.held, "a" * 64))
    state.run = lambda: values.main(["--out", str(state.out)])
    return state


def test_the_file_names_what_made_it(ready):
    ready.run()
    written = json.loads(ready.out.read_text())
    assert written["engine"] == REAL.engine
    assert written["core"] == f"policyengine-core {REAL.core_version}"
    assert written["rehearsal"] is REAL.rehearsal
    assert written["generator_sha256"] == values.builder.sha256(PATH)
    assert written["builder_sha256"] == values.builder.sha256(
        PATH.with_name("build_references_upgrade.py")
    )
    assert written["checked_reform_sha256"] == values.builder.sha256(
        AUDIT / "fixes/checked_reform.py"
    )
    assert written["readings_sha256"] == "a" * 64
    pins = written["fix_modules"]
    assert pins == values.builder.fix_module_pins(
        values.builder.load_base().meta, values.builder.FIXES
    )
    added = [f"{name}.py" for name in values.builder.ADDED_CONVENTIONS]
    assert [entry["module"] for entry in pins][len(pins) - len(added) :] == added
    assert written["base_key_sha256"] == values.drops.base_key_sha256()
    assert written["base_commit"] == REAL.base_commit
    assert set(written["values"][0]) == set(values.drops.VALUE_FIELDS)
    assert str(Path.home()) not in ready.out.read_text()
    with pytest.raises(Refusal, match="exists; remove it to run"):
        ready.run()


@pytest.mark.parametrize("name", ["policyengine-us", "policyengine-core"])
def test_another_installed_engine_or_core_is_refused(ready, name):
    ready.versions[name] = "1.0.0"
    with pytest.raises(Refusal, match=name):
        ready.run()
    assert not ready.out.exists()


def test_an_engine_that_misses_the_key_writes_nothing(ready):
    ready.off = 0.02
    with pytest.raises(Refusal, match="no value is written:.*\n.*with nothing changed"):
        ready.run()
    assert not ready.out.exists()


def test_stand_in_readings_never_run_for_a_release(ready, monkeypatch):
    facts = dataclasses.replace(REAL, rehearsal=False)
    monkeypatch.setattr(values.builder, "FACTS", facts)
    ready.held["note"] = "STAND-IN: made up"
    with pytest.raises(ReleaseFactsError, match="^readings.json: 1 place still holds"):
        ready.run()
    assert not ready.out.exists()


def test_a_dropped_answer_needs_no_reading(ready):
    base = values.builder.load_base()
    record = base.exclusions["exclusions"][0]
    ready.held["readings"][0].update(
        scenario_id=record["scenario_id"], outputs=[record["variable"]]
    )
    with pytest.raises(Refusal, match="is not an output the key scores"):
        ready.run()
