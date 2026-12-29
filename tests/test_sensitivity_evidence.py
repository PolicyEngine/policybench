"""The Fable 5.1 and Haiku 5.5 thinking sensitivity claims, and the August
runs', are pinned to committed evidence.

``sensitivity/data/`` holds the run's predictions and per-variable rates with a
summary JSON; the doc's headline numbers must match the summary, the committed
files must match the summary's hashes, and the exact-match score must
recompute from the committed predictions against the frozen references and
weights.
"""

import gzip
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest

from policybench.analysis import analyze_no_tools
from policybench.reference_exclusions import (
    load_reference_exclusions,
    scored_reference_for,
)
from policybench.reference_readings import load_reference_readings
from policybench.scorer_vectors import canonical_filtered_scores
from policybench.snapshot_payload import read_run_payload
from policybench.spec import output_group_id
from tests.test_accepted_readings_in_run import analyzed, payload_for, write_run

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import rescore_sensitivity_summaries as rescore  # noqa: E402
import sensitivity_by_variable  # noqa: E402

DATA = ROOT / "sensitivity" / "data"
SUMMARY = json.loads((DATA / "claude-fable-5-1-thinking.json").read_text())
HAIKU = json.loads((DATA / "claude-haiku-5-5-thinking.json").read_text())
# The per-model summaries (one run each), as opposed to AUGUST's three.
SUMMARIES = {
    "sensitivity-claude-fable-5-1-thinking": SUMMARY,
    "sensitivity-claude-haiku-5-5-thinking": HAIKU,
}
AUGUST = json.loads((DATA / "claude-thinking-2026-08.json").read_text())
DOC = ROOT / "sensitivity" / "claude-thinking-2026-08.md"
SNAPSHOT_DIR = ROOT / "paper" / "snapshot" / "20260501"
RUN_DIR = SNAPSHOT_DIR / "runs" / "us_full_run_20260612_policyengine_4_16_1_populace"

SENSITIVITY_ROWS = {
    "Claude Fable 5": "claude-fable-5",
    "Claude Opus 5": "claude-opus-5",
    "Claude Sonnet 5": "claude-sonnet-5",
    "Claude Fable 5.1": "claude-fable-5.1",
    "Claude Haiku 5.5": "claude-haiku-5.5",
}


def _would_rank(exact: float, rows: list[dict]) -> int:
    """Match app/src/lib/wouldRank.ts: 1 + rows with strictly higher exact."""
    return 1 + sum(
        (row["exact"] if row.get("exact") is not None else 0) > exact for row in rows
    )


def _unrounded(score: float):
    """The score as a summary has to keep it: no rounding, only the last bits of the
    arithmetic."""
    return pytest.approx(score, rel=0, abs=1e-9)


def test_committed_assets_match_the_summary_pins():
    for summary in SUMMARIES.values():
        for name, pin in summary["assets"].items():
            path = DATA / name
            assert path.exists(), name
            assert path.stat().st_size == pin["bytes"], name
            assert hashlib.sha256(path.read_bytes()).hexdigest() == pin["sha256"], name


def test_doc_table_row_matches_the_summary():
    text = DOC.read_text()
    board = SUMMARY["board"]["exact"]
    sens = SUMMARY["sensitivity"]["exact"]
    delta = SUMMARY["delta_exact"]
    pattern = (
        r"^\| Claude Fable 5\.1 \| ([\d.]+) \(#\d+\) \| "
        r"\*\*([\d.]+)\*\* \| ([+-][\d.]+) \|"
    )
    row = re.search(pattern, text, re.M)
    assert row, "Fable 5.1 sensitivity row missing from the doc"
    assert float(row.group(1)) == round(board, 1)
    assert float(row.group(2)) == round(sens, 1)
    assert float(row.group(3)) == round(delta, 1)
    assert (
        f"{SUMMARY['sensitivity']['n_parsed']:,}/{SUMMARY['sensitivity']['n']:,}"
        in text
    )


