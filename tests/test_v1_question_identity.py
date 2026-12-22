"""Pin the question the live board (v1) sends, so v2 work can't change it by accident.

If a pin fails and you meant to change v1, refresh the fixture in the same pull request:

    UPDATE_V1_PINS=1 pytest -p no:xdist tests/test_v1_question_identity.py

- If the resume or supervisor pins failed too, say in the pull request that unfinished
  runs can't resume.
- If a prompt, tool or request pin failed and those didn't, also raise
  PROMPT_CONTRACT_VERSION. Otherwise an unfinished run would resume and mix two
  questions.
- If only the disk cache key failed after a LiteLLM upgrade, the question is the same,
  but cached answers will be paid for again. Say that instead.
"""

import json
import os
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import litellm
import pytest

from policybench import cache, cli, config, model_cards, prompts, spec, supervisor
from policybench import eval_no_tools as ev
from policybench.scenarios import (
    Person,
    Scenario,
    load_scenarios_from_manifest,
    scenario_manifest,
)

TESTS = Path(__file__).parent
SNAPSHOT = TESTS.parent / "paper/snapshot/20260501/us_scenarios.csv"
FIXTURE = TESTS / "fixtures/v1_question_identity.json"
PINS = json.loads(FIXTURE.read_text())
UPDATE = os.environ.get("UPDATE_V1_PINS") == "1"


@pytest.fixture(autouse=True)
def default_settings():
    # eval_no_tools reads its timeouts and attempts from the environment on import.
    found = sorted(name for name in os.environ if name.startswith("POLICYBENCH_"))
    if found:
        pytest.fail(f"Unset {', '.join(found)}: these pins cover the defaults.")


def pin(label, actual):
    actual = json.loads(json.dumps(actual))
    if UPDATE:
        PINS[label] = actual
        FIXTURE.write_text(json.dumps(PINS, indent=2) + "\n")
    assert actual == PINS.get(label, object()), (
        f"v1 {label} changed. A v2 change must not reach it. If you meant to change "
        f"v1, the top of tests/{Path(__file__).name} says what to do."
    )


def digest(value):
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return sha256(value.encode()).hexdigest()


RENTER = Scenario(
    "renter",
    "CA",
    "head_of_household",
    adults=[
        Person(
            "head",
            39,
            24_000,
            {
                "self_employment_income": 12_000,
                "pre_subsidy_rent": 18_000,
                "selected_marketplace_plan_benchmark_ratio": 0.85,
            },
        ),
        Person("dependent1", 72, 0, {"medicare_part_b_premiums": 2_400}),
    ],
    children=[Person("child1", 4, 0), Person("child2", 11, 0)],
    spm_unit_inputs={"spm_unit_pre_subsidy_childcare_expenses": 3_000},
)
OWNER = Scenario(
    "owner",
    "NY",
    "joint",
    adults=[
        Person(
            "head",
            68,
            0,
            {
                "long_term_capital_gains": 11_000,
                "short_term_capital_gains": 500,
                "home_mortgage_interest": 9_000,
                "real_estate_taxes": 6_000,
            },
        ),
        Person("spouse", 62, 55_000, {"has_esi": True}),
    ],
    tax_unit_inputs={"first_home_mortgage_balance": 190_000},
    household_inputs={"auto_loan_interest": 450},
)
UK = Scenario(
    "uk",
    "LONDON",
    None,
    country="uk",
    adults=[Person("adult1", 42, 32_000)],
    children=[Person("child1", 7, 0, {"is_disabled_for_benefits": True})],
    household_inputs={"tenure_type": "RENT_PRIVATELY", "rent": 18_000},
)
PAIR = [RENTER, OWNER]
ANSWERS = {"payroll_tax": 1836.0, "head_medicaid_eligible": 0}


@pytest.fixture(scope="module", params=["public", "renter", "owner", "uk"])
def home(request):
    if request.param == "public":
        return load_scenarios_from_manifest(SNAPSHOT)[0]
    return {"renter": RENTER, "owner": OWNER, "uk": UK}[request.param]


def outputs(home):
    return spec.expand_programs_for_scenario(config.get_programs(home.country), home)


contracts = pytest.mark.parametrize("contract", ["json", "tool"])
explanations = pytest.mark.parametrize("explain", [True, False])


def test_output_order():
    pin("US output order", spec.get_output_ids("us"))


def test_expanded_output_order(home):
    pin(f"expanded output order {home.id}", outputs(home))


def test_household_text(home):
    pin(f"household text {home.id}", prompts.describe_household(home))


