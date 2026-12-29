"""Release dashboard-data-20261220's committed files, read from git at its commit.

It is the last release that leaves disputed outputs out of scoring. A test of what an
earlier audit or ruling recorded reads that release's files, so that it holds whatever a
later release scores.
"""

import csv
import functools
import io
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "20fbbb33d9a0e6e46fa0e2ca2ab8385e570210a4"
DATE = "2026-12-20"
RUN_LABEL = "us_full_run_20260612_policyengine_4_16_1_populace"
RUN = f"paper/snapshot/20260501/runs/{RUN_LABEL}"
ANNOTATIONS = f"annotations/{RUN_LABEL}"


@functools.cache
def blob(path: str) -> bytes:
    """The bytes of ``path``, from the repository's root, in that release."""
    return subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{COMMIT}:{path}"],
        check=True,
        capture_output=True,
    ).stdout


def rows(path: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(blob(path).decode("utf-8"), newline="")))


def loaded(path: str) -> dict:
    return json.loads(blob(path))


def exclusions() -> list[dict]:
    """The 143 outputs it leaves out, each with the record of why."""
    return loaded(f"{RUN}/reference_exclusions.json")["exclusions"]


def revisions() -> list[dict]:
    return loaded(f"{RUN}/reference_outputs.csv.meta.json")["revisions"]


def references() -> dict[tuple[str, str], float]:
    return {
        (row["scenario_id"], row["variable"]): float(row["value"])
        for row in rows(f"{RUN}/reference_outputs.csv")
    }
