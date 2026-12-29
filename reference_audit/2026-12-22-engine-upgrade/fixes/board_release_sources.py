"""What an unlisted-input sweep of this release rests on outside its fix folder.

The sweep runs ``sources`` before it reads a saved household. The references and the
exclusions have to be the ones this folder's build wrote, the installed engine and core
the ones that build ran on, and every file it pins the same bytes. What ``sources``
returns goes into each saved household, so a resumed sweep reuses none from another
build, engine or file. It loads no engine.
"""

import hashlib
import json
from importlib.metadata import version
from pathlib import Path

import policybench

ROOT = Path(policybench.__file__).resolve().parents[1]
AUDIT = "reference_audit/2026-12-22-engine-upgrade"


def sources(
    meta: dict, swept: dict[str, str | None], root: Path = ROOT
) -> dict[str, str]:
    """The files' hashes. ``swept`` holds those of the files the sweep has read, None
    for a file that isn't there."""
    build = root / AUDIT / "reference-build/reference_outputs.csv.meta.json"
    raw = build.read_bytes()
    if json.loads(raw) != meta:
        raise ValueError(f"the references being swept aren't the ones {build} is about")
    record = build.with_name("reference_exclusions.json").read_bytes()
    if swept["reference_sha256"] != meta["reference_csv_sha256"]:
        raise ValueError("the reference_outputs.csv being swept isn't the build's")
    if swept["exclusions_sha256"] != hashlib.sha256(record).hexdigest():
        raise ValueError("the reference_exclusions.json being swept isn't the build's")
    revision = meta["revisions"][-1]
    provenance = revision["provenance"]
    for package, built in (
        (
            "policyengine-us",
            revision["engine_version"].removeprefix("policyengine-us "),
        ),
        ("policyengine-core", provenance["policyengine_core"]),
    ):
        if version(package) != built:
            raise ValueError(
                f"{package} {version(package)} is installed, and the references were "
                f"built on {built}"
            )
    files = {
        f"{AUDIT}/scripts/build_references_upgrade.py": provenance["builder_sha256"],
        f"{AUDIT}/scripts/board_exclusions.py": provenance["importer_sha256"],
        provenance["harness"]: provenance["harness_sha256"],
        **{entry["path"]: entry["sha256"] for entry in revision["fix_modules"]},
    }
    for path, pinned in files.items():
        if hashlib.sha256((root / path).read_bytes()).hexdigest() != pinned:
            raise ValueError(f"{path} differs from the reference build")
    return {"reference_build_sha256": hashlib.sha256(raw).hexdigest(), **files}
