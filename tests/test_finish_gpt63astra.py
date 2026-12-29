"""Release invariants using the committed base and small temporary inputs."""

import csv
import hashlib
import io
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import finish_gpt63astra as d  # noqa: E402


def test_base_pins_and_upgrade_scope():
    assert d.BASE_COMMIT == "4246d1217d4a58cdf409789c03567c9a30a80fdd"
    assert d.BASE_TAG == "dashboard-data-20261206"
    assert d.MODELS == {"gpt63astra": "gpt-6.3-astra"}
    assert (d.BASE_MODELS, d.BOARD_MODELS) == (58, 59)
    catalog = json.loads((ROOT / d.DECISIONS).read_text())
    count = len(catalog["ruled_exclusions"])
    assert count == d.NEW_EXCLUSIONS
    assert d.BASE_OUTPUTS == 1984
    assert d.RELEASE_EXCLUSIONS == 50 + count
    assert d.RELEASE_SCORED == 1934 - count
    pointer = json.loads(d.base_commit_blob(Path("app/src/data.artifact.json")))
    assert pointer["sha256"] == d.BASE_SHA256 == d.load_spec()["base_sha256"]
    assert pointer["bytes"] == d.BASE_BYTES == 156632682
    for name, pin in d.BASE_REFERENCE_SHA256.items():
        assert (
            hashlib.sha256(
                d.base_commit_blob((d.SNAPSHOT / name).relative_to(ROOT))
            ).hexdigest()
            == pin
        )
        if name in d.UPGRADED_REFERENCE_FILES:
            assert (
                d.digest(
                    ROOT
                    / "reference_audit/2026-12-06-engine-upgrade/reference-build"
                    / name
                )
                == pin
            )
    assert len(d.base_exclusion_record()["exclusions"]) == 50
    assert d.BASE_ENGINE == "policyengine-us 2.173.0"
    assert d.REFERENCE_AUDIT == Path("reference_audit/2026-12-18-engine-upgrade")
    if d.DRAFT.exists():
        assert d.RELEASE_ENGINE == json.loads(d.DRAFT.read_text())["engine"]
    else:
        assert d.RELEASE_ENGINE == "policyengine-us UNSET"
    timing = d.REFERENCE_AUDIT / "verification/sweep_timing.json"
    assert timing in d.REPOSITORY_INPUT_FILES
    assert d.UPGRADED_CASES == {
        "us__scenario_064__state_income_tax_before_refundable_credits",
        "us__scenario_091__state_income_tax_before_refundable_credits",
        "us__scenario_095__state_refundable_credits",
        "us__scenario_077__snap",
    }
    if not (ROOT / d.REFERENCE_BUILD_DIR).exists():
        assert set(d.release_pins().values()) == {d.UNSET}
        with pytest.raises(
            SystemExit, match="REFERENCE_BUILDER_SHA256, COMPUTED_SHA256"
        ):
            d.require_release_pins()


def test_committed_upgrade_scope_and_engine_pins(tmp_path):
    import subprocess

    if not (ROOT / d.REFERENCE_BUILD_DIR / "computed.csv").is_file():
        pytest.skip("Awaiting the lead's December 18 build and engine pins")
    # Release dashboard-data-20261219 (842eaa57) pinned 2.238.19; later
    # releases advance the working tree's pyproject.toml and uv.lock.
    release_commit = "842eaa57e44a49ad6f8a317e8b7829b9f0c9f950"
    for name in ("pyproject.toml", "uv.lock"):
        blob = subprocess.check_output(
            ["git", "-C", str(ROOT), "show", f"{release_commit}:{name}"]
        )
        (tmp_path / name).write_bytes(blob)
    d.verify_engine_pins(d.RELEASE_ENGINE, root=tmp_path)
    assert (
        d.digest(ROOT / d.REFERENCE_AUDIT / "scripts/build_references_upgrade.py")
        == d.REFERENCE_BUILDER_SHA256
    )
    computed = ROOT / d.REFERENCE_BUILD_DIR / "computed.csv"
    assert d.digest(computed) == d.COMPUTED_SHA256
    excluded = {
        (e["scenario_id"], e["variable"])
        for e in d.base_exclusion_record()["exclusions"]
    }
    with computed.open() as source:
        rows = list(csv.DictReader(source))
    assert len(rows) == 1984
    moves = {
        (r["scenario_id"], r["variable"]): (float(r["frozen"]), float(r["recomputed"]))
        for r in rows
        if r["moved"] == "True"
    }
    assert len(moves.keys() & excluded) == d.EXCLUSIONS_RECHECKED == 18
    var = "state_income_tax_before_refundable_credits"
    assert {k: v for k, v in moves.items() if k not in excluded} == {
        ("scenario_064", var): (4500.5888671875, 4499.41259765625),
        ("scenario_091", var): (789.811767578125, 790.9827270507812),
        ("scenario_095", "state_refundable_credits"): (0.0, 265.6000061035156),
        ("scenario_077", "snap"): (0.0, 288.0),
    }
    assert d.UPGRADED_CASES == {f"us__{s}__{v}" for s, v in moves.keys() - excluded}
    assert {key: moves[key][1] for key in moves.keys() - excluded} == d.UPGRADED_OUTPUTS


def test_seed_is_ergos_published_judgments():
    def blob(name):
        return d.base_commit_blob(Path("docs/ergo") / name).decode()

    seed = {
        x.pop("case_id"): x
        for x in csv.DictReader(io.StringIO(blob("seed_digest.csv")))
    }
    for item in json.loads(blob("judge_provenance.json"))["verdicts"]:
        seed[item["case_id"]] = {
            k: item[k] for k in ("prompt_sha256", "verdict_sha256")
        }
    assert len(seed) == 682
    assert d.seed_digest_text(seed) == d.SEED_DIGEST.read_text()
    d.verify_seed(seed)
    seed.popitem()
    with pytest.raises(SystemExit, match="audit seed"):
        d.verify_seed(seed)


