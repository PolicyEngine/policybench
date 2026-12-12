"""Exercise CLI input checks through main() with synthetic inputs."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from policybench import cli, scenarios


@pytest.fixture
def invoke(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["policybench", *args])
        cli.main()

    return run


@pytest.fixture
def sampling(monkeypatch):
    """Stop at the sampling boundary, before any dataset or model access."""
    unexpected = Mock(side_effect=AssertionError("unexpected evaluation"))
    monkeypatch.setattr("policybench.cache.enable_cache", lambda: None)
    monkeypatch.setitem(
        sys.modules,
        "policybench.eval_no_tools",
        SimpleNamespace(
            run_no_tools_eval=unexpected,
            run_no_tools_single_output_eval=unexpected,
            run_repeated_no_tools_eval=unexpected,
        ),
    )
    monkeypatch.setattr("policybench.ground_truth.calculate_ground_truth", unexpected)
    monkeypatch.setattr(scenarios, "load_scenarios_from_manifest", unexpected)
    monkeypatch.setattr(scenarios, "load_excluded_household_ids", lambda path: {7})
    generate = Mock(side_effect=StopIteration)
    monkeypatch.setattr(scenarios, "generate_scenarios", generate)
    return generate


@pytest.mark.parametrize(
    "command", ["eval-no-tools", "eval-no-tools-repeated", "reference-outputs"]
)
@pytest.mark.parametrize(
    "flag,value", [("--seed", "42"), ("--exclude-scenario-manifest", "omit.csv")]
)
def test_manifest_rejects_sampling_flags(invoke, sampling, command, flag, value):
    with pytest.raises(SystemExit, match=flag) as exc:
        invoke(command, "--scenario-manifest", "saved.csv", flag, value)
    if command == "reference-outputs":
        assert "--scenario-manifest" in str(exc.value)
    else:
        assert "--regenerate-scenarios" in str(exc.value)
    sampling.assert_not_called()


@pytest.mark.parametrize(
    "args",
    [
        ("eval-no-tools", "--regenerate-scenarios"),
        ("eval-no-tools-repeated", "--regenerate-scenarios"),
        ("reference-outputs",),
    ],
)
@pytest.mark.parametrize("seed", [None, 0])
def test_sampling_uses_seed_and_exclusions(invoke, sampling, args, seed):
    extra = [] if seed is None else ["--seed", str(seed)]
    with pytest.raises(StopIteration):
        invoke(*args, "--exclude-scenario-manifest", "omit.csv", *extra)
    sampling.assert_called_once_with(
        n=100,
        seed=42 if seed is None else seed,
        excluded_household_ids={7},
        country="us",
    )


def test_audit_requires_manifest_before_writing_tables(invoke, tmp_path):
    audit = tmp_path / "audit"
    audit.mkdir()
    with pytest.raises(SystemExit, match=r"cases\.jsonl"):
        invoke("audit-collect", "--country-dir", "us", "--audit-dir", "audit")
    assert not list(audit.iterdir())


@pytest.mark.parametrize(
    "args",
    [("-s", "missing.csv"), ("--scenario-manifest=results/local/scenarios.csv",)],
)
def test_analyze_checks_explicit_manifest_before_reading_inputs(invoke, args, tmp_path):
    with pytest.raises(SystemExit, match="Scenario manifest") as exc:
        invoke("analyze", *args)
    assert args[-1].split("=")[-1] in str(exc.value)
    assert not list(tmp_path.iterdir())


def test_batch_checks_every_country_before_selecting_adapter(invoke, monkeypatch):
    batch = Mock()
    monkeypatch.setitem(sys.modules, "policybench.batch_eval", batch)
    rows = [SimpleNamespace(country=country) for country in ("us", "uk")]
    monkeypatch.setattr(scenarios, "load_scenarios_from_manifest", lambda path: rows)
    with pytest.raises(SystemExit, match="country does not match"):
        invoke(
            "eval-no-tools-batch",
            "-s",
            "mixed.csv",
            "-o",
            "out",
            "--country",
            "us",
            "--model",
            next(iter(cli.MODELS)),
        )
    batch.adapter_for_model.assert_not_called()
    batch.run_batch_eval.assert_not_called()


def test_skip_help_describes_tolerance(invoke, capsys):
    with pytest.raises(SystemExit) as exc:
        invoke("consensus-flags", "--help")
    assert exc.value.code == 0
    help_text = " ".join(capsys.readouterr().out.split())
    assert "skip" in help_text and "dollar tolerance" in help_text
    assert "never flagged" not in help_text


@pytest.mark.parametrize("filename", ["verdict.json", "stage1.codex.out"])
def test_skip_protects_runner_files_before_preparation(
    invoke, tmp_path, monkeypatch, filename
):
    cell = {"scenario_id": "s1", "variable": "snap"}
    (tmp_path / "skip.json").write_text(json.dumps([cell]))
    (tmp_path / "flags.json").write_text(json.dumps({"flags": [cell]}))
    payload = {"scenarioPredictions": {}, "modelStats": []}
    (tmp_path / "payload.json").write_text(json.dumps(payload))
    case_dir = tmp_path / "adv" / "cases" / "us__s1__snap"
    case_dir.mkdir(parents=True)
    (case_dir / "stage1_prompt.md").write_text("prompt")
    (case_dir / filename).write_text("runner output")
    prepare = Mock()
    monkeypatch.setattr("policybench.reference_adversary.prepare_adversary", prepare)
    args = (
        "adversary-prepare",
        "--payload",
        "payload.json",
        "--flags",
        "flags.json",
        "--adversary-dir",
        "adv",
        "--skip-cells",
        "skip.json",
    )
    with pytest.raises(SystemExit, match="us__s1__snap"):
        invoke(*args)
    prepare.assert_not_called()
    assert (case_dir / filename).read_text() == "runner output"

    # A prompt alone belongs to preparation and can be replaced.
    (case_dir / filename).unlink()
    invoke(*args)
    prepare.assert_called_once_with(Path("adv"), [])
