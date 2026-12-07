# Reference upgrade, December 6, 2026

This directory records how PolicyBench's US references move from `policyengine-us 2.165.7`
to `policyengine-us 2.173.0` for release `dashboard-data-20261206` (adding Amazon Ergo 1.0).
`2.173.0` was the newest PyPI release when PolicyBench began sweeping the references
(`verification/sweep_timing.json`): installed at 21:54:49 UTC on 2026-12-06, with the
first sweep output written at 21:56:42 UTC (`22,874` wheel files verified).

The base is release `dashboard-data-20261203` (PR #326, `b4984059`): the `2.165.7`
references and the 50-record exclusion record.

Of the 1,984 outputs:
- 2 scored outputs change, and both are approved (table below).
- 18 excluded outputs differ from the values they were decided on by more than $1.
  Each was rechecked, and each stays excluded at its decided value. Two moved since
  `2.165.7`: `scenario_093` Missouri state income tax (`-$47.00`, `policyengine-us#11734`)
  and `scenario_108` Wisconsin state refundable credits (`+$171.12`, `policyengine-us#11695`).
- No exclusion is regenerated, and nothing is newly excluded.

The exclusion record keeps its 50 records, so every model stays scored on the same
1,934 outputs; two of their references change.

| Output | Fix | 2.165.7 | 2.173.0 | Law |
|---|---|---|---|---|
| `scenario_064` (WI) state income tax before refundable credits | #11695 | $4,599.62 | $4,500.59 | Wis. Stat. § 71.05(6)(b)19, 35, 38, and 42 (Schedule SB line 6) allows filers to subtract 100% of after-tax medical care insurance premiums |
| `scenario_091` (WI) state income tax before refundable credits | #11695 | $878.52 | $789.81 | Wis. Stat. § 71.05(6)(b)19, 35, 38, and 42 (Schedule SB line 6) allows filers to subtract 100% of after-tax medical care insurance premiums |

Both changes reflect long-standing Wisconsin law enacted before the 2026-07-03 reference
freeze (`verification/wi_medical_subtraction_audit.md` documents the statutory and
`policyengine-us` input-schema check, why `scenario_064` excludes adult `Dependent 1`'s
`$780` person-level premium under Wis. Stat. § 71.05(6)(b), and a 58-model
alternative-reading sweep showing 0 of 58 models land within `$1` of the `$4,451.07`
dependent-included alternative or `$789.81`/`$701.11` on `scenario_091`). PolicyBench
weights each output by its average household-income impact (`state_income_tax_before_refundable_credits`
carries `0.06` percentage points per scored household, vs. `0.052 pp` unweighted across
1,934 outputs). Across all 58 models, rankings are unchanged; three incumbents'
impact-weighted exact-match scores shift by ±0.06 pp (`gemini-4-neon` -0.06 pp on
`scenario_091`, `claude-opus-5` -0.06 pp and `grok-4.3` +0.06 pp on `scenario_064`).

## Files

- `final_actions.json` (sha256 `ed8342ae…`): reviewed actions for the 2 approved moves
  and 18 excluded rechecks.
- `scripts/build_references_upgrade.py` (sha256 `95a163bf…`): builder against release
  `20261203` (`b4984059`).
- `scripts/sweep_timing.py`: PyPI sweep timing and publication check.
- `scripts/narratives_upgrade.py` (sha256 `c4af6e07…`): reference narrative rewriter
  (produces `us_case_reference_explanations.csv` sha256 `28abbabe…` on release
  `20261203`'s explanations).
- `hand_corrected_narratives.json` (sha256 `fdd7a20b…`) and `.md`: reference narratives
  for the 2 changed outputs.
- `reference-build/`: `computed.csv`, `reference_outputs.csv` (`8da32dae…`),
  `reference_outputs.csv.meta.json` (`1f512a10…`), `reference_exclusions.json`
  (`f697f535…`), and `reference_traces.json`.
- `verification/sweep_timing.json`, `verification/build_receipt.json`,
  `verification/wi_medical_subtraction_audit.md`, `verification/publication_check_2_174_0.csv`,
  and `verification/publication_check_2_175_0.csv`: sweep timing, wheel-integrity
  record, statutory/alternative-reading audit for the two Wisconsin moves, and
  publication checks confirming `policyengine-us 2.174.0` and `2.175.0` match
  `2.173.0` on all 1,984 outputs (`max_abs_delta = 0.0`). In `sweep_timing.json`, the first-pass
  `computed.csv` (`1bf2487c…`) and `reference-build/computed.csv` (`e064561b…`) have
  bit-identical `2.173.0` `recomputed` values on all 1,984 rows; only the `frozen`
  baseline column differs on `scenario_117` (AR) and `scenario_122` (MN) because the
  first pass compared against release `20261111` (`2.60.0`) before the builder was
  pointed at release `20261203` (`2.165.7`). The `2.175.0` check sweep's `exit_code: 1`
  is the expected return code of `build_references_upgrade.py --actions <empty>` whenever
  any output moves from the `2.165.7` base, after writing `computed.csv`.
- `scripts/check_defect_still_fixed.py` and `evidence/pe2.173.0_defect_check.json`:
  verifies `scenario_120` still has `r02_ira_219g` fixed on `2.173.0` (the other four
  `reference_engine_defect` exclusions — `scenario_005`, `scenario_052`, `scenario_080`,
  and `scenario_081` — match their previously verified fixed values on `2.173.0`).
