"""Tests for publishing the dashboard payload as a release asset."""

import dataclasses
import hashlib
import json
import math
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from policybench.cli import main
from policybench.dashboard_schema import (
    DashboardValidationError,
    validate_dashboard_payload,
)
from policybench.publish_dashboard import (
    DEFAULT_POINTER_PATH,
    USAGE,
    PublishError,
    _release_assets,
    _ReleaseNotFound,
    build_pointer,
    committed_pointer,
    hold_to_release,
    publish_dashboard,
    verify_tables,
)
from policybench.release_facts import load_release_facts
from tests.test_accepted_readings_in_run import (
    name_the_record,
    payload_for,
    write_run,
)
from tests.test_dashboard_schema import make_payload

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def payload_file(tmp_path):
    path = tmp_path / "data.json"
    path.write_text(json.dumps(make_payload()), encoding="utf-8")
    return path


def test_dry_run_writes_pointer_without_gh(payload_file, tmp_path):
    pointer_path = tmp_path / "data.artifact.json"
    with patch("policybench.publish_dashboard.subprocess.run") as run:
        pointer = publish_dashboard(
            payload_file,
            "dashboard-data-20260610",
            pointer_output=pointer_path,
            dry_run=True,
        )
    run.assert_not_called()
    on_disk = json.loads(pointer_path.read_text(encoding="utf-8"))
    assert on_disk == pointer
    assert pointer["version"] == 1
    assert pointer["tag"] == "dashboard-data-20260610"
    assert pointer["bytes"] == payload_file.stat().st_size
    assert len(pointer["sha256"]) == 64
    assert pointer["url"] == (
        "https://github.com/PolicyEngine/policybench/releases/download/"
        "dashboard-data-20260610/dashboard-data.json"
    )


def test_invalid_payload_aborts_before_upload(tmp_path):
    bad = tmp_path / "data.json"
    bad.write_text(json.dumps({"country": "us", "modelStats": []}), encoding="utf-8")
    with patch("policybench.publish_dashboard.subprocess.run") as run:
        with pytest.raises(DashboardValidationError):
            publish_dashboard(bad, "tag", pointer_output=None)
    run.assert_not_called()


@pytest.mark.parametrize(
    "asset_name",
    [
        "",
        ".",
        "..",
        "../data.json",
        "nested/data.json",
        r"nested\data.json",
        "C:data.json",
        "\0",
        pytest.param(None, id="absolute-source-path"),
    ],
)
def test_upload_rejects_invalid_asset_names(payload_file, asset_name):
    if asset_name is None:
        asset_name = str(payload_file)
    with patch(
        "policybench.publish_dashboard.subprocess.run",
        side_effect=AssertionError("unexpected gh call"),
    ) as run:
        with pytest.raises(PublishError, match="Asset name must be a single filename"):
            publish_dashboard(
                payload_file, "tag", asset_name=asset_name, pointer_output=None
            )
    run.assert_not_called()


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_dry_run_rejects_nonstandard_json_constants(tmp_path, value):
    payload = make_payload()
    payload["countries"]["us"]["programStats"][0]["mae"] = value
    path = tmp_path / "data.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(PublishError, match="Nonstandard JSON constant"):
        publish_dashboard(path, "tag", dry_run=True, pointer_output=None)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_validate_dashboard_cli_rejects_what_the_publisher_rejects(
    tmp_path, monkeypatch, value
):
    payload = make_payload()
    payload["countries"]["us"]["programStats"][0]["mae"] = value
    path = tmp_path / "data.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["policybench", "validate-dashboard", str(path)])

    with pytest.raises(SystemExit, match="Nonstandard JSON constant"):
        main()
    with pytest.raises(PublishError, match="Nonstandard JSON constant"):
        publish_dashboard(path, "tag", dry_run=True, pointer_output=None)


def test_validate_dashboard_cli_accepts_what_the_publisher_accepts(
    payload_file, monkeypatch, capsys
):
    monkeypatch.setattr(
        "sys.argv", ["policybench", "validate-dashboard", str(payload_file)]
    )

    main()

    assert "is a valid dashboard payload" in capsys.readouterr().out
    publish_dashboard(payload_file, "tag", dry_run=True, pointer_output=None)