def test_staged_cache_hit_always_refused(tmp_path):
    path = tmp_path / "inputs/gpt63astra/predictions.csv"
    path.parent.mkdir(parents=True)
    path.write_text("cache_hit_calls\n0\n")
    d.verify_no_cache_replays(tmp_path)
    path.write_text("cache_hit_calls\n1\n")
    with pytest.raises(SystemExit, match="cache replays"):
        d.verify_no_cache_replays(tmp_path)


@pytest.mark.parametrize(
    "step",
    [
        "prepare",
        "install-references",
        "judge",
        "triage",
        "provenance",
        "adjudicate",
        "export",
    ],
)
def test_unset_stops_before_staging(step, tmp_path, monkeypatch):
    monkeypatch.setattr(d, "UPGRADE_ACTIONS_SHA256", d.UNSET)
    with pytest.raises(SystemExit, match="UPGRADE_ACTIONS_SHA256"):
        d.main(
            [
                "--step",
                step,
                "--stage-dir",
                str(tmp_path / "stage"),
                "--runs-root",
                str(tmp_path),
                "--grounding",
                str(tmp_path / "grounding"),
            ]
        )
    assert not (tmp_path / "stage").exists()


def test_every_missing_pin_is_a_hard_stop(monkeypatch):
    pins = d.release_pins()
    assert d.UNSET == "UNSET: the lead fills this at finalization"
    assert len(pins) == 15
    for missing in pins:
        fake = dict.fromkeys(pins, hashlib.sha256(b"test").hexdigest())
        fake[missing] = d.UNSET
        monkeypatch.setattr(d, "release_pins", lambda: fake)
        with pytest.raises(SystemExit, match=missing):
            d.require_release_pins()


@pytest.mark.parametrize("bad_pin", ["a" * 63, "A" * 64, None])
def test_malformed_release_pin_stops_staging(monkeypatch, bad_pin):
    pins = dict.fromkeys(d.release_pins(), "a" * 64)
    monkeypatch.setattr(d, "release_pins", lambda: pins)
    d.require_release_pins()
    pins["UPGRADE_ACTIONS_SHA256"] = bad_pin
    with pytest.raises(SystemExit, match="UPGRADE_ACTIONS_SHA256"):
        d.require_release_pins()


def test_bind_seed_requires_pins_on_a_prepared_stage(tmp_path, monkeypatch):
    monkeypatch.setattr(d, "UPGRADE_ACTIONS_SHA256", d.UNSET)
    receipt = tmp_path / "stage.json"
    receipt.write_text("{}")
    with pytest.raises(SystemExit, match="UPGRADE_ACTIONS_SHA256"):
        d.main(["--step", "bind-seed", "--stage-dir", str(tmp_path)])
    assert receipt.read_text() == "{}"


def test_path_is_exact_even_though_the_slug_differs():
    spec = d.load_spec()
    assert d.run_paths(spec) == {"gpt63astra": Path("gpt63-runs/astra/run")}
    for wrong in (
        "gpt63-runs/gpt63astra/run",
        "x/astra/run",
        "../astra/run",
        "/gpt63-runs/astra/run",
    ):
        spec["runs"]["gpt63astra"]["run"] = wrong
        with pytest.raises(SystemExit):
            d.run_paths(spec)


def test_publication_requires_a_pinned_build_and_fresh_pypi_read(tmp_path, monkeypatch):
    """Exercise both publication branches with the real base CSV as a fixture."""
    audit = tmp_path / d.REFERENCE_AUDIT
    build = tmp_path / d.REFERENCE_BUILD_DIR
    verification = audit / "verification"
    for folder in (build, verification, audit / "scripts"):
        folder.mkdir(parents=True)
    builder = Path("scripts/build_references_upgrade.py")
    (audit / builder).write_bytes((ROOT / d.REFERENCE_AUDIT / builder).read_bytes())
    for file in d.BUILD_REFERENCE_FILES:
        (build / file).write_bytes(
            d.base_commit_blob((d.SNAPSHOT / file).relative_to(ROOT))
        )
    monkeypatch.setattr(d, "RELEASE_ENGINE", "policyengine-us 2.238.11")
    base = d.base_exclusion_record()
    ruled = json.loads((ROOT / d.DECISIONS).read_text())["ruled_exclusions"]
    base["exclusions"] = d.expected_exclusions(base, ruled)
    d.write_json(build / d.EXCLUSIONS_NAME, base)
    # Apply the four approved values to this temporary comparison fixture.
    with (build / d.CSV_NAME).open() as stream:
        rows = list(csv.DictReader(stream))
    with (build / d.CSV_NAME).open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        for row in rows:
            row["value"] = d.UPGRADED_OUTPUTS.get(d.spec_key(row), row["value"])
            writer.writerow(row)
    prior = ROOT / "reference_audit/2026-12-12-engine-upgrade/reference-build"
    (build / "computed.csv").write_bytes((prior / "computed.csv").read_bytes())
    monkeypatch.setattr(d, "REFERENCE_BUILDER_SHA256", d.digest(audit / builder))
    monkeypatch.setattr(d, "COMPUTED_SHA256", d.digest(build / "computed.csv"))
    pins = {name: d.digest(build / name) for name in d.BUILD_REFERENCE_FILES}
    monkeypatch.setattr(d, "BUILD_REFERENCE_SHA256", pins)
    monkeypatch.setattr(d, "release_pins", lambda: pins)
    day = d.load_spec()["snapshot_date"]
    version = d.RELEASE_ENGINE.removeprefix(d.ENGINE_PREFIX)
    record = dict(
        engine=version,
        build_sha256=dict(
            pins,
            builder=d.REFERENCE_BUILDER_SHA256,
            **{"computed.csv": d.COMPUTED_SHA256},
        ),
    )
    pypi = dict(
        source="https://pypi.org/pypi/policyengine-us/json",
        newest_at_read=version,
        read_at_utc=day + "T00:00:00Z",
    )
    path = verification / "sweep_timing.json"

    def check():
        d.write_json(path, dict(pypi=pypi, publication_check=record))
        monkeypatch.setattr(d, "PUBLICATION_CHECK_SHA256", d.digest(path))
        return d.verify_publication_record(tmp_path, checked_on_or_after=day)

    assert check() == record
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(SystemExit, match="off its pin"):
        d.verify_publication_record(tmp_path)
    for target, field, bad in [
        (pypi, "read_at_utc", "2026-12-12T23:59:59Z"),
        (pypi, "newest_at_read", "9.0.0"),
        (pypi, "source", "other"),
        (record, "engine", "2.173.0"),
        (record["build_sha256"], "computed.csv", "changed"),
    ]:
        good = target[field]
        target[field] = bad
        with pytest.raises(SystemExit):
            check()
        target[field] = good
    record["scored_differ"] = ["example"]
    with pytest.raises(SystemExit):
        check()

    newer = "9.0.0"
    comparison = verification / "publication_check_9_0_0.csv"
    excluded = {
        (e["scenario_id"], e["variable"])
        for e in d.base_exclusion_record()["exclusions"]
    }
    excluded.update(map(d.spec_key, ruled))
    rows = [
        "scenario_id,variable,reference_engine,engine,reference_value,value,delta,same,scored"
    ]
    with (build / d.CSV_NAME).open() as stream:
        for item in csv.DictReader(stream):
            key = item["scenario_id"], item["variable"]
            val = item["value"]
            rows.append(
                f"{key[0]},{key[1]},{version},{newer},{val},{val},0,True,"
                f"{key not in excluded}"
            )
    pypi["newest_at_read"] = newer
    record.update(
        engine=newer,
        scored_differ=[],
        outputs=1984,
        same=1984,
        scored_outputs=d.RELEASE_SCORED,
        scored_same=d.RELEASE_SCORED,
        output=str(comparison.relative_to(tmp_path)),
        check_sweep=dict(
            builder_sha256=d.REFERENCE_BUILDER_SHA256,
            engine_install=dict(
                version=newer,
                editable=False,
                imported_from_package=True,
                fresh_bytecode_cache=True,
                files_verified=1,
            ),
        ),
    )

    def compare(lines):
        comparison.write_text("\n".join(lines) + "\n")
        record["output_sha256"] = d.digest(comparison)
        return check()

    assert compare(rows) == record
    for field in ("scored_same", "scored_outputs"):
        record[field] = d.BASE_SCORED
        with pytest.raises(SystemExit):
            compare(rows)
        record[field] = d.RELEASE_SCORED
    with pytest.raises(SystemExit):
        compare(rows[:-1])
    with pytest.raises(SystemExit):
        compare(rows[:-1] + [rows[1]])
    index = next(i for i, line in enumerate(rows) if line.endswith(",True"))
    values = rows[index].split(",")
    assert values[-1] == "True"
    values[5:8] = [str(float(values[4]) + 1), "1", "False"]
    record["same"] -= 1
    with pytest.raises(SystemExit):
        compare([*rows[:index], ",".join(values), *rows[index + 1 :]])