def test_doc_table_ranks_match_the_frozen_board():
    """Each doc row's scores are its summary's, rounded for display, and its
    ranks are the board's: the board row's own, and where the unrounded
    sensitivity score would place (as app/src/lib/wouldRank.ts ranks it). A
    rank taken from the rounded display value is off by a place whenever
    rounding carries the score past a board row's score."""
    text = re.sub(r"\s+", " ", DOC.read_text())
    rows = read_run_payload(RUN_DIR)["modelStats"]
    snapshot_date = json.loads((SNAPSHOT_DIR / "manifest.json").read_text())[
        "snapshot_date"
    ]
    assert f"on the {len(rows)}-model board ({snapshot_date})" in text
    assert "-model board (" not in text.replace(
        f"on the {len(rows)}-model board ({snapshot_date})", ""
    )
    text = DOC.read_text()
    board_by_model = {row["model"]: row for row in rows}
    blocks = {summary["model"]: summary for summary in SUMMARIES.values()}
    blocks.update({block["model"]: block for block in AUGUST["runs"].values()})
    assert set(blocks) == set(SENSITIVITY_ROWS.values())

    for label, model in SENSITIVITY_ROWS.items():
        pattern = (
            rf"^\| {re.escape(label)} \| ([\d.]+) \(#(\d+)\) \| "
            rf"\*\*([\d.]+)\*\* \| ([+-][\d.]+) \| \**#(\d+)\** \|"
        )
        match = re.search(pattern, text, re.M)
        assert match, f"{label} sensitivity row missing from the doc"
        board_exact, board_rank, sensitivity_exact, delta, would_rank = match.groups()
        block = blocks[model]
        board = board_by_model[model]["exact"]
        assert board == block["board"]["exact"], label
        assert float(board_exact) == round(board, 1), label
        assert float(sensitivity_exact) == round(block["sensitivity"]["exact"], 1), (
            label
        )
        assert float(delta) == round(block["delta_exact"], 1), label
        assert int(board_rank) == _would_rank(board, rows), label
        assert int(would_rank) == _would_rank(block["sensitivity"]["exact"], rows), (
            label
        )
        assert int(would_rank) == block["sensitivity"]["would_rank"], label


@pytest.mark.parametrize("stem", sorted(SUMMARIES))
def test_exact_score_recomputes_from_committed_predictions(stem):
    summary = SUMMARIES[stem]
    with gzip.open(DATA / f"{stem}-predictions.csv.gz") as fileobj:
        predictions = pd.read_csv(
            fileobj, usecols=["model", "scenario_id", "variable", "prediction"]
        )
    assert set(predictions["model"]) == {summary["sensitivity_model_id"]}
    assert len(predictions) == summary["sensitivity"]["n"]
    assert predictions["prediction"].notna().sum() == summary["sensitivity"]["n_parsed"]
    # Score against the same reference the board scores: excluded outputs out.
    ground_truth, _ = scored_reference_for(RUN_DIR / "reference_outputs.csv")
    accepted = sensitivity_by_variable.accepted_values(
        RUN_DIR, ground_truth, predictions
    )
    payload = read_run_payload(RUN_DIR)
    rows = payload["modelStats"]
    weights_by_group: dict[str, float] = {}
    for variable, weight in payload["globalWeights"]["household"].items():
        group = output_group_id(variable)
        weights_by_group[group] = weights_by_group.get(group, 0.0) + weight
    # The summary's three scores are the app's exact, within-1% and bounded
    # ("continuous") fields on the scored reference.
    for field, key in (
        ("exact", "exact"),
        ("within1pct", "within1pct"),
        ("continuous", "score"),
    ):
        scores, _ = canonical_filtered_scores(
            ground_truth,
            predictions,
            weights_by_group,
            set(weights_by_group),
            "all",
            field,
            accepted_values=accepted,
        )
        assert summary["sensitivity"][key] == _unrounded(
            scores[summary["sensitivity_model_id"]]
        ), field
        if field == "exact":
            rank = _would_rank(scores[summary["sensitivity_model_id"]], rows)
            assert summary["sensitivity"]["would_rank"] == rank


@pytest.mark.parametrize("stem", sorted(SUMMARIES))
def test_board_row_in_summary_matches_the_frozen_snapshot(stem):
    summary = SUMMARIES[stem]
    payload = read_run_payload(RUN_DIR)
    row = next(m for m in payload["modelStats"] if m["model"] == summary["model"])
    assert row["exact"] == summary["board"]["exact"]
    assert row["within1pct"] == summary["board"]["within1pct"]
    assert row["score"] == summary["board"]["score"]
    assert summary["delta_exact"] == summary["sensitivity"]["exact"] - row["exact"]


def _all_runs() -> list[tuple[str, str, dict]]:
    """(board model, asset stem, summary block) for the five thinking runs."""
    runs = [(summary["model"], stem, summary) for stem, summary in SUMMARIES.items()]
    for block in AUGUST["runs"].values():
        stem = next(
            name for name in block["assets"] if name.endswith("-predictions.csv.gz")
        ).removesuffix("-predictions.csv.gz")
        runs.append((block["model"], stem, block))
    return runs


# The claims the correction withdrew: as patterns that must stay out of the
# note's body (searched without regard to case), and in full as the correction
# section quotes them.
WITHDRAWN_CLAIM_PATTERNS = (
    r"does\s+not\s+populate\s+(?:the\s+)?reasoning-token\s+fields?",
    r"reports\s+(?:no|zero|0)\s+reasoning\s+tokens\s+for\s+(?:Anthropic|Claude)",
    r"every\s+Claude\s+row\s+(?:logged|logs|recorded|records)\s+(?:zero|0|no)\b",
)
WITHDRAWN_CLAIMS = (
    "does not populate reasoning-token fields for Anthropic even when thinking "
    "blocks are present",
    "litellm reports no reasoning tokens for Anthropic",
    "every Claude row logged zero reasoning tokens",
)
HAIKU_PROBE = ROOT / "tests" / "fixtures" / "anthropic_haiku55_probe_responses.json"


