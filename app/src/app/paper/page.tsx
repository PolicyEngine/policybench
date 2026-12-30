/* eslint-disable @next/next/no-img-element */
import type { Metadata } from "next";
import Link from "next/link";

import SiteHeader from "../../components/SiteHeader";
import paperSnapshot from "../../paperSnapshot.json";

const SNAPSHOT_DATE_LABEL = `Snapshot ${paperSnapshot.snapshotDate}`;

const PAPER_DESCRIPTION = `PolicyBench paper: the ${paperSnapshot.snapshotDate} manuscript snapshot reporting the household-impact-weighted exact-match rate, with model responses collected between ${paperSnapshot.responseWindow}, against PolicyEngine reference outputs on the US Microcosm microdata.`;

export const metadata: Metadata = {
  title: "Paper",
  description: PAPER_DESCRIPTION,
  alternates: {
    canonical: "/paper",
  },
  openGraph: {
    type: "article",
    url: "https://policybench.org/paper",
    siteName: "PolicyBench",
    title: "PolicyBench paper",
    description: PAPER_DESCRIPTION,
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
    title: "PolicyBench paper",
    description: PAPER_DESCRIPTION,
    images: ["/og-image.png"],
  },
};

// paperSnapshot.json is written by scripts/freeze_snapshot.py from the paper
// snapshot manifest; the cache keys follow the rendered files' hashes.
const manuscriptPaths = {
  pdf: `/paper/policybench.pdf?v=${paperSnapshot.pdfVersion}`,
  web: `/paper/web/index.html?v=${paperSnapshot.webVersion}`,
};
const ssrnUrl = process.env.NEXT_PUBLIC_POLICYBENCH_SSRN_URL;

export default function PaperPage() {
  const expanded = (
    <>
      <p className="max-w-2xl text-sm leading-relaxed text-text-secondary sm:text-base">
        Benchmarking no-tool tax-and-benefit estimation in frontier language
        models. This page embeds the {paperSnapshot.snapshotDate} scored
        manuscript snapshot: a 100-household public preview reporting the
        household-impact-weighted exact-match rate against PolicyEngine
        reference outputs.
      </p>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-2.5 py-1 text-[10px] font-medium uppercase tracking-[0.12em] text-text-secondary">
          <span
            aria-hidden
            className="h-1.5 w-1.5 rounded-full bg-primary/70"
          />
          {SNAPSHOT_DATE_LABEL}
        </span>
      </div>
    </>
  );

  return (
    <main id="main" className="min-h-screen bg-void">
      <h1 className="sr-only">PolicyBench paper</h1>
      <SiteHeader
        actionLinks={[
          { label: "Leaderboard", href: "/", type: "internal" },
          { label: "Ambiguities", href: "/ambiguities", type: "internal" },
          { label: "Notes", href: "/notes", type: "internal" },
        ]}
        expandedContent={expanded}
        alwaysExpanded
      />

      <div id="paper-top" className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        <div className="eyebrow mb-3">Manuscript</div>

        <div className="mt-2 inline-flex items-center gap-2 rounded-full border border-border bg-card px-3 py-1.5 text-sm text-text-secondary">
          <img
            src="/assets/policyengine-logo.svg"
            alt="PolicyEngine"
            className="h-4 w-auto"
          />
          <span>Research paper by PolicyEngine</span>
        </div>

        <div className="mt-6 flex flex-wrap gap-3">
          {ssrnUrl && (
            <a
              href={ssrnUrl}
              className="rounded-full border border-border bg-card px-4 py-2 text-sm text-text transition-colors hover:border-primary hover:text-primary"
            >
              SSRN copy
            </a>
          )}
          <a
            href={manuscriptPaths.web}
            className="rounded-full border border-border bg-card px-4 py-2 text-sm text-text transition-colors hover:border-primary hover:text-primary"
          >
            Open standalone HTML
          </a>
          <a
            href={manuscriptPaths.pdf}
            download="policybench.pdf"
            className="rounded-full border border-border bg-card px-4 py-2 text-sm text-text transition-colors hover:border-primary hover:text-primary"
          >
            Download PDF
          </a>
          <Link
            href="/"
            className="rounded-full border border-border bg-card px-4 py-2 text-sm text-text transition-colors hover:border-primary hover:text-primary"
          >
            Live benchmark
          </Link>
        </div>

        <section
          aria-labelledby="manuscript-section-heading"
          className="mt-8 overflow-hidden rounded-3xl border border-border bg-card"
        >
          <div
            id="manuscript-section-heading"
            className="border-b border-border px-5 py-3 text-sm text-text-secondary"
          >
            Frozen manuscript snapshot
          </div>
          <iframe
            src={manuscriptPaths.web}
            title="PolicyBench manuscript (embedded)"
            loading="lazy"
            sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"
            referrerPolicy="same-origin"
            className="block h-[calc(100vh-16rem)] min-h-[720px] w-full border-0 bg-white"
          />
          <div className="border-t border-border px-5 py-3 text-sm">
            <a
              href="#paper-top"
              className="text-text-secondary hover:text-primary-strong"
            >
              ↑ Back to top
            </a>
            <span className="mx-2 text-text-muted" aria-hidden>
              ·
            </span>
            <a
              href={manuscriptPaths.web}
              className="text-text-secondary hover:text-primary-strong"
            >
              Open manuscript in a new page
            </a>
          </div>
        </section>
      </div>
    </main>
  );
}
