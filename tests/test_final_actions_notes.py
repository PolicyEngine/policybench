"""Each reference audit's final_actions.json note counts what its lists hold.

The note is the reviewer's free-text summary; the lists are what the build ran
on. Wherever a note gives a count of regenerations or rechecks in digits, that
count must equal the length of the list it describes. The one known exception,
the 2026-10-09 audit, is recorded in that folder's README erratum and stays as
written, because the frozen sidecars pin the file's sha256
(tests/test_reference_upgrade.py).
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
# A number joined to a date, version or pull request ("the 2026-09-29 recheck")
# is not a count.
COUNT = re.compile(r"(?<![\w#./-])(\d+) (regeneration|recheck)s?\b")

# 2026-10-09's note was written before CA scenario_099's state income tax moved
# from the regenerations to the rechecks. Each entry is (list, the note's
# count, the list's length).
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


def note_counts(actions: dict) -> set[tuple[str, int]]:
    """The (list, count) pairs the top-level note states in digits."""
    note = actions.get("note")
    if not isinstance(note, str):
        return set()
    return {(COUNTED_LISTS[word], int(number)) for number, word in COUNT.findall(note)}


def note_count_mismatches(actions: dict) -> set[tuple[str, int, int]]:
    """Each (list, the note's count, the list's length) that disagree."""
    return {
        (name, count, len(actions.get(name, [])))
        for name, count in note_counts(actions)
        if count != len(actions.get(name, []))
    }


def _folder(path: Path) -> str:
    return path.parent.relative_to(AUDITS).as_posix()


@pytest.mark.parametrize("path", ACTIONS_FILES, ids=_folder)
def test_the_note_counts_what_the_lists_hold(path):
    folder = _folder(path)
    actions = json.loads(path.read_text())
    expected = KNOWN_ERRATA.get(folder, set())
    assert note_count_mismatches(actions) == expected
    if expected:
        # The erratum names both the note's counts and the lists' counts.
        readme = " ".join((path.parent / "README.md").read_text().split())
        assert "## Erratum" in readme
        stale = dict((name, count) for name, count, _ in expected)
        held = dict((name, length) for name, _, length in expected)
        for counts in (stale, held):
            assert (
                f"{counts['regenerated_exclusions']} regenerations and "
                f"{counts['excluded_rechecked']} rechecks"
            ) in readme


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
    actions["note"] = "2 regenerations; of the 3 rechecks, 1 recheck moves."
    assert note_count_mismatches(actions) == {("excluded_rechecked", 1, 3)}
    actions["note"] = "2 regenerations and 3 rechecks."
    assert note_count_mismatches(actions) == set()


def test_the_checker_counts_a_missing_list_as_empty_and_skips_no_note():
    assert note_count_mismatches({"note": "1 regeneration."}) == {
        ("regenerated_exclusions", 1, 0)
    }
    assert note_count_mismatches({"excluded_rechecked": [{}]}) == set()
    assert note_count_mismatches({"note": "No exclusion is regenerated."}) == set()


def test_the_checker_skips_numbers_joined_to_dates_versions_and_pull_requests():
    note = "the 2026-09-29 recheck; 2.38.6 rechecks; #10052 regenerations"
    assert note_counts({"note": note}) == set()