def _note_body_and_correction() -> tuple[str, str]:
    """The note's text outside its correction section, and that section.

    The section runs from a ``## Correction`` heading, whatever date follows
    it, to the next second-level heading or the end of the note. Whitespace is
    collapsed in both parts.
    """
    raw = DOC.read_text()
    heading = re.search(r"^## Corrections?\b.*$", raw, flags=re.MULTILINE)
    assert heading, "the note has no correction section"
    rest = raw[heading.end() :]
    following = re.search(r"^## ", rest, flags=re.MULTILINE)
    cut = following.start() if following else len(rest)
    body = raw[: heading.start()] + rest[cut:]
    return re.sub(r"\s+", " ", body), re.sub(r"\s+", " ", rest[:cut])


def test_doc_reads_the_runs_zero_reasoning_tokens_as_not_counted():
    """The note reads its runs' 0 reasoning tokens as "not counted".

    The data. Each of the note's five runs records completion tokens and 0
    reasoning tokens on every row. Claude Fable 5's rows in the board's
    predictions file record no usage, and the rows of the other 11 Claude models
    that answered before #261 record completion tokens and 0 reasoning tokens, as
    the note's introduction says. A model that answered after it has Anthropic's own
    count. The recorded Claude Haiku 5.5 probe the
    note cites holds one thinking block with empty text, where Anthropic counts
    119 of 123 output tokens as thinking
    (``tests/test_anthropic_thinking_tokens.py`` shows litellm counting 0 for
    it). The committed predictions keep no thinking blocks, so nothing here says
    what the five runs' responses returned.

    The note. Its body cites the probe and its two counts, in that order, and
    tells the reader to read a 0 as "not counted". It holds no sentence that
    matches a withdrawn claim's pattern. The correction section quotes each
    withdrawn claim in full and says that no score, rank or cost changed.
    """
    for _, stem, _ in _all_runs():
        with gzip.open(DATA / f"{stem}-predictions.csv.gz") as fileobj:
            usage = pd.read_csv(
                fileobj, usecols=["completion_tokens", "reasoning_tokens"]
            )
        assert usage["completion_tokens"].gt(0).all(), stem
        assert usage["reasoning_tokens"].eq(0).all(), stem

    with gzip.open(RUN_DIR / "predictions.csv.gz") as fileobj:
        board = pd.read_csv(
            fileobj,
            usecols=["model", "prompt_tokens", "completion_tokens", "reasoning_tokens"],
        )
    fable_5 = board[board["model"] == "claude-fable-5"].drop(columns="model")
    assert len(fable_5) > 0
    assert fable_5.isna().all().all()
    after_261 = board["model"].isin(["claude-opus-5.6", "claude-sonnet-5.6"])
    for model, rows in board[after_261].groupby("model"):
        assert rows["reasoning_tokens"].gt(0).any(), model
    other_claude = board[
        board["model"].str.startswith("claude-")
        & (board["model"] != "claude-fable-5")
        & ~after_261
    ]
    assert other_claude["model"].nunique() == 11
    assert other_claude["completion_tokens"].gt(0).all()
    assert other_claude["reasoning_tokens"].eq(0).all()

    probe = json.loads(HAIKU_PROBE.read_text())["probes"]["no_thinking_parameter"]
    response = probe["response"]
    thinking_blocks = [b for b in response["content"] if b["type"] == "thinking"]
    assert [block["thinking"] for block in thinking_blocks] == [""]
    assert response["usage"]["output_tokens"] == 123
    assert response["usage"]["output_tokens_details"] == {"thinking_tokens": 119}

    body, correction = _note_body_and_correction()
    for pattern in WITHDRAWN_CLAIM_PATTERNS:
        assert re.search(pattern, body, flags=re.IGNORECASE) is None, pattern
    for claim in WITHDRAWN_CLAIMS:
        assert claim in correction, claim
    assert HAIKU_PROBE.name in body
    assert re.search(r"\b119\b[^.]*\b123\b", body)
    assert '"not counted"' in body
    assert re.search(r"No score, rank,? or cost", correction)


def test_august_assets_match_their_pins():
    for block in AUGUST["runs"].values():
        for name, pin in block["assets"].items():
            path = DATA / name
            assert path.exists(), name
            assert path.stat().st_size == pin["bytes"], name
            assert hashlib.sha256(path.read_bytes()).hexdigest() == pin["sha256"], name


