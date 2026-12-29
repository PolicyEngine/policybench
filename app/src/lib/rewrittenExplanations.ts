import type { ExplanationsFile } from "./explanations";

/**
 * Reference explanations that we wrote again after a release went out. The data
 * release keeps the texts it was published with, and the build puts the new ones in
 * their place in the sidecar that the scenario explorer fetches. No answer changes.
 * docs/claude56/rewritten_explanations.md says why and how.
 *
 * The app never imports the file itself, src/rewrittenExplanations.json, only the
 * build does (scripts/prepare-data.ts).
 */
export const REWRITTEN_EXPLANATIONS_URL =
  "https://github.com/PolicyEngine/policybench/blob/main/docs/claude56/rewritten_explanations.md";

export type RewrittenExplanationsFile = {
  /** The tag of the data release whose explanations these replace. */
  release: string;
  /** The sha256 of rewrittenText(explanations): no text can go missing or change places. */
  digest: string;
  /** By country, scenario and output, as "us__scenario_000__snap". */
  explanations: Record<
    string,
    {
      /** The sha256 of the text as published, so that no other text is replaced. */
      replaces: string;
      text: string;
    }
  >;
};

/** What the file's digest covers: every key, the text it replaces and the new text. */
export function rewrittenText(
  explanations: RewrittenExplanationsFile["explanations"],
): string {
  return Object.entries(explanations)
    .map(([key, { replaces, text }]) => [key, replaces, text].join("\n"))
    .join("\n\n");
}

/**
 * Put the new explanations in place of the published ones, for the release they were
 * written for; any other release's texts come back as they are. Throws if the new texts
 * don't match the file's digest, or if a published text isn't the one that a new text
 * was written for.
 */
export function withRewrittenExplanations(
  texts: ExplanationsFile,
  release: string | null,
  rewritten: RewrittenExplanationsFile,
  sha256: (text: string) => string,
): ExplanationsFile {
  if (release !== rewritten.release) return texts;
  if (sha256(rewrittenText(rewritten.explanations)) !== rewritten.digest) {
    throw new Error("rewrittenExplanations.json: the texts don't match the digest");
  }
  const scenarios = structuredClone(texts.scenarios);
  for (const [key, { replaces, text }] of Object.entries(rewritten.explanations)) {
    const [country, scenarioId, variable] = key.split("__");
    if (country !== texts.country) continue;
    const entry = scenarios[scenarioId]?.[variable];
    if (!entry?.reference || sha256(entry.reference) !== replaces) {
      throw new Error(
        `rewrittenExplanations.json: the published explanation of ${key} isn't ` +
          "the one that the new text replaces",
      );
    }
    entry.reference = text;
    entry.rewritten = true;
  }
  return { ...texts, scenarios };
}
