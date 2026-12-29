"""One row per model and household: the pick, the swap and the record's checks."""

import copy
import io
import json
import re
from decimal import Decimal
from fractions import Fraction

import numpy as np
import pandas as pd
import pytest

from policybench import recount
from policybench.analysis import _pick_weights, exact_hits
from policybench.population_weights import load_population_weight_payload
from policybench.reference_readings import (
    AcceptedReadings,
    ReferenceReadingError,
    apply_readings,
    load_reference_readings,
    pick_readings,
    reference_readings_payload,
    refuse_readings,
    verify_readings_against_reference,
)
from policybench.saved_csv import read_csv

TRUTH = pd.DataFrame(
    [
        ("s1", "tax", 0.0),
        ("s1", "snap", 288.0),
        ("s1", "ssi", 0.0),
        ("s1", "head_wic_eligible", 1.0),
        ("s2", "tax", 5.0),
    ],
    columns=["scenario_id", "variable", "value"],
)
WEIGHTS = {
    ("s1", "tax"): Fraction("0.4"),
    ("s1", "snap"): Fraction("0.3"),
    ("s1", "ssi"): Fraction("0.1"),
    ("s1", "head_wic_eligible"): Fraction("0.2"),
    ("s2", "tax"): Fraction(1),
}


def reading(text):
    return {"text": text, "source": "s"}


def entry():
    """Who got the grant decides tax and SNAP; the visit decides WIC alone."""
    return {
        "scenario_id": "s1",
        "facts": [
            {
                "fact": "use of the grant",
                "outputs": ["snap", "tax"],
                "readings": [reading("exempt"), reading("taxed")],
            },
            {
                "fact": "the visit",
                "outputs": ["head_wic_eligible"],
                "readings": [reading("made"), reading("missed")],
            },
        ],
        "outputs": ["head_wic_eligible", "snap", "tax"],
        "rows": [
            {"readings": [0, 0], "values": [1, 288.0, 0.0]},
            {"readings": [0, 1], "values": [0, 288.0, 0.0]},
            {"readings": [1, 0], "values": [1, 0.0, 190.0]},
            {"readings": [1, 1], "values": [0, 0.0, 190.0]},
        ],
    }


def answers(**by_model):
    return pd.DataFrame(
        [
            (model, "s1", variable, value)
            for model, values in by_model.items()
            for variable, value in values.items()
        ],
        columns=["model", "scenario_id", "variable", "prediction"],
    )


def picks(predictions, readings, weights=WEIGHTS):
    out = pick_readings(TRUTH, predictions, readings, weights, exact_hits)
    return dict(zip(out["model"], out["reading"], strict=True))


def test_each_model_gets_the_one_row_that_suits_its_household_best():
    predictions = answers(
        key={"tax": 0.0, "snap": 288.0, "ssi": 0.0, "head_wic_eligible": 1},
        other={"tax": 190.0, "snap": 0.0, "head_wic_eligible": 0},
        # $0 twice matches one row's tax and another's SNAP, never both.
        zeros={"tax": 0.0, "snap": 0.0, "head_wic_eligible": 0},
        # Between the listed taxes, so only SNAP and WIC can count.
        between={"tax": 95.0, "snap": 0.0, "head_wic_eligible": 1},
        neither={"tax": 50.0, "snap": 50.0},
    )
    # A model with no row at all is absent, as in every other table.
    assert picks(predictions, [entry()]) == {
        "key": "reference",
        "other": "1-1",
        "zeros": "0-1",
        "between": "1-0",
        "neither": "reference",
    }


def test_equal_scores_go_to_the_alphabetically_first_output_then_the_first_row():
    even = dict.fromkeys(WEIGHTS, Fraction(1, 4))
    # SNAP alone or tax alone: SNAP comes first in the alphabet.
    predictions = answers(split={"tax": 190.0, "snap": 288.0})
    assert picks(predictions, [entry()], even) == {"split": "reference"}
    predictions = answers(split={"tax": 0.0, "snap": 0.0})
    assert picks(predictions, [entry()], even) == {"split": "1-0"}
    # Nothing right anywhere: the first row.
    assert picks(answers(none={"tax": None}), [entry()], even) == {"none": "reference"}


def test_one_dollar_counts_to_the_cent():
    record = entry()
    for row in record["rows"][2:]:
        row["values"][2] = 255.26
    for answer, row in ((256.26, "1-0"), (254.26, "1-0"), (256.27, "reference")):
        predictions = answers(m={"tax": answer, "head_wic_eligible": 1})
        assert picks(predictions, [record]) == {"m": row}