def test_august_scores_recompute_from_committed_predictions():
    reference, *_ = sensitivity_by_variable.scored_inputs(RUN_DIR)
    payload = read_run_payload(RUN_DIR)
    weights_by_group: dict[str, float] = {}
    for variable, weight in payload["globalWeights"]["household"].items():
        group = output_group_id(variable)
        weights_by_group[group] = weights_by_group.get(group, 0.0) + weight
    board_by_model = {row["model"]: row for row in payload["modelStats"]}
    for model_id, block in AUGUST["runs"].items():
        stem = next(
            name for name in block["assets"] if name.endswith("-predictions.csv.gz")
        )
        with gzip.open(DATA / stem) as fileobj:
            predictions = pd.read_csv(
                fileobj, usecols=["model", "scenario_id", "variable", "prediction"]
            )
        assert set(predictions["model"]) == {model_id}
        accepted = sensitivity_by_variable.accepted_values(
            RUN_DIR, reference, predictions
        )
        for field, key in (
            ("exact", "exact"),
            ("within1pct", "within1pct"),
            ("continuous", "score"),
        ):
            scores, _ = canonical_filtered_scores(
                reference,
                predictions,
                weights_by_group,
                set(weights_by_group),
                "all",
                field,
                accepted_values=accepted,
            )
            assert block["sensitivity"][key] == _unrounded(scores[model_id]), (
                model_id,
                field,
            )
            if field == "exact":
                rank = _would_rank(scores[model_id], payload["modelStats"])
                assert block["sensitivity"]["would_rank"] == rank
        board = board_by_model[block["model"]]
        assert board["exact"] == block["board"]["exact"]
        assert block["delta_exact"] == block["sensitivity"]["exact"] - board["exact"]


def test_by_variable_assets_recompute_on_the_scored_reference():
    """Every committed per-program asset equals the exporter's heatmap rows for
    the run against the scored reference (excluded outputs out of ``n``)."""
    reference, scenarios, readings = sensitivity_by_variable.scored_inputs(RUN_DIR)
    outputs = pd.read_csv(RUN_DIR / "reference_outputs.csv")
    excluded = load_reference_exclusions(RUN_DIR / "reference_exclusions.json")
    outputs_per_group = Counter(outputs["variable"].map(output_group_id))
    excluded_per_group = Counter(output_group_id(e["variable"]) for e in excluded)
    for _, stem, _block in _all_runs():
        with gzip.open(DATA / f"{stem}-predictions.csv.gz") as fileobj:
            predictions = pd.read_csv(
                fileobj, usecols=["model", "scenario_id", "variable", "prediction"]
            )
        expected = sensitivity_by_variable.by_variable_rates(
            predictions, reference, scenarios, readings
        )
        committed = pd.read_csv(DATA / f"{stem}-by-variable.csv.gz")
        pd.testing.assert_frame_equal(
            committed, expected, check_exact=False, atol=1e-9, check_dtype=False
        )
        # n counts the reference outputs in each program's group, less the
        # excluded ones.
        for group in ("snap", "person_medicare_eligible"):
            assert (
                committed.loc[committed["variable"] == group, "n"].item()
                == outputs_per_group[group] - excluded_per_group[group]
            )


def _doc_program_table(text: str, header: str) -> dict[str, tuple[float, float, float]]:
    start = text.index(header)
    rows = {}
    for line in text[start:].split("\n")[2:]:
        if not line.startswith("|"):
            break
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        rows[cells[0]] = (float(cells[1]), float(cells[2]), float(cells[3]))
    return rows


def test_doc_program_tables_match_the_frozen_heatmap_and_assets():
    text = DOC.read_text()
    payload = read_run_payload(RUN_DIR)
    for board_model, header, stem in (
        (
            "claude-fable-5",
            "| program | board | auto | delta |",
            "sensitivity-claude-fable-5-thinking",
        ),
        (
            "claude-fable-5.1",
            "| program | board (JSON) | auto (tool declared) | delta |",
            "sensitivity-claude-fable-5-1-thinking",
        ),
        (
            "claude-haiku-5.5",
            "| program | board (forced tool) | auto (tool declared) | delta |",
            "sensitivity-claude-haiku-5-5-thinking",
        ),
    ):
        table = _doc_program_table(text, header)
        board = {
            row["variable"]: row["exact"]
            for row in payload["heatmap"]
            if row["model"] == board_model
        }
        asset = pd.read_csv(DATA / f"{stem}-by-variable.csv.gz").set_index("variable")
        assert set(table) == set(board) == set(asset.index)
        for variable, (board_rate, auto_rate, delta) in table.items():
            assert board_rate == round(board[variable], 1), (board_model, variable)
            assert auto_rate == round(float(asset.loc[variable, "exact"]), 1), (
                board_model,
                variable,
            )
            assert delta == round(auto_rate - board_rate, 1), (board_model, variable)


