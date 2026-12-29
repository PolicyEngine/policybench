"""Every reading behind the accepted answers, run on two engines.

A *reading* is one household with each of its open facts read in one way. The engine was
asked for it as a few changes to the household's inputs, and the accepted answers are
made from what it gave. A release that takes its references from a later engine has to
show that this one gives the same for every one of them. This module works out from the
lock itself (policybench/locked_lists.py) which readings there are, and takes from each
engine's own result files what it gave. The script that writes the comparison and the
driver that checks it both go through here, so the driver takes no count, no digest and
no difference from the file at its word.

``asked`` is a JSON file, {household: {"facts": [{"id", "states": [{"name", "ops",
"less"}]}]}}, plain or gzipped. ``gave`` is the engine's answer to it, gzipped:
{"stamp": {"policyengine-us": version}, "failed": [], "households": {household:
{"facts": [[id, [state's name]]], "outputs": [name], "combinations": [[[state's place],
[amount]]], "facts_sha256": the request's mark}}}. An output that starts with "+" is a
working that the lists' own rules read, and the others are answers. A household's name
can have a part after "#".

The mark is the sha256 of what the household was asked and of the run's own stamp, as
the engine's script writes the two (``mark_of``), so a result fits one request alone.
The stamp says which key, builder, conventions and script the run used. Every run has to
have those of the lock's own results.

Where the engine has a state's law wrong, some households were run with the law put
right. The stamp then names the files that did it, "corrections": {name: sha256}. A
file made of several runs has such a household's own stamp under "corrected":
{household: {"stamp": ...}}. The corrections are part of a reading: the same inputs run
without them, with one more or with another version of one are another reading.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from policybench.locked_lists import LockError, Manifest, is_sha256
from policybench.strict_records import is_amount

RECORD_NAME = "reference_readings.json"
FACTS_NAME = "facts.json"
# Two states of one fact that had each other's name when the engine was asked. The
# lists give both their right names.
RENAMED = {
    ("115", "exempt:head"): {
        "own state's bonds": "another state's bonds",
        "another state's bonds": "own state's bonds",
    }
}
WORKING = "+"
# Household, and the sha256 of what the engine was asked for and of the corrections it
# ran with, cut to 16 digits.
Reading = tuple[str, str]
Corrections = dict[str, str]
# Where a result file is, what the engine was asked, and what it gave.
ResultFile = tuple[str, bytes, bytes]
# What a stamp says of the way a run was made, the same in every result of a lock. Its
# script can be one of several (``script_sha256``).
RUN = ("key_sha256", "builder_sha256", "states_sha256", "repo_commit", "added", "held")
SCRIPT = "script_sha256"


class ReadingsError(ValueError):
    """Results that don't show what every reading gives on an engine."""


def unpacked(raw: bytes) -> object:
    return json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)


def asks(state: dict) -> tuple[list[tuple[list, str]], dict]:
    """What one state of a fact changes in the household's inputs: each change with its
    text, and the names to leave out of a list."""
    return [(op, json.dumps(op)) for op in state.get("ops", [])], state.get("less", {})


def own_stamp(answers: dict, household: str) -> dict:
    """What a result file says about the run behind one of its households."""
    return answers.get("corrected", {}).get(household, answers)["stamp"]


def corrections_of(answers: dict, household: str) -> Corrections:
    """The corrections that the engine ran with for this household."""
    held = own_stamp(answers, household).get("corrections", {})
    if not isinstance(held, dict) or not all(map(is_sha256, held.values())):
        raise ReadingsError(f"{household}: its corrections need a sha256 each")
    return held


