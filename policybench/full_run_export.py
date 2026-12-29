"""Export full-run analysis and frontend payloads."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Sequence

import pandas as pd

from policybench.analysis import (
    analyze_no_tools,
    build_dashboard_payload,
    build_scenario_prompt_map,
    export_analysis,
    reference_prompt_variables,
    refuse_reasoning_effort_override,
)
from policybench.annotation_taxonomy import (
    validate_failure_source,
    validate_failure_subtype,
)
from policybench.dashboard_schema import (
    dump_country_payload,
    dump_dashboard_payload,
)
from policybench.reference_exclusions import (
    exclusions_path_for,
    load_reference_exclusions,
    read_reference_csv,
    split_reference,
)
from policybench.reference_readings import reference_sidecar, run_readings
from policybench.reference_record import (
    ANOTHER_REASON,
    FROM_ENGINE,
    FROM_WHOLE_DOLLARS,
    references_by_source,
)
from policybench.saved_csv import read_csv, refuse_blank_ids
from policybench.spec import DEFAULT_PROGRAM_SET, get_output_ids, output_group_id


class ReferenceProvenanceError(ValueError):
    """Reference-output provenance is unavailable for a dashboard export."""


PREDICTION_KEY_DTYPES = dict.fromkeys(("model", "scenario_id", "variable"), "string")
# What a judge's note was written about, in the words the judge was given. In a run
# whose questions can have several accepted answers, the annotation files name the
# reference the judge read and, where a miss was judged against another accepted
# answer, that answer (empty text means the reference). A case note names each miss it
# was written about with the value that one was judged against, as JSON (empty text
# means the question had one accepted answer).
JUDGED_REFERENCE = "judged_reference"
SCORED_AGAINST = "scored_against"
CASE_JUDGED_REFERENCE = "case_judged_reference"
CASE_SCORED_AGAINST = "case_scored_against"
ROW_VALUE_COLUMNS = (JUDGED_REFERENCE, SCORED_AGAINST)
CASE_VALUE_COLUMNS = (CASE_JUDGED_REFERENCE, CASE_SCORED_AGAINST)


_REQUIRED_REFERENCE_BUNDLE_FIELDS = (
    "model_package",
    "model_version",
    "data_package",
    "data_version",
    "default_dataset",
    "default_dataset_uri",
)


def _canonical_output_ids(country: str, program_set: str | None = None) -> set[str]:
    return set(get_output_ids(country, program_set or "headline"))


def _filter_to_canonical_outputs(
    frame: pd.DataFrame, country: str, program_set: str | None = None
) -> pd.DataFrame:
    """Drop source-run rows outside the run's output set (the headline set
    unless the run names another, such as the internal ``uk_audit`` set)."""
    if frame.empty or "variable" not in frame.columns:
        return frame
    canonical = _canonical_output_ids(country, program_set)
    return frame[frame["variable"].map(output_group_id).isin(canonical)].reset_index(
        drop=True
    )


def validate_unique_prediction_rows(
    predictions: pd.DataFrame, *, per_run: bool = False
) -> None:
    """Refuse a second answer to a question, and one that doesn't name its own."""
    refuse_blank_ids(predictions)
    prediction_key = list(PREDICTION_KEY_DTYPES)
    if per_run:
        prediction_key.insert(0, "run_id")
    if predictions.duplicated(prediction_key).any():
        raise ValueError(f"Duplicate prediction rows for {', '.join(prediction_key)}")


def _model_prediction_files(country_dir: Path) -> list[Path]:
    """Ignore directories but fail before a broken shard can drop a model."""
    files = []
    for path in sorted((country_dir / "by_model").glob("*.csv")):
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError(f"Expected a regular prediction file at {path}")
        files.append(path)
    return files


