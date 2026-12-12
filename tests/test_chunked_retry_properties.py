"""Chunk and retry contracts from the README and docs/runstore.md, using fake rows.

* For any nonnegative scenario count and positive size, chunk_scenario_ranges
  partitions the manifest in order with only the last chunk possibly short.
* For any per-scenario output counts, expected_rows counts all expanded outputs.
* For unique rows, chunk_is_complete and incomplete_chunks agree on which slices
  have the right length and columns and no transport failure, even with model misses.
* For any ordering of input files, merge_chunks and merge_model_outputs keep
  every unique row once and reject any overlap in model, household and variable.
* Known failure: merge_chunks should preserve leading zeros in decimal IDs.
* For any mix of answers, response_retry_units selects whole model-household
  groups with missing predictions, missing required explanations or transport errors.
* For any targeted response, merge_retry_predictions replaces all its rows or
  none, retaining the originals unless the retry covers every output without errors.
* For positive budgets, next_completion_budget doubles up to the ceiling and
  signals exhaustion at or beyond it.
* For each provider field, with_completion_budget and completion_budget_from_kwargs
  round-trip positive budgets without changing the original request.
"""

from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from policybench.chunked_eval import (
    chunk_is_complete,
    chunk_scenario_ranges,
    expected_rows,
    incomplete_chunks,
    merge_chunks,
    merge_model_outputs,
)
from policybench.completion_budget import (
    completion_budget_from_kwargs,
    next_completion_budget,
    with_completion_budget,
)
from policybench.retry_eval import merge_retry_predictions, response_retry_units
from policybench.spend_ledger import spend_ledger_path
from tests.test_retry_eval import _source_predictions

PROPERTY = settings(max_examples=200, deadline=None, derandomize=True)
KEY = ["model", "scenario_id", "variable"]
TIMEOUT = "RequestWallTimeoutError: Provider request timed out"
CONTRACT_MISS = "Missing predictions after repair: benefit"


@PROPERTY
@given(count=st.integers(0, 500), size=st.integers(1, 600))
def test_ranges_partition_manifest(count, size):
    chunks = chunk_scenario_ranges(
        scenario_count=count, chunk_size=size, chunk_dir=Path("chunks")
    )
    assert len({chunk.path for chunk in chunks}) == len(chunks)
    cursor = 0
    for chunk in chunks:
        assert chunk.start == cursor
        assert 0 < chunk.end - chunk.start <= size
        assert chunk.end == count or chunk.end - chunk.start == size
        cursor = chunk.end
    assert cursor == count


def _rows(counts, start=0, model="m"):
    return pd.DataFrame(
        [
            (model, f"s{i}", f"v{j}", i * 10 + j, "answer", "")
            for i, count in enumerate(counts, start)
            for j in range(count)
        ],
        columns=[*KEY, "prediction", "explanation", "error"],
    )


@PROPERTY
@given(
    counts=st.lists(st.integers(0, 4), min_size=1, max_size=8),
    size=st.integers(1, 5),
    required=st.booleans(),
    data=st.data(),
)
def test_resume_checks_each_slice(counts, size, required, data):
    assert expected_rows(scenario_program_counts=counts) == len(_rows(counts))
    with TemporaryDirectory() as directory:
        chunks = chunk_scenario_ranges(
            scenario_count=len(counts), chunk_size=size, chunk_dir=Path(directory)
        )
        pending = []
        for chunk in chunks:
            subset = counts[chunk.start : chunk.end]
            rows = _rows(subset, chunk.start)
            cases = ["ok", "absent", "no explanation column", "no prediction column"]
            if not rows.empty:
                cases += ["short", "timeout", "contract miss"]
            case = data.draw(st.sampled_from(cases))
            if case == "short":
                rows = rows.iloc[:-1]
            elif case == "timeout":
                rows.loc[rows.index[-1], "error"] = TIMEOUT
            elif case == "contract miss":
                rows.loc[0, ["prediction", "explanation", "error"]] = (
                    None,
                    "",
                    CONTRACT_MISS,
                )
            elif case == "no explanation column":
                rows = rows.drop(columns="explanation")
            elif case == "no prediction column":
                rows = rows.drop(columns="prediction")
            if case != "absent":
                rows.to_csv(chunk.path, index=False)

            complete = case in ("ok", "contract miss") or (
                case == "no explanation column" and not required
            )
            if not complete:
                pending.append(chunk)
            assert (
                chunk_is_complete(
                    chunk.path,
                    scenario_program_counts=subset,
                    require_explanations=required,
                )
                == complete
            )

        assert (
            incomplete_chunks(
                chunks=chunks,
                scenario_program_counts=counts,
                require_explanations=required,
            )
            == pending
        )


