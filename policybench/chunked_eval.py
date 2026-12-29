"""Chunked, resumable orchestration for no-tools model evaluations."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from policybench.config import DEFAULT_PROGRAM_SET, MODELS, get_programs
from policybench.eval_no_tools import (
    expected_output_counts,
    is_infrastructure_error_text,
)
from policybench.saved_csv import read_csv
from policybench.scenarios import Scenario, load_scenarios_from_manifest
from policybench.spec import expand_programs_for_scenario
from policybench.spend_ledger import (
    read_spend_ledger,
    replace_spend_ledger,
    spend_ledger_path,
)

SERIAL_ONLY_MODEL_PREFIXES = ("claude-",)


@dataclass(frozen=True)
class ScenarioChunk:
    start: int
    end: int
    path: Path


def expected_rows(*, scenario_program_counts: list[int]) -> int:
    return sum(scenario_program_counts)


def model_requires_serial_execution(model: str) -> bool:
    """Return whether model calls must run on the main thread."""
    return model.startswith(SERIAL_ONLY_MODEL_PREFIXES)


def chunk_is_complete(
    path: Path,
    *,
    scenario_program_counts: list[int],
    require_explanations: bool = True,
    expected_keys: set[tuple[str, str, str]] | None = None,
) -> bool:
    """Return whether a chunk wrote the expected rows.

    Missing predictions and missing explanations are valid benchmark outcomes
    when they come from model output/contract failures. Provider transport
    failures remain incomplete so the orchestration layer can retry/resume.
    """
    if not path.exists():
        return False
    try:
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    except (
        OSError,
        UnicodeDecodeError,
        pd.errors.EmptyDataError,
        pd.errors.ParserError,
    ):
        return False
    if expected_keys is not None:
        columns = ["model", "scenario_id", "variable"]
        if not set(columns).issubset(frame.columns):
            raise ValueError(f"Missing row keys in {path}. Use a fresh output path.")
        keys = set(frame[columns].itertuples(index=False, name=None))
        # A valid partial checkpoint can resume. Never hand extraneous or
        # duplicate rows to the worker, which could retain them on resume.
        if len(keys) != len(frame) or not keys <= expected_keys:
            raise ValueError(f"Unexpected row keys in {path}. Use a fresh output path.")
        if keys != expected_keys:
            return False
    if len(frame) != expected_rows(scenario_program_counts=scenario_program_counts):
        return False
    required_columns = {"model", "scenario_id", "variable", "prediction"}
    if not required_columns.issubset(frame.columns):
        return False
    if require_explanations and "explanation" not in frame.columns:
        return False
    if "error" in frame.columns:
        errors = frame["error"].fillna("").astype(str)
        if errors.map(is_infrastructure_error_text).any():
            return False
    return True


def chunk_scenario_ranges(
    *,
    scenario_count: int,
    chunk_size: int,
    chunk_dir: Path,
) -> list[ScenarioChunk]:
    chunks = []
    for start in range(0, scenario_count, chunk_size):
        end = min(start + chunk_size, scenario_count)
        chunks.append(
            ScenarioChunk(
                start=start,
                end=end,
                path=chunk_dir / f"s{start:04d}_{end:04d}.csv",
            )
        )
    return chunks


def run_chunk(
    *,
    country: str,
    model: str,
    program_set: str,
    scenario_manifest: Path,
    scenario_count: int,
    output: Path,
    start: int,
    end: int,
    include_explanations: bool,
    single_output: bool,
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "policybench.cli",
        "eval-no-tools",
        "--num-scenarios",
        str(scenario_count),
        "--country",
        country,
        "--program-set",
        program_set,
        "--scenario-manifest",
        str(scenario_manifest),
        "--scenario-start",
        str(start),
        "--scenario-end",
        str(end),
        "--model",
        model,
        "-o",
        str(output),
    ]
    if not include_explanations:
        cmd.append("--no-explanations")
    if single_output:
        cmd.append("--single-output")

    subprocess.run(cmd, check=True)


def run_chunk_with_retries(
    *,
    country: str,
    model: str,
    program_set: str,
    scenario_manifest: Path,
    scenario_count: int,
    output: Path,
    start: int,
    end: int,
    include_explanations: bool,
    single_output: bool,
    scenario_program_counts: list[int],
    attempts: int = 1,
) -> None:
    if attempts <= 0:
        raise ValueError("attempts must be positive.")

    last_error: BaseException | None = None
    for attempt in range(1, attempts + 1):
        try:
            run_chunk(
                country=country,
                model=model,
                program_set=program_set,
                scenario_manifest=scenario_manifest,
                scenario_count=scenario_count,
                output=output,
                start=start,
                end=end,
                include_explanations=include_explanations,
                single_output=single_output,
            )
        except subprocess.CalledProcessError as exc:
            last_error = exc
        else:
            if chunk_is_complete(
                output,
                scenario_program_counts=scenario_program_counts,
                require_explanations=include_explanations,
            ):
                return
            last_error = RuntimeError(f"Incomplete chunk output: {output}")

        if attempt < attempts:
            print(f"{model} chunk {start}:{end} failed attempt {attempt}; retrying")

    if last_error is not None:
        raise last_error


@dataclass(frozen=True)
class _ChunkWorkload:
    model: str
    scenarios: list[Scenario]
    programs: list[str]
    single_output: bool

    def validate(
        self, chunk: ScenarioChunk, require_explanations: bool
    ) -> set[tuple[str, str, str]]:
        """Check the worker sidecar and return the exact keys for this slice."""
        from policybench.eval_no_tools import (
            _build_resume_metadata,
            _validate_resume_metadata,
        )

        batch = self.scenarios[chunk.start : chunk.end]
        metadata = _build_resume_metadata(
            task="eval_no_tools_single_output"
            if self.single_output
            else "eval_no_tools_batch",
            scenarios=batch,
            models={self.model: MODELS[self.model]},
            programs=self.programs,
            run_id=None,
            include_explanations=require_explanations,
        )
        _validate_resume_metadata(str(chunk.path), metadata, batch)
        return {
            (self.model, scenario.id, variable)
            for scenario in batch
            for variable in expand_programs_for_scenario(self.programs, scenario)
        }


def incomplete_chunks(
    *,
    chunks: list[ScenarioChunk],
    scenario_program_counts: list[int],
    require_explanations: bool,
    workload: _ChunkWorkload | None = None,
) -> list[ScenarioChunk]:
    """Check structural completeness, plus identity when considering reuse."""
    pending = []
    for chunk in chunks:
        if not chunk.path.exists() and not spend_ledger_path(chunk.path).exists():
            pending.append(chunk)
            continue
        expected_keys = (
            workload.validate(chunk, require_explanations) if workload else None
        )
        if not chunk_is_complete(
            chunk.path,
            scenario_program_counts=scenario_program_counts[chunk.start : chunk.end],
            require_explanations=require_explanations,
            expected_keys=expected_keys,
        ):
            pending.append(chunk)
    return pending


def merge_chunks(
    *,
    model: str,
    chunk_paths: list[Path],
    output_path: Path,
) -> None:
    frames = [read_csv(path) for path in chunk_paths]
    merged = pd.concat(frames, ignore_index=True)
    duplicate_count = merged.duplicated(["model", "scenario_id", "variable"]).sum()
    if duplicate_count:
        raise ValueError(f"{model} has {duplicate_count} duplicate output rows.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(output_path, index=False)
    _merge_spend_ledgers(chunk_paths, output_path)
    print(f"Wrote {output_path} ({len(merged):,} rows)")


def _merge_spend_ledgers(input_paths: list[Path], output_path: Path) -> None:
    records = [
        record
        for path in input_paths
        for record in read_spend_ledger(spend_ledger_path(path))
    ]
    replace_spend_ledger(spend_ledger_path(output_path), records)


def _cohort_records(paths: list[Path], models: list[str]) -> list[dict]:
    """Read the sync or batch mirror beside each explicitly named CSV."""
    records = []
    owners = {}
    for path, model in zip(paths, models, strict=True):
        ledger = spend_ledger_path(path)
        if not ledger.is_file():
            raise ValueError(f"Missing spend ledger for {model}: {ledger}")
        start = len(records)
        with ledger.open(encoding="utf-8") as source:
            for number, line in enumerate(source, 1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid spend ledger {ledger}:{number}") from exc
                if not isinstance(record, dict) or record.get("model", model) != model:
                    raise ValueError(f"Expected spend records for {model} in {ledger}")
                key = record.get("call_key")
                if not isinstance(key, str) or not key:
                    raise ValueError(f"Missing call_key in {ledger}:{number}")
                if owners.setdefault(key, model) != model:
                    raise ValueError("A call_key belongs to more than one model.")
                records.append(record)
        if len(records) == start:
            raise ValueError(f"Empty spend ledger for {model}: {ledger}")
    return records


def _write_cohort(merged: pd.DataFrame, records: list[dict], output_path: Path) -> None:
    """Keep the old CSV on ledger failure and roll back a failed CSV rename."""
    ledger = spend_ledger_path(output_path)
    with TemporaryDirectory(dir=output_path.parent) as staging:
        pending = Path(staging) / "predictions.csv"
        backup = Path(staging) / "previous.jsonl"
        merged.to_csv(pending, index=False)
        if ledger.exists():
            shutil.copy2(ledger, backup)
        replace_spend_ledger(ledger, records)
        try:
            pending.replace(output_path)
        except OSError:
            if backup.exists():
                backup.replace(ledger)
            else:
                ledger.unlink(missing_ok=True)
            raise


def merge_model_outputs(
    *,
    model_output_paths: list[Path],
    output_path: Path,
    expected_models: list[str] | None = None,
) -> Path:
    """Combine existing CSVs and ledgers without scheduling any model work."""
    frames = [
        pd.read_csv(path, dtype=str, keep_default_na=False)
        for path in model_output_paths
    ]
    if expected_models is not None:
        # A full cohort shares a workload. Retry subsets can differ by model.
        reference = None
        for model, frame in zip(expected_models, frames, strict=True):
            required = {"model", "scenario_id", "variable", "prediction"}
            if frame.empty or not required.issubset(frame.columns):
                raise ValueError(f"Missing prediction rows or columns for {model}.")
            if set(frame["model"]) != {model}:
                raise ValueError(f"Expected predictions for {model} only.")
            keys = set(zip(frame["scenario_id"], frame["variable"]))
            if reference is not None and keys != reference:
                raise ValueError(f"{model} has different scenario or variable keys.")
            reference = keys
    merged = pd.concat(frames, ignore_index=True)
    duplicate_count = merged.duplicated(["model", "scenario_id", "variable"]).sum()
    if duplicate_count:
        raise ValueError(f"Combined output has {duplicate_count} duplicate rows.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if expected_models is None:
        merged.to_csv(output_path, index=False)
        _merge_spend_ledgers(model_output_paths, output_path)
    else:
        records = _cohort_records(model_output_paths, expected_models)
        _write_cohort(merged, records, output_path)
    print(f"Wrote {output_path} ({len(merged):,} rows)")
    return output_path


def run_model_chunks(
    *,
    scenario_manifest: str | Path,
    output_dir: str | Path,
    country: str,
    model: str,
    program_set: str = DEFAULT_PROGRAM_SET,
    chunk_size: int = 50,
    parallel: int = 4,
    chunk_attempts: int = 1,
    include_explanations: bool = True,
    single_output: bool = False,
) -> Path:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive.")
    if parallel <= 0:
        raise ValueError("parallel must be positive.")
    if chunk_attempts <= 0:
        raise ValueError("chunk_attempts must be positive.")
    if model not in MODELS:
        valid = ", ".join(sorted(MODELS))
        raise ValueError(f"Unknown model '{model}'. Valid models: {valid}.")
    if model_requires_serial_execution(model) and parallel != 1:
        raise ValueError(
            f"{model} must run with --parallel 1. Its provider calls need the "
            "main-thread wall timeout; run Claude models separately from "
            "parallel non-Claude models."
        )

    manifest = Path(scenario_manifest)
    output_dir = Path(output_dir)
    if not manifest.exists():
        raise FileNotFoundError(f"Missing scenario manifest: {manifest}")

    scenarios = load_scenarios_from_manifest(manifest)
    scenario_count = len(scenarios)
    programs = get_programs(country, program_set)
    scenario_program_counts = expected_output_counts(
        expand_programs_for_scenario(programs, scenario) for scenario in scenarios
    )
    chunk_dir = output_dir / "chunks" / model
    chunks = chunk_scenario_ranges(
        scenario_count=scenario_count,
        chunk_size=chunk_size,
        chunk_dir=chunk_dir,
    )
    # A worker with no applicable outputs leaves no CSV to validate or merge.
    chunks = [
        chunk
        for chunk in chunks
        if any(scenario_program_counts[chunk.start : chunk.end])
    ]
    workload = _ChunkWorkload(model, scenarios, programs, single_output)
    pending = incomplete_chunks(
        chunks=chunks,
        workload=workload,
        scenario_program_counts=scenario_program_counts,
        require_explanations=include_explanations,
    )

    print(
        f"{country} {model}: {scenario_count} scenarios, "
        f"{len(chunks)} chunks, {len(pending)} pending"
    )

    if pending and parallel == 1:
        for chunk in pending:
            run_chunk_with_retries(
                country=country,
                model=model,
                program_set=program_set,
                scenario_manifest=manifest,
                scenario_count=scenario_count,
                output=chunk.path,
                start=chunk.start,
                end=chunk.end,
                include_explanations=include_explanations,
                single_output=single_output,
                scenario_program_counts=scenario_program_counts[
                    chunk.start : chunk.end
                ],
                attempts=chunk_attempts,
            )
    elif pending:
        with ThreadPoolExecutor(max_workers=parallel) as executor:
            futures = [
                executor.submit(
                    run_chunk_with_retries,
                    country=country,
                    model=model,
                    program_set=program_set,
                    scenario_manifest=manifest,
                    scenario_count=scenario_count,
                    output=chunk.path,
                    start=chunk.start,
                    end=chunk.end,
                    include_explanations=include_explanations,
                    single_output=single_output,
                    scenario_program_counts=scenario_program_counts[
                        chunk.start : chunk.end
                    ],
                    attempts=chunk_attempts,
                )
                for chunk in pending
            ]
            for future in as_completed(futures):
                future.result()

    incomplete = incomplete_chunks(
        chunks=chunks,
        workload=workload,
        scenario_program_counts=scenario_program_counts,
        require_explanations=include_explanations,
    )
    if incomplete:
        raise RuntimeError(
            f"{model} has {len(incomplete)} incomplete chunk(s); "
            f"first: {incomplete[0].path}"
        )

    output_path = output_dir / "by_model" / f"{model}.csv"
    merge_chunks(
        model=model,
        chunk_paths=[chunk.path for chunk in chunks],
        output_path=output_path,
    )
    return output_path


def run_chunked_eval(
    *,
    scenario_manifest: str | Path,
    output_dir: str | Path,
    country: str,
    models: list[str],
    program_set: str = DEFAULT_PROGRAM_SET,
    chunk_size: int = 50,
    parallel: int = 4,
    model_parallel: int = 1,
    chunk_attempts: int = 1,
    include_explanations: bool = True,
    single_output: bool = False,
) -> Path:
    if not models:
        raise ValueError("Specify at least one model to evaluate.")
    if model_parallel <= 0:
        raise ValueError("model_parallel must be positive.")
    serial_models = [
        model for model in models if model_requires_serial_execution(model)
    ]
    if serial_models and model_parallel != 1:
        raise ValueError(
            "Claude models must run with --model-parallel 1 so provider calls "
            "stay on the main thread for wall-timeout enforcement. Run these "
            f"models separately: {', '.join(serial_models)}."
        )

    def run_one_model(model: str) -> Path:
        return run_model_chunks(
            scenario_manifest=scenario_manifest,
            output_dir=output_dir,
            country=country,
            model=model,
            program_set=program_set,
            chunk_size=chunk_size,
            parallel=parallel,
            chunk_attempts=chunk_attempts,
            include_explanations=include_explanations,
            single_output=single_output,
        )

    if model_parallel == 1:
        model_outputs = [run_one_model(model) for model in models]
    else:
        output_by_model: dict[str, Path] = {}
        with ThreadPoolExecutor(max_workers=model_parallel) as executor:
            futures = {executor.submit(run_one_model, model): model for model in models}
            for future in as_completed(futures):
                model = futures[future]
                output_by_model[model] = future.result()
        model_outputs = [output_by_model[model] for model in models]

    # Provider groups can finish concurrently. Leave the pre-retry
    # predictions.csv and its ledger to the explicit cohort merge.
    if len(model_outputs) == 1:
        return model_outputs[0]

    cohort = sha256("\n".join(models).encode()).hexdigest()
    return merge_model_outputs(
        model_output_paths=model_outputs,
        output_path=Path(output_dir) / "cohorts" / f"{cohort}.csv",
    )
