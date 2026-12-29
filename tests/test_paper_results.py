"""Checks for data-driven manuscript values."""

import ast
import csv
import functools
import gzip
import hashlib
import io
import json
import math
import re
import subprocess
import sys
import tempfile
from collections import Counter
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from policybench.accepted_engines import said as engines_said
from policybench.analysis import model_cost_latency
from policybench.audit import build_audit_cases
from policybench.config import MODELS, PRICE_OVERRIDES_PER_1M
from policybench.outside_review import APPROVED, reviewed_line
from policybench.paper_results import (
    FURTHER_DEFECT,
    INDETERMINATE,
    MODEL_DISPLAY_NAMES,
    MODEL_RELEASE_DATES,
    REVIEW_DATE,
    REVIEW_SWEEPS,
    ROOT,
    SNAPSHOT_DIR,
    PaperResults,
    partition_review_sweep_moves,
    r,
)
from policybench.publication_check import COMPARED, STILL_NEWEST, still_newest
from policybench.reference_exclusions import (
    ENGINE_DEFECT,
    LATER_LAW,
    UNLISTED_INPUT,
    load_reference_exclusions,
)
from policybench.reference_record import REASONS, is_correction
from policybench.reviewed_files import (
    FILENAME,
    REPORT,
    REVIEWED,
    SENT,
    in_checkout,
)
from policybench.saved_csv import read_csv
from tests.second_engine_upgrade import (
    paper_results_for,
    release_20261006,
    with_second_upgrade,
)
from tests.test_accepted_readings_in_run import payload_for, write_run


def test_frozen_roster_has_display_names_and_release_dates():
    roster = {row["model"] for row in r.model_stats}
    assert len(roster) == len(r.model_stats) == r.n_models
    assert "gpt-6.3-astra" in roster
    assert "gemini-helium" in roster
    assert set(MODEL_DISPLAY_NAMES) == roster
    assert MODEL_DISPLAY_NAMES["gpt-6.3-astra"] == "GPT-6.3 Astra"
    assert MODEL_DISPLAY_NAMES["gemini-helium"] == "Gemini Helium"
    assert roster <= set(MODEL_RELEASE_DATES)
    assert MODEL_DISPLAY_NAMES["ergo-1.0"] == "Ergo 1.0"
    assert MODEL_RELEASE_DATES["ergo-1.0"] == "2026-12-01"
    assert MODEL_DISPLAY_NAMES["claude-fable-5.1"] == "Claude Fable 5.1"
    assert MODEL_RELEASE_DATES["claude-fable-5.1"] == "2026-09-01"
    assert MODEL_DISPLAY_NAMES["gemini-3.7-flash"] == "Gemini 3.7 Flash"
    assert MODEL_RELEASE_DATES["gemini-3.7-flash"] == "2026-08-13"
    assert MODEL_DISPLAY_NAMES["grok-4.6"] == "Grok 4.6"
    assert MODEL_DISPLAY_NAMES["ox-alpha"] == "GLM-5.3-Flash (preview)"
    assert MODEL_RELEASE_DATES["ox-alpha"] == "2026-08-20"
    assert MODEL_DISPLAY_NAMES["gpt-6-sol"] == "GPT-6 Sol"
    assert MODEL_DISPLAY_NAMES["gpt-6-luna"] == "GPT-6 Luna"
    assert MODEL_RELEASE_DATES["gpt-6-sol"] == "2026-09-22"
    assert MODEL_RELEASE_DATES["gpt-6-luna"] == "2026-09-22"
    assert MODEL_DISPLAY_NAMES["claude-opus-5.5"] == "Claude Opus 5.5"
    assert MODEL_DISPLAY_NAMES["gpt-6.1-terra"] == "GPT-6.1 Terra"
    assert MODEL_RELEASE_DATES["gpt-6.1-terra"] == "2026-10-26"
    assert MODEL_DISPLAY_NAMES["claude-fable-5.2"] == "Claude Fable 5.2"
    assert MODEL_RELEASE_DATES["claude-fable-5.2"] == "2026-11-09"
    assert MODEL_DISPLAY_NAMES["gemini-4-carbon"] == "Gemini Carbon"
    assert MODEL_DISPLAY_NAMES["gemini-4-hydrogen"] == "Gemini Hydrogen"
    assert MODEL_DISPLAY_NAMES["gemini-4-neon"] == "Gemini Neon"
    assert MODEL_DISPLAY_NAMES["gemini-3.5-flash-lite"] == "Gemini 3.5 Flash-Lite"
    assert (
        MODEL_DISPLAY_NAMES["gemini-3.1-flash-lite-preview"]
        == "Gemini 3.1 Flash-Lite Preview"
    )
    assert MODEL_DISPLAY_NAMES["qwen-3.7-max"] == "Qwen3.7-Max"
    assert MODEL_DISPLAY_NAMES["qwen3.8-max"] == "Qwen3.8-Max"
    assert MODEL_DISPLAY_NAMES["gpt-6.2-sol"] == "GPT-6.2 Sol"
    assert MODEL_DISPLAY_NAMES["gpt-6.2-astra"] == "GPT-6.2 Astra"
    assert MODEL_DISPLAY_NAMES["claude-sonnet-5.5"] == "Claude Sonnet 5.5"
    assert MODEL_RELEASE_DATES["claude-sonnet-5.5"] == "2026-09-28"
    assert MODEL_DISPLAY_NAMES["grok-4.7"] == "Grok 4.7"
    assert MODEL_RELEASE_DATES["grok-4.7"] == "2026-09-21"
    assert MODEL_DISPLAY_NAMES["deepseek-v4.1-flash"] == "DeepSeek V4.1 Flash"
    assert MODEL_RELEASE_DATES["deepseek-v4.1-flash"] == "2026-09-10"
    assert MODEL_DISPLAY_NAMES["gpt-6.1-sol"] == "GPT-6.1 Sol"
    assert MODEL_RELEASE_DATES["gpt-6.1-sol"] == "2026-09-29"
    assert MODEL_DISPLAY_NAMES["muse-wonder"] == "Muse Wonder"
    assert MODEL_DISPLAY_NAMES["muse-spark-1.3"] == "Muse Spark 1.3"
    assert MODEL_DISPLAY_NAMES["gemini-4-argon"] == "Gemini 4 Argon"
    assert MODEL_RELEASE_DATES["gemini-4-argon"] == "2026-10-13"
    assert MODEL_RELEASE_DATES["muse-spark-1.3"] == "2026-09-02"


def test_model_display_names_match_app_and_figures():
    """App MODEL_LABELS, paper MODEL_DISPLAY_NAMES, and paper/generate_figures.py
    must agree on every board model (current official provider display names)."""
    import re
    import sys

    source = (ROOT / "app" / "src" / "modelMeta.ts").read_text()
    block = source[source.index("export const MODEL_LABELS") :]
    block = block[: block.index("};")]
    app_labels = dict(re.findall(r'"?([a-z0-9._-]+)"?:\s*"([^"]+)"', block))

    paper_dir = str(ROOT / "paper")
    if paper_dir not in sys.path:
        sys.path.insert(0, paper_dir)
    from generate_figures import _model_label

    roster = {row["model"] for row in r.model_stats}
    for model in sorted(roster):
        assert model in app_labels, f"{model} missing from app/src/modelMeta.ts"
        assert app_labels[model] == MODEL_DISPLAY_NAMES[model], (
            f"display-name mismatch for {model}: "
            f"app={app_labels[model]!r} vs paper={MODEL_DISPLAY_NAMES[model]!r}"
        )
        assert _model_label(model) == MODEL_DISPLAY_NAMES[model], model

    card = (ROOT / "docs" / "benchmark_card.md").read_text()
    assert "### Model display names" in card


@pytest.mark.parametrize(
    ("model", "name"),
    [
        ("claude-opus-5.6", "Claude Opus 5.6"),
        ("claude-sonnet-5.6", "Claude Sonnet 5.6"),
    ],
)
def test_claude_5_6_has_its_names_and_release_date(model, name):
    assert r.model_name(model) == name
    assert MODEL_RELEASE_DATES[model] == "2026-12-21"


def test_claude_haiku_5_5_release_date_is_recorded():
    """Claude Haiku 5.5's model overview says "Released October 7, 2026",
    and the Models API lists claude-haiku-5-5 with created_at 2026-10-07."""
    assert MODEL_RELEASE_DATES["claude-haiku-5.5"] == "2026-10-07"


def test_claude_fable_5_2_release_date_is_recorded():
    """Claude Fable 5.2's model overview says "Released November 9, 2026",
    and the Models API lists claude-fable-5-2 with created_at 2026-11-09."""
    assert MODEL_RELEASE_DATES["claude-fable-5.2"] == "2026-11-09"


def test_muse_spark_1_3_release_date_is_recorded():
    """Meta's post "Introducing Muse Spark 1.3" is dated 2026-09-02 and says
    the model is available that day in Muse Code and the Meta Model API;
    OpenRouter lists meta/muse-spark-1.3 from the same day."""
    assert MODEL_RELEASE_DATES["muse-spark-1.3"] == "2026-09-02"


def test_muse_wonder_release_date_is_recorded():
    """Meta released Muse Wonder on 2026-10-12 (TechCrunch and VentureBeat,
    both that day), on its Model API and OpenRouter from launch."""
    assert MODEL_RELEASE_DATES["muse-wonder"] == "2026-10-12"


def test_ergo_release_date_is_recorded():
    """Amazon released Ergo-1.0 on 2026-12-01 (Amazon's launch post and the
    Bedrock model card's launch date), on Bedrock from launch."""
    assert MODEL_RELEASE_DATES["ergo-1.0"] == "2026-12-01"


def test_gemini_4_argon_release_date_is_its_public_day():
    """Google announced Gemini 4 Argon on 2026-09-30 for Fairwind Program
    cyber partners only (TechCrunch, that day) and opened it to the public on
    2026-10-13 (the Gemini API changelog's general-availability entry and
    Google's launch post, both that day). The partner-only day is excluded
    under the public-availability rule, as GPT-6 Astra's is."""
    assert MODEL_RELEASE_DATES["gemini-4-argon"] == "2026-10-13"


def test_gemini_4_carbon_release_date_is_its_public_day():
    """The Gemini API changelog lists Gemini 4 Carbon as generally available
    on 2026-11-10, and Google's post of that day opens the API to all paying
    developers and enterprises. The post says Google had released the model
    two weeks earlier to cybersecurity defenders through its Fairwind
    Program; that partner-only period is excluded under the
    public-availability rule, as Gemini 4 Argon's is."""
    assert MODEL_RELEASE_DATES["gemini-4-carbon"] == "2026-11-10"


def test_gemini_4_hydrogen_release_date_is_recorded():
    """The Gemini API changelog lists Gemini 4 Hydrogen as generally
    available on 2026-11-12, on the free and the paid tier, and Google's
    launch post is dated the same day."""
    assert MODEL_RELEASE_DATES["gemini-4-hydrogen"] == "2026-11-12"


def test_gemini_helium_display_name_and_release_date():
    assert r.model_name("gemini-helium") == "Gemini Helium"
    assert MODEL_RELEASE_DATES["gemini-helium"] == "2026-12-18"


def test_gemini_4_neon_release_date_is_recorded():
    """The Gemini API changelog lists Gemini 4 Neon as generally available on
    2026-11-18, on the paid tier, and Google's launch post, dated the same
    day, says the model is rolling out that day in the Gemini API."""
    assert MODEL_RELEASE_DATES["gemini-4-neon"] == "2026-11-18"


def test_gpt_6_1_terra_release_date_is_its_announcement_day():
    """OpenAI announced GPT-6.1 Terra on 2026-10-26 and opened it in ChatGPT
    (Plus, Pro, Business, Enterprise and Edu), Codex and the API (id
    gpt-6.1-terra) the same day."""
    assert MODEL_RELEASE_DATES["gpt-6.1-terra"] == "2026-10-26"


@pytest.mark.parametrize("model", ["gpt-6.2-astra", "gpt-6.2-sol"])
def test_gpt_6_2_release_dates_are_the_api_release_day(model):
    """OpenAI's API changelog dates the release of GPT-6.2 Astra and GPT-6.2
    Sol 2026-11-17, and an announcement of that day in OpenAI's Developer
    Community forum opens both in the API and, for Plus, Pro, Enterprise and
    Edu users, in ChatGPT Work and Codex."""
    assert MODEL_RELEASE_DATES[model] == "2026-11-17"


def test_gpt_6_3_astra_release_date_is_the_api_release_day():
    assert MODEL_RELEASE_DATES["gpt-6.3-astra"] == "2026-12-11"


def test_app_release_dates_mirror_the_paper_registry():
    """app/src/modelMeta.ts copies MODEL_RELEASE_DATES (its comment says to
    update both together); every runnable model has a date, and the two
    copies agree key for key."""
    source = (ROOT / "app" / "src" / "modelMeta.ts").read_text()
    block = source[source.index("export const MODEL_RELEASE_DATES") :]
    block = block[: block.index("};")]
    app_dates = dict(
        re.findall(r'^\s*"?([\w.\-]+)"?:\s*"(\d{4}-\d{2}-\d{2})"', block, re.M)
    )

    assert set(MODELS) <= set(MODEL_RELEASE_DATES)
    assert app_dates == MODEL_RELEASE_DATES
    assert MODEL_RELEASE_DATES["grok-4.7"] == "2026-09-21"
    assert MODEL_RELEASE_DATES["deepseek-v4.1-flash"] == "2026-09-10"


def _scored_rows(release: PaperResults) -> list[tuple[str, str, str, dict]]:
    """Every (model, household, output, row) that the frozen payload scores."""
    return [
        (model, scenario_id, variable, row)
        for scenario_id, outputs in release.dashboard["scenarioPredictions"].items()
        for variable, models in outputs.items()
        for model, row in models.items()
        if row.get("scored") is not False
    ]


def test_parse_contract_failure_counts_come_from_frozen_dashboard():
    # Release 20261220 had 576 of 110,460 scored answers (60 models x 1,841 outputs).
    earlier = _release_20261220()
    assert earlier.parse_contract_failure_counts == Counter(
        {
            "kimi-k2.6": 331,
            "glm-5.2": 124,
            "glm-5.3": 69,
            "kimi-k3": 52,
        }
    )
    assert earlier.n_canonical_rows == 110_460
    assert earlier.parse_contract_failure_pct_fmt == "0.5"
    # The release in this tree, counted from its payload.
    rows = _scored_rows(r)
    failed = Counter(
        model
        for model, _, _, row in rows
        if row.get("failureSource") == "parse_contract_failure"
    )
    assert failed and r.parse_contract_failure_counts == failed
    assert r.parse_contract_failure_count == failed.total()
    assert r.parse_contract_failure_count_fmt == f"{failed.total():,}"
    assert r.n_canonical_rows == len(rows) == r.n_models * r.scored_outputs_per_model
    pct = 100 * failed.total() / len(rows)
    assert r.parse_contract_failure_pct_fmt == f"{pct:.1f}"


def test_every_blank_answer_is_counted_in_one_of_the_two_classes():
    # Release 20261220 had two classes of blank answers too.
    for results in (_release_20261220(), r):
        rows = _scored_rows(results)
        blank = Counter(m for m, _, _, row in rows if row.get("prediction") is None)
        ceiling = Counter(
            model
            for model, _, _, row in rows
            if row.get("failureSource") == "budget_exhausted_at_ceiling"
        )
        assert ceiling and results.token_ceiling_blank_counts == ceiling
        assert results.no_parsable_answer_counts == blank
        total = results.parse_contract_failure_count + ceiling.total()
        assert results.no_parsable_answer_count == blank.total() == total
        assert results.no_parsable_answer_count_fmt == f"{total:,}"
        assert results.no_parsable_answer_pct_fmt == f"{100 * total / len(rows):.1f}"
        for model, count in blank.items():
            named = f"{results.model_name(model)} ({count:,})"
            assert named in results.no_parsable_answer_breakdown_fmt


def test_audit_universe_counts_come_from_frozen_rows_and_annotations():
    # Release 20261220's counts, read from git, and then this tree's, counted from its
    # payload. test_disclosures and test_snapshot_artifacts count them again from the
    # frozen annotations.
    earlier = _release_20261220()
    assert earlier.audit_annotated_row_count == 6_512
    assert earlier.exact_match_miss_count == 6_509
    assert earlier.annotated_exact_miss_count == 6_509
    assert earlier.annotated_exact_hit_count == 3
    assert earlier.unannotated_below_full_bounded_score_count == 2_147
    rows = [row for *_, row in _scored_rows(r)]
    annotated = [row for row in rows if row["thresholdScore"] < 100]
    counts = {
        "audit_annotated_row_count": len(annotated),
        "exact_match_miss_count": sum(row["exact"] < 100 for row in rows),
        "annotated_exact_miss_count": sum(row["exact"] < 100 for row in annotated),
        "annotated_exact_hit_count": sum(row["exact"] >= 100 for row in annotated),
        "unannotated_below_full_bounded_score_count": sum(
            row["boundedScore"] < 100 <= row["thresholdScore"] for row in rows
        ),
    }
    for name, count in counts.items():
        assert getattr(r, name) == count, name
        assert getattr(r, f"{name}_fmt") == f"{count:,}", name
    assert r.audit_selection_rule == ("rows whose legacy threshold score is below 1")


def test_contract_violations_are_counted_both_ways():
    """Some scored rows never parsed a number, and others parsed a number but carry no
    explanation (rows on excluded outputs are outside every count). The manuscript
    reports both, not just the first."""
    earlier = _release_20261220()
    assert dict(earlier.explanation_missing_counts) == {
        "grok-4.3": 55,
        "kimi-k2.6": 3,
        "claude-haiku-4.5": 1,
    }
    # That release's paper said 635: it left out 81 answers blank at the token ceiling.
    assert earlier.token_ceiling_blank_count_fmt == "81"
    assert earlier.contract_violation_count_fmt == "716"
    assert earlier.explanation_missing_breakdown_fmt == (
        "Grok 4.3 (55), Kimi K2.6 (3), and Claude Haiku 4.5 (1)"
    )
    missing = Counter(
        model
        for model, _, _, row in _scored_rows(r)
        if row.get("prediction") is not None
        and not str(row.get("explanation") or "").strip()
    )
    assert missing and r.explanation_missing_counts == missing
    assert r.explanation_missing_count_fmt == f"{missing.total():,}"
    both = r.no_parsable_answer_count + missing.total()
    assert r.contract_violation_count_fmt == f"{both:,}"
    for model, count in missing.items():
        assert f"{r.model_name(model)} ({count})" in r.explanation_missing_breakdown_fmt


def test_raw_response_preservation_is_stated_with_its_exceptions():
    assert dict(r.blank_raw_response_counts) == {
        "claude-fable-5": 1984,
        "glm-5.3": 78,
        "gemini-4-neon": 66,
        "kimi-k3": 64,
        "gemini-4-carbon": 32,
    }
    assert r.blank_raw_response_note == (
        "no raw payload is retained for Claude Fable 5 (1,984 rows), "
        "GLM-5.3 (78 rows), Gemini Neon (66 rows), Kimi K3 (64 rows), "
        "and Gemini Carbon (32 rows)"
    )


def test_frozen_kimi_k3_cost_preserves_recorded_provider_charges():
    predictions = pd.read_csv(
        SNAPSHOT_DIR / "runs" / r.us_run_label / "predictions.csv.gz",
        usecols=[
            "model",
            "scenario_id",
            "variable",
            "prediction",
            "total_cost_usd",
            "provider_reported_cost_usd",
            "prompt_tokens",
            "completion_tokens",
        ],
    )
    kimi = predictions.loc[predictions["model"] == "kimi-k3"]
    recorded_cost = kimi["total_cost_usd"].sum()
    published = next(row for row in r.model_stats if row["model"] == "kimi-k3")

    assert f"{recorded_cost:.3f}" == "47.043"
    assert recorded_cost == pytest.approx(kimi["provider_reported_cost_usd"].sum())
    assert published["costUsd"] == pytest.approx(recorded_cost)
    assert model_cost_latency(kimi, PRICE_OVERRIDES_PER_1M)["kimi-k3"][
        "costUsd"
    ] == pytest.approx(recorded_cost)
    repriced_cost = (
        kimi["prompt_tokens"].sum() * PRICE_OVERRIDES_PER_1M["kimi-k3"]["input"]
        + kimi["completion_tokens"].sum() * PRICE_OVERRIDES_PER_1M["kimi-k3"]["output"]
    ) / 1e6
    assert recorded_cost != pytest.approx(repriced_cost)


@pytest.mark.parametrize(
    "path",
    [
        "policybench/config.py",
        "paper/index.qmd",
        "docs/benchmark_card.md",
        "app/src/components/Methodology.tsx",
    ],
)
def test_cost_basis_discloses_recorded_costs_without_retroactive_overrides(path):
    text = re.sub(r"\s+", " ", (ROOT / path).read_text().replace("#", ""))

    assert "recorded per-call cost" in text
    # eval_no_tools records the token-count reconstruction whenever one exists
    # and falls back to the provider's charge (tests/test_eval_no_tools.py).
    assert (
        "reconstructed from token counts at the list price configured at request time"
        in text
    )
    assert "provider-reported charge where no reconstruction was available" in text
    assert "where the provider returns one, otherwise reconstructed" not in text
    assert (
        "A list-price override applies to requests made after it is set and "
        "leaves recorded costs unchanged" in text
    )
    assert "not retroactively" not in text
    assert "override provider-reported" not in text
    assert "supersede recorded costs" not in text


def test_serving_evidence_caption_comes_from_frozen_configuration():
    summary = r.serving_config["evidence_summary"]
    labels = r.serving_config["evidence_field_labels"]
    commit = r.serving_config["registry_commit"]

    assert re.fullmatch(r"[0-9a-f]{40}", commit)
    assert labels == {
        "registry_for_run_state": ["reasoning setup", "timeouts"],
        "run_state": [
            "answer contract",
            "request shape",
            "tool choice",
            "completion ceiling",
        ],
    }
    # Each supervised run's fingerprint pins the four fields, except where its record
    # keeps an older label for the tool choice. Newer ones pin the reasoning setup and
    # the timeouts too.
    evidence = [row["evidence"] for row in r.serving_config["models"].values()]
    runs = [e for e in evidence if e["kind"] == "run_state"]
    assert summary == {"registry": len(evidence) - len(runs), "run_state": len(runs)}
    tools = sum("legacy_tool_choice_label" not in e for e in runs)
    assert r.serving_evidence_pinned_counts == {
        "answer contract": len(runs),
        "request shape": len(runs),
        "tool choice": tools,
        "completion ceiling": len(runs),
    }
    assert tools == len(runs) - 1
    older = sum(
        row["evidence"]["kind"] == "run_state"
        and {"reasoning_setup", "request_timeout_seconds"} & {*row["registry_derived"]}
        != set()
        for row in r.serving_config["models"].values()
    )
    assert older == 10
    assert r.serving_evidence_caption == (
        "Supervised-run fingerprints pin answer contract, request shape, "
        f"and completion ceiling for {len(runs)} rows; tool choice for {tools} rows; "
        f"reasoning setup and timeouts for {len(runs) - older} rows. Reasoning setup "
        "and timeouts for the other ten fingerprinted rows, and all fields for the "
        f"other {summary['registry']} rows, are the harness registry as frozen in the "
        "snapshot's serving-configuration file."
    )


def test_serving_evidence_counts_exclude_legacy_or_unrecorded_fields():
    results = PaperResults()
    results.serving_config = deepcopy(r.serving_config)
    fable_evidence = results.serving_config["models"]["claude-fable-5.1"]["evidence"]

    runs = r.serving_config["evidence_summary"]["run_state"]
    assert results.serving_evidence_pinned_counts["tool choice"] == runs - 1
    del fable_evidence["legacy_tool_choice_label"]
    assert results.serving_evidence_pinned_counts["tool choice"] == runs
    del fable_evidence["treatment_fingerprint"]["answer_contract"]
    assert results.serving_evidence_pinned_counts["answer contract"] == runs - 1


def test_joint_credit_accuracy_exceptions_come_from_frozen_table():
    """Release 20261220's table, read from git, and then this tree's."""
    earlier = _release_20261220()
    table = earlier.federal_state_joint_accuracy.set_index("Model")

    assert table.loc["Claude Fable 5.1"].tolist() == [100.0, 94.4, 94.4]
    assert table.loc["Claude Opus 5.5"].tolist() == [100.0, 92.2, 92.2]
    assert table.loc["GPT-6 Astra"].tolist() == [100.0, 91.1, 91.1]
    assert table.loc["Muse Wonder"].tolist() == [100.0, 90.0, 90.0]
    assert table.loc["GPT-6 Sol"].tolist() == [100.0, 90.0, 90.0]
    assert table.loc["Grok 4.7"].tolist() == [100.0, 88.9, 88.9]
    assert table.loc["GPT-5.6 Sol"].tolist() == [98.9, 90.0, 90.0]
    assert table.loc["GPT-6.1 Sol"].tolist() == [100.0, 94.4, 94.4]
    assert table.loc["Claude Fable 5.2"].tolist() == [100.0, 95.6, 95.6]
    assert table.loc["GPT-6.3 Astra"].tolist() == [100.0, 94.4, 94.4]
    assert earlier.joint_credit_accuracy_exceptions == [
        "Claude Fable 5.2",
        "Gemini Neon",
        "Claude Fable 5.1",
        "GPT-6.1 Sol",
        "GPT-6.2 Astra",
        "GPT-6.3 Astra",
        "Gemini Hydrogen",
        "Gemini Helium",
        "GPT-6.2 Sol",
        "Claude Opus 5.5",
        "Gemini Carbon",
        "GPT-6 Astra",
        "GPT-5.6 Sol",
        "GPT-6 Sol",
        "Muse Wonder",
        "Grok 4.7",
        "GPT-6.1 Terra",
        "Claude Sonnet 5.5",
    ]
    assert earlier.joint_credit_accuracy_note == (
        "The joint hit rate can be no higher than either marginal and is "
        "strictly lower than both for every model except Claude Fable 5.2, "
        "Gemini Neon, Claude Fable 5.1, GPT-6.1 Sol, GPT-6.2 Astra, "
        "GPT-6.3 Astra, Gemini Hydrogen, Gemini Helium, GPT-6.2 Sol, "
        "Claude Opus 5.5, Gemini Carbon, GPT-6 Astra, GPT-5.6 Sol, "
        "GPT-6 Sol, Muse Wonder, Grok 4.7, GPT-6.1 Terra, and Claude Sonnet 5.5."
    )
    for release in (earlier, r):
        table = release.federal_state_joint_accuracy.set_index("Model")
        named = release.joint_credit_accuracy_exceptions
        lower = table[["Federal within 10%", "State within 10%"]].min(axis=1)
        assert (table["Joint within 10%"] <= lower).all()
        assert set(named) == set(table.index[table["Joint within 10%"] == lower])
        assert all(name in release.joint_credit_accuracy_note for name in named)

    paper = (ROOT / "paper/index.qmd").read_text()
    assert "`{python} r.joint_credit_accuracy_note`" in paper
    assert "strictly lower for all but the top model" not in paper


def test_joint_credit_accuracy_prose_tracks_changed_table_exceptions():
    results = PaperResults()
    table = _release_20261220().federal_state_joint_accuracy.copy()
    table.loc[table["Model"] == "Claude Fable 5.1", "Joint within 10%"] = 89.0
    results.federal_state_joint_accuracy = table

    assert results.joint_credit_accuracy_exceptions == [
        "Claude Fable 5.2",
        "Gemini Neon",
        "GPT-6.1 Sol",
        "GPT-6.2 Astra",
        "GPT-6.3 Astra",
        "Gemini Hydrogen",
        "Gemini Helium",
        "GPT-6.2 Sol",
        "Claude Opus 5.5",
        "Gemini Carbon",
        "GPT-6 Astra",
        "GPT-5.6 Sol",
        "GPT-6 Sol",
        "Muse Wonder",
        "Grok 4.7",
        "GPT-6.1 Terra",
        "Claude Sonnet 5.5",
    ]
    assert (
        "except Claude Fable 5.2, Gemini Neon, GPT-6.1 Sol, GPT-6.2 Astra, "
        "GPT-6.3 Astra, Gemini Hydrogen, Gemini Helium, GPT-6.2 Sol, "
        "Claude Opus 5.5, Gemini Carbon, GPT-6 Astra, GPT-5.6 Sol, "
        "GPT-6 Sol, Muse Wonder, Grok 4.7, GPT-6.1 Terra, and Claude Sonnet 5.5."
        in results.joint_credit_accuracy_note
    )
    assert "Claude Fable 5.1" not in results.joint_credit_accuracy_note


