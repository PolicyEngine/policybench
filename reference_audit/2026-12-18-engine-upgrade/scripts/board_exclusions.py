"""Import the reviewed r5f board evidence and generate the seventh upgrade actions.

Only standard-library dependencies. Nothing here imports or runs a model or engine.
The builder validates the committed catalog independently of the private run files.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from datetime import date
from pathlib import Path

AUDIT = Path(__file__).resolve().parents[1]
ADDITIONS = AUDIT / "additions.json"
DECISIONS = AUDIT / "decisions.json"
R5F = Path("key-board-release-r5f-run/out")
CA_TAX = ("scenario_022", "state_income_tax_before_refundable_credits")
RULINGS_SHA256 = "9e9f9b0af2e4445db31150e4b6d19fe9ab10dc54a45fa90d2b324ad715983757"
SWEEP_SHA256 = "cc7352c1de7a67f9b0426c903b628087e691d88494e14ab5be41d9f4ad1d8a1a"
Key = tuple[str, str]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def dump(data) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def digest(data) -> str:
    # Same encoding as the saved sweep's base_sha256.
    return sha(json.dumps(data, sort_keys=True, allow_nan=False).encode())


def unique(items):
    result = {}
    for name, value in items:
        require(name not in result, f"duplicate JSON field {name}")
        result[name] = value
    return result


def load(path: Path, pin=None):
    raw = path.read_bytes()
    require(pin is None or sha(raw) == pin, f"wrong sha256 for {path.name}")
    return json.loads(raw, object_pairs_hook=unique)


RULES = load(AUDIT / "rulings.json", RULINGS_SHA256)
PUBLIC = load(AUDIT / "public_text.json", RULES["public_text_sha256"])


def key(item) -> Key:
    return item["scenario_id"], item["variable"]


def movement(k, baseline, other):
    require(
        all(type(x) in (int, float) and math.isfinite(x) for x in (baseline, other)),
        f"non-finite or nonnumeric alternative or reference for {k}",
    )
    if k[1].endswith("_eligible"):
        require({baseline, other} == {0, 1}, f"{k} must flip a binary flag")
    else:
        require(abs(baseline - other) > 1, f"{k} alternative must move by more than $1")


def match_readings(mechanisms, moves, base):
    """Replay board_release.collect_drops, ignoring study-specific answer IDs."""
    rows, evidence = {}, {}
    for mechanism in mechanisms:
        if mechanism["decision"] != "drop":
            continue
        name = mechanism["id"]
        for reading in mechanism.get("readings") or []:
            filters = {"reading": reading} if isinstance(reading, str) else reading
            label = filters["reading"]
            for h, v, before, other in moves.get(label, []):
                if [name, h, v] in RULES["exceptions"]:
                    continue
                if h not in filters.get("households", [h]) or v not in filters.get(
                    "outputs", [v]
                ):
                    continue
                require(base[h][v] == before, f"wrong reading baseline for {h}/{v}")
                movement((h, v), before, other)
                row = rows.setdefault((h, v), [h, v, [], before, other])
                if name not in row[2]:
                    row[2].append(name)
                evidence.setdefault(f"{h}|{v}", []).append([name, label, other])
    return [rows[k] for k in sorted(rows)], dict(sorted(evidence.items()))


def import_sweep(runs: Path) -> dict:
    out = runs / R5F
    pins = RULES["sha256"]
    drops, base, moves, changes = (
        load(out / name, pins[name])
        for name in ("drops.json", "base.json", "moves.json", "engine-moves.json")
    )
    for path in (out / "summary.md", runs / "board-card-102/OUT.md"):
        name = path.name if path.parent == out else "board-card-102/OUT.md"
        require(sha(path.read_bytes()) == pins[name], f"wrong sha256 for {name}")
    decisions = load(
        runs / "true-key-lead/key/decisions-r5e.json", pins["decisions-r5e.json"]
    )
    require(
        drops["complete"] is True
        and len(moves["moves"]) == len(moves["errors"]) == 56
        and not any(moves["errors"].values()),
        "incomplete sweep",
    )
    grid_hash = digest(base["base"])
    for evidence in (drops, moves, changes):
        require(
            evidence["versions"] == base["versions"]
            and evidence["inputs_sha256"] == base["inputs_sha256"]
            and evidence["base_sha256"] == grid_hash,
            "inconsistent sweep provenance",
        )
    require(
        changes["scored"] == [["scenario_077", "snap", 0, 288]]
        and len(changes["excluded"]) == 21,
        "unreviewed engine movement",
    )
    # Runner 768b4a5 added two readings to the r5e study definitions.
    # Employee expenses keep their study position. Tables come last and
    # are candidates only. Authority to exclude is checked in compose().
    mechanisms = decisions["mechanisms"]
    for entry in mechanisms:
        if entry["id"] == "ca_employee_expenses":
            entry["readings"] = ["ca_employee_expenses"]
    mechanisms.append(
        dict(id="state_tax_tables", decision="drop", readings=["state_tax_tables"])
    )
    rows, matches = match_readings(mechanisms, moves["moves"], base["base"])
    require(
        rows == drops["drops"],
        "r5f keys, mechanisms or primary alternatives differ",
    )
    for label, extra in RULES["additional_evidence"].items():
        matches[label].append(extra)
    sweep = {
        "sha256": pins,
        "versions": drops["versions"],
        "base_sha256": grid_hash,
        "exceptions": RULES["exceptions"],
        "evidence": matches,
    }
    require(digest(sweep) == SWEEP_SHA256, "mismatched r5f evidence")
    return sweep


def additions_data(path: Path) -> dict:
    """Accept only the pinned hub file or its portable audit copy."""
    raw = path.read_bytes()
    pin = sha(raw)
    data = json.loads(raw, object_pairs_hook=unique)
    if pin == RULES["portable_additions_sha256"]:
        return data
    require(pin == RULES["hub_additions_sha256"], "wrong sha256 for hub additions")
    data["about"] = (
        "Portable copy of the hub's December 18 d4418 evidence. The two North "
        "Carolina Medicaid flags are additions. The California 022 employee-expense "
        "row confirms the sweep exclusion. State tax tables remain open under d4425."
    )
    required = {key(item): item for item in RULES["nc_ruling"]}
    for row in data["additions"]:
        if "evidence" in row:
            row["evidence"] = row["evidence"].split("/runs/")[-1]
        # The original hub file identifies both affirmative flags in words.
        # Only these exact legal readings have explicit companion values.
        if key(row) in required:
            row.setdefault("alternative_value", required[key(row)]["alternative_value"])
    # Only the exact pinned file gets this normalization. Keep its 022
    # reading as corroboration, never as a second exclusion.
    list(parse_additions(data))
    (confirmation,) = [row for row in data["additions"] if key(row) == CA_TAX]
    data["additions"].remove(confirmation)
    data["sweep_confirmation"] = confirmation
    require(
        sha(dump(data).encode()) == RULES["portable_additions_sha256"],
        "wrong sha256 for portable additions",
    )
    return data


def parse_additions(data):
    required = {key(item): item for item in RULES["nc_ruling"]}
    seen = set()
    for row in data["additions"]:
        k = key(row)
        require(k not in seen, f"duplicate decision for {k}")
        seen.add(k)
        for field in ("reading", "mechanism", "ruling"):
            value = row.get(field)
            require(isinstance(value, str) and value.strip(), f"{k} missing {field}")
        match = re.fullmatch(
            r"(d[1-9]\d*)(?: \(ruling key ([\da-f]{8})\))?", row["ruling"]
        )
        require(match, f"{k} needs an authorizing ruling id")
        decision, ruling_key = match.groups()
        rule = RULES["authority"].get(decision)
        require(rule is not None, f"{k} has no authorizing ruling for {decision}")
        require(
            ruling_key == rule["key"], f"{k} missing or wrong ruling key for {decision}"
        )
        require(
            "|".join(k)
            in rule.get("addition_mechanisms", {}).get(row["mechanism"], []),
            f"{k} mechanism {row['mechanism']} is not covered by {decision}",
        )
        require("alternative_value" in row, f"{k} missing alternative_value")
        require(
            type(row["alternative_value"]) in (float, int),
            f"{k} nonnumeric alternative",
        )
        require([row["mechanism"], *k] not in RULES["exceptions"], f"{k} scoped keep")
        if k in required:
            fixed = required.pop(k)
            require(
                row["mechanism"] == fixed["mechanism"]
                and row["reading"].split(" (")[0] == fixed["reading"]
                and decision == fixed["decision"]
                and row["alternative_value"] == fixed["alternative_value"],
                f"{k} conflicts with NC ruling",
            )
            yield fixed
            continue
        require(
            row["mechanism"] != "nc_working_disabled_medicaid",
            f"{k} is outside the NC ruling {decision}",
        )
        yield {
            **row,
            "decision": decision,
            "source": row.get("source", "hub-reviewed alternative"),
        }
    require(not required, f"missing NC decisions {sorted(required)}")


def check_review(sweep, engine, review, build_date):
    if engine == f"policyengine-us {sweep['versions']['policyengine-us']}":
        require(review is None, "unexpected cross-version review")
        return
    require(
        isinstance(review, dict)
        and review.get("engine") == engine
        and review.get("sweep_sha256") == SWEEP_SHA256
        and review.get("applicable") is True
        and all(
            isinstance(review.get(f), str) and review[f].strip()
            for f in ("reviewer", "basis")
        )
        and "2026-12-18" <= date.fromisoformat(review["date"]).isoformat() <= build_date
        and re.fullmatch(r"[0-9a-f]{64}", str(review.get("evidence_sha256", ""))),
        "new engine requires review of the saved alternative calculations",
    )


def public_wording(k, row):
    """Validate only the new board readings, before they reach the dashboard."""
    label = f"{row['mechanism']}|{row['reading']}"
    entry = PUBLIC["text"].get(label)
    require(entry is not None, f"{k} missing public text for {label}")
    reading = entry.get("alternative_reading")
    require(
        isinstance(reading, str)
        and reading[:1].isupper()
        and reading.endswith(".")
        and re.search(r"(?:^|[.!?]\s+)This reading\b", reading),
        f"{k} invalid alternative_reading for {label}",
    )
    detail = entry.get("unlisted_input")
    require(
        isinstance(detail, str) and detail.strip() and not re.search(r"[_|]", detail),
        f"{k} invalid unlisted_input for {label}",
    )
    return {"unlisted_input": detail, "alternative_reading": reading}


def compose(sweep, additions, engine, build_date, computed, historical, review=None):
    require(digest(sweep) == SWEEP_SHA256, "unrecognized source evidence")
    require(re.fullmatch(r"policyengine-us \d+\.\d+\.\d+", engine), "invalid engine")
    require(
        date.fromisoformat(build_date).isoformat() == build_date >= "2026-12-18",
        "invalid build date",
    )
    check_review(sweep, engine, review, build_date)
    grid = {}
    for (h, v), amount in computed.items():
        grid.setdefault(h, {})[v] = amount
    require(
        len(grid) == 100
        and len(computed) == 1984
        and digest(grid) == sweep["base_sha256"],
        "draft grid differs from reviewed engine values, stop for owner review",
    )
    require(
        len(historical) == 50 and historical <= computed.keys(),
        "invalid historical exclusions",
    )
    source = f"policyengine-us {sweep['versions']['policyengine-us']}"
    allowed = RULES["authority"]["d4418"]["sweep_mechanisms"]
    overrides = RULES["primary_mechanisms"]
    for label, name in overrides.items():
        require(name in allowed, f"{label} unruled primary mechanism {name}")
        require(
            any(r[0] == name for r in sweep["evidence"].get(label, [])),
            f"{label} no sweep evidence for primary mechanism {name}",
        )
    ruled, held = {}, []
    for label, readings in sweep["evidence"].items():
        k = tuple(label.split("|"))
        choices = [overrides[label]] if label in overrides else allowed
        primary = next((row for row in readings if row[0] in choices), None)
        if primary is None:
            held.append(
                {
                    "scenario_id": k[0],
                    "variable": k[1],
                    "mechanisms": list(dict.fromkeys(row[0] for row in readings)),
                }
            )
            continue
        mechanism, reading, amount = primary
        ruled[k] = {
            "mechanism": mechanism,
            "reading": reading,
            "alternative_value": amount,
            "decision": "d4418",
            "source": source,
        }
    confirmation = additions["sweep_confirmation"]
    require(
        key(confirmation) == CA_TAX
        and CA_TAX in ruled
        and confirmation["reference_value"] == computed[CA_TAX]
        and all(
            confirmation[field] == ruled[CA_TAX][field]
            for field in ("mechanism", "alternative_value")
        ),
        "hub 022 confirmation differs from the ruled sweep reading",
    )
    ruled[CA_TAX]["reading"] = "hub wording (scenario_022 state income tax)"
    for item in parse_additions(additions):
        k = key(item)
        require(
            "|".join(k) not in sweep["evidence"], f"duplicate sweep decision for {k}"
        )
        ruled[k] = item

    public_primaries = {}
    for label, directive in PUBLIC["records"].items():
        require(
            tuple(label.split("|")) in ruled,
            f"public_text.json key {label} has no matching exclusion",
        )
        if "primary_mechanism" in directive:
            public_primaries[label] = directive["primary_mechanism"]
    require(
        public_primaries == overrides,
        f"public_text.json primary_mechanism entries {public_primaries} "
        f"disagree with rulings.json primary_mechanisms {overrides}",
    )

    records = []
    for k, row in sorted(ruled.items()):
        require(
            k in computed and k not in historical, f"{k} unknown or already excluded"
        )
        require(
            k
            not in {
                ("scenario_077", "snap"),
                ("scenario_095", "state_refundable_credits"),
            },
            f"{k} must stay scored",
        )
        movement(k, computed[k], row["alternative_value"])
        ruling = row["decision"]
        decided = RULES["authority"][ruling]["date"]
        require(
            "2026-12-18" <= date.fromisoformat(decided).isoformat() <= build_date,
            f"{k} decision date",
        )
        note = PUBLIC["records"].get("|".join(k), {}).get("note", row.get("note"))
        records.append(
            {
                "scenario_id": k[0],
                "variable": k[1],
                "reason_code": "reference_depends_on_unlisted_input",
                "mechanism": row["mechanism"],
                **public_wording(k, row),
                "frozen_value": computed[k],
                "alternative_value": row["alternative_value"],
                "engine_version": engine,
                "decided_on": decided,
                "decided_by": "developer",
                "decision": ruling,
                "alternative_source": row["source"],
                **({"law": row["law"]} if "law" in row else {}),
                **({"note": note} if note is not None else {}),
            }
        )
    return {
        "schema_version": 1,
        "authority": RULES["authority"],
        "additions_sha256": sha(dump(additions).encode()),
        "public_text_sha256": RULES["public_text_sha256"],
        "sweep": sweep,
        "review": review,
        "held_drops": held,
        "ruled_exclusions": records,
    }


def draft_actions(version, day):
    require(re.fullmatch(r"\d+\.\d+\.\d+", version), "invalid wheel version")
    return {
        "engine": f"policyengine-us {version}",
        "previous_engine": RULES["previous_engine"],
        "date": date.fromisoformat(day).isoformat(),
        "draft": True,
        "approved": [],
        "regenerated_exclusions": [],
        "new_exclusions": [],
        "excluded_rechecked": [],
    }


def final_actions(decisions, engine, day):
    result = draft_actions(engine.removeprefix("policyengine-us "), day)
    result.update(
        draft=False,
        decisions_sha256=sha(dump(decisions).encode()),
        ruled_exclusions=decisions["ruled_exclusions"],
    )
    for name, field in (("approved", "basis"), ("excluded_rechecked", "reason")):
        result[name] = [
            {**item, field: item[field].replace("{engine}", engine)}
            for item in RULES[name]
        ]
    return result


def validate_decisions(decisions, actions, computed, historical, additions=ADDITIONS):
    expected = compose(
        decisions["sweep"],
        additions_data(additions),
        actions["engine"],
        actions["date"],
        computed,
        set(historical),
        decisions.get("review"),
    )
    require(
        dump(decisions) == dump(expected),
        "incorrect decisions, evidence or attribution",
    )
    require(
        actions == final_actions(expected, actions["engine"], actions["date"]),
        "actions differ from the approved moves, rechecks or decisions",
    )


def read_grid(draft: Path):
    values = {}
    with draft.open(newline="") as stream:
        for row in csv.DictReader(stream):
            k = key(row)
            require(k not in values, f"duplicate draft output {k}")
            values[k] = float(row["recomputed"])
    return values


def historical_keys():
    previous = load(
        AUDIT.with_name("2026-12-17-engine-upgrade")
        / "reference-build/reference_exclusions.json",
        "91e5e61a2e9fa3ff2afa9e8721b2847337ef0affbf4320d4f85a21719ca6776c",
    )
    return {key(row) for row in previous["exclusions"]}


def verify_catalog(runs: Path, additions: Path):
    """Replay the source inputs offline, without constructing a reference build."""
    sweep = import_sweep(runs)
    decisions = load(DECISIONS)
    require(sweep == decisions["sweep"], "catalog differs from private sweep")
    base = load(runs / R5F / "base.json", sweep["sha256"]["base.json"])
    grid = {
        (h, v): x for h, outputs in base["base"].items() for v, x in outputs.items()
    }
    final = AUDIT / "final_actions.json"
    source = f"policyengine-us {sweep['versions']['policyengine-us']}"
    actions = (
        load(final)
        if final.exists()
        else final_actions(decisions, source, RULES["authority"]["d4418"]["date"])
    )
    validate_decisions(decisions, actions, grid, historical_keys(), additions)
    print(
        f"Verified {len(grid)} engine values and {len(decisions['ruled_exclusions'])} ruled exclusions"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--pin")
    mode.add_argument("--draft", type=Path)
    parser.add_argument("--additions", type=Path, default=ADDITIONS)
    parser.add_argument("--runs", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--review-evidence", type=Path)
    args = parser.parse_args(argv)
    if args.verify:
        if not args.runs:
            parser.error("--verify requires --runs")
        return verify_catalog(args.runs, args.additions)
    if not args.date:
        parser.error("--pin and --draft require --date")
    pin = AUDIT / "draft_actions.json"
    if args.pin:
        content = dump(draft_actions(args.pin, args.date))
        with pin.open("x") as stream:
            stream.write(content)
        return
    if not args.runs:
        parser.error("--draft requires --runs")
    draft = load(pin)
    engine = draft["engine"]
    require(
        draft == draft_actions(engine.removeprefix("policyengine-us "), draft["date"]),
        "wrong draft pin",
    )
    receipt = load(args.draft.with_name(args.draft.name + ".draft.json"))
    require(
        receipt["exit_code"] == 1
        and "policyengine-us " + receipt["engine"] == engine
        and receipt["first_output_sha256"] == sha(args.draft.read_bytes())
        and receipt["builder_sha256"]
        == sha((AUDIT / "scripts/build_references_upgrade.py").read_bytes()),
        "wrong draft receipt",
    )
    values = read_grid(args.draft)
    historical = historical_keys()
    additions = additions_data(args.additions)
    review = None
    if args.review or args.review_evidence:
        if not args.review or not args.review_evidence:
            parser.error("supply --review and --review-evidence together")
        review = load(args.review)
        require(
            review["evidence_sha256"] == sha(args.review_evidence.read_bytes()),
            "review does not pin its supporting evidence",
        )
    require(args.date >= draft["date"], "final actions predate the draft")
    decisions = compose(
        import_sweep(args.runs),
        additions,
        engine,
        args.date,
        values,
        historical,
        review,
    )
    actions = final_actions(decisions, engine, args.date)
    validate_decisions(decisions, actions, values, historical, args.additions)
    with (AUDIT / "final_actions.json").open("x") as stream:
        stream.write(dump(actions))
    ADDITIONS.write_text(dump(additions))
    DECISIONS.write_text(dump(decisions))


if __name__ == "__main__":
    main()
