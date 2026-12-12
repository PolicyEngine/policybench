/**
 * Properties of the dashboard helpers on synthetic boards
 * - heatmapValue preserves each requested percentage, including zero, and uses broader rates only for missing fields.
 * - headlineExactLeader selects a highest finite no-tools exact rate in the requested country in any row order.
 * - medicaidEligibilityAccuracy weights people within each model, then reports the median and lowest model accuracy.
 * - buildProgramOptions lists each no-tools output group once across models and household members.
 * - resolveActiveProgramIds keeps available groups, defaults empty or stale selections to all and resolves idempotently.
 * - toggleProgramSelection flips only the chosen option and never removes the last active program.
 * - isCurrentBoard and modelPageHref preserve the model ID and carry dataset context only for archived boards.
 * - urlForDatasetVersion replaces stale dataset queries or removes them for the default while retaining other URL state.
 * - loadLatestVersion delivers only the newest result or error for a mounted reader in either completion order.
 */
import { expect, test } from "bun:test";
import fc from "fast-check";

import { isCurrentBoard, modelPageHref } from "../src/lib/boardScope";
import {
  headlineExactLeader,
  medicaidEligibilityAccuracy,
} from "../src/lib/expandMetrics";
import { heatmapValue } from "../src/lib/heatmapMetric";
import {
  buildProgramOptions,
  programIsActive,
  resolveActiveProgramIds,
  toggleProgramSelection,
} from "../src/lib/programFilters";
import {
  loadLatestVersion,
  urlForDatasetVersion,
} from "../src/lib/versionSelection";
import type {
  BenchData,
  CountryCode,
  HeatmapEntry,
  ModelStat,
} from "../src/types";

const options = { seed: 42, numRuns: 200 };
const percent = fc.oneof(
  fc.constantFrom(0, 100),
  fc.integer({ min: 0, max: 100_000 }).map((n) => n / 1000),
);
const optionalPercent = fc.option(percent, { nil: undefined });

function entry(variable: string, model = "a", n = 1): HeatmapEntry {
  return {
    variable, model, n, nParsed: n, condition: "no_tools",
    score: 0, mae: 0, coverage: 100,
  };
}

function bench(
  country: CountryCode,
  modelStats: ModelStat[],
  heatmap: HeatmapEntry[] = [],
): BenchData {
  return {
    country, modelStats, heatmap, programStats: [], scenarios: {},
    scenarioPredictions: {}, failureModes: { programs: [], households: [] },
  };
}

test("heatmap cells show the selected metric even when it is zero", () => {
  fc.assert(
    fc.property(percent, optionalPercent, optionalPercent, (score, exact, within1pct) => {
      const cell = { ...entry("snap"), score, exact, within1pct };
      expect(heatmapValue(cell, "score")).toBe(score);
      expect(heatmapValue(cell, "exact")).toBe(exact ?? score);
      expect(heatmapValue(cell, "within1pct")).toBe(within1pct ?? exact ?? score);
    }),
    options,
  );
});

test("the expand headline names a model tied for highest exact match", () => {
  const rates = fc.array(fc.tuple(percent, percent), { minLength: 1 });
  fc.assert(
    fc.property(rates, fc.constantFrom<CountryCode>("us", "uk"), (pairs, country) => {
      const rows = pairs.map(([exact, score], i) => ({
        model: String(i), condition: "no_tools", exact, score, n: 10, nParsed: 10,
      }));
      const best = Math.max(...rows.map((row) => row.exact));
      const other = country === "us" ? "uk" : "us";
      const distractor = { ...rows[0], model: "other", exact: 100 };
      const candidates = [
        { ...distractor, condition: "tools" },
        { ...distractor, model: "missing", exact: undefined },
        { ...distractor, model: "nonfinite", exact: Infinity },
        ...rows,
      ];
      for (const order of [candidates, [...candidates].reverse()]) {
        const countries = {
          [country]: bench(country, order),
          [other]: bench(other, [distractor]),
        };
        const leader = headlineExactLeader({ countries }, country);
        if (country === "us") {
          expect(headlineExactLeader({ countries })).toEqual(leader);
        }
        expect(leader.exact).toBe(best);
        const winners = rows.filter((row) => row.exact === best);
        expect(winners.map((row) => row.model)).toContain(leader.model);
      }
    }),
    options,
  );
});

test("Medicaid summaries count people within models and models equally", () => {
  const people = fc.array(fc.boolean(), { minLength: 1, maxLength: 12 });
  const models = fc.array(fc.tuple(people, people), { minLength: 1, maxLength: 10 });
  const accuracy = (answers: boolean[]) => 100 * answers.filter(Boolean).length / answers.length;

  fc.assert(
    fc.property(models, (answers) => {
      // Each boolean represents one person's correct or incorrect classification.
      const heatmap = answers.flatMap(([heads, children], i) => [
        { ...entry("head_medicaid_eligible", String(i), heads.length), accuracy: accuracy(heads) },
        { ...entry("child1_medicaid_eligible", String(i), children.length), exact: accuracy(children) },
      ]);
      const us = bench("us", [], [
        ...heatmap,
        { ...entry("head_chip_eligible", "0"), accuracy: 100 },
        { ...entry("head_medicaid_eligible", "0"), condition: "tools", accuracy: 0 },
      ]);
      const rates = answers.map(([a, b]) => accuracy([...a, ...b])).sort((a, b) => a - b);
      const mid = (rates.length - 1) / 2;
      const summary = medicaidEligibilityAccuracy({ countries: { us } });
      expect(summary.weakest).toBeCloseTo(rates[0], 10);
      expect(summary.median).toBeCloseTo((rates[Math.floor(mid)] + rates[Math.ceil(mid)]) / 2, 10);
    }),
    options,
  );
});

