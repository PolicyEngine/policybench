import { describe, expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import ModelLeaderboard from "../src/components/ModelLeaderboard";
import {
  CLAUDE_DEFAULT_EFFORT,
  effortLabel,
  effortPhrase,
} from "../src/lib/claudeEffort";
import {
  forcedToolClaudeModels,
  jsonContractClaudeModels,
} from "../src/lib/servingConfig";
import { MODEL_LABELS } from "../src/modelMeta";
import type { BenchData } from "../src/types";

function board(models: string[], liveVersionId = "live"): string {
  const data: BenchData = {
    country: "us",
    scenarios: {},
    modelStats: models.map((model) => ({
      model,
      condition: "no_tools",
      score: 80,
      exact: 80,
      n: 1,
      nParsed: 1,
    })),
    programStats: [],
    heatmap: [],
    failureModes: { programs: [], households: [] },
    scenarioPredictions: {},
  };
  return renderToStaticMarkup(
    createElement(ModelLeaderboard, {
      data,
      selectedView: "us",
      dashboard: { countries: { us: data } },
      versionId: "live",
      liveVersionId,
      programOptions: [],
      activeProgramIds: new Set<string>(),
      activeProgramSummary: "All programs",
      onResetPrograms: () => {},
      onToggleProgram: () => {},
      onSelectOnlyProgram: () => {},
    }),
  );
}

/** Visible words only: a title attribute alone can't satisfy these checks. */
const words = (html: string) =>
  html
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/\s+/g, " ")
    .replace(/ ([.,])/g, "$1");
const count = (text: string, part: string) => text.split(part).length - 1;

describe("Claude effort", () => {
  test("every thinking Claude row on the board has its default effort", () => {
    const thinking = jsonContractClaudeModels();
    expect(thinking.length).toBeGreaterThan(0);
    for (const model of thinking) {
      expect(["medium effort (default)", "high effort (default)"]).toContain(effortLabel(model)!);
    }
  });

  test("a row that answers through a forced tool call shows none", () => {
    for (const model of forcedToolClaudeModels()) {
      expect(effortLabel(model)).toBeUndefined();
    }
    expect(effortLabel("gpt-6.3-astra")).toBeUndefined();
  });

  test("the two Sonnet rows differ", () => {
    expect(CLAUDE_DEFAULT_EFFORT["claude-sonnet-5.6"]).toBe("medium");
    expect(CLAUDE_DEFAULT_EFFORT["claude-sonnet-5.5"]).toBe("high");
  });

  test("the sentence names only the models given, by effort", () => {
    const name = (model: string) => model.replace("claude-", "");
    expect(
      effortPhrase(
        ["claude-fable-5.1", "claude-sonnet-5.5", "claude-opus-5.5"],
        name,
      ),
    ).toBe("medium for opus-5.5, and high for sonnet-5.5 and fable-5.1");
    expect(effortPhrase(["claude-opus-5.5"], name)).toBe("medium for opus-5.5");
    expect(effortPhrase(["gpt-6-sol"], name)).toBe("");
  });

  test("the board shows it beside each score, in both layouts", () => {
    for (const [model, effort] of Object.entries(CLAUDE_DEFAULT_EFFORT)) {
      expect(count(words(board([model])), `${effort} effort (default)`)).toBe(2);
    }
    expect(words(board(["gpt-6.3-astra"]))).not.toContain("medium effort");
    expect(words(board(["claude-opus-5"]))).not.toContain("high effort");
  });

  test("the card above the board names the default for every thinking row", () => {
    const phrase = effortPhrase(
      jsonContractClaudeModels(),
      (model) => MODEL_LABELS[model] ?? model,
    );
    expect(words(board(["gpt-6.3-astra"]))).toContain(
      `PolicyBench sends no model an effort setting, so each of these runs at Anthropic's default: ${phrase}.`,
    );
  });

  test("an archived board says nothing about it", () => {
    expect(words(board(["claude-opus-5.5"], "later"))).not.toContain("effort");
  });
});
