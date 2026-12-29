"""The answer key of the Claude Opus 5.6 and Claude Sonnet 5.6 release: only
approved answers leave the score or go back in it, no scored answer moves by more
than a cent unless a ruling corrects it, and at least one question has several accepted
answers.

The rulings, the list and the engine values here are made up unless a test says it
reads the committed files. The base key is the real one, read from git.
"""

from __future__ import annotations

import copy
import csv
import dataclasses
import importlib.util
import io
import json
import math
import re
import sys
from argparse import Namespace
from pathlib import Path

import pandas as pd
import pytest

import tests.test_reference_upgrade as chain
from policybench.adjudications import NO_VERDICT_KEYS
from policybench.cents import same_to_the_cent
from policybench.publication_check import LEFT_OVER
from policybench.reference_exclusions import (
    ENGINE_DEFECT,
    LATER_LAW,
    REQUIRED_FIELDS_BY_REASON,
    UNLISTED_INPUT,
)
from policybench.reference_record import recorded_source
from policybench.release_facts import (
    UNSET_SHA256,
    ReleaseFactsError,
    load_release_facts,
)
from policybench.saved_csv import read_csv
from policybench.strict_records import RecordError
from tests.second_engine_upgrade import Tree

ROOT = Path(__file__).resolve().parents[1]
REAL = load_release_facts(ROOT / "docs/claude56/release.json")
AUDIT = ROOT / "reference_audit" / REAL.audit_dir
SCRIPTS = AUDIT / "scripts"
CODES = (UNLISTED_INPUT, ENGINE_DEFECT, LATER_LAW)


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"claude56_{name}", SCRIPTS / name)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


builder = load("build_references_upgrade.py")
timing = load("sweep_timing.py")
narratives = load("narratives_upgrade.py")
defects = load("check_defect_still_fixed.py")
board = builder.drops
Unauthorized, Refusal = board.Unauthorized, builder.Refusal
DAY = REAL.snapshot_date


@pytest.fixture(scope="module")
def base():
    return builder.load_base()


@pytest.fixture(scope="module")
def outputs(base):
    """Scored outputs to work with: amounts of over $10, then yes/no answers. An
    output an earlier upgrade returned to the score is left out, because it can
    only leave again for a fact the prompt doesn't state
    (tests/test_reference_upgrade.py)."""
    excluded = {board.key_of(r) for r in base.exclusions["exclusions"]}
    returned = {
        board.key_of(entry)
        for revision in base.meta["revisions"]
        for entry in revision.get("regenerated_exclusions", [])
    }
    scored = {
        k: v for k, v in base.reference.values().items() if k not in excluded | returned
    }
    amounts = [k for k, v in scored.items() if v > 10 and not board.is_flag(k[1])]
    flags = [k for k in scored if board.is_flag(k[1])]
    return Namespace(amounts=amounts, flags=flags, scored=scored, excluded=excluded)


# The clock the made-up list's ruling times are on, and a time on DAY in UTC too.
ZONE, RULED_AT = "America/New_York", f"{DAY}T10:00"


# What the made-up files say keeps each drop out, in the form of a rechecked entry.
GROUND = {
    UNLISTED_INPUT: {"missing_fact": "whether the loan qualifies"},
    ENGINE_DEFECT: {"defect_remains": "the engine skips a limit"},
    LATER_LAW: {"later_figure": "a state notice of October 1, 2026"},
    "flag": {"missing_fact": "whether the child is in school"},
}
# The exclusion record's new rule. The base release's drops an answer that another
# reading would change, and this release scores such answers.
RULE = "An output is excluded only as a ruling says."
# The yes to the files that show the accepted answers, in the form the rulings hold it.
# Here the ruling every case has carries it, at the time the list gives that ruling.
YES = {
    "yes": True,
    "files": dict.fromkeys(sorted(board.YES_FILES), "a" * 64),
    "sent_at": f"{DAY}T14:00:00+00:00",
    "ruled_at": f"{DAY}T10:00:00-05:00",
}
# The sha256 of the made-up case's sweep. A test that reads the file gives its own.
SWEEP = "c" * 64
# What still keeps out the defect drop once the engine fixes its defect.
OPEN = {"missing_fact": "whether the worker paid the premium"}


def listed_name(k):
    """An output as the list names it."""
    return f"{k[0].removeprefix('scenario_')} {k[1]}"


class Case:
    """A made-up release: three drops under the agreed ruling and one with a ruling of
    its own, one answer a ruling keeps and one kept with no ruling, on a finished list,
    with real words. One question has two accepted answers. Change its parts, then
    ``seal`` the hashes. ``settle`` writes what becomes of each output, and what each
    ruling covers, to fit the other parts. ``rerun`` stands for the engine run that
    writes the other readings' values. The rulings are the approved ones as they stand,
    unless a test sets ``approved`` to the sha256 that release.json holds.
    ``approve_sweep`` approves ``computed`` as it stands, and ``settle`` does too."""

    rulings: dict = {}
    approved: str | None = None

    @property
    def facts(self):
        approved = self.approved or self.digest(self.rulings)
        return dataclasses.replace(self._facts, rulings_sha256=approved)

    @facts.setter
    def facts(self, facts):
        self._facts = facts

    def __init__(self, base, outputs):
        self.base = base
        self.keys = {
            UNLISTED_INPUT: outputs.amounts[0],
            ENGINE_DEFECT: outputs.amounts[1],
            LATER_LAW: outputs.amounts[2],
            "flag": outputs.flags[0],
        }
        self.kept, self.agreed = outputs.amounts[3], outputs.amounts[4]
        self.spare = outputs.amounts[5]
        self.facts = dataclasses.replace(REAL, rehearsal=False)
        value = outputs.scored
        engine = {
            "value_from": "engine",
            "engine": self.facts.engine,
            "source": self.facts.engine,
        }
        self.drops = [
            self.evidence(UNLISTED_INPUT, UNLISTED_INPUT, value, 50, engine),
            self.evidence(
                ENGINE_DEFECT,
                ENGINE_DEFECT,
                value,
                60,
                {**engine, "law": "1 U.S.C. 1", "upstream": "to be filed"},
            ),
            # Law published later may move the answer by cents.
            self.evidence(
                LATER_LAW, LATER_LAW, value, 0.09, {**engine, "law": "1 U.S.C. 2"}
            ),
            self.evidence(
                "flag",
                UNLISTED_INPUT,
                value,
                None,
                {
                    "value_from": "law",
                    "source": "reviewed legal reading",
                    "law": "1 C.F.R. 3",
                },
            ),
        ]
        self.text = {
            "schema_version": 1,
            "rehearsal": False,
            "about": "made up",
            "text": {
                f"{UNLISTED_INPUT}|other": {
                    "unlisted_input": GROUND[UNLISTED_INPUT]["missing_fact"],
                    "alternative_reading": "It is not said. This reading says so.",
                },
                f"{ENGINE_DEFECT}|other": {
                    "defect": GROUND[ENGINE_DEFECT]["defect_remains"],
                    "alternative_reading": "The law sets a limit.",
                    "unlisted_input": OPEN["missing_fact"],
                },
                f"{LATER_LAW}|other": {
                    "published": GROUND[LATER_LAW]["later_figure"],
                    "alternative_reading": "The notice gives another figure.",
                },
                "flag|other": {
                    "unlisted_input": GROUND["flag"]["missing_fact"],
                    "alternative_reading": "This reading says the child is not.",
                },
            },
            "records": {},
        }
        self.rulings = {
            "schema_version": 1,
            "rehearsal": False,
            "note": "made up",
            "list_sha256": "",
            "public_text_sha256": "",
            "reference_readings_sha256": "",
            "list_time_zone": ZONE,
            "rulings": {
                "d9001": {
                    "by": "Max",
                    "date": DAY,
                    "scope": "drop them",
                    **copy.deepcopy(YES),
                },
                "d9002": {"by": "Max", "date": DAY, "scope": "keep it"},
                "d9003": {"by": "Max", "date": DAY, "scope": "drop it"},
                "d9005": {"by": "Max", "date": DAY, "scope": "put it right"},
                "d9007": {"by": "Max", "date": DAY, "scope": "take any of these"},
                "d9008": {"by": "Max", "date": DAY, "scope": "leave these out"},
            },
            "outputs": [],
            "approved": [],
            "kept": [self.named(self.kept, decision="d9002")],
            "rechecked": [],
            "returned": [],
            "corrected": [],
            "first_sweep": {},
            "rule": RULE,
        }
        # Every ruling the case has had. rulings.json holds those that cover something.
        self.known: dict = {}
        read = {"first_gpt": "drop", "opus": "drop", "fresh_gpt": "not asked"}
        self.list = {
            "resolved": True,
            "key_value_questioned": [],
            "decisions": ["d9002", "d9003"],
            "to_fix": [],
            "agreed": {
                "ruling": {
                    "decision": "d9001",
                    "words": "drop agreed",
                    "ruled_at": RULED_AT,
                }
            },
            "table": {
                listed_name(k): {**read, "result": "drop"} for k in self.keys.values()
            },
        }
        self.line(self.agreed).update(read, result="keep")
        self.rule(self.keys["flag"], "drop", "d9003")
        self.rule(self.kept, "keep", "d9002")
        self.computed = dict(base.previous)
        self.open = outputs.amounts[-1]
        self.several(self.open)
        self.rerun()
        self.seal()

    def line(self, k) -> dict:
        return self.list["table"].setdefault(listed_name(k), {})

    def rule(self, k, ruling, decision, at=RULED_AT):
        """The list's line for an answer a person ruled on, in its finished form."""
        said = f"{ruling} {listed_name(k)}"
        found = {"ruling": ruling, "decision": decision, "words": said, "ruled_at": at}
        self.line(k).update(result=ruling, max=found)

    def named(self, k, **more):
        return {"scenario_id": k[0], "variable": k[1], **more}

    def evidence(self, name, code, value, move, more):
        k = self.keys[name]
        other = 1 - value[k] if move is None else value[k] + move
        return {
            **self.named(k),
            "reason_code": code,
            "mechanism": name,
            "reading": "other",
            "reference_value": value[k],
            "alternative_value": other,
            **more,
        }

    def look_again(self, k, value, ground=None):
        """This release's engine gives ``value`` for a drop, and a person names what
        keeps it dropped: ``ground``, or what its files say. Its other value then comes
        from the law."""
        self.computed[k] = value
        for entry in self.drops:
            if board.key_of(entry) == k and entry.pop("engine", None):
                law = {"value_from": "law", "source": "worked out from the law"}
                entry.update(law, law=entry.get("law", "1 C.F.R. 4"))
        self.rulings["rechecked"] = [
            *self.rulings["rechecked"],
            self.named(k, value=value, **(ground or self.ground(k))),
        ]
        self.rerun()
        self.seal()

    def ground(self, k):
        """What a drop's own files say keeps it out."""
        for name, key in self.keys.items():
            if key == k:
                return GROUND[name]
        (record,) = [
            r for r in self.base.exclusions["exclusions"] if board.key_of(r) == k
        ]
        ground, field = {
            UNLISTED_INPUT: ("missing_fact", "unlisted_input"),
            ENGINE_DEFECT: ("defect_remains", "defect"),
            LATER_LAW: ("later_figure", "published"),
        }[record["reason_code"]]
        return {ground: record[field]}

    def corrected_value(self):
        """The value the defect drop's evidence gives as the right one."""
        k = self.keys[ENGINE_DEFECT]
        (entry,) = [e for e in self.drops if board.key_of(e) == k]
        return entry["alternative_value"]

    def fix_defect(self, ground=None):
        """This release's engine gives the defect drop its corrected value, and the
        prompt still leaves out who paid."""
        k = self.keys[ENGINE_DEFECT]
        self.look_again(k, self.corrected_value(), ground or OPEN)
        return k

    def bring_back(self, k, because="settled", **more):
        """An earlier drop goes back in the score."""
        item = self.named(k, decision="d9005", because=because, **more)
        self.rulings["returned"] = sorted(
            [*self.rulings["returned"], item], key=board.key_of
        )
        self.settle()

    def correct(self, k, new, gives=None, whole=False, **more):
        """A ruling corrects a reference. ``gives`` is the engine's value where it isn't
        ``new``, which then comes from the law, or from the question's whole dollars."""
        other = {} if gives is None else {"engine_value": gives}
        self.computed[k] = new if gives is None else gives
        source = "engine" if gives is None else "whole dollars" if whole else "law"
        item = self.named(
            k,
            decision="d9005",
            old=self.base.reference.values()[k],
            new=new,
            source=source,
            cause=board.WHOLE_DOLLARS_CAUSE if whole else "made-up fix",
            basis="The law says so.",
            authorities=["1 U.S.C. 5"],
            # The four amounts that the source follows from, beside the engine's own.
            with_cents=self.computed[k] if whole else new,
            on_whole_dollars=new,
            engine_with_cents=self.computed[k],
            engine_on_whole_dollars=new if whole else self.computed[k],
            **other,
        )
        self.rulings["corrected"] = sorted(
            [*self.rulings["corrected"], {**item, **more}], key=board.key_of
        )
        self.settle()

    def keep(self, k, gives):
        """A ruling keeps the published reference where the engine gives another."""
        self.correct(k, self.base.reference.values()[k], gives=gives)

    def several(self, *keys):
        """Two accepted answers for each of these outputs, the reference's first."""
        first = self.base.reference.values()
        first |= {board.key_of(c): c["new"] for c in self.rulings["corrected"]}
        households = {}
        for household, variable in sorted(keys):
            households.setdefault(household, []).append(variable)
        said = {"source": "made up"}
        self.accepted = {
            "engine": self.facts.engine,
            "households": [
                {
                    "scenario_id": household,
                    "facts": [
                        {
                            "fact": "who paid",
                            "outputs": outputs,
                            "readings": [
                                {"text": "The worker did.", **said},
                                {"text": "The employer did.", **said},
                            ],
                        }
                    ],
                    "outputs": outputs,
                    "rows": [
                        {
                            "readings": [0],
                            "values": [first[household, v] for v in outputs],
                        },
                        {
                            "readings": [1],
                            "values": [
                                1 - first[household, v]
                                if board.is_flag(v)
                                else first[household, v] + 25
                                for v in outputs
                            ],
                        },
                    ],
                }
                for household, outputs in households.items()
            ],
        }
        self.settle()

    def approve_sweep(self):
        """The rulings approve the engine's values as they are: they name each scored
        answer without a correction that moves by a cent or less."""
        rulings, before = self.rulings, self.base.reference.values()
        out, back, fixed, new = (
            {board.key_of(item) for item in items}
            for items in (
                self.base.exclusions["exclusions"],
                rulings["returned"],
                rulings["corrected"],
                rulings["approved"],
            )
        )
        rulings["first_sweep"] = {
            "sha256": SWEEP,
            "within_a_cent": [
                self.named(k, value=value)
                for k, value in sorted(self.computed.items())
                if k not in out - back | fixed | new
                and value != before[k]
                and not board.moved(k[1], before[k], value)
            ],
        }

    @property
    def sweep(self) -> dict:
        return self.rulings["first_sweep"]

    def approve(self, k, move=0.004, **more):
        """first_sweep names one more answer, at ``move`` over its published value. A
        text stands as it is."""
        value = self.base.reference.values().get(k, 0.0)
        value = move if isinstance(move, str) else value + move
        self.sweep["within_a_cent"].append(self.named(k, value=value, **more))

    def settle(self):
        """What becomes of every output in question, and what each ruling covers: just
        what the other parts of the rulings, the list and the readings record say."""
        self.approve_sweep()
        rulings, sets = self.rulings, board.accepted_sets(self.accepted)
        approved, kept, returned, corrected = (
            {board.key_of(item): item for item in rulings[name]}
            for name in ("approved", "kept", "returned", "corrected")
        )
        before = {board.key_of(r) for r in self.base.exclusions["exclusions"]}
        listed, outputs, covers = {}, [], {}
        agreed = (self.list.get("agreed") or {}).get("ruling")
        for name, line in self.list["table"].items():
            household, variable = name.split(" ", 1)
            k = f"scenario_{household}", variable
            listed[k] = line["result"]
            # A ruling of the list's covers each line it is on, whatever became of it.
            own = line.get("max", agreed if line["result"] == "drop" else None)
            own = own.get("decision") if isinstance(own, dict) else None
            if own and line["result"] in board.LISTED:
                action = board.LISTED[line["result"]][1]
                covers.setdefault(own, {}).setdefault(k, set()).add(action)
        parts = (before, listed, sets, approved, kept, returned, corrected)
        for k in sorted(set().union(*parts)):
            fix = corrected.get(k)
            changed = fix is not None and not board.keeps_value(fix)
            named = {**kept, **returned, **approved}.get(k, {}).get("decision")
            if k in approved or (k in before and k not in returned):
                now, decision = "dropped", named or "d9008"
            elif k in sets:
                now, decision = "several", named or "d9007"
            elif changed:
                now, decision = "corrected", fix["decision"]
            else:
                now, decision = "one", named or (fix and fix["decision"])
            if k in listed:
                was = "listed drop" if listed[k] == "drop" else "listed keep"
            else:
                was = "excluded" if k in before else "scored"
            line = self.named(k, was=was, now=now, decision=decision)
            line |= {"accepted": sets[k]} if now == "several" else {}
            line |= {"value": fix["new"]} if changed else {}
            outputs.append(line)
            for who, action, _ in board.needs(line, fix):
                covers.setdefault(who, {}).setdefault(k, set()).add(action)
        rulings["outputs"] = outputs
        rulings["reference_readings_sha256"] = self.digest(self.accepted)
        self.known |= rulings["rulings"]
        used = sorted(set(covers) & set(self.known))
        rulings["rulings"] = {name: self.known[name] for name in used}
        for name, ruling in rulings["rulings"].items():
            ruling["covers"] = [
                self.covers(actions, [k])
                for k, held in covers[name].items()
                for actions in [sorted(held)]
            ]

    @staticmethod
    def covers(actions, outputs, **amounts):
        """A part of what a ruling covers. The amounts are the records' own unless they
        are given."""
        words = dict(board.AMOUNTS[a] for a in actions if a in board.AMOUNTS)
        return {"outputs": [list(k) for k in outputs], "actions": actions} | (
            words | amounts
        )

    def rerun(self):
        """The readings and the values an engine run of them writes."""
        engine = [entry for entry in self.drops if entry["value_from"] == "engine"]
        label = ("scenario_id", "variable", "mechanism", "reading")
        self.readings = {
            "schema_version": 1,
            "rehearsal": False,
            "note": "made up",
            "readings": [{name: entry[name] for name in label} for entry in engine],
        }
        self.values = {
            "kind": "alternative_values",
            "rehearsal": False,
            "engine": self.facts.engine,
            "core": f"policyengine-core {self.facts.core_version}",
            "generator_sha256": builder.sha256(SCRIPTS / "alternative_values.py"),
            "builder_sha256": builder.sha256(SCRIPTS / "build_references_upgrade.py"),
            "checked_reform_sha256": builder.sha256(timing.CHECKED_REFORM),
            "readings_sha256": self.digest(self.readings),
            "base_key_sha256": self.base.meta["reference_csv_sha256"],
            "values": [
                {
                    **{name: entry[name] for name in label},
                    "unchanged": entry["reference_value"],
                    "other": entry["alternative_value"],
                }
                for entry in engine
            ],
        }

    @staticmethod
    def digest(doc):
        return board.sha256_bytes(board.dump(doc).encode())

    def seal(self):
        """Approve the evidence as it stands and point every file at the list."""
        flag = self.keys["flag"]
        self.rulings["approved"] = [
            {
                **self.named(board.key_of(entry)),
                "reason_code": entry["reason_code"],
                "decision": "d9003" if board.key_of(entry) == flag else "d9001",
                "evidence_sha256": board.evidence_hash(entry),
            }
            for entry in self.drops
        ]
        self.seal_list()

    def seal_list(self):
        self.settle()
        self.rulings["public_text_sha256"] = self.digest(self.text)
        self.raw = board.dump(self.list).encode()
        digest = board.sha256_bytes(self.raw)
        self.rulings["list_sha256"] = digest
        self.facts = dataclasses.replace(self.facts, list_sha256=digest)

    @property
    def inputs(self):
        docs = {
            "rulings.json": self.rulings,
            "drops.json": {"rehearsal": self.text["rehearsal"], "drops": self.drops},
            "public_text.json": self.text,
            "readings.json": self.readings,
            board.VALUES_NAME: self.values,
            board.ACCEPTED_NAME: self.accepted,
        }
        return board.Inputs(
            *docs.values(),
            board.dump(self.accepted).encode(),
            {n: self.digest(d) for n, d in docs.items()},
        )

    def actions(self, **more):
        return board.final_actions(
            self.inputs,
            self.raw,
            self.facts,
            DAY,
            **{
                **builder.key_context(self.base),
                "computed": self.computed,
                **more,
            },
        )

    def built(self):
        """The exclusion record a build of this case writes."""
        actions = self.actions()
        plan = builder.plan_upgrade(self.base, actions, self.computed)
        assert plan.problems == []
        doc = builder.upgrade_exclusions(self.base.exclusions, plan, actions)
        return json.loads(builder.dump_record(doc))["exclusions"]

    def check(self, built):
        return board.release_drops(
            built, self.base.exclusions["exclusions"], self.facts, self.inputs
        )


@pytest.fixture
def case(base, outputs, tmp_path, monkeypatch):
    """Its accepted answers are made up and come from the release's own engine. The
    folder's comparison of two engines, where there is one, is about the real ones."""
    real = builder.accepted_engines

    def made_up(audit, *given, **more):
        audit = tmp_path / "no-comparison" if audit == AUDIT else audit
        return real(audit, *given, **more)

    monkeypatch.setattr(builder, "accepted_engines", made_up)
    return Case(base, outputs)


def spot(records, k):
    (index,) = [i for i, r in enumerate(records) if board.key_of(r) == k]
    return index


# --- The approved drops ------------------------------------------------------


def test_the_approved_drops_pass_and_each_reason_code_gets_its_fields(case):
    added = case.check(case.built())
    assert {board.key_of(r) for r in added} == set(case.keys.values())
    by_code = {r["mechanism"]: r for r in added}
    for code in CODES:
        record = by_code[code]
        assert record["reason_code"] == code
        assert all(record[f] for f in REQUIRED_FIELDS_BY_REASON[code])
        assert record["decision"] == "d9001"
        assert record["decided_on"] == DAY
        assert record["engine_version"] == case.facts.engine
        assert record["frozen_value"] == case.base.reference.values()[case.keys[code]]
    for code in (ENGINE_DEFECT, LATER_LAW):
        assert by_code[code]["root_cause"] == code
    flag = by_code["flag"]
    assert {flag["frozen_value"], flag["alternative_value"]} == {0, 1}
    assert flag["alternative_source"] == "reviewed legal reading" and flag["law"]


@pytest.mark.parametrize("code", CODES)
def test_a_missing_drop_is_refused(case, code):
    built = case.built()
    del built[spot(built, case.keys[code])]
    with pytest.raises(Unauthorized, match=f"missing.*{case.keys[code][0]}"):
        case.check(built)


@pytest.mark.parametrize("code", CODES)
def test_an_extra_drop_is_refused(case, code):
    built = case.built()
    more = copy.deepcopy(built[spot(built, case.keys[code])])
    more["scenario_id"], more["variable"] = case.spare
    built.insert(-1, more)
    with pytest.raises(Unauthorized, match=f"extra.*{case.spare[0]}"):
        case.check(built)