def _encoded_payload(case: str) -> bytes:
    text = json.dumps(make_payload())
    utf8 = text.encode("utf-8")
    raw = {
        "utf-16-le": text.encode("utf-16-le"),
        "utf-8-bom": b"\xef\xbb\xbf" + utf8,
        "utf-16-bom": text.encode("utf-16"),
        "utf-32": text.encode("utf-32"),
        "surrogate": utf8.replace(b'"us"', b'"u\xed\xa0\x80s"', 1),
        "invalid-byte": utf8.replace(b'"us"', b'"u\xffs"', 1),
    }[case]
    assert raw != utf8
    return raw


@pytest.mark.parametrize("case", ["utf-16-bom", "utf-32", "surrogate", "invalid-byte"])
def test_validate_dashboard_cli_and_publisher_reject_non_utf8(
    tmp_path, monkeypatch, case
):
    path = tmp_path / "data.json"
    path.write_bytes(_encoded_payload(case))
    monkeypatch.setattr("sys.argv", ["policybench", "validate-dashboard", str(path)])

    with pytest.raises(SystemExit, match="not UTF-8"):
        main()
    with pytest.raises(PublishError, match="not UTF-8"):
        publish_dashboard(path, "tag", dry_run=True, pointer_output=None)


# json.loads on bytes would detect these encodings and accept them. ASCII text
# in UTF-16-LE is also valid UTF-8 (every other byte NUL), so it fails as JSON.
@pytest.mark.parametrize("case", ["utf-16-le", "utf-8-bom"])
def test_validate_dashboard_cli_and_publisher_reject_other_encodings(
    tmp_path, monkeypatch, case
):
    path = tmp_path / "data.json"
    path.write_bytes(_encoded_payload(case))
    monkeypatch.setattr("sys.argv", ["policybench", "validate-dashboard", str(path)])

    with pytest.raises(SystemExit, match="is not valid JSON"):
        main()
    with pytest.raises(json.JSONDecodeError):
        publish_dashboard(path, "tag", dry_run=True, pointer_output=None)


def test_missing_source_raises(tmp_path):
    with pytest.raises(PublishError, match="Missing dashboard payload"):
        publish_dashboard(tmp_path / "absent.json", "tag", pointer_output=None)


def test_only_a_missing_release_allows_creation():
    with patch("policybench.publish_dashboard.subprocess.run") as run:
        run.side_effect = subprocess.CalledProcessError(
            1, [], stderr="release not found\n"
        )
        assert _release_assets("example/project", "test-tag") is None
        run.side_effect = subprocess.CalledProcessError(1, [], stderr="HTTP 403")
        with pytest.raises(PublishError, match="403"):
            _release_assets("example/project", "test-tag")
        run.side_effect = None
        run.return_value.stdout = "{}"
        with pytest.raises(PublishError, match="Cannot read release assets"):
            _release_assets("example/project", "test-tag")


def test_upload_creates_release_when_absent(payload_file, tmp_path):
    with patch("policybench.publish_dashboard._run_gh") as gh:
        gh.side_effect = [_ReleaseNotFound("release not found"), None, None]
        pointer = publish_dashboard(
            payload_file,
            "test-tag",
            repo="example/project",
            pointer_output=tmp_path / "pointer.json",
        )

    view, create, upload = [call.args[0] for call in gh.call_args_list]
    assert view[:2] == ["release", "view"]
    assert create[:2] == ["release", "create"]
    # Not Latest until its PR merges and the Seal release workflow seals it.
    assert "--latest=false" in create
    assert upload[:3] == ["release", "upload", "test-tag"]
    assert upload[3].endswith("dashboard-data.json")
    assert "--clobber" not in upload
    assert pointer["sha256"]


