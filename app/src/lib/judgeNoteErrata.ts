import type { ExplanationsFile } from "./explanations";

/**
 * Corrections to the judge's notes that turned up after a release went out. The
 * notes stay as published until the next data release, and the site shows each
 * correction under the note it mends. docs/claude56/judge_note_errata lists all of them,
 * written from the same file by scripts/write_note_errata.py.
 *
 * The file, src/judgeNoteErrata.json, is large, so the app never imports it. The build
 * puts each correction beside its note in the sidecar that the scenario explorer
 * fetches (scripts/prepare-data.ts).
 */
export const JUDGE_NOTE_ERRATA_URL =
  "https://github.com/PolicyEngine/policybench/tree/main/docs/claude56/judge_note_errata";

/**
 * The board version whose judge notes GPT-6.3 Astra has read, every one. A release
 * with new notes under the same version needs a new reading, or another value here.
 */
export const NOTES_READ_VERSION = "1.2";

export type NoteCorrection = {
  /** The words as published, found once in the note. */
  published: string;
  /** What should stand there. Empty where the words should go. */
  corrected: string;
  reason: string;
};

export type JudgeNoteErratum = NoteCorrection & {
  scenarioId: string;
  variable: string;
  /** The model whose note it is. Without one, it mends the question's own note. */
  model?: string;
};

export type JudgeNoteErrataFile = {
  /** The tag of the data release whose notes the entries mend. */
  release: string;
  entries: JudgeNoteErratum[];
};

/**
 * Put the corrections beside the notes they mend, for the release they were checked
 * on; any other release's texts come back as they are. Corrections to a question's own
 * note stay out, because the site doesn't show that note. Throws if a correction
 * doesn't fit the note it names.
 */
export function withNoteErrata(
  texts: ExplanationsFile,
  release: string | null,
  errata: JudgeNoteErrataFile,
): ExplanationsFile {
  if (release !== errata.release) return texts;
  const scenarios = structuredClone(texts.scenarios);
  for (const { scenarioId, variable, model, ...correction } of errata.entries) {
    if (model === undefined) continue;
    const entry = scenarios[scenarioId]?.[variable];
    const note = entry?.models?.[model]?.annotation;
    if (!entry || note?.split(correction.published).length !== 2) {
      throw new Error(
        `judgeNoteErrata.json: the note on ${scenarioId} ${variable} ${model} ` +
          `doesn't have these words once: "${correction.published}"`,
      );
    }
    ((entry.noteErrata ??= {})[model] ??= []).push(correction);
  }
  return { ...texts, scenarios };
}
