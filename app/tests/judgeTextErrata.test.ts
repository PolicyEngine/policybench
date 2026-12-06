import { describe, expect, test } from "bun:test";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import JudgeTextCorrections from "../src/components/JudgeTextCorrections";
import { DetailContent } from "../src/components/ScenarioExplorer";
import artifact from "../src/data.artifact.json";
import registryJson from "../src/data.versions.json";
import {
  isLivePointerRef,
  parseDataVersionRegistry,
} from "../src/lib/dataVersions";
import type { ExplanationsFile } from "../src/lib/explanations";
import {
  AUDIT_JUDGE_MODELS,
  JUDGE_TEXT_ERRATA,
  JUDGE_TEXT_ERRATA_URL,
  PARSE_FAILURE_NOTE,
  auditJudgeNames,
  caseNoteErrata,
  judgeTextErrataForCell,
  rowErrata,
  rowSpan,
  type JudgeTextErratum,
} from "../src/lib/judgeTextErrata";
import { MODEL_LABELS } from "../src/modelMeta";
import type { ScenarioPrediction } from "../src/types";

const entries = JUDGE_TEXT_ERRATA.entries;

const page = readFileSync(
  new URL("../../docs/fable52/judge_text_errata.md", import.meta.url),
  "utf8",
);

type PageEntry = {
  heading: string;
  where: string;
  text?: string;
  correction?: string;
  source?: string;
  scoring?: string;
};

function parsePage(markdown: string): PageEntry[] {
  const [, body] = markdown.split("\n## Entries\n\n");
  const parsed: PageEntry[] = [];
  let heading = "";
  for (const line of body.split("\n")) {
    const cell = line.match(/^### `(.+)`$/);
    if (cell) {
      heading = cell[1];
      continue;
    }
    const where = line.match(/^- \*\*Where:\*\* (.*)$/);
    if (where) {
      parsed.push({ heading, where: where[1] });
      continue;
    }
    const field = line.match(/^ {2}- \*\*(Text|Correction|Source|Scoring):\*\* (.*)$/);
    if (field) {
      const key = field[1].toLowerCase() as
        | "text"
        | "correction"
        | "source"
        | "scoring";
      parsed[parsed.length - 1][key] = field[2];
    }
  }
  return parsed;
}

/** The app ids a "where" names, split independently of the generator. */
function namedModels(where: string): string[] {
  const idByLabel = new Map(
    Object.entries(MODEL_LABELS).map(([id, label]) => [label, id]),
  );
  const ids: string[] = [];
  for (const part of where.split(";").map((p) => p.trim())) {
    const rows = part.match(/^rows? for (.*)$/);
    if (!rows) continue;
    const names = rows[1].split(/, | and /);
    for (const name of names) {
      const id = idByLabel.get(name);
      if (!id) throw new Error(`no board model is labelled ${name}`);
      ids.push(id);
    }
  }
  return ids;
}

/** RFC 4180 rows (quoted fields may hold commas, quotes and newlines). */
function parseCsv(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') {
        field += '"';
        i++;
      } else if (c === '"') {
        quoted = false;
      } else {
        field += c;
      }
    } else if (c === '"') {
      quoted = true;
    } else if (c === ",") {
      row.push(field);
      field = "";
    } else if (c === "\n") {
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else if (c !== "\r") {
      field += c;
    }
  }
  if (field || row.length > 0) {
    row.push(field);
    rows.push(row);
  }
  return rows;
}

// Release dashboard-data-20261111 (PR #260, e61eea4c) produced the errata page.
// Loading its frozen annotation CSVs from git preserves exhaustive checks of all
// 481 row spans, 22 case-note spans, and 2 reference hypotheses after later
// releases re-judge subsets of those cells.
const RELEASE_20261111_COMMIT = "e61eea4ca98eee51473e86990f5788410d3e028c";
const REPO_ROOT = new URL("../..", import.meta.url);