def test_a_changed_build_receipt_or_an_unpinned_narrative_stops_the_upgrade(
    tmp_path, monkeypatch
):
    audit = tmp_path / d.REFERENCE_AUDIT
    build = tmp_path / d.REFERENCE_BUILD_DIR
    for file in (
        "verification/build_receipt.json",
        "reference-build/reference_traces.json",
        "scripts/narratives_upgrade.py",
        "hand_corrected_narratives.json",
        "final_actions.json",
        "reference-build/computed.csv",
        "reference-build/reference_outputs.csv.meta.json",
    ):
        path = audit / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}")
    monkeypatch.setattr(d, "RELEASE_ENGINE", "policyengine-us 2.238.11")
    monkeypatch.setattr(d, "ruled_exclusions", lambda root: [])
    receipt = audit / "verification/build_receipt.json"
    meta = build / d.META_NAME
    d.write_json(
        meta,
        {
            "revisions": json.loads(
                d.base_commit_blob(d.SNAPSHOT.relative_to(ROOT) / d.META_NAME)
            )["revisions"]
            + [
                {
                    "kind": "engine_upgrade",
                    "previous_engine_version": d.BASE_ENGINE,
                    "engine_version": d.RELEASE_ENGINE,
                    "excluded_outputs_rechecked": [{}] * 18,
                    "new_exclusions": [],
                    "regenerated_exclusions": [],
                    "provenance": dict(
                        decisions_sha256=d.digest(audit / "final_actions.json"),
                        importer_sha256=d.digest(audit / "final_actions.json"),
                    ),
                    "changed": [
                        {"scenario_id": s, "variable": v, "regenerated": amount}
                        for (s, v), amount in d.UPGRADED_OUTPUTS.items()
                    ],
                }
            ]
        },
    )
    monkeypatch.setattr(d, "BUILD_REFERENCE_SHA256", {d.META_NAME: d.digest(meta)})
    for key in d.release_pins():
        monkeypatch.setattr(d, key, d.digest(audit / "final_actions.json"))
    with pytest.raises(SystemExit, match="invalid build receipt"):
        d.verify_base_engine(tmp_path)
    d.write_json(
        receipt,
        dict(
            version=d.RELEASE_ENGINE.removeprefix(d.ENGINE_PREFIX),
            editable=False,
            imported_from_package=True,
            files_verified=1,
            problems=[],
        ),
    )
    monkeypatch.setattr(d, "BUILD_RECEIPT_SHA256", d.digest(receipt))
    version = d.RELEASE_ENGINE.removeprefix(d.ENGINE_PREFIX)
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\ndependencies = ["policyengine-us=={version}"]\n'
    )
    (tmp_path / "uv.lock").write_text(
        f'[[package]]\nname = "policyengine-us"\nversion = "{version}"\n'
        "[package.metadata]\n"
        f'requires-dist = [{{name="policyengine-us", specifier="=={version}"}}]\n'
    )
    d.verify_base_engine(tmp_path)
    original = meta.read_bytes()
    for change, error in (
        (
            lambda revs: revs[-1]["provenance"].pop("decisions_sha256"),
            "ruled decisions",
        ),
        (lambda revs: revs[-1]["new_exclusions"].append({}), "ruled decisions"),
        (lambda revs: revs.pop(0), "seventh"),
        (lambda revs: revs[0].update(date="2026-12-18"), "seventh"),
        (lambda revs: revs.append(revs[-1]), "seventh"),
        (lambda revs: revs[-1]["changed"].pop(), "four approved"),
    ):
        content = json.loads(original)
        change(content["revisions"])
        d.write_json(meta, content)
        monkeypatch.setitem(d.BUILD_REFERENCE_SHA256, d.META_NAME, d.digest(meta))
        with pytest.raises(SystemExit, match=error):
            d.verify_base_engine(tmp_path)
    meta.write_bytes(original)
    monkeypatch.setitem(d.BUILD_REFERENCE_SHA256, d.META_NAME, d.digest(meta))
    for path in audit.rglob("*"):
        if path.is_file():
            old = path.read_bytes()
            path.write_bytes(old + b" ")
            with pytest.raises(SystemExit, match="off its pin"):
                d.verify_base_engine(tmp_path)
            path.write_bytes(old)


