"""Draw into a directory outside git. Exclusions are one ID per line.

A draw takes hours. Each household's outcome is saved at once, and a later start with
the same arguments goes on from there, also with a larger pool.
Use `--again EARLIER` to draw afresh in another folder with a finished draw's seeds.

`public` gets the public homes and their key, and nothing else. Everything else stays in
`secret`: the secret homes and their key, and in `secret/work` what became of each
household, the errors and the progress. A public candidate can still become a secret
home, so nothing of that folder is ever published.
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
import time
import traceback
from collections import Counter
from contextlib import contextmanager, redirect_stderr, redirect_stdout, suppress
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path

import pandas as pd

from policybench.answers_v2 import (
    ANSWERS,
    Changes,
    KnownFault,
    Projected,
    asked,
    key,
)
from policybench.draw_v2 import (
    ALIASES,
    ASSUMPTIONS,
    RARE,
    REASONS,
    STATE,
    LeftOut,
    _id,
    choose,
    load_assumptions,
    names,
    possible,
    record,
)
from policybench.engine_situation_v2 import published_system, situation
from policybench.fact_spec_v2 import units
from policybench.gate_v2 import unsaid
from policybench.household_facts_v2 import FACTS, engine_inputs
from policybench.question_v2 import text

PART_B = "medicare_part_b_premium"
# Zero in New York and Vermont, where a plan has one price for a family.
PLAN = "slcsp_age_curve_amount_person_uncapped"
STATE_TAX = "state_income_tax_before_refundable_credits"
SETS = "public", "secret"
SPARE = 1.5
WORK = Path("secret", "work")
DONE = "finished.json"
# Amounts that grow with another variable of the engine.
INDEX = {
    "health_savings_account_deposits": "health_savings_account_ald_person",
    "health_savings_account_ald": "health_savings_account_ald_person",
    "SPM_CAPHOUSESUB": "pre_subsidy_rent",
}


def growth(column, year):
    from policyengine_core.parameters import get_parameter
    from policyengine_core.periods import period
    from policyengine_core.simulations._input_periods import _uprating_index_value
    from policyengine_us.system import system

    var = system.variables[INDEX.get(column, column)]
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


def survey_people(path, excluded):
    """Who lives in the excluded homes, since the file has copies in other places."""
    with pd.HDFStore(path, mode="r") as store:
        people = store["person"][["person_household_id", "PERIDNUM"]]
    homes = people["person_household_id"].map(_id)
    if missing := excluded - set(homes):
        raise ValueError(f"{len(missing)} excluded homes aren't in the file.")
    found = people["PERIDNUM"][homes.isin(excluded)]
    return {str(v.decode() if isinstance(v, bytes) else v) for v in found}


def households(path, year, excluded, rng, zips):
    money = {s.name for s in FACTS if s.kind == "money"}
    money.discard("medical_supplies")  # Always zero, no engine input.
    money.update(ALIASES[k] for k in ALIASES if k in money)
    money.add("spm_unit_pre_subsidy_childcare_expenses")
    money.update(INDEX)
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
            # A home without a ZIP code is left out later.
            "household": home | {"zip_code": zips.get(home.get("tract_geoid"), "")},
            "person": members(groups, key),
            "tax_unit": members(tables["tax_unit"], key),
            "spm_unit": members(tables["spm_unit"], key),
        }


def simulation(h, estimate=False):
    from policyengine_us import Simulation

    system = published_system()
    inputs = engine_inputs(h)
    if estimate:
        inputs = {key: v for key, v in inputs.items() if key[2] != PART_B}
    data = situation(h, inputs, system.variables)
    return Simulation(situation=data, tax_benefit_system=system)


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
        "plan_price": lambda h, m: calculate(h, m, PLAN, units(h, "person")),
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
    try:
        answers = key(h, first)
    except Changes as error:
        raise LeftOut("changes", str(error)) from error
    except KnownFault as error:
        raise LeftOut("known fault", str(error)) from error
    except Projected as error:
        raise LeftOut("open amount", str(error)) from error
    # Recheck against the final answer in case withholding changed the tax.
    paid = sum(
        h.facts["tax_unit", m, "state_withheld_income_tax"].value
        for m in units(h, "tax_unit")
    )
    if paid and paid == answers["state_income_tax"]:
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
    # An answer that moves with an input that the text leaves open has no one answer.
    if found := unsaid(h, first):
        inputs = sorted({move.trial.name for move in found})
        return result | {"left_out": "unsaid input", "inputs": inputs}
    result |= {
        "left_out": None,
        "home": entry(h, first),
        "text": text(h, first),
        # Two homes that differ only in the drawn names are the same.
        "nameless": text(h, dict(zip(h.people, "ABCDEFGH", strict=False))),
        "answers": answers,
        "nonzero": sorted(
            {q.name for k, (q, _, _) in asked(h, first).items() if answers[k] > 0}
        ),
    }
    return json.loads(json.dumps(result, default=scalar, allow_nan=False))


def note_error(output):
    """It can say something about a secret home, like all of that folder. On a full
    disk it's lost, since Python would otherwise print it with the new error."""
    with suppress(OSError):
        (output / WORK).mkdir(parents=True, exist_ok=True)
        with (output / WORK / "errors.txt").open("a") as stream:
            stream.write(traceback.format_exc() + "\n")


