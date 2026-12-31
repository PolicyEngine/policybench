"""Our calculator as the tool that models can call: `--calculator
policybench.calculator_tool_v2:CALCULATOR`.

The first use of `CALCULATOR` loads the engine and works out an invented home, so no
model waits for that, and nothing is paid for if the calculator doesn't answer.
"""

import hashlib
from functools import cache
from importlib.metadata import version
from pathlib import Path

from .arms_v2 import Calculator
from .calculator_v2 import calculate, schema

DESCRIPTION = (
    "Works out the 2026 taxes and benefits of one home in the United States from the "
    "facts about it: federal, state and local taxes, tax credits, and who gets which "
    "benefit. It returns every amount or yes/no answer that it covers, each with its "
    "unit and period, and `read`, which repeats the facts in words as it understood "
    "them. If something in the arguments doesn't fit, it returns `error` with what to "
    "change instead."
)
# What decides an answer or what the models read, beside the engine itself. The known
# faults do neither, since the calculator answers for those homes too.
HERE = Path(__file__).parent
CORE = "policyengine-core"
FILES = [
    *sorted(HERE.glob("*_facts_v2.py")),
    *sorted(HERE.glob("amounts_*_v2.csv")),
] + [
    HERE / name
    for name in (
        "answers_v2.py",
        "calculator_tool_v2.py",
        "calculator_v2.py",
        "census_places_v2.csv",
        "census_places_v2.py",
        "engine_situation_v2.py",
        "fact_spec_v2.py",
    )
]
# An invented home for the first calculation, which also loads the engine.
FIRST = {
    "state": "TX",
    "city": "none",
    "county": "Travis",
    "zip_code": "78701",
    "people": [{"name": "Ann", "age": 40, "marital_history": "never married"}],
}


def identity() -> str:
    """The releases of the engine and its core, and a fingerprint of our files."""
    digest = hashlib.sha256()
    for path in FILES:
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    engine = [f"{name} {version(name)}" for name in ("policyengine-us", CORE)]
    return ", ".join([*engine, digest.hexdigest()[:16]])


@cache
def calculator() -> Calculator:
    if "answers" not in (result := calculate(FIRST)):
        raise RuntimeError(f"The calculator doesn't answer: {result}")
    return Calculator(
        "calculate",
        DESCRIPTION,
        schema(),
        calculate,
        # Far above what one takes, so that a busy computer costs no model an attempt.
        timeout=300,
        version=identity(),
    )


def __getattr__(name):
    if name == "CALCULATOR":
        return calculator()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
