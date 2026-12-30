"""Draw into a fresh directory outside git. Exclusions are one ID per line."""

import argparse
import hashlib
import json
import logging
import os
import random
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from importlib.metadata import version
from pathlib import Path

import pandas as pd

from policybench.answers_v2 import ANSWERS, asked, values
from policybench.draw_v2 import (
    ALIASES,
    ASSUMPTIONS,
    REASONS,
    LeftOut,
    _id,
    choose,
    load_assumptions,
    names,
    record,
)
from policybench.engine_situation_v2 import situation
from policybench.fact_spec_v2 import units
from policybench.household_facts_v2 import FACTS, engine_inputs
from policybench.prompt_contract_v2 import canonical_household
from policybench.question_v2 import text

PART_B = "medicare_part_b_premium"
STATE_TAX = "state_income_tax_before_refundable_credits"


def growth(column, year):
    from policyengine_core.parameters import get_parameter
    from policyengine_core.periods import period
    from policyengine_core.simulations._input_periods import _uprating_index_value
    from policyengine_us.system import system

    if column == "health_savings_account_deposits":
        column = "health_savings_account_ald_person"
    var = system.variables[column]
    if not var.uprating:
        return 1
    index = get_parameter(system.parameters, var.uprating)
    before = _uprating_index_value(index, period(year).start)
    after = _uprating_index_value(index, period(2026).start)
    return 1 if after is None or not before else after / before


def households(path, year, excluded, selected=None):
    money = {s.name for s in FACTS if s.kind == "money"}
    money.discard("medical_supplies")  # Always zero, no engine input.
    money.update(ALIASES[k] for k in ALIASES if k in money)
    money.add("spm_unit_pre_subsidy_childcare_expenses")
    with pd.HDFStore(path, mode="r") as store:
        tables = {}
        for entity in ("person", "household", "tax_unit", "spm_unit"):
            df = store[entity]
            key = entity + "_id"
            if key not in df and df.index.name == key:
                df = df.reset_index()
            if year != 2026:
                for col in money.intersection(df):
                    df[col] = df[col] * growth(col, year)
            tables[entity] = df
    people = tables["person"]
    for entity in ("tax_unit", "spm_unit"):
        key = entity + "_id"
        table = tables[entity]
        if "household_id" not in table:
            links = people[["person_household_id", "person_" + key]].drop_duplicates()
            links.columns = ["household_id", key]
            table = table.merge(links, on=key, validate="one_to_one")
        tables[entity] = table.groupby("household_id")
    groups = people.groupby("person_household_id")
    homes = tables["household"].set_index("household_id", drop=False)
    if not homes.index.is_unique:
        raise ValueError("Duplicate household ID")

    def clean(row):
        return {
            k: v.decode() if isinstance(v, bytes) else v
            for k, v in row.items()
            if pd.notna(v)
        }

    def members(group, key):
        return [clean(r) for r in group.get_group(key).to_dict("records")]

    for key in sorted(homes.index):
        if _id(key) in excluded or (selected is not None and _id(key) not in selected):
            continue
        yield {
            "household": clean(homes.loc[[key]].to_dict("records")[0]),
            "person": members(groups, key),
            "tax_unit": members(tables["tax_unit"], key),
            "spm_unit": members(tables["spm_unit"], key),
        }


def simulation(h, estimate=False):
    from policyengine_us import Simulation
    from policyengine_us.system import system

    inputs = engine_inputs(h)
    if estimate:
        inputs = {key: v for key, v in inputs.items() if key[2] != PART_B}
    return Simulation(situation=situation(h, inputs, system.variables))


def estimates():
    cache = {}

    def calculate(h, members, variable, groups):
        if variable not in cache:
            cache[variable] = simulation(h, variable == PART_B).calculate(
                variable, h.year
            )
        return cache[variable][groups.index(members)]

    return {
        PART_B: lambda h, m: calculate(h, m, PART_B, units(h, "person")),
        "state_income_tax": lambda h, m: calculate(
            h, m, STATE_TAX, units(h, "tax_unit")
        ),
    }


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def candidate(rows, assumed, seed):
    # Replay just the winners instead of retaining every complete record.
    rng = random.Random(f"{seed}/{_id(rows['household']['household_id'])}")
    h = record(rows, assumed | estimates(), rng)
    first = names(h, rng)
    answers = values(h, first, simulation(h))
    # Recheck against the final answer in case withholding changed the tax.
    paid = sum(
        h.facts["tax_unit", m, "state_withheld_income_tax"].value
        for m in units(h, "tax_unit")
    )
    if paid == answers["state_income_tax"]:
        raise LeftOut("check", "Withholding reveals the final state income tax.")
    return h, first, answers


