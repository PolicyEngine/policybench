"""Each reference audit's final_actions.json note counts what its lists hold.

The reviewer writes the note as a free-text summary; the builder runs on the
lists and ignores the note. The checker reads every number written in digits
before "regeneration(s)" or "recheck(s)" as that list's total, so a note gives
any subset count in words ("the four r24 outputs"). Each total must equal the
length of regenerated_exclusions or excluded_rechecked.

KNOWN_ERRATA holds the one exception, the 2026-10-09 audit, whose note predates
CA scenario_099's move to the rechecks. The frozen sidecars pin that file's
sha256 (tests/test_reference_upgrade.py), so PolicyBench leaves the note as
written and states the right counts in the folder's README erratum. The test
accepts the exception only while that README's "## Erratum" section names,
for each mismatched list, both the note's count and the list's length.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
AUDITS = ROOT / "reference_audit"
ACTIONS_FILES = sorted(AUDITS.glob("**/final_actions.json"))

# The word a note counts, and the list that word counts.
COUNTED_LISTS = {
    "regeneration": "regenerated_exclusions",
    "recheck": "excluded_rechecked",
}
# The checker skips a number joined to a date, version or pull request number
# ("the 2026-09-29 recheck").
COUNT = re.compile(r"(?<![\w#./-])(\d+)\s+(regeneration|recheck)s?\b")

# The 2026-10-09 reviewer wrote the note before CA scenario_099's state income
# tax moved from the regenerations to the rechecks. Each entry is (list, the
# note's count, the list's length). Add one only with a README erratum that
# states both counts.
KNOWN_ERRATA = {
    "2026-10-09-engine-upgrade": {
        ("regenerated_exclusions", 19, 18),
        ("excluded_rechecked", 16, 17),
    },
}

# The counts the parser reads from the notes that give them in digits, so the
# property is not vacuous. 2026-10-12's "the 2026-09-29 recheck" is a date.
NOTE_COUNTS = {
    "2026-10-09-engine-upgrade": {
        ("regenerated_exclusions", 19),
        ("excluded_rechecked", 16),
    },
    "2026-10-12-engine-upgrade": {
        ("regenerated_exclusions", 9),
        ("excluded_rechecked", 12),
    },
    "2026-10-22-engine-upgrade": {("excluded_rechecked", 16)},
}


def counts_in(text: str) -> set[tuple[str, int]]:
    """The (list, count) pairs a text states in digits."""
    return {(COUNTED_LISTS[word], int(number)) for number, word in COUNT.findall(text)}


def note_counts(actions: dict) -> set[tuple[str, int]]:
    """The (list, count) pairs the top-level note states in digits."""
    note = actions.get("note")
    return counts_in(note) if isinstance(note, str) else set()


def note_count_mismatches(actions: dict) -> set[tuple[str, int, int]]:
    """Each (list, the note's count, the list's length) that disagree."""
    return {
        (name, count, len(actions.get(name, [])))
        for name, count in note_counts(actions)
        if count != len(actions.get(name, []))
    }


def erratum_section(readme: str) -> str | None:
    """The text under "## Erratum", up to the next heading of level 1 or 2."""
    match = re.search(r"^## Erratum[ \t]*\n(.*?)(?=^#{1,2} |\Z)", readme, re.M | re.S)
    return match.group(1) if match else None


def erratum_gaps(readme: str, mismatches) -> set[tuple[str, int]]:
    """Each (list, count) from the mismatches that the erratum does not state."""
    section = erratum_section(readme)
    stated = counts_in(section) if section is not None else set()
    needed = {(name, n) for name, count, length in mismatches for n in (count, length)}
    return needed - stated


def _folder(path: Path) -> str:
    return path.parent.relative_to(AUDITS).as_posix()


@pytest.mark.parametrize("path", ACTIONS_FILES, ids=_folder)
def test_the_note_counts_what_the_lists_hold(path):
    folder = _folder(path)
    actions = json.loads(path.read_text())
    expected = KNOWN_ERRATA.get(folder, set())
    assert note_count_mismatches(actions) == expected
    if expected:
        readme = (path.parent / "README.md").read_text()
        assert erratum_gaps(readme, expected) == set()


def test_the_property_reads_every_audit_and_each_note_with_counts():
    folders = {_folder(path) for path in ACTIONS_FILES}
    assert set(KNOWN_ERRATA) <= folders
    assert set(NOTE_COUNTS) <= folders
    read = {
        _folder(path): note_counts(json.loads(path.read_text()))
        for path in ACTIONS_FILES
    }
    assert {folder: read[folder] for folder in NOTE_COUNTS} == NOTE_COUNTS


def test_the_checker_flags_a_count_the_lists_do_not_hold():
    actions = {
        "regenerated_exclusions": [{}, {}],
        "excluded_rechecked": [{}, {}, {}],
        "note": "2 regenerations of engine-defect records; 4 rechecks.",
    }
    assert note_count_mismatches(actions) == {("excluded_rechecked", 4, 3)}
    actions["note"] = "2 regenerations and 1 recheck."
    assert note_count_mismatches(actions) == {("excluded_rechecked", 1, 3)}
    actions["note"] = "2 regenerations and 3 rechecks."
    assert note_count_mismatches(actions) == set()


def test_the_erratum_states_each_mismatched_count_under_its_own_heading():
    mismatches = {("excluded_rechecked", 16, 17)}
    stated = (
        "# Audit\n\n## Erratum\n\n"
        "The note says 16 rechecks; the list holds 17\nrechecks.\n"
    )
    assert erratum_gaps(stated, mismatches) == set()
    nested = "## Erratum\n\n### Rechecks\n\n16 rechecks, then 17 rechecks.\n"
    assert erratum_gaps(nested, mismatches) == set()
    both = {("excluded_rechecked", 16), ("excluded_rechecked", 17)}
    above = "# Audit\n\nThe note says 16 rechecks and 17 rechecks.\n\n## Erratum\n"
    assert erratum_gaps(above, mismatches) == both
    below = (
        "## Erratum\n\nSee the notes.\n\n## Notes\n\n16 rechecks, then 17 rechecks.\n"
    )
    assert erratum_gaps(below, mismatches) == both
    assert erratum_gaps("16 rechecks, then 17 rechecks.\n", mismatches) == both


def test_the_checker_counts_a_missing_list_as_empty_and_skips_no_note():
    assert note_count_mismatches({"note": "1 regeneration."}) == {
        ("regenerated_exclusions", 1, 0)
    }
    assert note_count_mismatches({"excluded_rechecked": [{}]}) == set()
    assert note_count_mismatches({"note": "No exclusion is regenerated."}) == set()


def test_the_checker_reads_a_count_across_extra_spaces_and_line_breaks():
    note = "12  rechecks;\t9\nregenerations"
    assert note_counts({"note": note}) == {
        ("excluded_rechecked", 12),
        ("regenerated_exclusions", 9),
    }


def test_the_checker_skips_numbers_joined_to_dates_versions_and_pull_requests():
    note = "the 2026-09-29 recheck; 2.38.6 rechecks; #10052 regenerations"
    assert note_counts({"note": note}) == set()
