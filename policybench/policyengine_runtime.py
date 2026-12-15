"""PolicyEngine runtime provenance and model wiring."""

import contextlib
import hashlib
import importlib.util
import json
import os
import platform
import re
import sys
import threading
from functools import lru_cache
from importlib import metadata
from pathlib import Path
from types import ModuleType
from typing import Any

from policybench.redaction import redact

MODEL_PACKAGES = {
    "us": "policyengine-us",
    "uk": "policyengine-uk",
}

# A supervised run computes PolicyEngine provenance once and hands it to its
# per-scenario workers through this file, so a worker that only calls an LLM
# never imports policyengine.
POLICYENGINE_PROVENANCE_ENV = "POLICYBENCH_POLICYENGINE_PROVENANCE"
POLICYENGINE_PROVENANCE_FILENAME = "policyengine_provenance.json"
POLICYENGINE_PROVENANCE_FORMAT_VERSION = 1
# Logged by a worker that could not reuse the file; the supervisor counts it.
POLICYENGINE_PROVENANCE_NOT_REUSED = "PolicyEngine provenance file not reused"
# PolicyEngine distributions a provenance file's fingerprint records. The bundles
# read the metadata of policyengine and the country models and policyengine's
# files; policyengine-core identifies the models' engine.
PROVENANCE_DISTRIBUTIONS = (
    "policyengine",
    "policyengine-core",
    "policyengine-us",
    "policyengine-uk",
)
# policyengine.py's bundled release manifests, relative to its distribution.
# 4.16.1 ships one per country; 6.1.2 ships one bundle manifest that keeps each
# country's release under data_releases.
RELEASE_MANIFEST_PATH = "policyengine/data/release_manifests/{country}.json"
BUNDLE_MANIFEST_PATH = "policyengine/data/bundle/manifest.json"

DATA_PACKAGES = {
    "us": "policyengine-us-data",
    "uk": "policyengine-uk-data",
}

SOURCE_DATA_PROVENANCE = {
    "us": {
        "data_package": "populace-us",
        "default_dataset": "populace_us_2024",
        "default_dataset_uri": (
            "hf://policyengine/populace-us/populace_us_2024.h5"
            "@populace-us-2024-5da5a95-20260611"
        ),
        "certified_data_build_id": "populace-us-2024-5da5a95-20260611",
        "certified_data_artifact_sha256": (
            "f32c2e5e9098bc6540724fdd5debf963af495da4c29b3a7a63fb53c2a4bb5a34"
        ),
    },
    "uk": {
        "data_package": "policyengine-uk-data",
        "data_version": "1.40.4",
        "default_dataset": "enhanced_frs_2023_24",
        "default_dataset_uri": (
            "hf://policyengine/policyengine-uk-data-private/"
            "enhanced_frs_2023_24.h5@1.40.4"
        ),
        "certified_data_build_id": "policyengine-uk-data-1.40.4",
        "data_build_model_version": "2.88.0",
    },
}

UK_TRANSFER_DATASET = {
    "runtime_dataset": "enhanced_cps_2025",
    "runtime_dataset_filename": "enhanced_cps_2025.h5",
    "runtime_dataset_repo": "PolicyEngine/policyengine-uk-data",
    "runtime_dataset_pinned_commit": ("6b1f80e0fdcd7ec149f347b4e0b2ae0081f0ff1b"),
    "runtime_dataset_pinned_url": (
        "https://raw.githubusercontent.com/PolicyEngine/"
        "policyengine-uk-data/6b1f80e0fdcd7ec149f347b4e0b2ae0081f0ff1b/"
        "policyengine_uk_data/storage/enhanced_cps_2025.h5"
    ),
    "runtime_dataset_uri": (
        "policyengine_uk_data/storage/enhanced_cps_2025.h5 from the public "
        "PolicyEngine/policyengine-uk-data repository, pinned to commit "
        "6b1f80e0fdcd7ec149f347b4e0b2ae0081f0ff1b"
    ),
    "runtime_dataset_sha256": (
        "c663daea31b6fb8300f5c4758ccdcd7a227835ad7de90655294392fb95543eec"
    ),
    "runtime_dataset_note": (
        "UK calibrated transfer dataset derived from benchmark-compatible "
        "PolicyEngine US household records. The artifact is checked "
        "into the public PolicyEngine/policyengine-uk-data GitHub "
        "repository at the pinned commit; subsequent commits in that "
        "repository may rebuild the file. It is not native UK survey "
        "microdata, enhanced FRS, or population-representative."
    ),
}


