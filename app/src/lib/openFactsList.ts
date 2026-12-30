/**
 * The list of the facts that prompts leave open, as the /ambiguities page shows it.
 * Every word comes from docs/open_facts.json: scripts/make_open_facts.py writes
 * src/openFacts.json from it, beside the paper's appendix and the page on GitHub.
 */

import source from "../openFacts.json";

/** A paragraph, or a list of its bullets. */
export type Block = string | string[];

export interface ListedFact {
  slug: string;
  name: string;
  /** Whether several answers count, in at least one household, or one does. */
  counts: "several" | "one";
  answer: Block[];
  why: string;
  households: string[];
}

export interface OpenFactsList {
  title: string;
  introduction: Block[];
  about: { heading: string; slug: string; text: Block[] }[];
  sections: {
    heading: string;
    slug: string;
    text: Block[];
    facts: ListedFact[];
  }[];
}

export const OPEN_FACTS_PATH = "/ambiguities";

export const openFactsList = source as OpenFactsList;

export const listedFacts = openFactsList.sections.flatMap(({ facts }) => facts);

/** Every household that the list names, in order. */
export const listedHouseholds = [
  ...new Set(listedFacts.flatMap(({ households }) => households)),
].sort();

/** The list, filtered to one household, by the number that the list uses. */
export function openFactsHref(scenarioId: string): string {
  return `${OPEN_FACTS_PATH}?household=${scenarioId.replace(/^scenario_/, "")}`;
}

export function householdHref(household: string): string {
  return `/?country=us&scenario=scenario_${household}#scenarios`;
}

const LINK = /\[([^\]]+)\]\(([^)]+)\)/g;

/** A text's plain parts and its links, the only Markdown that the list uses. */
export function textParts(text: string): { text: string; href?: string }[] {
  const parts: { text: string; href?: string }[] = [];
  let end = 0;
  for (const link of text.matchAll(LINK)) {
    if (link.index > end) parts.push({ text: text.slice(end, link.index) });
    parts.push({ text: link[1], href: link[2] });
    end = link.index + link[0].length;
  }
  if (end < text.length) parts.push({ text: text.slice(end) });
  return parts;
}

function plain(text: string): string {
  return textParts(text)
    .map((part) => part.text)
    .join("")
    .toLowerCase();
}

const searched = new Map(
  openFactsList.sections.flatMap(({ heading, facts }) =>
    facts.map((fact) => [
      fact.slug,
      [heading, fact.name, ...fact.answer.flat(), fact.why, ...fact.households]
        .map(plain)
        .join(" "),
    ]),
  ),
);

export interface OpenFactsFilter {
  /** Words that a fact's subject, name, text or household numbers all hold. */
  query: string;
  counts: "all" | ListedFact["counts"];
  /** A household's number, or "" for all of them. */
  household: string;
}

export const NO_FILTER: OpenFactsFilter = {
  query: "",
  counts: "all",
  household: "",
};

export function matchingFacts(filter: OpenFactsFilter): ListedFact[] {
  const words = filter.query.toLowerCase().split(/\s+/).filter(Boolean);
  return listedFacts.filter(
    (fact) =>
      (filter.counts === "all" || fact.counts === filter.counts) &&
      (!filter.household || fact.households.includes(filter.household)) &&
      words.every((word) => searched.get(fact.slug)!.includes(word)),
  );
}
