import { describe, expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import ModelLeaderboard, { scoringHelp } from "../src/components/ModelLeaderboard";
import { canonicalScoreByModel, metricValue } from "../src/lib/canonicalScore";
import { SENSITIVITY_VIEWS } from "../src/lib/sensitivity";
import { MODEL_RELEASE_DATES } from "../src/modelMeta";
import type { BenchData, CountryCode, ModelStat } from "../src/types";

const model = "claude-fable-5";

function render(
  country: CountryCode,
  costs: Pick<ModelStat, "costUsd" | "costPerHousehold"> = {},
) {
  const data: BenchData = {
    country,
    scenarios: {},
    modelStats: [
      {
        model,
        condition: "no_tools",
        score: 80,
        exact: 80,
        n: 1,
        nParsed: 1,
        ...costs,
      },
    ],
    programStats: [],
    heatmap: [],
    failureModes: { programs: [], households: [] },
    scenarioPredictions: {},
  };
  return renderToStaticMarkup(
    createElement(ModelLeaderboard, {
      data,
      selectedView: country,
      dashboard: { countries: { [country]: data } },
      versionId: "test",
      liveVersionId: "test",
      programOptions: [],
      activeProgramIds: new Set<string>(),
      activeProgramSummary: "All programs",
      onResetPrograms: () => {},
      onToggleProgram: () => {},
      onSelectOnlyProgram: () => {},
    }),
  );
}

// Drop attributes so a title alone cannot satisfy a visible-text check.
function text(html: string) {
  return html
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ");
}

function rowLayouts(html: string) {
  const row = html.split('<div class="md:hidden">')[1].split('<p class="mt-4')[0];
  const [mobile, desktop] = row.split(/<div class="hidden [^"]*md:grid [^"]*">/);
  return [text(mobile), text(desktop)];
}

describe("leaderboard help", () => {
  for (const [country, symbol] of [["us", "$"], ["uk", "\u00a3"]] as const) {
    test(`${country} states the rule for the chosen score in view`, () => {
      const help = text(render(country).split('id="leaderboard-scoring-label"')[1]);
      expect(help).toContain(
        `An amount counts when it is within ${symbol}1 of the PolicyEngine reference. Eligibility flags must match.`,
      );
    });

    test(`${country} explains each scoring button in its own currency`, () => {
      const html = render(country);
      for (const mode of ["exact", "within1pct"] as const) {
        expect(html).toContain(`title="${scoringHelp(mode, symbol)}"`);
      }
      const within = scoringHelp("within1pct", symbol);
      expect(within).toContain("within 1% of the PolicyEngine reference");
      expect(within).toContain(`within ${symbol}1 when the reference is zero`);
      expect(within).toContain(`For nonzero amounts below ${symbol}100 this is stricter than Exact`);
      for (const mode of ["exact", "within1pct", "continuous"] as const) {
        expect(scoringHelp(mode, symbol)).toContain("Eligibility flags must match.");
      }
      if (country === "uk") expect(html).not.toContain("Serving sensitivity");
    });

    test(`${country} defines release dates and USD costs below the rows`, () => {
      const legend = text(render(country).split('<details class="mt-8')[0]);
      expect(legend).toContain("the day a model first became publicly available");
      expect(legend).toContain("Paid tiers count; trusted-tester previews do not");
      expect(legend).toContain("estimates in US dollars");
      expect(legend).toContain("all of one household's outputs and in total for the run");
      expect(legend).toContain("standard synchronous rates");
    });

    test(`${country} shows dates and USD costs on mobile and desktop`, () => {
      const html = render(country, { costPerHousehold: 0.1234, costUsd: 12.34 });
      for (const layout of rowLayouts(html)) {
        expect(layout).toContain(MODEL_RELEASE_DATES[model]);
        expect(layout).toContain("$0.123");
        expect(layout).toContain("$12.34 total");
      }
    });
  }

  test("the example and zero exception agree with the scorer", () => {
    expect(metricValue("snap", "us", 12.78, 13, "exact")).toBe(1);
    expect(metricValue("snap", "us", 12.78, 13, "within1pct")).toBe(0);
    for (const field of ["exact", "within1pct"] as const) {
      expect(metricValue("snap", "us", 0, -1, field)).toBe(1);
      expect(metricValue("snap", "us", 0, 1, field)).toBe(1);
      expect(metricValue("snap", "us", 0, 1.01, field)).toBe(0);
      expect(metricValue("head_medicaid_eligible", "us", 1, 0, field)).toBe(0);
    }
  });

  test("Equal splits each group's share across its scored rows", () => {
    const equal = SENSITIVITY_VIEWS.find((view) => view.id === "equal")!;
    expect(equal.description).toContain("Every output group gets the same share");
    expect(equal.description).toContain("evenly among that group's scored outputs");
    expect(render("us").replace(/&#x27;/g, "'")).toContain(equal.description);

    // Each model gets just one row right in the same household.
    const output = (correct: string, miss = 1) =>
      Object.fromEntries(
        ["amount", "head", "child"].map((name) => [
          name,
          { groundTruth: 0, prediction: name === correct ? 0 : miss, error: null },
        ]),
      );
    const weights = { snap: 1, person_medicaid_eligible: 1 };
    const scores = canonicalScoreByModel({
      scenarioPredictions: {
        household: {
          snap: output("amount", 2),
          head_medicaid_eligible: output("head"),
          child1_medicaid_eligible: output("child"),
        },
      },
      country: "us",
      weights,
      activeProgramIds: new Set(Object.keys(weights)),
      field: "exact",
      referenceFilter: "all",
    });
    expect(Object.fromEntries(scores)).toEqual({ amount: 50, head: 25, child: 25 });
  });

  test("both layouts distinguish zero, missing and partially recorded costs", () => {
    for (const layout of rowLayouts(render("us", { costPerHousehold: 0, costUsd: 0 }))) {
      expect(layout).toContain("$0.000");
      expect(layout).toContain("$0.00 total");
    }
    for (const layout of rowLayouts(render("us"))) {
      expect(layout.toLowerCase()).toContain("not recorded");
      expect(layout).not.toContain("$0");
    }
    for (const layout of rowLayouts(render("us", { costUsd: 1.2 }))) {
      expect(layout).toContain("$1.20 total");
      expect(layout).not.toContain("$0.000");
    }
    for (const layout of rowLayouts(render("us", { costPerHousehold: 0.002 }))) {
      expect(layout).toContain("$0.002");
      expect(layout).not.toContain("total");
    }
  });
});
