# Rewritten reference explanations

On policybench.org, each question comes with a short explanation of its reference
answer. In release `dashboard-data-20261229`, 1,730 of the 1,984 explanations came from
earlier releases. On December 29, 2026 we replaced all of these on the site. No answer
changed.

## Why

GPT-6.3 Astra read the 1,730 older texts and listed mistakes in 840 of them. The answers
were right, but the reasons often weren't. Some texts blamed income when a child was
simply too old for a program, and some gave amounts that PolicyEngine doesn't calculate
for that household.

## How we wrote the new ones

A script writes most of the new texts from the values that PolicyEngine calculated for
this release (`policyengine-us` 2.276.19). Claude Opus 5.6 wrote the script, and wrote
78 texts by hand where the script had no rule that fits. GPT-6.3 Astra then read all 1,730
beside PolicyEngine's values, and we fixed what it found.

PolicyEngine takes its own estimate of a Medicare Part B premium off some incomes. The
questions don't list such a premium, so the texts leave it out. None of these answers depends on it.

SNAP's standard deduction rises by a few dollars in October 2026. The texts use the
earlier amount for the whole year, as the reference does. Every household that they call
over the income limit stays over it with the new one.

The other 254 explanations were written for this release.

## What stays the same

- **Answers and scores:** the reference answers, the other accepted answers and every
  model's score are as published.
- **The published texts:** the data release and the
  [annotations folder](../../annotations/us_full_run_20260612_policyengine_4_16_1_populace/us_case_reference_explanations.csv)
  keep the older explanations. The AI judge had these when it wrote its notes on wrong
  answers, and [a separate page](judge_note_errata/README.md) lists the corrections to
  those notes.

[rewrittenExplanations.json](../../app/src/rewrittenExplanations.json) holds the new
texts, each with the sha256 of the text that it replaces. The site's build puts them in
place, and stops if a new text is missing or changed, or if a published text isn't the
expected one.
