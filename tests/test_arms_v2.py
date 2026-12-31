"""Invented native transcripts. Never let an HTTP request leave the process."""

import builtins
import json
import time
from copy import deepcopy
from dataclasses import replace
from unittest.mock import Mock

import httpx
import pytest
from litellm.litellm_core_utils.core_helpers import map_finish_reason

from policybench import arms_v2 as arms
from policybench import eval_no_tools as v1
from policybench import reply_v2, study_v2
from policybench import run_v2 as runner
from tests.test_run_v2 import ALL, CHAT, GPT, KEYS, QUESTION, chat, response

CLAUDE = "claude-opus-5.6"
MODELS = [CLAUDE, GPT, CHAT]
ARM = "web+calculator"
KEY = "fake-provider-key-123456789"
FN = arms.Calculator(
    "calculate",
    "Invented",
    {"type": "object"},
    lambda a: {"n": 1},
    version="engine 1",
)
DOMAINS = ["policybench.org", "github.com", "githubusercontent.com"]
NO = {"error": ["No calculations are left."], "calculations_left": 0}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("Unexpected network access")

    monkeypatch.setattr(httpx.Client, "send", blocked)
    monkeypatch.setattr(httpx.AsyncClient, "send", blocked)
    for api in (arms.Google, arms.Anthropic, arms.OpenAI):
        monkeypatch.setenv(api.key, KEY)


def text(model, data):
    s = json.dumps(data)
    chunks = [s[i : i + 13] for i in range(0, len(s), 13)]
    if model == GPT:
        return [
            dict(
                type="message",
                role="assistant",
                content=[
                    dict(type="output_text", text=c, annotations=[]) for c in chunks
                ],
            )
        ]
    if model == CHAT:
        return [dict(thought=True, text=json.dumps(ALL))] + [
            dict(text=c) for c in chunks
        ]
    return [dict(type="text", text=c, citations=[]) for c in chunks]


def call(model, i, args=None):
    f = dict(name="calculate", id=str(i))
    args = {} if args is None else args
    if model == GPT:
        return dict(
            type="function_call", call_id=str(i), arguments=json.dumps(args), **f
        )
    if model == CHAT:
        return dict(functionCall=dict(args=args, **f), thoughtSignature="sig")
    return dict(type="tool_use", input=args, **f)


def search(model, i=0):
    k = f"s{i}"
    if model == GPT:
        return [dict(type="web_search_call", id=k, action=dict(type="search"))]
    if model == CHAT:
        return [
            dict(
                toolCall=dict(
                    id=k, toolType="GOOGLE_SEARCH_WEB", args=dict(queries=["q"])
                ),
                thoughtSignature="a",
            ),
            dict(toolResponse=dict(id=k, response={}), thoughtSignature="b"),
        ]
    return [
        dict(type="server_tool_use", id=k, name="web_search", input={"query": "q"}),
        dict(type="web_search_tool_result", tool_use_id=k, content=[]),
    ]


def reply(model, parts, reason=None):
    usage = dict(input_tokens=100, output_tokens=10)
    if model == GPT:
        usage["input_tokens_details"] = dict(cached_tokens=20, cache_write_tokens=5)
        return dict(
            output=[dict(type="reasoning", encrypted_content="signed", extra=9)]
            + parts,
            status="incomplete" if reason else "completed",
            incomplete_details=dict(reason=reason) if reason else None,
            usage=usage,
            model=model,
        )
    if model == CHAT:
        content = dict(role="model", parts=parts, extra=7)
        return dict(
            candidates=[dict(content=content, finishReason=reason or "STOP")],
            modelVersion=model,
            usageMetadata=dict(
                promptTokenCount=100,
                cachedContentTokenCount=20,
                candidatesTokenCount=7,
                thoughtsTokenCount=3,
                toolUsePromptTokenCount=500,
            ),
        )
    n = sum(p["type"] == "server_tool_use" for p in parts)
    usage.update(
        input_tokens=75,
        cache_read_input_tokens=20,
        cache_creation_input_tokens=5,
        server_tool_use=dict(web_search_requests=n),
    )
    thinking = dict(type="thinking", thinking="hmm", signature="original", extra=True)
    stop = "tool_use" if any(p["type"] == "tool_use" for p in parts) else "end_turn"
    return dict(
        role="assistant",
        content=[thinking] + parts,
        usage=usage,
        model=v1.MODELS[model],
        stop_reason=reason or stop,
    )


def answer(model):
    return reply(model, text(model, ALL))


def conversation(model, replies, fn=FN):
    sent = []
    stream = iter(replies)

    def send(**body):
        sent.append(deepcopy(body))
        return next(stream)

    row = runner.ask(QUESTION, model, send, ARM, fn)
    assert len(sent) == len(replies)
    assert sent == [c["request"] for c in row["calls"]]
    if model == CLAUDE:
        for prev, cur in zip(sent, sent[1:]):
            assert prev["tools"] == cur["tools"]
            assert unmarked(cur)[: len(prev["messages"])] == unmarked(prev)
    return row, sent


def unmarked(body):
    messages = deepcopy(body["messages"])
    last = next(m for m in reversed(messages) if m["role"] == "user")
    assert last["content"][-1].pop("cache_control") == {"type": "ephemeral"}
    return messages


