"""The published request-shape disclosures must match the frozen serving config.

The site copy and the sensitivity doc describe how models were served. The
frozen ``model_serving_config.json`` is the machine-readable record of the
same facts, so the prose is checked against it rather than trusted.
"""

import csv
import json
import os
import re
import shutil
import subprocess
from collections import Counter
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench.paper_results import count_word, r, run_readings
from policybench.snapshot_payload import read_run_payload

ROOT = Path(__file__).resolve().parents[1]
SERVING_CONFIG = ROOT / "paper" / "snapshot" / "20260501" / "model_serving_config.json"
METHODOLOGY = ROOT / "app" / "src" / "components" / "Methodology.tsx"
VERSIONS = ROOT / "app" / "src" / "data.versions.json"
LEADERBOARD = ROOT / "app" / "src" / "components" / "ModelLeaderboard.tsx"
SENSITIVITY_DOC = ROOT / "sensitivity" / "claude-thinking-2026-08.md"
BENCHMARK_CARD = ROOT / "docs" / "benchmark_card.md"
PAPER_GUIDE = ROOT / "docs" / "paper.md"
AUDIT_GUIDE = ROOT / "docs" / "audit.md"
MODEL_PAGE = ROOT / "app" / "src" / "app" / "model" / "[id]" / "page.tsx"
EXPAND_PAGE = ROOT / "app" / "src" / "app" / "expand" / "page.tsx"
PAPER_PAGE = ROOT / "app" / "src" / "app" / "paper" / "page.tsx"
SNAPSHOT_MANIFEST = ROOT / "paper" / "snapshot" / "20260501" / "manifest.json"
SCENARIO_EXPLORER = ROOT / "app" / "src" / "components" / "ScenarioExplorer.tsx"
PAPER = ROOT / "paper" / "index.qmd"
PAPER_HTML = ROOT / "app" / "public" / "paper" / "web" / "index.html"
PAPER_PDF = ROOT / "app" / "public" / "paper" / "policybench.pdf"
AUDIT_UNIVERSE = ROOT / "app" / "src" / "lib" / "auditUniverse.ts"
RUN_DIR = (
    ROOT
    / "paper/snapshot/20260501/runs"
    / "us_full_run_20260612_policyengine_4_16_1_populace"
)

NUMBER_WORDS = {
    1: "one",
    2: "two",
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
    10: "ten",
    11: "eleven",
    12: "twelve",
}

FALSE_CLAIMS = (
    "identical forced-tool request",
    "identical prompt for every model",
    "one structured response per household",
    "identical request this board holds every",
    "holds every model to the identical request",
    "still-identical request shape",
    "Every model uses its provider's structured-output transport",
)

PAPER_FALSE_CLAIM_PATTERNS = (
    # No board model logged submission times: GPT-5.5's batch rows log none,
    # and the sub-second medians are cache replays of synchronous calls.
    # Claude Fable 5 ran synchronously, and its usage was recorded per call
    # (docs/latency_replay_audit.md).
    r"batch\s+or\s+asynchronous\s+dispatch",
    r"reflect\s+submission\s+rather\s+than\s+generation",
    r"recorded\s+at\s+the\s+run\s+level",
    r"Anthropic\s+batch\s+adapter",
    r"not\s+measured\s+per\s+call",
    # The harness restarts its timer on each retry and times only the attempt
    # that succeeded; a replayed row's cost is recomputed when it is written.
    r"spans\s+any\s+provider-side\s+retry",
    r"keeps\s+the\s+cost\s+recorded\s+when\s+it\s+was\s+generated",
    # Exclusion covers what the audits found, not every defect or unstated
    # input: an output a fix or reading not run on the reference engine would
    # move can still be scored (the paper's limitations say so).
    r"every\s+output\s+whose\s+reference\s+rests\s+on",
    r"every\s+output\s+whose\s+reference\s+depends\s+on",
    r"re-ran\s+five",
    r"single\s+structured\s+response",
    r"one\s+response\s+per\s+household",
    r"one\s+structured\s+response",
    r"identical\s+request",
    r"identical\s+forced-tool\s+request",
    r"(?<!not\s)identical\s+across\s+models",
    r"every\s+wrong\s+(?:cell|model-output\s+row)",
    r"all\s+[^.]{0,100}rows\s+receiving\s+less\s+than\s+full\s+score",
    r"exhaustive\s+(?:annotation\s+coverage\s+for|over)\s+"
    r"(?:the\s+)?(?:scored[- ]?)?misses",
    r"scored-miss\s+audit\s+is\s+exhaustive",
)

AUDIT_FALSE_CLAIM_PATTERNS = (
    *PAPER_FALSE_CLAIM_PATTERNS[-4:],
    r"every\s+miss\s+(?:gets|is)\s+(?:a\s+)?diagnos",
)


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _assert_no_false_paper_claims(path: Path, text: str) -> None:
    normalized = re.sub(r"\s+", " ", text)
    for pattern in PAPER_FALSE_CLAIM_PATTERNS:
        assert re.search(pattern, normalized, re.IGNORECASE) is None, (
            f"{path} still matches {pattern!r}"
        )


