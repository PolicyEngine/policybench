"""No provider calls. Use the invented family from the question tests."""

import json
import subprocess
import sys
from unittest.mock import Mock

import pytest

from policybench import eval_no_tools as v1
from policybench import question_v2, reply_v2
from policybench import run_v2 as runner
from policybench.answers_v2 import asked
from tests.test_question_v2 import NAMES_OF_TWO, parent_and_child
from tests.test_v1_question_identity import RENTER, outputs

QUESTION = parent_and_child(), NAMES_OF_TWO
KEYS = list(asked(*QUESTION))
CELL = {"value": 0, "explanation": "Invented."}
ALL = dict.fromkeys(KEYS, CELL)
GPT = "gpt-6.3-astra"
CHAT = "gemini-3.6-flash"
TEXT = "deepseek-v4-pro"
USAGE = {"prompt_tokens": 100, "completion_tokens": 10}


def chat(data, finish="stop"):
    text = data if isinstance(data, str) else json.dumps(data)
    return {
        "model": "reported",
        "choices": [{"message": {"content": text}, "finish_reason": finish}],
        "usage": USAGE,
    }


def function(data):
    return {"name": "submit_answers", "arguments": json.dumps(data)}


def response(data):
    return {
        "output": [{"type": "function_call", **function(data)}],
        "status": "completed",
        "usage": {"input_tokens": 100, "output_tokens": 10},
    }


def saved(folder):
    (path,) = folder.iterdir()
    return json.loads(path.read_text())


def test_light_import():
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import policybench.run_v2, sys; "
            "assert not {'policyengine_us', 'litellm'} & sys.modules.keys()",
        ],
        check=True,
    )


def test_round_trip():
    entry = json.loads(json.dumps(runner.to_entry(*QUESTION)))
    assert runner.from_entry(entry) == QUESTION
    assert question_v2.identity(*runner.from_entry(entry), "text") == (
        question_v2.identity(*QUESTION, "text")
    )


@pytest.mark.parametrize(
    "model",
    [
        GPT,
        "claude-sonnet-4.6",
        "claude-opus-5.5",
        "grok-4.3",
        CHAT,
        "gemini-3.1-pro-preview",
        TEXT,
        "kimi-k2.6",
        "ergo-1.0",
    ],
)
def test_matches_v1(model):
    mid = v1.MODELS[model]
    native = v1._uses_responses_api(mid)
    builder = (
        v1._responses_request_kwargs if native else v1._chat_completion_request_kwargs
    )
    _, expected = builder(RENTER, outputs(RENTER), mid)
    how = "function" if "tools" in expected else "text"
    prompt = question_v2.text(*QUESTION) + "\n\n" + reply_v2.instructions(KEYS, how)
    if native:
        expected.update(input=prompt, store=False)
    else:
        expected["messages"] = [{"role": "user", "content": prompt}]
    if how == "function":
        tool = expected["tools"][0]
        choice = expected["tool_choice"]
        tool.get("function", tool).update(
            name="submit_answers", parameters=reply_v2.schema(KEYS)
        )
        choice.get("function", choice)["name"] = "submit_answers"
    expected.update(caching=False, num_retries=0, max_retries=0)
    assert runner.request(QUESTION, model) == expected


@pytest.mark.parametrize("wrapper", ["```json\n%s\n```", "Here: %s Done.", "%s"])
def test_text(wrapper):
    assert runner.read(wrapper % json.dumps(ALL)) == ALL
    assert not runner.read(wrapper % json.dumps({"snap": CELL | {"value": "zero"}}))


def test_chat_tool():
    raw = chat("")
    raw["choices"][0]["message"]["tool_calls"] = [{"function": function(ALL)}]
    assert runner.read(raw) == ALL