def test_the_swap_moves_only_the_picked_rows_answers():
    predictions = answers(
        key={"tax": 0.0, "snap": 288.0}, other={"tax": 190.0, "snap": 0.0}
    )
    readings = [entry()]
    chosen = pick_readings(TRUTH, predictions, readings, WEIGHTS, exact_hits)
    merged = TRUTH.merge(pd.DataFrame({"model": ["key", "other"]}), how="cross")
    out = apply_readings(merged, chosen, readings)
    got = {(r.model, r.scenario_id, r.variable): r.value for r in out.itertuples()}
    assert got["other", "s1", "tax"] == 190.0 and got["other", "s1", "snap"] == 0.0
    assert got["other", "s1", "ssi"] == 0.0 and got["other", "s2", "tax"] == 5.0
    assert got["key", "s1", "tax"] == 0.0 and got["key", "s1", "snap"] == 288.0
    assert list(out["reference_value"]) == list(merged["value"])
    assert list(out.index) == list(merged.index)


def test_no_record_changes_nothing(tmp_path):
    readings = load_reference_readings(tmp_path)
    predictions = answers(key={"tax": 0.0})
    chosen = pick_readings(TRUTH, predictions, readings, WEIGHTS, exact_hits)
    merged = TRUTH.assign(model="key")
    out = apply_readings(merged, chosen, readings)
    pd.testing.assert_series_equal(out["value"], merged["value"])
    assert readings == [] and chosen.empty and set(out["reading"]) == {"reference"}


def _row(e, k, **change):
    e["rows"][k].update(change)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda e: e.pop("facts"), "needs exactly"),
        (lambda e: e.update(note="x"), "needs exactly"),
        (lambda e: e.update(scenario_id=1), "not text"),
        (lambda e: e.update(facts=[]), "nonempty list"),
        (lambda e: e["facts"][0].pop("outputs"), "a fact needs exactly"),
        (lambda e: e["facts"][0].update(fact=" "), "a fact needs a text"),
        (lambda e: e["facts"][0]["readings"].pop(), "two readings or more"),
        (lambda e: e["facts"][0]["readings"][0].pop("source"), "each with a source"),
        (lambda e: e["facts"][0].update(outputs=["ssi"]), "doesn't list"),
        (lambda e: e["facts"][0].update(outputs=["tax"]), "no fact moves"),
        # The visit moves WIC, and this fact alone lists it.
        (
            lambda e: (
                e["facts"][0].update(outputs=["head_wic_eligible", "snap", "tax"]),
                e["facts"][1].update(outputs=["snap"]),
            ),
            "head_wic_eligible changes with a fact that doesn't list it",
        ),
        (lambda e: e["outputs"].reverse(), "alphabetical"),
        (lambda e: e.update(rows=e["rows"][:1]), "two rows or more"),
        (lambda e: e.update(rows=e["rows"][::-1]), "first reading of every fact"),
        (lambda e: e.update(rows=e["rows"][:2]), "changes nothing|same in every row"),
        (lambda e: _row(e, 1, readings=[0]), "one reading of each fact"),
        (lambda e: _row(e, 1, readings=[0, 2]), "one reading of each fact"),
        (lambda e: _row(e, 1, readings=[0, True]), "one reading of each fact"),
        (lambda e: _row(e, 1, readings=[0, 0]), "listed twice"),
        (lambda e: _row(e, 1, values=[0, 288.0]), "one value for each output"),
        (lambda e: _row(e, 1, values=[0, 288.0, None]), "finite"),
        (lambda e: _row(e, 1, values=[0, 288.0, float("nan")]), "finite"),
        (lambda e: _row(e, 1, values=[True, 288.0, 0.0]), "finite"),
        (lambda e: _row(e, 1, values=[0.5, 288.0, 0.0]), "neither yes nor no"),
        (lambda e: _row(e, 1, values=[1, 288.0, 0.0]), "same answers"),
    ],
)
def test_a_malformed_record_is_refused(tmp_path, change, message):
    bad = entry()
    change(bad)
    path = tmp_path / "reference_readings.json"
    path.write_text(json.dumps({"households": [bad]}))
    with pytest.raises(ReferenceReadingError, match=message):
        load_reference_readings(path)


