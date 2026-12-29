"""Properties of the Python leaderboard scorers on synthetic inputs.

* For signed dollar amounts, row_hit_scores and bounded_row_score give full
  credit for equality and stay in [0, 1] without increasing as error grows.
* For amounts, continuous_row_score gives clipped relative credit, with only
  exact zero earning credit against zero.
* For amounts, row_hit_scores includes both endpoints of the $1 and 1%, 5%
  and 10% bands, using $1 for every band at zero. The $1 band allows for the last
  bits a subtraction loses, and for less than a millionth of a dollar.
* For two-decimal dollar amounts, row_hit_scores includes a difference of
  exactly 100 cents and not one of 101. Exact percentage boundaries can still
  fail this check.
* For every amount pair, threshold_score_single_prediction averages the four
  hit indicators from row_hit_scores.
* For binary references, row_hit_scores and bounded_row_score credit only
  matching 0/1 flags, and for every output both give missing answers zero.
* For sparse mixed households, equal_weight_scores_by_model averages continuous
  scores equally across people in a group, groups in a household and households.
* For mixed rows in any order, household_headline_scores averaged by model
  reproduces weighted_hit_rate_scores_by_model for every headline metric.
* For the same group weights, canonical_filtered_scores without filters matches
  the headline means and the means of bounded_household_scores on a 0–100 scale.
* For every committed scorer vector, canonical_filtered_scores reproduces the
  stored scores after independent permutations of references and predictions,
  with the other accepted amounts the vector lists.
"""

import json
from math import inf, nextafter
from pathlib import Path
from statistics import fmean

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from policybench.analysis import (
    bounded_global_variable_weights,
    bounded_household_scores,
    bounded_row_score,
    continuous_row_score,
    equal_weight_scores_by_model,
    household_headline_scores,
    row_hit_scores,
    threshold_score_single_prediction,
    weighted_hit_rate_scores_by_model,
)
from policybench.scorer_vectors import (
    DEFAULT_FIXTURE_PATH,
    _build_case,
    canonical_filtered_scores,
)
from policybench.spec import output_group_id
from tests.test_scorer_vectors import _accepted_from_vector, _frames_from_vector

HITS = ("exact", "within_1pct", "within_5pct", "within_10pct")
METRICS = (*HITS, "threshold_score")
AMOUNT = "income_tax"
FLAG = "head_medicaid_eligible"


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    reference=st.one_of(st.just(0), st.integers(-100_000, 100_000)),
    errors=st.tuples(st.integers(-100_000, 100_000), st.integers(-100_000, 100_000)),
)
def test_amount_credit_decreases_with_error(reference, errors):
    previous = dict.fromkeys((*METRICS, "continuous"), 1.0)
    for error in (0, *sorted(errors, key=abs)):
        prediction = reference + error
        hits = row_hit_scores(AMOUNT, reference, prediction)
        assert all(hits[key] in (0, 1) for key in HITS)
        mean = fmean(hits[key] for key in HITS)
        assert hits["threshold_score"] == mean
        assert threshold_score_single_prediction(AMOUNT, reference, prediction) == mean

        score = bounded_row_score(AMOUNT, reference, prediction)
        assert score == continuous_row_score(reference, prediction)
        if reference:
            remaining = max(0, abs(reference) - abs(error))
            assert score == pytest.approx(remaining / abs(reference), abs=1e-12)
        else:
            assert score == float(prediction == 0)
        current = dict(hits, continuous=score)
        if error == 0:
            assert current == dict.fromkeys(previous, 1.0)
        for key in previous:
            assert 0 <= current[key] <= previous[key]
        previous = current


@pytest.mark.parametrize("reference", [-200, 0, 200])
@pytest.mark.parametrize("direction", [-1, 1])
@pytest.mark.parametrize("metric,width", list(zip(HITS, (1, 2, 10, 20), strict=True)))
def test_inclusive_hit_bands(reference, direction, metric, width):
    # At +/-200 every endpoint is representable and each band has a distinct width.
    edge = reference + direction * (width if reference else 1)
    inside = nextafter(edge, reference)
    outside = nextafter(edge, direction * inf)
    assert row_hit_scores(AMOUNT, reference, inside)[metric] == 1
    assert row_hit_scores(AMOUNT, reference, edge)[metric] == 1
    assert row_hit_scores(AMOUNT, reference, outside)[metric] == 0