def check_next(model, prev, cur, raw, results, words=None, searches=0):
    expected = deepcopy(prev)
    if model == CLAUDE:
        messages = unmarked(prev)
        messages.append(dict(role="assistant", content=raw["content"]))
        blocks = [
            dict(type="tool_result", tool_use_id=str(i), content=json.dumps(r))
            for i, r in results
        ]
        if words:
            blocks.append(dict(type="text", text=words))
            expected["tool_choice"] = {"type": "none"}
        if blocks:
            messages.append(dict(role="user", content=blocks))
        last = next(m for m in reversed(messages) if m["role"] == "user")
        last["content"][-1]["cache_control"] = {"type": "ephemeral"}
        expected["messages"] = messages
    elif model == GPT:
        items = expected["input"]
        if isinstance(items, str):
            items = [dict(role="user", content=items)]
        items.extend(raw["output"])
        items.extend(
            dict(type="function_call_output", call_id=str(i), output=json.dumps(r))
            for i, r in results
        )
        if words:
            items.append(dict(role="user", content=words))
            expected["tool_choice"] = "none"
        if searches:
            expected["max_tool_calls"] -= searches
            if not expected["max_tool_calls"]:
                del expected["max_tool_calls"], expected["tools"][0]
                expected["include"] = ["reasoning.encrypted_content"]
        expected["input"] = items
    else:
        expected["contents"].append(raw["candidates"][0]["content"])
        parts = [
            dict(functionResponse=dict(name="calculate", id=str(i), response=r))
            for i, r in results
        ]
        if words:
            parts.append(dict(text=words))
            expected["toolConfig"]["functionCallingConfig"] = {"mode": "NONE"}
            expected["tools"] = [
                t for t in expected["tools"] if "googleSearch" not in t
            ]
        expected["contents"].append(dict(role="user", parts=parts))
    assert cur == expected


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("arm", ["web", ARM])
def test_wire(monkeypatch, model, arm):
    seen = []

    class Captured(BaseException):
        pass

    def capture(self, request, **kw):
        seen.append(request)
        if len(seen) == 1:
            raise Captured
        return httpx.Response(200, json=answer(model), request=request)

    monkeypatch.setattr(httpx.Client, "send", capture)
    with pytest.raises(Captured):
        runner._send(**runner.request(QUESTION, model))
    row = runner.ask(QUESTION, model, runner._send, arm, FN)
    assert row["answers"] == ALL
    base, native = seen
    assert KEY not in str(native.url) and KEY not in json.dumps(row)
    expected = json.loads(base.content)
    notice = (
        "Web search is available. Use it or leave it unused, as you see fit."
        if arm == "web"
        else (
            "Web search and `calculate`, a US tax and benefit calculator, are "
            "available. Use either, both or neither, as you see fit. Up to 8 "
            "successful calculations are available in 24 attempts."
        )
    )
    extra = "\n\n" + notice
    fn = dict(name="calculate", description="Invented", parameters=FN.schema)
    if model == CLAUDE:
        assert native.headers["x-api-key"] == KEY
        assert native.headers["anthropic-version"] == "2023-06-01"
        block = expected["messages"][0]["content"][0]
        block["text"] += extra
        block["cache_control"] = {"type": "ephemeral"}
        expected["tools"] = [
            dict(
                type="web_search_20260318",
                name="web_search",
                allowed_callers=["direct"],
                blocked_domains=DOMAINS,
                max_uses=50,
            )
        ]
        fn["input_schema"] = fn.pop("parameters")
    elif model == GPT:
        assert native.headers["authorization"] == "Bearer " + KEY
        expected["input"] += extra
        expected.update(
            tools=[dict(type="web_search", filters=dict(blocked_domains=DOMAINS))],
            max_tool_calls=50,
            include=["reasoning.encrypted_content", "web_search_call.action.sources"],
        )
        fn.update(type="function", strict=False)
    else:
        assert native.headers["x-goog-api-key"] == KEY
        assert native.url.path == f"/v1beta/models/{model}:generateContent"
        expected["contents"][0]["parts"][0]["text"] += extra
        expected.update(
            tools=[{"googleSearch": {}}],
            toolConfig={"includeServerSideToolInvocations": True},
        )
        if arm == ARM:
            expected["toolConfig"]["functionCallingConfig"] = {"mode": "VALIDATED"}
        fn["parametersJsonSchema"] = fn.pop("parameters")
        fn = dict(functionDeclarations=[fn])
    if arm == ARM:
        expected["tools"].append(fn)
    assert json.loads(native.content) == expected == row["settings"]["first"]


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("groups", [(2,), (3, 3, 3), (9,), (8, 1, 1)])
def test_batches(model, groups):
    replies = []
    results = []
    i = 0
    for n in groups:
        parts = search(model, i) + [call(model, j) for j in range(i, i + n)]
        replies.append(reply(model, parts + text(model, {KEYS[0]: {"value": 99}})))
        results.append(
            [
                (j, dict(n=1, calculations_left=7 - j) if j < 8 else NO)
                for j in range(i, i + n)
            ]
        )
        i += n
    fn = Mock(return_value={"n": 1})
    row, bodies = conversation(
        model,
        replies + [answer(model)],
        replace(FN, calculate=fn),
    )
    assert row["answers"] == ALL and fn.call_count == min(i, 8)
    for k, raw in enumerate(replies):
        close = arms.CLOSE if groups == (8, 1, 1) and k == 2 else None
        check_next(model, bodies[k], bodies[k + 1], raw, results[k], close, 1)


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("cut", [False, True])
def test_repair_and_truncation(model, cut):
    reason = (
        {GPT: "max_output_tokens", CHAT: "MAX_TOKENS", CLAUDE: "max_tokens"}[model]
        if cut
        else None
    )
    first = reply(model, [call(model, 1)], reason)
    partial = {k: ALL[k] for k in KEYS[2:]}
    second = reply(
        model, text(model, ALL) + search(model) + text(model, partial), reason
    )
    row, b = conversation(model, [first, second, answer(model)])
    assert row["answers"] == ALL
    result = dict(n=1, calculations_left=7)
    if cut:
        # Its call may lack facts, and it isn't one of the eight.
        error = ["The arguments aren't a JSON object."]
        result = dict(error=error, calculations_left=8)
    check_next(model, b[0], b[1], first, [(1, result)])
    check_next(model, b[1], b[2], second, [], reply_v2.again(KEYS[:2]), 1)


