# Draft US reference sweep for December 12, 2026

Two of 1,934 scored outputs moved by more than $1 on
`policyengine-us 2.222.7`. Both measure Wisconsin income tax before
refundable credits. All 50 excluded outputs match the December 6 engine
run. Of those 50, 18 differ from their recorded values by more than $1.
Three more differ by less than $1, all in Louisiana. They cover state
tax before refundable credits in `scenario_051` and `scenario_077` and
SSI in `scenario_057`.

The comparison uses [dashboard-data-20261206](https://github.com/PolicyEngine/policybench/commit/4246d1217d4a58cdf409789c03567c9a30a80fdd)
and its `policyengine-us 2.173.0` references. For amounts, a move exceeds
$1 in absolute value. Any change in a binary flag counts. The tables list
every move in [computed.csv](reference-build/computed.csv), with amounts
in dollars to the nearest cent. The CSV retains the original precision.

## Scored outputs

| Scenario | Base tax | Sweep tax | Change | Upstream |
|---|---:|---:|---:|---|
| `scenario_064` | 4,500.59 | 4,499.41 | -1.18 | [#11879](https://github.com/PolicyEngine/policyengine-us/pull/11879) |
| `scenario_091` | 789.81 | 790.98 | +1.17 | [#11879](https://github.com/PolicyEngine/policyengine-us/pull/11879) |

The [new formula](https://github.com/PolicyEngine/policyengine-us/blob/12d14a0f26ebaf4195b275509bbb330cc3653be0/policyengine_us/variables/gov/states/wi/tax/income/wi_standard_deduction.py)
uses the midpoint of the income band and rounds the deduction to whole
dollars. The [December 6 traces](../2026-12-06-engine-upgrade/reference-build/reference_traces.json)
show the earlier exact-income deductions. The
[Form 1 table](https://www.revenue.wi.gov/TaxForms2026/2026-Form1-Inst.pdf#page=35)
gives the amounts for the same bands.

- For `scenario_064`, Wisconsin income of $112,861.41 falls in the
  $112,500 to under $113,000 band. The joint deduction rises from $9,261.80
  to $9,284, lowering tax.
- For `scenario_091`, Wisconsin income of $34,031.56 falls in the
  $34,000 to under $34,500 band. The single deduction falls from $12,290.61
  to $12,264, raising tax.

The [owner ruled](verification/fix_guard_questions.md) that both outputs
follow the engine’s Form 1 table method. The Wisconsin convention fixes
the deduction and bracket amounts and leaves the income lookup to the
engine. Before the July 3 cutoff, Wisconsin already directed most filers
to the table in its [2025 Form 1 instructions](https://www.revenue.wi.gov/TaxForms2025/2025-Form1-Inst.pdf#page=15).
Accepting the two scored changes requires a separate decision.

## Excluded outputs

The base column gives the value in the release. The sweep column matches
the [prior computation](../2026-12-06-engine-upgrade/reference-build/computed.csv)
on every row here.

| Scenario | State | Output | Base | Sweep |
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

The [scenario 120 check](evidence/pe2.222.7_defect_check.json) confirms
a zero traditional IRA deduction with positive IRA and 401(k) contributions.
Federal income tax before refundable credits matches the previous sweep at
$40,330.21. The other four outputs with a `reference_engine_defect` record
match the prior computation exactly. They cover federal income tax in
`scenario_005` and `scenario_052`, SNAP in `scenario_080` and state income
tax in `scenario_081`. These checks leave all exclusion decisions open.

## Reproduction

[Timing and wheel verification](verification/sweep_timing.json) records
the PyPI checks, installation and first output. The
[Minnesota port](verification/fix_ports.md) sets the 2026 joint minimum
to $48,000 so the September assertion passes. The marriage credit formula
in 2.222.7 does not use that minimum.

Run from the repository root in a frozen Python 3.12 environment with
the checkout on `PYTHONPATH`. Use an empty output directory.

```sh
audit=reference_audit/2026-12-12-engine-upgrade
out=$(mktemp -d)
export PYTHONPATH="$PWD" OPENBLAS_NUM_THREADS=1 LITELLM_LOCAL_MODEL_COST_MAP=True
.venv/bin/python -B "$audit/scripts/build_references_upgrade.py" \
  --actions "$audit/draft_actions.json" --allow-draft --out-dir "$out"
```

The builder wrote all 1,984 rows and exited 1 because the draft leaves
every move unresolved. It wrote no reference, exclusion or trace files.

Run the separate defect check in the same environment.

```sh
.venv/bin/python -B "$audit/scripts/check_defect_still_fixed.py" \
  --out "$out/defect_check.json"
```
