"""Publish the dashboard payload as a content-addressed GitHub release asset.

This is the write half of moving generated artifacts out of git history:
``publish_dashboard`` validates the payload, uploads it to a GitHub release,
and writes a small committed pointer file recording the download URL and
sha256. The app's prepare-data step resolves the pointer (and verifies the
hash) when ``app/src/data.json`` is not present in the working tree.
"""

from __future__ import annotations

import glob
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path, PureWindowsPath

from policybench.dashboard_schema import assert_valid_dashboard_payload

DEFAULT_REPO = "PolicyEngine/policybench"
DEFAULT_ASSET_NAME = "dashboard-data.json"
DEFAULT_POINTER_PATH = "app/src/data.artifact.json"
POINTER_VERSION = 1


class PublishError(RuntimeError):
    pass


class _ReleaseNotFound(PublishError):
    pass


def _reject_json_constant(token: str) -> None:
    raise PublishError(f"Nonstandard JSON constant in dashboard payload: {token}")


def load_dashboard_json(raw: bytes | str):
    """Parse a dashboard payload, refusing NaN and Infinity constants.

    ``validate-dashboard`` and ``publish-dashboard`` both parse with this, so the
    pre-publish check accepts exactly the payloads the publisher accepts. Bytes
    are decoded as strict UTF-8 first: ``json.loads`` on bytes would also accept
    UTF-16, UTF-32, a UTF-8 byte-order mark and encoded surrogates, and the
    publisher uploads the original bytes for UTF-8 readers.
    """
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise PublishError(f"Dashboard payload is not UTF-8: {exc}") from exc
    return json.loads(raw, parse_constant=_reject_json_constant)


def _run_gh(args: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["gh", *args],
            check=True,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as exc:
        raise PublishError(
            "GitHub CLI (gh) not found; publish-dashboard uploads release "
            "assets through gh"
        ) from exc
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.strip() or exc.stdout.strip()
        if args[:2] == ["release", "view"] and detail == "release not found":
            raise _ReleaseNotFound(detail) from exc
        raise PublishError(f"gh {' '.join(args[:3])} failed: {detail}") from exc


def _release_assets(repo: str, tag: str) -> set[str] | None:
    """Return the asset names, or None only when the release does not exist."""
    try:
        result = _run_gh(["release", "view", tag, "--repo", repo, "--json", "assets"])
    except _ReleaseNotFound:
        return None
    try:
        return {item["name"] for item in json.loads(result.stdout)["assets"]}
    except (ValueError, TypeError, KeyError) as exc:
        raise PublishError(f"Cannot read release assets for {tag}") from exc


def _verify_asset(repo: str, tag: str, asset: str, digest: str) -> None:
    with tempfile.TemporaryDirectory() as directory:
        downloaded = Path(directory) / "asset"
        _run_gh(
            [
                "release",
                "download",
                tag,
                "--repo",
                repo,
                "--pattern",
                glob.escape(asset),
                "--output",
                str(downloaded),
            ]
        )
        with downloaded.open("rb") as handle:
            actual = hashlib.file_digest(handle, "sha256").hexdigest()
        if actual != digest:
            raise PublishError(
                f"{tag}/{asset} already exists with different bytes. Use a new tag."
            )


def build_pointer(
    *, repo: str, tag: str, asset: str, sha256: str, size_bytes: int
) -> dict:
    return {
        "version": POINTER_VERSION,
        "repo": repo,
        "tag": tag,
        "asset": asset,
        "url": f"https://github.com/{repo}/releases/download/{tag}/{asset}",
        "sha256": sha256,
        "bytes": size_bytes,
    }


def publish_dashboard(
    source: str | Path,
    tag: str,
    *,
    repo: str = DEFAULT_REPO,
    asset_name: str = DEFAULT_ASSET_NAME,
    pointer_output: str | Path | None = DEFAULT_POINTER_PATH,
    dry_run: bool = False,
) -> dict:
    """Validate, upload or verify the asset, and write and return its pointer."""
    if (
        asset_name in {"", ".", ".."}
        or "\0" in asset_name
        or PureWindowsPath(asset_name).name != asset_name
    ):
        raise PublishError("Asset name must be a single filename")

    source_path = Path(source)
    if not source_path.exists():
        raise PublishError(f"Missing dashboard payload: {source_path}")

    raw = source_path.read_bytes()
    payload = load_dashboard_json(raw)
    assert_valid_dashboard_payload(
        payload, source=str(source_path), require_failure_annotations=True
    )

    digest = hashlib.sha256(raw).hexdigest()
    pointer = build_pointer(
        repo=repo,
        tag=tag,
        asset=asset_name,
        sha256=digest,
        size_bytes=len(raw),
    )

    if not dry_run:
        assets = _release_assets(repo, tag)
        if assets is None:
            # The release must exist before its PR merges, because CI and
            # Vercel download the asset the PR's pointer names. GitHub puts the
            # new tag on main as it stands now; the Seal release workflow moves
            # it to the release PR's merge commit and marks the release Latest
            # (docs/runbook.md, section 9). Until then it is not Latest.
            _run_gh(
                [
                    "release",
                    "create",
                    tag,
                    "--repo",
                    repo,
                    "--title",
                    tag,
                    "--latest=false",
                    "--notes",
                    f"Dashboard data artifact.\n\nsha256: {digest}",
                ]
            )
        if assets and asset_name in assets:
            _verify_asset(repo, tag, asset_name, digest)
        else:
            # Stage the validated bytes under their canonical name. If another
            # publisher wins the race, let gh refuse the duplicate upload.
            with tempfile.TemporaryDirectory() as staging:
                staged = Path(staging) / asset_name
                staged.write_bytes(raw)
                _run_gh(["release", "upload", tag, str(staged), "--repo", repo])

    if pointer_output is not None:
        pointer_path = Path(pointer_output)
        pointer_path.parent.mkdir(parents=True, exist_ok=True)
        pointer_path.write_text(json.dumps(pointer, indent=2) + "\n", encoding="utf-8")

    return pointer
