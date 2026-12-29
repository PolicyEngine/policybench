# The answer key for Claude Opus 5.6 and Claude Sonnet 5.6

This folder moves the US answer key to the release's `policyengine-us`. It takes the
answers the rulings drop out of the score, puts back the ones they return, corrects the
references they correct and adds the accepted answers of each question that has several.
`docs/claude56/release.json` names the engine, the base release, the approved list and
this folder. No script here types a version, a date, a tag or a count. Any of those
groups may be empty but the last: a release has at least one question with several
accepted answers, and a `reference_readings.json` that lists none stops every step.

## Two build dates

The reference key was first built on December 28 and built again on December 29 from the
same PyPI wheel, to remove a local installation path from its metadata. The reference
amounts and the judge verdicts didn't change. The metadata keeps the first build's date.
`verification/sweep_timing.json` records the second build.

## What can happen to an answer

| | In `reference_exclusions.json` | In `reference_readings.json` | Its reference |
| --- | --- | --- | --- |
| Unchanged | as in the base key | no | the engine's, within a cent of the base key's |
| Several accepted answers | no | yes | the value in its household's first row |
| Returned with one answer | no, and the base key's record had it | no | the engine's, or a corrected one |
| Corrected | no | either | the value the ruling gives |
| Kept against the engine | no | either | the base key's, by a ruling, where the engine gives another |
| Still dropped | the base key's record, word for word | no | the value it was dropped with |
| Newly dropped | a new record from its approval | no | the value it was dropped with |

## Rules

- A scored answer that moves by more than one cent, or a yes/no answer that flips,
  stops the build, unless `corrected` in `rulings.json` names it with its old value and
  its new one. The new one may be the old one, where the law gives the published value
  and the engine now gives another.
- A scored answer that `corrected` doesn't name gets the value that was approved, to the
  last digit. `first_sweep` in `rulings.json` names the sweep those values come from by
  the sha256 of its `computed.csv`. Where `verification/sweep_timing.json` records
  another first sweep, no build starts. Another digit stops the build before it writes a
  reference.
- Whether the engine gives a value is always judged to the cent. The dollar in the
  exact-match rule is for scoring models only.
- An answer is approved for dropping, kept or returned, and never two of these. An
  answer that is dropped can't be corrected or have several accepted answers.
- An earlier drop leaves the record only when `returned` names it. The sidecar keeps the
  removed record. Every other earlier record stays as it was, word for word and in order.
- The list is finished: every line says `drop` or `keep`, it is `resolved`, and its
  `to_fix` and `key_value_questioned` are empty.
- Every earlier drop, every line of the list, every answer with several accepted ones
  and every corrected one has a line in `outputs` in `rulings.json`, which says what it
  was, what it is now and the ruling behind that. The rest of the folder says the same.
- A ruling covers the answers it names, for what it names, and nothing else. The ruling
  an answer's line names covers what happens to it. Every answer a ruling covers has its
  line, and no later ruling on that answer says otherwise.
- What happens to a listed answer is what its line on the list says, by the ruling the
  list gives for it, unless another ruling, no older than that one, says otherwise. A
  ruling of the list's covers only the answers the list gives it for. Its day is the UTC
  day the list has.
- Where a later ruling also leaves out an answer the list drops, the answer's record
  names the later one, unless the list's ruling gave the whole reason. The list's stays
  in `rulings`, with that answer under it.
- `rulings.json` is the one `release.json` names by its sha256 (`rulings_sha256`), and
  one ruling in it is a yes to the files that show the accepted answers. Step 5 says who
  approves that sha256 and what no script can check.
- The new drops are exactly the approved ones, each at the evidence, reason and ruling
  it was approved with. `board_exclusions.py`'s `release_drops` checks the record a
  build wrote, and the release's later steps call it again.
- The exclusion record gets a new rule, in words. The base release's drops an answer
  that another reading would change, and this release scores some of those.
- A value from the engine is one `alternative_values.py` wrote on this release's
  engine. Nobody types one.
- An answer that stays dropped, earlier or this release's, keeps the value it was
  decided on, and its record names the engine that gave that value. If the engine's
  value for it changed since the last engine, a person has to say what keeps it dropped,
  and the build writes the reason from that. The new value goes in the sidecar's
  `excluded_outputs_rechecked`.