@pytest.mark.parametrize("model,reply", [(GPT, response), (TEXT, chat)])
def test_repair(model, reply):
    first = {k: ALL[k] for k in KEYS[2:]}
    send = Mock(side_effect=[reply(first), reply(ALL | {"snap": CELL | {"value": 7}})])
    result = runner.ask(QUESTION, model, send)
    assert result["answers"] == ALL
    assert len(result["calls"]) == 2
    req = send.call_args.kwargs
    history = req["input" if model == GPT else "messages"]
    assert [m["role"] for m in history] == ["user", "assistant", "user"]
    assert json.loads(history[1]["content"]) == first
    how = "function" if model == GPT else "text"
    assert history[2]["content"] == reply_v2.again(KEYS[:2], how)
    if model == GPT:
        assert req["tools"][0]["parameters"] == reply_v2.schema(KEYS[:2])


def test_cut_off_then_empty(tmp_path):
    partial = chat('{"snap": ' + json.dumps(CELL) + ', "ssi":', "length")
    send = Mock(side_effect=[partial] + [chat("")] * v1.MAX_REPAIR_ROUNDS)
    runner.run([QUESTION], [TEXT], tmp_path, send, 500)
    result = saved(tmp_path)
    assert result["answers"] == {"snap": CELL}
    assert result["calls"][0]["finish"] == "length"
    assert result["calls"][-1]["finish"] == "empty"
    runner.run([QUESTION], [TEXT], tmp_path, send, 500)
    assert send.call_count == v1.MAX_REPAIR_ROUNDS + 1


def test_refusal():
    raw = chat("")
    raw["choices"][0]["message"]["refusal"] = "Declined"
    result = runner.ask(QUESTION, CHAT, Mock(side_effect=[raw]))
    assert result["calls"][0]["finish"] == "refusal"


def test_crash_after_reply(tmp_path, monkeypatch):
    send = Mock(side_effect=[chat(ALL)])
    with monkeypatch.context() as patch:
        patch.setattr(runner, "read", Mock(side_effect=RuntimeError("crash")))
        with pytest.raises(RuntimeError, match="crash"):
            runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    assert saved(tmp_path)["calls"][0]["raw"] == chat(ALL)
    runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    result = saved(tmp_path)
    assert result["answers"] == ALL
    assert result["model"] == CHAT
    usage = result["calls"][0]["usage"]
    assert usage["provider_resolved_model"] == "reported"
    assert result["spent"] == (100 * 1.5 + 10 * 7.5) / 1_000_000
    assert send.call_count == 1


def test_unknown_outcome(tmp_path):
    send = Mock(side_effect=KeyboardInterrupt)
    with pytest.raises(KeyboardInterrupt):
        runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    with pytest.raises(RuntimeError, match="unknown"):
        runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    assert send.call_count == 1


@pytest.mark.parametrize("change", ["text", "schema", "timeout"])
def test_mismatch(tmp_path, monkeypatch, change):
    send = Mock(side_effect=[chat(ALL)])
    runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    if change == "text":
        monkeypatch.setattr(question_v2, "START", "Changed.")
    elif change == "schema":
        monkeypatch.setattr(reply_v2, "schema", lambda keys: {})
    else:
        monkeypatch.setattr(v1, "_request_timeout_seconds", lambda mid: 1)
    with pytest.raises(ValueError, match="saved .* requested"):
        runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    assert send.call_count == 1


def test_v1(tmp_path):
    (tmp_path / "predictions.csv").touch()
    with pytest.raises(ValueError, match="v2-only"):
        runner.run([QUESTION], [CHAT], tmp_path, pytest.fail, 100)


def test_limit_including_resume(tmp_path):
    send = Mock(side_effect=[chat({}), chat(ALL)])
    maximum = runner.maximum(runner.request(QUESTION, CHAT))
    for limit in (None, 0, maximum, maximum):
        with pytest.raises(ValueError, match="limit"):
            runner.run([QUESTION], [CHAT], tmp_path, send, limit)
        assert send.call_count == int(limit == maximum)
    runner.run([QUESTION], [CHAT], tmp_path, send, maximum + 1)
    assert saved(tmp_path)["answers"] == ALL
    assert send.call_count == 2


