/**
 * Ranking properties for distinct model IDs and percentage scores
 * - rankWithRecomputedScores ranks exactly the models with a new score, including zero, highest first.
 * - rankWithFallbackScore ranks every model by the selected metric regardless of input order.
 * - Adding a scored model to rankWithRecomputedScores preserves the other models' relative order.
 * - wouldRank places any hypothetical exact percentage at its first matching position on the expanded board.
 * - wouldRank gives ties the same rank and skips every tied row for the next lower score.
 * - modelScoresForView ranks only finite no-tools scores for the selected country and weighting.
 * - viewSupportsSelected requires complete, nonempty no-tools data for either alternative weighting.
 * - scorePrediction gives bounded credit that falls with relative error up to 100% for signed amounts.
 * - scorePrediction awards credit for a zero reference or binary flag only on an exact answer.
 */
import { expect, test } from "bun:test";
import fc from "fast-check";

import {
  rankWithFallbackScore,
  rankWithRecomputedScores,
} from "../src/lib/leaderboardRows";
import { scorePrediction } from "../src/lib/scoring";
import {
  modelScoresForView,
  viewSupportsSelected,
  type ModelScore,
} from "../src/lib/sensitivity";
import { wouldRank } from "../src/lib/wouldRank";
import type { BenchData, CountryCode, ModelStat } from "../src/types";
import references from "./fixtures/nonpositive-references.json";

const options = { seed: 42, numRuns: 200 };
const percent = fc.oneof(
  fc.constantFrom(0, 50, 100),
  fc.integer({ min: 0, max: 100_000 }).map((n) => n / 1000),
);

function model(id: string, score: number, exact?: number): ModelStat {
  return { model: id, condition: "no_tools", score, exact, n: 10, nParsed: 10 };
}

const optionalPercent = fc.option(percent, { nil: undefined });
const board = fc.array(fc.tuple(percent, optionalPercent)).map((pairs) =>
  pairs.map(([score, exact], i) => model(String(i), score, exact)),
);

// Compare membership and order separately so tied models can appear in either order.
function expectBoard(rows: ModelScore[], expected: Map<string, number>) {
  expect(rows).toHaveLength(expected.size);
  const actual = new Map(rows.map(({ model, score }) => [model, score]));
  expect(actual).toEqual(expected);
  expect(rows.map((row) => row.score)).toEqual(
    [...expected.values()].sort((a, b) => b - a),
  );
}

test("recomputed ranks keep zero and exclude unscored models", () => {
  const inputs = fc.array(fc.tuple(percent, optionalPercent));
  fc.assert(
    fc.property(inputs, percent, (pairs, extra) => {
      const models = pairs.map(([score], i) => model(String(i), score));
      const scores = new Map<string, number>();
      pairs.forEach(([, score], i) => {
        if (score !== undefined) scores.set(String(i), score);
      });
      const expanded = new Map(scores).set("new", extra);
      const rows = rankWithRecomputedScores(models, expanded);
      expectBoard(rows, scores);
      expectBoard(rankWithRecomputedScores([...models].reverse(), expanded), scores);
      const added = rankWithRecomputedScores(
        [...models, model("new", 0)],
        expanded,
      );
      expectBoard(added, expanded);
      expect(added.filter((row) => row.model !== "new")).toEqual(rows);
    }),
    options,
  );
});

const exactScore = (row: ModelStat) => row.exact ?? 0;

test("fallback ranks use the chosen metric in either input order", () => {
  fc.assert(
    fc.property(board, (models) => {
      const scores = new Map(models.map((row) => [row.model, exactScore(row)]));
      expectBoard(rankWithFallbackScore(models, exactScore), scores);
      expectBoard(rankWithFallbackScore([...models].reverse(), exactScore), scores);
    }),
    options,
  );
});