@pytest.mark.parametrize("code", CODES)
def test_a_repeated_drop_is_refused(case, code):
    built = case.built()
    built.insert(-1, copy.deepcopy(built[spot(built, case.keys[code])]))
    with pytest.raises(Unauthorized, match="more than once"):
        case.check(built)


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize(
    "field, value",
    [
        ("reason_code", None),
        ("decision", "d9002"),
        ("alternative_value", 1.0),
        ("frozen_value", 1.0),
        ("mechanism", "another"),
        ("alternative_reading", "Another reading. This reading differs."),
        ("alternative_source", "somewhere else"),
        ("engine_version", "policyengine-us 1.0.0"),
        ("decided_on", "2026-01-01"),
        ("note", "an extra field"),
    ],
)
def test_a_substituted_drop_is_refused(case, code, field, value):
    built = case.built()
    record = built[spot(built, case.keys[code])]
    if field == "reason_code":
        value = next(c for c in CODES if c != code)
    record[field] = value
    with pytest.raises(Unauthorized, match="substituted|stale"):
        case.check(built)


@pytest.mark.parametrize("code", CODES)
def test_swapping_one_output_for_another_is_refused_both_ways(case, code):
    built = case.built()
    record = built[spot(built, case.keys[code])]
    record["scenario_id"], record["variable"] = case.spare
    with pytest.raises(Unauthorized) as refused:
        case.check(built)
    assert "missing" in str(refused.value) and "extra" in str(refused.value)


@pytest.mark.parametrize("how", ["edited", "removed", "reordered"])
def test_the_boards_earlier_records_must_not_change(case, how):
    built = case.built()
    if how == "edited":
        built[0]["alternative_value"] += 1
    elif how == "removed":
        del built[0]
    else:
        built[0], built[1] = built[1], built[0]
    with pytest.raises(Unauthorized, match="earlier records changed"):
        case.check(built)


# --- The rulings -------------------------------------------------------------


@pytest.mark.parametrize("index", range(4))
def test_evidence_that_changes_after_the_ruling_is_stale(case, index):
    built = case.built()
    case.drops[index]["source"] += " (rerun)"
    with pytest.raises(Unauthorized, match="stale ruling: the evidence"):
        case.actions()
    with pytest.raises(Unauthorized, match="stale ruling: the evidence"):
        case.check(built)


def test_published_wording_that_changes_after_the_ruling_is_stale(case):
    built = case.built()
    words = case.text["text"][f"{UNLISTED_INPUT}|other"]
    words["unlisted_input"] = "whether the loan is a gift"
    for check in (case.actions, lambda: case.check(built)):
        with pytest.raises(Unauthorized, match="stale rulings: they approve public_te"):
            check()
    case.seal()
    assert case.actions()


@pytest.mark.parametrize("how", ["swapped", "removed"])
def test_other_combinations_need_their_own_approval(case, outputs, how):
    """Each answer keeps its amounts, and the rulings name the changed record. Only the
    sha256 release.json holds tells the two apart."""
    rest = outputs.amounts[6:]
    trio = next(
        found
        for found in zip(rest, rest[1:], rest[2:], strict=False)
        if len({k[0] for k in found}) == 1
    )
    case.several(*trio)
    (household,) = case.accepted["households"]
    first = household["rows"][0]["values"]
    other = [value + 25 for value in first]
    said = {"source": "made up"}
    household["facts"][0]["readings"] = [
        {"text": f"Reading {n}.", **said} for n in range(4)
    ]
    # Every amount is in two rows.
    a, b, c = zip(first, other, strict=True)
    rows = [(a[0], b[0], c[0]), (a[1], b[0], c[1]), (a[0], b[1], c[0])]
    household["rows"] = [
        {"readings": [n], "values": list(values)}
        for n, values in enumerate([*rows, other])
    ]
    case.settle()
    built, lines = case.built(), copy.deepcopy(case.rulings["outputs"])
    case.approved = case.digest(case.rulings)
    assert case.actions()

    if how == "swapped":
        household["rows"][3]["values"][2] = first[2]
    else:
        del household["rows"][1], household["facts"][0]["readings"][1]
        for n, row in enumerate(household["rows"]):
            row["readings"] = [n]
    case.settle()
    assert case.rulings["outputs"] == lines
    for check in (case.actions, lambda: case.check(built)):
        with pytest.raises(
            Unauthorized, match="unapproved rulings: release.json names"
        ):
            check()
    case.approved = case.digest(case.rulings)
    assert case.actions() and case.check(built)


def test_a_release_names_the_rulings_that_were_approved(case):
    """Nothing in rulings.json changed: release.json doesn't name it yet."""
    built, found = case.built(), case.digest(case.rulings)
    case.approved = UNSET_SHA256
    for check in (case.actions, lambda: case.check(built)):
        with pytest.raises(
            Unauthorized, match=f"a stand-in. This rulings.json is {found}"
        ):
            check()
    case.facts = dataclasses.replace(case.facts, rehearsal=True)
    assert case.actions()["rehearsal"] is True


@pytest.mark.parametrize(
    "change",
    [
        lambda yes: [yes.pop(name) for name in YES if name != "ruled_at"],
        lambda yes: yes.update(yes=1),
        lambda yes: yes.pop("files"),
        lambda yes: yes["files"].pop("combinations.csv.gz"),
        lambda yes: yes["files"].update({"another.csv": "a" * 64}),
        lambda yes: yes["files"].update({"page.md": "a" * 63}),
        lambda yes: yes.pop("sent_at"),
        lambda yes: yes.update(sent_at=yes["ruled_at"]),
        lambda yes: yes.update(sent_at=yes["sent_at"].removesuffix("+00:00")),
    ],
    ids=[
        "none",
        "a number",
        "no files",
        "one file short",
        "one too many",
        "no hash",
        "never sent",
        "sent as he spoke",
        "on no clock",
    ],
)
def test_a_release_holds_one_yes_to_the_files_he_was_sent(case, change):
    built = case.built()
    change(case.rulings["rulings"]["d9001"])
    for check in (case.actions, lambda: case.check(built)):
        with pytest.raises(Unauthorized, match="needs one ruling with yes: true"):
            check()
    case.facts = dataclasses.replace(case.facts, rehearsal=True)
    assert case.actions()["rehearsal"] is True


def test_two_yeses_are_refused_and_a_page_with_differences_passes(case):
    rulings = case.rulings["rulings"]
    rulings["d9001"]["files"]["differences.csv"] = "b" * 64
    assert case.actions()
    rulings["d9002"].update(copy.deepcopy(YES))
    with pytest.raises(Unauthorized, match="needs one ruling with yes: true"):
        case.actions()


def test_the_hash_ignores_field_order_and_nothing_else(case):
    entry = case.drops[0]
    assert board.evidence_hash(dict(reversed(entry.items()))) == board.evidence_hash(
        entry
    )
    for name in entry:
        assert board.evidence_hash({**entry, name: "x"}) != board.evidence_hash(entry)


def test_rulings_on_another_list_are_stale(case):
    case.facts = dataclasses.replace(case.facts, list_sha256="0" * 64)
    with pytest.raises(Unauthorized, match="stale rulings"):
        case.actions()


def test_a_changed_list_is_refused(case):
    case.raw += b"\n"
    with pytest.raises(Unauthorized, match="the list is .* release.json names"):
        case.actions()


def test_evidence_from_another_engine_is_stale(case):
    case.drops[0]["engine"] = "policyengine-us 1.0.0"
    case.seal()
    with pytest.raises(Unauthorized, match="stale evidence.*computed on"):
        case.actions()


def test_evidence_that_starts_from_another_value_is_stale(case):
    case.drops[0]["reference_value"] += 0.02
    case.rerun()
    case.seal()
    with pytest.raises(Unauthorized, match="stale evidence.*starts from"):
        case.actions()


def test_an_answer_the_board_already_drops_is_refused(case):
    earlier = case.base.exclusions["exclusions"][0]
    entry = {
        **case.drops[0],
        **case.named(board.key_of(earlier)),
        "reference_value": earlier["frozen_value"],
        "alternative_value": earlier["frozen_value"] + 50,
    }
    case.drops.append(entry)
    case.line(board.key_of(entry)).update(result="drop")
    case.rerun()
    case.seal()
    with pytest.raises(Unauthorized, match="already drops"):
        case.actions()


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda c: c.rulings["approved"].append(c.rulings["approved"][0]), "more than"),
        (lambda c: c.rulings["approved"].pop(), "no ruling drops"),
        (lambda c: c.drops.pop(), "no evidence"),
        (lambda c: c.drops.append(c.drops[0]), "more than once"),
        (
            lambda c: c.rulings["kept"].append(
                c.named(c.keys[UNLISTED_INPUT], decision="d9002")
            ),
            "both approved",
        ),
        (lambda c: c.rulings["approved"][0].update(decision="d1"), "names no ruling"),
        (
            lambda c: c.rulings["approved"][0].update(reason_code=ENGINE_DEFECT),
            "the ruling says",
        ),
        (lambda c: c.rulings["approved"][0].update(reason_code="no"), "unknown reason"),
        (lambda c: c.rulings["approved"][0].update(extra=1), "an approval holds"),
        (lambda c: c.rulings["rulings"]["d9001"].pop("by"), "needs by, date"),
        (lambda c: c.rulings["rulings"]["d9001"].update(date="soon"), "no real date"),
        (
            lambda c: c.rulings["rulings"].update(x1=c.rulings["rulings"]["d9001"]),
            "not a ruling id",
        ),
        (lambda c: c.rulings.update(rehearsal=True), "is a rehearsal's"),
        (lambda c: c.rulings.pop("kept"), "must hold exactly"),
        (lambda c: c.rulings.pop("returned"), "must hold exactly"),
        (lambda c: c.rulings.pop("corrected"), "must hold exactly"),
        (lambda c: c.rulings.pop("rule"), "must hold exactly"),
        (lambda c: c.rulings.pop("outputs"), "must hold exactly"),
        (lambda c: c.rulings.update(agreed_ruling="d9001"), "must hold exactly"),
    ],
)
def test_a_faulty_ruling_record_is_refused(case, change, message):
    change(case)
    with pytest.raises(Unauthorized, match=message):
        case.actions()


def test_accepted_answers_that_change_after_the_ruling_are_stale(case):
    built = case.built()
    case.accepted["households"][0]["rows"][1]["values"][0] += 1
    for check in (case.actions, lambda: case.check(built)):
        with pytest.raises(Unauthorized, match="they approve reference_readings.json"):
            check()
    case.settle()
    assert case.actions()


@pytest.mark.parametrize("rule", ["base", "base, other spaces", None, " ", 3])
def test_the_record_needs_a_new_rule_in_words(case, rule):
    """The base release's rule drops an answer that another reading would change, and
    this release scores some of those."""
    built = case.built()
    if isinstance(rule, str) and rule.strip():
        base = case.base.exclusions["rule"]
        rule = base if rule == "base" else f" {base.replace(' ', '  ')}\n"
        message = "rule is the base release's"
    else:
        message = "rule is the exclusion record's new rule, in words"
    case.rulings["rule"] = rule
    for check in (case.actions, lambda: case.check(built)):
        with pytest.raises(Unauthorized, match=message):
            check()


# --- What a ruling covers -----------------------------------------------------


def uncover(case, k, by=None):
    """Takes an output out of what every ruling covers, or one of them. A ruling that
    then covers nothing goes."""
    rulings = case.rulings["rulings"]
    for name in [by] if by else list(rulings):
        covers = [p for p in rulings[name]["covers"] if [*k] not in p["outputs"]]
        rulings[name]["covers"] = covers
        if not covers:
            del rulings[name]


def cover(case, name, actions, *outputs, **amounts):
    """Has a ruling cover these outputs too."""
    ruling = case.rulings["rulings"].setdefault(
        name, {"by": "Max", "date": DAY, "scope": "made up", "covers": []}
    )
    ruling["covers"].append(case.covers(actions, outputs, **amounts))


def test_the_accepted_answers_have_a_hash_of_their_own(case):
    """From the smallest up, each once, in the record's own digits."""
    home = {"scenario_id": "scenario_900", "outputs": ["snap", "tanf"]}
    values = ([30.5, 1.0], [10.0, 0.0], [30.5, 1.0])
    home["rows"] = [{"readings": [i], "values": v} for i, v in enumerate(values)]
    assert board.accepted_sets({"households": [home]}) == {
        ("scenario_900", "snap"): {
            "count": 2,
            "sha256": board.sha256_bytes(b"[10.0,30.5]"),
        },
        ("scenario_900", "tanf"): {
            "count": 2,
            "sha256": board.sha256_bytes(b"[0.0,1.0]"),
        },
    }


@pytest.mark.parametrize(
    "which",
    ["dropped", "still out", "kept", "several", "readings", "settled", "engine"],
)
def test_a_ruling_covers_only_the_outputs_it_names(ruled, which):
    """A ruling on one answer can't stand behind another: a new drop, an earlier one
    that stays or goes back, a kept answer, several accepted ones or a correction."""
    case = ruled.case
    built = case.built()
    k = {
        "dropped": case.keys[ENGINE_DEFECT],
        "still out": board.key_of(built[0]),
        "kept": case.kept,
        "several": ruled.several,
        "engine": ruled.engine,
    }.get(which) or ruled.back[which]
    line = output(case, k)
    uncover(case, k)
    if line["decision"] not in case.rulings["rulings"]:
        # It covers something, but not this.
        cover(case, line["decision"], ["dropped"], board.key_of(built[-1]))
    message = f"{re.escape(str(k))} is '{line['now']}' by {line['decision']}.* cover "
    for check in (case.actions, lambda: case.check(built)):
        with pytest.raises(Unauthorized, match=f"{message}that"):
            check()


@pytest.mark.parametrize("which", ["dropped", "kept", "readings", "engine"])
def test_a_ruling_covers_an_output_only_for_what_it_says(ruled, which):
    case = ruled.case
    dropped = case.keys[ENGINE_DEFECT]
    k = {"dropped": dropped, "kept": case.kept, "engine": ruled.engine}.get(which)
    k = k or ruled.back[which]
    line = output(case, k)
    uncover(case, k)
    others = [action for action in board.NOW if action != line["now"]]
    cover(case, line["decision"], others, k)
    with pytest.raises(Unauthorized, match=f"{k[0]}.* {line['decision']} doesn't cov"):
        case.actions()
    uncover(case, k)
    cover(case, line["decision"], [line["now"]], k)
    assert case.actions()


def test_a_ruling_that_names_its_accepted_answers_covers_no_others(ruled):
    """The lead may write the changed answers everywhere but in the ruling."""
    case, k = ruled.case, ruled.several
    held, sha256 = output(case, k), output(case, k)["accepted"]["sha256"]
    uncover(case, k)
    cover(case, held["decision"], ["several"], k, accepted=[sha256])
    assert case.actions()
    named = copy.deepcopy(case.rulings["rulings"])
    entry = household(ruled, k)
    entry["rows"][1]["values"][entry["outputs"].index(k[1])] += 764
    case.settle()
    case.rulings["rulings"] = named
    assert output(case, k)["accepted"]["sha256"] != sha256
    with pytest.raises(Unauthorized, match=f"{k[0]}.* is 'several' by .* doesn't cov"):
        case.actions()


def test_a_ruling_that_names_its_new_reference_covers_no_other(ruled):
    case, k = ruled.case, ruled.engine
    line = output(case, k)
    for value, right in ((line["value"], True), (line["value"] + 0.01, False)):
        uncover(case, k)
        cover(case, line["decision"], ["corrected"], k, values=[value])
        if right:
            assert case.actions()
            continue
        with pytest.raises(Unauthorized, match=f"{k[0]}.* 'corrected' by .* doesn't"):
            case.actions()


def test_a_correction_beside_several_answers_needs_its_own_cover(ruled):
    """The ruling behind the answers has to allow the new reference too, where it is
    the one that corrects it."""
    case, k = ruled.case, ruled.back["both"]
    uncover(case, k)
    cover(case, "d9005", ["several"], k)
    with pytest.raises(Unauthorized, match=f"{k[0]}.* is 'corrected' by d9005"):
        case.actions()


def test_every_output_a_ruling_covers_is_there(case):
    k = case.spare
    cover(case, "d9001", ["dropped"], k)
    with pytest.raises(Unauthorized, match=f"d9001 covers .*{k[0]}.* outputs lacks it"):
        case.actions()


@pytest.mark.parametrize("which", ["dropped", "still out", "kept", "agreed", "open"])
def test_every_output_in_question_has_its_line(case, which):
    built = case.built()
    dropped, out = case.keys[LATER_LAW], board.key_of(built[0])
    k = {"dropped": dropped, "still out": out}.get(which) or getattr(case, which)
    case.rulings["outputs"].remove(output(case, k))
    uncover(case, k)
    checks = [case.actions, lambda: case.check(built)]
    # Only the list has an answer it keeps without a ruling.
    for check in checks[:1] if which == "agreed" else checks:
        with pytest.raises(Unauthorized, match=re.escape(str(k))):
            check()


def test_the_last_ruling_on_an_output_holds(case):
    k = case.open
    cover(case, "d9009", ["dropped"], k)
    earlier, other = (case.rulings["rulings"][name] for name in ("d9007", "d9009"))
    # Two rulings of one day: only their times say which came last.
    unknown = "by d9007, .*, and d9009 says otherwise. Nothing tells which came last"
    with pytest.raises(Unauthorized, match=unknown):
        case.actions()
    earlier["ruled_at"] = f"{DAY}T21:00:00+00:00"
    with pytest.raises(Unauthorized, match=unknown):
        case.actions()
    other["ruled_at"] = f"{DAY}T15:00:00-05:00"  # 20:00 UTC
    assert case.actions()
    said = "by d9007, .*, and d9009, a later ruling on it, says otherwise"
    other["ruled_at"] = f"{DAY}T17:00:00-05:00"
    with pytest.raises(Unauthorized, match=said):
        case.actions()
    del other["ruled_at"], earlier["ruled_at"]
    earlier["date"] = "2026-12-01"
    with pytest.raises(Unauthorized, match=said):
        case.actions()
    uncover(case, k, by="d9009")
    cover(case, "d9009", ["several", "dropped"], k)
    assert case.actions()


def test_an_answer_kept_without_a_ruling_has_none_on_it(case):
    """A ruling that covers it can't be passed over, whatever it says."""
    k = case.agreed
    assert output(case, k)["decision"] is None and case.actions()
    for actions in (["dropped"], ["one"]):
        cover(case, "d9009", actions, k)
        with pytest.raises(Unauthorized, match="names no ruling, and d9009 covers it"):
            case.actions()
        uncover(case, k, by="d9009")


@pytest.mark.parametrize(
    "ruled_at", ["yesterday", f"{DAY}T12:00:00", "2026-01-02T12:00:00+00:00", None]
)
def test_a_rulings_time_has_its_offset_and_fits_its_day(case, ruled_at):
    case.rulings["rulings"]["d9007"]["ruled_at"] = ruled_at
    with pytest.raises(Unauthorized, match="has to be a time with its offset"):
        case.actions()


def test_true_is_not_the_value_one_of_a_line_or_a_ruling():
    """A yes is 1.0 in the references. True equals it in Python, and is no amount."""
    k = ("scenario_001", "MOCK_eligible")
    line = {"scenario_id": k[0], "variable": k[1], "decision": "d1", "value": 1.0}
    line |= {"was": "scored", "now": "corrected"}
    correction = {"decision": "d1", "old": 0.0, "new": 1.0, "source": board.FROM_ENGINE}
    assert board.output_problems(k, line, None, correction) == []
    (problem,) = board.output_problems(k, {**line, "value": True}, None, correction)
    assert "outputs has True for its value" in problem
    assert board.allows({"corrected": 1.0}, "corrected", 1.0)
    assert not board.allows({"corrected": True}, "corrected", 1.0)
    words = board.AMOUNTS["several"][1]
    assert board.allows({"several": words}, "several", "0" * 64)


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda line, k: line.pop("was"), "a line of outputs holds"),
        (lambda line, k: line.update(note="x"), "a line of outputs holds"),
        (lambda line, k: line.pop("accepted"), "a line of outputs holds"),
        (lambda line, k: line.update(value=1.0), "a line of outputs holds"),
        (lambda line, k: line.update(was="new"), "was is one of"),
        (lambda line, k: line.update(now="returned", accepted=None), "a line of outpu"),
        (lambda line, k: line.update(decision=None), "outputs names no ruling"),
        (lambda line, k: line.update(decision="d1"), "by d1, .* d1 doesn't cover that"),
        (
            lambda line, k: line["accepted"].update(count=3),
            "for its accepted answers, and the readings record gives",
        ),
        (
            lambda line, k: (line.update(now="one"), line.pop("accepted")),
            "is 'one', and the readings record lists it",
        ),
    ],
)
def test_a_faulty_line_of_outputs_is_refused(case, change, message):
    change(output(case, case.open), case.open)
    with pytest.raises(Unauthorized, match=message):
        case.actions()


@pytest.mark.parametrize(
    "covers, message",
    [
        (None, "doesn't say what it covers"),
        ([], "doesn't say what it covers"),
        (["all of them"], "actions are some of"),
        ([{"actions": ["dropped"]}], "a part that covers .* holds"),
        ([{"actions": [], "outputs": [["a", "b"]]}], "actions are some of"),
        ([{"actions": ["kept"], "outputs": [["a", "b"]]}], "actions are some of"),
        ([{"actions": ["one", "one"], "outputs": [["a", "b"]]}], "each once"),
        ([{"actions": ["several"], "outputs": [["a", "b"]]}], "a part that covers"),
        ([{"actions": ["one"], "outputs": []}], "outputs are pairs"),
        ([{"actions": ["one"], "outputs": ["ab"]}], "outputs are pairs"),
        ([{"actions": ["one"], "outputs": [["a", "b"]] * 2}], "more than once"),
        (
            [{"actions": ["several"], "outputs": [["a", "b"]], "accepted": "any"}],
            "accepted is 'as the readings record', or a list with one for each output",
        ),
        (
            [{"actions": ["corrected"], "outputs": [["a", "b"]], "values": [1, 2]}],
            "values is 'as corrected', or a list with one for each output",
        ),
    ],
)
def test_what_a_ruling_covers_has_one_form(case, covers, message):
    case.rulings["rulings"]["d9001"]["covers"] = covers
    with pytest.raises(Unauthorized, match=f"ruling d9001.*{message}"):
        case.actions()


def test_a_ruling_from_before_the_last_upgrade_is_refused(case):
    last = builder.last_upgrade(case.base.meta)["date"]
    case.rulings["rulings"]["d9001"]["date"] = last
    with pytest.raises(Unauthorized, match="d9001 is dated"):
        case.actions()


# --- The list ----------------------------------------------------------------


def test_a_finished_list_passes_line_for_line(case):
    lines = case.list["table"].values()
    assert sorted((x["result"], "max" in x) for x in lines) == [
        ("drop", False),
        ("drop", False),
        ("drop", False),
        ("drop", True),
        ("keep", False),
        ("keep", True),
    ]
    assert board.list_problems(case.raw, case.inputs, case.facts) == []


@pytest.mark.parametrize("result", ["fix", "stop", "Max", "", None])
@pytest.mark.parametrize("where", ["dropped", "kept", "another"])
def test_a_finished_list_says_only_drop_or_keep(case, result, where):
    k = {"dropped": case.keys[UNLISTED_INPUT], "kept": case.kept, "another": case.spare}
    case.line(k[where])["result"] = result
    case.seal_list()
    with pytest.raises(Unauthorized, match=f"isn't finished: .* says {result!r}"):
        case.actions()


@pytest.mark.parametrize("change", [{"resolved": False}, {"resolved": None}])
def test_an_unresolved_list_is_refused(case, change):
    case.list.update(change)
    case.seal_list()
    with pytest.raises(Unauthorized, match="resolved is not true"):
        case.actions()


@pytest.mark.parametrize("name", ["to_fix", "key_value_questioned"])
def test_a_list_that_questions_the_keys_own_value_is_refused(case, name):
    """Resolved, with every line answered: the value still has to be right first."""
    case.list[name] = [listed_name(case.spare).split(" ", 1)]
    case.seal_list()
    with pytest.raises(Unauthorized, match=f"{name} is .*has to be right before"):
        case.actions()
    del case.list[name]
    case.seal_list()
    with pytest.raises(Unauthorized, match=f"{name} is None"):
        case.actions()


