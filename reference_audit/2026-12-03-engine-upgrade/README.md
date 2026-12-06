# Reference upgrade, December 3, 2026

This directory records how PolicyBench's US references move from `policyengine-us 2.60.0`
to `policyengine-us 2.165.7` for release `dashboard-data-20261203`. `2.165.7` was the
newest PyPI release when PolicyBench began sweeping the references
(`verification/sweep_timing.json`): installed at 22:03:18 UTC on 2026-12-03, with the
first sweep output written at 22:04:34 UTC (`22,734` wheel files verified).

The base is release `dashboard-data-20261111` (PR #260, `e61eea4c`): the `2.60.0`
references and the 50-record exclusion record (including d2180's Minnesota renters
credit exclusion on `scenario_122`).

Of the 1,984 outputs:
- 2 scored outputs change, and both are approved (table below).
- 16 excluded outputs differ from the values they were decided on by more than $1.
  Each was rechecked, and each stays excluded at its decided value. Two moved since
  `2.60.0` (`scenario_120` federal income tax, `-$92.97`, and `scenario_121` federal
  income tax, `+$10.98`), while `scenario_057` SSI moved by `-$0.001` (under $1).
- No exclusion is regenerated, and nothing is newly excluded.

The exclusion record keeps its 50 records, so every model stays scored on the same
1,934 outputs; two of their references change.

| Output | Fix | 2.60.0 | 2.165.7 | Law |
|---|---|---|---|---|
| `scenario_117` (AR) state income tax before refundable credits | #11286 | $7,984.53 | $7,936.45 | Arkansas Act 870 of 2019 (Ark. Code § 26-51-419(a)(1)) adopts IRC § 170 as of Jan 1, 2019 and does not apply the federal 0.5% charitable floor |
| `scenario_122` (MN) state income tax before refundable credits | #10872 | $1,025.54 | $1,034.99 | Minnesota Laws 2026, ch. 128, art. 1, sec. 4 (H.F. 2438, signed May 27, 2026) sets a 1% charitable deduction floor in Minn. Stat. § 290.0122, subd. 4(a) |

Both changes reflect law enacted before the 2026-07-03 reference freeze. Zero of the 57
models land within $1 of either the `2.60.0` or `2.165.7` values on either cell, so exact
match rates do not change for any model.

## Files

- `final_actions.json` (sha256 `799127b2…`): reviewed actions for the 2 approved moves
  and 16 excluded rechecks.
- `scripts/build_references_upgrade.py` (sha256 `3568e061…`): builder against release
  `20261111` (`e61eea4c`).
- `scripts/sweep_timing.py`: PyPI sweep timing and publication check.
- `scripts/narratives_upgrade.py` (sha256 `49df32c9…`): reference narrative rewriter
  (produces `us_case_reference_explanations.csv` sha256 `d7e4b259…` on release
  `20261111`'s explanations).
- `scripts/check_defect_still_fixed.py` and `evidence/pe2.165.7_defect_check.json`:
  reproducible check on `policyengine-us 2.165.7` confirming `r02_ira_219g` stays fixed
  on excluded `scenario_120` while `farm_rent_income` in NIIT moved its total by `-$92.97`.
- `hand_corrected_narratives.json` (sha256 `ce7b7ff2…`) and `.md`: reference narratives
  for the 2 changed outputs.
- `reference-build/`: `computed.csv`, `reference_outputs.csv` (`a958373c…`),
  `reference_outputs.csv.meta.json` (`3ca5ddf0…`), `reference_exclusions.json`
  (`160be080…`), and `reference_traces.json`.
- `verification/sweep_timing.json` and `verification/publication_check_2_165_8.csv`
  (sha256 `2295e8a2…`): sweep timing, wheel-integrity record, and post-freeze `2.165.8`
  check confirming all 1,984 outputs (`1,934` scored) are bit-identical (`max_abs_delta = 0.0`).
