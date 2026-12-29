import { describe, expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import Methodology from "../src/components/Methodology";
import { DetailContent } from "../src/components/ScenarioExplorer";
import {
  explanationSource,
  findReferenceOrigin,
  type ReferenceOrigin,
} from "../src/lib/referenceCorrections";
import type {
  BenchData,
  CountryCode,
  ReferenceCorrection,
  ReferenceDifference,
} from "../src/types";

const correction = (n = 0): ReferenceCorrection => ({
  scenarioId: `scenario_00${n}`,
  variable: "snap",
  source: "engine",
});

const BASIS = {
  "whole dollars":
    "The question shows whole dollars. PolicyEngine's own run gives $288.41.",
  "another reason": "The reference leaves out a premium the question doesn't list.",
};

const difference = (
  source: ReferenceDifference["source"],
  n = 0,
): ReferenceDifference => ({
  scenarioId: `scenario_10${n}`,
  variable: "snap",
  source,
  basis: BASIS[source],
});

function methodology(changes: Partial<BenchData> = {}): string {
  const country: CountryCode = changes.country ?? "us";
  return renderToStaticMarkup(
    createElement(Methodology, {
      data: {
        country,
        scenarios: {},
        modelStats: [],
        programStats: [],
        heatmap: [],
        scenarioPredictions: {},
        failureModes: { programs: [], households: [] },
        policyengineBundles: { us: { model_version: "9.8.7" } },
        ...changes,
      },
      selectedView: country,
      versionId: "x",
      liveVersionId: "x",
    }),
  );
}

describe("where the methodology page says references come from", () => {
  const computes =
    "PolicyEngine-US (policyengine-us 9.8.7) computes each scored PolicyEngine reference output in tax year 2026";
  const computed =
    "with PolicyEngine reference outputs computed by PolicyEngine-US for tax year 2026.";

  test("no list, or corrections to PolicyEngine's own answer, change nothing", () => {
    for (const lists of [
      {},
      { referenceCorrections: [], referenceDifferences: [] },
      { referenceCorrections: [correction(), correction(1)] },
    ]) {
      const html = methodology(lists);
      expect(html).toContain(`${computes}. Income tax references`);
      expect(html).toContain(computed);
    }
  });

  test("the references that PolicyEngine's run doesn't give are counted by source", () => {
    const list = (whole: number, other: number) => [
      ...Array.from({ length: whole }, (_, i) => difference("whole dollars", i)),
      ...Array.from({ length: other }, (_, i) =>
        difference("another reason", i + whole),
      ),
    ];
    const ownRun =
      "Its own run uses the household data with its cents, which no model sees.";
    for (const [whole, other, sentence] of [
      [
        0,
        1,
        "except for one. That one differs from PolicyEngine-US for the reason shown with its explanation.",
      ],
      [
        0,
        3,
        "except for three. Those differ from PolicyEngine-US, each for the reason shown with its explanation.",
      ],
      [
        1,
        0,
        `except for one. We worked that one out from the whole dollars in the question, and PolicyEngine-US gives the same amount from them. ${ownRun}`,
      ],
      [
        2,
        0,
        `except for two. We worked those out from the whole dollars in the questions, and PolicyEngine-US gives the same amounts from them. ${ownRun}`,
      ],
      [
        2,
        1,
        `except for three. We worked two of those out from the whole dollars in the questions, and PolicyEngine-US gives the same amounts from them. ${ownRun} The other one differs from PolicyEngine-US for the reason shown with its explanation.`,
      ],
      [
        1,
        2,
        `except for three. We worked one of those out from the whole dollars in the question, and PolicyEngine-US gives the same amount from them. ${ownRun} The other two differ from PolicyEngine-US, each for the reason shown with its explanation.`,
      ],
    ] as const) {
      const html = methodology({
        referenceCorrections: [correction()],
        referenceDifferences: list(whole, other),
      });
      expect(html).toContain(`${computes}, ${sentence} Income tax references`);
      expect(html).not.toContain(computed);
      expect(html).toContain("with PolicyEngine reference outputs for tax year 2026.");
      expect(html).not.toMatch(/from the law|different answer/);
    }
  });

  test("a board that names no engine release still states the exception", () => {
    expect(
      methodology({
        referenceDifferences: [difference("another reason")],
        policyengineBundles: undefined,
      }),
    ).toContain(
      "PolicyEngine-US computes each scored PolicyEngine reference output in tax year 2026, except for one.",
    );
  });

  test("a board with the older source counts its references that differ", () => {
    const computes =
      "PolicyEngine-US computes each scored PolicyEngine reference output in tax year 2026";
    const older = (count: number) =>
      methodology({
        referenceCorrections: [
          correction(9),
          ...Array.from({ length: count }, (_, i) => ({
            ...correction(i),
            source: "law" as const,
          })),
        ],
        referenceDifferences: undefined,
        policyengineBundles: undefined,
      });
    // The board gives no reason, so no sentence points to one.
    expect(older(1)).toContain(
      `${computes}, except for one. That one differs from PolicyEngine-US. Income tax`,
    );
    expect(older(2)).toContain(
      `${computes}, except for two. Those differ from PolicyEngine-US. Income tax`,
    );
    expect(older(1)).not.toContain("reference outputs computed by PolicyEngine-US");
    expect(older(0)).toContain(`${computes}. Income tax`);
    expect(older(0)).toContain("reference outputs computed by PolicyEngine-US");
  });

  test("the UK page keeps its own sentences", () => {
    const html = methodology({ country: "uk" });
    expect(html).toContain(
      "This app shows the current no-tools UK benchmark on a fixed test set, with PolicyEngine reference outputs computed by PolicyEngine-UK for fiscal year 2026-27.",
    );
    expect(html).toContain("PolicyEngine-UK computes the PolicyEngine reference");
  });
});

describe("the line above a reference's explanation", () => {
  const model = "claude-fable-5";
  const byEngine = "PolicyEngine's calculation gives this reference.";
  // dashboard_schema.py still takes this source, so a board can have it.
  const legacy: ReferenceCorrection = { ...correction(2), source: "law" };

  const detail = (origin?: ReferenceOrigin, acceptedValue?: number) =>
    renderToStaticMarkup(
      createElement(DetailContent, {
        selectedCell: { variable: "snap", model },
        origin,
        predictions: {
          snap: {
            [model]: {
              prediction: 190,
              error: null,
              groundTruth: 288,
              acceptedValue,
              exact: 0,
              referenceExplanation: "The working.",
            },
          },
        },
        country: "us",
        currencySymbol: "$",
        explanationsStatus: "ready",
        versionId: "x",
        liveVersionId: "x",
        onClose: () => {},
      }),
    ).replaceAll("&#x27;", "'");

  const origins = [
    correction(),
    difference("whole dollars"),
    difference("another reason"),
  ];

  test("names no author, since the payload doesn't say who wrote an explanation", () => {
    expect(detail()).toContain(`>${byEngine}<`);
    for (const origin of [undefined, legacy, ...origins]) {
      const html = detail(origin);
      for (const line of explanationSource(origin)) {
        expect(html).toContain(`>${line}<`);
      }
      expect(html).toContain("The working.");
      expect(html).not.toMatch(/language model|calculation trace/);
      // An earlier release may have made the change.
      expect(html).not.toContain("this release");
    }
  });

  test("gives each reference's own reason, and none for the group", () => {
    const other = detail(difference("another reason"));
    expect(other).toContain(
      ">The reference and PolicyEngine differ here, for the reason below.<",
    );
    expect(other).toContain(`>${BASIS["another reason"]}<`);
    const whole = detail(difference("whole dollars"));
    expect(whole).toContain(`>${BASIS["whole dollars"]}<`);
    expect(whole).toContain(
      ">PolicyEngine gives the same amount when it gets the same whole dollars.<",
    );
    // Neither says that anything was wrong, or that the law is the reason.
    for (const html of [other, whole]) {
      expect(html).not.toMatch(/corrected|the law|wrong/);
    }
    expect(detail(correction())).toContain("We corrected this reference.");
    for (const origin of [undefined, correction()]) {
      expect(detail(origin)).not.toMatch(/whole dollars|differ here/);
    }
  });

  test("a board with the older source still opens, with no reason given", () => {
    const html = detail(legacy);
    expect(html).toContain(">The reference and PolicyEngine differ here.<");
    expect(html).not.toMatch(/reason below|the law|calculation gives/);
  });

  test("still names the reference where another answer was accepted", () => {
    const names = "the reference, $288, not the accepted answer above.";
    for (const origin of [undefined, correction(), legacy]) {
      const [line, ...more] = explanationSource(origin);
      expect(more).toEqual([]);
      expect(detail(origin, 190)).toContain(
        `>${line} The explanation is for ${names}<`,
      );
    }
    for (const origin of origins.slice(1)) {
      const lines = explanationSource(origin);
      expect(detail(origin, 190)).toContain(
        `>${lines[0]}</p><p class="mt-1 text-xs text-text-muted">${lines[1]} The explanation is for ${names}`,
      );
    }
  });

  test("finds what a reference rests on in either list", () => {
    const data = {
      referenceCorrections: [correction(), correction(1)],
      referenceDifferences: [
        difference("whole dollars"),
        difference("another reason", 1),
      ],
    };
    const { referenceCorrections: ours, referenceDifferences: theirs } = data;
    expect(findReferenceOrigin(data, "scenario_001", "snap")).toBe(ours[1]);
    expect(findReferenceOrigin(data, "scenario_100", "snap")).toBe(theirs[0]);
    expect(findReferenceOrigin(data, "scenario_101", "snap")).toBe(theirs[1]);
    expect(findReferenceOrigin(data, "scenario_101", "ssi")).toBeUndefined();
    expect(findReferenceOrigin(data, "scenario_102", "snap")).toBeUndefined();
    expect(findReferenceOrigin(data, null, "snap")).toBeUndefined();
    expect(findReferenceOrigin({}, "scenario_100", "snap")).toBeUndefined();
  });
});
