# GPT-6.3 Astra on the corrected board

One direct OpenAI Responses API run joins the 58 December 6 models. All
59 retain every prediction, including misses on excluded outputs. A change
to a model's reported score reflects the common reference and denominator
changes. No model answered the benchmark again.

## Decisions and release identity

Max authorized publication on the gates in d3310 and d3413, and this
run and release in d4061 on December 11. The board run cap is $15 and
the cap on all Astra spend is $25. The original contract and eleven
checks below still apply.

| Ruling | Authority | Effect |
|---|---|---|
| d4067 | Max, December 12 at 10:26 UTC, `561cce56` | Accept the Wisconsin Form 1 table corrections in 064 and 091 under #11879. Both values are now excluded. |
| d4254 | Max, December 16, `5a3402ee` | Score 095 New Jersey refundable credits at $265.60 under #10525. |
| d4418 | Max, December 18, `3becd14d` | “yes new pb releases always use the latest pe version!” Score Louisiana 077 SNAP at $288 under #11908. Exclude the 91 ruled r5f outputs plus both 102 NC Medicaid flags. |

PR #329 published the base at `4246d1217d4a58cdf409789c03567c9a30a80fdd`.
Decode the run's committed `data.json.gz` and wrap it in `countries.us` using
default `json.dumps`. The resulting 156,632,682 bytes hash to
`b23b720c33b684a8c09060568396c9f022ae3a460a87ff30ca987bd9aa6d801b`.

The base tag is `dashboard-data-20261206`. The December 12 and 17 builds
were unpublished. [The new audit](../../reference_audit/2026-12-18-engine-upgrade/)
appends exactly one seventh revision to the published sidecar. The hub reads
PyPI, writes the selected version to draft actions and pins the wheel in the
project and lock. The driver derives its engine from those actions. It
refuses missing final pins. The spec's `dashboard-data-20261218` is a
candidate. Verify availability, set the real snapshot date and written days
and commit the spec before strict export.

077 and 095 were both $0 in the published build. Exactly one value changed
since the December 17 engine grid, 077. The corrected NJ phase-in and
phase-out are **$298.49 and $338.66**. The childless credit is 40% of the
$664 maximum, stored as `265.6000061035156`. The new audit retains the
18 historical rechecks above tolerance. Three more historical decision
values differ by at most $1. The full grid comparison stops on any
unexpected movement, including a one-cent difference.

## Keys and scores

The importer reproduces the pinned sweep and reads separately ruled
additions. It preserves the two scoped keeps and all overlapping readings.
The first ruled reading is primary unless the key has an explicit override.
Both 102 alternatives are 1.0 under NCGS 108A-66.1. Idaho 007 also carries
#196's SSDI duration and Medicare Part B evidence. For Ohio 025 the
December 18 ruling (d4418) supersedes the October 13 keep (d1252).
The prompt leaves open whether two premiums are separate and whether
over-the-counter costs count as medical expenses. Counting the premiums
separately gives the primary alternative of $1,737.86.
The held $1,916.61 and the registry stay fixed. Virginia 039 stays
scored. California 022 now drops on employee expenses ($2,462.21).
The same reading also touches 005, already excluded. The table reading
for 022 lacks authority (d4425 open). R5f has no drops supported only
by unruled mechanisms. Those would stay scored and appear in `held_drops`.

Keep all 50 earlier decisions byte-for-byte in content and order. Insert the
approved records before the final 023 Medicaid entry. The action ledger
separates four approved changes, zero regenerations and all ruled exclusions.
It can record both the two changed Wisconsin amounts and their exclusion.
Retain the 117,056 prediction rows, even when the scoring universe shrinks.

| Independent December 18 calculation | 022 scored | 022 excluded |
|---|---:|---:|
| New exclusions | 92 | 93 |
| Total exclusions | 142 | 143 |
| Scored outputs per model | 1,842 | 1,841 |
| Scored pairs | 108,678 | 108,619 |
| Gemini 4 Hydrogen | 98.1151% | 98.1761% |
| GPT-6 Sol | 98.1035% | 98.1819% |
| GPT-6.2 Astra | 97.8961% | 97.9746% |
| GPT-6.3 Astra | 97.8225% | 97.9009% |

Restore the December 6 references and exclusions in scratch. Recover all
58 incumbent statistics and keep the Fable usage exception. Reconstruct
the corrected key from those inputs and approved decisions. For each
household split each group weight across the concrete outputs still scored,
renormalize across remaining groups, then average households equally.
Compare the direct rates, program statistics, heatmaps, failures, counts,
thresholds, parsing, usage and costs. Compare the top four to the applicable
column. Each table is keyed by the SHA-256 of the sorted new exclusion
pairs encoded as compact JSON. An unknown set stops verification until
an independent ranking for that exact digest is supplied.

## Evidence and continuation