def test_sibling_stage_protects_both_evidence_trees(tmp_path, monkeypatch):
    monkeypatch.setattr(d, "ROOT", tmp_path)
    root = tmp_path / "results/local"
    d.validate_stage_path(root / "stage", [root / "gpt63-runs"])
    for folder in ("gpt63-runs", "ergo-runs"):
        with pytest.raises(SystemExit, match="overlaps"):
            d.validate_stage_path(root / folder / "stage", [])


def test_release_tag_day_must_match_snapshot(tmp_path, monkeypatch):
    spec = d.load_spec()
    monkeypatch.setattr(d, "ROOT", tmp_path)
    (tmp_path / d.SPEC_PATH).parent.mkdir(parents=True)
    spec["snapshot_date"] = "2026-12-06"
    d.write_json(tmp_path / d.SPEC_PATH, spec)
    with pytest.raises(SystemExit, match="snapshot date"):
        d.load_spec()


def test_nj_zero_models_match_december_6_predictions():
    import pandas as pd

    source = d.base_commit_blob((d.SNAPSHOT / "predictions.csv.gz").relative_to(ROOT))
    predictions = pd.read_csv(
        io.BytesIO(source), compression="gzip", usecols=[*d.KEY, "model", "prediction"]
    )
    rows = predictions.loc[
        (predictions.scenario_id == "scenario_095")
        & (predictions.variable == "state_refundable_credits")
    ]
    assert len(rows) == rows.model.nunique() == 58
    assert len(d.NJ_ZERO_MODELS) == 49
    assert set(rows.loc[rows.prediction == 0, "model"]) == d.NJ_ZERO_MODELS


WI_TAX = "state_income_tax_before_refundable_credits"
NJ_VAR = "state_refundable_credits"
ASTRA = "gpt-6.3-astra"


@pytest.fixture(scope="module")
def scoring_example():
    """Score both rosters, including unaffected and person-level outputs."""
    import pandas as pd

    from policybench.analysis import analyze_no_tools, build_dashboard_payload

    base = pd.DataFrame(
        [
            ("scenario_064", WI_TAX, 4500.5888671875),
            ("scenario_091", WI_TAX, 789.811767578125),
            ("scenario_095", NJ_VAR, 0.0),
            ("scenario_000", NJ_VAR, 100.0),
            ("scenario_000", WI_TAX, 100.0),
            ("scenario_095", "snap", 2376.0),
            ("scenario_095", "head_medicaid_eligible", 0.0),
            ("scenario_095", "child1_medicaid_eligible", 1.0),
        ],
        columns=[*d.KEY, "value"],
    )
    upgraded = base.copy()
    upgraded.loc[:2, "value"] = [4499.41259765625, 790.9827270507812, 265.6000061035156]
    scenarios = pd.DataFrame(
        {
            "scenario_id": base.scenario_id.unique(),
            "country": "us",
            "num_adults": 1,
            "num_children": [0, 0, 1, 0],
            "state": ["WI", "WI", "NJ", "NJ"],
            "total_income": 50000,
        }
    )
    predictions = pd.concat(
        [
            base[d.KEY].assign(model=model, prediction=answers)
            for model, answers in {
                "zero": [4500, 885, 0, 100, 99, 2376, 0, 1],
                "positive": [4800, 798, 119.38, 99, 90, 2391, 1, 0],
                "unparsed": [None, None, None, 0, 0, 0, 0, None],
            }.items()
        ],
        ignore_index=True,
    )

    # Astra gains an exact hit on 091 and loses one at the inclusive $1
    # boundary on 095. Its program contributions differ from the incumbents'.
    combined = pd.concat(
        [
            predictions,
            base[d.KEY].assign(
                model=ASTRA, prediction=[4500, 791, 1, 55, 98, 2376, 1, 1]
            ),
        ],
        ignore_index=True,
    )

    def payload(reference, version, predictions):
        country = build_dashboard_payload(
            reference,
            predictions,
            analyze_no_tools(reference, predictions, scenarios=scenarios),
            scenarios,
            policyengine_bundles={"us": {"model_version": version.split()[1]}},
        )
        return {"countries": {"us": country}}

    return (
        base,
        predictions,
        scenarios,
        payload(base, d.BASE_ENGINE, predictions),
        payload(upgraded, d.RELEASE_ENGINE, combined),
        payload(base, d.BASE_ENGINE, combined),
        combined,
    )


@pytest.fixture(scope="module")
def fixture_score_changes(scoring_example):
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(d, "NJ_ZERO_MODELS", {"zero"})
        patch.delitem(d.UPGRADED_OUTPUTS, d.LA_SNAP)
        return d.score_changes(*scoring_example[:3])


