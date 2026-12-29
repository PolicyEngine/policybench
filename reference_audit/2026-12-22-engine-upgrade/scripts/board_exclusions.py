"""Turn the approved list of dropped answers into exclusion records, and check
that a build drops exactly those.

The files this folder holds, each with one job:

  rulings.json      The ruling record: the sha256 of the list the rulings answer,
                    each ruling (who, when, what for and what it covers), what
                    happens to each output the release looks at (outputs), every
                    approved drop with its reason code, ruling and evidence hash,
                    every listed answer a ruling keeps in the score, the sha256 of the
                    published wording (public_text_sha256) and of the accepted
                    answers (reference_readings_sha256), and what keeps out each
                    drop whose engine value moved (rechecked). It also names each
                    earlier drop that goes back in the score (returned), each
                    reference that changes (corrected), the sweep whose values were
                    approved (first_sweep), and the exclusion record's new rule
                    (rule).
  drops.json        The evidence for each drop: the other reading, the value it
                    gives, and the engine or the law that value comes from.
  readings.json     For each drop whose value comes from the engine: the household
                    and the inputs or the parameter its other reading changes.
  evidence/alternative_values.json  What the engine gives for each of those
                    readings. alternative_values.py writes it on the engine.
  public_text.json  The published wording, keyed "mechanism|reading". An entry
                    under records, keyed "scenario_id|variable", replaces or adds
                    a field for one output.
  reference_readings.json  The answers the release accepts where a household's facts
                    support more than one, in policybench/reference_readings.py's
                    format. The build copies it. It lists at least one household.
  final_actions.json  What the builder applies. This script writes it.

A ruling approves evidence, not only an output: evidence_sha256 is the hash of
that drop's drops.json entry, so evidence that changes after the ruling needs a
new one. public_text_sha256 does the same for the published wording, and
reference_readings_sha256 for the accepted answers. rulings.json itself is the one
release.json names (rulings_sha256), and approval_problems() holds it to that.
release_drops() compares the records a build wrote with rulings.json and refuses a
missing, extra, repeated, stale or substituted one, and one that left the record without
a ruling. The builder calls it on its own output, and the release's later steps call it
on the installed record.

  "outputs": [{"scenario_id", "variable", "was", "now", "decision"}]

outputs has one line for each earlier drop, each answer on the list, each one with
several accepted answers and each corrected one, and no other. was is what the base
release or the list made of the answer: "scored", "excluded" (an earlier drop), "listed
drop" or "listed keep". now is what this release makes of it: "several" (accepted
answers), "one" (the published value), "corrected" or "dropped". A line with several
answers also gives their number and sha256 (accepted), and one whose reference changes
gives the new one (value). decision is the ruling behind it. Only an answer the list
keeps without a ruling, and that stays as it was, has null there.

A ruling covers what it names and nothing else:

  "covers": [{"outputs": [[scenario_id, variable], ...], "actions": [...]}]

The actions are values of now. A part that covers "several" also says which answers
(accepted), and one that covers "corrected" which value (values): one for each of its
outputs in turn, or the words "as the readings record" and "as corrected", which leave
the amounts to those records. scope_problems() holds each line to its ruling and each
ruling to the lines: the ruling a line names covers it for what happens to it, no later
ruling on that output says otherwise, and no output a ruling covers is missing.

  "returned":  [{"scenario_id", "variable", "decision", "because"}]
  "corrected": [{"scenario_id", "variable", "decision", "old", "new", "source",
                 "cause", "basis", "authorities", "with_cents", "on_whole_dollars",
                 "engine_with_cents", "engine_on_whole_dollars"}]

An earlier drop comes back because the readings record lists it ("readings"), its
reference is corrected ("corrected"), or its text settles it at the reference it has
("settled"). A correction gives the old reference in full and the new one, and its
source. Nobody chooses the source. It follows from the amounts, by reference_source() in
policybench/reference_record.py, and one that says otherwise is refused:

  "engine"         the engine's own run gives the new value.
  "whole dollars"  that run gives another amount only because it uses the household's
                   amounts with their cents, and the question shows whole dollars. The
                   engine gives the new value from the same whole dollars.
  "law"            the engine gives another answer for another reason.

with_cents and on_whole_dollars are what the calculation behind the accepted answers
gives from the amounts with their cents and from the whole dollars. engine_with_cents
and engine_on_whole_dollars are what the engine that made it gives by itself from each.
That engine can be an earlier one than the references'
(policybench/accepted_engines.py). Where it's the same, engine_with_cents is the
engine's own value in this sweep. A correction that isn't the engine's also gives that
value (engine_value).
Every whole-dollar one has the same cause, and no other one has it. The build's sidecar
has no field for the source, so it tells the two apart by that cause. The builder knows
two sources, and its first sweep holds it to the bytes it had then. So
final_actions.json names a whole-dollar one "law", which makes the builder write the
engine's value too, and says "whole dollars" beside it (comes_from).

Where the published reference is right and the engine now gives another answer, a
correction keeps it: its new value is its old one. The same holds where the engine gives
the approved reference in other last digits, which it otherwise would publish. Every
other correction changes the answer, by less than a cent where the approved amount isn't
the engine's own to the last digit. No other scored reference moves by more than a cent.
An output is dropped, or it is scored and may have several answers, never both. Whether
an engine or the law gives an amount is another question, and there the two have to be
the same to the cent (policybench/cents.py).

  "first_sweep": {"sha256", "within_a_cent": [{"scenario_id", "variable", "value"}]}

A scored answer that no ruling corrects takes the engine's value, so the rulings approve
the values of one sweep. sha256 is that sweep's computed.csv, and final refuses another
file. verification/sweep_timing.json records the release's first sweep, and where it
names another file, the rulings can't be read, so neither final nor a build starts.
within_a_cent has the approved value of each such answer the sweep moved, by a cent or
less. Any other keeps the base key's value to the last digit. final and the builder
hold the engine's values to these before a reference is written, and verify the build's
computed.csv to sha256. A rehearsal's rulings.json may lack first_sweep.

The list is a finished one: every line says drop or keep. A line a person ruled on
carries the ruling's id and time (its max block), and every other line that says drop
falls under the ruling in the list's agreed block. What the release makes of a line can
differ from what the list says, by a ruling no older than the list's own. Where it is
the same, the line can name the list's ruling. rulings.json has every ruling of the
list's, at its time there. Each covers all the lines the list gives it for, whether they
still stand or not, for what the list says of them, and nothing else. A
drop's engine value has to be the one in alternative_values.json, and that file has to
come from this release's engine, core, script, readings and base key.

A record keeps the value the answer was scored on, and its engine_version is the engine
that gave that value: the last upgrade's, for a drop to which this release's engine
gives another amount. The sidecar's excluded_outputs_rechecked holds the new value, and
alternative_source says whether the record's other value came from an engine or from
the law.

A drop to which this release's engine gives another amount than the last one did, if
only by a cent, needs a rechecked entry. It gives the new value and one ground that
keeps the answer out, word for word as the record or public_text.json has it. This
script writes the published reason from that ground, and nobody types one:

  "missing_fact"    what the prompt leaves out: the record's unlisted_input. For a
                    defect drop it is the unlisted_input beside its words in
                    public_text.json, or, in an earlier release's record, what its note
                    marks "(unlisted input)".
  "defect_remains"  the record's defect, which this engine still has.
  "later_figure"    the record's published, the figure that came after the freeze.

The engine's value decides which ground a defect drop may give. Where the engine gives
the record's other value, the defect is gone, and only a missing fact keeps the answer
out. Where it gives neither of the record's two values, the defect remains, or the
record's other value is wrong and has to be ruled on again. No entry gives both.

  board_exclusions.py hashes
      Prints each drops.json entry's hash, for the person writing rulings.json.
  board_exclusions.py draft [--engine X.Y.Z] --date YYYY-MM-DD
      Writes draft_actions.json for the first sweep. It decides nothing.
  board_exclusions.py final --draft <computed.csv> --list <LIST.json> --date ...
      Writes final_actions.json from the first sweep's values, the approved ones.
  board_exclusions.py verify --build <dir> [--list <LIST.json>]
      Checks a finished build's exclusion record.

--into <dir> writes the actions somewhere other than this folder.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import functools
import hashlib
import importlib.util
import io
import itertools
import json
import math
import re
import sys
import zoneinfo
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent
ROOT = AUDIT.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from policybench.cents import same_to_the_cent  # noqa: E402
from policybench.reference_exclusions import (  # noqa: E402
    ENGINE_DEFECT,
    LATER_LAW,
    REASON_CODES,
    UNLISTED_INPUT,
)
from policybench.reference_readings import (  # noqa: E402
    FILENAME as ACCEPTED_NAME,
)
from policybench.reference_readings import (  # noqa: E402
    ReferenceReadingError,
    check_readings,
    rows_in_other_digits,
)
from policybench.reference_record import (  # noqa: E402
    ANOTHER_REASON,
    FROM_ENGINE,  # noqa: F401 (make_dispositions.py reads it from here)
    FROM_WHOLE_DOLLARS,
    SOURCES,
    WHOLE_DOLLARS_CAUSE,
    reference_source,
)
from policybench.release_facts import (  # noqa: E402
    PLACEHOLDER,
    STAND_IN_MARK,
    UNSET_SHA256,
    ReleaseFacts,
    load_release_facts,
    refuse_marks,
)
from policybench.strict_records import same  # noqa: E402

FACTS_PATH = ROOT / "docs/claude56/release.json"
CENT = 0.01
# Room for the binary form of a cent.
SLACK = 1e-9
STAND_IN = STAND_IN_MARK
RULING_ID = re.compile(r"d[1-9]\d*")
STAND_IN_ID = re.compile(rf"{STAND_IN}-[1-9]\d*")
VALUES_SCRIPT = HERE / "alternative_values.py"
VALUES_NAME = "evidence/alternative_values.json"
# sweep_timing.py's record of the release's first sweep.
TIMING_NAME = "verification/sweep_timing.json"

RULINGS_KEYS = {
    "schema_version",
    "rehearsal",
    "note",
    "list_sha256",
    "public_text_sha256",
    "reference_readings_sha256",
    # The clock the list's ruling times are on, for a time that gives no offset.
    "list_time_zone",
    "rulings",
    "outputs",
    "approved",
    "kept",
    "rechecked",
    "returned",
    "corrected",
    "first_sweep",
    "rule",
}
# What the base release or the list made of an output, and what this release does.
WAS = ("scored", "excluded", "listed drop", "listed keep")
NOW = ("several", "one", "corrected", "dropped")
# What a line of the list says, as was gives it, and as now does if that stands.
LISTED = {"drop": ("listed drop", "dropped"), "keep": ("listed keep", "one")}
OUTPUT_KEYS = {"scenario_id", "variable", "was", "now", "decision"}
# The actions that come with amounts: where a ruling names them, and the words by which
# it leaves them to the record that holds them.
AMOUNTS = {
    "several": ("accepted", "as the readings record"),
    "corrected": ("values", "as corrected"),
}
APPROVED_KEYS = {
    "scenario_id",
    "variable",
    "reason_code",
    "decision",
    "evidence_sha256",
}
# An entry also gives one of GROUNDS.
RECHECKED_KEYS = {"scenario_id", "variable", "value"}
RETURNED_KEYS = {"scenario_id", "variable", "decision", "because"}
# The amounts that a correction's source follows from, with the engine's own value.
SORTED_BY = (
    "with_cents",
    "on_whole_dollars",
    "engine_with_cents",
    "engine_on_whole_dollars",
)
CORRECTED_KEYS = {
    "scenario_id",
    "variable",
    "decision",
    "old",
    "new",
    "source",
    "cause",
    "basis",
    "authorities",
    *SORTED_BY,
}
# The builder's own cause for a move of a cent or less, which no correction takes.
WITHIN_A_CENT = "engine_upgrade_within_1"
EVIDENCE_KEYS = {
    "scenario_id",
    "variable",
    "reason_code",
    "mechanism",
    "reading",
    "reference_value",
    "alternative_value",
    "value_from",
    "source",
}
# Fields a drop's evidence adds: the engine behind a computed value, the law
# behind a value read from the law, and what each reason code must cite.
EVIDENCE_OPTIONAL = {"engine", "law", "upstream"}
EVIDENCE_FOR = {
    UNLISTED_INPUT: (),
    ENGINE_DEFECT: ("law", "upstream"),
    LATER_LAW: ("law",),
}
# The published wording each reason code needs. The first says what is missing or
# wrong in plain words.
TEXT_FOR = {
    UNLISTED_INPUT: ("unlisted_input", "alternative_reading"),
    ENGINE_DEFECT: ("defect", "alternative_reading"),
    LATER_LAW: ("published", "alternative_reading"),
}

# What a person says yes to before several answers count: what the release does with
# each answer, the page that explains it, and every amount and combination. A page sent
# after another one also came with differences.csv.
YES_FILES = {"approval.json", "page.md", "amounts.csv", "combinations.csv.gz"}

Key = tuple[str, str]


class Unauthorized(SystemExit):
    """A drop the rulings do not cover exactly as built."""


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def dump(data) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def evidence_hash(entry: dict) -> str:
    """One drop's evidence, hashed whatever its field order or indentation."""
    canonical = json.dumps(
        entry,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )
    return sha256_bytes(canonical.encode())


