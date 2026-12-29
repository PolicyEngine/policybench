"""Whether two sources give the same amount to the cent (policybench/cents.py), and
what the answer key's audit folder asks of an engine: that it gives a ruling's amount
to the cent, and that the accepted answers hold on the references' own.

Every household, amount and ruling here is made up.
"""

from __future__ import annotations

import importlib.util
import json
import math
import re
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench.accepted_engines import FILENAME, compared
from policybench.cents import same_to_the_cent, to_cents
from policybench.locked_lists import read_lock
from policybench.release_facts import load_release_facts
from tests.mock_lock import MockLock, table

ROOT = Path(__file__).resolve().parents[1]
FACTS = load_release_facts(ROOT / "docs/claude56/release.json")
SCRIPTS = ROOT / "reference_audit" / FACTS.audit_dir / "scripts"
FLAG = "head_medicaid_eligible"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"cents_{name}", SCRIPTS / name)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


timing = load("sweep_timing.py")
builder = timing.builder


@pytest.mark.parametrize(
    ("value", "written"),
    [
        (1.005, "1.01"),
        (2.675, "2.68"),
        (-1.005, "-1.01"),
        (0.004999, "0.00"),
        (3052.219970703125, "3052.22"),
        (1e15, "1000000000000000.00"),
    ],
)
def test_half_a_cent_rounds_up_as_the_number_is_written(value, written):
    """round(1.005, 2) is 1.0: the float is a hair under what it says."""
    assert str(to_cents(value)) == written


def test_the_site_is_held_to_the_same_cents():
    """app/tests/acceptedReadings.test.ts reads these made-up amounts too."""
    vectors = json.loads((ROOT / "app/tests/fixtures/cents.json").read_text())
    half = [amount for amount, _ in vectors if re.search(r"\.\d\d5$", str(amount))]
    assert min(half) < 0 < max(half)
    for amount, cents in vectors:
        assert (amount, to_cents(amount)) == (amount, Decimal(cents))


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        (255.25, 255.25, True),
        (255.25, 255.254, True),
        (255.25, 255.2461, True),
        (255.25, 255.26, False),
        (255.25, 255.24, False),
        (0.0, 0.01, False),
        (0.0, -0.004, True),
        (math.nan, math.nan, False),
        (math.inf, math.inf, False),
        (1.0, math.nan, False),
    ],
)
def test_two_amounts_are_the_same_only_at_equal_cents(one, other, same):
    assert same_to_the_cent("snap", one, other) is same
    assert same_to_the_cent("snap", other, one) is same


@given(st.integers(-(10**9), 10**9), st.integers(-4, 4))
def test_a_whole_cent_apart_is_never_the_same(cents, thousandths):
    """Whatever digits come after the cents."""
    amount = float(f"{cents}e-2")
    near = float(f"{10 * cents + thousandths}e-3")
    assert same_to_the_cent("snap", amount, near)
    assert not same_to_the_cent("snap", amount, float(f"{cents + 1}e-2"))


def test_a_yes_or_no_is_the_same_only_as_itself():
    assert same_to_the_cent(FLAG, 1.0, 1)
    assert not same_to_the_cent(FLAG, 1.0, 0.999)


# --- The answer key's build ----------------------------------------------------


OUTPUT, DROP = ("scenario_901", "snap"), ("scenario_902", "snap")
ENGINE, BEFORE = "policyengine-us 9.9.9", "policyengine-us 9.9.8"


def base():
    """A key of one scored and one dropped output, both $100.00 on the last engine."""
    text = "scenario_id,variable,value\n" + "".join(
        f"{scenario},{variable},100.0\n" for scenario, variable in (OUTPUT, DROP)
    )
    values = {OUTPUT: 100.0, DROP: 100.0}
    dropped = {"scenario_id": DROP[0], "variable": DROP[1]}
    return builder.Base(
        reference=builder.parse_reference_csv(text),
        meta={"revisions": [{"kind": "engine_upgrade", "engine_version": BEFORE}]},
        exclusions={"exclusions": [dropped]},
        scenarios_csv="",
        frozen=values,
        previous=values,
        explanations_sha256="",
    )


def plan(gives: dict, *corrected: dict, draft: bool = False):
    actions = {
        "engine": ENGINE,
        "previous_engine": BEFORE,
        "date": "2099-01-01",
        "draft": draft,
        "corrected": list(corrected),
    }
    return builder.plan_upgrade(base(), actions, {OUTPUT: 100.0, DROP: 100.0, **gives})


def correction(new: float, engine_value: float | None = None) -> dict:
    return {
        "scenario_id": OUTPUT[0],
        "variable": OUTPUT[1],
        "old": 100.0,
        "new": new,
        "source": "engine" if engine_value is None else "law",
        "cause": "MOCK",
        "basis": "MOCK",
        "authorities": ["MOCK"],
        **({} if engine_value is None else {"engine_value": engine_value}),
    }


@pytest.mark.parametrize(
    ("ruled", "gives", "fits"),
    [
        (correction(120.0), 120.0, True),
        (correction(120.0), 120.004, True),
        (correction(120.0), 119.99, False),
        (correction(120.0), 120.01, False),
        (correction(120.0, 90.0), 90.0, True),
        (correction(120.0, 90.0), 90.01, False),
        (correction(100.0, 100.01), 100.01, True),
        (correction(100.0, 100.01), 100.0, False),
    ],
)
def test_the_build_holds_a_correction_to_the_engines_cents(ruled, gives, fits):
    found = plan({OUTPUT: gives}, ruled)
    assert (found.problems == []) is fits
    if fits and "engine_value" in ruled:
        assert found.corrected[0]["engine_value"] == gives


