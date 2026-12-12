"""Tests for full-population scoring weights."""

import json
from types import SimpleNamespace

import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench import population_weights
from policybench.population_weights import (
    _clear_formula_owned_output_inputs,
    _weights_from_contributions,
    load_population_weight_payload,
    population_weight_series,
)
from policybench.spec import get_output_ids


def test_population_weight_artifact_covers_headline_output_groups():
    payload = load_population_weight_payload()
    assert set(payload["countries"]) == {"us", "uk"}

    for country in ["us", "uk"]:
        expected = set(get_output_ids(country, "headline"))
        country_payload = payload["countries"][country]
        for kind in ["household", "aggregate", "equal"]:
            weights = country_payload["weights"][kind]
            assert set(weights) == expected
            assert sum(weights.values()) == pytest.approx(1.0)


def test_population_weight_artifact_has_expected_nonzero_weights():
    us = population_weight_series("us", "household")
    uk = population_weight_series("uk", "household")

    assert us["federal_income_tax_before_refundable_credits"] > 0
    assert us["payroll_tax"] > 0
    assert us["person_medicaid_eligible"] > 0
    assert us["snap"] > 0
    assert uk["income_tax"] > 0
    assert uk["universal_credit"] > 0
    assert uk["pip"] > 0

    assert us["local_income_tax"] > 0


def test_weights_from_contributions_uses_household_weights_and_aggregate_sums():
    contributions = pd.DataFrame(
        {
            "tax": [10.0, 0.0],
            "benefit": [0.0, 10.0],
        },
        index=["h1", "h2"],
    )
    household_net_income = pd.Series({"h1": 100.0, "h2": 10.0})
    household_weight = pd.Series({"h1": 1.0, "h2": 9.0})

    result = _weights_from_contributions(
        country="test",
        contributions=contributions,
        household_net_income=household_net_income,
        household_weight=household_weight,
        metadata={"source_dataset": "unit test"},
    )

    assert result["weights"]["aggregate"]["tax"] == pytest.approx(0.1)
    assert result["weights"]["aggregate"]["benefit"] == pytest.approx(0.9)
    assert result["weights"]["household"]["tax"] == pytest.approx(0.01 / 0.91)
    assert result["weights"]["household"]["benefit"] == pytest.approx(0.9 / 0.91)
    assert result["metadata"]["positive_weight_households"] == 2
    assert result["metadata"]["total_household_weight"] == pytest.approx(10.0)


def test_clear_formula_owned_output_inputs_deletes_only_active_formula_outputs():
    class FakeVariable:
        def __init__(self, has_formula: bool):
            self.has_formula = has_formula

        def get_formula(self, period: str):
            return (lambda *_: None) if self.has_formula else None

    class FakeHolder:
        def __init__(self, known_periods):
            self._known_periods = list(known_periods)
            self.deleted = False

        def get_known_periods(self):
            return list(self._known_periods)

        def delete_arrays(self):
            self.deleted = True
            self._known_periods = []

    holders = {
        "formula_output": FakeHolder(["2026"]),
        "input_output": FakeHolder(["2026"]),
        "uncached_formula_output": FakeHolder([]),
    }
    sim = SimpleNamespace(
        tax_benefit_system=SimpleNamespace(
            variables={
                "formula_output": FakeVariable(True),
                "input_output": FakeVariable(False),
                "uncached_formula_output": FakeVariable(True),
            }
        ),
        get_holder=lambda name: holders[name],
    )
    outputs = [
        SimpleNamespace(pe_variable="formula_output"),
        SimpleNamespace(pe_variable="input_output"),
        SimpleNamespace(pe_variable="uncached_formula_output"),
    ]

    cleared = _clear_formula_owned_output_inputs(sim, outputs, 2026)

    assert cleared == ["formula_output"]
    assert holders["formula_output"].deleted
    assert not holders["input_output"].deleted
    assert not holders["uncached_formula_output"].deleted


