"""Check that an engine defect the engine has since fixed is still fixed.

Some outputs left the score for an engine defect and stay out for a second reason,
an input the prompt does not state. Their recheck notes say the engine now applies
the law. This checks that on the build's engine, for every such record:

- the build's value for the output is the one the previous engine gave, or a
  correction in rulings.json names the value it gives now. The output's item then
  holds that ruling (ruled_move);
- where a household's own figures show the rule at work (RULES below), the engine
  computes them, and they show the rule applied.

Run from the checkout root under the build's engine, after the build:

  PYTHONPATH=<checkout> <venv with that engine>/bin/python \\
    check_defect_still_fixed.py --build <out-dir> [--out <json>]
"""

from __future__ import annotations

import argparse
import datetime
import importlib.metadata
import importlib.util
import io
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent
CHECKED_REFORM = AUDIT / "fixes/checked_reform.py"


def load_builder():
    """The builder, whose reform checks the parameter tree (checked_reform.py)."""
    path = HERE / "build_references_upgrade.py"
    spec = importlib.util.spec_from_file_location("checked_reform", CHECKED_REFORM)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.load_builder("references_for_defects", path)


builder = load_builder()
# As it was when the builder was loaded: an engine run takes minutes.
CHECKED_REFORM_SHA256 = builder.sha256(CHECKED_REFORM)
key_of = builder.key_of

# By root cause: the figures that show the rule, and the test they must pass. The
# household pays into a traditional IRA and defers wages into a workplace plan. Its
# income is above every 2026 phase-out range, so it may deduct nothing.
RULES = {
    "r02_ira_219g": (
        (
            "traditional_ira_contributions",
            "traditional_ira_deduction",
            "traditional_401k_contributions",
            "traditional_403b_contributions",
            "adjusted_gross_income",
        ),
        lambda f: (
            f["traditional_ira_contributions"] > 0
            and f["traditional_401k_contributions"]
            + f["traditional_403b_contributions"]
            > 0
            and f["adjusted_gross_income"] > 150_000
            and f["traditional_ira_deduction"] == 0
        ),
    ),
}


def defect_records(base) -> list[dict]:
    return [
        record
        for record in base.exclusions["exclusions"]
        if record["reason_code"] == builder.drops.ENGINE_DEFECT
    ]


def ruled_move(k, item: dict | None, value: float) -> dict | None:
    """The ruling behind a correction that names ``value`` as the engine's, to the
    cent, or None. A correction from the engine names it as the new reference."""
    if item is None:
        return None
    named = item.get("engine_value", item["new"])
    if not builder.same_to_the_cent(k[1], named, value):
        return None
    return {
        "decision": item["decision"],
        "source": item["source"],
        "engine_value": named,
        "reference": item["new"],
    }


def check_items(
    records: list[dict],
    previous: dict,
    computed: dict,
    figures: dict,
    engine: str,
    corrected: list[dict],
) -> tuple[list[dict], list[str]]:
    """One evidence item per record, and what is wrong. ``figures`` holds the
    computed figures by household and root cause, and ``corrected`` is rulings.json's
    list. ``defect_present`` is false only where a household's own figures show the
    rule at work, and null where no figure can say. A ruling accepts a moved value
    and never a defect the figures show. Pure."""
    rulings = {key_of(item): item for item in corrected}
    items, problems = [], []
    for record in records:
        k = key_of(record)
        found = figures.get((k[0], record["root_cause"]))
        went = builder.drops.moved(k[1], previous[k], computed[k])
        ruled = ruled_move(k, rulings.get(k), computed[k]) if went else None
        if went and ruled is None:
            problems.append(
                f"{k}: the engine value went from {previous[k]!r} to {computed[k]!r}, "
                "and no correction in rulings.json gives that as the engine's value"
            )
        fixed = None if found is None else RULES[record["root_cause"]][1](found)
        if fixed is False:
            problems.append(
                f"{k}: on {engine} the figures don't show {record['root_cause']} "
                f"fixed: {found}"
            )
        items.append(
            {
                "scenario_id": k[0],
                "variable": k[1],
                "root_cause": record["root_cause"],
                "defect_present": None if fixed is None else not fixed,
                "decided_value": record["frozen_value"],
                "corrected_value_when_decided": record["alternative_value"],
                "previous_engine_value": previous[k],
                "engine_value": computed[k],
                "ruled_move": ruled,
                "figures": found,
            }
        )
    return items, problems


