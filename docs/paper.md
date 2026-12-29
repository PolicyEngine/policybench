---
title: Reading the paper
---

# Reading the paper

The canonical PolicyBench manuscript is the Quarto source at
[`paper/index.qmd`](https://github.com/PolicyEngine/policybench/blob/main/paper/index.qmd).
It builds against:

- `paper/snapshot/20260501/` — the dated snapshot directory with
  scenarios, reference outputs, impact summaries, frozen run-level dashboard
  exports under `runs/`, the rendered PDF/web manuscript hashes, and the
  `manifest.json` provenance index.
- `app/src/data.artifact.json` — the pointer to the live GitHub release asset.
  `tests/test_snapshot_artifacts.py` checks it against the manifest's
  `live_dashboard_artifact`. Separately, it combines the frozen exports under
  `runs/` and checks their SHA-256 against `published_dashboard_artifact.sha256`.

## Rendered outputs

- PDF: [`app/public/paper/policybench.pdf`](https://policybench.org/paper/policybench.pdf)
- Web: [`app/public/paper/web/`](https://policybench.org/paper/web/)
- Both rendered artefacts are sha256-pinned in
  `paper/snapshot/20260501/manifest.json` under `rendered_paper_artifacts`.
- The /paper page takes its snapshot date, response window and manuscript
  `?v=` keys from `app/src/paperSnapshot.json`, which
  `scripts/freeze_snapshot.py` writes from the manifest (including with
  `--rendered-only`).

## What to cite

For methodology, scope, response contract, scoring rule, and limitations, cite
[`paper/index.qmd`](https://github.com/PolicyEngine/policybench/blob/main/paper/index.qmd)
at the snapshot date. The `docs/` site does not repeat the manuscript, except
for the [list of the facts that prompts leave open](open_facts.md), which is
also its Appendix B. The site carries the operational runbook
([`results.md`](results.md)), the normative benchmark card
([`benchmark_card.md`](benchmark_card.md)), the account of [how PolicyBench
decided which answers count](open_facts_method.md) and the
[disclosures](disclosures.md).

## Reproducibility checklist

The manifest at `paper/snapshot/20260501/manifest.json` lists:

- `source_run_artifacts` and `committed_snapshot_artifacts`, covering the
  source-run dashboard exports, snapshot CSV hashes, and per-run compact
  artefacts (`runs/<run_label>/`) including
  `predictions.csv.gz` with raw provider responses wherever the transport
  exposed them. The board rebuild omitted raw responses from Claude Fable 5's
  [synchronous run](latency_replay_audit.md). The paper's reproducibility note
  lists the other gaps, including 78 GLM-5.3 rows and 64 Kimi K3 rows.
- `published_dashboard_artifact` and `live_dashboard_artifact`, with the
  pinned release URL, byte count, and sha256 for each dashboard payload
- `rendered_paper_artifacts`, with the rendered PDF and web bundle hashes
- `reference_output_refresh`, with the policyengine-us version behind the scored
  references (2.276.19 in this snapshot) and the policyengine.py version it
  records for provenance. Its dataset fields name the reference runtime's
  default dataset (build populace-us-2024-spm-20260915, from the policyengine.py
  6.1.2 bundle), which reference computation does not read: PolicyBench works
  out 83 scored references from the whole dollars that the questions show, sets
  42 to another value than policyengine-us 2.276.19's, each for a reason that
  the reference sidecar gives, and computes each of the others with
  `policyengine_us.Simulation` from the household's own listed inputs, the
  eleven publication conventions, the Maryland output-scope adapter and the
  scenario builder's stated-hours alias, as the reference sidecar's
  `engine_upgrade` revision pins them (`fix_modules`, `builder`)
- `household_dataset`, with the build the households were drawn from
  (populace-us-2024-5da5a95-20260611), its URI and sha256, as the run's
  `scenarios.csv.meta.json` records them
- `population_weight_artifact`, with the committed scoring-weight path and
  sha256
- `audit_annotation_artifacts`, with the row and case audit file hashes. The
  frozen annotations cover 11,015 scored rows whose legacy threshold score is
  below 1: 11,008 of 11,008 exact-match misses and seven exact hits. Another
  3,974 scored rows have bounded score below 100 but were outside that selection
  and are not annotated. A judge_provenance block tallies which judge model
  produced each case verdict.
- `reference_exclusions`, with the outputs removed from scoring for every model
  and the file's hash. There are none in this snapshot: all 1,984 outputs per
  model are scored. The last snapshot removed 143
- `reference_readings`, with the file that lists every accepted answer of the
  240 outputs in 86 households that have several (`reference_readings.json`)
- `reproducibility_notes`, covering model-alias instability and what is not
  retained locally (LiteLLM cache, since it is a generated request cache)

A third party can verify the leaderboard numbers against the committed
`reference_outputs.csv` files without rerunning the benchmark, and can rerun
the benchmark by pointing `policybench eval-no-tools-chunked` at the same
scenarios.