def withdraw(case, name=UNLISTED_INPUT):
    """A drop the list makes leaves the rulings, and so do its evidence and words."""
    k = case.keys[name]
    case.drops = [entry for entry in case.drops if board.key_of(entry) != k]
    del case.text["text"][f"{name}|other"]
    case.rerun()
    case.seal()
    return k


def drop_line_kept(case):
    """The list drops it, and the lead calls it kept by a ruling on another answer."""
    k = withdraw(case)
    case.rulings["kept"].append(case.named(k, decision="d9002"))


@pytest.mark.parametrize(
    "change, message",
    [
        (drop_line_kept, "is 'one' by d9002, and d9001 says otherwise"),
        (withdraw, "is 'one', and outputs names no ruling"),
        (
            lambda c: c.line(c.spare).update(result="drop"),
            "is 'one', and outputs names no ruling",
        ),
        (
            lambda c: c.rule(c.keys["flag"], "keep", "d9003"),
            "is 'dropped' by d9003, which the list gives for 'one'",
        ),
        (lambda c: c.rulings["kept"].clear(), "names no ruling, and d9002 covers it"),
        (
            lambda c: c.rule(c.spare, "keep", "d9002"),
            "names no ruling, and d9002 covers it",
        ),
        (
            lambda c: c.rulings["kept"].append(c.named(c.agreed, decision="d9002")),
            "d9002 covers .*'one'.* the list gives it for nothing there",
        ),
        (
            lambda c: c.rulings["kept"].append(c.named(c.spare, decision="d9002")),
            "was scored and is 'one', and no list",
        ),
    ],
)
def test_the_rulings_must_answer_every_line_of_the_list(case, change, message):
    """Even where outputs and what the rulings cover fit the rest of rulings.json."""
    change(case)
    case.seal_list()
    with pytest.raises(Unauthorized, match=message):
        case.actions()


@pytest.mark.parametrize("was", ["listed keep", "scored", "excluded"])
def test_outputs_says_what_the_list_made_of_each_answer(case, was):
    k = case.keys[UNLISTED_INPUT]
    output(case, k)["was"] = was
    with pytest.raises(Unauthorized, match=re.escape(str(k))):
        case.actions()


def test_a_ruling_can_drop_a_scored_answer_the_list_never_named(
    case, tmp_path, monkeypatch
):
    """By name, with its evidence and words, as it can accept several for one."""
    k = case.keys["flag"]
    del case.list["table"][listed_name(k)]
    (item,) = [x for x in case.rulings["approved"] if board.key_of(x) == k]
    item["decision"] = "d9008"
    case.settle()
    case.seal_list()
    built = write_build(case, tmp_path, monkeypatch)
    added = {board.key_of(r) for r in case.check(built.out.exclusions["exclusions"])}
    assert output(case, k)["was"] == "scored" and k in added
    covers = case.rulings["rulings"]["d9008"]["covers"]
    (part,) = [x for x in covers if [*k] in x["outputs"]]
    part["actions"] = ["one"]
    with pytest.raises(Unauthorized, match="d9008 doesn't cover that"):
        case.actions()


def test_a_later_ruling_can_score_an_answer_the_list_drops(case, tmp_path, monkeypatch):
    """The list stays as it was made. A ruling later than its own gives one of its
    drops several accepted answers, and another its published value."""
    several, one = withdraw(case), withdraw(case, "flag")
    case.several(case.open, several)
    case.rulings["kept"].append(case.named(one, decision="d9007"))
    case.seal_list()
    timed(case, d9001="10:00", d9003="10:00", d9007="10:01")
    built = write_build(case, tmp_path, monkeypatch)
    added = {board.key_of(r) for r in case.check(built.out.exclusions["exclusions"])}
    assert added == {case.keys[ENGINE_DEFECT], case.keys[LATER_LAW]}
    assert output(case, several)["was"] == output(case, one)["was"] == "listed drop"
    accepted = builder.last_upgrade(built.out.meta)["accepted_readings"]
    assert accepted["outputs"] == 2
    timed(case, d9007="09:59")
    for k, own in ((several, "d9001"), (one, "d9003")):
        said = f"by d9007.*, and {own}, a later ruling on it, says otherwise"
        with pytest.raises(Unauthorized, match=f"{re.escape(str(k))} is .* {said}"):
            case.actions()


def timed(case, **at):
    """Gives these rulings their times on DAY, on the list's clock."""
    for name, time in at.items():
        case.rulings["rulings"][name]["ruled_at"] = f"{DAY}T{time}:00-05:00"


def test_a_later_ruling_can_take_over_a_drop_the_list_made(case):
    """It gives more of the reason. The record names it and its day, and the list's own
    ruling stays with the answer under it."""
    k = case.keys["flag"]
    (item,) = [i for i in case.rulings["approved"] if board.key_of(i) == k]
    assert item["decision"] == "d9003"
    item["decision"] = "d9008"
    case.settle()
    (line,) = [i for i in case.rulings["outputs"] if board.key_of(i) == k]
    assert (line["was"], line["now"], line["decision"]) == (
        *board.LISTED["drop"],
        "d9008",
    )
    (record,) = [r for r in case.check(case.built()) if board.key_of(r) == k]
    assert record["decision"] == "d9008"
    assert case.rulings["rulings"]["d9003"]["covers"] == [
        {"outputs": [list(k)], "actions": ["dropped"]}
    ]
    del case.rulings["rulings"]["d9003"]
    with pytest.raises(Unauthorized, match="the list gives d9003 for .* no such rulin"):
        case.actions()


def test_every_ruling_of_the_lists_is_there_with_all_its_lines(case):
    """A general ruling can't score an answer that a later ruling of the list's leaves
    out, also where that ruling, or its line on the answer, is missing."""
    k = withdraw(case, "flag")
    case.rulings["kept"].append(case.named(k, decision="d9007"))
    case.rulings["kept"].append(case.named(case.agreed, decision="d9003"))
    for on, ruling in ((k, "drop"), (case.agreed, "keep")):
        case.rule(on, ruling, "d9003", at=f"{DAY}T11:00")
    case.seal_list()
    timed(case, d9003="11:00", d9007="12:00")
    assert case.actions()
    timed(case, d9007="10:59")
    with pytest.raises(Unauthorized, match="d9003, a later ruling on it, says"):
        case.actions()
    gone = f"the list gives d9003 for {re.escape(str(k))}, .* no such ruling on it"
    uncover(case, k, by="d9003")
    with pytest.raises(Unauthorized, match=gone):
        case.actions()
    case.rulings["kept"].pop()
    del case.rulings["rulings"]["d9003"]
    output(case, case.agreed)["decision"] = None
    with pytest.raises(Unauthorized, match=gone):
        case.actions()


def test_a_ruling_of_the_lists_is_held_to_its_time_and_not_only_its_day(case):
    k = case.keys["flag"]
    timed(case, d9003="10:00")
    assert case.actions()
    timed(case, d9003="10:01")
    with pytest.raises(Unauthorized, match="d9003 was ruled on .* 15:00:00.* 10:01:00"):
        case.actions()
    timed(case, d9003="10:00")
    case.rulings["rulings"]["d9004"] = copy.deepcopy(case.rulings["rulings"]["d9003"])
    for item in (approval(case, k), output(case, k)):
        item["decision"] = "d9004"
    assert case.actions()
    timed(case, d9004="09:59")
    said = "by d9004, dated .* 09:59:00.* before the list's own ruling on it, d9003 of"
    with pytest.raises(Unauthorized, match=said):
        case.actions()


# --- Each line's own ruling --------------------------------------------------


def approval(case, k):
    return next(
        item
        for item in [*case.rulings["approved"], *case.rulings["kept"]]
        if board.key_of(item) == k
    )


def output(case, k):
    """What rulings.json's outputs says of one output."""
    return next(i for i in case.rulings["outputs"] if board.key_of(i) == k)


@pytest.mark.parametrize("which", [*CODES, "flag", "kept"])
def test_another_ruling_stands_in_for_the_lists_only_if_it_is_no_older(case, which):
    k = case.keys.get(which, case.kept)
    own = approval(case, k)["decision"]
    held = case.rulings["rulings"][own]
    case.rulings["rulings"]["d9004"] = {n: held[n] for n in held if n not in YES}
    approval(case, k)["decision"] = "d9004"
    case.settle()
    assert output(case, k)["decision"] == "d9004" and case.actions()
    case.rulings["rulings"]["d9004"]["date"] = "2026-01-02"
    said = f"by d9004, dated 2026-01-02, before the list's own ruling on it, {own} of"
    with pytest.raises(Unauthorized, match=said):
        case.actions()


@pytest.mark.parametrize("which, other", [("flag", "d9001"), ("kept", "d9003")])
def test_a_ruling_of_the_lists_covers_only_what_the_list_gives_it_for(
    case, which, other
):
    """The one on the agreed answers can't stand in for another answer's own."""
    k = case.keys.get(which, case.kept)
    approval(case, k)["decision"] = other
    case.settle()
    message = f"ruling {other} covers .*{k[0]}.* the list gives it for nothing there"
    with pytest.raises(Unauthorized, match=message):
        case.actions()


def agreed(case, **changed):
    case.list["agreed"]["ruling"].update(changed)
    case.seal_list()


def test_a_list_with_no_agreed_drop_needs_no_agreed_ruling(case):
    for code in CODES:
        del case.list["table"][listed_name(case.keys[code])]
    del case.list["agreed"]
    case.drops = [e for e in case.drops if board.key_of(e) == case.keys["flag"]]
    case.text["text"] = {k: v for k, v in case.text["text"].items() if "flag" in k}
    case.rerun()
    case.seal()
    # The ruling that held the yes is gone.
    case.rulings["rulings"]["d9003"].update(copy.deepcopy(YES))
    (added,) = case.check(case.built())
    assert board.key_of(added) == case.keys["flag"]


def test_the_agreed_ruling_is_dated_as_the_list_has_it(case):
    """The list says which ruling covers the drops that have none of their own, and
    when it was made."""
    agreed(case, ruled_at="2026-01-02T10:00")
    with pytest.raises(Unauthorized, match=f"on 2026-01-02 .* rulings.json says {DAY}"):
        case.actions()
    agreed(case, ruled_at=None)
    with pytest.raises(Unauthorized, match="ruling time None gives no day"):
        case.actions()


@pytest.mark.parametrize("held", [None, {}, {"ruling": None}, {"ruling": {}}])
def test_a_list_whose_agreed_drops_have_no_ruling_is_refused(case, held):
    case.list["agreed"] = held
    case.seal_list()
    with pytest.raises(Unauthorized, match="isn't finished: it names no ruling for"):
        case.actions()
    del case.list["agreed"]
    case.seal_list()
    with pytest.raises(Unauthorized, match="isn't finished: it names no ruling for"):
        case.actions()
    # A list whose every drop has its own ruling needs none.
    for code in CODES:
        case.rule(case.keys[code], "drop", "d9003")
    case.seal()
    for item in case.rulings["approved"]:
        item["decision"] = "d9003"
    case.settle()
    assert board.list_problems(case.raw, case.inputs, case.facts) == []


@pytest.mark.parametrize(
    "ruling, message",
    [
        (None, "names no ruling for"),
        ("drop it", "names no ruling for"),
        ({}, "names no ruling for"),
        ({"ruling": "keep", "decision": "d9003"}, "says 'drop', and its ruling 'keep'"),
        ({"decision": "d9003"}, "says 'drop', and its ruling None"),
    ],
)
def test_a_line_whose_ruling_does_not_say_its_result_is_refused(case, ruling, message):
    case.line(case.keys["flag"])["max"] = ruling
    case.seal_list()
    for decision in ("d9003", "d9001"):
        approval(case, case.keys["flag"])["decision"] = decision
        case.settle()
        with pytest.raises(Unauthorized, match=message):
            case.actions()


@pytest.mark.parametrize("which", ["flag", "kept"])
def test_a_ruling_is_dated_on_its_utc_day(case, which):
    k = case.kept if which == "kept" else case.keys["flag"]
    d = approval(case, k)["decision"]
    case.rulings["rulings"][d]["date"] = "2026-01-02"
    with pytest.raises(Unauthorized, match=f"{d} was ruled on {DAY} .* 2026-01-02"):
        case.actions()


@pytest.mark.parametrize(
    "ruled_at, zone, day",
    [
        # The list's own clock: an evening in Washington is the next day in UTC.
        ("2026-12-20T18:14", "America/New_York", "2026-12-20"),
        ("2026-12-20T19:14", "America/New_York", "2026-12-21"),
        ("2026-07-20T19:59", "America/New_York", "2026-07-20"),
        ("2026-07-20T20:00", "America/New_York", "2026-07-21"),
        ("2026-12-21T04:30", "Asia/Tokyo", "2026-12-20"),
        # A time that gives its own offset needs no clock.
        ("2026-12-20T19:14Z", None, "2026-12-20"),
        ("2026-12-20T19:14-05:00", None, "2026-12-21"),
        ("2026-12-20T19:14+00:00", "America/New_York", "2026-12-20"),
        ("2026-12-20T19:14", None, None),
        ("2026-12-20T19:14", "Washington", None),
        ("yesterday", "UTC", None),
        (None, "UTC", None),
    ],
)
def test_the_utc_day_of_a_ruling(ruled_at, zone, day):
    assert board.ruling_day(ruled_at, zone) == day


def test_a_ruling_time_with_no_clock_is_refused(case):
    case.rulings["list_time_zone"] = ""
    with pytest.raises(Unauthorized, match="gives no day. list_time_zone names"):
        case.actions()


# --- The engine's values -----------------------------------------------------


@pytest.mark.parametrize("unchanged", [0.004, 0.01, -0.01])
def test_a_drop_starts_from_the_engines_own_value_to_the_cent(case, unchanged):
    """A run that gives the key's value a cent off isn't the key's engine."""
    row = next(r for r in case.values["values"] if r["mechanism"] == LATER_LAW)
    assert row["unchanged"] == 155.0
    row["unchanged"] += unchanged
    if abs(unchanged) < 0.005:
        assert case.actions()
        return
    with pytest.raises(Unauthorized, match="with nothing changed the engine gives"):
        case.actions()


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("move", [12_345.67, 0.01, -1e-6])
def test_an_engine_value_nobody_computed_is_refused(case, code, move):
    """Even once its evidence hash is approved again."""
    built = case.built()
    entry = next(e for e in case.drops if e["reason_code"] == code)
    entry["alternative_value"] += move
    case.seal()
    for check in (case.actions, lambda: case.check(built)):
        with pytest.raises(Unauthorized, match="and the engine gives|stale ruling"):
            check()


@pytest.mark.parametrize(
    "name, value",
    [
        ("engine", "policyengine-us 1.0.0"),
        ("core", "policyengine-core 1.0.0"),
        ("generator_sha256", "0" * 64),
        ("builder_sha256", "0" * 64),
        ("checked_reform_sha256", "0" * 64),
        ("readings_sha256", "0" * 64),
        ("base_key_sha256", "0" * 64),
    ],
)
def test_values_from_another_run_are_refused(case, name, value):
    built = case.built()
    case.values[name] = value
    message = f"stale evidence/alternative_values.json: its {name} is"
    for check in (case.actions, lambda: case.check(built)):
        with pytest.raises(Unauthorized, match=message):
            check()
    del case.values[name]
    with pytest.raises(Unauthorized, match=f"its {name} is None"):
        case.actions()


def test_readings_changed_after_the_run_are_refused(case):
    case.readings["note"] = "changed"
    with pytest.raises(Unauthorized, match="its readings_sha256 is"):
        case.actions()


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda c: c.values["values"].pop(0), "no engine run computed"),
        (lambda c: c.values["values"][0].update(reading="x"), "no engine run computed"),
        (
            lambda c: c.values["values"][0].update(mechanism="x"),
            "no engine run compute",
        ),
        (lambda c: c.values["values"].append(c.values["values"][0]), "more than once"),
        (
            lambda c: c.values["values"].append(
                {**c.values["values"][0], **c.named(c.spare)}
            ),
            "which no drop takes from the engine",
        ),
        (
            lambda c: c.values["values"][0].update(unchanged=-9.0),
            "with nothing changed",
        ),
        (
            lambda c: c.values["values"][0].update(other=None),
            "and the engine gives None",
        ),
        (lambda c: c.values["values"][0].pop("other"), "holds a row for each"),
        (lambda c: c.values.update(values=None), "holds a row for each"),
    ],
)
def test_values_that_do_not_fit_the_drops_are_refused(case, change, message):
    change(case)
    with pytest.raises(Unauthorized, match=message):
        case.actions()


def test_the_base_key_is_the_one_the_base_release_pins(base):
    assert board.base_key_sha256() == base.meta["reference_csv_sha256"]


def test_a_missing_input_names_the_file(tmp_path):
    with pytest.raises(Unauthorized, match="rulings.json is missing; the README"):
        board.read_inputs(tmp_path)


# --- The evidence and the words ----------------------------------------------


@pytest.mark.parametrize(
    "index, change, message",
    [
        (0, {"alternative_value": None}, "needs a number"),
        (0, {"alternative_value": float("inf")}, "needs a number"),
        (0, {"value_from": "a guess"}, "engine or law"),
        (0, {"value_from": "law"}, "cites the law"),
        (0, {"law": "1 U.S.C. 1", "value_from": "law"}, "not an engine"),
        (0, {"surprise": 1}, "unknown"),
        (1, {"upstream": ""}, "gives no upstream"),
        (1, {"law": ""}, "gives no law"),
        (2, {"law": ""}, "gives no law"),
        (3, {"alternative_value": 0.5}, "flip the yes/no"),
    ],
)
def test_incomplete_evidence_is_refused(case, index, change, message):
    case.drops[index].update(change)
    values = case.base.reference.values()
    entry = case.drops[index]
    problems = board.evidence_problems(entry, values[board.key_of(entry)], case.facts)
    assert re.search(message, " ".join(problems))


@pytest.mark.parametrize("index, allowed", [(0, False), (1, False), (2, True)])
def test_only_later_law_may_move_an_answer_by_a_dollar_or_less(case, index, allowed):
    entry = case.drops[index]
    entry["alternative_value"] = entry["reference_value"] + 1
    case.rerun()
    case.seal()
    if allowed:
        assert case.actions()
    else:
        with pytest.raises(Unauthorized, match="more than \\$1"):
            case.actions()


@pytest.mark.parametrize(
    "label, change, message",
    [
        (UNLISTED_INPUT, {"unlisted_input": "is_qualified"}, "plain words"),
        (UNLISTED_INPUT, {"alternative_reading": "It differs."}, "This reading"),
        (UNLISTED_INPUT, {"alternative_reading": "This reading"}, "whole sentences"),
        (ENGINE_DEFECT, {"defect": ""}, "gives no defect"),
        (ENGINE_DEFECT, {"unlisted_input": " "}, "gives no unlisted_input"),
        (ENGINE_DEFECT, {"unlisted_input": "who_paid"}, "plain words"),
        (LATER_LAW, {"published": None}, "gives no published"),
        (LATER_LAW, {"defect": "wrong field"}, "no record uses"),
        (LATER_LAW, {"unlisted_input": "who paid"}, "no record uses"),
    ],
)
def test_wording_that_is_not_ready_is_refused(case, label, change, message):
    case.text["text"][f"{label}|other"].update(change)
    case.seal()
    with pytest.raises(Unauthorized, match=message):
        case.actions()


def test_wording_no_drop_uses_is_refused(case):
    case.text["records"]["scenario_000|made_up"] = {"note": "x"}
    case.seal()
    with pytest.raises(Unauthorized, match="text no drop uses"):
        case.actions()


def test_one_outputs_wording_overrides_its_readings(case):
    k = case.keys[UNLISTED_INPUT]
    case.text["records"]["|".join(k)] = {"unlisted_input": "a fact", "note": "Why."}
    case.seal()
    (record,) = [r for r in case.actions()["ruled_exclusions"] if board.key_of(r) == k]
    assert record["unlisted_input"] == "a fact" and record["note"] == "Why."


def test_a_rehearsal_may_hold_placeholders_and_a_release_may_not(case):
    case.text["text"]["flag|other"]["unlisted_input"] = "[LEAD: say it]"
    case.seal()
    with pytest.raises(ReleaseFactsError, match="public_text.json: 1 place .*holder"):
        case.actions()
    case.facts = dataclasses.replace(case.facts, rehearsal=True)
    assert case.actions()["rehearsal"] is True


@pytest.mark.parametrize(
    "name, change",
    [
        ("rulings.json", lambda c: c.rulings.update(note="STAND-IN: made up")),
        ("drops.json", lambda c: c.drops[1].update(law="STAND-IN: the citation")),
        ("drops.json", lambda c: c.drops[1].update(upstream="STAND-IN: the issue")),
        ("drops.json", lambda c: c.drops[3].update(source="STAND-IN: a reading")),
        ("public_text.json", lambda c: c.text.update(about="STAND-IN: placeholders")),
        ("readings.json", lambda c: c.readings.update(note="STAND-IN: made up")),
        (
            "evidence/alternative_values.json",
            lambda c: c.values.update(note="STAND-IN: made up"),
        ),
        (
            "reference_readings.json",
            lambda c: c.accepted.update(note="STAND-IN: made up"),
        ),
    ],
)
def test_stand_in_text_left_in_one_file_stops_a_release(case, name, change):
    """Its own flags say it is real, its ids are real ones, and its hashes agree."""
    built = case.built()
    change(case)
    readings = case.digest(case.readings)
    case.values["readings_sha256"] = readings
    case.seal()
    for check in (case.actions, lambda: case.check(built)):
        with pytest.raises(
            ReleaseFactsError, match=f"^{re.escape(name)}: 1 place still"
        ):
            check()


def test_the_evidence_hashes_are_not_printed_for_stand_ins(case, monkeypatch, tmp_path):
    drops = {"rehearsal": False, "drops": case.drops}
    (tmp_path / "drops.json").write_text(board.dump(drops))
    read = board.read_input
    monkeypatch.setattr(board, "read_input", lambda name: read(name, tmp_path))
    monkeypatch.setattr(board, "load_release_facts", lambda _: case.facts)
    board.main(["hashes"])
    case.drops[1]["law"] = "STAND-IN: the citation"
    (tmp_path / "drops.json").write_text(board.dump(drops))
    with pytest.raises(ReleaseFactsError, match="^drops.json: 1 place still holds"):
        board.main(["hashes"])


# --- Scored answers ----------------------------------------------------------


@pytest.mark.parametrize("move, ok", [(0.0, True), (0.01, True), (-0.01, True)])
def test_a_scored_answer_may_move_by_a_cent(case, move, ok):
    k = case.spare
    case.computed[k] += move
    case.approve_sweep()
    plan = builder.plan_upgrade(case.base, case.actions(), case.computed)
    assert plan.problems == []
    assert len(plan.changed) == (1 if move else 0)
    if move:
        (change,) = plan.changed
        assert change["cause"] and "score" not in change["basis"]
        text = builder.render_reference_csv(case.base.reference, plan.new_values)
        after = builder.parse_reference_csv(text)
        assert after.values()[k] == case.computed[k]
        before = [r.raw for r in case.base.reference.rows if r.key != k]
        assert [r.raw for r in after.rows if r.key != k] == before


@pytest.mark.parametrize("move", [0.0101, -0.0101, 0.9995, -0.9995, 288, float("nan")])
def test_a_larger_move_of_a_scored_answer_stops_the_build(case, move):
    actions = case.actions()
    case.computed[case.spare] += move
    with pytest.raises(Unauthorized, match=f"{case.spare[0]}.* and no ruling correct"):
        case.actions()
    plan = builder.plan_upgrade(case.base, actions, case.computed)
    assert len(plan.problems) == 1 and case.spare[0] in plan.problems[0]


def test_a_flipped_yes_or_no_stops_the_build(case, outputs):
    k, actions = outputs.flags[1], case.actions()
    case.computed[k] = 1 - case.computed[k]
    with pytest.raises(Unauthorized, match=f"{k[0]}.* and no ruling corrects it"):
        case.actions()
    plan = builder.plan_upgrade(case.base, actions, case.computed)
    assert "moves by more than one cent" in plan.problems[0]


