"""Employment, earnings and hours worked."""

from .fact_spec_v2 import FactSpec, Key, Value

FACTS: tuple[FactSpec, ...] = ()
ALWAYS = ()
INPUTS = ()


def problems(h) -> list[str]:
    return []


def sentences(h, names) -> list[str]:
    return []


def engine_inputs(h) -> dict[Key, Value]:
    return {}