Only a fresh, verified copy of v2 may be installed. The stage receipts
protect predictions, provenance, inherited input pins and all previous
reference bytes. Keep v1, v2 and every spent run read-only. No further
judging is authorized. Use the [review procedure](resolutions.md) for
the superseded prompts and historical judgments. Account for 584 carried
judgments, 96 retained Astra judgments and two independently reviewed
developer resolutions. The 077 misses rise from 5 to 59 and the 095
misses from 10 to 59. Kimi's blank 095 remains a parse failure.

Of the 93 additions, 89 have substantive verdicts. Preserve
their judgment fields. Ten replace scored adjudications and carry the
whole earlier decision. Apply the existing judge restatement script first
for cases Astra reopened. The four other decisions bind the v2 grids
and current exclusion records. 072 state credits, 073 federal tax and
102 spouse Medicaid are all correct. 074 federal tax has 58 correct
answers and one Kimi parse failure. Recompute these grids from all 236
rows and require disjoint, complete exclusion coverage. Keep 045 and
067 federal tax scored as model errors. Exclude 082 federal tax.
Preserve all ten earlier waves and store the new cumulative evidence
in this audit. Developer resolutions stay separate from judge provenance.

To reproduce `seed_digest.csv` from the base commit, index `docs/ergo/seed_digest.csv`
by case ID and overlay the prompt and verdict hashes of every entry in
`docs/ergo/judge_provenance.json`. Serialize with `seed_digest_text` in case order.
The 175 verdicts replace 174 of 681 cases and add one. The 682-case digest hashes
to `2023cc56097f2a64af76950807ef82c93e7fd19528d328e0c727fca3c08dfd6d`.
The lead still needs the full December 6 audit directory for `--audit-seed` and
`results/local/unified_audit/grounding.csv` for `--grounding`, SHA-256
`b1e4a9bc74d762f410524a147efcda7d705c3afcfa3dc27f720fa60c54a7b55c`.

## Run evidence

Use `--runs-root results/local`. Keep `gpt63-runs/astra/` read-only. The
supervisor log sits beside `run/`. The spec records the evidence sources,
token counts, price schedule and expected results. `run_gates.json` binds the
manifest, spec block, state, predictions, log and household files. Gate 10
appears under `caps.d4061`.

| Gate | Evidence checked |
| --- | --- |
| 1. Supervisor | One start, clean head `84f4f47c24bdb11b0e847f1876bc3494a43cc313` at both ends, two workers, $15 budget, 100/100 complete, exit 0 |
| 2. Spend | State $5.8921, ledger $5.892142, prediction costs agree within $0.000001 |
| 3. Ledger | 100 initial live calls, unique call keys, zero repairs and zero response replays |
| 4. Identity | 100 distinct response IDs, direct `gpt-6.3-astra` on every row, zero errors or estimates |
| 5. Transport | Forced tool, strict schema, no text beside calls, values and explanations match |
| 6. Responses | Zero missing payloads |
| 7. Budgets | 16,384 initial tokens, 128,000 ceiling, zero escalations and zero blanks |
| 8. Sidecars | Manifest, scenario hashes, programs, response contract and direct version 3 treatment match |
| 9. Pricing | All 100 calls priced, $8 input, $40 output, $0.40 cache reads and $10 writes per million tokens |
| 10. Cap | $5.892142 plus $1.36 probe bound and $0.0944 smoke gives at most $7.346542 of $25 |
| 11. Predictions | All 1,984 rows match household files in manifest order, with no repair artifacts |

Gate 4 requires exactly one successful call per household. This is stricter
than both Ergo and adds1125. This release accepts no repairs, escalations or
provider errors, so the spec's `repairs`, `escalations` and
`provider_errors_without_model` can pass only at zero.

The copy has no probe ledger. The owner's onboarding record supplies the
probe bound and smoke cost. Gate 10 computes $7.346542 from the repriced
ledger and those two amounts. There is no independent spend reading for
this direct OpenAI run, so `verified_bound_usd` is `null`. Cache reads and
writes in the provider's input token accounting are billable. Replaying a
saved response would fail gate 3.

## Build and publication gates

Independently review the evidence, fresh engine comparisons, all four
narratives against their traces, pins, corrections and final ranking. The
strict #196 sweep uses the audited reform and state-only adapter. Stop for
a new owner card on any unexpected scored move. Bind all 15 release pins
and the separate v2 evidence hash. Verify the first publication check
against the installed audit. Repeat it against the frozen snapshot on
publication day, refreshing only the timing pin. Keep the strict export
receipt for finalization. Preserve #417's paper rendering checks.

## After the freeze

Once the snapshot is the new board, undo the temporary test changes.

- In `tests/test_disclosures.py`, hard-code `OCTOBER_TIMING` to the
  `verification/sweep_timing.json` under
  `reference_audit/2026-12-18-engine-upgrade`.
- In `tests/test_paper_results.py`, replace the tag branch in
  `test_frozen_roster_has_display_names_and_release_dates` with
  `assert len(roster) == 59` and check the display names against that roster.
- In the same file, remove the `OCTOBER_UPGRADE_AUDIT` patch and its comment
  from `_with_timing`. Keep the `OCTOBER_SWEEP_TIMING` patch for the test file.