@pytest.fixture
def guarded_export(scoring_example, fixture_score_changes, monkeypatch, tmp_path):
    """Run the release guard with independently serialized base and upgrade."""
    import copy

    from policybench import dashboard_schema, full_run_export

    reference, _, _, live, new, restored, combined = scoring_example
    monkeypatch.setattr(d, "expected_score_changes", lambda: fixture_score_changes)
    # These historical miniature fixtures exercise the original cell checks.
    # The corrected-grid cases with exclusions have separate tests below.
    monkeypatch.setattr(d, "ruled_exclusions", lambda: [])
    monkeypatch.setattr(d, "verify_new_grid", lambda *args: None)
    monkeypatch.setattr(d, "BASE_MODELS", 3)
    monkeypatch.setattr(d, "BOARD_MODELS", 4)
    monkeypatch.setattr(d, "CARRIED_USAGE", {})
    monkeypatch.setattr(d, "BASE_OUTPUTS", len(reference))
    monkeypatch.setattr(d, "RELEASE_SCORED", len(reference))
    (tmp_path / "us").mkdir()
    combined.to_csv(tmp_path / "us/predictions.csv", index=False)
    scope, exported = copy.deepcopy(restored), copy.deepcopy(new)
    for board in scope, exported:
        stats_row(board["countries"]["us"], ASTRA)["costUsd"] = 1
    monkeypatch.setattr(d, "export_on_base_references", lambda *_: scope)
    monkeypatch.setattr(full_run_export, "export_full_run", lambda *a, **k: exported)
    monkeypatch.setattr(
        dashboard_schema, "validate_dashboard_payload", lambda *a, **k: []
    )

    def check():
        d._build_payload_in_scratch(tmp_path, live, upgraded=d.UPGRADED_CASES)

    check()
    return check, scope["countries"]["us"], exported["countries"]["us"]


def stats_row(country, model):
    return next(row for row in country["modelStats"] if row["model"] == model)


def variable_row(country, variable, model=None):
    table = "heatmap" if model else "programStats"
    return next(
        row
        for row in country[table]
        if row["variable"] == variable and row.get("model") == model
    )


@pytest.mark.parametrize("model", ["positive", "zero", ASTRA])
def test_shared_exact_drift_refused(
    guarded_export, fixture_score_changes, monkeypatch, model
):
    check, _, exported = guarded_export
    # Simulate the same bug in the scorer's expected and exported deltas.
    if model != ASTRA:
        delta = fixture_score_changes.stats[model]
        monkeypatch.setitem(delta, "exact", delta.get("exact", 0) + 1)
    stats_row(exported, model)["exact"] += 1
    with pytest.raises(SystemExit, match=rf"{model}\.exact"):
        check()


def test_shared_snap_heatmap_drift_refused(
    guarded_export, fixture_score_changes, monkeypatch
):
    check, _, exported = guarded_export
    key = ("positive", "snap")
    monkeypatch.setitem(fixture_score_changes.heatmap, key, {"score": 1})
    variable_row(exported, "snap", "positive")["score"] += 1
    with pytest.raises(SystemExit, match="heatmap.*snap"):
        check()


def test_shared_wisconsin_heatmap_exact_drift_refused(
    guarded_export, fixture_score_changes, monkeypatch
):
    check, _, exported = guarded_export
    row = variable_row(exported, WI_TAX, "positive")
    delta = fixture_score_changes.heatmap["positive", WI_TAX]
    # Treating 091's new 1% hit as an exact hit in both aggregates must fail.
    monkeypatch.setitem(delta, "exact", delta["within1pct"])
    row["exact"] += delta["exact"]
    with pytest.raises(SystemExit, match=f"heatmap.*{WI_TAX}"):
        check()


@pytest.mark.parametrize("problem", ["extra", "missing", "unknown", "truth", "scored"])
def test_astra_grid_refused(guarded_export, problem):
    check, _, exported = guarded_export
    household = exported["scenarioPredictions"]["scenario_095"]
    models = household["head_medicaid_eligible"]
    if problem == "extra":
        household["spouse_medicaid_eligible"] = {ASTRA: models["zero"].copy()}
    elif problem == "missing":
        del models[ASTRA]
    elif problem == "unknown":
        models["unknown"] = models.pop(ASTRA)
    elif problem == "truth":
        models[ASTRA]["groundTruth"] = 1
    else:
        models[ASTRA]["scored"] = False
    with pytest.raises(SystemExit, match="scenarioPredictions.*scenario_095"):
        check()


@pytest.mark.parametrize("problem", ["missing", "duplicate", "unknown", "changed"])
def test_astra_heatmap_refused(guarded_export, problem):
    check, _, exported = guarded_export
    row = variable_row(exported, "snap", ASTRA)
    if problem == "missing":
        exported["heatmap"].remove(row)
    elif problem == "duplicate":
        exported["heatmap"].append(row.copy())
    elif problem == "unknown":
        row["model"] = "unknown"
    else:
        row["score"] += 1
    with pytest.raises(SystemExit, match="heatmap"):
        check()


@pytest.mark.parametrize("condition", [None, "tools"])
def test_astra_wisconsin_heatmap_condition_refused(guarded_export, condition):
    check, _, exported = guarded_export
    row = variable_row(exported, WI_TAX, ASTRA)
    if condition is None:
        del row["condition"]
    else:
        row["condition"] = condition
    with pytest.raises(SystemExit, match="heatmap.*condition"):
        check()


@pytest.mark.parametrize(
    "model, field",
    [
        (ASTRA, "within1pct"),
        (ASTRA, "score"),
        (ASTRA, "within5pct"),
        (ASTRA, "within10pct"),
        (ASTRA, "thresholdScore"),
        (ASTRA, "mae"),
        ("zero", "within1pct"),
    ],
)
def test_stale_nj_heatmap_rate_refused(
    guarded_export, fixture_score_changes, monkeypatch, model, field
):
    check, scope, exported = guarded_export
    row = variable_row(exported, NJ_VAR, model)
    old = variable_row(scope, NJ_VAR, model)
    assert row[field] != old[field]
    if model == ASTRA and field == "within1pct":
        # A $1 prediction hits the old zero reference but misses $265.60.
        assert (old[field], row[field]) == (50, 0)
    if model != ASTRA:
        # Simulate the same stale rate in the scorer's expected changes.
        monkeypatch.delitem(fixture_score_changes.heatmap[model, NJ_VAR], field)
    row[field] = old[field]
    with pytest.raises(SystemExit, match=f"heatmap.*{NJ_VAR}.*{field}"):
        check()


