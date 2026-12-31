import csv
import json
import sys

import pytest

from policybench import arms_v2, counts_v2, study_v2
from tests.test_arms_v2 import (
    CHAT,
    CLAUDE,
    GPT,
    MODELS,
    answer,
    arms,
    call,
    conversation,
    reply,
    search,
    text,
)


@pytest.mark.parametrize("model", MODELS)
def test_transcript(model):
    first = reply(model, search(model) + [call(model, 1)])
    row, _ = conversation(model, [first, reply(model, text(model, {})), answer(model)])
    for field in ("answers", "missing", "unexplained"):
        del row[field]
    c = counts_v2.counts(row)
    assert c["requests"] == c["replies"] == 3
    assert c["calculations"] == c["calls"] == c["repairs"] == c["searches"] == 1
    assert not c["closing"] and not c["held"] and not c["refused_searches"]
    assert c["tool_tokens"] == (1500 if model == CHAT else 0)
    assert c["input_tokens"] == 300 and c["cached_tokens"] == 60
    assert c["output_tokens"] == 30
    assert c["reasoning_tokens"] == (9 if model == CHAT else None)
    assert c["searches_limit"] is (None if model == CHAT else False)
    assert c["dollars"] == pytest.approx(row["spent"])


def test_errors_and_limits(tmp_path, monkeypatch):
    row, _ = conversation(GPT, [answer(GPT)])
    limits = row["settings"]
    limits.update(calculations=1, calls=3, requests=1)
    for result in [{}, dict(error=["bad"]), dict(error=[arms.EXHAUSTED])]:
        row["calculations"].append(dict(result=result, seconds=1))
    for error in ["unknown", "HTTP 429", "HTTP 502", "ConnectError", "HTTP 400"]:
        req = dict(input=[dict(role="user", content=limits["close"])])
        row["calls"].append(dict(request=req, error=error, reserved=2, seconds=0))
    del row["calls"][0]["usage"]["prompt_tokens"]
    c = counts_v2.counts(row)
    assert c["input_tokens"] is None
    assert c["closing"] and c["calculation_seconds"] == 3
    assert c["dollars"] == row["calls"][0]["usage"]["total_cost_usd"]
    assert c["held"] == 10
    assert c["calculations_limit"] and not c["calls_limit"] and c["replies_limit"]
    limits["calls"] = c["calls"]
    assert c["calls"] == 2 and counts_v2.counts(row)["calls_limit"]
    assert c["errors"] == c["beyond"] == c["calculations"] == 1
    assert all(c[k] == 1 for k in ("stopped", "rate", "server", "connection", "other"))
    (tmp_path / "v2-web-test.json").write_text(json.dumps(row))
    out = tmp_path / "counts.csv"
    monkeypatch.setattr(sys, "argv", ["counts", str(tmp_path), "--out", str(out)])
    counts_v2.main()
    with out.open() as stream:
        (saved,) = csv.DictReader(stream)
    assert saved["mark"] == "unknown" and saved["requests"] == "6"
    assert not saved["state"]


def test_causes():
    causes = {
        None: "stopped",
        "ReadTimeout": "time",
        "TimeoutError": "time",
        "ReadError": "connection",
        "RemoteProtocolError": "connection",
        "ConnectionResetError": "connection",
        "DecodingError": "unreadable",
        "Timeout: HTTP 504": "time",
    }
    for detail, cause in causes.items():
        assert study_v2.cause(dict(error="unknown", detail=detail)) == cause
    for error, cause in {
        "ConnectTimeout": "connection",
        "ConnectionRefusedError": "connection",
        "HTTP 409": "server",
        "HTTP 529": "server",
        "HTTP 429": "rate",
        "HTTP 400": "other",
        arms.FULL: "window",
    }.items():
        assert study_v2.cause(dict(error=error)) == cause
    for code, cause in (("server_error", "server"), ("rate_limit_exceeded", "rate")):
        assert study_v2.cause(dict(error="failed", detail=dict(code=code))) == cause
    assert study_v2.cause(dict(finish="unreadable reply")) == "unreadable"
    assert study_v2.cause(dict(finish="completed")) is None
    assert set(causes.values()) < set(counts_v2.CAUSES)


