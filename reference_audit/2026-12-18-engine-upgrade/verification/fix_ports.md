# Parameter holds

The [builder](../scripts/build_references_upgrade.py) sets Minnesota's
floor first, then extends the SNAP hold to the two leaves below, then
runs the pinned September 28 composed reform with all its assertions.
The new revision records the three overrides in `parameter_holds`.

## Minnesota marriage credit

The [September convention](../../2026-09-28/fixes/latest_c_mn_published_2026.py)
records a $31,000 minimum for the lower-earning spouse, a $48,000 joint
taxable income floor and a $1,851 credit cap from Minnesota's 2025
Schedule M1MA. [Upstream #11929](https://github.com/PolicyEngine/policyengine-us/pull/11929)
set the 2026 joint floor at $49,000 using a schedule dated October 1,
2026, after the July 3 freeze. The
[December 12 port note](../../2026-12-12-engine-upgrade/verification/fix_ports.md)
records the source dates and the line numbers.

Keep `gov.states.mn.tax.income.credits.marriage.minimum_taxable_income`
at $48,000 for 2026. The September joint floor assertion checks the
override. Its other checks still test the engine's individual minimum
and two alternate reduction thresholds.

## SNAP schedule

The [September convention](../../2026-09-28/fixes/latest_c_snap_hold_fy2026.py)
uses the FY2026 schedule through December 31 because USDA published the
FY2027 schedule after the freeze. Its `HOLD_NODES` predate the new
Arizona and California entries. The December 17 `policyengine-us 2.237.2`
files under `parameters/gov/usda/snap/income/deductions/` give the
following unmodified amounts.

| Leaf | File | September 30, 2026 | October 1, 2026 |
|---|---|---:|---:|
| `gov.usda.snap.income.deductions.excess_medical_expense.standard.AZ` | `excess_medical_expense/standard.yaml` | $145 | $160 |
| `gov.usda.snap.income.deductions.utility.standard.main.CA` | `utility/standard/main.yaml` | $663 | $686 |

For each leaf the September module's hold helper reads its September 30
value from the installed engine and applies it from October 1 through
December 31, 2026, inclusive. The builder requires both leaves. The
additional hold leaves other states and dates unchanged.

## Effect on outputs

In earlier sweeps, [#12022](https://github.com/PolicyEngine/policyengine-us/pull/12022)
raised Arizona's standard medical deduction and moved `scenario_079` SNAP
from $2,376 to $2,391. The convention requires $2,376.
[#12553](https://github.com/PolicyEngine/policyengine-us/pull/12553)
raised California's standard utility allowance and moved no benchmark
output. The December 12 audit found no output change from the Minnesota
floor on `2.222.7`. The sweep on `2.237.2` applied the floor and did not
test the engine without it. On `2.237.2` the held build gives
`scenario_079` $2,376.


## Required release checks

At build time verify the recorded leaves and the held $2,376 Arizona SNAP
amount again under the selected wheel. The adapter in
[fixes/board_release.py](../fixes/board_release.py) loads this audit’s
`ported_reform` after checking the installed sidecar and supporting modules.
The strict unlisted-input sweep adds its state-output scope adapter.