@pytest.mark.parametrize("model", MODELS)
def test_errors(model):
    def calculate(a):
        if a["i"] == 1:
            raise ValueError
        if a["i"] == 2:
            time.sleep(1)
        return {"n": 1} if a["i"] == 3 else {"error": ["Try again."]}

    fn = replace(FN, calculate=Mock(side_effect=calculate), timeout=0.02)
    parts = [call(model, 0, [])] + [call(model, i, {"i": i}) for i in range(1, 25)]
    raw = reply(model, parts)
    row, b = conversation(model, [raw, answer(model)], fn)
    assert fn.calculate.call_count == 23
    errors = [
        "The arguments aren't a JSON object.",
        "The calculation failed.",
        "The calculation timed out.",
    ]
    values = [dict(error=[e], calculations_left=8) for e in errors]
    values.append(dict(n=1, calculations_left=7))
    values.extend(
        dict(error=["Try again."], calculations_left=7 if i < 23 else 0)
        for i in range(4, 24)
    )
    check_next(model, b[0], b[1], raw, list(enumerate(values + [NO])))
    assert len(row["calculations"]) == 25


def test_pauses_and_deferred_close():
    pauses = [reply(CLAUDE, search(CLAUDE, i), "pause_turn") for i in range(19)]
    for count in (5, 40):
        replies = (pauses * 3)[:count]
        row, b = conversation(
            CLAUDE, replies + ([answer(CLAUDE)] if count == 5 else [])
        )
        for i in range(len(b) - 1):
            check_next(CLAUDE, b[i], b[i + 1], replies[i], [])
        if count == 40:
            assert row["failed"] == "Request limit reached"
        else:
            assert row["answers"] == ALL
    # Pauses aren't rounds with the calculator. After 20 rounds the closing request
    # still waits for an open search.
    start, end = search(CLAUDE, 20)
    fn = replace(FN, calculate=Mock(return_value={"error": ["x"]}))
    replies = pauses[:9] + [reply(CLAUDE, [call(CLAUDE, i)]) for i in range(19)]
    replies.append(reply(CLAUDE, [start, call(CLAUDE, 19)]))
    replies.append(reply(CLAUDE, [end, call(CLAUDE, 20)]))
    row, b = conversation(CLAUDE, replies + [answer(CLAUDE)], fn)
    result = dict(error=["x"], calculations_left=8)
    for i, raw in enumerate(replies):
        results = [] if i < 9 else [(i - 9, result)]
        check_next(
            CLAUDE, b[i], b[i + 1], raw, results, arms.CLOSE if i == 29 else None
        )
    assert row["answers"] == ALL


def test_failed_requests_are_no_replies(monkeypatch):
    monkeypatch.setattr(v1, "RETRY_BASE_DELAY", 0)
    monkeypatch.setattr(arms, "REQUESTS", 3)
    calls = [reply(GPT, [call(GPT, i)]) for i in range(3)]
    fault = ConnectionRefusedError()

    def ask(*replies):
        send = Mock(side_effect=replies)
        row = runner.ask(QUESTION, GPT, send, ARM, FN)
        assert send.call_count == len(row["calls"]) == len(replies)
        return row

    row = ask(fault, calls[0], fault, calls[1], fault, answer(GPT))
    assert row["answers"] == ALL and row["done"]
    assert ask(fault, *calls)["failed"] == "Request limit reached"
    assert (
        ask(calls[0], *[fault] * v1.MAX_ATTEMPTS)["failed"] == "ConnectionRefusedError"
    )


def test_another_calculator(tmp_path):
    """A saved run doesn't go on with a calculator that may answer otherwise."""

    def run(send, version, question=QUESTION):
        fn = replace(FN, version=version)
        return runner.run(
            [question], [GPT], tmp_path, send, 1000, arm=ARM, calculator=fn
        )

    run(Mock(side_effect=[ValueError()]), "engine 1")
    with pytest.raises(ValueError, match="saved settings differs"):
        run(pytest.fail, "engine 2")
    other = replace(QUESTION[0], id="another"), *QUESTION[1:]
    with pytest.raises(ValueError, match="saved calculator differs"):
        run(pytest.fail, "engine 2", other)
    with pytest.raises(ValueError, match="needs a version"):
        run(pytest.fail, "")


def test_search_exhaustion():
    groups = [20, 20, 10]
    replies = [
        reply(GPT, [search(GPT, 20 * i + j)[0] for j in range(n)] + [call(GPT, i)])
        for i, n in enumerate(groups)
    ]
    row, b = conversation(GPT, replies + [answer(GPT)])
    for i, n in enumerate(groups):
        check_next(
            GPT,
            b[i],
            b[i + 1],
            replies[i],
            [(i, dict(n=1, calculations_left=7 - i))],
            searches=n,
        )
    assert row["answers"] == ALL


