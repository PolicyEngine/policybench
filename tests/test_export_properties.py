"""Properties of the site's export path on synthetic runs.

* For JSON objects, read_run_payload recovers legacy plain files and prefers
  write_run_payload's byte-deterministic gzip of the same text in any directory.
* read_run_payload_text should preserve the original serialization of a
  legacy payload. CR and CRLF currently fail this check.
* For prediction frames, validate_unique_prediction_rows accepts exactly unique
  model/scenario/variable keys, scoped to run_id for repeated runs.
* For unique annotation keys, merge_annotations and merge_case_annotations
  preserve prediction order and values and attach only matching notes.
* For SHA-256 pins, parse_reference_digest_args and resolve_reference_digest
  preserve each country's pin and reference_digest_for_country limits bare
  hashes to single-country exports.
* For country assignments, parse_reference_digest_args rejects missing parts,
  repeated countries and mixtures of bare and keyed pins.
* For legacy reference files, reference_policyengine_bundles refuses any
  supplied pin that does not match the CSV bytes.
* For small US runs with correct, wrong or missing answers, export_country
  preserves each prediction and its provenance in a valid country payload.
* For combined dashboards, assert_valid_dashboard_payload rejects removal
  of any required field, including those within a prediction.
* For finite SNAP amounts and nullable predictions, validate_country_payload
  at publication requires the row scorer's threshold and a source for misses.
* For combined payloads with finite errors, dump_dashboard_payload round-trips
  either country order and repeats the same bytes for the same ordered input.
* For every nonfinite error metric, dump_dashboard_payload refuses the payload.
"""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from policybench.analysis import REASONING_EFFORT_OVERRIDE_ENV, row_hit_scores
from policybench.dashboard_schema import (
    DashboardValidationError,
    assert_valid_dashboard_payload,
    dump_dashboard_payload,
    validate_country_payload,
)
from policybench.full_run_export import (
    ReferenceProvenanceError,
    export_country,
    merge_annotations,
    merge_case_annotations,
    parse_reference_digest_args,
    reference_digest_for_country,
    reference_policyengine_bundles,
    resolve_reference_digest,
    validate_unique_prediction_rows,
)
from policybench.snapshot_payload import (
    LEGACY_PAYLOAD_NAME,
    read_run_payload,
    read_run_payload_text,
    write_run_payload,
)
from tests.test_dashboard_schema import make_bench, make_payload
from tests.test_export_full_run import _legacy_reference_run

JSON_TEXT = st.text(max_size=20)
JSON_VALUE = st.recursive(
    st.none()
    | st.booleans()
    | st.integers(-(2**53 - 1), 2**53 - 1)
    | st.floats(allow_nan=False, allow_infinity=False)
    | JSON_TEXT,
    lambda child: (
        st.lists(child, max_size=4) | st.dictionaries(JSON_TEXT, child, max_size=4)
    ),
    max_leaves=10,
)


@settings(max_examples=200, deadline=None, derandomize=True)
@given(payload=st.dictionaries(JSON_TEXT, JSON_VALUE, max_size=5))
def test_snapshot_round_trip(tmp_path_factory, payload):
    text = json.dumps(payload, ensure_ascii=False)
    with TemporaryDirectory(dir=tmp_path_factory.getbasetemp()) as scratch:
        root = Path(scratch)
        plain = root / LEGACY_PAYLOAD_NAME
        plain.write_text(text, encoding="utf-8")
        assert read_run_payload_text(root) == text
        assert read_run_payload(root) == payload

        plain.write_text('{"stale": true}', encoding="utf-8")
        first = write_run_payload(root, text)
        second = write_run_payload(root / "copy", text)
        compressed = first.read_bytes()
        assert compressed == second.read_bytes()
        assert compressed[4:8] == bytes(4)  # The gzip header records mtime as zero.
        assert read_run_payload_text(root) == text
        assert read_run_payload(root) == payload


NORMALIZED_NEWLINE = pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="finding: plain snapshot reads normalize CR and CRLF to LF",
)


@pytest.mark.parametrize(
    "ending",
    [
        "",
        "\n",
        pytest.param("\r", marks=NORMALIZED_NEWLINE),
        pytest.param("\r\n", marks=NORMALIZED_NEWLINE),
    ],
)
def test_legacy_snapshot_text(tmp_path, ending):
    text = "{}" + ending
    (tmp_path / LEGACY_PAYLOAD_NAME).write_bytes(text.encode())
    assert read_run_payload_text(tmp_path) == text


