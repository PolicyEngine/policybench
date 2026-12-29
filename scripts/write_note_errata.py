"""Write docs/claude56/judge_note_errata/ from app/src/judgeNoteErrata.json.

The JSON holds the corrections to the judge's notes that turned up after release
dashboard-data-20261229. The site shows them under the notes. These pages list them
all: an index, and one page for each group of households, because GitHub doesn't
display a file as long as the whole list. With --check, the script writes nothing and
fails if the pages aren't what the JSON gives, or if an entry doesn't fit the
published texts.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ERRATA = ROOT / "app/src/judgeNoteErrata.json"
PAGES = ROOT / "docs/claude56/judge_note_errata"
MODEL_META = ROOT / "app/src/modelMeta.ts"
ANNOTATIONS = ROOT / "annotations/us_full_run_20260612_policyengine_4_16_1_populace"
KEYS = {"scenarioId", "variable", "published", "corrected", "reason"}
# The first household number of each page.
STARTS = (0, 30, 60, 90)

INTRO = """\
# Corrections to the judge's notes in {release}

For each question that a model got wrong, an AI judge wrote a short note on the \
question and one on each wrong answer. Claude Opus 5.5 wrote the notes on the 260 \
questions that this release judged again. The other notes come from earlier releases, \
and GPT-5.6 Sol, Claude Opus 5 and Claude Opus 5.5 wrote them.

GPT-6.3 Astra read all 11,270 of these notes and listed sentences that are false or \
easy to misread. It read 1,012 of them before the release, and what it found there is \
already corrected in the published notes. It read the 2,605 notes from earlier \
releases twice, the second time beside the values that PolicyEngine calculates for \
this release, because some of those notes still had amounts from older versions of \
PolicyEngine. AI agents that run on Claude Opus 5.6 checked each finding against the \
models' own answers, the answers that count and PolicyEngine's values, and wrote the \
corrections. Some false sentences may be left.

The {entries:,} corrections cover {notes:,} notes on {households} households. No score \
changes, because notes aren't part of the scoring. The notes stay as published until \
the next data release. On policybench.org, a correction to the note on a model's \
answer also shows under that note.

## The corrections

| Households | Notes corrected | Corrections |
| --- | ---: | ---: |
{table}

## Wording that recurs

Three loose wordings recur in many notes, and we don't list every case:

- **Medicare before 65:** some notes name ALS as a route of its own. ALS counts only \
together with Social Security disability benefits; it removes the 24-month wait. \
End-stage renal disease is a route of its own.
- **The 2026 standard deduction:** some notes say that the 2025 tax law, OBBBA, made \
the \\$16,100 deduction (\\$32,200 for a couple) permanent. The higher deduction is \
permanent, and those are its amounts for 2026.
- **"She" and "he":** about 20 notes call a household member "she" or "he". The \
prompts don't state anyone's sex or gender.

## Wrong counts in the reasons for earlier corrections

