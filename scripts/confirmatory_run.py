"""The confirmatory calculator-interface and web-search stages.

Usage:
    python scripts/confirmatory_run.py run DESIGN [--workers N] [--dry-run]
    python scripts/confirmatory_run.py resume DESIGN MODEL [--note TEXT]

Runs the frozen pre-registration's "Run procedure" and writes its "Run
records", which the confirmatory report checks before it scores anything.
DESIGN is the JSON file written at the freeze, the file the report reads.
Its required ``kind`` selects the registered calculator or web stage. The
calculator stage keeps the six models and their original arm labels. The web
stage compares ``web`` and ``web+pe3`` on Luna, Flash-Lite and Sonnet, after
the hashed calculator design's stage has closed. Its frozen inputs and scoring
metadata agree with that design, and its prior spend includes both earlier
stages. Both web profiles prohibit benchmark searches, as in development.

- **Lanes.** Each model has two lanes. Households alternate between them in
  draw order, the first drawn to lane 1. A lane runs one household's arms one
  after another, in the order drawn for that household and model (the stream
  ``order/<model>`` for calculator, ``order/web/<model>`` for web), then its
  reruns in passes (second attempts before
  third, each pass in the household's order), and only then decides its next
  household. A stage's models run at once: six calculator models or three web models.
- **One engine pool per model**, started once, with no features of its own.
  Each call carries its arm's features in a call frame (``tool_call_frame``),
  the message a pool started with those features would send. ``setup-start``
  and ``setup-end`` events bracket startup and pool restarts, so setup time
  can be distinguished from an idle lane.
- **Admission.** A lane admits its next household when the spend of the
  model's finished households (every attempt, replaced ones included) plus
  the reserve for each household under way, this one included, is at most
  the model's cap plus $1e-9, with the cap and reserve in force at the
  decision's time (Dated caps, below). A household is finished when its
  last attempt has ended. After one refusal every later decision is a
  refusal. A decision
  waits while an operator pause holds, and while any of the model's
  households has ended a pass whose reruns are undecided, so that whether it
  has finished is known.
- **Spend.** No conversation is stopped for spend, except at the hard
  ceiling: the overall cap in force plus $25, over the spend before the
  selected stage and every model's spend since. The web design's whole-run cap
  is $270 before 2026-12-01 and $270 plus D from then on (Dated caps, below).
  At the crossing, no attempt starts,
  the conversations under way end ``budget_stop`` at their next turn, and
  every model's run log gets a ``ceiling`` event at the crossing's time.
  The decision to admit a household and the crossing share one lock, so no
  household is decided after the crossing.
- **Dated caps (d2884).** Gemini 4 Argon's price doubles at
  2026-12-01T00:00:00Z (``DECEMBER_FROM``), and every cap, reserve and overall
  cap steps at the same instant. An admission decision before it uses the
  design's November figures and one at or after it the design's ``december``
  block, and the admission log records the pair it used. Spend crosses the
  hard ceiling when the total reaches the overall cap in force at the moment
  it is counted, plus $25. The preflight's start check uses the ceiling in
  force at its own time, so a stage that starts in December meets the
  December ceiling. The preflight refuses a design without the block, or
  with December figures off their rule (at ``DECEMBER_FROM``'s definition):
  D is $145 times Argon's November projection over the six models' November
  projection sum, unrounded. Each manifest records the December figures.
- **The attempt deadline.** A conversation still running an hour after it
  started is abandoned: its attempt gets a harness-error record
  (``AttemptDeadline``) holding the spend so far, the model's lanes stop,
  and the conversation ends ``budget_stop`` at its next turn. Its spend after
  the deadline still counts toward the ceiling, and goes to the run log as
  ``late-cost`` events.
- **Failures.** Each attempt's class follows the pre-registration's table, in
  the precedence the report's ``classify`` uses, from its record and the host
  evidence for its start and end; its action follows from its class and its
  attempt number. An operator failure pauses the model's lanes until
  ``resume``, which is accepted only if written after the pause began. A
  harness failure stops them, and so does one inconclusive error that ends
  runs in more than five of the model's households. A replaced attempt is
  saved, before its rerun, as ``households/attempts/<household>-<n>.json``.
- **Stops.** Every ``stop`` event names its cause: ``harness``,
  ``inconclusive``, ``deadline``, ``pool`` (the engine pool could not be
  started again), ``runner-error`` (an exception in the runner itself, which
  stops every model's lanes after writing what had ended), ``interrupt`` or
  ``sampler``. The ceiling's events are ``ceiling`` events of cause
  ``ceiling``.
- **The host log.** Every 30 seconds: the time, the monotonic clock, the
  load average and the kernel's memory-pressure level (None when it could not
  be read, which is no sample). At the end, the guard's and the power log's
  lines from a day before the run's start to its end. A read of those logs is
  tried five times; one that still fails during the run is a runner error,
  and at the end leaves ``host-error.txt`` in place of the excerpts. An
  attempt's class waits for its host evidence to
  be complete: a good sample more than 60 seconds after the pass's last end,
  or no good sample for more than 90 seconds. A sampler whose samples have
  failed for five minutes, or whose thread has ended, stops every model.
- **Chains and anchors.** Every line of the run logs, the admission logs and
  the host log carries ``prev``, the sha256 of the line before it. The first
  line's is a seed: for a model's logs, the sha256 of the frozen hash, the
  model and the file's name; for the host log, of its name. Every 15
  minutes, and at the end, ``anchors.jsonl`` gets a line with every log's
  line count and head and every manifest's sha256, itself chained, and the
  design's ``anchor_command`` is run on a synced, atomic copy in the
  background. The command starts with standard input from ``/dev/null`` and
  without any ``PYTHON*`` variable, so no inherited one can restore an
  interpreter option the gate refuses. It still inherits ``PATH``, ``HOME``,
  and Git's and ssh's variables, which the preflight reads with it. An
  interpreter whose user site is on (one outside a venv, for example) still
  loads that site from ``HOME`` before the helper, unless ``-I``, ``-s`` or
  ``-S`` stops it.
  Each ``anchors.<head>.push-snapshot.jsonl`` is a copy, not a record, and is
  never replaced by a later push's snapshot. Each push's result goes to
  ``anchor-pushes.jsonl``. ``confirmatory_anchor.py`` is that
  command: under an exclusive, non-blocking clone lock, it accepts only a
  snapshot extending the clone's anchors, commits it and pushes it, so the
  remote holds each anchor's time from outside the run. Retiring a worker
  does not ensure its command has ended. If an old helper or its Git child
  still holds the lock, later pushes fail as busy; a final segment left local
  is a deviation.
  Final pushes get up to three tries per set of heads, waiting a minute
  after each failed try ends before starting the next, and a stage whose
  final push never succeeds, or that ends missing a record the runner checks
  at its end (a runner-error stop, an uncleared in-flight entry, a host record
  missing, changed since the runner wrote it, or not as the report reads it,
  or a stop event it couldn't append), exits 1 and names each; an exception
  out of the run exits 1 with its traceback.

The records' format is the confirmatory report's (its module docstring). The
report recomputes every class, action, order and admission decision from the
records, with its own copy of these rules; the study's differential test runs
this runner on fakes and checks that its records pass the report.

The runner runs the treatment harness's code. It refuses to start unless its
tracked files hold their run commit's bytes (each compared with ``HEAD``'s
blob, so index flags and status settings can't hide an edit; the checkout
must be materialized without line-ending, attribute or sparse-checkout
changes), no untracked link, nested repository or file outside
``__pycache__`` that an import could load lies in its checkout, it and its
tool workers compile every module from source (bytecode writes off, and
``PYTHONPYCACHEPREFIX`` naming an empty directory, read from the
environment), its tree is clean at the design's run commit as ``git status
--porcelain`` lists it (a Git read of the checkout that fails refuses), its
``tool_pilot_argon.py``, school-meal rule and state records, ``policybench``
package and fix module are the treatment commit's (206a19bc), the machine is
on AC power with the
lid open, and the runs folder holds no
records: a run is never resumed. The launch shell must set
``LITELLM_LOCAL_MODEL_COST_MAP=True``, so LiteLLM loads its bundled cost map at
import, and may set no other ``POLICYBENCH_*`` or ``LITELLM_*`` name and no
provider base URL (``OPENAI_BASE_URL``, ``OPENAI_API_BASE``,
``ANTHROPIC_BASE_URL``, ``ANTHROPIC_API_BASE`` or ``GEMINI_API_BASE``): each
can change the treatment's requests, and the design binds none of them, and its
preflight refuses them before it builds a model profile, which imports the
extractor and LiteLLM. The launch shell's locale must encode text as UTF-8,
since the runner reads the host's guard and power logs in the locale's
encoding. A launch refuses every PYTHON name but PYTHONPYCACHEPREFIX,
PYTHONDONTWRITEBYTECODE, PYTHONSAFEPATH, PYTHONNOUSERSITE, PYTHONUTF8 and
PYTHON_DOTENV_DISABLED, and every DYLD_ name, since some change where code or
data is found, or what the dynamic loader prints. It starts with -P, imports
only from its checkout and its interpreter's standard library and
site-packages, holds no editable install, loads the engine, its core and
LiteLLM from the files their metadata names, and runs the LiteLLM version the
Gemini search patch was checked against. Before
its first write a launch takes
``stage.lock`` in the runs folder with an exclusive create and checks again,
under it, that the folder holds no records; a second launch, or a lock an
earlier launch left, refuses. The design's ``workers``, the engine
workers per model, must be an int from 1 to ``MAX_WORKERS`` (4, the
registered bound), never a boolean, and
``--workers`` must equal it. The design's ``stage`` and each folder value in
its arm sections must be one ordinary path component, by the gate's test, and
neither the eligible pool nor ``draw_order`` may repeat a household. A Gemini
web model also requires the exact LiteLLM
version checked by the treatment's search patch at preflight. During execute,
after setup-start and before the completion factory or any completion call,
the runner applies that patch so search survives beside function tools.
An interrupt (SIGINT or SIGTERM) only notes the
signal; the main loop then stops every model's lanes with cause
``interrupt`` and lets the conversations under way end. A second interrupt
exits at once until cleanup ignores signals before its final check. Signals
during any re-anchoring after that check are ignored, including a second
interrupt.
"""

from __future__ import annotations

import argparse
import codecs
import fcntl
import fnmatch
import hashlib
import importlib.machinery
import importlib.metadata
import importlib.util
import json
import locale
import math
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import sysconfig
import threading
import time
import traceback
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

import numpy as np

# The harness and policybench come from this checkout, whatever else is on the
# path: the preflight refuses any other.
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import tool_pilot_argon as pilot  # noqa: E402

TREATMENT_COMMIT = "206a19bc838c6f8e5a1376a0faf1b9f2c4bda39a"
ANCHOR_REPOSITORY = "PolicyEngine/policybench-v2-anchors"
ANCHOR_REFS = {
    "calculator": "refs/heads/anchors/v2-confirmatory",
    "web": "refs/heads/anchors/v2-confirmatory-web",
}
# The treatment's code, which must be the treatment commit's. The school-meal
# rule and its state records decide which free-meal cells the study keeps, so
# they are pinned here too (d2758 round 4, the lead's call 16).
TREATMENT_PATHS = (
    "scripts/tool_pilot_argon.py",
    "scripts/school_meal_exclusions.py",
    "scripts/school_meal_state_records.json",
    "policybench",
    "reference_audit/2026-09-28/fixes",
)
PROMPT_VERSION = "v2-pilot"
CHEAP = ("claude-haiku-5.5", "gpt-6-luna", "gemini-3.5-flash-lite")
FRONTIER = ("gpt-6-sol", "claude-opus-5.5", "gemini-4-argon")
ARMS = (
    "pe",
    "pe3",
    "pe3-b",
    "loo-labels",
    "loo-names",
    "loo-flat",
    "loo-labels-flat",
)
FRONTIER_ARMS = ("pe", "pe3")
WEB_MODELS = ("gpt-6-luna", "gemini-3.5-flash-lite", "claude-sonnet-5.5")
WEB_ARMS = ("web", "web+pe3")


@dataclass(frozen=True)
class Stage:
    """A registered stage's models, labels, folders, stream and profile rule."""

    kind: str
    models: tuple[str, ...]
    model_arms: dict[str, tuple[str, ...]]
    folder_keys: dict[str, str]
    order_stream: str
    profile_rule: str
    calculator_label: str
    fallback_arms: tuple[str, ...] | None = None
    fallback_folder_key: str | None = None

    def arms_for(self, model: str) -> tuple[str, ...]:
        """Keep calculator-only explicit model overrides on the frontier arms."""
        if model in self.model_arms:
            return self.model_arms[model]
        if self.fallback_arms is not None:
            return self.fallback_arms
        raise KeyError(f"{model}: no model in the {self.kind} stage")

    def folder_key_for(self, model: str) -> str:
        """The model's registered mapping, or the calculator override mapping."""
        if model in self.folder_keys:
            return self.folder_keys[model]
        if self.fallback_folder_key is not None:
            return self.fallback_folder_key
        raise KeyError(f"{model}: no model in the {self.kind} stage")


STAGES = {
    "calculator": Stage(
        "calculator",
        CHEAP + FRONTIER,
        {m: ARMS if m in CHEAP else FRONTIER_ARMS for m in CHEAP + FRONTIER},
        {m: "arms" if m in CHEAP else "frontier_arms" for m in CHEAP + FRONTIER},
        "order/{model}",
        "calculator",
        "pe3",
        FRONTIER_ARMS,
        "frontier_arms",
    ),
    "web": Stage(
        "web",
        WEB_MODELS,
        {m: WEB_ARMS for m in WEB_MODELS},
        {m: "arms" for m in WEB_MODELS},
        "order/web/{model}",
        "web",
        "web+pe3",
    ),
}

# The web stage uses precisely the calculator stage's frozen inputs and settings.
SHARED_STAGE_FIELDS = (
    "preregistration",
    "frozen_sha256",
    "board",
    "engine",
    "eligible_pool",
    "draw_order",
    "treatment_harness",
    "run_commit",
    "workers",
    "no_tools",
    "development_runs",
)
WEB_SCORING_FIELDS = (
    "build",
    "exclusions_sha256",
    "baseline_exclusions",
    "supplementary_exclusions",
    "disputed",
    "adjudication",
    "adjudicator_model",
    "judge",
    "published_sources",
)


def stage_for(design: dict) -> Stage:
    """Refuse a missing or unregistered kind before any stage starts."""
    kind = design.get("kind")
    if not isinstance(kind, str) or kind not in STAGES:
        raise ValueError("the design's kind must be calculator or web")
    return STAGES[kind]


# The features each label drops from pe3; None for the tool v1 arm.
DROPPED = {
    "pe": None,
    "pe3": (),
    "pe3-b": (),
    "loo-labels": ("labels",),
    "loo-names": ("names",),
    "loo-flat": ("flat",),
    "loo-labels-flat": ("labels", "flat"),
}
HOUSEHOLDS = 120
# The most engine workers per model a design may name: execute starts every
# model's pool at once, each with this many engine processes (r8 code 11a).
# registered: preregistration-draft.md, "One engine pool per model" (2026-11-21)
MAX_WORKERS = 4
# Names the preflight refuses in the launch shell, since the design binds none of
# them and each can change the treatment's requests (r8 code 8,
# launch-env.md:238-266). POLICYBENCH_ names are the treatment's own: the
# extractor reads the request and wall timeouts at import, the tool choice at
# each call and the answer contract in model_profile. LITELLM_ names are
# LiteLLM 1.88.1's: LITELLM_DROP_PARAMS and LITELLM_MODIFY_PARAMS
# (litellm/__init__.py:220-221), LITELLM_ROUTE_ALL_CHAT_OPENAI_TO_RESPONSES
# (:226) and LITELLM_REASONING_AUTO_SUMMARY change a request. The five base
# URLs are the provider endpoints LiteLLM sends to. OPENAI_ORGANIZATION and
# OPENAI_PROJECT stay allowed: they choose a billing account, which the spend
# ledger covers.
AMBIENT_PREFIXES = ("POLICYBENCH_", "LITELLM_")
AMBIENT_NAMES = (
    "OPENAI_BASE_URL",
    "OPENAI_API_BASE",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_API_BASE",
    "GEMINI_API_BASE",
)
# The one LITELLM_ name the run sets, and must: LiteLLM reads it once at import
# and loads its bundled cost map only when the value, lowered, is "true";
# otherwise it fetches the map from the network and falls back to the bundled
# one only on failure (litellm_core_utils/get_model_cost_map.py:248-262).
BUNDLED_COST_MAP_NAME = "LITELLM_LOCAL_MODEL_COST_MAP"
# The interpreter settings a launch may carry: the cache setup
# item 39's bytecode rule requires, the variables of -P and -s, UTF-8 mode,
# which the locale rule accepts, and python-dotenv's switch that turns .env
# loading off. The launch refuses every other PYTHON name and every DYLD_
# name: some change where a process of the stage finds code or data, or
# what the dynamic loader prints, and its tool workers inherit them.
IMPORT_ENV_ALLOWED = (
    "PYTHONPYCACHEPREFIX",
    "PYTHONDONTWRITEBYTECODE",
    "PYTHONSAFEPATH",
    "PYTHONNOUSERSITE",
    "PYTHONUTF8",
    "PYTHON_DOTENV_DISABLED",
)
IMPORT_ENV_PREFIXES = ("PYTHON", "DYLD_")
# Distributions whose import must load the files their metadata names: the
# engine and its core, which only the tool workers import, and LiteLLM.
GUARDED_DISTRIBUTIONS = (
    ("policyengine-us", "policyengine_us"),
    ("policyengine-core", "policyengine_core"),
    ("litellm", "litellm"),
)
# The base install's scheme variables: in a venv, sys.prefix and
# sys.exec_prefix name the venv, whose lib/python3.X holds only site-packages,
# so the standard library's entries are the base install's.
BASE_INSTALL_VARS = {
    "base": sys.base_prefix,
    "platbase": sys.base_exec_prefix,
    "installed_base": sys.base_prefix,
    "installed_platbase": sys.base_exec_prefix,
}
# A launch's exclusive lock in the runs folder, taken before the stage's first
# write and never removed: a second launch, or a leftover lock, refuses.
STAGE_LOCK = "stage.lock"
ANCHOR_LOCK_NAME = "confirmatory-anchor.lock"  # the helper's lock in the clone's .git
MAX_RERUNS = 2
INCONCLUSIVE_STOP = 5  # households of a model one inconclusive error may end
PRESSURE_WINDOW = 60.0  # seconds
HOST_LOG_GAP = 90.0  # seconds
SAMPLE_SECONDS = 30.0
CEILING_MARGIN = 25.0  # dollars above the overall cap
CALCULATOR_OVERALL_CAP = 150.0
CALCULATOR_CAP = 145.0
WEB_OVERALL_CAP = 270.0
WEB_CAP = 120.0
CAP_TOLERANCE = 0.005  # dollars: a cap rounded to the cent
RESERVE_TOLERANCE = 0.0005  # dollars: a reserve rounded to a tenth of a cent
# Dated caps (d2884). Argon's price doubles at 2026-12-01T00:00:00Z
# (policybench.config.GEMINI_4_ARGON_DECEMBER_FROM), and every cap, reserve and
# overall cap steps at the same instant: a decision or charge before it uses
# the design's November figures, and one at or after it the design's
# `december` block. Argon's December expected cost is its November projection
# doubled; each December cap is CALCULATOR_CAP (WEB_CAP) over the November sum
# of the stage's expected costs, times the December expected cost; each
# December reserve is 3 times the December expected cost over HOUSEHOLDS. With
# D = CALCULATOR_CAP times Argon's November projection over the six models'
# November projection sum, unrounded, the calculator design's December overall
# cap is CALCULATOR_OVERALL_CAP + D and the web design's WEB_OVERALL_CAP + D, D
# from its linked calculator design's projection, each within
# DECEMBER_CAP_TOLERANCE of its rule.
DECEMBER_FROM = 1796083200.0  # 2026-12-01T00:00:00Z
DECEMBER_CAP_TOLERANCE = 1e-6  # dollars: a December overall cap against its rule
ARGON = "gemini-4-argon"
ADMISSION_SLACK = 1e-9  # dollars
EXCERPT_LEAD = 86_400.0  # host logs are kept from a day before the run's start
WAIT_SECONDS = 1.0  # how often a waiting lane looks again
ATTEMPT_DEADLINE = 3600.0  # seconds; the longest development attempt took 714
SAMPLER_SILENCE = 300.0  # seconds without a host-log sample that stop the run
READ_TRIES = 5  # reads of the guard's and the power log before a runner error
READ_WAIT = 10.0  # seconds between them
ANCHOR_SECONDS = 900.0  # how often the logs' chain heads are anchored
ANCHOR_RETRY = 60.0  # seconds to the next anchor after a failed push
ANCHOR_PUSH_TIMEOUT = 300.0  # seconds; then the command's process group is killed
KILL_GRACE = 10.0  # seconds to drain pipes after killing the process group
FINAL_PUSH_TRIES = 3  # includes the first final push
LATE_JOIN = 60.0  # seconds the run's end waits, in all, for abandoned attempts
# What a stop event names as its cause.
STOP_CAUSES = frozenset(
    {
        "harness",
        "inconclusive",
        "pool",
        "deadline",
        "runner-error",
        "interrupt",
        "sampler",
    }
)

# The pre-registration's error classes (its "Failures" table): the names of
# litellm's exception classes under the harness's retryable classes (transport)
# and under its model-fatal ones (request and account). A record keeps only
# the raised class's name.
TRANSPORT = frozenset(
    {
        "APIConnectionError",
        "APIError",
        "APIResponseValidationError",
        "BadGatewayError",
        "InternalServerError",
        "JSONSchemaValidationError",
        "MidStreamFallbackError",
        "RateLimitError",
        "ServiceUnavailableError",
        "Timeout",
        "RequestWallTimeoutError",
    }
)
REQUEST = frozenset(
    {
        "BadRequestError",
        "ContentPolicyViolationError",
        "ContextWindowExceededError",
        "ImageFetchError",
        "InvalidRequestError",
        "LiteLLMUnknownProvider",
        "RejectedRequestError",
        "UnprocessableEntityError",
        "UnsupportedParamsError",
    }
)
ACCOUNT = frozenset({"AuthenticationError", "PermissionDeniedError", "NotFoundError"})
# A timeout on the escalated request, the one asking for the escalation
# ceiling after a truncated turn, is the model's long generation timing out.
TIMEOUTS = frozenset({"Timeout", "RequestWallTimeoutError"})
HOST_ENGINE = frozenset({"MemoryError", "OSError"})
RERUN = frozenset({"provider", "host", "none", "operator"})
FINISHED = frozenset({"complete", "incomplete", "turn_limit"})
# Classes decided without the host evidence: they come before host trouble.
EARLY = frozenset({"operator", "harness", "ceiling", "none"})

REQUIRED = (
    "kind",
    "preregistration",
    "frozen_sha256",
    "runs",
    "development_runs",
    "stage",
    "board",
    "engine",
    "eligible_pool",
    "draw_order",
    "arms",
    "treatment_harness",
    "run_commit",
    "caps",
    "reserves",
    "overall_cap",
    "spent_before",
    "workers",
    "anchor_command",
)


# ---------------------------------------------------------------- streams


def master_seed(frozen_sha256: str) -> int:
    if not re.fullmatch(r"[0-9a-f]{64}", frozen_sha256 or ""):
        raise ValueError(f"not a sha256: {frozen_sha256!r}")
    return int(frozen_sha256[:16], 16)


def stream(master: int, name: str) -> np.random.Generator:
    key = int.from_bytes(hashlib.sha256(name.encode()).digest()[:8], "big")
    return np.random.default_rng(np.random.SeedSequence(master, spawn_key=(key,)))


def draw(master: int, pool_ids: list[str], n: int | None = None) -> list[str]:
    ids = np.array(sorted(pool_ids))
    size = HOUSEHOLDS if n is None else n
    return [
        str(s) for s in stream(master, "draw").choice(ids, size=size, replace=False)
    ]


def orders(
    master: int,
    model: str,
    draw_order: list[str],
    arms: tuple[str, ...],
    *,
    kind: str = "calculator",
) -> dict[str, list[str]]:
    """Each drawn household's arm order for a model, drawn for every household
    in draw order, so no order depends on which households run."""
    generator = stream(master, STAGES[kind].order_stream.format(model=model))
    return {
        sid: [str(a) for a in generator.permutation(list(arms))] for sid in draw_order
    }


# ---------------------------------------------------------------- arms


def arm_string(label: str) -> str:
    """The harness's arm string for a design label (`TOOL_FEATURES` order)."""
    if label in WEB_ARMS:
        return label
    dropped = DROPPED[label]
    if dropped is None:
        return "pe"
    if not dropped:
        return "pe3"
    return "pe:" + "+".join(f for f in pilot.TOOL_FEATURES if f not in dropped)


def arm_profile(model: str, label: str) -> pilot.ModelProfile:
    """The pinned profile, checked by its stage's registered treatment rule.

    Web profiles retain development's benchmark-search prohibition: the pinned
    harness applies it to both web arms and includes it in their notices.
    """
    stage = STAGES["web" if label in WEB_ARMS else "calculator"]
    if stage.profile_rule == "web":
        profile = pilot.model_profile(
            model,
            arm=label,
            prompt_version=PROMPT_VERSION,
            benchmark_search_rule=True,
        )
        if not profile.uses_web:
            raise ValueError(f"{model}/{label}: the harness gives no web search")
        if label == "web" and profile.uses_calculator:
            raise ValueError(f"{model}/{label}: the harness gives a calculator")
        if label == "web+pe3" and (
            not profile.uses_calculator
            or set(profile.tool_features) != set(pilot.TOOL_FEATURES)
        ):
            raise ValueError(
                f"{model}/{label}: the harness lacks the full calculator features"
            )
        if not profile.benchmark_search_rule:
            raise ValueError(
                f"{model}/{label}: the harness omits the benchmark-search rule"
            )
        pilot.web_search_tool(profile)
        return profile
    profile = pilot.model_profile(
        model, arm=arm_string(label), prompt_version=PROMPT_VERSION
    )
    dropped = DROPPED[label]
    want = set() if dropped is None else set(pilot.TOOL_FEATURES) - set(dropped)
    if not profile.uses_calculator or set(profile.tool_features) != want:
        raise ValueError(
            f"{model}/{label}: the harness gives features "
            f"{sorted(profile.tool_features)}, not {sorted(want)}"
        )
    return profile