def _all_output_exact(stem: str) -> float:
    """A run's exact score on all 1,984 outputs, excluded ones included. The
    answers it is scored on are the scored outputs' picks."""
    payload = read_run_payload(RUN_DIR)
    weights_by_group: dict[str, float] = {}
    for variable, weight in payload["globalWeights"]["household"].items():
        group = output_group_id(variable)
        weights_by_group[group] = weights_by_group.get(group, 0.0) + weight
    with gzip.open(DATA / f"{stem}-predictions.csv.gz") as fileobj:
        predictions = pd.read_csv(
            fileobj, usecols=["model", "scenario_id", "variable", "prediction"]
        )
    scored, _ = scored_reference_for(RUN_DIR / "reference_outputs.csv")
    scores, _ = canonical_filtered_scores(
        pd.read_csv(RUN_DIR / "reference_outputs.csv"),
        predictions,
        weights_by_group,
        set(weights_by_group),
        "all",
        "exact",
        accepted_values=sensitivity_by_variable.accepted_values(
            RUN_DIR, scored, predictions
        ),
    )
    (score,) = scores.values()
    return score


def test_doc_all_output_scores_recompute_on_the_frozen_references():
    """The doc's scores on all 1,984 outputs move with every reference
    change, excluded outputs included, so each recomputes from the committed
    predictions and the frozen references."""
    text = re.sub(r"\s+", " ", DOC.read_text())
    august = [
        f"{_all_output_exact(f'sensitivity-claude-{m}-thinking'):.1f}"
        for m in ("fable-5", "opus-5", "sonnet-5")
    ]
    assert (
        "On all 1,984 outputs the thinking runs scored "
        f"{august[0]}, {august[1]} and {august[2]}."
    ) in text
    found = re.findall(r"on all 1,984 the auto run scored ([\d.]+)\.", text)
    assert found == [
        f"{_all_output_exact(stem):.1f}"
        for stem in (
            "sensitivity-claude-fable-5-1-thinking",
            "sensitivity-claude-haiku-5-5-thinking",
        )
    ]


def _higher_deltas(text: str) -> tuple[dict[str, float], list[str]]:
    """The runs that the doc's "Among the five Claude models rerun under auto" names
    with a delta, Claude Haiku 5.5 last, and those that it says have the same."""
    (said,) = re.findall(
        r"Among the five Claude models rerun under `auto`, (.*? a higher delta than "
        r"Claude Haiku 5\.5 \([+-][\d.]+ points\)[^.]*(?:\d\.\d[^.]*)*)\.(?:\s|$)",
        re.sub(r"\s+", " ", text),
    )
    shown = re.findall(r"(Claude \w+ \d(?:\.\d)?) \(([+-][\d.]+) points\)", said)
    rest = said.rpartition(" points)")[2]
    assert ("none has a higher" in said) == (len(shown) == 1), said
    return {name: float(delta) for name, delta in shown}, re.findall(
        r"Claude \w+ \d(?:\.\d)?", rest
    )


def _check_higher_deltas(text: str, delta: dict[str, float]) -> None:
    """The names, their order and their figures are those of ``delta``, by label."""
    named, same = _higher_deltas(text)
    own = delta["Claude Haiku 5.5"]
    others = sorted(delta, key=lambda name: (-delta[name], name))
    others.remove("Claude Haiku 5.5")
    above = [name for name in others if delta[name] > own]
    assert list(named) == [*above, "Claude Haiku 5.5"]
    assert same == sorted(name for name in others if delta[name] == own)
    for name, shown in named.items():
        assert shown == pytest.approx(delta[name], abs=0.05), name
    assert all(named[name] > named["Claude Haiku 5.5"] for name in above)


def test_the_note_names_the_runs_with_a_higher_delta_than_claude_haiku_5_5():
    """From the committed summaries' deltas on the frozen board: the highest first,
    runs with the same delta in the order of their names, and a run that is level with
    Claude Haiku 5.5 as having the same."""
    delta = {run["model"]: run["delta_exact"] for run in AUGUST["runs"].values()}
    delta |= {run["model"]: run["delta_exact"] for run in SUMMARIES.values()}
    assert set(delta) == set(SENSITIVITY_ROWS.values())
    by_label = {label: delta[model] for label, model in SENSITIVITY_ROWS.items()}
    _check_higher_deltas(DOC.read_text(), by_label)


