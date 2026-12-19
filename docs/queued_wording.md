# Queued wording amendments

`docs/queued_wording.json` lists wording-only amendments to the US adjudication
record (`annotations/us_full_run_20260612_policyengine_4_16_1_populace/us_adjudications.json`).
A board release after `dashboard-data-20261206` applies them, or names itself in
the file's `deferred_by` with a reason. `policybench/queued_wording.py` reads the
file, `tests/test_queued_wording.py` holds the committed files and the frozen
snapshot to it, and `app/tests/queuedWording.test.ts` holds the live dashboard
asset to it.

## What the queue changes

Twelve decisions' reasoning contains a sentence whose last clause contrasts
the reference with the model:
`the class prompt_ambiguity records that the reference, not the model, is indeterminate here`.
The queue drops the contrast, so the clause reads
`the class prompt_ambiguity records that the reference is indeterminate here`.
The 2026-09-05 wave wrote the clause into eleven decisions (scenario_007, 073,
074, 079 and 084 `head_medicare_eligible`; scenario_023, 057 and 100 `snap`;
scenario_057, 064 and 067 `ssi`). The 2026-09-29 wave wrote it into one more
(scenario_023 `head_medicaid_eligible`).

The release code takes the clause from each decision's `reasoning`; no script
or template writes it. `apply_adjudications` (`policybench/adjudications.py`)
rebuilds each case note's adjudication sentence from the reasoning, and the
payload's `caseAnnotation` comes from the case note. At release 20261206 the
clause appears once in each of the twelve reasonings and case notes, and 479
times in the snapshot payload: once in each cell of those cases that carries
the case note. The payload attaches a case note only to a cell the model
missed (`policybench/analysis.py` :2546-2552). The amendments change no class,
exclusion, reference or score.

## Why a queue

A release's own wording amendments reach only the cases a new model re-opened:
`load_amendments` in `scripts/finish_ergo.py` refuses any other case. Which of
these twelve cases a release re-judges varies: release 20261203 re-judged all
twelve, and release 20261206 re-judged nine. Neither release listed the change,
so the clause has stayed published.

Between releases the record and case notes stay as the last release froze them.
`tests/test_snapshot_artifacts.py` pins their bytes to the frozen manifest, and
each release driver reads its base record from the base release's commit
(`base_adjudication_record`). So the change rides a release.

## The rule

The tests read the live pointer, `app/src/data.artifact.json`.

- While the pointer names `queued_after` (`dashboard-data-20261206`) or a release
  that `deferred_by` names, the old text may stay.
- Once it names any other release, no record reasoning, field of the
  annotation CSVs (`us_case_notes.csv`, `us_audit_row_annotations.csv`,
  `us_case_reference_explanations.csv`), snapshot payload string or live asset
  string may hold a queued old text. The amendment trail
  (`us_wording-amendments.json`) keeps each item's old text, as it does for
  every amendment. The tests
  parse both payloads, so every JSON escape decodes before the check, and they
  check every string, object keys included.
- At every release, a queued case's reasoning holds one copy of the old text,
  one copy of the new text, or neither; its case note carries the decision's
  adjudication sentence and agrees with the record on the old text; and only
  a queued case may hold a queued old text.
- The rule covers the queued texts. The rest of a case note's adjudication
  structure, such as a second adjudication block or the note of a decision
  that leaves the record, does not depend on them. The release driver treats
  it the same way for every case, queued or not: `verify_adjudications_applied`
  requires each decided case's note to hold exactly one adjudication block,
  which starts with its sentence, and an undecided case's note to hold none.
- A release that cannot apply the queue adds
  `{"release": "<its tag>", "reason": "<why>"}` to `deferred_by`. A deferral
  covers only the release it names.
- After a release applies the queue, the repository keeps the file as the
  queue's record, and the tests keep the old text from returning at every release that
  `deferred_by` does not name. `pending_amendments` gives a
  later driver only the items still pending in its base record, so a later
  release applies nothing twice.

The tests take their pending state from release 20261206's record and case
notes, which they read from git at that release's commit. A later release may drop a queued decision
or give it new reasoning without changing them.

## What the applying release's driver changes

These steps assume the release's driver starts as a copy of
`scripts/finish_ergo.py` and `scripts/freeze_ergo.py`. Line numbers are at commit `4246d121`. Merge this
queue before building that driver: the driver reads
`docs/queued_wording.json` from its working tree.

1. **Bind the queue file.** Append `Path("docs/queued_wording.json")` to the
   end of `REPOSITORY_INPUT_FILES` (`finish_ergo.py` :106-112). Finalize reads
   index 2 as the sweep timing file (`freeze_ergo.py` :589), so an insert
   would shift it. The binding refuses any edit to the queue between export
   and finalize, a reason-only edit included. `repository_input_hashes`
   refuses a missing bound file (`finish_ergo.py` :127-128), so a later
   driver drops the path if a later change deletes the queue file.