def draw(args, assumed):
    floors = {
        q.name: assumed["floors"].get(q.name, assumed["floors"].get("default", 0))
        for q in ANSWERS
    }
    common = {
        "versions": {
            k: version(k)
            for k in (
                "policybench",
                "policyengine-us",
                "policyengine-core",
                "pandas",
                "numpy",
                "tables",
            )
        },
        "national_sha256": digest(args.file),
        "assumptions_sha256": digest(args.assumptions),
        "source_year": args.year,
        "floors": floors,
        "states": assumed["states"],
    }
    excluded = set(args.exclude.read_text().split())
    counts = {}
    for label, seed, size in (
        ("public", args.public_seed, args.public_size),
        ("secret", args.secret_seed, args.secret_size),
    ):
        rng = random.Random(seed)
        rejected = Counter(dict.fromkeys(REASONS, 0))
        pool = {}
        for rows in households(args.file, args.year, excluded):
            try:
                h, first, answers = candidate(rows, assumed, seed)
            except LeftOut as error:
                rejected[error.reason] += 1
                continue
            hits = {q.name for k, (q, _, _) in asked(h, first).items() if answers[k]}
            pool[h.id] = {"state": h.state, **dict.fromkeys(hits, True)}
        selected = choose(pool, floors, size, assumed["states"], rng)
        homes = {}
        for rows in households(args.file, args.year, excluded, set(selected)):
            h, first, answers = candidate(rows, assumed, seed)
            homes[h.id] = h, first, answers
        excluded.update(selected)
        manifest = common | {
            "seed": seed,
            "left_out": rejected,
            "nonzero": {q: sum(bool(pool[i].get(q)) for i in selected) for q in floors},
        }
        if label == "secret":
            manifest["public_seed"] = args.public_seed
        records = []
        for i in selected:
            h, first, answers = homes[i]
            records.append(
                {
                    "record": canonical_household(h),
                    "names": first,
                    "text": text(h, first),
                    "answers": answers,
                }
            )
        folder = args.output / label
        folder.mkdir(mode=0o700)
        with (folder / "homes.json").open("x") as stream:
            json.dump(
                {"manifest": manifest, "homes": records},
                stream,
                default=str,
                allow_nan=False,
            )
        counts[label] = len(selected)
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--assumptions", type=Path, default=ASSUMPTIONS)
    parser.add_argument("--exclude", type=Path, required=True)
    parser.add_argument("--year", type=int, required=True)
    for label in ("public", "secret"):
        parser.add_argument(f"--{label}-seed", type=int, required=True)
        parser.add_argument(f"--{label}-size", type=int, required=True)
    args = parser.parse_args(argv)
    for path in (args.file, args.exclude, args.assumptions):
        if not path.is_file():
            parser.error("missing input file")
    root = args.output.resolve()
    for parent in (root, *root.parents):
        if (parent / ".git").exists() or (
            (parent / "HEAD").exists() and (parent / "objects").exists()
        ):
            parser.error("output inside git repository")
    try:
        assumed = load_assumptions(args.assumptions, production=True)
    except ValueError as error:
        parser.error(str(error))
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if any((root / label).exists() for label in ("public", "secret")):
        parser.error("output already exists")
    previous = logging.root.manager.disable
    try:
        logging.disable(logging.CRITICAL)
        with (
            open(os.devnull, "w") as sink,
            redirect_stdout(sink),
            redirect_stderr(sink),
        ):
            counts = draw(args, assumed)
    except Exception:
        raise SystemExit("Draw failed. Check inputs, sizes and floors.") from None
    finally:
        logging.disable(previous)
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
