import { describe, expect, test } from "bun:test";
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { DetailContent, DetailDialog } from "../src/components/ScenarioExplorer";
import pointer from "../src/data.artifact.json";
import errataJson from "../src/judgeNoteErrata.json";
import { laterTexts, type ExplanationsFile } from "../src/lib/explanations";
import {
  JUDGE_NOTE_ERRATA_URL,
  errataText,
  withNoteErrata,
  type JudgeNoteErrataFile,
  type NoteCorrection,
} from "../src/lib/judgeNoteErrata";
import {
  REWRITTEN_EXPLANATIONS_URL,
  rewrittenText,
  withRewrittenExplanations,
} from "../src/lib/rewrittenExplanations";
import { MODEL_LABELS } from "../src/modelMeta";

const published: JudgeNoteErrataFile = errataJson;
const NOTE = "It left out the rent. It rounded twice.";
const cell = {
  scenarioId: "scenario_001",
  variable: "snap",
  model: "claude-fable-5",
};
const correction = {
  published: "It rounded twice.",
  corrected: "It rounded once.",
  reason: "The model’s own steps show one rounding.",
};
const sha256 = (text: string) =>
  createHash("sha256").update(text, "utf8").digest("hex");
/** A file with these entries and the digest that fits them. */
const fileOf = (
  entries: JudgeNoteErrataFile["entries"],
): JudgeNoteErrataFile => ({
  release: "dashboard-data-1",
  digest: sha256(errataText(entries)),
  entries,
});
const errata = fileOf([
    { ...cell, ...correction },
    {
      scenarioId: cell.scenarioId,
      variable: cell.variable,
      published: "All models left out the rent.",
      corrected: "",
      reason: "This one mends the note on the question.",
    },
]);

function makeTexts(): ExplanationsFile {
  return {
    country: "us",
    scenarios: {
      [cell.scenarioId]: {
        [cell.variable]: {
          reference: "The answer is $500.",
          models: {
            [cell.model]: { annotation: NOTE },
            "claude-opus-5": { annotation: NOTE },
          },
        },
      },
    },
  };
}