- Just before publishing, the reference sweep is run again on the newest engine, which
  must give every scored output the value this release's engine gave it. Any difference
  stops the release, however small.
- No sweep recomputes the other accepted answers in `reference_readings.json`. They come
  from a separate calculation on one engine, which the record names. Where the
  references come from another engine, every reading behind the answers runs again on
  that one first and gives the same amounts, to the last digit.
- The accepted answers are the ones of the lock that `locked_lists.json` names. An
  earlier lock stays where it is, as whole as before, and only that file says that it no
  longer counts.

## Files

| File | Who writes it | What it holds |
| --- | --- | --- |
| `readings.json` | the release's lead | For each other reading the engine can compute: the household, the inputs or the parameter it changes, and the outputs it stands behind |
| `evidence/alternative_values.json` | `alternative_values.py` | Each of those outputs with nothing changed and with the change, and the engine, core, scripts, readings and key it came from |
| `drops.json` | the release's lead | One entry per drop: the other reading, its value, and the engine or the law behind it |
| `public_text.json` | the release's lead | The published words, keyed `mechanism\|reading` |
| `rulings.json` | the release's lead | The list's sha256 and clock, the sha256 of the published words and of `reference_readings.json`, each ruling and the answers it covers, what happens to each answer (`outputs`), every approved drop with its reason code, ruling and evidence hash, every listed answer a ruling keeps, any `rechecked` dropped answer, every `returned` answer, every `corrected` reference, the sweep whose values were approved (`first_sweep`), and the exclusion record's new `rule` |
| `reference_readings.json` | the release's lead | The engine the answers were worked out with and, for each household with an answer that has several accepted values: the open facts, their readings, and one row of answers for each combination |
| `hand_corrected_narratives.json` | the release's lead | The new explanation of each changed answer whose published one no longer fits, unless `docs/claude56/spec.json` has it |
| `fixes/` | the release's lead | One module for each publication convention this release adds, at the sha256 `ADDED_CONVENTIONS` names in `build_references_upgrade.py`. All are committed before the freeze. `board_release.py` puts the whole reference system together for `policybench unlisted-input-sweep`. `checked_reform.py` gives every script here the builder's changes with a check: it stops if anything changed the modules' part of the tree after the engine loaded it |
| `draft_actions.json`, `final_actions.json` | `board_exclusions.py` | What the builder applies |
| `reference-build/` | `build_references_upgrade.py`, `narratives_upgrade.py` | The key, its record, its sidecar, the traces, a copy of `reference_readings.json` and the explanations |
| `verification/sweep_timing.json` | `sweep_timing.py` | When the sweep began and which release was the newest |
| `verification/guessing_controls.json` | the release's lead | What made-up answers score where outputs accept several answers, from a scorer kept apart from the package's, with the sha256 of the `reference_readings.json` it scored. The paper quotes it. The driver, before it installs the key, and the paper both stop if it is about another record or if always zero scores otherwise there |
| `locked_lists.json` | the release's lead | Which lock of the accepted answers counts, by the sha256 of its manifest, the engine behind it, and the sha256 of that engine's own first sweep of the references. The converter, the page for the maintainer and the driver all read it and refuse any other lock or sweep |
| `verification/lists_first_sweep.csv` | the release's lead | Only where `reference_readings.json` names another engine than `release.json`: a copy of the `computed.csv` that `locked_lists.json` names, which each correction quotes amounts of |
| `verification/accepted_answers_check.json` | `compare_engines.py` | Only there too: every reading behind the accepted answers on both engines, by its id, with the digest of what each engine gave |
| `REVIEWED.json` | the release's lead | Which packet the outside reader got and which job the report came from (step 5) |
| `review/REPORT.md`, `review/SENT.sha256` | the release's lead | Copies of that report and of the packet's list, byte for byte |
| `state_tables.json` | the release's lead | `unsettled`: the state income tax outputs left out because the state's return calls for a tax table and nothing public at the freeze settled what the table for the year gives. Each is one the base release left out too: the driver, before it installs the key, and the paper both refuse any other. The paper's sentence on them reads it. `reference_readings_sha256` is the record the file is about. `tax_methods` has, for each fact about how a state's income tax is worked out, the household, the fact counted from 0, what each reading uses (schedule or table), and whether the table is ever more than $1 from the schedule with every other fact alike; that last part comes from every combination in the lists. `other_facts` has every other fact that moves a state income tax. The driver and the paper both stop if a fact is left out, named twice or not there, or if the record's rows contradict the file |
| `evidence/pe<engine>_defect_check.json` | `check_defect_still_fixed.py` | That engine defects fixed before are still fixed |

