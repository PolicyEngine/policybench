import { describe, expect, test } from "bun:test";

import { GET } from "../src/app/notes/feed.xml/route";
import { metadata } from "../src/app/notes/page";
import { interpolateNoteText } from "../src/components/NotesContent";
import { notesFeed } from "../src/lib/notesFeed";
import { notes, type PolicyBenchNote } from "../src/notes";
import published from "./fixtures/published-notes.json";

const ENTITIES: Record<string, string> = {
  "&amp;": "&",
  "&lt;": "<",
  "&gt;": ">",
  "&quot;": '"',
  "&apos;": "'",
};

function unescapeXml(text: string): string {
  return text.replace(/&(?:amp|lt|gt|quot|apos);/g, (found) => ENTITIES[found]);
}

function items(feed: string) {
  const field = (item: string, name: string) =>
    unescapeXml(
      item.match(new RegExp(`<${name}[^>]*>([\\s\\S]*?)</${name}>`))![1],
    );
  return [...feed.matchAll(/<item>[\s\S]*?<\/item>/g)].map(([item]) => ({
    title: field(item, "title"),
    link: field(item, "link"),
    guid: field(item, "guid"),
    pubDate: field(item, "pubDate"),
    description: field(item, "description"),
  }));
}

describe("notes feed", () => {
  test("the route serves every note, newest first, under its own address", async () => {
    const response = GET();
    expect(response.headers.get("Content-Type")).toBe(
      "application/rss+xml; charset=utf-8",
    );
    const feed = await response.text();
    expect(items(feed).map(({ title, link }) => ({ title, link }))).toEqual(
      notes.map((note) => ({
        title: note.title,
        link: `https://policybench.org/notes/${note.slug}`,
      })),
    );
    for (const item of items(feed)) expect(item.guid).toBe(item.link);
  });

  test("the notes page names the feed", () => {
    expect(metadata.alternates?.types).toEqual({
      "application/rss+xml": "/notes/feed.xml",
    });
  });

  test("the feed is an RSS 2.0 document", () => {
    const note: PolicyBenchNote = {
      ...notes[0],
      slug: "2026-01-02-a-note",
      date: "2026-01-02",
      publishedAt: undefined,
      title: "A note",
      paragraphs: ["It has {count} parts."],
      facts: { count: 3 },
    };
    expect(notesFeed([note], "About the notes"))
      .toBe(`<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>PolicyBench notes</title>
    <link>https://policybench.org/notes</link>
    <atom:link href="https://policybench.org/notes/feed.xml" rel="self" type="application/rss+xml" />
    <description>About the notes</description>
    <language>en-us</language>
    <lastBuildDate>Fri, 02 Jan 2026 12:00:00 GMT</lastBuildDate>
    <item>
      <title>A note</title>
      <link>https://policybench.org/notes/2026-01-02-a-note</link>
      <guid isPermaLink="true">https://policybench.org/notes/2026-01-02-a-note</guid>
      <pubDate>Fri, 02 Jan 2026 12:00:00 GMT</pubDate>
      <description>It has 3 parts.</description>
    </item>
  </channel>
</rss>
`);
  });

  // A reader skips a note that isn't later than the newest one it has seen, and
  // may show a note again whose time changed. So a new note goes on top. When
  // it does, the one it follows joins fixtures/published-notes.json, and no
  // entry there ever changes.
  test("the notes that are out keep their place and time under one new note", () => {
    const now = items(notesFeed(notes, "Notes")).map((item) => ({
      slug: item.link.split("/").at(-1),
      time: new Date(item.pubDate).toISOString().replace(".000Z", "Z"),
    }));
    expect(now.slice(-published.length)).toEqual(published);
    expect(now.length - published.length).toBeLessThanOrEqual(1);
  });

  // Two notes of one day fail here until the newer one has a `publishedAt`.
  test("each note is dated on its own day and later than every older note", () => {
    const times = items(notesFeed(notes, "Notes")).map((item) =>
      Date.parse(item.pubDate),
    );
    times.forEach((time, index) => {
      expect(new Date(time).toISOString().slice(0, 10)).toBe(notes[index].date);
      if (index > 0) expect(time).toBeLessThan(times[index - 1]);
    });
  });

  test("a new note changes no other item, wherever it stands", () => {
    const feedOf = (list: readonly PolicyBenchNote[]) =>
      items(notesFeed(list, "Notes"));
    const added: PolicyBenchNote = {
      ...notes[0],
      slug: `${notes[0].date}-second-note`,
      publishedAt: `${notes[0].date}T18:00:00Z`,
    };
    const before = feedOf(notes);
    for (let place = 0; place <= notes.length; place += 1) {
      const list = [...notes.slice(0, place), added, ...notes.slice(place)];
      const after = feedOf(list);
      expect(after.filter((_, index) => index !== place)).toEqual(before);
      expect(after[place].pubDate).toBe(
        new Date(added.publishedAt!).toUTCString(),
      );
    }
  });

  test("an item opens with the note's first paragraph, its facts filled in", () => {
    items(notesFeed(notes, "Notes")).forEach((item, index) => {
      const note = notes[index];
      const first = interpolateNoteText(note, note.paragraphs[0]);
      expect(item.description.startsWith(first)).toBe(true);
      expect(item.description).not.toMatch(/\{\w+(?::\w+)?\}/);
    });
  });

  test("a short second paragraph follows the first, a long one doesn't", () => {
    const note = (paragraphs: string[]): PolicyBenchNote => ({
      ...notes[0],
      paragraphs,
    });
    const text = (paragraphs: string[]) =>
      items(notesFeed([note(paragraphs)], "Notes"))[0].description;
    expect(text(["First.", "Second."])).toBe("First. Second.");
    expect(text(["First.", "x".repeat(900), "Third."])).toBe("First.");
    expect(text(["y".repeat(900), "Second."])).toBe("y".repeat(900));
  });

  test("no note text can break the XML", () => {
    const title = `R&D <b>"quoted"</b> isn't markup ]]>`;
    const feed = notesFeed(
      [
        {
          ...notes[0],
          slug: "a&b<c",
          title: `${title}\u0001`,
          paragraphs: ["Tab\there, {mark} and \u{1F600}\uFFFE\uD800."],
          facts: { mark: "<i>\u0000&" },
        },
      ],
      "A & B\u000B",
    );
    expect(feed).not.toMatch(/<[bi]>/);
    expect(feed).not.toMatch(/&(?!(?:amp|lt|gt|quot|apos);)/);
    expect(feed).not.toMatch(
      /[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/,
    );
    expect(feed.isWellFormed()).toBe(true);
    expect(feed).toContain("<description>A &amp; B</description>");
    const [item] = items(feed);
    expect(item.title).toBe(title);
    expect(item.description).toBe("Tab\there, <i>& and \u{1F600}.");
    expect(item.link).toBe("https://policybench.org/notes/a%26b%3Cc");
    expect(item.guid).toBe(item.link);
  });
});