def test_every_public_household_prompt():
    pin(
        "prompts of the 100 public households (json and tool)",
        {
            home.id: digest(
                [
                    prompts.make_no_tools_batch_prompt(home, outputs(home), contract)
                    for contract in ("json", "tool")
                ]
            )[:12]
            for home in load_scenarios_from_manifest(SNAPSHOT)
        },
    )


@contracts
@explanations
def test_batch_prompt(home, contract, explain):
    prompt = prompts.make_no_tools_batch_prompt(home, outputs(home), contract, explain)
    pin(f"batch prompt {home.id} {contract} explanations={explain}", digest(prompt))


@contracts
@explanations
def test_batch_repair_prompt(contract, explain):
    prompt = prompts.make_no_tools_batch_repair_prompt(
        RENTER, list(ANSWERS), contract, explain
    )
    pin(f"batch repair prompt {contract} explanations={explain}", digest(prompt))


@contracts
def test_explanation_repair_prompt(contract):
    prompt = prompts.make_explanation_repair_prompt(
        RENTER, list(ANSWERS), ANSWERS, contract
    )
    pin(f"explanation repair prompt {contract}", digest(prompt))


@explanations
def test_answer_tool(home, explain):
    tool = ev._build_answer_tool(outputs(home), home.country, explain)
    function = tool["function"]
    function["parameters"] = digest(function["parameters"])
    pin(f"answer tool and schema {home.id} explanations={explain}", tool)


# The settings are fixed here, so a published model's own card can change freely.
SETTINGS = {
    "claude-sonnet-4-6": {"provider_max_completion_tokens": 64_000},
    "claude-opus-5-5": {
        "answer_contract": "json",
        "thinking_budget": True,
        "request_timeout_seconds": 600,
    },
    "gpt-5.4-mini": None,
    "xai/grok-4.3": None,
    "gemini/gemini-3.6-flash": {
        "answer_contract": "tool",
        "thinking_budget": True,
        "provider_max_completion_tokens": 65_536,
    },
    "deepseek/deepseek-v4-pro": {"answer_contract": "json", "thinking_budget": True},
    "openrouter/moonshotai/kimi-k2.6": {
        "answer_contract": "json",
        "thinking_budget": True,
        "explanation_chunk_size": 3,
        "request_timeout_seconds": 600,
    },
}
CLAUDE = "claude-sonnet-4-6"


@pytest.fixture
def board(monkeypatch):
    monkeypatch.setattr(ev, "_PROCESS_REASONING_EFFORT_OVERRIDE", [])
    monkeypatch.setattr(ev, "REASONING_EFFORT_OVERRIDES", {})
    monkeypatch.setattr(ev, "THINKING_DEFAULT_CLAUDE_MODELS", ())
    monkeypatch.setattr(model_cards, "GRANDFATHERED_CHUNKED_CLAUDE_MODELS", {CLAUDE})
    cards = {
        model: model_cards.ModelCard(model, **settings)
        for model, settings in SETTINGS.items()
        if settings is not None
    }
    monkeypatch.setattr(model_cards, "MODEL_CARDS", cards)
    monkeypatch.setitem(config.MODELS, "claude-sonnet-4.6", CLAUDE)


def request_for(model, explain):
    variables = ev._first_request_variables(model, outputs(RENTER), explain)
    builder = (
        ev._responses_request_kwargs
        if ev._uses_responses_api(model)
        else ev._chat_completion_request_kwargs
    )
    return builder(RENTER, variables, model, include_explanations=explain)


@pytest.mark.parametrize("model", SETTINGS)
@explanations
def test_request_arguments(board, model, explain):
    messages, kwargs = request_for(model, explain)
    for key in ("messages", "input", "tools"):
        if key in kwargs:
            kwargs[key] = digest(kwargs[key])
    pin(
        f"request arguments {model} explanations={explain}",
        {"messages": digest(messages), "kwargs": kwargs},
    )


