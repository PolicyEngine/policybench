import { expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import FailureModes, { ErrorReadPatterns } from "../src/components/FailureModes";
import { isBinaryVariable, type BenchData } from "../src/types";
import { getVariableExplainer } from "../src/variableExplainers";

function countryData(
  country: BenchData["country"],
  variables: string[],
): BenchData {
  return {
    country,
    heatmap: [],
    failureModes: {
      programs: variables.map((variable) => ({
        variable,
        isBinary: isBinaryVariable(variable, country),
        overallCorrectPct: 50,
      })),
      households: [],
    },
  } as unknown as BenchData;
}

function usData(variables: string[]): BenchData {
  return countryData("us", variables);
}

function renderNotes(variables: string[]): string {
  return renderToStaticMarkup(
    createElement(ErrorReadPatterns, { data: usData(variables), variables }),
  );
}

function renderCard(
  variable: string,
  country: BenchData["country"] = "us",
): string {
  return renderToStaticMarkup(
    createElement(FailureModes, { data: countryData(country, [variable]) }),
  ).replace(/<[^>]+>/g, "");
}

test("the card guide distinguishes the two amount tolerances", () => {
  const text = renderCard("snap");
  expect(text).toContain("within 10% of a nonzero reference amount");
  expect(text).toContain(
    "For a reference of zero, we allow an error of up to $1",
  );
  expect(text).toContain(
    "On the leaderboard, the default score accepts answers within $1 of the accepted amount the model is scored on",
  );
  expect(text).not.toContain("stricter");
  expect(text).toContain("Amount target");
  expect(text).not.toContain("Dollar target");
  expect(text).toContain("Positive-amount cases");
  expect(text).toContain("Zero-amount cases");
});

test("the UK card guide uses pounds", () => {
  const text = renderCard("universal_credit", "uk");
  expect(text).toContain("For a reference of zero, we allow an error of up to £1");
  expect(text).toContain(
    "On the leaderboard, the default score accepts answers within £1 of the accepted amount the model is scored on",
  );
  expect(text).not.toContain("$1");
  expect(text).toContain("Amount target");
  expect(text).not.toContain("Dollar target");
});

test("the card guide ends with the leaderboard rule", () => {
  const text = renderCard("snap");
  expect(text).toContain(
    "For eligibility flags, we require an exact match and show accuracy separately for positive and negative cases",
  );
  expect(text.indexOf("For eligibility flags")).toBeLessThan(
    text.indexOf("On the leaderboard"),
  );
});

test("person-level eligibility cards report cases", () => {
  for (const variable of [
    "person_wic_eligible",
    "person_medicaid_eligible",
    "person_chip_eligible",
    "person_medicare_eligible",
    "person_head_start_eligible",
    "person_early_head_start_eligible",
  ]) {
    const text = renderCard(variable);
    expect(text).toContain("Eligibility flag");
    expect(text).toContain("Positive cases");
    expect(text).toContain("Negative cases");
    expect(text).not.toContain("Household eligibility flag");
    expect(text).not.toContain("Positive households");
    expect(text).not.toContain("Negative households");
  }
});

test("school meal cards still report households", () => {
  for (const variable of [
    "free_school_meals_eligible",
    "reduced_price_school_meals_eligible",
  ]) {
    const text = renderCard(variable);
    expect(text).toContain("Household eligibility flag");
    expect(text).not.toContain("Household boolean");
    expect(text).toContain("Positive households");
    expect(text).toContain("Negative households");
  }
});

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
