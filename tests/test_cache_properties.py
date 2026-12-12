"""Replay and resume contracts from docs/benchmark_card.md and docs/runstore.md.

* For chat and Responses requests, enable_cache and _litellm_call_kwargs
  reproduce the pinned key across worker hash seeds.
* For chat and Responses tool requests, changing the model, prompt, token budget, tool
  schema or tool choice changes the key that _litellm_call_kwargs pins.
* For each ordering of provider preferences, _openrouter_routing_cache_namespace
  keeps a routed request separate from the same request without routing.
* Across two prompt contracts, enable_cache keeps each synthetic answer
  retrievable only under its own key in the same disk directory.
* For any subset of a model × household × output grid, missing_cases returns
  the sorted complement of live predictions within the requested run.
* For each household's expected outputs, missing_responses reports exactly
  the models missing at least one of those outputs.
* For flat or per-household output iterables, missing_responses gives the
  same result for iterators and reusable collections.
* For any sequence of accepted and failed retries, replace_response keeps
  only the last accepted predictions live for the target household.
* For clean prediction CSVs, import_run_csv and export_predictions_csv
  preserve chunk responses, numeric text and row order byte for byte.
* For distinct decimal household IDs, import_run_csv keeps each prediction
  under its original resume key, including leading zeros.
"""

import json
import os
import subprocess
import sys
from itertools import permutations, product
from pathlib import Path
from tempfile import TemporaryDirectory

import litellm
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from policybench import cache
from policybench import eval_no_tools as evaluation
from policybench.runstore import RunStore

ROOT = Path(__file__).resolve().parents[1]
PROPERTY = settings(max_examples=200, deadline=None, derandomize=True)

CHAT = "gemini/gemini-3.6-flash"
RESPONSES = "gpt-5.6-sol"


