"""Run supervisor: a per-scenario work queue with a budget governor.

Replaces the fixed-range worker pattern that made the 2026-07 open-weight
runs painful: a slow scenario can no longer hold a 25-scenario range
hostage, crashed workers cost one scenario's progress instead of a range,
spend is projected from live per-scenario costs and the run stops cleanly
at a budget threshold instead of dying in a 402 storm, and a heartbeat
state file makes progress externally visible while worker stdout sits in
block buffers.

Each work item is ONE scenario, executed in its own subprocess through the
existing sync CLI path — reusing the disk cache, repair rounds, and the
SIGALRM wall timeout (which only functions on a process's main thread).
Results land as one CSV per scenario under ``<run_dir>/scenarios/`` and are
combined into ``<run_dir>/predictions.csv`` at the end; rerunning the same
command skips completed scenarios. A partially-complete scenario is sent
again. Each of its requests is answered from the response cache when LiteLLM
stored a matching answer and that entry is still there; every other request
falls through to the provider path, where it can still fail before anything
is sent. That covers a request that failed before LiteLLM stored anything, an
entry the disk cache failed to write or has since evicted, and a ``gemini/``
tool request answered before
``eval_no_tools._litellm_call_kwargs`` pinned its cache key (LiteLLM stored
those answers under a key no rebuilt request looks up).

For a single-country run (every supervised run in practice), PolicyEngine
provenance (the ``policyengine_bundles`` block of every scenario sidecar) is
computed once, in a fresh interpreter, into
``<run_dir>/policyengine_provenance.json`` and handed to workers through
``POLICYBENCH_POLICYENGINE_PROVENANCE``. Computing it reads package metadata
and policyengine.py's bundled release manifest and imports no PolicyEngine
module (about 0.15 CPU-seconds). Before PR #186 it imported policyengine
whenever a country's installed model package was the exact version
policyengine.py pins; under policyengine.py 4.16.1 with
``POLICYENGINE_SKIP_COUNTRY_IMPORTS`` unset, that built the US and UK
tax-benefit systems: about 1 GB of peak RSS and 11-14 CPU-seconds per process
when measured on 2026-09-28. The file now mainly makes every worker record the
bundles the supervisor checks. Without the file (a mixed-country run, or a
failed write), workers and the supervisor compute provenance themselves, as
before.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from policybench.config import MODELS, get_programs
from policybench.model_cards import (
    PROMPT_CONTRACT_VERSION,
    answer_contract_for,
    card_for,
    completion_budget_ceiling_for,
    explanation_chunk_size_for,
    openrouter_routing_for,
)
from policybench.policyengine_runtime import (
    POLICYENGINE_PROVENANCE_ENV,
    POLICYENGINE_PROVENANCE_FILENAME,
    POLICYENGINE_PROVENANCE_NOT_REUSED,
)
from policybench.saved_csv import read_csv
from policybench.spend_ledger import (
    SPEND_LEDGER_SUFFIX,
    count_budget_escalations,
    read_spend_ledger,
)

HEARTBEAT_FILENAME = "run_state.json"
SCENARIO_DIR = "scenarios"
DEFAULT_MAX_WORKERS = 4
MIN_WORKERS = 1
# Above this timeout share in the sliding window, concurrency steps down. A
# scenario counts as timed out when its worker log shows a provider request
# timeout (eval_no_tools.log_shows_request_timeout).
TIMEOUT_RATE_BACKOFF_THRESHOLD = 0.3
ADAPTIVE_WINDOW = 8
# Dispatching stops once projected spend for in-flight + queued work would
# cross this share of the budget.
BUDGET_STOP_FRACTION = 0.9
TREATMENT_FINGERPRINT_VERSION = 3
PROVENANCE_WRITER_TIMEOUT_SECONDS = 3600
# Writes the run's PolicyEngine provenance file. It runs in a fresh
# interpreter, as each worker did, so a single-country run records what a
# worker computing the bundles itself would, and the supervisor needs no
# policyengine import of its own when the handoff succeeds.
PROVENANCE_WRITER = (
    "import sys\n"
    "from policybench.policyengine_runtime import write_policyengine_provenance\n"
    "sys.exit(0 if write_policyengine_provenance(sys.argv[1], sys.argv[2:]) else 3)\n"
)


def parse_budget_usd(value: str) -> float:
    """Parse the supervisor's optional spend cap."""
    import argparse

    amount = float(value)
    if not math.isfinite(amount) or amount <= 0:
        raise argparse.ArgumentTypeError("budget must be finite and positive")
    return amount


@dataclass
class ScenarioResult:
    scenario_id: str
    index: int
    ok: bool
    cost_usd: float = 0.0
    rows: int = 0
    missing_predictions: int = 0
    timed_out: bool = False
    seconds: float = 0.0
    policyengine_provenance_recomputed: bool = False


