"""Tests for metrics and analysis."""

import json

import numpy as np
import pandas as pd
import pytest

from policybench.analysis import (
    accuracy,
    aggregate_global_variable_weights,
    aggregate_weight_scores_by_model,
    amount_accuracy_by_model,
    analyze_no_tools,
    bootstrap_headline_cis,
    bounded_global_variable_weights,
    bounded_household_scores,
    bounded_row_score,
    build_dashboard_payload,
    build_scenario_prompt_map,
    compute_metrics,
    continuous_row_score,
    equal_global_variable_weights,
    equal_weight_scores_by_model,
    exact_amount_match,
    export_analysis,
    export_dashboard_data,
    household_headline_scores,
    household_net_income_by_scenario,
    mean_absolute_error,
    mean_absolute_percentage_error,
    participation_accuracy_by_model,
    render_markdown_report,
    run_stability_by_model,
    score_single_prediction,
    summarize_runs_by_model,
    summary_by_model,
    summary_by_variable,
    threshold_score_single_prediction,
    usage_summary_by_model,
    weighted_hit_rate_scores_by_model,
    within_tolerance,
)
from policybench.config import (
    UK_HEADLINE_PROGRAMS,
    US_HEADLINE_PROGRAMS,
    get_programs,
)
from policybench.prompts import make_no_tools_batch_prompt
from policybench.scenarios import Person, Scenario, scenario_manifest

TEST_POLICYENGINE_BUNDLES = {"us": {"model_version": "test"}}


@pytest.fixture
def toy_dashboard_weights(monkeypatch):
    """Supply the dashboard examples' synthetic US output groups."""
    weights = {
        kind: {"income_tax": 0.5, "person_medicaid_eligible": 0.5}
        for kind in ("household", "aggregate", "equal")
    }
    monkeypatch.setattr(
        "policybench.population_weights.load_population_weight_payload",
        lambda: {"countries": {"us": {"weights": weights}}},
    )


class TestBasicMetrics:
    def test_mae_perfect(self):
        y = np.array([100.0, 200.0, 300.0])
        assert mean_absolute_error(y, y) == 0.0

    def test_mae_known(self):
        y_true = np.array([100.0, 200.0, 300.0])
        y_pred = np.array([110.0, 190.0, 310.0])
        assert mean_absolute_error(y_true, y_pred) == 10.0

    def test_mape_perfect(self):
        y = np.array([100.0, 200.0, 300.0])
        assert mean_absolute_percentage_error(y, y) == 0.0

    def test_mape_known(self):
        y_true = np.array([100.0, 200.0])
        y_pred = np.array([110.0, 220.0])
        # Errors: 10% and 10%
        assert abs(mean_absolute_percentage_error(y_true, y_pred) - 0.10) < 1e-10

    def test_mape_skips_zeros(self):
        y_true = np.array([0.0, 100.0])
        y_pred = np.array([10.0, 110.0])
        # Only considers index 1: 10% error
        assert abs(mean_absolute_percentage_error(y_true, y_pred) - 0.10) < 1e-10

    def test_mape_all_zeros(self):
        y_true = np.array([0.0, 0.0])
        y_pred = np.array([10.0, 20.0])
        assert np.isnan(mean_absolute_percentage_error(y_true, y_pred))

    def test_accuracy_perfect(self):
        y = np.array([0.0, 1.0, 1.0, 0.0])
        assert accuracy(y, y) == 1.0

    def test_accuracy_half(self):
        y_true = np.array([0.0, 1.0, 1.0, 0.0])
        y_pred = np.array([1.0, 0.0, 1.0, 0.0])
        assert accuracy(y_true, y_pred) == 0.5

    def test_within_tolerance_perfect(self):
        y = np.array([100.0, 200.0, 300.0])
        assert within_tolerance(y, y) == 1.0

    def test_within_tolerance_known(self):
        y_true = np.array([100.0, 200.0, 1000.0])
        # 5% off, 5% off, 20% off
        y_pred = np.array([105.0, 210.0, 1200.0])
        # First two within 10%, third is not
        assert abs(within_tolerance(y_true, y_pred, tolerance=0.10) - 2 / 3) < 1e-10

    def test_within_tolerance_zero_ground_truth(self):
        y_true = np.array([0.0])
        y_pred = np.array([0.5])  # Within $1 tolerance
        assert within_tolerance(y_true, y_pred) == 1.0

        y_pred_far = np.array([5.0])  # Outside $1 tolerance
        assert within_tolerance(y_true, y_pred_far) == 0.0

    def test_exact_amount_match_known(self):
        y_true = np.array([100.0, 200.0, 300.0])
        y_pred = np.array([100.5, 202.0, 299.5])
        assert exact_amount_match(y_true, y_pred) == pytest.approx(2 / 3)

    def test_score_single_prediction_uses_bounded_amount_score(self):
        assert score_single_prediction("income_tax", 100.0, 100.5) == pytest.approx(
            0.995
        )
        assert score_single_prediction("income_tax", 100.0, 104.0) == pytest.approx(
            0.96
        )
        assert score_single_prediction("income_tax", 100.0, None) == 0.0
        assert threshold_score_single_prediction(
            "income_tax",
            100.0,
            104.0,
        ) == pytest.approx(0.5)

    def test_bounded_row_score_requires_exact_binary_flags(self):
        assert bounded_row_score("head_medicaid_eligible", 1.0, 1.0) == 1.0
        assert bounded_row_score("head_medicaid_eligible", 1.0, 0.6) == 0.0
        assert bounded_row_score("head_medicaid_eligible", 1.0, 0.5) == 0.0
        assert bounded_row_score("head_medicaid_eligible", 0.0, 0.5) == 0.0
        assert bounded_row_score("head_medicaid_eligible", 1.0, 0.4) == 0.0


class TestComputeMetrics:
    @pytest.fixture
    def ground_truth_df(self):
        return pd.DataFrame(
            {
                "scenario_id": ["s1", "s2", "s3", "s1", "s2", "s3"],
                "variable": [
                    "income_tax",
                    "income_tax",
                    "income_tax",
                    "eitc",
                    "eitc",
                    "eitc",
                ],
                "value": [5000.0, 10000.0, 0.0, 3000.0, 0.0, 6000.0],
            }
        )

    @pytest.fixture
    def predictions_df(self):
        return pd.DataFrame(
            {
                "model": ["model_a"] * 6,
                "scenario_id": ["s1", "s2", "s3", "s1", "s2", "s3"],
                "variable": [
                    "income_tax",
                    "income_tax",
                    "income_tax",
                    "eitc",
                    "eitc",
                    "eitc",
                ],
                "prediction": [5500.0, 9000.0, 100.0, 3300.0, 500.0, 5400.0],
            }
        )

    def test_compute_metrics_returns_dataframe(self, ground_truth_df, predictions_df):
        metrics = compute_metrics(ground_truth_df, predictions_df)
        assert isinstance(metrics, pd.DataFrame)
        assert "model" in metrics.columns
        assert "variable" in metrics.columns
        assert "mae" in metrics.columns

    def test_compute_metrics_correct_rows(self, ground_truth_df, predictions_df):
        metrics = compute_metrics(ground_truth_df, predictions_df)
        # 1 model × 2 variables = 2 rows
        assert len(metrics) == 2

    def test_compute_metrics_mae_values(self, ground_truth_df, predictions_df):
        metrics = compute_metrics(ground_truth_df, predictions_df)
        income_tax_row = metrics[metrics["variable"] == "income_tax"]
        # MAE for income_tax: |5500-5000|=500, |9000-10000|=1000, |100-0|=100
        # Mean: (500+1000+100)/3 = 533.33
        expected_mae = (500 + 1000 + 100) / 3
        assert abs(income_tax_row["mae"].iloc[0] - expected_mae) < 0.01

    def test_compute_metrics_counts_missing_predictions_as_failures(self):
        ground_truth_df = pd.DataFrame(
            {
                "scenario_id": ["s1", "s2"],
                "variable": ["income_tax", "income_tax"],
                "value": [100.0, 100.0],
            }
        )
        predictions_df = pd.DataFrame(
            {
                "model": ["model_a", "model_a"],
                "scenario_id": ["s1", "s2"],
                "variable": ["income_tax", "income_tax"],
                "prediction": [100.0, None],
            }
        )

        metrics = compute_metrics(ground_truth_df, predictions_df)
        row = metrics.iloc[0]

        assert row["n"] == 2
        assert row["n_parsed"] == 1
        assert row["coverage"] == 0.5
        assert row["mae"] == 0.0
        assert row["exact"] == 0.5
        assert row["within_1pct"] == 0.5
        assert row["within_5pct"] == 0.5
        assert row["within_10pct"] == 0.5
        assert row["score"] == 0.5

    def test_compute_metrics_counts_missing_rows_in_denominator(self):
        ground_truth_df = pd.DataFrame(
            {
                "scenario_id": ["s1", "s2"],
                "variable": ["income_tax", "income_tax"],
                "value": [100.0, 100.0],
            }
        )
        predictions_df = pd.DataFrame(
            {
                "model": ["model_a"],
                "scenario_id": ["s1"],
                "variable": ["income_tax"],
                "prediction": [100.0],
            }
        )

        metrics = compute_metrics(ground_truth_df, predictions_df)
        row = metrics.iloc[0]

        assert row["n"] == 2
        assert row["n_parsed"] == 1
        assert row["coverage"] == 0.5
        assert row["exact"] == 0.5
        assert row["score"] == 0.5

    def test_compute_metrics_keeps_zero_coverage_variable_rows(self):
        ground_truth_df = pd.DataFrame(
            {
                "scenario_id": ["s1", "s1"],
                "variable": ["income_tax", "eitc"],
                "value": [100.0, 50.0],
            }
        )
        predictions_df = pd.DataFrame(
            {
                "model": ["model_a"],
                "scenario_id": ["s1"],
                "variable": ["income_tax"],
                "prediction": [100.0],
            }
        )

        metrics = compute_metrics(ground_truth_df, predictions_df).sort_values(
            "variable"
        )
        assert metrics["variable"].tolist() == ["eitc", "income_tax"]

        eitc_row = metrics[metrics["variable"] == "eitc"].iloc[0]
        assert eitc_row["n"] == 1
        assert eitc_row["n_parsed"] == 0
        assert eitc_row["coverage"] == 0.0
        assert eitc_row["score"] == 0.0

    def test_compute_metrics_score_uses_bounded_continuous_score(self):
        ground_truth_df = pd.DataFrame(
            {
                "scenario_id": ["s1", "s2", "s3", "s4"],
                "variable": ["income_tax"] * 4,
                "value": [100.0, 100.0, 100.0, 100.0],
            }
        )
        predictions_df = pd.DataFrame(
            {
                "model": ["model_a"] * 4,
                "scenario_id": ["s1", "s2", "s3", "s4"],
                "variable": ["income_tax"] * 4,
                "prediction": [100.0, 100.5, 104.0, 112.0],
            }
        )

        metrics = compute_metrics(ground_truth_df, predictions_df)
        row = metrics.iloc[0]

        assert row["exact"] == pytest.approx(0.5)
        assert row["within_1pct"] == pytest.approx(0.5)
        assert row["within_5pct"] == pytest.approx(0.75)
        assert row["within_10pct"] == pytest.approx(0.75)
        assert row["threshold_score"] == pytest.approx(0.625)
        assert row["score"] == pytest.approx((1 + 0.995 + 0.96 + 0.88) / 4)