@pytest.mark.parametrize("move", [0.004, -0.01, 1e-9])
def test_a_sweep_nobody_approved_changes_no_scored_answer(case, move):
    """Another sweep can give a scored answer other digits within a cent. An answer of
    $99 is right at $100 and wrong at $100.004, so those need the approval too."""
    k, actions = case.spare, case.actions()
    value = case.base.reference.values()[k]
    case.computed[k] += move
    # The builder itself takes the move, by the same actions.
    plan = builder.plan_upgrade(case.base, actions, case.computed)
    assert plan.problems == [] and plan.new_values == {k: value + move}
    said = f"{k} was approved at {value!r}, the engine gives {value + move!r}, and no"
    with pytest.raises(Unauthorized, match=re.escape(said)):
        case.actions()
    case.approve_sweep()
    assert case.actions()["decisions_sha256"] != actions["decisions_sha256"]
    # And the approved move doesn't go through where the engine doesn't make it.
    case.computed[k] = value
    said = f"{k} was approved at {value + move!r}, the engine gives {value!r}, and no"
    with pytest.raises(Unauthorized, match=re.escape(said)):
        case.actions()


def test_every_scored_answer_without_a_correction_has_its_approved_digits(ruled):
    """One with several accepted answers, one that comes back, and the rest. A dropped
    answer keeps the value it was decided on, and a correction gives its own."""
    case, scored = ruled.case, ruled.case.base.reference.values()
    fixed = {board.key_of(item) for item in case.rulings["corrected"]}
    before = {board.key_of(r) for r in case.base.exclusions["exclusions"]}
    out = before - set(ruled.back.values()) | set(case.keys.values())

    def found(sweep):
        problems = board.digit_problems(
            case.rulings, scored, case.base.exclusions["exclusions"], sweep
        )
        return {k for k in scored if any(str(k) in problem for problem in problems)}

    assert found(case.computed) == set()
    other = {k: value + 1e-9 for k, value in case.computed.items()}
    # A billionth is below the last digit of an amount of eight million or more.
    same = {k for k, value in case.computed.items() if other[k] == value}
    assert found(other) == set(scored) - out - fixed - same
    assert {ruled.several, ruled.back["settled"], case.spare} <= found(other)


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda c: c.rulings.pop("first_sweep"), "must hold exactly"),
        (lambda c: c.sweep.pop("sha256"), "holds sha256 and within_a_cent"),
        (lambda c: c.sweep.update(sha256="c" * 63), "the hash of a computed.csv"),
        (lambda c: c.sweep.update(sha256=None), "the hash of a computed.csv"),
        (lambda c: c.sweep.update(within_a_cent={}), "within_a_cent is a list of"),
        (lambda c: c.approve(c.spare, "1"), "within_a_cent is a list of"),
        (lambda c: c.approve(c.spare, 1.0, note="x"), "within_a_cent is a list of"),
        (lambda c: (c.approve(c.spare), c.approve(c.spare)), "more than once"),
        (lambda c: (c.approve(c.spare), c.approve(c.agreed)), "isn't sorted"),
        (lambda c: c.approve(c.spare, 0.02), "more than a cent from .* a correction"),
        (lambda c: c.approve(c.keys["flag"]), "isn't a scored answer without a corre"),
        (lambda c: c.approve(("scenario_x", "snap"), 1.0), "isn't a scored answer wit"),
    ],
)
def test_a_faulty_record_of_the_approved_sweep_is_refused(case, change, message):
    change(case)
    with pytest.raises(Unauthorized, match=message):
        case.actions()


def test_a_rehearsal_needs_no_approved_sweep_and_keeps_to_one_it_names(case):
    case.facts = dataclasses.replace(case.facts, rehearsal=True)
    case.computed[case.spare] += 0.004
    with pytest.raises(Unauthorized, match="and no ruling corrects it"):
        case.actions()
    del case.rulings["first_sweep"]
    assert case.actions()["rehearsal"] is True


def test_only_a_ruled_correction_approves_a_move(case):
    actions = case.actions()
    for name in ("approved", "regenerated_exclusions"):
        with pytest.raises(Refusal, match="must hold exactly"):
            builder.validate_actions({**actions, name: []})


@pytest.mark.parametrize("move", [0.001, 0.01, 0.5, 5.0])
def test_a_dropped_answer_that_moves_keeps_its_value_and_says_why(case, move):
    """A dropped answer no longer counts, so its move can't change a score. A person
    still has to say why it stays dropped, and the record keeps the key's value. Within
    half a cent of $2,906.45361 the engine still gives the amount."""
    k = case.keys[UNLISTED_INPUT]
    decided = case.computed[k]
    assert decided == 2906.45361328125
    case.computed[k] = value = decided + move
    if move >= 0.01:
        with pytest.raises(Unauthorized, match="Someone has to say why"):
            case.actions()
        case.look_again(k, value)
    actions = case.actions()
    plan = builder.plan_upgrade(case.base, actions, case.computed)
    assert plan.problems == [] and k not in plan.new_values
    (record,) = [r for r in plan.new_records if board.key_of(r) == k]
    assert record["frozen_value"] == decided
    entries = [e for e in plan.rechecked if board.key_of(e) == k]
    assert len(entries) == (move >= 0.01)
    for entry in entries:
        assert entry["kept_value"] == decided and value in entry.values()
        assert entry["reason"].startswith(
            f"Reviewed on {case.facts.engine}: the reference depends on something the "
            "prompt does not state (whether the loan qualifies). The engine gives $"
        )


def test_a_drop_names_the_engine_that_gave_the_value_it_keeps(case):
    """It keeps the value it was scored on. Where this release's engine gives another,
    that value came from the last upgrade's."""
    last = builder.previous_engine(case.base.meta)
    moved, near = case.fix_defect(), case.keys[UNLISTED_INPUT]
    # To the cent both engines give this one, and a cent more is another value.
    case.computed[near] += 0.001
    past = case.keys[LATER_LAW]
    case.look_again(past, case.computed[past] + 0.01)
    built = case.built()
    engines = {board.key_of(r): r["engine_version"] for r in case.check(built)}
    assert engines.pop(moved) == engines.pop(past) == last != case.facts.engine
    assert set(engines.values()) == {case.facts.engine} and near in engines
    record = built[spot(built, moved)]
    assert record["frozen_value"] == case.base.reference.values()[moved]
    assert record["alternative_source"] == "worked out from the law"
    for wrong in (case.facts.engine, "policyengine-us 1.755.4"):
        record["engine_version"] = wrong
        with pytest.raises(Unauthorized, match="differs in .'engine_version'"):
            case.check(built)


def test_the_value_a_person_saw_is_the_engines_to_the_cent(case):
    k = case.keys[LATER_LAW]
    case.look_again(k, case.computed[k] + 0.25)
    (entry,) = case.rulings["rechecked"]
    seen = entry["value"]
    entry["value"] = seen + 0.004
    assert case.actions()
    for other in (seen + 0.01, seen - 0.01):
        entry["value"] = other
        with pytest.raises(Unauthorized, match="Someone has to say why"):
            case.actions()


def test_a_defect_this_releases_engine_fixes_needs_a_missing_fact(case):
    """The engine may fix a defect after the list was ruled on. The answer then stays
    dropped only for a fact the prompt leaves out. The builder writes that sentence, and
    the paper counts it that way."""
    k = case.fix_defect(GROUND[ENGINE_DEFECT])
    with pytest.raises(Unauthorized, match="gives its corrected value.* missing_fact"):
        case.actions()
    case.rulings["rechecked"] = []
    case.fix_defect()
    plan = builder.plan_upgrade(case.base, case.actions(), case.computed)
    assert plan.problems == []
    (reason,) = [e["reason"] for e in plan.rechecked if board.key_of(e) == k]
    why = (
        "the engine gives the record's other value, and the answer is indeterminate on "
        f"the stated facts: the prompt does not state {OPEN['missing_fact']}"
    )
    assert reason.startswith(
        f"Reviewed on {case.facts.engine}: {why}. The engine gives"
    )
    assert board.DEFECT_REMAINS not in reason
    # The next upgrade reads it back.
    assert board.CARRIED.search(reason)["why"] == why
    landed = the_paper_sees(case, plan.rechecked, plan.new_records)
    assert [name for name, keys in landed.items() if k in keys] == ["unlisted_input"]
    # The record itself says only what its reason code needs.
    (record,) = [r for r in plan.new_records if board.key_of(r) == k]
    assert "unlisted_input" not in record


@pytest.mark.parametrize("fact", ["none", "whether the loan qualifies", "the premium"])
def test_a_missing_fact_is_one_the_files_name(case, fact):
    """An outside review had a corrected credit stay out for the missing fact "none".
    The entry gives the fact public_text.json has for that answer, whole."""
    case.fix_defect({"missing_fact": fact})
    with pytest.raises(Unauthorized, match="its missing_fact is .* public_text.json"):
        case.actions()


def test_a_fixed_defect_with_no_missing_fact_on_file_cannot_stay_dropped(case):
    """Nor can this release's own note supply one: it is written beside the drop."""
    k = case.fix_defect()
    said = OPEN["missing_fact"]
    del case.text["text"][f"{ENGINE_DEFECT}|other"]["unlisted_input"]
    note = f"The output also moves under {said} (unlisted input)."
    case.text["records"]["|".join(k)] = {"note": note}
    case.seal()
    with pytest.raises(Unauthorized, match=r"public_text.json name \[\]"):
        case.actions()


def test_an_earlier_defect_drop_takes_its_missing_fact_from_its_note(case):
    """An earlier release's note is published, and it names the unlisted input."""
    (record, *_) = [
        r
        for r in case.base.exclusions["exclusions"]
        if r["reason_code"] == ENGINE_DEFECT and "(unlisted input)" in r["note"]
    ]
    k = board.key_of(record)
    (fact, *_) = board.named_grounds(record, None)["missing_fact"]
    (name, *_) = board.NOTED.findall(record["note"])
    assert fact == board.NOTED_FACTS[name] and "_" not in fact
    lands = record["alternative_value"] + 0.005
    for ground, message in (
        ({"missing_fact": "who paid"}, "its missing_fact is"),
        ({"defect_remains": record["defect"]}, "The defect is gone"),
    ):
        case.rulings["rechecked"] = []
        case.look_again(k, lands, ground)
        with pytest.raises(Unauthorized, match=message):
            case.actions()
    case.rulings["rechecked"] = []
    case.look_again(k, lands, {"missing_fact": fact})
    (entry,) = [e for e in case.actions()["excluded_rechecked"] if board.key_of(e) == k]
    assert (
        f"{board.INDETERMINATE}: the prompt does not state {fact}. " in entry["reason"]
    )


def test_every_fact_an_earlier_defect_note_names_has_words(case):
    """Published reasons carry no sweep's name, and a sweep without words is no
    ground."""
    names = {
        name
        for r in case.base.exclusions["exclusions"]
        if r["reason_code"] == ENGINE_DEFECT
        for name in board.NOTED.findall(r["note"])
    }
    assert names == set(board.NOTED_FACTS)
    assert not any("_" in words for words in board.NOTED_FACTS.values())
    made_up = {
        "reason_code": ENGINE_DEFECT,
        "defect": "a defect",
        "note": "The output also moves under r99_new_sweep (unlisted input).",
    }
    assert board.named_grounds(made_up, None)["missing_fact"] == []


def test_a_defect_the_last_engine_fixed_cannot_remain():
    """An earlier defect drop that already stood at its corrected value moved for
    some other reason, so nobody may say the engine still has the defect."""
    record = {
        "scenario_id": "scenario_900",
        "variable": "snap",
        "reason_code": ENGINE_DEFECT,
        "alternative_value": 200.0,
        "defect": "the engine skips a limit",
        "note": "",
    }
    entry = {"defect_remains": record["defect"]}
    asked = (record, entry, None, 207.0, "policyengine-us 9.9.9", False)
    assert "already fixed" in board.ground_problem(*asked, True)
    assert board.ground_problem(*asked, False) is None


def test_an_entry_cannot_say_a_defect_is_fixed_and_remains(case):
    """An outside review had a credit at neither of its two values marked as still
    defective, with the typed reason "This release fixes the original defect." Nobody
    types a reason, and the defect that remains is the record's own."""
    k, defect = case.keys[ENGINE_DEFECT], GROUND[ENGINE_DEFECT]
    fixes = "This release fixes the original defect."
    case.look_again(k, case.corrected_value() - 20)
    (entry,) = [e for e in case.actions()["excluded_rechecked"] if board.key_of(e) == k]
    assert f": {board.DEFECT_REMAINS} (the engine skips a limit). " in entry["reason"]
    assert board.INDETERMINATE not in entry["reason"]
    for said, message in (
        ({**defect, "reason": fixes}, "a rechecked entry holds"),
        ({"defect_remains": True, "reason": fixes}, "a rechecked entry holds"),
        ({**defect, **OPEN}, "a rechecked entry holds"),
        ({"defect_remains": fixes}, "its defect_remains is"),
        (OPEN, "neither the decided value nor the correc"),
    ):
        case.rulings["rechecked"] = [case.named(k, value=case.computed[k], **said)]
        with pytest.raises(Unauthorized, match=message):
            case.actions()


@pytest.mark.parametrize("ground", ["missing_fact", "defect_remains", "later_figure"])
@pytest.mark.parametrize("which", range(3))
def test_the_words_the_paper_reads_cannot_be_typed(case, ground, which):
    from policybench import paper_results

    assert board.PAPER_READS == (
        paper_results.INDETERMINATE,
        paper_results.FURTHER_DEFECT,
        paper_results.DEFECT_REMAINS,
    )
    case.fix_defect({ground: f"no longer {board.PAPER_READS[which]}"})
    with pytest.raises(Unauthorized, match="is this script's to say"):
        case.actions()


@pytest.mark.parametrize(
    "change",
    [
        {"missing_fact": None},
        {"missing_fact": " "},
        {"missing_fact": True},
        {"missing_fact": ["whether the worker paid the premium"]},
        {"defect_remains": "the engine skips a limit"},
        {"later_figure": "a state notice"},
        {"reason": "The engine now applies the limit."},
        {"second_reason": {"kind": "unlisted_input", "fact": "who paid"}},
        {"value": "12"},
        {"value": None},
        {"surprise": 1},
        "no ground",
    ],
)
def test_a_rechecked_entry_in_another_form_is_refused(case, change):
    built = case.built()
    case.fix_defect()
    (entry,) = case.rulings["rechecked"]
    if change == "no ground":
        del entry["missing_fact"]
    else:
        entry.update(change)
    for check in (case.actions, lambda: case.check(built)):
        with pytest.raises(Unauthorized, match="a rechecked entry holds"):
            check()


@pytest.mark.parametrize("move", [0.02, 5])
@pytest.mark.parametrize("which", [UNLISTED_INPUT, ENGINE_DEFECT, LATER_LAW, "old"])
def test_a_drop_gives_the_ground_of_its_own_reason(case, which, move):
    """The engine moves the drop and doesn't give a defect's corrected value."""
    dropped = [board.key_of(r) for r in case.base.exclusions["exclusions"]]
    old = next(k for k in dropped if not board.is_flag(k[1]))
    k = case.keys.get(which, old)
    case.look_again(k, case.computed[k] + move)
    assert case.actions()
    own = set(case.ground(k))
    for ground in set(board.GROUNDS) - own:
        said = {ground: "whether the worker paid the premium"}
        case.rulings["rechecked"] = [case.named(k, value=case.computed[k], **said)]
        with pytest.raises(Unauthorized, match="If it doesn't|gives a .*, and a drop"):
            case.actions()


def the_paper_sees(case, rechecked, new_records):
    """The board as the paper reads it after this release's upgrade."""
    from policybench import paper_results

    published = case.base.exclusions["exclusions"]
    record = [*published, *new_records]
    return paper_results.PaperResults.engine_defect_landed_keys.func(
        Namespace(
            last_engine_upgrade=Namespace(
                engine_version=case.facts.engine_version,
                revision={"accepted_readings": {}},
                rechecked=rechecked,
                excluded_before=frozenset(map(board.key_of, published)),
            ),
            reference_exclusions=record,
            _exclusions_after_last_upgrade=record,
            upgrade_fix_evidence={},
            defect_still_fixed_evidence={},
        )
    )


@pytest.mark.parametrize("past", [0.01, 0.5, 1.5, 40, -1.5])
def test_a_defect_drop_moved_to_neither_value_is_looked_at(case, past):
    """An engine that fixes the defect and lands off the corrected value would leave
    the paper saying it still has it. So the entry says the defect remains, or the
    corrected value is ruled on again. The paper and the build both compare the two to
    the cent."""
    from policybench import paper_results

    assert board.DEFECT_REMAINS == paper_results.DEFECT_REMAINS
    k = case.keys[ENGINE_DEFECT]
    case.look_again(k, case.corrected_value() + past, OPEN)
    with pytest.raises(Unauthorized, match="neither the decided value nor the correc"):
        case.actions()
    looked = case.named(k, value=case.computed[k], **GROUND[ENGINE_DEFECT])
    case.rulings["rechecked"] = [looked]
    plan = builder.plan_upgrade(case.base, case.actions(), case.computed)
    assert plan.problems == []
    (said,) = [e for e in plan.rechecked if board.key_of(e) == k]
    assert (
        f": {board.DEFECT_REMAINS} (the engine skips a limit). The engine gives"
        in (said["reason"])
    )
    assert not any(
        k in keys
        for keys in the_paper_sees(case, plan.rechecked, plan.new_records).values()
    )
    said["reason"] = said["reason"].replace(board.DEFECT_REMAINS, "so it stays")
    with pytest.raises(ValueError, match="doesn't say the defect remains"):
        the_paper_sees(case, plan.rechecked, plan.new_records)


def test_a_defect_drop_a_cent_off_its_corrected_value_is_not_fixed(case):
    """The engine gives $2,283.39380 to the cent, or it gives a third value."""
    k, corrected = case.keys[ENGINE_DEFECT], case.corrected_value()
    assert round(corrected, 5) == 2283.3938
    case.look_again(k, corrected + 0.001, OPEN)
    assert case.actions()
    case.rulings["rechecked"] = []
    case.look_again(k, corrected + 0.01, OPEN)
    with pytest.raises(Unauthorized, match="neither the decided value nor the correc"):
        case.actions()


def test_a_dropped_yes_or_no_that_flips_says_why(case):
    k = case.keys["flag"]
    case.computed[k] = value = 1 - case.computed[k]
    with pytest.raises(Unauthorized, match="Someone has to say why"):
        case.actions()
    case.rulings["rechecked"] = [case.named(k, value=value, **GROUND["flag"])]
    plan = builder.plan_upgrade(case.base, case.actions(), case.computed)
    assert plan.problems == []
    assert k in {board.key_of(entry) for entry in plan.rechecked}


@pytest.mark.parametrize("fault", ["silent", "needless"])
def test_the_builder_wants_a_reason_exactly_where_a_dropped_answer_moved(case, fault):
    """The builder checks this itself, whatever the actions say."""
    k, actions = case.keys[UNLISTED_INPUT], case.actions()
    if fault == "silent":
        case.computed[k] += 5
    else:
        actions["excluded_rechecked"].append(case.named(k, reason="x"))
    (problem,) = builder.plan_upgrade(case.base, actions, case.computed).problems
    says = "do not say" if fault == "silent" else "say"
    assert str(k) in problem and f"the actions {says} it differs" in problem


def test_a_reason_for_a_dropped_answer_does_not_free_a_scored_one(case):
    actions = case.actions()
    looked = {"value": case.computed[case.spare] + 5, "missing_fact": "x"}
    case.rulings["rechecked"] = [case.named(case.spare, **looked)]
    with pytest.raises(Unauthorized, match="which this release doesn't drop"):
        case.actions()
    case.computed[case.spare] += 5
    with pytest.raises(Unauthorized, match="and no ruling corrects it"):
        case.actions()
    actions["excluded_rechecked"].append(case.named(case.spare, reason="x"))
    problems = builder.plan_upgrade(case.base, actions, case.computed).problems
    assert any("can't name" in problem for problem in problems)
    assert any("moves by more than one cent" in problem for problem in problems)


def test_an_output_the_sweep_lost_is_refused(case):
    actions = case.actions()
    del case.computed[case.spare]
    plan = builder.plan_upgrade(case.base, actions, case.computed)
    assert "differ from the key's" in plan.problems[0]
    with pytest.raises(Unauthorized, match="cover different outputs"):
        case.actions()


# --- Earlier drops -----------------------------------------------------------


def test_earlier_drops_carry_their_reason_when_nothing_changed(case):
    entries = case.actions()["excluded_rechecked"]
    revision = builder.last_upgrade(case.base.meta)
    before = {board.key_of(e) for e in revision["excluded_outputs_rechecked"]}
    assert [board.key_of(e) for e in entries] == [
        board.key_of(r)
        for r in case.base.exclusions["exclusions"]
        if not same_to_the_cent(
            r["variable"], r["frozen_value"], case.base.previous[board.key_of(r)]
        )
    ]
    # The last upgrade listed only the ones over a dollar apart.
    assert before <= {board.key_of(e) for e in entries}
    for entry in entries:
        assert entry["reason"].startswith(f"Recomputed on {case.facts.engine}; ")
        assert f"unchanged from {revision['engine_version']}" in entry["reason"]
        assert "review" not in entry["reason"].split(";")[0]
        # The next upgrade can read the reason back.
        assert board.CARRIED.search(entry["reason"])


def test_an_earlier_drop_whose_value_changed_needs_a_person(case):
    record = case.base.exclusions["exclusions"][0]
    k = board.key_of(record)
    case.computed[k] = value = case.computed[k] + 500
    with pytest.raises(Unauthorized, match="Someone has to say why"):
        case.actions()
    looked = case.named(k, value=value, **case.ground(k))
    case.rulings["rechecked"] = [looked]
    (entry,) = [e for e in case.actions()["excluded_rechecked"] if board.key_of(e) == k]
    assert entry["reason"].startswith(
        f"Reviewed on {case.facts.engine}: the reference depends on something the "
        f"prompt does not state ({record['unlisted_input']}). The engine gives "
    )
    # A reason written for another value does not count.
    case.rulings["rechecked"] = [{**looked, "value": value + 1}]
    with pytest.raises(Unauthorized, match="Someone has to say why"):
        case.actions()


def test_a_recheck_of_a_value_that_did_not_change_is_refused(case):
    k = board.key_of(case.base.exclusions["exclusions"][0])
    case.rulings["rechecked"] = [case.named(k, value=0.0, missing_fact="x")]
    with pytest.raises(Unauthorized, match="didn't change"):
        case.actions()


def test_an_engine_defect_needs_a_recorded_reason():
    record = {"reason_code": ENGINE_DEFECT}
    assert board.carried_reason(record, None) is None
    said = "Stays excluded on policyengine-us 1.2.3: it has a second reason. The engine"
    assert board.carried_reason(record, f"{said} gives $1.") == "it has a second reason"


# --- The files a build writes ------------------------------------------------


@pytest.fixture
def written(case, tmp_path, monkeypatch):
    """A whole build of the made-up case, with one answer a cent higher."""
    case.computed[case.spare] += 0.01
    case.approve_sweep()
    return write_build(case, tmp_path, monkeypatch)


def write_build(case, tmp_path, monkeypatch):
    actions = case.actions()
    monkeypatch.setattr(builder, "FACTS", case.facts)
    monkeypatch.setattr(board, "read_inputs", lambda *_: case.inputs)
    plan = builder.plan_upgrade(case.base, actions, case.computed)
    build = tmp_path / "reference-build"
    version = case.facts.engine_version
    name = "|".join(case.spare)
    builder.write_computed(build / "computed.csv", case.base, case.computed, {})
    out = builder.write_outputs(
        build,
        case.base,
        plan,
        actions,
        bundle={
            **case.base.meta["policyengine_bundles"]["us"],
            "model_version": version,
        },
        fix_modules=builder.fix_module_pins(case.base.meta, builder.FIXES),
        provenance={
            "builder_sha256": builder.sha256(SCRIPTS / "build_references_upgrade.py"),
            "decisions_sha256": actions["decisions_sha256"],
        },
        accepted_raw=case.inputs.accepted_raw,
        traces={name: {"pe_variable": "x", "trace": "a\nb"}},
        now=f"{DAY}T01:02:03+00:00",
    )
    return Namespace(build=build, out=out, plan=plan, actions=actions, case=case)


