"""Release properties for synthetic boards, held references and paper counts.

* For any common prediction grid, fold_board keeps each incumbent and complete
  addition's rows and extra columns exactly once and omits wrong-sized additions.
* For disjoint additions, fold_board gives the same board in stages as in one
  batch and refuses a replay of a model already folded.
* For every subset of scoring files, fold_board replaces stale copies in a
  reused output directory and removes those absent from the source.
* For otherwise valid records, validate_held_references requires exactly 64
  lowercase hex digits in prompt_sha256.
* For nonempty UTF-8 prompts, apply_held_references releases only the reworded
  household's holds and keeps the original flags in order for judgment.
* For three amount answers rounding to the same dollar, apply_held_references
  needs one explained answer within a dollar of all three to hold the cluster.
* For amounts and eligibility flags, moves_beyond_tolerance counts only changes
  over a dollar and every flag flip, in either direction.
* For any sweep readings, partition_rerun_sweep_moves and
  partition_review_sweep_moves count each change once, even for repeated keys,
  with exclusions taking precedence over tolerance.
* For changed amounts and flags, partition_engine_upgrade_changes separates new
  exclusions and restorations and applies the same tolerance to scored changes.
* For bare and labelled three-part releases, engine_version_number recovers the
  bare version and engine_version_key recovers its numeric components.
* For any counts by bare release, engine_version_count_phrase pairs each
  release with its count exactly once in numeric version order.
* For nonnegative counts, count_word spells out counts through ten and
  restored_split_sentence gives the same total and split as restored_split_clause.
"""

import hashlib
from collections import Counter
from copy import deepcopy
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from policybench import paper_results as paper
from policybench.fold_board import FoldError, fold_board
from policybench.held_references import apply_held_references, validate_held_references
from tests.test_fold_board import predictions
from tests.test_held_references import MEDICAID, _document, _flag, _prompts, _record


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    scenarios=st.integers(1, 6),
    outputs=st.integers(2, 4),
    difference=st.sampled_from([-1, 1]),
    data=st.data(),
)
def test_batch_and_staged_folds(scenarios, outputs, difference, data):
    size = scenarios * outputs

    def rows(model, offset):
        frame = predictions(model, scenarios, outputs)
        # Distinct values expose a swap even between two rows of the same model.
        frame["prediction"] = range(offset, offset + size)
        return frame

    board = pd.concat([rows("a", 0), rows("b", size)], ignore_index=True)
    first = rows("c", 2 * size).assign(cache_write_prompt_tokens=12)
    first = first.iloc[data.draw(st.permutations(range(size)))].reset_index(drop=True)
    second = rows("d", 3 * size).assign(explanation="synthetic, with a comma")
    wrong_size = predictions("e", scenarios + 1, outputs).head(size + difference)
    expected = pd.concat([board, first, second], ignore_index=True)

    with TemporaryDirectory() as directory:
        root = Path(directory)
        base = root / "base.csv"
        board.to_csv(base, index=False)
        paths = [root / name for name in ("first.csv", "wrong-size.csv", "second.csv")]
        for path, frame in zip(paths, [first, wrong_size, second], strict=True):
            frame.to_csv(path, index=False)

        batch = root / "batch"
        result = fold_board(base, paths, root, batch, export=False)
        assert set(result["excluded"]) == {"e"}
        assert result["folded"] == ["c", "d"]
        assert (result["models"], result["rows"]) == (4, len(expected))
        shards = batch / "by_model"
        assert {p.stem for p in shards.glob("*.csv")} == {"c", "d"}
        for model, frame in (("c", first), ("d", second)):
            pd.testing.assert_frame_equal(pd.read_csv(shards / f"{model}.csv"), frame)

        fold_board(base, paths[:2], root, root / "first", export=False)
        interim = root / "first/us/predictions.csv"
        fold_board(interim, paths[2:], root, root / "second", export=False)
        for stage in (batch, root / "second"):
            combined = pd.read_csv(stage / "us/predictions.csv")
            pd.testing.assert_frame_equal(combined, expected)
        with pytest.raises(FoldError, match="already on the base board"):
            fold_board(interim, paths[:1], root, root / "replay", export=False)


