"""Read a release's docs/<name>/release.json, the facts set on release day.

The release tag, the snapshot date, the engine and the base release are known
only when a release is built. A release keeps them in one file, and its scripts
and tests read them here, so none of them types a tag, a date or an engine
version. Until release day the file holds stand-ins and says so with
``"rehearsal": true``.
"""

from __future__ import annotations

import datetime
import json
import re
from dataclasses import dataclass, fields
from pathlib import Path

from policybench.release_tags import TAG_PATTERN

_HEX64 = re.compile(r"[0-9a-f]{64}")
_FORMS = {
    "release_tag": (TAG_PATTERN, "dashboard-data-YYYYMMDD[a-z]"),
    "audit_dir": (
        re.compile(r"\d{4}-\d{2}-\d{2}-[a-z0-9-]+"),
        "the name of a folder in reference_audit/",
    ),
    "engine_version": (re.compile(r"\d+\.\d+\.\d+"), "a version such as 1.2.3"),
    "core_version": (re.compile(r"\d+\.\d+\.\d+"), "a version such as 1.2.3"),
    "base_tag": (TAG_PATTERN, "dashboard-data-YYYYMMDD[a-z]"),
    "base_sha256": (_HEX64, "a sha256"),
    "base_commit": (re.compile(r"[0-9a-f]{40}"), "a full commit"),
    "list_sha256": (_HEX64, "a sha256"),
    "rulings_sha256": (_HEX64, "a sha256"),
}


# What rulings_sha256 holds until the rulings are written and approved. No file has it.
UNSET_SHA256 = "0" * 64


class ReleaseFactsError(SystemExit):
    """The facts file is missing a fact, holds a wrong one, or is a rehearsal's."""


@dataclass(frozen=True)
class ReleaseFacts:
    rehearsal: bool
    release_tag: str
    snapshot_date: str
    # A folder name: the engine upgrade is reference_audit/<audit_dir>/.
    audit_dir: str
    # Bare version numbers of policyengine-us and policyengine-core.
    engine_version: str
    core_version: str
    base_tag: str
    base_sha256: str
    # The commit on main that published the base release.
    base_commit: str
    # The approved list of answers the release drops from scoring.
    list_sha256: str
    # The approved rulings.json, or UNSET_SHA256 until there is one.
    rulings_sha256: str
    note: str

    @property
    def release_day(self) -> str:
        """The tag's day, YYYYMMDD. The tag may end with a letter."""
        return _tag_day(self.release_tag)

    @property
    def base_day(self) -> str:
        return _tag_day(self.base_tag)

    @property
    def engine(self) -> str:
        """The engine as reference records name it."""
        return f"policyengine-us {self.engine_version}"


def _tag_day(tag: str) -> str:
    return tag.removeprefix("dashboard-data-")[:8]


def _is_day(value: object) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def load_release_facts(path: Path) -> ReleaseFacts:
    """The facts at ``path``, each present once and in its form."""

    def refuse(why: str) -> None:
        raise ReleaseFactsError(f"{path}: {why}")

    def once(pairs: list[tuple]) -> dict:
        names = [name for name, _ in pairs]
        if len(names) != len(set(names)):
            refuse("a fact is given twice")
        return dict(pairs)

    if not Path(path).is_file():
        refuse("no such file; the release's facts are not written")
    try:
        held = json.loads(
            Path(path).read_text(encoding="utf-8"), object_pairs_hook=once
        )
    except json.JSONDecodeError as error:
        refuse(f"not JSON ({error})")
    wanted = {field.name for field in fields(ReleaseFacts)}
    if not isinstance(held, dict) or set(held) != wanted:
        got = set(held) if isinstance(held, dict) else set()
        refuse(
            f"must hold exactly {sorted(wanted)}; missing {sorted(wanted - got)}, "
            f"extra {sorted(got - wanted)}"
        )
    if not isinstance(held["rehearsal"], bool):
        refuse(f"rehearsal is {held['rehearsal']!r}, not true or false")
    if not isinstance(held["note"], str) or not held["note"].strip():
        refuse("note must be text")
    if not _is_day(held["snapshot_date"]):
        refuse(f"snapshot_date is {held['snapshot_date']!r}, not a YYYY-MM-DD day")
    for name, (form, words) in _FORMS.items():
        value = held[name]
        if not isinstance(value, str) or form.fullmatch(value) is None:
            refuse(f"{name} is {value!r}, not {words}")
    facts = ReleaseFacts(**held)
    for name, day in (("release_tag", facts.release_day), ("base_tag", facts.base_day)):
        if not _is_day(f"{day[:4]}-{day[4:6]}-{day[6:]}"):
            refuse(f"{name} {held[name]!r} names no real day")
    if facts.release_tag <= facts.base_tag:
        refuse(
            f"release_tag {facts.release_tag} does not come after base_tag "
            f"{facts.base_tag}"
        )
    return facts


def refuse_rehearsal(facts: ReleaseFacts, step: str) -> None:
    """Stop ``step`` while the facts are a rehearsal's stand-ins."""
    if facts.rehearsal:
        raise ReleaseFactsError(
            f'{step} stops: release.json still says "rehearsal": true, so '
            f"{facts.release_tag} and the facts beside it are stand-ins. Fill in the "
            "release's own facts and set it to false."
        )


# What a file says while its text is still to be written.
STAND_IN_MARK = "STAND-IN"
PLACEHOLDER = re.compile(r"\[\s*lead\b", re.I)  # "[LEAD: ...]" in any spacing or case


def refuse_marks(data: object, name: str, facts: ReleaseFacts) -> None:
    """Stop if ``data``, read from the file ``name``, still holds made-up text.

    A rehearsal's inputs are full of it, so a rehearsal passes. In a release, no
    key and no value at any depth may hold the stand-in mark or a placeholder.
    Every reader of a hand-written release input calls this on the whole file,
    so a mark left in one field stops the release whatever the file's own flags
    say.
    """
    if facts.rehearsal:
        return
    found = _marked(data, "")
    if found:
        count = (
            "1 place still holds"
            if len(found) == 1
            else (f"{len(found)} places still hold")
        )
        more = f", and {len(found) - 3} more" if len(found) > 3 else ""
        raise ReleaseFactsError(
            f"{name}: {count} stand-in or placeholder text: "
            f"{'; '.join(found[:3])}{more}. Replace it before the release."
        )


def _marked(data: object, place: str) -> list[str]:
    """Where stand-in or placeholder text sits, in the file's own order."""
    if isinstance(data, str):
        if STAND_IN_MARK not in data and not PLACEHOLDER.search(data):
            return []
        shown = data if len(data) <= 60 else data[:57] + "..."
        return [f"{place or 'the file'} ({shown!r})"]
    if isinstance(data, dict):
        return [
            hit
            for key, value in data.items()
            for hit in (
                *_marked(key, f"a key in {place or 'the file'}"),
                *_marked(value, f"{place}.{key}" if place else str(key)),
            )
        ]
    if isinstance(data, (list, tuple)):
        return [
            hit
            for index, value in enumerate(data)
            for hit in _marked(value, f"{place}[{index}]")
        ]
    return []
