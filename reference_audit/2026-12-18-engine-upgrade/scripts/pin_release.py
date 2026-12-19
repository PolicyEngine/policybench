"""Bind reviewed artifacts once, then refresh only the publication check."""

import argparse
import hashlib
import json
from pathlib import Path

AUDIT = Path(__file__).resolve().parents[1]
BUILD = AUDIT / "reference-build"
PINS = AUDIT / "release_pins.json"
TIMING = "PUBLICATION_CHECK_SHA256"


def hashes(explanations: Path) -> dict:
    sources = {
        "REFERENCE_BUILDER_SHA256": AUDIT / "scripts/build_references_upgrade.py",
        "COMPUTED_SHA256": BUILD / "computed.csv",
        "REFERENCE_OUTPUTS_SHA256": BUILD / "reference_outputs.csv",
        "REFERENCE_META_SHA256": BUILD / "reference_outputs.csv.meta.json",
        "REFERENCE_EXCLUSIONS_SHA256": BUILD / "reference_exclusions.json",
        "REFERENCE_TRACES_SHA256": BUILD / "reference_traces.json",
        "UPGRADE_ACTIONS_SHA256": AUDIT / "final_actions.json",
        "BUILD_RECEIPT_SHA256": AUDIT / "verification/build_receipt.json",
        TIMING: AUDIT / "verification/sweep_timing.json",
        "UPGRADE_NARRATIVES_SCRIPT_SHA256": AUDIT / "scripts/narratives_upgrade.py",
        "UPGRADE_HAND_NARRATIVES_SHA256": AUDIT / "hand_corrected_narratives.json",
        "UPGRADED_EXPLANATIONS_SHA256": explanations,
        "DECISIONS_SHA256": AUDIT / "decisions.json",
        "IMPORTER_SHA256": AUDIT / "scripts/board_exclusions.py",
        "ADDITIONS_SHA256": AUDIT / "additions.json",
    }
    return {k: hashlib.sha256(v.read_bytes()).hexdigest() for k, v in sources.items()}


def check_refresh(old: dict, new: dict) -> None:
    if old.get(TIMING) == new[TIMING] or {**old, TIMING: new[TIMING]} != new:
        raise SystemExit("only the publication record must change after strict export")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--explanations", required=True, type=Path)
    parser.add_argument("--publication-only", action="store_true")
    args = parser.parse_args()
    pins = hashes(args.explanations)
    if args.publication_only:
        check_refresh(json.loads(PINS.read_text()), pins)
    elif PINS.exists():
        raise SystemExit("release already pinned")
    pending = PINS.with_suffix(".pending")
    with pending.open("x") as out:
        json.dump(pins, out, indent=2, sort_keys=True)
        out.write("\n")
    pending.replace(PINS)


if __name__ == "__main__":
    main()