def load_predictions(
    country_dir: Path, *, allow_repeated_combined: bool = False, save: bool = False
) -> pd.DataFrame:
    """Prefer per-model CSVs. Only an audit can use a combined file of repeats.

    With ``save``, which an export asks for, the per-model files are also written out
    as one, predictions.csv, in place of any there.
    """
    by_model_dir = country_dir / "by_model"
    files = _model_prediction_files(country_dir)
    predictions_path = country_dir / "predictions.csv"
    compressed_predictions_path = country_dir / "predictions.csv.gz"
    if files:
        predictions = pd.concat(
            (
                read_csv(path, dtype=PREDICTION_KEY_DTYPES, low_memory=False)
                for path in files
            ),
            ignore_index=True,
        )
        validate_unique_prediction_rows(predictions)
        if save:
            predictions.to_csv(predictions_path, index=False)
        return predictions
    for path in (predictions_path, compressed_predictions_path):
        if path.exists():
            predictions = refuse_blank_ids(
                read_csv(path, dtype=PREDICTION_KEY_DTYPES, low_memory=False)
            )
            if not allow_repeated_combined:
                validate_unique_prediction_rows(predictions)
            return predictions
    raise FileNotFoundError(
        f"Expected at least one CSV in {by_model_dir}, {predictions_path}, "
        f"or {compressed_predictions_path}."
    )


def _read_notes(path: Path, value_columns: Sequence[str]) -> pd.DataFrame:
    """An annotation file, with its ``value_columns``, if any, as the cells' own text:
    an empty cell stays empty text, and no word is read as a missing value."""
    texts = dict.fromkeys(value_columns, str)
    return refuse_blank_ids(
        read_csv(path, dtype=PREDICTION_KEY_DTYPES, converters=texts)
    )


def _with_value_columns(
    notes: pd.DataFrame, columns: list[str], value_columns: Sequence[str]
) -> pd.DataFrame:
    """``columns`` of ``notes``, and those of ``value_columns`` some file has. A note
    from a file without one names no value."""
    held = [name for name in value_columns if name in notes.columns]
    notes = notes[[*columns, *held]].copy()
    notes[held] = notes[held].fillna("")
    return notes


def load_annotations(country_dir: Path) -> pd.DataFrame:
    """Load optional prediction annotations for a country run.

    Where a file says which value each note is about (``ROW_VALUE_COLUMNS``), the
    table keeps it as text: a run with several accepted answers shows a note only
    beside an answer scored on that value. Files without those columns give a table
    without them.
    """
    country = country_dir.name
    annotations_dir = country_dir.parent / "annotations"
    committed_annotations_dir = Path("annotations") / country_dir.parent.name
    files = sorted(annotations_dir.glob(f"{country}_*_annotations.csv"))
    if not files:
        files = sorted(committed_annotations_dir.glob(f"{country}_*_annotations.csv"))
    annotation_columns = [
        "model",
        "scenario_id",
        "variable",
        "annotation",
        "failure_source",
        "failure_subtype",
    ]
    if not files:
        return pd.DataFrame(columns=annotation_columns)

    annotations = pd.concat(
        (_read_notes(path, ROW_VALUE_COLUMNS) for path in files),
        ignore_index=True,
    )
    required = set(annotation_columns)
    missing = required - set(annotations.columns)
    if missing:
        missing_text = ", ".join(sorted(missing))
        raise ValueError(f"Annotation files missing columns: {missing_text}")

    annotations = _with_value_columns(
        annotations, annotation_columns, ROW_VALUE_COLUMNS
    )
    annotations = annotations[
        annotations["annotation"].astype("string").fillna("").str.strip() != ""
    ]
    annotations["failure_source"] = annotations["failure_source"].map(
        validate_failure_source
    )
    annotations["failure_subtype"] = annotations["failure_subtype"].map(
        validate_failure_subtype
    )
    duplicate_keys = annotations.duplicated(
        ["model", "scenario_id", "variable"],
        keep=False,
    )
    if duplicate_keys.any():
        duplicates = annotations.loc[
            duplicate_keys, ["model", "scenario_id", "variable"]
        ].drop_duplicates()
        raise ValueError(
            "Duplicate annotations for prediction rows: "
            f"{duplicates.to_dict(orient='records')[:5]}"
        )
    return annotations