def parse(raw: bytes, name: str):
    """JSON in which no object names a field twice."""

    def once(pairs):
        names = [k for k, _ in pairs]
        if len(names) != len(set(names)):
            twice = sorted({k for k in names if names.count(k) > 1})
            raise Unauthorized(f"{name} gives {twice} twice")
        return dict(pairs)

    try:
        return json.loads(raw, object_pairs_hook=once)
    except json.JSONDecodeError as error:
        raise Unauthorized(f"{name} is not JSON ({error})") from None


def key_of(item: dict) -> Key:
    return str(item["scenario_id"]), str(item["variable"])


def is_flag(variable: str) -> bool:
    return variable.endswith("_eligible")


def is_text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def is_number(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def moved(variable: str, before: float, after: float) -> bool:
    """A move of more than one cent, or any change of a yes/no answer."""
    if is_flag(variable):
        return before != after
    return abs(after - before) > CENT + SLACK


def listed(items: list, name: str, problems: list[str]) -> dict[Key, dict]:
    """The items by output; a repeated output is a problem."""
    found: dict[Key, dict] = {}
    for item in items:
        k = key_of(item)
        if k in found:
            problems.append(f"{name} lists {k} more than once")
        found[k] = item
    return found


@dataclass(frozen=True)
class Inputs:
    rulings: dict
    drops: dict
    text: dict
    readings: dict
    # What the engine gives for each reading.
    values: dict
    # The households with several accepted answers, and the file's own bytes.
    accepted: dict
    accepted_raw: bytes
    # Each file's sha256, by file name.
    sha256: dict[str, str]

    def named(self) -> dict[str, dict]:
        docs = (
            self.rulings,
            self.drops,
            self.text,
            self.readings,
            self.values,
            self.accepted,
        )
        return dict(zip(INPUT_FILES, docs, strict=True))


INPUT_FILES = (
    "rulings.json",
    "drops.json",
    "public_text.json",
    "readings.json",
    VALUES_NAME,
    ACCEPTED_NAME,
)


def input_bytes(name: str, audit: Path = AUDIT) -> bytes:
    path = Path(audit) / name
    if not path.is_file():
        raise Unauthorized(f"{path} is missing; the README gives the order of steps")
    return path.read_bytes()


def read_input(name: str, audit: Path = AUDIT) -> tuple[dict, str]:
    """One of the folder's input files and its sha256."""
    raw = input_bytes(name, audit)
    return parse(raw, name), sha256_bytes(raw)


def read_inputs(audit: Path = AUDIT) -> Inputs:
    """The folder's input files. The builder reads them before it computes, so rulings
    made from another first sweep than the recorded one stop here."""
    held = {name: input_bytes(name, audit) for name in INPUT_FILES}
    inputs = Inputs(
        *(parse(raw, name) for name, raw in held.items()),
        held[ACCEPTED_NAME],
        {name: sha256_bytes(raw) for name, raw in held.items()},
    )
    recorded_sweep(inputs.rulings, audit)
    return inputs


def accepted_outputs(accepted: dict) -> dict[Key, float]:
    """Every output the readings record lists, with its first row's value, once the
    record is in form. The package's own reader decides what that is, so a record
    that lists no household stops here as it would there."""
    households = accepted.get("households") if isinstance(accepted, dict) else None
    try:
        check_readings(households, ACCEPTED_NAME)
    except ReferenceReadingError as error:
        raise Unauthorized(str(error)) from None
    return {
        (household["scenario_id"], variable): value
        for household in households
        for variable, value in zip(
            household["outputs"], household["rows"][0]["values"], strict=True
        )
    }


def accepted_sets(accepted: dict) -> dict[Key, dict]:
    """How many different answers the readings record accepts for each output, and the
    sha256 of them: from the smallest up, as the record's JSON has them, no spaces."""
    sets = {}
    for household in accepted["households"]:
        for spot, variable in enumerate(household["outputs"]):
            values = sorted({row["values"][spot] for row in household["rows"]})
            text = json.dumps(values, allow_nan=False, separators=(",", ":"))
            sets[household["scenario_id"], variable] = {
                "count": len(values),
                "sha256": sha256_bytes(text.encode()),
            }
    return sets


# --- What is approved --------------------------------------------------------


def ruling_problems(inputs: Inputs, facts: ReleaseFacts) -> list[str]:
    """What is wrong with the ruling record or the evidence it names. Stand-in or
    placeholder text anywhere in the inputs stops a release here."""
    rulings, problems = inputs.rulings, []
    lacking = RULINGS_KEYS - set(rulings)
    if facts.rehearsal:
        lacking -= {"first_sweep"}
    if lacking or not set(rulings) <= RULINGS_KEYS:
        return [f"rulings.json must hold exactly {sorted(RULINGS_KEYS)}"]
    several = accepted_outputs(inputs.accepted)
    for name, doc in inputs.named().items():
        refuse_marks(doc, name, facts)
        # The readings record has the package's format, which has no such field.
        if name == ACCEPTED_NAME and "rehearsal" not in doc:
            continue
        if not isinstance(doc.get("rehearsal"), bool):
            problems.append(f"{name} must say whether it is a rehearsal's")
        elif doc["rehearsal"] and not facts.rehearsal:
            problems.append(f"{name} is a rehearsal's; the release needs its own")
    if rulings["list_sha256"] != facts.list_sha256:
        problems.append(
            f"stale rulings: they answer list {rulings['list_sha256']}, and "
            f"release.json names {facts.list_sha256}"
        )
    if rulings["public_text_sha256"] != inputs.sha256["public_text.json"]:
        problems.append(
            f"stale rulings: they approve public_text.json "
            f"{rulings['public_text_sha256']}, and it is now "
            f"{inputs.sha256['public_text.json']}"
        )
    if rulings["reference_readings_sha256"] != inputs.sha256[ACCEPTED_NAME]:
        problems.append(
            f"stale rulings: they approve {ACCEPTED_NAME} "
            f"{rulings['reference_readings_sha256']}, and it is now "
            f"{inputs.sha256[ACCEPTED_NAME]}"
        )
    for name, ruling in rulings["rulings"].items():
        form = RULING_ID.fullmatch(name) or (
            facts.rehearsal and STAND_IN_ID.fullmatch(name)
        )
        if not form:
            problems.append(f"{name!r} is not a ruling id")
        if not all(is_text(ruling.get(f)) for f in ("by", "date", "scope")):
            problems.append(f"ruling {name} needs by, date and scope")
            continue
        try:
            datetime.date.fromisoformat(ruling["date"])
        except ValueError:
            problems.append(f"ruling {name} has no real date: {ruling['date']!r}")
            continue
        if "ruled_at" in ruling and (
            ruling_day(ruling["ruled_at"], None) != ruling["date"]
        ):
            problems.append(
                f"ruling {name} was made at {ruling['ruled_at']!r}, which has to be a "
                f"time with its offset, on {ruling['date']} in UTC"
            )

    approved = listed(rulings["approved"], "rulings.json approved", problems)
    kept = listed(rulings["kept"], "rulings.json kept", problems)
    returned = listed(rulings["returned"], "rulings.json returned", problems)
    corrected = listed(rulings["corrected"], "rulings.json corrected", problems)
    evidence = listed(inputs.drops["drops"], "drops.json", problems)
    parts = {"approved for dropping": approved, "kept": kept, "returned": returned}
    for (one, first), (other, second) in itertools.combinations(parts.items(), 2):
        for k in sorted(set(first) & set(second)):
            problems.append(f"{k} is both {one} and {other}")
    for k in sorted(set(approved) & set(several)):
        problems.append(f"{k} is in the readings record and dropped")
    for k in sorted(set(approved) & set(corrected)):
        problems.append(f"{k} is corrected and dropped")
    for k in sorted(set(evidence) - set(approved)):
        problems.append(f"drops.json has evidence for {k}, which no ruling drops")
    for k, item in itertools.chain(
        approved.items(), kept.items(), returned.items(), corrected.items()
    ):
        if item.get("decision") not in rulings["rulings"]:
            problems.append(f"{k} names no ruling: {item.get('decision')!r}")
    for name, items in (("returned", returned), ("corrected", corrected)):
        if [key_of(item) for item in rulings[name]] != sorted(items):
            problems.append(f"rulings.json's {name} isn't sorted by output")
    for k, item in returned.items():
        problems += return_problems(k, item, set(several), set(corrected))
    for k, item in corrected.items():
        problems += correction_problems(k, item)
    problems += rule_problems(rulings["rule"]) + sweep_problems(rulings)
    for k, approval in approved.items():
        if set(approval) != APPROVED_KEYS:
            problems.append(f"{k}: an approval holds {sorted(APPROVED_KEYS)}")
            continue
        if approval["reason_code"] not in REASON_CODES:
            problems.append(f"{k}: unknown reason_code {approval['reason_code']!r}")
        entry = evidence.get(k)
        if entry is None:
            problems.append(f"{k} is approved and has no evidence in drops.json")
            continue
        if evidence_hash(entry) != approval["evidence_sha256"]:
            problems.append(f"stale ruling: the evidence for {k} changed after it")
        if entry.get("reason_code") != approval["reason_code"]:
            problems.append(
                f"{k}: the ruling says {approval['reason_code']}, the evidence "
                f"{entry.get('reason_code')}"
            )
    for k, entry in listed(
        rulings["rechecked"], "rulings.json rechecked", problems
    ).items():
        problems += recheck_problems(k, entry)
    problems += value_problems(inputs, facts)
    # Each part has to be in form before one can be held to another. The approval comes
    # last, so what is wrong with the rulings shows before anyone is asked for one.
    problems = problems or scope_problems(rulings, inputs.accepted)
    return problems + approval_problems(inputs, facts)


def approval_problems(inputs: Inputs, facts: ReleaseFacts) -> list[str]:
    """Whether rulings.json is the one release.json names as approved, and one ruling in
    it is the yes to the files that show the accepted answers. A rehearsal has neither.
    Who approved it is for a person to check: the README's step 5 says how."""
    if facts.rehearsal:
        return []
    problems, found = [], inputs.sha256["rulings.json"]
    if facts.rulings_sha256 == UNSET_SHA256:
        problems.append(
            "release.json's rulings_sha256 is still a stand-in. This rulings.json is "
            f"{found}; the README's step 5 says who approves it"
        )
    elif facts.rulings_sha256 != found:
        problems.append(
            f"unapproved rulings: release.json names rulings.json "
            f"{facts.rulings_sha256}, and it is now {found}"
        )
    said = [r for r in inputs.rulings["rulings"].values() if "yes" in r]
    if len(said) != 1 or not is_yes(said[0]):
        problems.append(
            "rulings.json needs one ruling with yes: true, files (a sha256 for each "
            f"of {', '.join(sorted(YES_FILES))}), sent_at and a later ruled_at, both "
            "with their offset: the yes to the files that show the accepted answers"
        )
    return problems


def is_yes(ruling: dict) -> bool:
    """A yes in the form make_dispositions.py gives it, said after the files were
    sent."""
    files = ruling.get("files")
    sent, ruled = (ruling_time(ruling.get(n), None) for n in ("sent_at", "ruled_at"))
    return (
        ruling["yes"] is True
        and isinstance(files, dict)
        and YES_FILES <= set(files) <= YES_FILES | {"differences.csv"}
        and all(is_text(s) and re.fullmatch("[0-9a-f]{64}", s) for s in files.values())
        and None not in (sent, ruled)
        and sent < ruled
    )


def rule_problems(rule) -> list[str]:
    """Whether the exclusion record gets a rule of its own. Every release scores
    questions with several accepted answers, and the base release's rule says that such
    an answer is dropped."""
    if not is_text(rule):
        return ["rulings.json's rule is the exclusion record's new rule, in words"]
    if rule.split() == base_rule().split():
        return [
            "rulings.json's rule is the base release's. This release scores answers "
            "that rule drops, so it needs a new one"
        ]
    return []


def sweep_problems(rulings: dict) -> list[str]:
    """Whether first_sweep is in form, where the rulings have one."""
    if "first_sweep" not in rulings:
        return []
    sweep = rulings["first_sweep"]
    if not isinstance(sweep, dict) or set(sweep) != {"sha256", "within_a_cent"}:
        return ["rulings.json's first_sweep holds sha256 and within_a_cent"]
    problems, digest, items = [], sweep["sha256"], sweep["within_a_cent"]
    if not (isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest)):
        problems.append("first_sweep's sha256 is the hash of a computed.csv")
    fields = {"scenario_id", "variable", "value"}
    if not isinstance(items, list) or not all(
        isinstance(item, dict) and set(item) == fields and is_number(item["value"])
        for item in items
    ):
        return [*problems, f"first_sweep's within_a_cent is a list of {sorted(fields)}"]
    if [key_of(i) for i in items] != sorted(
        listed(items, "first_sweep's within_a_cent", problems)
    ):
        problems.append("first_sweep's within_a_cent isn't sorted by output")
    return problems


