"""Tests for dashboard payload validation."""

import json

import pytest

from policybench.dashboard_schema import (
    DashboardValidationError,
    assert_valid_dashboard_payload,
    dump_country_payload,
    dump_dashboard_payload,
    validate_country_payload,
    validate_dashboard_payload,
)


def make_bench(country: str = "us") -> dict:
    return {
        "country": country,
        "scenarios": {
            "scenario_001": {
                "country": country,
                "state": "CA" if country == "us" else "London",
                "numAdults": 1,
                "numChildren": 2,
                "totalIncome": 30000,
            }
        },
        "modelStats": [
            {"model": "model-a", "condition": "no_tools", "score": 71.5, "n": 100}
        ],
        "programStats": [{"variable": "snap", "score": 60.0, "mae": 12.0, "n": 100}],
        "heatmap": [
            {
                "model": "model-a",
                "variable": "snap",
                "condition": "no_tools",
                "score": 60.0,
            }
        ],
        "scenarioPredictions": {
            "scenario_001": {
                "snap": {
                    "model-a": {
                        "prediction": 90.0,
                        "groundTruth": 90.0,
                        "thresholdScore": 100.0,
                    },
                }
            }
        },
        "failureModes": {"programs": [], "households": []},
    }


def make_payload() -> dict:
    return {"countries": {"us": make_bench("us"), "uk": make_bench("uk")}}


def test_valid_payload_passes():
    assert validate_dashboard_payload(make_payload()) == []


def test_valid_country_payload_passes():
    assert validate_country_payload(make_bench(), country="us") == []


def test_per_country_payload_at_top_level_gets_specific_error():
    # The exact failure mode observed in the wild: a <run>/<country>/data.json
    # copied to app/src/data.json.
    errors = validate_dashboard_payload(make_bench())
    assert len(errors) == 1
    assert "per-country export" in errors[0]


def test_missing_countries_key():
    assert validate_dashboard_payload({"foo": 1}) == [
        "payload missing top-level 'countries' object"
    ]


def test_country_key_mismatch():
    payload = {"countries": {"us": make_bench("uk")}}
    errors = validate_dashboard_payload(payload)
    assert any("keyed under 'us'" in error for error in errors)


def test_missing_bench_keys_reported():
    bench = make_bench()
    del bench["modelStats"]
    del bench["failureModes"]
    errors = validate_country_payload(bench, country="us")
    assert any("missing required keys" in error for error in errors)
    assert any("modelStats must be a non-empty array" in error for error in errors)


def test_orphan_scenario_predictions_reported():
    bench = make_bench()
    bench["scenarioPredictions"]["scenario_999"] = bench["scenarioPredictions"][
        "scenario_001"
    ]
    errors = validate_country_payload(bench, country="us")
    assert any("scenario_999" in error for error in errors)


def test_no_tools_condition_required():
    bench = make_bench()
    bench["modelStats"][0]["condition"] = "web_search"
    errors = validate_country_payload(bench, country="us")
    assert any("no_tools" in error for error in errors)


def make_wrong_leaf(**extra) -> dict:
    return {"prediction": 100.0, "groundTruth": 90.0, "thresholdScore": 0.0, **extra}


def test_wrong_answer_without_failure_annotation_fails_publish_gate():
    # The gap class shipped in 20260707b: GPT-5.5's default-effort rerun had
    # wrong answers with no judged failureSource. Publishing must fail.
    bench = make_bench()
    bench["scenarioPredictions"]["scenario_001"]["snap"]["model-a"] = make_wrong_leaf()
    errors = validate_country_payload(
        bench, country="us", require_failure_annotations=True
    )
    assert errors == [
        "countries.us.scenarioPredictions.scenario_001.snap.model-a: "
        "wrong answer has no judged failureSource annotation"
    ]