def test_a_name_given_twice_or_an_empty_record_is_refused(tmp_path):
    path = tmp_path / "reference_readings.json"
    text = json.dumps({"households": [entry()]})
    path.write_text(text)
    assert load_reference_readings(path) == [entry()]
    path.write_text(text.replace('"source": "s"', '"source": "s", "source": "t"', 1))
    with pytest.raises(ReferenceReadingError, match="'source' twice"):
        load_reference_readings(path)
    path.write_text('{"households": []}')
    with pytest.raises(ReferenceReadingError, match="nonempty"):
        load_reference_readings(path)


def test_picks_belong_to_the_record_they_were_made_from():
    predictions = answers(other={"tax": 190.0, "snap": 0.0})
    readings = [entry()]
    chosen = pick_readings(TRUTH, predictions, readings, WEIGHTS, exact_hits)
    AcceptedReadings(readings, chosen)
    changed = entry()
    changed["rows"][2]["values"][2] = 191.0
    with pytest.raises(ReferenceReadingError, match="another readings record"):
        AcceptedReadings([changed], chosen)
    with pytest.raises(ReferenceReadingError, match="another readings record"):
        AcceptedReadings(readings, chosen.drop(columns="readings_sha256"))
    with pytest.raises(ReferenceReadingError, match="not accepted"):
        AcceptedReadings(readings, chosen.assign(reading="1-2"))
    with pytest.raises(ReferenceReadingError, match="two picks"):
        AcceptedReadings(readings, pd.concat([chosen, chosen]))
    merged = TRUTH.merge(pd.DataFrame({"model": ["other", "new"]}), how="cross")
    with pytest.raises(ReferenceReadingError, match="no reading picked"):
        AcceptedReadings(readings, chosen).score_against(merged)


def test_a_reader_of_the_reference_alone_refuses_a_run_with_a_record(tmp_path):
    reference = tmp_path / "reference_outputs.csv"
    refuse_readings(reference, "The comparison")
    (tmp_path / "reference_readings.json").write_text("{}")
    for path in (reference, str(reference), reference.as_uri()):
        with pytest.raises(NotImplementedError, match="The comparison"):
            refuse_readings(path, "The comparison")


def test_the_first_row_is_the_scored_references_own():
    moved = entry()
    for row in moved["rows"][:2]:
        row["values"][1] = 289.0
    with pytest.raises(ReferenceReadingError, match="the first row gives"):
        picks(answers(key={"tax": 0.0}), [moved])
    elsewhere = {**entry(), "scenario_id": "s2"}
    with pytest.raises(ReferenceReadingError, match="not a scored"):
        picks(answers(key={"tax": 0.0}), [elsewhere])


def test_a_later_row_gives_the_reference_in_its_own_digits():
    """pandas' fast reader gives this made-up amount other last digits. Written with
    those, a row that repeats the reference would list it as another answer."""
    text = "1428.5714285714287"
    file = f"scenario_id,variable,value\ns1,snap,{text}\ns1,tax,0.0\n"
    truth = read_csv(io.StringIO(file))
    read, other = float(text), float(pd.read_csv(io.StringIO(file))["value"][0])
    assert truth["value"][0] == read != other
    record = entry()
    record["outputs"] = ["snap", "tax"]
    for row, snap in zip(record["rows"], (read, other, 0.0, read), strict=True):
        row["values"] = [snap, row["values"][2]]
    message = f"s1/snap: row [0, 1] gives {other!r}, the reference in other digits. "
    with pytest.raises(
        ReferenceReadingError, match=re.escape(message + f"Use {read!r}")
    ):
        verify_readings_against_reference(truth, [record])

    # Every row in the wrong digits is named at once, the first one included.
    record["rows"][0]["values"][0] = record["rows"][3]["values"][0] = other
    with pytest.raises(ReferenceReadingError) as refused:
        verify_readings_against_reference(truth, [record])
    assert [line.split(" gives")[0] for line in str(refused.value).splitlines()] == [
        "s1/snap: the first row",
        "s1/snap: row [0, 1]",
        "s1/snap: row [1, 1]",
    ]

    # The same number passes, and so does an amount that is only close.
    for row, snap in zip(record["rows"], (read, read, read + 1e-6, 0.0), strict=True):
        row["values"][0] = snap
    verify_readings_against_reference(truth, [record])


