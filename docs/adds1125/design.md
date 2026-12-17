# Board additions release: driver design

The release driver is `scripts/finish_adds1125.py`; `scripts/freeze_adds1125.py` freezes its bound stage, and `scripts/date_adds1125_judge_verdicts.py` dates the verdicts the frozen record names. The release adds five supervised runs to release `dashboard-data-20261111` (PR #260, squash `e61eea4c`): Gemini 4 Carbon, Gemini 4 Hydrogen, GPT-6.2 Sol, GPT-6.2 Astra and Gemini 4 Neon. Max ruled d3310 on 2026-11-25: "i want to publish new models as theyre ready rather than waitint to bundle". The five runs had finished, so one release carries all five. On 2026-12-03, Max chose to upgrade US scored references inside this release from `policyengine-us 2.60.0` to `policyengine-us 2.165.7` (`reference_audit/2026-12-03-engine-upgrade/`, with zero gate waivers) while ruling no new exclusion. The board has 57 models, 1,984 requested outputs, 50 exclusions and 1,934 scored outputs per model. This document describes the release machinery and records the completion state.

## Inputs and pins

| Input | Pin |
|---|---|
| Base release | `dashboard-data-20261111`; payload sha256 `b171cf6c7f62283c3dd499e78d4e54be7834ecbf1ed6f2c1061cf664e86c2b1d` (141,238,562 bytes); `BASE_COMMIT` `e61eea4ca98eee51473e86990f5788410d3e028c` |
| Base references | release 20261111's five files (`BASE_REFERENCE_SHA256`): the policyengine-us 2.60.0 build release 20261027 installed, and the 50-record exclusion record `7b965a30…` |
| Upgraded references | `reference_audit/2026-12-03-engine-upgrade/reference-build/` (`BUILD_REFERENCE_SHA256` / `RELEASE_REFERENCE_SHA256`): `policyengine-us 2.165.7` (`reference_outputs.csv` `a958373c…`, `reference_outputs.csv.meta.json` `3ca5ddf0…`, and the 50-record exclusion record `160be080…`, retaining all 50 exclusions of release 20261111 unchanged in membership and decided values) |
| Publication record | `reference_audit/2026-12-03-engine-upgrade/verification/sweep_timing.json` pins the 2026-12-03 build's three files (`BUILD_REFERENCE_SHA256`), the committed builder (`3568e061…`), and the publication check on PyPI's newest release (`policyengine-us 2.165.8`, `2026-12-04T02:51Z`, `publication_check_2_165_8.csv`, 0 of 1,984 outputs moved); `verify_publication_record` enforces full sweep and disk comparison evidence |
| Seed | the 681 judged cases of release 20261111's audit, `~/reviews/policybench-fable-5-2/worktree-results/stage/audit`; `docs/adds1125/seed_digest.csv` sha256 `7321366d…` |
| Grounding | `PB/results/local/unified_audit/grounding.csv`, sha256 `b1e4a9bc…` |
| Runs | `docs/adds1125/spec.json` `runs.<slug>.run`, under `--runs-root PB/results/local` |
| Run gates | `docs/adds1125/run_gates.json`, written by `--step run-gates`, committed by the lead |
| Run files | `docs/adds1125/input_pins.json`, written by `--step pin-inputs`, committed by the lead |

`PB` is the main clone, `~/PolicyEngine/policybench`. The five run folders are release evidence: no step writes in them.

| Slug | Model | Run folder (under `PB/results/local`) | Run commit | Contract | Budget start → ceiling | Cap ruling |
|---|---|---|---|---|---|---|
| carbon | gemini-4-carbon | `carbon-runs/carbon/run` | 29d3ca92 | json | 16,384 → 32,768 | d2873 ($60) |
| hydrogen | gemini-4-hydrogen | `hydrogen-runs/hydrogen/run` | 29d3ca92 | tool | 16,384 → 65,536 | d2873 |
| sol | gpt-6.2-sol | `gpt62-runs/sol/run` | 8fb3a6b8 (tag `keep/gpt62-board-run`) | tool | 16,384 → 128,000 | d3214 ($40) |
| astra | gpt-6.2-astra | `gpt62-runs/astra/run` | 8fb3a6b8 | tool | 16,384 → 128,000 | d3214 |
| neon | gemini-4-neon | `neon-runs/neon/run` | 8226785d | tool | 65,536 → 65,536 | d3251 ($120) |

The spec's `runs` block holds each run's expected figures and names a source for each. The response contract (prompt template, benchmark spec and scoring contract) is the same at 29d3ca92, 8fb3a6b8, 8226785d and this branch, and so is every card field `validate_treatment` reads, so the freeze's treatment check holds each run to the card at HEAD.

## What carries over, and what is gone

The driver forks `finish_fable52.py`; `tests/test_finish_adds1125.py` holds 64 of its functions identical to Fable 5.2's code, docstrings aside, and requires each to name neither Fable 5.2's base tag nor its folder before the comparison renames them. `verify_publication_record` and the `2.165.7` upgrade helpers (`verify_staged_explanations`, `resolve_base`, `prepare_inputs`, `base_restoration_problems`, `build_payload`, `verify_base_engine`, `stage_upgrade`, `install_references`) are tested directly against the committed `reference_audit/2026-12-03-engine-upgrade/` files. The freeze keeps 33 of Fable 5.2's functions the same way; `verify_committed_references`, `verify_frozen` and `dating_preview` changed and are tested directly, and `tests/test_freeze_adds1125.py` binds every call between the three scripts to its callee's signature. That keeps the judge identity and per-case schema gates, the judge transcript and provenance gates, the by-model guards and the reader that opens only the bound combined `us/predictions.csv`, the export's scratch copy and promotion of every bound file triage changed, `require_release_stage`, the receipt's repository-input bindings, the seed binding and `committed_amendments`. `RELEASE_TAG` (`dashboard-data-20261203`) has one definition, in the driver; the spec and the freeze must agree with it. Template v2 (`JUDGE_TEMPLATE_VERSION = 2`) renders every new or re-opened case; a carried verdict keeps its sidecar's version and its seed bytes. A carried verdict without its sidecar is refused; a new one without a bound sidecar, or on another template version, stays pending and is set aside. `CARRIED_USAGE` keeps Fable 5's published usage. PR #230's rule prices an uncosted row only when it recorded both token counts, and PR #231's call-provenance columns must survive the fold. Claude rows pass through unchanged (#261 changed only how new Anthropic runs count thinking tokens; none of the five is a Claude model).

Removed, because they served only Max's ruled exclusion d2180: `--step install-exclusions`, the ruled half of `--step adjudicate-exclusions` (now `--step adjudicate`, which appends triage decisions only), the spec's `proposals`, `record_edits`, `derivation_insert`, `decided_on`, `wave_sentence`, `adjudications`, `restated_adjudications` and `adjudications_written_on` keys (a spec naming any of them is refused), `spec_records`, `build_release_exclusions`, `write_release_exclusions`, `release_exclusions_sha256`, `exclusion_entry`, the stage's `exclusions_installed` record, and export's scope export (`exclusion_scope_problems`). Instead, `--step install-references` installs the committed `policyengine-us 2.165.7` reference build (`RELEASE_REFERENCE_SHA256`) and upgraded explanations (`UPGRADED_EXPLANATIONS_SHA256`) while keeping all 50 exclusions unchanged in membership and decided values, and every later step holds the staged scoring and bundle files to those pins (`verify_reference_pins`, `verify_staged_explanations`). Because zero incumbents flip hit/miss on the two changed references (`scenario_117`, `scenario_122`), export's incumbent checks still verify every incumbent's `exact` share and shared fields match release `20261111` (`base_restoration_problems`).

Added:

- `scripts/run_gates_adds1125.py` and `--step run-gates`: the eleven run-folder gates below.
- `require_new_model_costs`: every new model's row must carry a finite `costUsd` above zero, and export prints each beside the spec's gated spend for the lead to compare. PR #273's `require_published_costs` is not on main, so the driver carries this equivalent check for the five new rows; the incumbents are held byte for byte.
- `discover_new_models` reads each run's folder from the spec's run block (`<runs>/<slug>/run`), since the five runs sit in separate run roots.
- The freeze requires `release-ready.json` to bind the committed `run_gates.json` and reruns `verify_run_gate_pins`. It records the predictions asset's sha256 in the receipt (`predictions_asset_sha256`), and `--finalize` holds the asset and the frozen `predictions.csv.gz` to it. `--finalize` also holds `app/src/data.artifact.json` to the frozen manifest's `live_dashboard_artifact` (tag, asset, url, sha256 and bytes) and each frozen annotation file to its manifest pin (`verify_frozen_bindings`). The manifest's exclusion block must keep release 20261111's every leaf. Before any write the freeze requires each run's treatment fingerprint to be version 3 with exactly its eleven fields (`verify_fingerprint_fields`), then the card's values (`validate_treatment`), and the spec's `snapshot_date` to fall on or after the last answer's UTC date and no later than today's (`verify_snapshot_day`); the dry run checks both.
- The dating step fills release 20261111's two waves (2026-11-01 and 2026-11-11), which its evidence left without a commit, from PR #260's merge, and gives each of their four decisions the verdict that merge published, as the Terra release filled the 2026-10-14 wave.

## The run-folder gates

`--step run-gates` reads each run folder and the spec and writes `docs/adds1125/run_gates.json`. It refuses before reading a run when the spec holds a `[LEAD: …]` placeholder in any spelling, in a value or a key; a run figure of the wrong type; blank outputs that are not one count for each label the harness writes, or whose `budget_exhausted_at_ceiling` count is not the exhausted outputs; an input window other than the model's as code holds it (`GPT_RESPONSES_MAX_INPUT_TOKENS` for Sol and Astra, 1,048,576 for the Gemini runs); a spend outside the runs below zero; a block or cap without its sources; or a cap other than Max's ruling (`RULING_CAPS` in `scripts/run_gates_adds1125.py`: d2873 $60 with read r1's verified bound, d3214 $40, d3251 $120). It also refuses when a `POLICYBENCH_*` override is set. The step checks each run path's shape (`run_paths`) and passes the rulings to the gates. `prepare` reruns the gates and requires the committed record; export and the freeze require the record's caps to be the spec's and Max's rulings, so a caps edit after prepare stops them; `pin-inputs` and `export` require the pinned `predictions.csv` and `run_state.json` to be the files the record gated. `tests/test_run_gates_adds1125.py` builds a mock run in each of the five runs' shapes (Carbon's JSON contract, Hydrogen's tool contract, GPT-6.2's 128,000 ceiling and Neon's start at its ceiling, each under its launcher's log lines) and plants a fault for each check of each gate, on every shape the fault applies to; each fault must meet its own check's message within its gate. Tests in `tests/test_finish_adds1125.py` and `tests/test_freeze_adds1125.py` run `prepare`, `export` and the freeze's receipt check on a failing record and a passing one.

| Gate | Holds |
|---|---|
| 1 supervisor history | one start line at the spec's head on a clean tree, of the run's model (where the start line names none, as the Carbon and Hydrogen launcher writes it, the log's one `model` line names it); no resume, continue or stop line; no `===` line of a kind a run that went start to finish never writes (a WARNING, SIGNAL, NO GROUP, REFUSED or `=== EXIT:` line among them, and the Carbon and Hydrogen launcher's "CSV and JSON files written" line, which it writes only on a stop or signal path); the log ends on its one exit line with rc 0, and where the launcher writes the exit line's head and tree (GPT-6.2, Neon), they are the spec's head and `dirty 0`; `failed_counts` empty |
| 2 spend | `spent_usd` is a number, equals the ledger total to the cent and the spec's figure to four places |
| 3 strict ledger parse | every line a JSON object in the writer's form, call keys present and unique, the spec's record count; no record is a cache replay (`cache_hit` false, no cached cost) and no row counts one (`cache_hit_calls` 0); each row's `live_calls` is its household's count of answered requests (status `ok` or `parse_error`), as the harness counts them |
| 4 identity | every record names the model and route; the provider reports the route's last segment; only the spec's count of provider errors names no model; no estimated cost |
| 5 answer transport | tool runs: every response is a tool call (`submit_outputs` or `submit_explanations`) whose arguments pass the harness's schema; a response with `submit_explanations` alone only as an explanation repair; text beside a call is counted against the spec. JSON runs: no tool call, and no response holds a `tool_calls` or `function_call` key, whatever its value. Every cell is the value and explanation the harness's extraction keeps, a tool run's from its tool arguments alone, and each prediction equals the response's value exactly |
| 6 parse and empty responses | a response with no payload only where a request ended at its budget; JSON responses are outputs objects (a Markdown fence allowed) holding no tool key; empty responses equal the spec's count |
| 7 budget sequence | each request opens at the card's start for its outputs, a retry follows a provider error at the same budget, an escalation follows a length-truncated request below the ceiling and doubles to at most the ceiling; an output marked `budget_exhausted_at_ceiling` is blank and follows a parse error with `completion_tokens == completion_budget_tokens == ceiling` (the records carry no `finish_reason`), and no request follows that one in its household; every `failure_source` is empty or `budget_exhausted_at_ceiling`, the two labels the harness writes; escalations, exhausted outputs and blank outputs by label equal the spec's |
| 8 sidecars and workload | the manifest's workload; each household's scenario hash, programs, response contract, model, ceiling and treatment equal the card's |
| 9 pricing | the config's rates equal the spec's; every costed record reprices to its ledger cost within $0.000001; the repriced total equals the spec's pin (Carbon's at November's $2/$10/$0.10) |
| 10 release cap | per ruling: runs repriced, plus each unknown-cost call at its whole input window and its output budget (never $0), plus spend outside the runs, at most the cap and equal to a verified bound, within $0.000001, where the spec names one (d2873's), so an outside figure set below the truth fails as one set above it does; the step prints each bound |
| 11 prediction equality | the folder holds only the supervisor's files, `scenarios/` only its household files, and no retry or row-repair artifact sits beside it; `predictions.csv` holds the household files' rows in order, text columns exact and numbers within relative 1e-12 |

Latency columns are each row's share of its request; no gate reads them as a call's latency.

## Blank outputs

A blank answer stays blank: gate 11 and the layout check refuse any retry or row-repair output (`retry_eval.response_retry_units` and `row_repair.row_repair_targets` select blanks), and the fold copies each run's cells as text. The audit builds a case only where some model is wrong. A case whose every wrong row is blank is `parse_failure_only`: it gets no prompt, no case folder and no verdict, and collection classifies its rows deterministically (`budget_exhausted_at_ceiling` where the run recorded it, `parse_contract_failure` otherwise). A case with a numeric wrong answer and a new model's blank goes to the judge with the blank listed as "missing"; collection keeps a recorded `budget_exhausted_at_ceiling` whatever the judge says (`audit._row_failure_source`), and such a case is re-opened and needs a new verdict like any other. A judged case without a bound verdict stays pending (`validate_verdicts`), and `triage` and `provenance` refuse a stage that holds one ("missing or invalid verdicts; run judge"); `verify_verdict_inventory` refuses a verdict outside the manifest's judged cases.

## Command sequence

Run from the release worktree's root with provider keys unset in every step but the judge:

```bash
cd ~/PolicyEngine/policybench-wt/board-adds1125
export OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" LITELLM_LOCAL_MODEL_COST_MAP=True
unset OPENAI_API_KEY GEMINI_API_KEY GOOGLE_API_KEY ANTHROPIC_API_KEY
PB_PY="$PWD/.venv/bin/python"
PB_RUN=us_full_run_20260612_policyengine_4_16_1_populace
PB_RUNS=~/PolicyEngine/policybench/results/local
PB_SEED=~/reviews/policybench-fable-5-2/worktree-results/stage/audit
PB_GROUNDING=~/PolicyEngine/policybench/results/local/unified_audit/grounding.csv
PB_STAGE="$PWD/results/local/adds1125/stage"
PB_AUDIT="$PWD/reference_audit/2026-12-03-engine-upgrade"
PB_BUILD="$PB_AUDIT/reference-build"
PB_CHECK_VENV="$PWD/results/local/adds1125/venv-check-2.165.8"
```

1. Fill the spec's two run placeholders, the figure `runs.hydrogen.responses_with_text` and the line naming its source, `runs.hydrogen.sources.responses_with_text`: `0` (verified from `results/local/hydrogen-runs/hydrogen/run/run_state.json` and `spend_ledger.jsonl` before `--step run-gates`). Commit the spec.
2. Run the gates and commit their record:

   ```bash
   "$PB_PY" scripts/finish_adds1125.py --step run-gates --runs-root "$PB_RUNS"
   ```

   The step prints each ruling's bound (`d2873`: `$54.495381 <= $60`, `d3214`: `$13.257585 <= $40`, `d3251`: `$47.756141 <= $120`; committed in `docs/adds1125/run_gates.json`). Gate 9 already holds each run's repriced total to the spec's pin. The test that pins Carbon's and Hydrogen's totals on the real folders skips unless `PB_RELEASE_RUNS_ROOT` names them; it checks nothing gate 9 leaves out, and the lead may run it beside the gates:

   ```bash
   PB_RELEASE_RUNS_ROOT="$PB_RUNS" "$PB_PY" -m pytest tests/test_run_gates_adds1125.py \
     -k test_the_real_runs_reprice_to_their_pinned_totals -p no:cacheprovider
   ```
3. Pin the run files and commit `docs/adds1125/input_pins.json`:

   ```bash
   "$PB_PY" scripts/finish_adds1125.py --step pin-inputs --runs-root "$PB_RUNS"
   ```

4. Commit the `policyengine-us 2.165.7` reference build (`reference_audit/2026-12-03-engine-upgrade/`, Max's 2026-12-03 ruling with zero gate waivers), then prepare, install the `2.165.7` reference upgrade, and judge:

   ```bash
   # Optional: check the seed and grounding against their pins; writes nothing.
   "$PB_PY" scripts/finish_adds1125.py --step bind-seed --stage-dir "$PB_STAGE" \
     --audit-seed "$PB_SEED" --grounding "$PB_GROUNDING"
   "$PB_PY" scripts/finish_adds1125.py --step prepare --runs-root "$PB_RUNS" \
     --stage-dir "$PB_STAGE" --audit-seed "$PB_SEED" --grounding "$PB_GROUNDING"
   "$PB_PY" scripts/finish_adds1125.py --step install-references \
     --stage-dir "$PB_STAGE" --grounding "$PB_GROUNDING"
   # The lead supplies the authorized isolated judge login to these commands:
   # the lane's configuration directory and, for a keychain-token lane, its
   # CLAUDE_CODE_OAUTH_TOKEN and the AUDIT_ACCOUNT it logs in as
   # (scripts/run_audit_claude.sh, "Credentials").
   # In the live execution, the first 168 cases ran on 2026-12-01 (isolated
   # setup-token 2) before Max's 2026-12-03 upgrade ruling; install-references
   # then rebuilt the 2 changed prompts (scenario_117, scenario_122) and the
   # final 6 cases (the 4 remaining plus those 2) ran on 2026-12-03 via
   # isolated first-party ANTHROPIC_API_KEY under Max's d3512.
   export CLAUDE_CONFIG_DIR="$PB_JUDGE_CONFIG_DIR"
   "$PB_PY" scripts/finish_adds1125.py --step judge --stage-dir "$PB_STAGE"
   "$PB_PY" scripts/restate_gpt61sol_adjudications.py --stage-dir "$PB_STAGE" \
     --audit-seed "$PB_SEED"
   unset CLAUDE_CONFIG_DIR
   ```

5. Adjudicate, triage and record the judge provenance:

   ```bash
   "$PB_PY" scripts/finish_adds1125.py --step adjudicate --stage-dir "$PB_STAGE"
   "$PB_PY" scripts/finish_adds1125.py --step triage --stage-dir "$PB_STAGE"
   "$PB_PY" scripts/finish_adds1125.py --step provenance --stage-dir "$PB_STAGE"
   ```

   With no triage decision, `adjudicate` writes the restated record back unchanged. Triage recorded two pre-freeze law decisions (`scenario_028:state_refundable_credits`, PA Act 45 of 2025, `4c53fdca`; `scenario_122:state_income_tax_before_refundable_credits`, MN Laws 2026 ch. 128, `4a128852`) in the spec's `triage_adjudications` with `triage_decided_on = "2026-12-03"` and `triage_adjudications_written_on = "2026-12-03"`, then reran restate, `adjudicate`, `triage` and `provenance` and committed `docs/adds1125/judge_provenance.json` unedited (`cf261910`).
6. Set the spec's `snapshot_date = "2026-12-03"` and `release_tag = "dashboard-data-20261203"`, then export and freeze (`2935626c`):

   ```bash
   "$PB_PY" scripts/finish_adds1125.py --step export --stage-dir "$PB_STAGE"
   "$PB_PY" scripts/freeze_adds1125.py --stage-dir "$PB_STAGE" --dry-run
   "$PB_PY" scripts/freeze_adds1125.py --stage-dir "$PB_STAGE"
   ```

7. Check publication, date the verdicts, render and finalize. Two environments come first, and the worktree's `.venv` stays unchanged:
   - **The check / upgrade venv.** On 2026-12-03T21:57Z PyPI's newest `policyengine-us` was `2.165.7`, which moved two scored references (`scenario_117` AR and `scenario_122` MN state income tax). Rather than waiving the publication gate, Max ruled on 2026-12-03 to upgrade US references inside this release to `policyengine-us 2.165.7` (with `policyengine==6.1.2` installed via `--no-deps` in `results/local/adds1125/venv-upgrade-2.165.7` created via `uv venv --python 3.12 && uv pip install --link-mode=copy policyengine-us==2.165.7 pandas numpy && uv pip install --link-mode=copy --no-deps policyengine==6.1.2`). When `policyengine-us 2.165.8` landed on PyPI at `2026-12-04T02:15:18Z`, running `sweep_timing.py check` against a fresh `2.165.8` venv at `2026-12-04T02:51Z` verified all `1,984` outputs (`1,934` scored) are bit-identical (`max_abs_delta = 0.0`, `publication_check_2_165_8.csv`).
   - **The render.** `paper/render_paper.py` ran with Quarto `1.9.36` and `QUARTO_PYTHON=/Users/maxghenis/PolicyEngine/policybench/.venv/bin/python` (which includes the `docs` extra: `ipykernel`, `nbformat`, `nbclient`), with `PYTHONPATH=$PWD` and `JUPYTER_PREFER_ENV_PATH=1`, leaving the worktree's `.venv` unchanged.

   ```bash
   "$PB_PY" "$PB_AUDIT/scripts/sweep_timing.py" check --build "$PB_BUILD" \
     --snapshot "paper/snapshot/20260501/runs/$PB_RUN" --check-venv "$PB_CHECK_VENV"
   "$PB_PY" scripts/date_adds1125_judge_verdicts.py --stage-dir "$PB_STAGE"
   "$PB_PY" paper/render_paper.py
   "$PB_PY" scripts/freeze_snapshot.py --rendered-only
   "$PB_PY" scripts/freeze_adds1125.py --stage-dir "$PB_STAGE" --finalize
   ```

   The publication check reads PyPI, so only the lead runs it. It requires the `2026-12-03` build's three reference files (including its 50-record exclusion record, `1,934` scored outputs) to equal the committed snapshot copies byte for byte. `--finalize` requires the check's record to name PyPI's newest engine at its read, a read on or after `snapshot_date`, no scored output moved, and when the checked engine is newer than `2.165.7`, full sweep evidence (`scored_same == 1934`, a bound comparison CSV on disk matching `output_sha256`, and a verified non-editable `check_sweep` matching the committed builder). It also requires `snapshot_date` to be the day the frozen manifest states, and the stage's `predictions.csv.gz` and the frozen one to be the asset the freeze recorded.

## By hand

- **Run gates.** Gate 7 marks an output exhausted only when its last request used the whole ceiling (`completion_tokens == completion_budget_tokens == ceiling`). The build read no run's records for this. If the first `--step run-gates` fails gate 7 on a run, read that household's calls and rule before changing the check: a looser check needs a ruling. Gate 3's `live_calls` check rests on the harness's code (`_aggregate_call_provenance` counts a household's answered requests across its rounds); the build read no run's rows for it. If it fails on Carbon or Hydrogen, read that household's rows and ledger and rule before changing the check.
- **Per-run figures and the push rule.** Each exhausted output is a blank, which scores as a miss, so the branch states unpublished facts about the five rows in these places:
  - `docs/adds1125/spec.json`: each run's counts, spend, exhausted and blank outputs, and the reads they come from.
  - `docs/adds1125/run_gates.json`, once committed: each run's `repriced_usd` and each cap's bound.
  - `RULING_CAPS` in `scripts/run_gates_adds1125.py`: d2873's verified bound.
  - `tests/test_run_gates_adds1125.py`: the pins of Carbon's and Hydrogen's repriced totals and of d2873's verified bound, and the module docstring's account of each run's shape.

  A private file that the spec binds by sha256 would move only the first of these. The lead's rule (2026-11-26T11:58Z): the branch stays local until its final head passes the full suite and the last independent review; then the screen (`--dry`, then the push), the pull request, CI, the merge and the data release run in one sitting. No draft pull request and no early push. The release folder's `tools/screen_and_push.sh` passes these lines as ordinary lines as built, so the screen needs these figures in its extra-patterns file (the folder's `make-extra-patterns.sh`, run after the export) before the push.
- **The dating step's stop.** The freeze's dry run ends with a "Dating step:" line. If it says the record holds no decision on a re-opened case, `scripts/date_adds1125_judge_verdicts.py` will stop ("no committed decision is on a re-opened case") before it writes either file, so release 20261111's two waves stay unfilled. Rule before the freeze on relaxing that stop, so the step writes the evidence with the filled waves and no restatement file, and have a model other than the five review the change.
- **Test pins the freeze and the dating step move.** After the dating step, before the full suite, move these pins to the dated files, as Fable 5.2's `7bdfa564` and `8ded88fe` did:
  - `tests/test_adjudications.py` reads Fable 5.2's dating evidence (`docs/fable52/judge_verdicts_*.json`) and spec. `test_each_decision_records_the_verdict_it_reviewed_by_its_wave_release` pins the uncommitted waves to 2026-11-01 and 2026-11-11, which this release's dating step fills; afterwards only this release's triage wave, if any, is uncommitted. `test_published_verdicts_in_the_evidence_match_each_wave_release` pins the restated set to scenario_039's federal income tax and scenario_100's state refundable credits, which now carry what PR #260 published; afterwards it holds the decisions this release's triage wave decides anew, if any. The decision counts grow by one per triage decision.
  - The files that pin release 20261111's board, 52 models or its tag: `tests/test_paper_results.py`, `tests/test_snapshot_artifacts.py`, `tests/test_disclosures.py`, `tests/test_call_provenance.py`, `tests/test_build_references_upgrade_1022.py`, `tests/test_date_terra_judge_verdicts.py`, and `tests/test_notes.py`, which adds release 20261111 to the superseded releases. Run each after the freeze and move only the pins the five rows move.
  - `tests/test_freeze_adds1125.py` reads the spec's snapshot day from a MOCK copy, so committing the day moves no pin there.
  - Step 1's fill moves no pin: `tests/test_run_gates_adds1125.py` accepts Hydrogen's pair held or filled in full, and stops the gates on a pair filled in part (review r3, r3-round-diff-1).
  - If triage records a decision in the spec (step 5), one pin moves (review r2, r2-round-diff-3; review r4, r4-round-diff-1): `tests/test_finish_adds1125.py`'s `assert spec()["triage_adjudications"] == []` in `test_the_release_names_its_tag_base_and_five_models`. Make it state the decisions the spec records. The other tests that pair the spec with release 20261111's record or evidence, read from git at `BASE_COMMIT`, read a MOCK copy of the spec with an empty `triage_adjudications` (`no_triage_spec` in the freeze tests, `no_triage` in the dating tests, and `test_the_base_date_conventions_stay_without_a_triage_wave`), because that record holds no triage wave and a real decision would stop them ("this release decides the waves …").
- **Existing tests.** One existing test changed: `tests/test_reasoning_effort_override.py` counts eight freezers, the new freeze among them, and checks that its `main` calls `validate_treatment` before any write. The build ran only the new test files and the files its changes touch; the GPT-6.1 Terra and Gemini 4 Argon test files were not run. No existing script or data file changed, so they read nothing this branch changes (reasoned, not run).

## Completion record

- **Run gates & input pins:** completed before 2026-12-01 (`docs/adds1125/run_gates.json`, `docs/adds1125/input_pins.json`).
- **Judge waves & developer adjudications:** 168 cases on 2026-12-01 UTC (`isolated: setup-token 2`) and 6 cases on 2026-12-03 UTC (`isolated: first-party api_key`, Max's d3512; `0a67e924`, `c40d33b8`, `7a85ccae`); added `scenario_028` PA Act 45 of 2025 adjudication (`4c53fdca`).
- **Engine upgrade (`2.60.0` → `2.165.7`) & re-judging:** built `reference_audit/2026-12-03-engine-upgrade/reference-build/` (`1e5db415`, `8cd73b5d`), re-judged the 2 changed scored cases (`scenario_117`, `scenario_122`), added `scenario_122` MN Laws 2026 ch. 128 adjudication (`4a128852`), and updated provenance (`cf261910`).
- **Export, freeze, dating, paper render & finalize:** `5a3c6f7e`, `2935626c` (`dashboard-data-20261203`, 57 models, 1,934 scored outputs), `f9aed969` (Quarto `1.9.36`), `8f41ca4d` (release note), `a0c91807` (`origin/main` merge at `df273521`), `851118a0` (sensitivity rescoring, moved test pins, full pytest `10,730 passed, 78 skipped, 0 failed`, app tests `230 pass, 0 fail`).
- **Pre-publication reviews (round 1 at `851118a0`) and fixes:**
  - **Claude Opus 5.5** (`641d30ba-0ca3-470a-ae5d-7c2ed6301208`, **AGREE WITH CHANGES**): flagged P0 (`policyengine-us 2.165.8` landed on PyPI at `2026-12-04T02:15:18Z`), P1s on `scenario_120`'s paper wording + evidence generator, 16-vs-2 excluded rechecks phrasing, balanced operator/reviewer disclosure, `design.md` stale text, and note voice/README hash/docstring P2s.
  - **GPT-6.2 Sol** (`20261203-211736-pb-adds1125-r1`, **AGREE WITH CHANGES**): flagged P1s on `install-references` ordering & prompt-hash binding, `verify_publication_record` strict sweep proof for newer engines, `design.md` runbook, and restoring full historical recompute in `test_notes.py` and `judgeTextErrata.test.ts` against `e61eea4c`, plus P2s on `#310` dtype parity, `prepare --early`, and public copy wording.
  - **Resolved at `35dacf07` (verified: full pytest `10,732 passed, 78 skipped, 0 failed`; app tests `232 pass, 0 fail`):** ran `sweep_timing.py check` against `policyengine-us 2.165.8` at `2026-12-04T02:51Z` (all 1,984 outputs bit-identical, `publication_check_2_165_8.csv`), committed `check_defect_still_fixed.py` + split `paper_results.py` into exact-corrected vs fixed-but-moved (`scenario_120`), hardened `finish_adds1125.py`, restored full `e61eea4c` tests in `test_notes.py` and `judgeTextErrata.test.ts`, and re-rendered/finalized.
- **Pre-publication reviews (round 2 at `35dacf07`) and fixes:**
  - **Claude Opus 5.5** (`8a19b97c-0099-4122-98ab-ae63fd39a0c7`, **AGREE WITH CHANGES**): flagged P0 (empty `engine_upgrade_check_scope_sentence` rendered raw `{python}` in paper HTML/PDF) and P1 (`index.qmd:1155` October 23 paragraph used `r22.engine_upgrade_date`/`policyengine_us_version` instead of `r22.last_engine_upgrade.*`), plus P2s on `> $1` recheck wording, `install_references` verdict archival, note voice/ranks, README file list, `conventions_sha256` verification, errata docstring, and test hygiene.
  - **GPT-6.2 Sol** (`20261203-215939-pb-adds1125-r2`, **AGREE WITH CHANGES**): flagged P1s on `install_references` archiving stale verdicts before `prepare_audit` + interrupted-install retry gate, CSV row validation against pinned build in `verify_publication_record`, and two CI blockers (`fetch-depth: 0` missing on the `app` CI checkout and `ruff format --check`), plus P2s on `design.md`, `#310` `read_reference_csv` in `resolve_base`, and `benchmark_card.md`.
  - **Resolved:** folded `engine_upgrade_timing_sentence` + `engine_upgrade_check_scope_sentence` into non-empty `engine_upgrade_publication_sentence`, fixed `r22.last_engine_upgrade.*` and `> $1` wording in `paper/index.qmd`, added `fetch-depth: 0` to `.github/workflows/ci.yml`'s `app` job, pre-quarantined stale verdicts before `prepare_audit` + added interrupted-install resume in `finish_adds1125.py`, validated newer-engine comparison CSV rows against the pinned build, routed `resolve_base` through `read_reference_csv`, verified `conventions_sha256` and active-participant inputs in `check_defect_still_fixed.py`, formatted all Python files with `ruff format`, updated docs/note/errata docstring, re-rendered paper HTML+PDF, and re-finalized.
