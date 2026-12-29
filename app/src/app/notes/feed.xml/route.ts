import { NOTES_INTRO } from "../../../components/NotesContent";
import { notesFeed } from "../../../lib/notesFeed";
import { notes } from "../../../notes";

export const dynamic = "force-static";

export function GET(): Response {
  return new Response(notesFeed(notes, NOTES_INTRO), {
    headers: { "Content-Type": "application/rss+xml; charset=utf-8" },
  });
}
