"""The list of the facts that prompts leave open: one JSON file, and the three files
that ``scripts/make_open_facts.py`` makes from it, the page on GitHub, the paper's
appendix and the site's data."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import make_open_facts as made  # noqa: E402

SCENARIOS = ROOT / "paper/snapshot/20260501/us_scenarios.csv"
SOURCE = json.loads((ROOT / made.SOURCE).read_text(encoding="utf-8"))
PAGES = ("open_facts.md", "open_facts_method.md", "disclosures.md")
MAIN = "https://github.com/PolicyEngine/policybench/blob/main/"


def test_every_file_is_what_the_json_file_gives():
    for path, text in made.texts(SOURCE).items():
        assert (ROOT / path).read_text(encoding="utf-8") == text, (
            f"{path} isn't what {made.SOURCE} gives. Change the JSON file and run "
            "python scripts/make_open_facts.py"
        )


def test_the_check_fails_where_a_text_differs(tmp_path):
    for path in (made.SOURCE, *made.texts(SOURCE)):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_bytes((ROOT / path).read_bytes())
    assert made.main(["--check"], tmp_path) == 0
    for path in made.texts(SOURCE):
        text = (tmp_path / path).read_text(encoding="utf-8")
        changed = text.replace("Several answers count", "Some answers count", 1)
        assert changed != text
        (tmp_path / path).write_text(changed, encoding="utf-8")
        assert made.main(["--check"], tmp_path) == 1
        assert (tmp_path / path).read_text(encoding="utf-8") == changed
        assert made.main([], tmp_path) == 0
        assert (tmp_path / path).read_text(encoding="utf-8") == text
    assert made.main(["--check"], tmp_path) == 0


def test_the_list_goes_with_the_live_release():
    live = json.loads((ROOT / "app/src/data.artifact.json").read_text("utf-8"))["tag"]
    assert SOURCE["release"] == live, (
        f"The site shows {live}, and the list is {SOURCE['release']}'s. Check that it "
        f"says which answers the new release accepts, then change its release in "
        f"{made.SOURCE}."
    )


def test_the_site_gets_every_word_with_nothing_left_to_fill_in():
    site = json.loads((ROOT / made.SITE).read_text(encoding="utf-8"))
    assert site["title"] == SOURCE["title"] and site["release"] == SOURCE["release"]
    counts = made.totals(SOURCE)
    page = (ROOT / made.PAGE).read_text(encoding="utf-8")
    headings = {made.slug(h) for h in re.findall(r"(?m)^#{2,3} (.+)$", page)}
    for part in site["about"] + site["sections"]:
        assert part["slug"] in headings, part["heading"]
    blocks = [site["introduction"], *(p["text"] for p in site["about"])]
    for block in [b for text in blocks for b in text]:
        for line in [block] if isinstance(block, str) else block:
            assert not re.search(r"\{\w+\}", line) and line in page, line
    facts = [fact for section in site["sections"] for fact in section["facts"]]
    assert len(facts) == counts["total"]
    for fact, ours in zip(facts, made.facts_of(SOURCE), strict=True):
        assert fact == {**ours, "slug": made.slug(ours["name"])}
        assert fact["slug"] in headings


def test_the_paper_includes_the_appendix_once():
    paper = (ROOT / "paper/index.qmd").read_text(encoding="utf-8")
    assert paper.count(f"{{{{< include {made.APPENDIX.name} >}}}}") == 1
    # Its headings get their names from the script, and the paper has none of them.
    assert f"{{#{made.PREFIX}" not in paper


def test_every_entry_is_whole():
    from policybench.saved_csv import read_csv

    known = {
        name.removeprefix("scenario_")
        for name in read_csv(SCENARIOS, usecols=["scenario_id"], dtype=str)[
            "scenario_id"
        ]
    }
    assert len(known) == made.HOUSEHOLDS
    facts = made.facts_of(SOURCE)
    names = [fact["name"] for fact in facts]
    assert len({made.slug(name) for name in names}) == len(names)
    for fact in facts:
        assert set(fact) == {"name", "counts", "answer", "why", "households"}, fact
        assert fact["counts"] in made.COUNTS and fact["why"], fact["name"]
        assert isinstance(fact["answer"][0], str), fact["name"]
        homes = fact["households"]
        assert homes and homes == sorted(set(homes)), fact["name"]
        assert set(homes) <= known, fact["name"]


def test_the_page_and_the_card_count_the_entries():
    counts = made.totals(SOURCE)
    assert counts["total"] == counts["several"] + counts["one"]
    page = (ROOT / made.PAGE).read_text(encoding="utf-8")
    assert f"This list has the {counts['total']} that we found" in page
    assert (
        f"Several answers count for {counts['several']} of the facts, in at least one "
        f"household. One answer counts for the other {counts['one']}."
    ) in page
    card = " ".join((ROOT / "docs/benchmark_card.md").read_text("utf-8").split())
    assert f"has {counts['total']} entries, by subject" in card


@pytest.mark.parametrize("name", PAGES)
def test_every_link_goes_somewhere(name):
    text = (ROOT / "docs" / name).read_text(encoding="utf-8")
    headings = {made.slug(h) for h in re.findall(r"(?m)^#{1,4} (.+)$", text)}
    links = re.findall(r"\]\(([^)]+)\)", text)
    assert links
    for link in links:
        if link.startswith("#"):
            assert link[1:] in headings, link
        elif link.startswith(MAIN):
            assert (ROOT / link.removeprefix(MAIN)).is_file(), link
        else:
            assert link.startswith("https://"), link


def test_no_public_text_waits_for_the_release_day():
    """The Claude Opus 5.6 release's texts hold marks such as [DAY: date] for what only
    the release day gives. Once its facts are set, none may be left."""
    facts = json.loads((ROOT / "docs/claude56/release.json").read_text())
    if facts["rehearsal"]:
        pytest.skip("the release's facts aren't set yet")
    texts = ["paper/index.qmd", "docs/benchmark_card.md", "docs/paper.md"]
    texts += [f"docs/{name}" for name in PAGES]
    notes = (ROOT / "app/src/notes").glob("*.json")
    texts += [str(path.relative_to(ROOT)) for path in notes]
    marks = {
        text: found
        for text in texts
        if (
            found := re.findall(
                r"\[(?:DAY|SCORE|ENGINE|COMPETING|CHECK|COUNT|LOCK2|RUN2)\b[^\]]*\]",
                (ROOT / text).read_text(encoding="utf-8"),
            )
        )
    }
    assert not marks


def test_the_script_runs_by_itself():
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts/make_open_facts.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout + done.stderr