function gitShow20261111(relPath: string): string {
  return execFileSync("git", ["show", `${RELEASE_20261111_COMMIT}:${relPath}`], {
    cwd: REPO_ROOT,
    encoding: "utf8",
    maxBuffer: 64 * 1024 * 1024,
  });
}

function loadRelease20261111Texts() {
  const annDir =
    "annotations/us_full_run_20260612_policyengine_4_16_1_populace";
  const rowAnnotations = new Map<string, Map<string, string>>();
  const [rHeader, ...rRows] = parseCsv(
    gitShow20261111(`${annDir}/us_audit_row_annotations.csv`),
  );
  const rAt = (name: string) => rHeader.indexOf(name);
  for (const r of rRows) {
    if (r.length < rHeader.length) continue;
    const key = `${r[rAt("scenario_id")]}|${r[rAt("variable")]}`;
    let byModel = rowAnnotations.get(key);
    if (!byModel) {
      byModel = new Map();
      rowAnnotations.set(key, byModel);
    }
    byModel.set(r[rAt("model")], r[rAt("annotation")]);
  }

  const caseNotes = new Map<string, string>();
  const hypotheses = new Map<string, string>();
  const [cHeader, ...cRows] = parseCsv(
    gitShow20261111(`${annDir}/us_case_notes.csv`),
  );
  const cAt = (name: string) => cHeader.indexOf(name);
  for (const r of cRows) {
    if (r.length < cHeader.length) continue;
    const key = `${r[cAt("scenario_id")]}|${r[cAt("variable")]}`;
    caseNotes.set(key, r[cAt("case_annotation")]);
    hypotheses.set(key, r[cAt("reference_bug_hypothesis")]);
  }
  return { rowAnnotations, caseNotes, hypotheses };
}

// The text sidecar prepare-data writes for the live board: the case notes
// and row sentences the scenario explorer shows.
const explanations = JSON.parse(
  readFileSync(
    new URL("../public/data/explanations-us.json", import.meta.url),
    "utf8",
  ),
) as ExplanationsFile;

function cellTexts(entry: { scenarioId: string; variable: string }) {
  const models =
    explanations.scenarios[entry.scenarioId]?.[entry.variable]?.models ?? {};
  return models;
}

function escapeHtml(text: string): string {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#x27;");
}

/** Markup with React's text-node separators removed. */
function flat(html: string): string {
  return html.replaceAll("<!-- -->", "");
}

function countCorrections(html: string): number {
  return html.split('data-testid="judge-text-correction"').length - 1;
}

