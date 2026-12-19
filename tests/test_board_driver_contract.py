"""Offline board contracts, runnable without loading a model or simulation."""

import json
import runpy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import finish_gpt63astra as driver  # noqa: E402


class BoardContracts(unittest.TestCase):
    def setUp(self):
        self.catalog = json.loads((ROOT / driver.DECISIONS).read_text())
        self.records = self.catalog["ruled_exclusions"]

    def test_approved_keys_and_values(self):
        moves = {
            ("scenario_077", "snap"): 288,
            ("scenario_095", "state_refundable_credits"): 265.6000061035156,
        }
        excluded = set(map(driver.spec_key, self.records))
        self.assertEqual(len(excluded), len(self.records))
        self.assertEqual(
            {k: v for k, v in driver.UPGRADED_OUTPUTS.items() if k not in excluded},
            moves,
        )
        self.assertEqual(driver.RELEASE_SCORED, 1984 - 50 - len(excluded))
        self.assertEqual(driver.RELEASE_SCORED * 59, (1934 - len(excluded)) * 59)
        self.assertEqual(driver.BASE_OUTPUTS * driver.BOARD_MODELS, 117056)

    def test_two_independent_tables_and_changed_winner(self):
        mandatory = [
            r
            for r in self.records
            if r["decision"] == "d4418" and r["mechanism"] != "ca_employee_expenses"
        ]
        ca = {
            "scenario_id": "scenario_022",
            "variable": "state_income_tax_before_refundable_credits",
        }
        models = ["gemini-4-hydrogen", "gpt-6-sol", "gpt-6.2-astra", "gpt-6.3-astra"]
        for extra, percentages in (
            ([], [98.1151, 98.1035, 97.8961, 97.8225]),
            ([ca], [98.1761, 98.1819, 97.9746, 97.9009]),
        ):
            stats = [
                dict(model=m, exact=x, score=0) for m, x in zip(models, percentages)
            ]
            driver.require_score_table(stats, mandatory + extra)
            with self.assertRaises(SystemExit):
                driver.require_score_table(
                    stats, mandatory if extra else mandatory + [ca]
                )
            stats[-1]["exact"] += 0.0001
            with self.assertRaises(SystemExit):
                driver.require_score_table(stats, mandatory + extra)

    def test_no_ranking_without_an_exact_exclusion_digest(self):
        other = dict(self.records[0], scenario_id="scenario_999")
        for changed in (self.records + [other], [other, *self.records[1:]]):
            with self.assertRaisesRegex(
                SystemExit, "expected-score table.*" + driver.exclusion_digest(changed)
            ):
                driver.require_score_table([], changed)
        with self.assertRaisesRegex(SystemExit, "duplicate key"):
            driver.require_score_table([], self.records + self.records[:1])
        self.assertEqual(
            driver.exclusion_digest(self.records),
            driver.exclusion_digest(self.records[::-1]),
        )

    def test_group_weights_split_then_renormalize(self):
        def cell(value, scored=True):
            return {"m": {"scored": scored, "groundTruth": 0, "prediction": value}}

        flag = "person_medicaid_eligible"
        grid = {
            "a": {
                "head_medicaid_eligible": cell(1),
                "spouse_medicaid_eligible": cell(0),
                "child1_medicaid_eligible": cell(1, False),
                "snap": cell(1),
            },
            "b": {"head_medicaid_eligible": cell(0, False), "snap": cell(None)},
        }
        country = {
            "globalWeights": {"household": {flag: 0.8, "snap": 0.2}},
            "programStats": [{"variable": flag, "accuracy": 50}],
            "scenarioPredictions": grid,
        }
        # A has half its remaining people correct plus a $1 tolerance hit.
        # B's only retained group is an unparsed miss. Both count equally.
        row = {"model": "m", **dict.fromkeys(driver.HIT_COLUMNS, 30.0)}
        country["modelStats"] = [row]
        groups = driver.scored_output_groups(country)
        driver.require_exact_changes(country, country, country, groups)
        for field in driver.HIT_COLUMNS:
            row[field] = 25.0
            with self.assertRaises(SystemExit):
                driver.require_exact_changes(country, country, country, groups)
            row[field] = 30.0

    def test_scoring_status_and_mechanism_are_both_required(self):
        entry = self.records[0]
        sid, var = driver.spec_key(entry)

        def country(cell):
            return {
                "scenarioPredictions": {sid: {var: {"m": cell}}},
                "heatmap": [],
                "globalWeights": {"household": {}},
            }

        base = {"groundTruth": entry["frozen_value"], "prediction": 0, "scored": True}
        current = dict(
            base,
            scored=False,
            excludedReason=entry["reason_code"],
            excludedInput=entry["unlisted_input"],
        )

        def check(cell):
            driver.require_output_grid(
                country(cell), country(base), {"m"}, upgraded=True, additions=[entry]
            )

        check(current)
        for field, wrong in (
            ("scored", True),
            ("excludedReason", "wrong"),
            ("excludedInput", "wrong"),
            ("prediction", 1),
        ):
            with self.assertRaises(SystemExit):
                check({**current, field: wrong})

    def test_historical_tail_and_record_order(self):
        prior = [dict(scenario_id="old", variable=str(j)) for j in range(49)]
        prior.append(
            dict(scenario_id="scenario_023", variable="head_medicaid_eligible")
        )
        all_records = driver.expected_exclusions({"exclusions": prior}, self.records)
        self.assertEqual(all_records, prior[:-1] + self.records + prior[-1:])
        with self.assertRaises(SystemExit):
            driver.expected_exclusions({"exclusions": prior[::-1]}, self.records)

    def test_evidence_is_bound_to_v2(self):
        evidence = json.loads((ROOT / driver.GRID_EVIDENCE).read_text())
        self.assertEqual(
            [item["correct_models"] for item in evidence], [59, 59, 58, 59]
        )
        driver.verify_grid_evidence(evidence)
        for key in ("decision", "grid_sha256", "decided_by", "judge_model"):
            with self.assertRaises(SystemExit):
                driver.verify_grid_evidence(
                    [{**evidence[0], key: "wrong"}, *evidence[1:]]
                )

    def test_publication_refresh_must_change_only_the_timing_record(self):
        pins = runpy.run_path(
            str(ROOT / driver.REFERENCE_AUDIT / "scripts/pin_release.py")
        )
        refresh = pins["check_refresh"]
        old = {key: "a" * 64 for key in driver.release_pins()}
        new = {**old, pins["TIMING"]: "b" * 64}
        refresh(old, new)
        with self.assertRaises(SystemExit):
            refresh(old, old)
        for key in old.keys() - {pins["TIMING"]}:
            with self.assertRaises(SystemExit):
                refresh(old, {**new, key: "c" * 64})

    def test_dates_and_ruling_ids(self):
        spec = driver.load_spec()
        self.assertGreaterEqual(len(spec["restated_adjudications"]), 10)
        self.assertEqual(
            {i["scenario_id"] for i in driver.triage_items(spec)},
            {"scenario_045", "scenario_067"},
        )
        self.assertEqual(self.catalog["authority"]["d4418"]["key"], "3becd14d")
        self.assertEqual(self.catalog["authority"]["d4254"]["key"], "5a3402ee")
        spec["triage_adjudications"].append(spec["triage_adjudications"][0])
        with self.assertRaises(SystemExit):
            driver.triage_items(spec)


if __name__ == "__main__":
    unittest.main()