@pytest.mark.parametrize("threshold", [None, 100.0])
def test_wrong_answer_cannot_bypass_publish_gate_with_supplied_threshold(threshold):
    payload = {"countries": {"us": make_bench()}}
    leaf = payload["countries"]["us"]["scenarioPredictions"]["scenario_001"]["snap"]
    leaf["model-a"] = make_wrong_leaf(prediction=0.0, thresholdScore=threshold)

    assert validate_dashboard_payload(payload) == []
    errors = validate_dashboard_payload(payload, require_failure_annotations=True)
    assert any("thresholdScore must match" in error for error in errors)
    assert any("wrong answer has no judged failureSource" in error for error in errors)

    leaf["model-a"]["failureSource"] = "model"
    errors = validate_dashboard_payload(payload, require_failure_annotations=True)
    assert len(errors) == 1 and "thresholdScore must match" in errors[0]


def test_wrong_answer_without_failure_annotation_allowed_in_staged_export():
    # Fold-board staging exports precede the failure audit, so the default
    # (non-publish) validation stays structural.
    bench = make_bench()
    bench["scenarioPredictions"]["scenario_001"]["snap"]["model-a"] = make_wrong_leaf()
    assert validate_country_payload(bench, country="us") == []


def test_wrong_answer_with_failure_annotation_passes_publish_gate():
    bench = make_bench()
    bench["scenarioPredictions"]["scenario_001"]["snap"]["model-a"] = make_wrong_leaf(
        failureSource="model",
        failureSubtype="calculation_error",
        annotation="The model omitted the standard deduction.",
    )
    errors = validate_country_payload(
        bench, country="us", require_failure_annotations=True
    )
    assert errors == []


def test_correct_answer_needs_no_failure_annotation():
    bench = make_bench()
    bench["scenarioPredictions"]["scenario_001"]["snap"]["model-a"] = {
        "prediction": 90.0,
        "groundTruth": 90.0,
        "thresholdScore": 100.0,
    }
    errors = validate_country_payload(
        bench, country="us", require_failure_annotations=True
    )
    assert errors == []


def test_dashboard_payload_threads_annotation_requirement():
    payload = make_payload()
    payload["countries"]["us"]["scenarioPredictions"]["scenario_001"]["snap"][
        "model-a"
    ] = make_wrong_leaf()
    assert validate_dashboard_payload(payload) == []
    errors = validate_dashboard_payload(payload, require_failure_annotations=True)
    assert errors == [
        "countries.us.scenarioPredictions.scenario_001.snap.model-a: "
        "wrong answer has no judged failureSource annotation"
    ]


def test_nan_score_reported():
    bench = make_bench()
    bench["modelStats"][0]["score"] = float("nan")
    errors = validate_country_payload(bench, country="us")
    assert any("finite number" in error for error in errors)


def test_duplicate_model_stats_are_rejected():
    bench = make_bench()
    bench["modelStats"].append(dict(bench["modelStats"][0]))

    errors = validate_country_payload(bench, country="us")

    assert any("duplicate model" in error for error in errors)
    with pytest.raises(DashboardValidationError, match="duplicate model"):
        dump_country_payload(bench, country="us")


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [
        ("modelStats", "exact", -0.1),
        ("programStats", "score", 100.1),
        ("heatmap", "accuracy", 101),
    ],
)
def test_percent_score_fields_must_be_between_zero_and_100(
    section,
    field,
    value,
):
    bench = make_bench()
    bench[section][0][field] = value

    errors = validate_country_payload(bench, country="us")

    assert any(field in error and "[0, 100]" in error for error in errors)


def test_scenario_prediction_scores_are_range_checked():
    bench = make_bench()
    record = bench["scenarioPredictions"]["scenario_001"]["snap"]["model-a"]
    record["thresholdScore"] = 100.1

    errors = validate_country_payload(bench, country="us")

    assert any("thresholdScore" in error and "[0, 100]" in error for error in errors)


def test_failure_mode_percentages_are_range_checked():
    bench = make_bench()
    bench["failureModes"]["programs"].append(
        {"variable": "snap", "overallCorrectPct": -0.1}
    )

    errors = validate_country_payload(bench, country="us")

    assert any("overallCorrectPct" in error and "[0, 100]" in error for error in errors)