# policyengine/provenance/manifest.py is executed from its file under this
# private name so the bundled release manifest can be checked with
# policyengine's own model without running policyengine/__init__.py.
MANIFEST_SCHEMA_MODULE = "_policybench_policyengine_manifest"
MANIFEST_SCHEMA_PATH = "policyengine/provenance/manifest.py"
_MANIFEST_SCHEMA_LOCK = threading.Lock()

UNBUNDLED_COMPATIBILITY_BASIS = "installed_model_package_not_policyengine_py_bundle"
UNBUNDLED_CERTIFIED_BY = (
    "installed model package; no matching policyengine.py bundle manifest"
)


@lru_cache(maxsize=None)
def policyengine_release_bundle(country: str) -> dict[str, Any]:
    """Return PolicyEngine runtime metadata for the installed model package.

    policyengine.py bundles identify certified model/data combinations. PolicyBench
    can also run against newer installed model-package releases before a matching
    policyengine.py bundle exists, so the metadata keeps both the bundle version
    and the installed version explicit instead of rejecting the run.

    The installed model matches the bundle when policyengine.py ships a release
    manifest for the country and pins the installed model version. Everything is
    read from installed package metadata and files, and ``policyengine`` itself is
    never imported: its ``__init__`` builds the country models, and the UK model
    fetches a data release manifest from Hugging Face that fails without
    HUGGING_FACE_TOKEN. The result is therefore the same on every call and in
    every process, whatever POLICYENGINE_SKIP_COUNTRY_IMPORTS or
    HUGGING_FACE_TOKEN are set to.
    """
    country = country.lower()
    installed_policyengine_version = _package_version_or_none("policyengine")
    model_package_name = MODEL_PACKAGES[country]
    installed_model_version = metadata.version(model_package_name)
    installed_model_direct_url = _package_direct_url_or_none(model_package_name)
    bundled_model_version = _bundled_model_version_from_policyengine_metadata(
        country,
        model_package_name,
    )
    raw_manifest = _load_raw_policyengine_manifest(country)
    model_matches_bundle = (
        raw_manifest is not None and installed_model_version == bundled_model_version
    )
    if model_matches_bundle:
        _validate_bundled_manifest(
            raw_manifest,
            country=country,
            model_package_name=model_package_name,
            model_version=installed_model_version,
        )
    return _policyengine_bundle_metadata(
        country=country,
        installed_policyengine_version=installed_policyengine_version,
        model_package_name=model_package_name,
        installed_model_version=installed_model_version,
        installed_model_direct_url=installed_model_direct_url,
        bundled_model_version=bundled_model_version,
        raw_manifest=raw_manifest,
        model_matches_bundle=model_matches_bundle,
    )


def _bundled_model_version_from_policyengine_metadata(
    country: str,
    model_package_name: str,
) -> str | None:
    """Read the model version pinned by policyengine.py without importing it."""
    try:
        requires_dist = metadata.metadata("policyengine").get_all("Requires-Dist") or []
    except metadata.PackageNotFoundError:
        return None

    pattern = re.compile(
        rf"^{re.escape(model_package_name)}==([^;]+); extra == [\"']{country}[\"']"
    )
    for requirement in requires_dist:
        match = pattern.match(requirement)
        if match:
            return match.group(1)
    return None


def _package_version_or_none(package_name: str) -> str | None:
    try:
        return metadata.version(package_name)
    except metadata.PackageNotFoundError:
        return None


def _package_direct_url_or_none(package_name: str) -> dict[str, Any] | None:
    try:
        direct_url = metadata.distribution(package_name).read_text("direct_url.json")
    except metadata.PackageNotFoundError:
        return None
    if not direct_url:
        return None
    try:
        return redact(json.loads(direct_url))
    except json.JSONDecodeError:
        return {"raw": redact(direct_url)}


