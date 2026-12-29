"""The separate recount: fixed examples, planted errors and no shared code."""

import ast
import copy
import csv
import gzip
import hashlib
import io
import json
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pandas as pd
import pytest

from policybench import recount as r
from policybench.reference_readings import (
    ReferenceReadingError,
    load_reference_readings,
    verify_readings_against_reference,
)
from policybench.saved_csv import read_csv
from tests.test_accepted_readings_in_run import (
    name_the_record,
    payload_for,
    write_run,
)

ROOT = Path(__file__).resolve().parents[1]


def test_recount_shares_no_code_with_the_scorer():
    tree = ast.parse((ROOT / "policybench/recount.py").read_text())
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {
        "." * node.level + (node.module or "").split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
    }
    assert imported <= sys.stdlib_module_names
    loaded = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, policybench.recount; "
            "print(*sorted(m for m in sys.modules if m.startswith('policybench')))",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert loaded.stdout.split() == ["policybench", "policybench.recount"]


@pytest.mark.parametrize(
    "variable, reference, answer, hit",
    [
        ("snap", 100.0, None, False),
        ("snap", 0.0, None, False),
        ("snap", 100.0, 101.0, True),
        ("snap", 100.0, 101.01, False),
        ("snap", 100.0, 99.0, True),
        ("snap", 0.0, 1.0, True),
        ("snap", 0.0, -1.5, False),
        ("payroll_tax", 2050.29, 2051.29, True),
        ("head_medicaid_eligible", 0, 1.0, False),
        ("head_medicaid_eligible", 1, 1.0, True),
        ("head_medicaid_eligible", 1, None, False),
        ("head_medicaid_eligible", 0, 0.5, False),
    ],
)
def test_fixed_scoring_examples(variable, reference, answer, hit):
    assert r.is_hit(variable, reference, answer) is hit


def test_an_answer_a_dollar_off_counts_as_the_scorer_counts_it():
    """In binary, two decimals a dollar apart can differ by a hair more than 1. Both
    counts read them as decimals: exactly $1 away counts, and a cent more doesn't."""
    from policybench.analysis import exact_amount_match

    for cents in range(70_000):
        low = float(f"{cents / 100:.2f}")
        for off, counts in ((1, True), (1.01, False)):
            high = float(f"{cents / 100 + off:.2f}")
            for reference, answer in ((low, high), (high, low)):
                assert r.is_hit("snap", reference, answer) is counts, (low, high)
                assert bool(exact_amount_match(reference, answer)) is counts


def test_the_eligibility_rule_needs_a_yes_or_no_reference():
    with pytest.raises(r.RecountError, match="is not 0 or 1"):
        r.is_hit("free_school_meals_eligible", 0.5, 1.0)


@pytest.mark.parametrize("cell", ["", " ", "NaN", "inf", "unknown", None])
def test_blank_and_unreadable_cells_are_no_number(cell):
    assert r.as_number(cell) is None


