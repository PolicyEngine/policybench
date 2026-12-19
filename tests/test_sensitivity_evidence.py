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
from pathlib import Path

import pandas as pd
import pytest

from policybench.reference_exclusions import scored_reference_for
from policybench.scorer_vectors import canonical_filtered_scores
from policybench.snapshot_payload import read_run_payload
from policybench.spec import output_group_id

ROOT = Path(__file__).resolve().parents[1]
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
        r"\*\*([\d.]+)\*\* \| \+([\d.]+) \|"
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
            rf"\*\*([\d.]+)\*\* \| \+([\d.]+) \| \**#(\d+)\** \|"
        )
        match = re.search(pattern, text, re.M)
        assert match, f"{label} sensitivity row missing from the doc"
        board_exact, board_rank, sensitivity_exact, delta, would_rank = match.groups()
        block = blocks[model]
        board = board_by_model[model]["exact"]
        assert round(board, 3) == block["board"]["exact"], label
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
    payload = read_run_payload(RUN_DIR)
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
        )
        assert round(scores[summary["sensitivity_model_id"]], 3) == round(
            summary["sensitivity"][key], 3
        ), field


@pytest.mark.parametrize("stem", sorted(SUMMARIES))
def test_board_row_in_summary_matches_the_frozen_snapshot(stem):
    summary = SUMMARIES[stem]
    payload = read_run_payload(RUN_DIR)
    row = next(m for m in payload["modelStats"] if m["model"] == summary["model"])
    assert round(row["exact"], 3) == summary["board"]["exact"]
    assert round(row["within1pct"], 3) == summary["board"]["within1pct"]
    assert round(row["score"], 3) == summary["board"]["score"]


def _scored_inputs():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    from sensitivity_by_variable import scored_inputs

    return scored_inputs(RUN_DIR)


def _by_variable_rates(predictions, reference, scenarios):
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    from sensitivity_by_variable import by_variable_rates

    return by_variable_rates(predictions, reference, scenarios)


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
    predictions file record no usage, and the other 11 Claude models' rows
    there record completion tokens and 0 reasoning tokens, as the note's
    introduction says. The recorded Claude Haiku 5.5 probe the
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
    other_claude = board[
        board["model"].str.startswith("claude-") & (board["model"] != "claude-fable-5")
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
    reference, _ = _scored_inputs()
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
            )
            assert round(scores[model_id], 3) == round(block["sensitivity"][key], 3), (
                model_id,
                field,
            )
        board = board_by_model[block["model"]]
        assert round(board["exact"], 3) == block["board"]["exact"]
        assert block["sensitivity"]["would_rank"] == _would_rank(
            block["sensitivity"]["exact"], payload["modelStats"]
        )


def test_by_variable_assets_recompute_on_the_scored_reference():
    """Every committed per-program asset equals the exporter's heatmap rows for
    the run against the scored reference (excluded outputs out of ``n``)."""
    reference, scenarios = _scored_inputs()
    for _, stem, _block in _all_runs():
        with gzip.open(DATA / f"{stem}-predictions.csv.gz") as fileobj:
            predictions = pd.read_csv(
                fileobj, usecols=["model", "scenario_id", "variable", "prediction"]
            )
        expected = _by_variable_rates(predictions, reference, scenarios)
        committed = pd.read_csv(DATA / f"{stem}-by-variable.csv.gz")
        pd.testing.assert_frame_equal(
            committed, expected, check_exact=False, atol=1e-9, check_dtype=False
        )
        # n counts the scored reference outputs in each program's group, so
        # an excluded output leaves it.
        scored_per_group = (
            reference["variable"].map(output_group_id).value_counts().to_dict()
        )
        for group in ("snap", "person_medicare_eligible"):
            assert (
                committed.loc[committed["variable"] == group, "n"].item()
                == scored_per_group[group]
            )
        assert scored_per_group["snap"] < 100  # SNAP exclusions leave n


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
    """A run's exact score on all 1,984 outputs, excluded ones included."""
    payload = read_run_payload(RUN_DIR)
    weights_by_group: dict[str, float] = {}
    for variable, weight in payload["globalWeights"]["household"].items():
        group = output_group_id(variable)
        weights_by_group[group] = weights_by_group.get(group, 0.0) + weight
    with gzip.open(DATA / f"{stem}-predictions.csv.gz") as fileobj:
        predictions = pd.read_csv(
            fileobj, usecols=["model", "scenario_id", "variable", "prediction"]
        )
    scores, _ = canonical_filtered_scores(
        pd.read_csv(RUN_DIR / "reference_outputs.csv"),
        predictions,
        weights_by_group,
        set(weights_by_group),
        "all",
        "exact",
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


def test_only_claude_sonnet_5_gains_more_than_claude_haiku_5_5():
    """The doc's "Among the Claude rows only Claude Sonnet 5 and Claude Fable 5
    gain more under auto", from the committed summaries' gains on the frozen
    board."""
    gains = {run["model"]: run["delta_exact"] for run in AUGUST["runs"].values()}
    gains[SUMMARY["model"]] = SUMMARY["delta_exact"]
    above = sorted(m for m, gain in gains.items() if gain > HAIKU["delta_exact"])
    assert above == ["claude-fable-5", "claude-sonnet-5"]
    doc = re.sub(
        r"\s+", " ", (ROOT / "sensitivity/claude-thinking-2026-08.md").read_text()
    )
    assert (
        "Among the Claude rows only Claude Sonnet 5 and Claude Fable 5 "
        "gain more under `auto`" in doc
    )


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
