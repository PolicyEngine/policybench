"""The draw's inputs at policyengine-us 2.90.4, the study's engine pin.

From 2.90 the four Social Security amounts (retirement, disability, survivors
and dependents) have formulas, and the engine keeps a stored or stated amount
as the source its ``_reported`` twin reads. The promptable-input rule keeps no
input with a formula, so the draw takes each amount from its twin
(policybench.scenarios.PROMPTABLE_REPORTED_INPUTS) and prints and sets it
under the public name (INPUT_NAME_ALIASES), as development did.

- (a) Every input the study's development sets print is a promptable input
  under its printed name at this engine, and no output name has two
  promptable sources. The sets are named in POLICYBENCH_FREE_MEAL_SETS
  (separated by os.pathsep); only the input names they print are read.
- (b) The four amounts are promptable from their ``_reported`` twins, and the
  draw's frame loader returns the stored amounts under the public names.

Both run on a one-household dataset built here with invented amounts, and
the draw's simulation factory is patched to return its simulation, so
nothing is downloaded or materialized. The module skips at the board's pin
and fails at any engine but 2.90.4.
"""

from __future__ import annotations

import csv
import importlib.metadata
import json
import os
import re
from collections import defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# The engine the Social Security reading above was made on.
STUDY_PIN = "2.90.4"
INSTALLED = importlib.metadata.version("policyengine-us")
BOARD_PIN = re.search(
    r'"policyengine-us==([^"]+)"', (ROOT / "pyproject.toml").read_text()
).group(1)
if INSTALLED == BOARD_PIN and INSTALLED != STUDY_PIN:
    pytest.skip(
        f"policyengine-us {INSTALLED} is the board's pin; this module checks the "
        f"study's {STUDY_PIN}",
        allow_module_level=True,
    )
if INSTALLED != STUDY_PIN:
    pytest.fail(
        f"policyengine-us {INSTALLED} is installed; the Social Security inputs "
        f"were read from {STUDY_PIN}. Re-read them against the new engine "
        "before moving the pin.",
        pytrace=False,
    )

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import policybench.policyengine_runtime as runtime  # noqa: E402
import policybench.scenarios as scenarios  # noqa: E402

pytestmark = pytest.mark.slow

SOCIAL_SECURITY = (
    "social_security_retirement",
    "social_security_disability",
    "social_security_survivors",
    "social_security_dependents",
)
# Invented amounts on one invented person: loader probes, not a household.
AMOUNTS = dict(zip(SOCIAL_SECURITY, (1101.0, 2202.0, 3303.0, 4404.0)))
DATASET_YEAR = 2024
LABEL = "synthetic-ss-one-household"
ENTITIES = ("household", "tax_unit", "spm_unit", "family", "marital_unit")


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory):
    """One household's entity tables, written as the engine's entity-level
    HDFStore, and one Microsimulation on them."""
    from policyengine_us import Microsimulation

    person = pd.DataFrame(
        [
            {
                "person_id": 11,
                **{f"person_{entity}_id": 1 for entity in ENTITIES},
                "age": 68,
                "employment_income": 0.0,
                **AMOUNTS,
            }
        ]
    )
    tables = {
        "person": person,
        "household": pd.DataFrame(
            {"household_id": [1], "household_weight": [1.0], "state_fips": [6]}
        ),
        **{
            entity: pd.DataFrame({f"{entity}_id": [1]})
            for entity in ENTITIES
            if entity != "household"
        },
    }
    path = tmp_path_factory.mktemp("synthetic-ss") / f"{LABEL}.h5"
    for name, frame in tables.items():
        frame.to_hdf(path, key=name, format="fixed")
    pd.Series([DATASET_YEAR]).to_hdf(path, key="_time_period", format="fixed")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HF_HUB_OFFLINE", "1")
        patch.setenv("HF_DATASETS_OFFLINE", "1")
        sim = Microsimulation(dataset=str(path), dataset_end_year=DATASET_YEAR)
    return str(path), sim


