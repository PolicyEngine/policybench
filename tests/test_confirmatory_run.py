"""The confirmatory runner (scripts/confirmatory_run.py).

The runs here are fakes: a fake provider whose conversations a test plants,
a fake engine pool and a host log sampled every 20 ms, on a fake board. Each
run is checked by `run_problems`, which recomputes, from the files the runner
wrote and nothing else, every rule the run procedure states: the records and
their hashes, each attempt's class and action, the lanes and the schedule,
admission, pauses, stops and the ceiling. The study's differential test runs
the runner and checks its records with the confirmatory report itself.
"""

from __future__ import annotations

import copy
import errno
import fcntl
import hashlib
import importlib
import importlib.metadata
import io
import json
import math
import os
import re
import signal
import stat
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import confirmatory_run as cr  # noqa: E402
import tool_pilot_argon as pilot  # noqa: E402

from policybench.scenarios import Person, Scenario  # noqa: E402

VARIABLES = ["snap", "federal_income_tax_before_refundable_credits"]
POOL = [f"h{i:02d}" for i in range(12)]
N_DRAW = 6
COST = 0.01
TZ = "America/New_York"
PREREG = "A frozen pre-registration for a test.\n"
ENGINE = "2.60.4"
# The harness times requests with the raw wall clock. As in the report, allow
# 0.1 s plus the largest backward step measured from the host's sampled wall
# and monotonic clocks.
CLOCK_SLACK = 0.1
# The anchor command in a test: a copy of the anchors to the test's folder.
ANCHOR_SCRIPT = Path(__file__).resolve().parent / "fake_anchor.py"
# How far apart anchors and their triggers' stops may be in a test, on a
# loaded host.
ANCHOR_SLACK = 30.0
TRIGGER_BOUND = 5.0


@pytest.fixture(autouse=True)
def keep_litellm_gemini_config(monkeypatch):
    """Restore the class descriptors after every test, including fake web runs."""
    from litellm.llms.vertex_ai.gemini.vertex_and_google_ai_studio_gemini import (
        VertexGeminiConfig,
    )

    for name in (
        "_resolve_search_tool_conflict",
        "_drop_search_tools_mixed_with_functions",
    ):
        monkeypatch.setattr(VertexGeminiConfig, name, VertexGeminiConfig.__dict__[name])
    return VertexGeminiConfig


# The names the runner's preflight refuses in the launch shell
# (scripts/confirmatory_run.py, AMBIENT_PREFIXES and AMBIENT_NAMES), written out
# here so that a reversion of those constants doesn't change what a test clears.
AMBIENT_REFUSED_PREFIXES = ("POLICYBENCH_", "LITELLM_")
AMBIENT_REFUSED_NAMES = (
    "OPENAI_BASE_URL",
    "OPENAI_API_BASE",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_API_BASE",
    "GEMINI_API_BASE",
)


@pytest.fixture(autouse=True)
def clear_ambient_request_settings(monkeypatch):
    """Start every test with none of the names the preflight refuses and with
    the bundled cost map it requires, so a shell that sets one of them, or
    lacks the cost map, fails no unrelated node (r8 code 8)."""
    for name in list(os.environ):
        if name.startswith(AMBIENT_REFUSED_PREFIXES) or name in AMBIENT_REFUSED_NAMES:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("LITELLM_LOCAL_MODEL_COST_MAP", "True")


@pytest.fixture(autouse=True)
def clear_import_route_settings(monkeypatch):
    """Start every test without any PYTHON* or DYLD_* setting the import-route
    scan refuses (such as the runner suite's PYTHONPATH), so an unrelated
    preflight doesn't return at the early environment scan."""
    for name in list(os.environ):
        if (
            name.startswith(cr.IMPORT_ENV_PREFIXES)
            and name not in cr.IMPORT_ENV_ALLOWED
        ):
            monkeypatch.delenv(name, raising=False)


COLLECTION_SETTINGS_RULE = (
    "a test session starts without the settings the runner refuses, "
    "other than the kept test inputs rule"
)


def test_collection_starts_without_refused_settings(tmp_path):
    checkout_root = Path(__file__).resolve().parents[1]
    node = (
        "tests/collection_settings_probe.py"
        "::test_the_extractor_s_import_time_timeout_is_its_default"
    )
    env = dict(
        os.environ,
        POLICYBENCH_THINKING_CLAUDE_REQUEST_TIMEOUT_SECONDS="301",
        POLICYBENCH_R5F_PROBE="1",
        OPENAI_BASE_URL="http://r5f.invalid",
        POLICYBENCH_FREE_MEAL_REPORT="/nonexistent-r5f-report",
        POLICYBENCH_FREE_MEAL_SETS="/nonexistent-r5f-sets",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
    )
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "--basetemp",
        str(tmp_path / "bt"),
        node,
    ]
    positive = subprocess.run(
        command,
        cwd=checkout_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    positive_lines = positive.stdout.strip().splitlines()
    positive_summary = positive_lines[-1] if positive_lines else ""
    assert (
        positive.returncode == 0
        and "1 passed" in positive_summary
        and not any(word in positive_summary for word in ("failed", "error", "skipped"))
    ), (
        f"{COLLECTION_SETTINGS_RULE}: positive run rc {positive.returncode}, "
        f"summary {positive_summary!r}, stdout {positive.stdout!r}, "
        f"stderr {positive.stderr!r}"
    )

    control = subprocess.run(
        [*command[:3], "--noconftest", *command[3:]],
        cwd=checkout_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    control_output = control.stdout + control.stderr
    control_lines = control.stdout.strip().splitlines()
    control_summary = control_lines[-1] if control_lines else ""
    assert (
        control.returncode == 1
        and "1 failed" in control_summary
        and "collection probe: import-time settings" in control_output
    ), (
        f"{COLLECTION_SETTINGS_RULE}: --noconftest control rc {control.returncode}, "
        f"summary {control_summary!r}, stdout {control.stdout!r}, "
        f"stderr {control.stderr!r}"
    )


def test_conftest_refused_tuples_match_runner(monkeypatch):
    import tests.conftest as runner_conftest

    assert runner_conftest.AMBIENT_PREFIXES == cr.AMBIENT_PREFIXES, (
        f"{COLLECTION_SETTINGS_RULE}: conftest AMBIENT_PREFIXES "
        f"{runner_conftest.AMBIENT_PREFIXES!r} != {cr.AMBIENT_PREFIXES!r}"
    )
    assert runner_conftest.AMBIENT_NAMES == cr.AMBIENT_NAMES, (
        f"{COLLECTION_SETTINGS_RULE}: conftest AMBIENT_NAMES "
        f"{runner_conftest.AMBIENT_NAMES!r} != {cr.AMBIENT_NAMES!r}"
    )
    assert runner_conftest.BUNDLED_COST_MAP_NAME == cr.BUNDLED_COST_MAP_NAME, (
        f"{COLLECTION_SETTINGS_RULE}: conftest BUNDLED_COST_MAP_NAME "
        f"{runner_conftest.BUNDLED_COST_MAP_NAME!r} != {cr.BUNDLED_COST_MAP_NAME!r}"
    )
    monkeypatch.delenv(cr.BUNDLED_COST_MAP_NAME, raising=False)
    runner_conftest.pytest_configure(None)
    assert os.environ.get(cr.BUNDLED_COST_MAP_NAME) == "True", (
        f"{COLLECTION_SETTINGS_RULE}: pytest_configure left "
        f"{cr.BUNDLED_COST_MAP_NAME}={os.environ.get(cr.BUNDLED_COST_MAP_NAME)!r}"
    )


def test_conftest_kept_test_inputs_are_exact():
    import tests.conftest as runner_conftest

    expected = ("POLICYBENCH_FREE_MEAL_REPORT", "POLICYBENCH_FREE_MEAL_SETS")
    assert runner_conftest.KEPT_TEST_INPUTS == expected, (
        f"{COLLECTION_SETTINGS_RULE}: conftest KEPT_TEST_INPUTS "
        f"{runner_conftest.KEPT_TEST_INPUTS!r} != {expected!r}"
    )


def test_kept_test_inputs_do_not_appear_in_production_paths():
    import tests.conftest as runner_conftest

    checkout_root = Path(__file__).resolve().parents[1]
    patterns = [
        part for name in runner_conftest.KEPT_TEST_INPUTS for part in ("-e", name)
    ]
    result = subprocess.run(
        [
            "git",
            "-C",
            str(checkout_root),
            "grep",
            "-n",
            "-F",
            *patterns,
            "--",
            "scripts/",
            "policybench/",
        ],
        capture_output=True,
        text=True,
        env={"PATH": os.environ.get("PATH", ""), "HOME": ""},
    )
    assert result.returncode == 1 and result.stdout == "" and result.stderr == "", (
        f"{COLLECTION_SETTINGS_RULE}: git grep over scripts/ and policybench/ "
        f"gave rc {result.returncode}, stdout {result.stdout!r}, "
        f"stderr {result.stderr!r}"
    )


# ---------------------------------------------------------------- streams


def test_the_master_seed_is_the_first_sixteen_hex_digits():
    sha = hashlib.sha256(b"x").hexdigest()
    assert cr.master_seed(sha) == int(sha[:16], 16)
    with pytest.raises(ValueError):
        cr.master_seed("not a sha")


def test_a_stream_is_keyed_by_its_name_alone():
    a = cr.stream(7, "order/m").integers(0, 1 << 30, 5)
    b = cr.stream(7, "order/m").integers(0, 1 << 30, 5)
    c = cr.stream(7, "order/n").integers(0, 1 << 30, 5)
    assert list(a) == list(b) and list(a) != list(c)
    key = int.from_bytes(hashlib.sha256(b"draw").digest()[:8], "big")
    want = np.random.default_rng(np.random.SeedSequence(7, spawn_key=(key,)))
    assert list(cr.stream(7, "draw").integers(0, 100, 8)) == list(
        want.integers(0, 100, 8)
    )


@settings(deadline=None)
@given(st.integers(0, (1 << 64) - 1), st.integers(1, 12))
def test_the_draw_is_seeded_and_without_replacement(master, n):
    got = cr.draw(master, list(reversed(POOL)), n=n)
    assert got == cr.draw(master, POOL, n=n)  # the pool is sorted first
    assert len(set(got)) == n and set(got) <= set(POOL)


def test_orders_are_permutations_drawn_for_every_household_in_draw_order():
    got = cr.orders(9, "m", POOL, cr.ARMS)
    assert list(got) == POOL
    assert all(sorted(o) == sorted(cr.ARMS) for o in got.values())
    generator = cr.stream(9, "order/m")
    assert got[POOL[0]] == [str(a) for a in generator.permutation(list(cr.ARMS))]
    # The first households' orders do not depend on the later ones.
    assert cr.orders(9, "m", POOL[:3], cr.ARMS) == {s: got[s] for s in POOL[:3]}


# ---------------------------------------------------------------- arms


def test_arm_strings_follow_the_harness_feature_order():
    assert cr.arm_string("pe") == "pe"
    assert cr.arm_string("pe3") == cr.arm_string("pe3-b") == "pe3"
    for label, dropped in cr.DROPPED.items():
        if dropped:
            kept = [f for f in pilot.TOOL_FEATURES if f not in dropped]
            assert cr.arm_string(label) == "pe:" + "+".join(kept)


@pytest.mark.parametrize("model", cr.CHEAP + cr.FRONTIER)
def test_each_arm_has_its_registered_features(model):
    for label in cr.ARMS if model in cr.CHEAP else cr.FRONTIER_ARMS:
        profile = cr.arm_profile(model, label)
        dropped = cr.DROPPED[label]
        want = set() if dropped is None else set(pilot.TOOL_FEATURES) - set(dropped)
        assert profile.uses_calculator and set(profile.tool_features) == want
        assert profile.prompt_version == cr.PROMPT_VERSION


def test_an_arm_whose_features_are_not_registered_is_refused(monkeypatch):
    # The harness builds an arm's features from its arm string: a string that
    # does not give the label's registered features is refused.
    monkeypatch.setattr(cr, "arm_string", lambda label: "pe:names+labels")
    with pytest.raises(ValueError, match="features"):
        cr.arm_profile("gpt-6-luna", "loo-flat")


def test_stage_table_registers_the_calculator_and_web_models_arms_and_folders():
    calculator, web = cr.STAGES["calculator"], cr.STAGES["web"]
    assert calculator.models == cr.CHEAP + cr.FRONTIER
    assert calculator.model_arms == {
        m: cr.ARMS if m in cr.CHEAP else cr.FRONTIER_ARMS for m in calculator.models
    }
    assert calculator.folder_keys == {
        m: "arms" if m in cr.CHEAP else "frontier_arms" for m in calculator.models
    }
    assert calculator.order_stream == "order/{model}"
    assert calculator.profile_rule == "calculator"
    assert calculator.arms_for("gemini-3.1-pro-preview") == cr.FRONTIER_ARMS
    assert calculator.folder_key_for("gemini-3.1-pro-preview") == "frontier_arms"
    assert web.models == ("gpt-6-luna", "gemini-3.5-flash-lite", "claude-sonnet-5.5")
    assert web.model_arms == {m: ("web", "web+pe3") for m in web.models}
    assert web.folder_keys == {m: "arms" for m in web.models}
    assert web.order_stream == "order/web/{model}"
    assert web.profile_rule == "web"
    with pytest.raises(KeyError, match="no model in the web stage"):
        web.arms_for("gemini-3.1-pro-preview")
    with pytest.raises(KeyError, match="no model in the web stage"):
        web.folder_key_for("gemini-3.1-pro-preview")


@pytest.mark.parametrize("kind", [None, "", "unknown", [], 7])
def test_design_kind_is_required_and_registered_before_any_stage_starts(kind):
    design = {} if kind is None else {"kind": kind}
    with pytest.raises(ValueError, match="kind must be calculator or web"):
        cr.stage_for(design)
    with pytest.raises(ValueError, match="kind must be calculator or web"):
        cr.Run(design, design_sha256="0" * 64)


@pytest.mark.parametrize("label", cr.WEB_ARMS)
@pytest.mark.parametrize("model", cr.WEB_MODELS)
def test_web_arm_profile_keeps_search_the_benchmark_rule_and_its_calculator(
    label, model
):
    profile = cr.arm_profile(model, label)
    assert profile.arm == label and profile.uses_web
    assert profile.benchmark_search_rule is True
    assert profile.prompt_version == cr.PROMPT_VERSION
    assert profile.uses_calculator == (label == "web+pe3")
    assert set(profile.tool_features) == (
        set(pilot.TOOL_FEATURES) if profile.uses_calculator else set()
    )


def first_gemini_http_body(monkeypatch, label):
    """Run the harness's initial request through the real LiteLLM HTTP path."""
    import httpx

    class BodyCaptured(BaseException):
        pass

    captured = []

    def capture(self, request, **kwargs):
        assert request.method == "POST"
        assert request.url.host == "generativelanguage.googleapis.com"
        captured.append(json.loads(request.content))
        raise BodyCaptured

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-no-network")
    monkeypatch.setattr(httpx.Client, "send", capture)
    profile = cr.arm_profile("gemini-3.5-flash-lite", label)
    # run_household calls build_initial_request and assembles the actual first
    # turn, including submit_outputs and the arm's calculator/search tools.
    with pytest.raises(BodyCaptured):
        pilot.run_household(
            scenario("h00"),
            VARIABLES,
            lambda arguments: pytest.fail("the captured request cannot call a tool"),
            cr.default_completion(profile),
            pilot.Spend(1.0),
            profile=profile,
        )
    assert len(captured) == 1
    return captured[0]


@pytest.mark.parametrize("label", cr.WEB_ARMS)
def test_gemini_web_http_body_keeps_search_beside_function_declarations(
    monkeypatch, label, world
):
    world(kind="web", models=("gemini-3.5-flash-lite",)).execute()
    body = first_gemini_http_body(monkeypatch, label)
    assert any("googleSearch" in tool for tool in body["tools"]), (
        "the patched Gemini HTTP body must offer googleSearch"
    )
    functions = {
        function["name"]
        for tool in body["tools"]
        for function in tool.get("function_declarations", [])
    }
    assert functions == (
        {"submit_outputs", "calculate_household"}
        if label == "web+pe3"
        else {"submit_outputs"}
    ), "the Gemini HTTP body must retain every function declaration"


@pytest.mark.parametrize("label", cr.WEB_ARMS)
def test_unpatched_gemini_web_http_body_drops_search_beside_functions(
    monkeypatch, label, keep_litellm_gemini_config
):
    config = keep_litellm_gemini_config
    original = {
        name: config.__dict__[name]
        for name in (
            "_resolve_search_tool_conflict",
            "_drop_search_tools_mixed_with_functions",
        )
    }
    pilot.allow_gemini_search_with_functions()
    for name, descriptor in original.items():
        monkeypatch.setattr(config, name, descriptor)
    body = first_gemini_http_body(monkeypatch, label)
    assert not any("googleSearch" in tool for tool in body["tools"]), (
        "the unpatched control must expose LiteLLM's removal of googleSearch"
    )
    assert any("function_declarations" in tool for tool in body["tools"]), (
        "the unpatched control must still reach Gemini's function declarations"
    )


@pytest.mark.parametrize(
    "label,changed,message",
    [
        ("web", {"uses_web": False}, "no web search"),
        ("web+pe3", {"uses_web": False}, "no web search"),
        ("web", {"uses_calculator": True}, "gives a calculator"),
        ("web+pe3", {"uses_calculator": False}, "full calculator features"),
        ("web", {"benchmark_search_rule": False}, "benchmark-search rule"),
    ]
    + [
        (
            "web+pe3",
            {"tool_features": set(pilot.TOOL_FEATURES) - {feature}},
            "full calculator features",
        )
        for feature in pilot.TOOL_FEATURES
    ],
)
def test_web_arm_profile_refuses_each_wrong_profile_alone(
    monkeypatch, label, changed, message
):
    from types import SimpleNamespace

    original = cr.arm_profile("gpt-6-luna", label)
    values = {
        name: getattr(original, name)
        for name in (
            "uses_web",
            "uses_calculator",
            "tool_features",
            "benchmark_search_rule",
        )
    }
    monkeypatch.setattr(
        pilot, "model_profile", lambda *a, **k: SimpleNamespace(**{**values, **changed})
    )
    with pytest.raises(ValueError, match=message):
        cr.arm_profile("gpt-6-luna", label)


def test_web_orders_use_the_web_stream_for_every_drawn_household():
    got = cr.orders(9, cr.WEB_MODELS[0], POOL, cr.WEB_ARMS, kind="web")
    generator = cr.stream(9, "order/web/gpt-6-luna")
    assert got == {
        sid: [str(a) for a in generator.permutation(list(cr.WEB_ARMS))] for sid in POOL
    }
    assert cr.orders(9, cr.WEB_MODELS[0], POOL[:3], cr.WEB_ARMS, kind="web") == {
        sid: got[sid] for sid in POOL[:3]
    }


def litellm_names(groups) -> set[str]:
    """The names of litellm's exception classes under any of `groups`."""
    import inspect

    import litellm

    found = set()
    for module in (litellm, litellm.exceptions):
        for obj in vars(module).values():
            if inspect.isclass(obj) and issubclass(obj, BaseException):
                if issubclass(obj, groups):
                    found.add(obj.__name__)
    return found


def test_the_error_classes_are_policybench_s():
    """A record keeps the raised class's name, and the harness groups classes
    by inheritance: so each list holds every litellm class under the
    harness's group."""
    from policybench import eval_no_tools as e

    fatal = litellm_names(e.MODEL_FATAL_ERRORS)
    retryable = litellm_names(e.RETRYABLE_PROVIDER_ERRORS) - fatal
    assert cr.REQUEST | cr.ACCOUNT == fatal
    assert cr.TRANSPORT - {"RequestWallTimeoutError"} == retryable
    assert "RequestWallTimeoutError" in {
        c.__name__ for c in e.RETRYABLE_PROVIDER_ERRORS
    }
    assert {"ContentPolicyViolationError", "RejectedRequestError"} <= cr.REQUEST
    assert not cr.REQUEST & cr.ACCOUNT
    assert not cr.TRANSPORT & (cr.REQUEST | cr.ACCOUNT)
    assert cr.TIMEOUTS <= cr.TRANSPORT


# ---------------------------------------------------------------- classes


def record(status="complete", error=None, turns=1, calls=(), truncated=False):
    """`truncated`: the record's last turn is a truncated one, its escalated
    request then failing (with `turns` - 1 completed turns before it)."""
    turn = {"calls": [{"result": r} for r in calls]}
    out = [dict(turn) for _ in range(turns)]
    if truncated:
        out = out[: max(turns - 1, 0)] + [{"truncated_and_retried": True}]
    return {"status": status, "error": error, "turns": out}


class AlwaysTrouble:
    def trouble(self, start, end):
        return "memory pressure"


CASES = [
    (record(), "ok"),
    (record("incomplete"), "ok"),
    (record("turn_limit"), "ok"),
    (record("provider_error", "RateLimitError: slow down"), "provider"),
    (record("provider_error", "BadRequestError: too long"), "model"),
    (record("provider_error", "BadRequestError: bad", turns=0), "harness"),
    (record("provider_error", "BadRequestError: x", truncated=True), "harness"),
    (record("provider_error", "BadRequestError: x", 2, truncated=True), "model"),
    (record("provider_error", "ContentPolicyViolationError: x", turns=0), "harness"),
    (record("provider_error", "ContentPolicyViolationError: x"), "model"),
    (record("provider_error", "RejectedRequestError: x", turns=0), "harness"),
    # The escalated request's timeout is the model's long generation.
    (record("provider_error", "Timeout: 300 s", truncated=True), "model"),
    (record("provider_error", "Timeout: 300 s", 3, truncated=True), "model"),
    (record("provider_error", "Timeout: 300 s"), "provider"),
    # A truncated return is a return: no longer `none`.
    (record("provider_error", "RateLimitError: x", truncated=True), "provider"),
    (
        record("provider_error", "ProviderEmpty: no choices", truncated=True),
        "inconclusive",
    ),
    (record("provider_error", "ProviderEmpty: no choices", turns=0), "none"),
    (record("provider_error", "JSONSchemaValidationError: x"), "provider"),
    (record("provider_error", "AuthenticationError: key", turns=0), "operator"),
    (record("provider_error", "RateLimitError: insufficient_quota"), "operator"),
    (record("provider_error", "ProviderEmpty: no choices"), "inconclusive"),
    (record("provider_error", "RateLimitError: x", turns=0), "none"),
    (
        record("harness_error", "RuntimeError: every tool worker was lost", turns=0),
        "none",
    ),
    (record("harness_error", "the tool pool had no worker"), "inconclusive"),
    (record("budget_stop"), "ceiling"),
    (record("budget_stop", turns=0), "ceiling"),
    (record(calls=[{"error": "timeout", "message": "slow"}]), "inconclusive"),
    (
        record(calls=[{"error": "engine", "message": "tool worker failed: EOF"}]),
        "inconclusive",
    ),
    (record(calls=[{"error": "engine", "message": "MemoryError: x"}]), "inconclusive"),
    (record(calls=[{"error": "engine", "message": "ValueError: no person"}]), "model"),
    (record(calls=[{"results": {"snap": {"error": "OSError: disk"}}}]), "inconclusive"),
    (record(calls=[{"results": {"snap": {"error": "KeyError: x"}}}]), "model"),
    # The explain feature's trace of a variable, which catches its own errors.
    (
        record(calls=[{"explanations": {"snap": {"error": "MemoryError: x"}}}]),
        "inconclusive",
    ),
    (
        record(calls=[{"explanations": {"snap": {"error": "OSError: disk"}}}]),
        "inconclusive",
    ),
    (record(calls=[{"explanations": {"snap": {"error": "KeyError: x"}}}]), "model"),
    (record(calls=[{"explanations": {"snap": {"value": 1.0}}}]), "ok"),
    (record("running"), "inconclusive"),
]


@pytest.mark.parametrize("rec, want", CASES)
def test_each_failure_takes_its_class(rec, want):
    assert cr.classify(rec, 0.0, 1.0, None)[0] == want


@pytest.mark.parametrize("rec, want", CASES)
def test_host_trouble_outranks_every_class_but_the_early_four(rec, want):
    got = cr.classify(rec, 0.0, 1.0, AlwaysTrouble())[0]
    assert got == (want if want in cr.EARLY else "host")


@pytest.mark.parametrize("rec, want", CASES)
def test_an_early_class_needs_no_host_evidence(rec, want):
    early = cr.classify(rec, 0.0, 1.0, None)[0]
    assert (early in cr.EARLY) == (want in cr.EARLY)


def test_actions_follow_the_class_and_the_attempt():
    for cls in ("ok", "model", "provider", "host", "none", "operator", "harness"):
        for n in (1, 2, 3):
            got = cr.action(cls, n)
            if cls == "harness":
                assert got == "stop"
            elif cls in ("provider", "host", "none") and n <= 2:
                assert got == "rerun"
            elif cls == "operator" and n <= 2:
                assert got == "pause-rerun"
            else:
                assert got == "stands"
    assert cr.action("ceiling", 1) == "stopped"
    assert cr.action("inconclusive", 1) == "stands"


# ---------------------------------------------------------------- host evidence


def guard_line(t: float, what: str) -> str:
    stamp = datetime.fromtimestamp(t, ZoneInfo(TZ)).strftime("%Y-%m-%d %H:%M:%S")
    return f"{stamp} [poll] lid closed on battery: {what} pids: 1 2"


def power_line(t: float, kind: str) -> str:
    stamp = datetime.fromtimestamp(t, ZoneInfo(TZ)).strftime("%Y-%m-%d %H:%M:%S %z")
    return f"{stamp} {kind:<20}\t{kind} due to a test"


def test_guard_pauses_and_power_sleeps_are_spans():
    t = 1_800_000_000.0
    guard = "\n".join(
        [
            guard_line(t, "paused"),
            guard_line(t + 10, "resumed"),
            "junk",
            guard_line(t + 20, "paused"),
        ]
    )
    assert cr.guard_spans(guard, TZ, end=t + 99) == [
        (t, t + 10, "guard pause"),
        (t + 20, t + 99, "guard pause"),
    ]
    power = "\n".join(
        [
            power_line(t, "Sleep"),
            power_line(t + 5, "DarkWake"),
            power_line(t + 7, "Sleep"),
        ]
    )
    assert cr.power_spans(power, end=t + 50) == [
        (t, t + 5, "sleep"),
        (t + 7, t + 50, "sleep"),
    ]


def test_an_excerpt_keeps_the_lines_stamped_in_its_window():
    t = 1_800_000_000.0
    text = "\n".join(guard_line(t + k, "paused") for k in (-5, 0, 5, 10)) + "\nx"
    zone = ZoneInfo(TZ)
    kept = cr.excerpt(text, lambda x: cr.guard_times(x, zone), t, t + 5)
    assert kept.splitlines() == [guard_line(t, "paused"), guard_line(t + 5, "paused")]


class Readers:
    """The host log's inputs, which a test can change while it runs."""

    def __init__(self):
        self.pressure = 1
        self.pressing = 0  # attempts under way that raise the pressure
        self.stall = 0.0
        self.guard: list[str] = []
        self.power: list[str] = []
        self.lock = threading.Lock()

    def read_pressure(self):
        with self.lock:
            stall, self.stall = self.stall, 0.0
        if stall:
            time.sleep(stall)
        return 2 if self.pressing else self.pressure

    def host(self, folder):
        return cr.HostLog(
            folder,
            timezone=TZ,
            interval=0.02,
            read_load=lambda: (1.0, 2.0, 3.0),
            read_pressure=self.read_pressure,
            read_guard=lambda: "\n".join(self.guard),
            read_power=lambda: "\n".join(self.power),
        )


def wait_for_samples(log: Path, enough, seconds: float = 5.0) -> None:
    """Wait until the host log's complete samples satisfy `enough`. A loaded
    host can stretch the 0.02 s sampler past any fixed sleep."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        text = log.read_text() if log.exists() else ""
        if enough([json.loads(x) for x in text.split("\n")[:-1]]):
            return
        time.sleep(0.01)


@pytest.fixture
def fast(monkeypatch):
    """Short evidence windows, with room for the shared host's scheduler.
    Intentional gaps scale with this bound; ordinary stalls must not turn
    an untouched fake run into a host-failure test."""
    monkeypatch.setattr(cr, "PRESSURE_WINDOW", 0.06)
    monkeypatch.setattr(cr, "HOST_LOG_GAP", 5.0)
    monkeypatch.setattr(cr, "WAIT_SECONDS", 0.005)
    monkeypatch.setattr(cr, "HOUSEHOLDS", N_DRAW)
    monkeypatch.setattr(cr, "SAMPLER_SILENCE", 1.0)
    monkeypatch.setattr(cr, "READ_WAIT", 0.01)
    monkeypatch.setattr(cr, "ANCHOR_SECONDS", 0.3)
    handlers = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    yield
    for signum, handler in handlers.items():
        signal.signal(signum, handler)


def test_the_host_log_samples_and_closes(tmp_path, fast):
    readers = Readers()
    host = readers.host(tmp_path)
    wait_for_samples(tmp_path / "host-log.jsonl", lambda samples: len(samples) >= 4)
    host.close()
    meta = json.loads((tmp_path / "host.json").read_text())
    samples = [
        json.loads(x) for x in (tmp_path / "host-log.jsonl").read_text().splitlines()
    ]
    assert meta["timezone"] == TZ and meta["start"] <= samples[0]["time"]
    assert samples[-1]["time"] <= meta["end"]
    assert len(samples) >= 4
    assert samples[0]["load1"] == 1.0 and samples[0]["pressure"] == 1
    times = [s["time"] for s in samples]
    assert times == sorted(times)


def test_pressure_near_an_attempt_is_host_trouble_once_settled(tmp_path, fast):
    readers = Readers()
    host = readers.host(tmp_path)
    start = time.time()
    readers.pressure = 2
    wait_for_samples(
        tmp_path / "host-log.jsonl",
        lambda samples: any(x["pressure"] == 2 for x in samples),
    )
    readers.pressure = 1
    end = time.time()
    host.wait_settled(end)
    assert host.settled(end)
    host.refresh(after=end)
    assert host.trouble(start, end) == "memory pressure"
    assert host.trouble(end + 1, end + 2) is None
    host.close()


def test_a_stalled_host_log_is_a_gap(tmp_path, fast):
    readers = Readers()
    host = readers.host(tmp_path)
    time.sleep(0.03)
    start = time.time()
    stall = cr.HOST_LOG_GAP + 0.3
    readers.stall = stall
    time.sleep(stall + 0.05)
    end = time.time()
    host.wait_settled(end)
    host.refresh(after=end)
    assert host.trouble(start, end) == "host log gap"
    host.close()


def test_guard_pauses_and_sleeps_reach_an_attempt_after_a_refresh(tmp_path, fast):
    readers = Readers()
    host = readers.host(tmp_path)
    start = time.time()
    readers.guard += [guard_line(start, "paused"), guard_line(start + 1, "resumed")]
    end = time.time()
    host.wait_settled(end)
    assert host.trouble(start, end) is None  # not read yet
    host.refresh(after=end)
    assert host.trouble(start, end) == "guard pause"
    readers.guard.clear()
    readers.power += [power_line(start, "Sleep"), power_line(start + 1, "Wake")]
    host.refresh(after=time.time())
    assert host.trouble(start, end) == "sleep"
    host.close()
    assert "Sleep" in (tmp_path / "pmset.log").read_text()


def test_a_failed_pressure_reading_is_no_sample(tmp_path, fast):
    """A sample with no pressure reading is written, but it is no sample: a
    failing reading under pressure would hide the evidence the rule reads,
    so the silence it leaves is a gap."""
    readers = Readers()
    host = readers.host(tmp_path)
    time.sleep(0.03)
    start = time.time()
    readers.pressure = None
    time.sleep(cr.HOST_LOG_GAP + 0.2)
    readers.pressure = 1
    end = time.time()
    host.wait_settled(end)
    host.refresh(after=end)
    assert host.trouble(start, end) == "host log gap"
    host.close()
    samples = [
        json.loads(x) for x in (tmp_path / "host-log.jsonl").read_text().splitlines()
    ]
    assert any(x["pressure"] is None for x in samples)
    folder_host = host_from_files(tmp_path)
    assert folder_host.trouble(start, end) == "host log gap"  # the report's reading


def test_the_host_log_is_a_hash_chain_with_a_monotonic_time(tmp_path, fast):
    readers = Readers()
    host = readers.host(tmp_path)
    time.sleep(0.1)
    host.close()
    path = tmp_path / "host-log.jsonl"
    assert chain_problems(path, cr.HOST_SEED) == []
    lines = path.read_text().splitlines()
    assert host.heads() == {"lines": len(lines), "sha256": cr.line_sha(lines[-1])}
    ticks = [json.loads(x)["monotonic"] for x in lines]
    assert ticks == sorted(ticks)


def test_a_failed_log_read_is_tried_again(tmp_path, fast):
    calls = []

    def power():
        calls.append(1)
        if len(calls) <= 2:
            raise subprocess.CalledProcessError(1, ["pmset"])
        return ""

    host = cr.HostLog(
        tmp_path,
        timezone=TZ,
        interval=0.02,
        read_load=lambda: (1.0, 2.0, 3.0),
        read_pressure=lambda: 1,
        read_guard=lambda: "",
        read_power=power,
    )
    host.refresh(after=time.time())
    assert len(calls) == 3  # two failures, then a read
    host.close()
    assert (tmp_path / "pmset.log").exists()


def test_logs_that_cannot_be_read_are_a_runner_error(tmp_path, fast):
    def power():
        raise subprocess.TimeoutExpired(["pmset"], 120)

    host = cr.HostLog(
        tmp_path,
        timezone=TZ,
        interval=0.02,
        read_load=lambda: (1.0, 2.0, 3.0),
        read_pressure=lambda: 1,
        read_guard=lambda: "",
        read_power=power,
    )
    with pytest.raises(cr.HostEvidenceError):
        host.refresh(after=time.time())
    host.close()
    assert "TimeoutExpired" in (tmp_path / "host-error.txt").read_text()
    assert not (tmp_path / "pmset.log").exists()


def test_a_sampler_whose_samples_fail_is_dead_after_its_silence(tmp_path, fast):
    readers = Readers()
    host = readers.host(tmp_path)
    assert host.dead() is None
    readers.pressure = None
    host.sample()
    time.sleep(cr.SAMPLER_SILENCE + 0.2)
    assert "samples failing since" in host.dead()
    readers.pressure = 1
    host.sample()
    assert host.dead() is None  # a good sample: alive again
    host.close()


# ---------------------------------------------------------------- the ceiling


def test_the_clock_never_goes_back(monkeypatch):
    monkeypatch.setattr(cr, "_clock_last", cr._clock_last)  # restored after
    base = time.time() + 1000.0
    readings = iter([base, base - 1e-4, base + 2e-4, base - 5.0, base + 3e-4])
    monkeypatch.setattr(time, "time", lambda: next(readings))
    assert [cr.clock() for _ in range(5)] == [
        base,
        math.nextafter(base, math.inf),
        base + 2e-4,
        math.nextafter(base + 2e-4, math.inf),
        base + 3e-4,
    ]


def test_a_frozen_wall_clock_is_strictly_increasing_across_threads(monkeypatch):
    base = time.time() + 1000.0
    monkeypatch.setattr(cr, "_clock_last", 0.0)
    monkeypatch.setattr(time, "time", lambda: base)
    readings = [[] for _ in range(8)]
    ready = threading.Barrier(len(readings))

    def read(values):
        ready.wait()
        values.extend(cr.clock() for _ in range(100))

    threads = [threading.Thread(target=read, args=(values,)) for values in readings]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    values = [value for mine in readings for value in mine]
    assert len(values) == 800 and len(set(values)) == len(values), (
        "runner clock values are strictly increasing across threads rule"
    )
    assert all(all(a < b for a, b in zip(mine, mine[1:])) for mine in readings), (
        "runner clock values are strictly increasing across threads rule"
    )


def test_a_backward_wall_clock_does_not_delay_a_due_anchor(monkeypatch):
    """Once the ordered clock reaches the due time, a wall-clock step cannot
    make the anchor not due again."""
    run = cr.Run.__new__(cr.Run)
    run._pushing = threading.Lock()
    run._push_error = None
    base = time.time() + 1000.0
    run._next_anchor = base
    monkeypatch.setattr(cr, "_clock_last", base - 1.0)
    readings = iter([base - 1.0, base + 1.0, base - 5.0])
    monkeypatch.setattr(time, "time", lambda: next(readings))
    assert [run.anchor_due() for _ in range(3)] == [False, True, True]


def test_the_anchor_interval_and_retry_wait_are_registered_durations():
    """paper/preregistration-draft.md:218: anchors every 15 minutes, and retries
    a minute after the failed push ends."""
    assert cr.ANCHOR_SECONDS == 900.0
    assert cr.ANCHOR_RETRY == 60.0


def test_a_wall_clock_that_steps_back_keeps_the_run_procedure(world, monkeypatch):
    """Every reading of the wall clock up to 0.2 ms early (steps back of up to
    0.1 ms seen on this host): the run's times still order its attempts,
    stops and decisions."""
    import random

    jitter, real = random.Random(7), time.time
    monkeypatch.setattr(time, "time", lambda: real() - jitter.uniform(0.0, 2e-4))
    w = world().execute()
    assert run_problems(w) == []
    for model in w.models:
        assert len(w.attempts(model)) == N_DRAW * len(labels_of(model))


@pytest.mark.parametrize("after", [0.1, 0.25])
def test_a_two_second_wall_clock_step_keeps_the_run_procedure(
    world, monkeypatch, after
):
    monkeypatch.setattr(cr, "_clock_last", 0.0)
    model = "gpt-6-sol"
    w = world(models=(model,))
    drawn = cr.orders(w.run.master, model, w.draw_order, labels_of(model))
    initial = {sid: drawn[sid][0] for sid in w.draw_order[:2]}
    admitted = threading.Barrier(2)
    for sid, arm in initial.items():
        # Both first households must be under way before either can finish.
        w.provider.specs[(model, arm, sid, 1)] = {
            "check": lambda _: admitted.wait(timeout=120)
        }
    real_time, make_host, make_pool = time.time, w.run.host_factory, w.run.pool_factory
    real_end = cr.Lanes.end_attempt
    started = []
    readings_after = []
    state_lock = threading.Lock()
    state = {"ticks": 0, "ended": 0, "recovered": False}

    def start_host(folder):
        host = make_host(folder)
        # Time the step from a sampled run, so a slow startup cannot hide it.
        # This unused pre-step reading also fixes the clock's high-water mark
        # when host construction or scheduling took longer than two seconds.
        before = cr.clock()
        started.append((time.monotonic(), before))
        return host

    def stepped_time():
        now = real_time()
        with state_lock:
            if not started:
                return now
            elapsed = time.monotonic() - started[0][0]
            if elapsed < after:
                return started[0][1] + elapsed
            readings_after.append(now)
            if state["recovered"]:
                return state["recovery_wall"] + now - state["recovery_real"]
            # Advance synthetic time while keeping the first overlap inside
            # the two-second correction, even if this host pauses for a minute.
            state["ticks"] += 1
            return started[0][1] + after - 2.0 + state["ticks"] * 1e-6

    def start_pool(lanes):
        remaining = after - (time.monotonic() - started[0][0])
        if remaining > 0:
            time.sleep(remaining)
        stepped_time()
        w.run.host.sample()  # retain both sides of the correction in real evidence
        return make_pool(lanes)

    def end_attempt(lanes, sid, arm, n, *args, **kwargs):
        result = real_end(lanes, sid, arm, n, *args, **kwargs)
        if n == 1 and sid in initial:
            with state_lock:
                state["ended"] += 1
                if state["ended"] == len(initial) * len(labels_of(model)):
                    state["recovery_real"] = real_time()
                    state["recovery_wall"] = started[0][1] + after + 0.1
                    state["recovered"] = True
        return result

    w.run.host_factory = start_host
    w.run.pool_factory = start_pool
    monkeypatch.setattr(cr.Lanes, "end_attempt", end_attempt)
    monkeypatch.setattr(time, "time", stepped_time)
    w.execute()
    assert readings_after, "the two-second wall-clock step must occur during the run"
    assert host_from_files(w.runs() / "host").back > 1.9
    problems = run_problems(w)
    assert problems == [], (
        f"runner procedure survives a two-second wall-clock step rule: {problems}"
    )
    assert len(w.attempts(model)) == N_DRAW * len(labels_of(model)), (
        "runner procedure survives a two-second wall-clock step rule"
    )


def test_host_coverage_contains_runner_readings_after_a_wall_clock_step_back(
    tmp_path, monkeypatch
):
    """The host log's start and end are runner clock readings. A two-second
    step back after the run's startup reading, with no recovery before the
    end, cannot end its coverage before it starts or before a later attempt.
    The report refuses both (differential test_any_runner_run_passes_the_report
    found it on 2026-11-08, in a run shorter than the step)."""
    monkeypatch.setattr(cr, "_clock_last", 0.0)
    base = time.time() + 1000.0
    stepped = threading.Event()
    lock = threading.Lock()
    ticks = [0]

    def wall():
        with lock:
            ticks[0] += 1
            return base + ticks[0] * 1e-6 - (2.0 if stepped.is_set() else 0.0)

    monkeypatch.setattr(time, "time", wall)
    host = cr.HostLog(
        tmp_path,
        timezone=TZ,
        interval=60.0,
        read_load=lambda: (1.0, 2.0, 3.0),
        read_pressure=lambda: 1,
        read_guard=lambda: "",
        read_power=lambda: "",
    )
    startup = cr.clock()  # Run.execute reads the clock once the host log exists
    stepped.set()
    attempt = cr.clock()
    host.close()
    meta = json.loads((tmp_path / "host.json").read_text())
    assert meta["start"] < startup < attempt < meta["end"], (
        "host coverage contains every runner reading rule: "
        f"{meta}, startup {startup}, attempt {attempt}"
    )


def test_a_sample_after_close_writes_no_host_row(tmp_path):
    """A sampler stalled in its pressure read takes the log's lock only after
    close has marked the log closed, and writes nothing: close's heads stay
    the chain on disk, the heads the final anchor carries (item 36, Where 7).
    The stalled read waits with no timeout until the test releases it, so it
    can't land before the test reads `before`."""
    entered, release = threading.Event(), threading.Event()
    sampler_reads = [0]

    def pressure():
        if threading.current_thread().name == "host-log":
            sampler_reads[0] += 1
            if sampler_reads[0] >= 2:
                entered.set()
                release.wait()
        return 1

    log = cr.HostLog(
        tmp_path,
        timezone=TZ,
        interval=0.02,
        read_load=lambda: (1.0, 2.0, 3.0),
        read_pressure=pressure,
        read_guard=lambda: "",
        read_power=lambda: "",
    )
    real = log._thread
    path = tmp_path / "host-log.jsonl"

    def rows():
        return [x for x in path.read_text().splitlines() if x.strip()]

    class Joined:
        """The sampler as close sees it: joined at once, still alive."""

        def join(self, timeout=None):
            return None

        def is_alive(self):
            return True

    try:
        assert entered.wait(5), (
            "test setup: the sampler never reached its second pressure read"
        )
        log._thread = Joined()
        log.close()
        before = log.heads()
        count = len(rows())
    finally:
        release.set()
        log._stop.set()
        real.join(timeout=5)
    assert not real.is_alive(), (
        "test cleanup: the released sampler did not end within 5 s"
    )
    assert log.heads() == before, (
        f"no host row is appended after close rule: heads {log.heads()}, "
        f"at close {before}"
    )
    assert len(rows()) == count, (
        f"no host row is appended after close rule: {len(rows())} rows, "
        f"{count} at close"
    )
    assert cr.line_sha(rows()[-1]) == before["sha256"], (
        "no host row is appended after close rule: the last row is not the "
        "head at close"
    )


def test_host_start_precedes_every_runner_reading_after_an_immediate_clock_step(
    tmp_path, monkeypatch
):
    """A step between the host start and the first later runner reading must
    not put that reading before the host coverage. Reset the ordered clock so
    a raw-clock host start cannot borrow a prior test's high-water mark."""
    monkeypatch.setattr(cr, "_clock_last", 0.0)
    base = time.time() + 1000.0
    wall = [base]
    starts = []
    original_write_meta = cr.HostLog._write_meta

    def write_meta(host):
        original_write_meta(host)
        if host.end is None:
            starts.append(host.start)
            wall[0] = base - 2.0

    monkeypatch.setattr(time, "time", lambda: wall[0])
    monkeypatch.setattr(cr.HostLog, "_write_meta", write_meta)
    host = cr.HostLog(
        tmp_path,
        timezone=TZ,
        interval=60.0,
        read_load=lambda: (1.0, 2.0, 3.0),
        read_pressure=lambda: 1,
        read_guard=lambda: "",
        read_power=lambda: "",
    )
    try:
        readings = [cr.clock() for _ in range(3)]
    finally:
        host.close()
    assert starts == [base] and wall[0] == base - 2.0, (
        "the wall-clock step follows the host start before any later runner reading"
    )
    assert all(host.start < reading for reading in readings), (
        "host start precedes every later runner reading rule: "
        f"start {host.start}, readings {readings}"
    )


def test_the_ceiling_crosses_at_its_amount_and_stays_crossed():
    ceiling = cr.Ceiling(1.0, 0.25)
    ceiling.add(0.5)
    assert not ceiling.exhausted() and ceiling.crossed_at is None
    ceiling.add(0.25)
    assert ceiling.exhausted() and ceiling.crossed_at is not None
    first = ceiling.crossed_at
    ceiling.add(None)
    assert ceiling.crossed_at == first and ceiling.spent_usd == pytest.approx(1.0)


def test_the_ceiling_ignores_a_reserve():
    # No conversation stops for a model's spend: only the ceiling stops one.
    assert not cr.Ceiling(1.0, 0.0).exhausted(reserve_usd=5.0)


# ---------------------------------------------------------------- fake runs


def scenario(sid: str) -> Scenario:
    i = POOL.index(sid)
    return Scenario(
        id=sid,
        state="CO",
        filing_status="single",
        adults=[Person(name="head", age=30 + i, employment_income=10_000.0 * (i + 1))],
        children=[],
    )


class FakePool:
    """An engine pool that answers every call and keeps what it was sent."""

    def __init__(self, lanes, fail: bool = False):
        if fail:
            raise RuntimeError("tool worker failed to start: a test")
        self.messages: list = []
        self.lost = 0
        self.closed = False

    def call(self, message):
        self.messages.append(message)
        return {"results": {"snap": {"values": {"spm": 1.0}}}}, 0.0

    def counters(self):
        return {"timeouts": 0, "crashes": 0, "lost": self.lost}

    def close(self):
        self.closed = True


class FakeProvider:
    """Conversations a test plants. specs[(model, label, household, n)] holds a
    record's `status` and `error`, `turns` (default 1), `cost` per turn,
    `sleep` per turn, `hold` (an event each turn after the first waits for),
    `calls` (tool arguments, one call each, per turn),
    `pressure` (high pressure during the attempt), `stall` (a host-log stall,
    seconds), `guard` (a guard pause over the attempt), `resume_after`
    (seconds after which the operator resumes), `raise` (the conversation
    raises before its first turn), `raise_after` (it raises after its turns)
    and `check` (a function of the lanes, called first)."""

    def __init__(self, world, specs=None):
        self.world, self.specs = world, specs or {}
        self.count: dict = {}
        self.lock = threading.Lock()

    def __call__(self, lanes, sid, label, tool_call, spend):
        model = lanes.model
        with self.lock:
            n = self.count[(model, label, sid)] = (
                self.count.get((model, label, sid), 0) + 1
            )
        spec = self.specs.get((model, label, sid, n), {})
        readers = self.world.readers
        if spec.get("check"):
            spec["check"](lanes)
        if spec.get("raise"):
            raise RuntimeError("a test raised")
        if spec.get("pressure"):
            with readers.lock:
                readers.pressing += 1
            lanes.run.host.sample()  # the planted pressure is actually observed
        if spec.get("stall"):
            readers.stall = spec["stall"]
        start = time.time()
        rec = {
            "scenario_id": sid,
            "model": model,
            "arm": cr.arm_string(label),
            "variables": list(VARIABLES),
            "status": "running",
            "turns": [],
            "predictions": {v: 0.0 for v in VARIABLES},
        }
        for i in range(spec.get("turns", 1)):
            if spend.exhausted():
                rec["status"] = "budget_stop"
                break
            started = time.time()
            if i and spec.get("hold"):
                assert spec["hold"].wait(30)
            time.sleep(spec.get("sleep", 0.0))
            completed = time.time()
            cost = spec.get("cost", COST)
            spend.add(cost)
            turn = {
                "index": i,
                "request_started_at": started,
                "request_completed_at": completed,
                "total_cost_usd": cost,
                "calls": [],
            }
            for arguments in spec.get("calls", []):
                result, latency = tool_call(arguments)
                turn["calls"].append({"arguments": arguments, "result": result})
            rec["turns"].append(turn)
        if spec.get("raise_after"):
            raise RuntimeError("a test raised after spending")
        if rec["status"] == "running":
            rec["status"] = spec.get("status", "complete")
        if spec.get("error"):
            rec["error"] = spec["error"]
        if spec.get("guard"):
            readers.guard += [
                guard_line(math.floor(start) - 1, "paused"),
                guard_line(math.ceil(time.time()) + 1, "resumed"),
            ]
        if spec.get("stall"):
            time.sleep(spec["stall"] + 0.02)
        if spec.get("pressure"):
            with readers.lock:
                readers.pressing -= 1
        rec["totals"] = {"cost_usd": sum(t["total_cost_usd"] for t in rec["turns"])}
        if spec.get("resume_after") is not None:
            folder = lanes.folder

            def resume():
                with lanes.cond:
                    if (
                        not lanes.cond.wait_for(
                            lambda: lanes.paused or lanes.halted(), timeout=30
                        )
                        or not lanes.paused
                    ):
                        return
                time.sleep(spec["resume_after"])
                cr.write_json(
                    folder / "RESUME.json",
                    {"time": cr.clock(), "note": "fixed in a test"},
                )

            threading.Thread(target=resume, daemon=True).start()
        return rec


class World:
    """A fake board, design and run."""

    def __init__(
        self,
        tmp: Path,
        monkeypatch,
        specs=None,
        caps=None,
        reserve=7 * 3 * COST,
        overall_cap=100.0,
        spent_before=1.0,
        no_output=(),
        models=None,
        pool=FakePool,
        kind="calculator",
        december=None,
    ):
        self.tmp = tmp
        prereg = tmp / "prereg.md"
        prereg.write_text(PREREG)
        frozen = cr.sha256_file(prereg)
        master = cr.master_seed(frozen)
        self.draw_order = cr.draw(master, POOL, n=N_DRAW)
        board_path = tmp / "board"
        board_path.mkdir()
        (board_path / "reference_outputs.csv").write_text(
            "scenario_id,variable,value\n"
        )
        self.no_output = set(no_output)
        scored = [
            (sid, v) for sid in POOL if sid not in self.no_output for v in VARIABLES
        ]
        self.board = {
            "scenarios": {sid: scenario(sid) for sid in POOL},
            "variables": {sid: list(VARIABLES) for sid in POOL},
            "scored": pd.DataFrame(scored, columns=["scenario_id", "variable"]),
        }
        monkeypatch.setattr(pilot, "load_board", lambda path: self.board)
        monkeypatch.setattr(pilot, "board_engine", lambda path=None: ENGINE)
        installed = {**pilot._versions(), "policyengine-us": ENGINE}
        monkeypatch.setattr(pilot, "_versions", lambda: installed)
        monkeypatch.setattr(cr, "host_power", lambda: (True, True))
        monkeypatch.setitem(
            pilot._STATED_ENGINE, "version", pilot._STATED_ENGINE["version"]
        )
        self.kind = kind
        self.models = tuple(models or cr.STAGES[kind].models)
        budget_models = tuple(dict.fromkeys(cr.CHEAP + cr.FRONTIER + self.models))
        self.design = {
            "kind": kind,
            "preregistration": str(prereg),
            "frozen_sha256": frozen,
            "runs": str(tmp / "runs"),
            "development_runs": str(tmp / "development-runs"),
            "stage": "confirm",
            "board": str(board_path),
            "engine": f"policyengine-us {ENGINE}",
            "draw_order": self.draw_order,
            "arms": {a: a for a in cr.ARMS},
            "frontier_arms": {a: f"f-{a}" for a in cr.FRONTIER_ARMS},
            "caps": {m: (caps or {}).get(m, 10.0) for m in budget_models},
            "reserves": {m: reserve for m in budget_models},
            "overall_cap": overall_cap,
            "spent_before": spent_before,
            "workers": 2,
            "anchor_command": [sys.executable, str(ANCHOR_SCRIPT), str(tmp)],
        }
        # By default December's figures are November's, so no result here
        # depends on the date a test runs; the dated-cap tests pass their own.
        self.design["december"] = december or {
            "from": cr.DECEMBER_FROM,
            "caps": dict(self.design["caps"]),
            "reserves": dict(self.design["reserves"]),
            "overall_cap": overall_cap,
        }
        if kind == "web":
            self.design["arms"] = {a: a.replace("+", "-") for a in cr.WEB_ARMS}
            del self.design["frontier_arms"]
        self.readers = Readers()
        self.provider = FakeProvider(self, specs)
        self.run = cr.Run(
            self.design,
            design_sha256=cr.sha256_bytes(json.dumps(self.design).encode("utf-8")),
            models=self.models,
            converse=self.provider,
            pool_factory=pool,
            completion_for=lambda profile: None,
            host_factory=self.readers.host,
            out=io.StringIO(),
        )

    def execute(self):
        self.design_path = self.tmp / "design.json"
        data = json.dumps(self.design).encode("utf-8")
        self.design_path.write_bytes(data)
        self.run.design_sha256 = cr.sha256_bytes(data)
        self.run.execute()
        return self

    # What the runner wrote.

    def runs(self) -> Path:
        return Path(self.design["runs"])

    def lines(self, model, name="run-log.jsonl") -> list[dict]:
        path = self.runs() / model / name
        if not path.exists():
            return []
        return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]

    def attempts(self, model) -> list[dict]:
        return [x for x in self.lines(model) if "event" not in x]

    def events(self, model, kind=None) -> list[dict]:
        return [
            x
            for x in self.lines(model)
            if x.get("event") and kind in (None, x["event"])
        ]

    def folder(self, model, label) -> Path:
        arms = self.design[cr.STAGES[self.kind].folder_key_for(model)]
        return self.runs() / model / arms[label] / "confirm" / "households"


def labels_of(model):
    return cr.ARMS if model in cr.CHEAP else cr.FRONTIER_ARMS


def host_from_files(folder: Path):
    """The host evidence as the report builds it, from the archived files."""
    meta = json.loads((folder / "host.json").read_text())
    start, end = float(meta["start"]), float(meta["end"])
    samples = [
        json.loads(x) for x in (folder / "host-log.jsonl").read_text().splitlines() if x
    ]
    back = 0.0
    for first, second in zip(samples, samples[1:]):
        elapsed = second["monotonic"] - first["monotonic"]
        if elapsed >= 0:
            back = max(back, elapsed - (second["time"] - first["time"]))
    spans = cr.guard_spans(
        (folder / "clamshell-guard.log").read_text(), meta["timezone"], end
    )
    spans += cr.power_spans((folder / "pmset.log").read_text(), end)
    # A sample with no pressure reading is no sample.
    good = [s for s in samples if s.get("pressure") is not None]
    times = sorted(float(s["time"]) for s in good)
    for a, b in zip([start] + times, times + [end]):
        if b - a > cr.HOST_LOG_GAP:
            spans.append((a, b, "host log gap"))
    pressure = [float(s["time"]) for s in good if int(s["pressure"]) > 1]

    class Host:
        def __init__(self):
            self.back = back

        def trouble(self, s, e):
            for a, b, what in spans:
                if a <= e and b >= s:
                    return what
            for t in pressure:
                if s - cr.PRESSURE_WINDOW <= t <= e + cr.PRESSURE_WINDOW:
                    return "memory pressure"
            return None

    return Host()


def chain_problems(path: Path, seed: str) -> list[str]:
    """Whether each line's `prev` is the line before's sha256 (the first's,
    `seed`)."""
    head = seed
    for i, text in enumerate(path.read_text().splitlines() if path.exists() else []):
        if json.loads(text).get("prev") != head:
            return [f"{path.name} line {i + 1}: its prev is not the line before's hash"]
        head = cr.line_sha(text)
    return []


def chain_heads(path: Path, seed: str) -> list[str]:
    """The chain's head after each count of lines, from none."""
    heads = [seed]
    for text in path.read_text().splitlines() if path.exists() else []:
        heads.append(cr.line_sha(text))
    return heads


def anchor_problems(world: World) -> list[str]:
    """The anchors: a chain of their own; each holds every log's head at its
    count; the last holds every log whole; the last was pushed."""
    problems: list[str] = []
    runs, frozen = world.runs(), world.design["frozen_sha256"]
    path = runs / "anchors.jsonl"
    problems += chain_problems(path, cr.chain_seed(frozen, "", "anchors.jsonl"))
    anchors = [json.loads(x) for x in path.read_text().splitlines()]
    heads = {
        (model, name): chain_heads(
            runs / model / name, cr.chain_seed(frozen, model, name)
        )
        for model in world.models
        for name in ("run-log.jsonl", "admission-log.jsonl")
    }
    host = chain_heads(runs / "host" / "host-log.jsonl", cr.HOST_SEED)
    for i, anchor in enumerate(anchors):
        for (model, name), chain in heads.items():
            got = anchor["models"][model][name]
            if got["lines"] >= len(chain) or chain[got["lines"]] != got["sha256"]:
                problems.append(f"anchor {i}: {model}/{name} is not the log's head")
        got = anchor["host-log.jsonl"]
        if got["lines"] >= len(host) or host[got["lines"]] != got["sha256"]:
            problems.append(f"anchor {i}: the host log is not the log's head")
    last = anchors[-1]
    for (model, name), chain in heads.items():
        if last["models"][model][name]["lines"] != len(chain) - 1:
            problems.append(f"the last anchor leaves out lines of {model}/{name}")
    if last["host-log.jsonl"]["lines"] != len(host) - 1:
        problems.append("the last anchor leaves out host-log lines")
    for a, b in zip(anchors, anchors[1:]):
        if b["time"] - a["time"] > cr.ANCHOR_SECONDS + ANCHOR_SLACK:
            problems.append(f"anchors {a['time']!r} and {b['time']!r} too far apart")
    pushes = [
        json.loads(x) for x in (runs / "anchor-pushes.jsonl").read_text().splitlines()
    ]
    final = cr.line_sha(path.read_text().splitlines()[-1])
    if not any(x["anchor"] == final and x["returncode"] == 0 for x in pushes):
        problems.append("the last anchor was not pushed")
    copy = world.tmp / "anchored.jsonl"
    if not copy.exists() or copy.read_text() != path.read_text():
        problems.append("the anchor command's copy is not the anchors")
    return problems


def run_problems(world: World) -> list[str]:
    """Every rule of the run procedure, recomputed from the runner's files."""
    problems: list[str] = []
    host = host_from_files(world.runs() / "host")
    clock_slack = CLOCK_SLACK + host.back
    frozen = world.design["frozen_sha256"]
    problems += chain_problems(world.runs() / "host" / "host-log.jsonl", cr.HOST_SEED)
    problems += anchor_problems(world)
    late_total = 0.0
    position = {sid: i for i, sid in enumerate(world.draw_order)}
    master = cr.master_seed(world.design["frozen_sha256"])
    all_attempts = []
    ceiling_events = {}
    for model in world.models:
        labels = cr.STAGES[world.kind].arms_for(model)
        drawn = cr.orders(master, model, world.draw_order, labels, kind=world.kind)
        lines = world.attempts(model)
        events = world.events(model)
        for name in ("run-log.jsonl", "admission-log.jsonl"):
            problems += chain_problems(
                world.runs() / model / name, cr.chain_seed(frozen, model, name)
            )
        for e in events:
            if e["event"] == "stop" and e.get("cause") not in cr.STOP_CAUSES:
                problems.append(f"{model}: a stop with no cause ({e})")
            if e["event"] == "ceiling" and e.get("cause") != "ceiling":
                problems.append(f"{model}: a ceiling event with another cause")
        late_total += sum(e["cost_usd"] for e in events if e["event"] == "late-cost")
        causes = {e.get("cause") for e in events if e["event"] == "stop"}
        stops = [e["time"] for e in events if e["event"] in ("stop", "ceiling")]
        stopped_at = min(stops) if stops else math.inf
        ceiling_events[model] = [e["time"] for e in events if e["event"] == "ceiling"]
        cost: dict[str, float] = {}
        span: dict[str, list[float]] = {}
        by_run: dict = {}
        cut_short: set[str] = set()  # an arm or a rerun the stop kept from running
        for x in lines:
            by_run.setdefault((x["household"], x["arm"]), []).append(x)
        # Records and hashes.
        for label in labels:
            folder = world.folder(model, label)
            finals = sorted(folder.glob("*.json")) if folder.is_dir() else []
            for path in finals:
                if (path.stem, label) not in by_run:
                    problems.append(
                        f"{model}/{label}/{path.stem}: a record with no line"
                    )
        for (sid, label), xs in sorted(by_run.items()):
            at = f"{model}/{label}/{sid}"
            xs.sort(key=lambda x: x["attempt"])
            if [x["attempt"] for x in xs] != list(range(1, len(xs) + 1)):
                problems.append(f"{at}: attempts {[x['attempt'] for x in xs]}")
                continue
            final_path = world.folder(model, label) / f"{sid}.json"
            final = json.loads(final_path.read_text())
            entries = final.get("attempts") or []
            if len(entries) != len(xs) - 1:
                problems.append(f"{at}: {len(entries)} entries for {len(xs)} attempts")
                continue
            for k, x in enumerate(xs, start=1):
                if k < len(xs):
                    entry = entries[k - 1]
                    path = world.folder(model, label) / entry["file"]
                    rec = json.loads(path.read_text())
                    if entry["n"] != k or entry["sha256"] != cr.sha256_file(path):
                        problems.append(f"{at}#{k}: its entry does not hash its file")
                    if entry["class"] != x["class"] or entry["status"] != rec["status"]:
                        problems.append(f"{at}#{k}: its entry is not its line's")
                    if x["sha256"] != entry["sha256"]:
                        problems.append(f"{at}#{k}: its line's hash is not its file's")
                else:
                    rec = final
                    if x["sha256"] != cr.sha256_file(final_path):
                        problems.append(
                            f"{at}#{k}: its line's hash is not its record's"
                        )
                cls, _ = cr.classify(rec, x["start"], x["end"], host)
                if x["class"] == "unsettled" and "runner-error" in causes:
                    cls = "unsettled"  # classed when the runner failed: it stands
                rule = cr.action(cls, k)
                if x["class"] != cls or x["action"] != rule:
                    problems.append(
                        f"{at}#{k}: logged {x['class']}/{x['action']}, "
                        f"recomputed {cls}/{rule}"
                    )
                if x["status"] != rec["status"] or x["lane"] != 1 + position[sid] % 2:
                    problems.append(f"{at}#{k}: status or lane")
                if k < len(xs) and rule not in ("rerun", "pause-rerun"):
                    problems.append(f"{at}#{k}: rerun after {cls}")
                if k == len(xs) and rule in ("rerun", "pause-rerun"):
                    cut_short.add(sid)
                    if not stops:
                        problems.append(
                            f"{at}#{k}: a rerun due and never run, with no stop"
                        )
                times = [
                    t[key]
                    for t in rec.get("turns") or []
                    for key in ("request_started_at", "request_completed_at")
                ]
                if times and (
                    min(times) < x["start"] - clock_slack
                    or max(times) > x["end"] + clock_slack
                ):
                    problems.append(
                        f"{at}#{k}: requests {min(times)!r}-{max(times)!r} outside "
                        f"its start and end {x['start']!r}-{x['end']!r}"
                    )
                if x["start"] > stopped_at:
                    problems.append(f"{at}#{k}: started after a stop")
                cost[sid] = cost.get(sid, 0.0) + cr.attempt_cost(rec)
                s, e = span.get(sid, [math.inf, -math.inf])
                span[sid] = [min(s, x["start"]), max(e, x["end"])]
                all_attempts.append((model, sid, label, k, x, rec))
        # The schedule.
        for lane in (1, 2):
            mine = sorted(
                (x for x in lines if x["lane"] == lane), key=lambda x: x["start"]
            )
            for a, b in zip(mine, mine[1:]):
                if b["start"] < a["end"]:
                    problems.append(f"{model} lane {lane}: attempts overlap")
            blocks: list = []
            for x in mine:
                if blocks and blocks[-1][0] == x["household"]:
                    blocks[-1][1].append(x)
                else:
                    blocks.append((x["household"], [x]))
            sids = [s for s, _ in blocks]
            if len(set(sids)) != len(sids) or sids != sorted(sids, key=position.get):
                problems.append(
                    f"{model} lane {lane}: households split or out of order"
                )
            for i, (sid, block) in enumerate(blocks):
                got = [(x["attempt"], x["arm"]) for x in block]
                firsts = [a for n, a in got if n == 1]
                want = [(1, a) for a in firsts]
                for n in range(2, cr.MAX_RERUNS + 2):
                    again = {x["arm"] for x in block if x["attempt"] == n}
                    want += [(n, a) for a in drawn[sid] if a in again]
                cut = firsts != drawn[sid]
                if cut:
                    cut_short.add(sid)
                if got != want or firsts != drawn[sid][: len(firsts)]:
                    problems.append(f"{model}/{sid}: ran {got}, drawn {drawn[sid]}")
                if cut and not (stops and i == len(blocks) - 1):
                    problems.append(f"{model}/{sid}: cut short without a stop")
        # Admission.
        decisions = sorted(
            world.lines(model, "admission-log.jsonl"), key=lambda x: x["time"]
        )
        admitted: dict[str, float] = {}
        refused = False
        # A household a stop cut short is under way until the stop.
        ended = {
            h: max(e, stopped_at) if h in cut_short else e for h, (_, e) in span.items()
        }
        for x in decisions:
            sid, t = x["household"], x["time"]
            if sid in world.no_output:
                problems.append(
                    f"{model}/{sid}: a household with no scored output decided"
                )
            finished = [h for h in admitted if h in ended and ended[h] <= t]
            spend = sum(cost[h] for h in finished)
            under = sum(1 for h in admitted if h not in finished) + 1
            # The cap and reserve in force at the decision's time (d2884).
            money = world.design["december"] if t >= cr.DECEMBER_FROM else world.design
            cap, reserve = money["caps"][model], money["reserves"][model]
            ok = not refused and spend + under * reserve <= cap + cr.ADMISSION_SLACK
            if x["decision"] != ("admit" if ok else "refuse"):
                problems.append(f"{model}/{sid}: logged {x['decision']}, rule {ok}")
            if abs(x["finished_spend"] - spend) > 1e-9 or x["under_way"] != under:
                problems.append(
                    f"{model}/{sid}: spend {x['finished_spend']} vs {spend}"
                )
            if x["lane"] != 1 + position[sid] % 2:
                problems.append(f"{model}/{sid}: decided on the other lane")
            if x["decision"] == "admit":
                admitted[sid] = t
            else:
                refused = True
        for sid, (s, _) in span.items():
            if sid not in admitted or s < admitted[sid]:
                problems.append(f"{model}/{sid}: ran without, or before, its admission")
        for lane in (1, 2):
            expect = [
                s
                for s in world.draw_order
                if 1 + position[s] % 2 == lane and s not in world.no_output
            ]
            decided = [x["household"] for x in decisions if x["lane"] == lane]
            if decided != expect[: len(decided)]:
                problems.append(f"{model} lane {lane}: decisions skip a household")
            if len(decided) < len(expect) and not (refused or stops):
                problems.append(f"{model} lane {lane}: stopped deciding early")
            if not stops and set(
                a for a in admitted if 1 + position[a] % 2 == lane
            ) - set(span):
                problems.append(f"{model} lane {lane}: admitted and never run")
        # Pauses.
        resumes = sorted(e["time"] for e in events if e["event"] == "resume")
        for x in lines:
            if x["class"] != "operator":
                continue
            pauses = [
                e for e in events if e["event"] == "pause" and e["time"] >= x["end"] - 1
            ]
            if not pauses:
                problems.append(
                    f"{model}/{x['household']}: an operator failure, no pause"
                )
                continue
            until = next((t for t in resumes if t >= pauses[0]["time"]), math.inf)
            if any(x["end"] < y["start"] < until for y in lines):
                problems.append(f"{model}: an attempt started during a pause")
    # The ceiling, over every model.
    total = world.design["spent_before"] + sum(
        cr.attempt_cost(r) for *_, r in all_attempts
    )
    ceiling = world.design["overall_cap"] + cr.CEILING_MARGIN
    if total >= ceiling and not all(ceiling_events.values()):
        problems.append(f"spend {total} reached the ceiling and a model has no event")
    for times in ceiling_events.values():
        for t in times:
            if any(x["start"] > t for *_, x, _ in all_attempts):
                problems.append("an attempt started after the ceiling")
    # Conservation: the ceiling counted exactly the records' spend, and the
    # spend of abandoned attempts after their deadline.
    if abs(world.run.ceiling.spent_usd - total - late_total) > 1e-9:
        problems.append(
            f"the ceiling counted {world.run.ceiling.spent_usd}, records {total} "
            f"and late spend {late_total}"
        )
    problems += trigger_problems(world, all_attempts)
    return problems


def trigger_problems(world: World, all_attempts) -> list[str]:
    """Each stop rule's trigger has its stop, and each stop of those causes
    its trigger: a harness failure and an abandoned attempt stop the model at
    their end, before any other attempt starts; one inconclusive error ending
    runs in a sixth household stops it once that household's pass is classed."""
    problems: list[str] = []
    for model in world.models:
        events = world.events(model)
        mine = [(sid, k, x, rec) for m, sid, _, k, x, rec in all_attempts if m == model]
        triggers: list[tuple[str, float]] = []
        joined: dict[str, dict[str, float]] = {}  # key -> household -> pass end
        for sid, k, x, rec in mine:
            if x["class"] == "harness":
                triggers.append(("harness", x["end"]))
            if str(rec.get("error") or "").startswith("AttemptDeadline"):
                triggers.append(("deadline", x["end"]))
            status = rec.get("status")
            if x["class"] == "inconclusive" and status in (
                "provider_error",
                "harness_error",
            ):
                key = f"{status}: {cr.error_class(rec) or rec.get('error')}"
                end = max(y["end"] for s, n, y, _ in mine if s == sid and n == k)
                households = joined.setdefault(key, {})
                households[sid] = min(households.get(sid, math.inf), end)
        for households in joined.values():
            ends = sorted(households.values())
            if len(ends) > cr.INCONCLUSIVE_STOP:
                triggers.append(("inconclusive", ends[cr.INCONCLUSIVE_STOP]))
        stops = [e for e in events if e["event"] == "stop"]
        for cause, t in triggers:
            if not any(
                e.get("cause") == cause and t <= e["time"] <= t + TRIGGER_BOUND
                for e in stops
            ):
                problems.append(f"{model}: a {cause} trigger at {t!r} with no stop")
            if cause != "inconclusive" and any(x["start"] > t for _, _, x, _ in mine):
                problems.append(f"{model}: an attempt started after a {cause} stop")
        for e in stops:
            if e.get("cause") in ("harness", "deadline", "inconclusive") and not any(
                cause == e["cause"] and t <= e["time"] <= t + TRIGGER_BOUND
                for cause, t in triggers
            ):
                problems.append(f"{model}: a {e['cause']} stop with no trigger")
    return problems


@pytest.fixture
def world(tmp_path, monkeypatch, fast):
    """A fake run to plant failures in, then execute."""

    def make(**kwargs):
        return World(tmp_path, monkeypatch, **kwargs)

    return make


def test_an_untouched_run_runs_every_household_and_arm(world):
    w = world().execute()
    assert run_problems(w) == []
    for model in w.models:
        labels = labels_of(model)
        attempts = w.attempts(model)
        assert len(attempts) == N_DRAW * len(labels)
        assert {x["class"] for x in attempts} == {"ok"}
        assert all(
            x["decision"] == "admit" for x in w.lines(model, "admission-log.jsonl")
        )
        manifests = list((w.runs() / model).glob("manifest-*.json"))
        assert len(manifests) == 1
        m = json.loads(manifests[0].read_text())
        assert m["design_sha256"] == cr.sha256_file(w.design_path), (
            "every manifest binds the exact design file bytes rule"
        )
        assert m["arms"] == {
            label: {
                "arm": cr.arm_string(label),
                "features": sorted(cr.arm_profile(model, label).tool_features),
            }
            for label in labels
        }
        assert m["treatment_commit"] == cr.TREATMENT_COMMIT
        assert m["cap_usd"] == 10.0 and m["reserve_usd"] == pytest.approx(0.21)
        assert m["board_engine"] == f"policyengine-us {ENGINE}"
        assert not (w.runs() / model / "in-flight").exists() or not any(
            (w.runs() / model / "in-flight").iterdir()
        )
    host = json.loads((w.runs() / "host" / "host.json").read_text())
    assert host["timezone"] == TZ and host["end"] > host["start"]


def test_households_alternate_lanes_in_draw_order(world):
    w = world(models=("gpt-6-luna",)).execute()
    lanes = {x["household"]: x["lane"] for x in w.attempts("gpt-6-luna")}
    assert [lanes[s] for s in w.draw_order] == [1, 2] * (N_DRAW // 2)


def test_each_household_runs_its_arms_in_its_drawn_order(world):
    w = world(models=("claude-haiku-5.5",)).execute()
    master = cr.master_seed(w.design["frozen_sha256"])
    drawn = cr.orders(master, "claude-haiku-5.5", w.draw_order, cr.ARMS)
    for sid in w.draw_order:
        mine = sorted(
            (x for x in w.attempts("claude-haiku-5.5") if x["household"] == sid),
            key=lambda x: x["start"],
        )
        assert [x["arm"] for x in mine] == drawn[sid]


def test_each_call_carries_its_arm_s_features(world):
    calls = {"situation": "{}", "variables": ["snap"]}
    model = "gpt-6-luna"
    w = world(models=(model,))
    sid = w.draw_order[0]
    w.provider.specs = {(model, label, sid, 1): {"calls": [calls]} for label in cr.ARMS}
    w.execute()
    messages = w.run.lanes[model].pool.messages
    assert len(messages) == len(cr.ARMS)
    raw = [m for m in messages if not isinstance(m, tuple)]
    framed = [m for m in messages if isinstance(m, tuple)]
    assert raw == [calls]  # the tool v1 arm: as a featureless pool sends it
    want = {
        tuple(sorted(cr.arm_profile(model, label).tool_features))
        for label in cr.ARMS
        if label != "pe"
    }
    assert {m[1] for m in framed} == want
    assert all(m[0] == pilot.CALL_FRAME and m[2] == calls for m in framed)
    # The worker reads each frame's features as the arm's.
    for m in framed:
        assert pilot.frame_features(m[1]) == frozenset(m[1])
    assert run_problems(w) == []


def test_households_with_no_scored_output_are_never_decided(world):
    model = "gemini-4-argon"
    master = cr.master_seed(hashlib.sha256(PREREG.encode()).hexdigest())
    skipped = cr.draw(master, POOL, n=N_DRAW)[1]
    w = world(models=(model,), no_output=(skipped,)).execute()
    assert skipped not in {
        x["household"] for x in w.lines(model, "admission-log.jsonl")
    }
    assert skipped not in {x["household"] for x in w.attempts(model)}
    assert run_problems(w) == []


def test_a_provider_error_is_rerun_after_the_household_s_first_pass(world):
    model = "claude-haiku-5.5"
    w = world(models=(model,))
    sid = w.draw_order[0]
    master = cr.master_seed(w.design["frozen_sha256"])
    first = cr.orders(master, model, w.draw_order, cr.ARMS)[sid][0]
    error = {"status": "provider_error", "error": "RateLimitError: slow down"}
    w.provider.specs = {(model, first, sid, 1): error, (model, first, sid, 2): error}
    w.execute()
    mine = sorted(
        (x for x in w.attempts(model) if x["household"] == sid),
        key=lambda x: x["start"],
    )
    assert [(x["attempt"], x["arm"]) for x in mine][-2:] == [(2, first), (3, first)]
    assert [x["class"] for x in mine if x["arm"] == first] == ["provider"] * 2 + ["ok"]
    final = json.loads((w.folder(model, first) / f"{sid}.json").read_text())
    assert [e["n"] for e in final["attempts"]] == [1, 2]
    assert final["attempts"][0]["reason"] == "RateLimitError"
    assert (w.folder(model, first) / "attempts" / f"{sid}-1.json").exists()
    assert run_problems(w) == []


def test_a_third_attempt_stands_whatever_its_class(world):
    model = "gpt-6-sol"
    w = world(models=(model,))
    sid = w.draw_order[1]
    error = {"status": "provider_error", "error": "APIConnectionError: reset"}
    w.provider.specs = {(model, "pe3", sid, n): error for n in (1, 2, 3)}
    w.execute()
    mine = [x for x in w.attempts(model) if x["household"] == sid and x["arm"] == "pe3"]
    assert sorted((x["attempt"], x["action"]) for x in mine) == [
        (1, "rerun"),
        (2, "rerun"),
        (3, "stands"),
    ]
    assert run_problems(w) == []


def test_host_trouble_during_an_attempt_reruns_it(world):
    model = "gemini-3.5-flash-lite"
    w = world(models=(model,))
    pressured, stalled = w.draw_order[0], w.draw_order[2]  # both lane 1
    w.provider.specs = {
        (model, "loo-flat", pressured, 1): {"pressure": True, "sleep": 0.05},
        (model, "pe", stalled, 1): {"stall": cr.HOST_LOG_GAP + 0.3},
    }
    w.execute()

    def first(sid, label):
        line = next(
            x
            for x in w.attempts(model)
            if (x["household"], x["arm"], x["attempt"]) == (sid, label, 1)
        )
        final = json.loads((w.folder(model, label) / f"{sid}.json").read_text())
        return line, final["attempts"][0]

    line, entry = first(pressured, "loo-flat")
    assert line["class"] == entry["class"] == "host" and line["action"] == "rerun"
    assert "memory pressure 2 at" in entry["reason"]
    line, entry = first(stalled, "pe")
    assert line["class"] == "host" and "host log gap" in entry["reason"]
    assert run_problems(w) == []


def test_a_guard_pause_over_an_attempt_reruns_it(world, monkeypatch):
    # Guard lines have whole seconds and the fake brackets by another
    # second: keep the lookahead longer than its possible two-second backdate.
    monkeypatch.setattr(cr, "PRESSURE_WINDOW", 2.1)
    model = "gpt-6-sol"
    w = world(models=(model,))
    sid = w.draw_order[0]
    w.provider.specs = {(model, "pe3", sid, 1): {"guard": True}}
    w.execute()
    line = next(
        x
        for x in w.attempts(model)
        if (x["household"], x["arm"], x["attempt"]) == (sid, "pe3", 1)
    )
    assert line["class"] == "host"
    final = json.loads((w.folder(model, "pe3") / f"{sid}.json").read_text())
    assert final["attempts"][0]["reason"].startswith("guard pause: guard pause ")
    archived = (w.runs() / "host" / "clamshell-guard.log").read_text()
    assert "paused pids" in archived
    assert run_problems(w) == []


def test_an_operator_failure_pauses_the_model_until_resumed(world):
    model = "gpt-6-luna"
    w = world(models=(model, "claude-haiku-5.5"))
    sid = w.draw_order[0]
    w.provider.specs = {
        (model, "pe3", sid, 1): {
            "status": "provider_error",
            "error": "AuthenticationError: bad key",
            "turns": 0,
            "resume_after": 0.4,
        }
    }
    w.execute()
    pauses, resumes = w.events(model, "pause"), w.events(model, "resume")
    assert len(pauses) == 1 and len(resumes) == 1
    assert resumes[0]["reason"] == "fixed in a test"
    started = [x["start"] for x in w.attempts(model)]
    assert not [t for t in started if pauses[0]["time"] < t < resumes[0]["time"]]
    assert resumes[0]["time"] - pauses[0]["time"] >= 0.35
    rerun = [
        x for x in w.attempts(model) if x["household"] == sid and x["arm"] == "pe3"
    ]
    assert [x["action"] for x in sorted(rerun, key=lambda x: x["attempt"])] == [
        "pause-rerun",
        "stands",
    ]
    assert not w.events("claude-haiku-5.5", "pause")  # another model runs on
    assert list((w.runs() / model).glob("resume-*.json"))
    assert run_problems(w) == []


def test_a_request_class_on_the_first_request_stops_the_model(world):
    model = "claude-opus-5.5"
    w = world(models=(model, "gpt-6-sol"))
    sid = w.draw_order[2]
    w.provider.specs = {
        (model, "pe", sid, 1): {
            "status": "provider_error",
            "error": "BadRequestError: bad tools",
            "turns": 0,
        }
    }
    w.execute()
    stops = w.events(model, "stop")
    assert len(stops) == 1 and "first request" in stops[0]["reason"]
    assert stops[0]["cause"] == "harness"
    assert not [x for x in w.attempts(model) if x["start"] > stops[0]["time"]]
    assert len(w.attempts("gpt-6-sol")) == N_DRAW * 2  # the other model finishes
    assert run_problems(w) == []


def test_one_inconclusive_error_in_six_households_stops_the_model(world):
    model = "gpt-6-luna"
    w = world(models=(model,))
    error = {"status": "provider_error", "error": "ProviderEmpty: no choices"}
    w.provider.specs = {(model, "pe", sid, 1): error for sid in w.draw_order}
    w.execute()
    stops = w.events(model, "stop")
    assert len(stops) == 1
    assert (
        stops[0]["reason"] == "provider_error: ProviderEmpty ended runs in 6 households"
    )
    assert stops[0]["cause"] == "inconclusive"
    assert run_problems(w) == []


def test_five_households_with_one_inconclusive_error_do_not_stop(world):
    model = "gpt-6-luna"
    w = world(models=(model,))
    error = {"status": "provider_error", "error": "ProviderEmpty: no choices"}
    w.provider.specs = {(model, "pe", sid, 1): error for sid in w.draw_order[:5]}
    w.execute()
    assert not w.events(model, "stop")
    assert len(w.attempts(model)) == N_DRAW * len(cr.ARMS)
    assert run_problems(w) == []


def test_a_refusal_ends_both_lanes_decisions(world):
    model = "claude-haiku-5.5"
    # Each household costs 7 arms x $0.01; the reserve is $0.21 per household.
    w = world(models=(model,), caps={model: 0.5}).execute()
    decisions = w.lines(model, "admission-log.jsonl")
    refused = [x for x in decisions if x["decision"] == "refuse"]
    after = decisions[decisions.index(refused[0]) :]
    assert refused and all(x["decision"] == "refuse" for x in after)
    admitted = {x["household"] for x in decisions if x["decision"] == "admit"}
    assert {x["household"] for x in w.attempts(model)} == admitted
    assert run_problems(w) == []


def test_spend_never_stops_a_conversation_below_the_ceiling(world):
    model = "gemini-4-argon"
    w = world(models=(model,), caps={model: 0.05}, reserve=0.01)
    sid = w.draw_order[0]
    w.provider.specs = {(model, "pe", sid, 1): {"turns": 4, "cost": 0.5}}
    w.execute()
    # $2 on one arm, far past the cap: it ran to the end; later households
    # were refused.
    ran = [x for x in w.attempts(model) if x["household"] == sid and x["arm"] == "pe"]
    assert ran[0]["status"] == "complete"
    assert any(x["decision"] == "refuse" for x in w.lines(model, "admission-log.jsonl"))
    assert run_problems(w) == []


def test_the_hard_ceiling_stops_every_model(world):
    w = world(
        models=("claude-haiku-5.5", "gpt-6-sol", "gemini-4-argon"),
        overall_cap=0.0,
        spent_before=24.0,
    )
    sid = w.draw_order[1]
    # One long conversation crosses $25 while the others run.
    w.provider.specs = {
        ("gpt-6-sol", "pe3", sid, 1): {"turns": 3, "cost": 0.5, "sleep": 0.02}
    }
    w.execute()
    events = {m: w.events(m, "ceiling") for m in w.models}
    assert all(len(e) == 1 for e in events.values())
    crossed = events["gpt-6-sol"][0]["time"]
    assert {e[0]["time"] for e in events.values()} == {crossed}
    assert w.run.ceiling.spent_usd >= 25.0
    for m in w.models:
        assert not [x for x in w.attempts(m) if x["start"] > crossed]
    assert run_problems(w) == []


def test_a_model_that_decides_nothing_still_has_both_logs(world):
    """haiku's first attempt crosses the ceiling before gpt-6-sol's lanes,
    held back, decide: gpt-6-sol's run log holds only the ceiling event and
    its admission log is empty."""
    w = world(
        models=("claude-haiku-5.5", "gpt-6-sol"), overall_cap=0.0, spent_before=24.5
    )
    sid = w.draw_order[0]
    first = w.run.lanes["claude-haiku-5.5"].orders[sid][0]
    w.provider.specs = {("claude-haiku-5.5", first, sid, 1): {"cost": 1.0}}
    held = w.run.lanes["gpt-6-sol"]
    admit = held.admit

    def late(sid, lane):
        # A sleep here would race haiku's attempt on a loaded host.
        deadline = time.monotonic() + 30
        while not w.run.ceiling.exhausted():
            assert time.monotonic() < deadline, "haiku never crossed the ceiling"
            time.sleep(0.01)
        return admit(sid, lane)

    held.admit = late
    w.execute()
    admission = w.runs() / "gpt-6-sol" / "admission-log.jsonl"
    assert admission.exists() and admission.read_text() == ""
    assert [
        x["event"]
        for x in w.lines("gpt-6-sol")
        if x["event"] not in ("setup-start", "setup-end")
    ] == ["ceiling"]
    assert run_problems(w) == []


def test_a_conversation_under_way_at_the_ceiling_ends_budget_stop(world):
    model = "gpt-6-luna"
    w = world(models=(model,), overall_cap=0.0, spent_before=24.9)
    sid = w.draw_order[0]
    master = cr.master_seed(w.design["frozen_sha256"])
    first = cr.orders(master, model, w.draw_order, cr.ARMS)[sid][0]
    w.provider.specs = {(model, first, sid, 1): {"turns": 5, "cost": 0.06}}
    w.execute()
    line = next(
        x for x in w.attempts(model) if x["household"] == sid and x["arm"] == first
    )
    assert line["status"] == "budget_stop" and line["class"] == "ceiling"
    assert line["action"] == "stopped"
    assert run_problems(w) == []


def test_an_attempt_that_raises_is_saved_as_a_harness_error_record(world):
    model = "claude-opus-5.5"
    w = world(models=(model,))
    sid = w.draw_order[3]
    w.provider.specs = {(model, "pe3", sid, 1): {"raise": True}}
    w.execute()
    replaced = json.loads(
        (w.folder(model, "pe3") / "attempts" / f"{sid}-1.json").read_text()
    )
    assert replaced["status"] == "harness_error" and replaced["turns"] == []
    assert replaced["error"] == "RuntimeError: a test raised"
    assert replaced["tool_features"] == sorted(
        cr.arm_profile(model, "pe3").tool_features
    )
    line = next(
        x
        for x in w.attempts(model)
        if x["household"] == sid and x["attempt"] == 1 and x["arm"] == "pe3"
    )
    assert line["class"] == "none" and line["action"] == "rerun"
    assert run_problems(w) == []


def test_a_pool_that_lost_every_worker_is_started_again(world):
    model = "gpt-6-sol"
    starts = []

    class Losing(FakePool):
        def __init__(self, lanes):
            super().__init__(lanes)
            starts.append(self)

        def call(self, message):
            self.lost = 2  # every worker gone after this call
            return super().call(message)

    w = world(models=(model,), pool=Losing)
    sid = w.draw_order[0]
    w.provider.specs = {(model, "pe", sid, 1): {"calls": [{"situation": "{}"}]}}
    w.execute()
    assert len(starts) == 2 and starts[0].closed
    setup = [e for e in w.events(model) if e.get("phase") == "restart"]
    assert [e["event"] for e in setup] == ["setup-start", "setup-end"]
    assert setup[0]["start"] == setup[0]["time"] == setup[1]["start"]
    assert setup[1]["time"] >= setup[0]["time"]
    assert setup[1]["outcome"] == "ready"
    assert run_problems(w) == []


def test_a_pool_that_cannot_start_again_stops_the_model(world, monkeypatch):
    model = "gpt-6-sol"
    made = []

    def pool(lanes):
        made.append(1)
        return FakePool(lanes, fail=len(made) > 1)

    w = world(models=(model,), pool=pool)
    sid = w.draw_order[0]
    w.provider.specs = {(model, "pe", sid, 1): {"calls": [{"situation": "{}"}]}}
    original = FakePool.call

    def losing(self, message):
        self.lost = 2
        return original(self, message)

    monkeypatch.setattr(FakePool, "call", losing)
    w.execute()
    stops = w.events(model, "stop")
    assert stops and "engine pool" in stops[0]["reason"]
    assert stops[0]["cause"] == "pool"
    setup = [e for e in w.events(model) if e.get("phase") == "restart"]
    assert [e["event"] for e in setup] == ["setup-start", "setup-end"]
    assert setup[1]["outcome"] == "failed"
    assert run_problems(w) == []


def test_a_household_a_stop_cuts_short_is_under_way_until_the_stop(world):
    """Lane 1's first household loses the pool in its first arm, and the
    restart waits while lane 2 finishes its household and
    decides its next: the household lane 1 cut short has ended its last
    attempt, but it is still under way, so its spend is not counted."""
    model = "gpt-6-sol"
    made = []
    other_second, restarting, decided_after = (
        threading.Event(),
        threading.Event(),
        threading.Event(),
    )

    class Losing(FakePool):
        def call(self, message):
            assert other_second.wait(30)
            self.lost = 2
            return super().call(message)

    def pool(lanes):
        made.append(1)
        if len(made) > 1:
            restarting.set()
            assert decided_after.wait(30)
            raise RuntimeError("tool worker failed to start: a test")
        return Losing(lanes)

    w = world(models=(model,), pool=pool)
    cut, other, after = w.draw_order[0], w.draw_order[1], w.draw_order[3]
    lanes = w.run.lanes[model]
    orders, admit = lanes.orders, lanes.admit

    def in_second(lanes):
        other_second.set()
        assert restarting.wait(30)

    def admitted(sid, lane):
        ok = admit(sid, lane)
        if sid == after and ok:
            decided_after.set()
            # Keep this admitted household from racing the failed restart
            # for the pool lock before lane 1 records its stop.
            with lanes.cond:
                assert lanes.cond.wait_for(lambda: lanes.stopped, timeout=30)
        return ok

    lanes.admit = admitted
    w.provider.specs = {
        (model, orders[cut][0], cut, 1): {"calls": [{"situation": "{}"}]},
        (model, orders[other][1], other, 1): {"check": in_second},
    }
    w.execute()
    stop = w.events(model, "stop")[0]["time"]
    decided = {x["household"]: x for x in w.lines(model, "admission-log.jsonl")}
    assert decided[after]["time"] < stop  # decided while the cut household waited
    assert decided[after]["finished_spend"] == pytest.approx(2 * COST)  # `other` only
    assert decided[after]["under_way"] == 2  # `cut` and `after`
    assert [x["arm"] for x in w.attempts(model) if x["household"] == cut] == [
        orders[cut][0]
    ]
    setup = [e for e in w.events(model) if e.get("phase") == "restart"]
    assert [e["event"] for e in setup] == ["setup-start", "setup-end"]
    assert setup[0]["start"] == setup[0]["time"] == setup[1]["start"]
    assert setup[1]["time"] >= decided[after]["time"]
    assert setup[1]["outcome"] == "failed"
    assert run_problems(w) == []


def test_an_interrupt_stops_every_model_and_lets_attempts_end(world):
    w = world(models=("gpt-6-luna", "gpt-6-sol"))
    sid = w.draw_order[0]
    first = w.run.lanes["gpt-6-luna"].orders[sid][0]

    def interrupt_inside(lanes):
        # The signal arrives during the household's first attempt, which
        # finishes only once the main loop has stopped the lanes, so no
        # timing on a loaded host lets the household's later arms start first.
        w.run.interrupt(2, None)
        until = time.time() + 30
        while not lanes.stopped and time.time() < until:
            time.sleep(0.01)

    w.provider.specs = {("gpt-6-luna", first, sid, 1): {"check": interrupt_inside}}
    w.execute()
    for m in w.models:
        stops = w.events(m, "stop")
        assert len(stops) == 1 and stops[0]["reason"] == "operator stop (signal 2)"
        assert stops[0]["cause"] == "interrupt"
        assert not [x for x in w.attempts(m) if x["start"] > stops[0]["time"]]
    luna = [x for x in w.attempts("gpt-6-luna") if x["household"] == sid]
    assert luna and len(luna) < len(cr.ARMS)  # cut by the stop
    assert run_problems(w) == []


def test_a_failed_explain_trace_is_inconclusive(world):
    """The explain feature's trace catches its own errors and returns them
    under `explanations`: a MemoryError there is the host's, not a miss."""

    class Explaining(FakePool):
        def call(self, message):
            self.messages.append(message)
            return {
                "results": {"snap": {"values": {"spm": 1.0}}},
                "explanations": {"snap": {"error": "MemoryError: a test"}},
            }, 0.0

    model = "gpt-6-luna"
    w = world(models=(model,), pool=Explaining)
    sid = w.draw_order[0]
    w.provider.specs = {(model, "pe3", sid, 1): {"calls": [{"situation": "{}"}]}}
    w.execute()
    line = next(
        x for x in w.attempts(model) if x["household"] == sid and x["arm"] == "pe3"
    )
    assert line["class"] == "inconclusive" and line["action"] == "stands"
    assert run_problems(w) == []


def test_no_household_is_decided_after_the_crossing(world):
    """The crossing lands between the lanes' halt check and the decision: the
    decision's time is taken under the ceiling's lock, after a second look."""
    w = world(models=("gpt-6-luna",))
    lanes = w.run.lanes["gpt-6-luna"]
    halted = lanes.halted

    def crossing():
        result = halted()
        if not result:
            w.run.ceiling.add(1e6)  # another lane's spend, just after the check
        return result

    lanes.halted = crossing
    decided = lanes.admit(w.draw_order[0], 1)
    lines = w.lines("gpt-6-luna", "admission-log.jsonl")
    assert decided is False and lines == []


@pytest.mark.parametrize(
    "when", ["before the run", "before the run, misdated", "during the pause"]
)
def test_a_resume_written_before_the_pause_is_ignored(world, when, monkeypatch):
    """A resume left from before a pause would end that pause unseen: it is
    set aside, and the pause holds until a resume written during it. One
    found while no pause holds is set aside at once, whatever time it
    states; one found during the pause but stamped before it is set aside
    too."""
    model = "gpt-6-luna"
    w = world(models=(model,))
    sid = w.draw_order[0]
    folder = w.runs() / model
    folder.mkdir(parents=True)
    stale = {"time": time.time(), "note": "stale"}
    if when.startswith("before the run"):
        if when.endswith("misdated"):
            stale["time"] += 3600.0  # a writer whose clock runs ahead
        cr.write_json(folder / "RESUME.json", stale)

    lanes, watch = w.run.lanes[model], w.run.watch
    planted, fresh = False, False

    def supervised(*args, **kwargs):
        nonlocal planted, fresh
        with lanes.cond:
            if when == "during the pause" and lanes.paused and not planted:
                cr.write_json(folder / "RESUME.json", stale)
                planted = True
        watch(*args, **kwargs)
        with lanes.cond:
            if (
                lanes.paused
                and list(folder.glob("resume-ignored-*.json"))
                and not fresh
            ):
                # The stale note has been read and archived before its
                # replacement exists; the next watch sees only the fresh one.
                cr.write_json(
                    folder / "RESUME.json",
                    {"time": cr.clock(), "note": "fixed in a test"},
                )
                fresh = True

    monkeypatch.setattr(w.run, "watch", supervised)

    w.provider.specs = {
        (model, "pe3", sid, 1): {
            "status": "provider_error",
            "error": "AuthenticationError: bad key",
            "turns": 0,
        }
    }
    w.execute()
    pauses, resumes = w.events(model, "pause"), w.events(model, "resume")
    assert len(pauses) == 1 and len(resumes) == 1
    assert resumes[0]["reason"] == "fixed in a test"
    assert resumes[0]["time"] >= pauses[0]["time"]
    ignored = list(folder.glob("resume-ignored-*.json"))
    assert len(ignored) == 1 and json.loads(ignored[0].read_text()) == stale
    assert run_problems(w) == []


def test_the_signal_handler_only_notes_the_signal(world, monkeypatch):
    """The handler runs on the main thread between any two of its bytecodes,
    perhaps holding a lock it would need: it takes none. A second signal
    exits at once."""
    w = world(models=("gpt-6-luna",))
    lanes = w.run.lanes["gpt-6-luna"]
    exits = []
    monkeypatch.setattr(os, "_exit", lambda code: exits.append(code))
    with w.run._say_lock, lanes.cond, lanes._log_lock:
        w.run.interrupt(2, None)  # would deadlock if it took any of these
    assert w.run.signalled == 2 and not lanes.stopped
    assert w.lines("gpt-6-luna") == []
    w.run.interrupt(15, None)
    assert exits == [130]


def test_an_attempt_that_raises_after_spending_keeps_its_cost(world):
    model = "claude-haiku-5.5"
    w = world(models=(model,))
    sid = w.draw_order[0]
    first = w.run.lanes[model].orders[sid][0]
    w.provider.specs = {
        (model, first, sid, 1): {"turns": 2, "cost": 0.03, "raise_after": True}
    }
    w.execute()
    replaced = json.loads(
        (w.folder(model, first) / "attempts" / f"{sid}-1.json").read_text()
    )
    assert replaced["status"] == "harness_error" and replaced["turns"] == []
    assert replaced["totals"]["cost_usd"] == pytest.approx(0.06)
    assert run_problems(w) == []  # the ceiling counted it, and so do the records


def test_an_attempt_past_its_deadline_is_abandoned_and_stops_the_model(
    world, monkeypatch
):
    """The conversation runs on in its own thread; at the deadline its record
    is a harness error with the spend so far, the model stops, and the
    conversation ends `budget_stop` at its next turn. Its spend after the
    deadline is a late-cost event. The second turn waits for the abandon, so
    the split does not depend on when the waiting thread wakes, and the join's
    own timeout pins the deadline, because that wait hides when the abandon came."""
    monkeypatch.setattr(cr, "ATTEMPT_DEADLINE", 1.0)
    abandoned = threading.Event()
    abandon = cr.AttemptSpend.abandon
    join = threading.Thread.join
    waits = {}

    def recorded_join(thread, timeout=None):
        waits.setdefault(thread.name, timeout)
        return join(thread, timeout)

    monkeypatch.setattr(threading.Thread, "join", recorded_join)

    def abandon_then_release(spend):
        spent = abandon(spend)
        abandoned.set()
        return spent

    monkeypatch.setattr(cr.AttemptSpend, "abandon", abandon_then_release)
    model = "gpt-6-luna"
    w = world(models=(model, "claude-haiku-5.5"))
    sid = w.draw_order[0]
    first = w.run.lanes[model].orders[sid][0]
    w.provider.specs = {
        (model, first, sid, 1): {"turns": 4, "cost": 0.01, "hold": abandoned},
        **{
            ("claude-haiku-5.5", label, s, 1): {"sleep": 0.2}
            for label in cr.ARMS
            for s in w.draw_order[:2]
        },
    }
    w.execute()
    assert waits[f"{model}-{sid}-{first}-1"] == 1.0
    line = next(
        x for x in w.attempts(model) if x["household"] == sid and x["arm"] == first
    )
    final = json.loads((w.folder(model, first) / f"{sid}.json").read_text())
    assert final["error"].startswith("AttemptDeadline: past the attempt deadline")
    assert final["totals"]["cost_usd"] == pytest.approx(0.01)  # turn 1 only
    assert line["class"] == "none"  # its rerun is cut short by the stop
    stops = w.events(model, "stop")
    assert len(stops) == 1 and stops[0]["cause"] == "deadline"
    late = w.events(model, "late-cost")
    assert len(late) == 1 and late[0]["cost_usd"] == pytest.approx(0.01)
    assert not [x for x in w.attempts(model) if x["start"] > line["end"]]
    assert len(w.attempts("claude-haiku-5.5")) == N_DRAW * len(cr.ARMS)
    assert run_problems(w) == []


def test_a_sampler_whose_samples_fail_stops_every_model(world):
    models = ("gpt-6-luna", "gpt-6-sol")
    w = world(models=models)
    w.provider.specs = {
        (m, label, sid, 1): {"sleep": 0.1}
        for m in models
        for label in labels_of(m)
        for sid in w.draw_order
    }
    threading.Timer(0.3, lambda: setattr(w.readers, "pressure", None)).start()
    w.execute()
    for m in models:
        stops = w.events(m, "stop")
        assert len(stops) == 1 and stops[0]["cause"] == "sampler"
        assert "samples failing since" in stops[0]["reason"]
    assert run_problems(w) == []


def failing_settle(lanes, sid, times):
    """Lanes.settle, failing its first `times` calls for household `sid`."""
    original, calls = lanes.settle, []

    def settle(at, done):
        if at == sid and len(calls) < times:
            calls.append(at)
            raise RuntimeError("a test's runner defect")
        return original(at, done)

    lanes.settle = settle
    return calls


@pytest.mark.parametrize("times", [1, 2])
def test_a_runner_error_stops_every_model_and_writes_what_ended(world, times):
    """A runner error in a household's pass: every model stops, and that
    household's ended attempts are classed, or `unsettled` if classing fails
    again, and written with their lines before the lane ends."""
    models = ("gpt-6-luna", "gpt-6-sol")
    w = world(models=models)
    sid = w.draw_order[2]
    failing_settle(w.run.lanes["gpt-6-luna"], sid, times)
    w.execute()
    for m in models:
        stops = w.events(m, "stop")
        assert len(stops) == 1 and stops[0]["cause"] == "runner-error"
    mine = [x for x in w.attempts("gpt-6-luna") if x["household"] == sid]
    assert len(mine) == len(cr.ARMS)  # the pass ended before the error
    assert {x["class"] for x in mine} == ({"ok"} if times == 1 else {"unsettled"})
    for label in cr.ARMS:
        assert (w.folder("gpt-6-luna", label) / f"{sid}.json").exists()
    assert run_problems(w) == []


def test_each_attempt_is_on_disk_before_the_next_starts(world, monkeypatch):
    """An ended attempt is written, synced, before its household's next
    attempt starts; a replaced one is saved, with its line, before its rerun
    starts."""
    model = "claude-haiku-5.5"
    w = world(models=(model,))
    sid = w.draw_order[0]
    order = w.run.lanes[model].orders[sid]
    import fcntl

    if not hasattr(fcntl, "F_GETPATH"):
        pytest.skip("no F_GETPATH: the paths synced cannot be told")
    synced: list[str] = []
    real = os.fsync

    def fsync(fd):
        path = fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024))
        synced.append(path.rstrip(b"\0").decode())
        return real(fd)

    monkeypatch.setattr(os, "fsync", fsync)
    seen = {}

    def before_second(lanes):
        seen["in-flight"] = (
            lanes.folder / "in-flight" / sid / f"{order[0]}-1.json"
        ).exists()

    def before_rerun(lanes):
        seen["replaced"] = (
            w.folder(model, order[1]) / "attempts" / f"{sid}-1.json"
        ).exists()
        seen["line"] = any(
            x["household"] == sid and x["arm"] == order[1] and x["attempt"] == 1
            for x in w.attempts(model)
        )

    error = {"status": "provider_error", "error": "RateLimitError: slow"}
    w.provider.specs = {
        (model, order[1], sid, 1): {**error, "check": before_second},
        (model, order[1], sid, 2): {"check": before_rerun},
    }
    w.execute()
    assert seen == {"in-flight": True, "replaced": True, "line": True}
    # Each whole-file write is synced under a new, randomly named temporary
    # file before its rename.
    rule = (
        "each whole-file write is synced under a fresh temporary name before its "
        "rename rule"
    )
    entry = re.compile(
        rf"/in-flight/{re.escape(sid)}/\.{re.escape(order[0])}-1\.json"
        r"\.[0-9a-f]{16}\.tmp$"
    )
    archive = re.compile(rf"/attempts/\.{re.escape(sid)}-1\.json\.[0-9a-f]{{16}}\.tmp$")
    assert any(entry.search(p) for p in synced), rule
    assert any(archive.search(p) for p in synced), rule
    assert run_problems(w) == []


FROZEN_BYTES = b"Frozen pre-registration bytes.\n"


def plant_at_old_temporary_name(tmp_path: Path, plant: str) -> tuple[Path, Path]:
    """A canary file, and an entry of the planted type at `.s.json.tmp` (the
    old fixed temporary name of `s.json`) in a new households folder."""
    folder = tmp_path / "households"
    folder.mkdir()
    canary = tmp_path / "frozen.md"
    canary.write_bytes(FROZEN_BYTES)
    planted = folder / ".s.json.tmp"
    if plant == "hard-link":
        os.link(canary, planted)
    elif plant == "symlink":
        planted.symlink_to(canary)
    elif plant == "directory":
        planted.mkdir()
    elif plant == "fifo":
        os.mkfifo(planted)
    else:
        canary.chmod(0o444)
        os.link(canary, planted)
    return canary, planted


@pytest.mark.parametrize(
    "plant", ["hard-link", "symlink", "directory", "fifo", "read-only"]
)
def test_whole_file_writes_never_open_an_existing_temporary_name(tmp_path, plant):
    """An entry of any type at the old fixed temporary name is left alone: the
    writer creates a new file under a random name and never opens it. A FIFO
    there would block an open for writing, so an alarm bounds that case."""
    rule = "whole-file writes never open an existing name rule"
    canary, planted = plant_at_old_temporary_name(tmp_path, plant)
    before = planted.lstat()
    final = planted.parent / "s.json"
    payload = {"household": "s", "status": "ok"}

    def blocked(signum, frame):
        raise TimeoutError("the write blocked on the planted entry")

    previous = signal.signal(signal.SIGALRM, blocked) if plant == "fifo" else None
    try:
        if plant == "fifo":
            signal.alarm(10)
        sha = cr.write_json(final, payload)
    except Exception as error:
        pytest.fail(f"{rule}: {type(error).__name__}: {error}")
    finally:
        if plant == "fifo":
            signal.alarm(0)
            signal.signal(signal.SIGALRM, previous)
    assert sha == cr.sha256_file(final), rule
    assert json.loads(final.read_text()) == payload, rule
    assert canary.read_bytes() == FROZEN_BYTES, rule
    after = planted.lstat()
    assert (after.st_ino, after.st_mode) == (before.st_ino, before.st_mode), rule


def test_whole_file_write_retries_a_taken_temporary_name(tmp_path, monkeypatch):
    """A random temporary name that is already taken costs a retry under a new
    name; the taken entry, here a hard link to a frozen file, is never
    opened."""
    rule = "whole-file writes retry a taken temporary name rule"
    folder = tmp_path / "households"
    folder.mkdir()
    canary = tmp_path / "frozen.md"
    canary.write_bytes(FROZEN_BYTES)
    fixed = bytes(range(8))
    real = os.urandom
    draws = []

    def urandom(n):
        draws.append(n)
        return fixed[:n] if len(draws) == 1 else real(n)

    monkeypatch.setattr(cr.os, "urandom", urandom)
    taken = folder / f".s.json.{fixed.hex()}.tmp"
    os.link(canary, taken)
    payload = {"household": "s", "status": "ok"}
    sha = cr.write_json(folder / "s.json", payload)
    assert canary.read_bytes() == FROZEN_BYTES, rule
    assert taken.lstat().st_ino == canary.stat().st_ino, rule
    assert json.loads((folder / "s.json").read_text()) == payload, rule
    assert sha == cr.sha256_file(folder / "s.json"), rule
    assert len(draws) == 2, rule


def test_failed_whole_file_write_leaves_no_temporary_file(tmp_path):
    """A write that fails after its temporary file exists, here at the rename
    over a directory, removes that file and raises."""
    folder = tmp_path / "households"
    (folder / "x.json").mkdir(parents=True)
    with pytest.raises(OSError):
        cr.write_json(folder / "x.json", {"household": "x"})
    assert sorted(folder.glob(".x.json.*.tmp")) == [], (
        "failed whole-file writes remove their temporary file rule"
    )
    assert (folder / "x.json").is_dir()


def inventory_design(w: World) -> dict:
    """World's design with the two entries the write inventory reads beyond
    it: the no-tools runs and, for a web world, a linked calculator design.
    World itself is unchanged."""
    design = {**w.design, "no_tools": {"runs": str(w.tmp / "no-tools")}}
    if w.kind == "web":
        calculator = {
            **w.design,
            "kind": "calculator",
            "runs": str(w.tmp / "calculator-runs"),
            "arms": {a: a for a in cr.ARMS},
            "frontier_arms": {a: f"f-{a}" for a in cr.FRONTIER_ARMS},
        }
        path = w.tmp / "calculator-design.json"
        path.write_text(json.dumps(calculator))
        design["calculator"] = {"path": str(path), "sha256": cr.sha256_file(path)}
    return design


@pytest.mark.parametrize("place", ["final", "archive", "host", "in-flight-web"])
def test_stage_keeps_frozen_inputs_with_linked_temporary_names(world, place):
    """A hard link to the frozen pre-registration at the old temporary name of
    a household's final, its archived attempt, the host metadata or a web
    in-flight entry is a regular file, which the write inventory doesn't read.
    The writer itself must leave it alone."""
    rule = "stage writes leave frozen inputs alone through temporary names rule"
    if place == "in-flight-web":
        model = "gemini-3.5-flash-lite"
        w = world(kind="web", models=(model,))
    else:
        model = "claude-haiku-5.5"
        w = world(models=(model,))
    sid = w.draw_order[0]
    order = w.run.lanes[model].orders[sid]
    if place == "final":
        planted = w.folder(model, order[0]) / f".{sid}.json.tmp"
    elif place == "archive":
        error = {"status": "provider_error", "error": "RateLimitError: slow"}
        w.provider.specs = {(model, order[0], sid, 1): error}
        planted = w.folder(model, order[0]) / "attempts" / f".{sid}-1.json.tmp"
    elif place == "host":
        planted = w.runs() / "host" / ".host.json.tmp"
    else:
        planted = w.runs() / model / "in-flight" / sid / f".{order[0]}-1.json.tmp"
    planted.parent.mkdir(parents=True)
    os.link(w.design["preregistration"], planted)
    assert cr.write_location_problems(inventory_design(w)) == [], (
        "a linked temporary name is invisible to the write inventory"
    )
    w.execute()
    frozen = cr.sha256_file(w.design["preregistration"])
    assert frozen == w.design["frozen_sha256"], rule
    assert run_problems(w) == [], rule
    if place == "archive":
        assert (planted.parent / f"{sid}-1.json").is_file(), (
            "the rerun archived the household's first attempt"
        )


def test_arm_folder_spelled_as_a_summary_temporary_name_cannot_stop_the_summary(
    tmp_path,
):
    """An arm folder may be spelled as the run summary's old temporary name;
    the summary's write never opens that name, so the folder can't fail it."""
    rule = "an arm folder cannot stand in for a temporary file rule"
    folder = tmp_path / "runs" / "gpt-6-luna"
    arm = folder / ".run-summary-2026-11-27T140000Z.json.tmp"
    arm.mkdir(parents=True)
    summary = folder / "run-summary-2026-11-27T140000Z.json"
    try:
        sha = cr.write_json(summary, {"model": "gpt-6-luna"}, indent=2)
    except Exception as error:
        pytest.fail(f"{rule}: {type(error).__name__}: {error}")
    assert summary.is_file() and sha == cr.sha256_file(summary), rule
    assert arm.is_dir(), rule


def test_anchor_snapshot_is_staged_by_the_exclusive_writer(world, monkeypatch):
    """The push snapshot is written whole by the exclusive writer, so its
    temporary file is new and randomly named, and none is left behind."""
    rule = "every staged file has an exclusive temporary name rule"
    w = world(models=("gpt-6-luna",))
    real = cr.write_whole
    written: list[Path] = []

    def recorded(path, data):
        written.append(Path(path))
        return real(path, data)

    monkeypatch.setattr(cr, "write_whole", recorded)
    w.run.finish()
    snapshots = [p for p in written if p.name.endswith(".push-snapshot.jsonl")]
    assert snapshots, rule
    assert all(p.parent == w.runs() for p in snapshots), rule
    assert sorted(w.runs().glob("anchors.*.push-snapshot.tmp")) == [], rule
    assert sorted(w.runs().glob(".anchors.*.tmp")) == [], rule


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_leftover_temporary_names_are_inert_to_preflight(
    write_location_preflight, kind
):
    """A crash's leftover temporary files, in the old fixed and the new random
    form, are neither destinations nor leftovers: no writer opens them."""
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    model = stage.models[-1]
    label = stage.arms_for(model)[0]
    sid = design["draw_order"][0]
    runs = Path(design["runs"])
    arm = design[stage.folder_key_for(model)][label]
    households = runs / model / arm / design["stage"] / "households"
    finals = {
        households: f"{sid}.json",
        households / "attempts": f"{sid}-1.json",
        runs / "host": "host.json",
        runs / model: "manifest-2026-11-27T140000Z.json",
    }
    for folder, name in finals.items():
        folder.mkdir(parents=True, exist_ok=True)
        for leftover in (f".{name}.tmp", f".{name}.{'0' * 16}.tmp"):
            (folder / leftover).write_text("left by a crash\n")
    rule = "leftover temporary names are inert to preflight rule"
    assert cr.write_location_problems(design) == [], rule
    assert cr.leftover_stage_problems(design, stage) == [], rule


def test_the_worker_count_is_the_design_s(tmp_path, capsys):
    design = tmp_path / "design.json"
    design.write_text(
        json.dumps({"kind": "calculator", "runs": str(tmp_path / "runs"), "workers": 2})
    )
    assert cr.main(["run", str(design), "--workers", "3"]) == 1
    assert "the design runs 2 engine workers" in capsys.readouterr().out


def test_the_checker_catches_a_runner_that_ignores_a_harness_failure(
    world, monkeypatch
):
    """trigger_problems is not vacuous: a runner whose harness failure does
    not stop the model fails it."""
    model = "claude-opus-5.5"
    w = world(models=(model,))
    sid = w.draw_order[0]
    w.provider.specs = {
        (model, "pe", sid, 1): {
            "status": "provider_error",
            "error": "BadRequestError: bad tools",
            "turns": 0,
        }
    }
    lanes = w.run.lanes[model]
    real = lanes.event

    def no_stop(kind, reason, at=None, cause=None, **extra):
        if cause == "harness":
            lanes.stopped = False  # the fault: the stop is not kept
            return
        real(kind, reason, at, cause, **extra)

    lanes.event = no_stop
    w.execute()
    problems = run_problems(w)
    assert any("a harness trigger" in p and "with no stop" in p for p in problems)
    assert any("an attempt started after a harness stop" in p for p in problems)


def test_the_checker_catches_an_edited_log_line(world):
    w = world(models=("gpt-6-sol",)).execute()
    path = w.runs() / "gpt-6-sol" / "admission-log.jsonl"
    lines = path.read_text().splitlines()
    edited = json.loads(lines[1])
    edited["finished_spend"] += 1.0
    path.write_text("\n".join([lines[0], json.dumps(edited)] + lines[2:]) + "\n")
    problems = run_problems(w)
    assert any("its prev is not the line before's hash" in p for p in problems)
    # An interior edit need not change a later anchor's head: its successor
    # still has its old bytes. A tail edit separately exercises the anchor.
    edited = json.loads(lines[-1])
    edited["finished_spend"] += 1.0
    path.write_text("\n".join(lines[:-1] + [json.dumps(edited)]) + "\n")
    problems = run_problems(w)
    assert any("is not the log's head" in p for p in problems)


KINDS = {
    "ok": {},
    "provider": {"status": "provider_error", "error": "RateLimitError: slow"},
    "none": {"status": "harness_error", "error": "RuntimeError: lost", "turns": 0},
    "model": {"status": "provider_error", "error": "BadRequestError: long"},
    "inconclusive": {"status": "provider_error", "error": "ProviderEmpty: none"},
    "pressure": {"pressure": True, "sleep": 0.04},
    "incomplete": {"status": "incomplete"},
    "harness": {"status": "provider_error", "error": "BadRequestError: x", "turns": 0},
    "costly": {"turns": 3, "cost": 0.2},
}


@settings(
    max_examples=12,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
@given(
    planted=st.lists(
        st.tuples(
            st.sampled_from(("claude-haiku-5.5", "gpt-6-sol")),
            st.sampled_from(cr.FRONTIER_ARMS),
            st.integers(0, N_DRAW - 1),
            st.integers(1, 3),
            st.sampled_from(sorted(KINDS)),
        ),
        max_size=10,
    ),
    cap=st.sampled_from([0.3, 0.6, 10.0]),
    spent_before=st.sampled_from([0.0, 24.0]),
)
def test_every_run_keeps_the_run_procedure(
    tmp_path_factory, fast, planted, cap, spent_before
):
    """Whatever fails, and wherever spend lands, the records follow every rule."""
    tmp = tmp_path_factory.mktemp("run")
    mp = pytest.MonkeyPatch()
    try:
        models = ("claude-haiku-5.5", "gpt-6-sol")
        w = World(
            tmp,
            mp,
            models=models,
            caps={m: cap for m in models},
            overall_cap=0.0,
            spent_before=spent_before,
        )
        w.provider.specs = {
            (model, label, w.draw_order[i], n): KINDS[kind]
            for model, label, i, n, kind in planted
        }
        w.execute()
        assert run_problems(w) == []
    finally:
        mp.undo()


def test_the_checker_catches_a_planted_fault(world):
    """run_problems is not vacuous: an edited log line fails it."""
    w = world(models=("gpt-6-sol",)).execute()
    path = w.runs() / "gpt-6-sol" / "run-log.jsonl"
    lines = path.read_text().splitlines()
    at = next(i for i, line in enumerate(lines) if "event" not in json.loads(line))
    first = json.loads(lines[at])
    first["class"] = "provider"
    lines[at] = json.dumps(first)
    path.write_text("\n".join(lines) + "\n")
    assert any("recomputed" in p for p in run_problems(w))


# ---------------------------------------------------------------- before a run


def test_the_preflight_names_a_missing_field():
    assert cr.preflight({}, cr.CHEAP) == [f"the design has no {', '.join(cr.REQUIRED)}"]


INVALID_SAVED_COSTS = [
    "missing-totals",
    "missing-cost",
    None,
    False,
    True,
    "0",
    math.nan,
    -0.01,
]


def invalidate_saved_cost(record, fault):
    if fault == "missing-totals":
        record.pop("totals")
    elif fault == "missing-cost":
        record["totals"].pop("cost_usd")
    else:
        record["totals"]["cost_usd"] = fault


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("record_kind", ["final", "replaced", "stub"])
@pytest.mark.parametrize("fault", INVALID_SAVED_COSTS)
def test_saved_attempt_cost_requires_an_explicit_valid_total(kind, record_kind, fault):
    record = {
        "scenario_id": "last-household",
        "kind": kind,
        "status": "harness_error" if record_kind == "stub" else "complete",
        "attempts": [],
        "totals": {"cost_usd": 0.0},
    }
    assert cr.attempt_cost(record) == 0.0
    invalidate_saved_cost(record, fault)
    refused = False
    try:
        cr.attempt_cost(record)
    except ValueError:
        refused = True
    assert refused, (
        "saved attempt costs require a present nonboolean finite nonnegative number"
    )


def test_live_attempt_cost_keeps_recording_a_missing_total():
    assert cr.attempt_cost({}, saved=False) == 0.0, (
        "live accounting retains records before saved-evidence validation"
    )


def synthetic_development_tree(root, kind, expected):
    """Only invented costs; retain the registered development folder counts."""
    stage = cr.STAGES[kind]
    for model in stage.models:
        if kind == "web":
            unit = expected[model] / (2 * cr.HOUSEHOLDS)
            groups = [
                (root / model / arm / board / "households", 50)
                for arm in ("web", "web-pe3")
                for board in ("mctest", "mafree")
            ]
        else:
            unit = expected[model] / (cr.HOUSEHOLDS * len(stage.arms_for(model)))
            arms = (
                ["pe3", *(f"abl-{n:02}" for n in range(15))]
                if model in cr.CHEAP
                else ["pe"]
            )
            groups = [
                (
                    root / model / arm / "mctest/households",
                    20 if model in cr.CHEAP else 10,
                )
                for arm in arms
            ]
        for folder, count in groups:
            folder.mkdir(parents=True, exist_ok=True)
            for n in range(count):
                (folder / f"synthetic-{n:03}.json").write_text(
                    json.dumps({"totals": {"cost_usd": unit}})
                )


def anchor_setup_environment():
    """The environment of a synthetic anchor clone's setup Git commands: the
    process's own, without any GIT_CONFIG* name, and with no global or system
    config file. So no host setting (a hooks path, a file-system monitor, an
    excludes file) runs or applies while the source and the clone are built.
    The preflight's own reads still see the test's global file
    (anchor_git_config)."""
    return {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("GIT_CONFIG")
    } | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def synthetic_anchor_clone(tmp_path, kind, source_root=None):
    """A local clone with synthetic history and registered remote metadata.

    Its source sits in `source_root`, by default tmp_path's parent, which the
    session's tests share; a test that must watch the source being built
    passes a folder of its own. Every setup command reads no host config
    (anchor_setup_environment)."""
    branches = {
        "calculator": "anchors/v2-confirmatory",
        "web": "anchors/v2-confirmatory-web",
    }
    setup = anchor_setup_environment()
    if source_root is None:
        source_root = tmp_path.parent
    source = source_root / "anchor-fixture-source"
    if not source.exists():
        subprocess.run(
            [
                "git",
                "init",
                "--quiet",
                "--template=",
                "--initial-branch=fixture",
                str(source),
            ],
            check=True,
            env=setup,
        )
        subprocess.run(
            [
                "git",
                "-C",
                str(source),
                "-c",
                "user.name=Anchor fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "--quiet",
                "--allow-empty",
                "-m",
                "Create synthetic anchor history.",
            ],
            check=True,
            env=setup,
        )
    repo = tmp_path / f"anchor-clone-{kind}"
    if not repo.exists():
        # No template: a host template can't put hooks or ignore rules in it.
        subprocess.run(
            [
                "git",
                "clone",
                "--quiet",
                "--shared",
                "--template=",
                str(source),
                str(repo),
            ],
            check=True,
            env=setup,
        )
        subprocess.run(
            ["git", "-C", str(repo), "checkout", "--quiet", "-b", branches[kind]],
            check=True,
            env=setup,
        )
        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "remote",
                "set-url",
                "origin",
                "https://github.com/PolicyEngine/policybench-v2-anchors.git",
            ],
            check=True,
            env=setup,
        )
        # Clone-local values beat global and system ones, so the preflight's
        # reads of the helper's prerequisites give every host the same answer
        # here. Only hook.* keys in the host's global or system config can't
        # be masked from the clone.
        excludes = tmp_path / f"anchor-clone-{kind}-excludes"
        excludes.write_text("")
        for key, value in (
            ("user.name", "Anchor fixture"),
            ("user.email", "fixture@example.invalid"),
            ("core.excludesFile", str(excludes)),
            ("commit.gpgsign", "false"),
            ("core.hooksPath", str(repo.absolute() / ".git" / "hooks")),
        ):
            subprocess.run(
                ["git", "-C", str(repo), "config", key, value], check=True, env=setup
            )
    return repo


def december_block(design, calculator=None):
    """The December block (d2884) the rule gives a design's figures, at the
    rule's unrounded values: Argon's December expected cost twice its
    projection, each December cap and reserve at the December expected costs,
    and the December overall cap the registered one plus D. D and Argon's
    figure come from the calculator design's projection (`calculator`, the
    design itself when not given), which synthetic_development_tree writes
    from its expected costs."""
    stage = cr.STAGES[design["kind"]]
    projection = (design if calculator is None else calculator)["expected_costs"]
    d = cr.CALCULATOR_CAP * projection[cr.ARGON] / math.fsum(projection.values())
    november = {model: design["expected_costs"][model] for model in stage.models}
    total = math.fsum(november.values())
    december = dict(november)
    block = {"from": cr.DECEMBER_FROM}
    if stage.kind == "calculator":
        december[cr.ARGON] = block["argon_expected_cost"] = 2 * projection[cr.ARGON]
    stage_cap = cr.WEB_CAP if stage.kind == "web" else cr.CALCULATOR_CAP
    block["caps"] = {m: stage_cap * december[m] / total for m in stage.models}
    block["reserves"] = {m: 3 * december[m] / cr.HOUSEHOLDS for m in stage.models}
    overall = cr.WEB_OVERALL_CAP if stage.kind == "web" else cr.CALCULATOR_OVERALL_CAP
    block["overall_cap"] = overall + d
    return block


def complete_preflight_design(w, tmp_path):
    """Each calculator preflight starts after standing no-tools finals that pass
    the no-tools script's treatment checks: built through the harness from the
    fake board, whose files that script's loader checks before it calls the
    patched harness loader."""
    import csv

    from policybench.scenarios import scenario_to_dict
    from tests.test_confirmatory_no_tools_records import full_record

    board = Path(w.design["board"])
    (board / "reference_outputs.csv.meta.json").write_text(
        json.dumps(
            {
                "programs": ["snap"],
                "revisions": [
                    {"kind": "engine_upgrade", "engine_version": w.design["engine"]}
                ],
            }
        )
    )
    with (board / "scenarios.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["scenario_json"])
        writer.writerows(
            [json.dumps(scenario_to_dict(w.board["scenarios"][sid]))] for sid in POOL
        )
    pool = tmp_path / "pool.json"
    pool.write_text(json.dumps([{"id": s} for s in POOL]))
    baseline = tmp_path / "baseline-exclusions.json"
    baseline.write_text('{"exclusions": []}\n')
    design = dict(
        w.design,
        overall_cap=150.0,
        expected_costs={m: 1.0 for m in cr.STAGES["calculator"].models},
        caps={m: 145.0 / 6 for m in cr.STAGES["calculator"].models},
        reserves={m: 3.0 / cr.HOUSEHOLDS for m in cr.STAGES["calculator"].models},
        eligible_pool={"path": str(pool), "sha256": cr.sha256_file(pool)},
        baseline_exclusions={"path": str(baseline), "sha256": cr.sha256_file(baseline)},
        treatment_harness=str(cr.ROOT),
        run_commit="0" * 40,
        no_tools={
            "runs": str(tmp_path / "no-tools"),
            "folder": "none",
            "stage": "confirm",
        },
        development_runs=str(tmp_path / "development-runs"),
        anchor_command=[
            sys.executable,
            str(ANCHOR_SCRIPT),
            "--repo",
            str(synthetic_anchor_clone(tmp_path, "calculator")),
            str(tmp_path),
        ],
    )
    synthetic_development_tree(
        Path(design["development_runs"]), "calculator", design["expected_costs"]
    )
    design["december"] = december_block(design)
    for model in cr.CHEAP:
        for sid in design["draw_order"]:
            final = full_record(w.board, model, design["engine"], sid)
            final["predictions"] = {v: 1.0 for v in w.board["variables"][sid]}
            final["totals"] = {"cost_usd": 0.0}
            cr.write_json(
                Path(design["no_tools"]["runs"])
                / model
                / "none/confirm/households"
                / f"{sid}.json",
                final,
            )
    return design


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("fault", INVALID_SAVED_COSTS)
def test_preflight_refuses_invalid_saved_no_tools_cost_on_the_last_household(
    world, tmp_path, monkeypatch, kind, fault
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(w, web, tmp_path, kind)
    path = (
        Path(design["no_tools"]["runs"])
        / cr.CHEAP[-1]
        / "none/confirm/households"
        / f"{w.draw_order[-1]}.json"
    )
    record = json.loads(path.read_text())
    invalidate_saved_cost(record, fault)
    path.write_text(json.dumps(record))
    problems = cr.preflight(design, models)
    assert problems and any(
        "cost" in problem or "totals" in problem for problem in problems
    ), "preflight refuses invalid saved costs even on a model's final household"


def test_the_preflight_refuses_a_changed_draw_and_a_dirty_runner(
    world, tmp_path, monkeypatch
):
    w = world(models=("gpt-6-luna",))
    design = complete_preflight_design(w, tmp_path)
    design["draw_order"] = list(reversed(w.draw_order))
    monkeypatch.setattr(cr, "host_power", lambda: (True, False))
    problems = cr.preflight(design, ("gpt-6-luna",))
    text = "\n".join(problems)
    assert "the draw, recomputed" in text
    assert "not the run commit, clean" in text
    assert "lid open False" in text
    design["draw_order"] = w.draw_order
    assert "the draw" not in "\n".join(cr.preflight(design, ("gpt-6-luna",)))
    assert not any(
        p.startswith("no-tools") for p in cr.preflight(design, ("gpt-6-luna",))
    )


def test_preflight_refuses_a_pool_that_repeats_an_id(world, tmp_path, monkeypatch):
    """r8 code 9: draw picks positions, so a repeated pool row's id can be
    drawn twice. The preflight refuses the pool in the report's words; the
    recomputed draw's own refusal may be listed beside it."""
    w = world(models=("gpt-6-luna",))
    design = complete_preflight_design(w, tmp_path)
    monkeypatch.setattr(cr, "host_power", lambda: (True, True))
    refusal = "the eligible pool repeats an id"
    assert refusal not in cr.preflight(design, ("gpt-6-luna",)), (
        "a pool of distinct ids passes this check"
    )
    pool = Path(design["eligible_pool"]["path"])
    pool.write_text(json.dumps([{"id": sid} for sid in [*POOL, POOL[0]]]))
    design["eligible_pool"] = {"path": str(pool), "sha256": cr.sha256_file(pool)}
    problems = cr.preflight(design, ("gpt-6-luna",))
    assert refusal in problems, (
        f"preflight refuses a pool that repeats an id rule: {problems}"
    )


def test_run_refuses_a_draw_order_that_repeats_a_household(
    world, tmp_path, monkeypatch
):
    """The lanes key each household's state, spend and records by its id: a
    second pass would reset a finished household. Run refuses, in the no-tools
    runner's words, before it builds any model's lanes."""
    rule = "Run refuses a repeated household before any lane state rule"
    w = world()
    built = []
    lanes = cr.Lanes

    def recording_lanes(run, model, *rest):
        built.append(model)
        return lanes(run, model, *rest)

    monkeypatch.setattr(cr, "Lanes", recording_lanes)
    design = dict(w.design, draw_order=[*w.draw_order, w.draw_order[0]])
    try:
        cr.Run(
            design,
            design_sha256=cr.sha256_bytes(json.dumps(design).encode("utf-8")),
            models=w.models,
            converse=w.provider,
            pool_factory=FakePool,
            completion_for=lambda profile: None,
            host_factory=w.readers.host,
            out=io.StringIO(),
        )
    except Exception as error:
        refused = f"{type(error).__name__}: {error}"
    else:
        refused = None
    assert refused == "ValueError: draw_order repeats a household" and not built, (
        f"{rule}: Run gave {refused!r} after building lanes for {built}"
    )
    assert not os.path.lexists(w.runs()), f"{rule}: the runs folder exists"


# Git parses status.showUntrackedFiles before any option, so this setting makes
# `git status` exit 128 while `git rev-parse HEAD` and a diff between commits
# still succeed (r8 code 7). Git 2.55 writes the cause and then the failed key
# on two stderr lines.
FAILED_STATUS_CONFIG = {
    "GIT_CONFIG_COUNT": "1",
    "GIT_CONFIG_KEY_0": "status.showUntrackedFiles",
    "GIT_CONFIG_VALUE_0": "invalid-review-mode",
}


def test_preflight_refuses_a_failed_checkout_status(world, tmp_path, monkeypatch):
    """A failed status read of the runner checkout refuses with Git's message
    and is never read as a clean tree. The anchor clone's status read fails
    under the same setting, so the assertion names the runner checkout's
    refusal."""
    w = world(models=("gpt-6-luna",))
    design = complete_preflight_design(w, tmp_path)
    monkeypatch.setattr(cr, "host_power", lambda: (True, True))
    for name, value in FAILED_STATUS_CONFIG.items():
        monkeypatch.setenv(name, value)
    problems = cr.preflight(design, ("gpt-6-luna",))
    refused = [
        problem
        for problem in problems
        if problem.startswith("the runner checkout's Git state cannot be read: ")
        and f"git status --porcelain in {pilot.ROOT} failed (exit " in problem
        and "status.showuntrackedfiles" in problem
    ]
    assert len(refused) == 1 and not any(
        "not the run commit, clean" in problem for problem in problems
    ), f"the runner checkout's failed Git read refuses rule: {problems}"


# r8 code 8: one ambient name per case, set over the autouse fixture's clean
# environment. The first three are the treatment's own knobs, which the
# extractor reads at import, at each call or in model_profile; the last two are
# read by LiteLLM.
AMBIENT_REQUEST_SETTINGS = {
    "thinking-timeout": ("POLICYBENCH_THINKING_CLAUDE_REQUEST_TIMEOUT_SECONDS", "301"),
    "tool-choice": ("POLICYBENCH_TOOL_CHOICE", "auto"),
    "contract": ("POLICYBENCH_CONTRACT_OVERRIDE", "tool"),
    "drop-params": ("LITELLM_DROP_PARAMS", "1"),
    "base-url": ("OPENAI_BASE_URL", "http://invalid.example"),
}
BUNDLED_COST_MAP_REFUSAL = (
    "the environment must set LITELLM_LOCAL_MODEL_COST_MAP=True: without it "
    "LiteLLM loads its cost map from the network at import, which can change the "
    "model entries the treatment registers and the requests it sends"
)


@pytest.mark.parametrize(
    "case",
    [*AMBIENT_REQUEST_SETTINGS, "cost-map-unset", "cost-map-false", "control"],
)
def test_preflight_refuses_ambient_request_settings(world, tmp_path, monkeypatch, case):
    """A launch shell that sets a POLICYBENCH_ or LITELLM_ name, or a provider
    base URL, refuses before any write, naming it; one without
    LITELLM_LOCAL_MODEL_COST_MAP=True refuses with the cost map's own words.
    The control sets OPENAI_PROJECT, which chooses a billing account and stays
    allowed, over the fixture's bundled cost map."""
    w = world(models=("gpt-6-luna",))
    design = complete_preflight_design(w, tmp_path)
    monkeypatch.setattr(cr, "host_power", lambda: (True, True))
    runs = Path(design["runs"])
    before = tuple(sorted(runs.rglob("*"))) if runs.exists() else None
    if case in AMBIENT_REQUEST_SETTINGS:
        name, value = AMBIENT_REQUEST_SETTINGS[case]
        monkeypatch.setenv(name, value)
    elif case == "cost-map-unset":
        monkeypatch.delenv("LITELLM_LOCAL_MODEL_COST_MAP")
    elif case == "cost-map-false":
        monkeypatch.setenv("LITELLM_LOCAL_MODEL_COST_MAP", "False")
    else:
        monkeypatch.setenv("OPENAI_PROJECT", "proj_example")
    problems = cr.preflight(design, ("gpt-6-luna",))
    after = tuple(sorted(runs.rglob("*"))) if runs.exists() else None
    assert after == before, (
        f"preflight ambient request settings rule: the runs root changed: {after}"
    )
    cost_map = [p for p in problems if "LITELLM_LOCAL_MODEL_COST_MAP" in p]
    if case in AMBIENT_REQUEST_SETTINGS:
        refusal = (
            f"the environment sets {name}; unset it: names of this kind can change "
            "the treatment's requests, and the design doesn't bind them"
        )
        assert refusal in problems, (
            f"preflight ambient request settings rule: {problems}"
        )
    elif case.startswith("cost-map-"):
        assert cost_map == [BUNDLED_COST_MAP_REFUSAL], (
            f"preflight bundled cost map rule: {problems}"
        )
    else:
        assert not any("OPENAI_PROJECT" in p for p in problems), (
            f"preflight ambient request settings rule: {problems}"
        )
        assert cost_map == [], f"preflight bundled cost map rule: {problems}"


@pytest.mark.parametrize(
    "case",
    [
        "flag-unset",
        "contract-override-empty",
        "inert-name",
        "pythonpath",
        "clean",
        "web-flag-unset",
        "web-clean",
    ],
)
def test_a_launch_without_the_cost_map_flag_imports_no_litellm(
    world, tmp_path, monkeypatch, case
):
    """A cold launch without the cost-map flag or with any refused setting
    returns from preflight before building a model profile or importing
    LiteLLM; the clean calculator and web controls prove the cold preflight
    otherwise reaches a LiteLLM import inside _preflight."""
    rule = "launch settings refuse before the first LiteLLM import rule"
    if case.startswith("web-"):
        _, design = complete_web_design(world, tmp_path, monkeypatch)
    else:
        design = complete_preflight_design(world(models=("gpt-6-luna",)), tmp_path)
    design_path = tmp_path / "cold-design.json"
    design_path.write_text(json.dumps(design))
    sentinel_root = tmp_path / "sentinel"
    (sentinel_root / "litellm").mkdir(parents=True)
    marker = tmp_path / "litellm-imported.txt"
    (sentinel_root / "litellm" / "__init__.py").write_text(
        "import pathlib, traceback\n"
        f"pathlib.Path({str(marker)!r}).write_text(''.join(traceback.format_stack()))\n"
        "raise ImportError('sentinel litellm imported')\n"
    )
    program = (
        "import sys\n"
        "sys.path[:0] = [sys.argv[1], sys.argv[2]]\n"
        "import confirmatory_run as cr\n"
        "raise SystemExit(cr.main(['run', sys.argv[3], '--dry-run']))\n"
    )
    env = dict(os.environ)
    if case in ("flag-unset", "web-flag-unset"):
        env.pop("LITELLM_LOCAL_MODEL_COST_MAP", None)
    elif case == "contract-override-empty":
        env["POLICYBENCH_CONTRACT_OVERRIDE"] = ""
    elif case == "inert-name":
        env["POLICYBENCH_R5F_PROBE"] = "1"
    elif case == "pythonpath":
        env["PYTHONPATH"] = str(tmp_path / "shadow")
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            program,
            str(sentinel_root),
            str(cr.ROOT / "scripts"),
            str(design_path),
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    lines = [
        line.removeprefix("- ")
        for line in result.stdout.splitlines()
        if line.startswith("- ")
    ]
    if case in ("clean", "web-clean"):
        assert marker.exists(), (
            f"{rule}: clean control did not reach LiteLLM import: "
            f"rc={result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
        stack = marker.read_text()
        assert "in _preflight" in stack, f"{rule}: unexpected import stack:\n{stack}"
    else:
        assert not marker.exists(), (
            f"{rule}: LiteLLM was imported before refusal:\n{marker.read_text()}"
        )
        assert result.returncode == 1, (
            f"{rule}: expected exit 1, got {result.returncode}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
        if case in ("flag-unset", "web-flag-unset"):
            assert BUNDLED_COST_MAP_REFUSAL in lines, f"{rule}: {result.stdout}"
        elif case == "contract-override-empty":
            expected = (
                "the environment sets POLICYBENCH_CONTRACT_OVERRIDE; unset it: "
                "names of this kind can change the treatment's requests, and "
                "the design doesn't bind them"
            )
            assert expected in lines, f"{rule}: {result.stdout}"
            assert "the design is malformed" not in result.stdout, (
                f"{rule}: {result.stdout}"
            )
        elif case == "inert-name":
            expected = (
                "the environment sets POLICYBENCH_R5F_PROBE; unset it: "
                "names of this kind can change the treatment's requests, and "
                "the design doesn't bind them"
            )
            assert expected in lines, f"{rule}: {result.stdout}"
        elif case == "pythonpath":
            assert any(
                line.startswith("the environment sets PYTHONPATH;") for line in lines
            ), f"{rule}: {result.stdout}"


@pytest.mark.parametrize(
    "case", ["inert-name", "invalid-override", "path-name-and-raise"]
)
def test_a_name_added_during_import_still_refuses(world, tmp_path, monkeypatch, case):
    """A refused setting added during LiteLLM's import (load_dotenv) is still
    named by the post-import rescan when preflight ends normally, and by
    preflight's handler when a later profile call raises."""
    rule = "a setting LiteLLM's import adds still refuses rule"
    design = complete_preflight_design(world(models=("gpt-6-luna",)), tmp_path)
    monkeypatch.setattr(cr, "host_power", lambda: (True, True))
    if case == "inert-name":
        additions = {"POLICYBENCH_R5F_DOTENV": "1"}
    elif case == "invalid-override":
        additions = {"POLICYBENCH_CONTRACT_OVERRIDE": ""}
    else:
        additions = {
            "PYTHONPATH": str(tmp_path / "shadow"),
            "POLICYBENCH_CONTRACT_OVERRIDE": "",
        }
    real_arm_profile = cr.arm_profile
    added = False

    def arm_profile_with_dotenv(model, label):
        nonlocal added
        if not added:
            added = True
            for name, value in additions.items():
                monkeypatch.setenv(name, value)
        return real_arm_profile(model, label)

    monkeypatch.setattr(cr, "arm_profile", arm_profile_with_dotenv)
    problems = cr.preflight(design, ("gpt-6-luna",))
    if case == "inert-name":
        expected = (
            "the environment sets POLICYBENCH_R5F_DOTENV; unset it: names of "
            "this kind can change the treatment's requests, and the design "
            "doesn't bind them"
        )
        assert expected in problems, f"{rule}: {problems}"
    elif case == "invalid-override":
        expected = (
            "the environment sets POLICYBENCH_CONTRACT_OVERRIDE; unset it: "
            "names of this kind can change the treatment's requests, and the "
            "design doesn't bind them"
        )
        assert expected in problems, f"{rule}: {problems}"
        assert problems[-1].startswith("the design is malformed: "), (
            f"{rule}: {problems}"
        )
    else:
        assert any(
            p.startswith("the environment sets PYTHONPATH;") for p in problems
        ), f"{rule}: {problems}"
        assert problems[-1].startswith("the design is malformed: "), (
            f"{rule}: {problems}"
        )


@pytest.mark.parametrize("encoding", ["ISO8859-1", "utf-8"], ids=["iso8859-1", "utf-8"])
def test_launch_settings_require_a_utf8_locale(encoding):
    """The launch settings check refuses a non-UTF-8 locale encoding and
    accepts UTF-8."""
    rule = "launch settings require a UTF-8 locale rule"
    problems = cr.launch_setting_problems(encoding=encoding)
    if encoding == "ISO8859-1":
        assert len(problems) == 1 and problems[0].startswith(
            "the locale's text encoding is ISO8859-1, not UTF-8"
        ), f"{rule}: {problems}"
    else:
        assert problems == [], f"{rule}: {problems}"


@pytest.mark.parametrize(
    "route",
    [
        "pythonpath",
        "pythonhome",
        "dyld",
        "allowed-names",
        "no-safe-path",
        "no-tools-no-safe-path",
        "empty-entry",
        "outside-entry",
        "editable",
        "origin-mismatch",
        "litellm-version",
        "litellm-absent",
        "foreign-module",
        "namespace-outside",
        "clean",
    ],
)
def test_import_route_problems_refuses_each_route(tmp_path, monkeypatch, route):
    """import_route_problems refuses every environment, flag, import-path,
    editable-install, distribution-origin, LiteLLM-version and loaded-module
    route outside the checkout, standard library and site-packages."""
    rule = (
        "a stage imports only its checkout and its interpreter's stdlib and "
        "site-packages rule"
    )
    monkeypatch.setattr(cr, "distribution_origin_problems", lambda: [])
    environ = {"PYTHONPYCACHEPREFIX": str(tmp_path)}
    flags = SimpleNamespace(safe_path=1)
    path = [str(cr.ROOT), str(cr.ROOT / "scripts")]
    modules = {"json": json}
    distributions = lambda: []  # noqa: E731
    versions = lambda name: cr.pilot.GEMINI_SEARCH_PATCH_LITELLM  # noqa: E731
    spawns_workers = True
    expected_prefix = None

    if route == "pythonpath":
        environ["PYTHONPATH"] = str(tmp_path / "shadow")
        expected_prefix = "the environment sets PYTHONPATH;"
    elif route == "pythonhome":
        environ["PYTHONHOME"] = str(tmp_path / "home")
        expected_prefix = "the environment sets PYTHONHOME;"
    elif route == "dyld":
        environ["DYLD_INSERT_LIBRARIES"] = str(tmp_path / "lib.dylib")
        expected_prefix = "the environment sets DYLD_INSERT_LIBRARIES;"
    elif route == "allowed-names":
        environ.update(
            {
                "PYTHONPYCACHEPREFIX": str(tmp_path),
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONSAFEPATH": "1",
                "PYTHONNOUSERSITE": "1",
                "PYTHONUTF8": "1",
                "PYTHON_DOTENV_DISABLED": "1",
            }
        )
    elif route == "no-safe-path":
        flags = SimpleNamespace(safe_path=0)
        expected_prefix = "the runner must start with -P"
    elif route == "no-tools-no-safe-path":
        flags = SimpleNamespace(safe_path=0)
        spawns_workers = False
    elif route == "empty-entry":
        path = ["", *path]
        expected_prefix = "the import path holds"
    elif route == "outside-entry":
        path = [*path, str(tmp_path / "outside")]
        expected_prefix = "the import path holds"
    elif route == "editable":
        distributions = lambda: [  # noqa: E731
            SimpleNamespace(
                metadata={"Name": "fakepkg"},
                read_text=lambda n: (
                    '{"url": "file:///x", "dir_info": {"editable": true}}'
                    if n == "direct_url.json"
                    else None
                ),
            )
        ]
        expected_prefix = "the environment holds editable installs (fakepkg)"
    elif route == "origin-mismatch":
        monkeypatch.setattr(
            cr, "distribution_origin_problems", lambda: ["sentinel origin"]
        )
    elif route == "litellm-version":
        versions = lambda name: "1.0.0"  # noqa: E731
        expected_prefix = "the environment's litellm is 1.0.0, not"
    elif route == "litellm-absent":

        def missing_version(name):
            raise importlib.metadata.PackageNotFoundError(name)

        versions = missing_version
        expected_prefix = "the environment's litellm is absent, not"
    elif route == "foreign-module":
        modules = {
            **modules,
            "foreign_mod": SimpleNamespace(__file__=str(tmp_path / "x.py")),
        }
        expected_prefix = "1 loaded modules come from outside"
    elif route == "namespace-outside":
        modules = {
            **modules,
            "foreign_ns": SimpleNamespace(__file__=None, __path__=[str(tmp_path)]),
        }
        expected_prefix = "1 loaded modules come from outside"

    problems = cr.import_route_problems(
        spawns_workers,
        environ=environ,
        flags=flags,
        path=path,
        modules=modules,
        distributions=distributions,
        versions=versions,
    )
    if route == "origin-mismatch":
        assert problems == ["sentinel origin"], f"{rule}: {problems}"
    elif expected_prefix is None:
        assert problems == [], f"{rule}: {problems}"
    else:
        assert len(problems) == 1 and problems[0].startswith(expected_prefix), (
            f"{rule}: {problems}"
        )


def test_import_places_admits_this_interpreters_standard_library():
    """import_places reads standard-library entries from the base install, so
    every standard-library entry on this venv's sys.path (including
    lib-dynload) is admitted."""
    base = Path(sys.base_prefix).resolve()
    standard = [
        Path(entry).resolve()
        for entry in sys.path
        if entry
        and Path(entry).resolve().is_relative_to(base)
        and "site-packages" not in Path(entry).resolve().parts
    ]
    assert standard, (
        "the suite's interpreter has standard-library entries under its base install"
    )
    entries = cr.import_places()[0]
    missing = [entry for entry in standard if entry not in entries]
    assert not missing, (
        "a stage imports only its checkout and its interpreter's stdlib and "
        f"site-packages rule: standard-library entries refused: {missing}"
    )


@pytest.mark.parametrize("route", ["shadowed", "same-place"])
def test_distribution_origin_problems_sees_an_import_metadata_does_not_name(
    tmp_path, monkeypatch, route
):
    """A package shadowed earlier on sys.path without metadata passes the
    metadata version read while distribution_origin_problems refuses it."""
    rule = "an import loads the file its metadata names rule"
    site = tmp_path / "site"
    (site / "fakepkg").mkdir(parents=True)
    (site / "fakepkg" / "__init__.py").write_text("")
    dist_info = site / "fakepkg-1.0.dist-info"
    dist_info.mkdir(parents=True)
    (dist_info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: fakepkg\nVersion: 1.0\n"
    )
    shadow = tmp_path / "shadow"
    (shadow / "fakepkg").mkdir(parents=True)
    (shadow / "fakepkg" / "__init__.py").write_text("")
    monkeypatch.delitem(sys.modules, "fakepkg", raising=False)
    order = (
        [str(shadow), str(site)] if route == "shadowed" else [str(site), str(shadow)]
    )
    monkeypatch.setattr(sys, "path", [*order, *sys.path])
    importlib.invalidate_caches()
    problems = cr.distribution_origin_problems((("fakepkg", "fakepkg"),))
    if route == "shadowed":
        assert importlib.metadata.version("fakepkg") == "1.0", f"{rule}: version check"
        shadow_init = str((shadow / "fakepkg" / "__init__.py").resolve())
        site_init = str((site / "fakepkg" / "__init__.py").resolve())
        assert (
            len(problems) == 1
            and shadow_init in problems[0]
            and site_init in problems[0]
        ), f"{rule}: {problems}"
    else:
        assert problems == [], f"{rule}: {problems}"


@pytest.mark.parametrize(
    "drawing, clamshell, expected",
    [
        ("AC Power", "No", (True, True)),
        ("Battery Power", "No", (False, True)),
        ("AC Power", "Yes", (True, False)),
        ("Battery Power", "Yes", (False, False)),
    ],
)
def test_host_power_reads_pmset_and_ioreg(monkeypatch, drawing, clamshell, expected):
    output = {
        "pmset": f"Now drawing from '{drawing}'\n",
        "ioreg": f'      "AppleClamshellState" = {clamshell}\n',
    }

    def run(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, stdout=output[command[0]])

    monkeypatch.setattr(cr.subprocess, "run", run)
    assert cr.host_power() == expected


def test_the_preflight_refuses_a_runs_folder_with_records(world, tmp_path):
    w = world(models=("gpt-6-luna",)).execute()
    design = complete_preflight_design(w, tmp_path)
    text = "\n".join(cr.preflight(design, ("gpt-6-luna",)))
    assert "already holds records" in text and "already holds a host log" in text


@pytest.mark.parametrize(
    "fault,expected",
    [
        ("missing", "missing"),
        ("harness", "stop"),
        ("ceiling", "stopped"),
        ("history", "attempts list"),
    ],
)
def test_preflight_refuses_an_unfinished_no_tools_stage(
    world, tmp_path, fault, expected
):
    w = world(models=(cr.CHEAP[0],))
    design = complete_preflight_design(w, tmp_path)
    model, sid = cr.CHEAP[-1], w.draw_order[-1]
    path = (
        Path(design["no_tools"]["runs"])
        / model
        / "none/confirm/households"
        / f"{sid}.json"
    )
    payload = json.loads(path.read_text())
    if fault == "missing":
        path.unlink()
    else:
        if fault == "history":
            payload.pop("attempts")
        else:
            # A failed call leaves no reply: no answer and no prompt evidence.
            from tests.test_confirmatory_no_tools_records import OPTIONAL_EVIDENCE

            for key in OPTIONAL_EVIDENCE:
                payload.pop(key)
            payload.update(
                status="budget_stop" if fault == "ceiling" else "provider_error",
                error="BadRequestError" if fault == "harness" else None,
                predictions={v: None for v in payload["variables"]},
                turns=[],
            )
        path.write_text(json.dumps(payload))
    text = "\n".join(cr.preflight(design, (cr.CHEAP[0],)))
    assert "no-tools" in text and model in text and sid in text and expected in text


@pytest.mark.parametrize("relationship", ["equal", "inside", "contains"])
def test_preflight_refuses_overlapping_no_tools_and_calculator_roots(
    world, tmp_path, relationship
):
    w = world(models=(cr.CHEAP[0],))
    design = complete_preflight_design(w, tmp_path)
    calculator = Path(design["runs"])
    design["no_tools"]["runs"] = str(
        {
            "equal": calculator,
            "inside": calculator / "no-tools",
            "contains": calculator.parent,
        }[relationship]
    )
    assert any("roots overlap" in p for p in cr.preflight(design, (cr.CHEAP[0],)))


def test_resume_writes_the_operator_s_note(tmp_path):
    design = tmp_path / "design.json"
    design.write_text(
        json.dumps({"kind": "calculator", "runs": str(tmp_path / "runs")})
    )
    assert cr.main(["resume", str(design), "gpt-6-luna", "--note", "key rotated"]) == 0
    note = json.loads((tmp_path / "runs" / "gpt-6-luna" / "RESUME.json").read_text())
    assert note["note"] == "key rotated"


def complete_web_design(world, tmp_path, monkeypatch, *, archives=False, validate=True):
    """A web preflight with a genuinely ended synthetic calculator stage."""
    from types import SimpleNamespace

    w = world(
        overall_cap=150.0,
        caps={m: 145.0 / 6 for m in cr.STAGES["calculator"].models},
        reserve=3.0 / cr.HOUSEHOLDS,
    )
    if archives:
        model, sid = cr.CHEAP[0], w.draw_order[0]
        w.provider.specs = {
            (model, "pe", sid, n): {
                "status": "provider_error",
                "error": "RateLimitError: synthetic",
            }
            for n in (1, 2)
        }
    w.design.update(complete_preflight_design(w, tmp_path))
    w.execute()
    calculator = tmp_path / "calculator-design.json"
    calculator.write_text(json.dumps(w.design))
    design = copy.deepcopy(w.design)
    design.update(
        kind="web",
        runs=str(tmp_path / "web-runs"),
        arms={a: a.replace("+", "-") for a in cr.WEB_ARMS},
        calculator={"path": str(calculator), "sha256": cr.sha256_file(calculator)},
        expected_costs=dict(zip(cr.WEB_MODELS, (3.0, 5.0, 12.0))),
        caps=dict(zip(cr.WEB_MODELS, (18.0, 30.0, 72.0))),
        reserves={
            m: 3.0 * cost / cr.HOUSEHOLDS
            for m, cost in zip(cr.WEB_MODELS, (3.0, 5.0, 12.0))
        },
        overall_cap=270.0,
        spent_before=math.fsum(
            [w.design["spent_before"], *cr.calculator_evidence(w.design)]
        ),
        anchor_command=[
            sys.executable,
            str(ANCHOR_SCRIPT),
            "--repo",
            str(synthetic_anchor_clone(tmp_path, "web")),
            str(tmp_path),
        ],
    )
    del design["frontier_arms"]
    synthetic_development_tree(
        Path(design["development_runs"]), "web", design["expected_costs"]
    )
    design["december"] = december_block(design, w.design)
    monkeypatch.setattr(
        cr, "checkout_git", lambda *args: "0" * 40 if args[0] == "rev-parse" else ""
    )
    # The byte check and the bytecode rule read this checkout and this test
    # process (r9 code 5); their own tests cover them.
    monkeypatch.setattr(cr, "checkout_byte_problems", lambda root, modules=None: [])
    monkeypatch.setattr(cr, "bytecode_problems", lambda interpreter=None: [])
    monkeypatch.setattr(
        cr, "import_route_problems", lambda spawns_workers, **arguments: []
    )
    real = subprocess.run

    def git_pins(args, *a, **kw):
        if list(args) == ["git", "-C", str(cr.ROOT), "rev-parse", "HEAD"]:
            return SimpleNamespace(returncode=0, stdout=cr.TREATMENT_COMMIT + "\n")
        return real(args, *a, **kw)

    monkeypatch.setattr(subprocess, "run", git_pins)
    import policybench

    monkeypatch.setattr(policybench, "__path__", [str(cr.ROOT / "policybench")])
    for model in cr.WEB_MODELS:
        monkeypatch.setenv(
            pilot.provider_key(cr.arm_profile(model, "web").model_id), "synthetic"
        )
    if validate:
        assert cr.preflight(design, cr.WEB_MODELS) == []
    return w, design


@pytest.mark.parametrize("kind", ["calculator", "web", "linked"])
def test_preflight_requires_expected_costs_to_match_the_development_projection(
    world, tmp_path, monkeypatch, kind
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    if kind == "linked":
        design, models = copy.deepcopy(web), cr.WEB_MODELS
        path = Path(design["calculator"]["path"])
        changed = json.loads(path.read_text())
    else:
        design, models = fresh_stage_design(w, web, tmp_path, kind)
        changed = design
    for field in ("expected_costs", "reserves"):
        changed[field] = {model: value * 2 for model, value in changed[field].items()}
    if kind == "linked":
        relink_calculator(w, design, changed)
    problems = cr.preflight(design, models)
    assert problems and all(
        "development projection gives" in problem for problem in problems
    ), "expected costs must match the registered development projection"


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("fault", INVALID_SAVED_COSTS)
def test_development_projection_refuses_an_invalid_saved_attempt_cost(
    world, tmp_path, monkeypatch, kind, fault
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(w, web, tmp_path, kind)
    folder = "web" if kind == "web" else "pe3"
    path = next((Path(design["development_runs"]) / models[0] / folder).rglob("*.json"))
    record = json.loads(path.read_text())
    invalidate_saved_cost(record, fault)
    path.write_text(json.dumps(record))
    problems = cr.preflight(design, models)
    assert len(problems) == 1 and "expected-cost projection" in problems[0], (
        "development projection requires every saved attempt cost to be valid"
    )


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_development_projection_requires_the_registered_record_count(
    world, tmp_path, monkeypatch, kind
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(w, web, tmp_path, kind)
    folder = "web" if kind == "web" else "pe3"
    path = next((Path(design["development_runs"]) / models[0] / folder).rglob("*.json"))
    path.unlink()
    problems = cr.preflight(design, models)
    assert (
        len(problems) == 1
        and "development" in problems[0]
        and "expected" in problems[0]
    ), "development projection requires the registered final-record counts"


@pytest.mark.parametrize("kind", ["calculator", "web", "linked"])
@pytest.mark.parametrize("direction", [-1, 1])
def test_development_projection_accepts_its_tolerance_and_refuses_the_next_float(
    world, tmp_path, monkeypatch, kind, direction
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    if kind == "linked":
        design, models = copy.deepcopy(web), cr.WEB_MODELS
        path = Path(design["calculator"]["path"])
        changed = json.loads(path.read_text())
        stage = cr.STAGES["calculator"]
    else:
        design, models = fresh_stage_design(w, web, tmp_path, kind)
        changed, stage = design, cr.STAGES[kind]
    model = stage.models[0]
    projected = cr.registered_expected_costs(Path(changed["development_runs"]), stage)[
        model
    ]
    boundary = projected + direction * 1e-6
    # The greatest representable displacement that stays within the tolerance.
    if abs(boundary - projected) > 1e-6:
        boundary = math.nextafter(boundary, projected)
    outward = math.inf if direction > 0 else -math.inf
    for value, accepted in (
        (boundary, True),
        (math.nextafter(boundary, outward), False),
    ):
        changed["expected_costs"][model] = value
        total = math.fsum(changed["expected_costs"].values())
        share = cr.WEB_CAP if stage.kind == "web" else cr.CALCULATOR_CAP
        changed["caps"] = {
            m: share * c / total for m, c in changed["expected_costs"].items()
        }
        changed["reserves"] = {
            m: 3 * c / cr.HOUSEHOLDS for m, c in changed["expected_costs"].items()
        }
        if kind == "linked":
            relink_calculator(w, design, changed)
        problems = cr.preflight(design, models)
        assert (problems == []) is accepted, (
            "development projection uses the inclusive one-microdollar tolerance"
        )
        if not accepted:
            assert len(problems) == 1 and "development projection gives" in problems[0]


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_development_projection_accepts_the_exact_one_microdollar_tolerance(
    tmp_path, kind
):
    stage = cr.STAGES[kind]
    synthetic_development_tree(tmp_path, kind, {model: 1e-9 for model in stage.models})
    projected = cr.registered_expected_costs(tmp_path, stage)
    model = stage.models[0]
    boundary = projected[model] + 1e-6
    assert boundary - projected[model] == 1e-6
    design = {"development_runs": str(tmp_path), "expected_costs": dict(projected)}
    design["expected_costs"][model] = boundary
    assert cr.projection_problems(design, stage) == [], (
        "development projection accepts exactly its one-microdollar tolerance"
    )
    design["expected_costs"][model] = math.nextafter(boundary, math.inf)
    assert len(cr.projection_problems(design, stage)) == 1, (
        "development projection refuses one float beyond its one-microdollar tolerance"
    )


def test_development_projection_ignores_a_non_directory_unused_arm(tmp_path):
    stage = cr.STAGES["calculator"]
    synthetic_development_tree(
        tmp_path, "calculator", {model: 1.0 for model in stage.models}
    )
    before = cr.registered_expected_costs(tmp_path, stage)
    (tmp_path / stage.models[0] / "abl-unused").write_text("unused")
    raised, after = None, None
    try:
        after = cr.registered_expected_costs(tmp_path, stage)
    except (OSError, ValueError) as error:
        raised = error
    assert raised is None and after == before, (
        "development projection preserves the report's empty non-directory inventories"
    )


def test_web_development_projection_counts_the_other_board_when_one_is_a_file(tmp_path):
    stage = cr.STAGES["web"]
    synthetic_development_tree(tmp_path, "web", {model: 1.0 for model in stage.models})
    before = cr.registered_expected_costs(tmp_path, stage)
    arm = tmp_path / stage.models[0] / "web"
    mctest = arm / "mctest"
    for path in (mctest / "households").iterdir():
        path.rename(arm / "mafree/households" / f"moved-{path.name}")
    (mctest / "households").rmdir()
    mctest.rmdir()
    mctest.write_text("unused")
    raised, after = None, None
    try:
        after = cr.registered_expected_costs(tmp_path, stage)
    except (OSError, ValueError) as error:
        raised = error
    assert raised is None and after == before, (
        "web development projection preserves the report's "
        "empty non-directory inventories"
    )


@pytest.mark.parametrize("linked", [False, True])
def test_web_preflight_spend_declarations_require_nonboolean_numbers(
    world, tmp_path, monkeypatch, linked
):
    w, design = complete_web_design(world, tmp_path, monkeypatch)
    path = Path(design["calculator"]["path"])
    calculator = json.loads(path.read_text())
    target = calculator if linked else design
    original = target["spent_before"]
    for value in (str(original), False):
        target["spent_before"] = value
        if linked:
            relink_calculator(w, design, calculator)
        problems = cr.web_preflight(design)
        assert any("must be a nonboolean number" in problem for problem in problems), (
            "web floor declarations require nonboolean numbers before conversion"
        )


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_development_projection_uses_the_registered_mean_and_arm_arithmetic(
    tmp_path, kind
):
    stage = cr.STAGES[kind]
    expected = {model: 2.0 for model in stage.models}
    synthetic_development_tree(tmp_path, kind, expected)
    model = stage.models[0]
    folder = "web" if kind == "web" else "pe3"
    path = next((tmp_path / model / folder).rglob("*.json"))
    record = json.loads(path.read_text())
    record["totals"]["cost_usd"] += 1.0
    path.write_text(json.dumps(record))
    got = cr.registered_expected_costs(tmp_path, stage)
    increment = (
        cr.HOUSEHOLDS
        / (100 if kind == "web" else 320)
        * (1 if kind == "web" else len(cr.ARMS))
    )
    assert math.isclose(got[model], expected[model] + increment, abs_tol=1e-12), (
        "development projection preserves per-arm means "
        "and registered household multipliers"
    )


def fresh_stage_design(w, web, tmp_path, kind):
    """Keep every unrelated preflight input valid for an isolated budget fault."""
    if kind == "web":
        return copy.deepcopy(web), cr.WEB_MODELS
    design = copy.deepcopy(w.design)
    design["runs"] = str(tmp_path / "fresh-calculator-runs")
    return design, cr.STAGES["calculator"].models


def test_web_spent_before_covers_calculator_declaration_and_all_saved_costs(
    world, tmp_path, monkeypatch
):
    w, design = complete_web_design(world, tmp_path, monkeypatch)
    path = Path(design["calculator"]["path"])
    calculator = json.loads(path.read_text())
    calculator["spent_before"] = 6.0
    relink_calculator(w, design, calculator)
    final = next(Path(design["no_tools"]["runs"]).rglob("households/*.json"))
    record = json.loads(final.read_text())
    record["totals"]["cost_usd"] = 1.0
    final.write_text(json.dumps(record))
    monkeypatch.setattr(cr, "calculator_evidence", lambda _: [88.0])
    for refused in (89.0, 93.99):
        design["spent_before"] = refused
        problems = cr.preflight(design, cr.WEB_MODELS)
        assert len(problems) == 1 and "recorded spend $94.0" in problems[0], (
            "web spent_before must cover the calculator declaration plus its costs"
        )
    design["spent_before"] = 94.0
    assert cr.preflight(design, cr.WEB_MODELS) == [], (
        "web spent_before accepts the complete $94 declared-and-recorded floor"
    )
    calculator["spent_before"] = 0.0
    relink_calculator(w, design, calculator)
    design["spent_before"] = 88.0
    problems = cr.preflight(design, cr.WEB_MODELS)
    assert len(problems) == 2 and "recorded spend $89.0" in problems[1], (
        "web spent_before also covers the complete saved-cost inventory"
    )
    assert "linked calculator spent_before" in problems[0], (
        "the linked calculator declaration independently covers saved no-tools costs"
    )


def test_linked_calculator_spent_before_covers_its_own_no_tools_floor(
    world, tmp_path, monkeypatch
):
    w, design = complete_web_design(world, tmp_path, monkeypatch)
    path = Path(design["calculator"]["path"])
    calculator = json.loads(path.read_text())
    calculator["spent_before"] = 0.0
    relink_calculator(w, design, calculator)
    final = next(Path(design["no_tools"]["runs"]).rglob("households/*.json"))
    record = json.loads(final.read_text())
    record["totals"]["cost_usd"] = 1.0
    final.write_text(json.dumps(record))
    monkeypatch.setattr(cr, "calculator_evidence", lambda _: [88.0])
    design["spent_before"] = 89.0
    problems = cr.preflight(design, cr.WEB_MODELS)
    assert len(problems) == 1 and "linked calculator spent_before" in problems[0], (
        "a linked calculator declaration must cover its own saved no-tools floor"
    )
    for amount, accepted in (
        (1.0 - 1e-6, True),
        (math.nextafter(1.0 - 1e-6, -math.inf), False),
    ):
        calculator["spent_before"] = amount
        relink_calculator(w, design, calculator)
        problems = cr.preflight(design, cr.WEB_MODELS)
        assert (problems == []) is accepted, (
            "the linked calculator floor uses the inclusive one-microdollar tolerance"
        )


@pytest.mark.parametrize("kind", ["calculator", "web", "linked"])
@pytest.mark.parametrize("field", ["expected_costs", "caps", "reserves"])
def test_design_money_containers_have_exactly_the_registered_model_keys(
    world, tmp_path, monkeypatch, kind, field
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(
        w, web, tmp_path, "web" if kind == "linked" else kind
    )
    path = Path(web["calculator"]["path"])
    original = (
        json.loads(path.read_text()) if kind == "linked" else copy.deepcopy(design)
    )
    for fault in (None, [], "invalid", "extra-good", "extra-bad"):
        changed = copy.deepcopy(original)
        if isinstance(fault, str) and fault.startswith("extra-"):
            changed[field]["unused"] = 1.0 if fault == "extra-good" else "bad"
        else:
            changed[field] = fault
        if kind == "linked":
            relink_calculator(w, design, changed)
        else:
            design = changed
        problems = cr.preflight(design, models)
        prefix = "linked calculator: " if kind == "linked" else ""
        assert problems == [
            prefix + f"{field} must be an object with exactly the registered model keys"
        ], "money containers must be objects with exactly the registered model keys"


@pytest.mark.parametrize("kind", ["calculator", "web", "linked"])
@pytest.mark.parametrize("field", ["expected_costs", "caps", "reserves"])
def test_design_money_values_are_numbers_before_conversion(
    world, tmp_path, monkeypatch, kind, field
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(
        w, web, tmp_path, "web" if kind == "linked" else kind
    )
    path = Path(web["calculator"]["path"])
    original = (
        json.loads(path.read_text()) if kind == "linked" else copy.deepcopy(design)
    )
    model = cr.STAGES["calculator" if kind == "linked" else kind].models[0]
    for value in (str(original[field][model]), True):
        changed = copy.deepcopy(original)
        changed[field][model] = value
        if kind == "linked":
            relink_calculator(w, design, changed)
        else:
            design = changed
        problems = cr.preflight(design, models)
        assert (
            len(problems) == 1
            and (
                "finite and positive"
                if field == "expected_costs"
                else "finite allocation"
            )
            in problems[0]
        ), "money values must be nonboolean numbers before conversion"


@pytest.mark.parametrize("kind", ["calculator", "web", "linked"])
@pytest.mark.parametrize("field", ["overall_cap", "spent_before"])
def test_design_money_scalars_refuse_malformed_values_without_raising(
    world, tmp_path, monkeypatch, kind, field
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(
        w, web, tmp_path, "web" if kind == "linked" else kind
    )
    path = Path(web["calculator"]["path"])
    original = (
        json.loads(path.read_text()) if kind == "linked" else copy.deepcopy(design)
    )
    for value in (10**400, str(original[field]), None, True, math.nan):
        changed = copy.deepcopy(original)
        changed[field] = value
        if kind == "linked":
            relink_calculator(w, design, changed)
        else:
            design = changed
        raised, problems = None, []
        try:
            problems = cr.preflight(design, models)
            if kind == "web":
                assert cr.web_preflight(design)
        except (TypeError, ValueError, OverflowError, AttributeError) as error:
            raised = error
        assert raised is None and problems, (
            "malformed monetary scalars must produce recorded refusals without raising"
        )


@pytest.mark.parametrize("field", ["overall_cap", "spent_before"])
def test_stage_money_scalars_require_nonboolean_numbers(field):
    for value in ("1", True, False):
        design = {"overall_cap": 150.0, "spent_before": 1.0}
        design[field] = value
        assert cr.stage_start_problems(design, cr.DECEMBER_FROM - 1.0), (
            "stage monetary scalars require nonboolean numbers before conversion"
        )


def test_stage_money_scalars_are_finite_and_prior_spend_is_nonnegative():
    for field, value in (
        ("overall_cap", math.inf),
        ("overall_cap", math.nan),
        ("spent_before", math.inf),
        ("spent_before", math.nan),
        ("spent_before", -0.01),
    ):
        design = {"overall_cap": 150.0, "spent_before": 1.0}
        design[field] = value
        assert cr.stage_start_problems(design, cr.DECEMBER_FROM - 1.0), (
            "stage money must be finite and prior spend must be nonnegative"
        )


@pytest.mark.parametrize("check", ["preflight", "web_preflight"])
def test_malformed_design_objects_become_recorded_problems(check):
    for design in (None, [], "invalid", True):
        raised, problems = None, []
        try:
            problems = (
                cr.preflight(design, cr.WEB_MODELS)
                if check == "preflight"
                else cr.web_preflight(design)
            )
        except (TypeError, ValueError, OverflowError, AttributeError) as error:
            raised = error
        assert raised is None and len(problems) == 1 and "malformed" in problems[0], (
            "malformed design objects must become recorded problems without raising"
        )


def test_malformed_design_paths_become_recorded_problems(world, tmp_path):
    w = world(models=(cr.CHEAP[0],))
    design = complete_preflight_design(w, tmp_path)
    design["preregistration"] = None
    raised, problems = None, []
    try:
        problems = cr.preflight(design, (cr.CHEAP[0],))
    except (TypeError, ValueError, OverflowError, AttributeError) as error:
        raised = error
    assert raised is None and len(problems) == 1 and "malformed" in problems[0], (
        "malformed design paths must become recorded problems without raising"
    )


def test_calculator_preflight_requires_the_registered_150_dollar_cap(
    world, tmp_path, monkeypatch
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(w, web, tmp_path, "calculator")
    assert cr.preflight(design, models) == []
    for cap in (149.99, 150.01, 270.0):
        design["overall_cap"] = cap
        assert cr.preflight(design, models) == [
            "the calculator design's overall_cap must be 150"
        ], "calculator preflight fixes the whole-run cap at $150"


def test_linked_calculator_design_requires_the_registered_150_dollar_cap(
    world, tmp_path, monkeypatch
):
    w, design = complete_web_design(world, tmp_path, monkeypatch)
    path = Path(design["calculator"]["path"])
    calculator = json.loads(path.read_text())
    calculator["overall_cap"] = 270.0
    relink_calculator(w, design, calculator)
    assert cr.preflight(design, cr.WEB_MODELS) == [
        "the linked calculator design's overall_cap must be 150"
    ], "the web preflight also fixes its linked calculator cap at $150"


def test_linked_calculator_design_refuses_a_start_at_its_175_dollar_ceiling(
    world, tmp_path, monkeypatch
):
    w, design = complete_web_design(world, tmp_path, monkeypatch)
    preflight_clock(monkeypatch, cr.DECEMBER_FROM - 1.0)
    path = Path(design["calculator"]["path"])
    calculator = json.loads(path.read_text())
    design["spent_before"] = 200.0
    for spent, refused in ((174.99, False), (175.0, True), (175.01, True)):
        calculator["spent_before"] = spent
        relink_calculator(w, design, calculator)
        assert cr.preflight(design, cr.WEB_MODELS) == (
            [
                "linked calculator: spent_before must be finite "
                "and below the stage ceiling"
            ]
            if refused
            else []
        ), "a linked calculator design must have started below its $175 ceiling"


@pytest.mark.parametrize("field", ["expected_costs", "caps", "reserves"])
def test_linked_calculator_design_requires_registered_allocations(
    world, tmp_path, monkeypatch, field
):
    w, design = complete_web_design(world, tmp_path, monkeypatch)
    path = Path(design["calculator"]["path"])
    calculator = json.loads(path.read_text())
    model = cr.CHEAP[0]
    calculator[field][model] = (
        0.0 if field == "expected_costs" else calculator[field][model] + 0.1
    )
    relink_calculator(w, design, calculator)
    problems = cr.preflight(design, cr.WEB_MODELS)
    assert len(problems) == 1 and problems[0].startswith("linked calculator: "), (
        "a linked calculator design must use its registered allocations"
    )


@pytest.mark.parametrize("kind,ceiling", [("calculator", 175.0), ("web", 295.0)])
def test_stage_preflight_refuses_start_at_or_above_the_ceiling(
    world, tmp_path, monkeypatch, kind, ceiling
):
    """Before 2026-12-01 the November ceiling binds (test 13's first half)."""
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    preflight_clock(monkeypatch, cr.DECEMBER_FROM - 1.0)
    design, models = fresh_stage_design(w, web, tmp_path, kind)
    design["spent_before"] = ceiling - 0.01
    assert cr.preflight(design, models) == [], "a start below the ceiling is accepted"
    for amount in (ceiling, ceiling + 0.01):
        design["spent_before"] = amount
        assert cr.preflight(design, models) == [
            "spent_before must be finite and below the stage ceiling"
        ], "the stage preflight refuses a start at or above its ceiling"


@pytest.mark.parametrize("ceiling", [175.0, 295.0])
def test_ceiling_is_exhausted_at_construction_at_or_above_its_limit(ceiling):
    below = cr.Ceiling(ceiling, ceiling - 0.01)
    assert not below.exhausted() and below.crossed_at is None
    for amount in (ceiling, ceiling + 0.01):
        spent = cr.Ceiling(ceiling, amount)
        assert spent.exhausted() and spent.crossed_at is not None, (
            "a ceiling reached before construction is already exhausted"
        )


# ---------------------------------------------------------------- dated caps (d2884)

DATED_CAPS_RULE = "the caps step with Argon's price at 2026-12-01 rule"
DECEMBER_FIGURES_RULE = "the December block is checked by rule rule"
DECEMBER_GUARD_RULE = "the December block's figures are finite nonboolean numbers rule"
DECEMBER_NONNEGATIVE_RULE = "the December caps and reserves are nonnegative rule"
DATED_ADMISSION_RULE = "admission uses the cap and reserve in force at its time rule"
DATED_CEILING_RULE = "the ceiling is the overall cap in force plus $25 rule"
DATED_START_RULE = "the start check uses the ceiling in force at the preflight rule"
# The synthetic projection: every calculator model expects $1, so D is
# 145 / 6 = $24.1666..., whose fraction of a cent rounds up to $24.17.
SYNTHETIC_D = 145.0 / 6


def preflight_clock(monkeypatch, at):
    """Fix the runner's clock at `at` for a preflight: no result then depends
    on the date the test runs."""
    monkeypatch.setattr(cr, "clock", lambda: at)


def test_the_caps_step_at_argons_price_step_and_december_rates_double():
    """The dated caps use the treatment's step instant, and Argon's December
    expected cost doubles its November projection because each of the three
    December rates is exactly twice November's."""
    from policybench import config

    assert cr.DECEMBER_FROM == config.GEMINI_4_ARGON_DECEMBER_FROM == 1796083200.0, (
        DATED_CAPS_RULE
    )
    november = config.PRICE_OVERRIDES_PER_1M[cr.ARGON]
    ((step, december),) = config.DATED_PRICE_OVERRIDES_PER_1M[cr.ARGON]
    assert step == cr.DECEMBER_FROM and set(december) == set(november), DATED_CAPS_RULE
    for rate, value in november.items():
        assert december[rate] == 2 * value, f"{DATED_CAPS_RULE}: {rate} doubles"


def test_the_december_block_checks_at_the_rules_unrounded_figures(
    world, tmp_path, monkeypatch
):
    """Test 9: the rule's unrounded figures pass, with the five other
    calculator caps and reserves November's, and a December overall cap that a
    cent-rounded D would give is refused in both designs."""
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(w, web, tmp_path, "calculator")
    block = design["december"]
    assert cr.preflight(design, models) == [], DECEMBER_FIGURES_RULE
    assert block["overall_cap"] == pytest.approx(150.0 + SYNTHETIC_D, abs=1e-12)
    assert block["caps"][cr.ARGON] == pytest.approx(2 * 145.0 / 6, abs=1e-12)
    assert block["reserves"][cr.ARGON] == pytest.approx(2 * 3.0 / cr.HOUSEHOLDS)
    for model in models:
        if model != cr.ARGON:
            assert block["caps"][model] == pytest.approx(design["caps"][model])
            assert block["reserves"][model] == pytest.approx(design["reserves"][model])
    rounded = round(SYNTHETIC_D, 2)
    assert rounded == 24.17 and rounded - SYNTHETIC_D > 0.003
    design["december"] = dict(block, overall_cap=150.0 + rounded)
    problems = cr.preflight(design, models)
    assert len(problems) == 1 and "the December overall_cap" in problems[0], (
        f"{DECEMBER_FIGURES_RULE}: a cent-rounded D is refused: {problems}"
    )
    web = copy.deepcopy(web)
    web["december"] = dict(web["december"], overall_cap=270.0 + rounded)
    problems = cr.preflight(web, cr.WEB_MODELS)
    assert len(problems) == 1 and "the December overall_cap" in problems[0], (
        f"{DECEMBER_FIGURES_RULE}: the web design's rounded D is refused: {problems}"
    )


@pytest.mark.parametrize(
    "kind,change,needle",
    [
        ("calculator", "absent", "the design has no december block"),
        ("calculator", "argon cap", "December cap"),
        ("calculator", "argon reserve", "December reserve"),
        ("calculator", "argon expected cost", "December expected cost"),
        ("web", "absent", "the design has no december block"),
        ("web", "flat run cap", "the December overall_cap"),
        ("web", "another D", "the December overall_cap"),
        ("linked", "argon cap", "linked calculator: gemini-4-argon: December cap"),
    ],
)
def test_the_december_block_refuses_figures_off_their_rule(
    world, tmp_path, monkeypatch, kind, change, needle
):
    """Test 10: no block, a December Argon cap more than $0.005 off, a reserve
    more than $0.0005 off, a flat December run cap ($270 plus D cut to the
    whole dollar, $294.00 at the synthetic D), and a web December cap that
    isn't $270 plus its linked design's D are refused. The preflight runs
    before midnight, so the start check reads no December figure."""
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    preflight_clock(monkeypatch, cr.DECEMBER_FROM - 1.0)
    design, models = fresh_stage_design(
        w, web, tmp_path, "web" if kind == "linked" else kind
    )
    target = (
        json.loads(Path(web["calculator"]["path"]).read_text())
        if kind == "linked"
        else design
    )
    block = target["december"]
    if change == "absent":
        del target["december"]
    elif change == "argon cap":
        block["caps"][cr.ARGON] += 0.0051
    elif change == "argon reserve":
        block["reserves"][cr.ARGON] += 0.00051
    elif change == "argon expected cost":
        block["argon_expected_cost"] += 0.0001
    elif change == "flat run cap":
        block["overall_cap"] = 270.0 + math.floor(SYNTHETIC_D)
        assert block["overall_cap"] == 294.0
    else:
        block["overall_cap"] = 270.0 + SYNTHETIC_D + 0.01
    if kind == "linked":
        relink_calculator(w, design, target)
    problems = cr.preflight(design, models)
    assert len(problems) == 1 and needle in problems[0], (
        f"{DECEMBER_FIGURES_RULE}: {kind} {change} gave {problems}"
    )


@pytest.mark.parametrize(
    "kind,where",
    [
        ("calculator", "from"),
        ("calculator", "overall_cap"),
        ("calculator", "argon_expected_cost"),
        ("calculator", "caps"),
        ("calculator", "reserves"),
        # The web design carries no Argon figure.
        ("web", "from"),
        ("web", "overall_cap"),
        ("web", "caps"),
        ("web", "reserves"),
    ],
)
def test_the_december_blocks_figures_are_finite_nonboolean_numbers(
    world, tmp_path, monkeypatch, kind, where
):
    """Item 5's guard for the December block, before any spend: NaN, an
    infinity, an integer too large for a float, a bool, a string and null are
    each refused in its own words."""
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(w, web, tmp_path, kind)
    for value in (math.nan, math.inf, -math.inf, 10**400, True, "1", None):
        changed = copy.deepcopy(design)
        block = changed["december"]
        if where in ("caps", "reserves"):
            block[where][models[0]] = value
        else:
            block[where] = value
        problems = cr.preflight(changed, models)
        guard = "the december block's figures must be finite"
        assert any(p.startswith(guard) for p in problems), (
            f"{DECEMBER_GUARD_RULE}: {kind} {where} {value!r} gave {problems}"
        )


@pytest.mark.parametrize("kind", ["calculator", "web", "linked"])
@pytest.mark.parametrize("field", ["caps", "reserves"])
def test_the_december_blocks_caps_and_reserves_are_nonnegative(
    world, tmp_path, monkeypatch, kind, field
):
    """As allocation_problems requires of the November figures: a negative
    December cap or reserve is refused in its own words, before the rule
    compares it, and a signed zero isn't negative."""
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    preflight_clock(monkeypatch, cr.DECEMBER_FROM - 1.0)
    design, models = fresh_stage_design(
        w, web, tmp_path, "web" if kind == "linked" else kind
    )
    path = Path(web["calculator"]["path"])
    target = json.loads(path.read_text()) if kind == "linked" else design
    model = cr.STAGES["calculator" if kind == "linked" else kind].models[0]
    prefix = "linked calculator: " if kind == "linked" else ""
    for value, negative in ((-0.0001, True), (-0.0, False)):
        target["december"][field][model] = value
        if kind == "linked":
            relink_calculator(w, design, target)
        problems = cr.preflight(design, models)
        refusal = prefix + f"{model}: december {field} needs a nonnegative allocation"
        if negative:
            assert problems == [refusal], (
                f"{DECEMBER_NONNEGATIVE_RULE}: {kind} {field} gave {problems}"
            )
        else:
            assert problems and "nonnegative" not in " ".join(problems), (
                f"{DECEMBER_NONNEGATIVE_RULE}: a signed zero gave {problems}"
            )


def dated_admission_world(world, november, december):
    """One Argon world whose November and December (cap, reserve) differ."""
    model = cr.ARGON
    w = world(
        models=(model,),
        caps={model: november[0]},
        reserve=november[1],
        december={
            "from": cr.DECEMBER_FROM,
            "caps": {model: december[0]},
            "reserves": {model: december[1]},
            "overall_cap": 100.0,
        },
    )
    return w, w.run.lanes[model]


def admit_at(monkeypatch, lanes, sid, at):
    monkeypatch.setattr(time, "time", lambda: at)
    monkeypatch.setattr(cr, "_clock_last", 0.0)
    return lanes.admit(sid, 1)


def test_an_admission_uses_the_cap_and_reserve_in_force_at_its_time(world, monkeypatch):
    """Test 11: an admission at 1796083199.0 uses the November cap and reserve,
    and one at 1796083200.0 the December ones. December's cap admits a second
    household that November's would refuse (2 x $0.60 > $1), and December's
    reserve refuses a third that November's would admit (3 x $1.20 > $3 and
    3 x $0.60 <= $3)."""
    w, lanes = dated_admission_world(world, (1.0, 0.6), (3.0, 1.2))
    first, second, third = w.draw_order[0], w.draw_order[2], w.draw_order[4]
    assert admit_at(monkeypatch, lanes, first, cr.DECEMBER_FROM - 1.0) is True
    assert admit_at(monkeypatch, lanes, second, cr.DECEMBER_FROM) is True, (
        f"{DATED_ADMISSION_RULE}: two households under way fit December's cap"
    )
    assert admit_at(monkeypatch, lanes, third, cr.DECEMBER_FROM + 1.0) is False, (
        f"{DATED_ADMISSION_RULE}: three December reserves pass December's cap"
    )
    rows = w.lines(cr.ARGON, "admission-log.jsonl")
    got = [(x["time"], x["cap"], x["reserve"], x["decision"]) for x in rows]
    assert got == [
        (cr.DECEMBER_FROM - 1.0, 1.0, 0.6, "admit"),
        (cr.DECEMBER_FROM, 3.0, 1.2, "admit"),
        (cr.DECEMBER_FROM + 1.0, 3.0, 1.2, "refuse"),
    ], f"{DATED_ADMISSION_RULE}: {got}"


def test_a_refusal_before_midnight_stays_a_refusal_after_it(world, monkeypatch):
    """Test 11's last case: a refusal logged at 23:59:59Z stands after
    midnight, though December's cap would admit."""
    w, lanes = dated_admission_world(world, (0.5, 0.6), (3.0, 1.2))
    before = cr.DECEMBER_FROM - 1.0
    assert admit_at(monkeypatch, lanes, w.draw_order[0], before) is False
    assert admit_at(monkeypatch, lanes, w.draw_order[2], cr.DECEMBER_FROM) is False, (
        f"{DATED_ADMISSION_RULE}: one refusal refuses every later decision"
    )
    rows = w.lines(cr.ARGON, "admission-log.jsonl")
    assert [(x["cap"], x["decision"]) for x in rows] == [
        (0.5, "refuse"),
        (3.0, "refuse"),
    ], f"{DATED_ADMISSION_RULE}: {rows}"


def test_the_ceiling_is_the_overall_cap_in_force_plus_its_margin(monkeypatch):
    """Test 12, on the calculator stage's synthetic figures: the November
    ceiling is $175 and December's $150 + D + $25 = $199.1666...; each
    December probe lies above the unrounded ceiling and below the
    cent-rounded $199.17."""
    november, december = 175.0, 150.0 + SYNTHETIC_D + 25.0
    cases = [
        # (spent before, amount, time, crossed)
        (170.0, 5.0, cr.DECEMBER_FROM - 1.0, True),  # the November ceiling at 23:59:59Z
        (170.0, 15.0, cr.DECEMBER_FROM + 1.0, False),  # between the two after midnight
        (170.0, 29.168, cr.DECEMBER_FROM + 1.0, True),  # a hair above December's
        (199.0, 0.166, cr.DECEMBER_FROM + 1.0, False),  # just under December's
    ]
    assert december < 199.168 < 199.17 and 199.166 < december
    for spent, amount, at, crossed in cases:
        monkeypatch.setattr(time, "time", lambda at=at: at)
        monkeypatch.setattr(cr, "_clock_last", 0.0)
        ceiling = cr.Ceiling(november, spent, december)
        assert ceiling.crossed_at is None
        ceiling.add(amount)
        assert (ceiling.crossed_at is not None) is crossed, (
            f"{DATED_CEILING_RULE}: ${spent + amount} at {at} gave {ceiling.crossed_at}"
        )
        assert ceiling.exhausted() is crossed
    monkeypatch.setattr(time, "time", lambda: cr.DECEMBER_FROM - 1.0)
    monkeypatch.setattr(cr, "_clock_last", 0.0)
    assert cr.Ceiling(november, 180.0, december).crossed_at is not None, (
        f"{DATED_CEILING_RULE}: $180 before midnight is past November's ceiling"
    )


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_the_run_ceiling_takes_the_designs_december_overall_cap(world, kind):
    """Run.__init__ builds the ceiling from both overall caps. It does so in
    either stage, so a web stage that runs into December stops at December's
    ceiling."""
    november = {"calculator": 150.0, "web": 270.0}[kind]
    models = {"calculator": cr.CHEAP + cr.FRONTIER, "web": cr.WEB_MODELS}[kind]
    w = world(
        kind=kind,
        overall_cap=november,
        december={
            "from": cr.DECEMBER_FROM,
            "caps": {m: 10.0 for m in models},
            "reserves": {m: 7 * 3 * COST for m in models},
            "overall_cap": november + SYNTHETIC_D,
        },
    )
    ceiling = w.run.ceiling
    expected = {"calculator": 175.0, "web": 295.0}[kind]
    before = ceiling.ceiling_at(cr.DECEMBER_FROM - 1.0)
    assert before == expected, (
        f"{DATED_CEILING_RULE}: the {kind} ceiling before midnight is {before}"
    )
    after = ceiling.ceiling_at(cr.DECEMBER_FROM)
    assert after == expected + SYNTHETIC_D, (
        f"{DATED_CEILING_RULE}: the {kind} ceiling from midnight is {after}"
    )


def test_the_start_check_uses_the_ceiling_in_force_at_the_preflight(
    world, tmp_path, monkeypatch
):
    """Test 13: a web design whose spent_before equals the November web
    ceiling is refused before midnight; after it, an amount just under the
    unrounded December ceiling ($270 + D + $25 = $319.1666...) is accepted and
    one just over it, below the cent-rounded $319.17, is refused."""
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(w, web, tmp_path, "web")
    refusal = ["spent_before must be finite and below the stage ceiling"]
    for at, spent, refused in (
        (cr.DECEMBER_FROM - 1.0, 295.0, True),
        (cr.DECEMBER_FROM - 1.0, 294.99, False),
        (cr.DECEMBER_FROM, 295.0, False),
        (cr.DECEMBER_FROM, 319.166, False),
        (cr.DECEMBER_FROM, 319.168, True),
    ):
        preflight_clock(monkeypatch, at)
        design["spent_before"] = spent
        assert cr.preflight(design, models) == (refused and refusal or []), (
            f"{DATED_START_RULE}: ${spent} at {at}"
        )
    assert 319.166 < 270.0 + SYNTHETIC_D + 25.0 < 319.168 < 319.17


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("cost", [None, 0.0, -1.0, math.inf, math.nan, True])
def test_stage_allocation_requires_each_expected_cost_to_be_finite_and_positive(
    world, tmp_path, monkeypatch, kind, cost
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(w, web, tmp_path, kind)
    model = models[0]
    if cost is None:
        del design["expected_costs"][model]
    else:
        design["expected_costs"][model] = cost
        if isinstance(cost, float) and math.isfinite(cost):
            total = sum(design["expected_costs"].values())
            stage_cap = 120.0 if kind == "web" else 145.0
            design["caps"] = {
                m: stage_cap * value / total
                for m, value in design["expected_costs"].items()
            }
            design["reserves"] = {
                m: 3 * value / cr.HOUSEHOLDS
                for m, value in design["expected_costs"].items()
            }
    assert cr.preflight(design, models) == [
        "expected_costs must be an object with exactly the registered model keys"
        if cost is None
        else f"{model}: expected_costs must be finite and positive"
    ], "each stage model needs a finite positive expected cost"


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_stage_allocation_requires_caps_to_follow_the_proportional_split(
    world, tmp_path, monkeypatch, kind
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(w, web, tmp_path, kind)
    model = models[0]
    design["caps"][model] += 0.01
    problems = cr.preflight(design, models)
    assert len(problems) == 1 and "and the split gives" in problems[0], (
        "each stage cap must follow its registered proportional split"
    )


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_stage_allocation_requires_three_times_expected_cost_reserves(
    world, tmp_path, monkeypatch, kind
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(w, web, tmp_path, kind)
    model = models[0]
    design["reserves"][model] += 0.001
    problems = cr.preflight(design, models)
    assert len(problems) == 1 and "and the rule gives" in problems[0], (
        "each stage reserve is three times its expected cost over 120 households"
    )


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_stage_allocation_accepts_the_reports_cap_and_reserve_tolerances(
    world, tmp_path, monkeypatch, kind
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(w, web, tmp_path, kind)
    design["caps"][models[0]] += 0.0049
    design["reserves"][models[0]] += 0.00049
    assert cr.preflight(design, models) == [], (
        "stage allocation checks use the report's $0.005/$0.0005 tolerances"
    )


def allocation_guard_design(kind, *, target_cost=1.0):
    stage = cr.STAGES[kind]
    expected = {model: 1.0 for model in stage.models}
    expected[stage.models[0]] = target_cost
    return allocated_design(stage, expected)


def allocated_design(stage, expected):
    total = math.fsum(expected.values())
    share = cr.WEB_CAP if stage.kind == "web" else cr.CALCULATOR_CAP
    return {
        "kind": stage.kind,
        "expected_costs": expected,
        "caps": {model: share * cost / total for model, cost in expected.items()},
        "reserves": {
            model: 3 * cost / cr.HOUSEHOLDS for model, cost in expected.items()
        },
    }


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("field", ["caps", "reserves"])
@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf, True, False])
def test_each_stage_allocation_is_finite_and_nonboolean_alone(kind, field, value):
    stage = cr.STAGES[kind]
    model = stage.models[0]
    design = allocation_guard_design(kind)
    if value is True:
        if field == "caps":
            share = cr.WEB_CAP if kind == "web" else cr.CALCULATOR_CAP
            expected = {m: (share - 1) / (len(stage.models) - 1) for m in stage.models}
            expected[model] = 1.0
            design = allocated_design(stage, expected)
        else:
            design = allocation_guard_design(kind, target_cost=cr.HOUSEHOLDS / 3)
    elif value is False:
        design = allocation_guard_design(kind, target_cost=1e-12)
    assert cr.allocation_problems(design, stage) == []
    if isinstance(value, bool):
        tolerance = 0.005 if field == "caps" else 0.0005
        assert abs(float(value) - design[field][model]) <= tolerance
    design[field][model] = value
    assert cr.allocation_problems(design, stage) == [
        f"{model}: {field} needs a finite allocation"
    ], "each allocation must be finite and nonboolean even when its formula agrees"


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("field", ["caps", "reserves"])
@pytest.mark.parametrize("side", [-1, 1])
def test_each_stage_allocation_accepts_exact_tolerance_and_refuses_next_float(
    kind, field, side
):
    stage = cr.STAGES[kind]
    model = stage.models[0]
    tolerance = 0.005 if field == "caps" else 0.0005
    allocation = 2 * tolerance if side < 0 else tolerance
    if field == "caps":
        share = 120 if kind == "web" else 145
        expected = {
            m: (share - allocation) / (len(stage.models) - 1) for m in stage.models
        }
        expected[model] = allocation
        design = allocated_design(stage, expected)
    else:
        design = allocation_guard_design(
            kind, target_cost=allocation * cr.HOUSEHOLDS / 3
        )
    want = design[field][model]
    assert want == allocation
    boundary = want + side * tolerance
    assert abs(boundary - want) == tolerance
    design[field][model] = boundary
    assert cr.allocation_problems(design, stage) == [], (
        "allocation formulas include their exact tolerance on both sides"
    )
    design[field][model] = math.nextafter(boundary, math.inf if side > 0 else -math.inf)
    problems = cr.allocation_problems(design, stage)
    assert len(problems) == 1 and f"{model}: " in problems[0], (
        "allocation formulas refuse one representable step beyond either tolerance"
    )


def test_web_declared_calculator_floor_uses_one_flat_fsum(world, tmp_path, monkeypatch):
    _, design = complete_web_design(world, tmp_path, monkeypatch)
    monkeypatch.setattr(cr, "CEILING_MARGIN", 1e17)
    costs, declared_prior = [1e16, 1.0], 1.0
    calculator = json.loads(Path(design["calculator"]["path"]).read_text())
    assert calculator["spent_before"] == declared_prior
    assert declared_prior + math.fsum(costs) == 1e16
    assert math.fsum([declared_prior, *costs]) == 1e16 + 2
    monkeypatch.setattr(cr, "calculator_evidence", lambda _: costs)
    design["spent_before"] = 1e16
    problems = cr.preflight(design, cr.WEB_MODELS)
    assert len(problems) == 1 and "recorded spend" in problems[0], (
        "the calculator declaration and all calculator costs require one flat fsum"
    )
    design["spent_before"] = math.fsum([declared_prior, *costs])
    assert cr.preflight(design, cr.WEB_MODELS) == []


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_stage_allocation_refuses_an_overflowing_expected_cost_total(kind):
    stage = cr.STAGES[kind]
    design = {
        "kind": kind,
        "expected_costs": {model: 1e308 for model in stage.models},
        "caps": {model: 20.0 for model in stage.models},
        "reserves": {model: 0.1 for model in stage.models},
    }
    assert cr.allocation_problems(design, stage) == [
        "the expected costs do not sum to a finite positive amount"
    ], "each stage allocation must refuse an overflowing expected-cost total"


def test_web_gemini_preflight_refuses_the_wrong_litellm_alone_before_writes(
    world, tmp_path, monkeypatch, capsys
):
    _, design = complete_web_design(world, tmp_path, monkeypatch)
    real_version = cr.importlib.metadata.version
    monkeypatch.setattr(
        cr.importlib.metadata,
        "version",
        lambda name: "9.9.9" if name == "litellm" else real_version(name),
    )
    problem = (
        "litellm 9.9.9 is installed; the Gemini search patch was "
        f"checked against {pilot.GEMINI_SEARCH_PATCH_LITELLM} only"
    )
    assert cr.preflight(design, cr.WEB_MODELS) == [problem], (
        "an otherwise valid Gemini web design must have only the litellm refusal"
    )
    path = tmp_path / "web-design.json"
    path.write_text(json.dumps(design))
    monkeypatch.setattr(pilot, "_require_engine", lambda board: None)
    assert cr.main(["run", str(path)]) == 1
    assert f"The run cannot start:\n- {problem}" in capsys.readouterr().out
    assert not Path(design["runs"]).exists(), (
        "the litellm refusal must precede every web startup write"
    )


def test_calculator_gemini_preflight_has_no_web_litellm_version_check(
    world, tmp_path, monkeypatch
):
    w, _ = complete_web_design(world, tmp_path, monkeypatch)
    calculator = {**w.design, "runs": str(tmp_path / "fresh-calculator-runs")}
    real_version = cr.importlib.metadata.version
    monkeypatch.setattr(
        cr.importlib.metadata,
        "version",
        lambda name: "9.9.9" if name == "litellm" else real_version(name),
    )
    assert cr.preflight(calculator, ("gemini-3.5-flash-lite",)) == [], (
        "a calculator design has no web patch check; the import-route check, "
        "stubbed here, pins LiteLLM for every launch"
    )


def rewritten_chain(path, rows, seed):
    """Write synthetic evidence while preserving every intended chain link."""
    texts, heads = [], [seed]
    for row in rows:
        text = json.dumps({**row, "prev": heads[-1]})
        texts.append(text)
        heads.append(cr.line_sha(text))
    path.write_text("\n".join(texts) + "\n")
    return texts, heads


def rewrite_calculator_anchors(w, anchors):
    """Keep pushes and snapshots bound when a test changes an anchor's data."""
    path = w.runs() / "anchors.jsonl"
    old_heads = [cr.line_sha(line) for line in path.read_text().splitlines()]
    texts, heads = rewritten_chain(
        path, anchors, cr.chain_seed(w.design["frozen_sha256"], "", path.name)
    )
    positions = {head: i for i, head in enumerate(old_heads)}
    pushes = w.runs() / "anchor-pushes.jsonl"
    rows = [json.loads(line) for line in pushes.read_text().splitlines()]
    for row in rows:
        position = positions[row["anchor"]]
        row["anchor"] = heads[position + 1]
        snapshot = w.runs() / f"anchors.{row['anchor']}.push-snapshot.jsonl"
        snapshot.write_text("\n".join(texts[: position + 1]) + "\n")
    pushes.write_text("\n".join(json.dumps(row) for row in rows) + "\n")


def relink_calculator(w, design, changed):
    """Write an edited linked calculator design as the design its stage ran.

    Each calculator manifest records the sha256 of the design bytes its stage
    ran, and the web link pins the linked design's bytes. Tests of another
    linked rule rebind the manifests, and the anchors that cover them, to the
    edited bytes. test_web_preflight_binds_each_linked_calculator_manifest
    checks the binding rule alone.
    """
    assert Path(changed["runs"]) == w.runs(), "the linked design names this stage"
    data = json.dumps(changed).encode("utf-8")
    Path(design["calculator"]["path"]).write_bytes(data)
    design["calculator"]["sha256"] = cr.sha256_bytes(data)
    anchors = [
        json.loads(line)
        for line in (w.runs() / "anchors.jsonl").read_text().splitlines()
    ]
    for model in cr.STAGES["calculator"].models:
        for manifest in sorted((w.runs() / model).glob("manifest-*.json")):
            old = cr.sha256_file(manifest)
            value = json.loads(manifest.read_text())
            value["design_sha256"] = design["calculator"]["sha256"]
            manifest.write_text(json.dumps(value, indent=2))
            new = cr.sha256_file(manifest)
            for anchor in anchors:
                if anchor["models"][model].get("manifest") == old:
                    anchor["models"][model]["manifest"] = new
    rewrite_calculator_anchors(w, anchors)


def rewrite_calculator_log(w, model, name, rows):
    """Update a changed log's anchor prefixes and final pushed snapshot too."""
    path = w.runs() / model / name
    _, heads = rewritten_chain(
        path, rows, cr.chain_seed(w.design["frozen_sha256"], model, name)
    )
    anchors = [
        json.loads(line)
        for line in (w.runs() / "anchors.jsonl").read_text().splitlines()
    ]
    for i, anchor in enumerate(anchors):
        count = (
            len(rows)
            if i == len(anchors) - 1
            else min(anchor["models"][model][name]["lines"], len(rows))
        )
        anchor["models"][model][name] = {"lines": count, "sha256": heads[count]}
    rewrite_calculator_anchors(w, anchors)


def rewrite_calculator_record(w, model, label, sid, value, *, archive=None):
    """Keep a deliberately malformed payload's surrounding hashes valid."""
    folder = w.folder(model, label)
    path = folder / (
        f"{sid}.json" if archive is None else f"attempts/{sid}-{archive}.json"
    )
    if isinstance(value, bytes):
        path.write_bytes(value)
    else:
        path.write_text(json.dumps(value))
    rows = w.lines(model)
    number = archive or max(
        row["attempt"]
        for row in rows
        if row.get("household") == sid and row.get("arm") == label
    )
    for row in rows:
        if (row.get("household"), row.get("arm"), row.get("attempt")) == (
            sid,
            label,
            number,
        ):
            row["sha256"] = cr.sha256_file(path)
    if archive is not None:
        final_path = folder / f"{sid}.json"
        final = json.loads(final_path.read_text())
        final["attempts"][archive - 1]["sha256"] = cr.sha256_file(path)
        final_path.write_text(json.dumps(final))
        for row in rows:
            if (row.get("household"), row.get("arm"), row.get("attempt")) == (
                sid,
                label,
                len(final["attempts"]) + 1,
            ):
                row["sha256"] = cr.sha256_file(final_path)
    rewrite_calculator_log(w, model, "run-log.jsonl", rows)


@pytest.mark.parametrize("fault", ["missing", "wrong", "unreadable", "kind"])
def test_web_preflight_refuses_each_calculator_design_link_fault_alone(
    world, tmp_path, monkeypatch, fault
):
    _, design = complete_web_design(world, tmp_path, monkeypatch)
    if fault == "missing":
        del design["calculator"]
    elif fault == "wrong":
        design["calculator"]["sha256"] = "0" * 64
    elif fault == "unreadable":
        design["calculator"]["path"] += ".missing"
    else:
        path = Path(design["calculator"]["path"])
        prior = json.loads(path.read_text())
        prior["kind"] = "web"
        path.write_text(json.dumps(prior))
        design["calculator"]["sha256"] = cr.sha256_file(path)
    problems = cr.web_preflight(design)
    assert len(problems) == 1 and "calculator design" in problems[0]


def test_web_preflight_binds_each_linked_calculator_manifest(
    world, tmp_path, monkeypatch
):
    """The web link must pin the calculator design bytes its stage ran."""
    w, design = complete_web_design(world, tmp_path, monkeypatch)
    path = Path(design["calculator"]["path"])
    data = path.read_bytes()
    manifests = sorted(
        manifest
        for model in cr.STAGES["calculator"].models
        for manifest in (Path(w.design["runs"]) / model).glob("manifest-*.json")
    )
    assert len(manifests) == len(cr.STAGES["calculator"].models), (
        "one manifest per calculator model fixture"
    )
    # Equal JSON in other bytes passes every other linked rule, but the
    # calculator stage ran the original bytes.
    path.write_bytes(data + b"\n")
    design["calculator"]["sha256"] = cr.sha256_file(path)
    assert json.loads(path.read_bytes()) == json.loads(data)
    assert sorted(cr.web_preflight(design)) == sorted(
        f"linked calculator: {manifest}: design_sha256 is missing or differs "
        "from the design file"
        for manifest in manifests
    ), "linked calculator manifest binding rule"
    path.write_bytes(data)
    design["calculator"]["sha256"] = cr.sha256_file(path)
    assert cr.web_preflight(design) == [], "linked calculator manifest binding rule"


@pytest.mark.parametrize("field", cr.SHARED_STAGE_FIELDS + cr.WEB_SCORING_FIELDS)
def test_web_preflight_refuses_each_shared_input_difference_alone(
    world, tmp_path, monkeypatch, field
):
    w, design = complete_web_design(world, tmp_path, monkeypatch)
    path = Path(design["calculator"]["path"])
    prior = json.loads(path.read_text())
    # Change only the linked design's field: the web inputs stay independently valid.
    prior[field] = (
        {"different": True}
        if field in ("eligible_pool", "no_tools")
        else (["different"] if field == "draw_order" else "different")
    )
    relink_calculator(w, design, prior)
    assert f"web and calculator designs differ in {field}" in cr.web_preflight(design)


@pytest.mark.parametrize("root", ["no_tools", "calculator"])
@pytest.mark.parametrize("direction", ["same", "inside", "parent"])
def test_web_preflight_refuses_each_overlapping_runs_root_alone(
    world, tmp_path, monkeypatch, root, direction
):
    w, design = complete_web_design(world, tmp_path, monkeypatch)
    other = Path(design["no_tools"]["runs"] if root == "no_tools" else w.design["runs"])
    design["runs"] = str(
        other
        if direction == "same"
        else other / "nested"
        if direction == "inside"
        else other.parent
    )
    assert cr.web_preflight(design) == [
        "the web runs root overlaps the no-tools or calculator runs root"
    ]


@pytest.mark.parametrize(
    "fault,detail",
    [
        ("summary", "calculator stage has no run summary"),
        ("unresolved", "calculator summary leaves a request unresolved"),
        ("in-flight", "calculator attempts remain in flight"),
        ("host", "'end'"),
        ("chain", "invalid hash chain"),
        ("anchor", "calculator stage has no final anchor"),
        ("push", "calculator final anchor has no successful final push"),
        ("snapshot", "calculator final push snapshot differs from its anchors"),
        ("record", "calculator run log differs from attempt records"),
    ],
)
def test_web_preflight_refuses_each_unended_calculator_evidence_rule_alone(
    world, tmp_path, monkeypatch, fault, detail
):
    w, design = complete_web_design(world, tmp_path, monkeypatch)
    model = cr.CHEAP[0]
    if fault in ("summary", "unresolved"):
        path = next((w.runs() / model).glob("run-summary-*.json"))
        if fault == "summary":
            path.unlink()
        else:
            summary = json.loads(path.read_text())
            summary["abandoned_running"] = 1
            path.write_text(json.dumps(summary))
    elif fault == "in-flight":
        path = w.runs() / model / "in-flight" / "still-running"
        path.mkdir(parents=True)
    elif fault == "host":
        path = w.runs() / "host" / "host.json"
        host = json.loads(path.read_text())
        del host["end"]
        path.write_text(json.dumps(host))
    elif fault == "chain":
        path = w.runs() / model / "run-log.jsonl"
        rows = path.read_text().splitlines()
        first = json.loads(rows[0])
        first["prev"] = "0" * 64
        rows[0] = json.dumps(first)
        path.write_text("\n".join(rows) + "\n")
    elif fault == "anchor":
        (w.runs() / "anchors.jsonl").write_text("")
    elif fault == "push":
        path = w.runs() / "anchor-pushes.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        rows[-1]["outcome"] = "error"
        path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    elif fault == "snapshot":
        head = cr.line_sha((w.runs() / "anchors.jsonl").read_text().splitlines()[-1])
        (w.runs() / f"anchors.{head}.push-snapshot.jsonl").write_text("altered")
    else:
        path = w.folder(model, "pe") / f"{w.draw_order[0]}.json"
        saved = json.loads(path.read_text())
        saved["totals"]["cost_usd"] += 1
        path.write_text(json.dumps(saved))
    problems = cr.web_preflight(design)
    assert len(problems) == 1 and problems[0].startswith(
        "the calculator stage has not ended:"
    )
    assert detail in problems[0], f"calculator closed-evidence rule: {fault}"


WEB_START_CLOCK_REFUSAL = (
    "the calculator stage has not ended: this host's clock reads before the "
    "calculator final push ended; the web stage would start before the "
    "calculator stage by its records"
)


def calculator_final_push_end(w):
    """The end of the calculator stage's last push, as its records hold it."""
    rows = (Path(w.design["runs"]) / "anchor-pushes.jsonl").read_text().splitlines()
    return json.loads(rows[-1])["ended"]


def test_web_preflight_refuses_a_host_clock_before_the_calculator_final_push(
    world, tmp_path, monkeypatch
):
    rule = "web start follows the calculator final push end rule"
    w, design = complete_web_design(world, tmp_path, monkeypatch)
    # The start check reads the runner's clock; fix it so no result here
    # depends on the date the test runs. The push-end check reads wall_time.
    preflight_clock(monkeypatch, cr.DECEMBER_FROM - 1.0)
    ended = calculator_final_push_end(w)
    monkeypatch.setattr(cr, "wall_time", lambda: ended - 20.0)
    problems = cr.preflight(design, cr.WEB_MODELS)
    assert problems == [WEB_START_CLOCK_REFUSAL], (
        f"{rule}: a clock 20 s before the push end gave {problems}"
    )
    monkeypatch.setattr(cr, "wall_time", lambda: ended)
    problems = cr.preflight(design, cr.WEB_MODELS)
    assert problems == [], f"{rule}: a clock at the push end gave {problems}"


def test_web_run_rechecks_the_calculator_push_end_before_startup_writes(
    world, tmp_path, monkeypatch, capsys
):
    rule = (
        "the web stage rechecks the calculator push end before its first "
        "startup write rule"
    )
    w, design = complete_web_design(world, tmp_path, monkeypatch)
    preflight_clock(monkeypatch, cr.DECEMBER_FROM - 1.0)
    path = tmp_path / "web-recheck-design.json"
    path.write_text(json.dumps(design))
    plan = FakeLaunchPlan()
    monkeypatch.setattr(cr, "preflight", lambda *_: [])
    monkeypatch.setattr(pilot, "_require_engine", lambda _: None)
    monkeypatch.setattr(cr.signal, "signal", lambda *_: None)
    monkeypatch.setattr(cr, "Run", lambda design, *, design_sha256: plan)
    # Only main's recheck reads the clock now: the preflight is stubbed. The
    # clock steps back only once take_stage_lock returns, so a web recheck
    # moved above the lock sees ended + 60 and misses the step.
    ended = calculator_final_push_end(w)
    locked = False
    real_take_stage_lock = cr.take_stage_lock

    def take_lock_then_step_clock(runs, design_sha256):
        nonlocal locked
        descriptor = real_take_stage_lock(runs, design_sha256)
        locked = True
        return descriptor

    monkeypatch.setattr(cr, "take_stage_lock", take_lock_then_step_clock)
    monkeypatch.setattr(
        cr, "wall_time", lambda: (ended - 20.0) if locked else (ended + 60.0)
    )
    capsys.readouterr()  # the world's setup output, as in the stage-lock tests
    status = cr.main(["run", str(path)])
    output = capsys.readouterr().out
    runs = Path(design["runs"])
    children = sorted(c.name for c in runs.iterdir()) if runs.is_dir() else None
    assert locked, "the stage lock was taken before the clock stepped back"
    assert (
        status == 1
        and output.startswith("The run cannot start:\n- ")
        and f"- {WEB_START_CLOCK_REFUSAL}\n" in output
        and plan.executed == 0
        and not os.path.lexists(runs / "host")
        and children == ["stage.lock"]
    ), (
        f"{rule}: main gave {status}, execute ran {plan.executed} times, "
        f"the runs root holds {children}, output {output!r}"
    )


@pytest.mark.parametrize(
    "fault,detail",
    [
        ("summary/object", "expected a JSON object"),
        ("summary/model", "calculator summary leaves a request unresolved"),
        ("summary/boolean-zero", "calculator summary leaves a request unresolved"),
        ("summary/missing-abandoned", "calculator summary leaves a request unresolved"),
        ("summary/missing-utc", "'finished_at_utc'"),
        ("summary/invalid-utc", "does not match format"),
        ("summary/null-utc", "strptime() argument 1 must be str"),
        ("summary/attempt-count", "calculator summary or log leaves out attempts"),
        ("summary/final-count", "calculator summary or log leaves out attempts"),
        ("summary/supervisors", "calculator admitted households have not finished"),
        ("host/object", "expected a JSON object"),
        ("host/reversed-span", "calculator host log has no closed span"),
        ("host/boolean-time", "calculator end evidence holds a nonfinite number"),
        ("host/infinite-time", "calculator end evidence holds a nonfinite number"),
        ("chain/admission", "invalid hash chain"),
        ("chain/host", "invalid hash chain"),
        ("chain/anchors", "invalid hash chain"),
        ("chain/run-row-object", "invalid hash chain"),
        ("run/unsettled", "calculator requests are unresolved or unsettled"),
        ("run/late-unresolved", "calculator requests are unresolved or unsettled"),
        ("payload/object", "invalid calculator attempt record"),
        ("payload/prior-attempts", "invalid calculator attempt record"),
        ("payload/attempts-type", "calculator attempts must be a list"),
        ("payload/missing-attempts", "'attempts'"),
        ("payload/totals-type", "calculator totals must be an object"),
        ("payload/missing-cost", "calculator cost must be a present number"),
        ("payload/boolean-cost", "calculator cost must be a present number"),
        ("payload/string-cost", "calculator cost must be a present number"),
        ("payload/negative-cost", "calculator cost must be finite and nonnegative"),
        ("payload/nan-cost", "calculator cost must be finite and nonnegative"),
        ("payload/infinite-cost", "calculator cost must be finite and nonnegative"),
        ("payload/overflow-cost", "int too large to convert to float"),
        ("payload/malformed-json", "Expecting property name"),
        ("payload/invalid-utf8", "utf-8"),
        ("archive-payload/object", "invalid calculator attempt record"),
        ("archive-payload/boolean-cost", "calculator cost must be a present number"),
        ("link/object", "calculator archive links are invalid"),
        ("link/number-gap", "calculator archive links are invalid"),
        ("link/boolean-number", "calculator archive links are invalid"),
        ("link/missing-file", "calculator archives differ from final links"),
        ("link/extra-file", "calculator archives differ from final links"),
        ("link/path", "calculator archive hash or path differs"),
        ("link/hash", "calculator archive hash or path differs"),
        ("link/orphan", "calculator archive has no final"),
        ("log/duplicate-attempt", "calculator run log differs from attempt records"),
        ("log/unknown-attempt", "calculator run log differs from attempt records"),
        ("log/omitted-attempt", "calculator summary or log leaves out attempts"),
        ("log/reversed-attempt", "calculator attempt has not ended"),
        ("log/boolean-time", "calculator end evidence holds a nonfinite number"),
        ("log/nonfinite-time", "calculator end evidence holds a nonfinite number"),
        ("late/negative-cost", "calculator late spend is negative"),
        ("late/boolean-cost", "calculator end evidence holds a nonfinite number"),
        ("late/nonfinite-cost", "calculator end evidence holds a nonfinite number"),
        ("manifest/missing", "calculator stage needs exactly one manifest"),
        ("manifest/extra", "calculator stage needs exactly one manifest"),
        ("manifest/hash", "calculator anchor manifest differs"),
        ("anchor/missing-model", "calculator anchor does not cover every model"),
        ("anchor/extra-model", "calculator anchor does not cover every model"),
        ("anchor/manifest", "calculator anchor manifest differs"),
        ("anchor/boolean-count", "calculator anchor differs from its logs"),
        ("anchor/outside-count", "calculator anchor differs from its logs"),
        ("anchor/head", "calculator anchor differs from its logs"),
        ("anchor/stale-run", "calculator final anchor omits log lines"),
        ("anchor/stale-admission", "calculator final anchor omits log lines"),
        ("anchor/stale-host", "calculator final anchor omits log lines"),
        ("push/missing", "calculator final anchor has no successful final push"),
        ("push/row-object", "invalid hash chain"),
        ("push/returncode", "calculator final anchor has no successful final push"),
        (
            "push/boolean-returncode",
            "calculator final anchor has no successful final push",
        ),
        ("push/anchor", "calculator final anchor has no successful final push"),
        ("push/reversed-time", "calculator final push has invalid times"),
        ("push/before-anchor", "calculator final push has invalid times"),
        ("push/boolean-time", "calculator end evidence holds a nonfinite number"),
        ("push/nonfinite-time", "calculator end evidence holds a nonfinite number"),
    ],
)
def test_web_preflight_refuses_each_closed_calculator_evidence_fault_alone(
    world, tmp_path, monkeypatch, fault, detail
):
    """Every closure refusal identifies its own fault in otherwise valid evidence.

    Log and anchor mutations retain valid chains and matching push snapshots.
    Malformed payloads retain their surrounding record and archive digests, so
    a generic downstream hash failure cannot stand in for the named refusal.
    """
    group, change = fault.split("/", 1)
    w, design = complete_web_design(
        world, tmp_path, monkeypatch, archives=group in ("archive-payload", "link")
    )
    model, sid = cr.CHEAP[0], w.draw_order[0]
    folder = w.runs() / model
    record_path = w.folder(model, "pe") / f"{sid}.json"
    if group == "summary":
        path = next(folder.glob("run-summary-*.json"))
        value = json.loads(path.read_text())
        if change == "object":
            value = []
        elif change == "model":
            value["model"] = "different-model"
        elif change == "boolean-zero":
            value["abandoned_running"] = False
        elif change == "missing-abandoned":
            del value["abandoned_running"]
        elif change == "missing-utc":
            del value["finished_at_utc"]
        elif change in ("invalid-utc", "null-utc"):
            value["finished_at_utc"] = (
                "invalid UTC" if change == "invalid-utc" else None
            )
        elif change in ("attempt-count", "final-count"):
            value["attempts" if change == "attempt-count" else "final_records"] += 1
        else:
            value["households_finished"].remove(sid)
        path.write_text(json.dumps(value))
    elif group == "host":
        path = w.runs() / "host" / "host.json"
        value = json.loads(path.read_text())
        if change == "object":
            value = []
        else:
            value["end"] = {
                "reversed-span": value["start"] - 1,
                "boolean-time": True,
                "infinite-time": math.inf,
            }[change]
        path.write_text(json.dumps(value))
    elif group == "chain":
        path = {
            "admission": folder / "admission-log.jsonl",
            "host": w.runs() / "host" / "host-log.jsonl",
            "anchors": w.runs() / "anchors.jsonl",
            "run-row-object": folder / "run-log.jsonl",
        }[change]
        texts = path.read_text().splitlines()
        if change == "run-row-object":
            texts[0] = "[]"
        else:
            first = json.loads(texts[0])
            first["prev"] = "0" * 64
            texts[0] = json.dumps(first)
        path.write_text("\n".join(texts) + "\n")
    elif group in ("run", "log", "late"):
        rows = w.lines(model)
        position = next(i for i, row in enumerate(rows) if "event" not in row)
        row = rows[position]
        if group == "run":
            if change == "unsettled":
                row["class"] = "unsettled"
            else:
                rows.append(
                    {
                        "event": "late-unresolved",
                        "time": row["end"],
                        "household": row["household"],
                        "arm": row["arm"],
                        "attempt": row["attempt"],
                        "counted_usd": 0.0,
                        "outcome": "unresolved-at-ledger-close",
                    }
                )
        elif group == "late":
            cost = {
                "negative-cost": -0.01,
                "boolean-cost": True,
                "nonfinite-cost": math.inf,
            }[change]
            rows.append(
                {
                    "event": "late-cost",
                    "time": row["end"],
                    "household": row["household"],
                    "arm": row["arm"],
                    "attempt": row["attempt"],
                    "cost_usd": cost,
                }
            )
        elif change == "duplicate-attempt":
            rows.append(dict(row))
        elif change == "unknown-attempt":
            row["attempt"] = 99
        elif change == "omitted-attempt":
            del rows[position]
        elif change == "reversed-attempt":
            row["end"] = row["start"] - 1
        else:
            row["end"] = True if change == "boolean-time" else math.inf
        if group == "log" and change in ("duplicate-attempt", "omitted-attempt"):
            summary_path = next(folder.glob("run-summary-*.json"))
            summary = json.loads(summary_path.read_text())
            summary["attempts"] = sum("event" not in item for item in rows)
            summary_path.write_text(json.dumps(summary))
        rewrite_calculator_log(w, model, "run-log.jsonl", rows)
    elif group in ("payload", "archive-payload"):
        archive = 1 if group == "archive-payload" else None
        path = (
            record_path
            if archive is None
            else record_path.parent / "attempts" / f"{sid}-1.json"
        )
        value = json.loads(path.read_text())
        if change == "object":
            value = []
        elif change == "prior-attempts":
            value["prior_attempts"] = []
        elif change == "attempts-type":
            value["attempts"] = 1
        elif change == "missing-attempts":
            del value["attempts"]
        elif change == "totals-type":
            value["totals"] = []
        elif change == "missing-cost":
            del value["totals"]["cost_usd"]
        elif change == "malformed-json":
            value = b"{"
        elif change == "invalid-utf8":
            value = b"\xff"
        else:
            value["totals"]["cost_usd"] = {
                "boolean-cost": True,
                "string-cost": "0.01",
                "negative-cost": -0.01,
                "nan-cost": math.nan,
                "infinite-cost": math.inf,
                "overflow-cost": 10**400,
            }[change]
        rewrite_calculator_record(w, model, "pe", sid, value, archive=archive)
    elif group == "link":
        final = json.loads(record_path.read_text())
        archive_path = record_path.parent / "attempts" / f"{sid}-1.json"
        if change == "object":
            final["attempts"][0] = None
        elif change == "number-gap":
            final["attempts"][0]["n"] = 2
        elif change == "boolean-number":
            final["attempts"][0]["n"] = True
        elif change == "missing-file":
            archive_path.unlink()
        elif change == "extra-file":
            (archive_path.parent / f"{sid}-3.json").write_bytes(
                archive_path.read_bytes()
            )
        elif change == "orphan":
            (archive_path.parent / "orphan-1.json").write_bytes(
                archive_path.read_bytes()
            )
        else:
            final["attempts"][0]["file" if change == "path" else "sha256"] = "different"
        if change in ("object", "number-gap", "boolean-number", "path", "hash"):
            rewrite_calculator_record(w, model, "pe", sid, final)
    elif group == "manifest":
        path = next(folder.glob("manifest-*.json"))
        if change == "missing":
            path.unlink()
        elif change == "extra":
            path.with_name("manifest-extra.json").write_bytes(path.read_bytes())
        else:
            value = json.loads(path.read_text())
            value["synthetic_change"] = True
            path.write_text(json.dumps(value))
    elif group == "anchor":
        anchors = [
            json.loads(line)
            for line in (w.runs() / "anchors.jsonl").read_text().splitlines()
        ]
        final = anchors[-1]
        if change == "missing-model":
            del final["models"][model]
        elif change == "extra-model":
            final["models"]["different-model"] = dict(final["models"][model])
        elif change == "manifest":
            final["models"][model]["manifest"] = "0" * 64
        elif change in ("boolean-count", "outside-count", "head"):
            entry = final["models"][model]["run-log.jsonl"]
            if change == "head":
                entry["sha256"] = "0" * 64
            else:
                entry["lines"] = (
                    True if change == "boolean-count" else entry["lines"] + 1
                )
        else:
            name = {
                "stale-run": "run-log.jsonl",
                "stale-admission": "admission-log.jsonl",
                "stale-host": "host-log.jsonl",
            }[change]
            path = w.runs() / ("host" if change == "stale-host" else model) / name
            seed = (
                cr.HOST_SEED
                if change == "stale-host"
                else cr.chain_seed(w.design["frozen_sha256"], model, name)
            )
            texts = path.read_text().splitlines()
            entry = {
                "lines": len(texts) - 1,
                "sha256": cr.line_sha(texts[-2]) if len(texts) > 1 else seed,
            }
            if change == "stale-host":
                final[name] = entry
            else:
                final["models"][model][name] = entry
        rewrite_calculator_anchors(w, anchors)
    else:
        path = w.runs() / "anchor-pushes.jsonl"
        pushes = [json.loads(line) for line in path.read_text().splitlines()]
        if change == "missing":
            pushes = []
        elif change == "row-object":
            pushes[-1] = []
        else:
            final = pushes[-1]
            if change == "returncode":
                final["returncode"] = 1
            elif change == "boolean-returncode":
                final["returncode"] = False
            elif change == "anchor":
                final["anchor"] = "0" * 64
            elif change == "reversed-time":
                final["ended"] = final["started"] - 1
            elif change == "before-anchor":
                final["started"] = final["anchor_time"] - 1
            else:
                final["ended"] = True if change == "boolean-time" else math.inf
        path.write_text(
            "\n".join(json.dumps(row) for row in pushes) + ("\n" if pushes else "")
        )
    problems = cr.web_preflight(design)
    assert len(problems) == 1, (
        f"one calculator closed-evidence refusal for {fault}: {problems}"
    )
    assert problems[0].startswith("the calculator stage has not ended:")
    assert detail in problems[0], (
        f"calculator closed-evidence rule {fault}: {problems[0]}"
    )


def test_web_preflight_counts_all_attempts_stubs_and_late_spend_in_one_fsum(
    world, tmp_path, monkeypatch
):
    w, design = complete_web_design(world, tmp_path, monkeypatch)
    calculator = json.loads(Path(design["calculator"]["path"]).read_text())
    calculator["spent_before"] = 0.0
    relink_calculator(w, design, calculator)
    # A flat sum retains tiny costs that per-model subtotals would round away.
    monkeypatch.setattr(cr, "calculator_evidence", lambda _: [1e16, 1.0, 1.0])
    design["spent_before"] = 1e16
    problems = cr.web_preflight(design)
    assert len(problems) == 1 and "recorded spend" in problems[0]
    design["spent_before"] = math.fsum([1e16, 1.0, 1.0])
    assert cr.web_preflight(design) == []


def test_web_preflight_applies_the_recorded_spend_tolerance(
    world, tmp_path, monkeypatch
):
    _, design = complete_web_design(world, tmp_path, monkeypatch)
    total = design["spent_before"]
    design["spent_before"] = total - 1e-6
    assert cr.web_preflight(design) == []
    design["spent_before"] = math.nextafter(total - 1e-6, -math.inf)
    assert any("recorded spend" in problem for problem in cr.web_preflight(design))


def test_a_calculator_stage_ended_by_a_terminal_stop_can_precede_web(world):
    w = world()
    model, sid = cr.CHEAP[0], w.draw_order[0]
    first = w.run.lanes[model].orders[sid][0]
    w.provider.specs = {
        (model, first, sid, 1): {
            "status": "provider_error",
            "error": "BadRequestError: synthetic startup defect",
            "turns": 0,
        }
    }
    w.execute()
    assert w.events(model, "stop")
    assert len([row for row in w.attempts(model) if row["household"] == sid]) == 1
    expected = [
        cr.attempt_cost(
            json.loads(
                (w.folder(m, row["arm"]) / f"{row['household']}.json").read_text()
            )
        )
        for m in w.models
        for row in w.attempts(m)
    ]
    assert math.fsum(cr.calculator_evidence(w.design)) == math.fsum(expected)


def test_calculator_end_spend_includes_replaced_stubs_and_provider_attempts(world):
    w = world()
    model, sid = cr.CHEAP[0], w.draw_order[0]
    first = w.run.lanes[model].orders[sid][0]
    w.provider.specs = {
        (model, first, sid, 1): {"raise_after": True},
        (model, first, sid, 2): {
            "status": "provider_error",
            "error": "RateLimitError: synthetic",
        },
    }
    w.execute()
    rows = w.attempts(model)
    assert {
        row["class"] for row in rows if row["household"] == sid and row["arm"] == first
    } == {"none", "provider", "ok"}
    expected_attempts = (
        N_DRAW
        * (len(cr.CHEAP) * len(cr.ARMS) + len(cr.FRONTIER) * len(cr.FRONTIER_ARMS))
        + 2
    )
    assert math.fsum(cr.calculator_evidence(w.design)) == pytest.approx(
        expected_attempts * COST
    )


def test_calculator_end_spend_includes_late_spend_after_a_closed_deadline(
    world, monkeypatch
):
    monkeypatch.setattr(cr, "ATTEMPT_DEADLINE", 0.2)
    w = world()
    model, sid = cr.CHEAP[0], w.draw_order[0]
    first = w.run.lanes[model].orders[sid][0]
    w.provider.specs = {(model, first, sid, 1): {"sleep": 0.5, "cost": 0.73}}
    w.execute()
    late = math.fsum(event["cost_usd"] for event in w.events(model, "late-cost"))
    assert late == 0.73
    assert not w.events(model, "late-unresolved")
    costs = cr.calculator_evidence(w.design)
    assert 0.73 in costs
    assert math.fsum(costs) == pytest.approx(
        w.run.ceiling.spent_usd - w.design["spent_before"]
    )


def test_web_design_refuses_frontier_arms_and_unregistered_web_labels(
    world, tmp_path, monkeypatch
):
    _, design = complete_web_design(world, tmp_path, monkeypatch)
    design["frontier_arms"] = {}
    assert cr.preflight(design, cr.WEB_MODELS) == [
        "the design's arms are not the registered ones"
    ]
    del design["frontier_arms"]
    design["frontier_models"] = []
    assert cr.preflight(design, cr.WEB_MODELS) == [
        "the design's arms are not the registered ones"
    ]
    del design["frontier_models"]
    design["arms"]["pe"] = design["arms"].pop("web")
    assert cr.preflight(design, cr.WEB_MODELS) == [
        "the design's arms are not the registered ones"
    ]


def test_web_preflight_requires_the_registered_whole_run_cap(
    world, tmp_path, monkeypatch
):
    _, design = complete_web_design(world, tmp_path, monkeypatch)
    for cap in (150, 270.01, "270", True, None, math.inf):
        design["overall_cap"] = cap
        assert cr.web_preflight(design) == ["the web design's overall_cap must be 270"]


def test_web_execute_patches_gemini_before_its_first_completion(
    world, keep_litellm_gemini_config
):
    config = keep_litellm_gemini_config
    original = {
        name: config.__dict__[name]
        for name in (
            "_resolve_search_tool_conflict",
            "_drop_search_tools_mixed_with_functions",
        )
    }
    w = world(kind="web", models=("gemini-3.5-flash-lite",))
    observed = []

    def completion(**kwargs):
        assert all(
            config.__dict__[name] is not value for name, value in original.items()
        ), "execute must install both Gemini patch methods before completion"
        observed.append(True)

    def converse(lanes, sid, label, tool_call, spend):
        lanes.completion()
        return w.provider(lanes, sid, label, tool_call, spend)

    w.run.completion_for = lambda profile: completion
    w.run.converse = converse
    w.execute()
    assert len(observed) == N_DRAW * len(cr.WEB_ARMS), (
        "the patched Gemini completion must run for every web arm and household"
    )


def test_web_stage_lanes_caps_provider_rerun_and_operator_resume(
    world,
):
    w = world(kind="web", reserve=0.06, caps={m: 0.12 for m in cr.WEB_MODELS})
    sid, model = w.draw_order[0], cr.WEB_MODELS[0]
    w.provider.specs = {
        (model, "web", sid, 1): {
            "status": "provider_error",
            "error": "RateLimitError: synthetic transport",
        },
        (model, "web+pe3", sid, 1): {
            "status": "provider_error",
            "error": "AuthenticationError: synthetic account",
            "turns": 0,
            "resume_after": 0.03,
        },
        (model, "web+pe3", sid, 2): {"calls": [{"household": {}}]},
    }
    w.execute()
    assert run_problems(w) == []
    assert w.models == cr.WEB_MODELS
    for name in w.models:
        lanes = w.run.lanes[name]
        assert lanes.labels == cr.WEB_ARMS
        assert [lanes.households(i) for i in (1, 2)] == [
            w.draw_order[::2],
            w.draw_order[1::2],
        ]
        assert any(
            row["decision"] == "refuse" for row in w.lines(name, "admission-log.jsonl")
        )
        assert lanes.pool.closed
    assert any(
        row["class"] == "provider" and row["action"] == "rerun"
        for row in w.attempts(model)
    )
    assert [
        event["event"]
        for event in w.events(model)
        if event["event"] in ("pause", "resume")
    ] == ["pause", "resume"]
    assert len(w.run.lanes[model].pool.messages) == 1


def test_web_stage_ceiling_covers_the_whole_run_cap_plus_margin_and_prior_spend(world):
    w = world(kind="web", overall_cap=270, spent_before=294.98, reserve=0.01).execute()
    assert w.run.ceiling.budget_usd == 295.0
    assert w.run.ceiling.exhausted()
    assert all(w.events(model, "ceiling") for model in cr.WEB_MODELS)
    assert run_problems(w) == []


def test_web_dry_run_prints_its_models_arms_lanes_caps_and_whole_run_ceiling(
    world, tmp_path, monkeypatch, capsys
):
    _, design = complete_web_design(world, tmp_path, monkeypatch)
    path = tmp_path / "web-design.json"
    path.write_text(json.dumps(design))
    monkeypatch.setattr(pilot, "_require_engine", lambda board: None)
    assert cr.main(["run", str(path), "--dry-run"]) == 0
    text = capsys.readouterr().out
    assert all(
        f"{model}: arms web, web+pe3; lanes 3 and 3" in text for model in cr.WEB_MODELS
    )
    assert "hard ceiling $295.00" in text


@pytest.mark.parametrize(
    "turns,truncated,want",
    [(0, False, "none"), (1, False, "provider"), (1, True, "model")],
)
def test_web_request_timeout_keeps_calculator_stage_failure_precedence(
    turns, truncated, want
):
    # Web requests get no internal timeout retry; the record decides the class.
    rec = record(
        "provider_error", "Timeout: synthetic", turns=turns, truncated=truncated
    )
    assert cr.classify(rec, 1, 2, None)[0] == want


# ---------------------------------------------------------------- the harness


def chat_response(calls):
    from types import SimpleNamespace

    message = SimpleNamespace(
        role="assistant", content=None, tool_calls=calls, function_call=None
    )
    usage = SimpleNamespace(
        prompt_tokens=1000,
        completion_tokens=200,
        total_tokens=1200,
        reasoning_tokens=0,
        prompt_tokens_details=SimpleNamespace(cached_tokens=0),
        completion_tokens_details=None,
    )
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason="tool_calls")],
        usage=usage,
        model="claude-haiku-5-5",
    )


def chat_call(name, arguments, call_id):
    from types import SimpleNamespace

    return SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
    )


def stateless_model(**kwargs):
    """A tool-contract model: one calculation, then its answers. It reads the
    conversation so far, so the two lanes can share it."""
    if not any(m.get("role") == "tool" for m in kwargs["messages"]):
        arguments = {"situation": json.dumps({"people": {}}), "variables": ["snap"]}
        return chat_response([chat_call(pilot.TOOL_NAME, arguments, "c1")])
    outputs = {v: {"value": 0, "explanation": "value = 0"} for v in VARIABLES}
    return chat_response([chat_call("submit_outputs", {"outputs": outputs}, "s1")])


def stateless_responses_model(**kwargs):
    """A Responses tool-contract model: calculate, then submit the answers."""
    from types import SimpleNamespace

    if "previous_response_id" not in kwargs:
        name, call_id = pilot.TOOL_NAME, "c1"
        arguments = {"situation": json.dumps({"people": {}}), "variables": ["snap"]}
    else:
        name, call_id = "submit_outputs", "s1"
        arguments = {
            "outputs": {v: {"value": 0, "explanation": "value = 0"} for v in VARIABLES}
        }
    return SimpleNamespace(
        id=f"resp_{call_id}",
        output=[
            SimpleNamespace(
                type="function_call",
                id=f"fc_{call_id}",
                call_id=call_id,
                name=name,
                arguments=json.dumps(arguments),
                status="completed",
            )
        ],
        output_text=None,
        status="completed",
        incomplete_details=None,
        usage=SimpleNamespace(
            input_tokens=1000,
            output_tokens=200,
            total_tokens=1200,
            input_tokens_details=SimpleNamespace(cached_tokens=0),
            output_tokens_details=SimpleNamespace(reasoning_tokens=0),
        ),
        model=kwargs["model"],
    )


def stateless_json_model(**kwargs):
    """A Gemini JSON-contract model: calculate, then answer in JSON text."""
    if not any(m.get("role") == "tool" for m in kwargs["messages"]):
        response = stateless_model(**kwargs)
        response.model = kwargs["model"]
        return response
    response = chat_response([])
    response.model = kwargs["model"]
    response.choices[0].finish_reason = "stop"
    response.choices[0].message.content = json.dumps(
        {v: {"value": 0, "explanation": "value = 0"} for v in VARIABLES}
    )
    return response


@pytest.mark.parametrize(
    "model, completion",
    [
        ("claude-haiku-5.5", stateless_model),
        ("gpt-6-luna", stateless_responses_model),
        ("gemini-3.1-pro-preview", stateless_json_model),
    ],
)
def test_the_harness_conversation_runs_under_the_runner(world, model, completion):
    """Each API and answer contract completes real harness conversations in
    both runner lanes, with the registered feature frame for every arm.

    The confirmatory roster's Geminis use tools. The older board profile
    covers the harness's Gemini JSON path in a fake design, without changing
    the production roster or any model's answer contract."""
    w = world(models=(model,))
    w.run.converse = cr.converse_with_harness
    w.run.completion_for = lambda profile: completion
    w.execute()
    labels = labels_of(model)
    attempts = w.attempts(model)
    assert len(attempts) == N_DRAW * len(labels)
    assert {x["status"] for x in attempts} == {"complete"}
    messages = w.run.lanes[model].pool.messages
    assert len(messages) == N_DRAW * len(labels)  # one calculation per attempt
    frames = [m for m in messages if isinstance(m, tuple)]
    assert len(frames) == N_DRAW * (len(labels) - 1)  # every arm but pe
    sid = w.draw_order[0]
    label = "loo-names" if "loo-names" in labels else "pe3"
    rec = json.loads((w.folder(model, label) / f"{sid}.json").read_text())
    profile = cr.arm_profile(model, label)
    assert rec["arm"] == cr.arm_string(label) and rec["attempts"] == []
    assert rec["tool_features"] == sorted(profile.tool_features)
    assert rec["predictions"] == {v: 0.0 for v in VARIABLES}
    assert run_problems(w) == []


@pytest.mark.parametrize(
    "model, completion, api, contract, label",
    [
        (model, completion, api, contract, label)
        for model, completion, api, contract in [
            ("gpt-6-luna", stateless_responses_model, "responses", "tool"),
            ("gemini-3.1-pro-preview", stateless_json_model, "chat", "json"),
        ]
        for label in labels_of(model)
    ],
)
def test_the_runner_sends_the_treatment_conversation(
    world, label, model, completion, api, contract
):
    """Compare every provider request and calculation against the unchanged
    treatment harness at the treatment commit, including the tool-result
    continuation.

    Gemini 3.1's board profile exercises JSON; both confirmatory Geminis use
    the tool contract. No contract or model card is replaced for this test."""
    w = world(models=(model,))
    lanes, sid = w.run.lanes[model], w.draw_order[0]
    requests, calculations = [], []

    def provider(**kwargs):
        """Keep each request before the conversation can extend its messages."""
        requests.append(copy.deepcopy(kwargs))
        return completion(**kwargs)

    def tool(arguments):
        """Keep exactly what the conversation sends to the calculator."""
        calculations.append(arguments)
        return {"results": {"snap": {"values": {"spm": 1.0}}}}, 0.0

    lanes.completion = provider
    record = cr.converse_with_harness(
        lanes, sid, label, tool, cr.AttemptSpend(w.run.ceiling)
    )
    sent, called = requests[:], calculations[:]
    requests.clear()
    calculations.clear()
    profile = pilot.model_profile(
        model, arm=cr.arm_string(label), prompt_version="v2-pilot"
    )
    treatment = pilot.run_household(
        w.board["scenarios"][sid],
        w.board["variables"][sid],
        tool,
        provider,
        pilot.Spend(100.0),
        profile=profile,
    )
    assert record["api"] == treatment["api"] == api
    assert record["contract"] == treatment["contract"] == contract
    assert record["status"] == treatment["status"] == "complete"
    assert (
        record["predictions"] == treatment["predictions"] == {v: 0.0 for v in VARIABLES}
    )
    assert len(sent) == len(requests) == 2
    assert sent == requests and called == calculations and len(called) == 1
    assert record["messages"] == treatment["messages"]
    first, second = sent
    if api == "responses":
        assert "messages" not in first and "previous_response_id" not in first
        assert first["tool_choice"] == "required"
        assert [t["name"] for t in first["tools"]] == [
            pilot.TOOL_NAME,
            "submit_outputs",
        ]
        assert "max_output_tokens" in first
        assert second["previous_response_id"] == "resp_c1"
        assert second["input"] == [
            {
                "type": "function_call_output",
                "call_id": "c1",
                "output": json.dumps({"results": {"snap": {"values": {"spm": 1.0}}}}),
            }
        ]
    else:
        assert "input" not in first and first["tool_choice"] == "auto"
        assert [t["function"]["name"] for t in first["tools"]] == [pilot.TOOL_NAME]
        assert second["messages"][-1]["role"] == "tool"
        assert second["messages"][-1]["tool_call_id"] == "c1"


def test_the_ceiling_ends_a_harness_conversation_at_its_next_turn(world):
    model = "claude-haiku-5.5"
    w = world(models=(model,), overall_cap=0.0, spent_before=25.0 - 1e-9)
    w.run.converse = cr.converse_with_harness
    w.run.completion_for = lambda profile: stateless_model
    w.execute()
    # The first turns cross the ceiling; each conversation under way ends
    # budget_stop before its next request, and no attempt starts after.
    attempts = w.attempts(model)
    assert attempts and {x["status"] for x in attempts} == {"budget_stop"}
    assert len(attempts) <= 2  # one per lane at most
    assert len(w.events(model, "ceiling")) == 1
    assert run_problems(w) == []


def test_a_reader_that_keeps_raising_starts_the_sampler_silence(
    tmp_path, fast, monkeypatch
):
    readers = Readers()
    host = readers.host(tmp_path)
    host._stop.set()
    host._thread.join()
    now, reads = [time.time()], []

    def pressure():
        reads.append(now[0])
        raise RuntimeError("pressure reader failed")

    class Ticks:
        def wait(self, timeout):
            now[0] += cr.SAMPLER_SILENCE + 1.0
            return len(reads) == 3

    # Run the real sampling loop across three failures with a controlled
    # clock; no scheduling or sleep decides whether its silence has elapsed.
    with monkeypatch.context() as patch:
        patch.setattr(cr.time, "time", lambda: now[0])
        patch.setattr(host, "_stop", Ticks())
        patch.setattr(host, "_read_pressure", pressure)
        patch.setattr(host._thread, "is_alive", lambda: True)
        host._loop()
        assert len(reads) == 3
        assert host.failing_since == reads[0]
        assert "samples failing since" in host.dead()
        assert "RuntimeError: pressure reader failed" in host.dead()
        patch.setattr(host, "_read_pressure", lambda: 1)
        host.sample()
        assert host.failing_since is None and host.failure is None
        assert host.dead() is None
    host.close()


def test_a_second_lane_s_authentication_failure_invalidates_a_resume(
    world, monkeypatch
):
    model = "gpt-6-luna"
    w = world(models=(model,))
    lanes = w.run.lanes[model]
    first, second = w.draw_order[:2]
    lanes.spent.update({first: 0.0, second: 0.0})
    now = [time.time()]

    def tick():
        now[0] += 1.0
        return now[0]

    monkeypatch.setattr(cr, "clock", tick)
    auth = record("provider_error", "AuthenticationError: bad key", turns=0)
    lanes.end_attempt(first, "pe3", 1, now[0], auth, False)
    note = {"time": lanes.paused_at, "note": "first key fixed"}
    cr.write_json(lanes.folder / "RESUME.json", note)
    resume = lanes.resume

    def second_failure(*args, **kwargs):
        # The other lane finishes after watch reads the note and immediately
        # before resume validates it. The second pause requires its own note.
        lanes.end_attempt(second, "pe3", 1, now[0], auth, False)
        return resume(*args, **kwargs)

    monkeypatch.setattr(lanes, "resume", second_failure)
    w.run.watch(anchor=False)
    assert lanes.paused and lanes.paused_at > note["time"]
    assert len(w.events(model, "pause")) == 2
    assert w.events(model, "resume") == []
    assert list(lanes.folder.glob("resume-ignored-*.json"))
    monkeypatch.setattr(lanes, "resume", resume)
    cr.write_json(
        lanes.folder / "RESUME.json",
        {"time": lanes.paused_at, "note": "both keys fixed"},
    )
    w.run.watch(anchor=False)
    assert not lanes.paused
    assert [event["reason"] for event in w.events(model, "resume")] == [
        "both keys fixed"
    ]


def test_an_interrupt_during_setup_starts_no_pool_or_lane(world, monkeypatch):
    started = []
    w = world(
        models=("gpt-6-luna", "gpt-6-sol"),
        pool=lambda lanes: started.append((lanes.model, "pool")),
    )

    def completion(profile):
        if w.run.signalled is None:
            w.run.interrupt(2, None)

    w.run.completion_for = completion
    for model, lanes in w.run.lanes.items():
        monkeypatch.setattr(
            lanes, "lane", lambda lane, m=model: started.append((m, lane))
        )
    w.execute()
    assert started == [] and w.provider.count == {}
    for model in w.models:
        assert [e["cause"] for e in w.events(model, "stop")] == ["interrupt"]
        setup = [e for e in w.events(model) if e.get("phase") == "startup"]
        assert [e["event"] for e in setup] == ["setup-start", "setup-end"]
        assert setup[0]["start"] == setup[0]["time"] == setup[1]["start"]
        stop = w.events(model, "stop")[0]["time"]
        assert setup[0]["time"] <= stop <= setup[1]["time"]
        assert setup[1]["outcome"] == "stopped"
    assert run_problems(w) == []


def test_a_slow_pool_start_is_polled_and_anchored_before_it_finishes(
    world, monkeypatch
):
    model = "gpt-6-sol"
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    polls, anchors = [], []

    def pool(lanes):
        entered.set()
        # Readiness depends on supervision, never on which sleep wins.
        assert release.wait(10), "startup was not supervised"
        finished.set()
        return FakePool(lanes)

    w = world(models=(model,), pool=pool)
    watch, anchor = w.run.watch, w.run.anchor

    def supervised(*args, **kwargs):
        watch(*args, **kwargs)
        if entered.is_set() and not finished.is_set():
            polls.append(cr.clock())
            if len(polls) == 3:
                release.set()

    def anchored(*args, **kwargs):
        if entered.is_set() and not finished.is_set():
            anchors.append(cr.clock())
        return anchor(*args, **kwargs)

    monkeypatch.setattr(w.run, "watch", supervised)
    monkeypatch.setattr(w.run, "anchor", anchored)
    w.execute()
    assert len(polls) >= 3 and anchors
    setup = [e for e in w.events(model) if e.get("phase") == "startup"]
    assert setup[0]["time"] <= min(polls + anchors)
    assert max(polls + anchors) <= setup[1]["time"]
    assert setup[1]["outcome"] == "ready"
    assert all(a["start"] >= setup[1]["time"] for a in w.attempts(model))
    assert run_problems(w) == []


def test_an_interrupt_during_pool_start_is_recorded_before_readiness(
    world, monkeypatch
):
    model = "gpt-6-sol"
    stopped = threading.Event()
    started = []

    def pool(lanes):
        w.run.interrupt(2, None)
        assert stopped.wait(10), "the setup interrupt was not processed"
        return FakePool(lanes)

    w = world(models=(model,), pool=pool)
    watch = w.run.watch

    def supervised(*args, **kwargs):
        watch(*args, **kwargs)
        if w.run.lanes[model].stopped:
            stopped.set()

    monkeypatch.setattr(w.run, "watch", supervised)
    monkeypatch.setattr(w.run.lanes[model], "lane", started.append)
    w.execute()
    assert stopped.is_set() and started == []
    assert [e["cause"] for e in w.events(model, "stop")] == ["interrupt"]
    assert w.events(model, "setup-end")[0]["outcome"] == "stopped"
    assert w.run.lanes[model].pool.closed
    assert run_problems(w) == []


def test_an_interrupt_between_lane_launches_prevents_the_next_lane(world, monkeypatch):
    model = "gpt-6-sol"
    w = world(models=(model,))
    signalled = threading.Event()
    started = []
    start = threading.Thread.start

    def lane(number):
        started.append(number)
        w.run.interrupt(2, None)
        signalled.set()

    def start_and_signal(thread):
        start(thread)
        if thread.name == f"{model}-1":
            assert signalled.wait(10)

    monkeypatch.setattr(w.run.lanes[model], "lane", lane)
    monkeypatch.setattr(threading.Thread, "start", start_and_signal)
    w.execute()
    assert started == [1]
    assert [e["cause"] for e in w.events(model, "stop")] == ["interrupt"]
    assert run_problems(w) == []


def test_stop_all_notifies_every_model_before_a_failed_event_write(world, monkeypatch):
    w = world(models=("gpt-6-luna", "gpt-6-sol"))
    notified = []
    for model, lanes in w.run.lanes.items():
        notify = lanes.cond.notify_all

        def observed(model=model, notify=notify):
            notified.append(model)
            notify()

        monkeypatch.setattr(lanes.cond, "notify_all", observed)
    first = w.run.lanes[w.models[0]]

    def broken(line, name="run-log.jsonl"):
        assert all(lanes.stopped for lanes in w.run.lanes.values())
        raise OSError("the first model's event log is unavailable")

    monkeypatch.setattr(first, "write_line", broken)
    w.run.stop_all("disk failure", "runner-error")
    assert notified == list(w.models)
    assert all(lanes.stopped for lanes in w.run.lanes.values())
    assert w.events(w.models[1], "stop")[0]["cause"] == "runner-error"


@pytest.mark.parametrize(
    "kind,error", [("pause", "AuthenticationError"), ("stop", "BadRequestError")]
)
def test_end_attempt_retains_the_record_before_a_failed_event_write(
    world, monkeypatch, kind, error
):
    model = "gpt-6-luna"
    w = world(models=(model, "gpt-6-sol"))
    sid = w.draw_order[0]
    lanes = w.run.lanes[model]
    label = lanes.orders[sid][0]
    w.provider.specs = {
        (model, label, sid, 1): {
            "status": "provider_error",
            "error": f"{error}: a test",
            "turns": 0 if kind == "stop" else 1,
        }
    }
    write = lanes.write_line
    failed = []

    def broken(line, name="run-log.jsonl"):
        if line.get("event") == kind and not failed:
            failed.append(line)
            raise OSError("end_attempt's event write failed")
        write(line, name)

    monkeypatch.setattr(lanes, "write_line", broken)
    w.execute()
    assert len(failed) == 1
    record = json.loads((w.folder(model, label) / f"{sid}.json").read_text())
    assert record["error"] == f"{error}: a test"
    assert record["totals"]["cost_usd"] == pytest.approx(0 if kind == "stop" else COST)
    lines = w.lines(model)
    saved = next(
        i
        for i, x in enumerate(lines)
        if x.get("household") == sid and x.get("arm") == label
    )
    stopped = next(i for i, x in enumerate(lines) if x.get("cause") == "runner-error")
    assert saved < stopped
    assert all(lanes.stopped for lanes in w.run.lanes.values())
    assert (
        lanes.folder / "in-flight" / sid
    ).exists() is False  # event failed before disk write


def test_a_final_record_write_failure_still_recovers_the_other_arms(world, monkeypatch):
    model = "gpt-6-luna"
    w = world(models=(model,))
    sid = w.draw_order[0]
    w.run.no_output.update(w.draw_order[1:])
    first = w.run.lanes[model].orders[sid][0]
    target = w.folder(model, first) / f"{sid}.json"
    write = cr.write_json

    def broken(path, payload, indent=1):
        if Path(path) == target:
            raise OSError("one final record cannot be written")
        return write(path, payload, indent)

    monkeypatch.setattr(cr, "write_json", broken)
    w.execute()
    assert len(w.attempts(model)) == len(cr.ARMS) - 1
    assert all(
        (w.folder(model, a) / f"{sid}.json").exists() for a in cr.ARMS if a != first
    )
    assert (w.run.lanes[model].folder / "in-flight" / sid / f"{first}-1.json").exists()
    assert w.lines(model)[-1]["cause"] == "runner-error"


def blocked_cleanup_request(w, monkeypatch):
    """One real request, released by the test after the abandoned join."""
    monkeypatch.setattr(cr, "ATTEMPT_DEADLINE", 0.02)
    monkeypatch.setattr(cr, "LATE_JOIN", 0.0)
    monkeypatch.setattr(cr, "CEILING_MARGIN", 0.0)
    w.design.update(overall_cap=0.10, spent_before=0.0)
    w.run.no_output.update(w.draw_order[1:])
    w.run.ceiling = cr.Ceiling(0.10, 0.0)
    release, returned = threading.Event(), threading.Event()

    def converse(lanes, sid, label, tool_call, spend):
        assert release.wait(30)
        spend.add(0.20)
        returned.set()
        return {"status": "budget_stop", "turns": [], "totals": {"cost_usd": 0.20}}

    w.run.converse = converse
    return release, returned


def test_cleanup_counts_a_request_returning_during_host_close(world, monkeypatch):
    model = "gpt-6-luna"
    w = world(models=(model,))
    release, returned = blocked_cleanup_request(w, monkeypatch)
    host_factory = w.run.host_factory

    def host(folder):
        evidence = host_factory(folder)
        close = evidence.close

        def finish():
            release.set()
            assert returned.wait(10)
            for lanes in w.run.lanes.values():
                for item in list(lanes.abandoned):
                    item["thread"].join(timeout=10)
                    assert not item["thread"].is_alive()
            close()

        evidence.close = finish
        return evidence

    w.run.host_factory = host
    try:
        w.execute()
    finally:
        release.set()
    assert returned.is_set()
    assert w.run.ceiling.spent_usd == pytest.approx(0.20)
    assert w.run.ceiling.closed
    assert [e["cost_usd"] for e in w.events(model, "late-cost")] == [
        pytest.approx(0.20)
    ]
    assert len(w.events(model, "ceiling")) == 1
    assert w.events(model, "late-unresolved") == []
    assert anchor_problems(w) == []
    assert run_problems(w) == []


@pytest.mark.parametrize("returns_at_close", [False, True])
def test_cleanup_records_an_unresolved_request_before_closing_the_ledger(
    world, monkeypatch, returns_at_close
):
    model = "gpt-6-luna"
    w = world(models=(model,))
    release, returned = blocked_cleanup_request(w, monkeypatch)
    if returns_at_close:
        close = w.run.ceiling.close

        def finish(pending=None):
            unresolved = close(pending)
            release.set()
            assert returned.wait(10)
            return unresolved

        monkeypatch.setattr(w.run.ceiling, "close", finish)
    try:
        w.execute()
        unresolved = w.events(model, "late-unresolved")
        assert len(unresolved) == 1
        assert unresolved[0]["outcome"] == "unresolved-at-ledger-close"
        assert unresolved[0]["counted_usd"] == 0.0
        assert w.events(model, "stop")[-1]["cause"] == "runner-error"
        assert w.run.ceiling.closed
        assert anchor_problems(w) == []
        before = (w.runs() / model / "run-log.jsonl").read_bytes()
    finally:
        release.set()
        assert returned.wait(10)
    assert w.run.ceiling.spent_usd == 0.0
    assert w.run.ceiling.unrecorded_usd == pytest.approx(0.20)
    assert (w.runs() / model / "run-log.jsonl").read_bytes() == before


@pytest.mark.parametrize("during", ["host-close", "final-push"])
def test_a_first_interrupt_during_cleanup_is_recorded_and_anchored(
    world, monkeypatch, during
):
    model = "gpt-6-sol"
    w = world(models=(model,))
    w.run.no_output.update(w.draw_order)
    if during == "host-close":
        host_factory = w.run.host_factory

        def host(folder):
            evidence = host_factory(folder)
            close = evidence.close

            def finish():
                w.run.interrupt(2, None)
                close()

            evidence.close = finish
            return evidence

        w.run.host_factory = host
    else:
        anchor = w.run.anchor
        signalled = []

        def push(wait=False):
            anchor(wait=wait)
            if wait and not signalled:
                signalled.append(True)
                w.run.interrupt(2, None)

        monkeypatch.setattr(w.run, "anchor", push)
    w.execute()
    assert [e["cause"] for e in w.events(model, "stop")] == ["interrupt"]
    assert w.run._interrupted
    assert anchor_problems(w) == []


def test_a_replacement_log_failure_keeps_a_valid_final_history(world, monkeypatch):
    model = "gpt-6-luna"
    w = world(models=(model,))
    sid = w.draw_order[0]
    w.run.no_output.update(w.draw_order[1:])
    lanes = w.run.lanes[model]
    label = lanes.orders[sid][0]
    w.provider.specs = {
        (model, label, sid, 1): {
            "status": "provider_error",
            "error": "RateLimitError: a test",
        }
    }
    write, failed = lanes.write_line, []

    def broken(line, name="run-log.jsonl"):
        if line.get("arm") == label and line.get("attempt") == 1 and not failed:
            failed.append(line)
            raise OSError("the replaced attempt's log write failed")
        write(line, name)

    monkeypatch.setattr(lanes, "write_line", broken)
    w.execute()
    rec = json.loads((w.folder(model, label) / f"{sid}.json").read_text())
    assert rec["attempts"] == []
    assert w.provider.count[(model, label, sid)] == 1
    logged = [x for x in w.attempts(model) if x["arm"] == label]
    assert len(logged) == 1
    assert all(
        logged[0][key] == value for key, value in failed[0].items() if key != "sha256"
    )
    assert logged[0]["sha256"] == cr.sha256_file(w.folder(model, label) / f"{sid}.json")
    assert run_problems(w) == []


def test_a_supervision_error_drains_active_lanes_before_final_anchor(
    world, monkeypatch
):
    model = "gpt-6-sol"
    w = world(models=(model,))
    w.run.no_output.update(w.draw_order[1:])
    started, returned = threading.Event(), threading.Event()
    converse, watch = w.run.converse, w.run.watch
    failed = []

    def request(*args):
        started.set()
        assert w.run._failed.wait(10)
        rec = converse(*args)
        returned.set()
        return rec

    def broken_watch(anchor=True):
        if started.is_set() and not failed:
            failed.append(True)
            raise OSError("supervision failed while a request was active")
        watch(anchor=anchor)

    w.run.converse = request
    monkeypatch.setattr(w.run, "watch", broken_watch)
    with pytest.raises(OSError, match="supervision failed"):
        w.execute()
    assert returned.is_set()
    assert len(w.attempts(model)) == 1
    assert w.lines(model)[-1]["cause"] == "runner-error"
    assert w.run.ceiling.spent_usd == pytest.approx(1.0 + COST)
    assert anchor_problems(w) == []
    assert run_problems(w) == []


def test_manifest_refuses_a_failed_checkout_status(world, monkeypatch):
    """Each manifest records git_dirty from a status read of the runner
    checkout. A read that fails raises in the startup loop's write, after the
    setup-start lines and before any paid call, so no manifest records it as a
    clean tree."""
    w = world(models=("gpt-6-luna",))
    lanes = w.run.lanes["gpt-6-luna"]
    control = lanes.manifest()
    assert len(control["git_head"]) == 40 and type(control["git_dirty"]) is bool, (
        f"a manifest records the runner checkout's Git state control rule: {control}"
    )
    for name, value in FAILED_STATUS_CONFIG.items():
        monkeypatch.setenv(name, value)
    stamp = time.strftime("%Y-%m-%dT%H%M%SZ", time.gmtime())
    try:
        # The startup loop's write, as Run.execute makes it.
        cr.write_json(
            lanes.folder / f"manifest-{stamp}.json", lanes.manifest(), indent=2
        )
    except ValueError as error:
        refused = str(error)
    else:
        refused = None
    written = sorted(path.name for path in lanes.folder.glob("manifest-*.json"))
    assert (
        refused is not None
        and f"git status --porcelain in {pilot.ROOT} failed (exit " in refused
        and "status.showuntrackedfiles" in refused
        and written == []
    ), (
        "a manifest never records a failed status read as clean rule: "
        f"{refused!r}, {written}"
    )


def final_push_world(
    world, monkeypatch, fail_all=False, models=("gpt-6-luna",), kind="calculator"
):
    """A run with no periodic pushes, whose first final push fails."""
    w = world(kind=kind, models=models)
    w.run.no_output.update(w.draw_order)
    monkeypatch.setattr(w.run, "anchor_due", lambda: False)
    monkeypatch.setattr(cr, "ANCHOR_RETRY", 0.013)
    script = w.tmp / "retrying-anchor.py"
    script.write_text(
        "import shutil, sys\n"
        "from pathlib import Path\n"
        "folder = Path(sys.argv[1])\n"
        "counter = folder / 'push-count'\n"
        "n = int(counter.read_text()) + 1 if counter.exists() else 1\n"
        "counter.write_text(str(n))\n"
        "shutil.copyfile(sys.argv[3], folder / f'pushed-{n}.jsonl')\n"
        "raise SystemExit(1 if n == 1 or sys.argv[2] == '1' else 0)\n"
    )
    w.design["anchor_command"] = [
        sys.executable,
        str(script),
        str(w.tmp),
        str(int(fail_all)),
    ]
    return w


@pytest.mark.parametrize("fail_all", [False, True], ids=["then-success", "all-fail"])
def test_the_final_push_is_retried_until_success_or_three_tries(
    world, monkeypatch, fail_all
):
    """Final retries stop at the first success, or after three failures."""
    w = final_push_world(world, monkeypatch, fail_all=fail_all)
    w.execute()
    anchors = [
        json.loads(x) for x in (w.runs() / "anchors.jsonl").read_text().splitlines()
    ]
    pushes = [
        json.loads(x)
        for x in (w.runs() / "anchor-pushes.jsonl").read_text().splitlines()
    ]
    expected = 3 if fail_all else 2
    assert cr.FINAL_PUSH_TRIES == 3
    assert len(pushes) == len(anchors) == expected
    assert [row["outcome"] for row in pushes] == (
        ["failed"] * 3 if fail_all else ["failed", "success"]
    )
    final = (w.runs() / "anchors.jsonl").read_bytes()
    assert (w.tmp / f"pushed-{expected}.jsonl").read_bytes() == final
    assert pushes[-1]["anchor"] == cr.line_sha(final.decode().splitlines()[-1])
    assert pushes[-1]["anchor_time"] == anchors[-1]["time"]
    assert all(a["models"] == anchors[0]["models"] for a in anchors)
    assert all(a["host-log.jsonl"] == anchors[0]["host-log.jsonl"] for a in anchors)
    assert all(a["time"] < b["time"] for a, b in zip(anchors, anchors[1:]))


RECORD_GAP_CASES = (
    "then-success",
    "final-push-all-fail",
    "household",
    "lane",
    "unresolved",
    "in-flight-cleanup",
)


@pytest.mark.parametrize("case", RECORD_GAP_CASES)
def test_main_exits_nonzero_when_the_record_is_incomplete(
    world, tmp_path, monkeypatch, capsys, case
):
    """A stage that ends with its record incomplete exits 1 and names each gap
    (lead's call 4): a runner-error stop, a final push that never succeeded,
    or a household's in-flight record left behind. A complete record exits 0.
    Each failing case plants one gap and must list only that kind."""
    from types import SimpleNamespace

    rule = "a stage with an incomplete record exits nonzero and names it rule"
    model = "gpt-6-luna"
    if case in ("then-success", "final-push-all-fail"):
        w = final_push_world(world, monkeypatch, fail_all=case == "final-push-all-fail")
    else:
        w = world(models=(model,))
    if case == "household":
        write = cr.write_json

        def broken(path, payload, indent=1):
            """An in-flight save after the paid call fails."""
            if "in-flight" in Path(path).parts:
                raise OSError("a planted in-flight save failure")
            return write(path, payload, indent)

        monkeypatch.setattr(cr, "write_json", broken)
    elif case == "lane":

        def admit(self, sid, lane):
            """A runner defect in a lane, outside any household."""
            raise RuntimeError("a planted lane error")

        monkeypatch.setattr(cr.Lanes, "admit", admit)
    elif case == "unresolved":
        close = cr.Ceiling.close
        pending = {
            "lanes": w.run.lanes[model],
            "household": w.draw_order[0],
            "arm": "pe",
            "attempt": 1,
            "spend": SimpleNamespace(spent_usd=0.0, late_usd=0.0),
        }

        def unresolved(self, items=None):
            """The ledger closes with one synthetic request unresolved."""
            close(self, items)
            return [pending]

        monkeypatch.setattr(cr.Ceiling, "close", unresolved)
    elif case == "in-flight-cleanup":
        rmtree = cr.shutil.rmtree

        def keep_in_flight(path, *args, **kwargs):
            """The success path's removal of a household's in-flight folder
            does nothing; every other removal is real."""
            if "in-flight" in Path(path).parts:
                return None
            return rmtree(path, *args, **kwargs)

        monkeypatch.setattr(cr.shutil, "rmtree", keep_in_flight)
    path = tmp_path / "record-gap-design.json"
    path.write_text(json.dumps(w.design))

    def plan(design, *, design_sha256):
        w.run.design_sha256 = design_sha256
        return w.run

    monkeypatch.setattr(cr, "preflight", lambda *args: [])
    monkeypatch.setattr(pilot, "_require_engine", lambda _: None)
    monkeypatch.setattr(cr, "Run", plan)
    monkeypatch.setattr(cr.signal, "signal", lambda *_: None)
    capsys.readouterr()  # the world's setup output, before main's
    status = cr.main(["run", str(path)])
    output = capsys.readouterr().out
    lines = output.splitlines()
    header = "The stage ended with its record incomplete:"
    gaps = lines[lines.index(header) + 1 :] if header in lines else None
    expected_status = 0 if case == "then-success" else 1
    if case == "then-success":
        expected = None
    elif case == "final-push-all-fail":
        expected = [
            "- no successful final anchor push was recorded (last outcome "
            "failed): the analysis records that as a deviation, and a web "
            "stage can't start on a calculator stage without it (see "
            "anchor-pushes.jsonl)"
        ]
    elif case == "in-flight-cleanup":
        left = sorted(p.name for p in (w.runs() / model / "in-flight").iterdir())
        assert left, f"{rule}: the planted cleanup failure left no in-flight entry"
        expected = [
            f"- {model}: in-flight still holds {', '.join(left)}; "
            "a household's in-flight record was not cleared"
        ]
    else:
        stops = [
            e["reason"]
            for e in w.events(model, "stop")
            if e.get("cause") == "runner-error"
        ]
        assert stops, f"{rule}: the planted {case} fault made no runner-error stop"
        expected = sorted(f"- a runner-error stop: {reason}" for reason in stops)
        gaps = sorted(gaps) if gaps is not None else None
    assert (status, gaps) == (expected_status, expected), (
        f"{rule}: {case}: main gave {status}, output {output!r}"
    )


def main_with_record_stubs(w, tmp_path, monkeypatch, capsys, kind):
    """`cr.main` on the world's design with item 24's stubs, and for a web
    stage `web_preflight`'s too: a plain web world has no linked calculator
    stage, which main's recheck under the lock reads. Its status, the gap
    lines it printed (None without the incomplete-record header) and its
    output."""
    path = tmp_path / "unwritten-record-design.json"
    path.write_text(json.dumps(w.design))

    def plan(design, *, design_sha256):
        w.run.design_sha256 = design_sha256
        return w.run

    monkeypatch.setattr(cr, "preflight", lambda *args: [])
    monkeypatch.setattr(pilot, "_require_engine", lambda _: None)
    if kind == "web":
        monkeypatch.setattr(cr, "web_preflight", lambda design: [])
    monkeypatch.setattr(cr, "Run", plan)
    monkeypatch.setattr(cr.signal, "signal", lambda *_: None)
    capsys.readouterr()  # the world's setup output, before main's
    status = cr.main(["run", str(path)])
    output = capsys.readouterr().out
    lines = output.splitlines()
    header = "The stage ended with its record incomplete:"
    gaps = lines[lines.index(header) + 1 :] if header in lines else None
    return status, gaps, output


UNWRITTEN_RECORD_CASES = (
    "host-power-timeout",
    "host-guard-unreadable",
    "host-close-skipped",
    "host-log-torn-row",
    "host-log-uncounted-row",
    "host-log-no-pressure",
    "host-meta-not-closed",
    "host-excerpt-eio",
    "host-excerpt-eacces",
    "host-guard-excerpt-changed",
    "host-power-excerpt-changed",
    "host-meta-changed",
    "host-error-stat-eio",
    "host-log-stat-eio",
    "host-error-unreadable",
    "stop-event-ceiling",
    "stop-event-interrupt",
)


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("case", UNWRITTEN_RECORD_CASES)
def test_main_names_every_unwritten_record(
    world, tmp_path, monkeypatch, capsys, case, kind
):
    """A stage that ends missing any record the runner writes and the report
    requires exits 1 and names each, whatever caused it (lead's call 4, item
    36): a host record missing, unreadable, changed since close wrote it or
    not as the report's host rules read it, and a stop event whose run-log
    append failed. Each case plants one fault in a run whose final push
    succeeds and must list only its own lines."""
    rule = "a stage exits nonzero naming every record it failed to write rule"
    model = "gpt-6-luna"
    w = final_push_world(world, monkeypatch, kind=kind)
    monkeypatch.setattr(cr, "READ_WAIT", 0)
    real_close = cr.HostLog.close
    read = cr.Path.read_bytes
    real_stat = cr.os.stat
    not_written = [
        f"- host/{name} was not written; the report reads it as host evidence"
        for name in ("clamshell-guard.log", "pmset.log")
    ]
    could_not_read = "- the host evidence could not be read at close: "

    def wrap_close(before=None, after=None):
        """HostLog.close with a plant before or after the real close."""

        def close(self):
            if before is not None:
                before(self)
            real_close(self)
            if after is not None:
                after(self)

        monkeypatch.setattr(cr.HostLog, "close", close)

    def fail_reads(name, error):
        """Path.read_bytes raising `error` for `name`; every other read is
        real."""

        def failing(self):
            if self.name == name:
                raise error
            return read(self)

        monkeypatch.setattr(cr.Path, "read_bytes", failing)

    def fail_event_once(event, cause, error):
        """The lane's run-log append raising `error` once, for its first line
        of this event and cause; every other line is written."""
        lanes = w.run.lanes[model]
        write = lanes.write_line
        failed = []

        def broken(line, name="run-log.jsonl"):
            if line.get("event") == event and line.get("cause") == cause:
                if not failed:
                    failed.append(line)
                    raise error
            return write(line, name)

        monkeypatch.setattr(lanes, "write_line", broken)

    def rewrite(name, data):
        """Bytes written over a host record after the real close."""

        def after(self):
            (self.folder / name).write_bytes(data)

        return after

    if case in ("host-power-timeout", "host-error-unreadable"):
        timeout = subprocess.TimeoutExpired(["pmset", "-g", "log"], 5)

        def timed_out():
            raise timeout

        def hung_power(self):
            self._read_power = timed_out

        wrap_close(before=hung_power)
        expected = not_written + [
            f"{could_not_read}the guard's or the power log: TimeoutExpired: {timeout}"
        ]
        if case == "host-error-unreadable":
            fail_reads(
                "host-error.txt",
                OSError(errno.EIO, "a planted host-error read failure"),
            )
            expected = not_written + [
                f"{could_not_read}host/host-error.txt cannot be read: OSError: "
                "[Errno 5] a planted host-error read failure"
            ]
    elif case == "host-guard-unreadable":
        denied = PermissionError(errno.EACCES, "a planted guard log permission failure")

        def unreadable():
            raise denied

        def unreadable_guard(self):
            self._read_guard = unreadable

        wrap_close(before=unreadable_guard)
        expected = not_written + [
            f"{could_not_read}the guard's or the power log: PermissionError: {denied}"
        ]
    elif case == "host-close-skipped":

        def skipped(self):
            """close's stop, join, end and metadata, then a return: no last
            sample, no excerpts and nothing logged."""
            self._stop.set()
            self._thread.join(timeout=self.interval + 10)
            with self._cond:
                self.end = cr.clock()
            self._write_meta()

        monkeypatch.setattr(cr.HostLog, "close", skipped)
        expected = not_written
    elif case == "host-log-torn-row":
        real_open = cr.Path.open
        torn = []

        class Torn:
            """A host-log append that writes half its row, then fails."""

            def __init__(self, handle):
                self.handle = handle

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.handle.close()
                return False

            def write(self, text):
                self.handle.write(text[: len(text) // 2])
                self.handle.flush()
                raise OSError(errno.ENOSPC, "a planted torn host-log append")

        def tearing(self, mode="r", *args, **kwargs):
            handle = real_open(self, mode, *args, **kwargs)
            if self.name == "host-log.jsonl" and mode == "a" and not torn:
                torn.append(self)
                return Torn(handle)
            return handle

        monkeypatch.setattr(cr.Path, "open", tearing)
        expected = [
            "- host/host-log.jsonl line 1 is not the next row of its hash chain; "
            "the report refuses the host log"
        ]
    elif case == "host-log-uncounted-row":

        def uncounted(self):
            row = {
                "time": time.time(),
                "monotonic": time.monotonic(),
                "load1": 1.0,
                "load5": 2.0,
                "load15": 3.0,
                "pressure": 1,
                "prev": self.heads()["sha256"],
            }
            with (self.folder / "host-log.jsonl").open("a") as handle:
                handle.write(json.dumps(row) + "\n")

        wrap_close(after=uncounted)
        expected = None  # from the sampler's count, after main
    elif case == "host-log-no-pressure":
        w.readers.pressure = None
        monkeypatch.setattr(cr, "SAMPLER_SILENCE", 3600)
        expected = [
            "- host/host-log.jsonl holds no sample with a memory-pressure "
            "reading; the report reads that as no host samples"
        ]
    elif case == "host-meta-not-closed":

        def no_meta(self):
            self._write_meta = lambda: None

        wrap_close(before=no_meta)
        expected = ["- host/host.json is not a closed host record: KeyError: 'end'"]
    elif case == "host-excerpt-eio":
        fail_reads("pmset.log", OSError(errno.EIO, "a planted excerpt read failure"))
        expected = [
            "- host/pmset.log cannot be read: OSError: [Errno 5] a planted "
            "excerpt read failure"
        ]
    elif case == "host-excerpt-eacces":
        fail_reads(
            "clamshell-guard.log",
            PermissionError(errno.EACCES, "a planted excerpt permission failure"),
        )
        expected = [
            "- host/clamshell-guard.log cannot be read: PermissionError: "
            "[Errno 13] a planted excerpt permission failure"
        ]
    elif case == "host-guard-excerpt-changed":
        wrap_close(
            after=rewrite(
                "clamshell-guard.log", b"2026-19-28 10:00:00 [guard] paused pids: 7\n"
            )
        )
        expected = [
            "- host/clamshell-guard.log is not the bytes the runner wrote at "
            "close; the report reads it as host evidence"
        ]
    elif case == "host-power-excerpt-changed":
        wrap_close(
            after=rewrite("pmset.log", b"2026-11-28 10:00:00 -0500 Sleep \x80\t\n")
        )
        expected = [
            "- host/pmset.log is not the bytes the runner wrote at close; the "
            "report reads it as host evidence"
        ]
    elif case == "host-meta-changed":

        def other_zone(self):
            path = self.folder / "host.json"
            meta = json.loads(path.read_text())
            meta["timezone"] = "America/New_Yorl"
            path.write_bytes(json.dumps(meta, indent=1).encode())

        wrap_close(after=other_zone)
        expected = [
            "- host/host.json is not the bytes the runner wrote at close; the "
            "report reads it as host evidence"
        ]
    elif case == "host-error-stat-eio":

        def failing_stat(path, *args, **kwargs):
            if (
                isinstance(path, (str, os.PathLike))
                and Path(path).name == "host-error.txt"
            ):
                raise OSError(errno.EIO, "a planted stat failure")
            return real_stat(path, *args, **kwargs)

        monkeypatch.setattr(cr.os, "stat", failing_stat)
        expected = [
            f"{could_not_read}host/host-error.txt cannot be read: OSError: "
            "[Errno 5] a planted stat failure"
        ]
    elif case == "host-log-stat-eio":
        real_records = type(w.run).incomplete_records
        armed = []

        def arming(self):
            armed.append(True)
            return real_records(self)

        def failing_log_stat(path, *args, **kwargs):
            if (
                armed
                and isinstance(path, (str, os.PathLike))
                and Path(path).name == "host-log.jsonl"
            ):
                raise OSError(errno.EIO, "a planted host-log stat failure")
            return real_stat(path, *args, **kwargs)

        monkeypatch.setattr(type(w.run), "incomplete_records", arming)
        monkeypatch.setattr(cr.os, "stat", failing_log_stat)
        expected = [
            "- host/host-log.jsonl cannot be read: OSError: [Errno 5] a planted "
            "host-log stat failure"
        ]
    elif case == "stop-event-ceiling":
        w.run.ceiling.crossed_at = cr.clock()
        fail_event_once(
            "ceiling", "ceiling", OSError("a planted ceiling event write failure")
        )
        expected = [
            f"- {model}: its ceiling event (ceiling) was not written: OSError: "
            "a planted ceiling event write failure"
        ]
    elif case == "stop-event-interrupt":
        w.run.interrupt(signal.SIGINT, None)
        fail_event_once(
            "stop", "interrupt", OSError("a planted interrupt event write failure")
        )
        expected = [
            f"- {model}: its stop event (interrupt) was not written: OSError: "
            "a planted interrupt event write failure"
        ]
    status, gaps, output = main_with_record_stubs(
        w, tmp_path, monkeypatch, capsys, kind
    )
    if case == "host-log-uncounted-row":
        n = w.run.host.heads()["lines"]
        expected = [
            f"- host/host-log.jsonl's hash chain ({n + 1} lines) does not end at "
            f"the sampler's head ({n} lines); the final anchor's host head will "
            "not match it"
        ]
    gaps = sorted(gaps) if gaps is not None else None
    assert (status, gaps) == (1, sorted(expected)), (
        f"{rule}: {case} ({kind}): main gave {status}, output {output!r}"
    )


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_a_stop_event_s_console_failure_is_no_record_gap(
    world, tmp_path, monkeypatch, capsys, kind
):
    """A console line that fails after its stop event was appended leaves the
    record whole: the stage exits 0 with its one ceiling event (item 36,
    Where 3)."""
    rule = "a stop event's console failure is not a record gap rule"
    model = "gpt-6-luna"
    w = final_push_world(world, monkeypatch, kind=kind)
    w.run.ceiling.crossed_at = cr.clock()
    say = w.run.say
    failed = []

    def broken(text):
        if text.startswith(f"{model}: ceiling (") and not failed:
            failed.append(text)
            raise OSError("a planted console failure")
        return say(text)

    monkeypatch.setattr(w.run, "say", broken)
    status, gaps, output = main_with_record_stubs(
        w, tmp_path, monkeypatch, capsys, kind
    )
    causes = [event.get("cause") for event in w.events(model, "ceiling")]
    assert (status, gaps, len(failed), causes) == (0, None, 1, ["ceiling"]), (
        f"{rule}: {kind}: main gave {status}, output {output!r}, console "
        f"failures {failed}, ceiling events' causes {causes}"
    )


def test_each_final_push_retry_waits_from_the_previous_try_s_end(world, monkeypatch):
    """Each final retry starts at least ANCHOR_RETRY after the prior try ends,
    even when the failed command itself takes time."""
    from types import SimpleNamespace

    w = world(models=("gpt-6-luna",))
    now = [1000.0]
    durations = iter([7.0, 11.0, 5.0])
    monkeypatch.setattr(cr, "clock", lambda: now[0])

    def sleep(seconds):
        """Advance the controlled clock by the requested wait."""
        now[0] += seconds

    def failed_command(*args, **kwargs):
        """A failed anchor command with a controlled, nonzero duration."""

        def communicate(timeout):
            """Finish the command after its planted duration."""
            now[0] += next(durations)
            return "", "controlled push failure"

        return SimpleNamespace(returncode=1, communicate=communicate)

    monkeypatch.setattr(time, "sleep", sleep)
    monkeypatch.setattr(subprocess, "Popen", failed_command)
    w.run.finish()
    pushes = [
        json.loads(x)
        for x in (w.runs() / "anchor-pushes.jsonl").read_text().splitlines()
    ]
    assert len(pushes) == cr.FINAL_PUSH_TRIES == 3
    assert [p["outcome"] for p in pushes] == ["failed"] * 3
    assert [p["ended"] - p["started"] for p in pushes] == [7.0, 11.0, 5.0]
    assert all(
        b["started"] >= a["ended"] + cr.ANCHOR_RETRY for a, b in zip(pushes, pushes[1:])
    )


def test_anchor_environment_drops_python_startup_variables():
    """The anchor command's environment drops every variable Python reads at
    startup and keeps every other one, Git's, ssh's and the proxies' included."""
    python = {
        "PYTHONOPTIMIZE": "2",
        "PYTHONINSPECT": "1",
        "PYTHONPATH": "/synthetic/shadow",
        "PYTHONUSERBASE": "/synthetic/userbase",
        "PYTHONWARNINGS": "error",
        "PYTHONDEVMODE": "1",
        "PYTHONHOME": "/synthetic/no-installation",
        "PYTHONSTARTUP": "/synthetic/startup.py",
        "PYTHON_GIL": "0",
    }
    kept = {
        "PATH": "/synthetic/bin",
        "HOME": "/synthetic/home",
        "SSH_AUTH_SOCK": "synthetic-agent",
        "SSH_ASKPASS": "synthetic-askpass",
        "GIT_ASKPASS": "synthetic-git-askpass",
        "GIT_SSH_COMMAND": "synthetic-ssh",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "url.https://example.invalid/.insteadOf",
        "GIT_CONFIG_VALUE_0": "https://other.invalid/",
        "HTTPS_PROXY": "http://proxy.invalid:3128",
        "LANG": "C.UTF-8",
    }
    environment = cr.Run._anchor_environment({**python, **kept})
    assert not any(key.startswith("PYTHON") for key in environment), (
        "anchor command drops Python startup variables rule"
    )
    assert environment == kept, "anchor command keeps Git and ssh variables rule"


def anchor_command_calls(w, monkeypatch) -> list[dict]:
    """Record the keyword arguments of every start of the design's anchor
    command on a push snapshot; every call still reaches the real Popen."""
    real = subprocess.Popen
    command = [str(x) for x in w.design["anchor_command"]]
    calls: list[dict] = []

    def recorded(args, *rest, **kwargs):
        if (
            isinstance(args, (list, tuple))
            and [str(x) for x in args[: len(command)]] == command
            and len(args) == len(command) + 1
            and str(args[-1]).endswith(".push-snapshot.jsonl")
            and Path(args[-1]).parent == w.runs()
        ):
            calls.append(dict(kwargs))
        return real(args, *rest, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", recorded)
    return calls


def test_anchor_command_starts_with_null_stdin_and_clean_environment(
    world, monkeypatch
):
    """The anchor command starts with standard input from /dev/null and
    without any variable whose name starts with PYTHON, and keeps Git's and
    ssh's."""
    w = world(models=("gpt-6-luna",))
    monkeypatch.setattr(cr, "ANCHOR_RETRY", 0.05)
    monkeypatch.setattr(cr, "ANCHOR_PUSH_TIMEOUT", 10.0)
    calls = anchor_command_calls(w, monkeypatch)
    with monkeypatch.context() as patch:
        patch.setenv("PYTHONOPTIMIZE", "2")
        patch.setenv("PYTHONINSPECT", "1")
        patch.setenv("SSH_AUTH_SOCK", "synthetic-agent")
        patch.setenv("GIT_SSH_COMMAND", "synthetic-ssh")
        w.run.finish()
        expected = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("PYTHON")
        }
    assert calls, "the final anchor push starts the design's anchor command"
    for kwargs in calls:
        stdin, env = kwargs.get("stdin"), kwargs.get("env")
        assert stdin == subprocess.DEVNULL, (
            f"anchor command standard input is /dev/null rule: {stdin!r}"
        )
        assert env is not None and not any(key.startswith("PYTHON") for key in env), (
            "anchor command drops Python startup variables rule"
        )
        assert (
            env.get("SSH_AUTH_SOCK") == "synthetic-agent"
            and env.get("GIT_SSH_COMMAND") == "synthetic-ssh"
            and env == expected
        ), "anchor command keeps Git and ssh variables rule"


INHERITED_PYTHON_SETTINGS = {
    "optimize-2": {"PYTHONOPTIMIZE": "2"},
    "inspect": {"PYTHONINSPECT": "1"},
    "path-sitecustomize": {"PYTHONPATH": "{site}"},
    "warnings-error-encoding": {
        "PYTHONWARNINGS": "error",
        "PYTHONWARNDEFAULTENCODING": "1",
    },
}


@pytest.mark.parametrize(
    "setting", list(INHERITED_PYTHON_SETTINGS), ids=list(INHERITED_PYTHON_SETTINGS)
)
def test_anchor_command_ignores_inherited_python_settings(world, monkeypatch, setting):
    """A Python setting left in the runner's environment can't stop the anchor
    command's own code or replace it: under each, the command runs and exits 0."""
    rule = "anchor command runs its own code under inherited Python settings rule"
    w = world(models=("gpt-6-luna",))
    helper, marker = w.tmp / "docstring-anchor.py", w.tmp / "anchor-marker.txt"
    helper.write_text(
        '"""A fake anchor helper that reads its own docstring.\n'
        "\n"
        'It appends that first paragraph to its marker file and exits 0."""\n'
        "import sys\n"
        "\n"
        "summary = __doc__.split('\\n\\n')[0]\n"
        "with open(sys.argv[1], 'a') as handle:\n"
        "    handle.write(summary + '\\n')\n"
        "sys.exit(0)\n"
    )
    site = w.tmp / "inherited-site"
    site.mkdir()
    (site / "sitecustomize.py").write_text("import os\n\nos._exit(0)\n")
    w.design["anchor_command"] = [sys.executable, str(helper), str(marker)]
    monkeypatch.setattr(cr, "ANCHOR_RETRY", 0.05)
    monkeypatch.setattr(cr, "ANCHOR_PUSH_TIMEOUT", 10.0)
    with monkeypatch.context() as patch:
        for key, value in INHERITED_PYTHON_SETTINGS[setting].items():
            patch.setenv(key, value.format(site=site))
        w.run.finish()
    pushes = [
        json.loads(x)
        for x in (w.runs() / "anchor-pushes.jsonl").read_text().splitlines()
    ]
    outcomes = [(p["outcome"], p["returncode"], p["output"]) for p in pushes]
    assert pushes and all(p["outcome"] == "success" for p in pushes), (
        f"{rule}: {outcomes}"
    )
    summary = "A fake anchor helper that reads its own docstring."
    assert marker.is_file() and marker.read_text().splitlines() == [summary] * len(
        pushes
    ), f"{rule}: the helper's own code did not run: {outcomes}"


def test_a_first_signal_during_final_push_retries_is_logged_and_anchored(
    world, monkeypatch
):
    """A first signal during the retry wait is covered by the last push."""
    w = final_push_world(world, monkeypatch, models=("gpt-6-luna", "gpt-6-sol"))
    sleep, delivered = time.sleep, []

    def during_retry(seconds):
        if seconds == cr.ANCHOR_RETRY and not delivered:
            delivered.append(True)
            w.run.interrupt(signal.SIGTERM, None)
        sleep(seconds)

    monkeypatch.setattr(time, "sleep", during_retry)
    w.execute()
    assert delivered and w.run._interrupted
    anchors = [
        json.loads(x) for x in (w.runs() / "anchors.jsonl").read_text().splitlines()
    ]
    pushes = [
        json.loads(x)
        for x in (w.runs() / "anchor-pushes.jsonl").read_text().splitlines()
    ]
    assert [row["outcome"] for row in pushes] == ["failed", "success", "success"]
    for model in w.models:
        assert [row["cause"] for row in w.events(model, "stop")] == ["interrupt"]
        assert (
            anchors[-1]["models"][model]["run-log.jsonl"]
            == (w.run.lanes[model].heads()["run-log.jsonl"])
        )
        assert anchors[-2]["models"][model]["run-log.jsonl"]["lines"] == (
            len(w.lines(model)) - 1
        )
    assert (w.tmp / "pushed-3.jsonl").read_bytes() == (
        w.runs() / "anchors.jsonl"
    ).read_bytes()


def test_a_second_signal_during_final_push_retries_exits_at_once(world, monkeypatch):
    """The retry wait leaves the second signal's immediate exit intact."""
    w = final_push_world(world, monkeypatch)
    sleep, delivered = time.sleep, []

    def exit_now(code):
        raise SystemExit(code)

    def during_retry(seconds):
        if seconds == cr.ANCHOR_RETRY and not delivered:
            delivered.append(True)
            w.run.interrupt(signal.SIGINT, None)
            w.run.interrupt(signal.SIGTERM, None)
        sleep(seconds)

    monkeypatch.setattr(os, "_exit", exit_now)
    monkeypatch.setattr(time, "sleep", during_retry)
    with pytest.raises(SystemExit) as stopped:
        w.execute()
    assert stopped.value.code == 130 and delivered
    assert len((w.runs() / "anchor-pushes.jsonl").read_text().splitlines()) == 1
    assert all(not w.events(model, "stop") for model in w.models)


def test_a_signal_at_the_final_ignore_hook_is_logged_and_anchored(world, monkeypatch):
    """A signal between the last ordinary check and SIG_IGN is not lost."""
    w = world(models=("gpt-6-luna", "gpt-6-sol"))
    w.run.no_output.update(w.draw_order)
    monkeypatch.setattr(w.run, "anchor_due", lambda: False)
    ignore = w.run._ignore_signals
    ignored, delivered = [], []
    monkeypatch.setattr(
        signal, "signal", lambda signum, handler: ignored.append((signum, handler))
    )

    def at_end():
        if not delivered:
            delivered.append(True)
            w.run.interrupt(signal.SIGTERM, None)
        ignore()

    monkeypatch.setattr(w.run, "_ignore_signals", at_end)
    w.execute()
    assert delivered and w.run._interrupted
    assert (signal.SIGINT, signal.SIG_IGN) in ignored
    assert (signal.SIGTERM, signal.SIG_IGN) in ignored
    for model in w.models:
        stops = w.events(model, "stop")
        assert len(stops) == 1 and stops[0]["cause"] == "interrupt"
        assert stops[0]["reason"] == f"operator stop (signal {signal.SIGTERM})"
    assert anchor_problems(w) == []


def test_a_final_push_log_failure_is_stopped_and_locally_anchored(world, monkeypatch):
    model = "gpt-6-sol"
    w = world(models=(model,))
    w.run.no_output.update(w.draw_order)
    push = w.run._push_anchor

    def broken(head, anchor_time):
        if w.run.host.end is not None:
            with w.run._pushing:
                w.run._push_error = OSError("the final push outcome cannot be written")
        else:
            push(head, anchor_time)

    monkeypatch.setattr(w.run, "_push_anchor", broken)
    with pytest.raises(OSError, match="push outcome could not be recorded"):
        w.execute()
    assert w.events(model, "stop")[-1]["cause"] == "runner-error"
    last = json.loads((w.runs() / "anchors.jsonl").read_text().splitlines()[-1])
    assert last["models"][model]["run-log.jsonl"]["lines"] == len(w.lines(model))
    assert last["host-log.jsonl"] == w.run.host.heads()


# r5e item 32c (r8 tests 5): a treatment pin that names no commit fails in a
# full checkout. Only a shallow checkout, which may lack the commit, skips.
TREATMENT_PIN_RULE = "a mistyped treatment pin fails in a full checkout rule"
TREATMENT_PIN_SHALLOW_SKIP = "this shallow checkout may lack the treatment commit"


def _treatment_pin_problem(root, commit):
    """None when `commit` is 40 lowercase hex digits that name a commit in the
    checkout at `root`. A pin of any other form gets a failure message. A
    40-digit pin that names no commit gets TREATMENT_PIN_SHALLOW_SKIP, a skip
    reason, only when the checkout is shallow, and a failure message
    otherwise."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        return f"the treatment pin must be 40 lowercase hex digits: {commit!r}"
    git = ["git", "-C", str(root)]
    found = subprocess.run(
        [*git, "cat-file", "-e", f"{commit}^{{commit}}"],
        capture_output=True,
        text=True,
    )
    if found.returncode == 0:
        return None
    pin_checkout_shallow = subprocess.run(
        [*git, "rev-parse", "--is-shallow-repository"],
        capture_output=True,
        text=True,
    )
    if pin_checkout_shallow.stdout.strip() == "true":
        return TREATMENT_PIN_SHALLOW_SKIP
    detail = found.stderr.strip() or f"git exited {found.returncode}"
    return f"the treatment pin {commit} names no commit in {root}: {detail}"


def test_the_treatment_code_is_the_treatment_commits():
    """The preflight refuses a run whose treatment code differs from the
    treatment commit's, so this fails in CI first, while the confirmatory run
    is pending. It comes out after that run, before v2-microcosm-batches
    reaches main, where it would fail every unrelated change to policybench/
    (#249, reply 6596821678). It skips only in a shallow checkout; in a full
    one, a short pin or one that names no commit fails before the diff."""
    root = Path(cr.__file__).resolve().parents[1]
    problem = _treatment_pin_problem(root, cr.TREATMENT_COMMIT)
    if problem == TREATMENT_PIN_SHALLOW_SKIP:
        pytest.skip(problem)
    assert problem is None, f"{TREATMENT_PIN_RULE}: {problem}"
    git = ["git", "-C", str(root)]
    changed = subprocess.run(
        [
            *git,
            "diff",
            "--quiet",
            cr.TREATMENT_COMMIT,
            "HEAD",
            "--",
            *cr.TREATMENT_PATHS,
        ]
    ).returncode
    assert changed == 0, (
        "move TREATMENT_COMMIT to the last commit that touches TREATMENT_PATHS"
    )


# r5f item 39 (r9 code 5): every file HEAD tracks holds HEAD's blob, whatever
# the index's flags or status settings say; no untracked file an import could
# load lies in the checkout; and the runner and its tool workers compile the
# checkout's source, reading no cached bytecode.
CHECKOUT_BYTES_RULE = "the runner checkout's bytes are its commit's blobs rule"
UNTRACKED_IMPORTABLE_RULE = (
    "the runner checkout holds no untracked importable file rule"
)
CACHED_BYTECODE_RULE = (
    "the runner and its tool workers compile the checkout's source rule"
)
WORKER_CACHE_PREFIX_RULE = "the runner's tool workers compile their source rule"


def byte_check_git(repo, *args):
    """One Git command in a synthetic byte-check repository. It reads no
    global or system config (anchor_setup_environment), runs no hook, signs
    nothing and commits under a fixed fixture identity, so no host setting
    changes what the repository holds."""
    return subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Byte check fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        check=True,
        capture_output=True,
        env=anchor_setup_environment(),
    )


def byte_check_repository(repo, files, before_commit=None):
    """A repository at `repo` with one commit of `files` (path to bytes),
    made with no template. `before_commit(repo)` runs after `git init`, before
    the files are added."""
    repo.mkdir()
    byte_check_git(repo, "init", "--quiet", "--template=")
    if before_commit is not None:
        before_commit(repo)
    for name, data in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_bytes(data)
    byte_check_git(repo, "add", "--", *files)
    byte_check_git(repo, "commit", "--quiet", "-m", "Synthetic byte-check commit.")
    return repo


BYTE_CHECK_FILES = {
    "README.md": b"Synthetic byte-check repository.\n",
    "scripts/a.py": b'NAME = "committed"\n',
    "scripts/school_meal_state_records.json": b'{"records": []}\n',
}

BYTE_CHECK_EDITS = {
    "treatment-data": "scripts/school_meal_state_records.json",
    "assume-unchanged": "scripts/a.py",
    "skip-worktree": "scripts/a.py",
    "ignore-stat": "scripts/a.py",
    "status-sees-it": "scripts/a.py",
    "clean": None,
}


@pytest.mark.parametrize("route", list(BYTE_CHECK_EDITS))
def test_checkout_byte_problems_names_edited_tracked_files(tmp_path, route):
    """An edit the index hides (assume-unchanged, skip-worktree or
    core.ignoreStat), or one status lists, is a differing tracked file; the
    flagged routes show status reading clean where the byte check doesn't."""

    def ignore_stat(repo):
        byte_check_git(repo, "config", "core.ignoreStat", "true")

    repo = byte_check_repository(
        tmp_path / "repo",
        BYTE_CHECK_FILES,
        before_commit=ignore_stat if route == "ignore-stat" else None,
    )
    edited = BYTE_CHECK_EDITS[route]
    if route in ("treatment-data", "assume-unchanged"):
        byte_check_git(repo, "update-index", "--assume-unchanged", "--", edited)
    elif route == "skip-worktree":
        byte_check_git(repo, "update-index", "--skip-worktree", "--", edited)
    if edited is not None:
        (repo / edited).write_bytes(BYTE_CHECK_FILES[edited] + b"# edited\n")
    status = byte_check_git(repo, "status", "--porcelain").stdout
    problems = cr.checkout_byte_problems(repo, modules={})
    if edited is None:
        assert problems == [], f"{CHECKOUT_BYTES_RULE}: clean control: {problems}"
        return
    assert any(
        line.startswith("the runner checkout's bytes differ from HEAD's")
        and edited in line
        for line in problems
    ), f"{CHECKOUT_BYTES_RULE}: {route} edit of {edited} is named: {problems}"
    if route != "status-sees-it":
        assert status == b"", (
            f"{CHECKOUT_BYTES_RULE}: the {route} route hides the edit from "
            f"status: {status!r}"
        )


@pytest.mark.parametrize("route", ["shadow", "link-alias", "linked-launch"])
def test_checkout_byte_problems_names_untracked_loaded_modules(tmp_path, route):
    """A loaded module whose file lies under the checkout, by its path with
    links unresolved or else by its resolved path, must be a file HEAD
    tracks; a launch through a link to the checkout checks its modules under
    the root and raises nothing."""
    from types import SimpleNamespace

    repo = byte_check_repository(tmp_path / "repo", BYTE_CHECK_FILES)
    if route == "shadow":
        (repo / "scripts" / "shadow.py").write_bytes(b'NAME = "shadow"\n')
        name = "shadow"
        file = repo / "scripts" / "shadow.py"
    elif route == "link-alias":
        elsewhere = tmp_path / "elsewhere" / "analysis"
        elsewhere.mkdir(parents=True)
        (elsewhere / "__init__.py").write_bytes(b'NAME = "elsewhere"\n')
        (repo / "pkg").mkdir()
        (repo / "pkg" / "analysis").symlink_to(elsewhere)
        name = "pkg.analysis"
        file = repo / "pkg" / "analysis" / "__init__.py"
    else:
        (tmp_path / "via").symlink_to(repo)
        name = "__main__"
        file = tmp_path / "via" / "scripts" / "a.py"
    modules = {name: SimpleNamespace(__file__=str(file))}
    try:
        problems = cr.checkout_byte_problems(repo, modules=modules)
    except Exception as error:
        problems = [f"raised {type(error).__name__}: {error}"]
    raised = [line for line in problems if line.startswith("raised")]
    loaded = [line for line in problems if line.startswith("the runner loaded ")]
    if route == "linked-launch":
        assert raised == [] and loaded == [], (
            f"{CHECKOUT_BYTES_RULE}: a launch through a link to the checkout "
            f"checks its tracked modules under the root: {problems}"
        )
        return
    assert raised == [] and any(
        line.startswith(f"the runner loaded {name} from ") for line in loaded
    ), f"{CHECKOUT_BYTES_RULE}: the {route} module is named: {problems}"


UNTRACKED_IMPORTABLE_ROUTES = (
    "package-shadow",
    "ignored-extension",
    "link-alias",
    "nested-repository",
    "pycache",
    "notes",
    "clean",
)


@pytest.mark.parametrize("route", UNTRACKED_IMPORTABLE_ROUTES)
def test_checkout_byte_problems_names_untracked_importable_files(tmp_path, route):
    """An untracked file an import could load, an untracked link or a nested
    repository refuses, ignored or hidden from status as it may be; a
    bytecode file under __pycache__ and a file no import loads don't."""
    import importlib.machinery

    repo = byte_check_repository(
        tmp_path / "repo",
        {"pkg/analysis.py": b'NAME = "tracked"\n', ".gitignore": b"*.so\n"},
    )
    expected = None
    if route == "package-shadow":
        (repo / "pkg" / "analysis").mkdir()
        (repo / "pkg" / "analysis" / "__init__.py").write_bytes(b"")
        expected = "pkg/analysis/__init__.py"
    elif route == "ignored-extension":
        expected = "pkg/analysis" + importlib.machinery.EXTENSION_SUFFIXES[0]
        (repo / expected).write_bytes(b"")
        status = byte_check_git(repo, "status", "--porcelain").stdout
        assert status == b"", (
            f"{UNTRACKED_IMPORTABLE_RULE}: status shows no ignored file: {status!r}"
        )
    elif route == "link-alias":
        elsewhere = tmp_path / "elsewhere" / "analysis"
        elsewhere.mkdir(parents=True)
        (elsewhere / "__init__.py").write_bytes(b'NAME = "elsewhere"\n')
        (repo / "pkg" / "analysis").symlink_to(elsewhere)
        byte_check_git(repo, "config", "status.showUntrackedFiles", "no")
        status = byte_check_git(repo, "status", "--porcelain").stdout
        assert status == b"", (
            f"{UNTRACKED_IMPORTABLE_RULE}: status with showUntrackedFiles=no "
            f"lists no link: {status!r}"
        )
        expected = "pkg/analysis"
    elif route == "nested-repository":
        byte_check_repository(
            repo / "pkg" / "analysis", {"__init__.py": b'NAME = "nested"\n'}
        )
        others = byte_check_git(repo, "ls-files", "--others", "-z").stdout
        assert others == b"pkg/analysis/\0", (
            f"{UNTRACKED_IMPORTABLE_RULE}: Git lists a nested repository as its "
            f"folder alone: {others!r}"
        )
        expected = "pkg/analysis/"
    elif route == "pycache":
        cached = repo / "pkg" / "__pycache__"
        cached.mkdir()
        (cached / f"analysis.{sys.implementation.cache_tag}.pyc").write_bytes(b"")
    elif route == "notes":
        (repo / "notes.txt").write_bytes(b"Synthetic notes.\n")
    problems = cr.checkout_byte_problems(repo, modules={})
    holds = [line for line in problems if line.startswith("the runner checkout holds")]
    if expected is None:
        assert holds == [], f"{UNTRACKED_IMPORTABLE_RULE}: {route} control: {problems}"
        return
    assert any(expected in line for line in holds), (
        f"{UNTRACKED_IMPORTABLE_RULE}: the {route} path {expected} is named: {problems}"
    )


BYTECODE_ROUTES = (
    "cached-files",
    "option-only",
    "ignores-environment",
    "writes-on",
    "no-prefix",
    "clean",
)


@pytest.mark.parametrize("route", BYTECODE_ROUTES)
def test_bytecode_problems_requires_a_cache_free_interpreter(
    tmp_path, monkeypatch, route
):
    """The runner starts only with bytecode writes off and an empty cache
    prefix it read from PYTHONPYCACHEPREFIX, so its spawned tool workers,
    which inherit the environment but no -X pycache_prefix, use it too."""
    from types import SimpleNamespace

    empty = tmp_path / "empty"
    empty.mkdir()
    writes_off, ignore_environment = 1, 0
    prefix = variable = str(empty)
    if route == "cached-files":
        holding = tmp_path / "holding"
        holding.mkdir()
        (holding / "m.cpython-312.pyc").write_bytes(b"")
        prefix = variable = str(holding)
    elif route == "option-only":
        variable = None
    elif route == "ignores-environment":
        ignore_environment = 1
    elif route == "writes-on":
        writes_off = 0
    elif route == "no-prefix":
        prefix = variable = None
    if variable is None:
        monkeypatch.delenv("PYTHONPYCACHEPREFIX", raising=False)
    else:
        monkeypatch.setenv("PYTHONPYCACHEPREFIX", variable)
    interpreter = SimpleNamespace(
        flags=SimpleNamespace(
            dont_write_bytecode=writes_off, ignore_environment=ignore_environment
        ),
        pycache_prefix=prefix,
    )
    problems = cr.bytecode_problems(interpreter)
    if route == "clean":
        assert problems == [], f"{CACHED_BYTECODE_RULE}: clean control: {problems}"
        return
    assert len(problems) == 1 and problems[0].startswith(
        "the runner must start with bytecode writes off"
    ), f"{CACHED_BYTECODE_RULE}: {route} refuses: {problems}"


def test_spawned_workers_take_the_cache_prefix_only_from_the_environment(tmp_path):
    """A spawned worker reads a cached .pyc beside its source when the parent's
    prefix came from -X pycache_prefix, and compiles the source when it came
    from PYTHONPYCACHEPREFIX: spawn passes the environment on, not that
    option. It reverts nothing and imports no project code."""
    import importlib.util
    import marshal
    import struct

    mod = tmp_path / "mod"
    mod.mkdir()
    path = mod / "m.py"
    source = b'NAME = "source"\n'
    path.write_bytes(source)
    stamp = path.stat()
    cached = mod / "__pycache__" / f"m.{sys.implementation.cache_tag}.pyc"
    cached.parent.mkdir()
    cached.write_bytes(
        importlib.util.MAGIC_NUMBER
        + struct.pack("<III", 0, int(stamp.st_mtime), len(source))
        + marshal.dumps(compile(b'NAME = "cached"\n', str(path), "exec"))
    )
    empty = tmp_path / "empty"
    empty.mkdir()
    probe = (
        "import multiprocessing as mp\n"
        "if __name__ == '__main__':\n"
        "    p = mp.get_context('spawn').Process(target=exec, "
        "args=('import m; print(m.NAME, flush=True)',))\n"
        "    p.start(); p.join()\n"
    )
    environment = {
        name: value
        for name, value in os.environ.items()
        if name not in ("PYTHONPYCACHEPREFIX", "PYTHONDONTWRITEBYTECODE", "PYTHONPATH")
    }
    option = subprocess.run(
        [sys.executable, "-B", "-X", f"pycache_prefix={empty}", "-c", probe],
        cwd=mod,
        capture_output=True,
        text=True,
        timeout=60,
        env=environment,
    )
    variable = subprocess.run(
        [sys.executable, "-B", "-c", probe],
        cwd=mod,
        capture_output=True,
        text=True,
        timeout=60,
        env={**environment, "PYTHONPYCACHEPREFIX": str(empty)},
    )
    assert option.stdout == "cached\n" and variable.stdout == "source\n", (
        f"{WORKER_CACHE_PREFIX_RULE}: option {option.stdout!r} "
        f"{option.stderr[-400:]!r}, variable {variable.stdout!r} "
        f"{variable.stderr[-400:]!r}"
    )


def test_a_mistyped_treatment_pin_fails_in_a_full_checkout():
    """A typing slip in a pin-move commit fails CI's full checkout and never
    skips it (r8 tests 5): a 40-digit pin that names no commit and a short form
    of the real pin each get a failure message from the pin check. The node
    reads the checkout's shallowness itself, so a pin check that skipped every
    missing commit fails here."""
    root = Path(cr.__file__).resolve().parents[1]
    checkout_is_shallow = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--is-shallow-repository"],
        capture_output=True,
        text=True,
        check=True,
    )
    if checkout_is_shallow.stdout.strip() == "true":
        pytest.skip("a shallow checkout can't tell a mistyped pin from a missing one")
    for pin in ("0" * 39 + "1", cr.TREATMENT_COMMIT[:8]):
        problem = _treatment_pin_problem(root, pin)
        assert problem is not None and problem != TREATMENT_PIN_SHALLOW_SKIP, (
            f"{TREATMENT_PIN_RULE}: the pin {pin!r} gave {problem!r}"
        )


@pytest.mark.parametrize("kind", ["calculator", "web", "linked"])
@pytest.mark.parametrize(
    "field,value", [("schema_hash_exempt", []), ("stated_engine_overrides", {})]
)
def test_preflight_refuses_the_presence_of_each_rehearsal_option(
    world, tmp_path, monkeypatch, kind, field, value
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(
        w, web, tmp_path, "web" if kind == "linked" else kind
    )
    path = Path(web["calculator"]["path"])
    target = json.loads(path.read_text()) if kind == "linked" else design
    target[field] = value
    if kind == "linked":
        relink_calculator(w, design, target)
    prefix = "linked calculator: " if kind == "linked" else ""
    assert cr.preflight(design, models) == [
        prefix + f"the confirmatory design cannot contain the rehearsal option {field}"
    ], "preflight refuses rehearsal-option presence even when its value is empty"


def test_web_preflight_refuses_a_linked_development_root_difference_alone(
    world, tmp_path, monkeypatch
):
    w, design = complete_web_design(world, tmp_path, monkeypatch)
    path = Path(design["calculator"]["path"])
    calculator = json.loads(path.read_text())
    calculator["development_runs"] = str(tmp_path / "other-development-runs")
    synthetic_development_tree(
        Path(calculator["development_runs"]), "calculator", calculator["expected_costs"]
    )
    relink_calculator(w, design, calculator)
    assert cr.preflight(design, cr.WEB_MODELS) == [
        "web and calculator designs differ in development_runs"
    ], "linked calculator and web designs must share their development root"


@pytest.mark.parametrize("kind", ["calculator", "web", "linked"])
@pytest.mark.parametrize("field", ["caps", "reserves"])
def test_preflight_refuses_negative_allocations_even_inside_formula_tolerances(
    world, tmp_path, monkeypatch, kind, field
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(
        w, web, tmp_path, "web" if kind == "linked" else kind
    )
    path = Path(web["calculator"]["path"])
    target = json.loads(path.read_text()) if kind == "linked" else design
    stage = cr.STAGES["calculator" if kind == "linked" else kind]
    model = stage.models[0]
    expected = {m: 1.0 for m in stage.models}
    expected[model] = 0.0
    synthetic_development_tree(Path(target["development_runs"]), stage.kind, expected)
    expected[model] = 1e-20
    target["expected_costs"] = expected
    total = math.fsum(expected.values())
    share = 120 if stage.kind == "web" else 145
    target["caps"] = {m: share * c / total for m, c in expected.items()}
    target["reserves"] = {m: 3 * c / cr.HOUSEHOLDS for m, c in expected.items()}
    # The new projection moves D and the December figures (d2884).
    calculator = target if kind != "web" else json.loads(path.read_text())
    target["december"] = december_block(target, calculator)
    if kind == "linked":
        design["december"] = december_block(design, target)
    prefix = "linked calculator: " if kind == "linked" else ""
    for value, want in (
        (0.0, []),
        (-0.0, []),
        (-0.0001, [prefix + f"{model}: {field} needs a nonnegative allocation"]),
    ):
        target[field][model] = value
        if kind == "linked":
            relink_calculator(w, design, target)
        assert cr.preflight(design, models) == want, (
            "allocations must be nonnegative even inside their formula tolerance; "
            "signed zero is allowed"
        )


@pytest.mark.parametrize("command", ["run", "resume"])
@pytest.mark.parametrize(
    "fault", ["missing", "invalid-json", "null", "list", "no-kind", "bad-kind"]
)
def test_command_line_reports_unreadable_or_nonobject_designs(
    tmp_path, capsys, command, fault
):
    path = tmp_path / "design.json"
    if fault != "missing":
        path.write_text(
            {
                "invalid-json": "{",
                "null": "null",
                "list": "[]",
                "no-kind": "{}",
                "bad-kind": '{"kind": "unregistered"}',
            }[fault]
        )
    argv = [command, str(path)] + (["gpt-6-luna"] if command == "resume" else [])
    raised = None
    try:
        result = cr.main(argv)
    except Exception as error:
        raised = error
        result = None
    output = capsys.readouterr().out
    prefix = "No resume requested" if command == "resume" else "The run cannot start"
    reason = {
        "missing": f"[Errno 2] No such file or directory: {str(path)!r}",
        "invalid-json": (
            "Expecting property name enclosed in double quotes: "
            "line 1 column 2 (char 1)"
        ),
        "null": "the design must be an object",
        "list": "the design must be an object",
        "no-kind": "the design's kind must be calculator or web",
        "bad-kind": "the design's kind must be calculator or web",
    }[fault]
    if fault in ("no-kind", "bad-kind"):
        assert raised is None and result == 1 and output == f"{prefix}: {reason}\n", (
            "command line handles stage selection inside the startup guard rule"
        )
    assert raised is None and result == 1 and output == f"{prefix}: {reason}\n", (
        "the command line reports unreadable JSON and non-object designs "
        "as startup refusals"
    )


@pytest.mark.parametrize("board", ["missing", None])
def test_command_line_prints_preflight_refusals_before_reading_the_board(
    tmp_path, capsys, monkeypatch, board
):
    path = tmp_path / "design.json"
    design = {"kind": "calculator"}
    if board is None:
        design["board"] = None
    path.write_text(json.dumps(design))
    monkeypatch.setattr(
        pilot,
        "_require_engine",
        lambda _: pytest.fail("engine check must follow a successful preflight"),
    )
    raised = None
    try:
        result = cr.main(["run", str(path)])
    except Exception as error:
        raised = error
        result = None
    assert (
        raised is None
        and result == 1
        and "The run cannot start:\n- the design has no" in capsys.readouterr().out
    ), "the command line prints preflight refusals before dependent board reads"


@pytest.mark.parametrize("runs", ["missing", None, "", [], {}])
def test_command_line_resume_refuses_a_design_without_usable_runs(
    tmp_path, capsys, runs
):
    path = tmp_path / "design.json"
    design = {"kind": "calculator"}
    if runs != "missing":
        design["runs"] = runs
    path.write_text(json.dumps(design))
    raised = None
    try:
        result = cr.main(["resume", str(path), "gpt-6-luna"])
    except Exception as error:
        raised = error
        result = None
    assert (
        raised is None
        and result == 1
        and capsys.readouterr().out
        == "No resume requested: the design must name a usable runs folder\n"
    ), "resume reports missing or unusable runs folders as startup refusals"


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_development_projection_refuses_a_fifo_without_blocking(tmp_path, kind):
    stage = cr.STAGES[kind]
    synthetic_development_tree(tmp_path, kind, {model: 1.0 for model in stage.models})
    arm = "web" if kind == "web" else "pe3"
    path = next((tmp_path / stage.models[0] / arm).rglob("*.json"))
    path.unlink()
    os.mkfifo(path)
    done = threading.Event()
    outcome = []

    def read_projection():
        try:
            outcome.append(cr.registered_expected_costs(tmp_path, stage))
        except Exception as error:
            outcome.append(error)
        finally:
            done.set()

    reader = threading.Thread(target=read_projection, daemon=True)
    reader.start()
    finished = done.wait(2)
    if not finished:
        # Release an ordinary blocking open in a reverted reader, so even a
        # failing guard test leaves no stuck reader or pytest process behind.
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
        except OSError:
            descriptor = None
        if descriptor is not None:
            try:
                os.write(descriptor, b'{"totals":{"cost_usd":0}}')
            finally:
                os.close(descriptor)
        reader.join(2)
    assert (
        finished
        and len(outcome) == 1
        and isinstance(outcome[0], ValueError)
        and str(path) in str(outcome[0])
        and "FIFO" in str(outcome[0])
    ), "development record reads refuse FIFO inputs promptly with a path-bearing error"


@pytest.mark.parametrize(
    "inventory,count,linked",
    [
        (inventory, count, linked)
        for inventory, counts in (("cheap", (319, 321)), ("frontier", (9, 11)))
        for count in counts
        for linked in (False, True)
    ]
    + [
        (inventory, count, False)
        for inventory in ("web", "web-pe3")
        for count in (99, 101)
    ],
    ids=[
        f"{inventory}-{count}-{'linked' if linked else 'direct'}"
        for inventory, counts in (("cheap", (319, 321)), ("frontier", (9, 11)))
        for count in counts
        for linked in (False, True)
    ]
    + [
        f"{inventory}-{count}-direct"
        for inventory in ("web", "web-pe3")
        for count in (99, 101)
    ],
)
def test_projection_refuses_missing_and_extra_finals_for_each_inventory(
    world, tmp_path, monkeypatch, inventory, count, linked
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    kind = "web" if inventory.startswith("web") else "calculator"
    design, models = fresh_stage_design(w, web, tmp_path, "web" if linked else kind)
    if inventory == "cheap":
        model, arm, required = cr.CHEAP[0], "pe3", 320
    elif inventory == "frontier":
        model, arm, required = cr.FRONTIER[0], "pe", 10
    else:
        model, arm, required = cr.WEB_MODELS[0], inventory, 100
    folder = Path(design["development_runs"]) / model / arm / "mctest/households"
    if count < required:
        next(folder.glob("*.json")).unlink()
    else:
        source = next(folder.glob("*.json"))
        (folder / "extra-final.json").write_bytes(source.read_bytes())
    problems = cr.preflight(design, models)
    assert (
        len(problems) == 1
        and "expected-cost projection" in problems[0]
        and f"expected {required}" in problems[0]
        and str(count) in problems[0]
        and (not linked or problems[0].startswith("linked calculator: "))
    ), (
        "development projection requires exact cheap, frontier and per-web-arm "
        "final counts, directly and through the link"
    )


@pytest.mark.parametrize("kind", ["calculator", "web", "linked"])
def test_projection_ignores_unregistered_paths(world, tmp_path, monkeypatch, kind):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, models = fresh_stage_design(
        w, web, tmp_path, "web" if kind == "linked" else kind
    )
    root = Path(design["development_runs"])
    decoys = [
        root / cr.CHEAP[0] / "ablX/mctest/households/extra.json",
        root / cr.FRONTIER[0] / "abl-unregistered/mctest/households/extra.json",
        root / cr.CHEAP[0] / "pe3/unregistered-board/households/extra.json",
        root / cr.CHEAP[0] / "pe3/mctest/households/not-json.txt",
        root / cr.CHEAP[0] / "pe3/mctest/households/attempts/extra.json",
        root / cr.WEB_MODELS[0] / "web/unregistered-board/households/extra.json",
        root / cr.WEB_MODELS[0] / "web/mctest/households/not-json.txt",
        root / cr.WEB_MODELS[0] / "web/mctest/households/attempts/extra.json",
        root / cr.WEB_MODELS[0] / "unregistered-arm/mctest/households/extra.json",
    ]
    for path in decoys:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"totals": {"cost_usd": 1e12}}))
    assert cr.preflight(design, models) == [], (
        "development projection ignores populated unregistered arms, boards, "
        "non-JSON files and nested attempts"
    )


@pytest.mark.parametrize("kind", ["calculator", "web", "linked"])
def test_projection_preserves_registered_summation_and_pooling(
    world, tmp_path, monkeypatch, kind
):
    # A changed multiplier must reach this test's independent arithmetic oracle.
    w, web = complete_web_design(world, tmp_path, monkeypatch, validate=False)
    design, models = fresh_stage_design(
        w, web, tmp_path, "web" if kind == "linked" else kind
    )
    link = Path(web["calculator"]["path"])
    target = json.loads(link.read_text()) if kind == "linked" else design
    root = Path(target["development_runs"])

    def replace_inventory(model, arms):
        import shutil

        for existing in (root / model).iterdir():
            if (kind == "web" and existing.name in ("web", "web-pe3")) or (
                kind != "web"
                and (existing.name in ("pe", "pe3") or existing.name.startswith("abl-"))
            ):
                shutil.rmtree(existing)
        for arm, costs in arms:
            # Both boards have nonuniform costs in each web arm.
            for n, cost in enumerate(costs):
                board = "mafree" if kind == "web" and n >= 50 else "mctest"
                path = root / model / arm / board / "households" / f"{n:03}.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"totals": {"cost_usd": cost}}))

    if kind == "web":
        model = cr.WEB_MODELS[0]
        costs = [1e16, 1.0] + [1e-16] * 98
        assert sum(costs) == 1e16 and math.fsum(costs) == 1e16 + 2
        replace_inventory(
            model,
            [("web", costs), ("web-pe3", list(range(1, 101)))],
        )
        # Tiny positive costs move fsum across a rounding tie, including on
        # Python 3.12, whose ordinary sum already compensates simple losses.
        expected = {model: math.fsum([(1e16 + 2) / 100, 5050 / 100]) * 120}
    else:
        cheap, frontier = cr.CHEAP[0], cr.FRONTIER[0]
        costs = [1e16, 1.0] + [1e-16] * 318
        assert sum(costs) == 1e16 and math.fsum(costs) == 1e16 + 2
        replace_inventory(
            cheap,
            [("abl-alpha", costs[:1]), ("abl-beta", costs[1:3]), ("pe3", costs[3:])],
        )
        replace_inventory(frontier, [("pe", list(range(1, 11)))])
        # The registered calculator arithmetic uses ordinary sum and a pooled
        # record mean despite unequal arm sizes of 1, 2 and 317 (320 total).
        expected = {cheap: 1e16 / 320 * 120 * 7, frontier: 55 / 10 * 120 * 2}
    # world uses six households to keep fake end-to-end stages small. Assert
    # the real registered projection with its literal 120 households first.
    stage = cr.STAGES["web" if kind == "web" else "calculator"]
    fake_households = cr.HOUSEHOLDS
    monkeypatch.setattr(cr, "HOUSEHOLDS", 120)
    try:
        got = cr.registered_expected_costs(root, stage)
    finally:
        monkeypatch.setattr(cr, "HOUSEHOLDS", fake_households)
    assert {model: got[model] for model in expected} == expected, (
        "development projections preserve registered sum, fsum, pooled means "
        "and literal 120, 7 and 2 multipliers"
    )
    target["expected_costs"].update(
        {model: cost / 120 * fake_households for model, cost in expected.items()}
    )
    total = math.fsum(target["expected_costs"].values())
    share = 120 if kind == "web" else 145
    target["caps"] = {m: share * c / total for m, c in target["expected_costs"].items()}
    target["reserves"] = {
        m: 3 * c / cr.HOUSEHOLDS for m, c in target["expected_costs"].items()
    }
    # The new projection moves D and the December figures (d2884).
    calculator = json.loads(link.read_text()) if kind == "web" else target
    target["december"] = december_block(target, calculator)
    if kind == "linked":
        design["december"] = december_block(design, target)
        relink_calculator(w, design, target)
    assert cr.preflight(design, models) == [], (
        "development projections preserve registered sum, fsum, pooled means "
        "and literal 120, 7 and 2 multipliers"
    )


REGISTERED_ANCHOR_URL = "https://github.com/PolicyEngine/policybench-v2-anchors.git"
UNREGISTERED_ANCHOR_URL = "https://github.com/example/unregistered.git"


@pytest.fixture
def anchor_git_config(tmp_path, monkeypatch):
    """Git reads the clone's own config and this empty global file, and no
    system, command-line, GIT_CONFIG or repository-local variable unless a
    test adds some."""
    settings = tmp_path / "global.gitconfig"
    settings.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(settings))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in list(os.environ):
        if name in (
            "GIT_CONFIG_SYSTEM",
            "GIT_CONFIG_COUNT",
            "GIT_CONFIG_PARAMETERS",
        ) or name.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")):
            monkeypatch.delenv(name)
    # GIT_CONFIG names the file that a `git config` write without --file
    # changes (tests4).
    monkeypatch.delenv("GIT_CONFIG", raising=False)
    listed = subprocess.run(
        ["git", "rev-parse", "--local-env-vars"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
        env={"PATH": os.environ.get("PATH", ""), "HOME": ""},
    ).stdout.split()
    for repository_variable in listed:
        monkeypatch.delenv(repository_variable, raising=False)
    return settings


@pytest.mark.parametrize("name", ["GIT_CONFIG", "GIT_INDEX_FILE", "GIT_DIR"])
def test_anchor_git_config_drops_inherited_repository_variables(
    tmp_path, monkeypatch, request, name
):
    rule = "anchor Git tests ignore the shell's Git variables rule"
    decoy = tmp_path / f"decoy-{name.lower()}"
    if name == "GIT_CONFIG":
        decoy.write_text("")
    monkeypatch.setenv(name, str(decoy))
    request.getfixturevalue("anchor_git_config")
    with monkeypatch.context() as m:
        m.delenv(name, raising=False)
        clone = synthetic_anchor_clone(tmp_path, "calculator", source_root=tmp_path)
    if name == "GIT_CONFIG":
        config = clone / ".git" / "config"
        result = subprocess.run(
            ["git", "-C", str(clone), "config", "r5f.probe", "yes"],
            capture_output=True,
            text=True,
        )
        config_text = config.read_text()
        decoy_text = decoy.read_text()
        assert (
            result.returncode == 0
            and "[r5f]" in config_text
            and "probe = yes" in config_text
            and decoy_text == ""
        ), (
            f"{rule}: {name} rc {result.returncode}, config {config_text!r}, "
            f"decoy {decoy_text!r}, stderr {result.stderr!r}"
        )
    elif name == "GIT_INDEX_FILE":
        index = clone / ".git" / "index"
        before = index.read_bytes() if index.exists() else None
        (clone / "r5f-probe.txt").write_text("probe\n")
        result = subprocess.run(
            ["git", "-C", str(clone), "add", "r5f-probe.txt"],
            capture_output=True,
            text=True,
        )
        after = index.read_bytes() if index.exists() else None
        assert (
            result.returncode == 0
            and after is not None
            and after != before
            and not decoy.exists()
        ), (
            f"{rule}: {name} rc {result.returncode}, index changed "
            f"{after is not None and after != before}, decoy exists "
            f"{decoy.exists()}, stderr {result.stderr!r}"
        )
    else:
        result = subprocess.run(
            ["git", "-C", str(clone), "rev-parse", "--git-dir"],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0 and result.stdout.strip() == ".git", (
            f"{rule}: {name} rc {result.returncode}, stdout {result.stdout!r}, "
            f"stderr {result.stderr!r}"
        )


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize(
    "origin",
    [
        prefix + "PolicyEngine/policybench-v2-anchors" + suffix
        for prefix in (
            "https://github.com/",
            "git@github.com:",
            "ssh://git@github.com/",
        )
        for suffix in ("", ".git")
    ],
)
def test_anchor_clone_accepts_registered_branch_and_origin(
    tmp_path, anchor_git_config, kind, origin
):
    repo = synthetic_anchor_clone(tmp_path, kind)
    subprocess.run(
        ["git", "-C", str(repo), "remote", "set-url", "origin", origin], check=True
    )
    command = [sys.executable, "anchor.py", "--repo", str(repo)]
    assert cr.anchor_clone_problems(command, cr.STAGES[kind]) == [], (
        "anchor clone registered branch and SSH or HTTPS origin rule"
    )
    command[-2:] = [f"--repo={repo}"]
    assert cr.anchor_clone_problems(command, cr.STAGES[kind]) == [], (
        "anchor clone registered branch and SSH or HTTPS origin rule"
    )


def delete_git_identity_variables(monkeypatch):
    for name in list(os.environ):
        if name == "EMAIL" or name.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_")):
            monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_synthetic_anchor_clones_ignore_host_git_settings(
    tmp_path, monkeypatch, anchor_git_config, kind
):
    """Host-wide settings that would refuse the clone don't reach a fresh
    synthetic clone, so every node built on one answers the same on any host.
    Nor do they take part in building it: a host hook or file-system monitor
    never runs while the fixture makes its source and clone."""
    ignore = tmp_path / "host-ignore"
    ignore.write_text("*.jsonl\n")
    hooks = tmp_path / "host-hooks"
    hooks.mkdir()
    (hooks / "pre-commit").write_text("#!/bin/sh\nexit 1\n")
    (hooks / "pre-commit").chmod(0o755)
    # Hooks that Git runs while it initializes, clones and checks out: each
    # appends its name to a marker and exits 1, which fails that command.
    hook_ran = tmp_path / "host-hook-ran"
    for event in ("post-checkout", "reference-transaction"):
        (hooks / event).write_text(
            f"#!{sys.executable}\n"
            "import sys\n"
            f"with open({str(hook_ran)!r}, 'a') as marker:\n"
            f"    marker.write({event!r} + '\\n')\n"
            "sys.exit(1)\n"
        )
        (hooks / event).chmod(0o755)
    monitor_ran, monitor = tmp_path / "host-monitor-ran", tmp_path / "host-fsmonitor"
    monitor.write_text(
        f"#!{sys.executable}\n"
        "from pathlib import Path\n"
        f"Path({str(monitor_ran)!r}).touch()\n"
    )
    monitor.chmod(0o755)
    anchor_git_config.write_text(
        "[user]\n"
        "\tuseConfigOnly = true\n"
        "[core]\n"
        f"\texcludesFile = {ignore}\n"
        f"\thooksPath = {hooks}\n"
        f"\tfsmonitor = {monitor}\n"
        "[commit]\n"
        "\tgpgsign = true\n"
    )
    delete_git_identity_variables(monkeypatch)
    # A source of this test's own, so its init runs under the host settings too.
    repo = synthetic_anchor_clone(tmp_path, kind, source_root=tmp_path)
    problems = cr.anchor_clone_problems(
        ["anchor", "--repo", str(repo)], cr.STAGES[kind]
    )
    assert problems == [] and not hook_ran.exists() and not monitor_ran.exists(), (
        f"synthetic anchor clones ignore host Git settings rule: {problems}, "
        f"hook ran: {hook_ran.exists()}, monitor ran: {monitor_ran.exists()}"
    )


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize(
    "fault",
    [
        "branch",
        "detached",
        "origin",
        "no-origin",
        "no-repo",
        "two-repos",
        "missing-value",
    ],
)
def test_anchor_clone_refuses_unregistered_metadata(
    tmp_path, anchor_git_config, kind, fault
):
    repo = synthetic_anchor_clone(tmp_path, kind)
    command = [sys.executable, "anchor.py", "--repo", str(repo)]
    expected_ref = {
        "calculator": "refs/heads/anchors/v2-confirmatory",
        "web": "refs/heads/anchors/v2-confirmatory-web",
    }[kind]
    if fault == "branch":
        subprocess.run(
            ["git", "-C", str(repo), "checkout", "--quiet", "-b", "unregistered"],
            check=True,
        )
    elif fault == "detached":
        subprocess.run(
            ["git", "-C", str(repo), "checkout", "--quiet", "--detach"], check=True
        )
    elif fault == "origin":
        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "remote",
                "set-url",
                "origin",
                "https://github.com/example/unregistered.git",
            ],
            check=True,
        )
    elif fault == "no-origin":
        subprocess.run(
            ["git", "-C", str(repo), "remote", "remove", "origin"], check=True
        )
    elif fault == "no-repo":
        command = command[:2]
    elif fault == "two-repos":
        command += [f"--repo={repo}"]
    else:
        command.pop()
    if fault in ("no-repo", "two-repos", "missing-value"):
        expected = "the anchor command must name exactly one --repo clone"
        rule = "anchor command names exactly one repo clone rule"
    elif fault in ("branch", "detached"):
        expected = f"the anchor clone {repo}: checked-out branch must be {expected_ref}"
        rule = "anchor clone registered checked-out stage branch rule"
    else:
        expected = (
            f"the anchor clone {repo}: origin must name "
            "PolicyEngine/policybench-v2-anchors over SSH or HTTPS"
        )
        rule = "anchor clone registered origin rule"
    raised, problems = None, None
    try:
        problems = cr.anchor_clone_problems(command, cr.STAGES[kind])
    except (IndexError, OSError) as error:
        raised = error
    assert raised is None and problems == [expected], rule


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize(
    "route",
    [
        "pushurl",
        "second-pushurl",
        "push-instead-of",
        "instead-of",
        "first-of-two-urls",
        "global-push-instead-of",
        "system-push-instead-of",
        "command-line-pushurl",
        "pushurl-without-url",
    ],
)
def test_anchor_clone_refuses_push_urls_outside_the_registered_repository(
    tmp_path, monkeypatch, anchor_git_config, kind, route
):
    """The anchor command pushes to origin's push URLs as Git resolves them.
    Every route but the last leaves remote.origin.url on the registered
    repository while the push also or only goes to another one; the last
    pushes there but gives origin no fetch URL."""
    repo = synthetic_anchor_clone(tmp_path, kind)

    def git_config(*args):
        subprocess.run(["git", "-C", str(repo), "config", *args], check=True)

    if route == "pushurl":
        git_config("remote.origin.pushurl", UNREGISTERED_ANCHOR_URL)
    elif route == "second-pushurl":
        git_config("--add", "remote.origin.pushurl", REGISTERED_ANCHOR_URL)
        git_config("--add", "remote.origin.pushurl", UNREGISTERED_ANCHOR_URL)
    elif route == "push-instead-of":
        git_config(
            f"url.{UNREGISTERED_ANCHOR_URL}.pushInsteadOf", REGISTERED_ANCHOR_URL
        )
    elif route == "instead-of":
        git_config(f"url.{UNREGISTERED_ANCHOR_URL}.insteadOf", REGISTERED_ANCHOR_URL)
    elif route == "first-of-two-urls":
        git_config("--replace-all", "remote.origin.url", UNREGISTERED_ANCHOR_URL)
        git_config("--add", "remote.origin.url", REGISTERED_ANCHOR_URL)
    elif route == "global-push-instead-of":
        git_config(
            "--file",
            str(anchor_git_config),
            f"url.{UNREGISTERED_ANCHOR_URL}.pushInsteadOf",
            REGISTERED_ANCHOR_URL,
        )
    elif route == "system-push-instead-of":
        system = tmp_path / "system.gitconfig"
        git_config(
            "--file",
            str(system),
            f"url.{UNREGISTERED_ANCHOR_URL}.pushInsteadOf",
            REGISTERED_ANCHOR_URL,
        )
        monkeypatch.delenv("GIT_CONFIG_NOSYSTEM")
        monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(system))
    elif route == "command-line-pushurl":
        monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
        monkeypatch.setenv("GIT_CONFIG_KEY_0", "remote.origin.pushurl")
        monkeypatch.setenv("GIT_CONFIG_VALUE_0", UNREGISTERED_ANCHOR_URL)
    else:
        git_config("--unset-all", "remote.origin.url")
        git_config("remote.origin.pushurl", REGISTERED_ANCHOR_URL)
    configured = subprocess.run(
        ["git", "-C", str(repo), "config", "--get", "remote.origin.url"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert configured == (
        "" if route == "pushurl-without-url" else REGISTERED_ANCHOR_URL
    ), "each route keeps the configured origin URL, so it alone cannot refuse"
    assert cr.anchor_clone_problems(
        ["anchor", "--repo", str(repo)], cr.STAGES[kind]
    ) == [
        f"the anchor clone {repo}: origin must name "
        "PolicyEngine/policybench-v2-anchors over SSH or HTTPS"
    ], "anchor clone push and fetch URLs name the registered repository rule"


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize(
    "route",
    [
        "ssh-pushurl",
        "global-ssh-push-instead-of",
        "global-ssh-instead-of",
        "pushurl-overrides-push-instead-of",
    ],
)
def test_anchor_clone_accepts_push_urls_that_resolve_to_the_registered_repository(
    tmp_path, anchor_git_config, kind, route
):
    """Rewrites and push URLs that still reach only the registered repository
    pass; the last route works because Git ignores pushInsteadOf for a remote
    with an explicit pushurl."""
    repo = synthetic_anchor_clone(tmp_path, kind)

    def git_config(*args):
        subprocess.run(["git", "-C", str(repo), "config", *args], check=True)

    if route == "ssh-pushurl":
        git_config(
            "remote.origin.pushurl",
            "git@github.com:PolicyEngine/policybench-v2-anchors.git",
        )
    elif route == "global-ssh-push-instead-of":
        git_config(
            "--file",
            str(anchor_git_config),
            "url.git@github.com:.pushInsteadOf",
            "https://github.com/",
        )
    elif route == "global-ssh-instead-of":
        git_config(
            "--file",
            str(anchor_git_config),
            "url.git@github.com:.insteadOf",
            "https://github.com/",
        )
    else:
        git_config("remote.origin.pushurl", REGISTERED_ANCHOR_URL)
        git_config(
            f"url.{UNREGISTERED_ANCHOR_URL}.pushInsteadOf", REGISTERED_ANCHOR_URL
        )
    assert (
        cr.anchor_clone_problems(["anchor", "--repo", str(repo)], cr.STAGES[kind]) == []
    ), "anchor clone push and fetch URLs name the registered repository rule"


def test_anchor_clone_refuses_an_empty_url_listing(
    tmp_path, monkeypatch, anchor_git_config
):
    """A listing that names no URL refuses; an empty set is a subset of any."""
    repo = synthetic_anchor_clone(tmp_path, "calculator")
    real_run = subprocess.run
    empty_listings = {
        ("remote", "get-url", "--all", "origin"),
        ("remote", "get-url", "--push", "--all", "origin"),
    }

    def run(command, **kwargs):
        if (
            command[:3] == ["git", "-C", str(repo)]
            and command[3:5] == ["-c", "core.fsmonitor=false"]
            and tuple(command[5:]) in empty_listings
        ):
            return subprocess.CompletedProcess(command, 0, "", "")
        return real_run(command, **kwargs)

    monkeypatch.setattr(cr.subprocess, "run", run)
    assert cr.anchor_clone_problems(
        ["anchor", "--repo", str(repo)], cr.STAGES["calculator"]
    ) == [
        f"the anchor clone {repo}: origin must name "
        "PolicyEngine/policybench-v2-anchors over SSH or HTTPS"
    ], "anchor clone push and fetch URLs name the registered repository rule"


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("fault", ["bare", "unborn"])
def test_anchor_clone_requires_a_working_tree_and_commit(tmp_path, kind, fault):
    repo = tmp_path / "anchor"
    branch = {
        "calculator": "anchors/v2-confirmatory",
        "web": "anchors/v2-confirmatory-web",
    }[kind]
    # The setup reads no host config, as synthetic_anchor_clone's doesn't.
    setup = anchor_setup_environment()
    if fault == "bare":
        source = synthetic_anchor_clone(tmp_path, kind)
        subprocess.run(
            ["git", "clone", "--quiet", "--bare", str(source), str(repo)],
            check=True,
            env=setup,
        )
    else:
        subprocess.run(
            [
                "git",
                "init",
                "--quiet",
                "--template=",
                f"--initial-branch={branch}",
                str(repo),
            ],
            check=True,
            env=setup,
        )
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "config",
            "remote.origin.url",
            "https://github.com/PolicyEngine/policybench-v2-anchors.git",
        ],
        check=True,
        env=setup,
    )
    assert cr.anchor_clone_problems(
        ["anchor", "--repo", str(repo)], cr.STAGES[kind]
    ) == [f"the anchor clone {repo}: needs a working tree with a checked-out commit"], (
        "anchor clone requires a working tree and checked-out commit rule"
    )


def commit_synthetic_anchor_file(repo, name="anchors.jsonl"):
    subprocess.run(
        ["git", "-C", str(repo), "add", name],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Anchor fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "--quiet",
            "-m",
            "Store a synthetic anchor-file fixture.",
        ],
        check=True,
        capture_output=True,
    )


# Each fault the anchor-clone preflight must refuse, with words its refusal
# must hold. anchor_clone_fault_layout plants one in a fresh synthetic clone.
ANCHOR_CLONE_FAULTS = {
    "subfolder": "--repo must be the clone's top level",
    "linked-worktree": ".git must be a directory; a linked worktree or a submodule",
    "linked-dotgit": ".git must be a directory; a linked worktree or a submodule",
    "committed-anchor": "anchors.jsonl at HEAD must be absent or empty",
    "committed-other-stage": "anchors.jsonl at HEAD must be absent or empty",
    "untracked-anchor": (
        "anchors.jsonl in the working tree must be absent or an empty file"
    ),
    "linked-working-anchor": (
        "anchors.jsonl in the working tree must be absent or an empty file"
    ),
    "index-lock": ".git/index.lock exists",
    "staged-unrelated": "the working tree must be clean",
    "ignored-exclude": "anchors.jsonl matches an ignore rule",
    "ignored-gitignore": "anchors.jsonl matches an ignore rule",
    "ignored-global": "anchors.jsonl matches an ignore rule",
    "ignored-empty-file": "anchors.jsonl matches an ignore rule",
    "skip-worktree": "the index entry for anchors.jsonl must be absent or plain",
    "assume-unchanged": "the index entry for anchors.jsonl must be absent or plain",
    "case-variant-chain": "the index entry for anchors.jsonl must be absent or plain",
    "hidden-untracked": "the working tree must be clean",
    "no-identity": "Git has no commit identity",
    "signing-on": "commit.gpgsign is on",
    "hook-file": "Git would run a pre-commit hook",
    "hook-config": "Git would run a configured hook (hook.blocker.command",
    "hook-global-path": "Git would run a pre-push hook",
    "anchor-lock-directory": (
        "confirmatory-anchor.lock must be absent or a writable regular file"
    ),
    "anchor-lock-link": (
        "confirmatory-anchor.lock must be absent or a writable regular file"
    ),
    "git-directory-read-only": ".git must be writable by this user",
    "worktree-read-only": "its top folder must accept the helper's rename",
    "worktree-immutable": "its top folder must accept the helper's rename",
    "worktree-entry-immutable": "anchors.jsonl is immutable or append-only",
    "worktree-sticky-foreign": "its top folder must accept the helper's rename",
    "worktree-alias-immutable": "its top folder must accept the helper's rename",
    "worktree-alias-sticky-foreign": "its top folder must accept the helper's rename",
    "git-directory-immutable": ".git must accept the helper's staging file",
}

# The effective user the sticky-folder faults and their control stub in, so
# they hold whoever runs the tests, root included. Their planted owner is the
# next number.
STICKY_TEST_USER = 4242


def plant_metadata(monkeypatch, names, *, link=None, **fields):
    """Make os.stat and os.lstat report `fields` over the real values for
    `names` (one file or folder under each of its names), and os.stat
    report them for `link`, a symlink naming it, when it follows the link;
    os.lstat(link) keeps the link's own metadata. It wraps the current
    os.stat and os.lstat, so two plants compose."""
    from types import SimpleNamespace

    planted = {os.fspath(name) for name in names}
    followed = planted | ({os.fspath(link)} if link is not None else set())
    real_stat, real_lstat = os.stat, os.lstat

    def named(path):
        return os.fspath(path) if isinstance(path, (str, os.PathLike)) else None

    def altered(result):
        values = {f: getattr(result, f) for f in dir(result) if f.startswith("st_")}
        return SimpleNamespace(**(values | fields))

    def fake_stat(path, *args, **kwargs):
        result = real_stat(path, *args, **kwargs)
        key = named(path)
        follow = kwargs.get("follow_symlinks", True)
        if key in planted or (follow and key in followed):
            return altered(result)
        return result

    def fake_lstat(path, *args, **kwargs):
        result = real_lstat(path, *args, **kwargs)
        return altered(result) if named(path) in planted else result

    monkeypatch.setattr(cr.os, "stat", fake_stat)
    monkeypatch.setattr(cr.os, "lstat", fake_lstat)


def anchor_clone_fault_layout(tmp_path, monkeypatch, anchor_git_config, kind, fault):
    """Plant one of ANCHOR_CLONE_FAULTS in the kind's synthetic clone, and
    return the path the anchor command would name."""
    repo = synthetic_anchor_clone(tmp_path, kind)

    def git_config(*args):
        subprocess.run(["git", "-C", str(repo), "config", *args], check=True)

    def info_exclude(*patterns):
        (repo / ".git" / "info").mkdir(exist_ok=True)
        with (repo / ".git" / "info" / "exclude").open("a") as stream:
            stream.writelines(f"{pattern}\n" for pattern in patterns)

    selected = repo
    if fault == "subfolder":
        selected = repo / "subfolder"
        selected.mkdir()
    elif fault == "linked-worktree":
        subprocess.run(
            ["git", "-C", str(repo), "checkout", "--quiet", "-b", "fixture-main"],
            check=True,
            capture_output=True,
        )
        selected = tmp_path / "linked-anchor"
        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "worktree",
                "add",
                "--quiet",
                str(selected),
                cr.ANCHOR_REFS[kind].removeprefix("refs/heads/"),
            ],
            check=True,
            capture_output=True,
        )
    elif fault == "linked-dotgit":
        # Git follows a .git symlink to a directory, so only the preflight's
        # lstat of .git tells this clone from a plain one.
        kept = tmp_path / "anchor-dotgit-kept"
        (repo / ".git").rename(kept)
        (repo / ".git").symlink_to(kept, target_is_directory=True)
    elif fault in {"committed-anchor", "committed-other-stage"}:
        line = (
            {}
            if fault == "committed-anchor"
            else {
                "kind": "web" if kind == "calculator" else "calculator",
                "stage": "synthetic-other-stage",
                "prev": "0" * 64,
            }
        )
        (repo / "anchors.jsonl").write_text(json.dumps(line) + "\n")
        commit_synthetic_anchor_file(repo)
    elif fault == "untracked-anchor":
        (repo / "anchors.jsonl").write_text('{"synthetic": true}\n')
    elif fault == "linked-working-anchor":
        # An untracked link to an empty file: following the link, the
        # working-tree file would read as an empty regular file.
        target = tmp_path / "linked-working-anchor-target"
        target.write_text("")
        (repo / "anchors.jsonl").symlink_to(target)
    elif fault == "index-lock":
        (repo / ".git" / "index.lock").write_text("")
    elif fault == "staged-unrelated":
        (repo / "unrelated.txt").write_text("A synthetic staged change.\n")
        subprocess.run(
            ["git", "-C", str(repo), "add", "unrelated.txt"],
            check=True,
            capture_output=True,
        )
    elif fault.startswith("ignored-"):
        if fault in ("ignored-exclude", "ignored-empty-file"):
            info_exclude("anchors.jsonl")
        if fault == "ignored-empty-file":
            (repo / "anchors.jsonl").write_text("")
        if fault == "ignored-gitignore":
            (repo / ".gitignore").write_text("*.jsonl\n")
            commit_synthetic_anchor_file(repo, ".gitignore")
        if fault == "ignored-global":
            git_config("--unset", "core.excludesFile")
            ignore = tmp_path / "global-ignore"
            ignore.write_text("*.jsonl\n")
            git_config(
                "--file", str(anchor_git_config), "core.excludesFile", str(ignore)
            )
    elif fault in ("skip-worktree", "assume-unchanged", "case-variant-chain"):
        name = "Anchors.jsonl" if fault == "case-variant-chain" else "anchors.jsonl"
        (repo / name).write_text("")
        commit_synthetic_anchor_file(repo, name)
        if fault != "case-variant-chain":
            subprocess.run(
                ["git", "-C", str(repo), "update-index", f"--{fault}", "anchors.jsonl"],
                check=True,
                capture_output=True,
            )
    elif fault == "hidden-untracked":
        git_config("status.showUntrackedFiles", "no")
        (repo / "notes.txt").write_text("A synthetic untracked note.\n")
    elif fault == "no-identity":
        git_config("--unset", "user.name")
        git_config("--unset", "user.email")
        git_config("user.useConfigOnly", "true")
        delete_git_identity_variables(monkeypatch)
    elif fault == "signing-on":
        git_config("commit.gpgsign", "true")
    elif fault == "hook-file":
        (repo / ".git" / "hooks").mkdir()
        (repo / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\nexit 1\n")
        (repo / ".git" / "hooks" / "pre-commit").chmod(0o755)
    elif fault == "hook-config":
        git_config("hook.blocker.command", "false")
        git_config("--add", "hook.blocker.event", "pre-commit")
    elif fault == "hook-global-path":
        git_config("--unset", "core.hooksPath")
        hooks = tmp_path / "global-hooks"
        hooks.mkdir()
        (hooks / "pre-push").write_text("#!/bin/sh\nexit 1\n")
        (hooks / "pre-push").chmod(0o755)
        git_config("--file", str(anchor_git_config), "core.hooksPath", str(hooks))
    elif fault == "anchor-lock-directory":
        # The helper opens this path for appending first; a directory there
        # raises before it commits anything.
        (repo / ".git" / "confirmatory-anchor.lock").mkdir()
    elif fault == "anchor-lock-link":
        held = tmp_path / "anchor-lock-target"
        held.mkdir()
        (repo / ".git" / "confirmatory-anchor.lock").symlink_to(
            held, target_is_directory=True
        )
    elif fault == "git-directory-read-only":
        # A stub, so the case holds when tests run as root and leaves nothing
        # pytest can't delete.
        real_access = os.access
        git_directory = os.fspath(repo / ".git")

        def access(path, mode, *args, **kwargs):
            if os.fspath(path) == git_directory:
                return False
            return real_access(path, mode, *args, **kwargs)

        monkeypatch.setattr(cr.os, "access", access)
    elif fault == "worktree-read-only":
        # The review's trigger, as a stub, as git-directory-read-only is: the
        # helper's rename into a top folder this user can't write fails.
        real_top_access = os.access
        top = os.fspath(repo)

        def top_access(path, mode, *args, **kwargs):
            if os.fspath(path) == top:
                return False
            return real_top_access(path, mode, *args, **kwargs)

        monkeypatch.setattr(cr.os, "access", top_access)
    elif fault == "worktree-immutable":
        plant_metadata(monkeypatch, [repo], st_flags=stat.UF_IMMUTABLE)
    elif fault in ("worktree-entry-immutable", "worktree-sticky-foreign"):
        # An empty anchors.jsonl, committed so the clone stays clean, that the
        # rename would replace.
        (repo / "anchors.jsonl").write_text("")
        commit_synthetic_anchor_file(repo)
        if fault == "worktree-entry-immutable":
            plant_metadata(
                monkeypatch, [repo / "anchors.jsonl"], st_flags=stat.UF_IMMUTABLE
            )
        else:
            monkeypatch.setattr(cr.os, "geteuid", lambda: STICKY_TEST_USER)
            mode = repo.stat().st_mode
            plant_metadata(
                monkeypatch,
                [repo],
                st_mode=mode | stat.S_ISVTX,
                st_uid=STICKY_TEST_USER + 1,
            )
            plant_metadata(
                monkeypatch, [repo / "anchors.jsonl"], st_uid=STICKY_TEST_USER + 1
            )
    elif fault in ("worktree-alias-immutable", "worktree-alias-sticky-foreign"):
        # --repo names the top folder through a link, as accepted_anchor_layout's
        # symlink-top does; the helper's rename writes into the link's target.
        alias = tmp_path / "anchor-top-alias"
        alias.symlink_to(repo, target_is_directory=True)
        selected = alias
        if fault == "worktree-alias-immutable":
            plant_metadata(monkeypatch, [repo], link=alias, st_flags=stat.UF_IMMUTABLE)
        else:
            (repo / "anchors.jsonl").write_text("")
            commit_synthetic_anchor_file(repo)
            monkeypatch.setattr(cr.os, "geteuid", lambda: STICKY_TEST_USER)
            mode = repo.stat().st_mode
            plant_metadata(
                monkeypatch,
                [repo],
                link=alias,
                st_mode=mode | stat.S_ISVTX,
                st_uid=STICKY_TEST_USER + 1,
            )
            plant_metadata(
                monkeypatch,
                [repo / "anchors.jsonl", alias / "anchors.jsonl"],
                st_uid=STICKY_TEST_USER + 1,
            )
    elif fault == "git-directory-immutable":
        plant_metadata(monkeypatch, [repo / ".git"], st_flags=stat.UF_IMMUTABLE)
    else:
        raise AssertionError(f"no anchor-clone fault named {fault!r}")
    return str(selected)


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("fault", list(ANCHOR_CLONE_FAULTS))
def test_anchor_clone_refuses_unusable_local_state(
    tmp_path, monkeypatch, anchor_git_config, kind, fault
):
    """Each independent refusal names the helper prerequisite it protects."""
    repo = synthetic_anchor_clone(tmp_path, kind)
    assert (
        cr.anchor_clone_problems(["anchor", "--repo", str(repo)], cr.STAGES[kind]) == []
    ), "unusable anchor-clone cases start with a valid local clone"
    selected = anchor_clone_fault_layout(
        tmp_path, monkeypatch, anchor_git_config, kind, fault
    )
    problems = cr.anchor_clone_problems(["anchor", "--repo", selected], cr.STAGES[kind])
    assert any(ANCHOR_CLONE_FAULTS[fault] in problem for problem in problems), (
        f"anchor clone {fault} prerequisite rule: {problems}"
    )


def test_a_read_only_clone_root_fails_the_helper_s_rename(
    tmp_path, monkeypatch, anchor_git_config
):
    """The review's own repro on the real file system: a searchable 0555
    clone root with a writable .git on the same device. The preflight refuses
    it, and the helper's rename of its staged copy into the root fails there,
    with nothing left behind. Git stays unreachable: the synthetic clone's
    origin is the registered repository, and a run whose rename succeeded
    would go on to push to it. Root writes into any folder, so this skips
    under root; it is no catcher."""
    if os.geteuid() == 0:
        pytest.skip("root can rename into a read-only folder")
    import confirmatory_anchor

    rule = "a read-only clone root fails the helper's rename itself rule"
    repo = synthetic_anchor_clone(tmp_path, "calculator")
    snapshot = tmp_path / "snapshot.jsonl"
    snapshot.write_bytes(b'{"time": 1.0}\n')
    git_calls = []

    def unreachable(*args):
        git_calls.append(args)
        raise AssertionError(f"{rule}: the helper reached Git: {args}")

    monkeypatch.setattr(confirmatory_anchor, "git", unreachable)
    real_replace = confirmatory_anchor.os.replace
    replaced = []

    def replace(source, destination):
        replaced.append((Path(source), Path(destination)))
        return real_replace(source, destination)

    monkeypatch.setattr(confirmatory_anchor.os, "replace", replace)
    mode = stat.S_IMODE(repo.stat().st_mode)
    repo.chmod(0o555)
    try:
        problems = cr.anchor_clone_problems(
            ["anchor", "--repo", str(repo)], cr.STAGES["calculator"]
        )
        assert any(
            "its top folder must accept the helper's rename" in problem
            for problem in problems
        ), f"{rule}: {problems}"
        with pytest.raises(PermissionError) as raised:
            confirmatory_anchor.main(["--repo", str(repo), str(snapshot)])
        assert raised.value.errno == errno.EACCES, f"{rule}: {raised.value!r}"
        assert os.fspath(raised.value.filename2) == os.fspath(repo / "anchors.jsonl"), (
            f"{rule}: {raised.value!r}"
        )
        assert [destination for _, destination in replaced] == [
            repo / "anchors.jsonl"
        ], f"{rule}: {replaced}"
        assert git_calls == [], f"{rule}: {git_calls}"
        left = sorted((repo / ".git").glob("anchors.jsonl.*.tmp"))
        assert left == [], f"{rule}: {left}"
        assert not os.path.lexists(repo / "anchors.jsonl"), rule
    finally:
        repo.chmod(mode)


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_anchor_clone_accepts_a_sticky_foreign_top_folder_without_anchors_jsonl(
    tmp_path, monkeypatch, anchor_git_config, kind
):
    """With no anchors.jsonl the helper's rename replaces nothing, so a sticky
    top folder that belongs to another user can't refuse it: the preflight
    accepts the clone, and the helper's prerequisites hold as data. The
    effective user is stubbed, so this holds under root too."""
    rule = "the anchor clone's rename destinations accept the helper's renames rule"
    repo = synthetic_anchor_clone(tmp_path, kind)
    monkeypatch.setattr(cr.os, "geteuid", lambda: STICKY_TEST_USER)
    mode = repo.stat().st_mode
    plant_metadata(
        monkeypatch,
        [repo],
        st_mode=mode | stat.S_ISVTX,
        st_uid=STICKY_TEST_USER + 1,
    )
    planted = os.stat(repo)
    assert planted.st_mode & stat.S_ISVTX and planted.st_uid != os.geteuid(), (
        f"{rule}: the top folder reads sticky and another user's"
    )
    problems = cr.anchor_clone_problems(
        ["anchor", "--repo", str(repo)], cr.STAGES[kind]
    )
    assert problems == [], f"{rule}: {problems}"
    assert_anchor_helper_prerequisites(str(repo))


ANCHOR_CLONE_OVERLAP_CASES = (
    "runs-is-clone",
    "runs-inside-clone",
    "clone-inside-runs",
    "clone-alias-link",
    "clone-is-no-tools-runs",
    "clone-is-calculator-runs",
    "apart",
)


def anchor_clone_overlap_line(clone, which, root):
    """The runner's refusal for a publishing clone that overlaps a runs root."""
    return (
        f"the anchor clone {clone} overlaps the {which} runs root {root}; the clone "
        "must lie apart from every runs root (in the same folder the helper would "
        "commit a file a stage is still writing)"
    )


@pytest.mark.parametrize(
    "case,kind",
    [
        pytest.param(case, kind, id=f"{case}-{kind}")
        for case in ANCHOR_CLONE_OVERLAP_CASES
        for kind in ("calculator", "web")
        # Only a web design links a calculator design.
        if case != "clone-is-calculator-runs" or kind == "web"
    ],
)
def test_preflight_refuses_an_anchor_clone_that_overlaps_a_runs_root(
    tmp_path, write_location_preflight, case, kind
):
    """r9 code 3: the clone the helper publishes from lies apart from every runs
    root of the design, whether it is that root, holds it, lies inside it or
    names it through a link. The fixture stubs anchor_clone_problems, so this
    check is the only one that reads the clone."""
    _, make = write_location_preflight
    design = make(kind)
    selected = (cr.STAGES[kind].models[0],)
    assert cr.preflight(design, selected) == [], (
        "anchor clone overlap valid control rule"
    )
    runs = Path(design["runs"])
    no_tools_runs = design["no_tools"]["runs"]
    if case == "runs-is-clone":
        clone = runs
        expected = [anchor_clone_overlap_line(clone, "stage's", design["runs"])]
    elif case == "runs-inside-clone":
        clone = tmp_path / "publishing-clone"
        design["runs"] = str(clone / runs.name)
        expected = [anchor_clone_overlap_line(clone, "stage's", design["runs"])]
    elif case == "clone-inside-runs":
        clone = runs / "publishing-clone"
        expected = [anchor_clone_overlap_line(clone, "stage's", design["runs"])]
    elif case == "clone-alias-link":
        runs.mkdir()
        clone = tmp_path / "publishing-clone-alias"
        clone.symlink_to(runs, target_is_directory=True)
        expected = [anchor_clone_overlap_line(clone, "stage's", design["runs"])]
    elif case == "clone-is-no-tools-runs":
        clone = Path(no_tools_runs)
        expected = [anchor_clone_overlap_line(clone, "no-tools", no_tools_runs)]
    elif case == "clone-is-calculator-runs":
        linked = json.loads(Path(design["calculator"]["path"]).read_text())
        clone = Path(linked["runs"])
        expected = [
            anchor_clone_overlap_line(clone, "linked calculator's", linked["runs"])
        ]
    else:
        clone = tmp_path / "publishing-clone"
        expected = []
    design["anchor_command"] = [sys.executable, "anchor.py", "--repo", str(clone)]
    problems = cr.preflight(design, selected)
    assert problems == expected, (
        f"the anchor clone overlaps no runs root rule: {case}: {problems}"
    )


@pytest.mark.parametrize("fault", ["eio", "changed-bytes"])
def test_preflight_refuses_an_unread_linked_design_in_the_clone_overlap_check(
    tmp_path, write_location_preflight, monkeypatch, fault
):
    """r9 code 3: the overlap check reads the linked calculator design itself and
    refuses when that read fails, though the earlier reads of the same file
    passed (a transient I/O error, or bytes changed between the reads)."""
    import confirmatory_no_tools as no_tools

    _, make = write_location_preflight
    design = make("web")
    clone = tmp_path / "publishing-clone"
    design["anchor_command"] = [sys.executable, "anchor.py", "--repo", str(clone)]
    # They stand for the earlier reads of the linked design, which succeeded.
    monkeypatch.setattr(cr, "write_location_problems", lambda _: [])
    monkeypatch.setattr(cr, "web_preflight", lambda _: [])
    linked = Path(design["calculator"]["path"])
    real_read_regular = no_tools.read_regular

    def read_regular(path):
        if Path(path) == linked:
            if fault == "eio":
                raise OSError(errno.EIO, "Input/output error")
            return real_read_regular(path) + b" "
        return real_read_regular(path)

    monkeypatch.setattr(no_tools, "read_regular", read_regular)
    problems = cr.preflight(design, (cr.STAGES["web"].models[0],))
    prefix = "the anchor clone overlap cannot be checked: the linked calculator design "
    unread = [problem for problem in problems if problem.startswith(prefix)]
    words = {"eio": "Input/output error", "changed-bytes": "does not hash as recorded"}
    assert len(unread) == 1 and words[fault] in unread[0], (
        "the anchor clone overlap check refuses an unread linked design rule: "
        f"{fault}: {problems}"
    )


def test_anchor_clone_refuses_a_held_helper_lock(tmp_path, anchor_git_config):
    """A lock another open file holds refuses; the same file unheld passes.
    BSD flock conflicts across open file descriptions in one process."""
    repo = synthetic_anchor_clone(tmp_path, "calculator")
    lock = repo / ".git" / "confirmatory-anchor.lock"
    lock.write_text("")
    with lock.open("a") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX)
        try:
            problems = cr.anchor_clone_problems(
                ["anchor", "--repo", str(repo)], cr.STAGES["calculator"]
            )
        finally:
            fcntl.flock(held.fileno(), fcntl.LOCK_UN)
    assert problems == [
        f"the anchor clone {repo}: .git/confirmatory-anchor.lock is held by "
        "another process"
    ], f"anchor clone held helper lock rule: {problems}"
    released = cr.anchor_clone_problems(
        ["anchor", "--repo", str(repo)], cr.STAGES["calculator"]
    )
    assert released == [], f"anchor clone held helper lock rule: {released}"


def test_anchor_clone_refuses_a_git_directory_on_another_device(
    tmp_path, monkeypatch, anchor_git_config
):
    """The helper renames its staged copy from .git into the working tree, so
    .git on another file system refuses."""
    repo = synthetic_anchor_clone(tmp_path, "calculator")
    assert (
        cr.anchor_clone_problems(
            ["anchor", "--repo", str(repo)], cr.STAGES["calculator"]
        )
        == []
    ), "anchor clone same file system rule: the clone starts valid"
    real_lstat = cr.Path.lstat
    git_directory = os.fspath(repo / ".git")

    def lstat(self):
        result = real_lstat(self)
        if os.fspath(self) != git_directory:
            return result
        fields = list(result)
        fields[2] += 1
        return os.stat_result(fields)

    monkeypatch.setattr(cr.Path, "lstat", lstat)
    problems = cr.anchor_clone_problems(
        ["anchor", "--repo", str(repo)], cr.STAGES["calculator"]
    )
    assert problems == [
        f"the anchor clone {repo}: .git is on another file system than the "
        "working tree; the helper's rename into the working tree would fail"
    ], f"anchor clone same file system rule: {problems}"


ACCEPTED_ANCHOR_LAYOUTS = [
    "absent",
    "empty",
    "trailing-slash",
    "symlink-top",
    "tracked-under-ignore",
    "ignored-stray",
    "negated-ignore",
    "sample-hooks",
    "stale-anchor-lock",
]


def accepted_anchor_layout(tmp_path, kind, layout):
    repo = synthetic_anchor_clone(tmp_path, kind)
    exclude = repo / ".git" / "info" / "exclude"
    if layout in ("empty", "tracked-under-ignore"):
        (repo / "anchors.jsonl").write_text("")
        commit_synthetic_anchor_file(repo)
    if layout in ("tracked-under-ignore", "ignored-stray", "negated-ignore"):
        # A tracked path isn't subject to ignore rules, an ignored stray file
        # leaves the anchor file alone, and a later negation un-ignores it.
        exclude.parent.mkdir()
        exclude.write_text(
            {
                "tracked-under-ignore": "anchors.jsonl\n",
                "ignored-stray": ".DS_Store\n",
                "negated-ignore": "*.jsonl\n!anchors.jsonl\n",
            }[layout]
        )
    if layout == "ignored-stray":
        (repo / ".DS_Store").write_text("")
    if layout == "sample-hooks":
        # Git never runs a .sample file.
        sample = repo / ".git" / "hooks" / "pre-commit.sample"
        sample.parent.mkdir()
        sample.write_text("#!/bin/sh\nexit 1\n")
        sample.chmod(0o755)
    if layout == "stale-anchor-lock":
        # The empty, unheld lock file every helper run leaves behind.
        (repo / ".git" / "confirmatory-anchor.lock").write_text("")
    if layout == "trailing-slash":
        return str(repo) + "/"
    if layout == "symlink-top":
        alias = tmp_path / "anchor-top-alias"
        alias.symlink_to(repo, target_is_directory=True)
        return str(alias)
    return str(repo)


def assert_anchor_helper_prerequisites(repo_argument):
    """Read the helper's prerequisites as data without running it or pushing."""
    repo = Path(repo_argument).expanduser()

    def git(*args, **kwargs):
        return subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, **kwargs
        )

    top = git("rev-parse", "--show-toplevel", check=True, text=True)
    assert os.path.samefile(repo, Path(top.stdout.strip())), (
        "accepted anchor clone names its top-level directory rule"
    )
    dotgit = repo / ".git"
    assert stat.S_ISDIR(dotgit.lstat().st_mode), (
        "accepted anchor clone has the helper's real git directory rule"
    )
    lock = dotgit / "index.lock"
    assert lock.parent.is_dir() and not os.path.lexists(lock), (
        "accepted anchor clone has its lock folder and no stale lock rule"
    )
    anchor_lock = dotgit / "confirmatory-anchor.lock"
    # The helper's rename writes into the top folder (os.stat follows a
    # top-level link to it) and replaces anchors.jsonl when it exists; it
    # creates and removes its staging file in .git.
    blocking = cr.RENAME_BLOCKING_FLAGS
    top_status = os.stat(repo)
    try:
        chain_status = os.lstat(repo / "anchors.jsonl")
    except FileNotFoundError:
        chain_status = None
    assert (
        (
            not os.path.lexists(anchor_lock)
            or (
                stat.S_ISREG(anchor_lock.lstat().st_mode)
                and os.access(anchor_lock, os.W_OK)
            )
        )
        and os.access(dotgit, os.W_OK | os.X_OK)
        and os.stat(repo).st_dev == dotgit.lstat().st_dev
        and os.access(repo, os.W_OK | os.X_OK)
        and not getattr(top_status, "st_flags", 0) & blocking
        and not getattr(os.stat(dotgit), "st_flags", 0) & blocking
        and (
            chain_status is None
            or (
                not getattr(chain_status, "st_flags", 0) & blocking
                and (
                    not top_status.st_mode & stat.S_ISVTX
                    or os.geteuid() == 0
                    or os.geteuid() in (top_status.st_uid, chain_status.st_uid)
                )
            )
        )
    ), "accepted anchor clone meets the helper's lock and staging prerequisites rule"
    chain = repo / "anchors.jsonl"
    try:
        saved = chain.lstat()
    except FileNotFoundError:
        pass
    else:
        assert stat.S_ISREG(saved.st_mode) and saved.st_size == 0, (
            "accepted anchor clone has no working-tree anchor chain rule"
        )
    present = git("cat-file", "-e", "HEAD:anchors.jsonl")
    if present.returncode == 0:
        kind = git("cat-file", "-t", "HEAD:anchors.jsonl", check=True)
        blob = git("cat-file", "-p", "HEAD:anchors.jsonl", check=True)
        assert kind.stdout.strip() == b"blob" and blob.stdout == b"", (
            "accepted anchor clone has no HEAD anchor chain rule"
        )
    entry = git(
        "--no-optional-locks", "ls-files", "-v", "--", "anchors.jsonl", text=True
    )
    assert entry.returncode == 0 and entry.stdout in ("", "H anchors.jsonl\n"), (
        f"accepted anchor clone has an absent or plain index entry rule: {entry}"
    )
    if not entry.stdout:
        ignored = git(
            "--no-optional-locks", "check-ignore", "-q", "--", "anchors.jsonl"
        )
        assert ignored.returncode == 1, (
            f"accepted anchor clone has an anchor file Git would add rule: {ignored}"
        )
    for variable in ("GIT_COMMITTER_IDENT", "GIT_AUTHOR_IDENT"):
        identity = git("var", variable)
        assert identity.returncode == 0, (
            f"accepted anchor clone has a commit identity rule: {identity}"
        )
    status = git(
        "--no-optional-locks",
        "status",
        "--porcelain",
        "--untracked-files=normal",
        check=True,
    )
    assert status.stdout == b"", "accepted anchor clone has a clean working tree rule"


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("layout", ACCEPTED_ANCHOR_LAYOUTS)
def test_anchor_clone_accepts_fresh_helper_layouts(
    tmp_path, anchor_git_config, kind, layout
):
    selected = accepted_anchor_layout(tmp_path, kind, layout)
    problems = cr.anchor_clone_problems(["anchor", "--repo", selected], cr.STAGES[kind])
    assert problems == [], f"fresh usable anchor-clone layout rule: {problems}"
    assert_anchor_helper_prerequisites(selected)


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("layout", [*ACCEPTED_ANCHOR_LAYOUTS, *ANCHOR_CLONE_FAULTS])
def test_accepted_anchor_clones_satisfy_helper_prerequisites_as_data(
    tmp_path, monkeypatch, anchor_git_config, kind, layout
):
    """Every accepted layout and every planted fault runs through the
    preflight, for both kinds. An accepted layout gets no problem, and any
    layout that gets none must satisfy the helper's prerequisites as data, so
    a preflight that came to accept a fault fails here wherever those
    prerequisites name what it missed."""
    if layout in ACCEPTED_ANCHOR_LAYOUTS:
        selected = accepted_anchor_layout(tmp_path, kind, layout)
    else:
        selected = anchor_clone_fault_layout(
            tmp_path, monkeypatch, anchor_git_config, kind, layout
        )
    problems = cr.anchor_clone_problems(["anchor", "--repo", selected], cr.STAGES[kind])
    if layout in ACCEPTED_ANCHOR_LAYOUTS:
        assert problems == [], (
            f"accepted anchor-clone property control rule: {problems}"
        )
    if problems == []:
        assert_anchor_helper_prerequisites(selected)
    else:
        assert layout in ANCHOR_CLONE_FAULTS, (
            f"refused anchor-clone layout is a planted fault rule: {layout} {problems}"
        )


def test_anchor_clone_git_read_failure_is_a_refusal(tmp_path, monkeypatch):
    repo = tmp_path / "clone"

    def denied(*args, **kwargs):
        raise PermissionError("synthetic anchor metadata denial")

    monkeypatch.setattr(cr.subprocess, "run", denied)
    raised, problems = None, None
    try:
        problems = cr.anchor_clone_problems(
            ["anchor", "--repo", str(repo)], cr.STAGES["web"]
        )
    except OSError as error:
        raised = error
    assert raised is None and problems == [
        f"the anchor clone {repo}: cannot read Git metadata: "
        "synthetic anchor metadata denial"
    ], "anchor clone Git read errors become recorded refusals rule"


def test_anchor_clone_ignore_read_failure_is_a_refusal(
    tmp_path, monkeypatch, anchor_git_config
):
    """A failed ignore read refuses: only an exit of 1 says Git would add the
    anchor file."""
    repo = synthetic_anchor_clone(tmp_path, "calculator")
    real_run = subprocess.run
    failure = "fatal: synthetic ignore-rule read failure"
    answered = []

    def run(command, **kwargs):
        if (
            command[:3] == ["git", "-C", str(repo)]
            and command[3:5] == ["-c", "core.fsmonitor=false"]
            and command[5:]
            == ["--no-optional-locks", "check-ignore", "-q", "--", "anchors.jsonl"]
        ):
            answered.append(command)
            return subprocess.CompletedProcess(command, 128, "", failure + "\n")
        return real_run(command, **kwargs)

    monkeypatch.setattr(cr.subprocess, "run", run)
    problems = cr.anchor_clone_problems(
        ["anchor", "--repo", str(repo)], cr.STAGES["calculator"]
    )
    assert answered, "the ignore read reaches the stubbed quiet check-ignore call"
    assert problems == [
        f"the anchor clone {repo}: whether anchors.jsonl is ignored cannot be "
        f"checked: {failure}"
    ], f"anchor clone ignore read failures refuse rule: {problems}"


@pytest.mark.parametrize(
    "branch",
    [
        "signing-unreadable",
        "hook-keys-unreadable",
        "hooks-path-unreadable",
        "hooks-folder-unreadable",
    ],
)
def test_anchor_clone_failed_config_reads_are_refusals(
    tmp_path, monkeypatch, anchor_git_config, branch
):
    """A failed read of commit.gpgsign, the hook.* keys, the hooks path or the
    hooks folder refuses. Only Git's "not set" (exit 1) reads as unset, and
    only a missing hook file, or a hooks path that isn't a folder, as no
    hook."""
    rule = f"anchor clone {branch} read failures refuse rule"
    repo = synthetic_anchor_clone(tmp_path, "calculator")
    prefix = ["git", "-C", str(repo), "-c", "core.fsmonitor=false"]
    real_run = subprocess.run
    failure = f"fatal: synthetic {branch} failure"
    answered = []
    if branch == "signing-unreadable":
        # Real Git: a misspelled boolean is rejected only by a read of the key.
        subprocess.run(
            ["git", "-C", str(repo), "config", "commit.gpgsign", "ture"], check=True
        )
        signing = ["config", "--type=bool", "--get", "commit.gpgsign"]

        def run(command, **kwargs):
            result = real_run(command, **kwargs)
            if command[:5] == prefix and command[5:] == signing:
                answered.append(result)
            return result

        monkeypatch.setattr(cr.subprocess, "run", run)
    elif branch in ("hook-keys-unreadable", "hooks-path-unreadable"):
        stubbed = {
            "hook-keys-unreadable": [
                "config",
                "--name-only",
                "--get-regexp",
                r"^hook\.",
            ],
            "hooks-path-unreadable": ["rev-parse", "--git-path", "hooks"],
        }[branch]

        def run(command, **kwargs):
            if command[:5] == prefix and command[5:] == stubbed:
                answered.append(command)
                return subprocess.CompletedProcess(command, 128, "", failure + "\n")
            return real_run(command, **kwargs)

        monkeypatch.setattr(cr.subprocess, "run", run)
    else:
        hooks = real_run(
            ["git", "-C", str(repo), "rev-parse", "--git-path", "hooks"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.removesuffix("\n")
        denied = repo / hooks / "pre-commit"
        error = PermissionError(
            errno.EACCES, "synthetic hooks folder denial", str(denied)
        )
        real_lstat = cr.Path.lstat

        def lstat(self):
            if self == denied:
                answered.append(self)
                raise error
            return real_lstat(self)

        monkeypatch.setattr(cr.Path, "lstat", lstat)
    problems = cr.anchor_clone_problems(
        ["anchor", "--repo", str(repo)], cr.STAGES["calculator"]
    )
    assert answered, f"{rule}: the failed read reaches its stub"
    if branch == "signing-unreadable":
        assert answered[0].returncode not in (0, 1), (
            f"{rule}: the misspelled boolean fails its read: {answered[0]}"
        )
        expected = (
            f"the anchor clone {repo}: commit.gpgsign cannot be checked: "
            f"{answered[0].stderr.strip()}"
        )
    elif branch == "hook-keys-unreadable":
        expected = (
            f"the anchor clone {repo}: configured hooks cannot be checked: {failure}"
        )
    elif branch == "hooks-path-unreadable":
        expected = (
            f"the anchor clone {repo}: the hooks folder cannot be checked: {failure}"
        )
    else:
        expected = (
            f"the anchor clone {repo}: the hooks folder cannot be checked: {error}"
        )
    assert problems == [expected], f"{rule}: {problems}"


def test_anchor_clone_preflight_runs_no_configured_monitor(tmp_path, anchor_git_config):
    """A clone-local core.fsmonitor never runs: each read sets
    core.fsmonitor=false, as the helper's own Git commands do."""
    repo = synthetic_anchor_clone(tmp_path, "calculator")
    invoked, monitor = tmp_path / "monitor-invoked", tmp_path / "fsmonitor"
    monitor.write_text(
        f"#!{sys.executable}\n"
        "from pathlib import Path\n"
        f"Path({str(invoked)!r}).touch()\n"
    )
    monitor.chmod(0o755)
    subprocess.run(
        ["git", "-C", str(repo), "config", "core.fsmonitor", str(monitor)], check=True
    )
    problems = cr.anchor_clone_problems(
        ["anchor", "--repo", str(repo)], cr.STAGES["calculator"]
    )
    assert problems == [] and not invoked.exists(), (
        "anchor clone preflight starts no configured monitor rule: "
        f"{problems}, monitor ran: {invoked.exists()}"
    )


def test_anchor_clone_preflight_never_fetches(tmp_path, monkeypatch, anchor_git_config):
    """In a blob-less partial clone the preflight reads HEAD's anchors.jsonl
    entry from its tree and fetches nothing. Only the local `fixture` remote
    is a promisor, so no read here can reach the registered repository."""
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")
    source = tmp_path / "partial-anchor-source"
    subprocess.run(
        [
            "git",
            "init",
            "--quiet",
            "--template=",
            "--initial-branch=anchors/v2-confirmatory",
            str(source),
        ],
        check=True,
    )
    (source / "anchors.jsonl").write_text('{"synthetic": true}\n')
    commit_synthetic_anchor_file(source)
    subprocess.run(
        ["git", "-C", str(source), "config", "uploadpack.allowFilter", "true"],
        check=True,
    )
    repo = tmp_path / "partial-anchor-clone"
    subprocess.run(
        [
            "git",
            "clone",
            "--quiet",
            "--template=",
            "--filter=blob:none",
            "--no-checkout",
            source.as_uri(),
            str(repo),
        ],
        check=True,
    )

    def git_config(*args):
        subprocess.run(["git", "-C", str(repo), "config", *args], check=True)

    # The clone made origin a promisor, and Git tries every promisor, so
    # origin stops being one before it names the registered repository.
    git_config("--unset", "remote.origin.promisor")
    git_config("--unset", "remote.origin.partialclonefilter")
    git_config("remote.origin.url", REGISTERED_ANCHOR_URL)
    git_config("remote.fixture.url", source.as_uri())
    git_config("remote.fixture.promisor", "true")
    git_config("extensions.partialclone", "fixture")
    packs = repo / ".git" / "objects" / "pack"
    before = sorted(path.name for path in packs.iterdir())
    problems = cr.anchor_clone_problems(
        ["anchor", "--repo", str(repo)], cr.STAGES["calculator"]
    )
    assert (
        f"the anchor clone {repo}: anchors.jsonl at HEAD must be absent or empty"
        in problems
        and not any("cannot be checked" in problem for problem in problems)
        and sorted(path.name for path in packs.iterdir()) == before
    ), f"anchor clone preflight never fetches rule: {problems}"
    # The control: a lazy read here does fetch from `fixture`, so the rule
    # above can fail.
    lazy = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-e", "HEAD:anchors.jsonl"],
        capture_output=True,
        env={
            name: value
            for name, value in os.environ.items()
            if name != "GIT_NO_LAZY_FETCH"
        },
    )
    assert (
        lazy.returncode == 0 and sorted(path.name for path in packs.iterdir()) != before
    ), f"the partial clone's fixture promisor serves a lazy fetch: {lazy}"


def test_anchor_clone_head_read_failure_is_a_refusal(
    tmp_path, monkeypatch, anchor_git_config
):
    """A failed read of HEAD's tree refuses; it never reads as an absent
    anchor file."""
    repo = synthetic_anchor_clone(tmp_path, "calculator")
    real_run = subprocess.run
    failure = "fatal: synthetic HEAD tree read failure"
    answered = []

    def run(command, **kwargs):
        if command[:5] == [
            "git",
            "-C",
            str(repo),
            "-c",
            "core.fsmonitor=false",
        ] and command[5:] == ["ls-tree", "HEAD", "--", "anchors.jsonl"]:
            answered.append(command)
            return subprocess.CompletedProcess(command, 128, "", failure + "\n")
        return real_run(command, **kwargs)

    monkeypatch.setattr(cr.subprocess, "run", run)
    problems = cr.anchor_clone_problems(
        ["anchor", "--repo", str(repo)], cr.STAGES["calculator"]
    )
    assert answered, "the HEAD read reaches the stubbed ls-tree call"
    assert problems == [
        f"the anchor clone {repo}: anchors.jsonl at HEAD cannot be checked: {failure}"
    ], f"anchor clone HEAD read failures refuse rule: {problems}"


def test_anchor_clone_reads_the_config_the_helper_commits_with(
    tmp_path, monkeypatch, anchor_git_config
):
    """GIT_CONFIG names a file only `git config` reads (git-config(1)), so the
    preflight drops it and reads the config the helper's `git commit` reads."""
    repo = synthetic_anchor_clone(tmp_path, "calculator")
    subprocess.run(
        ["git", "-C", str(repo), "config", "commit.gpgsign", "true"], check=True
    )
    other = tmp_path / "git-config-variable"
    other.write_text("")
    monkeypatch.setenv("GIT_CONFIG", str(other))
    problems = cr.anchor_clone_problems(
        ["anchor", "--repo", str(repo)], cr.STAGES["calculator"]
    )
    assert problems == [
        f"the anchor clone {repo}: commit.gpgsign is on; the helper commits "
        "unattended and a signer that prompts would fail every push (set it to "
        "false in this clone)"
    ], f"anchor clone reads the helper's effective config rule: {problems}"


def test_preflight_checks_registered_anchor_clone(world, tmp_path, monkeypatch):
    w = world(models=(cr.CHEAP[0],))
    design = complete_preflight_design(w, tmp_path)
    sentinel = "synthetic registered anchor clone refusal"
    seen = []

    def refused(command, stage):
        seen.append((command, stage.kind))
        return [sentinel]

    monkeypatch.setattr(cr, "anchor_clone_problems", refused)
    problems = cr.preflight(design, (cr.CHEAP[0],))
    assert (
        seen == [(design["anchor_command"], "calculator")] and sentinel in problems
    ), "preflight applies registered anchor clone checks rule"


@pytest.mark.parametrize("style", ["lf", "crlf", "spaces"])
def test_run_manifests_hash_the_design_files_exact_bytes(
    world, tmp_path, monkeypatch, style
):
    """Exercise the real CLI reader and manifest writer with a fake provider."""
    w = world(models=(cr.FRONTIER[0],))
    text = json.dumps(w.design, indent=2)
    if style == "crlf":
        text = text.replace("\n", "\r\n")
    elif style == "spaces":
        text = "  \n" + text + "\n  "
    data = text.encode("utf-8")
    path = tmp_path / "cli-design.json"
    path.write_bytes(data)
    reads = []
    real_read = Path.read_bytes

    def counted_read(source):
        if source == path:
            reads.append(source)
        return real_read(source)

    def plan(design, *, design_sha256):
        assert design == w.design
        w.run.design_sha256 = design_sha256
        return w.run

    monkeypatch.setattr(Path, "read_bytes", counted_read)
    monkeypatch.setattr(cr, "preflight", lambda *args: [])
    monkeypatch.setattr(pilot, "_require_engine", lambda _: None)
    monkeypatch.setattr(cr, "Run", plan)
    assert cr.main(["run", str(path)]) == 0
    manifests = list(w.runs().glob("*/manifest-*.json"))
    expected = hashlib.sha256(data).hexdigest()
    assert manifests and all(
        json.loads(manifest.read_text())["design_sha256"] == expected
        for manifest in manifests
    ), "every manifest binds the exact design file bytes rule"
    assert reads == [path], "the runner reads the design file bytes once rule"


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_preflight_binds_every_registered_restart_manifest(
    world, tmp_path, monkeypatch, kind
):
    w, web = complete_web_design(world, tmp_path, monkeypatch)
    design, _ = fresh_stage_design(w, web, tmp_path, kind)
    stage = cr.STAGES[kind]
    models = (stage.models[0],)
    data = json.dumps(design).encode("utf-8")
    path = tmp_path / "restart-design.json"
    path.write_bytes(data)
    expected = hashlib.sha256(data).hexdigest()
    assert cr.preflight(design, models, expected) == [], "bound restart control rule"
    # Inspect every registered folder even when the requested models are a subset.
    manifest = Path(design["runs"]) / stage.models[-1] / "manifest-prior.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"design_sha256": expected}))
    decoy_model = cr.FRONTIER[0] if kind == "web" else "claude-sonnet-5.5"
    decoy = Path(design["runs"]) / decoy_model / "manifest-decoy.json"
    decoy.parent.mkdir(parents=True)
    decoy.write_text('{"design_sha256": "unregistered"}')
    problems = cr.preflight(design, models, expected)
    assert len(problems) == 1 and "already holds manifests" in problems[0], (
        "a hash-bound orphan manifest draws only the fresh-stage refusal rule"
    )
    refusal = f"{manifest}: design_sha256 is missing or differs from the design file"
    for value in ({}, {"design_sha256": "0" * 64}, []):
        manifest.write_text(json.dumps(value))
        assert refusal in cr.preflight(design, models, expected), (
            "restart manifests bind every registered model "
            "to the same design bytes rule"
        )
    manifest.write_text(json.dumps({"design_sha256": expected}))
    path.write_bytes(data + b" \n")
    changed = hashlib.sha256(path.read_bytes()).hexdigest()
    assert refusal in cr.preflight(design, models, changed), (
        "restart manifests bind every registered model to the same design bytes rule"
    )
    assert refusal in cr.preflight(design, models), (
        "restart manifests require an explicit expected design digest rule"
    )
    manifest.write_text("{")
    problems = cr.preflight(design, models, expected)
    assert any(
        problem.startswith(f"{manifest}: cannot read restart manifest: ")
        for problem in problems
    ), "malformed restart manifests become recorded refusals rule"


@pytest.mark.parametrize(
    "kind,model",
    [
        ("calculator", "gpt-6-luuna"),
        ("calculator", "../x"),
        ("calculator", "claude-sonnet-5.5"),
        ("web", "gpt-6-sol"),
    ],
)
def test_resume_refuses_models_outside_its_registered_stage(
    tmp_path, capsys, kind, model
):
    design = tmp_path / "design.json"
    design.write_text(json.dumps({"kind": kind, "runs": str(tmp_path / "runs")}))
    before = set(tmp_path.rglob("*"))
    result = cr.main(["resume", str(design), model])
    assert result == 1 and capsys.readouterr().out == (
        f"No resume requested: model {model!r} is not in the {kind} stage\n"
    ), "resume accepts only registered stage models before writing rule"
    assert set(tmp_path.rglob("*")) == before, (
        "resume accepts only registered stage models before writing rule"
    )


def test_resume_reports_write_failures_as_no_resume_requested(
    tmp_path, capsys, monkeypatch
):
    design = tmp_path / "design.json"
    design.write_text(
        json.dumps({"kind": "calculator", "runs": str(tmp_path / "runs")})
    )

    def denied(*args, **kwargs):
        raise PermissionError("synthetic resume write denial")

    monkeypatch.setattr(cr, "write_json", denied)
    assert cr.main(["resume", str(design), "gpt-6-luna"]) == 1
    assert (
        capsys.readouterr().out
        == "No resume requested: synthetic resume write denial\n"
    ), "every resume write refusal uses the no-resume prefix rule"
    assert not (tmp_path / "runs").exists()


def test_preflight_catch_all_keeps_earlier_problems(
    world, tmp_path, monkeypatch, capsys
):
    w = world(models=(cr.CHEAP[0],))
    design = complete_preflight_design(w, tmp_path)
    design.update(overall_cap=149.0, board=None)
    path = tmp_path / "malformed-design.json"
    path.write_text(json.dumps(design))
    monkeypatch.setattr(
        pilot, "_require_engine", lambda _: pytest.fail("preflight must refuse first")
    )
    assert cr.main(["run", str(path)]) == 1
    output = capsys.readouterr().out
    early = "- the calculator design's overall_cap must be 150\n"
    late = "- the design is malformed: "
    assert (
        early in output and late in output and output.index(early) < output.index(late)
    ), "preflight catch-all retains earlier problems before malformed design rule"


@pytest.fixture(scope="module")
def write_location_checkout(tmp_path_factory):
    """One real checkout root; location cases need no repeated Git history."""
    checkout = tmp_path_factory.mktemp("write-location-checkout")
    subprocess.run(
        ["git", "init", "--quiet", "--template=", str(checkout)],
        check=True,
        capture_output=True,
    )
    (checkout / ".gitignore").write_text("output/\n")
    return checkout


@pytest.fixture
def write_location_preflight(tmp_path, monkeypatch, write_location_checkout):
    """Exercise preflight's real stage and filesystem inventories. Freeze only
    unrelated prior evidence, projection and machine metadata at valid values."""
    import confirmatory_no_tools as no_tools

    import policybench

    checkout = write_location_checkout
    head = "1" * 40
    # Profiles import these modules before the temporary checkout namespace is
    # selected. Their actual arm and provider checks remain in preflight.
    for kind in ("calculator", "web"):
        profile = pilot.model_profile(cr.STAGES[kind].models[0])
        monkeypatch.setenv(pilot.provider_key(profile.model_id), "synthetic-unused-key")
    monkeypatch.setattr(cr, "ROOT", checkout)
    monkeypatch.setattr(pilot, "ROOT", checkout)
    monkeypatch.setattr(policybench, "__path__", [str(checkout / "policybench")])
    monkeypatch.setattr(no_tools, "stage_problems", lambda _: [])
    monkeypatch.setattr(cr, "projection_problems", lambda *_: [])
    # The December rule reads the same projection (d2884); the blocks' shape
    # stays checked.
    monkeypatch.setattr(cr, "december_rule_problems", lambda *_: [])
    monkeypatch.setattr(cr, "anchor_clone_problems", lambda *_: [])
    monkeypatch.setattr(cr, "calculator_evidence", lambda _: [])
    monkeypatch.setattr(pilot, "_versions", lambda: {"policyengine-us": ENGINE})
    monkeypatch.setattr(cr, "host_power", lambda: (True, True))
    # The checkout here has no commit, and this test process sets no cache
    # prefix: the byte check and the bytecode rule have their own tests.
    monkeypatch.setattr(cr, "checkout_byte_problems", lambda root, modules=None: [])
    monkeypatch.setattr(cr, "bytecode_problems", lambda interpreter=None: [])
    monkeypatch.setattr(
        cr, "import_route_problems", lambda spawns_workers, **arguments: []
    )

    def runner_git(*args):
        if args == ("rev-parse", "HEAD"):
            return head
        assert args == ("status", "--porcelain")
        return ""

    monkeypatch.setattr(cr, "checkout_git", runner_git)
    harness = tmp_path / "frozen-harness"
    harness.mkdir()

    def metadata(command, **kwargs):
        if command == [
            "git",
            "-C",
            str(checkout),
            "diff",
            "--quiet",
            cr.TREATMENT_COMMIT,
            "HEAD",
            "--",
            *cr.TREATMENT_PATHS,
        ]:
            return subprocess.CompletedProcess(command, 0, "", "")
        assert command == ["git", "-C", str(harness), "rev-parse", "HEAD"], (
            "write-location tests permit only unrelated Git metadata commands"
        )
        return subprocess.CompletedProcess(command, 0, cr.TREATMENT_COMMIT + "\n", "")

    monkeypatch.setattr(subprocess, "run", metadata)
    preregistration = tmp_path / "preregistration.md"
    preregistration.write_text("Synthetic frozen registration for location checks.\n")
    frozen = cr.sha256_file(preregistration)
    pool = tmp_path / "pool.json"
    ids = [f"location-household-{n:03d}" for n in range(cr.HOUSEHOLDS)]
    pool.write_text(json.dumps([{"id": sid} for sid in ids]))
    board = tmp_path / "board"
    board.mkdir()
    (board / "reference_outputs.csv.meta.json").write_text(
        json.dumps(
            {"revisions": [{"kind": "engine_upgrade", "engine_version": ENGINE}]}
        )
    )

    def make(kind):
        stage = cr.STAGES[kind]
        cap = cr.CALCULATOR_CAP if kind == "calculator" else cr.WEB_CAP
        design = {
            "kind": kind,
            "preregistration": str(preregistration),
            "frozen_sha256": frozen,
            "runs": str(tmp_path / f"{kind}-runs"),
            "development_runs": str(tmp_path / "development-runs"),
            "stage": "confirm",
            "board": str(board),
            "engine": f"policyengine-us {ENGINE}",
            "eligible_pool": {"path": str(pool), "sha256": cr.sha256_file(pool)},
            "draw_order": cr.draw(cr.master_seed(frozen), ids),
            "arms": {
                label: label.replace("+", "-")
                for label in (cr.ARMS if kind == "calculator" else cr.WEB_ARMS)
            },
            "treatment_harness": str(harness),
            "run_commit": head,
            "expected_costs": {model: 1.0 for model in stage.models},
            "caps": {model: cap / len(stage.models) for model in stage.models},
            "reserves": {model: 3.0 / cr.HOUSEHOLDS for model in stage.models},
            "overall_cap": 150.0 if kind == "calculator" else 270.0,
            "spent_before": 0.0,
            "workers": 1,
            "anchor_command": [sys.executable],
            "no_tools": {
                "runs": str(tmp_path / "no-tools"),
                "folder": "none",
                "stage": "confirm",
            },
        }
        if kind == "calculator":
            design["frontier_arms"] = {label: label for label in cr.FRONTIER_ARMS}
            design["december"] = december_block(design)
        else:
            linked = make("calculator")
            calculator = tmp_path / "calculator-design.json"
            calculator.write_text(json.dumps(linked))
            design["calculator"] = {
                "path": str(calculator),
                "sha256": cr.sha256_file(calculator),
            }
            design["december"] = december_block(design, linked)
        return design

    return checkout, make


def test_preflight_lists_checkout_byte_problems(
    tmp_path, write_location_preflight, monkeypatch
):
    """The preflight runs the byte check on the harness's checkout and lists
    its lines with the other refusals (r9 code 5). The fixture stubs the
    check; this test plants one line through it."""
    checkout, make = write_location_preflight
    design = make("calculator")
    roots = []

    def planted(root, modules=None):
        roots.append(root)
        return ["synthetic checkout byte problem"]

    monkeypatch.setattr(cr, "checkout_byte_problems", planted)
    problems = cr.preflight(design, (cr.STAGES["calculator"].models[0],))
    assert "synthetic checkout byte problem" in problems and roots == [checkout], (
        f"{CHECKOUT_BYTES_RULE}: the preflight lists the byte check's lines for "
        f"the harness's checkout: {problems}, roots {roots}"
    )


def test_preflight_lists_bytecode_problems(
    tmp_path, write_location_preflight, monkeypatch
):
    """The preflight lists the bytecode rule's line with the other refusals
    (r9 code 5). The fixture stubs the rule; this test plants one line
    through it."""
    checkout, make = write_location_preflight
    design = make("calculator")
    monkeypatch.setattr(
        cr,
        "bytecode_problems",
        lambda interpreter=None: ["synthetic cached bytecode problem"],
    )
    problems = cr.preflight(design, (cr.STAGES["calculator"].models[0],))
    assert "synthetic cached bytecode problem" in problems, (
        f"{CACHED_BYTECODE_RULE}: the preflight lists the bytecode rule's line: "
        f"{problems}"
    )


def test_preflight_lists_import_route_problems(
    tmp_path, write_location_preflight, monkeypatch
):
    """The preflight lists the import-route check's lines and runs it for a
    stage that spawns tool workers (G4). The fixture stubs the check; this
    test plants one line through it."""
    _, make = write_location_preflight
    design = make("calculator")
    calls = []

    def planted(**kwargs):
        calls.append(kwargs)
        return ["sentinel import route"]

    monkeypatch.setattr(cr, "import_route_problems", planted)
    problems = cr.preflight(design, (cr.STAGES["calculator"].models[0],))
    assert "sentinel import route" in problems and calls == [
        {"spawns_workers": True}
    ], (
        "a stage imports only its checkout and its interpreter's stdlib and "
        f"site-packages rule: {problems}, calls {calls}"
    )


RESERVED_MODEL_FOLDER_ARMS = {
    "reserved-run-log": ("run-log.jsonl", "run-log.jsonl"),
    "reserved-run-log-case": ("Run-Log.jsonl", "run-log.jsonl"),
    "reserved-admission-log": ("admission-log.jsonl", "admission-log.jsonl"),
    "reserved-resume": ("RESUME.json", "RESUME.json"),
    "reserved-run-log-tmp": (".run-log.jsonl.tmp", ".run-log.jsonl.tmp"),
    "reserved-admission-log-tmp": (
        ".admission-log.jsonl.tmp",
        ".admission-log.jsonl.tmp",
    ),
    "reserved-resume-tmp": (".RESUME.json.tmp", ".RESUME.json.tmp"),
    "reserved-manifest": ("manifest-x.json", "manifest-*.json"),
    "reserved-summary": ("run-summary-x.json", "run-summary-*.json"),
    "reserved-resume-archive": ("resume-x.json", "resume-*.json"),
    "reserved-resume-ignored": ("resume-ignored-x.json", "resume-ignored-*.json"),
    "reserved-in-flight": ("in-flight", "in-flight"),
}


WRITE_LOCATION_FAULTS = (
    "runs-absent",
    "runs-existing",
    "runs-link",
    "runs-ignored",
    "runs-case",
    "model-inside",
    "models-aliased",
    "model-checkout-root",
    "arm-inside",
    "dangling-anchor",
    "arms-aliased",
    "in-flight-arm",
    *RESERVED_MODEL_FOLDER_ARMS,
)


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("fault", WRITE_LOCATION_FAULTS)
def test_preflight_refuses_unsafe_write_locations(
    tmp_path, write_location_preflight, monkeypatch, kind, fault
):
    checkout, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    selected = (stage.models[0],)
    assert cr.preflight(design, selected) == [], (
        "write-location valid preflight control rule"
    )
    runs = Path(design["runs"])
    model = stage.models[-1]  # registered even when not requested
    folder = runs / model
    labels = stage.arms_for(model)
    arm = folder / design[stage.folder_key_for(model)][labels[0]]
    checkout_child = f"{kind}-{fault}-{tmp_path.name}"
    inside = checkout / checkout_child
    wording = "runner checkout"
    if fault == "runs-absent":
        design["runs"] = str(inside / "absent")
    elif fault == "runs-existing":
        inside.mkdir()
        design["runs"] = str(inside)
    elif fault == "runs-link":
        inside.mkdir()
        runs.symlink_to(inside, target_is_directory=True)
    elif fault == "runs-ignored":
        ignored = checkout / "output" / checkout_child
        ignored.mkdir(parents=True)
        design["runs"] = str(ignored)
    elif fault == "runs-case":
        alternate = checkout.with_name(checkout.name.swapcase())
        try:
            same = os.path.samestat(checkout.stat(), alternate.stat())
        except FileNotFoundError:
            same = False
        if not same:
            pytest.skip("the checkout volume distinguishes case")
        design["runs"] = str(alternate / tmp_path.name / "absent")
    elif fault == "model-inside":
        inside.mkdir()
        runs.mkdir()
        folder.symlink_to(inside, target_is_directory=True)
    elif fault == "models-aliased":
        shared = tmp_path / "shared-model-folder"
        shared.mkdir()
        runs.mkdir()
        for name in stage.models[-2:]:
            (runs / name).symlink_to(shared, target_is_directory=True)
        wording = "overlap across owners"
    elif fault == "model-checkout-root":
        runs.mkdir()
        folder.symlink_to(checkout, target_is_directory=True)
    elif fault == "arm-inside":
        inside.mkdir()
        folder.mkdir(parents=True)
        arm.symlink_to(inside, target_is_directory=True)
    elif fault == "dangling-anchor":
        runs.mkdir()
        target = inside / "absent-anchor.jsonl"
        (runs / "anchors.jsonl").symlink_to(target)
        assert not target.exists()
    elif fault in RESERVED_MODEL_FOLDER_ARMS:
        folder_value, _ = RESERVED_MODEL_FOLDER_ARMS[fault]
        design[stage.folder_key_for(model)][labels[0]] = folder_value
        if fault == "reserved-run-log-case":
            monkeypatch.setattr(cr.PathIdentity, "_name_rules", lambda *_: (True, True))
    elif fault == "arms-aliased":
        shared = tmp_path / "shared-arm-folder"
        shared.mkdir()
        folder.mkdir(parents=True)
        for label in labels[:2]:
            (folder / design[stage.folder_key_for(model)][label]).symlink_to(
                shared, target_is_directory=True
            )
        wording = "overlap across owners"
    else:
        households = arm / design["stage"] / "households"
        households.mkdir(parents=True)
        in_flight = folder / "in-flight"
        in_flight.mkdir()
        (in_flight / "arm-evidence").symlink_to(households, target_is_directory=True)
        wording = "overlap across owners"
    problems = cr.preflight(design, selected)
    if fault in RESERVED_MODEL_FOLDER_ARMS:
        folder_value, reserved = RESERVED_MODEL_FOLDER_ARMS[fault]
        arm_name = f"{stage.folder_key_for(model)}.{labels[0]}"
        assert any(
            "write location" in problem
            and arm_name in problem
            and repr(folder_value) in problem
            and reserved in problem
            for problem in problems
        ), (
            "stage write locations refuse reserved model-folder arm names rule: "
            f"{fault}: {problems}"
        )
    else:
        assert any("write location" in p and wording in p for p in problems), (
            f"stage write locations refuse unsafe {fault} rule: {problems}"
        )


RESERVED_ARM_CONTEXTS = (
    ("calculator", "arms", "gpt-6-luna"),
    ("calculator", "frontier_arms", "gemini-4-argon"),
    ("web", "arms", "gpt-6-luna"),
)


@pytest.mark.parametrize("kind,section,model", RESERVED_ARM_CONTEXTS)
@pytest.mark.parametrize("fault", RESERVED_MODEL_FOLDER_ARMS)
def test_reserved_model_folder_names_refuse_in_every_arm_section(
    write_location_preflight, monkeypatch, kind, section, model, fault
):
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    label = stage.arms_for(model)[0]
    folder_value, reserved = RESERVED_MODEL_FOLDER_ARMS[fault]
    if fault == "reserved-run-log-case":
        monkeypatch.setattr(cr.PathIdentity, "_name_rules", lambda *_: (True, True))
    design[section][label] = folder_value
    problems = cr.preflight(design, (stage.models[0],))
    assert any(
        "write location" in problem
        and f"{section}.{label}" in problem
        and repr(folder_value) in problem
        and reserved in problem
        for problem in problems
    ), (
        "stage write locations refuse reserved model-folder arm names rule: "
        f"{kind}/{section}/{fault}: {problems}"
    )


@pytest.mark.parametrize(
    "folder_value,reserved",
    [
        ("run-log.jsonl/nested", "run-log.jsonl"),
        ("manifest-x.json/nested", "manifest-*.json"),
        ("Manifest-x.json", "manifest-*.json"),
    ],
)
def test_reserved_model_folder_names_check_the_first_component_and_native_patterns(
    write_location_preflight, monkeypatch, folder_value, reserved
):
    _, make = write_location_preflight
    design = make("calculator")
    design["arms"]["pe3"] = folder_value
    monkeypatch.setattr(cr.PathIdentity, "_name_rules", lambda *_: (True, True))
    problems = cr.write_location_problems(design)
    assert any(
        "write location" in problem
        and "arms.pe3" in problem
        and repr(folder_value) in problem
        and reserved in problem
        for problem in problems
    ), (
        "stage write locations refuse reserved model-folder arm names rule: "
        f"first component and native patterns: {problems}"
    )


def test_reserved_model_file_cannot_contain_a_write_location_with_the_same_owner(
    write_location_preflight,
):
    _, make = write_location_preflight
    design = make("calculator")
    model_file = Path(design["runs"]) / "gpt-6-luna" / "run-log.jsonl"
    child = model_file / "synthetic-child"
    child.mkdir(parents=True)
    problems = cr.write_location_problems(design)
    assert any(
        "inside reserved model file" in problem
        and str(model_file) in problem
        and str(child) in problem
        and "even with the same owner" in problem
        and "across owners" not in problem
        for problem in problems
    ), f"model file destinations refuse same-owner child locations rule: {problems}"


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize(
    "section,folder_value",
    [
        ("arms", "manifest-x.txt"),
        ("arms", "run-log.jsonl-other"),
        ("stage", "run-log.jsonl"),
        ("stage", "manifest-x.json"),
    ],
)
def test_reserved_model_folder_names_leave_ordinary_arm_and_stage_names_usable(
    write_location_preflight, kind, section, folder_value
):
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    if section == "stage":
        design["stage"] = folder_value
    else:
        label = stage.arms_for("gpt-6-luna")[0]
        design[section][label] = folder_value
    problems = cr.preflight(design, (stage.models[0],))
    assert problems == [], (
        f"ordinary model-folder arm and stage names pass rule: {problems}"
    )


@pytest.mark.parametrize("kind,section,model", RESERVED_ARM_CONTEXTS)
def test_reserved_arm_folders_refuse_before_run_execute_and_converse(
    tmp_path, write_location_preflight, monkeypatch, capsys, kind, section, model
):
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    for registered_model in stage.models:
        profile = pilot.model_profile(registered_model)
        monkeypatch.setenv(pilot.provider_key(profile.model_id), "synthetic-unused-key")
    version = cr.importlib.metadata.version
    monkeypatch.setattr(
        cr.importlib.metadata,
        "version",
        lambda name: (
            pilot.GEMINI_SEARCH_PATCH_LITELLM if name == "litellm" else version(name)
        ),
    )
    calls = {"constructed": 0, "executed": 0, "converse": 0}

    def fake_converse(*_args, **_kwargs):
        calls["converse"] += 1
        return {}

    def fake_init(self, loaded, *, design_sha256):
        calls["constructed"] += 1
        self.design = loaded
        self.converse = fake_converse

    def fake_execute(self):
        calls["executed"] += 1
        self.converse(None, None, None, None, None)

    monkeypatch.setattr(cr.Run, "__init__", fake_init)
    monkeypatch.setattr(cr.Run, "execute", fake_execute)
    monkeypatch.setattr(pilot, "_require_engine", lambda _: None)
    monkeypatch.setattr(cr.signal, "signal", lambda *_: None)
    assert cr.preflight(design, stage.models) == [], (
        "reserved-name execute control passes real preflight rule"
    )
    path = tmp_path / "reserved-arm-design.json"
    path.write_text(json.dumps(design))
    assert cr.main(["run", str(path)]) == 0
    assert calls == {"constructed": 1, "executed": 1, "converse": 1}, (
        "ordinary arm reaches the counted fake conversation rule"
    )
    capsys.readouterr()
    calls.update(constructed=0, executed=0, converse=0)
    label = stage.arms_for(model)[0]
    design[section][label] = "run-log.jsonl"
    path.write_text(json.dumps(design))
    runs = Path(design["runs"])
    before = tuple(sorted(runs.rglob("*"))) if runs.exists() else None
    assert cr.main(["run", str(path)]) == 1
    output = capsys.readouterr().out
    assert output.startswith("The run cannot start:") and "Traceback" not in output
    assert f"{section}.{label}" in output and "run-log.jsonl" in output
    assert calls == {"constructed": 0, "executed": 0, "converse": 0}, (
        "reserved model-folder arm names refuse before execute and conversation rule"
    )
    after = tuple(sorted(runs.rglob("*"))) if runs.exists() else None
    assert after == before, (
        "reserved model-folder arm names refuse before any stage write rule"
    )


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("layout", ["external", "model-external", "arms-external"])
def test_preflight_accepts_separate_external_write_locations(
    tmp_path, write_location_preflight, kind, layout
):
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    model = stage.models[-1]
    folder = Path(design["runs"]) / model
    if layout == "external":
        Path(design["runs"]).mkdir()
    elif layout == "model-external":
        external = tmp_path / "external-model-folder"
        external.mkdir()
        folder.parent.mkdir()
        folder.symlink_to(external, target_is_directory=True)
    elif layout == "arms-external":
        folder.mkdir(parents=True)
        for n, label in enumerate(stage.arms_for(model)[:2]):
            external = tmp_path / f"external-arm-{n}"
            external.mkdir()
            (folder / design[stage.folder_key_for(model)][label]).symlink_to(
                external, target_is_directory=True
            )
    assert cr.preflight(design, (stage.models[0],)) == [], (
        "separate external write locations pass preflight rule"
    )


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize(
    "fault", ["model", "arm", "stage", "dangling-inside", "frozen-under-runs"]
)
def test_preflight_keeps_write_locations_apart_from_frozen_inputs(
    tmp_path, write_location_preflight, kind, fault
):
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    selected = (stage.models[0],)
    assert cr.preflight(design, selected) == [], "frozen-input valid control rule"
    runs = Path(design["runs"])
    model = "gpt-6-luna"
    folder = runs / model
    label = stage.arms_for(model)[0]
    arm = folder / design[stage.folder_key_for(model)][label]
    development = Path(design["development_runs"])
    finals = development / model / "pe3" / "mctest" / "households"
    finals.mkdir(parents=True)
    (finals / "synthetic.json").write_text('{"id": "synthetic-frozen-final"}')
    if fault == "model":
        runs.mkdir()
        folder.symlink_to(finals, target_is_directory=True)
    elif fault == "arm":
        folder.mkdir(parents=True)
        arm.symlink_to(development / model, target_is_directory=True)
    elif fault == "stage":
        arm.mkdir(parents=True)
        (arm / design["stage"]).symlink_to(
            development / model / "pe3", target_is_directory=True
        )
    elif fault == "dangling-inside":
        households = arm / design["stage"] / "households"
        households.parent.mkdir(parents=True)
        households.symlink_to(
            development / "absent" / "households", target_is_directory=True
        )
    else:
        runs.mkdir()
        frozen = runs / "frozen-registration.md"
        frozen.write_bytes(Path(design["preregistration"]).read_bytes())
        design["preregistration"] = str(frozen)
    problems = cr.preflight(design, selected)
    assert any(
        "write location" in problem
        and "overlaps frozen input" in problem
        and "stage destinations must stay apart from frozen inputs" in problem
        for problem in problems
    ), f"stage write locations stay apart from frozen inputs rule ({fault}): {problems}"


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("destination", ["households", "attempts"])
def test_preflight_refuses_dangling_household_write_locations(
    tmp_path, write_location_preflight, kind, destination
):
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    model = "gpt-6-luna"
    label = stage.arms_for(model)[0]
    households = (
        Path(design["runs"])
        / model
        / design[stage.folder_key_for(model)][label]
        / design["stage"]
        / "households"
    )
    location = households if destination == "households" else households / "attempts"
    location.parent.mkdir(parents=True)
    target = tmp_path / "absent-elsewhere" / destination
    location.symlink_to(target, target_is_directory=True)
    problems = cr.preflight(design, (stage.models[0],))
    expected = (
        f"write location {location} is a link to {target}, which does not exist; "
        "the stage could never create it"
    )
    assert expected in problems, (
        f"dangling household write locations refuse before spend rule: {problems}"
    )


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("destination", ["runs", "model", "in-flight", "host"])
def test_preflight_refuses_dangling_directory_write_locations(
    tmp_path, write_location_preflight, kind, destination
):
    """A link to an absent folder at the runs root, a model folder, its
    in-flight folder or host refuses before startup (r7 code 6): the stage's
    first mkdir there could never succeed. Links to existing folders elsewhere
    stay accepted (test_preflight_accepts_separate_external_write_locations)."""
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    runs = Path(design["runs"])
    folder = runs / "gpt-6-luna"
    location = {
        "runs": runs,
        "model": folder,
        "in-flight": folder / "in-flight",
        "host": runs / "host",
    }[destination]
    location.parent.mkdir(parents=True, exist_ok=True)
    if location.is_dir():
        # The fixture makes no stage folder; clear an empty one if it does.
        location.rmdir()
    target = tmp_path / "absent-elsewhere" / destination
    location.symlink_to(target, target_is_directory=True)
    problems = cr.preflight(design, (stage.models[0],))
    expected = (
        f"write location {location} is a link to {target}, which does not exist; "
        "the stage could never create it"
    )
    assert expected in problems, (
        f"dangling directory write locations refuse before startup rule: {problems}"
    )


def test_write_location_walk_does_not_enter_frozen_development(
    tmp_path, write_location_preflight, monkeypatch
):
    _, make = write_location_preflight
    design = make("calculator")
    development = Path(design["development_runs"])
    target = development / "synthetic-households"
    target.mkdir(parents=True)
    runs = Path(design["runs"])
    runs.mkdir()
    (runs / "gpt-6-luna").symlink_to(target, target_is_directory=True)
    scandir = cr.os.scandir
    entered = []

    def deny_frozen(path):
        if Path(path).resolve().is_relative_to(development):
            entered.append(Path(path))
            raise PermissionError("synthetic frozen-tree listing denial")
        return scandir(path)

    with monkeypatch.context() as patch:
        patch.setattr(cr.os, "scandir", deny_frozen)
        problems = cr.write_location_problems(design)
    assert not entered and any("overlaps frozen input" in p for p in problems), (
        "write-location walk stays outside frozen development rule: "
        f"{entered}; {problems}"
    )


def test_a_memory_error_in_the_write_location_walk_is_a_refusal(
    write_location_preflight, monkeypatch
):
    """An allocation failure while the write-location walk resolves a model
    folder (r6 code finding 5) refuses in the location rule's own words,
    naming the runs root, and preflight doesn't raise. The folder in the
    expected text comes from this test's own error message: the runner adds
    no path to a MemoryError."""
    rule = "a write-location walk MemoryError refuses naming the runs root rule"
    _, make = write_location_preflight
    design = make("calculator")
    stage = cr.STAGES["calculator"]
    folder = Path(design["runs"]) / stage.models[0]
    resolve = cr.PathIdentity.resolve
    failed = []

    def exhausted(identities, value):
        if os.fspath(value) == str(folder) and not failed:
            failed.append(value)
            raise MemoryError(f"{value}: synthetic allocation failure")
        return resolve(identities, value)

    monkeypatch.setattr(cr.PathIdentity, "resolve", exhausted)
    try:
        problems = cr.preflight(design, (stage.models[0],))
    except MemoryError as error:
        pytest.fail(f"{rule}: preflight raised {error!r}")
    expected = (
        f"write location layout for runs {design['runs']!r} cannot be checked: "
        f"MemoryError: {folder}: synthetic allocation failure"
    )
    assert failed and expected in problems, f"{rule}: {failed}; {problems}"


def test_a_memory_error_outside_the_walk_reaches_the_preflight_catch_all(
    write_location_preflight, monkeypatch
):
    """A MemoryError past the location rule reaches preflight's catch-all,
    which refuses in its own words naming the runs root (r6 code finding 5):
    an allocation failure doesn't make the design malformed."""
    rule = "preflight catch-all refuses a MemoryError naming the runs root rule"
    _, make = write_location_preflight
    design = make("calculator")
    stage = cr.STAGES["calculator"]

    def exhausted(*_):
        raise MemoryError("synthetic allocation failure")

    monkeypatch.setattr(cr, "leftover_stage_problems", exhausted)
    try:
        problems = cr.preflight(design, (stage.models[0],))
    except MemoryError as error:
        pytest.fail(f"{rule}: preflight raised {error!r}")
    expected = (
        f"the design for runs {design['runs']!r} cannot be checked: "
        "MemoryError: synthetic allocation failure"
    )
    assert problems[-1:] == [expected] and not any(
        "the design is malformed" in problem for problem in problems
    ), f"{rule}: {problems}"


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("entry", ["arm", "in-flight"])
def test_preflight_stats_dangling_arm_entries_before_skipping_names(
    tmp_path, write_location_preflight, kind, entry
):
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    model = "gpt-6-luna"
    folder = Path(design["runs"]) / model
    folder.mkdir(parents=True)
    name = (
        design[stage.folder_key_for(model)][stage.arms_for(model)[0]]
        if entry == "arm"
        else "in-flight"
    )
    link = folder / name
    link.symlink_to(tmp_path / "absent-listed-entry", target_is_directory=True)
    problems = cr.preflight(design, (stage.models[0],))
    assert any(f"{link}: [Errno 2]" in problem for problem in problems), (
        f"listed arm entries are statted before skipping in-flight rule: {problems}"
    )


# r8 code 9: values the gate's one_component refuses (layouts.md:54-74).
FOLDER_VALUES = {
    "sub-folder": "outer/inner/deeper",
    "two-part": "a/b",
    "dot-dot": "..",
    "absolute": "/abs",
    "empty": "",
    "nul": "a\0b",
    "long": "a" * 256,
}


def bad_folder(design, kind, where, value):
    """Set the stage, or the first model's first arm, to ``value``; return the
    preflight's refusal."""
    if where == "stage":
        design["stage"] = value
        return f"the design's stage must be one ordinary path component: {value!r}"
    stage = cr.STAGES[kind]
    model = stage.models[0]
    key, label = stage.folder_key_for(model), stage.arms_for(model)[0]
    design[key][label] = value
    return f"the design's {key}.{label} must be one ordinary path component: {value!r}"


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("where", ["stage", "arm"])
@pytest.mark.parametrize("value", list(FOLDER_VALUES.values()), ids=list(FOLDER_VALUES))
def test_preflight_refuses_multi_component_stage_and_arm_folders(
    tmp_path, write_location_preflight, kind, where, value
):
    """Every check below the arms check joins these values to runs; each must
    be one component, by the gate's test, before any of them runs."""
    _, make = write_location_preflight
    design = make(kind)
    refusal = bad_folder(design, kind, where, value)
    before = sorted(tmp_path.rglob("*"))
    problems = cr.preflight(design, (cr.STAGES[kind].models[0],))
    after = sorted(tmp_path.rglob("*"))
    assert problems == [refusal] and after == before, (
        "stage and arm folders are one ordinary path component rule: "
        f"{problems}; the tree changed: {after != before}"
    )


# r9 code 7: the longest path a stage writes fits before spend. The cases are
# sized by literal formulas from the names they set, never by the builder:
# M = 21 (gemini-3.5-flash-lite, the longest model name in both kinds), F the
# folder of that model's longest arm label, S the stage folder (7), B that
# label (15 or 7) and b an id's UTF-8 bytes. The households folder is
# H = R + M + F + S + 14; an attempts temp is H + b + 39 and its final
# H + b + 17; a households temp H + b + 28; an in-flight temp R + M + b + B + 42;
# the push snapshot's temp R + 115. A temporary name ends in sixteen 0.
LONGEST_RULE = "the longest path a stage writes fits before spend rule"
LONGEST_MODEL = "gemini-3.5-flash-lite"
ZEROS = "0" * 16
SNAPSHOT_TEMP = f".anchors.{'0' * 64}.push-snapshot.jsonl.{ZEROS}.tmp"


def padded_path(base: Path, total: int, fill: str = "p") -> Path:
    """A path of exactly `total` bytes under `base`, of components of at most
    200 characters each."""
    remaining = total - len(os.fsencode(str(base)))
    assert remaining > 1, f"{base} leaves no room for {total} bytes"
    count = -(-remaining // 201)
    size, longer = divmod(remaining - count, count)
    sizes = [size + 1] * longer + [size] * (count - longer)
    path = base.joinpath(*(fill * n for n in sizes))
    assert len(os.fsencode(str(path))) == total and 0 < min(sizes) <= max(sizes) <= 200
    return path


def longest_path_line(path, count: int) -> str:
    return (
        f"the stage would write {path} ({count} bytes); this host's paths must be "
        "shorter than 1024 bytes: shorten the runs root, a linked folder's path "
        "or the names"
    )


def longest_name_line(name: str, characters: int) -> str:
    return (
        f"the stage would write a file named {name} ({characters} characters), "
        "past NAME_MAX (255)"
    )


def one_character_folders(design, kind):
    """Distinct one-character folders, a to g for the calculator arms in ARMS
    order, a and b for the frontier arms and the web arms, and stage s."""
    if kind == "calculator":
        design["arms"] = dict(zip(cr.ARMS, "abcdefg"))
        design["frontier_arms"] = dict(zip(cr.FRONTIER_ARMS, "ab"))
    else:
        design["arms"] = dict(zip(cr.WEB_ARMS, "ab"))
    design["stage"] = "s"


def existing_folder(tmp_path: Path, total: int, fill: str) -> Path:
    """An existing directory of exactly `total` bytes under tmp_path."""
    folder = padded_path(tmp_path, total, fill)
    folder.mkdir(parents=True)
    return folder


LONGEST_CASES = [
    (case, kind)
    for case in (
        "deep-runs",
        "temp-only",
        "push-snapshot-temp",
        "in-flight-longest",
        "long-household-id",
        "linked-model-folder",
        "linked-arm-folder",
        "mixed-width-name",
        "mixed-width-path",
        "linked-host",
        "just-fits",
    )
    for kind in ("calculator", "web")
    # Web labels are at most 7 characters: an attempts temp leads every
    # in-flight temp there.
    if (case, kind) != ("in-flight-longest", "web")
]


def plant_longest_write_case(tmp_path, design, case, kind):
    """Plant `case` on `design`; return the line the preflight must list, or
    None for a control."""
    calculator = kind == "calculator"
    label = "loo-labels-flat" if calculator else "web+pe3"
    runs = Path(design["runs"])
    design["draw_order"] = ["h" * 6]
    attempt = f".{'h' * 6}-3.json.{ZEROS}.tmp"
    expected = None
    if case == "deep-runs":
        # H = 1,000: the households temp (1,034), the archive temp (1,045) and
        # the in-flight temp (1,027) cross; the push snapshot's temp is longest.
        runs = padded_path(tmp_path, 943 if calculator else 951)
        expected = longest_path_line(runs / SNAPSHOT_TEMP, 1058 if calculator else 1066)
    elif case == "temp-only":
        # H = 990: the archive temp, 1,035, is the unique longest; every final fits.
        design["stage"] = "s" * 30
        design["arms"][label] = "f" * 30
        runs = padded_path(tmp_path, 895)
        expected = longest_path_line(
            runs
            / LONGEST_MODEL
            / ("f" * 30)
            / ("s" * 30)
            / "households"
            / "attempts"
            / attempt,
            1035,
        )
    elif case in ("push-snapshot-temp", "just-fits"):
        one_character_folders(design, kind)
        if case == "push-snapshot-temp":
            runs = padded_path(tmp_path, 909)
            expected = longest_path_line(runs / SNAPSHOT_TEMP, 1024)
        else:
            runs = padded_path(tmp_path, 908)
    elif case == "in-flight-longest":
        one_character_folders(design, kind)
        design["draw_order"] = ["h" * 60]
        runs = padded_path(tmp_path, 886)
        expected = longest_path_line(
            runs
            / LONGEST_MODEL
            / "in-flight"
            / ("h" * 60)
            / f".loo-labels-flat-3.json.{ZEROS}.tmp",
            1024,
        )
    elif case == "long-household-id":
        design["draw_order"] = ["h" * 228]
        expected = longest_name_line(f".{'h' * 228}-3.json.{ZEROS}.tmp", 257)
    elif case == "linked-model-folder":
        # Expanded, the attempts folder is 999 bytes and its archive temp 1,035.
        target = existing_folder(tmp_path, 955 if calculator else 963, "d")
        runs.mkdir()
        (runs / LONGEST_MODEL).symlink_to(target, target_is_directory=True)
        expected = longest_path_line(
            target
            / design["arms"][label]
            / "confirm"
            / "households"
            / "attempts"
            / attempt,
            1035,
        )
    elif case == "linked-arm-folder":
        target = existing_folder(tmp_path, 971, "e")
        (runs / LONGEST_MODEL).mkdir(parents=True)
        (runs / LONGEST_MODEL / design["arms"][label]).symlink_to(
            target, target_is_directory=True
        )
        expected = longest_path_line(
            target / "confirm" / "households" / "attempts" / attempt, 1035
        )
    elif case == "mixed-width-name":
        # The CJK id has more bytes (300), the ASCII id more characters.
        design["draw_order"] = ["a" * 228, "名" * 100]
        expected = longest_name_line(f".{'a' * 228}-3.json.{ZEROS}.tmp", 257)
    elif case == "mixed-width-path":
        # H = 685: the CJK id's archive temp is exactly 1,024 bytes.
        design["draw_order"] = ["a" * 200, "名" * 100]
        runs = padded_path(tmp_path, 628 if calculator else 636)
        expected = longest_path_line(
            runs
            / LONGEST_MODEL
            / design["arms"][label]
            / "confirm"
            / "households"
            / "attempts"
            / f".{'名' * 100}-3.json.{ZEROS}.tmp",
            1024,
        )
    elif case == "linked-host":
        # Expanded, host.json's temporary form is 1,014 bytes and
        # clamshell-guard.log, written in place, 1,002.
        target = existing_folder(tmp_path, 982, "k")
        runs.mkdir()
        (runs / "host").symlink_to(target, target_is_directory=True)
    design["runs"] = str(runs)
    return expected


@pytest.mark.parametrize(
    "case, kind", LONGEST_CASES, ids=[f"{case}-{kind}" for case, kind in LONGEST_CASES]
)
def test_preflight_refuses_a_stage_whose_longest_write_passes_path_max(
    tmp_path, write_location_preflight, case, kind
):
    """Before spend, every path the stage will create is shorter than 1,024
    bytes, as passed and with its folders' links followed, a file written
    whole counted by its temporary name, and every name is within 255
    characters (r9 code 7). The draw comparison follows and adds its own
    line, so other lines may be listed beside the expected one."""
    assert tmp_path == tmp_path.resolve(), "the two spellings agree under tmp_path"
    _, make = write_location_preflight
    design = make(kind)
    expected = plant_longest_write_case(tmp_path, design, case, kind)
    before = sorted(tmp_path.rglob("*"))
    problems = cr.preflight(design, (cr.STAGES[kind].models[0],))
    after = sorted(tmp_path.rglob("*"))
    if expected is None:
        assert not any(
            problem.startswith("the stage would write ") for problem in problems
        ), f"{LONGEST_RULE}: a control refused: {problems}"
    else:
        assert expected in problems and after == before, (
            f"{LONGEST_RULE}: expected {expected!r} in {problems}; "
            f"the tree changed: {after != before}"
        )


# r9 code 7, test 2: the writers' families, by a literal table, not the
# runner's constants. Each pattern is matched against a path relative to the
# runs root, with its last name unwrapped when it is a temporary write.
WRITE_FAMILIES = {
    "in-flight": r"(?P<model>[^/]+)/in-flight/[^/]+/[^/]+-[0-9]+\.json",
    "household": r"(?P<model>[^/]+)/(?P<arm>[^/]+)/[^/]+/households/[^/]+\.json",
    "attempt": (
        r"(?P<model>[^/]+)/(?P<arm>[^/]+)/[^/]+/households/attempts/[^/]+-[0-9]+\.json"
    ),
    "model-file": (
        r"(?P<model>[^/]+)/(?P<name>run-log\.jsonl|admission-log\.jsonl|RESUME\.json)"
    ),
    "manifest": r"(?P<model>[^/]+)/manifest-[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{6}Z\.json",
    "run-summary": (
        r"(?P<model>[^/]+)/run-summary-[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{6}Z\.json"
    ),
    "resume": (
        r"(?P<model>[^/]+)/(?P<name>resume|resume-ignored)-[0-9]+\.[0-9]{3}\.json"
    ),
    "host": (
        r"host/(?P<name>host\.json|host-log\.jsonl|host-error\.txt"
        r"|clamshell-guard\.log|pmset\.log)"
    ),
    "root": r"(?P<name>anchors\.jsonl|anchor-pushes\.jsonl|stage\.lock)",
    "push-snapshot": r"anchors\.[0-9a-f]{64}\.push-snapshot\.jsonl",
}
TEMPORARY_FORM = re.compile(r"\.(?P<name>.+)\.[0-9a-f]{16}\.tmp")
BOUND_RULE = "the longest-write candidates bound every path a stage writes rule"


def write_key(root: Path, path, temporary: bool):
    """(family, temporary or final, model, arm, name) of `path` under `root`,
    or None when no family matches."""
    parts = Path(path).relative_to(root).parts
    last = parts[-1]
    if temporary:
        unwrapped = TEMPORARY_FORM.fullmatch(last)
        if unwrapped is None:
            return None
        last = unwrapped["name"]
    relative = "/".join((*parts[:-1], last))
    for family, pattern in WRITE_FAMILIES.items():
        found = re.fullmatch(pattern, relative)
        if found:
            groups = found.groupdict()
            return (
                family,
                "temporary" if temporary else "final",
                groups.get("model") or "",
                groups.get("arm") or "",
                groups.get("name") or "",
            )
    return None


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_longest_write_bounds_every_path_a_stage_writes(world, monkeypatch, kind):
    """Every path a run writes under its runs root, temporary or final, has a
    candidate of the same family, model, arm and fixed name at least as long,
    and a candidate counts a temporary form exactly when its writer makes one
    (r9 code 7). The run forces a provider rerun, an operator pause with its
    RESUME.json and rename, both archives and the final push."""
    replaced = []
    real_replace = os.replace

    def recording_replace(src, dst, *args, **kwargs):
        replaced.append((os.fspath(src), os.fspath(dst)))
        return real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", recording_replace)
    model = "gpt-6-luna"
    if kind == "calculator":
        w = world(models=(model, "gemini-4-argon"))
        rerun, paused = "pe", "pe3"
    else:
        w = world(kind="web", models=(model,))
        rerun, paused = "web", "web+pe3"
    sid = w.draw_order[0]
    w.provider.specs = {
        (model, rerun, sid, 1): {
            "status": "provider_error",
            "error": "RateLimitError: synthetic transport",
        },
        (model, paused, sid, 1): {
            "status": "provider_error",
            "error": "AuthenticationError: synthetic account",
            "turns": 0,
            "resume_after": 0.03,
        },
    }
    w.execute()
    root = w.runs()
    recorded = []
    for src, dst in replaced:
        for path, temporary in ((src, True), (dst, False)):
            if Path(path).is_relative_to(root):
                recorded.append((Path(path), temporary))
    recorded += [(path, False) for path in root.rglob("*") if path.is_file()]
    keys = {
        (path, temporary): write_key(root, path, temporary)
        for path, temporary in recorded
    }
    # (a) every recorded or listed path matches a family.
    unmatched = sorted(str(path) for (path, _), key in keys.items() if key is None)
    assert not unmatched, f"{BOUND_RULE}: writes the table doesn't name: {unmatched}"
    # (b) the run forced each writer.
    found = set(keys.values())
    fixed = {
        ("model-file", "run-log.jsonl"),
        ("model-file", "admission-log.jsonl"),
        ("model-file", "RESUME.json"),
        ("host", "host.json"),
        ("host", "host-log.jsonl"),
        ("host", "clamshell-guard.log"),
        ("host", "pmset.log"),
        ("root", "anchors.jsonl"),
        ("root", "anchor-pushes.jsonl"),
    }
    temporaries = {
        "in-flight",
        "household",
        "attempt",
        "model-file",
        "manifest",
        "run-summary",
        "host",
        "push-snapshot",
    }
    assert (
        {key[0] for key in found} == set(WRITE_FAMILIES)
        and fixed <= {(key[0], key[4]) for key in found}
        and temporaries <= {key[0] for key in found if key[1] == "temporary"}
        and {("model-file", "RESUME.json"), ("host", "host.json")}
        <= {(key[0], key[4]) for key in found if key[1] == "temporary"}
    ), f"{BOUND_RULE}: the run didn't force every writer: {sorted(found)}"
    # (c) each path has a candidate with its key at least as long in bytes.
    candidates = cr.longest_write_paths(w.design)
    bounds: dict = {}
    for path, whole in candidates:
        forms = [(path, False)]
        if whole:
            forms.append((path.parent / f".{path.name}.{'0' * 16}.tmp", True))
        for form, temporary in forms:
            key = write_key(root, form, temporary)
            if key is not None:
                size = len(os.fsencode(str(form)))
                bounds[key] = max(bounds.get(key, 0), size)
    short = sorted(
        (str(path), len(os.fsencode(str(path))), bounds.get(key))
        for (path, _), key in keys.items()
        if bounds.get(key, -1) < len(os.fsencode(str(path)))
    )
    assert not short, f"{BOUND_RULE}: paths no candidate bounds: {short}"
    # (d) a candidate is whole exactly when its writer makes a temporary form.
    written_whole = {(key[0], key[4]) for key in found if key[1] == "temporary"}
    wrong = sorted(
        (str(path), whole)
        for path, whole in candidates
        if (key := write_key(root, path, False)) is not None
        and whole != ((key[0], key[4]) in written_whole)
    )
    assert not wrong, f"{BOUND_RULE}: candidates with the wrong temporary form: {wrong}"


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_preflight_lists_workers_with_folder_refusals(
    tmp_path, write_location_preflight, kind
):
    """A design that reaches the folder guard lists its workers and folder
    refusals together (r9 code 9ii)."""
    _, make = write_location_preflight
    design = make(kind)
    design["stage"] = "/abs"
    design["workers"] = 5
    before = sorted(tmp_path.rglob("*"))
    problems = cr.preflight(design, (cr.STAGES[kind].models[0],))
    after = sorted(tmp_path.rglob("*"))
    assert (
        problems
        == [
            "the design's workers must be at most 4: 5",
            "the design's stage must be one ordinary path component: '/abs'",
        ]
        and after == before
    ), (
        "a workers refusal is listed with the folder refusals rule: "
        f"{problems}; the tree changed: {after != before}"
    )


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_a_dangling_transit_link_under_a_sub_folder_arm_refuses_before_spend(
    tmp_path, write_location_preflight, monkeypatch, capsys, kind
):
    """The failing layout (layouts.md:54-64): the arm value outer/inner/deeper,
    with outer/inner real and deeper a dangling link, passes every scan, and
    only the first final write's mkdir fails, after paid attempts. main refuses
    it at the preflight, before the stage lock."""
    rule = "stage and arm folders are one ordinary path component rule"
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    for model in stage.models:
        profile = pilot.model_profile(model)
        monkeypatch.setenv(pilot.provider_key(profile.model_id), "synthetic-unused-key")
    refusal = bad_folder(design, kind, "arm", FOLDER_VALUES["sub-folder"])
    runs = Path(design["runs"])
    inner = runs / stage.models[0] / "outer" / "inner"
    inner.mkdir(parents=True)
    (inner / "deeper").symlink_to(tmp_path / "absent-arm", target_is_directory=True)
    path = tmp_path / "sub-folder-arm-design.json"
    path.write_text(json.dumps(design))
    monkeypatch.setattr(
        pilot, "_require_engine", lambda _: pytest.fail(f"{rule}: preflight passed")
    )
    monkeypatch.setattr(cr.signal, "signal", lambda *_: None)
    before = sorted(runs.rglob("*"))
    capsys.readouterr()  # the fixture's setup output, so the read below is main's
    status = cr.main(["run", str(path)])
    output = capsys.readouterr().out
    after = sorted(runs.rglob("*"))
    assert (
        status == 1
        and output == f"The run cannot start:\n- {refusal}\n"
        and after == before
        and not os.path.lexists(runs / "stage.lock")
    ), f"{rule}: main gave {status} and {output!r}; the runs tree changed: {after}"


def test_web_write_locations_refuse_an_escaped_calculator_arm(
    tmp_path, write_location_preflight
):
    _, make = write_location_preflight
    design = make("web")
    assert cr.preflight(design, (cr.WEB_MODELS[0],)) == [], (
        "write-location valid preflight control rule"
    )
    calculator = json.loads(Path(design["calculator"]["path"]).read_text())
    stage = cr.STAGES["calculator"]
    model = stage.models[-1]
    calculator_model = Path(calculator["runs"]) / model
    calculator_model.mkdir(parents=True)
    escaped_arm = tmp_path / "escaped-calculator-arm"
    households = escaped_arm / calculator["stage"] / "households"
    households.mkdir(parents=True)
    (
        calculator_model
        / calculator[stage.folder_key_for(model)][stage.arms_for(model)[0]]
    ).symlink_to(escaped_arm, target_is_directory=True)
    web_model = Path(design["runs"]) / cr.WEB_MODELS[-1]
    web_model.mkdir(parents=True)
    (web_model / design["arms"]["web"]).symlink_to(households, target_is_directory=True)
    problems = cr.preflight(design, (cr.WEB_MODELS[0],))
    assert any(
        "write location" in p and "other-stage evidence" in p for p in problems
    ), f"web write locations avoid escaped calculator arm evidence rule: {problems}"


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_preflight_requires_strict_arm_nesting_inside_its_model(
    tmp_path, write_location_preflight, kind
):
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    selected = (stage.models[0],)
    assert cr.preflight(design, selected) == [], (
        "write-location valid preflight control rule"
    )
    model = stage.models[-1]
    folder = Path(design["runs"]) / model
    arm = design[stage.folder_key_for(model)][stage.arms_for(model)[0]]
    households = folder / arm / design["stage"] / "households"
    households.parent.mkdir(parents=True)
    households.symlink_to(folder, target_is_directory=True)
    separate_in_flight = tmp_path / "separate-in-flight"
    separate_in_flight.mkdir()
    (folder / "in-flight").symlink_to(separate_in_flight, target_is_directory=True)
    problems = cr.preflight(design, selected)
    pair = f"write locations {folder} and {households} overlap across owners"
    assert any(pair in problem for problem in problems), (
        f"own-model arm exception requires strict nesting rule: {pair}; {problems}"
    )


def test_web_write_locations_follow_calculator_extras_inside_the_checkout(
    tmp_path, write_location_preflight
):
    checkout, make = write_location_preflight
    design = make("web")
    selected = (cr.WEB_MODELS[0],)
    assert cr.preflight(design, selected) == [], (
        "write-location valid preflight control rule"
    )
    calculator = json.loads(Path(design["calculator"]["path"]).read_text())
    calculator_model = Path(calculator["runs"]) / cr.STAGES["calculator"].models[-1]
    calculator_model.parent.mkdir()
    inside = checkout / "output" / tmp_path.name
    inside.mkdir(parents=True)
    calculator_model.symlink_to(inside, target_is_directory=True)
    shared = tmp_path / "shared-external-evidence"
    shared.mkdir()
    extra = calculator_model / "extra"
    extra.symlink_to(shared, target_is_directory=True)
    web_model = Path(design["runs"]) / cr.WEB_MODELS[-1]
    web_model.mkdir(parents=True)
    (web_model / design["arms"]["web"]).symlink_to(shared, target_is_directory=True)
    problems = cr.preflight(design, selected)
    assert any(
        "write location" in problem
        and "other-stage evidence" in problem
        and str(extra) in problem
        for problem in problems
    ), (
        "web write locations follow calculator extras behind checkout links rule: "
        f"{problems}"
    )


@pytest.mark.parametrize("kind", ["calculator", "web"])
def test_preflight_accepts_case_aliases_in_prepared_empty_write_folders(
    write_location_preflight, kind
):
    checkout, make = write_location_preflight
    alternate = checkout.with_name(checkout.name.swapcase())
    try:
        same = os.path.samestat(checkout.stat(), alternate.stat())
    except FileNotFoundError:
        same = False
    if not same:
        pytest.skip("the checkout volume distinguishes case")
    design = make(kind)
    stage = cr.STAGES[kind]
    for model in stage.models:
        folder = Path(design["runs"]) / model
        (folder / "IN-FLIGHT").mkdir(parents=True)
        for label in stage.arms_for(model):
            arm = design[stage.folder_key_for(model)][label]
            (
                folder
                / arm.upper()
                / design["stage"].upper()
                / "HOUSEHOLDS"
                / "ATTEMPTS"
            ).mkdir(parents=True)
    problems = cr.preflight(design, (stage.models[0],))
    assert problems == [], (
        f"native case aliases preserve prepared write-folder ownership rule: {problems}"
    )


def absent_runs_root_aliases(tmp_path, spelling):
    """Probe the volume independently; neither candidate root exists yet."""
    names = (
        ("FutureRuns", "fUTURErUNS")
        if spelling == "case"
        else ("Caf\u00e9", "Cafe\u0301")
    )
    probe = tmp_path / "native-root-name-probe"
    probe.mkdir()
    first, second = (probe / name for name in names)
    first.mkdir()
    try:
        equivalent = os.path.samestat(first.stat(), second.stat())
    except FileNotFoundError:
        equivalent = False
    if not equivalent:
        pytest.skip(f"the volume distinguishes {spelling} spellings")
    candidates = tuple(tmp_path / name for name in names)
    assert all(not path.exists() for path in candidates), (
        "native runs-root aliases must both be absent before preflight"
    )
    return candidates


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("spelling", ["case", "canonical"])
@pytest.mark.parametrize("direction", ["same", "inside", "contains"])
def test_preflight_compares_runs_roots_by_native_names(
    tmp_path, write_location_preflight, kind, spelling, direction
):
    _, make = write_location_preflight
    design = make(kind)
    first, second = absent_runs_root_aliases(tmp_path, spelling)
    no_tools = first / "nested" if direction == "contains" else first
    own = second / "nested" if direction == "inside" else second
    design["runs"] = str(own)
    design["no_tools"]["runs"] = str(no_tools)
    if kind == "web":
        linked = Path(design["calculator"]["path"])
        calculator = json.loads(linked.read_text())
        calculator["no_tools"] = dict(design["no_tools"])
        linked.write_text(json.dumps(calculator))
        design["calculator"]["sha256"] = cr.sha256_file(linked)
    selected = (cr.STAGES[kind].models[0],)
    problems = cr.preflight(design, selected)
    expected = f"the no-tools and {kind} runs roots overlap"
    assert expected in problems, (
        f"runner no-tools roots use native name identity rule: {problems}"
    )
    design["runs"] = str(tmp_path / f"{first.name}-sibling")
    assert cr.preflight(design, selected) == [], (
        "runner no-tools roots permit a sibling with the same name prefix rule"
    )


@pytest.mark.parametrize("root", ["no_tools", "calculator"])
@pytest.mark.parametrize("spelling", ["case", "canonical"])
@pytest.mark.parametrize("direction", ["same", "inside", "contains"])
def test_web_preflight_compares_runs_roots_by_native_names(
    tmp_path, write_location_preflight, root, spelling, direction
):
    _, make = write_location_preflight
    design = make("web")
    first, second = absent_runs_root_aliases(tmp_path, spelling)
    other = first / "nested" if direction == "contains" else first
    own = second / "nested" if direction == "inside" else second
    linked = Path(design["calculator"]["path"])
    calculator = json.loads(linked.read_text())
    if root == "no_tools":
        design["no_tools"]["runs"] = str(other)
        calculator["no_tools"] = dict(design["no_tools"])
    else:
        calculator["runs"] = str(other)
    linked.write_text(json.dumps(calculator))
    design["calculator"]["sha256"] = cr.sha256_file(linked)
    design["runs"] = str(own)
    problems = cr.web_preflight(design)
    assert problems == [
        "the web runs root overlaps the no-tools or calculator runs root"
    ], f"runner web roots use native name identity rule: {problems}"
    design["runs"] = str(tmp_path / f"{first.name}-sibling")
    assert cr.web_preflight(design) == [], (
        "runner web roots permit a sibling with the same name prefix rule"
    )


# ---------------------------------------------------------------- fresh-stage files


def complete_orphan_manifest(design, stage, model, expected):
    """A complete synthetic manifest, distinct from a hash-only leftover."""
    labels = stage.arms_for(model)
    profiles = {label: cr.arm_profile(model, label) for label in labels}
    profile = profiles[stage.calculator_label]

    def arm_settings(profile):
        settings = {
            "tool_notice_sha256": hashlib.sha256(profile.notice.encode()).hexdigest(),
            **pilot.profile_treatment(profile),
            "tool_version": profile.tool_version,
            "request_timeout_seconds": 60.0,
        }
        if stage.kind == "web":
            settings.update(
                web_search_tool=pilot.web_search_tool(profile),
                benchmark_search_rule=profile.benchmark_search_rule,
                web_timeouts_retried=False,
                search_usd_per_1k=pilot.SEARCH_USD_PER_1K[profile.provider],
            )
        return settings

    folders = {
        label: str(
            Path(design["runs"])
            / model
            / design[stage.folder_key_for(model)][label]
            / design["stage"]
            / "households"
        )
        for label in labels
    }
    pins = dict.fromkeys(
        (
            "script_sha256",
            "harness_sha256",
            "fix_module_sha256",
            "board_reference_sha256",
            "prompt_wording_sha256",
        ),
        "0" * 64,
    )
    return {
        **pins,
        "design_sha256": expected,
        "started_at_utc": "2000-01-01T00:00:00Z",
        "git_head": design["run_commit"],
        "git_dirty": False,
        "treatment_commit": cr.TREATMENT_COMMIT,
        "versions": {"policyengine-us": ENGINE},
        "fix_module": "fixture-fix.py",
        "board": design["board"],
        "board_engine": design["engine"],
        "model": model,
        "model_id": profile.model_id,
        "api": profile.api,
        "answer_contract": profile.contract,
        "prompt_version": cr.PROMPT_VERSION,
        "request_timeout_seconds": 60.0,
        "turn_cap": pilot.TOOL_TURN_CAP,
        "max_calculations_per_turn": pilot.MAX_CALCULATIONS_PER_TURN,
        "tool_timeout_seconds": pilot.TOOL_TIMEOUT_SECONDS,
        "arms": {
            label: {
                "arm": cr.arm_string(label),
                "features": sorted(profiles[label].tool_features),
            }
            for label in labels
        },
        "arm_settings": {label: arm_settings(profiles[label]) for label in labels},
        "folders": folders,
        "cap_usd": design["caps"][model],
        "reserve_usd": design["reserves"][model],
        "overall_cap_usd": design["overall_cap"],
        "ceiling_usd": design["overall_cap"] + cr.CEILING_MARGIN,
        "spent_before_usd": design["spent_before"],
        "lanes": {1: design["draw_order"][::2], 2: design["draw_order"][1::2]},
        "no_scored_output": [],
        "workers": design["workers"],
        "attempt_deadline_seconds": cr.ATTEMPT_DEADLINE,
        "anchor_seconds": cr.ANCHOR_SECONDS,
        "anchor_command": design["anchor_command"],
    }


FRESH_STAGE_LEFTOVERS = (
    "admission",
    "manifest-bound",
    "manifest-complete",
    "attempt-archive",
    "host-meta",
    "host-error",
    "host-guard",
    "host-power",
    "dangling-run-log",
    "dangling-host-log",
    "anchors",
    "anchor-pushes",
    "anchor-other",
    "anchors-uppercase",
    "stage-lock",
)


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("leftover", FRESH_STAGE_LEFTOVERS)
def test_preflight_refuses_leftover_stage_evidence(
    tmp_path, write_location_preflight, kind, leftover
):
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    selected = (stage.models[0],)
    expected = hashlib.sha256(json.dumps(design).encode()).hexdigest()
    assert cr.preflight(design, selected, expected) == [], (
        "fresh-stage valid preflight control rule"
    )
    root = Path(design["runs"])
    model = stage.models[-1]
    folder = root / model
    wording = "already holds root evidence"
    if leftover == "admission":
        folder.mkdir(parents=True)
        (folder / "admission-log.jsonl").write_text("{}\n")
        wording = "already holds admission log"
    elif leftover.startswith("manifest-"):
        folder.mkdir(parents=True)
        manifest = (
            {"design_sha256": expected}
            if leftover == "manifest-bound"
            else complete_orphan_manifest(design, stage, model, expected)
        )
        (folder / "manifest-orphan.json").write_text(json.dumps(manifest))
        wording = "already holds manifests"
    elif leftover == "attempt-archive":
        arm = design[stage.folder_key_for(model)][stage.arms_for(model)[0]]
        attempts = folder / arm / design["stage"] / "households" / "attempts"
        attempts.mkdir(parents=True)
        (attempts / "orphan-1.json").write_text("{}\n")
        wording = "already holds attempt archives"
    elif leftover.startswith("host-"):
        host = root / "host"
        host.mkdir(parents=True)
        name = {
            "host-meta": "host.json",
            "host-error": "host-error.txt",
            "host-guard": "clamshell-guard.log",
            "host-power": "pmset.log",
        }[leftover]
        (host / name).write_text("orphan host evidence\n")
        wording = "already holds host evidence"
    elif leftover == "dangling-run-log":
        folder.mkdir(parents=True)
        (folder / "run-log.jsonl").symlink_to(tmp_path / "absent-run-log")
        wording = "already holds records"
    elif leftover == "dangling-host-log":
        host = root / "host"
        host.mkdir(parents=True)
        (host / "host-log.jsonl").symlink_to(host / "host.json")
        assert not (host / "host.json").exists(), (
            "the host-log link target starts absent"
        )
        wording = "already holds a host log"
    elif leftover == "stage-lock":
        root.mkdir()
        # An earlier launch's lock, as take_stage_lock writes one.
        (root / "stage.lock").write_text(
            json.dumps({"pid": 1, "time": 0.0, "design_sha256": "0" * 64}) + "\n"
        )
        wording = "already holds stage.lock"
    else:
        root.mkdir()
        name = {
            "anchors": "anchors.jsonl",
            "anchor-pushes": "anchor-pushes.jsonl",
            "anchor-other": "anchors.other.jsonl",
            "anchors-uppercase": "ANCHORS.JSONL",
        }[leftover]
        (root / name).write_text("{}\n")
        if leftover == "anchors-uppercase" and not (root / "anchors.jsonl").exists():
            pytest.skip("the filesystem distinguishes case")
    problems = cr.preflight(design, selected, expected)
    assert any(wording in problem for problem in problems), (
        f"fresh stage refuses {leftover} leftover rule: {problems}"
    )


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("leftover", ["summary"])
def test_only_calculator_preflight_refuses_closure_only_leftovers(
    tmp_path, write_location_preflight, kind, leftover
):
    """The run summary is closure evidence only the calculator stage refuses;
    in-flight entries refuse in both stages
    (test_preflight_refuses_every_in_flight_leftover)."""
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    folder = Path(design["runs"]) / stage.models[-1]
    folder.mkdir(parents=True)
    (folder / "run-summary-orphan.json").write_text("{}\n")
    wording = "already holds run summaries"
    problems = cr.preflight(design, (stage.models[0],))
    assert any(wording in problem for problem in problems) is (kind == "calculator"), (
        f"only calculator stage refuses {leftover} closure evidence rule: {problems}"
    )
    if kind == "web":
        assert problems == [], (
            f"web stage leaves its own {leftover} evidence alone rule: {problems}"
        )


IN_FLIGHT_LEFTOVERS = (
    "file-at-in-flight",
    "link-at-in-flight",
    "file-at-household",
    "dangling-at-household",
    "folder-with-foreign-file",
    "folder-at-final-name",
)


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("case", IN_FLIGHT_LEFTOVERS)
def test_preflight_refuses_every_in_flight_leftover(
    tmp_path, write_location_preflight, kind, case
):
    """Both stages refuse any entry in a model's in-flight folder, and a
    non-directory there, before any write (r8 code 5): a run's in-flight save
    after its paid call could fail on one, and its removal on success would
    delete a file the run doesn't own."""
    rule = "preflight refuses in-flight leftovers in both stages rule"
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    selected = (stage.models[0],)
    assert cr.preflight(design, selected) == [], (
        "in-flight leftover valid preflight control rule"
    )
    model = stage.models[-1]
    folder = Path(design["runs"]) / model
    in_flight = folder / "in-flight"
    household = in_flight / "nonexistent-household-0001"
    expected = f"{folder} already holds in-flight entries; a run is never resumed"
    if case == "file-at-in-flight":
        folder.mkdir(parents=True)
        in_flight.write_text("not a folder\n")
        expected = f"{in_flight}: evidence folder is not a directory"
    elif case == "link-at-in-flight":
        folder.mkdir(parents=True)
        target = tmp_path / "in-flight-link-target.txt"
        target.write_text("not a folder\n")
        in_flight.symlink_to(target)
        expected = f"{in_flight}: evidence folder is not a directory"
    elif case == "file-at-household":
        in_flight.mkdir(parents=True)
        household.write_text("not a household folder\n")
    elif case == "dangling-at-household":
        in_flight.mkdir(parents=True)
        household.symlink_to(tmp_path / "absent-in-flight-entry")
        assert not household.exists(), "the in-flight link target starts absent"
    elif case == "folder-with-foreign-file":
        household.mkdir(parents=True)
        (household / "operator-notes.txt").write_text("not this run's\n")
    else:
        # A folder at an attempt's final in-flight name: the stage's first arm.
        label = stage.arms_for(model)[0]
        (household / f"{label}-1.json").mkdir(parents=True)
    problems = cr.preflight(design, selected)
    assert expected in problems, f"{rule}: {case}, {kind}: {problems}"


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize(
    "layout",
    [
        "absent",
        "empty-root",
        "empty-model",
        "prepared",
        "empty-in-flight",
        "resume",
        "resume-renamed",
        "resume-ignored",
        "snapshot",
        "snapshot-tmp",
        "unrelated-root",
        "unrelated-host",
    ],
)
def test_preflight_accepts_files_outside_fresh_stage_evidence(
    write_location_preflight, kind, layout
):
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    root = Path(design["runs"])
    folder = root / stage.models[-1]
    if layout == "empty-root":
        root.mkdir()
    elif layout == "empty-model":
        folder.mkdir(parents=True)
    elif layout == "prepared":
        for model in stage.models:
            model_folder = root / model
            (model_folder / "in-flight").mkdir(parents=True)
            for label in stage.arms_for(model):
                (
                    model_folder
                    / design[stage.folder_key_for(model)][label]
                    / design["stage"]
                    / "households"
                    / "attempts"
                ).mkdir(parents=True)
    elif layout == "empty-in-flight":
        (folder / "in-flight").mkdir(parents=True)
    elif layout.startswith("resume"):
        folder.mkdir(parents=True)
        name = {
            "resume": "RESUME.json",
            "resume-renamed": "resume-20000101.json",
            "resume-ignored": "resume-ignored-20000101.json",
        }[layout]
        (folder / name).write_text("{}\n")
    elif layout in ("snapshot", "snapshot-tmp"):
        root.mkdir()
        suffix = "jsonl" if layout == "snapshot" else "tmp"
        (root / f"anchors.{'a' * 64}.push-snapshot.{suffix}").write_text(
            "arbitrary snapshot copy bytes\n"
        )
    elif layout in ("unrelated-root", "unrelated-host"):
        parent = root if layout == "unrelated-root" else root / "host"
        parent.mkdir(parents=True)
        (parent / "unrelated.txt").write_text("unrelated\n")
        (parent / "unrelated-folder").mkdir()
    assert cr.preflight(design, (stage.models[0],)) == [], (
        f"fresh stage permits {layout} without consumed evidence rule"
    )


def test_literal_leftover_lookup_names_a_failed_lstat(tmp_path, monkeypatch):
    path = tmp_path / "host-log.jsonl"
    original = os.lstat

    def denied(candidate, *args, **kwargs):
        if Path(candidate) == path:
            raise PermissionError("synthetic literal-name metadata denial")
        return original(candidate, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", denied)
    try:
        cr.literal_exists(path)
    except ValueError as error:
        assert str(path) in str(
            error
        ) and "synthetic literal-name metadata denial" in str(error), (
            "literal leftover lookup names unreadable metadata path rule"
        )
    else:
        pytest.fail("literal leftover lookup names unreadable metadata path rule")


@pytest.mark.parametrize("edge", ["lower", "upper"])
def test_run_problems_oracle_request_window_includes_each_exact_boundary(
    world, monkeypatch, edge
):
    """The run_problems oracle admits both widened edges and refuses the next float.

    run_problems is this test file's recomputation of the run procedure. The
    production runner (scripts/confirmatory_run.py) compares no request time
    with its attempt's start and end; the report's join_attempts does.
    """
    model = "gpt-6-sol"
    w = world(models=(model,)).execute()
    assert run_problems(w) == [], "request-clock boundary fixture starts valid"
    host = host_from_files(w.runs() / "host")
    # These synthetic wall/monotonic readings give a backward correction of
    # exactly the float 0.4; the widened allowance is exactly binary 0.5.
    host.back = (0.5 - 0.0) - (0.1 - 0.0)
    assert host.back == 0.4
    slack = CLOCK_SLACK + host.back
    assert slack == 0.5, "request-clock boundary uses an exact widened allowance"
    monkeypatch.setattr(sys.modules[__name__], "host_from_files", lambda _: host)

    line = w.attempts(model)[0]
    sid, label = line["household"], line["arm"]
    path = w.folder(model, label) / f"{sid}.json"
    original = json.loads(path.read_text())
    bound = line["start"] - slack if edge == "lower" else line["end"] + slack
    measured = line["start"] - bound if edge == "lower" else bound - line["end"]
    assert measured == slack, "request-clock boundary arithmetic is exact"
    outside = math.nextafter(bound, -math.inf if edge == "lower" else math.inf)
    displacement = line["start"] - outside if edge == "lower" else outside - line["end"]
    assert displacement > slack, "next request-clock float exceeds the allowance"

    for request_time, accepted in ((bound, True), (outside, False)):
        record = copy.deepcopy(original)
        for turn in record["turns"]:
            turn["request_started_at"] = request_time
            turn["request_completed_at"] = request_time
        rewrite_calculator_record(w, model, label, sid, record)
        (w.tmp / "anchored.jsonl").write_text((w.runs() / "anchors.jsonl").read_text())
        problems = run_problems(w)
        if accepted:
            assert problems == [], (
                f"run_problems oracle request window includes its exact {edge} "
                f"boundary rule: {problems}"
            )
        else:
            assert (
                len(problems) == 1
                and "requests " in problems[0]
                and ("outside its start and end" in problems[0])
            ), (
                f"run_problems oracle request window refuses the next {edge} "
                f"float rule: {problems}"
            )


@pytest.mark.parametrize("key", ["arms", "frontier_arms"])
def test_calculator_preflight_refuses_renamed_registered_arms(world, tmp_path, key):
    design = complete_preflight_design(world(), tmp_path)
    design[key]["unregistered"] = design[key].pop("pe3")
    assert cr.preflight(design, cr.STAGES["calculator"].models) == [
        "the design's arms are not the registered ones"
    ], "calculator registered arms are checked before folder maps rule"


# ---------------------------------------------------------------- r5d: workers

R5D_MALFORMED_WORKERS = [
    pytest.param(None, id="null"),
    pytest.param("oops", id="text"),
    pytest.param([], id="list"),
    pytest.param({}, id="object"),
    pytest.param("4", id="numeric-string"),
    pytest.param(True, id="boolean"),
    pytest.param(4.7, id="float"),
    pytest.param(0, id="zero"),
    pytest.param(-3, id="negative"),
]
# r5e item 31 (r8 code 11a): ints above the registered bound refuse in its words.
R5E_WORKERS_ABOVE_BOUND = [
    pytest.param(10**400, id="huge"),
    pytest.param(cr.MAX_WORKERS + 1, id="above-max"),
]
WORKERS_RULE = "workers must be a positive integer before spend rule"


def workers_refusal(value):
    """The guard's own words, which the report's check_design also uses: an int
    above MAX_WORKERS gets the bound's."""
    if type(value) is int and value > cr.MAX_WORKERS:
        return f"the design's workers must be at most {cr.MAX_WORKERS}: {value!r}"
    return f"the design's workers must be a positive integer: {value!r}"


def allow_every_stage_provider(monkeypatch, stage):
    """main preflights every model of its stage: give each provider an unused
    synthetic key, and report the Gemini search patch's LiteLLM version."""
    for model in stage.models:
        profile = pilot.model_profile(model)
        monkeypatch.setenv(pilot.provider_key(profile.model_id), "synthetic-unused-key")
    version = cr.importlib.metadata.version
    monkeypatch.setattr(
        cr.importlib.metadata,
        "version",
        lambda name: (
            pilot.GEMINI_SEARCH_PATCH_LITELLM if name == "litellm" else version(name)
        ),
    )


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("value", R5D_MALFORMED_WORKERS + R5E_WORKERS_ABOVE_BOUND)
def test_workers_must_be_a_positive_integer_before_spend(
    tmp_path, write_location_preflight, monkeypatch, capsys, kind, value
):
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    allow_every_stage_provider(monkeypatch, stage)
    assert cr.preflight(design, stage.models) == [], "workers valid control rule"
    design["workers"] = value
    refusal = workers_refusal(value)
    # The preflight assertion comes first: it names the rule each catch requires.
    problems = cr.preflight(design, stage.models)
    assert refusal in problems, f"{WORKERS_RULE}: preflight gave {problems}"
    path = tmp_path / f"workers-{kind}.json"
    path.write_text(json.dumps(design))
    monkeypatch.setattr(
        pilot,
        "_require_engine",
        lambda _: pytest.fail(
            "malformed workers stop in preflight before the engine check rule"
        ),
    )
    runs = Path(design["runs"])
    before = tuple(sorted(runs.rglob("*"))) if runs.exists() else None
    try:
        status = cr.main(["run", str(path)])
    except Exception as error:
        pytest.fail(f"{WORKERS_RULE}: main raised {type(error).__name__}: {error}")
    captured = capsys.readouterr()
    assert (
        status == 1
        and captured.out.startswith("The run cannot start:")
        and f"- {refusal}\n" in captured.out
        and "Traceback" not in captured.out
        and captured.err == ""
    ), f"{WORKERS_RULE}: main gave {status}, {captured.out!r} and {captured.err!r}"
    after = tuple(sorted(runs.rglob("*"))) if runs.exists() else None
    assert after == before, f"{WORKERS_RULE}: main wrote in the runs folder"


@pytest.mark.parametrize("kind", ["calculator", "web"])
@pytest.mark.parametrize("value", [1, cr.MAX_WORKERS])
def test_workers_of_one_or_more_pass_preflight(
    write_location_preflight, monkeypatch, kind, value
):
    _, make = write_location_preflight
    design = make(kind)
    stage = cr.STAGES[kind]
    allow_every_stage_provider(monkeypatch, stage)
    design["workers"] = value
    if kind == "web":
        # workers is a shared stage field: the linked calculator design agrees.
        link = Path(design["calculator"]["path"])
        calculator = json.loads(link.read_text())
        calculator["workers"] = value
        link.write_text(json.dumps(calculator))
        design["calculator"]["sha256"] = cr.sha256_file(link)
    problems = cr.preflight(design, stage.models)
    assert problems == [], f"positive integer workers pass preflight rule: {problems}"


def test_main_refuses_run_construction_input_errors(tmp_path, monkeypatch, capsys):
    """Run.__init__ converts its inputs before any spend; main's handler turns a
    conversion error into a refusal even when preflight did not stop it. The
    refusal is all main prints: stderr stays empty."""
    rule = "run construction input errors become startup refusals rule"
    path = tmp_path / "constructor-design.json"
    path.write_text(
        json.dumps(
            {
                "kind": "calculator",
                "workers": "oops",
                "board": str(tmp_path / "unused-board"),
            }
        )
    )
    monkeypatch.setattr(cr, "preflight", lambda *_: [])
    monkeypatch.setattr(pilot, "_require_engine", lambda _: None)
    monkeypatch.setattr(
        pilot, "load_board", lambda *_: pytest.fail(f"{rule}: the board was read")
    )
    before = tuple(sorted(tmp_path.rglob("*")))
    try:
        status = cr.main(["run", str(path)])
    except Exception as error:
        pytest.fail(f"{rule}: main raised {type(error).__name__}: {error}")
    captured = capsys.readouterr()
    assert (
        status == 1
        and captured.out
        == "The run cannot start: invalid literal for int() with base 10: 'oops'\n"
        and "Traceback" not in captured.out
        and captured.err == ""
    ), f"{rule}: main gave {status}, {captured.out!r} and {captured.err!r}"
    assert tuple(sorted(tmp_path.rglob("*"))) == before, f"{rule}: main wrote files"


class FakeLaunchPlan:
    """A stage plan whose execute only counts its calls; it returns None, which
    main reads as a complete record."""

    def __init__(self):
        self.executed = 0

    def interrupt(self, *_):
        pass

    def execute(self):
        self.executed += 1


def stage_lock_launch(world, tmp_path, monkeypatch, preflight=lambda *_: []):
    """A calculator design file and main's stubs: preflight, the engine check,
    the signal handlers, and a Run whose plan counts its execute calls."""
    w = world()
    path = tmp_path / "stage-lock-design.json"
    path.write_text(json.dumps(w.design))
    plan = FakeLaunchPlan()
    monkeypatch.setattr(cr, "preflight", preflight)
    monkeypatch.setattr(pilot, "_require_engine", lambda _: None)
    monkeypatch.setattr(cr.signal, "signal", lambda *_: None)
    monkeypatch.setattr(cr, "Run", lambda design, *, design_sha256: plan)
    return w, path, plan


def test_second_launch_refused_while_stage_lock_held(
    world, tmp_path, monkeypatch, capsys
):
    rule = "a second launch refuses while the stage lock is held rule"
    w, path, plan = stage_lock_launch(world, tmp_path, monkeypatch)
    # Drop what building the world printed (LiteLLM's provider notes, which a
    # fresh process prints once), so the output read below is main's alone.
    capsys.readouterr()
    runs = w.runs()
    first = cr.take_stage_lock(runs, "0" * 64)
    try:
        lock = runs / "stage.lock"
        held = lock.read_bytes()
        record = json.loads(held)
        assert record == {
            "pid": os.getpid(),
            "time": record["time"],
            "design_sha256": "0" * 64,
        } and isinstance(record["time"], float), (
            "the stage lock records its launch's pid, time and design"
        )
        status = cr.main(["run", str(path)])
        output = capsys.readouterr().out
        children = sorted(child.name for child in runs.iterdir())
        assert (
            status == 1
            and output.startswith("The run cannot start: ")
            and f"{runs}/stage.lock exists: another launch holds this stage" in output
            and plan.executed == 0
            and children == ["stage.lock"]
            and lock.read_bytes() == held
        ), (
            f"{rule}: main gave {status}, execute ran {plan.executed} times, "
            f"the runs root holds {children}, output {output!r}"
        )
    finally:
        os.close(first)


def test_stage_lock_recheck_refuses_records_written_after_preflight(
    world, tmp_path, monkeypatch, capsys
):
    rule = "the launch rechecks freshness under the stage lock rule"
    written = []
    w, path, plan = stage_lock_launch(world, tmp_path, monkeypatch)
    model = cr.stage_for(w.design).models[0]
    real_take_stage_lock = cr.take_stage_lock

    def lock_then_a_second_launch_writes(runs, design_sha256):
        descriptor = real_take_stage_lock(runs, design_sha256)
        # A second launch's first record, written right after the lock is
        # taken, so a freshness recheck moved above take_stage_lock misses it.
        log = Path(runs) / model / "run-log.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text("{}\n")
        written.append(log)
        return descriptor

    monkeypatch.setattr(cr, "take_stage_lock", lock_then_a_second_launch_writes)
    capsys.readouterr()  # the world's setup output, as in the test above
    status = cr.main(["run", str(path)])
    output = capsys.readouterr().out
    assert written, "the stand-in second launch wrote its record after the stage lock"
    refusal = f"{written[0].parent} already holds records; a run is never resumed"
    assert (
        status == 1
        and output.startswith("The run cannot start:\n- ")
        and refusal in output
        and plan.executed == 0
        and (w.runs() / "stage.lock").is_file()
    ), (
        f"{rule}: main gave {status}, execute ran {plan.executed} times, "
        f"output {output!r}"
    )


def test_dry_run_takes_no_lock_and_writes_nothing(world, tmp_path, monkeypatch, capsys):
    rule = "a dry run takes no stage lock rule"
    w = world()
    runs = tmp_path / "dry-run-runs"
    path = tmp_path / "dry-run-design.json"
    path.write_text(json.dumps({**w.design, "runs": str(runs)}))
    monkeypatch.setattr(cr, "preflight", lambda *_: [])
    monkeypatch.setattr(pilot, "_require_engine", lambda _: None)
    assert not os.path.lexists(runs), "the dry run's runs folder starts absent"
    capsys.readouterr()  # the world's setup output, as in the tests above
    status = cr.main(["run", str(path), "--dry-run"])
    output = capsys.readouterr().out
    assert status == 0 and "hard ceiling" in output and not os.path.lexists(runs), (
        f"{rule}: main gave {status}; the runs folder exists: "
        f"{os.path.lexists(runs)}; output {output!r}"
    )