def test_judge_provenance_is_frozen_in_the_manifest():
    """Every audited case names its judge model; all three judges are board rows."""
    prov = r.audit_judge_provenance
    roster = {row["model"] for row in r.model_stats}
    assert set(prov["by_judge"]) == {"claude-opus-5", "claude-opus-5-5", "gpt-5.6-sol"}
    # The Opus 5.5 judge id is the API id; its board row is claude-opus-5.5.
    assert {judge.replace("5-5", "5.5") for judge in prov["by_judge"]} <= roster
    assert (
        sum(entry["cases"] for entry in prov["by_judge"].values())
        == (prov["cases_judged"])
    )
    # The older judges' counts only fall from release to release, because Claude Opus
    # 5.5 judges a case again once a new model misses it or its reference changes. A
    # re-judged case with an adjudication keeps the replaced verdict under
    # judge_previous.
    before = _release_20261220().audit_judge_provenance
    assert before["cases_judged"] == 682
    counts = {"claude-opus-5": 82, "claude-opus-5-5": 348, "gpt-5.6-sol": 252}
    assert {k: v["cases"] for k, v in before["by_judge"].items()} == counts
    opus, sol, opus55 = (
        prov["by_judge"][judge]
        for judge in ("claude-opus-5", "gpt-5.6-sol", "claude-opus-5-5")
    )
    assert opus["cases"] <= counts["claude-opus-5"]
    assert sol["cases"] <= counts["gpt-5.6-sol"]
    assert opus["judged_on_utc"] == ["2026-09-05"]
    assert opus55["judged_on_utc"] == sorted(set(opus55["judged_on_utc"]))
    assert opus55["judged_on_utc"][-1] <= r.snapshot_date
    assert r.audit_case_count_fmt == f"{prov['cases_judged']:,}"
    assert r.audit_opus_judged_case_count_fmt == f"{opus['cases']:,}"
    assert r.audit_opus55_judged_case_count_fmt == f"{opus55['cases']:,}"
    assert r.audit_sol_judged_case_count_fmt == f"{sol['cases']:,}"


def test_joint_credit_table_orders_ties_deterministically():
    ids = {r.model_name(model): model for model in MODEL_DISPLAY_NAMES}
    for release in (_release_20261220(), r):
        table = release.federal_state_joint_accuracy
        rows = list(zip(table["Joint within 10%"], table["Model"], strict=True))
        # Ties break by model id: claude-fable-5.1 before gpt-6.1-sol before
        # gpt-6.2-astra. No two of the table's rates differ by less than it shows.
        assert rows == sorted(rows, key=lambda row: (-row[0], ids[row[1]]))
    table = _release_20261220().federal_state_joint_accuracy
    tied = table[table["Joint within 10%"] == 94.4]["Model"].tolist()
    assert tied == [
        "Claude Fable 5.1",
        "GPT-6.1 Sol",
        "GPT-6.2 Astra",
        "GPT-6.3 Astra",
    ]


# Release dashboard-data-20261220's commit: the last release that leaves these outputs
# out of scoring, and the base of the Claude Opus 5.6 and Sonnet 5.6 release.
RELEASE_20261220_COMMIT = "20fbbb33d9a0e6e46fa0e2ca2ab8385e570210a4"


@functools.cache
def _release_20261220() -> PaperResults:
    """PaperResults over release 20261220's own snapshot and annotations, read from git
    at its commit, so what it left out holds whatever a later release scores."""
    base = PaperResults()
    snapshot = "paper/snapshot/20260501"

    def blob(path: str) -> bytes:
        return _git_blob(path, RELEASE_20261220_COMMIT)

    base.manifest = json.loads(blob(f"{snapshot}/manifest.json"))
    run = f"{snapshot}/runs/{base.us_run_label}"
    base.serving_config = json.loads(blob(f"{snapshot}/model_serving_config.json"))
    base.dashboard = json.loads(gzip.decompress(blob(f"{run}/data.json.gz")))
    sidecar = json.loads(blob(f"{run}/reference_outputs.csv.meta.json"))
    base.reference_revisions = sidecar["revisions"]
    base.reference_readings = []
    with tempfile.TemporaryDirectory() as scratch:
        record = Path(scratch) / "reference_exclusions.json"
        record.write_bytes(blob(f"{run}/reference_exclusions.json"))
        base.reference_exclusions = load_reference_exclusions(record)
    rows = read_csv(io.BytesIO(blob(f"{run}/reference_outputs.csv")))
    base.frozen_references = {
        (row.scenario_id, row.variable): float(row.value)
        for row in rows.itertuples(index=False)
    }
    left_out = {(e["scenario_id"], e["variable"]) for e in base.reference_exclusions}
    base._reference_values = [
        value for key, value in base.frozen_references.items() if key not in left_out
    ]
    annotation_dir = base.manifest["audit_annotation_artifacts"]["path"]
    rows = blob(f"{annotation_dir}/us_audit_row_annotations.csv").decode()
    base._audit_rows = list(csv.DictReader(io.StringIO(rows)))
    return base


def test_the_snapshot_leaves_out_what_its_own_rulings_leave_out():
    """The release in the working tree, whichever it is. Release 20261220 left 143
    outputs out. A later one has a ruling for each that it returns or adds."""
    left_out = _release_20261220().excluded_output_count
    if r.engine_upgrade_date > _release_20261220().engine_upgrade_date:
        audit = ROOT / r.engine_upgrade_audit_dir
        rulings = json.loads((audit / "rulings.json").read_text())
        left_out += len(rulings["approved"]) - len(rulings["returned"])
    assert r.excluded_output_count == left_out
    assert r.scored_outputs_per_model == 1984 - left_out
    for stats in r.model_stats:
        assert stats["n"] == r.scored_outputs_per_model
    _check_excluded_rows_carry_their_exclusions_class(r)


def _check_excluded_rows_carry_their_exclusions_class(release: PaperResults) -> None:
    """No scored row carries a descriptive class; every excluded-output row carries its
    exclusion's class unless it never parsed or hit ceiling."""
    scored_sources = {
        row["failure_source"]
        for row in release._audit_rows
        if not release._is_excluded(row)
    }
    described = {"prompt_ambiguity", "reference_engine_defect", "reference_later_law"}
    assert not scored_sources & described
    for row in release._excluded_output_annotation_rows:
        assert row["failure_source"] in {
            *described,
            "parse_contract_failure",
            "budget_exhausted_at_ceiling",
        }


def test_release_20261220s_excluded_outputs_are_outside_its_audit_universe():
    r = _release_20261220()
    assert r.manifest["published_dashboard_artifact"]["tag"] == (
        "dashboard-data-20261220"
    )
    assert r.excluded_output_count == 143
    assert r.excluded_output_phrase == "143 outputs"
    assert r.excluded_output_households_phrase == "62 households"
    assert r.unlisted_input_exclusion_count == 136
    assert r.engine_defect_exclusion_count == 5
    assert r.engine_defect_root_cause_count == 3
    assert r.snap_engine_defect_exclusion_count == 1
    assert r.engine_defect_unflagged_count == 0
    # A manifest can't count more flagged defects than the record holds.
    results = PaperResults()
    results.audit_developer_adjudications = {
        "judge_flagged_by_reference_verdict": {"engine_defect": 6}
    }
    with pytest.raises(ValueError, match="counts 6 flagged engine defects, and the"):
        results.engine_defect_unflagged_count
    # The September 22 regenerations, made on policyengine-us 1.755.4; the
    # engine upgrade's own changes are counted separately below.
    assert r.regenerated_reference_count == 26
    assert r.regenerated_reference_household_count == 24
    assert r.regenerated_snap_reference_count == 13
    assert r.regenerated_by_convention_count == 23
    assert r.regenerated_by_upstream_fix_count == 15
    assert r.upstream_fixed_root_cause_count == 8
    assert (
        r.upstream_fix_prs_fmt == "#8839, #9162, #9301, #9313, #9318, #9363 and #9586"
    )
    assert r.excluded_outputs_by_input["meets_ssi_disability_criteria"] == 7
    assert (
        r.excluded_outputs_by_input["months_receiving_social_security_disability"] == 5
    )
    assert (
        r.excluded_outputs_by_input[
            "whether the prior-year deduction of the refunded state and local tax "
            "reduced federal tax (prior-year itemization, the income-versus-sales-tax "
            "election, SALT-cap headroom)"
        ]
        == 3
    )
    # The 2026-10-05 review's three inputs (the records' own text): the state
    # income tax in SALT alone for 022 and 081, with the Part B premium for
    # 114's federal output, the Part B premium alone for 114's Virginia
    # output, and the employer's deduction for the four payroll outputs.
    by_input = r.excluded_outputs_by_input
    salt = next(k for k in by_input if k.startswith("state income tax withheld"))
    part_b = next(k for k in by_input if k.startswith("Medicare enrollment"))
    payroll = next(k for k in by_input if k.startswith("whether the employer deducts"))
    assert by_input[salt] == 2
    assert by_input[f"{salt}; also {part_b}"] == 1
    assert by_input[part_b] == 1
    assert by_input[payroll] == 4
    assert by_input["county of residence (Indiana county income tax)"] == 2
    # Decision d2180's input (the record's own text).
    assert (
        by_input[
            "a qualifying Certificate of Rent Paid (mn_renters_credit_qualifying_crp)"
        ]
        == 1
    )
    assert r.scored_outputs_per_model_fmt == "1,841"
    assert r.total_outputs_per_model_fmt == "1,984"
    # Release 20260930's 2,111 rows on excluded outputs plus the 333 annotated
    # rows on the review's eight outputs (2,444 in release 20261006), moved by
    # release 20261010's exclusions, regenerations and Claude Haiku 5.5's rows
    # (2,212), then by release 20261013's ten restored outputs and Muse
    # Wonder's rows (1,843), then by Gemini 4 Argon's 35 and Muse Spark
    # 1.3's 37 rows on the same 49 outputs (1,915), then by GPT-6.1 Terra's 34
    # (1,949), then by Claude Fable 5.2's 31 and the 9 annotated rows on the
    # output decision d2180 excludes, then Ergo 1.0 (2,206), then release
    # 20261219's GPT-6.3 Astra and 93 additional unlisted-input exclusions (5,599),
    # then release 20261220's Gemini Helium (5,661).
    assert r.excluded_output_annotation_row_count == 5661
    # Release 20260930's 820 plus the review's 325 relabeled llm_error rows
    # (135 SALT, 45 Part B, 145 payroll); its eight parse failures stay.
    # 1,145 in release 20261006; 1,481 in release 20261013. Release 20261014
    # adds Gemini 4 Argon's 29 and Muse Spark 1.3's 30 rows on the
    # unlisted-input exclusions, and release 20261027 GPT-6.1 Terra's 27.
    # Release 20261111 adds Claude Fable 5.2's 27 and relabels the 8 llm_error
    # rows on the output decision d2180 excludes; Kimi K2.6's parse failure
    # there stays, the 39th excluded-output row without a descriptive class.
    # Release 20261206 adds Ergo 1.0's 29 unlisted-input rows (1,777).
    # Release 20261219 adds GPT-6.3 Astra and 93 unlisted-input exclusions
    # (5,057 prompt_ambiguity rows; 148 excluded rows without a descriptive
    # class: 131 parse_contract_failure + 17 budget_exhausted_at_ceiling).
    # Release 20261220 adds Gemini Helium's 57 unlisted-input rows (5,114).
    assert r.prompt_ambiguity_row_count == 5114
    assert (
        r.excluded_output_annotation_row_count - r.excluded_descriptive_row_count == 148
    )
    _check_excluded_rows_carry_their_exclusions_class(r)
    for stats in r.model_stats:
        assert stats["n"] == 1841


# The reference records, as committed and with a synthetic second upgrade
# (tests/second_engine_upgrade.py, mock data): the upgrade accessors must hold
# for any number of upgrades, keyed to the last, while every fact of the
# 2026-09-29 upgrade stays pinned to that revision.
RESULTS = {
    "working_tree": lambda: r,
    "second_upgrade": lambda: _second_upgrade_results(),
}


@functools.cache
def _second_upgrade_results() -> PaperResults:
    return paper_results_for(with_second_upgrade(release_20261006()))


@pytest.fixture(params=sorted(RESULTS))
def results(request) -> PaperResults:
    return RESULTS[request.param]()


def test_engine_upgrade_counts_come_from_the_reference_sidecar(results):
    """The September 29 move to policyengine-us 2.15.17, as the reference
    sidecar's 2026-09-29 engine_upgrade revision records it (reference_audit/
    2026-09-28/README.md tabulates the same changes), whatever upgrades
    follow it."""
    upgrade = results.september_upgrade
    assert results.engine_upgrades[0] is upgrade
    assert results.engine_upgrade_on("2026-09-29") is upgrade
    assert results.engine_upgrade_to("2.15.17") is upgrade
    assert upgrade.engine_version == "2.15.17"
    assert upgrade.previous_engine_version == "1.755.4"
    assert upgrade.date == "2026-09-29"
    assert results.policyengine_version == "6.1.2"
    assert results.publication_check_policyengine_us_version == "2.17.0"
    # Every changed output lands in exactly one of the groups.
    assert (
        upgrade.scored_change_count
        + upgrade.within_tolerance_count
        + upgrade.new_exclusion_count
        + upgrade.restored_count
        == len(upgrade.changes)
        == 9
    )
    # Four scored references move beyond the exact-match tolerance: 008 NJ
    # and 082 NY refundable credits, 013 AZ SNAP and 028 PA reduced-price
    # meals (a 0/1 flag, so any change counts).
    assert upgrade.scored_change_count == 4
    # 078 and 117 state income tax move by under $1.
    assert upgrade.within_tolerance_count == 2
    # 033, 078 and 117 federal income tax leave scoring.
    assert upgrade.new_exclusion_count == 3
    assert upgrade.restored_count == 0
    assert upgrade.rechecked_count == 19
    # Excluded when the upgrade began: release 20260922c's 52, all on 1.755.4;
    # once it was decided, also the three above and the audit's (final_
    # actions.json audit_exclusions: scenario_023 head Medicaid).
    assert len(upgrade.excluded_before) == 52
    assert len(upgrade.excluded) == 56
    changes = {(c["scenario_id"], c["variable"]): c for c in upgrade.changes}
    assert {
        key: (change["previous"], change["regenerated"])
        for key, change in changes.items()
        if key
        in {
            ("scenario_008", "state_refundable_credits"),
            ("scenario_013", "snap"),
            ("scenario_028", "reduced_price_school_meals_eligible"),
            ("scenario_082", "state_refundable_credits"),
        }
    } == {
        ("scenario_008", "state_refundable_credits"): (
            pytest.approx(5342.40, abs=0.005),
            pytest.approx(5842.40, abs=0.005),
        ),
        ("scenario_013", "snap"): (0.0, 240.0),
        ("scenario_028", "reduced_price_school_meals_eligible"): (1.0, 0.0),
        ("scenario_082", "state_refundable_credits"): (650.5, 667.0),
    }
    rechecked = upgrade.rechecked[0]
    assert upgrade.rechecked_value(rechecked) == rechecked["value_on_2_15_17"]


def test_engine_upgrade_accessors_follow_the_last_upgrade(results):
    """The engine_upgrade_* accessors, the reference engine and the previous
    engine come from the sidecar's last upgrade and its own
    previous_engine_version, the engine the upgrade before it moved to."""
    upgrades = results.engine_upgrades
    last = upgrades[-1]
    assert results.last_engine_upgrade is last
    assert results.engine_upgrade_count == len(upgrades)
    assert results.engine_upgrade_revision is last.revision
    assert results.reference_revisions[-1] is last.revision
    assert results.policyengine_us_version == last.engine_version
    assert results.previous_policyengine_us_version == last.previous_engine_version
    for before, after in zip(upgrades, upgrades[1:]):
        assert after.previous_engine_version == before.engine_version
    # The revision and the rebuild carry the last upgrade's UTC day.
    assert (
        results.engine_upgrade_date
        == last.date
        == last.revision["date"]
        == results.reference_rebuilt_date
    )
    assert results.engine_upgrade_partition == last.partition
    assert results.engine_upgrade_scored_change_count == last.scored_change_count
    assert results.engine_upgrade_within_tolerance_count == (
        last.within_tolerance_count
    )
    assert results.engine_upgrade_new_exclusion_count == last.new_exclusion_count
    assert results.engine_upgrade_restored_count == last.restored_count
    assert results.engine_upgrade_rechecked_count == len(
        last.revision["excluded_outputs_rechecked"]
    )
    # A ruling's own change is no change of the move.
    moved = [x for x in last.revision["changed"] if not is_correction(x)]
    assert sum(len(group) for group in last.partition.values()) == len(moved)
    # Excluded outputs keep the values they were decided on, each on an
    # engine the references were on; the counts cover every record.
    by_engine = results.excluded_outputs_by_engine_version
    chain = [upgrades[0].previous_engine_version] + [u.engine_version for u in upgrades]
    assert set(by_engine) <= set(chain)
    assert list(by_engine) == [v for v in chain if v in by_engine]
    assert sum(by_engine.values()) == results.excluded_output_count
    assert results.excluded_outputs_on_reference_engine_count == by_engine.get(
        last.engine_version, 0
    )
    assert results.excluded_outputs_on_previous_engine_count == by_engine.get(
        last.previous_engine_version, 0
    )


def test_each_upgrade_changes_no_output_it_kept_excluded(results):
    """Rule 5: an output excluded before an upgrade and after it keeps the
    value it was decided on, so no upgrade lists it as changed; an output an
    upgrade restores was excluded before it and is not after."""
    for upgrade in results.engine_upgrades:
        kept = upgrade.excluded_before & upgrade.excluded
        assert not kept & {(c["scenario_id"], c["variable"]) for c in upgrade.changes}
        assert upgrade.restored <= upgrade.excluded_before - upgrade.excluded


def test_the_release_on_2_15_17_counts_excluded_outputs_by_engine():
    """Release 20261006, the last on policyengine-us 2.15.17, read from git:
    52 excluded outputs keep 1.755.4 values, and 12 keep 2.15.17 values (the
    three the upgrade added, the audit's scenario_023 head Medicaid and the
    2026-10-05 review's eight)."""
    base = _release_20261006()
    assert base.policyengine_us_version == "2.15.17"
    assert base.last_engine_upgrade.revision == r.september_upgrade.revision
    assert base.excluded_output_count == 64
    assert base.excluded_outputs_by_engine_version == {"1.755.4": 52, "2.15.17": 12}
    assert base.excluded_outputs_on_previous_engine_count == 52
    assert base.excluded_outputs_on_reference_engine_count == 12
    assert base.excluded_outputs_by_engine_version_phrase == (
        "52 computed with policyengine-us 1.755.4, 12 with 2.15.17"
    )
    # The 2026-10-05 review's counts rebuild from the release's own records.
    assert base.review_scored_before_count == 1928
    assert base.excluded_before_review_keys == r.excluded_before_review_keys


def test_the_second_upgrade_fixture_partitions_by_its_own_records():
    """On the synthetic second upgrade (mock data), the last upgrade's groups
    are its own: a scored move, a move within the tolerance, a new exclusion on
    the new engine and a restored 1.755.4 exclusion. The 2026-09-29 upgrade's
    groups do not move, though a record decided after it now excludes one of
    its scored changes and the restored record has left the record."""
    from tests import second_engine_upgrade as mock

    results = _second_upgrade_results()
    last = results.last_engine_upgrade
    assert results.engine_upgrade_count == 2
    assert results.policyengine_us_version == mock.MOCK_ENGINE
    assert results.previous_policyengine_us_version == "2.15.17"

    def keys(group):
        return [(c["scenario_id"], c["variable"]) for c in last.partition[group]]

    assert keys("scored_changes") == [mock.MOCK_SCORED]
    assert keys("within_tolerance") == [mock.MOCK_WITHIN]
    assert keys("new_exclusions") == [mock.MOCK_NEW_EXCLUSION]
    assert keys("restored") == [mock.MOCK_RESTORED]
    assert last.restored == {mock.MOCK_RESTORED}
    assert mock.MOCK_RESTORED in last.excluded_before
    assert mock.MOCK_RESTORED not in last.excluded
    assert mock.MOCK_LATER_RECORD in last.excluded_before & last.excluded
    assert results.engine_upgrade_rechecked_count == 2
    assert {
        (rec["scenario_id"], rec["variable"]): last.rechecked_value(rec)
        for rec in last.rechecked
    } == mock.MOCK_RECHECKED_VALUES
    # Three engines behind the excluded outputs' values: the restored 1.755.4
    # record leaves, the 2026-10-06 record joins 2.15.17's, and the new
    # exclusion is on the new engine.
    assert results.excluded_outputs_by_engine_version == {
        "1.755.4": 51,
        "2.15.17": 13,
        mock.MOCK_ENGINE: 1,
    }
    assert results.excluded_outputs_by_engine_version_phrase == (
        f"51 computed with policyengine-us 1.755.4, 13 with 2.15.17, "
        f"1 with {mock.MOCK_ENGINE}"
    )
    assert results.excluded_outputs_on_previous_engine_count == 13
    assert results.excluded_outputs_on_reference_engine_count == 1
    september = results.september_upgrade
    assert september.partition == r.september_upgrade.partition
    assert september.excluded == r.september_upgrade.excluded
    assert september.excluded_before == r.september_upgrade.excluded_before
    # The 2026-10-05 review's counts read the record and the references as
    # they stood at the review.
    assert results.review_exclusion_keys == r.review_exclusion_keys
    assert results.excluded_before_review_keys == r.excluded_before_review_keys
    assert results.review_scored_before_count == r.review_scored_before_count
    assert results.review_sweep_partition == r.review_sweep_partition
    assert results.references_as_of(REVIEW_DATE) == release_20261006().references
    assert r.references_as_of(REVIEW_DATE) == release_20261006().references


def test_engine_upgrade_lookups_refuse_a_missing_or_ambiguous_upgrade():
    with pytest.raises(ValueError, match="no engine_upgrade revision dated"):
        r.engine_upgrade_on("2026-01-01")
    with pytest.raises(ValueError, match="no engine_upgrade revision to"):
        r.engine_upgrade_to("9.9.9")


def test_disability_section_counts_come_from_the_frozen_scenarios():
    assert r.benchmark_person_count == 177
    assert r.disabled_person_count == 33
    # The paper says no benchmark person carries a program-specific
    # disability determination; only the general flag reaches the prompt.
    assert r.program_disability_input_count == 0


def test_dataset_build_is_the_one_the_households_came_from():
    """The paper names the certified build the scenario draw sampled and the
    population weights use; the reference runtime's default dataset, which the
    manifest records under reference_output_refresh, is a later build that no
    household reference reads."""
    import json

    weights = json.loads((ROOT / "policybench/population_weights.json").read_text())
    source = weights["countries"]["us"]["metadata"]["source_dataset_uri"]
    assert r.dataset_id == "populace_us_2024"
    assert r.dataset_build_id == "populace-us-2024-5da5a95-20260611"
    assert r.dataset_uri == source
    assert (
        r.manifest["reference_output_refresh"]["policyengine_us_data_build_id"]
        != r.dataset_build_id
    )


_AMOUNT_OUTPUTS = (
    "snap",
    "state_refundable_credits",
    "federal_income_tax_before_refundable_credits",
)
_FLAG_OUTPUTS = (
    "reduced_price_school_meals_eligible",
    "free_school_meals_eligible",
)


@st.composite
def _upgrade_revisions(draw):
    """A synthetic engine-upgrade revision and exclusion record: changes to
    amount and 0/1 outputs, some of them to outputs the record excludes."""
    keys = draw(
        st.lists(
            st.tuples(
                st.integers(min_value=0, max_value=40).map(
                    lambda n: f"scenario_{n:03d}"
                ),
                st.sampled_from(_AMOUNT_OUTPUTS + _FLAG_OUTPUTS),
            ),
            max_size=30,
        )
    )
    changes = []
    for scenario_id, variable in keys:
        if variable in _FLAG_OUTPUTS:
            previous = draw(st.sampled_from((0.0, 1.0)))
            regenerated = draw(st.sampled_from((0.0, 1.0)))
        else:
            previous = draw(st.floats(0, 1e5, allow_nan=False))
            regenerated = previous + draw(
                st.one_of(st.floats(-2, 2, allow_nan=False), st.floats(-1e4, 1e4))
            )
        changes.append(
            {
                "scenario_id": scenario_id,
                "variable": variable,
                "previous": previous,
                "regenerated": regenerated,
            }
        )
    excluded = draw(st.sets(st.sampled_from(keys)) if keys else st.just(set())) | draw(
        st.sets(
            st.tuples(st.just("scenario_999"), st.sampled_from(_AMOUNT_OUTPUTS)),
            max_size=3,
        )
    )
    others = sorted(set(keys) - excluded)
    restored = draw(st.sets(st.sampled_from(others)) if others else st.just(set()))
    return changes, excluded, restored


@settings(max_examples=300, deadline=None)
@given(_upgrade_revisions())
def test_engine_upgrade_partition_is_exact_and_disjoint(revision):
    """Invariant: every change lands in exactly one group; new exclusions are
    the changes to excluded outputs, restorations the changes to outputs the
    upgrade returned to scoring; a scored change lies beyond the exact-match
    tolerance ($1, or any change of a 0/1 flag) and a within-tolerance change
    inside it."""
    from policybench.paper_results import partition_engine_upgrade_changes

    changes, excluded, restored = revision
    partition = partition_engine_upgrade_changes(changes, excluded, restored)
    assert set(partition) == {
        "scored_changes",
        "within_tolerance",
        "new_exclusions",
        "restored",
    }
    placed = [id(change) for group in partition.values() for change in group]
    assert sorted(placed) == sorted(id(change) for change in changes)
    assert len(placed) == len(set(placed)) == len(changes)
    for change in partition["new_exclusions"]:
        assert (change["scenario_id"], change["variable"]) in excluded
    for change in partition["restored"]:
        assert (change["scenario_id"], change["variable"]) in restored
    for name in ("scored_changes", "within_tolerance"):
        for change in partition[name]:
            key = (change["scenario_id"], change["variable"])
            assert key not in excluded and key not in restored
            # As they are written, like the scorer: a float's difference rounds.
            new, old = (Fraction(str(change[k])) for k in ("regenerated", "previous"))
            moved = abs(new - old)
            limit = 1 if change["variable"] in _AMOUNT_OUTPUTS else 0
            assert (moved > limit) == (name == "scored_changes")
    # Without restorations the partition is the three groups it always was.
    if not restored:
        assert partition["restored"] == []
        assert partition == partition_engine_upgrade_changes(changes, excluded)


def test_engine_upgrade_partition_refuses_an_output_both_excluded_and_restored():
    from policybench.paper_results import partition_engine_upgrade_changes

    change = {
        "scenario_id": "scenario_001",
        "variable": "snap",
        "previous": 0.0,
        "regenerated": 10.0,
    }
    key = ("scenario_001", "snap")
    with pytest.raises(ValueError, match="both excluded and restored"):
        partition_engine_upgrade_changes([change], {key}, {key})


_DAY = st.integers(min_value=1, max_value=28)


def _day(n: int) -> str:
    return f"2026-10-{n:02d}"


