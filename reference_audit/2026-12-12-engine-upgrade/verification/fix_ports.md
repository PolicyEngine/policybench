# Minnesota marriage credit

The September convention carries both 2025 Schedule M1MA amounts into 2026.
[Line 7 of the 2025 form](https://www.revenue.state.mn.us/sites/default/files/2026-07/m1ma-25.pdf#page=1)
gives $48,000 for joint taxable income. The
[original fix](../../2026-09-28/fixes/latest_c_mn_published_2026.py)
checks this value alongside the $31,000 individual floor. The December 6
sidecar retains the July 3, 2026 publication cutoff and the 2025 cap under
`c_mn_published_2026`.

[policyengine-us #11929](https://github.com/PolicyEngine/policyengine-us/pull/11929)
merged on December 10. It added an explicit $49,000 entry for 2026 to
[`gov.states.mn.tax.income.credits.marriage.minimum_taxable_income`](https://github.com/PolicyEngine/policyengine-us/blob/b51694a8cfb6183eb34b7a07944c3abb9461cbeb/policyengine_us/parameters/gov/states/mn/tax/income/credits/marriage/minimum_taxable_income.yaml).
Its source, [2026 Schedule M1MA, line 7](https://www.revenue.state.mn.us/sites/default/files/2026-10/m1ma-26.pdf#page=1),
carries a final draft date of October 1, 2026, after the cutoff.

The December 12 builder sets the joint floor to $48,000 for 2026 before
applying the original reform. This keeps the value that 2.173.0 already
supplied and leaves the September assertions and their published hashes
intact. The other three Minnesota checks still run. The defect check uses
the same reform.

The [upstream formula](https://github.com/PolicyEngine/policyengine-us/blob/b51694a8cfb6183eb34b7a07944c3abb9461cbeb/policyengine_us/variables/gov/states/mn/tax/income/credits/mn_marriage_credit.py)
now computes the tax difference for joint filers without applying either
schedule floor as an eligibility test. The port preserves the schedule
parameter only. It leaves the engine formula alone.
