"""The names of counties and places, by the Census Bureau's codes."""

import csv
from functools import cache
from pathlib import Path


@cache
def _rows() -> tuple[dict[str, str], ...]:
    """Made by a script of this name."""
    with Path(__file__).with_suffix(".csv").open(encoding="utf-8", newline="") as file:
        return tuple(csv.DictReader(file))


@cache
def names() -> dict[str, str]:
    """Five digits for a county, seven for a place."""
    return {row["code"]: row["name"] for row in _rows()}


@cache
def counties() -> dict[str, frozenset[str]]:
    """The three digits of each county that a place lies in."""
    return {
        row["code"]: frozenset(row["counties"].split())
        for row in _rows()
        if row["counties"]
    }