@st.composite
def _exclusion_histories(draw):
    """A random reference history: engine upgrades on distinct days, exclusion
    records decided on any day, some of them removed by a later upgrade that
    lists the removed record, as an engine fix or as a ruling's return, and
    convention revisions in between. Returns the sidecar revisions, the exclusion
    record left at the end, and for each upgrade the outputs excluded just before
    it, those excluded once it was decided, those an engine fix restored and
    those a ruling returned."""
    days = sorted(draw(st.sets(_DAY, min_size=1, max_size=4)))
    outputs = draw(
        st.lists(
            st.integers(min_value=0, max_value=60).map(
                lambda n: (f"scenario_{n:03d}", "snap")
            ),
            unique=True,
            max_size=25,
        )
    )
    records = []
    for key in outputs:
        decided = draw(_DAY)
        later = [i for i, day in enumerate(days) if day > decided]
        removed_by = draw(st.sampled_from([None, *later]))
        record = {
            "scenario_id": key[0],
            "variable": key[1],
            "decided_on": _day(decided),
        }
        record["removal"] = draw(
            st.sampled_from(["regenerated_exclusions", "returned_exclusions"])
        )
        records.append((record, removed_by))

    def removed(index: int, name: str) -> list[dict]:
        return [
            {
                "scenario_id": record["scenario_id"],
                "variable": record["variable"],
                "record": record,
            }
            for record, removed_by in records
            if removed_by == index and record["removal"] == name
        ]

    revisions = []
    for index, day in enumerate(days):
        if draw(st.booleans()):
            revisions.append({"kind": "convention", "date": _day(day), "changed": []})
        revisions.append(
            {
                "kind": "engine_upgrade",
                "date": _day(day),
                "engine_version": f"policyengine-us 2.{index + 1}.0",
                "previous_engine_version": f"policyengine-us 2.{index}.0",
                "excluded_outputs_rechecked": [],
                "regenerated_exclusions": removed(index, "regenerated_exclusions"),
                "returned_exclusions": removed(index, "returned_exclusions"),
                "changed": [],
            }
        )
    current = [record for record, removed_by in records if removed_by is None]
    truth = []
    for index, day in enumerate(days):
        date = _day(day)
        before = {
            (rec["scenario_id"], rec["variable"])
            for rec, removed_by in records
            if rec["decided_on"] < date and (removed_by is None or removed_by >= index)
        }
        after = {
            (rec["scenario_id"], rec["variable"])
            for rec, removed_by in records
            if rec["decided_on"] <= date and (removed_by is None or removed_by > index)
        }
        restored, returned = (
            {(item["scenario_id"], item["variable"]) for item in removed(index, name)}
            for name in ("regenerated_exclusions", "returned_exclusions")
        )
        truth.append((before, after, restored, returned))
    return revisions, current, truth


@settings(max_examples=300, deadline=None)
@given(_exclusion_histories())
def test_each_upgrade_sees_the_exclusion_record_as_it_stood(history):
    """Invariant: from the sidecar and the exclusion record left at the end,
    each upgrade recovers the outputs excluded just before it and once it was
    decided, whatever later upgrades restored and whatever later records
    added; a record decided after an upgrade never counts at that upgrade."""
    from policybench.paper_results import engine_upgrades_from

    revisions, current, truth = history
    upgrades = engine_upgrades_from(revisions, current)
    assert [u.revision for u in upgrades] == [
        rev for rev in revisions if rev["kind"] == "engine_upgrade"
    ]
    for upgrade, (before, after, restored, returned) in zip(
        upgrades, truth, strict=True
    ):
        assert upgrade.excluded_before == before
        assert upgrade.excluded == after
        assert upgrade.restored == restored
        assert upgrade.returned == returned
        assert restored | returned <= upgrade.excluded_before - upgrade.excluded


def test_an_upgrade_that_changes_an_output_it_kept_excluded_is_refused():
    """Rule 5: an excluded output keeps the value it was decided on, so an
    upgrade whose changed list moves an output excluded before and after it is
    refused rather than counted as a new exclusion."""
    from policybench.paper_results import engine_upgrades_from

    record = {
        "scenario_id": "scenario_001",
        "variable": "snap",
        "decided_on": "2026-09-22",
    }
    change = {
        "scenario_id": "scenario_001",
        "variable": "snap",
        "previous": 10.0,
        "regenerated": 20.0,
    }
    revision = {
        "kind": "engine_upgrade",
        "date": "2026-09-29",
        "engine_version": "policyengine-us 2.15.17",
        "previous_engine_version": "policyengine-us 1.755.4",
        "changed": [change],
    }
    (upgrade,) = engine_upgrades_from([revision], [record])
    with pytest.raises(ValueError, match="changes outputs it kept excluded"):
        upgrade.partition
    # Decided on the upgrade's day, the same change is a new exclusion.
    (upgrade,) = engine_upgrades_from(
        [revision], [{**record, "decided_on": "2026-09-29"}]
    )
    assert upgrade.partition["new_exclusions"] == [change]


def test_engine_upgrades_refuse_a_broken_engine_chain():
    from policybench.paper_results import engine_upgrades_from

    revisions = [
        {
            "kind": "engine_upgrade",
            "date": "2026-09-29",
            "engine_version": "policyengine-us 2.15.17",
            "previous_engine_version": "policyengine-us 1.755.4",
            "changed": [],
        },
        {
            "kind": "engine_upgrade",
            "date": "2026-10-09",
            "engine_version": "policyengine-us 2.37.2",
            "previous_engine_version": "policyengine-us 2.17.0",
            "changed": [],
        },
    ]
    with pytest.raises(ValueError, match="does not start from"):
        engine_upgrades_from(revisions, [])


@st.composite
def _reference_histories(draw):
    """Initial references and dated revisions that each change some of them,
    with the references after each date."""
    keys = [(f"scenario_{n:03d}", "snap") for n in range(8)]
    values = {key: draw(st.floats(0, 1e5, allow_nan=False)) for key in keys}
    days = sorted(draw(st.lists(_DAY, min_size=1, max_size=5)))
    snapshots = {_day(0): dict(values)}
    revisions = []
    for day in days:
        changed = []
        for key in draw(st.lists(st.sampled_from(keys), unique=True, max_size=4)):
            regenerated = draw(st.floats(0, 1e5, allow_nan=False))
            changed.append(
                {
                    "scenario_id": key[0],
                    "variable": key[1],
                    "previous": values[key],
                    "regenerated": regenerated,
                }
            )
            values[key] = regenerated
        revisions.append(
            {"kind": "engine_upgrade", "date": _day(day), "changed": changed}
        )
        snapshots[_day(day)] = dict(values)
    return revisions, values, snapshots


@settings(max_examples=200, deadline=None)
@given(_reference_histories())
def test_references_as_of_undo_every_later_revision(history):
    """Invariant: the references as of a date are the current references with
    every later revision's changes undone, newest first; as of the last
    revision's date they are the current references."""
    from policybench.paper_results import references_as_of

    revisions, current, snapshots = history
    for date, snapshot in snapshots.items():
        assert references_as_of(current, revisions, date) == snapshot


def test_references_as_of_refuse_a_revision_the_references_do_not_match():
    from policybench.paper_results import references_as_of

    key = ("scenario_000", "snap")
    revision = {
        "kind": "engine_upgrade",
        "date": "2026-10-09",
        "changed": [
            {
                "scenario_id": key[0],
                "variable": key[1],
                "previous": 1.0,
                "regenerated": 2.0,
            }
        ],
    }
    with pytest.raises(ValueError, match="does not end at"):
        references_as_of({key: 3.0}, [revision], "2026-10-05")


_VERSIONS = st.tuples(st.integers(0, 3), st.integers(0, 200), st.integers(0, 30)).map(
    lambda parts: ".".join(map(str, parts))
)


@settings(max_examples=300, deadline=None)
@given(st.dictionaries(_VERSIONS, st.integers(1, 2000), max_size=5))
def test_excluded_outputs_by_engine_phrase_names_each_engine_once(counts):
    """Invariant: the phrase has one clause per engine, oldest release first by
    version number (not string order), whose counts are the given ones; only
    the first clause names policyengine-us."""
    from policybench.paper_results import engine_version_count_phrase

    phrase = engine_version_count_phrase(counts)
    if not counts:
        assert phrase == ""
        return
    clauses = phrase.split(", ")
    parsed = [
        re.fullmatch(r"([\d,]+) computed with policyengine-us ([\d.]+)", clauses[0])
    ]
    parsed += [re.fullmatch(r"([\d,]+) with ([\d.]+)", c) for c in clauses[1:]]
    assert all(parsed), clauses
    versions = [m.group(2) for m in parsed]
    assert versions == sorted(counts, key=lambda v: tuple(map(int, v.split("."))))
    assert [int(m.group(1).replace(",", "")) for m in parsed] == [
        counts[v] for v in versions
    ]


# --- The 2026-10-05 review of release dashboard-data-20260930 -----------------

# Release dashboard-data-20260930's commit (#187), the base the review read and
# the next release builds on (docs/release_20261006/spec.json). CI checks out
# full history.
BASE_COMMIT = "8b4c0ca146bb6f66deba6ce24009d49d70d92df2"


def _git_blob(path: str, commit: str = BASE_COMMIT) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{commit}:{path}"],
        capture_output=True,
    )
    assert result.returncode == 0, (
        f"cannot read {path} at {commit[:12]} (fetch full history): "
        f"{result.stderr.decode().strip()}"
    )
    return result.stdout


@functools.cache
def _release_20260930() -> PaperResults:
    """PaperResults over release 20260930's own committed artifacts, read from
    git at its commit: manifest, payload, exclusion record and annotations."""
    base = PaperResults()
    run = f"paper/snapshot/20260501/runs/{r.us_run_label}"
    base.manifest = json.loads(_git_blob("paper/snapshot/20260501/manifest.json"))
    base.dashboard = json.loads(gzip.decompress(_git_blob(f"{run}/data.json.gz")))
    with tempfile.TemporaryDirectory() as scratch:
        record = Path(scratch) / "reference_exclusions.json"
        record.write_bytes(_git_blob(f"{run}/reference_exclusions.json"))
        base.reference_exclusions = load_reference_exclusions(record)
    annotation_dir = base.manifest["audit_annotation_artifacts"]["path"]
    rows = _git_blob(f"{annotation_dir}/us_audit_row_annotations.csv").decode()
    base._audit_rows = list(csv.DictReader(io.StringIO(rows)))
    return base


# Release dashboard-data-20261006's commit (#202): the last release whose
# references are on policyengine-us 2.15.17, before the next release moves them.
RELEASE_20261006_COMMIT = "9ce4ade8382962a9134860c23f56d92509b5e57f"


@functools.cache
def _release_20261006() -> PaperResults:
    """PaperResults over release 20261006's reference records, read from git
    at its commit: manifest, sidecar revisions, exclusions and references."""
    run = f"paper/snapshot/20260501/runs/{r.us_run_label}"

    def blob(path: str) -> bytes:
        return _git_blob(path, RELEASE_20261006_COMMIT)

    base = PaperResults()
    base.manifest = json.loads(blob("paper/snapshot/20260501/manifest.json"))
    base.reference_revisions = json.loads(
        blob(f"{run}/reference_outputs.csv.meta.json")
    )["revisions"]
    with tempfile.TemporaryDirectory() as scratch:
        record = Path(scratch) / "reference_exclusions.json"
        record.write_bytes(blob(f"{run}/reference_exclusions.json"))
        base.reference_exclusions = load_reference_exclusions(record)
    # Parsed with pandas, as paper_results parses the frozen references (its
    # float parser differs from float() in the last place for three values,
    # which the review sweeps' exact baseline checks would refuse).
    rows = read_csv(io.BytesIO(blob(f"{run}/reference_outputs.csv")))
    base.frozen_references = {
        (row.scenario_id, row.variable): float(row.value)
        for row in rows.itertuples(index=False)
    }
    return base


@functools.cache
def _release_20261006_full() -> PaperResults:
    """PaperResults over every release 20261006 artifact these tests read,
    from git at its commit: the reference records (_release_20261006) and its
    manifest, payload, serving configuration, row annotations and
    adjudication record. Its own differential tests run on it, since the
    working tree holds a later release."""
    base = _release_20261006()
    run = f"paper/snapshot/20260501/runs/{r.us_run_label}"

    def blob(path: str) -> bytes:
        return _git_blob(path, RELEASE_20261006_COMMIT)

    base.dashboard = json.loads(gzip.decompress(blob(f"{run}/data.json.gz")))
    base.serving_config = json.loads(
        blob("paper/snapshot/20260501/model_serving_config.json")
    )
    annotation_dir = base.manifest["audit_annotation_artifacts"]["path"]
    rows = blob(f"{annotation_dir}/us_audit_row_annotations.csv").decode()
    base._audit_rows = list(csv.DictReader(io.StringIO(rows)))
    record = json.loads(blob(f"{annotation_dir}/us_adjudications.json"))
    base.review_adjudications = [
        entry
        for entry in record["adjudications"]
        if entry.get("adjudicated_on") == REVIEW_DATE
    ]
    return base


def test_release_20260930s_own_counts_rebuild_from_git():
    """The counts these tests pinned for release 20260930, recomputed from its
    committed artifacts rather than from the working tree."""
    base = _release_20260930()
    assert base.manifest["published_dashboard_artifact"]["tag"] == (
        "dashboard-data-20260930"
    )
    assert base.excluded_output_count == 56
    assert base.excluded_output_households_phrase == "39 households"
    assert base.unlisted_input_exclusion_count == 28
    assert base.engine_defect_exclusion_count == 28
    assert base.excluded_outputs_by_engine_version == {"1.755.4": 52, "2.15.17": 4}
    assert {row["n"] for row in base.model_stats} == {1928}
    assert base.audit_annotated_row_count == 7_860
    assert base.exact_match_miss_count == 7_856
    assert base.annotated_exact_miss_count == 7_856
    assert base.annotated_exact_hit_count == 4
    assert base.unannotated_below_full_bounded_score_count == 2_107
    assert base.parse_contract_failure_counts == Counter(
        {"kimi-k2.6": 390, "glm-5.2": 133, "glm-5.3": 71, "kimi-k3": 58}
    )
    assert base.excluded_output_annotation_row_count == 2_111
    assert base.prompt_ambiguity_row_count == 820
    assert base.audit_developer_adjudications["cases"] == 69
    assert base.model_response_date == "2026-06-12 to 2026-09-30"


def test_the_review_moves_the_paper_counts_by_its_eight_outputs_alone():
    """Differential: each count the paper renders is release 20260930's,
    computed from its own committed files, moved by exactly the rows on the
    outputs the review excluded. Release 20261006's own files, from git: the
    working tree holds a later release."""
    r = _release_20261006_full()
    base = _release_20260930()
    review = r.review_exclusion_keys
    assert len(review) == 8
    assert r._excluded_output_keys == base._excluded_output_keys | review
    assert not base._excluded_output_keys & review

    def on_review(rows):
        return [row for row in rows if (row["scenario_id"], row["variable"]) in review]

    # The base scored those rows; the payload keeps them, unscored.
    base_rows = on_review(base._scored_prediction_rows)
    assert len(base_rows) == 8 * r.n_models
    assert all(row["scored"] is False for row in on_review(r._scenario_prediction_rows))
    misses = {r._prediction_row_key(row) for row in base_rows if row["exact"] < 100}
    hits_below_full = {
        r._prediction_row_key(row)
        for row in base_rows
        if row["exact"] == 100 and row["boundedScore"] < 100
    }
    annotated = {r._prediction_row_key(row) for row in on_review(base._audit_rows)}
    assert annotated == misses

    assert r.audit_annotated_row_count == base.audit_annotated_row_count - len(
        annotated
    )
    assert r.exact_match_miss_count == base.exact_match_miss_count - len(misses)
    assert r.annotated_exact_hit_count == base.annotated_exact_hit_count
    assert r.unannotated_below_full_bounded_score_count == (
        base.unannotated_below_full_bounded_score_count - len(hits_below_full)
    )
    parse_failures = Counter(
        row["model"]
        for row in base_rows
        if row.get("failureSource") == "parse_contract_failure"
    )
    assert r.parse_contract_failure_counts == (
        base.parse_contract_failure_counts - parse_failures
    )
    assert sum(parse_failures.values()) == 8
    assert r.excluded_output_annotation_row_count == (
        base.excluded_output_annotation_row_count + len(annotated)
    )
    # Every annotated miss on the eight is relabeled to the exclusion's class
    # except the answers that never parsed.
    assert r.prompt_ambiguity_row_count == (
        base.prompt_ambiguity_row_count + len(annotated) - 8
    )
    assert r.excluded_output_count == base.excluded_output_count + 8
    assert r.unlisted_input_exclusion_count == base.unlisted_input_exclusion_count + 8
    assert r.engine_defect_exclusion_count == base.engine_defect_exclusion_count
    assert r.audit_developer_adjudications["cases"] == (
        base.audit_developer_adjudications["cases"] + len(r.review_adjudications)
    )
    assert r.n_scored_outputs == base.n_scored_outputs - 8


def test_the_review_sweeps_move_exactly_the_records_the_review_added():
    """The review's records are what its sweeps moved: every output a sweep
    moves beyond the tolerance is one of its eight records or was already
    excluded, and no still-scored output moves by any amount."""
    assert r.review_date == REVIEW_DATE == "2026-10-05"
    assert r.review_sweep_count == len(REVIEW_SWEEPS) == 3
    assert r.review_sweep_count_word == "three"
    assert r.review_new_exclusion_count == 8
    # Release 20261220's decisions on them, which leave the record once they return.
    held = json.loads(
        _git_blob(
            f"annotations/{r.us_run_label}/us_adjudications.json",
            RELEASE_20261220_COMMIT,
        )
    )["adjudications"]
    assert sum(entry.get("adjudicated_on") == REVIEW_DATE for entry in held) == 8
    assert len(r.review_adjudications) == len(
        r.review_exclusion_keys & r._excluded_output_keys
    )
    assert r.review_new_exclusion_count_word == "eight"
    # The review ran on the engine the 2026-09-29 upgrade moved to, the
    # reference engine then, whatever engine later releases move to.
    assert r.review_exclusion_engine_version == r.september_upgrade.engine_version
    assert set(r.review_newly_excluded_moved_outputs) == r.review_exclusion_keys
    assert r.review_sweep_partition["scored_beyond_tolerance"] == []
    assert r.review_sweep_partition["scored_within_tolerance"] == []
    assert r.review_still_scored_moves_phrase == "no output that is still scored"
    federal = "federal_income_tax_before_refundable_credits"
    assert r.review_already_excluded_moved_outputs == [
        ("scenario_078", federal),
        ("scenario_120", federal),
    ]
    assert r.review_already_excluded_moved_count_word == "two"
    assert r.review_sweep_moved_outputs("salt_withholding") == [
        ("scenario_022", federal),
        ("scenario_078", federal),
        ("scenario_081", federal),
        ("scenario_114", federal),
        ("scenario_120", federal),
    ]
    assert r.review_sweep_moved_count_word("salt_withholding") == "five"
    assert r.review_sweep_newly_excluded_count_word("salt_withholding") == "three"
    assert r.review_sweep_already_excluded_count_word("salt_withholding") == "two"
    assert r.review_sweep_moved_outputs("medicare_part_b") == [
        ("scenario_114", federal),
        ("scenario_114", "state_income_tax_before_refundable_credits"),
    ]
    assert r.review_sweep_moved_household_count_word("medicare_part_b") == "one"
    assert r.review_sweep_moved_outputs("payroll_optional_shares") == [
        (f"scenario_{n}", "payroll_tax") for n in ("032", "043", "081", "082")
    ]
    assert r.review_sweep_moved_count_word("payroll_optional_shares") == "four"
    assert r.review_sweep_newly_excluded_count_word("payroll_optional_shares") == (
        "four"
    )


def test_the_review_swept_release_20260930s_references_and_exclusions():
    """Each sweep covers every output, carries release 20260930's exclusions
    and references, and its baseline reproduces every reference that release
    scored (the paper's count)."""
    base = _release_20260930()
    assert r.excluded_before_review_keys == base._excluded_output_keys
    assert r.review_scored_before_count == 1_984 - 56 == 1_928
    assert r.review_scored_before_count_fmt == "1,928"
    for name, frame in r.review_sweep_rows.items():
        assert len(frame) == 1_984, name
        recorded = {
            (row.scenario_id, row.variable)
            for row in frame.itertuples(index=False)
            if row.excluded
        }
        assert recorded == base._excluded_output_keys, name


def test_the_review_records_quote_their_sweeps_values():
    """Each record's frozen value is the sweep's reference, and its
    alternative is a value one of its sweeps computed for that output."""
    values: dict[tuple[str, str], list[float]] = {}
    references: dict[tuple[str, str], float] = {}
    for name, (_, baseline, readings) in REVIEW_SWEEPS.items():
        for row in r.review_sweep_rows[name].itertuples(index=False):
            key = (row.scenario_id, row.variable)
            references[key] = float(row.reference)
            values.setdefault(key, []).extend(
                float(getattr(row, reading)) for reading in readings
            )
    for record in r.review_exclusions:
        key = (record["scenario_id"], record["variable"])
        assert record["frozen_value"] == pytest.approx(references[key], abs=0.005)
        assert any(
            record["alternative_value"] == pytest.approx(value, abs=0.005)
            for value in values[key]
        ), key
        assert record["reason_code"] == "reference_depends_on_unlisted_input"


def test_no_judge_had_flagged_the_reviews_outputs():
    """The paper says no judge flagged the eight: each adjudication keeps a
    judge verdict of a model error with no reference-suspect flag, in release
    20261006, which recorded them (a later re-judge may reclassify a case)."""
    r = _release_20261006_full()
    assert r.review_judge_flagged_count == 0
    assert {(e["scenario_id"], e["variable"]) for e in r.review_adjudications} == (
        r.review_exclusion_keys
    )
    for entry in r.review_adjudications:
        assert entry["judge_failure_source"] == "llm_error"
        assert entry["judge_reference_suspect"] is False
        assert entry["excluded_from_scoring"] is True
    # The manifest's tally of judge-flagged cases does not move.
    base = _release_20260930()
    assert r.audit_flagged_by_verdict == base.audit_flagged_by_verdict


def test_marylands_withholding_estimate_moves_only_an_excluded_federal_output():
    """The paper: policyengine-us reads Maryland's withholding allowance only
    in its withholding estimate, and earlier releases excluded the one Maryland
    federal output that the estimate moves (reference_audit/2026-10-05)."""
    frame = r.review_sweep_rows["salt_withholding"]
    _, baseline, readings = REVIEW_SWEEPS["salt_withholding"]
    maryland = frame[frame["state"] == "MD"]
    moved = {
        (row.scenario_id, row.variable)
        for row in maryland.itertuples(index=False)
        if any(getattr(row, reading) != getattr(row, baseline) for reading in readings)
    }
    assert moved == {("scenario_078", "federal_income_tax_before_refundable_credits")}
    assert moved <= r.excluded_before_review_keys
    # The paper dates the exclusion once a release scores the output again.
    left_out = (
        "the one Maryland federal output that estimate moves is excluded "
        "(`reference_audit/2026-10-05`)"
    )
    scored = (
        "earlier releases excluded the one Maryland federal output that the estimate "
        "moves (`reference_audit/2026-10-05`), and this one scores it"
    )
    still = moved <= {(e["scenario_id"], e["variable"]) for e in r.reference_exclusions}
    paper = re.sub(r"\s+", " ", (ROOT / "paper/index.qmd").read_text())
    assert (left_out in paper, scored in paper) == (still, not still)
    assert (
        "which reaches federal tax through the state and local tax deduction."
        not in (paper)
    )


