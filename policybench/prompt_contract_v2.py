"""Value text and question identity for the next US question."""

import hashlib
import json
from dataclasses import asdict
from decimal import Decimal

from .household_facts_v2 import (
    SPECS,
    FactSpec,
    Household,
    Value,
    _canonical_decimal,
    check,
    value_error,
)

VERSION = "policybench-us-v2.0"


def value_text(spec: FactSpec, value: Value) -> str:
    if error := value_error(spec, value):
        raise ValueError(f"{spec.name}: {error}")
    if spec.kind == "money":
        amount = _canonical_decimal(value)
        places = 2 if spec.cents else 0
        if amount.as_tuple().exponent < -places:
            raise ValueError(f"{spec.name}: expected an amount rounded to its unit")
        sign = "-" if amount < 0 else ""
        return f"{sign}${amount.copy_abs():,.{places}f}"
    if spec.kind == "bool":
        return "yes" if value else "no"
    if spec.kind == "rate":
        sign, digits, exponent = _canonical_decimal(value).as_tuple()
        percent = Decimal((sign, digits, exponent + 2))
        return f"{percent:f}%"
    if spec.kind == "hours":
        return f"{_canonical_decimal(value):f} hours"
    return str(value)


def canonical_household(h: Household) -> dict:
    if errors := check(h):
        raise ValueError(" ".join(errors))
    return {
        "id": h.id,
        "state": h.state,
        "year": h.year,
        "people": h.people,
        "parent_of": h.parent_of,
        "married_to": h.married_to,
        "dependent_of": h.dependent_of,
        "facts": [
            (
                members,
                {
                    field: getattr(SPECS[name], field)
                    for field in ("name", "entity", "kind", "unit", "period")
                },
                asdict(fact),
            )
            for (_, members, name), fact in h.facts.items()
        ],
    }


def question_id(
    household: Household,
    conventions: str,
    outputs: tuple[str, ...],
    answer_format: str,
) -> str:
    if type(outputs) not in (list, tuple) or not all(
        type(item) is str for item in (conventions, answer_format, *outputs)
    ):
        raise TypeError("Expected text and ordered output names")
    payload = {
        "version": VERSION,
        "household": canonical_household(household),
        "conventions": conventions,
        "outputs": outputs,
        "answer_format": answer_format,
    }
    data = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False, default=str
    )
    return hashlib.sha256(data.encode("ascii")).hexdigest()
