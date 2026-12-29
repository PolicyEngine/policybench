# Corrections to the judge's notes in dashboard-data-20261229

For each question that a model got wrong, an AI judge wrote a short note on the question and one on each wrong answer. Claude Opus 5.5 wrote the notes on the 260 questions that this release judged again. The other notes come from earlier releases, and GPT-5.6 Sol, Claude Opus 5 and Claude Opus 5.5 wrote them.

GPT-6.3 Astra read all 11,270 of these notes and listed sentences that are false or easy to misread. It read 1,012 of them before the release, and what it found there is already corrected in the published notes. It read the 2,605 notes from earlier releases twice, the second time beside the values that PolicyEngine calculates for this release, because some of those notes still had amounts from older versions of PolicyEngine. AI agents that run on Claude Opus 5.6 checked each finding against the models' own answers, the answers that count and PolicyEngine's values, and wrote the corrections. Some false sentences may be left.

The 2,017 corrections cover 1,693 notes on 99 households. No score changes, because notes aren't part of the scoring. The notes stay as published until the next data release. On policybench.org, a correction to the note on a model's answer also shows under that note.

## The corrections

| Households | Notes corrected | Corrections |
| --- | ---: | ---: |
| [000 to 029](households_000_029.md) | 406 | 492 |
| [030 to 059](households_030_059.md) | 474 | 559 |
| [060 to 089](households_060_089.md) | 380 | 453 |
| [090 to 123](households_090_123.md) | 433 | 513 |

## Wording that recurs

Three loose wordings recur in many notes, and we don't list every case:

- **Medicare before 65:** some notes name ALS as a route of its own. ALS counts only together with Social Security disability benefits; it removes the 24-month wait. End-stage renal disease is a route of its own.
- **The 2026 standard deduction:** some notes say that the 2025 tax law, OBBBA, made the \$16,100 deduction (\$32,200 for a couple) permanent. The higher deduction is permanent, and those are its amounts for 2026.
- **"She" and "he":** about 20 notes call a household member "she" or "he". The prompts don't state anyone's sex or gender.

## Wrong counts in the reasons for earlier corrections

Some notes were already corrected before the release, and [us_wording-amendments.json](../../../annotations/us_full_run_20260612_policyengine_4_16_1_populace/us_wording-amendments.json) gives a reason for each correction. GPT-6.3 Astra recounted the 336 reasons of this release that say how many models did something. 19 of them had something wrong. The notes don't change because of it.

**Household 028, `state_refundable_credits`**

- Published: “The 49 answers don't all fit the two cases the old note named. One looked only at the Property Tax/Rent Rebate, and two pointed to the household's income.”
- Should read: “The 49 answers don't all fit the two cases the old note named. One looked only at the Property Tax/Rent Rebate, and a few pointed to the household's income without naming a credit.”
- Why: At least three of the \$0 answers point to the household's income without naming a credit, not two, and the line is not sharp, so the reason now gives no count.

**Household 030, `snap`**

- Published: “Only 5 of 62 answers landed near \$1,208 (\$1,208.00 twice and \$1,208.40 three times), while 43 answered \$0 and were scored right.”
- Should read: “Only 5 of 61 answers landed near \$1,208 (\$1,208.00 twice and \$1,208.40 three times), while 43 answered \$0 and were scored right.”
- Why: One of the 62 models gave no answer, so the five answers near \$1,208 are out of 61 answers, not 62.

**Household 037, `federal_income_tax_before_refundable_credits`**

- Published: “26 of the 62 models were scored right with the overtime deduction, and several wrong answers (such as \$1,646.00 and \$1,653.70) also have it, so it can't be most models.”
- Should read: “26 of the 62 models were scored right with the overtime deduction, and five wrong answers (such as \$1,603.20 and \$1,653.70) also have it, so it can't be most models.”
- Why: Five wrong answers include the overtime deduction, and the answer of \$1,646.00 given as an example is not one of them, because its explanation says the premium is not deductible.