def _policyengine_package_file(relative_path: str) -> Path | None:
    """Locate a file of the installed policyengine distribution without importing it.

    ``relative_path`` is relative to the distribution, like the ``*_PATH``
    constants above.
    """
    try:
        distribution = metadata.distribution("policyengine")
    except metadata.PackageNotFoundError:
        return None
    return Path(distribution.locate_file(relative_path))


def _load_raw_policyengine_manifest(country: str) -> dict[str, Any] | None:
    """Read the bundled release manifest the way policyengine's
    ``get_release_manifest`` does, without importing policyengine.

    policyengine.py 4.x ships one release manifest per country. 6.x ships one
    bundle manifest that keeps each country's release under ``data_releases``
    and extra named datasets under ``dataset_overlays``, which are merged in.
    """
    release_path = _policyengine_package_file(
        RELEASE_MANIFEST_PATH.format(country=country)
    )
    if release_path is not None and release_path.is_file():
        return json.loads(release_path.read_text(encoding="utf-8"))
    bundle_path = _policyengine_package_file(BUNDLE_MANIFEST_PATH)
    if bundle_path is None or not bundle_path.is_file():
        return None
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    release = (bundle.get("data_releases") or {}).get(country)
    if not isinstance(release, dict):
        return None
    return _with_dataset_overlays(country, release, bundle)


def _with_dataset_overlays(
    country: str, release: dict[str, Any], bundle: dict[str, Any]
) -> dict[str, Any]:
    """Merge ``dataset_overlays`` in as policyengine 6.x does.

    Overlays only add datasets. One that names the default dataset or a certified
    dataset makes the bundle invalid, and policyengine raises, so this does too,
    whether or not the installed model matches the bundle.
    """
    overlays = (bundle.get("dataset_overlays") or {}).get(country) or {}
    if not overlays:
        return release
    datasets = dict(release.get("datasets") or {})
    for name, reference in overlays.items():
        if name == release.get("default_dataset") or name in datasets:
            raise ValueError(
                f"policyengine.py's bundle manifest overlays dataset {name!r} for "
                f"{country} over a certified dataset; overlays may only add datasets."
            )
        datasets[name] = reference
    return {**release, "datasets": datasets}


def _loaded_policyengine_modules() -> set[str]:
    return {
        name
        for name in sys.modules
        if name == "policyengine" or name.startswith("policyengine.")
    }


def _policyengine_manifest_schema() -> ModuleType:
    """Return policyengine's release-manifest models, loaded without its package.

    Importing ``policyengine.provenance.manifest`` by name runs
    ``policyengine/__init__.py`` first. The module itself needs only the standard
    library, requests and pydantic at import time, so executing its file under a
    private name yields the same pydantic models with none of the package's
    import side effects. A policyengine release whose manifest module starts
    importing the package raises here instead of silently reintroducing them.
    """
    with _MANIFEST_SCHEMA_LOCK:
        return _load_policyengine_manifest_schema()


@lru_cache(maxsize=1)
def _load_policyengine_manifest_schema() -> ModuleType:
    module_path = _policyengine_package_file(MANIFEST_SCHEMA_PATH)
    if module_path is None or not module_path.is_file():
        raise RuntimeError(
            "Cannot validate the policyengine.py release manifest: the installed "
            f"policyengine has no provenance/manifest.py (looked at {module_path})."
        )
    spec = importlib.util.spec_from_file_location(MANIFEST_SCHEMA_MODULE, module_path)
    module = importlib.util.module_from_spec(spec)
    already_loaded = _loaded_policyengine_modules()
    sys.modules[MANIFEST_SCHEMA_MODULE] = module
    try:
        spec.loader.exec_module(module)
        newly_loaded = _loaded_policyengine_modules() - already_loaded
        if newly_loaded:
            raise RuntimeError(
                f"{module_path} imported {sorted(newly_loaded)} when loaded on "
                "its own, so it can no longer be used without running "
                "policyengine/__init__.py."
            )
    except BaseException:
        sys.modules.pop(MANIFEST_SCHEMA_MODULE, None)
        raise
    return module