def same_sweep(rulings: dict, name, found: str | None) -> None:
    """Refuses a computed.csv, by its sha256 (``found``), other than the one whose
    values the rulings approve. ``name`` is the file, or the record that gives it."""
    problems = sweep_problems(rulings)
    if not problems and "first_sweep" in rulings:
        named = rulings["first_sweep"]["sha256"]
        if found != named:
            problems.append(
                f"{name} is another sweep's: it is {found}, and rulings.json's "
                f"first_sweep names {named}. Make the rulings from it again and have "
                "them approved, or give the sweep they were made from"
            )
    if problems:
        raise Unauthorized("\n  ".join(problems))


def recorded_sweep(rulings: dict, folder: Path) -> None:
    """Holds the rulings to the first sweep that ``folder``'s timing record is about,
    where it has one. sweep_timing.py starts no final build without the record, and
    compares the two sweeps' files only once that build has computed."""
    path = Path(folder) / TIMING_NAME
    if "first_sweep" not in rulings or not path.is_file():
        return
    sweep = parse(path.read_bytes(), TIMING_NAME).get("reference_sweep", {})
    found = sweep.get("first_output_sha256")
    same_sweep(rulings, f"the computed.csv that {path} records", found)


def scope_problems(rulings: dict, accepted: dict, when: dict | None = None) -> list:
    """Whether every output the release drops, returns, settles or corrects, and every
    set of accepted answers, is one its ruling covers for that, and every output a
    ruling covers is there and names a ruling. Of two rulings that say different things
    about an output, the later one has to be the one it names. ``when`` says when each
    was made. Without it, that is a ruling's ruled_at, or its day where it has none."""
    problems: list[str] = []
    outputs = listed(rulings["outputs"], "rulings.json outputs", problems)
    if list(outputs) != sorted(outputs):
        problems.append("rulings.json's outputs isn't sorted by output")
    parts = {
        name: {key_of(item): item for item in rulings[name]}
        for name in ("approved", "kept", "returned", "corrected")
    }
    sets, corrected = accepted_sets(accepted), parts.pop("corrected")
    for k, line in outputs.items():
        problems += output_problems(k, line, sets.get(k), corrected.get(k))
    for k in sorted({*sets, *corrected} - set(outputs)):
        what = "has several accepted answers" if k in sets else "is corrected"
        problems.append(f"{k} {what}, and rulings.json's outputs lacks it")
    held = covered(rulings["rulings"], problems)
    if problems:
        return problems
    for name, items in parts.items():
        wanted = {k: x["decision"] for k, x in outputs.items() if part_of(x) == name}
        for k in sorted(set(items) - set(wanted)):
            problems.append(
                f"{k} is in rulings.json's {name}, and its line in outputs says "
                "otherwise"
            )
        for k in sorted(set(wanted) - set(items)):
            problems.append(
                f"{k} is {name} by its line in outputs, and rulings.json's {name} "
                "lacks it"
            )
        for k in sorted(set(items) & set(wanted)):
            if items[k]["decision"] != wanted[k]:
                problems.append(
                    f"{k} is {name} by {items[k]['decision']}, and rulings.json's "
                    f"outputs names {wanted[k]}"
                )
    for name, by in held.items():
        for k in sorted(set(by) - set(outputs)):
            problems.append(
                f"ruling {name} covers {k}, and rulings.json's outputs lacks it"
            )
    if when is None:
        when = {name: ruling_moment(x) for name, x in rulings["rulings"].items()}
    for k, line in outputs.items():
        rests_on = needs(line, corrected.get(k))
        if line["decision"] is None:
            problems += [
                f"{k} names no ruling, and {name} covers it"
                for name in sorted(held)
                if k in held[name] and name not in {who for who, _, _ in rests_on}
            ]
        for decision, action, amounts in rests_on:
            by = "" if amounts is None else f", {amounts}"
            if not allows(held.get(decision, {}).get(k), action, amounts):
                problems.append(
                    f"{k} is {action!r} by {decision}{by}, and {decision} doesn't "
                    "cover that"
                )
                continue
            for name in sorted(held):
                if k not in held[name] or allows(held[name][k], action, amounts):
                    continue
                order = comes_after(when[name], when[decision])
                if order is None:
                    problems.append(
                        f"{k} is {action!r} by {decision}{by}, and {name} says "
                        "otherwise. Nothing tells which came last: give both a ruled_at"
                    )
                elif order:
                    problems.append(
                        f"{k} is {action!r} by {decision}{by}, and {name}, a later "
                        "ruling on it, says otherwise"
                    )
    return problems


def ruling_moment(ruling: dict) -> datetime.datetime | datetime.date:
    """When a ruling was made: its ruled_at, or its day where it has none."""
    if "ruled_at" in ruling:
        return datetime.datetime.fromisoformat(ruling["ruled_at"])
    return datetime.date.fromisoformat(ruling["date"])