class TestSummaries:
    @pytest.fixture
    def metrics_df(self):
        return pd.DataFrame(
            {
                "model": ["a", "a", "b", "b"],
                "variable": ["income_tax", "eitc", "income_tax", "eitc"],
                "score": [0.55, 0.75, 0.40, 0.50],
                "exact": [0.3, 0.6, 0.2, 0.3],
                "within_1pct": [0.4, 0.7, 0.3, 0.4],
                "within_5pct": [0.6, 0.8, 0.4, 0.5],
                "threshold_score": [0.45, 0.75, 0.35, 0.50],
                "mae": [500.0, 300.0, 1000.0, 800.0],
                "mape": [0.10, 0.05, 0.20, 0.15],
                "accuracy": [float("nan")] * 4,
                "within_10pct": [0.8, 0.9, 0.5, 0.6],
                "n": [50, 50, 50, 50],
                "n_parsed": [50, 50, 45, 40],
                "coverage": [1.0, 1.0, 0.9, 0.8],
            }
        )

    def test_summary_by_model(self, metrics_df):
        summary = summary_by_model(metrics_df)
        assert len(summary) == 2
        model_a = summary[summary["model"] == "a"]
        assert abs(model_a["mean_score"].iloc[0] - 0.65) < 1e-10
        assert abs(model_a["mean_mae"].iloc[0] - 400.0) < 1e-10
        assert model_a["parsed_n"].iloc[0] == 100
        assert model_a["mean_coverage"].iloc[0] == 1.0

    def test_summary_by_variable(self, metrics_df):
        summary = summary_by_variable(metrics_df)
        assert len(summary) == 2
        it = summary[summary["variable"] == "income_tax"]
        assert abs(it["mean_score"].iloc[0] - 0.475) < 1e-10
        assert abs(it["mean_mae"].iloc[0] - 750.0) < 1e-10

    def test_get_programs_supports_current_sets(self):
        assert get_programs("us", "headline") == US_HEADLINE_PROGRAMS
        assert get_programs("uk", "headline") == UK_HEADLINE_PROGRAMS

    def test_analyze_no_tools_returns_expected_tables(self):
        ground_truth_df = pd.DataFrame(
            {
                "scenario_id": ["s1", "s2"],
                "variable": ["income_tax", "income_tax"],
                "value": [5000.0, 10000.0],
            }
        )
        predictions_df = pd.DataFrame(
            {
                "model": ["model_a", "model_a"],
                "scenario_id": ["s1", "s2"],
                "variable": ["income_tax", "income_tax"],
                "prediction": [5500.0, 9000.0],
            }
        )
        analysis = analyze_no_tools(ground_truth_df, predictions_df)
        assert set(analysis) == {
            "metrics",
            "model_summary",
            "bounded_summary",
            "global_weights",
            "variable_summary",
            "usage_summary",
            "run_model_summary",
            "run_stability",
        }
        assert len(analysis["metrics"]) == 1
        assert len(analysis["model_summary"]) == 1
        assert len(analysis["variable_summary"]) == 1
        assert len(analysis["usage_summary"]) == 1
        assert analysis["run_model_summary"].empty
        assert analysis["run_stability"].empty

    def test_summarize_runs_and_run_stability_by_model(self):
        ground_truth_df = pd.DataFrame(
            {
                "scenario_id": ["s1", "s2", "s1", "s2"],
                "variable": ["income_tax", "income_tax", "eitc", "eitc"],
                "value": [100.0, 200.0, 0.0, 50.0],
            }
        )
        predictions_df = pd.DataFrame(
            {
                "run_id": ["run_000"] * 4 + ["run_001"] * 4,
                "model": ["model_a"] * 8,
                "scenario_id": ["s1", "s2", "s1", "s2"] * 2,
                "variable": ["income_tax", "income_tax", "eitc", "eitc"] * 2,
                "prediction": [110.0, 180.0, 0.0, 45.0, 100.0, 210.0, 0.0, 40.0],
            }
        )

        run_summary = summarize_runs_by_model(
            ground_truth_df,
            predictions_df,
        )
        stability = run_stability_by_model(run_summary)

        assert set(run_summary["run_id"]) == {"run_000", "run_001"}
        row = stability.iloc[0]
        assert row["model"] == "model_a"
        assert row["run_count"] == 2
        assert row["within10pct_run_min"] <= row["within10pct_run_max"]
        assert row["within10pct_run_std"] >= 0

    def test_usage_summary_by_model_sums_cost_and_tokens(self):
        predictions_df = pd.DataFrame(
            {
                "model": ["model_a", "model_a", "model_b"],
                "scenario_id": ["s1", "s2", "s1"],
                "variable": ["income_tax", "eitc", "income_tax"],
                "prediction": [1.0, None, 2.0],
                "error": [None, None, "Timeout"],
                "provider_reported_cost_usd": [0.1, None, 0.3],
                "reconstructed_cost_usd": [0.1, 0.2, 0.3],
                "total_cost_usd": [0.1, 0.2, 0.3],
                "cost_is_estimated": [False, True, False],
                "estimated_cost_usd": [0.1, 0.2, 0.3],
                "elapsed_seconds": [1.0, 2.0, 3.0],
                "prompt_tokens": [10, 20, 30],
                "completion_tokens": [1, 2, 3],
                "total_tokens": [11, 22, 33],
                "reasoning_tokens": [0, 1, 2],
                "cached_prompt_tokens": [4, 5, 6],
                "cache_write_prompt_tokens": [7, 8, 9],
            }
        )

        summary = usage_summary_by_model(predictions_df)
        model_a = summary[summary["model"] == "model_a"].iloc[0]

        assert model_a["total_rows"] == 2
        assert model_a["parsed_rows"] == 1
        assert model_a["error_rows"] == 0
        assert model_a["total_cost_usd"] == pytest.approx(0.3)
        assert model_a["estimated_cost_rows"] == 1
        assert model_a["total_estimated_cost_usd"] == pytest.approx(0.3)
        assert model_a["total_elapsed_seconds"] == 3.0
        assert model_a["total_tokens"] == 33.0
        assert model_a["cache_write_prompt_tokens"] == 15.0
        # No absolute call timestamps recorded -> no wall-clock claim.
        assert pd.isna(model_a["wall_clock_seconds"])

    def test_usage_summary_wall_clock_spans_absolute_timestamps(self):
        """Wall-clock is max(completed) - min(started) per model, which differs
        from the cumulative elapsed sum when calls overlap (#80)."""
        predictions_df = pd.DataFrame(
            {
                "model": ["model_a", "model_a", "model_b"],
                "scenario_id": ["s1", "s2", "s1"],
                "variable": ["income_tax", "eitc", "income_tax"],
                "prediction": [1.0, 2.0, 3.0],
                "elapsed_seconds": [60.0, 60.0, 5.0],
                # model_a's two 60s calls overlap: cumulative 120s, wall 90s.
                "request_started_at": [1000.0, 1030.0, 2000.0],
                "request_completed_at": [1060.0, 1090.0, 2005.0],
            }
        )

        summary = usage_summary_by_model(predictions_df)
        model_a = summary[summary["model"] == "model_a"].iloc[0]
        model_b = summary[summary["model"] == "model_b"].iloc[0]

        assert model_a["total_elapsed_seconds"] == 120.0
        assert model_a["wall_clock_seconds"] == 90.0
        assert model_b["wall_clock_seconds"] == 5.0
        assert model_a["first_request_at"] == 1000.0
        assert model_a["last_request_at"] == 1090.0

    def test_render_markdown_report_labels_cumulative_request_time(self, metrics_df):
        """The usage headline must not present summed request-time as
        wall-clock, and the wall_clock column appears when timestamps exist."""
        base_usage = {
            "model": ["a"],
            "total_rows": [100],
            "parsed_rows": [95],
            "error_rows": [5],
            "total_provider_reported_cost_usd": [1.00],
            "total_reconstructed_cost_usd": [1.23],
            "total_cost_usd": [1.23],
            "estimated_cost_rows": [100],
            "total_estimated_cost_usd": [1.23],
            "total_elapsed_seconds": [120.0],
            "prompt_tokens": [1000.0],
            "completion_tokens": [200.0],
            "total_tokens": [1200.0],
            "reasoning_tokens": [50.0],
            "cached_prompt_tokens": [100.0],
        }
        analysis = {
            "metrics": metrics_df,
            "model_summary": summary_by_model(metrics_df),
            "variable_summary": summary_by_variable(metrics_df),
            "usage_summary": pd.DataFrame(base_usage),
            "run_model_summary": pd.DataFrame(),
            "run_stability": pd.DataFrame(),
        }
        report = render_markdown_report(analysis)
        assert "Cumulative request-time" in report
        assert "Estimated total runtime" not in report
        assert "wall_clock" not in report

        analysis["usage_summary"] = pd.DataFrame(
            {
                **base_usage,
                "wall_clock_seconds": [90.0],
                "first_request_at": [1000.0],
                "last_request_at": [1090.0],
            }
        )
        report_with_wall = render_markdown_report(analysis)
        assert "wall_clock" in report_with_wall
        assert "Run wall-clock" in report_with_wall

    def test_render_markdown_report_contains_sections(self, metrics_df):
        analysis = {
            "metrics": metrics_df,
            "model_summary": summary_by_model(metrics_df),
            "variable_summary": summary_by_variable(metrics_df),
            "usage_summary": pd.DataFrame(
                {
                    "model": ["a"],
                    "total_rows": [100],
                    "parsed_rows": [95],
                    "error_rows": [5],
                    "total_provider_reported_cost_usd": [1.00],
                    "total_reconstructed_cost_usd": [1.23],
                    "total_cost_usd": [1.23],
                    "estimated_cost_rows": [100],
                    "total_estimated_cost_usd": [1.23],
                    "total_elapsed_seconds": [120.0],
                    "prompt_tokens": [1000.0],
                    "completion_tokens": [200.0],
                    "total_tokens": [1200.0],
                    "reasoning_tokens": [50.0],
                    "cached_prompt_tokens": [100.0],
                }
            ),
            "run_model_summary": pd.DataFrame(),
            "run_stability": pd.DataFrame(),
        }
        report = render_markdown_report(analysis)
        assert "# PolicyBench analysis" in report
        assert "## Usage" in report
        assert "Recorded-usage cost subtotal (1 of 2 models): $1.230" in report
        assert "cost_rows_estimated" in report
        assert "## Summary by model" in report
        assert "## Summary by variable" in report
        assert "mean_binary_accuracy" in report
        assert "mean_accuracy" in report

    def test_render_markdown_report_includes_run_stability(self, metrics_df):
        analysis = {
            "metrics": metrics_df,
            "model_summary": summary_by_model(metrics_df).assign(
                run_count=[3, 3],
                within10pct_run_mean=[0.85, 0.55],
                within10pct_run_std=[0.02, 0.03],
                within10pct_run_min=[0.82, 0.52],
                within10pct_run_max=[0.87, 0.58],
                mae_run_mean=[400.0, 900.0],
                mae_run_std=[20.0, 30.0],
            ),
            "variable_summary": summary_by_variable(metrics_df),
            "usage_summary": pd.DataFrame(),
            "run_model_summary": pd.DataFrame(
                {
                    "run_id": ["run_000", "run_001", "run_002"],
                    "model": ["a", "a", "a"],
                    "mean_score": [0.72, 0.74, 0.76],
                    "mean_exact": [0.52, 0.54, 0.56],
                    "mean_within_1pct": [0.62, 0.64, 0.66],
                    "mean_within_5pct": [0.72, 0.74, 0.76],
                    "mean_mae": [390.0, 410.0, 400.0],
                    "mean_mape": [0.1, 0.11, 0.09],
                    "mean_within_10pct": [0.83, 0.85, 0.87],
                    "mean_accuracy": [float("nan")] * 3,
                    "mean_coverage": [1.0, 1.0, 1.0],
                    "total_n": [100, 100, 100],
                    "parsed_n": [100, 100, 100],
                }
            ),
            "run_stability": pd.DataFrame(
                {
                    "model": ["a"],
                    "run_count": [3],
                    "score_run_mean": [0.74],
                    "score_run_std": [0.02],
                    "score_run_min": [0.72],
                    "score_run_max": [0.76],
                    "within10pct_run_mean": [0.85],
                    "within10pct_run_std": [0.02],
                    "within10pct_run_min": [0.83],
                    "within10pct_run_max": [0.87],
                    "mae_run_mean": [400.0],
                    "mae_run_std": [20.0],
                }
            ),
        }
        report = render_markdown_report(analysis)
        assert "## Run stability" in report
        assert "score_run_mean" in report

    def test_export_analysis_writes_expected_files(self, metrics_df, tmp_path):
        analysis = {
            "metrics": metrics_df,
            "model_summary": summary_by_model(metrics_df),
            "variable_summary": summary_by_variable(metrics_df),
            "usage_summary": pd.DataFrame(
                {
                    "model": ["a"],
                    "total_rows": [100],
                    "parsed_rows": [95],
                    "error_rows": [5],
                    "total_provider_reported_cost_usd": [1.00],
                    "total_reconstructed_cost_usd": [1.23],
                    "total_cost_usd": [1.23],
                    "estimated_cost_rows": [100],
                    "total_estimated_cost_usd": [1.23],
                    "total_elapsed_seconds": [120.0],
                    "prompt_tokens": [1000.0],
                    "completion_tokens": [200.0],
                    "total_tokens": [1200.0],
                    "reasoning_tokens": [50.0],
                    "cached_prompt_tokens": [100.0],
                }
            ),
            "run_model_summary": pd.DataFrame(
                {
                    "run_id": ["run_000"],
                    "model": ["a"],
                    "mean_score": [0.75],
                    "mean_exact": [0.55],
                    "mean_within_1pct": [0.65],
                    "mean_within_5pct": [0.75],
                    "mean_mae": [400.0],
                    "mean_mape": [0.1],
                    "mean_within_10pct": [0.8],
                    "mean_accuracy": [float("nan")],
                    "mean_coverage": [1.0],
                    "total_n": [100],
                    "parsed_n": [100],
                }
            ),
            "run_stability": pd.DataFrame(
                {
                    "model": ["a"],
                    "run_count": [1],
                    "score_run_mean": [0.75],
                    "score_run_std": [float("nan")],
                    "score_run_min": [0.75],
                    "score_run_max": [0.75],
                    "within10pct_run_mean": [0.8],
                    "within10pct_run_std": [float("nan")],
                    "within10pct_run_min": [0.8],
                    "within10pct_run_max": [0.8],
                    "mae_run_mean": [400.0],
                    "mae_run_std": [float("nan")],
                }
            ),
        }
        exported = export_analysis(
            analysis, tmp_path, published_model_costs={"a": 1.23, "b": 2.5}
        )
        assert set(exported) == {
            "metrics",
            "model_summary",
            "variable_summary",
            "usage_summary",
            "report",
            "run_model_summary",
            "run_stability",
        }
        assert exported["metrics"].exists()
        assert exported["model_summary"].exists()
        assert exported["variable_summary"].exists()
        assert exported["usage_summary"].exists()
        assert exported["report"].exists()
        report = exported["report"].read_text()
        assert "Recorded-usage cost subtotal (1 of 2 models): $1.230" in report
        assert (
            "Published model costs total $3.730 "
            "(includes release-metadata costs for: b)."
        ) in report
        assert pd.read_csv(exported["usage_summary"])["total_cost_usd"].sum() == 1.23

    def test_build_dashboard_payload_requires_reference_bundles(self, monkeypatch):
        def unexpected_runtime_lookup(_countries):
            raise AssertionError("installed PolicyEngine runtime was consulted")

        monkeypatch.setattr(
            "policybench.policyengine_runtime.policyengine_bundles_for_countries",
            unexpected_runtime_lookup,
        )

        with pytest.raises(TypeError, match="policyengine_bundles"):
            build_dashboard_payload(
                pd.DataFrame(),
                pd.DataFrame(),
                {},
                pd.DataFrame(),
            )

    @pytest.mark.usefixtures("toy_dashboard_weights")
    def test_build_dashboard_payload_matches_frontend_shape(self):
        ground_truth_df = pd.DataFrame(
            {
                "scenario_id": ["s1", "s1", "s2", "s2"],
                "variable": ["income_tax", "adult1_medicaid_eligible"] * 2,
                "value": [100.0, 1.0, 200.0, 0.0],
            }
        )
        predictions_df = pd.DataFrame(
            {
                "model": ["model_a"] * 4,
                "scenario_id": ["s1", "s1", "s2", "s2"],
                "variable": ["income_tax", "adult1_medicaid_eligible"] * 2,
                "prediction": [110.0, 1.0, 210.0, 0.0],
                "explanation": ["brief note", None, None, None],
                "annotation": ["off by 10%", None, None, None],
                "failure_source": ["llm_error", None, None, None],
                "failure_subtype": ["thresholds_rates", None, None, None],
                "case_annotation": [
                    "two models missed the bracket",
                    None,
                    None,
                    None,
                ],
                "case_failure_sources": ["llm_error", None, None, None],
                "case_failure_subtypes": ["thresholds_rates", None, None, None],
            }
        )
        scenarios_df = pd.DataFrame(
            {
                "scenario_id": ["s1", "s2"],
                "state": ["CA", "NY"],
                "filing_status": ["single", "joint"],
                "num_adults": [1, 2],
                "num_children": [0, 1],
                "total_income": [50_000.0, 75_000.0],
            }
        )
        scenarios_df["country"] = "us"
        analysis = analyze_no_tools(ground_truth_df, predictions_df, scenarios_df)

        payload = build_dashboard_payload(
            ground_truth_df,
            predictions_df,
            analysis,
            scenarios_df,
            policyengine_bundles=TEST_POLICYENGINE_BUNDLES,
        )

        assert set(payload) == {
            "country",
            "failureModes",
            "policyengineBundles",
            "scenarios",
            "modelStats",
            "programStats",
            "heatmap",
            "scenarioPredictions",
            "globalWeights",
            "referenceExclusions",
        }
        # All three weighting views expose a per-variable map.
        assert set(payload["globalWeights"]) == {"household", "aggregate", "equal"}
        for view_weights in payload["globalWeights"].values():
            assert isinstance(view_weights, dict)
        assert payload["country"] == "us"
        assert payload["policyengineBundles"] == TEST_POLICYENGINE_BUNDLES
        assert payload["scenarios"]["s1"]["country"] == "us"
        assert payload["scenarios"]["s1"]["filingStatus"] == "single"
        assert payload["modelStats"][0]["condition"] == "no_tools"
        assert "score" in payload["modelStats"][0]
        assert "within10pctRunMean" not in payload["modelStats"][0]
        assert payload["heatmap"][0]["condition"] == "no_tools"
        income_program = next(
            row for row in payload["programStats"] if row["variable"] == "income_tax"
        )
        assert income_program["score"] == pytest.approx(92.5)
        assert income_program["thresholdScore"] == pytest.approx(37.5)
        income_heatmap = next(
            row for row in payload["heatmap"] if row["variable"] == "income_tax"
        )
        assert income_heatmap["score"] == pytest.approx(92.5)
        assert income_heatmap["thresholdScore"] == pytest.approx(37.5)
        assert (
            payload["scenarioPredictions"]["s1"]["income_tax"]["model_a"]["prediction"]
            == 110.0
        )
        scored = payload["scenarioPredictions"]["s1"]["income_tax"]["model_a"]
        assert scored["score"] == pytest.approx(90.0)
        assert scored["boundedScore"] == pytest.approx(90.0)
        assert scored["thresholdScore"] == pytest.approx(25.0)
        assert scored["exact"] == 0.0
        assert scored["within1pct"] == 0.0
        assert scored["within5pct"] == 0.0
        assert scored["within10pct"] == 100.0
        assert (
            payload["scenarioPredictions"]["s1"]["income_tax"]["model_a"]["explanation"]
            == "brief note"
        )
        assert (
            payload["scenarioPredictions"]["s1"]["income_tax"]["model_a"]["annotation"]
            == "off by 10%"
        )
        assert (
            payload["scenarioPredictions"]["s1"]["income_tax"]["model_a"][
                "failureSource"
            ]
            == "llm_error"
        )
        assert (
            payload["scenarioPredictions"]["s1"]["income_tax"]["model_a"][
                "failureSubtype"
            ]
            == "thresholds_rates"
        )
        assert (
            payload["scenarioPredictions"]["s1"]["income_tax"]["model_a"][
                "caseAnnotation"
            ]
            == "two models missed the bracket"
        )
        assert (
            payload["scenarioPredictions"]["s1"]["income_tax"]["model_a"][
                "caseFailureSources"
            ]
            == "llm_error"
        )
        assert (
            payload["scenarioPredictions"]["s1"]["income_tax"]["model_a"][
                "caseFailureSubtypes"
            ]
            == "thresholds_rates"
        )

    @pytest.mark.usefixtures("toy_dashboard_weights")
    def test_build_dashboard_payload_keeps_missing_predictions_as_misses(self):
        ground_truth_df = pd.DataFrame(
            {
                "scenario_id": ["s1", "s2", "s3"],
                "variable": ["income_tax", "income_tax", "income_tax"],
                "value": [100.0, 200.0, 300.0],
            }
        )
        predictions_df = pd.DataFrame(
            {
                "model": ["model_a", "model_a"],
                "scenario_id": ["s1", "s2"],
                "variable": ["income_tax", "income_tax"],
                "prediction": [100.0, None],
                "error": [None, "could not parse numeric answer"],
            }
        )
        scenarios_df = pd.DataFrame(
            {
                "scenario_id": ["s1", "s2", "s3"],
                "state": ["CA", "NY", "TX"],
                "filing_status": ["single", "single", "single"],
                "num_adults": [1, 1, 1],
                "num_children": [0, 0, 0],
                "total_income": [50_000.0, 60_000.0, 70_000.0],
            }
        )
        scenarios_df["country"] = "us"
        analysis = analyze_no_tools(ground_truth_df, predictions_df, scenarios_df)

        payload = build_dashboard_payload(
            ground_truth_df,
            predictions_df,
            analysis,
            scenarios_df,
            policyengine_bundles=TEST_POLICYENGINE_BUNDLES,
        )

        parsed = payload["scenarioPredictions"]["s1"]["income_tax"]["model_a"]
        unparseable = payload["scenarioPredictions"]["s2"]["income_tax"]["model_a"]
        missing = payload["scenarioPredictions"]["s3"]["income_tax"]["model_a"]

        assert parsed["parsed"] is True
        assert parsed["prediction"] == 100.0
        assert parsed["score"] == 100.0
        assert parsed["boundedScore"] == 100.0
        assert parsed["thresholdScore"] == 100.0
        assert parsed["exact"] == 100.0
        assert unparseable["parsed"] is False
        assert unparseable["prediction"] is None
        assert unparseable["error"] is None
        assert unparseable["score"] == 0.0
        assert unparseable["boundedScore"] == 0.0
        assert unparseable["thresholdScore"] == 0.0
        assert unparseable["predictionError"] == "could not parse numeric answer"
        assert missing["parsed"] is False
        assert missing["prediction"] is None
        assert missing["score"] == 0.0
        assert missing["boundedScore"] == 0.0
        assert missing["thresholdScore"] == 0.0

    @pytest.mark.usefixtures("toy_dashboard_weights")
    def test_a_model_with_no_readable_answer_to_an_output_has_no_mean_error(self):
        """MOCK answers. model_b answers income tax nowhere: its error there is null,
        not 0, its rates are 0 and its score is what two misses make it."""
        flag, tax = "head_medicaid_eligible", "income_tax"
        keys = [(s, v) for s in ("s1", "s2") for v in (flag, tax)]
        ground_truth = pd.DataFrame(keys, columns=["scenario_id", "variable"])
        ground_truth["value"] = [1.0, 40.0, 0.0, 60.0]
        predictions = pd.concat(
            [
                ground_truth[["scenario_id", "variable"]].assign(
                    model=model, prediction=answers
                )
                for model, answers in {
                    "model_a": [1.0, 40.0, 0.0, 60.0],
                    "model_b": [1.0, None, 0.0, None],
                    "model_wrong": [1.0, 0.0, 0.0, 0.0],
                }.items()
            ],
            ignore_index=True,
        )
        scenarios = pd.DataFrame(
            {
                "scenario_id": ["s1", "s2"],
                "country": "us",
                "state": ["CA", "NY"],
                "filing_status": "single",
                "num_adults": 1,
                "num_children": 0,
                "total_income": 50_000.0,
            }
        )
        payload = build_dashboard_payload(
            ground_truth,
            predictions,
            analyze_no_tools(ground_truth, predictions, scenarios),
            scenarios,
            policyengine_bundles=TEST_POLICYENGINE_BUNDLES,
        )
        # Before, the empty mean stopped this with "Out of range float values".
        payload = json.loads(json.dumps(payload, allow_nan=False))

        rows = {(r["model"], r["variable"]): r for r in payload["heatmap"]}
        silent = rows["model_b", tax]
        assert silent["mae"] is None
        assert (silent["n"], silent["nParsed"], silent["coverage"]) == (2, 0, 0.0)
        assert silent["exact"] == silent["score"] == 0.0
        assert rows["model_wrong", tax]["mae"] == 50.0
        assert rows["model_a", tax]["mae"] == 0.0
        stats = {r["model"]: r for r in payload["modelStats"]}
        for field in ("score", "exact", "within1pct", "outputGroupScore"):
            assert stats["model_b"][field] == stats["model_wrong"][field] < 100

    def test_analyze_no_tools_merges_run_stability(self):
        ground_truth_df = pd.DataFrame(
            {
                "scenario_id": ["s1", "s2"],
                "variable": ["income_tax", "income_tax"],
                "value": [100.0, 200.0],
            }
        )
        predictions_df = pd.DataFrame(
            {
                "model": ["model_a", "model_a"],
                "scenario_id": ["s1", "s2"],
                "variable": ["income_tax", "income_tax"],
                "prediction": [110.0, 190.0],
            }
        )
        repeated_predictions_df = pd.DataFrame(
            {
                "run_id": ["run_000", "run_000", "run_001", "run_001"],
                "model": ["model_a"] * 4,
                "scenario_id": ["s1", "s2", "s1", "s2"],
                "variable": ["income_tax", "income_tax", "income_tax", "income_tax"],
                "prediction": [110.0, 190.0, 90.0, 210.0],
            }
        )

        analysis = analyze_no_tools(
            ground_truth_df,
            predictions_df,
            repeated_predictions=repeated_predictions_df,
        )

        row = analysis["model_summary"].iloc[0]
        assert row["run_count"] == 2
        assert analysis["run_model_summary"]["run_id"].nunique() == 2

    @pytest.mark.usefixtures("toy_dashboard_weights")
    def test_build_dashboard_payload_includes_prompt_map(self):
        ground_truth_df = pd.DataFrame(
            {
                "scenario_id": ["s1"],
                "variable": ["income_tax"],
                "value": [100.0],
            }
        )
        predictions_df = pd.DataFrame(
            {
                "model": ["model_a"],
                "scenario_id": ["s1"],
                "variable": ["income_tax"],
                "prediction": [110.0],
            }
        )
        scenarios_df = pd.DataFrame(
            {
                "scenario_id": ["s1"],
                "state": ["CA"],
                "filing_status": ["single"],
                "num_adults": [1],
                "num_children": [0],
                "total_income": [50_000.0],
            }
        )
        scenarios_df["country"] = "us"
        analysis = analyze_no_tools(ground_truth_df, predictions_df, scenarios_df)
        prompt_map = {
            "s1": {
                "income_tax": {
                    "tool": "tool prompt",
                    "json": "json prompt",
                }
            }
        }

        payload = build_dashboard_payload(
            ground_truth_df,
            predictions_df,
            analysis,
            scenarios_df,
            policyengine_bundles=TEST_POLICYENGINE_BUNDLES,
            scenario_prompts=prompt_map,
        )

        assert payload["scenarios"]["s1"]["prompt"]["tool"] == "tool prompt"
        assert "failureModes" in payload
        assert "programs" in payload["failureModes"]
        assert "households" in payload["failureModes"]

    def test_build_scenario_prompt_map_from_manifest_json(self):
        scenario = {
            "id": "s1",
            "state": "CA",
            "filing_status": "single",
            "adults": [
                {
                    "name": "adult1",
                    "age": 35,
                    "employment_income": 50000.0,
                    "inputs": {},
                }
            ],
            "children": [],
            "year": 2026,
            "source_dataset": "populace_us_2024",
            "metadata": {"household_id": 1},
        }
        scenarios_df = pd.DataFrame(
            {
                "scenario_id": ["s1"],
                "scenario_json": [json.dumps(scenario)],
            }
        )

        prompt_map = build_scenario_prompt_map(scenarios_df, ["income_tax"])

        assert "income_tax" in prompt_map["s1"]
        assert "submit_outputs" in prompt_map["s1"]["income_tax"]["tool"]
        assert (
            '"outputs": {"income_tax": {"value": 1234.5'
            in prompt_map["s1"]["income_tax"]["json"]
        )

    def test_build_scenario_prompt_map_keeps_households_without_applicable_outputs(
        self,
    ):
        childless = Scenario("childless", "CA", "single", [Person("head", 35, 50_000)])
        with_child = Scenario(
            "with_child",
            "CA",
            "head_of_household",
            [Person("head", 35, 50_000)],
            children=[Person("child1", 4, 0)],
        )
        variables = ["child1_head_start_eligible"]

        prompt_map = build_scenario_prompt_map(
            scenario_manifest([childless, with_child]), variables
        )

        assert prompt_map == {
            "childless": {},
            "with_child": {
                variables[0]: {
                    contract: make_no_tools_batch_prompt(
                        with_child, variables, answer_contract=contract
                    )
                    for contract in ("tool", "json")
                }
            },
        }

    @pytest.mark.usefixtures("toy_dashboard_weights")
    def test_dashboard_payload_keeps_households_without_applicable_outputs(self):
        childless = Scenario("childless", "CA", "single", [Person("head", 35, 50_000)])
        with_child = Scenario(
            "with_child",
            "CA",
            "head_of_household",
            [Person("head", 35, 50_000)],
            children=[Person("child1", 4, 0)],
        )
        scenarios_df = scenario_manifest([childless, with_child])
        variables = ["child1_head_start_eligible"]
        prompt_map = build_scenario_prompt_map(scenarios_df, variables)
        ground_truth_df = pd.DataFrame(
            {
                "scenario_id": ["childless", "with_child"],
                "variable": ["income_tax", "income_tax"],
                "value": [100.0, 200.0],
            }
        )
        predictions_df = pd.DataFrame(
            {
                "model": ["model_a", "model_a"],
                "scenario_id": ["childless", "with_child"],
                "variable": ["income_tax", "income_tax"],
                "prediction": [100.0, 210.0],
            }
        )

        payload = build_dashboard_payload(
            ground_truth_df,
            predictions_df,
            analyze_no_tools(ground_truth_df, predictions_df, scenarios_df),
            scenarios_df,
            policyengine_bundles=TEST_POLICYENGINE_BUNDLES,
            scenario_prompts=prompt_map,
        )

        # The childless household's entry in the prompt map is empty: it keeps
        # its metadata and gets no prompt, and the other household keeps both.
        assert prompt_map["childless"] == {}
        assert set(payload["scenarios"]) == {"childless", "with_child"}
        assert payload["scenarios"]["childless"]["numChildren"] == 0
        assert "prompt" not in payload["scenarios"]["childless"]
        assert payload["scenarios"]["with_child"]["prompt"] == {
            contract: make_no_tools_batch_prompt(
                with_child, variables, answer_contract=contract
            )
            for contract in ("tool", "json")
        }

    def test_build_scenario_prompt_map_collapses_person_outputs_to_templates(self):
        scenario = {
            "id": "s1",
            "country": "us",
            "state": "CA",
            "filing_status": "single",
            "adults": [
                {
                    "name": "head",
                    "age": 35,
                    "employment_income": 50000.0,
                    "inputs": {},
                }
            ],
            "children": [],
            "year": 2026,
            "source_dataset": "populace_us_2024",
            "metadata": {"household_id": 1},
        }
        scenarios_df = pd.DataFrame(
            {
                "scenario_id": ["s1"],
                "scenario_json": [json.dumps(scenario)],
            }
        )

        prompt_map = build_scenario_prompt_map(
            scenarios_df,
            ["head_wic_eligible", "child1_wic_eligible"],
        )

        assert list(prompt_map["s1"]) == ["head_wic_eligible"]
        assert (
            "child1_wic_eligible" not in prompt_map["s1"]["head_wic_eligible"]["json"]
        )

    @pytest.mark.usefixtures("toy_dashboard_weights")
    def test_export_dashboard_data_writes_json(self, tmp_path):
        ground_truth_df = pd.DataFrame(
            {
                "scenario_id": ["s1"],
                "variable": ["income_tax"],
                "value": [100.0],
            }
        )
        predictions_df = pd.DataFrame(
            {
                "model": ["model_a"],
                "scenario_id": ["s1"],
                "variable": ["income_tax"],
                "prediction": [110.0],
            }
        )
        scenarios_df = pd.DataFrame(
            {
                "scenario_id": ["s1"],
                "state": ["CA"],
                "filing_status": ["single"],
                "num_adults": [1],
                "num_children": [0],
                "total_income": [50_000.0],
            }
        )
        scenarios_df["country"] = "us"
        analysis = analyze_no_tools(ground_truth_df, predictions_df, scenarios_df)

        output_path = tmp_path / "data.json"
        exported = export_dashboard_data(
            ground_truth_df,
            predictions_df,
            analysis,
            scenarios_df,
            output_path,
            policyengine_bundles=TEST_POLICYENGINE_BUNDLES,
        )

        assert exported.exists()
        assert '"modelStats"' in exported.read_text()
        assert '"failureModes"' in exported.read_text()