def write(path, data):
    """The whole file or none of it, whenever the program is stopped."""
    part = path.with_suffix(".part")
    with part.open("w") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    part.replace(path)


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
        write(path, json.dumps(common | {"seed": seed}) + "\n")
        return seed, {}
    saved = path.read_bytes()
    whole = saved.rfind(b"\n") + 1
    if whole != len(saved):  # A stop cut the last line off.
        os.truncate(path, whole)
    header, *outcomes = map(json.loads, saved[:whole].splitlines())
    seed = header["seed"] if seed is None else seed
    if header != common | {"seed": seed}:
        raise ValueError("The earlier start had other settings.")
    return seed, {row["id"]: row for row in outcomes}


def repeat(args, common):
    """Reuse the seeds, allowing a larger pool and changes to versions, code and
    assumptions so we can try a new engine, this program or new assumptions."""
    root = args.again
    sizes = json.loads((root / WORK / DONE).read_text())
    fixed = common.keys() - {"versions", "code_sha256", "assumptions_sha256"}
    settings = {}
    for label in SETS:
        path = root / label / "key.json"
        data = path.read_bytes()
        old = json.loads(data)["manifest"]
        field = "seed" if label == "public" else "public_seed"
        # Require an integer seed because earlier would make a new one for None.
        if (
            old[field] != args.public_seed
            or sizes[label] != getattr(args, f"{label}_size")
            or old["pool"] > args.pool
            or any(old[k] != common[k] for k in fixed)
            or type(old["seed"]) is not int
        ):
            raise ValueError("The earlier draw had other settings.")
        settings[label] = {
            "seed": old["seed"],
            "repeats": hashlib.sha256(data).hexdigest(),
        }
    return settings


def collect(args, assumed, label, excluded, met, texts, common, floors):
    """Fill one pool. `met` and `texts` are the people and texts already used."""
    work = args.output / WORK
    path = work / f"{label}.jsonl"
    seed = args.public_seed if label == "public" else common.get("seed")
    if "repeats" in common:
        # A restart needs the same folder. Omit its path from the manifest
        # because we publish the public manifest.
        common = common | {"again": str(args.again.resolve())}
    seed, done = earlier(path, common, seed)
    rng = random.Random(seed)
    rejected = Counter(dict.fromkeys(REASONS, 0))
    by_state = {}
    pool, met, texts = {}, set(met), set(texts)
    zips = zip_codes(args.zcta)
    tried, last = 0, -math.inf
    extra, extra_tried = set(), 0
    short = Counter({q: math.ceil(SPARE * floors[q]) for q in RARE if floors.get(q)})
    with path.open("a") as log:
        for rows in households(args.file, args.year, excluded, rng, zips):
            targeting = len(pool) >= args.pool
            if targeting:
                if possible(rows).isdisjoint(short):
                    continue
                extra_tried += 1
            tried += 1
            key = _id(rows["household"]["household_id"])
            state = STATE.get(_id(rows["household"].get("state_fips")).zfill(2))
            totals = by_state.setdefault(state or "unknown", {"tried": 0, "passed": 0})
            totals["tried"] += 1
            # The national file holds many homes more than once, in other places.
            people = {str(r["PERIDNUM"]) for r in rows["person"]}
            if people & met:
                row = {"left_out": "same survey home"}
            elif key in done:
                row = done[key]
            else:
                try:
                    row = attempt(rows, assumed, seed)
                except (OSError, MemoryError):
                    raise  # The computer's fault, so a later start tries it again.
                except Exception:
                    row = {"id": key, "left_out": "engine error"}
                    note_error(args.output)
                    if rejected["engine error"] >= 10 + tried // 20:
                        raise
                log.write(json.dumps(row | {"state": state}) + "\n")
                log.flush()
            reason = row["left_out"]
            if not reason and row["nameless"] in texts:
                reason = "duplicate text"
            if reason:
                rejected[reason] += 1
            else:
                totals["passed"] += 1
                met |= people
                texts.add(row["nameless"])
                pool[key] = row | {"people": people}
                if targeting:
                    extra.add(key)
                short -= Counter(row["nonzero"])
            now = time.monotonic()
            if now - last >= 60:
                line = f"{label} tried {tried} kept {len(pool)}\n"
                (work / "progress.txt").write_text(line)
                last = now
            if len(pool) >= args.pool and not short:
                break
    counts = {
        "tried": tried - extra_tried,
        "pool": len(pool) - len(extra),
        "extra_tried": extra_tried,
        "extra_pool": len(extra),
        "by_state": dict(sorted(by_state.items())),
    }
    return pool, rng, extra, counts | {"seed": seed, "left_out": rejected}