def test_the_builder_pins_every_input_in_the_sidecar(case, monkeypatch, tmp_path):
    """main() itself, with the engine and its sweep replaced."""
    actions = case.actions()
    (tmp_path / "final_actions.json").write_text(board.dump(actions))
    (tmp_path / "list.json").write_bytes(case.raw)
    versions = {
        "policyengine-us": case.facts.engine_version,
        "policyengine-core": case.facts.core_version,
    }
    engine = Namespace(CountryTaxBenefitSystem=lambda reform: None)
    bundle = {
        **case.base.meta["policyengine_bundles"]["us"],
        "model_version": case.facts.engine_version,
    }
    monkeypatch.setitem(sys.modules, "policyengine_us", engine)
    monkeypatch.setattr("importlib.metadata.version", versions.get)
    monkeypatch.setattr(
        "policybench.policyengine_runtime.policyengine_release_bundle",
        lambda country: bundle,
    )
    monkeypatch.setattr(builder, "FACTS", case.facts)
    monkeypatch.setattr(board, "read_inputs", lambda *_: case.inputs)
    monkeypatch.setattr(builder, "ported_reform", lambda folder: None)
    monkeypatch.setattr(builder, "compute_outputs", lambda *_: case.computed)
    monkeypatch.setattr(builder, "trace_outputs", lambda *_: {})
    out = tmp_path / "reference-build"
    command = ["--actions", str(tmp_path / "final_actions.json"), "--out-dir", str(out)]
    # The build has to fall on the actions' day, which the test can't count on.
    command += ["--regenerated-at", f"{actions['date']}T12:00:00+00:00"]
    builder.main([*command, "--list", str(tmp_path / "list.json")])
    meta = json.loads((out / "reference_outputs.csv.meta.json").read_text())
    last = builder.last_upgrade(meta)
    named = {
        "decisions_sha256": "rulings.json",
        "evidence_sha256": "drops.json",
        "public_text_sha256": "public_text.json",
        "readings_sha256": "readings.json",
        "alternative_values_sha256": board.VALUES_NAME,
        "reference_readings_sha256": board.ACCEPTED_NAME,
    }
    held = {name: last["provenance"][name] for name in named}
    assert held == {name: case.inputs.sha256[file] for name, file in named.items()}
    assert last["provenance"]["list_sha256"] == case.facts.list_sha256


def test_a_build_on_another_sweep_writes_no_reference(case, monkeypatch, tmp_path):
    """main() itself: the engine gives one scored answer another last digit than in the
    approved sweep, and computed.csv is all there is."""
    (tmp_path / "final_actions.json").write_text(board.dump(case.actions()))
    (tmp_path / "list.json").write_bytes(case.raw)
    k, value = case.spare, case.computed[case.spare]
    other = {**case.computed, k: math.nextafter(value, math.inf)}
    engine = Namespace(CountryTaxBenefitSystem=lambda reform: None)
    monkeypatch.setitem(sys.modules, "policyengine_us", engine)
    monkeypatch.setattr(builder, "check_installed", lambda *_: None)
    monkeypatch.setattr("importlib.metadata.version", lambda name: "0")
    monkeypatch.setattr(builder, "FACTS", case.facts)
    monkeypatch.setattr(board, "read_inputs", lambda *_: case.inputs)
    monkeypatch.setattr(builder, "ported_reform", lambda folder: None)
    monkeypatch.setattr(builder, "compute_outputs", lambda *_: other)
    out = tmp_path / "reference-build"
    command = ["--actions", str(tmp_path / "final_actions.json"), "--out-dir", str(out)]
    with pytest.raises(Unauthorized, match=re.escape(f"{k} was approved at {value!r}")):
        builder.main([*command, "--list", str(tmp_path / "list.json")])
    assert [path.name for path in out.iterdir()] == ["computed.csv"]


def test_final_and_verify_take_the_approved_sweep_and_no_other(
    case, monkeypatch, tmp_path
):
    """The file itself, to the byte: one with the same values can be another sweep's."""
    first = tmp_path / "first/computed.csv"
    builder.write_computed(first, case.base, case.computed, {})
    case.sweep["sha256"] = board.sha256_bytes(first.read_bytes())
    (tmp_path / "list.json").write_bytes(case.raw)
    monkeypatch.setattr(board, "load_release_facts", lambda _: case.facts)
    monkeypatch.setattr(board, "read_inputs", lambda *_: case.inputs)
    monkeypatch.setattr(board, "load_builder", lambda: builder)
    monkeypatch.setattr(builder, "load_base", lambda: case.base)
    end = ["--list", str(tmp_path / "list.json")]

    def final(draft, into):
        step = ["final", "--draft", str(draft), "--date", DAY, *end]
        board.main([*step, "--into", str(tmp_path / into)])

    final(first, "one")
    held = json.loads((tmp_path / "one/final_actions.json").read_text())
    assert held == json.loads(board.dump(case.actions()))
    other = tmp_path / "other/computed.csv"
    builder.write_computed(other, case.base, case.computed, {"scenario_000": "TX"})
    assert board.read_grid(other) == board.read_grid(first)
    with pytest.raises(Unauthorized, match="computed.csv is another sweep's: it is "):
        final(other, "two")
    assert not (tmp_path / "two").exists()

    # The record of the first sweep that the actions go beside names the same file.
    for name, sweep in (("three", first), ("four", other)):
        write_timing(tmp_path / name, board.sha256_bytes(sweep.read_bytes()))
    final(first, "three")
    with pytest.raises(Unauthorized, match="sweep_timing.json records is another sw"):
        final(first, "four")
    assert not (tmp_path / "four/final_actions.json").exists()

    build = write_build(case, tmp_path, monkeypatch).build
    verify = ["verify", "--build", str(build), *end]
    board.main(verify)
    (build / "computed.csv").write_bytes(other.read_bytes())
    with pytest.raises(Unauthorized, match="computed.csv is another sweep's: it is "):
        board.main(verify)


def write_timing(folder, digest):
    """The part of sweep_timing.py's record that names the first sweep's file."""
    path = folder / board.TIMING_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(board.dump({"reference_sweep": {"first_output_sha256": digest}}))


def test_the_rulings_and_the_timing_record_name_one_first_sweep(
    case, monkeypatch, tmp_path
):
    """Two files that differ in a dropped answer alone give the scored answers the same
    digits. The builder reads the rulings first, so it stops before it computes."""
    audit = tmp_path / builder.AUDIT.name
    (audit / "evidence").mkdir(parents=True)
    for name, doc in case.inputs.named().items():
        (audit / name).write_text(board.dump(doc))
    held = board.read_inputs(audit)
    assert held == case.inputs  # It has no timing record yet.
    write_timing(audit, SWEEP)
    assert board.read_inputs(audit) == held
    for digest in ("d" * 64, None):
        write_timing(audit, digest)
        with pytest.raises(Unauthorized, match=f"it is {digest}, and .* names {SWEEP}"):
            board.read_inputs(audit)

    monkeypatch.setattr("importlib.metadata.version", lambda name: "0")
    monkeypatch.setattr(builder, "check_installed", lambda *_: None)
    monkeypatch.setattr(builder, "FACTS", case.facts)
    monkeypatch.setattr(builder, "load_base", lambda: case.base)
    monkeypatch.setattr(builder, "AUDIT", audit)
    monkeypatch.setattr(
        builder, "compute_outputs", lambda *_: pytest.fail("the sweep ran")
    )
    (tmp_path / "final_actions.json").write_text(board.dump(case.actions()))
    (tmp_path / "list.json").write_bytes(case.raw)
    out = tmp_path / "reference-build"
    command = ["--actions", str(tmp_path / "final_actions.json"), "--out-dir", str(out)]
    with pytest.raises(Unauthorized, match="sweep_timing.json records is another sw"):
        builder.main([*command, "--list", str(tmp_path / "list.json")])
    assert not out.exists()

    # A rehearsal's rulings may name no sweep, and then nothing is compared.
    del case.rulings["first_sweep"]
    (audit / "rulings.json").write_text(board.dump(case.rulings))
    assert "first_sweep" not in board.read_inputs(audit).rulings


def test_a_readings_record_of_no_household_stops_before_the_sweep(
    case, monkeypatch, tmp_path
):
    """The package's reader refuses one, so nothing may be written on top of it."""
    (tmp_path / "final_actions.json").write_text(board.dump(case.actions()))
    (tmp_path / "list.json").write_bytes(case.raw)
    case.accepted["households"] = []
    monkeypatch.setattr("importlib.metadata.version", lambda name: "0")
    monkeypatch.setattr(builder, "check_installed", lambda *_: None)
    monkeypatch.setattr(builder, "FACTS", case.facts)
    monkeypatch.setattr(builder, "load_base", lambda: case.base)
    monkeypatch.setattr(board, "read_inputs", lambda *_: case.inputs)
    monkeypatch.setattr(
        builder, "compute_outputs", lambda *_: pytest.fail("the sweep ran")
    )
    out = tmp_path / "reference-build"
    command = ["--actions", str(tmp_path / "final_actions.json"), "--out-dir", str(out)]
    with pytest.raises(
        Unauthorized,
        match="reference_readings.json: 'households' must be a nonempty list",
    ):
        builder.main([*command, "--list", str(tmp_path / "list.json")])
    assert not out.exists()


def test_the_build_extends_the_base_by_one_upgrade(written):
    before = written.case.base.meta["revisions"]
    after = written.out.meta["revisions"]
    assert after[:-1] == before and len(after) == len(before) + 1
    last = after[-1]
    assert last["previous_engine_version"] == before[-1]["engine_version"]
    assert last["engine_version"] == REAL.engine and last["date"] == DAY
    holds = {h["parameter"]: h["value"] for h in last["parameter_holds"]}
    assert sorted(holds.values()) == [145, 663, 48_000]
    assert all((ROOT / h["basis"]).is_file() for h in last["parameter_holds"])
    assert len(last["new_exclusions"]) == 4 and last["regenerated_exclusions"] == []
    # freeze_snapshot.py compares the whole sentence with the last builder's.
    folder = builder.AUDIT_REL
    assert last["builder"].startswith(f"{folder}/scripts/build_references_upgrade.py; ")
    assert last["builder"].split("; ", 1)[1] == before[-1]["builder"].split("; ", 1)[1]


def test_the_build_drops_four_and_keeps_the_audit_record_last(written):
    records = written.out.exclusions["exclusions"]
    base = written.case.base.exclusions["exclusions"]
    assert len(records) == len(base) + 4
    assert board.key_of(records[-1]) == builder.AUDIT_TAIL
    added = written.out.exclusions["derivation"].removeprefix(
        written.case.base.exclusions["derivation"]
    )
    assert "Four more outputs left the score" in added
    assert "re-reviewed" not in added and "STAND-IN" not in added


def chain_tree(written) -> Tree:
    """The build as the upgrade chain's checks read a release."""
    meta = written.out.meta
    return Tree(
        sidecar=meta,
        exclusions=written.out.exclusions["exclusions"],
        references=builder.parse_reference_csv(written.out.csv_text).values(),
        manifest={
            "reference_output_refresh": {
                "policyengine_us_version": REAL.engine_version,
                "regenerated_at_utc": meta["regenerated_at_utc"],
            }
        },
        pins=[],
    )


CHAIN_CHECKS = (
    chain.test_the_upgrades_extend_the_recorded_history_in_one_chain,
    chain.test_every_reference_change_after_2_15_17_is_a_listed_revision,
    chain.test_every_later_upgrade_change_is_explained,
    chain.test_an_exclusion_leaves_the_record_only_through_a_listed_restoration,
    chain.test_every_module_the_revision_names_is_committed_unchanged,
)


@pytest.mark.parametrize("fixed", [False, True])
def test_the_build_passes_the_upgrade_chains_checks(case, fixed, tmp_path, monkeypatch):
    """Also when this release's engine fixes the defect behind one of its own drops."""
    case.computed[case.spare] += 0.01
    case.approve_sweep()
    if fixed:
        case.fix_defect()
    tree = chain_tree(write_build(case, tmp_path, monkeypatch))
    for check in CHAIN_CHECKS:
        check(tree)


def test_a_new_drop_that_moves_is_held_to_the_chains_checks(
    case, tmp_path, monkeypatch
):
    k = case.fix_defect()
    whole = chain_tree(write_build(case, tmp_path, monkeypatch))
    check = chain.test_every_later_upgrade_change_is_explained
    check(whole)
    field = "value_on_" + case.facts.engine_version.replace(".", "_")

    def entry(tree):
        (found,) = [
            e
            for e in tree.sidecar["revisions"][-1]["excluded_outputs_rechecked"]
            if board.key_of(e) == k
        ]
        return found

    def record(tree):
        return tree.exclusions[spot(tree.exclusions, k)]

    for fault in (
        lambda t: record(t).update(engine_version=case.facts.engine),
        lambda t: entry(t).update(kept_value=entry(t)["kept_value"] + 2),
        lambda t: entry(t).update({field: entry(t)["kept_value"]}),
        lambda t: entry(t).update(case.named(case.spare)),
        lambda t: t.sidecar["revisions"][-1]["excluded_outputs_rechecked"].remove(
            entry(t)
        ),
    ):
        tree = copy.deepcopy(whole)
        fault(tree)
        with pytest.raises(AssertionError):
            check(tree)


def test_a_build_that_adds_an_unapproved_record_writes_nothing(written, tmp_path):
    case, plan = written.case, copy.deepcopy(written.plan)
    more = copy.deepcopy(plan.new_records[0])
    more["scenario_id"], more["variable"] = case.agreed
    more["frozen_value"] = case.base.reference.values()[case.agreed]
    more["alternative_value"] = more["frozen_value"] + 50
    plan.new_records.append(more)
    with pytest.raises(Unauthorized, match="extra"):
        builder.write_outputs(
            tmp_path / "second",
            case.base,
            plan,
            written.actions,
            bundle={},
            fix_modules=[],
            provenance={},
            accepted_raw=case.inputs.accepted_raw,
            traces={},
            now=f"{DAY}T00:00:00+00:00",
        )
    assert not (tmp_path / "second").exists()


def test_a_rehearsals_build_says_so(case, monkeypatch):
    monkeypatch.setattr(
        builder, "FACTS", dataclasses.replace(case.facts, rehearsal=True)
    )
    text = builder.upgrade_sentence(builder.Plan(), case.actions())
    assert text.endswith("STAND-IN: a rehearsal's build.")


@pytest.mark.parametrize(
    "change, message",
    [
        ({"draft": None}, "must hold exactly"),
        ({"surprise": 1}, "must hold exactly"),
        ({"engine": "policyengine-us 1.0.0"}, "does not come after"),
        ({"engine": "policyengine-us 99.0.0"}, "release.json"),
        ({"rehearsal": not REAL.rehearsal}, "disagree"),
    ],
)
def test_actions_that_are_not_the_releases_are_refused(case, change, message):
    actions = {**case.actions(), "rehearsal": REAL.rehearsal}
    builder.validate_actions(actions)
    with pytest.raises(Refusal, match=message):
        builder.validate_actions({**actions, **change})


def test_a_draft_needs_its_flag():
    draft = board.draft_actions(REAL.engine, "policyengine-us 1.0.0", DAY)
    with pytest.raises(Refusal, match="--allow-draft"):
        builder.validate_actions(draft)
    builder.validate_actions(draft, allow_draft=True)


def test_a_draft_reports_the_moves_and_nothing_else(case, outputs):
    before = builder.previous_engine(case.base.meta)
    draft = board.draft_actions(REAL.engine, before, DAY)
    assert builder.plan_upgrade(case.base, draft, case.computed).problems == []
    dropped = sorted(outputs.excluded)[0]
    for k in (case.spare, dropped):
        case.computed[k] += 1
    problems = builder.plan_upgrade(case.base, draft, case.computed).problems
    assert len(problems) == 2
    assert all(any(k[0] in p for p in problems) for k in (case.spare, dropped))


def test_the_installed_engine_and_core_must_be_the_releases():
    right = {
        "policyengine-us": REAL.engine_version,
        "policyengine-core": REAL.core_version,
    }
    actions = {"engine": REAL.engine, "draft": False}
    builder.check_installed(actions, right)
    for name in right:
        with pytest.raises(Refusal, match=name):
            builder.check_installed(actions, {**right, name: "1.0.0"})
    # A check sweep on a newer engine may bring another core.
    builder.check_installed(
        {**actions, "draft": True}, {**right, "policyengine-core": "1.0.0"}
    )


def test_the_base_must_be_the_release_named(monkeypatch):
    wrong = dataclasses.replace(REAL, base_sha256="0" * 64)
    monkeypatch.setattr(builder, "FACTS", wrong)
    with pytest.raises(Refusal, match="release.json names"):
        builder.load_base()


# --- Answers that go back in the score, and corrected references --------------


@pytest.fixture(scope="module")
def earlier(base):
    """The board's own drops but the trailing audit record: the ones whose engine
    value is the one they were decided on, and the amounts whose engine value isn't."""
    same, off = [], []
    for record in base.exclusions["exclusions"][:-1]:
        k, decided = board.key_of(record), record["frozen_value"]
        if base.previous[k] == decided:
            same.append(k)
        elif not board.is_flag(k[1]) and board.moved(k[1], decided, base.previous[k]):
            off.append(k)
    return Namespace(same=same, off=off)


@pytest.fixture
def ruled(case, outputs, earlier):
    """One output of each kind a ruling can name, beside the four new drops."""
    engine, law, several, held = outputs.amounts[6:10]
    back = Namespace(
        readings=earlier.same[0],
        settled=earlier.same[1],
        both=earlier.off[0],
        engine=earlier.off[1],
        law=earlier.off[2],
        held=earlier.off[3],
    )
    case.computed[case.spare] += 0.01
    case.correct(engine, case.computed[engine] + 40)
    case.correct(law, case.computed[law] + 40, gives=case.computed[law] + 7)
    for k in (back.both, back.engine):
        case.correct(k, case.base.previous[k])
    case.correct(
        back.law, case.base.previous[back.law] + 3, gives=case.computed[back.law]
    )
    # A ruling keeps the published value of these two against the engine's.
    case.keep(held, gives=case.computed[held] + 9)
    case.keep(back.held, gives=case.computed[back.held])
    case.several(several, back.readings, back.both)
    case.bring_back(back.readings, "readings")
    case.bring_back(back.settled, "settled")
    case.bring_back(back.both, "readings")
    for k in (back.engine, back.law, back.held):
        case.bring_back(k, "corrected")
    return Namespace(
        case=case, back=vars(back), engine=engine, law=law, several=several, held=held
    )


def test_every_kind_of_output_is_built_as_ruled(ruled, tmp_path, monkeypatch):
    case, back = ruled.case, set(ruled.back.values())
    built = write_build(case, tmp_path, monkeypatch)
    before, after = case.base.reference.values(), chain_tree(built).references
    corrected = {board.key_of(c): c for c in case.rulings["corrected"]}
    assert set(corrected) & back and set(corrected) - back
    kept = {ruled.held, ruled.back["held"]}
    for k, value in after.items():
        if k in corrected:
            assert value == corrected[k]["new"]
            assert (value == before[k]) == (k in kept)
        else:
            assert value == (before[k] + 0.01 if k == case.spare else before[k])
    # A kept value's row is the base's, byte for byte.
    rows = builder.parse_reference_csv(built.out.csv_text).rows
    was = {row.key: row.raw for row in case.base.reference.rows}
    assert all(row.raw == was[row.key] for row in rows if row.key in kept)
    record = json.loads((built.build / "reference_exclusions.json").read_text())
    base = case.base.exclusions
    assert set(record) == set(base) and record["rule"] == case.rulings["rule"]
    left = [r for r in base["exclusions"] if board.key_of(r) not in back]
    assert len(left) == len(base["exclusions"]) - 6
    assert record["exclusions"][: len(left) - 1] == left[:-1]
    assert record["exclusions"][-1] == left[-1]
    assert {board.key_of(r) for r in record["exclusions"][len(left) - 1 : -1]} == set(
        case.keys.values()
    )
    said = record["derivation"].removeprefix(base["derivation"])
    assert said != record["derivation"]
    assert "Five references were changed that day; their entries" in said
    assert (
        "Two scored references keep their values where the engine now gives others; "
        "their entries in the sidecar give the reason and what it rests on." in said
    )
    assert "Six excluded outputs went back in the score that day" in said

    last = builder.last_upgrade(built.out.meta)
    assert last["regenerated_exclusions"] == []
    was = {board.key_of(r): r for r in base["exclusions"]}
    assert last["returned_exclusions"] == [
        {**item, "record": was[board.key_of(item)]} for item in case.rulings["returned"]
    ]
    raw = (built.build / board.ACCEPTED_NAME).read_bytes()
    assert raw == case.inputs.accepted_raw
    assert last["accepted_readings"] == {
        "sha256": board.sha256_bytes(raw),
        "engine_version": case.facts.engine,
        "households": len(case.accepted["households"]),
        "outputs": 3,
    }
    changed = {board.key_of(c): c for c in last["changed"]}
    assert set(changed) == {*corrected, case.spare}
    assert "authorities" not in changed[case.spare]
    for k, item in corrected.items():
        entry = changed[k]
        assert (entry["previous"], entry["regenerated"]) == (item["old"], item["new"])
        for name in ("cause", "basis", "authorities"):
            assert entry[name] == item[name]
        gives = case.computed[k] if item["source"] == "law" else None
        assert entry.get("engine_value") == gives

    tree = chain_tree(built)
    for check in CHAIN_CHECKS:
        check(tree)


def test_the_chains_checks_refuse_a_return_or_a_correction_gone_wrong(
    ruled, tmp_path, monkeypatch
):
    whole = chain_tree(write_build(ruled.case, tmp_path, monkeypatch))
    explained = chain.test_every_later_upgrade_change_is_explained
    leaves = chain.test_an_exclusion_leaves_the_record_only_through_a_listed_restoration

    def last(tree):
        return tree.sidecar["revisions"][-1]

    def correction(tree):
        return next(c for c in last(tree)["changed"] if "authorities" in c)

    for check, fault in (
        (explained, lambda t: correction(t).pop("authorities")),
        (explained, lambda t: correction(t).update(authorities=[])),
        (explained, lambda t: correction(t).update(cause="engine_upgrade_within_1")),
        (leaves, lambda t: last(t)["returned_exclusions"].clear()),
        (
            leaves,
            lambda t: [
                entry["record"].update(note="edited")
                for entry in last(t)["returned_exclusions"]
            ],
        ),
    ):
        tree = copy.deepcopy(whole)
        fault(tree)
        # A correction with no authorities is refused as the sidecar is read.
        with pytest.raises((AssertionError, RecordError)):
            check(tree)


def test_a_ruling_keeps_a_reference_against_the_engines_other_last_digits(
    case, tmp_path, monkeypatch
):
    """The engine gives the approved reference in other last digits, which the build
    would publish. A ruling on it publishes the approved ones, to the last bit."""
    k = case.spare
    before = case.base.reference.values()[k]
    case.correct(k, before)
    near = case.computed[k] = math.nextafter(before, math.inf)
    item = next(i for i in case.rulings["corrected"] if board.key_of(i) == k)
    item.update(engine_with_cents=near, engine_on_whole_dollars=near)
    case.settle()
    built = write_build(case, tmp_path, monkeypatch)
    tree = chain_tree(built)
    assert tree.references[k] == before != near
    entry = next(
        c
        for c in builder.last_upgrade(built.out.meta)["changed"]
        if board.key_of(c) == k
    )
    assert entry["previous"] == entry["regenerated"] == before
    assert entry["authorities"] and "engine_value" not in entry
    for check in CHAIN_CHECKS:
        check(tree)
    # Where the engine gives those very digits, there is nothing to rule on.
    case.computed[k] = before
    item.update(engine_with_cents=before, engine_on_whole_dollars=before)
    case.settle()
    with pytest.raises(Unauthorized, match="keeps the engine's own value, so it needs"):
        case.actions()


