import csv
import json
import sys

import pytest

from policybench import counts_v2
from tests.test_arms_v2 import (
    CHAT,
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
