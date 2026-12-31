import csv
import json
import sys

import pytest

from policybench import counts_v2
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
    assert not c["closing"] and not c["reserves"]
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
    assert c["closing"] and c["reserves"] and c["calculation_seconds"] == 3
    assert c["calculations_limit"] and c["calls_limit"] and c["replies_limit"]
    assert c["errors"] == c["beyond"] == c["calculations"] == 1
    assert c["time"] == c["rate"] == c["server"] == c["connection"] == c["other"] == 1
    (tmp_path / "v2-web-test.json").write_text(json.dumps(row))
    out = tmp_path / "counts.csv"
    monkeypatch.setattr(sys, "argv", ["counts", str(tmp_path), "--out", str(out)])
    counts_v2.main()
    with out.open() as stream:
        (saved,) = csv.DictReader(stream)
    assert saved["mark"] == "none" and saved["requests"] == "6"


def test_kinds_of_unknown_outcomes():
    kinds = {
        None: "time",
        "ReadTimeout": "time",
        "TimeoutError": "time",
        "ReadError": "connection",
        "RemoteProtocolError": "connection",
        "JSONDecodeError": "other",
    }
    for detail, kind in kinds.items():
        assert counts_v2.kind(dict(error="unknown", detail=detail)) == kind
    assert counts_v2.kind(dict(error="ConnectTimeout")) == "connection"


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
