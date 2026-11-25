# Board additions release: driver design

The release driver is `scripts/finish_adds1125.py`; `scripts/freeze_adds1125.py` freezes its bound stage, and `scripts/date_adds1125_judge_verdicts.py` dates the verdicts the frozen record names. The release adds five supervised runs to release `dashboard-data-20261111` (PR #260, squash `e61eea4c`): Gemini 4 Carbon, Gemini 4 Hydrogen, GPT-6.2 Sol, GPT-6.2 Astra and Gemini 4 Neon. Max ruled d3310 on 2026-11-25: "i want to publish new models as theyre ready rather than waitint to bundle". The five runs had finished, so one release carries all five. It installs no reference build and rules no exclusion. The board has 57 models, 1,984 requested outputs, 50 exclusions and 1,934 scored outputs per model. This document describes the release machinery. The lead writes every statement about the resulting scores, judgments and checks.

## Inputs and pins

| Input | Pin |
|---|---|
| Base release | `dashboard-data-20261111`; payload sha256 `b171cf6c7f62283c3dd499e78d4e54be7834ecbf1ed6f2c1061cf664e86c2b1d` (141,238,562 bytes); `BASE_COMMIT` `e61eea4ca98eee51473e86990f5788410d3e028c` |
| References | release 20261111's five files (`BASE_REFERENCE_SHA256`): the policyengine-us 2.60.0 build release 20261027 installed, and the 50-record exclusion record `7b965a30…` |
| Publication record | `reference_audit/2026-10-22-engine-upgrade/verification/sweep_timing.json` names the 2026-10-22 build's own files: its CSV and metadata, which are release 20261111's, and its 49-record exclusion record `91408c0f…`, which release 20261111's record extends with d2180's. `BUILD_REFERENCE_SHA256` pins those three; `verify_publication_record` holds the record to them |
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

The driver forks `finish_fable52.py`; `tests/test_finish_adds1125.py` holds 72 of its functions identical to Fable 5.2's code, docstrings aside. That keeps the judge identity and per-case schema gates, the judge transcript and provenance gates, the by-model guards and the reader that opens only the bound combined `us/predictions.csv`, the export's scratch copy and promotion of every bound file triage changed, `require_release_stage`, the receipt's repository-input bindings, the seed binding and `committed_amendments`. `RELEASE_TAG` (`dashboard-data-20261126`) has one definition, in the driver; the spec and the freeze must agree with it. Template v2 (`JUDGE_TEMPLATE_VERSION = 2`) renders every new or re-opened case; a carried verdict keeps its sidecar's version and its seed bytes. A carried verdict without its sidecar is refused; a new one without a bound sidecar, or on another template version, stays pending and is set aside. `CARRIED_USAGE` keeps Fable 5's published usage. PR #230's rule prices an uncosted row only when it recorded both token counts, and PR #231's call-provenance columns must survive the fold. Claude rows pass through unchanged (#261 changed only how new Anthropic runs count thinking tokens; none of the five is a Claude model).

Removed, because they served only Max's ruled exclusion d2180: `--step install-exclusions`, the ruled half of `--step adjudicate-exclusions` (now `--step adjudicate`, which appends triage decisions only), the spec's `proposals`, `record_edits`, `derivation_insert`, `decided_on`, `wave_sentence`, `adjudications`, `restated_adjudications` and `adjudications_written_on` keys (a spec naming any of them is refused), `spec_records`, `build_release_exclusions`, `write_release_exclusions`, `release_exclusions_sha256`, `exclusion_entry`, the stage's `exclusions_installed` record, and export's scope export (`exclusion_scope_problems`). Every step instead holds every staged reference file, the exclusion record included, to release 20261111's bytes (`verify_reference_pins` takes no override). With the base's record, export's incumbent checks run on the release payload itself: every incumbent's `modelStats` must be release 20261111's byte for byte, and so must the rest of what incumbents share with the base (`base_restoration_problems`).

Added:

- `scripts/run_gates_adds1125.py` and `--step run-gates`: the eleven run-folder gates below.
- `require_new_model_costs`: every new model's row must carry a finite `costUsd` above zero, and export prints each beside the spec's gated spend for the lead to compare. PR #273's `require_published_costs` is not on main, so the driver carries this equivalent check for the five new rows; the incumbents are held byte for byte.
- `discover_new_models` reads each run's folder from the spec's run block (`<runs>/<slug>/run`), since the five runs sit in separate run roots.
- The freeze requires `release-ready.json` to bind the committed `run_gates.json` and reruns `verify_run_gate_pins`.
- The dating step fills release 20261111's two waves (2026-11-01 and 2026-11-11), which its evidence left without a commit, from PR #260's merge, as the Terra release filled the 2026-10-14 wave.

## The run-folder gates

`--step run-gates` reads each run folder and the spec and writes `docs/adds1125/run_gates.json`. It refuses before reading a run when the spec holds a `[LEAD: …]` placeholder in any spelling, a run figure of the wrong type, a block or cap without its sources, or a cap other than Max's ruling (`RULING_CAPS` in `scripts/run_gates_adds1125.py`: d2873 $60 with read r1's verified $54.495381, d3214 $40, d3251 $120), or when a `POLICYBENCH_*` override is set. The step checks each run path's shape (`run_paths`) and passes the rulings to the gates. `prepare` reruns the gates and requires the committed record; export and the freeze require the record's caps to be the spec's and Max's rulings, so a caps edit after prepare stops them; `pin-inputs` and `export` require the pinned `predictions.csv` and `run_state.json` to be the files the record gated. `tests/test_run_gates_adds1125.py` builds a mock run in each of the five runs' shapes (Carbon's JSON contract, Hydrogen's tool contract, GPT-6.2's 128,000 ceiling and Neon's start at its ceiling, each under its launcher's log lines) and plants a fault for each check of each gate, on every shape the fault applies to.