@pytest.mark.parametrize(
    "reason",
    [
        "MALFORMED_FUNCTION_CALL",
        "MALFORMED_RESPONSE",
        "UNEXPECTED_TOOL_CALL",
        "TOO_MANY_TOOL_CALLS",
    ],
)
def test_empty_google(reason):
    row, b = conversation(CHAT, [reply(CHAT, [], reason), answer(CHAT)])
    assert b[0] == b[1] and row["answers"] == ALL


@pytest.mark.parametrize("model", MODELS)
def test_cost_and_reserve(model, tmp_path):
    raw = reply(model, search(model) + text(model, ALL))
    send = Mock(return_value=raw)

    def run(limit):
        return runner.run([QUESTION], [model], tmp_path, send, limit, arm="web")[0]

    with pytest.raises(ValueError, match="Dollar limit"):
        run(0)
    send.assert_not_called()
    row = run(1000)
    usage = row["calls"][0]["usage"]
    mid = v1.MODELS[model]
    price = v1._reconstruct_token_cost(
        model_name=mid,
        model_id=mid,
        prompt_tokens=100,
        completion_tokens=10,
        cached_prompt_tokens=20,
        cache_write_prompt_tokens=0 if model == CHAT else 5,
    ).usd
    assert row["spent"] == pytest.approx(price + (0.014 if model == CHAT else 0.010))
    assert usage["search_cost_lower_bound"] == (model == CHAT)
    assert usage["prompt_tokens"] == 100 and usage["completion_tokens"] == 10
    raw.pop("usageMetadata" if model == CHAT else "usage")
    row, _ = conversation(model, [raw])
    assert row["includes_reserves"]
    assert row["spent"] == pytest.approx(row["calls"][0]["reserved"])


@pytest.mark.parametrize("model", MODELS)
def test_restart_every_save(model, tmp_path, monkeypatch):
    replies = [
        reply(model, search(model) + [call(model, 0), call(model, 1)]),
        reply(model, text(model, {"x": {"value": 1}})),
        answer(model),
    ]
    expected, bodies = conversation(model, replies)
    sent = []

    def send(**body):
        sent.append(json.dumps(body))
        return replies[len(sent) - 1]

    fn = replace(FN, calculate=Mock(return_value={"n": 1}))

    class Stop(BaseException):
        pass

    save = runner._save

    def interrupt(*a):
        save(*a)
        calls = a[1]["calls"]
        # Let the replacement for each interrupted request reach send.
        if len(calls) % 2 == 0 and "raw" not in calls[-1]:
            return
        raise Stop

    monkeypatch.setattr(runner, "_save", interrupt)
    for _ in range(15):
        try:
            (row,) = runner.run(
                [QUESTION], [model], tmp_path, send, 1000, True, arm=ARM, calculator=fn
            )
            break
        except Stop:
            continue
    else:
        pytest.fail("No progress on restart")
    assert sent == list(map(json.dumps, bodies))
    assert fn.calculate.call_count == 2
    lost = row["calls"][::2]
    assert len(lost) == 3 and all(c["error"] == "unknown" for c in lost)
    held = sum(c["reserved"] for c in lost)
    assert row["spent"] == round(expected["spent"] + held, 12)
    for key in ("answers", "missing", "done", "unexplained"):
        assert row[key] == expected[key]
    (path,) = tmp_path.iterdir()
    assert ARM in path.name and KEY not in path.read_text()


@pytest.mark.parametrize("code", [400, 409, 429, 503])
def test_http_errors(tmp_path, monkeypatch, code):
    monkeypatch.setattr(v1, "RETRY_BASE_DELAY", 0)

    def error(self, request, **kw):
        return httpx.Response(code, text="bad " + KEY, request=request)

    monkeypatch.setattr(httpx.Client, "send", error)
    (row,) = runner.run([QUESTION], [GPT], tmp_path, runner._send, 1000, arm="web")
    assert len(row["calls"]) == (1 if code == 400 else v1.MAX_ATTEMPTS)
    assert row["failed"] == f"HTTP {code}"
    assert row["calls"][0]["detail"] == "bad [REDACTED]"
    assert all(KEY not in p.read_text() for p in tmp_path.iterdir())


@pytest.mark.parametrize("code", [408, 504])
def test_a_gateway_that_gives_up(tmp_path, monkeypatch, code):
    """As without tools, nobody knows whether the model went on."""
    send = Mock(side_effect=lambda r, **kw: httpx.Response(code, request=r))
    monkeypatch.setattr(httpx.Client, "send", send)
    for _ in range(2):
        (row,) = runner.run([QUESTION], [GPT], tmp_path, runner._send, 1000, arm="web")
        assert row["failed"] == "unknown" and str(code) in row["calls"][0]["detail"]
    assert send.call_count == 1 and row["includes_reserves"]