_SCORING_FILES = (
    "reference_outputs.csv",
    "reference_outputs.csv.meta.json",
    "reference_exclusions.json",
    "scenarios.csv",
    "scenarios.csv.meta.json",
)


@pytest.mark.parametrize(
    "present", list(product([False, True], repeat=len(_SCORING_FILES)))
)
def test_reused_fold_carries_only_current_scoring_files(tmp_path, present):
    base = tmp_path / "base.csv"
    predictions("a", 1).to_csv(base, index=False)
    out = tmp_path / "out"
    staged = out / "us"
    staged.mkdir(parents=True)
    for name, include in zip(_SCORING_FILES, present, strict=True):
        (staged / name).write_bytes(b"stale")
        if include:
            (tmp_path / name).write_bytes(name.encode("ascii"))

    fold_board(base, [], tmp_path, out, export=False)
    for name, include in zip(_SCORING_FILES, present, strict=True):
        if include:
            assert (staged / name).read_bytes() == name.encode("ascii")
        else:
            assert not (staged / name).exists()


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    digest=st.binary(min_size=32, max_size=32).map(bytes.hex),
    position=st.integers(0, 63),
    replacement=st.sampled_from(["", "A", "g", "\n", "00"]),
)
def test_held_digest_format(digest, position, replacement):
    record = dict(_record(), prompt_sha256=digest)
    assert validate_held_references(_document(record)) == [record]
    invalid = digest[:position] + replacement + digest[position + 1 :]
    with pytest.raises(ValueError, match="prompt_sha256"):
        validate_held_references(_document(dict(record, prompt_sha256=invalid)))


@settings(max_examples=200, deadline=None, derandomize=True)
@given(prompt=st.text(min_size=1), suffix=st.sampled_from([" ", "\n", "\u00e9", "\0"]))
def test_only_the_reworded_household_loses_its_holds(prompt, suffix):
    flags = [_flag("a"), _flag("b"), _flag("a", MEDICAID, 1, (0,)), _flag("c")]
    records = [_record("a"), _record("b"), _record("a", MEDICAID, 1, (0,))]
    for record in records:
        record["prompt_sha256"] = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    payload = _prompts(a=prompt, b=prompt, c=prompt)
    assert apply_held_references(flags, records, payload)[0] == [flags[3]]

    changed = _prompts(a=prompt + suffix, b=prompt, c=prompt)
    original = deepcopy((flags, records, changed))
    kept, report = apply_held_references(flags, records, changed)
    assert (flags, records, changed) == original
    # The caller uses object identity to decide which cases were held.
    assert list(map(id, kept)) == [id(flags[i]) for i in (0, 2, 3)]
    assert [row["record"] for row in report["held"]] == [records[1]]
    assert [row["record"] for row in report["not_applied"]] == [records[0], records[2]]
    assert {row["reason"] for row in report["not_applied"]} == {"prompt_changed"}


@pytest.mark.parametrize("offsets", list(product([-0.25, 0, 0.25], repeat=3)))
def test_one_explanation_must_cover_the_whole_cluster(offsets):
    # All answers round to 50. A low and a high cannot share either explanation.
    answers = [50 + delta for delta in offsets]
    flag = _flag(answers=(answers,))
    record = _record(answers=(49, 51))
    kept, report = apply_held_references([flag], [record], _prompts("scenario_001"))
    if min(answers) < 50 < max(answers):
        assert kept == [flag]
        assert report["not_applied"][0]["reason"] == "unexplained_consensus"
    else:
        assert not kept
        (cluster,) = report["held"][0]["clusters"]
        assert cluster["explained_answer"] in (49, 51)
        assert all(abs(value - cluster["explained_answer"]) <= 1 for value in answers)


_READINGS = [
    ("snap", 10, 10, False),
    ("snap", 10, 10.99, False),
    ("snap", 10, 11, False),
    ("snap", 10, 8.99, True),
    (MEDICAID, 0, 0, False),
    (MEDICAID, 0, 1, True),
]


