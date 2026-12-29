"""Recount the board's exact scores without PolicyBench's scoring code.

A payload's scores come from :mod:`policybench.analysis`, and so do the checks
that rebuild it, so a mistake in that module would pass them all. This module
writes the published rule a second time, from the methodology page:

* an eligibility answer must equal the reference, and a dollar answer must be
  within $1 of it; a blank answer is a miss, and one that is neither a blank nor a
  finite number stops the count;
* each household's scored outputs share its weight by output group, where a
  group's weight is its share in ``population_weights.json``, split evenly
  between the household's outputs in that group;
* a household counts equally with every other household, and an output the run's
  exclusion record lists counts for no model. A household left with nothing to
  score stops the count, since it would drop out of every model's average;
* where the run's readings record lists several rows of answers for a household,
  a model's answers there are counted under the one row that gives it the most
  weight, and among equals the row that credits the alphabetically first outputs,
  then the one listed first.

For the models a caller names, it also adds up the cost and tokens saved beside
their answers.

It reads only the saved files (answers, reference values, exclusion record and
population weights) and imports nothing from PolicyBench, so the two counts
share data and no code. ``tests/test_recount.py`` checks the imports, the fixed
examples and planted errors.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import re
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

WEIGHTS_FILE = Path(__file__).with_name("population_weights.json")
REFERENCE_FILE = "reference_outputs.csv"
EXCLUSIONS_FILE = "reference_exclusions.json"
READINGS_FILE = "reference_readings.json"
SCENARIOS_FILE = "scenarios.csv"
# The published name of the row that holds the reference's own answers.
OWN_SET = "reference"
ANSWER_FILES = ("predictions.csv", "predictions.csv.gz")

# Published scores are percentages. The two counts add the same terms in
# another order, so they agree to rounding error and no further.
SCORE_TOLERANCE = 1e-9
WEIGHT_TOLERANCE = 1e-9
DOLLAR_TOLERANCE = 1
COST_TOLERANCE = 1e-6
# A run splits each call's tokens over its rows, and the export drops whatever is
# left over the whole tokens of the sum.
TOKEN_TOLERANCE = 1.0
PERSON_OUTPUT = re.compile(r"(?:head|spouse|child\d+|dependent\d+)_(.+)")
NUMBER = re.compile(r"\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?\s*", re.ASCII)
# What pandas, the package's reader, takes for a missing number.
BLANKS = frozenset(
    "|#N/A|#N/A N/A|#NA|-1.#IND|-1.#QNAN|-NaN|-nan|1.#IND|1.#QNAN|<NA>|N/A|NA|NULL|NaN"
    "|None|n/a|nan|null".split("|")
)

Key = tuple[str, str]


class RecountError(ValueError):
    """The published numbers differ from the recount, or cannot be recounted."""


@dataclass(frozen=True)
class Recount:
    """One board's scores and denominators, counted from the saved files."""

    households: int
    weights: dict[Key, float]
    group_weights: dict[str, float]
    scores: dict[str, float]
    answered: dict[str, int]
    against: dict[str, dict[Key, float]]
    picks: dict[str, dict[str, str]]
    zero_against: dict[Key, float]


def output_group(variable: str) -> str:
    """The weight group of an output: one group for each per-person question."""
    match = PERSON_OUTPUT.fullmatch(variable)
    return f"person_{match.group(1)}" if match else variable


