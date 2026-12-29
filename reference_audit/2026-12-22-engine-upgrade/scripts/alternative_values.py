"""Write evidence/alternative_values.json: what the engine gives for the other
reading of each answer the release drops at an engine value.

readings.json says what each reading changes: the household, and the inputs or the
parameter. This runs every reading on the installed engine, under the conventions
and households build_references_upgrade.py uses, and writes the target output's
value with nothing changed and with the reading's change. board_exclusions.py then
holds drops.json to that file.

One reading in readings.json:

  scenario_id, mechanism, reading   as in the drops.json entry it stands behind
  outputs      the household's outputs it gives a value for
  inputs       [{"of", "variable", "value", "period"}]. "of" is a person's name,
               tax_unit, spm_unit, household or another unit of the household.
               "period" is year, or month to give each month the value.
  parameters   [{"name", "was", "value"}], for a change of law. "was" is what the
               engine holds all year, and "value" replaces it for the year.

Two things about the engine that a reading has to allow for:

- An input given for one person gives everyone else in the household that
  variable's default, in place of what their own facts say. A reading that would
  change someone else this way is refused, and the message gives the value to list
  for them too.
- A changed parameter stays in the engine for every later run. Readings that change
  one run last, each on an engine built for it.

Nothing is written unless every reading ran, each change took, and the engine gives
the key's own value to the cent with nothing changed.

Run from the checkout root under the release's engine:

  PYTHONPATH=<checkout> <venv with that engine>/bin/python \\
    alternative_values.py [--out <json>]
"""

from __future__ import annotations

import argparse
import copy
import datetime
import gc
import importlib.metadata
import importlib.util
import io
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent
CHECKED_REFORM = AUDIT / "fixes/checked_reform.py"


def load_builder():
    """The builder, whose reform checks the parameter tree (checked_reform.py)."""
    path = HERE / "build_references_upgrade.py"
    spec = importlib.util.spec_from_file_location("checked_reform", CHECKED_REFORM)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.load_builder("references_for_values", path)


builder = load_builder()
# As it was when the builder was loaded: an engine run takes minutes.
CHECKED_REFORM_SHA256 = builder.sha256(CHECKED_REFORM)
drops = builder.drops
Refusal = builder.Refusal
YEAR = builder.YEAR
MONTHS = [f"{YEAR}-{month:02d}" for month in range(1, 13)]

FILE_KEYS = {"schema_version", "rehearsal", "note", "readings"}
READING_KEYS = {
    "scenario_id",
    "mechanism",
    "reading",
    "outputs",
    "inputs",
    "parameters",
}
INPUT_KEYS = {"of", "variable", "value", "period"}
PARAMETER_KEYS = {"name", "was", "value"}


def is_value(value) -> bool:
    return isinstance(value, (bool, str)) or drops.is_number(value)


def reading_problems(held: dict, scored: set) -> list[str]:
    """Whether readings.json is whole. ``scored`` is every output the key scores."""
    if set(held) != FILE_KEYS or not isinstance(held["readings"], list):
        return [f"readings.json must hold exactly {sorted(FILE_KEYS)}"]
    problems, seen = [], set()
    for number, reading in enumerate(held["readings"]):
        if set(reading) != READING_KEYS:
            problems.append(
                f"reading {number} must hold exactly {sorted(READING_KEYS)}"
            )
            continue
        household = reading["scenario_id"]
        name = f"{household} {reading['mechanism']}|{reading['reading']}"
        if not all(drops.is_text(reading[f]) for f in ("mechanism", "reading")):
            problems.append(f"{name}: a reading needs its mechanism and its reading")
        if not (reading["inputs"] or reading["parameters"]) or not reading["outputs"]:
            problems.append(
                f"{name}: a reading changes something and names its outputs"
            )
        for variable in reading["outputs"]:
            k = household, variable
            if k in seen:
                problems.append(f"{k} is in more than one reading")
            if k not in scored:
                problems.append(f"{k} is not an output the key scores")
            seen.add(k)
        for item in reading["inputs"]:
            if (
                set(item) != INPUT_KEYS
                or item["period"] not in ("year", "month")
                or not is_value(item["value"])
            ):
                problems.append(
                    f"{name}: an input holds {sorted(INPUT_KEYS)}, its period is year "
                    f"or month, and its value a number, true, false or a name: {item}"
                )
        changed = [(i.get("of"), i.get("variable")) for i in reading["inputs"]]
        if len(set(changed)) != len(changed):
            problems.append(f"{name}: an input is given twice")
        for item in reading["parameters"]:
            if set(item) != PARAMETER_KEYS or item["was"] == item["value"]:
                problems.append(
                    f"{name}: a parameter holds {sorted(PARAMETER_KEYS)}, and changes"
                )
    return problems


# --- One household -----------------------------------------------------------