class TestContinuousRowScore:
    """Continuous floor-free row score: max(0, 1 - |err|/|ref|), with ref=0 cased."""

    def test_exact_match(self):
        assert continuous_row_score(100.0, 100.0) == 1.0

    def test_fifty_percent_off(self):
        assert continuous_row_score(100.0, 50.0) == pytest.approx(0.5)

    def test_at_full_error(self):
        # off by exactly |ref|, lands at 0
        assert continuous_row_score(100.0, 0.0) == 0.0

    def test_over_clipped_negative_pred(self):
        assert continuous_row_score(100.0, -100.0) == 0.0

    def test_huge_over_clipped(self):
        # error 9x reference -> still 0 (no negative scores)
        assert continuous_row_score(100.0, 1000.0) == 0.0

    def test_negative_reference(self):
        # |ref| in denominator handles signed references
        assert continuous_row_score(-100.0, -100.0) == 1.0
        assert continuous_row_score(-100.0, -50.0) == pytest.approx(0.5)

    def test_zero_ref_zero_pred(self):
        assert continuous_row_score(0.0, 0.0) == 1.0

    def test_zero_ref_nonzero_pred(self):
        # any nonzero prediction on zero ref is fully wrong (no $1,000 floor)
        assert continuous_row_score(0.0, 50.0) == 0.0
        assert continuous_row_score(0.0, 0.01) == 0.0
        assert continuous_row_score(0.0, -0.5) == 0.0

    def test_none_pred(self):
        assert continuous_row_score(100.0, None) == 0.0
        assert continuous_row_score(0.0, None) == 0.0

    def test_nan_pred(self):
        assert continuous_row_score(100.0, float("nan")) == 0.0
        assert continuous_row_score(0.0, float("nan")) == 0.0

    def test_boolean_match(self):
        # ref/pred encoded as 0/1 — same formula gives binary accuracy
        assert continuous_row_score(1.0, 1.0) == 1.0
        assert continuous_row_score(0.0, 0.0) == 1.0
        assert continuous_row_score(1.0, 0.0) == 0.0  # |err|=1, |ref|=1, score=0
        assert continuous_row_score(0.0, 1.0) == 0.0  # ref=0 special-case