def load_case_annotations(country_dir: Path) -> pd.DataFrame:
    """Load optional grouped annotations for country scenario-output cases, with the
    values each note is about where a file says so (``CASE_VALUE_COLUMNS``)."""
    country = country_dir.name
    annotations_dir = country_dir.parent / "annotations"
    committed_annotations_dir = Path("annotations") / country_dir.parent.name
    files = sorted(annotations_dir.glob(f"{country}_case_notes.csv"))
    if not files:
        files = sorted(committed_annotations_dir.glob(f"{country}_case_notes.csv"))
    case_annotation_columns = [
        "scenario_id",
        "variable",
        "case_annotation",
        "case_failure_sources",
        "case_failure_subtypes",
    ]
    if not files:
        return pd.DataFrame(columns=case_annotation_columns)

    case_annotations = pd.concat(
        (_read_notes(path, CASE_VALUE_COLUMNS) for path in files),
        ignore_index=True,
    )
    required = set(case_annotation_columns)
    missing = required - set(case_annotations.columns)
    if missing:
        missing_text = ", ".join(sorted(missing))
        raise ValueError(f"Case annotation files missing columns: {missing_text}")

    case_annotations = _with_value_columns(
        case_annotations, case_annotation_columns, CASE_VALUE_COLUMNS
    )
    case_annotations = case_annotations[
        case_annotations["case_annotation"].astype("string").fillna("").str.strip()
        != ""
    ]
    duplicate_keys = case_annotations.duplicated(
        ["scenario_id", "variable"],
        keep=False,
    )
    if duplicate_keys.any():
        duplicates = case_annotations.loc[
            duplicate_keys, ["scenario_id", "variable"]
        ].drop_duplicates()
        raise ValueError(
            "Duplicate case annotations for scenario-output rows: "
            f"{duplicates.to_dict(orient='records')[:5]}"
        )
    return case_annotations


def load_case_reference_explanations(country_dir: Path) -> pd.DataFrame:
    """Load optional written 'reference computation' narratives for each case.

    These are agent-generated narratives describing how PolicyEngine derived
    the truth value for each ``(scenario_id, variable)`` case. The same text
    applies to every model on that case — it's about the reference, not the
    prediction.
    """
    country = country_dir.name
    annotations_dir = country_dir.parent / "annotations"
    committed_annotations_dir = Path("annotations") / country_dir.parent.name
    filename = f"{country}_case_reference_explanations.csv"
    files = sorted(annotations_dir.glob(filename))
    if not files:
        files = sorted(committed_annotations_dir.glob(filename))
    columns = ["scenario_id", "variable", "reference_explanation"]
    if not files:
        return pd.DataFrame(columns=columns)

    raw = pd.concat(
        (
            refuse_blank_ids(read_csv(path, dtype=PREDICTION_KEY_DTYPES))
            for path in files
        ),
        ignore_index=True,
    )
    if "explanation" not in raw.columns:
        return pd.DataFrame(columns=columns)
    explanations = raw[["scenario_id", "variable", "explanation"]].rename(
        columns={"explanation": "reference_explanation"}
    )
    explanations = explanations[
        explanations["reference_explanation"].astype("string").fillna("").str.strip()
        != ""
    ]
    return explanations.drop_duplicates(["scenario_id", "variable"], keep="first")


def merge_case_reference_explanations(
    predictions: pd.DataFrame,
    explanations: pd.DataFrame,
) -> pd.DataFrame:
    """Attach the per-case reference-computation narrative to prediction rows."""
    if explanations.empty:
        return predictions
    if "reference_explanation" in predictions.columns:
        predictions = predictions.drop(columns=["reference_explanation"])
    return predictions.merge(explanations, on=["scenario_id", "variable"], how="left")