def entity_of(situation: dict, unit: str) -> str:
    """The household's group ("people", "tax_units" and so on) that has the unit."""
    found = [entity for entity, units in situation.items() if unit in units]
    if len(found) != 1:
        names = sorted(name for units in situation.values() for name in units)
        raise Refusal(f"the household has no single {unit!r}; it has {names}")
    return found[0]


def with_inputs(situation: dict, inputs: list[dict]) -> dict:
    """A copy of the household with a reading's inputs in place."""
    changed = copy.deepcopy(situation)
    for item in inputs:
        when = MONTHS if item["period"] == "month" else [str(YEAR)]
        unit = changed[entity_of(changed, item["of"])][item["of"]]
        unit[item["variable"]] = dict.fromkeys(when, item["value"])
    return changed


def periods(item: dict) -> list:
    return MONTHS if item["period"] == "month" else [YEAR]


def changed_variables(sim, inputs: list[dict]) -> dict:
    """What everyone in the household holds of each variable a reading changes."""
    return {
        (item["variable"], when): list(
            sim.calculate(item["variable"], when, decode_enums=True)
        )
        for item in inputs
        for when in periods(item)
    }


def took(given, found) -> bool:
    """Whether the engine holds the value given, in its own number format."""
    if isinstance(given, (bool, str)):
        return found == given
    return abs(float(found) - given) <= max(drops.CENT, 1e-6 * abs(given))


def input_problems(
    situation: dict, inputs: list[dict], before: dict, after: dict
) -> list[str]:
    """Each input that did not take, and each other person or unit it changed."""
    problems = []
    for item in inputs:
        variable = item["variable"]
        units = situation[entity_of(situation, item["of"])]
        given = {i["of"] for i in inputs if i["variable"] == variable}
        for when in periods(item):
            was, now = before[variable, when], after[variable, when]
            for index, unit in enumerate(units):
                if unit == item["of"]:
                    if not took(item["value"], now[index]):
                        problems.append(
                            f"{variable} of {unit} for {when} was given as "
                            f"{item['value']!r}, and the engine holds {now[index]!r}"
                        )
                elif unit not in given and now[index] != was[index]:
                    problems.append(
                        f"giving {variable} for {item['of']} changes {unit}'s for "
                        f"{when} from {was[index]!r} to the default {now[index]!r}: "
                        f"list {unit}'s own value in the reading too"
                    )
    return problems


# --- The engine --------------------------------------------------------------


class Engine:
    """The installed engine, with the builder's conventions and households."""

    def __init__(self, base):
        import pandas as pd

        builder.fix_module_pins(base.meta, builder.FIXES)
        builder.harness_pin()
        self.harness = builder.load_module("values_sweep_harness", builder.HARNESS)
        rows = pd.read_csv(io.StringIO(base.scenarios_csv))
        self.households = dict(zip(rows["scenario_id"], rows["scenario_json"]))

    def system(self):
        from policyengine_us import CountryTaxBenefitSystem

        return CountryTaxBenefitSystem(reform=builder.ported_reform(builder.FIXES))

    def household(self, scenario_id: str):
        from policybench.scenarios import scenario_from_dict

        scenario = scenario_from_dict(json.loads(self.households[scenario_id]))
        return scenario, self.harness.build_situation(scenario)

    def simulate(self, system, situation: dict):
        from policyengine_us import Simulation

        return Simulation(tax_benefit_system=system, situation=situation)

    def value(self, sim, scenario, variable: str) -> float:
        """The output as compute_outputs reads it."""
        from policybench.ground_truth import (
            _extract_person_value,
            _pe_variable_for_output,
        )

        result = sim.calculate(_pe_variable_for_output(variable, "us"), YEAR)
        return float(_extract_person_value(result, scenario, variable))

    def parameter(self, system, name: str, month: str):
        """A parameter as the formulas read it, a bracket's field included
        (...rate[1].threshold)."""
        node, bracket = system.get_parameters_at_instant(f"{month}-01"), None
        for part in name.split("."):
            match = re.fullmatch(r"(\w+)\[(\d+)\]", part)
            if bracket is not None:
                node, bracket = getattr(node, f"{part}s")[bracket], None
            elif match:
                node, bracket = getattr(node, match[1]), int(match[2])
            else:
                node = getattr(node, part)
        return float(node)

    def set_parameter(self, system, name: str, value) -> None:
        when = f"{YEAR}-01-01.{YEAR}-12-31"
        system.apply_reform_set({name: {when: float(value)}})


def move_parameters(engine, system, changes: list[dict]) -> list[str]:
    """Change each parameter for the year, and read each back."""
    problems = []
    for change in changes:
        name = change["name"]
        for step in ("was", "value"):
            found = {engine.parameter(system, name, month) for month in MONTHS}
            if found != {change[step]}:
                problems.append(
                    f"{name} is {sorted(found)} over {YEAR}, and the reading says "
                    f"{change[step]!r} ({step})"
                )
                break
            if step == "was":
                engine.set_parameter(system, name, change["value"])
    return problems


