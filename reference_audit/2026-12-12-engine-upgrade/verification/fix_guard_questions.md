# Questions for the hub

No unresolved parameter guard stopped the sweep. The original Minnesota
convention explicitly holds the joint floor at $48,000. See
[the port record](fix_ports.md).

## Wisconsin scored references

Should the two Wisconsin outputs follow the Form 1 standard deduction
table or keep the exact-income calculation for this freeze?

The [Wisconsin convention](../../2026-09-28/fixes/latest_c_wi_published_2026.py)
uses the deduction and bracket amounts that the department published
before July 3, 2026. It cites the January 2026 Form 1-ES instructions and
November 2025 WT-4A worksheet. The convention fixes those parameters and
leaves the income lookup method to the engine.

[Upstream #11879](https://github.com/PolicyEngine/policyengine-us/pull/11879)
cites Wis. Stat. § 71.05(22)(dp) and the
[2026 Form 1 instructions, pp. 35–36](https://www.revenue.wi.gov/TaxForms2026/2026-Form1-Inst.pdf#page=35).
The department's server reports November 24, 2026 as the PDF's last
modification date. That date does not establish when the department first
published the table. The engine now uses the table method. See the
[scored changes](../README.md#scored-outputs) for the old and new values.
The draft contains no approval for either output.
