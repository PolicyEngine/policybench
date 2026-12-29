/**
 * The effort each thinking Claude row runs at. PolicyBench sends no model an
 * effort setting, so Anthropic's default for the model applies
 * (https://platform.claude.com/docs/en/build-with-claude/effort, read
 * 2026-12-22). It differs between models, so the board shows it beside the
 * scores. Rows that answer through a forced tool call don't think and aren't
 * listed.
 */
import { joinWithAnd } from "./servingConfig";

export type Effort = "medium" | "high";

export const CLAUDE_DEFAULT_EFFORT: Record<string, Effort> = {
  "claude-opus-5.6": "medium",
  "claude-sonnet-5.6": "medium",
  "claude-opus-5.5": "medium",
  "claude-sonnet-5.5": "high",
  "claude-fable-5.2": "high",
  "claude-fable-5.1": "high",
};

export const EFFORT_HELP =
  "Anthropic's default effort for this model. PolicyBench sends no model an effort setting.";

/** "medium effort (default)", or nothing for a row that isn't listed. */
export function effortLabel(model: string): string | undefined {
  const effort = CLAUDE_DEFAULT_EFFORT[model];
  return effort && `${effort} effort (default)`;
}

/** "medium for A and B, and high for C", over the models given. */
export function effortPhrase(
  models: string[],
  label: (model: string) => string,
): string {
  return (["medium", "high"] as const)
    .map((effort) => ({
      effort,
      names: Object.keys(CLAUDE_DEFAULT_EFFORT)
        .filter(
          (model) =>
            CLAUDE_DEFAULT_EFFORT[model] === effort && models.includes(model),
        )
        .map(label),
    }))
    .filter(({ names }) => names.length > 0)
    .map(({ effort, names }) => `${effort} for ${joinWithAnd(names)}`)
    .join(", and ");
}