2. **Stage the pending items.** Unless the release's own tag is in
   `deferred_by`, read the base record (`base_adjudication_record`) and take
   `pending_amendments(load_queue(QUEUE), base_entries)`. Each time triage
   runs, rebuild the stage's `wording-amendments.json` from these items
   followed by the release's own amendments, so a rerun never stages an item
   twice, and name them in the stage list's `note`. The copied driver changes
   a recorded decision's reasoning only through listed amendments
   (`finish_ergo.py` :2004-2008, :2034-2056), and it replays them in list
   order, each old text exactly once in the text before it (`amend_text`,
   :1911-1921). Write any of the release's own reasoning amendments on a
   queued case against the reasoning after the queued change, and check that
   its old text occurs exactly once there. An own amendment keeps the queued
   change: its new text never brings the contrast back. Keep every pending
   item in the list: the replay and `verify_adjudication_changes` then prove
   each queued change. Export
   binds the stage file (`finish_ergo.py` :4311-4323), and the freeze requires
   that binding (`freeze_ergo.py` `verify_receipt`, :466-467). The freeze
   appends the stage list to `us_wording-amendments.json`
   (`committed_amendments`, :1182-1221), the same public trail every other
   amendment has, with a note that names the release's tag (step 6). The
   record stores only the revised reasoning: `verify_record_form`
   (`finish_ergo.py` :1736) keeps the record's keys fixed, and each decision
   keeps its `adjudicated_on` date. If the repository has a per-release
   registry of wording amendments by then (`policybench/wording_amendments.py`,
   draft PR #270), register the appended items there too.
3. **Let the loader accept them.** `load_amendments` (`finish_ergo.py`
   :1866-1908) refuses a case outside `rejudged` (:1895-1898). Accept such a
   case only when the item equals a pending queue item exactly. Triage
   (`finish_ergo.py` :3770) and the freeze (`freeze_ergo.py` :1807-1808) both
   call it.
4. **Exempt the pending case notes in the payload check.**
   `base_restoration_problems` (`finish_ergo.py` :3856-3982) holds every cell
   of a kept, undecided case to the base release, `caseAnnotation` included.
   Give it the case ids of step 2's pending items, and exempt
   `caseAnnotation`, and only that field, on those cases. The class fields
   that `decided` exempts stay held. A release that defers, and every release
   after the applying one, passes an empty set. Thread the set through
   `build_payload` (:4065) and `_build_payload_in_scratch` (:4117) to the check
   (:4205-4207), and pass it from export (:4255-4273) and from the freeze's
   `rebuild_payload` (`freeze_ergo.py` :1044-1050).
5. **Refuse at strict export on any queue problem.** Once strict export builds
   the payload, run `queue_problems` on the staged record's entries, the
   staged case notes, the parsed payload and the raw text of each staged
   annotation CSV (searched as text, so no CSV parser can drop part of a
   field), with the release's own tag as
   `pointer_tag`, and refuse on any problem. Skip the check in the `--early`
   and `--partial` rehearsals (`rehearsal` in export, :4255), which can export
   before triage stages anything (`finish_ergo.py` :5148-5151). For an item
   the stage lists, the replay and `verify_adjudication_changes` already prove
   the change (`finish_ergo.py` :1911-1921, :2034-2056). An item the driver
   leaves out of the stage passes those gates, so this check is what catches
   it, at export rather than in CI after the pointer moves.
6. **Reword the trail note.** `committed_amendments` says the appended items
   "are for cases a new model re-opened" (`freeze_ergo.py` :1213-1216). Say
   they are release `dashboard-data-<date>`'s amendments, with the release's
   own tag, and let the stage note name the queued ones. Keep the function reading only the stage list, with no call to
   `rejudged_cases` or the seed: the copied tests call it on a bare folder
   (`tests/test_freeze_adds1125.py` :528-551 and the `frozen` fixture), and
   :540-551 checks the note's "after the first N" phrase. The copied
   kept-code tests compare each listed function with the previous driver's:
   drop `load_amendments`, and `triage` if it stages the items, from `KEPT`
   (`tests/test_finish_adds1125.py` :1819), and `committed_amendments` from
   `FREEZE_KEPT` (`tests/test_freeze_adds1125.py` :455).
7. **Pin the release 20261111 test to its own commit.**
   `test_the_fable52_release_restates_the_reopened_cases_and_adds_its_waves`
   (`tests/test_adjudications.py` :2497) reads the working-tree trail
   (:2695-2697). It requires every reasoning amendment after release
   20261027's prefix to name a case Claude Fable 5.2 re-opened (:2703). It
   then replays those amendments onto release 20261027's reasoning and
   requires release 20261111's committed reasoning to equal the result
   (:2717-2721). The queued items fail both checks. Read that list with
   `_file_at(RELEASE_20261111_COMMIT, ...)`, as the release 20261027 test reads
   its own (:2426-2433).

The rest of the path needs no change. `stage_adjudications` applies a listed
reasoning amendment to any recorded decision (`finish_ergo.py` :2060-2108), and
`verify_adjudication_changes` allows it (:1959-2057). `carry_kept_wording` and
`kept_annotation_problems` rebuild a kept case's note from the staged record
(:2196-2362). The freeze's annotation rebuild follows the same path
(`freeze_ergo.py` :1127-1174).

A line for the release note: "Rewords one clause in the reasoning of twelve
decisions on ambiguous outputs, so it states what the prompt_ambiguity class
records. No score or rank changes."