@pytest.fixture
def board(tmp_path):
    """Two households whose scores are worked out by hand below.

    The groups' weights are 0.5 snap, 0.3 payroll tax and 0.2 for a person's
    Medicaid answer. Household 0 has all three with two people, so its shares
    are 0.5, 0.3, 0.1 and 0.1. Household 1 has snap and payroll tax, and its
    third output is excluded, so its shares are 0.625 and 0.375.
    """
    reference = [
        ("scenario_000", "snap", 100.0),
        ("scenario_000", "payroll_tax", 50.0),
        ("scenario_000", "head_medicaid_eligible", 1.0),
        ("scenario_000", "child1_medicaid_eligible", 0.0),
        ("scenario_001", "snap", 0.0),
        ("scenario_001", "payroll_tax", 80.0),
        ("scenario_001", "head_medicaid_eligible", 1.0),
    ]
    excluded = {("scenario_001", "head_medicaid_eligible")}
    answers = {
        "right": [100, 50, 1, 0, 0, 80, 1],
        "mixed": [101, 52, 1, 1, "", 79, 0],
    }
    exact = {"right": 100.0, "mixed": 100 * (0.6 + 0.375) / 2}
    weights = {"snap": 0.5, "payroll_tax": 0.3, "person_medicaid_eligible": 0.2}
    raw = {"countries": {"us": {"weights": {"household": {**weights, "ssi": 1.0}}}}}
    (tmp_path / "weights.json").write_text(json.dumps(raw))
    with (tmp_path / "reference_outputs.csv").open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["scenario_id", "variable", "value"])
        writer.writerows(reference)
    (tmp_path / "reference_exclusions.json").write_text(
        json.dumps(
            {"exclusions": [{"scenario_id": s, "variable": v} for s, v in excluded]}
        )
    )
    with (tmp_path / "predictions.csv").open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["scenario_id", "variable", "model", "prediction"])
        for model, given in answers.items():
            writer.writerows(
                (s, v, model, a) for (s, v, _), a in zip(reference, given, strict=True)
            )
    cells = {}
    for index, (scenario, variable, value) in enumerate(reference):
        cells.setdefault(scenario, {})[variable] = {
            model: {
                "scored": (scenario, variable) not in excluded,
                "groundTruth": value,
                "prediction": None if given[index] == "" else float(given[index]),
                "exact": 100.0
                * r.is_hit(variable, value, r.as_number(str(given[index]))),
            }
            for model, given in answers.items()
        }
    names = sorted({scenario for scenario, _, _ in reference})
    (tmp_path / "scenarios.csv").write_text("\n".join(["scenario_id", *names]) + "\n")
    country = {
        "scenarios": {name: {} for name in names},
        "referenceExclusions": [
            {"scenarioId": s, "variable": v} for s, v in sorted(excluded)
        ],
        "globalWeights": {"household": weights},
        "modelStats": [
            {"model": "right", "exact": exact["right"], "n": 6, "nParsed": 6},
            {"model": "mixed", "exact": exact["mixed"], "n": 6, "nParsed": 5},
        ],
        "scenarioPredictions": cells,
    }
    return country, tmp_path


def _check(board):
    country, folder = board
    return r.verify_board(country, folder, folder / "weights.json")


def test_a_hand_counted_board_passes(board):
    counted = _check(board)
    assert counted.households == 2
    assert counted.scores == pytest.approx({"right": 100.0, "mixed": 48.75})
    assert counted.answered == {"right": 6, "mixed": 5}
    assert counted.weights == pytest.approx(
        {
            ("scenario_000", "snap"): 0.25,
            ("scenario_000", "payroll_tax"): 0.15,
            ("scenario_000", "head_medicaid_eligible"): 0.05,
            ("scenario_000", "child1_medicaid_eligible"): 0.05,
            ("scenario_001", "snap"): 0.3125,
            ("scenario_001", "payroll_tax"): 0.1875,
        }
    )
    country, folder = board
    plain = folder / "predictions.csv"
    with gzip.open(folder / "predictions.csv.gz", "wt") as out:
        out.write(plain.read_text())
    plain.unlink()
    assert _check(board) == counted


def _cell(country, scenario, variable, model):
    return country["scenarioPredictions"][scenario][variable][model]


