# Two Medicare references checked against a model consensus, December 22, 2026

PolicyBench's consensus trigger flags a scored answer when a group of models agrees on a different one. On 2026-11-10 we ran it on release `dashboard-data-20261027`, which had 51 models. It flagged 66 answers. Fourteen of them were new since the runs of 2026-10-05 and 2026-10-10, and the October 22 engine upgrade had already traced four of the fourteen to law (`reference_audit/2026-10-22-engine-upgrade/README.md`). This audit covers the other ten.

When we ran the audit, on 2026-12-22, other work had already taken up eight of the ten. So we put two to an independent model judge, which reasons from the law before it sees how PolicyEngine got its answer: whether the head and the spouse in scenario_102 are eligible for Medicare. **Both references hold.**

We ran the audit on release `dashboard-data-20261220` (60 models) and checked it again on 2026-12-30 against `dashboard-data-20261229` (62 models), the current release when we wrote this. Both references are the same in the two releases, and the finding stands.

**This is evidence only.** It changes no reference, accepted answer or score.

## The ten answers

### What the models agreed on

Each entry gives the models' shared answer, to the nearest dollar, and in brackets how many models gave it. Bold means that the trigger flagged it at its default settings. The table follows only the shared answers that the trigger flagged at those settings in at least one of the three releases. Smaller groups also agree on other answers, and the reports in `verification/` list them.

| Answer | October 27 | December 20 | December 29 |
|---|---|---|---|
| scenario_102 (NC) `head_medicare_eligible` | **1 (8)** | 1 (8) | 1 (8) |
| scenario_102 (NC) `spouse_medicare_eligible` | **1 (8)** | 1 (8) | 1 (8) |
| scenario_000 (TX) `federal_income_tax_before_refundable_credits` | **1,059 (5)** | 1,059 (10) | 1,059 (11) |
| scenario_018 (AZ) `federal_income_tax_before_refundable_credits` | **4,400 (4)** | Not scored | **4,205 (9)**; 4,400 (5) |
| scenario_022 (CA) `payroll_tax` | **4,658 (15)** | **4,658 (17)** | **4,658 (17)** |
| scenario_032 (MN) `head_medicaid_eligible` | **1 (15)** | **1 (15)** | **1 (15)** |
| scenario_042 (WI) `federal_income_tax_before_refundable_credits` | **604 (3)** | Not scored | 604 (5) |
| scenario_067 (IN) `dependent1_medicare_eligible` | **1 (13)** | **1 (15)** | **1 (15)** |
| scenario_100 (MT) `federal_refundable_credits` | **2,878 (14)** | Not scored | 2,878 now counts as right |
| scenario_100 (MT) `state_refundable_credits` | **0 (25)** | Not scored | **0 (25)** |

### Where each one stands on December 29

The December 20 release left four of these answers out of the score. The December 29 release scores all ten, and accepts more than one answer where the prompt leaves a fact open.

| Answer | Reference | Answers accepted | Is the models' answer accepted? | Why |
|---|---:|---:|---|---|
| 102 `head_medicare_eligible` | 0 | 1 | No | **This audit: the reference holds.** |
| 102 `spouse_medicare_eligible` | 0 | 1 | No | **This audit: the reference holds.** |
| 000 `federal_income_tax_before_refundable_credits` | 2,906.32 | 6 | No | The models took a surviving spouse's joint standard deduction. The prompt lists no dependent child, so the head files as single. |
| 018 `federal_income_tax_before_refundable_credits` | 5,211.04 | 16 | No | Both shared answers deduct $6,760 of overtime pay. The deduction covers only overtime that federal labor law (the FLSA) requires, and the prompt doesn't say that this job qualifies for it. |
| 022 `payroll_tax` | 4,710.83 | 1 | No | The models used 1.2 percent for California's disability insurance, the 2025 rate. The 2026 rate is 1.3 percent. |
| 032 `head_medicaid_eligible` | 0 | 1 | No | Medicaid counts all of the head's Social Security. That puts income at 156 percent of the poverty guideline, over the 138 percent limit. |
| 042 `federal_income_tax_before_refundable_credits` | 2,362.03 | 2 | No | The models took a surviving spouse's deduction here too, and the prompt lists no dependent child. |
| 067 `dependent1_medicare_eligible` | 0 | 1 | No | The prompt lists disability benefits, but not that they come from Social Security or for how long. |
| 100 `federal_refundable_credits` | 822.40 | 8 | Yes | The prompt leaves three things open: whether the head made the retirement contributions, whether the health premium came out of pay before tax, and whether to use the IRS's credit table. With no contributions, a premium paid after tax and no table, the credits come to 2,878.25. |
| 100 `state_refundable_credits` | 164.48 | 8 | No | Montana has a refundable earned income tax credit, at 20 percent of the federal one. |