PREDICTION_KEY = ("model", "scenario_id", "variable")
KEYS = st.tuples(
    st.sampled_from(["a", "b", "c"]),
    st.sampled_from(["1", "01", "s2"]),
    st.sampled_from(["snap", "ssi"]),
)


@settings(max_examples=200, deadline=None, derandomize=True)
@given(rows=st.lists(st.tuples(st.integers(1, 3), KEYS), max_size=20))
def test_unique_prediction_keys(rows):
    frame = pd.DataFrame(
        [(run, *key, i) for i, (run, key) in enumerate(rows)],
        columns=["run_id", *PREDICTION_KEY, "prediction"],
    )
    for per_run in (False, True):
        keys = rows if per_run else [key for _, key in rows]
        if len(set(keys)) == len(rows):
            validate_unique_prediction_rows(frame, per_run=per_run)
        else:
            with pytest.raises(ValueError) as exc:
                validate_unique_prediction_rows(frame, per_run=per_run)
            for field in PREDICTION_KEY:
                assert field in str(exc.value)
            if per_run:
                assert "run_id" in str(exc.value)


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    keys=st.lists(KEYS, unique=True, min_size=1, max_size=12),
    annotated=st.lists(KEYS, unique=True, max_size=10),
)
def test_annotation_joins(keys, annotated):
    predictions = pd.DataFrame(keys, columns=PREDICTION_KEY)
    predictions["prediction"] = range(len(keys))
    cases = list(dict.fromkeys(key[1:] for key in annotated))
    for merge, columns, note_keys, field in (
        (merge_annotations, PREDICTION_KEY, annotated, "annotation"),
        (merge_case_annotations, PREDICTION_KEY[1:], cases, "case_annotation"),
    ):
        notes = {key: f"note {i}" for i, key in enumerate(note_keys)}
        annotations = pd.DataFrame(note_keys, columns=columns)
        annotations[field] = list(notes.values())
        if field == "annotation":
            annotations["failure_source"] = "llm_error"
            annotations["failure_subtype"] = "thresholds_rates"
        else:
            annotations["case_failure_sources"] = "llm_error"
            annotations["case_failure_subtypes"] = "thresholds_rates"

        merged = merge(predictions.copy(), annotations)
        pd.testing.assert_frame_equal(merged[predictions.columns], predictions)
        if not notes:
            pd.testing.assert_frame_equal(merged, predictions)
            continue
        assert set(merged) == set(predictions) | set(annotations)
        expected = [notes.get(key[-len(columns) :], "") for key in keys]
        assert merged[field].fillna("").tolist() == expected


DIGESTS = st.binary(min_size=32, max_size=32).map(bytes.hex)


@settings(max_examples=200, deadline=None, derandomize=True)
@given(us=DIGESTS, uk=DIGESTS)
def test_digest_routing(us, uk):
    bare = parse_reference_digest_args([us])
    assert resolve_reference_digest(bare) == us
    assert reference_digest_for_country(bare, "us", 1) == us
    with pytest.raises(ReferenceProvenanceError):
        reference_digest_for_country(bare, "us", 2)

    pairs = [f" US = {us} ", f"uk={uk}"]
    for args in (pairs, pairs[::-1]):
        pins = parse_reference_digest_args(args)
        assert reference_digest_for_country(pins, "us", 2) == us
        assert reference_digest_for_country(pins, "uk", 2) == uk


@pytest.mark.parametrize(
    "args",
    [
        [" =manifest"],
        ["us= "],
        ["us=manifest", " US =manifest"],
        ["us=manifest", "manifest"],
        ["manifest", "uk=manifest"],
    ],
)
def test_malformed_digest_assignments(args):
    with pytest.raises(ReferenceProvenanceError):
        parse_reference_digest_args(args)


@settings(max_examples=200, deadline=None, derandomize=True)
@given(pin=st.text(max_size=70) | DIGESTS)
def test_legacy_pin_binds_csv(tmp_path_factory, pin):
    with TemporaryDirectory(dir=tmp_path_factory.getbasetemp()) as scratch:
        _, _, reference = _legacy_reference_run(Path(scratch))
        if pin != hashlib.sha256(reference.read_bytes()).hexdigest():
            with pytest.raises(ReferenceProvenanceError):
                reference_policyengine_bundles(
                    reference, "us", require_digest=True, manifest_reference_sha256=pin
                )