def test_timeout_name_and_unsupported(tmp_path, monkeypatch):
    monkeypatch.setattr(v1, "RETRY_BASE_DELAY", 0)
    send = Mock(
        side_effect=[ConnectionRefusedError(), httpx.ReadTimeout("x"), answer(GPT)]
    )

    def run(again=False):
        return runner.run([QUESTION], [GPT], tmp_path, send, 1000, again, arm="web")[0]

    assert run()["failed"] == run()["failed"] == "unknown"
    assert run(True)["answers"] == ALL
    assert send.call_count == 3
    with pytest.raises(ValueError, match="answered by"):
        runner.ask(QUESTION, GPT, lambda **kw: dict(answer(GPT), model="other"), "web")
    with pytest.raises(ValueError, match="Unsupported provider"):
        runner.ask(QUESTION, "grok-4.3", send, "web")
    req = runner.request(QUESTION, GPT)
    monkeypatch.setattr(runner, "request", lambda *a: dict(req, temperature=0))
    with pytest.raises(ValueError, match="Unsupported request"):
        runner.ask(QUESTION, GPT, send, "web")
    assert send.call_count == 3


@pytest.mark.parametrize("model", MODELS)
def test_none_bytes(model, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: 1)
    monkeypatch.setattr(time, "monotonic", lambda: 2)

    def send(**kw):
        return response(ALL) if model == GPT else chat(ALL)

    original = runner._drive(
        QUESTION, runner._record(QUESTION, model), send, 1000, lambda: None
    )
    explicit = runner.ask(QUESTION, model, send, "none")
    assert "arm" not in explicit
    assert json.dumps(original) == json.dumps(explicit)
    assert json.dumps(explicit["calls"][0]["request"]) == json.dumps(
        runner.request(QUESTION, model)
    )


@pytest.mark.parametrize("model", MODELS)
def test_refusal_and_empty(model):
    raw = {
        GPT: reply(GPT, [dict(type="message", content=[{"type": "refusal"}])]),
        CHAT: {"promptFeedback": {"blockReason": "SAFETY"}},
        CLAUDE: reply(CLAUDE, [], "refusal"),
    }[model]
    row, bodies = conversation(model, [reply(model, []), raw])
    assert bodies[0] == bodies[1]
    assert row["done"] and row["missing"] == KEYS


def test_no_candidates():
    """Google may send the list of replies empty or leave it out."""
    blocked = {"candidates": [], "promptFeedback": {"blockReason": "SAFETY"}}
    row, _ = conversation(CHAT, [blocked])
    assert row["done"] and row["missing"] == KEYS
    row, _ = conversation(CHAT, [{"candidates": []}, answer(CHAT)])
    assert row["answers"] == ALL


@pytest.mark.parametrize("model", MODELS)
def test_close_at_twenty(model):
    fn = replace(FN, calculate=Mock(return_value={"error": ["x"]}))
    replies = [reply(model, [call(model, i)]) for i in range(21)]
    row, b = conversation(model, replies + [answer(model)], fn)
    for i, raw in enumerate(replies):
        result = NO if i == 20 else dict(error=["x"], calculations_left=8)
        check_next(
            model, b[i], b[i + 1], raw, [(i, result)], arms.CLOSE if i == 19 else None
        )
    assert fn.calculate.call_count == 20
    assert row["answers"] == ALL


@pytest.mark.parametrize("model", MODELS)
def test_repair_without_the_calculator(model):
    """A mode for functions would be about none here."""
    part = reply(model, text(model, {k: ALL[k] for k in KEYS[1:]}))
    sent = []

    def send(**body):
        sent.append(deepcopy(body))
        return [part, answer(model)][len(sent) - 1]

    row = runner.ask(QUESTION, model, send, "web")
    assert row["answers"] == ALL and len(sent) == 2
    assert reply_v2.again(KEYS[:1]) in json.dumps(sent[1], ensure_ascii=False).replace(
        "\\n", "\n"
    ).replace('\\"', '"')
    if model == CHAT:
        assert sent[1]["tools"] == []
        assert sent[1]["toolConfig"] == {"includeServerSideToolInvocations": True}
    else:
        off = "none" if model == GPT else {"type": "none"}
        assert sent[1]["tool_choice"] == off
        assert sent[1]["tools"] == sent[0]["tools"]


@pytest.mark.parametrize("arm", ["web", ARM])
@pytest.mark.parametrize(
    "model, reason",
    [(CLAUDE, "refusal"), (CLAUDE, "model_context_window_exceeded")]
    + [(GPT, "content_filter"), (CHAT, "SAFETY")],
)
def test_numbers_in_a_last_reply_count(model, reason, arm):
    """They do without tools too."""
    row = runner.ask(
        QUESTION,
        model,
        Mock(return_value=reply(model, text(model, ALL), reason)),
        arm,
        FN,
    )
    assert row["done"] and row["answers"] == ALL
    part = reply(model, text(model, {k: ALL[k] for k in KEYS[1:]}), reason)
    row = runner.ask(QUESTION, model, Mock(return_value=part), arm, FN)
    assert row["missing"] == KEYS[:1] and len(row["calls"]) == 1
    full = "context_window" in reason
    assert row.get("failed") == ("context window" if full else None)


def test_a_draft_counts_if_nothing_follows(monkeypatch):
    """Claude can pause with numbers. A later reply takes their place, even without
    one of them."""
    monkeypatch.setattr(v1, "RETRY_BASE_DELAY", 0)
    monkeypatch.setattr(arms, "REQUESTS", 2)
    paused = reply(CLAUDE, search(CLAUDE) + text(CLAUDE, ALL), "pause_turn")
    row, _ = conversation(CLAUDE, [paused, paused])
    assert row["failed"] == "Request limit reached" and row["answers"] == ALL
    open_search = reply(CLAUDE, text(CLAUDE, ALL) + search(CLAUDE)[:1], "pause_turn")
    row, _ = conversation(CLAUDE, [paused, open_search])
    assert row["answers"] == {}
    send = Mock(side_effect=[paused, TimeoutError])
    row = runner.ask(QUESTION, CLAUDE, send, "web")
    assert row["failed"] == "unknown" and row["answers"] == ALL
    row, _ = conversation(CLAUDE, [paused, reply(CLAUDE, [], "refusal")])
    assert row["answers"] == {} and row["done"]


