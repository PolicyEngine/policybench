import { describe, expect, it } from "bun:test";
import { readFileSync } from "node:fs";

import rawData from "../src/data-summary.json";
import type {
  BenchData,
  DashboardBundle,
  ScenarioPrediction,
} from "../src/types";
import {
  AUDIT_SELECTION_RULE,
  summarizeAuditUniverse,
} from "../src/lib/auditUniverse";

const dashboard = rawData as DashboardBundle;

describe("audit universe", () => {
  it("recomputes the frozen US annotation coverage", () => {
    const us = dashboard.countries.us;
    expect(us).toBeDefined();
    if (!us) return;

    expect(AUDIT_SELECTION_RULE).toBe(
      "rows whose legacy threshold score is below 1",
    );
    // docs/benchmark_card.md states the counts that tests/test_disclosures.py
    // recomputes from the frozen annotations and payload.
    const card = readFileSync(
      new URL("../../docs/benchmark_card.md", import.meta.url),
      "utf8",
    );
    const { annotatedExactHitCount, legacyThresholdRowCount, ...stated } =
      summarizeAuditUniverse(us);
    const unstated = Object.entries(stated).filter(
      ([, count]) =>
        !new RegExp(`(?<![\\d,.])${count.toLocaleString("en-US")}(?![,.]?\\d)`).test(
          card,
        ),
    );
    expect(unstated).toEqual([]);
    expect(legacyThresholdRowCount).toBe(stated.annotatedRowCount);
    expect(annotatedExactHitCount).toBe(
      stated.annotatedRowCount - stated.annotatedExactMissCount,
    );
  });

  it("counts only the rows a board scores", () => {
    type Row = Partial<ScenarioPrediction>;
    const audited = (...rows: Row[]) =>
      summarizeAuditUniverse({
        scenarioPredictions: {
          s1: { snap: Object.fromEntries(rows.map((row, i) => [`m${i}`, row])) },
        },
      } as unknown as BenchData);
    const miss: Row = {
      failureSource: "llm_error",
      thresholdScore: 50,
      exact: 0,
      boundedScore: 90,
    };
    const hit: Row = { thresholdScore: 100, exact: 100, boundedScore: 100 };
    const none = {
      annotatedRowCount: 0,
      legacyThresholdRowCount: 0,
      exactMissCount: 0,
      annotatedExactMissCount: 0,
      annotatedExactHitCount: 0,
      unannotatedBelowFullBoundedScoreCount: 0,
    };
    expect(audited()).toEqual(none);
    expect(audited(hit, { ...miss, scored: false })).toEqual(none);
    expect(audited(hit, miss)).toEqual({
      ...none,
      annotatedRowCount: 1,
      legacyThresholdRowCount: 1,
      exactMissCount: 1,
      annotatedExactMissCount: 1,
    });
    expect(
      audited(miss, { ...miss, exact: 100 }, { ...hit, exact: 0, boundedScore: 99 }),
    ).toEqual({
      annotatedRowCount: 2,
      legacyThresholdRowCount: 2,
      exactMissCount: 2,
      annotatedExactMissCount: 1,
      annotatedExactHitCount: 1,
      unannotatedBelowFullBoundedScoreCount: 1,
    });
    // A returned question whose new answers no judge has read stops the count.
    expect(() => audited({ ...miss, failureSource: undefined })).toThrow(
      "Audit annotations differ from the legacy-threshold selection on 1 rows",
    );
  });
});
