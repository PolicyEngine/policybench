import { describe, expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import Methodology from "../src/components/Methodology";
import ArchivedBoardNotice from "../src/components/ArchivedBoardNotice";
import rawData from "../src/data-summary.json";
import servingConfig from "../src/model-serving-config.json";
import {
  archivedBoardSentences,
  isCurrentBoard,
  modelPageHref,
} from "../src/lib/boardScope";
import type { BenchData, DashboardBundle } from "../src/types";

describe("isCurrentBoard", () => {
  test("only the live version is the current board", () => {
    expect(isCurrentBoard("1.1", "1.1")).toBe(true);
    expect(isCurrentBoard("1.0", "1.1")).toBe(false);
  });

  test("model links retain only archived dataset context", () => {
    expect(modelPageHref("gpt-5.6", "1.1", "1.1")).toBe(
      "/model/gpt-5.6",
    );
    expect(modelPageHref("gpt-5.6", "1.0", "1.1")).toBe(
      "/model/gpt-5.6?dataset=1.0",
    );
  });
});

describe("archivedBoardSentences", () => {
  test("says what an earlier board does differently and how to leave it", () => {
    expect(
      archivedBoardSentences(
        "1.1",
        "One right answer per question, with 143 disputed answers left out - 60 models",
        "1.2",
      ),
    ).toBe(
      "You are viewing an earlier board, v1.1. One right answer per question, with 143 disputed answers left out, 60 models. Pick v1.2 in the dataset menu for the current one.",
    );
    expect(archivedBoardSentences("1.0", null, "1.1")).toBe(
      "You are viewing an earlier board, v1.0. Pick v1.1 in the dataset menu for the current one.",
    );
  });
});

describe("ArchivedBoardNotice", () => {
  const props = {
    liveVersionId: "1.1",
    liveSnapshotDate: "2026-09-01",
    versions: [
      { id: "1.1", label: "1.1" },
      { id: "1.0", label: "1.0" },
    ],
  };

  test("renders archived context from the dataset query", () => {
    const html = renderToStaticMarkup(
      createElement(ArchivedBoardNotice, {
        ...props,
        search: "?dataset=1.0",
      }),
    );
    expect(html).toContain("You came from the archived 1.0 board.");
    expect(html).toContain("current board (snapshot 2026-09-01)");
  });

  test("does not render for the live or absent dataset query", () => {
    expect(
      renderToStaticMarkup(
        createElement(ArchivedBoardNotice, {
          ...props,
          search: "?dataset=1.1",
        }),
      ),
    ).toBe("");
    expect(
      renderToStaticMarkup(
        createElement(ArchivedBoardNotice, { ...props, search: "" }),
      ),
    ).toBe("");
  });
});

describe("dataset switching", () => {
  // The live board's payload summary (prepare-data writes it from the frozen
  // release) and the frozen serving configuration: the copy's counts must
  // come from these, never from hand-typed numbers.
  const data = (rawData as unknown as DashboardBundle).countries.us as BenchData;
  const boardModels = data.modelStats.filter(
    (row) => row.condition === "no_tools",
  ).length;
  const chunked = Object.values(servingConfig.models).filter(
    (treatment) => treatment.request_shape !== "whole scenario",
  ).length;
  const words = ["zero", "one", "two", "three", "four", "five", "six", "seven",
    "eight", "nine", "ten", "eleven", "twelve"];
  const rosterPhrase = `${words[chunked][0].toUpperCase()}${words[chunked].slice(1)} of the ${boardModels} models`;

  function render(versionId: string, changes: Partial<BenchData> = {}): string {
    return renderToStaticMarkup(
      createElement(Methodology, {
        data: { ...data, ...changes },
        selectedView: "us",
        versionId,
        liveVersionId: "1.1",
      }),
    );
  }

  test("the configuration and payload agree on the board's roster", () => {
    expect(Object.keys(servingConfig.models).sort()).toEqual(
      data.modelStats
        .filter((row) => row.condition === "no_tools")
        .map((row) => row.model)
        .sort(),
    );
  });

  test("the current-board roster sentence appears only for the live version", () => {
    expect(render("1.1")).toContain(rosterPhrase);
    expect(render("1.0")).not.toContain(rosterPhrase);
    expect(render("1.0")).toContain("archived snapshot");
  });

  test("labels the methodology scope for the selected board", () => {
    const live = render("1.1");
    expect(live).toContain("This app shows the current no-tools US benchmark");
    expect(live).toContain("Current benchmark scope");
    expect(live).toContain("Latest United States run in this app evaluates");
    // The reference engine comes from the board's own payload.
    const engine = data.policyengineBundles?.us?.model_version;
    expect(engine).toBeTruthy();
    expect(live).toContain(
      `PolicyEngine-US (policyengine-us ${engine}) computes each scored PolicyEngine reference output`,
    );

    const archived = render("1.0");
    expect(archived).toContain("This app is showing the archived 1.0 board");
    expect(archived).toContain("Archived board scope");
    expect(archived).toContain("The archived 1.0 run evaluates");
    expect(archived).not.toContain("Current benchmark scope");
  });

  test("states the engine behind the excluded outputs from the payload", () => {
    const exclusions = data.referenceExclusions ?? [];
    const byEngine = new Map<string, number>();
    for (const exclusion of exclusions) {
      const version = exclusion.engineVersion.replace("policyengine-us ", "");
      byEngine.set(version, (byEngine.get(version) ?? 0) + 1);
    }
    const engine = data.policyengineBundles?.us?.model_version as string;
    // Oldest engine first, as the sentence lists them.
    const groups = [...byEngine.entries()]
      .sort(([a], [b]) => {
        const left = a.split(".").map(Number);
        const right = b.split(".").map(Number);
        for (let i = 0; i < Math.max(left.length, right.length); i += 1) {
          const diff = (left[i] ?? 0) - (right[i] ?? 0);
          if (diff !== 0) return diff;
        }
        return 0;
      })
      .map(([version, count], index) =>
        index === 0
          ? `${count} computed with policyengine-us ${version}`
          : `${count} with ${version}`,
      );
    const html = render("1.1").replaceAll("&#x27;", "'");
    if (exclusions.length > 1) {
      expect(html).toContain(
        `The ${exclusions.length} excluded outputs keep the values they were decided on (${groups.join(", ")})`,
      );
    } else if (exclusions.length === 1) {
      expect(html).toContain("The one excluded output keeps the value");
    }
    const older = [...byEngine.keys()].some((version) => version !== engine);
    expect(html.includes(`${engine} gives a different one`)).toBe(older);
    // An earlier board keeps the sentence its own payload supports.
    if (exclusions.length > 1) {
      expect(render("1.0")).toContain(
        `The ${exclusions.length} excluded outputs keep the values`,
      );
    }
    for (const quiet of [
      render("1.0", { referenceExclusions: undefined }),
      render("1.1", { referenceExclusions: [] }),
    ]) {
      expect(quiet).not.toMatch(/excluded outputs? keeps? the value/);
    }
    expect(
      render("1.1", {
        referenceExclusions: [
          { ...exclusions[0], engineVersion: "policyengine-us 1.755.4" },
        ],
      }),
    ).toContain(
      `The one excluded output keeps the value it was decided on (computed with policyengine-us 1.755.4), even if ${engine} gives a different one.`,
    );
  });

  test("the reference card says what the board does with an open question", () => {
    const printedTable =
      "A state income tax output is not scored where the state's printed tax table and its rate schedule differ by more than $1.";
    const firstAnswer =
      "An answer from a printed table counts too: the IRS Tax Table for taxable income under $100,000, the IRS's credit table, and the printed tables or schedules of 13 states. Where several answers count, the reference is the first of them.";
    const card = (referenceReadings: BenchData["referenceReadings"]) =>
      render("1.1", { referenceReadings }).replaceAll("&#x27;", "'");
    const several = card([
      {
        scenarioId: "scenario_000",
        facts: [],
        rowCount: 2,
        acceptedValues: { snap: [100, 0] },
        pickedRows: {},
      },
    ]);
    expect(several).toContain(firstAnswer);
    expect(several).not.toContain("printed tax table");
    // A board without the record keeps the sentence it was published with.
    const published = card(undefined);
    expect(published).toContain(
      `state tax applies each state's rate schedule. ${printedTable} The displayed variables`,
    );
    expect(published).not.toContain(firstAnswer);
    // A record that lists nothing says neither.
    expect(card([])).toContain(
      "state tax applies each state's rate schedule. The displayed variables",
    );
  });
});
