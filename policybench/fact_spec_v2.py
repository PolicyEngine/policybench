"""What every topic of household facts shares.

A topic module has six names:

- FACTS, the facts that differ between homes. Every unit has every one of them unless
  the topic's problems(h) says otherwise, and nothing has a default.
- ALWAYS, what holds in every home of the benchmark, as Settled. Whether somebody
  meets a program's test is never here.
- INPUTS, the engine inputs that engine_inputs(h) sets for every unit of their entity,
  as (entity, variable). An input is in one topic only, and in INPUTS or ALWAYS.
  Those in FROM_RECORD come from the record's own fields and are in no topic.
- problems(h), sentences(h, names) and engine_inputs(h). A monthly input's value is
  the value of every month.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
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


@dataclass(frozen=True)
class Settled:
    """Engine inputs with one value in every home, as {(entity, variable): value}.

    The sentence says what they mean, and it's printed where `about` says that the home
    has anything of the kind. Without a sentence, the question's opening settles them:
    what isn't written isn't the case.
    """

    sentence: str
    inputs: dict = field(default_factory=dict)
    about: Callable = lambda h: True


def some(*names) -> Callable:
    """Whether a home has any of these facts as more than a none, a zero or a no."""

    def about(h):
        found = (fact.value for (_, _, name), fact in h.facts.items() if name in names)
        return any(value not in (0, "none", "NONE") for value in found)

    return about


FROM_RECORD = ("state_code", "tax_unit_role_input")
# The facts that say what somebody earned by working, in the topics that have them.
SELF_EMPLOYED = (
    "self_employment_income",
    "sstb_self_employment_income",
    "partnership_self_employment_net_earnings",
)
EARNED = ("employment_income", *SELF_EMPLOYED)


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


def unit_facts(h, entity: Entity) -> dict[tuple[str, ...], dict[str, Value]]:
    """The facts by name of every unit of one kind."""
    found = {members: {} for members in units(h, entity)}
    for (kind, members, name), fact in h.facts.items():
        if kind == entity:
            found.setdefault(members, {})[name] = fact.value
    return found


def person_facts(h) -> dict[str, dict[str, Value]]:
    """Each person's facts by name, for everybody in the home."""
    return {person: facts for (person,), facts in unit_facts(h, "person").items()}


def missing(h, specs) -> list[str]:
    """A problem for every one of these facts that a unit doesn't have."""
    return [
        f"{' and '.join(members) or 'the home'} is missing {spec.name}."
        for spec in specs
        for members, facts in unit_facts(h, spec.entity).items()
        if spec.name not in facts
    ]


def listed(items) -> str:
    """Words as a list: "Maya", "Maya and June", "Maya, June, and Luke"."""
    items = list(items)
    if len(items) < 3:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]
