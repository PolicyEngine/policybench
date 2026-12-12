import { expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { PROMPT_EXAMPLE_KNOWN_ISSUE } from "../src/lib/knownIssues";

test("the prompt-example note keeps its approved wording", () => {
  expect(PROMPT_EXAMPLE_KNOWN_ISSUE).toBe(
    "Known issue: models that answer in JSON with explanations (18 of the 58 models on the December board, and the four Gemini models on the June board) saw a prompt example with one extra closing brace, so the example was not valid JSON. Models that answer through a tool call never saw it. We keep the prompt unchanged so every model on a board answers the same text; the fix takes effect when every model is asked again.",
  );
});

test("the methodology page shows the note on the US view only", () => {
  const source = readFileSync(
    join(import.meta.dir, "../src/components/Methodology.tsx"),
    "utf8",
  );
  const use = source.indexOf("{PROMPT_EXAMPLE_KNOWN_ISSUE}");
  expect(use).toBeGreaterThan(-1);
  const branch = source.lastIndexOf('country === "us"', use);
  expect(branch).toBeGreaterThan(-1);
  expect(source.slice(branch, use)).not.toContain(") : null}");
});
