import { describe, expect, test } from "bun:test";
import fc from "fast-check";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import ModelLeaderboard from "../src/components/ModelLeaderboard";
import {
  canonicalScoreByModel,
  type CanonicalScoreInput,
} from "../src/lib/canonicalScore";
import { rankWithRecomputedScores } from "../src/lib/leaderboardRows";
import { leaderboardScores } from "../src/lib/leaderboardScores";
import { zeroBaseline } from "../src/lib/zeroBaseline";
import type { BenchData, GlobalWeightsByView } from "../src/types";

// The second model supplies an independent all-zero answer set.
function output(groundTruth: number, scored = true) {
  return {
    "claude-fable-5": { groundTruth, scored, prediction: 20, error: null },
    control: { groundTruth, scored, prediction: 0, error: null },
  };
}

const weights: GlobalWeightsByView = {
  household: { snap: 3, person_medicaid_eligible: 1, ssi: 2 },
  aggregate: { snap: 1, person_medicaid_eligible: 3, ssi: 2 },
  equal: { snap: 1, person_medicaid_eligible: 1, ssi: 1 },
};
const input: CanonicalScoreInput = {
  scenarioPredictions: {
    a: {
      snap: output(0),
      head_medicaid_eligible: output(1),
      child1_medicaid_eligible: output(0),
      ssi: output(20, false),
    },
    b: { snap: output(-20), ssi: output(1) },
  },
  weights: weights.household,
  country: "us",
  activeProgramIds: new Set(Object.keys(weights.household)),
  field: "exact",
  referenceFilter: "all",
};

describe("leaderboard scores", () => {
  const data = {
    country: input.country,
    globalWeights: weights,
    scenarioPredictions: {
      ...input.scenarioPredictions,
      // A partial match separates continuous credit from the two hit rates.
      c: { snap: output(25) },
    },
  };

  test("uses the same controls for models and the zero baseline", () => {
    for (const effectiveView of ["household", "aggregate", "equal"] as const) {
      for (const referenceFilter of ["all", "positives", "zeros"] as const) {
        for (const scoringMode of ["exact", "within1pct", "continuous"] as const) {
          const slice = {
            ...input,
            scenarioPredictions: data.scenarioPredictions,
            weights: weights[effectiveView],
            field: scoringMode,
            referenceFilter,
          };
          const result = leaderboardScores({
            data,
            effectiveView,
            activeProgramIds: input.activeProgramIds,
            referenceFilter,
            scoringMode,
          });
          expect(result?.baseline).toEqual(zeroBaseline(slice));
          expect(result?.scores).toEqual(canonicalScoreByModel(slice));
        }
      }
    }
  });
});

describe("zero baseline", () => {
  test("matches a zero-answer model across views, filters and metrics", () => {
    for (const view of Object.values(weights)) {
      for (const referenceFilter of ["all", "positives", "zeros"] as const) {
        for (const field of ["exact", "within1pct", "continuous"] as const) {
          const slice = { ...input, weights: view, referenceFilter, field };
          expect(zeroBaseline(slice).score).toBe(
            canonicalScoreByModel(slice).get("control"),
          );
        }
      }
    }
  });

  test("exact matches every kept zero", () => {
    expect(zeroBaseline({ ...input, referenceFilter: "zeros" })).toEqual({
      score: 100,
      nonzero: 0,
      total: 2,
    });
  });

  test("misses nonzero amounts beyond one unit in both hit rates", () => {
    for (const field of ["exact", "within1pct"] as const) {
      expect(
        zeroBaseline({
          ...input,
          field,
          referenceFilter: "positives",
          activeProgramIds: new Set(["snap"]),
        }),
      ).toEqual({ score: 0, nonzero: 1, total: 1 });
    }
  });

  test("counts concrete outputs once, excluding unscored rows", () => {
    expect(zeroBaseline(input)).toMatchObject({ nonzero: 3, total: 5 });
    const slice = {
      ...input,
      activeProgramIds: new Set(["person_medicaid_eligible"]),
    };
    expect(zeroBaseline(slice)).toEqual({ score: 50, nonzero: 1, total: 2 });
    expect(zeroBaseline(slice).score).not.toBe(zeroBaseline(input).score);
    expect(zeroBaseline(slice).score).toBe(
      canonicalScoreByModel(slice).get("control"),
    );
  });

  test("skips missing weights and households with no scoring weight", () => {
    expect(zeroBaseline({ ...input, weights: { snap: 0, ssi: 1 } })).toEqual({
      score: 100,
      nonzero: 2,
      total: 2,
    });
    expect(zeroBaseline({ ...input, weights: { snap: 0 } })).toEqual({
      score: undefined,
      nonzero: 0,
      total: 0,
    });
  });

  test("ignores model predictions and works with sparse model coverage", () => {
    fc.assert(
      fc.property(fc.integer(), fc.option(fc.integer()), (truth, prediction) => {
        const slice = {
          ...input,
          scenarioPredictions: {
            a: { snap: { only: { groundTruth: truth, prediction, error: null } } },
            b: { snap: { other: output(0).control } },
          },
        };
        const control = canonicalScoreByModel({
          ...slice,
          scenarioPredictions: {
            a: { snap: output(truth) },
            b: { snap: output(0) },
          },
        });
        expect(zeroBaseline(slice)).toEqual({
          score: control.get("control"),
          total: 2,
          nonzero: Number(truth !== 0),
        });
      }),
    );
  });
});

