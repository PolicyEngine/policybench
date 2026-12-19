# Reference upgrade, December 17, 2026

This audit prepares the US references for the board release that adds GPT-6.3
Astra. It upgrades [dashboard-data-20261206](https://github.com/PolicyEngine/policybench/commit/4246d1217d4a58cdf409789c03567c9a30a80fdd)
directly from `policyengine-us 2.173.0`. That release has 1,984 outputs, 1,934
scored and 50 excluded. The new revision will be its seventh
`engine_upgrade`.

The [December 12 audit](../2026-12-12-engine-upgrade/README.md) used
`2.222.7` and was never published. Later sweeps found a correction to New
Jersey refundable credits and a change to Arizona SNAP under the FY2027
schedule. This audit supersedes that build to incorporate the correction
and retain the benchmark's FY2026 SNAP schedule.

The references are computed on `policyengine-us 2.237.2`, the newest PyPI
release when the sweep ran. The [draft actions](draft_actions.json) leave
all four lists empty, so the first sweep names every output that needs a
decision. The [final actions](final_actions.json) record those decisions.

## Scored outputs

The sweep moved three scored outputs, and the owner approved all three.
An amount moves if the difference exceeds $1 in absolute value. Any
change in a binary flag counts. No other output moved, scored or
excluded, by any amount.

| Scenario | State | Output | December 6 | Approved | Upstream |
|---|---|---|---:|---:|---|
| `scenario_064` | WI | State income tax before refundable credits | $4,500.59 | $4,499.41 | [#11879](https://github.com/PolicyEngine/policyengine-us/pull/11879) |
| `scenario_091` | WI | State income tax before refundable credits | $789.81 | $790.98 | [#11879](https://github.com/PolicyEngine/policyengine-us/pull/11879) |
| `scenario_095` | NJ | State refundable credits | $0.00 | $265.60 | [#10525](https://github.com/PolicyEngine/policyengine-us/pull/10525) |

The [decisions](verification/fix_guard_questions.md) carry forward both
Wisconsin approvals from December 12. The New Jersey change corrects the
earned income tax credit for a childless filer over 64. The
[hand-corrected narratives](hand_corrected_narratives.md) explain the
three amounts.

## Parameter holds

The [builder](scripts/build_references_upgrade.py) first holds Minnesota's
joint marriage credit floor at $48,000 for 2026. It then extends the
September 28 SNAP convention to two leaves before applying the inherited
reform and its checks. The new metadata revision records all three holds
in `parameter_holds`.

| SNAP parameter in policyengine-us 2.237.2 | September 30 | October 1 before hold | October 1 through December 31 after hold |
|---|---:|---:|---:|
| `gov.usda.snap.income.deductions.excess_medical_expense.standard.AZ` | $145 | $160 | $145 |
| `gov.usda.snap.income.deductions.utility.standard.main.CA` | $663 | $686 | $663 |

The [port notes](verification/fix_ports.md) identify the parameter files
and dates. Arizona SNAP in `scenario_079` must stay at $2,376. The
California update affected no output in the earlier sweeps.

## Excluded outputs and engine defect checks

The builder compares each excluded output with its decided value.
Differences outside tolerance require explicit review. The December 6
record includes five exclusions for `reference_engine_defect`. The
[scenario 120 check](scripts/check_defect_still_fixed.py) tests the
traditional IRA deduction with positive IRA and 401(k) contributions.
The remaining four cover federal income tax in `scenario_005` and
`scenario_052`, SNAP in `scenario_080` and state income tax in
`scenario_081`.

## Build and publication record

| Record | Result |
|---|---|
| Wheel | `policyengine-us 2.237.2`, uploaded to PyPI 2026-12-17T19:12:49Z, with 18,371 installed files verified against the wheel's record |
| Sweep | Installed 2026-12-17T19:53:29Z, first output 2026-12-17T19:55:56Z, PyPI read 2026-12-17T19:56:04Z with 2.237.2 still the newest |
| Scored moves | Three of 1,934: `scenario_064` 4499.41259765625, `scenario_091` 790.9827270507812 and `scenario_095` 265.6000061035156 |
| Exclusions | 18 rechecked, none regenerated, none added, 50 in total. The engine gives every excluded output the amount it gave on `2.173.0` |
| Defect check | [scenario 120](evidence/pe2.237.2_defect_check.json) passes |
| Final build | 2026-12-17T19:59:31Z to 2026-12-17T20:01:40Z, exit 0. Its `computed.csv` equals the first sweep's byte for byte |
| First publication check | 2026-12-17T20:02:36Z. PyPI's newest release was still 2.237.2. The check runs again on publication day |

| File | SHA-256 |
|---|---|
| `final_actions.json` | `f8a067b061c77d3f68b7b8aa8ee5954e93b5841ecb5b0bf9b7f6eb3ea6297cbb` |
| `scripts/build_references_upgrade.py` | `9b8d66e24099cc7731cb4d4e79e5fc290ed51c9b39375b604db52c5c212036c7` |
| `reference-build/computed.csv` | `403dd8e536e0d242af404452fa12749cac5e2639511ce2a48c8012bd22bf70ac` |
| `reference-build/reference_outputs.csv` | `bbb45237757ae2d93480a61f7dc727b887b6f9dc6394c4eb1bd3c7853fb50d6a` |
| `reference-build/reference_outputs.csv.meta.json` | `5ca605f629a39b8b59c5bb98bcdb5c54d88ad2b589feac1c4bc65f872a5d042e` |
| `reference-build/reference_exclusions.json` | `91e5e61a2e9fa3ff2afa9e8721b2847337ef0affbf4320d4f85a21719ca6776c` |
| `reference-build/reference_traces.json` | `e1f5030244d2dcdfcf42afc942ebea97f88a60248e9791fecad88984ea64f0cf` |
| `verification/build_receipt.json` | `9e54816820ccaa170defd47cbef2a34680a50552cab806cf8d8ee1b7008c2b83` |
| `hand_corrected_narratives.json` | `631e38130ad1a09fb141e3b676d5670aca2b2d40d145adbfae4c251e0d689678` |

## Reproduction

Use the pinned December 6 inputs and a Python 3.12 environment with the
engine named in the actions. Run from the repository root with the
checkout on `PYTHONPATH`. Each build needs an empty output directory.

1. Use [sweep_timing.py](scripts/sweep_timing.py) with `run` for the draft
   builder invocation. Pass `--actions` pointing to `draft_actions.json`
   and `--allow-draft`. The builder writes `computed.csv` before refusing
   unresolved moves. Use `sweep` with that first output to record the
   wheel verification, macOS file birth times and PyPI release history.
   Preserve the first builder hash and the post-sweep PyPI read.
2. Review the outputs and defect evidence. Record the decisions in
   `final_actions.json`. Use `run` for the final build, retaining the
   receipt, timing and reference files. A byte-for-byte rebuild needs
   the recorded `--regenerated-at` timestamp.
3. Run [narratives_upgrade.py](scripts/narratives_upgrade.py) with the
   new reference directory, December 6 explanations and
   [hand-corrected text](hand_corrected_narratives.json). The script
   rewrites only the three approved explanations without a model call.
4. At publication, run `sweep_timing.py check` against the build and
   snapshot. If PyPI has a newer release, verify it and compare all
   1,984 outputs. Any scored difference stops publication.