def test_upload_uses_validated_bytes_when_source_is_replaced(
    payload_file, tmp_path, monkeypatch
):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    raw = payload_file.read_bytes()
    replacement = payload_file.with_name("replacement.json")
    replacement.write_bytes(b"{}")
    uploaded = []

    def fake_gh(args):
        if args[:2] == ["release", "view"]:
            replacement.replace(payload_file)
            return subprocess.CompletedProcess(
                args, 0, stdout='{"assets":[{"name":"other.json"}]}'
            )
        assert args[:2] == ["release", "upload"]
        assert "--clobber" not in args
        staged = Path(args[3])
        assert staged.is_relative_to(tmp_path)
        uploaded.append(staged.read_bytes())

    with patch("policybench.publish_dashboard._run_gh", side_effect=fake_gh):
        pointer = publish_dashboard(
            payload_file, "test-tag", repo="example/project", pointer_output=None
        )

    assert uploaded == [raw]
    assert pointer["sha256"] == hashlib.sha256(raw).hexdigest()
    assert pointer["bytes"] == len(raw)


@pytest.mark.parametrize("same_bytes", [True, False])
def test_existing_asset_must_match_validated_bytes(payload_file, tmp_path, same_bytes):
    raw = payload_file.read_bytes()
    pointer_path = tmp_path / "pointer.json"
    pointer_path.write_text("previous pointer")
    asset = "custom.json"
    repo = "example/project"
    tag = "test-tag"

    def fake_gh(args):
        if args[:2] == ["release", "view"]:
            assert args[2:] == [tag, "--repo", repo, "--json", "assets"]
            return subprocess.CompletedProcess(
                args, 0, stdout=json.dumps({"assets": [{"name": asset}]})
            )
        assert args[:2] == ["release", "download"]
        assert args[2:7] == [tag, "--repo", repo, "--pattern", asset]
        assert args[7] == "--output"
        # Even a trailing newline changes the bytes the pointer identifies.
        Path(args[8]).write_bytes(raw if same_bytes else raw + b"\n")

    options = dict(repo=repo, asset_name=asset, pointer_output=pointer_path)
    with patch("policybench.publish_dashboard._run_gh", side_effect=fake_gh) as gh:
        if same_bytes:
            pointer = publish_dashboard(payload_file, tag, **options)
            assert json.loads(pointer_path.read_text()) == pointer
            assert pointer["sha256"] == hashlib.sha256(raw).hexdigest()
        else:
            with pytest.raises(PublishError, match="custom.json.*different"):
                publish_dashboard(payload_file, tag, **options)
            assert pointer_path.read_text() == "previous pointer"

    assert [call.args[0][1] for call in gh.call_args_list] == ["view", "download"]
    assert not Path(gh.call_args.args[0][8]).exists()


@pytest.mark.parametrize("failure", ["view", "download"])
def test_cannot_verify_release_leaves_pointer_alone(payload_file, tmp_path, failure):
    pointer_path = tmp_path / "pointer.json"

    def fake_gh(args):
        if args[1] == failure:
            raise PublishError("read failed")
        assert args[1] == "view"
        return subprocess.CompletedProcess(
            args, 0, stdout='{"assets":[{"name":"dashboard-data.json"}]}'
        )

    with patch("policybench.publish_dashboard._run_gh", side_effect=fake_gh) as gh:
        with pytest.raises(PublishError, match="read failed"):
            publish_dashboard(
                payload_file,
                "test-tag",
                repo="example/project",
                pointer_output=pointer_path,
            )
    assert [call.args[0][1] for call in gh.call_args_list] == (
        ["view"] if failure == "view" else ["view", "download"]
    )
    assert not pointer_path.exists()


def test_gh_failure_surfaces(payload_file, tmp_path):
    pointer = tmp_path / "pointer.json"
    view = subprocess.CompletedProcess([], 0, stdout='{"assets":[]}')
    with patch("policybench.publish_dashboard._run_gh") as gh:
        gh.side_effect = [view, PublishError("upload blew up")]
        with pytest.raises(PublishError, match="upload blew up"):
            publish_dashboard(
                payload_file, "test-tag", repo="example/project", pointer_output=pointer
            )
    assert [call.args[0][1] for call in gh.call_args_list] == ["view", "upload"]
    assert not pointer.exists()


# --- A payload scored with several accepted answers ------------------------------


