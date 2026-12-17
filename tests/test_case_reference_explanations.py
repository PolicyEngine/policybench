"""Synthetic cases only. Stub both the engine trace and the narrative writer."""

import asyncio
import csv
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from policybench import case_reference_explanations as writer


def _response(content):
    message = SimpleNamespace(content=content)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.fixture
def cases(tmp_path, monkeypatch):
    country = tmp_path / "us"
    country.mkdir()
    (country / "scenarios.csv").write_text(
        "scenario_id,scenario_json,state,num_adults,num_children,total_income\n"
        "007,{},CA,1,0,42\n"
    )
    monkeypatch.setattr(writer, "_resolve_pe_variable", lambda country, name: name)
    monkeypatch.setattr(
        writer,
        "_build_us_traces_for_scenario",
        lambda scenario, names, year: {name: f"{name} = 42" for name in names},
    )
    complete = AsyncMock(return_value=_response("# Heading\nA new explanation."))
    monkeypatch.setattr(writer.litellm, "acompletion", complete)
    output = tmp_path / "explanations.csv"

    def run(*variables):
        (country / "reference_outputs.csv").write_text(
            "scenario_id,variable,value\n"
            + "".join(f"007,{name},42\n" for name in variables)
        )
        assert writer.generate_country_explanations("us", tmp_path, output) == output
        with output.open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert len(rows) == len({row["variable"] for row in rows})
        assert all(row["scenario_id"] == "007" for row in rows)
        return {row["variable"]: row for row in rows}

    return run, complete, output


def test_unavailable_traces_stay_pending_and_only_clean_rows_resume(cases, monkeypatch):
    run, complete, _ = cases
    names = ("absent", "empty", "failed", "ok")
    with monkeypatch.context() as patch:
        patch.setattr(
            writer,
            "_build_us_traces_for_scenario",
            lambda *_: {
                "empty": "  ",
                "failed": "[trace unavailable: no tree captured for failed]",
                "ok": "ok = 42",
            },
        )
        rows = run(*names)
    complete.assert_awaited_once()
    assert "ok = 42" in complete.await_args.kwargs["messages"][0]["content"]
    assert "no tree captured" in rows["failed"]["error"]
    for name in names[:-1]:
        assert "trace unavailable" in rows[name]["error"]
        assert rows[name]["explanation"] == ""
    complete.reset_mock()
    rows = run(*names)
    assert complete.await_count == 3
    assert all(row["explanation"] and not row["error"] for row in rows.values())


def test_trace_exception_records_its_reason_without_calling_writer(cases, monkeypatch):
    run, complete, _ = cases

    def fail(*args):
        raise RuntimeError("no calculation tree")

    monkeypatch.setattr(writer, "_build_us_traces_for_scenario", fail)
    row = run("failed")["failed"]
    complete.assert_not_awaited()
    assert "no calculation tree" in row["error"]
    assert not row["explanation"]


@pytest.mark.parametrize("content", [None, "  ", "# Just a heading"])
def test_empty_response_is_retryable(cases, content):
    run, complete, _ = cases
    complete.return_value = _response(content)
    row = run("retry")["retry"]
    assert row["error"] and not row["explanation"]
    complete.return_value = _response("Recovered.")
    assert run("retry")["retry"]["explanation"] == "Recovered."
    assert complete.await_count == 2


def test_resume_replaces_bad_rows_and_keeps_successes(cases):
    run, complete, output = cases
    output.write_text(
        "country,scenario_id,variable,reference_value,trace_lines,explanation,error\n"
        "us,007,good,42,1,Keep this.,\n"
        "us,007,failed,42,1,Discard this.,NA\n"
        "us,007,blank,42,1,   ,\n"
        "us,007,empty,42,1,,\n"
    )
    rows = run("good", "failed", "blank", "empty")
    assert complete.await_count == 3
    assert rows["good"]["explanation"] == "Keep this."
    for name in ("failed", "blank", "empty"):
        assert rows[name]["explanation"] == "A new explanation."
        assert not rows[name]["error"]


def test_resume_after_interruption_reuses_first_completed_case(cases, monkeypatch):
    run, complete, output = cases
    as_completed = asyncio.as_completed

    async def respond(**kwargs):
        if "slow = 42" in kwargs["messages"][0]["content"]:
            await asyncio.Event().wait()
        return _response("First result.\nSecond line.")

    def interrupt(tasks):
        yield next(iter(as_completed(tasks)))
        # The first result must already be visible before the stream closes.
        journal = output.with_suffix(".csv.pending.jsonl")
        assert json.loads(journal.read_text())["variable"] == "fast"
        raise RuntimeError("simulated interruption")

    complete.side_effect = respond
    with monkeypatch.context() as patch:
        patch.setattr(asyncio, "as_completed", interrupt)
        with pytest.raises(RuntimeError, match="simulated interruption"):
            run("slow", "fast")

    complete.reset_mock(side_effect=True)
    rows = run("slow", "fast")
    complete.assert_awaited_once()
    assert "slow = 42" in complete.await_args.kwargs["messages"][0]["content"]
    assert rows["fast"]["explanation"] == "First result.\nSecond line."
    assert rows["slow"]["explanation"] == "A new explanation."


def test_failed_csv_write_preserves_old_file_and_complete_records(cases, monkeypatch):
    run, complete, output = cases
    run("original")
    before = output.read_bytes()
    write_csv = writer.pd.DataFrame.to_csv

    def fail_after_write(*args, **kwargs):
        write_csv(*args, **kwargs)
        raise OSError("interrupted before replacement")

    with monkeypatch.context() as patch:
        patch.setattr(writer.pd.DataFrame, "to_csv", fail_after_write)
        with pytest.raises(OSError, match="interrupted before replacement"):
            run("original", "added")
    assert output.read_bytes() == before

    # A crash can also leave a partial UTF-8 sequence at the journal's end.
    journal = output.with_suffix(".csv.pending.jsonl")
    with journal.open("ab") as stream:
        stream.write(b'{"country":"us","explanation":"\xc2')
    complete.reset_mock()
    rows = run("original", "added")
    complete.assert_not_awaited()
    assert set(rows) == {"original", "added"}
    assert not journal.exists()
