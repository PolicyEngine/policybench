"""Carry the reference explanations to a build's values.

An explanation states its output's reference value. This rewrites the rows of the
outputs the build's last revision changed and keeps every other row's bytes. An
explanation that already states the new value to the cent, and not the old one, keeps
its words and takes the new value and trace length. Any other changed output needs a
new text, in the wording of the release's spec or in --hand-corrected, a JSON object
{"scenario_id|variable": text}. Nothing here calls a model.

The spec (docs/claude56/spec.json) has the approved text of each published explanation
the release corrects, whether or not its value changed. They go in first, as in the
release's driver, so none of them needs a place in --hand-corrected.

A new text opens with a sentence that gives its answer, in one of the forms openings()
lists, so that it can be read against the value: "The answer is $1,200.00." always will
do. A sentence in another form is refused. What follows it is for a reader to check.

A text may have to name the old value too, as one of several accepted answers, and a
yes/no answer that flips has no amount to look for. Give either as {"text": ...,
"states": ...}, where states says what the text answers (states_value).

A dropped output keeps its explanation: its value did not change. So does one whose
published value a ruling keeps against the engine's, unless it gets a new text here:
its explanation is about the published value, and the build's trace is not.

  narratives_upgrade.py --references <build out-dir> \\
      --explanations annotations/<run>/us_case_reference_explanations.csv \\
      --out <csv> [--hand-corrected <json>]
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_builder():
    path = HERE / "build_references_upgrade.py"
    spec = importlib.util.spec_from_file_location("references_for_narratives", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


builder = load_builder()
Refusal = builder.Refusal
key_of = builder.key_of

# The builder has put the checkout first.
from policybench.cents import to_cents  # noqa: E402

SPEC = builder.ROOT / "docs/claude56/spec.json"
FIELDS = [
    "country",
    "scenario_id",
    "variable",
    "reference_value",
    "trace_lines",
    "explanation",
    "error",
]
# A dollar amount as a narrative writes it, whole and with its sign: "$1,916.61", "$0",
# "-$12.50". Part of a longer figure ("$265" in "$265k" or "$1.5 million") is none.
# The hyphen of a range ("$300-$400") is no sign.
AMOUNT = (
    r"(?P<amount>(?P<minus>(?<![\w)])[-\u2212])?"
    r"\$\s?(?P<number>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    r"(?![\w%]|[.,]\d|\s(?i:hundred|thousand|million|billion|trillion)\b))"
)
DOLLARS = re.compile(AMOUNT)

# The parts of the sentences that may open a new explanation (openings).
STATE = r"(?!Federal\b)[A-Z][a-z]+(?: [A-Z][a-z]+)*"
YEAR = r"(?: in 2026)?"
WHOM = (
    rf"(?: for this (?:{STATE} )?(?:household|filer|couple|head of household)"
    r"(?: with (?:one|two|three|four|five|six) (?:child|children|dependents?))?)?"
)
ASIDE = (
    rf"(?:, all of it the {STATE}"
    r"|, in policyengine-us \d+\.\d+\.\d+, the version behind this answer)?"
)
AMOUNT_NAMES = {
    "federal_income_tax_before_refundable_credits": (
        "federal income tax before refundable credits"
    ),
    "federal_refundable_credits": "federal refundable credits",
    "local_income_tax": "local income tax",
    "payroll_tax": "payroll tax",
    "self_employment_tax": "self-employment tax",
    "snap": "SNAP benefits?",
    "ssi": "federal SSI benefits?",
    "state_income_tax_before_refundable_credits": (
        f"(?:state|{STATE}) income tax before refundable credits"
    ),
    "state_refundable_credits": f"(?:state|{STATE}) refundable credits",
    "tanf": "TANF benefits?",
}
PROGRAMS = {
    "chip": "CHIP",
    "early_head_start": "Early Head Start",
    "head_start": "Head Start",
    "medicaid": "Medicaid",
    "medicare": "Medicare",
    "wic": "WIC",
}
MEALS = {
    "free_school_meals_eligible": "free school meals",
    "reduced_price_school_meals_eligible": "reduced-price school meals",
}
PERSON = re.compile(
    rf"(head|spouse|child|dependent)(\d*)_({'|'.join(PROGRAMS)})_eligible"
)


def dollars(found: re.Match) -> float:
    return float(found["number"].replace(",", "")) * (-1 if found["minus"] else 1)


def amounts_in(text: str) -> list[float]:
    """Every dollar amount in ``text``. A bare number is none: for a $0 reference,
    "2026" states nothing."""
    return [dollars(found) for found in DOLLARS.finditer(text)]


def to_the_cent(amount: float, value: float) -> bool:
    """Whether a text's amount is ``value`` rounded to the cent, as the release rounds
    everywhere: half a cent goes up, so $100.005 is $100.01 and never $100.00."""
    return to_cents(amount) == to_cents(value)


def gives(text: str, value: float) -> bool:
    """Whether some amount in ``text`` is ``value`` to the cent."""
    return any(to_the_cent(amount, value) for amount in amounts_in(text))


def yes_or_no(variable: str) -> list[tuple[str, int]]:
    """The sentences that say yes (1) or no (0) for a yes/no output. Each names the
    person and the program the output is about. A no holds for the whole program, so it
    names no single way of qualifying."""
    if meals := MEALS.get(variable):
        home = f"this (?:{STATE} )?household"
        said = [
            (f"{home} (?:is eligible for|gets) {meals}", 1),
            (f"{home} (?:is not eligible for|gets no) {meals}", 0),
            (f"nobody in this household is eligible for {meals}", 0),
        ]
    elif person := PERSON.fullmatch(variable):
        who, number, program = person.groups()
        whose = f"{who} {number}" if number else f"the {who}"
        if who == "head":
            whose += "(?: of household)?"
        name, place = PROGRAMS[program], f"(?: in {STATE})?"
        route = "(?: through the [a-z-]+(?: [a-z-]+)* category)?"
        said = [
            (f"{whose} is eligible for {name}{place}{route}", 1),
            (f"{whose} is not eligible for {name}{place}", 0),
        ]
    else:
        said = []
    return [(f"PolicyEngine determined that {words}{YEAR}", x) for words, x in said]


@lru_cache(maxsize=None)
def openings(variable: str) -> tuple[tuple[re.Pattern, int | None], ...]:
    """The sentences that may open a new explanation of this output. Each gives the
    answer and nothing that could take it back: yes (1), no (0), or None for the
    amount it holds."""
    answer = "[Tt]he (?:corrected )?answer is"
    said: list[tuple[str, int | None]]
    if builder.drops.is_flag(variable):
        said = [(f"{answer} yes", 1), (f"{answer} no", 0), *yes_or_no(variable)]
    else:
        said = [(f"{answer} {AMOUNT}", None)]
        if name := AMOUNT_NAMES.get(variable):
            start, end = "PolicyEngine (?:calculated|gave)", f"{WHOM}{YEAR}{ASIDE}"
            said += [
                (f"{start} (?:an? )?{name} of {AMOUNT}{end}", None),
                (f"{start} {AMOUNT} of {name}{end}", None),
            ]
    # A rehearsal's made-up texts say what they are.
    mark = f"(?:{builder.drops.STAND_IN}: )?" if builder.FACTS.rehearsal else ""
    first = {1: r"(?:Yes\. )?", 0: r"(?:No\. )?", None: ""}
    return tuple(
        (re.compile(rf"{mark}{first[side]}{words}\.(?=\s|$)"), side)
        for words, side in said
    )


def opening_answer(text: str, variable: str) -> tuple[float, tuple[int, int]] | None:
    """What a text's opening sentence answers, and where in the text it does: the whole
    sentence, or its amount. None for a sentence in no form of ``openings``. It can't
    be read, so nothing is taken from it."""
    for form, side in openings(variable):
        if found := form.match(text):
            if side is None:
                return dollars(found), found.span("amount")
            return float(side), found.span()
    return None


def opens_with(text: str, variable: str, value: float) -> bool:
    """Whether a text's opening sentence can be read, and answers ``value``."""
    said = opening_answer(text, variable)
    return said is not None and to_the_cent(said[0], value)