def as_number(value) -> float | None:
    """The finite number a saved cell holds, or None for a blank or text."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def as_answer(cell: str | None) -> float | None:
    """The finite number a saved answer is, or None for a blank. A run writes nothing
    else, so anything else is refused."""
    if (cell or "") in BLANKS:
        return None
    number = as_number(cell) if NUMBER.fullmatch(cell) else None
    if number is None:
        raise RecountError(f"A saved answer is {cell!r}: no finite number and no blank")
    return number


def is_hit(variable: str, reference: float, answer: float | None) -> bool:
    """Whether an answer is correct under the published rule."""
    if variable.endswith("_eligible"):
        if reference not in (0, 1):
            raise RecountError(f"{variable}: the reference {reference} is not 0 or 1")
        return answer is not None and answer == reference
    # The amounts as written and in whole fractions, so that exactly $1 away counts.
    return (
        answer is not None
        and abs(Fraction(repr(reference)) - Fraction(repr(answer))) <= DOLLAR_TOLERANCE
    )


def population_group_weights(
    groups: set[str], path: Path = WEIGHTS_FILE, country: str = "us"
) -> dict[str, Fraction]:
    """The population weight of each output group on the board, summing to 1. They
    are taken as the decimals the file has, so that 0.1 + 0.3 is 0.4 exactly."""
    published = json.loads(path.read_text(), parse_float=Decimal)
    published = published["countries"][country]["weights"]["household"]
    missing = sorted(g for g in groups if as_number(published.get(g)) is None)
    if missing:
        raise RecountError(f"No population weight for output groups {missing}")
    worth = {g: Fraction(published[g]) for g in sorted(groups)}
    total = sum(worth.values())
    if total <= 0 or min(worth.values()) < 0:
        raise RecountError("The output groups' population weights are not positive")
    return {g: w / total for g, w in worth.items()}


def output_weights(scored, group_weights: dict[str, Fraction]) -> dict[Key, Fraction]:
    """Each scored output's share of a model's score; the shares sum to 1."""
    by_household = defaultdict(list)
    for scenario, variable in scored:
        by_household[scenario].append(variable)
    shares = {}
    for scenario, variables in by_household.items():
        size = Counter(map(output_group, variables))
        shares[scenario] = {
            v: Fraction(group_weights[output_group(v)]) / size[output_group(v)]
            for v in variables
        }
    whole = {scenario: sum(row.values()) for scenario, row in shares.items()}
    empty = sorted(scenario for scenario, total in whole.items() if total <= 0)
    if empty:
        raise RecountError(f"Nothing that is scored has any weight in {empty[:5]}")
    return {
        (scenario, variable): share / whole[scenario] / len(shares)
        for scenario, row in shares.items()
        for variable, share in row.items()
    }


def _rows(source) -> csv.DictReader:
    """A saved file's rows, if it names each column once: csv would keep the last of two
    with one name. Names that differ only in the spaces or the byte-order mark around
    them count as one. Each file is opened as utf-8-sig, which leaves out a mark at the
    start, as pandas does."""
    rows = csv.DictReader(source)
    names = [name.replace("\ufeff", "").strip() for name in rows.fieldnames or []]
    if len(set(names)) < len(names):
        raise RecountError(f"A saved file names a column twice: {names}")
    return rows


def read_reference(path: Path) -> dict[Key, float]:
    """The reference value of every output, refusing a repeat or a blank."""
    with path.open(newline="", encoding="utf-8-sig") as source:
        rows = list(_rows(source))
    values = {(r["scenario_id"], r["variable"]): as_number(r["value"]) for r in rows}
    if not rows or len(values) != len(rows):
        raise RecountError(f"{path.name} is empty or repeats an output")
    blank = sorted(k for k, v in values.items() if v is None)
    if blank:
        raise RecountError(f"{path.name} has no value for {blank[:5]}")
    return values


def household_problems(path: Path, reference: dict[Key, float], country: dict) -> list:
    """Whether the run's scenario file, its reference and the payload name the same
    households."""
    with path.open(newline="", encoding="utf-8-sig") as source:
        rows = [row["scenario_id"] for row in _rows(source)]
    listed = set(rows)
    named = {
        "the scenario file names one twice": len(listed) != len(rows),
        "reference": listed ^ {scenario for scenario, _ in reference},
        "payload's scenarios": listed ^ set(country["scenarios"]),
    }
    return [
        f"households, {where}: {sorted(odd)[:5] if isinstance(odd, set) else rows[:5]}"
        for where, odd in named.items()
        if odd
    ]


def read_exclusions(path: Path) -> set[Key]:
    """The outputs the run's exclusion record takes out of scoring."""
    entries = json.loads(path.read_text())["exclusions"]
    keys = {(e["scenario_id"], e["variable"]) for e in entries}
    if len(keys) != len(entries):
        raise RecountError(f"{path.name} lists an output twice")
    return keys


def _each_name_once(pairs: list) -> dict:
    if len(dict(pairs)) != len(pairs):
        raise RecountError(f"A name is given twice among {[k for k, _ in pairs][:9]}")
    return dict(pairs)


def read_readings(path: Path) -> list[dict]:
    """The run's readings record, or an empty list where the run has none."""
    if not path.is_file():
        return []
    return json.loads(path.read_text(), object_pairs_hook=_each_name_once)["households"]