def compute(readings: list[dict], engine) -> tuple[list[dict], list[str]]:
    """Each reading's outputs, unchanged and changed, and what is wrong."""
    rows, problems = [], []
    system = None
    # Input changes first: a parameter change stays in the engine it was made in.
    for reading in sorted(readings, key=lambda r: bool(r["parameters"])):
        inputs, parameters = reading["inputs"], reading["parameters"]
        if system is None or parameters:
            system = None
            gc.collect()
            system = engine.system()
        scenario, situation = engine.household(reading["scenario_id"])
        changed = with_inputs(situation, inputs)

        def run(household: dict) -> tuple[dict, dict]:
            sim = engine.simulate(system, household)
            values = {v: engine.value(sim, scenario, v) for v in reading["outputs"]}
            return values, changed_variables(sim, inputs)

        unchanged, before = run(situation)
        wrong = move_parameters(engine, system, parameters)
        if not wrong:
            other, after = run(changed)
            wrong = input_problems(situation, inputs, before, after)
        name = f"{reading['scenario_id']} {reading['mechanism']}|{reading['reading']}"
        problems += [f"{name}: {problem}" for problem in wrong]
        if not wrong:
            rows += [
                {
                    "scenario_id": reading["scenario_id"],
                    "variable": variable,
                    "mechanism": reading["mechanism"],
                    "reading": reading["reading"],
                    "unchanged": unchanged[variable],
                    "other": other[variable],
                }
                for variable in reading["outputs"]
            ]
    return sorted(rows, key=builder.key_of), problems


def key_problems(rows: list[dict], key: dict) -> list[str]:
    """Outputs the unchanged engine doesn't give at the key's value."""
    return [
        f"{k}: with nothing changed the engine gives {row['unchanged']!r}, and the key "
        f"is {key[k]!r}"
        for row in rows
        for k in [builder.key_of(row)]
        if not builder.same_to_the_cent(k[1], key[k], row["unchanged"])
    ]


def installed_versions() -> dict[str, str]:
    """The engine and core as the installed packages report them."""
    import policyengine_core
    import policyengine_us

    found = {}
    for name, module in (
        ("policyengine-us", policyengine_us),
        ("policyengine-core", policyengine_core),
    ):
        package = importlib.metadata.distribution(name)
        site = Path(package.locate_file("")).resolve()
        if not Path(module.__file__).resolve().is_relative_to(site):
            raise Refusal(f"{name} is imported from {module.__file__}, not {site}")
        found[name] = package.version
    return found


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=AUDIT / drops.VALUES_NAME)
    args = parser.parse_args(argv)
    facts = builder.FACTS
    if args.out.exists():
        raise Refusal(f"{args.out} exists; remove it to run the readings again")
    installed = installed_versions()
    builder.check_installed({"engine": facts.engine, "draft": False}, installed)
    held, readings_sha256 = drops.read_input("readings.json")
    drops.refuse_marks(held, "readings.json", facts)
    base = builder.load_base()
    key = base.reference.values()
    scored = set(key) - {builder.key_of(r) for r in base.exclusions["exclusions"]}
    problems = reading_problems(held, scored)
    if problems:
        raise Refusal("readings.json is not ready:\n  " + "\n  ".join(problems))
    rows, problems = compute(held["readings"], Engine(base))
    problems += key_problems(rows, key)
    if problems:
        raise Refusal("no value is written:\n  " + "\n  ".join(problems))
    payload = {
        "kind": "alternative_values",
        "rehearsal": facts.rehearsal,
        **({"note": f"{drops.STAND_IN}: made-up readings"} if facts.rehearsal else {}),
        "engine": f"policyengine-us {installed['policyengine-us']}",
        "core": f"policyengine-core {installed['policyengine-core']}",
        "computed_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "generator": f"{builder.AUDIT_REL}/scripts/{Path(__file__).name}",
        "generator_sha256": builder.sha256(Path(__file__)),
        "builder_sha256": builder.sha256(Path(builder.__file__)),
        "checked_reform_sha256": CHECKED_REFORM_SHA256,
        # Every fix module the values were computed with.
        "fix_modules": builder.fix_module_pins(base.meta, builder.FIXES),
        "base_commit": builder.BASE_COMMIT,
        "base_key_sha256": drops.base_key_sha256(),
        "readings_sha256": readings_sha256,
        "values": rows,
    }
    drops.write_new(args.out, drops.dump(payload))
    for row in rows:
        print(*builder.key_of(row), row["unchanged"], "->", row["other"])


if __name__ == "__main__":
    main()