def scaled(floors, size):
    """The floors are meant for 120 homes, and a smaller set needs its share."""
    return {q: math.ceil(n * size / 120) for q, n in floors.items()}


def draw(args, assumed):
    (args.output / "public").mkdir(exist_ok=True)
    (args.output / WORK).mkdir(parents=True, exist_ok=True)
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
        "exclude_sha256": digest(args.exclude),
        "source_year": args.year,
        "floors": floors,
        "states": assumed["states"],
    }
    settings = repeat(args, common) if args.again else {}
    excluded = set(args.exclude.read_text().split())
    met, texts, result = survey_people(args.file, excluded), set(), {}
    for label, size in zip(SETS, (args.public_size, args.secret_size), strict=True):
        required = scaled(floors, size)
        current = common | settings.get(label, {})
        pool, rng, extra, counts = collect(
            args, assumed, label, excluded, met, texts, current, required
        )
        flags = {
            i: {"state": row["home"]["state"], **dict.fromkeys(row["nonzero"], True)}
            for i, row in pool.items()
        }
        spread = min(size, assumed["states"])
        selected = choose(flags, required, size, spread, rng, extra)
        for i in selected:
            excluded.add(i)
            met |= pool[i]["people"]
            texts.add(pool[i]["nameless"])
        manifest = current | counts
        manifest["nonzero"] = {q: sum(q in flags[i] for i in selected) for q in floors}
        # Homes of the search for rare benefits, and which of these they have.
        added = [i for i in selected if i in extra]
        manifest["extra_picked"] = len(added)
        manifest["extra_nonzero"] = {
            q: sum(q in flags[i] for i in added) for q in RARE if floors.get(q)
        }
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
    # A larger pool can still change both sets until the last line. A stop before it
    # leaves files that the next start writes again.
    for label, files in result.items():
        for name, data in files.items():
            write(args.output / label / name, json.dumps(data, allow_nan=False))
    sizes = {label: len(files["homes.json"]) for label, files in result.items()}
    phase_counts = ("tried", "pool", "extra_tried", "extra_pool")
    phases = {
        label: {k: files["key.json"]["manifest"][k] for k in phase_counts}
        for label, files in result.items()
    }
    write(args.output / WORK / DONE, json.dumps(sizes | {"phases": phases}))
    return sizes


def outside_git(output, parser):
    root = output.resolve()
    for parent in (root, *root.parents):
        if (parent / ".git").exists() or (
            (parent / "HEAD").exists() and (parent / "objects").exists()
        ):
            parser.error("output inside git repository")
    return root


@contextmanager
def private():
    previous = logging.root.manager.disable
    mask = os.umask(0o077)  # Nobody else may read any of it.
    try:
        logging.disable(logging.CRITICAL)
        with (
            open(os.devnull, "w") as sink,
            redirect_stdout(sink),
            redirect_stderr(sink),
        ):
            yield
    finally:
        os.umask(mask)
        logging.disable(previous)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--again", type=Path, help="repeat a finished draw")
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
    root = outside_git(args.output, parser)
    if args.again:
        if not (args.again / WORK / DONE).is_file():
            parser.error("the earlier draw must be finished")
        for parent in (root, *root.parents):
            if parent.exists() and parent.samefile(args.again):
                parser.error("output must be outside the earlier draw")
    try:
        assumed = load_assumptions(args.assumptions, production=True)
    except ValueError as error:
        parser.error(str(error))
    if (root / WORK / DONE).exists():
        parser.error("the draw is finished")
    if (
        any((root / label / "homes.json").exists() for label in SETS)
        and not (root / WORK / "public.jsonl").exists()
    ):
        parser.error("output already exists")
    with private():
        try:
            root.mkdir(parents=True, exist_ok=True)
            counts = draw(args, assumed)
        except Exception:
            note_error(root)
            raise SystemExit(f"The draw failed. See {WORK}/errors.txt there.") from None
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