@pytest.mark.parametrize(
    "variable, before, after, beyond", _READINGS + [(MEDICAID, 1, 1, False)]
)
def test_tolerance_in_both_directions(variable, before, after, beyond):
    for old, new in ((before, after), (after, before)):
        assert paper.moves_beyond_tolerance(variable, old, new) == beyond
        if old == new:
            continue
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


_CELLS = list(product(["a", "b"], ["snap", MEDICAID]))


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    readings=st.lists(
        st.tuples(st.sampled_from(["a", "b"]), st.sampled_from(_READINGS)), max_size=24
    ),
    before=st.sets(st.sampled_from(_CELLS)),
    added=st.sets(st.sampled_from(_CELLS)),
)
@example(
    readings=[
        ("a", ("snap", 10, 11, False)),
        ("a", ("snap", 10, 8.99, True)),
        ("a", ("snap", 10, 11, False)),
    ],
    before=set(),
    added=set(),
)
def test_rerun_and_review_count_the_same_readings(readings, before, added):
    sweeps = []
    moves = []
    expected = Counter()
    for i, (sid, (variable, old, new, beyond)) in enumerate(readings):
        # Several readings of one sweep can share a key and cross different bounds.
        name = f"sweep-{i // 3}"
        if i % 3 == 0:
            sweeps.append({"sweep": name, "moves": []})
        sweeps[-1]["moves"].append(
            dict(scenario_id=sid, variable=variable, baseline=old, recomputed=new)
        )
        if old == new:
            continue
        key = (name, sid, variable)
        moves.append((*key, old, new))
        if (sid, variable) in before:
            group = "excluded_before"
        elif (sid, variable) in added:
            group = "newly_excluded"
        else:
            group = "scored_beyond_tolerance" if beyond else "scored_within_tolerance"
        expected[group, key] += 1

    now = before | added
    review = paper.partition_review_sweep_moves(moves, before, now)
    assert Counter((g, k) for g, keys in review.items() for k in keys) == expected
    rerun = paper.partition_rerun_sweep_moves({"sweeps": sweeps}, now)
    assert Counter(rerun["excluded"]) == Counter(
        review["excluded_before"] + review["newly_excluded"]
    )
    for group in ("scored_beyond_tolerance", "scored_within_tolerance"):
        assert Counter(rerun[group]) == Counter(review[group])


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    counts=st.dictionaries(
        st.tuples(st.integers(0, 3), st.integers(0, 120), st.integers(0, 50)),
        st.integers(1, 100_000),
        max_size=8,
    )
)
@example(counts={(2, 10, 0): 1000, (2, 9, 0): 1})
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
@given(returned=st.integers(0, 2000), ruled=st.integers(0, 2000))
@example(returned=0, ruled=0)
@example(returned=10, ruled=1)
@example(returned=1, ruled=1000)
def test_restoration_counts_in_prose_and_table(returned, ruled):
    def word(n):
        return _SMALL[n] if n < len(_SMALL) else f"{n:,}"

    total = returned + ruled
    assert paper.count_word(total) == word(total)
    sentence = paper.restored_split_sentence(total, ruled, "2026-01-01")
    clause = paper.restored_split_clause(total, ruled, "2026-01-01")
    if not total:
        assert sentence == ""
        assert clause == "returns no excluded output to scoring"
        return
    assert f"behind {word(total)} output" in sentence
    assert f"behind {total} output" in clause
    for text in (sentence, clause):
        assert ("return" in text) == bool(returned)
        assert ("stay" in text) == bool(ruled)
    if returned and ruled:
        assert f"excluded {word(returned)} of them" in sentence
        assert f"the other {word(ruled)}," in sentence
        back = "one" if returned == 1 else str(returned)
        kept = "one" if ruled == 1 else str(ruled)
        assert f"({back} that earlier releases excluded" in clause
        assert f"the {kept} ruled on" in clause
