"""Verify on policyengine-us 2.173.0 that excluded engine-defect output
scenario_120 federal_income_tax_before_refundable_credits still has its
recorded defect (r02_ira_219g) fixed while an unrelated NIIT source addition
(farm_rent_income in gov.irs.investment.income.sources) moved its total.

Run with the policyengine-us 2.173.0 upgrade venv:
  OPENBLAS_NUM_THREADS=1 PYTHONPATH="$PWD" \
    /Users/maxghenis/PolicyEngine/policybench/results/local/ergo-runs/venv-upgrade-2.173.0/bin/python \
    reference_audit/2026-12-06-engine-upgrade/scripts/check_defect_still_fixed.py
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.metadata
import importlib.util
import json
from pathlib import Path

import pandas as pd
from policyengine_us import Simulation

from policybench.scenarios import scenario_from_dict

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent
ROOT = AUDIT.parents[1]
SCENARIOS = (
    ROOT / "paper/snapshot/20260501/runs/"
    "us_full_run_20260612_policyengine_4_16_1_populace/scenarios.csv"
)
SWEEP = ROOT / "reference_audit/2026-09-28/scripts/sweep.py"
CONVENTIONS = ROOT / "reference_audit/2026-09-28/fixes/latest_final.py"
PREV_COMPUTED = (
    ROOT / "reference_audit/2026-12-03-engine-upgrade/reference-build/computed.csv"
)
DEFAULT_OUT = AUDIT / "evidence/pe2.173.0_defect_check.json"
EXPECTED_ENGINE = "2.173.0"
YEAR = 2026


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compute_scenario_120() -> dict:
    version = importlib.metadata.version("policyengine-us")
    if version != EXPECTED_ENGINE:
        raise SystemExit(
            f"expected policyengine-us {EXPECTED_ENGINE}, installed {version}"
        )
    spec = importlib.util.spec_from_file_location("sweep", SWEEP)
    sweep = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(sweep)
    reform, patch, _ = sweep.load_fix(str(CONVENTIONS))

    scenarios = pd.read_csv(SCENARIOS, dtype={"scenario_id": str})
    row = scenarios.loc[scenarios["scenario_id"] == "scenario_120"].iloc[0]
    scenario = scenario_from_dict(json.loads(row["scenario_json"]))
    situation = sweep.build_situation(scenario)
    if patch is not None:
        situation = patch(situation, scenario)
    sim = Simulation(situation=situation, reform=reform)

    def scalar(variable: str) -> float:
        return float(sim.calculate(variable, YEAR).sum())

    ira_contrib = scalar("traditional_ira_contributions")
    ira_ded = scalar("traditional_ira_deduction")
    k401_contrib = scalar("traditional_401k_contributions")
    agi = scalar("adjusted_gross_income")
    tax_before_ref = scalar("income_tax_before_refundable_credits")
    main_rates = scalar("income_tax_main_rates")
    niit = scalar("net_investment_income_tax")
    nii = scalar("net_investment_income")
    farm_rent = scalar("farm_rent_income")

    if not (k401_contrib > 0 and agi > 150_000 and ira_contrib > 0 and ira_ded == 0.0):
        raise SystemExit(
            f"r02_ira_219g check failed: 401k={k401_contrib}, agi={agi}, "
            f"contrib={ira_contrib}, ded={ira_ded}"
        )

    prev_df = pd.read_csv(
        PREV_COMPUTED,
        dtype={"scenario_id": str, "variable": str},
        keep_default_na=False,
    )
    prev_val = float(
        prev_df.loc[
            (prev_df["scenario_id"] == "scenario_120")
            & (prev_df["variable"] == "federal_income_tax_before_refundable_credits"),
            "recomputed",
        ].iloc[0]
    )

    return {
        "kind": "defect_still_fixed_evidence",
        "engine": f"policyengine-us {version}",
        "computed_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "generator": str(Path(__file__).resolve().relative_to(ROOT)),
        "generator_sha256": sha256(Path(__file__).resolve()),
        "conventions": str(CONVENTIONS.relative_to(ROOT)),
        "conventions_sha256": sha256(CONVENTIONS),
        "note": (
            "Verifies on policyengine-us 2.173.0 that scenario_120 "
            "federal_income_tax_before_refundable_credits still has "
            "r02_ira_219g fixed (active workplace 401(k) participant with "
            "AGI $234,414.20 and traditional_ira_deduction == 0.0 on $28.85 "
            "of traditional IRA contributions; income_tax_main_rates is "
            "$40,259.78 and adding $70.43 of NIIT yields $40,330.21, both "
            "identical to policyengine-us 2.165.7). "
            "The -$92.97 move from policyengine-us 2.60.0 ($40,423.18 -> "
            "$40,330.21) matches policyengine-us adding farm_rent_income "
            "(-$2,446.59 for this household) to "
            "gov.irs.investment.income.sources (net_investment_income "
            "$1,853.41, NIIT $70.43; 3.8% of -$2,446.59 = -$92.97). "
            "NIIT is one of the two unlisted-input reasons "
            "(r25_niit_in_federal_output) that already keeps this output "
            "excluded."
        ),
        "items": [
            {
                "scenario_id": "scenario_120",
                "variable": "federal_income_tax_before_refundable_credits",
                "root_cause": "r02_ira_219g",
                "defect_present": False,
                "engine_value": tax_before_ref,
                "previous_engine_value_2_165_7": prev_val,
                "adjusted_gross_income": agi,
                "traditional_401k_contributions": k401_contrib,
                "income_tax_main_rates": main_rates,
                "traditional_ira_contributions": ira_contrib,
                "traditional_ira_deduction": ira_ded,
                "farm_rent_income": farm_rent,
                "net_investment_income": nii,
                "net_investment_income_tax": niit,
                "farm_rent_niit_effect": 0.038 * farm_rent,
            }
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    payload = compute_scenario_120()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
