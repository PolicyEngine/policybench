import json
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from policybench import study_v2 as study
from tests.test_arms_v2 import FN, GPT, MODELS, QUESTION, answer, arms, reply, v1


def make(path, n):
    entry = study.runner.to_entry(*QUESTION)
    path.write_text(json.dumps([dict(entry, id=f"{path.name}{i}") for i in range(n)]))
    return path


@pytest.fixture
def answers(tmp_path):
    path = tmp_path / "answers"
    names = {}
    for model in MODELS:
        raw = answer(model)
        names[model] = [raw.get("model") or raw["modelVersion"]]
    path.write_text(json.dumps(names))
    return path


def test_plan(tmp_path, answers):
    homes = make(tmp_path / "homes", 27)
    a, b, c = [tmp_path / k for k in "abc"]
    for path, seed in [(a, 1), (b, 1), (c, 2)]:
        study.plan(homes, MODELS, seed, path, answers)
    assert a.read_bytes() == b.read_bytes() != c.read_bytes()
    with pytest.raises(FileExistsError):
        study.plan(homes, MODELS, 2, a, answers)
    rows = json.loads(a.read_text())["homes"]
    for model in MODELS:
        for i in range(0, len(rows), 10):
            block = rows[i : i + 10]
            web = sum(r["first"][model] == "web" for r in block)
            assert abs(2 * web - len(block)) <= 1


@pytest.fixture
def args(tmp_path, monkeypatch, answers):
    homes = make(tmp_path / "homes", 2)
    schedule = tmp_path / "schedule"
    study.plan(homes, MODELS, 1, schedule, answers)
    clock = [0]

    def sleep(seconds):
        clock[0] += seconds

    monkeypatch.setattr(v1, "MAX_ATTEMPTS", 1)
    timer = SimpleNamespace(monotonic=lambda: 1, time=lambda: clock[0], sleep=sleep)
    monkeypatch.setattr(arms, "time", timer)
    return dict(
        schedule=schedule,
        homes=homes,
        model=GPT,
        out=tmp_path,
        limit=100000,
        probe=make(tmp_path / "probe", 1),
        calculator=FN,
        now=lambda: clock[0],
        sleep=sleep,
    )


def log(args):
    return study.events(args["out"] / args["model"] / "events.jsonl")[1:]


@pytest.mark.parametrize("model", MODELS)
def test_pairs(args, model):
    args["model"] = model
    send = Mock(return_value=answer(model))
    study.run(**args, send=send)
    rows = json.loads(args["schedule"].read_text())["homes"]
    assert send.call_count == 4
    for i, row in enumerate(rows):
        a, b = log(args)[2 * i : 2 * i + 2]
        assert a["home"] == b["home"] == row["id"]
        assert a["state"] == b["state"] == "done"
        assert a["arm"] == row["first"][model] != b["arm"]


def test_restart(args, monkeypatch):
    def execute():
        send = Mock(side_effect=[ConnectionError, TimeoutError] + [answer(GPT)] * 4)
        for _ in range(10):
            try:
                study.run(**args, send=send)
                break
            except InterruptedError:
                continue
        assert send.call_count == 6
        assert len(log(args)) == 6
        folder = args["out"] / GPT / "records"
        return {p.name: json.loads(p.read_text()) for p in folder.iterdir()}

    expected = execute()
    append = study.append

    def stop(path, event):
        append(path, event)
        raise InterruptedError

    args["sleep"](-3600)
    args["out"] /= "restart"
    monkeypatch.setattr(study, "append", stop)
    assert execute() == expected


def test_pause(args):
    send = Mock(side_effect=[ConnectionError] * 5 + [answer(GPT)] * 5)
    study.run(**args, send=send)
    events = log(args)
    assert [e["time"] for e in events if e["probe"]] == [900, 1800, 2700]
    assert [e["time"] for e in events[6:]] == [2700, 3600, 3600, 3600]
    assert all(e["state"] == "done" for e in events[5:])
    args["limit"] = sum(e["spent"] for e in events[-4:])
    with pytest.raises(ValueError, match="limit"):
        study.run(**args, send=send)


def test_day(args):
    with pytest.raises(ValueError, match="24 hours"):
        study.run(**args, send=Mock(side_effect=ConnectionError))
    assert args["now"]() == 86400


def test_provider(args):
    send = Mock(side_effect=[ConnectionError, answer(GPT)] + [ConnectionError] * 3)
    study.run(**args, send=send, stop_after=1)
    assert [e["time"] for e in log(args)] == [0, 0, 3600, 7200, 10800]
    assert log(args)[-1]["reason"] == "provider"


def test_timeout_refusal_and_failure(args):
    send = Mock(
        side_effect=[
            TimeoutError,
            TimeoutError,
            reply(GPT, [], "content_filter"),
            reply(GPT, [], "failed"),
            answer(GPT),
        ]
    )
    study.run(**args, send=send)
    assert [e["state"] for e in log(args)] == [
        "again",
        "failed",
        "done",
        "failed",
        "done",
    ]
    assert [e["reason"] for e in log(args)][1:4] == ["time", None, "failed"]
    assert args["now"]() == 0