def comes_after(one, other) -> bool | None:
    """Whether one ruling was made after another; None where the days are the same and
    not both have a time, or the times are the same."""
    timed = [isinstance(x, datetime.datetime) for x in (one, other)]
    if not all(timed):
        one, other = (
            x.astimezone(datetime.timezone.utc).date() if has_time else x
            for x, has_time in zip((one, other), timed, strict=True)
        )
    return None if one == other else one > other


def part_of(line: dict) -> str | None:
    """Which part of rulings.json an output is in for what happens to it, or None."""
    if line["was"] == "excluded":
        return None if line["now"] == "dropped" else "returned"
    if line["now"] == "dropped":
        return "approved"
    ruled = line["was"] != "scored" and line["decision"] is not None
    return "kept" if ruled and line["now"] == "one" else None


def output_problems(
    k: Key, line: dict, accepted: dict | None, correction: dict | None
) -> list[str]:
    """Whether a line of outputs is in form, and says what the readings record
    (``accepted``) and the corrections say of its output."""
    changed = correction is not None and not keeps_value(correction)
    now, was = line.get("now"), line.get("was")
    more = {"accepted"} if now == "several" else set()
    more |= {"value"} if changed else set()
    if set(line) != OUTPUT_KEYS | more:
        return [
            f"{k}: a line of outputs holds {sorted(OUTPUT_KEYS)}, accepted where it "
            "has several answers, and value exactly where a correction changes it"
        ]
    if was not in WAS or now not in NOW:
        return [f"{k}: was is one of {list(WAS)}, and now one of {list(NOW)}"]
    problems = []
    if (now == "several") != (accepted is not None):
        lists = "doesn't list it" if accepted is None else "lists it"
        problems.append(f"{k} is {now!r}, and the readings record {lists}")
    elif now == "several" and not same(line["accepted"], accepted):
        problems.append(
            f"{k}: outputs has {line['accepted']} for its accepted answers, and the "
            f"readings record gives {accepted}"
        )
    if changed and not same(line["value"], correction["new"]):
        problems.append(
            f"{k}: outputs has {line['value']!r} for its value, and its correction "
            f"gives {correction['new']!r}"
        )
    if (now == "corrected" and not changed) or (now == "one" and changed):
        does = "changes it" if changed else "doesn't change it"
        problems.append(f"{k} is {now!r}, and rulings.json's corrected {does}")
    if now == "dropped" and correction is not None:
        problems.append(f"{k} is corrected and dropped")
    if now == "corrected" and changed and line["decision"] != correction["decision"]:
        problems.append(
            f"{k} is corrected by {correction['decision']}, and outputs names "
            f"{line['decision']}"
        )
    if was == "scored" and now == "one" and correction is None:
        problems.append(
            f"{k} was scored and is {now!r}, and no list, accepted answer or "
            "correction names it"
        )
    if line["decision"] is None and (was, now) != LISTED["keep"]:
        problems.append(f"{k} is {now!r}, and outputs names no ruling")
    return problems


def cover_problem(cover) -> str | None:
    """Why one part of what a ruling covers isn't in form, or None."""
    actions = cover.get("actions") if isinstance(cover, dict) else None
    if (
        not isinstance(actions, list)
        or not actions
        or not all(action in NOW for action in actions)
        or len(set(actions)) != len(actions)
    ):
        return f"actions are some of {list(NOW)}, each once"
    named = dict(AMOUNTS[action] for action in actions if action in AMOUNTS)
    fields = {"outputs", "actions", *named}
    if set(cover) != fields:
        return f"a part that covers {actions} holds {sorted(fields)}"
    outputs = cover["outputs"]
    if not (
        isinstance(outputs, list)
        and outputs
        and all(isinstance(k, list) and len(k) == 2 for k in outputs)
        and all(is_text(name) for k in outputs for name in k)
    ):
        return "outputs are pairs of a scenario_id and a variable"
    for name, words in named.items():
        amounts = cover[name]
        each = isinstance(amounts, list) and len(amounts) == len(outputs)
        if amounts != words and not each:
            return f"{name} is {words!r}, or a list with one for each output"
    return None


def covered(rulings: dict, problems: list[str]) -> dict[str, dict[Key, dict]]:
    """What each ruling allows: by ruling and output, the actions, each with the
    amounts it names, the words that leave them to a record, or None."""
    found: dict[str, dict[Key, dict]] = {}
    for name, ruling in rulings.items():
        held = found[name] = {}
        covers = ruling.get("covers")
        if not isinstance(covers, list) or not covers:
            problems.append(f"ruling {name} doesn't say what it covers")
            continue
        for cover in covers:
            wrong = cover_problem(cover)
            if wrong:
                problems.append(f"ruling {name}: {wrong}")
                continue
            for spot, k in enumerate(map(tuple, cover["outputs"])):
                if k in held:
                    problems.append(f"ruling {name} covers {k} more than once")
                held[k] = dict.fromkeys(cover["actions"])
                for action in set(held[k]) & set(AMOUNTS):
                    amounts = cover[AMOUNTS[action][0]]
                    each = isinstance(amounts, list)
                    held[k][action] = amounts[spot] if each else amounts
    return found


def needs(line: dict, correction: dict | None) -> list[tuple]:
    """The rulings an output rests on: each with what it has to allow and the amounts.
    A correction names a ruling of its own. One that keeps the published value needs a
    ruling for whatever happens to the output."""
    now = line["now"]
    amounts = {
        "several": line.get("accepted", {}).get("sha256"),
        "corrected": line.get("value"),
    }
    found = [(line["decision"], now)] if line["decision"] is not None else []
    if correction is not None:
        action = now if keeps_value(correction) else "corrected"
        found.append((correction["decision"], action))
    return [(who, what, amounts.get(what)) for who, what in dict.fromkeys(found)]


def allows(held: dict | None, action: str, amounts) -> bool:
    """Whether what a ruling says of one output allows this, at these amounts."""
    if held is None or action not in held:
        return False
    words = AMOUNTS.get(action, ("", None))[1]
    return any(same(held[action], given) for given in (words, amounts))


def return_problems(
    k: Key, item: dict, several: set[Key], corrected: set[Key]
) -> list[str]:
    """Whether an earlier drop that goes back in the score says why, and the other
    files bear it out."""
    if set(item) != RETURNED_KEYS:
        return [f"{k}: a returned output holds {sorted(RETURNED_KEYS)}"]
    missing = {
        "readings": None if k in several else "the readings record doesn't list it",
        "corrected": None if k in corrected else "no correction names it",
        "settled": (
            "the readings record or a correction names it"
            if k in several | corrected
            else None
        ),
    }
    if item["because"] not in missing:
        return [f"{k}: because is one of {sorted(missing)}, not {item['because']!r}"]
    if missing[item["because"]]:
        return [f"{k}: because is {item['because']}, and {missing[item['because']]}"]
    return []


def keeps_value(item: dict) -> bool:
    """Whether a correction keeps the published value where the engine gives another, if
    only by its last digits."""
    return item["new"] == item["old"]


def correction_fields(item: dict) -> set[str]:
    """What a correction holds: the engine's value too where it comes from elsewhere."""
    other = item.get("source") in (ANOTHER_REASON, FROM_WHOLE_DOLLARS)
    return CORRECTED_KEYS | ({"engine_value"} if other else set())


def source_problems(k: Key, item: dict, engine: float) -> list[str]:
    """Whether a correction's source is the one that its amounts give, where the
    engine's own run gives ``engine``."""
    try:
        found = reference_source(k[1], item["new"], engine, *map(item.get, SORTED_BY))
    except ValueError as error:
        return [f"{k}: {error}. Someone has to say where the reference comes from"]
    if item["source"] != found:
        return [f"{k}: its source is {item['source']!r}, and its amounts say {found!r}"]
    return []


def for_builder(item: dict) -> dict:
    """A correction as the builder reads it. It writes the engine's own value beside
    the reference for "law" alone, so a whole-dollar one goes in under that name, with
    its own beside it. The sidecar then has the cause, which names the whole dollars."""
    if item["source"] != FROM_WHOLE_DOLLARS:
        return item
    return {**item, "source": ANOTHER_REASON, "comes_from": FROM_WHOLE_DOLLARS}


def correction_problems(k: Key, item: dict) -> list[str]:
    """Whether a corrected reference is in form, and moves the answer or keeps the
    published value where the engine gives another. Whether the engine does give another
    waits for its sweep, where the item doesn't say (change_problems)."""
    if set(item) != correction_fields(item):
        return [
            f"{k}: a correction holds {sorted(CORRECTED_KEYS)}, and engine_value where "
            f"its source is {ANOTHER_REASON} or {FROM_WHOLE_DOLLARS}"
        ]
    if item["source"] not in SOURCES:
        return [f"{k}: a correction's source is one of {list(SOURCES)}"]
    named = ("old", "new", "engine_value", *SORTED_BY)
    values = [item[name] for name in named if name in item]
    if not all(map(is_number, values)):
        return [f"{k}: a correction's values are numbers"]
    if is_flag(k[1]) and not set(values) <= {0, 1}:
        return [f"{k}: a yes/no answer is 1 or 0"]
    problems = []
    if not (is_text(item["cause"]) and is_text(item["basis"])):
        problems.append(f"{k}: a correction needs a cause and a basis")
    if item["cause"] == WITHIN_A_CENT:
        problems.append(f"{k}: {WITHIN_A_CENT} is the builder's own cause")
    whole = item["source"] == FROM_WHOLE_DOLLARS
    if (item["cause"] == WHOLE_DOLLARS_CAUSE) is not whole:
        problems.append(
            f"{k}: the cause {WHOLE_DOLLARS_CAUSE!r} goes with the source "
            f"{FROM_WHOLE_DOLLARS!r}, and with no other"
        )
    cited = item["authorities"]
    if not (isinstance(cited, list) and cited and all(map(is_text, cited))):
        problems.append(f"{k}: a correction cites one authority or more")
    if "engine_value" not in item:
        return problems
    law = item["source"] == ANOTHER_REASON and keeps_value(item)
    if law and same_to_the_cent(k[1], item["new"], item["engine_value"]):
        problems.append(
            f"{k}: the engine gives the published value, so it needs no correction"
        )
    return problems + source_problems(k, item, item["engine_value"])