@pytest.mark.parametrize("field", ["coverage", "mape", "accuracy"])
def test_astra_heatmap_additional_rate_refused(guarded_export, field):
    check, _, exported = guarded_export
    row = variable_row(exported, NJ_VAR, ASTRA)
    if field == "mape":
        # $55 against $100 and $1 against the upgraded credit, in percent.
        row[field] = 50 * (0.45 + 1 - 1 / d.UPGRADED_OUTPUTS[d.NJ_CREDIT])
        check()
    # Accuracy is undefined for an amount, even if set to the exact rate.
    row[field] = row["exact"] if field == "accuracy" else row[field] + 2e-9
    with pytest.raises(SystemExit, match=f"heatmap.*{NJ_VAR}.*{field}"):
        check()


def test_stale_refundable_credit_average_refused(guarded_export):
    check, scope, exported = guarded_export
    row = variable_row(exported, NJ_VAR)
    old = variable_row(scope, NJ_VAR)
    assert row["exact"] != old["exact"]
    row["exact"] = old["exact"]
    with pytest.raises(SystemExit, match=f"programStats.*{NJ_VAR}"):
        check()


@pytest.mark.parametrize(
    "variable", [WI_TAX, NJ_VAR, "snap", "person_medicaid_eligible"]
)
def test_program_stat_drift_refused(guarded_export, variable):
    check, scope, exported = guarded_export
    row = variable_row(exported, variable)
    old = variable_row(scope, variable)
    for field in row.keys() - {"variable"}:
        row[field] += 1
        old[field] += 1
        with pytest.raises(SystemExit, match=f"programStats.*{variable}"):
            check()
        row[field] -= 1
        old[field] -= 1


def test_stale_engine_refused(guarded_export):
    check, scope, exported = guarded_export
    exported["policyengineBundles"] = scope["policyengineBundles"]
    assert exported["policyengineBundles"]["us"]["model_version"] == "2.173.0"
    with pytest.raises(SystemExit, match="policyengineBundles"):
        check()


def test_base_reexport_rejects_any_incumbent_drift(guarded_export):
    check, scope, _ = guarded_export
    stats_row(scope, "zero")["score"] += 1e-12
    with pytest.raises(SystemExit, match="put back, incumbent modelStats drift"):
        check()


def test_rescoring_refuses_a_different_zero_roster(scoring_example, monkeypatch):
    monkeypatch.setattr(d, "NJ_ZERO_MODELS", {"positive"})
    with pytest.raises(SystemExit, match="New Jersey zero predictions"):
        d.score_changes(*scoring_example[:3])


def test_unaffected_incumbent_must_be_byte_identical(guarded_export):
    check, _, exported = guarded_export
    stats_row(exported, "unparsed")["within5pct"] += 1e-12
    with pytest.raises(SystemExit, match="unparsed.within5pct"):
        check()


def test_each_model_stat_must_match_independent_rescoring(guarded_export):
    check, _, exported = guarded_export
    for model in ("zero", "positive"):
        row = stats_row(exported, model)
        for field in (
            "exact",
            "within1pct",
            "within5pct",
            "within10pct",
            "score",
            "boundedScore",
            "outputGroupScore",
            "equalScore",
            "aggregateScore",
            "participationAccuracy",
            "amountAccuracy",
            "mae",
            "mape",
            "coverage",
        ):
            original = row[field]
            row[field] += 2e-9
            with pytest.raises(SystemExit, match=f"{model}.{field}"):
                check()
            row[field] = original
        row["extra"] = 1
        with pytest.raises(SystemExit, match=f"{model}.fields"):
            check()
        del row["extra"]
    stats_row(exported, "zero")["exact"] += 5e-10
    check()


def test_heatmap_and_cells_allow_only_scored_changes(guarded_export):
    check, _, exported = guarded_export
    predictions = exported["scenarioPredictions"]
    for model in ("zero", "positive", "unparsed"):
        row = next(
            r
            for r in exported["heatmap"]
            if r["model"] == model and r["variable"] == NJ_VAR
        )
        for target, name, fields in (
            (row, "heatmap", ("exact", "score", "nParsed", "thresholdScore")),
            (
                predictions["scenario_095"][NJ_VAR][model],
                "scenarioPredictions",
                ("exact", "groundTruth", "boundedScore", "within1pct"),
            ),
            (
                predictions["scenario_000"][NJ_VAR][model],
                "scenarioPredictions",
                ("score", "groundTruth"),
            ),
        ):
            for field in fields:
                old = target[field]
                target[field] += 1
                with pytest.raises(SystemExit, match=name):
                    check()
                target[field] = old
    predictions["scenario_095"][NJ_VAR]["positive"]["prediction"] = 0
    with pytest.raises(SystemExit, match="scenarioPredictions"):
        check()


def test_duplicate_heatmap_row_cannot_hide_drift(guarded_export):
    check, _, exported = guarded_export
    rows = exported["heatmap"]
    rows.insert(0, {**rows[0], "exact": -1})
    with pytest.raises(SystemExit, match="duplicate heatmap"):
        check()


def test_both_wisconsin_cases_stay_locked_to_the_incumbent_exact_fields(guarded_export):
    check, _, exported = guarded_export
    row = next(
        r
        for r in exported["heatmap"]
        if r["model"] == "zero" and r["variable"] == WI_TAX
    )
    for scenario in ("scenario_064", "scenario_091"):
        cell = exported["scenarioPredictions"][scenario][WI_TAX]["zero"]
        old = cell["exact"]
        cell["exact"] = 100 - old
        row["exact"] += 1
        with pytest.raises(SystemExit, match="heatmap.*scenarioPredictions"):
            check()
        cell["exact"] = old
        row["exact"] -= 1