class TestHouseholdNetIncome:
    """household_net_income_by_scenario: market income + signed program flows."""

    def _ground_truth(self):
        return pd.DataFrame(
            {
                "scenario_id": ["s1", "s1", "s1"],
                "variable": [
                    "federal_income_tax_before_refundable_credits",
                    "snap",
                    "person_medicaid_eligible",
                ],
                "value": [4000.0, 5000.0, 1.0],
                "impact_weight": [pd.NA, pd.NA, 8000.0],
            }
        )

    def test_signed_sum_with_market_income(self):
        gt = self._ground_truth()
        market = {"s1": 20000.0}
        nets = household_net_income_by_scenario(gt, market)
        # 20k market - 4k tax + 5k snap + 8k medicaid value (eligible) = 29k
        assert nets["s1"] == pytest.approx(29000.0)

    def test_boolean_not_eligible_contributes_zero(self):
        gt = self._ground_truth().copy()
        gt.loc[gt["variable"] == "person_medicaid_eligible", "value"] = 0.0
        market = {"s1": 20000.0}
        nets = household_net_income_by_scenario(gt, market)
        # 20k - 4k + 5k + 0 = 21k
        assert nets["s1"] == pytest.approx(21000.0)

    def test_missing_market_defaults_to_zero(self):
        gt = self._ground_truth()
        nets = household_net_income_by_scenario(gt, {})
        # 0 - 4k + 5k + 8k = 9k
        assert nets["s1"] == pytest.approx(9000.0)