def accepted_rows(
    record: list[dict], scored: dict[Key, float]
) -> dict[str, tuple[list[str], list[tuple[str, tuple[float, ...]]]]]:
    """Each listed household's outputs in alphabetical order and its accepted rows
    of answers by name, the reference's own row first.

    The first row has to hold the reference's own numbers, to the last digit.
    """
    table: dict[str, tuple[list[str], list[tuple[str, tuple[float, ...]]]]] = {}
    for entry in record:
        scenario, outputs = entry["scenario_id"], entry["outputs"]
        rows = []
        for row in entry["rows"]:
            taken = row["readings"]
            name = "-".join(str(k) for k in taken) if any(taken) else OWN_SET
            rows.append((name, tuple(as_number(x) for x in row["values"])))
        if scenario in table or len(dict(rows)) != len(rows) or len(rows) < 2:
            raise RecountError(f"The readings record repeats or empties {scenario}")
        if outputs != sorted(set(outputs)) or any(
            None in values or len(values) != len(outputs) for _, values in rows
        ):
            raise RecountError(f"The readings record has a bad row for {scenario}")
        unknown = [v for v in outputs if (scenario, v) not in scored]
        if unknown:
            raise RecountError(f"{scenario}: the readings list unscored {unknown[:5]}")
        own = tuple(scored[scenario, v] for v in outputs)
        name, first = rows[0]
        if name != OWN_SET or first != own:
            raise RecountError(f"{scenario}: the first row isn't the reference's own")
        flags = [k for k, v in enumerate(outputs) if v.endswith("_eligible")]
        if any(values[k] not in (0, 1) for _, values in rows for k in flags):
            raise RecountError(f"{scenario}: an eligibility answer is not 0 or 1")
        table[scenario] = outputs, rows
    return table


def _credited(variable: str, answer: float | None, values, written) -> list[float]:
    """Which of an output's different values an answer is right about, by
    ``is_hit``'s rule. ``values`` rise, and ``written`` are the same as fractions."""
    if answer is None:
        return []
    if variable.endswith("_eligible"):
        return [value for value in values if value == answer]
    given = Fraction(repr(answer))
    low = bisect_left(written, given - DOLLAR_TOLERANCE)
    return values[low : bisect_right(written, given + DOLLAR_TOLERANCE)]


def references_by_model(
    scored: dict[Key, float],
    weights: dict[Key, Fraction],
    answers: dict[str, dict[Key, float | None]],
    table: dict[str, tuple[list[str], list[tuple[str, tuple[float, ...]]]]],
) -> tuple[dict[str, dict[Key, float]], dict[str, dict[str, str]]]:
    """The values each model's answers are counted against, and the rows they come
    from, where a row isn't the reference's own.

    A model gets the row that earns it the most weight in the household. Among
    equals it is the row that credits the alphabetically first outputs, then the
    first listed.
    """
    against = {model: dict(scored) for model in answers}
    picks: dict[str, dict[str, str]] = {}
    for scenario, (outputs, rows) in table.items():
        worth = [weights.get((scenario, v), Fraction(0)) for v in outputs]
        # Each output's different values, and the rows that hold each.
        held = []
        for k in range(len(outputs)):
            where: dict[float, list[int]] = defaultdict(list)
            for at, (_, values) in enumerate(rows):
                where[values[k]].append(at)
            values = sorted(where)
            held.append((values, [Fraction(repr(x)) for x in values], where))
        for model, given in answers.items():
            # The outputs each row is credited with, a binary digit for each and the
            # alphabetically first the highest. A row not in it is credited with none.
            credit: dict[int, int] = {}
            for k, (variable, (values, written, where)) in enumerate(
                zip(outputs, held, strict=True)
            ):
                digit = 1 << (len(outputs) - 1 - k)
                for value in _credited(
                    variable, given[scenario, variable], values, written
                ):
                    for at in where[value]:
                        credit[at] = credit.get(at, 0) | digit
            first_with: dict[int, int] = {}
            for at in sorted(credit):
                first_with.setdefault(credit[at], at)
            best = max(
                first_with,
                key=lambda credited: (
                    sum(w for w, hit in zip(worth, _digits(credited, worth)) if hit),
                    credited,
                ),
                default=None,
            )
            name, values = rows[0 if best is None else first_with[best]]
            against[model].update(
                {(scenario, v): x for v, x in zip(outputs, values, strict=True)}
            )
            if name != OWN_SET:
                picks.setdefault(model, {})[scenario] = name
    return against, picks