@pytest.mark.parametrize(
    ("said", "deltas"),
    [
        ("none has {H}", (1, 2, 3, 4)),
        ("only Claude Opus 5 (+6.0 points) has {H}", (1, 6, 3, 4)),
        (
            "only Claude Opus 5 (+7.0 points) and Claude Fable 5 (+6.0 points) have "
            "{H}, and Claude Fable 5.1 has the same",
            (6, 7, 3, 5),
        ),
        (
            "only Claude Opus 5 (+7.0 points), Claude Fable 5 (+6.0 points) and Claude "
            "Sonnet 5 (+6.0 points) have {H}",
            (6, 7, 6, 4),
        ),
        (
            "the other four, Claude Fable 5.1 (+9.0 points), Claude Sonnet 5 (+8.0 "
            "points), Claude Opus 5 (+7.0 points) and Claude Fable 5 (+6.0 points), "
            "have {H}",
            (6, 7, 8, 9),
        ),
    ],
)
def test_the_reading_of_that_sentence_with_no_name_up_to_four(said, deltas):
    """MOCK deltas: each sentence fits its own deltas and none of the others."""
    names = ("Claude Fable 5", "Claude Opus 5", "Claude Sonnet 5", "Claude Fable 5.1")
    delta = dict(zip(names, deltas, strict=True)) | {"Claude Haiku 5.5": 5}
    said = said.replace("{H}", "a higher delta than Claude Haiku 5.5 (+5.0 points)")
    text = (
        f"X.\nAmong the five Claude models rerun under `auto`, {said}. By program, no."
    )
    _check_higher_deltas(text, delta)
    for name in delta:
        with pytest.raises(AssertionError):
            _check_higher_deltas(text, delta | {name: 5 if delta[name] != 5 else 9})


def test_deltas_on_both_sides_of_nothing_are_shown_apart():
    """MOCK deltas of +0.01 and -0.01: +0.0 and -0.0 would be one number, and one can't
    be higher than the other."""
    names = ("Claude Fable 5", "Claude Sonnet 5", "Claude Fable 5.1")
    delta = dict.fromkeys(names, -1.0)
    delta |= {"Claude Opus 5": 0.01, "Claude Haiku 5.5": -0.01}
    text = (
        "Among the five Claude models rerun under `auto`, only Claude Opus 5 ({} "
        "points) has a higher delta than Claude Haiku 5.5 ({} points)."
    )
    _check_higher_deltas(text.format("+0.01", "-0.01"), delta)
    with pytest.raises(AssertionError):
        _check_higher_deltas(text.format("+0.0", "-0.0"), delta)


@pytest.mark.parametrize(
    "words",
    [
        "hardest",
        "stay flat",
        "noise scale",
        "most of the gain",
        "picture matches",
        "pays off",
    ],
)
def test_the_note_only_counts(words):
    """The note states its numbers and judges none of them."""
    assert words not in re.sub(r"\s+", " ", DOC.read_text()).lower()


def test_august_cost_cells_give_the_board_then_the_run():
    """Each August row's cost cell gives the board's cost a household, then
    the thinking run's: the board's from the frozen payload's
    ``costPerHousehold``, the run's from the committed predictions'
    ``total_cost_usd`` over its households. Claude Sonnet 5's cell once gave
    only the run's figure; the note's correction section says so."""
    text = DOC.read_text()
    board = {row["model"]: row for row in read_run_payload(RUN_DIR)["modelStats"]}
    runs = {block["model"]: block for block in AUGUST["runs"].values()}
    labels = {
        label: model for label, model in SENSITIVITY_ROWS.items() if model in runs
    }
    assert set(labels.values()) == set(runs)
    for label, model in labels.items():
        stem = next(
            name
            for name in runs[model]["assets"]
            if name.endswith("-predictions.csv.gz")
        )
        with gzip.open(DATA / stem) as fileobj:
            predictions = pd.read_csv(
                fileobj, usecols=["scenario_id", "total_cost_usd"]
            )
        run_cost = (
            predictions["total_cost_usd"].sum() / predictions["scenario_id"].nunique()
        )
        board_cost = board[model]["costPerHousehold"]
        row = re.search(rf"^\| {re.escape(label)} \|.*\|$", text, re.M)
        assert row, label
        cells = [cell.strip() for cell in row.group(0).strip("|").split("|")]
        assert cells[5] == f"${board_cost:.3f} → ${run_cost:.3f}", (label, cells[5])
    _, correction = _note_body_and_correction()
    assert "gave only the thinking run's $0.086 a household" in correction


def _MOCK_run(folder: Path, seed: int) -> Path:
    """MOCK: a small run with several accepted answers, as a release leaves it: the
    reference sidecar names the readings record."""
    us = write_run(folder, seed)
    record = us / "reference_readings.json"
    entries = load_reference_readings(record)
    pin = {
        "sha256": hashlib.sha256(record.read_bytes()).hexdigest(),
        "households": len(entries),
        "outputs": sum(len(entry["outputs"]) for entry in entries),
    }
    (us / "reference_outputs.csv.meta.json").write_text(
        json.dumps({"revisions": [{"accepted_readings": pin}]})
    )
    return us


def _weights_by_group(payload: dict) -> dict[str, float]:
    weights: dict[str, float] = {}
    for variable, weight in payload["globalWeights"]["household"].items():
        group = output_group_id(variable)
        weights[group] = weights.get(group, 0.0) + weight
    return weights