function render(noteErrata?: NoteCorrection[], notesRead = true): string {
  return renderToStaticMarkup(
    createElement(DetailContent, {
      selectedCell: { variable: cell.variable, model: cell.model },
      noteErrata,
      notesRead,
      predictions: {
        [cell.variable]: {
          [cell.model]: {
            prediction: 1000,
            error: 500,
            groundTruth: 500,
            exact: 0,
            failureSource: "llm_error",
            annotation: NOTE,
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

describe("putting the corrections beside the notes", () => {
  test("a correction goes to the note it mends and changes no text", () => {
    const texts = makeTexts();
    const result = withNoteErrata(texts, "dashboard-data-1", errata, sha256);
    const { noteErrata, ...rest } = result.scenarios.scenario_001.snap;
    expect(result.notesRead).toBe(true);
    expect(noteErrata).toEqual({ [cell.model]: [correction] });
    expect(rest).toEqual(makeTexts().scenarios.scenario_001.snap);
    expect(texts).toEqual(makeTexts());
  });

  test("the texts of another release, or of a local export, stay as they are", () => {
    for (const release of ["dashboard-data-2", null]) {
      expect(withNoteErrata(makeTexts(), release, errata, sha256)).toEqual(
        makeTexts(),
      );
    }
  });

  test("the texts of another country stay as they are", () => {
    const uk: ExplanationsFile = { ...makeTexts(), country: "uk" };
    expect(withNoteErrata(uk, "dashboard-data-1", errata, sha256)).toEqual(uk);
  });

  test("a correction that is missing or was changed stops the build", () => {
    const [first, second] = errata.entries;
    for (const entries of [
      [first],
      [second, first],
      [{ ...first, corrected: "It rounded three times." }, second],
      [{ ...first, model: "claude-opus-5" }, second],
    ]) {
      expect(() =>
        withNoteErrata(
          makeTexts(),
          "dashboard-data-1",
          { ...errata, entries },
          sha256,
        ),
      ).toThrow("don't match the digest");
    }
  });

  test("a correction that is there twice stops the build", () => {
    const entries = [errata.entries[0], errata.entries[0]];
    expect(() =>
      withNoteErrata(makeTexts(), "dashboard-data-1", fileOf(entries), sha256),
    ).toThrow("two corrections to the same words");
  });

  test("a correction that doesn't fit its note stops the build", () => {
    for (const change of [
      { published: "It never rounded." },
      { published: "It " },
      { model: "gpt-9" },
      { variable: "ssi" },
      { scenarioId: "scenario_002" },
    ]) {
      const entries = [{ ...errata.entries[0], ...change }];
      expect(() =>
        withNoteErrata(makeTexts(), "dashboard-data-1", fileOf(entries), sha256),
      ).toThrow("doesn't have these words once");
    }
  });
});

describe("showing the corrections", () => {
  test("they stand under the note, which stays as published", () => {
    const html = render([correction]);
    const note = html.indexOf(NOTE);
    const box = html.indexOf('data-testid="judge-note-corrections"');
    expect(note).toBeGreaterThan(-1);
    expect(box).toBeGreaterThan(note);
    expect(html).toContain("Correction to this note");
    expect(html).toContain("should read “It rounded once.”");
    expect(html).toContain("The model’s own steps show one rounding.");
    expect(html).toContain(JUDGE_NOTE_ERRATA_URL);
  });

  test("words that should go are said to be left out", () => {
    const html = render([{ ...correction, corrected: "" }]);
    expect(html).toContain("should be left out");
    expect(html).not.toContain("should read");
  });

  test("the line under a note says that all of the release's notes were read", () => {
    const html = render();
    expect(html).toContain(
      "PolicyBench has since reworded some of these notes and has had GPT-6.3 Astra read them all. The <a ",
    );
    expect(html).toContain(">corrections</a> list the statements that this reading found wrong, and the <a ");
    expect(html).toContain(">earlier errata</a> list the statements release ");
    expect(html).not.toContain("has checked only some of them");
  });

  test("the line doesn't say so for texts that weren't, such as a local export", () => {
    const html = render(undefined, false);
    expect(html).toContain("has checked only some of them, and the <a ");
    expect(html).toContain(">errata</a> list the statements release ");
    expect(html).not.toContain("GPT-6.3 Astra read them all");
  });

  test("a note's corrections and the line under it come from the prepared texts", () => {
    const prepared = withNoteErrata(
      makeTexts(),
      "dashboard-data-1",
      errata,
      sha256,
    );
    expect(laterTexts(prepared, cell.scenarioId, cell)).toEqual({
      noteErrata: [correction],
      notesRead: true,
      rewritten: undefined,
    });
    // Another model's note, a local export, and texts that haven't loaded yet.
    const other = { ...cell, model: "claude-opus-5" };
    expect(laterTexts(prepared, cell.scenarioId, other).noteErrata).toBeUndefined();
    const nothing = {
      noteErrata: undefined,
      notesRead: undefined,
      rewritten: undefined,
    };
    expect(laterTexts(makeTexts(), cell.scenarioId, cell)).toEqual(nothing);
    expect(laterTexts(null, cell.scenarioId, cell)).toEqual(nothing);
    expect(laterTexts(prepared, undefined, cell)).toEqual({
      ...nothing,
      notesRead: true,
    });
  });

  test("the dialog shows all three later texts, and none without them", () => {
    const old = makeTexts();
    const explanations = {
      us__scenario_001__snap: {
        replaces: sha256("The answer is $500."),
        text: "The answer is $500. Rent lowers the income that counts.",
      },
    };
    const prepared = withRewrittenExplanations(
      withNoteErrata(old, "dashboard-data-1", errata, sha256),
      "dashboard-data-1",
      {
        release: "dashboard-data-1",
        digest: sha256(rewrittenText(explanations)),
        explanations,
      },
      sha256,
    );
    const dialog = (texts: ExplanationsFile) =>
      renderToStaticMarkup(
        createElement(DetailDialog, {
          ...laterTexts(texts, cell.scenarioId, cell),
          selectedCell: { variable: cell.variable, model: cell.model },
          predictions: {
            [cell.variable]: {
              [cell.model]: {
                prediction: 1000,
                error: 500,
                groundTruth: 500,
                exact: 0,
                failureSource: "llm_error",
                annotation: NOTE,
                referenceExplanation:
                  texts.scenarios[cell.scenarioId][cell.variable].reference,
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
    const later = [
      'data-testid="judge-note-corrections"',
      correction.corrected,
      "has had GPT-6.3 Astra read them all",
      'data-testid="rewritten-explanation"',
      REWRITTEN_EXPLANATIONS_URL,
    ];
    const withTexts = dialog(prepared);
    const without = dialog(old);
    for (const words of later) {
      expect(withTexts).toContain(words);
      expect(without).not.toContain(words);
    }
    expect(withTexts).toContain(NOTE);
    expect(without).toContain(NOTE);
  });

  test("the explorer hands these texts on as they are", () => {
    const source = readFileSync(
      new URL("../src/components/ScenarioExplorer.tsx", import.meta.url),
      "utf8",
    );
    expect(source).toContain(
      "laterTexts(explanations, resolvedScenarioId, selectedCell)",
    );
    const dialog = source.split("<DetailDialog")[1].split("/>")[0];
    expect(dialog).toContain("{...selectedLaterTexts}");
    expect(dialog).not.toMatch(/\b(noteErrata|notesRead|rewritten)=/);
  });

  test("a note without a correction shows none", () => {
    expect(render()).not.toContain("judge-note-corrections");
    expect(render([])).not.toContain("judge-note-corrections");
  });
});

/** The release that the build prepared its texts from, or null for a local export. */
function preparedTag(): string | null {
  const summary = new URL("../src/data-summary.json", import.meta.url);
  return JSON.parse(readFileSync(summary, "utf8")).source.artifactTag;
}

describe("the published corrections", () => {
  test("are for the live release and for models with a name", () => {
    expect(published.release).toBe(pointer.tag);
    expect(published.entries.length).toBeGreaterThan(0);
    for (const { model } of published.entries) {
      if (model !== undefined) expect(MODEL_LABELS[model]).toBeDefined();
    }
  });

  test("have the page that the site links to", () => {
    const page = JUDGE_NOTE_ERRATA_URL.split("/tree/main/")[1];
    const readme = new URL(`../../${page}/README.md`, import.meta.url);
    expect(readFileSync(readme, "utf8")).toContain(published.release);
  });

  test("are in the texts that the build prepared, unless it used a local export", () => {
    const sidecar = new URL("../public/data/explanations-us.json", import.meta.url);
    expect(existsSync(sidecar)).toBe(true);
    const texts: ExplanationsFile = JSON.parse(readFileSync(sidecar, "utf8"));
    const shown = Object.entries(texts.scenarios).flatMap(([scenarioId, outputs]) =>
      Object.entries(outputs).flatMap(([variable, entry]) =>
        Object.entries(entry.noteErrata ?? {}).flatMap(([model, corrections]) =>
          corrections.map(({ published: words, corrected, reason }) =>
            JSON.stringify([scenarioId, variable, model, words, corrected, reason]),
          ),
        ),
      ),
    );
    const applies = preparedTag() === published.release;
    const expected = published.entries
      .filter((entry) => applies && entry.model)
      .map((entry) =>
        JSON.stringify([
          entry.scenarioId,
          entry.variable,
          entry.model,
          entry.published,
          entry.corrected,
          entry.reason,
        ]),
      );
    expect(texts.notesRead).toBe(applies ? true : undefined);
    expect(shown.sort()).toEqual(expected.sort());
  });
});
