"""The release's texts and lists that a person has to read, held to the bytes that an
outside reader approved.

Most of a release's inputs are bound to something approved: ``release.json`` names the
approved ``rulings.json``, and that names the finished list, the accepted answers and
the published words. No script can tell who set the sha256 in ``release.json``, so
``rulings.json`` is here too, and so are the files that are bound to nothing else
(``FILES``, and the spec's corrected explanations). A script or a person makes them from
approved sources, and a wrong word or a fact on the wrong list would still fit every
other file. So an outside reader gets them in a folder, the packet, whose
``SENT.sha256`` lists each file with its sha256. ``REVIEWED.json`` in the release's
audit folder says which packet, and which job the reader's report came from:

  {"schema_version": 2, "rehearsal": false,
   "packet": "~/reviews/the/packet", "job": "20260102-030405-its-name"}

It gives no sha256 and approves nothing by itself. The report (``REPORT``) and the list
(``SENT``) are copied beside it, byte for byte. Everything is worked out from those two:
the report has to approve, and say in a line of its own that it read this very list
(policybench/outside_review.py), and every file has to be in the list, once, at its own
place under ``PLACE``, with the sha256 that it has now. The driver also reads the
originals (``check_originals``): the report has to be what that job's last attempt
delivered in that packet, the list has to be the one that is there, and so does every
file. The paper, which is rendered where there may be no such folder, takes the copies.

The driver does all this before each step, the first and the freeze included.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from policybench.locked_lists import digest, is_home_path
from policybench.outside_review import (
    JOB,
    ReviewError,
    check_report,
    delivered,
    reviewed_line,
)
from policybench.strict_records import read_record

FILENAME = "REVIEWED.json"
KEYS = {"schema_version", "rehearsal", "packet", "job"}
# By their place in the audit folder.
REPORT = "review/REPORT.md"
SENT = "review/SENT.sha256"
FILES = (
    "hand_corrected_narratives.json",
    "locked_lists.json",
    "public_text.json",
    "rulings.json",
    "state_tables.json",
    "verification/accepted_answers_check.json",
    "verification/guessing_controls.json",
)
# The spec holds other lists, which the release fills as it goes. This part is written
# before the stage, and is a file of its own in the packet.
WORDING = "spec_wording.json"
# Where the packet has the checkout's files.
PLACE = "files/W"
# What the report says that it read, after the sha256 of the packet's list.
REVIEWED = "release texts, tables and controls"
_SENT_LINE = re.compile(r"([0-9a-f]{64})  (?:\./)?(\S.*)")


class ReviewedFilesError(ValueError):
    """A file that the outside reader hasn't approved as it stands."""


def wording_text(spec: dict) -> bytes:
    """The spec's corrected explanations as the packet has them: the same bytes whatever
    their field order or indentation in the spec."""
    items = spec.get("wording") or []
    text = json.dumps(
        items, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=1
    )
    return f"{text}\n".encode()


def in_checkout(audit: Path, name: str) -> str:
    """A file's place in the checkout, which the packet keeps."""
    return f"reference_audit/{audit.name}/{name}"


def as_they_stand(audit: Path, spec: dict) -> dict[str, bytes]:
    """The bytes that each file has now, by its place in the checkout. It approves
    nothing."""
    there = [name for name in FILES if (audit / name).is_file()]
    return {
        **{in_checkout(audit, name): (audit / name).read_bytes() for name in there},
        in_checkout(audit, WORDING): wording_text(spec),
    }


def sent_files(raw: bytes) -> dict[str, str]:
    """The sha256 of each file in a packet, as its list gives them."""
    found: dict[str, str] = {}
    for line in raw.decode().splitlines():
        match = _SENT_LINE.fullmatch(line)
        if match is None or match[2] in found:
            raise ReviewedFilesError(f"{SENT} has a wrong line: {line[:90]!r}")
        found[match[2]] = match[1]
    return found


def _sent(sent: dict[str, str], place: str) -> str | None:
    """The sha256 under which the packet has a file of the checkout."""
    return sent.get(f"{PLACE}/{place}")


