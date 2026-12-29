"""Which engines gave a release's accepted answers.

No sweep of the references computes the other accepted answers. Their record says which
policyengine-us they were worked out with (``engine``). Where the references come from
another one, every reading behind the answers has to be run again on that one first, and
give the same amounts, to the last digit. ``FILENAME`` in the release's audit folder is
the comparison, as ``compared`` makes it from the engines' own result files:

  {"schema_version": 3, "rehearsal": false,
   "freeze_sha256": "of the lock's manifest",
   "reference_readings_sha256": "of the record of accepted answers",
   "worked_out_with": "policyengine-us 1.2.3",
   "run_again_on": "policyengine-us 1.3.0",
   "results": [{"asked": "~/a.json", "asked_sha256": "...",
                "gave": "~/a.json.gz", "gave_sha256": "..."}],
   "amounts": 24000, "largest_difference": 0.0,
   "readings": {"000": {"0123456789abcdef": ["sha256 of what the first engine gave",
                                             "sha256 of what the other gave"]}}}

``results`` are the later engine's. The lists' own engine has none here: what it gave
comes from the lock's own result files, and from the few that ``locked_lists.json``
names beside the lock, so no other file can take their place.

Nobody writes it by hand, and nobody has to believe it. ``accepted_engines`` checks that
it is about this record, this lock and these two engines, and that no reading in it
moved. ``check_again`` then makes the whole file a second time: it works out from the
lock which readings there have to be, and takes every digest and the largest difference
from the result files. The driver does both. A checkout without the result files, such
as the one that renders the paper, can do the first.

A build's sidecar repeats both engines, and this file's sha256, under
``accepted_readings``. Whatever prints an engine of the accepted answers takes it from
there (``said``), so nobody types a version.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path

from policybench.engine_readings import (
    Compared,
    Reading,
    ReadingsError,
    ResultFile,
    Results,
    expected_readings,
    lists_results,
    locked_runs,
)
from policybench.locked_lists import (
    PREFIX,
    LockError,
    Manifest,
    digest,
    is_engine,
    is_sha256,
    read_lock,
    run_problems,
)
from policybench.reference_record import within_half_a_cent
from policybench.strict_records import is_amount, read_record, same

# By its place in the audit folder.
FILENAME = "verification/accepted_answers_check.json"
KEYS = {
    "schema_version",
    "rehearsal",
    "freeze_sha256",
    "reference_readings_sha256",
    "worked_out_with",
    "run_again_on",
    "results",
    "amounts",
    "largest_difference",
    "readings",
}
_READING = re.compile("[0-9a-f]{16}")


class AcceptedEnginesError(ValueError):
    """Nothing says that the accepted answers hold on the references' engine."""


def _readings_problems(readings: object) -> tuple[int, list[str]]:
    """How many readings the file has, and what is wrong with them."""
    if not isinstance(readings, dict) or not readings:
        return 0, ["it has no reading"]
    count = moved = 0
    for household, entries in readings.items():
        if not isinstance(entries, dict) or not entries:
            return 0, [f"household {household} has no reading"]
        for name, pair in entries.items():
            if (
                not _READING.fullmatch(name)
                or not isinstance(pair, list)
                or len(pair) != 2
                or not all(map(is_sha256, pair))
            ):
                return 0, [f"household {household}'s {name} needs a sha256 per engine"]
            count += 1
            moved += pair[0] != pair[1]
    return count, [f"{moved} of {count} readings moved"] if moved else []