@pytest.mark.parametrize("reason", arms.HELD_BACK)
def test_google_holds_a_reply_back(reason):
    row, _ = conversation(CHAT, [reply(CHAT, [], reason)])
    assert row["done"] and row["missing"] == KEYS
    if reason == "ESCALATION":
        return  # litellm doesn't know this one.
    # The condition without tools ends there too.
    raw = chat({}) | dict(choices=[dict(finish_reason=map_finish_reason(reason))])
    raw["choices"][0]["message"] = dict(role="assistant", content="")
    row = runner.ask(QUESTION, CHAT, Mock(return_value=raw), "none")
    assert row["done"] and row["missing"] == KEYS and len(row["calls"]) == 1


def test_google_gives_no_reason():
    row, sent = conversation(CHAT, [reply(CHAT, [], "OTHER"), answer(CHAT)])
    assert sent[0] == sent[1] and row["answers"] == ALL


def test_a_closed_account(tmp_path, monkeypatch):
    """It would answer nothing in every home that is left."""
    raw = reply(CHAT, [], arms.CLOSED)

    def send(self, request, **kw):
        return httpx.Response(200, json=raw, request=request)

    monkeypatch.setattr(httpx.Client, "send", send)
    (row,) = runner.run([QUESTION], [CHAT], tmp_path, runner._send, 1000, arm="web")
    assert row["failed"] == "HTTP 403" and len(row["calls"]) == 1
    assert study_v2.outcome(row, 0, False) == ("stopped", None)
    assert row["spent"] == 0 and row["calls"][0]["detail"] == arms.CLOSED


@pytest.mark.parametrize(
    "model, reason", [(CHAT, "CONTINUATION"), (GPT, "reasoning_deadline_exceeded")]
)
def test_other_ways_to_break_off(model, reason):
    row, _ = conversation(
        model, [reply(model, [call(model, 1)], reason), answer(model)]
    )
    assert row["calculations"][0]["result"]["calculations_left"] == 8


def test_a_search_that_claude_doesnt_count():
    raw = reply(CLAUDE, search(CLAUDE) + text(CLAUDE, ALL))
    row, _ = conversation(CLAUDE, [raw])
    del raw["usage"]["server_tool_use"]
    assert conversation(CLAUDE, [raw])[0]["spent"] == row["spent"]


def test_a_question_that_is_too_long(tmp_path, monkeypatch):
    body = {"error": {"code": "context_length_exceeded", "message": "x"}}

    def error(self, request, **kw):
        return httpx.Response(400, json=body, request=request)

    monkeypatch.setattr(httpx.Client, "send", error)
    for _ in range(2):
        (row,) = runner.run([QUESTION], [GPT], tmp_path, runner._send, 1000, arm="web")
        assert row["failed"] == "context window" and len(row["calls"]) == 1
        assert row["spent"] == 0 and not row["includes_reserves"]


@pytest.mark.parametrize("code, sent", [("server_error", 2), ("invalid_prompt", 1)])
def test_a_reply_that_says_it_failed(monkeypatch, code, sent):
    """Only a passing failure goes again like HTTP 500."""
    monkeypatch.setattr(v1, "RETRY_BASE_DELAY", 0)
    failed = dict(status="failed", error=dict(code=code, message="x"), output=[])
    failed |= dict(model=GPT, usage=None)
    row = runner.ask(QUESTION, GPT, Mock(side_effect=[failed, answer(GPT)]), "web")
    assert row["answers"] == (ALL if code == "server_error" else {}) and row["done"]
    send = Mock(return_value=failed)
    row = runner.ask(QUESTION, GPT, send, "web")
    assert send.call_count == sent
    assert row.get("failed") == ("failed" if code == "server_error" else None)


def test_what_a_failed_reply_used(monkeypatch):
    monkeypatch.setattr(v1, "RETRY_BASE_DELAY", 0)
    failed = reply(GPT, search(GPT)) | dict(error=dict(code="server_error"))
    send = Mock(side_effect=[failed | {"status": "failed"}, answer(GPT)])
    row = runner.ask(QUESTION, GPT, send, "web")
    first, second = (c["usage"]["total_cost_usd"] for c in row["calls"])
    assert first == pytest.approx(second + 0.010) and second > 0
    assert row["spent"] == pytest.approx(first + second)
    assert not row["includes_reserves"]


@pytest.mark.parametrize("arm", ["none", "web"])
def test_a_price_that_doubled(arm):
    """https://ai.google.dev/gemini-api/docs/pricing: $4 and $20 a million."""
    model, raw = "gemini/gemini-4-carbon", answer(CHAT)
    raw["modelVersion"] = "gemini-4-carbon"
    raw["usageMetadata"] = dict(promptTokenCount=100_000, candidatesTokenCount=50_000)
    if arm == "none":
        usage = dict(prompt_tokens=100_000, completion_tokens=50_000)
        raw = chat(ALL) | dict(usage=usage, model=model)
    row = runner.ask(QUESTION, model, Mock(return_value=raw), arm)
    assert row["spent"] == pytest.approx(0.4 + 1.0)
    if arm == "web":
        tokens = row["settings"]["window"]
        assert row["calls"][0]["reserved"] > tokens * 4 / 1e6 + 200 * 0.014