def _judged(payload: dict) -> dict:
    """MOCK: ``payload`` as the export writes it, with a judge's class on each miss."""
    payload = json.loads(json.dumps(payload), parse_constant=lambda _: None)
    for outputs in payload["scenarioPredictions"].values():
        for cells in outputs.values():
            for cell in cells.values():
                if cell["thresholdScore"] < 100:
                    cell["failureSource"] = "llm_error"
    return payload


@pytest.fixture
def scored_run(tmp_path):
    """MOCK: a small run whose households accept several answers, and its payload."""
    us = write_run(tmp_path / "run", 1, "us")
    return us, _judged(payload_for(us))


def _publish(payload: dict, tmp_path: Path, tag: str = "tag", **options) -> list[str]:
    """Publish with a stand-in for gh. Returns the gh commands it was given."""
    source = tmp_path / "payload.json"
    source.write_text(json.dumps({"countries": {payload["country"]: payload}}))
    view = subprocess.CompletedProcess([], 0, stdout='{"assets":[]}')
    with patch("policybench.publish_dashboard._run_gh", return_value=view) as gh:
        try:
            publish_dashboard(
                source, tag, pointer_output=tmp_path / "pointer.json", **options
            )
        except PublishError:
            assert not gh.called
            assert not (tmp_path / "pointer.json").exists()
            raise
    return [call.args[0][1] for call in gh.call_args_list]


def _with_a_row_of_two_readings(payload: dict) -> dict:
    """A picked row given another accepted value of one output, and each answer under
    it full credit: a set of answers no reading gives."""
    payload = json.loads(json.dumps(payload))
    entry = payload["referenceReadings"][1]
    scenario = entry["scenarioId"]
    name, row = next(iter(entry["pickedRows"].items()))
    variable = "snap"
    value = next(x for x in entry["acceptedValues"][variable] if x != row[variable])
    row[variable] = value
    for model, own in payload["readingPicks"].items():
        if own.get(scenario) != name:
            continue
        cell = payload["scenarioPredictions"][scenario][variable][model]
        cell.pop("acceptedValue", None)
        if value != cell["groundTruth"]:
            cell["acceptedValue"] = value
        cell["prediction"] = value
        rates = ("exact", "within1pct", "within5pct", "within10pct")
        cell.update(dict.fromkeys((*rates, "thresholdScore"), 100.0))
    return payload


@pytest.mark.parametrize("dry_run", [True, False])
def test_several_accepted_answers_publish_only_with_their_run(
    scored_run, tmp_path, dry_run
):
    us, payload = scored_run
    with pytest.raises(PublishError, match="Give the run folder .*--run-dir"):
        _publish(payload, tmp_path, dry_run=dry_run)
    calls = _publish(payload, tmp_path, run_dir=us.parent, dry_run=dry_run)
    assert calls == ([] if dry_run else ["view", "upload"])


@pytest.mark.parametrize("dry_run", [True, False])
def test_a_row_the_record_does_not_have_is_never_published(
    scored_run, tmp_path, dry_run
):
    """The payload alone can't show it: every value in the row is an accepted one."""
    us, payload = scored_run
    mixed = _with_a_row_of_two_readings(payload)
    bundle = {"countries": {"us": mixed}}
    assert not validate_dashboard_payload(bundle, require_failure_annotations=True)
    with pytest.raises(PublishError, match="not the record the payload was scored"):
        _publish(mixed, tmp_path, run_dir=us.parent, dry_run=dry_run)


