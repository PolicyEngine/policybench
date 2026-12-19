# Minnesota marriage credit

The [September convention](../../2026-09-28/fixes/latest_c_mn_published_2026.py)
records two minimums from Minnesota’s 2025 Schedule M1MA: $31,000 for the
lower-earning spouse and $48,000 of joint taxable income. Its comment
dates that schedule December 2025 and attributes both amounts to line 6.
The code sets the credit cap at $1,851 and checks that the engine carries
both minimums into 2026.

Minnesota no longer serves the October 2025 draft that the convention
links. The [2025 Schedule M1MA it serves now](https://www.revenue.state.mn.us/sites/default/files/2026-07/m1ma-25.pdf#page=1)
carries the mark “Rev. 7/26”. It prints the $31,000 minimum on line 6,
the $48,000 minimum on line 7 and the $1,851 cap on line 19. The
department’s server dates that file July 15, 2026, after the July 3
cutoff. This note therefore takes the pre-cutoff amounts from the
convention’s record and cites the current file only for the line numbers.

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