**Household 042, `federal_income_tax_before_refundable_credits`**

- Published: “Twenty-one answers used surviving-spouse deductions, but only eight of them are about \$604. The others in the group range from \$0 to \$2,285.”
- Should read: “Twenty-one answers used surviving-spouse deductions, but only eight of them are about \$604. The others in the group range from \$0 to \$3,520.”
- Why: One answer that used a surviving-spouse deduction is \$3,520, so the top of the range is \$3,520, not \$2,285.

**Household 045, `state_refundable_credits`**

- Published: “The saved answers show that 21 of the 48 wrong answers are \$0 and one more is an EITC alone (\$101.64), which is less than half.”
- Should read: “The saved answers show that 21 of the 48 wrong answers are \$0 and two more are an EITC alone (\$101.64 and \$1,089.00), which is less than half.”
- Why: Two wrong answers are an EITC alone, not one, because the answer of \$1,089.00 also comes only from an estimated EITC.

**Household 064, `dependent2_chip_eligible`**

- Published: “The saved answers show that 49 models answered no and were scored right. Only the 11 that answered yes ignored the coverage.”
- Should read: “The saved answers show that 49 models answered no and were scored right. Of the 11 that answered yes, nine ignored the coverage and two wrongly assumed that it doesn't disqualify the dependent.”
- Why: Nine of the 11 models that answered yes ignored the coverage, not all 11, because two considered it and wrongly set it aside.

**Household 064, `federal_income_tax_before_refundable_credits`**

- Published: “These amounts hold only in the reference; the question has 1,133 accepted amounts, and six models were scored against others.”
- Should read: “These amounts hold only in the reference; the question has 1,133 accepted amounts, and thirteen models were scored against others.”
- Why: Thirteen models were scored against an amount other than \$4,226.04, the tax in the reference, six wrong and seven right, and the count of six left out the right ones.

**Household 064, `state_income_tax_before_refundable_credits`**

- Published: “Federal AGI and the premiums taken off differ in other accepted sets (47 amounts), and 11 models were scored against amounts other than 4,452.86.”
- Should read: “Federal AGI and the premiums taken off differ in other accepted sets (47 amounts), and 12 models were scored against amounts other than 4,452.86.”
- Why: Twelve models were scored against an amount other than \$4,452.86, eleven wrong and one right, and the count of 11 left out the right one.

**Household 066, `snap`**

- Published: “The two mistakes explain 10 and 18 answers, which makes 28, but the saved answers show 34 wrong ones. Among those, \$876, \$1,788, \$2,496 and \$2,632 fit neither mistake.”
- Should read: “The two mistakes explain 10 and 18 answers, which makes 28, but the saved answers show 34 wrong ones. Among those, neither mistake alone explains \$876, \$1,788, \$2,496 or \$2,632.”
- Why: Three of the four amounts (\$876, \$1,788 and \$2,632) do use a wrong maximum allotment along with another mistake, so only \$2,496 fits neither.

**Household 068, `payroll_tax`**

- Published: “Outside the five models that taxed the assistance, only the answer of \$2,761 fits an added FAMLI contribution. One of those five added the contribution too.”
- Should read: “Outside the five models that taxed the assistance, only the answer of \$2,761 fits an added FAMLI contribution. Two of those five added the contribution too.”
- Why: Two of the five models that taxed the assistance also added a FAMLI contribution, at 0.45% and 0.6%, not one.

**Household 089, `federal_income_tax_before_refundable_credits`**

- Published: “AGI is different in other accepted readings, such as \$98,410.90 where one premium came out of the spouse's pay before tax, and nine models were scored against amounts other than \$6,819.74.”
- Should read: “AGI is different in other accepted readings, such as \$98,410.90 where one premium came out of the spouse's pay before tax, and fourteen models were scored against amounts other than \$6,819.74.”
- Why: Fourteen models were scored against an amount other than \$6,819.74, nine wrong and five right, and the count of nine left out the right ones.