def recheck_problems(k: Key, entry: dict) -> list[str]:
    """Whether what a person said of a drop whose engine value moved is in form: the
    value they saw and one ground, in words. Whether the ground is the record's own
    waits for the engine's value (ground_problem)."""
    given = [name for name in GROUNDS if name in entry]
    if (
        len(given) != 1
        or set(entry) != {*RECHECKED_KEYS, *given}
        or not is_number(entry["value"])
        or not is_text(entry[given[0]])
    ):
        return [
            f"{k}: a rechecked entry holds {sorted(RECHECKED_KEYS)} and one of "
            f"{list(GROUNDS)}, in words. This script writes the reason from it"
        ]
    typed = [phrase for phrase in PAPER_READS if phrase in entry[given[0]]]
    if typed:
        return [f"{k}: {typed} is this script's to say, and {given[0]} says it"]
    return []


# What the engine run records about itself, and what it has to say.
VALUE_FIELDS = ("scenario_id", "variable", "mechanism", "reading", "unchanged", "other")


def value_problems(inputs: Inputs, facts: ReleaseFacts) -> list[str]:
    """Whether every drop valued on the engine carries the number an engine run
    wrote, and that run used this release's engine, scripts, readings and key."""
    values, problems = inputs.values, []
    for name, wanted in {
        "engine": facts.engine,
        "core": f"policyengine-core {facts.core_version}",
        "generator_sha256": sha256_bytes(VALUES_SCRIPT.read_bytes()),
        "builder_sha256": sha256_bytes(
            (HERE / "build_references_upgrade.py").read_bytes()
        ),
        "checked_reform_sha256": sha256_bytes(
            (HERE.parent / "fixes/checked_reform.py").read_bytes()
        ),
        "readings_sha256": inputs.sha256["readings.json"],
        "base_key_sha256": base_key_sha256(),
    }.items():
        if values.get(name) != wanted:
            problems.append(
                f"stale {VALUES_NAME}: its {name} is {values.get(name)!r}, not "
                f"{wanted!r}. Run {VALUES_SCRIPT.name} again"
            )
    rows = values.get("values")
    if not isinstance(rows, list) or any(set(r) != set(VALUE_FIELDS) for r in rows):
        return [*problems, f"{VALUES_NAME} holds a row for each reading's output"]
    computed = listed(rows, VALUES_NAME, problems)
    for entry in inputs.drops["drops"]:
        k = key_of(entry)
        if entry.get("value_from") != "engine":
            continue
        row = computed.pop(k, None)
        said = {name: entry.get(name) for name in ("mechanism", "reading")}
        if row is None or {name: row[name] for name in said} != said:
            problems.append(f"{k}: no engine run computed {said} (readings.json)")
        elif not same_number(entry.get("alternative_value"), row["other"]):
            problems.append(
                f"{k}: drops.json says {entry.get('alternative_value')!r}, and the "
                f"engine gives {row['other']!r}"
            )
        elif not is_number(entry.get("reference_value")) or not same_to_the_cent(
            k[1], entry["reference_value"], row["unchanged"]
        ):
            problems.append(
                f"{k}: with nothing changed the engine gives {row['unchanged']!r}, "
                f"and the drop starts from {entry.get('reference_value')!r}"
            )
    for k in sorted(computed):
        problems.append(
            f"readings.json computes {k}, which no drop takes from the engine"
        )
    return problems


def same_number(one, other) -> bool:
    return is_number(one) and is_number(other) and one == other


@functools.cache
def base_key_sha256() -> str:
    """The sha256 of the reference values the release starts from."""
    return load_builder().base_pins()["reference_outputs.csv"]


@functools.cache
def last_engine() -> str:
    """The engine of the last upgrade, whose values the scored answers hold."""
    builder = load_builder()
    name = "reference_outputs.csv.meta.json"
    meta = parse(builder.git_blob(builder.BASE_COMMIT, f"{builder.RUN}/{name}"), name)
    return builder.previous_engine(meta)


@functools.cache
def base_rule() -> str:
    """What the base release's exclusion record gives as its rule."""
    return load_builder().load_base().exclusions["rule"]


def ruling_time(ruled_at, zone) -> datetime.datetime | None:
    """A list's ruling time in UTC, or None if it can't be told. A time with no offset
    of its own is on ``zone``'s clock, or on none where that is None."""
    try:
        moment = datetime.datetime.fromisoformat(ruled_at)
        if moment.tzinfo is None:
            if zone is None:
                return None
            moment = moment.replace(tzinfo=zoneinfo.ZoneInfo(zone))
    except (TypeError, ValueError, zoneinfo.ZoneInfoNotFoundError):
        return None
    return moment.astimezone(datetime.timezone.utc)


def ruling_day(ruled_at, zone) -> str | None:
    """The UTC day of that time, or None."""
    moment = ruling_time(ruled_at, zone)
    return None if moment is None else moment.date().isoformat()


def list_problems(raw: bytes, inputs: Inputs, facts: ReleaseFacts) -> list[str]:
    """Whether outputs answers the finished list, line for line: it says of each answer
    what the list made of it, and names the list's ruling for that or one no older.
    Each ruling of the list's is there and covers just what the list gives it for."""
    found = sha256_bytes(raw)
    if found != facts.list_sha256:
        return [f"the list is {found}, and release.json names {facts.list_sha256}"]
    held = parse(raw, "the list")
    problems = []
    if held.get("resolved") is not True:
        problems.append("the list isn't finished: resolved is not true")
    for name in ("key_value_questioned", "to_fix"):
        if held.get(name) != []:
            problems.append(
                f"the list isn't finished: {name} is {held.get(name)}. The key's own "
                "value has to be right before the release"
            )
    lines = {}
    for name, line in held["table"].items():
        household, variable = name.split(" ", 1)
        lines[f"scenario_{household}", variable] = line
    results = {k: line.get("result") for k, line in lines.items()}
    for k in sorted(
        k for k, result in results.items() if result not in ("drop", "keep")
    ):
        problems.append(f"the list isn't finished: {k} says {results[k]!r}")
    if problems:
        return problems
    outputs = {key_of(line): line for line in inputs.rulings["outputs"]}
    for k in sorted(set(outputs) - set(lines)):
        if outputs[k]["was"] in ("listed drop", "listed keep"):
            problems.append(f"{k} is a {outputs[k]['was']}, and the list lacks it")
    agreed = held.get("agreed")
    agreed = agreed.get("ruling") if isinstance(agreed, dict) else None
    gives: dict[str, dict[Key, str]] = {}
    for k, line in lines.items():
        ruling = line["max"] if "max" in line else agreed
        if "max" not in line and line["result"] == "keep":
            ruling = None
        elif not isinstance(ruling, dict) or not is_text(ruling.get("decision")):
            problems.append(f"the list isn't finished: it names no ruling for {k}")
            continue
        elif "max" in line and ruling.get("ruling") != line["result"]:
            problems.append(
                f"{k}: the list says {line['result']!r}, and its ruling "
                f"{ruling.get('ruling')!r}"
            )
            continue
        else:
            gives.setdefault(ruling["decision"], {})[k] = LISTED[line["result"]][1]
        problems += line_problems(k, line, ruling, outputs.get(k), inputs.rulings)
    held = covered(inputs.rulings["rulings"], [])
    for name, wanted in gives.items():
        by = held.get(name, {})
        # scope_problems() can hold a line only to the rulings that are here.
        problems += [
            f"the list gives {name} for {k}, and rulings.json has no such ruling on it"
            for k in sorted(set(wanted) - set(by))
        ]
        for k, actions in by.items():
            if set(actions) != {wanted.get(k)}:
                problems.append(
                    f"ruling {name} covers {k} for {sorted(actions)}, and the list "
                    f"gives it for {wanted.get(k, 'nothing')} there"
                )
    return problems


def line_problems(
    k: Key, line: dict, ruling: dict | None, output: dict | None, rulings: dict
) -> list[str]:
    """Whether outputs says what one line of the list made of its answer, and names the
    list's ruling for it (``ruling``, None for an answer kept without one) where that
    stands. Any other ruling is no older."""
    was, stands = LISTED[line["result"]]
    if output is None or output["was"] != was:
        said = "lacks it" if output is None else f"says {output['was']!r}"
        return [f"{k} is a {was}, and rulings.json's outputs {said}"]
    if ruling is None:
        return []
    decision, own = output["decision"], ruling["decision"]
    if decision is None:
        return [f"{k}: outputs names no ruling, and the list gives {own}"]
    moment = ruling_time(ruling.get("ruled_at"), rulings["list_time_zone"])
    if moment is None:
        return [
            f"{k}: the list's ruling time {ruling.get('ruled_at')!r} gives no day. "
            "list_time_zone names the clock it is on, such as America/New_York"
        ]
    dated = {i: ruling_moment(x) for i, x in rulings["rulings"].items()}
    if own in dated and comes_after(moment, dated[own]) is not None:
        return [
            f"{k}: {own} was ruled on {moment} in the list, and rulings.json says "
            f"{dated[own]}"
        ]
    if comes_after(moment, dated[decision]):
        return [
            f"{k} is {output['now']!r} by {decision}, dated {dated[decision]}, before "
            f"the list's own ruling on it, {own} of {moment}"
        ]
    if decision == own and output["now"] != stands:
        return [
            f"{k} is {output['now']!r} by {own}, which the list gives for {stands!r}"
        ]
    return []


def evidence_problems(
    entry: dict, key_value: float | None, facts: ReleaseFacts
) -> list[str]:
    """Whether a drop's evidence is complete and about this release's key."""
    k, code = key_of(entry), entry.get("reason_code")
    fields = set(entry)
    if not EVIDENCE_KEYS <= fields <= EVIDENCE_KEYS | EVIDENCE_OPTIONAL:
        return [
            f"{k}: evidence lacks {sorted(EVIDENCE_KEYS - fields)} or has unknown "
            f"{sorted(fields - EVIDENCE_KEYS - EVIDENCE_OPTIONAL)}"
        ]
    if code not in REASON_CODES:
        return [f"{k}: unknown reason_code {code!r}"]
    if key_value is None:
        return [f"{k} is not an output of the key"]
    problems = [
        f"{k}: the evidence for {code} gives no {name}"
        for name in ("mechanism", "reading", "source", *EVIDENCE_FOR[code])
        if not is_text(entry.get(name))
    ]
    before, other = entry["reference_value"], entry["alternative_value"]
    if not (is_number(before) and is_number(other)):
        return [
            *problems,
            f"{k}: the other reading needs a number. Where the engine gives none, "
            "give the figure the law gives and cite it (value_from law)",
        ]
    if entry["value_from"] == "engine":
        if entry.get("engine") != facts.engine:
            problems.append(
                f"stale evidence for {k}: computed on {entry.get('engine')}, and the "
                f"release's engine is {facts.engine}"
            )
    elif entry["value_from"] != "law":
        problems.append(f"{k}: value_from is engine or law")
    elif not is_text(entry.get("law")) or "engine" in entry:
        problems.append(f"{k}: a value read from the law cites the law, not an engine")
    if not same_to_the_cent(k[1], key_value, before):
        problems.append(
            f"stale evidence for {k}: it starts from {before!r}, and the key is "
            f"{key_value!r}"
        )
    if is_flag(k[1]):
        if {before, other} != {0, 1}:
            problems.append(f"{k}: the other reading must flip the yes/no answer")
    elif code == LATER_LAW:
        # The published figure can be within the exact-match dollar.
        if abs(other - before) <= 1e-6:
            problems.append(f"{k}: the published figure doesn't change the answer")
    elif abs(other - before) <= 1:
        problems.append(f"{k}: the other reading must move the answer by more than $1")
    return problems