# A gap in the first reply, then values without explanations, then full answers; or two
# replies cut off at the budget, then full answers.
@pytest.mark.parametrize("cut_off", [False, True])
@pytest.mark.parametrize(
    "model", [CLAUDE, "claude-opus-5-5", "gpt-5.4-mini", "deepseek/deepseek-v4-pro"]
)
def test_every_request_of_a_household(board, monkeypatch, model, cut_off):
    sent = []

    def reply(request_fn, kwargs):
        call = [request_fn.__name__, json.dumps(kwargs, sort_keys=True)]
        sent.append(digest(call)[:12])
        turn = len(sent)
        cut = cut_off and turn <= 2
        text = kwargs.get("input") or kwargs["messages"][0]["content"]
        asked = text.split("policy quantities")[1].split("\n\n")[0].splitlines()[1:]
        names = [line[2:].split(":")[0] for line in asked]
        if cut:
            names = names[: (turn - 1) * 3]
        elif turn == 1:
            left = [n for n in names if n not in ("payroll_tax", "local_income_tax")]
            names = left if len(left) > 1 else []
        answer = {"value": 1, "explanation": "value = 1"}
        if turn in (2, 3) and not cut_off:
            answer = {"value": 1}
        body = {"outputs": {name: answer for name in names}}
        if "omitted explanations" in text:
            body = {name: "value = 1" for name in names}
        content = json.dumps(body)
        message = SimpleNamespace(content=content, tool_calls=None, function_call=None)
        choice = SimpleNamespace(
            message=message, finish_reason="length" if cut else "stop"
        )
        return SimpleNamespace(
            choices=[choice],
            output_text=content,
            status="length" if cut else "completed",
            usage=None,
        )

    monkeypatch.setattr(ev, "_run_request_with_wall_timeout", reply)
    monkeypatch.setattr(ev, "_extract_usage_metadata", lambda *args, **kwargs: {})
    monkeypatch.setattr(ev, "_spend_ledger_record", lambda **kwargs: {})
    ev.run_single_no_tools(RENTER, outputs(RENTER), model)
    pin(f"requests for a household, in order: {model} cut_off={cut_off}", sent)


def test_retry_and_cache_defaults():
    pin(
        "attempts, repair rounds, retry delay and cache folder",
        [ev.MAX_ATTEMPTS, ev.MAX_REPAIR_ROUNDS, ev.RETRY_BASE_DELAY, cache.CACHE_DIR],
    )


def test_disk_cache(board, tmp_path, monkeypatch):
    monkeypatch.setattr(litellm, "cache", None)
    cache.enable_cache(str(tmp_path / "cache"))
    pin("disk cache namespace", litellm.cache.namespace)
    _, kwargs = request_for("gemini/gemini-3.6-flash", True)
    call = ev._litellm_call_kwargs(kwargs)
    pin(
        "LiteLLM disk cache key (a LiteLLM upgrade can move it)",
        litellm.cache.get_cache_key(**kwargs),
    )
    pin("LiteLLM disk cache key (a LiteLLM upgrade can move it)", call.get("cache_key"))


def test_scenario_hash():
    pin("scenario hash", ev._scenario_hash(PAIR))


def test_response_contract():
    pin(
        "response contract including prompts.py and benchmark_specs.json hashes",
        ev._response_contract_metadata(),
    )


def test_resume_metadata(board):
    metadata = ev._build_resume_metadata(
        task="eval_no_tools_batch",
        scenarios=PAIR,
        models={"claude-sonnet-4.6": CLAUDE},
        programs=list(ANSWERS),
        run_id=None,
        include_explanations=True,
        env={},
        policyengine_bundles={"us": {}},
    )
    pin("resume metadata", metadata)


def test_resume_refuses_every_changed_field(tmp_path):
    metadata = PINS["resume metadata"]
    output = tmp_path / "predictions.csv"
    output.write_text("model\n")
    saved = tmp_path / "predictions.csv.meta.json"
    saved.write_text(json.dumps(metadata))
    ev._validate_resume_metadata(str(output), metadata, PAIR)
    for field in metadata:
        saved.write_text(json.dumps({**metadata, field: "changed"}))
        with pytest.raises(ValueError, match=field):
            ev._validate_resume_metadata(str(output), metadata, PAIR)


def test_supervisor(board, tmp_path):
    path = tmp_path / "manifest.csv"
    scenario_manifest(PAIR).to_csv(path, index=False)
    run = supervisor.Supervisor("claude-sonnet-4.6", path, tmp_path / "run")
    pin("supervisor treatment fingerprint", run._treatment_fingerprint())


def test_what_a_worker_runs(board, tmp_path, monkeypatch):
    commands, runs = [], []
    run = supervisor.Supervisor("claude-sonnet-4.6", SNAPSHOT, tmp_path / "run")
    pin("supervisor workload", run.workload)
    monkeypatch.setattr(
        supervisor.subprocess, "Popen", lambda cmd, **kwargs: commands.append(cmd)
    )
    run._spawn(1)

    def record(scenarios, **kwargs):
        kwargs.pop("output_path")
        runs.append([[scenario.id for scenario in scenarios], kwargs])
        raise ValueError("recorded")

    monkeypatch.setattr(cache, "enable_cache", lambda: None)
    monkeypatch.setattr(ev, "run_no_tools_eval", record)
    monkeypatch.setattr("sys.argv", commands[0][2:])
    with pytest.raises(SystemExit, match="recorded"):
        cli.main()
    pin("what a supervised worker runs", runs)