def test_the_paper_dates_the_response_window_from_the_last_answer():
    """Differential: the window the paper's snapshot table prints (the
    manifest's) is the one scripts/freeze_snapshot.py computes from the frozen
    predictions, ending on the last answer's UTC date, not the release's."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import freeze_snapshot

    start, end = r.model_response_date.split(" to ")
    predictions = SNAPSHOT_DIR / "runs" / r.us_run_label / "predictions.csv.gz"
    assert freeze_snapshot.model_response_window(predictions, start) == (
        r.model_response_date
    )
    # The last answer predates the freeze; release 20260930, before the
    # window was derived, ended it on its snapshot date (2026-09-30), and
    # release 20261006 on its last answer (2026-09-29).
    assert end <= r.snapshot_date
    assert _release_20260930().model_response_date.endswith("2026-09-30")
    assert _release_20261006_full().model_response_date.endswith("2026-09-29")


def _review_moves():
    outputs = st.tuples(
        st.integers(min_value=0, max_value=12).map(lambda n: f"scenario_{n:03d}"),
        st.sampled_from(_AMOUNT_OUTPUTS + _FLAG_OUTPUTS),
    )

    @st.composite
    def build(draw):
        moves = []
        for scenario_id, variable in draw(st.lists(outputs, max_size=30)):
            if variable in _FLAG_OUTPUTS:
                baseline = draw(st.sampled_from((0.0, 1.0)))
                recomputed = 1.0 - baseline
            else:
                baseline = draw(st.floats(0, 1e5, allow_nan=False))
                recomputed = baseline + draw(
                    st.one_of(
                        st.floats(-2, 2, allow_nan=False), st.floats(-1e4, 1e4)
                    ).filter(lambda d: d != 0)
                )
            sweep = draw(st.sampled_from(sorted(REVIEW_SWEEPS)))
            moves.append((sweep, scenario_id, variable, baseline, recomputed))
        before = draw(st.sets(outputs, max_size=6))
        added = draw(st.sets(outputs, max_size=6))
        return moves, before, before | added

    return build()


@settings(max_examples=300, deadline=None)
@given(_review_moves())
def test_review_sweep_partition_is_exact_and_disjoint(case):
    """Invariant: every move lands in exactly one group; a move of an output
    excluded before is excluded_before, of an output the review excluded
    newly_excluded, and of a still-scored output scored beyond or within the
    exact-match tolerance by the size of the move."""
    from policybench.paper_results import moves_beyond_tolerance

    moves, before, now = case
    partition = partition_review_sweep_moves(moves, before, now)
    assert set(partition) == {
        "excluded_before",
        "newly_excluded",
        "scored_beyond_tolerance",
        "scored_within_tolerance",
    }
    placed = Counter(key for group in partition.values() for key in group)
    assert placed == Counter((m[0], m[1], m[2]) for m in moves)
    # The same output can move within the tolerance under one reading and
    # beyond it under another, so each move is placed on its own.
    expected = {name: Counter() for name in partition}
    for sweep, scenario_id, variable, baseline, recomputed in moves:
        output = (scenario_id, variable)
        if output in before:
            name = "excluded_before"
        elif output in now:
            name = "newly_excluded"
        elif moves_beyond_tolerance(variable, baseline, recomputed):
            name = "scored_beyond_tolerance"
        else:
            name = "scored_within_tolerance"
        expected[name][(sweep, scenario_id, variable)] += 1
    assert {name: Counter(keys) for name, keys in partition.items()} == expected


# --- The 2026-10-06 rulings and the second upgrade, on real builds -------------

REHEARSAL_BUILD = ROOT / "results/local/rehearsal-2372/build"


def _rehearsal_tree():
    """The 2.37.2 rehearsal build's reference records (local only): a real
    second upgrade, as build_references_upgrade.py writes it."""
    import tomllib

    from tests.second_engine_upgrade import Tree

    if not (REHEARSAL_BUILD / "reference_outputs.csv.meta.json").is_file():
        pytest.skip("needs the local 2.37.2 rehearsal build")
    frame = read_csv(REHEARSAL_BUILD / "reference_outputs.csv")
    return Tree(
        sidecar=json.loads(
            (REHEARSAL_BUILD / "reference_outputs.csv.meta.json").read_text()
        ),
        exclusions=json.loads(
            (REHEARSAL_BUILD / "reference_exclusions.json").read_text()
        )["exclusions"],
        references={
            (row.scenario_id, row.variable): float(row.value)
            for row in frame.itertuples(index=False)
        },
        manifest=json.loads(
            (ROOT / "paper/snapshot/20260501/manifest.json").read_text()
        ),
        pins=tomllib.loads((ROOT / "pyproject.toml").read_text())["project"][
            "dependencies"
        ],
    )


def test_the_rulings_and_the_second_upgrade_count_on_the_rehearsal_build():
    """On the real 2.37.2 build: the 2026-10-06 rulings decided ten records
    (eight under d1022, two under d994) on 2.15.17; the upgrade regenerated
    four of them (the adversary's engine defects) and keeps six; it restores
    seven excluded outputs in all, changes one scored reference beyond the
    tolerance, newly excludes two and rechecks 22."""
    from tests.second_engine_upgrade import paper_results_for

    results = paper_results_for(_rehearsal_tree())
    assert results.ruling_date == "2026-10-06"
    assert results.ruled_exclusion_count == 10
    assert results.ruled_exclusion_count_word == "ten"
    assert results.ruled_decision_count("d1022") == 8
    assert results.ruled_decision_count_word("d994") == "two"
    assert results.ruled_regenerated_count == 4
    assert results.ruled_kept_count == 6
    assert results.ruled_exclusion_engine_version == "2.15.17"
    regenerated = {
        record["root_cause"]
        for record in results.ruled_records
        if (record["scenario_id"], record["variable"])
        not in {(e["scenario_id"], e["variable"]) for e in results.reference_exclusions}
    }
    assert regenerated == {
        "az_standard_deduction_indexing",
        "oh_medical_deduction_premiums",
        "co_sales_tax_refund_surplus",
        "ny_cdcc_606_c2",
    }
    last = results.last_engine_upgrade
    assert (last.previous_engine_version, last.engine_version) == ("2.15.17", "2.37.2")
    assert results.engine_upgrade_restored_count_word == "seven"
    assert results.engine_upgrade_scored_change_count_word == "one"
    assert results.engine_upgrade_new_exclusion_count_word == "two"
    assert results.engine_upgrade_rechecked_count == 22


def test_a_ruled_record_must_name_its_ruling():
    from tests.second_engine_upgrade import paper_results_for, release_20261006

    tree = release_20261006()
    unnamed = {
        **tree.exclusions[0],
        "scenario_id": "scenario_999",
        "decided_on": "2026-10-06",
    }
    unnamed.pop("decision", None)
    results = paper_results_for(
        type(tree)(
            sidecar=tree.sidecar,
            exclusions=[*tree.exclusions, unnamed],
            references=tree.references,
            manifest=tree.manifest,
            pins=tree.pins,
        )
    )
    with pytest.raises(ValueError, match="name no ruling"):
        results.ruled_records


@pytest.mark.parametrize(
    "n, word", [(0, "no"), (7, "seven"), (10, "ten"), (11, "11"), (1234, "1,234")]
)
def test_a_count_reads_as_a_word_up_to_ten(n, word):
    from policybench.paper_results import count_word

    assert count_word(n) == word


def test_the_upgrade_sentences_name_what_the_sidecar_records():
    """The paper names each October upgrade's fixes, changes and new
    exclusions from the sidecar: every restored output is counted once under
    its root cause's name with the upstream pull request its entry names,
    every scored change beyond the tolerance under its cause's, and every new
    exclusion under its record's unlisted input. The October 10 move adds
    exclusions, the October 13 move restores outputs, and the October 23 move
    changes scored references."""
    from policybench.paper_results import CHANGE_CAUSE_LABELS, ROOT_CAUSE_LABELS

    views = (
        r.upgrade_view("2.38.6"),
        r.upgrade_view(RESTORING_MOVE),
        r.upgrade_view("2.60.0"),
        r.upgrade_view("2.238.19"),
        r.upgrade_view("2.239.12"),
    )
    for view in (*views, r):
        last = view.last_engine_upgrade
        fixes = view.engine_upgrade_restored_fixes
        entries = last.revision["regenerated_exclusions"]
        assert sum(count for _, count, _ in fixes) == len(entries)
        assert len(entries) == view.engine_upgrade_restored_count
        sentence = view.engine_upgrade_restored_sentence
        # The sentence covers every output the move fixes. It calls them
        # "fixed" when some were ruled on 2026-10-06 while still scored and
        # never left scoring, and "restored" only when every one returns
        # (round-2 final review nit 2).
        kind = "fixed" if view.engine_upgrade_restored_ruled_count else "restored"
        assert sentence.startswith(
            f"The {kind} outputs take the upstream fixes for " if entries else ""
        )
        for entry in entries:
            for cause in entry["record"]["root_cause"].split("+"):
                assert ROOT_CAUSE_LABELS[cause] in sentence
            primary = entry["upstream"].split("; related")[0]
            numbers = re.findall(r"policyengine-us#(\d+)", primary)
            assert numbers and all(f"#{n}" in sentence for n in numbers)
        for label, count, prs in fixes:
            assert f"{label} (policyengine-us #{prs[0]}" in sentence
        changes = last.partition["scored_changes"]
        assert len(changes) == view.engine_upgrade_scored_change_count
        for change in changes:
            assert CHANGE_CAUSE_LABELS[change["cause"]] in (
                view.engine_upgrade_scored_change_sentence
            )
        if "decisions_sha256" in last.revision.get("provenance", {}):
            added = {
                (c["scenario_id"], c["variable"])
                for c in last.revision["new_exclusions"]
            }
        else:
            added = {
                (c["scenario_id"], c["variable"])
                for c in last.partition["new_exclusions"]
            } | {
                (c["scenario_id"], c["variable"])
                for c in last.revision.get("unchanged_exclusions", [])
            }
        records = [
            e
            for e in view._exclusions_after_last_upgrade
            if (e["scenario_id"], e["variable"]) in added
        ]
        assert len(records) == view.engine_upgrade_new_exclusion_count == len(added)
        if added and "decisions_sha256" in last.revision.get("provenance", {}):
            moved = len(last.partition["new_exclusions"])
            unchanged = view.engine_upgrade_new_exclusion_count - moved
            assert (
                f"excludes two outputs whose values changed and "
                f"{unchanged} whose values stayed the same"
                in view.engine_upgrade_new_exclusion_sentence
            )
        elif not last.revision.get("unchanged_exclusions"):
            for record in records:
                assert (
                    record["unlisted_input"]
                    in view.engine_upgrade_new_exclusion_sentence
                )
        else:
            assert (
                f"excludes two outputs whose values changed and "
                f"{len(last.revision['unchanged_exclusions'])} whose values stayed "
                "the same" in view.engine_upgrade_new_exclusion_sentence
            )
        for accessor in (
            "engine_upgrade_change_summary_sentence",
            "engine_upgrade_scored_change_sentence",
            "engine_upgrade_new_exclusion_sentence",
        ):
            assert getattr(view, accessor) in view.engine_upgrade_change_details
    # Each kind is exercised: the views between them restore, change and add.
    assert [view.engine_upgrade_new_exclusion_count for view in views] == [
        2,
        0,
        0,
        93,
        0,
    ]
    assert [view.engine_upgrade_restored_count for view in views] == [18, 9, 0, 0, 0]
    assert [view.engine_upgrade_scored_change_count for view in views] == [
        1,
        0,
        4,
        2,
        0,
    ]
    assert [view.engine_upgrade_restored_ruled_count for view in views] == [
        4,
        0,
        0,
        0,
        0,
    ]
    assert views[0].engine_upgrade_restored_sentence.startswith("The fixed outputs ")
    assert views[1].engine_upgrade_restored_sentence.startswith("The restored ")
    assert views[2].engine_upgrade_restored_sentence == ""
    assert views[3].engine_upgrade_restored_sentence == ""
    assert views[4].engine_upgrade_restored_sentence == ""
    paper = (ROOT / "paper/index.qmd").read_text()
    assert "`{python} r12.engine_upgrade_restored_sentence`" in paper
    # The change sentences render inside one non-empty accessor, so an empty
    # one never shows as code (final review finding 4).
    assert "`{python} r12.engine_upgrade_change_details`" in paper
    assert "`{python} r.engine_upgrade_change_details`" in paper
    for accessor in (
        "engine_upgrade_change_summary_sentence",
        "engine_upgrade_scored_change_sentence",
        "engine_upgrade_new_exclusion_sentence",
    ):
        for name in ("r", "r10", "r12"):
            assert f"`{{python}} {name}.{accessor}`" not in paper
    for accessor in (
        "engine_upgrade_restored_sentence",
        "engine_upgrade_scored_change_sentence",
        "engine_upgrade_new_exclusion_sentence",
    ):
        # The discrepancy table's row for each October move (october_upgrade_row).
        assert re.search(rf"\bview\.{accessor}\b", paper)
    assert "`{python} r12.engine_upgrade_restored_target_sentence`" in paper
    assert "RELEASE AUTHOR" not in paper
    assert "restored outputs take" not in paper


def _MOCK_fix_modules_target(entry: dict, engine: str = "policyengine-us 9.9.9"):
    """MOCK: turn a fixed output's target into the fix-module kind, with a
    record value and a defective engine value both beyond the tolerance."""
    value = entry["regenerated"]
    entry["record"]["alternative_value"] = value + 50.0
    entry["target"] = {
        "kind": "fix_modules",
        "value": value,
        "engine": engine,
        "engine_value": value + 200.0,
    }


# The last move that returned excluded outputs to scoring: the October 13 move
# to 2.41.0 (the October 23 move to 2.60.0 returns none). The restoration tests
# read it through a view.
RESTORING_MOVE = "2.41.0"


def test_one_ruled_output_makes_the_fix_sentence_say_fixed(monkeypatch):
    """The fix sentence says "fixed" from the first output the rulings decided
    while still scored. No frozen move has exactly one, so this gives the
    October 13 move (nine fixed, none ruled) a MOCK ruled count of one (#209
    review r2, finding 1)."""
    from policybench.paper_results import PaperResults

    view = r.upgrade_view(RESTORING_MOVE)
    assert (
        view.engine_upgrade_restored_count,
        view.engine_upgrade_restored_ruled_count,
    ) == (9, 0)
    assert view.engine_upgrade_restored_sentence.startswith(
        "The restored outputs take "
    )
    monkeypatch.setattr(
        PaperResults,
        "engine_upgrade_restored_ruled_count",
        property(lambda self: 1),  # MOCK
    )
    assert view.engine_upgrade_restored_sentence.startswith("The fixed outputs take ")


def _native_fix_modules() -> tuple[set[int], str]:
    """The frozen sidecar's fixed-output entries already held to fix modules, and
    the engine a MOCK target must name to sit beside them (the sentence names
    one engine)."""
    restoring = r.upgrade_view(RESTORING_MOVE).last_engine_upgrade
    entries = restoring.revision["regenerated_exclusions"]
    native = {
        index
        for index, entry in enumerate(entries)
        if entry["target"]["kind"] == "fix_modules"
    }
    engines = {entries[index]["target"]["engine"] for index in native}
    assert len(engines) <= 1, engines
    return native, next(iter(engines), "policyengine-us 9.9.9")


def _with_restored(edit) -> PaperResults:
    """MOCK edit of the frozen sidecar's restored entries on RESTORING_MOVE:
    a view of that move built from an edited copy of the revisions."""
    results = PaperResults()
    results.reference_revisions = deepcopy(r.reference_revisions)
    (revision,) = [
        revision
        for revision in results.reference_revisions
        if revision.get("kind") == "engine_upgrade"
        and revision["engine_version"] == f"policyengine-us {RESTORING_MOVE}"
    ]
    edit(revision["regenerated_exclusions"])
    return results.upgrade_view(RESTORING_MOVE)


def test_the_fixed_outputs_split_into_returned_and_still_scored():
    """Of the outputs the 2.38.6 move fixes, the 14 release 20261006 excluded
    return to scoring; the four the 2026-10-06 rulings decided were still
    scored and stay scored (final review finding 2). The paper says so instead
    of returning all of them to scoring. The 2.41.0 move that followed
    restores nine outputs, all of them excluded before, and no ruled one; the
    2.60.0 move after it restores none."""
    december = r.upgrade_view("2.239.12")
    for none in (december, r):
        assert none.engine_upgrade_restored_count == 0
        assert none.engine_upgrade_restored_ruled_count == 0
        assert none.engine_upgrade_restored_split_sentence == ""
    restoring = r.upgrade_view(RESTORING_MOVE)
    assert (
        restoring.engine_upgrade_restored_count,
        restoring.engine_upgrade_restored_ruled_count,
    ) == (9, 0)
    assert restoring.engine_upgrade_restored_split_sentence == (
        "The move fixes the engine defects behind nine outputs. Earlier releases "
        "excluded them, and they return to scoring at the new version's values."
    )
    october_10 = r.upgrade_view("2.38.6")
    restored = october_10.engine_upgrade_restored_count
    ruled = october_10.engine_upgrade_restored_ruled_count
    assert (restored, ruled) == (18, 4)
    assert ruled == r.ruled_regenerated_count
    note = json.loads(
        (
            ROOT / "app/src/notes/2026-10-10-claude-haiku-5-5-joins-the-board.json"
        ).read_text()
    )
    assert restored - ruled == note["facts"]["newlyScored"]
    assert ruled == note["facts"]["restoredRuled"]
    assert october_10.engine_upgrade_restored_split_sentence == (
        "The move fixes the engine defects behind 18 outputs. Earlier releases "
        "excluded 14 of them, which return to scoring at the new version's "
        "values; the other four, ruled on 2026-10-06 while still scored, stay "
        "scored at those values."
    )
    # The upgrades table's clause gives the same splits in the cell's numerals
    # (round-2 final review nit 1).
    assert october_10.engine_upgrade_restored_split_clause == (
        "fixes the engine defects behind 18 outputs (14 that earlier releases "
        "excluded return to scoring at the new version's values; the 4 ruled on "
        "2026-10-06 while still scored stay scored)"
    )
    assert restoring.engine_upgrade_restored_split_clause == (
        "fixes the engine defects behind 9 outputs (earlier releases excluded "
        "them, and they return to scoring at the new version's values)"
    )
    # A release whose rulings return outputs says so elsewhere.
    clauses = ("returns no excluded output to scoring",)
    assert december.engine_upgrade_restored_split_clause in clauses
    if r.last_engine_upgrade.revision.get("returned_exclusions"):
        clauses = ("fixes no engine defect behind an excluded output",)
    assert r.engine_upgrade_restored_split_clause in clauses
    paper = (ROOT / "paper/index.qmd").read_text()
    assert "`{python} r12.engine_upgrade_restored_split_sentence`" in paper
    assert "excluded outputs to scoring" not in paper
    assert "PolicyBench excluded `{python} r.ruled_exclusion_count_word`" not in paper
    # Each move's table row builds its split from the helper, not inline
    # arithmetic (october_upgrade_row).
    assert (
        'f"The move from policyengine-us {move.previous_engine_version} "\n'
        '        f"{view.engine_upgrade_restored_split_clause}. "' in paper
    )
    assert "restored - ruled" not in paper
    assert "engine_upgrade_restored_count -" not in paper
    assert "{ruled} ruled on" not in paper
    assert "{r.engine_upgrade_restored_ruled_count}" not in paper


@given(st.integers(0, 40), st.data())
def test_the_split_sentence_counts_both_kinds(restored, data):
    """For any split, the sentence names the total, says "return" only when
    some outputs return and "stay" only when some stay, and never starts a
    sentence with a numeral."""
    from policybench.paper_results import count_word, restored_split_sentence

    ruled = data.draw(st.integers(0, restored))
    sentence = restored_split_sentence(restored, ruled, "2026-10-06")
    if not restored:
        assert sentence == ""
        return
    returned = restored - ruled
    assert f"behind {count_word(restored)} output" in sentence
    assert ("return" in sentence) == (returned > 0)
    assert ("stay" in sentence) == (ruled > 0)
    if returned and ruled:
        assert f"excluded {count_word(returned)} of them" in sentence
        assert f"the other {count_word(ruled)}," in sentence
    for part in sentence.split(". "):
        assert not part[0].isdigit(), part
    with pytest.raises(ValueError):
        restored_split_sentence(restored, restored + 1, "2026-10-06")


@given(st.integers(0, 40), st.data())
def test_the_split_clause_counts_both_kinds(restored, data):
    """For any split, the upgrades table's clause names the total in numerals
    with a matching noun, says "return" only when some outputs return and
    "stay" only when some stay (as the split sentence does), agrees each verb
    with its count, and never prints "the 0", "the 1" or a lone "1" in the
    split (round-2 final review nit 1). The fix sentence calls the outputs
    "fixed" from the first ruled one (#209 review r2)."""
    from policybench.paper_results import (
        fixed_or_restored,
        restored_split_clause,
        restored_split_sentence,
    )

    ruled = data.draw(st.integers(0, restored))
    date = data.draw(st.sampled_from(["2026-10-06", "2027-01-02"]))
    clause = restored_split_clause(restored, ruled, date)
    sentence = restored_split_sentence(restored, ruled, date)
    with pytest.raises(ValueError):
        restored_split_clause(restored, restored + 1, date)
    with pytest.raises(ValueError):
        restored_split_clause(restored, -1, date)
    assert fixed_or_restored(ruled) == ("fixed" if ruled > 0 else "restored")
    with pytest.raises(ValueError):
        fixed_or_restored(-1)
    if not restored:
        # As the table row for a move that fixes nothing has always said it.
        assert clause == "returns no excluded output to scoring"
        assert sentence == ""
        return
    returned = restored - ruled
    noun = "output" if restored == 1 else "outputs"
    defects = "defect" if restored == 1 else "defects"
    assert clause.startswith(f"fixes the engine {defects} behind {restored} {noun} (")
    assert clause.endswith(")") and clause.count("(") == clause.count(")") == 1
    split = clause[clause.index("(") + 1 : -1]
    for kind in ("return", "stay"):
        assert (kind in clause) == (kind in sentence)
    assert ("return" in split) == (returned > 0)
    assert ("stay" in split) == (ruled > 0)
    assert (date in split) == (ruled > 0)
    if returned and ruled:
        back = (
            "one that earlier releases excluded returns to scoring"
            if returned == 1
            else f"{returned} that earlier releases excluded return to scoring"
        )
        kept = (
            f"the one ruled on {date} while still scored stays scored"
            if ruled == 1
            else f"the {ruled} ruled on {date} while still scored stay scored"
        )
        assert split.startswith(back) and split.endswith(kept)
    elif returned:
        verb = "it returns" if restored == 1 else "they return"
        assert f"{verb} to scoring" in split
    else:
        verb = "it stays" if ruled == 1 else "they stay"
        assert f"{verb} scored" in split
    assert re.search(r"\b(the [01]|[01] that)\b", split) is None, split
    assert re.search(r"(?<![\d-])1(?![\d-])", split) is None, split


def test_the_restored_target_sentence_follows_the_frozen_sidecar():
    """Every fixed output is counted under how its corrected value is
    known, and lands within its tolerance of that value."""
    from policybench.paper_results import moves_beyond_tolerance

    restoring = r.upgrade_view(RESTORING_MOVE)
    assert r.engine_upgrade_restored_target_sentence == ""
    targets = restoring.engine_upgrade_restored_targets
    entries = restoring.last_engine_upgrade.revision["regenerated_exclusions"]
    assert entries
    assert len(targets["record"]) + len(targets["fix_modules"]) == len(entries)
    for entry in entries:
        assert abs(entry["regenerated"] - entry["target"]["value"]) <= 1.0
    for entry in targets["record"]:
        assert entry["target"]["value"] == entry["record"]["alternative_value"]
    for entry in targets["fix_modules"]:
        target = entry["target"]
        assert moves_beyond_tolerance(
            entry["variable"], target["engine_value"], target["value"]
        )
    sentence = restoring.engine_upgrade_restored_target_sentence
    assert sentence.count("within $1") == (2 if targets["fix_modules"] else 1)
    for entry in targets["fix_modules"]:
        assert entry["target"]["engine"] in sentence


@given(st.data())
@settings(max_examples=40, deadline=None)
def test_the_restored_target_sentence_counts_each_kind(data):
    """MOCK edits: whichever fixed outputs are held to fix modules, the
    sentence counts both kinds, names the fix modules' engine and never
    starts with a numeral."""
    from policybench.paper_results import count_word

    restoring = r.upgrade_view(RESTORING_MOVE)
    total = restoring.engine_upgrade_restored_count
    assume(total > 0)
    chosen = data.draw(st.sets(st.integers(0, total - 1)))
    native, engine = _native_fix_modules()
    held = chosen | native

    def edit(entries):
        for index in chosen:
            _MOCK_fix_modules_target(entries[index], engine)

    results = _with_restored(edit)
    targets = results.engine_upgrade_restored_targets
    assert len(targets["fix_modules"]) == len(held)
    assert len(targets["record"]) == total - len(held)
    sentence = results.engine_upgrade_restored_target_sentence
    assert not sentence[0].isdigit()
    assert (engine in sentence) == bool(held)
    if held and len(held) < total:
        assert sentence.startswith(f"Of the {count_word(total)}, ")
        other = "one" if len(held) == 1 else count_word(len(held))
        assert f"The other {other} " in sentence
        kept = total - len(held)
        assert f", {count_word(kept)} land" in sentence
    elif held:
        assert sentence.startswith(("They are held to", "It is held to"))
    else:
        assert sentence == restoring.engine_upgrade_restored_target_sentence


def test_a_flag_held_to_fix_modules_that_move_it_is_described():
    """MOCK edit: on a 0/1 flag, fix modules that move it from 0 to 1 show the
    defect, as the builder's beyond() rule says, though the move is not more
    than $1."""

    native, engine = _native_fix_modules()

    def flag(entries):
        entry = entries[0]
        entry["variable"] = "head_medicaid_eligible"
        entry["regenerated"] = 1.0
        entry["record"]["alternative_value"] = 0.0
        entry["target"] = {
            "kind": "fix_modules",
            "value": 1.0,
            "engine": engine,
            "engine_value": 0.0,
        }

    results = _with_restored(flag)
    held = results.engine_upgrade_restored_targets["fix_modules"]
    assert len(held) == len(native | {0})
    assert any(entry["variable"] == "head_medicaid_eligible" for entry in held)
    assert engine in results.engine_upgrade_restored_target_sentence


def test_a_restored_output_off_its_target_stops_the_sentence():
    """MOCK edits: each way a fixed output's entry can contradict the sentence is
    refused instead of described."""

    def off_target(entries):
        entries[0]["regenerated"] = entries[0]["target"]["value"] + 1.5

    def loose(entries):
        entries[0]["tolerance"] = 2.0

    def not_the_records(entries):
        # The first entry held to its record's value (an entry held to fix
        # modules may differ from its record by design).
        held = next(e for e in entries if e["target"]["kind"] == "record")
        held["record"]["alternative_value"] += 0.25

    def no_defect(entries):
        _MOCK_fix_modules_target(entries[0])
        entries[0]["target"]["engine_value"] = entries[0]["target"]["value"]

    def flag_off_its_target(entries):
        entries[0]["variable"] = "head_medicaid_eligible"
        entries[0]["target"]["value"] = 1.0
        entries[0]["record"]["alternative_value"] = 1.0
        entries[0]["regenerated"] = 0.0

    def unknown_kind(entries):
        entries[0]["target"]["kind"] = "MOCK_kind"

    for edit, message in (
        (off_target, "is fixed off its target"),
        (loose, "is fixed on a tolerance of 2.0"),
        (not_the_records, "target is not its record's value"),
        (no_defect, "fix modules move nothing there"),
        (flag_off_its_target, "is fixed off its target"),
        (unknown_kind, "unknown target kind 'MOCK_kind'"),
    ):
        with pytest.raises(ValueError, match=message):
            _with_restored(edit).engine_upgrade_restored_target_sentence
    if r.upgrade_view(RESTORING_MOVE).engine_upgrade_restored_count > 1:

        def two_engines(entries):
            _MOCK_fix_modules_target(entries[0])
            _MOCK_fix_modules_target(entries[1], "policyengine-us 8.8.8")

        with pytest.raises(ValueError, match="name several engines"):
            _with_restored(two_engines).engine_upgrade_restored_target_sentence


def test_every_engine_defect_still_excluded_has_a_paper_name():
    """An upgrade that restores any engine-defect record can be described:
    each root cause behind one has a name (an unnamed one stops the render)."""
    from policybench.paper_results import ROOT_CAUSE_LABELS

    for record in r.reference_exclusions:
        if record["reason_code"] == "reference_engine_defect":
            for cause in record["root_cause"].split("+"):
                assert cause in ROOT_CAUSE_LABELS, cause


def test_an_unnamed_root_cause_or_change_stops_the_sentence():
    """MOCK edits of the frozen sidecar: a fixed output's record whose root cause,
    or a scored change whose cause, the paper has no name for is refused."""

    def unnamed(entries):
        entries[0]["record"]["root_cause"] = "MOCK_unnamed_cause"

    def unfiled(entries):
        entries[0]["upstream"] = "to be filed"

    with pytest.raises(ValueError, match="no paper name for the root causes"):
        _with_restored(unnamed).engine_upgrade_restored_sentence
    with pytest.raises(ValueError, match="names no upstream pull request"):
        _with_restored(unfiled).engine_upgrade_restored_sentence
    # A move with scored changes beyond tolerance (2.238.19): a cause with no name
    # stops both the sentence and the details that carry it.
    results = PaperResults()
    results.reference_revisions = deepcopy(r.reference_revisions)
    view = results.upgrade_view("2.238.19")
    first_scored = view.last_engine_upgrade.partition["scored_changes"][0]
    first_scored["cause"] = "MOCK_unnamed_change"
    for accessor in (
        "engine_upgrade_scored_change_sentence",
        "engine_upgrade_change_details",
    ):
        with pytest.raises(ValueError, match="no paper name for the change cause"):
            getattr(view, accessor)


@given(st.lists(st.text("abc", min_size=1, max_size=4), max_size=6))
def test_a_series_keeps_every_part_in_order(parts):
    from policybench.paper_results import _series

    text = _series(parts)
    if not parts:
        assert text == ""
    position = 0
    for part in parts:
        position = text.index(part, position) + len(part)
    assert text.count(" and ") == (1 if len(parts) >= 2 else 0)
    assert text.count(", ") == max(0, len(parts) - 2)


def _MOCK_october_timing(check: dict) -> dict:
    """MOCK timing record for the frozen engine, never a real sweep's. Its publication
    check has the form that sweep_timing.py writes, with what ``check`` says of it."""
    engine = r.policyengine_us_version
    if check["engine"] == engine:
        named = dict.fromkeys(STILL_NEWEST) | {"result": still_newest(engine)}
    else:
        outputs = check.get("outputs", 1984)
        scored = check.get("scored_outputs", outputs)
        named = dict.fromkeys(COMPARED)
        named |= {"outputs": outputs, "same": outputs, "differ": []}
        named |= {"scored_outputs": scored, "scored_same": scored}
        named |= {"scored_differ": [], "excluded_differ": []}
    check = {name: check.get(name, value) for name, value in named.items()}
    return {
        "pypi": {
            "read_at_utc": "2026-10-10T08:15:00Z",
            "newest_at_read": check["engine"],
            "wheel_uploaded_at_utc": {engine: "2026-10-10T02:20:11.5Z"},
        },
        "reference_sweep": {
            "engine": engine,
            "first_output_at_utc": "2026-10-10T02:41:00Z",
        },
        "publication_check": check,
    }


def _with_timing(
    tmp_path, monkeypatch, record: dict | None, *, table: bool = False
) -> PaperResults:
    """``table`` is whether the check's table is read, which these records lack."""
    from policybench import paper_results

    path = tmp_path / "sweep_timing.json"
    if record is not None:
        path.write_text(json.dumps(record))
    # Whichever audit made the last upgrade.
    monkeypatch.setattr(paper_results, "sweep_timing_path", lambda audit: path)
    if not table:
        monkeypatch.setattr(paper_results, "checked_table", lambda *place: None)
    return PaperResults()


def test_the_paper_says_nothing_of_a_newer_engine_without_the_checks_table(
    tmp_path, monkeypatch
):
    """Its sentence gives how many excluded outputs moved. The record alone could say
    none, so the paper takes it only where the table is there and gives that number
    (tests/test_publication_check.py has the figures)."""
    record = _MOCK_october_timing({"engine": "9999.0.0"})
    held = _with_timing(tmp_path, monkeypatch, record)
    assert "policyengine-us 9999.0.0, the newest" in held.engine_upgrade_timing_sentence
    monkeypatch.undo()
    held = _with_timing(tmp_path, monkeypatch, record, table=True)
    with pytest.raises(ValueError, match="names None as its table, and it writes"):
        held.engine_upgrade_timing_sentence


def test_a_landed_defect_record_with_no_stated_reason_is_refused():
    """MOCK edit: a rechecked engine-defect record that lands on its corrected
    value must say why it stays excluded (an unstated input in its note, or a
    further engine defect in its recheck); otherwise the counts refuse."""
    results = PaperResults()
    results.reference_revisions = deepcopy(r.reference_revisions)
    last = results.reference_revisions[-1]
    field = "value_on_" + r.last_engine_upgrade.engine_version.replace(".", "_")
    records = {(e["scenario_id"], e["variable"]): e for e in r.reference_exclusions}
    for item in last["excluded_outputs_rechecked"]:
        key = (item["scenario_id"], item["variable"])
        if key in r.engine_defect_further_defect_keys:
            item["reason"] = "MOCK reason that states nothing"
            break
    else:
        for item in last["excluded_outputs_rechecked"]:
            key = (item["scenario_id"], item["variable"])
            record = records.get(key)
            if record and record["reason_code"] == "reference_engine_defect":
                item[field] = float(record["alternative_value"])
                record_note = record.get("note", "")
                if "(unlisted input)" not in record_note:
                    item["reason"] = "MOCK reason that states nothing"
                    break
        else:
            pytest.skip("no engine-defect record to edit")
    with pytest.raises(ValueError, match="names neither"):
        results.engine_defect_landed_keys


def test_an_upload_on_another_day_names_its_date(tmp_path, monkeypatch):
    """MOCK record: a wheel uploaded the day before the sweep began is dated,
    so the sentence does not imply the sweep's day."""
    engine = r.policyengine_us_version
    record = _MOCK_october_timing({"engine": engine})
    record["pypi"]["wheel_uploaded_at_utc"][engine] = "2026-10-09T23:50:02Z"
    sentence = _with_timing(
        tmp_path, monkeypatch, record
    ).engine_upgrade_timing_sentence
    assert "on 2026-10-10 (uploaded 2026-10-09 at 23:50 UTC)." in sentence


@given(st.datetimes(), st.dates())
def test_an_upload_phrase_dates_only_another_days_upload(moment, day):
    from policybench.paper_results import uploaded_phrase

    stamp = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    phrase = uploaded_phrase(stamp, day.isoformat())
    assert phrase.endswith(f"{stamp[11:16]} UTC")
    assert (stamp[:10] in phrase) is (stamp[:10] != day.isoformat())


def test_the_upgrade_timing_sentence_states_the_timing_record(tmp_path, monkeypatch):
    """MOCK records: the sentence gives the sweep's day, the engine's upload
    time and what the publication check found; without a record it is empty,
    and a check that moved outputs, or none, stops the render."""
    engine = r.policyengine_us_version
    assert (
        _with_timing(tmp_path, monkeypatch, None).engine_upgrade_timing_sentence == ""
    )
    still = _with_timing(
        tmp_path, monkeypatch, _MOCK_october_timing({"engine": engine})
    )
    accepted = r.last_engine_upgrade.revision.get("accepted_readings")
    again = ""
    if accepted and "run_again" in accepted:
        again = f" The other accepted answers were {engines_said(accepted)}."
    assert still.engine_upgrade_timing_sentence == (
        f"policyengine-us {engine} was the newest release when PolicyBench began "
        "sweeping the references on 2026-10-10 (uploaded 02:20 UTC). It was still "
        "the newest release when PolicyBench checked PyPI on 2026-10-10 at 08:15 UTC."
        + again
    )
    same = {"engine": "9.9.9", "outputs": 1984, "same": 1984, "differ": []}
    newer = _with_timing(tmp_path, monkeypatch, _MOCK_october_timing(same))
    others = _other_answers(r.last_engine_upgrade.revision.get("accepted_readings"))
    assert newer.engine_upgrade_timing_sentence.endswith(
        "policyengine-us 9.9.9, the newest release when PolicyBench checked PyPI on "
        f"2026-10-10 at 08:15 UTC, gives the same value as {engine} for all 1,984 "
        f"outputs under the same conventions and adapter.{others}"
    )
    fixes = {
        "engine": "9.9.9",
        "outputs": 1984,
        "same": 1982,
        "differ": ["a|v", "b|v"],
        "scored_outputs": 1915,
        "scored_same": 1915,
        "scored_differ": [],
        "excluded_differ": ["a|v", "b|v"],
    }
    later = _with_timing(tmp_path, monkeypatch, _MOCK_october_timing(fixes))
    assert later.engine_upgrade_timing_sentence.endswith(
        f"gives the same value as {engine} for all 1,915 scored outputs under the "
        "same conventions and adapter, and moves two of the excluded outputs, "
        f"which keep the values they were decided on.{others}"
    )
    moved = {
        **fixes,
        "scored_same": 1914,
        "scored_differ": ["s|v"],
        "excluded_differ": ["a|v"],
    }
    with pytest.raises(ValueError, match="moves scored outputs .'s.v'.: do not publi"):
        _with_timing(
            tmp_path, monkeypatch, _MOCK_october_timing(moved)
        ).engine_upgrade_timing_sentence
    # A record that names the references' own engine, and has a moved answer or a
    # count beside it, is no record of a check that found nothing newer.
    for more, why in (
        ({"scored_differ": ["s|v"]}, "moves scored outputs"),
        ({"scored_differ": [], "scored_same": 0}, "too many"),
        ({"moves_refused": "MOCK"}, "too many"),
    ):
        odd = _MOCK_october_timing({"engine": engine})
        odd["publication_check"] |= more
        with pytest.raises(ValueError, match=why):
            _with_timing(tmp_path, monkeypatch, odd).engine_upgrade_timing_sentence
    unchecked = _MOCK_october_timing({"engine": engine})
    del unchecked["publication_check"]
    with pytest.raises(ValueError, match="records no publication check"):
        _with_timing(tmp_path, monkeypatch, unchecked).engine_upgrade_timing_sentence
    other = _MOCK_october_timing({"engine": engine})
    other["reference_sweep"]["engine"] = "0.0.1"
    with pytest.raises(ValueError, match="times policyengine-us 0.0.1"):
        _with_timing(tmp_path, monkeypatch, other).engine_upgrade_timing_sentence
    assert (
        "`{python} r.engine_upgrade_publication_sentence`"
        in (ROOT / "paper/index.qmd").read_text()
    )


# Made up: what guesses score under the three ways of scoring.
_MOCK_GUESSES = {
    "zeros, all no": {
        "accepting": 61.25,
        "least row": 58.04,
        "single answers only": 70.0,
    },
    "zeros, fair yes/no guesses": {
        "accepting": 50.0,
        "least row": 45.5,
        "single answers only": 55.0,
    },
    "shares": {"mean weight where yes and no both count": 3.21},
}


def test_the_guessing_sentence_gives_each_guess_under_each_way_of_scoring():
    from policybench.paper_results import guessing_controls_sentence

    sentence = guessing_controls_sentence(_MOCK_GUESSES)
    assert (
        "scores 61.2% against the accepted answers, 58.0% against one fixed reading of "
        "each household (the one with the lowest value for its alphabetically first "
        "output, then its second, and so on), and 70.0% with the outputs that accept "
        "several answers left out. With zero for every amount and a coin toss for each "
        "eligibility question, the averages over 1,000 trials are 50.0%, 45.5%, and "
        "55.0%."
    ) in sentence
    assert sentence.endswith("hold 3.2% of the average household's weight.")

    # Leaving those outputs out can empty a household, and then has no score.
    fewer = deepcopy(_MOCK_GUESSES)
    for guess in ("zeros, all no", "zeros, fair yes/no guesses"):
        fewer[guess]["single answers only"] = None
    sentence = guessing_controls_sentence(fewer)
    assert "left out" not in sentence
    assert "trials are 50.0% and 45.5%." in sentence
    fewer["zeros, all no"]["least row"] = None
    with pytest.raises(ValueError, match="no score for 'zeros, all no'"):
        guessing_controls_sentence(fewer)


def test_the_paper_says_what_the_release_does_with_state_tax_tables(
    tmp_path, monkeypatch
):
    """MOCK amounts. The paper counts the outputs from the release's record, and one
    counts only where the table alone moves the tax by more than $1. Which reading is
    the table's comes from its place in the record, whatever its words, and what it
    moves is said beside it. The households behind the ones left out are real, since
    the snapshot says where they live."""
    from types import SimpleNamespace

    from policybench import paper_results
    from policybench.paper_results import state_table_outputs, state_table_sentence

    assert "is not scored where" in state_table_sentence(0, accepted=False)
    both = "from its rate schedule and from its printed table or schedule. The two "
    for count, said in (
        (0, "never differ by more than $1 here."),
        (1, "differ by more than $1 for one output here."),
        (5, "differ by more than $1 for five outputs here."),
    ):
        assert state_table_sentence(count).endswith(both + said)
    left_out = {
        ("Iowa",): "One more output, for a household in Iowa, is not scored. An "
        "earlier release excluded it for another reason, which its exclusion record "
        "gives. There is a further reason: the state's return calls for a tax table, "
        "and when PolicyBench froze the references, nothing public settled what the "
        "2026 table gives.",
        ("Iowa", "Iowa"): "Two more outputs, for households in Iowa, are not scored. "
        "An earlier release excluded each for another reason, which its exclusion "
        "record gives. There is a further reason: the state's return",
        ("Utah", "Iowa"): "Two more outputs, for households in Iowa and Utah, are not "
        "scored. An earlier release excluded each for another reason, which its "
        "exclusion record gives. There is a further reason: each state's return",
    }
    for states, words in left_out.items():
        assert f"five outputs here. {words}" in state_table_sentence(5, states)
    assert "`{python} r.state_table_sentence`" in (ROOT / "paper/index.qmd").read_text()

    tax = "state_income_tax_before_refundable_credits"

    def fact(*texts, outputs=(tax,)):
        readings = [{"text": text} for text in texts]
        return {"fact": "MOCK", "outputs": list(outputs), "readings": readings}

    table = fact("From the rate schedule", "From the state's tax table")
    paid = fact("after tax", "before tax")

    def home(*amounts, facts=(table, paid), outputs=(tax,)):
        """An amount of None has no row: another has the same answers."""
        rows = [
            {"readings": list(at), "values": [amount]}
            for at, amount in zip([(0, 0), (1, 0), (0, 1), (1, 1)], amounts)
            if amount is not None
        ]
        return {
            "scenario_id": "s1",
            "outputs": list(outputs),
            "facts": list(facts),
            "rows": rows,
        }

    ways = ["schedule", "table"]

    def named(methods, others, apart=True, **changes):
        """The file about the MOCK record 'a'. Its facts are s1's."""
        return {
            "reference_readings_sha256": "a",
            "tax_methods": [["s1", i, how, apart] for i, how in methods],
            "other_facts": {"s1": others} if others else {},
            "unsettled": [],
            **changes,
        }

    first, second = named([[0, ways]], [1]), named([[1, ways]], [0])
    near = named([[0, ways]], [1], apart=False)
    odd = [
        ("Use the state rate schedule, not the state tax table", "Use the table"),
        (
            "From the state's rate schedule. Federal tax is unchanged",
            "From the state's tax table. Federal tax is unchanged",
        ),
        ("By the statute's brackets", "One amount for each band of income"),
        ("From the table's own rate schedule", "From the IRS-style tax table"),
    ]
    three = fact("The schedule", "The table", "The schedule, another deduction")
    counts = {
        "the table under the second premium reading alone": (
            home(100, 100.5, 90, 88.5),
            first,
        ),
        "facts in the other order": (
            home(100, 90, 98.9, 90, facts=(paid, table)),
            second,
        ),
        "a cent over $1": (home(127.02, 128.03), first),
        **{
            f"words {k}": (home(100, 120, facts=(fact(*words), paid)), first)
            for k, words in enumerate(odd)
        },
        "a table among three readings": (
            home(100, 120, facts=(three, paid)),
            named([[0, [*ways, "schedule"]]], [1]),
        ),
        # The table gives $101 whoever paid, and the schedule $100 or $99.80.
        "a table's answers that another row has": (home(100, 101, 99.8), first),
        "a schedule's answers that another row has": (
            home(100, 100.5, None, 102),
            first,
        ),
    }
    doesn_t = {
        "a table within $1, and a premium worth more": (
            home(100, 100.5, 90, 89.5),
            near,
        ),
        # As floats, a little over $1 apart.
        "a table $1 away": (home(127.02, 128.02), near),
        "a combination that can't be": (home(100, 100.5, 90), near),
        "facts with a table in their words": (
            home(100, 50, 90, 40, facts=(table, paid)),
            named([], [0, 1]),
        ),
        "another tax": (
            home(
                100, 50, outputs=["snap"], facts=[fact("a", "b", outputs=["snap"])] * 2
            ),
            named([], []),
        ),
    }
    for what, (entry, file) in counts.items():
        assert state_table_outputs([entry], "a", file) == ["s1"], what
    for what, (entry, file) in doesn_t.items():
        assert state_table_outputs([entry], "a", file) == [], what
    # What the rows show or rule out, the file can't deny.
    beside = fact("after tax", "before tax", outputs=("payroll_tax", tax))
    federal_too = home(
        100, 101, 90, facts=(table, beside), outputs=("payroll_tax", tax)
    )
    for row, payroll in zip(federal_too["rows"], (5, 5, 6)):
        row["values"].insert(0, payroll)
    for entry, file in (
        (home(100, 101.5), near),
        (home(100, 50, 90, 90.5), near),
        (home(100, 100.5, 90, 89.5), first),
        (home(127.02, 128.02), first),
        # Only who paid moves the payroll tax, so no row can be the missing table's.
        (federal_too, first),
    ):
        with pytest.raises(ValueError, match=r"than \$1 .* is wrong for \[\('s1', 0"):
            state_table_outputs([entry], "a", file)
    # Each fact that moves a state income tax has to be named once, for what it is.
    entry = home(100, 50, 90, 40)
    federal = fact("a", "b", outputs=("federal_refundable_credits", tax))
    for file, facts, why in (
        (named([], [1]), (table, paid), "leaves out these, .*: \\[\\('s1', 0"),
        (named([[0, ways]], []), (table, paid), "it leaves out these"),
        (named([[0, ways]], [1, 2]), (table, paid), "move no state income tax"),
        (
            named([[0, ways]], [1], other_facts={"s1": [1], "s2": [0]}),
            (table, paid),
            "move no state income tax: \\[\\('s2', 0",
        ),
        (named([[0, ways]], [0, 1]), (table, paid), "names these twice"),
        (named([[0, ways], [0, ways]], [1]), (table, paid), "names these twice"),
        (named([[0, [*ways, "table"]]], [1]), (table, paid), "aren't a state's tax"),
        (named([[0, ["table", "schedule"]]], [1]), (table, paid), "aren't a state's"),
        (named([[0, ["schedule", "sched"]]], [1]), (table, paid), "aren't a state's"),
        (named([[1, ways]], [0]), (table, federal), "aren't a state's tax method"),
        (named([[0, ways]], [1], apart="yes"), (table, paid), "aren't a state's"),
        (
            named([], [1], tax_methods=[["s1", 0, ways]]),
            (table, paid),
            "aren't a state's",
        ),
        (
            named([[0, ways]], [1], reference_readings_sha256="b"),
            (table, paid),
            "about other accepted answers",
        ),
        ({**first, "more": []}, (table, paid), "needs exactly"),
        ({"unsettled": []}, (table, paid), "needs exactly"),
    ):
        with pytest.raises(ValueError, match=why):
            state_table_outputs([{**entry, "facts": list(facts)}], "a", file)

    results = PaperResults()
    earlier = {("scenario_121", tax), ("scenario_022", tax), ("scenario_121", "ssi")}
    homes = [{**home(100, 120), "scenario_id": household} for household in ("s1", "s2")]
    last = SimpleNamespace(revision={"accepted_readings": {"sha256": "a"}})
    vars(results).update(
        reference_readings=homes,
        reference_exclusions=[
            {"scenario_id": household, "variable": variable}
            for household, variable in (*earlier, ("scenario_000", tax))
        ],
        # What the release before left out. This one adds scenario_000's.
        engine_upgrades=[SimpleNamespace(excluded=earlier), last],
        reference_revisions=[{}, last.revision],
    )
    monkeypatch.setattr(PaperResults, "engine_upgrade_audit_dir", "MOCK-audit")
    monkeypatch.setattr(paper_results, "ROOT", tmp_path)
    path = tmp_path / "MOCK-audit" / paper_results.STATE_TABLES
    path.parent.mkdir()

    def write(unsettled=(), **changes):
        file = {
            "reference_readings_sha256": "a",
            "tax_methods": [["s1", 0, ways, True], ["s2", 0, ways, True]],
            "other_facts": {"s1": [1], "s2": [1]},
            "unsettled": [list(output) for output in unsettled],
        }
        path.write_text(json.dumps({**file, **changes}))
        _MOCK_approve(path.parent, paper_results.STATE_TABLES)

    write()
    assert results.state_table_sentence.endswith("for two outputs here.")
    # Another fact on the list fits the same record. Only what the reader was sent can
    # tell that a health premium isn't a state's tax table.
    approved = path.read_text()
    path.write_text(approved.replace('"tax_methods": [', '"tax_methods":  ['))
    with pytest.raises(ValueError, match="isn't as an outside reader approved it"):
        results.state_table_sentence
    path.write_text(approved)
    assert results.state_table_sentence.endswith("for two outputs here.")
    write(other_facts={"s1": [True], "s2": [1]})
    with pytest.raises(ValueError, match="counts a fact as .*True"):
        results.state_table_sentence
    write()
    write([("scenario_121", tax)])
    one = "here. One more output, for a household in South Carolina, is not scored. An"
    assert one in results.state_table_sentence
    write([("scenario_121", tax), ("scenario_022", tax)])
    assert "in California and South Carolina, are not" in results.state_table_sentence
    for unsettled in (
        [("s1", tax)],
        [("scenario_000", tax)],
        [("scenario_121", "ssi")],
        [("scenario_121", tax), ("scenario_121", tax)],
    ):
        write(unsettled)
        with pytest.raises(ValueError, match="doesn't fit the release"):
            results.state_table_sentence
    # The installed record is the one that the file is about.
    write(reference_readings_sha256="b")
    with pytest.raises(ValueError, match="about other accepted answers"):
        results.state_table_sentence
    # A later release may install another record without moving the engine.
    results.reference_revisions = [
        last.revision,
        {"accepted_readings": {"sha256": "b"}},
    ]
    write()
    with pytest.raises(ValueError, match="about other accepted answers"):
        results.state_table_sentence
    write(reference_readings_sha256="b")
    assert results.state_table_sentence.endswith("for two outputs here.")
    results.reference_revisions = [last.revision, {}]
    write(tax_methods=[["s1", 0, ways, True]])
    with pytest.raises(ValueError, match="it leaves out these"):
        results.state_table_sentence
    write(tax_methods=[], other_facts={"s1": [0, 1], "s2": [0, 1]})
    assert results.state_table_sentence == ""
    path.unlink()
    with pytest.raises(ValueError, match="state_tables.json is missing"):
        results.state_table_sentence
    path.write_text(approved)
    (path.parent / FILENAME).unlink()
    with pytest.raises(ValueError, match="nobody has approved"):
        results.state_table_sentence


def _MOCK_approve(audit: Path, *names: str) -> None:
    """MOCK: an outside reader approved these files as they are."""
    now = {n: hashlib.sha256((audit / n).read_bytes()).hexdigest() for n in names}
    (audit / REPORT).parent.mkdir(exist_ok=True)
    sent = "".join(
        f"{sha}  ./files/W/{in_checkout(audit, n)}\n" for n, sha in now.items()
    )
    (audit / SENT).write_text(sent)
    line = reviewed_line(hashlib.sha256(sent.encode()).hexdigest(), REVIEWED)
    (audit / REPORT).write_text(f"{APPROVED}\n{line}\n")
    doc = {"schema_version": 2, "rehearsal": True, "packet": None, "job": None}
    (audit / FILENAME).write_text(json.dumps(doc))


def _MOCK_guessing_record(**changes) -> dict:
    """A whole MOCK record around ``_MOCK_GUESSES``."""
    controls = deepcopy(_MOCK_GUESSES)
    controls["blank"] = dict.fromkeys(
        ("accepting", "least row", "single answers only"), 0.0
    )
    for guess in ("zeros, all yes", "random amounts, fair yes/no guesses"):
        controls[guess] = {
            "accepting": 40.0,
            "least row": 39.0,
            "single answers only": 41.5,
        }
    for guess, scores in controls.items():
        if guess != "shares":
            for way in ("least row", "single answers only"):
                rest = scores[way]
                gain = None if rest is None else scores["accepting"] - rest
                scores[f"gain over {way}"] = gain
    controls["shares"] |= {
        "mean weight of amounts that can match $0": 30.0,
        "of them accept several": 1,
    }
    return {
        "reference_readings_sha256": "MOCK",
        "trials": 1000,
        "controls": controls,
        **changes,
    }


@pytest.mark.parametrize(
    ("spoil", "says"),
    [
        (lambda r: r.update(trials=100), "100 trials, not 1000"),
        (lambda r: r["controls"].pop("zeros, all yes"), "guesses ["),
        (lambda r: r["controls"].update({"mine": {}}), "guesses ["),
        (
            lambda r: r["controls"]["zeros, all no"].pop("gain over least row"),
            "'zeros, all no' gives no gain over least row",
        ),
        (
            lambda r: r["controls"]["blank"].update(
                {"single answers only": None, "gain over single answers only": None}
            ),
            "only some guesses have a score for 'single answers only'",
        ),
        (
            lambda r: r["controls"]["zeros, all yes"].update({"least row": None}),
            "no score for 'zeros, all yes', least row",
        ),
        (
            lambda r: r["controls"]["zeros, all yes"].pop("single answers only"),
            "no score for 'zeros, all yes', single answers only",
        ),
        (
            lambda r: r["controls"]["zeros, all no"].update(accepting=float("nan")),
            "'zeros, all no', accepting is nan",
        ),
        (
            lambda r: r["controls"]["zeros, all no"].update(accepting=161.25),
            "accepting is 161.25",
        ),
        (
            lambda r: r["controls"]["blank"].update(accepting=0.1),
            "blank answers score 0.1",
        ),
        (
            lambda r: r["controls"]["zeros, all no"].update({"least row": 58.05}),
            "'zeros, all no' gains",
        ),
        (
            lambda r: r["controls"]["zeros, all no"].update(
                {"least row": 62.25, "gain over least row": -1.0}
            ),
            "'zeros, all no' gains -1.0 over least row",
        ),
        (
            lambda r: r["controls"]["zeros, all no"].update(
                {"least row": 61.25 + 2e-10, "gain over least row": -2e-10}
            ),
            "'zeros, all no' gains -2e-10 over least row",
        ),
        (
            lambda r: r["controls"]["zeros, all yes"].update(
                {"gain over least row": True}
            ),
            "'zeros, all yes' gains True over least row",
        ),
        (
            lambda r: r["controls"]["zeros, all yes"].update(
                {"gain over single answers only": None}
            ),
            "'zeros, all yes' gains None over single answers only",
        ),
        (
            lambda r: r["controls"]["shares"].update(
                {"mean weight where yes and no both count": None}
            ),
            "the mean weight where yes and no both count is None",
        ),
        (
            lambda r: r["controls"]["shares"].update({"of them accept several": 2}),
            "2 outputs with several answers, where the release has 1",
        ),
    ],
)
def test_the_guessing_record_has_to_be_whole(spoil, says):
    from policybench.paper_results import check_guessing_record

    record = _MOCK_guessing_record()
    assert check_guessing_record(record, 1) == record["controls"]
    spoil(record)
    with pytest.raises(ValueError, match=re.escape(says)):
        check_guessing_record(record, 1)


@pytest.mark.parametrize(
    ("sha256", "always_zero", "stops"),
    [
        ("MOCK", 61.25, None),
        ("OTHER", 61.25, "is about other accepted answers"),
        ("MOCK", 61.26, "always zero scores 61.26 here and 61.25"),
    ],
)
def test_the_guessing_record_is_about_this_release(
    tmp_path, monkeypatch, sha256, always_zero, stops
):
    """MOCK record. It names the accepted answers it was made with, and its
    always-zero score has to be the package's."""
    from policybench import paper_results

    path = tmp_path / "MOCK-audit" / paper_results.GUESSING_CONTROLS
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(_MOCK_guessing_record(reference_readings_sha256=sha256)))
    _MOCK_approve(tmp_path / "MOCK-audit", paper_results.GUESSING_CONTROLS)
    monkeypatch.setattr(paper_results, "ROOT", tmp_path)
    results = PaperResults()
    vars(results).update(
        several_answer_keys=frozenset({("scenario_000", "snap")}),
        _always_zero_weighted_rates={"exact": always_zero, "within1pct": 0.0},
        reference_revisions=[
            {
                "kind": "engine_upgrade",
                "date": "2099-01-01",
                "engine_version": "policyengine-us 9.9.9",
                "previous_engine_version": "policyengine-us 9.9.8",
                "changed": [],
                "builder": "MOCK-audit/scripts/build.py",
                "accepted_readings": {"sha256": "MOCK"},
            }
        ],
    )
    if stops:
        with pytest.raises(ValueError, match=stops):
            results.guessing_controls_sentence
    else:
        assert results.guessing_controls_sentence.startswith("Accepting several")
        approved = path.read_text()
        path.write_text(approved + " ")
        with pytest.raises(ValueError, match="isn't as an outside reader approved it"):
            results.guessing_controls_sentence
        path.write_text(approved)
    # The last record installed counts, whether or not its release moved the engine.
    later = {"kind": "output_correction", "accepted_readings": {"sha256": "LATER"}}
    results.reference_revisions = [*results.reference_revisions, later]
    with pytest.raises(ValueError, match="is about other accepted answers"):
        results.guessing_controls_sentence
    results.several_answer_keys = frozenset()
    assert results.guessing_controls_sentence == ""


def test_always_zero_is_scored_on_the_reading_it_fits_best():
    """MOCK key: two households alike, and an accepted answer of $0 in one of them."""
    from policybench.paper_results import always_zero_weighted_rates

    tax = "federal_income_tax_before_refundable_credits"
    homes = ["scenario_000", "scenario_001"]
    scored = pd.DataFrame(
        [(home, *row) for home in homes for row in ((tax, 500.0), ("snap", 0.0))],
        columns=["scenario_id", "variable", "value"],
    )
    scenarios = pd.DataFrame({"scenario_id": homes, "total_income": 1000})
    rows = [{"readings": [k], "values": [x]} for k, x in enumerate((500.0, 0.0))]
    entry = {"scenario_id": homes[0], "facts": [], "outputs": [tax], "rows": rows}
    one = always_zero_weighted_rates(scored, scenarios, [])
    several = always_zero_weighted_rates(scored, scenarios, [entry])
    assert 0 < one["exact"] < 100
    assert several["exact"] == pytest.approx((one["exact"] + 100) / 2)


def _other_answers(accepted: dict | None) -> str:
    """What the timing sentence adds where outputs accept other answers too."""
    if accepted is None:
        return ""
    return (
        " The check does not recompute the other accepted answers, which were "
        f"{engines_said(accepted)}."
    )


def test_the_timing_sentence_names_both_engines_of_the_accepted_answers(
    tmp_path, monkeypatch
):
    """MOCK records. The answers were worked out with one engine and run again on the
    references' own: the sentence says both, from the sidecar, with or without a newer
    engine to check."""
    engine = r.policyengine_us_version
    accepted = {
        "engine_version": "policyengine-us 0.0.1",
        "run_again": {
            "engine_version": f"policyengine-us {engine}",
            "readings": 5,
            "sha256": "0" * 64,
        },
    }
    said = (
        f"worked out with policyengine-us 0.0.1 and run again on {engine} with the "
        "same results."
    )
    for newest, lead in (
        (engine, " The other accepted answers were "),
        ("9.9.9", " The check does not recompute the other accepted answers, which "),
    ):
        check = {"engine": newest, "outputs": 1984, "same": 1984, "differ": []}
        results = _with_timing(tmp_path, monkeypatch, _MOCK_october_timing(check))
        results.reference_revisions = deepcopy(r.reference_revisions)
        last = next(
            revision
            for revision in reversed(results.reference_revisions)
            if revision.get("kind") == "engine_upgrade"
        )
        last["accepted_readings"] = accepted
        sentence = results.engine_upgrade_timing_sentence
        assert lead in sentence and sentence.endswith(said)


@pytest.mark.parametrize("newest", [None, "9.9.9"])
@pytest.mark.parametrize("several", [False, True])
def test_the_timing_sentence_leaves_the_other_accepted_answers_out_of_the_check(
    tmp_path, monkeypatch, newest, several
):
    """MOCK records. A newer engine's sweep has one value for each output, so the
    sentence can't say it gives an output's other accepted answers. With no newer
    engine there is nothing to recompute, and an upgrade whose outputs each have one
    answer has none to mention."""
    engine = r.policyengine_us_version
    check = {"engine": newest or engine, "outputs": 1984, "same": 1984, "differ": []}
    results = _with_timing(tmp_path, monkeypatch, _MOCK_october_timing(check))
    results.reference_revisions = deepcopy(r.reference_revisions)
    last = next(
        revision
        for revision in reversed(results.reference_revisions)
        if revision.get("kind") == "engine_upgrade"
    )
    last.pop("accepted_readings", None)
    accepted = {"engine_version": "policyengine-us 9.9.8"} if several else None
    if several:
        last["accepted_readings"] = accepted
    sentence = results.engine_upgrade_timing_sentence
    says = "The check does not recompute the other accepted answers" in sentence
    assert says is (several and newest is not None)
    if says:
        assert sentence.endswith(_other_answers(accepted))


def _with_check_build(
    tmp_path, monkeypatch, check: dict, kept: list[dict]
) -> PaperResults:
    """MOCK timing record of a publication check on a MOCK reference build, in the
    MOCK audit folder, holding the exclusion records ``kept``."""
    build = tmp_path / "MOCK-audit/reference-build"
    build.mkdir(parents=True, exist_ok=True)
    (build / "reference_exclusions.json").write_text(json.dumps({"exclusions": kept}))
    monkeypatch.setattr(PaperResults, "engine_upgrade_audit_dir", str(build.parent))
    record = _MOCK_october_timing({"build": str(build), **check})
    return _with_timing(tmp_path, monkeypatch, record)


def test_the_check_scope_sentence_explains_a_differing_scored_count(
    tmp_path, monkeypatch
):
    """MOCK records: when the publication check scores more outputs than this
    snapshot, because its reference build predates exclusions the snapshot
    adds, the sentence after the timing sentence counts and dates those
    outputs from the build's record and the frozen one. It is empty when the
    counts agree or the timing sentence states no scored count, and a count
    the build does not explain stops the render."""
    engine = r.policyengine_us_version
    scored = r.scored_outputs_per_model
    # Records to leave out: the committed ones and the ones a release returned, so
    # there are some where nothing is left out of scoring.
    records = _exclusion_records()
    monkeypatch.setattr(PaperResults, "reference_exclusions", records)
    check = {
        "engine": "9.9.9",
        "outputs": 1984,
        "same": 1983,
        "differ": ["a|v"],
        "scored_differ": [],
        "excluded_differ": ["a|v"],
    }

    def counting(n: int) -> dict:
        return {**check, "scored_outputs": n, "scored_same": n}

    equal = _with_check_build(tmp_path, monkeypatch, counting(scored), records)
    assert f"for all {scored:,} scored outputs" in equal.engine_upgrade_timing_sentence
    assert equal.engine_upgrade_check_scope_sentence == ""
    one = _with_check_build(tmp_path, monkeypatch, counting(scored + 1), records[1:])
    assert one.engine_upgrade_check_scope_sentence == (
        f"The check counts as scored the {scored + 1:,} outputs the {engine} "
        f"reference build scores: the {scored:,} this snapshot scores and the "
        f"output excluded on {records[0]['decided_on']}."
    )
    two = _with_check_build(tmp_path, monkeypatch, counting(scored + 2), records[2:])
    days = " and ".join(sorted({e["decided_on"] for e in records[:2]}))
    assert two.engine_upgrade_check_scope_sentence == (
        f"The check counts as scored the {scored + 2:,} outputs the {engine} "
        f"reference build scores: the {scored:,} this snapshot scores and the "
        f"two outputs excluded on {days}."
    )
    with pytest.raises(ValueError, match="state why before publishing"):
        _with_check_build(
            tmp_path, monkeypatch, counting(scored + 2), records[1:]
        ).engine_upgrade_check_scope_sentence
    # A build that excludes an output this snapshot scores explains nothing.
    foreign = {**records[0], "scenario_id": "MOCK_scenario"}
    with pytest.raises(ValueError, match="state why before publishing"):
        _with_check_build(
            tmp_path, monkeypatch, counting(scored + 1), [*records[1:], foreign]
        ).engine_upgrade_check_scope_sentence
    # Nor does another folder than the audit's own, whatever the record names.
    elsewhere = {**counting(scored + 1), "build": str(tmp_path / "elsewhere")}
    with pytest.raises(ValueError, match="run the check again on that folder"):
        _with_check_build(
            tmp_path, monkeypatch, elsewhere, records[1:]
        ).engine_upgrade_check_scope_sentence
    # The timing sentence states no scored count, so there is none to explain.
    for stated in (
        {"engine": engine},
        {**counting(scored + 1), "same": 1984, "differ": [], "excluded_differ": []},
    ):
        assert (
            _with_check_build(
                tmp_path, monkeypatch, stated, records[1:]
            ).engine_upgrade_check_scope_sentence
            == ""
        )
    assert (
        _with_timing(tmp_path, monkeypatch, None).engine_upgrade_check_scope_sentence
        == ""
    )
    assert (
        "`{python} r.engine_upgrade_publication_sentence`"
        in (ROOT / "paper/index.qmd").read_text()
    )
    assert one.engine_upgrade_publication_sentence == (
        f"{one.engine_upgrade_timing_sentence} "
        f"{one.engine_upgrade_check_scope_sentence}"
    )
    assert equal.engine_upgrade_publication_sentence == (
        equal.engine_upgrade_timing_sentence
    )


def test_the_frozen_check_scope_sentence_counts_the_ruled_output():
    """The frozen record: the publication check scores the same outputs this snapshot
    scores (every exclusion is already in its reference build), so the scope sentence
    is empty and the combined publication sentence equals the timing sentence."""
    check = r.engine_upgrade_timing["publication_check"]
    built = {
        (e["scenario_id"], e["variable"])
        for e in load_reference_exclusions(ROOT / check["build"])
    }
    since = [
        (e["scenario_id"], e["variable"], e["decided_on"])
        for e in r.reference_exclusions
        if (e["scenario_id"], e["variable"]) not in built
    ]
    assert since == []
    assert check["scored_outputs"] == r.scored_outputs_per_model
    assert r.engine_upgrade_check_scope_sentence == ""
    assert r.engine_upgrade_publication_sentence == r.engine_upgrade_timing_sentence
    assert r.engine_upgrade_publication_sentence != ""


_EXPECTED_RENDERED_UPGRADE_STRINGS = (
    "On 2026-10-23 PolicyBench moved the references once more, "
    "from policyengine-us 2.41.0 to 2.60.0",
    "On 2026-12-03 PolicyBench moved the references from "
    "policyengine-us 2.60.0 to 2.165.7",
    "On 2026-12-06 PolicyBench moved the references from "
    "policyengine-us 2.165.7 to 2.173.0",
    "On 2026-12-19 PolicyBench moved the references from "
    "policyengine-us 2.173.0 to 2.238.19",
    "On 2026-12-20 PolicyBench moved the references from "
    "policyengine-us 2.238.19 to 2.239.12",
)


def _expected_rendered_upgrade_strings() -> tuple[str, ...]:
    """Those, and the last move's own, whichever release made it."""
    read_at = r.engine_upgrade_timing["pypi"]["read_at_utc"]
    return (
        *_EXPECTED_RENDERED_UPGRADE_STRINGS,
        f"On {r.engine_upgrade_date} PolicyBench moved the references from "
        f"policyengine-us {r.previous_policyengine_us_version} to "
        f"{r.policyengine_us_version}",
        f"PolicyBench checked PyPI on {read_at[:10]} at {read_at[11:16]} UTC",
    )


def test_rendered_paper_has_no_raw_python_and_dates_october_23_upgrade():
    """The rendered paper HTML contains no unrendered `{python}` template
    expressions and dates the October 23 and December 3 upgrades accurately."""
    html = (ROOT / "app/public/paper/web/index.html").read_text(encoding="utf-8")
    assert "{python}" not in html
    for needle in _expected_rendered_upgrade_strings():
        assert needle in html


def test_rendered_paper_pdf_has_no_raw_python_and_dates_october_23_upgrade():
    """The rendered paper PDF contains no unrendered `{python}` template
    expressions and dates the October 23 and December 3 upgrades accurately
    (explicitly skipped if neither pdftotext nor pypdf is installed)."""
    import shutil
    import subprocess

    pdf_path = ROOT / "app/public/paper/policybench.pdf"
    pdftotext = shutil.which("pdftotext")
    if pdftotext is not None:
        pdf_raw = subprocess.check_output(
            [pdftotext, str(pdf_path), "-"],
            text=True,
        )
    else:
        pypdf = pytest.importorskip("pypdf")
        reader = pypdf.PdfReader(pdf_path)
        pdf_raw = "\n".join(page.extract_text() or "" for page in reader.pages)
    pdf_text = " ".join(pdf_raw.split())
    assert "{python}" not in pdf_text
    for needle in _expected_rendered_upgrade_strings():
        assert needle in pdf_text


@pytest.mark.parametrize("release", ["this tree's", "20261220"])
def test_fixed_but_kept_engine_defect_records_are_counted_apart(release):
    """An engine-defect record the last upgrade rechecked whose new-engine
    value is its corrected value has a fixed defect: the paper counts it with
    the unstated inputs that keep it excluded, never as a defect "upstream
    has not fixed". Each such record names its second reason."""
    r = _release_20261220() if release == "20261220" else PaperResults()
    from policybench.cents import same_to_the_cent
    from policybench.paper_results import moves_beyond_tolerance

    last = r.last_engine_upgrade

    def gives(variable, value, engine_value):
        if "accepted_readings" in last.revision:
            return same_to_the_cent(variable, value, engine_value)
        return not moves_beyond_tolerance(variable, value, engine_value)

    field = "value_on_" + last.engine_version.replace(".", "_")
    records = {(e["scenario_id"], e["variable"]): e for e in r.reference_exclusions}
    # The audit's fix-module evidence: corrected values on an engine that still
    # has the defect (where later engine changes moved the output).
    import hashlib

    from policybench.paper_results import exclusion_basis

    paths = [
        path
        for audit in r.upgrade_audits
        for path in sorted((ROOT / audit / "evidence").glob("*.json"))
    ]
    evidence: dict = {}
    still_fixed: dict = {}
    for path in paths:
        doc = json.loads(path.read_text())
        if doc.get("kind") == "regeneration_evidence":
            for row in doc["items"]:
                if moves_beyond_tolerance(
                    row["variable"], row["engine_value"], row["corrected_value"]
                ):
                    key = (row["scenario_id"], row["variable"])
                    evidence.setdefault(key, []).append(row["corrected_value"])
        elif (
            doc.get("kind") == "defect_still_fixed_evidence"
            and doc.get("engine") == f"policyengine-us {last.engine_version}"
        ):
            gen_path = ROOT / doc["generator"]
            assert gen_path.is_file()
            assert (
                hashlib.sha256(gen_path.read_bytes()).hexdigest()
                == doc["generator_sha256"]
            )
            for row in doc["items"]:
                if row.get("defect_present") is False:
                    key = (row["scenario_id"], row["variable"])
                    still_fixed[key] = row
    expected_exact, expected_moved, further = set(), set(), set()
    for item in last.rechecked:
        key = (item["scenario_id"], item["variable"])
        record = records[key]
        if record["reason_code"] != "reference_engine_defect":
            continue
        recheck_val = float(item[field])
        targets = [float(record["alternative_value"]), *evidence.get(key, [])]
        matched_exact = any(gives(key[1], target, recheck_val) for target in targets)
        matched_moved = False
        if not matched_exact and key in still_fixed:
            ev = still_fixed[key]
            assert ev["root_cause"] in exclusion_basis(record).split("+")
            assert gives(key[1], float(ev["engine_value"]), recheck_val)
            matched_moved = True
        if matched_exact or matched_moved:
            # Each landed record stays excluded for one stated reason: the
            # unstated input a published record's note names (or a recheck finding
            # the output indeterminate on the stated facts), or a further engine
            # defect.
            noted = key in last.excluded_before and (
                "(unlisted input)" in record.get("note", "")
            )
            if noted or INDETERMINATE in item["reason"]:
                (expected_exact if matched_exact else expected_moved).add(key)
                assert (
                    INDETERMINATE in item["reason"]
                    or "second reason" in item["reason"]
                    or "unlisted-input reason" in item["reason"]
                ), key
            else:
                further.add(key)
                assert "rests on a further engine defect" in item["reason"], key
    expected = expected_exact | expected_moved
    assert r.engine_defect_fixed_kept_exact_keys == expected_exact
    assert r.engine_defect_fixed_kept_moved_keys == expected_moved
    assert r.engine_defect_fixed_kept_keys == expected
    assert r.engine_defect_further_defect_keys == further
    if release == "20261220":
        assert expected, "it keeps scenario_081's Massachusetts output"
    assert (
        r.engine_defect_unfixed_count
        + r.engine_defect_fixed_kept_count
        + r.engine_defect_further_defect_count
        == r.engine_defect_exclusion_count
    )
    assert r.engine_defect_present_count == (
        r.engine_defect_unfixed_count + r.engine_defect_further_defect_count
    )
    assert (
        r.engine_defect_present_count
        + r.unstated_input_exclusion_total
        + r.later_law_exclusion_count
        == r.excluded_output_count
    )
    # On 2.41.0 no engine-defect record rests on a defect the engine still
    # has (release 20261013); the count may be zero, never above the total.
    assert (
        0
        <= r.engine_defect_unfixed_root_cause_count
        <= (r.engine_defect_root_cause_count)
    )
    sentence = r.engine_defect_fixed_kept_sentence
    if not r.engine_defect_exclusion_count:
        assert sentence == ""
        assert r.engine_defect_unfixed_sentence == (
            "No output is excluded for an engine defect."
        )
        return
    assert f"policyengine-us {r.policyengine_us_version} computes" in sentence
    from policybench.paper_results import count_word

    kept = r.engine_defect_fixed_kept_count
    exact_n = len(expected_exact)
    moved_n = len(expected_moved)
    if moved_n == 0:
        if kept > 1 and kept == r.engine_defect_exclusion_count:
            assert f"computes all {count_word(kept)} at" in sentence
        elif kept > 1:
            assert f"computes {count_word(kept)} of them at" in sentence
    else:
        assert (
            f"computes {count_word(exact_n)} of them at their corrected values"
            in sentence
        )
        assert (
            "keeps the recorded defect fixed on one more whose total moved" in sentence
        )
        assert f"computes all {count_word(kept)} at" not in sentence
    paper = (ROOT / "paper/index.qmd").read_text()
    # Both sentences render inside engine_defect_class_sentence, which is never
    # empty, so an empty one never shows as code (final review finding 4).
    assert "`{python} excluded_classes_text`" in paper
    assert "excluded_classes_text = Markdown(r.excluded_classes_passage)" in paper
    assert (
        f"`reference_engine_defect` {r.engine_defect_class_sentence}"
        in r.excluded_classes_passage
    )
    assert "`{python} r.engine_defect_fixed_kept_sentence`" not in paper
    assert "`{python} r.engine_defect_further_defect_sentence`" not in paper
    for part in (sentence, r.engine_defect_further_defect_sentence):
        assert part in r.engine_defect_class_sentence
    if r.engine_defect_further_defect_count:
        assert f"found on {r.policyengine_us_version}" in (
            r.engine_defect_further_defect_sentence
        )
    # The abstract and the September audit paragraph take their sentences from
    # the accessors, which separate the defects the reference engine still has
    # from the records it fixes but keeps (pre-T review finding 4), and say so
    # when it still has none (release 20261013).
    assert "`{python} r.abstract_exclusion_sentence`" in paper
    assert "`{python} r.engine_defect_record_sentence`" in paper
    assert r.engine_defect_unfixed_sentence in r.engine_defect_record_sentence
    if r.engine_defect_unfixed_count:
        assert (
            f"still has the defect behind {r.engine_defect_unfixed_count} of them"
            in r.engine_defect_unfixed_sentence
        )
    else:
        assert r.engine_defect_unfixed_sentence == (
            f"policyengine-us {r.policyengine_us_version} no longer has the "
            "recorded defect behind any of them."
        )
    if r.engine_defect_present_count:
        assert (
            f"the {r.engine_defect_present_count} outputs whose references rest "
            "on engine defects" in r.abstract_exclusion_sentence
        )
    else:
        assert "No excluded output rests on an engine defect" in (
            r.abstract_exclusion_sentence
        )
    assert "They stay excluded until references built on a fixed engine" not in paper


def _MOCK_release(fixed: list[str], unfixed: int = 0, unlisted: int = 0):
    """The committed snapshot with a MOCK later release on MOCK households. It drops
    ``unlisted`` outputs for a fact left open and ``unfixed`` for a defect its engine
    still has. Its engine fixes the defect behind one more for each of ``fixed``, and
    that is what the recheck says still keeps it out."""
    results = PaperResults()
    last = r.last_engine_upgrade.revision
    records, rechecked = [], []
    for index in range(unlisted + unfixed + len(fixed)):
        record = {
            "scenario_id": f"MOCK_{index}",
            "variable": "snap",
            "reason_code": UNLISTED_INPUT if index < unlisted else ENGINE_DEFECT,
            "root_cause": "MOCK_defect",
            "unlisted_input": "MOCK input",
            # Only a note an earlier release published counts.
            "note": "MOCK (unlisted input)",
            "frozen_value": 0.0,
            "alternative_value": 50.0,
            "engine_version": last["engine_version"],
            "decided_on": "2099-01-01",
        }
        records.append(record)
        if index >= unlisted + unfixed:
            key = {name: record[name] for name in ("scenario_id", "variable")}
            says = fixed[index - unlisted - unfixed]
            rechecked.append(
                {**key, "kept_value": 0.0, "value_on_9_9_9": 50.4, "reason": says}
            )
    results.reference_exclusions = [*r.reference_exclusions, *records]
    results.reference_revisions = [
        *r.reference_revisions,
        {
            "kind": "engine_upgrade",
            "date": "2099-01-01",
            "engine_version": "policyengine-us 9.9.9",
            "previous_engine_version": last["engine_version"],
            "changed": [],
            "new_exclusions": records,
            "excluded_outputs_rechecked": rechecked,
            "regenerated_exclusions": [],
            "builder": last["builder"],
            "provenance": {"decisions_sha256": "MOCK"},
        },
    ]
    return results


_OPEN = f"MOCK. The answer is {INDETERMINATE}: MOCK."
_FURTHER = f"MOCK. The answer {FURTHER_DEFECT}: MOCK."
_KEEPS = "which keeps the value it was scored on. policyengine-us 9.9.9 gives it"


@pytest.mark.parametrize(
    ("mock", "sentence"),
    [
        (
            {"fixed": [_OPEN]},
            f"The release excludes one output, {_KEEPS} another value. Its reference "
            "rests on a defect that policyengine-us 9.9.9 fixes but still depends on "
            "facts the prompt leaves open.",
        ),
        (
            {"fixed": [_OPEN, _OPEN]},
            "The release excludes two outputs, which keep the values they were scored "
            "on. policyengine-us 9.9.9 gives each another value. Their references "
            "rest on defects that policyengine-us 9.9.9 fixes but still depend on "
            "facts the prompts leave open.",
        ),
        (
            {"fixed": [_FURTHER]},
            f"The release excludes one output, {_KEEPS} another value. Its reference "
            "rests on a defect that policyengine-us 9.9.9 fixes and on a further one "
            "it still has.",
        ),
        (
            {"fixed": [_OPEN], "unfixed": 2},
            "The release excludes three outputs, which keep the values they were "
            "scored on. policyengine-us 9.9.9 gives one of them another value. Of "
            "these, two rest on defects that policyengine-us 9.9.9 still has and one "
            "rests on a defect that policyengine-us 9.9.9 fixes but still depends on "
            "facts the prompts leave open.",
        ),
        (
            {"fixed": [_OPEN, _FURTHER, _OPEN], "unfixed": 1, "unlisted": 4},
            "The release excludes eight outputs, which keep the values they were "
            "scored on. policyengine-us 9.9.9 gives three of them another value. Of "
            "these, four depend on facts the prompts leave open, one rests on a "
            "defect that policyengine-us 9.9.9 still has, two rest on defects that "
            "policyengine-us 9.9.9 fixes but still depend on facts the prompts leave "
            "open and one rests on a defect that policyengine-us 9.9.9 fixes and on a "
            "further one it still has.",
        ),
        (
            {"fixed": [], "unfixed": 1},
            "The release excludes one output, whose value stayed the same. Its "
            "reference rests on a defect that policyengine-us 9.9.9 still has.",
        ),
    ],
)
def test_the_paper_never_says_the_engine_has_a_defect_it_fixed(mock, sentence):
    results = _MOCK_release(**mock)
    assert results.engine_upgrade_new_exclusion_sentence == sentence
    assert sentence in results.engine_upgrade_change_details
    # Every other sentence goes by the same classification.
    counts = Counter(mock["fixed"])
    assert results.engine_defect_fixed_kept_count == counts[_OPEN]
    assert results.engine_defect_further_defect_count == counts[_FURTHER]
    still = r.engine_defect_exclusion_count + mock.get("unfixed", 0)
    assert results.engine_defect_unfixed_count == still


def test_a_new_records_own_note_is_no_second_reason():
    """MOCK: only a note an earlier release published says why a fixed defect stays
    out. A new record's comes from this release's own wording."""
    results = _MOCK_release(fixed=["MOCK reason that states nothing"])
    assert "(unlisted input)" in results.reference_exclusions[-1]["note"]
    with pytest.raises(ValueError, match="names neither"):
        results.engine_upgrade_new_exclusion_sentence


@pytest.mark.parametrize("moved", [1, 2])
def test_a_changed_value_and_another_engines_value_are_told_apart(moved):
    from policybench.paper_results import _new_exclusion_lead

    lead = _new_exclusion_lead(3, moved, 1, "MOCK.1")
    assert lead == (
        f"{_new_exclusion_lead(3, moved)} policyengine-us MOCK.1 gives one of them "
        "another value."
    )


_ENTRY = {
    "scenario_id": "MOCK",
    "facts": [
        {
            "fact": "Not stated: MOCK.",
            "outputs": ["snap", "ssi"],
            "readings": [
                {"text": "One.", "source": "MOCK"},
                {"text": "Two.", "source": "MOCK"},
            ],
        }
    ],
    "outputs": ["snap", "ssi"],
    "rows": [
        {"readings": [0], "values": [1.0, 2.0]},
        {"readings": [1], "values": [50.0, 60.0]},
    ],
}


def _MOCK_run(folder: Path, entries: list[dict]) -> Path:
    """MOCK: a run folder whose sidecar names its readings record, as a release
    leaves it, after a revision that installed an older one."""
    record = folder / "reference_readings.json"
    record.write_text(json.dumps({"households": entries}))
    pin = {
        "sha256": hashlib.sha256(record.read_bytes()).hexdigest(),
        "households": len(entries),
        "outputs": sum(len(entry["outputs"]) for entry in entries),
    }
    old = {"sha256": "MOCK", "households": 9, "outputs": 9}
    revisions = [{"accepted_readings": old}, {"accepted_readings": pin}, {}]
    (folder / "reference_outputs.csv.meta.json").write_text(
        json.dumps({"revisions": revisions})
    )
    return folder


def test_a_run_reads_the_readings_record_its_sidecar_names(tmp_path):
    from policybench.paper_results import run_readings

    assert run_readings(_MOCK_run(tmp_path, [_ENTRY])) == [_ENTRY]


def test_a_readings_record_of_no_household_is_refused(tmp_path):
    """Even one its sidecar names. A run with one answer for each output has no
    record."""
    from policybench.paper_results import payload_readings, run_readings

    _MOCK_run(tmp_path, [])
    message = "reference_readings.json: 'households' must be a nonempty list"
    with pytest.raises(ValueError, match=message):
        run_readings(tmp_path)
    with pytest.raises(ValueError, match=message):
        payload_readings({}, tmp_path)


def test_a_run_without_a_readings_record_has_one_answer_for_each_output(tmp_path):
    from policybench.paper_results import run_readings

    sidecar = tmp_path / "reference_outputs.csv.meta.json"
    sidecar.write_text(json.dumps({"revisions": [{}]}))
    assert run_readings(tmp_path) == []
    (tmp_path / "reference_readings.json").write_text(
        json.dumps({"households": [_ENTRY]})
    )
    with pytest.raises(ValueError, match="the reference sidecar names no record"):
        run_readings(tmp_path)


def test_a_lost_or_changed_readings_record_is_refused(tmp_path):
    from policybench.paper_results import run_readings

    record = _MOCK_run(tmp_path, [_ENTRY]) / "reference_readings.json"
    record.write_text(record.read_text() + "\n")
    with pytest.raises(ValueError, match="is not the record the reference sidecar"):
        run_readings(tmp_path)
    record.unlink()
    with pytest.raises(ValueError, match="is missing, and the reference sidecar"):
        run_readings(tmp_path)


def test_a_readings_record_with_other_counts_than_its_sidecar_is_refused(tmp_path):
    from policybench.paper_results import run_readings

    sidecar = _MOCK_run(tmp_path, [_ENTRY]) / "reference_outputs.csv.meta.json"
    meta = json.loads(sidecar.read_text())
    meta["revisions"][1]["accepted_readings"]["outputs"] = 3
    sidecar.write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="the reference sidecar says otherwise"):
        run_readings(tmp_path)