# ---------------------------------------------------------------- classes


def error_class(record: dict) -> str:
    return str(record.get("error") or "").split(":", 1)[0].strip()


def completed_turns(record: dict) -> list:
    return [t for t in record.get("turns") or [] if not t.get("truncated_and_retried")]


def call_failures(record: dict) -> tuple[list[str], list[str]]:
    """(the inconclusive tool failures, the model's engine exceptions) in its
    calls: a call's own error, and the errors in its results and in its
    explanations (the explain feature's trace of a variable)."""
    host, model = [], []
    for turn in record.get("turns") or []:
        for call in turn.get("calls") or []:
            result = call.get("result")
            if not isinstance(result, dict):
                continue
            error, message = result.get("error"), str(result.get("message") or "")
            name = message.split(":", 1)[0]
            if error == "timeout":
                host.append("tool timeout")
            elif error == "engine" and message.startswith("tool worker failed:"):
                host.append("tool worker failure")
            elif error == "engine":
                (host if name in HOST_ENGINE else model).append(name)
            for group in ("results", "explanations"):
                values = result.get(group)
                for value in values.values() if isinstance(values, dict) else ():
                    if isinstance(value, dict) and value.get("error"):
                        name = str(value["error"]).split(":", 1)[0]
                        (host if name in HOST_ENGINE else model).append(name)
    return host, model


def escalation_timed_out(record: dict) -> bool:
    """Whether the attempt ended on a timeout of its escalated request: the
    harness records a truncated turn, then asks again at the escalation
    ceiling, and an error there leaves the truncated turn last."""
    turns = record.get("turns") or []
    return (
        record.get("status") == "provider_error"
        and error_class(record) in TIMEOUTS
        and bool(turns)
        and bool(turns[-1].get("truncated_and_retried"))
    )


def classify(record: dict, start: float, end: float, host) -> tuple[str, str]:
    """(class, detail) of one attempt. In order of precedence: operator (an
    account class or insufficient_quota); harness (a request class with no
    completed model turn yet); ceiling (budget_stop); none (no turn recorded:
    no model request returned, truncated or not); host (host trouble during
    the attempt); model (a timeout of the escalated request); provider (a
    transport class); model (a request class); inconclusive (any other
    provider error, any harness error, a tool timeout, a worker failure,
    MemoryError or OSError); otherwise ok, or model when the engine raised on
    a household the model built. `host` is None to decide only the classes
    before host."""
    status, error = record.get("status"), str(record.get("error") or "")
    name = error_class(record)
    returned = bool(record.get("turns"))
    completed = bool(completed_turns(record))
    if status == "provider_error" and (
        name in ACCOUNT or "insufficient_quota" in error
    ):
        return "operator", name
    if status == "provider_error" and name in REQUEST and not completed:
        return "harness", name
    if status == "budget_stop":
        return "ceiling", status
    if not returned:
        return "none", f"{status}: {name}" if name else str(status)
    trouble = host.trouble(start, end) if host is not None else None
    if trouble:
        return "host", trouble
    if status == "provider_error":
        if escalation_timed_out(record):
            return "model", f"{name} on the escalated request"
        if name in TRANSPORT:
            return "provider", name
        if name in REQUEST:
            return "model", name
        return "inconclusive", name or "provider_error"
    if status == "harness_error":
        return "inconclusive", error or "harness_error"
    tool, engine = call_failures(record)
    if tool:
        return "inconclusive", tool[0]
    if status not in FINISHED:
        return "inconclusive", f"status {status}"
    return ("model", engine[0]) if engine else ("ok", str(status))


def action(cls: str, attempt: int) -> str:
    if cls == "harness":
        return "stop"
    if cls == "ceiling":
        return "stopped"
    if cls in RERUN and attempt <= MAX_RERUNS:
        return "pause-rerun" if cls == "operator" else "rerun"
    return "stands"


def attempt_cost(record: dict, *, saved: bool = True) -> float:
    """A saved attempt must account explicitly for its whole recorded cost.

    Live accounting keeps its existing behavior: the harness writes the total,
    including error/deadline stubs, and malformed output still gets recorded.
    Validation of evidence read back from disk must never invent a zero cost.
    """
    if not saved:
        return float((record.get("totals") or {}).get("cost_usd") or 0.0)
    totals = record.get("totals")
    if not isinstance(totals, dict):
        raise ValueError("attempt totals must be an object with cost_usd")
    value = totals.get("cost_usd")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("attempt cost_usd must be a present number")
    try:
        cost = float(value)
    except OverflowError as error:
        raise ValueError("attempt cost_usd must be finite and nonnegative") from error
    if not math.isfinite(cost) or cost < 0:
        raise ValueError("attempt cost_usd must be finite and nonnegative")
    return cost


_clock_lock = threading.Lock()
_clock_last = 0.0


def clock() -> float:
    """Return a time strictly greater than every earlier runner reading.

    When the wall clock repeats or steps back, advance by one representable
    float. The lock orders attempts, stops, admission decisions and the
    ceiling's crossing across all threads.
    """
    global _clock_last
    with _clock_lock:
        now = time.time()
        _clock_last = (
            now if now > _clock_last else math.nextafter(_clock_last, math.inf)
        )
        return _clock_last


def wall_time() -> float:
    """The raw wall clock, which a fresh process's first records read."""
    return time.time()


# ---------------------------------------------------------------- host evidence


GUARD_LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) \[[^\]]*\] (.*)$")
POWER_LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [+-]\d{4}) ([^\t]*?)\s*\t")
GUARD_LOG = Path.home() / "Library/Logs/clamshell-guard.log"


def guard_times(line: str, zone: ZoneInfo) -> tuple[float, float] | None:
    """The earliest and latest instants a guard line's local time can be. They
    differ only within an hour that a change of offset repeats or skips: on
    2026-11-01, New York's 01:00-02:00 comes twice, and the guard's lines
    carry no offset."""
    match = GUARD_LINE.match(line)
    if not match:
        return None
    stamp = datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S")
    both = [stamp.replace(tzinfo=zone, fold=fold).timestamp() for fold in (0, 1)]
    return min(both), max(both)


def power_times(line: str) -> tuple[float, float] | None:
    """A power-log line's instant, twice (its time carries its offset)."""
    match = POWER_LINE.match(line)
    if not match:
        return None
    t = datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S %z").timestamp()
    return t, t


def guard_spans(text: str, timezone: str, end: float) -> list:
    """Pauses: from a 'paused pids:' line to the next 'resumed pids:' line (or
    `end`), each from the earliest reading of its pause to the latest of its
    resume."""
    zone, spans, opened = ZoneInfo(timezone), [], None
    for line in text.splitlines():
        times = guard_times(line, zone)
        if times is None:
            continue
        what = GUARD_LINE.match(line).group(2)
        if "paused pids:" in what and opened is None:
            opened = times[0]
        elif "resumed pids:" in what and opened is not None:
            spans.append((opened, times[1], "guard pause"))
            opened = None
    if opened is not None:
        spans.append((opened, end, "guard pause"))
    return spans


def power_spans(text: str, end: float) -> list:
    """Sleeps: from a Sleep line to the next Wake or DarkWake line (or `end`)."""
    spans, opened = [], None
    for line in text.splitlines():
        times = power_times(line)
        if times is None:
            continue
        t = times[0]
        kind = POWER_LINE.match(line).group(2).strip()
        if kind == "Sleep" and opened is None:
            opened = t
        elif kind in ("Wake", "DarkWake") and opened is not None:
            spans.append((opened, t, "sleep"))
            opened = None
    if opened is not None:
        spans.append((opened, end, "sleep"))
    return spans


def excerpt(
    text: str,
    when: Callable[[str], tuple[float, float] | None],
    since: float,
    until: float,
):
    """The lines of a log that one reading of its time puts within [since,
    until]."""
    keep = []
    for line in text.splitlines():
        times = when(line)
        if times is not None and times[0] <= until and times[1] >= since:
            keep.append(line + "\n")
    return "".join(keep)


