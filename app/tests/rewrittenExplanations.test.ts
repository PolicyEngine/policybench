import { describe, expect, test } from "bun:test";
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { DetailContent } from "../src/components/ScenarioExplorer";
import pointer from "../src/data.artifact.json";
import type { ExplanationsFile } from "../src/lib/explanations";
import {
  REWRITTEN_EXPLANATIONS_URL,
  rewrittenText,
  withRewrittenExplanations,
  type RewrittenExplanationsFile,
} from "../src/lib/rewrittenExplanations";
import rewrittenJson from "../src/rewrittenExplanations.json";

const live: RewrittenExplanationsFile = rewrittenJson;
const sha256 = (text: string) =>
  createHash("sha256").update(text, "utf8").digest("hex");
const OLD = "Income is over the WIC limit.";
const NEW = "The answer is no. WIC covers children until they turn 5.";
const key = "us__scenario_001__child1_wic_eligible";
/** A file with these texts and the digest that fits them. */
const fileOf = (
  explanations: RewrittenExplanationsFile["explanations"],
): RewrittenExplanationsFile => ({
  release: "dashboard-data-1",
  digest: sha256(rewrittenText(explanations)),
  explanations,
});
const file = fileOf({ [key]: { replaces: sha256(OLD), text: NEW } });

function makeTexts(): ExplanationsFile {
  return {
    country: "us",
    scenarios: {
      scenario_001: {
        child1_wic_eligible: {
          reference: OLD,
          models: { "model-a": { annotation: "A note." } },
        },
        snap: { reference: "Net income is over the limit." },
      },
    },
  };
}

function render(rewritten?: boolean): string {
  return renderToStaticMarkup(
    createElement(DetailContent, {
      selectedCell: { variable: "child1_wic_eligible", model: "claude-fable-5" },
      rewritten,
      predictions: {
        child1_wic_eligible: {
          "claude-fable-5": {
            prediction: 0,
            error: 0,
            groundTruth: 0,
            exact: 100,
            referenceExplanation: NEW,
          },
        },
      },
      country: "us",
      currencySymbol: "$",
      explanationsStatus: "ready",
      versionId: "1.2",
      liveVersionId: "1.2",
      onClose: () => {},
    }),
  );
}

describe("putting the new explanations in place", () => {
  test("a new text replaces the one it was written for and nothing else", () => {
    const texts = makeTexts();
    const result = withRewrittenExplanations(texts, "dashboard-data-1", file, sha256);
    const expected = makeTexts();
    expected.scenarios.scenario_001.child1_wic_eligible.reference = NEW;
    expected.scenarios.scenario_001.child1_wic_eligible.rewritten = true;
    expect(result).toEqual(expected);
    expect(texts).toEqual(makeTexts());
  });

  test("the texts of another release, or of a local export, stay as they are", () => {
    for (const release of ["dashboard-data-2", null]) {
      expect(withRewrittenExplanations(makeTexts(), release, file, sha256)).toEqual(
        makeTexts(),
      );
    }
  });

  test("the texts of another country stay as they are", () => {
    const uk: ExplanationsFile = { ...makeTexts(), country: "uk" };
    expect(withRewrittenExplanations(uk, "dashboard-data-1", file, sha256)).toEqual(uk);
  });

  test("texts that are missing, changed or in each other's place stop the build", () => {
    const snap = {
      replaces: sha256("Net income is over the limit."),
      text: "The answer is $0. Income after deductions is over the limit.",
    };
    const two = fileOf({ ...file.explanations, us__scenario_001__snap: snap });
    expect(() =>
      withRewrittenExplanations(makeTexts(), "dashboard-data-1", two, sha256),
    ).not.toThrow();
    for (const explanations of [
      file.explanations,
      { ...two.explanations, us__scenario_001__snap: { ...snap, text: NEW } },
      {
        [key]: { ...file.explanations[key], text: snap.text },
        us__scenario_001__snap: { ...snap, text: NEW },
      },
    ]) {
      expect(() =>
        withRewrittenExplanations(
          makeTexts(),
          "dashboard-data-1",
          { ...two, explanations },
          sha256,
        ),
      ).toThrow("don't match the digest");
    }
  });

  test("a published text that isn't the expected one stops the build", () => {
    const { text, replaces } = file.explanations[key];
    const others: RewrittenExplanationsFile["explanations"][] = [
      { [key]: { text, replaces: sha256("Another text.") } },
      { us__scenario_001__ssi: { text, replaces } },
      { us__scenario_002__child1_wic_eligible: { text, replaces } },
    ];
    for (const explanations of others) {
      expect(() =>
        withRewrittenExplanations(
          makeTexts(),
          "dashboard-data-1",
          fileOf(explanations),
          sha256,
        ),
      ).toThrow("isn't the one that the new text replaces");
    }
  });
});

describe("showing a new explanation", () => {
  test("a line under it says that we rewrote it and the answer stands", () => {
    const html = render(true);
    const text = html.indexOf(NEW);
    const line = html.indexOf('data-testid="rewritten-explanation"');
    expect(text).toBeGreaterThan(-1);
    expect(line).toBeGreaterThan(text);
    expect(html).toContain("We rewrote this explanation on December 29, 2026.");
    expect(html).toMatch(/<a [^>]*>The answer hasn(’|&rsquo;|&#x27;)t changed<\/a>/);
    expect(html).toContain(REWRITTEN_EXPLANATIONS_URL);
  });

  test("an explanation from the release has no such line", () => {
    expect(render()).not.toContain("rewritten-explanation");
    expect(render(false)).not.toContain("rewritten-explanation");
  });
});

/** The release that the build prepared its texts from, or null for a local export. */
function preparedTag(): string | null {
  const summary = new URL("../src/data-summary.json", import.meta.url);
  return JSON.parse(readFileSync(summary, "utf8")).source.artifactTag;
}

describe("the new explanations", () => {
  test("are for the live release and have the page that the site links to", () => {
    expect(live.release).toBe(pointer.tag);
    const page = REWRITTEN_EXPLANATIONS_URL.split("/blob/main/")[1];
    const text = readFileSync(new URL(`../../${page}`, import.meta.url), "utf8");
    expect(text).toContain(live.release);
    const count = Object.keys(live.explanations).length.toLocaleString("en-US");
    expect(text).toContain(`${count} of the 1,984 explanations`);
  });

  test("are in the texts that the build prepared, unless it used a local export", () => {
    const sidecar = new URL("../public/data/explanations-us.json", import.meta.url);
    expect(existsSync(sidecar)).toBe(true);
    const { scenarios }: ExplanationsFile = JSON.parse(readFileSync(sidecar, "utf8"));
    const shown = Object.entries(scenarios).flatMap(([scenarioId, outputs]) =>
      Object.entries(outputs)
        .filter(([, entry]) => entry.rewritten)
        .map(([variable, entry]) => [`us__${scenarioId}__${variable}`, entry.reference]),
    );
    const applies = preparedTag() === live.release;
    const expected = Object.entries(applies ? live.explanations : {}).map(
      ([k, { text }]) => [k, text],
    );
    expect(shown.sort()).toEqual(expected.sort());
  });
});