def _pdf_text() -> str:
    pdftotext = shutil.which("pdftotext")
    if pdftotext is None and os.environ.get("GITHUB_ACTIONS") == "true":
        pytest.fail("pdftotext is missing; the CI test job installs poppler-utils")
    if pdftotext is not None:
        result = subprocess.run(
            [pdftotext, str(PAPER_PDF), "-"],
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout

    pypdf = pytest.importorskip("pypdf")
    reader = pypdf.PdfReader(PAPER_PDF)
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _pdf_running_text() -> str:
    """The PDF's text with the page-number lines at page breaks removed, so a
    sentence that crosses a page reads as one sentence."""
    pages = _pdf_text().split("\f")
    kept = []
    for page in pages:
        lines = page.splitlines()
        while lines and (not lines[-1].strip() or lines[-1].strip().isdigit()):
            lines.pop()
        while lines and (not lines[0].strip() or lines[0].strip().isdigit()):
            lines.pop(0)
        kept.append("\n".join(lines))
    return "\n".join(kept)


def _serving_rows() -> list[dict]:
    payload = json.loads(SERVING_CONFIG.read_text())
    rows = payload if isinstance(payload, list) else payload.get("models", payload)
    if isinstance(rows, dict):
        rows = [dict(model=key, **value) for key, value in rows.items()]
    return rows


def _audit_counts_from_frozen_files() -> dict[str, int]:
    manifest = json.loads(SNAPSHOT_MANIFEST.read_text())
    run_label = manifest["source_run_labels"]["us"]
    run_dir = ROOT / manifest["source_run_artifacts"][run_label]["path"]
    dashboard = read_run_payload(run_dir)
    annotation_dir = ROOT / manifest["audit_annotation_artifacts"]["path"]
    with (annotation_dir / "us_audit_row_annotations.csv").open(newline="") as file:
        annotations = list(csv.DictReader(file))

    def key(model: str, scenario_id: str, variable: str) -> tuple[str, str, str]:
        return model, scenario_id, variable

    annotated = {
        key(row["model"], row["scenario_id"], row["variable"]) for row in annotations
    }
    prediction_rows = [
        (key(model, scenario_id, variable), row)
        for scenario_id, variable_map in dashboard["scenarioPredictions"].items()
        for variable, model_map in variable_map.items()
        for model, row in model_map.items()
    ]
    # Outputs excluded from scoring (scored=false) are annotated as description
    # only; the audit universe is the scored rows.
    excluded_outputs = {
        (scenario_id, variable)
        for (_, scenario_id, variable), row in prediction_rows
        if row.get("scored") is False
    }
    prediction_rows = [
        (row_key, row)
        for row_key, row in prediction_rows
        if (row_key[1], row_key[2]) not in excluded_outputs
    ]
    annotated = {
        row_key
        for row_key in annotated
        if (row_key[1], row_key[2]) not in excluded_outputs
    }
    legacy_threshold = {
        row_key for row_key, row in prediction_rows if row["thresholdScore"] < 100
    }
    exact_misses = {row_key for row_key, row in prediction_rows if row["exact"] < 100}
    below_full_bounded_score = {
        row_key for row_key, row in prediction_rows if row["boundedScore"] < 100
    }

    assert annotated == legacy_threshold
    return {
        "annotated": len(annotated),
        "exact_misses": len(exact_misses),
        "annotated_exact_misses": len(annotated & exact_misses),
        "annotated_exact_hits": len(annotated - exact_misses),
        "unannotated_below_full_bounded_score": len(
            below_full_bounded_score - annotated
        ),
    }


def test_methodology_states_the_chunked_count_from_the_serving_config():
    """The chunked-row count comes from the app's copy of the frozen serving
    configuration and the model total from the board payload; the app tests
    (app/tests/boardScope.test.ts) render the sentence against both."""
    text = re.sub(r"\s+", " ", METHODOLOGY.read_text())
    assert "chunkedServingModels().length" in text
    assert "of the ${noToolsModels.length} models" in text
    assert re.search(r"\b[A-Z][a-z]+ of the \d+ models", text) is None
    assert "because the provider rejects a forced tool call" in text
    leaderboard = re.sub(r"\s+", " ", LEADERBOARD.read_text())
    assert "jsonContractClaudeModels()" in leaderboard
    assert "Claude Sonnet 5.5 reject" not in leaderboard


def _engine_upgrades() -> list[dict]:
    """The frozen reference sidecar's engine moves, oldest first."""
    sidecar = json.loads((RUN_DIR / "reference_outputs.csv.meta.json").read_text())
    return [x for x in sidecar["revisions"] if x["kind"] == "engine_upgrade"]


def _exclusions() -> list[dict]:
    path = RUN_DIR / "reference_exclusions.json"
    return json.loads(path.read_text())["exclusions"]


def _version(engine: str) -> str:
    return engine.removeprefix("policyengine-us ")


def test_the_app_reads_the_engines_from_the_board_it_shows():
    """The site names the engine behind the references and the engines behind the
    excluded values. Both come from the payload, so an archived board states its own
    and a new release has no number to type. The app tests render the sentences."""
    text = re.sub(r"\s+", " ", METHODOLOGY.read_text())
    assert "benchData.policyengineBundles?.[country]?.model_version" in text
    assert re.search(
        r"excludedOutputEngineSentence\( ?benchData\.referenceExclusions\b", text
    )
    library = ROOT / "app/src/lib"
    for path in (METHODOLOGY, library / "referenceEngine.ts"):
        code = re.sub(r"/\*.*?\*/", "", path.read_text(), flags=re.S)
        code = re.sub(r"(?m)^\s*//.*$", "", code)
        assert re.findall(r"\d+\.\d+\.\d+", code) == [], path.name
        assert "RECHECK" not in code, path.name


def test_serving_config_has_both_transports():
    rows = _serving_rows()
    contracts = {row["answer_contract"] for row in rows}
    assert contracts == {"tool", "json"}, contracts
    json_models = sorted(
        row["model"] for row in rows if row["answer_contract"] == "json"
    )
    assert "claude-fable-5.1" in json_models
    assert "claude-opus-5.5" in json_models


def test_current_board_copy_makes_no_identical_request_claim():
    for path in (
        METHODOLOGY,
        VERSIONS,
        LEADERBOARD,
        SENSITIVITY_DOC,
        BENCHMARK_CARD,
        MODEL_PAGE,
        EXPAND_PAGE,
        PAPER,
    ):
        text = re.sub(r"\s+", " ", path.read_text())
        for claim in FALSE_CLAIMS:
            assert claim not in text, f"{path.name} still says {claim!r}"


def test_audit_disclosures_use_the_frozen_legacy_threshold_universe():
    counts = _audit_counts_from_frozen_files()
    # The paper's own counts, which paper_results takes from the same frozen files. The
    # app's summarizeAuditUniverse counts them from the payload a third time
    # (app/tests/auditUniverse.test.ts).
    assert counts == {
        "annotated": r.audit_annotated_row_count,
        "exact_misses": r.exact_match_miss_count,
        "annotated_exact_misses": r.annotated_exact_miss_count,
        "annotated_exact_hits": r.annotated_exact_hit_count,
        "unannotated_below_full_bounded_score": (
            r.unannotated_below_full_bounded_score_count
        ),
    }
    assert min(counts.values()) > 0

    for path in (
        PAPER,
        BENCHMARK_CARD,
        PAPER_GUIDE,
        AUDIT_GUIDE,
        METHODOLOGY,
        MODEL_PAGE,
        EXPAND_PAGE,
    ):
        normalized = re.sub(r"\s+", " ", path.read_text())
        for pattern in AUDIT_FALSE_CLAIM_PATTERNS:
            assert re.search(pattern, normalized, re.IGNORECASE) is None, (
                f"{path} still matches {pattern!r}"
            )

    for path in (BENCHMARK_CARD, PAPER_GUIDE):
        text = re.sub(r"\s+", " ", path.read_text())
        for name, count in counts.items():
            ways = {f"{count:,}", count_word(count)}
            if name == "annotated_exact_hits":
                ways = {f"{way} exact hits" for way in ways}
            assert any(way in text for way in ways), (path, name, count)
        assert re.search(r"legacy threshold score is below 1", text, re.IGNORECASE)

    paper = PAPER.read_text()
    for accessor in (
        "audit_annotated_row_count_fmt",
        "audit_selection_rule",
        "exact_match_miss_count_fmt",
        "annotated_exact_miss_count_fmt",
        "annotated_exact_hit_count_fmt",
        "unannotated_below_full_bounded_score_count_fmt",
    ):
        assert f"r.{accessor}" in paper

    helper = AUDIT_UNIVERSE.read_text()
    assert "rows whose legacy threshold score is below 1" in helper
    for path in (METHODOLOGY, MODEL_PAGE):
        text = path.read_text()
        assert "summarizeAuditUniverse" in text
        assert "annotatedRowCount" in text
        assert "annotatedExactMissCount" in text
        assert "exactMissCount" in text
        assert "annotatedExactHitCount" in text
        assert "unannotatedBelowFullBoundedScoreCount" in text


def test_expand_page_has_no_literal_model_roster_count():
    text = EXPAND_PAGE.read_text()
    assert (
        re.search(
            r"\b\d+\s+(?:frontier|board)\s+models?\b",
            text,
            re.IGNORECASE,
        )
        is None
    )


def test_expand_page_does_not_describe_the_mixed_headline_as_amount_only():
    normalized = re.sub(r"\s+", " ", EXPAND_PAGE.read_text()).lower()
    assert "of amounts within $1" not in normalized
    assert "every miss diagnosed" not in normalized
    assert "every miss gets a diagnosed failure mode" not in normalized


def test_public_scoring_copy_names_the_headline_metric():
    manifest = json.loads(SNAPSHOT_MANIFEST.read_text())
    expected_metric = "household-impact-weighted exact-match rate"
    surfaces = {
        PAPER_PAGE: PAPER_PAGE.read_text(),
        SNAPSHOT_MANIFEST: manifest["description"],
        MODEL_PAGE: MODEL_PAGE.read_text(),
        METHODOLOGY: METHODOLOGY.read_text(),
    }

    assert expected_metric in surfaces[PAPER_PAGE]
    assert expected_metric in surfaces[SNAPSHOT_MANIFEST]
    for path, text in surfaces.items():
        normalized = re.sub(r"\s+", " ", text)
        for sentence in re.split(r"(?<=[.!?])\s+", normalized):
            if "household-equal" not in sentence.lower():
                continue
            assert "legacy" in sentence.lower(), path
            assert "secondary metric" in sentence.lower(), path


def test_paper_checklist_names_existing_manifest_keys():
    manifest = json.loads(SNAPSHOT_MANIFEST.read_text())
    checklist_keys = (
        "source_run_artifacts",
        "committed_snapshot_artifacts",
        "published_dashboard_artifact",
        "live_dashboard_artifact",
        "rendered_paper_artifacts",
        "reference_output_refresh",
        "household_dataset",
        "population_weight_artifact",
        "audit_annotation_artifacts",
        "reproducibility_notes",
    )
    guide = PAPER_GUIDE.read_text()

    for key in checklist_keys:
        assert f"`{key}`" in guide
        assert key in manifest


SENSITIVITY_NOTE = ROOT / "sensitivity" / "claude-thinking-2026-08.md"
FORCED_TOOL_OVERCLAIMS = (
    r"whose\s+provider\s+accepts\s+a\s+forced\s+tool",
    r"wherever\s+the\s+provider\s+accepts\s+one",
    r"every\s+model\s+whose\s+provider\s+accepts",
)


@pytest.mark.parametrize("path", [LEADERBOARD, SENSITIVITY_NOTE])
def test_forced_tool_claims_are_qualified_by_contract(path):
    """Forcing applies to rows on the tool contract, not to every provider that
    accepts a forced tool: the older Gemini rows take JSON from their family
    default, and some cards select JSON without recording a rejection."""
    text = re.sub(r"\s+", " ", path.read_text())
    for pattern in FORCED_TOOL_OVERCLAIMS:
        assert re.search(pattern, text, re.IGNORECASE) is None, (
            f"{path.name} still matches {pattern!r}"
        )
    assert (
        re.search(r"(selects? (the tool contract|JSON)|on the tool contract)", text)
        is not None
    ), path.name


def last_release_sentence(several: set[tuple[str, str]]) -> str:
    """How many outputs the last release scored and how many of them accept several
    answers now, both by that release's own files at its commit. This release's scored
    outputs less the returned ones would leave out each one that it drops."""
    facts = json.loads((ROOT / "docs/claude56/release.json").read_text())

    def blob(name: str) -> str:
        path = f"{facts['base_commit']}:{RUN_DIR.relative_to(ROOT)}/{name}"
        done = subprocess.run(
            ["git", "-C", str(ROOT), "show", path], capture_output=True
        )
        assert done.returncode == 0, f"fetch full history: {done.stderr.decode()}"
        return done.stdout.decode()

    def keys(rows) -> set[tuple[str, str]]:
        return {(row["scenario_id"], row["variable"]) for row in rows}

    scored = keys(csv.DictReader(blob("reference_outputs.csv").splitlines()))
    scored -= keys(json.loads(blob("reference_exclusions.json"))["exclusions"])
    return (
        f"Of the {len(scored):,} outputs that the last release scored, "
        f"{len(several & scored)} accept several answers now."
    )


def test_the_last_releases_total_is_its_own():
    """1,984 outputs, less the 143 that it left out, whatever this release drops."""
    assert last_release_sentence(set()) == (
        "Of the 1,841 outputs that the last release scored, 0 accept several answers "
        "now."
    )


def test_benchmark_card_snapshot_scope_matches_scenario_metadata():
    manifest = json.loads(SNAPSHOT_MANIFEST.read_text())
    run_label = manifest["source_run_labels"]["us"]
    run_dir = ROOT / manifest["source_run_artifacts"][run_label]["path"]
    scenario_metadata = json.loads((run_dir / "scenarios.csv.meta.json").read_text())
    text = re.sub(r"\s+", " ", BENCHMARK_CARD.read_text())
    expected = (
        f"current {manifest['snapshot_date']} snapshot scores "
        f"{scenario_metadata['num_scenarios']} public households whose scenario "
        "manifest was generated on "
        f"{scenario_metadata['generated_at_utc'][:10]} from a "
        f"{scenario_metadata['requested_num_scenarios']}-household request split "
        f"with seed {scenario_metadata['split_seed']}."
    )

    assert scenario_metadata["split"] == "public"
    assert expected in text


def test_scenario_explorer_retires_exact_every_model_prompt_claims():
    text = SCENARIO_EXPLORER.read_text()
    retired_patterns = (
        r"sent\s+to\s+(?:every|each|all)\s+models?",
        r"exact\s+(?:request\s+)?prompt",
        r"prompt\s+(?:that|which)?\s*(?:was\s+)?sent\s+to\s+"
        r"(?:every|each|all)\s+models?",
    )
    for pattern in retired_patterns:
        assert re.search(pattern, text, re.IGNORECASE) is None, pattern


def test_sensitivity_doc_names_the_subset_count_from_the_serving_config():
    rows = _serving_rows()
    chunked = [row for row in rows if row["request_shape"] != "whole scenario"]
    text = re.sub(r"\s+", " ", SENSITIVITY_DOC.read_text())
    phrase = (
        f"{NUMBER_WORDS[len(chunked)].capitalize()} models answer in one- or "
        "three-output subsets"
    )
    assert phrase in text, phrase


def test_paper_serving_table_publishes_the_transport_per_model():
    """The paper's serving table is what the copy points to as the per-model
    transport record, so it must carry the answer contract, not only request
    shape and reasoning setup."""
    text = PAPER.read_text()
    assert '"Transport": (' in text
    assert 'serving["answer_contract"]' in text
    rows = _serving_rows()
    assert {row["tool_choice"] for row in rows} == {"forced", None}
    for row in rows:
        assert (row["answer_contract"] == "tool") == (row["tool_choice"] == "forced")


def test_json_transport_copy_names_both_reasons():
    """JSON rows exist for two reasons -- a provider that rejects a forced
    tool, and a model card or its family default that selects JSON -- and the
    copy must not attribute all of them to provider capability, nor attribute
    the DeepSeek rows to a family choice: DeepSeek V4.1 Flash's card records
    the rejection (and says the same of the V4 rows), and the family default
    now reaches only the older Gemini rows."""
    for path in (METHODOLOGY, BENCHMARK_CARD, SENSITIVITY_NOTE):
        text = re.sub(r"\s+", " ", path.read_text())
        assert "rejects a forced tool" in text, path.name
        assert "selects JSON" in text, path.name
        assert re.search(r"Gemini and DeepSeek", text) is None, path.name
        assert re.search(r"DeepSeek[^.]{0,40}famil", text) is None, path.name


def test_paper_source_and_rendered_html_make_no_false_request_claims():
    _assert_no_false_paper_claims(PAPER, PAPER.read_text())
    parser = _VisibleTextParser()
    parser.feed(PAPER_HTML.read_text())
    _assert_no_false_paper_claims(PAPER_HTML, " ".join(parser.parts))


def test_rendered_pdf_makes_no_false_request_claims():
    _assert_no_false_paper_claims(PAPER_PDF, _pdf_text())


def _assert_rendered_audit_scope(text: str) -> None:
    counts = _audit_counts_from_frozen_files()
    normalized = _straight_quotes(re.sub(r"\s+", " ", text))
    assert (
        f"{counts['annotated']:,} rows whose legacy threshold score is below 1"
        in normalized
    )
    assert (
        f"{counts['annotated_exact_misses']:,} of the snapshot's "
        f"{counts['exact_misses']:,} exact-match misses" in normalized
    )
    assert f"{counts['annotated_exact_hits']:,} exact hits" in normalized
    assert (
        f"{counts['unannotated_below_full_bounded_score']:,} additional rows "
        "with bounded score below 100" in normalized
    )


def test_rendered_html_reports_the_audit_universe():
    parser = _VisibleTextParser()
    parser.feed(PAPER_HTML.read_text())
    _assert_rendered_audit_scope(" ".join(parser.parts))


def test_rendered_pdf_reports_the_audit_universe():
    _assert_rendered_audit_scope(_pdf_text())


def _straight_quotes(text: str) -> str:
    """Pandoc renders apostrophes as U+2019; compare against the source form."""
    return text.replace("\u2019", "'").replace("\u2018", "'")


def _hyphen_insensitive(text: str) -> str:
    """LaTeX breaks lines at hyphens and text extraction can drop them."""
    return text.replace("-", "")


def _serving_evidence_sentence() -> str:
    return r.serving_evidence_caption


def test_rendered_html_reports_serving_evidence_summary():
    parser = _VisibleTextParser()
    parser.feed(PAPER_HTML.read_text())
    html_text = _straight_quotes(re.sub(r"\s+", " ", " ".join(parser.parts)))
    assert _serving_evidence_sentence() in html_text


def test_rendered_pdf_reports_serving_evidence_summary():
    pdf_text = _straight_quotes(re.sub(r"\s+", " ", _pdf_text()))
    assert _hyphen_insensitive(_serving_evidence_sentence()) in _hyphen_insensitive(
        pdf_text
    )


# The cost-and-latency sentence and table print dollar amounts. Quarto once
# printed an inline string's repr there (a literal "\\$0.002") and the raw
# DataFrame table kept the Markdown escape ("\$0.034") and its index column.
COST_SENTENCE = re.compile(
    r"Per-household cost spans \$\d+\.\d{3} \([^)]+\) to \$\d+\.\d{3} \([^)]+\)"
)


def _cost_latency_table_cells(html: str) -> list[list[str]]:
    start = html.index('id="tbl-us-cost-latency"')
    table = html[start : html.index("</table>", start)]
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S)
    return [
        [
            re.sub(r"<[^>]+>", "", cell).strip()
            for cell in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)
        ]
        for row in rows
    ]


