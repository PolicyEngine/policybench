"""Metrics and analysis for PolicyBench results."""

import json
import os
from collections import Counter
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd

from policybench.cents import as_written
from policybench.config import (
    BINARY_PROGRAMS,
    PRICE_OVERRIDES_PER_1M,
    SEED,
)
from policybench.dashboard_schema import dump_dashboard_payload
from policybench.population_weights import (
    load_population_weight_payload,
    normalize_weights,
    required_population_weight_series,
)
from policybench.prompts import make_no_tools_batch_prompt
from policybench.reference_exclusions import (
    ENGINE_DEFECT,
    LATER_LAW,
    exclusion_basis,
)
from policybench.reference_readings import (
    AcceptedReadings,
    ReferenceReadingError,
    pick_readings,
    reference_readings_payload,
    run_readings,
)
from policybench.saved_csv import read_csv
from policybench.scenarios import scenario_from_dict
from policybench.spec import (
    expand_programs_for_scenario,
    metric_type_for_output,
    net_income_sign_for_output,
    output_group_id,
)

# policybench.eval_no_tools.REASONING_EFFORT_OVERRIDE_ENV, named here so the
# board exports and the snapshot freeze can refuse it without importing the
# harness (and litellm).
REASONING_EFFORT_OVERRIDE_ENV = "POLICYBENCH_REASONING_EFFORT_OVERRIDE"


def refuse_reasoning_effort_override(step: str, env=None) -> None:
    """Stop ``step``, which writes a board row or a frozen serving
    configuration, while the effort sensitivity's variable is set to any
    value: that variable is for labeled sensitivity runs only."""
    source = os.environ if env is None else env
    if REASONING_EFFORT_OVERRIDE_ENV in source:
        raise SystemExit(
            f"{step} refuses to run while {REASONING_EFFORT_OVERRIDE_ENV} is set "
            f"({source[REASONING_EFFORT_OVERRIDE_ENV]!r}); it is for sensitivity "
            "runs only. Unset it and run again."
        )