The three reason codes and what each drop needs:

| Reason code | In `drops.json` | In `public_text.json` |
| --- | --- | --- |
| `reference_depends_on_unlisted_input` | `law` if the value is read from the law | `unlisted_input`, `alternative_reading` |
| `reference_engine_defect` | `law`, `upstream` | `defect`, `alternative_reading`, and `unlisted_input` if a missing fact would keep the answer out once the defect is fixed |
| `reference_law_published_after_freeze` | `law` | `published`, `alternative_reading` |

Every drop needs a number for the other reading. Where the engine gives none, set
`value_from` to `law`, give the figure the law gives and cite it.

## Steps

Run everything from the checkout root. `PY` is the checkout's Python, `V` a virtual
environment that holds `release.json`'s engine, `LIST` the finished list, `N` this
folder and `DAY` the UTC day the build runs. `DAY` may be any day after the last
engine upgrade and up to `release.json`'s `snapshot_date`.

### 1. Name the release

In `docs/claude56/release.json`, set `rehearsal` to `false`, `list_sha256` to
`shasum -a 256 "$LIST"`, and the tag, the day, the engine and the core. If another
release came out since, set the base too. The engine has to be the newest one on PyPI
when the sweep in step 7 begins. Leave `rulings_sha256` as it is: step 5 sets it.

### 2. Write the readings

One entry in `readings.json` for each household and other reading the engine can
compute. A drop whose value the law gives needs none.

```json
{
  "schema_version": 1,
  "rehearsal": false,
  "note": "what these are",
  "readings": [
    {
      "scenario_id": "scenario_NNN",
      "mechanism": "a_short_name",
      "reading": "which_reading",
      "outputs": ["snap"],
      "inputs": [
        {"of": "head", "variable": "a_variable", "value": 0, "period": "year"}
      ],
      "parameters": []
    }
  ]
}
```

- `of` is a person's name in the household (`head`, `spouse`, `child1`) or one of its
  units (`tax_unit`, `spm_unit`, `household`).
- `period` is `year`, or `month` for a variable the engine holds by month.
- Giving an input for one person sets everyone else's to the default. Where that
  would change someone, the script stops and says which value to list for them too.
- A change of law goes in `parameters`: `{"name", "was", "value"}`. `was` is what the
  engine holds now, and the script checks it.

### 3. Run them on the engine

```sh
rm $N/evidence/alternative_values.json            # the stand-in, or an earlier run
PYTHONPATH="$PWD" "$V/bin/python" $N/scripts/alternative_values.py
```

It prints each output's value before and after, and writes the file only if every
change took and the engine gives the key's own value with nothing changed. Run it
again after any change to `readings.json`, `alternative_values.py`,
`build_references_upgrade.py` or the engine.

### 4. Write the evidence and the words

`drops.json` has one entry per `drop` line of the list. For a reading the engine
computed, copy `mechanism`, `reading` and `other` (as `alternative_value`) exactly as
`evidence/alternative_values.json` has them, set `value_from` to `engine`, and set
`engine` to that file's `engine`. `reference_value` is the key's value. `source` says
in words where the other value comes from.

`public_text.json` has one entry per `mechanism|reading`. `alternative_reading` is
whole sentences, and for an input the prompt doesn't state, one of them starts "This
reading".

### 5. Write the rulings

```sh
"$PY" $N/scripts/board_exclusions.py hashes       # one line per drop, for rulings.json
```

In `rulings.json`:

- `list_sha256` is `release.json`'s, and `list_time_zone` is the clock the list's
  `ruled_at` times are on, such as `America/New_York`.
- `public_text_sha256` is `shasum -a 256 $N/public_text.json`. Words changed after the
  rulings stop the build until someone rules on them again.
- `reference_readings_sha256` is `shasum -a 256 $N/reference_readings.json`. Accepted
  answers changed after the rulings stop the build in the same way.