def merge_annotations(
    predictions: pd.DataFrame,
    annotations: pd.DataFrame,
) -> pd.DataFrame:
    """Attach optional audit annotations to prediction rows."""
    if annotations.empty:
        return predictions
    existing_columns = [
        column
        for column in ["annotation", "failure_source", "failure_subtype"]
        if column in predictions.columns
    ]
    recorded_columns = {column: f"_recorded_{column}" for column in existing_columns}
    if recorded_columns:
        predictions = predictions.rename(columns=recorded_columns)
    merged = predictions.merge(
        annotations,
        on=["model", "scenario_id", "variable"],
        how="left",
    )
    recorded_ceiling_exhaustion = pd.Series(False, index=merged.index)
    for column, recorded_column in recorded_columns.items():
        if column not in merged.columns:
            merged[column] = merged[recorded_column]
        else:
            merged[column] = merged[column].combine_first(merged[recorded_column])
        if column == "failure_source":
            recorded_ceiling_exhaustion = (
                merged[recorded_column].astype("string")
                == "budget_exhausted_at_ceiling"
            ).fillna(False)
            merged.loc[recorded_ceiling_exhaustion, column] = (
                "budget_exhausted_at_ceiling"
            )
        merged = merged.drop(columns=recorded_column)
    invented_ceiling_exhaustion = (
        merged["failure_source"].astype("string") == "budget_exhausted_at_ceiling"
    ).fillna(False) & ~recorded_ceiling_exhaustion
    if invented_ceiling_exhaustion.any():
        prediction_missing = (
            merged["prediction"].isna()
            if "prediction" in merged.columns
            else pd.Series(True, index=merged.index)
        )
        merged.loc[
            invented_ceiling_exhaustion & prediction_missing,
            "failure_source",
        ] = "parse_contract_failure"
        merged.loc[
            invented_ceiling_exhaustion & ~prediction_missing,
            "failure_source",
        ] = "llm_error"
    return merged


def merge_case_annotations(
    predictions: pd.DataFrame,
    case_annotations: pd.DataFrame,
) -> pd.DataFrame:
    """Attach optional grouped audit annotations to prediction rows."""
    if case_annotations.empty:
        return predictions
    existing_columns = [
        column
        for column in [
            "case_annotation",
            "case_failure_sources",
            "case_failure_subtypes",
        ]
        if column in predictions.columns
    ]
    if existing_columns:
        predictions = predictions.drop(columns=existing_columns)
    return predictions.merge(
        case_annotations,
        on=["scenario_id", "variable"],
        how="left",
    )


SNAPSHOT_MANIFEST = Path(__file__).resolve().parents[1] / (
    "paper/snapshot/20260501/manifest.json"
)


def committed_reference_digest(country: str = "us") -> str | None:
    """The reference CSV digest pinned in the committed snapshot manifest.

    Legacy reference sidecars predate ``reference_csv_sha256``; production
    exports of those references must verify the CSV against this pin instead.
    """
    if country != "us" or not SNAPSHOT_MANIFEST.exists():
        return None
    refresh = json.loads(SNAPSHOT_MANIFEST.read_text()).get(
        "reference_output_refresh", {}
    )
    digest = refresh.get("reference_csv_sha256")
    return digest if isinstance(digest, str) and digest else None


def resolve_reference_digest(value: str | None, country: str = "us") -> str | None:
    """Turn a CLI ``--reference-digest`` value into a hex digest or None.

    ``"manifest"`` selects the committed snapshot's pin for ``country``; any
    other string is taken as the sha256 of that country's
    ``reference_outputs.csv``.
    """
    if value is None:
        return None
    if value == "manifest":
        digest = committed_reference_digest(country)
        if digest is None:
            raise ReferenceProvenanceError(
                "No committed reference digest is available for country "
                f"{country!r}; pass the sha256 explicitly."
            )
        return digest
    return value


ReferenceDigests = str | dict[str, str] | None