class Review:
    """The outside reader's review of a release's own files, from the audit folder."""

    def __init__(self, audit: Path, *, rehearsal: bool | None = None):
        """``rehearsal`` is what release.json says, where the caller has it."""
        self.audit, self.where = audit, f"{audit.name}/{FILENAME}"
        if not (audit / FILENAME).is_file():
            raise ReviewedFilesError(
                f"{self.where} is missing, so nobody has approved the release's own "
                "texts and lists"
            )
        doc = read_record((audit / FILENAME).read_bytes(), FILENAME)
        if not isinstance(doc, dict) or doc.keys() != KEYS:
            raise ReviewedFilesError(f"{self.where} needs exactly {sorted(KEYS)}")
        made_up = doc["rehearsal"] is True and doc["packet"] is doc["job"] is None
        named = is_home_path(doc["packet"]) and isinstance(doc["job"], str)
        if (
            type(doc["schema_version"]) is not int
            or doc["schema_version"] != 2
            or not isinstance(doc["rehearsal"], bool)
            or not (made_up or (named and JOB.fullmatch(doc["job"])))
        ):
            raise ReviewedFilesError(f"{self.where} isn't in the form its module gives")
        if rehearsal is not None and doc["rehearsal"] is not rehearsal:
            raise ReviewedFilesError(
                f"{self.where} says rehearsal {doc['rehearsal']}, and release.json "
                "doesn't"
            )
        self.packet, self.job = doc["packet"], doc["job"]
        missing = [name for name in (REPORT, SENT) if not (audit / name).is_file()]
        if missing:
            raise ReviewedFilesError(
                f"{audit.name} has no {' or '.join(missing)}: copy the reader's report "
                "and the packet's list there"
            )
        self.report = (audit / REPORT).read_bytes()
        self.sent_list = (audit / SENT).read_bytes()
        line = reviewed_line(digest(self.sent_list), REVIEWED)
        try:
            check_report(self.report, line, f"{audit.name}/{REPORT}")
        except ReviewError as error:
            raise ReviewedFilesError(str(error)) from None
        self.sent = sent_files(self.sent_list)

    def check_files(self, spec: dict) -> tuple[str, ...]:
        """The names in ``FILES`` that the folder has, once each, and the spec's
        explanations, are as the reader had them."""
        problems: dict[str, list[str]] = {}
        for place, raw in as_they_stand(self.audit, spec).items():
            read = _sent(self.sent, place)
            if read is None:
                problems.setdefault("the reader never had these", []).append(place)
            elif read != digest(raw):
                problems.setdefault("these changed after the review", []).append(place)
        gone = [
            in_checkout(self.audit, name)
            for name in FILES
            if not (self.audit / name).is_file()
            and _sent(self.sent, in_checkout(self.audit, name)) is not None
        ]
        if gone:
            problems["the reader had these, and they aren't there"] = gone
        if problems:
            said = "; ".join(f"{why}: {', '.join(n)}" for why, n in problems.items())
            raise ReviewedFilesError(f"{self.where}: {said}")
        return tuple(name for name in FILES if (self.audit / name).is_file())

    def check_originals(self, spec: dict) -> None:
        """The copies here are what the reader was sent and what the last attempt of the
        reader's job delivered, and the packet has each file under review as it stands.
        It only reads. A rehearsal's made-up review has no originals."""
        if self.packet is None:
            return
        packet = Path(self.packet).expanduser()
        sent = packet / "SENT.sha256"
        if not sent.is_file() or sent.read_bytes() != self.sent_list:
            raise ReviewedFilesError(
                f"{self.audit.name}/{SENT} isn't the list in {self.packet}"
            )
        try:
            report = delivered(self.job, packet)
        except ReviewError as error:
            raise ReviewedFilesError(str(error)) from None
        if report != self.report:
            raise ReviewedFilesError(
                f"{self.audit.name}/{REPORT} isn't what job {self.job}'s last attempt "
                "delivered"
            )
        lacks = [
            place
            for place, raw in as_they_stand(self.audit, spec).items()
            if not (packet / PLACE / place).is_file()
            or (packet / PLACE / place).read_bytes() != raw
        ]
        if lacks:
            raise ReviewedFilesError(
                f"{self.packet} lacks these at {PLACE}, or has them otherwise: "
                f"{', '.join(lacks)}"
            )


def approved_record(audit: Path, name: str) -> object:
    """One of ``FILES`` as JSON, once its bytes are the approved ones."""
    path = audit / name
    if not path.is_file():
        raise ReviewedFilesError(f"{audit.name}/{name} is missing")
    raw = path.read_bytes()
    if _sent(Review(audit).sent, in_checkout(audit, name)) != digest(raw):
        raise ReviewedFilesError(
            f"{audit.name}/{name} isn't as an outside reader approved it: {SENT} "
            "gives another sha256, or none"
        )
    return read_record(raw, name)