def form_problems(check: object, *, rehearsal: bool) -> list[str]:
    """What is wrong with the file by itself."""
    if not isinstance(check, dict) or check.keys() != KEYS:
        return [f"needs exactly {sorted(KEYS)}"]
    problems = []
    if type(check["schema_version"]) is not int or check["schema_version"] != 3:
        problems.append("schema_version isn't 3")
    if check["rehearsal"] is not rehearsal:
        problems.append(
            f"says rehearsal {check['rehearsal']}, and release.json doesn't"
        )
    engines = [
        n for n in ("worked_out_with", "run_again_on") if not is_engine(check[n])
    ]
    problems += [f"{name} isn't an engine such as {PREFIX}1.2.3" for name in engines]
    if not engines and check["worked_out_with"] == check["run_again_on"]:
        problems.append("both runs are on one engine")
    problems += [
        f"{name} isn't a sha256"
        for name in ("freeze_sha256", "reference_readings_sha256")
        if not is_sha256(check[name])
    ]
    if check["results"] == []:
        problems.append("results name no file")
    problems += run_problems(check["results"], "results")
    count, wrong = _readings_problems(check["readings"])
    problems += wrong
    if count and (type(check["amounts"]) is not int or check["amounts"] < count):
        problems.append(f"amounts is {check['amounts']!r}, for {count} readings")
    gap = check["largest_difference"]
    if not is_amount(gap) or gap != 0:
        problems.append(f"largest_difference is {gap!r}, and it has to be 0")
    return problems


def _engine_of(raw: bytes) -> str:
    record = read_record(raw, "the record of accepted answers")
    named = record.get("engine") if isinstance(record, dict) else None
    if not is_engine(named):
        raise AcceptedEnginesError(
            "the record of accepted answers must say, as engine, which engine they "
            f"were worked out with; it says {named!r}"
        )
    return named


def accepted_engines(audit: Path, raw: bytes, engine: str, *, rehearsal: bool) -> dict:
    """What a sidecar says of the engines behind the record ``raw``, for references from
    ``engine``: the one that the answers were worked out with, and where that is another
    one, the run that gave the same amounts on ``engine``. Raises AcceptedEnginesError
    where the two differ and ``audit`` has no such run of this very record, or where
    they are the same and it has one."""
    named, path = _engine_of(raw), audit / FILENAME
    if named == engine:
        if path.is_file():
            raise AcceptedEnginesError(
                f"the accepted answers were worked out with the references' {engine}, "
                f"and {FILENAME} is about another engine: take it out"
            )
        return {"engine_version": named}
    if not path.is_file():
        raise AcceptedEnginesError(
            f"the accepted answers were worked out with {named} and the references "
            f"come from {engine}: run every reading again on that, and make {FILENAME} "
            "from the results"
        )
    held = path.read_bytes()
    check = read_record(held, FILENAME)
    problems = form_problems(check, rehearsal=rehearsal)
    if not problems:
        try:
            lock = read_lock(audit)
        except LockError as error:
            raise AcceptedEnginesError(str(error)) from None
        want = {
            "freeze_sha256": lock["freeze_sha256"],
            "reference_readings_sha256": digest(raw),
            "worked_out_with": named,
            "run_again_on": engine,
        }
        problems = [
            f"{name} is {check[name]}, not {value}"
            for name, value in want.items()
            if check[name] != value
        ]
    if problems:
        raise AcceptedEnginesError(f"{FILENAME}: {'; '.join(problems)}")
    return {
        "engine_version": named,
        "run_again": {
            "engine_version": engine,
            "readings": sum(map(len, check["readings"].values())),
            "sha256": digest(held),
        },
    }


def _result_files(entries: Iterable[dict], lock: Manifest) -> Iterable[ResultFile]:
    """The bytes of each result file, as the comparison or the lock's file names it, and
    as the lock does where the lists were made from that very file."""
    for entry in entries:
        found = []
        for name in ("asked", "gave"):
            path = Path(entry[name]).expanduser()
            raw = path.read_bytes() if path.is_file() else b""
            pins = {entry[f"{name}_sha256"], lock.pins.get(str(path), digest(raw))}
            if pins != {digest(raw)}:
                raise ReadingsError(f"{entry[name]} is missing or was changed")
            found.append(raw)
        yield entry["gave"], found[0], found[1]