| Gate | Holds |
|---|---|
| 1 supervisor history | one start line at the spec's head on a clean tree; no resume, continue or stop line; no `===` line of a kind a run that went start to finish never writes (a WARNING, SIGNAL, NO GROUP, REFUSED or `=== EXIT:` line among them); the log ends on its one exit line with rc 0, and where the launcher writes the exit line's head and tree (GPT-6.2, Neon), they are the spec's head and `dirty 0`; `failed_counts` empty |
| 2 spend | `spent_usd` is a number, equals the ledger total to the cent and the spec's figure to four places |
| 3 strict ledger parse | every line a JSON object in the writer's form, call keys present and unique, the spec's record count |
| 4 identity | every record names the model and route; the provider reports the route's last segment; only the spec's count of provider errors names no model; no estimated cost |
| 5 answer transport | tool runs: every response is a tool call (`submit_outputs` or `submit_explanations`) whose arguments pass the harness's schema; a response with `submit_explanations` alone only as an explanation repair; text beside a call is counted against the spec. JSON runs: no tool call. Every cell is the value and explanation the harness's extraction keeps, a tool run's from its tool arguments alone |
| 6 parse and empty responses | a response with no payload only where a request ended at its budget; JSON responses are outputs objects (a Markdown fence allowed); empty responses equal the spec's count |
| 7 budget sequence | each request opens at the card's start for its outputs, a retry follows a provider error at the same budget, an escalation follows a length-truncated request below the ceiling and doubles to at most the ceiling; an output marked `budget_exhausted_at_ceiling` is blank and follows a parse error with `completion_tokens == completion_budget_tokens == ceiling` (the records carry no `finish_reason`), and no request follows that one in its household; escalations and exhausted outputs equal the spec's |
| 8 sidecars and workload | the manifest's workload; each household's scenario hash, programs, response contract, model, ceiling and treatment equal the card's |
| 9 pricing | the config's rates equal the spec's; every costed record reprices to its ledger cost within $0.000001; the repriced total equals the spec's pin (Carbon's at November's $2/$10/$0.10) |
| 10 release cap | per ruling: runs repriced, plus each unknown-cost call at its whole input window and its output budget (never $0), plus spend outside the runs, at most the cap and at most a verified bound where the spec names one; the step prints each bound |
| 11 prediction equality | the folder holds only the supervisor's files and no retry or row-repair artifact sits beside it; `predictions.csv` holds the household files' rows in order, text columns exact and numbers within relative 1e-12 |

Latency columns are each row's share of its request; no gate reads them as a call's latency.

## Blank outputs

A blank answer stays blank: gate 11 and the layout check refuse any retry or row-repair output (`retry_eval.response_retry_units` and `row_repair.row_repair_targets` select blanks), and the fold copies each run's cells as text. The audit builds a case only where some model is wrong. A case whose every wrong row is blank is `parse_failure_only`: it gets no prompt, no case folder and no verdict, and collection classifies its rows deterministically (`budget_exhausted_at_ceiling` where the run recorded it, `parse_contract_failure` otherwise). A case with a numeric wrong answer and a new model's blank goes to the judge with the blank listed as "missing"; collection keeps a recorded `budget_exhausted_at_ceiling` whatever the judge says (`audit._row_failure_source`), and such a case is re-opened and needs a new verdict like any other. `verify_verdict_inventory` refuses a judged case without a bound verdict.

## Command sequence

Run from the release worktree's root with provider keys unset in every step but the judge:

