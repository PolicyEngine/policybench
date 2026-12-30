"""Shared types for household facts and topic inputs."""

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
