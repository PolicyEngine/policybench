"""Write the list of the facts that prompts leave open, three times, from one file.

    python scripts/make_open_facts.py [--check]

``docs/open_facts.json`` holds every word. From it come ``docs/open_facts.md``, the page
on GitHub, ``paper/_open_facts.qmd``, which ``paper/index.qmd`` includes as Appendix B,
and ``app/src/openFacts.json``, which the site's page at /ambiguities shows. Change the
JSON file and run this again: ``--check`` writes nothing and fails if any of the three
is another one, and so does ``tests/test_open_facts.py``.

Its ``release`` is the data release that the list goes with. A new release changes it,
once somebody has checked that the list still says what that release accepts.

The JSON's texts are Markdown. A link to ``#a-heading`` goes to that heading of the
list, by the name that GitHub gives it.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path("docs/open_facts.json")
PAGE = Path("docs/open_facts.md")
APPENDIX = Path("paper/_open_facts.qmd")
SITE = Path("app/src/openFacts.json")

MADE = (
    "<!-- Made by scripts/make_open_facts.py from docs/open_facts.json. Change that "
    "file, not this one. -->"
)
HOUSEHOLDS = 100
COUNTS = {"several", "one"}
# A heading's name in the paper starts with this, so that it can't be another's there.
PREFIX = "open-"
CONTENTS = "Contents"

Block = str | list[str]


def slug(heading: str) -> str:
    """The name that GitHub gives a heading, for links to it."""
    kept = re.sub(r"[^\w\s-]", "", heading.strip().lower())
    return re.sub(r"\s", "-", kept)


def facts_of(source: dict) -> list[dict]:
    return [fact for section in source["sections"] for fact in section["facts"]]


def totals(source: dict) -> dict[str, int]:
    """The three counts that the introduction gives."""
    counts = [fact["counts"] for fact in facts_of(source)]
    return {"total": len(counts), **{k: counts.count(k) for k in sorted(COUNTS)}}


def _filled(block: Block, counts: dict[str, int]) -> Block:
    def fill(text: str) -> str:
        return re.sub(r"\{(\w+)\}", lambda m: str(counts[m[1]]), text)

    return fill(block) if isinstance(block, str) else [fill(item) for item in block]


def _markdown(blocks: list[Block]) -> list[str]:
    """Paragraphs as they are, and a list of strings as a bulleted list."""
    return [
        block if isinstance(block, str) else "\n".join(f"- {item}" for item in block)
        for block in blocks
    ]


def households_line(households: list[str]) -> str:
    if len(households) == HOUSEHOLDS:
        return "**Households:** All 100."
    noun = "Household" if len(households) == 1 else "Households"
    return f"**{noun}:** {', '.join(households)}."


def fact_blocks(fact: dict) -> list[str]:
    """What counts, why, and where, in the page's order."""
    answer = _markdown(fact["answer"])
    return [
        f"**What counts:** {answer[0]}",
        *answer[1:],
        f"**Why:** {fact['why']}",
        households_line(fact["households"]),
    ]


def parts(source: dict) -> list[tuple[int, str, list[str]]]:
    """The whole list as (level, heading, blocks), the same for both texts, but for
    the contents, which the page alone needs: the paper has its own."""
    counts = totals(source)

    def filled(blocks: list[Block]) -> list[str]:
        return _markdown([_filled(block, counts) for block in blocks])

    out = [(1, source["title"], filled(source["introduction"]))]
    out += [(2, part["heading"], filled(part["text"])) for part in source["about"]]
    sections = source["sections"]
    contents = [
        f"[{s['heading']}](#{slug(s['heading'])}), {len(s['facts'])} facts"
        for s in sections
    ]
    out.append((2, CONTENTS, _markdown([contents])))
    for section in sections:
        out.append((2, section["heading"], _markdown(section["text"])))
        out += [(3, fact["name"], fact_blocks(fact)) for fact in section["facts"]]
    return out


def page(source: dict) -> str:
    """The page on GitHub."""
    out = [f"---\ntitle: {source['title']}\n---", MADE]
    for level, heading, blocks in parts(source):
        out += [f"{'#' * level} {heading}", *blocks]
    return "\n\n".join(out) + "\n"


def appendix(source: dict) -> str:
    """The paper's appendix: the same words, one heading level lower, with its links
    inside the paper, and with dollar signs that can't start a formula."""

    def for_paper(text: str) -> str:
        text = text.replace("](#", f"](#{PREFIX}")
        return re.sub(r"(?<!\\)\$", r"\\$", text)

    out = [MADE]
    for level, heading, blocks in parts(source):
        if heading == CONTENTS:
            continue
        # Only the appendix and its sections stand in the table of contents.
        kind = ".unnumbered .unlisted" if level == 3 else ".unnumbered"
        words = f"Appendix B: {heading}" if level == 1 else heading
        name = f"#{PREFIX}{slug(heading)}"
        out += [f"{'#' * (level + 1)} {words} {{{name} {kind}}}"]
        out += [for_paper(block) for block in blocks]
    return "\n\n".join(out) + "\n"


def site(source: dict) -> str:
    """The site's data: the same words and order, with the counts filled in and each
    heading's name beside it, so that one address works there and on GitHub."""
    counts = totals(source)

    def named(heading: str, text: list[Block]) -> dict:
        filled = [_filled(block, counts) for block in text]
        return {"heading": heading, "slug": slug(heading), "text": filled}

    data = {
        "title": source["title"],
        "release": source["release"],
        "introduction": [_filled(block, counts) for block in source["introduction"]],
        "about": [named(part["heading"], part["text"]) for part in source["about"]],
        "sections": [
            {
                **named(section["heading"], section["text"]),
                "facts": [
                    {"slug": slug(fact["name"]), **fact} for fact in section["facts"]
                ],
            }
            for section in source["sections"]
        ],
    }
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def texts(source: dict) -> dict[Path, str]:
    return {PAGE: page(source), APPENDIX: appendix(source), SITE: site(source)}


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="write nothing")
    check = parser.parse_args(argv).check
    source = json.loads((root / SOURCE).read_text(encoding="utf-8"))
    stale = []
    for path, text in texts(source).items():
        file = root / path
        if file.is_file() and file.read_text(encoding="utf-8") == text:
            continue
        if check:
            stale.append(str(path))
        else:
            file.write_text(text, encoding="utf-8")
            print(f"wrote {path}")
    if stale:
        print(f"{', '.join(stale)}: not what {SOURCE} gives. Run this without --check.")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