- `rulings` gives each ruling's id, `by`, `date`, `scope` and `covers`. The date is the
  UTC day: a ruling made in the evening in New York is dated the next day. `covers` lists
  what the ruling decides, in parts:

  ```json
  "covers": [
    {"actions": ["dropped"], "outputs": [["scenario_NNN", "snap"]]},
    {
      "actions": ["several", "one"],
      "outputs": [["scenario_NNN", "tanf"], ["scenario_NNN", "ssi"]],
      "accepted": "as the readings record"
    }
  ]
  ```

  The actions are the values of `now` below. A part with `several` also has `accepted`,
  and one with `corrected` has `values`. Where the ruling approved exact amounts, these
  list them, one for each output in turn: the sha256 of its accepted answers, or its new
  reference. The words `as the readings record` and `as corrected` leave the amounts to
  those records.
- One ruling, and no other, is the yes to the files that show the accepted answers. It
  also has `yes` (`true`), `files` (each file's name and sha256), `sent_at` and a later
  `ruled_at`, both with their offset. The files are `approval.json`, `page.md`,
  `amounts.csv` and `combinations.csv.gz`, and `differences.csv` where there is one.
- `outputs` has one line for each earlier drop, each line of the list, each answer with
  several accepted ones and each corrected one, sorted by output:

  ```json
  {
    "scenario_id": "scenario_NNN",
    "variable": "snap",
    "was": "listed drop",
    "now": "several",
    "decision": "a ruling's id",
    "accepted": {"count": 2, "sha256": "of the accepted answers"}
  }
  ```

  - `was` is `excluded` for an earlier drop, `listed drop` or `listed keep` for a line of
    the list, and `scored` for any other answer.
  - `now` is `several` (accepted answers), `one` (the published value), `corrected` (a
    new reference, and no other accepted answer) or `dropped`.
  - `accepted` goes with `several`: how many amounts the answer accepts, and the hash of
    them as `accepted_sets` in `board_exclusions.py` works it out. `value` is the new
    reference wherever `corrected` changes it, also beside several accepted answers.
  - `decision` is `null` only for a `keep` line without a `max` block that stays as it
    was.
- Every ruling behind a drop is dated after the last engine upgrade in the base key's
  record, and by `DAY`. An older standing ruling can't stand in for one.
- `approved` has every answer that is newly dropped, with its evidence hash.
- `kept` has every listed answer that a ruling leaves at its published value.
- In both, `decision` is the one its line in `outputs` has. For an answer that stays as
  the list says, that is the line's own `max.decision`, or for a `drop` line without a
  `max` block the list's `agreed.ruling.decision`.
- `rechecked` has one entry for each dropped answer to which the engine gives another
  amount, to the cent, than the last engine did: `scenario_id`, `variable`, the `value`
  the engine gives now, and what keeps the answer out. The first sweep in step 7 lists
  them, with the scored answers that moved. The entry gives exactly one of these, word
  for word as the file named has it:

  | | Which drops | Where its words are |
  | --- | --- | --- |
  | `missing_fact` | one that turns on a fact the prompt doesn't state, or an engine-defect drop whose defect the engine has fixed | the record's `unlisted_input`. For an engine-defect drop, `unlisted_input` beside its words in `public_text.json` |
  | `defect_remains` | an engine-defect drop the engine moved to neither its decided nor its corrected value | the record's `defect` |
  | `later_figure` | one whose governing figure came out after the freeze | the record's `published` |

  ```json
  {
    "scenario_id": "scenario_NNN",
    "variable": "snap",
    "value": 2628.0,
    "missing_fact": "whether the household pays for heat"
  }
  ```

  The build writes the published reason from that field. Nobody types a reason, and an
  entry that has one stops the build. The engine's value decides which field fits. Where
  the engine gives an engine-defect drop its corrected value, the defect is gone, so
  only a `missing_fact` can keep the answer out. If `public_text.json` names none,
  nothing keeps the answer out any more, and the release's lead has to look at it again.

  Where the engine moves one of this release's own `reference_engine_defect` drops to
  neither its decided nor its corrected value, look at which it is. If the engine fixed
  the defect, or another defect is behind the new value, correct the drop's evidence and
  words and have it ruled on again. If it still has the defect the record names, give
  `defect_remains`. The code can't tell the two apart, so whoever approves the entry has
  to.

  An engine-defect drop from an earlier release is held harder: if the engine moves it
  by more than a cent, `check_defect_still_fixed.py` stops whatever the entry says, and
  the release goes back to its lead. It goes on only for a drop that is returned, whose
  `corrected` entry gives the engine's new value. The evidence file then names that
  ruling in the output's item, as `ruled_move`.
- A drop the engine moved takes its other value from the law. `alternative_values.py`
  writes nothing while one of its readings starts from a value that isn't the key's.
- `returned` has one entry for each earlier drop that goes back in the score, sorted by
  output: `scenario_id`, `variable`, `decision` and `because`. The ruling is dated from
  the day the answer was dropped to `DAY`. `because` is one of these:
  - `readings`: `reference_readings.json` lists it.
  - `corrected`: `corrected` lists it.
  - `settled`: the prompt settles it at the key's value. Neither `corrected` nor
    `reference_readings.json` lists it.
- `corrected` has one entry for each reference a ruling changes, or keeps where the
  engine now gives another value, sorted by output:

  ```json
  {
    "scenario_id": "scenario_NNN",
    "variable": "snap",
    "decision": "a ruling's id",
    "old": 2669.217041015625,
    "new": 2628.0,
    "source": "engine",
    "cause": "a few words for the paper",
    "basis": "One or two sentences on why the old value is wrong.",
    "authorities": ["a link or a citation"],
    "with_cents": 2628.0,
    "on_whole_dollars": 2628.0,
    "engine_with_cents": 2628.0,
    "engine_on_whole_dollars": 2628.0
  }
  ```

  `old` is the base key's value to its last digit. `source` follows from the amounts, and
  one that says otherwise stops the build (`reference_source` in
  `policybench/reference_record.py`):
  - `engine`: the engine's own run gives `new`, at least to the cent.
  - `whole dollars`: the engine's own run gives another number only because it uses the
    household's amounts with their cents, and the question shows whole dollars. The
    calculation behind the accepted answers gives its engine's own number
    (`engine_with_cents`) with the cents (`with_cents`) and `new` without them
    (`on_whole_dollars`), and that engine gives `new`, to the cent, without them too
    (`engine_on_whole_dollars`). Where that is an earlier engine than the release's, the
    two may give at most a cent more or less than one another. `cause` is always
    `the question's whole dollars`, and no other source has that cause.
  - `law`: the engine gives another amount for any other reason. The word is the
    builder's. Often the law isn't the reason, and the engine needn't be wrong: a reading
    can count beside the engine's, or the question doesn't list an amount that the engine
    uses. So no published words name the law for the group. The site, the paper, the
    manifest and the judge's note say that the two differ, and give the entry's `basis`.

  For the last two, `engine_value` holds what the engine's own run gives. Where only the
  cents set a reference apart and the engine doesn't give it without them, nobody can
  name a source, and the build stops. An earlier drop that is returned needs an entry
  whenever the engine's value isn't the key's to the cent. To keep the published value
  there, give it as `new` too, with the engine's value. A `new` within a cent of `old`
  needs an entry where it isn't the engine's own number to the last digit, and can't
  have one where it is. `final_actions.json` calls a whole-dollar entry `law`, which is
  the only other name the builder knows, with `comes_from` beside it.
- `first_sweep` names the first sweep of step 7, whose values the rulings approve:

  ```json
  "first_sweep": {
    "sha256": "of that sweep's computed.csv",
    "within_a_cent": [
      {"scenario_id": "scenario_NNN", "variable": "snap", "value": 2669.22}
    ]
  }
  ```

  `within_a_cent` has the approved value of each scored answer that the sweep gives other
  digits than the base key's and `corrected` doesn't name, sorted by output. Every other
  scored answer that `corrected` doesn't name keeps the base key's digits.
- `rule` is the exclusion record's new rule, in words. The base release's stops the
  build, and so does none.

Evidence that changes later has a new hash and needs its ruling again.

`reference_readings.json` has the form `policybench/reference_readings.py` reads, and
lists one household or more. Beside `households`, its `engine` says which engine the
answers were worked out with, as `policyengine-us X.Y.Z`. That can be an earlier engine
than the release's, but only once every reading behind the answers has run again on the
release's with the same results. `verification/accepted_answers_check.json` is the
comparison of the two, and this makes it:

```sh
"$PY" $N/scripts/compare_engines.py --record $N/reference_readings.json \
  --engine 1.3.0 --results "$ASKED" "$GAVE"
```

`ASKED` and `GAVE` are what the later engine was asked for and what it gave, as two files
or as two folders with the same names in them. `--results` can be there several times.
`--record` can also name the lock's own record, the same bytes, before this folder has its
copy: the converter writes `rulings.json` only once the comparison is here, and
`release.json` has to have its real `rehearsal` by then, since the file says which it is.
The script starts no engine. It works out from the lock which readings there have to be,
and takes the earlier engine's amounts from the lock's own result files and from the runs
that `locked_lists.json` names in `more_runs`, so no other file can stand in for them. It
writes the file only if every amount is the same number on both engines. The file has the
sha256 of the lock, of the record and of each of the later engine's result files, how
many amounts there were, the largest difference between two of them (0), and for each
reading of each household the digest of what each engine gave.

The comparison covers 18,731 distinct engine readings and 754,552 amounts. It compares
every question amount and the intermediate amounts retained by the earlier engine. It
leaves out additional intermediate amounts returned only by the newer engine. It does not
independently recompute rulings, tax-table calculations or other adjustments made outside
the engine. No answers were dropped.

Each result carries a mark, the sha256 of what the household was asked and of the run's
stamp. The mark has to fit the request beside it, and the stamp has to name the same key,
builder, conventions and one of the same scripts as the lock's own results. Two files
that hold one reading have to agree in every amount.

Some households were run with a state's law put right on the engine. A result's stamp
then names each file that did it, with its sha256 (`corrections`). The lock's own results
say which files a household was run with, and the other engine has to have run it with the
same ones. A run without them, with one more or with another version of one is of another
reading, so it never stands for the right one: the script then says that the reading has
no result. Such a run can stay among the files.

The build stops where the two engines differ and the file isn't there, is about another
record, lock or engine, or has a reading that moved, and so does every later step of the
release. It also stops where the engines are the same and the file is there. The driver
goes further: it makes the whole file again from the lock and the result files, and
compares the two. So the result files stay where they are until the release is out. The
build's sidecar gets both engines and the file's sha256, and everything that prints an
engine of the accepted answers takes it from there.

`locked_lists.json` names the lock that the record comes from:

```json
{
  "schema_version": 2,
  "freeze": "~/where/the/manifest/is/FREEZE.json",
  "freeze_sha256": "of that manifest",
  "review": {"packet": "~/where/the/packet/is", "job": "20260102-030405-its-name"},
  "worked_out_with": "policyengine-us 1.2.3",
  "first_sweep": "~/where/this/engines/own/first/sweep/is/computed.csv",
  "first_sweep_sha256": "of that computed.csv",
  "more_runs": [
    {"asked": "~/a.json", "asked_sha256": "...", "gave": "~/a.json.gz", "gave_sha256": "..."}
  ]
}
```

`review` is the outside reader's job on this manifest. Its report needs the line
`REVIEWED: <sha256 of FREEZE.json> lock`. A rehearsal can have `null` there. The sweep has
to be the one that its own run left a receipt for, `computed.csv.draft.json` beside it.
`more_runs` are results of the earlier engine that the lock doesn't name: readings that
the lists' scripts put together from others, run once more by themselves.

After a correction there is a new lock. Put it here before anything else, because the
converter, the page and the driver refuse the lists of any other. Add the replaced one to
`RETIRED` in `policybench/locked_lists.py`, which refuses it by name. Where the release
has another engine, `verification/lists_first_sweep.csv` is a copy of that `computed.csv`.

A household's first row
holds the key's own answers, to the last digit, with any correction in place. A later
row that repeats one of them has the same digits. They are the ones pandas reads from
the key, which can differ from the engine's in the last place, and a build that finds
others names the ones to use. An answer with several accepted ones can't be dropped. One
the finished list drops needs a ruling that says so, no older than the list's.

Last, have `rulings.json` approved. Wait for the first sweep of step 7, because
`first_sweep` and the `rechecked` entries it calls for are part of the file. The release's
outside reader checks the file against the approved sources, and the report gives its
sha256. Put that in `release.json` as `rulings_sha256`, before `final` in step 7. Until
then it is 64 zeros, and every step that reads the rulings stops. The first sweep and
`alternative_values.py` don't read them, and no record made before the export holds the
sha256 of `release.json`, so setting it makes nothing stale. Whenever `rulings.json`
changes, have it approved and set the sha256 again.

Until the sha256 is there, `final` doesn't get as far as comparing the rulings with the
list and the sweep. To see what else it would refuse before you ask for the approval, set
`rehearsal` to `true` in `release.json`, run `final` with `--into` a folder elsewhere, and
set `rehearsal` back to `false`. A rehearsal needs no approved rulings.

The outside reader gets `rulings.json` in a packet, with the files that nothing else is
held to: a wrong word in one, or a fact on the wrong list, would still fit every other
file. These are `hand_corrected_narratives.json`, `locked_lists.json`, `public_text.json`,
`state_tables.json`, `verification/guessing_controls.json`, where there is one
`verification/accepted_answers_check.json`, and the corrected explanations in
`docs/claude56/spec.json`. Do it after the scripts made them:

1. Make the packet, a folder of its own outside the checkout.
   `finish_claude56.py --step review-files --packet "$PACKET"` puts each of those files
   there as it stands, at its place in the checkout under `files/W`, and the spec's
   explanations as `spec_wording.json`.
2. Add whatever else the reader needs. Then list every file in the packet in
   `SENT.sha256`, as `shasum -a 256` writes it, and put the sha256 of `SENT.sha256` into
   the brief.
3. Start the job in the packet, with the outside reader's model (`READER` in
   `policybench/outside_review.py`). Its report approves only with `VERDICT: APPROVE` as
   the first line, no other verdict that refuses, and this line of its own, which the
   brief has to ask for: `REVIEWED: <sha256 of SENT.sha256> release texts, tables and
   controls`, on one line.
