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
  /**
   * The tag of the data release whose notes the entries mend. GPT-6.3 Astra has read
   * every note of this release. All of them are on US households.
   */
  release: string;
  entries: JudgeNoteErratum[];
};

/**
 * Put the corrections beside the notes they mend and mark the texts as read, for the
 * US texts of the release they were checked on; any other texts come back as they are.
 * Corrections to a question's own note stay out, because the site doesn't show that
 * note. Throws if a correction doesn't fit the note it names or is there twice.
 */
export function withNoteErrata(
  texts: ExplanationsFile,
  release: string | null,
  errata: JudgeNoteErrataFile,
): ExplanationsFile {
  if (release !== errata.release || texts.country !== "us") return texts;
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
    const corrections = ((entry.noteErrata ??= {})[model] ??= []);
    if (corrections.some(({ published }) => published === correction.published)) {
      throw new Error(
        `judgeNoteErrata.json: ${scenarioId} ${variable} ${model} has two ` +
          `corrections to the same words: "${correction.published}"`,
      );
    }
    corrections.push(correction);
  }
  return { ...texts, notesRead: true, scenarios };
}
