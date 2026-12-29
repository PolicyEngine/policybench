"""Saved numbers come back as they are written, whichever command reads them."""

import gzip
import io

import numpy as np
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench import recount, saved_csv
from policybench.full_run_export import (
    PREDICTION_KEY_DTYPES,
    load_case_annotations,
    load_predictions,
)
from policybench.recount import read_answers, read_reference
from policybench.reference_exclusions import read_reference_csv
from policybench.saved_csv import read_csv, refuse_blank_ids

# Made-up amounts that pandas' fast reader gives another last digit or two.
UNEVEN = ("1111.1111111111111", "2222.2222222222222", "1428.5714285714287")
KEYS = "model,scenario_id,variable,prediction\n"


def read(text: str) -> float:
    return float(read_csv(io.StringIO(f"value\n{text}\n"))["value"][0])


@pytest.mark.parametrize("text", UNEVEN)
def test_the_fast_reader_would_change_these(text):
    """If it no longer did, the tests below would prove nothing."""
    fast = pd.read_csv(io.StringIO(f"value\n{text}\n"))["value"][0]
    assert fast != float(text)
    assert read(text) == float(text)


@given(st.floats(allow_nan=False, allow_infinity=False))
def test_any_number_is_read_as_float_reads_it(value):
    assert read(repr(value)) == value


def test_ids_are_text_for_every_reader():
    text = "model,scenario_id,variable,value\n1,001,7,2\n1.0,1,07,3\n"
    for options in ({}, {"dtype": {"value": float}}, {"usecols": [0, 1, 3]}):
        rows = read_csv(io.StringIO(text), **options)
        assert rows["scenario_id"].tolist() == ["001", "1"]
        assert rows["model"].tolist() == ["1", "1.0"]
        assert rows["value"].tolist() == [2, 3]
    # What a caller says of a column holds, and a file without ids is read as it was.
    rows = read_csv(io.StringIO(text), dtype={"scenario_id": int})
    assert rows["scenario_id"].tolist() == [1, 1]
    rows = read_csv(io.StringIO(text), converters={"variable": lambda x: x + "!"})
    assert rows["variable"].tolist() == ["7!", "07!"]
    assert read_csv(io.StringIO("a\n1\n"))["a"].tolist() == [1]


@pytest.mark.parametrize("name", ["NA", "NULL", "nan", "None", "<NA>", "n/a", " NA"])
@pytest.mark.parametrize("dtype", [None, PREDICTION_KEY_DTYPES])
def test_no_name_is_read_as_a_missing_one(name, dtype):
    text = f"model,scenario_id,variable,value\n{name},{name},{name},{name.strip()}\n"
    rows = read_csv(io.StringIO(text + "m,s,snap,2\n"), dtype=dtype)
    for column in ("model", "scenario_id", "variable"):
        assert rows[column].tolist()[0] == name
        assert rows.groupby(column).ngroups == 2
    # In a column of numbers it is one still.
    assert rows["value"].isna().tolist() == [True, False]
    assert refuse_blank_ids(rows) is rows


@pytest.mark.parametrize("column", ["model", "scenario_id", "variable"])
@pytest.mark.parametrize("blank", ["", "  "])
def test_a_row_without_a_name_is_refused_wherever_a_run_is_read(
    tmp_path, column, blank
):
    row = {"model": "m", "scenario_id": "s", "variable": "snap", column: blank}
    us = tmp_path / "us"
    (tmp_path / "annotations").mkdir()
    us.mkdir()
    (us / "predictions.csv").write_text(f"{KEYS}{','.join(row.values())},1\n")
    for repeats in (True, False):
        with pytest.raises(ValueError, match=f"A row has a blank {column}"):
            load_predictions(us, allow_repeated_combined=repeats)
    note = dict.fromkeys(
        ("case_annotation", "case_failure_sources", "case_failure_subtypes"), "MOCK"
    )
    path = tmp_path / "annotations" / "us_case_notes.csv"
    pd.DataFrame([{**row, **note}]).to_csv(path, index=False)
    with pytest.raises(ValueError, match=f"A row has a blank {column}"):
        load_case_annotations(us)


ANSWERS = [
    *(("1", 1.0), ("1.0", 1.0), ("-7", -7.0), ("0.5", 0.5), ("1e3", 1000.0)),
    *((text, None) for text in ("", "NA", "NULL", "nan", "None")),
]


@pytest.mark.parametrize("text, value", ANSWERS)
def test_a_saved_answer_is_a_number_or_a_blank_for_both_readers(tmp_path, text, value):
    (tmp_path / "predictions.csv").write_text(f"{KEYS}m,s0,snap,{text}\n")
    (saved,) = load_predictions(tmp_path)["prediction"]
    (counted,) = read_answers(tmp_path)["m"].values()
    assert counted == value
    assert pd.isna(saved) if value is None else saved == value


@pytest.mark.parametrize(
    "text",
    ["True", "False", "yes", "inf", "-Infinity", "1e999", "1_000", "$5", "0x10", " "],
)
@pytest.mark.parametrize("beside", ["", "m,s1,snap,1\n"])
def test_both_readers_refuse_any_other_answer(tmp_path, text, beside):
    """pandas would make a column of True yes answers, worth 1 each."""
    path = tmp_path / "predictions.csv"
    path.write_text(f"{KEYS}{beside}m,s0,head_medicaid_eligible,{text}\n")
    for read in (load_predictions, read_answers):
        with pytest.raises(ValueError, match="no finite number and no blank"):
            read(tmp_path)


@given(st.text(alphabet="0123456789+-.eE_ ,naNAif", max_size=8))
def test_the_two_readers_take_the_same_texts_for_answers(text):
    def says(read):
        try:
            value = read(text)
        except ValueError:
            return "refused"
        return None if value is None or np.isnan(value) else float(value)

    assert says(saved_csv._answer) == says(recount.as_answer)


