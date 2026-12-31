import { describe, expect, test } from "bun:test";
import { readdirSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import {
  NoteArticle,
  NotesPageContent,
  interpolateNoteText,
} from "../src/components/NotesContent";
import { MODEL_RELEASE_DATES } from "../src/modelMeta";
import { notes, type NoteBlock, type PolicyBenchNote } from "../src/notes";
import artifact from "../src/data.artifact.json";
import paperSnapshot from "../src/paperSnapshot.json";
import fixture from "./fixtures/note-blocks.json";

function blockText(block: NoteBlock): string[] {
  switch (block.kind) {
    case "heading":
      return [block.text];
    case "paragraph":
      return [block.lead ? `${block.lead} ${block.text}` : block.text];
    case "table":
      return [
        block.caption,
        ...block.columns,
        ...block.rows.flatMap((row) => row.cells),
        ...(block.footnote ? [block.footnote] : []),
      ];
  }
}

describe("notes", () => {
  // Study notes (which carry a metaLabel) sit outside the board's release
  // sequence; the positional checks below cover the board notes.
  const boardNotes = notes.filter((note) => !note.metaLabel);

  test("a study note with metaLabel shows its label instead of a board release", () => {
    const studyNote: PolicyBenchNote = {
      ...(fixture as PolicyBenchNote),
      metaLabel: "study of 120 households, separate from the leaderboard",
    };
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note: studyNote, titleLevel: "h1" }),
    );
    expect(markup).toContain(studyNote.metaLabel as string);
    expect(markup).not.toContain("Data release linked to this note");
    expect(markup).not.toContain(studyNote.release);
    expect(markup).not.toContain("board snapshot");
  });

  // The score definition and the weighting close each release note's opening.
  const closing =
    "PolicyBench counts a dollar amount as right when it falls within $1 of the reference PolicyEngine computes, and an eligibility answer as right when it matches. It weights each answer by household impact.";

  test("the index is newest first", () => {
    expect(notes.map((note) => note.date)).toEqual(
      [...notes].map((note) => note.date).sort().reverse(),
    );
  });

  test("slugs are unique and match JSON filenames", () => {
    const slugs = notes.map((note) => note.slug);
    expect(new Set(slugs).size).toBe(slugs.length);
    const filenames = readdirSync(new URL("../src/notes", import.meta.url))
      .filter((name) => name.endsWith(".json"))
      .map((name) => name.replace(/\.json$/, ""))
      .sort();
    expect([...slugs].sort()).toEqual(filenames);
  });

  test("no note holds a placeholder left for the release's lead", () => {
    for (const note of notes) {
      const raw = JSON.stringify(note);
      expect(raw).not.toContain("[LEAD");
      expect(raw).not.toContain("LEAD:");
    }
  });

  test("every paragraph and block placeholder resolves", () => {
    for (const note of [...notes, fixture as PolicyBenchNote]) {
      const blocks = (note.blocks ?? []).flatMap(blockText);
      for (const text of [...note.paragraphs, ...blocks]) {
        expect(interpolateNoteText(note, text), note.slug).not.toMatch(
          /\{[A-Za-z][A-Za-z0-9]*(?::words)?\}/,
        );
      }
    }
  });

  test("the notes index lists every note and links its page", () => {
    const markup = renderToStaticMarkup(createElement(NotesPageContent));
    // Read each card on its own: two notes can share a release.
    const cards = markup.split("<article").slice(1);
    expect(cards.length).toBe(notes.length);
    for (const note of notes) {
      const card = cards.find((c) => c.includes(`href="/notes/${note.slug}"`));
      expect(card, note.slug).toBeDefined();
      if (note.metaLabel) {
        expect(card).toContain(note.metaLabel);
        expect(card).not.toContain(note.release);
      } else {
        expect(card).toContain(`release ${note.release}`);
      }
    }
    // Each card's excerpt is the note's first paragraph, as plain text.
    expect(markup).toContain(
      "Most models answer $0 for households that qualify for SNAP under their states&#x27; higher income limits",
    );
    expect(markup).not.toMatch(/\{[A-Za-z][A-Za-z0-9]*(?::words)?\}/);
  });

  test("the notes render every title without unresolved placeholders", () => {
    const markup = notes
      .map((note) =>
        renderToStaticMarkup(
          createElement(NoteArticle, { note, titleLevel: "h1" }),
        ),
      )
      .join("");
    expect(markup).toContain("GPT-6 Astra debuts second: the two rules it invented");
    expect(markup).toContain("release dashboard-data-20260905c");
    // Whole-number board rates keep one decimal.
    expect(markup).toContain("It gets 88.0% of answers right");
    expect(markup).not.toContain("gets 88% of answers");
    expect(markup).toContain("release dashboard-data-20260901c");
    expect(markup).toContain("Six SNAP households the top three models deny");
    expect(markup).toContain(
      "Most models answer $0 for households that qualify for SNAP under their states&#x27; higher income limits",
    );
    expect(markup).toContain("release dashboard-data-20260922");
    // The BBCE note keeps release dashboard-data-20260930, and the October 6
    // release note its own release.
    expect(markup).toContain("release dashboard-data-20260930");
    expect(markup).toContain(
      "PolicyBench stops scoring eight tax outputs whose references turn on facts the prompts never state",
    );
    expect(markup).toContain("release dashboard-data-20261006");
    // Cents stay as written; whole-dollar facts get thousands separators.
    expect(markup).toContain("GPT-6 Sol answers $1,208.40");
    expect(markup).toContain(
      "six households, four of them among the five here, at $287.68 each",
    );
    expect(markup).toContain("$12,000 of financial assistance");
    expect(markup).toContain("hold $48,000 and $58,700 in savings");
    // Whole-number shares are not board rates, so they keep no decimal.
    expect(markup).toContain("77% come in above $0, against 17%");
    // The September 22 notes close with the later release's figures; board
    // rates keep one decimal there too.
    expect(markup).toContain(
      "A later release, dashboard-data-20260922c, corrects the reference for one output",
    );
    expect(markup).toContain("Claude Opus 5.5 scores 93.0%");
    expect(markup).toContain("Claude Fable 5.1 added");
    expect(markup).not.toMatch(/\{[A-Za-z][A-Za-z0-9]*(?::words)?\}/);
  });

  test("a note names the engine behind its answer key only when it has one", () => {
    const render = (note: PolicyBenchNote) =>
      renderToStaticMarkup(createElement(NoteArticle, { note, titleLevel: "h1" }));
    const note = fixture as PolicyBenchNote;
    expect(render(note)).not.toContain("answer key on");
    expect(render({ ...note, answerKeyEngine: "policyengine-us 9.8.7" })).toContain(
      "answer key on policyengine-us 9.8.7",
    );
  });

  test("the newest note is the frozen release's, ahead of the earlier ones", () => {
    // The live pointer names the frozen release (src/data.artifact.json).
    expect(boardNotes[0].release).toBe(artifact.tag);
    expect(boardNotes[0].boardSnapshot).toBe(paperSnapshot.snapshotDate);
    expect(boardNotes[0].slug.startsWith(boardNotes[0].date)).toBe(true);
    // The December 20 release note keeps release 20261220 and its board snapshot.
    const earlier = boardNotes.slice(
      boardNotes.findIndex((n) => n.slug === "2026-12-20-gemini-helium-joins-the-board"),
    );
    expect(earlier[0].release).toBe("dashboard-data-20261220");
    expect(earlier[0].boardSnapshot).toBe("2026-12-20");
    expect(earlier[0].slug.startsWith(earlier[0].date)).toBe(true);
    // The December 19 release note keeps release 20261219 and its board
    // snapshot.
    expect(earlier[1].slug).toBe("2026-12-19-gpt-6-3-astra-and-corrected-key");
    expect(earlier[1].release).toBe("dashboard-data-20261219");
    expect(earlier[1].boardSnapshot).toBe("2026-12-19");
    expect(earlier[1].slug.startsWith(earlier[1].date)).toBe(true);
    // The December 6 release note keeps release 20261206 and its board
    // snapshot.
    expect(earlier[2].slug).toBe("2026-12-06-amazon-ergo-joins-the-board");
    expect(earlier[2].release).toBe("dashboard-data-20261206");
    expect(earlier[2].boardSnapshot).toBe("2026-12-06");
    expect(earlier[2].slug.startsWith(earlier[2].date)).toBe(true);
    // The December 4 release note keeps release 20261203 and its board
    // snapshot.
    expect(earlier[3].slug).toBe("2026-12-04-five-models-join-the-board");
    expect(earlier[3].release).toBe("dashboard-data-20261203");
    expect(earlier[3].boardSnapshot).toBe("2026-12-03");
    expect(earlier[3].slug.startsWith(earlier[3].date)).toBe(true);
    // The November 13 release note keeps release 20261111 and its board
    // snapshot.
    expect(earlier[4].slug).toBe("2026-11-13-claude-fable-5-2-joins-the-board");
    expect(earlier[4].release).toBe("dashboard-data-20261111");
    expect(earlier[4].boardSnapshot).toBe("2026-11-11");
    expect(earlier[4].slug.startsWith(earlier[4].date)).toBe(true);
    // The October 31 release note keeps release 20261027 and its board
    // snapshot.
    expect(earlier[5].slug).toBe("2026-10-31-gpt-6-1-terra-joins-the-board");
    expect(earlier[5].release).toBe("dashboard-data-20261027");
    expect(earlier[5].boardSnapshot).toBe("2026-10-27");
    expect(earlier[5].slug.startsWith(earlier[5].date)).toBe(true);
    // The October 20 tool-pilot note, the October 19 America.gov note and the
    // October 14 release note keep release 20261014 and its board snapshot.
    expect(earlier[6].slug).toBe(
      "2026-10-20-given-a-policyengine-tool-three-models-score-above-99",
    );
    expect(earlier[7].slug).toBe("2026-10-19-america-gov-scores-level-with-gpt-5-5");
    expect(earlier[8].slug).toBe("2026-10-14-gemini-4-argon-joins-the-board");
    for (const note of earlier.slice(6, 9)) {
      expect(note.release).toBe("dashboard-data-20261014");
      expect(note.boardSnapshot).toBe("2026-10-14");
      expect(note.slug.startsWith(note.date)).toBe(true);
    }
    // The October 13 and October 10 notes keep their own releases and board
    // snapshots.
    expect(earlier[9].slug).toBe("2026-10-13-muse-wonder-joins-the-board");
    expect(earlier[9].release).toBe("dashboard-data-20261013");
    expect(earlier[9].boardSnapshot).toBe("2026-10-13");
    expect(earlier[10].slug).toBe("2026-10-10-claude-haiku-5-5-joins-the-board");
    expect(earlier[10].release).toBe("dashboard-data-20261010");
    expect(earlier[10].boardSnapshot).toBe("2026-10-10");
    expect(earlier[11].slug).toBe(
      "2026-10-06-policybench-stops-scoring-eight-tax-outputs",
    );
  });

  test("the newest note renders with no open mark or placeholder", () => {
    const [note] = boardNotes;
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note, titleLevel: "h1" }),
    );
    expect(markup).toContain(note.date);
    expect(markup).not.toMatch(/\{[A-Za-z][A-Za-z0-9]*(?::words)?\}/);
    expect(markup).not.toMatch(/\[(?:DAY|SCORE|CHECK)\b/);
  });

  test("the December 20 Gemini Helium release note renders its figures", () => {
    const note = notes.find(
      (n) => n.slug === "2026-12-20-gemini-helium-joins-the-board",
    )!;
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note, titleLevel: "h1" }),
    );
    expect(markup).toContain("Gemini Helium scores 98.3% on weighted accuracy and debuts at #1 of 60");
    expect(markup).toContain("Gemini Hydrogen");
    expect(markup).not.toContain("Gemini 4 ");
    expect(markup).toContain("policyengine-us 2.239.12");
    expect(markup).toContain(
      "Rewords one clause in the reasoning of twelve decisions on ambiguous outputs, so it states what the prompt_ambiguity class records. No score or rank changes.",
    );
  });

  test("the December 19 GPT-6.3 Astra and corrected key note renders its figures", () => {
    const note = notes.find(
      (n) => n.slug === "2026-12-19-gpt-6-3-astra-and-corrected-key",
    )!;
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note, titleLevel: "h1" }),
    );
    expect(markup).toContain(
      "PolicyBench added OpenAI&#x27;s GPT-6.3 Astra to its 2026-12-19 snapshot and rescored all 59 models on policyengine-us 2.238.19 with a corrected answer key that excludes 93 more outputs whose references depend on facts omitted from the prompts.",
    );
    expect(markup).toContain(
      "GPT-6.3 Astra gets 97.9% of scored answers right and debuts at #4 of 59, reaching #3 within 1% (98.2%) and #3 on the bounded score (99.0).",
    );
    expect(markup).toContain(
      "PolicyBench moved US scored references from policyengine-us 2.173.0 to 2.238.19",
    );
    expect(markup).toContain(closing);
    expect(markup).not.toMatch(/\{[A-Za-z][A-Za-z0-9]*(?::words)?\}/);
  });

  test("the December 6 Amazon Ergo 1.0 note renders its figures", () => {
    const note = notes.find(
      (n) => n.slug === "2026-12-06-amazon-ergo-joins-the-board",
    )!;
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note, titleLevel: "h1" }),
    );
    expect(markup).toContain(
      "PolicyBench added Amazon&#x27;s Ergo 1.0, PolicyBench&#x27;s first Amazon model, to its 2026-12-06 snapshot, bringing the board to 58 models.",
    );
    expect(markup).toContain(
      "Ergo 1.0 gets 88.3% of answers right and ranks #21 of 58, second among the 11 open-weight models behind Kimi K3 (90.5%, #15) and ahead of Inkling (87.7%, #23).",
    );
    expect(markup).toContain(
      "Within 1% of the reference, Ergo 1.0 reaches 92.4%, jumping to #15 overall and first among open-weight models ahead of Kimi K3 (91.8%); Ergo 1.0&#x27;s 4.12-percentage-point gap between within-1% and exact match exceeds every other model&#x27;s on the board.",
    );
    expect(markup).toContain(
      "PolicyBench moved US scored references from policyengine-us 2.165.7 to 2.173.0",
    );
    expect(markup).not.toMatch(/\{[A-Za-z][A-Za-z0-9]*(?::words)?\}/);
  });

  test("the December 4 five-models note renders its figures", () => {
    const note = notes.find(
      (n) => n.slug === "2026-12-04-five-models-join-the-board",
    )!;
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note, titleLevel: "h1" }),
    );
    expect(markup).toContain(
      "PolicyBench added five models to its 2026-12-03 snapshot, bringing the board to 57 models: Google&#x27;s Gemini 4 Hydrogen, Gemini 4 Neon and Gemini 4 Carbon, and OpenAI&#x27;s GPT-6.2 Sol and GPT-6.2 Astra.",
    );
    expect(markup).toContain(
      "Gemini 4 Hydrogen gets 95.3% of answers right and takes #1 of 57, leading GPT-6 Sol (95.2%, #2) by 0.19 percentage points from a single run on the 100 households.",
    );
    expect(markup).toContain(
      "GPT-6.2 Sol gets 94.5% (#3) and GPT-6.2 Astra 94.1% (#4), against 93.1% (#6) for GPT-6.1 Terra and 90.2% (#16) for GPT-6.1 Sol.",
    );
    expect(markup).toContain(
      "Gemini 4 Neon gets 92.9% (#8) and Gemini 4 Carbon 92.1% (#9), against 88.6% (#19) for Gemini 4 Argon.",
    );
    expect(markup).toContain("Gemini 4 Neon ranks #20.");
    expect(markup).toContain(
      "Gemini 4 Neon&#x27;s misses include 63 outputs it left blank after exhausting its output ceiling, and Gemini 4 Carbon&#x27;s include 32.",
    );
    expect(markup).toContain(closing);
    expect(markup).toContain(
      "PolicyBench moved US scored references from policyengine-us 2.60.0 to 2.165.7",
    );
    expect(markup).toContain(
      "Sixteen excluded outputs differ from the values they held at exclusion by more than $1 on 2.165.7, including two that moved by more than $1 from 2.60.0; PolicyBench rechecked all 16 and kept all 50 exclusions.",
    );
    expect(markup).toContain(
      "PolicyBench checked PyPI on 2026-12-04: policyengine-us 2.165.8, the newest release at that check, gives the same value as 2.165.7 for all 1,984 outputs.",
    );
    expect(markup).toContain(
      "On 2026-12-01 and 2026-12-03, Claude Opus 5.5 judged 174 audit cases",
    );
    expect(markup).toContain(
      "PolicyBench kept prior decisions on all nine references the judge flagged as suspect (seven excluded outputs and two affirmed references).",
    );
    expect(markup).toContain("168 on 2026-12-01 and six on 2026-12-03");
    expect(markup).toContain("six Claude Opus 5.5 judge cases");
    expect(markup).not.toMatch(/\{[A-Za-z][A-Za-z0-9]*(?::words)?\}/);
  });

  test("the Claude Fable 5.2 note renders its figures", () => {
    const note = notes.find(
      (n) => n.slug === "2026-11-13-claude-fable-5-2-joins-the-board",
    )!;
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note, titleLevel: "h1" }),
    );
    expect(markup).toContain(
      "PolicyBench added Claude Fable 5.2 to its 2026-11-11 snapshot, two days after Anthropic released it, bringing the board to 52 models.",
    );
    // Board rates keep one decimal, a whole one too.
    expect(markup).toContain(
      "Claude Fable 5.2 gets 92.0% of answers right and ranks #5 of 52, behind GPT-5.6 Sol (93.1%) and ahead of GPT-6 Astra (91.7%, #6).",
    );
    expect(markup).toContain(
      "GPT-6 Sol still leads at 95.2%, ahead of Claude Opus 5.5 (94.1%) and GPT-6.1 Terra (93.1%).",
    );
    expect(markup).toContain(
      "Claude Fable 5.2 ranks #3, behind only GPT-6 Sol and Claude Opus 5.5.",
    );
    // The opening gives both rows' default efforts before the definition.
    expect(markup).toContain(
      "Claude Fable 5.2 ran at Anthropic&#x27;s default effort, high, and Claude Opus 5.5 defaults to medium. PolicyBench counts a dollar amount as right",
    );
    expect(markup).toContain(closing);
    expect(markup).toContain(
      "Claude Fable 5.2&#x27;s API rejects forced tool calls, as Claude Fable 5.1&#x27;s, Claude Opus 5.5&#x27;s and Claude Sonnet 5.5&#x27;s do, so its row answers as a JSON object. PolicyBench sends none of the four rows a reasoning setting, and each runs at Anthropic&#x27;s default effort; Claude Fable 5.1 and Claude Sonnet 5.5 also default to high.",
    );
    expect(markup).toContain(
      "PolicyBench&#x27;s usage records count reasoning tokens for no Claude row, so the zero they hold for Claude Fable 5.2 means not counted.",
    );
    // Thousands get separators.
    expect(markup).toContain(
      "drew a thinking block that took 1,789 of its 2,881 output tokens.",
    );
    expect(markup).toContain(
      "On six households the answer stopped at the row&#x27;s starting budget of 16,384 output tokens, and PolicyBench asked again with twice the budget, as it does for every row that sets a budget, up to each row&#x27;s ceiling.",
    );
    expect(markup).toContain(
      "One of those second calls took 325 seconds, which the row&#x27;s 600-second timeout allowed; the three other Claude rows that answer as JSON objects also have 600 seconds, against PolicyBench&#x27;s default of 300 for Claude rows that reason at the provider default.",
    );
    // Prices and costs keep their figures; costs keep their cents.
    expect(markup).toContain(
      "At Anthropic&#x27;s price of $8 per million input tokens and $40 per million output tokens, the 100 households cost $31.69, against $6.75 for Claude Opus 5.5 and $3.43 for Claude Sonnet 5.5.",
    );
    expect(markup).toContain(
      "Claude Fable 5.1, the Fable model before it, gets 90.8% (#9) and cost $25.70.",
    );
    // The effort sensitivity: signed intervals at one decimal, as the
    // sensitivity note gives them.
    expect(markup).toContain(
      "PolicyBench also ran Claude Fable 5.2 and Claude Opus 5.5 each at the other&#x27;s default effort, on the same 100 households, under a plan it wrote before the first call and publishes with the runs&#x27; times, and the runs change no board row.",
    );
    expect(markup).toContain(
      "On the share of answers right, Claude Fable 5.2 at medium scores 1.6 points above its board row (95% interval +0.3 to +3.1), and Claude Opus 5.5 at high scores 0.2 points above its board row (95% interval -0.9 to +1.3).",
    );
    expect(markup).toContain(
      "At medium, Claude Fable 5.2 scores 0.5 points below Claude Opus 5.5 (95% interval -1.5 to +0.5), and at high, Claude Fable 5.2 scores 2.3 points below Claude Opus 5.5 (95% interval -3.9 to -0.8).",
    );
    expect(markup).toContain(
      "Each model ran once at each effort, and the intervals resample households, so they do not measure how far a repeated run would move; Claude Opus 5.5&#x27;s board row ran on 2026-09-22, Claude Fable 5.2&#x27;s on 2026-11-09 and both effort runs on 2026-11-12.",
    );
    expect(markup).toContain(
      "with a certificate, the credit and the output are $1,921.",
    );
    // Whole numbers under ten are spelled out.
    expect(markup).toContain(
      "Of the 52 models, 43 answer $0, eight give a positive amount, none of them $1,921, and one gives no answer.",
    );
    expect(markup).toContain(
      "Every model is now scored on 1,934 of its 1,984 requested outputs; PolicyBench excludes the other 50, this one among them.",
    );
    // A bound on a move is not a board rate, so it keeps its two decimals.
    expect(markup).toContain(
      "the exclusion moves each of the 51 earlier models&#x27; shares of answers right by less than 0.01 points: the 42 that answered $0 fall, and the nine that did not rise.",
    );
    expect(markup).toContain(
      "Claude Fable 5.2 also answers $0, so the exclusion removes one of its right answers, and it ranks #5 with or without the output scored.",
    );
    expect(markup).toContain(
      "No earlier model passes another, and each of the 47 earlier models below Claude Fable 5.2 moves down one place.",
    );
    expect(markup).toContain(
      "gives the same value as 2.60.0 for all 1,934 scored outputs; it moves three excluded outputs",
    );
    expect(markup).toContain(
      "The check applied the previous release&#x27;s exclusions, so its file counts 1,935 scored outputs, the Minnesota output among them.",
    );
    expect(markup).toContain(
      "Claude Opus 5.5 judged the misses in the 122 audit cases Claude Fable 5.2 joined, on 2026-11-11, and it flagged seven references as suspect. Of the seven, six already had decisions, which this release keeps: four are outputs PolicyBench excludes, and two are references it affirmed in earlier releases.",
    );
    expect(markup).toContain(
      "the judge put eight models&#x27; answers on each in a class",
    );
    expect(markup).toContain(
      "All three outputs stay scored, and Claude Fable 5.2 misses each of them.",
    );
    // The wording review and the car-loan audit.
    expect(markup).toContain(
      "Readers running Claude Opus 5.5, the judge&#x27;s model, then read the judge&#x27;s new texts on the 122 cases Claude Fable 5.2 answered wrong, and readers running GPT-6.1 Sol read the texts on the 559 other audit cases, where Claude Fable 5.2 answered right.",
    );
    expect(markup).toContain(
      "The first read raised 24 questions about a prompt or a reference, and the second raised 21.",
    );
    expect(markup).toContain(
      "PolicyBench changes no reference and no scored output on those questions in this release, because the first read covered only Claude Fable 5.2&#x27;s misses. The questions stay open for every model, and PolicyBench has set no date for deciding them.",
    );
    // No ruling has scheduled a decision on the open questions.
    for (const promise of [
      "will decide",
      "will rule",
      "later release",
      "later ruling",
    ]) {
      expect(markup).not.toContain(promise);
    }
    expect(markup).toContain(
      "Across both reads and the errata check, the wording review record gives another value for 21 open questions; scoring their cells against that value would raise Claude Fable 5.2&#x27;s share in seven of them, lower it in seven and leave it unchanged in seven.",
    );
    expect(markup).toContain(
      "Together, the 21 values would raise Claude Fable 5.2&#x27;s share; the 20 other than the one on auto loan interest would lower it.",
    );
    expect(markup).toContain(
      "For example, the prompts that list auto loan interest do not say whether the loan qualifies for the federal deduction for qualified passenger vehicle loan interest, and the references treat it as not qualifying.",
    );
    // The prompt's rule keeps its quotation marks.
    expect(markup).toContain(
      "Every prompt says to treat &quot;any unlisted numeric input as 0 and any other unlisted household fact, boolean, or status input as false&quot;, and that rule gives the references&#x27; reading.",
    );
    expect(markup).toContain(
      "With the interest counted as qualifying, policyengine-us 2.60.0 changes 11 scored outputs by more than $1, and across the 52 models, 81 answers on those outputs match the reference and 22 match the changed value.",
    );
    expect(markup).toContain(
      "Claude Fable 5.2&#x27;s answers match the changed value on seven of them, the most of any model, so scoring them against the changed values would raise its share more than any other model&#x27;s. The audit gives the board with those outputs excluded and with them scored against the changed values.",
    );
    // The operating session and the decisions that could move its row.
    expect(markup).toContain(
      "The session that operated this release runs on Claude Fable 5.2, the model the release adds, and it also wrote the effort sensitivity&#x27;s plan and started its runs; a Claude Opus 5.5 agent built the script that runs the release&#x27;s steps.",
    );
    expect(markup).toContain(
      "PolicyBench ruled on the Minnesota output on November 1, eight days before Anthropic released Claude Fable 5.2, and its three decisions on the judge&#x27;s findings each keep a reference that Claude Fable 5.2&#x27;s answer misses.",
    );
    expect(markup).toContain(
      "PolicyBench&#x27;s records show that reviewers running Claude Opus 5.5, an Anthropic model, reviewed the serving card, those decisions and the errata, reviewed the release script and the release itself in four rounds each, and adjudicated the second read&#x27;s questions.",
    );
    expect(markup).toContain(
      "GPT-6.1 Sol, an OpenAI model, also tried to refute each Claude Opus 5.5 adjudication of the first read&#x27;s questions and, on November 12, reviewed a text bundle holding drafts of this note, the review record and the effort sensitivity; it asked for changes, PolicyBench made changes in response, and GPT-6.1 Sol has not read the published versions.",
    );
    expect(markup).toContain(
      "No model from a lab other than Anthropic has checked the three decisions or the adjudications of the second read&#x27;s questions, and no model has checked the second read&#x27;s 86 findings of false or unsupported statements.",
    );
    expect(markup).toContain(
      "The briefs for the second read and for the earlier adjudications said dollar answers had to match the reference to the cent, though PolicyBench counts an amount within $1 as right.",
    );
    expect(markup).toContain("Errata for the judge&#x27;s texts");
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/blob/main/docs/fable52/judge_text_errata.md"',
    );
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/blob/main/docs/fable52/wording_review.md"',
    );
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/blob/main/reference_audit/2026-11-11-car-loan-interest/README.md"',
    );
    expect(markup).toContain("Claude effort sensitivity");
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/blob/main/sensitivity/claude-effort-2026-11.md"',
    );
    expect(markup).toContain('href="/model/claude-fable-5.2"');
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/releases/tag/dashboard-data-20261111"',
    );
    expect(markup).not.toMatch(/\{[A-Za-z][A-Za-z0-9]*(?::words)?\}/);
  });

  test("the GPT-6.1 Terra note renders its figures", () => {
    const note = notes.find(
      (n) => n.slug === "2026-10-31-gpt-6-1-terra-joins-the-board",
    )!;
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note, titleLevel: "h1" }),
    );
    expect(markup).toContain(
      "PolicyBench added OpenAI&#x27;s GPT-6.1 Terra to its 2026-10-27 snapshot, the day after OpenAI released it, bringing the board to 51 models.",
    );
    // Board rates keep one decimal.
    expect(markup).toContain(
      "GPT-6.1 Terra gets 93.1% of answers right and ranks #3 of 51.",
    );
    expect(markup).toContain("GPT-6.1 Terra ranks #5.");
    expect(markup).toContain(
      "GPT-6.1 Sol, which OpenAI released on September 29, gets 90.2% of answers right (#10).",
    );
    expect(markup).toContain(closing);
    // Costs keep their cents.
    expect(markup).toContain(
      "the 100 households cost $1.25, against $2.30 for GPT-6.1 Sol and $2.71 for GPT-6 Sol.",
    );
    expect(markup).toContain("The new version changes four scored references");
    expect(markup).toContain("monthly SNAP minimum, $288 a year");
    expect(markup).toContain(
      "so it still scores every model on 1,935 of its 1,984 requested outputs.",
    );
    expect(markup).toContain(
      "gives the same value as 2.60.0 for all 1,935 scored outputs and moves one excluded output",
    );
    expect(markup).toContain(
      "Against the previous release, 47 of the 50 earlier models fall, by 0.03 to 0.07 points, and three rise by 0.02.",
    );
    expect(markup).toContain("only three give the Californian&#x27;s new SNAP");
    expect(markup).toContain('href="/model/gpt-6.1-terra"');
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/releases/tag/dashboard-data-20261027"',
    );
    expect(markup).not.toMatch(/\{[A-Za-z][A-Za-z0-9]*(?::words)?\}/);
  });

  test("the tool-pilot note renders its figures", () => {
    const note = notes.find(
      (n) =>
        n.slug === "2026-10-20-given-a-policyengine-tool-three-models-score-above-99",
    )!;
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note, titleLevel: "h1" }),
    );
    expect(markup).toContain(
      "GPT-6 Sol, which leads the board at 95.2% of answers right, gets 99.2% with the tool.",
    );
    expect(markup).toContain(
      "Claude Opus 5.5 goes from 94.1% to 99.8%, and Gemini 4 Argon from 88.7% to 99.9%.",
    );
    expect(markup).toContain(
      "PolicyBench weights each answer by household impact in these six scores.",
    );
    expect(markup).toContain(
      "Of the 187 nonzero amounts, GPT-6 Sol gets 67.4% within $1 on its own and 96.8% with the tool",
    );
    // The nonzero-amount rates count each amount once.
    expect(markup).toContain(
      "and Gemini 4 Argon, 46.5% and 99.5%. PolicyBench gives each amount the same weight in these six rates.",
    );
    // Whole numbers under ten are spelled out; costs keep their cents.
    expect(markup).toContain(
      "With the tool, the three models get 12 answers wrong: nine of GPT-6 Sol&#x27;s, two of Claude Opus 5.5&#x27;s and one of Gemini 4 Argon&#x27;s.",
    );
    expect(markup).toContain("GPT-6 Sol costs $5.63 with it and $2.71 without");
    expect(markup).toContain(
      "In five of GPT-6 Sol&#x27;s misses, the model had used all eight calculation turns PolicyBench allows in the pilot.",
    );
    expect(markup).toContain(
      "not as board rows, since on the board it scores models answering alone. The tool also makes the result circular",
    );
    expect(markup).toContain(
      "For 1,065 of the 1,632 input labels in the prompts, excluding state, tax year, ages and wages, a model can recover the household input&#x27;s name by lowercasing the label and replacing its spaces with underscores.",
    );
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/blob/main/notes/data/tool_pilot_20261015.csv"',
    );
    expect(markup).not.toMatch(/\{[A-Za-z][A-Za-z0-9]*(?::words)?\}/);
  });

  test("the America.gov note renders its figures", () => {
    const note = notes.find(
      (n) => n.slug === "2026-10-19-america-gov-scores-level-with-gpt-5-5",
    )!;
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note, titleLevel: "h1" }),
    );
    expect(markup).toContain(
      "America.gov, which says it answers questions with AI and information from government websites, scores 87.9% on PolicyBench.",
    );
    expect(markup).toContain(
      "PolicyBench counts a dollar amount as right when it falls within $1 of the reference PolicyEngine computes, and an eligibility answer as right when it matches. It weights each answer by household impact.",
    );
    expect(markup).toContain(
      "GPT-5.5, which OpenAI released in April, matches that score with AI alone and no web access, while GPT-6 Sol leads at 95.2%, also with AI alone.",
    );
    expect(markup).toContain(
      "America.gov would rank #14 of 51, but PolicyBench keeps its board to AI alone.",
    );
    // Rates keep one decimal, so GPT-6 Sol's state income tax rate reads 72.0%.
    expect(markup).toContain(
      "On income taxes, America.gov falls between GPT-5.5 and GPT-6 Sol: it gets 72.6% of federal amounts within $1, against their 70.2% and 90.5%, and 66.7% of state amounts, against 65.6% and 72.0%.",
    );
    expect(markup).toContain(
      "It trails both on SNAP amounts and Medicaid eligibility. On SNAP it gets 81.7%, against 84.9% and 89.2%,",
    );
    expect(markup).toContain(
      "On Medicaid eligibility, which PolicyBench weights most heavily, it gets 92.5%, against 96.5% and 97.7%. It called both adults in a New York couple eligible, where PolicyEngine and 49 models find neither eligible.",
    );
    expect(interpolateNoteText(note, note.paragraphs[0]).length).toBeLessThan(600);
    // Whole numbers under ten are spelled out; thousands get separators.
    expect(markup).toContain(
      "America.gov refused prompts for five households on the first attempt.",
    );
    expect(markup).toContain(
      "Six prompts run past the 8,000 characters America.gov asks a message to stay within, so PolicyBench split each across two chats asking for half the outputs apiece.",
    );
    expect(markup).toContain(
      "When PolicyBench asked again, America.gov answered two of those prompts in full and repeated its refusal word for word on the other three, which leaves 3.7% of its scored answers blank. Of the 50 models on the board, 46 answer every one.",
    );
    expect(markup).toContain(
      "and it put a Michigan couple&#x27;s SNAP at $6,432 a year, where PolicyEngine and 49 of the 50 models give $0.",
    );
    expect(markup).toContain(
      "The board&#x27;s prompts name PolicyEngine, the open-source tax and benefit model behind the references, in four output definitions.",
    );
    // React writes the note's straight double quotes as &quot;.
    expect(markup).toContain(
      "They ask about Medicaid and CHIP eligibility &quot;under PolicyEngine rules,&quot; and ask &quot;whether PolicyEngine returns&quot; support for free and for reduced-price school meals.",
    );
    expect(markup).toContain(
      "PolicyBench is revising that wording. At least two of America.gov&#x27;s five refusals cited PolicyEngine, and no model on the board declined a household on that ground.",
    );
    expect(markup).toContain("it replied to the prompt for a Virginia single parent of two.");
    expect(markup).toContain(
      "The General Services Administration runs America.gov.",
    );
    expect(markup).toContain(
      "Between October 14 and 18, PolicyBench sent each of its 100 households to America.gov in a new chat, with the board&#x27;s own prompt in the JSON answer format. It scored every reply as it scores the board.",
    );
    expect(markup).toContain(
      "Before publishing a run, PolicyBench asks again whenever a board model leaves answers out. America.gov got the same kind of retry: PolicyBench sent each refused prompt again, word for word, in a fresh chat, up to twice. On first attempts alone, America.gov gets 86.6% (#19).",
    );
    expect(markup).toContain(
      "On the answers each gave, America.gov leads GPT-5.5 on two of those four outputs and trails it by at most 1.3 points on the others.",
    );
    expect(markup).toContain(
      "If PolicyBench left all four out for every model, America.gov would rank #13 of 51.",
    );
    expect(markup).toContain(
      "America.gov&#x27;s terms say the answers it generates with AI &quot;can be incomplete or wrong.&quot;",
    );
    expect(markup).toContain(
      "PolicyBench tested America.gov once and skipped the last retry it gives board models, in which it asks again, one at a time, for each answer still missing.",
    );
    expect(markup).toContain(
      "If PolicyBench ran that retry, it would need at least 73 more chats, and America.gov could rise to 89.9% at most.",
    );
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/blob/main/notes/data/america_gov_20261019.csv"',
    );
    expect(markup).not.toMatch(/\{[A-Za-z][A-Za-z0-9]*(?::words)?\}/);
  });

  test("the Gemini 4 Argon note names the public API release date", () => {
    const note = notes.find(
      (n) => n.slug === "2026-10-14-gemini-4-argon-joins-the-board",
    )!;
    const releaseDate = new Date(MODEL_RELEASE_DATES["gemini-4-argon"]);
    const dateLabel = releaseDate.toLocaleDateString("en-US", {
      month: "long",
      day: "numeric",
      timeZone: "UTC",
    });
    expect(note.paragraphs[1]).toContain(
      `released it on the Gemini API on ${dateLabel}.`,
    );
  });

  test("the Gemini 4 Argon note renders its figures", () => {
    const note = notes.find(
      (n) => n.slug === "2026-10-14-gemini-4-argon-joins-the-board",
    )!;
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note, titleLevel: "h1" }),
    );
    expect(markup).toContain(
      "Google&#x27;s Gemini 4 Argon and Meta&#x27;s Muse Spark 1.3 joined the board on 2026-10-14, the day after Google opened Gemini 4 Argon to the public Gemini API, bringing the board to 50 models.",
    );
    // Board rates keep one decimal.
    expect(markup).toContain(
      "Gemini 4 Argon gets 88.7% of answers right and ranks #12 of 50, the highest of any Gemini model. Gemini 3.8 Flash, the previous best, gets 85.6% (#21).",
    );
    expect(markup).toContain(
      "Muse Spark 1.3 gets 87.2% (#18), behind Meta&#x27;s Muse Wonder (90.1%, #10)",
    );
    expect(markup).toContain("Muse Spark 1.3 ranks #6.");
    // After the bounded rank, the leader's rate names its metric.
    expect(markup).toContain(
      "GPT-6 Sol still leads at 95.2% of answers right, ahead of Claude Opus 5.5 (94.1%) and GPT-5.6 Sol (93.1%).",
    );
    expect(markup).toContain(closing);
    expect(markup).toContain(
      "With the forced tool Gemini 4 Argon returned reasoning tokens on 80 of them, and on 85 in the board&#x27;s own run; with an automatic tool choice, on 82.",
    );
    // A cost keeps its cents.
    expect(markup).toContain("the 100 households cost $2.79.");
    expect(markup).toContain(
      "still scores every model on 1,935 of its 1,984 requested outputs. Each of the 48 earlier models keeps its score.",
    );
    expect(markup).toContain('href="/model/gemini-4-argon"');
    expect(markup).toContain('href="/model/muse-spark-1.3"');
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/releases/tag/dashboard-data-20261014"',
    );
    expect(markup).not.toMatch(/\{[A-Za-z][A-Za-z0-9]*(?::words)?\}/);
  });

  test("the Muse Wonder note renders its figures", () => {
    const note = notes.find(
      (n) => n.slug === "2026-10-13-muse-wonder-joins-the-board",
    )!;
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note, titleLevel: "h1" }),
    );
    expect(markup).toContain(
      "PolicyBench added Muse Wonder, its first Meta model, to the board on 2026-10-13, the day after Meta released it, bringing the board to 48 models.",
    );
    // Board rates keep one decimal.
    expect(markup).toContain("Muse Wonder gets 90.1% of answers right and ranks #10 of 48.");
    expect(markup).toContain(
      "On the bounded score, where PolicyBench gives partial credit for amounts close to the reference, Muse Wonder ranks #3, behind only GPT-6 Sol and Claude Opus 5.5.",
    );
    // After the bounded rank, the leader's rate names its metric.
    expect(markup).toContain(
      "GPT-6 Sol still leads at 95.2% of answers right, ahead of Claude Opus 5.5 (94.1%) and GPT-5.6 Sol (93.1%).",
    );
    expect(markup).toContain(closing);
    expect(markup).toContain("so it leaves Muse Wonder Full off the board");
    expect(markup).toContain(
      "PolicyBench again scores nine of the outputs it excluded in the previous release",
    );
    expect(markup).toContain(
      "PolicyBench keeps that output excluded because the household&#x27;s SNAP amount does not follow from the stated facts",
    );
    expect(markup).toContain("from policyengine-us 2.38.6 to 2.41.0");
    expect(markup).toContain(
      "It now scores every model on 1,935 of its 1,984 requested outputs and excludes the other 49.",
    );
    // Falls are not board rates, so they keep their two decimals; counts
    // under ten are words.
    expect(markup).toContain("falls, by 0.18 to 0.42 points");
    expect(markup).toContain(
      "On at least half of them, at most one of the 48 models comes within $1 of the reference, and on four, none does. Muse Wonder answers one of the nine restored outputs within $1.",
    );
    expect(markup).toContain(
      "Without them, every earlier model would keep its share of answers right from the previous release.",
    );
    expect(markup).toContain('href="/model/muse-wonder"');
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/releases/tag/dashboard-data-20261013"',
    );
    expect(markup).not.toMatch(/\{[A-Za-z][A-Za-z0-9]*(?::words)?\}/);
  });

  test("the rewritten score sentences render", () => {
    const expected: Record<string, string[]> = {
      "2026-09-01-claude-fable-5-1-added": [
        "Anthropic released Claude Fable 5.1 on 2026-09-01, and PolicyBench added it to the board the same day and parsed 1,984 of the model&#x27;s 1,984 answers.",
        "Claude Fable 5.1 gets 86.3% of answers right and ranks #2 of 33.",
        closing,
      ],
      "2026-09-05-gpt-6-astra-debuts-second": [
        "GPT-6 Astra reached the API on 2026-09-04 and joined the board on 2026-09-05.",
        "It gets 88.0% of answers right and ranks #2 of 39, behind GPT-5.6 Sol (89.2%) and ahead of Claude Fable 5.1 (86.9%, #3).",
        "PolicyBench scores every model on 1,973 of its 1,984 requested outputs and excludes the other 11, since their references depend on an engine input the household facts never list.",
        closing,
      ],
      "2026-09-22-gpt-6-sol-debuts-first": [
        "GPT-6 Sol gets 94.2% of answers right, 1.3 points above Claude Opus 5.5 (92.9%, #2), and ranks #1 of 42. GPT-5.6 Sol, the previous leader, ranks #3 at 92.7%.",
        closing,
      ],
      "2026-09-29-claude-sonnet-5-5-debuts-fifth": [
        "Claude Sonnet 5.5 gets 92.1% of answers right and ranks #5 of 45.",
        "GPT-6 Luna, #4, also rounds to 92.1% and sits about level with Claude Sonnet 5.5, less than 0.02 points ahead.",
        closing,
        "Together, the new references and the Medicaid exclusion lift every one of the 42 earlier models, by 0.14 to 0.83 points.",
      ],
      "2026-10-06-policybench-stops-scoring-eight-tax-outputs": [
        "Every model&#x27;s share of answers right rises by 0.67 to 1.35 points.",
        `${closing} GPT-6 Sol still leads at 95.8%`,
      ],
      "2026-10-10-claude-haiku-5-5-joins-the-board": [
        "Claude Haiku 5.5 joined the board on 2026-10-10, bringing the board to 47 models. It gets 79.6% of answers right, 4.8 points above Claude Haiku 4.5 (74.8%, #43), and ranks #37 of 47.",
        closing,
        "Against the previous release, every one of the 46 earlier models falls, by 0.24 to 1.37 points.",
        "Without those outputs, every earlier model&#x27;s share of answers right would have risen, by 0.39 to 0.71 points.",
      ],
      "2026-10-13-muse-wonder-joins-the-board": [
        "Against the previous release, every one of the 47 earlier models falls, by 0.18 to 0.42 points.",
      ],
      "2026-10-20-given-a-policyengine-tool-three-models-score-above-99": [
        "With or without the tool, PolicyBench counts a dollar amount as right when it falls within $1 of the reference PolicyEngine computes, and an eligibility answer as right when it matches.",
      ],
      "2026-10-31-gpt-6-1-terra-joins-the-board": [
        "Only GPT-6 Sol (95.2%) and Claude Opus 5.5 (94.1%) score higher, and GPT-5.6 Sol, which also rounds to 93.1%, trails by less than a tenth of a point.",
      ],
    };
    for (const [slug, sentences] of Object.entries(expected)) {
      const note = notes.find((n) => n.slug === slug)!;
      const markup = renderToStaticMarkup(
        createElement(NoteArticle, { note, titleLevel: "h1" }),
      );
      for (const sentence of sentences) expect(markup).toContain(sentence);
    }
  });

  test("a words placeholder spells out whole numbers under ten", () => {
    // Any note serves as the template; its facts and paragraphs are replaced.
    const note = {
      ...boardNotes[0],
      facts: { small: 4, large: 12, zero: 0, cents: "4.50" },
      paragraphs: [
        "{small:words} and {large:words} and {zero:words} and {cents:words} and {small}.",
      ],
      blocks: undefined,
    };
    expect(interpolateNoteText(note, note.paragraphs[0])).toBe(
      "four and 12 and zero and 4.50 and 4.",
    );
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note, titleLevel: "h1" }),
    );
    expect(markup).toContain("four and 12 and zero and 4.50 and 4.");
  });

  test("the BBCE note links each household by description", () => {
    const note = notes.find(
      (entry) => entry.slug === "2026-10-05-five-snap-households-bbce",
    );
    expect(note).toBeDefined();
    expect(note!.date).toBe("2026-10-05");
    expect(note!.release).toBe("dashboard-data-20260930");
    const description = interpolateNoteText(note!, note!.paragraphs[0]);
    expect(description.length).toBeLessThan(600);
    expect(description).toEndWith(
      "Of the 230 answers PolicyBench requests for these households, 190 come to $0 and seven match the reference.",
    );
    expect(note!.paragraphs[1]).toStartWith(
      "PolicyBench grades answers against references from PolicyEngine",
    );
    expect(note!.paragraphs[1]).toContain(
      "USDA published the ${minimumFromOctober} minimum",
    );
    expect(note!.paragraphs[2]).toStartWith(
      "Each household qualifies only through broad-based categorical eligibility (BBCE).",
    );
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note: note!, titleLevel: "h1" }),
    );
    expect(markup).toContain(">Connecticut couple</a>");
    expect(markup).toContain(">Arizona resident</a>");
    expect(markup).toContain(
      "For each of five households that qualify for SNAP food benefits, most of the 46 models on PolicyBench answer $0.",
    );
    expect(markup).toContain(
      "$288 for 2026 for four households, and $240 for an Arizona resident who qualifies from March",
    );
    expect(markup).toContain(
      "$24 a month through September 2026 and $25 from October",
    );
    expect(markup).toContain("GPT-6 Astra gets three of the five households right");
    expect(markup).toContain(
      "GPT-6.1 Sol gets two right, the Michigan and Wisconsin households",
    );
    expect(markup).toContain(
      "The version of this note published September 23 counted the worker among its households.",
    );
    expect(markup).not.toContain("revised this note");
    expect(markup).not.toContain("updated this note");
    expect(markup).toContain(">policyengine-us #9586 (SNAP child support treatment)</a>");
    expect(markup).not.toContain("scenario_045");
    expect(markup).not.toMatch(/>scenario_\d+<\/a>/);
  });

  test("the BBCE note closes with the later release", () => {
    const note = notes.find(
      (entry) => entry.slug === "2026-10-05-five-snap-households-bbce",
    );
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note: note!, titleLevel: "h1" }),
    );
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/releases/tag/dashboard-data-20260930" title="Data release linked to this note"',
    );
    expect(markup).not.toContain("The numbers in this note come from");
    expect(markup).toContain("GPT-5.6 Sol and GPT-6 Luna, #3 and #4 on PolicyBench");
    expect(markup).toContain(
      "A later release, dashboard-data-20261006, stops scoring eight tax outputs and changes no SNAP reference or answer. On it, GPT-6 Luna is #5 on PolicyBench, below Claude Sonnet 5.5, and every other figure in this note stays the same.",
    );
    expect(markup).toContain(
      'href="/notes/2026-10-06-policybench-stops-scoring-eight-tax-outputs"',
    );
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/releases/tag/dashboard-data-20261006"',
    );
  });

  test("the October 6 release note renders its figures", () => {
    const note = notes.find(
      (entry) =>
        entry.slug === "2026-10-06-policybench-stops-scoring-eight-tax-outputs",
    );
    expect(note).toBeDefined();
    expect(note!.date).toBe("2026-10-06");
    const description = interpolateNoteText(note!, note!.paragraphs[0]);
    expect(description.length).toBeLessThan(600);
    expect(description).toStartWith(
      "PolicyBench stops scoring eight tax outputs, in six households, whose references turn on facts the prompts never state.",
    );
    expect(description).toEndWith(
      "PolicyBench now scores every model on 1,920 of its 1,984 requested outputs, down from 1,928, and excludes 64.",
    );
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note: note!, titleLevel: "h1" }),
    );
    // Cents stay as written.
    expect(markup).toContain(
      "the outputs come to $11,895.23 in California, $26,991.31 in Massachusetts, and $11,137.31 in Virginia, against references of $11,113.57, $26,932.27, and $10,729.61.",
    );
    expect(markup).toContain("the standard Part B premium, $2,434.80 for 2026");
    expect(markup).toContain(
      "35 answers match the reference within $1: six for Minnesota, 16 for Colorado, nine for Massachusetts, and four for New York. Another 82 match",
    );
    // Rises are not board rates, so they keep their two decimals; board
    // rates keep one decimal, a whole one too.
    expect(markup).toContain("rises by 0.67 to 1.35 points");
    expect(markup).toContain("GPT-6 Sol still leads at 95.8%, ahead of Claude Opus 5.5 (95.1%)");
    expect(markup).toContain(
      "Claude Sonnet 5.5 (93.3%) passes GPT-6 Luna (93.0%) for fourth.",
    );
    expect(markup).toContain(
      "Inkling moves above Grok 4.7, Gemini 3 Flash Preview above Claude Opus 4.7, and Gemini 3.1 Flash Lite Preview above DeepSeek V4 Pro.",
    );
    expect(markup).toContain(
      "from June 12 to September 29, 2026, ending on the UTC date of the last answer",
    );
    expect(markup).toContain("California&#x27;s $230 monthly income disregard");
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/pull/173"',
    );
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/releases/tag/dashboard-data-20260930"',
    );
    expect(markup).toContain(">Virginia household</a>");
    expect(markup).not.toMatch(/>scenario_\d+<\/a>/);
  });

  test("the September 3 note links the later correction", () => {
    const note = notes.find(
      (entry) => entry.slug === "2026-09-03-six-snap-households",
    );
    const markup = renderToStaticMarkup(
      createElement(NoteArticle, { note: note!, titleLevel: "h1" }),
    );
    expect(markup).toContain(
      "A later note, published October 5, corrects this one. From release dashboard-data-20260922c on, PolicyBench scores the SNAP amounts of four of these six households at $288 each, and scores a Michigan worker who pays child support at $0: PolicyEngine counts that child support in gross income, as Michigan does (policyengine-us #9586), and the worker does not qualify.",
    );
    expect(markup).toContain(
      'href="https://github.com/PolicyEngine/policybench/releases/tag/dashboard-data-20260922c"',
    );
    expect(markup).not.toContain("scenario_045 and scenario_112");
    expect(markup).toContain(
      'href="/notes/2026-10-05-five-snap-households-bbce"',
    );
    expect(markup).not.toContain("2026-09-23-five-snap-households-bbce");
  });

  test("only the September 3 note carries the unrounded-reference footnote", () => {
    const footnoted = notes.filter((note) => {
      const markup = renderToStaticMarkup(
        createElement(NoteArticle, { note, titleLevel: "h1" }),
      );
      return markup.includes(`id="${note.slug}-reference-annual-note"`);
    });
    // The five-household note's $288 is a rounded reference, so it has none.
    expect(footnoted.map((note) => note.slug)).toEqual([
      "2026-09-03-six-snap-households",
    ]);
  });

  // A voice pass rewrote these sentences; each one renders whole, as written.
  test("each sentence the voice pass rewrote renders whole", () => {
    const pins: Record<string, string[]> = {
      "2026-09-01-claude-fable-5-1-added": [
        "Claude Fable 5.1&#x27;s API rejects the forced tool call through which PolicyBench collects most models&#x27; answers, so the model answers as a JSON object and reasons at the provider default.",
        "In a sensitivity run, PolicyBench declares the answer tool under tool_choice auto; Claude Fable 5.1 then scores 87.5% and would rank #2.",
        "Under the same request, Claude Fable 5 scores 86.9%.",
        "On the board, where PolicyBench ran Claude Fable 5 in chunks with a forced tool call, the model answers without thinking and scores 79.9%.",
        "Request shape accounts for most of the 6.4-point gap between the two models&#x27; board scores.",
        "In its next board version, PolicyBench moves every model to tool_choice auto, so each model runs at its provider&#x27;s default reasoning setting under a request shape PolicyBench records (policybench#139).",
      ],
      "2026-09-05-gpt-6-astra-debuts-second": [
        "Row by row, the two OpenAI models mostly agree: both get 1,816 scored outputs right, and both miss 95.",
        "Astra misses 33 outputs that Sol gets right, and Sol misses 29 that Astra gets right.",
        "Astra&#x27;s solo misses cluster in two rules it invented.",
        "In 13 rows, Astra treats a listed employer-sponsored insurance premium as a pre-tax salary reduction and subtracts the premium from wages before computing payroll tax, federal income tax or state income tax.",
        "The household facts state gross wages, and PolicyEngine computes the reference from those wages without subtracting the premium.",
        "In 10 rows, Astra marks as Medicare-eligible a household member under 65 whom the facts flag as disabled.",
        "PolicyEngine counts someone under 65 as Medicare-eligible only when the household&#x27;s inputs record 24 months of Social Security disability receipt, and none of these households&#x27; inputs do.",
        "Astra also marks the head in scenario_074 as Medicare-eligible, but PolicyBench excludes that output, so none of these counts includes it.",
        "PolicyBench classes Astra&#x27;s other 10 solo misses as one-off rule errors that share no mechanism.",
        "In one household, scenario_045, Sol subtracts the same premium from wages and misses 2 tax outputs as a result.",
        "PolicyBench finds no single mechanism behind the rest of Sol&#x27;s 29 solo misses.",
        "The row list in the data below gives both models&#x27; predictions, the reference and the judge&#x27;s note for every disagreement.",
      ],
      "2026-09-22-gpt-6-sol-debuts-first": [
        "Claude Opus 5.5&#x27;s API rejects forced tool calls, as Claude Fable 5.1&#x27;s does, so Claude Opus 5.5 answers as a JSON object and reasons at the provider default.",
        "On its board row, Claude Opus 5 answers through the forced tool call without thinking and scores 83.4%; in a tool_choice auto re-run, where it reasons, it scores 89.3%.",
        "The two Opus rows differ in serving shape as well as in model, so PolicyBench cannot attribute the 9.6-point gap between them to the model change alone.",
        "PolicyBench scores every model on 1,932 of its 1,984 requested outputs and excludes the other 52.",
        "In this release, PolicyBench also regenerated 26 references; the reference audit note explains the regenerations and the exclusions.",
        "In its next board version, PolicyBench moves every model to tool_choice auto, so each model runs at its provider&#x27;s default reasoning setting under a request shape PolicyBench records (policybench#139).",
        "PolicyEngine had subtracted that child support from the worker&#x27;s gross income; with its fix (policyengine-us #9586), the worker does not qualify, and the reference falls from $288 to $0.",
        "PolicyBench scores the same outputs on the later release as on this one, regenerates the same references and excludes the same outputs.",
        "On the later release, GPT-6 Sol scores 94.3%, Claude Opus 5.5 scores 93.0% and Claude Opus 5 scores 89.4% in its tool_choice auto re-run.",
      ],
      "2026-09-29-claude-sonnet-5-5-debuts-fifth": [
        "Claude Sonnet 5.5&#x27;s API rejects forced tool calls, as Claude Opus 5.5&#x27;s and Claude Fable 5.1&#x27;s do, so Claude Sonnet 5.5 answers as a JSON object and reasons with adaptive thinking, the provider default.",
        "Grok 4.7 answers through the forced tool call, and PolicyBench gives it a 1,800-second request timeout, because the model ran past a 600-second timeout on PolicyBench&#x27;s whole-household onboarding probe.",
        "DeepSeek&#x27;s September 10 release note identifies V4.1 Flash as the model behind that alias, so PolicyBench uses that name for the row.",
        "In this release, PolicyBench also moves its scored references from policyengine-us 1.755.4 to 2.15.17, the newest release when PolicyBench began sweeping the references on 2026-09-29 (PolicyEngine uploaded that version at 00:23 UTC).",
        "PolicyBench still builds each scored reference from the stated facts and from law that governments published before it froze the references on 2026-07-03, so it ported its nine publication conventions to the new version.",
        "The new version changes four scored references and moves another two by less than $1.",
        "Under the child tax credit schedule for 2026 to 2028 that New Jersey approved on June 30, one household&#x27;s state refundable credits rise from $5,342.40 to $5,842.40.",
        "Arizona raised the income limit for its broad-based categorical eligibility from 185% to 200% of the poverty guideline effective March, so an Arizona household&#x27;s SNAP reference rises from $0 to $240.",
        "policyengine-us now counts the child support a household receives as school-meal income, so a Pennsylvania household no longer qualifies for reduced-price meals.",
        "With PolicyEngine&#x27;s fix to the rounding in New York&#x27;s Empire State child credit phase-out (policyengine-us #9425), a New York household&#x27;s state refundable credits rise from $650.50 to $667.",
        "Under federal law, a household counts the refund as income only to the extent that the household deducted the refunded tax in the year it paid that tax and owed less federal tax as a result.",
        "The prompts do not say whether the household did.",
        "PolicyBench also stops scoring one California household head&#x27;s Medicaid eligibility, which it flagged when it re-reviewed the household&#x27;s excluded SNAP output.",
        "The head&#x27;s income, 141% of the poverty guideline, exceeds the 138% limit for the adult expansion group, so the head can qualify for Medi-Cal, California&#x27;s Medicaid program, only through a disability pathway.",
        "To qualify through Medi-Cal&#x27;s Working Disabled Program, the head must meet SSI&#x27;s definition of disability; the prompt does not say whether the head does, and policyengine-us 2.15.17 tests the general disability flag instead.",
        "PolicyBench already excludes the household&#x27;s SNAP for the same unstated fact.",
        "It re-reviewed the 19 excluded outputs whose values moved and keeps all of them excluded.",
        "PolicyBench now scores every model on 1,928 of its 1,984 requested outputs and excludes 56.",
        "None of the 42 matched any of the three federal outputs PolicyBench now excludes.",
        "All 42 had matched the Arizona household&#x27;s old $0 SNAP reference, and none matches the new one.",
        "The Arizona household has too much income to qualify for SNAP under the program&#x27;s ordinary tests, so it qualifies only through broad-based categorical eligibility, and all 45 models answer $0 for it.",
        "PolicyBench&#x27;s October 5 note on such households counts the Arizona household among five with too much income for the ordinary tests, the other four in Connecticut, Texas, Michigan and Wisconsin.",
        "That note&#x27;s data list every model&#x27;s answers for those five households and for the four that pass SNAP&#x27;s income tests but hold savings above its asset limit.",
        "The data include the answers of the three models PolicyBench adds in this release.",
      ],
      "2026-10-06-policybench-stops-scoring-eight-tax-outputs": [
        "The eight cover federal income tax for households in California, Massachusetts, and Virginia; the Virginia household&#x27;s state income tax; and payroll tax for the Massachusetts household and households in Minnesota, Colorado, and New York.",
        "PolicyBench now scores every model on 1,920 of its 1,984 requested outputs, down from 1,928, and excludes 64.",
        "The three federal outputs depend on the state income tax each household paid during 2026, which a household counts toward the federal deduction for state and local taxes and no prompt lists.",
        "policyengine-us 2.15.17, the version behind the references, fills that amount with its own estimate of state income tax withholding, a formula on federal adjusted gross income.",
        "If each household paid its 2026 state income tax as the engine computes it, the outputs come to $11,895.23 in California, $26,991.31 in Massachusetts, and $11,137.31 in Virginia, against references of $11,113.57, $26,932.27, and $10,729.61.",
        "The prompt for the Virginia household gives the head&#x27;s age as 69 and lists no Medicare enrollment or premium.",
        "The household itemizes, and Virginia starts its itemized deductions from the federal ones, so the household owes less Virginia income tax with the premium: without the premium, that output comes to $3,654.15 rather than the reference&#x27;s $3,514.15.",
        "Each of these states puts the premium on the employer, which may deduct up to a set share of it from wages but need not, so the state requires no amount of the employee.",
        "The prompts ask for mandatory employee state payroll taxes.",
        "The references include the largest share each state lets the employer deduct at that state&#x27;s published 2026 rates, though the prompts do not say whether the employer does.",
        "Without that share, the outputs come to $2,218.50 in Minnesota, $312.74 in Colorado, $13,387.65 in Massachusetts, and $7,664.92 in New York, against references of $2,346.10, $330.73, $14,192.66, and $8,108.03.",
        "PolicyBench still scores the payroll outputs of seven households in California, Connecticut, and Pennsylvania, where each state puts the contribution on the worker and requires the employer to withhold it.",
        "No model comes within $1 of the reference on any of the four income tax outputs.",
        "PolicyBench has drafted its next prompt contract but not activated it (PolicyEngine/policybench#173).",
        "The draft states the state income tax each tax unit paid or a named convention for estimating withholding; each person&#x27;s Medicare Part B enrollment and annual net premium; and whether each person&#x27;s employer withholds the employee share of state paid-leave or disability premiums.",
        "PolicyBench can score these outputs in a later run, after it validates the draft&#x27;s conventions with that run&#x27;s reference builder and a fresh input sweep.",
        "In this release, PolicyBench corrects two statements without moving any score.",
        "PolicyBench now reports that it collected model responses from June 12 to September 29, 2026, ending on the UTC date of the last answer; for release dashboard-data-20260930, it gave September 30, the date of that release.",
        "The audit text for a California household head&#x27;s Medicaid eligibility now explains the head&#x27;s income test as the engine applies it: with California&#x27;s $230 monthly income disregard in place of SSI&#x27;s $20 general income exclusion, countable income falls under the limit.",
        "The household also owes less federal income tax with the premium, and that output&#x27;s exclusion record names both unstated facts.",
        "The four payroll outputs include an employee share of a state paid-leave or disability premium: Minnesota Paid Leave, Colorado FAMLI, Massachusetts Paid Family and Medical Leave, and New York Paid Family Leave and Disability Benefits.",
        "The draft&#x27;s payroll output definition covers optional employee shares only when the employer withholds them.",
      ],
      "2026-10-10-claude-haiku-5-5-joins-the-board": [
        "Claude Haiku 5.5&#x27;s API accepts a forced tool call, unlike Claude Opus 5.5&#x27;s and Claude Sonnet 5.5&#x27;s, so Claude Haiku 5.5 answers through the board&#x27;s forced answer tool.",
        "When PolicyBench probed the model with that request, the API returned no thinking block; for a request without the forced tool, it returned one.",
        "Claude Haiku 5.5 therefore answers without extended thinking, as Claude Opus 5 does on its board row.",
        "In a re-run with tool_choice: auto, Claude Haiku 5.5 gets 89.2% and would rank #10.",
        "In this release, PolicyBench also moves its references from policyengine-us 2.15.17 to 2.38.6, which includes PolicyEngine&#x27;s fixes for the engine defects behind 18 outputs.",
        "PolicyBench had excluded 14 of them in the previous release, and it scores them again at the new version&#x27;s values.",
        "The other four come from the engine defects behind the October 6 rulings below, and PolicyBench keeps scoring them at the new version&#x27;s values.",
        "For each of the 18, the new version returns a value within $1 of the corrected amount PolicyBench computed in its audits.",
        "The upstream fixes behind the 18 cover the IRA deduction&#x27;s compensation limit and a dependent&#x27;s contributions (policyengine-us #10032, #9801; three outputs), the IRA deduction&#x27;s active-participant phase-out and California&#x27;s itemized deduction conformity (policyengine-us #10032, #10034), New Jersey&#x27;s worker unemployment and workforce contributions (policyengine-us #10031), Arizona&#x27;s standard deduction indexing (policyengine-us #9928), California&#x27;s itemized deduction conformity (policyengine-us #10034), Ohio&#x27;s medical deduction for health insurance premiums (policyengine-us #10020), estate income in gross income (policyengine-us #10027, #9633; two outputs), Colorado&#x27;s 2026 sales tax refund (policyengine-us #9946), the IRA deduction&#x27;s active-participant phase-out (policyengine-us #10032; four outputs), New York&#x27;s 2026 child and dependent care credit (policyengine-us #9948) and the IRA deduction&#x27;s active-participant phase-out and estate income in gross income (policyengine-us #10032, #10027; two outputs).",
        "PolicyBench still builds each reference from the stated facts and from law that governments published before it froze the references on 2026-07-03, under the same publication conventions.",
        "PolicyBench also applies two rulings of October 6.",
        "On the adversary&#x27;s findings, PolicyBench ruled to exclude eight outputs.",
        "Four of them, in Arizona, Ohio, Colorado and New York, came from engine defects.",
        "The new version includes PolicyEngine&#x27;s fixes for those defects, so PolicyBench keeps scoring those four outputs instead.",
        "The other four cover federal and state income tax for one household in Pennsylvania and one in Missouri.",
        "In each household, a dependent earns $45,000 of wages and must file their own return.",
        "The output definitions do not say whether the household&#x27;s income tax includes that return, so PolicyBench stops scoring those four.",
        "PolicyBench also stops scoring two Louisiana households&#x27; state income tax, whose reference rests on a 2026 standard deduction that PolicyEngine computed from published price indexes; Louisiana published its own figure for that deduction on September 28, after the freeze.",
        "The new version also counts Idaho&#x27;s $10 permanent building fund tax in state income tax, and one household&#x27;s reference rises from $6,818.34 to $6,828.34.",
        "PolicyBench now scores every model on 1,926 of its 1,984 requested outputs and excludes the other 58.",
        "The earlier models fall because few models get the 14 restored outputs right, and PolicyBench did not score those outputs in the previous release.",
        "On at least half of them, at most one of the 47 models comes within $1 of the reference, and on four, none does.",
      ],
      "2026-10-13-muse-wonder-joins-the-board": [
        "On the bounded score, where PolicyBench gives partial credit for amounts close to the reference, Muse Wonder ranks #3, behind only GPT-6 Sol and Claude Opus 5.5.",
        "PolicyBench runs every model through its provider&#x27;s API under one protocol, so it leaves Muse Wonder Full off the board.",
        "PolicyBench reaches Muse Wonder through OpenRouter, which lists one endpoint for the model, Meta&#x27;s own API.",
        "That API accepts only an automatic tool choice and rejects a forced tool call, so Muse Wonder answers as a JSON object, as Claude Opus 5.5 and Claude Sonnet 5.5 do, and reasons at Meta&#x27;s default setting.",
        "In this release, PolicyBench also moves its references from policyengine-us 2.38.6 to 2.41.0, the first version with every fix PolicyBench was waiting for in the previous release.",
        "PolicyBench again scores nine of the outputs it excluded in the previous release, at the new version&#x27;s values.",
        "For each, the new version returns a value within $1 of the corrected amount PolicyBench computed in its audits.",
        "The upstream fixes behind the nine cover Idaho&#x27;s subtraction for health insurance premiums (policyengine-us #10023; two outputs), Wisconsin&#x27;s retirement income exclusion before refundable credits and Wisconsin&#x27;s capital gain subtraction for distributions (policyengine-us #10026; two outputs), the IRA deduction&#x27;s active-participant phase-out, California&#x27;s itemized deduction conformity and California&#x27;s educator expense addback (policyengine-us #10032, #10034, #10052) and elective deferrals in the earned income behind the EITC and the refundable child tax credit (policyengine-us #10030; four outputs).",
        "The new version also includes PolicyEngine&#x27;s fix for the heat-and-eat utility allowance defect behind one household&#x27;s SNAP output, but PolicyBench keeps that output excluded because the household&#x27;s SNAP amount does not follow from the stated facts.",
        "No reference PolicyBench already scored changes, and PolicyBench excludes no new output.",
        "It now scores every model on 1,935 of its 1,984 requested outputs and excludes the other 49.",
        "The earlier models fall because few models get the nine restored outputs right.",
        "On at least half of them, at most one of the 48 models comes within $1 of the reference, and on four, none does.",
        "Muse Wonder answers one of the nine restored outputs within $1.",
      ],
      "2026-10-14-gemini-4-argon-joins-the-board": [
        "Google&#x27;s Gemini 4 Argon and Meta&#x27;s Muse Spark 1.3 joined the board on 2026-10-14, the day after Google opened Gemini 4 Argon to the public Gemini API, bringing the board to 50 models.",
        "Muse Spark 1.3 gets 87.2% (#18), behind Meta&#x27;s Muse Wonder (90.1%, #10), but on the bounded score, where PolicyBench gives partial credit for amounts close to the reference, Muse Spark 1.3 ranks #6.",
        "PolicyBench runs Gemini 4 Argon there, as it runs every Gemini model.",
        "The API accepts a forced answer tool, so Gemini 4 Argon answers through the board&#x27;s tool and reasons at Google&#x27;s default setting.",
        "Under a forced tool call, some models reason less and Claude Opus 5 answers without thinking, so PolicyBench fixed a test before looking at the results and ran all 100 households both ways.",
        "PolicyBench found no significant reduction in the test, so it keeps the forced tool on the board and publishes no second row.",
        "At Google&#x27;s introductory price of $2 per million input tokens and $10 per million output tokens, which Google doubles on December 1, the 100 households cost $2.79.",
        "Muse Spark 1.3, which Meta released on September 2, joins Muse Wonder as Meta&#x27;s second model on the board.",
        "As with Muse Wonder, PolicyBench reaches Muse Spark 1.3 through OpenRouter, which lists one endpoint for the model, Meta&#x27;s own API.",
        "That API rejects a forced tool call, so Muse Spark 1.3 answers as a JSON object and reasons at Meta&#x27;s default setting.",
        "The newest policyengine-us release, 2.42.4, gives the same value as 2.41.0 for every output, so PolicyBench leaves the references where they were and still scores every model on 1,935 of its 1,984 requested outputs.",
        "PolicyBench keeps the same exclusions.",
      ],
      "2026-10-20-given-a-policyengine-tool-three-models-score-above-99": [
        "PolicyBench treats these runs as a pilot, not as board rows, since on the board it scores models answering alone.",
        "The tool also makes the result circular: it runs the engine that computes PolicyBench&#x27;s references, so PolicyBench measures the models&#x27; agreement with that engine, not whether the engine computes the right answers.",
        "Most of the answers the models fix with the tool concern nonzero dollar amounts.",
        "With the tool, the three models get 12 answers wrong: nine of GPT-6 Sol&#x27;s, two of Claude Opus 5.5&#x27;s and one of Gemini 4 Argon&#x27;s.",
        "PolicyBench traces each of these wrong answers to how the model described the household to the engine or to the output the model read back, not to the engine&#x27;s calculation.",
        "In seven, the model had entered a stated fact under another variable; in three, it had left one out; and in two, it read back the wrong output.",
        "PolicyBench shares the blame for two through its prompt labels: &quot;employer sponsored insurance premiums&quot; never says the employer paid them, and &quot;disability benefits&quot; never says they do not come from Social Security.",
        "In five of GPT-6 Sol&#x27;s misses, the model had used all eight calculation turns PolicyBench allows in the pilot.",
        "Only GPT-6 Sol turned right answers wrong, two of them.",
        "The tool applies the conventions PolicyBench uses for its references, so a model that describes a household exactly as PolicyBench does for the reference gets the reference&#x27;s answer.",
        "A model can also describe a household more easily from these prompts than from a filer&#x27;s documents.",
        "For 1,065 of the 1,632 input labels in the prompts, excluding state, tax year, ages and wages, a model can recover the household input&#x27;s name by lowercasing the label and replacing its spaces with underscores.",
        "The data below give each model&#x27;s answers with the tool, its calculations and cost per household, the remaining misses with the inputs behind them, and the script that scores the answers the board&#x27;s way.",
        "All three models cost more with the tool.",
      ],
      "2026-10-31-gpt-6-1-terra-joins-the-board": [
        "On the bounded score, where PolicyBench gives partial credit for amounts close to the reference, GPT-6.1 Terra ranks #5.",
        "PolicyBench runs GPT-6.1 Terra as it runs GPT-6.1 Sol, on OpenAI&#x27;s Responses API with the board&#x27;s forced answer tool at OpenAI&#x27;s default reasoning effort, and GPT-6.1 Terra returned reasoning tokens on all 100 households.",
        "GPT-5.6 Terra, the previous Terra model, gets 87.6% (#18) and cost $3.89.",
        "In this release, PolicyBench also moves its references from policyengine-us 2.41.0 to 2.60.0, the newest release when PolicyBench began recomputing them on October 23.",
        "The new version changes four scored references, each for law in force before PolicyBench froze the references.",
        "An elderly Californian who lives alone now gets the $24 monthly SNAP minimum, $288 a year, instead of $0.",
        "California applies no net income test under its categorical eligibility for CalFresh, even to a household with an elderly member, and the previous version applied one (policyengine-us #10036).",
        "Three households in Pennsylvania and Arkansas have too much income for free or reduced-price school lunch.",
        "Both states give students at covered schools a free breakfast, so PolicyEngine now returns free school meal support for all three households (policyengine-us #10238).",
        "The new version models both breakfast laws for a student at a covered school and leaves out their conditions: Pennsylvania reimburses schools for the breakfasts to the extent funds are available, and Arkansas serves them on request.",
        "PolicyBench excludes no new output and returns no excluded output to scoring, so it still scores every model on 1,935 of its 1,984 requested outputs.",
        "PolicyBench checked PyPI on 2026-10-29: policyengine-us 2.78.0, the newest release at that check, gives the same value as 2.60.0 for all 1,935 scored outputs and moves one excluded output, which PolicyBench keeps at the value it decided on.",
      ],
    };
    for (const [slug, sentences] of Object.entries(pins)) {
      const note = notes.find((entry) => entry.slug === slug);
      expect(note).toBeDefined();
      const markup = renderToStaticMarkup(
        createElement(NoteArticle, { note: note!, titleLevel: "h1" }),
      );
      for (const sentence of sentences) expect(markup).toContain(sentence);
    }
  });
});
