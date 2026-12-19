# Reference freeze decisions

The [December 12 audit](../../2026-12-12-engine-upgrade/README.md)
was unpublished. This draft keeps its Wisconsin decisions and Minnesota
floor, takes the approved New Jersey correction and applies the existing
SNAP convention to two later parameter changes. All comparisons start
from December 6.

## Wisconsin income tax

The owner [chose the Form 1 table method](https://github.com/PolicyEngine/policybench/pull/349#issuecomment-7648688443)
and [accepted both changes](https://github.com/PolicyEngine/policybench/pull/349#issuecomment-7649954082)
in the [prior audit](../../2026-12-12-engine-upgrade/verification/fix_guard_questions.md).
The [September convention](../../2026-09-28/fixes/latest_c_wi_published_2026.py)
fixes the published deduction amounts and checks the brackets. It leaves
the income lookup to the engine. Wisconsin's 2025 Form 1 instructions
already directed most filers to the table before the July 3, 2026 freeze.

[Upstream #11879](https://github.com/PolicyEngine/policyengine-us/pull/11879)
uses the midpoint of the $500 income band and rounds the deduction to
whole dollars. The resulting `state_income_tax_before_refundable_credits`
is $4,499.41 for `scenario_064` and $790.98 for `scenario_091`.

## New Jersey refundable credits

The owner approved the change in `scenario_095` from $0 to $265.60 for
`state_refundable_credits`. The zero on `2.222.7` was an engine defect.
[Upstream #10525](https://github.com/PolicyEngine/policyengine-us/pull/10525)
corrects the credit for childless filers over 64. The head is 73 and
qualifies under the state's age rule. The approved amount is 40% of the
$664 federal maximum for a filer with no qualifying child. The later
sweep returned `265.6000061035156`. The
[narrative](../hand_corrected_narratives.md) gives the statutory basis
and income calculation.

## SNAP and Minnesota

The benchmark uses the FY2026 SNAP schedule for October through December
2026. Keep Arizona SNAP in `scenario_079` at $2,376 and apply the same
rule to California's standard utility allowance. Retain Minnesota's
$48,000 joint floor for the 2026 marriage credit. The
[port notes](fix_ports.md) give the dates, source values and order of
application.

The [draft actions](../draft_actions.json) leave these decisions out of
the first pass. On `2.237.2` that pass moved these three outputs and no
others. The [final actions](../final_actions.json) hold the three approvals
and 18 rechecks of excluded outputs, with no regenerations and no new
exclusions.