def test_a_nul_character_is_refused(tmp_path):
    """pandas would read the first of these answers as 1. The second is past the part
    of the file that is read at once."""
    for text in (f"{KEYS}m,s1,flag,1\0.4\n", KEYS + "m,s1,flag,1\n" * 90_000 + "\0"):
        path = tmp_path / "predictions.csv"
        path.write_text(text)
        packed = tmp_path / "predictions.csv.gz"
        packed.write_bytes(gzip.compress(text.encode()))
        for source in (path, str(packed), io.StringIO(text), io.BytesIO(text.encode())):
            with pytest.raises(ValueError, match="holds a NUL character"):
                read_csv(source)
    with pytest.raises(ValueError, match="no finite number and no blank"):
        recount.as_answer("1\0.4")


@pytest.mark.parametrize(
    "header",
    [
        "model,scenario_id,variable,prediction,prediction",
        'model,scenario_id,variable,prediction,"prediction"',
        "model,scenario_id,variable,prediction, prediction ",
        "model,scenario_id,variable,prediction,\ufeffprediction",
        "\ufeffmodel,scenario_id,variable,prediction,model",
        '\ufeff"model",scenario_id,variable,prediction,model',
    ],
)
def test_both_readers_refuse_a_column_named_twice(tmp_path, header):
    """pandas takes the first of two columns and csv the last: a right answer here for
    one, and a blank for the other. No row is read first."""
    for text in (f"{header}\nm,s0,flag,1,\n", f"{header}\nm,s0,flag,yes,\n", header):
        path = tmp_path / "predictions.csv"
        path.write_text(text, encoding="utf-8")
        packed = tmp_path / "MOCK.csv.gz"
        packed.write_bytes(gzip.compress(text.encode()))
        for source in (path, packed, io.StringIO(text), io.BytesIO(text.encode())):
            with pytest.raises(ValueError, match="names a column twice"):
                read_csv(source)
        with pytest.raises(ValueError, match="names a column twice"):
            read_answers(tmp_path)
        # pandas takes the header from the first line with more than spaces in it.
        for above in ("\n", " \t\n", "\ufeff\n"):
            with pytest.raises(ValueError, match="names a column twice"):
                read_csv(io.StringIO(above + text))


@pytest.mark.parametrize("name", ["model", '"model"'])
def test_both_readers_leave_out_a_mark_at_the_start(tmp_path, name):
    path = tmp_path / "predictions.csv"
    text = f"\ufeff{name},scenario_id,variable,prediction\nm,s0,snap,5\n"
    path.write_text(text, encoding="utf-8")
    assert read_answers(tmp_path) == {"m": {("s0", "snap"): 5}}
    assert read_csv(path).to_dict("list") == {
        "model": ["m"],
        "scenario_id": ["s0"],
        "variable": ["snap"],
        "prediction": [5],
    }


@pytest.mark.filterwarnings("ignore:Length of header")
def test_a_comma_too_many_moves_no_column(tmp_path):
    path = tmp_path / "predictions.csv"
    path.write_text(f"{KEYS}m,s0,snap,5,\nm,s1,snap,6,\n")
    assert read_answers(tmp_path) == {"m": {("s0", "snap"): 5, ("s1", "snap"): 6}}
    saved = load_predictions(tmp_path)
    assert saved["model"].tolist() == ["m", "m"]
    assert saved["prediction"].tolist() == [5, 6]


def test_a_source_is_read_from_where_it_stands():
    text = f"a note\n{KEYS}m,s1,flag,1\n"
    for source in (io.StringIO(text), io.BytesIO(text.encode())):
        source.readline()
        assert read_csv(source)["prediction"].tolist() == [1]


def test_the_blanks_are_the_ones_pandas_knows():
    from pandas._libs.parsers import STR_NA_VALUES

    assert saved_csv.BLANKS == recount.BLANKS == set(STR_NA_VALUES)


def test_whole_answers_are_written_out_whole(tmp_path):
    """As a run's own file has them, so putting files together changes none."""
    text = f"{KEYS}m,s0,snap,5\nm,s1,snap,0\n"
    assert read_csv(io.StringIO(text)).to_csv(index=False) == text


@pytest.mark.parametrize("text", UNEVEN)
def test_the_package_and_the_recount_read_the_same_numbers(tmp_path, text):
    reference = tmp_path / "reference_outputs.csv"
    reference.write_text(f"scenario_id,variable,value\ns0,snap,{text}\n")
    package = read_reference_csv(reference)
    assert package["value"].tolist() == [read_reference(reference)["s0", "snap"]]

    (tmp_path / "predictions.csv").write_text(f"{KEYS}m,s0,snap,{text}\n")
    answers = load_predictions(tmp_path)
    (saved,) = read_answers(tmp_path)["m"].values()
    assert answers["prediction"].tolist() == [saved] == [float(text)]


def test_putting_the_runs_together_keeps_every_digit(tmp_path):
    """An export writes the per-model files out as one."""
    shards = tmp_path / "by_model"
    shards.mkdir()
    for name, amount in zip("abc", UNEVEN, strict=True):
        (shards / f"{name}.csv").write_text(f"{KEYS}{name},s0,snap,{amount}\n")
    merged = load_predictions(tmp_path, save=True)
    np.testing.assert_array_equal(merged["prediction"], [float(x) for x in UNEVEN])
    written = (tmp_path / "predictions.csv").read_text().splitlines()[1:]
    # In as few digits as it takes to give the same number again.
    shortest = [repr(float(x)) for x in UNEVEN]
    assert [line.rsplit(",", 1)[1] for line in written] == shortest