def compared(
    lock: dict, raw: bytes, other: str, files: list[dict], *, rehearsal: bool
) -> tuple[dict, list[tuple], dict[Reading, dict[str, float]]]:
    """The comparison for the record ``raw`` of the engine that the lists were worked
    out with and ``other``, whose result files are ``files``, every amount that moved,
    and what the other engine gave. The first engine's amounts come from the lock alone.
    It stops for no move: ``form_problems`` does, on what it returns."""
    first, manifest = lock["worked_out_with"], Manifest(lock)
    runs = locked_runs(manifest)
    wanted = expected_readings(manifest, digest(raw), runs)
    more = _result_files(lock["more_runs"], manifest)
    before = lists_results(manifest, first.removeprefix(PREFIX), more, wanted, runs)
    again = Results(other.removeprefix(PREFIX), wanted, runs)
    for file in _result_files(files, manifest):
        again.add(file)
    after = again.whole()
    both = Compared(before, after)
    readings: dict[str, dict[str, list[str]]] = {}
    for (household, name), pair in sorted(both.digests.items()):
        readings.setdefault(household, {})[name] = list(pair)
    check = {
        "schema_version": 3,
        "rehearsal": rehearsal,
        "freeze_sha256": lock["freeze_sha256"],
        "reference_readings_sha256": digest(raw),
        "worked_out_with": first,
        "run_again_on": other,
        "results": list(files),
        "amounts": both.amounts,
        "largest_difference": both.largest,
        "readings": readings,
    }
    return check, both.moves, after


def comparison_text(check: dict) -> str:
    """How the file is written: a line for each household."""
    head = {name: value for name, value in check.items() if name != "readings"}
    rows = ",\n".join(
        f"  {json.dumps(household)}: {json.dumps(entries)}"
        for household, entries in check["readings"].items()
    )
    return f'{json.dumps(head, indent=1)[:-2]},\n "readings": {{\n{rows}\n }}\n}}\n'


def check_again(
    audit: Path,
    raw: bytes,
    whole_dollars: Mapping[tuple[str, str], float],
    *,
    rehearsal: bool,
) -> None:
    """The comparison in ``audit`` is what the lock and the result files give for the
    record ``raw``: exactly the readings behind the lists, each with these results on
    the two engines. ``accepted_engines`` has checked the file's form before this.

    Every reading has the whole dollars that the question shows. ``whole_dollars`` is
    the references that the release says were worked out from those, by output, and the
    second engine has to give each of them, to within half a cent, in some reading of
    its household."""
    check = read_record((audit / FILENAME).read_bytes(), FILENAME)
    other, files = check["run_again_on"], check["results"]
    try:
        again, _, gave = compared(
            read_lock(audit), raw, other, files, rehearsal=rehearsal
        )
    except (LockError, ReadingsError) as error:
        raise AcceptedEnginesError(f"{FILENAME}: {error}") from None
    if not same(again, check):
        there, wanted = (
            {(h, name) for h, entries in doc["readings"].items() for name in entries}
            for doc in (check, again)
        )
        wrong = sorted(name for name in KEYS if not same(again[name], check[name]))
        raise AcceptedEnginesError(
            f"{FILENAME} isn't what the lock and the results give, in {wrong}: it "
            f"lacks {len(wanted - there)} readings that the lists rest on, and has "
            f"{len(there - wanted)} others"
        )
    shown = {
        (scenario, variable)
        for (scenario, variable), value in whole_dollars.items()
        for (household, _), amounts in gave.items()
        if scenario == f"scenario_{household}"
        and variable in amounts
        and within_half_a_cent(variable, value, amounts[variable])
    }
    lacks = sorted(set(whole_dollars) - shown)
    if lacks:
        raise AcceptedEnginesError(
            f"{other} gives an amount more than half a cent from these references in "
            f"every reading on whole dollars: {lacks}"
        )


def said(accepted: dict) -> str:
    """How the accepted answers came about, from a sidecar's ``accepted_readings``."""
    words = f"worked out with {accepted['engine_version']}"
    again = accepted.get("run_again")
    if again is None:
        return words
    number = again["engine_version"].removeprefix(PREFIX)
    return f"{words} and run again on {number} with the same results"