@pytest.fixture
def disk(monkeypatch, tmp_path):
    # Cache initialization registers callbacks on the LiteLLM module.
    for name in ("input_callback", "success_callback", "_async_success_callback"):
        monkeypatch.setattr(litellm, name, [])
    monkeypatch.setattr(litellm, "cache", None)
    for name in (
        "POLICYBENCH_TOOL_CHOICE",
        "POLICYBENCH_CONTRACT_OVERRIDE",
        evaluation.REASONING_EFFORT_OVERRIDE_ENV,
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(evaluation, "_PROCESS_REASONING_EFFORT_OVERRIDE", [])
    directory = str(tmp_path / "cache")
    cache.enable_cache(directory)
    return directory


def _key(request):
    return evaluation._litellm_call_kwargs(request)["cache_key"]


def test_new_workers_reproduce_the_same_keys(tmp_path):
    worker = """
import json
import sys
from policybench import eval_no_tools as evaluation
from policybench.cache import enable_cache
from policybench.scenarios import Person, Scenario

enable_cache(sys.argv[1])
scenario = Scenario(id="h", state="CA", filing_status="single", year=2026,
                    adults=[Person(name="adult1", age=35, employment_income=50000)])
keys = []
for build, model in [(evaluation._chat_completion_request_kwargs, sys.argv[2]),
                     (evaluation._responses_request_kwargs, sys.argv[3])]:
    _, request = build(scenario, ["snap", "ssi"], model)
    keys.append(evaluation._litellm_call_kwargs(request)["cache_key"])
print("KEYS=" + json.dumps(keys))
"""
    keys = []
    for seed in ("1", "42"):
        output = subprocess.check_output(
            [
                sys.executable,
                "-B",
                "-c",
                worker,
                str(tmp_path / "cache"),
                CHAT,
                RESPONSES,
            ],
            cwd=ROOT,
            env={
                "PATH": os.environ["PATH"],
                "PYTHONPATH": str(ROOT),
                "PYTHONHASHSEED": seed,
                "PYTHON_DOTENV_DISABLED": "1",
                "LITELLM_LOCAL_MODEL_COST_MAP": "True",
                "OPENBLAS_NUM_THREADS": "1",
            },
            text=True,
            timeout=60,
        )
        # Imports may also write diagnostics to stdout.
        (payload,) = (line for line in output.splitlines() if line.startswith("KEYS="))
        keys.append(json.loads(payload.removeprefix("KEYS=")))
    assert keys[0] == keys[1]


@pytest.mark.parametrize("model", [CHAT, RESPONSES])
@pytest.mark.parametrize("field", ["model", "prompt", "budget", "tools", "tool_choice"])
def test_change_one_request_field(disk, simple_single_scenario, model, field):
    chat = model == CHAT
    build = (
        evaluation._chat_completion_request_kwargs
        if chat
        else evaluation._responses_request_kwargs
    )
    _, request = build(simple_single_scenario, ["snap"], model)
    original = _key(request)
    if field == "model":
        request[field] = "gemini/gemini-3.7-flash" if chat else "gpt-5.6-terra"
    elif field == "prompt":
        if chat:
            request["messages"][0]["content"] += " Explain."
        else:
            request["input"] += " Explain."
    elif field == "budget":
        request["max_completion_tokens" if chat else "max_output_tokens"] += 1
    elif field == "tools":
        _, other = build(simple_single_scenario, ["ssi"], model)
        request[field] = other[field]
    else:
        request[field] = "auto"
    assert _key(request) != original


@pytest.mark.parametrize(
    "order", list(permutations(["only", "allow_fallbacks", "require_parameters"]))
)
def test_routing_namespace_is_independent_of_preference_order(
    disk, simple_single_scenario, order
):
    model = "openrouter/amazon/ergo-1.0"
    _, request = evaluation._chat_completion_request_kwargs(
        simple_single_scenario, ["snap"], model
    )
    routing = request["extra_body"]["provider"]
    reordered = {field: routing[field] for field in order}
    assert (
        evaluation._openrouter_routing_cache_namespace(model, reordered)
        == request["cache"]["namespace"]
    )
    # LiteLLM omits extra_body from its key. PolicyBench supplies the namespace.
    routed = _key(request)
    del request["extra_body"], request["cache"]
    assert _key(request) != routed


def test_prompt_contract_isolates_answers(disk, simple_single_scenario, monkeypatch):
    _, request = evaluation._chat_completion_request_kwargs(
        simple_single_scenario, ["snap"], CHAT
    )
    original = _key(request)
    first = litellm.cache
    monkeypatch.setattr(cache, "PROMPT_CONTRACT_VERSION", "next-contract")
    cache.enable_cache(disk)
    second = litellm.cache
    other = _key(request)
    assert original != other
    assert second.cache.get_cache(original) is None

    @PROPERTY
    @given(answer=st.text(max_size=128))
    def round_trip(answer):
        first.cache.set_cache(original, {"response": answer})
        second.cache.set_cache(other, {"response": answer + "!"})
        assert second.cache.get_cache(original) == {"response": answer}
        assert first.cache.get_cache(other) == {"response": answer + "!"}

    round_trip()


MODELS = ("m", "other")
HOUSEHOLDS = ("0", "00", "h:1")
OUTPUTS = ("snap", "ssi")
CASES = tuple(product(MODELS, HOUSEHOLDS, OUTPUTS))
PREDICTION = st.tuples(
    st.one_of(st.none(), st.integers(-100, 100)),
    st.sampled_from([None, "ok", "error", "replaced"]),
)


@PROPERTY
@given(rows=st.dictionaries(st.sampled_from(CASES), PREDICTION))
def test_resume_uses_only_live_cases_in_this_run(rows):
    live = {
        key
        for key, (value, status) in rows.items()
        if value is not None and status not in {"error", "replaced"}
    }
    with RunStore(":memory:") as store:
        store.create_run("r")
        store.create_run("other")
        store.upsert_predictions(
            pd.DataFrame(
                [
                    dict(
                        model=m,
                        scenario_id=s,
                        output_id=o,
                        prediction=v,
                        parse_status=status,
                    )
                    for (m, s, o), (v, status) in rows.items()
                ]
            ),
            run_id="r",
        )
        # A complete run with the same keys must never fill this run's gaps.
        store.upsert_predictions(
            pd.DataFrame(
                [
                    dict(model=m, scenario_id=s, output_id=o, prediction=0)
                    for m, s, o in CASES
                ]
            ),
            run_id="other",
        )
        missing = sorted(set(CASES) - live)
        assert store.missing_cases("r", MODELS * 2, HOUSEHOLDS, OUTPUTS) == missing
        assert store.missing_responses(
            "r", MODELS, HOUSEHOLDS, output_ids=OUTPUTS
        ) == sorted({(m, s) for m, s, _ in missing})

        expected = {"0": ["snap"], "00": ["ssi"], "h:1": OUTPUTS}
        assert store.missing_responses(
            "r", MODELS, HOUSEHOLDS, output_ids_by_scenario=expected
        ) == sorted({(m, s) for m, s, o in missing if o in expected[s]})


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="finding: missing_responses exhausts the output iterator on the first model",
)
@pytest.mark.parametrize("per_household", [False, True])
def test_resume_accepts_one_shot_output_iterables(per_household):
    with RunStore(":memory:") as store:
        store.create_run("r")
        outputs = iter(["snap"])
        kwargs = (
            {"output_ids_by_scenario": {"h": outputs}}
            if per_household
            else {"output_ids": outputs}
        )
        assert store.missing_responses("r", ["a", "b"], ["h"], **kwargs) == [
            ("a", "h"),
            ("b", "h"),
        ]


