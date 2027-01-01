"""The other homes of test_known_faults_in_the_engine_v2.py. Each takes some seconds,
and a file runs on one worker only."""

import pytest

from tests.test_known_faults_in_the_engine_v2 import (  # noqa: F401
    HOMES,
    KEPT,
    gets_wrong,
    keeps,
    places,
)


@pytest.mark.parametrize("name", [*HOMES][1::2])
def test_homes_that_the_engine_gets_wrong(name):
    gets_wrong(name)


@pytest.mark.parametrize("name", KEPT)
def test_homes_that_the_same_rules_keep(name):
    keeps(name)
