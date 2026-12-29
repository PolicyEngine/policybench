"""Validate prediction-level audit annotation coverage."""

from __future__ import annotations

import argparse
import json
from collections.abc import Collection
from pathlib import Path

import pandas as pd

from policybench.analysis import (
    accepted_readings_in_run,
    threshold_score_single_prediction,
)
from policybench.annotation_taxonomy import (
    validate_failure_source,
    validate_failure_subtype,
)
from policybench.case_annotations import (
    accepted_value_words,
    cases_that_fit,
    note_fits,
)
from policybench.full_run_export import (
    CASE_VALUE_COLUMNS,
    PREDICTION_KEY_DTYPES,
    ROW_VALUE_COLUMNS,
    load_annotations,
    load_case_annotations,
    load_predictions,
    validate_unique_prediction_rows,
)
from policybench.reference_exclusions import (
    exclusion_keys,
    exclusions_path_for,
    load_reference_exclusions,
    read_reference_csv,
    split_reference,
)
from policybench.reference_readings import AcceptedReadings
from policybench.saved_csv import read_csv

# Final classifications for scoring claims: substantive model errors and
# deterministic parse failures (the model returned no usable answer; collect
# labels these without a classifier). Everything else — reference-suspect
# classes, prompt ambiguity, needs_review — is unresolved for a frozen
# snapshot.
FINAL_FAILURE_SOURCES = {
    "llm_error",
    "parse_contract_failure",
    "budget_exhausted_at_ceiling",
}

CASE_KEY = ["scenario_id", "variable"]
ROW_KEY = ["model", *CASE_KEY]


def _expected_prediction_rows(
    reference: pd.DataFrame,
    predictions: pd.DataFrame,
) -> pd.DataFrame:
    """Return one row per model-scenario-variable target."""
    models = pd.DataFrame({"model": sorted(predictions["model"].dropna().unique())})
    expected = reference.assign(_join_key=1).merge(
        models.assign(_join_key=1),
        on="_join_key",
    )
    expected = expected.drop(columns="_join_key")
    return expected.merge(
        predictions[["model", "scenario_id", "variable", "prediction"]],
        on=["model", "scenario_id", "variable"],
        how="left",
    )


def wrong_prediction_rows_from_frames(
    reference: pd.DataFrame,
    predictions: pd.DataFrame,
    accepted: AcceptedReadings | None = None,
) -> pd.DataFrame:
    """Return all model-target rows whose benchmark score is below full credit.

    ``accepted`` scores each model under its reading of a household whose facts
    support several; ``value`` is then the amount the answer was scored against, and
    ``reference_value`` the reference's own.
    """
    merged = _expected_prediction_rows(reference, predictions)
    if accepted is not None:
        merged = accepted.score_against(merged)
    merged["score"] = [
        threshold_score_single_prediction(variable, truth, prediction)
        for variable, truth, prediction in zip(
            merged["variable"],
            merged["value"],
            merged["prediction"],
            strict=True,
        )
    ]
    columns = ["model", "scenario_id", "variable", "value", "prediction", "score"]
    if accepted is not None:
        columns.append("reference_value")
    return merged.loc[merged["score"] < 1, columns].copy()


def scored_reference(country_dir: Path) -> tuple[pd.DataFrame, list[dict]]:
    """The country's reference with excluded outputs removed, plus the record."""
    reference_path = country_dir / "reference_outputs.csv"
    if not reference_path.exists():
        reference_path = country_dir / "ground_truth.csv"
    exclusions = load_reference_exclusions(exclusions_path_for(reference_path))
    reference = read_reference_csv(
        reference_path, exclusions, dtype=PREDICTION_KEY_DTYPES
    )
    scored, _ = split_reference(reference, exclusions)
    return scored, exclusions


def wrong_prediction_rows(country_dir: Path) -> pd.DataFrame:
    """Return all scored prediction rows whose benchmark score is below full credit.

    Outputs listed in the country's ``reference_exclusions.json`` are scored for
    no model and therefore never count as wrong rows.
    """
    reference, _ = scored_reference(country_dir)
    predictions = load_predictions(country_dir)
    accepted = accepted_readings_in_run(country_dir, reference, predictions)
    return wrong_prediction_rows_from_frames(reference, predictions, accepted)


