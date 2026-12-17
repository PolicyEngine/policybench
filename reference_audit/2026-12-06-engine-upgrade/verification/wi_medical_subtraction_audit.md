# Wisconsin Medical Care Insurance Subtraction Audit (`policyengine-us#11695`)

## Scope

Upgrading PolicyBench US scored references from `policyengine-us 2.165.7` to `policyengine-us 2.173.0` moves two scored outputs by more than `$1`, both caused by `PolicyEngine/policyengine-us#11695` (merged 2026-12-04), which adds `wi_medical_care_insurance_subtraction` for Wisconsin Schedule SB line 6 under Wis. Stat. § 71.05(6)(b)19, 35, 38, and 42:

1. `scenario_064` (WI, married filing jointly) `state_income_tax_before_refundable_credits`: `$4,599.62 -> $4,500.59` (`-$99.03`).
2. `scenario_091` (WI, single) `state_income_tax_before_refundable_credits`: `$878.52 -> $789.81` (`-$88.71`).

## Statutory and schema verification

### 1. After-tax person-paid premiums vs. pre-tax and employer-paid premiums

Under Wis. Stat. § 71.05(6)(b)19, 35, 38, and 42 and the 2025 Wisconsin Schedule SB instructions (line 6, Worksheets 1 and 2), filers subtract 100% of medical care insurance premiums they paid after tax, excluding employer-paid premiums and pre-tax payroll deductions (and netting any self-employed health insurance deduction already taken in federal AGI).

In `policyengine-us`, premium inputs are mutually disjoint:
- `employer_sponsored_insurance_premiums`: employer-paid share (`$19,648` for Head in `scenario_064`; `$6,589` for Head in `scenario_091`).
- `pre_tax_health_insurance_premiums`: pre-tax employee payroll deductions (not listed in either prompt, hence `$0` under PolicyBench's standing prompt rule: *"Treat any unlisted numeric input as 0 and any other unlisted household fact, boolean, or status input as false"*).
- `health_insurance_premiums_without_medicare_part_b` (`$1,560` for Head in `scenario_064`; `$1,800` for Head in `scenario_091`, alongside the non-additive `other_health_insurance_premiums: $1,800`): after-tax person-paid health insurance premiums excluding Medicare Part B, pre-tax payroll deductions, and employer-paid premiums.

This matches PolicyBench's established convention for `medical_expense_health_insurance_premiums`, already applied when regenerating Idaho's health insurance subtraction (`scenario_007` and `scenario_053`, `r07_idaho_health_premiums_v2`, `reference_audit/2026-09-22/verification/v2_r04_r05_r06_r07_r10.md`) and matches the independent engine-free hand calculation of `$789.81` for `scenario_091` recorded in `reference_audit/2026-09-28/clusters.json` (line 1172).

### 2. `scenario_064` Dependent 1's `$780` premium

In `scenario_064`, `Dependent 1` is an adult (age 27, 20 hours/week, disabled) with person-level inputs `employer sponsored insurance premiums: $7,609`, `health insurance premiums excluding Medicare Part B: $780`, `traditional 401k contributions desired: $386`, and `traditional ira contributions desired: $18`.

Under Wis. Stat. § 71.05(6)(b)19/35/38/42, the subtraction applies to amounts *paid by an individual* for coverage of the individual, spouse, and dependents. In PolicyEngine's person-level schema, inputs listed under `Dependent 1` belong to Dependent 1 rather than the head/spouse — the same person-level ownership rule already adjudicated on `scenario_064`'s Dependent 1 IRA contribution in `reference_audit/2026-09-22/verification/v9_axiom_us-219.md` (line 177). `wi_medical_care_insurance_subtraction` accordingly sums `medical_expense_health_insurance_premiums` over filers (`tax_unit_non_dep_add`), subtracting only Head's `$1,560` (`$1,560 * (1 + 0.19778) * 0.053 = $99.03`).

### 3. Alternative-reading sweep across all 58 board models

| Scenario | Reading | Reference | Models within `$1` (`N=58`) |
|---|---|---|---|
| `scenario_064` | `2.165.7` (no subtraction) | `$4,599.62` | 1 (`claude-opus-5` at `$4,600.00`, rounded estimate) |
| `scenario_064` | **`2.173.0` (Head `$1,560`)** | **`$4,500.59`** | **1 (`grok-4.3` at `$4,500.00`, rounded estimate)** |
| `scenario_064` | Alternative (Head `$1,560` + Dep 1 `$780`) | `$4,451.07` | 0 (nearest: `muse-wonder` at `$4,448.00`, `$3.07` off) |
| `scenario_091` | `2.165.7` (no subtraction) | `$878.52` | 1 (`gemini-4-neon` at `$878.43`) |
| `scenario_091` | **`2.173.0` (Head `$1,800`)** | **`$789.81`** | **0** |
| `scenario_091` | Alternative (double-counted `$3,600`) | `$701.11` | 0 |

### 4. Impact-weighted exact-match deltas (`±0.06 pp`)

PolicyBench weights each output by its average household-income impact (`state_income_tax_before_refundable_credits` carries `0.06` percentage points of total weighted exact score per scored household), so flipping one scored state-income-tax cell changes a model's impact-weighted exact score by `±0.06 pp` (compared with `0.052 pp` unweighted across 1,934 outputs): `gemini-4-neon` (`92.88% -> 92.82%`, #8), `claude-opus-5` (`83.60% -> 83.54%`, #31), and `grok-4.3` (`80.28% -> 80.34%`, #42). Zero ranks change across all 58 models.
