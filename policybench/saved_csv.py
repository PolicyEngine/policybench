"""How the package reads the CSV files that hold answers, references and notes.

pandas' own CSV reader is fast and can give a long decimal a last bit or two away
from the number written: 101.00000000000001 comes back as 101.00000000000003. Two
readers can then disagree on an answer exactly $1 away, and a merger that writes such
a number out again changes the file. ``read_csv`` gives each number the float nearest
to what is written, as Python's own float() does.

It also takes every name as written. pandas would read a household called NA as a
missing one, and grouping would leave it out. And it takes a saved answer for a finite
number or a blank, which is all a run writes: pandas makes True a yes, worth 1.
"""

from __future__ import annotations

import csv
import io
import math
import re
from collections.abc import Mapping
from sys import intern
from typing import Any

# The columns that name things. 001 and 1 are two households, so no reader takes them
# for numbers.
ID_COLUMNS = ("model", "scenario_id", "variable")
ANSWER_COLUMN = "prediction"
NUMBER = re.compile(r"\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?\s*", re.ASCII)
# What pandas reads as a missing number.
BLANKS = frozenset(
    "|#N/A|#N/A N/A|#NA|-1.#IND|-1.#QNAN|-NaN|-nan|1.#IND|1.#QNAN|<NA>|N/A|NA|NULL|NaN"
    "|None|n/a|nan|null".split("|")
)


def _name(text: str) -> str | float:
    """A name as it is written. An empty one is missing."""
    return intern(text) if text else math.nan


def _answer(text: str) -> float:
    """The number a saved answer is written as, whole where it is written whole."""
    if text in BLANKS:
        return math.nan
    number = float(text) if NUMBER.fullmatch(text) else math.inf
    if not math.isfinite(number):
        raise ValueError(f"A saved answer is {text!r}: no finite number and no blank")
    whole = text.strip().lstrip("+-").isdigit() and abs(number) < 2**53
    return int(number) if whole else number


def _refuse_misread(source: Any, compression: Any) -> None:
    """pandas ends a cell at a NUL character and gives the second of two columns of one
    name another name, and says nothing of either. Two names that differ only in the
    spaces or the byte-order mark around them count as one."""
    from pandas.io.common import get_handle

    start = source.tell() if hasattr(source, "read") else None
    with get_handle(source, "rb", compression=compression, is_text=False) as opened:
        top = chunk = opened.handle.read(1 << 20)
        while chunk:
            if ("\0" if isinstance(chunk, str) else b"\0") in chunk:
                raise ValueError("A saved file holds a NUL character")
            chunk = opened.handle.read(1 << 20)
    if start is not None:
        source.seek(start)
    text = top if isinstance(top, str) else top.decode("utf-8", "replace")
    # Behind a mark, csv would take a name's quotes for part of the name.
    rows = csv.reader(io.StringIO(text.replace("\ufeff", ""), newline=""))
    # The header is the first line with more than spaces in it.
    header = next((row for row in rows if row[1:] or "".join(row).strip()), [])
    names = [name.strip() for name in header]
    if len(set(names)) < len(names):
        raise ValueError(f"A saved file names a column twice: {names}")


def read_csv(source: Any, **options: Any) -> Any:
    """``pandas.read_csv``, reading every decimal exactly and every id as the text it
    is, and refusing an answer that is neither a finite number nor a blank, and a file
    that names a column twice. What a caller says of a column holds instead."""
    import pandas as pd

    _refuse_misread(source, options.get("compression", "infer"))
    dtype, names = options.pop("dtype", None), {}
    if dtype is None or isinstance(dtype, Mapping):
        dtype = {**dict.fromkeys(ID_COLUMNS, str), **(dtype or {})}
        given = options.pop("converters", None) or {}
        names = {
            k: dtype[k]
            for k in ID_COLUMNS
            if k not in given and dtype[k] in (str, "string")
        }
        converters = {**dict.fromkeys(names, _name), **given}
        if ANSWER_COLUMN not in dtype:
            converters.setdefault(ANSWER_COLUMN, _answer)
        dtype = {k: v for k, v in dtype.items() if k not in converters}
        options["converters"] = converters
    # Where the first row has a cell more than the header, pandas would take the first
    # column for an index, and each name would get the next column's cells.
    usual = {"float_precision": "round_trip", "index_col": False, "dtype": dtype}
    frame = pd.read_csv(source, **{**usual, **options})
    if not names:
        return frame
    # A converter says nothing of the column's type, nor of an empty column's.
    types = {k: v for k, v in names.items() if v is not str or not len(frame)}
    return frame.astype({k: v for k, v in types.items() if k in frame})


def refuse_blank_ids(frame: Any) -> Any:
    """``frame``, if each of its rows gives every name it has a column for. Grouping
    and joining would leave out a row without one and say nothing."""
    for column in ID_COLUMNS:
        if column in frame:
            names = frame[column].astype("string").fillna("")
            if names.str.strip().eq("").any():
                raise ValueError(f"A row has a blank {column}")
    return frame