def test_a_payload_scored_with_another_readings_record_is_refused(tmp_path):
    from policybench.paper_results import payload_readings
    from policybench.reference_readings import reference_readings_payload

    shown = {"referenceReadings": reference_readings_payload([_ENTRY], {})}
    assert payload_readings(shown, _MOCK_run(tmp_path, [_ENTRY])) == [_ENTRY]
    with pytest.raises(ValueError, match="is not the record the payload was scored"):
        payload_readings({}, tmp_path)
    (tmp_path / "reference_readings.json").unlink()
    sidecar = tmp_path / "reference_outputs.csv.meta.json"
    sidecar.write_text(json.dumps({"revisions": [{}]}))
    assert payload_readings({}, tmp_path) == []
    for payload in (shown, {"readingPicks": {"MOCK": {"MOCK": "1"}}}):
        with pytest.raises(ValueError, match="the run's record has none"):
            payload_readings(payload, tmp_path)


_SEVERAL_BECAUSE = (
    "the prompt or the question leaves a fact open, because a printed table or a "
    "rounding gives another amount than the exact rates, or because SNAP's amounts "
    "from October 2026, published after the reference freeze, count beside the earlier "
    "ones"
)


def _exclusion_records() -> list[dict]:
    """Real exclusion records to make a MOCK release from: the committed ones, and the
    ones that the release returned. So there are as many as the base release had,
    however few of them this one leaves out."""
    returned = r.last_engine_upgrade.revision.get("returned_exclusions", [])
    pool = [*r.reference_exclusions, *(item["record"] for item in returned)]
    return list({(x["scenario_id"], x["variable"]): x for x in pool}.values())