@pytest.mark.parametrize(
    ("spoil", "says"),
    [
        ("answer", "recount disagrees with the payload"),
        ("reference", "isn't the reference's own"),
        ("record", "is missing, and the reference sidecar names it"),
        ("record and its name", "not the record the payload was scored"),
        ("folder", "Missing run folder"),
        ("country", "The run folder has no us folder"),
    ],
)
def test_a_run_that_does_not_give_the_payload_stops_it(
    scored_run, tmp_path, spoil, says
):
    us, payload = scored_run
    run_dir = us.parent
    if spoil in ("answer", "reference"):
        path = us / f"{'predictions' if spoil == 'answer' else 'reference_outputs'}.csv"
        table = path.read_text().splitlines()
        row = next(k for k, line in enumerate(table) if "s0,snap," in line)
        table[row] = table[row].rpartition(",")[0] + ",987654.0"
        path.write_text("\n".join(table) + "\n")
    elif spoil == "folder":
        run_dir = tmp_path / "MOCK"
    elif spoil == "country":
        run_dir = tmp_path
    else:
        (us / "reference_readings.json").rename(us / "elsewhere.json")
        if spoil == "record and its name":
            name_the_record(us)
    with pytest.raises(PublishError, match=says):
        _publish(payload, tmp_path, run_dir=run_dir, dry_run=True)


@pytest.mark.parametrize(
    ("table", "field"),
    [
        ("heatmap", "mae"),
        ("heatmap", "within1pct"),
        ("programStats", "within10pct"),
        ("modelStats", "within5pct"),
        ("failureModes", None),
    ],
)
def test_a_figure_no_score_shows_has_to_be_the_runs_too(
    scored_run, tmp_path, table, field
):
    """The recount of the scores leaves these alone."""
    us, payload = scored_run
    if field is None:
        row = payload[table]["programs"][0]
        row["positiveCasePct"] = (row["positiveCasePct"] + 50) % 100
    else:
        row = next(row for row in payload[table] if row.get(field) is not None)
        row[field] += 0.01
    with pytest.raises(PublishError, match=rf"other figures in \['{table}'\]"):
        _publish(payload, tmp_path, run_dir=us.parent, dry_run=True)


@pytest.mark.parametrize("field", ["prediction", "within1pct", "thresholdScore"])
def test_every_figure_of_an_answer_has_to_be_the_runs(scored_run, tmp_path, field):
    """A last digit is enough: the leaderboard and the dialog read other fields."""
    us, payload = scored_run
    cells = [
        cell
        for outputs in payload["scenarioPredictions"].values()
        for models in outputs.values()
        for cell in models.values()
        if cell.get(field) is not None and cell["scored"]
    ]
    cell = (
        next(x for x in cells if x[field] not in (0, 1))
        if field == "prediction"
        else (cells[0])
    )
    cell[field] = (
        cell[field] * (1 + 4e-16) if field == "prediction" else 100.0 - cell[field]
    )
    with pytest.raises(
        (PublishError, DashboardValidationError),
        match="other figures for 1 answers|disagrees with the payload in 1 places"
        "|must match the recomputed score",
    ):
        _publish(payload, tmp_path, run_dir=us.parent, dry_run=True)


def test_the_check_before_publishing_writes_nothing_in_the_run(scored_run, tmp_path):
    """Not even the combined answers, where the run has a file for each model."""
    us, payload = scored_run
    answers = pd.read_csv(us / "predictions.csv", dtype=str, keep_default_na=False)
    (us / "by_model").mkdir()
    for model, rows in answers.groupby("model"):
        rows.to_csv(us / "by_model" / f"{model}.csv", index=False)
    (us / "predictions.csv").write_text("as it was")
    before = {p: p.read_bytes() for p in us.rglob("*") if p.is_file()}
    verify_tables(payload, us)
    assert {p: p.read_bytes() for p in us.rglob("*") if p.is_file()} == before


def test_a_payload_scored_on_its_references_alone_needs_no_run(tmp_path):
    us = write_run(tmp_path / "run", 1, "us")
    text = (us / "reference_readings.json").read_text()
    (us / "reference_readings.json").unlink()
    name_the_record(us)
    payload = _judged(payload_for(us))
    assert _publish(payload, tmp_path) == ["view", "upload"]
    assert _publish(payload, tmp_path, run_dir=us.parent) == ["view", "upload"]
    (tmp_path / "pointer.json").unlink()
    # Its run has a record, so the payload lost it on the way.
    (us / "reference_readings.json").write_text(text)
    name_the_record(us)
    with pytest.raises(PublishError, match="not the record the payload was scored"):
        _publish(payload, tmp_path, run_dir=us.parent)


