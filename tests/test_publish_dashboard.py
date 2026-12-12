"""Tests for publishing the dashboard payload as a release asset."""

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from policybench.cli import main
from policybench.dashboard_schema import DashboardValidationError
from policybench.publish_dashboard import (
    PublishError,
    _release_assets,
    _ReleaseNotFound,
    build_pointer,
    publish_dashboard,
)
from tests.test_dashboard_schema import make_payload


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
