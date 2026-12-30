import Link from "next/link";
import { useMemo, useState } from "react";

import { openFacts } from "../lib/acceptedReadings";
import { openFactsHref } from "../lib/openFactsList";
import type { ReferenceReadings } from "../types";

const SHOWN = 8;
// Some questions accept thousands of amounts, so the rest are built on request.
const PAGE = 100;

/**
 * Every answer accepted for an output that accepts several. Shown
 * in the prediction detail dialog, for right and wrong answers alike.
 */
export default function AcceptedAnswersNote({
  accepted,
  variable,
  scoredAgainst,
  pickedRow,
  isBinary,
  currencySymbol,
  listed,
  display,
}: {
  accepted: ReferenceReadings;
  variable: string;
  scoredAgainst: number;
  pickedRow?: string;
  isBinary: boolean;
  currencySymbol: "$" | "£";
  /** Whether the page of ambiguities is about this board, and not a later one. */
  listed: boolean;
  /** The dialog's own text of a value, so an amount reads the same in both. */
  display: (value: number) => string;
}) {
  const [shown, setShown] = useState(SHOWN);
  const values = accepted.acceptedValues[variable];
  // The one in use first, so it is never among the hidden ones. Two amounts a hair
  // apart can mark an answer differently, so each is listed and counted.
  const amounts = useMemo(
    () => [...new Set([scoredAgainst, ...values])],
    [scoredAgainst, values],
  );
  // The reference is the first value listed.
  const marks = (value: number) =>
    [
      value === values[0] ? "the reference" : null,
      value === scoredAgainst ? "used for this model" : null,
    ]
      .filter(Boolean)
      .join(", ");
  const left = amounts.length - shown;
  return (
    <section
      className="mt-4 rounded-lg border border-border-subtle bg-surface px-4 py-3"
      data-testid="accepted-answers-note"
    >
      <h3 className="text-sm font-medium text-text">
        {isBinary
          ? "Either yes or no can be right"
          : `${amounts.length.toLocaleString("en-US")} different amounts can be right`}
      </h3>
      <p className="mt-1 text-sm text-text-secondary leading-relaxed">
        This question has more than one right answer. Each model is scored
        under one combination of the readings below for the whole household,
        the one that gives it the highest weighted exact-match score there.
        {isBinary
          ? ""
          : ` Only that combination's amount counts, give or take ${currencySymbol}1, so an amount between two listed ones can be wrong.`}
      </p>
      <ul className="mt-2 space-y-1.5 text-sm text-text-secondary">
        {openFacts(accepted, variable, pickedRow).map(({ fact, readings }) => (
          <li key={fact}>
            <span className="text-text">{fact}</span>
            <ul className="ml-4 list-disc">
              {readings.map(({ text, picked }) => (
                <li key={text}>
                  {text}
                  {picked ? " (used for this model)" : ""}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
      {listed ? (
        <Link
          href={openFactsHref(accepted.scenarioId)}
          className="mt-2 inline-block text-sm text-text-secondary underline underline-offset-2 hover:text-text"
        >
          Why these count, and the household&apos;s other ambiguities
        </Link>
      ) : null}
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-text">
        {amounts.slice(0, shown).map((value) => (
          <li key={value} className="font-[family-name:var(--font-mono)]">
            {display(value)}
            {marks(value) ? (
              <span className="font-sans text-text-secondary">
                {` (${marks(value)})`}
              </span>
            ) : null}
          </li>
        ))}
      </ul>
      {left > 0 ? (
        <button
          type="button"
          className="mt-1 text-sm text-text-secondary underline underline-offset-2 hover:text-text"
          onClick={() => setShown(shown + PAGE)}
        >
          {left > PAGE
            ? `Show ${PAGE} more of the other ${left.toLocaleString("en-US")}`
            : `Show the other ${left}`}
        </button>
      ) : null}
    </section>
  );
}