def test_the_separate_count_covers_us_runs_only(scored_run, tmp_path):
    us, payload = scored_run
    us.rename(us.with_name("uk"))
    payload["country"] = "uk"
    with patch("policybench.publish_dashboard.assert_valid_dashboard_payload"):
        with pytest.raises(PublishError, match="covers US runs only"):
            _publish(payload, tmp_path, run_dir=us.parent)


@pytest.mark.parametrize(
    ("name", "other"),
    [
        ("totalIncome", lambda held: math.nextafter(held, math.inf)),
        ("totalIncome", int),
        ("numAdults", bool),
        ("numAdults", float),
    ],
    ids=["the last bit", "a whole number", "true for 1", "1.0 for 1"],
)
def test_every_fact_of_a_household_has_to_be_the_runs(
    scored_run, tmp_path, name, other
):
    us, payload = scored_run
    facts = payload["scenarios"]["s0"]
    before, facts[name] = facts[name], other(facts[name])
    assert repr(before) != repr(facts[name])
    assert abs(before - facts[name]) < 1e-9
    with pytest.raises(PublishError, match="other facts of a household"):
        _publish(payload, tmp_path, run_dir=us.parent, dry_run=True)


@pytest.fixture
def carried(scored_run, tmp_path, monkeypatch):
    """MOCK: one model's saved rows hold no usage, and its payload row has the last
    release's figures. The others have their own, and the last board has different ones
    for them. The last board, and a rehearsal's facts that name its sha256."""
    us, payload = scored_run
    table = pd.read_csv(us / "predictions.csv")
    model = sorted(table["model"].unique())[0]
    other = [name for name in table["model"].unique() if name != model]
    for name in ("total_cost_usd", "total_tokens", "elapsed_seconds"):
        table[name] = table["model"].map({n: 0.25 for n in other})
    table.to_csv(us / "predictions.csv", index=False)
    payload = _judged(payload_for(us))
    [row] = [row for row in payload["modelStats"] if row["model"] == model]
    assert not set(USAGE) & row.keys()
    assert all({*USAGE[:3]} & r.keys() for r in payload["modelStats"] if r is not row)
    usage = dict(zip(USAGE, (12.345, 0.125, 1000, 3.5), strict=True))
    row.update(usage)
    base, facts = tmp_path / "base.json", tmp_path / "release.json"
    old = [{"model": name, "exact": 1.0, **usage} for name in (model, *other)]
    monkeypatch.setattr("policybench.publish_dashboard.CARRIED_USAGE", {model: USAGE})

    def options(lose=None, **changes):
        rows = [{k: x for k, x in was.items() if k != lose} for was in old]
        base.write_text(json.dumps({"countries": {"us": {"modelStats": rows}}}))
        held = json.loads((ROOT / "docs/claude56/release.json").read_text())
        held["base_sha256"] = hashlib.sha256(base.read_bytes()).hexdigest()
        facts.write_text(json.dumps({**held, "rehearsal": True, **changes}))
        given = dict(run_dir=us.parent, base_payload=base, release_facts=facts)
        return {**given, "tag": held["release_tag"], "dry_run": True}

    return SimpleNamespace(payload=payload, row=row, base=base, options=options)


def test_usage_that_a_model_carries_over_is_the_last_boards(carried, tmp_path):
    options = carried.options()
    without = {"run_dir": options["run_dir"], "dry_run": True}
    with pytest.raises(PublishError, match="is the last release's. Give that board"):
        _publish(carried.payload, tmp_path, **without)
    with pytest.raises(PublishError, match="isn't the last release's board"):
        wrong = carried.options(base_sha256="0" * 64)
        _publish(carried.payload, tmp_path, **wrong)
    with pytest.raises(PublishError, match=r"has no \['totalTokens'\] of"):
        _publish(carried.payload, tmp_path, **carried.options(lose="totalTokens"))
    options = carried.options()
    for lone in ("base_payload", "release_facts"):
        with pytest.raises(PublishError, match="go together"):
            _publish(carried.payload, tmp_path, **without, **{lone: options[lone]})
    assert _publish(carried.payload, tmp_path, **options) == []