describe("judge-text errata data", () => {
  test("the JSON holds the errata page's entries, in the page's order", () => {
    const pageEntries = parsePage(page);
    expect(pageEntries).toHaveLength(105);
    expect(entries).toHaveLength(105);
    expect(new Set(entries.map((entry) => entry.cell)).size).toBe(31);
    expect(new Set(pageEntries.map((entry) => entry.heading)).size).toBe(31);
    entries.forEach((entry, index) => {
      const onPage = pageEntries[index];
      expect(entry.cell).toBe(`us__${entry.scenarioId}__${entry.variable}`);
      expect(onPage).toEqual({
        heading: `${entry.scenarioId} ${entry.variable}`,
        where: entry.where,
        text: entry.text,
        correction: entry.correction,
        source: entry.source,
        scoring: entry.scoring,
      });
      expect(page).toContain(`  - **Text:** ${entry.text}\n`);
    });
  });

  test("is for release dashboard-data-20261111, whose check produced the errata page", () => {
    expect(page.split("\n")[0]).toBe(
      `# Errata for the judge's texts in release ${JUDGE_TEXT_ERRATA.release}`,
    );
    expect(JUDGE_TEXT_ERRATA.release).toBe("dashboard-data-20261111");
    expect(artifact.tag).toBe("dashboard-data-20261206");
    const registry = parseDataVersionRegistry(registryJson);
    const live = registry.versions.find((v) => v.id === registry.default);
    expect(live && isLivePointerRef(live.artifact)).toBe(true);
  });

  test("each entry's models are the rows its where names", () => {
    for (const entry of entries) {
      expect(entry.unresolvedRows).toEqual([]);
      expect(entry.models).toEqual(namedModels(entry.where));
      expect(entry.caseNote).toBe(/(^|; )case note($|;)/.test(entry.where));
      expect(entry.referenceHypothesis).toBe(
        entry.where === "case note (reference hypothesis)",
      );
      expect(
        entry.caseNote || entry.referenceHypothesis || entry.models.length > 0,
      ).toBe(true);
      expect(entry.text.startsWith(`"${entry.span}"`)).toBe(true);
      for (const [model, span] of Object.entries(entry.rowSpans)) {
        expect(entry.models).toContain(model);
        expect(entry.text).toContain(`"${span}"`);
      }
    }
  });

  test("every quoted span occurs verbatim in release dashboard-data-20261111's frozen texts (481 + 22 + 2)", () => {
    const { rowAnnotations, caseNotes, hypotheses } =
      loadRelease20261111Texts();
    let checks = 0;
    for (const entry of entries) {
      const key = `${entry.scenarioId}|${entry.variable}`;
      const rows = rowAnnotations.get(key);
      for (const model of entry.models) {
        expect(rows?.get(model) ?? "").toContain(rowSpan(entry, model));
        checks++;
      }
      if (entry.caseNote) {
        expect(caseNotes.get(key) ?? "").toContain(entry.span);
        checks++;
      }
      if (entry.referenceHypothesis) {
        expect(hypotheses.get(key) ?? "").toContain(entry.span);
        checks++;
      }
    }
    expect(checks).toBe(481 + 22 + 2);
  });

  test("the row lookup finds all 481 named rows against release dashboard-data-20261111's frozen texts", () => {
    const { rowAnnotations } = loadRelease20261111Texts();
    const expected = new Set<string>();
    for (const entry of entries) {
      for (const model of entry.models) {
        expected.add(`${entry.cell}|${model}|${entries.indexOf(entry)}`);
      }
    }
    const found = new Set<string>();
    for (const cell of new Set(entries.map((entry) => entry.cell))) {
      const sample = entries.find((entry) => entry.cell === cell)!;
      const cellEntries = judgeTextErrataForCell(
        sample.scenarioId,
        sample.variable,
        "1.1",
        "1.1",
      );
      const rows = rowAnnotations.get(`${sample.scenarioId}|${sample.variable}`);
      for (const [model, text] of rows ?? []) {
        for (const entry of rowErrata(cellEntries, model, text)) {
          found.add(`${cell}|${model}|${entries.indexOf(entry)}`);
        }
      }
    }
    expect(found.size).toBe(481);
    expect([...found].sort()).toEqual([...expected].sort());
  });

  test("every quoted span on carried cells occurs verbatim in the live board text", () => {
    const rejudged = new Set<string>();
    for (const rel of [
      "../../docs/adds1125/judge_provenance.json",
      "../../docs/ergo/judge_provenance.json",
    ]) {
      const prov = JSON.parse(
        readFileSync(new URL(rel, import.meta.url), "utf8"),
      ) as { verdicts: { case_id: string }[] };
      for (const v of prov.verdicts) {
        rejudged.add(v.case_id);
      }
    }
    const carriedEntries = entries.filter((entry) => !rejudged.has(entry.cell));
    expect(carriedEntries.length).toBeGreaterThan(0);

    let checks = 0;
    for (const entry of carriedEntries) {
      const texts = cellTexts(entry);
      for (const model of entry.models) {
        expect(texts[model]?.annotation ?? "").toContain(rowSpan(entry, model));
        checks++;
      }
      if (entry.caseNote) {
        const notes = new Set(
          Object.values(texts)
            .map((t) => t.caseAnnotation)
            .filter((note): note is string => !!note),
        );
        expect(notes.size).toBe(1);
        expect([...notes][0]).toContain(entry.span);
        checks++;
      }
    }
    expect(checks).toBeGreaterThan(0);
  });

  test("the row lookup finds exactly the named rows whose live text still contains the quoted span", () => {
    const expected = new Set<string>();
    for (const entry of entries) {
      const texts = cellTexts(entry);
      for (const model of entry.models) {
        if ((texts[model]?.annotation ?? "").includes(rowSpan(entry, model))) {
          expected.add(`${entry.cell}|${model}|${entries.indexOf(entry)}`);
        }
      }
    }
    const found = new Set<string>();
    for (const cell of new Set(entries.map((entry) => entry.cell))) {
      const sample = entries.find((entry) => entry.cell === cell)!;
      const cellEntries = judgeTextErrataForCell(
        sample.scenarioId,
        sample.variable,
        "1.1",
        "1.1",
      );
      for (const [model, texts] of Object.entries(cellTexts(sample))) {
        for (const entry of rowErrata(cellEntries, model, texts.annotation)) {
          found.add(`${cell}|${model}|${entries.indexOf(entry)}`);
        }
      }
    }
    expect(found.size).toBeGreaterThan(0);
    expect([...found].sort()).toEqual([...expected].sort());
  });

  test("names the judge models the frozen manifest records", () => {
    const manifest = JSON.parse(
      readFileSync(
        new URL("../../paper/snapshot/20260501/manifest.json", import.meta.url),
        "utf8",
      ),
    ) as {
      audit_annotation_artifacts: {
        judge_provenance: { by_judge: Record<string, unknown> };
      };
    };
    const judges = Object.keys(
      manifest.audit_annotation_artifacts.judge_provenance.by_judge,
    ).map((id) => id.replace(/-(\d)-(\d)$/, "-$1.$2"));
    expect([...AUDIT_JUDGE_MODELS].sort()).toEqual(judges.sort());
    expect(auditJudgeNames()).toBe("GPT-5.6 Sol, Claude Opus 5 or Claude Opus 5.5");
  });
});

