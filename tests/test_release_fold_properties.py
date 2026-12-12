"""Release properties on synthetic boards, flags and manuscript inputs.

* fold_board keeps each incumbent and complete addition's rows exactly once,
  including model-specific columns, and omits additions of the wrong size.
* fold_board gives the same combined board for disjoint additions in stages
  as in one batch and rejects a replay of any accepted model.
* validate_held_references accepts any well-formed digest on a valid record,
  but apply_held_references binds it to the exact UTF-8 tool prompt.
* apply_held_references requires a single explanation to cover every member
  of each amount cluster, even when every answer has some explanation.
* moves_beyond_tolerance counts an amount change only past a dollar and
  every change of an eligibility flag.
* partition_rerun_sweep_moves and partition_review_sweep_moves count each
  changed reading once, with exclusion taking precedence over tolerance.
* partition_engine_upgrade_changes agrees with the sweeps on all scored
  moves and separates new exclusions from restorations.
* engine_version_number and engine_version_key recover the bare version
  and numeric components of bare or labelled three-part releases.
* engine_version_count_phrase pairs each bare release with its own count
  in numeric order, even when counts need thousands separators.
* count_word and restored_split_sentence use words through ten and digits
  thereafter for the total and both nonempty parts of any split.
"""

import hashlib
from collections import Counter
from copy import deepcopy
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from policybench import paper_results as paper
from policybench.fold_board import FoldError, fold_board
from policybench.held_references import apply_held_references, validate_held_references
from tests.test_fold_board import predictions
from tests.test_held_references import MEDICAID, _document, _flag, _prompts, _record


def _frame(model, size, offset):
    frame = predictions(model, size, rows_per_scenario=1)
    frame["prediction"] = range(offset, offset + size)
    return frame


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    size=st.integers(2, 8),
    start=st.integers(-1000, 1000),
    difference=st.sampled_from([-1, 1]),
    reverse=st.booleans(),
)
def test_batch_and_staged_folds(size, start, difference, reverse):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        base = root / "base.csv"
        board = pd.concat([_frame("a", size, start), _frame("b", size, start + 10)])
        board.to_csv(base, index=False)
        first = _frame("c", size, start + 20)
        first["cache_write_prompt_tokens"] = 12
        second = _frame("d", size, start + 30)
        second["explanation"] = "synthetic, with a comma"
        if reverse:
            first, second = second, first
        short_or_long = _frame("e", size + difference, start + 40)
        paths = [root / f"add-{i}.csv" for i in range(3)]
        for path, frame in zip(paths, [first, short_or_long, second]):
            frame.to_csv(path, index=False)

        out = root / "batch"
        result = fold_board(base, paths, root, out, export=False)
        assert set(result["excluded"]) == {"e"}
        assert result["models"] == 4
        assert result["rows"] == 4 * size
        assert sorted(result["folded"]) == ["c", "d"]
        assert {p.stem for p in (out / "by_model").glob("*.csv")} == {"c", "d"}
        for frame in (first, second):
            shard = out / "by_model" / f"{frame.model.iloc[0]}.csv"
            pd.testing.assert_frame_equal(pd.read_csv(shard), frame)

        expected = pd.concat([board, first, second], ignore_index=True)
        fold_board(base, paths[:2], root, root / "first", export=False)
        interim = root / "first/us/predictions.csv"
        fold_board(interim, paths[2:], root, root / "second", export=False)
        for stage in (out, root / "second"):
            combined = pd.read_csv(stage / "us/predictions.csv")
            pd.testing.assert_frame_equal(combined, expected)
        with pytest.raises(FoldError, match="already on the base board"):
            fold_board(interim, paths[:1], root, root / "replay", export=False)


@settings(max_examples=200, deadline=None, derandomize=True)
@given(prompt=st.text(min_size=1), suffix=st.sampled_from([" ", "\n", "é", "\0"]))
def test_only_the_reworded_household_loses_its_holds(prompt, suffix):
    flags = [_flag("a"), _flag("b"), _flag("a", MEDICAID, 1, (0,)), _flag("c")]
    records = [_record("a"), _record("b"), _record("a", MEDICAID, 1, (0,))]
    for record in records:
        record["prompt_sha256"] = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    payload = _prompts(a=prompt, b=prompt, c=prompt)
    assert validate_held_references(_document(*records)) == records
    digest = records[0]["prompt_sha256"]
    with pytest.raises(ValueError, match="prompt_sha256"):
        invalid = dict(records[0], prompt_sha256=digest + "0")
        validate_held_references(_document(invalid))
    assert apply_held_references(flags, records, payload)[0] == [flags[3]]

    changed = _prompts(a=prompt + suffix, b=prompt, c=prompt)
    original = deepcopy((flags, records, changed))
    kept, report = apply_held_references(flags, records, changed)
    assert (flags, records, changed) == original
    assert kept == [flags[0], flags[2], flags[3]]
    assert [row["record"] for row in report["held"]] == [records[1]]
    assert [row["record"] for row in report["not_applied"]] == [records[0], records[2]]
    assert {row["reason"] for row in report["not_applied"]} == {"prompt_changed"}


