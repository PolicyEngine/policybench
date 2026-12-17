import { expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import servingConfig from "../src/model-serving-config.json";
import {
  BoardCoverageCopy,
  FrontierCoverageCopy,
} from "../src/components/ExpandCoverageCopy";
import rawData from "../src/data-summary.json";
import {
  headlineExactLeader,
  medicaidEligibilityAccuracy,
  misclassificationFrequency,
} from "../src/lib/expandMetrics";
import { listModels } from "../src/lib/modelPage";
import { MODEL_LABELS } from "../src/modelMeta";
import type { DashboardBundle } from "../src/types";

test("expand page copy renders the bundled live model count", async () => {
  const configuredModels = Object.keys(servingConfig.models);
  const dashboard = {
    countries: {
      us: {
        modelStats: configuredModels.map((model, index) => ({
          model,
          condition: "no_tools",
          score: index,
        })),
      },
    },
  } as unknown as DashboardBundle;
  const modelCount = listModels(dashboard).length;
  const html = renderToStaticMarkup(
    createElement(
      "div",
      null,
      createElement(FrontierCoverageCopy, { modelCount }),
      createElement(BoardCoverageCopy, { modelCount }),
    ),
  );
  const visibleText = html
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .trim();

  expect(modelCount).toBe(configuredModels.length);
  expect(visibleText).toContain(
    `The public board tests ${modelCount} frontier models on 100 households we drew from PolicyEngine’s US microdata.`,
  );
  expect(visibleText).toContain(
    `tax credits, across all ${modelCount} board models.`,
  );

  const pageSource = await Bun.file(
    new URL("../src/app/expand/page.tsx", import.meta.url),
  ).text();
  expect(pageSource).toContain("const modelCount = listModels(dashboard).length;");
  expect(pageSource).toContain(
    "<FrontierCoverageCopy modelCount={modelCount} />",
  );
  expect(pageSource).toContain("<BoardCoverageCopy modelCount={modelCount} />");
});

test("expand page derives its exact-score headline from the live summary", async () => {
  const dashboard = rawData as DashboardBundle;
  const leader = headlineExactLeader(dashboard);
  const pageSource = await Bun.file(
    new URL("../src/app/expand/page.tsx", import.meta.url),
  ).text();

  expect(leader.model).toBe("gemini-4-hydrogen");
  expect(leader.exact).toBeCloseTo(95.343, 3);
  expect(pageSource).toContain("const leader = headlineExactLeader(dashboard);");
  expect(pageSource).toContain(
    "const leaderLabel = MODEL_LABELS[leader.model] ?? leader.model;",
  );
  expect(pageSource.replace(/\s+/g, " ")).toContain(
    'The best model on the US board, {leaderLabel}, gets{" "} {leader.exact.toFixed(1)}% of scored outputs exactly right, weighted by household impact',
  );
  expect(pageSource).not.toContain("requested outputs");
  expect(pageSource).not.toContain("95.2%");
  expect(pageSource).not.toContain("95.6%");
  expect(pageSource).not.toContain("96.5%");
  expect(pageSource).not.toContain("95.0%");
  expect(MODEL_LABELS[leader.model] ?? leader.model).toBe("Gemini 4 Hydrogen");
  expect(leader.exact.toFixed(1)).toBe("95.3");
});

test("expand page derives Medicaid error frequencies from the bundled rows", async () => {
  const accuracy = medicaidEligibilityAccuracy(rawData as DashboardBundle);
  expect(accuracy.median).toBeCloseTo(96.24277456647398);
  expect(misclassificationFrequency(accuracy.median)).toBe("about 1 in 27 people");
  expect(misclassificationFrequency(accuracy.weakest)).toBe("about 1 in 4 people");
  const pageSource = await Bun.file(
    new URL("../src/app/expand/page.tsx", import.meta.url),
  ).text();
  expect(pageSource).toContain("misclassificationFrequency(medicaidAccuracy.median)");
  expect(pageSource).toContain("misclassificationFrequency(medicaidAccuracy.weakest)");
  const copy = pageSource.replace(/\s+/g, " ");
  expect(copy).toContain("the median model misclassifies");
  expect(copy).toContain("in our sample; the weakest,");
  expect(copy).not.toContain("national numbers");
  expect(pageSource).not.toContain("1 person in");
});

test("Medicaid accuracy weights each model's rows before taking an even median", () => {
  const heatmap = [
    { model: "a", variable: "head_medicaid_eligible", accuracy: 100, n: 1 },
    { model: "a", variable: "child1_medicaid_eligible", accuracy: 0, n: 3 },
    { model: "b", variable: "person_medicaid_eligible", accuracy: 75, n: 8 },
    { model: "a", variable: "person_chip_eligible", accuracy: 0, n: 100 },
  ].map((row) => ({ ...row, condition: "no_tools" }));
  heatmap.push({
    model: "c", variable: "person_medicaid_eligible", accuracy: 100, n: 100,
    condition: "tools",
  });
  const bundle = { countries: { us: { heatmap } } } as unknown as DashboardBundle;
  expect(medicaidEligibilityAccuracy(bundle)).toEqual({ median: 50, weakest: 25 });
  expect(misclassificationFrequency(100)).toBe("none of the evaluated people");
});
