import { describe, expect, test } from "bun:test";

import { GET } from "../src/app/notes/feed.xml/route";
import { metadata } from "../src/app/notes/page";
import { interpolateNoteText } from "../src/components/NotesContent";
import { NOTES_FEED_PATH, noteTimes, notesFeed } from "../src/lib/notesFeed";
import { notes, type PolicyBenchNote } from "../src/notes";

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
      "application/rss+xml": NOTES_FEED_PATH,
    });
  });

  test("each note is dated on its own day and later than every older note", () => {
    const times = noteTimes(notes);
    times.forEach((time, index) => {
      expect(time.toISOString().slice(0, 10)).toBe(notes[index].date);
      if (index > 0) {
        expect(time.getTime()).toBeLessThan(times[index - 1].getTime());
      }
    });
  });

  test("a new note changes no older item", () => {
    const feedOf = (list: readonly PolicyBenchNote[]) =>
      items(notesFeed(list, "Notes"));
    const sameDay = { ...notes[0], slug: `${notes[0].date}-second-note` };
    expect(feedOf([sameDay, ...notes]).slice(1)).toEqual(feedOf(notes));
    expect(Date.parse(feedOf([sameDay, ...notes])[0].pubDate)).toBeGreaterThan(
      Date.parse(feedOf(notes)[0].pubDate),
    );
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

  test("text that XML would read as markup is escaped", () => {
    const title = `R&D <b>"quoted"</b> isn't markup`;
    const feed = notesFeed([{ ...notes[0], title }], "A & B");
    expect(feed).not.toContain("<b>");
    expect(feed).toContain("<description>A &amp; B</description>");
    expect(items(feed)[0].title).toBe(title);
  });
});
