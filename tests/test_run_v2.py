"""No provider calls. Use the invented family from the question tests."""

import json
import subprocess
import sys
from contextlib import nullcontext
from dataclasses import replace
from unittest.mock import Mock

import pytest

from policybench import eval_no_tools as v1
from policybench import question_v2, reply_v2
from policybench import run_v2 as runner
from policybench.answers_v2 import asked
from policybench.completion_budget import (
    completion_budget_from_kwargs,
    with_completion_budget,
)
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
        "choices": [{"message": {"content": text}, "finish_reason": finish}],
        "usage": USAGE,
    }


def response(data):
    return {
        "output": [{"content": [{"type": "output_text", "text": json.dumps(data)}]}],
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
    prompt = question_v2.text(*QUESTION) + "\n\n" + reply_v2.INSTRUCTIONS
    if native:
        expected.update(input=prompt, store=False)
    else:
        expected["messages"] = [{"role": "user", "content": prompt}]
    for field in ("tools", "tool_choice", "response_format"):
        expected.pop(field, None)
    cap = v1.litellm.model_cost.get(mid, {}).get("max_output_tokens")
    limit = min(65_536, cap or 65_536, v1._completion_budget_ceiling(mid))
    expected = with_completion_budget(expected, limit)
    expected.update(timeout=900, caching=False, num_retries=0, max_retries=0)
    assert runner.request(QUESTION, model) == expected


@pytest.mark.parametrize(
    "model,limit",
    [
        (GPT, 65_536),
        # litellm's map says 1,048,576 for Carbon and 128,000 for Sonnet 4.6.
        ("gemini-4-carbon", 32_768),
        ("claude-sonnet-4.6", 64_000),
        ("claude-haiku-4.5", 64_000),
    ],
)
def test_documented_limits(model, limit):
    request = runner.request(QUESTION, model)
    assert completion_budget_from_kwargs(request) == limit


@pytest.mark.parametrize("wrapper", ["```json\n%s\n```", "Here: %s Done.", "%s"])
def test_text(wrapper):
    assert runner.read(wrapper % json.dumps(ALL)) == ALL
    assert not runner.read(wrapper % json.dumps({"snap": CELL | {"value": "zero"}}))


def test_fenced_with_words():
    raw = chat("Here you go.\n```json\n" + json.dumps(ALL) + "\n```\nDone.")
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
    assert history[2]["content"] == reply_v2.again(KEYS[:2])
    assert not {"tools", "tool_choice", "response_format"} & req.keys()


def test_cut_off_then_empty(tmp_path):
    partial = chat('{"snap": ' + json.dumps(CELL) + ', "ssi":', "length")
    send = Mock(side_effect=[partial] + [chat("")] * v1.MAX_REPAIR_ROUNDS)
    runner.run([QUESTION], [TEXT], tmp_path, send, 500)
    result = saved(tmp_path)
    assert result["answers"] == {"snap": CELL}
    assert result["calls"][0]["finish"] == "length"
    assert result["calls"][-1]["finish"] == "empty"
    # The request goes again as it was, without an empty turn.
    first, second, third = (call["request"]["messages"] for call in result["calls"])
    assert len(first) == 1 and len(second) == 3 and second == third
    runner.run([QUESTION], [TEXT], tmp_path, send, 500)
    assert send.call_count == v1.MAX_REPAIR_ROUNDS + 1


def test_refusal():
    raw = chat("")
    raw["choices"][0]["message"]["refusal"] = "Declined"
    result = runner.ask(QUESTION, CHAT, Mock(side_effect=[raw]))
    assert result["calls"][0]["finish"] == "refusal"


def test_crash_after_reply(tmp_path, monkeypatch):
    raw = chat(ALL) | {"model": CHAT}
    send = Mock(side_effect=[raw])
    with monkeypatch.context() as patch:
        patch.setattr(runner, "read", Mock(side_effect=RuntimeError("crash")))
        with pytest.raises(RuntimeError, match="crash"):
            runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    assert saved(tmp_path)["calls"][0]["raw"] == raw
    runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    result = saved(tmp_path)
    assert result["answers"] == ALL
    assert result["model"] == CHAT
    usage = result["calls"][0]["usage"]
    assert usage["provider_resolved_model"] == CHAT
    assert result["spent"] == (100 * 1.5 + 10 * 7.5) / 1_000_000
    assert send.call_count == 1


def test_unknown_outcome(tmp_path):
    send = Mock(side_effect=KeyboardInterrupt)
    with pytest.raises(KeyboardInterrupt):
        runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    (result,) = runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    assert result["failed"] == "unknown"
    assert result["spent"] == round(result["calls"][0]["reserved"], 12)
    assert send.call_count == 1


@pytest.mark.parametrize("change", ["text", "instructions", "timeout", "tokens"])
def test_mismatch(tmp_path, monkeypatch, change):
    send = Mock(side_effect=[chat(ALL)])
    runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    if change == "text":
        monkeypatch.setattr(question_v2, "START", "Changed.")
    elif change == "instructions":
        monkeypatch.setattr(reply_v2, "INSTRUCTIONS", "Changed.")
    else:
        field = "TIMEOUT" if change == "timeout" else "MAX_OUTPUT_TOKENS"
        monkeypatch.setattr(runner, field, 1)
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


def test_lower_cap_and_reservation(monkeypatch):
    mid = v1.MODELS[CHAT]
    monkeypatch.setitem(v1.litellm.model_cost, mid, {"max_output_tokens": 4096})
    price = Mock(return_value=v1.ReconstructedCost(1, False))
    monkeypatch.setattr(v1, "_reconstruct_token_cost", price)
    req = runner.request(QUESTION, CHAT)
    assert req["max_completion_tokens"] == 4096
    assert runner.maximum(req) == 1
    tokens = len(json.dumps(req).encode()) + 2000
    assert price.call_count == 3
    for call in price.call_args_list:
        assert call.kwargs["prompt_tokens"] == tokens
        assert call.kwargs["completion_tokens"] == 4096


def test_ordinary_values(tmp_path, monkeypatch):
    word = "straightforwardly"
    monkeypatch.setenv("MAX_THINKING_TOKENS", "0")
    monkeypatch.setenv("ADVERB", word)
    monkeypatch.setenv("TEST_TOKEN", "1234567890123456")
    raw = chat(ALL) | {"echo": word + " 1234567890123456"}
    runner.run([QUESTION], [CHAT], tmp_path, Mock(return_value=raw), 100)
    assert saved(tmp_path)["calls"][0]["raw"] == raw
    assert saved(tmp_path)["answers"] == ALL


def test_unexplained_is_final():
    first = {KEYS[0]: {"value": 3}}
    send = Mock(side_effect=[chat(first), chat(ALL)])
    result = runner.ask(QUESTION, CHAT, send)
    assert result["identity"] == question_v2.identity(*QUESTION, reply_v2.INSTRUCTIONS)
    assert result["answers"][KEYS[0]] == {"value": 3, "explanation": ""}
    assert result["unexplained"] == KEYS[:1]
    assert send.call_args.kwargs["messages"][-1]["content"] == reply_v2.again(KEYS[1:])


def test_cut_off_cells():
    whole = dict.fromkeys(KEYS[:2], CELL)
    text = json.dumps(whole)[:-1] + ', "third": {"value": 12'
    assert runner.read(chat(text, "length")) == whole


def test_failed_home_then_resume(tmp_path):
    questions = [QUESTION, (replace(QUESTION[0], id="second"), QUESTION[1])]
    send = Mock(side_effect=[ValueError("permanent"), chat(ALL), chat(ALL)])
    first, second = runner.run(questions, [CHAT], tmp_path, send, 100)
    assert first["failed"] == "ValueError" and not first["done"]
    assert second["done"] and second["answers"] == ALL
    first, second = runner.run(questions, [CHAT], tmp_path, send, 100)
    assert first["done"] and "failed" not in first
    assert len(first["calls"]) == 2 and len(second["calls"]) == 1
    assert send.call_count == 3


def test_again(tmp_path, monkeypatch, capsys):
    homes = tmp_path / "homes.json"
    folder = tmp_path / "records"
    homes.write_text(json.dumps([runner.to_entry(*QUESTION)]))
    args = ["--homes", str(homes), "--models", CHAT, "--folder", str(folder)]
    send = Mock(side_effect=[TimeoutError(), chat(ALL)])
    monkeypatch.setattr(runner, "_send", send)
    for _ in range(2):
        with pytest.raises(SystemExit) as exc:
            runner.main(args + ["--limit", "100"])
        assert exc.value.code == 1
        assert QUESTION[0].id in capsys.readouterr().out
        assert send.call_count == 1
    reserve = saved(folder)["calls"][0]["reserved"]
    with pytest.raises(ValueError, match="limit"):
        runner.main(args + ["--again", "--limit", str(reserve)])
    assert send.call_count == 1
    runner.main(args + ["--again", "--limit", "100"])
    result = saved(folder)
    assert result["done"] and result["includes_reserves"]
    assert result["spent"] == round(reserve + 0.000225, 12)
    assert send.call_count == 2


def test_folder_lock_and_unknown_home(tmp_path):
    questions = [QUESTION, (replace(QUESTION[0], id="second"), QUESTION[1])]
    blocked = Mock()

    def send(**req):
        with pytest.raises(BlockingIOError):
            runner.run(questions, [CHAT], tmp_path, blocked, 100)
        raise TimeoutError()

    first, second = runner.run(questions, [CHAT], tmp_path, send, 100)
    blocked.assert_not_called()
    assert first["failed"] == second["failed"] == "unknown"
    assert first["calls"][0]["started"] <= second["calls"][0]["started"]


@pytest.mark.parametrize("stage", ["write_text", "open", "fsync", "replace", "dir"])
def test_v2_disk_full(stage, tmp_path, monkeypatch):
    owner = runner.os if stage in ("fsync", "dir") else runner.Path
    method = "fsync" if owner is runner.os else stage
    original = getattr(owner, method)
    send = Mock(return_value=chat(ALL))
    count = 0

    def fault(*args, **kwargs):
        nonlocal count
        if send.called:
            count += 1
            if count == (2 if stage == "dir" else 1):
                raise OSError(28, "disk full")
        return original(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(owner, method, fault)
        # A second write at once can find room. "open" is the first part of a write.
        again = stage in ("write_text", "open")
        with nullcontext() if again else pytest.raises(OSError, match="disk full"):
            runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    (row,) = runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    assert row["answers"] == ALL and send.call_count == 1


@pytest.mark.parametrize("sent", [False, True])
def test_v2_disk_stays_full(tmp_path, monkeypatch, sent):
    """The run waits for room, before a request and with a reply, and goes on. The log
    may be on the full disk too."""
    original = runner.Path.write_text
    send = Mock(return_value=chat(ALL))
    waits = []

    def fault(self, *args, **kwargs):
        if send.called == sent and len(waits) < 3:
            raise OSError(28, "disk full")
        return original(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(runner.Path, "write_text", fault)
        patch.setattr(runner.time, "sleep", waits.append)
        patch.setattr("builtins.print", Mock(side_effect=OSError(28, "disk full")))
        (row,) = runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    assert waits == [60] * 3
    assert row["done"] and row["answers"] == ALL and send.call_count == 1
    assert saved(tmp_path)["done"]


def test_v2_disk_breaks(tmp_path, monkeypatch):
    fault = Mock(side_effect=OSError(5, "broken disk"))
    monkeypatch.setattr(runner.Path, "write_text", fault)
    with pytest.raises(OSError, match="broken disk"):
        runner.run([QUESTION], [CHAT], tmp_path, Mock(), 100)
    assert fault.call_count == 2


def test_v2_finder(tmp_path):
    (tmp_path / ".DS_Store").write_text("")
    (row,) = runner.run([QUESTION], [CHAT], tmp_path, Mock(return_value=chat(ALL)), 100)
    assert row["done"]


def test_v2_broken(tmp_path):
    send = Mock(return_value=chat(ALL))
    runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    path = next(tmp_path.iterdir()).with_suffix(".pending")
    for data in ("{", "{}"):
        path.write_text(data)
        runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    assert {p.read_text() for p in tmp_path.glob("*.broken*")} == {"{", "{}"}
    assert send.call_count == 1


@pytest.mark.parametrize("wrap", ["%s", "Here:\n```json\n%s\n```"])
@pytest.mark.parametrize("n", [1, 2])
def test_v2_duplicates(wrap, n):
    first = '"snap":{"value":%d}' % n
    last = '"snap":{"value":2,"explanation":"final"}'
    for text in ("{%s,%s}", "draft {%s} final {%s}"):
        expected = {"snap": {"value": 2, "explanation": "final"}} if n == 2 else {}
        assert runner.read(wrap % (text % (first, last))) == expected
    repeated = runner.read(wrap % ('{"snap":{"value":%d,"value":2}}' % n))
    assert repeated == ({"snap": {"value": 2, "explanation": ""}} if n == 2 else {})
    assert not runner.read(wrap % '{"extra":{"snap":{"value":3}}}')


def test_v2_boundaries():
    a, b = '{"snap":{"value":1', "2}}"
    parts = [{"type": "output_text", "text": x} for x in (a, b)]
    raw = {"output": [{"content": [p]} for p in parts], "output_text": a + b}
    assert not runner.read(raw)
    assert runner.read({"output": [{"content": parts}]})["snap"]["value"] == 12
    words = '}" {"ssi":{"value":4}}'
    data = {"snap": CELL | {"explanation": words}, "second": CELL}
    assert runner.read("{oops " + json.dumps(data)[:-1] + ', "third": {') == data


def test_v2_line_break():
    text = '{"snap": {"explanation": "one\ntwo", "value": 12}, "ssi": {"value": 4}}'
    found = runner.read(text)
    assert found["snap"] == {"value": 12, "explanation": "one\ntwo"}
    assert found["ssi"]["value"] == 4


def test_v2_nested():
    deep = '{"snap": {"value": 1}, "ssi": ' + '{"a":' * 20_000
    assert set(runner.read(deep)) == {"snap"}


def test_v2_alias(tmp_path):
    alias = "gemini/" + CHAT
    send = Mock(return_value=chat(ALL))
    with pytest.raises(ValueError, match="Duplicate"):
        runner.run([QUESTION], [CHAT, alias], tmp_path, send, 100)
    send.assert_not_called()
    runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    with pytest.raises(ValueError, match="Duplicate"):
        runner.run([QUESTION], [alias], tmp_path, send, 100)
    assert send.call_count == 1


@pytest.mark.parametrize("cost,expected", [(0.3, 0.3000), (0, 0.000225)])
def test_v2_higher(cost, expected):
    raw = chat(ALL) | {"usage": USAGE | {"cost": cost}}
    assert runner.ask(QUESTION, CHAT, Mock(return_value=raw))["spent"] == expected


@pytest.mark.parametrize("model", ["kimi-k3", "grok-4.7", "deepseek-v4.1-flash"])
def test_v2_zeros_for_no_usage(model):
    """litellm writes zeros there, and a prompt never has none."""
    usage = dict(prompt_tokens=0, completion_tokens=0, total_tokens=0)
    row = runner.ask(QUESTION, model, Mock(return_value=chat(ALL) | {"usage": usage}))
    assert row["done"] and row["includes_reserves"]
    assert row["spent"] == round(row["calls"][0]["reserved"], 12) > 0


def test_v2_null_usage():
    row = runner.ask(QUESTION, CHAT, Mock(return_value=chat(ALL) | {"usage": None}))
    assert row["done"] and row["answers"] == ALL and row["includes_reserves"]


def test_v2_thinking_in_a_filtered_reply():
    usage = dict(prompt_tokens=1000, completion_tokens=0, total_tokens=66_000)
    raw = chat({}) | {"usage": usage}
    row = runner.ask(QUESTION, "gemini-4-neon", Mock(return_value=raw))
    first = row["calls"][0]["usage"]["total_cost_usd"]
    assert first == pytest.approx((1000 * 3 + 65_000 * 15) / 1e6)


@pytest.mark.parametrize(
    "model, rate",
    [("gemini-4-carbon", 20), ("gemini-4-argon", 20), ("gemini-3.8-flash", 7.5)]
    + [("gemini-3.7-flash", 7.5)]
    + [("gemini-4-neon", 15)],
)
def test_v2_gemini_prices(model, rate):
    """https://ai.google.dev/gemini-api/docs/pricing, for January 2027."""
    usage = dict(prompt_tokens=9000, completion_tokens=20_000, total_tokens=29_000)
    row = runner.ask(QUESTION, model, Mock(return_value=chat(ALL) | {"usage": usage}))
    assert row["spent"] == pytest.approx((9000 * rate / 5 + 20_000 * rate) / 1e6)
    meta = row["calls"][0]["usage"]
    assert meta["estimated_cost_usd"] == meta["total_cost_usd"] == row["spent"]
    budget = completion_budget_from_kwargs(row["request"])
    assert row["calls"][0]["reserved"] > budget * rate / 1e6


@pytest.mark.parametrize("status, spent", [(401, 0), (403, 0), (404, 0), (400, 1)])
def test_v2_refused(status, spent):
    error = ValueError()
    error.status_code = status
    row = runner.ask(QUESTION, CHAT, Mock(side_effect=error))
    assert row["failed"] and not row["done"]
    assert row["spent"] == round(row["calls"][0]["reserved"] * spent, 12)
    assert row["includes_reserves"] == bool(spent)


@pytest.mark.parametrize(
    "behind, seen, owed",
    [(200, "RateLimitError", True), (None, "RateLimitError", True)]
    + [(429, "RateLimitError", False), (400, "AuthenticationError", False)],
)
def test_v2_the_status_behind_litellms(monkeypatch, behind, seen, owed):
    """litellm goes by the text. A paid reply that it can't read can have the words of a
    rate limit, and Google says 400 to a wrong key."""
    monkeypatch.setattr(v1, "MAX_ATTEMPTS", 1)

    def send(**req):
        try:
            error = ValueError("behind")
            if behind:
                error.status_code = behind
            raise error
        except ValueError:
            raise getattr(v1.litellm, seen)("", llm_provider="xai", model=CHAT)

    row = runner.ask(QUESTION, CHAT, send)
    assert row["includes_reserves"] == owed
    assert row["spent"] == round(row["calls"][0]["reserved"] * owed, 12)


def test_v2_rate_limit(monkeypatch):
    """Nothing is owed for it, and the next request goes out at once."""
    monkeypatch.setattr(v1, "RETRY_BASE_DELAY", 0)
    busy = v1.litellm.RateLimitError("busy", llm_provider="gemini", model=CHAT)
    row = runner.ask(QUESTION, CHAT, Mock(side_effect=[busy, chat(ALL)]))
    assert row["done"] and not row["includes_reserves"]
    paid = row["calls"][1]["usage"]["total_cost_usd"]
    assert row["spent"] == pytest.approx(paid)


@pytest.mark.parametrize(
    "code, finish", [("server_error", "failed"), ("invalid_prompt", "empty")]
)
def test_v2_a_reply_that_says_it_failed(monkeypatch, code, finish):
    """A failure that passes goes again like HTTP 500. It isn't an empty answer."""
    monkeypatch.setattr(v1, "RETRY_BASE_DELAY", 0)
    cause = dict(status="failed", error=dict(code=code, message="x"))
    failed = cause | dict(output=[])
    row = runner.ask(QUESTION, GPT, Mock(side_effect=[failed, response(ALL)]))
    assert row["calls"][0]["finish"] == finish and row["answers"] == ALL
    row = runner.ask(QUESTION, GPT, Mock(return_value=failed))
    assert row.get("failed") == ("failed" if finish == "failed" else None)
    if finish == "empty":
        # What it says counts, and nobody buys it again.
        row = runner.ask(QUESTION, GPT, Mock(return_value=response(ALL) | cause))
        assert row["done"] and row["answers"] == ALL and len(row["calls"]) == 1


def test_v2_an_error_that_is_no_object():
    assert not runner.passing_failure(dict(status="failed", error="server_error"))


@pytest.mark.parametrize("version", ["gemini-somebody-else", None])
def test_v2_name_from_google(version):
    from litellm import ModelResponse
    from litellm.llms.vertex_ai.gemini.vertex_and_google_ai_studio_gemini import (
        VertexGeminiConfig,
    )

    runner._keep_gemini_names()
    runner._keep_gemini_names()
    answer = {"content": {"role": "model", "parts": [{"text": "{}"}]}}
    counts = dict(promptTokenCount=9, candidatesTokenCount=1, totalTokenCount=10)
    raw = dict(candidates=[answer | {"finishReason": "STOP"}], usageMetadata=counts)
    raw |= {"modelVersion": version} if version else {}
    config = VertexGeminiConfig()
    reply = config._transform_google_generate_content_to_openai_model_response(
        completion_response=raw,
        model_response=ModelResponse(),
        model=CHAT,
        logging_obj=Mock(optional_params={}),
        raw_response=Mock(headers={}),
    )
    assert reply.model == (version or CHAT)


@pytest.mark.parametrize("tokens,factor", [(200_000, 1), (200_001, 2)])
def test_v2_grok(tokens, factor):
    model = "grok-4.7"
    req = runner.request(QUESTION, model)
    req["pad"] = ""
    req["pad"] = "x" * (tokens - 2000 - len(json.dumps(req).encode()))
    budget = completion_budget_from_kwargs(req)
    assert runner.maximum(req) == pytest.approx(
        factor * (2 * tokens + 6 * budget) / 1e6
    )
    raw = chat(ALL) | {"usage": USAGE | {"prompt_tokens": tokens}}
    row = runner.ask(QUESTION, model, Mock(return_value=raw))
    assert row["spent"] == factor * (2 * tokens + 60) / 1e6


@pytest.mark.parametrize("tokens, factor", [(100_000, 1), (100_001, 5)])
def test_v2_haiku(tokens, factor):
    """https://platform.claude.com/docs/en/about-claude/pricing: $0.50 and $2.50 a
    million where the prompt has more than 100,000 tokens."""
    usage = dict(prompt_tokens=tokens, completion_tokens=1000)
    raw = chat(ALL) | {"usage": usage, "model": "claude-haiku-5-5"}
    row = runner.ask(QUESTION, "claude-haiku-5.5", Mock(return_value=raw))
    assert row["spent"] == pytest.approx(factor * (0.1 * tokens + 500) / 1e6)


def test_v2_accept_name(tmp_path, monkeypatch):
    send = Mock(return_value=chat(ALL) | {"model": "other"})
    folder = tmp_path / "records"
    with pytest.raises(ValueError, match=CHAT + ".*other"):
        runner.run([QUESTION], [CHAT], folder, send, 100)
    row = saved(folder)
    assert row["calls"][0]["answered_by"] == "other" and row["spent"] == 0.000225
    homes = tmp_path / "homes.json"
    homes.write_text(json.dumps([runner.to_entry(*QUESTION)]))
    monkeypatch.setattr(runner, "_send", send)
    args = ["--homes", str(homes), "--models", CHAT, "--folder", str(folder)]
    runner.main(
        args + ["--limit", "100", "--accept-name", "other", "--accept-name", "x"]
    )
    assert saved(folder)["answers"] == ALL and send.call_count == 1


@pytest.mark.parametrize(
    "name", [None, CHAT + "-20261206", "a/b/" + CHAT.upper() + "-2026-12-06-latest"]
)
def test_v2_name(name):
    raw = chat(ALL) if name is None else chat(ALL) | {"model": name}
    row = runner.ask(QUESTION, CHAT, Mock(return_value=raw))
    assert row["calls"][0]["answered_by"] == name
    assert row["answers"] == ALL


def test_v2_odd():
    raw = chat(ALL) | {"odd": [float("nan"), b"abc", runner.date(2026, 1, 1)]}
    row = runner.ask(QUESTION, CHAT, Mock(return_value=raw))
    assert row["calls"][0]["raw"]["odd"] == ["nan", "b'abc'", "2026-01-01"]
    json.dumps(row, allow_nan=False)


@pytest.mark.parametrize(
    "bad",
    [
        {"choices": [None]},
        {"usage": "oops"},
        {"usage": USAGE | {"cost": "0.30"}},
        {"usage": USAGE | {"cost": float("inf")}},
        {"usage": USAGE | {"prompt_tokens": -1}},
        {"usage": USAGE | {"completion_tokens": True}},
        {"usage": USAGE | {"completion_tokens": 1.5}},
    ],
)
def test_v2_unreadable(bad, tmp_path):
    questions = [QUESTION, (replace(QUESTION[0], id="second"), QUESTION[1])]
    send = Mock(side_effect=[chat(ALL) | bad, chat(ALL), chat(ALL)])
    for _ in range(2):
        first, second = runner.run(questions, [CHAT], tmp_path, send, 100)
        assert first["failed"] == "unreadable reply" and second["done"]
        assert first["spent"] == round(first["calls"][0]["reserved"], 12)
        assert send.call_count == 2
    first, second = runner.run(questions, [CHAT], tmp_path, send, 100, again=True)
    assert first["done"] and first["includes_reserves"] and send.call_count == 3


def test_v2_cache(tmp_path):
    raw = v1.litellm.ModelResponse(**chat(ALL))
    raw._hidden_params["cache_hit"] = True
    send = Mock(return_value=raw)
    for _ in range(2):
        with pytest.raises(RuntimeError, match="cached"):
            runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    assert saved(tmp_path)["calls"][0]["cache_hit"] and send.call_count == 1


def test_v2_retry_bound(monkeypatch):
    monkeypatch.setattr(v1, "RETRY_BASE_DELAY", 0)
    send = Mock(side_effect=ConnectionError())
    row = runner.ask(QUESTION, CHAT, send)
    assert send.call_count == v1.MAX_ATTEMPTS
    assert row["spent"] == round(row["calls"][0]["reserved"] * v1.MAX_ATTEMPTS, 12)


def test_v2_repr(tmp_path):
    class Odd:
        def __str__(self):
            raise ValueError

        def __repr__(self):
            return "odd"

    raw = chat(ALL) | {"odd": Odd()}
    send = Mock(return_value=raw)
    (row,) = runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    assert row["failed"] == "unreadable reply"
    assert row["calls"][0]["raw"] == repr(raw)


@pytest.mark.parametrize(
    "answered, requested, same",
    [
        ("gpt-6.3-astra-2026-12-01", "openai/gpt-6.3-astra", True),
        ("claude-haiku-4-5-20251001", "claude-haiku-4-5-20251001", True),
        ("claude-haiku-4-5-20260901", "claude-haiku-4-5-20251001", False),
        ("grok-4.7", "xai/grok-4.7-latest", True),
        ("gemini-3.6-flash", "gemini-3.5-flash", False),
        ("deepseek-flash", "deepseek-v4-flash", False),
    ],
)
def test_v2_same_model(answered, requested, same):
    assert runner.same_model(answered, requested) == same


def test_v2_stale_pending(tmp_path):
    send = Mock(return_value=chat(ALL))
    runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    old = saved(tmp_path)
    path = next(tmp_path.iterdir()).with_suffix(".pending")
    old["calls"][0]["raw"] = chat({})
    path.write_text(json.dumps(old))
    (row,) = runner.run([QUESTION], [CHAT], tmp_path, send, 100)
    assert row["calls"][0]["raw"] == chat(ALL)
    assert len(list(tmp_path.glob("*.broken*"))) == 1
