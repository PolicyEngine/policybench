import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from policybench import study_v2 as study
from tests.test_arms_v2 import (
    CLAUDE,
    FN,
    GPT,
    MODELS,
    QUESTION,
    answer,
    arms,
    reply,
    v1,
)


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
        send = Mock(
            side_effect=[ConnectionRefusedError, TimeoutError] + [answer(GPT)] * 4
        )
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
    send = Mock(side_effect=[ConnectionRefusedError] * 5 + [answer(GPT)] * 5)
    study.run(**args, send=send)
    events = log(args)
    assert [e["time"] for e in events if e["probe"]] == [900, 1800, 2700]
    assert [e["time"] for e in events[6:]] == [2700, 3600, 3600, 3600]
    assert all(e["state"] == "done" for e in events[5:])
    args["limit"] = sum(e["spent"] for e in events[-4:])
    with pytest.raises(ValueError, match="limit"):
        study.run(**args, send=send)


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("code", [400, 401, 403])
def test_a_new_start_sends_again(args, model, code):
    """Once somebody has repaired the account. Until then only a made-up home goes."""
    args["model"] = model
    send = Mock(side_effect=[http(code)] * 5 + [answer(model)] * 3)
    for _ in range(5):
        with pytest.raises(ValueError, match=f"start again: HTTP {code}"):
            study.run(**args, send=send, stop_after=1)
    study.run(**args, send=send, stop_after=1)
    events = log(args)
    assert [e["state"] for e in events] == ["stopped"] * 5 + ["done"] * 3
    assert [e["probe"] for e in events] == [False] + [True] * 5 + [False] * 2
    # A refused test bought nothing, however often somebody starts.
    assert not any(e["spent"] for e in events[1:5])
    assert args["now"]() == 0


@pytest.mark.parametrize("code", [400, 413])
def test_a_request_that_a_company_refuses_twice(args, code):
    good = answer(GPT)
    send = Mock(side_effect=[http(code), good, http(code), good])
    with pytest.raises(ValueError, match=f"HTTP {code}"):
        study.run(**args, send=send, stop_after=1)
    study.run(**args, send=send, stop_after=1)
    assert [(e["state"], e["reason"]) for e in log(args)] == [
        ("stopped", None),
        ("done", None),
        ("failed", "request"),
        ("done", None),
    ]
    assert send.call_count == 4


def test_an_account_that_goes_out_twice(args):
    """A refusal that doesn't come right after a good test can be the account again."""
    good = answer(GPT)
    replies = [http(401), good, http(503), good, http(401), good, good]
    send = Mock(side_effect=replies)
    for _ in range(2):
        with pytest.raises(ValueError, match="HTTP 401"):
            study.run(**args, send=send, stop_after=1)
    study.run(**args, send=send, stop_after=1)
    states = "stopped done waiting done stopped done done".split()
    assert [e["state"] for e in log(args)] == states
    assert send.call_count == len(replies)


def test_an_outage_between_the_test_and_the_refusal(args, monkeypatch):
    """With two attempts, half an hour can pass between them."""
    monkeypatch.setattr(v1, "MAX_ATTEMPTS", 2)
    good = answer(GPT)
    send = Mock(side_effect=[http(401), good, http(503), http(401), good, good, good])
    for _ in range(2):
        with pytest.raises(ValueError, match="HTTP 401"):
            study.run(**args, send=send, stop_after=1)
    study.run(**args, send=send, stop_after=1)
    states = "stopped done stopped done done done".split()
    assert [e["state"] for e in log(args)] == states


def test_a_good_test_an_hour_ago(args):
    """The driver sleeps until a conversation is due. The account can fail again."""
    good, down = answer(GPT), http(503)
    replies = [good, http(401), good, down, down, down, good, http(401)]
    send = Mock(side_effect=replies)
    for _ in range(2):
        with pytest.raises(ValueError, match="HTTP 401"):
            study.run(**args, send=send)
    states = "done stopped done waiting waiting waiting done stopped".split()
    assert [e["state"] for e in log(args)] == states
    assert send.call_count == len(replies)