def compute_figures(base, records: list[dict]) -> dict:
    """Each household's figures for its root cause's rule, on this engine."""
    import pandas as pd
    from policyengine_us import CountryTaxBenefitSystem, Simulation

    from policybench.scenarios import scenario_from_dict

    builder.fix_module_pins(base.meta, builder.FIXES)
    builder.harness_pin()
    harness = builder.load_module("upgrade_sweep_harness", builder.HARNESS)
    system = CountryTaxBenefitSystem(reform=builder.ported_reform(builder.FIXES))
    rows = pd.read_csv(io.StringIO(base.scenarios_csv)).set_index("scenario_id")
    figures = {}
    for record in records:
        household, cause = record["scenario_id"], record["root_cause"]
        if cause not in RULES:
            continue
        scenario = scenario_from_dict(json.loads(rows.loc[household, "scenario_json"]))
        sim = Simulation(
            tax_benefit_system=system, situation=harness.build_situation(scenario)
        )
        figures[household, cause] = {
            name: float(sim.calculate(name, builder.YEAR).sum())
            for name in RULES[cause][0]
        }
    return figures


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    facts = builder.FACTS
    installed = importlib.metadata.version("policyengine-us")
    if installed != facts.engine_version:
        raise builder.Refusal(f"need {facts.engine}, have policyengine-us {installed}")
    meta = json.loads((args.build / "reference_outputs.csv.meta.json").read_text())
    upgrade = builder.last_upgrade(meta)
    if upgrade["engine_version"] != facts.engine:
        raise builder.Refusal(f"{args.build} isn't on {facts.engine}")
    rulings, digest = builder.drops.read_input("rulings.json", AUDIT)
    if upgrade["provenance"]["decisions_sha256"] != digest:
        raise builder.Refusal(f"rulings.json isn't the one {args.build} was built on")
    base = builder.load_base()
    records = defect_records(base)
    items, problems = check_items(
        records,
        base.previous,
        builder.drops.read_grid(args.build / "computed.csv"),
        compute_figures(base, records),
        facts.engine,
        rulings["corrected"],
    )
    if problems:
        raise builder.Refusal("a fixed defect may be back:\n  " + "\n  ".join(problems))
    out = args.out or AUDIT / f"evidence/pe{facts.engine_version}_defect_check.json"
    payload = {
        "kind": "defect_still_fixed_evidence",
        **({"rehearsal": True} if facts.rehearsal else {}),
        "engine": facts.engine,
        "previous_engine": builder.previous_engine(base.meta),
        "computed_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "generator": f"{builder.AUDIT_REL}/scripts/{Path(__file__).name}",
        "generator_sha256": builder.sha256(Path(__file__)),
        "builder_sha256": builder.sha256(Path(builder.__file__)),
        "checked_reform_sha256": CHECKED_REFORM_SHA256,
        "base_commit": builder.BASE_COMMIT,
        # The entry module that sets the September conventions, then every fix module
        # the figures were computed with, the ones this upgrade adds included.
        "conventions": f"{builder.FIXES_REL}/{builder.FIX_ENTRY}.py",
        "conventions_sha256": builder.sha256(builder.FIXES / f"{builder.FIX_ENTRY}.py"),
        "fix_modules": builder.fix_module_pins(base.meta, builder.FIXES),
        "computed_csv_sha256": builder.sha256(args.build / "computed.csv"),
        "items": items,
    }
    builder.drops.write_new(out, builder.drops.dump(payload))


if __name__ == "__main__":
    main()