test("wouldRank agrees with inserting an unrounded exact score", () => {
  fc.assert(
    fc.property(board, percent, (models, exact) => {
      const expanded = [...models, model("new", 0, exact)];
      const rows = rankWithFallbackScore(expanded, exactScore);
      const position = rows.findIndex((row) => row.score === exact) + 1;
      expect(wouldRank(exact, models)).toBe(position);
      expect(wouldRank(exact, [...models].reverse())).toBe(position);
    }),
    options,
  );
});

test("ties share first place and count separately ahead of a lower score", () => {
  const thousandths = fc.integer({ min: 1, max: 100_000 });
  const tieSize = fc.integer({ min: 2, max: 50 });
  fc.assert(
    fc.property(thousandths, tieSize, (n, count) => {
      const exact = n / 1000;
      const lower = (n - 1) / 1000;
      const tied = Array.from({ length: count }, () => ({ exact }));
      const rows = [...tied, { exact: lower }, { exact: null }];
      expect(wouldRank(exact, rows)).toBe(1);
      expect(wouldRank(lower, rows)).toBe(count + 1);
    }),
    options,
  );
});

function bench(country: CountryCode, modelStats: ModelStat[]): BenchData {
  return {
    country,
    modelStats,
    scenarios: {},
    scenarioPredictions: {},
    programStats: [],
    heatmap: [],
    failureModes: { programs: [], households: [] },
  };
}

const viewScore = fc.oneof(optionalPercent, fc.constantFrom(NaN, Infinity));
const viewRows = fc.array(
  fc.record({
    boundedScore: viewScore,
    aggregateScore: viewScore,
    equalScore: viewScore,
  }),
);

for (const [view, field] of [
  ["household", "boundedScore"],
  ["aggregate", "aggregateScore"],
  ["equal", "equalScore"],
] as const) {
  test(`${view} ranks available no-tools scores in the selected country`, () => {
    fc.assert(
      fc.property(viewRows, (values) => {
        const stats = values.map((v, i) => ({ ...model(String(i), 99), ...v }));
        const scores = new Map<string, number>();
        for (const row of stats) {
          const value = row[field];
          if (value !== undefined && Number.isFinite(value)) {
            scores.set(row.model, value);
          }
        }
        const other = { ...model("other", 100), [field]: 100 };
        for (const country of ["us", "uk"] as const) {
          const selected = bench(country, [
            ...stats,
            { ...other, condition: "web_search" },
            { ...model("missing", 0), condition: "web_search" },
          ]);
          const countries = { us: bench("us", [other]), uk: bench("uk", [other]) };
          countries[country] = selected;
          expectBoard(modelScoresForView({ countries }, view, country), scores);
          if (view !== "household") {
            expect(viewSupportsSelected({ countries }, view, country)).toBe(
              scores.size > 0 && scores.size === stats.length,
            );
          }
        }
      }),
      options,
    );
  });
}

test("signed amounts earn the same bounded credit for equal relative errors", () => {
  const units = fc.integer({ min: 1, max: 100_000 });
  fc.assert(
    fc.property(units, fc.nat(200), (unit, errorPct) => {
      for (const truth of [-100 * unit, 100 * unit]) {
        for (const error of [-errorPct * unit, errorPct * unit]) {
          const credit = scorePrediction("snap", "us", truth, truth + error);
          expect(credit).toBeCloseTo(Math.max(0, 100 - errorPct) / 100, 12);
        }
      }
    }),
    options,
  );
});

const zero = references.zero_unparsed.snap["model-a"];
for (const [variable, truth] of [
  ["snap", zero.groundTruth],
  ["head_medicaid_eligible", 0],
  ["head_medicaid_eligible", 1],
] as const) {
  test(`${variable} at ${truth} requires an exact answer`, () => {
    for (const answer of [0, 1, 0.5, -1, 2, zero.prediction, undefined, NaN]) {
      const credit = scorePrediction(variable, "us", truth, answer);
      expect(credit).toBe(Number(answer === truth));
    }
  });
}
