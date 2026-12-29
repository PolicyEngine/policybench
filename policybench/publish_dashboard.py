"""Publish the dashboard payload as a content-addressed GitHub release asset.

This is the write half of moving generated artifacts out of git history:
``publish_dashboard`` validates the payload, uploads it to a GitHub release,
and writes a small committed pointer file recording the download URL and
sha256. The app's prepare-data step resolves the pointer (and verifies the
hash) when ``app/src/data.json`` is not present in the working tree.

A payload can't prove its own accepted answers: it lists the sets of answers that
models were scored under, not the whole record they come from. So one scored with
several accepted answers is published only with its run folder, whose readings
record and saved answers must give every score in it. With a release's facts, only the
payload that the release froze goes up, under the release's own tag.
"""

from __future__ import annotations

import glob
import hashlib
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path, PureWindowsPath

from policybench.carried_usage import CARRIED_USAGE, USAGE
from policybench.dashboard_schema import assert_valid_dashboard_payload
from policybench.full_run_export import build_country
from policybench.reference_readings import (
    FILENAME,
    PAYLOAD_NAMES,
    run_readings,
    verify_payload_readings,
)
from policybench.release_facts import (
    ReleaseFacts,
    ReleaseFactsError,
    load_release_facts,
)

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


#: What the payload says of the run as a whole. verify_board counts the scores and the
#: cells again; these tables are made again by the export's own code.
TABLES = ("modelStats", "programStats", "heatmap", "failureModes", "globalWeights")
#: What it says of where references come from: the optional lists of the corrected ones
#: and of the ones that the engine's own run doesn't give, each with its reason.
SOURCE_LISTS = ("referenceCorrections", "referenceDifferences")


def _text(value) -> str:
    """``value`` as JSON, which tells 1 from true and from 1.0, and any two floats."""
    return json.dumps(value, sort_keys=True)


def _same_table(published, made) -> bool:
    """Equal, give or take the last bits of a number."""
    if isinstance(made, dict) and isinstance(published, dict):
        return published.keys() == made.keys() and all(
            _same_table(published[k], x) for k, x in made.items()
        )
    if isinstance(made, list) and isinstance(published, list):
        return len(published) == len(made) and all(map(_same_table, published, made))
    if type(made) is float or type(published) is float:
        kinds = {type(made), type(published)}
        return kinds <= {int, float} and math.isclose(
            published, made, rel_tol=1e-12, abs_tol=1e-9
        )
    return type(published) is type(made) and published == made


def _figures(cell: dict) -> dict:
    """What a cell of scenarioPredictions says in numbers and yes or no, without its
    texts. The type counts: false is no 0."""
    return {
        name: (type(value) is bool, value)
        for name, value in cell.items()
        if value is None or isinstance(value, (bool, int, float))
    }


def _other_cells(published: dict, made: dict) -> list[str]:
    """The answers whose figures aren't, to the last digit, the ones ``made`` has."""
    found = []
    for scenario in sorted({*published, *made}):
        one, other = published.get(scenario, {}), made.get(scenario, {})
        for variable in sorted({*one, *other}):
            cells, own = one.get(variable, {}), other.get(variable, {})
            found += [
                f"{scenario}/{variable}/{model}"
                for model in sorted({*cells, *own})
                if model not in cells
                or model not in own
                or _figures(cells[model]) != _figures(own[model])
            ]
    return found


def committed_pointer(facts: str | Path) -> dict | None:
    """The app's dashboard pointer as HEAD has it, in the checkout that holds the
    file ``facts``. None where HEAD has none."""
    asked = ["git", "-C", str(Path(facts).resolve().parent), "--no-optional-locks"]
    shown = subprocess.run(
        [*asked, "show", f"HEAD:{DEFAULT_POINTER_PATH}"], capture_output=True
    )
    return json.loads(shown.stdout) if shown.returncode == 0 else None