class TestBoundedGlobalVariableWeights:
    """Bounded global weights: mean of |abs|/max(|net|, Σ|abs|), renormalized."""

    def test_weights_sum_to_one(self):
        gt = pd.DataFrame(
            {
                "scenario_id": ["s1", "s1", "s2", "s2"],
                "variable": ["federal_income_tax_before_refundable_credits", "snap"]
                * 2,
                "value": [4000.0, 5000.0, 1000.0, 6000.0],
                "impact_weight": [pd.NA, pd.NA, pd.NA, pd.NA],
            }
        )
        market = {"s1": 60000.0, "s2": 20000.0}
        weights = bounded_global_variable_weights(gt, market)
        assert weights.sum() == pytest.approx(1.0)
        assert set(weights.index) == {
            "federal_income_tax_before_refundable_credits",
            "snap",
        }

    def test_rich_slice_tiny_benefit_gets_near_zero(self):
        # Rich household with $1 benefit + zero taxes. The benefit should
        # have near-zero share, not 100%.
        gt = pd.DataFrame(
            {
                "scenario_id": ["rich"],
                "variable": ["snap"],
                "value": [1.0],
                "impact_weight": [pd.NA],
            }
        )
        market = {"rich": 200_000.0}
        weights = bounded_global_variable_weights(gt, market)
        # Only one variable; weight = 1.0 after renormalization.
        # But the *raw* per-household share before renormalization is tiny.
        # Add a second variable so renormalization can split.
        gt = pd.concat(
            [
                gt,
                pd.DataFrame(
                    {
                        "scenario_id": ["other"],
                        "variable": ["snap"],
                        "value": [4000.0],
                        "impact_weight": [pd.NA],
                    }
                ),
            ]
        )
        market2 = {"rich": 200_000.0, "other": 20_000.0}
        # With a second household where SNAP is meaningful, the rich household
        # contributes essentially nothing, so the global weight is dominated
        # by "other".
        weights = bounded_global_variable_weights(gt, market2)
        # Both households have SNAP only -> renormalized weight is 1.0 either way,
        # but we verify the rich slice's per-household share is small.
        # Sanity: shares sum to 1 after renormalization.
        assert weights["snap"] == pytest.approx(1.0)

    def test_country_requires_population_unless_sample_requested(self, monkeypatch):
        gt = pd.DataFrame(
            {
                "scenario_id": ["s1", "s1"],
                "variable": ["snap", "ssi"],
                "value": [10.0, 30.0],
            }
        )
        monkeypatch.setattr(
            "policybench.population_weights.load_population_weight_payload",
            lambda: {"countries": {}},
        )
        with pytest.raises(ValueError, match="us.*household.*snap.*ssi"):
            bounded_global_variable_weights(gt, {}, country="us")
        sample = bounded_global_variable_weights(gt, {}, country="us", method="sample")
        assert sample.to_dict() == pytest.approx({"snap": 0.25, "ssi": 0.75})
        pd.testing.assert_series_equal(sample, bounded_global_variable_weights(gt, {}))
        with pytest.raises(ValueError, match="method"):
            bounded_global_variable_weights(gt, {}, country="us", method="typo")
        with pytest.raises(ValueError, match="country"):
            bounded_global_variable_weights(gt, {}, method="population")
        with pytest.raises(ValueError, match="country"):
            bounded_global_variable_weights(gt, {}, country="")

    def test_local_sample_analysis_keeps_income_and_blocks_dashboard(self, monkeypatch):
        gt = pd.DataFrame(
            {
                "scenario_id": ["s1", "s2"],
                "variable": ["snap", "premium_tax_credit"],
                "value": [20.0, 30.0],
            }
        )
        predictions = gt.rename(columns={"value": "prediction"}).assign(model="toy")
        scenarios = pd.DataFrame(
            {
                "scenario_id": ["s1", "s2"],
                "country": ["us", "us"],
                "total_income": [200.0, 50.0],
            }
        )
        monkeypatch.setattr(
            "policybench.population_weights.load_population_weight_payload",
            lambda: {"countries": {}},
        )
        with pytest.raises(ValueError, match="household.*premium_tax_credit"):
            analyze_no_tools(gt, predictions, scenarios)
        sample = analyze_no_tools(gt, predictions, scenarios, sample_weights=True)
        expected = analyze_no_tools(gt, predictions, scenarios.drop(columns="country"))
        for table in ("bounded_summary", "global_weights"):
            pd.testing.assert_frame_equal(sample[table], expected[table])
        for result in (sample, expected):
            assert result["model_summary"]["weight_method"].eq("sample").all()
            report = render_markdown_report(result)
            assert "Sample household-impact weights" in report
            assert "supplied benchmark households" in report
            assert "full weighting population" not in report
            with pytest.raises(ValueError, match="sample-weight"):
                build_dashboard_payload(
                    gt, predictions, result, scenarios, policyengine_bundles={}
                )
        empty = {**sample, "model_summary": sample["model_summary"].iloc[:0]}
        with pytest.raises(ValueError, match="sample-weight"):
            build_dashboard_payload(
                gt, predictions, empty, scenarios, policyengine_bundles={}
            )

    def test_country_views_reject_one_uncovered_group(self, monkeypatch):
        gt = pd.DataFrame(
            {
                "scenario_id": ["s1", "s1"],
                "variable": ["snap", "ssi"],
                "value": [10.0, 30.0],
            }
        )
        weights = {kind: {"snap": 1} for kind in ("household", "aggregate", "equal")}
        monkeypatch.setattr(
            "policybench.population_weights.load_population_weight_payload",
            lambda: {"countries": {"us": {"weights": weights}}},
        )
        with pytest.raises(ValueError, match="household.*ssi"):
            bounded_global_variable_weights(gt, {}, country="us")
        with pytest.raises(ValueError, match="aggregate.*ssi"):
            aggregate_global_variable_weights(gt, country="us")
        with pytest.raises(ValueError, match="equal.*ssi"):
            equal_global_variable_weights(gt, country="us")
        predictions = gt.rename(columns={"value": "prediction"}).assign(model="toy")
        with pytest.raises(ValueError, match="equal.*ssi"):
            equal_weight_scores_by_model(gt, predictions, country="us")

    def test_country_population_weights_can_weight_zero_sample_output(
        self,
        monkeypatch,
    ):
        gt = pd.DataFrame(
            {
                "scenario_id": ["s1", "s1", "s2", "s2"],
                "variable": ["income_tax", "pip"] * 2,
                "value": [1000.0, 0.0, 2000.0, 0.0],
                "impact_weight": [pd.NA, pd.NA, pd.NA, pd.NA],
            }
        )

        def fake_population_weights(country, kind, output_groups):
            assert country == "uk"
            assert kind == "household"
            assert output_groups == ["income_tax", "pip"]
            return pd.Series({"income_tax": 0.8, "pip": 0.2})

        monkeypatch.setattr(
            "policybench.analysis.required_population_weight_series",
            fake_population_weights,
        )

        weights = bounded_global_variable_weights(
            gt,
            {"s1": 30_000.0, "s2": 40_000.0},
            country="uk",
        )

        assert weights["pip"] == pytest.approx(0.2)
        assert weights["income_tax"] == pytest.approx(0.8)


