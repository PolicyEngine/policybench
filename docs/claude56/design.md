# Claude Opus 5.6 and Claude Sonnet 5.6 board release

This release adds two models to the board, moves the US answer key to the newest
`policyengine-us`, and takes some answers out of the score. `release.json` holds the
tag, the day, the engine, the audit folder and the base release; `spec.json` holds
what people decide. No script types any of them.

## What stops the release

- **A scored answer moves.** If the new engine changes any scored answer by more than a
  cent, or flips a yes/no answer, the build stops. Only the `corrected` list in the
  audit folder's `rulings.json` can say what the answer should be. It gives the old
  value, the new one, whether the engine gives the new one, gives it only from the whole
  dollars in the question, or gives another, and what the new one rests on. The scripts
  work that source out from five amounts, and stop where the file says another. The new
  value may be the old one, where the engine now gives another. Every other scored answer
  gets the value that was approved, to the last digit: `first_sweep` in `rulings.json` names the sweep those
  values come from, and another sweep's file or digits stop the build.
- **The drops aren't the approved ones.** The audit folder's `rulings.json` binds the
  approved list by its sha256. A missing, extra, repeated, stale or swapped drop stops
  the build, whatever its reason. An earlier drop goes back in the score only where
  `returned` names it.
- **The rulings aren't the approved ones.** `release.json` holds the sha256 of the
  `rulings.json` that the outside reader approved, and any other file stops the build and
  the driver. No script can tell who set that sha256. Before publishing, compare it with
  the one in the reader's report (the audit folder's `README.md`, step 5).
- **No question has several answers.** `reference_readings.json` has to list at least one
  household. An empty list stops every step before it writes.
- **A score can't be counted twice.** Every score, output count and cell is worked out
  from the saved answers by PolicyBench's own rule and again by
  `policybench/recount.py`, which imports none of that code. That takes the place of the
  table of top scores an earlier release's script had typed into it
  (`require_score_table`).
- **An earlier model changes for another reason.** With the base release's key put
  back, every earlier model's figures must be the base release's byte for byte. With
  this release's key, each earlier answer earns what it earns against the new key, and
  the driver works that out for itself. Nothing else in an earlier model's row may
  change. There is no list of changed answers to fill in: the key's rulings are the
  approval.
- **An engine defect may be back.** The audit folder's
  `evidence/pe<engine>_defect_check.json` has to show, on this build, that the defects
  behind earlier drops are still fixed.
- **A text is missing or made up.** No file a release reads may hold `[LEAD: ` (a text
  still to be written) or `STAND-IN` (a source made up for a rehearsal).

An earlier release's scripts refused a stage that recorded an exclusion install of its
own (`exclusions_installed`). No step here writes that record, so only the freeze still
checks for it.

While `release.json` says `"rehearsal": true`, its facts are stand-ins. `prepare` then
needs `--rehearsal`, the scripts read the working tree in place of the last commit, and
nothing can be frozen.

## Before the first command

