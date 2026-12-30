import { describe, expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import AmbiguitiesPage, { metadata } from "../src/app/ambiguities/page";
import sitemap from "../src/app/sitemap";
import OpenFactsList from "../src/components/OpenFactsList";
import { goTo } from "../src/lib/goTo";
import {
  NO_FILTER,
  OPEN_FACTS_PATH,
  filterFrom,
  hides,
  listedFacts,
  listedHouseholds,
  matchingFacts,
  nameIn,
  openFactsHref,
  openFactsList,
  searchFor,
  textParts,
  type Block,
} from "../src/lib/openFactsList";
import { notes } from "../src/notes";
import artifact from "../src/data.artifact.json";
import bundle from "../src/data-summary.json";
import type { DashboardBundle } from "../src/types";

const markup = renderToStaticMarkup(createElement(OpenFactsList));
const us = (bundle as unknown as DashboardBundle).countries.us!;

/** The page's words alone, as a reader sees them. */
function words(html: string): string {
  return html
    .replace(/<[^>]*>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ")
    .replace(/ (?=[.,;:)])/g, "");
}

function written(blocks: Block[]): string[] {
  return blocks.flat().map((text) =>
    words(
      textParts(text)
        .map((part) => part.text)
        .join(" "),
    ).trim(),
  );
}

describe("the list of open facts", () => {
  test("the page shows every fact, and nothing is hidden before a filter", () => {
    for (const { slug } of listedFacts) {
      expect(markup.includes(`<article id="${slug}"`)).toBe(true);
    }
    expect(markup.match(/<article /g)).toHaveLength(listedFacts.length);
    expect(/<(article|section|li)[^>]* hidden=""/.test(markup)).toBe(false);
    expect(markup.includes(`${listedFacts.length} facts`)).toBe(true);
  });

  test("each fact stands under its name with its whole answer and reason, in order", () => {
    const { about, sections } = openFactsList;
    const articles = markup.match(/<article [\s\S]*?<\/article>/g)!.map(words);
    listedFacts.forEach(({ name, answer, why }, index) => {
      let from = 0;
      for (const text of written([name, ...answer, why])) {
        const at = articles[index].indexOf(text, from);
        expect({ name, text, found: at >= 0 }).toEqual({ name, text, found: true });
        from = at + text.length;
      }
    });
    const page = words(markup);
    for (const { heading, text } of [...about, ...sections]) {
      for (const line of written([heading, ...text])) {
        expect({ line, found: page.includes(line) }).toEqual({ line, found: true });
      }
    }
  });

  test("every address on the page is its own, and every link in it goes somewhere", () => {
    const ids = [...markup.matchAll(/ id="([^"]+)"/g)].map((m) => m[1]);
    expect(new Set(ids).size).toBe(ids.length);
    const inner = [...markup.matchAll(/href="#([^"]+)"/g)].map((m) => m[1]);
    expect(inner.length).toBeGreaterThan(listedFacts.length);
    for (const id of inner) expect(ids).toContain(id);
    // Nothing of the text's own Markdown is left on the page.
    expect(markup.includes("](")).toBe(false);
  });

  test("every household it names is on the board, and has a link unless all are meant", () => {
    const board = Object.keys(us.scenarios);
    for (const household of listedHouseholds) {
      expect(board).toContain(`scenario_${household}`);
    }
    for (const { households } of listedFacts) {
      if (households.length === board.length) continue;
      for (const household of households) {
        const href = `/?country=us&amp;scenario=scenario_${household}#scenarios`;
        expect(markup.includes(`href="${href}"`)).toBe(true);
      }
    }
    expect(markup.includes(`All ${board.length} households`)).toBe(true);
  });

  test("each household with several accepted answers has a filtered list to go to", () => {
    const readings = us.referenceReadings ?? [];
    expect(readings.length).toBeGreaterThan(0);
    for (const { scenarioId } of readings) {
      const household = new URL(
        openFactsHref(scenarioId),
        "https://policybench.org",
      ).searchParams.get("household")!;
      const facts = matchingFacts({ ...NO_FILTER, household });
      expect(facts.some(({ counts }) => counts === "several")).toBe(true);
    }
  });

  test("the filters narrow the list together", () => {
    expect(matchingFacts(NO_FILTER)).toEqual(listedFacts);
    const several = matchingFacts({ ...NO_FILTER, counts: "several" });
    const one = matchingFacts({ ...NO_FILTER, counts: "one" });
    expect(several.length + one.length).toBe(listedFacts.length);
    const both = matchingFacts({
      query: "  PREMIUM employer ",
      counts: "several",
      household: "076",
    });
    expect(both.map(({ name }) => name)).toContain(
      "Who paid the employer health premium",
    );
    for (const fact of both) {
      expect(several).toContain(fact);
      expect(fact.households).toContain("076");
    }
    expect(matchingFacts({ ...NO_FILTER, query: "no such words" })).toEqual([]);
  });

  test("the address holds the filter, so that Back brings it back", () => {
    expect(openFactsHref("scenario_076")).toBe("/ambiguities?household=076");
    expect(searchFor(NO_FILTER)).toBe("");
    for (const filter of [
      NO_FILTER,
      { ...NO_FILTER, household: "076" },
      { query: "car loan & tax", counts: "several", household: "003" },
      { ...NO_FILTER, counts: "one" },
    ] as const) {
      expect(filterFrom(searchFor(filter))).toEqual({ filter, unknown: "" });
    }
    // What the list doesn't know filters nothing, and is named.
    expect(filterFrom("?household=999&answers=two")).toEqual({
      filter: NO_FILTER,
      unknown: "999",
    });
  });

  test("a filter hides an entry, or a subject once all its entries are hidden", () => {
    const filter = { ...NO_FILTER, household: "076", query: "premium" };
    const shown = matchingFacts(filter);
    expect(hides(filter, "whether-a-single-parent-files-as-head-of-household")).toBe(true);
    expect(hides(filter, "who-paid-the-employer-health-premium")).toBe(false);
    for (const { slug, facts } of openFactsList.sections) {
      expect(hides(filter, slug)).toBe(!facts.some((fact) => shown.includes(fact)));
      expect(hides(NO_FILTER, slug)).toBe(false);
    }
    // A name of something else on the page, or of nothing.
    for (const name of ["", "how-to-read-the-list", "no-such-name"]) {
      expect(hides(filter, name)).toBe(false);
    }
    // The address holds each name as it is.
    for (const { slug } of [...openFactsList.sections, ...listedFacts]) {
      expect(slug).toMatch(/^[a-z0-9_-]+$/);
    }
  });

  test("an address may write a name percent-encoded, or badly", () => {
    expect(nameIn("#%77ho-paid-the-employer-health-premium")).toBe(
      "who-paid-the-employer-health-premium",
    );
    for (const hash of ["", "#", "#%", "#%zz"]) expect(nameIn(hash)).toBe("");
  });

  test("an entry stays in place while the browser settles, until the reader acts", () => {
    const page = Object.assign(new EventTarget(), { setTimeout: () => 0 });
    const focus = { activeElement: "the page" };
    const fakes = { window: page, document: focus };
    const before = Object.keys(fakes).map(
      (name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)] as const,
    );
    for (const [name, value] of Object.entries(fakes)) {
      Object.defineProperty(globalThis, name, { value, configurable: true });
    }
    try {
      const acts = ["wheel", "touchstart", "pointerdown", "keydown", "popstate"];
      for (const act of [...acts, "moves the focus"]) {
        let placed = 0;
        goTo({
          focus: () => (focus.activeElement = "the entry"),
          scrollIntoView: () => (placed += 1),
        });
        page.dispatchEvent(new Event("scroll"));
        expect({ act, placed }).toEqual({ act, placed: 2 });
        if (acts.includes(act)) page.dispatchEvent(new Event(act));
        else focus.activeElement = "another link";
        page.dispatchEvent(new Event("scroll"));
        // It has ended, even if the focus comes back.
        focus.activeElement = "the entry";
        page.dispatchEvent(new Event("scroll"));
        expect({ act, placed }).toEqual({ act, placed: 2 });
      }
    } finally {
      for (const [name, was] of before) {
        if (was) Object.defineProperty(globalThis, name, was);
        else Reflect.deleteProperty(globalThis, name);
      }
    }
  });

  test("the fields wait for the page's code, and say so without it", () => {
    expect(markup.match(/<(input|select) [^>]*disabled=""/g)).toHaveLength(3);
    expect(words(markup)).toContain("Searching and filtering need JavaScript.");
  });

  test("a text's links are read, and the rest stays as it is", () => {
    expect(textParts("See [the rule](#a-rule), then [more](https://x.org/a).")).toEqual([
      { text: "See " },
      { text: "the rule", href: "#a-rule" },
      { text: ", then " },
      { text: "more", href: "https://x.org/a" },
      { text: "." },
    ]);
    expect(textParts("No link.")).toEqual([{ text: "No link." }]);
  });
});

describe("the ambiguities page", () => {
  test("it names the live release, whose note links to it", () => {
    const page = renderToStaticMarkup(createElement(AmbiguitiesPage));
    // tests/test_open_facts.py holds the list to the live release as well.
    expect(openFactsList.release).toBe(artifact.tag);
    const [, year, month, day] = artifact.tag.match(/(\d{4})(\d\d)(\d\d)$/)!;
    const note = notes.find(
      ({ date, release }) =>
        release === artifact.tag && date === `${year}-${month}-${day}`,
    )!;
    expect(note.data.map(({ href }) => href)).toContain(OPEN_FACTS_PATH);
    expect(page).toContain(`href="/notes/${note.slug}"`);
    expect(note.answerKeyEngine).toBeTruthy();
    expect(page).toContain(note.answerKeyEngine!);
    expect(page).toContain(`${openFactsList.title}</h1>`);
  });

  test("the sitemap and the page's own address agree", () => {
    expect(metadata.alternates?.canonical).toBe(OPEN_FACTS_PATH);
    expect(sitemap().map(({ url }) => url)).toContain(
      `https://policybench.org${OPEN_FACTS_PATH}`,
    );
  });
});