def test_rendered_html_prints_dollar_amounts_without_escapes():
    html = PAPER_HTML.read_text()
    parser = _VisibleTextParser()
    parser.feed(html)
    text = re.sub(r"\s+", " ", " ".join(parser.parts))
    assert "\\$" not in text
    assert COST_SENTENCE.search(text), "cost sentence missing or escaped"
    header, *rows = _cost_latency_table_cells(html)
    # md_table puts a zero-width space after each slash as a line break point.
    assert [cell.replace("\u200b", "") for cell in header] == [
        "Model",
        "Exact (%)",
        "Cost / household",
        "Latency (median)",
    ]
    assert len(rows) == r.n_models
    for row in rows:
        assert not row[0].isdigit(), row  # no DataFrame index column
        assert re.fullmatch(r"\$\d+\.\d{3}|—", row[2]), row


def test_rendered_pdf_prints_dollar_amounts_without_escapes():
    text = re.sub(r"\s+", " ", _pdf_text())
    assert "\\$" not in text
    assert COST_SENTENCE.search(text), "cost sentence missing or escaped"


def _paper_engine_times() -> tuple[str, str]:
    """The paper's engine sentences for the current references, as the timing
    record of the move to the current engine dates them. Earlier moves' times
    stay in their audit records."""
    from policybench.paper_results import uploaded_phrase

    timing = json.loads(OCTOBER_TIMING.read_text())
    engine = r.policyengine_us_version
    assert timing["reference_sweep"]["engine"] == engine
    began = timing["reference_sweep"]["first_output_at_utc"][:10]
    uploaded = uploaded_phrase(timing["pypi"]["wheel_uploaded_at_utc"][engine], began)
    return (
        f"policyengine-us {engine} was the newest release when PolicyBench began "
        f"sweeping the references on {began} ({uploaded}).",
        _publication_check_sentence(timing, engine),
    )