function entryFor(cell: string, where: string): JudgeTextErratum {
  const entry = entries.find((e) => e.cell === cell && e.where === where);
  if (!entry) throw new Error(`no erratum for ${cell} at ${where}`);
  return entry;
}

function row(
  scenarioId: string,
  variable: string,
  model: string,
): ScenarioPrediction {
  const texts = explanations.scenarios[scenarioId][variable].models![model];
  return {
    prediction: 1000,
    error: 500,
    groundTruth: 500,
    exact: 0,
    failureSource: "llm_error",
    annotation: texts.annotation,
    caseAnnotation: texts.caseAnnotation,
  };
}

function renderRow(
  scenarioId: string,
  variable: string,
  model: string,
  {
    versionId = "1.1",
    pred = row(scenarioId, variable, model),
  }: { versionId?: string; pred?: ScenarioPrediction } = {},
): string {
  return flat(renderToStaticMarkup(
    createElement(DetailContent, {
      selectedCell: { variable, model },
      errata: judgeTextErrataForCell(scenarioId, variable, versionId, "1.1"),
      predictions: { [variable]: { [model]: pred } },
      country: "us",
      currencySymbol: "$",
      explanationsStatus: "ready",
      versionId,
      liveVersionId: "1.1",
      onClose: () => {},
    }),
  ));
}

