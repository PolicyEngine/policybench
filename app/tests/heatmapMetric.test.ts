import { describe, expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import ProgramHeatmap from "../src/components/ProgramHeatmap";
import {
  DEFAULT_HEATMAP_METRIC,
  HEATMAP_METRICS,
  heatmapValue,
} from "../src/lib/heatmapMetric";
import { scorePrediction } from "../src/lib/scoring";
import { buildProgramOptions } from "../src/lib/programFilters";
import {
  getPerformanceSurfaceColor,
  getPerformanceTextColor,
} from "../src/modelMeta";
import rawData from "../src/data-summary.json";
import type { DashboardBundle, HeatmapEntry } from "../src/types";

const bench = (rawData as unknown as DashboardBundle).countries.us;

function fable51(variable: string): HeatmapEntry {
  return bench.heatmap.find(
    (entry) =>
      entry.model === "claude-fable-5.1" &&
      entry.variable === variable &&
      entry.condition === "no_tools",
  )!;
}

function renderHeatmap(heatmap: HeatmapEntry[]) {
  const data = { ...bench, heatmap };
  const options = buildProgramOptions(data);
  return renderToStaticMarkup(
    createElement(ProgramHeatmap, {
      data,
      programOptions: options,
      activeProgramIds: new Set(options.map((option) => option.variable)),
      activeProgramSummary: "All programs",
      onResetPrograms: () => {},
      onToggleProgram: () => {},
      onSelectOnlyProgram: () => {},
    }),
  );
}

describe("program heatmap metric", () => {
  test("defaults to the headline metric, exact match", () => {
    expect(DEFAULT_HEATMAP_METRIC).toBe("exact");
    expect(HEATMAP_METRICS.map((m) => m.id)).toEqual([
      "exact",
      "within1pct",
      "score",
    ]);
  });

  test("exact and bounded rates differ where partial credit is large", () => {
    const federal = fable51("federal_income_tax_before_refundable_credits");
    const stateTax = fable51("state_income_tax_before_refundable_credits");
    for (const cell of [federal, stateTax]) {
      expect(heatmapValue(cell, "exact")).toBe(cell.exact!);
      expect(heatmapValue(cell, "score")).toBe(cell.score);
      expect(cell.score - cell.exact!).toBeGreaterThan(3);
    }
  });

  test("the rendered heatmap shows exact-match cells and says so", () => {
    const html = renderHeatmap(bench.heatmap);
    expect(html).toContain("Exact match by program and model");
    expect(html).toContain("cells do not average to its headline score");
    // The federal income tax row's cells are every model's exact rate for
    // that program, never the bounded scores.
    // Anchor on the table cell: the same label also appears in the program
    // filter's option list above the table.
    const cell = html.match(/<td[^>]*>Federal tax before refundable credits<\/td>/);
    expect(cell).not.toBeNull();
    const rowStart = cell!.index!;
    const row = html.slice(rowStart, html.indexOf("</tr>", rowStart));
    const cells = [...row.matchAll(/>(\d+)%<\/div>/g)]
      .map((m) => Number(m[1]))
      .sort((a, b) => a - b);
    const entries = bench.heatmap.filter(
      (e) =>
        e.condition === "no_tools" &&
        e.variable === "federal_income_tax_before_refundable_credits",
    );
    const exactRates = entries.map((e) => Math.round(e.exact ?? 0)).sort((a, b) => a - b);
    const boundedRates = entries.map((e) => Math.round(e.score)).sort((a, b) => a - b);
    expect(cells).toEqual(exactRates);
    expect(cells).not.toEqual(boundedRates);
    expect(html).toContain('aria-pressed="true"');
  });

  test("cell and average colors follow the printed percentage at each legend boundary", () => {
    for (const [rate, label] of [
      [49.49, "&lt;50%"],
      [49.5, "50-59%"],
      [59.5, "60-69%"],
      [69.5, "70-79%"],
      [79.5, "80-89%"],
      [89.5, "90%+"],
    ] as const) {
      const html = renderHeatmap([{ ...fable51("snap"), exact: rate }]);
      const printed = Math.round(rate);
      const surface = getPerformanceSurfaceColor(printed);
      const text = getPerformanceTextColor(printed);
      expect(html).toContain(`>${printed}%</div>`);
      expect(html).toContain(`background-color:${surface};color:${text}`);
      expect(html).toContain(`style="color:${text}">${printed}%</span>`);
      expect(html).toContain(`background-color:${surface}"></span>${label}`);
    }
  });

  test("averages and row order use raw rates even when the cells look identical", () => {
    // Both rows display 79 and 80. Their means are 79.45 and 79.5.
    const html = renderHeatmap([
      { ...fable51("snap"), model: "a", exact: 79.4 },
      { ...fable51("snap"), model: "b", exact: 79.5 },
      { ...fable51("ssi"), model: "a", exact: 79.4 },
      { ...fable51("ssi"), model: "b", exact: 79.6 },
    ]);
    const averages = [...html.matchAll(/style="color:[^"]+">(\d+)%<\/span>/g)];
    expect(averages.map((match) => match[1])).toEqual(["80", "79"]);
  });

  test("a model with no readable answer reads as no answers, not 0%", () => {
    const wrong = { ...fable51("snap"), model: "a", exact: 0, within1pct: 0, score: 0 };
    const silent = { ...wrong, model: "b", mae: null, nParsed: 0, coverage: 0 };
    const right = { ...wrong, model: "c", exact: 100 };
    const html = renderHeatmap([wrong, silent, right]);
    expect(html.match(/>0%<\/div>/g)).toHaveLength(1);
    expect(html.match(/>No answers<\/div>/g)).toHaveLength(1);
    // It still counts as a miss in the average.
    expect(html).toContain(">33%</span>");
    expect(html).toContain("The averages count it as 0%.");
    expect(renderHeatmap([wrong, right])).not.toContain("No answers");
  });

  test("metric help uses currency-neutral units and requires matching flags", () => {
    for (const { description } of HEATMAP_METRICS) {
      expect(description).not.toMatch(/\$|dollar/i);
      expect(description).toContain("Eligibility flags must match exactly");
    }
    expect(renderHeatmap([fable51("snap")])).not.toContain("household dollars");
  });

  test("the definitions state the zero-reference rule the scorers apply", () => {
    // A $0.14 answer to a $0 reference is within $1, so it earns exact and
    // within-1% credit, but the bounded score demands an exact zero.
    const row =
      bench.scenarioPredictions["scenario_102"]["self_employment_tax"][
        "claude-haiku-4.5"
      ];
    expect(row.groundTruth).toBe(0);
    expect(row.prediction).toBeCloseTo(0.14, 2);
    expect(row.within1pct).toBe(100);
    expect(row.exact).toBe(100);
    expect(row.score).toBe(0);
    expect(scorePrediction("self_employment_tax", "us", 0, 0.14)).toBe(0);
    expect(scorePrediction("self_employment_tax", "us", 0, 0)).toBe(1);
    const byId = Object.fromEntries(HEATMAP_METRICS.map((m) => [m.id, m.description]));
    expect(byId.within1pct).toContain("within 1% of the accepted amount");
    expect(byId.within1pct).toContain(
      "within one currency unit when that amount is zero",
    );
    expect(byId.score).toContain(
      "nonzero answer scores zero when that amount is zero",
    );
    expect(byId.exact).toContain(
      "within one currency unit of the accepted amount",
    );
  });
});
