"use client";

import Link from "next/link";
import {
  Fragment,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type MouseEvent,
} from "react";
import { flushSync } from "react-dom";

import {
  NO_FILTER,
  filterFrom,
  hides,
  householdHref,
  listedFacts,
  listedHouseholds,
  matchingFacts,
  openFactsList,
  searchFor,
  textParts,
  type Block,
  type ListedFact,
  type OpenFactsFilter,
} from "../lib/openFactsList";

const LINK =
  "text-primary-strong underline decoration-primary-strong/30 decoration-1 underline-offset-[3px] transition-colors hover:decoration-primary-strong";
const FIELD =
  "rounded-md border border-border bg-bg px-3 py-2 text-sm text-text disabled:opacity-60";
const HOUSEHOLDS_IN_ALL = 100;

const COUNTS: { value: OpenFactsFilter["counts"]; label: string }[] = [
  { value: "all", label: "All facts" },
  { value: "several", label: "Several answers, for some household" },
  { value: "one", label: "One answer, for every household" },
];

function Text({ text }: { text: string }) {
  return textParts(text).map((part, index) => (
    <Fragment key={index}>
      {part.href ? (
        <a href={part.href} className={LINK}>
          {part.text}
        </a>
      ) : (
        part.text
      )}
    </Fragment>
  ));
}

function Blocks({ blocks }: { blocks: Block[] }) {
  return blocks.map((block, index) =>
    typeof block === "string" ? (
      <p key={index}>
        <Text text={block} />
      </p>
    ) : (
      <ul key={index} className="list-disc space-y-1.5 pl-5">
        {block.map((item) => (
          <li key={item}>
            <Text text={item} />
          </li>
        ))}
      </ul>
    ),
  );
}

function Households({ households }: { households: string[] }) {
  if (households.length === HOUSEHOLDS_IN_ALL) return "All 100 households";
  return (
    <>
      {households.length === 1 ? "Household " : "Households "}
      {households.map((household, index) => (
        <Fragment key={household}>
          {index > 0 ? ", " : null}
          <Link
            href={householdHref(household)}
            className={`${LINK} font-[family-name:var(--font-mono)] text-[13px]`}
          >
            {household}
          </Link>
        </Fragment>
      ))}
    </>
  );
}

function Fact({ fact, hidden }: { fact: ListedFact; hidden: boolean }) {
  return (
    <article
      id={fact.slug}
      tabIndex={-1}
      hidden={hidden}
      className="scroll-mt-6 border-t border-border-subtle py-6 md:scroll-mt-28"
    >
      <h3 className="text-base font-medium leading-snug text-text">
        <a href={`#${fact.slug}`} className="hover:text-primary-strong">
          {fact.name}
        </a>
      </h3>
      <div className="mt-2 max-w-[72ch] space-y-3 text-sm leading-relaxed text-text-secondary">
        <div className="space-y-2 text-text">
          <Blocks blocks={fact.answer} />
        </div>
        <p>
          <span className="font-medium text-text">Why: </span>
          <Text text={fact.why} />
        </p>
        <p>
          <Households households={fact.households} />
        </p>
      </div>
    </article>
  );
}

const never = () => () => {};

/**
 * Goes to an entry and stays there while the browser settles. Back and Forward make
 * it restore a position of its own a moment later, measured on the list as it was.
 * Whatever the reader does next ends the hold.
 */
function goTo(target: HTMLElement) {
  const place = () => target.scrollIntoView({ behavior: "instant" });
  target.focus({ preventScroll: true });
  place();
  const hold = new AbortController();
  const { signal } = hold;
  window.addEventListener("scroll", place, { signal });
  for (const act of ["wheel", "touchstart", "pointerdown", "keydown", "popstate"]) {
    window.addEventListener(act, () => hold.abort(), { signal, passive: true });
  }
  window.setTimeout(() => hold.abort(), 400);
}

