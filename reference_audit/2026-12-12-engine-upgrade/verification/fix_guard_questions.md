# Reference freeze decisions

## Minnesota marriage credit

The September convention checks that the engine carries the $48,000
joint floor into 2026. Version 2.222.7 supplies $49,000 from a source
that postdates the July 3 cutoff. The builder now
[holds $48,000](fix_ports.md) before the September assertion runs.

## Wisconsin scored references

The [owner ruled](https://github.com/PolicyEngine/policybench/pull/349#issuecomment-7648688443)
that `scenario_064` and `scenario_091` follow the engine’s Form 1
standard deduction table method.

The [Wisconsin convention](../../2026-09-28/fixes/latest_c_wi_published_2026.py)
sets the deduction amounts that the department published before
July 3, 2026, and checks the bracket amounts. It cites the January 2026
Form 1-ES instructions and November 2025 WT-4A worksheet. It leaves the
income lookup to the engine.

Wisconsin published its [2025 Form 1 instructions](https://www.revenue.wi.gov/TaxForms2025/2025-Form1-Inst.pdf#page=15)
before the cutoff. For line 8, the department already directed most
filers to look up their income and filing status in the Standard
Deduction Table on page 35. The engine follows that method in
[upstream #11879](https://github.com/PolicyEngine/policyengine-us/pull/11879).

The owner then [accepted the two scored changes](https://github.com/PolicyEngine/policybench/pull/349#issuecomment-7649954082)
for the board release that adds GPT-6.3 Astra. The
[final actions](../final_actions.json) approve both
[outputs](../README.md#scored-outputs) at the engine’s values, $4,499.41
and $790.98. The [draft actions](../draft_actions.json) record the first
pass, which preceded both decisions, and contain no approvals.