**Household 089, `state_income_tax_before_refundable_credits`**

- Published: “AGI of \$106,199.90 holds only in the reference; the question has 54 accepted amounts, and six models were scored against others.”
- Should read: “AGI of \$106,199.90 holds only in the reference; the question has 54 accepted amounts, and fourteen models were scored against others.”
- Why: Fourteen models were scored against an amount other than \$3,219.93, six wrong and eight right, and the count of six left out the right ones.

**Household 111, `snap`**

- Published: “The saved answers show one model scored right with \$288, which leaves the IRA out of income. The claim fits only the ten models that missed.”
- Should read: “The saved answers show one model scored right with \$288, which leaves the IRA out of income, so the claim doesn't fit every model. The note is about the ten models that missed.”
- Why: The claim is not limited to the ten that missed: many models scored right with \$0 also count the IRA as income, and one of the ten does not name it.

**Household 114, `federal_income_tax_before_refundable_credits`**

- Published: “One wrong answer took the senior and business income deductions and went wrong only by skipping the floor on charity. Two others also left out Social Security or understated adjusted gross income, and none of these mistakes is among the four.”
- Should read: “One wrong answer took the senior and business income deductions and went wrong only by skipping the floor on charity. Four others left out Social Security or understated adjusted gross income, and none of these mistakes is among the four in the note.”
- Why: Four other wrong answers have such a mistake, not two: two left out Social Security and two understated adjusted gross income.

**Household 114, `self_employment_tax`**

- Published: “The saved answers show seven wrong answers from \$3,440.29 to \$3,722.20, and the eighth model scored against \$0 gave no answer. Ten more models were scored right with about \$3,442.”
- Should read: “The saved answers show seven wrong answers from \$3,440.29 to \$3,722.20, all scored against \$0. The eighth wrong answer was \$0, scored against \$3,442.24, and one model gave no answer. Ten more models were scored right with about \$3,442.”
- Why: The eighth wrong answer is \$0, scored against \$3,442.24, and the model without an answer is not one of the eight.

**Household 114, `state_income_tax_before_refundable_credits`**

- Published: “About 29 of the 62 answers fit itemizing, which is less than half.”
- Should read: “By their own explanations, 36 of the 62 models itemized, which is only a little more than half, so "many" fits better than "most".”
- Why: 36 of the 61 explanations use itemized deductions for Virginia, which is more than half, not about 29 and less than half.

**Household 121, `state_income_tax_before_refundable_credits`**

- Published: “Fifty models were scored against \$212.23 and four against \$471.81. Another seven were scored right with \$0.00, on a third reading in which the worker paid for the plan and a premium came out of the head's pay before tax.”
- Should read: “Fifty wrong answers were scored against \$212.23 and four against \$471.81. Another seven models were scored right with \$0.00, on a third reading in which the worker paid for the plan and a premium came out of the head's pay before tax.”
- Why: Fifty-one models were scored against \$212.23, fifty wrong and one right, so the count of fifty holds only for the wrong answers.

**Household 123, `local_income_tax`**

- Published: “The saved answers show that 62 models answered and 59 were scored right with \$0, so the claim fits only the three wrong answers.”
- Should read: “The saved answers show that 62 models answered and 59 were scored right with \$0, so the claim can only be about the three wrong answers. Two of them name Philadelphia, and the third taxes wages at about 3.67% for a resident municipality it doesn't name.”
- Why: The claim fits only two of the three wrong answers by name, because the third taxes wages without naming Philadelphia or any other city.

**Household 123, `state_income_tax_before_refundable_credits`**

- Published: “One wrong answer gave no derivation, and its \$3,385 implies a base of about \$110,260, so it fits none of the four groups for certain.”
- Should read: “The wrong answer of \$3,385 came without a derivation and implies a base of about \$110,260, so it fits none of the four groups for certain.”
- Why: More than one wrong answer came without a derivation, including one with no saved explanation at all, so the reason now gives no count.