# The HTML and PDF halves of each paper claim are separate tests: the HTML is
# checked everywhere, and only the PDF half skips where neither pdftotext nor
# pypdf is available. CI installs pdftotext, and fails these tests without it.


def _html_text() -> str:
    parser = _VisibleTextParser()
    parser.feed(PAPER_HTML.read_text())
    return _straight_quotes(re.sub(r"\s+", " ", " ".join(parser.parts)))


def test_paper_abstract_scopes_the_exclusions_to_what_the_audits_found():
    """The rendered abstract states the current exclusion record. The sentence's own
    words, at no exclusion, one and many, are tested in test_paper_results.py."""
    # The three groups the sentence can name are the whole record.
    assert r.excluded_output_count == (
        r.engine_defect_present_count
        + r.unstated_input_exclusion_total
        + r.later_law_exclusion_count
    )
    assert r.abstract_exclusion_sentence in _html_text()


def test_rendered_pdf_abstract_scopes_the_exclusions_to_what_the_audits_found():
    text = _straight_quotes(re.sub(r"\s+", " ", _pdf_running_text()))
    assert r.abstract_exclusion_sentence in text


def test_pdf_running_text_joins_a_sentence_across_a_page_break(monkeypatch):
    import sys

    module = sys.modules[__name__]
    monkeypatch.setattr(
        module, "_pdf_text", lambda: "the 28 outputs whose\n\n2\n\f3\nreferences rest"
    )
    assert (
        re.sub(r"\s+", " ", _pdf_running_text())
        == "the 28 outputs whose references rest"
    )


def test_paper_takes_its_engine_times_from_the_timing_record():
    """The paper renders the current engine's clock times from its move's
    sweep_timing.json through paper_results; its source hard-codes none, and
    it states no earlier move's times, which would describe engines the
    references have left."""
    source = PAPER.read_text()
    assert re.search(r"\d\d:\d\d UTC", source) is None
    assert "r.engine_upgrade_publication_sentence" in source
    for stale in (
        "r.reference_engine_uploaded_utc",
        "r.publication_check_pypi_read_utc",
        "r.publication_check_policyengine_us_version",
        "r10.engine_upgrade_timing_sentence",
        "r12.engine_upgrade_timing_sentence",
    ):
        assert stale not in source, stale
    text = _html_text()
    for sentence in _paper_engine_times():
        assert sentence in text, sentence


def _across_page_breaks(sentence: str) -> re.Pattern:
    """The sentence as extracted PDF text can carry it: a page break may put
    the page number between any two of its words, and a line that ends at a
    hyphen between two digits (inside a date) loses that hyphen, because
    pdftotext joins the halves as it does a hyphenated word."""
    words = [
        re.sub(r"(\d)\\-(?=\d)", r"\1\\-?", re.escape(word))
        for word in sentence.split()
    ]
    return re.compile(r" (?:\d{1,3} )?".join(words))


def test_across_page_breaks_tolerates_only_a_page_number():
    pattern = _across_page_breaks("checked PyPI on 2026-10-28 at 04:44 UTC")
    assert pattern.search("checked PyPI on 2026-10-28 26 at 04:44 UTC")
    assert pattern.search("checked PyPI on 2026-10-28 at 04:44 UTC")
    assert not pattern.search("checked PyPI on 2026-10-28 at 04:45 UTC")
    assert not pattern.search("checked PyPI on 2026-10-29 at 04:44 UTC")
    assert not pattern.search("checked PyPI on 2026-10-28 later at 04:44 UTC")


def test_across_page_breaks_tolerates_a_date_broken_at_a_line_end():
    pattern = _across_page_breaks("checked PyPI on 2026-10-28 at 04:44 UTC")
    assert pattern.search("checked PyPI on 202610-28 at 04:44 UTC")
    assert pattern.search("checked PyPI on 2026-1028 at 04:44 UTC")
    assert not pattern.search("checked PyPI on 202610-29 at 04:44 UTC")
    assert not pattern.search("checked PyPI on 2026 10-28 at 04:44 UTC")
    assert not _across_page_breaks("policyengine-us 2.60.0").search(
        "policyengineus 2.60.0"
    )


