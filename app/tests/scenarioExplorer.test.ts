import { describe, expect, spyOn, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import frozenServingConfig from "../../paper/snapshot/20260501/model_serving_config.json";
import RequestShapeNotice from "../src/components/RequestShapeNotice";

type ServingConfiguration = {
  models: Record<string, { request_shape: string }>;
};

const servingModels = (frozenServingConfig as ServingConfiguration).models;

function renderNotice(model: string, versionId = "1.1"): string {
  return renderToStaticMarkup(
    createElement(RequestShapeNotice, {
      model,
      requestShape: servingModels[model]?.request_shape,
      versionId,
      liveVersionId: "1.1",
    }),
  );
}

describe("RequestShapeNotice", () => {
  test("renders the frozen output-subset count for a chunked live-board model", () => {
    const html = renderNotice("gpt-5.5");

    expect(html).toContain(
      "GPT-5.5 answered this household over 3-output subsets of this prompt",
    );
    expect(html).toContain("serving-configuration table");
  });

  test("does not render for a whole-scenario model", () => {
    expect(renderNotice("gpt-5.6-sol")).toBe("");
  });

  test("does not apply the live serving configuration to an archived board", () => {
    expect(renderNotice("gpt-5.5", "1.0")).toBe("");
  });
});

import ScenarioExplorer, {
  DetailContent,
} from "../src/components/ScenarioExplorer";
import {
  describeExclusionReason,
  findReferenceExclusion,
  predictionStatus,
} from "../src/lib/predictionStatus";
import { formatCurrency } from "../src/format";
import { hardestCases } from "../src/lib/modelPage";
import * as explanationHooks from "../src/lib/useExplanations";
import type {
  BenchData,
  ReferenceExclusion,
  ScenarioPrediction,
  ScenarioPredictionsByVariable,
} from "../src/types";

const SSI_EXCLUSION: ReferenceExclusion = {
  scenarioId: "scenario_064",
  variable: "ssi",
  reasonCode: "reference_depends_on_unlisted_input",
  unlistedInput: "meets_ssi_disability_criteria",
  alternativeReading:
    "The household's 'is disabled' fact is read as meeting the SSI disability criterion.",
  frozenValue: 0,
  alternativeValue: 11928,
  engineVersion: "policyengine-us 1.755.4",
  decidedOn: "2026-09-05",
  note: "",
};

function excludedRow(overrides: Partial<ScenarioPrediction> = {}): ScenarioPrediction {
  return {
    prediction: 11928,
    error: 11928,
    groundTruth: 0,
    scored: false,
    excludedReason: "reference_depends_on_unlisted_input",
    excludedInput: "meets_ssi_disability_criteria",
    exact: 0,
    failureSource: "prompt_ambiguity",
    annotation:
      "The prompt lists 'is disabled' but never the SSI disability criterion.",
    ...overrides,
  };
}

function renderDetail(
  pred: ScenarioPrediction | undefined,
  {
    exclusion,
    variable = "ssi",
    model = "gpt-5.6-sol",
  }: { exclusion?: ReferenceExclusion; variable?: string; model?: string } = {
    exclusion: SSI_EXCLUSION,
  },
): string {
  return renderToStaticMarkup(
    createElement(DetailContent, {
      selectedCell: { variable, model },
      exclusion,
      predictions: { [variable]: pred ? { [model]: pred } : {} },
      country: "us",
      currencySymbol: "$",
      explanationsStatus: "ready",
      versionId: "1.1",
      liveVersionId: "1.1",
      onClose: () => {},
    }),
  );
}

function renderExplorer(
  predictions: ScenarioPredictionsByVariable,
  referenceExclusions?: ReferenceExclusion[],
): string {
  const data: BenchData = {
    country: "us",
    scenarios: {
      sample: {
        country: "us",
        state: "CA",
        numAdults: 1,
        numChildren: 0,
        totalIncome: 1000,
        prompt: { tool: "Structured prompt", json: "JSON prompt" },
      },
    },
    scenarioPredictions: { sample: predictions },
    referenceExclusions,
    modelStats: [],
    programStats: [],
    heatmap: [],
    failureModes: { programs: [], households: [] },
  };
  return renderToStaticMarkup(
    createElement(ScenarioExplorer, {
      data,
      versionId: "1.1",
      liveVersionId: "1.1",
    }),
  );
}

function firstAnswer(html: string): string {
  const button = html.split("<tbody>")[1].match(/<button\b.*?<\/button>/s);
  if (!button) throw new Error("Missing answer button");
  return button[0];
}

describe("scenario answer grid", () => {
  const model = "gpt-fixture";
  const hit: ScenarioPrediction = {
    prediction: 100,
    groundTruth: 100,
    error: 0,
    exact: 100,
  };

  for (const { name, variable, pred, label, value } of [
    {
      name: "a miss within 10%",
      variable: "ssi",
      pred: { prediction: 105, groundTruth: 100, error: 5, exact: 0 },
      label: "SSI",
      value: "$105",
    },
    {
      name: "a yes flag against no",
      variable: "free_school_meals_eligible",
      pred: { prediction: 1, groundTruth: 0, error: 1, exact: 0 },
      label: "Free school meals eligibility",
      value: "Yes",
    },
  ]) {
    test(`${name} looks and reads as Off in the grid and detail`, () => {
      const html = renderExplorer({ [variable]: { [model]: pred } });
      const button = firstAnswer(html);
      expect(button).toContain(">Off<");
      expect(button).toContain(`aria-label="${model}, ${label}, ${value}, Off"`);
      expect(button).toContain("text-danger-text");
      expect(button).not.toContain("color:var(--color-teal");
      expect(renderDetail(pred, { variable, model })).toContain(">Off<");
    });
  }

  test("an exact hit can have both audit and case notes", () => {
    const pred = { ...hit, thresholdScore: 90 };
    const notes = { annotation: "Audit", caseAnnotation: "Case" };
    const hook = spyOn(explanationHooks, "useExplanations").mockReturnValue({
      status: "ready",
      explanations: {
        country: "us",
        scenarios: {
          sample: {
            ssi: { models: { [model]: notes } },
            tanf: { models: { [model]: { annotation: "Another audit" } } },
          },
        },
      },
      retry: () => {},
    });
    try {
      const html = renderExplorer({
        ssi: { [model]: pred },
        tanf: { [model]: hit },
      });
      const button = firstAnswer(html);
      expect(button).toContain(">Correct<");
      expect(button).toContain(`aria-label="${model}, SSI, $100, Correct"`);
      expect(button).toContain("text-success-text");
      expect(renderDetail({ ...pred, ...notes }, { model })).toContain(">Correct<");
      expect(html).toContain(
        "Audit notes appear on 2 of these rows and case notes on 1.",
      );
      expect(html).not.toMatch(/developer audit|incorrect|wrong models/i);
    } finally {
      hook.mockRestore();
    }
  });

  test("an unparsed answer and an absent row have distinct labels", () => {
    const pred = { prediction: null, groundTruth: 100, error: null };
    const unparsed = firstAnswer(renderExplorer({ ssi: { [model]: pred } }));
    expect(unparsed).toContain(">Unparsed<");
    expect(unparsed).toContain(`aria-label="${model}, SSI, Unparsed"`);
    const detail = renderDetail(pred, { model });
    expect(detail).toContain(">Unparsed<");
    expect(detail).toContain("no parseable prediction");
    expect(detail).not.toContain(">Off<");

    const absent = firstAnswer(
      renderExplorer({ ssi: {}, tanf: { [model]: hit } }),
    );
    expect(absent).toContain(">No data<");
    expect(absent).toContain(`aria-label="${model}, SSI, No data"`);
    expect(renderDetail(undefined, { model })).toContain(
      `No data for ${model} on SSI`,
    );
  });

  for (const reasonCode of [
    "reference_depends_on_unlisted_input",
    "reference_engine_defect",
    "reference_law_published_after_freeze",
  ]) {
    test(`an excluded hit stays neutral and uses the matching ${reasonCode} record`, () => {
      const exclusion: ReferenceExclusion = {
        scenarioId: "sample",
        variable: "ssi",
        reasonCode,
        alternativeReading: "Alternative",
        frozenValue: 100,
        alternativeValue: 120,
        engineVersion: "fixture",
        decidedOn: "2026-01-01",
        note: "",
      };
      const pred = { ...hit, scored: false, excludedReason: "row_reason" };
      const html = renderExplorer({ ssi: { [model]: pred } }, [
        { ...exclusion, scenarioId: "other", reasonCode: "wrong_household" },
        { ...exclusion, variable: "tanf", reasonCode: "wrong_variable" },
        exclusion,
      ]);
      const button = firstAnswer(html);
      expect(button).toContain(">Excluded<");
      expect(button).toContain(`aria-label="${model}, SSI, $100, Excluded"`);
      expect(button).not.toMatch(/text-success|text-danger|color:var/);
      const reason = describeExclusionReason(reasonCode);
      expect(button).toContain(reason);
      expect(html).not.toMatch(/wrong household|wrong variable|row reason/);
      const detail = renderDetail(pred, { model, exclusion });
      expect(detail).toContain(">Excluded<");
      expect(detail).toContain(reason);
    });
  }

  test("exclusion takes priority over a null answer and uses the row reason", () => {
    const pred = {
      prediction: null,
      groundTruth: 100,
      error: null,
      scored: false,
      excludedReason: "reference_engine_defect",
    };
    const html = renderExplorer({ ssi: { [model]: pred } });
    expect(firstAnswer(html)).toContain(">Excluded<");
    expect(html).toContain(describeExclusionReason(pred.excludedReason));
    expect(renderDetail(pred, { model })).toContain(">Excluded<");
  });

  test("missing exclusion metadata never implies an unlisted input", () => {
    const pred = { ...hit, scored: false, annotation: "Audit" };
    const html = renderExplorer({ ssi: { [model]: pred } });
    const detail = renderDetail(pred, { model });
    for (const view of [html, detail]) {
      expect(view).toContain("Excluded from scoring");
      expect(view).toContain("No reason was provided");
      expect(view).not.toMatch(/never listed|unlisted input/);
    }
    expect(detail).toContain("compares the answer with the frozen reference");
  });

  test("both prompt format buttons expose the selected format", () => {
    const html = renderExplorer({ ssi: { [model]: hit } });
    expect(html).toMatch(
      /<button[^>]*aria-pressed="true"[^>]*>Structured schema<\/button>/,
    );
    expect(html).toMatch(
      /<button[^>]*aria-pressed="false"[^>]*>JSON schema<\/button>/,
    );
    expect(html).toContain(">Structured prompt</pre>");
  });

  test("the detail says where the reference comes from, and never who wrote the text", () => {
    const html = renderDetail(
      { ...hit, referenceExplanation: "Sample narrative." },
      { model },
    );
    const source = "PolicyEngine&#x27;s calculation gives this reference.";
    expect(html).toContain(source);
    expect(html).not.toContain("language model");
    expect(html).toContain("Sample narrative.");
    expect(html).not.toContain("PolicyEngine derivation");
    expect(renderDetail(hit, { model })).not.toContain(source);
  });
});

describe("prediction detail for excluded outputs", () => {
  test("labels an excluded miss Excluded, not Off, and shows the exclusion record", () => {
    const html = renderDetail(excludedRow());

    expect(html).toContain(">Excluded<");
    expect(html).not.toContain(">Off<");
    expect(html).not.toContain(">Correct<");
    expect(html).not.toContain(">Error<");
    expect(html).toContain("None, for any model");
    expect(html).toContain("Excluded from scoring");
    expect(html).toContain(
      'never listed (<code class="font-[family-name:var(--font-mono)] text-[12px]">' +
        "meets_ssi_disability_criteria</code>). The prediction above",
    );
    expect(html).toContain("Under that reading the reference is");
    expect(html).toContain("$11,928");
    expect(html).toContain("policyengine-us 1.755.4");
    expect(html).toContain("Prompt ambiguity");
    expect(html).toContain("never the SSI disability criterion");
  });

  test("shows prose and mixed inputs in parentheses as plain text", () => {
    const clause = "whether the SSI disability criterion is met";
    const mixed = "taxability of survivor_benefits";
    for (const [unlistedInput, expected] of [
      [clause, clause],
      [mixed, mixed],
      [`${clause}.`, clause],
      [`  ${mixed}.  `, mixed],
    ]) {
      const html = renderDetail(excludedRow(), {
        exclusion: { ...SSI_EXCLUSION, unlistedInput },
      });
      expect(html).toContain(`never listed (${expected}). The prediction above`);
      expect(html).not.toContain("<code");
    }
  });

  test("a cent between the frozen and the other value shows, whatever the answer", () => {
    const html = renderDetail(excludedRow({ groundTruth: 100.01, prediction: 100.015 }), {
      exclusion: { ...SSI_EXCLUSION, frozenValue: 100.01, alternativeValue: 100.02 },
    });
    expect(html).toContain("$100.01<");
    expect(html).toContain("$100.02<");
    expect(html).not.toContain("$100<");
  });

  test("half a cent below zero shows as another amount too", () => {
    const html = renderDetail(excludedRow({ groundTruth: -100.015, prediction: -100.01 }), {
      exclusion: { ...SSI_EXCLUSION, frozenValue: -100.015, alternativeValue: -100.01 },
    });
    const shown = [...html.matchAll(/>(-?\$[\d.,]+)</g)].map((match) => match[1]);
    expect(shown).toEqual(["-$100.02", "-$100.01", "-$100.01", "-$100.02"]);
  });

  test("a cent shows in every order of the three amounts, and below zero", () => {
    const cents = (value: number) => formatCurrency(value, "$", true);
    const triples = [
      [100.015, 100.01, 100.02],
      [100.4999, 100.5001, 101.2],
      [100.014, 100.01, 100.018],
    ];
    const orders = [[0, 1, 2], [0, 2, 1], [1, 0, 2], [1, 2, 0], [2, 0, 1], [2, 1, 0]];
    for (const triple of [...triples, ...triples.map((t) => t.map((v) => -v))]) {
      for (const order of orders) {
        const amounts = order.map((i) => triple[i]);
        const [frozenValue, alternativeValue, prediction] = amounts;
        const html = renderDetail(excludedRow({ groundTruth: frozenValue, prediction }), {
          exclusion: { ...SSI_EXCLUSION, frozenValue, alternativeValue },
        });
        // The reference and the answer, then the note's other value and the frozen one.
        const shown = [...html.matchAll(/>(-?\$[\d.,]+)</g)].map((match) => match[1]);
        expect(shown).toHaveLength(4);
        const [reference, answer, other, frozen] = shown;
        expect(frozen).toBe(reference);
        const texts = [reference, other, answer];
        for (const [i, j] of [[0, 1], [0, 2], [1, 2]]) {
          expect(texts[i] === texts[j]).toBe(cents(amounts[i]) === cents(amounts[j]));
        }
      }
    }
  });

  test("a miss told in cents has its two amounts in cents", () => {
    const amounts = (groundTruth: number, prediction: number) =>
      [...renderDetail({ prediction, groundTruth, error: null, exact: 0 }, {}).matchAll(/>(-?\$[\d.,]+)/g)].map(
        (match) => match[1],
      );
    expect(amounts(10.4, 11.6)).toEqual(["$10.40", "$11.60", "$1.20"]);
    expect(amounts(11.6, 10.4)).toEqual(["$11.60", "$10.40", "$1.20"]);
    expect(amounts(10.4, 12.4)).toEqual(["$10", "$12", "$2"]);
  });

  test("the error is the two amounts' own difference, rounded once", () => {
    const shown = (groundTruth: number, prediction: number) => {
      const html = renderDetail({ prediction, groundTruth, error: null, exact: 0 }, {});
      return [
        ...[...html.matchAll(/>(-?\$[\d.,]+)</g)].map((match) => match[1]),
        html.match(/(?:just over )?\$[\d.,]+ (?:over|under)/)![0],
      ];
    };
    // As floats, each difference is a hair under its half.
    expect(shown(11.415, 10.4)).toEqual(["$11.42", "$10.40", "$1.02 under"]);
    expect(shown(-10.4, -11.415)).toEqual(["-$10.40", "-$11.42", "$1.02 under"]);
    expect(shown(1.6, 4.1)).toEqual(["$2", "$4", "$3 over"]);
    // It never reads as $1 where the answer is wrong.
    expect(shown(100, 101.004)).toEqual(["$100.00", "$101.004", "just over $1 over"]);
  });

  test("the error names the accepted amount that the dialog shows", () => {
    const html = renderDetail(
      excludedRow({
        groundTruth: 0,
        acceptedValue: 0.004,
        prediction: -1,
        scored: true,
        excludedReason: undefined,
        excludedInput: undefined,
      }),
      {},
    );
    expect(html).toContain("just over $1 under an accepted answer of $0.004");
  });

  test("an excluded answer matching the frozen value is not labeled Correct", () => {
    const html = renderDetail(
      excludedRow({
        prediction: 0,
        error: 0,
        exact: 100,
        failureSource: undefined,
        annotation: undefined,
      }),
    );

    expect(html).toContain(">Excluded<");
    expect(html).not.toContain(">Correct<");
    expect(html).not.toContain("Not yet reviewed");
  });

  test("says the audit note of an excluded output compares with the frozen reference", () => {
    const html = renderDetail(excludedRow());

    expect(html).toContain('data-testid="excluded-audit-caveat"');
    expect(html).toContain(
      "This audit note compares the answer with the frozen reference, which assumes one reading of the unlisted input described above.",
    );
    const defect = renderDetail(
      excludedRow({ excludedReason: "reference_engine_defect" }),
      {},
    );
    expect(defect).toContain(
      "This audit note compares the answer with the frozen reference, which carries the engine defect described above.",
    );
  });

  test("a scored miss carries no excluded-output caveat", () => {
    const html = renderDetail(
      excludedRow({ scored: true, excludedReason: undefined, excludedInput: undefined }),
      {},
    );
    expect(html).not.toContain("excluded-audit-caveat");
    expect(html).toContain("never the SSI disability criterion");
  });

  test("falls back to the row's own exclusion fields without a release record", () => {
    const html = renderDetail(excludedRow(), {});

    expect(html).toContain(">Excluded<");
    expect(html).toContain("meets_ssi_disability_criteria");
    expect(html).not.toContain("Under that reading");
  });

  test("a scored miss keeps the Off label and its error", () => {
    const html = renderDetail({
      prediction: 11928,
      error: 11928,
      groundTruth: 0,
      scored: true,
      exact: 0,
      failureSource: "llm_error",
      annotation: "Applied SSI without the disability criterion.",
    });

    expect(html).toContain(">Off<");
    expect(html).toContain(">Error<");
    expect(html).not.toContain("Excluded from scoring");
  });
});

describe("predictionStatus", () => {
  test("excluded outranks correctness and parse state", () => {
    expect(predictionStatus(excludedRow({ exact: 100 }), 0, false)).toBe(
      "excluded",
    );
    expect(
      predictionStatus(excludedRow({ prediction: null, exact: 0 }), 0, false),
    ).toBe("excluded");
    expect(
      predictionStatus(
        { prediction: null, error: null, groundTruth: 0 },
        0,
        false,
      ),
    ).toBe("unparsed");
    expect(
      predictionStatus(
        { prediction: 0, error: 0, groundTruth: 0, exact: 100 },
        0,
        false,
      ),
    ).toBe("correct");
    expect(
      predictionStatus(
        { prediction: 5, error: 5, groundTruth: 0, exact: 0 },
        0,
        false,
      ),
    ).toBe("off");
  });

  test("an amount without a stored mark goes by the model page's rule", () => {
    const statusOf = (prediction: number, groundTruth: number, more = {}) =>
      predictionStatus({ prediction, groundTruth, error: null, ...more }, groundTruth, false);
    expect(statusOf(103, 100)).toBe("off");
    expect(statusOf(101, 100)).toBe("correct");
    expect(statusOf(1.64, 2.64)).toBe("correct");
    expect(statusOf(1.004, 0)).toBe("off");
    // The threshold score also asks for 1%, so it can't stand for the mark.
    expect(statusOf(13, 12.78, { thresholdScore: 75 })).toBe("correct");
    const bench = {
      country: "us",
      scenarioPredictions: {
        miss: { ssi: { m: { prediction: 103, groundTruth: 100, error: 3 } } },
        hit: { ssi: { m: { prediction: 13, groundTruth: 12.78, error: 0.22 } } },
      },
    } as unknown as BenchData;
    expect(hardestCases(bench, "m").map((entry) => entry.scenarioId)).toEqual(["miss"]);
  });

  test("findReferenceExclusion matches on scenario and variable", () => {
    expect(
      findReferenceExclusion([SSI_EXCLUSION], "scenario_064", "ssi"),
    ).toBe(SSI_EXCLUSION);
    expect(
      findReferenceExclusion([SSI_EXCLUSION], "scenario_064", "snap"),
    ).toBeUndefined();
    expect(findReferenceExclusion(undefined, "scenario_064", "ssi")).toBeUndefined();
    expect(findReferenceExclusion([SSI_EXCLUSION], null, "ssi")).toBeUndefined();
  });
});

describe("engine-defect exclusion note", () => {
  const DEFECT_EXCLUSION: ReferenceExclusion = {
    scenarioId: "scenario_049",
    variable: "federal_income_tax_before_refundable_credits",
    reasonCode: "reference_engine_defect",
    rootCause: "r02_ira_219g",
    defect:
      "The engine deducts traditional IRA contributions without the active-participant phase-out",
    law: "26 U.S.C. 219(g); IRS Notice 2025-67",
    upstream: "PolicyEngine/policyengine-us#0000",
    alternativeReading:
      "Under 219(g) a covered participant above $149,000 of joint MAGI deducts nothing.",
    frozenValue: 30543.91,
    alternativeValue: 30702.59,
    engineVersion: "policyengine-us 1.755.4",
    decidedOn: "2026-09-22",
    note: "",
  };

  test("states the defect, the law, the corrected value and the upstream issue", async () => {
    const { default: ExclusionNote } = await import("../src/components/ExclusionNote");
    const html = renderToStaticMarkup(
      createElement(ExclusionNote, {
        pred: excludedRow({
          groundTruth: 30543.91,
          prediction: 30702.59,
          excludedReason: "reference_engine_defect",
          excludedInput: "r02_ira_219g",
        }),
        exclusion: DEFECT_EXCLUSION,
        isBinary: false,
        currencySymbol: "$",
      }),
    );
    expect(html).toContain("misapplies the law");
    expect(html).toContain("active-participant phase-out");
    expect(html).toContain("26 U.S.C. 219(g)");
    expect(html).toContain("$30,703");
    expect(html).toContain("$30,544");
    expect(html).toContain("PolicyEngine/policyengine-us#0000");
    expect(html).toContain(
      "Corrected value computed with policyengine-us 1.755.4 and a sandbox fix of the rule",
    );
    // The engine-defect note never presents the root cause as an unlisted input.
    expect(html).not.toContain("never listed");
    expect(html).not.toContain("<code");
  });

  test("says a corrected value came from the law when no engine gave it", async () => {
    const { default: ExclusionNote } = await import("../src/components/ExclusionNote");
    const html = renderToStaticMarkup(
      createElement(ExclusionNote, {
        pred: excludedRow({ excludedReason: "reference_engine_defect" }),
        exclusion: {
          ...DEFECT_EXCLUSION,
          alternativeSource: "20% of a federal credit of $500",
        },
        isBinary: false,
        currencySymbol: "$",
      }),
    );
    expect(html).toContain(
      "Corrected value from the law: 20% of a federal credit of $500. The frozen value comes from policyengine-us 1.755.4",
    );
    expect(html).not.toContain("sandbox");
  });

  test("says where a later law's value came from", async () => {
    const { default: ExclusionNote } = await import("../src/components/ExclusionNote");
    const shown = (source?: string) =>
      renderToStaticMarkup(
        createElement(ExclusionNote, {
          pred: excludedRow({ excludedReason: "reference_law_published_after_freeze" }),
          exclusion: {
            ...DEFECT_EXCLUSION,
            reasonCode: "reference_law_published_after_freeze",
            published: "USDA published the 2027 figures on August 21, 2026",
            alternativeSource: source,
          },
          isBinary: false,
          currencySymbol: "$",
        }),
      );
    expect(shown()).toContain(
      "Both values computed with policyengine-us 1.755.4; excluded by the developers on 2026-09-22.",
    );
    const byLaw = shown("nine months at $298 and three at $306");
    expect(byLaw).toContain(
      "Value under the published figure from the law: nine months at $298 and three at $306. The frozen value comes from policyengine-us 1.755.4; excluded by the developers on 2026-09-22.",
    );
    expect(byLaw).not.toContain("Both values");
  });
});

test("a lawful choice the facts leave open never reads as an engine error", async () => {
  const { default: ExclusionNote } = await import("../src/components/ExclusionNote");
  const choice = "whether the filer chose the refundable or the nonrefundable credit";
  const html = renderToStaticMarkup(
    createElement(ExclusionNote, {
      pred: excludedRow({ prediction: 100, excludedInput: choice }),
      exclusion: {
        ...SSI_EXCLUSION,
        variable: "state_refundable_credits",
        unlistedInput: choice,
        alternativeReading:
          "The filer can choose either credit. This reading has the filer choose the refundable one.",
        alternativeValue: 100,
        law: "Made-up Code 1(b)(3); the nonrefundable credit is in 1(b)(2)",
      },
      isBinary: false,
      currencySymbol: "$",
    }),
  );
  expect(html).toContain(`fact or choice the household facts never listed (${choice})`);
  expect(html).toContain("Under that reading the reference is");
  expect(html).toContain(
    "The alternative follows Made-up Code 1(b)(3); the nonrefundable credit is in 1(b)(2).",
  );
  expect(html).not.toMatch(/misapplies|defect|[Cc]orrected value/);
});

test("credits a reviewed Medicaid alternative to the legal reading", async () => {
  const { default: ExclusionNote } = await import("../src/components/ExclusionNote");
  const html = renderToStaticMarkup(
    createElement(ExclusionNote, {
      pred: excludedRow({ groundTruth: 0, prediction: 1 }),
      exclusion: {
        scenarioId: "scenario_102",
        variable: "head_medicaid_eligible",
        reasonCode: "reference_depends_on_unlisted_input",
        unlistedInput: "nc_working_disabled_medicaid",
        alternativeReading: "Both spouses qualify.",
        frozenValue: 0,
        alternativeValue: 1,
        engineVersion: "policyengine-us 2.238.11",
        decidedOn: "2026-12-18",
        law: "NCGS 108A-66.1",
        note: "",
      },
      isBinary: true,
      currencySymbol: "$",
    }),
  );
  expect(html).toContain("NCGS 108A-66.1");
  expect(html).not.toContain("Both values recomputed");
});
