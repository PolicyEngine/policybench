"""Households whose stated facts support more than one right set of answers.

A prompt can leave a fact open that changes several answers at once: whether the
employer or the worker paid a listed premium, say. ``reference_readings.json``
lists, beside the reference CSV, each such household's open facts, the readings
each fact has, and one row for every different set of answers that a valid
combination of readings gives, named after the first combination that gives it.

A model is scored under the single row that suits its answers for the household
best, and never takes one answer from one row and a second from another. Only
listed answers count: an amount between two of them is wrong. The row is picked
once for each model and household, by the headline rule (the weighted share of
answers that are exactly right). Among rows with the same score, the one that
credits the outputs first in alphabetical order wins, then the first listed.
Every other statistic uses the same pick.

The first row is the reference's own, so ``reference_outputs.csv`` always holds
an accepted answer. An output nobody can give a finite list for belongs in
``reference_exclusions.json``.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd

from policybench.reference_exclusions import resolve_reference_path
from policybench.spec import metric_type_for_output

FILENAME = "reference_readings.json"
REFERENCE_READING = "reference"
ENTRY_FIELDS = {"scenario_id", "facts", "outputs", "rows"}
FACT_FIELDS = {"fact", "outputs", "readings"}
READING_FIELDS = {"text", "source"}
ROW_FIELDS = {"readings", "values"}


class ReferenceReadingError(ValueError):
    """The readings record is malformed or disagrees with the references."""


def _no_repeated_names(pairs: list[tuple[str, object]]) -> dict:
    """A JSON object, refusing one that gives a name twice: Python would keep the
    last value and say nothing."""
    names = [name for name, _ in pairs]
    if len(set(names)) != len(names):
        raise ReferenceReadingError(
            f"a readings record gives {max(names, key=names.count)!r} twice"
        )
    return dict(pairs)


def _is_text(value: object) -> bool:
    return isinstance(value, str) and value != "" and value == value.strip()


def _names(value: object) -> bool:
    """A nonempty list of different texts."""
    return (
        isinstance(value, list)
        and bool(value)
        and all(map(_is_text, value))
        and len(set(value)) == len(value)
    )


def load_reference_readings(path: Path) -> list[dict]:
    """Read and check a readings record; an absent file means one row each."""
    path = Path(path)
    if path.is_dir():
        path = path / FILENAME
    if not path.exists():
        return []
    record = json.loads(path.read_text(), object_pairs_hook=_no_repeated_names)
    entries = record.get("households") if isinstance(record, dict) else None
    check_readings(entries, path)
    return entries


def reference_sidecar(reference_path: str | Path) -> dict:
    """The sidecar beside a reference CSV, {} where it has none."""
    path = Path(resolve_reference_path(reference_path))
    sidecar = path.with_name(path.name + ".meta.json")
    return json.loads(sidecar.read_text()) if sidecar.exists() else {}


def run_readings(run_dir: Path, sidecar: dict | None = None) -> list[dict]:
    """A run folder's households with several accepted answers, [] where it has none.

    The reference sidecar says whether the run has a readings record: the last
    revision that installed one gives its hash and its counts (``accepted_readings``).
    A record that is missing, lists no household, or isn't the one the sidecar names
    is refused, so a lost file never reads as one answer for each question.
    ``sidecar`` is the parsed one, for a folder whose references have another name
    or whose sidecar is elsewhere. A folder with no sidecar names no record, so it
    can't have one.
    """
    run_dir = Path(run_dir)
    path = run_dir / FILENAME
    if sidecar is None:
        sidecar = reference_sidecar(run_dir / "reference_outputs.csv")
    named = None
    for revision in sidecar.get("revisions") or []:
        named = revision.get("accepted_readings", named)
    if named is None:
        if path.exists():
            raise ReferenceReadingError(
                f"{path}: the reference sidecar names no record"
            )
        return []
    if not path.is_file():
        raise ReferenceReadingError(
            f"{path} is missing, and the reference sidecar names it"
        )
    if hashlib.sha256(path.read_bytes()).hexdigest() != named["sha256"]:
        raise ReferenceReadingError(
            f"{path} is not the record the reference sidecar names"
        )
    entries = load_reference_readings(path)
    counts = {
        "households": len(entries),
        "outputs": sum(len(entry["outputs"]) for entry in entries),
    }
    if counts != {name: named[name] for name in counts}:
        raise ReferenceReadingError(
            f"{path} lists {counts}, and the reference sidecar says otherwise"
        )
    return entries


def check_readings(entries: object, path: object) -> None:
    """Refuse a malformed list of households; ``path`` says where it came from."""
    if not isinstance(entries, list) or not entries:
        raise ReferenceReadingError(f"{path}: 'households' must be a nonempty list")
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != ENTRY_FIELDS:
            raise ReferenceReadingError(
                f"{path}: an entry needs exactly {sorted(ENTRY_FIELDS)}"
            )
        scenario = entry["scenario_id"]
        if not _is_text(scenario) or scenario in seen:
            raise ReferenceReadingError(
                f"{path}: scenario_id {scenario!r} is not text or is listed twice"
            )
        seen.add(scenario)
        problem = _entry_problem(entry)
        if problem:
            raise ReferenceReadingError(f"{path}: {scenario}: {problem}")


def _entry_problem(entry: dict) -> str | None:
    facts, outputs, rows = entry["facts"], entry["outputs"], entry["rows"]
    if not _names(outputs) or outputs != sorted(outputs):
        return "outputs must be different names in alphabetical order"
    if not isinstance(facts, list) or not facts:
        return "facts must be a nonempty list"
    for fact in facts:
        if not isinstance(fact, dict) or set(fact) != FACT_FIELDS:
            return f"a fact needs exactly {sorted(FACT_FIELDS)}"
        readings = fact["readings"]
        if (
            not _is_text(fact["fact"])
            or not isinstance(readings, list)
            or len(readings) < 2
            or any(
                not isinstance(reading, dict)
                or set(reading) != READING_FIELDS
                or not all(map(_is_text, reading.values()))
                for reading in readings
            )
        ):
            return "a fact needs a text and two readings or more, each with a source"
        if not _names(fact["outputs"]) or not set(fact["outputs"]) <= set(outputs):
            return f"{fact['fact']!r} moves an output the household doesn't list"
    if {v for fact in facts for v in fact["outputs"]} != set(outputs):
        return "an output is listed that no fact moves"
    if not isinstance(rows, list) or len(rows) < 2:
        return "a listed household needs two rows or more"
    sizes = [len(fact["readings"]) for fact in facts]
    for row in rows:
        if not isinstance(row, dict) or set(row) != ROW_FIELDS:
            return f"a row needs exactly {sorted(ROW_FIELDS)}"
        picks, values = row["readings"], row["values"]
        if (
            not isinstance(picks, list)
            or len(picks) != len(sizes)
            or any(type(k) is not int or not 0 <= k < n for k, n in zip(picks, sizes))
        ):
            return f"{picks} doesn't name one reading of each fact"
        if not isinstance(values, list) or len(values) != len(outputs):
            return f"row {picks} needs one value for each output"
        for variable, value in zip(outputs, values, strict=True):
            number = isinstance(value, (int, float)) and not isinstance(value, bool)
            if not number or not math.isfinite(value):
                return f"row {picks}: {variable} is not a finite number"
            if variable.endswith("_eligible") and value not in (0, 1):
                return f"row {picks}: {variable} is neither yes nor no"
    if any(rows[0]["readings"]):
        return "the first row must be the first reading of every fact"
    if len({tuple(row["readings"]) for row in rows}) != len(rows):
        return "a combination of readings is listed twice"
    if len({tuple(row["values"]) for row in rows}) != len(rows):
        return "two rows give the same answers"
    for k, variable in enumerate(outputs):
        if len({row["values"][k] for row in rows}) == 1:
            return f"{variable} is the same in every row"
    for k, fact in enumerate(facts):
        if len({row["readings"][k] for row in rows}) == 1:
            return f"{fact['fact']!r} changes nothing"
    # What a reader is told: these facts, and no others, decide this output.
    for k, variable in enumerate(outputs):
        told = [i for i, fact in enumerate(facts) if variable in fact["outputs"]]
        gives: dict[tuple[int, ...], float] = {}
        for row in rows:
            state = tuple(row["readings"][i] for i in told)
            if gives.setdefault(state, row["values"][k]) != row["values"][k]:
                return f"{variable} changes with a fact that doesn't list it"
    return None


def row_name(row: dict) -> str:
    """How a pick names a row: the reading it takes of each fact, in order."""
    picks = row["readings"]
    return "-".join(map(str, picks)) if any(picks) else REFERENCE_READING


def readings_sha256(entries: list[dict]) -> str:
    """The record's fingerprint, whatever its layout on disk."""
    text = json.dumps(entries, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def refuse_readings(reference_path: str | Path, reader: str) -> None:
    """Stop a reader that compares every answer with the reference alone."""
    path = Path(resolve_reference_path(reference_path)).with_name(FILENAME)
    if path.exists():
        raise NotImplementedError(
            f"{reader} scores against the reference alone and can't follow {path}"
        )


def rows_in_other_digits(entry: dict, variable: str, reference: float) -> list[str]:
    """Each later row that gives an output's reference in other digits.

    Another program can write a long decimal with other last digits. The scorer compares
    the numbers themselves, so it would take such a value for another right answer.
    """
    spot = entry["outputs"].index(variable)
    return [
        f"row {row['readings']} gives {row['values'][spot]!r}, the reference in other "
        f"digits. Use {reference!r}"
        for row in entry["rows"][1:]
        if row["values"][spot] != reference
        and math.isclose(row["values"][spot], reference, rel_tol=1e-12, abs_tol=1e-9)
    ]


def verify_readings_against_reference(
    reference: pd.DataFrame, readings: list[dict]
) -> None:
    """Every listed output is scored, each first row is the reference's own, and a
    later row that repeats the reference gives the same number."""
    values = {
        (str(s), str(v)): float(x)
        for s, v, x in zip(
            reference["scenario_id"],
            reference["variable"],
            reference["value"],
            strict=True,
        )
    }
    # All of them at once, so that nobody mends one row and builds again for the next.
    problems = []
    for entry in readings:
        scenario = str(entry["scenario_id"])
        first = entry["rows"][0]["values"]
        for variable, value in zip(entry["outputs"], first, strict=True):
            name = f"{scenario}/{variable}"
            own = values.get((scenario, variable))
            if own is None:
                problems.append(f"{name} is not a scored reference output")
                continue
            if own != value:
                problems.append(
                    f"{name}: the first row gives {value!r}, the reference {own!r}"
                )
            problems += [
                f"{name}: {problem}"
                for problem in rows_in_other_digits(entry, variable, own)
            ]
    if problems:
        raise ReferenceReadingError("\n".join(problems))


def pick_readings(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    readings: list[dict],
    weights: dict[tuple[str, str], Fraction],
    exact_hits,
) -> pd.DataFrame:
    """The row each model is scored under, for the households with several.

    ``weights`` say what each output is worth beside the others of its household,
    as exact fractions, so that equal sums tie. ``exact_hits`` is the headline's
    rule for one output and one answer, ``(variable, truths, answer) -> array of
    booleans``, with NaN for a blank answer. An output every row agrees on earns the
    same under each, so only the listed outputs decide.
    """
    verify_readings_against_reference(ground_truth, readings)
    listed = {str(entry["scenario_id"]) for entry in readings}
    kept = predictions[predictions["scenario_id"].astype(str).isin(listed)]
    answers = {
        (str(m), str(s), str(v)): float("nan") if pd.isna(p) else float(p)
        for m, s, v, p in zip(
            kept["model"],
            kept["scenario_id"],
            kept["variable"],
            kept["prediction"],
            strict=True,
        )
    }
    models = sorted(predictions["model"].dropna().astype(str).unique())
    rows = []
    for entry in readings:
        scenario, outputs = str(entry["scenario_id"]), entry["outputs"]
        worth = [weights.get((scenario, v), Fraction(0)) for v in outputs]
        # The same comparison in whole numbers.
        unit = math.lcm(*(w.denominator for w in worth))
        worth = [int(w * unit) for w in worth]
        columns = []
        for k, variable in enumerate(outputs):
            values = np.array([row["values"][k] for row in entry["rows"]], dtype=float)
            # Each different value once, and which of them each row holds.
            columns.append((variable, *np.unique(values, return_inverse=True)))
        for model in models:
            hits = [
                exact_hits(v, values, answers.get((model, scenario, v), np.nan))[holds]
                for v, values, holds in columns
            ]
            best = entry["rows"][_best_row(hits, worth)]
            rows.append((model, scenario, row_name(best)))
    order = {
        scenario: k for k, scenario in enumerate(e["scenario_id"] for e in readings)
    }
    rows.sort(key=lambda r: (r[0], order[r[1]]))
    picks = pd.DataFrame(rows, columns=["model", "scenario_id", "reading"])
    return picks.assign(readings_sha256=readings_sha256(readings))


def _best_row(hits: list[np.ndarray], worth: list[int]) -> int:
    """The first of the rows that earn the most.

    ``hits`` says, for each output in alphabetical order, which rows credit it. Of
    two rows that earn the same, the one that credits the earlier output wins.
    """
    # Each row's hits as one number, the first output its highest digit. It is
    # squeezed to its rank before it can outgrow the integer, which keeps the order.
    code = np.zeros(len(hits[0]), dtype=np.int64)
    telling = [(hit, w) for hit, w in zip(hits, worth, strict=True) if hit.any()]
    for k, (hit, _) in enumerate(telling):
        if k and k % 30 == 0:
            code = np.unique(code, return_inverse=True)[1].astype(np.int64)
        code = 2 * code + hit
    _, first = np.unique(code, return_index=True)
    earned = [0] * len(first)
    for hit, w in telling:
        earned = [e + w if h else e for e, h in zip(earned, hit[first].tolist())]
    most = max(earned)
    # The codes come in rising order, so the last of the best is the one to take.
    return int(first[max(k for k, e in enumerate(earned) if e == most)])


def _row_values(entry: dict, names: set[str]) -> dict[tuple[str, str, str], float]:
    """The named rows' values, by household, row name and output."""
    scenario = str(entry["scenario_id"])
    return {
        (scenario, row_name(row), variable): float(value)
        for row in entry["rows"]
        if row_name(row) in names
        for variable, value in zip(entry["outputs"], row["values"], strict=True)
    }


def apply_readings(
    merged: pd.DataFrame, picks: pd.DataFrame, readings: list[dict]
) -> pd.DataFrame:
    """``merged`` with each answer's ``value`` from its model's row.

    ``merged`` has one line per model, scenario and variable. ``reference_value``
    keeps the reference's own value and ``reading`` names the pick. The order and
    index stay as they are, and with no readings the values do not change.
    """
    picked = {
        (str(m), str(s)): r
        for m, s, r in zip(
            picks["model"], picks["scenario_id"], picks["reading"], strict=True
        )
    }
    names: dict[str, set[str]] = {}
    for (_, scenario), name in picked.items():
        names.setdefault(scenario, set()).add(name)
    values: dict[tuple[str, str, str], float] = {}
    for entry in readings:
        values |= _row_values(entry, names.get(str(entry["scenario_id"]), set()))
    listed = {str(entry["scenario_id"]) for entry in readings}
    out = merged.copy()
    out["reference_value"] = out["value"]
    pairs = [(str(m), str(s)) for m, s in zip(out["model"], out["scenario_id"])]
    unpicked = {p for p in pairs if p[1] in listed} - picked.keys()
    if unpicked:
        raise ReferenceReadingError(f"no reading picked for {sorted(unpicked)[:5]}")
    out["reading"] = [picked.get(pair, REFERENCE_READING) for pair in pairs]
    if values:
        out["value"] = [
            values.get((str(s), r, str(v)), x)
            for s, r, v, x in zip(
                out["scenario_id"],
                out["reading"],
                out["variable"],
                out["value"],
                strict=True,
            )
        ]
    return out


@dataclass(frozen=True)
class AcceptedReadings:
    """A readings record and the one row each model is scored under."""

    entries: list[dict]
    picks: pd.DataFrame

    def __post_init__(self) -> None:
        """The picks were made from this very record, and each is a row of it."""
        if not self.entries:
            raise ReferenceReadingError("a readings record lists no household")
        made_from = set(self.picks.get("readings_sha256", pd.Series([None])))
        if made_from - {readings_sha256(self.entries)}:
            raise ReferenceReadingError("the picks come from another readings record")
        offered = {
            (str(entry["scenario_id"]), row_name(row))
            for entry in self.entries
            for row in entry["rows"]
        }
        made = list(zip(self.picks["scenario_id"], self.picks["reading"], strict=True))
        if not set(made) <= offered:
            raise ReferenceReadingError(
                f"picked but not accepted: {sorted(set(made) - offered, key=str)[:5]}"
            )
        if self.picks.duplicated(["model", "scenario_id"]).any():
            raise ReferenceReadingError("a model has two picks for a household")

    def score_against(self, merged: pd.DataFrame) -> pd.DataFrame:
        """``merged`` with each answer's ``value`` from its model's row."""
        return apply_readings(merged, self.picks, self.entries)

    def other_picks(self) -> dict[str, dict[str, str]]:
        """Each model's picks that differ from the reference's own row."""
        out: dict[str, dict[str, str]] = {}
        columns = self.picks[["model", "scenario_id", "reading"]]
        for model, scenario, reading in columns.itertuples(index=False):
            if reading != REFERENCE_READING:
                out.setdefault(str(model), {})[str(scenario)] = str(reading)
        return out


def _picked_rows(picks: dict[str, dict[str, str]]) -> dict[str, set[str]]:
    """The rows some model is scored under, by household."""
    out: dict[str, set[str]] = {}
    for own in picks.values():
        for scenario, name in own.items():
            out.setdefault(scenario, set()).add(name)
    return out


def reference_readings_payload(
    entries: list[dict], picks: dict[str, dict[str, str]]
) -> list[dict]:
    """The record as the dashboard publishes it: each open fact, every answer
    accepted for each output, the reference's own first, and the rows that some
    model is scored under. The whole table of rows stays in the frozen run."""
    picked = _picked_rows(picks)
    return [
        {
            "scenarioId": str(entry["scenario_id"]),
            "facts": [
                {
                    "fact": fact["fact"],
                    "outputs": list(fact["outputs"]),
                    "readings": [dict(reading) for reading in fact["readings"]],
                }
                for fact in entry["facts"]
            ],
            "rowCount": len(entry["rows"]),
            "acceptedValues": {
                variable: list(
                    dict.fromkeys(float(row["values"][k]) for row in entry["rows"])
                )
                for k, variable in enumerate(entry["outputs"])
            },
            "pickedRows": {
                row_name(row): {
                    variable: float(value)
                    for variable, value in zip(
                        entry["outputs"], row["values"], strict=True
                    )
                }
                for row in entry["rows"]
                if row_name(row) in picked.get(str(entry["scenario_id"]), ())
            },
        }
        for entry in entries
    ]


def verify_payload_readings(payload: dict, folder: Path) -> None:
    """Refuse a run folder whose readings record is not the one its payload shows,
    so a record that has gone missing never turns into ordinary scoring."""
    shown = payload.get("referenceReadings") or []
    entries = load_reference_readings(folder)
    if reference_readings_payload(entries, payload.get("readingPicks") or {}) != shown:
        raise ReferenceReadingError(
            f"{folder}: {FILENAME} is not the record the payload was scored with"
        )


# What a payload scored under several accepted answers says of them.
PAYLOAD_NAMES = ("referenceReadings", "readingPicks", "zeroAcceptedValues")


def _amount_problem(variable: str, value: object) -> str | None:
    """Why a published value can't be an answer to ``variable``. Python counts true
    as 1 and false as 0, so an equality test alone would let either through."""
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if not number or not math.isfinite(value):
        return f"{value!r} is not a finite number"
    if metric_type_for_output(variable) == "binary" and value not in (0, 1):
        return f"{value!r} is not 0 or 1, the two answers to a yes-or-no output"
    return None


def published_amount_problems(payload: dict) -> list[str]:
    """Each scored answer in a payload that its own readings do not give.

    A cell carries ``acceptedValue`` exactly when the row its model is scored
    under gives another value than the reference, and then it is that value.
    Where the payload has several accepted answers, every value it gives for one
    must be a number, a yes-or-no output's 0 or 1, and every model's cell must name
    the same reference.
    """
    cells = [
        (str(model), str(scenario), str(variable), cell)
        for scenario, outputs in payload["scenarioPredictions"].items()
        if isinstance(outputs, dict)
        for variable, by_model in outputs.items()
        if isinstance(by_model, dict)
        for model, cell in by_model.items()
        if isinstance(cell, dict) and "groundTruth" in cell
    ]
    try:
        entries = {e["scenarioId"]: e for e in payload.get("referenceReadings") or []}
        picks = {
            (model, scenario): name
            for model, own in (payload.get("readingPicks") or {}).items()
            for scenario, name in own.items()
        }
        accepted = {
            (scenario, variable): values
            for scenario, entry in entries.items()
            for variable, values in entry["acceptedValues"].items()
        }
        rows = {
            (scenario, name): values
            for scenario, entry in entries.items()
            for name, values in entry["pickedRows"].items()
        }
        zeros = {
            (scenario, variable): value
            for scenario, values in (payload.get("zeroAcceptedValues") or {}).items()
            for variable, value in values.items()
        }
        stated = [
            (f"referenceReadings.{scenario}.{variable}", variable, value)
            for (scenario, variable), listed in accepted.items()
            for value in listed
        ]
        stated += [
            (f"referenceReadings.{scenario}.{name}.{variable}", variable, value)
            for (scenario, name), row in rows.items()
            for variable, value in row.items()
        ]
        stated += [
            (f"zeroAcceptedValues.{scenario}.{variable}", variable, value)
            for (scenario, variable), value in zeros.items()
        ]
        if any(name in payload for name in PAYLOAD_NAMES):
            stated += [
                (f"scenarioPredictions.{s}.{v}.{model}: {name}", v, cell[name])
                for model, s, v, cell in cells
                for name in ("groundTruth", "acceptedValue")
                if name in cell
            ]
        # The comparisons below are of numbers only.
        problems = [
            f"{where}: {problem}"
            for where, variable, value in stated
            if (problem := _amount_problem(variable, value))
        ]
        if problems:
            return problems
        problems = [
            f"referenceReadings.{scenario}: row {name!r} gives {variable} a value "
            "that isn't accepted"
            for (scenario, name), values in rows.items()
            for variable, value in values.items()
            if value not in accepted[scenario, variable]
        ]
        problems += [
            f"referenceReadings.{scenario}: row {name!r} isn't complete"
            for (scenario, name), values in rows.items()
            if set(values) != set(entries[scenario]["acceptedValues"])
        ]
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        return [f"referenceReadings and readingPicks can't be read: {error!r}"]
    answered = {(model, scenario) for model, scenario, _, _ in cells}
    problems += [
        f"readingPicks.{model}.{scenario}: {name!r} is not a published row"
        for (model, scenario), name in picks.items()
        if (scenario, name) not in rows or (model, scenario) not in answered
    ]
    seen: dict[tuple[str, str], float] = {}
    for model, scenario, variable, cell in cells:
        reference = cell["groundTruth"]
        first = seen.setdefault((scenario, variable), reference)
        if stated and first != reference:
            problems.append(
                f"scenarioPredictions.{scenario}.{variable}.{model}: groundTruth is "
                f"{reference!r}, and another model's is {first!r}"
            )
        row = rows.get((scenario, picks.get((model, scenario))), {})
        value = row.get(variable, reference)
        moved = value != reference
        if ("acceptedValue" in cell) != moved or (
            moved and (cell["acceptedValue"] != value or cell.get("scored") is False)
        ):
            problems.append(
                f"scenarioPredictions.{scenario}.{variable}.{model}: scored against "
                f"{cell.get('acceptedValue', reference)!r}, and its row gives {value!r}"
            )
    problems += [
        f"referenceReadings.{scenario}.{variable} has no answers"
        for scenario, variable in sorted(accepted.keys() - seen.keys())
    ]
    problems += [
        f"referenceReadings.{scenario}.{variable}: the first accepted value isn't "
        f"the reference {seen[scenario, variable]!r}"
        for (scenario, variable), listed in accepted.items()
        if (scenario, variable) in seen and listed[:1] != [seen[scenario, variable]]
    ]
    problems += [
        f"zeroAcceptedValues.{scenario}.{variable}: {value!r} is not another "
        "accepted value than the reference"
        for (scenario, variable), value in zeros.items()
        if value not in accepted.get((scenario, variable), [])[1:]
    ]
    return problems
