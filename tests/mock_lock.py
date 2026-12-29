"""A made-up lock of accepted answers, with the results of two engines behind it, for
the tests of policybench/locked_lists.py, engine_readings.py and accepted_engines.py.

One household has two facts, and the lists take three of the four ways to read them
together. Each result file is written as the engine's own script writes it. ``home`` is
the test's home folder, since a lock and a comparison name their files from there."""

import base64
import gzip
import json
from pathlib import Path

from policybench.engine_readings import mark_of
from policybench.locked_lists import FILENAME, PREFIX, RECEIPT, REVIEWED, digest
from policybench.outside_review import APPROVED, READER, reviewed_line

OLD, NEW = "policyengine-us 1.2.3", "policyengine-us 1.10.0"
PAID = {
    "id": "paid",
    "states": [
        {"name": "alone", "ops": []},
        {"name": "shared", "ops": [["set", "person", "premium", 600.0]]},
    ],
}
TOWN = {
    "id": "town",
    "states": [
        {"name": "inside", "ops": [["add", "tax_unit", "local", 5.0]]},
        {"name": "outside", "ops": [], "less": {"local": ["wages"]}},
    ],
}
# A fact that only changes what the return shows: no engine ran on it.
SHOWN = ["form", ["short", "long"]]
OUTPUTS = ["snap", "ssi", "+working"]
AMOUNTS = {
    (0, 0): [100.25, 0.0, 7.0],
    (0, 1): [90.5, 0.0, 7.0],
    (1, 1): [80.0, 1.0, 6.0],
}


def packed(doc) -> bytes:
    return gzip.compress(json.dumps(doc).encode(), mtime=0)


def table(picks=((0, 0, 0), (0, 0, 1), (0, 1, 0), (1, 1, 1))) -> dict:
    """The table of combinations: one byte a fact, in the order of its own facts."""
    named = [[f["id"], [s["name"] for s in f["states"]]] for f in (PAID, TOWN)]
    raw = base64.b64encode(bytes(place for row in picks for place in row)).decode()
    return {"households": {"001": {"facts": [*named, SHOWN], "picks": raw}}}


ASKED = {"001#first": {"facts": [PAID, TOWN]}}


def stamp(version: str, corrections: dict | None = None, **changes) -> dict:
    """What a run says about itself. ``corrections`` are the files that put the law
    right on the engine, each with its sha256."""
    held = {} if corrections is None else {"corrections": corrections}
    how = {f"{name}_sha256": digest(name.encode()) for name in ("key", "builder")}
    how |= {f"{name}_sha256": digest(name.encode()) for name in ("states", "script")}
    how |= {"repo_commit": "0" * 40, "added": {}, "held": 0, "at": "2026-01-02"}
    return {"policyengine-us": version, **how, **held, **changes}


def result(
    version: str,
    amounts=AMOUNTS,
    outputs=OUTPUTS,
    corrections=None,
    asked=ASKED,
    **changes,
) -> dict:
    """What an engine gave, for the two facts of household 001. Each household has the
    mark of what it was asked and of its own run's stamp."""
    facts = [[f["id"], [s["name"] for s in f["states"]]] for f in (PAID, TOWN)]
    rows = [[list(places), list(values)] for places, values in amounts.items()]
    home = {"facts": facts, "outputs": list(outputs), "combinations": rows}
    doc = {
        "stamp": stamp(version, corrections),
        "failed": [],
        "households": {"001#first": home},
    }
    doc |= changes
    for name, given in doc["households"].items():
        own = doc.get("corrected", {}).get(name.partition("#")[0], doc)["stamp"]
        given["facts_sha256"] = mark_of(asked[name], own)
    return doc


def review(home: Path, packet: Path, job: str, report: str, attempt=1, **changes):
    """What the outside reader's job leaves behind: a MOCK."""
    run = home / ".subfleet/jobs" / job / f"a{attempt}"
    for folder in (run, packet):
        folder.mkdir(parents=True, exist_ok=True)
    launch = {"cwd": str(packet), "argv": ["codex", "exec", "-m", READER]}
    launch |= {name: changes[name] for name in ("cwd", "argv") if name in changes}
    ended = {"rc": 0, "signal": None}
    ended |= {name: changes[name] for name in ("rc", "signal") if name in changes}
    (run / "deliverable.md").write_text(report)
    (run / "launch.json").write_text(json.dumps(launch))
    (run / "exit.json").write_text(json.dumps(ended))
    return run