def _validate_bundled_manifest(
    raw_manifest: dict[str, Any],
    *,
    country: str,
    model_package_name: str,
    model_version: str,
) -> None:
    """Refuse a bundled manifest that is invalid or bundles a different model.

    The manifest is validated with policyengine's own ``CountryReleaseManifest``
    model, and it has to name the country, model package and model version that
    policyengine.py pins, including in its data certification when it has one.
    A policyengine release that fails either check cannot be recorded as a
    matching bundle or as having no manifest, so this raises.
    """
    schema = _policyengine_manifest_schema()
    manifest = schema.CountryReleaseManifest.model_validate(raw_manifest)
    certification = manifest.certification
    named = {
        "country_id": manifest.country_id,
        "model_package": manifest.model_package.name,
        "model_version": manifest.model_package.version,
        "certified_for_model_version": (
            certification.certified_for_model_version
            if certification is not None
            else model_version
        ),
    }
    pinned = {
        "country_id": country,
        "model_package": model_package_name,
        "model_version": model_version,
        "certified_for_model_version": model_version,
    }
    if named != pinned:
        raise ValueError(
            f"policyengine.py's bundled {country} release manifest names {named}, "
            f"but its package metadata pins {pinned}. Refusing to record "
            "contradictory PolicyEngine provenance."
        )


def _default_dataset_uri_from_raw_manifest(raw_manifest: dict[str, Any]) -> str | None:
    """Resolve the default dataset like ``CountryReleaseManifest.default_dataset_uri``.

    policyengine resolves a dataset missing from the bundled manifest from disk
    (6.x) or from the data release manifest on Hugging Face. That case returns
    None here instead of guessing or making a network request from provenance
    code.
    """
    default_dataset = raw_manifest.get("default_dataset")
    certified_artifact = raw_manifest.get("certified_data_artifact")
    if certified_artifact and certified_artifact.get("dataset") == default_dataset:
        return certified_artifact.get("uri")
    return _dataset_uri_from_raw_manifest(raw_manifest, default_dataset)


def _dataset_uri_from_raw_manifest(
    raw_manifest: dict[str, Any], dataset: str | None
) -> str | None:
    """Resolve a bundled dataset name like policyengine's resolve_dataset_reference."""
    if not dataset:
        return None
    if "://" in dataset:
        return dataset
    reference = (raw_manifest.get("datasets") or {}).get(dataset)
    if not reference or not reference.get("path"):
        return None
    data_package = raw_manifest.get("data_package") or {}
    repo_id = reference.get("repo_id") or data_package.get("repo_id")
    revision = (
        reference.get("revision")
        or data_package.get("release_manifest_revision")
        or data_package.get("version")
    )
    if not repo_id or not revision:
        return None
    return f"hf://{repo_id}/{reference['path']}@{revision}"


def _policyengine_bundle_metadata(
    *,
    country: str,
    installed_policyengine_version: str | None,
    model_package_name: str,
    installed_model_version: str,
    installed_model_direct_url: dict[str, Any] | None,
    bundled_model_version: str | None,
    raw_manifest: dict[str, Any] | None,
    model_matches_bundle: bool,
) -> dict[str, Any]:
    """Build runtime metadata from the bundled manifest, whether or not it matches.

    Only ``model_version_source``, ``model_matches_policyengine_bundle``,
    ``compatibility_basis`` and ``certified_by`` depend on whether the installed
    model is the one policyengine.py bundles. The data fields come from the
    bundled manifest either way, so an installed model newer than policyengine.py
    keeps the bundle's data provenance.
    """
    data_package = (raw_manifest or {}).get("data_package") or {}
    certification = (raw_manifest or {}).get("certification") or {}
    certified_artifact = (raw_manifest or {}).get("certified_data_artifact") or {}
    source_data = SOURCE_DATA_PROVENANCE[country]
    return {
        "bundle_id": (raw_manifest or {}).get("bundle_id"),
        "country_id": country,
        "policyengine_version": installed_policyengine_version,
        "bundled_policyengine_version": (raw_manifest or {}).get(
            "policyengine_version"
        ),
        "model_package": model_package_name,
        "model_version": installed_model_version,
        "model_direct_url": installed_model_direct_url,
        "bundled_model_version": bundled_model_version,
        "model_version_source": "policyengine.py bundle"
        if model_matches_bundle
        else "installed package",
        "model_matches_policyengine_bundle": model_matches_bundle,
        "data_package": data_package.get(
            "name", source_data.get("data_package", DATA_PACKAGES[country])
        ),
        "data_version": data_package.get("version", source_data.get("data_version")),
        "default_dataset": (raw_manifest or {}).get(
            "default_dataset", source_data.get("default_dataset")
        ),
        "default_dataset_uri": _default_dataset_uri_from_raw_manifest(raw_manifest)
        if raw_manifest
        else source_data.get("default_dataset_uri"),
        "certified_data_build_id": certification.get("data_build_id")
        or certified_artifact.get("build_id")
        or source_data.get("certified_data_build_id"),
        "certified_data_artifact_sha256": certified_artifact.get("sha256")
        or source_data.get("certified_data_artifact_sha256"),
        "data_build_model_version": certification.get("built_with_model_version")
        or source_data.get("data_build_model_version"),
        "data_build_model_git_sha": certification.get("built_with_model_git_sha"),
        "data_build_fingerprint": certification.get("data_build_fingerprint"),
        "compatibility_basis": certification.get("compatibility_basis")
        if model_matches_bundle
        else UNBUNDLED_COMPATIBILITY_BASIS,
        "bundled_compatibility_basis": certification.get("compatibility_basis"),
        "certified_by": certification.get("certified_by")
        if model_matches_bundle
        else UNBUNDLED_CERTIFIED_BY,
        "bundled_certified_by": certification.get("certified_by"),
    }


