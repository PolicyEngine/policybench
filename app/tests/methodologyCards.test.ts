import { describe, expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import specs from "../../policybench/benchmark_specs.json";
import population from "../../policybench/population_weights.json";
import Methodology from "../src/components/Methodology";
import { metricValue } from "../src/lib/canonicalScore";
import type { CountryCode } from "../src/types";

function renderCards(country: CountryCode, versionId = "1.1") {
  const text = renderToStaticMarkup(
    createElement(Methodology, {
      data: {
        country,
        scenarios: {},
        modelStats: [],
        programStats: [],
        heatmap: [],
        scenarioPredictions: {},
        failureModes: { programs: [], households: [] },
      },
      selectedView: country,
      versionId,
      liveVersionId: "1.1",
    }),
  )
    .replace(/<[^>]+>/g, " ")
    .replaceAll("&#x27;", "'")
    .replace(/\s+/g, " ");

  const [selection, rest] = text
    .split("Output selection ")[1]
    .split(" Scoring and weighting ");
  return {
    selection,
    scoring: rest.split(" Cost basis")[0],
    impact: rest
      .split("Impact weighting ")[1]
      .split(/ (?:Current benchmark|Archived board) scope/)[0],
  };
}

describe("Methodology cards", () => {
  const { selection, scoring, impact } = renderCards("us");

  test("the live US output description agrees with the spec and weights", () => {
    const outputs = specs.specs.policybench.countries.us;
    const wic = outputs.find((row) => row.id === "person_wic_eligible");
    const credit = outputs.find((row) => row.id === "premium_tax_credit");
    expect(wic).toMatchObject({
      aggregation: "person",
      metric_type: "binary",
      output_set: "headline",
    });
    expect(credit?.output_set).toBe("excluded_prompt_issue");
    expect(
      population.countries.us.weights.household.local_income_tax,
    ).toBeGreaterThan(0);
    expect(selection).toContain("each person's WIC eligibility as a 0/1 flag");
    expect(selection).toContain(
      "Local income tax counts toward the default score",
    );
    expect(selection).toContain("The ACA Premium Tax Credit does not");
    expect(selection).not.toMatch(/source run|no positive|zero default/i);
  });

  test("live US output claims stay off other countries and archived boards", () => {
    for (const cards of [renderCards("uk"), renderCards("us", "1.0")]) {
      expect(cards.selection).not.toMatch(
        /WIC|local income tax|Premium Tax Credit/i,
      );
      expect(cards.scoring).not.toMatch(/Microcosm|Medicaid/);
      expect(cards.scoring).toContain("Exact");
    }
  });

  test("amount scores distinguish the inclusive tolerances and zero rules", () => {
    expect(metricValue("snap", "us", 0, 1, "exact")).toBe(1);
    expect(metricValue("snap", "us", 200, 202, "exact")).toBe(0);
    expect(metricValue("snap", "us", 200, 202, "within1pct")).toBe(1);
    expect(metricValue("snap", "us", 0, 1, "within1pct")).toBe(1);
    expect(metricValue("snap", "us", 0, 1, "continuous")).toBe(0);
    expect(scoring).toContain("Exact counts an amount");
    expect(scoring).toContain("at most one currency unit");
    expect(scoring).toContain("Within 1% allows a relative error of at most 1%");
    // A board that accepts several answers calls the scored amount the target.
    expect(scoring).toMatch(/uses the Exact rule for a zero (reference|target)\./);
    expect(scoring).toContain("Continuous gives partial credit");
    expect(scoring).toContain("max(0, 1 - relative error)");
    expect(scoring).toContain("only an answer of zero earns credit");
  });

  test("all metrics grade flags exactly and give missing rows zero points", () => {
    for (const field of ["exact", "within1pct", "continuous"] as const) {
      expect(metricValue("head_wic_eligible", "us", 1, 0, field)).toBe(0);
      expect(metricValue("snap", "us", 0, null, field)).toBe(0);
      expect(metricValue("snap", "us", 0, NaN, field)).toBe(0);
    }
    expect(scoring).toContain("exact 0/1 match");
    expect(scoring).toContain(
      "A missing or unparseable answer scores zero for that row",
    );
    expect(scoring).not.toContain("coverage multiplier");
    expect(impact).toContain("value proxies");
    expect(impact).toContain("only the flag");
  });

  test("weights split across rows and households count equally", () => {
    expect(scoring).toContain(
      "each output group's weight equally among its scored rows",
    );
    expect(scoring).toContain("rescales the row weights to sum to one");
    expect(scoring).toContain("averages the household scores equally");
    expect(scoring).toContain(
      "A filtered view leaves out the households that have no weighted row in it",
    );
    expect(scoring).not.toContain("skips households");
  });

  test("source shares handle zero and positive denominators", () => {
    expect(impact).toContain("each absolute contribution by the greater of");
    expect(impact).toContain(
      "absolute net income and the sum of all absolute contributions",
    );
    expect(impact).toContain("If the denominator is zero, all shares are zero");
    expect(impact).toContain("shares sum to one when");
    expect(impact).toContain("at least as large as absolute net income");
    expect(impact).toContain("sum to less than one");
    expect(impact).toContain("calibrated household weights");
    expect(impact).not.toMatch(/falls back|programs cancel/);
  });
});