def parse_reference_digest_args(values: list[str] | None) -> ReferenceDigests:
    """Parse repeated ``--reference-digest`` CLI values.

    Accepted forms: ``manifest`` (resolve the committed pin per country), a
    bare sha256 (valid only when a single country is exported), or
    ``<country>=<sha256|manifest>`` pairs, one per country.
    """
    if not values:
        return None
    if len(values) == 1 and "=" not in values[0]:
        return values[0]
    digests: dict[str, str] = {}
    for value in values:
        if "=" not in value:
            raise ReferenceProvenanceError(
                "--reference-digest with several countries needs "
                "<country>=<sha256|manifest> pairs; got " + repr(value)
            )
        country, _, digest = value.partition("=")
        country = country.strip().lower()
        if not country or not digest.strip():
            raise ReferenceProvenanceError(
                f"Malformed --reference-digest entry: {value!r}"
            )
        if country in digests:
            raise ReferenceProvenanceError(
                f"Duplicate --reference-digest entry for country {country!r}"
            )
        digests[country] = digest.strip()
    return digests


def reference_digest_for_country(
    reference_digest: ReferenceDigests, country: str, n_countries: int
) -> str | None:
    """Pick the digest pin that applies to one exported country.

    A mapping is looked up by country (missing means no pin for that country);
    ``"manifest"`` resolves per country; a bare sha256 applies only when a
    single country is exported, since one hash cannot describe two CSVs.
    """
    if reference_digest is None:
        return None
    if isinstance(reference_digest, dict):
        value = reference_digest.get(country)
        return resolve_reference_digest(value, country) if value else None
    if reference_digest == "manifest":
        return resolve_reference_digest("manifest", country)
    if n_countries != 1:
        raise ReferenceProvenanceError(
            "A single reference digest cannot cover several countries; pass "
            "<country>=<sha256> pairs or 'manifest'."
        )
    return reference_digest


def export_country(
    country_dir: Path,
    *,
    reference_digest: str | None = None,
    program_set: str | None = None,
) -> dict:
    """Write analysis artifacts and dashboard payload for one country run.

    Reference provenance is verified strictly: the sidecar must carry the
    reference CSV digest, or ``reference_digest`` must supply the pin for a
    legacy sidecar (``committed_reference_digest`` for the frozen references).
    """
    payload, analysis = build_country(
        country_dir,
        reference_digest=reference_digest,
        program_set=program_set,
        save=True,
    )
    export_analysis(analysis, country_dir / "analysis")
    (country_dir / "data.json").write_text(
        dump_country_payload(
            payload, country=payload["country"], source=str(country_dir)
        ),
        encoding="utf-8",
    )
    return payload