def test_unknown_price(tmp_path, monkeypatch):
    unknown = v1.ReconstructedCost(None, None)
    monkeypatch.setattr(v1, "_reconstruct_token_cost", lambda **kw: unknown)
    with pytest.raises(ValueError, match="price"):
        runner.run([QUESTION], [CHAT], tmp_path, pytest.fail, 100)


def test_retry_and_credentials(tmp_path, monkeypatch, capsys):
    secret = "invented-private-value"
    monkeypatch.setenv("SAMPLE_API_KEY", secret)
    monkeypatch.setattr(v1, "RETRY_BASE_DELAY", 0)
    send = Mock(side_effect=[ConnectionError(secret), chat(ALL) | {"echo": secret}])
    runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    assert send.call_count == 2
    assert secret not in str(send.call_args_list)
    assert secret not in str(saved(tmp_path))
    assert secret not in str(capsys.readouterr())


def test_dry_run(tmp_path, monkeypatch, capsys):
    homes = tmp_path / "homes.json"
    homes.write_text(json.dumps([runner.to_entry(*QUESTION)]))
    monkeypatch.setattr(runner, "_send", pytest.fail)
    runner.main(["--homes", str(homes), "--models", GPT, TEXT, "--dry-run"])
    out = capsys.readouterr().out
    for name in (GPT, TEXT):
        assert f"{name}: 1 homes" in out
    assert out.count("bytes, at most $") == 2


def test_load_retry_is_budgeted(tmp_path, monkeypatch):
    monkeypatch.setattr(v1, "RETRY_BASE_DELAY", 0)
    send = Mock(side_effect=[RuntimeError("temporarily unavailable"), chat(ALL)])
    limit = runner.maximum(runner.request(QUESTION, CHAT))
    with pytest.raises(ValueError, match="limit"):
        runner.run([QUESTION], [CHAT], tmp_path, send, limit)
    assert send.call_count == 1
    runner.run([QUESTION], [CHAT], tmp_path, send, 2 * limit)
    assert send.call_count == 2
    assert saved(tmp_path)["answers"] == ALL


@pytest.mark.parametrize(
    "model,method,raw",
    [(GPT, "responses", response(ALL)), (CHAT, "completion", chat(ALL))],
)
def test_transport_without_cache(model, method, raw, tmp_path, monkeypatch):
    cache = object()
    monkeypatch.setattr(v1.litellm, "cache", cache)

    def planted(**req):
        assert v1.litellm.cache is None
        assert req["caching"] is False
        assert "cache_key" not in req
        return raw

    monkeypatch.setattr(v1, "responses", pytest.fail)
    monkeypatch.setattr(v1, "completion", pytest.fail)
    monkeypatch.setattr(v1, method, planted)
    runner.run([QUESTION], [model], tmp_path, runner._send, 100)
    assert v1.litellm.cache is cache
    assert saved(tmp_path)["answers"] == ALL


def test_filtered_zero_tokens(tmp_path):
    raw = chat("", "content_filter")
    raw["usage"] = USAGE | {"completion_tokens": 0}
    runner.run([QUESTION], [CHAT], tmp_path, Mock(side_effect=[raw]), 100)
    result = saved(tmp_path)
    assert result["calls"][0]["raw"] == raw
    assert result["calls"][0]["usage"]["completion_tokens"] == 0
    assert not result["includes_reserves"]
    assert result["spent"] == 100 * 1.5 / 1_000_000


def test_resume_counts_other_models(tmp_path):
    send = Mock(side_effect=[chat(ALL)])
    runner.run([QUESTION], [TEXT], tmp_path, send, 100)
    limit = runner.maximum(runner.request(QUESTION, CHAT))
    with pytest.raises(ValueError, match="limit"):
        runner.run([QUESTION], [CHAT], tmp_path, send, limit)
    assert send.call_count == 1
