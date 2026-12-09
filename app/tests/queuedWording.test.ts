import { describe, expect, test } from "bun:test";
import { existsSync, readFileSync } from "node:fs";

import artifact from "../src/data.artifact.json";

/**
 * The live-asset half of the queued wording rule (docs/queued_wording.json,
 * policybench/queued_wording.py). The Python tests read the committed record,
 * case notes and frozen snapshot; an annotation-class republish can move the
 * live asset ahead of the frozen snapshot, so this test reads the asset the
 * pointer names. scripts/prepare-data.ts downloads it to .cache/ and checks its
 * sha256 before the tests run (`bun run test`, and CI's app job).
 */

type QueueFile = {
  queued_after: string;
  deferred_by: { release: string; reason: string }[];
  amendments: { case_id: string; old: string }[];
};

const queue = JSON.parse(
  readFileSync(new URL("../../docs/queued_wording.json", import.meta.url), "utf8"),
) as QueueFile;

/** Whether the release `tag` may still publish a queued old text. */
function pendingAllowed(file: QueueFile, tag: string): boolean {
  return (
    tag === file.queued_after ||
    file.deferred_by.some((deferral) => deferral.release === tag)
  );
}

/** Every string in `payload`, object keys included, that holds a queued old text. */
function queuedTextHits(file: QueueFile, payload: unknown): string[] {
  const olds = [...new Set(file.amendments.map((item) => item.old))];
  const hits: string[] = [];
  const stack: unknown[] = [payload];
  while (stack.length > 0) {
    const value = stack.pop();
    if (typeof value === "string") {
      for (const old of olds) {
        if (value.includes(old)) hits.push(value.slice(0, 120));
      }
    } else if (Array.isArray(value)) {
      // A loop, since spreading a long array into push can overflow the stack.
      for (const item of value) stack.push(item);
    } else if (value !== null && typeof value === "object") {
      for (const [key, item] of Object.entries(value)) {
        stack.push(key, item);
      }
    }
  }
  return hits;
}

const livePath = new URL(
  `../.cache/dashboard-data-${artifact.sha256.slice(0, 16)}.json`,
  import.meta.url,
);
const mayPend = pendingAllowed(queue, artifact.tag);

describe("queued wording", () => {
  test("the check finds a queued old text in any string, however escaped", () => {
    const old = queue.amendments[0].old;
    // JSON.parse decodes every escape, so "\u0074he" is "the".
    const escaped = JSON.parse(
      `{"cells": [{"caseAnnotation": "\\u0074${JSON.stringify(old).slice(2, -1)}"}]}`,
    );
    expect(queuedTextHits(queue, escaped)).toHaveLength(1);
    expect(queuedTextHits(queue, { [old]: 1 })).toHaveLength(1);
    expect(queuedTextHits(queue, { cells: [{ caseAnnotation: "clean" }] })).toEqual(
      [],
    );
    expect(pendingAllowed(queue, queue.queued_after)).toBe(true);
    expect(pendingAllowed(queue, "dashboard-data-29991231")).toBe(false);
  });

  // While the pointer names the release the queue follows, or a deferring
  // release, the old text may stay; prepare-data has always run in CI.
  test.skipIf(mayPend || (!existsSync(livePath) && !process.env.CI))(
    "the live asset publishes no queued old text once the pointer moves on",
    () => {
      expect(existsSync(livePath)).toBe(true);
      const payload: unknown = JSON.parse(readFileSync(livePath, "utf8"));
      expect(queuedTextHits(queue, payload)).toEqual([]);
    },
  );
});
