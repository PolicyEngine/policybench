import errataJson from "../judgeTextErrata.json";
import { MODEL_LABELS } from "../modelMeta";

/**
 * PolicyBench's errata for the judge's texts: statements in the case notes and
 * row sentences of the live release that a check found wrong, each with a
 * correction. judgeTextErrata.json is generated with the public errata page
 * from the same records; the judge's texts themselves stay as published.
 */
export const JUDGE_TEXT_ERRATA_URL =
  "https://github.com/PolicyEngine/policybench/blob/main/docs/fable52/judge_text_errata.md";

/**
 * The fixed note the audit writes, with no judge, for a case whose wrong rows
 * all returned no parseable answer (policybench/audit.py collect_audit).
 */
export const PARSE_FAILURE_NOTE =
  "All wrong responses were missing or unparseable predictions.";

/**
 * The judge models that wrote the audit notes of the live board and of version
 * 1.1, as each one's frozen manifest records them
 * (audit_annotation_artifacts.judge_provenance).
 */
export const AUDIT_JUDGE_MODELS = [
  "gpt-5.6-sol",
  "claude-opus-5",
  "claude-opus-5.5",
] as const;

export type JudgeTextErratum = {
  cell: string;
  scenarioId: string;
  variable: string;
  /** Where the text sits, as the errata page states it. */
  where: string;
  /** The text sits in the case note. */
  caseNote: boolean;
  /** The text sits in the case note's reference hypothesis field. */
  referenceHypothesis: boolean;
  /** App ids of the model rows that `where` names. */
  models: string[];
  /** Row names `where` gives that match no board display name. */
  unresolvedRows: string[];
  /** The text as the errata page publishes it. */
  text: string;
  /** The quoted span the shown text contains. */
  span: string;
  /** A row's own span, where it differs from `span`. */
  rowSpans: Record<string, string>;
  correction: string;
  source: string;
  scoring: string;
};

export type JudgeTextErrataFile = {
  release: string;
  page: string;
  note: string;
  entries: JudgeTextErratum[];
};

// The generated file's literal types (an empty rowSpans, say) do not narrow
// to this shape; tests/judgeTextErrata.test.ts checks every entry instead.
export const JUDGE_TEXT_ERRATA = errataJson as unknown as JudgeTextErrataFile;

/**
 * Archived boards that carry the judge texts the errata quote. Version 1.1 was
 * the live board when the entries were checked and is frozen as published, so
 * its corrections stay on it.
 */
const ARCHIVED_WITH_JUDGE_TEXTS: readonly string[] = ["1.1"];

function carriesJudgeTexts(versionId: string, liveVersionId: string): boolean {
  return (
    versionId === liveVersionId || ARCHIVED_WITH_JUDGE_TEXTS.includes(versionId)
  );
}

/**
 * The errata for one output on the board being shown. Boards older than 1.1
 * return none. On the live board and on 1.1, entries checked
 * against `file.release` (dashboard-data-20261111) are returned here and
 * filtered at render time by `rowErrata` and `caseNoteErrata` so an entry
 * attaches only where the shown text still contains its quoted span.
 */
export function judgeTextErrataForCell(
  scenarioId: string,
  variable: string,
  versionId: string,
  liveVersionId: string,
  file: JudgeTextErrataFile = JUDGE_TEXT_ERRATA,
): JudgeTextErratum[] {
  if (!carriesJudgeTexts(versionId, liveVersionId)) return [];
  return file.entries.filter(
    (entry) => entry.scenarioId === scenarioId && entry.variable === variable,
  );
}

/**
 * Whether a correction says its output is excluded. The entries were checked
 * on a board that left those outputs out, so such a correction is false beside
 * an output that is scored.
 */
export function saysOutputIsExcluded(
  entry: Pick<JudgeTextErratum, "correction">,
): boolean {
  return /\bexcluded from scoring\b|\boutput is excluded\b|\bexclude[sd] (?:the|this) output\b|\bexcluded output\b/.test(
    entry.correction,
  );
}

/** The span an erratum quotes from one model's row sentence. */
export function rowSpan(entry: JudgeTextErratum, model: string): string {
  return entry.rowSpans[model] ?? entry.span;
}

/**
 * The errata on one model's row sentence: entries that name the row and whose
 * quoted span the shown sentence contains, so a correction never attaches to
 * a text that is not there.
 */
export function rowErrata(
  entries: JudgeTextErratum[],
  model: string,
  rowText: string | undefined,
): JudgeTextErratum[] {
  if (!rowText) return [];
  return entries.filter(
    (entry) =>
      entry.models.includes(model) && rowText.includes(rowSpan(entry, model)),
  );
}

/**
 * The errata on a case note: entries placed on the note whose quoted span the
 * shown note contains.
 */
export function caseNoteErrata(
  entries: JudgeTextErratum[],
  caseNote: string | undefined,
): JudgeTextErratum[] {
  if (!caseNote) return [];
  return entries.filter(
    (entry) => entry.caseNote && caseNote.includes(entry.span),
  );
}

/** "GPT-5.6 Sol, Claude Opus 5 or Claude Opus 5.5". */
export function auditJudgeNames(): string {
  const names = AUDIT_JUDGE_MODELS.map((model) => MODEL_LABELS[model] ?? model);
  return `${names.slice(0, -1).join(", ")} or ${names[names.length - 1]}`;
}

/**
 * Whether a row's audit note on the shown board began as a judge model's text:
 * the live board's notes and version 1.1's did, except the fixed note for
 * unparseable answers.
 * Some of them show wording PolicyBench amended later
 * (annotations/.../us_wording-amendments.json), and the payload does not mark
 * which, so the line under every such note says so.
 */
export function isJudgeWrittenNote(
  annotation: string | undefined,
  versionId: string,
  liveVersionId: string,
): boolean {
  return (
    !!annotation &&
    carriesJudgeTexts(versionId, liveVersionId) &&
    annotation.trim() !== PARSE_FAILURE_NOTE
  );
}
