import type { Metadata } from "next";
import Link from "next/link";

import { formatNoteDate } from "../../components/NotesContent";
import OpenFactsList from "../../components/OpenFactsList";
import SiteHeader from "../../components/SiteHeader";
import {
  OPEN_FACTS_PATH,
  listedFacts,
  openFactsList,
  textParts,
} from "../../lib/openFactsList";
import { notes } from "../../notes";

const DESCRIPTION = `PolicyBench's prompts leave some facts open. This list has the ${listedFacts.length} that we found, and says which answers count and why.`;

export const metadata: Metadata = {
  title: "Ambiguities",
  description: DESCRIPTION,
  alternates: { canonical: OPEN_FACTS_PATH },
  openGraph: {
    type: "website",
    url: `https://policybench.org${OPEN_FACTS_PATH}`,
    siteName: "PolicyBench",
    title: openFactsList.title,
    description: DESCRIPTION,
    images: [
      {
        url: "/og-image.png",
        width: 1200,
        height: 630,
        alt: "PolicyBench — an LLM benchmark for tax and benefit calculation",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: openFactsList.title,
    description: DESCRIPTION,
    images: ["/og-image.png"],
  },
};

/** The release that the list goes with: the newest whose note links to it. */
const release = notes.find((note) =>
  note.data.some(({ href }) => href === OPEN_FACTS_PATH),
)!;

export default function AmbiguitiesPage() {
  const expanded = (
    <>
      <h1 className="max-w-3xl font-[family-name:var(--font-display)] text-3xl tracking-tight text-text sm:text-4xl">
        {openFactsList.title}
      </h1>
      <div className="mt-4 max-w-[72ch] space-y-3 text-sm leading-relaxed text-text-secondary sm:text-base">
        {openFactsList.introduction.flat().map((text) => (
          <p key={text}>
            {textParts(text)
              .map((part) => part.text)
              .join("")}
          </p>
        ))}
        <p>
          The list goes with the{" "}
          <Link
            href={`/notes/${release.slug}`}
            className="text-primary-strong underline decoration-primary-strong/30 decoration-1 underline-offset-[3px] hover:decoration-primary-strong"
          >
            release of {formatNoteDate(release.date)}
          </Link>
          , whose answer key is on {release.answerKeyEngine}.
        </p>
      </div>
    </>
  );

  return (
    <main id="main" className="min-h-screen bg-void">
      <SiteHeader
        actionLinks={[
          { label: "Leaderboard", href: "/", type: "internal" },
          { label: "Paper", href: "/paper", type: "internal" },
          { label: "Notes", href: "/notes", type: "internal" },
        ]}
        expandedContent={expanded}
        alwaysExpanded
      />
      <OpenFactsList />
    </main>
  );
}