def _digits(credited: int, outputs: list) -> list[bool]:
    """A row's credit, output by output."""
    return [credited >> k & 1 == 1 for k in reversed(range(len(outputs)))]


def published_record(record: list[dict], picks: dict[str, dict[str, str]]) -> list:
    """What the payload should say about each listed household: its open facts,
    every accepted answer to each output, and the rows some model is scored under."""
    out = []
    for entry in record:
        scenario, outputs, rows = entry["scenario_id"], entry["outputs"], entry["rows"]
        used = {own.get(scenario) for own in picks.values()}
        named = {"-".join(str(k) for k in row["readings"]): row for row in rows}
        out.append(
            {
                "scenarioId": scenario,
                "facts": entry["facts"],
                "rowCount": len(rows),
                "acceptedValues": {
                    v: list(dict.fromkeys(row["values"][k] for row in rows))
                    for k, v in enumerate(outputs)
                },
                "pickedRows": {
                    name: dict(zip(outputs, row["values"], strict=True))
                    for name, row in named.items()
                    if name in used
                },
            }
        )
    return out


def read_answers(
    folder: Path, usage: dict[tuple[str, str], list[float]] | None = None
) -> dict[str, dict[Key, float | None]]:
    """Every model's saved answers by output, refusing a repeated row.

    ``usage`` collects each model's saved costs and token counts, by column.
    """
    path = next((folder / n for n in ANSWER_FILES if (folder / n).is_file()), None)
    if path is None:
        raise RecountError(f"{folder.name} holds no saved answers")
    # Saved rows carry whole explanations, which can pass csv's default limit.
    csv.field_size_limit(sys.maxsize)
    opener = gzip.open if path.suffix == ".gz" else open
    answers: dict[str, dict[Key, float | None]] = defaultdict(dict)
    with opener(path, "rt", newline="", encoding="utf-8-sig") as source:
        for row in _rows(source):
            key = row["scenario_id"], row["variable"]
            if key in answers[row["model"]]:
                raise RecountError(f"{row['model']} has two rows for {key}")
            answers[row["model"]][key] = as_answer(row["prediction"])
            for column in ("total_cost_usd", "total_tokens"):
                value = as_number(row.get(column))
                if usage is not None and value is not None:
                    usage.setdefault((row["model"], column), []).append(value)
    return dict(answers)


def recount(
    reference: dict[Key, float],
    excluded: set[Key],
    answers: dict[str, dict[Key, float | None]],
    weights_path: Path = WEIGHTS_FILE,
    record: list[dict] | None = None,
) -> Recount:
    """Score every model from the saved answers."""
    if not excluded <= reference.keys():
        raise RecountError(
            f"Excluded outputs have no reference: {sorted(excluded - reference.keys())}"
        )
    scored = {k: v for k, v in reference.items() if k not in excluded}
    if not scored or not answers:
        raise RecountError("There is nothing to score")
    for model, given in answers.items():
        if given.keys() != reference.keys():
            odd = sorted(given.keys() ^ reference.keys())
            raise RecountError(f"{model} lacks or adds rows for {odd[:5]}")
    unscored = sorted({s for s, _ in reference} - {s for s, _ in scored})
    if unscored:
        raise RecountError(f"Every answer is excluded in {unscored[:5]}")
    groups = population_group_weights(
        {output_group(v) for _, v in scored}, weights_path
    )
    weights = output_weights(scored, groups)
    table = accepted_rows(record or [], scored)
    against, picks = references_by_model(scored, weights, answers, table)
    zeros = {"": dict.fromkeys(scored, 0.0)}
    zero_against = references_by_model(scored, weights, zeros, table)[0][""]
    return Recount(
        households=len({scenario for scenario, _ in weights}),
        weights={key: float(weight) for key, weight in weights.items()},
        group_weights={group: float(weight) for group, weight in groups.items()},
        scores={
            model: 100
            * math.fsum(
                float(weight)
                for key, weight in weights.items()
                if is_hit(key[1], against[model][key], given[key])
            )
            for model, given in answers.items()
        },
        answered={
            model: sum(given[key] is not None for key in scored)
            for model, given in answers.items()
        },
        against=against,
        picks=picks,
        zero_against=zero_against,
    )


