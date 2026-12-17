"""Accounting properties for synthetic provider calls (docs/runbook.md).

* replace_spend_ledger keeps exactly the last priced result for each repeated
  terminal key, in first-call order, even when replacing an older ledger.
* upsert_spend_ledger preserves the bytes of earlier writer-produced lines
  when adding calls with distinct new keys.
* upsert_spend_ledger leaves the ledger byte-identical on replay of those calls.
* read_spend_ledger preserves the exact microdollar sum of distinct priced calls
  through replacement and replay, including failures and repairs.
* upsert_spend_ledger never lets an incomplete re-poll erase a known price
  (including zero) or turn a terminal call back into a pending or missing one.
* upsert_spend_ledger replaces any pending call with its terminal result.
* replace_spend_ledger and upsert_spend_ledger reject missing, empty or
  non-string keys without changing a previous ledger.
* count_budget_escalations counts only calls with a non-null prior budget
  across any mix of first attempts and retries.
* read_spend_ledger returns all complete objects before an interrupted last line,
  even if the interruption splits a UTF-8 character.
* read_spend_ledger keeps valid UTF-8 JSON objects containing Unicode line
  separators inside strings.
"""

import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from policybench.eval_no_tools import _spend_ledger_record
from policybench.scenarios import Person, Scenario
from policybench.spend_ledger import (
    count_budget_escalations,
    read_spend_ledger,
    replace_spend_ledger,
    spend_ledger_path,
    upsert_spend_ledger,
)

_SCENARIO = Scenario("mini", "CA", "single", [Person("adult", 35, 50_000)])
_MICROS = st.integers(0, 1_000_000)


def _call(index, micros, prior_budget=None):
    return _spend_ledger_record(
        call_key=f"sync:{index}",
        phase="repair" if index % 2 else "initial",
        attempt=index % 3,
        status="ok" if index % 2 else "parse_error",
        scenario=_SCENARIO,
        variables=["income_tax"],
        model_id="fake",
        request_started_at=None,
        request_completed_at=None,
        elapsed_seconds=None,
        usage={"total_cost_usd": micros / 1_000_000},
        escalated_from_budget_tokens=prior_budget,
    )


@settings(max_examples=200, deadline=None, derandomize=True)
@given(st.lists(st.tuples(st.integers(0, 5), _MICROS), max_size=30))
def test_replacement_keeps_latest_price_per_call(updates):
    records = [_call(i, cost) for i, cost in updates]
    expected = [_call(i, cost) for i, cost in dict(updates).items()]
    with TemporaryDirectory() as directory:
        path = spend_ledger_path(Path(directory) / "run.csv")
        replace_spend_ledger(path, [_call(6, 1)])
        replace_spend_ledger(path, iter(records))
        assert read_spend_ledger(path) == expected


@settings(max_examples=200, deadline=None, derandomize=True)
@given(st.lists(_MICROS, max_size=30), st.lists(_MICROS, max_size=30))
@example([1] * 1000, [3] * 1000)
def test_append_and_replay_preserve_charges(first, second):
    records = [_call(i, cost) for i, cost in enumerate(first + second)]
    with TemporaryDirectory() as directory:
        path = spend_ledger_path(Path(directory) / "run.csv")
        replace_spend_ledger(path, records[: len(first)])
        prefix = path.read_bytes()
        upsert_spend_ledger(path, records[len(first) :])
        combined = path.read_bytes()
        assert combined.startswith(prefix)
        assert read_spend_ledger(path) == records
        upsert_spend_ledger(path, iter(records))
        assert path.read_bytes() == combined
        saved = read_spend_ledger(path)
        assert saved == records
        total = sum(Decimal(str(row["total_cost_usd"])) for row in saved)
        assert total * 1_000_000 == sum(first) + sum(second)


@pytest.mark.parametrize("status", ["ok", "provider_error", "parse_error"])
@pytest.mark.parametrize("cost", [None, 0.0, 0.01])
@pytest.mark.parametrize("repoll", ["pending", "missing", "provider_error"])
def test_repoll_preserves_terminal_results(tmp_path, status, cost, repoll):
    path = spend_ledger_path(tmp_path / "batch.csv")
    original = {"call_key": "batch:a:u000", "status": status, "total_cost_usd": cost}
    update = dict(original, status=repoll, total_cost_usd=None)
    pending = dict(original, status="pending", total_cost_usd=None)
    upsert_spend_ledger(path, [pending])
    upsert_spend_ledger(path, [original])
    assert read_spend_ledger(path) == [original]
    upsert_spend_ledger(path, [update])
    expected = update if cost is None and repoll == "provider_error" else original
    assert read_spend_ledger(path) == [expected]


@pytest.mark.parametrize("write", [replace_spend_ledger, upsert_spend_ledger])
@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"call_key": ""},
        {"call_key": None},
        {"call_key": 1},
        {"call_key": []},
        {"call_key": {}},
    ],
)
def test_bad_key_leaves_prior_bytes_intact(tmp_path, write, bad):
    path = spend_ledger_path(tmp_path / "run.csv")
    replace_spend_ledger(path, [_call(0, 2)])
    before = path.read_bytes()
    with pytest.raises(ValueError, match="call_key"):
        write(path, [_call(1, 7), bad])
    assert path.read_bytes() == before


@settings(max_examples=200, deadline=None, derandomize=True)
@given(st.lists(st.one_of(st.none(), st.integers(1, 8192)), max_size=30))
def test_escalations_count_prior_budgets(budgets):
    calls = [_call(i, 1, prior) for i, prior in enumerate(budgets)]
    calls.append({"call_key": "batch:a:u000"})  # Batch calls omit the marker.
    assert count_budget_escalations(iter(calls)) == len(budgets) - budgets.count(None)


@settings(max_examples=200, deadline=None, derandomize=True)
@given(st.text(max_size=30), st.integers(1, 10))
def test_interrupted_last_object_keeps_complete_calls(message, cut):
    with TemporaryDirectory() as directory:
        path = spend_ledger_path(Path(directory) / "run.csv")
        prior = _call(0, 1)
        replace_spend_ledger(path, [prior])
        tail = json.dumps({"call_key": "sync:1", "error": message})
        with path.open("a", encoding="utf-8") as stream:
            stream.write(tail[:-cut])
        assert read_spend_ledger(path) == [prior]


@pytest.mark.xfail(
    strict=True,
    raises=UnicodeDecodeError,
    reason="finding: an incomplete UTF-8 tail prevents recovery of earlier calls",
)
@settings(max_examples=200, deadline=None, derandomize=True)
@given(st.characters(min_codepoint=128, codec="utf-8"))
def test_interrupted_utf8_keeps_complete_calls(character):
    with TemporaryDirectory() as directory:
        path = spend_ledger_path(Path(directory) / "run.csv")
        prior = {"call_key": "a"}
        replace_spend_ledger(path, [prior])
        with path.open("ab") as stream:
            stream.write(b'{"error":"' + character.encode()[:1])
        assert read_spend_ledger(path) == [prior]


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="finding: splitlines drops valid records with Unicode separators",
)
@pytest.mark.parametrize("separator", ["\u0085", "\u2028", "\u2029"])
def test_unicode_inside_one_json_line(tmp_path, separator):
    path = spend_ledger_path(tmp_path / "run.csv")
    record = {"call_key": "a", "error": separator}
    path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    assert read_spend_ledger(path) == [record]