def _before_the_returns() -> list[dict]:
    """The frozen reference revisions up to the last that returned no output, since a
    MOCK release returns the same ones."""
    revisions = list(r.reference_revisions)
    while revisions[-1].get("returned_exclusions"):
        revisions.pop()
    return revisions


# How many outputs a MOCK release can return.
_EXCLUDED = len(_exclusion_records())


def _MOCK_open_release(
    *,
    readings=0,
    corrected=0,
    settled=0,
    scored=(0, 0),
    law=0,
    kept=0,
    both=0,
    whole=0,
):
    """The committed snapshot with a MOCK release that scores open questions.

    It returns ``readings`` excluded outputs that accept several answers, one a
    household, ``corrected`` with a corrected reference and ``settled`` as they were.
    ``scored`` more outputs accept several answers or are corrected and were scored
    all along. ``both`` of the returned outputs with several answers are corrected as
    well. The engine gives another value for the last ``law`` corrections, and the last
    ``kept`` of those keep the published value. The first ``whole`` corrections are
    worked out from the question's whole dollars, and only the cents move them.
    """
    from policybench.reference_record import WHOLE_DOLLARS_CAUSE

    results = PaperResults()
    earlier = _before_the_returns()
    last = earlier[-1]
    records = _exclusion_records()
    total = readings + corrected + settled
    gone, left = records[:total], records[total:]
    because = ["readings"] * readings + ["corrected"] * corrected
    because += ["settled"] * settled
    returned = [
        {
            "scenario_id": record["scenario_id"],
            "variable": record["variable"],
            "because": why,
            "decision": "MOCK",
            "record": record,
        }
        for record, why in zip(gone, because, strict=True)
    ]
    several = [(item["scenario_id"], item["variable"]) for item in returned][:readings]
    fixed = several[:both]
    fixed += [
        (item["scenario_id"], item["variable"])
        for item in returned
        if item["because"] == "corrected"
    ]
    several += [(f"MOCK_{index}", "snap") for index in range(scored[0])]
    fixed += [(f"MOCK_fixed_{index}", "snap") for index in range(scored[1])]
    changed = [
        {
            "scenario_id": scenario_id,
            "variable": variable,
            "previous": 900.0
            if index >= len(fixed) - kept
            else (5.0 if index < whole else 0.0),
            "regenerated": 900.0,
            "cause": WHOLE_DOLLARS_CAUSE
            if index < whole
            else ("a MOCK rule" if index % 2 == 0 else "another MOCK rule"),
            "basis": "MOCK.",
            "authorities": ["MOCK"],
            **(
                {"engine_value": 5.0}
                if index < whole or index >= len(fixed) - law
                else {}
            ),
        }
        for index, (scenario_id, variable) in enumerate(fixed)
    ]
    pin = {"sha256": "MOCK", "households": 0, "outputs": len(several)}
    pin |= {"engine_version": "policyengine-us 9.9.9"}
    results.reference_exclusions = left
    results.reference_readings = [
        {
            "scenario_id": scenario_id,
            "outputs": [v for s, v in several if s == scenario_id],
        }
        for scenario_id in dict.fromkeys(s for s, _ in several)
    ]
    results.reference_revisions = [
        *earlier,
        {
            "kind": "engine_upgrade",
            "date": "2099-01-01",
            "engine_version": "policyengine-us 9.9.9",
            "previous_engine_version": last["engine_version"],
            "changed": changed,
            "new_exclusions": [],
            "excluded_outputs_rechecked": [],
            "regenerated_exclusions": [],
            "returned_exclusions": returned,
            "accepted_readings": pin,
            "builder": last["builder"],
            "provenance": {"decisions_sha256": "MOCK"},
        },
    ]
    return results


