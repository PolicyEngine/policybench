import { describe, expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import AmbiguitiesPage, { metadata } from "../src/app/ambiguities/page";
import sitemap from "../src/app/sitemap";
import OpenFactsList from "../src/components/OpenFactsList";
import {
  NO_FILTER,
  OPEN_FACTS_PATH,
  householdHref,
  listedFacts,
  listedHouseholds,
  matchingFacts,
  openFactsHref,
  openFactsList,
  textParts,
} from "../src/lib/openFactsList";
import { notes } from "../src/notes";
import bundle from "../src/data-summary.json";
import type { DashboardBundle } from "../src/types";

const markup = renderToStaticMarkup(createElement(OpenFactsList));
const us = (bundle as unknown as DashboardBundle).countries.us!;

describe("the list of open facts", () => {
  test("the page shows every fact, and nothing is hidden before a filter", () => {
    for (const { slug } of listedFacts) {
      expect(markup.includes(`<article id="${slug}"`)).toBe(true);
    }
    expect(markup.match(/<article /g)).toHaveLength(listedFacts.length);
    expect(/<(article|section|li)[^>]* hidden=""/.test(markup)).toBe(false);
    expect(markup.includes(`${listedFacts.length} facts`)).toBe(true);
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
        const href = householdHref(household).replace(/&/g, "&amp;");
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
  test("it names the release that it goes with, whose note links to it", () => {
    const page = renderToStaticMarkup(createElement(AmbiguitiesPage));
    const note = notes.find(({ data }) =>
      data.some(({ href }) => href === OPEN_FACTS_PATH),
    )!;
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