def wording(entry: dict, inputs: Inputs, facts: ReleaseFacts) -> tuple[dict, list[str]]:
    """The published text for one drop, and what is wrong with it."""
    k = key_of(entry)
    label = f"{entry['mechanism']}|{entry['reading']}"
    words = {
        **inputs.text["text"].get(label, {}),
        **inputs.text["records"].get("|".join(k), {}),
    }
    needs = TEXT_FOR[entry["reason_code"]]
    # What else keeps a defect drop out, should the engine fix the defect. Only a
    # rechecked entry uses it (named_grounds).
    more = (
        {"unlisted_input"} & set(words)
        if entry["reason_code"] == ENGINE_DEFECT
        else set()
    )
    problems = [
        f"{k}: public_text.json gives no {name} for {label!r}"
        for name in (*needs, *more)
        if not is_text(words.get(name))
    ]
    unknown = sorted(set(words) - {*needs, *more, "note"})
    if unknown:
        problems.append(f"{k}: public_text.json gives {unknown}, which no record uses")
    if problems:
        return {}, problems
    if any(PLACEHOLDER.match(text) for text in words.values()):
        # Only a rehearsal gets here: ruling_problems refuses a placeholder.
        return words, problems
    reading = words["alternative_reading"]
    if not (reading[:1].isupper() and reading.endswith(".")):
        problems.append(f"{k}: alternative_reading must be whole sentences")
    if entry["reason_code"] == UNLISTED_INPUT:
        # The dashboard's next sentence says "that reading".
        if not re.search(r"(?:^|[.!?]\s+)This reading\b", reading):
            problems.append(f"{k}: alternative_reading needs a 'This reading' sentence")
    if re.search(r"[_|]", words.get("unlisted_input", "")):
        problems.append(f"{k}: unlisted_input must be plain words, not a code name")
    return words, problems


def value_engine(k: Key, value: float, inputs: Inputs, facts: ReleaseFacts) -> str:
    """The engine that gave ``value``, the one a new drop was scored on and keeps: the
    release's, unless rulings.json's rechecked says that engine gives another."""
    for entry in inputs.rulings["rechecked"]:
        if key_of(entry) == k and not same_to_the_cent(k[1], value, entry["value"]):
            return last_engine()
    return facts.engine


def make_record(
    approval: dict, entry: dict, words: dict, inputs: Inputs, value: float, facts
) -> dict:
    code = approval["reason_code"]
    fact, reading = TEXT_FOR[code]
    record = {
        "scenario_id": approval["scenario_id"],
        "variable": approval["variable"],
        "reason_code": code,
        "mechanism": entry["mechanism"],
        fact: words[fact],
        reading: words[reading],
        "frozen_value": value,
        "alternative_value": entry["alternative_value"],
        "engine_version": value_engine(key_of(approval), value, inputs, facts),
        "decided_on": inputs.rulings["rulings"][approval["decision"]]["date"],
        "decided_by": "developer",
        "decision": approval["decision"],
        "alternative_source": entry["source"],
    }
    if code != UNLISTED_INPUT:
        record["root_cause"] = entry["mechanism"]
    for name in ("law", "upstream"):
        if name in entry:
            record[name] = entry[name]
    if is_text(words.get("note")):
        record["note"] = words["note"]
    return record


def approved_records(
    inputs: Inputs, values: dict[Key, float], excluded: set[Key], facts: ReleaseFacts
) -> list[dict]:
    """The records the rulings approve, at the key's own values. ``values`` is the
    key the release starts from and ``excluded`` the outputs it already drops."""
    problems = ruling_problems(inputs, facts)
    if problems:
        raise Unauthorized("the rulings are not usable:\n  " + "\n  ".join(problems))
    evidence = {key_of(entry): entry for entry in inputs.drops["drops"]}
    records, used = [], set()
    before = {
        key_of(line) for line in inputs.rulings["outputs"] if line["was"] == "excluded"
    }
    for k in sorted(before - excluded):
        problems.append(f"rulings.json's outputs has {k} as excluded, and it is scored")
    for k in sorted(excluded - before):
        problems.append(f"the board drops {k}, and rulings.json's outputs doesn't say")
    for approval in sorted(inputs.rulings["approved"], key=key_of):
        k, entry = key_of(approval), evidence[key_of(approval)]
        if k in excluded:
            problems.append(f"stale ruling: the board already drops {k}")
        problems += evidence_problems(entry, values.get(k), facts)
        if entry.get("reason_code") not in REASON_CODES or k not in values:
            continue
        words, wrong = wording(entry, inputs, facts)
        problems += wrong
        used |= {f"{entry['mechanism']}|{entry['reading']}", "|".join(k)}
        if words:
            records.append(
                make_record(approval, entry, words, inputs, values[k], facts)
            )
    unused = {*inputs.text["text"], *inputs.text["records"]} - used
    if unused:
        problems.append(f"public_text.json has text no drop uses: {sorted(unused)}")
    if problems:
        raise Unauthorized("refusing the drops:\n  " + "\n  ".join(problems))
    return records


# --- The check on what was built ---------------------------------------------


def release_drops(
    built: list[dict],
    base: list[dict],
    facts: ReleaseFacts,
    inputs: Inputs | None = None,
) -> list[dict]:
    """The records ``built`` adds to ``base``, once they are exactly the approved
    ones. Both are the exclusions of a reference_exclusions.json. The board's
    earlier records must all still be there, unchanged and in order, except the ones
    a ruling returns to the score. No output with several accepted answers is
    dropped."""
    inputs = inputs or read_inputs()
    problems: list[str] = []
    after = listed(built, "the built record", problems)
    before = {key_of(item): item for item in base}
    returned = {key_of(item) for item in inputs.rulings.get("returned", [])}
    added = [item for item in built if key_of(item) not in before]
    if [item for item in built if key_of(item) in before] != [
        item for item in base if key_of(item) not in returned
    ]:
        problems.append("the board's earlier records changed")
    for k in sorted(returned - set(before)):
        problems.append(f"{k} is returned, and the board doesn't drop it")
    for k in sorted(returned & set(after)):
        problems.append(f"returned: {k} goes back in the score and is still dropped")
    for k in sorted(set(before) - set(after) - returned):
        problems.append(f"returned: {k} left the record and no ruling returns it")
    for k in sorted(set(accepted_outputs(inputs.accepted)) & set(after)):
        problems.append(f"{k} is in the readings record and dropped")
    approved = {key_of(item): item for item in inputs.rulings.get("approved", [])}
    for k in sorted(set(approved) - set(after)):
        problems.append(f"missing: {k} is approved for dropping and was not dropped")
    for k in sorted({key_of(item) for item in added} - set(approved)):
        problems.append(f"extra: {k} was dropped and no ruling approves it")
    for item in added:
        k = key_of(item)
        if k not in approved:
            continue
        for name in ("reason_code", "decision"):
            if item.get(name) != approved[k].get(name):
                problems.append(
                    f"substituted: {k} has {name} {item.get(name)!r}, and the ruling "
                    f"says {approved[k].get(name)!r}"
                )
    if problems:
        raise Unauthorized(
            "the drops are not the approved ones:\n  " + "\n  ".join(problems)
        )
    values = {
        key_of(item): item["frozen_value"]
        for item in added
        if is_number(item.get("frozen_value"))
    }
    expected = approved_records(inputs, values, set(before), facts)
    for item, wanted in zip(sorted(added, key=key_of), expected, strict=True):
        if item != wanted:
            differ = sorted(
                name for name in {*item, *wanted} if item.get(name) != wanted.get(name)
            )
            problems.append(f"substituted: {key_of(item)} differs in {differ}")
    if problems:
        raise Unauthorized(
            "the drops are not the approved ones:\n  " + "\n  ".join(problems)
        )
    return added


# --- Earlier drops -----------------------------------------------------------

CARRIED = re.compile(r"on policyengine-us [\d.]+[:;] (?P<why>.+)\. The engine gives ")
STILL = "the last recorded reason still applies: "
# What a rechecked entry may give as keeping a dropped answer out. It gives one.
GROUNDS = ("missing_fact", "defect_remains", "later_figure")
# What says a defect drop stays out for a fact the prompt leaves open, though the engine
# gives the record's other value.
INDETERMINATE = "indeterminate on the stated facts"
# What says the engine still has a new drop's defect though it moved the value.
DEFECT_REMAINS = "this engine still has the defect"
# What an earlier release said of an answer that rests on another defect. No entry says
# it now: the record's other value would be wrong too, and needs its ruling again.
FURTHER_DEFECT = "rests on a further engine defect"
# The phrases paper_results.py reads in a reason. Nobody may type one.
PAPER_READS = (INDETERMINATE, FURTHER_DEFECT, DEFECT_REMAINS)
# How an earlier release's note names a fact the prompt leaves out.
NOTED = re.compile(
    r"\bmoves under (?:the )?([^.;:()]+?)(?: reading)? \(unlisted input\)"
)
# Those notes name their sweeps. A published reason says the fact in words.
NOTED_FACTS = {
    "r23_ma_interest_source": "whether a Massachusetts bank paid the listed interest",
    "r25_niit_in_federal_output": (
        "whether this output includes the net investment income tax"
    ),
    "state income tax withheld": "how much state income tax the household had withheld",
}