def test_a_good_test_of_an_earlier_start(args, monkeypatch):
    """It was saved, and the program ended before it was logged."""
    send = Mock(side_effect=[http(401), answer(GPT), http(401)])
    with pytest.raises(ValueError, match="HTTP 401"):
        study.run(**args, send=send, stop_after=1)
    with monkeypatch.context() as patch:
        patch.setattr(study, "append", Mock(side_effect=InterruptedError))
        with pytest.raises(InterruptedError):
            study.run(**args, send=send, stop_after=1)
    args["sleep"](7200)
    with pytest.raises(ValueError, match="HTTP 401"):
        study.run(**args, send=send, stop_after=1)
    assert [e["state"] for e in log(args)] == ["stopped", "done", "stopped"]
    assert send.call_count == 3


def test_a_question_that_is_too_long(args):
    error = http(400)
    error.response._content = b"prompt is too long: 9 tokens"
    study.run(**args, send=Mock(side_effect=[error, answer(GPT)]), stop_after=1)
    assert [e["reason"] for e in log(args)] == [arms.FULL, None]


@pytest.mark.parametrize("model", MODELS)
def test_an_unreadable_reply_has_a_name(args, model):
    args["model"] = model
    bad = answer(model)
    broken = {GPT: dict(output=[{}]), CLAUDE: dict(content=[{}])}
    bad |= broken.get(model, dict(candidates=[dict(content=[1])]))
    study.run(**args, send=Mock(side_effect=[bad, answer(model)]), stop_after=1)
    assert [e["reason"] for e in log(args)] == ["unreadable reply", None]


def test_a_lost_answer_after_an_empty_one(args):
    """The same words go out again after an empty reply, but it's a new request."""
    empty = reply(GPT, [])
    send = Mock(side_effect=[TimeoutError, empty, TimeoutError] + [answer(GPT)] * 2)
    study.run(**args, send=send, stop_after=1)
    assert [e["state"] for e in log(args)] == ["again", "again", "done", "done"]