PLANTED = {
    "a changed score": (
        lambda c: c["modelStats"][1].update(exact=48.76),
        r"modelStats mixed\.exact",
    ),
    "a wrong denominator": (
        lambda c: c["modelStats"][0].update(n=7),
        r"modelStats right\.n: 7 published, 6 counted",
    ),
    "a miscounted answer": (
        lambda c: c["modelStats"][1].update(nParsed=6),
        r"modelStats mixed\.nParsed",
    ),
    "a missing score": (
        lambda c: c["modelStats"][0].pop("exact"),
        r"modelStats right\.exact: None",
    ),
    "a wrong weight": (
        lambda c: c["globalWeights"]["household"].update(snap=0.6),
        r"globalWeights\.household\.snap: 0\.6 published, 0\.5 counted",
    ),
    "a missing weight": (
        lambda c: c["globalWeights"]["household"].pop("snap"),
        r"globalWeights\.household covers other output groups: \['snap'\]",
    ),
    "a dropped model": (
        lambda c: c["modelStats"].pop(),
        "modelStats and the saved answers name other models",
    ),
    "a flipped hit": (
        lambda c: _cell(c, "scenario_000", "payroll_tax", "mixed").update(exact=100.0),
        r"\('scenario_000', 'payroll_tax'\) mixed",
    ),
    "a changed answer": (
        lambda c: _cell(c, "scenario_001", "snap", "mixed").update(prediction=0.0),
        r"\('scenario_001', 'snap'\) mixed",
    ),
    "a moved reference": (
        lambda c: _cell(c, "scenario_000", "snap", "right").update(groundTruth=101.0),
        r"\('scenario_000', 'snap'\) right",
    ),
    "false for a reference of 0": (
        lambda c: _cell(c, "scenario_000", "child1_medicaid_eligible", "right").update(
            groundTruth=False
        ),
        r"\('scenario_000', 'child1_medicaid_eligible'\) right: .*reference False",
    ),
    "a reference given as text": (
        lambda c: _cell(c, "scenario_000", "snap", "mixed").update(groundTruth="100.0"),
        r"\('scenario_000', 'snap'\) mixed",
    ),
    "one model's yes that is not quite 1": (
        lambda c: _cell(c, "scenario_000", "head_medicaid_eligible", "mixed").update(
            groundTruth=1.0000001
        ),
        r"\('scenario_000', 'head_medicaid_eligible'\) mixed: .*reference 1\.0000001",
    ),
    "true for an answer of 1": (
        lambda c: _cell(c, "scenario_000", "head_medicaid_eligible", "right").update(
            prediction=True
        ),
        r"\('scenario_000', 'head_medicaid_eligible'\) right: .*answer True",
    ),
    "an excluded output shown as scored": (
        lambda c: _cell(c, "scenario_001", "head_medicaid_eligible", "right").update(
            scored=True
        ),
        r"\('scenario_001', 'head_medicaid_eligible'\) right: scored True",
    ),
    "a missing output": (
        lambda c: c["scenarioPredictions"]["scenario_001"].pop("snap"),
        "scenarioPredictions covers other outputs",
    ),
    "a missing cell": (
        lambda c: c["scenarioPredictions"]["scenario_001"]["snap"].pop("right"),
        r"\('scenario_001', 'snap'\) names other models",
    ),
    "an unlisted exclusion": (
        lambda c: c["referenceExclusions"].clear(),
        "referenceExclusions lists other outputs",
    ),
}


@pytest.mark.parametrize("name", PLANTED)
def test_a_planted_error_is_refused(board, name):
    country, folder = board
    plant, message = PLANTED[name]
    broken = copy.deepcopy(country)
    plant(broken)
    with pytest.raises(r.RecountError, match=message):
        _check((broken, folder))