def build_country(
    country_dir: Path,
    *,
    reference_digest: str | None = None,
    program_set: str | None = None,
    provenance: bool = True,
    save: bool = False,
) -> tuple[dict, dict[str, pd.DataFrame]]:
    """The dashboard payload and the analysis that the run's saved files give. Nothing
    is written but, with ``save``, the per-model answers as one file. Without
    ``provenance`` the payload names no PolicyEngine version and the reference
    sidecar's digest isn't checked."""
    refuse_reasoning_effort_override("The full-run export")
    ground_truth_path = country_dir / "reference_outputs.csv"
    legacy_ground_truth_path = country_dir / "ground_truth.csv"
    scenarios_path = country_dir / "scenarios.csv"
    if not ground_truth_path.exists():
        if legacy_ground_truth_path.exists():
            ground_truth_path = legacy_ground_truth_path
        else:
            raise FileNotFoundError(f"Missing {ground_truth_path}.")
    if not scenarios_path.exists():
        raise FileNotFoundError(f"Missing {scenarios_path}.")

    exclusions = load_reference_exclusions(exclusions_path_for(ground_truth_path))
    ground_truth = refuse_blank_ids(
        read_reference_csv(ground_truth_path, exclusions, dtype=PREDICTION_KEY_DTYPES)
    )
    scenarios = refuse_blank_ids(read_csv(scenarios_path, dtype=PREDICTION_KEY_DTYPES))
    country = (
        str(scenarios["country"].dropna().iloc[0]).lower()
        if "country" in scenarios.columns and not scenarios["country"].dropna().empty
        else country_dir.name.lower().split("_", 1)[0]
    )
    policyengine_bundles = {}
    if provenance:
        policyengine_bundles = reference_policyengine_bundles(
            ground_truth_path,
            country,
            require_digest=True,
            manifest_reference_sha256=reference_digest,
        )
    refuse_other_households(ground_truth, scenarios)
    predictions = load_predictions(country_dir, save=save)
    predictions = merge_annotations(predictions, load_annotations(country_dir))
    predictions = merge_case_annotations(
        predictions,
        load_case_annotations(country_dir),
    )
    predictions = merge_case_reference_explanations(
        predictions,
        load_case_reference_explanations(country_dir),
    )
    ground_truth = _filter_to_canonical_outputs(ground_truth, country, program_set)
    predictions = _filter_to_canonical_outputs(predictions, country, program_set)
    validate_unique_prediction_rows(predictions)

    # Outputs whose reference depends on an input the data never carried are
    # scored for no model; they stay in the payload marked scored=false.
    reference_variables = reference_prompt_variables(ground_truth)
    ground_truth, excluded_reference = split_reference(ground_truth, exclusions)
    # Households whose facts support several right sets of amounts: a model is
    # scored under one of them (see policybench.reference_readings).
    readings = run_readings(country_dir, reference_sidecar(ground_truth_path))
    analysis = analyze_no_tools(
        ground_truth, predictions, scenarios=scenarios, reference_readings=readings
    )

    scenario_prompts = build_scenario_prompt_map(scenarios, reference_variables)
    scored = set(zip(ground_truth["scenario_id"], ground_truth["variable"]))
    payload = build_dashboard_payload(
        ground_truth,
        predictions,
        analysis,
        scenarios,
        scenario_prompts=scenario_prompts,
        policyengine_bundles=policyengine_bundles,
        excluded_reference=excluded_reference,
        reference_exclusions=exclusions,
        reference_readings=readings,
        reference_corrections=reference_corrections(ground_truth_path, scored),
    )
    return payload | reference_differences(ground_truth_path, scored), analysis


def refuse_other_households(reference: pd.DataFrame, scenarios: pd.DataFrame) -> None:
    """The reference file, before anything is excluded or filtered, must cover the
    run's own households. One that is missing there and from the answers too would be
    listed on the dashboard with no score."""
    named, listed = (set(frame["scenario_id"]) for frame in (reference, scenarios))
    if named != listed:
        raise ValueError(
            "The reference file and scenarios.csv name other households: "
            f"{sorted(map(str, named ^ listed))[:5]}"
        )


#: What the payload calls the source of a reference that the engine's own run doesn't
#: give. The second is no reason by itself: only the reference's basis gives one.
DIFFERENCES = {
    FROM_WHOLE_DOLLARS: "whole dollars",
    ANOTHER_REASON: "another reason",
}


def reference_corrections(
    ground_truth_path: Path, scored: set[tuple[str, str]]
) -> list[dict]:
    """The ``scored`` references that a ruling corrects to the engine's own answer, in
    scenario and variable order, as the dashboard publishes them. This release or an
    earlier one can have made it. Every other reference that a ruling set is in
    ``reference_differences``. Empty where the sidecar lists no correction that still
    holds.
    """
    revisions = reference_sidecar(ground_truth_path).get("revisions") or []
    return [
        {"scenarioId": scenario, "variable": variable, "source": FROM_ENGINE}
        for scenario, variable in sorted(
            references_by_source(revisions)[FROM_ENGINE].keys() & scored
        )
    ]


