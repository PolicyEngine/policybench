"""Which lock of the accepted answers a release goes by.

The lists of accepted answers are worked out in many steps. A lock is a manifest that
names every file behind them by its sha256, and no model is scored on the lists before
it. A correction makes new lists and a new lock, and the earlier one stays where it is,
as whole as before. ``FILENAME`` in the release's audit folder names the one that
counts:

  {"schema_version": 2,
   "freeze": "~/where/the/manifest/is/FREEZE.json",
   "freeze_sha256": "of the manifest",
   "review": {"packet": "~/reviews/the/packet", "job": "20260102-030405-its-name"},
   "worked_out_with": "policyengine-us 1.2.3",
   "first_sweep": "~/where/that/sweep/is/computed.csv",
   "first_sweep_sha256": "of that engine's own sweep of the references",
   "more_runs": [{"asked": "~/a.json", "asked_sha256": "...",
                  "gave": "~/a.json.gz", "gave_sha256": "..."}]}

``review`` is the outside reader's job on this very manifest (``require_approved``;
policybench/outside_review.py). A rehearsal's made-up lock has null there. The lists
that a correction replaced are in ``RETIRED``, and no release goes by one of them.

``worked_out_with`` is the engine behind the lists. ``first_sweep`` is the
``computed.csv`` that this engine's own reference sweep wrote first. A release can take
its references from a later engine, whose sweep has the same form and the same outputs,
so nothing in the table itself would show that one was given for the other. The receipt
that the sweep left beside its first output does.

``more_runs`` are result files of the same engine that the lock doesn't name: readings
that the lists' own scripts put together from others, run once more by themselves so
that they can be compared with a later engine. It is empty where there are none.

The converter that writes the release's inputs, the page that its maintainer is sent and
the release's driver all read this file, and each refuses any other lock or sweep. The
outside reader approves it with the release's own texts and lists.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from policybench.outside_review import (
    JOB,
    ReviewError,
    check_report,
    delivered,
    reviewed_line,
)
from policybench.strict_records import read_record

FILENAME = "locked_lists.json"
KEYS = {
    "schema_version",
    "freeze",
    "freeze_sha256",
    "review",
    "worked_out_with",
    "first_sweep",
    "first_sweep_sha256",
    "more_runs",
}
RUN_KEYS = {"asked", "asked_sha256", "gave", "gave_sha256"}
# What the report on a lock says that it read, after the manifest's sha256.
REVIEWED = "lock"
# Beside a sweep's first output, by the script that ran it.
RECEIPT = ".draft.json"
# The locks of the lists that a correction replaced. They stay as they are, and no
# release goes by them.
RETIRED = {
    "6c8a1f1298f1ba17367b09282d77ee3334b9160c0c5bb2ee3c9be77fa7731c4a": (
        "the first lists, of December 23, 2026"
    ),
    "3959cf1ecf965a1def31abf06e633ceec5d5d453e7b2b4e70a9955c47be7ca02": (
        "the lists of December 27, 2026, before five households were corrected"
    ),
}
PREFIX = "policyengine-us "
ENGINE = re.compile(re.escape(PREFIX) + r"\d+\.\d+\.\d+")
SHA256 = re.compile("[0-9a-f]{64}")


class LockError(ValueError):
    """A lock, or a file behind it, that isn't the one the release goes by."""


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def is_sha256(value: object) -> bool:
    return isinstance(value, str) and SHA256.fullmatch(value) is not None


def is_engine(value: object) -> bool:
    return isinstance(value, str) and ENGINE.fullmatch(value) is not None


def is_home_path(value: object) -> bool:
    """A file under the home folder of whoever runs the release, as "~/a/b"."""
    return (
        isinstance(value, str) and value[:2] == "~/" and ".." not in Path(value).parts
    )


def run_problems(entries: object, name: str) -> list[str]:
    """What is wrong with a list of result files, each with what it answers."""
    if not isinstance(entries, list) or not all(
        isinstance(entry, dict)
        and entry.keys() == RUN_KEYS
        and all(is_home_path(entry[n]) for n in ("asked", "gave"))
        and all(is_sha256(entry[f"{n}_sha256"]) for n in ("asked", "gave"))
        for entry in entries
    ):
        return [f"{name} needs a list of files, each with {sorted(RUN_KEYS)}"]
    return []


def _is_review(value: object) -> bool:
    return value is None or (
        isinstance(value, dict)
        and value.keys() == {"packet", "job"}
        and is_home_path(value["packet"])
        and isinstance(value["job"], str)
        and JOB.fullmatch(value["job"]) is not None
    )


