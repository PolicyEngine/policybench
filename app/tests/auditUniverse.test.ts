import { describe, expect, it } from "bun:test";

import rawData from "../src/data-summary.json";
import type { DashboardBundle } from "../src/types";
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
    // Release 20261206: the counts tests/test_disclosures.py recomputes
    // from the frozen annotations and payload (58 models on policyengine-us
    // 2.173.0; release 20261203: 9,533 annotated, 2,953 unannotated).
    expect(summarizeAuditUniverse(us)).toEqual({
      annotatedRowCount: 9_673,
      legacyThresholdRowCount: 9_673,
      exactMissCount: 9_669,
      annotatedExactMissCount: 9_669,
      annotatedExactHitCount: 4,
      unannotatedBelowFullBoundedScoreCount: 3_014,
    });
  });
});