def get_us_situation_simulation_class():
    """Return the PE-US situation Simulation class and record runtime metadata."""
    policyengine_release_bundle("us")
    from policyengine_us import Simulation

    return Simulation


@lru_cache(maxsize=1)
def materialize_certified_us_dataset() -> str:
    """Download and return the policyengine.py-certified US dataset path.

    ``policyengine_us.Microsimulation()`` defaults to the country package's
    own dataset, silently ignoring the dataset the installed policyengine.py
    bundle certifies (Microcosm as of 4.16.1). Resolve the
    bundle's ``hf://org/repo/file[@rev]`` URI explicitly and fail loudly on
    any error — a quiet fallback here would put the wrong population under
    every weight, sample, and reference output.
    """
    bundle = policyengine_release_bundle("us")
    uri = bundle.get("default_dataset_uri") or ""
    if not uri.startswith("hf://"):
        raise RuntimeError(
            f"Cannot resolve certified US dataset: unexpected URI {uri!r} "
            f"in the policyengine bundle ({bundle.get('bundle_id')})"
        )
    spec, _, revision = uri.removeprefix("hf://").partition("@")
    org, repo, filename = spec.split("/", 2)
    from huggingface_hub import hf_hub_download
    from huggingface_hub.errors import RepositoryNotFoundError

    kwargs = {
        "repo_id": f"{org}/{repo}",
        "filename": filename,
        "revision": revision or None,
        # None lets the Hub discover a login from its cache or other variables.
        "token": os.environ.get("HUGGING_FACE_TOKEN") or False,
    }
    try:
        # Microcosm lives in a dataset-type repo; older artifacts were
        # model-type. Mirror policyengine 4.16's retry order.
        return hf_hub_download(repo_type="dataset", **kwargs)
    except RepositoryNotFoundError:
        return hf_hub_download(**kwargs)


def make_us_microsimulation(**kwargs):
    """Create a PE-US Microsimulation on the certified dataset."""
    from policyengine_us import Microsimulation

    if "dataset" not in kwargs:
        kwargs["dataset"] = materialize_certified_us_dataset()
    sim = Microsimulation(**kwargs)
    sim.policyengine_bundle = {
        **policyengine_release_bundle("us"),
        "runtime_dataset": str(kwargs.get("dataset")),
        "managed_by": "policybench via installed PolicyEngine packages",
    }
    return sim


def policyengine_bundles_for_countries(countries: set[str] | list[str]) -> dict:
    """Return PolicyEngine runtime metadata keyed by country."""
    bundles = {}
    for country in sorted({country.lower() for country in countries}):
        bundle = policyengine_release_bundle(country).copy()
        if country == "uk":
            bundle.update(UK_TRANSFER_DATASET)
            bundle["default_dataset"] = UK_TRANSFER_DATASET["runtime_dataset"]
            bundle["default_dataset_uri"] = UK_TRANSFER_DATASET["runtime_dataset_uri"]
        bundles[country] = bundle
    return bundles


