"""Draw into a directory outside git. Exclusions are one ID per line.

A draw takes hours. Each household's outcome is saved in `tried.jsonl` at once, and a
later start with the same arguments goes on from there, also with a larger pool.
"""

import argparse
import csv
import hashlib
import json
import logging
import math
import os
import random
import secrets
import sys
import time
import traceback
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path

import pandas as pd

from policybench.answers_v2 import ANSWERS, Changes, asked, key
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
from policybench.question_v2 import text

PART_B = "medicare_part_b_premium"
STATE_TAX = "state_income_tax_before_refundable_credits"
LOCAL = next(q for q in ANSWERS if q.name == "local_income_tax")
SETS = "public", "secret"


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


def weighted_order(weights, excluded, rng):
    ranked = []
    for home, weight in sorted(weights.items()):
        if _id(home) in excluded or not math.isfinite(weight) or weight <= 0:
            continue
        u = rng.random()
        ranked.append((-math.log(u) / weight if u else math.inf, home))
    return [key for _, key in sorted(ranked)]


def zip_codes(path):
    """For each census tract the ZIP code area with most of its land. The file is
    www2.census.gov/geo/docs/maps-data/data/rel2020/zcta520/tab20_zcta520_tract20_natl.txt.
    """
    best = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="|"):
            area, land = row["GEOID_ZCTA5_20"], int(row["AREALAND_PART"] or 0)
            tract = row["GEOID_TRACT_20"]
            if area and (tract not in best or (land, area) > best[tract]):
                best[tract] = land, area
    return {tract: area for tract, (_, area) in best.items()}