@pytest.mark.parametrize("count", [0, 1, 2, None])
@pytest.mark.parametrize("new", [True, False])
def test_any_number_of_earlier_drops_can_go_back(
    case, count, new, tmp_path, monkeypatch
):
    """None of them, one, some or, with or without new drops, the whole record."""
    base = case.base
    if not new:
        for k in case.keys.values():
            del case.list["table"][listed_name(k)]
        case.drops, case.text["text"] = [], {}
        case.rerun()
        case.seal()
        # The ruling that held the yes is gone.
        case.rulings["rulings"]["d9002"].update(copy.deepcopy(YES))
    records = base.exclusions["exclusions"]
    # The audit record, which new drops otherwise go before, is the first to leave.
    for record in [records[-1], *records[:-1]][:count]:
        k = board.key_of(record)
        if board.moved(k[1], record["frozen_value"], base.previous[k]):
            case.correct(k, base.previous[k])
            case.bring_back(k, "corrected")
        else:
            case.bring_back(k)
    built = write_build(case, tmp_path, monkeypatch)
    added = {*case.keys.values()} if new else set()
    left = built.out.exclusions["exclusions"]
    back = len(records) if count is None else count
    assert len(left) == len(records) - back + len(added)
    where = {board.key_of(r): i for i, r in enumerate(left)}
    if back:
        assert builder.AUDIT_TAIL not in where
        assert {where[k] for k in added} == set(
            range(len(left) - len(added), len(left))
        )
    else:
        assert board.key_of(left[-1]) == builder.AUDIT_TAIL
    said = built.out.exclusions["derivation"].removeprefix(
        base.exclusions["derivation"]
    )
    sentences = {
        0: None,
        1: "One excluded output went back in the score that day; the sidecar's "
        "returned_exclusions gives its removed record and ruling.",
        2: "Two excluded outputs went back in the score that day; the sidecar's "
        "returned_exclusions gives their removed records and rulings.",
    }
    assert ("back in the score" in said) == bool(back)
    if sentences.get(back):
        assert sentences[back] in said
    if count is not None:
        assert "No scored reference moved by more than one cent." in said
    assert built.out.exclusions["rule"] == RULE != base.exclusions["rule"]
    accepted = builder.last_upgrade(built.out.meta)["accepted_readings"]
    assert (accepted["households"], accepted["outputs"]) == (1, 1)
    tree = chain_tree(built)
    for check in CHAIN_CHECKS:
        check(tree)


def test_a_correction_is_counted_in_the_derivation(case, outputs):
    k = outputs.amounts[6]
    case.correct(k, case.computed[k] + 40)
    plan = builder.plan_upgrade(case.base, case.actions(), case.computed)
    said = builder.upgrade_sentence(plan, case.actions())
    assert (
        "One reference was changed that day; its entry in the sidecar gives the "
        "reason and what it rests on. No other scored reference moved by more than one "
        "cent."
    ) in said
    assert "keeps its value" not in said


def test_a_value_kept_against_the_engine_leaves_its_row_alone(case, outputs):
    """The published value is right and the engine gives another one. The key gets no
    new value, and the sidecar and the derivation say so."""
    k = outputs.amounts[6]
    value = case.base.reference.values()[k]
    case.keep(k, gives=case.computed[k] + 40)
    actions = case.actions()
    plan = builder.plan_upgrade(case.base, actions, case.computed)
    assert (plan.problems, plan.new_values) == ([], {})
    (entry,) = plan.changed
    assert entry["previous"] == entry["regenerated"] == value
    assert entry["engine_value"] == case.computed[k]
    assert plan.kept == plan.corrected == [entry]
    said = builder.upgrade_sentence(plan, actions)
    assert (
        "No scored reference moved by more than one cent. One scored reference keeps "
        "its value where the engine now gives another; its entry in the sidecar gives "
        "the reason and what it rests on."
    ) in said


def test_a_yes_or_no_can_be_kept_against_the_engine(case, outputs):
    k = outputs.flags[1]
    case.keep(k, gives=1 - case.computed[k])
    plan = builder.plan_upgrade(case.base, case.actions(), case.computed)
    assert (plan.problems, plan.new_values) == ([], {})
    assert len(plan.kept) == 1


def twice(c, name):
    c.rulings[name].append(c.rulings[name][0])


def without(c, name, field):
    del c.rulings[name][0][field]


def moved_by(source):
    """The first correction from this source that changes the value."""
    return lambda c: next(
        item
        for item in c.rulings["corrected"]
        if item["source"] == source and item["new"] != item["old"]
    )


def kept(c):
    """The first correction that keeps the published value."""
    return next(i for i in c.rulings["corrected"] if i["new"] == i["old"])


RULED = {
    "corrected": moved_by("engine"),
    "returned": lambda c: c.rulings["returned"][0],
}


def edited(name, **change):
    return lambda c: RULED[name](c).update(change)


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda c: twice(c, "returned"), "returned lists .* more than once"),
        (lambda c: twice(c, "corrected"), "corrected lists .* more than once"),
        (lambda c: c.rulings["returned"].reverse(), "returned isn't sorted"),
        (lambda c: c.rulings["corrected"].reverse(), "corrected isn't sorted"),
        (edited("returned", decision="d1"), "names no ruling: 'd1'"),
        (edited("corrected", decision="d1"), "names no ruling: 'd1'"),
        (edited("returned", note="x"), "a returned output holds"),
        (lambda c: without(c, "returned", "because"), "a returned output holds"),
        (edited("returned", because="agreed"), "because is one of .* not 'agreed'"),
        (edited("corrected", note="x"), "a correction holds"),
        (lambda c: without(c, "corrected", "basis"), "a correction holds"),
        (edited("corrected", engine_value=1.0), "a correction holds"),
        (edited("corrected", source="law"), "a correction holds"),
        (edited("corrected", source="both"), "source is one of .'engine', 'law', "),
        (lambda c: without(c, "corrected", "with_cents"), "a correction holds"),
        (edited("corrected", on_whole_dollars="1"), "values are numbers"),
        (
            edited("corrected", cause="the question's whole dollars"),
            "goes with the source 'whole dollars', and with no other",
        ),
        (edited("corrected", new="12"), "values are numbers"),
        (edited("corrected", new=True), "values are numbers"),
        (edited("corrected", cause=" "), "needs a cause and a basis"),
        (edited("corrected", basis=None), "needs a cause and a basis"),
        (edited("corrected", cause="engine_upgrade_within_1"), "builder's own cause"),
        (edited("corrected", authorities=[]), "cites one authority or more"),
        (edited("corrected", authorities="law"), "cites one authority or more"),
        (edited("corrected", authorities=["law", ""]), "cites one authority or more"),
        (
            lambda c: kept(c).update(engine_value=kept(c)["old"]),
            "the engine gives the published value, so it needs no correction",
        ),
        (lambda c: kept(c).pop("engine_value"), "a correction holds"),
        (lambda c: c.accepted.update(rehearsal=True), "reference_readings.json is a r"),
        (lambda c: c.accepted.update(rehearsal="no"), "must say whether it is a reh"),
        (
            lambda c: c.accepted.pop("households"),
            "reference_readings.json: 'households' must be a nonempty list",
        ),
        (
            lambda c: c.accepted["households"].clear(),
            "reference_readings.json: 'households' must be a nonempty list",
        ),
        (lambda c: c.accepted["households"][0].pop("facts"), "an entry needs exactly"),
        (lambda c: c.accepted["households"][0]["rows"].pop(), "two rows or more"),
    ],
)
def test_a_faulty_return_correction_or_readings_record_is_refused(
    ruled, change, message
):
    built = ruled.case.built()
    change(ruled.case)
    for check in (ruled.case.actions, lambda: ruled.case.check(built)):
        with pytest.raises(Unauthorized, match=message):
            check()


@pytest.mark.parametrize(
    "which, because, message",
    [
        ("settled", "readings", "the readings record doesn't list it"),
        ("settled", "corrected", "no correction names it"),
        ("readings", "corrected", "no correction names it"),
        ("readings", "settled", "the readings record or a correction names it"),
        ("engine", "settled", "the readings record or a correction names it"),
        ("both", "settled", "the readings record or a correction names it"),
    ],
)
def test_the_reason_for_a_return_has_to_be_true(ruled, which, because, message):
    k = ruled.back[which]
    (item,) = [i for i in ruled.case.rulings["returned"] if board.key_of(i) == k]
    item["because"] = because
    with pytest.raises(
        Unauthorized, match=f"{k[0]}.* because is {because}, and {message}"
    ):
        ruled.case.actions()


def test_an_output_with_several_answers_and_a_correction_gives_either_reason(ruled):
    (item,) = [
        i
        for i in ruled.case.rulings["returned"]
        if board.key_of(i) == ruled.back["both"]
    ]
    for because in ("readings", "corrected"):
        item["because"] = because
        assert ruled.case.actions()


def test_a_return_at_a_value_the_engine_does_not_give_needs_a_correction(case, earlier):
    """The first sweep doesn't say so: the engine's value is the last engine's too."""
    k = earlier.off[0]
    case.bring_back(k)
    with pytest.raises(Unauthorized, match="corrected has to say which value it takes"):
        case.actions()
    case.rulings["returned"][0]["because"] = "corrected"
    # Either the engine's value is right, or the published one is.
    for ruled in (
        lambda: case.correct(k, case.base.previous[k]),
        lambda: case.keep(k, gives=case.base.previous[k]),
    ):
        case.rulings["corrected"] = []
        ruled()
        assert case.actions()


@pytest.mark.parametrize("cents, ok", [(0.4, False), (1, True), (-1, True)])
def test_a_value_is_kept_against_an_engine_that_gives_another_amount(
    case, outputs, cents, ok
):
    """A cent apart is another amount: the engine doesn't give the published one."""
    k = outputs.amounts[6]
    assert case.computed[k] == 6127.0
    case.keep(k, gives=case.computed[k] + cents / 100)
    if ok:
        assert case.actions()
        return
    with pytest.raises(Unauthorized, match="so it needs no correction"):
        case.actions()


def test_a_reference_is_kept_as_the_engines_only_where_the_engine_gives_it(
    case, outputs
):
    """A correction that keeps the published value for other last digits says that it
    is the engine's. Where the engine gives another amount, it isn't."""
    k = outputs.amounts[6]
    case.correct(k, case.base.reference.values()[k])
    case.computed[k] += 40
    with pytest.raises(Unauthorized, match="stale correction: .* says the engine giv"):
        case.actions()


def test_a_ruling_can_move_a_reference_by_less_than_a_dollar(case, outputs):
    """The engine gets a state's percentage wrong by half a dollar. Any answer within a
    dollar counts, and still the reference is the right one, for that reason. It has
    nothing to do with the question's whole dollars."""
    k = outputs.amounts[6]
    old = case.base.reference.values()[k]
    case.correct(k, old + 0.54, gives=old)
    (item,) = case.rulings["corrected"]
    assert item["source"] == "law"
    plan = builder.plan_upgrade(case.base, case.actions(), case.computed)
    assert (plan.problems, plan.new_values) == ([], {k: old + 0.54})
    item.update(source="whole dollars", cause=board.WHOLE_DOLLARS_CAUSE)
    with pytest.raises(Unauthorized, match="its amounts say 'law'"):
        case.actions()


@pytest.mark.parametrize("source", ["engine", "law"])
@pytest.mark.parametrize("cents, ok", [(0.4, True), (1, False), (-1, False)])
def test_a_correction_says_what_the_engine_gives_to_the_cent(
    case, outputs, source, cents, ok
):
    k = outputs.amounts[6]
    gives = None if source == "engine" else case.computed[k] + 7
    case.correct(k, case.computed[k] + 40, gives=gives)
    case.computed[k] += cents / 100
    # The accepted answers' own run is on the same engine here, so it moves with the
    # sweep: test_one_engine_gives_one_amount_in_both_runs has the two apart.
    case.rulings["corrected"][-1]["engine_with_cents"] = case.computed[k]
    if ok:
        assert case.actions()
        return
    with pytest.raises(Unauthorized, match="stale correction: .* the engine gives"):
        case.actions()


def test_one_engine_gives_one_amount_in_both_runs(case, outputs):
    """The accepted answers' own run and this sweep are one run where one engine made
    both. An earlier engine's run can give another amount."""
    k = outputs.amounts[6]
    case.correct(k, case.computed[k] + 40, gives=case.computed[k] + 7)
    assert case.actions()
    case.rulings["corrected"][-1]["engine_with_cents"] += 0.004
    apart = "the engine behind the accepted answers is .*, and engine_with_cents is"
    with pytest.raises(Unauthorized, match=apart):
        case.actions()
    engine = case.facts.engine
    assert len(board.own_run_problems(case.inputs, engine, case.computed)) == 1
    case.accepted = {**case.accepted, "engine": "policyengine-us 1.0.0"}
    assert board.own_run_problems(case.inputs, engine, case.computed) == []


def test_an_output_is_in_one_part_of_the_rulings(ruled):
    """Dropped, kept or returned; and nothing dropped is corrected or has several
    accepted answers."""
    case = ruled.case
    dropped, back = case.keys[UNLISTED_INPUT], ruled.back["settled"]
    whole = copy.deepcopy(case.rulings)

    def refused(message):
        with pytest.raises(Unauthorized, match=message):
            case.actions()
        case.rulings = copy.deepcopy(whole)

    case.bring_back(dropped)
    refused(f"{dropped[0]}.* is both approved for dropping and returned")
    case.rulings["kept"].append(case.named(back, decision="d9002"))
    refused(f"{back[0]}.* is both kept and returned")
    held = case.computed[dropped]
    case.correct(dropped, held + 40)
    case.computed[dropped] = held
    refused(f"{dropped[0]}.* is corrected and dropped")
    case.several(dropped)
    refused(f"{dropped[0]}.* is in the readings record and dropped")


def test_a_yes_or_no_can_be_corrected_to_the_other(case, outputs):
    k = outputs.flags[1]
    new = 1 - case.computed[k]
    case.correct(k, new)
    plan = builder.plan_upgrade(case.base, case.actions(), case.computed)
    assert plan.problems == [] and plan.new_values == {k: new}
    case.rulings["corrected"][0]["new"] = 0.5
    with pytest.raises(Unauthorized, match="a yes/no answer is 1 or 0"):
        case.actions()


def test_a_law_correction_the_engine_agrees_with_is_the_engines(case, outputs):
    k = outputs.amounts[6]
    new = case.computed[k] + 40
    for cents, ok in ((0, False), (0.4, False), (1, True)):
        case.rulings["corrected"] = []
        case.correct(k, new, gives=new + cents / 100)
        if ok:
            assert case.actions()
            continue
        with pytest.raises(Unauthorized, match="and its amounts say 'engine'"):
            case.actions()


def test_a_reference_from_whole_dollars_keeps_its_own_name(case, outputs):
    """The builder knows two sources, so it gets the law's name with the reference's
    own beside it. The sidecar then tells the two apart by the cause."""
    whole, law, engine = outputs.amounts[6:9]
    case.correct(whole, case.computed[whole] + 40, gives=case.computed[whole], whole=1)
    case.correct(law, case.computed[law] + 40, gives=case.computed[law])
    case.correct(engine, case.computed[engine] + 40)
    actions = case.actions()
    given = {board.key_of(item): item for item in actions["corrected"]}
    assert (given[whole]["source"], given[whole]["comes_from"]) == (
        "law",
        "whole dollars",
    )
    assert "comes_from" not in given[law] | given[engine]
    plan = builder.plan_upgrade(case.base, actions, case.computed)
    assert plan.problems == []
    entries = {board.key_of(entry): entry for entry in plan.changed}
    assert entries[whole]["engine_value"] == case.computed[whole]
    found = {k: recorded_source(entry) for k, entry in entries.items()}
    assert found == {whole: "whole dollars", law: "law", engine: "engine"}


TRUE = {
    "engine": {},
    "law": {"gives": -40},
    "whole dollars": {"gives": -40, "whole": 1},
}


@pytest.mark.parametrize("said", TRUE)
@pytest.mark.parametrize("true", TRUE)
def test_a_correction_sorted_wrongly_is_refused(case, outputs, true, said):
    """The amounts say where a reference comes from. Whoever writes another source, with
    all the fields and the cause that go with it, is stopped."""
    k = outputs.amounts[6]
    new, more = case.computed[k] + 40, dict(TRUE[true])
    if "gives" in more:
        more["gives"] += new
    case.correct(k, new, **more)
    assert case.actions()
    (item,) = case.rulings["corrected"]
    item["source"] = said
    item["cause"] = board.WHOLE_DOLLARS_CAUSE if said == "whole dollars" else "MOCK"
    if said == "engine":
        item.pop("engine_value", None)
    else:
        item.setdefault("engine_value", case.computed[k])
    if said == true:
        assert case.actions()
        return
    with pytest.raises(Unauthorized, match=f"amounts say {true!r}|stale correction"):
        case.actions()


@pytest.mark.parametrize("cents, ok", [(0, True), (0.4, True), (1, False)])
def test_the_engine_has_to_give_a_whole_dollar_reference_too(case, outputs, cents, ok):
    """Otherwise nobody knows where it comes from, and a person has to look."""
    k = outputs.amounts[6]
    new = case.computed[k] + 40
    case.correct(k, new, gives=case.computed[k], whole=True)
    case.rulings["corrected"][0]["engine_on_whole_dollars"] = new + cents / 100
    if ok:
        assert case.actions()
        return
    with pytest.raises(Unauthorized, match="Someone has to say where the reference"):
        case.actions()


def test_a_reference_can_be_corrected_by_less_than_a_cent(case, outputs):
    """The approved amount is published to its last digit. Without a correction the
    build would take the engine's digits, so one that names those needs none."""
    k = outputs.amounts[6]
    old = case.base.reference.values()[k]
    case.correct(k, old + 0.004, gives=old)
    case.rulings["corrected"][0].update(source="engine")
    del case.rulings["corrected"][0]["engine_value"]
    plan = builder.plan_upgrade(case.base, case.actions(), case.computed)
    assert (plan.problems, plan.new_values) == ([], {k: old + 0.004})
    case.rulings["corrected"] = []
    case.correct(k, old + 0.004)
    with pytest.raises(Unauthorized, match="so it needs no correction"):
        case.actions()


def household(ruled, k):
    (found,) = [
        h for h in ruled.case.accepted["households"] if h["scenario_id"] == k[0]
    ]
    return found


def first_value(ruled, k, change):
    """Change what the first row gives for one output."""
    entry = household(ruled, k)
    row, spot = entry["rows"][0]["values"], entry["outputs"].index(k[1])
    row[spot] = change(row[spot])


def test_the_scorer_reads_the_key_as_the_build_writes_it(base):
    """pandas' fast reader gives three of the published references a last bit away
    from the number written."""
    text = builder.render_reference_csv(base.reference, {})
    written = [row.value for row in base.reference.rows]
    assert read_csv(io.StringIO(text))["value"].tolist() == written
    assert pd.read_csv(io.StringIO(text))["value"].tolist() != written


def test_a_reference_in_other_digits_is_refused_before_the_sweep(case, earlier):
    """A made-up amount that pandas' fast reader gives other last digits, in either row
    of a household with two answers."""
    k, amount = earlier.off[0], 1428.5714285714287
    case.correct(k, amount)
    case.bring_back(k, "readings")
    case.several(k)
    rows = case.accepted["households"][0]["rows"]
    other = float(pd.read_csv(io.StringIO(f"value\n{amount!r}\n"))["value"][0])
    assert other != amount == rows[0]["values"][0]
    assert case.actions()
    rows[0]["values"] = [other]
    case.settle()
    first = f"first row gives {other!r}, and its correction {amount!r}"
    with pytest.raises(Unauthorized, match=re.escape(first)):
        case.actions()
    rows[0]["values"], rows[1]["values"] = [amount], [other]
    case.settle()
    later = (
        f"{k}: the readings record's row [1] gives {other!r}, the reference in other "
        f"digits. Use {amount!r}"
    )
    with pytest.raises(Unauthorized, match=re.escape(later)):
        case.actions()


def renamed(ruled, k, scenario):
    corrected = ruled.case.rulings["corrected"]
    next(i for i in corrected if board.key_of(i) == k)["scenario_id"] = scenario
    corrected.sort(key=board.key_of)


@pytest.mark.parametrize(
    "change, message",
    [
        (
            lambda r: household(r, r.several).update(scenario_id="scenario_x"),
            "is in the readings record, and it is not an output of the key",
        ),
        (
            lambda r: renamed(r, r.engine, "scenario_999"),
            "is corrected, and it is not an output of the key",
        ),
        (
            lambda r: RULED["corrected"](r.case).update(
                old=RULED["corrected"](r.case)["old"] + 1e-6
            ),
            "stale correction: .* starts from",
        ),
        (
            lambda r: r.case.computed.update(
                {r.engine: r.case.computed[r.engine] + 0.02}
            ),
            "stale correction: .* says the engine gives",
        ),
        (
            lambda r: r.case.computed.update({r.law: r.case.computed[r.law] + 0.02}),
            "stale correction: .* says the engine gives",
        ),
        (
            lambda r: first_value(r, r.several, lambda value: 1.25),
            "the readings record's first row gives 1.25, and",
        ),
    ],
)
def test_a_return_or_correction_that_does_not_fit_the_board_is_refused(
    ruled, change, message
):
    change(ruled)
    ruled.case.settle()
    with pytest.raises(Unauthorized, match=f"refusing the changes:(.|\n)*{message}"):
        ruled.case.actions()


@pytest.mark.parametrize(
    "change, message",
    [
        (
            lambda c: c.bring_back(c.agreed),
            "is in rulings.json's returned, and its line in outputs says otherwise",
        ),
        (lambda c: c.rulings["returned"].clear(), "is corrected and dropped"),
        (
            lambda c: c.rulings["returned"].clear(),
            "is 'dropped', and the readings record lists it",
        ),
        (lambda c: c.rulings["kept"].clear(), "names no ruling, and d9002 covers it"),
    ],
)
def test_the_parts_of_the_rulings_say_the_same_of_each_output(ruled, change, message):
    change(ruled.case)
    ruled.case.settle()
    with pytest.raises(Unauthorized, match=message):
        ruled.case.actions()


@pytest.mark.parametrize("name", ["approved", "kept", "returned"])
def test_each_part_and_outputs_name_one_ruling(ruled, name):
    case = ruled.case
    item = case.rulings[name][0]
    k = board.key_of(item)
    item["decision"] = "d9008"
    with pytest.raises(Unauthorized, match=f"{k[0]}.* is {name} by d9008, and rulings"):
        case.actions()
    case.settle()
    case.rulings[name].remove(item)
    with pytest.raises(Unauthorized, match=re.escape(str(k))):
        case.actions()


@pytest.mark.parametrize("which", ["returned", "corrected"])
def test_a_ruling_that_changes_a_reference_is_dated_by_the_build(ruled, which):
    case = ruled.case
    case.rulings["rulings"]["d9006"] = {**case.rulings["rulings"]["d9005"]}
    item = next(
        i
        for i in case.rulings[which]
        if board.key_of(i) in (ruled.back["settled"], ruled.engine)
    )
    item["decision"] = "d9006"
    case.settle()
    assert case.actions()
    ruling = case.rulings["rulings"]["d9006"]
    ruling["date"] = "2099-01-01"
    with pytest.raises(Unauthorized, match=f"is {which} by d9006, dated 2099-01-01"):
        case.actions()
    if which == "returned":
        # Nor can it be older than the record it removes.
        ruling["date"] = "2026-01-01"
        with pytest.raises(Unauthorized, match="when it was dropped"):
            case.actions()