@PROPERTY
@given(
    retries=st.lists(
        st.sampled_from(["ok", "llm_error", "parse_error"]), min_size=1, max_size=6
    )
)
def test_last_accepted_retry_wins_only_for_its_household(retries):
    with RunStore(":memory:") as store:
        store.create_run("r")
        last_ok = 0
        for household in ("0", "00"):
            store.replace_response(
                "r",
                "m",
                household,
                status="ok",
                predictions=[dict(output_id="snap", prediction=0, parse_status="ok")],
            )
        for attempt, status in enumerate(retries, 1):
            if status == "ok":
                last_ok = attempt
            store.replace_response(
                "r",
                "m",
                "0",
                status=status,
                predictions=[
                    dict(output_id="snap", prediction=attempt, parse_status="ok")
                ],
            )
            live = store.connection.execute(
                "SELECT scenario_id, prediction, source_attempt FROM predictions "
                "WHERE parse_status = 'ok' ORDER BY scenario_id"
            )
            assert list(map(tuple, live)) == [("0", last_ok, last_ok), ("00", 0, 0)]


def _import_predictions(frame, directory):
    source = Path(directory) / "predictions.csv"
    frame.to_csv(source, index=False)
    db = Path(directory) / "run.db"
    with RunStore(db) as store:
        store.import_run_csv(source, run_id="r")
    return db, source


@PROPERTY
@given(
    outputs=st.permutations(["snap", "ssi", "tanf"]),
    amounts=st.lists(st.floats(min_value=-1e8, max_value=1e8), min_size=3, max_size=3),
    explanation=st.text(alphabet='abé0,"\n', max_size=24),
)
def test_clean_csv_reopens_with_exact_chunk_and_prediction_text(
    outputs, amounts, explanation
):
    frame = pd.DataFrame(
        dict(
            model="m",
            scenario_id="h",
            variable=outputs,
            prediction=amounts,
            explanation=explanation,
            raw_response=['{"a":1}', '{"b":2}', '{"a":1}'],
        )
    )
    with TemporaryDirectory() as directory:
        db, source = _import_predictions(frame, directory)
        with RunStore(db) as store:
            exported = store.export_predictions_csv("r", Path(directory) / "out.csv")
            assert exported.read_bytes() == source.read_bytes()


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="finding: import_run_csv collapses household IDs such as 0 and 00",
)
@PROPERTY
@given(number=st.integers(min_value=0, max_value=999999))
def test_import_keeps_distinct_household_keys(number):
    ids = [str(number), f"0{number}"]
    frame = pd.DataFrame(
        dict(model="m", scenario_id=ids, variable="snap", prediction=[1, 2])
    )
    with TemporaryDirectory() as directory:
        db, _ = _import_predictions(frame, directory)
        with RunStore(db) as store:
            assert store.missing_cases("r", ["m"], ids, ["snap"]) == []
            assert store.build_predictions_frame("r")["prediction"].tolist() == [
                "1",
                "2",
            ]