@pytest.mark.parametrize("scenario", ["scenario_064", "scenario_091"])
def test_scorer_itself_must_never_flip_wisconsin(
    scoring_example, monkeypatch, scenario
):
    base, predictions, scenarios, *_ = scoring_example
    predictions = predictions.copy()
    selected = (predictions.scenario_id == scenario) & (predictions.model == "zero")
    old = base.loc[base.scenario_id == scenario, "value"].item()
    predictions.loc[selected, "prediction"] = old
    monkeypatch.setattr(d, "NJ_ZERO_MODELS", {"zero"})
    with pytest.raises(SystemExit, match=f"unexpected exact change on {scenario}"):
        d.score_changes(base, predictions, scenarios)


def test_ruled_restatement_preserves_decision_and_bound_verdict(tmp_path, monkeypatch):
    spec = d.load_spec()
    key = spec["restated_adjudications"][0]
    item = next(
        row
        for row in json.loads((ROOT / d.DECISIONS).read_text())["ruled_exclusions"]
        if d.spec_key(row) == d.spec_key(key)
    )
    spec["restated_adjudications"] = [key]
    monkeypatch.setattr(d, "load_spec", lambda: spec)
    monkeypatch.setattr(d, "judged_exclusions", lambda: [item])
    previous = {
        "country": "us",
        **key,
        "judge_model": "original",
        "judged_on_utc": "2026-12-01",
        "judge_failure_source": "llm_error",
        "judge_failure_subtype": "taxable_income_or_deductions",
        "judge_reference_suspect": False,
        "reasoning": "Original ruling",
        "excluded_from_scoring": False,
    }
    case = tmp_path / d.case_id(previous)
    case.mkdir()
    verdict = case / "verdict.json"
    d.write_json(
        verdict,
        {
            "case_failure_source": previous["judge_failure_source"],
            "case_failure_subtype": previous["judge_failure_subtype"],
        },
    )
    d.write_json(
        case / "verdict.meta.json",
        {
            "judge_model_requested": "original",
            "judged_at_utc": "2026-12-01T22:00:00Z",
            "verdict_sha256": d.digest(verdict),
        },
    )
    staged = d.exclusion_entry(item, case, previous, previous)
    monkeypatch.setattr(d, "base_adjudications", lambda: [previous])
    record = {"adjudications": [previous.copy()]}
    d.apply_ruled_exclusions(record, tmp_path)
    assert record["adjudications"] == [staged]
    for invalid in ([], [previous, previous]):
        with pytest.raises(SystemExit, match="complete restated base"):
            d.apply_ruled_exclusions({"adjudications": invalid}, tmp_path)

    def check(entries):
        d.verify_adjudication_changes([previous], entries, frozenset(), [], tmp_path)

    check([staged])
    assert staged["previous_adjudication"] == previous
    for field, wrong in (
        ("decision", "d4254"),
        ("previous_adjudication", {}),
        ("judge_model", "other"),
        ("excluded_from_scoring", False),
        ("reference_verdict", "confirmed"),
        ("reasoning", "Rewritten"),
    ):
        with pytest.raises(SystemExit):
            check([{**staged, field: wrong}])
    for invalid in ([], [staged, staged], [previous]):
        with pytest.raises(SystemExit):
            check(invalid)
    spec["restated_adjudications"] = []
    with pytest.raises(SystemExit, match="restatements"):
        check([staged])
    spec["restated_adjudications"] = [key]
    verdict.write_text("{}")
    with pytest.raises(SystemExit, match="sidecar"):
        check([staged])


def test_paper_counts_unchanged_ruled_outputs_and_only_two_scored_moves():
    from policybench.paper_results import engine_upgrades_from

    additions = json.loads((ROOT / d.DECISIONS).read_text())["ruled_exclusions"]
    revision = {
        "date": max(row["decided_on"] for row in additions),
        "kind": "engine_upgrade",
        "provenance": {"decisions_sha256": "a" * 64},
        "new_exclusions": additions,
        "changed": [
            {"scenario_id": sid, "variable": var, "regenerated": value, "previous": 0}
            for (sid, var), value in d.UPGRADED_OUTPUTS.items()
        ],
    }
    (upgrade,) = engine_upgrades_from([revision], additions)
    assert upgrade.new_exclusion_count == len(additions)
    assert len(upgrade.partition["new_exclusions"]) == 2
    assert upgrade.scored_change_count == 2
    for bad in (additions + additions[:1], [dict(additions[0], variable="unexpected")]):
        with pytest.raises(ValueError, match="inventory"):
            engine_upgrades_from([{**revision, "new_exclusions": bad}], additions)