4. Copy the report to `review/REPORT.md` and the list to `review/SENT.sha256`, byte for
   byte, and write `REVIEWED.json`:

```json
{
  "schema_version": 2,
  "rehearsal": false,
  "packet": "~/where/the/packet/is",
  "job": "20260102-030405-its-name"
}
```

`REVIEWED.json` holds no sha256 and approves nothing by itself. The driver, before every
step, the first and the freeze included, reads the packet and the job's own report. The
report has to be what the job's last attempt delivered, that attempt has to have run in
the packet with the reader's model and ended with 0, the report's own line has to name
the packet's list by its sha256, and each file has to be in the list, and in the packet at
its place, as it is now. The driver names the
file where one was changed after the reader got it, and that file goes back to the
reader. The paper takes the copies here. The stage's and the export's receipts carry the
sha256 of the report and of the list.

**A person has to compare one thing.** The scripts hold `rulings.json` to `release.json`
and to the packet that the outside reader's job ran in. They can't tell who set the sha256
there, nor whether someone rewrote the packet and the job's own records. So whoever
reviews the release before it is published compares `rulings_sha256`, at the commit under
review, with the outside reader's report. If they differ, nothing is published. The sha256 of `rulings.json` is in
the build's sidecar too (`decisions_sha256`), which is published with the key.

