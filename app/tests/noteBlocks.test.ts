import { describe, expect, test } from "bun:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { NoteArticle } from "../src/components/NotesContent";
import { notes, type PolicyBenchNote } from "../src/notes";
import fixture from "./fixtures/note-blocks.json";

const note = fixture as PolicyBenchNote;

function render(article: PolicyBenchNote, titleLevel: "h1" | "h2" = "h1") {
  return renderToStaticMarkup(
    createElement(NoteArticle, { note: article, titleLevel }),
  );
}

describe("note blocks", () => {
  test("headings sit one level below the article title", () => {
    expect(render(note, "h1")).toMatch(/<h2[^>]*>Results for two models<\/h2>/);
    expect(render(note, "h2")).toMatch(/<h3[^>]*>Results for two models<\/h3>/);
  });

  test("blocks follow the opening prose in order with a space after the bold lead", () => {
    const html = render(note);
    expect(html).toContain(
      "<strong>Model A wins.</strong> It solved 37.0% of the puzzles.</p>",
    );
    expect(html).toMatch(
      /imaginary puzzles\.<\/p><h2[^>]*>Results for two models<\/h2><p[^>]*><strong>/,
    );
    expect(html).toMatch(/<p[^>]*>The contest lasted seven rounds\.<\/p>/);
    expect(html.indexOf("<table")).toBeGreaterThan(html.indexOf("</strong>"));
    expect(html.indexOf("<table")).toBeLessThan(html.indexOf("The contest lasted"));
  });

  test("the keyboard-scrollable region is named by the resolved caption", () => {
    const html = render(note);
    const wrapper = html.match(/<div [^>]*><table\b/)?.[0] ?? "";
    expect(wrapper).toContain("overflow-x-auto");
    expect(wrapper).toContain('tabindex="0"');
    expect(wrapper).toContain('role="region"');
    expect(wrapper).toContain('aria-label="Puzzle scores over seven rounds"');
    expect(html).toMatch(/<caption[^>]*>Puzzle scores over seven rounds<\/caption>/);
  });

  test("the table labels columns and rows and emphasizes only the strong row", () => {
    const html = render(note);
    const rows = html.match(/<tr\b.*?<\/tr>/g) ?? [];
    expect(rows).toHaveLength(3);
    const [header, winner, runnerUp] = rows;
    for (const column of ["Model", "Share solved out of 3,423", "Badges"]) {
      expect(header).toMatch(new RegExp(`<th[^>]*scope="col"[^>]*>${column}</th>`));
    }
    expect(winner).toMatch(/<tr[^>]*font-semibold/);
    expect(winner).toMatch(/<th[^>]*scope="row"[^>]*>Model A<\/th>/);
    expect(winner).toMatch(/<th[^>]*text-left/);
    expect(winner).toMatch(/<td[^>]*text-right/);
    expect(winner).toMatch(/<td[^>]*tabular-nums/);
    expect(winner).toMatch(/<td[^>]*>37\.0%<\/td><td[^>]*>three<\/td>/);
    expect(runnerUp).not.toContain("font-semibold");
    expect(runnerUp).toMatch(/<th[^>]*scope="row"[^>]*>Model B<\/th>/);
    expect(runnerUp).toContain(">26.3%</td>");
    expect(html).toMatch(
      /<\/table><\/div><p[^>]*text-text-muted[^>]*>Each model saw the same 3,423 puzzles\.<\/p>/,
    );
  });

  test("an unknown block fact names the missing key", () => {
    expect(() =>
      render({
        ...note,
        blocks: [{ kind: "paragraph", lead: "{missing}", text: "Example." }],
      }),
    ).toThrow("Unknown note fact: missing");
  });

  test("a ragged row identifies the note and table", () => {
    const table = note.blocks!.find((block) => block.kind === "table")!;
    expect(() =>
      render({
        ...note,
        blocks: [{ ...table, rows: [{ cells: ["Model A"] }] }],
      }),
    ).toThrow(/fictional-puzzle-contest.*Puzzle scores over seven rounds/);
  });

  test("omitted and empty blocks render identically", () => {
    const plain = { ...note };
    delete plain.blocks;
    expect(render(plain)).toBe(render({ ...plain, blocks: [] }));
  });

  test("all existing articles resolve every placeholder at both title levels", () => {
    for (const article of notes) {
      for (const level of ["h1", "h2"] as const) {
        expect(render(article, level)).not.toMatch(/\{[A-Za-z][A-Za-z0-9]*(?::words)?\}/);
      }
    }
  });
});
