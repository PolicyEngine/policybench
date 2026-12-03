import { expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import FailureModes, { ErrorReadPatterns } from "../src/components/FailureModes";
import type { BenchData } from "../src/types";
import { getVariableExplainer } from "../src/variableExplainers";

function usData(variables: string[]): BenchData {
  return {
    country: "us",
    heatmap: [],
    failureModes: {
      programs: variables.map((variable) => ({
        variable,
        isBinary: false,
        overallCorrectPct: 50,
      })),
      households: [],
    },
  } as unknown as BenchData;
}

function renderNotes(variables: string[]): string {
  return renderToStaticMarkup(
    createElement(ErrorReadPatterns, { data: usData(variables), variables }),
  );
}

test("only program notes with bullets render as disclosures", () => {
  const html = renderNotes([
    "federal_income_tax_before_refundable_credits",
    "snap",
    "free_school_meals_eligible",
    "state_refundable_credits",
  ]);
  expect(html.match(/<details/g)?.length).toBe(1);
  expect(html.match(/<summary/g)?.length).toBe(1);
  const detailsStart = html.indexOf("<details");
  const detailsEnd = html.indexOf("</details>");
  const disclosure = html.slice(detailsStart, detailsEnd);
  expect(disclosure).toContain("<li");
  for (const variable of [
    "snap",
    "free_school_meals_eligible",
    "state_refundable_credits",
  ]) {
    const summary = getVariableExplainer("us", variable)!.summary;
    expect(html).toContain(summary);
    expect(disclosure).not.toContain(summary);
  }
});

test("program notes carry no miss-pattern labels or fallback copy", () => {
  const html = renderToStaticMarkup(
    createElement(FailureModes, {
      data: usData([
        "federal_income_tax_before_refundable_credits",
        "snap",
        "tanf",
      ]),
    }),
  );
  expect(html).toContain("Program notes");
  const notes = html.slice(html.indexOf("Program notes"));
  expect(notes).toContain(
    "It subtracts nonrefundable credits actually used, such as CDCC and the nonrefundable part of CTC when applicable.",
  );
  expect(notes).not.toContain("TANF");
  expect(html).not.toContain("Common misses");
  expect(html).not.toContain("recurring miss patterns");
  expect(html).not.toContain("What the error reads show");
  expect(html).not.toContain("This target combines multiple policy rules");
});

test("a program without an explainer gets no program note", () => {
  const html = renderToStaticMarkup(
    createElement(FailureModes, { data: usData(["tanf"]) }),
  );
  expect(getVariableExplainer("us", "tanf")).toBeNull();
  expect(html).not.toContain("Program notes");
});

test("US program notes cite no individual scenarios", () => {
  for (const variable of [
    "federal_income_tax_before_refundable_credits",
    "federal_refundable_credits",
    "snap",
    "free_school_meals_eligible",
    "state_refundable_credits",
  ]) {
    const explainer = getVariableExplainer("us", variable)!;
    for (const text of [explainer.summary, ...explainer.bullets]) {
      expect(text).not.toMatch(/scenarios?_\d+/);
    }
  }
});