def _assert_rows(path, expected):
    actual = pd.read_csv(
        path,
        dtype={"scenario_id": str},
        keep_default_na=False,
        na_values={"prediction": [""]},
    )
    pd.testing.assert_frame_equal(
        actual.sort_values(KEY).reset_index(drop=True),
        expected.sort_values(KEY).reset_index(drop=True),
        check_dtype=False,
    )


@PROPERTY
@given(
    counts=st.lists(st.integers(1, 4), min_size=2, max_size=6),
    size=st.integers(1, 4),
    data=st.data(),
)
def test_merges_preserve_keyed_rows_in_any_order(counts, size, data):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        chunks = chunk_scenario_ranges(
            scenario_count=len(counts), chunk_size=size, chunk_dir=root
        )
        for chunk in chunks:
            _rows(counts[chunk.start : chunk.end], chunk.start).to_csv(
                chunk.path, index=False
            )
        first, second = root / "m.csv", root / "other.csv"
        paths = data.draw(st.permutations([chunk.path for chunk in chunks]))
        merge_chunks(model="m", chunk_paths=paths, output_path=first)
        _assert_rows(first, _rows(counts))

        other = _rows(counts, model="other")
        other["prediction"] += 100
        other.to_csv(second, index=False)
        combined = merge_model_outputs(
            model_output_paths=data.draw(st.permutations([first, second])),
            output_path=root / "combined.csv",
        )
        _assert_rows(combined, pd.concat([_rows(counts), other]))


@pytest.mark.parametrize("by_model", [False, True])
@pytest.mark.parametrize("offset", [0, 100])
def test_merges_reject_overlap(tmp_path, by_model, offset):
    first, second = tmp_path / "a.csv", tmp_path / "b.csv"
    _rows([2]).to_csv(first, index=False)
    overlapping = _rows([1, 1])
    overlapping["prediction"] += offset
    overlapping.to_csv(second, index=False)
    output = tmp_path / "combined.csv"
    with pytest.raises(ValueError, match="duplicate"):
        if by_model:
            merge_model_outputs(model_output_paths=[first, second], output_path=output)
        else:
            merge_chunks(model="m", chunk_paths=[first, second], output_path=output)
    assert not output.exists()
    assert not spend_ledger_path(output).exists()


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="finding: merge_chunks drops leading zeros from household IDs",
)
@PROPERTY
@given(number=st.integers(0, 9999))
def test_chunk_merge_preserves_padded_household_id(number):
    # A mixed manifest can put a decimal-looking ID in a chunk of its own.
    with TemporaryDirectory() as directory:
        root = Path(directory)
        paths = [root / "a.csv", root / "b.csv"]
        rows = _rows([1, 1])
        rows.loc[0, "scenario_id"] = f"0{number}"
        for i, path in enumerate(paths):
            rows.iloc[[i]].to_csv(path, index=False)
        output = root / "combined.csv"
        merge_chunks(model="m", chunk_paths=paths, output_path=output)
        _assert_rows(output, rows)


@PROPERTY
@given(
    groups=st.lists(
        st.lists(
            st.tuples(
                st.one_of(st.none(), st.integers(-1000, 1000)),
                st.sampled_from([None, "", "  ", "answer"]),
                st.sampled_from([None, CONTRACT_MISS, TIMEOUT]),
            ),
            min_size=1,
            max_size=4,
        ),
        min_size=1,
        max_size=6,
    ),
    required=st.booleans(),
    explanations=st.booleans(),
)
def test_retry_units_count_failures_across_whole_responses(
    groups, required, explanations
):
    records = []
    expected = []
    for i, answers in enumerate(groups):
        model, scenario = f"m{i % 2}", f"s{i // 2}"
        missing = blank = transport = 0
        for j, (value, explanation, error) in enumerate(answers):
            records.append((model, scenario, f"v{j}", value, explanation, error))
            missing += value is None
            blank += required and (not explanations or not (explanation or "").strip())
            transport += error == TIMEOUT
        if missing or blank or transport:
            expected.append((model, scenario, missing, blank, transport, len(answers)))

    frame = pd.DataFrame(records, columns=[*KEY, "prediction", "explanation", "error"])
    if not explanations:
        frame = frame.drop(columns="explanation")
    units = response_retry_units(frame, require_explanations=required)
    columns = [
        "model",
        "scenario_id",
        "missing_predictions",
        "missing_explanations",
        "infrastructure_error_rows",
        "source_rows",
    ]
    actual = units[columns].itertuples(index=False, name=None)
    assert sorted(actual) == sorted(expected)


