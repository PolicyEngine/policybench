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
    // Release 20261203: the counts tests/test_disclosures.py recomputes
    // from the frozen annotations and payload (57 models on policyengine-us
    // 2.165.7; release 20261111: 9,132 annotated, 2,497 unannotated).
    expect(summarizeAuditUniverse(us)).toEqual({
      annotatedRowCount: 9_533,
      legacyThresholdRowCount: 9_533,
      exactMissCount: 9_529,
      annotatedExactMissCount: 9_529,
      annotatedExactHitCount: 4,
      unannotatedBelowFullBoundedScoreCount: 2_953,
    });
  });
});