def test_rendered_pdf_takes_its_engine_times_from_the_timing_record():
    text = _straight_quotes(re.sub(r"\s+", " ", _pdf_text()))
    for sentence in _paper_engine_times():
        assert _across_page_breaks(sentence).search(text), sentence


def test_rendered_html_calls_the_upgrade_fixes_fixed_not_restored():
    """Round-2 final review nits: each October move's upgrades-table row
    renders its split from restored_split_clause, and the sentence naming the
    upstream fixes, in the table and in the move's paragraph, calls the outputs
    "fixed" when some were ruled on 2026-10-06 while still scored and never
    left scoring (the October 10 move), and "restored" when every one returns
    to scoring (the October 13 move)."""
    text = _html_text()
    for version, kind in (("2.38.6", "fixed"), ("2.41.0", "restored")):
        view = r.upgrade_view(version)
        assert (view.engine_upgrade_restored_ruled_count > 0) == (kind == "fixed")
        assert view.engine_upgrade_restored_split_clause in text
        sentence = view.engine_upgrade_restored_sentence
        assert sentence.startswith(f"The {kind} outputs take the upstream fixes for ")
        assert text.count(sentence) == 2, version
    assert r.upgrade_view("2.239.12").engine_upgrade_restored_split_clause in text
    assert r.engine_upgrade_restored_split_clause in text
    assert text.count("fixed outputs take the upstream fixes for") == 2
    assert text.count("restored outputs take the upstream fixes for") == 2


def test_rendered_pdf_calls_the_upgrade_fixes_fixed_not_restored():
    text = _straight_quotes(re.sub(r"\s+", " ", _pdf_running_text()))
    assert text.count("fixed outputs take the upstream fixes for") == 2
    assert text.count("restored outputs take the upstream fixes for") == 2


def _engine_groups(exclusions) -> list[tuple[str, int]]:
    """Excluded outputs by the engine version of their value, oldest first."""
    by_engine = Counter(
        e["engine_version"].removeprefix("policyengine-us ") for e in exclusions
    )
    return sorted(
        by_engine.items(), key=lambda item: tuple(int(p) for p in item[0].split("."))
    )


# How the abstract names the engine, where it gives every reference or most of them.
REFERENCES_FROM = r"reference outputs(?: from|, most of them computed with)"


def test_the_paper_states_the_engine_behind_the_references():
    """The abstract and the snapshot table name the engine of the last move the
    frozen sidecar records, and no other."""
    engine = _version(_engine_upgrades()[-1]["engine_version"])
    text = _html_text()
    for words in (REFERENCES_FROM, "Reference engine"):
        stated = re.findall(rf"{words} policyengine-us ([\d.]*\d)", text)
        assert stated and set(stated) == {engine}, words


def test_the_rendered_pdf_states_the_engine_behind_the_references():
    engine = _version(_engine_upgrades()[-1]["engine_version"])
    text = _straight_quotes(re.sub(r"\s+", " ", _pdf_running_text()))
    stated = re.findall(rf"{REFERENCES_FROM} policyengine-us ([\d.]*\d)", text)
    assert stated and set(stated) == {engine}


def test_every_excluded_value_comes_from_an_engine_the_references_ran_on():
    """This holds where nothing is excluded, too."""
    upgrades = _engine_upgrades()
    lineage = {
        _version(upgrade[name])
        for upgrade in upgrades
        for name in ("engine_version", "previous_engine_version")
    }
    for before, after in zip(upgrades, upgrades[1:]):
        assert after["previous_engine_version"] == before["engine_version"]
    assert {version for version, _ in _engine_groups(_exclusions())} <= lineage


def _version_line(several: int, dropped: int, models: int) -> str:
    """The version list's line for a board, from its counts."""
    rule = "One right answer per question"
    if several:
        noun = "question" if several == 1 else "questions"
        rule = f"More than one answer can be right for {count_word(several)} {noun}"
    if dropped:
        noun = "answer" if dropped == 1 else "answers"
        rule += f", with {count_word(dropped)} disputed {noun} left out"
    return f"{rule} - {models} models"


def test_the_live_versions_line_states_how_the_board_is_scored():
    """The version list says how many questions accept several answers and how many
    disputed answers are left out, as the frozen records count them. Until a run with
    a record of accepted answers is frozen, it may state the rule alone."""
    versions = json.loads(VERSIONS.read_text())
    (live,) = [v for v in versions["versions"] if v["id"] == versions["default"]]
    assert live["artifact"] == {"pointer": "live"}
    several = sum(len(entry["outputs"]) for entry in run_readings(RUN_DIR))
    lines = {_version_line(several, len(_exclusions()), r.n_models)}
    if not several:
        lines.add(
            "More than one answer can be right where a question leaves a fact open - "
            f"{r.n_models} models"
        )
    assert live["description"] in lines


def test_newest_engine_claims_are_anchored_to_a_time():
    """policyengine-us releases often, so "newest" holds only at a stated time:
    2.15.17 when PolicyBench began sweeping the references (2026-09-29), 2.17.0
    when PolicyBench checked PyPI later that day. The upgrade record states the
    standing rule the same way: the newest release when PolicyBench begins the
    reference sweep, checked before publishing against the newest release on
    PyPI, with the time recorded. No surface claims what is newest "at
    publication", which a later release could make stale."""
    anchored = (
        "newest release when PolicyBench began sweeping",
        "newest release when it began sweeping",
        "newest release when PolicyBench checked PyPI on",
        "newest policyengine-us release when PolicyBench begins the",
        "PolicyBench checks that the newest release on PyPI gives the same "
        "values, and records when it checked",
        "PolicyBench read PyPI on 2026-09-29 at 14:58 UTC, when policyengine-us "
        "2.17.0 was the newest release",
    )
    surfaces = (
        BENCHMARK_CARD,
        PAPER,
        PAPER_GUIDE,
        METHODOLOGY,
        VERSIONS,
        ROOT / "README.md",
        ROOT / "reference_audit/2026-09-28/README.md",
        ROOT / "app/src/notes/2026-09-29-claude-sonnet-5-5-debuts-fifth.json",
        ROOT / "app/src/notes/2026-10-05-five-snap-households-bbce.json",
        SENSITIVITY_NOTE,
    )
    for path in surfaces:
        text = re.sub(r"\s+", " ", path.read_text())
        assert "at publication" not in text, path.name
        for match in re.finditer(r"newest", text):
            window = text[max(0, match.start() - 100) : match.end() + 80]
            assert any(phrase in window for phrase in anchored), (path.name, window)


# The timing record of the move to the engine that the snapshot in this tree is on.
OCTOBER_TIMING = ROOT / r.engine_upgrade_audit_dir / "verification/sweep_timing.json"


def _publication_check_sentence(timing: dict, engine: str) -> str:
    """How a surface states the publication check sweep_timing.py recorded."""
    read_at = timing["pypi"]["read_at_utc"]
    when = f"PolicyBench checked PyPI on {read_at[:10]} at {read_at[11:16]} UTC"
    check = timing["publication_check"]
    assert check["engine"] == timing["pypi"]["newest_at_read"]
    if check["engine"] == engine:
        return f"It was still the newest release when {when}."
    if check["same"] == check["outputs"]:
        return (
            f"policyengine-us {check['engine']}, the newest release when {when}, "
            f"gives the same value as {engine} for all {check['outputs']:,} outputs "
            "under the same conventions and adapter."
        )
    # A newer release may move outputs the release excludes; never a scored one.
    assert check["scored_same"] == check["scored_outputs"], check["scored_differ"]
    return (
        f"policyengine-us {check['engine']}, the newest release when {when}, gives "
        f"the same value as {engine} for all {check['scored_outputs']:,} scored "
        "outputs under the same conventions and adapter"
    )


