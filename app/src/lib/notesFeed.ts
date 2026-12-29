/**
 * The notes as an RSS 2.0 feed, served at /notes/feed.xml.
 *
 * A reader takes an item for new by its link or by its date, so neither may
 * change between builds: both come from the note alone. Each item's text is
 * the note's own opening, with the facts the note was checked against, so a
 * later release never rewrites an earlier item.
 */

import { interpolateNoteText } from "../components/NotesContent";
import type { PolicyBenchNote } from "../notes";

const SITE_URL = "https://policybench.org";

export const NOTES_FEED_PATH = "/notes/feed.xml";

/** The opening paragraphs that fit, and always the first. */
const OPENING_LENGTH = 800;

const ESCAPES: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&apos;",
};

function escapeXml(text: string): string {
  return text.replace(/[&<>"']/g, (character) => ESCAPES[character]);
}

function opening(note: PolicyBenchNote): string {
  const [first, ...rest] = note.paragraphs.map((paragraph) =>
    interpolateNoteText(note, paragraph),
  );
  let text = first;
  for (const paragraph of rest) {
    if (text.length + 1 + paragraph.length > OPENING_LENGTH) break;
    text = `${text} ${paragraph}`;
  }
  return text;
}

/**
 * A note names its day only. Noon UTC falls on that day in the US and in
 * Europe. Each further note of the same day gets a later minute, because a
 * reader that remembers the newest date it has seen skips an equal one.
 * `notes` is newest first, so a new note never moves an earlier one's time.
 */
export function noteTimes(
  notes: readonly Pick<PolicyBenchNote, "date">[],
): Date[] {
  return notes.map((note, index) => {
    const earlierSameDay = notes
      .slice(index + 1)
      .filter((other) => other.date === note.date).length;
    return new Date(
      Date.parse(`${note.date}T12:00:00Z`) + earlierSameDay * 60_000,
    );
  });
}

export function notesFeed(
  notes: readonly PolicyBenchNote[],
  description: string,
): string {
  const times = noteTimes(notes);
  const items = notes.map((note, index) => {
    const url = `${SITE_URL}/notes/${note.slug}`;
    return [
      "    <item>",
      `      <title>${escapeXml(note.title)}</title>`,
      `      <link>${url}</link>`,
      `      <guid isPermaLink="true">${url}</guid>`,
      `      <pubDate>${times[index].toUTCString()}</pubDate>`,
      `      <description>${escapeXml(opening(note))}</description>`,
      "    </item>",
    ].join("\n");
  });
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
    "  <channel>",
    "    <title>PolicyBench notes</title>",
    `    <link>${SITE_URL}/notes</link>`,
    `    <atom:link href="${SITE_URL}${NOTES_FEED_PATH}" rel="self" type="application/rss+xml" />`,
    `    <description>${escapeXml(description)}</description>`,
    "    <language>en-us</language>",
    `    <lastBuildDate>${times[0].toUTCString()}</lastBuildDate>`,
    ...items,
    "  </channel>",
    "</rss>",
    "",
  ].join("\n");
}