def test_population_weight_artifact_covers_current_headline_spec():
    """Drift sentinel for the committed population-weight artifact.

    The headline ranking pulls variable weights from this artifact. If a spec
    rename (e.g. from a model/microdata bump) left an output group uncovered,
    ``bounded_global_variable_weights`` would refuse to score the board.
    Check ids and tax years without pinning the weight values or household
    counts, which change with each microdata refresh.
    """
    from policybench.config import TAX_YEAR
    from policybench.population_weights import matching_population_weight_series
    from policybench.spec import output_group_id

    payload = load_population_weight_payload()
    for country in ("us", "uk"):
        country_payload = payload["countries"][country]
        assert country_payload["metadata"]["tax_year"] == TAX_YEAR, (
            f"{country} population weights target tax year "
            f"{country_payload['metadata']['tax_year']}, not TAX_YEAR={TAX_YEAR}."
        )
        groups = list(
            dict.fromkeys(
                output_group_id(o) for o in get_output_ids(country, "headline")
            )
        )
        for kind in ("household", "equal", "aggregate"):
            assert (
                matching_population_weight_series(country, kind, groups) is not None
            ), (
                f"{country}/{kind} population weights do not cover the current "
                "headline output groups; regenerate population_weights.json."
            )


@pytest.mark.parametrize("kind", ["household", "aggregate", "equal"])
def test_required_weights_report_missing_groups(tmp_path, monkeypatch, kind):
    path = tmp_path / "weights.json"
    monkeypatch.setattr(
        population_weights,
        "load_population_weight_payload",
        lambda: load_population_weight_payload(path),
    )
    groups = ["snap", "ssi", "tanf"]
    with pytest.raises(ValueError, match=f"us.*{kind}.*snap.*ssi.*tanf"):
        population_weights.required_population_weight_series("us", kind, groups)

    country = {"weights": {kind: {"snap": 0.4, "tanf": 0.6}}}
    path.write_text(json.dumps({"countries": {"us": country}}))
    with pytest.raises(ValueError, match=f"us.*{kind}.*ssi") as exc:
        population_weights.required_population_weight_series("us", kind, groups)
    assert "snap" not in str(exc.value)


@pytest.mark.parametrize("invalid", [None, -0.1, float("nan"), float("inf"), True, "1"])
def test_invalid_population_weight_is_not_zero_or_sample(monkeypatch, invalid):
    weights = {"household": {"snap": 1, "ssi": invalid}}
    monkeypatch.setattr(
        population_weights,
        "load_population_weight_payload",
        lambda: {"countries": {"us": {"weights": weights}}},
    )
    with pytest.raises(ValueError, match="ssi"):
        population_weights.required_population_weight_series(
            "us", "household", ["snap", "ssi"]
        )


@given(st.lists(st.integers(0, 100), min_size=1, max_size=8))
def test_required_weights_match_probe_for_covered_groups(values):
    groups = [f"group_{i}" for i in range(len(values))]
    weights = dict(zip(groups, values))
    country = {"weights": {"household": weights}}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            population_weights,
            "load_population_weight_payload",
            lambda path=None: {"countries": {"us": country}},
        )
        request = [*reversed(groups), groups[0]]
        pd.testing.assert_series_equal(
            population_weights.required_population_weight_series(
                "us", "household", request
            ),
            population_weights.matching_population_weight_series(
                "us", "household", request
            ),
            check_exact=True,
        )


@pytest.mark.parametrize("selected,other", [("us", "uk"), ("uk", "us")])
def test_partial_regeneration_preserves_other_country(
    tmp_path, monkeypatch, selected, other
):
    path = tmp_path / "weights.json"
    original = {"metadata": {"tax_year": 2026}, "weights": {"household": {"a": 1}}}
    prior = {
        "metadata": {"tax_year": 2026},
        "countries": {other: original, selected: {}},
    }
    path.write_text(json.dumps(prior))

    def regenerate(countries, *, year):
        assert countries == [selected]
        return {"metadata": {"tax_year": year}, "countries": {selected: {"new": True}}}

    monkeypatch.setattr(
        population_weights, "generate_population_weight_payload", regenerate
    )
    population_weights.write_population_weight_payload(path, [selected], year=2026)
    updated = load_population_weight_payload(path)
    assert updated["countries"] == {selected: {"new": True}, other: original}

    with pytest.raises(ValueError, match="tax year"):
        population_weights.write_population_weight_payload(path, [selected], year=2027)
    assert load_population_weight_payload(path) == updated