@pytest.mark.parametrize(
    "name, change, message",
    [
        *(
            (
                name,
                lambda t: t.replace("\n", ", scenario_id\n", 1),
                "names a column twice",
            )
            for name in ("reference_outputs.csv", "predictions.csv", "scenarios.csv")
        ),
        (
            "reference_outputs.csv",
            lambda t: t + "scenario_000,snap,1\n",
            "repeats an output",
        ),
        (
            "reference_outputs.csv",
            lambda t: t.replace("snap,100.0", "snap,"),
            "no value for",
        ),
        (
            "predictions.csv",
            lambda t: t + "scenario_000,snap,mixed,1\n",
            "mixed has two rows",
        ),
        (
            "predictions.csv",
            lambda t: t.replace("scenario_000,snap,mixed,101\n", ""),
            "mixed lacks or adds rows",
        ),
        *(
            (
                "predictions.csv",
                lambda t, cell=cell: t.replace("snap,mixed,101", f"snap,mixed,{cell}"),
                f"A saved answer is '{cell}'",
            )
            for cell in ("True", "yes", "inf")
        ),
        (
            "reference_exclusions.json",
            lambda t: t.replace("scenario_001", "scenario_009"),
            "Excluded outputs have no reference",
        ),
        (
            "reference_exclusions.json",
            lambda t: json.dumps(
                {
                    "exclusions": [
                        {"scenario_id": "scenario_001", "variable": variable}
                        for variable in (
                            "snap",
                            "payroll_tax",
                            "head_medicaid_eligible",
                        )
                    ]
                }
            ),
            r"Every answer is excluded in \['scenario_001'\]",
        ),
        (
            "weights.json",
            lambda t: t.replace(
                '"snap": 0.5, "payroll_tax": 0.3', '"snap": 0, "payroll_tax": 0'
            ),
            r"Nothing that is scored has any weight in \['scenario_001'\]",
        ),
        (
            "weights.json",
            lambda t: t.replace('"snap": 0.5, ', ""),
            r"No population weight for output groups \['snap'\]",
        ),
        (
            "weights.json",
            lambda t: t.replace('"snap": 0.5', '"snap": -0.5'),
            "are not positive",
        ),
    ],
)
def test_broken_saved_files_are_refused(board, name, change, message):
    path = board[1] / name
    before = path.read_text().replace("\r\n", "\n")
    after = change(before)
    assert after != before
    path.write_text(after)
    with pytest.raises(r.RecountError, match=message):
        _check(board)


def test_an_exclusion_listed_twice_and_a_folder_without_answers_are_refused(board):
    folder = board[1]
    path = folder / "reference_exclusions.json"
    record = json.loads(path.read_text())
    path.write_text(json.dumps({"exclusions": record["exclusions"] * 2}))
    with pytest.raises(r.RecountError, match="lists an output twice"):
        _check(board)
    path.write_text(json.dumps(record))
    (folder / "predictions.csv").unlink()
    with pytest.raises(r.RecountError, match="holds no saved answers"):
        _check(board)


def test_a_household_with_nothing_weighed_stops_the_count():
    """Leaving it out would score the board on fewer households than it lists."""
    scored = [("a", "snap"), ("b", "local_income_tax")]
    with pytest.raises(r.RecountError, match=r"has any weight in \['b'\]"):
        r.output_weights(scored, {"snap": 1, "local_income_tax": 0})


def test_the_shares_are_exact():
    """In floats a third of a household's weight isn't a third, and two readings that
    score the same could seem to differ."""
    groups = {"snap": Fraction(1, 3), "person_medicaid_eligible": Fraction(2, 3)}
    people = [f"child{n}_medicaid_eligible" for n in (1, 2, 3)]
    weights = r.output_weights(
        [("a", "snap"), *(("a", person) for person in people), ("b", "snap")], groups
    )
    assert weights == {
        ("a", "snap"): Fraction(1, 6),
        **{("a", person): Fraction(1, 9) for person in people},
        ("b", "snap"): Fraction(1, 2),
    }
    assert sum(weights.values()) == 1


# Made-up amounts that pandas' fast reader changes in the last places.
UNEVEN = ("1111.1111111111111", "2222.2222222222222", "123.45678901234567")


def as_the_fast_reader_has_it(text: str) -> float:
    return float(pd.read_csv(io.StringIO(f"value\n{text}\n"))["value"][0])