def _check_where_references_come_from(card: str, paper: str, phrase: str) -> None:
    """The paper reads ``phrase`` (paper_results.reference_source_phrase). The card is
    typed, so a release that changes the phrase is told what the card has to say."""
    inline = "PolicyBench `{python} r.reference_source_phrase` "
    assert inline + "`policyengine_us.Simulation`." in paper
    assert "computes each scored reference with" not in paper, (
        f"paper/index.qmd types where the references come from. Write {inline!r}"
    )
    lead = (
        "PolicyBench "
        + phrase.replace(" scored reference", " scored US reference").removesuffix(
            "with"
        )
        + "by running"
    )
    every = "PolicyBench computes each scored US reference by running"
    assert lead in card and (lead == every or every not in card), (
        "docs/benchmark_card.md has the wrong sentence on where the US references "
        f"come from. It should start: {lead} `policyengine_us.Simulation` from "
        "policyengine-us"
    )


def test_the_card_and_the_paper_say_which_references_the_engine_does_not_give():
    card = re.sub(r"\s+", " ", BENCHMARK_CARD.read_text())
    paper = PAPER.read_text()
    _check_where_references_come_from(card, paper, r.reference_source_phrase)


def test_a_reference_the_engine_does_not_give_changes_both_sentences():
    """MOCK counts. The card's sentence for no such reference fails for one, and the
    message gives the words that pass."""
    from policybench.paper_results import reference_source_phrase

    card = "PolicyBench computes each scored US reference by running `x`."
    paper = (
        "PolicyBench `{python} r.reference_source_phrase` `policyengine_us.Simulation`."
    )
    none = reference_source_phrase(0, "9.9.9")
    assert none == "computes each scored reference with"
    _check_where_references_come_from(card, paper, none)
    for count, taken in (
        (
            1,
            "sets one scored US reference to another value than policyengine-us "
            "9.9.9's, for a reason that the reference sidecar gives",
        ),
        (
            2,
            "sets two scored US references to another value than policyengine-us "
            "9.9.9's, each for a reason that the reference sidecar gives",
        ),
    ):
        lead = f"PolicyBench {taken}, and computes each of the others by running"
        phrase = reference_source_phrase(count, "9.9.9")
        with pytest.raises(AssertionError, match=re.escape(lead)):
            _check_where_references_come_from(card, paper, phrase)
        _check_where_references_come_from(f"{lead} `x`.", paper, phrase)
    # Nor can the paper type its sentence.
    typed = f"{paper} PolicyBench computes each scored reference with `x`."
    with pytest.raises(AssertionError, match="paper/index.qmd types"):
        _check_where_references_come_from(card, typed, none)


def test_card_states_the_engines_behind_scored_and_excluded_references():
    """The card's engine sentences, rebuilt from the sidecar, the exclusion
    record and each move's timing record and publication check."""
    from policybench.paper_results import uploaded_phrase

    upgrade = _engine_upgrades()[-1]
    engine = _version(upgrade["engine_version"])
    exclusions = _exclusions()
    groups = ", ".join(
        f"{count} computed with policyengine-us {version}"
        if index == 0
        else f"{count} with {version}"
        for index, (version, count) in enumerate(_engine_groups(exclusions))
    )
    card = re.sub(r"\s+", " ", BENCHMARK_CARD.read_text())
    recheck = len(upgrade["excluded_outputs_rechecked"])
    # One sentence for a record with several of each, or the paper's two, which are
    # right for none, one and several.
    ways = (
        f"The {len(exclusions)} excluded outputs keep the values they were decided "
        f"on ({groups}), and PolicyBench re-reviewed the {recheck} of them that "
        f"differ from their decided values by more than $1 on {engine}; "
        f"all {recheck} stay excluded.",
        f"{r.excluded_outputs_by_engine_sentence} "
        f"{r.engine_upgrade_rechecked_sentence}",
    )
    if not exclusions:
        ways = ("No output is excluded from scoring.",)
        assert "excluded outputs keep the values they were decided on" not in card
    assert any(way in card for way in ways)
    # The 2026-09-29 move: the timing record's upload time of its engine. That
    # day's later PyPI check stays in its audit record, which must still name
    # the release it checked; the card, like the paper, leaves that chronology
    # out (release reviews r1 and r2).
    with (ROOT / "reference_audit/2026-09-28/verification/latest_final_2170.csv").open(
        newline=""
    ) as source:
        rows = list(csv.DictReader(source))
    (check,) = {row["engine"] for row in rows}
    timing = json.loads(
        (ROOT / "reference_audit/2026-09-28/verification/sweep_timing.json").read_text()
    )
    september = timing["reference_sweep"]["engine"]
    uploaded = timing["pypi"]["wheel_uploaded_at_utc"][september]
    assert timing["pypi"]["newest_at_read"] == check
    assert (
        f"on {timing['reference_sweep']['first_output_at_utc'][:10]}, to "
        f"policyengine-us {september}, the newest release when it began sweeping "
        f"the references that day (uploaded {uploaded[11:16]} UTC)."
    ) in card
    assert (
        f"policyengine-us {check}, the newest release when PolicyBench checked"
        not in card
    )
    # The move to the current engine: its sweep's timing record, checked last
    # so that a missing record does not hide the checks above.
    assert OCTOBER_TIMING.is_file(), (
        f"record the sweep with {r.engine_upgrade_audit_dir}/scripts/"
        "sweep_timing.py and state its times in the card"
    )
    october = json.loads(OCTOBER_TIMING.read_text())
    assert october["reference_sweep"]["engine"] == engine
    uploaded_now = october["pypi"]["wheel_uploaded_at_utc"][engine]
    began = october["reference_sweep"]["first_output_at_utc"][:10]
    lead = (
        f"`policyengine_us.Simulation` from policyengine-us {engine}, the newest "
        "release when PolicyBench began sweeping the references on "
    )
    # With the upload's time, or with the day alone.
    timed = f"{lead}{began} ({uploaded_phrase(uploaded_now, began)})." in card
    day = date.fromisoformat(began)
    assert timed or f"{lead}{day:%B} {day.day}, {day.year} (UTC)." in card
    # Where other sentences stand between the two, the second names the release again.
    check_says = _publication_check_sentence(october, engine)
    named = re.sub("^It was", f"policyengine-us {engine} was", check_says)
    assert check_says in card or named in card
    # No other clock time appears in the card.
    october_read = october["pypi"]["read_at_utc"]
    assert sorted(set(re.findall(r"\b\d\d:\d\d UTC", card))) == sorted(
        {
            f"{uploaded[11:16]} UTC",
            *([f"{uploaded_now[11:16]} UTC"] if timed else []),
            f"{october_read[11:16]} UTC",
        }
    )


_TENS = {
    2: "twenty",
    3: "thirty",
    4: "forty",
    5: "fifty",
    6: "sixty",
    7: "seventy",
    8: "eighty",
    9: "ninety",
}
_TEENS = (
    "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen"
).split()


def _sentence_number(n: int) -> str:
    """A count opening a sentence, spelled out as the card writes it."""
    from policybench.paper_results import count_word

    if n <= 10:
        return count_word(n).capitalize()
    if n < 20:
        return _TEENS[n - 10].capitalize()
    if n < 100:
        tens, ones = divmod(n, 10)
        word = _TENS[tens] + (f"-{count_word(ones)}" if ones else "")
        return word.capitalize()
    assert n < 1000, n
    hundreds, rem = divmod(n, 100)
    prefix = f"{count_word(hundreds).capitalize()} hundred"
    if rem == 0:
        return prefix
    return f"{prefix} {_sentence_number(rem).lower()}"