def reading(
    household: str, states: Iterable[tuple[list, dict]], corrections: Corrections
) -> Reading:
    """The reading in which these states of a household's facts hold together, each as
    ``asks`` gives it, on an engine with these corrections. Its name follows from them
    and from what the engine is asked for alone, so two combinations of facts that ask
    for the same are one reading.

    Two facts may add to one input. They may not set it to two values, nor may one set
    what another adds to."""
    texts, less, held = [], {}, {}
    for ops, leave_out in states:
        for op, text in ops:
            at = op[1], op[2]
            old = held.get(at)
            if old and "set" in (op[0], old[0]):
                if old != op:
                    raise ReadingsError(f"two facts of {household} disagree on {at}")
                continue
            held[at] = op
            texts.append(text)
        for variable, names in leave_out.items():
            less[variable] = sorted({*less.get(variable, []), *names})
    what = [sorted(texts), less, *([corrections] if corrections else [])]
    text = json.dumps(what, sort_keys=True)
    return household, hashlib.sha256(text.encode()).hexdigest()[:16]


def of_household(
    household: str, entry: dict, facts: list[dict], corrections: Corrections
) -> set[Reading]:
    """The readings of one household. ``entry`` is its part of the table of
    combinations, one byte a fact with the place of the fact's state, and ``facts`` the
    facts that the engine was asked about. The table has more: the ones that only change
    what a return shows, on which no engine ran."""
    width, picks = len(entry["facts"]), base64.b64decode(entry["picks"])
    if not width or not picks or len(picks) % width:
        raise LockError(f"household {household}'s combinations are cut short")
    place = {name: i for i, (name, _) in enumerate(entry["facts"])}
    held = []
    for fact in facts:
        asked = {state["name"]: asks(state) for state in fact["states"]}
        before = RENAMED.get((household, fact["id"]), {})
        at = place[fact["id"]]
        held.append((at, [asked.get(before.get(n, n)) for n in entry["facts"][at][1]]))
    rows = (picks[i : i + width] for i in range(0, len(picks), width))
    found = set()
    for picked in {tuple(row[at] for at, _ in held) for row in rows}:
        states = [named[i] for i, (_, named) in zip(picked, held, strict=True)]
        if None in states:
            raise LockError(f"household {household} has a state that no engine ran")
        found.add(reading(household, states, corrections))
    return found