@pytest.fixture
def draw_on_synthetic(synthetic, monkeypatch):
    """The draw's factory patched to the synthetic simulation, and the spec
    cache cleared before and after, so no call reaches the certified dataset."""
    path, sim = synthetic
    calls = []

    def factory(**kwargs):
        assert kwargs.get("dataset") in (None, path), (
            f"the draw asked for another dataset: {kwargs}"
        )
        calls.append(kwargs)
        return sim

    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("HF_DATASETS_OFFLINE", "1")
    monkeypatch.setattr(runtime, "make_us_microsimulation", factory)
    scenarios.get_promptable_input_specs.cache_clear()
    try:
        yield path, sim, calls
    finally:
        scenarios.get_promptable_input_specs.cache_clear()


def _printed_input_names() -> set[str]:
    """The input names the study's development sets print: every key of each
    person's, tax unit's, SPM unit's and household's inputs that the prompt
    doesn't leave out (policybench.prompts.describe_person and
    _describe_entity_inputs)."""
    roots = [
        Path(p)
        for p in os.environ.get("POLICYBENCH_FREE_MEAL_SETS", "").split(os.pathsep)
        if p
    ]
    assert roots, "name the study's development sets in POLICYBENCH_FREE_MEAL_SETS"
    names: set[str] = set()
    for root in roots:
        table = root / "scenarios.csv"
        assert table.is_file(), f"no scenarios.csv in {root}"
        with table.open(newline="") as handle:
            for row in csv.DictReader(handle):
                scenario = json.loads(row["scenario_json"])
                for person in [*scenario["adults"], *scenario["children"]]:
                    names |= set(person.get("inputs") or {})
                for group in ("tax_unit_inputs", "spm_unit_inputs", "household_inputs"):
                    names |= set(scenario.get(group) or {})
    return {name for name in names if not scenarios.is_excluded_prompt_input_name(name)}


def test_every_printed_development_input_is_promptable_at_the_engine_pin(
    draw_on_synthetic,
):
    _, sim, _ = draw_on_synthetic
    printed = _printed_input_names()
    assert printed, "the development sets print no optional input"
    specs = scenarios.get_promptable_input_specs()
    outputs = {spec.output_name: spec.source_name for spec in specs}
    missing = sorted(printed - set(outputs))
    assert not missing, f"printed development inputs are promptable rule: {missing}"
    # get_promptable_input_specs keys its result by output name, so it would
    # hide a second source: enumerate the engine's promptable inputs here.
    sources = defaultdict(set)
    for name, variable in sim.tax_benefit_system.variables.items():
        if variable.is_input_variable() and scenarios._is_promptable_input_variable(
            name, variable
        ):
            sources[scenarios.INPUT_NAME_ALIASES.get(name, name)].add(name)
    shared = {
        output: sorted(names) for output, names in sources.items() if len(names) > 1
    }
    assert not shared, f"one promptable source per output name rule: {shared}"
    assert outputs == {output: min(names) for output, names in sources.items()}, (
        "the specs are the engine's promptable inputs rule"
    )


def test_social_security_amounts_come_from_their_reported_inputs(draw_on_synthetic):
    path, sim, calls = draw_on_synthetic
    variables = sim.tax_benefit_system.variables
    for name in SOCIAL_SECURITY:
        assert not variables[name].is_input_variable(), (
            f"{name} has a formula at policyengine-us {STUDY_PIN}"
        )
        assert variables[f"{name}_reported"].is_input_variable(), (
            f"{name}_reported is an input at policyengine-us {STUDY_PIN}"
        )
    specs = {spec.output_name: spec for spec in scenarios.get_promptable_input_specs()}
    for name in SOCIAL_SECURITY:
        spec = specs.get(name)
        assert spec is not None, f"Social Security amounts are promptable rule: {name}"
        assert (spec.source_name, spec.entity, spec.value_type) == (
            f"{name}_reported",
            "person",
            "float",
        ), f"Social Security amounts come from their reported inputs rule: {spec}"
    frame, year, label = scenarios.load_certified_us_person_frame(
        dataset=path, dataset_label=LABEL
    )
    assert (len(frame), int(year), label) == (1, DATASET_YEAR, LABEL)
    assert calls and all(call.get("dataset") in (None, path) for call in calls)
    stored = {name: float(frame[name].iloc[0]) for name in SOCIAL_SECURITY}
    np.testing.assert_allclose(
        [stored[name] for name in SOCIAL_SECURITY],
        [AMOUNTS[name] for name in SOCIAL_SECURITY],
        rtol=0,
        atol=1e-6,
        err_msg="the frame returns the stored Social Security amounts rule",
    )