describe("corrections beside the judge's texts", () => {
  const federal = "federal_income_tax_before_refundable_credits";

  test("a row erratum shows under that model's sentence, which stays as published", () => {
    const entry = entryFor("us__scenario_043__snap", "row for Claude Fable 5.2");
    const pred = row("scenario_043", "snap", "claude-fable-5.2");
    const html = renderRow("scenario_043", "snap", "claude-fable-5.2");

    expect(countCorrections(html)).toBe(1);
    expect(html).toContain("Correction from PolicyBench");
    expect(html).toContain(escapeHtml(entry.correction));
    expect(html).toContain(`On “${escapeHtml(entry.span)}”:`);
    expect(html).toContain(`href="${JUDGE_TEXT_ERRATA_URL}"`);
    expect(html).toContain(">Errata<");
    // The judge's sentence is shown whole, ahead of the correction.
    const sentence = html.indexOf(escapeHtml(pred.annotation!));
    expect(sentence).toBeGreaterThan(-1);
    expect(sentence).toBeLessThan(html.indexOf("Correction from PolicyBench"));
  });

  test("a row the cell's errata do not name gets no correction", () => {
    const html = renderRow("scenario_000", federal, "claude-fable-5");
    expect(row("scenario_000", federal, "claude-fable-5").annotation).toBeTruthy();
    expect(countCorrections(html)).toBe(0);
    expect(html).not.toContain("Correction from PolicyBench");
  });

  test("a row with several errata shows each, with the span it corrects", () => {
    const cell = "us__scenario_032__state_refundable_credits";
    const named = entries.filter(
      (e) => e.cell === cell && e.models.includes("claude-fable-5.2"),
    );
    expect(named.length).toBeGreaterThan(1);
    const pred = {
      ...row("scenario_032", "state_refundable_credits", "claude-fable-5.2"),
      annotation: named.map((entry) => rowSpan(entry, "claude-fable-5.2")).join(" "),
    };
    const html = renderRow(
      "scenario_032",
      "state_refundable_credits",
      "claude-fable-5.2",
      { pred },
    );
    expect(countCorrections(html)).toBe(named.length);
    for (const entry of named) {
      expect(html).toContain(escapeHtml(entry.correction));
    }
  });

  test("a case-note erratum renders under the case note it corrects", () => {
    const cell = "us__scenario_043__snap";
    const cellEntries = judgeTextErrataForCell(
      "scenario_043",
      "snap",
      "1.1",
      "1.1",
    );
    const note = row("scenario_043", "snap", "claude-fable-5.2").caseAnnotation;
    const onNote = caseNoteErrata(cellEntries, note);
    expect(onNote).toEqual(
      entries.filter((e) => e.cell === cell && e.caseNote),
    );
    expect(onNote).toHaveLength(1);
    const html = flat(
      renderToStaticMarkup(
        createElement(JudgeTextCorrections, { errata: onNote }),
      ),
    );
    expect(countCorrections(html)).toBe(1);
    for (const entry of onNote) {
      expect(html).toContain(`On “${escapeHtml(entry.span)}”:`);
      expect(html).toContain(escapeHtml(entry.correction));
    }
    // A note without the quoted text, and a row sentence, take none.
    expect(caseNoteErrata(cellEntries, "Some other note.")).toEqual([]);
    expect(
      caseNoteErrata(
        cellEntries.filter((e) => !e.caseNote),
        note,
      ),
    ).toEqual([]);
  });

  test("the prediction dialog shows no case-note correction, because it shows no case note", () => {
    // scenario_022's case note has an erratum; Claude Opus 5's row has none.
    const cell = `us__scenario_022__${federal}`;
    expect(entries.some((e) => e.cell === cell && e.caseNote)).toBe(true);
    expect(
      entries.some((e) => e.cell === cell && e.models.includes("claude-opus-5")),
    ).toBe(false);
    const html = renderRow("scenario_022", federal, "claude-opus-5");
    expect(countCorrections(html)).toBe(0);
  });

  test("no correction attaches to a row sentence that lacks the quoted text", () => {
    const pred = {
      ...row("scenario_000", federal, "gemini-3.5-flash"),
      annotation: "A different sentence.",
    };
    expect(
      countCorrections(
        renderRow("scenario_000", federal, "gemini-3.5-flash", { pred }),
      ),
    ).toBe(0);
  });

  test("an archived board gets no corrections and no judge line", () => {
    expect(
      judgeTextErrataForCell("scenario_000", federal, "1.0", "1.1"),
    ).toEqual([]);
    const html = renderRow("scenario_000", federal, "gemini-3.5-flash", {
      versionId: "1.0",
    });
    expect(countCorrections(html)).toBe(0);
    expect(html).not.toContain('data-testid="judge-note-disclosure"');
  });

  const judgeLine =
    "This note began as text that a judge model (GPT-5.6 Sol, Claude Opus 5 or Claude Opus 5.5) wrote after scoring; PolicyBench has since reworded some of these notes and has checked only some of them, and the ";
  const errataClause = `<a href="${JUDGE_TEXT_ERRATA_URL}" class="underline underline-offset-2 hover:text-text">errata</a> list the statements release ${JUDGE_TEXT_ERRATA.release}’s check found wrong.`;

  test("a judge's note carries the line on who wrote it, who reworded it and what the errata cover", () => {
    const html = renderRow("scenario_000", federal, "claude-fable-5");
    expect(html).toContain('data-testid="judge-note-disclosure"');
    expect(html).toContain(judgeLine);
    expect(html).toContain(errataClause);
    // "this release's check": the errata page lists what this release's
    // readers and checkers found, not every correction PolicyBench has made.
    expect(page).toContain(
      "This page lists the statements in the 122 re-judged cells that readers found wrong and checkers upheld.",
    );
  });

  test("the line says PolicyBench reworded notes while its amended wording shows on the live board", () => {
    // PolicyBench's committed wording amendments replace text inside row notes
    // (each replaces its old text with its new text). Where a new text shows
    // and its old text does not, the shown note is not the judge's words alone;
    // on some rows the whole note is the amendment's text.
    const amendmentsUrl = new URL(
      "../../annotations/us_full_run_20260612_policyengine_4_16_1_populace/us_wording-amendments.json",
      import.meta.url,
    );
    expect(existsSync(amendmentsUrl)).toBe(true);
    const { amendments } = JSON.parse(readFileSync(amendmentsUrl, "utf8")) as {
      amendments: {
        case_id: string;
        field: string;
        model?: string;
        old: string;
        new: string;
      }[];
    };
    const shown = amendments.flatMap((amendment) => {
      const cell = amendment.case_id.match(/^us__(scenario_\d+)__(.+)$/);
      if (amendment.field !== "annotation" || !amendment.model || !cell) {
        return [];
      }
      const note =
        explanations.scenarios[cell[1]]?.[cell[2]]?.models?.[amendment.model]
          ?.annotation ?? "";
      return note.includes(amendment.new) && !note.includes(amendment.old)
        ? [{ scenarioId: cell[1], variable: cell[2], model: amendment.model, note, amendment }]
        : [];
    });
    expect(shown.length).toBeGreaterThan(0);
    const whole = shown.find(
      ({ note, amendment }) => note.trim() === amendment.new.trim(),
    );
    expect(whole).toBeDefined();
    const html = renderRow(whole!.scenarioId, whole!.variable, whole!.model);
    expect(html).toContain('data-testid="judge-note-disclosure"');
    expect(html).toContain(judgeLine);
    expect(html).toContain("PolicyBench has since reworded some of these notes");
  });

  test("the fixed note for unparseable answers carries no judge line", () => {
    const pred = {
      ...row("scenario_000", federal, "claude-fable-5"),
      annotation: PARSE_FAILURE_NOTE,
    };
    const html = renderRow("scenario_000", federal, "claude-fable-5", { pred });
    expect(html).toContain(PARSE_FAILURE_NOTE);
    expect(html).not.toContain('data-testid="judge-note-disclosure"');
  });
});