def test_the_payload_lists_every_answer_and_only_the_rows_in_use():
    (shown,) = reference_readings_payload([entry()], {"m": {"s1": "1-0"}})
    assert shown["acceptedValues"] == {
        "head_wic_eligible": [1, 0],
        "snap": [288, 0],
        "tax": [0, 190],
    }
    assert shown["pickedRows"] == {
        "1-0": {"head_wic_eligible": 1, "snap": 0, "tax": 190}
    }
    assert shown["rowCount"] == 4 and shown["facts"] == entry()["facts"]


def one_household(names, rows):
    """A record of one open fact with a reading for each row."""
    return {
        "scenario_id": "s1",
        "facts": [
            {
                "fact": "f",
                "outputs": names,
                "readings": [reading(f"r{k}") for k in range(len(rows))],
            }
        ],
        "outputs": names,
        "rows": [{"readings": [k], "values": v} for k, v in enumerate(rows)],
    }


def both_picks(names, rows, given, weights):
    """The package's pick for one set of answers, and the recount's."""
    record = one_household(names, rows)
    truth = {("s1", v): float(x) for v, x in zip(names, rows[0], strict=True)}
    worth = {("s1", v): Fraction(w) for v, w in zip(names, weights, strict=True)}
    chosen = pick_readings(
        pd.DataFrame(
            [(*k, x) for k, x in truth.items()],
            columns=["scenario_id", "variable", "value"],
        ),
        answers(m=dict(zip(names, given, strict=True))),
        [record],
        worth,
        exact_hits,
    )
    kept = {k: recount.as_number(x) for k, x in zip(truth, given, strict=True)}
    _, again = recount.references_by_model(
        truth, worth, {"m": kept}, recount.accepted_rows([record], truth)
    )
    return chosen["reading"].tolist(), again.get("m", {}).get("s1", "reference")


@pytest.mark.parametrize(
    ("rows", "given", "weights", "row"),
    [
        # 0.3 + 0.1 is 0.4: a tie, which the alphabetically first output decides.
        # In floats, the second row would win by a hair.
        ([(0, 5, 5, 1), (5, 0, 0, 5)], (0, 0, 0, 99), "0.4 0.3 0.1 0.2", "reference"),
        ([(5, 0, 0, 5), (0, 5, 5, 1)], (0, 0, 0, 99), "0.4 0.3 0.1 0.2", "1"),
        ([(5, 5, 5, 0), (0, 0, 5, 5)], (0, 0, 99, 0), "0.3 0.1 0.2 0.4", "1"),
        ([(0, 0, 5, 5), (5, 5, 5, 0)], (0, 0, 99, 0), "0.3 0.1 0.2 0.4", "reference"),
        # A hair more than a dollar off is a miss, and exactly a dollar is a hit.
        ([(100, 9, 9, 9), (7, 200, 9, 8)], (101.00000005, 200, 0, 0), "1 1 1 1", "1"),
        ([(1.64, 9, 9, 9), (7, 200, 9, 8)], (2.64, 200, 0, 0), "1 1 1 1", "reference"),
        # So is one more than a dollar off by less than 28 digits can tell.
        ([(-1e-30, 9, 9, 9), (7, 200, 9, 8)], (1, 200, 0, 0), "1 1 1 1", "1"),
    ],
)
def test_ties_and_the_dollar_are_exact_in_both(rows, given, weights, row):
    names = ["a_tax", "b_tax", "c_tax", "d_tax"]
    assert both_picks(names, rows, given, weights.split()) == ([row], row)


def test_the_published_weights_keep_every_digit(tmp_path, monkeypatch):
    """0.5 and 0.50000000000000001 are one float and two weights. The package and the
    recount give each output the same share of its household."""
    path, scenario = tmp_path / "weights.json", "s1"
    weights = {"snap": Decimal("0.5"), "tanf": Decimal("0.50000000000000001"), "ssi": 1}
    text = json.dumps({g: float(w) for g, w in weights.items()})
    text = text.replace('"tanf": 0.5', '"tanf": 0.50000000000000001')
    path.write_text(f'{{"countries":{{"us":{{"weights":{{"household":{text}}}}}}}}}')
    monkeypatch.setattr(
        "policybench.analysis.load_population_weight_payload",
        lambda **options: load_population_weight_payload(path, **options),
    )
    truth = pd.DataFrame([(scenario, g, 1.0) for g in weights], columns=TRUTH.columns)
    worth = _pick_weights(truth, pd.Series(1.0, index=list(weights)), "us")
    assert worth == {(scenario, g): Fraction(w) for g, w in weights.items()}
    assert worth[scenario, "tanf"] > worth[scenario, "snap"]
    total = sum(worth.values())
    shares = recount.population_group_weights(set(weights), path)
    assert shares == {g: worth[scenario, g] / total for g in weights}


