import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import fc from "fast-check";

import rawData from "../src/data-summary.json";
import {
  excludedOutputEngineSentence,
  excludedOutputsByEngine,
} from "../src/lib/referenceEngine";
import type { DashboardBundle, ReferenceExclusion } from "../src/types";

const board = (rawData as unknown as DashboardBundle).countries.us;
const exclusions = board.referenceExclusions ?? [];

function compare(a: string, b: string): number {
  const left = a.split(".").map(Number);
  const right = b.split(".").map(Number);
  for (let i = 0; i < Math.max(left.length, right.length); i += 1) {
    const diff = (left[i] ?? 0) - (right[i] ?? 0);
    if (diff !== 0) return diff;
  }
  return 0;
}

const version = fc
  .tuple(fc.nat(3), fc.nat(800), fc.nat(20))
  .map((parts) => parts.join("."));
const exclusionList = fc.array(
  version.map(
    (v) => ({ engineVersion: `policyengine-us ${v}` }) as ReferenceExclusion,
  ),
  { maxLength: 60 },
);

describe("excludedOutputsByEngine properties", () => {
  test("the counts partition the exclusions by version, oldest first", () => {
    fc.assert(
      fc.property(exclusionList, (list) => {
        const groups = excludedOutputsByEngine(list);
        // Every exclusion is counted once, under its own version.
        expect(groups.reduce((sum, [, count]) => sum + count, 0)).toBe(
          list.length,
        );
        for (const [v, count] of groups) {
          expect(count).toBeGreaterThan(0);
          expect(
            list.filter((e) => e.engineVersion === `policyengine-us ${v}`)
              .length,
          ).toBe(count);
        }
        // Versions are distinct and in numeric (not string) order.
        const versions = groups.map(([v]) => v);
        expect(new Set(versions).size).toBe(versions.length);
        for (let i = 1; i < versions.length; i += 1) {
          expect(compare(versions[i - 1], versions[i])).toBeLessThan(0);
        }
        // Order of the input does not matter.
        expect(excludedOutputsByEngine([...list].reverse())).toEqual(groups);
      }),
    );
  });

  test("the sentence states every count once and the total", () => {
    fc.assert(
      fc.property(exclusionList, (list) => {
        const sentence = excludedOutputEngineSentence(list, null);
        if (list.length === 0) {
          expect(sentence).toBeNull();
          return;
        }
        if (list.length === 1) {
          expect(sentence).toStartWith("The one excluded output keeps");
        } else {
          expect(sentence).toStartWith(
            `The ${list.length.toLocaleString("en-US")} excluded outputs keep`,
          );
          for (const [, count] of excludedOutputsByEngine(list)) {
            expect(sentence).toContain(`${count.toLocaleString("en-US")} `);
          }
        }
        for (const [v] of excludedOutputsByEngine(list)) {
          expect(sentence).toContain(v);
        }
        expect(sentence).not.toContain("gives a different one");
      }),
    );
  });

  const on = (...versions: string[]) =>
    versions.map(
      (v) => ({ engineVersion: `policyengine-us ${v}` }) as ReferenceExclusion,
    );

  test("the sentence reads right for no excluded output, one and several", () => {
    expect(excludedOutputEngineSentence([], "2.60.0")).toBeNull();
    expect(excludedOutputEngineSentence(undefined, "2.60.0")).toBeNull();
    expect(excludedOutputEngineSentence(on("2.15.17"), "2.60.0")).toBe(
      "The one excluded output keeps the value it was decided on (computed with policyengine-us 2.15.17), even if 2.60.0 gives a different one.",
    );
    expect(
      excludedOutputEngineSentence(on("2.15.17", "1.755.4", "2.15.17"), "2.60.0"),
    ).toBe(
      "The 3 excluded outputs keep the values they were decided on (1 computed with policyengine-us 1.755.4, 2 with 2.15.17), even where 2.60.0 gives a different one.",
    );
  });

  test("a value the reference engine gave is not said to differ on it", () => {
    expect(excludedOutputEngineSentence(on("2.60.0"), "2.60.0")).toBe(
      "The one excluded output keeps the value it was decided on (computed with policyengine-us 2.60.0).",
    );
    expect(excludedOutputEngineSentence(on("2.60.0", "2.60.0"), "2.60.0")).toBe(
      "The 2 excluded outputs keep the values they were decided on (2 computed with policyengine-us 2.60.0).",
    );
    // One older value among them is enough.
    expect(
      excludedOutputEngineSentence(on("2.60.0", "2.15.17"), "2.60.0"),
    ).toContain("even where 2.60.0 gives a different one");
  });

  test("numeric version order beats string order", () => {
    expect(
      excludedOutputsByEngine([
        { engineVersion: "policyengine-us 2.15.17" },
        { engineVersion: "policyengine-us 1.755.4" },
        { engineVersion: "policyengine-us 2.9.0" },
      ] as ReferenceExclusion[]).map(([v]) => v),
    ).toEqual(["1.755.4", "2.9.0", "2.15.17"]);
  });
});