@pytest.mark.parametrize("name", [*USAGE, "1000.0", "exact", "gone", "own", "taken"])
def test_carried_usage_frees_no_other_figure(carried, tmp_path, name):
    """Each carried figure has to be the last board's own to the last bit, and nobody
    else's. Every other model's has to be its saved answers', as exactly."""
    [other, *_] = [r for r in carried.payload["modelStats"] if r is not carried.row]
    if name == "gone":
        del carried.row["totalTokens"]
    elif name == "own":
        other["costUsd"] = math.nextafter(other["costUsd"], math.inf)
    elif name == "taken":
        other["costUsd"] = 12.345
    elif name == "1000.0":
        carried.row["totalTokens"] = 1000.0
    elif name == "exact":
        carried.row[name] += 0.01
    else:
        carried.row[name] = math.nextafter(carried.row[name], math.inf)
    with patch("policybench.publish_dashboard.assert_valid_dashboard_payload"):
        with pytest.raises(PublishError, match="figures|cost, token count|recount"):
            _publish(carried.payload, tmp_path, **carried.options())


def test_a_model_without_usage_that_the_list_lacks_gets_none(
    carried, tmp_path, monkeypatch
):
    monkeypatch.setattr("policybench.publish_dashboard.CARRIED_USAGE", {})
    with pytest.raises(PublishError, match=r"other figures in \['modelStats'\]"):
        _publish(carried.payload, tmp_path, **carried.options())
    # Beside a model that the list has, which takes the last board's figures even where
    # its saved answers have some, as the driver gives them.
    [other, *_] = [r for r in carried.payload["modelStats"] if r is not carried.row]
    listed = {other["model"]: USAGE}
    monkeypatch.setattr("policybench.publish_dashboard.CARRIED_USAGE", listed)
    other.update({name: carried.row[name] for name in USAGE})
    with pytest.raises(PublishError, match=r"other figures in \['modelStats'\]"):
        _publish(carried.payload, tmp_path, **carried.options())
    for name in USAGE:
        del carried.row[name]
    assert _publish(carried.payload, tmp_path, **carried.options()) == []


@pytest.fixture
def release():
    """This release's facts as its own, and the pointer of its payload."""
    facts = load_release_facts(ROOT / "docs/claude56/release.json")
    pointer = build_pointer(
        repo="PolicyEngine/policybench",
        tag=facts.release_tag,
        asset="dashboard-data.json",
        sha256="a" * 64,
        size_bytes=5,
    )
    return dataclasses.replace(facts, rehearsal=False), pointer


@pytest.mark.parametrize("dry_run", [True, False])
def test_only_the_frozen_payload_of_the_release_may_go_up(release, dry_run):
    """The decision alone. Nothing here can reach GitHub."""
    facts, pointer = release
    assert hold_to_release(pointer, facts, dict(pointer), dry_run=dry_run) is None
    for name in pointer:
        for committed in (
            {**pointer, name: "another"},
            {k: x for k, x in pointer.items() if k != name},
        ):
            with pytest.raises(PublishError, match=f"committed .* has another {name}$"):
                hold_to_release(pointer, facts, committed, dry_run=dry_run)
    with pytest.raises(PublishError, match="has another more$"):
        hold_to_release(pointer, facts, {**pointer, "more": 1}, dry_run=dry_run)
    for made_up in (True, False):
        those = dataclasses.replace(facts, rehearsal=made_up)
        other = {**pointer, "tag": facts.base_tag}
        with pytest.raises(PublishError, match="The tag is .* facts have"):
            hold_to_release(other, those, dict(other), dry_run=dry_run)


@pytest.mark.parametrize("lacks", ["its own facts", "a committed pointer"])
def test_only_a_dry_run_goes_on_without(release, lacks):
    facts, pointer = release
    committed, why = None, "HEAD has no app/src/data.artifact.json"
    if lacks == "its own facts":
        facts = dataclasses.replace(facts, rehearsal=True)
        committed, why = dict(pointer), "the facts are a rehearsal's"
    with pytest.raises(PublishError, match=f"Nothing is uploaded: {why}"):
        hold_to_release(pointer, facts, committed, dry_run=False)
    said = hold_to_release(pointer, facts, committed, dry_run=True)
    assert said.startswith(f"DRY RUN: {why}")