def test_a_finished_save_is_taken_over_first(args, monkeypatch):
    """Two refused requests wait an hour, also if the last save was cut short."""
    monkeypatch.setattr(v1, "MAX_ATTEMPTS", 2)
    replace_file = Path.replace
    refused = [http(429)] * 2
    send = Mock(side_effect=refused + [answer(GPT)] * 2)

    def stop(path, target):
        if send.call_count == 2 and "failed" in json.loads(path.read_text()):
            raise InterruptedError
        return replace_file(path, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", stop)
        with pytest.raises(InterruptedError):
            study.run(**args, send=send, stop_after=1)
    study.run(**args, send=send, stop_after=1)
    first, second, third = log(args)
    assert first["state"] == "waiting" and first["calls"] == 2
    assert third["time"] - first["time"] >= 3600 and second["arm"] != third["arm"]


def test_nothing_left_to_do(args):
    study.run(**args, send=Mock(side_effect=[answer(GPT)] + [TimeoutError] * 6))
    events = log(args)
    assert [e["state"] for e in events] == ["done"] + ["again", "failed"] * 3
    assert not any(e["probe"] for e in events)


def test_a_test_reply_needs_an_answer(args):
    refusal = reply(GPT, [], "content_filter")
    send = Mock(
        side_effect=[ConnectionRefusedError] * 3 + [refusal] + [answer(GPT)] * 5
    )
    study.run(**args, send=send)
    tests = [e for e in log(args) if e["probe"]]
    assert [e["reason"] for e in tests] == ["no answer", None]
    assert {e["arm"] for e in tests} == {"web+calculator"}


@pytest.mark.parametrize("code, limit", [(429, 50), (500, 110)])
def test_tests_in_an_outage_cost_nothing(args, code, limit):
    args["limit"] = limit
    with pytest.raises(ValueError, match="24 hours"):
        study.run(**args, send=Mock(side_effect=http(code)))
    tests = [e for e in log(args) if e["probe"]]
    assert len(tests) > 90 and not sum(e["spent"] for e in tests)


def test_two_programs(args):
    def send(**body):
        with pytest.raises(ValueError, match="Another program"):
            study.run(**args, send=Mock())
        return answer(GPT)

    study.run(**args, send=send, stop_after=1)
    assert len(log(args)) == 2


def test_a_name_that_only_the_frozen_list_has(args):
    schedule = json.loads(args["schedule"].read_text())
    schedule["answers"][GPT] = ["other"]
    args["schedule"].write_text(json.dumps(schedule))
    study.run(**args, send=Mock(return_value=dict(answer(GPT), model="other")))
    assert len(log(args)) == 4


def test_day(args):
    with pytest.raises(ValueError, match="24 hours"):
        study.run(**args, send=Mock(side_effect=ConnectionRefusedError))
    assert args["now"]() == 86400
    # A new start tries for another day.
    study.run(**args, send=Mock(return_value=answer(GPT)))
    assert {e["home"] + e["arm"] for e in log(args) if e["state"] == "done"} >= {
        row["id"] + arm
        for row in json.loads(args["schedule"].read_text())["homes"]
        for arm in study.ARMS
    }


def test_provider(args):
    send = Mock(
        side_effect=[ConnectionRefusedError, answer(GPT)] + [ConnectionRefusedError] * 3
    )
    study.run(**args, send=send, stop_after=1)
    assert [e["time"] for e in log(args)] == [0, 0, 3600, 7200, 10800]
    assert log(args)[-1]["reason"] == "provider"


def test_timeout_refusal_and_failure(args):
    send = Mock(
        side_effect=[
            TimeoutError,
            TimeoutError,
            reply(GPT, [], "content_filter"),
            dict(answer(GPT), output=[{}]),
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
    assert [e["reason"] for e in log(args)][1:4] == ["lost", None, "unreadable reply"]
    assert args["now"]() == 0


def http(code):
    request = httpx.Request("POST", "https://example.org")
    response = httpx.Response(code, request=request)
    return httpx.HTTPStatusError("", request=request, response=response)


@pytest.mark.parametrize("error", ["HTTP 403", "answered by", "Dollar limit"])
def test_stop(args, error):
    if error == "HTTP 403":
        send = Mock(side_effect=http(403))
    else:
        send = Mock(return_value=dict(answer(GPT), model="other"))
        if error == "Dollar limit":
            args["limit"] = 0
    with pytest.raises(ValueError, match=error):
        study.run(**args, send=send)
    assert [e["state"] for e in log(args)] == ["stopped"] * (error == "HTTP 403")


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

    send = Mock(side_effect=[ConnectionRefusedError, answer(GPT), answer(GPT)])
    with monkeypatch.context() as patch:
        patch.setattr(study, "append", stop)
        with pytest.raises(InterruptedError):
            study.run(**args, send=send, stop_after=1)
    study.run(**args, send=send, stop_after=1)
    assert send.call_count == 3
    assert [event["time"] for event in log(args)] == [0, 0, 3600]


def test_the_second_of_a_pair_before_whoever_waits(args):
    def send(**body):
        if not log(args):
            raise ConnectionRefusedError
        if len(log(args)) == 2:
            args["sleep"](3700)  # The first one is due while this one runs.
        return answer(GPT)

    study.run(**args, send=send)
    third, fourth = log(args)[2:4]
    assert third["home"] == fourth["home"] and third["arm"] != fourth["arm"]


def test_due_before_new(args):
    def send(**body):
        if not log(args):
            raise ConnectionRefusedError
        if len(log(args)) == 1:
            args["sleep"](3700)
        return answer(GPT)

    study.run(**args, send=send)
    first, second, third = log(args)[:3]
    assert first["home"] == second["home"] == third["home"]
    assert first["arm"] == third["arm"]


def test_separated_timeouts(args):
    send = Mock(
        side_effect=[TimeoutError, ConnectionRefusedError, answer(GPT), TimeoutError]
    )
    study.run(**args, send=send, stop_after=1)
    assert log(args)[-1]["reason"] == "lost"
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
    send = Mock(side_effect=[ConnectionRefusedError] * 3 + [wrong])
    with pytest.raises(ValueError, match="probe0"):
        study.run(**args, send=send)
    assert len(log(args)) == 3


def test_failed_conversations_pause(args):
    send = Mock(side_effect=[TimeoutError] * 6 + [answer(GPT)] * 2)
    study.run(**args, send=send)
    events = log(args)
    assert [e["reason"] for e in events[1:6:2]] == ["lost"] * 3
    assert events[6]["probe"] and events[6]["time"] == 900


def test_provider_failure_pause(args):
    study.run(**args, send=Mock(), stop_after=0)
    path = args["out"] / GPT / "events.jsonl"
    home = json.loads(args["schedule"].read_text())["homes"][0]["id"]
    for arm in study.ARMS:
        event = dict(home=home, arm=arm, state="failed", spent=0, time=0)
        study.append(path, dict(event, reason="provider"))
    study.run(
        **args, send=Mock(side_effect=[ConnectionRefusedError] + [answer(GPT)] * 3)
    )
    assert log(args)[3]["probe"]


@pytest.mark.parametrize("model", MODELS)
def test_later_approval(args, model):
    args["model"] = model
    before = args["schedule"].read_bytes()
    raw = answer(model)
    raw["modelVersion" if "modelVersion" in raw else "model"] = "new"
    path = args["out"] / "approved"
    entry = dict(model=model, name="new", date="2026-12-01", page="https://example.org")
    path.write_text(json.dumps([entry]))
    for _ in range(2):
        study.run(**args, approved=path, send=Mock(return_value=raw))
    assert args["schedule"].read_bytes() == before
    assert [e["approval"] for e in log(args) if "approval" in e] == [entry]
    study.status(args["schedule"], args["out"])
    with pytest.raises(ValueError, match="approval"):
        study.run(**args, send=Mock())
    path.write_text(json.dumps([dict(entry, page=" ")]))
    with pytest.raises(ValueError, match="approval"):
        study.run(**args, approved=path, send=Mock())


def test_restart_after_logged_probe(args, monkeypatch):
    send = Mock(
        side_effect=[http(401), answer(GPT), answer(GPT), http(401), answer(GPT)]
    )
    with pytest.raises(ValueError, match="401"):
        study.run(**args, send=send, stop_after=1)
    with monkeypatch.context() as patch:
        patch.setattr(study, "next_job", Mock(side_effect=InterruptedError))
        with pytest.raises(InterruptedError):
            study.run(**args, send=send, stop_after=1)
    study.run(**args, send=send, stop_after=1)
    assert [e["probe"] for e in log(args)] == [False, True, True, False, False]
    assert log(args)[3]["reason"] == "request"
    assert args["now"]() == 0


def test_a_stop_beyond_the_first_homes(args):
    """With fewer homes, the start tests once and not before each conversation."""
    send = Mock(side_effect=[http(503)] * 2 + [http(401)] + [answer(GPT)] * 3)
    with pytest.raises(ValueError, match="401"):
        study.run(**args, send=send)
    study.run(**args, send=send, stop_after=1)
    assert [e["probe"] for e in log(args)[3:]] == [True, False, False]


def test_paid_probe_failure(args):
    failed = dict(reply(GPT, []), status="failed", error=dict(code="server_error"))
    send = Mock(side_effect=[http(401), failed] + [answer(GPT)] * 3)
    with pytest.raises(ValueError, match="401"):
        study.run(**args, send=send, stop_after=1)
    study.run(**args, send=send, stop_after=1)
    assert log(args)[1]["spent"] == log(args)[2]["spent"] > 0


def test_reserve_forecasts(args, capsys):
    study.run(**args, send=Mock(return_value=answer(GPT)), stop_after=1)
    for path in (args["out"] / GPT / "records").glob("*.json"):
        row = json.loads(path.read_text())
        row["calls"] = [dict(reserved=2), dict(usage=dict(total_cost_usd=3))]
        path.write_text(json.dumps(row))
    study.status(args["schedule"], args["out"])
    lines = capsys.readouterr().out.splitlines()
    assert "per_home_with_reserves" in lines[0]
    assert "remaining_without_reserves" in lines[0]
    assert any(line.endswith("5 2 5.0 5.0 3.0 3.0") for line in lines)