@settings(max_examples=200, deadline=None, derandomize=True)
@given(cents=st.integers(0, 10_000))
def test_one_dollar_in_cents(cents):
    """2.39 - 1.39 is a hair over 1 as a float, and still counts as $1. A real
    hair over does not."""
    truth, dollar = cents / 100, (cents + 100) / 100
    for one, other in ((truth, dollar), (dollar, truth)):
        assert row_hit_scores(AMOUNT, one, other)["exact"] == 1
    assert row_hit_scores(AMOUNT, truth, nextafter(dollar, inf))["exact"] == 0
    assert row_hit_scores(AMOUNT, truth, (cents + 101) / 100)["exact"] == 0


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="finding: exact percentage differences in cents can round past the cutoff",
)
@pytest.mark.parametrize("percent", [1, 5, 10])
@settings(max_examples=200, deadline=None, derandomize=True)
@given(dollars=st.integers(1, 100_000))
def test_percentage_boundary_in_cents(percent, dollars):
    prediction = dollars * (100 + percent) / 100
    assert row_hit_scores(AMOUNT, dollars, prediction)[f"within_{percent}pct"] == 1


@pytest.mark.parametrize("reference", [0, 1])
@pytest.mark.parametrize("prediction", [-1, 0, 0.5, nextafter(1, 0), 1, 2])
def test_binary_requires_exact_flag(reference, prediction):
    match = float(prediction == reference)
    assert row_hit_scores(FLAG, reference, prediction) == dict.fromkeys(METRICS, match)
    assert bounded_row_score(FLAG, reference, prediction) == match


@pytest.mark.parametrize("prediction", [None, np.nan])
@pytest.mark.parametrize(
    "variable,reference", [(FLAG, 0), (FLAG, 1), (AMOUNT, 0), (AMOUNT, -1), (AMOUNT, 1)]
)
def test_missing_answers_receive_no_credit(variable, reference, prediction):
    assert row_hit_scores(variable, reference, prediction) == dict.fromkeys(METRICS, 0)
    assert bounded_row_score(variable, reference, prediction) == 0


@settings(max_examples=200, deadline=None, derandomize=True)
@given(seed=st.integers(0, 2**32 - 1), metric=st.sampled_from(METRICS))
def test_household_means_and_row_order(seed, metric):
    rng = np.random.default_rng(seed)
    truth, predictions = _build_case(
        rng, n_scenarios=3, variables=[AMOUNT, "snap", FLAG, "spouse_medicaid_eligible"]
    )
    # The generator supplies every model cell, including explicit missing answers.
    cells = predictions.merge(truth, on=["scenario_id", "variable"])
    cells["score"] = [
        bounded_row_score(row.variable, row.value, row.prediction)
        for row in cells.itertuples()
    ]
    cells["group"] = cells["variable"].map(output_group_id)
    groups = cells.groupby(["model", "scenario_id", "group"])["score"].mean()
    households = groups.groupby(["model", "scenario_id"]).mean()
    expected = households.groupby("model").mean().to_dict()

    shuffled = truth.sample(frac=1, random_state=rng)
    shuffled_predictions = predictions.sample(frac=1, random_state=rng)
    equal = equal_weight_scores_by_model(shuffled, shuffled_predictions)
    assert equal.set_index("model")["equal_score"].to_dict() == pytest.approx(
        expected, abs=1e-12
    )

    rates = weighted_hit_rate_scores_by_model(truth, predictions, {}).set_index("model")
    headline = household_headline_scores(
        shuffled, shuffled_predictions, {}, metric=metric
    )
    means = headline.groupby("model")["score"].mean().to_dict()
    assert means == pytest.approx(rates[f"weighted_{metric}"].to_dict(), abs=1e-12)


FIXTURE = json.loads((Path(__file__).parents[1] / DEFAULT_FIXTURE_PATH).read_text())


@pytest.mark.parametrize("vector", FIXTURE["vectors"], ids=lambda v: v["name"])
def test_committed_scores_survive_reordering(vector):
    truth, predictions = _frames_from_vector(vector)
    scores, _ = canonical_filtered_scores(
        truth.sample(frac=1, random_state=1),
        predictions.sample(frac=1, random_state=2),
        vector["globalWeights"][vector["weightsView"]],
        set(vector["programFilter"]),
        vector["referenceFilter"],
        vector["field"],
        accepted_values=_accepted_from_vector(vector),
    )
    assert scores == pytest.approx(vector["expectedScores"], abs=FIXTURE["tolerance"])


@pytest.mark.parametrize("field", ["exact", "within1pct", "continuous"])
def test_unfiltered_vectors_match_household_means(field):
    name = f"unfiltered_full_{field}"
    vector = next(v for v in FIXTURE["vectors"] if v["name"] == name)
    truth, predictions = _frames_from_vector(vector)
    weights = bounded_global_variable_weights(truth, {}).to_dict()
    scores, _ = canonical_filtered_scores(
        truth.iloc[::-1], predictions, weights, set(weights), "all", field
    )
    if field == "continuous":
        households = bounded_household_scores(truth, predictions, {})
    else:
        metric = "exact" if field == "exact" else "within_1pct"
        households = household_headline_scores(truth, predictions, {}, metric=metric)
    expected = households.groupby("model")["score"].mean() * 100
    assert scores == pytest.approx(expected.to_dict(), abs=FIXTURE["tolerance"])