```bash
cd ~/PolicyEngine/policybench-wt/board-adds1125
export OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" LITELLM_LOCAL_MODEL_COST_MAP=True
unset OPENAI_API_KEY GEMINI_API_KEY GOOGLE_API_KEY ANTHROPIC_API_KEY
PB_PY="$PWD/.venv/bin/python"
PB_RUNS=~/PolicyEngine/policybench/results/local
PB_SEED=~/reviews/policybench-fable-5-2/worktree-results/stage/audit
PB_GROUNDING=~/PolicyEngine/policybench/results/local/unified_audit/grounding.csv
PB_STAGE="$PWD/results/local/adds1125/stage"
PB_AUDIT="$PWD/reference_audit/2026-10-22-engine-upgrade"
PB_BUILD="$PB_AUDIT/reference-build"
PB_CHECK_VENV="$PWD/results/local/adds1125/publication-check-venv"
```

1. Fill the spec's one run placeholder, `runs.hydrogen.responses_with_text`: [LEAD: the number of Hydrogen's tool responses that carry content text beside the call, and its source]. Commit the spec.
2. Run the gates and commit their record:

   ```bash
   "$PB_PY" scripts/finish_adds1125.py --step run-gates --runs-root "$PB_RUNS"
   ```

   The step prints each ruling's bound. [LEAD: the bounds it printed and the commit of `docs/adds1125/run_gates.json`.]
3. Pin the run files and commit `docs/adds1125/input_pins.json`:

   ```bash
   "$PB_PY" scripts/finish_adds1125.py --step pin-inputs --runs-root "$PB_RUNS"
   ```

4. Prepare and judge:

   ```bash
   # Optional: check the seed and grounding against their pins; writes nothing.
   "$PB_PY" scripts/finish_adds1125.py --step bind-seed --stage-dir "$PB_STAGE" \
     --audit-seed "$PB_SEED" --grounding "$PB_GROUNDING"
   "$PB_PY" scripts/finish_adds1125.py --step prepare --runs-root "$PB_RUNS" \
     --stage-dir "$PB_STAGE" --audit-seed "$PB_SEED" --grounding "$PB_GROUNDING"
   # The lead supplies the authorized isolated judge login to these commands.
   export CLAUDE_CONFIG_DIR="[LEAD: the isolated judge login's configuration directory]"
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

   With no triage decision, `adjudicate` writes the restated record back unchanged. If triage stops on flags or unresolved rows, record each permitted decision in the spec's `triage_adjudications` with `triage_decided_on` [LEAD: YYYY-MM-DD] and `triage_adjudications_written_on` [LEAD: YYYY-MM-DD, on or after that day and each of its cases' verdict days, no later than the day `adjudicate` runs]; put the staged record back to release 20261111's (`git show e61eea4c:annotations/us_full_run_20260612_policyengine_4_16_1_populace/us_adjudications.json`), rerun the restate script, then `adjudicate`, `triage` and `provenance`. Commit `docs/adds1125/judge_provenance.json` with its generated note unedited.
6. Set the spec's `snapshot_date` [LEAD: the UTC day of the freeze, YYYY-MM-DD], commit it, then export and freeze:

   ```bash
   "$PB_PY" scripts/finish_adds1125.py --step export --stage-dir "$PB_STAGE"
   "$PB_PY" scripts/freeze_adds1125.py --stage-dir "$PB_STAGE" --dry-run
   "$PB_PY" scripts/freeze_adds1125.py --stage-dir "$PB_STAGE"
   ```

7. Check publication, date the verdicts, render and finalize:

   ```bash
   "$PB_PY" "$PB_AUDIT/scripts/sweep_timing.py" check --build "$PB_BUILD" \
     --snapshot "$PB_BUILD" --check-venv "$PB_CHECK_VENV"
   "$PB_PY" scripts/date_adds1125_judge_verdicts.py --stage-dir "$PB_STAGE"
   "$PB_PY" paper/render_paper.py
   "$PB_PY" scripts/freeze_snapshot.py --rendered-only
   "$PB_PY" scripts/freeze_adds1125.py --stage-dir "$PB_STAGE" --finalize
   ```

   The publication check reads PyPI, so only the lead runs it. It requires the build's three reference files to equal the `--snapshot` copies byte for byte; the build's exclusion record holds 49 records and the run directory's 50 (d2180's among them), so it takes the committed build itself, as release 20261111's lead passed it, and counts d2180's output as scored. `--finalize` requires the check's record to name PyPI's newest engine at its read, a read on or after `snapshot_date`, and no scored output moved (`verify_publication_record`).

## Completion record

[LEAD: each step's UTC start and end, its commit, and the suites run at the final head.]