### 6. Check the folder

```sh
"$PY" -m pytest -q tests/test_board_exclusions_claude56.py -k committed
```

It checks each drop's evidence and words, the rulings' dates and what they cover, that
`release.json` names these rulings and they name its list, and that the returned
answers, the corrections and the accepted answers fit the key. Run before the rulings
are approved, it names the `rulings_sha256` that is still to be set beside anything else
that is wrong. Step 7 holds the rulings to the list line for line, and the corrections
to the engine.

### 7. Build the key

`K` is a new folder for the first sweep and the receipts. Git ignores it. A receipt holds
the local paths of the machine that made it, so keep both out of this folder.

```sh
K=results/local/claude56-key && mkdir -p $K
"$PY" $N/scripts/board_exclusions.py draft --date "$DAY"    # first sweep only
"$PY" $N/scripts/sweep_timing.py run --venv "$V" --receipt $K/first.json -- \
  --actions $N/draft_actions.json --out-dir $K/first --allow-draft    # the first sweep; exits 1
"$PY" $N/scripts/sweep_timing.py sweep --venv "$V" \
  --first-output $K/first/computed.csv
"$PY" $N/scripts/board_exclusions.py final --draft $K/first/computed.csv \
  --list "$LIST" --date "$DAY"
"$PY" $N/scripts/sweep_timing.py run --venv "$V" --receipt $K/final.json -- \
  --actions $N/final_actions.json --list "$LIST" --out-dir $N/reference-build
PYTHONPATH="$PWD" "$V/bin/python" $N/scripts/check_defect_still_fixed.py \
  --build $N/reference-build
"$PY" $N/scripts/narratives_upgrade.py --references $N/reference-build \
  --explanations annotations/<run>/us_case_reference_explanations.csv \
  --hand-corrected $N/hand_corrected_narratives.json \
  --out $N/reference-build/us_case_reference_explanations.csv
"$PY" $N/scripts/board_exclusions.py verify --build $N/reference-build --list "$LIST"
```