def test_global_weights_must_be_between_zero_and_one():
    bench = make_bench()
    bench["globalWeights"] = {"household": {"snap": 1.01}}

    errors = validate_country_payload(bench, country="us")

    assert any("globalWeights.household.snap" in error for error in errors)
    assert any("[0, 1]" in error for error in errors)


CORRECTED = {"scenarioId": "scenario_001", "variable": "snap", "source": "law"}


def correction_errors(corrections, change=lambda bench: None) -> list[str]:
    bench = make_bench()
    snap = bench["scenarioPredictions"]["scenario_001"]
    snap["ssi"] = {"model-a": dict(snap["snap"]["model-a"])}
    bench["referenceCorrections"] = corrections
    change(bench)
    return validate_country_payload(bench, country="us")


def test_the_corrected_references_are_optional_and_checked():
    assert validate_country_payload(make_bench(), country="us") == []
    for source in ("engine", "law"):
        assert correction_errors([{**CORRECTED, "source": source}]) == []
    assert correction_errors([CORRECTED, {**CORRECTED, "variable": "ssi"}]) == []


@pytest.mark.parametrize(
    "corrections, message",
    [
        # A release that corrects nothing leaves the key out.
        ([], "must be a non-empty array"),
        (None, "must be a non-empty array"),
        ({}, "must be a non-empty array"),
        ([CORRECTED["variable"]], "must be a non-empty array"),
        ([{"scenarioId": "scenario_001", "variable": "snap"}], "the texts"),
        ([{**CORRECTED, "value": 1.0}], "the texts"),
        ([{**CORRECTED, "source": None}], "the texts"),
        ([{**CORRECTED, "source": "ruling"}], "source must be one of"),
        ([CORRECTED, CORRECTED], "name each output once"),
        ([{**CORRECTED, "variable": "ssi"}, CORRECTED], "in scenario and variable"),
        ([{**CORRECTED, "variable": "tanf"}], "tanf is not a scored output"),
        ([{**CORRECTED, "scenarioId": "scenario_999"}], "is not a scored output"),
    ],
)
def test_a_malformed_list_of_corrected_references_is_refused(corrections, message):
    errors = correction_errors(corrections)
    assert len(errors) == 1 and message in errors[0], errors
    assert errors[0].startswith("countries.us.referenceCorrections")


def test_an_excluded_output_cannot_be_a_corrected_reference():
    def exclude(bench):
        cells = bench["scenarioPredictions"]["scenario_001"]["snap"]
        cells["model-a"]["scored"] = False

    assert correction_errors([CORRECTED], exclude) == [
        "countries.us.referenceCorrections.scenario_001.snap is not a scored output"
    ]
    # A payload without answers is reported as such, and the check doesn't fall over.
    errors = correction_errors(
        [CORRECTED], lambda bench: bench.update(scenarioPredictions=None)
    )
    assert any("scenarioPredictions must be an object" in error for error in errors)


def test_unbounded_error_metrics_are_not_score_range_checked():
    bench = make_bench()
    bench["modelStats"][0]["mae"] = 10_000
    bench["modelStats"][0]["mape"] = 111.0

    assert validate_country_payload(bench, country="us") == []


def test_dump_rejects_nan_anywhere():
    payload = make_payload()
    payload["countries"]["us"]["programStats"][0]["mae"] = float("nan")
    # Structural checks don't cover every numeric leaf; allow_nan=False is the
    # backstop because JSON.parse in the browser rejects NaN literals.
    with pytest.raises(ValueError):
        dump_dashboard_payload(payload)


def test_dump_round_trips():
    payload = make_payload()
    assert json.loads(dump_dashboard_payload(payload)) == payload
    bench = make_bench()
    assert json.loads(dump_country_payload(bench, country="us")) == bench


def test_assert_raises_with_readable_message():
    with pytest.raises(DashboardValidationError) as excinfo:
        assert_valid_dashboard_payload(make_bench(), source="app/src/data.json")
    message = str(excinfo.value)
    assert "app/src/data.json" in message
    assert "per-country export" in message