def _sha256_or_none(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


# Hashed at import, so a fingerprint describes the code this process runs even
# if the file on disk changes afterwards.
_RUNTIME_SOURCE_SHA256 = _sha256_or_none(Path(__file__))


def _distribution_inputs(name: str) -> dict[str, Any]:
    try:
        metadata_text = metadata.distribution(name).read_text("METADATA")
    except metadata.PackageNotFoundError:
        metadata_text = None
    return {
        "version": _package_version_or_none(name),
        "direct_url": _package_direct_url_or_none(name),
        "metadata_sha256": (
            hashlib.sha256(metadata_text.encode("utf-8")).hexdigest()
            if metadata_text is not None
            else None
        ),
    }


def _packaged_file_sha256(distribution: Any, relative_path: str) -> str | None:
    if distribution is None:
        return None
    return _sha256_or_none(Path(distribution.locate_file(relative_path)))


def policyengine_provenance_inputs() -> dict[str, Any]:
    """Fingerprint the environment ``policyengine_bundles_for_countries`` sees.

    Reads package metadata and files only; importing policyengine is the cost
    this exists to avoid. Recorded directly: each PolicyEngine package's
    version, install URL and METADATA; the hash of each release manifest file,
    in either layout policyengine.py ships (one file per country, or one bundle
    manifest holding every country's release), with None for each file the
    installed layout lacks; and this module. Environment variables are not
    inputs: the bundles never import policyengine, so
    POLICYENGINE_SKIP_COUNTRY_IMPORTS and HUGGING_FACE_TOKEN cannot change
    them. The environment holding everything else (pydantic, requests, ...) is
    identified by ``sys.prefix``, though an in-place upgrade of those packages
    is not detected. A provenance file is
    reused only when its recorded fingerprint equals the reader's, so a
    worker whose environment differs from the writer's recomputes instead.
    """
    try:
        policyengine_distribution = metadata.distribution("policyengine")
    except metadata.PackageNotFoundError:
        policyengine_distribution = None
    release_manifests = {
        country: _packaged_file_sha256(
            policyengine_distribution, RELEASE_MANIFEST_PATH.format(country=country)
        )
        for country in sorted(MODEL_PACKAGES)
    }
    return {
        "python_version": platform.python_version(),
        "python_prefix": sys.prefix,
        "distributions": {
            name: _distribution_inputs(name) for name in PROVENANCE_DISTRIBUTIONS
        },
        "release_manifest_sha256": release_manifests,
        "bundle_manifest_sha256": _packaged_file_sha256(
            policyengine_distribution, BUNDLE_MANIFEST_PATH
        ),
        "policyengine_runtime_sha256": _RUNTIME_SOURCE_SHA256,
    }


def _editable_provenance_distributions() -> list[str]:
    """Editable installs change source without changing their fingerprint."""
    editable = []
    for name in PROVENANCE_DISTRIBUTIONS:
        direct_url = _package_direct_url_or_none(name) or {}
        if (direct_url.get("dir_info") or {}).get("editable"):
            editable.append(name)
    return editable


def _provenance_warning(message: str) -> None:
    print(message, file=sys.stderr)


def write_policyengine_provenance(
    path: str | Path, countries: set[str] | list[str]
) -> bool:
    """Compute PolicyEngine bundles once and write them for workers to reuse.

    Returns True only when the written file reproduces the computation
    exactly. Otherwise no file is left at ``path`` and False is returned, so
    callers leave workers to compute provenance themselves.
    """
    path = Path(path)
    editable = _editable_provenance_distributions()
    if editable:
        path.unlink(missing_ok=True)
        _provenance_warning(
            f"PolicyEngine provenance file {path} not written: editable install "
            f"of {', '.join(editable)}; workers will compute it themselves."
        )
        return False
    bundles = policyengine_bundles_for_countries(countries)
    payload = {
        "format_version": POLICYENGINE_PROVENANCE_FORMAT_VERSION,
        "inputs": policyengine_provenance_inputs(),
        "policyengine_bundles": bundles,
    }
    # Replace atomically: a worker left running by an earlier supervisor may
    # read this file while a restarted supervisor rewrites it.
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path.write_text(
            json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8"
        )
        os.replace(tmp_path, path)
    except OSError as error:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        _provenance_warning(
            f"PolicyEngine provenance file {path} not written "
            f"({type(error).__name__}); workers will compute it themselves."
        )
        return False
    reread, reason = _read_policyengine_provenance(path, sorted(bundles))
    if reread != bundles:
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
        _provenance_warning(
            f"PolicyEngine provenance file {path} removed: "
            f"{reason or 'it does not round-trip exactly'}; workers will "
            "compute it themselves."
        )
        return False
    return True


def _read_policyengine_provenance(
    path: Path, countries: list[str]
) -> tuple[dict | None, str | None]:
    """Return (bundles, None) from a reusable file, else (None, reason)."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return None, f"could not read it ({type(error).__name__})"
    if not isinstance(payload, dict):
        return None, "it is not a JSON object"
    if payload.get("format_version") != POLICYENGINE_PROVENANCE_FORMAT_VERSION:
        return None, f"format_version {payload.get('format_version')!r} differs"
    if payload.get("inputs") != policyengine_provenance_inputs():
        return None, "it was written for different PolicyEngine packages or code"
    stored = payload.get("policyengine_bundles")
    if not isinstance(stored, dict):
        return None, "it has no policyengine_bundles object"
    missing = [country for country in countries if country not in stored]
    if missing:
        return None, f"it has no bundle for {', '.join(missing)}"
    return {country: stored[country] for country in countries}, None


def resolve_policyengine_bundles(
    countries: set[str] | list[str], env: dict | None = None
) -> dict:
    """Return ``policyengine_bundles_for_countries(countries)``, cheaply if possible.

    When ``POLICYBENCH_POLICYENGINE_PROVENANCE`` names a file that
    ``write_policyengine_provenance`` wrote under the same fingerprint, its
    bundles are returned without importing policyengine. In every other case
    (unset, unreadable, fingerprint mismatch, or a missing country) the
    bundles are computed in this process, as they were before the file
    existed.
    """
    source = os.environ if env is None else env
    path = source.get(POLICYENGINE_PROVENANCE_ENV)
    if path:
        wanted = sorted({country.lower() for country in countries})
        bundles, reason = _read_policyengine_provenance(Path(path), wanted)
        if bundles is not None:
            return bundles
        _provenance_warning(
            f"{POLICYENGINE_PROVENANCE_NOT_REUSED} ({path}): {reason}; "
            "computing it in this process."
        )
    return policyengine_bundles_for_countries(countries)


def runtime_metadata_for_country(
    country: str,
    *,
    source_dataset_path: str | Path | None = None,
) -> dict:
    """Build serializable runtime provenance for benchmark artifacts."""
    country = country.lower()
    metadata = {
        "policyengine_bundles": policyengine_bundles_for_countries({country}),
    }
    if source_dataset_path is not None:
        metadata["source_dataset_path"] = str(Path(source_dataset_path))
    return metadata


def get_uk_single_year_dataset_class():
    """Return the PE-UK single-year dataset class and record runtime metadata."""
    policyengine_release_bundle("uk")
    from policyengine_uk.data import UKSingleYearDataset

    return UKSingleYearDataset


def get_uk_situation_simulation_class():
    """Return the PE-UK situation Simulation class and record runtime metadata."""
    policyengine_release_bundle("uk")
    from policyengine_uk import Simulation

    return Simulation


def make_uk_transfer_microsimulation(dataset_path: str | Path):
    """Create a PE-UK Microsimulation for PolicyBench's public transfer data.

    policyengine.py managed datasets do not yet identify the public UK transfer
    dataset that PolicyBench uses at runtime.
    PolicyBench's public UK path deliberately uses a local calibrated transfer
    artifact, so we validate the model bundle and attach provenance explicitly.
    """
    from policyengine_uk import Microsimulation

    dataset_path = Path(dataset_path)
    UKSingleYearDataset = get_uk_single_year_dataset_class()
    dataset = UKSingleYearDataset(file_path=str(dataset_path))
    sim = Microsimulation(dataset=dataset)
    sim.policyengine_bundle = {
        **policyengine_bundles_for_countries({"uk"})["uk"],
        "runtime_dataset": dataset_path.stem,
        "runtime_dataset_source": str(dataset_path),
        "managed_by": "policybench via installed PolicyEngine packages",
    }
    return sim