@pytest.mark.parametrize(
    "fault, message",
    [
        ("still there", "returned: .* goes back in the score and is still dropped"),
        ("gone", "returned: .* left the record and no ruling returns it"),
        ("reordered", "earlier records changed"),
        ("unknown", "is returned, and the board doesn't drop it"),
        ("several", "is in the readings record and dropped"),
    ],
)
def test_a_record_with_the_wrong_returns_is_refused(ruled, earlier, fault, message):
    """What the release's later steps check on the installed record."""
    case, built = ruled.case, ruled.case.built()
    assert len(case.check(built)) == 4
    back = ruled.back["settled"]
    (record,) = [
        r for r in case.base.exclusions["exclusions"] if board.key_of(r) == back
    ]
    if fault == "still there":
        built.insert(0, record)
    elif fault == "gone":
        del built[0]
    elif fault == "reordered":
        built[0], built[1] = built[1], built[0]
    elif fault == "unknown":
        case.bring_back(case.agreed)
    else:
        case.several(board.key_of(built[0]))
    with pytest.raises(Unauthorized, match=message):
        case.check(built)


@pytest.mark.parametrize(
    "fault, message",
    [
        ("silent", "is scored and moves by more than one cent.* No ruling corrects it"),
        ("not the engine's", "the correction for .* and says the engine gives"),
        ("another old value", "the correction for .* starts from"),
        ("a drop", "corrected can't name"),
        ("not dropped", "returned_exclusions can't name"),
    ],
)
def test_the_builder_holds_the_actions_to_the_key_itself(ruled, fault, message):
    case, actions = ruled.case, copy.deepcopy(ruled.case.actions())
    item = next(i for i in actions["corrected"] if board.key_of(i) == ruled.engine)
    if fault == "silent":
        actions["corrected"].remove(item)
    elif fault == "not the engine's":
        case.computed[ruled.engine] += 1
    elif fault == "another old value":
        item["old"] += 1
    elif fault == "a drop":
        item.update(case.named(case.keys[UNLISTED_INPUT]))
    else:
        actions["returned_exclusions"].append(case.named(case.agreed))
    problems = builder.plan_upgrade(case.base, actions, case.computed).problems
    assert any(re.search(message, problem) for problem in problems), problems


@pytest.mark.parametrize(
    "fault, message",
    [
        ("another record", "the readings record isn't the one the actions name"),
        ("row 0", "the first row gives"),
        ("a dropped output", "is not a scored reference output"),
        ("a lost return", "the returned records aren't the ones that left"),
        ("a value", "isn't as corrected"),
    ],
)
def test_a_build_whose_files_disagree_writes_nothing(
    ruled, fault, message, tmp_path, monkeypatch
):
    from policybench.reference_readings import ReferenceReadingError

    case = ruled.case
    built = write_build(case, tmp_path, monkeypatch)
    plan, actions = copy.deepcopy(built.plan), copy.deepcopy(built.actions)
    raw = case.inputs.accepted_raw
    if fault == "another record":
        raw += b"\n"
    elif fault in ("row 0", "a dropped output"):
        if fault == "row 0":
            # One bit off: the readers compare the two exactly.
            first_value(ruled, ruled.several, lambda v: math.nextafter(v, math.inf))
            case.settle()
        else:
            case.several(case.keys[UNLISTED_INPUT])
        raw = case.inputs.accepted_raw
        actions["reference_readings_sha256"] = board.sha256_bytes(raw)
    elif fault == "a lost return":
        actions["returned_exclusions"][0]["record"] = {}
    else:
        for item in actions["corrected"]:
            item["new"] += 0.001
    with pytest.raises((Refusal, ReferenceReadingError), match=message):
        builder.write_outputs(
            tmp_path / "second",
            case.base,
            plan,
            actions,
            bundle={},
            fix_modules=[],
            provenance={},
            accepted_raw=raw,
            traces={},
            now=f"{DAY}T00:00:00+00:00",
        )
    assert not (tmp_path / "second").exists()


def test_verify_holds_the_built_readings_to_the_folders(
    ruled, tmp_path, monkeypatch, capsys
):
    case = ruled.case
    build = write_build(case, tmp_path, monkeypatch).build
    case.sweep["sha256"] = board.sha256_bytes((build / "computed.csv").read_bytes())
    monkeypatch.setattr(board, "load_release_facts", lambda _: case.facts)
    (tmp_path / "list.json").write_bytes(case.raw)
    step = ["verify", "--build", str(build), "--list", str(tmp_path / "list.json")]
    board.main(step)
    assert "4 new drops and 6 back in the score" in capsys.readouterr().out
    path = build / board.ACCEPTED_NAME
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(Unauthorized, match="reference_readings.json isn't this folder"):
        board.main(step)
    path.unlink()
    with pytest.raises(Unauthorized, match="reference_readings.json is missing"):
        board.main(step)


def test_a_draft_asks_for_a_drop_or_a_correction(case):
    before = builder.previous_engine(case.base.meta)
    draft = board.draft_actions(REAL.engine, before, DAY)
    case.computed[case.spare] += 1
    (problem,) = builder.plan_upgrade(case.base, draft, case.computed).problems
    assert "Unless the rulings drop or correct it" in problem


# --- Timing ------------------------------------------------------------------


def test_the_timing_script_passes_the_list_to_the_builder(tmp_path):
    args, computed = timing.builder_arguments(
        ["--actions", "a.json", "--list", "L.json", f"--out-dir={tmp_path}"]
    )
    assert args[args.index("--list") + 1] == str(Path("L.json").resolve())
    assert computed == (tmp_path / "computed.csv").resolve()
    with pytest.raises(timing.Refusal, match="cannot take"):
        timing.builder_arguments(["--approve", "x"])


def test_the_publication_check_lists_any_scored_difference(case, outputs):
    before = {k: ("", v) for k, v in case.base.previous.items()}
    after = dict(before)
    near, dropped = outputs.amounts[0], sorted(outputs.excluded)[0]
    after[near] = ("", before[near][1] + 0.005)
    after[dropped] = ("", before[dropped][1] + 1)
    _, found = timing.compare(before, after, "1", "2", frozenset(outputs.excluded))
    assert found["scored_differ"] == ["|".join(near)]
    assert found["excluded_differ"] == ["|".join(dropped)]
    assert found["scored_same"] == found["scored_outputs"] - 1


def pypi(**uploads):
    return {
        "releases": {
            version.strip("v").replace("_", "."): [
                {"packagetype": "bdist_wheel", "upload_time_iso_8601": at}
            ]
            for version, at in uploads.items()
        }
    }


@pytest.fixture
def swept(written, monkeypatch, tmp_path):
    """The made-up build with its first sweep and timing record beside it."""
    engine = "v" + REAL.engine_version.replace(".", "_")
    state = {"pypi": pypi(**{engine: "2026-01-01T00:00:00Z"})}
    monkeypatch.setattr(timing, "FACTS", written.case.facts)
    monkeypatch.setattr(timing, "read_pypi", lambda: state["pypi"])
    monkeypatch.setattr(timing, "dist_info", lambda venv, engine: Path(venv))
    monkeypatch.setattr(timing, "engine_install", lambda venv, engine: {})
    monkeypatch.setattr(timing, "birth_time", lambda path: 1_780_000_000.0)
    first = tmp_path / "first/computed.csv"
    first.parent.mkdir()
    first.write_bytes((written.build / "computed.csv").read_bytes())
    receipt = {
        "engine": REAL.engine_version,
        "exit_code": 1,
        "builder_sha256": timing.sha256(timing.BUILDER),
        "first_output_sha256": timing.sha256(first),
    }
    timing.draft_receipt(first).write_text(json.dumps(receipt))
    (tmp_path / "final_actions.json").write_text(board.dump(written.actions))

    def record():
        found = timing.sweep(Namespace(venv=tmp_path, first_output=first))
        found["final_build"] = timing.final_build_record(
            REAL.engine_version,
            tmp_path / "final_actions.json",
            written.build,
            written.build / "computed.csv",
            0,
            1,
        )
        path = timing.timing_path(tmp_path)
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(found))
        return found

    args = Namespace(
        build=written.build, snapshot=written.build, into=tmp_path, check_venv=None
    )
    return Namespace(state=state, engine=engine, record=record, args=args, w=written)


def test_the_timing_record_follows_the_releases_engine(swept, tmp_path):
    found = swept.record()
    assert found["reference_sweep"]["engine"] == REAL.engine_version
    assert "rehearsal" not in found
    assert found["reference_sweep"]["first_output"].endswith(": first/computed.csv")
    record = timing.check(swept.args)
    checked = record["publication_check"]
    assert "still the newest" in checked["result"]
    # The record is published: no path of the machine that made it.
    assert str(tmp_path) not in json.dumps(record)
    scored = len(swept.w.case.base.previous) - len(swept.w.out.exclusions["exclusions"])
    assert checked["scored_outputs"] == scored


def test_a_build_under_another_check_of_the_tree_is_refused(swept, tmp_path):
    found = swept.record()
    path = timing.timing_path(tmp_path)
    ours = found["final_build"].pop("checked_reform_sha256")
    assert ours == timing.sha256(timing.CHECKED_REFORM)
    # The first sweep of 23 December ran without the check, and its record says so.
    assert "checked_reform_sha256" not in found["reference_sweep"]
    for other in ({}, {"checked_reform_sha256": "0" * 64}):
        final = {**found["final_build"], **other}
        path.write_text(json.dumps({**found, "final_build": final}))
        with pytest.raises(timing.Refusal, match="must match the reviewed build"):
            timing.check(swept.args)


def test_a_rehearsals_timing_record_goes_no_further(swept, tmp_path, monkeypatch):
    """Nor does a release's in a rehearsal."""
    found = swept.record()
    assert timing.check(swept.args)
    path = timing.timing_path(tmp_path)
    path.write_text(json.dumps({**found, "rehearsal": True}))
    with pytest.raises(timing.Refusal, match="is a rehearsal's, and release.json"):
        timing.check(swept.args)
    facts = dataclasses.replace(swept.w.case.facts, rehearsal=True)
    monkeypatch.setattr(timing, "FACTS", facts)
    assert timing.own_record(path)["rehearsal"] is True
    path.write_text(json.dumps(found))
    with pytest.raises(timing.Refusal, match="is the release's, and release.json"):
        timing.check(swept.args)


def test_an_engine_that_was_not_the_newest_is_refused(swept):
    swept.state["pypi"] = pypi(
        **{swept.engine: "2026-01-01T00:00:00Z", "v99_0_0": "2026-01-02T00:00:00Z"}
    )
    with pytest.raises(timing.Refusal, match="was not the newest"):
        swept.record()


@pytest.mark.parametrize("move", [0.0, 0.001, 0.01, 0.02])
def test_a_newer_engine_at_publication(swept, monkeypatch, tmp_path, move):
    """The later gates want every scored answer the same, so any difference stops the
    check itself, once the record is written."""
    swept.record()
    swept.state["pypi"]["releases"].update(
        pypi(v99_0_0="2026-06-01T00:00:00Z")["releases"]
    )
    with pytest.raises(timing.Refusal, match="pass --check-venv"):
        timing.check(swept.args)
    case = swept.w.case
    computed = {**case.computed, case.agreed: case.computed[case.agreed] + move}
    path = tmp_path / "newer.csv"
    builder.write_computed(path, case.base, computed, {})
    monkeypatch.setattr(timing, "ROOT", tmp_path)
    monkeypatch.setattr(timing, "run_check_sweep", lambda *_: (path, {}))
    monkeypatch.setattr(timing, "birth_time", lambda path: 1_790_000_000.0)
    swept.args.check_venv = tmp_path
    command = ["check", "--build", str(swept.w.build), "--check-venv", str(tmp_path)]
    command += ["--snapshot", str(swept.w.build), "--into", str(tmp_path)]
    if move:
        with pytest.raises(timing.Refusal, match="moves scored .*do not publish"):
            timing.main(command)
    else:
        timing.main(command)
    checked = json.loads(timing.timing_path(tmp_path).read_text())["publication_check"]
    assert checked["engine"] == "99.0.0"
    assert checked["scored_differ"] == (["|".join(case.agreed)] if move else [])


def test_the_releases_own_check_runs_on_the_releases_own_build(
    swept, tmp_path, monkeypatch
):
    """The driver and the paper read that folder, whatever a record names, so a check of
    another one is refused before it writes into the audit folder."""
    before = swept.record()
    monkeypatch.setattr(timing, "AUDIT", tmp_path.resolve())
    elsewhere = tmp_path / "another-build"
    elsewhere.mkdir()
    for path in swept.w.build.iterdir():
        (elsewhere / path.name).write_bytes(path.read_bytes())
    own, swept.args.build = swept.args.build, elsewhere
    with pytest.raises(timing.Refusal, match="the release's own check runs on"):
        timing.check(swept.args)
    assert timing.own_record(timing.timing_path(tmp_path)) == before
    # Its own folder passes, and so does another one outside the audit folder.
    swept.args.build = own
    assert timing.check(swept.args)["publication_check"]
    monkeypatch.setattr(timing, "AUDIT", (tmp_path / "audit").resolve())
    swept.args.build = elsewhere
    assert timing.check(swept.args)["publication_check"]


@pytest.mark.parametrize("name", LEFT_OVER)
def test_a_file_of_the_dropped_exception_stops_the_check(swept, tmp_path, name):
    """No release stays on an engine that a newer one contradicts, whatever a file says
    of it. One that an earlier version of this folder had stops the check."""
    before = swept.record()
    (tmp_path / name).write_text("{}")
    with pytest.raises(timing.Refusal, match=f"has {name}, and no release may stay on"):
        timing.check(swept.args)
    assert timing.own_record(timing.timing_path(tmp_path)) == before


@pytest.mark.parametrize("name", timing.BUILD_FILES[1:])
def test_a_build_that_is_not_the_snapshots_is_refused(swept, tmp_path, name):
    swept.record()
    other = tmp_path / "snapshot"
    other.mkdir()
    for file in timing.BUILD_FILES:
        (other / file).write_bytes((swept.w.build / file).read_bytes())
    swept.args.snapshot = other
    assert timing.check(swept.args)
    (other / name).write_text("{}")
    with pytest.raises(timing.Refusal, match=f"{name} is not the committed snapshot's"):
        timing.check(swept.args)
    (swept.w.build / name).unlink()
    with pytest.raises(timing.Refusal, match=f"lacks .*{name}"):
        timing.check(swept.args)


@pytest.mark.parametrize(
    "which, move, ok",
    [
        # The engine gives the corrected value to the cent.
        ("engine", 0.0, True),
        ("engine", 0.004, True),
        ("engine", 0.01, False),
        # The sidecar gives the engine's value beside one that comes from the law.
        ("law", 0.0, True),
        ("law", 0.001, False),
        # So it does beside one a ruling keeps.
        ("held", 0.0, True),
        ("held", 0.001, False),
        ("several", 0.001, False),
    ],
)
def test_the_sweep_gives_what_a_correction_says(
    ruled, which, move, ok, tmp_path, monkeypatch
):
    build = write_build(ruled.case, tmp_path, monkeypatch).build
    k = getattr(ruled, which)
    computed = {**ruled.case.computed, k: ruled.case.computed[k] + move}
    builder.write_computed(build / "computed.csv", ruled.case.base, computed, {})

    def check():
        return timing.build_problems(build, REAL.engine_version, build)

    if not ok:
        with pytest.raises(timing.Refusal, match=f"not its scored references.*{k[0]}"):
            check()
        return
    assert k not in check()[1]
    path = build / "reference_outputs.csv.meta.json"
    meta = json.loads(path.read_text())
    (entry,) = [c for c in meta["revisions"][-1]["changed"] if board.key_of(c) == k]
    entry["regenerated"] += 0.001
    path.write_text(json.dumps(meta))
    with pytest.raises(timing.Refusal, match=f"not its scored references.*{k[0]}"):
        check()


# --- Explanations and defects ------------------------------------------------


@pytest.fixture
def words(case):
    """Two explanation rows, the second for the answer that moves."""
    value = case.base.reference.values()[case.spare]
    rows = [narratives.FIELDS]
    rows.append(["us", *case.agreed, "1.0", "3", "It is $1.", ""])
    rows.append(["us", *case.spare, repr(value), "3", f"It is ${value:,.2f}.", ""])
    text = io.StringIO()
    csv.writer(text, lineterminator="\n").writerows(rows)
    return Namespace(
        text=text.getvalue(),
        value=value,
        name="|".join(case.spare),
        item=lambda value: case.named(case.spare, regenerated=value),
        traces={"|".join(case.spare): {"trace": "a\nb"}},
    )


def test_explanations_keep_their_bytes_when_nothing_moved(words):
    assert narratives.carry(words.text, [], {}, {}) == (words.text, [])


def test_a_kept_value_keeps_its_published_explanation(words):
    """The engine's trace gives another value, so nothing of it goes in the row. A new
    text for it still has to state the value."""
    item = {**words.item(words.value), "previous": words.value}
    assert narratives.carry(words.text, [item], {}, {}) == (words.text, [])
    # Three published rows give their value with another last digit than the file.
    near = math.nextafter(words.value, 0)
    other = words.text.replace(repr(words.value), repr(near))
    assert other != words.text
    assert narratives.carry(other, [item], {}, {}) == (other, [])
    now = f"The answer is ${words.value:,.2f}. The engine gives another."
    new = {words.name: now}
    text, rewritten = narratives.carry(words.text, [item], words.traces, new)
    assert rewritten == [words.name] and now in text
    with pytest.raises(narratives.Refusal, match="doesn't state"):
        narratives.carry(words.text, [item], words.traces, {words.name: "It is $1."})


def test_an_explanation_that_still_states_the_value_keeps_its_words(words):
    value = round(words.value, 2) + 0.001
    text, new = narratives.carry(words.text, [words.item(value)], words.traces, {})
    assert new == [] and text.splitlines()[:2] == words.text.splitlines()[:2]
    row = list(csv.reader(io.StringIO(text)))[2]
    assert row[3:5] == [repr(value), "2"] and f"${words.value:,.2f}" in row[5]


def test_an_explanation_that_states_the_old_value_needs_new_words(words):
    item = words.item(round(words.value, 2) + 0.01)
    with pytest.raises(narratives.Refusal, match="doesn't state"):
        narratives.carry(words.text, [item], words.traces, {})
    # The published words are kept in whatever form they open. New ones have a form.
    other = {words.name: f"It is ${item['regenerated']:,.2f}."}
    with pytest.raises(narratives.Refusal, match=r"answer first \('The answer is \$"):
        narratives.carry(words.text, [item], words.traces, other)
    new = {words.name: f"The answer is ${item['regenerated']:,.2f}."}
    text, rewritten = narratives.carry(words.text, [item], words.traces, new)
    assert rewritten == [words.name] and new[words.name] in text
    with pytest.raises(narratives.Refusal, match="has no trace"):
        narratives.carry(words.text, [item], {}, new)


def test_a_new_text_may_name_the_old_value_too(words):
    """A corrected answer's old value can still be one of several accepted ones."""
    item = words.item(round(words.value, 2) + 40)
    now = f"The answer is ${item['regenerated']:,.2f}"
    then = f"The answer is ${words.value:,.2f}"
    both = f"{now}. {then} if he paid."
    for hand in (
        both,
        {"text": both, "states": then},
        {"text": f"{then}. {now} if she paid.", "states": now},
        {"text": both, "states": "The answer"},
        {"text": both},
        {"text": both, "states": now, "note": "x"},
    ):
        with pytest.raises(narratives.Refusal, match="doesn't state"):
            narratives.carry(words.text, [item], words.traces, {words.name: hand})
    hand = {words.name: {"text": both, "states": now}}
    text, new = narratives.carry(words.text, [item], words.traces, hand)
    row = list(csv.reader(io.StringIO(text)))[2]
    assert new == [words.name]
    assert (row[3], row[5]) == (repr(item["regenerated"]), both)


def test_a_text_the_caller_wrote_and_checked_is_taken_as_it_stands(words):
    item = words.item(round(words.value, 2) + 40)
    now = "She paid. The answer is higher."
    written = words.text.replace(f"It is ${words.value:,.2f}.", now)
    assert written != words.text
    with pytest.raises(narratives.Refusal, match="doesn't state"):
        narratives.carry(written, [item], words.traces, {})
    text, new = narratives.carry(written, [item], words.traces, {}, {words.name})
    row = list(csv.reader(io.StringIO(text)))[2]
    assert new == [words.name]
    assert (row[3], row[5]) == (repr(item["regenerated"]), now)
    with pytest.raises(narratives.Refusal, match="did not change"):
        narratives.carry(written, [], words.traces, {}, {words.name})


def test_a_flipped_yes_or_no_needs_a_new_text(case, outputs):
    k = outputs.flags[1]
    before = case.base.reference.values()[k]
    name, item = "|".join(k), case.named(k, regenerated=1 - before)
    rows = [narratives.FIELDS, ["us", *k, repr(before), "3", "It is $0. It is $1.", ""]]
    text = io.StringIO()
    csv.writer(text, lineterminator="\n").writerows(rows)
    traces = {name: {"trace": "a"}}
    said, opposite = ("The answer is yes.", "The answer is no.")[:: -1 if before else 1]
    for hand in (
        {},
        {name: said},
        {name: {"text": said, "states": int(before)}},
        {name: {"text": opposite, "states": int(1 - before)}},
        {name: {"text": f"{opposite} {said}", "states": int(1 - before)}},
        {name: {"text": f"So it goes. {said}", "states": int(1 - before)}},
    ):
        with pytest.raises(narratives.Refusal, match=f"doesn't state {1 - before:g}, "):
            narratives.carry(text.getvalue(), [item], traces, hand)
    hand = {name: {"text": said, "states": int(1 - before)}}
    after, _ = narratives.carry(text.getvalue(), [item], traces, hand)
    assert list(csv.reader(io.StringIO(after)))[1][3:6] == [repr(1 - before), "1", said]


YES_OR_NO = {
    "head_medicaid_eligible": [
        ("the head is eligible for Medicaid in 2026", 1),
        (
            "the head of household is eligible for Medicaid in California through the "
            "optional senior-or-disabled category",
            1,
        ),
        ("the head is not eligible for Medicaid in New York", 0),
    ],
    "spouse_medicare_eligible": [
        ("the spouse is eligible for Medicare in 2026", 1),
        ("the spouse is not eligible for Medicare in 2026", 0),
    ],
    "child12_early_head_start_eligible": [
        ("child 12 is eligible for Early Head Start in 2026", 1),
        ("child 12 is not eligible for Early Head Start", 0),
    ],
    "dependent1_wic_eligible": [
        ("dependent 1 is eligible for WIC", 1),
        ("dependent 1 is not eligible for WIC in 2026", 0),
    ],
    "free_school_meals_eligible": [
        ("this New York household gets free school meals in 2026", 1),
        ("nobody in this household is eligible for free school meals in 2026", 0),
    ],
    "reduced_price_school_meals_eligible": [
        ("this household is eligible for reduced-price school meals", 1),
        ("this Minnesota household gets no reduced-price school meals in 2026", 0),
        ("this household is not eligible for reduced-price school meals", 0),
    ],
}


@pytest.mark.parametrize("variable", YES_OR_NO)
def test_a_yes_or_no_text_is_held_to_its_opening_sentence(variable):
    states = narratives.states_value
    sentences = [("The answer is yes", 1), ("The corrected answer is no", 0)]
    sentences += [
        (f"PolicyEngine determined that {words}", side)
        for words, side in YES_OR_NO[variable]
    ]
    for words, side in sentences:
        first = "Yes" if side else "No"
        for text in (f"{words}.", f"{first}. {words}. The spouse is not eligible."):
            assert states(text, variable, float(side), side), text
            assert not states(text, variable, float(1 - side), 1 - side), text
            assert not states(text, variable, float(side), 1 - side), text
            for unsure in (None, float(side), bool(side), str(side), 2):
                assert not states(text, variable, float(side), unsure), text
        # Said of another person or program, or taken back before the sentence ends.
        for other in (*YES_OR_NO, "child1_medicaid_eligible"):
            if other != variable and "answer" not in words:
                assert narratives.opening_answer(f"{words}.", other) is None
        for text in (
            words,
            f"{words}, or so it seems.",
            f"{words} only if she applies.",
            f"{'No' if side else 'Yes'}. {words}.",
            f"It was thought otherwise. {words}.",
        ):
            assert not states(text, variable, float(side), side), text