def test_a_conversation_without_a_reply():
    row, _ = conversation(GPT, [answer(GPT)])
    row["calls"] = [dict(row["calls"][0], error="unknown", detail="ReadTimeout")]
    del row["calls"][0]["raw"], row["calls"][0]["usage"]
    c = counts_v2.counts(row)
    assert c["time"] == 1 and c["dollars"] == 0 < c["held"]
    unknown = "searches input_tokens output_tokens cached_tokens refused_searches"
    unknown += " search_limit_errors search_service_errors search_errors"
    assert {c[name] for name in unknown.split()} == {None}


def test_claude_reports():
    paused = reply(CLAUDE, search(CLAUDE), "pause_turn")
    row, _ = conversation(CLAUDE, [paused, answer(CLAUDE)])
    first = row["calls"][0]["raw"]
    for one in row["calls"]:
        one["raw"]["usage"]["output_tokens_details"] = dict(thinking_tokens=7)
    assert counts_v2.counts(row)["reasoning_tokens"] == 14
    error = dict(type="web_search_tool_result_error", error_code="max_uses_exceeded")
    failed = dict(type="web_search_tool_result", tool_use_id="s1", content=error)
    first["content"].append(failed)
    row["settings"]["searches"] = 2
    c = counts_v2.counts(row)
    assert c["refused_searches"] == c["searches"] == 1 and c["searches_limit"]
    first["usage"]["server_tool_use"] = dict(web_fetch_requests=0)
    assert counts_v2.counts(row)["searches"] is None
    del first["usage"]["server_tool_use"]
    assert counts_v2.counts(row)["searches"] is None


def test_claudes_limit_holds_for_a_turn():
    """An empty reply is left out, and the same request may search again."""
    row, _ = conversation(CLAUDE, [reply(CLAUDE, []), answer(CLAUDE)])
    for request, n in zip(row["calls"], (30, 20)):
        request["usage"]["searches"] = n
    assert counts_v2.counts(row)["searches_limit"] is False


@pytest.mark.parametrize("model", [GPT, CLAUDE])
def test_searches_of_an_empty_reply_dont_count(model):
    replies = [reply(model, [call(model, 1)]), reply(model, []), answer(model)]
    row, _ = conversation(model, replies)
    for last, reached in ((10, False), (20, True)):
        for request, n in zip(row["calls"], (30, 15, last)):
            request["usage"]["searches"] = n
        assert counts_v2.counts(row)["searches_limit"] is reached


def test_a_request_that_is_lost_after_an_empty_reply():
    """The same request went out again, although no reply came."""
    row, _ = conversation(GPT, [reply(GPT, []), answer(GPT)])
    empty, last = row["calls"]
    empty["usage"]["searches"] = 50
    lost = dict(request=last["request"], error="unknown", detail="ReadTimeout")
    row["calls"] = [empty, dict(lost, reserved=1)]
    assert counts_v2.counts(row)["searches_limit"] is False


def test_state(tmp_path, monkeypatch):
    row, _ = conversation(GPT, [answer(GPT)])
    folder = tmp_path / GPT / "records"
    folder.mkdir(parents=True)
    (folder / "v2-web-test.json").write_text(json.dumps(row))
    out = tmp_path / "counts.csv"
    monkeypatch.setattr(sys, "argv", ["counts", str(tmp_path), "--out", str(out)])
    log = folder.parent / "events.jsonl"
    study_v2.append(log, {})
    event = dict(home=row["home"], arm=row["arm"], reason=None, probe=False)
    for state in (None, "waiting", "done"):
        if state:
            study_v2.append(log, dict(event, state=state))
        counts_v2.main()
        with out.open() as stream:
            (saved,) = csv.DictReader(stream)
        assert saved["state"] == (state or "")


@pytest.mark.parametrize("model", MODELS)
def test_repair_rounds(model):
    row, _ = conversation(model, [reply(model, []), answer(model)])
    assert counts_v2.counts(row)["repairs"] == 1
    row, _ = conversation(model, [reply(model, text(model, {})), answer(model)])
    calls = row["calls"]
    error = dict(request=calls[-1]["request"], error="HTTP 429", reserved=1)
    calls.insert(1, error)
    assert counts_v2.counts(row)["repairs"] == 1
    calls.pop()
    row.update(done=False, failed="provider")
    assert counts_v2.counts(row)["repairs"] == 1
    row["failed"] = None
    assert counts_v2.counts(row)["repairs"] == 0


