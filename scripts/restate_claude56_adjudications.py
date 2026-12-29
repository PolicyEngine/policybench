"""Name each re-opened case's new verdict in its recorded decision.

A case one of the new models answers wrong is judged again. Where the case already
carries a developer decision, the decision stands and its entry names the new
verdict, keeping the one it replaced in ``judge_previous``. The rules are
scripts/restate_gpt61sol_adjudications.py's, unchanged, and this module calls them.

One thing differs. That script lets a decision that once judged the reference stand
for any later verdict, and stops only where the decision never judged it. Here a new
verdict that questions the key stops the release on every decided case, whatever the
decision said before, until this release answers that verdict in writing
(docs/claude56/spec.json's resolutions) or the output is out of scoring. The caller
names those cases in ``answered``, and the stop names every other one. ``--step
adjudicate`` of scripts/finish_claude56.py calls restate_entries here; there is no
separate command to run.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import restate_gpt61sol_adjudications as rules  # noqa: E402
from restate_gpt61sol_adjudications import (  # noqa: E402, F401
    JUDGE_FIELDS,
    _utc_day,
    check_seed,
    named_item,
    replaced_item,
)

SPEC = "docs/claude56/spec.json"
# Stands in for the answer while the shared rules run, and never leaves here.
_ANSWERED = "reference_verdict"


def restate_entries(
    entries: list[dict],
    stage_cases: Path,
    seed_cases: Path,
    rejudged: set[str] | frozenset[str],
    answered: set[str] | frozenset[str] = frozenset(),
    evidence: dict | None = None,
) -> tuple[list[dict], list[str]]:
    """The entries with every re-opened case's new verdict named, and one line for
    each entry that changed. ``answered`` holds the cases whose new question the
    release answers, or whose output isn't scored."""
    wave_flags = frozenset(json.loads(rules.WAVE_FLAGS.read_text()))
    out, changes, waiting = [], [], []
    for entry in entries:
        case = rules._case(entry)
        if case not in rejudged:
            out.append(entry)
            continue
        marked = entry
        found = rules._bound_verdict(stage_cases / case)
        if found is None:
            raise SystemExit(f"{case}: no bound verdict in the stage; run judge")
        if found[0].get("reference_suspect"):
            if case not in answered:
                waiting.append(case)
                continue
            if not entry.get(_ANSWERED):
                marked = {**entry, _ANSWERED: "answered"}
        restated, lines = rules.restate_entries(
            [marked], stage_cases, seed_cases, rejudged, wave_flags, evidence
        )
        entry_out = restated[0]
        if marked is not entry:
            # Put back what the entry held: nothing, or an empty value.
            entry_out = {
                k: entry[k] if k == _ANSWERED else v
                for k, v in entry_out.items()
                if k != _ANSWERED or k in entry
            }
        out.append(entry_out)
        changes += lines
    if waiting:
        raise SystemExit(
            "a new verdict says the key may be wrong on a case that is already "
            f"decided: {waiting}. The recorded decision stands; answer the question "
            f"in {SPEC}'s resolutions"
        )
    return out, changes