def _missing_row_annotation_mask(frame: pd.DataFrame) -> pd.Series:
    return (
        (frame["annotation"].astype("string").fillna("").str.strip() == "")
        | (frame["failure_source"].astype("string").fillna("").str.strip() == "")
        | (frame["failure_subtype"].astype("string").fillna("").str.strip() == "")
    )


def missing_annotation_rows(
    wrong: pd.DataFrame,
    annotations: pd.DataFrame,
) -> pd.DataFrame:
    """Return wrong rows missing a row-level annotation or category."""
    annotated = wrong.merge(
        annotations[
            [
                "model",
                "scenario_id",
                "variable",
                "annotation",
                "failure_source",
                "failure_subtype",
            ]
        ],
        on=["model", "scenario_id", "variable"],
        how="left",
    )
    return annotated.loc[_missing_row_annotation_mask(annotated)].copy()


def unresolved_annotation_rows(
    wrong: pd.DataFrame,
    annotations: pd.DataFrame,
) -> pd.DataFrame:
    """Return annotated wrong rows not classified as final model/contract errors."""
    annotated = wrong.merge(
        annotations[
            [
                "model",
                "scenario_id",
                "variable",
                "annotation",
                "failure_source",
                "failure_subtype",
            ]
        ],
        on=["model", "scenario_id", "variable"],
        how="left",
    )
    complete = annotated.loc[~_missing_row_annotation_mask(annotated)].copy()
    return complete.loc[~complete["failure_source"].isin(FINAL_FAILURE_SOURCES)].copy()


def missing_case_annotation_rows(
    wrong: pd.DataFrame,
    case_annotations: pd.DataFrame,
) -> pd.DataFrame:
    """Return wrong scenario-output groups missing a case annotation or category."""
    text_columns = [
        "case_annotation",
        "case_failure_sources",
        "case_failure_subtypes",
    ]
    annotated = (
        wrong[CASE_KEY]
        .drop_duplicates()
        .merge(case_annotations[[*CASE_KEY, *text_columns]], on=CASE_KEY, how="left")
    )
    empty = [
        annotated[column].astype("string").fillna("").str.strip() == ""
        for column in text_columns
    ]
    return annotated.loc[empty[0] | empty[1] | empty[2]].copy()


def _keys(frame: pd.DataFrame, key: list[str]) -> list[tuple[str, ...]]:
    return list(frame[key].astype(str).itertuples(index=False, name=None))