@pytest.mark.parametrize("model", [GPT, CLAUDE])
def test_search_scope(model):
    row, _ = conversation(model, [reply(model, [call(model, 1)]), answer(model)])
    for last, reached in ((24, False), (25, True), (None, None)):
        for request, n in zip(row["calls"], (25, last)):
            request["usage"]["searches"] = n
        assert counts_v2.counts(row)["searches_limit"] is reached


@pytest.mark.parametrize("order", ["", "first", "second"])
def test_pair_export(tmp_path, monkeypatch, order):
    row, _ = conversation(GPT, [reply(GPT, []), answer(GPT)])
    row["calls"][0]["started"] = 10
    row["calls"][1].update(started=18, seconds=0.5)
    (tmp_path / "v2-web-test.json").write_text(json.dumps(row))
    out = tmp_path / "counts.csv"
    argv = ["counts", str(tmp_path), "--out", str(out)]
    if order:
        schedule = tmp_path / "schedule"
        first = row["arm"] if order == "first" else "web"
        home = dict(id=row["home"], first={GPT: first})
        schedule.write_text(json.dumps(dict(homes=[home])))
        argv.extend(["--schedule", str(schedule)])
    monkeypatch.setattr(sys, "argv", argv)
    counts_v2.main()
    with out.open() as stream:
        (saved,) = csv.DictReader(stream)
    assert saved["started"] == "10" and saved["ended"] == "18.5"
    assert saved["order"] == order


def test_failed_usage():
    failed = reply(GPT, [dict(search(GPT)[0], status="failed")])
    failed.update(status="failed", error=dict(code="server_error"))
    row, _ = conversation(GPT, [failed, answer(GPT)])
    for c in row["calls"]:
        c["raw"]["usage"]["output_tokens_details"] = dict(reasoning_tokens=3)
    row["settings"].update(searches=1, requests=2)
    c = counts_v2.counts(row)
    assert c["failed_replies"] == c["replies"] == 1
    assert c["searches"] == c["refused_searches"] == 1
    assert c["search_errors"] == "failed:1"
    assert not c["searches_limit"] and not c["replies_limit"]
    assert c["input_tokens"] == 200 and c["output_tokens"] == 20
    assert c["cached_tokens"] == 40 and c["reasoning_tokens"] == 6


@pytest.mark.parametrize("model", MODELS)
def test_whether_it_searched(model):
    """A lost request may have searched. One search that shows is enough."""

    def found(*replies, **lost):
        row, _ = conversation(model, list(replies))
        request = row["calls"][0]["request"]
        row["calls"] += [dict(request=request, reserved=1, **lost)] if lost else []
        return counts_v2.counts(row)["searched"]

    assert found(answer(model)) == "no"
    assert found(answer(model), error="HTTP 429") == "no"
    assert found(answer(model), error="unknown") == "unknown"
    looked = reply(model, search(model) + text(model, {}))
    assert found(looked, answer(model)) == "yes"
    assert found(looked, answer(model), error="unknown") == "yes"


def test_whether_it_searched_by_the_count_alone():
    row, _ = conversation(CLAUDE, [answer(CLAUDE)])
    row["calls"][0]["raw"]["usage"]["server_tool_use"] = dict(web_search_requests=1)
    assert counts_v2.counts(row)["searched"] == "yes"
    row["calls"][0]["raw"]["content"] = 123
    assert counts_v2.counts(row)["searched"] == "unknown"
    row["calls"] = []
    assert counts_v2.counts(row)["searched"] == "unknown"


def test_idle_time():
    row, _ = conversation(GPT, [reply(GPT, [call(GPT, 1)]), answer(GPT)])
    first, last = row["calls"]
    first.update(started=100, seconds=10)
    row["calculations"][0]["seconds"] = 5
    last.update(started=4000, seconds=20)
    assert counts_v2.counts(row)["idle_seconds"] == 4020 - 100 - 35
    del last["seconds"]
    assert counts_v2.counts(row)["idle_seconds"] is None


def test_search_error_codes():
    row, _ = conversation(CLAUDE, [answer(CLAUDE)])
    for code in ("max_uses_exceeded", "too_many_requests", "unavailable", "other"):
        error = dict(type="web_search_tool_result_error", error_code=code)
        block = dict(type="web_search_tool_result", tool_use_id="s", content=error)
        row["calls"][0]["raw"]["content"].append(block)
    c = counts_v2.counts(row)
    assert c["refused_searches"] == 4
    assert c["search_limit_errors"] == 1 and c["search_service_errors"] == 2
    named = "max_uses_exceeded:1 other:1 too_many_requests:1 unavailable:1"
    assert c["search_errors"] == named