@pytest.mark.parametrize("draft", [False, True])
@pytest.mark.parametrize(
    ("gives", "listed"), [(100.0, False), (100.004, False), (100.01, True)]
)
def test_the_build_asks_about_a_drop_whose_cents_changed(gives, listed, draft):
    """A final build needs its recheck, and a first sweep lists it."""
    assert bool(plan({DROP: gives}, draft=draft).problems) is listed


@pytest.mark.parametrize(
    ("by", "stops"), [(0.01, False), (-0.01, False), (0.011, True)]
)
def test_a_scored_reference_may_still_move_by_one_cent(by, stops):
    """That is the release's allowance for the engine, not what a source gave."""
    found = plan({OUTPUT: 100.0 + by})
    assert bool(found.problems) is stops
    assert found.new_values == ({} if stops else {OUTPUT: 100.0 + by})


@pytest.mark.parametrize(
    ("gives", "fits"), [(120.0, True), (120.004, True), (119.99, False)]
)
def test_the_check_before_publishing_holds_the_sweep_to_a_correction(
    tmp_path, monkeypatch, gives, fits
):
    """sweep_timing.py's check of a build whose ruling says the engine gives $120."""
    start = base()
    monkeypatch.setattr(builder, "load_base", lambda: start)
    text = builder.render_reference_csv(start.reference, {OUTPUT: 120.0})
    (tmp_path / "reference_outputs.csv").write_text(text)
    swept = {OUTPUT: gives, DROP: 100.0}
    builder.write_computed(tmp_path / "computed.csv", start, swept, {})
    files = {
        "reference_exclusions.json": start.exclusions,
        "reference_readings.json": {"households": []},
        "reference_outputs.csv.meta.json": {
            "reference_csv_sha256": builder.sha256_bytes(text.encode()),
            "revisions": [
                *start.meta["revisions"],
                {
                    "kind": "engine_upgrade",
                    "engine_version": ENGINE,
                    "previous_engine_version": BEFORE,
                    "provenance": {"builder_sha256": builder.sha256(timing.BUILDER)},
                    "changed": [{**correction(120.0), "regenerated": 120.0}],
                },
            ],
        },
    }
    for name, held in files.items():
        (tmp_path / name).write_text(json.dumps(held))
    engine = builder.engine_number(ENGINE)
    if fits:
        computed, excluded, *_ = timing.build_problems(tmp_path, engine, tmp_path)
        assert computed[OUTPUT][1] == gives and excluded == {DROP}
        return
    with pytest.raises(timing.Refusal, match="not its scored references"):
        timing.build_problems(tmp_path, engine, tmp_path)


@pytest.mark.parametrize("named", [ENGINE, BEFORE, None])
def test_a_build_takes_accepted_answers_from_another_engine_only_run_again(
    named, monkeypatch, tmp_path
):
    """No sweep recomputes the answers beyond the references, so the record has to say
    which engine they were worked out with, and the sidecar repeats it. Where that is
    another one, a file has to say that every reading ran again on this one."""
    monkeypatch.setattr(builder, "AUDIT", tmp_path)
    household = {
        "scenario_id": OUTPUT[0],
        "facts": [
            {
                "fact": "MOCK fact",
                "outputs": [OUTPUT[1]],
                "readings": [
                    {"text": f"MOCK {name}", "source": "MOCK"} for name in ("a", "b")
                ],
            }
        ],
        "outputs": [OUTPUT[1]],
        "rows": [
            {"readings": [0], "values": [100.0]},
            {"readings": [1], "values": [120.0]},
        ],
    }
    record = {"households": [household], **({"engine": named} if named else {})}
    raw = json.dumps(record).encode()
    summary = {
        "sha256": builder.sha256_bytes(raw),
        "households": 1,
        "outputs": 1,
        "engine_version": named,
    }
    if named == ENGINE:
        assert builder.accepted_summary(raw, ENGINE) == summary
        return
    message = f"it says {named!r}" if named is None else "run every reading again"
    with pytest.raises(builder.Refusal, match=re.escape(message)):
        builder.accepted_summary(raw, ENGINE)
    if named is None:
        return
    monkeypatch.setenv("HOME", str(tmp_path))
    mock = MockLock(tmp_path, tmp_path, named, ENGINE)
    mock.record = raw
    mock.freeze(table())
    lock, flag = read_lock(tmp_path), builder.FACTS.rehearsal
    check, *_ = compared(lock, raw, ENGINE, mock.results(), rehearsal=flag)
    path = tmp_path / FILENAME
    path.write_text(json.dumps(check))
    assert builder.accepted_summary(raw, ENGINE) == {
        **summary,
        "run_again": {
            "engine_version": ENGINE,
            "readings": 3,
            "sha256": builder.sha256_bytes(path.read_bytes()),
        },
    }
    # The run has to be of this very record.
    path.write_text(json.dumps({**check, "reference_readings_sha256": "0" * 64}))
    with pytest.raises(builder.Refusal, match="reference_readings_sha256 is 0000"):
        builder.accepted_summary(raw, ENGINE)
