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

/** Characters that XML 1.0 forbids even when escaped. */
const NOT_XML =
  /[^\t\n\r\u{20}-\u{D7FF}\u{E000}-\u{FFFD}\u{10000}-\u{10FFFF}]/gu;

function escapeXml(text: string): string {
  return text
    .replace(NOT_XML, "")
    .replace(/[&<>"']/g, (character) => ESCAPES[character]);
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
 * When a note came out: its own time, or noon UTC, which falls on the note's
 * day in the US and in Europe. A reader that remembers the newest time it has
 * seen skips anything that isn't later. So a second note of a day needs a
 * `publishedAt` later than the first one's, and the first keeps the time it has.
 */
export function noteTime(
  note: Pick<PolicyBenchNote, "date" | "publishedAt">,
): Date {
  return new Date(note.publishedAt ?? `${note.date}T12:00:00Z`);
}

export function notesFeed(
  notes: readonly PolicyBenchNote[],
  description: string,
): string {
  const items = notes.map((note) => {
    const url = escapeXml(`${SITE_URL}/notes/${encodeURIComponent(note.slug)}`);
    return [
      "    <item>",
      `      <title>${escapeXml(note.title)}</title>`,
      `      <link>${url}</link>`,
      `      <guid isPermaLink="true">${url}</guid>`,
      `      <pubDate>${noteTime(note).toUTCString()}</pubDate>`,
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
    `    <lastBuildDate>${noteTime(notes[0]).toUTCString()}</lastBuildDate>`,
    ...items,
    "  </channel>",
    "</rss>",
    "",
  ].join("\n");
}