def memory_pressure() -> int | None:
    """`sysctl kern.memorystatus_vm_pressure_level`: 1 when normal on this host."""
    try:
        out = subprocess.run(
            ["sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        return int(out.stdout.strip())
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def read_guard_log() -> str:
    """The guard's log; empty when there is none (the guard never paused
    anything). Any other error is raised, for the reader to try again."""
    try:
        return GUARD_LOG.read_text(errors="replace")
    except FileNotFoundError:
        return ""


def read_power_log() -> str:
    out = subprocess.run(
        ["pmset", "-g", "log"], capture_output=True, text=True, timeout=120, check=True
    )
    return out.stdout


def local_timezone() -> str:
    """The IANA name of the host's zone, which the guard log's times are in."""
    target = os.path.realpath("/etc/localtime")
    if "zoneinfo/" not in target:
        raise SystemExit(f"cannot tell the host's time zone from {target}")
    return target.split("zoneinfo/", 1)[1]


# The `prev` of the host log's first line.
HOST_SEED = hashlib.sha256(b"host-log.jsonl").hexdigest()


class HostEvidenceError(RuntimeError):
    """The guard's or the power log could not be read: a runner error."""


class HostLog:
    """The host log, written every `interval` seconds, and the host evidence an
    attempt's class reads: the guard's pauses, the power log's sleeps, the
    host log's gaps and its memory-pressure samples. A sample whose pressure
    could not be read is no sample: the silence around it is a gap.

    The log's start and end are readings of `clock()`, the runner's ordered
    clock, so the coverage they bound contains every attempt, stop, admission
    decision and ceiling crossing the runner times between them. The report
    refuses an attempt outside that coverage, and coverage that ends before it
    starts. Raw wall-clock readings would give both after a step back near the
    run's end."""

    def __init__(
        self,
        folder: Path,
        timezone: str | None = None,
        interval: float = SAMPLE_SECONDS,
        read_load: Callable[[], tuple] = os.getloadavg,
        read_pressure: Callable[[], int | None] = memory_pressure,
        read_guard: Callable[[], str] = read_guard_log,
        read_power: Callable[[], str] = read_power_log,
    ):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.timezone = timezone or local_timezone()
        ZoneInfo(self.timezone)  # refused here, not at the first pause
        self.interval = interval
        self._read_load, self._read_pressure = read_load, read_pressure
        self._read_guard, self._read_power = read_guard, read_power
        self._cond = threading.Condition()
        self._samples: list[tuple[float, int | None]] = []
        self._spans: list = []  # guard pauses and sleeps at the last refresh
        self._read_at = -math.inf
        self._refresh_lock = threading.Lock()
        self._stop = threading.Event()
        self.failure: str | None = None  # the sampler's last error
        self.failing_since: float | None = None  # failed samples since then
        self._head, self._lines = HOST_SEED, 0  # the log's hash chain
        self._closed = False
        self.start = clock()
        self.written = self.start  # the last sample written
        self.end: float | None = None
        # sha256 of each host record as last written
        self.record_sha256: dict[str, str] = {}
        self._write_meta()
        self.sample()
        self._thread = threading.Thread(target=self._loop, name="host-log", daemon=True)
        self._thread.start()

    def _write_meta(self) -> None:
        meta = {"timezone": self.timezone, "start": self.start}
        if self.end is not None:
            meta["end"] = self.end
        self.record_sha256["host.json"] = write_json(self.folder / "host.json", meta)

    def sample(self) -> None:
        """One sample. A load or pressure the host would not give is written
        as null; a sample that cannot be written is the sampler's failure,
        and the silence it leaves is a gap."""
        try:
            load1, load5, load15 = self._read_load()
        except OSError:
            load1 = load5 = load15 = None
        pressure = self._read_pressure()
        with self._cond:
            if self._closed:
                return
            t = time.time()
            line = {
                "time": t,
                "monotonic": time.monotonic(),
                "load1": load1,
                "load5": load5,
                "load15": load15,
                "pressure": pressure,
            }
            text = json.dumps({**line, "prev": self._head})
            try:
                with (self.folder / "host-log.jsonl").open("a") as handle:
                    handle.write(text + "\n")
            except OSError as error:
                self.failure = f"{type(error).__name__}: {error}"
                self.failing_since = self.failing_since or t
                return
            self._head, self._lines = line_sha(text), self._lines + 1
            self.written = t
            if pressure is None:
                self.failure = "no memory-pressure reading"
                self.failing_since = self.failing_since or t
            else:
                self.failure = None
                self.failing_since = None
            self._samples.append((t, pressure))
            self._cond.notify_all()

    def heads(self) -> dict:
        """The host log's line count and last line's sha256, for an anchor."""
        with self._cond:
            return {"lines": self._lines, "sha256": self._head}

    def dead(self) -> str | None:
        """Why the sampler is taken for dead: no good sample for
        SAMPLER_SILENCE seconds while its samples fail, or its thread gone.
        A host that slept or was paused is not this: its sampler failed
        nothing."""
        if self.end is None and not self._thread.is_alive():
            return "the sampler's thread ended"
        since = self.failing_since
        if since is not None and time.time() - since > SAMPLER_SILENCE:
            return f"samples failing since {since:.1f} ({self.failure})"
        return None

    def _loop(self) -> None:
        k = 1
        while not self._stop.wait(
            max(0.0, self.start + k * self.interval - time.time())
        ):
            try:
                self.sample()
            except Exception as error:  # the sampler runs on; watch() sees the silence
                self.failure = f"{type(error).__name__}: {error}"
                self.failing_since = self.failing_since or time.time()
            # After a stall, the next sample is the next tick, with no burst.
            k = max(k + 1, math.ceil((time.time() - self.start) / self.interval))

    def _good(self) -> list[float]:
        """The times of the samples with a pressure reading."""
        return [t for t, p in self._samples if p is not None]

    def settled(self, end: float) -> bool:
        """Whether every sample that could bear on an attempt ending at `end` is
        in: one later than the pressure window, or a silence longer than a
        gap (which is itself host trouble when it covers the attempt)."""
        with self._cond:
            good = self._good()
            latest = good[-1] if good else self.start
            return latest > end + PRESSURE_WINDOW or time.time() - latest > HOST_LOG_GAP

    def wait_settled(self, end: float) -> None:
        with self._cond:
            while not self.settled(end):
                self._cond.wait(timeout=min(self.interval, 5.0))

    def _read_logs(self) -> tuple[str, str]:
        """The guard's and the power log, read up to READ_TRIES times."""
        for attempt in range(READ_TRIES):
            try:
                return self._read_guard(), self._read_power()
            except (OSError, subprocess.SubprocessError) as error:
                failure = f"{type(error).__name__}: {error}"
                if attempt < READ_TRIES - 1:
                    time.sleep(READ_WAIT)
        raise HostEvidenceError(f"the guard's or the power log: {failure}")

    def refresh(self, after: float) -> None:
        """Read the guard's and the power log again unless read since `after`.
        A failed read keeps the last spans and tries again; HostEvidenceError
        after READ_TRIES."""
        with self._refresh_lock:
            if self._read_at > after:
                return
            now = time.time()
            since = self.start - EXCERPT_LEAD
            zone = ZoneInfo(self.timezone)
            guard_text, power_text = self._read_logs()
            guard = excerpt(guard_text, lambda x: guard_times(x, zone), since, now)
            power = excerpt(power_text, power_times, since, now)
            spans = guard_spans(guard, self.timezone, now) + power_spans(power, now)
            with self._cond:
                self._spans, self._read_at = spans, now

    def _evidence(self) -> tuple[list, list[float]]:
        """(spans, the times of samples above 1), as the report builds them
        from the archived logs, with a silence so far as an open gap."""
        with self._cond:
            spans = list(self._spans)
            times = self._good()
            pressure = [t for t, p in self._samples if p is not None and int(p) > 1]
        for a, b in zip([self.start] + times, times):
            if b - a > HOST_LOG_GAP:
                spans.append((a, b, "host log gap"))
        now = time.time() if self.end is None else self.end
        last = times[-1] if times else self.start
        if now - last > HOST_LOG_GAP:
            spans.append((last, now, "host log gap"))
        return spans, pressure

    def trouble(self, start: float, end: float) -> str | None:
        spans, pressure = self._evidence()
        for a, b, what in spans:
            if a <= end and b >= start:
                return what
        for t in pressure:
            if start - PRESSURE_WINDOW <= t <= end + PRESSURE_WINDOW:
                return "memory pressure"
        return None

    def describe(self, start: float, end: float) -> str:
        """The host evidence behind an attempt's host class, for its rerun's
        reason."""
        spans, _ = self._evidence()
        parts = [
            f"{what} {a:.1f}-{b:.1f}" for a, b, what in spans if a <= end and b >= start
        ]
        with self._cond:
            parts += [
                f"memory pressure {p} at {t:.1f}"
                for t, p in self._samples
                if int(p or 0) > 1
                and start - PRESSURE_WINDOW <= t <= end + PRESSURE_WINDOW
            ]
        return "; ".join(parts)

    def close(self) -> None:
        """A last sample, the run's end, and the guard's and power log's lines
        from a day before the run's start to its end. If the logs cannot be
        read, `host-error.txt` says why and the excerpts are not written: the
        report then has no host evidence to check against. The excerpts are
        written as UTF-8 whatever the locale. Once `end` is set the log is
        closed: a sample that takes the lock after that writes no row."""
        self._stop.set()
        self._thread.join(timeout=self.interval + 10)
        try:
            self.sample()
        except Exception as error:
            self.failure = f"{type(error).__name__}: {error}"
        with self._cond:
            self.end = clock()
            self._closed = True
        self._write_meta()
        since, zone = self.start - EXCERPT_LEAD, ZoneInfo(self.timezone)
        try:
            guard_text, power_text = self._read_logs()
        except HostEvidenceError as error:
            (self.folder / "host-error.txt").write_text(f"{error}\n")
            return
        guard = excerpt(guard_text, lambda x: guard_times(x, zone), since, self.end)
        (self.folder / "clamshell-guard.log").write_text(guard, encoding="utf-8")
        self.record_sha256["clamshell-guard.log"] = sha256_bytes(guard.encode("utf-8"))
        power = excerpt(power_text, power_times, since, self.end)
        (self.folder / "pmset.log").write_text(power, encoding="utf-8")
        self.record_sha256["pmset.log"] = sha256_bytes(power.encode("utf-8"))


# These names and the checks in host_record_gaps are the report's _host_evidence
# rules (report :861-975: host-error.txt :871-878, host.json :879-883, the
# excerpts :825-842 and :912-924, host-log.jsonl :929-935 and read_chain
# :1765-1800, the samples :966-970); a later change to one must change the
# other. host.json and the two excerpts must be the bytes HostLog last wrote
# (record_sha256): close keeps only the excerpt lines that guard_times or
# power_times parse, in the zone host.json records, with the report's patterns,
# formats and zone reading (report :781-822), so the same bytes parse there.
# host-log.jsonl is walked as read_chain walks it; a whole chain that ends at
# the sampler's head is the sampler's own rows, which the report's sample checks
# (report :937-961) refuse only for a reading the host gave wrongly (Limits).
HOST_RECORDS = ("host.json", "host-log.jsonl", "clamshell-guard.log", "pmset.log")
HOST_ROW_BREAKS = re.compile(rb"\r\n|[\n\r\v\f\x1c-\x1e]|\xc2\x85|\xe2\x80[\xa8\xa9]")


def host_record_gaps(folder: Path, heads: dict, written: dict) -> list[str]:
    """What the stage's host records lack at its end, each as one gap, read as
    the report's host rules read them. Each of HOST_RECORDS is read whole,
    following a final link (host-log.jsonl after an os.stat); host.json and
    the two excerpts must be the bytes HostLog last wrote (`written`, its
    record_sha256); host-error.txt must be absent by os.stat; host.json must
    hold a closed span; and host-log.jsonl, split into rows as the report
    splits it, must be a hash chain from HOST_SEED that ends at the sampler's
    own line count and head (`heads`, HostLog.heads()) with at least one
    memory-pressure reading. A gap between samples is evidence the report
    classes, never a gap here."""
    folder = Path(folder)
    gaps: list[str] = []
    data: dict[str, bytes] = {}
    for name in HOST_RECORDS:
        not_written = host_read_failure = None
        try:
            if name == "host-log.jsonl":
                os.stat(folder / name)
            data[name] = (folder / name).read_bytes()
        except (FileNotFoundError, NotADirectoryError):
            not_written = name
        except OSError as error:
            host_read_failure = f"{type(error).__name__}: {error}"
        if not_written:
            gaps.append(
                f"host/{name} was not written; the report reads it as host evidence"
            )
        if host_read_failure:
            gaps.append(f"host/{name} cannot be read: {host_read_failure}")
    # Only the bytes HostLog last wrote are checked for content: those parse
    # in the report as they parsed here.
    for name in ("host.json", "clamshell-guard.log", "pmset.log"):
        if name not in data:
            continue
        rewritten = sha256_bytes(data[name]) != written.get(name)
        if rewritten:
            gaps.append(
                f"host/{name} is not the bytes the runner wrote at close; "
                "the report reads it as host evidence"
            )
            del data[name]
    error_stat_failure = None
    error_file_present = False
    try:
        os.stat(folder / "host-error.txt")
        error_file_present = True
    except (FileNotFoundError, NotADirectoryError):
        pass
    except OSError as error:
        error_stat_failure = f"{type(error).__name__}: {error}"
    if error_stat_failure:
        gaps.append(
            "the host evidence could not be read at close: "
            f"host/host-error.txt cannot be read: {error_stat_failure}"
        )
    if error_file_present:
        try:
            says = (folder / "host-error.txt").read_bytes().decode("utf-8")
            says = (says.splitlines() or [""])[0]
        except (OSError, UnicodeDecodeError) as error:
            says = (
                f"host/host-error.txt cannot be read: {type(error).__name__}: {error}"
            )
        gaps.append(f"the host evidence could not be read at close: {says}")
    meta_problem = None
    if "host.json" in data:
        try:
            meta = json.loads(data["host.json"].decode("utf-8"))
            start, end = float(meta["start"]), float(meta["end"])
            if not (math.isfinite(start) and math.isfinite(end) and end >= start):
                raise ValueError("its start and end are not a finite, ordered span")
            meta["timezone"]  # present, as the report reads it (report :881)
        except (
            KeyError,
            TypeError,
            ValueError,
            OverflowError,
            RecursionError,
        ) as error:
            meta_problem = f"{type(error).__name__}: {error}"
    if meta_problem:
        gaps.append(f"host/host.json is not a closed host record: {meta_problem}")
    log = data.get("host-log.jsonl")
    if log is not None:
        pieces = HOST_ROW_BREAKS.split(log)
        if not pieces[-1]:
            pieces.pop()
        head, count, usable = HOST_SEED, 0, False
        chain_problem = None
        for i, raw in enumerate(pieces, start=1):
            try:
                text = raw.decode("utf-8")
                if not text or text.isspace():
                    continue
                row = json.loads(text)
                if not isinstance(row, dict) or row.get("prev") != head:
                    raise ValueError("its prev is not the last row's sha256")
            except (UnicodeDecodeError, ValueError, RecursionError):
                chain_problem = f"line {i} is not the next row of its hash chain"
                break
            head, count = sha256_bytes(raw), count + 1
            usable = usable or row.get("pressure") is not None
        if chain_problem:
            gaps.append(
                f"host/host-log.jsonl {chain_problem}; the report refuses the host log"
            )
        chain_differs = chain_problem is None and (count, head) != (
            heads["lines"],
            heads["sha256"],
        )
        if chain_differs:
            gaps.append(
                f"host/host-log.jsonl's hash chain ({count} lines) does not end at "
                f"the sampler's head ({heads['lines']} lines); the final anchor's "
                "host head will not match it"
            )
        no_usable_sample = chain_problem is None and not usable
        if no_usable_sample:
            gaps.append(
                "host/host-log.jsonl holds no sample with a memory-pressure "
                "reading; the report reads that as no host samples"
            )
    return gaps


# ---------------------------------------------------------------- spend


class Ceiling(pilot.Spend):
    """The hard ceiling over every model's spend: once the total reaches the
    ceiling in force when it is counted, `exhausted` is true for good, which
    ends each conversation under way at its next turn and lets no attempt
    start. `budget_usd` is the November ceiling, before DECEMBER_FROM, and
    `december_usd` the ceiling from that instant on (the November one when
    not given)."""

    def __init__(
        self,
        ceiling_usd: float,
        spent_before: float,
        december_usd: float | None = None,
    ):
        super().__init__(ceiling_usd, spent_before)
        self.december_usd = ceiling_usd if december_usd is None else december_usd
        self.crossed_at: float | None = None
        # As in charge, the clock is read only once the total reaches the
        # lower ceiling.
        if spent_before >= min(ceiling_usd, self.december_usd):
            now = clock()
            if spent_before >= self.ceiling_at(now):
                self.crossed_at = now
        self.closed = False  # the records are final: spend is no longer counted
        self.unrecorded_usd = 0.0  # spend after that, in no record

    def ceiling_at(self, when: float) -> float:
        """The ceiling in force at `when`: the overall cap in force plus the
        margin."""
        return self.december_usd if when >= DECEMBER_FROM else self.budget_usd

    @property
    def lock(self) -> threading.Lock:
        return self._lock

    def charge(self, usd: float) -> bool:
        """Count `usd`, with the lock held; False, and the spend unrecorded,
        once the ledger has closed."""
        if self.closed:
            self.unrecorded_usd += usd
            return False
        self.spent_usd += usd
        # The clock is read only once the total reaches the lower ceiling.
        if self.crossed_at is None and self.spent_usd >= min(
            self.budget_usd, self.december_usd
        ):
            now = clock()
            if self.spent_usd >= self.ceiling_at(now):
                self.crossed_at = now
        return True

    def add(self, usd: float | None) -> None:
        with self._lock:
            self.charge(float(usd or 0.0))

    def close(self, pending: list[dict] | None = None) -> list[dict]:
        """Close the ledger at the run's end: what the ceiling has counted is
        then what the records hold. Snapshot unresolved requests under the
        same lock: one finishing afterward cannot disappear from recovery."""
        with self._lock:
            self.closed = True
            return [item for item in pending or [] if item["thread"].is_alive()]

    def exhausted(self, reserve_usd: float = 0.0) -> bool:
        with self._lock:
            return self.crossed_at is not None


class AttemptSpend:
    """The hard ceiling as one attempt's conversation sees it. Every cost goes
    to the ceiling, and the attempt keeps its own total, so an attempt that
    raises still records what it spent. Once the attempt is abandoned at its
    deadline, the conversation ends `budget_stop` at its next turn, and what
    it spends after is kept apart as late spend. The attempt's totals and the
    ceiling's change under the ceiling's lock, so they always agree; once
    the ledger has closed, neither counts more."""

    def __init__(self, ceiling: Ceiling):
        self.ceiling = ceiling
        self.spent_usd = 0.0
        self.late_usd = 0.0
        self.abandoned = False

    def add(self, usd: float | None) -> None:
        usd = float(usd or 0.0)
        with self.ceiling.lock:
            if not self.ceiling.charge(usd):
                return
            if self.abandoned:
                self.late_usd += usd
            else:
                self.spent_usd += usd

    def exhausted(self, reserve_usd: float = 0.0) -> bool:
        return self.abandoned or self.ceiling.exhausted()

    def abandon(self) -> float:
        """Abandon the attempt; what it had spent."""
        with self.ceiling.lock:
            self.abandoned = True
            return self.spent_usd


# ---------------------------------------------------------------- files


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def write_whole(path: Path, data: bytes) -> None:
    """Write `path` whole: a new file beside it, created exclusively under a
    random name, `.<name>.<16 hex digits>.tmp`, written, synced, then renamed
    over it. No existing name is ever opened: a taken name costs a retry under
    a new name, and after 100 tries the write raises. A failed write removes
    its temporary file and raises."""
    path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(100):
        tmp = path.with_name(f".{path.name}.{os.urandom(8).hex()}.tmp")
        try:
            handle = tmp.open("xb")
        except FileExistsError:
            continue
        break
    else:
        raise FileExistsError(f"{path}: no unused temporary name beside it")
    try:
        with handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def write_json(path: Path, payload, indent: int | None = 1) -> str:
    """Write a file whole, through a new, exclusive and randomly named
    temporary file, synced, then renamed (`write_whole`); its sha256."""
    data = json.dumps(payload, indent=indent, default=str).encode()
    write_whole(path, data)
    return sha256_bytes(data)


def chain_seed(frozen_sha256: str, model: str, name: str) -> str:
    """The `prev` of a log's first line: the log's place in the design."""
    return sha256_bytes(f"{frozen_sha256}/{model}/{name}".encode())


def line_sha(text: str) -> str:
    """A log line's hash, the next line's `prev`: its JSON, no newline."""
    return sha256_bytes(text.encode())


# ---------------------------------------------------------------- one model


@dataclass
class Attempt:
    label: str
    n: int
    start: float
    end: float
    record: dict
    cls: str = ""
    detail: str = ""
    reason: str = ""
    settled: bool = False  # classed with its pass's host evidence
    logged: bool = False  # its run-log line written


class AttemptDeadline(RuntimeError):
    """An attempt ran past ATTEMPT_DEADLINE and was abandoned."""


def converse_with_harness(
    lanes: "Lanes", sid: str, label: str, tool_call, spend: AttemptSpend
) -> dict:
    """One attempt: the treatment harness's conversation for the arm, under the
    hard ceiling."""
    board = lanes.run.board
    return pilot.run_household(
        board["scenarios"][sid],
        board["variables"][sid],
        tool_call,
        lanes.completion,
        spend,
        profile=lanes.profiles[label],
    )


class Lanes:
    """One model's two lanes: its admission, its attempts and its records."""

    def __init__(self, run: "Run", model: str, labels: tuple[str, ...], folders: dict):
        self.run, self.model, self.labels = run, model, labels
        design = run.design
        self.folder = Path(design["runs"]) / model
        self.households_dir = {
            label: self.folder / folders[label] / design["stage"] / "households"
            for label in labels
        }
        self.profiles = {label: arm_profile(model, label) for label in labels}
        # The November cap and reserve, and the December ones in force from
        # DECEMBER_FROM (d2884).
        self.cap = float(design["caps"][model])
        self.reserve = float(design["reserves"][model])
        self.december_cap = float(design["december"]["caps"][model])
        self.december_reserve = float(design["december"]["reserves"][model])
        self.orders = orders(
            run.master, model, run.draw_order, labels, kind=run.stage.kind
        )
        self.cond = threading.Condition()
        self._log_lock = threading.Lock()
        self.state: dict[str, str] = {}  # household -> running, settling, finished
        self.spent: dict[str, float] = {}  # household -> its attempts' cost so far
        self.refused = False
        self.paused = False
        self.paused_at: float | None = None
        self.stopped = False
        self.inconclusive: dict[str, list[str]] = {}
        self.pool = None
        self._pool_lock = threading.Lock()
        self.completion = None
        self.manifest_sha256: str | None = None
        # Each log is a hash chain: a line's `prev` is the line before's sha256.
        self._heads = {
            name: chain_seed(design["frozen_sha256"], model, name)
            for name in ("run-log.jsonl", "admission-log.jsonl")
        }
        self._counts = {name: 0 for name in self._heads}
        # Attempts abandoned at their deadline, whose spend after it is logged.
        self.abandoned: list[dict] = []

    # The records.

    def households(self, lane: int) -> list[str]:
        return [
            sid
            for i, sid in enumerate(self.run.draw_order)
            if i % 2 == lane - 1 and sid not in self.run.no_output
        ]

    def write_line(self, line: dict, name: str = "run-log.jsonl") -> None:
        with self._log_lock:
            text = json.dumps({**line, "prev": self._heads[name]})
            self.folder.mkdir(parents=True, exist_ok=True)
            with (self.folder / name).open("a") as handle:
                handle.write(text + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            self._heads[name] = line_sha(text)
            self._counts[name] += 1

    def heads(self) -> dict:
        """Each log's line count and last line's sha256, for an anchor."""
        with self._log_lock:
            return {
                name: {"lines": self._counts[name], "sha256": self._heads[name]}
                for name in self._heads
            }

    def write_event(
        self, kind: str, reason: str, at: float | None = None, cause=None, **extra
    ) -> None:
        """The event's run-log line alone, with no console line."""
        line = {"event": kind, "time": clock() if at is None else at, "reason": reason}
        if cause is not None:
            line["cause"] = cause
        self.write_line({**line, **extra})

    def event(
        self, kind: str, reason: str, at: float | None = None, cause=None, **extra
    ) -> None:
        self.write_event(kind, reason, at, cause, **extra)
        self.run.say(f"{self.model}: {kind} ({reason})")

    def attempt_line(self, sid: str, lane: int, a: Attempt, sha: str) -> None:
        self.write_line(
            {
                "household": sid,
                "arm": a.label,
                "lane": lane,
                "attempt": a.n,
                "start": a.start,
                "end": a.end,
                "status": a.record.get("status"),
                "class": a.cls,
                "action": action(a.cls, a.n),
                "sha256": sha,
            }
        )
        a.logged = True

    # Stops and pauses.

    def halted(self) -> bool:
        return self.stopped or self.run._failed.is_set() or self.run.ceiling.exhausted()

    def stop(
        self, reason: str, cause: str, kind: str = "stop", at: float | None = None
    ) -> None:
        """Stop the lanes. Every rule that stops them writes its own event,
        naming its cause."""
        if (kind, cause) != ("ceiling", "ceiling") and cause not in STOP_CAUSES:
            raise ValueError(f"no stop has the cause {cause!r}")
        with self.cond:
            self.stopped = True
            self.cond.notify_all()
            self.event(kind, reason, at, cause=cause)

    def resume(self, note: str, noted_at: float) -> bool:
        """A note may end only a pause it was written during; another lane's
        later operator failure cannot be cleared by the older note."""
        with self.cond:
            if not (self.paused and noted_at >= self.paused_at):
                return False
            self.paused = False
            self.cond.notify_all()
            self.event("resume", note)
            return True

    # One household.

    def money_at(self, when: float) -> tuple[float, float]:
        """The model's cap and reserve in force at `when`: November's before
        DECEMBER_FROM, December's from that instant on."""
        if when >= DECEMBER_FROM:
            return self.december_cap, self.december_reserve
        return self.cap, self.reserve

    def admit(self, sid: str, lane: int) -> bool:
        with self.cond:
            while not self.halted() and (
                self.paused or "settling" in self.state.values()
            ):
                self.cond.wait(timeout=WAIT_SECONDS)
            # Taken under the ceiling's lock, so no decision follows the crossing.
            with self.run.ceiling.lock:
                if (
                    self.stopped
                    or self.run._failed.is_set()
                    or self.run.ceiling.crossed_at is not None
                ):
                    return False
                now = clock()
            finished = [h for h, s in self.state.items() if s == "finished"]
            spend = sum(self.spent[h] for h in finished)
            under_way = len(self.state) - len(finished) + 1
            cap, reserve = self.money_at(now)
            ok = (
                not self.refused
                and spend + under_way * reserve <= cap + ADMISSION_SLACK
            )
            self.write_line(
                {
                    "household": sid,
                    "lane": lane,
                    "time": now,
                    "decision": "admit" if ok else "refuse",
                    "finished_spend": spend,
                    "under_way": under_way,
                    "reserve": reserve,
                    "cap": cap,
                },
                "admission-log.jsonl",
            )
            if ok:
                self.state[sid], self.spent[sid] = "running", 0.0
            else:
                self.refused = True
            self.cond.notify_all()
            return ok

    def start_attempt(self) -> float | None:
        """The attempt's start, or None when the lanes have stopped. Waits out a
        pause. The start is taken under the ceiling's lock, so no attempt
        starts after the crossing."""
        with self.cond:
            while self.paused and not self.halted():
                self.cond.wait(timeout=WAIT_SECONDS)
            with self.run.ceiling.lock:
                if (
                    self.stopped
                    or self.run._failed.is_set()
                    or self.run.ceiling.crossed_at is not None
                ):
                    return None
                return clock()

    def end_attempt(
        self,
        sid: str,
        label: str,
        n: int,
        start: float,
        record: dict,
        last: bool,
        deadline: bool = False,
        retained: list[Attempt] | None = None,
    ) -> Attempt:
        """The attempt's end. A class decided without the host evidence acts at
        once: an operator failure pauses the lanes, a harness failure stops
        them, before any other attempt can start; so does an attempt
        abandoned at its deadline."""
        with self.cond:
            end = clock()
            self.spent[sid] += attempt_cost(record, saved=False)
            attempt = Attempt(label, n, start, end, record)
            if retained is not None:
                retained.append(attempt)  # recovery owns it before any event I/O
            cls, detail = classify(record, start, end, None)
            if cls in EARLY:
                attempt.cls, attempt.detail = cls, detail
            if cls == "operator":
                self.paused, self.paused_at = True, clock()
            if cls == "harness" or deadline:
                self.stopped = True
            if last:
                self.state[sid] = "settling"
            self.cond.notify_all()
            if cls == "operator":
                self.event(
                    "pause", f"{label}/{sid} attempt {n}: {detail}", at=self.paused_at
                )
            if cls == "harness":
                self.event(
                    "stop",
                    f"{label}/{sid}: a request class on the first request ({detail})",
                    cause="harness",
                )
            if deadline:
                self.event(
                    "stop",
                    f"{label}/{sid} attempt {n} ran past the attempt deadline "
                    f"of {ATTEMPT_DEADLINE:.0f} s",
                    cause="deadline",
                )
        return attempt

    def settle(self, sid: str, done: list[Attempt]) -> None:
        """Each attempt's class once the host evidence for the pass is in."""
        last = max(a.end for a in done)
        host = self.run.host
        host.wait_settled(last)
        host.refresh(after=last)
        stop = None
        for a in done:
            cls, detail = classify(a.record, a.start, a.end, host)
            if a.cls and a.cls != cls:
                raise RuntimeError(f"{a.label}/{sid}: class {a.cls} became {cls}")
            a.cls, a.detail, a.settled = cls, detail, True
            a.reason = (
                f"{detail}: {host.describe(a.start, a.end)}"
                if cls == "host"
                else detail
            )
            status = a.record.get("status")
            if cls == "inconclusive" and status in ("provider_error", "harness_error"):
                key = f"{status}: {error_class(a.record) or a.record.get('error')}"
                with self.cond:
                    seen = self.inconclusive.setdefault(key, [])
                    if sid not in seen:
                        seen.append(sid)
                    if len(seen) > INCONCLUSIVE_STOP and stop is None:
                        stop = f"{key} ended runs in {len(seen)} households"
        if stop:
            self.stop(stop, cause="inconclusive")

    def converse(self, sid: str, label: str, n: int) -> tuple[dict, bool]:
        """(the attempt's record, whether it was abandoned). The conversation
        runs in a thread of its own. One that raises leaves a harness-error
        record with the spend it counted; one still running at
        ATTEMPT_DEADLINE is abandoned with a harness-error record holding
        the spend so far, ends `budget_stop` at its next turn, and writes
        nothing."""
        profile = self.profiles[label]
        variables = self.run.board["variables"][sid]
        features = frozenset(profile.tool_features)
        spend = AttemptSpend(self.run.ceiling)

        def tool_call(arguments):
            if not profile.uses_calculator:
                raise RuntimeError(f"{self.model}/{label}: no calculator is offered")
            message = (
                pilot.tool_call_frame(features, arguments) if features else arguments
            )
            return self.pool.call(message)

        box: dict = {}

        def work():
            try:
                box["record"] = self.run.converse(self, sid, label, tool_call, spend)
            except Exception as error:  # an attempt that left no record of its own
                box["error"] = error

        thread = threading.Thread(
            target=work, name=f"{self.model}-{sid}-{label}-{n}", daemon=True
        )
        thread.start()
        thread.join(timeout=ATTEMPT_DEADLINE)
        if thread.is_alive():
            spent = spend.abandon()
            with self.cond:
                self.abandoned.append(
                    {
                        "household": sid,
                        "arm": label,
                        "attempt": n,
                        "spend": spend,
                        "thread": thread,
                        "logged": 0.0,
                    }
                )
            error = AttemptDeadline(
                f"past the attempt deadline of {ATTEMPT_DEADLINE:.0f} s"
            )
            record = pilot.harness_error_record(sid, variables, profile, error)
            record["totals"]["cost_usd"] = spent
            return record, True
        if "error" in box:
            record = pilot.harness_error_record(sid, variables, profile, box["error"])
            record["totals"]["cost_usd"] = spend.spent_usd
            return record, False
        return box["record"], False

    def log_late(self, final: bool = False) -> None:
        """A `late-cost` event for each abandoned attempt that has ended (or,
        at the end of the run, for each one still running) with spend after
        its deadline not yet logged."""
        with self.cond:
            pending = list(self.abandoned)
        for item in pending:
            ended = not item["thread"].is_alive()
            late = item["spend"].late_usd
            if (ended or final) and late > item["logged"]:
                self.event(
                    "late-cost",
                    f"{item['arm']}/{item['household']} attempt {item['attempt']}: "
                    "spend after its deadline",
                    household=item["household"],
                    arm=item["arm"],
                    attempt=item["attempt"],
                    cost_usd=late - item["logged"],
                )
                item["logged"] = late
            if ended:
                with self.cond:
                    self.abandoned.remove(item)

    def ensure_pool(self, startup: bool = False) -> bool:
        """The model's pool, started again if it has lost every worker; False
        if it cannot be."""
        with self._pool_lock:
            if self.halted():
                return False
            if (
                self.pool is not None
                and self.pool.counters()["lost"] < self.run.workers
            ):
                return True
            old = self.pool
            start, outcome = clock(), "failed"
            if not startup:
                self.event(
                    "setup-start",
                    "engine pool restart",
                    at=start,
                    phase="restart",
                    start=start,
                )
            try:
                try:
                    self.pool = self.run.pool_factory(self)
                except RuntimeError as error:
                    self.run.say(
                        f"{self.model}: the engine pool did not start: {error}"
                    )
                    return False
                if old is not None:
                    self.run.say(
                        f"{self.model}: the engine pool lost every worker; "
                        "started again"
                    )
                    old.close()
                outcome = "stopped" if self.halted() else "ready"
                return outcome == "ready"
            finally:
                if not startup:
                    self.event(
                        "setup-end",
                        "engine pool restart",
                        phase="restart",
                        start=start,
                        outcome=outcome,
                    )

    def replace(self, sid: str, lane: int, previous: Attempt, entries: list) -> None:
        """Save the attempt a rerun replaces, before the rerun."""
        folder = self.households_dir[previous.label] / "attempts"
        name = f"{sid}-{previous.n}.json"
        sha = write_json(folder / name, previous.record)
        entries.append(
            {
                "n": previous.n,
                "file": f"attempts/{name}",
                "sha256": sha,
                "status": previous.record.get("status"),
                "class": previous.cls,
                "reason": previous.reason,
            }
        )
        self.attempt_line(sid, lane, previous, sha)

    def passes(
        self, sid: str, lane: int, attempts: dict, entries: dict, in_flight: Path
    ) -> None:
        """The household's arms in its drawn order, then its reruns in passes,
        each pass classed once its host evidence is in."""
        todo = [(1, label) for label in self.orders[sid]]
        while todo:
            done: list[Attempt] = []
            for i, (n, label) in enumerate(todo):
                if not self.ensure_pool():
                    if not self.halted():
                        self.stop("the engine pool could not be started again", "pool")
                    break
                start = self.start_attempt()
                if start is None:
                    break
                if n > 1:
                    self.replace(sid, lane, attempts[label][-1], entries[label])
                record, abandoned = self.converse(sid, label, n)
                a = self.end_attempt(
                    sid,
                    label,
                    n,
                    start,
                    record,
                    i == len(todo) - 1,
                    abandoned,
                    retained=attempts[label],
                )
                done.append(a)
                write_json(in_flight / f"{label}-{n}.json", record)
                self.run.say(
                    f"{self.model} lane {lane} {sid} {label} #{n}: "
                    f"{record.get('status')} ${attempt_cost(record, saved=False):.4f} "
                    f"(total ${self.run.ceiling.spent_usd:.2f})"
                )
            if not done:
                break
            self.settle(sid, done)
            cut = len(done) < len(todo)
            todo = (
                []
                if cut or self.halted()
                else [
                    (a.n + 1, a.label)
                    for a in done
                    if a.n <= MAX_RERUNS and a.cls in RERUN
                ]
            )
            with self.cond:
                self.state[sid] = "running" if todo else "finished"
                self.cond.notify_all()

    def run_household(self, sid: str, lane: int) -> bool:
        """One household; False when the runner failed part way. Then every
        model stops, and the attempts that ended are classed (as `unsettled`
        when their host evidence cannot be read) and written before the lane
        ends."""
        attempts: dict[str, list[Attempt]] = {label: [] for label in self.orders[sid]}
        entries: dict[str, list[dict]] = {label: [] for label in self.orders[sid]}
        in_flight = self.folder / "in-flight" / sid
        failure = None
        try:
            self.passes(sid, lane, attempts, entries, in_flight)
        except Exception as error:
            self.run._failed.set()  # block starts while records are recovered
            failure = (
                f"runner error on {self.model} lane {lane} ({sid}): "
                f"{type(error).__name__}: {error}"
            )
            self.run.say(traceback.format_exc())
            pending = [a for mine in attempts.values() for a in mine if not a.settled]
            if pending:
                try:
                    self.settle(sid, pending)
                except Exception as again:
                    self.run.say(traceback.format_exc())
                    for a in pending:
                        a.cls, a.settled = "unsettled", True
                        a.detail = a.reason = (
                            f"unsettled: {type(again).__name__}: {again}"
                        )
        for label, mine in attempts.items():
            if mine and not mine[-1].logged:
                final = mine[-1]
                try:
                    sha = write_json(
                        self.households_dir[label] / f"{sid}.json",
                        {
                            **final.record,
                            "attempts": [
                                entry
                                for entry in entries[label]
                                if entry["n"] < final.n
                            ],
                        },
                    )
                    self.attempt_line(sid, lane, final, sha)
                except Exception as error:  # the other arms still get written
                    self.run._failed.set()
                    failure = failure or (
                        f"runner error writing {self.model} lane {lane} ({sid}): "
                        f"{type(error).__name__}: {error}"
                    )
                    self.run.say(traceback.format_exc())
        if failure is not None:
            self.run.stop_all(failure, cause="runner-error")
        with self.cond:
            self.state[sid] = "finished"
            self.cond.notify_all()
        if failure is None:
            shutil.rmtree(in_flight, ignore_errors=True)
        return failure is None

    def lane(self, lane: int) -> None:
        try:
            for sid in self.households(lane):
                if not self.admit(sid, lane) or not self.run_household(sid, lane):
                    return
        except Exception as error:  # a runner defect: every model stops
            self.run.say(traceback.format_exc())
            self.run.stop_all(
                f"runner error on {self.model} lane {lane}: "
                f"{type(error).__name__}: {error}",
                cause="runner-error",
            )

    def manifest(self) -> dict:
        board, design = self.run.board, self.run.design
        pe3 = self.profiles[self.run.stage.calculator_label]
        first = sorted(board["scenarios"])[0]

        def timeout(profile):
            built = pilot.build_initial_request(
                board["scenarios"][first], board["variables"][first], profile
            )
            value = built[1].get("timeout")
            return (
                max(float(value or 0), pilot.WEB_REQUEST_TIMEOUT_SECONDS)
                if profile.uses_web
                else value
            )

        board_path = Path(design["board"])
        return {
            "design_sha256": self.run.design_sha256,
            "started_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "git_head": checkout_git("rev-parse", "HEAD"),
            "git_dirty": bool(checkout_git("status", "--porcelain")),
            "script_sha256": sha256_file(Path(__file__)),
            "harness_sha256": sha256_file(Path(pilot.__file__)),
            "treatment_commit": TREATMENT_COMMIT,
            "versions": pilot._versions(),
            "fix_module": str(pilot.FIX_MODULE.relative_to(pilot.ROOT)),
            "fix_module_sha256": sha256_file(pilot.FIX_MODULE),
            "board": str(board_path),
            "board_engine": f"policyengine-us {pilot.board_engine(board_path)}",
            "board_reference_sha256": sha256_file(board_path / "reference_outputs.csv"),
            "model": self.model,
            "model_id": pe3.model_id,
            "api": pe3.api,
            "answer_contract": pe3.contract,
            "prompt_version": PROMPT_VERSION,
            "prompt_wording_sha256": pilot.prompt_wording_sha256(pe3),
            "request_timeout_seconds": timeout(pe3),
            "turn_cap": pilot.TOOL_TURN_CAP,
            "max_calculations_per_turn": pilot.MAX_CALCULATIONS_PER_TURN,
            "tool_timeout_seconds": pilot.TOOL_TIMEOUT_SECONDS,
            "arms": {
                label: {
                    "arm": arm_string(label),
                    "features": sorted(self.profiles[label].tool_features),
                }
                for label in self.labels
            },
            "arm_settings": {
                label: {
                    "tool_notice_sha256": hashlib.sha256(
                        profile.notice.encode()
                    ).hexdigest(),
                    **pilot.profile_treatment(profile),
                    "tool_version": profile.tool_version,
                    "request_timeout_seconds": timeout(profile),
                    **(
                        {
                            "web_search_tool": pilot.web_search_tool(profile),
                            "benchmark_search_rule": profile.benchmark_search_rule,
                            "web_timeouts_retried": False,
                            "search_usd_per_1k": pilot.SEARCH_USD_PER_1K[
                                profile.provider
                            ],
                        }
                        if self.run.stage.kind == "web"
                        else {}
                    ),
                }
                for label, profile in self.profiles.items()
            },
            "folders": {
                label: str(path) for label, path in self.households_dir.items()
            },
            "cap_usd": self.cap,
            "reserve_usd": self.reserve,
            "overall_cap_usd": float(design["overall_cap"]),
            "ceiling_usd": self.run.ceiling.budget_usd,
            "december": {
                "from": DECEMBER_FROM,
                "cap_usd": self.december_cap,
                "reserve_usd": self.december_reserve,
                "overall_cap_usd": float(design["december"]["overall_cap"]),
                "ceiling_usd": self.run.ceiling.december_usd,
            },
            "spent_before_usd": float(design["spent_before"]),
            "lanes": {lane: self.households(lane) for lane in (1, 2)},
            "no_scored_output": sorted(self.run.no_output),
            "workers": self.run.workers,
            "attempt_deadline_seconds": ATTEMPT_DEADLINE,
            "anchor_seconds": ANCHOR_SECONDS,
            "anchor_command": list(design["anchor_command"]),
        }

    def summary(self) -> dict:
        from confirmatory_no_tools import _board_input, saved_exists, saved_json_paths

        records = []
        for label, folder in self.households_dir.items():
            for path in saved_json_paths(folder):
                records.append(_board_input(path, lambda: json.loads(path.read_text())))
        lines = []
        path = self.folder / "run-log.jsonl"
        if saved_exists(path):
            lines = _board_input(
                path,
                lambda: [
                    json.loads(x) for x in path.read_text().splitlines() if x.strip()
                ],
            )
        attempts = [x for x in lines if "event" not in x]
        count: dict[str, int] = {}
        for x in attempts:
            count[x["class"]] = count.get(x["class"], 0) + 1
        return {
            "finished_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "model": self.model,
            "households_finished": sorted(
                h for h, s in self.state.items() if s == "finished"
            ),
            "refused": self.refused,
            "stopped": self.stopped,
            "spent_usd": sum(self.spent.values()),
            "final_records": len(records),
            "attempts": len(attempts),
            "classes": dict(sorted(count.items())),
            "events": [x for x in lines if "event" in x],
            "tool_pool": self.pool.counters() if self.pool is not None else None,
            "abandoned_running": len(self.abandoned),
        }


# ---------------------------------------------------------------- the run


def default_pool(lanes: Lanes):
    return pilot.ToolPool(
        size=lanes.run.workers,
        board=Path(lanes.run.design["board"]),
        tool_features=frozenset(),
    )


def default_completion(profile: pilot.ModelProfile):
    from litellm import completion, responses

    return responses if profile.api == "responses" else completion


class Run:
    """The chosen stage's models and lanes, host log and whole-run ceiling."""

    def __init__(
        self,
        design: dict,
        workers: int | None = None,
        models: tuple[str, ...] | None = None,
        converse: Callable = converse_with_harness,
        pool_factory: Callable = default_pool,
        completion_for: Callable = default_completion,
        host_factory: Callable | None = None,
        out=sys.stdout,
        *,
        design_sha256: str,
    ):
        self.design, self.out = design, out
        self.design_sha256 = design_sha256
        self.stage = stage_for(design)
        self.workers = int(design["workers"]) if workers is None else workers
        self.converse, self.pool_factory = converse, pool_factory
        self.completion_for = completion_for
        self.host_factory = host_factory or (lambda folder: HostLog(folder))
        self._say_lock = threading.Lock()
        self.master = master_seed(design["frozen_sha256"])
        self.draw_order = list(design["draw_order"])
        # The lanes key state, spend and records by household id.
        if len(set(self.draw_order)) != len(self.draw_order):
            raise ValueError("draw_order repeats a household")
        board_path = Path(design["board"])
        pilot.set_stated_engine(pilot.board_engine(board_path))
        self.board = pilot.load_board(board_path)
        scored = {str(s) for s in self.board["scored"]["scenario_id"]}
        self.no_output = {sid for sid in self.draw_order if sid not in scored}
        self.ceiling = Ceiling(
            float(design["overall_cap"]) + CEILING_MARGIN,
            float(design["spent_before"]),
            float(design["december"]["overall_cap"]) + CEILING_MARGIN,
        )
        self.models = tuple(models or self.stage.models)
        self.lanes = {
            model: Lanes(
                self,
                model,
                self.stage.arms_for(model),
                design[self.stage.folder_key_for(model)],
            )
            for model in self.models
        }
        self.host: HostLog | None = None
        self._ceiling_written = False
        self.interrupts = 0
        self.signalled: int | None = None  # set by the signal handler alone
        self._interrupted = False
        self._sampler_stopped = False
        self._failed = threading.Event()  # recovery blocks starts before stop I/O
        self._anchor_head = chain_seed(design["frozen_sha256"], "", "anchors.jsonl")
        self._anchored = -math.inf
        self._pushing = threading.Lock()
        self._next_anchor = -math.inf
        self._push: threading.Thread | None = None
        self._push_error: OSError | None = None
        self._push_pending: dict | None = None
        self._last_push_outcome: str | None = None
        self._runner_error_stops: list[str] = []
        self._unwritten_events: list[str] = []

    def say(self, text: str) -> None:
        with self._say_lock:
            print(text, file=self.out, flush=True)

    def stop_all(
        self, reason: str, cause: str, kind: str = "stop", at: float | None = None
    ) -> None:
        # A runner-error stop leaves the stage's record incomplete: main exits 1.
        if cause == "runner-error":
            self._runner_error_stops.append(reason)
        # Set every state before the first fallible write; notify even if a
        # disk error prevents a model's event from being recorded.
        for lanes in self.lanes.values():
            with lanes.cond:
                lanes.stopped = True
                lanes.cond.notify_all()
        # A failed event append is a gap in the stage's record: main exits 1.
        # A console line that fails after its event was appended is not.
        for lanes in self.lanes.values():
            event_written = False
            try:
                lanes.write_event(kind, reason, at, cause=cause)
                event_written = True
                self.say(f"{lanes.model}: {kind} ({reason})")
            except Exception as error:
                if not event_written:
                    self._unwritten_events.append(
                        f"{lanes.model}: its {kind} event ({cause}) was not "
                        f"written: {type(error).__name__}: {error}"
                    )
                self.say(traceback.format_exc())

    # Anchors: the logs' chain heads, written and pushed outside the run.

    def _check_push_error(self) -> None:
        with self._pushing:
            error = self._push_error
        if error is not None:
            raise OSError(
                f"anchor push outcome could not be recorded: {error}"
            ) from error

    def anchor_due(self) -> bool:
        self._check_push_error()
        with self._pushing:
            return clock() >= self._next_anchor

    def anchor(self, wait: bool = False, push: bool = True) -> None:
        """Every log's chain head to `anchors.jsonl`, itself a chain, then the
        design's anchor command on a synced snapshot, in the background (one
        current worker at a time; an anchor whose push would wait is written
        but not pushed until the next). A snapshot is a copy, not a record,
        and its path is unique even if a push thread has to be abandoned.
        Each push's result goes to `anchor-pushes.jsonl`."""
        runs = Path(self.design["runs"])
        line = {
            "time": clock(),
            "models": {
                model: {**lanes.heads(), "manifest": lanes.manifest_sha256}
                for model, lanes in self.lanes.items()
            },
            "host-log.jsonl": self.host.heads() if self.host is not None else None,
            "prev": self._anchor_head,
        }
        text = json.dumps(line)
        with (runs / "anchors.jsonl").open("a") as handle:
            handle.write(text + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self._anchor_head, self._anchored = line_sha(text), clock()
        with self._pushing:
            self._next_anchor = self._anchored + ANCHOR_SECONDS
        if not push:
            return  # a push-log failure still leaves the final local heads
        if self._push is not None and self._push.is_alive():
            if not wait:
                return
            self._join_push()
        snapshot = runs / f"anchors.{self._anchor_head}.push-snapshot.jsonl"
        write_whole(snapshot, (runs / "anchors.jsonl").read_bytes())
        with self._pushing:
            self._push_pending = {
                "anchor": self._anchor_head,
                "anchor_time": line["time"],
                "started": clock(),
            }
            self._last_push_outcome = None
        self._push = threading.Thread(
            target=self._push_anchor,
            args=(self._anchor_head, line["time"]),
            daemon=True,
        )
        self._push.start()
        if wait:
            self._join_push()

    def _join_push(self) -> None:
        """Bound the thread join and retire its outcome if it cannot end.
        Its command may survive; the helper's lock and prefix check protect
        the clone. Waiting for _pushing still assumes a responsive filesystem."""
        self._push.join(timeout=ANCHOR_PUSH_TIMEOUT + KILL_GRACE + 30)
        if self._push.is_alive():
            with self._pushing:
                pending = self._push_pending
            if pending is not None:
                self._record_push(
                    {
                        **pending,
                        "ended": clock(),
                        "outcome": "error",
                        "returncode": None,
                        "output": (
                            "the anchor push thread did not end after its "
                            "time limit; its command may still be running"
                        ),
                    }
                )
        self._check_push_error()

    def _record_push(self, line: dict) -> None:
        """Claim one outcome under the push lock; a late worker cannot repeat it.
        The lock covers writing and fsync, so a wedged filesystem can delay
        supervision and retirement beyond the thread join's bound."""
        with self._pushing:
            pending = self._push_pending
            if pending is None or pending["anchor"] != line["anchor"]:
                return
            self._push_pending = None
            self._last_push_outcome = line["outcome"]
            if line["outcome"] != "success":
                self._next_anchor = min(self._next_anchor, line["ended"] + ANCHOR_RETRY)
            try:
                path = Path(self.design["runs"]) / "anchor-pushes.jsonl"
                with path.open("a") as handle:
                    handle.write(json.dumps(line) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
            except OSError as error:
                # A daemon's exception must reach the supervisor or final join.
                self._push_error = self._push_error or error
                return
        if line["outcome"] != "success":
            self.say(
                f"the anchor push failed ({line['outcome']}, "
                f"{line['returncode']}): {line['output']}"
            )

    @staticmethod
    def _anchor_environment(environ) -> dict[str, str]:
        """The anchor command's environment: this process's, less every
        variable whose name starts with PYTHON. A runner started with -I
        ignores them, but its child would not: they can restore options the
        gate refuses (-OO, -i, -W error) or run other code before the helper
        (PYTHONPATH, PYTHONUSERBASE). Every other variable stays, since the
        preflight's Git reads run with them (anchor_clone_problems drops only
        GIT_CONFIG, which no Git command of the helper reads, and turns lazy
        fetching off) and Git and ssh need HOME, PATH, SSH_AUTH_SOCK and GIT_*
        to push. HOME also
        locates the default user site, which an interpreter whose user site
        is on loads before the helper unless -I, -s or -S stops it."""
        return {
            key: value for key, value in environ.items() if not key.startswith("PYTHON")
        }

    def _push_anchor(self, head: str, anchor_time: float) -> None:
        """Push one immutable snapshot and record its bounded command's outcome."""
        runs = Path(self.design["runs"])
        command = [str(x) for x in self.design["anchor_command"]]
        command.append(str(runs / f"anchors.{head}.push-snapshot.jsonl"))
        with self._pushing:
            pending = self._push_pending
            if pending is None or pending["anchor"] != head:
                return
            started = pending["started"] = clock()
        try:
            child = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
                env=self._anchor_environment(os.environ),
            )
            try:
                stdout, stderr = child.communicate(timeout=ANCHOR_PUSH_TIMEOUT)
                outcome = "success" if child.returncode == 0 else "failed"
            except subprocess.TimeoutExpired:
                # The command is a session leader: git and ssh share its group.
                # Killing just the command leaves its push running after timeout.
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    stdout, stderr = child.communicate(timeout=KILL_GRACE)
                except subprocess.TimeoutExpired as error:
                    for pipe in (child.stdout, child.stderr):
                        if pipe is not None:
                            pipe.close()
                    stdout, stderr = error.output or b"", error.stderr or b""
                    if isinstance(stdout, bytes):
                        stdout = stdout.decode(errors="replace")
                    if isinstance(stderr, bytes):
                        stderr = stderr.decode(errors="replace")
                    stderr += "\npipes were held open after the kill"
                outcome = "timeout"
            code, text = child.returncode, (stdout + stderr)[-2000:]
        except (OSError, subprocess.SubprocessError) as error:
            code, outcome, text = None, "error", f"{type(error).__name__}: {error}"
        ended = clock()
        line = {
            "anchor": head,
            "anchor_time": anchor_time,
            "started": started,
            "ended": ended,
            "outcome": outcome,
            "returncode": code,
            "output": text,
        }
        self._record_push(line)

    # The main loop's work.

    def watch(self, anchor: bool = True) -> None:
        """The ceiling's events, an interrupt, a dead sampler, resumes after
        operator pauses, late spend and the anchors."""
        crossed = self.ceiling.crossed_at
        if crossed is not None and not self._ceiling_written:
            self._ceiling_written = True
            reason = (
                f"total spend ${self.ceiling.spent_usd:.2f} reached the hard ceiling "
                f"${self.ceiling.ceiling_at(crossed):.2f}"
            )
            self.stop_all(reason, "ceiling", kind="ceiling", at=crossed)
        if self.signalled is not None and not self._interrupted:
            self._interrupted = True
            self.say(
                f"signal {self.signalled}: stopping every model's lanes; "
                "the conversations under way finish"
            )
            self.stop_all(f"operator stop (signal {self.signalled})", "interrupt")
        dead = self.host.dead() if self.host is not None else None
        if dead and not self._sampler_stopped:
            self._sampler_stopped = True
            self.stop_all(f"the host log stopped: {dead}", "sampler")
        for lanes in self.lanes.values():
            path = lanes.folder / "RESUME.json"
            if not path.exists():
                continue
            try:
                note = json.loads(path.read_text())
            except (OSError, ValueError):
                continue  # still being written
            stamp = f"{time.time():.3f}"
            if lanes.resume(
                note.get("note") or "resumed", float(note.get("time") or 0.0)
            ):
                path.rename(lanes.folder / f"resume-{stamp}.json")
            else:
                # Written before the pause it would end, or with no pause.
                path.rename(lanes.folder / f"resume-ignored-{stamp}.json")
                self.say(f"{lanes.model}: a resume written before any pause, ignored")
        for lanes in self.lanes.values():
            lanes.log_late()
        if anchor and self.anchor_due():
            self.anchor()

    def execute(self) -> list[str]:
        """Run the stage; what its record lacks at the end (incomplete_records).
        An exception still ends it, after cleanup, with no list."""
        runs = Path(self.design["runs"])
        starting, threads = {}, []
        setup_open = set()
        try:
            self.host = self.host_factory(runs / "host")
            ready, failures = {}, {}
            startup = clock()
            for lanes in self.lanes.values():
                lanes.event(
                    "setup-start",
                    "run startup",
                    at=startup,
                    phase="startup",
                    start=startup,
                )
                setup_open.add(lanes.model)
            for model, lanes in self.lanes.items():
                self.watch(anchor=False)
                representative = lanes.profiles[self.stage.calculator_label]
                if representative.uses_web and representative.provider == "gemini":
                    pilot.allow_gemini_search_with_functions()
                lanes.completion = self.completion_for(representative)
                stamp = time.strftime("%Y-%m-%dT%H%M%SZ", time.gmtime())
                lanes.manifest_sha256 = write_json(
                    lanes.folder / f"manifest-{stamp}.json", lanes.manifest(), indent=2
                )
                # A model whose lanes never decide still has both logs.
                for name in ("run-log.jsonl", "admission-log.jsonl"):
                    (lanes.folder / name).touch()

            def start_pool(model, lanes):
                try:
                    ready[model] = lanes.ensure_pool(startup=True)
                except Exception as error:
                    failures[model] = error
                    self._failed.set()

            for model, lanes in self.lanes.items():
                self.watch()
                if lanes.halted():
                    continue
                starting[model] = threading.Thread(
                    target=start_pool, args=(model, lanes), daemon=True
                )
                starting[model].start()
            while any(t.is_alive() for t in starting.values()):
                self.watch()
                for thread in starting.values():
                    thread.join(timeout=0.5 / len(starting))
            self.watch()
            for model, lanes in self.lanes.items():
                outcome = (
                    "failed"
                    if model in failures
                    else "stopped"
                    if lanes.halted()
                    else "ready"
                    if ready.get(model)
                    else "failed"
                )
                lanes.event(
                    "setup-end",
                    "run startup",
                    phase="startup",
                    start=startup,
                    outcome=outcome,
                )
                setup_open.discard(model)
                if outcome == "failed" and model not in failures:
                    lanes.stop("the engine pool could not be started", "pool")
            if failures:
                raise next(iter(failures.values()))
            threads = []
            for model, lanes in self.lanes.items():
                for lane in (1, 2):
                    self.watch()
                    with lanes.cond:
                        if lanes.halted() or self.signalled is not None:
                            continue
                        thread = threading.Thread(
                            target=lanes.lane,
                            args=(lane,),
                            name=f"{model}-{lane}",
                            daemon=True,
                        )
                        thread.start()
                        threads.append(thread)
            while any(t.is_alive() for t in threads):
                self.watch()
                for t in threads:
                    t.join(timeout=0.5 / len(threads))
            self.watch()
        except Exception as error:
            self._failed.set()
            # Supervisors finish their bounded attempts and recovery before
            # the ledger, host and final anchor can close underneath them.
            for lanes in self.lanes.values():
                with lanes.cond:
                    lanes.cond.notify_all()
            for thread in [*starting.values(), *threads]:
                while thread.is_alive():
                    thread.join(timeout=WAIT_SECONDS)
                    try:
                        self.watch(anchor=False)
                    except Exception:
                        self.say(traceback.format_exc())
            for model in setup_open:
                try:
                    self.lanes[model].event(
                        "setup-end",
                        "run startup",
                        phase="startup",
                        start=startup,
                        outcome="failed",
                    )
                except Exception:
                    self.say(traceback.format_exc())
            self.stop_all(
                f"runner error: {type(error).__name__}: {error}", "runner-error"
            )
            raise
        finally:
            self.finish()
        return self.incomplete_records()

    def finish(self) -> None:
        """One join deadline, then close pools and host before closing the
        ledger. Its final late costs, crossings and signals precede the last
        anchor. An unresolved request makes future spend unknowable: record
        it explicitly, with a runner-error stop, rather than claim it settled.
        Retry the final push up to three times per set of heads, waiting
        ANCHOR_RETRY after each failed try ends. Then ignore signals and check
        once more for a first signal needing coverage. Signals during the
        resulting re-anchoring are ignored, including a second interrupt."""
        errors = []

        def attempt(work):
            try:
                work()
                return True
            except Exception as error:
                errors.append(error)
                self._failed.set()
                self.say(traceback.format_exc())
                self.stop_all(
                    f"runner error during cleanup: {type(error).__name__}: {error}",
                    "runner-error",
                )
                return False

        until = time.monotonic() + LATE_JOIN
        for lanes in self.lanes.values():
            for item in list(lanes.abandoned):
                while item["thread"].is_alive() and time.monotonic() < until:
                    item["thread"].join(
                        timeout=min(WAIT_SECONDS, max(0.0, until - time.monotonic()))
                    )
                    attempt(lambda: self.watch(anchor=False))
        for lanes in self.lanes.values():
            if lanes.pool is not None:
                attempt(lanes.pool.close)
        if self.host is not None:
            attempt(self.host.close)
        pending = []
        for lanes in self.lanes.values():
            with lanes.cond:
                pending.extend({**item, "lanes": lanes} for item in lanes.abandoned)
        unresolved = self.ceiling.close(pending)
        for lanes in self.lanes.values():
            attempt(lambda: lanes.log_late(final=True))
        for item in unresolved:
            attempt(
                lambda: item["lanes"].event(
                    "late-unresolved",
                    "request unresolved when the ledger closed; "
                    "future spend is unrecorded",
                    household=item["household"],
                    arm=item["arm"],
                    attempt=item["attempt"],
                    outcome="unresolved-at-ledger-close",
                    counted_usd=item["spend"].spent_usd + item["spend"].late_usd,
                )
            )
        if unresolved:
            self._failed.set()
            self.stop_all(
                f"{len(unresolved)} abandoned requests unresolved at ledger close; "
                "future spend is unrecorded",
                "runner-error",
            )
        # A first signal can also arrive while the final push is running.
        while True:
            attempt(lambda: self.watch(anchor=False))
            for lanes in self.lanes.values():
                stamp = time.strftime("%Y-%m-%dT%H%M%SZ", time.gmtime())
                attempt(
                    lambda: write_json(
                        lanes.folder / f"run-summary-{stamp}.json",
                        lanes.summary(),
                        indent=2,
                    )
                )
            for push_try in range(FINAL_PUSH_TRIES):
                if push_try:
                    time.sleep(ANCHOR_RETRY)
                if not attempt(lambda: self.anchor(wait=True)):
                    attempt(lambda: self.watch(anchor=False))
                    # The error handler appended stops after that snapshot. Keep
                    # them covered locally even if pushing cannot be recorded.
                    try:
                        self.anchor(push=False)
                    except Exception as error:
                        errors.append(error)
                        self.say(traceback.format_exc())
                    break
                if self._last_push_outcome == "success":
                    break
            if self.signalled is not None and not self._interrupted:
                continue
            self._ignore_signals()
            if self.signalled is not None and not self._interrupted:
                continue
            break
        if errors:
            raise errors[0]

    def incomplete_records(self) -> list[str]:
        """What the stage's record lacks at its end: main exits 1 when
        anything is listed. Each runner-error stop, each host record missing,
        unreadable, changed since the runner wrote it or not as the report's
        host rules read it (host_record_gaps), each stop event whose run-log
        append failed, a final push that never succeeded, and each model's
        in-flight entries that were not cleared."""
        from confirmatory_no_tools import saved_children

        gaps = [f"a runner-error stop: {reason}" for reason in self._runner_error_stops]
        # finish closes the host before its final anchor, and close marks the log
        # closed under its lock after its own last sample, so no row lands after
        # it: these are the heads the final anchor carries.
        host_gaps = (
            host_record_gaps(
                self.host.folder, self.host.heads(), self.host.record_sha256
            )
            if self.host is not None
            else []
        )
        if host_gaps:
            gaps.extend(host_gaps)
        if self._unwritten_events:
            gaps.extend(self._unwritten_events)
        if self._last_push_outcome != "success":
            gaps.append(
                "no successful final anchor push was recorded (last outcome "
                f"{self._last_push_outcome}): the analysis records that as a "
                "deviation, and a web stage can't start on a calculator stage "
                "without it (see anchor-pushes.jsonl)"
            )
        for lanes in self.lanes.values():
            try:
                in_flight_left = saved_children(lanes.folder / "in-flight")
            except ValueError as error:
                gaps.append(
                    f"{lanes.model}: the in-flight folder cannot be read: {error}"
                )
                continue
            if in_flight_left:
                names = ", ".join(sorted(path.name for path in in_flight_left))
                gaps.append(
                    f"{lanes.model}: in-flight still holds {names}; "
                    "a household's in-flight record was not cleared"
                )
        return gaps

    def _ignore_signals(self) -> None:
        """Close signal delivery before the last check; the process is ending."""
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)

    def interrupt(self, signum, frame) -> None:
        """The signal handler. It only notes the signal; the main loop stops
        every model's lanes. A second signal exits at once while this handler
        is installed; cleanup ignores signals before its final check."""
        self.interrupts += 1
        if self.interrupts > 1:
            os._exit(130)
        self.signalled = signum


# ---------------------------------------------------------------- before a run


def host_power() -> tuple[bool, bool]:
    """(on AC power, lid open)."""
    batt = subprocess.run(
        ["pmset", "-g", "batt"], capture_output=True, text=True
    ).stdout
    lid = subprocess.run(
        ["ioreg", "-r", "-k", "AppleClamshellState", "-d", "1"],
        capture_output=True,
        text=True,
    ).stdout
    return "'AC Power'" in batt, '"AppleClamshellState" = No' in lid


def calculator_evidence(design: dict) -> list[float]:
    """Require a closed calculator stage and return every recorded cost.

    The existing runner's end evidence is a closed host span, a summary for
    every model, empty in-flight inventories, complete attempt records, and
    the final anchor covering all current logs and manifests with a successful
    final push, and this host's clock at or after the final push's end.
    Unresolved requests and unsettled attempts prevent closure.
    A stopped stage may be closed; its confirmatory standing is a report rule.
    """
    from confirmatory_no_tools import (
        read_regular,
        saved_children,
        saved_json_paths,
    )

    root, frozen = Path(design["runs"]), design["frozen_sha256"]

    def document(path):
        value = json.loads(read_regular(path).decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError(f"{path}: expected a JSON object")
        return value

    def attempt_record(path):
        # Calculator archives preserve the harness's original bytes, whose
        # first attempt need not carry an attempts field. The final adds its
        # complete links; the no-tools reader's stronger schema is different.
        data = read_regular(path)
        record = json.loads(data.decode("utf-8"))
        if not isinstance(record, dict) or "prior_attempts" in record:
            raise ValueError(f"{path}: invalid calculator attempt record")
        if "attempts" in record and not isinstance(record["attempts"], list):
            raise ValueError(f"{path}: calculator attempts must be a list")
        totals = record.get("totals")
        if not isinstance(totals, dict):
            raise ValueError(f"{path}: calculator totals must be an object")
        cost = totals.get("cost_usd")
        if isinstance(cost, bool) or not isinstance(cost, (int, float)):
            raise ValueError(f"{path}: calculator cost must be a present number")
        if not math.isfinite(float(cost)) or cost < 0:
            raise ValueError(f"{path}: calculator cost must be finite and nonnegative")
        return record, sha256_bytes(data)

    def lines(path, seed=None):
        texts = read_regular(path).decode("utf-8").splitlines()
        rows, heads = [], [seed]
        for text in texts:
            row = json.loads(text)
            if not isinstance(row, dict) or (
                seed is not None and row.get("prev") != heads[-1]
            ):
                raise ValueError(f"{path}: invalid hash chain")
            rows.append(row)
            heads.append(line_sha(text))
        return rows, heads

    def finite(value):
        if (
            isinstance(value, bool)
            or not isinstance(value, (float, int))
            or not math.isfinite(value)
        ):
            raise ValueError("calculator end evidence holds a nonfinite number")
        return float(value)

    host = document(root / "host" / "host.json")
    if finite(host["end"]) < finite(host["start"]):
        raise ValueError("calculator host log has no closed span")
    _, host_heads = lines(root / "host" / "host-log.jsonl", HOST_SEED)
    anchors_path = root / "anchors.jsonl"
    anchors, anchor_heads = lines(anchors_path, chain_seed(frozen, "", "anchors.jsonl"))
    if not anchors:
        raise ValueError("calculator stage has no final anchor")
    costs, heads_by_model = [], {}
    for model in STAGES["calculator"].models:
        folder = root / model
        if saved_children(folder / "in-flight"):
            raise ValueError(f"{model}: calculator attempts remain in flight")
        summaries = sorted(
            p
            for p in saved_children(folder)
            if p.name.startswith("run-summary-") and p.suffix == ".json"
        )
        if not summaries:
            raise ValueError(f"{model}: calculator stage has no run summary")
        summary = document(summaries[-1])
        if (
            summary.get("model") != model
            or type(summary.get("abandoned_running")) is not int
            or summary["abandoned_running"] != 0
        ):
            raise ValueError(f"{model}: calculator summary leaves a request unresolved")
        datetime.strptime(summary["finished_at_utc"], "%Y-%m-%dT%H:%M:%SZ")
        run_rows, run_heads = lines(
            folder / "run-log.jsonl", chain_seed(frozen, model, "run-log.jsonl")
        )
        admissions, admission_heads = lines(
            folder / "admission-log.jsonl",
            chain_seed(frozen, model, "admission-log.jsonl"),
        )
        if any(
            row.get("event") == "late-unresolved" or row.get("class") == "unsettled"
            for row in run_rows
        ):
            raise ValueError(
                f"{model}: calculator requests are unresolved or unsettled"
            )
        if {
            row["household"] for row in admissions if row.get("decision") == "admit"
        } != set(summary.get("households_finished", [])):
            raise ValueError(
                f"{model}: calculator admitted households have not finished"
            )
        attempts = [row for row in run_rows if "event" not in row]
        inventory = {}
        model_costs, final_count = [], 0
        for label in STAGES["calculator"].model_arms[model]:
            key = STAGES["calculator"].folder_keys[model]
            records = folder / design[key][label] / design["stage"] / "households"
            for path in saved_json_paths(records):
                final_count += 1
                record, digest = attempt_record(path)
                links = record["attempts"]
                if any(
                    not isinstance(link, dict)
                    or type(link.get("n")) is not int
                    or link["n"] != n
                    for n, link in enumerate(links, 1)
                ):
                    raise ValueError(f"{path}: calculator archive links are invalid")
                inventory[(path.stem, label, len(links) + 1)] = (digest, record)
                archives = {
                    p.name: p
                    for p in saved_json_paths(records / "attempts")
                    if p.stem.rsplit("-", 1)[0] == path.stem
                }
                expected = {f"{path.stem}-{n}.json" for n in range(1, len(links) + 1)}
                if set(archives) != expected:
                    raise ValueError(
                        f"{path}: calculator archives differ from final links"
                    )
                for n, link in enumerate(links, 1):
                    archive = archives[f"{path.stem}-{n}.json"]
                    prior, prior_digest = attempt_record(archive)
                    if (
                        link.get("file") != f"attempts/{archive.name}"
                        or link.get("sha256") != prior_digest
                    ):
                        raise ValueError(
                            f"{path}: calculator archive hash or path differs"
                        )
                    inventory[(path.stem, label, n)] = (prior_digest, prior)
            # An archive without a final must not hide a request or its spend.
            finals = {p.stem for p in saved_json_paths(records)}
            for archive in saved_json_paths(records / "attempts"):
                if archive.stem.rsplit("-", 1)[0] not in finals:
                    raise ValueError(f"{archive}: calculator archive has no final")
        seen = set()
        for row in attempts:
            key = (row["household"], row["arm"], row["attempt"])
            if (
                key in seen
                or key not in inventory
                or inventory[key][0] != row.get("sha256")
            ):
                raise ValueError(
                    f"{model}: calculator run log differs from attempt records"
                )
            seen.add(key)
            model_costs.append(attempt_cost(inventory[key][1]))
            if finite(row["end"]) < finite(row["start"]):
                raise ValueError(f"{model}: calculator attempt has not ended")
        if (
            seen != set(inventory)
            or summary.get("attempts") != len(attempts)
            or summary.get("final_records") != final_count
        ):
            raise ValueError(f"{model}: calculator summary or log leaves out attempts")
        costs.extend(model_costs)
        for row in run_rows:
            if row.get("event") == "late-cost":
                late = finite(row["cost_usd"])
                if late < 0:
                    raise ValueError(f"{model}: calculator late spend is negative")
                costs.append(late)
        manifests = sorted(
            p
            for p in saved_children(folder)
            if p.name.startswith("manifest-") and p.suffix == ".json"
        )
        if len(manifests) != 1:
            raise ValueError(f"{model}: calculator stage needs exactly one manifest")
        heads_by_model[model] = {
            "run-log.jsonl": run_heads,
            "admission-log.jsonl": admission_heads,
            "manifest": sha256_bytes(read_regular(manifests[0])),
        }
    for i, anchor in enumerate(anchors):
        if set(anchor.get("models", {})) != set(heads_by_model):
            raise ValueError("calculator anchor does not cover every model")
        covered = [(anchor["host-log.jsonl"], host_heads)]
        for model, heads in heads_by_model.items():
            if anchor["models"][model].get("manifest") != heads["manifest"]:
                raise ValueError(f"{model}: calculator anchor manifest differs")
            covered.extend(
                (anchor["models"][model][name], heads[name])
                for name in ("run-log.jsonl", "admission-log.jsonl")
            )
        for got, heads in covered:
            count = got.get("lines")
            if (
                type(count) is not int
                or not 0 <= count < len(heads)
                or got.get("sha256") != heads[count]
            ):
                raise ValueError("calculator anchor differs from its logs")
            if i == len(anchors) - 1 and count != len(heads) - 1:
                raise ValueError("calculator final anchor omits log lines")
    final_head = anchor_heads[-1]
    pushes, _ = lines(root / "anchor-pushes.jsonl")
    if (
        not pushes
        or pushes[-1].get("anchor") != final_head
        or pushes[-1].get("outcome") != "success"
        or type(pushes[-1].get("returncode")) is not int
        or pushes[-1].get("returncode") != 0
    ):
        raise ValueError("calculator final anchor has no successful final push")
    if finite(pushes[-1]["ended"]) < finite(pushes[-1]["started"]) or finite(
        pushes[-1]["started"]
    ) < finite(anchors[-1]["time"]):
        raise ValueError("calculator final push has invalid times")
    if wall_time() < finite(pushes[-1]["ended"]):
        raise ValueError(
            "this host's clock reads before the calculator final push ended; "
            "the web stage would start before the calculator stage by its records"
        )
    snapshot = root / f"anchors.{final_head}.push-snapshot.jsonl"
    if read_regular(snapshot) != read_regular(anchors_path):
        raise ValueError("calculator final push snapshot differs from its anchors")
    return costs


def web_preflight(design: dict) -> list[str]:
    """Record malformed web designs as refusals before a provider can run."""
    try:
        if not isinstance(design, dict):
            raise ValueError("the design must be an object")
        return _web_preflight(design)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        RecursionError,
        OverflowError,
        RuntimeError,
    ) as error:
        return [f"the web design is malformed: {error}"]


def _web_preflight(design: dict) -> list[str]:
    """The web stage follows its hashed, closed calculator stage and all spend."""
    from confirmatory_no_tools import (
        component,
        exact_spend,
        history,
        listed_is_dir,
        read_regular,
        saved_children,
    )

    problems = []
    if design.get("overall_cap") != WEB_OVERALL_CAP:
        problems.append("the web design's overall_cap must be 270")
    try:
        link = design["calculator"]
        path = Path(link["path"])
        data = read_regular(path)
        if sha256_bytes(data) != link["sha256"]:
            return [*problems, "the calculator design does not hash as recorded"]
        calculator = json.loads(data.decode("utf-8"))
        if not isinstance(calculator, dict) or calculator.get("kind") != "calculator":
            return [*problems, "the linked calculator design's kind must be calculator"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        return [*problems, f"the calculator design cannot be read: {error}"]
    if calculator.get("overall_cap") != CALCULATOR_OVERALL_CAP:
        problems.append("the linked calculator design's overall_cap must be 150")
    problems.extend(f"linked calculator: {p}" for p in rehearsal_problems(calculator))
    problems.extend(f"linked calculator: {p}" for p in stage_start_problems(calculator))
    allocation = allocation_problems(calculator, STAGES["calculator"])
    problems.extend(f"linked calculator: {p}" for p in allocation)
    before_projection = len(problems)
    if not allocation:
        problems.extend(
            f"linked calculator: {p}"
            for p in projection_problems(calculator, STAGES["calculator"])
        )
    projection_passed = not allocation and len(problems) == before_projection
    # The December blocks (d2884): the linked design's shape always, and its
    # rule once its November figures and their projection, which gives D,
    # pass; the web design's rule once the web design's own November figures,
    # projection and December shape pass too. The web design's own shape is
    # checked in _preflight.
    linked_december = december_problems(calculator, STAGES["calculator"])
    problems.extend(f"linked calculator: {p}" for p in linked_december)
    if projection_passed and not linked_december:
        problems.extend(
            f"linked calculator: {p}"
            for p in december_rule_problems(
                calculator, STAGES["calculator"], calculator
            )
        )
        if (
            not allocation_problems(design, STAGES["web"])
            and not projection_problems(design, STAGES["web"])
            and not december_problems(design, STAGES["web"])
        ):
            problems.extend(december_rule_problems(design, STAGES["web"], calculator))
    for field in SHARED_STAGE_FIELDS:
        if field not in calculator or design.get(field) != calculator[field]:
            problems.append(f"web and calculator designs differ in {field}")
    for field in WEB_SCORING_FIELDS:
        if design.get(field) != calculator.get(field):
            problems.append(f"web and calculator designs differ in {field}")
    try:
        roots = [
            Path(design["runs"]).resolve(),
            Path(design["no_tools"]["runs"]).resolve(),
            Path(calculator["runs"]).resolve(),
        ]
        if any(PathIdentity().overlap(roots[0], other) for other in roots[1:]):
            problems.append(
                "the web runs root overlaps the no-tools or calculator runs root"
            )
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        problems.append(f"the web runs roots are invalid: {error}")
    # Each calculator manifest records the sha256 of the design file bytes its
    # stage ran, and calculator.sha256 pins the bytes of the linked design. A
    # linked design edited after its stage ran is not the design that ran, and
    # the report refuses it in check_calculator_manifest_design_binding. The
    # restart binding applied to every registered calculator model refuses it
    # here too, before any provider call. calculator_evidence below separately
    # requires exactly one manifest per model.
    try:
        problems.extend(
            f"linked calculator: {problem}"
            for problem in restart_manifest_problems(
                calculator, STAGES["calculator"], link["sha256"]
            )
        )
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        problems.append(f"the linked calculator manifests cannot be read: {error}")
    try:
        calculator_costs = calculator_evidence(calculator)
        costs = list(calculator_costs)
        no_tools_costs = []
        spec = design["no_tools"]
        for model in saved_children(Path(spec["runs"])):
            if listed_is_dir(model):
                _, saved = history(
                    model
                    / component(spec["folder"])
                    / component(spec["stage"])
                    / "households"
                )
                costs.extend(saved)
                no_tools_costs.extend(saved)
        if type(calculator["spent_before"]) not in (int, float):
            raise ValueError("calculator spent_before must be a nonboolean number")
        calculator_spent_before = float(calculator["spent_before"])
        if not math.isfinite(calculator_spent_before) or calculator_spent_before < 0:
            raise ValueError("calculator spent_before must be finite and nonnegative")
        no_tools_spent = exact_spend(no_tools_costs)
        if calculator_spent_before < no_tools_spent - 1e-6:
            problems.append(
                f"linked calculator spent_before ${calculator_spent_before} is "
                f"below no-tools recorded spend ${no_tools_spent}"
            )
        spent = max(
            exact_spend([calculator_spent_before, *calculator_costs]),
            exact_spend(costs),
        )
        if type(design["spent_before"]) not in (int, float):
            raise ValueError("web spent_before must be a nonboolean number")
        declared = float(design["spent_before"])
        if not 0 <= declared < math.inf or declared < spent - 1e-6:
            problems.append(
                f"web spent_before ${declared} is below no-tools and calculator "
                f"recorded spend ${spent}"
            )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        RecursionError,
        OverflowError,
    ) as error:
        problems.append(f"the calculator stage has not ended: {error}")
    return problems


def rehearsal_problems(design: dict) -> list[str]:
    """Rehearsal-only options cannot be present in a frozen design."""
    return [
        f"the confirmatory design cannot contain the rehearsal option {field}"
        for field in ("schema_hash_exempt", "stated_engine_overrides")
        if field in design
    ]


def stage_start_problems(design: dict, at: float | None = None) -> list[str]:
    """No provider request may start once the whole-run ceiling is reached: the
    ceiling in force at `at`, the preflight's own time when not given."""
    at = clock() if at is None else at
    try:
        if any(
            type(design[field]) not in (int, float)
            for field in ("spent_before", "overall_cap")
        ):
            raise ValueError("stage money must be nonboolean numbers")
        spent_before = float(design["spent_before"])
        in_force = design["december"] if at >= DECEMBER_FROM else design
        overall_cap = float(in_force["overall_cap"])
        ceiling = overall_cap + CEILING_MARGIN
        if (
            math.isfinite(overall_cap)
            and math.isfinite(spent_before)
            and 0 <= spent_before < ceiling
        ):
            return []
    except (KeyError, TypeError, ValueError, OverflowError):
        pass
    return ["spent_before must be finite and below the stage ceiling"]


def december_problems(design: dict, stage: Stage) -> list[str]:
    """The December block's shape, before any spend: the step instant, the
    stage's caps and reserves, its overall cap and, for the calculator stage,
    Argon's December expected cost, each a finite number and not a bool, and
    each cap and reserve nonnegative, as allocation_problems requires of the
    November ones."""

    def usable(value) -> bool:
        try:
            return type(value) in (int, float) and math.isfinite(value)
        except OverflowError:
            return False

    block = design.get("december")
    if not isinstance(block, dict):
        return ["the design has no december block"]
    scalars = ("from", "overall_cap") + (
        ("argon_expected_cost",) if stage.kind == "calculator" else ()
    )
    if set(block) != {*scalars, "caps", "reserves"}:
        return [
            "the december block must hold exactly "
            + ", ".join(sorted({*scalars, "caps", "reserves"}))
        ]
    problems = []
    for field in ("caps", "reserves"):
        values = block[field]
        if not (isinstance(values, dict) and set(values) == set(stage.models)):
            problems.append(
                f"december {field} must be an object with exactly the registered "
                "model keys"
            )
    if problems:
        return problems
    figures = [block[field] for field in scalars] + [
        block[field][model] for field in ("caps", "reserves") for model in stage.models
    ]
    unusable = [value for value in figures if not usable(value)]
    if unusable:
        return [
            "the december block's figures must be finite nonboolean numbers: "
            f"{unusable!r}"
        ]
    for field in ("caps", "reserves"):
        for model in stage.models:
            if block[field][model] < 0:
                problems.append(
                    f"{model}: december {field} needs a nonnegative allocation"
                )
    if block["from"] != DECEMBER_FROM:
        problems.append(f"the december block's step must be {DECEMBER_FROM!r}")
    return problems


def december_rule_problems(design: dict, stage: Stage, calculator: dict) -> list[str]:
    """Check the December block by rule (d2884), after its shape and the
    November split pass. `calculator` is the design whose projection gives D:
    the design itself for the calculator stage, its linked calculator design
    for the web stage."""
    block = design["december"]
    try:
        projection = registered_expected_costs(
            Path(calculator["development_runs"]), STAGES["calculator"]
        )
        november_sum = math.fsum(projection.values())
        d = CALCULATOR_CAP * projection[ARGON] / november_sum
    except (
        OSError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        RecursionError,
        OverflowError,
        ZeroDivisionError,
    ) as error:
        return [f"the December figures' projection: {error}"]
    problems = []
    expected = {model: float(design["expected_costs"][model]) for model in stage.models}
    total = math.fsum(expected.values())
    december = dict(expected)
    if stage.kind == "calculator":
        argon = float(block["argon_expected_cost"])
        if abs(argon - 2 * projection[ARGON]) > 1e-6:
            problems.append(
                f"{ARGON}: December expected cost ${argon}, and twice the "
                f"development projection gives ${2 * projection[ARGON]:.6f}"
            )
        december[ARGON] = argon
    stage_cap = WEB_CAP if stage.kind == "web" else CALCULATOR_CAP
    for model in stage.models:
        for field, want, tolerance, rule in (
            ("caps", stage_cap * december[model] / total, CAP_TOLERANCE, "split"),
            ("reserves", 3 * december[model] / HOUSEHOLDS, RESERVE_TOLERANCE, "rule"),
        ):
            figure = float(block[field][model])
            if abs(figure - want) > tolerance:
                name = "cap" if field == "caps" else "reserve"
                problems.append(
                    f"{model}: December {name} ${figure}, and the {rule} gives ${want}"
                )
    registered = WEB_OVERALL_CAP if stage.kind == "web" else CALCULATOR_OVERALL_CAP
    overall = float(block["overall_cap"])
    if abs(overall - (registered + d)) > DECEMBER_CAP_TOLERANCE:
        problems.append(
            f"the December overall_cap ${overall}, and ${registered:g} plus D "
            f"gives ${registered + d}"
        )
    return problems


def allocation_problems(design: dict, stage: Stage) -> list[str]:
    """Check the registered proportional cap split and three-times reserves."""
    problems = []
    for field in ("expected_costs", "caps", "reserves"):
        values = design.get(field)
        if not isinstance(values, dict) or set(values) != set(stage.models):
            problems.append(
                f"{field} must be an object with exactly the registered model keys"
            )
    if problems:
        return problems
    expected = {}
    for model in stage.models:
        try:
            raw_cost = design["expected_costs"][model]
            cost = float(raw_cost)
            if (
                type(raw_cost) not in (int, float)
                or not math.isfinite(cost)
                or cost <= 0
            ):
                raise ValueError("expected cost is not finite and positive")
            expected[model] = cost
        except (KeyError, TypeError, ValueError, OverflowError):
            problems.append(f"{model}: expected_costs must be finite and positive")
    if problems:
        return problems
    try:
        total = math.fsum(expected.values())
    except OverflowError:
        total = math.inf
    if not math.isfinite(total):
        return ["the expected costs do not sum to a finite positive amount"]
    stage_cap = WEB_CAP if stage.kind == "web" else CALCULATOR_CAP
    for model, cost in expected.items():
        for field, want, tolerance, rule in (
            ("caps", stage_cap * cost / total, CAP_TOLERANCE, "split"),
            ("reserves", 3 * cost / HOUSEHOLDS, RESERVE_TOLERANCE, "rule"),
        ):
            try:
                raw_allocation = design[field][model]
                got = float(raw_allocation)
                if type(raw_allocation) not in (int, float) or not math.isfinite(got):
                    raise ValueError("allocation is not finite")
            except (KeyError, TypeError, ValueError, OverflowError):
                problems.append(f"{model}: {field} needs a finite allocation")
                continue
            if got < 0:
                problems.append(f"{model}: {field} needs a nonnegative allocation")
                continue
            if abs(got - want) > tolerance:
                name = "cap" if field == "caps" else "reserve"
                problems.append(f"{model}: {name} ${got}, and the {rule} gives ${want}")
    return problems


def registered_expected_costs(development_runs: Path, stage: Stage) -> dict[str, float]:
    """Use exactly the report's development inventory and projection arithmetic.

    Calculator cheap models use all 320 finals in pe3/abl-* mctest folders;
    frontier models use 10 pe/mctest finals. Web models use 100 finals per
    arm across mctest and mafree, projecting the sum of the two arm means.
    """
    from confirmatory_no_tools import read_regular, saved_children

    def development_paths(folder):
        # Match the report's projection-only empty-inventory semantics.
        try:
            with os.scandir(folder) as entries:
                return sorted(
                    Path(entry.path)
                    for entry in entries
                    if entry.name.endswith(".json")
                )
        except (FileNotFoundError, NotADirectoryError):
            return []

    def costs(paths):
        amounts = []
        for path in paths:
            try:
                record = json.loads(read_regular(path).decode("utf-8"))
                amounts.append(attempt_cost(record))
            except (
                OSError,
                ValueError,
                TypeError,
                AttributeError,
                OverflowError,
            ) as error:
                raise ValueError(f"{path}: {error}") from error
        return amounts

    expected = {}
    for model in stage.models:
        root = development_runs / model
        if stage.kind == "web":
            means = []
            for folder in ("web", "web-pe3"):
                paths = [
                    path
                    for board in ("mctest", "mafree")
                    for path in development_paths(root / folder / board / "households")
                ]
                if len(paths) != 100:
                    raise ValueError(
                        f"{model}/{folder}: {len(paths)} development finals, "
                        "expected 100"
                    )
                means.append(math.fsum(costs(paths)) / len(paths))
            expected[model] = math.fsum(means) * HOUSEHOLDS
        else:
            arms = (
                sorted(
                    p
                    for p in saved_children(root)
                    if p.name == "pe3" or p.name.startswith("abl-")
                )
                if model in CHEAP
                else [root / "pe"]
            )
            paths = [
                path
                for arm in arms
                for path in development_paths(arm / "mctest" / "households")
            ]
            required = 320 if model in CHEAP else 10
            if len(paths) != required:
                raise ValueError(
                    f"{model}: {len(paths)} development records for the cost "
                    f"projection, expected {required}"
                )
            amounts = costs(paths)
            expected[model] = (
                sum(amounts)
                / len(amounts)
                * HOUSEHOLDS
                * (len(ARMS) if model in CHEAP else len(FRONTIER_ARMS))
            )
    return expected


def projection_problems(design: dict, stage: Stage) -> list[str]:
    """Require declared expected costs to match the development projection."""
    try:
        expected = registered_expected_costs(Path(design["development_runs"]), stage)
        return [
            f"{model}: expected cost ${design['expected_costs'][model]}, "
            f"and the development projection gives ${cost:.6f}"
            for model, cost in expected.items()
            if abs(float(design["expected_costs"][model]) - cost) > 1e-6
        ]
    except (
        OSError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        RecursionError,
        OverflowError,
    ) as error:
        return [f"the registered expected-cost projection: {error}"]


# The file flags under which rename(2) refuses to write into or remove from a
# folder, or to replace a file, whoever runs it (EPERM; `man 2 rename`).
RENAME_BLOCKING_FLAGS = (
    stat.UF_IMMUTABLE | stat.SF_IMMUTABLE | stat.UF_APPEND | stat.SF_APPEND
)


def rename_folder_problem(
    folder: Path, entry: Path | None, *, access: bool = True
) -> str | None:
    """Say why `folder` would refuse the anchor helper's rename for this user,
    or return None.

    These are the conditions rename(2) and open(2) name for EACCES, EPERM and
    EROFS: a folder this user can't write and search (read only when `access`
    is true), an immutable or append-only folder, an immutable or append-only
    `entry` the rename would replace, and a sticky folder where neither the
    folder nor the existing `entry` belongs to this user. The folder is read
    with `os.stat`, which follows a link that names it, as the rename writes
    into the link's target; the entry with `os.lstat`, since the rename
    replaces the entry itself. An absent entry blocks nothing: the rename then
    replaces nothing, so a sticky folder can't refuse it. Each check reads
    modes, flags and owners only; it creates and renames nothing."""
    folder_unwritable = access and not os.access(folder, os.W_OK | os.X_OK)
    if folder_unwritable:
        return "it is not writable by this user"
    folder_status = os.stat(folder)
    blocking_flags = getattr(folder_status, "st_flags", 0) & RENAME_BLOCKING_FLAGS
    if blocking_flags:
        return "it is immutable or append-only"
    try:
        entry_status = None if entry is None else os.lstat(entry)
    except FileNotFoundError:
        entry_status = None
    if entry_status is None:
        return None
    entry_flags = getattr(entry_status, "st_flags", 0) & RENAME_BLOCKING_FLAGS
    if entry_flags:
        return f"{entry.name} is immutable or append-only"
    effective_user = os.geteuid()
    sticky_foreign = (
        bool(folder_status.st_mode & stat.S_ISVTX)
        and effective_user != 0
        and effective_user not in (folder_status.st_uid, entry_status.st_uid)
    )
    if sticky_foreign:
        return f"it is sticky and neither it nor {entry.name} belongs to this user"
    return None


def anchor_clone_problems(command, stage: Stage) -> list[str]:
    """Check only local anchor-clone metadata; never fetch, push or start a
    file-system monitor."""
    arguments = [str(value) for value in command] if isinstance(command, list) else []
    repositories = []
    for index, argument in enumerate(arguments):
        if argument == "--repo":
            repositories.append(
                arguments[index + 1] if index + 1 < len(arguments) else ""
            )
        elif argument.startswith("--repo="):
            repositories.append(argument.removeprefix("--repo="))
    if (
        len(repositories) != 1
        or not repositories[0]
        or repositories[0].startswith("--")
    ):
        return ["the anchor command must name exactly one --repo clone"]
    repo = Path(repositories[0]).expanduser()
    # Each read runs with core.fsmonitor=false, as the helper's own Git
    # commands do, so no configured monitor runs or starts; with lazy fetching
    # off through GIT_NO_LAZY_FETCH (a Git before 2.44 ignores the variable
    # but would reject --no-lazy-fetch); with stdin closed; and without
    # GIT_CONFIG, which only `git config` reads, so these reads see the config
    # the helper's `git commit` sees.
    anchor_read_environment = {
        name: value for name, value in os.environ.items() if name != "GIT_CONFIG"
    } | {"GIT_NO_LAZY_FETCH": "1"}

    def git(*args):
        return subprocess.run(
            ["git", "-C", str(repo), "-c", "core.fsmonitor=false", *args],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            env=anchor_read_environment,
        )

    try:
        tree = git("rev-parse", "--is-inside-work-tree")
        head = git("rev-parse", "--verify", "HEAD^{commit}")
        if tree.returncode or tree.stdout.strip() != "true" or head.returncode:
            return [
                f"the anchor clone {repo}: needs a working tree "
                "with a checked-out commit"
            ]
        problems = []
        branch = git("symbolic-ref", "--quiet", "HEAD")
        expected = ANCHOR_REFS[stage.kind]
        if branch.returncode or branch.stdout.strip() != expected:
            problems.append(
                f"the anchor clone {repo}: checked-out branch must be {expected}"
            )
        accepted = {
            f"{prefix}{ANCHOR_REPOSITORY}{suffix}"
            for prefix in (
                "https://github.com/",
                "git@github.com:",
                "ssh://git@github.com/",
            )
            for suffix in ("", ".git")
        }
        # The anchor command inherits this process's environment, less every
        # variable whose name starts with PYTHON (`Run._anchor_environment`),
        # and runs `git push origin HEAD`. That push reaches exactly the URLs
        # that `git remote get-url --push --all origin` lists here, once Git has
        # applied origin's pushurl values and any insteadOf or pushInsteadOf
        # rule from repository, global, system or command-line config, so
        # remote.origin.url can name the registered repository while the
        # push goes elsewhere. Without --push the command lists the fetch
        # URLs. Every URL in both lists must name the registered repository.
        listings = [
            git("remote", "get-url", *direction, "--all", "origin")
            for direction in ((), ("--push",))
        ]
        if any(
            listing.returncode
            or not listing.stdout.splitlines()
            or not set(listing.stdout.splitlines()) <= accepted
            for listing in listings
        ):
            problems.append(
                f"the anchor clone {repo}: origin must name {ANCHOR_REPOSITORY} "
                "over SSH or HTTPS"
            )

        top = "(unavailable)"
        try:
            top_level = git("rev-parse", "--show-toplevel")
            top = top_level.stdout.strip() or top
            is_top_level = not top_level.returncode and os.path.samefile(repo, top)
        except (OSError, ValueError):
            is_top_level = False
        if not is_top_level:
            problems.append(
                f"the anchor clone {repo}: --repo must be the clone's top level {top}"
            )

        git_directory = repo / ".git"
        try:
            real_git_directory = stat.S_ISDIR(git_directory.lstat().st_mode)
        except OSError:
            real_git_directory = False
        if not real_git_directory:
            problems.append(
                f"the anchor clone {repo}: .git must be a directory; a linked "
                "worktree or a submodule keeps a .git file the helper can't use"
            )

        try:
            anchor_file = (repo / "anchors.jsonl").lstat()
        except FileNotFoundError:
            empty_working_anchor = True
        except OSError:
            empty_working_anchor = False
        else:
            empty_working_anchor = (
                stat.S_ISREG(anchor_file.st_mode) and anchor_file.st_size == 0
            )
        if not empty_working_anchor:
            problems.append(
                f"the anchor clone {repo}: anchors.jsonl in the working tree "
                "must be absent or an empty file"
            )

        # HEAD's entry is read from its tree, which names the blob without
        # reading it, so nothing can fetch, and an absent entry and a failed
        # read stay apart. Git gives the empty blob's id, so the comparison
        # holds for either object format.
        try:
            head_entry = git("ls-tree", "HEAD", "--", "anchors.jsonl")
            empty_blob = git("hash-object", "-t", "blob", "--stdin")
            failed_head_read = next(
                (read for read in (head_entry, empty_blob) if read.returncode), None
            )
            head_read_error = (
                None
                if failed_head_read is None
                else next(
                    (
                        line.strip()
                        for line in failed_head_read.stderr.splitlines()
                        if line.strip()
                    ),
                    f"git exited {failed_head_read.returncode}",
                )
            )
        except OSError as error:
            head_read_error = str(error)
        head_read_problem = (
            None
            if head_read_error is None
            else f"the anchor clone {repo}: anchors.jsonl at HEAD cannot be "
            f"checked: {head_read_error}"
        )
        # A failed read is reported by its own refusal below.
        head_fields = [] if head_read_problem is not None else head_entry.stdout.split()
        empty_head_anchor = not head_fields or (
            len(head_fields) == 4
            and head_fields[0] in ("100644", "100755")
            and head_fields[1] == "blob"
            and head_fields[2] == empty_blob.stdout.strip()
        )
        if not empty_head_anchor:
            problems.append(
                f"the anchor clone {repo}: anchors.jsonl at HEAD must be "
                "absent or empty"
            )
        if head_read_problem is not None:
            problems.append(head_read_problem)

        # The helper's `git add`, `git commit` and `git push` must be able to
        # work in this clone. Each read below is local and leaves .git as it
        # is; each refusal has its own name and its own `if` line.
        index_entry = git(
            "--no-optional-locks", "ls-files", "-v", "--", ":(icase)anchors.jsonl"
        )
        index_lines = index_entry.stdout.splitlines()
        flagged_anchor = bool(index_entry.returncode) or index_lines not in (
            [],
            ["H anchors.jsonl"],
        )
        if flagged_anchor:
            problems.append(
                f"the anchor clone {repo}: the index entry for anchors.jsonl must "
                f"be absent or plain, and is {index_lines!r}; git add would not "
                "stage the helper's file"
            )

        # A tracked path isn't subject to ignore rules. The quiet read alone
        # decides: a later negated pattern makes the verbose one exit 0 while
        # Git still adds the file. The verbose one only names the rule.
        ignored_anchor = unreadable_anchor_rules = False
        if not flagged_anchor and not index_lines:
            ignore_check = git(
                "--no-optional-locks", "check-ignore", "-q", "--", "anchors.jsonl"
            )
            ignored_anchor = ignore_check.returncode == 0
            unreadable_anchor_rules = ignore_check.returncode not in (0, 1)
        if ignored_anchor:
            ignore_source = git(
                "--no-optional-locks", "check-ignore", "-v", "--", "anchors.jsonl"
            ).stdout.strip()
            problems.append(
                f"the anchor clone {repo}: anchors.jsonl matches an ignore rule "
                f"({ignore_source}); git add would refuse the helper's file"
            )
        if unreadable_anchor_rules:
            problems.append(
                f"the anchor clone {repo}: whether anchors.jsonl is ignored cannot "
                f"be checked: {ignore_check.stderr.strip()}"
            )

        identities = [
            git("var", variable)
            for variable in ("GIT_COMMITTER_IDENT", "GIT_AUTHOR_IDENT")
        ]
        unknown_identities = [read for read in identities if read.returncode]
        no_commit_identity = bool(unknown_identities)
        if no_commit_identity:
            identity_error = next(
                (
                    line.strip()
                    for line in unknown_identities[0].stderr.splitlines()
                    if line.strip()
                ),
                f"git var exited {unknown_identities[0].returncode}",
            )
            problems.append(
                f"the anchor clone {repo}: Git has no commit identity "
                f"({identity_error}); the helper's commit would fail"
            )

        # Signing and hooks refuse some clones that would have worked (a signer
        # that works unattended, a hook that exits 0): clearing either takes
        # one command in this clone, and a miss costs a registered run.
        signing = git("config", "--type=bool", "--get", "commit.gpgsign")
        signing_value = signing.stdout.strip()
        if signing.returncode == 1 or (
            not signing.returncode and signing_value == "false"
        ):
            signing_problem = None
        elif not signing.returncode and signing_value == "true":
            signing_problem = (
                f"the anchor clone {repo}: commit.gpgsign is on; the helper "
                "commits unattended and a signer that prompts would fail every "
                "push (set it to false in this clone)"
            )
        else:
            signing_problem = (
                f"the anchor clone {repo}: commit.gpgsign cannot be checked: "
                f"{signing.stderr.strip()}"
            )
        if signing_problem is not None:
            problems.append(signing_problem)

        hook_keys = git("config", "--name-only", "--get-regexp", r"^hook\.")
        if hook_keys.returncode == 1:
            hook_key_problem = None
        elif not hook_keys.returncode:
            hook_key_problem = (
                f"the anchor clone {repo}: Git would run a configured hook "
                f"({', '.join(hook_keys.stdout.splitlines())}) on the helper's "
                "commit or push; remove it from this clone"
            )
        else:
            hook_key_problem = (
                f"the anchor clone {repo}: configured hooks cannot be checked: "
                f"{hook_keys.stderr.strip()}"
            )
        if hook_key_problem is not None:
            problems.append(hook_key_problem)

        # The hooks folder with core.hooksPath applied, joined to the clone
        # when relative. A missing folder, or a path that isn't a folder,
        # holds no hook Git could run; any other failed read refuses.
        hooks = git("rev-parse", "--git-path", "hooks")
        hooks_path = hooks.stdout.removesuffix("\n")
        hook_file_problem = None
        if hooks.returncode or not hooks_path:
            hook_file_problem = (
                f"the anchor clone {repo}: the hooks folder cannot be checked: "
                f"{hooks.stderr.strip()}"
            )
        else:
            hooks_folder = repo / hooks_path
            for event in (
                "pre-commit",
                "prepare-commit-msg",
                "commit-msg",
                "reference-transaction",
                "pre-push",
            ):
                try:
                    (hooks_folder / event).lstat()
                except (FileNotFoundError, NotADirectoryError):
                    continue
                except OSError as error:
                    hook_file_problem = (
                        f"the anchor clone {repo}: the hooks folder cannot be "
                        f"checked: {error}"
                    )
                    break
                hook_file_problem = (
                    f"the anchor clone {repo}: Git would run a {event} hook "
                    f"({hooks_folder / event}) on the helper's commit or push; "
                    "remove it from this clone"
                )
                break
        if hook_file_problem is not None:
            problems.append(hook_file_problem)

        try:
            status = git(
                "--no-optional-locks",
                "status",
                "--porcelain",
                "--untracked-files=normal",
            )
            clean_working_tree = not status.returncode and not status.stdout
        except OSError:
            clean_working_tree = False
        if not clean_working_tree:
            problems.append(f"the anchor clone {repo}: the working tree must be clean")

        lock_problem = None
        if real_git_directory:
            try:
                (git_directory / "index.lock").lstat()
            except FileNotFoundError:
                pass
            except OSError as error:
                lock_problem = (
                    f"the anchor clone {repo}: .git/index.lock cannot be "
                    f"checked: {error}"
                )
            else:
                lock_problem = f"the anchor clone {repo}: .git/index.lock exists"
        if lock_problem is not None:
            problems.append(lock_problem)

        # The helper first opens .git/confirmatory-anchor.lock for appending
        # and flocks it, then stages its copy in .git and renames it into the
        # working tree. So the lock must be absent or a writable regular file
        # that no other process holds, and .git must be writable and on the
        # working tree's file system. The probe opens the lock read-only and
        # creates and writes nothing; the empty, unheld lock every helper run
        # leaves passes. The helper renames into the working tree's top folder
        # (through a top-level link, into the link's target), so that folder
        # must accept the rename: writable and searchable by this user, neither
        # it nor an existing anchors.jsonl immutable or append-only, and, when
        # it is sticky with anchors.jsonl present, the folder or the file this
        # user's. In .git the helper creates its lock and staging file and
        # removes the staged name, so .git must not be immutable or
        # append-only either (rename_folder_problem).
        anchor_lock_problem = None
        held_lock_problem = None
        git_directory_problem = None
        device_problem = None
        worktree_problem = None
        git_rename_problem = None
        if real_git_directory:
            anchor_lock = git_directory / ANCHOR_LOCK_NAME
            anchor_lock_label = f"the anchor clone {repo}: .git/{ANCHOR_LOCK_NAME}"
            try:
                anchor_lock_mode = anchor_lock.lstat().st_mode
            except FileNotFoundError:
                anchor_lock_mode = None
            except OSError as error:
                anchor_lock_mode = None
                anchor_lock_problem = f"{anchor_lock_label} cannot be checked: {error}"
            if anchor_lock_mode is not None and (
                not stat.S_ISREG(anchor_lock_mode)
                or not os.access(anchor_lock, os.W_OK)
            ):
                anchor_lock_problem = (
                    f"{anchor_lock_label} must be absent or a writable regular file"
                )
            if anchor_lock_mode is not None and anchor_lock_problem is None:
                try:
                    probe = os.open(
                        anchor_lock, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                    )
                    try:
                        fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        fcntl.flock(probe, fcntl.LOCK_UN)
                    finally:
                        os.close(probe)
                except BlockingIOError:
                    held_lock_problem = (
                        f"{anchor_lock_label} is held by another process"
                    )
                except OSError as error:
                    held_lock_problem = (
                        f"{anchor_lock_label} cannot be checked: {error}"
                    )
            if not os.access(git_directory, os.W_OK | os.X_OK):
                git_directory_problem = (
                    f"the anchor clone {repo}: .git must be writable by this user; "
                    "the helper creates its lock and staging file there"
                )
            if os.stat(repo).st_dev != git_directory.lstat().st_dev:
                device_problem = (
                    f"the anchor clone {repo}: .git is on another file system than "
                    "the working tree; the helper's rename into the working tree "
                    "would fail"
                )
            worktree_reason = rename_folder_problem(repo, repo / "anchors.jsonl")
            if worktree_reason is not None:
                worktree_problem = (
                    f"the anchor clone {repo}: its top folder must accept the "
                    f"helper's rename of anchors.jsonl: {worktree_reason}"
                )
            git_rename_reason = rename_folder_problem(git_directory, None, access=False)
            if git_rename_reason is not None:
                git_rename_problem = (
                    f"the anchor clone {repo}: .git must accept the helper's "
                    f"staging file: {git_rename_reason}"
                )
        if anchor_lock_problem is not None:
            problems.append(anchor_lock_problem)
        if held_lock_problem is not None:
            problems.append(held_lock_problem)
        if git_directory_problem is not None:
            problems.append(git_directory_problem)
        if device_problem is not None:
            problems.append(device_problem)
        if worktree_problem is not None:
            problems.append(worktree_problem)
        if git_rename_problem is not None:
            problems.append(git_rename_problem)
        return problems
    except OSError as error:
        return [f"the anchor clone {repo}: cannot read Git metadata: {error}"]


def anchor_clone_overlap_problems(design: dict, stage: Stage) -> list[str]:
    """r9 code 3: the clone the helper publishes from (the `--repo` folder)
    lies apart from every runs root a stage of this design writes or reads:
    the stage's own `runs`, the no-tools `runs` and, for a web design, the
    linked calculator design's `runs`. Apart is decided after links and `~`:
    neither folder is the other under another name, and neither lies inside
    the other. In the same folder the helper would commit a file a stage is
    still writing; nesting is refused as a conservative layout rule. This
    check reads the linked calculator design itself and refuses when that read
    fails, whatever the earlier reads found. A command without exactly one
    non-empty `--repo` value gives nothing here: `anchor_clone_problems`
    refuses it. Apart folders don't prove that the clone shares no file with a
    stage: a link planted in the clone after the preflight is outside it."""
    command = design["anchor_command"]
    values = [str(value) for value in command] if isinstance(command, list) else []
    clone_values = [
        values[position + 1]
        for position, value in enumerate(values[:-1])
        if value == "--repo"
    ] + [
        value.removeprefix("--repo=") for value in values if value.startswith("--repo=")
    ]
    if len(clone_values) != 1 or not clone_values[0]:
        return []
    clone = Path(clone_values[0]).expanduser()
    problems = []
    linked_calculator_root = None
    linked_read_problem = None
    roots = [("stage's", design["runs"]), ("no-tools", design["no_tools"]["runs"])]
    if stage.kind == "web":
        from confirmatory_no_tools import read_regular

        linked_path = Path(design["calculator"]["path"])
        try:
            linked_bytes = read_regular(linked_path)
            if sha256_bytes(linked_bytes) != design["calculator"]["sha256"]:
                raise ValueError("the calculator design does not hash as recorded")
            linked_design = json.loads(linked_bytes.decode("utf-8"))
            if (
                not isinstance(linked_design, dict)
                or linked_design.get("kind") != "calculator"
            ):
                raise ValueError("the linked design must be a calculator design")
            linked_calculator_root = linked_design["runs"]
        except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
            linked_read_problem = (
                "the anchor clone overlap cannot be checked: the linked calculator "
                f"design {linked_path} cannot be read: {error}"
            )
    if linked_read_problem is not None:
        problems.append(linked_read_problem)
    if linked_calculator_root is not None:
        roots.append(("linked calculator's", linked_calculator_root))
    clone_overlaps = [
        f"the anchor clone {clone} overlaps the {which} runs root {root}; the clone "
        "must lie apart from every runs root (in the same folder the helper would "
        "commit a file a stage is still writing)"
        for which, root in roots
        if PathIdentity().overlap(clone, Path(root))
    ]
    if clone_overlaps:
        problems.extend(clone_overlaps)
    return problems


class PathIdentity:
    """Compare paths by existing inode ancestors and names not yet created.

    Resolving follows every existing link, including a dangling final link.
    An inode ancestor also identifies firmlink and differently cased spellings
    that ``Path.resolve`` preserves. Names below a shared existing ancestor
    follow that filesystem's canonical-form and case rules. The caches belong
    to one check, so a later preflight never inherits an earlier filesystem
    snapshot.
    """

    def __init__(self):
        self._resolved: dict[str, Path] = {}
        self._stats: dict[Path, os.stat_result | None] = {}
        self._ancestors: dict[
            Path, dict[tuple[int, int], tuple[Path, tuple[str, ...]]]
        ] = {}
        self._rules: dict[tuple[int, int | None], tuple[bool, bool]] = {}

    def resolve(self, value: str | Path) -> Path:
        try:
            spelling = os.fspath(value)
            if "\0" in spelling:
                raise ValueError("a path contains a NUL character")
            os.fsencode(spelling)
            if spelling not in self._resolved:
                self._resolved[spelling] = Path(spelling).resolve(strict=False)
            return self._resolved[spelling]
        except (OSError, ValueError, TypeError, RuntimeError) as error:
            raise ValueError(f"{value!r}: cannot resolve path: {error}") from error

    def _stat(self, path: Path) -> os.stat_result | None:
        if path not in self._stats:
            try:
                self._stats[path] = path.stat()
            except (FileNotFoundError, NotADirectoryError):
                self._stats[path] = None
            except (OSError, ValueError) as error:
                raise ValueError(f"{path}: cannot inspect path: {error}") from error
        return self._stats[path]

    def saved_stat(self, path: str | Path) -> os.stat_result | None:
        return self._stat(self.resolve(path))

    def _name_rules(self, path: Path, device: int) -> tuple[bool, bool]:
        saved = self._stat(path)
        key = (device, saved.st_ino if sys.platform == "linux" and saved else None)
        if key in self._rules:
            return self._rules[key]
        if sys.platform == "linux":
            import ctypes

            descriptor = None
            try:
                descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
                libc = ctypes.CDLL(None, use_errno=True)
                filesystem = ctypes.create_string_buffer(4096)
                reader = libc.fstatfs
                reader.argtypes = [ctypes.c_int, ctypes.c_void_p]
                reader.restype = ctypes.c_int
                if reader(descriptor, filesystem):
                    number = ctypes.get_errno()
                    raise OSError(number, os.strerror(number), str(path))
                # Linux statfs begins with the native long f_type.
                kind = ctypes.c_long.from_buffer(filesystem).value & 0xFFFFFFFF
                if kind in (0x01021994, 0x858458F6):  # tmpfs, ramfs
                    result = (False, False)
                elif kind in (0xEF53, 0xF2F52010):  # ext2/3/4, f2fs
                    flags = ctypes.c_int()
                    # Linux FS_IOC_GETFLAGS is _IOR('f', 1, long).
                    request = 0x80006601 | (ctypes.sizeof(ctypes.c_long) << 16)
                    getter = libc.ioctl
                    getter.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p]
                    getter.restype = ctypes.c_int
                    if getter(descriptor, request, ctypes.byref(flags)):
                        number = ctypes.get_errno()
                        raise OSError(number, os.strerror(number), str(path))
                    folded = bool(flags.value & 0x40000000)  # FS_CASEFOLD_FL
                    result = (folded, folded)
                else:
                    raise ValueError(
                        f"cannot determine name rules for Linux filesystem {kind:#x}"
                    )
            except (OSError, ValueError, AttributeError) as error:
                raise ValueError(
                    f"{path}: cannot determine filesystem name rules: {error}"
                ) from error
            finally:
                if descriptor is not None:
                    os.close(descriptor)
        elif sys.platform == "darwin":
            import ctypes

            class Attrlist(ctypes.Structure):
                _fields_ = [
                    ("bitmapcount", ctypes.c_uint16),
                    ("reserved", ctypes.c_uint16),
                    ("commonattr", ctypes.c_uint32),
                    ("volattr", ctypes.c_uint32),
                    ("dirattr", ctypes.c_uint32),
                    ("fileattr", ctypes.c_uint32),
                    ("forkattr", ctypes.c_uint32),
                ]

            try:
                # Darwin sys/attr.h: ATTR_VOL_INFO | ATTR_VOL_FSTYPENAME.
                request = Attrlist(5, 0, 0, 0x80100000, 0, 0, 0)
                reply = ctypes.create_string_buffer(1024)
                libc = ctypes.CDLL(None, use_errno=True)
                getter = libc.getattrlist
                getter.argtypes = [
                    ctypes.c_char_p,
                    ctypes.POINTER(Attrlist),
                    ctypes.c_void_p,
                    ctypes.c_size_t,
                    ctypes.c_ulong,
                ]
                getter.restype = ctypes.c_int
                if getter(
                    os.fsencode(path), ctypes.byref(request), reply, len(reply), 0
                ):
                    number = ctypes.get_errno()
                    raise OSError(number, os.strerror(number), str(path))
                offset = ctypes.c_int32.from_buffer(reply, 4).value
                length = ctypes.c_uint32.from_buffer(reply, 8).value
                start = 4 + offset
                if start < 12 or not 1 <= length <= len(reply) - start:
                    raise ValueError("invalid filesystem-name attributes")
                filesystem = (
                    reply.raw[start : start + length].rstrip(b"\0").decode("ascii")
                )
                # Darwin sys/unistd.h: _PC_CASE_SENSITIVE. Python's named
                # pathconf table does not expose this Darwin extension.
                sensitive = os.pathconf(path, 11)
                if filesystem not in ("apfs", "hfs") or sensitive not in (0, 1):
                    raise ValueError(
                        f"cannot determine name rules for filesystem {filesystem!r}"
                    )
                result = (True, sensitive == 0)
            except (OSError, ValueError, AttributeError) as error:
                raise ValueError(
                    f"{path}: cannot determine filesystem name rules: {error}"
                ) from error
        else:
            raise ValueError(
                f"{path}: cannot determine filesystem name rules on {sys.platform}"
            )
        self._rules[key] = result
        return result

    def _view(
        self, value: str | Path
    ) -> dict[tuple[int, int], tuple[Path, tuple[str, ...]]]:
        path = self.resolve(value)
        if path not in self._ancestors:
            places = {}
            suffix: tuple[str, ...] = ()
            for ancestor in (path, *path.parents):
                saved = self._stat(ancestor)
                if saved is not None:
                    places.setdefault((saved.st_dev, saved.st_ino), (ancestor, suffix))
                suffix = (ancestor.name, *suffix)
            self._ancestors[path] = places
        return self._ancestors[path]

    def inside(self, path: str | Path, folder: str | Path) -> bool:
        """Whether path equals folder or lies below it, including absent paths."""
        target = self._view(folder)
        for ancestor, (place, names) in self._view(path).items():
            if ancestor in target:
                _, parent = target[ancestor]
                if len(names) < len(parent):
                    return False
                return self._same_names(place, names[: len(parent)], parent)
        return False

    def _same_names(
        self, parent: Path, first: tuple[str, ...], second: tuple[str, ...]
    ) -> bool:
        # Native rules cannot affect an exact match or names that differ even
        # after both specified normalizations. Query only ambiguous pairs.
        if first == second:
            return True

        def broad(parts):
            return tuple(
                unicodedata.normalize("NFD", name).casefold() for name in parts
            )

        if broad(first) != broad(second):
            return False
        place = self.resolve(parent)
        saved = self._stat(place)
        if saved is None or not stat.S_ISDIR(saved.st_mode):
            raise ValueError(f"{parent}: cannot inspect directory name rules")
        canonical, folding = self._name_rules(place, saved.st_dev)

        def native(parts):
            if canonical:
                parts = tuple(unicodedata.normalize("NFD", name) for name in parts)
            if folding:
                parts = tuple(name.casefold() for name in parts)
            return parts

        return native(first) == native(second)

    def same_name(self, parent: str | Path, first: str, second: str) -> bool:
        """Compare lexical child names, without following either child's link."""
        return self._same_names(Path(parent), (first,), (second,))

    def same(self, first: str | Path, second: str | Path) -> bool:
        return self.inside(first, second) and self.inside(second, first)

    def overlap(self, first: str | Path, second: str | Path) -> bool:
        return self.inside(first, second) or self.inside(second, first)


@dataclass(frozen=True)
class WriteLocation:
    path: Path
    owner: tuple[str, ...]
    kind: str
    model: str | None = None


# Its three .tmp names predate the exclusive writer, which never opens them.
MODEL_FOLDER_FILES = (
    "run-log.jsonl",
    "admission-log.jsonl",
    "RESUME.json",
    ".run-log.jsonl.tmp",
    ".admission-log.jsonl.tmp",
    ".RESUME.json.tmp",
)
MODEL_FOLDER_PATTERNS = (
    "manifest-*.json",
    "run-summary-*.json",
    "resume-ignored-*.json",
    "resume-*.json",
)


def model_name_directory(path: Path, identities: PathIdentity) -> Path:
    """An existing directory whose native name rules govern this destination."""
    directory = identities.resolve(path)
    while True:
        saved = identities.saved_stat(directory)
        if saved is not None and stat.S_ISDIR(saved.st_mode):
            return directory
        parent = directory.parent
        if parent == directory:
            raise ValueError(f"{path}: cannot find directory name rules")
        directory = parent


def reserved_model_folder_pattern(
    name: str, folder: Path, identities: PathIdentity
) -> str | None:
    """Match model-folder patterns exactly and with the volume's native rules."""
    for pattern in MODEL_FOLDER_PATTERNS:
        if fnmatch.fnmatchcase(name, pattern):
            return pattern
    broad_name = unicodedata.normalize("NFD", name).casefold()
    if not any(
        fnmatch.fnmatchcase(broad_name, pattern.casefold())
        for pattern in MODEL_FOLDER_PATTERNS
    ):
        return None
    directory = model_name_directory(folder, identities)
    saved = identities.saved_stat(directory)
    canonical, folding = identities._name_rules(directory, saved.st_dev)

    def native(value):
        if canonical:
            value = unicodedata.normalize("NFD", value)
        return value.casefold() if folding else value

    return next(
        (
            pattern
            for pattern in MODEL_FOLDER_PATTERNS
            if fnmatch.fnmatchcase(native(name), native(pattern))
        ),
        None,
    )


def stage_write_locations(
    design: dict,
    identities: PathIdentity,
    *,
    stop_inside: tuple[Path, ...] = (),
) -> list[WriteLocation]:
    """The stage's destinations, owned before links in their paths are followed.

    Arm and stage folders on the way to a registered household destination
    are transit paths, not additional model-owned locations. Extra existing
    directories and links belong to their nearest lexical destination. A
    repeated inode with the same owner and lexical ownership boundaries is
    visited once, retaining the link without following a directory cycle.
    """
    stage = stage_for(design)
    root = Path(design["runs"])
    locations = [WriteLocation(root, ("runs",), "runs")]
    transit = set()
    scan_roots = []
    for model in stage.models:
        folder = root / model
        locations.extend(
            [
                WriteLocation(folder, ("model", model), "model", model),
                WriteLocation(
                    folder / "in-flight", ("model", model), "in-flight", model
                ),
            ]
        )
        locations.extend(
            WriteLocation(
                folder / name, ("model-file", model, name), "model-file", model
            )
            for name in MODEL_FOLDER_FILES
        )
        scan_roots.append(folder)
        for label in stage.arms_for(model):
            households = (
                folder
                / design[stage.folder_key_for(model)][label]
                / design["stage"]
                / "households"
            )
            owner = ("arm", model, label)
            locations.extend(
                [
                    WriteLocation(households, owner, "households", model),
                    WriteLocation(households / "attempts", owner, "attempts", model),
                ]
            )
            for ancestor in households.parents:
                if ancestor == folder or not ancestor.is_relative_to(folder):
                    break
                transit.add(ancestor)
    host = root / "host"
    locations.append(WriteLocation(host, ("host",), "host"))
    scan_roots.append(host)
    for name in ("anchors.jsonl", "anchor-pushes.jsonl", STAGE_LOCK):
        locations.append(WriteLocation(root / name, ("root-file", name), "root-file"))
    nominal = tuple(locations)
    named = {location.path for location in nominal}
    expected_children: dict[Path, list[Path]] = {}
    for path in sorted(named | transit):
        expected_children.setdefault(path.parent, []).append(path)
    visited = set()

    def owner_at(path):
        return max(
            (
                location
                for location in nominal
                if path == location.path or path.is_relative_to(location.path)
            ),
            key=lambda location: len(location.path.parts),
        )

    def walk(folder):
        saved = identities.saved_stat(folder)
        if saved is None or not stat.S_ISDIR(saved.st_mode):
            return
        if any(identities.inside(folder, root) for root in stop_inside):
            # Its nominal location or parent link already carries a refusal;
            # inspecting a protected tree cannot reveal a valid layout.
            return
        owner = owner_at(folder)
        boundaries = tuple(
            (location.path.relative_to(folder), location.owner)
            for location in nominal
            if location.path != folder and location.path.is_relative_to(folder)
        )
        key = (saved.st_dev, saved.st_ino, owner.owner, boundaries)
        if key in visited:
            return
        visited.add(key)
        try:
            with os.scandir(folder) as listing:
                children = sorted(listing, key=lambda child: child.name)
            for child in children:
                path = folder / child.name
                if path not in named and path not in transit:
                    for expected in expected_children.get(folder, ()):
                        if identities.same_name(folder, child.name, expected.name):
                            path = expected
                            break
                linked = child.is_symlink()
                directory = child.is_dir()
                if not linked and not directory:
                    continue
                if path not in named and path not in transit:
                    nearest = owner_at(path)
                    locations.append(
                        WriteLocation(path, nearest.owner, "extra", nearest.model)
                    )
                if directory:
                    walk(path)
        except (OSError, ValueError) as error:
            raise ValueError(
                f"{folder}: cannot inspect write locations: {error}"
            ) from error

    for folder in scan_roots:
        walk(folder)
    return locations


def frozen_input_locations(design: dict) -> list[tuple[str, Path]]:
    """Collect declared frozen inputs using the report's input catalogue."""
    paths = []
    for name in ("preregistration", "board", "treatment_harness", "development_runs"):
        value = design.get(name)
        if isinstance(value, str) and value.strip():
            paths.append((name, Path(value)))
    for name, value in design.items():
        if isinstance(value, dict) and "sha256" in value:
            path = value.get("path")
            if isinstance(path, str) and path.strip():
                paths.append((name, Path(path)))
    return paths


def write_location_problems(design: dict) -> list[str]:
    """Refuse writes into frozen inputs, the checkout or colliding destinations.

    A layout that can't be read, or whose reading runs out of memory, refuses
    with the runs root named.
    """
    problems = []
    identities = PathIdentity()
    try:
        stage = stage_for(design)
        checkout = identities.resolve(pilot.ROOT)
        stops = (checkout, identities.resolve(design["development_runs"]))
        locations = stage_write_locations(design, identities, stop_inside=stops)
        frozen_locations = frozen_input_locations(design)
        for location in locations:
            if identities.inside(location.path, checkout):
                problems.append(
                    f"write location {location.path} resolves inside "
                    "the runner checkout "
                    f"{checkout}; every stage destination must stay outside it"
                )
            for name, frozen_path in frozen_locations:
                if identities.overlap(location.path, frozen_path):
                    problems.append(
                        f"write location {location.path} overlaps frozen input "
                        f"{name} {frozen_path}; stage destinations must stay apart "
                        "from frozen inputs"
                    )
            if location.kind in {
                "runs",
                "model",
                "host",
                "in-flight",
                "households",
                "attempts",
            }:
                try:
                    metadata = location.path.lstat()
                except FileNotFoundError:
                    continue
                if (
                    stat.S_ISLNK(metadata.st_mode)
                    and identities.saved_stat(location.path) is None
                ):
                    problems.append(
                        f"write location {location.path} is a link to "
                        f"{identities.resolve(location.path)}, which does not "
                        "exist; the stage could never create it"
                    )

        def reserved_arm_problem(location, reserved):
            model, label = location.owner[1:]
            section = stage.folder_key_for(model)
            folder = design[section][label]
            return (
                f"write location for {section}.{label}: {folder!r} uses "
                f"reserved model-folder name {reserved!r}"
            )

        for model in stage.models:
            folder = Path(design["runs"]) / model
            section = stage.folder_key_for(model)
            for label in stage.arms_for(model):
                parts = Path(design[section][label]).parts
                if not parts:
                    continue
                pattern = reserved_model_folder_pattern(parts[0], folder, identities)
                if pattern is not None:
                    problems.append(
                        reserved_arm_problem(
                            WriteLocation(folder, ("arm", model, label), "arm", model),
                            pattern,
                        )
                    )

        def own_model_nesting(first, second):
            return any(
                model.kind == "model"
                and arm.owner[0] == "arm"
                and model.model == arm.model
                and identities.inside(arm.path, model.path)
                and not identities.same(arm.path, model.path)
                for model, arm in ((first, second), (second, first))
            )

        def own_model_file_nesting(first, second):
            return any(
                parent.kind == "model"
                and model_file.kind == "model-file"
                and parent.model == model_file.model
                and identities.inside(model_file.path, parent.path)
                and not identities.same(model_file.path, parent.path)
                for parent, model_file in ((first, second), (second, first))
            )

        def file_contains_location(first, second):
            return any(
                model_file.kind == "model-file"
                and identities.inside(contained.path, model_file.path)
                for model_file, contained in ((first, second), (second, first))
            )

        for index, first in enumerate(locations[1:]):
            for second in locations[index + 2 :]:
                if (
                    (
                        first.owner != second.owner
                        or file_contains_location(first, second)
                    )
                    and identities.overlap(first.path, second.path)
                    and not own_model_nesting(first, second)
                    and not own_model_file_nesting(first, second)
                ):
                    if first.owner == second.owner:
                        model_file, contained = next(
                            (candidate, other)
                            for candidate, other in ((first, second), (second, first))
                            if candidate.kind == "model-file"
                            and identities.inside(other.path, candidate.path)
                        )
                        problems.append(
                            f"write location {contained.path} is inside reserved "
                            f"model file {model_file.path}; a file destination "
                            "cannot contain another stage write location, "
                            "even with the same owner"
                        )
                        continue
                    problems.append(
                        f"write locations {first.path} and {second.path} "
                        "overlap across "
                        "owners; only arms and model files inside their own "
                        "model folder may nest"
                    )
                    for reserved, arm in ((first, second), (second, first)):
                        if (
                            reserved.kind in {"model-file", "in-flight"}
                            and arm.owner[0] == "arm"
                            and reserved.model == arm.model
                        ):
                            section = stage.folder_key_for(arm.model)
                            parts = Path(design[section][arm.owner[2]]).parts
                            if not parts:
                                continue
                            name = (
                                reserved.owner[2]
                                if reserved.kind == "model-file"
                                else "in-flight"
                            )
                            directory = model_name_directory(
                                Path(design["runs"]) / arm.model, identities
                            )
                            if identities.same_name(directory, parts[0], name):
                                problems.append(reserved_arm_problem(arm, name))
        other_locations = [
            WriteLocation(Path(design["no_tools"]["runs"]), ("no-tools",), "runs")
        ]
        if design.get("kind") == "web":
            from confirmatory_no_tools import read_regular

            link = design["calculator"]
            path = Path(link["path"])
            try:
                data = read_regular(path)
                if sha256_bytes(data) != link["sha256"]:
                    raise ValueError("the calculator design does not hash as recorded")
                calculator = json.loads(data.decode("utf-8"))
                if (
                    not isinstance(calculator, dict)
                    or calculator.get("kind") != "calculator"
                ):
                    raise ValueError("the linked design must be a calculator design")
            except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
                raise ValueError(
                    f"{path}: cannot read calculator write locations: {error}"
                ) from error
            other_locations.extend(stage_write_locations(calculator, identities))
        for location in locations[1:]:
            for other in other_locations:
                if identities.overlap(location.path, other.path):
                    problems.append(
                        f"write location {location.path} overlaps other-stage evidence "
                        f"{other.path}; stage destinations must stay apart"
                    )
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        RuntimeError,
        RecursionError,
    ) as error:
        problems.append(
            f"write location layout for runs {design.get('runs')!r} "
            f"cannot be checked: {error}"
        )
    except MemoryError as error:
        # An allocation failure in a listing, stat or resolution refuses too,
        # naming the runs root, so preflight never raises it.
        problems.append(
            f"write location layout for runs {design.get('runs')!r} "
            f"cannot be checked: MemoryError: {error}"
        )
    return problems


def longest_write_paths(design: dict) -> list[tuple[Path, bool]]:
    """Every file the stage writes under its runs root, once, as (path, whole)
    (r9 code 7): `path` is its final name, as stage_write_locations names the
    locations and the writers name the files, and `whole` is true for a file
    written through write_whole (directly or through write_json) and false
    for one appended to, written in place or renamed into place.

    It lists current destinations only, and names the model folder's files
    itself: MODEL_FOLDER_FILES' three .tmp names are never opened. Two drawn
    ids set the household names: the one with the most bytes, which sets the
    longest paths, and the one with the most characters, which sets the
    longest names. Parts it can't know are stand-ins of the same length: the
    anchor head as sixty-four 0, and the %Y-%m-%dT%H%M%SZ and
    f"{time.time():.3f}" stamps as zeros. A model's in-flight names take its
    longest arm label, and its archives the last number the rerun limit
    allows."""
    stage = stage_for(design)
    root = Path(design["runs"])
    ids = list(design["draw_order"])
    drawn = []
    if ids:
        byte_id = max(ids, key=lambda sid: len(os.fsencode(sid)))
        name_id = max(ids, key=len)
        drawn = list(dict.fromkeys((byte_id, name_id)))
    stamp = "0000-00-00T000000Z"  # time.strftime("%Y-%m-%dT%H%M%SZ")
    resumed = "0000000000.000"  # f"{time.time():.3f}"
    candidates = []
    for model in stage.models:
        folder = root / model
        labels = stage.arms_for(model)
        longest_label = max(labels, key=len)
        for sid in drawn:
            in_flight = folder / "in-flight" / sid
            candidates.append(
                (in_flight / f"{longest_label}-{1 + MAX_RERUNS}.json", True)
            )
        for label in labels:
            households = (
                folder
                / design[stage.folder_key_for(model)][label]
                / design["stage"]
                / "households"
            )
            for sid in drawn:
                finals = [
                    households / f"{sid}.json",
                    households / "attempts" / f"{sid}-{1 + MAX_RERUNS}.json",
                ]
                candidates.extend((final, True) for final in finals)
        candidates.extend(
            [
                (folder / "run-log.jsonl", False),
                (folder / "admission-log.jsonl", False),
                (folder / "RESUME.json", True),
                (folder / f"manifest-{stamp}.json", True),
                (folder / f"run-summary-{stamp}.json", True),
                (folder / f"resume-{resumed}.json", False),
                (folder / f"resume-ignored-{resumed}.json", False),
            ]
        )
    host = root / "host"
    candidates.extend(
        [
            (host / "host.json", True),
            (host / "host-log.jsonl", False),
            (host / "host-error.txt", False),
            (host / "clamshell-guard.log", False),
            (host / "pmset.log", False),
        ]
    )
    candidates.extend(
        [
            (root / "anchors.jsonl", False),
            (root / "anchor-pushes.jsonl", False),
            (root / STAGE_LOCK, False),
            (root / f"anchors.{'0' * 64}.push-snapshot.jsonl", True),
        ]
    )
    return candidates


def longest_write_lines(candidates: list[tuple[Path, bool]]) -> list[str]:
    """Refuse a path past PATH_MAX or a name past NAME_MAX among `candidates`
    (r9 code 7), each a (final path, written whole) pair.

    Each path counts in two spellings, as passed and with every existing link
    in its folder followed, its own name not followed (the writers' exclusive
    create, os.replace, Path.rename and the stage lock's O_NOFOLLOW don't
    follow it), and a file written whole counts its temporary form,
    WRITE_TEMP_EXTRA bytes longer. The path line names the longest spelling
    at or past PATH_MAX as its writer creates it: a temporary form with its
    random digits as sixteen 0. The name line names the first name past
    NAME_MAX among the names as passed. A resolution error is
    PathIdentity.resolve's ValueError."""
    identities = PathIdentity()
    too_long = None
    name_too_long = None
    for path, whole in candidates:
        extra = WRITE_TEMP_EXTRA if whole else 0
        expanded = identities.resolve(path.parent) / path.name
        for spelling in (path, expanded):
            count = len(os.fsencode(str(spelling))) + extra
            if count >= PATH_MAX and (too_long is None or count > too_long[0]):
                created = spelling
                if whole:
                    created = spelling.with_name(f".{spelling.name}.{'0' * 16}.tmp")
                too_long = (count, created)
        if name_too_long is None:
            for name in path.parts[:-1]:
                if len(name) > NAME_MAX:
                    name_too_long = (name, len(name))
                    break
        if name_too_long is None and len(path.name) + extra > NAME_MAX:
            name = f".{path.name}.{'0' * 16}.tmp" if whole else path.name
            name_too_long = (name, len(path.name) + extra)
    lines = []
    if too_long:
        count, created = too_long
        lines.append(
            f"the stage would write {created} ({count} bytes); this host's paths "
            f"must be shorter than {PATH_MAX} bytes: shorten the runs root, a "
            "linked folder's path or the names"
        )
    if name_too_long:
        name, characters = name_too_long
        lines.append(
            f"the stage would write a file named {name} ({characters} characters), "
            f"past NAME_MAX ({NAME_MAX})"
        )
    return lines


def longest_write_problems(design: dict) -> list[str]:
    """The longest path a stage writes fits before spend (r9 code 7)."""
    return longest_write_lines(longest_write_paths(design))


def restart_manifest_problems(
    design: dict, stage: Stage, design_sha256: str | None
) -> list[str]:
    """Bind every existing registered-model manifest to the input file's bytes."""
    from confirmatory_no_tools import read_regular, saved_children

    problems = []
    valid_hash = isinstance(design_sha256, str) and re.fullmatch(
        r"[0-9a-f]{64}", design_sha256
    )
    for model in stage.models:
        folder = Path(design["runs"]) / model
        try:
            paths = [
                path
                for path in saved_children(folder)
                if path.name.startswith("manifest-") and path.suffix == ".json"
            ]
        except ValueError as error:
            problems.append(str(error))
            continue
        for path in paths:
            try:
                manifest = json.loads(read_regular(path).decode("utf-8"))
            except (OSError, ValueError, RecursionError) as error:
                problems.append(f"{path}: cannot read restart manifest: {error}")
                continue
            if (
                not valid_hash
                or not isinstance(manifest, dict)
                or manifest.get("design_sha256") != design_sha256
            ):
                problems.append(
                    f"{path}: design_sha256 is missing or differs from the design file"
                )
    return problems


def literal_exists(path: Path) -> bool:
    """Look up a fixed evidence name without following its final link."""
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    except (OSError, ValueError) as error:
        raise ValueError(f"{path}: cannot inspect evidence name: {error}") from error
    return True


def model_leftover_problems(design: dict, stage: Stage) -> list[str]:
    """Every registered model starts with no prior evidence inventory."""
    from confirmatory_no_tools import saved_children

    problems = []
    for model in stage.models:
        folder = Path(design["runs"]) / model
        try:
            children = saved_children(folder)
            if literal_exists(folder / "admission-log.jsonl"):
                problems.append(
                    f"{folder} already holds admission log; a run is never resumed"
                )
            if any(
                fnmatch.fnmatchcase(path.name, "manifest-*.json") for path in children
            ):
                problems.append(
                    f"{folder} already holds manifests; a run is never resumed"
                )
            if stage.kind == "calculator":
                if any(
                    fnmatch.fnmatchcase(path.name, "run-summary-*.json")
                    for path in children
                ):
                    problems.append(
                        f"{folder} already holds run summaries; a run is never resumed"
                    )
            # Both stages: the run's in-flight saves and their removal on
            # success may then touch only what this run wrote.
            if saved_children(folder / "in-flight"):
                problems.append(
                    f"{folder} already holds in-flight entries; a run is never resumed"
                )
            archives = []
            for label in stage.arms_for(model):
                attempts = (
                    folder
                    / design[stage.folder_key_for(model)][label]
                    / design["stage"]
                    / "households"
                    / "attempts"
                )
                archives.extend(
                    path
                    for path in saved_children(attempts)
                    if fnmatch.fnmatchcase(path.name, "*.json")
                )
            if archives:
                problems.append(
                    f"{folder} already holds attempt archives; a run is never resumed"
                )
        except ValueError as error:
            problems.append(str(error))
    return problems


def host_leftover_problems(root: Path) -> list[str]:
    """Refuse each additional host file the report opens by its fixed name."""
    problems = []
    folder = root / "host"
    for name in ("host.json", "host-error.txt", "clamshell-guard.log", "pmset.log"):
        try:
            if literal_exists(folder / name):
                problems.append(
                    f"{folder} already holds host evidence {name}; "
                    "a run is never resumed"
                )
        except ValueError as error:
            problems.append(str(error))
    return problems


def root_leftover_problems(root: Path) -> list[str]:
    """Fresh chains cannot append to prior anchors or unexpected artifacts."""
    from confirmatory_no_tools import saved_children

    problems = []
    fixed_names = ("anchors.jsonl", "anchor-pushes.jsonl")
    for name in fixed_names:
        try:
            if literal_exists(root / name):
                problems.append(
                    f"{root} already holds root evidence {name}; a run is never resumed"
                )
        except ValueError as error:
            problems.append(str(error))
    try:
        for path in saved_children(root):
            if (
                path.name not in fixed_names
                and fnmatch.fnmatchcase(path.name, "anchors.*")
                and re.fullmatch(
                    r"anchors\.[0-9a-f]{64}\.push-snapshot\.(jsonl|tmp)", path.name
                )
                is None
            ):
                problems.append(
                    f"{root} already holds root evidence {path.name}; "
                    "a run is never resumed"
                )
    except ValueError as error:
        problems.append(str(error))
    return problems


def leftover_stage_problems(design: dict, stage: Stage) -> list[str]:
    problems = []
    root = Path(design["runs"])
    problems.extend(model_leftover_problems(design, stage))
    problems.extend(host_leftover_problems(root))
    problems.extend(root_leftover_problems(root))
    return problems


def record_leftover_problems(design: dict, stage: Stage) -> list[str]:
    """No model folder holds a run log or a household record, and the host
    folder holds no host log."""
    from confirmatory_no_tools import listed_is_dir, saved_children, saved_json_paths

    problems = []

    def household_paths(stage):
        # Check the parent inventory even when its next component is literal.
        saved_children(stage)
        return saved_json_paths(stage / "households")

    record_names = PathIdentity()
    for model in stage.models:
        folder = Path(design["runs"]) / model
        try:
            holds_records = literal_exists(folder / "run-log.jsonl")
            if not holds_records:
                holds_records = any(
                    household_paths(stage)
                    for arm in saved_children(folder)
                    if listed_is_dir(arm)
                    and not record_names.same_name(folder, arm.name, "in-flight")
                    for stage in saved_children(arm)
                    if listed_is_dir(stage)
                )
            if holds_records:
                problems.append(
                    f"{folder} already holds records; a run is never resumed"
                )
        except ValueError as error:
            problems.append(str(error))
    try:
        host = Path(design["runs"]) / "host"
        if literal_exists(host / "host-log.jsonl"):
            problems.append(f"{host} already holds a host log; a run is never resumed")
    except ValueError as error:
        problems.append(str(error))
    return problems


def fresh_stage_problems(design: dict, stage: Stage) -> list[str]:
    """The stage's freshness checks, which main runs again under the stage lock
    just before the first write."""
    return leftover_stage_problems(design, stage) + record_leftover_problems(
        design, stage
    )


def stage_lock_problem(root: Path) -> str | None:
    """A lock an earlier launch left: it took this runs folder."""
    try:
        if literal_exists(root / STAGE_LOCK):
            return f"{root} already holds {STAGE_LOCK}; a run is never resumed"
    except ValueError as error:
        return str(error)
    return None


def checkout_git(*args: str) -> str:
    """Read the runner checkout's Git state, as the preflight and each manifest
    do. A read that exits nonzero, or that Git can't start, raises with Git's
    message: it is never read as a clean tree or an empty head."""
    try:
        read = subprocess.run(
            ["git", "-C", str(pilot.ROOT), "--no-optional-locks", *args],
            capture_output=True,
            text=True,
        )
    except OSError as error:
        raise ValueError(
            f"git {' '.join(args)} in {pilot.ROOT} failed (not started): {error}"
        ) from None
    if read.returncode:
        stderr = "; ".join(
            line.strip() for line in read.stderr.splitlines() if line.strip()
        )
        raise ValueError(
            f"git {' '.join(args)} in {pilot.ROOT} failed "
            f"(exit {read.returncode}): {stderr or 'Git wrote no message'}"
        )
    return read.stdout.strip()


def checkout_provenance_problems(design: dict) -> list[str]:
    """Whether the runner checkout is clean at the design's run commit, holds
    the treatment commit's treatment files, and supplies the harness and
    policybench."""
    problems: list[str] = []
    try:
        head, dirty = (
            checkout_git("rev-parse", "HEAD"),
            checkout_git("status", "--porcelain"),
        )
    except ValueError as error:
        # Appended here, so the outer handler can't reword it as a malformed
        # design.
        problems.append(f"the runner checkout's Git state cannot be read: {error}")
    else:
        if head != design["run_commit"] or dirty:
            problems.append(
                f"the runner is at {head[:12]} (dirty {bool(dirty)}), "
                "not the run commit, clean"
            )
    changed = subprocess.run(
        [
            "git",
            "-C",
            str(pilot.ROOT),
            "diff",
            "--quiet",
            TREATMENT_COMMIT,
            "HEAD",
            "--",
            *TREATMENT_PATHS,
        ]
    ).returncode
    if changed:
        problems.append(f"the treatment's code differs from {TREATMENT_COMMIT[:12]}'s")
    import policybench

    places = [Path(p).resolve() for p in policybench.__path__]
    if pilot.ROOT != ROOT or not all(p.is_relative_to(ROOT) for p in places):
        problems.append(
            f"the harness ({pilot.__file__}) or policybench ({places}) is not "
            "this checkout's"
        )
    return problems


def checkout_git_bytes(root: Path, *args: str) -> bytes:
    """One Git read of the checkout at ``root``, as bytes. It fails as
    ``checkout_git`` fails: a read that exits nonzero, or that Git can't
    start, raises with Git's message."""
    try:
        answer = subprocess.run(
            ["git", "-C", str(root), "--no-optional-locks", *args],
            capture_output=True,
        )
    except OSError as error:
        raise ValueError(
            f"git {' '.join(args)} in {root} failed (not started): {error}"
        ) from None
    if answer.returncode:
        stderr = "; ".join(
            line.strip()
            for line in answer.stderr.decode(errors="replace").splitlines()
            if line.strip()
        )
        raise ValueError(
            f"git {' '.join(args)} in {root} failed "
            f"(exit {answer.returncode}): {stderr or 'Git wrote no message'}"
        )
    return answer.stdout


IMPORTABLE_SUFFIXES = tuple(s.encode() for s in importlib.machinery.all_suffixes())


def importable_untracked_name(root: bytes, name: bytes) -> bool:
    """Whether an untracked path `ls-files --others -z` printed could serve an
    import: a folder Git lists alone (it holds its own repository), a link
    (an extensionless link to a package folder aliases it), or a file with an
    importable suffix outside __pycache__."""
    if name.endswith(b"/"):
        return True
    try:
        mode = os.lstat(os.path.join(root, name)).st_mode
    except OSError:
        return True
    if stat.S_ISLNK(mode):
        return True
    return name.endswith(IMPORTABLE_SUFFIXES) and b"__pycache__" not in name.split(b"/")


def checkout_byte_problems(root: Path, modules=None) -> list[str]:
    """The runner checkout's bytes are its commit's blobs (r9 code 5).

    Every file ``HEAD`` tracks must hold, in the working tree, exactly the
    bytes of ``HEAD``'s blob for its path. Each is hashed as Git hashes a blob,
    in the checkout's object format, and compared with the id ``ls-tree``
    lists, so an edit the index hides (assume-unchanged, skip-worktree or
    core.ignoreStat), or a status setting, can't pass. A regular file is read
    without following a link in its place, a tracked link by its text; a
    missing or unreadable file, and a submodule, count as differing.

    Every module of ``modules`` (by default ``sys.modules``) whose file lies
    under ``root`` must be a file ``HEAD`` tracks. A module's file counts as
    under ``root`` when its absolute path, links unresolved, lies there, or
    else when its resolved path does, and is checked under the first of those
    that lies there. The checkout must hold no untracked path an import could
    load (``importable_untracked_name``): ``ls-files --others`` reads no
    exclude file, so ignored files count too. A failed Git read refuses."""
    if modules is None:
        modules = sys.modules
    try:
        listing = checkout_git_bytes(root, "ls-tree", "-r", "-z", "--full-tree", "HEAD")
        object_format = checkout_git_bytes(root, "rev-parse", "--show-object-format")
        others = checkout_git_bytes(root, "ls-files", "--others", "-z")
        object_format = object_format.decode("ascii").strip()
        hashlib.new(object_format)
        entries = []
        for entry in listing.split(b"\0"):
            if entry:
                info, name = entry.split(b"\t", 1)
                mode, _kind, object_id = info.split(b" ")
                entries.append((mode, object_id.decode("ascii"), name))
    except ValueError as error:
        return [f"the runner checkout's bytes cannot be checked: {error}"]
    raw_root = os.fsencode(root)
    tracked = set()
    differing = []
    for mode, listed, name in entries:
        tracked.add(name)
        path = os.path.join(raw_root, name)
        try:
            if mode in (b"100644", b"100755"):
                descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
                with open(descriptor, "rb") as handle:
                    data = handle.read()
            elif mode == b"120000":
                data = os.readlink(path)
            else:
                data = None
        except OSError:
            data = None
        if data is None:
            differing.append(name)
            continue
        digest = hashlib.new(object_format, b"blob %d\0" % len(data) + data).hexdigest()
        if digest != listed:
            differing.append(name)
    problems = []
    if differing:
        shown = ", ".join(os.fsdecode(name) for name in differing[:5])
        problems.append(
            f"the runner checkout's bytes differ from HEAD's for {len(differing)} "
            f"tracked files ({shown}); git status can miss an edit its index "
            "hides (assume-unchanged, skip-worktree or core.ignoreStat)"
        )
    untracked_loaded = []
    for name, module in list(modules.items()):
        file = getattr(module, "__file__", None)
        if not isinstance(file, str):
            continue
        unresolved = Path(os.path.abspath(file))
        resolved = Path(file).resolve()
        if not (unresolved.is_relative_to(root) or resolved.is_relative_to(root)):
            continue
        if unresolved.is_relative_to(root):
            relative = unresolved.relative_to(root)
        else:
            relative = resolved.relative_to(root)
        if os.fsencode(relative.as_posix()) not in tracked:
            untracked_loaded.append(
                f"the runner loaded {name} from {unresolved}, which HEAD doesn't track"
            )
    if untracked_loaded:
        problems.extend(untracked_loaded)
    importable_untracked = [
        name
        for name in others.split(b"\0")
        if name and importable_untracked_name(raw_root, name)
    ]
    if importable_untracked:
        shown = ", ".join(os.fsdecode(name) for name in importable_untracked[:5])
        problems.append(
            f"the runner checkout holds {len(importable_untracked)} untracked "
            f"files an import could load ({shown}); one could run in place of a "
            "tracked module"
        )
    return problems


def bytecode_problems(interpreter=None) -> list[str]:
    """The runner and its tool workers compile every module from its source.

    CPython runs a cached .pyc whose header matches its source's
    whole-second mtime and size without reading the source, and -B stops
    only writes. The tool workers are spawned interpreters, which inherit
    -B, -E, -I and the environment but no -X pycache_prefix, so the prefix
    must come from PYTHONPYCACHEPREFIX, read by an interpreter that reads
    its environment, and name an empty directory, with writes off."""
    interpreter = interpreter or sys
    prefix = interpreter.pycache_prefix
    try:
        cached = os.listdir(prefix) if prefix else None
    except OSError:
        cached = None
    flags = interpreter.flags
    inherited = (
        not flags.ignore_environment and os.environ.get("PYTHONPYCACHEPREFIX") == prefix
    )
    if flags.dont_write_bytecode and inherited and cached == []:
        return []
    return [
        "the runner must start with bytecode writes off (-B or "
        "PYTHONDONTWRITEBYTECODE) and PYTHONPYCACHEPREFIX naming an empty "
        "directory, read from its environment (no -E or -I), so neither it "
        "nor its tool workers can run cached bytecode in place of the "
        f"checkout's files (writes off {bool(flags.dont_write_bytecode)}, "
        f"environment read {not flags.ignore_environment}, "
        f"cache prefix {prefix!r})"
    ]


def import_places():
    """Where a stage process may import from: path entries that
    are exactly this checkout's root or scripts folder or a standard-library
    entry of the base install, or lie inside the launching interpreter's
    site-packages; module files inside this checkout, the standard library or
    site-packages."""
    base = sysconfig.get_paths(vars=dict(BASE_INSTALL_VARS))
    paths = sysconfig.get_paths()
    stdlib = Path(base["stdlib"]).resolve()
    platstdlib = Path(base["platstdlib"]).resolve()
    version = f"python{sys.version_info.major}{sys.version_info.minor}"
    archive = (Path(sys.base_prefix) / "lib" / f"{version}.zip").resolve()
    site = tuple(Path(paths[key]).resolve() for key in ("purelib", "platlib"))
    dynload = platstdlib / "lib-dynload"
    entries = frozenset({ROOT, ROOT / "scripts", stdlib, platstdlib, dynload, archive})
    return entries, site, (ROOT, stdlib, platstdlib, archive, *site)


def editable_install(dist) -> bool:
    """Whether a distribution is an editable install (PEP 610
    direct_url.json); one whose file can't be decoded counts as one."""
    text = dist.read_text("direct_url.json")
    if text is None:
        return False
    try:
        return bool(json.loads(text).get("dir_info", {}).get("editable"))
    except (ValueError, AttributeError):
        return True


def module_places(module) -> list[Path]:
    """The files a loaded module came from: its __file__, or each __path__
    entry of a namespace package."""
    file = getattr(module, "__file__", None)
    if isinstance(file, str):
        return [Path(file).resolve()]
    try:
        return [Path(p).resolve() for p in getattr(module, "__path__", None) or ()]
    except TypeError:
        return []


def distribution_origin_problems(guarded=GUARDED_DISTRIBUTIONS) -> list[str]:
    """Whether an import of each guarded package would load the file its
    installed metadata names. The version check reads metadata (harness
    :3839-3846) and the import resolves by path, so a source tree earlier on
    the path, or a copy without metadata, passes the one and runs."""
    problems = []
    for name, top in guarded:
        try:
            located = importlib.metadata.distribution(name).locate_file(
                f"{top}/__init__.py"
            )
            expected = Path(located).resolve()
            spec = importlib.util.find_spec(top)
        except (
            importlib.metadata.PackageNotFoundError,
            ImportError,
            ValueError,
        ) as error:
            problems.append(f"{name}'s import origin cannot be checked: {error}")
            continue
        found = spec is not None and spec.origin
        origin = Path(spec.origin).resolve() if found else None
        if origin != expected:
            problems.append(
                f"{top} would load from {origin}, not {expected}, the file "
                f"{name}'s installed metadata names"
            )
    return problems


def import_environment_problems(environ=None) -> list[str]:
    """The refused environment names: every PYTHON name not in IMPORT_ENV_ALLOWED
    and every DYLD_ name. Some change where a process of the stage finds code or
    data, or what the dynamic loader prints. The preflight runs this scan before
    it builds a model profile, beside launch_setting_problems, and
    import_route_problems runs it again for names LiteLLM's load_dotenv adds."""
    environ = os.environ if environ is None else environ
    loader_names = sorted(
        name
        for name in environ
        if name.startswith(IMPORT_ENV_PREFIXES) and name not in IMPORT_ENV_ALLOWED
    )
    if loader_names:
        return [
            f"the environment sets {', '.join(loader_names)}; unset each: "
            "the launch refuses these environment settings"
        ]
    return []


def import_route_problems(
    spawns_workers,
    *,
    environ=None,
    flags=None,
    path=None,
    modules=None,
    distributions=None,
    versions=None,
) -> list[str]:
    """Why a process of this launch could import code other than this
    checkout's tracked files and the launching interpreter's standard library
    and site-packages. Spawned tool workers inherit the executable, the flags
    spawn passes (-P among them), the environment and the import path
    (CPython 3.12 multiprocessing/spawn.py:50-51, :83-95, :173-183,
    :228-229; multiprocessing/util.py:456-460; subprocess.py:320-328) and
    rerun the same startup, so these checks bind what the workers import.
    Item 39 binds the checkout's files and the caches."""
    flags = sys.flags if flags is None else flags
    path = sys.path if path is None else path
    modules = sys.modules if modules is None else modules
    if distributions is None:
        distributions = importlib.metadata.distributions
    if versions is None:
        versions = importlib.metadata.version
    problems = import_environment_problems(environ)
    if spawns_workers and not flags.safe_path:
        problems.append(
            "the runner must start with -P (or PYTHONSAFEPATH set), so its tool "
            "workers and resource tracker, started with -c, don't import from "
            "the working folder"
        )
    entries, site, module_roots = import_places()
    foreign_roots = [
        entry
        for entry in path
        if not entry
        or (
            Path(entry).resolve() not in entries
            and not any(Path(entry).resolve().is_relative_to(s) for s in site)
        )
    ]
    if foreign_roots:
        problems.append(
            f"the import path holds {foreign_roots[:5]!r}, outside this checkout, "
            "the standard library and the environment's site-packages"
        )
    editable = sorted(
        dist.metadata["Name"] for dist in distributions() if editable_install(dist)
    )
    if editable:
        problems.append(
            f"the environment holds editable installs ({', '.join(editable)}), "
            "whose code lies outside its site-packages"
        )
    origin_problems = distribution_origin_problems()
    if origin_problems:
        problems.extend(origin_problems)
    try:
        litellm_version = versions("litellm")
    except importlib.metadata.PackageNotFoundError:
        litellm_version = None
    if litellm_version != pilot.GEMINI_SEARCH_PATCH_LITELLM:
        problems.append(
            f"the environment's litellm is {litellm_version or 'absent'}, not "
            f"{pilot.GEMINI_SEARCH_PATCH_LITELLM}: the stage sends its requests "
            "through LiteLLM and prices them with its bundled cost map, so the "
            "run pins the version the Gemini search patch was checked against"
        )
    foreign_loaded = sorted(
        f"{name} ({place})"
        for name, module in list(modules.items())
        for place in module_places(module)
        if not any(place.is_relative_to(root) for root in module_roots)
    )
    if foreign_loaded:
        problems.append(
            f"{len(foreign_loaded)} loaded modules come from outside this "
            "checkout, the standard library and the environment's "
            f"site-packages ({'; '.join(foreign_loaded[:5])})"
        )
    return problems


NAME_MAX = 255  # characters; this Mac's data volume refuses a longer name
# The longest-write check (r9 code 7) counts a file written through
# write_whole by the temporary name write_whole opens beside it, and holds
# every path a stage writes under PATH_MAX.
PATH_MAX = 1024  # bytes, with the terminating NUL; this Mac's limit
WRITE_TEMP_EXTRA = 22  # write_whole's "." and ".<16 hex>.tmp"


def one_component(value) -> bool:
    """Whether ``value`` can be one folder name under a model's folder, by the
    gate's test (``design_checks.py``'s ``one_component``): text that isn't
    ``""``, ``.`` or ``..``, holds no NUL, UTF-8 can encode, has at most
    NAME_MAX characters and is its own last path component."""
    if (
        not isinstance(value, str)
        or value in ("", ".", "..")
        or "\0" in value
        or len(value) > NAME_MAX
        or Path(value).name != value
    ):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def launch_setting_problems(encoding=None) -> list[str]:
    """The launch shell's settings the preflight refuses before it builds a
    model profile, which imports the extractor and LiteLLM: the request
    settings and the locale. The preflight scans again after that import, for
    names LiteLLM's load_dotenv adds."""
    problems: list[str] = []
    # The launch shell's request settings (r8 code 8): the bundled cost map is
    # required, with LiteLLM's own test of the value, and every other
    # POLICYBENCH_ or LITELLM_ name, and each provider base URL, refuses.
    bundled_cost_map = os.environ.get(BUNDLED_COST_MAP_NAME, "").lower() == "true"
    if not bundled_cost_map:
        problems.append(
            f"the environment must set {BUNDLED_COST_MAP_NAME}=True: without it "
            "LiteLLM loads its cost map from the network at import, which can "
            "change the model entries the treatment registers and the requests "
            "it sends"
        )
    for name in sorted(os.environ):
        if name != BUNDLED_COST_MAP_NAME and (
            name.startswith(AMBIENT_PREFIXES) or name in AMBIENT_NAMES
        ):
            problems.append(
                f"the environment sets {name}; unset it: names of this kind can "
                "change the treatment's requests, and the design doesn't bind them"
            )
    # The runner reads the guard log and pmset in the locale's encoding
    # (read_guard_log, read_power_log). Under any other encoding, a kept excerpt
    # can be valid UTF-8 and still not be the host's bytes.
    encoding = locale.getpreferredencoding(False) if encoding is None else encoding
    try:
        locale_utf8 = codecs.lookup(encoding).name == "utf-8"
    except LookupError:
        locale_utf8 = False
    if not locale_utf8:
        problems.append(
            f"the locale's text encoding is {encoding}, not UTF-8: the stage "
            "reads the host's guard and power logs in it; launch under a UTF-8 "
            "locale or with PYTHONUTF8=1"
        )
    return problems


def preflight(
    design: dict, models: tuple[str, ...], design_sha256: str | None = None
) -> list[str]:
    """Return recorded input problems for every malformed design.

    A MemoryError is no malformed design: it refuses in its own words, naming
    the runs root, after the problems already recorded.
    """
    problems = []
    try:
        if not isinstance(design, dict):
            raise ValueError("the design must be an object")
        return _preflight(design, models, design_sha256, problems)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        RecursionError,
        OverflowError,
        RuntimeError,
    ) as error:
        # A name LiteLLM's import (load_dotenv) added can make a later profile
        # call raise before the post-import rescan; record any newly added
        # refused setting alongside the raise.
        late_settings = [
            p
            for p in (*launch_setting_problems(), *import_environment_problems())
            if p not in problems
        ]
        problems.extend(late_settings)
        return [*problems, f"the design is malformed: {error}"]
    except MemoryError as error:
        # An allocation failure doesn't make the design malformed: name the
        # runs root the preflight was checking.
        runs = design.get("runs") if isinstance(design, dict) else None
        return [
            *problems,
            f"the design for runs {runs!r} cannot be checked: MemoryError: {error}",
        ]


