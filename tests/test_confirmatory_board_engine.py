"""Engine sidecars must refuse a calculator start before any provider call."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.test_confirmatory_run import (
    ENGINE,
    clear_import_route_settings,  # noqa: F401
    complete_preflight_design,
    cr,
    pilot,
)
from tests.test_confirmatory_run import (
    fast as _fast_fixture,
)
from tests.test_confirmatory_run import (
    world as _world_fixture,
)

world = _world_fixture
fast = _fast_fixture


REAL_BOARD_ENGINE = pilot.board_engine


def engine_fault(world, tmp_path, monkeypatch, fault):
    w = world(models=(cr.CHEAP[0],))
    design = complete_preflight_design(w, tmp_path)
    metadata = Path(design["board"]) / "reference_outputs.csv.meta.json"
    monkeypatch.setattr(pilot, "board_engine", REAL_BOARD_ENGINE)

    def no_run(*args, **kwargs):
        pytest.fail("a refused preflight must not construct or call a provider")

    monkeypatch.setattr(cr, "Run", no_run)
    monkeypatch.setattr(pilot, "run_household", no_run)
    if fault == "malformed":
        metadata.write_text("{")
    else:
        read_text = Path.read_text

        def denied(path, *args, **kwargs):
            if path == metadata:
                raise PermissionError("engine metadata read denied")
            return read_text(path, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", denied)
    return w, design, metadata


@pytest.mark.parametrize("fault", ["malformed", "unreadable"])
@pytest.mark.parametrize("entrypoint", ["preflight", "main"])
def test_engine_metadata_refuses_full_calculator_start(
    world, tmp_path, monkeypatch, capsys, fault, entrypoint
):
    w, design, metadata = engine_fault(world, tmp_path, monkeypatch, fault)
    if entrypoint == "preflight":
        problems = cr.preflight(design, (cr.CHEAP[0],))
        # The preflight's own guard, beside the saved-treatment lines it keeps.
        guard = f"{metadata}: cannot read the board's engine: "
        assert sum(problem.startswith(guard) for problem in problems) == 1, problems
        for model in cr.CHEAP:
            assert any(
                problem.startswith(f"no-tools {model}: ")
                and "cannot check saved no-tools treatment" in problem
                and str(metadata) in problem
                for problem in problems
            ), problems
    else:
        design_path = tmp_path / "design.json"
        design_path.write_text(json.dumps(design))
        assert cr.main(["run", str(design_path)]) == 1
        output = capsys.readouterr().out
        assert "The run cannot start" in output
        assert str(metadata) in output
    assert not w.provider.count


@pytest.mark.parametrize("fault", ["malformed", "unreadable"])
def test_main_names_an_engine_reread_failure_after_a_clean_preflight(
    world, tmp_path, monkeypatch, capsys, fault
):
    w, design, metadata = engine_fault(world, tmp_path, monkeypatch, fault)
    # Isolate main's final engine reread. Main reads the board only after a
    # clean preflight, as test_confirmatory_run.py requires in
    # test_command_line_prints_preflight_refusals_before_reading_the_board,
    # so preflight here reports nothing.
    monkeypatch.setattr(cr, "preflight", lambda *_: [])
    design_path = tmp_path / "design.json"
    design_path.write_text(json.dumps(design))
    assert cr.main(["run", str(design_path)]) == 1
    output = capsys.readouterr().out
    assert "The run cannot start:\n" in output, output
    assert f"- {metadata}: the board's engine check failed: " in output, (
        "main's final engine reread names the board's metadata and its failure"
    )
    assert not w.provider.count


def installed_elsewhere(world, tmp_path, monkeypatch):
    w = world(models=(cr.CHEAP[0],))
    design = complete_preflight_design(w, tmp_path)
    monkeypatch.setattr(pilot, "_versions", lambda: {"policyengine-us": "2.41.0"})

    def no_run(*args, **kwargs):
        pytest.fail("a refused preflight must not construct or call a provider")

    monkeypatch.setattr(cr, "Run", no_run)
    monkeypatch.setattr(pilot, "run_household", no_run)
    return w, design


def test_preflight_refuses_an_installed_engine_other_than_the_boards(
    world, tmp_path, monkeypatch
):
    w, design = installed_elsewhere(world, tmp_path, monkeypatch)
    problems = cr.preflight(design, (cr.CHEAP[0],))
    assert f"policyengine-us 2.41.0 is installed, not {ENGINE}" in problems
    for model in cr.CHEAP:
        assert any(
            problem.startswith(f"no-tools {model}: ")
            and f"policyengine-us 2.41.0 is installed; the pilot pins {ENGINE}"
            in problem
            for problem in problems
        ), problems
    assert not w.provider.count


def test_main_rechecks_the_installed_engine_after_a_clean_preflight(
    world, tmp_path, monkeypatch, capsys
):
    w, design = installed_elsewhere(world, tmp_path, monkeypatch)
    # Isolate main's final engine check, which runs only after a clean preflight.
    monkeypatch.setattr(cr, "preflight", lambda *_: [])
    design_path = tmp_path / "design.json"
    design_path.write_text(json.dumps(design))
    assert cr.main(["run", str(design_path)]) == 1
    output = capsys.readouterr().out
    assert "The run cannot start:\n" in output, output
    assert "the board's engine check failed: policyengine-us 2.41.0" in output, (
        "main's final engine check refuses an installed engine other than the board's"
    )
    assert not w.provider.count


@pytest.mark.parametrize("fault", ["malformed", "unreadable", "installed-elsewhere"])
def test_main_prints_every_preflight_problem_and_starts_nothing(
    world, tmp_path, monkeypatch, capsys, fault
):
    if fault == "installed-elsewhere":
        w, design = installed_elsewhere(world, tmp_path, monkeypatch)
    else:
        w, design, _ = engine_fault(world, tmp_path, monkeypatch, fault)
    problems = ["earlier preflight problem", "a second preflight problem"]
    monkeypatch.setattr(cr, "preflight", lambda *_: list(problems))
    design_path = tmp_path / "design.json"
    design_path.write_text(json.dumps(design))
    assert cr.main(["run", str(design_path)]) == 1
    output = capsys.readouterr().out
    assert "The run cannot start:\n" in output, output
    assert all(f"- {problem}\n" in output for problem in problems), (
        "main prints every preflight problem"
    )
    assert not w.provider.count