def test_an_empty_replys_searches_dont_count():
    """Each provider gives the request that goes again the same allowance."""
    first = reply(GPT, [search(GPT, i)[0] for i in range(30)] + [call(GPT, 0)])
    empty = reply(GPT, [search(GPT, i)[0] for i in range(30, 45)])
    _, sent = conversation(GPT, [first, empty, answer(GPT)])
    assert [b["max_tool_calls"] for b in sent] == [50, 20, 20]


def test_opening_a_page_is_free():
    pages = [
        dict(type="web_search_call", id=k, action=dict(type=k))
        for k in ("open_page", "find_in_page")
    ]
    parts = search(GPT) + pages
    row, sent = conversation(GPT, [reply(GPT, parts + [call(GPT, 0)]), answer(GPT)])
    usage = row["calls"][0]["usage"]
    assert usage["searches"] == 3 and usage["search_cost_usd"] == 0.01
    assert sent[1]["max_tool_calls"] == 47


@pytest.mark.parametrize(
    "body",
    [b"<html>", b'{"a": NaN}', b'{"a": "\xff"}', b"[" * 200_000 + b"]" * 200_000],
    ids=["html", "nan", "bytes", "nested"],
)
def test_a_reply_that_nobody_can_read(tmp_path, monkeypatch, body):
    """It may have cost money, so it goes again only when somebody says so."""
    sent = []

    def broken(self, request, **kw):
        sent.append(request)
        return httpx.Response(200, content=body, request=request)

    monkeypatch.setattr(httpx.Client, "send", broken)
    for _ in range(2):
        (row,) = runner.run([QUESTION], [GPT], tmp_path, runner._send, 1000, arm="web")
        assert row["failed"] == "unknown"
    assert len(sent) == 1 and row["includes_reserves"]


def test_half_a_surrogate_pair(monkeypatch):
    seen = []
    replies = [reply(GPT, text(GPT, {"x": {"value": 1}})), answer(GPT)]
    replies[0]["output"][0]["note"] = "\ud83d"

    def send(self, request, **kw):
        seen.append(json.loads(request.content))
        content = json.dumps(replies[len(seen) - 1])
        return httpx.Response(200, content=content, request=request)

    monkeypatch.setattr(httpx.Client, "send", send)
    row = runner.ask(QUESTION, GPT, runner._send, "web")
    assert row["answers"] == ALL
    assert seen[1]["input"][1]["note"] == "\ud83d"


def test_a_missing_key(monkeypatch):
    monkeypatch.delenv(arms.OpenAI.key)
    with pytest.raises(ValueError, match="OPENAI_API_KEY is missing"):
        runner.ask(QUESTION, GPT, runner._send, "web")


def test_infinite_facts():
    broken = dict(call(GPT, 1), arguments='{"a": 1e999}')
    row, _ = conversation(GPT, [reply(GPT, [broken]), answer(GPT)])
    assert row["calculations"][0]["arguments"] == '{"a": 1e999}'
    assert row["calculations"][0]["result"]["calculations_left"] == 8


def test_google_search_without_its_optional_fields():
    parts = [dict(toolCall=dict(toolType="GOOGLE_SEARCH_WEB"))] + text(CHAT, ALL)
    row, _ = conversation(CHAT, [reply(CHAT, parts)])
    assert row["answers"] == ALL
    parts = [dict(toolCall=dict(args=dict(queries=q))) for q in (["a"], ["b", "c"])]
    row, _ = conversation(CHAT, [reply(CHAT, parts + text(CHAT, ALL))])
    assert row["calls"][0]["usage"]["searches"] == 3


def test_google_names_an_earlier_query():
    first = reply(CHAT, search(CHAT) + [call(CHAT, 0)])
    second = answer(CHAT)
    second["candidates"][0]["groundingMetadata"] = {"webSearchQueries": ["q", "new"]}
    row, _ = conversation(CHAT, [first, second])
    assert [c["usage"]["searches"] for c in row["calls"]] == [1, 1]


@pytest.mark.parametrize("arguments", ["{", '{"a": ' + "[" * 100_000])
def test_invalid_json(arguments):
    broken = dict(call(GPT, 1), arguments=arguments)
    row, _ = conversation(GPT, [reply(GPT, [broken], "max_output_tokens"), answer(GPT)])
    assert row["calculations"][0]["result"] == {
        "error": ["The arguments aren't a JSON object."],
        "calculations_left": 8,
    }


def test_google_query_overlap():
    first = reply(CHAT, search(CHAT) + [call(CHAT, 0)])
    first["candidates"][0]["groundingMetadata"] = {"webSearchQueries": ["q", "more"]}
    second = reply(CHAT, search(CHAT) + text(CHAT, ALL))
    row, _ = conversation(CHAT, [first, second])
    assert [c["usage"]["searches"] for c in row["calls"]] == [2, 0]


def test_incomplete_google_call():
    raw = reply(CHAT, [{"functionCall": {}}], "MALFORMED_FUNCTION_CALL")
    row, sent = conversation(CHAT, [raw, answer(CHAT)])
    assert row["calculations"] == [] and sent[0] == sent[1]