class MockLock:
    """The folder ``home/work`` with the lock's files, and the lock and the comparison
    in ``audit``. ``old`` is the engine behind the lists, ``new`` the release's own."""

    def __init__(self, home: Path, audit: Path | None = None, old=OLD, new=NEW):
        self.home, self.work, self.audit = home, home / "work", audit or home / "audit"
        self.old, self.new = old, new
        for folder in ("chain/record", "chain/table", "shown", "new"):
            (self.work / folder).mkdir(parents=True)
        (self.audit / "verification").mkdir(parents=True, exist_ok=True)
        self.record = json.dumps({"engine": old, "households": []}).encode()
        self.asked = ASKED
        for folder, engine in (("shown", old), ("new", new)):
            self.put(f"{folder}/a.json", json.dumps(self.asked).encode())
            self.put(f"{folder}/a.json.gz", packed(result(engine.removeprefix(PREFIX))))
        facts = {"001": {"facts": [PAID, TOWN]}}
        self.put("shown/facts.json", json.dumps(facts).encode())
        self.swept(b"the first sweep")
        self.freeze(table())

    def put(self, name: str, raw: bytes) -> None:
        (self.work / name).write_bytes(raw)

    def swept(self, sweep: bytes) -> None:
        """The older engine's own first sweep, and the receipt that its run left."""
        self.sweep, engine = sweep, (self.old or OLD).removeprefix(PREFIX)
        left = {"engine": engine, "first_output_sha256": digest(sweep)}
        self.put("computed.csv", sweep)
        self.put(f"computed.csv{RECEIPT}", json.dumps(left).encode())

    def freeze(self, combinations: dict, gave: int = 0) -> None:
        """Writes the lock's manifest and the file that names it."""
        self.put("chain/record/reference_readings.json", self.record)
        self.put("chain/table/joined.json.gz", packed(combinations))
        joined = self.work / "chain/table/joined.json.gz"
        record = self.work / "chain/record/reference_readings.json"
        table = {str(joined): digest(joined.read_bytes())}
        wrote = {str(record): digest(self.record)}
        self.done("table", gave=0, read={}, wrote=table)
        self.done("record", gave=gave, read=table, wrote=wrote)
        self.pin()

    def done(self, step: str, **said) -> None:
        """What a step of the lists' build leaves beside its results."""
        self.put(f"chain/{step}/done.json", json.dumps(said).encode())

    def pin(self) -> None:
        """The lock's manifest over the files as they are, and the file naming it."""
        pinned = [p for f in ("chain", "shown") for p in (self.work / f).rglob("*.*")]
        steps = [{"path": str(p), "sha256": digest(p.read_bytes())} for p in pinned]
        run = {"results shown": str(self.work / "shown")}
        self.put("FREEZE.json", json.dumps({"run": run, "steps": steps}).encode())
        self.lock()

    def lock(self, **changes) -> dict:
        freeze = digest((self.work / "FREEZE.json").read_bytes())
        said = f"{APPROVED}\n\n{reviewed_line(freeze, REVIEWED)}\n"
        review(self.home, self.home / "lock-packet", "mock-lock", said)
        doc = {
            "schema_version": 2,
            "freeze": "~/work/FREEZE.json",
            "freeze_sha256": freeze,
            "review": {"packet": "~/lock-packet", "job": "mock-lock"},
            "worked_out_with": self.old,
            "first_sweep": "~/work/computed.csv",
            "first_sweep_sha256": digest(self.sweep),
            "more_runs": [],
            **changes,
        }
        (self.audit / FILENAME).write_text(json.dumps(doc))
        return doc

    def entry(self, name: str) -> dict:
        """One result file, as a comparison names it."""
        asked, gave = (self.work / f"{name}{end}" for end in (".json", ".json.gz"))
        return {
            "asked": f"~/work/{name}.json",
            "asked_sha256": digest(asked.read_bytes()),
            "gave": f"~/work/{name}.json.gz",
            "gave_sha256": digest(gave.read_bytes()),
        }

    def results(self) -> list[dict]:
        """The later engine's result files."""
        return [self.entry("new/a")]
