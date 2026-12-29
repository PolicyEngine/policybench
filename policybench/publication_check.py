"""What a release's publication check has to be: its form, its reference build and its
table.

``sweep_timing.py check`` writes one of two records. Where the references' engine is
still the newest on PyPI, no sweep runs, and the record says that and nothing else
(``STILL_NEWEST``). Where a newer one is out, it gives every output on both
(``COMPARED``). A record of the first form with a table beside it, or of the second in
which a scored output differs, isn't one that lets a release out (``checked_form``).

It also writes which build it ran on and where its table is. A record's own path isn't
followed. The hashes beside it are the ones that the release's build is held to, so a
check of another folder would go unread. The release's driver and the paper both take
the form and the two places from here.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
from pathlib import Path

BUILD_FOLDER = "reference-build"
# The record's keys where the references' engine was still the newest.
STILL_NEWEST = frozenset(
    {"engine", "result", "build", "build_sha256", "scored_outputs"}
)
# And where a newer one swept the references too: the sweep, its table and the counts.
COMPARED = (STILL_NEWEST - {"result"}) | {
    "engine_installed_at_utc",
    "engine_installed_evidence",
    "check_computed",
    "check_computed_sha256",
    "check_sweep",
    "output_at_utc",
    "output",
    "output_sha256",
    "outputs",
    "same",
    "differ",
    "scored_same",
    "scored_differ",
    "excluded_differ",
    "max_abs_delta",
}
# The figures of the second form that follow from its table.
FIGURES = (
    "outputs",
    "same",
    "differ",
    "scored_outputs",
    "scored_same",
    "scored_differ",
    "excluded_differ",
    "max_abs_delta",
)
# What an exception was once ruled on in: a release on an engine that a newer one
# contradicts. There is none, so a file left from it would speak of another release.
LEFT_OVER = ("publication_moves.json", "publication_ruling.json")


class PublicationCheckError(ValueError):
    """The check's record isn't one that lets this release out."""


def still_newest(engine: str) -> str:
    """What the record says where no newer engine is out."""
    return (
        f"policyengine-us {engine}, the reference engine, was still the newest release "
        "when PolicyBench read PyPI"
    )


def refuse_left_over(audit: Path) -> None:
    """``audit``, the release's audit folder, has no file of the exception."""
    found = [name for name in LEFT_OVER if (audit / name).exists()]
    if found:
        raise PublicationCheckError(
            f"{audit.name} has {' and '.join(found)}, and no release may stay on an "
            "engine that a newer one contradicts: take it out"
        )


def checked_form(audit: Path, check: dict, engine: str) -> bool:
    """Whether a publication check compared a newer engine with the references' own,
    ``engine``, once the record has exactly the form that sweep_timing.py writes for
    that, or for no newer one, and no scored output differs."""
    refuse_left_over(audit)
    ran = check.get("engine")
    differ = check.get("scored_differ")
    if differ:
        raise PublicationCheckError(
            f"policyengine-us {ran} moves scored outputs {differ[:5]}: do not publish"
        )
    keys = STILL_NEWEST if ran == engine else COMPARED
    if check.keys() != keys:
        raise PublicationCheckError(
            f"the publication check of policyengine-us {ran} has "
            f"{sorted(check.keys() - keys)} too many and lacks "
            f"{sorted(keys - check.keys())}: run the check again"
        )
    if ran == engine:
        if check["result"] != still_newest(engine):
            raise PublicationCheckError(
                f"the publication check says {check['result']!r}, and it writes "
                f"{still_newest(engine)!r}"
            )
        return False
    if differ != [] or check["scored_same"] != check["scored_outputs"]:
        raise PublicationCheckError(
            f"policyengine-us {ran} gives {check['scored_same']} of "
            f"{check['scored_outputs']} scored outputs the same value"
        )
    return True


