"""The names of counties and places, by the Census Bureau's codes."""

import csv
from functools import cache
from pathlib import Path


@cache
def names() -> dict[str, str]:
    """Five digits for a county, seven for a place. Made by a script of this name."""
    with Path(__file__).with_suffix(".csv").open(encoding="utf-8", newline="") as file:
        return {row["code"]: row["name"] for row in csv.DictReader(file)}
