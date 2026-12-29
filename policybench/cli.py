"""CLI entry point for PolicyBench."""

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from policybench.config import (
    COUNTRY_PROGRAMS,
    DEFAULT_PROGRAM_SET,
    MODELS,
    PROGRAMS,
    SEED,
    get_programs,
)
from policybench.judge_template import (
    CURRENT_TEMPLATE_VERSION,
    JUDGE_TEMPLATE_HEADERS,
)
from policybench.saved_csv import read_csv, refuse_blank_ids


def _ensure_parent_dir(output_path: str) -> None:
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)


def _private_sibling_path(output_path: str | Path) -> Path:
    """Sibling path for private-split files, e.g. scenarios-private.csv."""
    path = Path(output_path)
    return path.with_name(f"{path.stem}-private{path.suffix}")


def _write_metadata(output_path: str, metadata: dict) -> None:
    Path(f"{output_path}.meta.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _parse_models(selected: list[str] | None) -> dict[str, str]:
    if not selected:
        return MODELS

    unknown = [name for name in selected if name not in MODELS]
    if unknown:
        raise SystemExit(
            f"Unknown model(s): {', '.join(sorted(unknown))}. "
            f"Valid choices: {', '.join(MODELS)}"
        )
    return {name: MODELS[name] for name in selected}


def _parse_programs(
    selected: list[str] | None, allowed: list[str] | None = None
) -> list[str]:
    allowed_programs = PROGRAMS if allowed is None else allowed
    if not selected:
        return allowed_programs

    unknown = [name for name in selected if name not in allowed_programs]
    if unknown:
        raise SystemExit(
            f"Unknown program(s): {', '.join(sorted(unknown))}. "
            f"Valid choices: {', '.join(allowed_programs)}"
        )
    return selected


def _slice_scenarios(scenarios: list, start: int, end: int | None) -> list:
    if start < 0:
        raise SystemExit("--scenario-start must be >= 0")
    if end is not None and end < start:
        raise SystemExit("--scenario-end must be >= --scenario-start")
    return scenarios[start:end]


def _check_manifest_country(scenarios: list, country: str) -> None:
    if any(scenario.country != country for scenario in scenarios):
        raise SystemExit(
            "Scenario manifest country does not match the requested "
            f"`--country={country}`."
        )


def _load_eval_scenarios(args) -> list:
    from policybench.scenarios import generate_scenarios, load_scenarios_from_manifest

    if getattr(args, "regenerate_scenarios", False):
        excluded_household_ids = None
        if args.exclude_scenario_manifest:
            from policybench.scenarios import load_excluded_household_ids

            excluded_household_ids = load_excluded_household_ids(
                args.exclude_scenario_manifest
            )
        return generate_scenarios(
            n=args.num_scenarios,
            seed=SEED if args.seed is None else args.seed,
            excluded_household_ids=excluded_household_ids,
            country=args.country,
        )

    if args.seed is not None or args.exclude_scenario_manifest is not None:
        raise SystemExit(
            "--seed and --exclude-scenario-manifest require --regenerate-scenarios."
        )
    manifest_path = Path(args.scenario_manifest)
    if not manifest_path.exists():
        raise SystemExit(
            "Scenario manifest not found at "
            f"{manifest_path}. Run `policybench reference-outputs` first or pass "
            "`--regenerate-scenarios` for an ad hoc sample."
        )

    scenarios = load_scenarios_from_manifest(manifest_path)
    if len(scenarios) != args.num_scenarios:
        raise SystemExit(
            f"Scenario manifest contains {len(scenarios)} scenarios but "
            f"`--num-scenarios` is {args.num_scenarios}. Use the manifest size "
            "or regenerate scenarios explicitly."
        )
    _check_manifest_country(scenarios, args.country)
    return scenarios


def _load_reference_scenarios(args) -> tuple[list, str | None]:
    from policybench.scenarios import generate_scenarios, load_scenarios_from_manifest

    if args.scenario_manifest:
        if args.seed is not None or args.exclude_scenario_manifest is not None:
            raise SystemExit(
                "Cannot use --seed or --exclude-scenario-manifest with "
                "--scenario-manifest. Omit the manifest to sample households."
            )
        scenarios = load_scenarios_from_manifest(args.scenario_manifest)
        _check_manifest_country(scenarios, args.country)
        return scenarios, args.scenario_manifest

    # Keep the seed in the reference metadata in sync with the sample.
    if args.seed is None:
        args.seed = SEED
    excluded_household_ids = None
    if args.exclude_scenario_manifest:
        from policybench.scenarios import load_excluded_household_ids

        excluded_household_ids = load_excluded_household_ids(
            args.exclude_scenario_manifest
        )
    scenarios = generate_scenarios(
        n=args.num_scenarios,
        seed=args.seed,
        excluded_household_ids=excluded_household_ids,
        country=args.country,
    )
    return scenarios, None


def main():
    parser = argparse.ArgumentParser(description="PolicyBench benchmark runner")
    subparsers = parser.add_subparsers(dest="command")

    # PolicyEngine reference outputs
    gt_parser = subparsers.add_parser(
        "reference-outputs",
        help="Generate PolicyEngine reference outputs",
    )
    gt_parser.add_argument(
        "-o", "--output", default="results/local/reference_outputs.csv"
    )
    gt_parser.add_argument("-n", "--num-scenarios", type=int, default=100)
    gt_parser.add_argument("--seed", type=int)
    gt_parser.add_argument(
        "--country",
        choices=sorted(COUNTRY_PROGRAMS),
        default="us",
        help="Benchmark country to sample and score",
    )
    gt_parser.add_argument(
        "--scenario-manifest-output",
        default="results/local/scenarios.csv",
        help="CSV file for exported scenario metadata (local scratch path)",
    )
    gt_parser.add_argument(
        "--scenario-manifest",
        default=None,
        help=(
            "Existing scenario manifest to recompute reference outputs for. "
            "When provided, households are not resampled."
        ),
    )
    gt_parser.add_argument(
        "--program",
        action="append",
        dest="programs",
        help=(
            "Restrict reference-output generation to one or more configured "
            "program names"
        ),
    )
    gt_parser.add_argument(
        "--program-set",
        default=DEFAULT_PROGRAM_SET,
        help="Benchmark output set to use. Defaults to headline.",
    )
    gt_parser.add_argument(
        "--exclude-scenario-manifest",
        default=None,
        help="Existing scenario manifest whose sampled households should be excluded",
    )
    gt_parser.add_argument(
        "--private-fraction",
        type=float,
        default=0.0,
        help=(
            "Fraction of households to reserve for a private evaluation "
            "split, written to sibling *-private files that are never "
            "exported to the public dashboard"
        ),
    )
    gt_parser.add_argument(
        "--split-seed",
        type=int,
        default=1042,
        help="Seed controlling private-split membership",
    )

    # Eval no tools
    nt_parser = subparsers.add_parser("eval-no-tools", help="Run AI-alone evaluation")
    nt_parser.add_argument(
        "-o",
        "--output",
        default="results/local/no_tools/predictions.csv",
    )
    nt_parser.add_argument("-n", "--num-scenarios", type=int, default=100)
    nt_parser.add_argument("--seed", type=int)
    nt_parser.add_argument(
        "--country",
        choices=sorted(COUNTRY_PROGRAMS),
        default="us",
        help="Benchmark country to sample and score",
    )
    nt_parser.add_argument(
        "--scenario-manifest",
        default="results/local/scenarios.csv",
        help="CSV file with serialized scenarios exported by `reference-outputs`",
    )
    nt_parser.add_argument(
        "--regenerate-scenarios",
        action="store_true",
        help=(
            "Ignore the saved manifest and resample households from the "
            "current source dataset"
        ),
    )
    nt_parser.add_argument(
        "--model",
        action="append",
        dest="models",
        help="Restrict evaluation to one or more configured model names",
    )
    nt_parser.add_argument(
        "--scenario-start",
        type=int,
        default=0,
        help="Inclusive scenario index to start from",
    )
    nt_parser.add_argument(
        "--scenario-end",
        type=int,
        default=None,
        help="Exclusive scenario index to stop at",
    )
    nt_parser.add_argument(
        "--program",
        action="append",
        dest="programs",
        help="Restrict evaluation to one or more configured program names",
    )
    nt_parser.add_argument(
        "--program-set",
        default=DEFAULT_PROGRAM_SET,
        help="Benchmark output set to use. Defaults to headline.",
    )
    nt_parser.add_argument(
        "--no-explanations",
        action="store_true",
        help=(
            "Ablation only: request numeric answers without the standard "
            "per-output explanations"
        ),
    )
    nt_parser.add_argument(
        "--single-output",
        action="store_true",
        help=(
            "Evaluate one configured output per request "
            "instead of one batch per household"
        ),
    )
    nt_parser.add_argument(
        "--exclude-scenario-manifest",
        default=None,
        help="Existing scenario manifest whose sampled households should be excluded",
    )

    # Eval no tools repeated
    ntr_parser = subparsers.add_parser(
        "eval-no-tools-repeated",
        help="Run repeated AI-alone evaluations on a fixed scenario set",
    )
    ntr_parser.add_argument(
        "-o",
        "--output-dir",
        default="results/local/no_tools/runs",
        help="Directory for per-run prediction CSVs",
    )
    ntr_parser.add_argument("-n", "--num-scenarios", type=int, default=100)
    ntr_parser.add_argument("--seed", type=int)
    ntr_parser.add_argument(
        "--country",
        choices=sorted(COUNTRY_PROGRAMS),
        default="us",
        help="Benchmark country to sample and score",
    )
    ntr_parser.add_argument(
        "--scenario-manifest",
        default="results/local/scenarios.csv",
        help="CSV file with serialized scenarios exported by `reference-outputs`",
    )
    ntr_parser.add_argument(
        "--regenerate-scenarios",
        action="store_true",
        help=(
            "Ignore the saved manifest and resample households from the "
            "current source dataset"
        ),
    )
    ntr_parser.add_argument(
        "--repeats",
        type=int,
        default=3,
        help="Number of repeated benchmark runs on the same sampled households",
    )
    ntr_parser.add_argument(
        "--model",
        action="append",
        dest="models",
        help="Restrict evaluation to one or more configured model names",
    )
    ntr_parser.add_argument(
        "--scenario-start",
        type=int,
        default=0,
        help="Inclusive scenario index to start from",
    )
    ntr_parser.add_argument(
        "--scenario-end",
        type=int,
        default=None,
        help="Exclusive scenario index to stop at",
    )
    ntr_parser.add_argument(
        "--program",
        action="append",
        dest="programs",
        help="Restrict evaluation to one or more configured program names",
    )
    ntr_parser.add_argument(
        "--program-set",
        default=DEFAULT_PROGRAM_SET,
        help="Benchmark output set to use. Defaults to headline.",
    )
    ntr_parser.add_argument(
        "--no-explanations",
        action="store_true",
        help=(
            "Ablation only: request numeric answers without the standard "
            "per-output explanations"
        ),
    )
    ntr_parser.add_argument(
        "--single-output",
        action="store_true",
        help=(
            "Evaluate one configured output per request "
            "instead of one batch per household"
        ),
    )
    ntr_parser.add_argument(
        "--exclude-scenario-manifest",
        default=None,
        help="Existing scenario manifest whose sampled households should be excluded",
    )

    # Chunked eval no tools
    merge_parser = subparsers.add_parser(
        "merge-model-outputs",
        help="Combine existing by_model CSVs and call ledgers without running models",
    )
    merge_parser.add_argument("-o", "--output-dir", required=True)
    merge_parser.add_argument(
        "--model",
        action="append",
        dest="models",
        required=True,
        help="Repeat for every model in the combined predictions.csv",
    )

    chunked_parser = subparsers.add_parser(
        "eval-no-tools-chunked",
        help="Run resumable chunked AI-alone evaluation against a saved manifest",
    )
    chunked_parser.add_argument(
        "-s",
        "--scenario-manifest",
        default="results/local/scenarios.csv",
        help="CSV file with serialized scenarios exported by `reference-outputs`",
    )
    chunked_parser.add_argument(
        "-o",
        "--output-dir",
        default="results/local/no_tools_chunked",
        help="Directory for chunks and merged per-model prediction CSVs",
    )
    chunked_parser.add_argument(
        "--country",
        choices=sorted(COUNTRY_PROGRAMS),
        required=True,
        help="Benchmark country to evaluate",
    )
    chunked_parser.add_argument(
        "--model",
        action="append",
        dest="models",
        required=True,
        help="Model to evaluate. Repeat for each model in this group.",
    )
    chunked_parser.add_argument(
        "--program-set",
        default=DEFAULT_PROGRAM_SET,
        help="Benchmark output set to use. Defaults to headline.",
    )
    chunked_parser.add_argument(
        "--chunk-size",
        type=int,
        default=50,
        help="Number of scenarios per chunk",
    )
    chunked_parser.add_argument(
        "--parallel",
        type=int,
        default=1,
        help=(
            "Concurrent chunks per model. Keep at 1 for Claude/Anthropic "
            "models so local wall timeouts run on the main thread."
        ),
    )
    chunked_parser.add_argument(
        "--model-parallel",
        type=int,
        default=1,
        help="Concurrent models to evaluate",
    )
    chunked_parser.add_argument(
        "--chunk-attempts",
        type=int,
        default=1,
        help="Attempts per model/scenario chunk before failing",
    )
    chunked_parser.add_argument(
        "--no-explanations",
        action="store_true",
        help=(
            "Ablation only: request numeric answers without the standard "
            "per-output explanations"
        ),
    )
    chunked_parser.add_argument(
        "--single-output",
        action="store_true",
        help=(
            "Evaluate one configured output per request "
            "instead of one batch per household"
        ),
    )

    batch_parser = subparsers.add_parser(
        "eval-no-tools-batch",
        help=(
            "Run AI-alone evaluation through the provider's batch API "
            "(~50%% of sync cost; Anthropic, OpenAI, and Gemini models)"
        ),
    )
    batch_parser.add_argument(
        "-s",
        "--scenario-manifest",
        required=True,
        help="CSV file with serialized scenarios exported by `reference-outputs`",
    )
    batch_parser.add_argument(
        "-o",
        "--output-dir",
        required=True,
        help="Run directory; writes by_model/<model>.csv and batches/ state",
    )
    batch_parser.add_argument(
        "--country",
        choices=sorted(COUNTRY_PROGRAMS),
        required=True,
        help="Benchmark country to evaluate",
    )
    batch_parser.add_argument(
        "--model",
        action="append",
        dest="models",
        required=True,
        help="Configured model name to evaluate. Repeat for several models.",
    )
    batch_parser.add_argument(
        "--program-set",
        default=DEFAULT_PROGRAM_SET,
        help="Benchmark output set to use. Defaults to headline.",
    )
    batch_parser.add_argument(
        "--poll-seconds",
        type=int,
        default=30,
        help="Seconds between batch status polls",
    )
    batch_parser.add_argument(
        "--max-wait-seconds",
        type=int,
        default=4 * 60 * 60,
        help="Give up polling one batch after this long (rerun resumes it)",
    )

    # Export full run
    export_parser = subparsers.add_parser(
        "export-full-run",
        help="Export full-run analysis and frontend payloads",
    )
    export_parser.add_argument(
        "--run-dir",
        required=True,
        help="Full-run directory containing country subdirectories",
    )
    export_parser.add_argument(
        "--country",
        action="append",
        dest="countries",
        default=None,
        help="Country code to export. Repeat to export multiple countries.",
    )
    export_parser.add_argument(
        "--app-data-output",
        default="app/src/data.json",
        help="Path for the combined frontend payload",
    )
    export_parser.add_argument(
        "--reference-digest",
        action="append",
        default=None,
        help=(
            "Pin for a legacy reference sidecar without its own digest: "
            "'manifest', a bare sha256 (single country), or <country>=<sha256>; "
            "repeat per country"
        ),
    )
    export_parser.add_argument(
        "--skip-app-data",
        action="store_true",
        help="Only write the combined payload under the run directory",
    )
    export_parser.add_argument(
        "--program-set",
        default=None,
        help="Output set the run asked for (default: headline)",
    )

    # Failure audit (Codex-backed classifier)
    audit_prepare_parser = subparsers.add_parser(
        "audit-prepare",
        help="Assemble per-case failure-audit prompts for a country run",
    )
    audit_prepare_parser.add_argument(
        "--country-dir",
        required=True,
        help="Country run directory (contains reference_outputs.csv + predictions)",
    )
    audit_prepare_parser.add_argument(
        "--audit-dir",
        required=True,
        help="Output directory for case prompts, schema, and manifest",
    )
    audit_prepare_parser.add_argument(
        "--grounding-csv",
        default=None,
        help="Optional CSV (scenario_id, variable, grounding) of authoritative "
        "engine facts rendered into matching case prompts",
    )
    audit_prepare_parser.add_argument(
        "--template-version",
        type=int,
        required=True,
        help="Judge template version for new and re-opened cases "
        "(policybench.judge_template; a new audit uses the current one, "
        f"{CURRENT_TEMPLATE_VERSION}). Required: a release reproduces its prompts "
        "only on the version its verdicts were judged on. A judged case keeps "
        "the version its verdict records",
    )

    audit_collect_parser = subparsers.add_parser(
        "audit-collect",
        help="Fold Codex audit verdicts into annotation CSVs",
    )
    audit_collect_parser.add_argument("--country-dir", required=True)
    audit_collect_parser.add_argument("--audit-dir", required=True)
    audit_collect_parser.add_argument(
        "--output-dir",
        default=None,
        help="Where to write annotation CSVs (default: the audit directory)",
    )
    audit_collect_parser.add_argument(
        "--allow-hedged",
        action="store_true",
        help="Write CSVs even when some verdicts hedge instead of diagnosing "
        "(default: refuse and list the hedged cases for re-judging)",
    )

    # Reference adversary: consensus trigger -> law-first judge -> adjudication
    consensus_parser = subparsers.add_parser(
        "consensus-flags",
        help="Flag scored cells where a cluster of models shares a wrong answer",
    )
    consensus_parser.add_argument(
        "--payload",
        required=True,
        help="Frozen run payload (data.json.gz) or a release dashboard-data.json",
    )
    consensus_parser.add_argument("--output", required=True, help="Report JSON path")
    consensus_parser.add_argument(
        "--country",
        choices=["us", "uk"],
        default="us",
        help="Country payload to read (default us)",
    )
    consensus_parser.add_argument(
        "--prototype",
        action="store_true",
        help="Use the 2026-10-05 prototype's parameters (answers truncated to "
        "whole dollars, dollar tolerance for eligibility outputs); explicit flags "
        "still override",
    )
    consensus_parser.add_argument("--min-models", type=int, default=None)
    consensus_parser.add_argument("--top-k", type=int, default=None)
    consensus_parser.add_argument("--min-top", type=int, default=None)
    consensus_parser.add_argument("--tolerance", type=float, default=None)
    consensus_parser.add_argument(
        "--answer-rounding",
        choices=["nearest", "truncate", "cents"],
        default=None,
    )
    consensus_parser.add_argument("--zero-cluster-min-models", type=int, default=None)
    consensus_parser.add_argument(
        "--binary-outputs",
        choices=["mismatch", "skip"],
        default=None,
        help="For eligibility outputs, mismatch (default) checks exact equality. "
        "With skip, the trigger applies the dollar tolerance to eligibility "
        "outputs too. A 0/1 difference exceeds any tolerance under $1.",
    )

    adversary_prepare_parser = subparsers.add_parser(
        "adversary-prepare",
        help="Write two-stage reference-adversary prompts for consensus-flagged cells",
    )
    adversary_prepare_parser.add_argument("--payload", required=True)
    adversary_prepare_parser.add_argument(
        "--country",
        choices=["us", "uk"],
        default="us",
        help="Country payload to read (default us)",
    )
    adversary_prepare_parser.add_argument(
        "--flags", required=True, help="consensus-flags report JSON"
    )
    adversary_prepare_parser.add_argument("--adversary-dir", required=True)
    adversary_prepare_parser.add_argument(
        "--annotations-dir",
        default=None,
        help="Frozen annotations holding us_case_reference_explanations.csv "
        "(the stage-2 derivations); default: the payload's referenceExplanation",
    )
    adversary_prepare_parser.add_argument(
        "--skip-cells",
        default=None,
        help="JSON list of {scenario_id, variable, covered_by} cells another "
        "audit already covers; they get no adversary case",
    )
    adversary_prepare_parser.add_argument(
        "--held-references",
        default=None,
        help="Held-references JSON (reference_audit/held_references.json): a "
        "flagged cell an earlier check held gets no adversary case while its "
        "prompt and reference are the ones checked and every triggering "
        "consensus answer is one the record explains; "
        "<adversary-dir>/held_references.json lists those cells and every "
        "record that no longer applies",
    )

    adversary_collect_parser = subparsers.add_parser(
        "adversary-collect",
        help="Fold reference-adversary verdicts into a verdict table and an "
        "adjudication queue (changes no score)",
    )
    adversary_collect_parser.add_argument(
        "--adversary-dir",
        action="append",
        required=True,
        metavar="LABEL=DIR",
        help="One judge's adversary directory, optionally labeled LABEL=DIR, "
        "where LABEL is letters, digits, '.', '_' or '-' and not 'merged' "
        "(repeatable; pass a bare directory containing '=' as ./NAME=...)",
    )
    adversary_collect_parser.add_argument("--output-dir", required=True)
    adversary_collect_parser.add_argument(
        "--allow-missing",
        action="store_true",
        help="Exit 0 even when a case has no usable verdict (by default such "
        "a case fails the command after the tables are written)",
    )

    # Population weights
    weight_parser = subparsers.add_parser(
        "population-weights",
        help="Regenerate full-population output weights",
    )
    weight_parser.add_argument(
        "-o",
        "--output",
        default="policybench/population_weights.json",
        help="Path for the generated population-weight artifact",
    )
    weight_parser.add_argument(
        "--country",
        action="append",
        dest="countries",
        choices=sorted(COUNTRY_PROGRAMS),
        default=None,
        help="Country to regenerate. Repeat to include multiple countries.",
    )
    weight_parser.add_argument(
        "--year",
        type=int,
        default=None,
        help="Tax year. Defaults to the configured benchmark tax year.",
    )

    # Compare prompt modes
    compare_parser = subparsers.add_parser(
        "compare-prompt-modes",
        help="Compare multi-output and single-output benchmark runs",
    )
    compare_parser.add_argument(
        "--reference-outputs",
        dest="reference_outputs",
        required=True,
    )
    compare_parser.add_argument("--multi-predictions", required=True)
    compare_parser.add_argument("--single-predictions", required=True)
    compare_parser.add_argument("--output-dir", required=True)

    # Retry failed full responses
    retry_parser = subparsers.add_parser(
        "retry-failed-responses",
        help=(
            "Retry full country-model-household responses with missing "
            "predictions or explanations"
        ),
    )
    retry_parser.add_argument(
        "--country",
        choices=sorted(COUNTRY_PROGRAMS),
        required=True,
    )
    retry_parser.add_argument("--source-predictions", required=True)
    retry_parser.add_argument("--scenario-manifest", required=True)
    retry_parser.add_argument("--output-dir", required=True)
    retry_parser.add_argument(
        "--program-set",
        default=DEFAULT_PROGRAM_SET,
        help="Benchmark output set to use. Defaults to headline.",
    )
    retry_parser.add_argument(
        "--model",
        action="append",
        dest="models",
        help="Restrict retry targets to one or more configured model names",
    )
    retry_parser.add_argument(
        "--chunk-size",
        type=int,
        default=10,
        help="Number of retry scenarios per chunk",
    )
    retry_parser.add_argument(
        "--parallel",
        type=int,
        default=1,
        help="Concurrent chunks per non-Claude model",
    )
    retry_parser.add_argument(
        "--model-parallel",
        type=int,
        default=1,
        help="Concurrent non-Claude models to retry",
    )
    retry_parser.add_argument(
        "--chunk-attempts",
        type=int,
        default=1,
        help="Attempts per retry chunk before failing",
    )
    retry_parser.add_argument(
        "--no-explanations",
        action="store_true",
        help="Ignore explanation completeness when selecting and accepting retries",
    )
    retry_parser.add_argument(
        "--max-responses",
        type=int,
        default=None,
        help="Only target the first N broken full responses, for smoke tests",
    )
    retry_parser.add_argument(
        "--prepare-only",
        action="store_true",
        help="Write retry manifests and original failed rows without model calls",
    )
    retry_parser.add_argument(
        "--use-cache",
        action="store_true",
        help="Allow LiteLLM disk-cache replay during retry calls",
    )

    # Repair failed rows
    row_repair_parser = subparsers.add_parser(
        "repair-failed-rows",
        help=(
            "Repair individual output rows with missing parsed values or explanations"
        ),
    )
    row_repair_parser.add_argument(
        "--country",
        choices=sorted(COUNTRY_PROGRAMS),
        required=True,
    )
    row_repair_parser.add_argument("--source-predictions", required=True)
    row_repair_parser.add_argument("--scenario-manifest", required=True)
    row_repair_parser.add_argument("--output-dir", required=True)
    row_repair_parser.add_argument(
        "--model",
        action="append",
        dest="models",
        help="Restrict repair targets to one or more configured model names",
    )
    row_repair_parser.add_argument(
        "--attempts-per-row",
        type=int,
        default=3,
        help="Attempts per missing row before leaving it unrepaired",
    )
    row_repair_parser.add_argument(
        "--parallel",
        type=int,
        default=4,
        help="Concurrent non-Claude row repairs",
    )
    row_repair_parser.add_argument(
        "--no-explanations",
        action="store_true",
        help="Ignore explanation completeness when selecting and accepting repairs",
    )
    row_repair_parser.add_argument(
        "--max-rows",
        type=int,
        default=None,
        help="Only target the first N broken rows, for smoke tests",
    )
    row_repair_parser.add_argument(
        "--prepare-only",
        action="store_true",
        help="Write repair targets without model calls",
    )
    row_repair_parser.add_argument(
        "--use-cache",
        action="store_true",
        help="Allow LiteLLM disk-cache replay during row-repair calls",
    )

    # Analyze
    analyze_parser = subparsers.add_parser("analyze", help="Analyze AI-alone results")
    analyze_parser.add_argument(
        "--reference-digest",
        default=None,
        help=(
            "sha256 of reference_outputs.csv for a legacy sidecar without its "
            "own digest, or 'manifest' for the committed snapshot's pin"
        ),
    )
    analyze_parser.add_argument(
        "-g",
        "--reference-outputs",
        dest="ground_truth",
        default="results/local/reference_outputs.csv",
        help="CSV file with PolicyEngine reference outputs.",
    )
    analyze_parser.add_argument(
        "-p", "--predictions", default="results/local/no_tools/predictions.csv"
    )
    analyze_parser.add_argument(
        "-s",
        "--scenario-manifest",
        help="CSV file with scenario metadata for dashboard export. "
        "If omitted, use results/local/scenarios.csv when available.",
    )
    analyze_parser.add_argument(
        "-o",
        "--output-dir",
        default="results/local/analysis",
        help="Directory for exported local analysis artifacts",
    )
    analysis_output = analyze_parser.add_mutually_exclusive_group()
    analysis_output.add_argument(
        "--sample-weights",
        action="store_true",
        help="Use sample weights for local analysis and skip dashboard export.",
    )
    analysis_output.add_argument(
        "--app-data-output",
        default="app/src/data.json",
        help="Frontend dashboard payload path",
    )
    analyze_parser.add_argument(
        "--runs-dir",
        default=None,
        help="Optional directory of repeated-run CSVs for stability analysis",
    )

    # Defined inline (not via policybench.runstore) so building the parser
    # never imports pandas; the dispatch below imports lazily like every
    # other subcommand.
    runstore_parser = subparsers.add_parser(
        "runstore",
        help="Additive SQLite run store (import/export/status).",
    )
    runstore_sub = runstore_parser.add_subparsers(dest="runstore_command")
    runstore_import_parser = runstore_sub.add_parser(
        "import", help="Import one run. Identical imports preserve later repairs."
    )
    runstore_import_parser.add_argument(
        "--run-dir",
        required=True,
        help="Run directory containing predictions.csv[.gz] (and sidecars).",
    )
    runstore_import_parser.add_argument(
        "--db",
        default=None,
        help="Output SQLite path (default: <run-dir>/run.db).",
    )
    runstore_import_parser.add_argument(
        "--run-id",
        default=None,
        help=(
            "Override the CSV or directory ID. Export uses this ID if the CSV "
            "has a run_id column. Import rejects mixed IDs even with an override."
        ),
    )
    runstore_export_parser = runstore_sub.add_parser(
        "export",
        help="Write current predictions to CSV. Output bytes can differ from input.",
    )
    runstore_export_parser.add_argument("--db", required=True, help="SQLite db path.")
    runstore_export_parser.add_argument(
        "--run-id", required=True, help="Run id to export."
    )
    runstore_export_parser.add_argument(
        "-o", "--output", required=True, help="Destination CSV (.gz to compress)."
    )
    runstore_status_parser = runstore_sub.add_parser(
        "status",
        help=(
            "Count gaps using observed models, scenarios and outputs only. "
            "SQL resume counts null predictions as missing even when CSV resume "
            "accepts them."
        ),
    )
    runstore_status_parser.add_argument("--db", required=True, help="SQLite db path.")
    runstore_status_parser.add_argument(
        "--run-id",
        default=None,
        help="Run id (default: the only run, if the db holds exactly one).",
    )

    scorer_vectors_parser = subparsers.add_parser(
        "export-scorer-vectors",
        help=(
            "Regenerate the cross-language scorer parity fixture consumed by "
            "app/tests/canonicalScore.test.ts"
        ),
    )
    scorer_vectors_parser.add_argument(
        "-o",
        "--output",
        default="app/tests/fixtures/scorer_vectors.json",
        help="Path for the generated parity fixture",
    )
    scorer_vectors_parser.add_argument(
        "--seed",
        type=int,
        default=20260610,
        help="Deterministic RNG seed for the fixture",
    )

    validate_dashboard_parser = subparsers.add_parser(
        "validate-dashboard",
        help="Validate a dashboard payload file against the app contract",
    )
    validate_dashboard_parser.add_argument(
        "path",
        nargs="?",
        default="app/src/data.json",
        help="Dashboard payload to validate (default: app/src/data.json)",
    )

    publish_parser = subparsers.add_parser(
        "publish-dashboard",
        help="Validate and upload the dashboard payload as a GitHub release "
        "asset, writing the artifact pointer the app fetches from",
    )
    publish_parser.add_argument(
        "--source",
        default="app/src/data.json",
        help="Dashboard payload to publish (default: app/src/data.json)",
    )
    publish_parser.add_argument(
        "--tag",
        required=True,
        help="GitHub release tag to publish under, e.g. dashboard-data-20260610",
    )
    publish_parser.add_argument(
        "--repo",
        default="PolicyEngine/policybench",
        help="GitHub repository owning the release",
    )
    publish_parser.add_argument(
        "--pointer-output",
        default="app/src/data.artifact.json",
        help="Committed pointer file recording the asset URL and sha256",
    )
    publish_parser.add_argument(
        "--run-dir",
        default=None,
        help="Run folder the payload was exported from, with a folder for each "
        "country. Needed for a payload scored with several accepted answers: every "
        "score is counted again from its saved answers before anything is uploaded",
    )
    publish_parser.add_argument(
        "--base-payload",
        default=None,
        help="The last release's dashboard payload. Needed where this one carries a "
        "model's cost, tokens and latency over from it; goes with --release-facts",
    )
    publish_parser.add_argument(
        "--release-facts",
        default=None,
        help="This release's release.json. --base-payload must have its base_sha256, "
        "--tag its tag, and the payload the sha256 of the pointer that HEAD has",
    )
    publish_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and write the pointer without uploading",
    )

    from policybench import release_tags

    release_commit_parser = subparsers.add_parser(
        "release-commit", help=release_tags.RELEASE_COMMIT_HELP
    )
    release_tags.configure_release_commit_parser(release_commit_parser)
    seal_release_parser = subparsers.add_parser(
        "seal-release", help=release_tags.SEAL_HELP
    )
    release_tags.configure_seal_parser(seal_release_parser)

    run_parser = subparsers.add_parser(
        "run",
        help="Supervised benchmark run: per-scenario work queue, adaptive "
        "concurrency, budget governor, heartbeat state file, resumable",
    )
    run_parser.add_argument("--model", required=True, help="Model key from config")
    run_parser.add_argument("--scenario-manifest", required=True)
    run_parser.add_argument("--run-dir", required=True)

    from policybench.supervisor import parse_budget_usd

    run_parser.add_argument(
        "--budget-usd",
        type=parse_budget_usd,
        default=None,
        help="Stop dispatching at 90%% of this spend; omit for no cap",
    )
    run_parser.add_argument("--max-workers", type=int, default=4)
    run_parser.add_argument(
        "--program-set",
        default=None,
        help="Benchmark output set the workers request (default: headline)",
    )
    run_parser.add_argument(
        "--max-rounds",
        type=int,
        default=4,
        help="Retry rounds for scenarios that fail or time out",
    )

    onboard_parser = subparsers.add_parser(
        "onboard",
        help="Probe a new model's serving stack (contracts, chunking, "
        "latency) and print a suggested ModelCard",
    )
    onboard_parser.add_argument(
        "--model-id", required=True, help="Full litellm id, e.g. openrouter/x/y"
    )
    onboard_parser.add_argument("--scenario-manifest", required=True)
    onboard_parser.add_argument(
        "--report-output", default=None, help="Optional path for the report"
    )

    uk_audit_parser = subparsers.add_parser(
        "uk-audit-sample",
        help="Draw the stratified UK household sample for the policyengine-uk "
        "audit and write its scenario manifest",
    )
    uk_audit_parser.add_argument(
        "-o", "--output", default="results/local/uk_audit/scenarios.csv"
    )
    uk_audit_parser.add_argument("--seed", type=int, default=None)

    fold_parser = subparsers.add_parser(
        "fold-board",
        help="Fold new model prediction CSVs into an existing board and "
        "stage the export for review",
    )
    fold_parser.add_argument(
        "--base", required=True, help="Current board's combined predictions.csv"
    )
    fold_parser.add_argument(
        "--add",
        action="append",
        required=True,
        help="Predictions CSV for one new model (repeatable)",
    )
    fold_parser.add_argument(
        "--scoring-source",
        required=True,
        help="Directory holding reference_outputs.csv and scenarios.csv",
    )
    fold_parser.add_argument("--out", required=True, help="Staging directory")
    fold_parser.add_argument(
        "--no-export",
        action="store_true",
        help="Skip the country export (combine and gate only)",
    )
    fold_parser.add_argument(
        "--reference-digest",
        default=None,
        help=(
            "sha256 of reference_outputs.csv for a legacy sidecar without its "
            "own digest, or 'manifest' for the committed snapshot's pin"
        ),
    )

    sweep_parser = subparsers.add_parser(
        "unlisted-input-sweep",
        help="Recompute a frozen run's references with each engine estimate of "
        "an unlisted input replaced by its literal or documented reading, and "
        "list every output that moves",
    )
    from policybench.unlisted_input_sweep import add_arguments as add_sweep_arguments

    add_sweep_arguments(sweep_parser)

    args = parser.parse_args()

    # Enable disk cache for ordinary eval calls. Contract-failure retry/repair
    # commands bypass cache by default, otherwise they can replay the same bad
    # provider response indefinitely.
    if args.command in {
        "eval-no-tools",
        "eval-no-tools-repeated",
        "eval-no-tools-chunked",
    } or (
        args.command in {"retry-failed-responses", "repair-failed-rows"}
        and args.use_cache
    ):
        from policybench.cache import CacheDirError, enable_cache
        from policybench.redaction import redact

        try:
            enable_cache()
        except CacheDirError as exc:
            raise SystemExit(redact(str(exc))) from exc

    if args.command == "uk-audit-sample":
        from policybench.uk_audit import UK_AUDIT_SEED, write_uk_audit_sample

        meta = write_uk_audit_sample(
            args.output, seed=UK_AUDIT_SEED if args.seed is None else args.seed
        )
        print(json.dumps(meta["counts"], indent=1))
        print(f"UK audit sample saved to {args.output}")
        return

    if args.command == "reference-outputs":
        from policybench.ground_truth import calculate_ground_truth
        from policybench.policyengine_runtime import runtime_metadata_for_country
        from policybench.scenarios import (
            get_uk_dataset_path,
            scenario_manifest,
            split_scenarios,
        )

        scenarios, scenario_manifest_input = _load_reference_scenarios(args)
        programs = _parse_programs(
            args.programs,
            get_programs(args.country, args.program_set),
        )
        # Reference outputs are computed once for every household, then
        # partitioned: the private split goes to *-private sibling files that
        # stay out of public exports (see docs/benchmark_card.md).
        df = calculate_ground_truth(scenarios, programs=programs)
        public_scenarios, private_scenarios = split_scenarios(
            scenarios,
            args.private_fraction,
            args.split_seed,
        )
        public_ids = {scenario.id for scenario in public_scenarios}
        source_dataset_path = get_uk_dataset_path() if args.country == "uk" else None
        base_metadata = {
            "metadata_version": 1,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "country": args.country,
            "requested_num_scenarios": args.num_scenarios,
            "seed": args.seed,
            "program_set": args.program_set,
            "programs": sorted(programs),
            "scenario_manifest_input": scenario_manifest_input,
            "private_fraction": args.private_fraction,
            "split_seed": args.split_seed,
            **runtime_metadata_for_country(
                args.country,
                source_dataset_path=source_dataset_path,
            ),
        }

        splits = [
            (
                "public",
                public_scenarios,
                Path(args.output),
                Path(args.scenario_manifest_output),
            )
        ]
        if private_scenarios:
            splits.append(
                (
                    "private",
                    private_scenarios,
                    _private_sibling_path(args.output),
                    _private_sibling_path(args.scenario_manifest_output),
                )
            )

        for split_name, split_scenarios_list, output_path, manifest_path in splits:
            split_ids = {scenario.id for scenario in split_scenarios_list}
            split_df = df[df["scenario_id"].isin(split_ids)].reset_index(drop=True)
            _ensure_parent_dir(str(output_path))
            split_df.to_csv(output_path, index=False)
            _ensure_parent_dir(str(manifest_path))
            scenario_manifest(split_scenarios_list).to_csv(manifest_path, index=False)
            split_metadata = {
                **base_metadata,
                "task": "reference_outputs",
                "reference_csv_sha256": hashlib.sha256(
                    output_path.read_bytes()
                ).hexdigest(),
                "row_count": len(split_df),
                "split": split_name,
                "num_scenarios": len(split_scenarios_list),
                "output": str(output_path),
                "scenario_manifest_output": str(manifest_path),
            }
            _write_metadata(str(output_path), split_metadata)
            _write_metadata(
                str(manifest_path),
                {**split_metadata, "task": "scenario_manifest"},
            )
            label = "" if split_name == "public" else " (private split)"
            print(f"PolicyEngine reference outputs{label} saved to {output_path}")
            print(f"Scenario manifest{label} saved to {manifest_path}")
        if private_scenarios:
            print(
                f"Private split: {len(private_scenarios)} of "
                f"{len(public_ids) + len(private_scenarios)} households "
                f"(fraction {args.private_fraction}, split seed "
                f"{args.split_seed}). Keep *-private files out of public "
                "artifacts."
            )

    elif args.command == "run":
        from policybench.supervisor import Supervisor

        try:
            supervisor = Supervisor(
                model=args.model,
                manifest=Path(args.scenario_manifest),
                run_dir=Path(args.run_dir),
                budget_usd=args.budget_usd,
                max_workers=args.max_workers,
                max_rounds=args.max_rounds,
                program_set=args.program_set,
            )
            state = supervisor.run()
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        print(
            f"{state.model}: {len(state.completed)}/{state.total} scenarios, "
            f"${state.spent_usd:.2f} spent"
            + (" (stale or incomplete)" if supervisor.spent_usd_stale else "")
        )
        if supervisor.projection_warning:
            print(f"WARNING: {supervisor.projection_warning}")
        if state.stopped_reason:
            print(f"STOPPED: {state.stopped_reason}")
            raise SystemExit(1)

    elif args.command == "onboard":
        from policybench.onboard import format_report, run_gauntlet
        from policybench.scenarios import load_scenarios_from_manifest
        from policybench.spec import expand_programs_for_scenario

        scenarios = load_scenarios_from_manifest(args.scenario_manifest)
        scenario = scenarios[0]
        variables = expand_programs_for_scenario(
            get_programs(scenario.country), scenario
        )
        report = run_gauntlet(args.model_id, scenario, variables)
        text = format_report(report)
        print(text)
        if args.report_output:
            Path(args.report_output).write_text(text)
        if report.aborted:
            if args.report_output:
                print(f"Onboarding aborted. Report saved to {args.report_output}")
            raise SystemExit(1)

    elif args.command == "fold-board":
        from policybench.fold_board import fold_board
        from policybench.full_run_export import (
            ReferenceProvenanceError,
            resolve_reference_digest,
        )

        try:
            result = fold_board(
                base_predictions=Path(args.base),
                additions=[Path(p) for p in args.add],
                scoring_source=Path(args.scoring_source),
                out_dir=Path(args.out),
                export=not args.no_export,
                reference_digest=resolve_reference_digest(args.reference_digest),
            )
        except (ReferenceProvenanceError, ValueError) as exc:
            raise SystemExit(str(exc)) from exc
        for name in result["folded"]:
            print(f"folded: {name}")
        for name, reason in result["excluded"].items():
            print(f"EXCLUDED {name}: {reason}")
        print(f"board: {result['models']} models, {result['rows']} rows")
        if result["summary"] is not None:
            print(result["summary"].to_string(index=False))

    elif args.command == "eval-no-tools":
        from policybench.eval_no_tools import (
            run_no_tools_eval,
            run_no_tools_single_output_eval,
        )

        scenarios = _load_eval_scenarios(args)
        scenarios = _slice_scenarios(scenarios, args.scenario_start, args.scenario_end)
        models = _parse_models(args.models)
        programs = _parse_programs(
            args.programs,
            get_programs(args.country, args.program_set),
        )
        _ensure_parent_dir(args.output)
        runner = (
            run_no_tools_single_output_eval if args.single_output else run_no_tools_eval
        )
        try:
            df = runner(
                scenarios,
                models=models,
                programs=programs,
                output_path=args.output,
                include_explanations=not args.no_explanations,
            )
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        if stopped := df.attrs.get("fatal_models"):
            print(f"Fatal provider stop for {', '.join(stopped)}.")
            if not df.empty:
                print(f"Partial predictions saved to {args.output}")
            else:
                print("No predictions saved.")
            print(f"Resume metadata saved to {args.output}.meta.json")
            raise SystemExit(1)
        df.to_csv(args.output, index=False)
        print(f"No-tools predictions saved to {args.output}")

    elif args.command == "eval-no-tools-repeated":
        from policybench.eval_no_tools import run_repeated_no_tools_eval

        scenarios = _load_eval_scenarios(args)
        scenarios = _slice_scenarios(scenarios, args.scenario_start, args.scenario_end)
        models = _parse_models(args.models)
        programs = _parse_programs(
            args.programs,
            get_programs(args.country, args.program_set),
        )
        try:
            df = run_repeated_no_tools_eval(
                scenarios,
                repeats=args.repeats,
                output_dir=args.output_dir,
                models=models,
                programs=programs,
                include_explanations=not args.no_explanations,
                single_output=args.single_output,
            )
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
        print(f"Repeated no-tools predictions saved to {args.output_dir}")
        print(f"Total rows: {len(df)}")

    elif args.command == "merge-model-outputs":
        from policybench.chunked_eval import merge_model_outputs

        directory = Path(args.output_dir)
        models = list(_parse_models(args.models))
        try:
            merge_model_outputs(
                model_output_paths=[
                    directory / "by_model" / f"{m}.csv" for m in models
                ],
                output_path=directory / "predictions.csv",
                expected_models=models,
            )
        except (OSError, ValueError) as exc:
            raise SystemExit(str(exc)) from exc

    elif args.command == "eval-no-tools-chunked":
        from policybench.chunked_eval import run_chunked_eval

        try:
            output = run_chunked_eval(
                scenario_manifest=args.scenario_manifest,
                output_dir=args.output_dir,
                country=args.country,
                models=list(_parse_models(args.models)),
                program_set=args.program_set,
                chunk_size=args.chunk_size,
                parallel=args.parallel,
                model_parallel=args.model_parallel,
                chunk_attempts=args.chunk_attempts,
                include_explanations=not args.no_explanations,
                single_output=args.single_output,
            )
        except (FileNotFoundError, RuntimeError, ValueError) as exc:
            raise SystemExit(str(exc)) from exc
        print(f"Chunked no-tools predictions saved to {output}")

    elif args.command == "eval-no-tools-batch":
        from policybench.batch_eval import adapter_for_model, run_batch_eval
        from policybench.scenarios import load_scenarios_from_manifest

        scenarios = load_scenarios_from_manifest(args.scenario_manifest)
        _check_manifest_country(scenarios, args.country)
        programs = get_programs(args.country, args.program_set)
        models = _parse_models(args.models)
        run_dir = Path(args.output_dir)
        for model_name, model_id in models.items():
            try:
                adapter = adapter_for_model(model_id)
            except ValueError as exc:
                raise SystemExit(str(exc)) from exc
            if adapter is None:
                raise SystemExit(
                    f"{model_name} ({model_id}) has no batch API — run it "
                    "with eval-no-tools-chunked instead."
                )
        for model_name, model_id in models.items():
            try:
                run_batch_eval(
                    scenarios=scenarios,
                    programs=programs,
                    model_name=model_name,
                    model_id=model_id,
                    run_dir=run_dir,
                    poll_seconds=args.poll_seconds,
                    max_wait_seconds=args.max_wait_seconds,
                )
            except (RuntimeError, TimeoutError, ValueError) as exc:
                raise SystemExit(str(exc)) from exc

    elif args.command == "export-full-run":
        from policybench.full_run_export import (
            ReferenceProvenanceError,
            export_full_run,
            parse_reference_digest_args,
        )

        try:
            export_full_run(
                run_dir=args.run_dir,
                countries=args.countries,
                reference_digest=parse_reference_digest_args(args.reference_digest),
                app_data_output=args.app_data_output,
                skip_app_data=args.skip_app_data,
                program_set=args.program_set,
            )
        except (FileNotFoundError, ReferenceProvenanceError) as exc:
            raise SystemExit(str(exc)) from exc

    elif args.command == "audit-prepare":
        from policybench.audit import prepare_audit

        grounding_lookup = None
        if args.grounding_csv:
            grounding_df = read_csv(args.grounding_csv)
            grounding_lookup = {
                (str(row.scenario_id), str(row.variable)): str(row.grounding)
                for row in grounding_df.itertuples()
                if str(row.grounding).strip()
            }
        template_version = args.template_version
        if template_version not in JUDGE_TEMPLATE_HEADERS:
            raise SystemExit(
                f"audit-prepare: no judge template version {template_version}; "
                f"the versions are {sorted(JUDGE_TEMPLATE_HEADERS)}"
            )
        cases = prepare_audit(
            Path(args.country_dir),
            Path(args.audit_dir),
            grounding_lookup=grounding_lookup,
            template_version=template_version,
        )
        print(
            f"Prepared {len(cases)} audit cases under {args.audit_dir}; new and "
            f"re-opened cases are on judge template v{template_version}. "
            f"Run scripts/run_audit_codex.sh {args.audit_dir} to classify."
        )

    elif args.command == "audit-collect":
        from policybench.audit import collect_audit

        country_dir = Path(args.country_dir)
        try:
            out = collect_audit(country_dir, Path(args.audit_dir))
        except FileNotFoundError as exc:
            raise SystemExit(str(exc)) from exc
        template, prompt_hash = out["template"], out["prompt_hash"]
        if not (template.empty and prompt_hash.empty):
            # A verdict judged on other words than its prompt.md's is not
            # this case's verdict.
            for case_id, problem in template.itertuples(index=False):
                print(f"TEMPLATE: {case_id}: {problem}")
            for case_id, problem in prompt_hash.itertuples(index=False):
                print(f"PROMPT: {case_id}: {problem}")
            disagree = {*template["case_id"], *prompt_hash["case_id"]}
            raise SystemExit(
                f"{len(disagree)} verdicts disagree with their prompt.md on the "
                "judge template version or the bytes their judge read; re-run "
                "audit-prepare, which re-opens them, and re-judge"
            )
        hedged = out["hedged"]
        if not hedged.empty and not args.allow_hedged:
            for case_id in hedged["case_id"]:
                print(f"HEDGED: {case_id}")
            raise SystemExit(
                f"{len(hedged)} verdicts hedge instead of diagnosing; delete "
                f"their cases/<id>/verdict.json and re-run the classifier, or "
                f"pass --allow-hedged to write anyway"
            )
        output_dir = Path(args.output_dir) if args.output_dir else Path(args.audit_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        country = country_dir.name
        out["row"].to_csv(
            output_dir / f"{country}_audit_row_annotations.csv", index=False
        )
        out["case"].to_csv(
            output_dir / f"{country}_audit_case_annotations.csv", index=False
        )
        suspect = out["case"]
        n_suspect = (
            int(suspect["reference_suspect"].sum())
            if not suspect.empty and "reference_suspect" in suspect
            else 0
        )
        print(
            f"Collected {len(out['row'])} row / {len(out['case'])} case annotations "
            f"to {output_dir}; {len(out['missing'])} cases missing verdicts; "
            f"{len(out['hedged'])} hedged; "
            f"{n_suspect} cases flag the PolicyEngine reference as suspect."
        )

    elif args.command == "consensus-flags":
        from dataclasses import replace

        from policybench.consensus import (
            PROTOTYPE_PARAMS,
            ConsensusParams,
            consensus_report,
            file_sha256,
            load_payload,
        )

        params = PROTOTYPE_PARAMS if args.prototype else ConsensusParams()
        overrides = {
            name: getattr(args, name)
            for name in (
                "min_models",
                "top_k",
                "min_top",
                "tolerance",
                "answer_rounding",
                "zero_cluster_min_models",
                "binary_outputs",
            )
            if getattr(args, name) is not None
        }
        params = replace(params, **overrides)
        payload_path = Path(args.payload)
        report = consensus_report(
            load_payload(payload_path, args.country),
            params,
            source=str(payload_path),
            source_sha256=file_sha256(payload_path),
        )
        _ensure_parent_dir(args.output)
        Path(args.output).write_text(json.dumps(report, indent=2) + "\n")
        print(
            f"Flagged {report['flagged_cells']} of {report['scored_cells']} scored "
            f"cells ({report['models']} models) -> {args.output}"
        )

    elif args.command == "adversary-prepare":
        from policybench.consensus import load_payload
        from policybench.reference_adversary import (
            STAGE1_PROMPT,
            _case_id,
            build_adversary_cases,
            load_derivations,
            prepare_adversary,
        )

        flags_report = json.loads(Path(args.flags).read_text())
        flags = flags_report["flags"]
        payload_path = Path(args.payload)
        payload = load_payload(payload_path, args.country)
        adversary_dir = Path(args.adversary_dir)
        skipped: dict[tuple[str, str], str] = {}
        if args.skip_cells:
            for cell in json.loads(Path(args.skip_cells).read_text()):
                key = (str(cell["scenario_id"]), str(cell["variable"]))
                skipped[key] = str(cell.get("covered_by", ""))
        # Held references first, so "not flagged" means not flagged at all.
        unheld = flags
        held_report = None
        protected_ids = {_case_id(args.country, sid, var) for sid, var in skipped}
        if args.held_references:
            from policybench.consensus import (
                ConsensusParams,
                consensus_flags,
                file_sha256,
            )
            from policybench.held_references import (
                apply_held_references,
                load_held_references,
            )

            # A hold is checked against the payload it is applied with, so the
            # flags must be that payload's: flags from an older payload would
            # lack a consensus that has formed since, and a hold would hide it.
            payload_sha256 = file_sha256(payload_path)
            source_sha256 = flags_report.get("source_sha256")
            if source_sha256 != payload_sha256:
                raise SystemExit(
                    f"adversary-prepare: --held-references needs flags computed "
                    f"from {payload_path} (sha256 {payload_sha256}), and "
                    f"{args.flags} records "
                    + (f"sha256 {source_sha256}" if source_sha256 else "no payload")
                    + "; recompute them with policybench consensus-flags"
                )
            # The recorded hash is a claim. The flags themselves must be what
            # the trigger computes from this payload at their own parameters.
            try:
                flag_params = ConsensusParams(**flags_report["params"])
            except (KeyError, TypeError, ValueError) as exc:
                raise SystemExit(
                    f"adversary-prepare: {args.flags} carries no usable "
                    f"consensus parameters ({exc}); recompute the flags"
                ) from exc
            if consensus_flags(payload, flag_params) != flags:
                raise SystemExit(
                    f"adversary-prepare: {args.flags} is not what the consensus "
                    f"trigger computes from {payload_path} at its recorded "
                    "parameters; recompute it with policybench consensus-flags"
                )
            unheld, held_report = apply_held_references(
                flags, load_held_references(args.held_references), payload
            )
            # The held flags' cases are built only for their ids.
            unheld_ids = {id(flag) for flag in unheld}
            held_cases = build_adversary_cases(
                payload, [flag for flag in flags if id(flag) not in unheld_ids]
            )
            protected_ids.update(case.case_id for case in held_cases)
            for row in held_report["not_applied"]:
                # A record that no longer applies leaves its cell to the pass,
                # which judges it unless another audit covers it.
                cell = (row["scenario_id"], row["variable"])
                row["case"] = "covered_elsewhere" if cell in skipped else "prepared"
            held_report = {
                "held_references": str(args.held_references),
                "held_references_sha256": file_sha256(args.held_references),
                "flags": str(args.flags),
                "flags_sha256": file_sha256(args.flags),
                "payload_sha256": payload_sha256,
                **held_report,
            }
        # Preparation removes unlisted cases. Only the stage-1 prompt belongs
        # to preparation itself. A runner may have left other files mid-run.
        runner_files = []
        for case_id in sorted(protected_ids):
            case_dir = adversary_dir / "cases" / case_id
            if case_dir.is_dir() and any(
                child.name != STAGE1_PROMPT for child in case_dir.iterdir()
            ):
                runner_files.append(case_id)
        if runner_files:
            raise SystemExit(
                f"adversary-prepare: {adversary_dir} holds a runner's files for "
                f"cells now listed as held or skipped ({', '.join(runner_files)}). "
                "Prepare into a new directory or move those case directories aside."
            )
        kept = [f for f in unheld if (f["scenario_id"], f["variable"]) not in skipped]
        derivations = (
            load_derivations(Path(args.annotations_dir), args.country)
            if args.annotations_dir
            else None
        )
        cases = build_adversary_cases(payload, kept, derivations=derivations)
        prepare_adversary(adversary_dir, cases)
        # The directory describes this preparation, so a listing left by an
        # earlier one with --held-references does not outlive it.
        held_path = adversary_dir / "held_references.json"
        held_note = ""
        if held_report is None:
            held_path.unlink(missing_ok=True)
        else:
            held_path.write_text(json.dumps(held_report, indent=2) + "\n")
            held_note = (
                f"; {len(held_report['held'])} listed as checked and held in "
                f"{held_path}"
            )
            stale = [
                f"{row['scenario_id']} {row['variable']} ({row['reason']}; "
                + ("judged" if row["case"] == "prepared" else "covered elsewhere")
                + ")"
                for row in held_report["not_applied"]
            ]
            if stale:
                held_note += f"; held records that no longer apply: {', '.join(stale)}"
        print(
            f"Prepared {len(cases)} adversary cases under {args.adversary_dir} "
            f"({len(unheld) - len(kept)} flagged cells skipped as covered "
            f"elsewhere{held_note}). "
            "Run scripts/run_reference_adversary_claude.sh or "
            "scripts/run_reference_adversary_codex.sh inside a Subfleet lane."
        )

    elif args.command == "adversary-collect":
        import pandas as pd

        from policybench.reference_adversary import (
            adjudication_queue,
            collect_adversary,
            merge_judges,
        )

        specs = []
        for spec in args.adversary_dir:
            # LABEL=DIR splits at the first "=", so a directory may contain
            # "="; text before it that is not a label is part of a bare DIR.
            label, separator, directory = spec.partition("=")
            if not (separator and re.fullmatch(r"[A-Za-z0-9._-]+", label)):
                label, directory = Path(spec).name, spec
            if not directory:
                raise SystemExit(
                    f"adversary-collect: {spec!r} names no directory after '='"
                )
            specs.append((label, directory))
        absent = [
            directory
            for _, directory in specs
            if not (Path(directory) / "cases.jsonl").is_file()
        ]
        if absent:
            # A mistyped directory would otherwise collect as an empty judge.
            raise SystemExit(
                f"adversary-collect: no cases.jsonl in {', '.join(absent)}; "
                "not a prepared adversary directory"
            )
        # Each label names its judge's files, adversary_<label>_<table>.csv. A
        # repeated label would overwrite one judge's files with another's, and
        # so would two that differ only in case on a case-insensitive file
        # system (macOS by default); "merged" would collide with the merged
        # table.
        folded = [label.casefold() for label, _ in specs]
        repeated = sorted(
            {label for label, _ in specs if folded.count(label.casefold()) > 1}
        )
        if repeated:
            raise SystemExit(
                f"adversary-collect: judge label(s) {', '.join(repeated)} given "
                "more than once (labels ignore case); label each directory "
                "(LABEL=DIR) uniquely"
            )
        if "merged" in folded:
            raise SystemExit(
                "adversary-collect: the judge label 'merged' is reserved for "
                "the merged table; label that directory otherwise (LABEL=DIR)"
            )
        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        by_judge = {}
        inconsistent = []
        missing = 0
        for label, directory in specs:
            out = collect_adversary(Path(directory))
            by_judge[label] = out["verdicts"]
            inconsistent.append(out["inconsistent"].assign(judge=label))
            missing += len(out["missing"])
            for key in ("verdicts", "missing", "inconsistent"):
                out[key].to_csv(
                    output_dir / f"adversary_{label}_{key}.csv", index=False
                )
            print(
                f"{label}: {len(out['verdicts'])} verdicts, "
                f"{len(out['missing'])} missing, "
                f"{len(out['inconsistent'])} inconsistent"
            )
        merged = merge_judges(by_judge)
        merged.to_csv(output_dir / "adversary_merged_verdicts.csv", index=False)
        queue = adjudication_queue(merged, pd.concat(inconsistent, ignore_index=True))
        queue.to_csv(output_dir / "adversary_adjudication_queue.csv", index=False)
        print(
            f"{len(queue)} of {len(merged)} cases go to developer adjudication "
            f"(a verdict other than reference_holds, or an inconsistent one) "
            f"-> {output_dir}"
        )
        if missing and not args.allow_missing:
            raise SystemExit(
                f"adversary-collect: {missing} case(s) have no usable verdict "
                "(see adversary_<label>_missing.csv); re-run the judge, or pass "
                "--allow-missing to accept an incomplete collection"
            )

    elif args.command == "population-weights":
        from policybench.config import TAX_YEAR
        from policybench.population_weights import write_population_weight_payload

        year = TAX_YEAR if args.year is None else args.year
        output = write_population_weight_payload(
            args.output,
            countries=args.countries,
            year=year,
        )
        print(f"Population weights saved to {output}")

    elif args.command == "compare-prompt-modes":
        from policybench.prompt_mode_comparison import compare_prompt_modes

        compare_prompt_modes(
            reference_outputs=args.reference_outputs,
            multi_predictions=args.multi_predictions,
            single_predictions=args.single_predictions,
            output_dir=args.output_dir,
        )

    elif args.command == "retry-failed-responses":
        from policybench.retry_eval import run_retry_round

        outputs = run_retry_round(
            country=args.country,
            source_predictions=args.source_predictions,
            scenario_manifest=args.scenario_manifest,
            output_dir=args.output_dir,
            program_set=args.program_set,
            chunk_size=args.chunk_size,
            parallel=args.parallel,
            model_parallel=args.model_parallel,
            chunk_attempts=args.chunk_attempts,
            require_explanations=not args.no_explanations,
            models=args.models,
            max_responses=args.max_responses,
            prepare_only=args.prepare_only,
        )
        print("\n=== Retry outputs ===")
        for name, path in outputs.items():
            print(f"{name}: {path}")

    elif args.command == "repair-failed-rows":
        from policybench.row_repair import run_row_repair_round

        outputs = run_row_repair_round(
            country=args.country,
            source_predictions=args.source_predictions,
            scenario_manifest=args.scenario_manifest,
            output_dir=args.output_dir,
            attempts_per_row=args.attempts_per_row,
            parallel=args.parallel,
            require_explanations=not args.no_explanations,
            models=args.models,
            max_rows=args.max_rows,
            prepare_only=args.prepare_only,
        )
        print("\n=== Row repair outputs ===")
        for name, path in outputs.items():
            print(f"{name}: {path}")

    elif args.command == "analyze":
        if args.scenario_manifest is None:
            args.scenario_manifest = "results/local/scenarios.csv"
        elif not Path(args.scenario_manifest).is_file():
            raise SystemExit(f"Scenario manifest not found at {args.scenario_manifest}")

        import pandas as pd

        from policybench.analysis import (
            analyze_no_tools,
            build_scenario_prompt_map,
            export_analysis,
            export_dashboard_data,
            reference_prompt_variables,
            refuse_lost_households,
            validate_dashboard_weights,
        )
        from policybench.dashboard_schema import dump_dashboard_payload
        from policybench.full_run_export import (
            PREDICTION_KEY_DTYPES,
            ReferenceProvenanceError,
            reference_corrections,
            reference_differences,
            reference_policyengine_bundles,
            refuse_other_households,
            resolve_reference_digest,
            validate_unique_prediction_rows,
        )
        from policybench.reference_exclusions import (
            exclusions_path_for,
            load_reference_exclusions,
            read_reference_csv,
            resolve_reference_path,
            split_reference,
        )
        from policybench.reference_readings import reference_sidecar, run_readings

        # An adjacent reference_exclusions.json removes outputs whose reference
        # depends on an input the data never carried; they are scored for no model.
        reference_path = resolve_reference_path(args.ground_truth)
        reference_exclusions = load_reference_exclusions(
            exclusions_path_for(reference_path)
        )
        gt = refuse_blank_ids(
            read_reference_csv(
                reference_path,
                reference_exclusions,
                dtype=PREDICTION_KEY_DTYPES,
            )
        )
        reference_variables = reference_prompt_variables(gt)
        gt, excluded_reference = split_reference(gt, reference_exclusions)
        if not excluded_reference.empty:
            print(
                f"reference exclusions: {len(excluded_reference)} outputs removed "
                "from scoring (reference_exclusions.json)"
            )
        # An adjacent reference_readings.json lists households whose facts support
        # several right sets of amounts; each model is scored under one of them. The
        # reference sidecar says whether there is one.
        reference_readings = run_readings(
            Path(reference_path).parent, reference_sidecar(reference_path)
        )
        if reference_readings:
            print(
                f"accepted readings: {len(reference_readings)} households have more "
                "than one right set of amounts (reference_readings.json)"
            )
            if not Path(args.scenario_manifest).is_file():
                raise SystemExit(
                    "reference_readings.json needs the scenario manifest: the "
                    "reading is picked with the headline's household weights"
                )
        no_tools = read_csv(args.predictions, dtype=PREDICTION_KEY_DTYPES)
        validate_unique_prediction_rows(no_tools)
        repeated_predictions = None
        if args.runs_dir:
            from policybench.eval_no_tools import load_repeated_predictions

            repeated_predictions = load_repeated_predictions(args.runs_dir)
            validate_unique_prediction_rows(repeated_predictions, per_run=True)

        scenario_manifest_path = Path(args.scenario_manifest)
        scenarios = None
        policyengine_bundles = None
        if scenario_manifest_path.exists():
            scenarios = refuse_blank_ids(
                read_csv(scenario_manifest_path, dtype=PREDICTION_KEY_DTYPES)
            )
            # Before anything is excluded, filtered or written. A household that only
            # the manifest names would be on the dashboard with no score.
            named = pd.concat([gt, excluded_reference])
            try:
                refuse_other_households(named, scenarios)
            except ValueError as exc:
                raise SystemExit(str(exc)) from exc
            country = (
                str(scenarios["country"].dropna().iloc[0]).lower()
                if "country" in scenarios.columns
                and not scenarios["country"].dropna().empty
                else "us"
            )
            if not args.sample_weights:
                country = validate_dashboard_weights(gt, scenarios)
            try:
                policyengine_bundles = reference_policyengine_bundles(
                    Path(reference_path),
                    country,
                    require_digest=True,
                    manifest_reference_sha256=resolve_reference_digest(
                        args.reference_digest, country
                    ),
                )
            except ReferenceProvenanceError as exc:
                raise SystemExit(str(exc)) from exc

        analysis = analyze_no_tools(
            gt,
            no_tools,
            scenarios=scenarios,
            repeated_predictions=repeated_predictions,
            sample_weights=args.sample_weights,
            reference_readings=reference_readings,
        )
        if scenarios is not None:
            manifest_ids = set(scenarios["scenario_id"])
            gt_ids = set(gt["scenario_id"])
            prediction_ids = set(no_tools["scenario_id"])
            if not gt_ids.issubset(manifest_ids):
                missing = ", ".join(sorted(gt_ids - manifest_ids)[:5])
                raise SystemExit(
                    "Reference-output file contains scenario ids not present in the "
                    f"scenario manifest: {missing}"
                )
            if not prediction_ids.issubset(manifest_ids):
                missing = ", ".join(sorted(prediction_ids - manifest_ids)[:5])
                raise SystemExit(
                    "Prediction file contains scenario ids not present in the "
                    f"scenario manifest: {missing}"
                )
            if not args.sample_weights:
                # The dashboard refuses such a board too, once the files are written.
                refuse_lost_households(gt, named, scenarios, country)
        exported = export_analysis(analysis, args.output_dir)
        if args.sample_weights:
            print("Using sample weights for local analysis. Dashboard export skipped.")
        elif scenarios is not None:
            scenario_prompts = build_scenario_prompt_map(
                scenarios,
                reference_variables,
            )
            scored = set(zip(gt["scenario_id"], gt["variable"]))
            dashboard_path = export_dashboard_data(
                gt,
                no_tools,
                analysis,
                scenarios,
                args.app_data_output,
                policyengine_bundles=policyengine_bundles,
                scenario_prompts=scenario_prompts,
                excluded_reference=excluded_reference,
                reference_exclusions=reference_exclusions,
                reference_readings=reference_readings,
                reference_corrections=reference_corrections(
                    Path(reference_path), scored
                ),
            )
            differences = reference_differences(Path(reference_path), scored)
            if differences:
                board = json.loads(dashboard_path.read_text(encoding="utf-8"))
                for bench in board["countries"].values():
                    bench.update(differences)
                dashboard_path.write_text(
                    dump_dashboard_payload(board, source=str(dashboard_path)),
                    encoding="utf-8",
                )
            exported["dashboard_data"] = dashboard_path
        else:
            print(
                f"\nDashboard export skipped: scenario manifest not found at "
                f"{scenario_manifest_path}"
            )

        print("\n=== AI Alone Metrics ===")
        print(analysis["metrics"].to_string(index=False))
        print("\n=== Summary by Model ===")
        print(analysis["model_summary"].to_string(index=False))
        print("\n=== Summary by Variable ===")
        print(analysis["variable_summary"].to_string(index=False))
        if not analysis["run_stability"].empty:
            print("\n=== Run Stability ===")
            print(analysis["run_stability"].to_string(index=False))
        if not analysis["usage_summary"].empty:
            print("\n=== Usage Summary ===")
            print(analysis["usage_summary"].to_string(index=False))
        print("\n=== Exported Artifacts ===")
        for name, path in exported.items():
            print(f"{name}: {path}")

    elif args.command == "runstore":
        from policybench.runstore import run_runstore_command

        run_runstore_command(args)

    elif args.command == "export-scorer-vectors":
        from policybench.scorer_vectors import write_scorer_vectors

        output = write_scorer_vectors(args.output, seed=args.seed)
        size_kb = output.stat().st_size / 1024
        print(f"Scorer parity vectors saved to {output} ({size_kb:.1f} KB)")

    elif args.command == "validate-dashboard":
        import json as json_module

        from policybench.dashboard_schema import validate_dashboard_payload
        from policybench.publish_dashboard import PublishError, load_dashboard_json

        payload_path = Path(args.path)
        if not payload_path.exists():
            raise SystemExit(f"Missing dashboard payload: {payload_path}")
        try:
            # The publisher's own parser, so NaN and Infinity fail here too.
            payload = load_dashboard_json(payload_path.read_bytes())
        except (json_module.JSONDecodeError, PublishError) as exc:
            raise SystemExit(f"{payload_path} is not valid JSON: {exc}") from exc
        # The CLI check is the pre-publish gate, so it matches
        # publish-dashboard strictness: wrong answers need judge annotations.
        errors = validate_dashboard_payload(payload, require_failure_annotations=True)
        if errors:
            for error in errors:
                print(f"ERROR: {error}")
            raise SystemExit(
                f"{payload_path} failed dashboard validation with "
                f"{len(errors)} error{'s' if len(errors) != 1 else ''}"
            )
        print(f"{payload_path} is a valid dashboard payload")

    elif args.command == "publish-dashboard":
        from policybench.publish_dashboard import publish_dashboard

        pointer = publish_dashboard(
            args.source,
            args.tag,
            repo=args.repo,
            pointer_output=args.pointer_output,
            run_dir=args.run_dir,
            base_payload=args.base_payload,
            release_facts=args.release_facts,
            dry_run=args.dry_run,
        )
        action = "Validated (dry run)" if args.dry_run else "Published"
        print(f"{action} {args.source} -> {pointer['url']}")
        print(f"sha256: {pointer['sha256']}")
        print(f"Pointer written to {args.pointer_output}")

    elif args.command == "release-commit":
        from policybench.release_tags import run_release_commit

        run_release_commit(args)

    elif args.command == "seal-release":
        from policybench.release_tags import run_seal

        run_seal(args)

    elif args.command == "unlisted-input-sweep":
        from policybench.unlisted_input_sweep import run as run_unlisted_input_sweep

        code = run_unlisted_input_sweep(args)
        if code:
            sys.exit(code)

    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
