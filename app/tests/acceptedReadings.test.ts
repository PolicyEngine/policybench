import { describe, expect, test } from "bun:test";
import fc from "fast-check";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import AcceptedAnswersNote from "../src/components/AcceptedAnswersNote";
import ModelLeaderboard, {
  continuousHelp,
  scoringHelp,
} from "../src/components/ModelLeaderboard";
import ProgramHeatmap from "../src/components/ProgramHeatmap";
import ScenarioExplorer, {
  DetailContent,
  type DetailContentProps,
} from "../src/components/ScenarioExplorer";
import ModelPage from "../src/app/model/[id]/page";
import rawData from "../src/data-summary.json";
import registryJson from "../src/data.versions.json";
import { formatCurrency, markedAmounts, rowAmounts, sameAmount } from "../src/format";
import {
  SEVERAL_ANSWERS_RULE,
  acceptsSeveralAnswers,
  openFacts,
  readingsForOutput,
  scoredValue,
} from "../src/lib/acceptedReadings";
import { canonicalScoreByModel, withinOneUnit } from "../src/lib/canonicalScore";
import { HEATMAP_METRICS } from "../src/lib/heatmapMetric";
import {
  JUDGE_TEXT_ERRATA,
  rowSpan,
  saysOutputIsExcluded,
  type JudgeTextErratum,
} from "../src/lib/judgeTextErrata";
import { coverageAccuracy, hardestCases } from "../src/lib/modelPage";
import { zeroBaseline } from "../src/lib/zeroBaseline";
import type {
  BenchData,
  DashboardBundle,
  ReferenceReadings,
  ScenarioPrediction,
  ScenarioPredictionsByVariable,
} from "../src/types";
import centsVectors from "./fixtures/cents.json";

const reading = (text: string) => ({ text, source: "x" });
const plain = (html: string) => html.replace(/<[^>]+>/g, "");
const entry: ReferenceReadings = {
  scenarioId: "s1",
  facts: [
    {
      fact: "Who paid the premium.",
      outputs: ["snap", "tanf"],
      readings: [reading("The employer."), reading("The worker."), reading("Both.")],
    },
    {
      fact: "When the visit was.",
      outputs: ["head_wic_eligible"],
      readings: [reading("In June."), reading("In July.")],
    },
  ],
  rowCount: 6,
  acceptedValues: { snap: [288, 190, 90], tanf: [50, 0], head_wic_eligible: [1, 0] },
  pickedRows: { "1-0": { snap: 190, tanf: 0, head_wic_eligible: 1 } },
};
const row = (prediction: number, acceptedValue?: number, groundTruth = 288) => ({
  groundTruth,
  prediction,
  acceptedValue,
  error: null,
  scored: true,
});
// A list of accepted amounts, the one in use first, as the dialog writes it.
const inList = (values: number[]) =>
  markedAmounts(values[0], null, values, withinOneUnit);
/** Whether two texts are $1 apart or less, going by the digits on the page. */
const readsRight = (a: string, b: string) => {
  const digits = (text: string) => {
    const [whole, decimals = ""] = text.replace(/[^\d.-]/g, "").split(".");
    return BigInt(whole + decimals.padEnd(40, "0"));
  };
  const apart = digits(a) - digits(b);
  const one = BigInt(10) ** BigInt(40);
  return apart <= one && apart >= -one;
};
const input = {
  scenarioPredictions: {
    s1: {
      snap: { key: row(288), other: row(190, 190), wrong: row(190) },
      tanf: { key: row(50, undefined, 50), other: row(0, 0, 50), wrong: row(50, undefined, 50) },
    },
  },
  weights: { snap: 3, tanf: 1 },
  country: "us" as const,
  activeProgramIds: new Set(["snap", "tanf"]),
  referenceFilter: "all" as const,
  field: "exact" as const,
};