def carried_reason(record: dict, earlier: str | None) -> str | None:
    """Why an earlier drop stands while its engine value has not changed: the
    reason the last upgrade gave, or what its record says is missing. An engine
    defect with no earlier reason needs a person: the engine may have fixed it."""
    match = CARRIED.search(earlier or "")
    if match:
        return match["why"].removeprefix(STILL)
    if record["reason_code"] == UNLISTED_INPUT:
        return recheck_reason(record, "missing_fact", record["unlisted_input"], False)
    if record["reason_code"] == LATER_LAW:
        return recheck_reason(record, "later_figure", record["published"], False)
    return None


def recheck_reason(record: dict, ground: str, words: str, fixed: bool) -> str:
    """The published reason a drop stays out, from the one ground that keeps it out.
    ``fixed`` says the engine gives a defect drop the record's other value."""
    words = words.strip().rstrip(".")
    if ground == "later_figure":
        return "the governing figure was published after the references were frozen"
    if ground == "defect_remains":
        return f"{DEFECT_REMAINS} ({words})"
    if record["reason_code"] == UNLISTED_INPUT:
        return f"the reference depends on something the prompt does not state ({words})"
    gives = "the engine gives the record's other value, and " if fixed else ""
    return f"{gives}the answer is {INDETERMINATE}: the prompt does not state {words}"


def named_grounds(record: dict, words: dict | None) -> dict[str, list[str]]:
    """What a drop's own files say can keep it out, by ground. ``words`` is this
    release's public_text.json entry for the drop, or None for an earlier release's."""
    code = record["reason_code"]
    if code == UNLISTED_INPUT:
        return {"missing_fact": [record["unlisted_input"]]}
    if code == LATER_LAW:
        return {"later_figure": [record["published"]]}
    if words is None:
        # A sweep with no words here is no ground, so a new one stops the build.
        noted = NOTED.findall(record.get("note", ""))
        facts = [NOTED_FACTS[name] for name in noted if name in NOTED_FACTS]
    else:
        facts = [words["unlisted_input"]] if "unlisted_input" in words else []
    return {"missing_fact": facts, "defect_remains": [record["defect"]]}


def ground_problem(
    record: dict,
    entry: dict,
    words: dict | None,
    value: float,
    engine: str,
    fixed: bool,
    was_fixed: bool = False,
) -> str | None:
    """Why a rechecked entry's ground can't keep its answer out, or None. The ground is
    one the drop's own files name, and the engine's value allows it: a defect the engine
    fixes keeps nothing out, and one it still has is no missing fact. ``was_fixed`` says
    the last engine already gave a defect drop its corrected value."""
    k = key_of(record)
    (ground,) = (name for name in GROUNDS if name in entry)
    if record["reason_code"] == ENGINE_DEFECT:
        if fixed and ground != "missing_fact":
            return (
                f"{k} was dropped for an engine defect, and {engine} gives its "
                f"corrected value, {value!r}. The defect is gone, so the rechecked "
                "entry has to give the missing_fact that still keeps the answer out"
            )
        if was_fixed and ground == "defect_remains":
            return (
                f"{k} was dropped for an engine defect the last engine had already "
                f"fixed, and {engine} gives {value!r}. The defect can't be what "
                "remains. Find out what moved the value first"
            )
        if not fixed and words is not None and ground != "defect_remains":
            return (
                f"{k} was dropped for an engine defect, and {engine} gives {value!r}, "
                f"neither the decided value nor the corrected "
                f"{record['alternative_value']!r}. If {engine} fixes the defect, "
                "correct the drop's other value and have it ruled on again. If it "
                "doesn't, the rechecked entry gives the defect_remains"
            )
    named = named_grounds(record, words)
    if ground not in named:
        return (
            f"{k} gives a {ground}, and a drop for {record['reason_code']} gives a "
            f"{' or a '.join(named)}"
        )
    if entry[ground] not in named[ground]:
        return (
            f"{k}: its {ground} is {entry[ground]!r}, and its record and "
            f"public_text.json name {named[ground]}"
        )
    return None


def shown(variable: str, value: float) -> str:
    return f"{value:g}" if is_flag(variable) else f"${value:,.2f}"


def rechecks(
    records: list[dict],
    published: set[Key],
    base_revision: dict,
    decided: dict[Key, float],
    previous: dict[Key, float],
    computed: dict[Key, float],
    engine: str,
    reviewed: list[dict],
    texts: dict[Key, dict],
) -> tuple[list[dict], list[str]]:
    """Each drop, earlier or this release's, whose engine value differs from the
    value it was decided on, with why it stays, and what stops the build.
    ``records`` are the drops' records, ``published`` the drops an earlier release
    made, ``previous`` the last engine's value for every output, and ``texts`` the
    public_text.json entry for each of this release's drops. Where the new engine gives
    the same value, the reason carries over. Where it doesn't, a person has to look
    first: rulings.json's rechecked entry gives the value they saw and the ground that
    keeps the answer out, and the reason is written from that ground."""
    problems: list[str] = []
    looked = listed(reviewed, "rulings.json rechecked", problems)
    before = {
        key_of(item): item["reason"]
        for item in base_revision.get("excluded_outputs_rechecked", [])
    }
    last = base_revision["engine_version"]
    entries = []
    for record in records:
        k = key_of(record)
        value, entry = computed[k], None
        if not same_to_the_cent(k[1], previous[k], value):
            entry = looked.pop(k, None)
            if entry is None or not same_to_the_cent(k[1], entry["value"], value):
                problems.append(
                    f"{k} is dropped, and its engine value went from "
                    f"{previous[k]!r} on {last} to {value!r}. Someone has to say why "
                    "it stays dropped (rulings.json rechecked: the value and one of "
                    f"{list(GROUNDS)})"
                )
                continue
        differs = not same_to_the_cent(k[1], decided[k], value)
        if k not in published and differs != (record["engine_version"] != engine):
            problems.append(
                f"{k} keeps {decided[k]!r}, and {engine} gives {value!r}. "
                "rulings.json's rechecked has to give that value to the cent, since it "
                "decides which engine the record names"
            )
            continue
        fixed = (
            differs
            and record["reason_code"] == ENGINE_DEFECT
            and same_to_the_cent(k[1], record["alternative_value"], value)
        )
        if entry is None:
            why = carried_reason(record, before.get(k))
            lead, since = f"Recomputed on {engine}; {STILL}", f"unchanged from {last}"
        else:
            words = None if k in published else texts[k]
            was_fixed = record["reason_code"] == ENGINE_DEFECT and same_to_the_cent(
                k[1], record["alternative_value"], previous[k]
            )
            wrong = ground_problem(
                record, entry, words, value, engine, fixed, was_fixed
            )
            if wrong:
                problems.append(wrong)
                continue
            (ground,) = (name for name in GROUNDS if name in entry)
            why = recheck_reason(record, ground, entry[ground], fixed)
            lead = f"Reviewed on {engine}: "
            since = f"from {shown(k[1], previous[k])} on {last}"
        if not differs:
            continue
        if why is None:
            problems.append(
                f"{k} was dropped for an engine defect, and its engine value "
                f"{value!r} isn't the decided {decided[k]!r}. Someone has to say why "
                "it stays dropped"
            )
            continue
        noted = k in published and "(unlisted input)" in record.get("note", "")
        if fixed and not (noted or INDETERMINATE in why or FURTHER_DEFECT in why):
            problems.append(
                f"{k} was dropped for an engine defect, and {engine} gives its "
                f"corrected value, {value!r}. The reason that carries over doesn't say "
                "what else keeps it out"
            )
            continue
        text = (
            f"{lead}{why}. The engine gives {shown(k[1], value)}, {since}, and the "
            f"record keeps its decided {shown(k[1], decided[k])}."
        )
        entries.append({"scenario_id": k[0], "variable": k[1], "reason": text})
    dropped = {key_of(record) for record in records}
    for k in sorted(looked):
        why = (
            "whose engine value didn't change"
            if k in dropped
            else "which this release doesn't drop"
        )
        problems.append(f"rulings.json rechecked names {k}, {why}")
    return entries, problems


# --- The actions -------------------------------------------------------------


def draft_actions(engine: str, previous_engine: str, day: str) -> dict:
    return {
        "engine": engine,
        "previous_engine": previous_engine,
        "date": datetime.date.fromisoformat(day).isoformat(),
        "draft": True,
    }


def date_problems(rulings: dict, last: str, day: str) -> list[str]:
    """The rulings behind a drop that aren't dated after ``last``, the last engine
    upgrade's day, and by ``day``. Readers of the sidecar place a drop by its date,
    so one dated on or before that upgrade would read as already made then."""
    used = {item.get("decision") for item in rulings.get("approved", [])}
    dates = {
        name: str(rulings["rulings"][name].get("date"))
        for name in sorted(used & set(rulings.get("rulings", {})))
    }
    return [
        f"ruling {name} is dated {dated}, not after {last} and by {day}"
        for name, dated in dates.items()
        if not last < dated <= day
    ]


def digit_problems(
    rulings: dict,
    base_values: dict[Key, float],
    base_records: list[dict],
    computed: dict[Key, float],
) -> list[str]:
    """Whether each scored answer that no ruling corrects gets the value that was
    approved, to the last digit: the one first_sweep gives, or else the base key's."""
    if "first_sweep" not in rulings:
        return []
    new, returned, corrected = (
        {key_of(item) for item in rulings[name]}
        for name in ("approved", "returned", "corrected")
    )
    dropped = {key_of(record) for record in base_records} - returned | new
    free = set(base_values) - dropped - corrected
    near = {key_of(i): i["value"] for i in rulings["first_sweep"]["within_a_cent"]}
    problems = []
    for k, value in near.items():
        if k not in free:
            problems.append(
                f"rulings.json's first_sweep names {k}, which isn't a scored answer "
                "without a correction"
            )
        elif moved(k[1], base_values[k], value):
            problems.append(
                f"rulings.json's first_sweep has {k} at {value!r}, more than a cent "
                f"from {base_values[k]!r}, so it needs a correction"
            )
    for k in sorted(free & set(computed)):
        approved = near.get(k, base_values[k])
        if computed[k] != approved:
            problems.append(
                f"{k} was approved at {approved!r}, the engine gives {computed[k]!r}, "
                "and no ruling corrects it"
            )
    return problems


def own_run_problems(
    inputs: Inputs, engine: str, computed: dict[Key, float]
) -> list[str]:
    """Where the accepted answers were worked out with the references' engine, its own
    run behind them and this sweep are one run, and give one amount."""
    if inputs.accepted.get("engine") != engine:
        return []
    return [
        f"{key_of(item)}: the engine behind the accepted answers is {engine}, and "
        f"engine_with_cents is {item['engine_with_cents']!r} where it gives "
        f"{computed[key_of(item)]!r}"
        for item in inputs.rulings["corrected"]
        if key_of(item) in computed
        and item["engine_with_cents"] != computed[key_of(item)]
    ]


