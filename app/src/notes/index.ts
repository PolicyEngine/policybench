import claudeOpus56AndClaudeSonnet56 from "./2026-12-29-claude-opus-5-6-and-claude-sonnet-5-6-with-a-new-answer-key.json";
import geminiHeliumJoinsTheBoard from "./2026-12-20-gemini-helium-joins-the-board.json";
import gpt63AstraAndCorrectedKey from "./2026-12-19-gpt-6-3-astra-and-corrected-key.json";
import amazonErgoJoinsTheBoard from "./2026-12-06-amazon-ergo-joins-the-board.json";
import fiveModelsJoinTheBoard from "./2026-12-04-five-models-join-the-board.json";
import claudeFable52JoinsTheBoard from "./2026-11-13-claude-fable-5-2-joins-the-board.json";
import gpt61TerraJoinsTheBoard from "./2026-10-31-gpt-6-1-terra-joins-the-board.json";
import givenAPolicyEngineToolThreeModelsScoreAbove99 from "./2026-10-20-given-a-policyengine-tool-three-models-score-above-99.json";
import americaGovScoresLevelWithGpt55 from "./2026-10-19-america-gov-scores-level-with-gpt-5-5.json";
import gemini4ArgonJoinsTheBoard from "./2026-10-14-gemini-4-argon-joins-the-board.json";
import museWonderJoinsTheBoard from "./2026-10-13-muse-wonder-joins-the-board.json";
import claudeHaiku55JoinsTheBoard from "./2026-10-10-claude-haiku-5-5-joins-the-board.json";
import claudeFable51Added from "./2026-09-01-claude-fable-5-1-added.json";
import claudeSonnet55DebutsFifth from "./2026-09-29-claude-sonnet-5-5-debuts-fifth.json";
import fiveSnapHouseholdsBbce from "./2026-10-05-five-snap-households-bbce.json";
import stopsScoringEightTaxOutputs from "./2026-10-06-policybench-stops-scoring-eight-tax-outputs.json";
import gpt6SolDebutsFirst from "./2026-09-22-gpt-6-sol-debuts-first.json";
import referenceAudit from "./2026-09-22-reference-audit.json";
import sixSnapHouseholds from "./2026-09-03-six-snap-households.json";
import gpt6AstraDebutsSecond from "./2026-09-05-gpt-6-astra-debuts-second.json";

export type NoteFact = number | string | string[];

export type NoteDataLink = {
  label: string;
  href: string;
};

export type NoteTableRow = {
  cells: string[];
  strong?: boolean;
};

export type NoteTable = {
  kind: "table";
  caption: string;
  columns: string[];
  rows: NoteTableRow[];
  footnote?: string;
};

export type NoteBlock =
  | { kind: "heading"; text: string }
  | { kind: "paragraph"; lead?: string; text: string }
  | NoteTable;

export type PolicyBenchNote = {
  slug: string;
  date: string;
  // Only for a second note of the same day: when it came out, in UTC, later
  // than the first. The news feed dates every other note at noon.
  publishedAt?: string;
  title: string;
  paragraphs: string[];
  blocks?: NoteBlock[];
  facts: Record<string, NoteFact>;
  mentionRegexes?: Record<string, string>;
  data: NoteDataLink[];
  // The board snapshot and data release the facts were checked against; a
  // note keeps its own release when later releases move the board.
  boardSnapshot: string;
  release: string;
  // The package and version behind the release's answer key. Release notes
  // carry it from dashboard-data-20261229 on.
  answerKeyEngine?: string;
  // A note on a separate study, not on the board: the header shows this label
  // in place of the board release and snapshot, which the study did not use.
  metaLabel?: string;
};

export const notes = [
  claudeOpus56AndClaudeSonnet56,
  geminiHeliumJoinsTheBoard,
  gpt63AstraAndCorrectedKey,
  amazonErgoJoinsTheBoard,
  fiveModelsJoinTheBoard,
  claudeFable52JoinsTheBoard,
  gpt61TerraJoinsTheBoard,
  givenAPolicyEngineToolThreeModelsScoreAbove99,
  americaGovScoresLevelWithGpt55,
  gemini4ArgonJoinsTheBoard,
  museWonderJoinsTheBoard,
  claudeHaiku55JoinsTheBoard,
  stopsScoringEightTaxOutputs,
  fiveSnapHouseholdsBbce,
  claudeSonnet55DebutsFifth,
  gpt6SolDebutsFirst,
  referenceAudit,
  gpt6AstraDebutsSecond,
  sixSnapHouseholds,
  claudeFable51Added,
] as PolicyBenchNote[];

export function getNote(slug: string): PolicyBenchNote | undefined {
  return notes.find((note) => note.slug === slug);
}
