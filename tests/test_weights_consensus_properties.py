"""Population scoring and consensus review properties for synthetic inputs.

* normalize_weights preserves the proportions of finite nonnegative integer
  weights, giving unit mass for a positive total and zero mass otherwise.
* population_weight_series reproduces every US and UK headline group's share
  of raw household impact or aggregate dollars, or its equal share.
* matching_population_weight_series renormalizes any covered group selection
  once per distinct group, regardless of repetitions or order.
* matching_population_weight_series declines any selection with an unknown group.
* _weights_from_contributions averages absolute shares bounded by net income
  and total impact across positive-weight households, in any row order.
* _weights_from_contributions totals absolute dollars by population weight for
  the aggregate view, regardless of household order or contribution signs.
* consensus_flags counts only remaining supporters when a model answers
  correctly or abstains, using the fixed ranking for the top-five trigger.
* consensus_flags applies the extra minimum to every zero cluster, even when
  enough top models agree on zero to trigger a nonzero answer.
* consensus_flags flags unanimous binary answers at the default membership
  threshold only for a mismatch in mismatch mode.
* consensus_flags treats cent amounts exactly at any cent tolerance as exact.
"""

import math

import pandas as pd
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from policybench.consensus import ConsensusParams, consensus_flags
from policybench.population_weights import (
    _weights_from_contributions,
    load_population_weight_payload,
    matching_population_weight_series,
    normalize_weights,
    population_weight_series,
)
from policybench.spec import get_output_ids
from tests.test_consensus import make_payload

COUNTRIES = ("us", "uk")
KINDS = ("household", "aggregate", "equal")


@settings(max_examples=200, deadline=None, derandomize=True)
@given(st.lists(st.integers(0, 10**12), max_size=30))
def test_normalization_preserves_shares(values):
    total = sum(values)
    weights = normalize_weights(pd.Series(values, dtype=float))
    assert all(math.isfinite(w) and w >= 0 for w in weights)
    assert math.fsum(weights) == pytest.approx(1 if total else 0)
    assert weights.tolist() == pytest.approx([v / (total or 1) for v in values])


@pytest.mark.parametrize("country", COUNTRIES)
@pytest.mark.parametrize("kind", KINDS)
def test_artifact_and_loaded_shares_match_raw_impact(country, kind):
    payload = load_population_weight_payload()["countries"][country]
    groups = get_output_ids(country, "headline")
    raw = dict.fromkeys(groups, 1) if kind == "equal" else payload["raw"][kind]
    assert set(raw) == set(groups)
    total = math.fsum(raw.values())
    assert total > 0
    expected = {group: value / total for group, value in raw.items()}
    stored = payload["weights"][kind]
    assert all(math.isfinite(w) and w >= 0 for w in stored.values())
    assert stored == pytest.approx(expected)
    assert population_weight_series(country, kind).to_dict() == pytest.approx(expected)


@settings(max_examples=200, deadline=None, derandomize=True)
@given(st.sampled_from(COUNTRIES), st.sampled_from(KINDS), st.data())
def test_filters_preserve_relative_impact_or_decline_partial_coverage(
    country, kind, data
):
    groups = get_output_ids(country, "headline")
    selected = data.draw(st.lists(st.sampled_from(groups), min_size=1, max_size=25))
    stored = load_population_weight_payload()["countries"][country]["weights"][kind]
    unique = {group: stored[group] for group in selected}
    total = math.fsum(unique.values())
    expected = {group: w / (total or 1) for group, w in unique.items()}
    for request in (selected, [*reversed(selected), selected[0]]):
        weights = matching_population_weight_series(country, kind, request)
        assert weights is not None
        assert weights.index.is_unique
        assert weights.to_dict() == pytest.approx(expected)
    unknown = [*selected, "unknown_group"]
    assert matching_population_weight_series(country, kind, unknown) is None


_amount = st.integers(-100_000, 100_000)
_household = st.tuples(_amount, _amount, _amount, st.integers(1, 100))


