"""Ordered facts for one US household. Unit members are person IDs."""

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_UP, Context, Decimal
from types import MappingProxyType
from typing import Literal

Entity = Literal["person", "couple", "tax_unit", "spm_unit", "household"]
Kind = Literal[
    "money", "rate", "count", "hours", "date", "year", "bool", "enum", "text"
]
Value = int | float | Decimal | date | bool | str
Key = tuple[Entity, tuple[str, ...], str]
Pair = tuple[str, str]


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


# Examples for tests only. Registry order determines fact order within each unit.
FACTS = (
    FactSpec("age", "person", "count", "years", "year", 0, 125),
    FactSpec("wages", "person", "money", "USD", "year", 0),
    FactSpec("profit", "person", "money", "USD", "year"),
    FactSpec("hourly_wage", "person", "money", "USD", "hour", 0, cents=True),
    FactSpec("hours", "person", "hours", "hours", "week", 0, 168),
    FactSpec("weeks", "person", "count", "weeks", "year", 0, 53),
    FactSpec("student", "person", "bool", "yes/no", "year"),
    FactSpec("birth_date", "person", "date", "date", "once"),
    FactSpec("arrival_year", "person", "year", "year", "once", 1, 9999),
    FactSpec("occupation", "person", "text", "label", "year"),
    FactSpec("marriage_date", "couple", "date", "date", "once"),
    FactSpec("joint_account", "couple", "bool", "yes/no", "year"),
    FactSpec("donations", "tax_unit", "money", "USD", "year", 0),
    FactSpec("files", "tax_unit", "bool", "yes/no", "year"),
    FactSpec("food", "spm_unit", "money", "USD", "month", 0),
    FactSpec("savings_rate", "spm_unit", "rate", "fraction", "year", 0, 1),
    FactSpec("rent", "household", "money", "USD", "month", 0),
    FactSpec("rooms", "household", "count", "rooms", "year", 0),
    FactSpec("tenure", "household", "enum", "type", "year", choices=("own", "rent")),
)
SPECS = {spec.name: spec for spec in FACTS}


def _text(value):
    return type(value) is str and value.isprintable() and bool(value.strip())


@dataclass(frozen=True)
class Fact:
    value: Value | None
    kind: Literal["observed", "imputed", "assumed", "unknown"]
    source: str | None = None

    def __post_init__(self):
        if type(self.value) not in (int, float, Decimal, date, bool, str, type(None)):
            raise TypeError("Expected a scalar fact")
        if type(self.kind) is not str or self.kind not in (
            "observed",
            "imputed",
            "assumed",
            "unknown",
        ):
            raise ValueError("Invalid provenance")
        if (self.kind == "unknown") != (self.value is None):
            raise ValueError("Only unknown facts have no value")
        if self.source is not None or self.kind in ("observed", "imputed"):
            if not _text(self.source):
                raise ValueError("Expected a printable source label")


def value_error(spec: FactSpec, value: Value) -> str | None:
    if spec.kind in ("enum", "text"):
        if not _text(value) or (spec.choices and value not in spec.choices):
            return "invalid text or choice"
    elif spec.kind in ("date", "bool"):
        if type(value) is not (date if spec.kind == "date" else bool):
            return f"expected {spec.kind}"
    else:
        types = (int,) if spec.kind in ("count", "year") else (int, float, Decimal)
        if type(value) not in types or not Decimal(str(value)).is_finite():
            return f"expected finite {spec.kind}"
        if spec.minimum is not None and value < spec.minimum:
            return f"below {spec.minimum}"
        if spec.maximum is not None and value > spec.maximum:
            return f"above {spec.maximum}"
    return None


def _canonical_decimal(value):
    number = Decimal(str(value))
    if not number:
        return Decimal(0)
    # Decimal.normalize() can round to the active context's precision.
    text = format(number, "f")
    return Decimal(text.rstrip("0").rstrip(".") if "." in text else text)


def _prepare(name, fact):
    spec = SPECS.get(name)
    if not spec or value_error(spec, fact.value):
        return fact
    if spec.kind in ("hours", "rate"):
        return replace(fact, value=_canonical_decimal(fact.value))
    if spec.kind == "money":
        amount = Decimal(str(fact.value))
        quantum = Decimal("0.01" if spec.cents else "1")
        # Nearest unit, with exact halves away from zero, independent of context.
        context = Context(prec=max(4, amount.adjusted() + 4), rounding=ROUND_HALF_UP)
        rounded = amount.quantize(quantum, context=context)
        return replace(fact, value=rounded if rounded else rounded.copy_abs())
    return fact