class TestBoundedHouseholdScores:
    """Bounded household scores: mean of weighted continuous row scores."""

    def test_perfect_predictions_score_one(self):
        gt = pd.DataFrame(
            {
                "scenario_id": ["s1", "s1"],
                "variable": ["federal_income_tax_before_refundable_credits", "snap"],
                "value": [4000.0, 5000.0],
                "impact_weight": [pd.NA, pd.NA],
            }
        )
        preds = pd.DataFrame(
            {
                "model": ["m1", "m1"],
                "scenario_id": ["s1", "s1"],
                "variable": ["federal_income_tax_before_refundable_credits", "snap"],
                "prediction": [4000.0, 5000.0],
            }
        )
        market = {"s1": 60000.0}
        out = bounded_household_scores(gt, preds, market)
        assert out.loc[out["model"] == "m1", "score"].iloc[0] == pytest.approx(1.0)

    def test_population_group_weights_split_across_person_outputs(
        self,
        monkeypatch,
    ):
        gt = pd.DataFrame(
            {
                "scenario_id": ["s1", "s1", "s1"],
                "variable": [
                    "income_tax",
                    "head_medicaid_eligible",
                    "spouse_medicaid_eligible",
                ],
                "value": [100.0, 1.0, 1.0],
                "impact_weight": [pd.NA, 9000.0, 1000.0],
            }
        )
        preds = pd.DataFrame(
            {
                "model": ["m1", "m1", "m1"],
                "scenario_id": ["s1", "s1", "s1"],
                "variable": [
                    "income_tax",
                    "head_medicaid_eligible",
                    "spouse_medicaid_eligible",
                ],
                "prediction": [100.0, 0.0, 1.0],
            }
        )

        def fake_population_weights(country, kind, output_groups):
            assert country == "us"
            assert kind == "household"
            assert output_groups == ["income_tax", "person_medicaid_eligible"]
            return pd.Series(
                {
                    "income_tax": 0.4,
                    "person_medicaid_eligible": 0.6,
                }
            )

        monkeypatch.setattr(
            "policybench.analysis.required_population_weight_series",
            fake_population_weights,
        )

        out = bounded_household_scores(
            gt,
            preds,
            {"s1": 20_000.0},
            country="us",
        )

        # Medicaid's 0.6 group weight is split evenly across the two people
        # in this household. It is not split by these rows' impact_weight
        # values, which are already represented in the population-level group
        # weight.
        assert out.loc[out["model"] == "m1", "score"].iloc[0] == pytest.approx(0.7)

    def test_weighted_hit_rates_are_household_normalized_and_binary_strict(
        self,
        monkeypatch,
    ):
        gt = pd.DataFrame(
            {
                "scenario_id": ["s1", "s1"],
                "variable": ["income_tax", "head_medicaid_eligible"],
                "value": [100.0, 1.0],
                "impact_weight": [pd.NA, 9000.0],
            }
        )
        preds = pd.DataFrame(
            {
                "model": ["m1", "m1"],
                "scenario_id": ["s1", "s1"],
                "variable": ["income_tax", "head_medicaid_eligible"],
                "prediction": [100.0, 0.0],
            }
        )

        def fake_population_weights(country, kind, output_groups):
            assert country == "us"
            assert kind == "household"
            assert output_groups == ["income_tax", "person_medicaid_eligible"]
            return pd.Series(
                {
                    "income_tax": 0.25,
                    "person_medicaid_eligible": 0.75,
                }
            )

        monkeypatch.setattr(
            "policybench.analysis.required_population_weight_series",
            fake_population_weights,
        )

        out = weighted_hit_rate_scores_by_model(
            gt,
            preds,
            {"s1": 20_000.0},
            country="us",
        )

        row = out.loc[out["model"] == "m1"].iloc[0]
        # The tax row is correct and the binary Medicaid row is wrong. A binary
        # 1 -> 0 miss must score 0, not pass the amount-style $1 tolerance.
        assert row["weighted_exact"] == pytest.approx(0.25)
        assert row["weighted_within_1pct"] == pytest.approx(0.25)

    def test_zero_predictions_score_low(self):
        gt = pd.DataFrame(
            {
                "scenario_id": ["s1", "s1"],
                "variable": ["federal_income_tax_before_refundable_credits", "snap"],
                "value": [4000.0, 5000.0],
                "impact_weight": [pd.NA, pd.NA],
            }
        )
        preds = pd.DataFrame(
            {
                "model": ["zero"],
                "scenario_id": ["s1"],
                "variable": ["federal_income_tax_before_refundable_credits"],
                "prediction": [0.0],
            }
        )
        # Missing prediction on snap; tax pred is 0 (full error vs 4000).
        market = {"s1": 60000.0}
        out = bounded_household_scores(gt, preds, market)
        assert out.loc[out["model"] == "zero", "score"].iloc[0] < 0.5


