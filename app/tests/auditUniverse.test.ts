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
    // Release 20261220: the counts tests/test_disclosures.py recomputes
    // from the frozen annotations and payload (60 models on policyengine-us
    // 2.239.12, 143 exclusions, 1,841 scored outputs per model).
    expect(summarizeAuditUniverse(us)).toEqual({
      annotatedRowCount: 6_512,
      legacyThresholdRowCount: 6_512,
      exactMissCount: 6_509,
      annotatedExactMissCount: 6_509,
      annotatedExactHitCount: 3,
      unannotatedBelowFullBoundedScoreCount: 2_147,
    });
  });
});