def test_arms_share_folder(tmp_path):
    send = Mock(side_effect=[response(ALL), ValueError(), answer(GPT), answer(GPT)])

    def run(arm):
        return runner.run(
            [QUESTION], [GPT], tmp_path, send, 1000, arm=arm, calculator=FN
        )[0]

    assert run("none")["answers"] == ALL
    assert run("web")["failed"] == "ValueError"
    assert run("web")["answers"] == run(ARM)["answers"] == ALL
    assert len(list(tmp_path.glob("*.json"))) == 3


def test_unsaved_reply(tmp_path):
    send = Mock(side_effect=[KeyboardInterrupt, answer(GPT)])

    def run(again=False):
        return runner.run([QUESTION], [GPT], tmp_path, send, 1000, again, arm="web")[0]

    with pytest.raises(KeyboardInterrupt):
        run()
    assert run()["failed"] == "unknown"
    (path,) = tmp_path.iterdir()
    (lost,) = json.loads(path.read_text())["calls"]
    assert lost["error"] == "unknown" and lost["retry"] is False
    assert send.call_count == 1
    row = run(True)
    assert row["done"] and len(row["calls"]) == 2
    paid = runner._charge(row["calls"][1])
    assert row["spent"] == pytest.approx(lost["reserved"] + paid)


@pytest.mark.parametrize("error", ["ConnectError", "ConnectTimeout", "PoolTimeout"])
def test_unsent_requests_go_again(tmp_path, monkeypatch, error):
    monkeypatch.setattr(v1, "RETRY_BASE_DELAY", 0)
    send = Mock(side_effect=[getattr(httpx, error)("x"), answer(GPT)])
    (row,) = runner.run([QUESTION], [GPT], tmp_path, send, 1000, arm="web")
    assert row["answers"] == ALL
    assert row["calls"][0]["error"] == error
    assert not row["includes_reserves"]
    assert row["spent"] == pytest.approx(runner._charge(row["calls"][1]))


@pytest.mark.parametrize(
    "error",
    ["ReadError", "WriteError", "RemoteProtocolError", "ReadTimeout"]
    + ["ConnectionResetError", "BrokenPipeError"],
)
def test_a_lost_reply_may_have_cost_money(tmp_path, error):
    fault = getattr(httpx, error, None) or getattr(builtins, error)
    send = Mock(side_effect=[fault("x"), answer(GPT)])

    def run(again=False):
        return runner.run([QUESTION], [GPT], tmp_path, send, 1000, again, arm="web")[0]

    assert run()["failed"] == run()["failed"] == "unknown"
    assert send.call_count == 1
    row = run(True)
    assert row["answers"] == ALL
    lost, paid = row["calls"]
    assert lost["detail"] == error
    assert row["spent"] == pytest.approx(lost["reserved"] + runner._charge(paid))


def test_restart_keeps_the_count_of_tries(tmp_path, monkeypatch):
    class Stop(BaseException):
        pass

    monkeypatch.setattr(v1, "RETRY_BASE_DELAY", 0)
    monkeypatch.setattr(v1, "MAX_ATTEMPTS", 2)
    busy = httpx.HTTPStatusError(
        "",
        request=httpx.Request("POST", "https://x.test"),
        response=httpx.Response(429),
    )
    send = Mock(side_effect=[busy, busy, busy, answer(GPT)])
    save = runner._save

    def run():
        return runner.run([QUESTION], [GPT], tmp_path, send, 1000, arm="web")[0]

    def interrupt(*a):
        save(*a)
        calls = a[1]["calls"]
        if len(calls) == 3 and "error" in calls[-1]:
            raise Stop

    assert run()["failed"] == "HTTP 429"
    monkeypatch.setattr(runner, "_save", interrupt)
    with pytest.raises(Stop):
        run()
    monkeypatch.setattr(runner, "_save", save)
    row = run()
    assert row["answers"] == ALL
    assert [c["attempt"] for c in row["calls"]] == [1, 2, 1, 2]


def test_a_version_is_named_text():
    with pytest.raises(TypeError):
        arms.Calculator("calculate", "Invented", {}, FN.calculate, 0.02)
    for version in ("", " ", 0.02, None):
        with pytest.raises(ValueError, match="version"):
            conversation(GPT, [], replace(FN, version=version))


@pytest.mark.parametrize("model", MODELS)
def test_a_form_in_another_order(model, tmp_path):
    first = {"a": {"type": "string"}, "b": {"type": "string"}}
    send = Mock(side_effect=[reply(model, [call(model, 1)]), KeyboardInterrupt])

    def run(properties):
        fn = replace(FN, schema=dict(type="object", properties=properties))
        return runner.run(
            [QUESTION], [model], tmp_path, send, 1000, arm=ARM, calculator=fn
        )

    with pytest.raises(KeyboardInterrupt):
        run(first)
    with pytest.raises(ValueError, match="requests differ"):
        run(dict(reversed(first.items())))
    assert send.call_count == 2


@pytest.mark.parametrize(
    "code, finish",
    [("invalid_prompt", "refusal"), ("context_length_exceeded", arms.FULL)],
)
def test_terminal_failure(code, finish):
    partial = {k: ALL[k] for k in KEYS[1:]}
    failed = dict(reply(GPT, []), status="failed", error=dict(code=code))
    row, _ = conversation(GPT, [reply(GPT, text(GPT, partial)), failed])
    assert row["answers"] == partial
    assert row["calls"][-1]["finish"] == finish
    assert row.get("failed") == (arms.FULL if finish == arms.FULL else None)