@pytest.mark.parametrize("seed", range(4))
def test_a_rescored_run_gets_the_board_s_own_scores(tmp_path, seed):
    """MOCK answers: rescoring a run the board also has gives the board's scores,
    for the whole run and for each output, under the accepted answers."""
    us = _MOCK_run(tmp_path, seed)
    payload = payload_for(us)
    reference, scenarios, readings = sensitivity_by_variable.scored_inputs(us)
    answers = pd.read_csv(us / "predictions.csv")
    moved = 0
    for row in payload["modelStats"]:
        own = answers[answers["model"] == row["model"]]
        accepted = sensitivity_by_variable.accepted_values(us, reference, own)
        moved += len(accepted)
        scores = rescore.run_scores(
            reference, own, _weights_by_group(payload), accepted
        )
        assert scores == pytest.approx(
            {key: row[key] for key in ("exact", "within1pct", "score")}
        )
        rates = sensitivity_by_variable.by_variable_rates(
            own, reference, scenarios, readings
        )
        board = {
            cell["variable"]: cell["exact"]
            for cell in payload["heatmap"]
            if cell["model"] == row["model"]
        }
        assert dict(zip(rates["variable"], rates["exact"], strict=True)) == (
            pytest.approx(board)
        )
    # Some answer was scored against another value than the reference, or this
    # would pass with the accepted answers left out.
    assert moved
    alone, *_ = analyzed(us)
    without = analyze_no_tools(alone, answers, scenarios=scenarios)["metrics"]
    assert without["exact"].sum() * 100 < sum(c["exact"] for c in payload["heatmap"])


def test_the_rescore_refuses_a_lost_readings_record(tmp_path):
    us = _MOCK_run(tmp_path, 0)
    (us / "reference_readings.json").unlink()
    reference, _ = scored_reference_for(us / "reference_outputs.csv")
    answers = pd.read_csv(us / "predictions.csv")
    with pytest.raises(ValueError, match="is missing, and the reference sidecar"):
        sensitivity_by_variable.scored_inputs(us)
    with pytest.raises(ValueError, match="is missing, and the reference sidecar"):
        sensitivity_by_variable.accepted_values(us, reference, answers)


def test_a_run_with_one_answer_for_each_output_is_scored_on_its_references(tmp_path):
    us = _MOCK_run(tmp_path, 0)
    (us / "reference_readings.json").unlink()
    (us / "reference_outputs.csv.meta.json").write_text(json.dumps({"revisions": []}))
    reference, _, readings = sensitivity_by_variable.scored_inputs(us)
    answers = pd.read_csv(us / "predictions.csv")
    assert readings == []
    assert sensitivity_by_variable.accepted_values(us, reference, answers) == {}


def _MOCK_sensitivity(tmp_path: Path, monkeypatch) -> tuple[Path, Path]:
    """MOCK: both scripts pointed at a small run and at five copies of one of its
    models' answers under the names the scripts look for."""
    us = _MOCK_run(tmp_path, 1)
    data = tmp_path / "data"
    data.mkdir()
    payload = json.loads(json.dumps(payload_for(us)))
    answers = pd.read_csv(us / "predictions.csv")
    answers = answers[answers["model"] == "m0"]
    board = payload["modelStats"]
    template = next(row for row in board if row["model"] == "m0")
    payload["heatmap"] = [c for c in payload["heatmap"] if c["model"] == "m0"]
    heatmap = payload["heatmap"]
    payload["modelStats"] = list(board)
    payload["heatmap"] = list(heatmap)
    summaries = {}
    for model, (stem, board_model) in sensitivity_by_variable.RUNS.items():
        payload["modelStats"].append({**template, "model": board_model})
        payload["heatmap"] += [{**cell, "model": board_model} for cell in heatmap]
        predictions = data / f"{stem}-predictions.csv.gz"
        answers.assign(model=model).to_csv(predictions, index=False)
        summaries[board_model] = {
            "model": board_model,
            "sensitivity_model_id": model,
            "board": {},
            "sensitivity": {},
            "assets": {predictions.name: rescore.pin(predictions)},
        }
    single = {
        "FABLE51": summaries.pop("claude-fable-5.1"),
        "HAIKU55": summaries.pop("claude-haiku-5.5"),
        "AUGUST": {"runs": summaries},
    }
    for name, summary in single.items():
        path = data / getattr(rescore, name).name
        path.write_text(json.dumps(summary))
        monkeypatch.setattr(rescore, name, path)
    for module in (rescore, sensitivity_by_variable):
        monkeypatch.setattr(module, "DATA", data)
        monkeypatch.setattr(module, "RUN_DIR", us)
        monkeypatch.setattr(module, "read_run_payload", lambda run_dir: payload)
    return us, data


