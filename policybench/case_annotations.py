"""Generate grouped case-level audit notes for wrong predictions."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Sequence

import pandas as pd

from policybench.analysis import (
    accepted_readings_in_run,
    binary_flag,
    threshold_score_single_prediction,
)
from policybench.annotation_taxonomy import infer_failure_category
from policybench.full_run_export import (
    CASE_VALUE_COLUMNS,
    JUDGED_REFERENCE,
    PREDICTION_KEY_DTYPES,
    SCORED_AGAINST,
    load_annotations,
    load_predictions,
    validate_unique_prediction_rows,
)
from policybench.reference_exclusions import (
    exclusions_path_for,
    load_reference_exclusions,
    read_reference_csv,
    split_reference,
)
from policybench.reference_readings import run_readings
from policybench.saved_csv import read_csv
from policybench.spec import metric_type_for_output

THEME_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "missing parsed outputs",
        ("missing", "no parsed", "not parsed", "parse", "extraction", "repair"),
    ),
    (
        "taxable-income or deduction assumptions",
        ("deduction", "taxable", "allowance", "itemiz"),
    ),
    (
        "credit or phaseout treatment",
        ("credit", "eitc", "ctc", "refundable", "phaseout"),
    ),
    (
        "thresholds, brackets, or rates",
        ("threshold", "bracket", "rate", "fpl", "poverty", "taper"),
    ),
    (
        "categorical eligibility",
        ("eligible", "eligibility", "categorical"),
    ),
    (
        "asset or resource treatment",
        ("asset", "resource", "savings", "capital"),
    ),
    (
        "health coverage and premium assumptions",
        ("premium", "marketplace", "esi", "employer-sponsored", "coverage", "slcsp"),
    ),
    (
        "age or disability treatment",
        ("age", "disabled", "disability", "medicare", "pip"),
    ),
    (
        "annualization or period assumptions",
        ("annual", "weekly", "monthly"),
    ),
    (
        "payroll or employment tax base",
        ("payroll", "fica", "ni", "national insurance", "social security"),
    ),
    (
        "state or local policy rules",
        ("state", "local", "county", "nyc", "texas", "california"),
    ),
)


def _reference_path(country_dir: Path) -> Path:
    reference_path = country_dir / "reference_outputs.csv"
    if reference_path.exists():
        return reference_path
    legacy_reference_path = country_dir / "ground_truth.csv"
    if legacy_reference_path.exists():
        return legacy_reference_path
    raise FileNotFoundError(f"Missing {reference_path}.")


def _expected_prediction_rows(
    reference: pd.DataFrame,
    predictions: pd.DataFrame,
) -> pd.DataFrame:
    """Return one row per model-scenario-variable combination."""
    models = pd.DataFrame({"model": sorted(predictions["model"].dropna().unique())})
    expected = reference.assign(_join_key=1).merge(
        models.assign(_join_key=1),
        on="_join_key",
    )
    expected = expected.drop(columns="_join_key")

    prediction_columns = ["model", "scenario_id", "variable", "prediction"]
    optional_columns = [
        column
        for column in ["explanation", "error", "failure_source"]
        if column in predictions.columns
    ]
    prediction_details = predictions[prediction_columns + optional_columns].rename(
        columns={
            "error": "prediction_error",
            "failure_source": "recorded_failure_source",
        }
    )
    merged = expected.merge(
        prediction_details,
        on=["model", "scenario_id", "variable"],
        how="left",
    )
    if "explanation" not in merged.columns:
        merged["explanation"] = pd.NA
    if "prediction_error" not in merged.columns:
        merged["prediction_error"] = pd.NA
    return merged


def wrong_prediction_rows(
    country_dir: Path,
    *,
    prediction_reader: Callable[[Path], pd.DataFrame] | None = None,
    allow_repeated_combined: bool = False,
) -> pd.DataFrame:
    """Return wrong rows for annotation or audit.

    An audit of repeated runs needs all misses before it picks one per model.
    Bound readers and per-model files always require unique prediction keys.
    Where the run lists accepted readings, ``value`` is the amount the model was
    scored against and ``reference_value`` the reference's own. An excluded output
    is still listed, against the reference: no reading may name one.
    """
    reference = read_csv(_reference_path(country_dir), dtype=PREDICTION_KEY_DTYPES)
    if prediction_reader is None:
        predictions = load_predictions(
            country_dir, allow_repeated_combined=allow_repeated_combined
        )
    else:
        predictions = prediction_reader(country_dir).astype(PREDICTION_KEY_DTYPES)
        validate_unique_prediction_rows(predictions)
    merged = _expected_prediction_rows(reference, predictions)
    if run_readings(country_dir):
        path = _reference_path(country_dir)
        excluded = load_reference_exclusions(exclusions_path_for(path))
        scored, _ = split_reference(
            read_reference_csv(path, excluded, dtype=PREDICTION_KEY_DTYPES), excluded
        )
        accepted = accepted_readings_in_run(country_dir, scored, predictions)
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
    wrong = merged.loc[merged["score"] < 1].copy()
    annotations = load_annotations(country_dir)
    if not annotations.empty:
        wrong = wrong.merge(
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
    if "annotation" not in wrong.columns:
        wrong["annotation"] = pd.NA
    for column in ["failure_source", "failure_subtype"]:
        if column not in wrong.columns:
            wrong[column] = pd.NA
    recorded_ceiling_exhaustion = pd.Series(False, index=wrong.index)
    if "recorded_failure_source" in wrong.columns:
        recorded_ceiling_exhaustion = (
            wrong["recorded_failure_source"].astype("string")
            == "budget_exhausted_at_ceiling"
        ).fillna(False)
        wrong.loc[
            recorded_ceiling_exhaustion,
            "failure_source",
        ] = "budget_exhausted_at_ceiling"
    invented_ceiling_exhaustion = (
        wrong["failure_source"].astype("string") == "budget_exhausted_at_ceiling"
    ).fillna(False) & ~recorded_ceiling_exhaustion
    wrong.loc[
        invented_ceiling_exhaustion & wrong["prediction"].isna(),
        "failure_source",
    ] = "parse_contract_failure"
    wrong.loc[
        invented_ceiling_exhaustion & wrong["prediction"].notna(),
        "failure_source",
    ] = "llm_error"
    missing_categories = (
        wrong["annotation"].astype("string").fillna("").str.strip() != ""
    ) & (
        (wrong["failure_source"].astype("string").fillna("").str.strip() == "")
        | (wrong["failure_subtype"].astype("string").fillna("").str.strip() == "")
    )
    if missing_categories.any():
        inferred = wrong.loc[missing_categories, "annotation"].map(
            infer_failure_category
        )
        inferred_sources = pd.Series(
            [category.failure_source for category in inferred],
            index=inferred.index,
        )
        inferred_subtypes = pd.Series(
            [category.failure_subtype for category in inferred],
            index=inferred.index,
        )
        missing_source = (
            wrong["failure_source"].astype("string").fillna("").str.strip() == ""
        )
        missing_subtype = (
            wrong["failure_subtype"].astype("string").fillna("").str.strip() == ""
        )
        source_rows = missing_categories & missing_source
        subtype_rows = missing_categories & missing_subtype
        source_index = wrong.index[source_rows]
        subtype_index = wrong.index[subtype_rows]
        wrong.loc[source_index, "failure_source"] = inferred_sources.reindex(
            source_index
        )
        wrong.loc[subtype_index, "failure_subtype"] = inferred_subtypes.reindex(
            subtype_index
        )
    return wrong


def _format_value(value: float, country: str, variable: str, places: int = 2) -> str:
    if pd.isna(value):
        return "missing"
    if metric_type_for_output(variable) == "binary":
        flag = binary_flag(value)
        if flag == 1:
            return "Yes"
        if flag == 0:
            return "No"
        return f"invalid flag ({float(value):g})"
    currency = "$" if country == "us" else "GBP "
    return f"{currency}{float(value):,.{places}f}"


def value_words(
    values: Iterable[float], country: str, variable: str
) -> dict[float, str]:
    """How the judge is told each of an output's values, and a note names the one it
    is about. Values that differ by less than the cents show get the decimals that
    tell them apart."""
    places = dict.fromkeys(map(float, values), 2)
    while True:
        words = {
            value: _format_value(value, country, variable, digits)
            for value, digits in places.items()
        }
        held = Counter(words.values())
        alike = [value for value, text in words.items() if held[text] > 1]
        if not alike or places[alike[0]] > 16:
            return words | {value: f"{words[value]} ({value!r})" for value in alike}
        places |= {value: places[value] + 1 for value in alike}


def accepted_value_words(
    entries: Iterable[dict], country: str
) -> dict[tuple[str, str], dict[float, str]]:
    """``value_words`` of every output a readings record lists, by household and
    output. The reference is one of them."""
    return {
        (str(entry["scenario_id"]), variable): value_words(
            (row["values"][k] for row in entry["rows"]), country, variable
        )
        for entry in entries
        for k, variable in enumerate(entry["outputs"])
    }


def _present_words(
    row: Mapping,
    country: str,
    accepted_words: Mapping[tuple[str, str], Mapping[float, str]],
) -> tuple[str, str]:
    """The value an answer is scored on now, and the present reference, in words."""
    variable = str(row["variable"])
    words = accepted_words.get((str(row["scenario_id"]), variable), {})
    scored, reference = (
        words.get(float(row[name])) or _format_value(row[name], country, variable)
        for name in ("value", "reference_value")
    )
    return scored, reference


def _named(row: Mapping, column: str) -> str:
    text = row.get(column)
    return text.strip() if isinstance(text, str) else ""


def note_fits(
    miss: Mapping,
    country: str,
    accepted_words: Mapping[tuple[str, str], Mapping[float, str]],
) -> bool:
    """Whether the judge's note on a miss is about the value it is scored on now.

    The note has to name the present reference as the one the judge read, and another
    accepted value where the answer is scored on one (``ROW_VALUE_COLUMNS``). A note
    that doesn't say what it was written about fits nothing.
    """
    scored, reference = _present_words(miss, country, accepted_words)
    judged = _named(miss, JUDGED_REFERENCE)
    return judged == reference and scored == (_named(miss, SCORED_AGAINST) or judged)


def cases_that_fit(
    misses: Iterable[Mapping],
    country: str,
    accepted_words: Mapping[tuple[str, str], Mapping[float, str]],
) -> set[tuple[str, str]]:
    """The cases, by household and output, whose note is about their ``misses``, which
    are all the misses there are now.

    The note has to name the present reference as the one the judge read
    (``CASE_VALUE_COLUMNS``). Every miss it was written about has to be a miss on the
    same value still, and a later one has to be on a value the note covers: the
    reference, where it names no miss. Where the question has several accepted answers
    the note has to name its misses, or nothing would say when one of them is gone.
    """
    cases: dict[tuple[str, str], tuple[bool, str, str, str, dict[str, str]]] = {}
    for miss in misses:
        scored, reference = _present_words(miss, country, accepted_words)
        names = (_named(miss, column) for column in CASE_VALUE_COLUMNS)
        key = str(miss["scenario_id"]), str(miss["variable"])
        case = (key in accepted_words, reference, *names, {})
        now = cases.setdefault(key, case)[-1]
        now[str(miss["model"])] = scored

    def fits(
        several: bool, reference: str, judged: str, held: str, now: dict[str, str]
    ) -> bool:
        try:
            then = json.loads(held or "{}")
        except json.JSONDecodeError:
            return False
        if judged != reference or not isinstance(then, dict) or (several and not then):
            return False
        covered = set(map(str, then.values())) or {reference}
        return then.items() <= now.items() and set(now.values()) <= covered

    return {key for key, case in cases.items() if fits(*case)}


def _direction_for_row(row: pd.Series) -> str:
    prediction = row["prediction"]
    if pd.isna(prediction):
        return "missing"
    if prediction > row["value"]:
        return "over"
    if prediction < row["value"]:
        return "under"
    return "outside tolerance"


def _direction_summary(group: pd.DataFrame) -> str:
    counts = Counter(_direction_for_row(row) for _, row in group.iterrows())
    order = ["over", "under", "missing", "outside tolerance"]
    parts = [f"{counts[label]} {label}" for label in order if counts[label]]
    return ", ".join(parts)


def _prediction_range(group: pd.DataFrame, country: str, variable: str) -> str:
    parsed = pd.to_numeric(group["prediction"], errors="coerce").dropna()
    if parsed.empty:
        return "no wrong row had a parsed numeric value"
    min_value = parsed.min()
    max_value = parsed.max()
    if min_value == max_value:
        return f"parsed wrong values were {_format_value(min_value, country, variable)}"
    return (
        "parsed wrong values ranged from "
        f"{_format_value(min_value, country, variable)} to "
        f"{_format_value(max_value, country, variable)}"
    )


def _top_themes(group: pd.DataFrame) -> str:
    texts = []
    if "annotation" in group.columns:
        texts.extend(group["annotation"].dropna().astype(str).str.lower().tolist())
    if not any(text.strip() for text in texts):
        for column in ["explanation", "prediction_error"]:
            if column in group.columns:
                texts.extend(
                    group[column].dropna().astype(str).str.lower().tolist(),
                )
    combined_text = "\n".join(texts)
    if not combined_text.strip():
        return "no common explanation pattern identified"

    counts: Counter[str] = Counter()
    for theme, keywords in THEME_KEYWORDS:
        counts[theme] = sum(combined_text.count(keyword) for keyword in keywords)

    themes = [theme for theme, count in counts.most_common(3) if count > 0]
    if not themes:
        return "no common explanation pattern identified"
    return "; ".join(themes)


def _case_annotation(
    group: pd.DataFrame,
    country: str,
    total_model_count: int,
) -> str:
    variable = str(group["variable"].iloc[0])
    truth = float(group["value"].iloc[0])
    wrong_count = len(group)
    missing_count = int(
        pd.to_numeric(group["prediction"], errors="coerce").isna().sum()
    )
    missing_label = "row" if missing_count == 1 else "rows"
    note = (
        f"Grouped audit: {wrong_count}/{total_model_count} models did not receive "
        f"full credit for this {variable} case. Wrong responses were "
        f"{_direction_summary(group)} "
        f"relative to the reference {_format_value(truth, country, variable)}; "
        f"{_prediction_range(group, country, variable)}. Common patterns: "
        f"{_top_themes(group)}."
    )
    if missing_count:
        note += f" {missing_count} wrong {missing_label} had no parsed value."
    return note


def _joined_unique_values(group: pd.DataFrame, column: str) -> str:
    values = sorted(
        {str(value).strip() for value in group[column].dropna() if str(value).strip()}
    )
    return ";".join(values)


def build_case_annotations(country_dir: Path) -> pd.DataFrame:
    """Build one grouped audit note per wrong scenario-output case."""
    country = country_dir.name
    wrong = wrong_prediction_rows(country_dir)
    if "reference_value" in wrong.columns:
        raise NotImplementedError(
            "grouped case notes compare every model with one reference and don't "
            "yet say which reading each model was scored under"
        )
    predictions = load_predictions(country_dir)
    total_model_count = int(predictions["model"].dropna().nunique())
    rows = []
    for (scenario_id, variable), group in wrong.groupby(
        ["scenario_id", "variable"],
        sort=True,
    ):
        rows.append(
            {
                "country": country,
                "scenario_id": scenario_id,
                "variable": variable,
                "wrong_model_count": int(len(group)),
                "total_model_count": total_model_count,
                "case_failure_sources": _joined_unique_values(
                    group,
                    "failure_source",
                ),
                "case_failure_subtypes": _joined_unique_values(
                    group,
                    "failure_subtype",
                ),
                "case_annotation": _case_annotation(
                    group,
                    country,
                    total_model_count,
                ),
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
            "country",
            "scenario_id",
            "variable",
            "wrong_model_count",
            "total_model_count",
            "case_failure_sources",
            "case_failure_subtypes",
            "case_annotation",
        ],
    )


def write_case_annotations(
    run_dir: str | Path,
    countries: Sequence[str] | None = None,
    output_dir: str | Path | None = None,
) -> dict[str, Path]:
    """Write case-note CSVs for a full run."""
    run_path = Path(run_dir)
    annotation_dir = Path(output_dir) if output_dir else run_path / "annotations"
    annotation_dir.mkdir(parents=True, exist_ok=True)
    written = {}
    for country in countries or ["us", "uk"]:
        case_annotations = build_case_annotations(run_path / country)
        output_path = annotation_dir / f"{country}_case_notes.csv"
        case_annotations.to_csv(output_path, index=False)
        written[country] = output_path
        print(f"Wrote {output_path} ({len(case_annotations)} rows)")
    return written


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
        help="Country code to annotate. Repeat to annotate multiple countries.",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Directory for generated case-note CSVs.",
    )
    args = parser.parse_args()

    write_case_annotations(
        run_dir=args.run_dir,
        countries=args.countries,
        output_dir=args.output_dir,
    )


if __name__ == "__main__":
    main()