Some notes were already corrected before the release, and \
[us_wording-amendments.json]({amendments}) gives a reason for each correction. GPT-6.3 \
Astra recounted the 336 reasons of this release that say how many models did \
something. {reasons} of them had something wrong. The notes don't change because of \
it.
"""


def published_notes(folder: Path = ANNOTATIONS) -> dict[tuple[str, str, str], str]:
    """Each published note by household, question and model ("" for the question's)."""
    csv.field_size_limit(10**9)
    notes = {}
    with (folder / "us_audit_row_annotations.csv").open(newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["scenario_id"], row["variable"], row["model"])
            notes[key] = row["annotation"]
    with (folder / "us_case_notes.csv").open(newline="") as handle:
        for row in csv.DictReader(handle):
            notes[(row["scenario_id"], row["variable"], "")] = row["case_annotation"]
    return notes


def published_reasons(folder: Path = ANNOTATIONS) -> set[tuple[str, str]]:
    """The reasons given for corrections made before the release, by question."""
    amendments = json.loads((folder / "us_wording-amendments.json").read_text())
    return {(row["case_id"], row["reason"]) for row in amendments["amendments"]}


def entry_key(entry: dict) -> tuple[str, str, str]:
    return entry["scenarioId"], entry["variable"], entry.get("model", "")


def problems(entries: list[dict], notes: dict[tuple[str, str, str], str]) -> list[str]:
    """Everything that keeps an entry from being shown or read as it should be."""
    found = []
    spans: dict[tuple[str, str, str], list[tuple[int, int]]] = {}
    for number, entry in enumerate(entries):
        key = entry_key(entry)
        where = f"entry {number} ({' '.join(key).strip()})"
        if set(entry) - {"model"} != KEYS or entry.get("model") == "":
            found.append(f"{where}: its fields are {sorted(entry)}")
            continue
        note = notes.get(key)
        if note is None:
            found.append(f"{where}: there is no such note")
            continue
        published, corrected = entry["published"], entry["corrected"]
        if not published or note.count(published) != 1:
            count = note.count(published) if published else 0
            found.append(f"{where}: the note has the published words {count} times")
            continue
        start = note.index(published)
        end = start + len(published)
        if any(start < b and a < end for a, b in spans.get(key, [])):
            found.append(f"{where}: it overlaps another entry on the same note")
        spans.setdefault(key, []).append((start, end))
        if published == corrected:
            found.append(f"{where}: it changes nothing")
        if not entry["reason"].endswith("."):
            found.append(f"{where}: its reason isn't a sentence")
        for field in ("corrected", "reason"):
            if entry[field] != entry[field].strip() or "\n" in entry[field]:
                found.append(f"{where}: its {field} has stray whitespace")
    order = [entry_key(entry) for entry in entries]
    if order != sorted(order):
        found.append("the entries aren't sorted by household, question and model")
    return found


def reason_problems(reasons: list[dict], published: set[tuple[str, str]]) -> list[str]:
    """The corrected reasons that don't quote a published one."""
    return [
        f"reason {number}: {entry['scenarioId']} {entry['variable']} has no such reason"
        for number, entry in enumerate(reasons)
        if (f"us__{entry['scenarioId']}__{entry['variable']}", entry["published"])
        not in published
    ]


def model_labels(path: Path = MODEL_META) -> dict[str, str]:
    block = path.read_text().split("MODEL_LABELS", 1)[1].split("};", 1)[0]
    return dict(re.findall(r'^\s*"?([\w.-]+)"?:\s*"([^"\n]+)"', block, re.M))


def escape(text: str) -> str:
    """Markdown that shows the text as it is."""
    return re.sub(r"([\\`*_\[\]<>~$|])", r"\\\1", text)


def household(entry: dict) -> int:
    return int(entry["scenarioId"].removeprefix("scenario_"))


def change(entry: dict) -> list[str]:
    """One correction as three points."""
    right = f"Should read: “{escape(entry['corrected'])}”"
    return [
        "",
        f"- Published: “{escape(entry['published'])}”",
        f"- {right if entry['corrected'] else 'Should be left out.'}",
        f"- Why: {escape(entry['reason'])}",
    ]


def render_group(entries: list[dict], labels: dict[str, str], title: str) -> str:
    """The page of one group of households."""
    lines = [f"# Corrections to the judge's notes: {title}", ""]
    lines += ["[What these corrections are, and the other households](README.md)"]
    last: tuple[str, ...] = ()
    for entry in entries:
        scenario, variable, model = entry_key(entry)
        if (scenario,) != last[:1]:
            lines += ["", f"## Household {scenario.removeprefix('scenario_')}"]
        if (scenario, variable) != last[:2]:
            lines += ["", f"### `{variable}`"]
        if (scenario, variable, model) != last:
            answer = f"Note on {labels[model]}'s answer" if model else ""
            lines += ["", f"**{answer or 'Note on the question'}**"]
        last = (scenario, variable, model)
        lines += change(entry)
    return "\n".join(lines) + "\n"


def render(errata: dict, labels: dict[str, str]) -> dict[str, str]:
    """Each page's text, by file name."""
    entries, reasons = errata["entries"], errata["reasons"]
    pages, table = {}, []
    ends = [start - 1 for start in STARTS[1:]] + [max(map(household, entries))]
    for start, end in zip(STARTS, ends):
        group = [entry for entry in entries if start <= household(entry) <= end]
        if not group:
            continue
        title = f"households {start:03d} to {end:03d}"
        name = f"households_{start:03d}_{end:03d}.md"
        pages[name] = render_group(group, labels, title)
        notes = len({entry_key(entry) for entry in group})
        table.append(
            f"| [{start:03d} to {end:03d}]({name}) | {notes:,} | {len(group):,} |"
        )
    amendments = (ANNOTATIONS / "us_wording-amendments.json").relative_to(ROOT)
    index = INTRO.format(
        release=errata["release"],
        entries=len(entries),
        notes=len({entry_key(entry) for entry in entries}),
        households=len({entry["scenarioId"] for entry in entries}),
        table="\n".join(table),
        amendments=f"../../../{amendments}",
        reasons=len(reasons),
    )
    for entry in reasons:
        index += f"\n**Household {household(entry):03d}, `{entry['variable']}`**\n"
        index += "\n".join(change(entry)) + "\n"
    return {"README.md": index, **pages}


def main(argv: list[str]) -> int:
    errata = json.loads(ERRATA.read_text())
    found = problems(errata["entries"], published_notes())
    found += reason_problems(errata["reasons"], published_reasons())
    pages = render(errata, model_labels())
    if argv == ["--check"]:
        there = {path.name: path.read_text() for path in PAGES.glob("*")}
        if there != pages:
            found.append(f"{PAGES.relative_to(ROOT)} isn't what the JSON gives")
    elif argv:
        found = [f"unknown arguments {argv}"]
    elif not found:
        PAGES.mkdir(exist_ok=True)
        for name, text in pages.items():
            (PAGES / name).write_text(text)
    for line in found:
        print(line, file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