describe("accepted readings", () => {
  test("an accepted $0 replaces the reference", () => {
    expect(scoredValue({ groundTruth: 50, acceptedValue: 0 })).toBe(0);
    expect(scoredValue({ groundTruth: 50 })).toBe(50);
  });

  test("a model is scored against its own reading", () => {
    const scores = canonicalScoreByModel(input);
    expect(scores.get("key")).toBe(100);
    expect(scores.get("other")).toBe(100);
    expect(scores.get("wrong")).toBe(25);
  });

  test("zero and positive cases follow the reference for every model", () => {
    const scores = canonicalScoreByModel({ ...input, referenceFilter: "zeros" });
    expect(scores.size).toBe(0);
  });

  test("the zero line gets its best reading", () => {
    expect(zeroBaseline(input).score).toBe(0);
    expect(zeroBaseline(input, { s1: { snap: 190, tanf: 0 } }).score).toBe(25);
  });

  test("names the reading of each open fact that the model is scored under", () => {
    const picked = (variable: string, row?: string) =>
      openFacts(entry, variable, row).map((f) =>
        f.readings.filter((r) => r.picked).map((r) => r.text),
      );
    expect(picked("snap", "1-0")).toEqual([["The worker."]]);
    expect(picked("snap")).toEqual([["The employer."]]);
    // Only the facts that move the output are listed.
    expect(picked("head_wic_eligible", "2-1")).toEqual([["In July."]]);
    expect(openFacts(entry, "ssi", "1-0")).toEqual([]);
  });

  const note = (
    variable: string,
    scoredAgainst: number,
    changes = {},
    listed = true,
  ) => {
    const accepted: ReferenceReadings = { ...entry, ...changes };
    const isBinary = variable.endsWith("_eligible");
    const amounts = inList([scoredAgainst, ...accepted.acceptedValues[variable]]);
    return renderToStaticMarkup(
      createElement(AcceptedAnswersNote, {
        accepted,
        variable,
        scoredAgainst,
        pickedRow: "1-0",
        isBinary,
        currencySymbol: "$",
        listed,
        display: isBinary ? (value) => (value === 1 ? "Yes" : "No") : amounts,
      }),
    );
  };

  test("the note lists every amount, the one in use first", () => {
    const html = note("snap", 190);
    expect(html).toContain("3 different amounts can be right");
    expect(html).toContain(
      "Only that combination&#x27;s amount counts, give or take $1, so an amount between two listed ones can be wrong.",
    );
    expect(html).toContain("$288<span class=\"font-sans text-text-secondary\"> (the reference)");
    expect(html).toContain("$190<span class=\"font-sans text-text-secondary\"> (used for this model)");
    expect(html.indexOf("$190")).toBeLessThan(html.indexOf("$288"));
    expect(html).toContain("$90");
    expect(html).not.toContain("Show the other");
    expect(html.split("used for this model")).toHaveLength(3);
  });

  test("the note links to its household's ambiguities, on the board they're about", () => {
    const changes = { scenarioId: "scenario_076" };
    const href = 'href="/ambiguities?household=076"';
    expect(note("snap", 190, changes)).toContain(href);
    expect(note("snap", 190, changes, false)).not.toContain("/ambiguities");
  });

  test("a model scored on the reference sees both marks on one amount", () => {
    expect(note("snap", 288)).toContain("(the reference, used for this model)");
  });

  test("amounts that round to the same dollar show their cents", () => {
    const facts = [{ ...entry.facts[0], outputs: ["snap"] }];
    const html = note("snap", 190.4, {
      facts,
      acceptedValues: { snap: [190.2, 190.4, 0] },
    });
    for (const amount of ["$190.20", "$190.40", "$0"]) expect(html).toContain(amount);
    expect(note("snap", 190)).not.toContain("$190.00");
  });

  test("a long list folds, hides nothing in the page, and never the amount in use", () => {
    const snap = Array.from({ length: 20 }, (_, i) => i * 100);
    const facts = [{ ...entry.facts[0], outputs: ["snap"] }];
    const html = note("snap", 1900, { facts, acceptedValues: { snap } });
    expect(html).toContain("Show the other 12");
    expect(html.indexOf("$1,900")).toBeLessThan(html.indexOf("<button"));
    expect(html.split("$1,900")).toHaveLength(2);
    expect(html.split("<li class=\"font-")).toHaveLength(9);
  });

  test("amounts less than a cent apart are each listed, with their own marks", () => {
    // An answer of 191.2003 is right against the second and wrong against the first.
    const facts = [{ ...entry.facts[0], outputs: ["snap"] }];
    const snap = [190.2001, 190.2004, 95.5, 0];
    const html = note("snap", 190.2004, { facts, acceptedValues: { snap } });
    expect(html).toContain("4 different amounts can be right");
    expect(plain(html)).toContain("$190.2004 (used for this model)");
    expect(plain(html)).toContain("$190.2001 (the reference)");
    expect(plain(html)).toContain("$95.50");
    expect(html).not.toContain("(the reference, used for this model)");
  });

  test("no two different amounts read the same", () => {
    const near = [100, 100.004, 100.0040000001, 2.64, 1.64, -0.001, 0, 0.001, 7];
    const lists = [near, [1e-30, 0], [0.1 + 0.2, 0.3], [5, 6], [5.2, 5.4], [-1, 1]];
    for (const values of lists) {
      const texts = values.map(inList(values));
      expect(new Set(texts).size).toBe(new Set(values).size);
    }
    expect([5, 6].map(inList([5, 6]))).toEqual(["$5", "$6"]);
    expect([5.2, 5.4].map(inList([5.2, 5.4]))).toEqual(["$5.20", "$5.40"]);
    expect(inList(near)(7)).toBe("$7.00");
    expect(inList(near)(100.004)).toBe("$100.004");
    // Only the ones that look alike get more places.
    const mixed = [8.1234, 100.004, 100];
    expect(mixed.map(inList(mixed))).toEqual(["$8.12", "$100.004", "$100.00"]);
  });

  test("amounts around half a cent don't read the same either", () => {
    const base = [190.205, 1.115, 2.675, 8.345, 1234.565, -0.995];
    const near = [0, 1e-4, -1e-4, 5e-5, -1e-7, 1e-7, 0.001, 0.0049, 0.005];
    for (const at of base) {
      const values = near.map((off) => at + off);
      const texts = values.map(inList([...values, 5000, 7.25]));
      expect(new Set(texts).size).toBe(new Set(values).size);
      // The mark on each can be read off the two texts.
      for (const value of values) {
        for (const answer of [value + 1, value - 1, at + 1, at - 1, at + 1.0004]) {
          const show = markedAmounts(value, answer, [], withinOneUnit);
          expect(readsRight(show(value), show(answer))).toBe(
            withinOneUnit(value, answer),
          );
        }
      }
    }
  });

  test("a row of answers shows cents where dollars would hide a miss", () => {
    const row = (...scored: [number, number][]) => rowAmounts(scored, withinOneUnit);
    // $9.20 misses $10.40, and "$9" against "$10" would look right.
    const miss = row([10.4, 9.2], [10.4, 5000]);
    expect([10.4, 9.2, 5000].map(miss)).toEqual(["$10.40", "$9.20", "$5,000.00"]);
    // Whole dollars will do here: $100.30 is right, and it looks so.
    expect([100.1, 100.3, 7.5].map(row([100.1, 100.3], [100.1, 7.5]))).toEqual([
      "$100",
      "$100",
      "$8",
    ]);
    expect(row()(10.4)).toBe("$10");
    for (const [amount, answer] of [[100, 101.004], [100, 101.0000001], [0.004, -1]]) {
      const show = row([amount, answer]);
      expect(readsRight(show(amount), show(answer))).toBe(false);
    }
  });

  test("the list and the marks from the last review", () => {
    const list = [100, 100.0049, 100.0051, 100.01];
    expect(new Set(list.map(inList(list))).size).toBe(4);
    const show = markedAmounts(2.675, 3.676, [], withinOneUnit);
    expect(show(3.676)).toBe("$3.676");
    expect(readsRight(show(2.675), show(3.676))).toBe(false);
  });

  test("a mark is read off the digits, to the last one", () => {
    const pairs = [
      [1.13, 0.1299999999999999],
      [1.64, 2.6400000000000006],
      [2.64, 1.64],
      [100, 101.00000005],
      [1e-7, 1.0000001],
      [1e-7, 1.0000002],
      [0, 1.0000000000000002],
      [4615.4599609375, 4616.459960937501],
      [-0.995, 0.0051],
    ];
    for (const [one, other] of pairs) {
      for (const [amount, answer] of [
        [one, other],
        [other, one],
      ]) {
        const show = markedAmounts(amount, answer, [], withinOneUnit);
        expect(readsRight(show(amount), show(answer))).toBe(
          withinOneUnit(amount, answer),
        );
      }
    }
    const show = markedAmounts(1.13, 0.1299999999999999, [], withinOneUnit);
    expect(show(1.13)).toBe("$1.13");
    expect(show(0.1299999999999999)).toBe("$0.1299999999999999");
  });

  test("the reader's locale changes the separators and not the digits", () => {
    const shown = (locale: string, amount: number, answer: number) =>
      [amount, answer].map(
        markedAmounts(amount, answer, [], withinOneUnit, "$", locale),
      );
    expect(shown("en-US", 2.675, 3.676)).toEqual(["$2.675", "$3.676"]);
    expect(shown("de", 2.675, 3.676)).toEqual(["$2,675", "$3,676"]);
    expect(shown("fr", 2.675, 3.676)).toEqual(["$2,675", "$3,676"]);
    expect(shown("de", 1234.5, 1235.6)).toEqual(["$1.234,50", "$1.235,60"]);
    expect(shown("ar-EG", 2.675, 3.676)).toEqual(["$٢٫٦٧٥", "$٣٫٦٧٦"]);
  });

  test("very small and very large amounts keep every digit they need", () => {
    const small = [10, 1e-30, 2e-30];
    const zeros = "0".repeat(29);
    expect(small.map(inList(small))).toEqual(["$10.00", `$0.${zeros}1`, `$0.${zeros}2`]);
    const show = markedAmounts(100, 1e21, [100.004], withinOneUnit);
    expect(show(100)).toBe("$100.00");
    expect(show(1e21)).toBe("$1,000,000,000,000,000,000,000.00");
    expect(show(100.004)).toBe("$100.004");
  });

  test("usual amounts read as the browser writes them", () => {
    const digits = { minimumFractionDigits: 2, maximumFractionDigits: 2 };
    for (let cents = 1; cents < 2_000_000; cents += 1_009) {
      const value = cents / 100;
      const dollars = Math.round(value).toLocaleString();
      const inCents = value.toLocaleString(undefined, digits);
      expect(formatCurrency(value)).toBe(`$${dollars}`);
      expect(formatCurrency(value, "£", true)).toBe(`£${inCents}`);
      expect(inList([value])(value)).toBe(`$${dollars}`);
    }
    // Halves go away from zero.
    const halves = [0.5, 1.5, 2.5, -0.5, -1.5, -2.5, -0.4];
    expect(halves.map((value) => formatCurrency(value))).toEqual([
      "$1",
      "$2",
      "$3",
      "-$1",
      "-$2",
      "-$3",
      "$0",
    ]);
  });

  test("an amount has the cents that policybench/cents.py gives it", () => {
    for (const [amount, cents] of centsVectors as [number, string][]) {
      const text = formatCurrency(amount, "$", true).replace(/[$,]/g, "");
      expect([amount, text === "0" ? "0.00" : text]).toEqual([amount, cents]);
      expect(sameAmount(amount, Number(cents))).toBe(true);
      expect(sameAmount(amount, -amount)).toBe(cents === "0.00");
    }
  });

  test("an amount and an answer show enough digits for the mark", () => {
    const shown = (truth: number, answer: number, beside: number[] = []) => {
      const show = markedAmounts(truth, answer, beside, withinOneUnit);
      return [show(truth), show(answer), ...beside.map(show)];
    };
    expect(shown(100, 101.004)).toEqual(["$100.00", "$101.004"]);
    expect(shown(100.004, 101.004, [100])).toEqual(["$100.004", "$101.004", "$100.00"]);
    expect(shown(100, 250)).toEqual(["$100", "$250"]);
    expect(shown(100, 100.3)).toEqual(["$100.00", "$100.30"]);
    expect(shown(5616.24218, 5616.24)).toEqual(["$5,616", "$5,616"]);
    expect(shown(1.5, 2.6)).toEqual(["$1.50", "$2.60"]);
    // The dialog tells this miss as $1.20, and $10 and $12 are $2 apart.
    expect(shown(10.4, 11.6)).toEqual(["$10.40", "$11.60"]);
    expect(shown(10.4, 12.4)).toEqual(["$10", "$12"]);
    expect(markedAmounts(100, null, [], withinOneUnit)(100)).toBe("$100");
  });

  test("an answer right to the cent for another accepted amount adds no digits", () => {
    // scenario_007's federal income tax: the engine's amount and a model's cents.
    const [target, unused, answer] = [7235.695068359375, 3707.695068359375, 3707.7];
    const show = markedAmounts(target, answer, [unused, target], withinOneUnit);
    expect([target, unused, answer].map(show)).toEqual(["$7,236", "$3,708", "$3,708"]);
    // Half a cent or more from its own target, it never reads the same.
    for (const [amount, near] of [[100, 100.006], [100, 100.3], [820.26, 820.35]]) {
      const texts = markedAmounts(amount, near, [near + 0.001], withinOneUnit);
      expect(texts(amount)).not.toBe(texts(near));
    }
  });

  test("an answer reads as another amount only if they are the same to the cent", () => {
    const triples = [
      [100.015, 100.01, 100.02],
      [100.4999, 100.5001, 101.2],
      [100.014, 100.01, 100.018],
    ];
    for (const triple of [...triples, ...triples.map((t) => t.map((v) => -v))]) {
      for (const target of triple) {
        for (const answer of triple) {
          const show = markedAmounts(target, answer, triple, withinOneUnit);
          for (const value of triple) {
            if (formatCurrency(value, "$", true) === formatCurrency(answer, "$", true)) continue;
            expect(show(value)).not.toBe(show(answer));
          }
        }
      }
    }
  });

  test("an amount never looks like an answer a cent away from it", () => {
    // The answer is right to the cent for the last amount, so it adds no digits.
    const [accepted, answer] = [[100, 100.0049, 100.005], 100.00501];
    for (const sign of [1, -1]) {
      const amounts = accepted.map((value) => sign * value);
      for (const target of amounts) {
        const show = markedAmounts(target, sign * answer, amounts, withinOneUnit);
        expect(show(amounts[1])).not.toBe(show(sign * answer));
        expect(show(amounts[0])).not.toBe(show(sign * answer));
      }
    }
  });

  test("a list of thousands is offered a hundred at a time", () => {
    const snap = Array.from({ length: 3165 }, (_, i) => i * 10);
    const facts = [{ ...entry.facts[0], outputs: ["snap"] }];
    const html = note("snap", 40, { facts, acceptedValues: { snap } });
    expect(html).toContain("3,165 different amounts can be right");
    expect(html).toContain("Show 100 more of the other 3,157");
    expect(html.split("<li class=\"font-")).toHaveLength(9);
  });

  test("an open eligibility question says either answer can be right", () => {
    const html = note("head_wic_eligible", 0);
    expect(html).toContain("Either yes or no can be right");
    expect(html).toContain(">No<");
    expect(html).toContain(">Yes<");
    expect(html).not.toContain("$");
  });

  test("the scoring help names accepted amounts only where the board has them", () => {
    expect(scoringHelp("exact", "$")).not.toContain("accepted set of answers");
    for (const mode of ["exact", "within1pct", "continuous"] as const) {
      const help = scoringHelp(mode, "$", true);
      expect(help).toContain("one accepted set of answers");
      expect(help).toContain("the accepted amount the model is scored on");
      expect(help.split("Eligibility flags")[0]).not.toContain("reference");
    }
    expect(continuousHelp(true)).toContain("|prediction - target| / |target|");
    expect(continuousHelp(false)).toContain("|prediction - reference| / |reference|");
    expect(continuousHelp(false)).not.toContain("target");
  });

  test("eligibility flags are counted against the answer the model is scored on", () => {
    const flag = (groundTruth: number, prediction: number | null, more = {}) => ({
      m: { groundTruth, prediction, error: null, scored: true, ...more },
    });
    const bench = {
      country: "us",
      scenarioPredictions: {
        otherAnswer: { head_wic_eligible: flag(1, 0, { acceptedValue: 0 }) },
        reference: { head_wic_eligible: flag(1, 1) },
        wrong: { head_wic_eligible: flag(1, 0) },
        blank: { head_wic_eligible: flag(1, null, { acceptedValue: 0 }) },
        excluded: { head_wic_eligible: flag(1, 1, { scored: false }) },
      },
    } as unknown as BenchData;
    expect(coverageAccuracy(bench, "m")).toEqual({ correct: 2, total: 4 });
  });

  test("a model's worst misses keep the reference and the amount scored on apart", () => {
    const cell = (groundTruth: number, prediction: number | null, acceptedValue?: number) => ({
      m: { groundTruth, prediction, acceptedValue, error: null, scored: true },
    });
    const cells = {
      zeroReference: { snap: cell(0, 50, 200) },
      zeroBoth: { snap: cell(0, 50) },
      zeroAccepted: { snap: cell(100, 50, 0) },
      trace: { snap: cell(0, 500, 0.000244140625) },
      moved: { snap: cell(100, 150, 200) },
      right: { snap: cell(100, 200, 200) },
      plain: { snap: cell(100, 50) },
      creditedOnCents: { snap: cell(0, 1, 0.01) },
      blank: { snap: cell(100, null, 200) },
    };
    const cases = hardestCases(
      { country: "us", scenarioPredictions: cells } as unknown as BenchData,
      "m",
    );
    expect(cases).toEqual([
      expect.objectContaining({ scenarioId: "blank", groundTruth: 100, acceptedValue: 200 }),
      expect.objectContaining({
        scenarioId: "zeroReference",
        groundTruth: 0,
        acceptedValue: 200,
        relativeError: 0.75,
      }),
      expect.objectContaining({ scenarioId: "plain", relativeError: 0.5 }),
      expect.objectContaining({
        scenarioId: "moved",
        groundTruth: 100,
        acceptedValue: 200,
        relativeError: 0.25,
      }),
    ]);
    expect(cases[2].acceptedValue).toBeUndefined();
  });

  test("only an output a reading moves has a note", () => {
    expect(readingsForOutput([entry], "s1", "snap")).toBe(entry);
    expect(readingsForOutput([entry], "s1", "ssi")).toBeUndefined();
    expect(readingsForOutput([entry], "s2", "snap")).toBeUndefined();
    expect(readingsForOutput(undefined, "s1", "snap")).toBeUndefined();
  });

  const detail = (
    pred: ScenarioPrediction,
    changes: Partial<DetailContentProps> = {},
    variable = "snap",
  ) =>
    renderToStaticMarkup(
      createElement(DetailContent, {
        selectedCell: { variable, model: "claude-fable-5" },
        accepted: entry,
        pickedReadingId: "1-0",
        predictions: { [variable]: { "claude-fable-5": pred } },
        country: "us",
        currencySymbol: "$",
        explanationsStatus: "ready",
        versionId: "x",
        liveVersionId: "x",
        onClose: () => {},
        ...changes,
      }),
    ).replaceAll("&#x27;", "'");

  test("the detail dialog shows the accepted amount and why", () => {
    const html = detail({ ...row(190, 190), exact: 100 });
    expect(html).toContain("Accepted answer");
    expect(html).toContain("Correct");
    expect(html).toContain("3 different amounts can be right");
    expect(html).toContain("The worker. (used for this model)");
  });

  test("the dialog and its list write an amount the same way", () => {
    const shown = (prediction: number, snap: number[], used?: number) =>
      plain(
        detail(
          { ...row(prediction, used, snap[0]), exact: 0 },
          { accepted: { ...entry, acceptedValues: { snap } } },
        ),
      );
    const miss = shown(99, [100.4, 150]);
    expect(miss).toContain("Reference$100.40Prediction$99.00");
    expect(miss).toContain("$100.40 (the reference, used for this model)$150.00");
    // An answer near an amount that isn't in use doesn't read the same as that one.
    const other = shown(100.3, [100, 250], 250);
    expect(other).toContain("Accepted answer$250.00Prediction$100.30");
    expect(other).toContain("$250.00 (used for this model)$100.00 (the reference)");
  });

  test("an excluded output shows its reference as its note does", () => {
    const html = detail(
      { ...row(99, undefined, 100.4), exact: 0, scored: false },
      {
        accepted: undefined,
        exclusion: {
          scenarioId: "s1",
          variable: "snap",
          reasonCode: "reference_depends_on_unlisted_input",
          unlistedInput: "x",
          alternativeReading: "y.",
          frozenValue: 100.4,
          alternativeValue: 250,
          engineVersion: "z",
          decidedOn: "2026-12-22",
          note: "",
        },
      },
    );
    expect(plain(html)).toContain("Reference$100Prediction$99");
    expect(plain(html)).toContain("the frozen value is $100.");
  });

  test("the reference explanation says which answer it explains", () => {
    const referenceExplanation = "The trace.";
    const says = "The explanation is for the reference, ";
    expect(detail({ ...row(190, 190), exact: 100, referenceExplanation })).toContain(
      `${says}$288, not the accepted answer above.`,
    );
    expect(detail({ ...row(288), exact: 100, referenceExplanation })).not.toContain(says);
    const flag = { ...row(0, 0, 1), exact: 100, referenceExplanation };
    expect(detail(flag, {}, "head_wic_eligible")).toContain(
      `${says}Yes, not the accepted answer above.`,
    );
    // Two amounts in the same dollar would otherwise read as one.
    const close = { ...row(190, 190.4, 190.2), exact: 100, referenceExplanation };
    const html = detail(close);
    expect(html).toContain(`${says}$190.20, not`);
    expect(html).toContain(">$190.40</div>");
  });

  test("an excluded output shows a difference of cents, in the note too", () => {
    // scenario_051's state income tax on board 1.1.
    const html = detail(
      { ...row(820.35, undefined, 820.260009765625), exact: 0, scored: false },
      {
        exclusion: {
          scenarioId: "s1",
          variable: "snap",
          reasonCode: "reference_law_published_after_freeze",
          alternativeReading: "MOCK.",
          frozenValue: 820.260009765625,
          alternativeValue: 820.3499755859375,
          engineVersion: "MOCK",
          decidedOn: "2026-10-05",
          note: "",
        },
      },
    );
    expect(html.match(/\$820\.26</g)).toHaveLength(2);
    expect(html.match(/\$820\.35</g)).toHaveLength(2);
    expect(html).not.toContain("$820<");
  });

  test("a miss of $0 names the answer it was compared with", () => {
    expect(detail({ ...row(500, 0.000244140625, 0), exact: 0 })).toContain("$500 over an accepted answer of $0");
    const miss = (acceptedValue: number | undefined, groundTruth: number) =>
      detail({ ...row(30, acceptedValue, groundTruth), exact: 0 }, {}, "tanf");
    expect(miss(0, 50)).toContain("$30 over an accepted answer of $0");
    expect(miss(undefined, 0)).toContain("$30 over a reference of $0");
  });

  test("a returned question with one answer shows as any other scored one", () => {
    const html = detail(
      { ...row(288), exact: 100 },
      { accepted: undefined, pickedReadingId: undefined },
    );
    expect(html).toContain(">Reference</div>");
    expect(html).toContain(">Correct<");
    expect(html).not.toContain("accepted-answers-note");
    expect(html).not.toContain("xcluded");
  });

  const board = (
    predictions: ScenarioPredictionsByVariable,
    changes: Partial<BenchData> = {},
  ): BenchData => ({
    country: "us",
    scenarios: {
      s1: {
        country: "us",
        state: "CA",
        numAdults: 1,
        numChildren: 0,
        totalIncome: 1000,
      },
    },
    scenarioPredictions: { s1: predictions },
    referenceReadings: [entry],
    modelStats: [],
    programStats: [],
    heatmap: [],
    failureModes: { programs: [], households: [] },
    ...changes,
  });

  test("the grid marks a question with several answers, beside its reference", () => {
    const grid = (changes: Partial<BenchData> = {}, scored = true) =>
      renderToStaticMarkup(
        createElement(ScenarioExplorer, {
          data: board(
            {
              head_wic_eligible: {
                "gpt-fixture": { ...row(0, 0, 1), exact: 100, scored },
              },
              snap: { "gpt-fixture": { ...row(190, 190), exact: 100, scored } },
              ssi: { "gpt-fixture": { ...row(10, undefined, 10), exact: 100 } },
            },
            changes,
          ),
          versionId: "x",
          liveVersionId: "x",
        }),
      )
        .split("<tbody>")[1]
        .split("</tbody>")[0]
        .split("<tr ")
        .slice(1);
    const [wic, snap, ssi] = grid();
    expect(wic).toContain("Yes or no accepted");
    expect(snap).toContain("Several answers accepted");
    expect(snap).toContain("$288");
    expect(snap).toContain(">Correct<");
    expect(ssi).not.toContain("accepted");
    // An excluded question accepts nothing, whatever the record lists.
    const [, excluded] = grid({}, false);
    expect(excluded).toContain("Excluded from scoring");
    expect(excluded).not.toContain("answers accepted");
    expect(grid({ referenceReadings: undefined }).join("")).not.toContain("accepted");
  });

  // A grid of answers by three models, and what each row shows a reader.
  const models = ["claude-fixture", "gemini-fixture", "gpt-fixture"];
  const shownRows = (rows: ScenarioPrediction[][], variable = (i: number) => `amount_${i}`) => {
    const html = renderToStaticMarkup(
      createElement(ScenarioExplorer, {
        data: board(
          Object.fromEntries(
            rows.map((cells, i) => [
              variable(i),
              Object.fromEntries(cells.map((cell, m) => [models[m], cell])),
            ]),
          ),
        ),
        versionId: "x",
        liveVersionId: "x",
      }),
    );
    return html
      .split("<tbody>")[1]
      .split("</tbody>")[0]
      .split("<tr ")
      .slice(1)
      .map((tr) => ({
        reference: tr.match(/<span class="inline-block[^>]*>([^<]*)</)![1],
        cells: [...tr.matchAll(/<button.*?<\/button>/g)].map(([button]) => {
          const [answer, mark, scoredOn] = button
            .split(/<[^>]*>/)
            .filter((text) => text !== "");
          const read = [answer, mark, scoredOn].filter((t) => t && t !== "--").join(", ");
          expect(button).toContain(`, ${read}"`);
          return { answer, mark, scoredOn: scoredOn?.replace("scored on ", "") };
        }),
      }));
  };

  test("a cell names the amount it is scored on where that isn't the reference", () => {
    // Accepted: 10.40 and 20. Each answer was marked against the second.
    const cell = (prediction: number, exact: number, acceptedValue?: number) => ({
      ...row(prediction, acceptedValue, 10.4),
      exact,
    });
    const [amounts] = shownRows([[cell(9.2, 0, 20), cell(20.7, 100, 20), cell(10, 100)]]);
    expect(amounts).toEqual({
      reference: "$10.40",
      cells: [
        { answer: "$9.20", mark: "Off", scoredOn: "$20.00" },
        { answer: "$20.70", mark: "Correct", scoredOn: "$20.00" },
        { answer: "$10.00", mark: "Correct", scoredOn: undefined },
      ],
    });
    const flag = (prediction: number, exact: number, used?: number) => ({
      ...row(prediction, used, 1),
      exact,
    });
    const [flags] = shownRows([[flag(1, 0, 0), flag(0, 100, 0), flag(0, 0)]], () => "head_wic_eligible");
    expect(flags).toEqual({
      reference: "Yes",
      cells: [
        { answer: "Yes", mark: "Off", scoredOn: "No" },
        { answer: "No", mark: "Correct", scoredOn: "No" },
        { answer: "No", mark: "Off", scoredOn: undefined },
      ],
    });
    // Neither a blank nor an excluded answer has a mark to check.
    const [unmarked] = shownRows([
      [{ ...cell(9.2, 0, 20), scored: false }, { ...cell(0, 0, 20), prediction: null }],
    ]);
    for (const { scoredOn } of unmarked.cells) expect(scoredOn).toBeUndefined();
  });

  test("every mark in the grid can be read off its row", () => {
    const offset = fc.constantFrom(
      ...[0, 0.004, 0.005, 0.3, 0.45, 0.6, 1, 1.004, 1.2, 40].flatMap((by) => [by, -by]),
    );
    const cents = fc.integer({ min: -30_000, max: 300_000 }).map((n) => n / 100);
    const cell = fc.record({ on: fc.nat(2), near: fc.nat(2), by: offset, stored: fc.boolean() });
    const question = fc
      .record({
        first: cents,
        more: fc.tuple(offset, offset),
        cells: fc.tuple(cell, cell, cell),
      })
      .map(({ first, more, cells }) => {
        const accepted = [first, ...more.map((by) => first + by)];
        return cells.map(({ on, near, by, stored }) => {
          const target = accepted[on];
          const prediction = accepted[near] + by;
          const exact = withinOneUnit(target, prediction) ? 100 : 0;
          return {
            ...row(prediction, target === first ? undefined : target, first),
            ...(stored ? { exact } : {}),
          };
        });
      });
    const amountIn = (text: string) => Number(text.replace(/[$,]/g, ""));
    fc.assert(
      fc.property(fc.array(question, { minLength: 1, maxLength: 6 }), (questions) => {
        shownRows(questions).forEach(({ reference, cells }, i) => {
          cells.forEach(({ answer, mark, scoredOn }, m) => {
            const pred = questions[i][m];
            const target = scoredValue(pred);
            const shown = scoredOn ?? reference;
            expect(mark).toBe(withinOneUnit(target, pred.prediction) ? "Correct" : "Off");
            expect(readsRight(shown, answer)).toBe(mark === "Correct");
            expect(Math.abs(amountIn(shown) - target)).toBeLessThan(0.501);
            expect(scoredOn).not.toBe(reference);
            // Nor does an answer look right beside a reference that it misses.
            expect(readsRight(reference, answer)).toBe(
              withinOneUnit(pred.groundTruth, pred.prediction),
            );
          });
        });
      }),
      { seed: 42, numRuns: 200 },
    );
  });

  test("every rule that names the reference alone says what an open question does", () => {
    const shown = (Component: "heatmap" | "leaderboard", readings?: ReferenceReadings[]) => {
      const data = board({}, { referenceReadings: readings });
      const shared = {
        data,
        programOptions: [],
        activeProgramIds: new Set<string>(),
        activeProgramSummary: "All programs",
        onResetPrograms: () => {},
        onToggleProgram: () => {},
        onSelectOnlyProgram: () => {},
      };
      return renderToStaticMarkup(
        Component === "heatmap"
          ? createElement(ProgramHeatmap, shared)
          : createElement(ModelLeaderboard, {
              ...shared,
              selectedView: "us" as const,
              dashboard: { countries: { us: data } },
              versionId: "x",
              liveVersionId: "y",
            }),
      );
    };
    const times = (html: string) => html.split(SEVERAL_ANSWERS_RULE).length - 1;
    expect(times(shown("heatmap", [entry]))).toBe(1);
    expect(shown("heatmap", [entry])).toContain(
      `${HEATMAP_METRICS[0].description} ${SEVERAL_ANSWERS_RULE} Each cell`,
    );
    // The three scoring buttons' titles and the line beside them.
    expect(times(shown("leaderboard", [entry]))).toBe(4);
    for (const none of [undefined, []]) {
      expect(acceptsSeveralAnswers({ referenceReadings: none })).toBe(false);
      expect(times(shown("heatmap", none))).toBe(0);
      expect(times(shown("leaderboard", none))).toBe(0);
    }
  });

  // One model's answer under the text an erratum quotes.
  const corrected = (erratum: JudgeTextErratum, model: string, scored: boolean) =>
    detail(row(1), {
      selectedCell: { variable: "snap", model },
      accepted: undefined,
      errata: [erratum],
      predictions: {
        snap: {
          [model]: {
            ...row(1, undefined, 2),
            exact: 0,
            scored,
            excludedReason: scored ? undefined : "reference_depends_on_unlisted_input",
            annotation: rowSpan(erratum, model),
          },
        },
      },
    });

  test("a model's page states the rule where its board has the record", async () => {
    const us = (rawData as unknown as DashboardBundle).countries.us!;
    const published = us.referenceReadings;
    const shows = async (readings?: ReferenceReadings[]) => {
      us.referenceReadings = readings;
      const params = Promise.resolve({ id: us.modelStats[0].model });
      return renderToStaticMarkup(await ModelPage({ params }))
        .replaceAll("&#x27;", "'")
        .includes(`PolicyEngine reference outputs. ${SEVERAL_ANSWERS_RULE} See the`);
    };
    try {
      expect(await shows([entry])).toBe(true);
      expect(await shows([])).toBe(false);
      expect(await shows()).toBe(false);
    } finally {
      us.referenceReadings = published;
    }
  });

  test("no correction beside a scored answer says its output is excluded", () => {
    // Every correction that mentions an exclusion is one of these or is about
    // something else that the law excludes.
    const mentions = JUDGE_TEXT_ERRATA.entries.filter((e) => /exclu/.test(e.correction));
    const about = mentions.filter((e) => !saysOutputIsExcluded(e));
    for (const { correction } of about) {
      expect(correction).toMatch(/deferral is excluded|excludes a child/);
    }
    const said = mentions.filter((e) => saysOutputIsExcluded(e) && e.models.length > 0);
    expect(said.length).toBeGreaterThan(0);
    for (const erratum of said) {
      const model = erratum.models[0];
      expect(corrected(erratum, model, false)).toContain("Correction from PolicyBench");
      expect(corrected(erratum, model, true)).not.toContain("Correction from PolicyBench");
    }
    // A correction about anything else stays beside a scored answer.
    const other = JUDGE_TEXT_ERRATA.entries.find(
      (e) => e.models.length > 0 && !saysOutputIsExcluded(e),
    )!;
    expect(corrected(other, other.models[0], true)).toContain("Correction from PolicyBench");
  });

  // The texts scripts/freeze_claude56.py writes for a board that accepts several
  // answers: the one a release starts from (versions_before), then the one with
  // its counts (version_description, count_word).
  const SEVERAL = "(?:two|three|four|five|six|seven|eight|nine|ten|\\d[\\d,]*)";
  const LIVE_VERSION_TEXT = new RegExp(
    "^More than one answer can be right (?:where a question leaves a fact open|" +
      `for (?:one question|${SEVERAL} questions)` +
      `(?:, with (?:one disputed answer|${SEVERAL} disputed answers) left out)?)` +
      " - \\d+ models$",
  );

  test("the version list says how the current board differs from 1.1", () => {
    const text = (id: string) =>
      registryJson.versions.find((v) => v.id === id)!.description;
    expect(text(registryJson.default)).toMatch(LIVE_VERSION_TEXT);
    expect(text("1.1")).toStartWith("One right answer per question");
  });

  test("the check on the version's text takes every form the freeze writes", () => {
    // From tests/test_freeze_claude56.py, with the text a release starts from.
    for (const text of [
      "where a question leaves a fact open",
      "for one question",
      "for one question, with one disputed answer left out",
      "for ten questions",
      "for 50 questions, with two disputed answers left out",
      "for 1,204 questions, with 40 disputed answers left out",
    ]) {
      expect(`More than one answer can be right ${text} - 7 models`).toMatch(
        LIVE_VERSION_TEXT,
      );
    }
    for (const text of [
      "One right answer per question, with 40 disputed answers left out - 7 models",
      "More than one answer can be right for one questions - 7 models",
      "More than one answer can be right for 50 questions, with one disputed answers left out - 7 models",
      "More than one answer can be right for no questions - 7 models",
      "More than one answer can be right for 50 questions that leave a fact open - 7 models",
      "More than one answer can be right for 50 questions",
    ]) {
      expect(text).not.toMatch(LIVE_VERSION_TEXT);
    }
  });
});