@dataclass
class RunState:
    model: str
    total: int
    completed: list[str] = field(default_factory=list)
    failed: dict[str, int] = field(default_factory=dict)
    spent_usd: float = 0.0
    budget_usd: float | None = None
    workers: int = DEFAULT_MAX_WORKERS
    stopped_reason: str | None = None
    started_at: float = 0.0
    updated_at: float = 0.0
    budget_escalation_count: int = 0
    policyengine_provenance_recomputed: int = 0

    def projected_total_usd(self) -> float | None:
        if not self.completed:
            return None
        per = self.spent_usd / len(self.completed)
        return per * self.total


class Supervisor:
    def __init__(
        self,
        model: str,
        manifest: Path,
        run_dir: Path,
        budget_usd: float | None = None,
        max_workers: int = DEFAULT_MAX_WORKERS,
        max_rounds: int = 4,
        python: str | None = None,
        env: dict | None = None,
        program_set: str | None = None,
    ):
        self.model = model
        # None keeps the configured default set, so existing runs' workload
        # fingerprints and worker commands are unchanged.
        self.program_set = program_set
        self.litellm_id = MODELS.get(model, model)
        from policybench.eval_no_tools import _reject_sensitivity_knobs_for_responses

        _reject_sensitivity_knobs_for_responses(
            self.litellm_id, env={**os.environ, **(env or {})}
        )
        self.manifest = Path(manifest)
        self.run_dir = Path(run_dir)
        self.budget_usd = budget_usd
        self.max_workers = max_workers
        self.max_rounds = max_rounds
        self.python = python or sys.executable
        self.env = {**os.environ, **(env or {})}
        # Only a provenance file this supervisor wrote may reach its workers.
        self.env.pop(POLICYENGINE_PROVENANCE_ENV, None)
        from policybench.eval_no_tools import (
            expected_output_counts,
            resolve_reasoning_effort_override,
        )

        # Resolved once, from the environment every worker receives: the run
        # fingerprint records this value and the workers send it.
        self.reasoning_effort_override = resolve_reasoning_effort_override(self.env)
        self.scenarios = self._load_scenarios()
        self.scenario_ids = [scenario.id for scenario in self.scenarios]
        # Keep the full manifest for fingerprints and worker offsets. Only
        # scenarios with outputs contribute to progress and projected spend.
        counts = expected_output_counts(
            self._expected_outputs_for_scenario(i) for i in range(len(self.scenarios))
        )
        self._applicable_indices = [i for i, count in enumerate(counts) if count]
        self.initial_request_variables = self._expected_outputs_for_scenario(0)
        self.treatment_fingerprint = self._treatment_fingerprint()
        self.workload = self._workload()
        self.state = RunState(
            model=model,
            total=len(self._applicable_indices),
            budget_usd=budget_usd,
            workers=min(max_workers, DEFAULT_MAX_WORKERS),
        )
        self._recent: list[ScenarioResult] = []
        self.projection_warning: str | None = None
        self._credits_baseline: float | None = None
        self._credits_stale = False
        self._credits_incomplete = False
        self._credits_dispatched = False
        self._credits_failures = 0
        self._credits_spent = 0.0
        self._credits_spent_offset = 0.0
        self._credits_checked_at = float("-inf")
        # Bundles read back from this run's provenance file; set together with
        # self.env[POLICYENGINE_PROVENANCE_ENV] by _write_policyengine_provenance.
        self._policyengine_bundles: dict | None = None

    # -- setup -------------------------------------------------------------

    def _load_scenarios(self):
        from policybench.scenarios import load_scenarios_from_manifest

        scenarios = load_scenarios_from_manifest(self.manifest)
        if not scenarios:
            raise ValueError("Scenario manifest must contain at least one scenario.")
        return scenarios

    def _programs_for(self, index: int) -> list[str]:
        """The output set the worker CLI requests for one scenario's country."""
        return self._programs_for_country(self.scenarios[index].country)

    def _programs_for_country(self, country: str) -> list[str]:
        if self.program_set is None:
            return get_programs(country)
        return get_programs(country, self.program_set)

    @staticmethod
    def _joined_sha256(values: list[str]) -> str:
        return hashlib.sha256("\n".join(values).encode("utf-8")).hexdigest()

    def _workload(self) -> dict:
        return {
            "manifest_sha256": hashlib.sha256(self.manifest.read_bytes()).hexdigest(),
            "scenario_ids_sha256": self._joined_sha256(self.scenario_ids),
            "output_set_sha256": self._joined_sha256(
                sorted(
                    {
                        program
                        for scenario in self.scenarios
                        for program in self._programs_for_country(scenario.country)
                    }
                )
            ),
            "prompt_contract_version": PROMPT_CONTRACT_VERSION,
        }

    def scenario_csv(self, index: int) -> Path:
        return self.run_dir / SCENARIO_DIR / f"scenario_{index:03d}.csv"

    def _expected_outputs_for_scenario(self, index: int) -> list[str]:
        from policybench.spec import expand_programs_for_scenario

        return expand_programs_for_scenario(
            self._programs_for(index), self.scenarios[index]
        )

    def _scenario_complete(self, index: int) -> bool:
        from policybench.eval_no_tools import (
            NO_TOOLS_CALL_PROVENANCE_COLUMNS,
            NO_TOOLS_RESULT_COLUMNS,
            is_infrastructure_error_text,
        )

        path = self.scenario_csv(index)
        if not path.exists():
            return False

        metadata_path = Path(f"{path}.meta.json")
        if not metadata_path.exists():
            self._raise_stale_scenario_output(
                path,
                f"missing required {metadata_path.name}",
                extra_path=metadata_path,
            )

        try:
            frame = read_csv(path)
        except Exception as error:
            self._raise_stale_scenario_output(path, f"could not read CSV: {error}")

        # A scenario finished before the call-provenance columns existed is
        # still complete: its rows predate them and leave them empty. A file
        # with only some of them was not written by any harness version.
        provenance = set(NO_TOOLS_CALL_PROVENANCE_COLUMNS)
        missing_columns = sorted(
            set(NO_TOOLS_RESULT_COLUMNS) - provenance - set(frame.columns)
        )
        present_provenance = provenance & set(frame.columns)
        if present_provenance and present_provenance != provenance:
            missing_columns += sorted(provenance - present_provenance)
        if missing_columns:
            self._raise_stale_scenario_output(
                path,
                f"missing columns {missing_columns}",
            )

        expected_scenario_id = self.scenario_ids[index]
        actual_scenario_ids = frame["scenario_id"].tolist()
        if not actual_scenario_ids or any(
            scenario_id != expected_scenario_id for scenario_id in actual_scenario_ids
        ):
            self._raise_stale_scenario_output(
                path,
                f"scenario_id rows do not exactly equal {expected_scenario_id!r}",
            )

        actual_models = frame["model"].tolist()
        if not actual_models or any(model != self.model for model in actual_models):
            self._raise_stale_scenario_output(
                path,
                f"model rows do not exactly equal {self.model!r}",
                extra_path=metadata_path,
            )

        expected_outputs = self._expected_outputs_for_scenario(index)
        actual_outputs = frame["variable"].tolist()
        if len(actual_outputs) != len(expected_outputs) or set(actual_outputs) != set(
            expected_outputs
        ):
            missing = sorted(set(expected_outputs) - set(actual_outputs))
            unexpected = sorted(set(actual_outputs) - set(expected_outputs))
            self._raise_stale_scenario_output(
                path,
                "output rows differ from the current workload "
                f"(missing={missing}, unexpected={unexpected})",
            )

        try:
            metadata = json.loads(metadata_path.read_text())
        except (OSError, json.JSONDecodeError) as error:
            self._raise_stale_scenario_output(
                path,
                f"could not read {metadata_path.name}: {error}",
                extra_path=metadata_path,
            )
        if not isinstance(metadata, dict):
            self._raise_stale_scenario_output(
                path,
                f"{metadata_path.name} must contain a JSON object",
                extra_path=metadata_path,
            )

        expected_metadata = self._expected_scenario_metadata(index)
        for field_name, expected in expected_metadata.items():
            stored = metadata.get(field_name)
            if stored != expected:
                self._raise_stale_scenario_output(
                    path,
                    f"{metadata_path.name} field {field_name!r} differs "
                    f"(stored={stored!r}, requested={expected!r})",
                    extra_path=metadata_path,
                )
        errors = frame["error"].fillna("").astype(str)
        return not errors.map(is_infrastructure_error_text).any()

    def _expected_scenario_metadata(self, index: int) -> dict:
        from policybench.eval_no_tools import _build_resume_metadata

        # Match the eval-no-tools CLI defaults used by _spawn, including
        # its sliced scenario list and the environment of the subprocess.
        # PolicyEngine provenance comes from the copy read back when the run's
        # provenance file was written, so a worker sidecar that departs from
        # it (or a file changed afterwards) is caught here.
        return _build_resume_metadata(
            task="eval_no_tools_batch",
            scenarios=[self.scenarios[index]],
            models={self.model: self.litellm_id},
            programs=self._programs_for(index),
            run_id=None,
            include_explanations=True,
            env=self.env,
            policyengine_bundles=self._policyengine_bundles,
        )

    def _raise_stale_scenario_output(
        self,
        path: Path,
        reason: str,
        *,
        extra_path: Path | None = None,
    ) -> None:
        offending = [path]
        if extra_path is not None:
            offending.append(extra_path)
        raise ValueError(
            "Cannot resume: stale scenario output files "
            f"{', '.join(str(item) for item in offending)}: {reason}. "
            "Use a fresh run directory."
        )

    def pending_indices(self) -> list[int]:
        return [i for i in self._applicable_indices if not self._scenario_complete(i)]

    def _treatment_fingerprint(self) -> dict:
        from policybench.eval_no_tools import (
            _first_request_variables,
            _initial_completion_budget_tokens,
            _max_repair_rounds,
            _request_timeout_seconds,
            _thinking_for,
        )

        answer_contract = answer_contract_for(
            self.litellm_id,
            contract_override=self.env.get("POLICYBENCH_CONTRACT_OVERRIDE"),
        )
        first_request_variables = _first_request_variables(
            self.litellm_id,
            self.initial_request_variables,
            include_explanations=True,
            chunk_override=self.env.get("POLICYBENCH_CHUNK_OVERRIDE"),
        )
        fingerprint = {
            "fingerprint_version": TREATMENT_FINGERPRINT_VERSION,
            "model_id": self.litellm_id,
            "answer_contract": answer_contract,
            "tool_choice_mode": (
                None
                if answer_contract != "tool"
                else (
                    "auto"
                    if self.env.get("POLICYBENCH_TOOL_CHOICE") == "auto"
                    else "forced"
                )
            ),
            "chunk_size": explanation_chunk_size_for(
                self.litellm_id,
                chunk_override=self.env.get("POLICYBENCH_CHUNK_OVERRIDE"),
            ),
            "prompt_contract_version": PROMPT_CONTRACT_VERSION,
            "completion_budget_ceiling": completion_budget_ceiling_for(self.litellm_id),
            "initial_completion_budget_tokens": _initial_completion_budget_tokens(
                self.litellm_id,
                first_request_variables,
            ),
            "thinking": _thinking_for(self.litellm_id, self.reasoning_effort_override),
            "request_timeout_seconds": _request_timeout_seconds(
                self.litellm_id,
                env=self.env,
            ),
            "max_repair_rounds": _max_repair_rounds(self.env),
        }
        # OpenRouter routing (``openrouter_routing_for``) joins only a routed
        # model's fingerprint: every other fingerprint, and so every run state
        # written before routing existed, is unchanged.
        routing = openrouter_routing_for(self.litellm_id)
        if routing is not None:
            fingerprint["openrouter_provider"] = routing
        return fingerprint

    def _validate_resume(self) -> dict | None:
        state_path = self.run_dir / HEARTBEAT_FILENAME
        scenario_dir = self.run_dir / SCENARIO_DIR
        scenario_artifacts = {
            path
            for pattern in (
                "scenario_*.csv",
                "scenario_*.csv.failed",
                f"*{SPEND_LEDGER_SUFFIX}",
                "*.meta.json",
            )
            for path in scenario_dir.glob(pattern)
        }
        if not state_path.exists():
            if scenario_artifacts:
                raise ValueError(
                    f"Cannot resume run at {self.run_dir}: existing scenario outputs "
                    f"are missing {HEARTBEAT_FILENAME}. Use a fresh run directory."
                )
            return None

        try:
            existing = json.loads(state_path.read_text())
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(
                f"Cannot resume run at {self.run_dir}: could not read "
                f"{HEARTBEAT_FILENAME}: {error}"
            ) from error
        if not isinstance(existing, dict):
            raise ValueError(
                f"Cannot resume run at {self.run_dir}: {HEARTBEAT_FILENAME} "
                "must contain a JSON object."
            )
        if existing.get("model") != self.model:
            raise ValueError(
                "Cannot resume: run state field 'model' differs "
                f"(stored={existing.get('model')!r}, requested={self.model!r})."
            )

        stored_workload = existing.get("workload")
        if not isinstance(stored_workload, dict):
            raise ValueError(
                "Cannot resume: run state field 'workload' is missing. "
                "Use a fresh run directory."
            )
        missing_workload_fields = sorted(set(self.workload) - set(stored_workload))
        if missing_workload_fields:
            raise ValueError(
                "Cannot resume: stored workload is missing fields: "
                f"{', '.join(missing_workload_fields)}. Use a fresh run directory."
            )
        for field_name, requested in self.workload.items():
            stored = stored_workload.get(field_name)
            if stored != requested:
                raise ValueError(
                    "Cannot resume: workload field "
                    f"'{field_name}' differs "
                    f"(stored={stored!r}, requested={requested!r}). "
                    "Use a fresh run directory."
                )

        expected_artifacts = {
            Path(f"{self.scenario_csv(index)}{suffix}")
            for index in range(len(self.scenario_ids))
            for suffix in ("", ".failed", SPEND_LEDGER_SUFFIX, ".meta.json")
        }
        unexpected_artifacts = sorted(scenario_artifacts - expected_artifacts)
        if unexpected_artifacts:
            raise ValueError(
                "Cannot resume: stale scenario output files "
                f"{', '.join(str(path) for path in unexpected_artifacts)} are outside "
                "the current workload. Use a fresh run directory."
            )

        stored_fingerprint = existing.get("treatment_fingerprint")
        if not isinstance(stored_fingerprint, dict):
            raise ValueError(
                "Cannot resume: run state field 'treatment_fingerprint' is missing. "
                "Use a fresh run directory."
            )
        # Routing is in a fingerprint only when it is set, so the field-by-field
        # checks below would let a routed run resume with routing removed.
        stored_routing = stored_fingerprint.get("openrouter_provider")
        requested_routing = self.treatment_fingerprint.get("openrouter_provider")
        if stored_routing != requested_routing:
            raise ValueError(
                "Cannot resume: treatment fingerprint field 'openrouter_provider' "
                f"differs (stored={stored_routing!r}, "
                f"requested={requested_routing!r}). Use a fresh run directory."
            )
        missing_fields = sorted(
            set(self.treatment_fingerprint) - set(stored_fingerprint)
        )
        if missing_fields:
            raise ValueError(
                "Cannot resume: stored treatment fingerprint is missing fields "
                f"required by fingerprint v{TREATMENT_FINGERPRINT_VERSION}: "
                f"{', '.join(missing_fields)}. Use a fresh run directory."
            )
        for field_name, requested in self.treatment_fingerprint.items():
            stored = stored_fingerprint.get(field_name)
            if stored != requested:
                raise ValueError(
                    "Cannot resume: treatment fingerprint field "
                    f"'{field_name}' differs "
                    f"(stored={stored!r}, requested={requested!r}). "
                    "Use a fresh run directory."
                )
        return existing

    # -- budget ------------------------------------------------------------

    # Cache-replayed responses carry their ORIGINAL recorded cost, so the
    # disk sum double-counts money spent in earlier runs (observed on the
    # supervisor's first production outing: $7.74 "spent" in a minute of
    # free replays). When an OpenRouter key is present, the /credits delta
    # from run start is the authoritative meter; the disk sum is the
    # fallback for providers without a balance endpoint. Never use the
    # OpenRouter account meter for a model served by another provider merely
    # because that credential also happens to be present in the environment.
    CREDITS_POLL_SECONDS = 20.0
    MAX_CREDITS_FAILURES = 3

    def _credits_usage(self) -> float | None:
        if not self.litellm_id.startswith("openrouter/"):
            return None
        key = self.env.get("OPENROUTER_API_KEY")
        if not key:
            return None
        request = urllib.request.Request(
            "https://openrouter.ai/api/v1/credits",
            headers={"Authorization": f"Bearer {key}"},
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            data = json.load(response)["data"]
        return float(data["total_usage"])

    def _refresh_credits(self) -> None:
        self._read_credits()
        if self._credits_stale:
            self._credits_failures += 1
        else:
            self._credits_failures = 0

    def _read_credits(self) -> None:
        self._credits_checked_at = time.monotonic()
        try:
            usage = self._credits_usage()
        except Exception:
            # A failed first reading must not silently select the disk meter.
            self._credits_stale = True
            return
        if usage is None:
            # No account meter configured, or a missing reading mid-run.
            if self._credits_baseline is not None:
                self._credits_stale = True
            return
        if not math.isfinite(usage) or usage < 0:
            self._credits_stale = True
            return
        if self._credits_baseline is None:
            self._credits_baseline = usage
        self._credits_spent = max(0.0, usage - self._credits_baseline)
        self._credits_stale = False

    @property
    def spent_usd_stale(self) -> bool:
        return self._credits_stale or self._credits_incomplete

    def _spent(self) -> float:
        if self._credits_baseline is None and not self._credits_stale:
            return self._spent_from_disk()
        if time.monotonic() - self._credits_checked_at >= self.CREDITS_POLL_SECONDS:
            self._refresh_credits()
        return self._credits_spent_offset + self._credits_spent

    def _spent_from_disk(self) -> float:
        total = 0.0
        scen_dir = self.run_dir / SCENARIO_DIR
        if not scen_dir.exists():
            return 0.0

        ledger_backed_csvs: set[Path] = set()
        expected_csvs = [self.scenario_csv(index) for index in self._applicable_indices]
        for csv_path in expected_csvs:
            path = Path(f"{csv_path}{SPEND_LEDGER_SUFFIX}")
            records = read_spend_ledger(path)
            if not records:
                continue
            ledger_total = 0.0
            has_ledger_cost = False
            for record in records:
                cost = record.get("total_cost_usd")
                if cost is None:
                    continue
                try:
                    parsed_cost = float(cost)
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(parsed_cost):
                    continue
                ledger_total += parsed_cost
                has_ledger_cost = True
            if has_ledger_cost:
                ledger_backed_csvs.add(csv_path)
                total += ledger_total

        for path in expected_csvs:
            if path in ledger_backed_csvs:
                continue
            if not path.exists():
                path = path.with_suffix(".csv.failed")
            try:
                frame = read_csv(path)
            except Exception:
                continue
            col = frame.get("total_cost_usd")
            if col is not None:
                total += float(col.fillna(0).sum())
        return total

    def budget_allows_dispatch(self) -> bool:
        if self.state.stopped_reason:
            return False
        if self._credits_baseline is not None or self._credits_stale:
            was_stale = self._credits_stale
            self.state.spent_usd = self._spent()
            if was_stale != self._credits_stale:
                self.write_heartbeat()
        if self.budget_usd is None:
            return True
        if self._credits_stale:
            if self._credits_failures >= self.MAX_CREDITS_FAILURES:
                self.state.stopped_reason = (
                    "stale spend: verify account usage before resuming"
                )
            return False
        if self.state.spent_usd >= self.budget_usd * BUDGET_STOP_FRACTION:
            self.state.stopped_reason = (
                f"budget: spent ${self.state.spent_usd:.2f} of "
                f"${self.budget_usd:.2f} (stop at "
                f"{BUDGET_STOP_FRACTION:.0%})"
            )
            return False
        projected = self.state.projected_total_usd()
        card = card_for(self.litellm_id)
        if projected is None and card and card.expected_cost_per_scenario_usd:
            projected = card.expected_cost_per_scenario_usd * self.state.total
        if projected is not None and projected > self.budget_usd:
            # Keep dispatching, but surface the projection immediately.
            # Partial coverage is not wasted: a later run of the same
            # treatment with the same cache directory can reuse matching
            # entries for the requests it rebuilds. That holds per request,
            # not per scenario. The later run need not rebuild the same
            # requests: an answer that missed the cache can differ from the
            # first run's, and so change the repair targets and budget
            # escalations that follow. A request with no matching entry falls
            # through to the provider path (the module docstring says more).
            self.projection_warning = (
                f"projected ${projected:.2f} exceeds budget ${self.budget_usd:.2f}"
            )
        return True

    # -- adaptive concurrency ----------------------------------------------

    def _record(self, result: ScenarioResult) -> None:
        self._recent.append(result)
        window = self._recent[-ADAPTIVE_WINDOW:]
        timeout_rate = sum(1 for r in window if r.timed_out) / len(window)
        if timeout_rate > TIMEOUT_RATE_BACKOFF_THRESHOLD:
            self.state.workers = max(MIN_WORKERS, self.state.workers - 1)
        elif (
            len(window) == ADAPTIVE_WINDOW
            and timeout_rate == 0
            and self.state.workers < self.max_workers
        ):
            self.state.workers += 1

    # -- heartbeat ----------------------------------------------------------

    def _budget_escalation_count_from_disk(self) -> int:
        scenario_dir = self.run_dir / SCENARIO_DIR
        if not scenario_dir.exists():
            return 0
        return sum(
            count_budget_escalations(
                read_spend_ledger(f"{self.scenario_csv(index)}{SPEND_LEDGER_SUFFIX}")
            )
            for index in self._applicable_indices
        )

    def write_heartbeat(self) -> None:
        self.state.updated_at = time.time()
        self.state.budget_escalation_count = self._budget_escalation_count_from_disk()
        # A restart loses the current baseline. Persist the gap while stale,
        # even if an interruption prevents the final heartbeat. A successful
        # poll on the original baseline can still clear this temporary gap.
        stale_after_dispatch = self._credits_dispatched and self._credits_stale
        payload = {
            "model": self.state.model,
            "total": self.state.total,
            "completed": len(self.state.completed),
            "failed_counts": self.state.failed,
            "spent_usd": round(self.state.spent_usd, 4),
            "spent_usd_stale": self.spent_usd_stale,
            "spent_usd_incomplete": self._credits_incomplete or stale_after_dispatch,
            "budget_usd": self.state.budget_usd,
            "projected_total_usd": self.state.projected_total_usd(),
            "workers": self.state.workers,
            "stopped_reason": self.state.stopped_reason,
            "projection_warning": self.projection_warning,
            "budget_escalation_count": self.state.budget_escalation_count,
            "policyengine_provenance": self.env.get(POLICYENGINE_PROVENANCE_ENV),
            "policyengine_provenance_recomputed": (
                self.state.policyengine_provenance_recomputed
            ),
            "workload": self.workload,
            "treatment_fingerprint": self.treatment_fingerprint,
            "started_at": self.state.started_at,
            "updated_at": self.state.updated_at,
        }
        self.run_dir.mkdir(parents=True, exist_ok=True)
        path = self.run_dir / HEARTBEAT_FILENAME
        path.write_text(json.dumps(payload, indent=2))

    # -- workers -------------------------------------------------------------

    def _spawn(self, index: int) -> subprocess.Popen:
        out = self.scenario_csv(index)
        out.parent.mkdir(parents=True, exist_ok=True)
        log = out.with_suffix(".log")
        cmd = [
            self.python,
            "-m",
            "policybench.cli",
            "eval-no-tools",
            "--country",
            self.scenarios[index].country,
            "--model",
            self.model,
            "--scenario-manifest",
            str(self.manifest),
            "-n",
            str(len(self.scenario_ids)),
            "--scenario-start",
            str(index),
            "--scenario-end",
            str(index + 1),
            "-o",
            str(out),
        ]
        if self.program_set is not None:
            cmd.extend(["--program-set", self.program_set])
        return subprocess.Popen(
            cmd,
            stdout=open(log, "w"),
            stderr=subprocess.STDOUT,
            env=self.env,
        )

    def _collect(self, index: int, started: float) -> ScenarioResult:
        from policybench.eval_no_tools import log_shows_request_timeout

        scenario_id = self.scenario_ids[index]
        path = self.scenario_csv(index)
        # Read the log before looking for the CSV: a worker whose request
        # timed out deletes its scenario CSV before re-raising, so the
        # timeouts that fail a scenario leave no CSV behind.
        log = path.with_suffix(".log")
        log_text = log.read_text(errors="ignore") if log.exists() else ""
        timed_out = log_shows_request_timeout(log_text)
        if not path.exists():
            return ScenarioResult(
                scenario_id,
                index,
                ok=False,
                timed_out=timed_out,
                seconds=time.time() - started,
            )
        try:
            frame = read_csv(path)
        except Exception:
            return ScenarioResult(
                scenario_id,
                index,
                ok=False,
                timed_out=timed_out,
                seconds=time.time() - started,
            )
        cost = float(
            frame.get("total_cost_usd", pd.Series(dtype=float)).fillna(0).sum()
        )
        missing = int(frame["prediction"].isna().sum()) if "prediction" in frame else 0
        provenance_recomputed = POLICYENGINE_PROVENANCE_NOT_REUSED in log_text
        return ScenarioResult(
            scenario_id,
            index,
            ok=len(frame) > 0,
            cost_usd=cost,
            rows=len(frame),
            missing_predictions=missing,
            timed_out=timed_out,
            seconds=time.time() - started,
            policyengine_provenance_recomputed=provenance_recomputed,
        )

    # -- main loop -----------------------------------------------------------

    def _compute_policyengine_provenance(
        self, path: Path, countries: list[str], env: dict
    ) -> bool:
        """Write the provenance file from a fresh worker interpreter."""
        try:
            result = subprocess.run(
                [self.python, "-c", PROVENANCE_WRITER, str(path), *countries],
                env=env,
                timeout=PROVENANCE_WRITER_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            return False
        return result.returncode == 0

    def _write_policyengine_provenance(self) -> None:
        """Compute PolicyEngine provenance once and point workers at it.

        On any failure, workers compute provenance themselves and the
        supervisor's expectation does too, as before the file existed.
        """
        from policybench.eval_no_tools import _scenario_countries

        path = (self.run_dir / POLICYENGINE_PROVENANCE_FILENAME).resolve()
        self.env.pop(POLICYENGINE_PROVENANCE_ENV, None)
        self._policyengine_bundles = None
        # A file left by an earlier supervisor must not outlive a failed write.
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
        countries = sorted(_scenario_countries(self.scenarios))
        # The handoff covers single-country runs only. It was built while the
        # US bundle still depended on whether the process had already tried to
        # import policyengine, so a file covering several countries could
        # differ from what each worker computed alone. That dependence is gone,
        # and mixed-country workers computing their own bundles is now cheap.
        if len(countries) != 1:
            return
        if not self._compute_policyengine_provenance(path, countries, dict(self.env)):
            return
        try:
            bundles = json.loads(path.read_text(encoding="utf-8"))[
                "policyengine_bundles"
            ]
        except (OSError, ValueError, KeyError, TypeError):
            return
        if not isinstance(bundles, dict) or not set(countries) <= set(bundles):
            return
        self._policyengine_bundles = bundles
        self.env[POLICYENGINE_PROVENANCE_ENV] = str(path)

    def run(self, poll_seconds: float = 2.0, *, overwrite: bool = False) -> RunState:
        existing_state = self._validate_resume()
        if existing_state and existing_state.get("spent_usd_incomplete"):
            if self.budget_usd is not None:
                raise ValueError(
                    "Cannot resume with a budget because prior spend is incomplete. "
                    "Check account usage before starting a new run."
                )
            self._credits_incomplete = True
        aggregate = self.run_dir / "predictions.csv"
        keep_existing = aggregate.exists() and not overwrite
        if keep_existing and (existing_state is None or self.pending_indices()):
            raise ValueError(
                f"Refusing to overwrite {aggregate}. To resume a partial run, "
                "move the aggregate aside and keep the scenario files and ledgers. "
                "Otherwise use a fresh run directory."
            )
        self._write_policyengine_provenance()
        self.state.completed = [
            self.scenario_ids[index]
            for index in self._applicable_indices
            if self._scenario_complete(index)
        ]
        # Validate saved worker outputs before contacting the account meter.
        self._refresh_credits()
        if existing_state is not None and (
            self._credits_baseline is not None or self._credits_stale
        ):
            prior_spend = existing_state.get("spent_usd")
            if isinstance(prior_spend, (int, float)) and prior_spend > 0:
                self._credits_spent_offset = float(prior_spend)
        existing_started_at = (
            existing_state.get("started_at") if existing_state is not None else None
        )
        self.state.started_at = (
            float(existing_started_at)
            if isinstance(existing_started_at, (int, float)) and existing_started_at > 0
            else time.time()
        )
        self.state.spent_usd = self._spent()
        self.write_heartbeat()
        queue: list[int] = []
        rounds: dict[int, int] = {}
        for round_no in range(self.max_rounds):
            pending = self.pending_indices()
            if not pending:
                break
            queue = list(pending)
            in_flight: dict[int, tuple[subprocess.Popen, float]] = {}
            validation_error = None
            while queue or in_flight:
                while (
                    queue
                    and len(in_flight) < self.state.workers
                    and self.budget_allows_dispatch()
                ):
                    if not self._credits_dispatched:
                        self._credits_dispatched = True
                        if self._credits_stale:
                            # No later reading can recover a missing baseline.
                            if self._credits_baseline is None:
                                self._credits_incomplete = True
                            self.write_heartbeat()
                    index = queue.pop(0)
                    rounds[index] = rounds.get(index, 0) + 1
                    in_flight[index] = (self._spawn(index), time.time())
                if not in_flight and self.state.stopped_reason:
                    break
                time.sleep(poll_seconds)
                for index in list(in_flight):
                    proc, started = in_flight[index]
                    returncode = proc.poll()
                    if returncode is None:
                        continue
                    del in_flight[index]
                    result = self._collect(index, started)
                    if returncode != 0:
                        # Keep the latest CSV for a best-effort cost estimate.
                        # Never resume a failed worker's rows.
                        path = self.scenario_csv(index)
                        if path.exists():
                            path.replace(path.with_suffix(".csv.failed"))
                        result.ok = False
                    elif result.ok:
                        try:
                            result.ok = self._scenario_complete(index)
                        except ValueError as exc:
                            # Stop dispatch and reap every sibling before raising.
                            result.ok = False
                            if validation_error is None:
                                validation_error = exc
                                if not self.state.stopped_reason:
                                    self.state.stopped_reason = "invalid worker output"
                    self._record(result)
                    if result.policyengine_provenance_recomputed:
                        self.state.policyengine_provenance_recomputed += 1
                    if result.ok:
                        self.state.completed.append(result.scenario_id)
                    else:
                        self.state.failed[result.scenario_id] = rounds[index]
                    self.state.spent_usd = self._spent()
                    self.write_heartbeat()
            if validation_error is not None:
                raise validation_error
            if self.state.stopped_reason:
                break
        self.state.spent_usd = self._spent()
        remaining = self.pending_indices()
        if remaining and not self.state.stopped_reason:
            self.state.stopped_reason = (
                f"{len(remaining)} scenarios incomplete after {self.max_rounds} rounds"
            )
        self.write_heartbeat()
        # Leave incomplete runs resumable without replacing an aggregate.
        if not remaining and not keep_existing:
            self.combine(overwrite=overwrite)
        return self.state

    # -- output ---------------------------------------------------------------

    def combine(self, *, overwrite: bool = False) -> Path | None:
        scen_dir = self.run_dir / SCENARIO_DIR
        if not scen_dir.exists():
            return None
        frames = []
        for index in self._applicable_indices:
            if self._scenario_complete(index):
                frames.append(read_csv(self.scenario_csv(index)))
        if not frames:
            return None
        combined = pd.concat(frames, ignore_index=True)
        out = self.run_dir / "predictions.csv"
        try:
            combined.to_csv(out, index=False, mode="w" if overwrite else "x")
        except FileExistsError:
            raise ValueError(f"Refusing to overwrite {out}.") from None
        return out