@pytest.mark.parametrize("answer", [100, 0, None])
def test_country_export(tmp_path, monkeypatch, answer):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    _, country, reference = _legacy_reference_run(tmp_path)
    reference.write_text("scenario_id,variable,value\n1,snap,100\n01,snap,200\n")
    (country / "scenarios.csv").write_text(
        "scenario_id,country,state,num_adults,num_children,total_income\n"
        "1,us,CA,1,0,10000\n01,us,NY,1,1,20000\n"
    )
    shards = country / "by_model"
    shards.mkdir()
    (shards / "a.csv").write_text(
        "model,scenario_id,variable,prediction\n"
        "a,01,snap,200\n"
        f"a,1,snap,{answer if answer is not None else ''}\n"
    )
    pin = hashlib.sha256(reference.read_bytes()).hexdigest()
    bench = export_country(country, reference_digest=pin)
    assert validate_country_payload(bench, country="us") == []
    assert json.loads((country / "data.json").read_text()) == bench
    metadata = json.loads((country / "reference_outputs.csv.meta.json").read_text())
    assert bench["policyengineBundles"] == metadata["policyengine_bundles"]
    predictions = bench["scenarioPredictions"]
    assert set(predictions) == {"1", "01"}
    for scenario, truth, prediction in [("1", 100, answer), ("01", 200, 200)]:
        record = predictions[scenario]["snap"]["a"]
        assert record["groundTruth"] == truth
        assert record["prediction"] == prediction
        expected = 100 if scenario == "01" or answer == 100 else 0
        assert record["thresholdScore"] == expected


# Keep the site's required fields independent of the validator's own lists.
REQUIRED_FIELDS = {
    (): ("countries",),
    ("countries", "us"): (
        "country",
        "scenarios",
        "modelStats",
        "programStats",
        "heatmap",
        "scenarioPredictions",
        "failureModes",
    ),
    ("countries", "us", "scenarios", "scenario_001"): (
        "country",
        "state",
        "numAdults",
        "numChildren",
    ),
    ("countries", "us", "modelStats", 0): ("model", "condition", "score", "n"),
    ("countries", "us", "failureModes"): ("programs", "households"),
    ("countries", "us", "scenarioPredictions", "scenario_001", "snap", "model-a"): (
        "prediction",
        "groundTruth",
    ),
}


@pytest.mark.parametrize(
    "path", [(*path, key) for path, keys in REQUIRED_FIELDS.items() for key in keys]
)
def test_required_dashboard_fields(path):
    payload = make_payload()
    assert_valid_dashboard_payload(payload)
    parent = payload
    for key in path[:-1]:
        parent = parent[key]
    del parent[path[-1]]
    with pytest.raises(DashboardValidationError):
        assert_valid_dashboard_payload(payload)


@settings(max_examples=200, deadline=None, derandomize=True)
@given(truth=st.integers(0, 10000), error=st.none() | st.integers(-100, 100))
def test_publication_rechecks_scores_and_misses(truth, error):
    bench = make_bench()
    record = bench["scenarioPredictions"]["scenario_001"]["snap"]["model-a"]
    answer = None if error is None else max(0, truth + error)
    score = 100 * row_hit_scores("snap", truth, answer)["threshold_score"]
    record.update(groundTruth=truth, prediction=answer, thresholdScore=score)
    assert validate_country_payload(bench) == []
    errors = validate_country_payload(bench, require_failure_annotations=True)
    if score < 100:
        assert any("failureSource" in message for message in errors)
        record["failureSource"] = "llm_error"
    assert validate_country_payload(bench, require_failure_annotations=True) == []

    record["thresholdScore"] = 100 if score < 100 else 0
    errors = validate_country_payload(bench, require_failure_annotations=True)
    assert any("thresholdScore" in message for message in errors)


@settings(max_examples=200, deadline=None, derandomize=True)
@given(mae=st.floats(min_value=0, allow_infinity=False, allow_nan=False))
def test_combined_serialization(mae):
    payload = make_payload()
    payload["countries"]["us"]["programStats"][0]["mae"] = mae
    serialized = dump_dashboard_payload(payload)
    assert json.loads(serialized) == payload
    assert dump_dashboard_payload(payload) == serialized
    payload["countries"] = dict(reversed(payload["countries"].items()))
    assert json.loads(dump_dashboard_payload(payload)) == json.loads(serialized)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
@pytest.mark.parametrize("section", ["programStats", "modelStats", "heatmap"])
def test_nonfinite_error_metrics(section, value):
    payload = make_payload()
    payload["countries"]["uk"][section][0]["mae"] = value
    with pytest.raises(ValueError):
        dump_dashboard_payload(payload)