1. Set `release.json`, all but `rulings_sha256`, which waits for the approved rulings
   (step 5 of the audit folder's `README.md`). Pin its engine in `pyproject.toml` and
   `uv.lock`. Then run
   `uv sync --locked --extra dev --extra docs`; the paper's render needs `docs`.
2. Build the key with the steps in the audit folder's `README.md`. Its last command
   takes the texts in `spec.json`'s `wording`, so write those first.
3. Fill in the rest of `spec.json`:

| Key | What goes in it |
| --- | --- |
| `rulings` | The engine rule, and the ruling behind each spending cap |
| `runs`, `caps` | What the run gates expect of each run, and each cap. Its `verified_bound_usd`, the most the calls can have cost, must equal the one in `RULING_CAPS` in `scripts/run_gates_claude56.py` |
| `ruled_exclusions` | The path of the audit folder's `rulings.json` |
| `ruled_decided_on` | The day of the last ruling behind the drops, in UTC |
| `ruled_adjudications_written_on` | The day the drops' decisions are written: `adjudicate`'s day or earlier, and no earlier than any verdict they name |
| `restated_adjudications` | Each drop that replaces a decision an earlier release recorded, as `scenario_id` and `variable` |
| `wording` | Each published explanation this release corrects, whether or not the answer is dropped: the output, `old_sha256` (the sha256 of the text it replaces), `new`, `reason` and, on a yes/no output, `states`: the side the new text takes, 0 or 1. The two known to be wrong, `KNOWN_CORRECTIONS` in `scripts/finish_claude56.py`, must both be there |
| `resolutions`, `triage_*` | Empty until a step asks for them |

4. Have the outside reader approve `rulings.json`, and the texts and lists that no
   other approved file names. `$PY $DRIVER --step review-files --packet "$PACKET"` puts them into the reader's
   folder. When the report approves them, copy it and the folder's list into the audit
   folder, and name the folder and the job in `REVIEWED.json` there (its `README.md`,
   step 5). Every step below stops where one of them has changed since.

## Commands

Run them from the repository root on the release branch, in this order. `SEED` is the
base release's stage, `GROUNDING` is the grounding file every judged case was rendered
with, and `AUDIT` is the audit folder. Set `OPENBLAS_NUM_THREADS=1`, and keep paid API
keys out of the environment.

`RUNS` holds the finished runs at the paths in `spec.json`'s run blocks:
`claude56-runs/<slug>/` with `run/` and `supervisor.log` side by side. A supervised run's
own folder already looks like that, so link each one there and leave the run where it is.
Git ignores everything under `results/`. The stage has to stay outside `RUNS`.

```bash
PY=.venv/bin/python
STAGE=results/local/claude56-stage
DRIVER=scripts/finish_claude56.py
RUNS=results/local/claude56-board
mkdir -p $RUNS/claude56-runs
ln -sfn "$OPUS_RUN" $RUNS/claude56-runs/opus        # full paths to the two
ln -sfn "$SONNET_RUN" $RUNS/claude56-runs/sonnet    # supervised folders
```

1. **Check the runs and pin their files.** Commit everything from the list above first.
   Then commit `run_gates.json` before `pin-inputs`, and `input_pins.json` after it.

   ```bash
   $PY $DRIVER --step run-gates --runs-root "$RUNS"
   $PY $DRIVER --step pin-inputs --runs-root "$RUNS"
   ```

2. **Check that the engine is still the newest.** If there is a newer one, add
   `--check-venv` with an environment that holds it, here and in step 10. Commit the
   audit folder with the record this writes; `prepare` and every later step read it.

   ```bash
   $PY $AUDIT/scripts/sweep_timing.py check \
     --build $AUDIT/reference-build --snapshot $AUDIT/reference-build
   ```

3. **Check the seed and prepare the stage.** `bind-seed` writes nothing. `prepare`
   takes a new stage folder each time. The grounding file gives the judge the engine's
   figures behind each published reference. `prepare` leaves its row out for every
   output this release corrects, returns or gives several answers, since those figures
   may argue for another value. Step 4 says which of those cases are judged again.
   `stage.json` lists them all as `ungrounded_cases`, and the file itself stays as it
   was.

   ```bash
   $PY $DRIVER --step bind-seed --audit-seed "$SEED/audit" --grounding "$GROUNDING"
   $PY $DRIVER --step prepare --runs-root "$RUNS" --stage-dir $STAGE \
     --audit-seed "$SEED/audit" --grounding "$GROUNDING"
   ```

4. **Install the key and the corrected explanations.** A case a model missed is judged
   again if its prompt changed: a new explanation, or a value whose move shows in two
   decimals. It is always judged again if this release corrects its output, returns it
   or gives it several answers. A case nobody misses any more is settled, and needs no
   verdict. The step checks the whole key first and installs nothing if a check fails.
   If a scored answer moved and no ruling corrects it, add it to `corrected` in
   `rulings.json`, build the key again (the audit folder's `README.md`), commit, and
   start again from step 2.

   ```bash
   $PY $DRIVER --step install-references --stage-dir $STAGE --grounding "$GROUNDING"
   ```

5. **Judge the open cases.** `pending.json` in the stage lists them. The step judges one
   case at a time through `scripts/run_audit_claude.sh`, whose header explains the login
   it needs. The step first builds every prompt again from the pinned files. It sets the
   judge's model and effort itself, and takes only `AUDIT_ACCOUNT` and
   `AUDIT_CLAUDE_BIN` from the environment. If it stops, the verdicts it finished stay;
   run it again. It stops at the first judge that read another system prompt than the
   approved one (`JUDGE_SYSTEM_SHA256` in the driver). Claude Code writes that prompt.
   Read the new one in the case's transcript. If it asks nothing more of a judge, put its
   sha256 in the driver, commit, and run the step again.

   ```bash
   $PY $DRIVER --step judge --stage-dir $STAGE
   ```

6. **Record the judge.** Commit `judge_provenance.json`.

   ```bash
   $PY $DRIVER --step provenance --stage-dir $STAGE
   ```

7. **Write the decisions, then triage.** Each can run again after an edit of
   `spec.json`.

   ```bash
   $PY $DRIVER --step adjudicate --stage-dir $STAGE --audit-seed "$SEED/audit"
   $PY $DRIVER --step triage --stage-dir $STAGE
   ```

8. **Export.** Commit `spec.json` first: `export` reads it as committed. Any later step
   but `export` withdraws the stage's `release-ready.json`, so export last.

   ```bash
   $PY $DRIVER --step export --stage-dir $STAGE
   ```

9. **Freeze.** Commit everything first: the freeze writes only to a checkout with
   nothing uncommitted. Then commit what it writes, because the dating step reads the
   record as committed.

   ```bash
   $PY scripts/freeze_claude56.py --stage-dir $STAGE --dry-run
   $PY scripts/freeze_claude56.py --stage-dir $STAGE
   ```

10. **Date the verdicts and check the engine again.** The check has to read PyPI on or
    after `snapshot_date`. Commit what both steps write: `--finalize` takes the audit
    folder only as committed, and it needs this check's record there.

    ```bash
    $PY scripts/date_claude56_judge_verdicts.py --stage-dir $STAGE
    $PY $AUDIT/scripts/sweep_timing.py check --build $AUDIT/reference-build
    ```

11. **Render the paper, pin it and finalize.** Make any edit to the paper's text before
    the render. The paper gives the time of step 10's check, so after another check,
    commit its record and start this step again. `--finalize` writes only to the stage.

    ```bash
    $PY paper/render_paper.py
    $PY scripts/freeze_snapshot.py --rendered-only
    $PY scripts/freeze_claude56.py --stage-dir $STAGE --finalize
    ```

## If judging runs past midnight UTC

A drop's verdict may not be dated after `ruled_adjudications_written_on`, nor that day
after `snapshot_date`. If a verdict lands on a later UTC day, move `release_tag`,
`snapshot_date` and `ruled_adjudications_written_on` to it, commit `release.json` and
`spec.json`, and run `adjudicate`, `triage` and `export` again. The stage, its verdicts
and the key all stay.

## What `adjudicate` writes

It rebuilds the whole record from the base release's, so nothing an earlier try wrote
stays in it:

- A decision on a case a new model re-opened stands. Its entry names the new verdict and
  keeps the one it replaced. The stage's `restated-adjudications.json` lists both.
- If the new verdict questions the key and the output is still scored, the case is open
  until a resolution answers that verdict, whatever the decision said before. The entry
  keeps the decision and its basis word for word, and lists the answer under
  `reference_answers`. The same verdict needs no second answer.
- If the output is dropped, by this release's ruling or an earlier one, the drop answers
  the verdict.
- A drop some model missed gets a decision, with the judge's verdict.
- A drop no model missed gets an evidence entry in place of a verdict. The entry says
  that every answer given counts as right, and names the models that gave none.
- A drop that no model had missed until now moves to the judge, and keeps its first
  decision and that decision's day.

## When a step asks for a decision

| The step says | What to do |
| --- | --- |
| `a new verdict says the key may be wrong on a case that is already decided` | Read the verdict. If the key stands, add an item to `resolutions`: the output, `verdict_sha256` (the step prints it), `"reference_verdict": "affirmed"`, `reference_basis` and `resolved_on`. A resolution can say nothing else. If the key is wrong, the answer needs a ruling to drop it, and the key has to be built again. |
| `must name the drops that replace a recorded decision` | Paste the list it prints into `restated_adjudications`. |
| `triage required on` | Read `reference-flags.csv` and `unresolved-rows.csv` in the stage. Write each decision in `triage_adjudications`, with `triage_decided_on` and `triage_adjudications_written_on`. |
| `moves scored answers by more than a cent and no ruling corrects them` | Read each answer it prints, with its old and new value. Have a ruling say which value is right. Put it in `corrected` in the audit folder's `rulings.json`: the engine's new value, the law's, or the published one where the law gives it. A question nobody can settle needs a drop, or several accepted answers. Then build the key again and prepare a new stage. |
| `own value, another new one` | An item in `corrected` is wrong or unfinished. `old` has to be the published value. `new` has to differ from it, or equal it with an `engine_value` that is another amount. `source` has to be the one that the item's amounts give. `cause`, `basis` and `authorities` have to be written, and only a whole-dollar item has the cause `the question's whole dollars`. |
| `only the cents set the reference` | The calculation behind the accepted answers gives the engine's number with the cents and the reference without them, and the engine doesn't. So nobody can say where the reference comes from. Read the household's runs. |
| `run every reading again on that`, `accepted_answers_check.json` | The accepted answers were worked out with another engine than `release.json`'s. Run every reading behind them again on the release's engine, and have `compare_engines.py` write that file from its results and the lock's (the audit folder's `README.md`, step 5). If one moved, the accepted answers have to be worked out again. |
| `another lock counts`, `the lock names`, `own sweep of the references` | The accepted answers, or the sweep given for the engine behind them, belong to another lock than the one that `locked_lists.json` in the audit folder names. Take the lists of the lock that counts. If there is a newer lock, put it in that file first. |
| `a lock that no longer counts`, `names no outside review of the lock` | `locked_lists.json` names lists that a correction replaced, or a lock that no outside reader has approved. Put the lock that counts there, with the reader's job on it. |
| `the receipt of` | The sweep given for the engine behind the lists isn't the one that its own run wrote down. Never edit the receipt: name the right sweep. |
| `wasn't worked out from what this file asked`, `made in another way than the lock's results`, `two amounts for` | An engine's result file doesn't belong to the request beside it, comes from another key, builder or script than the lists, or contradicts another file. Look at the run. Don't take the file out only to get past this. |
| `run the check again on that folder`, `as its table, and it writes` | The publication check's record names another build or another table than the audit folder's own. Run step 2 as it stands there. |
| `doesn't fit its table`, `the newer engine's sweep` | A figure of the publication check's record doesn't follow from its table, or the table doesn't have the newer sweep's values. Nobody edits either: run the check again. |
| `nobody has approved`, `isn't as an outside reader approved it`, `the outside reader hasn't approved`, `has to say once what it approves`, `last attempt`, `lacks these at files/W` | The outside reader's report doesn't cover a file as it is now, or it approves nothing. Its job's last attempt counts, and the report needs the line `REVIEWED: <sha256 of SENT.sha256> release texts, tables and controls`. If a change was meant, make a new packet and have it read again. If it wasn't, put the approved file back. |
| `by a cent or less to the engine's own value` | The build moves such a reference by itself. Take the item out of `corrected`. |
| `more than once`, `no number for` | A record names an output twice, or has `true` or `false` for an amount. Make the record again with its own script. |
| `rulings_sha256 is still a stand-in`, `unapproved rulings` | `release.json` doesn't name this `rulings.json`. Have the outside reader approve the file as it is, and put the sha256 from the report in `release.json`. Don't copy it from the message: that would approve whatever is there. |
| `is another sweep's`, `was approved at` | The rulings approve the values of one sweep, the one `first_sweep` in `rulings.json` names. Give `final` that sweep's `computed.csv`. The audit folder's `verification/sweep_timing.json` has to record the same one. If the first sweep had to be made again, make `rulings.json` from the new one and have it approved again (step 5 of the audit folder's `README.md`). |
| `always zero scores` | `verification/guessing_controls.json` is about another key. Make it again. |
| `state_tables.json doesn't fit the release` | It names an answer that isn't a state income tax, or that this release or the base release scores. Take that answer out. |
| `state_tables.json is about other accepted answers`, or `state_tables.json doesn't fit the accepted answers` | Make it again with `make_state_tables.py` from the record that is installed. |
| `state_tables.json needs exactly` | The file is missing or has the old form. Make it again with `make_state_tables.py`. |
| `needs a rule` | `rulings.json` has no `rule` in words, or it has the base release's. Write the exclusion record's new rule there. |
| `'households' must be a nonempty list` | `reference_readings.json` lists no household with several answers. This release needs at least one. |
| `aren't the grounding rows the rulings leave out now` | `rulings.json` or `reference_readings.json` changed after `prepare`. Prepare a new stage. |
| `moves scored outputs [...]: do not publish` | The newest engine gives a scored answer another value. Put that engine in `release.json` and start again from the key. If the board is already frozen, revert the freeze's commit and the commits after it first (`git revert --no-edit <freeze>^..HEAD`); the undo commands the freeze prints work only before it is committed. |
| `stand-in or placeholder text` | Write the text or give the real source, and run the step again. After `install-references`, a changed explanation needs a new stage. |

`spec.json`'s `wording` list takes reference explanations only. On a case judged again,
the judge writes new notes. To correct one of those notes, write the stage's
`wording-amendments.json` before `triage`.