def read_lock(audit: Path) -> dict:
    """The release's lock, once the file has its form. A rehearsal goes by the same
    one: a made-up lock has no manifest with its sha256."""
    path, where = audit / FILENAME, f"{audit.name}/{FILENAME}"
    if not path.is_file():
        raise LockError(f"{where} is missing, so nothing says which lock counts")
    lock = read_record(path.read_bytes(), FILENAME)
    if not isinstance(lock, dict) or lock.keys() != KEYS:
        raise LockError(f"{where} needs exactly {sorted(KEYS)}")
    wrong = [
        name
        for name, fits in {
            "schema_version": type(lock["schema_version"]) is int
            and lock["schema_version"] == 2,
            "freeze": is_home_path(lock["freeze"]),
            "freeze_sha256": is_sha256(lock["freeze_sha256"]),
            "review": _is_review(lock["review"]),
            "worked_out_with": is_engine(lock["worked_out_with"]),
            "first_sweep": is_home_path(lock["first_sweep"]),
            "first_sweep_sha256": is_sha256(lock["first_sweep_sha256"]),
            "more_runs": not run_problems(lock["more_runs"], "more_runs"),
        }.items()
        if not fits
    ]
    if wrong:
        raise LockError(
            f"{where} has the wrong {', '.join(wrong)}: "
            f"{ {name: lock[name] for name in wrong} }"
        )
    if lock["freeze_sha256"] in RETIRED:
        raise LockError(
            f"{where} names a lock that no longer counts: it holds "
            f"{RETIRED[lock['freeze_sha256']]}"
        )
    return lock


def require_approved(lock: dict, *, rehearsal: bool) -> None:
    """An outside reader approved this very lock, and the sweep named beside it is the
    one that its engine's own run left a receipt for. It only reads."""
    if lock["review"] is None:
        if not rehearsal:
            raise LockError(f"{FILENAME} names no outside review of the lock")
    else:
        packet, job = lock["review"]["packet"], lock["review"]["job"]
        try:
            report = delivered(job, Path(packet).expanduser())
            line = reviewed_line(lock["freeze_sha256"], REVIEWED)
            check_report(report, line, f"job {job}'s report on the lock")
        except ReviewError as error:
            raise LockError(str(error)) from None
    sweep = Path(lock["first_sweep"]).expanduser()
    receipt = sweep.with_name(sweep.name + RECEIPT)
    if not sweep.is_file() or not receipt.is_file():
        raise LockError(f"{lock['first_sweep']} or its receipt {receipt.name} is gone")
    left = read_record(receipt.read_bytes(), receipt.name)
    made = left.get("engine"), left.get("first_output_sha256")
    want = lock["worked_out_with"].removeprefix(PREFIX), lock["first_sweep_sha256"]
    if made != want or digest(sweep.read_bytes()) != want[1]:
        raise LockError(
            f"{FILENAME} gives {want[1]} as {lock['worked_out_with']}'s own first "
            f"sweep, and the receipt of {lock['first_sweep']} has {made}"
        )


def require_sweep(lock: dict, raw: bytes, engine: object) -> None:
    """``raw`` is the reference sweep of the engine behind the lists, and ``engine`` is
    that engine."""
    if engine != lock["worked_out_with"]:
        raise LockError(
            f"the lists were worked out with {engine}, and {FILENAME} says "
            f"{lock['worked_out_with']}"
        )
    if digest(raw) != lock["first_sweep_sha256"]:
        raise LockError(
            f"this isn't {engine}'s own sweep of the references: its sha256 is "
            f"{digest(raw)}, and {FILENAME} gives {lock['first_sweep_sha256']}"
        )


class Manifest:
    """The manifest of the lock that counts, and the files it names."""

    def __init__(self, lock: dict, raw: bytes | None = None):
        if raw is None:
            path = Path(lock["freeze"]).expanduser()
            if not path.is_file():
                raise LockError(f"the lock's manifest isn't at {lock['freeze']}")
            raw = path.read_bytes()
        if digest(raw) != lock["freeze_sha256"]:
            raise LockError(
                f"another lock counts: this manifest's sha256 is {digest(raw)}, and "
                f"{FILENAME} gives {lock['freeze_sha256']}"
            )
        try:
            doc = json.loads(raw)
            self.run: dict[str, str] = doc["run"]
            self.pins = {step["path"]: step["sha256"] for step in doc["steps"]}
        except (KeyError, TypeError, ValueError) as error:
            raise LockError(f"{lock['freeze']} isn't a lock's manifest") from error

    def read(self, path: Path | str) -> bytes:
        """The bytes of one file that the lock names, as they were when it was made."""
        path = Path(path)
        if str(path) not in self.pins:
            raise LockError(f"the lock doesn't name {path}")
        raw = path.read_bytes() if path.is_file() else b""
        if digest(raw) != self.pins[str(path)]:
            raise LockError(f"{path} isn't as the lock has it")
        return raw

    def named(self, sha256: str, name: str) -> Path:
        """The one file called ``name`` that the lock gives this sha256."""
        found = [p for p, pin in self.pins.items() if pin == sha256]
        found = [Path(p) for p in found if Path(p).name == name]
        if len(found) != 1:
            raise LockError(
                f"the lock names {len(found)} files {name} with sha256 {sha256}, not 1"
            )
        return found[0]