@pytest.mark.parametrize("error", ["HTTP 403", "answered by", "Dollar limit"])
def test_stop(args, error):
    if error == "HTTP 403":
        request = httpx.Request("POST", "https://example.org")
        response = httpx.Response(403, request=request)
        failure = httpx.HTTPStatusError("", request=request, response=response)
        send = Mock(side_effect=failure)
    else:
        send = Mock(return_value=dict(answer(GPT), model="other"))
        if error == "Dollar limit":
            args["limit"] = 0
    with pytest.raises(ValueError, match=error):
        study.run(**args, send=send)
    assert not log(args)


def test_resume_checks_and_status(args, capsys):
    send = Mock(return_value=answer(GPT))
    study.run(**args, send=send, stop_after=1)
    for change in [
        dict(calculator=replace(FN, version="2")),
        dict(model="unknown"),
        dict(limit=0),
    ]:
        with pytest.raises(ValueError):
            study.run(**(args | change), send=send)
    args["schedule"].write_text(args["schedule"].read_text() + "\n")
    with pytest.raises(ValueError, match="schedule"):
        study.run(**args, send=send)
    assert send.call_count == 2
    for path in (args["out"] / GPT / "records").iterdir():
        calls = json.loads(path.read_text())["calls"]
        path.write_text(json.dumps(dict(arm="web", calls=[dict(reserved=12)])))
        assert calls
    study.status(args["schedule"], args["out"])
    assert f"{GPT} web 2 1 {{}} 0 24 24" in capsys.readouterr().out


def test_stop_before_logging_interruption(args, monkeypatch):
    append = study.append

    def stop(path, event):
        if event.get("state") == "waiting":
            raise InterruptedError
        append(path, event)

    send = Mock(side_effect=[ConnectionError, answer(GPT), answer(GPT)])
    with monkeypatch.context() as patch:
        patch.setattr(study, "append", stop)
        with pytest.raises(InterruptedError):
            study.run(**args, send=send, stop_after=1)
    study.run(**args, send=send, stop_after=1)
    assert send.call_count == 3
    assert [event["time"] for event in log(args)] == [0, 0, 3600]


def test_due_before_new(args):
    def send(**body):
        if not log(args):
            raise ConnectionError
        if len(log(args)) == 1:
            args["sleep"](3700)
        return answer(GPT)

    study.run(**args, send=send)
    first, second, third = log(args)[:3]
    assert first["home"] == second["home"] == third["home"]
    assert first["arm"] == third["arm"]


def test_separated_timeouts(args):
    send = Mock(side_effect=[TimeoutError, ConnectionError, answer(GPT), TimeoutError])
    study.run(**args, send=send, stop_after=1)
    assert log(args)[-1]["reason"] == "time"
    assert send.call_count == 4


@pytest.mark.parametrize("names", [{}, {GPT: []}, {GPT: [GPT], "extra": ["x"]}])
def test_invalid_answers(tmp_path, answers, names):
    answers.write_text(json.dumps(names))
    with pytest.raises(ValueError, match="answers"):
        study.plan(make(tmp_path / "homes", 1), [GPT], 1, tmp_path / "plan", answers)


@pytest.mark.parametrize("name", [None, GPT + "-latest", GPT.upper()])
def test_frozen_names(args, name):
    schedule = json.loads(args["schedule"].read_text())
    assert schedule["answers"][GPT] == [GPT]
    first = schedule["homes"][0]
    send = Mock(side_effect=[dict(reply(GPT, [], None), model=name), answer(GPT)])
    for _ in range(2):
        with pytest.raises(ValueError) as exc:
            study.run(**args, send=send)
        for value in (GPT, first["id"], first["first"][GPT], str(name)):
            assert value in str(exc.value)
        assert not log(args)
    assert send.call_count == 2


def test_probe_name(args):
    wrong = dict(answer(GPT), model=GPT + "-latest")
    send = Mock(side_effect=[ConnectionError] * 3 + [wrong])
    with pytest.raises(ValueError, match="probe0"):
        study.run(**args, send=send)
    assert len(log(args)) == 3


def test_failed_conversations_pause(args):
    send = Mock(side_effect=[TimeoutError] * 6 + [answer(GPT)] * 2)
    study.run(**args, send=send)
    events = log(args)
    assert [e["reason"] for e in events[1:6:2]] == ["time"] * 3
    assert events[6]["probe"] and events[6]["time"] == 900


def test_provider_failure_pause(args):
    study.run(**args, send=Mock(), stop_after=0)
    path = args["out"] / GPT / "events.jsonl"
    home = json.loads(args["schedule"].read_text())["homes"][0]["id"]
    for arm in study.ARMS:
        event = dict(home=home, arm=arm, state="failed", spent=0, time=0)
        study.append(path, dict(event, reason="provider"))
    study.run(**args, send=Mock(side_effect=[ConnectionError] + [answer(GPT)] * 3))
    assert log(args)[3]["probe"]