export default function OpenFactsList() {
  // The fields do nothing until the page's code runs.
  const ready = useSyncExternalStore(never, () => true, () => false);
  const [filter, setFilter] = useState<OpenFactsFilter>(NO_FILTER);
  const [unknown, setUnknown] = useState("");
  const current = useRef(filter);
  const shown = useMemo(
    () => new Set(matchingFacts(filter).map(({ slug }) => slug)),
    [filter],
  );
  const filtered = shown.size < listedFacts.length;

  // The address holds the filter and the entry to go to: on arrival, after Back or
  // Forward, and after a link on the page. The first read waits, so that the server's
  // full list hydrates first.
  const follow = useCallback(() => {
    const { pathname, search, hash } = window.location;
    const { filter: asked, unknown: missing } = filterFrom(search);
    const slug = hash.slice(1);
    // An address that names an entry shows it, whatever its filter leaves out.
    const hidden = hides(asked, slug);
    if (hidden) window.history.replaceState(null, "", pathname + hash);
    const next = hidden ? NO_FILTER : asked;
    const changed = hidden || searchFor(next) !== searchFor(current.current);
    current.current = next;
    flushSync(() => {
      setFilter(next);
      setUnknown(hidden ? "" : missing);
    });
    // On an unchanged list the browser finds the place by itself.
    const target = changed && slug ? document.getElementById(slug) : null;
    if (target) goTo(target);
  }, []);
  useEffect(() => {
    const timer = window.setTimeout(follow, 0);
    window.addEventListener("popstate", follow);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("popstate", follow);
    };
  }, [follow]);

  // The site scrolls smoothly, which takes seconds on a list this long, and Back
  // can't interrupt it.
  useEffect(() => {
    const { style } = document.documentElement;
    style.scrollBehavior = "auto";
    return () => {
      style.scrollBehavior = "";
    };
  }, []);

  const change = (update: Partial<OpenFactsFilter>) => {
    const next = { ...filter, ...update };
    current.current = next;
    setFilter(next);
    setUnknown("");
    const { pathname, hash } = window.location;
    const entry = hides(next, hash.slice(1)) ? "" : hash;
    window.history.replaceState(null, "", pathname + searchFor(next) + entry);
  };

  // A link to a fact that the filter hides has to show it first.
  const reveal = (event: MouseEvent) => {
    // Any other click opens the link elsewhere.
    if (event.button || event.metaKey || event.ctrlKey || event.shiftKey) return;
    const link = (event.target as Element).closest('a[href^="#"]');
    const hash = link?.getAttribute("href");
    if (!hash || !hides(filter, hash.slice(1))) return;
    // The browser would go there before the filter is off, so it's done here.
    event.preventDefault();
    window.history.pushState(null, "", window.location.pathname + hash);
    follow();
  };

  return (
    <div onClick={reveal} className="mx-auto max-w-7xl px-4 py-8 sm:px-6">
      <div className="max-w-[72ch] space-y-3">
        {openFactsList.about.map(({ heading, slug, text }) => (
          <details
            key={slug}
            id={slug}
            className="rounded-lg border border-border bg-card px-4 py-3"
          >
            <summary className="cursor-pointer text-sm font-medium text-text">
              {heading}
            </summary>
            <div className="mt-3 space-y-3 text-sm leading-relaxed text-text-secondary">
              <Blocks blocks={text} />
            </div>
          </details>
        ))}
      </div>

      <div className="z-30 mt-8 border-b border-border bg-void py-4 md:sticky md:top-0">
        <div className="flex flex-wrap items-center gap-3">
          <input
            type="search"
            disabled={!ready}
            value={filter.query}
            onChange={(event) => change({ query: event.target.value })}
            placeholder="Search the list"
            aria-label="Search the list"
            className={`${FIELD} w-full sm:w-64`}
          />
          <select
            disabled={!ready}
            value={filter.household}
            onChange={(event) => change({ household: event.target.value })}
            aria-label="Household"
            className={FIELD}
          >
            <option value="">All households</option>
            {listedHouseholds.map((household) => (
              <option key={household} value={household}>
                Household {household}
              </option>
            ))}
          </select>
          <select
            disabled={!ready}
            value={filter.counts}
            onChange={(event) =>
              change({ counts: event.target.value as OpenFactsFilter["counts"] })
            }
            aria-label="How many answers count"
            className={FIELD}
          >
            {COUNTS.map(({ value, label }) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
          <p className="text-sm text-text-secondary" aria-live="polite">
            {filtered
              ? `${shown.size} of ${listedFacts.length} facts`
              : `${listedFacts.length} facts`}
          </p>
          {filtered ? (
            <button
              type="button"
              onClick={() => change(NO_FILTER)}
              className={`${LINK} text-sm`}
            >
              Show all
            </button>
          ) : null}
        </div>
        {unknown ? (
          <p className="mt-3 text-sm text-text">
            There&apos;s no household {unknown} on this list, so that filter is
            off.
          </p>
        ) : null}
        {filter.household && filter.counts === "several" ? (
          <p className="mt-3 text-sm text-text-secondary">
            Several answers count for each of these in at least one household. For
            household {filter.household}, read the entry: it can be only one there.
          </p>
        ) : null}
        <noscript>
          <p className="mt-3 text-sm text-text-secondary">
            Searching and filtering need JavaScript. The whole list is below.
          </p>
        </noscript>
      </div>

      <div className="lg:grid lg:grid-cols-[15rem_minmax(0,1fr)] lg:gap-12">
        <nav
          aria-label="Subjects"
          className="hidden self-start py-6 lg:sticky lg:top-20 lg:block lg:max-h-[calc(100vh-5rem)] lg:overflow-y-auto"
        >
          <ul className="space-y-2 text-sm leading-snug">
            {openFactsList.sections.map(({ heading, slug, facts }) => {
              const count = facts.filter((fact) => shown.has(fact.slug)).length;
              return (
                <li
                  key={slug}
                  hidden={count === 0}
                  className="flex justify-between gap-3"
                >
                  <a
                    href={`#${slug}`}
                    className="text-text-secondary hover:text-primary-strong"
                  >
                    {heading}
                  </a>
                  <span className="font-[family-name:var(--font-mono)] text-[13px] text-text-muted">
                    {count}
                  </span>
                </li>
              );
            })}
          </ul>
        </nav>

        <div>
          {openFactsList.sections.map(({ heading, slug, text, facts }) => (
            <section
              key={slug}
              id={slug}
              tabIndex={-1}
              hidden={!facts.some((fact) => shown.has(fact.slug))}
              aria-labelledby={`${slug}-heading`}
              className="scroll-mt-4 pt-8 pb-4 md:scroll-mt-20"
            >
              <h2
                id={`${slug}-heading`}
                className="font-[family-name:var(--font-display)] text-2xl tracking-tight text-text"
              >
                {heading}
              </h2>
              <div className="mt-3 mb-5 max-w-[72ch] space-y-3 text-sm leading-relaxed text-text-secondary">
                <Blocks blocks={text} />
              </div>
              {facts.map((fact) => (
                <Fact
                  key={fact.slug}
                  fact={fact}
                  hidden={!shown.has(fact.slug)}
                />
              ))}
            </section>
          ))}
          {shown.size === 0 ? (
            <p className="py-10 text-sm text-text-secondary">
              No fact matches. Change a filter, or show all of them.
            </p>
          ) : null}
        </div>
      </div>
    </div>
  );
}