This audit didn't judge the last eight. Their reasons come from the release's own records:

- `annotations/us_full_run_20260612_policyengine_4_16_1_populace/us_case_notes.csv` has the judge's note on each answer. `docs/claude56/judge_note_errata/` corrects some of those notes.
- `reference_audit/2026-12-22-engine-upgrade/rulings.json` says what the release did with each of the eight. It gives several accepted answers to 000, 018, 042 and both of 100's, under ruling d4761, and keeps one answer for 022, 032 and 067.

The five references with several accepted answers moved by 13 cents or less, because the release works them out from the whole dollars that the prompt shows.

## Scenario 102: Medicare for the head and the spouse

**The facts.** Both are 26 and listed as "is disabled". The head has $41,200 in wages and $1 of self-employment income. The spouse has $46,000 in wages. The prompt lists no Social Security disability income or any other disability benefit for either. It also says to treat any unlisted fact or status as false, and not to infer benefit receipt or health coverage.

**The law.** Under 65, being disabled doesn't open Medicare by itself. These routes exist:

- **Social Security disability, 24 months.** 42 U.S.C. 426(b)(2)(A) requires 24 months of entitlement to disability insurance, disability-based child's benefits, or disability-based widow's or widower's benefits.
- **Railroad disability, 24 months.** 426(b)(2)(B) turns on status as a disabled qualified railroad retirement beneficiary.
- **Government work.** 426(b)(2)(C) covers a person who has applied and would meet (A) if Medicare-qualified government employment counted.
- **ALS.** 426(h) brings coverage forward to the first month of that entitlement or status. It still requires one of them.
- **End-stage renal disease.** 42 U.S.C. 426-1 requires the diagnosis, an application, and a link to insured or beneficiary status. The person can hold that status, or be the spouse or dependent child of someone who does.
- **Two narrow routes.** 42 U.S.C. 1395rr-1 covers certain illnesses caused by environmental exposure in a declared emergency area. 42 U.S.C. 1395i-2a lets some disabled workers buy Part A after losing coverage under 426(b) because of their earnings.

The prompt lists none of these facts for either person, so the answer is 0 for both. "Is disabled" could describe a formal determination of disability, but it doesn't establish any of these entitlements. The benchmark card (`docs/benchmark_card.md`) already states this rule. Medicare makes its own disability determination, and "is disabled" in a prompt is only a general fact. So the reference treats the person as not disabled for Medicare unless another listed fact shows that they qualify.

**What the consensus gets wrong.** The eight models in each group treat the listed disability as enough. Several say that PolicyEngine does so. It doesn't, and this output's definition ("whether Head is eligible for Medicare") doesn't mention PolicyEngine.

**The engine.** `is_medicare_eligible` in policyengine-us opens Medicare by age (65), by Social Security disability income with at least 24 months of receipt or ALS, or by an end-stage renal disease input. Each route also checks immigration status. Both people are 26, and the disability-benefit, ALS and renal disease values it reads are all zero or false because the prompt lists none. It doesn't read the listed disability. So it returns 0.

We read the source and ran no new simulation. Seven files are identical in the engines of the two releases, 2.239.12 and 2.276.19: the formula, its age and disability-duration thresholds, and the four disability-related values it reads (`verification/engine_source_compare.json`). We didn't compare its immigration and work-history parameters.