def hold_to_release(
    pointer: dict, facts: ReleaseFacts, committed: dict | None, *, dry_run: bool
) -> str | None:
    """Refuse the upload that ``pointer`` describes unless it is the release of
    ``facts``: under its tag, on its own facts and not a rehearsal's, and as the freeze
    wrote it into the ``committed`` pointer. A dry run may go on with a rehearsal's
    facts or without a pointer. Then this returns what it can't show."""
    if pointer["tag"] != facts.release_tag:
        raise PublishError(
            f"The tag is {pointer['tag']}, and this release's facts have "
            f"{facts.release_tag}"
        )
    if facts.rehearsal or committed is None:
        why = (
            "the facts are a rehearsal's"
            if facts.rehearsal
            else f"HEAD has no {DEFAULT_POINTER_PATH}"
        )
        if not dry_run:
            raise PublishError(f"Nothing is uploaded: {why}")
        return f"DRY RUN: {why}, so nothing shows that this is the frozen payload"
    other = [
        name
        for name in sorted({*pointer, *committed})
        if _text(pointer.get(name)) != _text(committed.get(name))
    ]
    if other:
        raise PublishError(
            f"This isn't the payload that the release froze: the committed "
            f"{DEFAULT_POINTER_PATH} has another {', '.join(other)}"
        )
    return None


def read_base(path: str | Path, facts: ReleaseFacts) -> dict:
    """The last release's board at ``path``, once it has the sha256 that this
    release's ``facts`` give as base_sha256."""
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise PublishError(f"Cannot read the last release's board: {exc}") from exc
    found = hashlib.sha256(raw).hexdigest()
    if found != facts.base_sha256:
        raise PublishError(
            f"{path} isn't the last release's board: its sha256 is {found}, and "
            f"this release's facts have {facts.base_sha256}"
        )
    return load_dashboard_json(raw)


def _carrying(bench: dict) -> list[str]:
    """The payload's models whose usage is the last board's."""
    return [r["model"] for r in bench["modelStats"] if r["model"] in CARRIED_USAGE]


def _with_carried_usage(rows: list[dict], base: dict) -> list[dict]:
    """``rows``, with the usage of ``base`` on each model that carries it over."""
    held = {row["model"]: row for row in base["modelStats"]}
    made = []
    for row in rows:
        model = row["model"]
        names, old = CARRIED_USAGE.get(model, ()), held.get(model, {})
        if lost := [name for name in names if name not in old]:
            raise PublishError(f"the last release's board has no {lost} of {model}")
        made.append({**row, **{name: old[name] for name in names}})
    return made


def _usage(row: dict) -> str:
    """What a model's row says of its use, to the last digit."""
    return _text({name: row[name] for name in USAGE if name in row})


def verify_tables(bench: dict, folder: Path, base: dict | None = None) -> None:
    """Refuse a payload whose model, program or heatmap figures, failure modes or
    weights aren't the ones its run's saved files give now, or any answer of which
    has another figure: a reference, a prediction, an error, a mark or a score. So is
    one that says another thing of a household or of where a reference comes from.
    ``base`` is the last release's board of the country, which a payload needs that
    carries a model's usage over."""
    carrying = _carrying(bench)
    if carrying and base is None:
        raise PublishError(
            f"The usage of {carrying} is the last release's. Give that board and this "
            "release's facts (--base-payload, --release-facts)."
        )
    made = json.loads(json.dumps(build_country(folder, provenance=False)[0]))
    if carrying:
        made["modelStats"] = _with_carried_usage(made["modelStats"], base)
    stale = [name for name in TABLES if not _same_table(bench.get(name), made[name])]
    if stale:
        raise PublishError(f"the run gives other figures in {stale}")
    rows = zip(bench["modelStats"], made["modelStats"], strict=True)
    other = [own["model"] for row, own in rows if _usage(row) != _usage(own)]
    if other:
        raise PublishError(f"another cost, token count or latency for {other}")
    other = [name for name in SOURCE_LISTS if bench.get(name) != made.get(name)]
    if other:
        raise PublishError(f"the run's reference sidecar gives another {other}")
    if _text(bench["scenarios"]) != _text(made["scenarios"]):
        raise PublishError("the run gives other facts of a household")
    cells = _other_cells(bench["scenarioPredictions"], made["scenarioPredictions"])
    if cells:
        raise PublishError(
            f"the run gives other figures for {len(cells)} answers: {cells[:5]}"
        )