@pytest.mark.parametrize("required", [False, True])
@pytest.mark.parametrize(
    "case",
    [
        "valid",
        "absent",
        "partial",
        "wrong variable",
        "duplicate",
        "missing",
        "blank",
        "parser error",
        "timeout",
    ],
)
def test_retry_replaces_whole_responses_or_nothing(tmp_path, required, case):
    # Always include a valid sibling household and an unsolicited retry for
    # another model, even when the response under test fails.
    original = _source_predictions().fillna({"error": ""})
    failed = original[original.model == "model_a"]
    source = pd.concat([original, failed.assign(scenario_id="s2")], ignore_index=True)
    retry = source.assign(
        prediction=[10, 20, 30, 40, 50, 60], explanation="retry", error=""
    )
    if case == "absent":
        retry = retry.drop([0, 1])
    elif case == "partial":
        retry = retry.drop(1)
    elif case == "wrong variable":
        retry.loc[1, "variable"] = "extra"
    elif case == "duplicate":
        retry = pd.concat([retry, retry.iloc[[0]]])
    elif case == "missing":
        retry.loc[1, "prediction"] = None
    elif case == "blank":
        retry.loc[1, "explanation"] = "  "
    elif case == "parser error":
        retry.loc[1, "error"] = CONTRACT_MISS
    elif case == "timeout":
        retry.loc[1, "error"] = TIMEOUT

    targets = pd.DataFrame(
        {"model": ["model_a", "model_a"], "scenario_id": ["s1", "s2"]}
    )
    source.to_csv(tmp_path / "source.csv", index=False)
    retry.to_csv(tmp_path / "retry.csv", index=False)
    targets.to_csv(tmp_path / "targets.csv", index=False)
    result = merge_retry_predictions(
        source_predictions=tmp_path / "source.csv",
        retry_predictions=tmp_path / "retry.csv",
        target_units=tmp_path / "targets.csv",
        output_dir=tmp_path / "round",
        require_explanations=required,
    )

    accept = case == "valid" or (case == "blank" and not required)
    replaced = [0, 1, 4, 5] if accept else [4, 5]
    kept = source.drop(replaced)
    accepted = retry.loc[replaced]
    _assert_rows(result["merged_predictions"], pd.concat([kept, accepted]))
    _assert_rows(result["accepted_retry_rows"], accepted)
    _assert_rows(result["replaced_original_responses"], source.loc[replaced])
    _assert_units(result["accepted_retry_units"], ["s1", "s2"] if accept else ["s2"])
    _assert_units(result["rejected_retry_units"], [] if accept else ["s1"])


def _assert_units(path, scenarios):
    units = pd.read_csv(path)
    assert sorted(zip(units.model, units.scenario_id, strict=True)) == [
        ("model_a", scenario) for scenario in scenarios
    ]


tokens = st.integers(1, 128_000)


@PROPERTY
@given(current=tokens, ceiling=tokens)
def test_budget_reaches_ceiling_then_stops(current, ceiling):
    while current < ceiling:
        following = next_completion_budget(current, ceiling)
        assert following == min(2 * current, ceiling)
        current = following
    assert next_completion_budget(current, ceiling) is None


@pytest.mark.parametrize(
    "field", ["max_completion_tokens", "max_output_tokens", "max_tokens"]
)
@PROPERTY
@given(old=tokens, new=tokens)
def test_budget_round_trip(field, old, new):
    request = {"model": "m", field: old}
    updated = with_completion_budget(request, new)
    assert request == {"model": "m", field: old}
    assert updated == {"model": "m", field: new}
    assert completion_budget_from_kwargs(request) == old
    assert completion_budget_from_kwargs(updated) == new
