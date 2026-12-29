"""Reading a release's records without Python's two silent repairs.

A dictionary keeps the last of two entries with one key, and ``True == 1``. So a list
that names an output twice, a file that gives a name twice, and a ``true`` where an
amount belongs can each pass a comparison that was meant to refuse them. The release's
checks and the paper read their records through these.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Iterable

Key = tuple[str, str]


class RecordError(ValueError):
    """A record that names something twice, or has true or false for an amount."""


def read_record(raw: bytes | str, name: object) -> object:
    """The JSON of ``raw``, in which no object gives a name twice."""

    def once(pairs: list[tuple]) -> dict:
        twice = sorted(n for n, k in Counter(n for n, _ in pairs).items() if k > 1)
        if twice:
            raise RecordError(f"{name} gives {twice} twice")
        return dict(pairs)

    return json.loads(raw, object_pairs_hook=once)


def is_amount(value: object) -> bool:
    """Whether ``value`` is a finite number, which ``True`` isn't."""
    return type(value) in (int, float) and math.isfinite(value)


def same(one: object, other: object) -> bool:
    """Whether two parts of a record are equal, with ``true`` and 1 told apart at every
    depth."""
    if isinstance(one, bool) or isinstance(other, bool):
        return one is other
    if isinstance(one, dict) and isinstance(other, dict):
        return one.keys() == other.keys() and all(
            same(value, other[name]) for name, value in one.items()
        )
    if isinstance(one, (list, tuple)) and isinstance(other, (list, tuple)):
        return len(one) == len(other) and all(map(same, one, other))
    return one == other


def by_output(items: Iterable[dict], label: object) -> dict[Key, dict]:
    """``items`` by output, each output once."""
    items = list(items)
    found = {(item["scenario_id"], item["variable"]): item for item in items}
    if len(found) != len(items):
        named = Counter((item["scenario_id"], item["variable"]) for item in items)
        twice = sorted(key for key, count in named.items() if count > 1)
        raise RecordError(f"{label} names {twice[:5]} more than once")
    return found
