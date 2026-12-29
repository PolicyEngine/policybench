import { describe, expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import ProviderMark from "../src/components/ProviderMark";
import {
  FRONTIER_MODELS,
  MODEL_LABELS,
  PROVIDER_LABELS,
  frontierModelsFor,
  getProviderForModel,
  MODEL_PROVENANCE_NOTES,
  shortModelLabel,
  orderModels,
  type ProviderKey,
  MODEL_ORDER,
  MODEL_RELEASE_DATES,
} from "../src/modelMeta";

describe("model metadata", () => {
  test.each([
    ["gpt-5.6-sol", "GPT-5.6 Sol", "openai"],
    ["gpt-5.6-terra", "GPT-5.6 Terra", "openai"],
    ["gpt-6.1-terra", "GPT-6.1 Terra", "openai"],
    ["gpt-5.6-luna", "GPT-5.6 Luna", "openai"],
    ["kimi-k3", "Kimi K3", "moonshot"],
    ["kimi-k2.6", "Kimi K2.6", "moonshot"],
    ["glm-5.2", "GLM-5.2", "zai"],
    ["minimax-m3", "MiniMax M3", "minimax"],
    ["qwen-3.7-max", "Qwen3.7-Max", "alibaba"],
    ["qwen3.8-max", "Qwen3.8-Max", "alibaba"],
    ["grok-4.7", "Grok 4.7", "xai"],
    ["deepseek-v4.1-flash", "DeepSeek V4.1 Flash", "deepseek"],
    ["muse-wonder", "Muse Wonder", "meta"],
    ["muse-spark-1.3", "Muse Spark 1.3", "meta"],
    ["gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite", "google"],
    ["gemini-3.1-flash-lite-preview", "Gemini 3.1 Flash-Lite Preview", "google"],
    ["gemini-4-argon", "Gemini 4 Argon", "google"],
    ["gemini-4-carbon", "Gemini Carbon", "google"],
    ["gemini-4-hydrogen", "Gemini Hydrogen", "google"],
    ["gemini-4-neon", "Gemini Neon", "google"],
    ["gemini-helium", "Gemini Helium", "google"],
    ["claude-fable-5.2", "Claude Fable 5.2", "anthropic"],
    ["claude-opus-5.6", "Claude Opus 5.6", "anthropic"],
    ["claude-sonnet-5.6", "Claude Sonnet 5.6", "anthropic"],
    ["ergo-1.0", "Ergo 1.0", "amazon"],
    ["gpt-6.3-astra", "GPT-6.3 Astra", "openai"],
  ] as const)("maps %s to its label and provider", (model, label, provider) => {
    expect(MODEL_LABELS[model]).toBe(label);
    expect(getProviderForModel(model)).toBe(provider);
  });

  test("labels the added providers", () => {
    expect(PROVIDER_LABELS).toMatchObject({
      alibaba: "Alibaba",
      amazon: "Amazon",
      meta: "Meta",
      minimax: "MiniMax",
      moonshot: "Moonshot AI",
      zai: "Z.ai",
    });
  });

  test("renders a visible icon for every provider", () => {
    for (const provider of Object.keys(PROVIDER_LABELS) as ProviderKey[]) {
      const markup = renderToStaticMarkup(
        createElement(ProviderMark, { provider }),
      );
      expect(markup).toContain("<svg");
      expect(markup).toContain(`aria-label="${PROVIDER_LABELS[provider]}"`);
    }
  });

  test("uses Astra as the current OpenAI frontier model", () => {
    expect(FRONTIER_MODELS).toContain("gpt-6-astra");
    expect(FRONTIER_MODELS).not.toContain("gpt-5.6-sol");
    expect(FRONTIER_MODELS).not.toContain("gpt-5.5");
    expect(FRONTIER_MODELS).not.toContain("gpt-5.6-terra");
    expect(FRONTIER_MODELS).not.toContain("gpt-6.1-terra");
    expect(FRONTIER_MODELS).not.toContain("gpt-5.6-luna");
  });

  test("falls back to GPT-5.5 for a frozen bundle without Sol", () => {
    expect(frontierModelsFor(["gpt-5.5", "gpt-5.4-mini"])).toEqual(["gpt-5.5"]);
    expect(frontierModelsFor(["gpt-5.6-sol", "gpt-5.5"])).toEqual([
      "gpt-5.6-sol",
    ]);
  });

  test("falls back to another represented provider model", () => {
    expect(frontierModelsFor(["gpt-5.6-terra"])).toEqual(["gpt-5.6-terra"]);
  });

  test("falls back to Opus 4.8 for a frozen bundle without Fable", () => {
    expect(frontierModelsFor(["claude-opus-4.8", "claude-opus-4.7"])).toEqual([
      "claude-opus-4.8",
    ]);
  });

  test("keeps Claude Fable 5.1 as Anthropic's frontier model", () => {
    expect(FRONTIER_MODELS).toContain("claude-fable-5.1");
    expect(FRONTIER_MODELS).not.toContain("claude-fable-5.2");
    expect(
      frontierModelsFor(["claude-fable-5.2", "claude-fable-5.1"]),
    ).toEqual(["claude-fable-5.1"]);
  });

  test("shows Gemini 4 Argon as Google's flagship, and 3.1 Pro without it", () => {
    expect(
      frontierModelsFor(["gemini-4-argon", "gemini-3.1-pro-preview"]),
    ).toEqual(["gemini-4-argon"]);
    expect(frontierModelsFor(["gemini-3.1-pro-preview"])).toEqual([
      "gemini-3.1-pro-preview",
    ]);
  });

  test("keeps Muse Wonder as Meta's flagship over Muse Spark 1.3", () => {
    expect(frontierModelsFor(["muse-spark-1.3", "muse-wonder"])).toEqual([
      "muse-wonder",
    ]);
  });

  test("gives every represented provider a frontier model", () => {
    const models = [
      "claude-fable-5",
      "gpt-5.6-sol",
      "grok-4.5",
      "gemini-3.1-pro-preview",
      "deepseek-v4-pro",
      "kimi-k3",
      "glm-5.2",
      "minimax-m3",
      "qwen-3.7-max",
    ];
    expect(new Set(frontierModelsFor(models))).toEqual(new Set(models));
  });
});

describe("orderModels", () => {
  test("orders known models first and appends unknown models deterministically", () => {
    expect(
      orderModels([
        "future-model-z",
        "gpt-5.5",
        "future-model-a",
        "claude-fable-5",
        "future-model-z",
      ]),
    ).toEqual([
      "claude-fable-5",
      "gpt-5.5",
      "future-model-a",
      "future-model-z",
    ]);
  });
});

describe("MODEL_RELEASE_DATES", () => {
  test("covers every ordered model with an ISO date", () => {
    for (const model of MODEL_ORDER) {
      expect(MODEL_RELEASE_DATES[model]).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    }
  });
});

describe("shortModelLabel", () => {
  test("drops a parenthetical qualifier before keeping the last two words", () => {
    expect(shortModelLabel("GLM-5.3-Flash (preview)")).toBe("GLM-5.3-Flash");
    expect(shortModelLabel("DeepSeek V4 Flash 0731")).toBe("Flash 0731");
    expect(shortModelLabel("GPT-6 Astra")).toBe("GPT-6 Astra");
    expect(shortModelLabel("Inkling")).toBe("Inkling");
  });
});

describe("MODEL_PROVENANCE_NOTES", () => {
  test("the GLM-5.3-Flash preview row records the listing it was queried under", () => {
    expect(MODEL_LABELS["ox-alpha"]).toBe("GLM-5.3-Flash (preview)");
    expect(MODEL_PROVENANCE_NOTES["ox-alpha"]).toContain(
      'Queried as "Ox Alpha"',
    );
    expect(MODEL_PROVENANCE_NOTES["ox-alpha"]).toContain("2026-08-20");
    expect(
      Object.keys(MODEL_PROVENANCE_NOTES).every((id) => id in MODEL_LABELS),
    ).toBe(true);
  });
});
