---
title: PolicyBench.org improvements scope
---

# PolicyBench.org improvements scope

A scoping document for improvements to the PolicyBench dashboard at
[policybench.org](https://policybench.org). The current site is a Next.js App
Router application under `app/` rendering a single dashboard
(`app/src/App.tsx`) with five sections — model leaderboard, scenario
explorer, failure modes, program heatmap, methodology — and separate pages
for the paper, individual models, notes and benchmark expansion. This document
lists proposed improvements by impact and notes which features visitors can
already use.

## Audiences

1. **Researchers** comparing model performance over time and across views.
2. **Practitioners** deciding whether to trust an LLM with a household
   tax/benefit question.
3. **Provider teams and benchmarking groups** auditing results for their
   own model.
4. **Press and policy commentators** referencing the headline number.

Visitors can inspect individual models, change the leaderboard weighting,
browse explanations by scenario and read the open-set warning in Methodology.
The leaderboard itself could make that warning easier to find.

## Tier 1 — high impact, ship soon

### 1.1 Open-set leakage banner and snapshot freshness indicator
**Why.** `Hero.tsx` already shows the snapshot date. Visitors who skip
Methodology may miss that anyone can see the prompts and reference outputs.

**Where.** Add a one-line open-set notice above the table in
`ModelLeaderboard.tsx` and link to Methodology.

**Effort.** Half a day.

### 1.2 Sensitivity-view selector on the leaderboard
**Why.** Visitors can filter for zero or nonzero references and choose
Household, Aggregate or Equal weighting where the data supports it.
Separate amount and binary views could help them compare rankings.

**Where.** Extend the existing selector in `ModelLeaderboard.tsx` and
the view definitions in `app/src/lib/sensitivity.ts`.

### 1.3 Uncertainty stays in the paper, not the site (decided)
**Decision.** The paper reports household-resampling 95% intervals and
rank ranges on the headline within-1% metric (see its Uncertainty section,
backed by `analysis.bootstrap_headline_cis`). The public site and leaderboard
intentionally render point estimates only. The benchmark sample — not run-to-run
model variation — is the dominant source of uncertainty, and surfacing intervals
in the tool would invite over-reading and imply a precision the interface cannot
caveat. No site change; the prior `data.json` bootstrap-interval scaffolding has
been removed.

### 1.4 Per-model deep-dive page
**Why.** The leaderboard links to `/model/[id]`, where visitors can inspect
scores, program results and the largest misses on positive references.
Provider teams could also use a comparison with the next-best model on each
output.

**Where.** Extend `app/src/app/model/[id]/page.tsx`.

## Tier 2 — meaningful impact, ship next

### 2.1 Per-output deep-dive page
**Why.** Symmetric to per-model: a researcher interested in SNAP wants
"who gets it right, who gets it wrong, on which households". Currently the
program heatmap collapses this to one cell per (variable, model).

**Where.** `app/src/app/output/[variable]/page.tsx` consuming
`programStats`, `scenarioPredictions`, and `failureModes`.

**Effort.** Two days.

### 2.2 Cross-country compare view
**Why.** The dashboard offers country views. A side-by-side comparison
would let visitors compare the same model on outputs the two countries
share, such as income tax.

**Where.** Add a country comparison to `App.tsx` or a "show country split"
toggle to `ModelLeaderboard`.

**Effort.** One to two days.

### 2.3 Cost and token usage on the leaderboard
**Why.** The leaderboard already shows estimated cost per household where
available. Practitioners may also want to compare token use and cost per
correct answer.

**Where.** Extend the cost column in `ModelLeaderboard.tsx` with token
counts and an optional score-per-dollar view.

**Effort.** Two days.

### 2.4 Scenario filtering and search
**Why.** Visitors can pick a household from a list or share a link with
a `scenario` query parameter. Filters for state, age, income range and
filing status would help them find similar households.

**Where.** Add a search/filter bar above the scenario explorer; index
scenarios on a small set of facets.

**Effort.** Two days.

### 2.5 Federal+state joint accuracy view (US)
**Why.** The paper now reports federal/state refundable credit joint
within-10% accuracy as a failure mode. The site should mirror it as a
small explainer next to the failure-mode panel: it is the cleanest
demonstration of the "marginal accuracy hides joint errors" pattern.

**Where.** `FailureModes.tsx` — add a third sub-section.

**Effort.** Half a day.

## Tier 3 — useful, ship when bandwidth allows

### 3.1 Explanation browsing
The scenario explorer shows explanations for individual cells. A "show
all explanations" mode could display them alongside the numeric answers
for comparison across models.

### 3.2 Citation snippet widget
A small `Cite` button in the hero that copies a BibTeX entry for the
current snapshot.

### 3.3 Programmatic data download buttons
`Download CSV / JSON` next to the leaderboard, scenario explorer, and
heatmap. The data is in `data.json` already; the buttons just expose it.

### 3.4 Snapshot history and changelog
A `/changes` page listing prior snapshots, ranking diffs, and any
methodology changes between them. Even a minimal version (table of dates
+ commit links) would help track movement over time.

### 3.5 RSS/Atom feed of leaderboard updates
For audience 1: a feed item per snapshot freeze.

### 3.6 Reasoning vs non-reasoning slice
Two of the listed Grok and Gemini variants are "reasoning" or "fast/non-
reasoning". A toggle that groups by reasoning configuration would make
the on-vs-off effect visible.

### 3.7 Mobile leaderboard polish
On phones the leaderboard already shows compact cards with each model's
rank, name, cost and score. Visitors could tap a card to see more metrics.

## Tier 4 — speculative or larger investments

### 4.1 Held-out protected leaderboard
The biggest credibility limitation is open-set status. A held-out
evaluation set (rotating monthly, prompts not in training corpora) would
allow a separate "Protected" rank tab. Requires policy decisions on
release cadence and a separate ingestion flow; not just a frontend
change.

### 4.2 Live evaluation against new models
A "Run my model" submission flow with a sandboxed evaluation pipeline.
Operationally complex (sandboxed inference, cost accounting, abuse
controls) but the most common ask from audience 3.

### 4.3 Country expansion previews
PolicyEngine supports Canada and Israel. A "preview" tab listing the
intended next country tracks signals roadmap to audience 1.

### 4.4 Embedded reform-scenario explorer
Today the benchmark scores baseline households. A reform-aware variant
("What does each model think a 10% SNAP boost does to this household?")
tests the marginal-effect ability the discussion section flags as future
work.

## Out-of-scope or reject

- **Branded scoreboards per provider.** The site is policy-neutral; per-
  provider marketing pages drift from that.
- **Anything that changes the canonical numbers post-snapshot.** Live
  re-runs against the same models would invalidate the manuscript
  reference. Live evaluation must target a separate held-out set.
- **Login or accounts.** The site's value is open access; auth is a
  cost without a clear win.

## Suggested first PR

Add the open-set notice from **1.1** next to the leaderboard and link to
the explanation in Methodology. Keep the existing weighting controls and
leave bootstrap intervals in the paper, as agreed in **1.3**.
