# Minnesota marriage credit

On [2025 Schedule M1MA](https://www.revenue.state.mn.us/sites/default/files/2026-07/m1ma-25.pdf#page=1),
line 6 sets a $31,000 individual minimum for the lower-earning spouse.
Line 7 sets a $48,000 joint taxable income minimum. The
[September convention](../../2026-09-28/fixes/latest_c_mn_published_2026.py)
comment attributes both amounts to line 6. The code sets the credit
cap at $1,851 and checks that the engine carries both minimums into 2026.

[policyengine-us #11929](https://github.com/PolicyEngine/policyengine-us/pull/11929)
merged on December 10. It added an explicit $49,000 entry for 2026 to
[`gov.states.mn.tax.income.credits.marriage.minimum_taxable_income`](https://github.com/PolicyEngine/policyengine-us/blob/b51694a8cfb6183eb34b7a07944c3abb9461cbeb/policyengine_us/parameters/gov/states/mn/tax/income/credits/marriage/minimum_taxable_income.yaml).
Its source, [2026 Schedule M1MA, line 7](https://www.revenue.state.mn.us/sites/default/files/2026-10/m1ma-26.pdf#page=1),
carries a final draft date of October 1, 2026, after the cutoff.

The December 12 builder now holds the joint floor at $48,000 for 2026
before the September assertion runs. The assertion therefore checks the
override. The other three checks still test the engine’s individual
minimum and two alternate reduction thresholds. The defect check uses
the same reform. The builder records the override in `parameter_holds`
and leaves the September module and its hash unchanged.

## Effect on outputs

From the [upstream formula](https://github.com/PolicyEngine/policyengine-us/blob/b51694a8cfb6183eb34b7a07944c3abb9461cbeb/policyengine_us/variables/gov/states/mn/tax/income/credits/mn_marriage_credit.py),
the hold changes no output on 2.222.7. The engine calculates a tax
difference for joint filers and caps the credit. It reads neither
schedule minimum. The builder needs the hold to pass the September
assertion.