def uneven_run(folder: Path, seed: int, text: str) -> tuple[Path, str]:
    """A MOCK run whose first household has ``text`` as its SNAP reference, with every
    answer and accepted value moved by as much."""
    us, read = write_run(folder, seed), float(text)
    path = us / "reference_outputs.csv"
    lines = path.read_text().splitlines()
    (at,) = [n for n, line in enumerate(lines) if line.startswith("s0,snap,")]
    old = float(lines[at].removeprefix("s0,snap,"))
    lines[at] = f"s0,snap,{text}"
    path.write_text("\n".join(lines) + "\n")

    path = us / "reference_readings.json"
    record = json.loads(path.read_text())
    entry = record["households"][0]
    snap = entry["outputs"].index("snap")
    for row in entry["rows"]:
        row["values"][snap] = read + (row["values"][snap] - old)
    path.write_text(json.dumps(record))
    name_the_record(us)

    path = us / "predictions.csv"
    answers = read_csv(path)
    moved = (answers["scenario_id"] == "s0") & (answers["variable"] == "snap")
    answers.loc[moved, "prediction"] = read + (answers.loc[moved, "prediction"] - old)
    answers.to_csv(path, index=False)
    digest = hashlib.sha256((us / "reference_readings.json").read_bytes()).hexdigest()
    return us, digest


@pytest.mark.parametrize("text", UNEVEN)
@pytest.mark.parametrize("seed", range(6))
def test_a_long_reference_passes_both_checks(tmp_path, seed, text):
    """The package and the recount each want a household's first row to be the number
    in the reference file, to the last digit."""
    assert as_the_fast_reader_has_it(text) != float(text)
    us, digest = uneven_run(tmp_path, seed, text)
    reference = read_csv(us / "reference_outputs.csv")
    record = load_reference_readings(us)
    verify_readings_against_reference(reference, record)
    payload = json.loads(json.dumps(payload_for(us)))
    counted = r.verify_board(payload, us, readings_sha256=digest)

    saved = r.read_reference(us / "reference_outputs.csv")
    assert saved["s0", "snap"] == float(text)
    scored = {k: v for k, v in saved.items() if k in counted.weights}
    outputs, rows = r.accepted_rows(record, scored)["s0"]
    assert rows[0] == ("reference", tuple(saved["s0", v] for v in outputs))
    assert [values for _, values in rows] == [
        tuple(row["values"]) for row in record[0]["rows"]
    ]
    # A first row in the fast reader's digits is another number.
    record[0]["rows"][0]["values"][outputs.index("snap")] = as_the_fast_reader_has_it(
        text
    )
    with pytest.raises(r.RecountError, match="isn't the reference's own"):
        r.accepted_rows(record, scored)
    # A row that repeats the reference's value doesn't move the zero line's.
    assert "snap" not in payload["zeroAcceptedValues"].get("s0", {})


@pytest.mark.parametrize("text", UNEVEN)
def test_a_later_row_in_other_digits_is_refused_before_it_is_scored(tmp_path, text):
    """The scorer would take it for another right answer."""
    us, _ = uneven_run(tmp_path, 1, text)
    record = load_reference_readings(us)
    snap = record[0]["outputs"].index("snap")
    other = as_the_fast_reader_has_it(text)
    record[0]["rows"][1]["values"][snap] = other
    for fact in record[0]["facts"]:  # so that nothing else is wrong with the record
        fact["outputs"] = record[0]["outputs"]
    (us / "reference_readings.json").write_text(json.dumps({"households": record}))
    name_the_record(us)
    message = f"gives {other!r}, the reference in other digits. Use {float(text)!r}"
    with pytest.raises(ReferenceReadingError, match=re.escape(message)):
        payload_for(us)


def test_the_zero_line_is_scored_on_another_row_in_some_of_those_runs(tmp_path):
    """Without such a run the last line of the test above would prove nothing."""
    zeros = [
        payload_for(uneven_run(tmp_path / str(seed), seed, UNEVEN[0])[0])[
            "zeroAcceptedValues"
        ].get("s0")
        for seed in range(6)
    ]
    assert any(zeros) and not all(zeros)