def reference_differences(
    ground_truth_path: Path, scored: set[tuple[str, str]]
) -> dict[str, list[dict]]:
    """The payload's ``referenceDifferences``: the ``scored`` references that the
    engine's own run doesn't give, each with its source, one of ``DIFFERENCES``, and the
    ruling's own basis for it. In scenario and variable order, and without the key where
    there are none."""
    revisions = reference_sidecar(ground_truth_path).get("revisions") or []
    found = references_by_source(revisions)
    listed = [
        {
            "scenarioId": key[0],
            "variable": key[1],
            "source": said,
            "basis": change["basis"],
        }
        for source, said in DIFFERENCES.items()
        for key, change in found[source].items()
        if key in scored
    ]
    listed.sort(key=lambda item: (item["scenarioId"], item["variable"]))
    return {"referenceDifferences": listed} if listed else {}


def reference_policyengine_bundles(
    ground_truth_path: Path,
    country: str,
    *,
    require_digest: bool = False,
    manifest_reference_sha256: str | None = None,
) -> dict:
    """PolicyEngine provenance of the reference outputs, from their sidecar.

    ``reference_outputs.csv.meta.json`` is written by the reference generator
    and records the model package version that produced the values. The export
    must carry that provenance, not the exporting machine's installed runtime:
    the v1.1 references were regenerated with a newer policyengine-us than the
    export environment runs. Missing or incomplete provenance is an export
    error rather than permission to substitute an installed runtime.

    New sidecars bind their provenance to the reference CSV's digest and row
    count. For legacy sidecars, strict callers must supply the digest already
    pinned in the committed snapshot manifest.
    """
    sidecar = ground_truth_path.with_name(ground_truth_path.name + ".meta.json")
    if not sidecar.exists():
        raise ReferenceProvenanceError(
            f"Reference provenance sidecar is missing: {sidecar}. "
            f"Cannot export country {country!r}."
        )
    metadata = json.loads(sidecar.read_text())
    if metadata.get("country") != country:
        raise ReferenceProvenanceError(
            f"Reference provenance sidecar {sidecar} has country "
            f"{metadata.get('country')!r}, expected {country!r}."
        )
    recorded_digest = metadata.get("reference_csv_sha256")
    if "reference_csv_sha256" in metadata and (
        not isinstance(recorded_digest, str) or not recorded_digest.strip()
    ):
        raise ReferenceProvenanceError(
            f"Reference provenance sidecar {sidecar} has an invalid "
            "reference_csv_sha256; expected a nonempty string."
        )
    if require_digest and recorded_digest is None and not manifest_reference_sha256:
        raise ReferenceProvenanceError(
            f"Reference provenance sidecar {sidecar} has no reference_csv_sha256; "
            "legacy references require a hash pinned in the snapshot manifest."
        )
    expected_digests = {
        "reference_csv_sha256": recorded_digest,
        "snapshot manifest": manifest_reference_sha256,
    }
    if any(digest is not None for digest in expected_digests.values()):
        actual_digest = hashlib.sha256(ground_truth_path.read_bytes()).hexdigest()
        for label, expected_digest in expected_digests.items():
            if expected_digest is not None and actual_digest != expected_digest:
                raise ReferenceProvenanceError(
                    f"Reference CSV {ground_truth_path} hash does not match "
                    f"{label} in its provenance."
                )
    if "row_count" in metadata:
        actual_row_count = len(read_csv(ground_truth_path))
        if metadata["row_count"] != actual_row_count:
            raise ReferenceProvenanceError(
                f"Reference CSV {ground_truth_path} row_count is "
                f"{actual_row_count}, expected {metadata['row_count']!r}."
            )

    bundles = metadata.get("policyengine_bundles") or {}
    bundle = bundles.get(country)
    if bundle is None:
        raise ReferenceProvenanceError(
            f"Reference provenance sidecar {sidecar} has no "
            f"policyengine_bundles entry for country {country!r}."
        )
    missing = [
        field
        for field in _REQUIRED_REFERENCE_BUNDLE_FIELDS
        if not isinstance(bundle, dict)
        or not isinstance(bundle.get(field), str)
        or not bundle[field].strip()
    ]
    if missing:
        raise ReferenceProvenanceError(
            f"Reference provenance sidecar {sidecar} has an incomplete "
            f"policyengine_bundles entry for country {country!r}; missing or "
            f"empty required keys: {', '.join(missing)}."
        )
    return {country: dict(bundle)}