The first sweep is made once. The birth time of `$K/first/computed.csv` is the evidence
that it began while its engine was the newest, so never make, move, copy or edit that
file again. Once it is there, skip `draft` and the first `run`, and start at `sweep`.
`V` has to be the environment that sweep ran in: `sweep` reads when its engine was
installed, and refuses one installed after the first output.

The release's build is made with `sweep_timing.py run` and no other way: a builder started
by hand has neither the engine check nor the one in `fixes/checked_reform.py`, and `check`
refuses its build. After an edit of `checked_reform.py`, make the evidence and the final
build again.

A new first sweep, in another `K`, is needed only when one of these changes:
`release.json`'s engine, core or base release, `build_references_upgrade.py`, whose hash
is in the timing record, or a module in `fixes/` that it pins. `rulings.json` then has
to name the new sweep, so do step 5 again, its approval too. After any other change to
the rulings, the evidence, the words, the accepted answers or `board_exclusions.py`,
start at `final`. If `rulings.json` itself is another file by then, step 5's last part
comes first. After a change to the accepted answers, the drops, the returned answers or
the corrections, make `verification/guessing_controls.json` again first, since it is
about one key. After a change to `readings.json`, run `alternative_values.py` first: its
file holds the hash of the readings it was made from. Neither `board_exclusions.py` nor
a build writes over an earlier file, so move the old output of the steps you repeat out
first. A `sweep_timing.json` with a `publication_check` takes no other build: move it
out too, and start at `sweep`.

