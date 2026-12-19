"""Check the IRA deduction for scenario_120 on the December 18 draft engine.

Run from the checkout root with PYTHONPATH pointing there and the same
environment as build_references_upgrade.py.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.metadata
import io
import json
from pathlib import Path

import build_references_upgrade as builder
import pandas as pd
from policyengine_us import Simulation

from policybench.scenarios import scenario_from_dict

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent
ROOT = AUDIT.parents[1]
PREV_COMPUTED = (
    ROOT / "reference_audit/2026-12-06-engine-upgrade/reference-build/computed.csv"
)
EXPECTED_ENGINE = builder.engine_number(
    json.loads((AUDIT / "draft_actions.json").read_text())["engine"]
)
DEFAULT_OUT = AUDIT / f"evidence/pe{EXPECTED_ENGINE}_defect_check.json"
YEAR = builder.YEAR


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compute_scenario_120() -> dict:
    version = importlib.metadata.version("policyengine-us")
    if version != EXPECTED_ENGINE:
        raise SystemExit(
            f"expected policyengine-us {EXPECTED_ENGINE}, installed {version}"
        )
    base = builder.load_base()
    previous = builder.engine_number(builder.previous_engine(base.meta)).replace(
        ".", "_"
    )
    builder.fix_module_pins(base.meta, builder.FIXES)
    builder.harness_pin()
    sweep = builder.load_module("upgrade_sweep_harness", builder.HARNESS)
    reform = builder.ported_reform(builder.FIXES)
    scenarios = pd.read_csv(io.StringIO(base.scenarios_csv), dtype={"scenario_id": str})
    row = scenarios.loc[scenarios["scenario_id"] == "scenario_120"].iloc[0]
    scenario = scenario_from_dict(json.loads(row["scenario_json"]))
    situation = sweep.build_situation(scenario)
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
        "builder_sha256": sha256(Path(builder.__file__)),
        "base_commit": builder.BASE_COMMIT,
        "conventions": f"{builder.FIXES_REL}/{builder.FIX_ENTRY}.py",
        "conventions_sha256": sha256(builder.FIXES / f"{builder.FIX_ENTRY}.py"),
        "note": (
            "The household contributes to a workplace 401(k) and a traditional IRA. "
            "Check that it still receives no IRA deduction at its high AGI. "
            "Track NIIT separately from this defect."
        ),
        "items": [
            {
                "scenario_id": "scenario_120",
                "variable": "federal_income_tax_before_refundable_credits",
                "root_cause": "r02_ira_219g",
                "defect_present": False,
                "engine_value": tax_before_ref,
                f"previous_engine_value_{previous}": prev_val,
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
    with args.out.open("x") as output:
        output.write(json.dumps(payload, indent=2, allow_nan=False) + "\n")
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