@pytest.mark.parametrize("model", MODELS)
def test_odd_fields(model):
    row, _ = conversation(model, [answer(model)])
    raw = row["calls"][0]["raw"]
    raw["usageMetadata" if model == CHAT else "usage"] = "bad"
    c = counts_v2.counts(row)
    assert c["cached_tokens"] is None and c["input_tokens"] == 100
    assert c["replies"] == 1 and c["dollars"] == row["spent"]
    if model == GPT:
        raw["output"] = 123
        c = counts_v2.counts(row)
        assert c["refused_searches"] is None and c["repairs"] is None
        row["calls"][0]["usage"] = "bad"
        assert counts_v2.counts(row)["input_tokens"] is None


def test_unknown_counts():
    parts = search(CHAT)
    parts[0]["toolCall"]["args"] = {}
    row, _ = conversation(CHAT, [reply(CHAT, parts), answer(CHAT)])
    assert counts_v2.counts(row)["searches"] is None
    row["calls"] = []
    assert counts_v2.counts(row)["tool_tokens"] is None


@pytest.mark.parametrize(
    "named, listed, found",
    [("q-", "q", None), ("q-", "a", 2), ("--", "a", None), ("--", "ab", 2)],
)
def test_searches_that_name_nothing(named, listed, found):
    """Google's list can say what a search without a query looked for."""
    parts = [search(CHAT, i)[0] for i in range(2)]
    for part, query in zip(parts, named):
        part["toolCall"]["args"] = {} if query == "-" else dict(queries=[query])
    raw = reply(CHAT, parts)
    raw["candidates"][0]["groundingMetadata"] = dict(webSearchQueries=list(listed))
    row, _ = conversation(CHAT, [raw, answer(CHAT)])
    assert counts_v2.counts(row)["searches"] == found


def test_what_google_leaves_out():
    row, _ = conversation(CHAT, [answer(CHAT)])
    usage = row["calls"][0]["raw"]["usageMetadata"]
    names = dict(
        cached_tokens="cachedContentTokenCount",
        reasoning_tokens="thoughtsTokenCount",
        tool_tokens="toolUsePromptTokenCount",
    )
    for name in names.values():
        usage.pop(name, None)
    c = counts_v2.counts(row)
    assert [c[name] for name in names] == [0, 0, 0]
    del usage["candidatesTokenCount"]
    assert arms_v2.Google.tokens(row["calls"][0]["raw"]) == (100, 0, 0, 0)
    del row["calls"][0]["raw"]["usageMetadata"]
    c = counts_v2.counts(row)
    assert [c[name] for name in names] == [None, None, None]


@pytest.mark.parametrize("complete", [True, False])
def test_full_windows(complete):
    parts = answer(CLAUDE)["content"] if complete else []
    last = reply(CLAUDE, parts, "model_context_window_exceeded")
    row, _ = conversation(CLAUDE, [last])
    assert counts_v2.counts(row)["windows"] == 1


def test_endings():
    replies = [reply(CHAT, [], "NEW"), reply(CHAT, [], "NEW"), answer(CHAT)]
    row, _ = conversation(CHAT, replies)
    assert counts_v2.counts(row)["endings"] == "NEW:2 STOP:1"


def test_export_with_approval_and_odd_reply(tmp_path, monkeypatch):
    row, _ = conversation(GPT, [answer(GPT)])
    folder = tmp_path / "records"
    folder.mkdir()
    log = tmp_path / "events.jsonl"
    study_v2.append(log, {})
    study_v2.append(log, dict(approval=dict(name="new")))
    event = dict(home=row["home"], arm=row["arm"], probe=False)
    study_v2.append(log, dict(event, state="done", reason=None))
    (folder / "v2-web-b.json").write_text(json.dumps(row))
    row["calls"][0]["raw"]["output"] = 123
    (folder / "v2-web-a.json").write_text(json.dumps(row))
    out = tmp_path / "counts.csv"
    monkeypatch.setattr(sys, "argv", ["counts", str(tmp_path), "--out", str(out)])
    counts_v2.main()
    with out.open() as stream:
        odd, good = csv.DictReader(stream)
    assert odd["state"] == good["state"] == "done"
    assert odd["refused_searches"] == "" and good["refused_searches"] == "0"
    assert odd["input_tokens"] == good["input_tokens"] == "100"