def _available_countries(run_path: Path) -> list[str]:
    """Country subdirectories under a run dir that contain run artifacts."""
    found = []
    for country in ("us", "uk"):
        country_dir = run_path / country
        if country_dir.is_dir() and (
            (country_dir / "reference_outputs.csv").exists()
            or (country_dir / "predictions.csv").exists()
            or (country_dir / "predictions.csv.gz").exists()
            or _model_prediction_files(country_dir)
        ):
            found.append(country)
    return found


def export_full_run(
    run_dir: str | Path,
    countries: Sequence[str] | None = None,
    app_data_output: str | Path = "app/src/data.json",
    skip_app_data: bool = False,
    reference_digest: ReferenceDigests = None,
    program_set: str | None = None,
) -> dict:
    """Export per-country and combined frontend artifacts from a full run.

    ``reference_digest`` pins the reference CSVs of legacy sidecars that carry
    no digest of their own: a ``{country: sha256}`` mapping, ``"manifest"``
    (the committed pin per country), or a bare sha256 for a single country
    (see ``reference_digest_for_country``).
    """
    refuse_reasoning_effort_override("The full-run export")
    if program_set not in (None, DEFAULT_PROGRAM_SET) and not skip_app_data:
        raise ValueError(
            f"Output set {program_set!r} is internal; export it with "
            "skip_app_data (--skip-app-data) so it never reaches the public "
            "app data."
        )
    run_path = Path(run_dir)
    if countries:
        selected_countries = list(countries)
    else:
        selected_countries = _available_countries(run_path)
        if not selected_countries:
            raise FileNotFoundError(
                f"No country subdirectory with run artifacts found under "
                f"{run_path}. Expected one of us/, uk/ containing "
                "reference_outputs.csv, by_model/*.csv, or predictions.csv[.gz]."
            )

    country_payloads = {
        country: export_country(
            run_path / country,
            reference_digest=reference_digest_for_country(
                reference_digest, country, len(selected_countries)
            ),
            program_set=program_set,
        )
        for country in selected_countries
    }
    combined_payload = {"countries": country_payloads}
    combined_json = dump_dashboard_payload(combined_payload, source=str(run_path))

    run_payload_path = run_path / "data.json"
    run_payload_path.write_text(combined_json, encoding="utf-8")
    print(f"Wrote {run_payload_path}")

    if not skip_app_data:
        app_data_path = Path(app_data_output)
        app_data_path.parent.mkdir(parents=True, exist_ok=True)
        app_data_path.write_text(combined_json, encoding="utf-8")
        print(f"Wrote {app_data_path}")

    return combined_payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run-dir",
        required=True,
        help="Full-run directory containing country subdirectories.",
    )
    parser.add_argument(
        "--country",
        action="append",
        dest="countries",
        default=None,
        help="Country code to export. Repeat to export multiple countries.",
    )
    parser.add_argument(
        "--app-data-output",
        default="app/src/data.json",
        help="Path for the combined frontend payload.",
    )
    parser.add_argument(
        "--skip-app-data",
        action="store_true",
        help="Only write the combined payload under the run directory.",
    )
    parser.add_argument(
        "--reference-digest",
        action="append",
        default=None,
        help=(
            "Pin for a legacy reference sidecar without its own digest: "
            "'manifest', a bare sha256 (single country), or <country>=<sha256>; "
            "repeat per country."
        ),
    )
    args = parser.parse_args()

    export_full_run(
        run_dir=args.run_dir,
        countries=args.countries,
        app_data_output=args.app_data_output,
        skip_app_data=args.skip_app_data,
        reference_digest=parse_reference_digest_args(args.reference_digest),
    )


if __name__ == "__main__":
    main()