def test_a_household_of_more_than_64_outputs_is_picked_the_same_way():
    names = [f"child{k:03d}_medicaid_eligible" for k in range(70)]
    first, last = [1] + [0] * 69, [0] * 69 + [1]
    given, weights = [1] + [0] * 68 + [1], ["1/70"] * 70
    assert both_picks(names, [first, last], given, weights) == (
        ["reference"],
        "reference",
    )
    assert both_picks(names, [last, first], given, weights) == (["1"], "1")


def test_the_picks_weights_are_the_published_decimals():
    """Each output group's published weight, split evenly over a household's outputs
    in it, with nothing rounded."""
    names = ["snap", "head_medicaid_eligible", "child1_medicaid_eligible"]
    truth = pd.DataFrame(
        [("s1", v, 0.0) for v in names], columns=["scenario_id", "variable", "value"]
    )
    groups = ["snap", "person_medicaid_eligible"]
    worth = _pick_weights(truth, pd.Series(0.5, index=groups), "us")
    published = recount.population_group_weights(set(groups))
    one, two, three = (worth["s1", v] for v in names)
    assert all(isinstance(w, Fraction) for w in worth.values()) and two == three
    snap, medicaid = published["snap"], published["person_medicaid_eligible"]
    assert one / (two + three) == snap / medicaid


def best_by_hand(record, given, weights):
    """The rule once more, row by row, with nothing shared."""
    best = None
    for row in record["rows"]:
        hits = []
        for variable, value in zip(record["outputs"], row["values"], strict=True):
            answer = given.get(variable)
            hits.append(
                answer is not None
                and (
                    answer == value
                    if variable.endswith("_eligible")
                    else abs(Fraction(str(answer)) - Fraction(str(value))) <= 1
                )
            )
        score = sum(Fraction(weights[v]) for v, h in zip(record["outputs"], hits) if h)
        name = "-".join(map(str, row["readings"]))
        if best is None or (score, hits) > best[:2]:
            best = (score, hits, "reference" if best is None else name)
    return best[2]


@pytest.mark.parametrize("seed", range(20))
def test_the_pick_agrees_with_the_rule_and_with_the_recount(seed):
    rng = np.random.default_rng(seed)
    names = ["head_wic_eligible", "snap", "ssi", "tax"]
    rows, seen = [], set()
    for k in range(40):
        values = [int(rng.integers(0, 2))]
        values += [round(float(x), 2) for x in rng.integers(0, 6, 3) * 0.75]
        if tuple(values) not in seen:
            seen.add(tuple(values))
            rows.append({"readings": [k], "values": values})
    record = one_household(names, [row["values"] for row in rows])
    for row, kept in zip(record["rows"], rows, strict=True):
        row["readings"] = kept["readings"]
    record["facts"][0]["readings"] = [reading(f"r{k}") for k in range(40)]
    truth = {("s1", v): float(x) for v, x in zip(names, rows[0]["values"])}
    # Few different weights, so that many rows tie.
    weights = {
        ("s1", v): Fraction(int(w), 8) for v, w in zip(names, rng.integers(1, 3, 4))
    }
    given = {
        f"m{m}": {
            "head_wic_eligible": [0, 1, None][rng.integers(0, 3)],
            **{v: round(float(rng.integers(0, 9) * 0.5), 2) for v in names[1:]},
        }
        for m in range(12)
    }
    frame = lambda d, c: pd.DataFrame(  # noqa: E731
        [(*k, x) for k, x in d.items()], columns=["scenario_id", "variable", c]
    )
    chosen = pick_readings(
        frame(truth, "value"), answers(**given), [record], weights, exact_hits
    )
    mine = dict(zip(chosen["model"], chosen["reading"], strict=True))
    plain = {v: w for (_, v), w in weights.items()}
    assert mine == {m: best_by_hand(record, g, plain) for m, g in given.items()}
    _, again = recount.references_by_model(
        truth,
        weights,
        {
            m: {("s1", v): recount.as_number(x) for v, x in g.items()}
            for m, g in given.items()
        },
        recount.accepted_rows(copy.deepcopy([record]), truth),
    )
    assert again == {m: {"s1": name} for m, name in mine.items() if name != "reference"}