def answer_sentence(variable: str, value: float) -> str:
    """The plainest opening sentence that gives ``value``."""
    if builder.drops.is_flag(variable):
        return f"The answer is {'yes' if value else 'no'}."
    cents = to_cents(value)
    return f"The answer is {'-' if cents < 0 else ''}${abs(cents):,.2f}."


def states_value(text: str, variable: str, value: float, states: object) -> bool:
    """Whether a new text's answer is ``value``. Its opening sentence has to give it,
    and so has ``states``, where whoever writes the text says what it answers.

    For an amount, ``states`` is the text's own words for its answer. They stand in
    the text once and hold one dollar amount, whole: the opening sentence's. For a
    yes/no output it is 0 or 1."""
    if not opens_with(text, variable, value):
        return False
    if builder.drops.is_flag(variable):
        return type(states) is int and states == value
    if not isinstance(states, str) or text.count(states) != 1:
        return False
    start = text.index(states)
    end = start + len(states)
    held = [
        found.span()
        for found in DOLLARS.finditer(text)
        if found.start() < end and found.end() > start
    ]
    _, amount = opening_answer(text, variable)
    return held == [amount] and start <= amount[0] and amount[1] <= end


def still_states(text: str, value: float, before: float) -> bool:
    """Whether a text that keeps its words through a move of a cent is still right: it
    gives the new value, and nowhere the old one."""
    same = to_cents(value) == to_cents(before)
    return gives(text, value) and (same or not gives(text, before))


