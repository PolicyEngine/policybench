# Reference upgrade, December 12, 2026

This directory records how PolicyBench’s US references move from
`policyengine-us 2.173.0` to `policyengine-us 2.222.7` for the board
release that adds GPT-6.3 Astra. `2.222.7` was the newest PyPI release
when PolicyBench swept the references. PyPI received its wheel at
04:38:22 UTC on December 12, 2026. PolicyBench installed it at 07:22:58
and wrote the first sweep output at 07:35:08. A PyPI read at 07:36:35,
after the sweep, found no newer release. The engine check verified 18,116
wheel files ([timing record](verification/sweep_timing.json)).

The base is release [dashboard-data-20261206](https://github.com/PolicyEngine/policybench/commit/4246d1217d4a58cdf409789c03567c9a30a80fdd):
its `2.173.0` references and its 50-record exclusion record.

Of the 1,984 outputs:

- Two scored outputs change by more than $1. The owner accepted both
  ([scored outputs](#scored-outputs)).
- 18 excluded outputs differ by more than $1 from the values the
  exclusion record decided. PolicyBench rechecked each one, and each stays
  excluded at its decided value ([excluded outputs](#excluded-outputs)).
- Three more excluded outputs differ by less than $1, measured against
  the full-precision base values in `computed.csv`, all in Louisiana:
  state tax before refundable credits in `scenario_051` and
  `scenario_077`, and SSI in `scenario_057`.
- All 50 excluded outputs match the December 6 engine run, so no excluded
  output moved between `2.173.0` and `2.222.7`.
- The build regenerates no exclusion and adds none.

The exclusion record keeps its 50 records, so every model stays scored on
the same 1,934 outputs. Two of their references change.

For amounts, a move exceeds $1 in absolute value. Any change in a binary
flag counts. The tables list every move in
[computed.csv](reference-build/computed.csv), with amounts in dollars to
the nearest cent. The CSV retains the original precision.

## Scored outputs

Both outputs measure Wisconsin income tax before refundable credits.

| Scenario | 2.173.0 | 2.222.7 | Change | Upstream |
|---|---:|---:|---:|---|
| `scenario_064` | 4,500.59 | 4,499.41 | -1.18 | [#11879](https://github.com/PolicyEngine/policyengine-us/pull/11879) |
| `scenario_091` | 789.81 | 790.98 | +1.17 | [#11879](https://github.com/PolicyEngine/policyengine-us/pull/11879) |

The [new formula](https://github.com/PolicyEngine/policyengine-us/blob/12d14a0f26ebaf4195b275509bbb330cc3653be0/policyengine_us/variables/gov/states/wi/tax/income/wi_standard_deduction.py)
computes the standard deduction the way Wisconsin’s Form 1 Standard
Deduction Table does. It takes the midpoint of the filer’s $500 income
band and rounds the deduction to whole dollars. Earlier engines applied
the phase-out to exact income, as the
[December 6 traces](../2026-12-06-engine-upgrade/reference-build/reference_traces.json)
show.

- For `scenario_064`, Wisconsin income of $112,861.41 falls in the
  $112,500 to under $113,000 band. The joint deduction rises from
  $9,261.80 to $9,284. Taxable income falls from $100,099.60 to
  $100,077.41, and tax falls by $1.18.
- For `scenario_091`, Wisconsin income of $34,031.56 falls in the
  $34,000 to under $34,500 band. The single deduction falls from
  $12,290.61 to $12,264. Taxable income rises from $21,040.95 to
  $21,067.56, and tax rises by $1.17.

The [owner ruled](verification/fix_guard_questions.md) that both outputs
follow the engine’s Form 1 table method, and then
[accepted both changes](https://github.com/PolicyEngine/policybench/pull/349#issuecomment-7649954082).
The [Wisconsin convention](../2026-09-28/fixes/latest_c_wi_published_2026.py)
sets the standard deduction amounts that the department published before
the July 3, 2026 reference freeze and checks the bracket amounts. It
leaves the income lookup to the engine. Before the freeze, Wisconsin’s
[2025 Form 1 instructions](https://www.revenue.wi.gov/TaxForms2025/2025-Form1-Inst.pdf#page=15)
already directed most filers to the table (line 8 on page 15, table on
page 35).

The department’s server dates the
[2026 Form 1 instructions](https://www.revenue.wi.gov/TaxForms2026/2026-Form1-Inst.pdf#page=35)
November 24, 2026, after the freeze. Their table lists $9,284 and $12,264
for these two bands. The references do not rest on that table. The engine
reaches both amounts from the convention’s pre-freeze maximum deductions
and phase-out thresholds, applied at each band’s midpoint, and the 2026
table agrees with them.

## Excluded outputs

The decided column gives the value in the exclusion record, which the
references keep. The engine column gives the `2.222.7` value. It equals
the [December 6 run’s](../2026-12-06-engine-upgrade/reference-build/computed.csv)
on every row. [final_actions.json](final_actions.json) gives the reason
each output stays excluded.

| Scenario | State | Output | Decided | 2.222.7 |
|---|---|---|---:|---:|
| `scenario_002` | WA | Federal tax before refundable credits | 0.00 | 1,890.30 |
| `scenario_005` | CA | Federal tax before refundable credits | 106,505.90 | 108,525.58 |
| `scenario_020` | TX | Federal tax before refundable credits | 68,056.71 | 68,334.73 |
| `scenario_023` | CA | SNAP | 461.34 | 408.00 |
| `scenario_052` | TX | Federal tax before refundable credits | 104,211.41 | 104,225.26 |
| `scenario_056` | NJ | SNAP | 1,140.00 | 95.00 |
| `scenario_057` | LA | SNAP | 2,669.22 | 2,628.00 |
| `scenario_080` | PA | SNAP | 3,596.04 | 3,240.00 |
| `scenario_081` | MA | State tax before refundable credits | 8,238.41 | 8,232.90 |
| `scenario_093` | MO | State tax before refundable credits | 3,388.25 | 3,341.25 |
| `scenario_100` | MT | SNAP | 8,625.89 | 6,924.00 |
| `scenario_107` | OH | Federal tax before refundable credits | 0.00 | 211.23 |
| `scenario_108` | WI | State refundable credits | 271.39 | 442.51 |
| `scenario_112` | TX | SNAP | 287.68 | 0.00 |
| `scenario_118` | NY | SNAP | 2,903.94 | 2,400.00 |
| `scenario_120` | CT | Federal tax before refundable credits | 40,021.82 | 40,330.21 |
| `scenario_121` | SC | Federal tax before refundable credits | 0.00 | 886.32 |
| `scenario_121` | SC | State tax before refundable credits | 0.00 | 212.23 |

## Engine defect checks

Five exclusion records carry the reason `reference_engine_defect`. On
`2.222.7` the engine gives each one the same value as on `2.173.0`.

- The [scenario 120 check](evidence/pe2.222.7_defect_check.json) confirms
  a zero traditional IRA deduction with positive IRA and 401(k)
  contributions. Federal income tax before refundable credits stays at
  $40,330.21.
- The other four cover federal income tax in `scenario_005` and
  `scenario_052`, SNAP in `scenario_080` and state income tax in
  `scenario_081`.

Each of the five also names a second reason that a new engine release
does not settle, so all five stay excluded at their decided values.

## Minnesota marriage credit

Version `2.222.7` carries a $49,000 joint minimum for 2026 from a
schedule that Minnesota published after the freeze. The builder holds the
September convention’s $48,000 before the convention’s assertion runs,
and it records the hold in the sidecar’s `parameter_holds`. The hold
changes no output on `2.222.7` ([port note](verification/fix_ports.md)).

## Files

- `final_actions.json` (sha256 `e1d14237…`): the reviewed actions, with two
  approved moves and 18 rechecked exclusions.
- `draft_actions.json` (`9d55c888…`): the first pass’s actions, with no
  approvals. The defect check reads it.
- `scripts/build_references_upgrade.py` (`83b6419b…`): the builder, against
  release `dashboard-data-20261206` (`4246d121`).
- `scripts/sweep_timing.py` (`65a81ca1…`): sweep timing, the wheel check and
  the publication check.
- `scripts/check_defect_still_fixed.py` (`11be9290…`): the scenario 120
  defect check. Its record is `evidence/pe2.222.7_defect_check.json`.
- `scripts/narratives_upgrade.py` (`f2157b9e…`): the reference narrative
  rewriter. From the base release’s explanations (`28abbabe…`) it produces
  `us_case_reference_explanations.csv` with sha256 `98cd2568…`.
- `hand_corrected_narratives.json` (`9154f357…`) and
  `hand_corrected_narratives.md` (`0b7871eb…`): the reference narratives for
  the two changed outputs.
- `reference-build/`: `computed.csv` (`d090b088…`), `reference_outputs.csv`
  (`f72ff079…`), `reference_outputs.csv.meta.json` (`1d3df924…`),
  `reference_exclusions.json` (`4f1aced4…`) and `reference_traces.json`
  (`7f5e3fc6…`).
- `verification/sweep_timing.json`: the first sweep’s timing
  (`reference_sweep`), the final build (`final_build`) and the publication
  check (`publication_check`).
- `verification/publication_check_2_224_9.csv` (`93c389e4…`): the
  publication check’s comparison of all 1,984 outputs on `2.224.9`.
- `verification/build_receipt.json` (`f76e6c80…`): the final build’s wheel
  check.
- `verification/fix_guard_questions.md` and `verification/fix_ports.md`: the
  Wisconsin ruling and the Minnesota hold.

## Reproduction

Run from the repository root in a frozen Python 3.12 environment that
holds `policyengine-us 2.222.7`, with the checkout on `PYTHONPATH`. Use
an empty output directory for each command.

The first pass ran the builder with the draft actions.

```sh
audit=reference_audit/2026-12-12-engine-upgrade
out=$(mktemp -d)
export PYTHONPATH="$PWD" OPENBLAS_NUM_THREADS=1 LITELLM_LOCAL_MODEL_COST_MAP=True
.venv/bin/python -B "$audit/scripts/build_references_upgrade.py" \
  --actions "$audit/draft_actions.json" --allow-draft --out-dir "$out"
```

The builder wrote all 1,984 rows of `computed.csv` and exited 1 because
the draft leaves every move unresolved. It wrote no reference, exclusion
or trace files.

The final build ran through the timing script. It verifies the installed
wheel, then runs the builder with the reviewed actions in the same process.
`run` reads the birth time of `computed.csv`, so it needs macOS.

```sh
.venv/bin/python -B "$audit/scripts/sweep_timing.py" run --venv .venv \
  --engine 2.222.7 --receipt "$out/build_receipt.json" -- \
  --actions "$audit/final_actions.json" --out-dir "$out/reference-build" \
  --regenerated-at 2026-12-13T06:16:32.561739+00:00
```

The build itself ran without `--regenerated-at`. A rerun needs it: the
builder otherwise stamps the current time, and it refuses on any day but the
actions’ date.

It ran on December 13, 2026, from 06:14:30 to 06:16:36 UTC and exited 0. It
wrote the four reference files and the same `computed.csv` as the first
pass, byte for byte. The first pass used an earlier revision of the builder
(`ee3fad00…`). The final build used the committed one (`83b6419b…`), and the
sidecar’s last revision records that hash and the actions’ hash.

The defect check runs in the same environment.

```sh
.venv/bin/python -B "$audit/scripts/check_defect_still_fixed.py" \
  --out "$out/defect_check.json"
```

The narrative rewriter rebuilds the reference explanations from the base
release’s file and the two hand-corrected narratives. It makes no model
call.

```sh
run=us_full_run_20260612_policyengine_4_16_1_populace
git show "4246d1217d4a58cdf409789c03567c9a30a80fdd:annotations/$run/us_case_reference_explanations.csv" \
  > "$out/base_explanations.csv"
.venv/bin/python -B "$audit/scripts/narratives_upgrade.py" \
  --references "$audit/reference-build" \
  --explanations "$out/base_explanations.csv" \
  --hand-corrected "$audit/hand_corrected_narratives.json" \
  --out "$out/us_case_reference_explanations.csv"
```

It rewrites the explanations of the two Wisconsin outputs and leaves the
other 1,982 rows unchanged.

The publication check reads PyPI again. When a newer release is out, it
sweeps the references on that release, with the same builder and empty
actions, and compares all 1,984 outputs with this build.

```sh
.venv/bin/python -B "$audit/scripts/sweep_timing.py" check \
  --build "$audit/reference-build" --snapshot "$audit/reference-build" \
  --check-venv "$check_venv"
```

`$check_venv` is a second environment that holds PyPI’s newest release.
The check replaces the `pypi` block of the
[timing record](verification/sweep_timing.json) with its own PyPI read and
writes its result under `publication_check`. When it sweeps a newer release,
it writes the comparison to `verification/publication_check_<version>.csv`,
with underscores for the version’s dots. A scored output that differs stops
publication. That sweep reads file birth times, so it needs macOS.

The release reruns the check on or after its snapshot date and updates this
paragraph.
PolicyBench first ran it at 08:42:23 UTC on December 13, 2026. PyPI’s
newest release was `2.224.9`, which PyPI received at 08:30:21. PolicyBench
installed it at 08:37:53 and wrote the sweep’s output at 08:44:24. All 1,984
outputs, 1,934 scored and 50 excluded, equal this build’s
([comparison](verification/publication_check_2_224_9.csv)). The record shows
exit code 1 for the sweep. Empty actions leave every difference from the
`2.173.0` base unreviewed, here the two Wisconsin moves and the 18 rechecked
exclusions, so the builder writes `computed.csv` and then exits non-zero.
