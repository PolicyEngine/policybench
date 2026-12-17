import { expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import Methodology from "../src/components/Methodology";
import rawData from "../src/data-summary.json";
import { PROMPT_EXAMPLE_KNOWN_ISSUE } from "../src/lib/knownIssues";
import type { BenchData, CountryCode, DashboardBundle } from "../src/types";

const countries = (rawData as unknown as DashboardBundle).countries;

// The UK view: the UK payload when the bundle carries one, otherwise the US
// payload relabelled, since the page branches on `data.country` alone.
const ukData = (countries.uk ?? { ...countries.us, country: "uk" }) as BenchData;

function render(country: CountryCode, versionId: string): string {
  return renderToStaticMarkup(
    createElement(Methodology, {
      data: country === "uk" ? ukData : (countries.us as BenchData),
      selectedView: country,
      versionId,
      liveVersionId: "1.1",
    }),
  );
}

function occurrences(text: string): number {
  return text.split(PROMPT_EXAMPLE_KNOWN_ISSUE).length - 1;
}

test("the prompt-example note keeps its approved wording", () => {
  expect(PROMPT_EXAMPLE_KNOWN_ISSUE).toBe(
    "Known issue: models that answer in JSON with explanations (18 of the 58 models in the 2026-12-06 snapshot, and the four Gemini models in the 2026-06-25 snapshot) saw a prompt example with one extra closing brace, so the example was not valid JSON. Models that answer through a tool call never saw it. We leave the prompt unchanged so that models added to a board get the same instructions as the models already on it; the fix takes effect when every model is asked again.",
  );
});

test("the methodology page shows the note once on each US board", () => {
  expect(occurrences(render("us", "1.1"))).toBe(1);
  expect(occurrences(render("us", "1.0"))).toBe(1);
});

test("the UK methodology page leaves the note out", () => {
  const page = render("uk", "1.1");
  expect(page).toContain("How the");
  expect(occurrences(page)).toBe(0);
});