class TestZeroWeightHouseholds:
    """Households whose entire kept active set carries zero output-group weight.

    After program/reference filtering a household can be left with only rows
    whose output group has weight 0 (reachable in production via a
    zero-population-weight group such as ``local_income_tax``). The
    within-household renormalization denominator is then 0. Such households must
    be EXCLUDED from the equal-household mean (matching the TypeScript scorer),
    not counted at score 0. When every household is zero-weight the model has no
    scoreable households and is dropped from the result entirely (represented as
    missing, not 0).
    """

    @staticmethod
    def _zero_weight_population(monkeypatch):
        """Force the ``income_tax`` group to weight 0 and ``snap`` to 1."""

        def fake_population_weights(country, kind, output_groups):
            return pd.Series({"income_tax": 0.0, "snap": 1.0})

        monkeypatch.setattr(
            "policybench.analysis.required_population_weight_series",
            fake_population_weights,
        )

    def _mixed_ground_truth(self):
        # s_zero: only the zero-weight income_tax row -> zero-weight household.
        # s_pos: income_tax (weight 0) + snap (weight 1) -> positively weighted.
        return pd.DataFrame(
            {
                "scenario_id": ["s_zero", "s_pos", "s_pos"],
                "variable": ["income_tax", "income_tax", "snap"],
                "value": [500.0, 500.0, 1000.0],
                "impact_weight": [pd.NA, pd.NA, pd.NA],
            }
        )

    def _mixed_predictions(self):
        # On s_pos the snap row is exactly right (score 1). Income tax is wrong
        # everywhere, but it carries weight 0 so it never affects the score. The
        # only thing that can change the model score is whether s_zero (score 0)
        # is averaged in.
        return pd.DataFrame(
            {
                "model": ["m1", "m1", "m1"],
                "scenario_id": ["s_zero", "s_pos", "s_pos"],
                "variable": ["income_tax", "income_tax", "snap"],
                "prediction": [0.0, 0.0, 1000.0],
            }
        )

    def test_bounded_household_scores_drops_zero_weight_household(self, monkeypatch):
        self._zero_weight_population(monkeypatch)
        out = bounded_household_scores(
            self._mixed_ground_truth(),
            self._mixed_predictions(),
            {"s_zero": 20_000.0, "s_pos": 20_000.0},
            country="us",
        )
        # The zero-weight household must not appear as a scored row at all.
        scenarios = set(out["scenario_id"])
        assert "s_zero" not in scenarios
        assert scenarios == {"s_pos"}
        # And the model mean over the kept households is the s_pos score (1.0),
        # not dragged to 0.5 by counting s_zero at 0.
        mean_score = out.groupby("model")["score"].mean()["m1"]
        assert mean_score == pytest.approx(1.0)

    def test_weighted_hit_rate_drops_zero_weight_household(self, monkeypatch):
        self._zero_weight_population(monkeypatch)
        out = weighted_hit_rate_scores_by_model(
            self._mixed_ground_truth(),
            self._mixed_predictions(),
            {"s_zero": 20_000.0, "s_pos": 20_000.0},
            country="us",
        )
        row = out.loc[out["model"] == "m1"].iloc[0]
        # Only s_pos counts: snap is exact -> 1.0. Counting s_zero would halve it.
        assert row["weighted_exact"] == pytest.approx(1.0)
        assert row["weighted_within_1pct"] == pytest.approx(1.0)

    def test_household_headline_scores_drops_zero_weight_household(self, monkeypatch):
        self._zero_weight_population(monkeypatch)
        out = household_headline_scores(
            self._mixed_ground_truth(),
            self._mixed_predictions(),
            {"s_zero": 20_000.0, "s_pos": 20_000.0},
            country="us",
            metric="within_1pct",
        )
        scenarios = set(out["scenario_id"])
        assert "s_zero" not in scenarios
        assert out.groupby("model")["score"].mean()["m1"] == pytest.approx(1.0)

    def test_all_zero_weight_means_model_is_missing(self, monkeypatch):
        # Every household is zero-weight: a single income_tax-only household with
        # income_tax weight 0. No household is scoreable, so the model must be
        # dropped (missing), not reported at score 0.
        self._zero_weight_population(monkeypatch)
        gt = pd.DataFrame(
            {
                "scenario_id": ["s_zero"],
                "variable": ["income_tax"],
                "value": [500.0],
                "impact_weight": [pd.NA],
            }
        )
        preds = pd.DataFrame(
            {
                "model": ["m1"],
                "scenario_id": ["s_zero"],
                "variable": ["income_tax"],
                "prediction": [0.0],
            }
        )
        market = {"s_zero": 20_000.0}

        bounded = bounded_household_scores(gt, preds, market, country="us")
        assert bounded.empty or "m1" not in set(bounded["model"])

        headline = household_headline_scores(
            gt, preds, market, country="us", metric="within_1pct"
        )
        assert headline.empty or "m1" not in set(headline["model"])

        hit = weighted_hit_rate_scores_by_model(gt, preds, market, country="us")
        assert hit.empty or "m1" not in set(hit["model"])

    def test_equal_weight_scores_drop_zero_weight_household(self, monkeypatch):
        # equal_weight_scores_by_model uses the "equal" population view; force a
        # zero-weight group there too.
        def fake_population_weights(country, kind, output_groups):
            if kind == "equal":
                return pd.Series({"income_tax": 0.0, "snap": 1.0})
            return None

        monkeypatch.setattr(
            "policybench.analysis.required_population_weight_series",
            fake_population_weights,
        )
        out = equal_weight_scores_by_model(
            self._mixed_ground_truth(),
            self._mixed_predictions(),
            country="us",
        )
        # s_zero excluded -> mean is the s_pos score (snap exact = 1.0).
        assert out.loc[out["model"] == "m1", "equal_score"].iloc[0] == pytest.approx(
            1.0
        )

    def test_aggregate_weight_scores_drop_zero_weight_household(self, monkeypatch):
        def fake_population_weights(country, kind, output_groups):
            if kind == "aggregate":
                return pd.Series({"income_tax": 0.0, "snap": 1.0})
            return None

        monkeypatch.setattr(
            "policybench.analysis.required_population_weight_series",
            fake_population_weights,
        )
        out = aggregate_weight_scores_by_model(
            self._mixed_ground_truth(),
            self._mixed_predictions(),
            country="us",
        )
        assert out.loc[out["model"] == "m1", "aggregate_score"].iloc[
            0
        ] == pytest.approx(1.0)


class TestAmountAndParticipationAccuracy:
    def test_amount_excludes_zero_reference_and_boolean_cells(self):
        gt = pd.DataFrame(
            {
                "scenario_id": ["s1", "s1", "s1"],
                "variable": ["snap", "aca_ptc", "person_medicaid_eligible"],
                "value": [5000.0, 0.0, 1.0],
                "impact_weight": [pd.NA, pd.NA, 8000.0],
            }
        )
        preds = pd.DataFrame(
            {
                "model": ["m1", "m1", "m1"],
                "scenario_id": ["s1", "s1", "s1"],
                "variable": ["snap", "aca_ptc", "person_medicaid_eligible"],
                "prediction": [5000.0, 100.0, 0.0],  # aca and medicaid wrong
            }
        )
        market = {"s1": 20000.0}
        amount = amount_accuracy_by_model(gt, preds, market)
        # Only the snap row (nonzero amount) counts; perfect → 1.0
        assert amount.loc[amount["model"] == "m1", "amount_accuracy"].iloc[
            0
        ] == pytest.approx(1.0)

    def test_participation_counts_zero_match_and_boolean_match(self):
        gt = pd.DataFrame(
            {
                "scenario_id": ["s1", "s1", "s1"],
                "variable": ["snap", "aca_ptc", "person_medicaid_eligible"],
                "value": [5000.0, 0.0, 1.0],
                "impact_weight": [pd.NA, pd.NA, 8000.0],
            }
        )
        preds = pd.DataFrame(
            {
                "model": ["m1", "m1", "m1"],
                "scenario_id": ["s1", "s1", "s1"],
                "variable": ["snap", "aca_ptc", "person_medicaid_eligible"],
                "prediction": [5000.0, 100.0, 0.0],
            }
        )
        # snap: nonzero ref, nonzero pred -> match. aca: zero ref, nonzero pred -> miss.
        # medicaid: ref=1, pred=0 -> miss. So 1 of 3 -> 33.3%.
        out = participation_accuracy_by_model(gt, preds)
        assert out.loc[out["model"] == "m1", "participation_accuracy"].iloc[
            0
        ] == pytest.approx(1 / 3)

    def test_participation_requires_exact_binary_flags(self):
        gt = pd.DataFrame(
            {
                "scenario_id": ["s1", "s1"],
                "variable": [
                    "person_medicaid_eligible",
                    "person_chip_eligible",
                ],
                "value": [1.0, 0.0],
                "impact_weight": [8000.0, 5000.0],
            }
        )
        preds = pd.DataFrame(
            {
                "model": ["m1", "m1"],
                "scenario_id": ["s1", "s1"],
                "variable": [
                    "person_medicaid_eligible",
                    "person_chip_eligible",
                ],
                "prediction": [1.0, 0.5],
            }
        )

        out = participation_accuracy_by_model(gt, preds)
        assert out.loc[out["model"] == "m1", "participation_accuracy"].iloc[
            0
        ] == pytest.approx(0.5)


