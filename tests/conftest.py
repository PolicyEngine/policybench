"""Shared fixtures for PolicyBench tests."""

import importlib
import os

import pandas as pd
import pytest
from dotenv.main import DotEnv


def _import_litellm_with_local_model_map():
    flag = "LITELLM_LOCAL_MODEL_COST_MAP"
    os.environ[flag] = "True"
    set_environment = DotEnv.set_as_environment_variables

    def set_environment_with_local_map(dotenv):
        loaded = set_environment(dotenv)
        os.environ[flag] = "True"
        return loaded

    # Keep dotenv discovery and precedence for every other setting.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            DotEnv, "set_as_environment_variables", set_environment_with_local_map
        )
        importlib.import_module("litellm")


_import_litellm_with_local_model_map()

from policybench.scenarios import Person, Scenario  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _restore_pandas_string_inference():
    """Give every test file pandas' own string setting.

    The freeze and finish scripts turn off future.infer_string and leave it off.
    Without this, files that run later on the same worker read None, not NaN.
    """
    future = getattr(pd.options, "future", None)
    if not hasattr(future, "infer_string"):
        yield
        return
    with pd.option_context("future.infer_string", future.infer_string):
        yield


@pytest.fixture
def simple_single_scenario():
    """Single filer, no kids, $50k income in CA."""
    return Scenario(
        id="test_single",
        state="CA",
        filing_status="single",
        adults=[Person(name="adult1", age=35, employment_income=50_000.0)],
        children=[],
        year=2026,
    )


@pytest.fixture
def family_scenario():
    """Joint filers, 2 kids, $100k combined income in TX."""
    return Scenario(
        id="test_family",
        state="TX",
        filing_status="joint",
        adults=[
            Person(name="adult1", age=40, employment_income=70_000.0),
            Person(name="adult2", age=38, employment_income=30_000.0),
        ],
        children=[
            Person(name="child1", age=10, employment_income=0.0),
            Person(name="child2", age=5, employment_income=0.0),
        ],
        year=2026,
    )


@pytest.fixture
def low_income_scenario():
    """Single parent, 2 kids, $15k income in NY (EITC/SNAP eligible)."""
    return Scenario(
        id="test_low_income",
        state="NY",
        filing_status="head_of_household",
        adults=[Person(name="adult1", age=30, employment_income=15_000.0)],
        children=[
            Person(name="child1", age=8, employment_income=0.0),
            Person(name="child2", age=3, employment_income=0.0),
        ],
        year=2026,
    )


@pytest.fixture
def sample_scenarios(simple_single_scenario, family_scenario, low_income_scenario):
    """A small set of test scenarios."""
    return [simple_single_scenario, family_scenario, low_income_scenario]