def test_corrected_grid_rebuilds_failure_modes_and_denominators(
    tmp_path, monkeypatch, scoring_example
):
    """Exercise the 59-model guard on a small, wholly synthetic grid."""
    import pandas as pd

    from policybench.analysis import analyze_no_tools, build_dashboard_payload
    from policybench.reference_exclusions import split_reference

    base, _, scenarios, *_ = scoring_example
    base, scenarios = base.copy(), scenarios.copy()
    base.loc[len(base)] = [*d.LA_SNAP, 0.0]
    scenarios.loc[len(scenarios)] = {
        **scenarios.iloc[0].to_dict(),
        "scenario_id": "scenario_077",
        "state": "LA",
    }
    # The release leaves out these two households' one output, and a household with
    # nothing left to score stops the export.
    for sid in ("scenario_064", "scenario_091"):
        base.loc[len(base)] = [sid, "snap", 0.0]
    answers = []
    for i in range(59):
        for sid, var, truth in base.itertuples(index=False, name=None):
            prediction = round(truth)
            if (sid, var) == d.LA_SNAP:
                prediction = 0 if i < 54 else 10
            if (sid, var) == d.NJ_CREDIT:
                prediction = 0 if i < 49 else None if i == 58 else 10
            answers.append((sid, var, f"test-{i}", prediction))
    predictions = pd.DataFrame(answers, columns=[*d.KEY, "model", "prediction"])
    folder = tmp_path / "us"
    folder.mkdir()
    path = folder / "predictions.csv"
    predictions.to_csv(path, index=False)
    additions = [
        r
        for r in json.loads((ROOT / d.DECISIONS).read_text())["ruled_exclusions"]
        if d.spec_key(r) in d.UPGRADED_OUTPUTS
    ]
    assert len(additions) == 2
    monkeypatch.setattr(d, "BASE_OUTPUTS", len(base))
    monkeypatch.setattr(d, "RELEASE_SCORED", len(base) - len(additions))
    monkeypatch.setattr(d, "base_exclusion_record", lambda: {"exclusions": []})
    monkeypatch.setattr(d, "expected_exclusions", lambda _, records: records)
    blobs = {
        d.CSV_NAME: base.to_csv(index=False).encode(),
        "scenarios.csv": scenarios.to_csv(index=False).encode(),
    }
    monkeypatch.setattr(d, "base_commit_blob", lambda name: blobs[name.name])

    def payload(grid, exclusions):
        scored, excluded = split_reference(grid, exclusions)
        return build_dashboard_payload(
            scored,
            predictions,
            analyze_no_tools(scored, predictions, scenarios=scenarios),
            scenarios,
            policyengine_bundles={"us": {"model_version": "test"}},
            excluded_reference=excluded,
            reference_exclusions=exclusions,
        )

    restored = payload(base, [])
    upgraded = base.copy()
    for (sid, var), value in d.UPGRADED_OUTPUTS.items():
        upgraded.loc[(base.scenario_id == sid) & (base.variable == var), "value"] = (
            value
        )
    current = payload(upgraded, additions)

    # The board contract tests exercise the independent release rankings.
    monkeypatch.setattr(d, "require_score_table", lambda stats, additions: None)

    def check():
        d.verify_new_grid(tmp_path, current, restored, additions)

    check()
    # Keep saved and displayed answers in sync so only the hit transition fails.
    for (sid, var), model, wrong in (
        (d.LA_SNAP, "test-0", 2),
        (d.NJ_CREDIT, "test-0", 2),
        (d.LA_SNAP, "test-55", d.UPGRADED_OUTPUTS[d.LA_SNAP]),
        (d.NJ_CREDIT, "test-55", round(d.UPGRADED_OUTPUTS[d.NJ_CREDIT])),
    ):
        altered = predictions.copy()
        selected = (
            (altered.scenario_id == sid)
            & (altered.variable == var)
            & (altered.model == model)
        )
        altered.loc[selected, "prediction"] = wrong
        altered.to_csv(path, index=False)
        with monkeypatch.context() as patch:
            for grid in (restored, current):
                cell = grid["scenarioPredictions"][sid][var][model]
                patch.setitem(cell, "prediction", wrong)
            with pytest.raises(SystemExit, match=f"{sid} unexpected hit transition"):
                check()
    predictions.to_csv(path, index=False)
    current["modelStats"][0]["n"] += 1
    with pytest.raises(SystemExit, match="independent scoring"):
        check()
    current["modelStats"][0]["n"] -= 1
    current["failureModes"] = restored["failureModes"]
    with pytest.raises(SystemExit, match="failureModes"):
        check()
    predictions.iloc[:-1].to_csv(path, index=False)
    with pytest.raises(SystemExit, match="incomplete or duplicate"):
        check()


def test_judge_step_refuses_after_valid_pins(tmp_path, monkeypatch):
    pins = dict.fromkeys(d.release_pins(), "a" * 64)
    monkeypatch.setattr(d, "release_pins", lambda: pins)
    stage = tmp_path / "stage"
    with pytest.raises(SystemExit, match="Judging is spent"):
        d.main(["--step", "judge", "--stage-dir", str(stage)])
    assert not stage.exists()


@pytest.mark.parametrize("ruling", ["d4418", "d4254", "d4067"])
@pytest.mark.parametrize("change", ["missing", "altered"])
def test_load_spec_requires_ruling_key(tmp_path, monkeypatch, ruling, change):
    spec = d.load_spec()
    if change == "missing":
        del spec["rulings"][ruling]
    else:
        spec["rulings"][ruling] = "Max (00000000)"
    path = tmp_path / "spec.json"
    d.write_json(path, spec)
    monkeypatch.setattr(d, "SPEC_PATH", path)
    with pytest.raises(SystemExit, match="ruling authority"):
        d.load_spec()


def test_rescoring_refuses_a_different_louisiana_roster(monkeypatch):
    import pandas as pd

    monkeypatch.setattr(d, "UPGRADED_OUTPUTS", {d.LA_SNAP: 288.0})
    reference = pd.DataFrame([(*d.LA_SNAP, 0.0)], columns=[*d.KEY, "value"])
    predictions = pd.DataFrame(
        [(*d.LA_SNAP, f"m{i}", 0 if i < 52 else 2) for i in range(d.BASE_MODELS)],
        columns=[*d.KEY, "model", "prediction"],
    )
    with pytest.raises(SystemExit, match="Louisiana hit roster changed"):
        d.score_changes(reference, predictions, None)


def test_ruled_cases_match_published_restatements(monkeypatch):
    from policybench.adjudications import NO_VERDICT_KEYS

    catalog = json.loads((ROOT / d.DECISIONS).read_text())["ruled_exclusions"]
    monkeypatch.setattr(d, "ruled_exclusions", lambda: catalog)
    before = {d.case_id(item): item for item in d.base_adjudications()}
    cases = d.ruled_cases_by_id(before)
    assert {d.spec_key(item) for item in cases.values()} == (
        set(map(d.spec_key, catalog)) - NO_VERDICT_KEYS
    )
    before.pop(min(before.keys() & cases.keys()))
    with pytest.raises(SystemExit, match="ruled restatements"):
        d.ruled_cases_by_id(before)


def test_clone_or_copy_isolates_writes_and_overwrites_safely(tmp_path):
    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_text("original")
    d.clone_or_copy(src, dst)
    assert dst.read_text() == "original"
    dst.write_text("mutated")
    assert src.read_text() == "original"
    # Overwriting an existing destination replaces it without touching src.
    d.clone_or_copy(src, dst)
    assert dst.read_text() == "original"
    # Same-file guard refuses to unlink the source.
    with pytest.raises(Exception):
        d.clone_or_copy(src, src)
    assert src.read_text() == "original"