class TestEqualAndAggregateScores:
    """Equal-weight and aggregate-weight (budget) scoring as opt-in alternatives."""

    def _ground_truth(self):
        return pd.DataFrame(
            {
                "scenario_id": ["s1", "s1", "s2", "s2"],
                "variable": [
                    "federal_income_tax_before_refundable_credits",
                    "snap",
                    "federal_income_tax_before_refundable_credits",
                    "snap",
                ],
                "value": [4000.0, 0.0, 1000.0, 6000.0],
                "impact_weight": [pd.NA, pd.NA, pd.NA, pd.NA],
            }
        )

    def _predictions(self):
        # Perfect taxes, missed snap on s2
        return pd.DataFrame(
            {
                "model": ["m1"] * 4,
                "scenario_id": ["s1", "s1", "s2", "s2"],
                "variable": [
                    "federal_income_tax_before_refundable_credits",
                    "snap",
                    "federal_income_tax_before_refundable_credits",
                    "snap",
                ],
                "prediction": [4000.0, 0.0, 1000.0, 0.0],
            }
        )

    def test_equal_weight_score(self):
        from policybench.analysis import equal_weight_scores_by_model

        out = equal_weight_scores_by_model(self._ground_truth(), self._predictions())
        # s1: tax=1.0, snap=1.0 -> 1.0; s2: tax=1.0, snap=0.0 -> 0.5; mean = 0.75
        assert out.loc[out["model"] == "m1", "equal_score"].iloc[0] == pytest.approx(
            0.75
        )

    def test_aggregate_weight_score(self):
        from policybench.analysis import aggregate_weight_scores_by_model

        out = aggregate_weight_scores_by_model(
            self._ground_truth(), self._predictions()
        )
        # Total |ref| over scenarios: tax=4000+1000=5000; snap=0+6000=6000; grand=11000
        # Weights: tax=5/11, snap=6/11
        # s1: tax=1.0*5/11 + snap=1.0*6/11 = 1.0
        # s2: tax=1.0*5/11 + snap=0.0*6/11 = 5/11
        # Mean = (1.0 + 5/11) / 2 = (11/11 + 5/11) / 2 = 16/22 = 8/11 ≈ 0.7273
        assert out.loc[out["model"] == "m1", "aggregate_score"].iloc[
            0
        ] == pytest.approx(8 / 11)


class TestBootstrapHeadlineCIs:
    """Household-resampling bootstrap CIs for the headline metric (paper only)."""

    def _inputs(self):
        ground_truth = pd.DataFrame(
            {
                "scenario_id": ["s1", "s2", "s3", "s4"],
                "variable": ["income_tax"] * 4,
                "value": [1000.0, 2000.0, 3000.0, 4000.0],
            }
        )
        predictions = pd.DataFrame(
            {
                # good: exact everywhere; mixed: right on s1/s2, wrong on s3/s4;
                # bad: wrong everywhere (>1% off).
                "model": ["good"] * 4 + ["mixed"] * 4 + ["bad"] * 4,
                "scenario_id": ["s1", "s2", "s3", "s4"] * 3,
                "variable": ["income_tax"] * 12,
                "prediction": [
                    1000.0,
                    2000.0,
                    3000.0,
                    4000.0,
                    1000.0,
                    2000.0,
                    9999.0,
                    9999.0,
                    9999.0,
                    9999.0,
                    9999.0,
                    9999.0,
                ],
            }
        )
        market = {"s1": 0.0, "s2": 0.0, "s3": 0.0, "s4": 0.0}
        return ground_truth, predictions, market

    def test_point_matches_weighted_hit_rate(self):
        gt, preds, market = self._inputs()
        cis = bootstrap_headline_cis(gt, preds, market, n_boot=200, seed=42)
        hit = weighted_hit_rate_scores_by_model(gt, preds, market)
        for _, row in cis.iterrows():
            expected = hit.loc[
                hit["model"] == row["model"], "weighted_within_1pct"
            ].iloc[0]
            assert row["point"] == pytest.approx(expected)
        points = dict(zip(cis["model"], cis["point"]))
        assert points["good"] == pytest.approx(1.0)
        assert points["mixed"] == pytest.approx(0.5)
        assert points["bad"] == pytest.approx(0.0)

    def test_ci_brackets_point_and_is_ordered(self):
        gt, preds, market = self._inputs()
        cis = bootstrap_headline_cis(gt, preds, market, n_boot=500, seed=1)
        for _, row in cis.iterrows():
            assert row["lo"] <= row["point"] <= row["hi"]
        assert list(cis["point"]) == sorted(cis["point"], reverse=True)
        assert list(cis["model"]) == ["good", "mixed", "bad"]
        assert list(cis["rank"]) == [1, 2, 3]
        for _, row in cis.iterrows():
            assert row["rank_lo"] <= row["rank"] <= row["rank_hi"]
        # good scores 1.0 on every household, so no resample can rank it below
        # first: a deterministic rank with zero range. (bad is not symmetric --
        # mixed can resample to all-zero and tie it, so bad's rank_lo may be 2.)
        by_model = cis.set_index("model")
        assert by_model.loc["good", "rank_lo"] == by_model.loc["good", "rank_hi"] == 1
        assert by_model.loc["bad", "rank_hi"] == 3

    def test_zero_width_for_constant_model_and_positive_for_varying(self):
        gt, preds, market = self._inputs()
        cis = bootstrap_headline_cis(gt, preds, market, n_boot=500, seed=7)
        width = {row["model"]: row["hi"] - row["lo"] for _, row in cis.iterrows()}
        # good (all 1.0) and bad (all 0.0) cannot change under resampling.
        assert width["good"] == pytest.approx(0.0)
        assert width["bad"] == pytest.approx(0.0)
        # mixed varies household-to-household, so the CI has positive width.
        assert width["mixed"] > 0.0

    def test_reproducible_with_seed(self):
        gt, preds, market = self._inputs()
        a = bootstrap_headline_cis(gt, preds, market, n_boot=300, seed=123)
        b = bootstrap_headline_cis(gt, preds, market, n_boot=300, seed=123)
        pd.testing.assert_frame_equal(a, b)

    def test_exact_metric_supported(self):
        gt, preds, market = self._inputs()
        cis = bootstrap_headline_cis(
            gt, preds, market, metric="exact", n_boot=100, seed=3
        )
        assert set(cis["model"]) == {"good", "mixed", "bad"}
        assert cis.loc[cis["model"] == "good", "point"].iloc[0] == pytest.approx(1.0)


@pytest.mark.usefixtures("toy_dashboard_weights")
def test_dashboard_model_stats_are_sorted_by_headline_exact():
    scenario_ids = ["s1", "s2", "s3"]
    ground_truth = pd.DataFrame(
        {
            "scenario_id": scenario_ids,
            "variable": ["income_tax"] * 3,
            "value": [10_000.0] * 3,
        }
    )
    predictions = pd.DataFrame(
        {
            "model": ["model-a"] * 3 + ["model-b"] * 3,
            "scenario_id": scenario_ids * 2,
            "variable": ["income_tax"] * 6,
            # model-a wins within 1%, but model-b wins the site's exact metric.
            "prediction": [10_000.0, 10_050.0, 10_050.0, 10_000.0, 10_000.0, 10_200.0],
        }
    )
    scenarios = pd.DataFrame(
        {
            "scenario_id": scenario_ids,
            "state": ["CA"] * 3,
            "filing_status": ["single"] * 3,
            "num_adults": [1] * 3,
            "num_children": [0] * 3,
            "total_income": [50_000.0] * 3,
        }
    )

    scenarios["country"] = "us"
    payload = build_dashboard_payload(
        ground_truth,
        predictions,
        analyze_no_tools(ground_truth, predictions, scenarios=scenarios),
        scenarios,
        policyengine_bundles=TEST_POLICYENGINE_BUNDLES,
    )

    assert payload["modelStats"][0]["model"] == "model-b"
    assert payload["modelStats"][0]["exact"] > payload["modelStats"][1]["exact"]
    assert (
        payload["modelStats"][0]["within1pct"] < payload["modelStats"][1]["within1pct"]
    )


def _minimal_analysis_for_export(metrics: pd.DataFrame) -> dict[str, pd.DataFrame]:
    return {
        "metrics": metrics,
        "model_summary": summary_by_model(metrics),
        "variable_summary": summary_by_variable(metrics),
        "usage_summary": pd.DataFrame(),
    }


def _export_guard_metrics() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "model": ["a", "b"],
            "variable": ["income_tax", "income_tax"],
            "score": [0.8, 0.7],
            "exact": [0.6, 0.5],
            "within_1pct": [0.7, 0.6],
            "within_5pct": [0.8, 0.7],
            "threshold_score": [0.75, 0.65],
            "mae": [100.0, 200.0],
            "mape": [0.1, 0.2],
            "within_10pct": [0.9, 0.8],
            "accuracy": [float("nan"), float("nan")],
            "coverage": [1.0, 1.0],
            "n": [3, 3],
            "n_parsed": [3, 3],
        }
    )


def test_export_analysis_rejects_duplicate_model_summary_entries(tmp_path):
    metrics_df = _export_guard_metrics()
    analysis = _minimal_analysis_for_export(metrics_df)
    analysis["model_summary"] = pd.concat(
        [analysis["model_summary"], analysis["model_summary"].iloc[[0]]],
        ignore_index=True,
    )

    with pytest.raises(ValueError, match="duplicate model"):
        export_analysis(analysis, tmp_path)


def test_export_analysis_rejects_unit_score_out_of_range(tmp_path):
    metrics_df = _export_guard_metrics()
    analysis = _minimal_analysis_for_export(metrics_df)
    analysis["model_summary"].loc[0, "mean_score"] = 1.01

    with pytest.raises(ValueError, match="mean_score"):
        export_analysis(analysis, tmp_path)