@pytest.mark.parametrize(
    ("mock", "sentence"),
    [
        ({}, "The release returns no excluded output to scoring."),
        (
            {"readings": 1},
            "The release returns one excluded output to scoring. It accepts several "
            "answers.",
        ),
        (
            {"corrected": 1},
            "The release returns one excluded output to scoring. It has one answer, "
            "which the release changes.",
        ),
        (
            {"settled": 1},
            "The release returns one excluded output to scoring. It has one answer, "
            "which the prompt settles.",
        ),
        (
            {"readings": 3, "both": 1},
            "The release returns three excluded outputs to scoring. Each accepts "
            "several answers.",
        ),
        (
            {"readings": 1, "corrected": 1},
            "The release returns two excluded outputs to scoring. Of these, one "
            "accepts several answers and one has one answer, which the release "
            "changes.",
        ),
        (
            {"settled": 2},
            "The release returns two excluded outputs to scoring. Each has one "
            "answer, which the prompt settles.",
        ),
        (
            {"readings": 4, "corrected": 1, "settled": 2},
            "The release returns seven excluded outputs to scoring. Of these, four "
            "accept several answers and three have one answer. The release changes "
            "one of those three, and the prompt settles the others.",
        ),
        (
            {"corrected": 2, "settled": 1},
            "The release returns three excluded outputs to scoring. Each has one "
            "answer. The release changes two of those three, and the prompt settles "
            "the other.",
        ),
        (
            {"corrected": 1, "law": 1, "kept": 1},
            "The release returns one excluded output to scoring. It has one answer, "
            "whose published value the release keeps.",
        ),
        (
            {"corrected": 2, "law": 2, "kept": 2},
            "The release returns two excluded outputs to scoring. Each has one "
            "answer, whose published value the release keeps.",
        ),
        (
            {"readings": 2, "corrected": 1, "law": 1, "kept": 1},
            "The release returns three excluded outputs to scoring. Of these, two "
            "accept several answers and one has one answer, whose published value "
            "the release keeps.",
        ),
        (
            {"corrected": 2, "law": 1, "kept": 1},
            "The release returns two excluded outputs to scoring. Each has one "
            "answer. The release changes one of those two and keeps the published "
            "value of the other.",
        ),
        (
            {"corrected": 3, "law": 2, "kept": 2},
            "The release returns three excluded outputs to scoring. Each has one "
            "answer. The release changes one of those three and keeps the published "
            "values of the others.",
        ),
        (
            {"corrected": 1, "settled": 2, "law": 1, "kept": 1},
            "The release returns three excluded outputs to scoring. Each has one "
            "answer. The release keeps the published value of one of those three, and "
            "the prompt settles the others.",
        ),
        (
            {"readings": 1, "corrected": 3, "settled": 1, "law": 2, "kept": 2},
            "The release returns five excluded outputs to scoring. Of these, one "
            "accepts several answers and four have one answer. The release changes "
            "one of those four and keeps the published values of two more, and the "
            "prompt settles the other.",
        ),
        (
            # An output with several answers is counted with them, kept or not.
            {"readings": 1, "both": 1, "law": 1, "kept": 1},
            "The release returns one excluded output to scoring. It accepts several "
            "answers.",
        ),
    ],
)
def test_the_paper_says_how_the_returned_outputs_are_scored(mock, sentence):
    results = _MOCK_open_release(**mock)
    assert results.engine_upgrade_returned_sentence == sentence
    total = sum(mock.get(name, 0) for name in ("readings", "corrected", "settled"))
    assert results.engine_upgrade_returned_count == total
    assert results.engine_upgrade_returned_with_one_answer_count == total - mock.get(
        "readings", 0
    )
    # A return is not an engine fix.
    assert results.engine_upgrade_restored_count == 0
    assert (sentence in results.engine_upgrade_change_details) == bool(total)
    assert results.excluded_output_count == _EXCLUDED - total


@pytest.mark.parametrize(
    ("mock", "sentence"),
    [
        ({}, "The release changes no reference."),
        (
            {"corrected": 1},
            "The release changes one reference, for this reason: a MOCK rule. "
            "policyengine-us 9.9.9 gives the new value.",
        ),
        (
            {"scored": (0, 1), "law": 1},
            "The release changes one reference, for this reason: a MOCK rule. "
            "policyengine-us 9.9.9 gives another value.",
        ),
        (
            {"corrected": 2, "scored": (0, 1)},
            "The release changes three references, for these reasons: a MOCK rule "
            "(two) and another MOCK rule (one). policyengine-us 9.9.9 gives each "
            "new value.",
        ),
        (
            {"corrected": 2, "law": 2},
            "The release changes two references, for these reasons: a MOCK rule (one) "
            "and another MOCK rule (one). policyengine-us 9.9.9 gives another value "
            "for each.",
        ),
        (
            {"readings": 1, "both": 1, "scored": (0, 2), "law": 1},
            "The release changes three references, for these reasons: a MOCK rule "
            "(two) and another MOCK rule (one). policyengine-us 9.9.9 gives two of the "
            "new values, and another value for the other one.",
        ),
        (
            {"corrected": 1, "law": 1, "kept": 1},
            "The release keeps one published reference that policyengine-us 9.9.9 "
            "doesn't give, for this reason: a MOCK rule.",
        ),
        (
            {"corrected": 2, "law": 2, "kept": 2},
            "The release keeps two published references that policyengine-us 9.9.9 "
            "doesn't give, for these reasons: a MOCK rule (one) and another MOCK rule "
            "(one).",
        ),
        (
            {"corrected": 2, "law": 2, "kept": 1},
            "The release changes one reference, for this reason: a MOCK rule. "
            "policyengine-us 9.9.9 gives another value. The release also keeps one "
            "published reference that policyengine-us 9.9.9 doesn't give, for this "
            "reason: another MOCK rule.",
        ),
        (
            {"corrected": 5, "law": 4, "kept": 2},
            "The release changes three references, for these reasons: a MOCK rule "
            "(two) and another MOCK rule (one). policyengine-us 9.9.9 gives one of the "
            "new values, and another value for the other two. The release also "
            "keeps two published references that policyengine-us 9.9.9 doesn't give, "
            "for these reasons: another MOCK rule (one) and a MOCK rule (one).",
        ),
    ],
)
def test_the_paper_says_how_many_references_were_corrected_and_why(mock, sentence):
    results = _MOCK_open_release(**mock)
    assert results.engine_upgrade_corrected_sentence == sentence
    count = results.engine_upgrade_corrected_count
    kept = mock.get("kept", 0)
    total = mock.get("corrected", 0) + mock.get("both", 0)
    total += mock.get("scored", (0, 0))[1]
    assert count == total - kept
    details = results.engine_upgrade_change_details
    assert (sentence in details) == bool(count + kept)
    # The engine's own moves are counted without them.
    assert results.engine_upgrade_scored_change_count == 0
    leads = ["The move", "Apart from the reference that a ruling changes, the move"]
    leads.append("Apart from the references that rulings change, the move")
    assert results.engine_upgrade_change_summary_sentence == (
        f"{leads[min(count, 2)]} changes no scored reference, by any amount, and "
        "removes no output from scoring."
    )
    assert len(results.otherwise_set_references) == mock.get("law", 0)
    # A reference that the engine doesn't give isn't a defect of the engine's.
    lead = results.engine_defect_limitation_lead
    assert lead.count("outputs") == 1 and "another value" not in lead
    assert f"{results.engine_defect_present_count} outputs, recorded as " in lead


_WHOLE = (
    "{} from the whole dollars that the {}. policyengine-us 9.9.9 gives the same {}, "
    "to within half a cent, when it gets the same whole dollars. Its own run uses the "
    "household data with its cents, which no model saw, and gives {}."
)
_ONE = ("question shows", "amount", "another")
_MORE = ("questions show", "amounts", "others")


@pytest.mark.parametrize(
    ("mock", "corrected", "returned", "summary", "phrase"),
    [
        (
            {"scored": (0, 1), "whole": 1},
            "The release changes one of the {} references, and works "
            + _WHOLE.format("it out", *_ONE),
            "The release returns no excluded output to scoring.",
            "Apart from the reference worked out from the questions' whole dollars, "
            "the move changes no scored reference",
            "works out one scored reference from the whole dollars that the question "
            "shows, and computes each of the others with",
        ),
        (
            {"corrected": 2, "scored": (0, 3), "whole": 3, "law": 1},
            "The release changes five of the {} references. Two of them change for "
            "these reasons: another MOCK rule (one) and a MOCK rule (one). "
            "policyengine-us 9.9.9 gives one of those values, and another value for "
            "the other one. The release works "
            + _WHOLE.format("out the other three of the five", *_MORE),
            "The release returns two excluded outputs to scoring. Each has one answer, "
            "which the release works out from the question's whole dollars.",
            "Apart from the references that rulings change and the ones worked out "
            "from the questions' whole dollars, the move changes no scored reference",
            "works out three scored references from the whole dollars that the "
            "questions show, sets one to another value than policyengine-us "
            "{engine}'s, for a reason that the reference sidecar gives, and computes "
            "each of the others with",
        ),
        (
            {"scored": (0, 2), "whole": 1, "law": 1},
            "The release changes two of the {} references. One of them changes for "
            "this reason: another MOCK rule. policyengine-us 9.9.9 gives another "
            "value. The release works " + _WHOLE.format("out the other one", *_ONE),
            "The release returns no excluded output to scoring.",
            "Apart from the reference that a ruling changes and the one worked out ",
            None,
        ),
        (
            {"scored": (0, 2), "whole": 2},
            "The release changes two of the {} references, and works "
            + _WHOLE.format("out both", *_MORE),
            "The release returns no excluded output to scoring.",
            "Apart from the references worked out from the questions' whole dollars, ",
            None,
        ),
        (
            {"scored": (0, 5), "whole": 3, "law": 1, "kept": 1},
            None,
            "The release returns no excluded output to scoring.",
            "Apart from the reference that a ruling changes and the ones worked out ",
            None,
        ),
        (
            {"readings": 2, "corrected": 4, "settled": 1, "whole": 3, "law": 1},
            None,
            "The release returns seven excluded outputs to scoring. Of these, two "
            "accept several answers and five have one answer. Of those five, the "
            "release changes one and works out three from the question's whole "
            "dollars, and the prompt settles one.",
            "Apart from the reference that a ruling changes and the ones worked out "
            "from the questions' whole dollars, the move changes",
            None,
        ),
        (
            {"corrected": 4, "whole": 1, "law": 2, "kept": 1},
            None,
            "The release returns four excluded outputs to scoring. Each has one "
            "answer. Of those four, the release changes two, keeps the published "
            "value of one, and works out one from the question's whole dollars.",
            "Apart from the references that rulings change and the one worked out from",
            None,
        ),
    ],
)
def test_the_paper_names_the_references_from_whole_dollars_apart(
    mock, corrected, returned, summary, phrase
):
    """They aren't called corrected, and no count takes them for one that is."""
    from policybench.paper_results import count_word

    results = _MOCK_open_release(**mock)
    said = results.engine_upgrade_corrected_sentence
    if corrected:
        assert said == corrected.format(f"{results.total_outputs_per_model:,}")
    # The first number is every reference that changes, by its rows, and the two that
    # follow are its parts.
    changed = sum(
        change["previous"] != change["regenerated"]
        for change in results.last_engine_upgrade.corrections
    )
    assert f"The release changes {count_word(changed)} of the " in said
    parts = results.engine_upgrade_corrected_count, mock["whole"]
    assert sum(parts) == changed
    assert "whole dollars (" not in results.engine_upgrade_corrected_sentence
    assert results.engine_upgrade_returned_sentence == returned
    assert results.engine_upgrade_change_summary_sentence.startswith(summary)
    if phrase:
        engine = results.policyengine_us_version
        assert results.reference_source_phrase == phrase.format(engine=engine)
    assert len(results.whole_dollar_references) == mock["whole"]
    assert len(results.otherwise_set_references) == mock.get("law", 0)


@pytest.mark.parametrize(
    ("moved", "says"),
    [
        (0, None),
        (1, "One of them also moves for another reason, which the reference sidecar"),
        (2, "Two of them also move for another reason, which the reference sidecar"),
    ],
)
def test_the_paper_says_how_many_whole_dollar_references_also_moved_otherwise(
    moved, says
):
    """MOCK: the engine's own run no longer gives the published amount for the first
    ``moved``, so more than the cents is behind those. A cent isn't a move."""
    results = _MOCK_open_release(scored=(0, 3), whole=3)
    changes = results.reference_revisions[-1]["changed"]
    changes[2]["previous"] = 5.01
    for change in changes[:moved]:
        change["previous"] = 30.0
    sentence = results.engine_upgrade_corrected_sentence
    assert ("another reason" in sentence) == bool(says)
    if says:
        assert sentence.endswith(f"{says} gives.")


def test_the_parts_have_to_add_up_to_the_references_that_change():
    """MOCK: a whole-dollar reference at its published value is no change, so the first
    number would be too high."""
    results = _MOCK_open_release(scored=(0, 3), whole=3)
    changes = results.reference_revisions[-1]["changed"]
    assert "changes three of the" in results.engine_upgrade_corrected_sentence
    changes[0]["previous"] = changes[0]["regenerated"]
    with pytest.raises(ValueError, match="2 references have another value than the"):
        results.engine_upgrade_corrected_sentence


@pytest.mark.parametrize(
    ("rulings", "whole", "engines", "says"),
    [
        (
            1,
            0,
            1,
            "The release changes two of the 1,984 references. One of them changes for "
            "this reason: a MOCK rule. policyengine-us 9.9.9 gives that value. The "
            "other one of the two changes because policyengine-us 9.9.9 gives another "
            "value.",
        ),
        (
            0,
            0,
            1,
            "The release changes one of the 1,984 references, because policyengine-us "
            "9.9.9 gives another value.",
        ),
        (
            0,
            0,
            2,
            "The release changes two of the 1,984 references, because policyengine-us "
            "9.9.9 gives other values.",
        ),
        (
            2,
            0,
            0,
            "The release changes two references, for this reason: a MOCK rule. "
            "policyengine-us 9.9.9 gives each new value.",
        ),
    ],
)
def test_every_reference_that_changes_counts(rulings, whole, engines, says):
    """MOCK: the ones that only the engine moves too, by a hair, with no reference from
    whole dollars."""
    assert _told(rulings, whole, engines) == says


@pytest.mark.parametrize("rulings", [0, 2])
def test_the_engines_own_moves_count_beside_whole_dollars(rulings):
    told, total = _told(rulings, 3, 2), "seven" if rulings else "five"
    assert told.startswith(f"The release changes {total} of the 1,984 references. ")
    lead = "Two of them change for" if rulings else "It works out three of them from"
    assert f"references. {lead}" in told
    assert told.count("works out three of them from the whole dollars") == 1
    assert told.endswith(
        f" The other two of the {total} change because policyengine-us 9.9.9 gives "
        "other values."
    )
    # The parts have to give every change a place.
    with pytest.raises(ValueError, match=" references have another value than the"):
        _told(rulings, 3, 2, lost=1)
    with pytest.raises(ValueError, match="1 references have another value than the"):
        _told(0, 0, 0, lost=1)


def _told(rulings: int, whole: int, engines: int, lost: int = 0) -> str:
    """The sentences on so many MOCK changes. ``lost`` ones have a ruling, and the
    list of corrections lacks them."""
    from policybench.paper_results import corrected_references_sentence
    from policybench.reference_record import WHOLE_DOLLARS_CAUSE

    moved = {"variable": "snap", "previous": 10.0, "regenerated": 10.001}
    ruled = {**moved, "authorities": ["MOCK"], "cause": "a MOCK rule"}
    dollars = {**ruled, "cause": WHOLE_DOLLARS_CAUSE, "engine_value": 10.0}
    corrections = [ruled] * rulings + [dollars] * whole
    changes = [*corrections, *[moved] * engines, *[ruled] * lost]
    return corrected_references_sentence(corrections, "9.9.9", 1984, changes)


def test_the_references_that_change_are_split_as_the_card_does():
    """MOCK: more reasons than a sentence holds, and one published value kept."""
    from policybench.paper_results import corrected_references_sentence
    from policybench.reference_record import WHOLE_DOLLARS_CAUSE

    def change(cause, **more):
        return {
            "variable": "snap",
            "previous": 1.0,
            "regenerated": 2.0,
            "cause": cause,
            **more,
        }

    changes = [
        *(change(f"MOCK {n}") for n in range(6)),
        *(change(f"MOCK {n}", engine_value=3.0) for n in range(41)),
        change("a MOCK premium", regenerated=1.0, engine_value=3.0),
        *(change(WHOLE_DOLLARS_CAUSE, engine_value=3.0) for _ in range(7)),
        *(change(WHOLE_DOLLARS_CAUSE, engine_value=1.0) for _ in range(71)),
        # Whole dollars can move a reference by less than half a cent. It's another
        # value in the file, so it counts.
        *(
            change(WHOLE_DOLLARS_CAUSE, regenerated=1.002, engine_value=1.0)
            for _ in range(5)
        ),
    ]
    assert corrected_references_sentence(changes, "9.9.9", 1984) == (
        "The release changes 130 of the 1,984 references. For 47 of them the reference "
        "sidecar gives the reason. policyengine-us 9.9.9 gives six of those values, "
        "and another value for the other 41. The release also keeps one published "
        "reference that policyengine-us 9.9.9 doesn't give, for this reason: a MOCK "
        "premium. The release works out the other 83 of the 130 from the whole dollars "
        "that the questions show. policyengine-us 9.9.9 gives the same amounts, to "
        "within half a cent, when it gets the same whole dollars. Its own run uses the "
        "household data with its cents, which no model saw, and gives others. Seven of "
        "them also move for another reason, which the reference sidecar gives."
    )
    # A ruling can change one by less than half a cent, and that's a change as well.
    changes.append(change("a MOCK rule", regenerated=1.001))
    told = corrected_references_sentence(changes, "9.9.9", 1984)
    assert told.startswith("The release changes 131 of the 1,984 references. For 48 ")
    assert "also keeps one published reference" in told


def test_more_reasons_than_a_sentence_holds_are_left_to_the_sidecar():
    from policybench.paper_results import MOST_CAUSES, corrected_references_sentence

    changes = [
        {"variable": "snap", "previous": 1.0, "regenerated": 2.0, "cause": f"MOCK {n}"}
        for n in range(MOST_CAUSES + 1)
    ]
    few = corrected_references_sentence(changes[1:], "9.9.9", 1984)
    assert "MOCK 1 (one)" in few and "sidecar" not in few
    many = corrected_references_sentence(changes, "9.9.9", 1984)
    assert "MOCK" not in many
    assert many.startswith(
        "The release changes six references, each for the reason that the reference "
        "sidecar gives for it. "
    )


def test_a_reference_that_keeps_its_value_is_not_called_corrected():
    """MOCK: one that the engine doesn't give is kept against it, and the engine's own
    is neither corrected nor kept."""
    results = _MOCK_open_release(corrected=2, scored=(0, 1), law=1)
    changes = results.reference_revisions[-1]["changed"]
    for change in changes[1:]:
        change["previous"] = change["regenerated"]
    assert results.engine_upgrade_corrected_count == 1
    assert results.engine_upgrade_corrected_sentence == (
        "The release changes one reference, for this reason: a MOCK rule. "
        "policyengine-us 9.9.9 gives the new value. The release also keeps one "
        "published reference that policyengine-us 9.9.9 doesn't give, for this "
        "reason: a MOCK rule."
    )
    assert results.engine_upgrade_returned_counts == {
        "several": 0,
        "corrected": 1,
        "kept": 0,
        "settled": 1,
    }
    # Another value is a correction, however near it is.
    [amount, *_] = [c for c in changes[1:] if type(c["regenerated"]) is float]
    amount["previous"] = math.nextafter(amount["regenerated"], math.inf)
    assert results.engine_upgrade_corrected_count == 2
    assert "The release changes two ref" in results.engine_upgrade_corrected_sentence


def test_every_passage_on_exclusions_reads_well_with_none(monkeypatch):
    """MOCK: a release that scores every output again."""
    results = _MOCK_open_release(settled=_EXCLUDED - 1, readings=1, scored=(1, 0))
    assert results.reference_exclusions == []
    monkeypatch.setattr(
        PaperResults, "_audit_rows", [{"failure_source": "llm_error"}], raising=True
    )
    assert results.abstract_exclusion_sentence == (
        "PolicyBench excludes no output from scoring."
    )
    assert results.excluded_outputs_passage == "No output is excluded from scoring."
    assert results.engine_defect_record_sentence == (
        "No output is excluded for an engine defect now."
    )
    assert results.engine_upgrade_rechecked_sentence == (
        "The move leaves no output excluded."
    )
    total = results.total_outputs_per_model_fmt
    assert results.scored_outputs_passage == (
        f"Every model is scored on all {total} of its requested outputs. The record of "
        "accepted answers (`reference_readings.json`) travels with the frozen run and "
        "the manifest pins it."
    )
    classes = results.excluded_classes_passage
    assert "No output is excluded from scoring in this snapshot, so no row has one" in (
        classes
    )
    assert results.engine_defect_limitation_lead == (
        "the reference engine can carry defects the audits have not found"
    )
    # No passage counts to zero.
    for text in (classes, results.scored_outputs_passage):
        assert not re.search(r"\b(0|no) (outputs|exclusions|households)\b", text)
    # A row that still has a class for excluded outputs stops the paper.
    rows = [{"failure_source": "reference_later_law"}]
    monkeypatch.setattr(PaperResults, "_audit_rows", rows, raising=True)
    with pytest.raises(ValueError, match="no output is excluded, and rows have"):
        results.excluded_classes_passage


def passages_on_exclusions_read_well(results: PaperResults) -> None:
    """For a release that excludes one output or more, of any reasons."""
    count = results.engine_defect_exclusion_count
    lead = f"The exclusion record holds {count} engine-defect exclusion"
    starts = {
        0: "No output is excluded for an engine defect now.",
        1: f"{lead} in 1 household across 1 root cause, and ",
    }
    record = results.engine_defect_record_sentence
    assert record.startswith(starts.get(count, f"{lead}s in "))
    assert not count or record.endswith(results.engine_defect_unfixed_sentence)
    classes = results.excluded_classes_passage
    assert results.engine_defect_class_sentence in classes
    assert f"({results.unlisted_input_exclusion_count} in this snapshot)" in classes
    assert f"Together they remove {results.excluded_output_phrase} in" in classes
    assert results.excluded_output_phrase.startswith(
        "one output" if results.excluded_output_count == 1 else ""
    )
    scored, asked = (
        results.scored_outputs_per_model_fmt,
        results.total_outputs_per_model_fmt,
    )
    assert results.scored_outputs_passage.startswith(
        f"Every model is scored on {scored} of its {asked} requested outputs. "
        "The exclusion record "
    )
    for part in (
        results.engine_upgrade_rechecked_sentence,
        results.still_excluded_sentence,
        results.excluded_outputs_by_engine_sentence,
    ):
        assert part in results.excluded_outputs_passage
    text = f"{record} {classes} {results.excluded_outputs_passage}"
    assert not re.search(r"\b(1|one) (outputs|exclusions|households|records)\b", text)


def test_the_passages_on_exclusions_keep_their_words_where_there_are_some():
    """The committed snapshot's own record."""
    if not r.reference_exclusions:
        pytest.skip("the committed snapshot excludes no output")
    passages_on_exclusions_read_well(r)


@pytest.mark.parametrize("reason", REASONS)
@pytest.mark.parametrize("left", [1, 3])
def test_the_passages_on_exclusions_read_well_with_one_or_a_few_left(left, reason):
    """MOCK: a release that leaves one output out, or a few, for one reason."""
    records = [
        record for record in _exclusion_records() if record["reason_code"] == reason
    ][:left]
    if len(records) < left and reason != LATER_LAW:
        pytest.skip(f"the committed records have {len(records)} for {reason}")
    results = _MOCK_open_release(settled=_EXCLUDED - 1, readings=1, scored=(1, 0))
    results.reference_exclusions = records
    # They stay out, so they aren't among the returned ones.
    kept = {(record["scenario_id"], record["variable"]) for record in records}
    last = results.reference_revisions[-1]
    last["returned_exclusions"] = [
        item
        for item in last["returned_exclusions"]
        if (item["scenario_id"], item["variable"]) not in kept
    ]
    # The freeze counts the flagged ones among what the release leaves out.
    results.manifest = deepcopy(r.manifest)
    made = results.manifest["audit_annotation_artifacts"]["developer_adjudications"]
    flagged = made["judge_flagged_by_reference_verdict"]
    flagged["engine_defect"] = min(
        flagged.get("engine_defect", 0), results.engine_defect_exclusion_count
    )
    passages_on_exclusions_read_well(results)
    assert results.excluded_output_count == len(records)


def test_the_whole_dollar_claim_needs_a_run_of_the_named_engine():
    """The paper says that the references' engine gives the same amounts from the whole
    dollars. Only the readings show that, so that engine has to have run them."""
    results = _MOCK_open_release(readings=1, scored=(0, 2), law=2, whole=2)
    last = results.reference_revisions[-1]
    claim = (
        "gives the same amounts, to within half a cent, when it gets the same whole "
        "dollars"
    )
    for ran in (
        {"engine_version": "policyengine-us 9.9.8"},
        {},
    ):
        last["accepted_readings"] = ran
        with pytest.raises(ValueError, match="has no run of policyengine-us 9.9.9 on"):
            results.engine_upgrade_corrected_sentence
    for ran in (
        {"engine_version": "policyengine-us 9.9.9"},
        {
            "engine_version": "policyengine-us 9.9.8",
            "run_again": {"engine_version": "policyengine-us 9.9.9"},
        },
    ):
        last["accepted_readings"] = ran
        assert claim in results.engine_upgrade_corrected_sentence


def test_one_reason_for_several_corrections_is_given_once():
    from policybench.paper_results import corrected_references_sentence

    changes = [{"cause": "a MOCK rule"}] * 2
    assert corrected_references_sentence(changes, "9.9.9", 1984) == (
        "The release changes two references, for this reason: a MOCK rule. "
        "policyengine-us 9.9.9 gives each new value."
    )


@pytest.mark.parametrize(
    ("mock", "sentence"),
    [
        ({}, "Each scored output has one accepted answer."),
        (
            {"scored": (1, 0)},
            f"One scored output accepts several answers, because {_SEVERAL_BECAUSE}.",
        ),
        (
            {"scored": (12, 0)},
            "12 scored outputs in 12 households accept several answers, because "
            f"{_SEVERAL_BECAUSE}.",
        ),
    ],
)
def test_the_paper_says_how_many_outputs_accept_several_answers(mock, sentence):
    results = _MOCK_open_release(**mock)
    assert results.several_answers_sentence.startswith(sentence)
    assert results.several_answer_count == mock.get("scored", (0,))[0]
    # How a model is scored on them is said only where there are any.
    told = "the highest weighted exact-match rate there. Every other score keeps"
    assert (told in results.several_answers_sentence) == bool(mock)


def test_several_outputs_of_one_household_share_its_open_facts():
    from policybench.paper_results import several_answers_sentence

    assert several_answers_sentence(3, 1).startswith(
        "Three scored outputs in one household accept several answers, because "
        f"{_SEVERAL_BECAUSE}."
    )


def test_an_output_cannot_be_excluded_and_accept_several_answers():
    results = _MOCK_open_release()
    record = _exclusion_records()[0]
    results.reference_exclusions = [record]
    results.reference_readings = [
        {"scenario_id": record["scenario_id"], "outputs": [record["variable"]]}
    ]
    with pytest.raises(ValueError, match="both excluded and accepted"):
        results.several_answer_count