@pytest.mark.parametrize(
    "text",
    [
        "",
        "  ",
        "The child is ineligible.",
        "The child is eligible.",
        "PolicyEngine determined that child 1 is ineligible for CHIP in 2026.",
        "PolicyEngine determined that child 1 is NOT eligible for CHIP in 2026.",
        "PolicyEngine determined that child 11 is eligible for CHIP in 2026.",
        "PolicyEngine determined that child 1 is eligible for CHIP in 2025.",
        "PolicyEngine determined that nobody but child 1 is eligible for CHIP in 2026.",
        # One way of qualifying is closed. Another may be open.
        "PolicyEngine determined that child 1 is not eligible for CHIP in New York "
        "through the unborn-child category.",
    ],
)
def test_a_yes_or_no_text_that_cannot_be_read_is_refused(text):
    for side in (0, 1):
        assert not narratives.states_value(
            text, "child1_chip_eligible", float(side), side
        )


@pytest.mark.parametrize(
    ("value", "right", "wrong"),
    [
        (100.005, "$100.01", "$100.00"),
        (1.005, "$1.01", "$1.00"),
        (99.995, "$100", "$99.99"),
        (255.2549, "$255.25", "$255.26"),
    ],
)
def test_an_amount_has_one_way_to_be_written_to_the_cent(value, right, wrong):
    for amount, holds in ((right, True), (wrong, False)):
        text = f"The answer is {amount}."
        assert narratives.states_value(text, "ssi", value, text) is holds
        assert narratives.gives(text, value) is holds
    written = right if "." in right else f"{right}.00"
    assert narratives.answer_sentence("ssi", value) == f"The answer is {written}."


def test_every_output_has_an_opening_that_can_be_read(base):
    """The sentence a refusal suggests is taken for its own value and for no other."""
    for (_, variable), value in base.reference.values().items():
        sentence = narratives.answer_sentence(variable, value)
        flag = board.is_flag(variable)
        said = int(value) if flag else sentence
        other = 1 - value if flag else value + 0.02
        assert narratives.states_value(sentence, variable, value, said), sentence
        assert not narratives.states_value(sentence, variable, other, said), sentence
        # Its own forms are there too, not just the plain one.
        assert len(narratives.openings(variable)) > (2 if flag else 1), variable
    assert narratives.answer_sentence("ssi", -1234.5) == "The answer is -$1,234.50."
    assert narratives.answer_sentence("ssi", -0.001) == "The answer is $0.00."


@pytest.mark.parametrize(
    "text, amounts",
    [
        ("It is $265.", [265.0]),
        ("It is $265.60, not $1,265 or $0.", [265.6, 1265.0, 0.0]),
        ("It is -$12.50 (-$3) or \u2212$4.", [-12.5, -3.0, -4.0]),
        ("From $300-$400.", [300.0, 400.0]),
        ("It is $265k, $1.5 million, $1,26, $265.60.1 or $-265.", []),
        ("In 2026 it is nothing.", []),
    ],
)
def test_a_dollar_amount_is_read_whole_and_with_its_sign(text, amounts):
    assert narratives.amounts_in(text) == amounts


AMOUNT_OPENINGS = {
    "state_refundable_credits": [
        "PolicyEngine calculated New Jersey refundable credits of {} for this filer in "
        "2026, all of it the New Jersey Earned Income Tax Credit",
        "PolicyEngine gave {} of state refundable credits for this Virginia head of "
        "household with two children in 2026, in policyengine-us 2.9.12, the version "
        "behind this answer",
    ],
    "ssi": [
        "PolicyEngine calculated a federal SSI benefit of {} for this household in 2026"
    ],
    "local_income_tax": ["PolicyEngine calculated {} of local income tax"],
    "snap": ["The corrected answer is {}", "PolicyEngine gave a SNAP benefit of {}"],
}


@pytest.mark.parametrize("variable", AMOUNT_OPENINGS)
def test_an_amount_is_held_to_the_opening_sentences_whole_figure(variable):
    states = narratives.states_value
    for form in AMOUNT_OPENINGS[variable]:
        words = form.format("$265")
        for said in ("$265", words):
            assert states(f"{words}. It was $300 in 2025.", variable, 265.0, said)
            # The right words before another figure than the reference.
            for figure in ("$265.60", "$265,000", "$265k", "$265 million"):
                text = form.format(figure) + "."
                begun = said[: said.index("$265") + 4]
                assert begun in text and not states(text, variable, 265.0, begun)
        for figure in ("$1,265", "-$265", "\u2212$265", "$-265", "not $265", "265"):
            text = form.format(figure) + "."
            for said in ("$265", figure, form.format(figure)):
                assert not states(text, variable, 265.0, said), text
        # The reference stands in the text, and isn't what the opening answers.
        text = f"{form.format('$300')}. The published answer was $265."
        assert not states(text, variable, 265.0, "The published answer was $265")
        assert not states(f"It was $300. {words}.", variable, 265.0, words)
        for tail in (", which is wrong", " a month", " more than she got"):
            assert not states(f"{words}{tail}.", variable, 265.0, "$265"), tail


def test_an_amounts_opening_names_its_own_output():
    """A right figure said of another output is no answer."""
    for text, own in (
        ("PolicyEngine calculated $265 of local income tax.", "local_income_tax"),
        ("PolicyEngine gave a TANF benefit of $265 in 2026.", "tanf"),
        (
            "PolicyEngine calculated New Jersey refundable credits of $265.",
            "state_refundable_credits",
        ),
        (
            "PolicyEngine calculated federal refundable credits of $265.",
            "federal_refundable_credits",
        ),
    ):
        for variable in narratives.AMOUNT_NAMES:
            fits = narratives.states_value(text, variable, 265.0, "$265")
            assert fits is (variable == own), (text, variable)
    federal = "PolicyEngine calculated Federal refundable credits of $265."
    assert narratives.opening_answer(federal, "state_refundable_credits") is None


def test_an_amount_is_read_from_the_words_said_to_answer():
    text = "The answer is $265.60. The 2025 credit was $265.61."
    now, then = "The answer is $265.60", "The 2025 credit was $265.61"
    states = narratives.states_value
    assert states(text, "payroll_tax", 265.6, now)
    assert states(text, "payroll_tax", 265.604, now)
    assert not states(text, "payroll_tax", 265.606, now)
    assert not states(text, "payroll_tax", 265.606, then)
    for unsure in (None, 1, "", "credit", "The answer", "was $265.61", text, "5.60"):
        assert not states(text, "payroll_tax", 265.6, unsure)
    twice = "The answer is $5.00. Again: The answer is $5.00."
    assert not states(twice, "payroll_tax", 5.0, "The answer is $5.00.")
    assert not states("In 2026 it is nothing.", "payroll_tax", 0.0, "nothing")


@pytest.mark.parametrize("rehearsal", [True, False])
def test_only_a_rehearsal_takes_a_text_marked_as_made_up(monkeypatch, rehearsal):
    facts = dataclasses.replace(narratives.builder.FACTS, rehearsal=rehearsal)
    monkeypatch.setattr(narratives.builder, "FACTS", facts)
    narratives.openings.cache_clear()
    try:
        marked = "STAND-IN: the corrected answer is $265.00."
        assert narratives.opens_with(marked, "snap", 265.0) is rehearsal
        assert narratives.opens_with("The answer is $265.00.", "snap", 265.0)
    finally:
        narratives.openings.cache_clear()


def test_words_kept_through_a_cent_give_the_new_value_and_not_the_old():
    still = narratives.still_states
    assert still("It is $1,916.61.", 1916.606, 1916.614)
    assert not still("It is $1,916.62.", 1916.61, 1916.62)
    assert not still("It was $265.60. It is $265.61.", 265.606, 265.6)


def test_the_moved_values_are_the_ones_the_build_holds(words, tmp_path, monkeypatch):
    """The last revision says what moved, and the build's own file has to agree."""
    engine = narratives.builder.FACTS.engine
    item = words.item(words.value + 0.004)
    monkeypatch.setattr(
        narratives.builder,
        "last_upgrade",
        lambda meta: {"engine_version": engine, "changed": [item]},
    )
    (tmp_path / "reference_outputs.csv.meta.json").write_text("{}")
    built = tmp_path / "reference_outputs.csv"
    row = f"{item['scenario_id']},{item['variable']}"
    built.write_text(f"scenario_id,variable,value\n{row},{words.value + 0.004!r}\n")
    assert narratives.changed_outputs(tmp_path) == [item]
    for text in (f"{row},{words.value!r}\n", ""):
        built.write_text(f"scenario_id,variable,value\n{text}")
        with pytest.raises(narratives.Refusal, match="the build's values differ"):
            narratives.changed_outputs(tmp_path)


def test_words_for_an_answer_that_did_not_move_are_refused(words):
    with pytest.raises(narratives.Refusal, match="did not change"):
        narratives.carry(words.text, [], {}, {words.name: "x"})


def test_only_the_base_explanations_are_carried(tmp_path):
    path = tmp_path / "explanations.csv"
    path.write_text("not the base's")
    with pytest.raises(narratives.Refusal, match="isn't the base release's"):
        narratives.main(
            ["--references", ".", "--explanations", str(path), "--out", "x"]
        )


@pytest.fixture
def command(outputs, tmp_path, monkeypatch):
    """The command on a made-up build that flips one yes/no answer. The made-up spec
    has a new text for it and for an amount that doesn't move. Nothing is given by
    hand unless a test does."""
    path = f"annotations/{builder.RUN_NAME}/us_case_reference_explanations.csv"
    raw = builder.git_blob(builder.BASE_COMMIT, path)
    _, body = narratives.parse_rows(raw.decode())
    published = {(row[1], row[2]): row for row, _ in body}
    flag, amount = outputs.flags[1], outputs.amounts[5]
    now, same = 1 - float(published[flag][3]), float(published[amount][3])

    def item(k, value, **more):
        said = narratives.answer_sentence(k[1], value)
        return {
            **dict(zip(("scenario_id", "variable"), k)),
            "old_sha256": builder.sha256_bytes(published[k][5].encode()),
            "new": f"{said} MOCK text.",
            "states": int(value) if board.is_flag(k[1]) else said,
            "reason": "MOCK",
            **more,
        }

    changed = [{**item(flag, now), "previous": 1 - now, "regenerated": now}]
    revision = {"kind": "engine_upgrade", "engine_version": REAL.engine}
    for name, held in (
        ("reference_outputs.csv.meta.json", [{**revision, "changed": changed}]),
        ("reference_traces.json", None),
    ):
        whole = {"revisions": held} if held else {"|".join(flag): {"trace": "a\nb"}}
        (tmp_path / name).write_text(json.dumps(whole))
    row = ",".join((*flag, repr(now)))
    (tmp_path / "reference_outputs.csv").write_text(
        f"scenario_id,variable,value\n{row}\n"
    )
    (tmp_path / "base.csv").write_bytes(raw)
    monkeypatch.setattr(narratives, "SPEC", tmp_path / "spec.json")

    def run(wording, hand=None, rehearsal=False):
        facts = dataclasses.replace(narratives.builder.FACTS, rehearsal=rehearsal)
        monkeypatch.setattr(narratives.builder, "FACTS", facts)
        narratives.openings.cache_clear()
        (tmp_path / "spec.json").write_text(json.dumps({"wording": wording}))
        (tmp_path / "hand.json").write_text(json.dumps(hand or {}))
        given = ["--hand-corrected", str(tmp_path / "hand.json")] if hand else []
        paths = {"--references": "", "--explanations": "base.csv", "--out": "out.csv"}
        args = [x for k, v in paths.items() for x in (k, str(tmp_path / v))]
        narratives.main([*args, *given])
        text = (tmp_path / "out.csv").read_text()
        _, rows = narratives.parse_rows(text)
        return {
            (row[1], row[2]): row for row, _ in rows if row != published[row[1], row[2]]
        }

    yield Namespace(run=run, item=item, flag=flag, amount=amount, now=now, same=same)
    narratives.openings.cache_clear()


def test_the_command_takes_the_spec_s_texts(command):
    """As the release's driver does, with no entry in --hand-corrected."""
    flip = command.item(command.flag, command.now)
    kept = command.item(command.amount, command.same)
    rows = command.run([flip, kept])
    assert set(rows) == {command.flag, command.amount}
    assert rows[command.flag][3:6] == [repr(command.now), "2", flip["new"]]
    assert rows[command.amount][5] == kept["new"]
    # The same text by hand is no second one.
    name = "|".join(command.flag)
    words = {name: {"text": flip["new"], "states": flip["states"]}}
    assert command.run([flip, kept], words) == rows
    words[name]["text"] += " Another."
    with pytest.raises(narratives.Refusal, match="hand-corrected gives another text"):
        command.run([flip, kept], words)
    # A text still to be written stops a release. A rehearsal goes on without it.
    for unwritten in ("[LEAD: the text]", "STAND-IN", "", None):
        with pytest.raises(SystemExit, match="spec.json's wording"):
            command.run([flip, {**kept, "new": unwritten}])
    waiting = {**kept, "new": "[LEAD: the text]"}
    assert set(command.run([flip, waiting], rehearsal=True)) == {command.flag}


@pytest.mark.parametrize(
    "fault, message",
    [
        (lambda c: c.item(c.flag, 1 - c.now), "doesn't state"),
        (lambda c: c.item(c.flag, c.now, states=int(1 - c.now)), "doesn't state"),
        (lambda c: c.item(c.flag, c.now, old_sha256="0" * 64), "doesn't hold"),
        (lambda c: c.item(c.flag, c.now, scenario_id="x"), "has no explanation"),
        (lambda c: c.item(c.amount, c.same), "listed twice"),
    ],
)
def test_a_wrong_text_in_the_spec_is_refused(command, fault, message):
    kept = command.item(command.amount, command.same)
    with pytest.raises(narratives.Refusal, match=message):
        command.run([fault(command), kept])


def test_a_fixed_defect_that_comes_back_is_refused(base):
    records = defects.defect_records(base)
    assert records and {r["reason_code"] for r in records} == {ENGINE_DEFECT}
    names = defects.RULES["r02_ira_219g"][0]
    good = dict.fromkeys(names, 1.0)
    good |= {"adjusted_gross_income": 200_000.0, "traditional_ira_deduction": 0.0}
    figures = {
        (r["scenario_id"], r["root_cause"]): good
        for r in records
        if r["root_cause"] in defects.RULES
    }
    items, problems = defects.check_items(
        records, base.previous, base.previous, figures, REAL.engine, []
    )
    assert problems == [] and len(items) == len(records)
    assert not any(i["ruled_move"] for i in items)
    # Fixed only where the household's own figures say so.
    assert {i["root_cause"] in defects.RULES: i["defect_present"] for i in items} == {
        True: False,
        False: None,
    }
    k = board.key_of(records[0])
    moved = {**base.previous, k: base.previous[k] + 1}
    _, problems = defects.check_items(
        records, base.previous, moved, figures, REAL.engine, []
    )
    assert len(problems) == 1 and k[0] in problems[0]
    bad = {name: {**good, "traditional_ira_deduction": 7_500.0} for name in figures}
    items, problems = defects.check_items(
        records, base.previous, base.previous, bad, REAL.engine, []
    )
    assert (
        len(problems) == len(figures) == sum(bool(i["defect_present"]) for i in items)
    )
    assert figures


@pytest.mark.parametrize("source", ["engine", "law"])
def test_a_ruling_that_names_the_engines_new_value_accepts_the_move(case, source):
    """An earlier engine-defect drop goes back in the score at a corrected or a kept
    value, and the engine's own value for it has moved."""
    base, records = case.base, defects.defect_records(case.base)
    k = next(board.key_of(r) for r in records if not board.is_flag(r["variable"]))
    moves = base.previous[k] + 40
    if source == "engine":
        case.correct(k, moves)
    else:
        case.keep(k, gives=moves)

    def check(value, figures):
        return defects.check_items(
            records,
            base.previous,
            {**base.previous, k: value},
            figures,
            REAL.engine,
            case.rulings["corrected"],
        )

    items, problems = check(moves, {})
    assert problems == [] and len(items) == len(records)
    (item,) = [i for i in items if i["ruled_move"]]
    assert board.key_of(item) == k and item["engine_value"] == moves
    (ruling,) = case.rulings["corrected"]
    assert item["ruled_move"] == {
        "decision": "d9005",
        "source": source,
        "engine_value": moves,
        "reference": ruling["new"],
    }
    # Only the value the ruling names, and never a defect the figures show.
    _, problems = check(moves + 1, {})
    assert len(problems) == 1 and "no correction in rulings.json" in problems[0]
    rules = {board.key_of(r): r["root_cause"] for r in records}
    cause = "r02_ira_219g"
    names = dict.fromkeys(defects.RULES[cause][0], 1.0)
    broken = next(scenario for (scenario, _), found in rules.items() if found == cause)
    _, problems = check(moves, {(broken, cause): names})
    assert problems and all("the figures don't show" in p for p in problems)


def test_the_defect_evidence_holds_what_the_paper_reads(base, monkeypatch, tmp_path):
    """The paper counts an item only from a file that names its script and its
    conventions by path and sha256."""
    build, out = tmp_path / "build", tmp_path / "defects.json"
    build.mkdir()
    rows = [f"{s},{v},{x!r}\n" for (s, v), x in base.previous.items()]
    grid = "scenario_id,variable,recomputed\n" + "".join(rows)
    (build / "computed.csv").write_text(grid)
    (build / "reference_outputs.csv.meta.json").write_text("{}")
    digest = board.sha256_bytes((AUDIT / "rulings.json").read_bytes())
    upgrade = {
        "engine_version": REAL.engine,
        "provenance": {"decisions_sha256": digest},
    }
    monkeypatch.setattr(defects.builder, "last_upgrade", lambda _: upgrade)
    monkeypatch.setattr(defects.builder, "load_base", lambda: base)
    installed = defects.importlib.metadata
    monkeypatch.setattr(installed, "version", lambda _: REAL.engine_version)
    monkeypatch.setattr(defects, "compute_figures", lambda base, records: {})
    defects.main(["--build", str(build), "--out", str(out)])
    held = json.loads(out.read_text())
    assert held["kind"] == "defect_still_fixed_evidence"
    assert held["engine"] == REAL.engine
    for name in ("generator", "conventions"):
        found = board.sha256_bytes((ROOT / held[name]).read_bytes())
        assert held[f"{name}_sha256"] == found
    # The rulings that accept a move have to be the ones the build was made on.
    upgrade["provenance"]["decisions_sha256"] = "0" * 64
    with pytest.raises(defects.builder.Refusal, match="rulings.json isn't the one"):
        defects.main(["--build", str(build), "--out", str(tmp_path / "again.json")])


# --- The committed files -----------------------------------------------------


def test_the_committed_rulings_evidence_and_words_agree(base):
    """The files in the audit folder, on the real base key: every approval has its
    evidence, value and words, and answers release.json's list."""
    inputs = board.read_inputs(AUDIT)
    records = board.approved_records(
        inputs,
        base.reference.values(),
        {board.key_of(r) for r in base.exclusions["exclusions"]},
        REAL,
    )
    assert len(records) == len(inputs.rulings["approved"])
    last = builder.last_upgrade(base.meta)["date"]
    assert board.date_problems(inputs.rulings, last, REAL.snapshot_date) == []
    changes = board.change_problems(
        inputs,
        base.reference.values(),
        base.exclusions["exclusions"],
        engine_the_rulings_describe(base, inputs),
        REAL.snapshot_date,
    )
    assert changes == []
    if REAL.rehearsal:
        assert {r["reason_code"] for r in records} == set(CODES)
        assert "STAND-IN" in inputs.rulings["note"]


def engine_the_rulings_describe(base, inputs):
    """What the engine has to give for the committed corrections and readings to hold:
    the last engine's values, but where a ruling, a first row or the approved sweep says
    otherwise."""
    excluded = {board.key_of(r) for r in base.exclusions["exclusions"]}
    computed = {
        k: base.previous[k] if k in excluded else value
        for k, value in base.reference.values().items()
    }
    computed |= board.accepted_outputs(inputs.accepted)
    computed |= {
        board.key_of(item): item.get("engine_value", item["new"])
        for item in inputs.rulings["corrected"]
    }
    # A rehearsal's rulings may name no sweep.
    near = inputs.rulings.get("first_sweep", {}).get("within_a_cent", [])
    return computed | {board.key_of(item): item["value"] for item in near}


@pytest.mark.skipif(not REAL.rehearsal, reason="the stand-ins are gone")
def test_the_stand_ins_rehearse_every_kind_of_output(base, tmp_path, monkeypatch):
    """Built whole, they hold each kind of output a release can, and every check of a
    build passes. Only the private list and the engine are left out."""
    inputs = board.read_inputs(AUDIT)
    rulings, several = inputs.rulings, set(board.accepted_outputs(inputs.accepted))
    before = {board.key_of(r) for r in base.exclusions["exclusions"]}
    returned = {board.key_of(i): i["because"] for i in rulings["returned"]}
    corrected = {board.key_of(i): i["source"] for i in rulings["corrected"]}
    assert set(returned.values()) == {"readings", "corrected", "settled"}
    assert set(corrected.values()) == {"engine", "law"}
    assert several & before and several - before
    assert set(corrected) & before and set(corrected) - before
    held = {board.key_of(i) for i in rulings["corrected"] if board.keeps_value(i)}
    # One earlier drop goes back at its published value against the engine's.
    assert held & before and held < set(corrected)
    assert before - set(returned) and rulings["approved"] and rulings["rule"]
    assert {k for k in returned if k in NO_VERDICT_KEYS}
    assert any(board.is_flag(k[1]) for k in several)

    computed = engine_the_rulings_describe(base, inputs)
    monkeypatch.setattr(board, "list_problems", lambda *_: [])
    case = Namespace(
        base=base,
        inputs=inputs,
        facts=REAL,
        computed=computed,
        spare=sorted(corrected)[0],
        actions=lambda: board.final_actions(
            inputs, b"", REAL, DAY, **builder.key_context(base), computed=computed
        ),
    )
    built = write_build(case, tmp_path, monkeypatch)
    records = built.out.exclusions["exclusions"]
    left = {board.key_of(r) for r in records}
    approved = {board.key_of(i) for i in rulings["approved"]}
    assert left == (before - set(returned)) | approved
    board.release_drops(records, base.exclusions["exclusions"], REAL, inputs)
    tree = chain_tree(built)
    for check in CHAIN_CHECKS:
        check(tree)
    timing.build_problems(built.build, REAL.engine_version, built.build)

    (path,) = (ROOT / "annotations").glob("us_*/us_case_reference_explanations.csv")
    hand = json.loads((AUDIT / "hand_corrected_narratives.json").read_text())
    changed = narratives.changed_outputs(built.build)
    traces = {"|".join(board.key_of(item)): {"trace": "a"} for item in changed}
    _, new = narratives.carry(path.read_bytes().decode(), changed, traces, hand)
    assert set(new) == {"|".join(k) for k in set(corrected) - held}


def test_no_script_types_a_fact_of_the_release():
    """The tag, the day, the engine and the folder come from release.json."""
    facts = (
        REAL.release_tag,
        REAL.base_tag,
        REAL.audit_dir,
        REAL.snapshot_date,
        REAL.engine_version,
        REAL.core_version,
        REAL.base_commit,
        REAL.list_sha256,
        REAL.rulings_sha256,
    )
    for path in [*SCRIPTS.glob("*.py"), Path(__file__)]:
        text = path.read_text()
        assert [fact for fact in facts if fact in text] == [], path.name
        assert not re.search(r"\b2\.\d{2,}\.\d+\b|dashboard-data-\d", text), path.name