def test_a_first_row_a_cent_off_the_reference_is_refused_by_both(tmp_path):
    us, _ = uneven_run(tmp_path, 1, UNEVEN[0])
    record = load_reference_readings(us)
    saved = r.read_reference(us / "reference_outputs.csv")
    assert r.accepted_rows(record, saved)
    first = record[0]["rows"][0]
    first["values"][record[0]["outputs"].index("snap")] += 0.01
    with pytest.raises(r.RecountError, match="isn't the reference's own"):
        r.accepted_rows(record, saved)
    with pytest.raises(ReferenceReadingError, match="the first row gives"):
        verify_readings_against_reference(
            read_csv(us / "reference_outputs.csv"), record
        )
    # So is a first row under another name.
    record = load_reference_readings(us)
    record[0]["rows"].reverse()
    with pytest.raises(r.RecountError, match="isn't the reference's own"):
        r.accepted_rows(record, saved)


def test_any_committed_reference_can_start_a_household_with_several_answers():
    """Both readers, on every output of the committed reference file. The second row
    is made up, so this says nothing about which answers a release accepts."""
    (folder,) = (ROOT / "paper/snapshot/20260501/runs").iterdir()
    path = folder / "reference_outputs.csv"
    reference, saved = read_csv(path), r.read_reference(path)
    record = []
    for scenario, group in reference.groupby("scenario_id"):
        values = dict(zip(group["variable"], map(float, group["value"]), strict=True))
        outputs = sorted(values)
        other = [
            1 - values[v] if v.endswith("_eligible") else values[v] + 5 for v in outputs
        ]
        record.append(
            {
                "scenario_id": scenario,
                "outputs": outputs,
                "rows": [
                    {"readings": [0], "values": [values[v] for v in outputs]},
                    {"readings": [1], "values": other},
                ],
            }
        )
    verify_readings_against_reference(reference, record)
    table = r.accepted_rows(record, saved)
    own = {
        (scenario, v): x
        for scenario, (outputs, rows) in table.items()
        for v, x in zip(outputs, rows[0][1], strict=True)
    }
    assert own == saved


@pytest.mark.parametrize("where", ["scenario file", "payload", "both", "twice"])
def test_a_household_no_score_counts_is_refused(board, where):
    """One that is in neither the reference nor the answers leaves every score as it
    was."""
    country, folder = board
    if where != "payload":
        with (folder / "scenarios.csv").open("a") as out:
            out.write("scenario_001\n" if where == "twice" else "scenario_002\n")
    if where in ("payload", "both"):
        country["scenarios"]["scenario_002"] = {}
    said = "names one twice" if where == "twice" else r"\['scenario_002'\]"
    with pytest.raises(r.RecountError, match=said):
        _check(board)


def test_the_recount_matches_the_published_board():
    """Every answer, score, weight and denominator of the committed board."""
    (folder,) = (ROOT / "paper/snapshot/20260501/runs").iterdir()
    with gzip.open(folder / "data.json.gz", "rt") as source:
        payload = json.load(source)
    country = payload["countries"]["us"] if "countries" in payload else payload
    # The reference sidecar names the readings file, where the run came with one.
    sidecar = json.loads((folder / "reference_outputs.csv.meta.json").read_text())
    named = [
        revision["accepted_readings"]["sha256"]
        for revision in sidecar["revisions"]
        if "accepted_readings" in revision
    ]
    counted = r.verify_board(
        country, folder, readings_sha256=named[-1] if named else None
    )
    assert len(counted.scores) == len(country["modelStats"])
    # The published row counts are the denominators the recount used.
    assert {row["n"] for row in country["modelStats"]} == {
        sum(row["scored"] for row in _one_model(country))
    }


def _one_model(country):
    model = country["modelStats"][0]["model"]
    for variables in country["scenarioPredictions"].values():
        for models in variables.values():
            yield models[model]
