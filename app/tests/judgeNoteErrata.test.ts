import { describe, expect, test } from "bun:test";
import { existsSync, readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { DetailContent } from "../src/components/ScenarioExplorer";
import pointer from "../src/data.artifact.json";
import registry from "../src/data.versions.json";
import errataJson from "../src/judgeNoteErrata.json";
import type { ExplanationsFile } from "../src/lib/explanations";
import {
  JUDGE_NOTE_ERRATA_URL,
  NOTES_READ_VERSION,
  withNoteErrata,
  type JudgeNoteErrataFile,
  type NoteCorrection,
} from "../src/lib/judgeNoteErrata";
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
const errata: JudgeNoteErrataFile = {
  release: "dashboard-data-1",
  entries: [
    { ...cell, ...correction },
    {
      scenarioId: cell.scenarioId,
      variable: cell.variable,
      published: "All models left out the rent.",
      corrected: "",
      reason: "This one mends the note on the question.",
    },
  ],
};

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

function render(noteErrata?: NoteCorrection[]): string {
  return renderToStaticMarkup(
    createElement(DetailContent, {
      selectedCell: { variable: cell.variable, model: cell.model },
      noteErrata,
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
    const result = withNoteErrata(texts, "dashboard-data-1", errata);
    const { noteErrata, ...rest } = result.scenarios.scenario_001.snap;
    expect(noteErrata).toEqual({ [cell.model]: [correction] });
    expect(rest).toEqual(makeTexts().scenarios.scenario_001.snap);
    expect(texts).toEqual(makeTexts());
  });

  test("the texts of another release, or of a local export, stay as they are", () => {
    for (const release of ["dashboard-data-2", null]) {
      expect(withNoteErrata(makeTexts(), release, errata)).toEqual(makeTexts());
    }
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
        withNoteErrata(makeTexts(), "dashboard-data-1", { ...errata, entries }),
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

  test("the line under a note says that all of this version's notes were read", () => {
    const html = render();
    expect(html).toContain(
      "PolicyBench has since reworded some of these notes and has had GPT-6.3 Astra read them all. The <a ",
    );
    expect(html).toContain(">corrections</a> list the statements that this reading found wrong, and the <a ");
    expect(html).toContain(">earlier errata</a> list the statements release ");
    expect(html).not.toContain("has checked only some of them");
  });

  test("a note without a correction shows none", () => {
    expect(render()).not.toContain("judge-note-corrections");
    expect(render([])).not.toContain("judge-note-corrections");
  });
});

describe("the published corrections", () => {
  test("are for the live release and for models with a name", () => {
    expect(published.release).toBe(pointer.tag);
    expect(NOTES_READ_VERSION).toBe(registry.default);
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

  test("are in the texts that the build prepared", () => {
    const sidecar = new URL("../public/data/explanations-us.json", import.meta.url);
    expect(existsSync(sidecar)).toBe(true);
    const texts: ExplanationsFile = JSON.parse(readFileSync(sidecar, "utf8"));
    const shown = Object.values(texts.scenarios)
      .flatMap((outputs) => Object.values(outputs))
      .flatMap((entry) => Object.values(entry.noteErrata ?? {}))
      .flat();
    const onAnswers = published.entries.filter((entry) => entry.model);
    expect(shown).toHaveLength(onAnswers.length);
  });
});