def parse_rows(text: str) -> tuple[str, list[tuple[list[str], str]]]:
    """The header line and each record with its raw text."""
    lines = builder.physical_lines(text)
    reader = csv.reader(iter(lines))
    records, used = [], 0
    for fields in reader:
        records.append((fields, "".join(lines[used : reader.line_num])))
        used = reader.line_num
    (header, header_raw), body = records[0], records[1:]
    if header != FIELDS:
        raise Refusal(f"unexpected explanations header {header}")
    return header_raw, body


def changed_outputs(references: Path) -> list[dict]:
    """The outputs the build's last revision changed, once that revision is
    release.json's upgrade."""
    meta = json.loads((references / "reference_outputs.csv.meta.json").read_text())
    revision = builder.last_upgrade(meta)
    if revision["engine_version"] != builder.FACTS.engine:
        raise Refusal(
            f"{references} is on {revision['engine_version']}, and release.json names "
            f"{builder.FACTS.engine}"
        )
    with (references / "reference_outputs.csv").open(newline="") as stream:
        built = {key_of(row): float(row["value"]) for row in csv.DictReader(stream)}
    astray = [
        key_of(item)
        for item in revision["changed"]
        if built.get(key_of(item)) != float(item["regenerated"])
    ]
    if astray:
        raise Refusal(f"the last revision and the build's values differ on {astray}")
    return revision["changed"]


def words_fit(
    k: tuple[str, str], hand, words: str, value: float, before: float
) -> bool:
    """Whether a changed output's text is right about its new value. A new text has to
    open with it. Published words that are kept don't: many open in other forms."""
    if isinstance(hand, dict):
        return set(hand) == {"text", "states"} and states_value(
            words, k[1], value, hand["states"]
        )
    if builder.drops.is_flag(k[1]) or not still_states(words, value, before):
        return False
    return hand is None or opens_with(words, k[1], value)


def spec_wording() -> list[dict]:
    """The spec's corrected explanations. One still to be written stops a release, and a
    rehearsal keeps the published text."""
    drops, facts = builder.drops, builder.FACTS
    items = drops.parse(SPEC.read_bytes(), SPEC.name)["wording"]
    drops.refuse_marks(items, f"{SPEC.name}'s wording", facts)
    ready = [
        item
        for item in items
        if drops.is_text(item["new"]) and not drops.PLACEHOLDER.search(item["new"])
    ]
    if len(ready) < len(items) and not facts.rehearsal:
        raise Refusal(f"{SPEC.name}'s wording has a text nobody has written yet")
    return ready


