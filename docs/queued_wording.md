# Queued wording amendments

`docs/queued_wording.json` lists wording-only amendments to the US adjudication
record (`annotations/us_full_run_20260612_policyengine_4_16_1_populace/us_adjudications.json`)
that the first board release after `dashboard-data-20261206` applies.
`policybench/queued_wording.py` reads the file, and `tests/test_queued_wording.py`
holds each release to it.

## What is queued

Twelve decisions' reasoning contains this sentence:

> Judge diagnoses are retained as description; the class prompt_ambiguity records that the reference, not the model, is indeterminate here.

The queue changes "the reference, not the model, is indeterminate here" to "the
reference is indeterminate here" in each of them. The 2026-09-05 wave wrote the
sentence into eleven decisions (scenario_007, 073, 074, 079 and 084
`head_medicare_eligible`; scenario_023, 057 and 100 `snap`; scenario_057, 064
and 067 `ssi`). The 2026-09-29 wave wrote it into one more (scenario_023
`head_medicaid_eligible`). Release dashboard-data-20261027's fourth review
proposed the new wording.

No script or template writes the sentence. Each decision's `reasoning` is its only
source. `apply_adjudications` (`policybench/adjudications.py`) rebuilds each
case note's adjudication sentence from the reasoning, and the payload's
`caseAnnotation` comes from the case note. At release 20261206 the sentence
appears once in each of the twelve reasonings and case notes, and 479 times in
the snapshot payload (once per model cell in those cases). The amendments
change no class, exclusion, reference or score.

## Why a queue

A release's own wording amendments reach only the cases a new model re-opened:
`load_amendments` in `scripts/finish_ergo.py` refuses any other case. A release
re-judges some of these twelve cases and not others: release 20261203
re-judged all twelve, and release 20261206 re-judged nine. Neither release
listed the change, so the sentence has stayed published.

Between releases the record and case notes stay as the last release froze them.
`tests/test_snapshot_artifacts.py` pins their bytes to the frozen manifest, and
each release driver reads its base record from the base release's commit
(`base_adjudication_record`). So the change rides a release.

## The rule

`tests/test_queued_wording.py` reads the live pointer, `app/src/data.artifact.json`.

- While the pointer names `queued_after` (`dashboard-data-20261206`) or a release
  listed in `deferred_by`, the old text may stay.
- Once it names any other release, no record reasoning, case note or snapshot
  payload cell may hold a queued old text.
- A release that cannot apply the queue adds
  `{"release": "<its tag>", "reason": "<why>"}` to `deferred_by`. A deferral
  covers only the release it names.
- After a release applies the queue, the file stays as the record of what was
  queued, and the test keeps the old text from returning.
  `pending_amendments` gives a later driver only the items still pending in its
  base record, so a later release applies nothing twice.

## What the applying release's driver changes

These steps are for a driver copied from `scripts/finish_ergo.py` and
`scripts/freeze_ergo.py`. Line numbers are at commit `4246d121`.

1. **Stage the pending items.** Read the base record
   (`base_adjudication_record`) and take
   `pending_amendments(load_queue(QUEUE), base_entries)`. Append them to the
   stage's `wording-amendments.json` after the release's own amendments, and
   name them in the stage list's `note`. Export binds the stage file
   (`freeze_ergo.py` `verify_receipt`, :466-467). The freeze appends it to
   `us_wording-amendments.json` (`committed_amendments`, :1182-1221), which
   gives the change the same public trail as every other amendment.
2. **Let the loader accept them.** `load_amendments` (`finish_ergo.py`
   :1866-1908) refuses a case outside `rejudged` (:1895-1898). Accept a case
   outside `rejudged` only when the item equals a pending queue item exactly.
   Triage (`finish_ergo.py` :3770) and the freeze (`freeze_ergo.py`
   :1807-1808) both call it.
3. **Exempt the twelve case notes in the payload check.**
   `base_restoration_problems` (`finish_ergo.py` :3856-3982) holds every cell
   of a kept, undecided case to the base release, `caseAnnotation` included.
   Exempt `caseAnnotation`, and only that field, on the queued cases the
   release did not re-judge. The class fields that `decided` exempts stay held.
   Pass the same set from export and from the freeze's `rebuild_payload`
   (`freeze_ergo.py` :1048-1056).
4. **Reword the trail note.** `committed_amendments` says the appended items
   "are for cases a new model re-opened". Say that the last twelve apply this
   queue whether or not the release re-judged the case.
5. **Update the test that reads the working-tree trail.**
   `tests/test_adjudications.py` :2689-2703 requires each reasoning amendment
   after release 20261027's prefix to be on a case Claude Fable 5.2 re-opened.
   Read that list from release 20261111's commit instead of the working tree.

The rest of the path needs no change. `stage_adjudications` applies a listed
reasoning amendment to any recorded decision (`finish_ergo.py` :2060-2108), and
`verify_adjudication_changes` allows it (:1959-2057). `carry_kept_wording` and
`kept_annotation_problems` rebuild a kept case's note from the staged record
(:2196-2362). The freeze's annotation rebuild follows the same path
(`freeze_ergo.py` :1127-1174).

A line for the release note: "Rewords one sentence in the reasoning of twelve
decisions on ambiguous outputs, so it states what the prompt_ambiguity class
records. No score or rank changes."