def _same_cell(published, saved: float | None, exactly: bool = False) -> bool:
    """Whether a payload cell holds a saved value, give or take the last bits.

    The boards before version 1.2 were exported with pandas' fast reader, which can
    move the last bit or two of a long decimal. A yes or no has no such digits, and a
    board with a readings record was exported by the exact reader, so those are
    compared ``exactly``. The app takes numbers alone: false is no 0 here.
    """
    if published is None or saved is None:
        return published is saved
    if isinstance(published, bool) or not isinstance(published, (int, float)):
        return False
    if exactly:
        return published == saved
    return math.isclose(published, saved, rel_tol=1e-12, abs_tol=1e-9)


def _same_json(published, counted) -> bool:
    """Equal all the way down, with false no 0 and a text no number."""
    if isinstance(counted, dict):
        return (
            isinstance(published, dict)
            and published.keys() == counted.keys()
            and all(_same_json(published[k], x) for k, x in counted.items())
        )
    if isinstance(counted, list):
        return (
            isinstance(published, list)
            and len(published) == len(counted)
            and all(map(_same_json, published, counted))
        )
    kinds = {isinstance(x, bool) for x in (published, counted)}
    return len(kinds) == 1 and published == counted


def _differs(published, counted: float, tolerance: float) -> bool:
    value = None if isinstance(published, bool) else as_number(published)
    return value is None or not abs(value - counted) <= tolerance


def usage_problems(
    country: dict,
    usage: dict[tuple[str, str], list[float]],
    models: tuple[str, ...],
    households: int,
) -> list[str]:
    """Each published cost or token count of ``models`` that isn't what their
    saved rows add up to. A model whose rows save none has no count to publish."""
    rows = {row["model"]: row for row in country["modelStats"]}
    problems = []
    for model in models:
        cost, tokens = (
            math.fsum(usage.get((model, column), [math.nan]))
            for column in ("total_cost_usd", "total_tokens")
        )
        for field, value, tolerance in (
            ("costUsd", cost, COST_TOLERANCE),
            ("costPerHousehold", cost / households, COST_TOLERANCE),
            ("totalTokens", tokens, TOKEN_TOLERANCE),
        ):
            published = rows.get(model, {}).get(field)
            if _differs(published, value, tolerance):
                problems.append(
                    f"modelStats {model}.{field}: {published} published, the saved "
                    f"rows add up to {value}"
                )
    return problems


def readings_problems(
    country: dict, reference: dict[Key, float], counted: Recount, record: list[dict]
) -> list[str]:
    """Each statement about accepted readings that the record or the count
    contradicts. A run with no record must publish none of them."""
    names = "referenceReadings", "readingPicks", "zeroAcceptedValues"
    if not record:
        return [f"{n} is published without a record" for n in names if n in country]
    zeros: dict[str, dict[str, float]] = {}
    for (scenario, variable), value in counted.zero_against.items():
        # Another row can hold the reference's own value, off in the last bits.
        if not _same_cell(value, reference[scenario, variable]):
            zeros.setdefault(scenario, {})[variable] = value
    expected = published_record(record, counted.picks), counted.picks, zeros
    return [
        f"{name} is not what the record and the saved answers give"
        for name, value in zip(names, expected, strict=True)
        if not _same_json(country.get(name), value)
    ]