def households(path, year, excluded, rng, zips):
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

    for key in weighted_order(homes["household_weight"], excluded, rng):
        home = clean(homes.loc[[key]].to_dict("records")[0])
        yield {
            "household": home | {"zip_code": zips[home["tract_geoid"]]},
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
    rng = random.Random(f"{seed}/{_id(rows['household']['household_id'])}")
    h = record(rows, assumed | estimates(), rng)
    first = names(h, rng)
    final = simulation(h)
    if h.state in LOCAL.not_in and any(final.calculate("tax_unit_itemizes", h.year)):
        raise LeftOut("itemizes")
    try:
        answers = key(h, first, final)
    except Changes as error:
        raise LeftOut("changes", str(error)) from error
    # Recheck against the final answer in case withholding changed the tax.
    paid = sum(
        h.facts["tax_unit", m, "state_withheld_income_tax"].value
        for m in units(h, "tax_unit")
    )
    if paid == answers["state_income_tax"]:
        raise LeftOut("check", "Withholding reveals the final state income tax.")
    return h, first, answers


def scalar(value):
    if isinstance(value, Decimal):
        return {"Decimal": str(value)}
    if isinstance(value, date):
        return {"date": value.isoformat()}
    raise TypeError(type(value).__name__)


def entry(h, first):
    return {
        "id": h.id,
        "state": h.state,
        "year": h.year,
        "people": h.people,
        "facts": [[e, m, k, asdict(v)] for (e, m, k), v in h.facts.items()],
        "parent_of": h.parent_of,
        "married_to": h.married_to,
        "dependent_of": h.dependent_of,
        "names": first,
    }


def attempt(rows, assumed, seed):
    """What becomes of a household, as JSON: why it's left out, or its record."""
    result = {"id": _id(rows["household"]["household_id"])}
    try:
        h, first, answers = candidate(rows, assumed, seed)
    except LeftOut as error:
        return result | {"left_out": error.reason}
    result |= {
        "left_out": None,
        "home": entry(h, first),
        "text": text(h, first),
        # Two homes that differ only in the drawn names are the same.
        "nameless": text(h, dict(zip(h.people, "ABCDEFGH", strict=False))),
        "answers": answers,
        "nonzero": sorted(
            {q.name for k, (q, _, _) in asked(h, first).items() if answers[k]}
        ),
    }
    return json.loads(json.dumps(result, default=scalar, allow_nan=False))


def note_error(folder):
    """Only the owner may read it, since it can say something about a secret home."""
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
    with open(os.open(folder / "errors.txt", flags, 0o600), "a") as stream:
        stream.write(traceback.format_exc() + "\n")


def code_digest():
    """Everything of v2 that a home or an answer rests on."""
    package = Path(ASSUMPTIONS).parent
    files = [*sorted(package.glob("*_v2.*")), Path(__file__)]
    return hashlib.sha256(b"".join(p.read_bytes() for p in files)).hexdigest()


def earlier(path, common, seed):
    """The seed, and the outcomes that an earlier start with these settings saved."""
    common = json.loads(json.dumps(common))
    if not path.exists():
        # The national file and this code are public. Nobody may guess the secret seed.
        seed = secrets.randbits(128) if seed is None else seed
        path.write_text(json.dumps(common | {"seed": seed}) + "\n")
        return seed, {}
    saved = path.read_text()
    whole = saved[: saved.rfind("\n") + 1]
    if whole != saved:  # A stop cut the last line off.
        path.write_text(whole)
    header, *outcomes = map(json.loads, whole.splitlines())
    seed = header["seed"] if seed is None else seed
    if header != common | {"seed": seed}:
        raise ValueError("The earlier start had other settings.")
    return seed, {row["id"]: row for row in outcomes}


def collect(args, assumed, progress, label, excluded, met, texts, common):
    """Fill one pool. `met` and `texts` are the people and texts already used."""
    folder = args.output / label
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / "tried.jsonl"
    seed = args.public_seed if label == "public" else None
    seed, done = earlier(path, common, seed)
    rng = random.Random(seed)
    rejected = Counter(dict.fromkeys(REASONS, 0))
    pool, met, texts = {}, set(met), set(texts)
    zips = zip_codes(args.zcta)
    tried, last = 0, -math.inf
    with path.open("a") as log:
        for rows in households(args.file, args.year, excluded, rng, zips):
            tried += 1
            key = _id(rows["household"]["household_id"])
            # The national file holds many homes more than once, in other places.
            people = {str(r["PERIDNUM"]) for r in rows["person"]}
            if people & met:
                row = {"left_out": "same survey home"}
            elif key in done:
                row = done[key]
            else:
                try:
                    row = attempt(rows, assumed, seed)
                except Exception:
                    row = {"id": key, "left_out": "engine error"}
                    note_error(folder)
                    if rejected["engine error"] >= 10 + tried // 20:
                        raise
                log.write(json.dumps(row) + "\n")
                log.flush()
            reason = row["left_out"]
            if not reason and row["nameless"] in texts:
                reason = "duplicate text"
            if reason:
                rejected[reason] += 1
            else:
                met |= people
                texts.add(row["nameless"])
                pool[key] = row | {"people": people}
            now = time.monotonic()
            if now - last >= 60:
                print(
                    f"{label} tried {tried} kept {len(pool)}", file=progress, flush=True
                )
                last = now
            if len(pool) == args.pool:
                break
    counts = {"tried": tried, "pool": len(pool), "left_out": rejected}
    return pool, rng, {"seed": seed} | counts


def scaled(floors, size):
    """The floors are meant for 120 homes, and a smaller set needs its share."""
    return {q: math.ceil(n * size / 120) for q, n in floors.items()}


def draw(args, assumed, progress):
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
        "code_sha256": code_digest(),
        "national_sha256": digest(args.file),
        "zcta_sha256": digest(args.zcta),
        "assumptions_sha256": digest(args.assumptions),
        "source_year": args.year,
        "floors": floors,
        "states": assumed["states"],
    }
    excluded = set(args.exclude.read_text().split())
    met, texts, result = set(), set(), {}
    for label, size in zip(SETS, (args.public_size, args.secret_size), strict=True):
        pool, rng, counts = collect(
            args, assumed, progress, label, excluded, met, texts, common
        )
        flags = {
            i: {"state": row["home"]["state"], **dict.fromkeys(row["nonzero"], True)}
            for i, row in pool.items()
        }
        spread = min(size, assumed["states"])
        selected = choose(flags, scaled(floors, size), size, spread, rng)
        for i in selected:
            excluded.add(i)
            met |= pool[i]["people"]
            texts.add(pool[i]["nameless"])
        manifest = common | counts
        manifest["nonzero"] = {q: sum(q in flags[i] for i in selected) for q in floors}
        if label == "secret":
            manifest["public_seed"] = args.public_seed
        homes = [pool[i] for i in selected]
        result[label] = {
            "homes.json": [row["home"] for row in homes],
            "key.json": {
                "manifest": manifest,
                "homes": [
                    {k: row[k] for k in ("id", "text", "answers")} for row in homes
                ],
            },
        }
    # Both sets at once, so that a larger pool can still change them until then.
    for label, files in result.items():
        for name, data in files.items():
            with (args.output / label / name).open("x") as stream:
                json.dump(data, stream, allow_nan=False)
    return {label: len(files["homes.json"]) for label, files in result.items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--assumptions", type=Path, default=ASSUMPTIONS)
    parser.add_argument("--zcta", type=Path, required=True)
    parser.add_argument("--exclude", type=Path, required=True)
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--pool", type=int, required=True)
    parser.add_argument("--public-seed", type=int, required=True)
    for label in SETS:
        parser.add_argument(f"--{label}-size", type=int, required=True)
    args = parser.parse_args(argv)
    if args.pool < max(1, args.public_size, args.secret_size):
        parser.error("pool must be positive and cover each set")
    for path in (args.file, args.zcta, args.exclude, args.assumptions):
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
    for folder in (root / label for label in SETS):
        if (folder / "homes.json").exists():
            parser.error("the draw is finished")
        if folder.exists() and not (folder / "tried.jsonl").exists():
            parser.error("output already exists")
    previous = logging.root.manager.disable
    try:
        logging.disable(logging.CRITICAL)
        progress = sys.stderr
        with (
            open(os.devnull, "w") as sink,
            redirect_stdout(sink),
            redirect_stderr(sink),
        ):
            counts = draw(args, assumed, progress)
    except Exception as error:
        note_error(root)
        name = type(error).__name__
        raise SystemExit(f"Draw failed with {name}. See errors.txt there.") from None
    finally:
        logging.disable(previous)
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