const wic = "person_wic_eligible";
const programs = [wic, "snap", "ssi"];

test("the filter offers one option per no-tools group", () => {
  const outputs = fc.array(
    fc.constantFrom("head_wic_eligible", "spouse_wic_eligible", "snap", "ssi"),
  );
  fc.assert(
    fc.property(outputs, (variables) => {
      const data = bench("us", [], [
        ...variables.map((variable, i) => entry(variable, String(i))),
        { ...entry("head_medicaid_eligible"), condition: "tools" },
      ]);
      const expected = new Set(variables.map((v) => v.endsWith("_wic_eligible") ? wic : v));
      const ids = buildProgramOptions(data).map((option) => option.variable);
      expect(ids.sort()).toEqual([...expected].sort());
    }),
    options,
  );
});

const subsets = programs.reduce<string[][]>(
  (sets, id) => [...sets, ...sets.map((set) => [...set, id])],
  [[]],
);

for (const available of subsets) {
  test.each(subsets.map((selected) => ({ selected })))(
    `resolve and toggle selections from [${available}] with %j`,
    ({ selected }) => {
      const matching = selected.filter((id) => available.includes(id));
      const expected = new Set(matching.length ? matching : available);
      const aliases = selected.map((id) => id === wic ? "head_wic_eligible" : id);
      const active = resolveActiveProgramIds(available, new Set(aliases));
      expect(active).toEqual(expected);
      expect(resolveActiveProgramIds(available, active)).toEqual(expected);
      expect(programIsActive(active, "spouse_wic_eligible")).toBe(expected.has(wic));

      for (const id of available) {
        const next = toggleProgramSelection(available, new Set(aliases), id);
        const after = new Set(expected);
        if (!after.has(id)) after.add(id);
        else if (after.size > 1) after.delete(id);
        expect(resolveActiveProgramIds(available, next)).toEqual(after);
      }
    },
  );
}

const identifier = fc.string({ maxLength: 24 }).map((s) => `id-${s}`);
const base = "https://example.org";

test("model links round-trip IDs and only carry archived context", () => {
  fc.assert(
    fc.property(identifier, identifier, (model, live) => {
      for (const version of [live, `archive/${live}`]) {
        const link = new URL(modelPageHref(model, version, live), base);
        expect(isCurrentBoard(version, live)).toBe(version === live);
        expect(link.origin).toBe(base);
        expect(link.pathname.split("/").map(decodeURIComponent)).toEqual(["", "model", model]);
        expect(link.searchParams.getAll("dataset")).toEqual(version === live ? [] : [version]);
      }
    }),
    options,
  );
});

test("changing datasets preserves the shared view and replaces stale queries", () => {
  fc.assert(
    fc.property(identifier, identifier, (live, cell) => {
      const start = new URL("/?country=us&dataset=a&dataset=b#models", base);
      start.searchParams.set("cell", cell);
      for (const version of [live, `archived+${live}`]) {
        const href = urlForDatasetVersion(start.href, version, live);
        const url = new URL(href);
        expect(url.searchParams.getAll("dataset")).toEqual(version === live ? [] : [version]);
        url.searchParams.delete("dataset");
        const original = new URL(start);
        original.searchParams.delete("dataset");
        expect(url.href).toBe(original.href);
        expect(urlForDatasetVersion(href, version, live)).toBe(href);
      }
    }),
    options,
  );
});

const flags = [false, true];
const races = flags.flatMap((firstFails) =>
  flags.flatMap((lastFails) =>
    flags.flatMap((latestFirst) =>
      flags.map((mounted) => ({ firstFails, lastFails, latestFirst, mounted })),
    ),
  ),
);

test.each(races)("only the most recent mounted load can notify the reader %j", async ({
  firstFails, lastFails, latestFirst, mounted,
}) => {
  const sequence = { current: 0 };
  const reader = { current: true };
  const events: string[] = [];
  const finish = [firstFails, lastFails].map((fails, i) => {
    const { promise, resolve, reject } = Promise.withResolvers<number>();
    loadLatestVersion(
      sequence,
      reader,
      () => promise,
      (id) => events.push(`loaded ${id}`),
      (id) => events.push(`failed ${id}`),
    );
    return () => (fails ? reject(i) : resolve(i));
  });
  reader.current = mounted;
  for (const index of latestFirst ? [1, 0] : [0, 1]) {
    finish[index]();
    await Promise.resolve();
  }
  expect(events).toEqual(mounted ? [lastFails ? "failed 1" : "loaded 1"] : []);
});