def test_card_counts_follow_the_frozen_records():
    """The card's October paragraph and its exclusion breakdown, written by
    hand, state the counts the frozen sidecar and exclusion record give (pre-T
    review finding 3)."""
    from policybench.paper_results import (
        ENGINE_DEFECT,
        ROOT_CAUSE_LABELS,
        PaperResults,
        count_word,
        exclusion_basis,
    )

    r = PaperResults()
    card = re.sub(r"\s+", " ", BENCHMARK_CARD.read_text())
    # The October 10 move to 2.38.6: what it fixes, from where, and why.
    v10 = r.upgrade_view("2.38.6")
    fixed, ruled = v10.engine_upgrade_restored_count, r.ruled_regenerated_count
    assert ruled == v10.engine_upgrade_restored_ruled_count
    assert (
        f"That version fixes the defects behind {count_word(fixed)} outputs. "
        f"Release 20261006 excluded {count_word(fixed - ruled)} of them, which "
        f"return to scoring; the other {count_word(ruled)} are the 2026-10-06 "
        "defects below, which stay scored."
    ) in card
    october_10 = card[card.index("On 2026-10-10 PolicyBench moved the references") :]
    october_10 = october_10[: october_10.index("On 2026-10-13 PolicyBench moved")]
    for label, _, prs in v10.engine_upgrade_restored_fixes:
        assert label in october_10, label
        assert all(f"#{pr}" in october_10 for pr in prs), (label, prs)
    changed = v10.engine_upgrade_scored_change_count
    noun = "reference" if changed == 1 else "references"
    assert f"The move changes {count_word(changed)} scored {noun} beyond" in (
        october_10
    )
    new = v10.engine_upgrade_new_exclusion_count
    assert f"moves {count_word(new)} Indiana households' local income tax" in (
        october_10
    )
    # The October 13 move to 2.41.0: it restores outputs earlier releases
    # excluded, none of them still scored, and changes nothing else.
    v12 = r.upgrade_view("2.41.0")
    october = card[card.index("On 2026-10-13 PolicyBench moved the references") :]
    october = october[: october.index("On 2026-10-23 PolicyBench moved")]
    assert f"from {v12.previous_policyengine_us_version} to 2.41.0" in october
    assert v12.engine_upgrade_restored_ruled_count == 0
    assert (
        "The new version fixes the defects behind "
        f"{count_word(v12.engine_upgrade_restored_count)} outputs. Earlier "
        "releases excluded them, and they return to scoring."
    ) in october
    for label, count, prs in v12.engine_upgrade_restored_fixes:
        assert label in october, label
        assert all(f"#{pr}" in october for pr in prs), (label, prs)
        if count > 1:
            assert f"{count_word(count)} outputs)" in october, label
    assert v12.engine_upgrade_change_summary_sentence == (
        "The move changes no scored reference, by any amount, and removes no "
        "output from scoring."
    )
    assert v12.engine_upgrade_change_summary_sentence in october
    # The December 19 move to 2.238.19 and the December 20 move to 2.239.12.
    v19 = r.upgrade_view("2.238.19")
    dec19 = card[card.index("On 2026-12-19 PolicyBench moved the references") :]
    dec19 = dec19[: dec19.index("On 2026-12-20 PolicyBench moved")]
    assert f"from {v19.previous_policyengine_us_version} to 2.238.19" in dec19
    assert v19.engine_upgrade_restored_count == 0
    assert v19.engine_upgrade_new_exclusion_count == 93
    assert (
        "The move returns no excluded output to scoring and removes 93 outputs "
        "from scoring"
    ) in dec19
    assert (
        f"It changes {count_word(v19.engine_upgrade_scored_change_count)} scored "
        "references, each for law in force before the freeze"
    ) in dec19
    prs = re.findall(r"#(\d+)", v19.engine_upgrade_scored_change_sentence)
    assert prs and all(f"#{pr}" in dec19 for pr in prs), prs
    assert (
        f"re-reviewed the {v19.engine_upgrade_rechecked_count} excluded outputs "
        "whose 2.238.19 values differ from their decided "
        "values by more than $1"
    ) in dec19

    v20 = r.upgrade_view("2.239.12")
    dec20 = card[card.index("On 2026-12-20 PolicyBench moved the references") :]
    dec20, _, later = dec20[: dec20.index("## ")].partition(
        "PolicyBench moved the references a ninth time"
    )
    assert f"from {v20.previous_policyengine_us_version} to 2.239.12" in dec20
    assert v20.engine_upgrade_restored_count == 0
    assert v20.engine_upgrade_new_exclusion_count == 0
    assert v20.engine_upgrade_scored_change_count == 0
    assert (
        "The move returns no excluded output to scoring, removes none from "
        "scoring, and moves no scored output beyond $1"
    ) in dec20
    assert "#11419" in dec20
    assert (
        f"re-reviewed the {v20.engine_upgrade_rechecked_count} excluded outputs "
        "whose 2.239.12 values differ from their decided "
        "values by more than $1"
    ) in dec20
    # A move after that one, in the words that the paper gets from the same records.
    if r.policyengine_us_version == "2.239.12":
        assert not later, "the card has a move that the snapshot in this tree lacks"
    else:
        assert (
            f"from {r.previous_policyengine_us_version} to {r.policyengine_us_version}"
            in later
        )
        assert r.engine_upgrade_change_details in later
        assert f"`{r.engine_upgrade_audit_dir}/`" in later
        assert last_release_sentence(r.several_answer_keys) in later
        assert (
            f"{len(r.several_answer_keys)} outputs in {len(r.reference_readings)} "
            "households accept several answers."
        ) in card
    # The exclusion breakdown: none, one or several of each reason.
    if not r.excluded_output_count:
        assert "No output is excluded from scoring." in card
        assert "are excluded from scoring for every model" not in card
        assert "remain as engine-defect exclusions" not in card
        assert "root causes policyengine-us" not in card
        return
    if r.excluded_output_count == 1:
        assert (
            "One output in one household is excluded from scoring for every model"
        ) in card
    else:
        one_home = r.excluded_output_households_fmt == "1"
        assert (
            f"{_sentence_number(r.excluded_output_count)} outputs in "
            f"{r.excluded_output_households_fmt} household"
            f"{'' if one_home else 's'} are excluded from scoring for every "
            "model"
        ) in card
    if r.engine_defect_exclusion_count > 1:
        assert (
            f"Of those records, {r.engine_defect_exclusion_count} remain as "
            "engine-defect exclusions."
        ) in card
    elif r.engine_defect_exclusion_count:
        assert "One record remains as an engine-defect exclusion." in card
    else:
        assert "remain as engine-defect exclusions" not in card
    if r.engine_defect_unfixed_count:
        assert (
            f"{_sentence_number(r.engine_defect_unfixed_count)} rest on the "
            f"{count_word(r.engine_defect_unfixed_root_cause_count)} root causes "
            f"policyengine-us {r.policyengine_us_version} does not fix"
        ) in card
    else:
        # policyengine-us 2.41.0 fixes every remaining record's defect; the
        # card must not still name root causes it does not fix.
        assert "root causes policyengine-us" not in card
        assert r.engine_defect_fixed_kept_count == r.engine_defect_exclusion_count
    if r.engine_defect_fixed_kept_count:
        assert r.engine_defect_fixed_kept_sentence in card
    else:
        # No fixed-but-kept records: the card must not still claim one.
        assert "at its corrected value; it stays excluded" not in card
        assert "at their corrected values; they stay excluded" not in card
    if r.engine_defect_further_defect_count:
        assert r.engine_defect_further_defect_sentence in card
    else:
        # No record kept for a further defect: the card must not still claim
        # one (release 20261013; 2.41.0 fixes the California one).
        assert "corrected value, but its reference rests on a further" not in card
        assert "corrected values, but each reference rests on a further" not in card
    # The root causes the card names as unfixed are ones the engine still has.
    unfixed = {
        cause
        for entry in r.reference_exclusions
        if entry["reason_code"] == ENGINE_DEFECT
        and (entry["scenario_id"], entry["variable"])
        not in r.engine_defect_fixed_kept_keys
        for cause in exclusion_basis(entry).split("+")
    }
    if r.engine_defect_unfixed_count:
        named = card[card.index("does not fix (among them") :]
        named = named[: named.index(").")]
        listed = [cause for cause, label in ROOT_CAUSE_LABELS.items() if label in named]
        assert listed and set(listed) <= unfixed, set(listed) - unfixed
    else:
        assert "does not fix (among them" not in card
    if r.unlisted_input_exclusion_count:
        one = r.unlisted_input_exclusion_count == 1
        assert (
            f"{_sentence_number(r.unlisted_input_exclusion_count)} "
            f"{'depends' if one else 'depend'} on an input the prompt never states"
        ) in card
    if r.later_law_exclusion_count > 1:
        assert (
            f"The other {count_word(r.later_law_exclusion_count)} are Louisiana "
            "households' state income tax"
        ) in card
    elif not r.later_law_exclusion_count:
        assert "are Louisiana households' state income tax" not in card