def test_both_scripts_score_a_run_with_several_accepted_answers(tmp_path, monkeypatch):
    """MOCK: the re-runs give the board row's own answers, so each gets the board
    row's own scores, with no change between them."""
    us, data = _MOCK_sensitivity(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["sensitivity_by_variable.py"])
    sensitivity_by_variable.main()
    monkeypatch.setattr(sys, "argv", ["rescore.py", "--release", "MOCK"])
    rescore.main()
    fable, haiku, august = (
        json.loads(getattr(rescore, name).read_text())
        for name in ("FABLE51", "HAIKU55", "AUGUST")
    )
    entries = load_reference_readings(us)
    several = sum(len(entry["outputs"]) for entry in entries)
    for block in (fable, haiku, *august["runs"].values()):
        assert block["delta_exact"] == pytest.approx(0, abs=1e-9)
        for key in ("exact", "within1pct", "score"):
            assert block["sensitivity"][key] == _unrounded(block["board"][key])
    for summary in (fable, haiku, august):
        assert (
            "the one output listed in the run's reference_exclusions.json"
            in (summary["scored_against"])
        )
        assert (
            "several accepted answers for the seven outputs listed in the run's "
            "reference_readings.json" in summary["scored_against"]
        )
    assert several == 7
    rates = pd.read_csv(data / "sensitivity-claude-opus-5-thinking-by-variable.csv.gz")
    assert set(rates["model"]) == {"claude-opus-5-thinking"}


def test_a_run_ranks_by_its_whole_score(tmp_path, monkeypatch):
    """MOCK: a board row stands between the run's score and that score at three
    decimals, so a rounded score takes another place."""
    us, _ = _MOCK_sensitivity(tmp_path, monkeypatch)
    payload = sensitivity_by_variable.read_run_payload(us)
    rows = payload["modelStats"]
    (score,) = {row["exact"] for row in rows if row["model"].startswith("claude-")}
    assert abs(round(score, 3) - score) > 1e-6
    for place, row in enumerate(rows):
        row["exact"] = score + 5 + place if place % 2 else score - 5 - place
    between = {**rows[0], "model": "between", "exact": (score + round(score, 3)) / 2}
    monkeypatch.setattr(sys, "argv", ["sensitivity_by_variable.py"])
    sensitivity_by_variable.main()
    rows.append(between)
    monkeypatch.setattr(sys, "argv", ["rescore.py", "--release", "MOCK"])
    rescore.main()
    fable, haiku, august = (
        json.loads(getattr(rescore, name).read_text())
        for name in ("FABLE51", "HAIKU55", "AUGUST")
    )
    place = _would_rank(score, rows)
    assert place != _would_rank(round(score, 3), rows)
    board = {row["model"]: row["exact"] for row in rows}
    for block in (fable, haiku, *august["runs"].values()):
        run = block["sensitivity"]
        assert run["would_rank"] == place
        assert run["exact"] == _unrounded(score)
        assert block["board"]["exact"] == board[block["model"]]
        assert block["delta_exact"] == run["exact"] - board[block["model"]]


def test_neither_script_scores_against_a_payload_with_another_record(
    tmp_path, monkeypatch
):
    """MOCK: the board's rows were scored without the record the run folder has."""
    us, _ = _MOCK_sensitivity(tmp_path, monkeypatch)
    plain = dict(sensitivity_by_variable.read_run_payload(us))
    del plain["referenceReadings"], plain["readingPicks"]
    for module, argv in (
        (sensitivity_by_variable, ["x"]),
        (rescore, ["x", "--release", "MOCK"]),
    ):
        monkeypatch.setattr(module, "read_run_payload", lambda run_dir: plain)
        monkeypatch.setattr(sys, "argv", argv)
        with pytest.raises(ValueError, match="is not the record the payload was"):
            module.main()


@pytest.mark.parametrize(
    ("excluded", "scored", "several", "says"),
    [
        (0, 1984, 0, "with no output removed from scoring (1,984 scored outputs)"),
        (
            1,
            1983,
            1,
            "with the one output listed in the run's reference_exclusions.json "
            "removed from scoring as it is for every board row (1,983 scored "
            "outputs) and several accepted answers for the one output listed in the "
            "run's reference_readings.json",
        ),
        (
            51,
            1933,
            12,
            "with the fifty-one outputs listed in the run's "
            "reference_exclusions.json removed from scoring as they are for every "
            "board row (1,933 scored outputs) and several accepted answers for the "
            "12 outputs listed in the run's reference_readings.json",
        ),
    ],
)
def test_the_scored_universe_names_what_there_is(excluded, scored, several, says):
    board = (
        "the frozen 60-model board's reference outputs and household output-group "
        "weights (paper/snapshot/20260501), "
    )
    assert rescore.scored_universe(60, excluded, scored, several) == board + says
