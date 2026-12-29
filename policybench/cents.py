"""Amounts as they are written, and whether two sources give the same one to the cent.

The release says of an answer that the engine gives it, or that the law gives
another. Such a sentence is about amounts in dollars and cents, so both numbers are
rounded to the cent and have to be equal: an engine at $255.25 doesn't give $255.26.
How far a scored reference may move by itself, and how far a model's answer may be
off, are other rules with allowances of their own.
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from policybench.spec import metric_type_for_output

CENT = Decimal("0.01")


def as_written(value: float) -> Fraction:
    """The exact number a finite float is written as: 0.1 is one tenth, though the
    binary fraction behind it is a hair more. Nothing is rounded in sums of these."""
    return Fraction(repr(float(value)))


def to_cents(value: float) -> Decimal:
    """An amount rounded to the cent, half a cent up (away from zero).

    It rounds the number as it is written, not the binary fraction behind it: 1.005
    is $1.01, though the float is a hair under.
    """
    return Decimal(repr(float(value))).quantize(CENT, rounding=ROUND_HALF_UP)


def same_to_the_cent(variable: str, one: float, other: float) -> bool:
    """Whether two answers to ``variable`` are the same amount in dollars and cents,
    or the same yes or no. A value that isn't finite is never the same."""
    if not (math.isfinite(one) and math.isfinite(other)):
        return False
    if metric_type_for_output(variable) == "binary":
        return one == other
    return to_cents(one) == to_cents(other)