def mark_of(asked: dict, stamp: dict) -> str:
    """The mark that the engine's script gives to one household's result."""
    run = {name: value for name, value in stamp.items() if name != "at"}
    text = json.dumps(asked, sort_keys=True) + json.dumps(run, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def locked_files(manifest: Manifest) -> Iterator[ResultFile]:
    """The result files behind the lists, as the lock names them."""
    shown = Path(manifest.run["results shown"])
    for path in sorted(manifest.pins):
        if path.endswith(".json.gz") and Path(path).is_relative_to(shown):
            asked = manifest.read(path.removesuffix(".gz"))
            yield path, asked, manifest.read(path)


@dataclass(frozen=True)
class LockedRuns:
    """How the engine ran for the lists, from the result files of the lock alone: the
    corrections of each household, the names of the outputs that some result of it has,
    what every stamp says of the run, and the scripts that made the results."""

    corrections: dict[str, Corrections]
    outputs: dict[str, frozenset[str]]
    run: dict[str, object]
    scripts: frozenset[str]


def locked_runs(manifest: Manifest) -> LockedRuns:
    corrections: dict[str, Corrections] = {}
    outputs: dict[str, frozenset[str]] = {}
    runs, scripts = [], set()
    for path, _, gave in locked_files(manifest):
        answers = unpacked(gave)
        for name, given in answers["households"].items():
            household = name.partition("#")[0]
            held = corrections_of(answers, household)
            if corrections.setdefault(household, held) != held:
                raise LockError(
                    f"the lock's results have household {household} with corrections "
                    f"and without them, or with others: {path}"
                )
            had = outputs.get(household, frozenset())
            outputs[household] = had | frozenset(given["outputs"])
            stamp = own_stamp(answers, household)
            scripts.add(stamp.get(SCRIPT))
            run = {name: stamp.get(name) for name in RUN}
            if run not in runs:
                runs.append(run)
    if len(runs) != 1 or None in [*runs[0].values(), *scripts]:
        raise LockError(
            f"the lock's results come from {len(runs)} kinds of run, or don't say "
            "which key, builder, conventions and script they used"
        )
    return LockedRuns(corrections, outputs, runs[0], frozenset(scripts))


def _step_of(manifest: Manifest, wrote: Path) -> dict:
    """The record of the step that wrote a file of the lock, once it says that the step
    ended well and wrote this very file."""
    step = json.loads(manifest.read(wrote.with_name("done.json")))
    if (
        step.get("gave") != 0
        or step.get("wrote", {}).get(str(wrote)) != manifest.pins[str(wrote)]
    ):
        raise LockError(f"{wrote.parent}/done.json doesn't say that it wrote {wrote}")
    return step


def expected_readings(
    manifest: Manifest, record_sha256: str, runs: LockedRuns
) -> set[Reading]:
    """Every reading behind the locked record of accepted answers with this sha256,
    worked out from the table of combinations that the record was made from."""
    record = manifest.named(record_sha256, RECORD_NAME)
    read = _step_of(manifest, record)["read"]
    tables = [p for p in read if Path(p).name == "joined.json.gz"]
    if len(tables) != 1:
        raise LockError(
            f"{record.parent} doesn't name the one table of combinations that its "
            "record was made from"
        )
    others = [
        path for path, sha256 in read.items() if manifest.pins.get(path) != sha256
    ]
    if others:
        raise LockError(
            f"the record was made from other files than the lock's: {others}"
        )
    _step_of(manifest, Path(tables[0]))
    table = unpacked(manifest.read(tables[0]))["households"]
    facts = unpacked(manifest.read(Path(manifest.run["results shown"], FACTS_NAME)))
    if not table or not set(table) <= set(facts) or not set(table) <= set(runs.outputs):
        raise LockError("the lock's table, facts and results are of other households")
    found: set[Reading] = set()
    for household, entry in table.items():
        found |= of_household(
            household, entry, facts[household]["facts"], runs.corrections[household]
        )
    return found


class Results:
    """What one engine gave for each of ``wanted``: ``amounts``, by reading, taken from
    one result file after another (``add``). Each file has to say that this very version
    gave all that it was asked for, in the way that the lock's own results were made
    (``runs``). Files that hold the same reading have to agree in every amount."""

    def __init__(self, version: str, wanted: set[Reading], runs: LockedRuns):
        self.version, self.wanted, self.runs = version, wanted, runs
        self.amounts: dict[Reading, dict[str, float]] = {}
        self.files: dict[Reading, list[str]] = {}
        self.count = 0

    def add(self, file: ResultFile) -> int:
        """How many amounts this file gives that none before it gave."""
        where, asked, gave = file
        questions, answers = unpacked(asked), unpacked(gave)
        before = self.count
        self._check_run(where, answers)
        if set(answers["households"]) != set(questions):
            raise ReadingsError(f"{where} has other households than were asked for")
        for name, given in answers["households"].items():
            household = name.partition("#")[0]
            facts = questions[name]["facts"]
            stamp = own_stamp(answers, household)
            if given.get("facts_sha256") != mark_of(questions[name], stamp):
                raise ReadingsError(
                    f"{where}: {name} wasn't worked out from what this file asked, or "
                    "not in the run that its stamp names"
                )
            if given["facts"] != [
                [fact["id"], [state["name"] for state in fact["states"]]]
                for fact in facts
            ]:
                raise ReadingsError(
                    f"{where}: {name} has other states than were asked for"
                )
            held = corrections_of(answers, household)
            states = [[asks(state) for state in fact["states"]] for fact in facts]
            for places, amounts in given["combinations"]:
                picked = [held_[i] for held_, i in zip(states, places, strict=True)]
                this = reading(household, picked, held)
                if this in self.wanted:
                    self._hold(where, this, given["outputs"], amounts)
        return self.count - before

    def _check_run(self, where: str, answers: dict) -> None:
        households = {name.partition("#")[0] for name in answers["households"]}
        stamps = [answers["stamp"], *(own_stamp(answers, h) for h in households)]
        others = {s.get("policyengine-us") for s in stamps} - {self.version}
        if others or answers["failed"]:
            raise ReadingsError(
                f"{where} comes from {', '.join(map(str, others)) or self.version}, "
                f"not {self.version}, or something in it failed "
                f"({len(answers['failed'])})"
            )
        for stamp in stamps:
            odd = [n for n in RUN if stamp.get(n) != self.runs.run[n]]
            odd += [SCRIPT] * (stamp.get(SCRIPT) not in self.runs.scripts)
            if odd:
                raise ReadingsError(
                    f"{where} was made in another way than the lock's results: "
                    f"{', '.join(odd)}"
                )

    def _hold(self, where: str, this: Reading, outputs: list, amounts: list) -> None:
        if len(amounts) != len(outputs) or not all(map(is_amount, amounts)):
            raise ReadingsError(
                f"{where}: {this} lacks an amount, or has one that isn't a number"
            )
        held = self.amounts.setdefault(this, {})
        size = len(held)
        for output, amount in zip(outputs, amounts, strict=True):
            if held.setdefault(output, amount) != amount:
                raise ReadingsError(
                    f"{this} has two amounts for {output}: {held[output]!r} in "
                    f"{' or '.join(self.files.get(this, [where]))}, and {amount!r} in "
                    f"{where}"
                )
        self.count += len(held) - size
        self.files.setdefault(this, []).append(where)

    def whole(self) -> dict[Reading, dict[str, float]]:
        """The amounts, once every reading is there with the right corrections."""
        lacks = sorted(self.wanted - self.amounts.keys())
        if lacks:
            raise ReadingsError(
                f"{len(lacks)} of {len(self.wanted)} readings have no result on "
                f"{self.version} with the lists' corrections, such as {lacks[:3]}"
            )
        return self.amounts


def lists_results(
    manifest: Manifest,
    version: str,
    more: Iterable[ResultFile],
    wanted: set[Reading],
    runs: LockedRuns,
) -> dict[Reading, dict[str, float]]:
    """What the lists' own engine gave for every reading: from the lock's results, and
    for readings that the lists' own scripts put together from others, from ``more``,
    the runs that locked_lists.json names. No other file can stand in for the first. The
    others have to have every output that the lock's results have of a household."""
    results = Results(version, wanted, runs)
    for file in locked_files(manifest):
        results.add(file)
    locked = set(results.amounts)
    for file in more:
        results.add(file)
    for this in results.amounts.keys() - locked:
        lacks = runs.outputs[this[0]] - results.amounts[this].keys()
        if lacks:
            raise ReadingsError(f"{this} lacks {sorted(lacks)}, which the lock has")
    return results.whole()


def amounts_digest(amounts: dict[str, float], names: Iterable[str]) -> str:
    """One reading's result: the sha256 of these amounts, each to its last digit."""
    text = json.dumps({n: repr(float(amounts[n]) + 0.0) for n in sorted(names)})
    return hashlib.sha256(text.encode()).hexdigest()


class Compared:
    """What two engines give for the same readings: ``digests``, each reading's result
    on the first and on the second, ``amounts``, how many were compared, ``moves``, each
    one that isn't the same as (reading, its name, before, after), and ``largest``, the
    largest difference between two of them.

    Every answer has to be there on both. A working counts where the first engine's run
    kept it: the later run may keep more of them than any rule reads."""

    def __init__(self, one: dict[Reading, dict], other: dict[Reading, dict]):
        self.digests: dict[Reading, tuple[str, str]] = {}
        self.amounts, self.largest = 0, 0.0
        self.moves: list[tuple[Reading, str, float, float]] = []
        for name in sorted(one):
            before, after = one[name], other[name]
            answers = [{n for n in x if n[:1] != WORKING} for x in (before, after)]
            if (
                not answers[0]
                or answers[0] != answers[1]
                or not set(before) <= set(after)
            ):
                raise ReadingsError(f"{name} has other amounts on the two engines")
            self.amounts += len(before)
            for output, amount in before.items():
                if after[output] != amount:
                    self.moves.append((name, output, amount, after[output]))
                    self.largest = max(self.largest, abs(after[output] - amount))
            self.digests[name] = (
                amounts_digest(before, before),
                amounts_digest(after, before),
            )