def payload_problems(
    country: dict,
    reference: dict[Key, float],
    excluded: set[Key],
    answers: dict[str, dict[Key, float | None]],
    weights_path: Path = WEIGHTS_FILE,
    record: list[dict] | None = None,
    counted: Recount | None = None,
) -> list[str]:
    """Each published score, weight or denominator the recount contradicts.
    ``counted`` is the recount of these files, where the caller has made it."""
    if counted is None:
        counted = recount(reference, excluded, answers, weights_path, record)
    problems: list[str] = []

    problems += readings_problems(country, reference, counted, record or [])
    listed = [(e["scenarioId"], e["variable"]) for e in country["referenceExclusions"]]
    if len(listed) != len(set(listed)) or set(listed) != excluded:
        problems.append(
            "referenceExclusions lists other outputs than the exclusion record: "
            f"{sorted(set(listed) ^ excluded)[:5]}"
        )

    published = country["globalWeights"]["household"]
    if published.keys() != counted.group_weights.keys():
        problems.append(
            "globalWeights.household covers other output groups: "
            f"{sorted(published.keys() ^ counted.group_weights.keys())}"
        )
    problems += [
        f"globalWeights.household.{group}: {published[group]} published, "
        f"{weight} counted"
        for group, weight in counted.group_weights.items()
        if group in published and _differs(published[group], weight, WEIGHT_TOLERANCE)
    ]

    rows = {row["model"]: row for row in country["modelStats"]}
    if len(rows) != len(country["modelStats"]) or rows.keys() != answers.keys():
        problems.append(
            "modelStats and the saved answers name other models: "
            f"{sorted(rows.keys() ^ answers.keys())}"
        )
    scored = len(reference) - len(excluded)
    for model in sorted(rows.keys() & answers.keys()):
        for field, value, tolerance in (
            ("exact", counted.scores[model], SCORE_TOLERANCE),
            ("n", scored, 0),
            ("nParsed", counted.answered[model], 0),
        ):
            if _differs(rows[model].get(field), value, tolerance):
                problems.append(
                    f"modelStats {model}.{field}: {rows[model].get(field)} "
                    f"published, {value} counted"
                )

    cells = {
        (scenario, variable): models
        for scenario, variables in country["scenarioPredictions"].items()
        for variable, models in variables.items()
    }
    if cells.keys() != reference.keys():
        problems.append(
            "scenarioPredictions covers other outputs: "
            f"{sorted(cells.keys() ^ reference.keys())[:5]}"
        )
    for key in sorted(cells.keys() & reference.keys()):
        if cells[key].keys() != answers.keys():
            problems.append(
                f"{key} names other models: "
                f"{sorted(cells[key].keys() ^ answers.keys())}"
            )
        for model in sorted(cells[key].keys() & answers.keys()):
            cell, answer = cells[key][model], answers[model][key]
            value = counted.against[model].get(key, reference[key])
            hit = 100.0 * is_hit(key[1], value, answer)
            flag = bool(record) or key[1].endswith("_eligible")
            exact = cell.get("exact")
            if (
                cell.get("scored") is not (key not in excluded)
                or not _same_cell(cell.get("groundTruth"), reference[key], flag)
                or not _same_cell(
                    cell.get("acceptedValue", reference[key]), value, flag
                )
                or not _same_cell(cell.get("prediction"), answer, flag)
                or not _same_cell(0.0 if exact is None else exact, hit, True)
            ):
                problems.append(
                    f"{key} {model}: scored {cell.get('scored')}, reference "
                    f"{cell.get('groundTruth')}, answer {cell.get('prediction')}, "
                    f"exact {cell.get('exact')} published; the saved files give "
                    f"{key not in excluded}, {reference[key]}, {answer}, {hit}"
                )
    return problems


def verify_board(
    country: dict,
    folder: Path,
    weights_path: Path = WEIGHTS_FILE,
    *,
    usage_of: tuple[str, ...] = (),
    readings_sha256: str | None = None,
) -> Recount:
    """Refuse a country payload that disagrees with the run's saved files.

    ``usage_of`` names the models whose cost and tokens are added up too.
    ``readings_sha256`` is the hash of the readings file the release was built
    with; None says the release has none, so a file that is there stops it too.
    """
    path = folder / READINGS_FILE
    found = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
    if found != readings_sha256:
        raise RecountError(
            f"{READINGS_FILE}: the release names {readings_sha256}, the run has {found}"
        )
    reference = read_reference(folder / REFERENCE_FILE)
    excluded = read_exclusions(folder / EXCLUSIONS_FILE)
    usage: dict[tuple[str, str], list[float]] = {}
    answers = read_answers(folder, usage)
    record = read_readings(folder / READINGS_FILE)
    counted = recount(reference, excluded, answers, weights_path, record)
    problems = payload_problems(
        country, reference, excluded, answers, record=record, counted=counted
    )
    problems += household_problems(folder / SCENARIOS_FILE, reference, country)
    households = len({scenario for scenario, _ in reference})
    problems += usage_problems(country, usage, usage_of, households)
    if problems:
        raise RecountError(
            f"The separate recount disagrees with the payload in {len(problems)} "
            "places: " + "; ".join(problems[:5])
        )
    return counted