@pytest.mark.parametrize("why", ["readings", "corrected", "settled", "MOCK"])
def test_a_return_that_gives_another_reason_than_the_records_is_refused(why):
    results = _MOCK_open_release(readings=1, corrected=1, settled=1)
    entries = results.reference_revisions[-1]["returned_exclusions"]
    for entry in entries:
        entry["because"] = why
    with pytest.raises(ValueError, match=f"scored again because '{why}'"):
        results.engine_upgrade_returned_counts


def test_an_upgrade_can_return_an_output_before_any_has_several_answers():
    """MOCK: no revision installs a readings record, so nothing it returns can have
    accepted several answers."""
    results = _MOCK_open_release(settled=1)
    results.reference_revisions = [
        {name: value for name, value in revision.items() if name != "accepted_readings"}
        for revision in results.reference_revisions
    ]
    assert results.engine_upgrade_returned_counts == {
        "several": 0,
        "corrected": 0,
        "kept": 0,
        "settled": 1,
    }
    del results.engine_upgrade_returned_counts
    results.reference_revisions[-1]["returned_exclusions"][0]["because"] = "readings"
    with pytest.raises(ValueError, match="scored again because 'readings'"):
        results.engine_upgrade_returned_counts


def test_a_later_readings_record_does_not_change_what_an_upgrade_returned():
    """MOCK: once another release installs its own record, this release's list says
    which of its returned outputs accepted several answers."""
    results = _MOCK_open_release(readings=2, corrected=1)
    results.reference_readings = []
    later = {"accepted_readings": {"sha256": "MOCK later"}}
    results.reference_revisions = [*results.reference_revisions, later]
    assert results.engine_upgrade_returned_counts == {
        "several": 2,
        "corrected": 1,
        "kept": 0,
        "settled": 0,
    }


def test_an_output_cannot_be_both_an_engine_fix_and_a_return():
    results = _MOCK_open_release(readings=1)
    revision = results.reference_revisions[-1]
    revision["regenerated_exclusions"] = revision["returned_exclusions"]
    with pytest.raises(ValueError, match="both as an engine fix and as a return"):
        results.engine_upgrades


@pytest.mark.parametrize("kept", [0, 1, _EXCLUDED - 2])
def test_the_paper_says_how_many_outputs_stay_excluded_and_why(kept):
    results = _MOCK_open_release(settled=_EXCLUDED - kept)
    sentence = results.still_excluded_sentence
    assert results.still_excluded_count == kept
    if kept == 0:
        assert sentence == "No output that an earlier release excluded stays excluded."
    elif kept == 1:
        assert sentence.startswith(
            "One output that an earlier release excluded stays excluded, because its "
            "reference "
        )
    else:
        assert sentence.startswith(
            f"{kept} outputs that earlier releases excluded stay excluded: "
        )


def test_each_reason_for_staying_excluded_is_counted_once():
    from policybench.paper_results import still_excluded_sentence

    three = {UNLISTED_INPUT: 1, ENGINE_DEFECT: 0, LATER_LAW: 2}
    assert still_excluded_sentence(three) == (
        "Three outputs that earlier releases excluded stay excluded: one depends on "
        "an input the prompt does not state and two rest on law or an official amount "
        "published after the reference freeze."
    )
    assert still_excluded_sentence({ENGINE_DEFECT: 12}) == (
        "12 outputs that earlier releases excluded stay excluded, because their "
        "references rest on an engine defect."
    )


def _MOCK_excluding(**counts: int) -> PaperResults:
    """MOCK: a snapshot whose first references exclude so many outputs for each
    reason."""
    codes = {"unlisted": UNLISTED_INPUT, "defect": ENGINE_DEFECT, "law": LATER_LAW}
    results = PaperResults()
    results.reference_revisions = []
    results.reference_exclusions = [
        {
            "scenario_id": f"MOCK_{name}_{index}",
            "variable": "snap",
            "reason_code": codes[name],
            "root_cause": "MOCK_cause",
            "unlisted_input": "MOCK input",
            "frozen_value": 0.0,
            "alternative_value": 50.0,
            "engine_version": "policyengine-us 9.9.9",
            "decided_on": "2099-01-01",
        }
        for name, count in counts.items()
        for index in range(count)
    ]
    return results


_NO_DEFECT = (
    " No excluded output rests on an engine defect the audits found that "
    f"policyengine-us {r.policyengine_us_version} still has."
)
_EXCLUDES = "PolicyBench excludes from scoring, for every model, the "


@pytest.mark.parametrize(
    ("counts", "sentence"),
    [
        ({}, "PolicyBench excludes no output from scoring."),
        (
            {"unlisted": 1},
            f"{_EXCLUDES}one output whose reference depends on an input the prompt "
            f"does not state.{_NO_DEFECT}",
        ),
        (
            {"law": 2},
            f"{_EXCLUDES}two outputs whose references rest on law or an official "
            f"amount published after the freeze.{_NO_DEFECT}",
        ),
        (
            {"unlisted": 5, "law": 1},
            f"{_EXCLUDES}5 outputs whose references depend on an input the prompt "
            "does not state and the one whose reference rests on law or an official "
            f"amount published after the freeze.{_NO_DEFECT}",
        ),
        (
            {"defect": 1},
            f"{_EXCLUDES}one output whose reference rests on an engine defect the "
            "audits found and upstream has not fixed.",
        ),
        (
            {"defect": 3, "unlisted": 1, "law": 4},
            f"{_EXCLUDES}3 outputs whose references rest on engine defects the audits "
            "found and upstream has not fixed, the one whose reference depends on an "
            "input the prompt does not state, and four whose references rest on law or "
            "an official amount published after the freeze.",
        ),
    ],
)
def test_the_abstract_names_only_the_reasons_there_are(counts, sentence):
    assert _MOCK_excluding(**counts).abstract_exclusion_sentence == sentence


def test_the_exclusion_sentences_hold_with_no_exclusion_and_with_one():
    empty, one = _MOCK_excluding(), _MOCK_excluding(defect=1)
    version = r.policyengine_us_version
    assert empty.excluded_output_households_by_reason == {
        UNLISTED_INPUT: 0,
        ENGINE_DEFECT: 0,
        LATER_LAW: 0,
    }
    assert empty.excluded_outputs_by_engine_sentence == (
        "No output is excluded from scoring."
    )
    assert one.excluded_outputs_by_engine_sentence == (
        "The one excluded output keeps the value it was decided on, computed with "
        "policyengine-us 9.9.9."
    )
    assert empty.engine_defect_unfixed_sentence == (
        "No output is excluded for an engine defect."
    )
    assert one.engine_defect_unfixed_sentence == (
        f"policyengine-us {version} still has the recorded defect behind it."
    )
    assert empty.engine_defect_class_sentence == (
        "marks an output where the engine version behind the kept value misapplies "
        "the law on stated facts, and no "
        "output is excluded for one now."
    )
    assert one.engine_defect_class_sentence.startswith(
        "marks the one output where the engine version behind the kept value "
        "misapplies the law on stated facts."
    )


def test_a_reference_the_engine_does_not_give_is_no_known_defect():
    results = _MOCK_open_release(settled=_EXCLUDED - 1, corrected=1, law=1)
    assert results.reference_exclusions == []
    assert results.engine_defect_limitation_lead == (
        "the reference engine can carry defects the audits have not found"
    )


def test_a_later_change_replaces_a_reference_the_engine_does_not_give():
    results = _MOCK_open_release(corrected=2, law=2)
    (first, second) = results.reference_revisions[-1]["changed"]
    moved = {k: v for k, v in first.items() if k not in ("authorities", "engine_value")}
    results.reference_revisions = [*results.reference_revisions, {"changed": [moved]}]
    assert list(results.otherwise_set_references.values()) == [second]


def test_the_outputs_kept_on_older_engines_are_counted_by_engine():
    assert _MOCK_excluding(defect=2).excluded_outputs_by_engine_sentence == (
        "The 2 excluded outputs keep the values they were decided on, computed with "
        "policyengine-us 9.9.9."
    )
    assert not r.reference_exclusions or r.excluded_outputs_by_engine_sentence == (
        f"The {r.excluded_output_count} excluded outputs keep the values they were "
        f"decided on ({r.excluded_outputs_by_engine_version_phrase})."
    )


@pytest.mark.parametrize(
    ("values", "sentence"),
    [
        ([], "No excluded output's value differed from the one it kept."),
        (
            [500.0],
            "PolicyBench re-reviewed the one excluded output whose value differed from "
            "the one it kept by more than $1; it stayed excluded.",
        ),
        (
            [500.0, 0.09],
            "PolicyBench re-reviewed the 2 excluded outputs whose values differed from "
            "the ones they kept by a cent or more; all stayed excluded.",
        ),
        (
            [0.01],
            "PolicyBench re-reviewed the one excluded output whose value differed from "
            "the one it kept by a cent or more; it stayed excluded.",
        ),
    ],
)
def test_the_recheck_sentence_gives_the_amount_its_list_goes_down_to(values, sentence):
    results = _MOCK_open_release()
    records = results.reference_exclusions[: len(values)]
    results.reference_revisions[-1]["excluded_outputs_rechecked"] = [
        {
            "scenario_id": record["scenario_id"],
            "variable": "snap",
            "kept_value": 0.0,
            "value_on_9_9_9": value,
            "reason": "MOCK",
        }
        for record, value in zip(records, values, strict=True)
    ]
    assert results.engine_upgrade_rechecked_sentence == sentence


@pytest.mark.parametrize(
    ("engine_value", "records_answers", "computed"),
    [
        (50.0, True, True),
        (50.004, True, True),
        (49.99, True, False),
        (50.01, True, False),
        (49.99, False, True),
        (48.9, False, False),
    ],
)
def test_the_engine_computes_a_corrected_value_only_to_the_cent(
    engine_value, records_answers, computed
):
    """MOCK: the paper says the engine computes a dropped answer's corrected value
    only where it gives that amount to the cent. An upgrade that recorded no accepted
    answers listed nothing under a dollar, and keeps its own rule."""
    results = _MOCK_excluding(defect=1)
    (record,) = results.reference_exclusions
    assert record["alternative_value"] == 50.0
    record["decided_on"] = "2098-01-01"
    results.upgrade_fix_evidence = {}
    results.defect_still_fixed_evidence = {}
    results.reference_revisions = [
        {
            "kind": "engine_upgrade",
            "date": "2099-01-01",
            "engine_version": "policyengine-us 9.9.9",
            "previous_engine_version": "policyengine-us 9.9.8",
            "changed": [],
            "excluded_outputs_rechecked": [
                {
                    "scenario_id": record["scenario_id"],
                    "variable": record["variable"],
                    "kept_value": record["frozen_value"],
                    "value_on_9_9_9": engine_value,
                    "reason": f"Reviewed on MOCK: the answer is {INDETERMINATE}",
                }
            ],
            **({"accepted_readings": {}} if records_answers else {}),
        }
    ]
    assert results.engine_defect_fixed_kept_count == int(computed)


@pytest.mark.parametrize(
    ("reasons", "sentence"),
    [
        (
            ["Recomputed on MOCK"],
            "The one excluded output whose value on policyengine-us 9.9.9 differed "
            "from the one it kept by more than $1 stayed excluded.",
        ),
        (
            ["Recomputed on MOCK", "Reviewed on MOCK"],
            "The 2 excluded outputs whose values on policyengine-us 9.9.9 differed "
            "from the ones they kept by more than $1 stayed excluded. PolicyBench "
            "re-reviewed the one whose value this move changed.",
        ),
        (
            ["Reviewed on MOCK", "Recomputed on MOCK", "Reviewed on MOCK"],
            "The 3 excluded outputs whose values on policyengine-us 9.9.9 differed "
            "from the ones they kept by more than $1 stayed excluded. PolicyBench "
            "re-reviewed the two whose values this move changed.",
        ),
    ],
)
def test_a_value_nobody_looked_at_again_is_not_called_re_reviewed(reasons, sentence):
    results = _MOCK_open_release()
    results.reference_revisions[-1]["excluded_outputs_rechecked"] = [
        {
            "scenario_id": f"MOCK_{index}",
            "variable": "snap",
            "kept_value": 0.0,
            "value_on_9_9_9": 500.0,
            "reason": reason,
        }
        for index, reason in enumerate(reasons)
    ]
    assert results.engine_upgrade_rechecked_sentence == sentence


def test_an_earlier_move_keeps_its_own_exclusions_after_they_return(monkeypatch):
    """MOCK: the outputs the December 19 move excluded all return later. Its
    sentences still count them, and the ruled records still add up."""
    view = r.upgrade_view("2.238.19")
    counts = view.engine_upgrade_new_exclusions_by_reason
    sentence = view.engine_upgrade_new_exclusion_sentence
    assert sum(counts.values()) == view.engine_upgrade_new_exclusion_count > 0
    later = _MOCK_open_release(settled=_EXCLUDED)
    assert later.reference_exclusions == []
    for name in ("reference_exclusions", "reference_revisions"):
        monkeypatch.setattr(PaperResults, name, getattr(later, name))
    after = PaperResults().upgrade_view("2.238.19")
    assert after.engine_upgrade_new_exclusions_by_reason == counts
    assert after.engine_upgrade_new_exclusion_sentence == sentence
    assert later.ruled_exclusion_count == r.ruled_exclusion_count
    assert later.ruled_regenerated_count == r.ruled_regenerated_count
    assert later.ruled_returned_count == r.ruled_kept_count + r.ruled_returned_count
    assert later.ruled_kept_count == 0


def test_defect_still_fixed_evidence_requires_matching_value_cause_and_generator(
    tmp_path, monkeypatch
):
    """defect_still_fixed_evidence classifies scenario_120 as fixed-but-moved
    only when defect_present is False, engine_value matches the recheck's
    frozen value, root_cause matches the exclusion's basis, and generator_sha256
    matches the committed generator script."""
    import policybench.paper_results as pr_mod
    from policybench.paper_results import PaperResults

    # Release 20261220, the last that leaves this output out of scoring.
    r = _release_20261220()
    frozen = {
        name: getattr(r, name)
        for name in (
            *("manifest", "serving_config", "dashboard", "reference_revisions"),
            *("reference_readings", "reference_exclusions", "frozen_references"),
        )
    }
    key = ("scenario_120", "federal_income_tax_before_refundable_credits")
    audit = r.engine_upgrade_audit_dir
    ev_rel = f"{audit}/evidence/pe{r.policyengine_us_version}_defect_check.json"
    gen_rel = f"{audit}/scripts/check_defect_still_fixed.py"
    base_ev = json.loads((ROOT / ev_rel).read_text())

    def _run_with(edit):
        fake_root = tmp_path / f"case_{abs(hash(str(edit)))}"
        for rel in r.upgrade_audits:
            ev_dir = ROOT / rel / "evidence"
            if ev_dir.is_dir():
                dst = fake_root / rel / "evidence"
                dst.mkdir(parents=True, exist_ok=True)
                for p in ev_dir.glob("*.json"):
                    (dst / p.name).write_bytes(p.read_bytes())
        gen_dst = fake_root / gen_rel
        gen_dst.parent.mkdir(parents=True, exist_ok=True)
        gen_dst.write_bytes((ROOT / gen_rel).read_bytes())
        conv_rel = base_ev["conventions"]
        conv_dst = fake_root / conv_rel
        conv_dst.parent.mkdir(parents=True, exist_ok=True)
        conv_dst.write_bytes((ROOT / conv_rel).read_bytes())
        doc = json.loads(json.dumps(base_ev))
        edit(doc)
        (fake_root / ev_rel).write_text(json.dumps(doc))
        monkeypatch.setattr(pr_mod, "ROOT", fake_root)
        res = PaperResults(snapshot_dir=ROOT / "paper/snapshot/20260501")
        for name, value in frozen.items():
            setattr(res, name, value)
        return res.engine_defect_fixed_kept_moved_keys

    assert key in _run_with(lambda d: None)
    assert key not in _run_with(lambda d: d["items"][0].update(defect_present=True))
    assert key not in _run_with(lambda d: d["items"][0].update(engine_value=40000.0))
    assert key not in _run_with(lambda d: d["items"][0].update(root_cause="r99_fake"))
    assert key not in _run_with(lambda d: d.update(generator_sha256="0" * 64))
    assert key not in _run_with(lambda d: d.update(conventions_sha256="0" * 64))
    assert key not in _run_with(
        lambda d: (d.pop("conventions", None), d.pop("conventions_sha256", None))
    )
    assert key not in _run_with(lambda d: d.update(engine="policyengine-us 2.60.0"))


_LABELLED_CAUSES = sorted(
    __import__(
        "policybench.paper_results", fromlist=["ROOT_CAUSE_LABELS"]
    ).ROOT_CAUSE_LABELS
)


@st.composite
def _restored_entries(draw):
    """MOCK regenerated_exclusions entries: each names one to three labelled
    root causes on its record, one or two upstream pull requests, and, for a
    fix-modules target, modules that may correct a cause the record omits."""
    entries = []
    for index in range(draw(st.integers(1, 8))):
        causes = draw(
            st.lists(
                st.sampled_from(_LABELLED_CAUSES), min_size=1, max_size=3, unique=True
            )
        )
        prs = draw(
            st.lists(
                st.sampled_from(["101", "202", "303"]),
                min_size=1,
                max_size=2,
                unique=True,
            )
        )
        extra = draw(
            st.lists(st.sampled_from(_LABELLED_CAUSES), max_size=2, unique=True)
        )
        target = (
            {
                "kind": "fix_modules",
                "modules": [{"module": f"{c}_v2.py"} for c in extra],
            }
            if extra
            else {"kind": "record"}
        )
        entries.append(
            {
                "scenario_id": f"scenario_{index:03d}",
                "variable": "snap",
                "record": {"root_cause": "+".join(causes)},
                "upstream": "; ".join(f"PolicyEngine/policyengine-us#{p}" for p in prs),
                "target": target,
            }
        )
    return entries


def _restored_groups(entries: list[dict]) -> list[tuple]:
    """MOCK: the restored-fix groups of an upgrade restoring ``entries``, as an
    order-free list of (causes, pull requests, count)."""
    from policybench.paper_results import EngineUpgrade

    results = PaperResults()
    revision = {"date": "2026-10-13", "regenerated_exclusions": entries}
    results.__dict__["engine_upgrades"] = [
        EngineUpgrade(revision, frozenset(), frozenset())
    ]
    return sorted(
        (sorted(g["causes"]), sorted(g["prs"]), g["count"])
        for g in results.engine_upgrade_restored_fix_groups
    )


def _restored_entry(index: int, causes: str, pr: str) -> dict:
    return {
        "scenario_id": f"scenario_{index:03d}",
        "variable": "state_income_tax_before_refundable_credits",
        "record": {"root_cause": causes},
        "upstream": f"PolicyEngine/policyengine-us#{pr}",
        "target": {"kind": "record"},
    }


def test_nested_causes_under_one_fix_join_in_any_order():
    """Final review finding 5: {r06}, {r32} and {r06, r32}, all under #10026,
    are one fix of three outputs whichever comes first (merging stopped at the
    first match before, so the combined entry's place decided the groups)."""
    r06, r32 = "r06_wi_act15_before_refundable", "r32_wi_capital_gain_distributions"
    orders = [
        [r06, r32, f"{r06}+{r32}"],
        [f"{r06}+{r32}", r06, r32],
        [r32, f"{r06}+{r32}", r06],
    ]
    for order in orders:
        entries = [_restored_entry(i, c, "10026") for i, c in enumerate(order)]
        assert _restored_groups(entries) == [(sorted([r06, r32]), ["10026"], 3)]


@settings(max_examples=200, deadline=None)
@given(_restored_entries(), st.randoms(use_true_random=False))
def test_restored_fix_groups_do_not_depend_on_the_sidecar_order(entries, rng):
    """The same restored entries in any order give the same groups."""
    shuffled = list(entries)
    rng.shuffle(shuffled)
    assert _restored_groups(shuffled) == _restored_groups(entries)


@settings(max_examples=200, deadline=None)
@given(_restored_entries())
def test_restored_fix_groups_keep_every_output_cause_and_pull_request(entries):
    """Invariants of engine_upgrade_restored_fixes, for any restored entries:
    the groups' counts sum to the restored outputs (each counted once); every
    entry's record causes, its fix-modules causes and its pull requests appear
    in one group's label and numbers; and a group's label names each of its
    causes once."""
    from policybench.paper_results import ROOT_CAUSE_LABELS, EngineUpgrade

    revision = {"date": "2026-10-13", "regenerated_exclusions": entries}
    results = PaperResults()
    upgrade = EngineUpgrade(revision, frozenset(), frozenset())
    results.__dict__["engine_upgrades"] = [upgrade]
    fixes = results.engine_upgrade_restored_fixes
    assert sum(count for _, count, _ in fixes) == len(entries)
    for entry in entries:
        causes = entry["record"]["root_cause"].split("+") + [
            m["module"].removesuffix("_v2.py")
            for m in entry["target"].get("modules", [])
        ]
        prs = re.findall(r"#(\d+)", entry["upstream"])
        assert any(
            all(ROOT_CAUSE_LABELS[c] in label for c in causes)
            and set(prs) <= set(numbers)
            for label, _, numbers in fixes
        ), entry
    for _, _, numbers in fixes:
        assert len(numbers) == len(set(numbers))


# --- A judge's note beside an answer scored on another listed amount --------------


@pytest.mark.parametrize("seed", range(3))
@pytest.mark.parametrize(
    "named",
    [
        "the scored value",
        "only another answer",
        "another value",
        "no other answer",
        "another reference",
        "no reference",
    ],
)
def test_a_note_stays_with_the_value_the_judge_read_it_against(tmp_path, seed, named):
    """MOCK run. The audit's rows say which reference the judge read
    (judged_reference) and which other listed value each answer was judged against
    (scored_against, empty for the reference). The note goes out where the reference
    and the value the answer is scored on are still those, and with no other answer.
    A note on the whole case names each miss it is about and that miss's value, so it
    stays only while all of them hold, and one that names none goes out nowhere."""
    us = write_run(tmp_path, seed, "us")
    rows = [
        {
            "model": model,
            "scenario_id": case.scenario_id,
            "variable": case.variable,
            "scored_against": value,
            "judged_reference": case.reference_value,
        }
        for case in build_audit_cases(us)
        for model, value in case.to_manifest_row().get("scored_against", {}).items()
        if value
    ]
    assert rows
    notes = pd.DataFrame(rows).assign(
        annotation="MOCK: too high.",
        failure_source="llm_error",
        failure_subtype="other",
        case_annotation="MOCK: too high.",
        case_failure_sources="llm_error",
        case_failure_subtypes="other",
    )
    if named == "another value":
        notes["scored_against"] += " MOCK"
    elif named == "only another answer":
        same = notes["scored_against"] == notes["judged_reference"]
        assert same.any() and not same.all()
        notes.loc[same, "scored_against"] = ""
    elif named == "no other answer":
        notes = notes.drop(columns="scored_against")
    elif named == "another reference":
        notes["judged_reference"] += " MOCK"
    elif named == "no reference":
        notes = notes.drop(columns="judged_reference")
    if "judged_reference" in notes:
        notes["case_judged_reference"] = notes["judged_reference"]
    if "scored_against" in notes:
        about = "scored_against" if named == "another value" else "judged"
        notes["judged"] = [row["scored_against"] for row in rows]
        case_of = ["scenario_id", "variable"]
        judged = {
            key: json.dumps(dict(zip(misses["model"], misses[about], strict=True)))
            for key, misses in notes.groupby(case_of)
        }
        keys = notes[case_of].itertuples(index=False, name=None)
        notes["case_scored_against"] = [judged[key] for key in keys]
        notes = notes.drop(columns="judged")
    predictions = payload_for(us, notes)["scenarioPredictions"]
    held = {
        key: predictions[key[1]][key[2]][key[0]]
        for key in notes[["model", "scenario_id", "variable"]].itertuples(
            index=False, name=None
        )
    }
    moved = [cell for cell in held.values() if "acceptedValue" in cell]
    still = [cell for cell in held.values() if "acceptedValue" not in cell]
    # The cases whose every miss is on the reference, and the ones with another.
    other = {key[1:] for key, cell in held.items() if "acceptedValue" in cell}
    plain = [cell for key, cell in held.items() if key[1:] not in other]
    mixed = [cell for key, cell in held.items() if key[1:] in other]
    assert moved and still and mixed
    row = {"annotation", "failureSource", "failureSubtype"}
    case = {"caseAnnotation", "caseFailureSources", "caseFailureSubtypes"}
    # A row's note that names its reference and no other answer is about the reference.
    said = ("the scored value", "only another answer")
    for cells, names, kept in (
        (moved, row, said),
        (mixed, case, said),
        (plain, case, said),
        (still, row, (*said, "no other answer")),
    ):
        want = names if named in kept else set()
        assert all(names & set(c) == want for c in cells)


# --- The paper's setup block ----------------------------------------------------

_PAPER = Path(__file__).resolve().parents[1] / "paper/index.qmd"


def _paper_setup() -> ast.Module:
    block = re.search(
        r"^```\{python\}\n(.*?)^```$", _PAPER.read_text(), re.MULTILINE | re.DOTALL
    )
    return ast.parse(block.group(1))


def test_every_scorer_in_the_paper_is_given_the_accepted_answers():
    """The board scores each model on the answers it picks (acceptedValue). A scorer
    called without them would give the paper other scores than the board's."""
    scorers = {
        "aggregate_weight_scores_by_model",
        "bootstrap_headline_cis",
        "bounded_household_scores",
        "equal_weight_scores_by_model",
        "weighted_hit_rate_scores_by_model",
    }
    calls = [
        node
        for node in ast.walk(_paper_setup())
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) in scorers
    ]
    assert {call.func.id for call in calls} == scorers
    without = [
        ast.unparse(call.func)
        for call in calls
        if "accepted" not in {keyword.arg for keyword in call.keywords}
    ]
    assert without == []


@pytest.mark.parametrize(
    ("release", "sentences"),
    [
        (None, None),
        (
            {},
            ["The move from policyengine-us 2.239.12 returns no excluded output"],
        ),
        (
            {"settled": 1},
            [
                "The move from policyengine-us 2.239.12 fixes no engine defect behind "
                "an excluded output.",
                "The release returns one excluded output to scoring.",
            ],
        ),
        (
            {"readings": 2, "corrected": 1, "scored": (0, 1), "law": 1},
            [
                "The release returns three excluded outputs to scoring.",
                "The release changes two references",
            ],
        ),
        (
            {"corrected": 1, "law": 1, "kept": 1},
            [
                "The move from policyengine-us 2.239.12 fixes no engine defect behind "
                "an excluded output. The move changes no scored reference",
                "whose published value the release keeps.",
                "The release keeps one published reference",
            ],
        ),
        (
            {"settled": _EXCLUDED},
            [f"The release returns {_EXCLUDED} excluded outputs"],
        ),
    ],
)
def test_the_papers_table_of_moves_holds_when_exclusions_return(
    release, sentences, monkeypatch
):
    """MOCK releases. The setup block's own statements on the engine moves, the
    November 1 ruling and the discrepancy table run on each, and no table row says
    of an output that has returned that it is still excluded."""
    named = {
        *("r10", "r12", "r22", "r03", "r06", "r19", "r20"),
        *("engine_moves", "crp_record", "october_upgrade_row", "reference_audit"),
    }

    def names(node: ast.stmt) -> set[str]:
        if isinstance(node, ast.FunctionDef):
            return {node.name}
        if isinstance(node, ast.Assign | ast.If | ast.Assert):
            return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} & named
        return set()

    imports = {"import pandas as pd"}
    kept = [
        node
        for node in _paper_setup().body
        if names(node) & named
        or ast.unparse(node) in imports
        or (isinstance(node, ast.ImportFrom) and "paper_results" in node.module)
    ]
    held = r if release is None else _MOCK_open_release(**release)
    monkeypatch.setattr("policybench.paper_results.r", held)
    setup: dict = {}
    exec(compile(ast.Module(kept, []), str(_PAPER), "exec"), setup)
    moves = setup["engine_moves"]
    assert len(moves) == len({m.last_engine_upgrade.engine_version for m in moves})
    assert moves[-1].last_engine_upgrade.engine_version == (
        held.last_engine_upgrade.engine_version
    )
    rows = setup["reference_audit"]["Review outcome"]
    for text in rows:
        assert not re.search(r"\b(are|is|stay|stays) excluded\b", text), text
        assert "  " not in text
    if release is None:
        return
    row = setup["october_upgrade_row"](moves[-1])[1]
    for sentence in sentences:
        assert sentence in row