def checked_build(root: Path, audit: Path, check: dict) -> Path:
    """The reference build of the release whose audit folder is ``audit``, relative to
    ``root``, once a publication check (``check``) says that it ran on that very
    folder."""
    build = root / audit / BUILD_FOLDER
    named = check.get("build")
    if not isinstance(named, str) or (root / named).resolve() != build.resolve():
        raise PublicationCheckError(
            f"the publication check ran on {named!r}, and the release's reference "
            f"build is {audit / BUILD_FOLDER}: run the check again on that folder"
        )
    return build


def checked_table(root: Path, audit: Path, check: dict) -> Path:
    """A publication check's table, at the one place that sweep_timing.py writes it for
    the engine it ran, with the bytes that the record gives."""
    engine = str(check["engine"]).replace(".", "_")
    place = audit / f"verification/publication_check_{engine}.csv"
    table = root / place
    named = check["output"]
    if not isinstance(named, str) or (root / named).resolve() != table.resolve():
        raise PublicationCheckError(
            f"the publication check names {named!r} as its table, and it writes {place}"
        )
    raw = table.read_bytes()
    if hashlib.sha256(raw).hexdigest() != check["output_sha256"]:
        raise PublicationCheckError(f"{named} isn't the check's table")
    told, found = {name: check.get(name) for name in FIGURES}, figures(raw)
    wrong = [name for name in FIGURES if not _same(told[name], found[name])]
    if wrong:
        raise PublicationCheckError(
            f"the publication check's record doesn't fit its table, in {wrong}: it "
            f"says { {n: told[n] for n in wrong} }, and the table gives "
            f"{ {n: found[n] for n in wrong} }"
        )
    return table


def _same(told: object, found: object) -> bool:
    """One figure of the record, of the kind that the script writes."""
    kinds = (int, float) if isinstance(found, float) else (type(found),)
    return type(told) in kinds and told == found


def figures(raw: bytes) -> dict:
    """Every figure of a record that follows from its table, worked out from the values
    alone: which outputs differ, how many, and by how much at most. The table's own
    columns ``same`` and ``delta`` have to say the same."""
    rows = list(csv.DictReader(io.StringIO(raw.decode(), newline="")))
    differ, scored, largest = [], set(), 0.0
    for row in rows:
        name = f"{row['scenario_id']}|{row['variable']}"
        before, after = float(row["reference_value"]), float(row["value"])
        delta = after - before
        if (
            not math.isfinite(delta)
            or float(row["delta"]) != delta
            or row["same"] != str(before == after)
            or row["scored"] not in ("True", "False")
        ):
            raise PublicationCheckError(f"{name}'s line in the check's table is wrong")
        largest = max(largest, abs(delta))
        if before != after:
            differ.append(name)
        if row["scored"] == "True":
            scored.add(name)
    moved = [name for name in differ if name in scored]
    return {
        "outputs": len(rows),
        "same": len(rows) - len(differ),
        "differ": differ,
        "scored_outputs": len(scored),
        "scored_same": len(scored) - len(moved),
        "scored_differ": moved,
        "excluded_differ": [name for name in differ if name not in scored],
        "max_abs_delta": largest,
    }


def checked_sweep(root: Path, check: dict, table: Path) -> None:
    """The newer engine's own sweep is the file that the record names, and the table has
    its values. That file isn't committed, so only the driver can look."""
    named = check["check_computed"]
    path = root / str(named)
    if not isinstance(named, str) or not path.is_file():
        raise PublicationCheckError(f"the newer engine's sweep isn't at {named!r}")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != check["check_computed_sha256"]:
        raise PublicationCheckError(f"{named} isn't the sweep that the check read")

    def values(text: bytes, column: str) -> dict[tuple[str, str], float]:
        rows = csv.DictReader(io.StringIO(text.decode(), newline=""))
        return {(r["scenario_id"], r["variable"]): float(r[column]) for r in rows}

    if values(raw, "recomputed") != values(table.read_bytes(), "value"):
        raise PublicationCheckError(
            f"the check's table has other values than {named}, the newer engine's sweep"
        )