**One reason we don't rely on.** The judge also says that each person's wages rule out disability insurance. Wages at this level do weigh against current benefits. But 426(b) keeps Medicare going for some people whose cash benefits stopped because they returned to work, so wages alone don't settle Medicare. The hold rests on the prompt's rule for unlisted facts.

**Like cases.** The board treats scenario 102 as it treats every like case. Its prompts list a disability or a disability benefit for 25 people under 65 (`verification/medicare_like_cases_20261229.json`):

- For the five who list Social Security disability income, the prompt doesn't say for how many months. The December 20 release left their Medicare answers out of the score, and the December 29 release accepts both 0 and 1.
- For the other 20, scenario 102's two among them, both releases accept only 0.

The October adversary held the same question in scenarios 039, 075 and 121.

**The published explanations.** In the December 20 release, both explanations said that Medicare requires people to be at least 65, and neither mentioned that these two are disabled. The answer was right, but that statement of the law was wrong. The December 29 release replaced both. The new texts name the disability, describe the routes that PolicyEngine checks for people under 65, and say that the prompt lists none of them. `app/src/judgeNoteErrata.json` also corrects three sentences in the judge's notes on the spouse, two of which named ALS as a route of its own.

## How we ran it

- **Trigger.** `policybench consensus-flags` ran on each release's committed payload. The default flags a group of at least 15 models, or one that includes three of the top five. A group that agrees on zero always needs at least 15.

  | Release | Payload commit | `data.json.gz` sha256 | Flagged | Scored |
  |---|---|---|---:|---:|
  | `dashboard-data-20261220` | `74d010c7` | `c284cdaa5115c54797fe2ef87687d84492afb8331402036a8a2318db9c5e141d` | 57 | 1,841 |
  | `dashboard-data-20261229` | `511d2516` | `be8832a1a3224f495fe4baad34ea71eda0a9f22e1bbc4fbde1184d681b736631` | 75 | 1,984 |

  In October, three of the eight models in each 102 group were in the top five. None is now, so the default no longer flags either answer. For both releases we therefore ran a second report with `--min-models 5 --zero-cluster-min-models 5`. The groups that the judge read come from the December 20 one, and both give the smaller groups in the table above. `scripts/select_flags.py` copies the two flags unchanged into `runs/flags_judged.json`.
- **Judge.** The two-stage judge that PolicyBench calls the reference adversary, of `reference_audit/2026-10-05-reference-adversary/`, from the same scripts at `74d010c7`: Claude Opus 5.5 at extra-high effort, Claude Code 2.1.284, one case for each answer. Stage 1 works from the law. It sees the reference and the models' explanations, but not the engine's derivation. The run made four calls, and the runner's transcript audit accepted all four. Both verdicts are `reference_holds` at high confidence, and stage 1 sided with the reference in both (`runs/collected/`).
- **Law check.** The session that ran this audit had 42 U.S.C. 426, 426-1, 1395rr-1 and 1395i-2a read again, separately from the judge. The outside reader also read 42 CFR 406.12 and 406.15.
- **Who ran it.** The session ran on Claude Opus 5.6. The judge was Claude Opus 5.5. GPT-6.3 Astra, from another lab, then read the law and the first draft of this page on its own. It found that both references hold, at high confidence, and asked for corrections to the text, which the session made (`reviews/review_nc102.md`). All three models have a row on the board, and all three answered 0 to both questions.

## Held-reference records

`records.json` holds one record for each of the two answers, in the form that `reference_audit/held_references.json` uses. We haven't installed them there. With them installed, a later pass would list these answers as checked and held if enough models agree on 1 again. Both still match the prompt in the December 29 payload.

## Files

- `runs/claude/`: prompts, derivations, verdicts, sidecars and transcripts.
- `runs/collected/`: the verdict tables. The adjudication queue is empty.
- `reviews/`: the outside reader's report on the first draft.
- `verification/`: the trigger's reports, the like-case lists for both releases and the engine source comparison.
- `scripts/`: `select_flags.py` and `like_cases.py`.