const board: BenchData = {
  country: "us",
  scenarios: {},
  modelStats: ["claude-fable-5", "control"].map((model, index) => ({
    model,
    condition: "no_tools",
    score: index * 100,
    exact: index * 100,
    n: 1,
    nParsed: 1,
  })),
  programStats: [],
  heatmap: [],
  failureModes: { programs: [], households: [] },
  scenarioPredictions: { a: { snap: output(0) } },
  globalWeights: weights,
};

function render(data: BenchData) {
  return renderToStaticMarkup(
    createElement(ModelLeaderboard, {
      data,
      selectedView: data.country,
      dashboard: { countries: { [data.country]: data } },
      versionId: "test",
      liveVersionId: "test",
      programOptions: [],
      activeProgramIds: input.activeProgramIds,
      activeProgramSummary: "All programs",
      onResetPrograms: () => {},
      onToggleProgram: () => {},
      onSelectOnlyProgram: () => {},
    }),
  );
}

describe("leaderboard reference line", () => {
  test("leaves model ranks, count, hypothetical rank and links unchanged", () => {
    const scores = canonicalScoreByModel({
      ...input,
      scenarioPredictions: board.scenarioPredictions,
    });
    const ranked = rankWithRecomputedScores(board.modelStats, scores);
    expect(ranked.map((row) => row.model)).toEqual([
      "control",
      "claude-fable-5",
    ]);
    const html = render(board);
    const fallback = render({ ...board, globalWeights: undefined });
    expect(html.match(/Always answers zero/g)).toHaveLength(1);
    expect(html).toContain(
      "Reference line, not a model: $0 or not eligible for every output",
    );
    expect(html).toContain(
      "0 of 1 scored outputs in this view have a nonzero reference.",
    );
    expect(html.slice(html.indexOf("Always answers zero"))).toContain("100.0%");
    for (const page of [html, fallback]) {
      expect(page).toContain("2 models, ranked by exact-match");
      expect(page.match(/aria-label="Rank [^"]+"/g)).toEqual([
        'aria-label="Rank 1, control, score 100.0%"',
        'aria-label="Rank 2, Claude Fable 5, score 0.0%"',
      ]);
      expect(page).toContain("would rank #2");
      expect(new Set(page.match(/href="\/model\/[^"]+"/g))).toEqual(
        new Set(['href="/model/control"', 'href="/model/claude-fable-5"']),
      );
    }
    expect(fallback).not.toContain("Always answers zero");
    expect(fallback).not.toContain("scored outputs in this view");
  });

  test("exposes the explanation in the row header and the precise score on hover", () => {
    const html = render(board);
    const explanation =
      "What a system would score by answering zero or “not eligible” for every output in this view. Most references on the board are zero, so this line shows how much a system earns by answering zero alone.";
    const header = html.slice(
      html.indexOf('role="rowheader"'),
      html.indexOf('role="cell"'),
    );
    expect(html).toContain(`title="${explanation}"`);
    expect(header).toContain(`<span class="sr-only">${explanation}</span>`);
    expect(html.slice(html.indexOf('role="cell"'))).toContain('title="100.00%"');
    expect(html).toContain(
      'title="Restrict to cases where the PolicyEngine reference is nonzero (the household receives the benefit or owes the tax). Most references are zero, so this filter keeps only the amounts a model has to compute."',
    );
  });

  test("formats both counts without a second live region", () => {
    const scenarioPredictions = Object.fromEntries(
      Array.from({ length: 1001 }, (_, i) => [i, { snap: output(i) }]),
    );
    const html = render({ ...board, scenarioPredictions });
    expect(html).toContain(
      "1,000 of 1,001 scored outputs in this view have a nonzero reference.",
    );
    expect(html.match(/aria-live="polite"/g)).toHaveLength(1);
  });

  test("uses the selected currency and omits an undefined score", () => {
    expect(render({ ...board, country: "uk" })).toContain("£0 or not eligible");
    const empty = render({ ...board, scenarioPredictions: {} });
    expect(empty).toContain("No weighted outputs match this filter.");
    expect(empty).not.toContain("Always answers zero");
    expect(empty).not.toContain("scored outputs in this view");
  });
});