def correct(
    text: str, wording: list[dict], changed: list[dict], hand_corrected: dict
) -> tuple[str, frozenset[str]]:
    """The explanations with each text of ``wording`` in place of the published one it
    names, and which of the changed outputs now have one (carry's ``written``). Each has
    to state its output's value in the build."""
    items = {key_of(item): item for item in wording}
    moved = {key_of(item): float(item["regenerated"]) for item in changed}
    header_raw, body = parse_rows(text)
    parts, seen, problems = [header_raw], set(), []
    for fields, raw in body:
        k, name = (fields[1], fields[2]), "|".join(fields[1:3])
        if k not in items:
            parts.append(raw)
            continue
        seen.add(k)
        item, value = items[k], moved.get(k, float(fields[3]))
        hand = hand_corrected.get(name, item["new"])
        if builder.sha256_bytes(fields[5].encode()) != item["old_sha256"]:
            problems.append(f"{name}: it replaces a text the base release doesn't hold")
        if not states_value(item["new"], k[1], value, item.get("states")):
            shown = builder.drops.shown(k[1], value)
            problems.append(f"{name}: it doesn't state {shown} first and in 'states'")
        if (hand.get("text") if isinstance(hand, dict) else hand) != item["new"]:
            problems.append(f"{name}: --hand-corrected gives another text")
        line = builder.format_row([*fields[:5], item["new"], *fields[6:]])
        parts.append(line if raw.endswith("\n") else line.removesuffix("\n"))
    problems += [f"{'|'.join(k)} has no explanation" for k in sorted(set(items) - seen)]
    if len(items) < len(wording):
        problems.append("an output is listed twice")
    if problems:
        raise Refusal(f"refusing {SPEC.name}'s wording:\n  " + "\n  ".join(problems))
    return "".join(parts), frozenset("|".join(k) for k in items.keys() & moved.keys())


def carry(
    text: str,
    changed: list[dict],
    traces: dict,
    hand_corrected: dict,
    written: frozenset[str] = frozenset(),
) -> tuple[str, list[str]]:
    """The explanations with each changed output's row rewritten, and the outputs
    whose words are new. An output that kept its value keeps its row, unless its words
    are new. ``written`` names the changed outputs whose row in ``text``
    already has a new text that the caller held to its value. Refuses before writing
    any row."""
    header_raw, body = parse_rows(text)
    rows: dict[tuple[str, str], list[str]] = {}
    for fields, _ in body:
        k = (fields[1], fields[2])
        if k in rows:
            raise Refusal(f"the explanations list {k} twice")
        rows[k] = fields
    names = {"|".join(key_of(item)) for item in changed}
    new = {*hand_corrected, *written}
    unused = sorted(new - names)
    if unused:
        raise Refusal(f"new texts for outputs the build did not change: {unused}")
    rewritten, problems = {}, []
    for item in changed:
        k, name = key_of(item), "|".join(key_of(item))
        if k not in rows:
            problems.append(f"{name} has no explanation")
            continue
        hand = hand_corrected.get(name)
        words = hand.get("text", "") if isinstance(hand, dict) else hand
        if hand is None:
            words = rows[k][5]
        value, trace = float(item["regenerated"]), traces.get(name, {}).get("trace")
        before = float(rows[k][3])
        if item.get("previous") == item["regenerated"] and name not in new:
            continue
        if name not in written and not words_fit(k, hand, words, value, before):
            shown = builder.drops.shown
            problems.append(
                f"{name}: the explanation doesn't state {shown(k[1], value)}, or still "
                f"states {shown(k[1], before)}; give its text in --hand-corrected, "
                f"with its answer first ({answer_sentence(k[1], value)!r}, say)"
            )
        if not trace:
            problems.append(f"{name}: the build has no trace")
            continue
        rewritten[k] = [
            rows[k][0],
            *k,
            repr(value),
            str(len(trace.splitlines())),
            words,
            "",
        ]
    if problems:
        raise Refusal("refusing the explanations:\n  " + "\n  ".join(problems))
    parts = [header_raw]
    for fields, raw in body:
        row = rewritten.get((fields[1], fields[2]))
        if row is None:
            parts.append(raw)
        else:
            line = builder.format_row(row)
            parts.append(line if raw.endswith("\n") else line.removesuffix("\n"))
    return "".join(parts), sorted(new)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--references", type=Path, required=True)
    parser.add_argument("--explanations", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--hand-corrected", type=Path)
    args = parser.parse_args(argv)
    raw = args.explanations.read_bytes()
    if builder.sha256_bytes(raw) != builder.load_base().explanations_sha256:
        raise Refusal(f"{args.explanations} isn't the base release's")
    hand = (
        builder.drops.parse(args.hand_corrected.read_bytes(), args.hand_corrected.name)
        if args.hand_corrected
        else {}
    )
    changed = changed_outputs(args.references)
    traces = json.loads((args.references / "reference_traces.json").read_text())
    text, written = correct(raw.decode(), spec_wording(), changed, hand)
    text, new = carry(text, changed, traces, hand, written)
    args.out.write_bytes(text.encode())
    print(
        f"{len(changed)} changed outputs, {len(new)} of them with new words "
        f"-> {args.out}"
    )


if __name__ == "__main__":
    main()