`final` refuses unless the rulings answer the list line for line and `--draft` is the file
`first_sweep` names. Neither it nor the builder goes on where
`verification/sweep_timing.json` records another first sweep, and the builder looks before
it computes. The builder then holds the values of its own sweep to the approved ones
before it writes a reference, and `verify` holds the build's `computed.csv` to the same
sha256.

`narratives_upgrade.py` takes the texts in `docs/claude56/spec.json`'s `wording` itself,
as the release's driver does, so write those first. It names each other changed answer
whose explanation needs new words.
Write them in `hand_corrected_narratives.json`, where the release reads them, as
`"scenario_id|variable": "the text"`. A text that also names the old value, and any text
for a yes/no answer that flips, is `{"text": ..., "states": ...}`: `states` is the
text's own words for its answer, or 0 or 1. An answer whose published value a ruling
keeps also keeps its explanation, unless you give it a new one here. Leave out
`--hand-corrected` where nothing needs new words. Then commit this whole folder.

### 8. Check the engine again

The release runs this twice, at steps 2 and 10 of `docs/claude56/design.md`: before it
prepares its stage, with `--snapshot $N/reference-build`, and after the freeze. Commit
the record both times, since the steps after it read the committed one.

```sh
"$PY" $N/scripts/sweep_timing.py check --build $N/reference-build [--check-venv NEWER]
```

`NEWER` holds the newest engine, when there is one newer than `release.json`'s. The
check writes its record and then stops if that engine gives any scored output another
value in the reference sweep. No ruling lifts that stop. The release has to take the
newer engine and start again at step 1, with a new first sweep and with accepted answers
that hold on that engine (step 5). The check doesn't recompute the other accepted
answers, so it says nothing about them: a new engine that moves only one of those passes.

`--into <dir>` on `board_exclusions.py` and `sweep_timing.py`, and `--out` on the two
engine scripts, keep their files in another folder instead of this one, for a
rehearsal.
