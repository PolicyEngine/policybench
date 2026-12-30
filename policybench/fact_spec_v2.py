"""What every topic of household facts shares.

A topic module has FACTS, problems(h), sentences(h, names) and engine_inputs(h). It
may have ALWAYS: pairs of a sentence that holds in every home of the benchmark, and
the engine's inputs that it settles, as {(entity, variable): value}.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

Entity = Literal["person", "couple", "tax_unit", "spm_unit", "household"]
Kind = Literal[
    "money", "rate", "count", "hours", "date", "year", "bool", "enum", "text"
]
Value = int | float | Decimal | date | bool | str
Key = tuple[Entity, tuple[str, ...], str]


@dataclass(frozen=True)
class FactSpec:
    name: str
    entity: Entity
    kind: Kind
    unit: str
    period: str
    minimum: int | None = None
    maximum: int | None = None
    cents: bool = False
    choices: tuple[str, ...] = ()


def units(h, entity: Entity) -> list[tuple[str, ...]]:
    """The members of every unit of one kind, in the record's order.

    Everybody in a home shares one SPM unit. A tax unit is a filer, the spouse and
    everybody whom either of them claims.
    """
    if entity == "person":
        return [(person,) for person in h.people]
    if entity == "couple":
        return list(h.married_to)
    if entity == "household":
        return [()]
    if entity == "spm_unit":
        return [h.people]
    claimant = dict(h.dependent_of)
    first_spouse = {second: first for first, second in h.married_to}
    returns = {}
    for person in h.people:
        filer = claimant.get(person, person)
        returns.setdefault(first_spouse.get(filer, filer), []).append(person)
    return [tuple(members) for members in returns.values()]


def person_facts(h) -> dict[str, dict[str, Value]]:
    """Each person's facts by name, for everybody in the home."""
    people = {person: {} for person in h.people}
    for (entity, members, name), fact in h.facts.items():
        if entity == "person":
            people[members[0]][name] = fact.value
    return people


def always_inputs(h, always) -> dict[Key, Value]:
    """The inputs that a topic's ALWAYS settles, for every unit they belong to."""
    return {
        (entity, members, variable): value
        for _, inputs in always
        for (entity, variable), value in inputs.items()
        for members in units(h, entity)
    }


def listed(items) -> str:
    """Words as a list: "Maya", "Maya and June", "Maya, June, and Luke"."""
    items = list(items)
    if len(items) < 3:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]