def mean_absolute_error(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Compute mean absolute error."""
    return float(np.mean(np.abs(y_true - y_pred)))


def mean_absolute_percentage_error(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Compute MAPE, excluding zero reference values."""
    mask = y_true != 0
    if not mask.any():
        return float("nan")
    return float(np.mean(np.abs((y_true[mask] - y_pred[mask]) / y_true[mask])))


def binary_flag(value: float) -> int | None:
    """Return a valid parsed binary flag, or None for contract violations."""
    try:
        numeric_value = float(value)
    except (TypeError, ValueError):
        return None
    if numeric_value == 0.0:
        return 0
    if numeric_value == 1.0:
        return 1
    return None


def accuracy(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Compute accuracy for binary predictions."""
    matches = [
        pred_flag is not None and true_flag is not None and pred_flag == true_flag
        for true_flag, pred_flag in zip(
            (binary_flag(value) for value in y_true),
            (binary_flag(value) for value in y_pred),
            strict=False,
        )
    ]
    return float(np.mean(matches))


def within_dollars(
    y_true: np.ndarray, y_pred: np.ndarray, tolerance: float = 1.0
) -> np.ndarray:
    """Whether each answer is within ``tolerance`` dollars, both as they are written.

    An answer exactly $1 away counts and one a hair further doesn't. As floats,
    256.26 - 255.26 is a little over 1, so a difference that close to the edge is
    taken again in fractions. Anywhere else the float can't be on the wrong side.
    """
    truth, answer = np.broadcast_arrays(
        np.atleast_1d(np.asarray(y_true, dtype=float)),
        np.atleast_1d(np.asarray(y_pred, dtype=float)),
    )
    off = np.abs(truth - answer)
    hits = off <= tolerance
    size = np.maximum(np.maximum(np.abs(truth), np.abs(answer)), tolerance)
    near = np.isfinite(off) & (
        np.abs(off - tolerance) <= 4 * np.finfo(float).eps * size
    )
    for spot in np.flatnonzero(near):
        apart = as_written(truth.flat[spot]) - as_written(answer.flat[spot])
        hits.flat[spot] = abs(apart) <= as_written(tolerance)
    return hits


def exact_hits(variable: str, y_true: np.ndarray, y_pred: float) -> np.ndarray:
    """The ``exact`` rule of :func:`row_hit_scores` for one answer against many
    values. A blank answer is NaN."""
    if metric_type_for_output(variable) == "binary" or variable in BINARY_PROGRAMS:
        truth = np.asarray(y_true, dtype=float)
        return (truth == y_pred) & ((truth == 0.0) | (truth == 1.0))
    return within_dollars(y_true, y_pred)


def exact_amount_match(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    absolute_tolerance: float = 1.0,
) -> float:
    """Fraction of amount predictions within an absolute tolerance."""
    return float(np.mean(within_dollars(y_true, y_pred, absolute_tolerance)))


def within_tolerance(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    tolerance: float = 0.10,
) -> float:
    """Fraction of predictions within tolerance of reference values.

    For values where the reference value is 0, checks if prediction is also 0.
    """
    mask_nonzero = y_true != 0
    mask_zero = ~mask_nonzero

    correct = np.zeros(len(y_true), dtype=bool)

    # For nonzero reference values: within relative tolerance
    if mask_nonzero.any():
        rel_error = np.abs(
            (y_true[mask_nonzero] - y_pred[mask_nonzero]) / y_true[mask_nonzero]
        )
        correct[mask_nonzero] = rel_error <= tolerance

    # For zero reference values: prediction must be within absolute tolerance
    if mask_zero.any():
        correct[mask_zero] = np.abs(y_pred[mask_zero]) <= 1.0  # $1 tolerance

    return float(np.mean(correct))


def summarize_runs_by_model(
    ground_truth: pd.DataFrame,
    repeated_predictions: pd.DataFrame | None,
) -> pd.DataFrame:
    """Summarize each repeated run separately at the model level."""
    if (
        repeated_predictions is None
        or repeated_predictions.empty
        or "run_id" not in repeated_predictions.columns
    ):
        return pd.DataFrame()

    rows = []
    for run_id, run_predictions in repeated_predictions.groupby("run_id"):
        metrics = compute_metrics(ground_truth, run_predictions)
        summary = summary_by_model(metrics)
        if summary.empty:
            continue
        summary = summary.copy()
        summary.insert(0, "run_id", run_id)
        rows.append(summary)

    if not rows:
        return pd.DataFrame()
    return pd.concat(rows, ignore_index=True)


def _std_or_nan(series: pd.Series) -> float:
    values = series.dropna()
    if len(values) <= 1:
        return float("nan")
    return float(values.std(ddof=1))


def continuous_row_score(y_true: float, y_pred: float | None) -> float:
    """Continuous, floor-free row score in [0, 1].

    For a nonzero reference: ``max(0, 1 - |pred - ref| / |ref|)``.
    For a zero reference: 1 if the prediction is exactly 0, else 0
    (any nonzero prediction is fully wrong).

    With this formulation booleans encoded as 0/1 fall out naturally:
    a wrong eligibility call has |err| = 1 = |ref|, so the score is 0;
    a right call has |err| = 0, score 1.
    """
    if y_pred is None:
        return 0.0
    try:
        if pd.isna(y_pred):
            return 0.0
    except (TypeError, ValueError):
        return 0.0
    ref = float(y_true)
    pred = float(y_pred)
    if ref == 0.0:
        return 1.0 if pred == 0.0 else 0.0
    return max(0.0, 1.0 - abs(pred - ref) / abs(ref))


def bounded_row_score(variable: str, y_true: float, y_pred: float | None) -> float:
    """Variable-aware bounded row score.

    Amount outputs use the continuous relative-error score. Binary outputs use
    exact 0/1 matching; non-0/1 numeric answers violate the response contract
    and receive no credit.
    """
    if metric_type_for_output(variable) == "binary" or variable in BINARY_PROGRAMS:
        return row_hit_scores(variable, y_true, y_pred)["exact"]
    return continuous_row_score(y_true, y_pred)


def row_hit_scores(
    variable: str,
    y_true: float,
    y_pred: float | None,
) -> dict[str, float]:
    """Per-row exact/tolerance hit scores used by the headline rankings."""
    if y_pred is None:
        return {
            "exact": 0.0,
            "within_1pct": 0.0,
            "within_5pct": 0.0,
            "within_10pct": 0.0,
            "threshold_score": 0.0,
        }
    try:
        if pd.isna(y_pred):
            return {
                "exact": 0.0,
                "within_1pct": 0.0,
                "within_5pct": 0.0,
                "within_10pct": 0.0,
                "threshold_score": 0.0,
            }
    except (TypeError, ValueError):
        return {
            "exact": 0.0,
            "within_1pct": 0.0,
            "within_5pct": 0.0,
            "within_10pct": 0.0,
            "threshold_score": 0.0,
        }

    metric_type = metric_type_for_output(variable)
    if metric_type == "binary" or variable in BINARY_PROGRAMS:
        true_flag = binary_flag(y_true)
        pred_flag = binary_flag(y_pred)
        hit = float(
            true_flag is not None and pred_flag is not None and pred_flag == true_flag
        )
        return {
            "exact": hit,
            "within_1pct": hit,
            "within_5pct": hit,
            "within_10pct": hit,
            "threshold_score": hit,
        }

    y_true_arr = np.array([y_true], dtype=float)
    y_pred_arr = np.array([y_pred], dtype=float)
    exact = exact_amount_match(
        y_true_arr,
        y_pred_arr,
        absolute_tolerance=1.0,
    )
    within_1pct = within_tolerance(y_true_arr, y_pred_arr, tolerance=0.01)
    within_5pct = within_tolerance(y_true_arr, y_pred_arr, tolerance=0.05)
    within_10pct = within_tolerance(y_true_arr, y_pred_arr, tolerance=0.10)
    return {
        "exact": exact,
        "within_1pct": within_1pct,
        "within_5pct": within_5pct,
        "within_10pct": within_10pct,
        "threshold_score": float(
            np.mean([exact, within_1pct, within_5pct, within_10pct])
        ),
    }


def _signed_contributions(ground_truth: pd.DataFrame) -> pd.DataFrame:
    """Compute the signed and absolute contribution of each cell to net income.

    Adds three columns to a copy of the input:

    - ``net_income_sign``: +1 for benefits / refundable credits, -1 for taxes.
    - ``signed_contribution``: the signed dollar effect on net income.
      Amount cells: ``value * net_income_sign``.
      Binary cells with a paired ``impact_weight`` value:
      ``value * impact_weight * net_income_sign``
      (the paired value is added when the LLM predicts "eligible", $0
      otherwise — for the reference, ``value`` is 1 if truly eligible).
    - ``abs_contribution``: ``|signed_contribution|``. Used as ``|ref|``
      in the bounded weighting denominator.
    """
    df = ground_truth.copy()
    df["net_income_sign"] = df["variable"].map(net_income_sign_for_output)
    if "impact_weight" in df.columns:
        explicit = pd.to_numeric(df["impact_weight"], errors="coerce")
    else:
        explicit = pd.Series(pd.NA, index=df.index, dtype="Float64")
    explicit_filled = explicit.fillna(1.0)
    # For amount cells the multiplier is 1 (so signed = value*sign);
    # for binary cells the multiplier is the paired dollar value (so signed
    # = boolean * paired_value * sign, i.e. paired value when eligible).
    df["signed_contribution"] = df["value"] * explicit_filled * df["net_income_sign"]
    df["abs_contribution"] = df["signed_contribution"].abs()
    return df


def household_net_income_by_scenario(
    ground_truth: pd.DataFrame,
    market_income_by_scenario: dict[str, float] | pd.Series,
) -> pd.Series:
    """Net income per scenario: market income + signed program contributions.

    Booleans contribute their paired per-capita value when eligible.
    """
    df = _signed_contributions(ground_truth)
    signed_total = df.groupby("scenario_id")["signed_contribution"].sum()
    market = pd.Series(market_income_by_scenario)
    market = pd.to_numeric(market, errors="coerce").fillna(0.0)
    market = market.reindex(signed_total.index, fill_value=0.0)
    return market + signed_total


def _output_group_series(variables: pd.Series) -> pd.Series:
    return variables.map(output_group_id)


def _country_from_scenarios(scenarios: pd.DataFrame | None) -> str | None:
    if (
        scenarios is None
        or scenarios.empty
        or "country" not in scenarios.columns
        or scenarios["country"].dropna().empty
    ):
        return None
    countries = scenarios["country"].dropna().astype(str).str.lower().unique()
    return str(countries[0]) if len(countries) == 1 else None


def _output_groups_for_ground_truth(ground_truth: pd.DataFrame) -> list[str]:
    if ground_truth.empty or "variable" not in ground_truth.columns:
        return []
    return list(dict.fromkeys(_output_group_series(ground_truth["variable"])))


def _row_weights_for_ground_truth(
    ground_truth: pd.DataFrame,
    weights: pd.Series,
    *,
    normalize_per_scenario: bool = True,
) -> pd.DataFrame:
    """Expand output-group weights to concrete scenario-variable row weights."""
    if ground_truth.empty:
        return pd.DataFrame(columns=["scenario_id", "variable", "weight"])
    rows = ground_truth[["scenario_id", "variable"]].drop_duplicates().copy()
    rows["output_group"] = _output_group_series(rows["variable"])
    rows["group_weight"] = rows["output_group"].map(weights).fillna(0.0)
    counts = rows.groupby(["scenario_id", "output_group"])["variable"].transform(
        "count"
    )
    rows["weight"] = np.where(counts > 0, rows["group_weight"] / counts, 0.0)
    if normalize_per_scenario:
        sums = rows.groupby("scenario_id")["weight"].transform("sum")
        rows["weight"] = np.where(sums > 0, rows["weight"] / sums, 0.0)
    return rows[["scenario_id", "variable", "weight"]]


def _pick_weights(
    ground_truth: pd.DataFrame, weights: pd.Series, country: str | None
) -> dict[tuple[str, str], Fraction]:
    """What each output is worth when two readings of its household are compared.

    The published population weights are taken as the decimals they are written as,
    so 0.1 + 0.3 ties with 0.4. A household's outputs share one normalizing factor,
    which can't change the comparison and is left out. ``weights`` are the group
    weights the headline uses; without a country they come from the sample.
    """
    if country is None:
        worth = {group: as_written(w) for group, w in weights.items()}
    else:
        published = load_population_weight_payload(as_decimals=True)
        published = published["countries"][country]["weights"]["household"]
        worth = {group: Fraction(published[group]) for group in weights.index}
    rows = ground_truth[["scenario_id", "variable"]].drop_duplicates().astype(str)
    groups = list(zip(rows["scenario_id"], _output_group_series(rows["variable"])))
    size = Counter(groups)
    return {
        (scenario, variable): worth.get(key[1], Fraction(0)) / size[key]
        for scenario, variable, key in zip(
            rows["scenario_id"], rows["variable"], groups, strict=True
        )
    }


def _positive_weight_scenarios(row_weights: pd.DataFrame) -> set[str]:
    """Scenario ids whose kept rows carry strictly-positive total weight.

    After program/reference filtering a household can be left with only rows
    whose output group has weight 0, so its within-household renormalization
    denominator is 0 (reachable in production via a zero-population-weight group
    such as ``local_income_tax``). Those households are excluded from the
    equal-household mean — counting them at score 0 would punish models on
    households where nothing was scoreable. This matches the TypeScript scorer's
    ``if (denominator <= 0) continue`` guard (see issue #69).
    """
    if row_weights.empty or "scenario_id" not in row_weights.columns:
        return set()
    totals = row_weights.groupby("scenario_id")["weight"].sum()
    return {str(scenario_id) for scenario_id, total in totals.items() if total > 0}


def _drop_zero_weight_households(
    merged: pd.DataFrame,
    row_weights: pd.DataFrame,
) -> pd.DataFrame:
    """Keep only rows from households with strictly-positive total weight.

    Drops every row belonging to a zero-weight household so those households are
    excluded from the downstream equal-household mean. If no household has
    positive weight the result is empty, which propagates upward as the model
    being absent from the score table (missing rather than 0).
    """
    keep = _positive_weight_scenarios(row_weights)
    if not keep:
        return merged.iloc[0:0]
    return merged[merged["scenario_id"].astype(str).isin(keep)]


def bounded_global_variable_weights(
    ground_truth: pd.DataFrame,
    market_income_by_scenario: dict[str, float] | pd.Series,
    country: str | None = None,
    *,
    method: str | None = None,
) -> pd.Series:
    """Bounded global variable weights.

    Country analyses require complete household population weights by default.
    Use ``method="sample"`` for an ad hoc calculation on the supplied rows.
    Countryless analyses default to that sample method.

    The ``max(...)`` denominator caps per-household shares at 1 (in the
    cancellation case where taxes and benefits sum to more than net income)
    and dwarfs tiny programs in high-earning households (so a $1 benefit
    to a $200k household gets share ≈ 5e-6, not 100%).
    """
    if country is not None and not country.strip():
        raise ValueError("Expected a nonempty country.")
    if method is None:
        method = "population" if country is not None else "sample"
    if method == "population":
        if country is None:
            raise ValueError("Population weights require a country.")
        return required_population_weight_series(
            country, "household", _output_groups_for_ground_truth(ground_truth)
        )
    if method != "sample":
        raise ValueError("Weight method must be 'population' or 'sample'.")

    df = _signed_contributions(ground_truth)
    df["output_group"] = _output_group_series(df["variable"])
    abs_total = df.groupby("scenario_id")["abs_contribution"].sum()
    net_income = household_net_income_by_scenario(
        ground_truth, market_income_by_scenario
    )
    denom = pd.concat([net_income.abs(), abs_total], axis=1).max(axis=1)
    denom = denom.reindex(df["scenario_id"].values).values
    shares = np.where(
        denom > 0,
        df["abs_contribution"].values / np.where(denom > 0, denom, 1.0),
        0.0,
    )
    df["share"] = shares
    # Average each output group's share across ALL scenarios in the benchmark,
    # not just scenarios where the group appears — otherwise an output that
    # applies only to households with a 6th child gets inflated weight because
    # the denominator collapses to the handful of households that have one.
    total_scenarios = df["scenario_id"].nunique()
    raw = df.groupby("output_group")["share"].sum() / max(total_scenarios, 1)
    return normalize_weights(raw)


def bounded_household_scores(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    market_income_by_scenario: dict[str, float] | pd.Series,
    country: str | None = None,
    *,
    accepted: AcceptedReadings | None = None,
) -> pd.DataFrame:
    """Score each model using bounded global variable weights × continuous row score.

    Returns one row per (model, scenario_id) with the household score,
    plus the model-level mean.
    """
    if ground_truth.empty or predictions.empty:
        return pd.DataFrame(columns=["model", "scenario_id", "score"])
    weights = bounded_global_variable_weights(
        ground_truth,
        market_income_by_scenario,
        country=country,
    )
    row_weights = _row_weights_for_ground_truth(ground_truth, weights)
    models = sorted(predictions["model"].dropna().unique())
    grid = (
        ground_truth.assign(_k=1)
        .merge(pd.DataFrame({"model": models, "_k": 1}), on="_k")
        .drop(columns="_k")
    )
    merged = grid.merge(
        predictions[["model", "scenario_id", "variable", "prediction"]],
        on=["model", "scenario_id", "variable"],
        how="left",
    )
    merged = _under_accepted_readings(merged, accepted)
    merged["row_score"] = [
        bounded_row_score(variable, t, p)
        for variable, t, p in zip(
            merged["variable"],
            merged["value"],
            merged["prediction"],
            strict=True,
        )
    ]
    merged = merged.merge(row_weights, on=["scenario_id", "variable"], how="left")
    merged["weight"] = merged["weight"].fillna(0.0)
    merged = _drop_zero_weight_households(merged, row_weights)
    merged["weighted"] = merged["row_score"] * merged["weight"]
    return (
        merged.groupby(["model", "scenario_id"])["weighted"]
        .sum()
        .rename("score")
        .reset_index()
    )


def weighted_hit_rate_scores_by_model(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    market_income_by_scenario: dict[str, float] | pd.Series,
    country: str | None = None,
    *,
    accepted: AcceptedReadings | None = None,
) -> pd.DataFrame:
    """Household-equal exact and tolerance hit rates using population weights.

    This is the canonical headline ranking path: output-group weights are
    derived from the full source population, split across concrete rows inside
    each household, renormalized within that household, and then averaged with
    equal household weight.
    """
    columns = [
        "model",
        "weighted_exact",
        "weighted_within_1pct",
        "weighted_within_5pct",
        "weighted_within_10pct",
        "weighted_threshold_score",
    ]
    if ground_truth.empty or predictions.empty:
        return pd.DataFrame(columns=columns)

    weights = bounded_global_variable_weights(
        ground_truth,
        market_income_by_scenario,
        country=country,
    )
    row_weights = _row_weights_for_ground_truth(ground_truth, weights)
    models = sorted(predictions["model"].dropna().unique())
    grid = (
        ground_truth.assign(_k=1)
        .merge(pd.DataFrame({"model": models, "_k": 1}), on="_k")
        .drop(columns="_k")
    )
    merged = grid.merge(
        predictions[["model", "scenario_id", "variable", "prediction"]],
        on=["model", "scenario_id", "variable"],
        how="left",
    )
    merged = _under_accepted_readings(merged, accepted)
    scores = [
        row_hit_scores(variable, y_true, y_pred)
        for variable, y_true, y_pred in zip(
            merged["variable"],
            merged["value"],
            merged["prediction"],
            strict=True,
        )
    ]
    for column in [
        "exact",
        "within_1pct",
        "within_5pct",
        "within_10pct",
        "threshold_score",
    ]:
        merged[column] = [score[column] for score in scores]
    merged = merged.merge(row_weights, on=["scenario_id", "variable"], how="left")
    merged["weight"] = merged["weight"].fillna(0.0)
    merged = _drop_zero_weight_households(merged, row_weights)
    for column in [
        "exact",
        "within_1pct",
        "within_5pct",
        "within_10pct",
        "threshold_score",
    ]:
        merged[f"weighted_{column}"] = merged[column] * merged["weight"]

    household = (
        merged.groupby(["model", "scenario_id"])[
            [
                "weighted_exact",
                "weighted_within_1pct",
                "weighted_within_5pct",
                "weighted_within_10pct",
                "weighted_threshold_score",
            ]
        ]
        .sum()
        .reset_index()
    )
    return (
        household.groupby("model")[
            [
                "weighted_exact",
                "weighted_within_1pct",
                "weighted_within_5pct",
                "weighted_within_10pct",
                "weighted_threshold_score",
            ]
        ]
        .mean()
        .reset_index()
    )


def household_headline_scores(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    market_income_by_scenario: dict[str, float] | pd.Series,
    country: str | None = None,
    *,
    metric: str = "within_1pct",
    accepted: AcceptedReadings | None = None,
) -> pd.DataFrame:
    """Per-(model, scenario) household hit score for a single headline metric.

    This is the household-level building block of
    :func:`weighted_hit_rate_scores_by_model`: output-group weights come from the
    full source population, are split across the concrete rows inside each
    household and renormalized within that household, then combined with the
    per-row hit indicator for ``metric``. Averaging the returned ``score`` across
    scenarios with equal household weight reproduces the model-level headline
    rate; keeping it at household granularity is what lets callers resample
    households for a bootstrap confidence interval.

    ``metric`` is one of the keys returned by :func:`row_hit_scores`
    (``exact``, ``within_1pct``, ``within_5pct``, ``within_10pct``,
    ``threshold_score``).
    """
    columns = ["model", "scenario_id", "score"]
    if ground_truth.empty or predictions.empty:
        return pd.DataFrame(columns=columns)
    weights = bounded_global_variable_weights(
        ground_truth,
        market_income_by_scenario,
        country=country,
    )
    row_weights = _row_weights_for_ground_truth(ground_truth, weights)
    models = sorted(predictions["model"].dropna().unique())
    grid = (
        ground_truth.assign(_k=1)
        .merge(pd.DataFrame({"model": models, "_k": 1}), on="_k")
        .drop(columns="_k")
    )
    merged = grid.merge(
        predictions[["model", "scenario_id", "variable", "prediction"]],
        on=["model", "scenario_id", "variable"],
        how="left",
    )
    merged = _under_accepted_readings(merged, accepted)
    merged["hit"] = [
        row_hit_scores(variable, y_true, y_pred)[metric]
        for variable, y_true, y_pred in zip(
            merged["variable"],
            merged["value"],
            merged["prediction"],
            strict=True,
        )
    ]
    merged = merged.merge(row_weights, on=["scenario_id", "variable"], how="left")
    merged["weight"] = merged["weight"].fillna(0.0)
    merged = _drop_zero_weight_households(merged, row_weights)
    merged["weighted"] = merged["hit"] * merged["weight"]
    return (
        merged.groupby(["model", "scenario_id"])["weighted"]
        .sum()
        .rename("score")
        .reset_index()
    )


def bootstrap_headline_cis(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    market_income_by_scenario: dict[str, float] | pd.Series,
    country: str | None = None,
    *,
    metric: str = "within_1pct",
    n_boot: int = 2000,
    seed: int = SEED,
    ci: float = 0.95,
    accepted: AcceptedReadings | None = None,
) -> pd.DataFrame:
    """Bootstrap confidence intervals for the household-equal headline metric.

    The benchmark scores each model as the mean over households of a
    population-weighted within-household hit rate. With only ~100 households the
    sampling uncertainty on that mean is non-trivial, so this resamples the
    households (scenarios) with replacement ``n_boot`` times — the resampling
    unit is the household, carried with its full output vector so
    within-household output correlations are preserved — and reports percentile
    intervals.

    The same resampled household set is used for every model in each replicate
    (a paired bootstrap), so the replicate-level ranks are comparable and the
    reported rank range reflects genuine ordering uncertainty.

    This is a reporting helper for the manuscript; the leaderboard/app render
    point estimates only.

    Returns one row per model with ``model``, ``point``, ``lo``, ``hi`` (all in
    [0, 1] like the other scorers), the point-estimate ``rank`` (1 = best), and
    the percentile ``rank_lo`` / ``rank_hi``, sorted by ``point`` descending.
    """
    columns = ["model", "point", "lo", "hi", "rank", "rank_lo", "rank_hi"]
    household = household_headline_scores(
        ground_truth,
        predictions,
        market_income_by_scenario,
        country=country,
        metric=metric,
        accepted=accepted,
    )
    if household.empty:
        return pd.DataFrame(columns=columns)

    wide = household.pivot(index="scenario_id", columns="model", values="score").fillna(
        0.0
    )
    models = list(wide.columns)
    scores = wide.to_numpy()  # (n_households, n_models)
    n = scores.shape[0]
    point = scores.mean(axis=0)

    lower_q = (1.0 - ci) / 2.0
    upper_q = 1.0 - lower_q
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, n, size=(n_boot, n))
    replicate_means = scores[draws].mean(axis=1)  # (n_boot, n_models)
    lo = np.quantile(replicate_means, lower_q, axis=0)
    hi = np.quantile(replicate_means, upper_q, axis=0)

    # Rank within each replicate (1 = best). Counting only strictly-greater
    # competitors makes ties share the better rank.
    replicate_ranks = (
        replicate_means[:, None, :] > replicate_means[:, :, None] + 1e-12
    ).sum(axis=2) + 1
    point_rank = (point[None, :] > point[:, None] + 1e-12).sum(axis=1) + 1
    rank_lo = np.quantile(replicate_ranks, lower_q, axis=0)
    rank_hi = np.quantile(replicate_ranks, upper_q, axis=0)

    out = pd.DataFrame(
        {
            "model": models,
            "point": point,
            "lo": lo,
            "hi": hi,
            "rank": point_rank.astype(int),
            "rank_lo": np.floor(rank_lo).astype(int),
            "rank_hi": np.ceil(rank_hi).astype(int),
        }
    )
    return out.sort_values(["point", "model"], ascending=[False, True]).reset_index(
        drop=True
    )


def amount_accuracy_by_model(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    market_income_by_scenario: dict[str, float] | pd.Series,
    country: str | None = None,
    *,
    accepted: AcceptedReadings | None = None,
) -> pd.DataFrame:
    """Amount accuracy: weighted continuous row score over dollar cells where ref ≠ 0.

    Conditional on amount-type variables with nonzero references — booleans
    and zero-ref dollar cells are excluded because amount accuracy is about
    "did you get the magnitude roughly right", not "did you predict the
    eligibility / zero call". Per-household weights are the global variable
    weights from :func:`bounded_global_variable_weights`, renormalized within
    each household across the eligible cells. Households are averaged with
    equal weight.
    """
    if ground_truth.empty or predictions.empty:
        return pd.DataFrame(columns=["model", "amount_accuracy"])
    weights = bounded_global_variable_weights(
        ground_truth,
        market_income_by_scenario,
        country=country,
    )
    gt = ground_truth.copy()
    gt["metric_type"] = gt["variable"].map(metric_type_for_output)
    if "impact_weight" in gt.columns:
        explicit = pd.to_numeric(gt["impact_weight"], errors="coerce")
    else:
        explicit = pd.Series(pd.NA, index=gt.index, dtype="Float64")
    is_amount = (
        (gt["metric_type"] != "binary")
        & (~gt["variable"].isin(BINARY_PROGRAMS))
        & explicit.isna()
    )
    amount_rows = gt[is_amount & (gt["value"].abs() > 0)]
    row_weights = _row_weights_for_ground_truth(
        amount_rows,
        weights,
        normalize_per_scenario=False,
    )
    models = sorted(predictions["model"].dropna().unique())
    grid = (
        amount_rows.assign(_k=1)
        .merge(pd.DataFrame({"model": models, "_k": 1}), on="_k")
        .drop(columns="_k")
    )
    merged = grid.merge(
        predictions[["model", "scenario_id", "variable", "prediction"]],
        on=["model", "scenario_id", "variable"],
        how="left",
    )
    merged = _under_accepted_readings(merged, accepted)
    merged["row_score"] = [
        bounded_row_score(variable, t, p)
        for variable, t, p in zip(
            merged["variable"],
            merged["value"],
            merged["prediction"],
            strict=True,
        )
    ]
    merged = merged.merge(row_weights, on=["scenario_id", "variable"], how="left")
    merged["weight"] = merged["weight"].fillna(0.0)
    merged["weighted_score"] = merged["row_score"] * merged["weight"]
    household_agg = merged.groupby(["model", "scenario_id"]).agg(
        num=("weighted_score", "sum"),
        den=("weight", "sum"),
    )
    household_agg["amount_accuracy"] = np.where(
        household_agg["den"] > 0,
        household_agg["num"]
        / household_agg["den"].where(household_agg["den"] > 0, 1.0),
        1.0,
    )
    return (
        household_agg.reset_index()
        .groupby("model")["amount_accuracy"]
        .mean()
        .reset_index()
    )


def _weighted_household_scores(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    weights: pd.Series,
    per_household_normalize: bool = True,
    *,
    accepted: AcceptedReadings | None = None,
) -> pd.DataFrame:
    """Helper: row_score * weight summed per household and averaged per model.

    When ``per_household_normalize`` is True, weights are renormalized within
    each scenario so that a household's weights sum to 1 over the variables it
    actually has. This keeps the score in [0, 1] regardless of how many of the
    benchmark's variables apply to that scenario.
    """
    if ground_truth.empty or predictions.empty:
        return pd.DataFrame(columns=["model", "score"])
    row_weights = _row_weights_for_ground_truth(
        ground_truth,
        weights,
        normalize_per_scenario=per_household_normalize,
    )
    models = sorted(predictions["model"].dropna().unique())
    grid = (
        ground_truth.assign(_k=1)
        .merge(pd.DataFrame({"model": models, "_k": 1}), on="_k")
        .drop(columns="_k")
    )
    merged = grid.merge(
        predictions[["model", "scenario_id", "variable", "prediction"]],
        on=["model", "scenario_id", "variable"],
        how="left",
    )
    merged = _under_accepted_readings(merged, accepted)
    merged["row_score"] = [
        bounded_row_score(variable, t, p)
        for variable, t, p in zip(
            merged["variable"],
            merged["value"],
            merged["prediction"],
            strict=True,
        )
    ]
    merged = merged.merge(row_weights, on=["scenario_id", "variable"], how="left")
    merged["weight"] = merged["weight"].fillna(0.0)
    merged = _drop_zero_weight_households(merged, row_weights)
    merged["weighted"] = merged["row_score"] * merged["weight"]
    household = (
        merged.groupby(["model", "scenario_id"])["weighted"]
        .sum()
        .rename("score")
        .reset_index()
    )
    return household.groupby("model")["score"].mean().reset_index()


def equal_weight_scores_by_model(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    country: str | None = None,
    *,
    accepted: AcceptedReadings | None = None,
) -> pd.DataFrame:
    """Equal-output-weight scores: each variable gets weight 1/K, then per-row
    scores are averaged within a household and households are averaged with
    equal weight.
    """
    if ground_truth.empty or predictions.empty:
        return pd.DataFrame(columns=["model", "equal_score"])
    output_groups = _output_groups_for_ground_truth(ground_truth)
    if country is not None:
        population_weights = required_population_weight_series(
            country, "equal", output_groups
        )
        out = _weighted_household_scores(
            ground_truth, predictions, population_weights, accepted=accepted
        )
        return out.rename(columns={"score": "equal_score"})
    if not output_groups:
        return pd.DataFrame(columns=["model", "equal_score"])
    weights = pd.Series(1.0 / len(output_groups), index=output_groups)
    out = _weighted_household_scores(
        ground_truth, predictions, weights, accepted=accepted
    )
    return out.rename(columns={"score": "equal_score"})


def aggregate_global_variable_weights(
    ground_truth: pd.DataFrame,
    country: str | None = None,
) -> pd.Series:
    """Budget-weighted (aggregate-impact) per-variable weights.

    Each variable's weight is its share of total absolute reference dollars
    across the benchmark. Booleans contribute their paired ``impact_weight``
    value when eligible.
    """
    if ground_truth.empty:
        return pd.Series(dtype=float)
    output_groups = _output_groups_for_ground_truth(ground_truth)
    if country is not None:
        return required_population_weight_series(country, "aggregate", output_groups)
    gt = ground_truth.copy()
    gt["output_group"] = _output_group_series(gt["variable"])
    if "impact_weight" in gt.columns:
        explicit = pd.to_numeric(gt["impact_weight"], errors="coerce").abs()
        gt["abs_value"] = explicit.fillna(gt["value"].abs())
    else:
        gt["abs_value"] = gt["value"].abs()
    totals = gt.groupby("output_group")["abs_value"].sum()
    return normalize_weights(totals)


def equal_global_variable_weights(
    ground_truth: pd.DataFrame,
    country: str | None = None,
) -> pd.Series:
    """Equal per-variable weights: ``1 / K`` across the benchmark's unique outputs."""
    if ground_truth.empty:
        return pd.Series(dtype=float)
    output_groups = _output_groups_for_ground_truth(ground_truth)
    if country is not None:
        return required_population_weight_series(country, "equal", output_groups)
    if not output_groups:
        return pd.Series(dtype=float)
    return pd.Series(1.0 / len(output_groups), index=output_groups)


def aggregate_weight_scores_by_model(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    country: str | None = None,
    *,
    accepted: AcceptedReadings | None = None,
) -> pd.DataFrame:
    """Budget-weighted (aggregate-impact) scores: each variable's weight is its
    share of total absolute reference dollars across the benchmark. Booleans
    contribute their paired ``impact_weight`` value when eligible.
    """
    if ground_truth.empty or predictions.empty:
        return pd.DataFrame(columns=["model", "aggregate_score"])
    weights = aggregate_global_variable_weights(ground_truth, country=country)
    if weights.empty:
        return pd.DataFrame(columns=["model", "aggregate_score"])
    out = _weighted_household_scores(
        ground_truth, predictions, weights, accepted=accepted
    )
    return out.rename(columns={"score": "aggregate_score"})


def participation_accuracy_by_model(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    *,
    accepted: AcceptedReadings | None = None,
) -> pd.DataFrame:
    """Participation accuracy: cell-level binary check.

    For amount cells: a match means ``(pred == 0)`` iff ``(ref == 0)``.
    For boolean cells: a match means the parsed prediction is exactly the same
    0/1 flag as the reference.
    Reported as a fraction of all cells (across all scenarios and variables).
    """
    if ground_truth.empty or predictions.empty:
        return pd.DataFrame(columns=["model", "participation_accuracy"])
    gt = ground_truth.copy()
    gt["metric_type"] = gt["variable"].map(metric_type_for_output)
    if "impact_weight" in gt.columns:
        explicit = pd.to_numeric(gt["impact_weight"], errors="coerce")
    else:
        explicit = pd.Series(pd.NA, index=gt.index, dtype="Float64")
    gt["is_binary"] = (
        (gt["metric_type"] == "binary")
        | gt["variable"].isin(BINARY_PROGRAMS)
        | explicit.notna()
    )
    models = sorted(predictions["model"].dropna().unique())
    grid = (
        gt.assign(_k=1)
        .merge(pd.DataFrame({"model": models, "_k": 1}), on="_k")
        .drop(columns="_k")
    )
    merged = grid.merge(
        predictions[["model", "scenario_id", "variable", "prediction"]],
        on=["model", "scenario_id", "variable"],
        how="left",
    )
    merged = _under_accepted_readings(merged, accepted)

    def _match(row):
        ref = row["value"]
        pred = row["prediction"]
        if pred is None or pd.isna(pred):
            return False
        if row["is_binary"]:
            pred_flag = binary_flag(pred)
            ref_flag = binary_flag(ref)
            return (
                pred_flag is not None and ref_flag is not None and pred_flag == ref_flag
            )
        return (float(ref) == 0.0) == (float(pred) == 0.0)

    merged["match"] = merged.apply(_match, axis=1)
    return (
        merged.groupby("model")["match"]
        .mean()
        .rename("participation_accuracy")
        .reset_index()
    )


def score_single_prediction(
    variable: str,
    y_true: float,
    y_pred: float | None,
) -> float:
    """Score one prediction using the bounded continuous row score."""
    return bounded_row_score(variable, y_true, y_pred)


def threshold_score_single_prediction(
    variable: str,
    y_true: float,
    y_pred: float | None,
) -> float:
    """Average exact and tolerance hit indicators for one prediction."""
    return row_hit_scores(variable, y_true, y_pred)["threshold_score"]


def run_stability_by_model(run_model_summary: pd.DataFrame) -> pd.DataFrame:
    """Aggregate repeated-run stability metrics by model."""
    if run_model_summary.empty:
        return pd.DataFrame()

    return (
        run_model_summary.groupby("model")
        .agg(
            run_count=("run_id", "nunique"),
            score_run_mean=("mean_score", "mean"),
            score_run_std=("mean_score", _std_or_nan),
            score_run_min=("mean_score", "min"),
            score_run_max=("mean_score", "max"),
            within10pct_run_mean=("mean_within_10pct", "mean"),
            within10pct_run_std=("mean_within_10pct", _std_or_nan),
            within10pct_run_min=("mean_within_10pct", "min"),
            within10pct_run_max=("mean_within_10pct", "max"),
            mae_run_mean=("mean_mae", "mean"),
            mae_run_std=("mean_mae", _std_or_nan),
            coverage_run_mean=("mean_coverage", "mean"),
            coverage_run_std=("mean_coverage", _std_or_nan),
            accuracy_run_mean=("mean_accuracy", "mean"),
            accuracy_run_std=("mean_accuracy", _std_or_nan),
        )
        .reset_index()
    )


def _under_accepted_readings(
    merged: pd.DataFrame, accepted: AcceptedReadings | None
) -> pd.DataFrame:
    """Rows scored against the reading their model is given, where the run's
    readings record accepts more than one (see policybench.reference_readings)."""
    return merged if accepted is None else accepted.score_against(merged)


def accepted_readings_for(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    readings: list[dict] | None,
    market_income_by_scenario: dict[str, float] | pd.Series,
    country: str | None = None,
) -> AcceptedReadings | None:
    """Pick each model's reading by the headline rule: the within-household
    weights and the exact match of :func:`weighted_hit_rate_scores_by_model`."""
    if not readings:
        return None
    weights = bounded_global_variable_weights(
        ground_truth, market_income_by_scenario, country=country
    )
    return AcceptedReadings(
        readings,
        pick_readings(
            ground_truth,
            predictions,
            readings,
            _pick_weights(ground_truth, weights, country),
            exact_hits,
        ),
    )


def accepted_readings_in_run(
    country_dir: Path, scored_reference: pd.DataFrame, predictions: pd.DataFrame
) -> AcceptedReadings | None:
    """The picks the headline makes for a run folder, or None where the run has no
    readings record. ``scored_reference`` has the excluded outputs removed."""
    readings = run_readings(country_dir)
    if not readings:
        return None
    if predictions.duplicated(["model", "scenario_id", "variable"]).any():
        raise ReferenceReadingError(
            f"{country_dir}: accepted readings need one answer per model and output"
        )
    scenarios = read_csv(country_dir / "scenarios.csv", dtype={"scenario_id": str})
    # The headline's population weights, never the sample weights that a missing
    # country falls back to.
    country = _country_from_scenarios(scenarios)
    if country is None:
        raise ReferenceReadingError(
            f"{country_dir}: accepted readings need scenarios of one named country"
        )
    return _pick_as_the_headline(
        scored_reference, predictions, readings, scenarios, country
    )


def _pick_as_the_headline(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    readings: list[dict],
    scenarios: pd.DataFrame,
    country: str,
) -> AcceptedReadings:
    """:func:`accepted_readings_for` with the incomes a scenarios table lists."""
    income = pd.to_numeric(scenarios["total_income"], errors="coerce").fillna(0.0)
    by_scenario = dict(zip(scenarios["scenario_id"].astype(str), income, strict=True))
    return accepted_readings_for(
        ground_truth, predictions, readings, by_scenario, country=country
    )


def _expected_prediction_grid(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
) -> pd.DataFrame:
    """Build the full expected model × scenario × variable grid."""
    if (
        ground_truth.empty
        or predictions.empty
        or "model" not in predictions.columns
        or predictions["model"].dropna().empty
    ):
        return pd.DataFrame(columns=["model", "scenario_id", "variable", "value"])

    models = pd.DataFrame({"model": sorted(predictions["model"].dropna().unique())})
    expected = ground_truth.assign(_join_key=1).merge(
        models.assign(_join_key=1),
        on="_join_key",
    )
    return expected.drop(columns="_join_key")


def _prediction_detail_rows(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    *,
    accepted: AcceptedReadings | None = None,
) -> pd.DataFrame:
    """Build one row per expected prediction, preserving missing rows as misses."""
    expected = _expected_prediction_grid(ground_truth, predictions)
    if expected.empty:
        return pd.DataFrame(
            columns=[
                "model",
                "scenario_id",
                "variable",
                "value",
                "prediction",
                "explanation",
                "prediction_error",
                "parsed",
                "error",
                "score",
                "bounded_score",
                "threshold_score",
                "exact",
                "within_1pct",
                "within_5pct",
                "within_10pct",
                "annotation",
                "failure_source",
                "failure_subtype",
                "case_annotation",
                "case_failure_sources",
                "case_failure_subtypes",
                "reference_explanation",
            ]
        )

    prediction_columns = ["model", "scenario_id", "variable", "prediction"]
    optional_columns = [
        column
        for column in [
            "explanation",
            "error",
            "annotation",
            "failure_source",
            "failure_subtype",
            "case_annotation",
            "case_failure_sources",
            "case_failure_subtypes",
            "judged_reference",
            "scored_against",
            "case_judged_reference",
            "case_scored_against",
            "reference_explanation",
        ]
        if column in predictions.columns
    ]
    prediction_details = predictions[prediction_columns + optional_columns].rename(
        columns={"error": "prediction_error"}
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
    if "annotation" not in merged.columns:
        merged["annotation"] = pd.NA
    if "failure_source" not in merged.columns:
        merged["failure_source"] = pd.NA
    if "failure_subtype" not in merged.columns:
        merged["failure_subtype"] = pd.NA
    if "case_annotation" not in merged.columns:
        merged["case_annotation"] = pd.NA
    if "case_failure_sources" not in merged.columns:
        merged["case_failure_sources"] = pd.NA
    if "case_failure_subtypes" not in merged.columns:
        merged["case_failure_subtypes"] = pd.NA
    if "reference_explanation" not in merged.columns:
        merged["reference_explanation"] = pd.NA

    merged = _under_accepted_readings(merged, accepted)
    merged["parsed"] = merged["prediction"].notna()
    merged["error"] = np.where(
        merged["parsed"],
        merged["prediction"] - merged["value"],
        np.nan,
    )
    hit_scores = [
        row_hit_scores(variable, y_true, y_pred)
        for variable, y_true, y_pred in zip(
            merged["variable"],
            merged["value"],
            merged["prediction"],
            strict=True,
        )
    ]
    for column in [
        "exact",
        "within_1pct",
        "within_5pct",
        "within_10pct",
        "threshold_score",
    ]:
        merged[column] = [score[column] for score in hit_scores]
    merged["bounded_score"] = [
        bounded_row_score(variable, y_true, y_pred)
        for variable, y_true, y_pred in zip(
            merged["variable"],
            merged["value"],
            merged["prediction"],
            strict=True,
        )
    ]
    return merged


def compute_metrics(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    *,
    accepted: AcceptedReadings | None = None,
) -> pd.DataFrame:
    """Compute metrics by model and variable.

    Args:
        ground_truth: DataFrame with columns [scenario_id, variable, value]
        predictions: DataFrame with columns [model, scenario_id, variable, prediction]

    Returns:
        DataFrame with bounded hit-rate scores plus secondary error metrics
    """
    merged = _expected_prediction_grid(ground_truth, predictions).merge(
        predictions[["model", "scenario_id", "variable", "prediction"]],
        on=["model", "scenario_id", "variable"],
        how="left",
    )
    if merged.empty:
        return pd.DataFrame()
    merged = _under_accepted_readings(merged, accepted)
    merged["output_group"] = merged["variable"].map(output_group_id)

    rows = []
    for (model, variable), group in merged.groupby(["model", "output_group"]):
        scored = group.dropna(subset=["prediction"])
        total_n = len(group)
        parsed_n = len(scored)
        coverage = parsed_n / total_n if total_n else float("nan")

        row = {
            "model": model,
            "variable": variable,
            "n": total_n,
            "n_parsed": parsed_n,
            "coverage": coverage,
        }

        if parsed_n == 0:
            row["mae"] = float("nan")
            row["mape"] = float("nan")
            if (
                metric_type_for_output(variable) == "binary"
                or variable in BINARY_PROGRAMS
            ):
                row["accuracy"] = 0.0
            else:
                row["accuracy"] = float("nan")
            row["exact"] = 0.0
            row["within_1pct"] = 0.0
            row["within_5pct"] = 0.0
            row["within_10pct"] = 0.0
            row["threshold_score"] = 0.0
            row["score"] = 0.0
            rows.append(row)
            continue

        y_true = scored["value"].values
        y_pred = scored["prediction"].values

        metric_type = metric_type_for_output(variable)
        if metric_type == "binary" or variable in BINARY_PROGRAMS:
            accuracy_score = accuracy(y_true, y_pred) * coverage
            row["mae"] = mean_absolute_error(y_true, y_pred)
            row["mape"] = float("nan")
            row["accuracy"] = accuracy_score
            row["exact"] = accuracy_score
            row["within_1pct"] = accuracy_score
            row["within_5pct"] = accuracy_score
            row["within_10pct"] = accuracy_score
            row["threshold_score"] = accuracy_score
            row["score"] = accuracy_score
        else:
            exact = (
                exact_amount_match(y_true, y_pred, absolute_tolerance=1.0) * coverage
            )
            within_1pct = within_tolerance(y_true, y_pred, tolerance=0.01) * coverage
            within_5pct = within_tolerance(y_true, y_pred, tolerance=0.05) * coverage
            within_10pct = within_tolerance(y_true, y_pred, tolerance=0.10) * coverage
            row["mae"] = mean_absolute_error(y_true, y_pred)
            row["mape"] = mean_absolute_percentage_error(y_true, y_pred)
            row["accuracy"] = float("nan")
            row["exact"] = exact
            row["within_1pct"] = within_1pct
            row["within_5pct"] = within_5pct
            row["within_10pct"] = within_10pct
            row["threshold_score"] = float(
                np.mean([exact, within_1pct, within_5pct, within_10pct])
            )
            row["score"] = (
                float(
                    np.mean(
                        [
                            bounded_row_score(variable, truth, pred)
                            for truth, pred in zip(y_true, y_pred, strict=True)
                        ]
                    )
                )
                * coverage
            )

        rows.append(row)

    return pd.DataFrame(rows)


def summary_by_model(metrics: pd.DataFrame) -> pd.DataFrame:
    """Aggregate metrics by model across all variables."""
    return (
        metrics.groupby("model")
        .agg(
            mean_score=("score", "mean"),
            mean_exact=("exact", "mean"),
            mean_within_1pct=("within_1pct", "mean"),
            mean_within_5pct=("within_5pct", "mean"),
            mean_threshold_score=("threshold_score", "mean"),
            mean_mae=("mae", "mean"),
            mean_mape=("mape", "mean"),
            mean_within_10pct=("within_10pct", "mean"),
            mean_accuracy=("accuracy", "mean"),
            mean_coverage=("coverage", "mean"),
            total_n=("n", "sum"),
            parsed_n=("n_parsed", "sum"),
        )
        .reset_index()
    )


def summary_by_variable(metrics: pd.DataFrame) -> pd.DataFrame:
    """Aggregate metrics by variable across all models."""
    return (
        metrics.groupby("variable")
        .agg(
            mean_score=("score", "mean"),
            mean_exact=("exact", "mean"),
            mean_within_1pct=("within_1pct", "mean"),
            mean_within_5pct=("within_5pct", "mean"),
            mean_threshold_score=("threshold_score", "mean"),
            mean_mae=("mae", "mean"),
            mean_mape=("mape", "mean"),
            mean_within_10pct=("within_10pct", "mean"),
            mean_accuracy=("accuracy", "mean"),
            mean_coverage=("coverage", "mean"),
            total_n=("n", "sum"),
            parsed_n=("n_parsed", "sum"),
        )
        .reset_index()
    )


def _sum_or_nan(series: pd.Series) -> float:
    values = series.dropna()
    if values.empty:
        return float("nan")
    return float(values.sum())


def usage_summary_by_model(predictions: pd.DataFrame) -> pd.DataFrame:
    """Aggregate cost, runtime, and token usage by model."""
    if predictions.empty or "model" not in predictions.columns:
        return pd.DataFrame()

    usage = predictions.copy()
    for column in (
        "error",
        "provider_reported_cost_usd",
        "reconstructed_cost_usd",
        "total_cost_usd",
        "cost_is_estimated",
        "estimated_cost_usd",
        "elapsed_seconds",
        "request_started_at",
        "request_completed_at",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "reasoning_tokens",
        "cached_prompt_tokens",
        "cache_write_prompt_tokens",
    ):
        if column not in usage.columns and column == "error":
            usage[column] = None
        elif column not in usage.columns and column == "cost_is_estimated":
            usage[column] = False
        elif column not in usage.columns:
            usage[column] = float("nan")

    def _wall_clock_seconds(group: pd.Series) -> float:
        # Wall-clock span from absolute call timestamps (#80): concurrent calls
        # overlap, so max(completed) - min(started) is the real duration, not
        # the cumulative request-time sum. NaN when a run predates timestamps.
        completed = usage.loc[group.index, "request_completed_at"]
        started = group
        if started.notna().sum() == 0 or completed.notna().sum() == 0:
            return float("nan")
        return float(completed.max() - started.min())

    return (
        usage.groupby("model")
        .agg(
            total_rows=("variable", "size"),
            parsed_rows=("prediction", lambda s: int(s.notna().sum())),
            error_rows=("error", lambda s: int(s.notna().sum())),
            total_provider_reported_cost_usd=(
                "provider_reported_cost_usd",
                _sum_or_nan,
            ),
            total_reconstructed_cost_usd=("reconstructed_cost_usd", _sum_or_nan),
            total_cost_usd=("total_cost_usd", _sum_or_nan),
            estimated_cost_rows=(
                "cost_is_estimated",
                lambda s: int(s.fillna(False).sum()),
            ),
            total_estimated_cost_usd=("estimated_cost_usd", _sum_or_nan),
            total_elapsed_seconds=("elapsed_seconds", _sum_or_nan),
            wall_clock_seconds=("request_started_at", _wall_clock_seconds),
            first_request_at=("request_started_at", "min"),
            last_request_at=("request_completed_at", "max"),
            prompt_tokens=("prompt_tokens", _sum_or_nan),
            completion_tokens=("completion_tokens", _sum_or_nan),
            total_tokens=("total_tokens", _sum_or_nan),
            reasoning_tokens=("reasoning_tokens", _sum_or_nan),
            cached_prompt_tokens=("cached_prompt_tokens", _sum_or_nan),
            cache_write_prompt_tokens=("cache_write_prompt_tokens", _sum_or_nan),
        )
        .reset_index()
    )


# A household whose recorded request time sums to under this is a disk-cache
# replay, not a provider call: in the frozen US run every replayed household
# sums to under 0.12 s, and the fastest live one takes 1.75 s
# (docs/latency_replay_audit.md).
REPLAYED_HOUSEHOLD_SECONDS = 1.0


def household_latency_seconds(predictions: pd.DataFrame) -> pd.Series:
    """Each household's recorded request time, indexed by (model, scenario_id).

    A row's ``elapsed_seconds`` is its household's request time divided among
    the household's rows, so the household's time is the sum over its rows,
    not the max. A household whose rows carry no time is NaN rather than zero.
    A response the disk cache replays records the lookup's time, a few
    hundredths of a second, as if it were a provider call.
    """
    if predictions.empty or "elapsed_seconds" not in predictions.columns:
        return pd.Series(
            dtype=float,
            index=pd.MultiIndex.from_tuples([], names=["model", "scenario_id"]),
        )
    return predictions.groupby(["model", "scenario_id"])["elapsed_seconds"].sum(
        min_count=1
    )


def model_cost_latency(
    predictions: pd.DataFrame,
    price_overrides: dict[str, dict[str, float]] | None = None,
) -> dict[str, dict[str, float]]:
    """Per-model cost and per-household latency for the leaderboard.

    Cost is the run total in USD (matching :func:`usage_summary_by_model`) plus
    a per-household figure. Latency is the *median* per-household request-time —
    each household's calls summed, then the median across households — which is
    robust to the occasional rate-limit retry that inflates the mean. When a
    model's reconstructed cost is missing (a provider preview model not yet in
    litellm's price map), it is filled from ``price_overrides`` by pricing the
    rows that recorded both prompt and completion token counts. A row missing
    either count adds nothing, as ``eval_no_tools._reconstruct_token_cost``
    prices no such row, and a model with no row to price (Claude Fable 5's
    frozen board rows record no usage) gets no cost, not $0.
    """
    if predictions.empty or "model" not in predictions.columns:
        return {}
    usage = usage_summary_by_model(predictions)
    households = int(predictions["scenario_id"].nunique()) or 1
    latency_median = pd.Series(dtype=float)
    if "elapsed_seconds" in predictions.columns:
        latency_median = (
            household_latency_seconds(predictions).groupby("model").median()
        )
    overrides = price_overrides or {}
    token_columns = ["prompt_tokens", "completion_tokens"]
    priceable = pd.DataFrame(columns=token_columns)
    if set(token_columns) <= set(predictions.columns):
        priceable = (
            predictions.dropna(subset=token_columns)
            .groupby("model")[token_columns]
            .sum()
        )
    out: dict[str, dict[str, float]] = {}
    for _, row in usage.iterrows():
        model = str(row["model"])
        cost = row.get("total_cost_usd")
        if (
            (cost is None or pd.isna(cost))
            and model in overrides
            and row["model"] in priceable.index
        ):
            price = overrides[model]
            prompt, completion = priceable.loc[row["model"], token_columns]
            cost = (
                float(prompt) * price["input"] / 1e6
                + float(completion) * price["output"] / 1e6
            )
        entry: dict[str, float] = {}
        if cost is not None and not pd.isna(cost):
            entry["costUsd"] = _clean_json_number(float(cost))
            entry["costPerHousehold"] = _clean_json_number(float(cost) / households)
        latency = latency_median.get(model)
        if latency is not None and not pd.isna(latency):
            entry["latencySeconds"] = _clean_json_number(float(latency))
        total_tokens = row.get("total_tokens")
        if total_tokens is not None and not pd.isna(total_tokens):
            entry["totalTokens"] = int(total_tokens)
        if entry:
            out[model] = entry
    return out


def validate_dashboard_weights(
    ground_truth: pd.DataFrame, scenarios: pd.DataFrame
) -> str:
    """Check every view before the CLI writes any analysis files."""
    country = _country_from_scenarios(scenarios)
    if not country or scenarios["country"].isna().any():
        raise ValueError(
            "Dashboard export requires one country on every scenario. "
            "Use --sample-weights for analysis without a dashboard."
        )
    groups = _output_groups_for_ground_truth(ground_truth)
    for kind in ("household", "aggregate", "equal"):
        required_population_weight_series(country, kind, groups)
    return country


def analyze_no_tools(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    scenarios: pd.DataFrame | None = None,
    repeated_predictions: pd.DataFrame | None = None,
    *,
    sample_weights: bool = False,
    reference_readings: list[dict] | None = None,
) -> dict[str, pd.DataFrame]:
    """Build the standard no-tools analysis tables.

    Args:
        ground_truth: reference outputs (scenario_id, variable, value, impact_weight).
        predictions: model predictions (model, scenario_id, variable, prediction, ...).
        scenarios: scenario metadata. If provided, supplies ``total_income`` per
            scenario for the bounded-global-variable-weights metric. Without it,
            market income defaults to $0 (which collapses the bounded
            formulation to the simple shares-sum-to-1 version).
        repeated_predictions: optional batch of repeat runs for stability metrics.
        sample_weights: explicitly use the countryless weighting path for a
            local analysis, retaining the manifest's household incomes.
        reference_readings: the run's readings record, where some households'
            facts support more than one right set of amounts. Each model is
            scored under one reading per household, and ``reading_picks`` in
            the result says which.
    """
    market_income: dict[str, float] = {}
    if (
        scenarios is not None
        and not scenarios.empty
        and "total_income" in scenarios.columns
    ):
        market_income = dict(
            zip(
                scenarios["scenario_id"].astype(str),
                pd.to_numeric(scenarios["total_income"], errors="coerce").fillna(0.0),
            )
        )
    country = None if sample_weights else _country_from_scenarios(scenarios)
    if reference_readings and repeated_predictions is not None:
        raise ValueError("Repeated runs are not scored under several readings.")
    if reference_readings and country is None:
        raise ValueError(
            "Readings are picked with the headline's population weights, so a run "
            "with a readings record can't be analyzed with sample weights."
        )
    accepted = accepted_readings_for(
        ground_truth, predictions, reference_readings, market_income, country=country
    )

    metrics = compute_metrics(ground_truth, predictions, accepted=accepted)
    model_summary = summary_by_model(metrics)
    run_model_summary = summarize_runs_by_model(ground_truth, repeated_predictions)
    run_stability = run_stability_by_model(run_model_summary)
    if not run_stability.empty:
        model_summary = model_summary.merge(run_stability, on="model", how="left")

    bounded_scores = bounded_household_scores(
        ground_truth,
        predictions,
        market_income,
        country=country,
        accepted=accepted,
    )
    if not bounded_scores.empty:
        bounded_summary = (
            bounded_scores.groupby("model")["score"]
            .mean()
            .rename("bounded_score")
            .reset_index()
        )
        amount_acc = amount_accuracy_by_model(
            ground_truth,
            predictions,
            market_income,
            country=country,
            accepted=accepted,
        )
        participation_acc = participation_accuracy_by_model(
            ground_truth, predictions, accepted=accepted
        )
        weighted_hit_rates = weighted_hit_rate_scores_by_model(
            ground_truth,
            predictions,
            market_income,
            country=country,
            accepted=accepted,
        )
        equal_scores = equal_weight_scores_by_model(
            ground_truth,
            predictions,
            country=country,
            accepted=accepted,
        )
        aggregate_scores = aggregate_weight_scores_by_model(
            ground_truth,
            predictions,
            country=country,
            accepted=accepted,
        )
        bounded_summary = (
            bounded_summary.merge(amount_acc, on="model", how="left")
            .merge(participation_acc, on="model", how="left")
            .merge(weighted_hit_rates, on="model", how="left")
            .merge(equal_scores, on="model", how="left")
            .merge(aggregate_scores, on="model", how="left")
        )
        global_weights = (
            bounded_global_variable_weights(
                ground_truth,
                market_income,
                country=country,
            )
            .rename_axis("variable")
            .rename("global_weight")
            .reset_index()
        )
        model_summary = model_summary.merge(bounded_summary, on="model", how="left")
    else:
        bounded_summary = pd.DataFrame(
            columns=[
                "model",
                "bounded_score",
                "amount_accuracy",
                "participation_accuracy",
                "equal_score",
                "aggregate_score",
            ]
        )
        global_weights = pd.DataFrame(columns=["variable", "global_weight"])

    sort_column = (
        "bounded_score" if "bounded_score" in model_summary.columns else "mean_score"
    )
    model_summary = model_summary.sort_values(sort_column, ascending=False)
    if country is None:
        model_summary["weight_method"] = "sample"
    variable_summary = summary_by_variable(metrics).sort_values("variable")
    usage_summary = usage_summary_by_model(predictions).sort_values("model")
    picks = {} if accepted is None else {"reading_picks": accepted.picks}
    return {
        **picks,
        "metrics": metrics,
        "model_summary": model_summary,
        "bounded_summary": bounded_summary,
        "global_weights": global_weights,
        "variable_summary": variable_summary,
        "usage_summary": usage_summary,
        "run_model_summary": run_model_summary,
        "run_stability": run_stability,
    }


def _format_metric(value: float) -> str:
    if pd.isna(value):
        return "n/a"
    return f"{value:.3f}"


def _format_seconds(value: float) -> str:
    if pd.isna(value):
        return "n/a"
    return f"{value / 60:.1f} min"


def _uses_sample_weights(analysis: dict[str, pd.DataFrame]) -> bool:
    summary = analysis.get("model_summary")
    if summary is None or "weight_method" not in summary:
        return False
    return summary.empty or summary["weight_method"].eq("sample").any()


def render_markdown_report(
    analysis: dict[str, pd.DataFrame],
    *,
    published_model_costs: dict[str, float] | None = None,
) -> str:
    """Render a compact markdown report from analysis tables."""
    model_summary = analysis["model_summary"]
    variable_summary = analysis["variable_summary"]
    usage_summary = analysis.get("usage_summary", pd.DataFrame())
    run_stability = analysis.get("run_stability", pd.DataFrame())

    lines = [
        "# PolicyBench analysis",
        "",
        "This report is generated by `policybench analyze` "
        "from no-tools benchmark results.",
        "",
    ]

    if not model_summary.empty:
        top_model = model_summary.iloc[0]
        if "bounded_score" in top_model.index and not pd.isna(
            top_model.get("bounded_score")
        ):
            headline = (
                f"Top model: `{top_model['model']}` with "
                f"`bounded_score={_format_metric(top_model['bounded_score'])}`"
            )
            if "weighted_within_1pct" in top_model.index and not pd.isna(
                top_model.get("weighted_within_1pct")
            ):
                headline += (
                    f" and `within_1pct="
                    f"{_format_metric(top_model['weighted_within_1pct'])}`"
                )
            headline += "."
        else:
            headline = (
                f"Top model: `{top_model['model']}` with "
                f"`mean_score={_format_metric(top_model['mean_score'])}` "
                f"`mean_exact={_format_metric(top_model['mean_exact'])}` "
                f"and `mean_mae={_format_metric(top_model['mean_mae'])}`."
            )
        lines.extend(
            [
                "## Headline",
                "",
                headline,
                "",
            ]
        )
        if (
            "run_count" in top_model.index
            and not pd.isna(top_model.get("run_count"))
            and top_model.get("run_count", 0) > 1
            and "score_run_mean" in top_model.index
        ):
            lines.extend(
                [
                    (
                        f"Across `{int(top_model['run_count'])}` "
                        "repeated runs on the fixed "
                        "scenario set, this model averaged "
                        f"`{_format_metric(top_model['score_run_mean'])}` "
                        "headline score"
                        + (
                            " with run-to-run std "
                            f"`{_format_metric(top_model['score_run_std'])}`."
                            if not pd.isna(top_model.get("score_run_std"))
                            else "."
                        )
                    ),
                    "",
                ]
            )

    if not usage_summary.empty:
        total_cost = _sum_or_nan(usage_summary["total_cost_usd"])
        recorded_models = set(
            usage_summary.loc[usage_summary["total_cost_usd"].notna(), "model"]
        )
        all_models = set(model_summary["model"]) | set(usage_summary["model"])
        if published_model_costs is not None:
            all_models.update(published_model_costs)
        total_runtime = _sum_or_nan(usage_summary["total_elapsed_seconds"])
        # Calls run concurrently, so summed request-time is not wall-clock
        # (#80). Wall-clock comes from absolute call timestamps when the run
        # recorded them; older runs report only the cumulative sum.
        has_wall_clock = (
            "wall_clock_seconds" in usage_summary.columns
            and usage_summary["wall_clock_seconds"].notna().any()
        )
        usage_headline = (
            f"Recorded-usage cost subtotal ({len(recorded_models)} of "
            f"{len(all_models)} models): ${_format_metric(total_cost)}."
        )
        if published_model_costs is not None:
            published_total = sum(published_model_costs.values())
            fallback_models = sorted(set(published_model_costs) - recorded_models)
            fallback_description = ", ".join(fallback_models) or "none"
            usage_headline += (
                f"\n\nPublished model costs total ${_format_metric(published_total)} "
                f"(includes release-metadata costs for: {fallback_description})."
            )
        usage_headline += (
            f"\n\nCumulative request-time: `{_format_seconds(total_runtime)}` "
            "(summed across concurrent calls; not wall-clock)."
        )
        if (
            has_wall_clock
            and "first_request_at" in usage_summary.columns
            and "last_request_at" in usage_summary.columns
        ):
            run_wall_clock = float(
                usage_summary["last_request_at"].max()
                - usage_summary["first_request_at"].min()
            )
            usage_headline += f" Run wall-clock: `{_format_seconds(run_wall_clock)}`."
        lines.extend(["## Usage", "", usage_headline, ""])
        wall_clock_column = "| wall_clock " if has_wall_clock else ""
        lines.extend(
            [
                "| model | total_cost_usd | cost_rows_estimated "
                "| cumulative_request_time "
                f"{wall_clock_column}"
                "| total_tokens "
                "| reasoning_tokens | parsed_rows | total_rows |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"
                + (" ---: |" if has_wall_clock else ""),
            ]
        )
        for _, row in usage_summary.iterrows():
            wall_clock_cell = (
                f"{_format_seconds(row.get('wall_clock_seconds'))} | "
                if has_wall_clock
                else ""
            )
            lines.append(
                "| "
                f"{row['model']} | "
                f"{_format_metric(row['total_cost_usd'])} | "
                f"{int(row['estimated_cost_rows'])} | "
                f"{_format_seconds(row['total_elapsed_seconds'])} | "
                f"{wall_clock_cell}"
                f"{_format_metric(row['total_tokens'])} | "
                f"{_format_metric(row['reasoning_tokens'])} | "
                f"{int(row['parsed_rows'])} | "
                f"{int(row['total_rows'])} |"
            )
        lines.append("")

    if not run_stability.empty:
        lines.extend(
            [
                "## Run stability",
                "",
                "Repeated runs on the same fixed household set, summarized by model.",
                "",
                "| model | run_count | score_run_mean "
                "| score_run_std | score_run_min "
                "| score_run_max | mae_run_mean "
                "| mae_run_std |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for _, row in run_stability.sort_values(
            "score_run_mean",
            ascending=False,
        ).iterrows():
            lines.append(
                "| "
                f"{row['model']} | "
                f"{int(row['run_count'])} | "
                f"{_format_metric(row['score_run_mean'])} | "
                f"{_format_metric(row['score_run_std'])} | "
                f"{_format_metric(row['score_run_min'])} | "
                f"{_format_metric(row['score_run_max'])} | "
                f"{_format_metric(row['mae_run_mean'])} | "
                f"{_format_metric(row['mae_run_std'])} |"
            )
        lines.append("")

    lines.extend(
        [
            "## Summary by model (equal-output-group score)",
            "",
            "| model | mean_score | mean_exact "
            "| mean_within_1pct | mean_within_5pct "
            "| mean_within_10pct | mean_binary_accuracy | mean_mae | total_n |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for _, row in model_summary.iterrows():
        lines.append(
            "| "
            f"{row['model']} | "
            f"{_format_metric(row['mean_score'])} | "
            f"{_format_metric(row['mean_exact'])} | "
            f"{_format_metric(row['mean_within_1pct'])} | "
            f"{_format_metric(row['mean_within_5pct'])} | "
            f"{_format_metric(row['mean_within_10pct'])} | "
            f"{_format_metric(row['mean_accuracy'])} | "
            f"{_format_metric(row['mean_mae'])} | "
            f"{int(row['total_n'])} |"
        )

    lines.extend(
        [
            "",
        ]
    )

    bounded_summary = analysis.get("bounded_summary")
    if isinstance(bounded_summary, pd.DataFrame) and not bounded_summary.empty:
        if _uses_sample_weights(analysis):
            title = "## Sample household-impact weights (local analysis)"
            method = (
                "Weights come from the supplied benchmark households. For each "
                "household, divide each absolute contribution by the larger of "
                "absolute net income and the sum of absolute contributions. "
                "A zero denominator gives a share of zero. Sum shares within "
                "each output group and average over all households, counting "
                "absent groups as zero. Normalize the resulting weights when "
                "their sum is positive."
            )
        else:
            title = "## Population household-impact weights (headline)"
            method = (
                "Households receive equal weight. The score is a weighted "
                "average of row scores: relative-error partial credit for "
                "amount outputs and exact 0/1 matching for binary outputs. "
                "Canonical country reports use full-population "
                "output-group weights: US weights come "
                "from the certified PolicyEngine US Microcosm dataset, UK "
                "weights from the full enhanced FRS. Each output group's "
                "weight is the household-weighted "
                "mean of "
                "`|ref_ij| / max(|household_net_income_i|, sum_k |ref_ik|)` "
                "in the full weighting population, renormalized so weights "
                "sum to 1. This weighting source is separate from the UK "
                "benchmark scenario source, which remains the public calibrated "
                "transfer dataset."
            )
        lines.extend(
            [
                title,
                "",
                method,
                "",
                "| model | bounded_score | amount_accuracy | participation_accuracy |",
                "| --- | ---: | ---: | ---: |",
            ]
        )
        for _, row in bounded_summary.iterrows():
            lines.append(
                "| "
                f"{row['model']} | "
                f"{_format_metric(row['bounded_score'])} | "
                f"{_format_metric(row.get('amount_accuracy'))} | "
                f"{_format_metric(row.get('participation_accuracy'))} |"
            )

        lines.extend(["", ""])

    lines.extend(
        [
            "## Summary by variable",
            "",
            "Amount variables use the tolerance columns. "
            "Binary coverage flags use `mean_accuracy` as the headline metric.",
            "",
            "| variable | metric_type | mean_score | mean_exact "
            "| mean_within_1pct | mean_within_5pct "
            "| mean_within_10pct | mean_accuracy | mean_mae | total_n |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for _, row in variable_summary.iterrows():
        row_metric_type = metric_type_for_output(row["variable"])
        metric_type = (
            "binary_accuracy"
            if row_metric_type == "binary" or row["variable"] in BINARY_PROGRAMS
            else "amount_tolerance"
        )
        lines.append(
            "| "
            f"{row['variable']} | "
            f"{metric_type} | "
            f"{_format_metric(row['mean_score'])} | "
            f"{_format_metric(row['mean_exact'])} | "
            f"{_format_metric(row['mean_within_1pct'])} | "
            f"{_format_metric(row['mean_within_5pct'])} | "
            f"{_format_metric(row['mean_within_10pct'])} | "
            f"{_format_metric(row['mean_accuracy'])} | "
            f"{_format_metric(row['mean_mae'])} | "
            f"{int(row['total_n'])} |"
        )

    lines.append("")
    return "\n".join(lines)


def _clean_json_number(value):
    if pd.isna(value):
        return None
    return float(value)


def _clean_json_text(value):
    if pd.isna(value):
        return None
    return str(value)


def _scenario_feature_frame(scenarios: pd.DataFrame) -> pd.DataFrame:
    """Build scenario-level feature slices for failure-mode analysis."""

    def _numeric_value(value):
        if isinstance(value, bool):
            return None
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return None
        if np.isnan(numeric):
            return None
        return numeric

    rows = []
    for _, row in scenarios.iterrows():
        scenario_id = row["scenario_id"]
        country = row.get("country", "us")
        state = row.get("state")
        filing_status = row.get("filing_status")
        num_children = int(row.get("num_children", 0))
        total_income = float(row.get("total_income", 0.0))
        feature_row = {
            "scenario_id": scenario_id,
            "state": state,
            "filing_status": filing_status,
            "num_children": num_children,
            "has_children": int(num_children > 0),
            "total_income": total_income,
            "low_income": int(total_income <= 30_000),
            "high_income": int(total_income >= 100_000),
            "no_income_tax_state": int(
                country == "us"
                and state in {"AK", "FL", "NV", "SD", "TN", "TX", "WA", "WY", "NH"}
            ),
            "elderly_adult": 0,
            "any_disabled": 0,
            "has_retirement_income": 0,
            "has_capital_income": 0,
            "wage_only": 1,
        }

        scenario_json = row.get("scenario_json")
        if isinstance(scenario_json, str) and scenario_json:
            scenario = json.loads(scenario_json)
            adults = scenario.get("adults", [])
            children = scenario.get("children", [])
            people = adults + children

            adult_ages = [int(person.get("age", 0)) for person in adults]
            retirement_income = 0.0
            capital_income = 0.0
            non_wage_income = 0.0
            any_disabled = False

            for person in people:
                inputs = person.get("inputs", {})
                any_disabled = any_disabled or bool(
                    inputs.get("is_disabled") or inputs.get("is_disabled_for_benefits")
                )
                retirement_income += sum(
                    _numeric_value(inputs.get(key)) or 0.0
                    for key in (
                        "social_security_retirement",
                        "taxable_ira_distributions",
                        "taxable_private_pension_income",
                        "state_pension_reported",
                        "private_pension_income",
                    )
                )
                capital_income += sum(
                    _numeric_value(inputs.get(key)) or 0.0
                    for key in (
                        "taxable_interest_income",
                        "qualified_dividend_income",
                        "short_term_capital_gains",
                        "long_term_capital_gains",
                        "savings_interest_income",
                        "dividend_income",
                        "capital_gains_before_response",
                        "property_income",
                    )
                )
                for key, value in inputs.items():
                    if key in {
                        "weekly_hours_worked",
                        "hours_worked",
                        "is_disabled",
                        "is_disabled_for_benefits",
                        "is_blind",
                        "is_full_time_college_student",
                        "is_student",
                        "gender",
                        "marital_status",
                        "pip_dl_category",
                        "pip_m_category",
                    }:
                        continue
                    numeric_value = _numeric_value(value)
                    if numeric_value is not None:
                        non_wage_income += numeric_value

            feature_row.update(
                {
                    "elderly_adult": int(any(age >= 65 for age in adult_ages)),
                    "any_disabled": int(any_disabled),
                    "has_retirement_income": int(abs(retirement_income) > 1e-6),
                    "has_capital_income": int(abs(capital_income) > 1e-6),
                    "wage_only": int(abs(non_wage_income) <= 1e-6),
                }
            )

        rows.append(feature_row)

    return pd.DataFrame(rows)


def _row_is_correct(row: pd.Series) -> bool:
    if (
        metric_type_for_output(row["variable"]) == "binary"
        or row["variable"] in BINARY_PROGRAMS
    ):
        pred_flag = binary_flag(row["prediction"])
        ref_flag = binary_flag(row["value"])
        return bool(
            pred_flag is not None and ref_flag is not None and pred_flag == ref_flag
        )
    if row["value"] == 0:
        return bool(abs(row["prediction"]) <= 1.0)
    return bool(abs(row["prediction"] - row["value"]) / abs(row["value"]) <= 0.10)


def build_failure_modes_payload(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    scenarios: pd.DataFrame,
    *,
    accepted: AcceptedReadings | None = None,
) -> dict[str, list[dict] | dict]:
    """Build structured failure-mode slices for the frontend.

    Whether a case is zero or positive comes from the reference, so every model
    has the same cases. Whether an answer is right comes from the reading its
    model is scored under.
    """
    features = _scenario_feature_frame(scenarios)
    merged = predictions.merge(
        ground_truth,
        on=["scenario_id", "variable"],
        how="inner",
    ).dropna(subset=["prediction"])
    if merged.empty:
        # No answer in the run can be read, so there is nothing to slice.
        return {"programs": [], "households": []}
    merged = merged.merge(features, on="scenario_id", how="left")
    merged["output_group"] = merged["variable"].map(output_group_id)
    merged["positive_truth"] = merged["value"] > 0
    merged["zero_truth"] = merged["value"] == 0
    merged = _under_accepted_readings(merged, accepted)
    merged["correct"] = merged.apply(_row_is_correct, axis=1)
    merged["underpredict_positive"] = np.where(
        (~merged["variable"].isin(BINARY_PROGRAMS)) & merged["positive_truth"],
        merged["prediction"] < merged["value"],
        np.nan,
    )

    program_slices = []
    for variable, group in merged.groupby("output_group"):
        is_binary = (
            metric_type_for_output(variable) == "binary" or variable in BINARY_PROGRAMS
        )
        item: dict[str, float | int | str | bool | None] = {
            "variable": variable,
            "isBinary": is_binary,
            "overallCorrectPct": float(group["correct"].mean() * 100),
            "withChildrenPct": float(
                group.loc[group["has_children"] == 1, "correct"].mean() * 100
            )
            if (group["has_children"] == 1).any()
            else None,
            "withoutChildrenPct": float(
                group.loc[group["has_children"] == 0, "correct"].mean() * 100
            )
            if (group["has_children"] == 0).any()
            else None,
            "lowIncomePct": float(
                group.loc[group["low_income"] == 1, "correct"].mean() * 100
            )
            if (group["low_income"] == 1).any()
            else None,
            "highIncomePct": float(
                group.loc[group["high_income"] == 1, "correct"].mean() * 100
            )
            if (group["high_income"] == 1).any()
            else None,
        }
        if is_binary:
            positive = group[group["positive_truth"]]
            negative = group[group["zero_truth"]]
            item["positiveCasePct"] = (
                float(positive["correct"].mean() * 100) if not positive.empty else None
            )
            item["zeroCasePct"] = (
                float(negative["correct"].mean() * 100) if not negative.empty else None
            )
        else:
            positive = group[group["positive_truth"]]
            zero = group[group["zero_truth"]]
            item["positiveCasePct"] = (
                float(positive["correct"].mean() * 100) if not positive.empty else None
            )
            item["zeroCasePct"] = (
                float(zero["correct"].mean() * 100) if not zero.empty else None
            )
            item["underpredictSharePositivePct"] = (
                float(positive["underpredict_positive"].mean() * 100)
                if not positive.empty
                else None
            )
        program_slices.append(item)

    segment_defs = [
        ("Households with children", merged["has_children"] == 1),
        ("Low-income households", merged["low_income"] == 1),
        ("Disabled households", merged["any_disabled"] == 1),
        ("Retirement-income households", merged["has_retirement_income"] == 1),
        ("Wage-only households", merged["wage_only"] == 1),
        ("No-income-tax states", merged["no_income_tax_state"] == 1),
        ("High-income households", merged["high_income"] == 1),
    ]
    household_segments = []
    for label, mask in segment_defs:
        segment = merged.loc[mask]
        if segment.empty:
            continue
        household_segments.append(
            {
                "label": label,
                "correctPct": float(segment["correct"].mean() * 100),
                "n": int(len(segment)),
            }
        )

    program_slices = sorted(program_slices, key=lambda item: item["overallCorrectPct"])
    household_segments = sorted(household_segments, key=lambda item: item["correctPct"])

    return {
        "programs": program_slices,
        "households": household_segments,
    }


def _reference_exclusion_payload(entry: dict) -> dict:
    """Serialize one exclusion record entry for the dashboard payload."""
    item = {
        "scenarioId": str(entry["scenario_id"]),
        "variable": str(entry["variable"]),
        "reasonCode": str(entry["reason_code"]),
        "alternativeReading": str(entry["alternative_reading"]),
        "frozenValue": float(entry["frozen_value"]),
        "alternativeValue": float(entry["alternative_value"]),
        "engineVersion": str(entry["engine_version"]),
        "decidedOn": str(entry["decided_on"]),
        "note": str(entry.get("note", "")),
    }
    if entry.get("unlisted_input"):
        item["unlistedInput"] = str(entry["unlisted_input"])
    for key, field in (
        ("rootCause", "root_cause"),
        ("defect", "defect"),
        ("law", "law"),
        ("upstream", "upstream"),
        ("published", "published"),
    ):
        if entry.get(field):
            item[key] = str(entry[field])
    # The other value of a defect or a later law usually comes from the engine. One
    # worked out another way says how.
    source = str(entry.get("alternative_source") or "policyengine-us")
    if entry["reason_code"] in (ENGINE_DEFECT, LATER_LAW) and not source.startswith(
        "policyengine-us"
    ):
        item["alternativeSource"] = source
    return item


def _without_other_notes(
    row: pd.Series, country: str, accepted_words: dict, fitting: set[tuple[str, str]]
) -> pd.Series:
    """``row`` without each judge's note that isn't about a miss on the value the
    answer is scored on now. The note on the answer is judged by itself
    (``case_annotations.note_fits``), the one on its whole case by all the case's
    misses: ``fitting`` lists the cases whose note is about them."""
    from policybench.case_annotations import note_fits

    missed = row["threshold_score"] < 1
    own = missed and note_fits(row, country, accepted_words)
    case = missed and (str(row["scenario_id"]), str(row["variable"])) in fitting
    others = [] if own else ["annotation", "failure_source", "failure_subtype"]
    if not case:
        others += ["case_annotation", "case_failure_sources", "case_failure_subtypes"]
    return row.drop(labels=others, errors="ignore")


def _zero_answer_values(
    ground_truth: pd.DataFrame,
    readings: list[dict],
    scenarios: pd.DataFrame,
    country: str,
) -> dict[str, dict[str, float]]:
    """The amounts, where they aren't the reference's, that the board's zero line
    is scored against: a system answering zero everywhere gets its best reading
    of each household, as every model does."""
    zeros = ground_truth[["scenario_id", "variable"]].assign(model="0", prediction=0.0)
    accepted = _pick_as_the_headline(ground_truth, zeros, readings, scenarios, country)
    rows = accepted.score_against(ground_truth.assign(model="0"))
    values: dict[str, dict[str, float]] = {}
    for _, row in rows[rows["value"] != rows["reference_value"]].iterrows():
        values.setdefault(str(row["scenario_id"]), {})[str(row["variable"])] = float(
            row["value"]
        )
    return values


def refuse_lost_households(
    ground_truth: pd.DataFrame,
    full_reference: pd.DataFrame,
    scenarios: pd.DataFrame,
    country: str,
) -> None:
    """Every household of the manifest and of the full reference must keep a scored
    output that has a weight. The scores are means over the households that have one, so
    a household without would be listed on the board with no score that counts it. By
    now the reference has only the run's output set, which can have taken a household's
    every output."""
    weights = bounded_global_variable_weights(ground_truth, {}, country=country)
    scored = _positive_weight_scenarios(
        _row_weights_for_ground_truth(ground_truth, weights)
    )
    listed = pd.concat([scenarios["scenario_id"], full_reference["scenario_id"]])
    lost = sorted(set(listed.astype(str)) - scored)
    if lost:
        raise ValueError(
            "No scored output with a weight is left in some households, so no score "
            f"would count them: {lost[:5]}"
        )


def _refuse_another_analysis(
    analysis: dict[str, pd.DataFrame], again: dict[str, pd.DataFrame]
) -> None:
    """``analysis`` must hold what the payload's own answers and references give
    (``again``), or the published statistics would describe other answers than the
    published cells. Its run-to-run columns come from repeat runs, which the payload
    doesn't hold, so they aren't compared."""
    if "reading_picks" in again:
        made, repeated = (
            set(tables["reading_picks"].itertuples(index=False, name=None))
            for tables in (analysis, again)
        )
        if made != repeated:
            raise ValueError(
                "The analysis picked other readings than these answers get: "
                f"{sorted(made ^ repeated)[:4]}"
            )
    for name, keys in (
        ("metrics", ["model", "variable"]),
        ("model_summary", ["model"]),
        ("bounded_summary", ["model"]),
    ):
        problem = _first_difference(analysis.get(name), again[name], keys)
        if problem:
            raise ValueError(
                f"The analysis was made from other answers or references: its {name} "
                f"{problem}"
            )


def _first_difference(
    given: pd.DataFrame | None, again: pd.DataFrame, keys: list[str]
) -> str | None:
    """Where ``given`` first differs from ``again``, a table of numbers by ``keys``,
    beyond the last bits a sum in another order can change."""
    numbers = [column for column in again.select_dtypes("number") if column not in keys]
    if given is None or not {*keys, *numbers} <= set(given.columns):
        return "table is missing or lacks a column"
    ours, theirs = (
        table.astype(dict.fromkeys(keys, str)).set_index(keys).sort_index()
        for table in (given, again)
    )
    if ours.index.tolist() != theirs.index.tolist():
        return f"lists other rows ({len(ours)}, not {len(theirs)})"
    for column in numbers:
        same = np.isclose(
            ours[column].to_numpy(float),
            theirs[column].to_numpy(float),
            rtol=1e-9,
            atol=1e-9,
            equal_nan=True,
        )
        if not same.all():
            return f"gives another {column} for {ours.index[~same].tolist()[:3]}"
    return None


def build_dashboard_payload(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    analysis: dict[str, pd.DataFrame],
    scenarios: pd.DataFrame,
    *,
    policyengine_bundles: dict,
    scenario_prompts: dict[str, dict[str, dict[str, str]]] | None = None,
    excluded_reference: pd.DataFrame | None = None,
    reference_exclusions: list[dict] | None = None,
    reference_readings: list[dict] | None = None,
    reference_corrections: list[dict] | None = None,
) -> dict:
    """Build the dashboard payload consumed by the app frontend.

    ``ground_truth`` is the scored reference. ``excluded_reference`` carries the
    outputs removed from scoring (see :mod:`policybench.reference_exclusions`);
    their prediction rows stay in ``scenarioPredictions`` with ``scored: false``
    and the exclusion's reason, and ``reference_exclusions`` is published
    verbatim under ``referenceExclusions``. Every aggregate (model, program and
    heatmap statistics, weights, failure modes) comes from the scored
    reference alone. A household of the manifest that would be left with no
    weighted output is refused.

    ``analysis`` is what :func:`analyze_no_tools` makes of the same references,
    answers, scenarios and readings. It is worked out again here, and one made from
    anything else is refused.

    ``reference_readings`` is the record ``analysis`` was built with. A row
    scored under another reading keeps the reference in ``groundTruth`` and
    carries the amount it was scored against in ``acceptedValue``.

    ``reference_corrections`` lists the scored references that rest on a ruling's
    correction (:func:`policybench.full_run_export.reference_corrections`). It is
    published under ``referenceCorrections`` where there is one.

    ``policyengine_bundles`` is the provenance of the reference outputs being
    scored (the run's ``reference_outputs.csv.meta.json``). Callers must pass
    it explicitly so exports cannot accidentally describe the exporting
    process's installed runtime instead.
    """
    if _uses_sample_weights(analysis):
        raise ValueError("Cannot export a sample-weight analysis to the dashboard.")
    excluded_keys: dict[tuple[str, str], dict] = {}
    if reference_exclusions:
        excluded_keys = {
            (str(entry["scenario_id"]), str(entry["variable"])): entry
            for entry in reference_exclusions
        }
    if bool(reference_readings) != ("reading_picks" in analysis):
        raise ValueError("The analysis was built with another readings record.")
    accepted = (
        AcceptedReadings(reference_readings, analysis["reading_picks"])
        if reference_readings
        else None
    )
    row_reference = ground_truth
    if excluded_reference is not None and not excluded_reference.empty:
        row_reference = pd.concat([ground_truth, excluded_reference], ignore_index=True)
    merged = _prediction_detail_rows(row_reference, predictions, accepted=accepted)

    scenario_rows = scenarios.sort_values("scenario_id").to_dict("records")
    payload_country = (
        str(scenarios["country"].dropna().iloc[0]).lower()
        if "country" in scenarios.columns and not scenarios["country"].dropna().empty
        else "us"
    )
    refuse_lost_households(ground_truth, row_reference, scenarios, payload_country)
    _refuse_another_analysis(
        analysis,
        analyze_no_tools(
            ground_truth,
            predictions,
            scenarios=scenarios,
            reference_readings=reference_readings,
        ),
    )
    metrics = analysis["metrics"].copy()
    scenario_payload = {}
    for row in scenario_rows:
        item = {
            "country": str(row.get("country", payload_country)).lower(),
            "state": row["state"],
            "filingStatus": _clean_json_text(row.get("filing_status")),
            "numAdults": int(row["num_adults"]),
            "numChildren": int(row["num_children"]),
            "totalIncome": float(row["total_income"]),
        }
        if scenario_prompts and row["scenario_id"] in scenario_prompts:
            first_prompt = next(
                iter(scenario_prompts[row["scenario_id"]].values()), None
            )
            if first_prompt is not None:
                item["prompt"] = first_prompt
        scenario_payload[row["scenario_id"]] = item

    bounded_summary = analysis.get("bounded_summary")
    bounded_by_model: dict[str, dict[str, float]] = {}
    if isinstance(bounded_summary, pd.DataFrame) and not bounded_summary.empty:
        for _, bounded_row in bounded_summary.iterrows():
            model_name = bounded_row.get("model")
            if model_name is None:
                continue
            entry = {}
            for column, key in (
                ("bounded_score", "bounded"),
                ("amount_accuracy", "amount"),
                ("participation_accuracy", "participation"),
                ("weighted_exact", "exact"),
                ("weighted_within_1pct", "within1pct"),
                ("weighted_within_5pct", "within5pct"),
                ("weighted_within_10pct", "within10pct"),
                ("weighted_threshold_score", "threshold"),
                ("equal_score", "equal"),
                ("aggregate_score", "aggregate"),
            ):
                value = bounded_row.get(column)
                if value is not None and not pd.isna(value):
                    entry[key] = float(value) * 100
            bounded_by_model[str(model_name)] = entry

    cost_latency = model_cost_latency(predictions, PRICE_OVERRIDES_PER_1M)
    model_stats = []
    for _, row in analysis["model_summary"].iterrows():
        output_group_score = _clean_json_number(
            row["mean_score"] * 100
            if not pd.isna(row["mean_score"])
            else row["mean_score"]
        )
        bounded_entry = bounded_by_model.get(str(row["model"]), {})
        bounded_score = bounded_entry.get("bounded")
        # Keep the smooth bounded score as the secondary score field. The
        # headline ranking columns (exact/within-1/within-5/within-10) are
        # populated from the same household-normalized population weights.
        primary_score = (
            _clean_json_number(bounded_score)
            if bounded_score is not None
            else output_group_score
        )
        item = {
            "model": row["model"],
            "condition": "no_tools",
            "score": primary_score,
            "outputGroupScore": output_group_score,
            "exact": _clean_json_number(
                bounded_entry.get("exact")
                if "exact" in bounded_entry
                else row["mean_exact"] * 100
                if not pd.isna(row["mean_exact"])
                else row["mean_exact"]
            ),
            "within1pct": _clean_json_number(
                bounded_entry.get("within1pct")
                if "within1pct" in bounded_entry
                else row["mean_within_1pct"] * 100
                if not pd.isna(row["mean_within_1pct"])
                else row["mean_within_1pct"]
            ),
            "within5pct": _clean_json_number(
                bounded_entry.get("within5pct")
                if "within5pct" in bounded_entry
                else row["mean_within_5pct"] * 100
                if not pd.isna(row["mean_within_5pct"])
                else row["mean_within_5pct"]
            ),
            # Null when the model gave no readable answer anywhere.
            "mae": _clean_json_number(row["mean_mae"]),
            "mape": _clean_json_number(
                row["mean_mape"] * 100
                if not pd.isna(row["mean_mape"])
                else row["mean_mape"]
            ),
            "within10pct": _clean_json_number(
                bounded_entry.get("within10pct")
                if "within10pct" in bounded_entry
                else row["mean_within_10pct"] * 100
                if not pd.isna(row["mean_within_10pct"])
                else row["mean_within_10pct"]
            ),
            "n": int(row["total_n"]),
            "nParsed": int(row["parsed_n"]),
            "coverage": _clean_json_number(
                row["mean_coverage"] * 100
                if not pd.isna(row["mean_coverage"])
                else row["mean_coverage"]
            ),
            "runCount": int(row["run_count"])
            if "run_count" in row.index and not pd.isna(row["run_count"])
            else None,
            "scoreRunMean": _clean_json_number(
                row["score_run_mean"] * 100
                if "score_run_mean" in row.index and not pd.isna(row["score_run_mean"])
                else float("nan")
            ),
            "scoreRunStd": _clean_json_number(
                row["score_run_std"] * 100
                if "score_run_std" in row.index and not pd.isna(row["score_run_std"])
                else float("nan")
            ),
            "scoreRunMin": _clean_json_number(
                row["score_run_min"] * 100
                if "score_run_min" in row.index and not pd.isna(row["score_run_min"])
                else float("nan")
            ),
            "scoreRunMax": _clean_json_number(
                row["score_run_max"] * 100
                if "score_run_max" in row.index and not pd.isna(row["score_run_max"])
                else float("nan")
            ),
            "within10pctRunMean": _clean_json_number(
                row["within10pct_run_mean"] * 100
                if "within10pct_run_mean" in row.index
                and not pd.isna(row["within10pct_run_mean"])
                else float("nan")
            ),
            "within10pctRunStd": _clean_json_number(
                row["within10pct_run_std"] * 100
                if "within10pct_run_std" in row.index
                and not pd.isna(row["within10pct_run_std"])
                else float("nan")
            ),
            "within10pctRunMin": _clean_json_number(
                row["within10pct_run_min"] * 100
                if "within10pct_run_min" in row.index
                and not pd.isna(row["within10pct_run_min"])
                else float("nan")
            ),
            "within10pctRunMax": _clean_json_number(
                row["within10pct_run_max"] * 100
                if "within10pct_run_max" in row.index
                and not pd.isna(row["within10pct_run_max"])
                else float("nan")
            ),
            "maeRunMean": _clean_json_number(
                row["mae_run_mean"]
                if "mae_run_mean" in row.index and not pd.isna(row["mae_run_mean"])
                else float("nan")
            ),
            "maeRunStd": _clean_json_number(
                row["mae_run_std"]
                if "mae_run_std" in row.index and not pd.isna(row["mae_run_std"])
                else float("nan")
            ),
        }
        if not pd.isna(row["mean_accuracy"]):
            item["accuracy"] = float(row["mean_accuracy"] * 100)
        if bounded_score is not None:
            item["boundedScore"] = bounded_score
        if "amount" in bounded_entry:
            item["amountAccuracy"] = bounded_entry["amount"]
        if "participation" in bounded_entry:
            item["participationAccuracy"] = bounded_entry["participation"]
        if "equal" in bounded_entry:
            item["equalScore"] = bounded_entry["equal"]
        if "aggregate" in bounded_entry:
            item["aggregateScore"] = bounded_entry["aggregate"]
        item.update(cost_latency.get(str(row["model"]), {}))
        model_stats.append(
            {k: v for k, v in item.items() if v is not None or k == "mae"}
        )
    model_stats.sort(
        key=lambda row: (row.get("exact", row["score"]), row["score"]),
        reverse=True,
    )

    program_rows = []
    for variable, group in metrics.groupby("variable"):
        item = {
            "variable": variable,
            "score": float(group["score"].mean() * 100),
            "exact": float(group["exact"].mean() * 100),
            "within1pct": float(group["within_1pct"].mean() * 100),
            "within5pct": float(group["within_5pct"].mean() * 100),
            "thresholdScore": float(group["threshold_score"].mean() * 100),
            # Null when no model gave the output a readable answer.
            "mae": _clean_json_number(group["mae"].mean()),
            "n": int(group["n"].sum()),
            "nParsed": int(group["n_parsed"].sum()),
        }
        mean_mape = group["mape"].mean()
        mean_accuracy = group["accuracy"].mean()
        mean_within = group["within_10pct"].mean()
        mean_coverage = group["coverage"].mean()
        if not pd.isna(mean_mape):
            item["mape"] = float(mean_mape * 100)
        if not pd.isna(mean_accuracy):
            item["accuracy"] = float(mean_accuracy * 100)
        if not pd.isna(mean_within):
            item["within10pct"] = float(mean_within * 100)
        if not pd.isna(mean_coverage):
            item["coverage"] = float(mean_coverage * 100)
        program_rows.append(item)
    program_stats = sorted(program_rows, key=lambda row: row["variable"])

    heatmap = []
    for _, row in metrics.sort_values(["variable", "model"]).iterrows():
        item = {
            "model": row["model"],
            "variable": row["variable"],
            "condition": "no_tools",
            "score": float(row["score"] * 100),
            "exact": float(row["exact"] * 100),
            "within1pct": float(row["within_1pct"] * 100),
            "within5pct": float(row["within_5pct"] * 100),
            "thresholdScore": float(row["threshold_score"] * 100),
            # Null when the model gave the output no readable answer anywhere.
            "mae": _clean_json_number(row["mae"]),
            "n": int(row["n"]),
            "nParsed": int(row["n_parsed"]),
            "coverage": float(row["coverage"] * 100),
        }
        if not pd.isna(row["accuracy"]):
            item["accuracy"] = float(row["accuracy"] * 100)
        if not pd.isna(row["within_10pct"]):
            item["within10pct"] = float(row["within_10pct"] * 100)
        heatmap.append(item)

    accepted_words = {}
    if accepted is not None:
        from policybench.case_annotations import accepted_value_words, cases_that_fit

        accepted_words = accepted_value_words(accepted.entries, payload_country)
        misses = merged[merged["threshold_score"] < 1].to_dict("records")
        fitting = cases_that_fit(misses, payload_country, accepted_words)

    scenario_predictions: dict[str, dict[str, dict[str, dict]]] = {}
    for _, row in merged.sort_values(["scenario_id", "variable", "model"]).iterrows():
        scenario_data = scenario_predictions.setdefault(row["scenario_id"], {})
        variable_data = scenario_data.setdefault(row["variable"], {})
        prediction_item: dict[str, float | str | bool | None] = {
            "prediction": _clean_json_number(row["prediction"]),
            "groundTruth": _clean_json_number(
                row["value"] if accepted is None else row["reference_value"]
            ),
            "scored": (str(row["scenario_id"]), str(row["variable"]))
            not in excluded_keys,
            "error": _clean_json_number(row["error"]),
            "parsed": bool(row["parsed"]),
            "score": _clean_json_number(row["bounded_score"] * 100),
            "boundedScore": _clean_json_number(row["bounded_score"] * 100),
            "thresholdScore": _clean_json_number(row["threshold_score"] * 100),
            "exact": _clean_json_number(row["exact"] * 100),
            "within1pct": _clean_json_number(row["within_1pct"] * 100),
            "within5pct": _clean_json_number(row["within_5pct"] * 100),
            "within10pct": _clean_json_number(row["within_10pct"] * 100),
        }
        if accepted is not None and row["value"] != row["reference_value"]:
            prediction_item["acceptedValue"] = _clean_json_number(row["value"])
        exclusion = excluded_keys.get((str(row["scenario_id"]), str(row["variable"])))
        if exclusion is not None:
            prediction_item["excludedReason"] = str(exclusion["reason_code"])
            prediction_item["excludedInput"] = exclusion_basis(exclusion)
        explanation = row.get("explanation")
        if isinstance(explanation, str) and explanation.strip():
            prediction_item["explanation"] = explanation.strip()
        # A miss left without its note has no failureSource, and the dashboard's
        # schema check refuses to publish it until a judge has read it against the
        # value it is scored on.
        if accepted is not None:
            row = _without_other_notes(row, payload_country, accepted_words, fitting)
        annotation = row.get("annotation")
        if isinstance(annotation, str) and annotation.strip():
            prediction_item["annotation"] = annotation.strip()
        failure_source = row.get("failure_source")
        if isinstance(failure_source, str) and failure_source.strip():
            prediction_item["failureSource"] = failure_source.strip()
        failure_subtype = row.get("failure_subtype")
        if isinstance(failure_subtype, str) and failure_subtype.strip():
            prediction_item["failureSubtype"] = failure_subtype.strip()
        case_annotation = row.get("case_annotation")
        if (
            isinstance(case_annotation, str)
            and case_annotation.strip()
            and row["threshold_score"] < 1
        ):
            prediction_item["caseAnnotation"] = case_annotation.strip()
        case_failure_sources = row.get("case_failure_sources")
        if (
            isinstance(case_failure_sources, str)
            and case_failure_sources.strip()
            and row["threshold_score"] < 1
        ):
            prediction_item["caseFailureSources"] = case_failure_sources.strip()
        case_failure_subtypes = row.get("case_failure_subtypes")
        if (
            isinstance(case_failure_subtypes, str)
            and case_failure_subtypes.strip()
            and row["threshold_score"] < 1
        ):
            prediction_item["caseFailureSubtypes"] = case_failure_subtypes.strip()
        prediction_error = _clean_json_text(row.get("prediction_error"))
        if prediction_error:
            prediction_item["predictionError"] = prediction_error
        reference_explanation = row.get("reference_explanation")
        if isinstance(reference_explanation, str) and reference_explanation.strip():
            prediction_item["referenceExplanation"] = reference_explanation.strip()
        variable_data[row["model"]] = prediction_item

    # Output-group weights under each of the three weightings, exposed so the
    # leaderboard can render a transparency table without recomputing on the
    # client. For canonical country payloads, ``household`` and ``aggregate``
    # come from the full source microsimulation populations rather than the
    # 100-household evaluation sample.
    market_income_map: dict[str, float] = {}
    if "total_income" in scenarios.columns:
        market_income_map = dict(
            zip(
                scenarios["scenario_id"].astype(str),
                pd.to_numeric(scenarios["total_income"], errors="coerce").fillna(0.0),
            )
        )

    def _weights_dict(weights: pd.Series) -> dict[str, float]:
        return {str(name): float(value) for name, value in weights.items()}

    weights_payload = {
        "household": _weights_dict(
            bounded_global_variable_weights(
                ground_truth,
                market_income_map,
                country=payload_country,
            )
        ),
        "aggregate": _weights_dict(
            aggregate_global_variable_weights(ground_truth, country=payload_country)
        ),
        "equal": _weights_dict(
            equal_global_variable_weights(ground_truth, country=payload_country)
        ),
    }

    return {
        "country": payload_country,
        "policyengineBundles": policyengine_bundles,
        "scenarios": scenario_payload,
        "referenceExclusions": [
            _reference_exclusion_payload(entry)
            for entry in (reference_exclusions or [])
        ],
        **(
            {}
            if accepted is None
            else {
                "referenceReadings": reference_readings_payload(
                    accepted.entries, accepted.other_picks()
                ),
                "readingPicks": accepted.other_picks(),
                "zeroAcceptedValues": _zero_answer_values(
                    ground_truth, accepted.entries, scenarios, payload_country
                ),
            }
        ),
        "modelStats": model_stats,
        "programStats": program_stats,
        "heatmap": heatmap,
        "scenarioPredictions": scenario_predictions,
        "globalWeights": weights_payload,
        "failureModes": build_failure_modes_payload(
            ground_truth,
            predictions,
            scenarios,
            accepted=accepted,
        ),
        **(
            {"referenceCorrections": reference_corrections}
            if reference_corrections
            else {}
        ),
    }


def export_dashboard_data(
    ground_truth: pd.DataFrame,
    predictions: pd.DataFrame,
    analysis: dict[str, pd.DataFrame],
    scenarios: pd.DataFrame,
    output_path: str | Path,
    *,
    policyengine_bundles: dict,
    scenario_prompts: dict[str, dict[str, dict[str, str]]] | None = None,
    excluded_reference: pd.DataFrame | None = None,
    reference_exclusions: list[dict] | None = None,
    reference_readings: list[dict] | None = None,
    reference_corrections: list[dict] | None = None,
) -> Path:
    """Write the frontend dashboard payload to disk.

    The app always consumes the combined ``{"countries": {...}}`` shape, so a
    single-country analysis is wrapped under its country key — writing the
    bare bench object here is how an unloadable ``app/src/data.json`` gets
    produced.
    """
    refuse_reasoning_effort_override("The dashboard export")
    dashboard_path = Path(output_path)
    dashboard_path.parent.mkdir(parents=True, exist_ok=True)
    payload = build_dashboard_payload(
        ground_truth,
        predictions,
        analysis,
        scenarios,
        policyengine_bundles=policyengine_bundles,
        scenario_prompts=scenario_prompts,
        excluded_reference=excluded_reference,
        reference_exclusions=reference_exclusions,
        reference_readings=reference_readings,
        reference_corrections=reference_corrections,
    )
    combined = {"countries": {payload["country"]: payload}}
    dashboard_path.write_text(
        dump_dashboard_payload(combined, source=str(dashboard_path)),
        encoding="utf-8",
    )
    return dashboard_path


def reference_prompt_variables(reference: pd.DataFrame) -> list[str]:
    """Keep the original output order, including variables excluded from scoring."""
    return reference["variable"].drop_duplicates().tolist()


def build_scenario_prompt_map(
    scenarios: pd.DataFrame,
    variables: list[str],
) -> dict[str, dict[str, dict[str, str]]]:
    """Build exact prompts for each scenario/variable/answer contract."""
    if "scenario_json" not in scenarios.columns:
        return {}

    variable_groups = list(
        dict.fromkeys(output_group_id(variable) for variable in variables)
    )
    prompt_map: dict[str, dict[str, dict[str, str]]] = {}
    for _, row in scenarios.dropna(subset=["scenario_json"]).iterrows():
        scenario = scenario_from_dict(json.loads(row["scenario_json"]))
        scenario_variables = expand_programs_for_scenario(variable_groups, scenario)
        if not scenario_variables:
            prompt_map[row["scenario_id"]] = {}
            continue
        tool_prompt = make_no_tools_batch_prompt(
            scenario,
            scenario_variables,
            answer_contract="tool",
        )
        json_prompt = make_no_tools_batch_prompt(
            scenario,
            scenario_variables,
            answer_contract="json",
        )
        prompt_map[row["scenario_id"]] = {
            variable: {
                "tool": tool_prompt,
                "json": json_prompt,
            }
            for variable in scenario_variables
        }
    return prompt_map


_UNIT_SCORE_COLUMNS = frozenset(
    {
        "score",
        "exact",
        "within_1pct",
        "within_5pct",
        "within_10pct",
        "threshold_score",
        "accuracy",
        "coverage",
        "bounded_score",
        "amount_accuracy",
        "participation_accuracy",
        "equal_score",
        "aggregate_score",
    }
)


def _is_unit_score_column(column: str) -> bool:
    if column in _UNIT_SCORE_COLUMNS:
        return True
    for prefix in ("mean_", "weighted_"):
        if (
            column.startswith(prefix)
            and column.removeprefix(prefix) in _UNIT_SCORE_COLUMNS
        ):
            return True
    return column.startswith(
        ("score_run_", "within10pct_run_", "coverage_run_", "accuracy_run_")
    )


def _validate_analysis_export(analysis: dict[str, pd.DataFrame]) -> None:
    for table_name in (
        "model_summary",
        "bounded_summary",
        "usage_summary",
        "run_stability",
    ):
        frame = analysis.get(table_name)
        if not isinstance(frame, pd.DataFrame) or "model" not in frame.columns:
            continue
        duplicates = sorted(
            frame.loc[frame["model"].duplicated(keep=False), "model"]
            .astype(str)
            .unique()
        )
        if duplicates:
            raise ValueError(f"{table_name} has duplicate model entries: {duplicates}")

    for table_name, frame in analysis.items():
        if not isinstance(frame, pd.DataFrame):
            continue
        for column in frame.columns:
            if not _is_unit_score_column(str(column)):
                continue
            numeric = pd.to_numeric(frame[column], errors="coerce")
            invalid = frame[column].notna() & (
                ~np.isfinite(numeric) | numeric.lt(0) | numeric.gt(1)
            )
            if invalid.any():
                values = frame.loc[invalid, column].head(5).tolist()
                raise ValueError(
                    f"{table_name}.{column} has score-like values outside "
                    f"[0, 1]: {values}"
                )


def export_analysis(
    analysis: dict[str, pd.DataFrame],
    output_dir: str | Path,
    *,
    published_model_costs: dict[str, float] | None = None,
) -> dict[str, Path]:
    """Write production analysis artifacts to disk."""
    _validate_analysis_export(analysis)
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    metrics_path = output_path / "metrics.csv"
    model_summary_path = output_path / "summary_by_model.csv"
    variable_summary_path = output_path / "summary_by_variable.csv"
    usage_summary_path = output_path / "usage_summary.csv"
    report_path = output_path / "report.md"

    analysis["metrics"].to_csv(metrics_path, index=False)
    analysis["model_summary"].to_csv(model_summary_path, index=False)
    analysis["variable_summary"].to_csv(variable_summary_path, index=False)
    analysis["usage_summary"].to_csv(usage_summary_path, index=False)
    report_path.write_text(
        render_markdown_report(analysis, published_model_costs=published_model_costs),
        encoding="utf-8",
    )

    exported = {
        "metrics": metrics_path,
        "model_summary": model_summary_path,
        "variable_summary": variable_summary_path,
        "usage_summary": usage_summary_path,
        "report": report_path,
    }
    run_model_summary = analysis.get("run_model_summary", pd.DataFrame())
    if not run_model_summary.empty:
        run_model_summary_path = output_path / "run_model_summary.csv"
        run_model_summary.to_csv(run_model_summary_path, index=False)
        exported["run_model_summary"] = run_model_summary_path

    run_stability = analysis.get("run_stability", pd.DataFrame())
    if not run_stability.empty:
        run_stability_path = output_path / "run_stability_by_model.csv"
        run_stability.to_csv(run_stability_path, index=False)
        exported["run_stability"] = run_stability_path

    return exported
