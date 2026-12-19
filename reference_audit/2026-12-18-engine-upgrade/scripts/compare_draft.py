"""Compare all draft values against both engine builds and the r5f baseline."""

import csv
import hashlib
import json
import math
import sys
from pathlib import Path

AUDIT = Path(__file__).resolve().parents[1]


def read_grid(audit):
    with (audit / "reference-build/computed.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    values = {(r["scenario_id"], r["variable"]): float(r["recomputed"]) for r in rows}
    if (
        len(rows) != len(values)
        or len(values) != 1984
        or len({sid for sid, _ in values}) != 100
        or not all(map(math.isfinite, values.values()))
    ):
        raise SystemExit(f"{audit}: incomplete, duplicate or nonfinite grid")
    return values


def main(source: Path):
    raw = source.read_bytes()
    if (
        hashlib.sha256(raw).hexdigest()
        != "b6450d7c8f5b270cebb644c95765efaee2aec9ea7df623f5076f18eaa6b1d310"
    ):
        raise SystemExit("r5f base digest differs")
    saved = {
        (sid, var): val
        for sid, outputs in json.loads(raw)["base"].items()
        for var, val in outputs.items()
    }
    current = read_grid(AUDIT)
    la = ("scenario_077", "snap")
    approved = {
        la: 288,
        ("scenario_095", "state_refundable_credits"): 265.6000061035156,
        (
            "scenario_064",
            "state_income_tax_before_refundable_credits",
        ): 4499.41259765625,
        (
            "scenario_091",
            "state_income_tax_before_refundable_credits",
        ): 790.9827270507812,
    }
    for label, old, expected in (
        (
            "December 6",
            read_grid(AUDIT.with_name("2026-12-06-engine-upgrade")),
            approved,
        ),
        (
            "December 17",
            read_grid(AUDIT.with_name("2026-12-17-engine-upgrade")),
            {la: 288},
        ),
        ("r5f", saved, {}),
    ):
        if current.keys() != old.keys():
            raise SystemExit(f"{label}: different grid keys")
        changes = {k: value for k, value in current.items() if value != old[k]}
        print(label, len(current), [(k, old[k], v) for k, v in changes.items()])
        if changes != expected:
            raise SystemExit(f"{label}: unexpected movement, stop for owner review")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