def notes_on_present_values(
    wrong: pd.DataFrame,
    annotations: pd.DataFrame,
    case_annotations: pd.DataFrame,
    accepted: AcceptedReadings,
    country: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The notes on ``wrong`` rows, and on their cases, that are about the values the
    answers are scored on now. The payload shows no other note, so any other counts
    as missing. A case note has to fit all the misses of its case."""
    judged = wrong[[*ROW_KEY, "value", "reference_value"]]
    for notes, key, columns in (
        (annotations, ROW_KEY, ROW_VALUE_COLUMNS),
        (case_annotations, CASE_KEY, CASE_VALUE_COLUMNS),
    ):
        held = [column for column in columns if column in notes.columns]
        named = notes[[*key, *held]].drop_duplicates(key)
        judged = judged.merge(named, on=key, how="left")
    words = accepted_value_words(accepted.entries, country)
    misses = judged.to_dict("records")
    fitting = {
        key
        for key, miss in zip(_keys(judged, ROW_KEY), misses, strict=True)
        if note_fits(miss, country, words)
    }
    unfitting = set(_keys(judged, CASE_KEY)) - cases_that_fit(misses, country, words)
    own = [key in fitting for key in _keys(annotations, ROW_KEY)]
    case = [key not in unfitting for key in _keys(case_annotations, CASE_KEY)]
    return (
        annotations.loc[pd.Series(own, index=annotations.index, dtype=bool)],
        case_annotations.loc[pd.Series(case, index=case_annotations.index, dtype=bool)],
    )


def extra_notes(
    wrong: pd.DataFrame,
    notes: pd.DataFrame,
    key: list[str],
    excluded: Collection[tuple[str, str]] = (),
) -> pd.DataFrame:
    """Notes on something that isn't a miss, and each second note on something that is.

    The audit also reads the misses on ``excluded`` outputs, which no model is scored
    on, so a note there is only refused where it is a second one.
    """
    missed = set(_keys(wrong, key))
    strays = [
        row not in missed and case not in excluded
        for row, case in zip(_keys(notes, key), _keys(notes, CASE_KEY), strict=True)
    ]
    extra = pd.Series(strays, index=notes.index, dtype=bool) | notes.duplicated(key)
    return notes.loc[extra].copy()


def _audit_of(
    country: str,
    wrong: pd.DataFrame,
    annotations: pd.DataFrame,
    case_annotations: pd.DataFrame,
    accepted: AcceptedReadings | None,
    excluded: Collection[tuple[str, str]],
) -> dict[str, pd.DataFrame]:
    """What is wrong with the notes on a country's ``wrong`` rows.

    Where outputs can have several accepted answers, a note also has to be about the
    value its answer is scored on, and has to belong to a miss. The files of releases
    before those runs don't say what a note is about, and are taken as they are.
    """
    extra_rows, extra_cases = annotations.iloc[:0], case_annotations.iloc[:0]
    if accepted is not None:
        extra_rows = extra_notes(wrong, annotations, ROW_KEY, excluded)
        extra_cases = extra_notes(wrong, case_annotations, CASE_KEY, excluded)
        annotations, case_annotations = notes_on_present_values(
            wrong, annotations, case_annotations, accepted, country
        )
    return {
        "missing_rows": missing_annotation_rows(wrong, annotations),
        "unresolved_rows": unresolved_annotation_rows(wrong, annotations),
        "missing_cases": missing_case_annotation_rows(wrong, case_annotations),
        "extra_rows": extra_rows.copy(),
        "extra_cases": extra_cases.copy(),
    }


def validate_run_audit(country_dir: Path) -> dict[str, pd.DataFrame]:
    """Validate row and case annotations against a full run's country directory."""
    reference, exclusions = scored_reference(country_dir)
    predictions = load_predictions(country_dir)
    accepted = accepted_readings_in_run(country_dir, reference, predictions)
    return _audit_of(
        country_dir.name,
        wrong_prediction_rows_from_frames(reference, predictions, accepted),
        load_annotations(country_dir),
        load_case_annotations(country_dir),
        accepted,
        exclusion_keys(exclusions),
    )


def validate_annotation_coverage(country_dir: Path) -> pd.DataFrame:
    """Return wrong prediction rows missing an annotation."""
    return validate_run_audit(country_dir)["missing_rows"]


def validate_final_failure_sources(country_dir: Path) -> pd.DataFrame:
    """Return wrong rows whose annotation is not final enough for scoring claims."""
    return validate_run_audit(country_dir)["unresolved_rows"]


def validate_case_annotation_coverage(country_dir: Path) -> pd.DataFrame:
    """Return wrong scenario-output groups missing a case annotation."""
    return validate_run_audit(country_dir)["missing_cases"]


def _read_row_annotations(annotation_dir: Path, country: str) -> pd.DataFrame:
    files = sorted(annotation_dir.glob(f"{country}_*_annotations.csv"))
    if not files:
        raise FileNotFoundError(
            f"No row annotation files found for {country} in {annotation_dir}."
        )
    annotations = pd.concat(
        (read_csv(path, dtype=PREDICTION_KEY_DTYPES) for path in files),
        ignore_index=True,
    )
    annotations["failure_source"] = annotations["failure_source"].map(
        validate_failure_source
    )
    annotations["failure_subtype"] = annotations["failure_subtype"].map(
        validate_failure_subtype
    )
    return annotations


def _read_case_annotations(annotation_dir: Path, country: str) -> pd.DataFrame:
    path = annotation_dir / f"{country}_case_notes.csv"
    if not path.exists():
        raise FileNotFoundError(f"Missing {path}.")
    return read_csv(path, dtype=PREDICTION_KEY_DTYPES)


def _snapshot_country_dir(snapshot_dir: Path, country: str) -> Path:
    manifest = json.loads((snapshot_dir / "manifest.json").read_text())
    run_label = manifest["source_run_labels"][country]
    run_dir = snapshot_dir / "runs" / run_label
    if not run_dir.exists():
        raise FileNotFoundError(f"Missing snapshot run directory: {run_dir}")
    return run_dir


def validate_snapshot_audit(
    *,
    snapshot_dir: Path,
    annotations_dir: Path,
    country: str,
) -> dict[str, pd.DataFrame]:
    """Validate row and case annotations against a frozen snapshot country."""
    country_dir = _snapshot_country_dir(snapshot_dir, country)
    reference, exclusions = scored_reference(country_dir)
    excluded_keys = exclusion_keys(exclusions)
    predictions = read_csv(
        country_dir / "predictions.csv.gz", dtype=PREDICTION_KEY_DTYPES
    )
    validate_unique_prediction_rows(predictions)
    accepted = accepted_readings_in_run(country_dir, reference, predictions)
    wrong = wrong_prediction_rows_from_frames(reference, predictions, accepted)
    annotations = _read_row_annotations(annotations_dir, country)
    case_annotations = _read_case_annotations(annotations_dir, country)
    audit = _audit_of(
        country, wrong, annotations, case_annotations, accepted, excluded_keys
    )
    return {
        "wrong": wrong,
        "excluded_outputs": pd.DataFrame(
            sorted(excluded_keys), columns=["scenario_id", "variable"]
        ),
        **audit,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run-dir",
        default=None,
        help="Full-run directory containing country subdirectories.",
    )
    parser.add_argument(
        "--snapshot-dir",
        default=None,
        help="Frozen snapshot directory containing manifest.json and runs/.",
    )
    parser.add_argument(
        "--annotations-dir",
        default=None,
        help="Explicit annotation directory for --snapshot-dir validation.",
    )
    parser.add_argument(
        "--country",
        action="append",
        default=None,
        help="Country code to validate. Repeat to validate multiple countries.",
    )
    args = parser.parse_args()

    countries = args.country or ["us", "uk"]
    extra = 0
    missing_frames = []
    missing_case_frames = []
    unresolved_frames = []
    for country in countries:
        if args.snapshot_dir:
            if args.annotations_dir is None:
                raise SystemExit("--snapshot-dir requires --annotations-dir.")
            result = validate_snapshot_audit(
                snapshot_dir=Path(args.snapshot_dir),
                annotations_dir=Path(args.annotations_dir),
                country=country,
            )
            print(f"{country}: {len(result['wrong'])} wrong prediction rows audited")
        else:
            if args.run_dir is None:
                raise SystemExit("Pass either --run-dir or --snapshot-dir.")
            result = validate_run_audit(Path(args.run_dir) / country)
        missing = result["missing_rows"]
        unresolved = result["unresolved_rows"]
        missing_cases = result["missing_cases"]

        missing["country"] = country
        missing_frames.append(missing)
        unresolved["country"] = country
        unresolved_frames.append(unresolved)
        missing_cases["country"] = country
        missing_case_frames.append(missing_cases)
        print(f"{country}: {len(missing)} wrong prediction rows missing annotation")
        print(f"{country}: {len(unresolved)} wrong prediction rows unresolved")
        print(
            f"{country}: {len(missing_cases)} wrong scenario-output cases "
            "missing case annotation"
        )
        for name, kind in (("extra_rows", "row"), ("extra_cases", "case")):
            if len(result[name]):
                extra += len(result[name])
                print(
                    f"{country}: {len(result[name])} {kind} notes on something that "
                    "isn't a miss, or repeated"
                )

    all_missing = pd.concat(missing_frames, ignore_index=True)
    all_unresolved = pd.concat(unresolved_frames, ignore_index=True)
    all_missing_cases = pd.concat(missing_case_frames, ignore_index=True)
    incomplete = (all_missing, all_unresolved, all_missing_cases)
    if extra or any(not frame.empty for frame in incomplete):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