@dataclass(frozen=True)
class Household:
    """Facts use (entity, members, name). The household itself uses empty members.

    A couple's dependent names one spouse in dependent_of. A second link conflicts.
    """

    id: str
    state: str
    year: int
    people: tuple[str, ...]
    facts: Mapping[Key, Fact] = field(default_factory=dict)
    parent_of: tuple[Pair, ...] = ()
    married_to: tuple[Pair, ...] = ()
    dependent_of: tuple[Pair, ...] = ()

    def __post_init__(self):
        if not _text(self.id) or not _text(self.state) or type(self.year) is not int:
            raise ValueError("Expected household ID, state and integer year")
        if type(self.people) not in (tuple, list) or not all(map(_text, self.people)):
            raise ValueError("Expected ordered person IDs")
        object.__setattr__(self, "people", tuple(self.people))
        ranks = {p: i for i, p in enumerate(self.people)}

        def rank(person):
            if not _text(person):
                raise ValueError("Invalid person ID")
            return ranks.get(person, len(ranks)), person

        for relation in ("parent_of", "married_to", "dependent_of"):
            pairs = []
            for a, b in getattr(self, relation):
                if rank(a) > rank(b) and relation == "married_to":
                    a, b = b, a
                pairs.append((a, b))
            object.__setattr__(self, relation, tuple(sorted(pairs)))

        order = {spec.name: i for i, spec in enumerate(FACTS)}

        def sort_key(key):
            entity, members, name = key
            return entity, tuple(map(rank, members)), order.get(name, len(order)), name

        facts = {}
        for (entity, members, name), fact in self.facts.items():
            if type(fact) is not Fact:
                raise TypeError(f"Expected a Fact for {name}")
            if not _text(entity) or not _text(name) or type(members) is not tuple:
                raise ValueError("Invalid fact key")
            key = entity, tuple(sorted(members, key=rank)), name
            if key in facts:
                raise ValueError(f"Duplicate fact {key}")
            facts[key] = _prepare(name, fact)
        ordered = {k: facts[k] for k in sorted(facts, key=sort_key)}
        object.__setattr__(self, "facts", MappingProxyType(ordered))


STATES = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN "
    "MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA "
    "WV WI WY"
).split()


def check(h: Household) -> list[str]:
    errors = []
    people = set(h.people)
    if not people or len(people) != len(h.people):
        errors.append(f"Expected distinct people in {h.people}.")
    if not 1 <= h.year <= 9999:
        errors.append(f"Invalid year {h.year}.")
    if h.state not in STATES:
        errors.append(f"Invalid state {h.state}.")

    spouses = {}
    for relation in ("married_to", "dependent_of", "parent_of"):
        links = {}
        for a, b in getattr(h, relation):
            path = f"{a} {relation} {b}"
            if a not in people or b not in people:
                errors.append(f"{path} names an unknown person.")
            if relation == "married_to":
                if a == b or a in spouses or b in spouses:
                    errors.append(f"{path} conflicts with marriage rules.")
                spouses[a], spouses[b] = b, a
                continue
            targets = links.setdefault(a, set())
            if b in targets or (targets and relation == "dependent_of"):
                errors.append(f"{path} repeats or conflicts with another link.")
            targets.add(b)
            if relation == "dependent_of" and spouses.get(a) == b:
                errors.append(f"{path} conflicts with marriage.")
            pending, seen = [b], set()
            while pending:
                person = pending.pop()
                if person == a:
                    errors.append(f"{path} creates a cycle.")
                    break
                if person not in seen:
                    seen.add(person)
                    pending.extend(links.get(person, ()))

    memberships = {}
    for (entity, members, name), fact in h.facts.items():
        path = f"{entity} {members} {name}"
        if set(members) - people:
            errors.append(f"{path} names an unknown person.")
        size = {"household": 0, "person": 1, "couple": 2}.get(entity)
        if len(set(members)) != len(members) or (
            len(members) != size if size is not None else not members
        ):
            errors.append(f"{path} has invalid members.")
        if entity == "couple" and members not in h.married_to:
            errors.append(f"{path} lacks a matching marriage.")
        if entity in ("tax_unit", "spm_unit"):
            for person in members:
                previous = memberships.setdefault((entity, person), members)
                if previous != members:
                    errors.append(f"{path} shares {person} with {entity} {previous}.")
        spec = SPECS.get(name)
        if not spec:
            errors.append(f"{path} is not registered.")
        elif spec.entity != entity:
            errors.append(f"{path} belongs to {spec.entity}.")
        if fact.kind == "unknown":
            errors.append(f"{path} is unknown.")
        elif spec and (error := value_error(spec, fact.value)):
            errors.append(f"{path}: {error}.")
    return errors