@given(st.integers(0, 99))
def test_a_sentence_number_is_spelled_out(n):
    word = _sentence_number(n)
    assert word[0].isupper() and not any(ch.isdigit() for ch in word)


def _app_model_labels() -> dict[str, str]:
    source = (ROOT / "app" / "src" / "modelMeta.ts").read_text()
    block = source[source.index("export const MODEL_LABELS") :]
    block = block[: block.index("};")]
    return dict(re.findall(r'"([^"]+)":\s*"([^"]+)"', block))


def test_json_transport_rows_are_attributed_as_their_cards_record():
    """The card names each JSON-contract row with the reason its model card
    records: the provider rejects a forced tool call, or the card (or, for the
    older Gemini rows, the family default) selects JSON. The app copy's
    assumption holds too: every Claude row on the JSON contract is one whose
    API rejects forced tool use, and such rows are most JSON rows."""
    from policybench.model_cards import card_for

    serving = json.loads(SERVING_CONFIG.read_text())["models"]
    labels = _app_model_labels()
    rejecting, card_choice, family_default = [], [], []
    for model, treatment in serving.items():
        if treatment["answer_contract"] != "json":
            continue
        card = card_for(treatment["provider_id"])
        notes = card.notes if card is not None else ""
        if re.search(r"reject|returns (?:a )?400", notes, re.IGNORECASE):
            rejecting.append(model)
        elif card is not None and card.answer_contract == "json":
            card_choice.append(model)
        else:
            assert treatment["provider_id"].startswith("gemini/"), model
            family_default.append(model)
        if model.startswith("claude-"):
            assert model in rejecting, model
            assert "The API rejects forced tool use" in notes, model
    assert len(rejecting) > len(card_choice) + len(family_default)
    assert "as for the V4 rows" in card_for("deepseek/deepseek-flash").notes

    card = re.sub(r"\s+", " ", BENCHMARK_CARD.read_text())
    start = card.index("For most JSON rows the card records that the provider")
    rejection_sentence = card[start : card.index(". The cards of", start)]
    choice_sentence = card[card.index("The cards of", start) :]
    choice_sentence = choice_sentence[: choice_sentence.index("family default.")]

    def names(model: str, sentence: str) -> bool:
        label = labels.get(model)
        return bool(label) and re.search(re.escape(label) + r"(?![\w.])", sentence)

    for model in rejecting:
        assert names(model, rejection_sentence), model
    for model in card_choice:
        assert names(model, choice_sentence), model
    assert family_default and "older Gemini rows" in choice_sentence
    # Exactly these rows: the sentences name no other board row.
    assert sorted(m for m in serving if names(m, rejection_sentence)) == sorted(
        rejecting
    )
    assert sorted(m for m in serving if names(m, choice_sentence)) == sorted(
        card_choice
    )
    methodology = re.sub(r"\s+", " ", METHODOLOGY.read_text())
    assert (
        "a JSON object where the model card or its family default selects JSON, "
        "for most such rows because the provider rejects a forced tool call."
    ) in methodology

    # The sensitivity note attributes the same rows the same way.
    note = re.sub(r"\s+", " ", SENSITIVITY_NOTE.read_text())
    start = note.index("For most of them the card records that the provider")
    note_choice = note[note.index("the cards of", start) :]
    note_choice = note_choice[: note_choice.index("family default.")]
    for model in card_choice:
        assert names(model, note_choice), model
    assert "older Gemini rows" in note_choice
    assert sorted(m for m in serving if names(m, note_choice)) == sorted(card_choice)


# The benchmark card's cache-replay accounting ("Latency basis"), checked
# against the frozen predictions; tests/test_latency_replay_audit.py checks the
# audit's household list itself.
def test_card_latency_basis_matches_the_frozen_households():
    """Every count the card states is the frozen data's: the sub-second
    households, the traced and untraced ones, the per-model replays, and the
    largest median shift."""
    from policybench.analysis import REPLAYED_HOUSEHOLD_SECONDS

    text = re.sub(r"\s+", " ", BENCHMARK_CARD.read_text())
    latency = r.household_latencies
    subsecond = latency[latency < REPLAYED_HOUSEHOLD_SECONDS]
    audit = r.latency_replay_audit
    full = audit[audit["replay"] == "full"].groupby("model").size()
    partial = audit[audit["replay"] == "partial"].groupby("model").size()

    assert "a household's latency is the sum over its rows" in text
    assert f"{len(subsecond)} households sum to under a second" in text
    assert f"traces {int(full.sum())} of them" in text
    assert f"Another {int(partial.sum())} households replay their first" in text
    untraced = audit[audit["replay"] == "untraced"]
    assert sorted(zip(untraced["model"], untraced["scenario_id"])) == [
        ("claude-haiku-4.5", "scenario_009"),
        ("grok-4.3", "scenario_000"),
    ]
    assert "(Grok 4.3's scenario_000 and Claude Haiku 4.5's scenario_009)" in text
    for model, label in (
        ("qwen-3.7-max", "Qwen3.7-Max"),
        ("glm-5.2", "GLM-5.2"),
        ("kimi-k2.6", "Kimi K2.6"),
        ("minimax-m3", "MiniMax M3"),
        ("claude-sonnet-5", "Claude Sonnet 5"),
        ("muse-spark-1.3", "Muse Spark 1.3"),
    ):
        assert f"{label} ({int(full[model])}" in text, model
    for model in ("muse-wonder", "claude-opus-5.5", "claude-haiku-5.5"):
        assert int(full[model]) == 2, model
    for model in ("deepseek-v4-pro", "gpt-5.6-sol", "gpt-5.6-luna", "gpt-5.6-terra"):
        assert int(full[model]) == 2, model
    for model, label in (
        ("glm-5.3", "GLM-5.3"),
        ("ox-alpha", "GLM-5.3-Flash (preview)"),
    ):
        assert f"{label} ({int(partial[model])})" in text, model
    assert (
        f"no published median by more than {r.subsecond_median_shift_fmt} seconds"
        in text
    )
    published = {row["model"]: row.get("latencySeconds") for row in r.model_stats}
    replayed = [published[m] for m in r.replayed_latency_models]
    assert f"{min(replayed):.3f} to {max(replayed):.3f} seconds" in text