def _preflight(
    design: dict,
    models: tuple[str, ...],
    design_sha256: str | None = None,
    problems: list[str] | None = None,
) -> list[str]:
    """What stops the run from starting."""
    if problems is None:
        problems = []
    early_settings = launch_setting_problems()
    early_settings.extend(import_environment_problems())
    problems.extend(early_settings)
    if early_settings:
        return problems
    missing = [k for k in REQUIRED if k not in design]
    if missing:
        return [f"the design has no {', '.join(missing)}"]
    try:
        stage = stage_for(design)
    except ValueError as error:
        return [str(error)]
    if stage.kind == "calculator" and "frontier_arms" not in design:
        return ["the design has no frontier_arms"]
    mappings = {
        stage.folder_keys[model]: stage.model_arms[model] for model in stage.models
    }
    if any(set(design[key]) != set(labels) for key, labels in mappings.items()) or (
        stage.kind == "web"
        and any(key in design for key in ("frontier_arms", "frontier_models"))
    ):
        return ["the design's arms are not the registered ones"]
    # Run.__init__ converts workers with int(): refuse every value but an int of
    # at least 1 here, before any spend. A bool is an int subclass and refuses.
    # An int above the registered MAX_WORKERS refuses in the bound's words.
    workers = design["workers"]
    if type(workers) is not int or workers < 1:
        problems.append(f"the design's workers must be a positive integer: {workers!r}")
    elif workers > MAX_WORKERS:
        problems.append(
            f"the design's workers must be at most {MAX_WORKERS}: {workers!r}"
        )
    # r8 code 9: the stage and each arm value name one folder under a model's
    # folder, by the gate's test, before any check below joins them to runs.
    # A workers refusal above is listed with them (r9 code 9ii).
    folders = [("stage", design["stage"])]
    for key in mappings:
        if isinstance(design[key], dict):
            folders += [
                (f"{key}.{label}", value) for label, value in design[key].items()
            ]
    bad_folders = [
        f"the design's {where} must be one ordinary path component: {value!r}"
        for where, value in folders
        if not one_component(value)
    ]
    if bad_folders:
        problems.extend(bad_folders)
        return problems
    problems.extend(write_location_problems(design))
    # r9 code 7: every path the stage writes fits PATH_MAX and NAME_MAX.
    problems.extend(longest_write_problems(design))
    problems.extend(restart_manifest_problems(design, stage, design_sha256))
    problems.extend(leftover_stage_problems(design, stage))
    lock_left = stage_lock_problem(Path(design["runs"]))
    if lock_left is not None:
        problems.append(lock_left)
    if (
        stage.kind == "calculator"
        and design.get("overall_cap") != CALCULATOR_OVERALL_CAP
    ):
        problems.append("the calculator design's overall_cap must be 150")
    problems.extend(stage_start_problems(design))
    allocation = allocation_problems(design, stage)
    problems.extend(allocation)
    before_projection = len(problems)
    if not allocation:
        problems.extend(projection_problems(design, stage))
    projection_passed = not allocation and len(problems) == before_projection
    # The December block (d2884): its shape always, and its rule once the
    # November figures and their projection, which gives D, pass. The web
    # design's rule is checked in _web_preflight, whose linked calculator
    # design gives its D.
    december = december_problems(design, stage)
    problems.extend(december)
    if stage.kind == "calculator" and projection_passed and not december:
        problems.extend(december_rule_problems(design, stage, design))
    from confirmatory_no_tools import (
        BOARD_INPUT_ERRORS,
        _board_input,
        stage_problems,
    )

    problems.extend(stage_problems(design))
    if stage.kind == "web":
        problems.extend(web_preflight(design))
        if any(pilot.model_profile(model).provider == "gemini" for model in models):
            try:
                version = importlib.metadata.version("litellm")
            except importlib.metadata.PackageNotFoundError:
                version = "not installed"
            if version != pilot.GEMINI_SEARCH_PATCH_LITELLM:
                problems.append(
                    f"litellm {version} is installed; the Gemini search patch was "
                    f"checked against {pilot.GEMINI_SEARCH_PATCH_LITELLM} only"
                )
    try:
        no_tools_root = Path(design["no_tools"]["runs"]).resolve()
        calculator_root = Path(design["runs"]).resolve()
        if PathIdentity().overlap(no_tools_root, calculator_root):
            problems.append(f"the no-tools and {stage.kind} runs roots overlap")
    except (KeyError, TypeError, OSError, ValueError, RuntimeError) as error:
        problems.append(f"the no-tools runs root is invalid: {error}")
    # r9 code 3: the publishing clone lies apart from every runs root.
    try:
        problems.extend(anchor_clone_overlap_problems(design, stage))
    except (KeyError, TypeError, OSError, ValueError, RuntimeError) as error:
        problems.append(f"the anchor clone overlap cannot be checked: {error}")
    command = design["anchor_command"]
    if (
        not isinstance(command, list)
        or not command
        or shutil.which(str(command[0])) is None
    ):
        problems.append(f"the anchor command {command!r} is not a command here")
    problems.extend(anchor_clone_problems(command, stage))
    problems.extend(rehearsal_problems(design))
    preregistration = Path(design["preregistration"])
    try:
        if (
            _board_input(preregistration, lambda: sha256_file(preregistration))
            != design["frozen_sha256"]
        ):
            problems.append("the frozen copy does not hash to frozen_sha256")
    except ValueError as error:
        problems.append(str(error))
    pool = design["eligible_pool"]
    pool_path = Path(pool["path"])
    try:
        pool_bytes = pool_path.read_bytes()
        if sha256_bytes(pool_bytes) != pool["sha256"]:
            problems.append(f"{pool_path}: the eligible pool does not hash as frozen")
        else:
            ids = [e["id"] for e in json.loads(pool_bytes.decode("utf-8"))]
            pool_repeats = len(set(ids)) != len(ids)
            if pool_repeats:
                problems.append("the eligible pool repeats an id")
            if draw(master_seed(design["frozen_sha256"]), ids) != list(
                design["draw_order"]
            ):
                problems.append(
                    "the draw, recomputed from the stream 'draw', is not the design's"
                )
    except BOARD_INPUT_ERRORS as error:
        problems.append(f"{pool_path}: cannot read the eligible pool: {error}")
    problems.extend(checkout_provenance_problems(design))
    harness = design["treatment_harness"]
    harness_head = subprocess.run(
        ["git", "-C", harness, "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    if harness_head != TREATMENT_COMMIT:
        problems.append(
            f"the treatment harness is at {harness_head[:12]}, "
            f"not {TREATMENT_COMMIT[:12]}"
        )
    board = Path(design["board"])
    try:
        engine = pilot.board_engine(board)
    except BOARD_INPUT_ERRORS as error:
        problems.append(
            f"{board / 'reference_outputs.csv.meta.json'}: "
            f"cannot read the board's engine: {error}"
        )
    else:
        if f"policyengine-us {engine}" != design["engine"]:
            problems.append(
                f"the board's engine {engine} is not the design's {design['engine']}"
            )
        installed = pilot._versions()["policyengine-us"]
        if installed != engine:
            problems.append(f"policyengine-us {installed} is installed, not {engine}")
    for name in mappings:
        if len(set(design[name].values())) != len(design[name]):
            problems.append(f"two {name} share a folder")
    for model in models:
        for label in stage.arms_for(model):
            try:
                arm_profile(model, label)
            except (ValueError, SystemExit) as error:
                problems.append(str(error))
        key = pilot.provider_key(pilot.model_profile(model).model_id)
        if not os.environ.get(key):
            problems.append(f"{model}: {key} is not set")
    # Rescan after LiteLLM's import (load_dotenv): a launch whose shell already
    # set a refused setting returned above, so this lists only names LiteLLM's
    # import added; preflight's handler covers a raise before this point.
    problems.extend(launch_setting_problems())
    # The source the stage runs is the run commit's (r9 code 5): every tracked
    # file holds HEAD's blob, every module loaded from the checkout is
    # tracked, no untracked file could serve an import, and neither the runner
    # nor its tool workers can run cached bytecode in place of the source.
    # After the treatment imports above, so the loaded modules include them.
    checkout_bytes = checkout_byte_problems(pilot.ROOT)
    if checkout_bytes:
        problems.extend(checkout_bytes)
    cached_bytecode = bytecode_problems()
    if cached_bytecode:
        problems.extend(cached_bytecode)
    import_routes = import_route_problems(spawns_workers=True)
    if import_routes:
        problems.extend(import_routes)
    problems.extend(record_leftover_problems(design, stage))
    ac, lid = host_power()
    if not (ac and lid):
        problems.append(
            f"the host is not on AC power with the lid open (AC {ac}, lid open {lid})"
        )
    return problems


def take_stage_lock(runs: Path, design_sha256: str) -> int:
    """Take the runs folder's stage lock before the stage's first write.

    The exclusive create refuses while another launch holds the lock, and
    refuses a lock an earlier launch left: the lock is never removed, so it
    stays as the evidence that a launch took this folder. It records the
    launch's pid, time and design sha256; the descriptor stays open."""
    runs.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(
            runs / STAGE_LOCK,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o644,
        )
    except FileExistsError as error:
        raise ValueError(
            f"{runs}/{STAGE_LOCK} exists: another launch holds this stage, or an "
            "earlier launch stopped; a run is never resumed. If the pid it records "
            "is not running and the folder holds nothing else, that launch stopped "
            "before its first record: remove the lock"
        ) from error
    record = {"pid": os.getpid(), "time": time.time(), "design_sha256": design_sha256}
    try:
        os.write(descriptor, (json.dumps(record) + "\n").encode("utf-8"))
        os.fsync(descriptor)
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run the confirmatory stage")
    run.add_argument("design", type=Path)
    run.add_argument(
        "--workers", type=int, help="engine workers per model: the design's alone"
    )
    run.add_argument("--dry-run", action="store_true", help="check and print the plan")
    resume = sub.add_parser("resume", help="end an operator pause")
    resume.add_argument("design", type=Path)
    resume.add_argument("model")
    resume.add_argument("--note", default="the account was fixed")
    args = parser.parse_args(argv)
    refusal_prefix = (
        "No resume requested" if args.command == "resume" else "The run cannot start"
    )
    try:
        design_bytes = args.design.read_bytes()
        design = json.loads(design_bytes.decode("utf-8"))
        design_sha256 = sha256_bytes(design_bytes)
        if not isinstance(design, dict):
            raise ValueError("the design must be an object")
        stage = stage_for(design)
    except (OSError, ValueError, TypeError, AttributeError, RecursionError) as error:
        print(f"{refusal_prefix}: {error}")
        return 1
    if args.command == "resume":
        try:
            if args.model not in stage.models:
                raise ValueError(
                    f"model {args.model!r} is not in the {stage.kind} stage"
                )
            runs = design.get("runs")
            if not isinstance(runs, str) or not runs.strip():
                raise ValueError("the design must name a usable runs folder")
            folder = Path(runs) / args.model
            write_json(folder / "RESUME.json", {"time": time.time(), "note": args.note})
        except (OSError, ValueError, TypeError) as error:
            print(f"No resume requested: {error}")
            return 1
        print(f"{args.model}: resume requested; the runner resumes within a second")
        return 0
    if args.workers is not None and args.workers != design.get("workers"):
        print(
            f"The run cannot start: --workers {args.workers}, and the design "
            f"runs {design.get('workers')} engine workers per model."
        )
        return 1
    models = stage.models
    problems = preflight(design, models, design_sha256)
    if problems:
        print("The run cannot start:\n" + "\n".join(f"- {p}" for p in problems))
        return 1
    from confirmatory_no_tools import BOARD_INPUT_ERRORS

    board = Path(design["board"])
    try:
        pilot._require_engine(board)
    except BOARD_INPUT_ERRORS as error:
        problems.append(
            f"{board / 'reference_outputs.csv.meta.json'}: "
            f"the board's engine check failed: {error}"
        )
    if problems:
        print("The run cannot start:\n" + "\n".join(f"- {p}" for p in problems))
        return 1
    try:
        plan = Run(design, design_sha256=design_sha256)
    except BOARD_INPUT_ERRORS as error:
        print(f"The run cannot start: {error}")
        return 1
    if args.dry_run:
        for model, lanes in plan.lanes.items():
            sizes = [len(lanes.households(lane)) for lane in (1, 2)]
            print(
                f"{model}: arms {', '.join(lanes.labels)}; lanes {sizes[0]} and "
                f"{sizes[1]} households; cap ${lanes.cap:.2f}, "
                f"reserve ${lanes.reserve:.2f} (from 2026-12-01: "
                f"${lanes.december_cap:.2f}, ${lanes.december_reserve:.2f})"
            )
        print(
            f"no scored output: {sorted(plan.no_output)}; hard ceiling "
            f"${plan.ceiling.budget_usd:.2f} "
            f"(from 2026-12-01: ${plan.ceiling.december_usd:.2f}) "
            f"(${plan.ceiling.spent_usd:.2f} spent before)"
        )
        return 0
    # The stage lock is never removed; stage_lock keeps its descriptor bound
    # until main returns.
    try:
        stage_lock = take_stage_lock(Path(design["runs"]), design_sha256)  # noqa: F841
    except (OSError, ValueError) as error:
        print(f"The run cannot start: {error}")
        return 1
    rechecked = fresh_stage_problems(design, stage)
    if stage.kind == "web":
        rechecked.extend(web_preflight(design))
    if rechecked:
        print("The run cannot start:\n" + "\n".join(f"- {p}" for p in rechecked))
        return 1
    signal.signal(signal.SIGINT, plan.interrupt)
    signal.signal(signal.SIGTERM, plan.interrupt)
    record_gaps = plan.execute()
    if record_gaps:
        print(
            "The stage ended with its record incomplete:\n"
            + "\n".join(f"- {g}" for g in record_gaps)
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