def verify_scored_run(
    payload: dict, run_dir: str | Path | None, base: dict | None = None
) -> None:
    """Refuse a payload scored with several accepted answers unless its run folder
    proves it: the readings record is the one the reference sidecar names and the one
    the payload shows, a separate count of the saved answers gives every score
    (:mod:`policybench.recount`), and the export makes the same tables of the folder
    again (:func:`verify_tables`). ``run_dir`` holds a folder for each country, and
    ``base`` is the last release's payload.

    A payload scored on its references alone needs no folder. Given one, its run
    must have no record either, or the record was lost on the way to the payload.
    """
    from policybench.recount import verify_board

    if run_dir is not None and not Path(run_dir).is_dir():
        raise PublishError(f"Missing run folder: {run_dir}")
    for country, bench in payload["countries"].items():
        several = any(name in bench for name in PAYLOAD_NAMES)
        if several and run_dir is None:
            raise PublishError(
                f"The {country} payload was scored with several accepted answers. "
                "Give the run folder it was exported from (--run-dir), so its scores "
                "can be counted again before it is published."
            )
        folder = None if run_dir is None else Path(run_dir) / country
        if folder is None or not folder.is_dir():
            if several:
                raise PublishError(f"The run folder has no {country} folder: {folder}")
            continue
        try:
            run_readings(folder)
            verify_payload_readings(bench, folder)
            if not several:
                continue
            if country != "us":
                raise PublishError(
                    f"The {country} payload has several accepted answers, and the "
                    "separate count covers US runs only."
                )
            digest = hashlib.sha256((folder / FILENAME).read_bytes()).hexdigest()
            verify_board(bench, folder, readings_sha256=digest)
            verify_tables(bench, folder, base and base["countries"].get(country))
        except (OSError, KeyError, ValueError) as exc:
            raise PublishError(f"{folder} doesn't prove the payload: {exc}") from exc


def publish_dashboard(
    source: str | Path,
    tag: str,
    *,
    repo: str = DEFAULT_REPO,
    asset_name: str = DEFAULT_ASSET_NAME,
    pointer_output: str | Path | None = DEFAULT_POINTER_PATH,
    run_dir: str | Path | None = None,
    base_payload: str | Path | None = None,
    release_facts: str | Path | None = None,
    dry_run: bool = False,
) -> dict:
    """Validate, upload or verify the asset, and write and return its pointer.

    ``run_dir`` is the run folder the payload was exported from, which a payload
    scored with several accepted answers needs, on a dry run too
    (:func:`verify_scored_run`). ``base_payload`` is the last release's payload, which
    one that carries a model's usage over from it needs, held to the base_sha256 in
    ``release_facts``. With those, only that release's own payload goes up
    (:func:`hold_to_release`).
    """
    if (base_payload is None) != (release_facts is None):
        raise PublishError(
            "The last release's payload and this release's facts go together: "
            "--base-payload and --release-facts"
        )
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
    base = None
    if release_facts is not None:
        try:
            facts = load_release_facts(Path(release_facts))
            committed = committed_pointer(release_facts)
        except (OSError, ReleaseFactsError, ValueError) as exc:
            raise PublishError(f"Cannot read what this release is: {exc}") from exc
        if said := hold_to_release(pointer, facts, committed, dry_run=dry_run):
            print(said, file=sys.stderr)
        base = read_base(base_payload, facts)
    verify_scored_run(payload, run_dir, base)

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