@settings(max_examples=200, deadline=None, derandomize=True)
@given(st.lists(_household, min_size=1, max_size=10), st.data())
def test_population_impacts_match_per_household_accounting(rows, data):
    # Independent scalar calculation of the bounded shares in
    # analysis.bounded_global_variable_weights and the budget view.
    columns = ["snap", "payroll_tax"]
    frame = pd.DataFrame(rows, columns=[*columns, "income", "mass"])
    household = dict.fromkeys(columns, 0.0)
    aggregate = dict.fromkeys(columns, 0.0)
    for benefit, tax, income, mass in rows:
        bound = max(abs(income), abs(benefit) + abs(tax))
        for group, value in zip(columns, (benefit, tax), strict=True):
            aggregate[group] += mass * abs(value)
            if bound:
                household[group] += mass * abs(value) / bound

    order = data.draw(st.permutations(range(len(rows))))
    for sample in (frame, frame.iloc[order]):
        result = _weights_from_contributions(
            country="us",
            contributions=sample[columns],
            household_net_income=sample["income"],
            household_weight=sample["mass"],
            metadata={},
        )
        assert result["raw"]["aggregate"] == pytest.approx(aggregate)
        assert result["raw"]["household"] == pytest.approx(
            {key: value / sum(frame["mass"]) for key, value in household.items()}
        )
        for kind, amounts in (("household", household), ("aggregate", aggregate)):
            total = math.fsum(amounts.values())
            assert result["weights"][kind] == pytest.approx(
                {key: value / (total or 1) for key, value in amounts.items()}
            )


# The default triggers in docs/audit.md depend on modelStats rank. Give the
# fixture a different prediction order so it cannot stand in for the ranking.
RANKING = [f"m{i}" for i in range(16)]


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    st.sets(st.sampled_from(RANKING), min_size=1),
    st.sampled_from([0, 50]),
    st.data(),
)
def test_one_changed_vote_at_the_default_triggers(supporters, wrong, data):
    changed = data.draw(st.sampled_from(sorted(supporters)))
    for replacement in (wrong, 100, None, ("unparsed", wrong)):
        answers = {m: wrong if m in supporters else 100 for m in reversed(RANKING)}
        answers[changed] = replacement
        payload = make_payload(RANKING, {("s", "snap"): (100, True, answers)})
        flags = consensus_flags(payload)

        remaining = supporters if replacement == wrong else supporters - {changed}
        top = [m for m in RANKING[:5] if m in remaining]
        triggers = []
        if len(remaining) >= 15:
            triggers.append("min_models")
        if len(top) >= 3:
            triggers.append("min_top")
        if not triggers or (wrong == 0 and len(remaining) < 15):
            assert flags == []
            continue
        (flag,) = flags
        (cluster,) = flag["clusters"]
        assert flag["trigger"] == triggers
        assert cluster["answer"] == wrong
        assert cluster["models"] == sorted(remaining)
        assert cluster["top_models"] == top
        answered = len(RANKING) - int(replacement not in (wrong, 100))
        assert flag["models_answered"] == answered
        assert flag["models_exact"] == answered - len(remaining)


@pytest.mark.parametrize("mode", ["skip", "mismatch"])
@pytest.mark.parametrize("reference", [0, 1])
@pytest.mark.parametrize("answer", [0, 1])
def test_unanimous_eligibility_at_default_threshold(mode, reference, answer):
    ranking = RANKING[:15]
    answers = dict.fromkeys(ranking, answer)
    cells = {("s", "head_medicaid_eligible"): (reference, True, answers)}
    params = ConsensusParams(binary_outputs=mode)
    flags = consensus_flags(make_payload(ranking, cells), params)
    assert bool(flags) == (mode == "mismatch" and answer != reference)
    if flags:
        (flag,) = flags
        assert flag["models_exact"] == 0
        assert flag["clusters"][0]["answer"] == answer


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="finding: consensus flags 4 cents against 3 at a 1-cent tolerance",
)
@settings(max_examples=200, deadline=None, derandomize=True)
@example(reference_cents=3, tolerance_cents=1)
@given(reference_cents=st.integers(0, 100_000), tolerance_cents=st.integers(1, 1000))
def test_cent_amount_at_inclusive_tolerance(reference_cents, tolerance_cents):
    # Construct all three decimal amounts from integer cents independently.
    answer = (reference_cents + tolerance_cents) / 100
    cells = {("s", "snap"): (reference_cents / 100, True, {"m": answer})}
    params = ConsensusParams(
        min_models=1, answer_rounding="cents", tolerance=tolerance_cents / 100
    )
    assert consensus_flags(make_payload(["m"], cells), params) == []