def change_problems(
    inputs: Inputs,
    base_values: dict[Key, float],
    base_records: list[dict],
    computed: dict[Key, float],
    day: str,
) -> list[str]:
    """Whether the returned and the corrected outputs, and the ones with several
    answers, fit the board they start from, the engine's values and the build's day."""
    rulings, problems = inputs.rulings, []
    records = {key_of(record): record for record in base_records}
    returned = {key_of(item): item for item in rulings["returned"]}
    corrected = {key_of(item): item for item in rulings["corrected"]}
    several = accepted_outputs(inputs.accepted)
    dates = {name: ruling["date"] for name, ruling in rulings["rulings"].items()}
    for line in rulings["outputs"]:
        if line["decision"] is not None and dates[line["decision"]] > day:
            problems.append(
                f"{key_of(line)} is {line['now']!r} by {line['decision']}, dated "
                f"{dates[line['decision']]}, after {day}"
            )
    for k, item in returned.items():
        dated = dates[item["decision"]]
        if k not in records:
            problems.append(f"{k} is returned, and the board doesn't drop it")
        elif not records[k]["decided_on"] <= dated <= day:
            problems.append(
                f"{k} is returned by {item['decision']}, dated {dated}, not between "
                f"{records[k]['decided_on']}, when it was dropped, and {day}"
            )
        elif k not in corrected and moved(k[1], base_values[k], computed[k]):
            problems.append(
                f"{k} is returned, its reference is {base_values[k]!r}, and the engine "
                f"gives {computed[k]!r}. rulings.json's corrected has to say which "
                "value it takes, the published one included"
            )
    for name, items in (("corrected", corrected), ("in the readings record", several)):
        for k in sorted(set(items) - set(base_values)):
            problems.append(f"{k} is {name}, and it is not an output of the key")
        for k in sorted(set(items) & set(records) - set(returned)):
            problems.append(f"{k} is {name} and dropped")
    for k, item in corrected.items():
        if k not in base_values or k not in computed:
            continue
        if dates[item["decision"]] > day:
            problems.append(
                f"{k} is corrected by {item['decision']}, dated "
                f"{dates[item['decision']]}, after {day}"
            )
        if item["old"] != base_values[k]:
            problems.append(
                f"stale correction: {k} starts from {item['old']!r}, and the key is "
                f"{base_values[k]!r}"
            )
        gives = item.get("engine_value", item["new"])
        if not same_to_the_cent(k[1], gives, computed[k]):
            problems.append(
                f"stale correction: {k} says the engine gives {gives!r}, and it gives "
                f"{computed[k]!r}"
            )
        else:
            problems += source_problems(k, item, computed[k])
        if item["new"] == computed[k] and not moved(k[1], item["old"], item["new"]):
            does = "keeps" if keeps_value(item) else "is corrected by a cent or less to"
            problems.append(
                f"{k} {does} the engine's own value, so it needs no correction"
            )
    households = {h["scenario_id"]: h for h in inputs.accepted["households"]}
    for k, first in several.items():
        if k in computed:
            source = "its correction" if k in corrected else "the engine"
            # The build's last check compares the numbers to the last bit. The same
            # comparison here comes before the long sweep.
            value = float(corrected[k]["new"] if k in corrected else computed[k])
            if first != value:
                problems.append(
                    f"{k}: the readings record's first row gives {first!r}, and "
                    f"{source} {value!r}"
                )
            problems += [
                f"{k}: the readings record's {problem}"
                for problem in rows_in_other_digits(households[k[0]], k[1], value)
            ]
    return problems + digit_problems(rulings, base_values, base_records, computed)


def final_actions(
    inputs: Inputs,
    list_raw: bytes,
    facts: ReleaseFacts,
    day: str,
    *,
    base_values: dict[Key, float],
    base_records: list[dict],
    base_revision: dict,
    previous: dict[Key, float],
    computed: dict[Key, float],
) -> dict:
    """What the builder applies, a function of the files and the engine's values
    alone. The builder calls this again and refuses any other actions file."""
    problems = ruling_problems(inputs, facts) or list_problems(list_raw, inputs, facts)
    if set(computed) != set(base_values) or set(previous) != set(base_values):
        problems.append("the engine sweeps and the key cover different outputs")
    if not base_revision["date"] < day <= facts.snapshot_date:
        problems.append(
            f"the build's day {day} must fall after {base_revision['date']}, the last "
            f"upgrade's, and by {facts.snapshot_date}, the release's"
        )
    problems += date_problems(inputs.rulings, base_revision["date"], day)
    if problems:
        raise Unauthorized("refusing the drops:\n  " + "\n  ".join(problems))
    problems = change_problems(inputs, base_values, base_records, computed, day)
    problems += own_run_problems(inputs, facts.engine, computed)
    if problems:
        raise Unauthorized("refusing the changes:\n  " + "\n  ".join(problems))
    published = {key_of(item): item for item in base_records}
    returned = [
        {
            **{name: item[name] for name in ("scenario_id", "variable")},
            **{name: item[name] for name in ("because", "decision")},
            "record": published[key_of(item)],
        }
        for item in inputs.rulings["returned"]
    ]
    left = set(published) - {key_of(item) for item in returned}
    records = approved_records(inputs, base_values, set(published), facts)
    again, problems = rechecks(
        [*(item for item in base_records if key_of(item) in left), *records],
        left,
        base_revision,
        base_values,
        previous,
        computed,
        facts.engine,
        inputs.rulings["rechecked"],
        {key_of(e): wording(e, inputs, facts)[0] for e in inputs.drops["drops"]},
    )
    if problems:
        raise Unauthorized("refusing the build:\n  " + "\n  ".join(problems))
    return {
        **draft_actions(facts.engine, base_revision["engine_version"], day),
        "draft": False,
        "rehearsal": facts.rehearsal,
        "list_sha256": facts.list_sha256,
        "decisions_sha256": inputs.sha256["rulings.json"],
        "evidence_sha256": inputs.sha256["drops.json"],
        "public_text_sha256": inputs.sha256["public_text.json"],
        "readings_sha256": inputs.sha256["readings.json"],
        "alternative_values_sha256": inputs.sha256[VALUES_NAME],
        "reference_readings_sha256": inputs.sha256[ACCEPTED_NAME],
        "ruled_exclusions": records,
        "excluded_rechecked": again,
        "returned_exclusions": returned,
        "corrected": [for_builder(item) for item in inputs.rulings["corrected"]],
        "rule": inputs.rulings["rule"],
    }


def read_grid(path: Path) -> dict[Key, float]:
    """A sweep's computed.csv, by output."""
    return grid_values(Path(path).read_bytes(), path)


def grid_values(raw: bytes, name) -> dict[Key, float]:
    """The values in a computed.csv's bytes, so the bytes that are hashed are the ones
    that are read."""
    values: dict[Key, float] = {}
    for row in csv.DictReader(io.StringIO(raw.decode(), newline="")):
        k = key_of(row)
        if k in values:
            raise Unauthorized(f"{name} lists {k} twice")
        values[k] = float(row["recomputed"])
    return values


def load_builder():
    """build_references_upgrade.py beside this file."""
    path = HERE / "build_references_upgrade.py"
    spec = importlib.util.spec_from_file_location("references_builder", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def write_new(path: Path, text: str) -> None:
    """Write a file that must not exist yet, so no decided file is overwritten."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as sink:
        sink.write(text)
    print(f"wrote {path}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    steps = parser.add_subparsers(dest="step", required=True)
    steps.add_parser("hashes")
    draft = steps.add_parser("draft")
    draft.add_argument("--engine")
    final = steps.add_parser("final")
    final.add_argument("--draft", type=Path, required=True)
    final.add_argument("--list", type=Path, required=True)
    for step in (draft, final):
        step.add_argument("--date", required=True)
        step.add_argument("--into", type=Path, default=AUDIT)
    verify = steps.add_parser("verify")
    verify.add_argument("--build", type=Path, required=True)
    verify.add_argument("--list", type=Path)
    args = parser.parse_args(argv)

    facts = load_release_facts(FACTS_PATH)
    if args.step == "hashes":
        held, _ = read_input("drops.json")
        refuse_marks(held, "drops.json", facts)
        for entry in held["drops"]:
            print(evidence_hash(entry), *key_of(entry))
        return
    builder = load_builder()
    base = builder.load_base()
    if args.step == "draft":
        engine = f"policyengine-us {args.engine}" if args.engine else facts.engine
        actions = draft_actions(engine, builder.previous_engine(base.meta), args.date)
        write_new(args.into / "draft_actions.json", dump(actions))
        return
    inputs = read_inputs()
    if args.step == "final":
        draft = args.draft.read_bytes()
        same_sweep(inputs.rulings, args.draft, sha256_bytes(draft))
        recorded_sweep(inputs.rulings, args.into)
        actions = final_actions(
            inputs,
            args.list.read_bytes(),
            facts,
            args.date,
            **builder.key_context(base),
            computed=grid_values(draft, args.draft),
        )
        write_new(args.into / "final_actions.json", dump(actions))
        print(
            f"{len(actions['ruled_exclusions'])} new drops, "
            f"{len(actions['excluded_rechecked'])} drops with another engine value, "
            f"{len(actions['returned_exclusions'])} drops back in the score, "
            f"{len(actions['corrected'])} corrected references"
        )
    else:
        if args.list:
            problems = list_problems(args.list.read_bytes(), inputs, facts)
            if problems:
                raise Unauthorized("\n  ".join(problems))
        if input_bytes(ACCEPTED_NAME, args.build) != inputs.accepted_raw:
            raise Unauthorized(f"{args.build / ACCEPTED_NAME} isn't this folder's")
        built_grid = args.build / "computed.csv"
        same_sweep(inputs.rulings, built_grid, sha256_bytes(built_grid.read_bytes()))
        built = parse(
            (args.build / "reference_exclusions.json").read_bytes(),
            "reference_exclusions.json",
        )
        added = release_drops(
            built["exclusions"], base.exclusions["exclusions"], facts, inputs
        )
        print(
            f"{len(added)} new drops and {len(inputs.rulings['returned'])} back in the "
            "score, each approved as built"
        )


if __name__ == "__main__":
    main()