/**
 * The paper's count of excluded outputs by engine, oldest first, from any form
 * paper_results.excluded_outputs_by_engine_sentence writes. It lists the counts
 * in brackets for several engines, and names the one engine without them.
 */
function countsInPaper(text: string): Array<[string, number]> {
  const stated = text
    .replace(/\s+/g, " ")
    .match(
      /The ([\d,]+|one) excluded outputs? keeps? the values? (?:they were|it was) decided on(?: \(([^)]+)\)|, computed with policyengine-us (\d+(?:\.\d+)+))/,
    );
  if (!stated) return [];
  const number = (words: string) =>
    words === "one" ? 1 : Number(words.replaceAll(",", ""));
  const [, total, groups, engine] = stated;
  if (engine) return [[engine, number(total)]];
  return groups.split(", ").map((group) => {
    // "52 computed with policyengine-us 1.755.4", then "4 with 2.15.17". One
    // excluded output may go without its count.
    const [, count = "one", version] = group.match(
      /^(?:([\d,]+) )?(?:computed )?with (?:policyengine-us )?(\d+(?:\.\d+)+)$/,
    )!;
    return [version, number(count)];
  });
}

describe("excluded-output engines against the Python record", () => {
  test("reads the counts from every form the paper states them in", () => {
    const one = "The one excluded output keeps the value it was decided on";
    const several = "excluded outputs keep the values they were decided on";
    const forms: [string, [string, number][]][] = [
      ["No output is excluded from scoring.", []],
      [`${one}, computed with policyengine-us 2.15.17.`, [["2.15.17", 1]]],
      [`${one} (1 computed with policyengine-us 2.15.17).`, [["2.15.17", 1]]],
      [`${one} (computed with policyengine-us 2.15.17).`, [["2.15.17", 1]]],
      [
        `The 1,204 ${several}, computed with policyengine-us 2.15.17.`,
        [["2.15.17", 1204]],
      ],
      [
        `The 1,006 ${several} (1,002 computed with policyengine-us 1.755.4, 4 with 2.15.17).`,
        [
          ["1.755.4", 1002],
          ["2.15.17", 4],
        ],
      ],
      // The history of earlier moves uses close words and gives no counts.
      ["All stay excluded, each with the value it was decided on.", []],
    ];
    for (const [text, counts] of forms) {
      expect(countsInPaper(`Before. ${text} After.`)).toEqual(counts);
    }
  });

  test("the payload's counts are the ones the paper renders from the exclusion record", () => {
    // paper_results.excluded_outputs_by_engine_version counts the frozen
    // reference_exclusions.json; the rendered paper states its counts.
    const html = readFileSync(
      new URL("../public/paper/web/index.html", import.meta.url),
      "utf8",
    ).replace(/<[^>]+>/g, "");
    expect(excludedOutputsByEngine(exclusions)).toEqual(countsInPaper(html));
  });
});
