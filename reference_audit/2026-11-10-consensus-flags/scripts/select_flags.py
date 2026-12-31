"""Pick the audit's two cells out of the consensus trigger's own report.

Scenario 102's two Medicare cells were flagged on release dashboard-data-20261027
and fall short of the trigger's default threshold on dashboard-data-20261220 (8
models each, against 15). Their clusters come from a report on that release with
--min-models 5 --zero-cluster-min-models 5. The script copies each flag as the
trigger wrote it.

    python select_flags.py <default.json> <low.json> <out.json>
"""

import json
import sys

CELLS = [
    ("scenario_102", "head_medicare_eligible"),
    ("scenario_102", "spouse_medicare_eligible"),
]


def main(default_path: str, low_path: str, out_path: str) -> None:
    reports = []
    for path in (default_path, low_path):
        with open(path) as handle:
            reports.append(json.load(handle))
    default, low = reports
    if default["source_sha256"] != low["source_sha256"]:
        raise SystemExit("the two reports read different payloads")
    listed = {(f["scenario_id"], f["variable"]) for f in default["flags"]}
    if listed & set(CELLS):
        raise SystemExit("a scenario 102 cell is flagged at the default; update this")
    by_cell = {(f["scenario_id"], f["variable"]): f for f in low["flags"]}
    out = {key: value for key, value in low.items() if key != "flags"}
    out["flagged_cells"] = len(CELLS)
    out["selection"] = "two cells chosen by scripts/select_flags.py; see the README"
    out["flags"] = [by_cell[cell] for cell in CELLS]
    with open(out_path, "w") as handle:
        handle.write(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:4])