def _committed(root: Path, name: str, text: str) -> None:
    """``name`` with ``text``, committed in a small repository of the test's own."""
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text)
    git = ["git", "-C", str(root), "-c", "user.name=MOCK", "-c", "user.email=MOCK"]
    git += ["-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false"]
    for words in (["init", "-q"], ["add", name], ["commit", "-q", "-m", "MOCK"]):
        subprocess.run([*git, *words], check=True, capture_output=True)


def test_the_pointer_is_the_one_that_head_has(tmp_path):
    facts = tmp_path / "docs/mock/release.json"
    _committed(tmp_path, "docs/mock/release.json", "{}")
    assert committed_pointer(facts) is None
    _committed(tmp_path, DEFAULT_POINTER_PATH, '{"tag": "the committed one"}')
    (tmp_path / DEFAULT_POINTER_PATH).write_text('{"tag": "an edit since"}')
    assert committed_pointer(facts) == {"tag": "the committed one"}


def test_a_publish_asks_whether_it_is_the_release(carried, tmp_path, capsys):
    """MOCK: on a dry run. The release's own facts, and what HEAD has beside them."""
    options = carried.options()
    assert _publish(carried.payload, tmp_path, **options) == []
    assert "DRY RUN: the facts are a rehearsal's" in capsys.readouterr().err
    with pytest.raises(PublishError, match="The tag is"):
        other = {**options, "tag": "dashboard-data-20200101"}
        (tmp_path / "pointer.json").rename(tmp_path / "right.json")
        _publish(carried.payload, tmp_path, **other)
    right = (tmp_path / "right.json").read_text()
    for pointer, says in (
        (right, None),
        (right.replace('"sha256": "', '"sha256": "0'), "has another sha256$"),
        ("{", "Cannot read what this release is"),
    ):
        (tmp_path / "pointer.json").unlink(missing_ok=True)
        _committed(tmp_path, DEFAULT_POINTER_PATH, pointer)
        own = carried.options(rehearsal=False)
        if says is None:
            assert _publish(carried.payload, tmp_path, **own) == []
            assert not capsys.readouterr().err
            continue
        with pytest.raises(PublishError, match=says):
            _publish(carried.payload, tmp_path, **own)


def test_the_decision_hears_whether_it_is_a_dry_run(carried, tmp_path):
    """Any true value makes a dry run, and the decision gets that very one."""
    asked = "policybench.publish_dashboard.hold_to_release"
    with patch(asked, side_effect=PublishError("MOCK")) as held:
        with pytest.raises(PublishError, match="MOCK"):
            _publish(
                carried.payload, tmp_path, **{**carried.options(), "dry_run": "dry"}
            )
    assert held.call_args.kwargs == {"dry_run": "dry"}


def test_the_cli_takes_the_run_folder(scored_run, tmp_path, monkeypatch, capsys):
    us, payload = scored_run
    source, pointer = tmp_path / "data.json", tmp_path / "pointer.json"
    source.write_text(json.dumps({"countries": {"us": payload}}))
    command = ["policybench", "publish-dashboard", "--tag", "tag", "--dry-run"]
    command += ["--source", str(source), "--pointer-output", str(pointer)]
    monkeypatch.setattr("sys.argv", command)
    with pytest.raises(PublishError, match="--run-dir"):
        main()
    assert not pointer.exists()
    monkeypatch.setattr("sys.argv", [*command, "--run-dir", str(us.parent)])
    main()
    assert "Validated (dry run)" in capsys.readouterr().out
    assert pointer.exists()


def test_build_pointer_shape():
    pointer = build_pointer(
        repo="PolicyEngine/policybench",
        tag="t",
        asset="a.json",
        sha256="x" * 64,
        size_bytes=5,
    )
    assert set(pointer) == {
        "version",
        "repo",
        "tag",
        "asset",
        "url",
        "sha256",
        "bytes",
    }
