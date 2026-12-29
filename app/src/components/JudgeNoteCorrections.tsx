import {
  JUDGE_NOTE_ERRATA_URL,
  type NoteCorrection,
} from "../lib/judgeNoteErrata";

/** PolicyBench's later corrections to a judge's note, under the note as published. */
export default function JudgeNoteCorrections({
  errata,
}: {
  errata: NoteCorrection[];
}) {
  if (errata.length === 0) return null;
  return (
    <section
      className="mt-2 rounded-lg border border-border-subtle bg-surface px-4 py-3"
      data-testid="judge-note-corrections"
    >
      <div className="text-sm text-text font-medium">
        {errata.length === 1 ? "Correction" : "Corrections"} to this note
      </div>
      <ul className="mt-2 space-y-3 text-sm text-text-secondary leading-relaxed">
        {errata.map((entry) => (
          <li key={entry.published}>
            <p>
              &ldquo;{entry.published}&rdquo;{" "}
              {entry.corrected ? (
                <>should read &ldquo;{entry.corrected}&rdquo;</>
              ) : (
                "should be left out"
              )}
            </p>
            <p className="mt-1 text-text-muted">{entry.reason}</p>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-text-muted">
        <a
          href={JUDGE_NOTE_ERRATA_URL}
          className="underline underline-offset-2 hover:text-text"
        >
          All corrections to this version&rsquo;s notes
        </a>
      </p>
    </section>
  );
}