@pytest.mark.parametrize("offsets", list(product([-0.25, 0, 0.25], repeat=3)))
def test_one_explanation_must_cover_the_whole_cluster(offsets):
    # All three answers round to 50. A low and a high cannot share 49 or 51.
    flag = _flag(answers=([50 + delta for delta in offsets],))
    record = _record(answers=(49, 51))
    kept, report = apply_held_references([flag], [record], _prompts("scenario_001"))
    if min(offsets) < 0 < max(offsets):
        assert kept == [flag]
        assert report["not_applied"][0]["reason"] == "unexplained_consensus"
    else:
        assert not kept
        (cluster,) = report["held"][0]["clusters"]
        assert all(abs(50 + d - cluster["explained_answer"]) <= 1 for d in offsets)


# One household can have both kinds of output. Each reading can move both.
_MOVES = [
    ("snap", 0, 0, False),
    ("snap", 0, 0.5, False),
    ("snap", 0, 1, False),
    ("snap", 0, 1.25, True),
    (MEDICAID, 0, 0, False),
    (MEDICAID, 0, 1, True),
]


@pytest.mark.parametrize("variable, before, after, beyond", _MOVES)
def test_tolerance_in_both_directions(variable, before, after, beyond):
    assert paper.moves_beyond_tolerance(variable, before, after) == beyond
    assert paper.moves_beyond_tolerance(variable, after, before) == beyond


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    readings=st.lists(st.sampled_from(_MOVES), max_size=20),
    prior=st.sets(st.sampled_from(["snap", MEDICAID])),
    added=st.sets(st.sampled_from(["snap", MEDICAID])),
)
def test_rerun_and_review_count_the_same_readings(readings, prior, added):
    before = {("a", variable) for variable in prior}
    now = before | {("a", variable) for variable in added}
    sweeps = []
    moves = []
    expected = Counter()
    for i, (variable, old, new, beyond) in enumerate(readings):
        # Two readings of one sweep can share a key but cross different bounds.
        name = f"sweep-{i // 2}"
        if i % 2 == 0:
            sweeps.append({"sweep": name, "moves": []})
        sweeps[-1]["moves"].append(
            dict(scenario_id="a", variable=variable, baseline=old, recomputed=new)
        )
        if old == new:
            continue
        key = (name, "a", variable)
        moves.append((*key, old, new))
        if variable in prior:
            group = "excluded_before"
        elif variable in added:
            group = "newly_excluded"
        else:
            group = "scored_beyond_tolerance" if beyond else "scored_within_tolerance"
        expected[group, key] += 1

    review = paper.partition_review_sweep_moves(moves, before, now)
    assert Counter((g, k) for g, keys in review.items() for k in keys) == expected
    rerun = paper.partition_rerun_sweep_moves({"sweeps": sweeps}, now)
    assert Counter(rerun["excluded"]) == Counter(
        review["excluded_before"] + review["newly_excluded"]
    )
    for group in ("scored_beyond_tolerance", "scored_within_tolerance"):
        assert Counter(rerun[group]) == Counter(review[group])


@pytest.mark.parametrize(
    "variable, old, new, beyond", [m for m in _MOVES if m[1] != m[2]]
)
def test_upgrade_and_sweep_agree_on_scored_changes(variable, old, new, beyond):
    changes = [
        dict(scenario_id=sid, variable=variable, previous=old, regenerated=new)
        for sid in ("scored", "removed", "back")
    ]
    upgrade = paper.partition_engine_upgrade_changes(
        changes, {("removed", variable)}, {("back", variable)}
    )
    assert upgrade == {
        "scored_changes": changes[:1] if beyond else [],
        "within_tolerance": [] if beyond else changes[:1],
        "new_exclusions": [changes[1]],
        "restored": [changes[2]],
    }


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    counts=st.dictionaries(
        st.tuples(st.integers(0, 3), st.integers(0, 120), st.integers(0, 50)),
        st.integers(1, 100_000),
        max_size=8,
    )
)
def test_release_labels_and_counts_follow_numeric_versions(counts):
    versions = {parts: ".".join(map(str, parts)) for parts in counts}
    for parts, version in versions.items():
        for label in (version, f"policyengine-us {version}"):
            assert paper.engine_version_number(label) == version
            assert paper.engine_version_key(label) == parts

    by_version = {versions[k]: v for k, v in counts.items()}
    phrase = paper.engine_version_count_phrase(by_version)
    assert phrase == ", ".join(
        f"{counts[k]:,} computed with policyengine-us {versions[k]}"
        if i == 0
        else f"{counts[k]:,} with {versions[k]}"
        for i, k in enumerate(sorted(counts))
    )


_SMALL = "no one two three four five six seven eight nine ten".split()


@pytest.mark.parametrize("n, word", list(enumerate(_SMALL)))
def test_small_counts(n, word):
    assert paper.count_word(n) == word


@settings(max_examples=200, deadline=None, derandomize=True)
@given(returned=st.integers(1, 2000), ruled=st.integers(1, 2000))
def test_restoration_counts_in_prose(returned, ruled):
    def word(n):
        return _SMALL[n] if n < len(_SMALL) else f"{n:,}"

    sentence = paper.restored_split_sentence(returned + ruled, ruled, "2026-01-01")
    assert f"behind {word(returned + ruled)} outputs" in sentence
    assert f"excluded {word(returned)} of them" in sentence
    assert f"the other {word(ruled)}," in sentence
