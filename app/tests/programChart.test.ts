import { describe, expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import ProgramBars, {
  PROGRAM_BAR_ROW_CLASS,
  PROGRAM_BAR_TRACK_CLASS,
} from "../src/components/ProgramBars";
import { formatShare, programBars } from "../src/lib/programChart";
import rawData from "../src/data-summary.json";
import type { DashboardBundle } from "../src/types";

const bench = (rawData as unknown as DashboardBundle).countries.us;
// Claude Fable 5.1's rate on federal income tax, as the payload has it.
const federalRate = bench.heatmap.find(
  (cell) =>
    cell.model === "claude-fable-5.1" &&
    cell.condition === "no_tools" &&
    cell.variable === "federal_income_tax_before_refundable_credits",
)!.exact!;

describe("program bars", () => {
  test("one bar per output group, descending by exact rate, with weight shares", () => {
    const bars = programBars(bench, "claude-fable-5.1");
    expect(bars.length).toBe(18);
    const rates = bars.map((b) => b.exact ?? 0);
    expect(rates).toEqual([...rates].sort((a, b) => b - a));
    const federal = bars.find(
      (b) => b.variable === "federal_income_tax_before_refundable_credits",
    )!;
    expect(federal.exact).toBeCloseTo(federalRate, 6);
    expect(federal.weightShare).toBeCloseTo(0.191, 2);
    const total = bars.reduce((sum, b) => sum + (b.weightShare ?? 0), 0);
    expect(total).toBeCloseTo(1, 3);
    expect(formatShare(federal.weightShare)).toBe("19%");
    expect(formatShare(0.041)).toBe("4.1%");
    expect(formatShare(null)).toBe("");
  });

  test("renders every program with its rate and share", () => {
    const bars = programBars(bench, "claude-fable-5.1");
    const html = renderToStaticMarkup(
      createElement(ProgramBars, { bars, country: "us" }),
    );
    expect(html.match(/<li /g)?.length).toBe(18);
    expect(html).toContain("Federal tax before refundable credits");
    expect(html).toContain(`>${federalRate.toFixed(1)}%<`);
    expect(html).toContain(">19%<");
    expect(html).toContain(`${federalRate.toFixed(1)}% exact`);
    expect(html).toContain(`width:${federalRate}%`);
  });

  test("a child-only group's share precedes household rescaling", () => {
    const headStart = programBars(bench, "claude-fable-5.1").find(
      (bar) => bar.variable === "person_head_start_eligible",
    )!;
    expect(headStart.n).toBe(38);
    expect(headStart.weightShare).toBeCloseTo(0.011844, 6);
    const html = renderToStaticMarkup(
      createElement(ProgramBars, { bars: [headStart], country: "us" }),
    );
    expect(html).toContain('aria-label="Unweighted exact-match rate by program"');
    expect(html).toContain(`${headStart.exact!.toFixed(1)}% exact (unweighted)`);
    expect(html).toContain(
      "1.2% of population weights before rescaling for each household",
    );
    expect(html).toContain(
      'title="Share of population weights before rescaling for each household"',
    );
    expect(html).not.toContain("headline weight");
  });

  test("missing weights leave rates visible without a share or its tooltip", () => {
    const bars = programBars(
      { ...bench, globalWeights: undefined },
      "claude-fable-5.1",
    );
    expect(bars.every((bar) => bar.weightShare === null)).toBe(true);
    const html = renderToStaticMarkup(
      createElement(ProgramBars, { bars, country: "us" }),
    );
    expect(html).toContain(`>${federalRate.toFixed(1)}%<`);
    expect(html).not.toContain("population weights");
    expect(html).not.toContain("headline weight");
  });

  test("narrow rows stack the bar under the label; wide rows reserve a bar track", () => {
    // Below `sm` the row has three columns (label, rate, share) and the bar
    // spans the full width on its own line, ordered after the numbers, so a
    // 320px viewport never squeezes the bar track to zero. From `sm` up the
    // label column is capped and the bar track keeps a 6rem minimum.
    const row = PROGRAM_BAR_ROW_CLASS.split(" ");
    expect(row).toContain("grid-cols-[minmax(0,1fr)_3.5rem_3rem]");
    expect(row).toContain(
      "sm:grid-cols-[minmax(0,14rem)_minmax(6rem,1fr)_3.5rem_3rem]",
    );
    const track = PROGRAM_BAR_TRACK_CLASS.split(" ");
    expect(track).toContain("col-span-full");
    expect(track).toContain("order-last");
    expect(track).toContain("sm:col-span-1");
    expect(track).toContain("sm:order-none");
    const bars = programBars(bench, "claude-fable-5.1");
    const html = renderToStaticMarkup(
      createElement(ProgramBars, { bars, country: "us" }),
    );
    expect(html.match(/order-last col-span-full/g)?.length).toBe(18);
  });
});
