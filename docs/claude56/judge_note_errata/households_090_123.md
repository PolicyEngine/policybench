# Corrections to the judge's notes: households 090 to 123

[What these corrections are, and the other households](README.md)

## Household 090

### `federal_refundable_credits`

**Note on Qwen3.7-Max's answer**

- Published: “Its unexplained reduction from \$535.50 to \$492 does not cure the categorical age disqualification.”
- Should read: “The "phase-in rate and rounding conventions" it cites do not account for its reduction from \$535.50 to \$492, and the reduction does not cure the categorical age disqualification.”
- Why: The model did give a reason for the reduction: the phase-in rate and rounding conventions. The phase-in rate gives \$535.50, and rounding can't take off \$43.50.

### `head_medicaid_eligible`

**Note on Claude Haiku 4.5's answer**

- Published: “the head's low income and assets do not overcome”
- Should read: “the head's low income does not overcome”
- Why: The sentence could be read as saying that the head's assets are low. The head has \$20,300 in the bank, and the model itself called that more than the typical Medicaid asset limit.

### `snap`

**Note on the question**

- Published: “Every model produced a positive benefit, either by ignoring the \$20,300 in assets or by wrongly claiming that Kansas BBCE waives the asset test.”
- Should read: “The eight wrong answers are positive benefits. Five of them wrongly claim that Kansas BBCE waives the asset test, and the other three never mention the \$20,300 in assets.”
- Why: Of the 62 answers, 54 are \$0, which is correct. Only eight models gave a positive benefit.

**Note on Claude Sonnet 5's answer**

- Published: “The model's \$2,650 was also an unexplained upward adjustment from its own \$1,188 calculation.”
- Should read: “The model also raised its own \$1,188 estimate to \$2,650. It cited rounding and updated deduction and poverty-level values but did not show how they add \$1,462.”
- Why: The model did give a reason for the increase: rounding and updated 2026 values. It showed no calculation that leads from \$1,188 to \$2,650.

**Note on GPT-5.4 mini's answer**

- Published: “The model asserted that the household has 'low net resources' even though”
- Should read: “The model called the financial assistance and interest 'consistent with low net resources' even though”
- Why: The model wrote that the counted financial assistance and interest are consistent with low net resources. It did not say outright that the household has low resources.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Every model used the repealed \$2,250 exemption, used the \$2,320 per-dependent exemption in place of the taxpayer's own \$9,160 exemption, or left the exemption out entirely, so each one ended up with a small positive taxable income.”
- Should read: “The 23 wrong answers used a personal exemption far smaller than \$9,160 (such as the repealed \$2,250 or the \$2,320 per-dependent amount), left it out, or treated it as a tax credit, so each of them ended up with a small positive taxable income.”
- Why: Of the 62 answers, 39 are \$0, which is correct. Among the 23 wrong ones, one used an exemption of \$2,380 and another a \$110 tax credit.

**Note on Gemini 3.8 Flash's answer**

- Published: “Used the obsolete \$2,250 personal exemption and 3.1% rate, which produced \$1,270 of taxable income.”
- Should read: “Used a \$3,500 standard deduction and the obsolete \$2,250 personal exemption, which left \$1,270 of taxable income, and taxed it at the obsolete 3.1% rate.”
- Why: The \$1,270 is \$7,020 minus the \$3,500 standard deduction and the \$2,250 exemption. The 3.1% rate comes after that and gives the tax of \$39.37.

### `state_refundable_credits`

**Note on the question**

- Published: “Every wrong answer cleared a household income test (\$7,020 is well under both credits' ceilings) and then stopped, never applying the categorical age/dependent gate that actually decides both credits.”
- Should read: “Three of the five wrong answers took 17% or 18% of a federal EITC that a childless 22-year-old can't get. The other two awarded the food sales tax credit, although this filer is in none of its categories.”
- Why: Three of the five wrong answers are a percentage of a federal earned income tax credit, not the result of an income test. The other two claim the food sales tax credit, and one of those also set an age condition.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “It priced the Kansas food sales tax credit off an income test alone, inventing an "under-60, AGI below the poverty guideline" rule;”
- Should read: “It awarded the Kansas food sales tax credit under an invented rule for "an under-60 household with AGI below the poverty guideline";”
- Why: The model named an age condition as well as an income test, so it did not use an income test alone. The quotation now has the model's exact words.

**Note on GPT-5.6 Luna's answer**

- Published: “the federal credit phases in to \$0”
- Should read: “the federal credit is \$0”
- Why: The age rule makes the federal credit \$0, not the phase-in. The phase-in calculation alone gives 7.65% of \$7,000, or \$535.50.

## Household 091

### `federal_income_tax_before_refundable_credits`

**Note on Claude Fable 5.1's answer**

- Published: “by removing only the \$3,968 of qualified dividends from the 0% layer”
- Should read: “by putting only the \$3,968 of qualified dividends in the 0% layer”
- Why: The model taxed the \$3,968 of qualified dividends at 0 percent and the other \$16,115 at ordinary rates. The note had that the wrong way round.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “That put taxable income at \$20,783 instead of \$19,455 and ordinary tax at \$1,634.90 instead of \$1,470.04.”
- Should read: “That put taxable income at \$20,783 instead of \$19,455 and ordinary income at \$15,645 instead of \$14,317. The 2026 brackets give \$1,629.40 on that, but it reported \$1,634.90. The correct ordinary tax is \$1,470.04.”
- Why: The two wrong deductions add \$1,328 of income and \$159.36 of tax. That makes \$1,629.40, not the \$1,634.90 the model reported.

**Note on Qwen3.7-Max's answer**

- Published: “It then wiped out the tax with an AOTC of about \$1,960, which is \$0”
- Should read: “It then wiped out its \$1,209.20 of tax with an AOTC, which is \$0”
- Why: The model first put the credit at \$1,960 but ended by using \$1,209 of it against the tax and claiming another \$1,000 as a refund.

### `federal_refundable_credits`

**Note on the question**

- Published: “and nine of ten models converted those flags into the statutory maximum \$2,500 credit and booked \$1,000 (or a mis-scaled \$400/\$1,200) of refundability.”
- Should read: “but nine models still submitted a refundable portion above \$0: six submitted \$1,000, two submitted \$400 and one submitted \$1,200.”
- Why: The nine didn't all assume a \$2,500 credit. One that submitted \$400 had worked out a credit of \$0 first, and the other gave no figure for the full credit.

- Published: “The EITC is separately \$0 three times over: the head is 22, below the age-25 floor for a childless filer, and both the \~\$36,000 AGI and the childless phase-out ceiling foreclose it;”
- Should read: “The EITC is separately \$0 for two reasons: the head is 22, below the age-25 floor for a childless filer, and the \~\$36,000 AGI is above the childless phase-out ceiling;”
- Why: The note counted three reasons but gave two. The AGI and the phase-out ceiling are the two sides of one comparison.

**Note on Claude Fable 5's answer**

- Published: “It also mis-stated the EITC bar as the AGI phase-out ceiling while never applying the age-25 floor”
- Should read: “It correctly ruled out the EITC because income is above the childless phase-out ceiling, but it never applied the age-25 floor”
- Why: The model said that the head's earned income and AGI are above the childless phase-out ceiling. That does rule out the EITC, so it wasn't a misstatement.

**Note on Claude Opus 4.7's answer**

- Published: “never computing the credit base:”
- Should read: “although its own federal income tax explanation found no tuition listed and allowed no AOTC:”
- Why: In its explanation of federal income tax before refundable credits, the model said that the credit requires tuition paid, that none is listed and that there is no credit.

- Published: “Its EITC rationale is also wrong on its own numbers — \$10,152 of investment income is below the disqualifying limit — and it missed the actual disqualifier, the age-25 floor”
- Should read: “Its EITC rationale is also wrong: it put investment income at about \$12,000 or more, but the listed amounts total \$10,152, below the disqualifying limit. It also missed an actual disqualifier, the age-25 floor”
- Why: The \$10,152 is the sum of the listed interest, dividends and capital gains, not the figure in the model's EITC explanation. The age floor isn't the only bar, because the AGI is too high as well.

**Note on Claude Sonnet 5's answer**

- Published: “denies refundability to under-24 students”
- Should read: “denies refundability to some under-24 students”
- Why: The restriction doesn't cover every student under 24. The model discussed whether it applies here, looking at dependent status and at how much of their own support the head earns.

**Note on Qwen3.7-Max's answer**

- Published: “It verified every AOTC administrative condition (half-time, credential, 1098-T)”
- Should read: “It cited three AOTC administrative conditions (half-time, credential, 1098-T)”
- Why: The prompt also lists an eligible institution and the institution's EIN. The model's explanation mentions neither.

### `head_medicaid_eligible`

**Note on the question**

- Published: “MAGI of 2.19 times FPL”
- Should read: “MAGI of 2.27 times FPL”
- Why: PolicyEngine's calculation has MAGI of \$36,182.56, which is 2.27 times the poverty guideline of \$15,960.

**Note on Qwen3.8-Max's answer**

- Published: “The model incorrectly placed MAGI of 2.19 times FPL below”
- Should read: “The model gave no figure for MAGI, which is 2.27 times FPL, and incorrectly placed it below”
- Why: The model only said that MAGI is below the threshold. The ratio to FPL comes from PolicyEngine's calculation, not from the model. PolicyEngine's calculation has MAGI of \$36,182.56, which is 2.27 times the poverty guideline of \$15,960.

### `payroll_tax`

**Note on the question**

- Published: “adding state income-tax withholding or employer Medicare, misadding”
- Should read: “adding state income-tax withholding, apparently counting Medicare twice, misadding”
- Why: The answer of \$2,457 is \$391.50 too high, which matches Medicare counted twice. Its explanation lists only the employee's share and never mentions the employer's.

**Note on Claude Fable 5.2's answer**

- Published: “Elective 401(k) deferrals are excluded”
- Should read: “Traditional 401(k) deferrals are excluded”
- Why: The household also lists a \$163 Roth 401(k) contribution, and the reference doesn't take that one off income.

### `state_income_tax_before_refundable_credits`

**Note on Claude Fable 5.1's answer**

- Published: “It taxed full federal AGI of \$36,183 without”
- Should read: “It used the full federal AGI of \$36,183 as Wisconsin income, without”
- Why: The model started from \$36,183 but taxed \$24,184, after its standard deduction.

**Note on Claude Fable 5.2's answer**

- Published: “It also used 2025 sliding-scale parameters and a \$14,680 bracket ceiling instead of the 2026 \$15,110, which gave \$22,608.56 of taxable income instead of \$21,068.”
- Should read: “It also used 2025 sliding-scale parameters. Together these steps left \$22,608.56 of taxable income instead of \$21,068. Its bracket ceiling was \$14,680 instead of the 2026 \$15,110.”
- Why: The \$22,608.56 is \$35,013 less a deduction of \$11,704.44 and the \$700 exemption. The bracket ceiling changes the tax, not the taxable income.

**Note on Claude Opus 4.7's answer**

- Published: “so it taxed \$36,183 instead of \$34,032”
- Should read: “so it used \$36,183 as Wisconsin income instead of \$34,032”
- Why: The model started from \$36,183 but taxed \$25,983, after its standard deduction and the \$700 exemption.

**Note on Claude Opus 5's answer**

- Published: “It taxed full federal AGI of \$36,183 with”
- Should read: “It used the full federal AGI of \$36,183 as Wisconsin income, with”
- Why: The model started from \$36,183 but taxed about \$26,500, after its standard deduction and the \$700 exemption.

**Note on Claude Sonnet 5's answer**

- Published: “It taxed \$36,183 without”
- Should read: “It started from \$36,183 without”
- Why: The model started from \$36,183 but taxed about \$24,143, after its standard deduction and the \$700 exemption.

**Note on DeepSeek V4 Pro's answer**

- Published: “It applied 2025 rules with the old 3.54%/4.65% rates instead of”
- Should read: “It said it used 2025 rules but applied the pre-2023 3.54%/4.65% rates instead of”
- Why: The model says it used 2025 rules, but 3.54 and 4.65 percent are rates from before 2023.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “Its \$905 matches about \$23,660 of taxable income, which is what results from taxing full \$36,183 AGI without the \$351 capital-gain exclusion or the \$1,800 medical care insurance subtraction.”
- Should read: “Its \$905 matches about \$23,660 of taxable income. With neither the \$351 capital-gain exclusion nor the \$1,800 medical care insurance subtraction, about \$23,450 would be left and the tax would be about \$896.”
- Why: Leaving out the two Wisconsin subtractions gives about \$23,450 of taxable income and \$896 of tax, not \$23,660 and \$905.

**Note on Gemini 3.6 Flash's answer**

- Published: “Its \$543.09 implies about \$15,430 of taxable income”
- Should read: “It doesn't give the amount of that credit. Without it, \$543.09 would be the tax on about \$15,430 of taxable income”
- Why: The model says \$543.09 is what is left after a medical expense credit, so the figure alone doesn't show its taxable income.

**Note on GLM-5.2's answer**

- Published: “although the sliding scale still allows \$12,264.”
- Should read: “although the sliding scale still allows about \$12,000 there and \$12,264 at the reference's \$34,032 of Wisconsin income.”
- Why: The \$12,264 deduction belongs to Wisconsin income of \$34,032. At \$36,183 the sliding scale gives about \$12,000.

**Note on GLM-5.3's answer**

- Published: “even though the sliding scale still allows \$12,264 at this income.”
- Should read: “even though the sliding scale still allows about \$12,000 at that income and \$12,264 at the reference's \$34,032.”
- Why: The \$12,264 deduction belongs to Wisconsin income of \$34,032. At \$36,183 the sliding scale gives about \$12,000.

**Note on GPT-5.6 Luna's answer**

- Published: “It applied only a standard deduction to wage and investment income. Its \$943 implies about \$24,500 of taxable income, which means it skipped both the \$351 capital-gain exclusion and the \$1,800 medical care insurance subtraction.”
- Should read: “It names only a standard deduction for its wage and investment income, not the \$351 capital-gain exclusion or the \$1,800 medical care insurance subtraction. Its \$943 implies about \$24,500 of taxable income instead of \$21,068.”
- Why: The model gives no amount for its deduction, so its answer alone doesn't show whether it took the two subtractions.

**Note on GPT-5.6 Terra's answer**

- Published: “Its \$860 implies about \$22,640 of taxable income, which means it skipped the Wisconsin subtraction for the \$1,800 of health insurance premiums, the \$351 capital-gain exclusion, or both.”
- Should read: “It doesn't say whether they include the Wisconsin subtraction for the \$1,800 of health insurance premiums or the \$351 capital-gain exclusion. Its \$860 implies about \$22,640 of taxable income.”
- Why: The model names no deduction and gives no amounts. A standard deduction that is too low could also lead to \$860.

**Note on GPT-6.2 Astra's answer**

- Published: “but its estimated sliding-scale deduction and bracket parameters left about \$21,600 of taxable income instead of \$21,068. That overstated the tax by \$24 compared with the \$12,264 table deduction and the \$15,110 bracket.”
- Should read: “but it doesn't give its sliding-scale deduction or its bracket limits. Its \$815 is \$24 more than the \$12,264 table deduction and the \$15,110 bracket give. At that bracket it matches about \$21,600 of taxable income instead of \$21,068.”
- Why: The model gives neither its deduction nor its bracket limits, and bracket limits don't change taxable income.

**Note on Grok 4.6's answer**

- Published: “Its standard deduction of about \$10,618 was too low, and it used a \$14,320 bracket instead of \$15,110, so taxable income was about \$24,514 instead of \$21,068.”
- Should read: “Its standard deduction of about \$10,618 was too low as well, so taxable income was about \$24,514 instead of \$21,068. It also used a \$14,320 bracket instead of \$15,110.”
- Why: The \$24,514 is \$35,832 less \$10,618 and \$700. The bracket changes the tax, not the taxable income.

**Note on Inkling's answer**

- Published: “It applied no Wisconsin subtractions, used a standard deduction”
- Should read: “It mentioned state adjustments, but its figures leave no room for the \$351 capital-gain exclusion or the \$1,800 medical care insurance subtraction. It used a standard deduction”
- Why: The model says it reduced income by state adjustments. Yet \$36,183 less its standard deduction and the \$700 exemption already gives its \$24,500.

**Note on Muse Wonder's answer**

- Published: “That matches taxing full \$36,183 AGI without the \$351 capital-gain exclusion or the \$1,800 medical care insurance subtraction.”
- Should read: “With neither the \$351 capital-gain exclusion nor the \$1,800 medical care insurance subtraction, about \$23,450 would be left, about \$200 less than its figure.”
- Why: Leaving out the two Wisconsin subtractions gives about \$23,450 of taxable income, roughly \$200 less than the model's \$23,660.

## Household 092

### `federal_income_tax_before_refundable_credits`

**Note on MiniMax M3's answer**

- Published: “85% of Social Security by comparing total income directly with the \$34,000 threshold;”
- Should read: “85% of Social Security, saying that other income exceeds the \$34,000 threshold, although the pension is only \$14,980;”
- Why: The model wrote that other income exceeds the \$34,000 threshold. It did not compare total income with it, and total income is \$32,380, which is also below \$34,000.

### `head_medicaid_eligible`

**Note on Claude Sonnet 5's answer**

- Published: “The model treated being age 65 or older and disabled as sufficient for Alabama's aged/disabled Medicaid category. Those traits only identify”
- Should read: “The model said that age, disability and countable income together qualify the head for Alabama's aged/disabled Medicaid, but it gave no figures for the income or the limit. Age and disability only identify”
- Why: The model did not rely on age and disability alone. It also said that countable income, judged by SSI-related standards, helps make the head eligible.

**Note on Qwen3.7-Max's answer**

- Published: “then compared income after a \$20 disregard to that incorrect standard.”
- Should read: “then compared monthly income of about \$2,698 with that incorrect standard. It called this income after a \$20 disregard, but \$2,698 is the full \$32,380 divided by 12.”
- Why: \$32,380 a year is \$2,698.33 a month before any disregard. After the \$20 disregard it would be \$2,678.33.

### `payroll_tax`

**Note on GPT-5.4 nano's answer**

- Published: “so applying the combined 7.65% FICA rate to that amount produced the erroneous \$1,253.76 instead of \$0.”
- Should read: “so the payroll tax is \$0. The model's own sum is wrong too: 6.2% and 1.45% of \$17,400 add up to \$1,331.10, not \$1,253.76.”
- Why: 6.2 percent of \$17,400 is \$1,078.80 and 1.45 percent is \$252.30, which add up to \$1,331.10. The rates the model used do not give \$1,253.76.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Every model that answered excluded Social Security but still taxed the \$14,980 pension.”
- Should read: “Most answers above \$0 left out Social Security but still taxed the \$14,980 pension.”
- Why: 36 models answered \$0, and some of them left out the pension too. One model with an answer above \$0 started from \$29,770 of income, which includes \$14,790 of Social Security.

- Published: “They then varied only in which standard deduction, itemized deductions, exemptions and brackets they applied to an income base that should have been zero.”
- Should read: “They then varied in which standard deduction, itemized deductions, exemptions and brackets they applied to an income base that should have been zero. One answer also counted \$14,790 of Social Security, one added its own amounts wrongly, and one raised its \$349 result to \$852.45 without a sum that shows it.”
- Why: The answers differ for other reasons too. One model's \$7.50, \$100 and \$374 add up to \$481.50, not its \$731.50, and another worked out \$349 but gave \$852.45.

**Note on Gemini 3.5 Flash's answer**

- Published: “It also added an invented \$1,000 age exemption, which”
- Should read: “It also subtracted \$2,500 in exemptions, \$1,000 more than the \$1,500 personal exemption, which”
- Why: The model wrote only that it subtracted \$2,500 in exemptions. It never mentions an age exemption.

**Note on GLM-5.2's answer**

- Published: “which inflated the computed liability to \$434.”
- Should read: “which lowered the computed liability from \$484 to \$434.”
- Why: An extra exemption lowers the tax. Without the \$1,000, the model's taxable income would be \$10,480 and its tax \$484.

**Note on Grok 4.5's answer**

- Published: “The model began from federal AGI of \$14,980 and removed only Social Security.”
- Should read: “The model began from federal AGI of \$14,980, which already leaves out Social Security, and kept the pension in it.”
- Why: The \$14,980 is the pension alone. The model subtracted no Social Security from it.

**Note on Inkling's answer**

- Published: “The model started from AGI of \$14,980 and excluded only Social Security.”
- Should read: “The model started from federal AGI of \$14,980, which already leaves out Social Security, and kept the pension in it.”
- Why: The \$14,980 is the pension alone. The model subtracted no Social Security from it.

## Household 093

### `dependent1_medicare_eligible`

**Note on the question**

- Published: “Five models treated the disability flag as enough on its own and answered Yes when the correct answer is No.”
- Should read: “Five models answered Yes when the correct answer is No. Four of them treated the disability flag as enough on its own, and the fifth assumed that the SSDI waiting period had been met.”
- Why: One of the five models did not rely on the flag alone. It wrote that the SSDI waiting period was "assumed met".

**Note on Claude Sonnet 4.6's answer**

- Published: “Correctly stated that under-65 Medicare requires 24 months of SSDI receipt.”
- Should read: “Correctly stated that people under 65 become eligible for Medicare after 24 months of SSDI.”
- Why: Social Security disability benefits with ALS and qualifying end-stage renal disease also open Medicare before 65. The model did not say that 24 months of SSDI is the only way.

**Note on GPT-6 Astra's answer**

- Published: “That route actually requires 24 months of Social Security disability benefit entitlement, or ALS or ESRD.”
- Should read: “Under 65, Medicare actually requires 24 months of Social Security disability benefit entitlement, SSDI with ALS, or qualifying ESRD.”
- Why: ALS opens Medicare only together with Social Security disability benefits, not on its own.

### `federal_income_tax_before_refundable_credits`

**Note on Claude Sonnet 5's answer**

- Published: “It assumed dependent 1's wages create no household tax and left out their separate single return (\$3,220).”
- Should read: “It said that dependent 1 files separately but left the \$3,220 of tax on that return out of its total.”
- Why: The model said that the parents owe no tax on dependent 1's wages. It did not say that the wages create no tax at all.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “It taxed the whole household's income on one return, including dependent 1's \$45,000 of wages, and deducted the full \$3,000 of student loan interest instead of the \$2,500 cap.”
- Should read: “It started from a total gross income of \$163,156, which is \$1,000 less than the household's wages and interest, and deducted the full \$3,000 of student loan interest instead of the \$2,500 cap. It did not say how many returns it worked out.”
- Why: The model names a total gross income of \$163,156 but no number of returns. The household's wages and interest come to \$164,156.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “the couple's \$9,128.96 (\$112,408 AGI less the \$32,200 standard deduction)”
- Should read: “the couple's \$9,128.96 on \$80,208 taxable (\$112,408 AGI less the \$32,200 standard deduction)”
- Why: \$112,408 less \$32,200 is \$80,208, the taxable income. The \$9,128.96 is the tax on it.

**Note on Grok 4.3's answer**

- Published: “It described taxing pooled 'household wages and interest' with one standard deduction instead of preparing two returns.”
- Should read: “It gave one estimate for 'household wages and interest incomes' and did not say how many returns it worked out.”
- Why: The model does not say that it used one return or one standard deduction. One joint return with one standard deduction would give more than \$16,000, not \$13,980.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “(landing near \$3,390)”
- Should read: “(some landed near \$3,390)”
- Why: Not every answer without dependent 1's return is near \$3,390. One came to \$2,509 and another to \$4,800.

- Published: “which zeroes the federal-tax deduction and loses the dependent's own standard deduction and brackets (landing near \$5,700).”
- Should read: “which zeroes the federal-tax deduction, and loses the dependent's own standard deduction. With a single bracket schedule for all of that income, the tax comes to about \$5,700.”
- Why: The tax is near \$5,700 only with a single bracket schedule. One model that added the wages taxed three shares separately and got \$5,309.95.

**Note on Claude Fable 5.1's answer**

- Published: “\$3,340.06 of tax computed per spouse”
- Should read: “\$3,340.06 of tax for the two spouses together”
- Why: The \$3,340.06 is the tax of the two spouses together, not of each spouse.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “is taxed per spouse at \$2,522.78”
- Should read: “is taxed at \$2,522.78 for the two spouses together”
- Why: The \$2,522.78 is the tax of the two spouses together, not of each spouse. With dependent 1's \$757.38 it makes \$3,280.16.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “That matches losing dependent 1's separate \$16,100 standard deduction and the federal-tax deductions by putting the dependent's income on the couple's return.”
- Should read: “That is close to dependent 1's \$16,100 standard deduction and the two federal-tax deductions together (\$17,361.45), but the model did not say what it left out.”
- Why: The three deductions add up to \$17,361.45, not about \$17,900. The model gave no breakdown that shows it put everyone on one return.

**Note on Gemini 3.8 Flash's answer**

- Published: “That matches losing dependent 1's own \$16,100 standard deduction by putting the dependent's wages on the couple's return.”
- Should read: “That is close to dependent 1's own \$16,100 standard deduction, but the model did not say what it left out.”
- Why: The extra income is about \$16,400, not \$16,100, and putting the wages on the couple's return would change the federal-tax deductions too. The model gave no breakdown.

**Note on GPT-5.4 mini's answer**

- Published: “It claimed the standard deduction wipes out Missouri taxable income,”
- Should read: “It claimed the standard deduction and 'applicable allowances/credits' wipe out Missouri taxable income,”
- Why: The model named the standard deduction together with "applicable allowances/credits", not the standard deduction alone.

**Note on GPT-6.3 Astra's answer**

- Published: “which gives \$3,340.06.”
- Should read: “which gives \$3,340.06 on the scored reading's \$78,751.55.”
- Why: Splitting the model's own \$78,783 between the spouses gives \$3,341.54. The \$3,340.06 is the tax on \$78,751.55.

**Note on Kimi K2.6's answer**

- Published: “It also claimed a \$500 credit for dependent 1 and left out dependent 1's own Missouri return.”
- Should read: “It also counted a \$500 federal credit for dependent 1 when working out its federal-tax deduction, and it left out dependent 1's own Missouri return.”
- Why: The model took the \$500 off its estimate of the federal tax, not off the Missouri tax.

**Note on Muse Wonder's answer**

- Published: “instead of splitting it between the spouses, which overstates both pieces compared with \$3,340.06 and \$1,139.83.”
- Should read: “instead of splitting it between the spouses. Its \$3,663 for the couple and \$1,251 for dependent 1 are both above the scored reading's \$3,340.06 and \$1,139.83.”
- Why: Using one schedule for the couple raises only the couple's tax. It can't be why the \$1,251 for dependent 1 is too high.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “leaves \$78,751.55, taxed per spouse at \$3,340.06.”
- Should read: “leaves \$78,751.55, on which the two spouses together owe \$3,340.06.”
- Why: The \$3,340.06 is the tax of the two spouses together, not of each spouse.

## Household 095

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “The head's surviving-spouse status determines the federal filing-status pathway and supplies a standard deduction large enough to eliminate the \$15,286.89 of AGI.”
- Should read: “The head has no dependent child and files as single. The standard deduction at age 73 is \$18,150, more than the \$15,286.89 of AGI.”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. The standard deduction is \$16,100 plus \$2,050 for age, \$18,150 in all.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “the surviving-spouse filing-status deduction eliminates”
- Should read: “the \$18,150 standard deduction for a single filer aged 65 or older eliminates”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. The standard deduction is \$16,100 plus \$2,050 for age, \$18,150 in all.

**Note on Grok Build 0.1's answer**

- Published: “but treated the head as a single filer and applied a \$9,800 deduction. The surviving-spouse filing status provides the larger applicable standard deduction, reducing”
- Should read: “and treated the head as a single filer, but applied a \$9,800 deduction. The standard deduction for a single filer aged 65 or older is \$18,150, reducing”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. The standard deduction is \$16,100 plus \$2,050 for age, \$18,150 in all.

**Note on MiniMax M3's answer**

- Published: “the surviving-spouse standard deduction fully offsets”
- Should read: “the \$18,150 standard deduction fully offsets”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. The standard deduction is \$16,100 plus \$2,050 for age, \$18,150 in all.

### `federal_refundable_credits`

**Note on the question**

- Published: “all five applicable components—EITC, refundable American Opportunity Credit, refundable CTC, Recovery Rebate Credit, and refundable payroll tax credit—equal zero”
- Should read: “the EITC, the refundable American Opportunity Credit and the refundable CTC all equal zero”
- Why: The Recovery Rebate Credit covered 2020 and 2021 only, so it isn't a credit under 2026 law, and no refundable payroll tax credit applies to this household either.

**Note on Qwen3.8-Max's answer**

- Published: “and income above the childless EITC range,”
- Should read: “and the head over the childless EITC's age limit,”
- Why: The head can't get the federal earned income credit because of age, at 73 and without a child. The note wrongly gave income as the reason.

### `payroll_tax`

**Note on GPT-5.4 nano's answer**

- Published: “, but both figures wrongly assign self-employment tax components to payroll\_tax instead of using the zero wage base.”
- Should read: “, and nothing in the explanation supports the higher figure. With no wages, payroll\_tax is \$0.”
- Why: The model's explanation leads only to \$321.15. It doesn't show where \$1,167.84 comes from, so the note can't say what that figure contains.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “If NJ gross income is \$20,000 or less for a qualifying widow(er)/surviving spouse (\$10,000 for single filers), the taxpayer owes no NJ income tax, whatever exemptions and deductions would otherwise apply.”
- Should read: “A single filer with NJ gross income of \$10,000 or less (\$20,000 for a qualifying widow(er)) owes no NJ income tax, whatever exemptions and deductions would otherwise apply. This head has no dependent child and files as single.”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

- Published: “Even before the pension exclusion it is \$15,583, which is still under \$20,000.”
- Should read: “Even without the threshold, \$2,000 of exemptions and a \$2,750.83 medical deduction would leave nothing to tax.”
- Why: The limit for this single filer is \$10,000, and \$15,583 is above it. PolicyEngine's calculation has \$4,198.50 after the retirement exclusion, less \$2,000 of exemptions and a \$2,750.83 medical deduction.

- Published: “Every model that answered applied exemptions, deductions and the 1.4% bracket to the remaining income but never applied this no-tax threshold, and most also treated the surviving spouse as a single filer.”
- Should read: “None of the 25 wrong answers applied this no-tax threshold. Most taxed the income left after exemptions or deductions at 1.4%.”
- Why: Of the 62 models, 36 answered correctly. One wrong answer used 1.75 percent, and most of the wrong answers never mention single-filer rules.

**Note on Claude Sonnet 4.6's answer**

- Published: “a qualifying widow(er) with NJ gross income of \$20,000 or less”
- Should read: “a single filer with NJ gross income of \$10,000 or less”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “the \$20,000 qualifying widow(er) threshold”
- Should read: “the \$10,000 threshold for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on DeepSeek V4 Pro's answer**

- Published: “The model started from federal AGI, deducted half of SE tax (NJ does not allow this), skipped”
- Should read: “The model started from federal AGI, which is already reduced by half of SE tax (NJ does not allow this), skipped”
- Why: The model's federal income of \$15,286.37 already has half of the self-employment tax taken off. It didn't subtract it again in the New Jersey answer.

- Published: “Even on its own gross figure of about \$15,286, income is under the \$20,000 qualifying widow(er) filing threshold, below which NJ tax is \$0.”
- Should read: “With that exclusion, NJ gross income is \$4,198, and a single filer with \$10,000 or less owes no NJ tax.”
- Why: A surviving spouse without a dependent child files as single, so New Jersey's no-tax limit is \$10,000, and \$15,286 is above it. PolicyEngine's calculation has \$4,198.50 left after the \$11,385 retirement exclusion.

**Note on DeepSeek V4.1 Flash's answer**

- Published: “is \$20,000 or less for a surviving spouse”
- Should read: “is \$10,000 or less for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on Ergo 1.0's answer**

- Published: “is \$20,000 or less for a qualifying widow(er)”
- Should read: “is \$10,000 or less for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on Gemini 3 Flash Preview's answer**

- Published: “the \$20,000 qualifying widow(er) limit”
- Should read: “the \$10,000 limit for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on Gemini 3.8 Flash's answer**

- Published: “the \$20,000 surviving-spouse threshold”
- Should read: “the \$10,000 threshold for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on Gemini Helium's answer**

- Published: “The model treated the surviving spouse as a Single filer and taxed”
- Should read: “The model correctly treated the surviving spouse as a single filer, but taxed”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here, so the filing status wasn't an error.

**Note on GLM-5.2's answer**

- Published: “is \$20,000 or less for a qualifying widow(er)”
- Should read: “is \$10,000 or less for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on GLM-5.3's answer**

- Published: “\$20,000 or less (surviving spouse)”
- Should read: “\$10,000 or less (single filer)”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on GPT-5.5's answer**

- Published: “the \$20,000 qualifying widow(er) limit”
- Should read: “the \$10,000 limit for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on GPT-5.6 Sol's answer**

- Published: “at or below \$20,000 for a surviving spouse”
- Should read: “at or below \$10,000 for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on GPT-5.6 Terra's answer**

- Published: “is \$20,000 or less for a qualifying widow(er)”
- Should read: “is \$10,000 or less for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on GPT-6 Luna's answer**

- Published: “\$20,000 or less (surviving spouse)”
- Should read: “\$10,000 or less (single filer)”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on GPT-6 Sol's answer**

- Published: “the \$20,000 qualifying widow(er) threshold”
- Should read: “the \$10,000 threshold for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on Grok 4.5's answer**

- Published: “at or below \$20,000 for a surviving spouse (\$10,000 single) owes”
- Should read: “at or below \$10,000 for a single filer owes”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on Grok 4.6's answer**

- Published: “\$20,000 or less (qualifying widow(er))”
- Should read: “\$10,000 or less (single filer)”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on Grok 4.7's answer**

- Published: “at or below \$20,000 for a surviving spouse”
- Should read: “at or below \$10,000 for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on Grok Build 0.1's answer**

- Published: “the \$20,000 qualifying widow(er) limit”
- Should read: “the \$10,000 limit for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on Inkling's answer**

- Published: “at or below \$20,000 for a surviving spouse”
- Should read: “at or below \$10,000 for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on Kimi K2.6's answer**

- Published: “is under \$20,000 for a qualifying widow(er)”
- Should read: “is under the \$10,000 limit for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on MiniMax M3's answer**

- Published: “and only a single \$1,000 exemption, then taxed”
- Should read: “and \$1,000 that it called NJ's standard deduction, then taxed”
- Why: The model called the \$1,000 a New Jersey standard deduction. It mentioned no exemption in this answer.

- Published: “\$20,000 or less (surviving spouse)”
- Should read: “\$10,000 or less (single filer)”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on Muse Spark 1.3's answer**

- Published: “is \$20,000 or less for a qualifying widow(er)”
- Should read: “is \$10,000 or less for a single filer”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on Muse Wonder's answer**

- Published: “(\$20,000 for a surviving spouse)”
- Should read: “(\$10,000 for a single filer)”
- Why: A surviving spouse without a dependent child files as single, as PolicyEngine's calculation does here. New Jersey's no-tax limit for single filers is \$10,000, not \$20,000.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “Even its pre-exclusion NJ gross income of \$15,583 is below the \$20,000 qualifying widow(er) filing threshold, so NJ tax is \$0.”
- Should read: “With the full \$11,385 excluded, NJ gross income is \$4,198, below the \$10,000 filing threshold for a single filer, so NJ tax is \$0.”
- Why: A surviving spouse without a dependent child files as single, so New Jersey's no-tax limit is \$10,000, and \$15,583 is above it. PolicyEngine's calculation has \$4,198.50 left after the \$11,385 retirement exclusion.

## Household 098

### `snap`

**Note on the question**

- Published: “The household has approximately \$35,035 of annual income after the farm-rent loss and fails PolicyEngine’s basic SNAP income eligibility requirement. Medical, standard, and shelter deductions do not produce eligibility after that failure, so neither”
- Should read: “SNAP counts \$46,135 a year of Social Security and pension income and doesn't subtract the farm-rent loss. An elderly household is exempt from the gross-income test, but medical, standard, and shelter deductions still leave \$3,006 a month of net income, far above the limit of about \$1,300. The \$11,000 in the bank is also over the asset limit, so neither”
- Why: PolicyEngine counts \$3,844.58 a month for SNAP and doesn't subtract the farm-rent loss. The household meets the gross-income test because the head is elderly, but it fails the net-income and asset tests.

**Note on Claude Fable 5's answer**

- Published: “The model incorrectly exempted the elderly household from the gross-income eligibility test and then used medical and uncapped shelter deductions to manufacture net-income eligibility. It also applied”
- Should read: “The model was right to exempt the elderly household from the gross-income test, but it then used medical and uncapped shelter deductions to manufacture net-income eligibility. The correct deductions leave \$3,006 a month, far above the net-income limit of about \$1,300. The model also applied”
- Why: SNAP doesn't apply the gross-income test to a household with an elderly member. PolicyEngine's calculation has \$3,006 a month of net income after deductions.

**Note on Gemini 3 Flash Preview's answer**

- Published: “and omitted the basic income eligibility failure produced by approximately \$35,035 of annual income.”
- Should read: “and missed that the household fails it. SNAP counts \$46,135 of annual income, which leaves \$3,006 a month after deductions, far above the limit of about \$1,300.”
- Why: PolicyEngine counts \$3,844.58 a month for SNAP and doesn't subtract the farm-rent loss. The household fails the net-income test, not the gross-income test, which an elderly household doesn't have to meet.

**Note on GPT-5.4 mini's answer**

- Published: “ and accounting for the farm-rent loss, which yields approximately \$35,035 annually. That income fails PolicyEngine’s SNAP eligibility threshold,”
- Should read: “, which comes to \$46,135 annually. SNAP doesn't subtract the farm-rent loss. Even after deductions, that income fails PolicyEngine’s SNAP eligibility threshold,”
- Why: PolicyEngine counts \$3,844.58 a month for SNAP and doesn't subtract the farm-rent loss. After deductions, \$3,006 a month is left, far above the limit of about \$1,300.

**Note on GPT-5.6 Sol's answer**

- Published: “The household fails the income eligibility requirement before those deductions can support a benefit,”
- Should read: “After those deductions the household still has \$3,006 a month of net income and fails the net-income test,”
- Why: PolicyEngine takes the deductions off first. The household fails the net-income test, whose limit is about \$1,300 a month.

### `state_income_tax_before_refundable_credits`

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “It failed to start from federal AGI, which excludes the nontaxable Social Security income, and failed to apply Illinois's subtraction for qualifying pension income, leaving no Illinois taxable base.”
- Should read: “It started from a federal AGI of \$35,035 that wrongly includes all \$30,595 of Social Security, when the correct figure is \$4,440. It also failed to apply Illinois's subtraction for qualifying pension income, which leaves no Illinois taxable base.”
- Why: The model says that it applied the 4.95 percent rate to federal AGI of \$35,035. So it did start from federal AGI, but from a wrong figure.

## Household 099

### `child2_early_head_start_eligible`

**Note on the question**

- Published: “This household's approximately \$159,676 of program-relevant income greatly exceeds the roughly \$28,000–\$30,000 poverty threshold for a family of four”
- Should read: “This household's \$165,000 of countable income greatly exceeds the \$33,000 poverty guideline for a family of four”
- Why: PolicyEngine counts the couple's \$165,000 of wages for Early Head Start. The 2026 poverty guideline for four people is \$33,000.

**Note on Claude Haiku 4.5's answer**

- Published: “It also treated age four as within Early Head Start's birth-to-three eligibility range;”
- Should read: “It also said that some Early Head Start programs serve children up to age 4 and then called this four-year-old "under age 4";”
- Why: The model didn't place age four within the birth-to-three range. It relied on programs that it said go up to age 4, and then wrote that the child is under age 4.

### `child2_head_start_eligible`

**Note on the question**

- Published: “household income of approximately \$159,676”
- Should read: “household income of \$165,000”
- Why: PolicyEngine counts the couple's \$165,000 of wages for Head Start.

**Note on Kimi K3's answer**

- Published: “the household's approximately \$159,676 income”
- Should read: “the household's \$165,000 income”
- Why: PolicyEngine counts the couple's \$165,000 of wages for Head Start.

### `child2_wic_eligible`

**Note on the question**

- Published: “The household's approximately \$159,676 of annual income”
- Should read: “The household's \$166,154 of annual income”
- Why: PolicyEngine counts \$166,154 for WIC: \$165,000 of wages, \$1,010 of interest and \$144 of dividends.

**Note on GPT-5.4 mini's answer**

- Published: “household income of approximately \$159,676”
- Should read: “household income of \$166,154”
- Why: PolicyEngine counts \$166,154 for WIC: \$165,000 of wages, \$1,010 of interest and \$144 of dividends.

**Note on GPT-5.4 nano's answer**

- Published: “The household's approximately \$159,676 annual income”
- Should read: “The household's \$166,154 annual income”
- Why: PolicyEngine counts \$166,154 for WIC: \$165,000 of wages, \$1,010 of interest and \$144 of dividends.

### `federal_refundable_credits`

**Note on the question**

- Published: “This married-filing-jointly household has AGI near \$159,676 (wages \$165,000 plus \$1,010 interest, \$144 dividends, capital netting limited to a \$3,000 loss, less \$3,232 of traditional 401(k)/IRA contributions and the \$338 educator expense)”
- Should read: “In one reading the benchmark accepts, this married-filing-jointly household has AGI near \$159,729 (wages \$165,000 plus \$1,010 interest, \$144 dividends, capital netting limited to a \$3,000 loss, less \$3,087 of traditional 401(k) contributions and the \$338 educator expense)”
- Why: The items in the brackets, as the note first listed them, add up to \$159,584. The \$159,676 takes off the whole \$6,478 capital loss and leaves out the last two deductions, and the prompt doesn't say whether the retirement contributions were made. The couple can't deduct their \$144 of traditional IRA contributions, because both have a retirement plan at work and their income is over the limit. PolicyEngine's calculation has AGI of \$159,729.30.

- Published: “roughly \$127,000 of taxable income after the 2026 MFJ standard deduction, producing about \$17,400 of federal income tax before credits”
- Should read: “roughly \$125,500 of taxable income after the 2026 MFJ standard deduction and a \$2,000 charitable deduction, producing about \$17,000 of federal income tax before credits”
- Why: PolicyEngine's calculation has \$125,529.30 of taxable income, after the \$32,200 standard deduction and a \$2,000 charitable deduction. The tax on it before credits is \$17,031.48.

- Published: “EITC is zero because \$159,676 is far beyond the two-child MFJ phase-out”
- Should read: “EITC is zero because that AGI is far beyond the two-child MFJ phase-out”
- Why: The \$159,676 takes off the whole \$6,478 capital loss and leaves out two of the deductions. PolicyEngine's AGI of \$159,729.30 is far beyond the EITC's income range too.

- Published: “Every wrong model treated a refundability cap or the earned-income formula as a standalone entitlement instead of applying the unused-credit ceiling.”
- Should read: “Two wrong models refunded the per-child maximum without testing for unused credit, one found \$0 left to refund but reported \$1,200 anyway, and one reported \$600 of a credit that it called nonrefundable itself.”
- Why: Not every wrong model skipped the ceiling on unused credit. One applied it, found \$0 and then dropped that result, and another said that no additional child tax credit remains.

**Note on Claude Haiku 4.5's answer**

- Published: “It applied only the earned-income prong (15%”
- Should read: “It went back to the earned-income prong (15%”
- Why: The earned-income formula wasn't all the model applied. It first compared the credit with the tax and found \$0 left to refund.

- Published: “= \$24,375) and never the controlling ceiling that the ACTC cannot exceed the CTC disallowed by tax liability.”
- Should read: “= \$24,375), although it had stated the controlling ceiling that the ACTC cannot exceed the CTC left unused by tax liability. Its \$1,200 follows from neither.”
- Why: The model wrote that the refundable part is limited to the credit not used against tax, and that \$0 remains. The ceiling gives \$0 and the earned-income formula gives its full \$4,000 credit, so neither leads to \$1,200.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “as an automatic refund for any filer with earnings above the \$2,500 floor, skipping”
- Should read: “as an automatic refund, skipping”
- Why: The model only gives \$1,700 for each of this household's two children. It mentions neither the \$2,500 floor nor a rule for other filers.

- Published: “With roughly \$17,400 of federal income tax before credits”
- Should read: “With roughly \$17,000 of federal income tax before credits”
- Why: PolicyEngine's calculation has \$17,031.48 of federal income tax before credits.

- Published: “ It also used the 2025 \$1,700 cap instead of the 2026 indexed figure.”
- Should be left out.
- Why: The cap on the refundable part is \$1,700 per child for 2026 too. The model's cap was right.

**Note on GLM-5.3's answer**

- Published: “It correctly identified the OBBBA 2026 \$2,200 per-child CTC and the \$1,800 per-child refundable cap, then treated that cap as a guaranteed refund”
- Should read: “It correctly identified the OBBBA 2026 \$2,200 per-child CTC but put the per-child refundable cap at \$1,800 instead of \$1,700. It then treated that cap as a guaranteed refund”
- Why: The cap on the refundable part is \$1,700 per child for 2026 too.

- Published: “on about \$127,000 of taxable income the roughly \$17,400 tax”
- Should read: “on about \$125,500 of taxable income the roughly \$17,000 tax”
- Why: PolicyEngine's calculation has \$125,529.30 of taxable income, after the \$32,200 standard deduction and a \$2,000 charitable deduction. The tax on it before credits is \$17,031.48.

**Note on Kimi K2.6's answer**

- Published: “about \$17,400 of pre-credit federal tax fully absorbs the \$4,400 CTC under the §24(d) liability limitation, and \$159,676 of income”
- Should read: “about \$17,000 of pre-credit federal tax fully absorbs the \$4,400 CTC under the §24(d) liability limitation, and AGI of \$159,729”
- Why: PolicyEngine's calculation has AGI of \$159,729.30 and \$17,031.48 of federal income tax before credits.

**Note on Kimi K3's answer**

- Published: “the roughly \$17,400 of federal tax before credits leaves no CTC unused for the ACTC, and EITC is zero at \$159,676 of income”
- Should read: “the roughly \$17,000 of federal tax before credits leaves no CTC unused for the ACTC, and EITC is zero at \$159,729 of AGI”
- Why: PolicyEngine's calculation has AGI of \$159,729.30 and \$17,031.48 of federal income tax before credits.

## Household 100

### `child1_chip_eligible`

**Note on Claude Opus 4.7's answer**

- Published: “The model treated income below Montana's CHIP ceiling as sufficient for CHIP eligibility.”
- Should read: “The model found income below Montana's CHIP ceiling, said Child 1 met the categorical requirements and concluded that the child was eligible for CHIP.”
- Why: The model didn't rely on income alone. It also cited the child's age and the categorical requirements.

**Note on Claude Opus 4.8's answer**

- Published: “The model compared household income only with the CHIP upper limit and concluded that lower income establishes eligibility.”
- Should read: “In its CHIP answer, the model compared household income only with the CHIP upper limit, although its Medicaid answer found Child 1 eligible for Medicaid.”
- Why: In its answer on Child 1's Medicaid, the model compared the same income with the Medicaid limit and found the child eligible.

**Note on GPT-5.4 mini's answer**

- Published: “but failed to evaluate it”
- Should read: “but didn't apply its own answer that Child 1 is eligible for Medicaid”
- Why: The model did evaluate Medicaid in another answer, where it found Child 1 eligible. It didn't use that result for CHIP.

### `child1_head_start_eligible`

**Note on the question**

- Published: “an age window of 3 up to school entry. A 6-year-old is school-age, so Child 1 fails the age test”
- Should read: “an age window of 3 to 5. A 6-year-old is too old, so Child 1 fails the age test”
- Why: PolicyEngine's calculation counts Child 2, who is 5 and in school, as young enough and Child 1, who is 6, as too old. So the window doesn't end when school starts.

- Published: “Five models let low income override the age limit and stretched the preschool window to cover a 6-year-old.”
- Should read: “Five models counted age 6 as young enough for the program and also cited low income.”
- Why: Each of the five explanations accepts age 6 and also cites the low income, so the income didn't replace the age test.

- Published: “The sixth model got the age rule right but submitted a value that contradicted its own explanation.”
- Should read: “The sixth model rightly found the 6-year-old too old, though it gave the age range as only 3 to 4, and then submitted a value that contradicted its own explanation.”
- Why: The model gave the age range as 3 to 4, which is too narrow, because a 5-year-old also qualifies.

**Note on Claude Haiku 5.5's answer**

- Published: “its own explanation, not a mistake in the policy reasoning.”
- Should read: “its own explanation. The age range it gave, 3 to 4, is also too narrow, but a 6-year-old is outside the right range too.”
- Why: The model gave the age range as 3 to 4, although a 5-year-old also qualifies, so its policy reasoning had a mistake too.

**Note on Claude Opus 4.7's answer**

- Published: “In fact the preschool Head Start window ends before school age, so a 6-year-old is outside it.”
- Should read: “PolicyEngine's preschool Head Start window covers ages 3 to 5, so a 6-year-old is outside it.”
- Why: PolicyEngine's calculation counts Child 2, who is 5 and in school, as young enough and Child 1, who is 6, as too old. So the window doesn't end when school starts.

**Note on GPT-5.4 mini's answer**

- Published: “Head Start's preschool window (age 3 up to school entry)”
- Should read: “Head Start's preschool window (ages 3 to 5)”
- Why: PolicyEngine's calculation counts Child 2, who is 5 and in school, as young enough and Child 1, who is 6, as too old. So the window doesn't end when school starts.

- Published: “it approved eligibility on low income alone”
- Should read: “it approved eligibility at low income”
- Why: The model cited the child's age as well as low income, so it didn't decide on low income alone.

**Note on Grok 4.3's answer**

- Published: “without checking the preschool age limit”
- Should read: “without stating the preschool age limit”
- Why: The model counted age 6 as meeting the criteria. Its words give no age limit, but they don't show that it skipped the age test.

**Note on Qwen3.7-Max's answer**

- Published: “It then treated income below 100% of the poverty line as enough for eligibility.”
- Should read: “It then said that the household met both the income and the age criteria.”
- Why: The model didn't treat low income as enough. It said that the household met the income and age criteria.

- Published: “so income is irrelevant. It also miscounted the household as 3 people when there are 4.”
- Should read: “so income is irrelevant.”
- Why: The household is one adult and two children, so the model's count of three people is right.

### `child1_wic_eligible`

**Note on the question**

- Published: “The traced WIC income measure of approximately \$5,915 also exceeds the applicable 185%-of-FPL limit, so the child fails the income test as well.”
- Should read: “The household's wages of about \$5,915 are well below 185% of FPL, but low income can't make up for failing the age test.”
- Why: Wages of \$5,915 are about 22 percent of the three-person poverty guideline, far below 185 percent. PolicyEngine's calculation counts \$11,978.68 for WIC, wages and TANF together. That is below the limit of \$50,542, so the income test is met.

**Note on GPT-5.4 mini's answer**

- Published: “age test; the model also incorrectly described the traced household income as within the WIC limit.”
- Should read: “age test, and the very low income the model cited doesn't change that.”
- Why: The model only called the income very low, and that is right. Wages of \$5,915 are about 22 percent of the three-person poverty guideline, far below WIC's limit of 185 percent.

**Note on Qwen3.8-Max's answer**

- Published: “WIC's child age range and incorrectly treated the traced income as within the program limit.”
- Should read: “WIC's child age range, though it was right that the income is within the program limit.”
- Why: Wages of \$5,915 are about 22 percent of the three-person poverty guideline, far below WIC's limit of 185 percent, so the model was right about the income.

- Published: “Child 1 is not under age 5 and the traced income exceeds the applicable 185%-of-FPL threshold.”
- Should read: “Child 1 is not under age 5, so low income can't make the child eligible.”
- Why: Wages of \$5,915 are about 22 percent of the three-person poverty guideline, so the income doesn't exceed 185 percent of it.

### `child2_chip_eligible`

**Note on Claude Opus 4.8's answer**

- Published: “It skipped child2's Medicaid determination:”
- Should read: “It didn't apply its own answer that child2 is eligible for Medicaid:”
- Why: The model did answer the question on child2's Medicaid and found the child eligible. It didn't use that result for CHIP.

**Note on GPT-5.4 mini's answer**

- Published: “but returned yes without performing that condition's eligibility test.”
- Should read: “but returned yes although its own Medicaid answer found child2 eligible.”
- Why: The model did evaluate Medicaid in another answer, where it found child2 eligible. It didn't use that result for CHIP.

**Note on Qwen3.7-Max's answer**

- Published: “while omitting Medicaid eligibility.”
- Should read: “without applying its own answer that child2 is eligible for Medicaid.”
- Why: In its answer on child2's Medicaid, the model found the child eligible. Only its CHIP explanation leaves Medicaid out.

### `child2_head_start_eligible`

**Note on the question**

- Published: “Every model either capped Head Start at ages 3–4, assuming that 5-year-olds have moved to kindergarten, or never applied the TANF categorical pathway.”
- Should read: “Of the five models that answered 0, three said that age 5 is too old. The other two didn't say which rule Child 2 fails, and none of the five explanations mentions TANF.”
- Why: The sentence said every model, but 57 of the 62 models answered this question correctly and five answered 0.

### `child2_wic_eligible`

**Note on the question**

- Published: “Every model that answered treated 'under 5' as if it included age 5, or used a wider age range, and stopped once the income test passed.”
- Should read: “The twelve models that answered 1 counted a 5-year-old as young enough for WIC. Forty-nine models correctly answered 0, and one gave no answer.”
- Why: The sentence said every model that answered, but 49 of the 62 models correctly answered 0.

**Note on Inkling's answer**

- Published: “The model checked only the 185% FPL income test and assumed a 5-year-old is categorically eligible.”
- Should read: “The model counted a 5-year-old as categorically eligible and found income below the 185% FPL limit.”
- Why: The model named the child's age as well as the income when it said that the WIC requirements were met.

### `federal_refundable_credits`

**Note on Claude Opus 5's answer**

- Published: “It added the FLSA overtime premium on top of wages that already include overtime, which inflated the EITC.”
- Should read: “It raised its EITC from about \$2,366 to about \$2,905 for the FLSA overtime, which the wages already include.”
- Why: Adding the \$710 premium to the wages would give an EITC of \$2,650, not \$2,905. The model doesn't show how it got \$2,905.

### `free_school_meals_eligible`

**Note on the question**

- Published: “it receives \$8,625.89 of SNAP, which categorically confers free-meal status, and its countable income of \$11,979.68 (\$5,914.72 wages plus \$6,064.96 TANF)”
- Should read: “it receives \$6,924 of SNAP, which categorically confers free-meal status, and its countable income of \$11,978.68 (\$5,914.72 wages plus \$6,063.96 TANF)”
- Why: PolicyEngine's calculation has SNAP of \$6,924 a year. Countable income is \$11,978.68, made up of \$5,914.72 in wages and \$6,063.96 of TANF.

- Published: “so the free tier pays a \$7.15 daily per-child subsidy for the contiguous-US school year, \$2,261.92 annually.”
- Should read: “so the free tier pays a \$7.06 daily per-child subsidy for the contiguous-US school year. After the paid tier's \$0.84 a day is taken off, that comes to \$2,239.20 a year for both children.”
- Why: PolicyEngine's calculation has a free-meal subsidy of \$7.06 a day per child and a paid-tier subsidy of \$0.84. The yearly amount, \$2,239.20 for the two children, counts only the difference.

- Published: “Both models returned 0 without running either test.”
- Should read: “The two models that answered 0 showed neither test in their explanations.”
- Why: The benchmark has 62 models, and 60 of them answered 1. Only two answered 0, and their explanations name neither test.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “SNAP receipt of \$8,625.89 categorically confers free meals, and countable income of \$11,979.68 (wages \$5,914.72 plus TANF \$6,064.96)”
- Should read: “SNAP receipt of \$6,924 categorically confers free meals, and countable income of \$11,978.68 (wages \$5,914.72 plus TANF \$6,063.96)”
- Why: PolicyEngine's calculation has SNAP of \$6,924 a year. Countable income is \$11,978.68, made up of \$5,914.72 in wages and \$6,063.96 of TANF.

- Published: “generating \$7.15 per child per school day, \$2,261.92 annually.”
- Should read: “generating \$7.06 per child per school day. After the paid tier's \$0.84 a day is taken off, that comes to \$2,239.20 a year for both.”
- Why: PolicyEngine's calculation has a free-meal subsidy of \$7.06 a day per child and a paid-tier subsidy of \$0.84. The yearly amount, \$2,239.20 for the two children, counts only the difference.

**Note on GPT-5.4 nano's answer**

- Published: “(\$8,625.89 of SNAP automatically confers free meals) nor the 130%-of-poverty income test, which the household passes at 44% FPG on countable income of \$11,979.68.”
- Should read: “(\$6,924 of SNAP automatically confers free meals) nor the 130%-of-poverty income test, which the household passes at 44% FPG on countable income of \$11,978.68.”
- Why: PolicyEngine's calculation has SNAP of \$6,924 a year. Countable income is \$11,978.68, made up of \$5,914.72 in wages and \$6,063.96 of TANF.

- Published: “The correct derivation pays \$7.15 per school day for each of the two school-age children (ages 6 and 5) for \$2,261.92 annually;”
- Should read: “The correct derivation pays \$7.06 per school day for each of the two school-age children (ages 6 and 5), or \$2,239.20 a year for both after the paid tier's \$0.84 a day is taken off;”
- Why: PolicyEngine's calculation has a free-meal subsidy of \$7.06 a day per child and a paid-tier subsidy of \$0.84. The yearly amount, \$2,239.20 for the two children, counts only the difference.

### `head_medicaid_eligible`

**Note on the question**

- Published: “with MAGI of about \$5,915, which is 0.07 × FPL”
- Should read: “with about \$5,915 in wages and MAGI of about \$1,875, which is 0.07 × FPL”
- Why: Wages of \$5,915 are about 22 percent of the three-person poverty guideline. The 7 percent belongs to the income left after the retirement contributions, about \$1,875, which is the income PolicyEngine's calculation uses for Medicaid.

- Published: “The wrong models used an invented FPL dollar figure, applied an asset test, or treated ESI as disqualifying.”
- Should read: “Of the three wrong models, one put 138% of FPL about ten times too low and applied an asset test, another cited the head's insurance and earnings, and the third cited the income level and the lack of a qualifying trigger.”
- Why: One of the three wrong models did none of the things listed. It cited the income level and said that no qualifying trigger was given.

**Note on Claude Haiku 4.5's answer**

- Published: “when the real figure is about \$36,000”
- Should read: “when the real figure is more than \$37,000”
- Why: PolicyEngine's calculation uses a poverty guideline of \$27,320 for three people. 138 percent of that is about \$37,700.

- Published: “when \$5,915 is only 7% of FPL.”
- Should read: “when \$5,915 is only about 22% of FPL and the head's MAGI, after the retirement contributions, only 7%.”
- Why: Wages of \$5,915 are about 22 percent of the three-person poverty guideline. The 7 percent belongs to the income left after the retirement contributions, about \$1,875.

**Note on Claude Haiku 5.5's answer**

- Published: “when \$5,915 is 7% of FPL for a household of three”
- Should read: “when \$5,915 is about 22% of FPL for a household of three”
- Why: Wages of \$5,915 are about 22 percent of the three-person poverty guideline. The 7 percent belongs to the income left after the retirement contributions, about \$1,875.

### `head_wic_eligible`

**Note on GPT-5.4 mini's answer**

- Published: “The model explicitly acknowledged that no pregnant, postpartum, breastfeeding, or other qualifying adult category was stated,”
- Should read: “The model acknowledged that no pregnant, postpartum or caregiver-related category was stated,”
- Why: The model named pregnancy, the postpartum period and a caregiver-related category. It never mentioned breastfeeding.

### `reduced_price_school_meals_eligible`

**Note on Claude Haiku 4.5's answer**

- Published: “reduced-price meals and ignored that income at or below 130% qualifies for free meals.”
- Should read: “reduced-price meals, although its own free-meals answer found the household below 130% and eligible for free meals.”
- Why: In its answer on free meals, the model applied the 130 percent limit and found the household eligible.

**Note on Claude Opus 4.8's answer**

- Published: “even though the engine ratio is 44%.”
- Should read: “even though the household has only three people and its countable income, \$11,978.68 with TANF, is 44% of the guideline.”
- Why: The 44 percent is for countable income of \$11,978.68 and three people. Wages of \$5,915 alone are about 22 percent. PolicyEngine's calculation has countable income of \$11,978.68, made up of \$5,914.72 in wages and \$6,063.96 of TANF. That is 44 percent of the three-person poverty guideline of \$27,320.

- Published: “reduced-price band instead of the FREE tier, while also overlooking categorical eligibility for free meals.”
- Should read: “reduced-price band, although its own free-meals answer put the wages below 130% and awarded free meals. It also overlooked categorical eligibility for free meals.”
- Why: The model didn't choose reduced-price meals instead of free meals. It answered 1 for both, and its free-meals answer says that income is well below 130 percent.

### `snap`

**Note on DeepSeek V4 Pro's answer**

- Published: “It also left the 30% contribution unrounded instead of rounding it up to \$208.”
- Should read: “It also left its 30% contribution at \$180.66 instead of rounding it up. In the scored reading the contribution is \$208.”
- Why: The model's own contribution of \$180.66 rounds up to \$181. The \$208 comes from the scored reading's higher net income of \$690.65.

**Note on Gemini 3.7 Flash's answer**

- Published: “Submitted the full maximum of \$768 × 12 = \$9,216, contradicting its own \$9,072 explanation, with no reduction for income.”
- Should read: “Submitted \$9,216, which is \$768 a month, although its own explanation ends at \$9,072. It gives no calculation.”
- Why: The model never names a maximum benefit or says whether it made a reduction for income. The maximum for three people is \$785 a month, not \$768.

**Note on GPT-5.4 mini's answer**

- Published: “It also never subtracted the 30% contribution from the \$690.65 net income that wages plus \$505.31 TANF produce.”
- Should read: “It also never subtracted the household's 30% contribution. With wages and \$505.31 of TANF counted, net income is \$690.65 and the contribution is \$208.”
- Why: The contribution is 30 percent of net income, and it comes off the maximum benefit. It isn't subtracted from net income.

**Note on Qwen3.7-Max's answer**

- Published: “Its \$12,444 is above the \$9,420 3-person maximum and doesn't match its own \$766 × 12 = \$9,192 arithmetic.”
- Should read: “Its \$12,444 is above the \$9,420 3-person maximum. It wrote that \$766 × 12 is about \$12,444, but the product is \$9,192.”
- Why: The model never wrote \$9,192. It multiplied \$766 by 12 and got about \$12,444.

### `ssi`

**Note on Claude Fable 5's answer**

- Published: “requirement and proceeded directly to the earned-income calculation.”
- Should read: “requirement, noted that the \$2,800 in the bank is over the \$2,000 resource limit, set that test aside and moved on to the earned-income calculation.”
- Why: The model didn't go directly to the earnings. It first compared the bank balance with the resource limit and then decided not to apply it.

**Note on GPT-5.6 Luna's answer**

- Published: “solely from the generic disability fact and calculated a reduced federal SSI benefit.”
- Should read: “solely from the generic disability fact. It submitted a reduced benefit of \$9,480, although its explanation puts the benefit at the federal maximum of \$994 per month, or \$11,928 a year.”
- Why: The model's explanation mentions the earned-income exclusions but still puts the benefit at the federal maximum of \$994 per month, which is \$11,928 a year. The amount it submitted is lower.

### `state_refundable_credits`

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “It said Montana has no refundable EITC and that the household has no earned income.”
- Should read: “It took the household's earned income as zero and said no refundable Montana EITC or similar credit would apply.”
- Why: The model spoke of refundable credits "that would apply with zero earned income". It didn't say flatly that Montana has no refundable EITC.

**Note on Gemini 3.8 Flash's answer**

- Published: “Montana's refundable EITC is modeled at 20% of the federal EITC and comes to \$164.48 here.”
- Should read: “PolicyEngine models Montana's refundable EITC at 20% of the federal EITC. The reference amount here is \$164.48.”
- Why: The old sentence reads as if \$164.48 were PolicyEngine's own result. Its run gives \$164.46, and the reference, which uses whole dollars, is \$164.48.

**Note on GLM-5.2's answer**

- Published: “which is \$164.48 here.”
- Should read: “which is \$164.48 on this household's \$822.40 federal credit.”
- Why: The old sentence could be read as saying that the federal credit is \$164.48. The federal credit is \$822.40, and 20 percent of it is \$164.48.

**Note on GPT-5.5's answer**

- Published: “It inflated the federal EITC to \$4,207, missing that at \$5,915 of earned income the two-child credit is still in its 40% phase-in (\$2,366).”
- Should read: “It used a federal EITC of \$4,207, although its own answer on the federal credits puts it at 40% of \$5,915, or \$2,366.”
- Why: The model didn't miss the 40 percent rate. It used that rate and got \$2,366 in its answer on the federal refundable credits.

**Note on MiniMax M3's answer**

- Published: “which is \$164.48 here.”
- Should read: “which is \$164.48 on this household's \$822.40 federal credit.”
- Why: The old sentence could be read as saying that the federal credit is \$164.48. The federal credit is \$822.40, and 20 percent of it is \$164.48.

### `tanf`

**Note on Claude Sonnet 5.5's answer**

- Published: “The engine computes Montana TANF as the \$725 standard for three minus \$219.69 countable earnings, or \$6,063.75/year.”
- Should read: “PolicyEngine does model Montana TANF, as the \$725 monthly standard for three minus countable earnings, and its run gives \$6,063.96 a year. The reference uses the question's whole dollars and gives \$6,063.75.”
- Why: The \$6,063.75 is the reference, not PolicyEngine's result. PolicyEngine's run uses the amounts with their cents and gives \$6,063.96.

**Note on Gemini 3.8 Flash's answer**

- Published: “The engine computes it as \$725 minus \$219.69 countable earnings, or \$6,063.75/year.”
- Should read: “PolicyEngine does model it, as the \$725 monthly standard for three minus countable earnings, and its run gives \$6,063.96 a year. The reference uses the question's whole dollars and gives \$6,063.75.”
- Why: The \$6,063.75 is the reference, not PolicyEngine's result. PolicyEngine's run uses the amounts with their cents and gives \$6,063.96.

**Note on GLM-5.2's answer**

- Published: “It also compared gross income to the payment standard without applying the \$200 + 25% disregard. Countable income is \$219.69, far below \$725.”
- Should read: “It also said countable income exceeds the payment standard, although its own \$6,625 of earnings is below the \$7,236 a year it gives for that standard. After the \$200 + 25% disregard, countable income is \$219.69 a month, far below \$725.”
- Why: The model spoke of countable income after "limited deductions", not of gross income. Its own \$6,625 is less than its own \$7,236 standard.

**Note on GPT-5.6 Sol's answer**

- Published: “Its \$4,419.75 equals 12 × (\$588 − \$219.69).”
- Should read: “Its \$4,419.75 equals 12 × (\$588 − \$219.6875).”
- Why: Countable earnings are \$219.6875 a month before rounding. With \$219.69 the sum gives \$4,419.72.

**Note on GPT-6.1 Terra's answer**

- Published: “Its \$4,419.75 equals 12 × (\$588 − \$219.69).”
- Should read: “Its \$4,419.75 equals 12 × (\$588 − \$219.6875).”
- Why: Countable earnings are \$219.6875 a month before rounding. With \$219.69 the sum gives \$4,419.72.

**Note on Grok 4.5's answer**

- Published: “The correct amount is 12 × (\$725 − \$219.69) = \$6,063.75.”
- Should read: “The correct amount is 12 × (\$725 − \$219.6875) = \$6,063.75.”
- Why: Countable earnings are \$219.6875 a month before rounding. With \$219.69 the sum gives \$6,063.72.

**Note on Grok 4.6's answer**

- Published: “It used a \$588 payment standard instead of the 2026 standard for three of \$725, which yields \$4,416 instead of \$6,063.75.”
- Should read: “It used a \$588 payment standard instead of the 2026 standard for three, which is \$725, and rounded countable income to \$220. That gives \$4,416 instead of \$6,063.75.”
- Why: The \$4,416 comes from \$588 less a rounded \$220, times 12. The \$588 standard with unrounded countable income would give \$4,419.75.

**Note on Inkling's answer**

- Published: “instead of \$725, which yields \$368 instead of \$505.31/month.”
- Should read: “instead of \$725. That gives about \$368 a month instead of \$505.31.”
- Why: The old sentence could be read as saying that the \$725 standard gives \$368. The \$368 comes from the \$588 the model used.

**Note on Qwen3.7-Max's answer**

- Published: “It also compared gross annual income to the payment standard without the \$200 + 25% disregard.”
- Should read: “It compared the resulting \$6,625 with an income limit of about \$6,600 to \$7,200 a year. It then said countable income might be at or above the payment standard, without working out the \$200 + 25% disregard.”
- Why: The model set its gross income against an annual income limit, not against the payment standard. It compared countable income with the payment standard, but gave no amount for it.

## Household 101

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “a 2025 or made-up standard deduction (\$15,000–\$15,800)”
- Should read: “an outdated or made-up standard deduction (\$13,600 to \$15,800)”
- Why: One model used a standard deduction of \$14,600 and another used \$13,600. Both are below the range the note gave.

**Note on Claude Haiku 4.5's answer**

- Published: “It also taxed almost all income at 12%, skipping the 22% bracket above \$50,400.”
- Should read: “It also taxed \$75,630 at 12% and only \$100 at 22%, although the 22% bracket starts at \$50,400.”
- Why: The model didn't skip the 22% bracket but put only \$100 in it. Of its \$87,230 of taxable income, \$36,830 is above \$50,400.

**Note on Claude Opus 5's answer**

- Published: “It then switched to \$13,876 with no stated reason,”
- Should read: “It then switched to \$13,876, saying only that this came from 'using bracket thresholds',”
- Why: The model does give a reason, 'using bracket thresholds'. The thresholds it lists give \$13,418.60.

**Note on GPT-5.4 nano's answer**

- Published: “It claimed itemized medical deductions without applying the 7.5%-of-AGI floor. The \$2,520 of medical costs is well below the \$7,585 floor,”
- Should read: “It says it took off the standard deduction and also adjusted for itemized medical costs, without giving amounts. The \$2,520 of medical costs is well below the floor of 7.5% of AGI, or \$7,585,”
- Why: The model mentions the standard deduction and 'itemized medical effects' but gives no amounts. It doesn't say whether it applied the floor.

**Note on Qwen3.8-Max's answer**

- Published: “It used the pre-TCJA combined deduction of \$13,600 and ignored the deductible \$1,870 capital loss.”
- Should read: “It used a \$13,600 standard deduction instead of \$16,100 and set the \$1,870 capital loss against the tax-exempt pension instead of deducting it from wages.”
- Why: The model calls the \$13,600 the standard deduction for a single filer. It didn't ignore the loss but set it against the \$2,308 pension.

- Published: “It taxed everything above \$12,400 at 12%, skipping the 22% bracket.”
- Should read: “It said it taxed everything above \$12,400 at 12%, which skips the 22% bracket, but that would give \$10,480, not its \$14,705.50.”
- Why: 10% of \$12,400 plus 12% of \$77,000 is \$1,240 + \$9,240 = \$10,480. The model gave \$14,705.50 for the same calculation.

### `payroll_tax`

**Note on MiniMax M3's answer**

- Published: “then reported \$0 by treating 'no Texas state payroll tax' as meaning no payroll tax at all.”
- Should read: “then reported \$0, saying only that 'the returned numeric answer indicates zero' under Texas rules with no state payroll tax.”
- Why: The model points to a returned answer of zero. It doesn't say that having no state payroll tax means no federal payroll tax.

## Household 102

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Under the pre-tax ESI reading, it is \$5,145.42.”
- Should read: “If only the \$7,989 ESI premium comes out of pay before tax, the same schedule gives \$5,145.42.”
- Why: The benchmark accepts other amounts too when that premium is pre-tax. Examples are \$5,147 from the tax table and \$5,097.42 when the other \$400 premium is pre-tax as well.

- Published: “inflation projections of them (\$30,000–\$30,840 deduction, a \$23,800–\$24,518 bracket).”
- Should read: “inflation projections of them, such as a \$30,000 or \$30,800 deduction and a 10% bracket ending at \$23,850 or \$24,500.”
- Why: The ranges left out one model, which projected the deduction from \$30,000 to \$32,600 and ended the 10% bracket at \$24,800.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “the 10%/12% brackets would give about \$6,387.”
- Should read: “the 2026 10%/12% brackets would give \$6,368.12.”
- Why: The 10% bracket ends at \$24,800 in 2026. \$2,480 plus 12% of the other \$32,401 is \$6,368.12.

**Note on GLM-5.2's answer**

- Published: “The model computed \$6,398.12 using outdated values (a \$30,000 deduction and a \$23,800 bracket) and stated that no nonrefundable credits apply.”
- Should read: “The model used a \$30,000 deduction and a 10% bracket ending at \$23,800, both too low for 2026, and wrote \$6,398.12, although its own formula gives \$6,388.12. It put the child tax credit and the child and dependent care credit at \$0.”
- Why: \$2,380 plus 12% of \$33,401 is \$6,388.12. The model put these two credits at zero and said nothing about other credits.

### `payroll_tax`

**Note on the question**

- Published: “stated this rule, and five wrote \$6,670.80 or about \$6,671 in their reasoning, but they then submitted a different number because of transcription, rounding or multiplication slips.”
- Should read: “stated this rule but submitted a different number because of a transcription, rounding or multiplication slip. Five of them wrote \$6,670.80 or about \$6,671 in their reasoning.”
- Why: The multiplication slip was not made by one of the five models that wrote the right total. It was made by another model, which never wrote that total.

- Published: “One misstated the Medicare rate,”
- Should read: “One worked out Medicare at 14.5% instead of 1.45%,”
- Why: The model stated the correct Medicare rate of 1.45% and then multiplied by 0.145.

**Note on Claude Haiku 4.5's answer**

- Published: “on whether the \$8,389 of premiums are pre-tax and submitted”
- Should read: “on whether the \$8,389 of premiums lower the wages that each tax applies to and submitted”
- Why: The model kept calling the premiums pre-tax. What it changed was whether Social Security and Medicare apply to wages before or after them.

### `spouse_medicare_eligible`

**Note on GPT-6 Astra's answer**

- Published: “The actual pathway requires receipt of Social Security disability benefits for 24 months, or ALS or ESRD.”
- Should read: “Under 65, Medicare actually requires 24 months of Social Security disability benefit entitlement, SSDI with ALS, or qualifying ESRD.”
- Why: ALS opens Medicare only together with Social Security disability benefits, not on its own.

**Note on GPT-6.1 Terra's answer**

- Published: “but that criterion is 24 months of Social Security disability benefit entitlement (or ALS or ESRD), not disability status.”
- Should read: “but disability status alone is not enough. Under 65, Medicare requires 24 months of Social Security disability benefit entitlement, SSDI with ALS, or qualifying ESRD.”
- Why: ALS opens Medicare only together with Social Security disability benefits, not on its own.

- Published: “The spouse's SSDI is \$0, so the 26-year-old fails every route.”
- Should read: “The household lists no SSDI, ALS or ESRD for the 26-year-old spouse, so no route is met.”
- Why: Qualifying end-stage renal disease opens Medicare without SSDI. That route is closed because the household does not list the disease.

### `state_income_tax_before_refundable_credits`

**Note on Claude Haiku 5.5's answer**

- Published: “Its \$2,700 implies a rate of about 4.25% or higher on a base near \$63,500.”
- Should read: “It gave no rate and no taxable income to explain its \$2,700.”
- Why: The model named no rate or taxable income, and \$2,700 fits other pairs as well. For example, 4% of \$67,500 is \$2,700.

**Note on Claude Opus 5's answer**

- Published: “'PolicyEngine parameters'”
- Should read: “'PolicyEngine NC parameters'”
- Why: The model wrote "PolicyEngine NC parameters", so the note quoted it wrongly.

- Published: “so it used the old rate and an outdated standard deduction instead of 3.99% and \$25,500.”
- Should read: “which is the 2025 rate with an outdated standard deduction, but the model named only 3.99% and \$25,500.”
- Why: The model wrote 3.99% and \$25,500. It named no other rate or deduction for the \$2,792.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “of the full \$87,201 AGI. The model effectively skipped NC's \$25,500 joint standard deduction and used the 2025 rate instead of 3.99%.”
- Should read: “of the full \$87,201 AGI, although the model said it applied that rate to income after the standard deduction. NC's joint standard deduction is \$25,500, and the 2026 rate is 3.99%.”
- Why: The model said that it applied the rate after the standard deduction. The note did not mention that.

**Note on Grok 4.3's answer**

- Published: “\$2,800 matches 4.25% × (\$87,201 − \$21,500) ≈ \$2,792.”
- Should read: “\$2,800 is close to 4.25% × (\$87,201 − \$21,500) = \$2,792.29.”
- Why: 4.25% of \$65,701 is \$2,792.29, which is near \$2,800 but does not match it.

- Published: “The model used the outdated \$21,500 joint deduction and the 2025 rate instead of \$25,500 and 3.99%, which give \$2,461.87.”
- Should read: “The model named neither its rate nor its deduction, so the 2025 rate and an outdated deduction are only a possible cause. NC's \$25,500 joint deduction and the 2026 rate of 3.99% give \$2,461.87.”
- Why: The model wrote only that a flat rate on taxable income after the standard deduction gives about \$2,800. It gave no rate and no deduction amount.

## Household 104

### `snap`

**Note on Claude Opus 5's answer**

- Published: “The model's \$196 a month comes only from that omission.”
- Should read: “The model also took a medical deduction that the reference doesn't have, and it didn't show how it got \$196 a month.”
- Why: The model's amount also rests on a standard deduction of about \$205 and a medical deduction of about \$340 less \$35.

## Household 107

### `federal_income_tax_before_refundable_credits`

**Note on DeepSeek V4 Pro's answer**

- Published: “OBBBA's permanent \$16,100 standard deduction, \$2,050 aged addition and \$6,000 senior deduction actually apply.”
- Should read: “OBBBA's \$16,100 standard deduction, the \$2,050 aged addition and a temporary \$6,000 senior deduction actually apply.”
- Why: The old sentence could be read as calling the \$6,000 senior deduction permanent. It is temporary, as the note on the question says.

- Published: “It also left the \$6,948 of disability benefits out of income, which the benchmark accepts if the worker paid for the plan with money already taxed. It then miscomputed taxable Social Security as \$3,335.50. With those benefits counted, it is \$5,473.25 under the 85% tier above \$34,000.”
- Should read: “It also treated the \$6,948 of disability benefits as Social Security, which gave \$3,335.50 of taxable Social Security. The reference counts those benefits as other income, which makes \$5,473.25 of the Social Security taxable.”
- Why: The model's taxable and nontaxable Social Security, \$3,335.50 and \$32,322.50, add up to \$35,658. That is the \$28,710 of Social Security plus the \$6,948 of disability benefits.

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “It also left out the \$6,948 of disability benefits, which the benchmark accepts if the worker paid for the plan with money already taxed, and understated taxable Social Security at \$3,335.50 instead of the \$5,473.25 that is taxable with those benefits counted, which gave \$152.75 instead of \$211.32.”
- Should read: “Its \$3,335.50 of taxable Social Security is what the formula gives if the \$6,948 of disability benefits counts as Social Security. The reference of \$211.32 counts those benefits as other income, which makes \$5,473.25 of the Social Security taxable.”
- Why: Without the disability benefits, the formula gives \$1,598.50 of taxable Social Security. The model's \$3,335.50 is the amount with those benefits counted as Social Security.

**Note on Gemini 3.5 Flash's answer**

- Published: “It also built AGI of \$17,178 by leaving out the \$6,948 of disability benefits, which the benchmark accepts if the worker paid for the plan with money already taxed, and using only \$3,336 of taxable Social Security instead of the \$5,473.25 that is taxable with those benefits counted.”
- Should read: “Its AGI of \$17,178 includes \$3,336 of taxable Social Security, which is what the formula gives if the \$6,948 of disability benefits counts as Social Security. The reference counts those benefits as other income, which makes \$5,473.25 of the Social Security taxable and AGI \$26,263.25.”
- Why: Without the disability benefits, the formula gives \$1,598.50 of taxable Social Security. The model's \$3,336 is the rounded amount with those benefits counted as Social Security.

**Note on Gemini 3.7 Flash's answer**

- Published: “Its \$811.33 equals 10% of \$26,263.25 − \$18,150 = \$8,113.25.”
- Should read: “Its \$811.33 is 10% of \$8,113.25, which is \$26,263.25 less \$18,150.”
- Why: The deduction comes off before the 10 percent is taken. The old sentence ran the two steps into one equation, which doesn't hold as printed.

**Note on GPT-5.6 Luna's answer**

- Published: “It skipped the second tier, which adds 85% of the excess over \$34,000 and yields \$5,473.25 of taxable benefits.”
- Should read: “It skipped the second tier. Only the first \$9,000 above \$25,000 counts at 50%, and the \$1,145 above \$34,000 counts at 85%, which makes \$4,500 + \$973.25 = \$5,473.25 of the benefits taxable.”
- Why: Adding 85 percent of the excess to the \$5,072.50 in the sentence before gives \$6,045.75, not \$5,473.25. The first tier stops at \$4,500.

### `federal_refundable_credits`

**Note on Qwen3.7-Max's answer**

- Published: “The model incorrectly carried the temporary 2021 removal of the childless EITC upper age limit into 2026, even though a 75-year-old is outside the applicable age range.”
- Should read: “The model said that the childless EITC had no upper age limit for 2021 only, but for 2026 it checked only the minimum age of 25 and passed a 75-year-old, who is outside the applicable age range.”
- Why: The model didn't carry the 2021 rule into 2026. It calls that rule temporary, then names only a minimum age for 2026 and never the upper limit.

- Published: “It also understated AGI by omitting the taxable pension and applicable taxable Social Security income, placing the filer inside the phaseout range when the household’s income exceeds the childless EITC cutoff.”
- Should read: “It worked out the \$120 from an AGI of \$15,440.50, which includes the wages, the pension and the taxable Social Security.”
- Why: The model left out neither the pension nor the taxable Social Security. Its federal tax answer adds \$6,366 of wages, \$7,476 of pension and \$1,598.50 of taxable Social Security to get the \$15,440.50.

### `head_medicaid_eligible`

**Note on the question**

- Published: “has MAGI income of 2.67 times FPL,”
- Should read: “has MAGI income of 3.10 times FPL (2.67 if the \$6,948 of disability benefits isn't taxable),”
- Why: PolicyEngine's calculation has MAGI of \$49,499.50, or 3.10 times the poverty guideline, with the disability benefits as taxable income. The prompt doesn't say who paid for the plan, and without the benefits the ratio is 2.67.

### `snap`

**Note on the question**

- Published: “SNAP eligibility is screened before calculating deductions and the benefit formula. This household’s roughly \$4,125 monthly gross income exceeds the applicable one-person income threshold, so shelter, utility, standard, and earned-income deductions do not produce eligibility and the annual benefit is \$0.”
- Should read: “A household with someone aged 60 or older doesn’t have to pass SNAP’s gross income test, but it must pass the net income test. Deductions bring this household’s roughly \$4,125 of monthly income down to \$3,642, far above the one-person limit of about \$1,300, so the annual benefit is \$0.”
- Why: The head is 75, so the household doesn't have to pass SNAP's gross income test. PolicyEngine's calculation takes \$482.99 of deductions from \$4,124.96 a month, and the \$3,642 left fails the net income test.

**Note on Claude Opus 5's answer**

- Published: “The household fails the applicable income screen before that deduction can generate a benefit, yielding”
- Should read: “The household still has \$3,642 a month after deductions and fails the net income test, yielding”
- Why: The head is 75, so the household doesn't have to pass SNAP's gross income test. PolicyEngine's calculation takes \$482.99 of deductions from \$4,124.96 a month, and the \$3,642 left fails the net income test.

**Note on GPT-5.4 mini's answer**

- Published: “Gross monthly income of about \$4,125 exceeds the threshold,”
- Should read: “Income of \$3,642 a month after deductions exceeds the net income limit,”
- Why: The head is 75, so the household doesn't have to pass SNAP's gross income test. PolicyEngine's calculation takes \$482.99 of deductions from \$4,124.96 a month, and the \$3,642 left fails the net income test.

**Note on GPT-5.5's answer**

- Published: “overcoming the household’s initial income ineligibility. It also contradicted”
- Should read: “bringing the household’s income low enough. The deductions leave \$3,642 a month, which is above the net income limit. The model also contradicted”
- Why: The head is 75, so the household doesn't have to pass SNAP's gross income test. PolicyEngine's calculation takes \$482.99 of deductions from \$4,124.96 a month, and the \$3,642 left fails the net income test.

- Published: “so \$3,504 is the maximum allotment rather than”
- Should read: “so \$3,504 is twelve times that \$292 rather than”
- Why: The \$3,504 isn't the maximum. In PolicyEngine's calculation the most that one person can get is \$298 a month, \$3,576 for the year.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “is roughly \$11,442 (wages \$6,366 + taxable pension \$7,476 + taxable Social Security \$1,598, less Ohio's deduction for federally taxable Social Security and the \$2,400 personal exemption; the \$6,948 of disability benefits never enter federal AGI), which sits”
- Should read: “is roughly \$10,976 (wages \$6,366 + taxable pension \$7,476 + disability benefits \$6,948 + taxable Social Security \$5,473, less Ohio's deductions for the last two, \$465 of medical costs and the \$2,400 personal exemption), which sits”
- Why: The prompt doesn't say who paid for the disability plan. If the employer did, the benefits are taxable and belong in AGI, and Ohio taxable income is still below \$26,050. PolicyEngine's calculation, where an employer paid for the disability plan, has Ohio taxable income of \$10,976.37. Ohio lets the head deduct the disability benefits, so they don't raise it to \$18,390.

- Published: “and then patched the result with credits, producing a positive liability where the statute produces none.”
- Should read: “and ended with a positive liability where the statute produces none. Three of them subtracted credits on the way.”
- Why: One of the four models used no credits. It says that no nonrefundable credits apply and reports the full \$644.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “It compounded this by adding the \$6,948 of disability benefits to Ohio AGI, which never enter federal AGI and therefore never enter Ohio's starting base.”
- Should read: “It counted the \$6,948 of disability benefits as taxable. They are part of federal AGI if an employer paid for the plan, but Ohio deducts them.”
- Why: The prompt doesn't say who paid for the disability plan. If the employer did, the benefits do enter federal AGI. PolicyEngine's calculation includes the \$6,948 in federal AGI and then deducts it for Ohio, which leaves Ohio taxable income of \$10,976.37.

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “The model reached the correct Ohio taxable income of \$11,442 but multiplied”
- Should read: “The model put Ohio taxable income at \$11,442, against \$10,976 in PolicyEngine's calculation, and multiplied”
- Why: PolicyEngine's calculation has Ohio taxable income of \$10,976.37.

## Household 108

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Every model instead built AGI of \$18,048 by counting the \$10,392 as taxable pension income, then subtracted a stale, projected or pre-TCJA deduction to get a small positive 10%-bracket tax.”
- Should read: “All 15 answers above \$0 instead built AGI of \$18,048 by counting the \$10,392 as taxable income, then subtracted too small a deduction and taxed the rest at 10%.”
- Why: 47 of the 62 models answered \$0, and some of them counted only the \$7,656 of wages. Only the 15 answers above \$0 fit the description, and several of those never call the \$10,392 a pension.

**Note on GLM-5.2's answer**

- Published: “It estimated the deduction at \$15,400 + \$2,050 = \$17,450 rather than the 2026 base of \$16,100, and ignored”
- Should read: “It estimated the base deduction at \$15,400 rather than \$16,100, so its total with the \$2,050 aged add-on was \$17,450 rather than \$18,150, and it ignored”
- Why: The note compared the model's total deduction of \$17,450 with the base amount alone. With the same \$2,050 aged add-on, the 2026 total is \$18,150.

### `federal_refundable_credits`

**Note on the question**

- Published: “Both answers that gave a number applied the 7.65% childless phase-in to the \$7,656 in wages and skipped the age test.”
- Should read: “Both answers above \$0 applied the 7.65% childless phase-in to the \$7,656 in wages without the under-65 limit.”
- Why: 61 models gave a number, and 59 of them correctly answered \$0. Of the two answers above \$0, one said there is no upper age limit and the other did not mention age.

### `snap`

**Note on Claude Sonnet 5.5's answer**

- Published: “It understated net income at about \$1,350 (it is”
- Should read: “It put net income at about \$1,350 a month or more (it is”
- Why: The model wrote about \$1,350 a month or more. That is a lower bound, and \$2,239 is above it.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Every model that gave an answer counted the \$10,392 non-SS survivor benefits as taxable, which produced a Wisconsin AGI of \$18,048.”
- Should read: “Most answers above \$0 counted the \$10,392 non-SS survivor benefits as taxable, which puts Wisconsin AGI at \$18,048.”
- Why: 50 models answered \$0, and some of them left the \$10,392 out. One of those put Wisconsin AGI at \$7,656.

- Published: “\$7,656 of wages,”
- Should read: “\$7,656 of wages less \$2,434.80 of Medicare premiums,”
- Why: PolicyEngine's calculation takes \$2,434.80 of Medicare premiums off the \$7,656 of wages, which leaves Wisconsin AGI of \$5,221.20.

- Published: “Separately, even on the models' own taxable-income figures, Wisconsin's nonrefundable school property tax credit for renters would have wiped out their liabilities: \$7,200 rent becomes \$1,440 of rent-equivalent property tax, and 12% of that is a \$172.80 credit, more than any model's pre-credit tax of \$94 to \$162.”
- Should read: “Separately, ten of the 11 answers above \$0 don't mention Wisconsin's nonrefundable school property tax credit for renters, which would have wiped out their tax: \$7,200 rent becomes \$1,440 of rent-equivalent property tax, and 12% of that is a \$172.80 credit, more than the \$94 to \$162 in those ten answers. The other answer, \$70, is after the credit, and the model doesn't show how it got there.”
- Why: Two models that answered \$0 put the tax before the credit at about \$210 and \$230. The model that answered \$70 had already applied the credit and gave no tax before it.

- Published: “No model got both points right, so none reached \$0.”
- Should read: “Fifty models answered \$0, some by leaving out the survivor benefits and some by applying this credit.”
- Why: 50 of the 62 models answered \$0. At least two of them left out the survivor benefits and also said that the renters' credit would remove any tax.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “\$7,656 of wages,”
- Should read: “\$7,656 of wages less \$2,434.80 of Medicare premiums,”
- Why: PolicyEngine's calculation takes \$2,434.80 of Medicare premiums off the \$7,656 of wages, which leaves Wisconsin AGI of \$5,221.20.

**Note on DeepSeek V4 Pro's answer**

- Published: “\$7,656 of wages,”
- Should read: “\$7,656 of wages less \$2,434.80 of Medicare premiums,”
- Why: PolicyEngine's calculation takes \$2,434.80 of Medicare premiums off the \$7,656 of wages, which leaves Wisconsin AGI of \$5,221.20.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “\$7,656 of wages,”
- Should read: “\$7,656 of wages less \$2,434.80 of Medicare premiums,”
- Why: PolicyEngine's calculation takes \$2,434.80 of Medicare premiums off the \$7,656 of wages, which leaves Wisconsin AGI of \$5,221.20.

**Note on Gemini 3.5 Flash's answer**

- Published: “Applied the Wisconsin renter school property tax credit but undersized it.”
- Should read: “Said it applied the Wisconsin renter school property tax credit, but showed neither the credit's amount nor the tax before it.”
- Why: The model says it reduced its tax by the credit but gives no amount for it. Its words don't show that the credit was too small.

- Published: “gives \$172.80, more than its pre-credit tax, so a \$70 balance should not remain. It also included”
- Should read: “gives \$172.80, but the explanation doesn't show why \$70 is left. The model also included”
- Why: The model never states its tax before the credit, so nothing shows that \$172.80 is more than that tax.

- Published: “\$7,656 of wages and the standard deduction”
- Should read: “\$7,656 of wages less \$2,434.80 of Medicare premiums, and the standard deduction”
- Why: PolicyEngine's calculation takes \$2,434.80 of Medicare premiums off the \$7,656 of wages, which leaves Wisconsin AGI of \$5,221.20.

**Note on GLM-5.2's answer**

- Published: “\$7,656 of wages, and the \$12,760+ standard deduction”
- Should read: “\$7,656 of wages less \$2,434.80 of Medicare premiums, and the \$13,960 standard deduction”
- Why: PolicyEngine's calculation takes \$2,434.80 of Medicare premiums off the \$7,656 of wages, which leaves Wisconsin AGI of \$5,221.20. The standard deduction is \$13,960.

**Note on GPT-5.6 Luna's answer**

- Published: “\$7,656 of wages as Wisconsin income”
- Should read: “\$7,656 of wages less \$2,434.80 of Medicare premiums as Wisconsin income”
- Why: PolicyEngine's calculation takes \$2,434.80 of Medicare premiums off the \$7,656 of wages, which leaves Wisconsin AGI of \$5,221.20.

**Note on GPT-6 Luna's answer**

- Published: “\$7,656 of wages,”
- Should read: “\$7,656 of wages less \$2,434.80 of Medicare premiums,”
- Why: PolicyEngine's calculation takes \$2,434.80 of Medicare premiums off the \$7,656 of wages, which leaves Wisconsin AGI of \$5,221.20.

**Note on GPT-6.1 Terra's answer**

- Published: “\$7,656 of wages,”
- Should read: “\$7,656 of wages less \$2,434.80 of Medicare premiums,”
- Why: PolicyEngine's calculation takes \$2,434.80 of Medicare premiums off the \$7,656 of wages, which leaves Wisconsin AGI of \$5,221.20.

**Note on Grok Build 0.1's answer**

- Published: “\$7,656 of wages,”
- Should read: “\$7,656 of wages less \$2,434.80 of Medicare premiums,”
- Why: PolicyEngine's calculation takes \$2,434.80 of Medicare premiums off the \$7,656 of wages, which leaves Wisconsin AGI of \$5,221.20.

**Note on Kimi K2.6's answer**

- Published: “\$7,656 of wages as Wisconsin income”
- Should read: “\$7,656 of wages less \$2,434.80 of Medicare premiums as Wisconsin income”
- Why: PolicyEngine's calculation takes \$2,434.80 of Medicare premiums off the \$7,656 of wages, which leaves Wisconsin AGI of \$5,221.20.

**Note on Muse Spark 1.3's answer**

- Published: “\$7,656 of wages,”
- Should read: “\$7,656 of wages less \$2,434.80 of Medicare premiums,”
- Why: PolicyEngine's calculation takes \$2,434.80 of Medicare premiums off the \$7,656 of wages, which leaves Wisconsin AGI of \$5,221.20.

**Note on Muse Wonder's answer**

- Published: “\$7,656 of wages,”
- Should read: “\$7,656 of wages less \$2,434.80 of Medicare premiums,”
- Why: PolicyEngine's calculation takes \$2,434.80 of Medicare premiums off the \$7,656 of wages, which leaves Wisconsin AGI of \$5,221.20.

### `state_refundable_credits`

**Note on Claude Opus 5's answer**

- Published: “so it subtracted too little under the 8.785%-over-\$8,060 rule.”
- Should read: “but \$18,000 gives about \$453 under the 8.785%-over-\$8,060 formula, so its \$371 doesn't follow from that income.”
- Why: At \$18,000 of income the formula takes \$873.23 off the \$1,440, and 80 percent of the rest is \$453.42, not \$371.

**Note on Kimi K2.6's answer**

- Published: “so its answer could not be scored against the \$271.39 Wisconsin homestead credit”
- Should read: “so there was no number to compare with the \$271.39 Wisconsin homestead credit”
- Why: The missing answer was recorded as a blank against \$271.39, so it wasn't left out of the scoring.

## Household 109

### `child1_chip_eligible`

**Note on Claude Opus 4.7's answer**

- Published: “The model calculated MAGI and compared it only with CHIP's upper-income limit.”
- Should read: “In its CHIP answer, the model calculated MAGI and compared it only with CHIP's upper-income limit.”
- Why: In its separate Medicaid answer for this child, the model compared the same MAGI with a Medicaid limit of 133 percent of the poverty level.

- Published: “It failed to test the lower Medicaid eligibility pathway first; at this income,”
- Should read: “It found the child eligible for Medicaid in a separate answer but didn't apply that here: at this income,”
- Why: The model did test the child for Medicaid, in its answer to the Medicaid question, and answered 1. It didn't carry that over to CHIP.

### `child1_medicaid_eligible`

**Note on the question**

- Published: “in a household of five with roughly \$21,600 of MAGI sits at 0.72 FPL”
- Should read: “in this household of five sits at 0.72 FPL”
- Why: PolicyEngine's calculation has MAGI of \$27,880.57, which is 72 percent of the poverty guideline for five people, \$38,680. \$21,600 would be about 56 percent.

- Published: “Both models returned 0 without ever running that ratio, treating Medicaid eligibility as something the prompt had to assert rather than something the stated income and age determine.”
- Should read: “Both models returned 0 without running that ratio: one gave no reason, and the other said the prompt gave no qualifying indicators.”
- Why: Only one of the two models pointed to indicators missing from the prompt. The other just said the child isn't eligible.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “A correct derivation divides roughly \$21,600 of MAGI by the family-of-five poverty guideline”
- Should read: “A correct derivation divides household MAGI by the family-of-five poverty guideline”
- Why: PolicyEngine's calculation has MAGI of \$27,880.57, which is 72 percent of the poverty guideline for five people, \$38,680. \$21,600 would be about 56 percent.

- Published: “non-expansion adult rule (no coverage for non-disabled, non-pregnant enrollees) to a child”
- Should read: “non-expansion adult rule to a child”
- Why: The benchmark also accepts Medicaid for a parent who keeps the Medicaid that covered the recent pregnancy, so non-disabled, non-pregnant adults aren't all shut out.

**Note on GPT-5.4 nano's answer**

- Published: “in the prompt and imposed an asset screen, but the children's”
- Should read: “in the prompt, but the children's”
- Why: The model only said that no income or asset indicators were provided. It didn't compare the household's assets with any limit.

- Published: “Applying the OLDER\_CHILD category's 133% FPL limit to this household's approximately \$21,600 MAGI yields 0.72 FPL and eligibility; the model”
- Should read: “The household's MAGI is 0.72 FPL, below the OLDER\_CHILD category's 133% FPL limit, so the child is eligible; the model”
- Why: The 0.72 is income divided by the poverty guideline, and the 133 percent limit is then compared with it. A MAGI of \$21,600 doesn't fit either, because the household's adjusted gross income is \$27,880.57.

### `child2_chip_eligible`

**Note on Claude Haiku 4.5's answer**

- Published: “but never performed that prerequisite test.”
- Should read: “but didn't apply its own separate finding that this child is eligible for Medicaid.”
- Why: In its Medicaid answer for this child, the model compared \$30,000 with a limit of about \$62,400 and answered 1.

**Note on Claude Opus 4.7's answer**

- Published: “The model compared its estimated MAGI only with CHIP's upper income limit and omitted Medicaid eligibility.”
- Should read: “In its CHIP answer, the model compared its estimated MAGI only with CHIP's upper income limit and left out its separate finding that child2 is eligible for Medicaid.”
- Why: In its Medicaid answer for this child, the model compared the same MAGI with a Medicaid limit of about \$48,651 and answered 1.

**Note on Qwen3.8-Max's answer**

- Published: “without testing Medicaid eligibility.”
- Should read: “without applying its separate finding that child2 is eligible for Medicaid.”
- Why: In its Medicaid answer for this child, the model said the household's income is low enough for Medicaid and answered 1.

### `child2_head_start_eligible`

**Note on the question**

- Published: “and the household’s approximately \$30,000 annual income exceeds the applicable Head Start income threshold in the PolicyEngine calculation; no foster-care or qualifying-assistance exception applies.”
- Should read: “which is too old for Head Start. The household’s approximately \$30,000 annual income is under the income limit, so age decides the answer.”
- Why: \$30,000 is 78 percent of the poverty guideline for five people, \$38,680, so the household meets the income test. The child's age decides the answer.

**Note on Claude Opus 4.7's answer**

- Published: “The model incorrectly extended preschool Head Start eligibility to a six-year-old and treated \$30,000 as below the applicable income limit. Child 2 fails the age rule, and the household income exceeds the Head Start threshold used for this household.”
- Should read: “The model incorrectly extended preschool Head Start eligibility to a six-year-old. It was right that \$30,000 is below the income limit, but Child 2 fails the age rule.”
- Why: \$30,000 is 78 percent of the poverty guideline for five people, \$38,680, so the household meets the income test. The child's age decides the answer.

**Note on Claude Sonnet 5's answer**

- Published: “The applicable household income remains approximately \$30,000 and exceeds the program threshold.”
- Should read: “The applicable household income remains approximately \$30,000, which is under the income limit, so only the child's age rules out Head Start.”
- Why: \$30,000 is 78 percent of the poverty guideline for five people, \$38,680, so the household meets the income test. The child's age decides the answer.

**Note on MiniMax M3's answer**

- Published: “, and the income test also fails.”
- Should read: “. The household does meet the income test.”
- Why: \$30,000 is 78 percent of the poverty guideline for five people, \$38,680, so the household meets the income test. The child's age decides the answer.

**Note on Qwen3.8-Max's answer**

- Published: “and ignored that child 2 is age 6.”
- Should read: “and noted that child 2 is age 6 without applying the preschool-age limit.”
- Why: The model's explanation starts with "Child 2 is age 6". It didn't draw the consequence.

- Published: “The approximately \$30,000 household income exceeds the applicable threshold, and the child is outside the preschool-age range.”
- Should read: “The child is outside the preschool-age range, so the correct answer is 0.”
- Why: \$30,000 is 78 percent of the poverty guideline for five people, \$38,680, so the household meets the income test. The child's age decides the answer.

### `child2_medicaid_eligible`

**Note on the question**

- Published: “All three models conflated Florida's non-expansion posture (which closes only the adult pathway) or a stale 100% FPL children's threshold with the child MAGI test, and each returned 0 on income”
- Should read: “One model gave no reason, one cited positive income and missing qualifying indicators, and one invoked non-expansion, asset tests and a stale 100% FPL children's threshold. Each returned 0 on income”
- Why: Only one of the three models mentioned non-expansion or a 100 percent limit. One gave no reason, and one cited positive income and missing qualifying indicators.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “, which is true only for the adult pathway.”
- Should read: “, but non-expansion closes only the expansion pathway for adults.”
- Why: The benchmark also accepts Medicaid for a parent who keeps the Medicaid that covered the recent pregnancy, so non-expansion doesn't bar every adult in a working household.

**Note on GPT-5.4 nano's answer**

- Published: “an explicit "qualifying indicator" (disability, SSI receipt, or stated coverage) before”
- Should read: “an unspecified "qualifying indicator" before”
- Why: The model only wrote that no qualifying indicators were provided. It named none for this child.

### `child3_chip_eligible`

**Note on Claude Opus 4.8's answer**

- Published: “It failed to evaluate Medicaid first: the same age”
- Should read: “It found the infant eligible for Medicaid in a separate answer but didn't apply that here: the same age”
- Why: The model did test the infant for Medicaid, in its answer to the Medicaid question, and answered 1. It didn't carry that over to CHIP.

### `child3_head_start_eligible`

**Note on the question**

- Published: “A child age 0 belongs to the Early Head Start age group, not the preschool-age Head Start group, and the household's \$30,000 income also exceeds the stated \$27,750 threshold.”
- Should read: “A child age 0 belongs to the Early Head Start age group, not the preschool-age Head Start group. The household's \$30,000 income is under the limit, so age decides the answer.”
- Why: \$30,000 is 78 percent of the poverty guideline for five people, \$38,680, so the household meets the income test. The child's age decides the answer.

**Note on GPT-5.4 mini's answer**

- Published: “It also treated age alone as sufficient and never applied the household income ceiling, under which \$30,000 exceeds the stated \$27,750 threshold.”
- Should read: “It also treated age alone as sufficient and named no income test, which this household's \$30,000 would meet.”
- Why: \$30,000 is 78 percent of the poverty guideline for five people, \$38,680, so the household meets the income test. The child's age decides the answer.

### `child3_medicaid_eligible`

**Note on the question**

- Published: “All three models denied eligibility by routing the infant through adult or generic standards: one gave no derivation, one required an SSI/disability-style marker that MAGI categories do not use, and one computed the income test correctly and then overrode it with a nonexistent asset test plus a Medicaid-expansion and enrollment requirement.”
- Should read: “All three models denied eligibility: one gave no reason, one cited positive income and missing qualifying indicators, and one found the income below its own 200% FPL infant limit but then invoked a nonexistent asset test, non-expansion and the lack of confirmed enrollment or expanded eligibility.”
- Why: One model gave no reason, so nothing shows that it used adult standards, and another never said which indicator it missed. The third used a 200 percent limit, while PolicyEngine's calculation has 185 percent.

**Note on GPT-5.4 nano's answer**

- Published: “an explicit qualifying marker — SSI receipt, disability, or stated coverage — and treated”
- Should read: “an unspecified qualifying marker and treated”
- Why: The model only wrote that no qualifying indicators were provided. It named none for this child.

**Note on Qwen3.7-Max's answer**

- Published: “and computed income at roughly 0.79 FPL against a \~200% FPL Florida infant limit, then reversed”
- Should read: “and put income at about 0.79 FPL, below the 200% FPL it gave as the infant limit (the benchmark has 0.72 FPL and 185%), then reversed”
- Why: The 200 percent limit and the 79 percent are the model's own figures. PolicyEngine's calculation has 185 percent and 72 percent.

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “The 2026 married-filing-jointly standard deduction does not reduce this household's taxable income to zero after the deductible half of self-employment tax.”
- Should read: “After the deductible half of self-employment tax, the household's adjusted gross income is \$27,880.57. That is below the 2026 married-filing-jointly standard deduction, so taxable income and pre-credit income tax are zero.”
- Why: PolicyEngine's calculation has adjusted gross income of \$27,880.57 and income tax before credits of \$0. The 2026 joint standard deduction is \$32,200.

- Published: “The resulting pre-credit income tax is fully offset by \$2,792.91 of the \$6,600 Child Tax Credit allocated as nonrefundable, and tax after nonrefundable credits”
- Should read: “PolicyEngine's calculation treats \$2,792.91 of the \$6,600 Child Tax Credit as nonrefundable, but there is no tax for it to offset, and tax after nonrefundable credits”
- Why: PolicyEngine's calculation gives income tax before credits as \$0, so the credit has nothing to offset.

**Note on MiniMax M3's answer**

- Published: “The model used an overstated projected standard deduction, incorrectly concluded taxable income and pre-credit tax were zero, and then subtracted an invented \$284”
- Should read: “The model used a projected standard deduction of about \$31,900 and correctly concluded that taxable income and pre-credit tax were zero, but it then subtracted an invented \$284”
- Why: PolicyEngine's calculation has adjusted gross income of \$27,880.57 and income tax before credits of \$0. The 2026 joint standard deduction is \$32,200, so \$31,900 wasn't too high.

- Published: “The correct computation produces income tax that uses \$2,792.91 of the \$6,600 CTC as a nonrefundable offset, while the remaining \$3,807.09 is refundable; unused”
- Should read: “PolicyEngine's calculation treats \$2,792.91 of the \$6,600 CTC as nonrefundable and the remaining \$3,807.09 as refundable, but there is no income tax to offset; unused”
- Why: PolicyEngine's calculation gives income tax before credits as \$0, so no part of the credit offsets any tax.

### `federal_refundable_credits`

**Note on Claude Fable 5's answer**

- Published: “Correctly derived EITC \$8,231 plus ACTC \$3,807 for a total of \$12,038.”
- Should read: “Reached the correct EITC of \$8,231 and ACTC of \$3,807, for a total of \$12,038.”
- Why: The amounts are right, but the model says \$8,231 is 14 percent more than \$8,046. It is about 2 percent more.

**Note on Claude Opus 5's answer**

- Published: “Placed the household in the EITC phase-out and cut the credit to about \$5,035, but”
- Should read: “Placed the household near the EITC plateau or early phase-out and used a credit of about \$5,035, but”
- Why: The model puts the income near the plateau or early phase-out and calls its \$5,035 a full amount. It never says the phase-out cut the credit to that.

**Note on Claude Sonnet 4.6's answer**

- Published: “giving about \$7,469 instead of the full \$8,231.”
- Should read: “which gave about \$7,651. It then settled on a 'midpoint estimate' of \$7,469 instead of the full \$8,231.”
- Why: The model's own sum with the \$27,174 threshold gives \$7,651. The \$7,469 is a separate estimate that it chose later.

### `free_school_meals_eligible`

**Note on the question**

- Published: “\$8,020.55 in annual SNAP”
- Should read: “\$7,932 in annual SNAP”
- Why: PolicyEngine's calculation has \$661 a month in SNAP for this household, \$7,932 a year.

- Published: “\$2,261.92 in support”
- Should read: “\$2,239.20 in support”
- Why: PolicyEngine's calculation has free school meals worth \$2,239.20 a year for the two school-age children.

**Note on Ergo 1.0's answer**

- Published: “\$8,020.55 in SNAP”
- Should read: “\$7,932 in SNAP”
- Why: PolicyEngine's calculation has \$661 a month in SNAP for this household, \$7,932 a year.

### `reduced_price_school_meals_eligible`

**Note on Claude Haiku 4.5's answer**

- Published: “The model applied only an under-185%-of-poverty test”
- Should read: “In its reduced-price answer, the model applied only an under-185%-of-poverty test”
- Why: In its separate answer on free meals, the model compared the income with 130 percent of the poverty line and answered 1.

### `self_employment_tax`

**Note on the question**

- Published: “Every model named the correct base fraction, the correct 15.3% combined rate, and correctly noted the wage base is not binding — none missed a rule.”
- Should read: “All six wrong answers used the correct base fraction and rates that add up to 15.3%, and two of them also noted that earnings are below the wage base.”
- Why: Only two of the six wrong answers mention the Social Security wage base.

- Published: “The separation is purely in executing the product: each model reported a whole-dollar figure”
- Should read: “Five of them got the product wrong, and the sixth stated a total of about \$4,238 but submitted \$4,233. Each of the six reported a whole-dollar figure”
- Why: One of the six models worked out a total of about \$4,238 and then submitted \$4,233, so its miss isn't in the multiplication.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “rather than the correct \$27,705, i.e. it never carried out the 0.9235 × \$30,000 step precisely.”
- Should read: “rather than the correct \$27,705, but the model showed no intermediate step.”
- Why: The model gave only the rates, the income and the total, so nothing shows which multiplication went wrong.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “transposing a digit in the hundreds place and understating the tax by \$3”
- Should read: “writing 5 instead of 8 in the ones place and understating the tax by \$3”
- Why: The model wrote 4235.87 and the product is 4238.865. The hundreds digit is 2 in both, and the ones digit differs.

- Published: “instead of the \$27,705 it had already identified.”
- Should read: “instead of the correct \$27,705.”
- Why: The model wrote only the expression 0.9235 \* 30000 \* 0.153 and its result. It never stated \$27,705.

**Note on GPT-5.4 mini's answer**

- Published: “Its answer corresponds to 15.3% of \$27,732, an estimate substituted for the multiplication it declined to perform.”
- Should read: “Its answer corresponds to 15.3% of \$27,732, a base the model never stated.”
- Why: The model gave the rates and a total of about \$4,243. It didn't say that it declined to multiply.

**Note on MiniMax M3's answer**

- Published: “12.4% Social Security of \$3,435.42, 2.9% Medicare of \$803.45”
- Should read: “12.4% Social Security of \$3,435, 2.9% Medicare of \$803”
- Why: The model gave the two parts in whole dollars, as \$3,435 and \$803.

- Published: “Its own component figures sum to \$4,238.87, so the submitted value is a transcription error rather than a rule or base mistake.”
- Should read: “Its own component figures add up to \$4,238, so its base and rates were right, but the submitted value doesn't follow from them.”
- Why: The model's \$3,435 and \$803 add up to \$4,238, not \$4,238.87. Its explanation doesn't show why it submitted \$4,233.

### `snap`

**Note on Gemini 3 Flash Preview's answer**

- Published: “Both overstate the benefit against the correct \$661.”
- Should read: “The smaller deduction lowers the benefit by \$3 and the higher maximum raises it by \$37, which gives \$695 instead of the correct \$661.”
- Why: With \$1,750 of net income the family is expected to pay \$525 instead of \$522, so the smaller deduction lowers the benefit.

## Household 110

### `federal_income_tax_before_refundable_credits`

**Note on Claude Opus 5's answer**

- Published: “then added the preferential tax a second time to an already-combined total and submitted an incoherent \$30,150.”
- Should read: “then listed the \$6,133 a second time on top of a combined total of about \$26,150. That would make \$32,283, not the \$30,150 it submitted.”
- Why: \$26,150 plus \$6,133 is \$32,283, so counting the preferential tax twice doesn't give \$30,150.

**Note on Gemini 3 Flash Preview's answer**

- Published: “OBBBA permanently repealed both.”
- Should read: “OBBBA permanently disallows the employee-expense deduction and keeps personal exemptions at zero.”
- Why: The word "both" could be read as covering itemizing itself. OBBBA ended the employee-expense deduction, but filers can still itemize.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “Its \$19,688 is roughly the ordinary-rate tax alone (\$19,615.28 on \$112,572), so it is missing the \$6,132.60 of 15% tax on \$40,884 of qualified dividends and long-term gains.”
- Should read: “Its \$19,688 is close to the reference's ordinary-rate tax alone (\$19,615.28 on \$112,572), without the \$6,132.60 of 15% tax on \$40,884 of qualified dividends and long-term gains. It doesn't show how it taxed those dividends and gains.”
- Why: The model lists the qualified dividends and long-term gains in its income but doesn't show how it taxed them. That its total lacks the 15 percent tax is only a guess.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “ordinary-rate tax alone, so the preferential-rate tax on qualified dividends and long-term gains is missing.”
- Should read: “ordinary-rate tax alone, which suggests that it left out the preferential-rate tax on qualified dividends and long-term gains.”
- Why: The model gives no breakdown of its tax, so a total close to the ordinary-rate tax suggests what is missing but doesn't show it.

**Note on GPT-5.6 Luna's answer**

- Published: “The difference is an arithmetic error in the ordinary-rate tax, equal to about \$570 of taxable income at 24%.”
- Should read: “That gap equals the tax on about \$570 of income at 24%, and the model doesn't show where it comes from.”
- Why: The model gives neither its ordinary-rate tax nor its preferential-rate tax, so nothing shows an arithmetic error in one of them.

**Note on Grok 4.7's answer**

- Published: “OBBBA permanently repealed all of these, leaving the \$16,100 standard deduction plus \$387 under the 2026 10/12/22/24% schedule.”
- Should read: “OBBBA permanently disallows those employee expenses, keeps personal exemptions at zero and keeps the 10/12/22/24% brackets. The reference takes the \$16,100 standard deduction plus \$387.”
- Why: The \$20,695 also holds mortgage interest, state and local taxes and charity, which can still be itemized. OBBBA didn't repeal those.

**Note on Muse Spark 1.3's answer**

- Published: “That overstatement means it omitted the \$387 deduction and used a smaller standard deduction or lower bracket thresholds than the 2026 values (\$12,400, \$50,400, \$105,700).”
- Should read: “It doesn't mention the \$387 deduction, and leaving that out would explain \$92.88 of the gap. It doesn't give its standard deduction or brackets, so the cause of the rest isn't clear.”
- Why: The model doesn't state its standard deduction or its bracket thresholds. Leaving out the \$387 explains only \$92.88 of the \$612.12 gap.

### `payroll_tax`

**Note on the question**

- Published: “The other misses came from four causes: answers that were missing or left as placeholders, a number that contradicts the model's own stated calculation, taking the 401(k) deferral out of FICA wages, and charging Additional Medicare Tax or other amounts on income that is not wages.”
- Should read: “Of the other eight models, two gave no answer, one submitted \$0 although it had estimated about \$7,650, and one submitted \$0 and claimed that PolicyEngine had returned it. Two submitted numbers that don't follow from the rule or calculation they state, one took the 401(k) deferral out of FICA wages, and one charged Additional Medicare Tax although the head's wages are below \$200,000.”
- Why: One of the \$0 answers was credited to PolicyEngine, so it wasn't a placeholder. No model says that it charged payroll tax on income other than wages.

**Note on Claude Haiku 4.5's answer**

- Published: “This model's federal income tax answer selected the reading where the \$1,500 other health premium comes out of pay before tax.”
- Should read: “This model's federal income tax answer was scored right because it matches a reading where the \$1,500 other health premium comes out of pay before tax, although the model's own explanation doesn't deduct that premium.”
- Why: The model's federal explanation says that the health premiums can't offset taxable income. Only its final amount matches the reading with the premium taken out before tax.

**Note on Claude Haiku 5.5's answer**

- Published: “and said it had not computed the figure.”
- Should read: “and described its answer as a rough estimate not computed in detail.”
- Why: The model says "Rough estimate not computed in detail" and then gives about \$7,650. It doesn't say that it had not computed the figure.

**Note on GPT-5.4 mini's answer**

- Published: “That base includes amounts that are not wages, which the model's own rule leaves out.”
- Should read: “That is about \$7,320 more than the head's wages, and the model doesn't say where the difference comes from.”
- Why: The model says that payroll tax applies only to wages and names no other income that it taxed.

**Note on Qwen3.7-Max's answer**

- Published: “and implies a base of about \$122,247 that includes income that is not wages.”
- Should read: “and would take a base of about \$122,247 at 7.65%, although the model's calculation uses only the \$100,000 of wages.”
- Why: The model applies both rates to \$100,000 of wages and names no other income that it taxed.

### `state_income_tax_before_refundable_credits`

**Note on Claude Haiku 4.5's answer**

- Published: “the \$15,000 federal standard deduction, which Ohio does not allow,”
- Should read: “a federal standard deduction of \$15,000 (the 2026 amount is \$16,100), which Ohio does not allow,”
- Why: The 2026 federal standard deduction for a single filer is \$16,100. The \$15,000 is the model's own figure.

**Note on Qwen3.8-Max's answer**

- Published: “It cut Ohio taxable income to about \$96,517 by subtracting a standard deduction and other deductions that Ohio does not allow.”
- Should read: “It put Ohio taxable income at about \$96,517 after subtracting a standard deduction, which Ohio does not have, and exemptions. Its federal income tax answer also put AGI at only \$113,617, against \$169,943 in the reference.”
- Why: The model names only a standard deduction and exemptions, and Ohio does allow a personal exemption. Its federal explanation had already put AGI about \$56,000 below the reference.

## Household 111

### `head_medicaid_eligible`

**Note on the question**

- Published: “The aged/blind/disabled route has an income limit near the SSI/100% FPL level, roughly \$1,000–\$1,300 a month. The head's unearned income is about \$3,637 a month, so it is far over that limit even after the \$20 general disregard.”
- Should read: “The aged/blind/disabled route has an income limit of \$1,491 a month for a couple. The couple has about \$3,637 a month of unearned income, all of it the head's, so it is far over that limit even after the \$20 general disregard.”
- Why: The limit for a couple is \$17,892 a year, or \$1,491 a month. PolicyEngine's calculation counts \$43,400 a year for this couple.

- Published: “All four models treated being aged, blind or disabled plus low assets as enough to qualify and skipped the income test, which leaves medicaid\_category = NONE.”
- Should read: “None of the four models showed that the head's income is under that limit. Two claimed that income disregards or a spend-down are enough, one just said that the income qualifies, and one relied on low assets, disability and the adult expansion. The head fits no category, so medicaid\_category = NONE.”
- Why: One model said that disregards bring the income under the limit, one relied on a spend-down, and one said that the income qualifies without mentioning assets. So they didn't all skip the question of income.

**Note on Claude Haiku 4.5's answer**

- Published: “which leaves about \$3,617 a month of countable income. That is far above Washington's aged/blind/disabled income limit,”
- Should read: “which leaves the couple about \$3,617 a month. That is far above Washington's aged/blind/disabled income limit of \$1,491 a month for a couple,”
- Why: The limit for a couple is \$17,892 a year. PolicyEngine's calculation counts \$43,400 a year for this couple.

**Note on Claude Haiku 5.5's answer**

- Published: “The model said that being aged and disabled makes the head eligible, but it never ran the income test.”
- Should read: “The model said that the head is aged and disabled with "Medicaid-eligible income," but it never compared that income with a limit.”
- Why: The model says that the head has "Medicaid-eligible income", so it did claim that the income qualifies. It names no limit.

**Note on Claude Sonnet 5's answer**

- Published: “and the head's medical and OTC expenses total just \$1,500 a year. That leaves countable income of about \$3,617 a month, far above the categorical aged/blind/disabled limit.”
- Should read: “and PolicyEngine counts just \$2,934.80 a year of medical expenses for the head, Medicare Part B premiums included. That leaves the couple about \$3,617 a month of countable income, far above the categorical aged/blind/disabled limit of \$1,491 for a couple.”
- Why: The medical expenses are \$2,434.80 of Medicare Part B premiums and the \$500 listed. The limit for a couple is \$17,892 a year, and PolicyEngine's calculation counts \$43,400.

### `spouse_medicare_eligible`

**Note on the question**

- Published: “Every model treated the spouse's disability flag as enough for Medicare.”
- Should read: “The 11 wrong models treated the spouse's disability as enough for Medicare.”
- Why: Only 11 of the 62 models answered 1. The other 51 answered 0, which is correct.

- Published: “it requires age 65 or more, or 24+ months of SSDI receipt.”
- Should read: “it requires age 65 or more, 24+ months of SSDI receipt, or ESRD/ALS.”
- Why: PolicyEngine also counts end-stage renal disease, and it drops the 24-month wait for people with ALS.

**Note on Kimi K2.6's answer**

- Published: “Under-65 eligibility requires 24 months of SSDI benefits, which the spouse does not have, so the spouse is ineligible.”
- Should read: “Under-65 eligibility takes 24 months of SSDI benefits, or ESRD/ALS. The spouse has none of these, so the spouse is ineligible.”
- Why: The sentence left out the other ways to get Medicare before 65, end-stage renal disease and ALS.

## Household 112

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “is a non-taxable cash receipt (counted for benefit means-tests, never in gross income or AGI), so”
- Should read: “is non-taxable and never in gross income or AGI (whether SNAP counts it depends on how it was paid), so”
- Why: The prompt doesn't say whether the \$13,000 came as cash. The benchmark also accepts that it was paid straight to the people the head owed, and then SNAP doesn't count it.

- Published: “net investment income is a \$3,000 loss”
- Should read: “net investment income is a \$1,080 loss”
- Why: The \$1,920 of farm rent also counts as investment income. With the \$3,000 capital loss, that makes a loss of \$1,080.

**Note on GLM-5.3's answer**

- Published: “financial assistance is a non-taxable cash transfer excluded”
- Should read: “financial assistance is a non-taxable transfer excluded”
- Why: The prompt doesn't say whether the assistance came as cash, and the benchmark accepts both cases. It isn't taxable in either.

### `federal_refundable_credits`

**Note on the question**

- Published: “Most wrong answers made one of three mistakes: they assumed childless filers get no EITC, they subtracted the ESI premiums from wages so earned income became zero, or they computed the phase-in on the smaller of AGI and earned income (or added nontaxable assistance to AGI).”
- Should read: “Some wrong answers assumed childless filers get no EITC, some subtracted the ESI premiums from wages so earned income became zero, and others computed the phase-in on the smaller of AGI and earned income or added nontaxable assistance to AGI.”
- Why: These mistakes don't clearly cover most of the 23 wrong answers. Many of the others blame the capital loss, use a wrong rate, depart from their own calculation or give no reason.

### `self_employment_tax`

**Note on GPT-5.4 mini's answer**

- Published: “The model counted both farm rent and the \$13,000 of financial assistance as self-employment income and reduced the total by the capital loss to reach a small SE tax of \$270.”
- Should read: “The model says it counted both farm rent and the \$13,000 of financial assistance as self-employment income and reduced the total by the capital loss. With the full \$9,944 loss, that would give about \$703, not the \$270 it submitted.”
- Why: The \$1,920 and the \$13,000 less the \$9,944 loss are \$4,976. Times 0.9235 and 15.3 percent, that is \$703.09.

**Note on MiniMax M3's answer**

- Published: “as net SE earnings,”
- Should read: “as self-employment income,”
- Why: The model calls the \$1,920 self-employment income. Its net earnings are \$1,773, after the 0.9235 factor.

### `snap`

**Note on Grok 4.3's answer**

- Published: “that income and assets exceed the limits.”
- Should read: “that income and assets exceed the limits or that no eligibility was triggered.”
- Why: The model gives two alternatives. The note named only the first.

**Note on Qwen3.7-Max's answer**

- Published: “, then switched to \$3,576 based on an assumed shelter deduction that the facts do not support (no rent is listed).”
- Should read: “. It then said that the household 'may have shelter deduction or other deductions', which the facts do not support (no rent is listed), and submitted \$3,576 without calculating it.”
- Why: The model names a shelter deduction only as one possibility and puts no amount on it. It gives no calculation for the \$3,576.

## Household 114

### `federal_income_tax_before_refundable_credits`

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “It overstated gross income at \$110,094 (AGI is \$106,572.80 with \$19,828.80 of Social Security taxable), itemized where”
- Should read: “Its \$110,094 of gross income counts all \$23,328 of Social Security, although only \$19,828.80 is taxable (AGI is \$106,572.80). It itemized where”
- Why: The model's \$110,094 is the listed income added up, with all of the Social Security. It says it then made adjustments, so the figure doesn't show that its AGI was too high.

**Note on Gemini 3.7 Flash's answer**

- Published: “It took the \$18,150 standard deduction and QBI but left out”
- Should read: “It took the age-adjusted standard deduction and the QBI deduction but left out”
- Why: The model gives no amount for its standard deduction. With \$18,150 the tax would be \$13,093.09, not its \$13,104.09.

- Published: “That left taxable income near \$83,550 instead of \$78,444.77.”
- Should read: “Its answer implies about \$83,600 of taxable income instead of \$78,444.77.”
- Why: At 2026 rates, a tax of \$13,104.09 comes from \$83,600 of taxable income.

**Note on GPT-5.4 nano's answer**

- Published: “ignored \$86,744 of wages, pension, IRA and partnership income.”
- Should read: “ignored \$86,744 of income other than Social Security, including wages, pension, IRA and partnership income.”
- Why: Wages, pension, IRA and partnership income add up to \$86,662. The \$86,744 also counts \$104 of interest and the \$22 capital loss.

**Note on GPT-5.6 Terra's answer**

- Published: “It itemized and also claimed the age-65 additional amount, which only increases the standard deduction and is not available to itemizers.”
- Should read: “It itemized and also claimed an 'age-65 additional deduction' without saying which one. Itemizers can take the senior deduction, but not the age-65 addition to the standard deduction.”
- Why: The model's words can also mean the senior deduction, which the benchmark accepts together with itemizing.

**Note on GPT-6 Luna's answer**

- Published: “Its \$80,675 of taxable income subtracts only itemized deductions (about \$21,025, including a state income tax not in the facts) and QBI.”
- Should read: “It says \$80,675 of taxable income is left after itemized deductions and the QBI deduction.”
- Why: The model never mentions a state income tax. Its \$80,675 also comes out without one if half of its own \$3,445 of self-employment tax is deducted first.

### `payroll_tax`

**Note on the question**

- Published: “arbitrary adjustments, duplication, and invented state payroll taxes produce the wrong answers.”
- Should read: “one model lowered this sum without support, another submitted nearly twice as much without explaining why, and a third added a Virginia payroll tax.”
- Why: Twice the sum is \$3,473.10. One model submitted \$3,470.30, which is not an exact duplicate, and gives no reason for the excess.

### `self_employment_tax`

**Note on the question**

- Published: “None of them reached exactly \$3,442.24, and their other answers fit the no-SE-tax reading, so they were scored against \$0.”
- Should read: “None of them reached exactly \$3,442.24, and none of their federal or Virginia income tax answers matches an accepted amount. They were scored against \$0, the primary reading.”
- Why: The seven models' federal and Virginia income tax answers match no accepted amount, with or without self-employment tax. So they don't fit the no-SE-tax reading.

- Published: “One more model answered \$0, but its other answers fit the general-partner reading, so its SE answer contradicts the rest of its own outputs.”
- Should read: “One more model answered \$0 but was scored against \$3,442.24, under the general-partner reading, which its \$3,670 Virginia answer matches.”
- Why: The model's Virginia answer matches that reading, but its \$11,522 federal answer matches no accepted amount. Its income tax working takes no deduction for self-employment tax.

**Note on Claude Haiku 4.5's answer**

- Published: “It counted the \$24,362 as net SE earnings.”
- Should read: “It treated the \$24,362 as self-employment income.”
- Why: The model's net self-employment figure is \$22,490.87, which it gets by applying 92.35 percent to the \$24,362.

- Published: “Under the reading its other answers fit, this is”
- Should read: “In the scored reading, this is”
- Why: Its \$10,268 federal and \$0 Virginia income tax answers match no accepted amount, so they fit neither reading.

**Note on Claude Sonnet 5.5's answer**

- Published: “Its other outputs, though, fit the general-partner reading, in which the \$24,362 is SE income.”
- Should read: “It was scored under the general-partner reading, in which the \$24,362 is SE income, and its \$3,670 Virginia answer matches that reading.”
- Why: Its \$11,522 federal answer matches no accepted amount, and its federal working takes no deduction for self-employment tax.

- Published: “so the \$0 contradicts the treatment its other answers imply.”
- Should read: “so the \$0 was scored as wrong. The model's federal and Virginia working leaves out SE tax too.”
- Why: The model starts from about \$106,573 of federal AGI and \$86,744 of Virginia AGI. Neither has half of the self-employment tax taken off, so its working agrees with its \$0.

**Note on GLM-5.2's answer**

- Published: “under the reading its other answers fit, the income”
- Should read: “in the scored reading the income”
- Why: Its \$13,385.25 federal and \$14,036.62 Virginia income tax answers match no accepted amount, so they fit neither reading.

**Note on GPT-5.4 mini's answer**

- Published: “under the reading its other answers fit, the income”
- Should read: “in the scored reading the income”
- Why: It answered \$0 for both federal and Virginia income tax. Neither matches an accepted amount, so they don't fit either reading.

**Note on GPT-6 Luna's answer**

- Published: “under the reading its other answers fit, the income”
- Should read: “in the scored reading the income”
- Why: Its \$12,461 federal and \$3,397 Virginia income tax answers match no accepted amount, so they fit neither reading.

- Published: “It also rounded to \$3,445 instead of the exact general-partner figure of \$3,442.24.”
- Should read: “Its \$3,445 is also above the exact general-partner figure of \$3,442.24.”
- Why: \$3,442.24 rounds to \$3,442, not \$3,445. The model only says "about \$3,445".

**Note on Grok 4.3's answer**

- Published: “under the reading its other answers fit, the income”
- Should read: “in the scored reading the income”
- Why: Its \$10,234 federal and \$0 Virginia income tax answers match no accepted amount, so they fit neither reading.

**Note on Qwen3.7-Max's answer**

- Published: “under the reading its other answers fit, the income”
- Should read: “in the scored reading the income”
- Why: Its \$15,654 federal and \$2,453.71 Virginia income tax answers match no accepted amount, so they fit neither reading.

**Note on Qwen3.8-Max's answer**

- Published: “under the reading its other answers fit, the income”
- Should read: “in the scored reading the income”
- Why: Its \$5,290.25 federal and \$2,528.84 Virginia income tax answers match no accepted amount, so they fit neither reading.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Others used old standard deduction amounts (\$8,500, \$8,000, \$4,800),”
- Should read: “Others used standard deduction amounts below \$8,750 (such as \$8,500, \$8,000 and \$4,800),”
- Why: The model that used \$4,800 wrote it as a rough figure ("\~4,800"). It isn't an earlier Virginia amount.

**Note on Claude Sonnet 5.6's answer**

- Published: “That makes federal itemized deductions \$18,985.18, above”
- Should read: “That makes federal itemized deductions \$18,985.18 before any state income or sales tax, above”
- Why: The model's own federal itemized deductions came to about \$22,524, including Virginia income tax. The \$18,985.18 leaves that tax out.

- Published: “with federal itemizing, gives \$3,692.36”
- Should read: “with federal itemizing and no sales tax deducted, gives \$3,692.36”
- Why: With sales tax deducted, itemizing with the medical supplies gives \$3,651.59, which the benchmark also accepts.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “It used an obsolete \$4,800 Virginia standard deduction (the 2026 amount is \$8,750),”
- Should read: “It used a Virginia standard deduction of about \$4,800 (the 2026 amount is \$8,750),”
- Why: The model wrote "\~4,800" as a rough figure. It isn't an earlier Virginia amount.

**Note on Ergo 1.0's answer**

- Published: “That puts federal itemized deductions at \$18,985.18, above”
- Should read: “That puts federal itemized deductions at \$18,985.18 before any state income or sales tax, above”
- Why: The model's own federal itemized deductions came to about \$22,524, including Virginia income tax. The \$18,985.18 leaves that tax out.

- Published: “with itemizing, gives \$3,692.36”
- Should read: “with itemizing and no sales tax deducted, gives \$3,692.36”
- Why: With sales tax deducted, itemizing with the medical supplies gives \$3,651.59, which the benchmark also accepts.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “The shortfall matches dropping one exemption.”
- Should read: “The shortfall of about \$910 is close to the \$930 personal exemption.”
- Why: Leaving out the \$930 exemption gives about \$4,181 of tax, and leaving out the \$800 exemption gives about \$4,174. Neither is \$4,180.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “which matches taxing from federal AGI (\$106,573) without Virginia's subtraction of the \$19,828.80 of taxable Social Security. Virginia AGI is \$86,744 and taxable income is \$76,264.”
- Should read: “which is more than the household's \$86,744 of Virginia AGI before any deductions. In the scored reading, taxable income is \$76,264.”
- Why: Skipping the Social Security subtraction but keeping the \$8,750 standard deduction and \$1,730 of exemptions gives \$5,267.84, not \$5,617. The model shows no working.

**Note on Gemini 3.6 Flash's answer**

- Published: “(federal Schedule A without the 2026 0.5%-of-AGI charitable floor)”
- Should read: “(\$4,064 of real estate tax, \$2,007.04 of medical costs and all \$11,447 of charity, without the 2026 0.5%-of-AGI charitable floor)”
- Why: The model's own federal itemized deductions were \$22,018.04, including state income tax. The \$17,518.04 is only its Virginia total.

**Note on Gemini Neon's answer**

- Published: “Federal itemized deductions of \$18,985.18 then exceed”
- Should read: “Before any state income or sales tax, federal itemized deductions of \$18,985.18 then exceed”
- Why: The model's own federal itemized deductions came to about \$22,524, including Virginia income tax. The \$18,985.18 leaves that tax out.

- Published: “with itemizing, gives \$3,692.36”
- Should read: “with itemizing and no sales tax deducted, gives \$3,692.36”
- Why: With sales tax deducted, itemizing with the medical supplies gives \$3,651.59, which the benchmark also accepts.

**Note on Gemini Helium's answer**

- Published: “It asserted that the filer itemizes federally, though its own \$16,985.18 Schedule A total is below the \$18,150 federal standard deduction (\$16,100 + \$2,050 aged).”
- Should read: “It itemized \$16,985.18 in Virginia, which is its \$20,639.34 of federal itemized deductions without the \$3,654.16 of Virginia income tax.”
- Why: The model's own federal itemized deductions were \$20,639.34, which is above the \$18,150 standard deduction. The \$16,985.18 is only its Virginia total.

**Note on GPT-6 Luna's answer**

- Published: “\$3,397 implies about \$23,190 of deductions and exemptions, so an itemized total near \$21,460, more than”
- Should read: “on the scored reading's \$86,744 of Virginia AGI, \$3,397 implies about \$23,190 of deductions and exemptions, so an itemized total near \$21,460, or about \$19,735 if the model first deducted half of its SE tax. Either is more than”
- Why: The model answered \$3,445 of self-employment tax. Deducting half of it lowers Virginia AGI to \$85,021.50 and the implied itemized total to about \$19,735.

**Note on GPT-6 Sol's answer**

- Published: “which implies about \$27,800 of itemized deductions, far above the \$16,985.18 the listed items support on the scored reading. There, \$16,985.18 is below the \$18,150”
- Should read: “which fits its own federal AGI of \$96,572.80 and about \$17,785 of itemized deductions. That AGI is \$10,000 below the scored reading's \$106,572.80. In the scored reading the listed items come to \$16,985.18, below the \$18,150”
- Why: The \$27,800 assumed the scored reading's income. The model's own federal AGI was \$96,572.80, and taking off \$19,828.80 of Social Security, \$1,730 of exemptions and \$17,785 of itemized deductions leaves its \$57,229.

**Note on Grok 4.7's answer**

- Published: “used the prior-year \$8,500 Virginia standard deduction”
- Should read: “used an \$8,500 Virginia standard deduction”
- Why: The model gives no year for its \$8,500. Virginia's amount was already \$8,750 in 2025, so \$8,500 isn't the prior-year amount.

## Household 115

### `snap`

**Note on the question**

- Published: “That income exceeds PolicyEngine’s applicable one-person SNAP eligibility limit, so the calculation stops at ineligibility and returns \$0; deductions and minimum-allotment rules do not create a benefit for an ineligible household.”
- Should read: “The gross-income test is waived because the head is elderly and disabled, but the \$1,745 a month left after the standard deduction exceeds the one-person net-income limit. The household is therefore ineligible and SNAP is \$0; minimum-allotment rules do not create a benefit for an ineligible household.”
- Why: SNAP waives the gross-income test for a household with an elderly or disabled member. PolicyEngine's calculation has net income of \$1,745 a month, above the one-person limit of \$1,304 through September and \$1,330 after that.

**Note on Claude Opus 4.7's answer**

- Published: “The model excluded the \$4,734 of tax-exempt interest and waived the gross-income eligibility test based on age and disability.”
- Should read: “The model was right to waive the gross-income eligibility test based on age and disability, but it excluded the \$4,734 of tax-exempt interest.”
- Why: SNAP waives the gross-income test for a household with an elderly or disabled member. The note counted the waiver as a mistake.

- Published: “PolicyEngine applies the applicable income limit to approximately \$23,442 of household income, producing ineligibility before any medical deduction or minimum-allotment calculation.”
- Should read: “With the interest counted, net income is \$1,745 a month, over the one-person net-income limit, so the household is ineligible and gets no minimum allotment.”
- Why: The household passes the gross-income test and fails the net-income test. PolicyEngine's calculation has net income of \$1,745 a month, above the one-person limit of \$1,304 through September and \$1,330 after that.

**Note on Claude Opus 4.8's answer**

- Published: “ to total income of approximately \$23,442. That total exceeds the one-person limit, so no allotment is calculated.”
- Should read: “. Total income of approximately \$23,442 a year leaves net income of \$1,745 a month, which exceeds the one-person net-income limit, so no benefit is payable.”
- Why: The household passes the gross-income test and fails the net-income test. PolicyEngine's calculation has net income of \$1,745 a month, above the one-person limit of \$1,304 through September and \$1,330 after that.

**Note on Claude Opus 5's answer**

- Published: “The model waived the gross-income test, excluded tax-exempt interest, and converted”
- Should read: “The model was right to waive the gross-income test, but it excluded tax-exempt interest and converted”
- Why: SNAP waives the gross-income test for a household with an elderly or disabled member. The note counted the waiver as a mistake.

- Published: “Total income of approximately \$23,442 exceeds the applicable eligibility limit,”
- Should read: “Net income of \$1,745 a month exceeds the one-person net-income limit,”
- Why: The household passes the gross-income test and fails the net-income test. PolicyEngine's calculation has net income of \$1,745 a month, above the one-person limit of \$1,304 through September and \$1,330 after that.

**Note on Claude Sonnet 5's answer**

- Published: “approximately \$23,442 of income exceeds the applicable SNAP eligibility threshold;”
- Should read: “net income of \$1,745 a month exceeds the one-person SNAP net-income limit;”
- Why: The household passes the gross-income test and fails the net-income test. PolicyEngine's calculation has net income of \$1,745 a month, above the one-person limit of \$1,304 through September and \$1,330 after that.

**Note on Qwen3.8-Max's answer**

- Published: “which exceeds the applicable one-person SNAP eligibility limit.”
- Should read: “which leaves \$1,745 a month after the standard deduction, above the one-person SNAP net-income limit.”
- Why: The household passes the gross-income test and fails the net-income test. PolicyEngine's calculation has net income of \$1,745 a month, above the one-person limit of \$1,304 through September and \$1,330 after that.

## Household 116

### `spouse_medicaid_eligible`

**Note on the question**

- Published: “All three models treated disability status as enough to qualify and never applied the income test that comes with the disabled pathway.”
- Should read: “Of the three models that answered yes, one said the income exceeds typical limits but assumed an exception, one left the veterans benefits out of income, and one relied on the disability alone.”
- Why: One model gave a limit of about \$15,060 and said \$52,800 exceeds typical thresholds. Another called the income low because it left out veterans benefits.

**Note on Claude Haiku 4.5's answer**

- Published: “and has unnamed 'special provisions'.”
- Should read: “and 'some states have special provisions' for disabled people.”
- Why: The model said that some states have special provisions, not that Florida has them.

### `spouse_medicare_eligible`

**Note on Claude Sonnet 4.6's answer**

- Published: “correctly stated that under-65 Medicare requires 24 months of SSDI entitlement”
- Should read: “correctly stated that 24 months of SSDI entitlement makes people under 65 eligible for Medicare”
- Why: The 24 months are one route to Medicare before 65. The reference explanation also names Social Security disability benefits with ALS, and qualifying end-stage renal disease.

- Published: “the household lists \$0 of Social Security disability benefits”
- Should read: “the household lists no Social Security disability benefits”
- Why: The prompt doesn't list these benefits at all. They count as zero because it says to treat unlisted amounts as 0.

**Note on GPT-6 Astra's answer**

- Published: “That route requires 24 months of entitlement to Social Security disability benefits, or ALS or ESRD, and”
- Should read: “Under age 65, Medicare requires 24 months of entitlement to Social Security disability benefits, those benefits with ALS, or qualifying ESRD, and”
- Why: In the reference explanation, ALS counts only together with Social Security disability benefits.

**Note on GPT-6.1 Sol's answer**

- Published: “requires 24 months of Social Security disability benefit entitlement, or ALS or ESRD, and”
- Should read: “requires 24 months of entitlement to Social Security disability benefits, those benefits with ALS, or qualifying ESRD, and”
- Why: In the reference explanation, ALS counts only together with Social Security disability benefits.

- Published: “With \$0 in Social Security disability benefits, the”
- Should read: “With no Social Security disability benefits and no ESRD, the”
- Why: The reference explanation names end-stage renal disease as a route of its own, so having no disability benefits doesn't rule it out.

## Household 117

### `child3_early_head_start_eligible`

**Note on Claude Haiku 4.5's answer**

- Published: “explicitly recognized that household income exceeded”
- Should read: “said that household income may exceed”
- Why: The model wrote only that income "may exceed" typical Early Head Start limits.

### `child3_head_start_eligible`

**Note on the question**

- Published: “Age alone does not establish Head Start eligibility; the child must also qualify”
- Should read: “At age 2, Child 3 is too young for Head Start, which starts at 3. A child must also qualify”
- Why: In PolicyEngine's calculation Child 3, who is 2, fails Head Start's age test. The program starts at age 3, and younger children come under Early Head Start.

**Note on GPT-5.4 mini's answer**

- Published: “sufficient for Head Start eligibility and omitted”
- Should read: “sufficient for Head Start, which starts at age 3, and omitted”
- Why: In PolicyEngine's calculation Child 3, who is 2, fails Head Start's age test. The program starts at age 3, and younger children come under Early Head Start.

### `federal_income_tax_before_refundable_credits`

**Note on Claude Opus 5's answer**

- Published: “Imputed about \$32,000 of mortgage interest and inflated SALT to about \$80,000 of deductions.”
- Should read: “Imputed about \$32,000 of mortgage interest and put SALT at about \$40,000, then used about \$80,000 of itemized deductions.”
- Why: The model put state and local taxes at about \$40,000. The \$80,000 is its total of itemized deductions.

**Note on Inkling's answer**

- Published: “which lowered the medical and charity floors, and then itemized \$37,873.”
- Should read: “which lowered the medical floor, deducted the full \$25,900 of charity without the 0.5% floor, and then itemized \$37,873.”
- Why: The model deducted all \$25,900 of the gifts, so it applied no floor to them, lowered or not.

### `federal_refundable_credits`

**Note on the question**

- Published: “The wrong answers skipped the tax-liability limit and treated the per-child refundable cap (\$1,700 or \$1,800), or a made-up fraction of it, as money the family receives automatically.”
- Should read: “None of the four wrong answers applied the tax-liability limit correctly. Three gave the family the full refundable cap for each child (\$1,700 or \$1,800), and one invented a \$3,750 amount.”
- Why: One model reached \$3,750 from \$2,000 per child and a ratio it made up, not from a fraction of the cap. Another did mention tax liability but drew the opposite conclusion from it.

**Note on Claude Haiku 4.5's answer**

- Published: “counted the FLSA overtime premium twice on top of gross wages”
- Should read: “added the \$35,525 FLSA overtime premium to gross wages that already include it”
- Why: The model added the premium once to gross wages of \$248,675, which already include overtime. That counts it twice in total, not twice on top of wages.

### `free_school_meals_eligible`

**Note on the question**

- Published: “All 62 models ruled out free meals on the federal NSLP income test. That test does put this household in the paid tier:”
- Should read: “All 62 models ruled out free meals and gave the household's high income as a reason. The federal NSLP income test does put this household in the paid tier:”
- Why: One model compared income with 185 percent of poverty, which is the limit for reduced-price meals and not the one for free meals.

**Note on GPT-6.1 Sol's answer**

- Published: “Explicitly limited the analysis to income-based eligibility.”
- Should read: “Checked only the 130% poverty limit and categorical eligibility.”
- Why: The model also says that no categorical eligibility is listed, so it looked at more than income.

**Note on Muse Wonder's answer**

- Published: “regardless of income, which PolicyEngine values at \$741.60.”
- Should read: “regardless of income. PolicyEngine values those breakfasts at \$741.60 a year for the two children together.”
- Why: \$2.06 a day over 180 days is \$370.80 for each child. The \$741.60 is for both children together.

### `payroll_tax`

**Note on GPT-5.4 nano's answer**

- Published: “That means its total doesn't reflect the \$184,500 Social Security wage cap, although it said it applied the cap, and that it also taxed a base larger than the reported wages or used a higher rate.”
- Should read: “The rule it states, 6.2% up to the wage cap plus 1.45% on all wages, gives \$15,044.79 on those wages, and it doesn't show how it reached a higher figure.”
- Why: The model gives the right rates and says that it applied the cap. Nothing in its explanation shows a larger base or a higher rate.

**Note on Grok 4.3's answer**

- Published: “The model applied a flat 7.65% to 'high spouse wages' with no Social Security wage cap and then rounded up to a guessed \$25,000.”
- Should read: “The model cited a flat 7.65% rate on 'high spouse wages' and didn't mention the Social Security wage cap. That rate gives \$19,023.64 on \$248,675, and the model doesn't explain the \$25,000 it submitted.”
- Why: 7.65 percent of \$248,675 is \$19,023.64. The \$25,000 is almost \$6,000 more, which rounding doesn't explain.

### `state_income_tax_before_refundable_credits`

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “\$8,768 is exactly 3.9% of \$224,834, so it applied a flat 3.9% to income”
- Should read: “\$8,768 is within a dollar of 3.9% of \$224,834, which suggests that it applied a flat 3.9% to income”
- Why: 3.9 percent of \$224,834 is \$8,768.53, so the match isn't exact. The model gives no rate and no calculation.

**Note on Gemini 3.5 Flash's answer**

- Published: “\$8,623 plus \$145 is exactly 3.9% of \$224,834, so it applied a flat 3.9% to income”
- Should read: “\$8,623 plus \$145 is within a dollar of 3.9% of \$224,834, which suggests that it applied a flat 3.9% to income”
- Why: \$8,623 plus \$145 is \$8,768, and 3.9 percent of \$224,834 is \$8,768.53, so the match isn't exact. The model names no rate.

**Note on GPT-6 Astra's answer**

- Published: “but taxed the rest at 3.9% (\$8,578.26) instead of 3.7% (\$8,143.17).”
- Should read: “but taxed the rest at 3.9% instead of 3.7%, which gives \$8,578.26 before credits instead of \$8,143.17.”
- Why: Both amounts are the whole tax before credits. They include the \$94 on the first \$4,700.

**Note on Qwen3.8-Max's answer**

- Published: “Started from an unsupported \$213,150 and subtracted an invented \$28,867 standard deduction.”
- Should read: “Started from \$213,150, which leaves the \$35,525 overtime premium out of the \$248,675 of wages although Arkansas taxes overtime, and subtracted an invented \$28,867 standard deduction.”
- Why: \$248,675 less \$35,525 is \$213,150. The model's federal explanation says that it left the overtime premium out of wages.

## Household 118

### `payroll_tax`

**Note on GPT-5.4 nano's answer**

- Published: “It improperly placed retirement benefits or another nonexistent amount in the payroll-tax base instead of applying the tax rates to a zero earned-income base.”
- Should read: “It said the provided incomes yield that amount, but showed no calculation. With no wages or other earned income listed, the payroll-tax base is zero.”
- Why: The model wrote that Social Security benefits bear no payroll tax and gave no calculation for \$172.90. On \$2,800, the payroll tax rates of 6.2 and 7.65 percent would give \$173.60 and \$214.20.

### `snap`

**Note on Claude Haiku 4.5's answer**

- Published: “It concluded that the household exceeds the income limit even though”
- Should read: “It said the household would exceed the income limit or get only a minimal benefit, then concluded that it does not qualify, even though”
- Why: The model gave two possibilities, an income above the limit or a very small benefit, before it concluded that the household does not qualify.

**Note on Claude Opus 4.7's answer**

- Published: “the SUA. Those two omissions cancel each other here, and it still reached \$0 net income.”
- Should read: “the SUA but still reached \$0 net income, because its shelter deduction was larger than the income it counted.”
- Why: The two omissions don't cancel. Before net income is set to \$0, leaving out SSI and New York's supplement lowers it by about \$1,302 a month, and leaving out the utility allowance raises it by \$877.

**Note on Claude Sonnet 4.6's answer**

- Published: “maximum of \$292, which gave \$3,504 instead of the FY2026 \$298 maximum.”
- Should read: “maximum of \$292 a month instead of FY2026's \$298, which gave \$3,504 a year.”
- Why: The note compared a yearly amount, \$3,504, with a monthly one, \$298.

**Note on Gemini 3.8 Flash's answer**

- Published: “used outdated \$200 standard-deduction and \$292 maximum figures.”
- Should read: “used a \$200 standard deduction instead of \$209 and an outdated \$292 maximum instead of \$298.”
- Why: The model took off \$2,400 a year, or \$200 a month, and never called it an earlier year's figure. The reference explanation uses \$209.

**Note on GPT-6.3 Astra's answer**

- Published: “It assumed there were no reported housing costs. It ignored the listed mortgage interest and property tax and New York's \$877 heating SUA, so it”
- Should read: “It said that no mortgage payment or utility costs were separately reported. It left out the listed mortgage interest and New York's \$877 heating SUA, so it”
- Why: The model named only a mortgage payment and utility costs as not reported. It said nothing about the property tax, which alone is too small to give a shelter deduction.

**Note on Grok Build 0.1's answer**

- Published: “It also used outdated 2024 figures: a \$193 standard deduction and a \$291 maximum.”
- Should read: “It also used outdated figures, which it called 2024 values: a \$193 standard deduction and a \$291 maximum.”
- Why: The year 2024 is the model's own label for both amounts. The note repeated it as a fact, and the reference explanation doesn't show that \$193 was a 2024 amount.

**Note on Kimi K3's answer**

- Published: “It said no housing-cost input was supplied”
- Should read: “It said no separate SNAP housing-cost input was supplied”
- Why: The model said that no separate SNAP housing-cost input was supplied. It used the listed real estate taxes in its answer on state refundable credits.

**Note on MiniMax M3's answer**

- Published: “It contradicted itself, calling the income too low to qualify, and returned \$0.”
- Should read: “It wrongly called the income too low to qualify and returned \$0.”
- Why: The model said that the income is too low to qualify and that the benefit is zero. Both statements are wrong, but they don't contradict each other.

**Note on Qwen3.8-Max's answer**

- Published: “It wrongly assumed that SNAP requires a qualifying child.”
- Should read: “It wrongly said that no one in the household is eligible for SNAP.”
- Why: The model wrote that there was no eligible qualifying child or household member. It didn't say that SNAP requires a child.

### `ssi`

**Note on the question**

- Published: “treated \$233 a month of Social Security as above the SSI income limit, even though it is far below the \$994 rate.”
- Should read: “treated the head's Social Security as above the SSI income limit, even though it is only \$233 a month, far below the \$994 rate.”
- Why: Only one of these five answers set \$233 a month against a monthly rate. The others gave the yearly \$2,800 or no amount.

**Note on Claude Fable 5's answer**

- Published: “It then switched to an invented \$725.33 rate and garbled the steps, ending at \$6,144, which no valid SSI calculation supports.”
- Should read: “It called a \$725.33 rate wrong, yet it submitted \$6,144, which is 12 × (\$725.33 − \$213.33).”
- Why: The model rejected the \$725.33 rate in its own words and went back to \$994. Only the submitted amount matches the rejected rate.

**Note on Claude Sonnet 5's answer**

- Published: “to \$6,212 with no stated basis.”
- Should read: “to \$6,212, citing the NY supplement and rounding, though neither explains a cut of \$3,160.”
- Why: The model did name a basis, the New York supplement and rounding. A supplement adds to the payment, and rounding can't take off \$3,160.

**Note on GPT-5.4 nano's answer**

- Published: “It said no age or disability facts were given, but the prompt lists the person as 74, blind and disabled.”
- Should read: “It said no facts on SSI eligibility were given beyond the household facts, but those already list the person as 74, blind and disabled.”
- Why: The model said that nothing was provided beyond the household facts. It named the head's age and disability in its answers on Medicare and Medicaid.

**Note on Grok 4.3's answer**

- Published: “said there were no calculation inputs, without”
- Should read: “said there were no calculation inputs beyond the listed facts, without”
- Why: The model said that no explicit calculation inputs were provided beyond the listed facts. The note left out the last part.

### `state_refundable_credits`

**Note on the question**

- Published: “usually because they wrongly assumed New York's refundable credits need earnings, children or tax liability.”
- Should read: “usually pointing to a lack of earnings, children or tax liability and overlooking or wrongly rejecting the real property tax credit.”
- Why: Some \$0 answers also checked tuition costs or the property tax credit, and some gave no reason. They don't show that the models thought every refundable credit needs earnings, children or tax liability.

- Published: “no cap at all,”
- Should read: “a made-up \$1,000 cap,”
- Why: The \$768 answer did check a maximum. It said that \$768 is below a \$1,000 maximum for older homeowners.

**Note on Claude Sonnet 4.6's answer**

- Published: “Computed an excess-tax amount of \$733, then wrongly capped it at the \$75 maximum for filers under 65 without dependents. The head is 74.”
- Should read: “Computed a credit of \$733, half of \$1,466 of excess property tax, then wrongly capped it at \$75 because the filer has no dependents. The \$75 maximum is for filers under 65, and the head is 74.”
- Why: The excess property tax in the model's calculation is \$1,466, and \$733 is half of it. The model gave the lack of dependents as the reason for the \$75 cap, not the filer's age.

**Note on GLM-5.2's answer**

- Published: “and applied it uncapped, citing a \$1,000 senior maximum that does not exist.”
- Should read: “and applied it in full because it is below a \$1,000 senior maximum, which does not exist.”
- Why: The model did apply a maximum. It said that \$768 is below a \$1,000 maximum for older homeowners, so the full amount counts.

**Note on GPT-6.1 Terra's answer**

- Published: “Wrongly required earned income for a refundable state credit.”
- Should read: “Wrongly said that the facts give no basis for a refundable state credit.”
- Why: The model wrote that no earned income or other qualifying basis was specified. It didn't say that a refundable credit requires earned income.

**Note on Grok Build 0.1's answer**

- Published: “Treated the EITC as NY's main refundable credit and stopped there.”
- Should read: “Treated the EITC as NY's main refundable credit and also ruled out credits that need children.”
- Why: The model didn't stop at the EITC. It also ruled out the Empire State Child Credit because there are no qualifying children.

**Note on Kimi K2.6's answer**

- Published: “Listed the EITC, Empire State Child Credit, college tuition credit and child-care credit, but never the real property tax credit.”
- Should read: “Listed the EITC, Empire State Child Credit and college tuition credit and noted that no childcare expenses were given, but never mentioned the real property tax credit.”
- Why: The model named three credits. It mentioned the lack of childcare expenses but no child-care credit.

## Household 119

### `child1_medicaid_eligible`

**Note on the question**

- Published: “The models that answered Yes used the FAMIS/CHIP ceiling as if it were the Medicaid limit.”
- Should read: “Two of the three models that answered Yes used the FAMIS/CHIP ceiling as if it were the Medicaid limit. The third said MAGI was within the Medicaid limit but named no figure.”
- Why: Two of the three explanations use a limit of about 205% of the poverty level. The third names no limit at all.

**Note on GPT-5.6 Terra's answer**

- Published: “Its Yes answer only works if the FAMIS/CHIP ceiling of about 200–205% is treated as the Medicaid limit.”
- Should read: “The model's CHIP answer also put the child in the Medicaid range, again without a figure.”
- Why: The model named no ceiling. Its CHIP answer says the child falls in the lower Medicaid range and not in the CHIP range, so it didn't treat the two as one.

### `child2_medicaid_eligible`

**Note on the question**

- Published: “The models that answered applied the FAMIS/CHIP limit to Medicaid, and three models submitted no usable answer.”
- Should read: “Two of the three models that answered Yes applied the FAMIS/CHIP limit to Medicaid. The third said MAGI was within the Medicaid limit but named no figure. Three more models submitted no usable answer.”
- Why: Most models answered No, which is correct. Of the three that answered Yes, two used a limit of 200% or 205% of the poverty level and one named no limit.

**Note on GPT-5.6 Terra's answer**

- Published: “That only holds if the FAMIS/CHIP limit of about 200-205% FPL is used as the Medicaid limit.”
- Should read: “Its CHIP answer also put the child in the Medicaid range, again without a figure.”
- Why: The model named no limit. Its CHIP answer says the child falls in the lower Medicaid range and not in the CHIP range, so it didn't treat the two as one.

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “The wrong answers fall into four groups: models that assumed the TCJA expired (\$1,000 CTC per child plus personal exemptions), models that capped or reversed the nonrefundable CTC portion, models that used the wrong filing status, and models that never applied the credits at all.”
- Should read: “The wrong answers include models that assumed the TCJA expired (\$1,000 CTC per child plus personal exemptions), models that capped or reversed the nonrefundable CTC portion, models that used the wrong filing status, one that gave the older child no CTC, and models that mentioned no credits.”
- Why: One model filed as head of household and used its credits in full, but gave the 14-year-old only the \$500 other-dependent credit. That fits none of the four groups.

**Note on Claude Fable 5's answer**

- Published: “Correctly reached about \$3,064 of tax and a remaining liability of \$2,752 after CDCC.”
- Should read: “Reached about \$3,064 of tax and, after a \$312 CDCC, a remaining liability of \$2,752. The correct amounts are \$3,056 of tax, a \$546 CDCC and \$2,510 left.”
- Why: The \$2,752 rests on a \$312 credit for childcare, but the correct credit is \$546. \$3,056 minus \$546 is \$2,510.

- Published: “It then wrongly limited the nonrefundable CTC to about \$800 because the refundable ACTC could cover \$3,600, which reverses the ordering.”
- Should read: “The model then limited the nonrefundable CTC to about \$800 because the refundable ACTC could cover \$3,600, which reverses the ordering. That split would leave \$1,952, but it submitted \$1,210.”
- Why: \$2,752 minus \$800 is \$1,952, so the \$800 limit doesn't explain the \$1,210 that the model submitted.

**Note on Claude Opus 4.7's answer**

- Published: “Applied the CDCC's under-13 age limit to the CTC and gave the 14-year-old only the \$500 other-dependent credit.”
- Should read: “Gave the 14-year-old only the \$500 other-dependent credit, although its answer on refundable credits counts both children for the CTC.”
- Why: The model gave no reason for leaving the 14-year-old out of the child tax credit. Its answer on refundable credits counts two qualifying children under 17.

**Note on DeepSeek V4 Pro's answer**

- Published: “which fully absorbs the \$2,896 left after CDCC.”
- Should read: “which fully absorbs the \$2,510 left after the correct \$546 CDCC.”
- Why: PolicyEngine's calculation has tax of \$3,056.23 before credits and a childcare credit of \$546. That leaves \$2,510.23, not \$2,896.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “It then reported a bracket-derived \$1,395 without subtracting any nonrefundable credits.”
- Should read: “It then said the head-of-household brackets give \$1,395 on taxable income of \$29,813, although even 10% of that income is \$2,981. It mentioned no nonrefundable credits.”
- Why: The brackets start at 10%, and 10% of \$29,813 is \$2,981. So the \$1,395 can't come from the brackets, as the note suggested.

**Note on Gemini 3.5 Flash's answer**

- Published: “Understated AGI as \$46,180 and applied personal exemptions”
- Should read: “Took the \$6,389 employer insurance premium out of pay before tax, a reading the benchmark also accepts, which gives an AGI of \$46,180. It then applied personal exemptions”
- Why: The prompt doesn't say whether the \$6,389 premium came out of pay before tax, and the benchmark accepts both readings. If it did, AGI is \$46,180, so the model didn't understate it.

- Published: “which fully offsets the \$3,056 tax along with”
- Should read: “which fully offsets the reference's \$3,056 tax along with”
- Why: The \$3,056 comes from the reference's AGI of \$52,568.54, not from the model's \$46,180.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “Reported a bracket-only tax figure (\$2,618) with no nonrefundable credits subtracted.”
- Should read: “Reported \$2,618 based on wages and interest minus deductions, with no bracket calculation shown and no nonrefundable credits mentioned.”
- Why: The model's explanation names only income and deductions. It shows no brackets, so the note can't say that the figure comes from them.

**Note on GPT-5.4 nano's answer**

- Published: “Reported \$6,350, which is more than double the \$3,056 tax before credits and equals the 2017 single standard deduction rather than any tax amount.”
- Should read: “Reported \$6,350 as the tax after nonrefundable credits, more than double the \$3,056 tax before credits, without showing a calculation.”
- Why: The model called \$6,350 its estimate of the tax after nonrefundable credits. Nothing in its explanation shows that it is a standard deduction from 2017.

- Published: “It never actually applied the \$4,400 CTC, which exceeds the liability and brings”
- Should read: “The model said it had subtracted nonrefundable credits but gave no amounts. The \$4,400 CTC exceeds the liability and brings”
- Why: The model said it subtracted the nonrefundable credits actually used, and named the child tax credit as an example. It gave no amounts, so its explanation doesn't show which credits it applied.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “Filed as single with a \$16,100 deduction and single brackets, which inflated tax to \$5,328.”
- Should read: “Filed as single with a \$16,100 deduction and single brackets. It also took \$16,100 from \$52,569 and got \$46,469 instead of \$36,469, which raised its tax from about \$4,128 to \$5,328. Without that slip its own credits would have covered the tax.”
- Why: \$52,569 minus \$16,100 is \$36,469, and the model's own brackets give about \$4,128 on that. Its credits of \$312 and \$4,400 add up to \$4,712, which is more.

### `reduced_price_school_meals_eligible`

**Note on the question**

- Published: “The models that answered Yes either took out pre-tax 401(k), IRA and employer insurance premiums to reach a MAGI-style figure of about \$46,180, or counted the household as four people. Either mistake drops the income below the 185% limit.”
- Should read: “Of the seven models that answered Yes, two used a MAGI of \$46,180, which takes out the 401(k) and IRA contributions and the employer insurance premiums, and one counted the household as four people. Either mistake puts the income below the 185% limit. The other four gave no income figure for this question.”
- Why: Two explanations use \$46,180, one counts four people, and four give no income figure. Counting four people raises the limit and doesn't lower the income.

**Note on Gemini 3.7 Flash's answer**

- Published: “The answer only works with pre-tax payroll deductions taken out or a larger household size.”
- Should read: “The model gave no income figure, household size or guideline amount for this question.”
- Why: The model's explanation gives no figures. A poverty guideline set too high could also lead to this answer, so the two causes in the note aren't the only ones.

**Note on GPT-5.6 Luna's answer**

- Published: “The answer only works with pre-tax deductions taken out of income or the wrong household size.”
- Should read: “The model's explanation doesn't show whether it got the income, the household size or the limit wrong.”
- Why: The model's explanation gives no figures. A limit set too high could also lead to this answer, so the two causes in the note aren't the only ones.

## Household 120

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “The largest group of models deducted an estimated CT income tax and the full farm loss, which left them in the 24% bracket at about \$40,352.”
- Should read: “The most common answer, about \$40,352 from five models, came from deducting an estimated CT income tax and the full farm loss, which left taxable income in the 24% bracket.”
- Why: Five models answered about \$40,352. Other models made the same two deductions and reached other amounts.

**Note on Claude Sonnet 4.6's answer**

- Published: “computed \$47,383 and corresponds to no step in its reasoning.”
- Should read: “computed \$47,383, and none of its calculations produces it.”
- Why: The model states \$42,046 in its explanation as well as in its answer. Its calculations give \$49,719, \$48,053, \$47,592 and \$47,383.

### `payroll_tax`

**Note on Claude Opus 4.8's answer**

- Published: “It said CT has no mandatory employee payroll tax and so left out the 0.5% CT Paid Leave contribution.”
- Should read: “It said 'CT has no mandatory employee payroll tax included here besides standard' and left out the 0.5% CT Paid Leave contribution.”
- Why: The note dropped the end of the model's sentence, which makes it unclear whether the model denied the tax or only left it out.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “It brought in the 0.9% Additional Medicare Tax even though wages of \$165,597 are below the \$200,000 threshold, and”
- Should read: “It listed the 0.9% Additional Medicare Tax, which doesn't apply here because wages of \$165,597 are below the \$200,000 threshold, and”
- Why: The model names this tax for wages above \$200,000 and doesn't say that it charged any. Even 0.9 percent of all the wages on top of Social Security and Medicare would give \$14,158.54, not its \$14,197.

### `state_income_tax_before_refundable_credits`

**Note on Claude Fable 5.2's answer**

- Published: “The benchmark accepts that only when the refund was of another tax, such as property tax, and”
- Should read: “The benchmark accepts leaving the refund in Connecticut income only when it was of another tax, such as property tax, and”
- Why: The benchmark also accepts that the refund wasn't federal income, and then Connecticut has nothing to subtract. The model had the refund in its income.

**Note on Claude Haiku 4.5's answer**

- Published: “It claimed Connecticut allows a deduction for federal income tax paid, itemized deductions and an over-65 deduction, and none of these exist in the Connecticut income tax.”
- Should read: “It claimed Connecticut allows a deduction for federal income tax paid and an over-65 deduction, and it let federal itemized deductions reduce Connecticut taxable income. The Connecticut income tax has none of these deductions.”
- Why: The model calls the mortgage interest, property tax and donations federal itemized deductions, not Connecticut ones. It still counts them among the things that reduce Connecticut taxable income.

**Note on Claude Haiku 5.5's answer**

- Published: “Its \$7,000 matches the tax on only about \$137,000 of income, so it left large amounts of taxable Social Security and pension income out of the Connecticut base.”
- Should read: “Its \$7,000 matches the bracket tax on only about \$137,500 of income, far below that base.”
- Why: The model gave no breakdown. Taking all the Social Security and pension income out of \$207,971 would still leave \$167,280, so that alone can't explain its answer.

**Note on Claude Opus 5's answer**

- Published: “to an unexplained \$198,800 base, leaving out the 6% bracket on \$100,000–\$200,000 and the 6.5% bracket.”
- Should read: “to a base of about \$198,800, leaving out the 6% bracket that starts at \$100,000.”
- Why: A base of \$198,800 never reaches the 6.5 percent bracket, which starts at \$200,000. The base also has a likely source: the model's federal income of \$234,385 less \$35,615 of taxable Social Security is \$198,770.

**Note on Claude Sonnet 4.6's answer**

- Published: “no Social Security subtraction above \$75,000 of AGI”
- Should read: “no Social Security subtraction above \$100,000 of AGI”
- Why: The model first used \$75,000. It then reconsidered and settled on a 50 percent exemption from \$75,001 to \$100,000 and none above that.

**Note on Claude Sonnet 5.6's answer**

- Published: “It took the full \$2,447 farm rent loss against nonpassive income.”
- Should read: “It took the full \$2,447 farm rent loss, \$447 of it against nonpassive income.”
- Why: The first \$2,000 of the loss offset the \$2,000 of passive rent. That leaves \$447 that lowered other income.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “Its \$7,800 equals the tax on only about \$151,000 of income, so it left out most of the taxable Social Security and pension income.”
- Should read: “Its \$7,800 equals the bracket tax on only about \$151,000 of income, far below that CT AGI.”
- Why: The model gave no breakdown. Taking all the Social Security and pension income out of \$207,971 would still leave \$167,280, so that alone can't explain its answer.

**Note on Gemini 4 Argon's answer**

- Published: “instead of subtracting only the \$25,140 by which federally taxable benefits exceed 25% of total benefits. That over-subtraction pushed its base below the \$207,971 CT AGI, and its \$11,520 answer is short by \$428.”
- Should read: “without saying what the 75% was of. Connecticut subtracts the \$25,140 by which federally taxable benefits exceed 25% of total benefits. It gave no base, and its \$11,520 answer is short by \$428.”
- Why: The model names neither the amount it subtracted nor the income it taxed. Exempting 75 percent of all benefits would leave \$10,475 taxable, the same as in the scored reading.

**Note on GLM-5.2's answer**

- Published: “fully phased out at this income, and it left the refund and taxable Social Security out of AGI entirely.”
- Should read: “fully phased out at this income.”
- Why: Leaving the refund out of Connecticut income is right in the scored reading. The note already says that the model exempted Social Security.

**Note on GPT-6 Astra's answer**

- Published: “Its other answers put it on a combination where the \$7,429 premium is pre-tax, no retirement contributions were made, the bonds are out-of-state and the refund is of property tax.”
- Should read: “The amounts in its other answers put it on a combination where the \$7,429 premium is pre-tax, no retirement contributions were made, the bonds are out-of-state and the refund is of another tax, such as property tax.”
- Why: The accepted combination has a refund of another tax, with property tax only as an example. The model's federal explanation deducts 401(k) contributions, so its amounts and not its words led to this combination.

**Note on Grok 4.3's answer**

- Published: “Its \$7,850 matches taxing only about \$152,000, so it excluded far more Social Security and pension income than Connecticut allows.”
- Should read: “Its \$7,850 matches the bracket tax on only about \$152,000, far below that CT AGI.”
- Why: The model gave no breakdown. Taking all the Social Security and pension income out of \$207,971 would still leave \$167,280, so that alone can't explain its answer.

**Note on Qwen3.7-Max's answer**

- Published: “that was never in AGI, took a \$15,000 personal exemption that is phased out, and used outdated 3%/5% rates.”
- Should read: “that was never in AGI and took a \$15,000 personal exemption that is phased out. Its worked-out tax of \$7,259.50 used outdated 3%/5% rates, and it showed no calculation for the \$7,554.92 it submitted.”
- Why: The model used the old rates for a first result of \$7,259.50. It then said that it recalculated with updated 2026 brackets and gave \$7,554.92 without showing how.

## Household 121

### `federal_refundable_credits`

**Note on the question**

- Published: “The models that reached \$139, \$127 and \$168 used old or made-up maximums and phase-out thresholds.”
- Should read: “The models that reached \$139 and \$127 used old or made-up maximums and phase-out thresholds. The one that reached \$168 didn't show which it used.”
- Why: The model that answered \$168 only says that \$17,276 is in the phase-out range. It names no maximum credit and no phase-out threshold.

- Published: “Three of the four models scored wrong with \$0 counted gross wages, or AGI including the disability benefits, which is above the \$19,540 cutoff.”
- Should read: “Three of the four models scored wrong with \$0 said the head's income was past the point where the credit ends, which is \$19,540, but didn't say which income they used.”
- Why: The three explanations say only that income is past the phase-out limit. They don't mention gross wages or the disability benefits, and two of these models put AGI at \$17,276 in their federal income tax answers.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “correct result, so it used a phase-out start or maximum credit slightly below the 2026 values (\$10,860 and \$664), which yield”
- Should read: “correct result. The 2026 values, a \$664 maximum credit and a \$10,860 phase-out start, yield”
- Why: The model gives no maximum credit, phase-out start or rate, so its \$168 doesn't show which of them was off.

**Note on Gemini 3.5 Flash's answer**

- Published: “It said the head was past the childless EITC cutoff, which means it tested gross wages of \$25,665, or AGI including the \$13,044 of disability benefits, against the \$19,540 limit.”
- Should read: “It said the head was past the childless EITC cutoff without saying which income it used. The \$17,276 of AGI in its federal income tax answer is below the \$19,540 limit.”
- Why: The model names no income in its credit answer. In its federal income tax answer it puts AGI at \$17,276, which leaves out the \$8,389 premium and the disability benefits.

**Note on Gemini 3.6 Flash's answer**

- Published: “It claimed total income phased out the EITC, so it counted gross wages and/or the disability benefits toward the credit.”
- Should read: “It claimed total income phased out the EITC without saying which income it used. The AGI in its federal income tax answer is \$17,276.”
- Why: The model names no income in its credit answer. In its federal income tax answer it takes the \$8,389 premium off the \$25,665 of wages and gets an AGI of \$17,276.

**Note on Gemini 3.7 Flash's answer**

- Published: “limit, which is only true if gross wages of \$25,665, or AGI including the \$13,044 of disability benefits, is used. The benchmark accepts \$0 on readings that count that income.”
- Should read: “limit but didn't say which income it used. The benchmark accepts \$0 on readings where the \$8,389 premium didn't come out of pay before tax, or where the \$13,044 of disability benefits counts as income.”
- Why: The two incomes named aren't the only ones above the \$19,540 limit. If only the \$2,200 premium came out of pay before tax and the disability benefits are tax-free, income is \$23,465, and the benchmark accepts \$0 there too.

### `head_medicare_eligible`

**Note on the question**

- Published: “Every model treated the generic disability-benefit income plus disabled status as SSDI entitlement with the 24-month waiting period already met, which produced a false Medicare-eligible answer.”
- Should read: “The 18 wrong models relied on the head's disability or disability benefits, although no SSDI entitlement is listed. Some called the benefits SSDI, and some assumed that the 24 months had passed.”
- Why: 44 of the 62 models correctly answered 0. Of the 18 that answered 1, one cites only the head's disability, and several never mention a waiting period.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “The model asserted the head receives SSDI and has met the qualifying period, but neither fact is given.”
- Should read: “The model asserted that the head receives SSDI and answered 1, although it said that eligibility comes after the qualifying period. The facts list neither SSDI nor how long it has been paid.”
- Why: The model says that the head is eligible "after the qualifying period". It never says that the period has passed.

- Published: “Without 24 months of SSDI entitlement or ESRD, a 53-year-old is not Medicare eligible.”
- Should read: “Without 24 months of SSDI entitlement, ESRD or ALS, a 53-year-old is not Medicare eligible.”
- Why: The list left out ALS. With it, Social Security disability benefits bring Medicare without the 24 months.

**Note on DeepSeek V4 Pro's answer**

- Published: “assumed the 24-month SSDI waiting period "has passed," which”
- Should read: “assumed that the 24-month SSDI waiting period had passed, which”
- Why: The model wrote that the period "is assumed to have passed". The words in quotation marks weren't its own.

### `snap`

**Note on the question**

- Published: “The 43 models that gave a benefit instead let the 'is disabled' flag waive the gross test and took the huge medical deduction,”
- Should read: “The 43 models that gave a benefit didn't hold the head to the gross income test and took the huge medical deduction,”
- Why: Not every one of the 43 relied on the 'is disabled' flag. One took the \$13,044 for SSI or SSDI and waived the gross test for someone who receives disability benefits. Another gave \$3,576 without mentioning a disability or the gross test.

**Note on Claude Fable 5.1's answer**

- Published: “ and \$3,326/month over the \$1,696 limit gives \$0.”
- Should read: “. Income of \$3,326/month is above the \$1,696 limit, so SNAP is \$0.”
- Why: The \$3,326 is the head's whole monthly income, not the amount over the limit. The amount over the limit is about \$1,630.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “gave about the \$299/month maximum (\$3,588)”
- Should read: “gave what it took as the maximum, about \$299/month (\$3,588)”
- Why: The \$299 is the model's own estimate. With the amounts published by July 3, 2026, the one-person maximum is \$298 a month.

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “to reach the \$292 maximum (\$3,504)”
- Should read: “to reach what it took as the maximum, \$292/month (\$3,504)”
- Why: The \$292 is the model's own figure. With the amounts published by July 3, 2026, the one-person maximum is \$298 a month.

**Note on Gemini 3 Flash Preview's answer**

- Published: “gave the \$292 maximum (\$3,504)”
- Should read: “gave what it took as the maximum, \$292/month (\$3,504)”
- Why: The \$292 is the model's own estimate. With the amounts published by July 3, 2026, the one-person maximum is \$298 a month.

**Note on GLM-5.3's answer**

- Published: “to reach the \$292 maximum (\$3,504)”
- Should read: “to reach what it took as the maximum, \$292/month (\$3,504)”
- Why: The \$292 is the model's own estimate. With the amounts published by July 3, 2026, the one-person maximum is \$298 a month.

**Note on Grok 4.6's answer**

- Published: “gave the \$292 maximum (\$3,504)”
- Should read: “gave what it took as the maximum, \$292/month (\$3,504)”
- Why: The \$292 is the model's own figure. With the amounts published by July 3, 2026, the one-person maximum is \$298 a month.

**Note on Muse Spark 1.3's answer**

- Published: “gave the \$292 maximum (\$3,504)”
- Should read: “gave what it took as the maximum, \$292/month (\$3,504)”
- Why: The \$292 is the model's own figure. With the amounts published by July 3, 2026, the one-person maximum is \$298 a month.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “\$38,709 − \$15,000 = \$23,709 × 1.99% = \$471.81”
- Should read: “(\$38,709 − \$15,000) × 1.99% = \$471.81”
- Why: Read as one equation, the old line says that \$38,709 − \$15,000 equals \$471.81. The 1.99 percent rate applies to the difference, \$23,709.

- Published: “\$25,665 − \$15,000 = \$10,665 × 1.99% = \$212.23”
- Should read: “(\$25,665 − \$15,000) × 1.99% = \$212.23”
- Why: Read as one equation, the old line says that \$25,665 − \$15,000 equals \$212.23. The 1.99 percent rate applies to the difference, \$10,665.

**Note on Claude Opus 4.7's answer**

- Published: “It computed about \$9,915 of federal taxable income and still said that amount fell below a \$3,560 zero bracket, which contradicts its own numbers.”
- Should read: “It computed about \$9,915 of federal taxable income, then said South Carolina deductions, exemptions and subtractions brought state taxable income below a \$3,560 zero bracket, without giving their amounts.”
- Why: The model didn't say that \$9,915 is below \$3,560. It said state taxable income falls below the zero bracket after further South Carolina deductions, exemptions and a disability subtraction.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “which means the old 3% rate on about the right base”
- Should read: “which would fit the old 3% rate on about the right base”
- Why: The model gives neither a rate nor a base, so the 3 percent is a possible explanation and not something it shows.

**Note on GPT-5.6 Luna's answer**

- Published: “It claimed the allowable deductions fully offset South Carolina income.”
- Should read: “It claimed that allowable deductions and credits fully offset South Carolina taxable income.”
- Why: The model's explanation names deductions and credits together, not deductions alone.

## Household 122

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “The most common near-miss was \$4,866.64, which leaves out the \$1,000 charitable deduction.”
- Should read: “Some models left out only the \$1,000 charitable deduction, which gives \$4,866.64 in tax.”
- Why: One model answered \$4,866.64 and one rounded it to \$4,867, so it wasn't a common answer.

**Note on Claude Haiku 5.5's answer**

- Published: “The model claimed the senior, blind and disability deductions wipe out taxable income.”
- Should read: “The model claimed the senior, blind and disability deductions bring taxable income well under the thresholds, with no tax left after credits.”
- Why: The model wrote that taxable income is well under the thresholds. It didn't say that none is left.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “It then subtracted \$10,808 of itemized deductions on top of the standard deduction, which double-counts deductions; the correct”
- Should read: “It says it also subtracted \$10,808 of itemized deductions, which would double-count deductions. But \$71,468 less \$29,600 is \$41,868, not the \$69,455 of taxable income it states. The correct”
- Why: The model describes both deductions, but its own figures don't show them being taken off.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “and then zeroed it using unnamed nonrefundable credits. None are available:”
- Should read: “and then set it to zero, citing unnamed nonrefundable credits or standard deduction rules. No such credit is available:”
- Why: The model wrote that the tax was reduced by nonrefundable credits or standard deduction rules. The note named only the credits.

### `state_income_tax_before_refundable_credits`

**Note on Claude Fable 5's answer**

- Published: “Taxing about \$52,000 in two brackets gave \$2,896 instead of \$19,345.23 at 5.35%.”
- Should read: “Taxing about \$52,000 in two brackets gave it about \$3,063, which it cut to \$2,896 for adjustments it didn't explain. The reference taxes \$19,345.23 at 5.35%.”
- Why: The model's two bracket amounts, \$1,742 and \$1,321, add up to \$3,063. It reached \$2,896 only after small adjustments.

**Note on Gemini 3.5 Flash's answer**

- Published: “and in effect subtracted no Social Security, taxing \$51,665.”
- Should read: “and claimed only a partial Social Security subtraction. Its \$51,665 of taxable income is just \$19,000 below its AGI, less than the \$19,300 standard deduction alone.”
- Why: The model says it applied a partial Social Security subtraction. Its figures show only that everything it took off came to \$19,000.

**Note on Gemini 3.7 Flash's answer**

- Published: “\$2,389 implies taxable income in the 6.8% bracket without the Social Security subtraction.”
- Should read: “\$2,389 implies taxable income in the 6.8% bracket, so it can't reflect both the full \$27,200 Social Security subtraction and the standard deduction.”
- Why: The model says it applied the Social Security subtraction. An answer of \$2,389 could also come from subtracting part of the benefits.

**Note on Gemini Neon's answer**

- Published: “(\$5,154), missing the 1%-of-AGI part of the floor (\$4,800.77).”
- Should read: “(\$5,154). The floor also includes 1% of AGI, which brings the subtraction down to \$4,800.77.”
- Why: The \$4,800.77 is the charitable subtraction, not the part of the floor that the model missed. That part is 1 percent of \$70,646, or \$706.46.

**Note on GPT-6 Sol's answer**

- Published: “Overstated deductions by about \$1,000.”
- Should read: “Taxed \$18,342, about \$1,000 less than the correct \$19,345.23.”
- Why: The model gives its taxable income but no amounts for its deductions. Its federal answer uses an AGI that is already \$1,000 lower, so its deductions may not be too large.

- Published: “It figured the charitable subtraction over a flat \$500 instead of over \$500 plus 1% of AGI (\$4,800.77), and it used a standard deduction above \$19,300. That gave \$18,342 taxable instead of \$19,345.23.”
- Should read: “It took a standard deduction and a charitable subtraction but gave no amount for either. In its federal answer, the \$1,000 charitable deduction had already come off AGI, which may explain the gap.”
- Why: The model never says how it worked out the charitable subtraction or how large its standard deduction was. Its federal answer puts AGI at \$69,646, which is \$1,000 below the correct figure.

**Note on Grok 4.6's answer**

- Published: “Applied the Social Security subtraction and a standard deduction but no non-itemizer charitable subtraction.”
- Should read: “Applied the Social Security subtraction and a "standard or conforming itemized deduction" without saying which, and named no non-itemizer charitable subtraction.”
- Why: The model refers to the standard or conforming itemized deduction. It doesn't say which one it took.

### `state_refundable_credits`

**Note on the question**

- Published: “Most models either left the credit out because they thought it needs earnings or children, or inflated household income by adding nontaxable Social Security and tax-exempt income and skipping the \$5,300 subtraction, then wrongly ruled the household ineligible.”
- Should read: “Many models left the credit out, pointing to the lack of earnings or children. Others wrongly judged household income too high, some after adding nontaxable Social Security and tax-exempt income and skipping the \$5,300 subtraction.”
- Why: The models' explanations don't show that most of them made one of these two mistakes. Some gave no reason, and others called income too high without showing a figure.

- Published: “Models that did give a positive amount used the wrong copay”
- Should read: “Some models that gave a positive amount used the wrong copay”
- Why: Some of the models with a positive amount, such as those that answered \$300 and \$1,140, stated no rate and no cap.

**Note on Claude Opus 4.7's answer**

- Published: “It used gross income in place of household income, which”
- Should read: “It judged by AGI instead of household income, which”
- Why: The model wrote that AGI is well above the threshold for the renter's credit. It didn't name gross income as its measure.

**Note on Gemini Hydrogen's answer**

- Published: “to AGI less the \$5,300 age-65 subtraction, getting \$72,209”
- Should read: “to AGI, then took off about \$5,310 where the reference takes \$5,300, getting \$72,209”
- Why: The model's \$77,519 less its own \$5,310 is \$72,209. With \$5,300 it would be \$72,219.

**Note on GPT-6 Sol's answer**

- Published: “above the renter's credit ceiling without applying the \$5,300 age-65 subtraction to AGI of \$70,646.”
- Should read: “above the renter's credit ceiling without giving a figure. The reference takes the \$5,300 age-65 subtraction off AGI of \$70,646.”
- Why: The model shows no household income and no working, so it can't be said that it skipped the subtraction.

**Note on GPT-6.3 Astra's answer**

- Published: “It wrongly left the renter refund out of state refundable credits.”
- Should read: “It considered the renter refund but wrongly estimated none.”
- Why: The model wrote that it estimates no Minnesota renter refund. It didn't say that the refund falls outside this question.

**Note on Qwen3.7-Max's answer**

- Published: “It checked only the Working Family and child credits and never considered the renter's credit.”
- Should read: “It named only the Working Family and child credits here. In its state income tax answer it used a property tax refund based partly on the rent to lower the tax, but the renter's credit belongs in this question.”
- Why: In its state income tax answer the model counted 17 percent of the \$28,235 rent toward a property tax refund, so it did consider a credit for rent.

## Household 123

### `child1_chip_eligible`

**Note on GPT-5.5's answer**

- Published: “The model checked only age (16, under 19), lack of other insurance, and that the child is not on Medicaid or Medicare.”
- Should read: “The model checked age (16, under 19), Pennsylvania residence, lack of other insurance, and that the child is not eligible for Medicaid or Medicare.”
- Why: The model also names Pennsylvania residence. It speaks of eligibility for Medicaid and Medicare, not of being enrolled in them.

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “\$35 × 55 × 52 ≈ \$100,100 equals their wages at straight time”
- Should read: “\$35 × 55 × 52 at straight time comes to \$100,100, about their \$100,000 in wages”
- Why: \$35 times 55 hours times 52 weeks is exactly \$100,100. The wages are \$100,000, so the two are close but not equal.

**Note on Claude Opus 5's answer**

- Published: “It also missed the \$2,000 non-itemizer charitable deduction, which put the couple at about \$5,410 instead of \$5,200.24.”
- Should read: “It also missed the \$2,000 non-itemizer charitable deduction and put the tax on \$67,802 at about \$7,610 instead of \$7,640.24. That left the couple at about \$5,410 instead of \$5,200.24.”
- Why: Missing the deduction adds \$240 and gives \$5,440.24. The model got \$5,410 because its tax before the credit was also about \$30 too low.

**Note on DeepSeek V4 Pro's answer**

- Published: “a \$32,200 MFJ / \$16,100 single standard deduction, 10%/12% brackets,”
- Should read: “a \$32,200 MFJ / \$16,100 single standard deduction, a \$2,000 charitable deduction for the couple, 10%/12% brackets,”
- Why: Without the couple's \$2,000 charitable deduction, the figures listed give \$8,660.24 and not \$8,420.24.

**Note on Grok 4.7's answer**

- Published: “used expired pre-TCJA exemptions and brackets, which phased out the CTC.”
- Should read: “used expired pre-TCJA exemptions and brackets, plus the old \$110,000 CTC threshold, which wiped out the credit.”
- Why: The model says the credit is fully phased out above a \$110,000 threshold for joint filers. The exemptions and brackets did not remove it.

### `federal_refundable_credits`

**Note on the question**

- Published: “This household's \$145,002 of income less the 2026 MFJ standard deduction leaves roughly \$112,800 of taxable income and about \$14,000 of federal income tax before refundable credits, which absorbs the entire CTC for the 16-year-old, and the one-child EITC is long gone at joint income above \$57,000 — so total federal refundable credits are \$0.”
- Should read: “The 16-year-old files a separate return for the \$45,000 of wages, so the couple's joint return has \$100,002 of income. After the \$32,200 standard deduction and a \$2,000 charitable deduction, the couple's federal income tax is about \$7,400 before credits. That absorbs the entire CTC for the 16-year-old, and the couple's income is far above the limit for a one-child EITC. Total federal refundable credits are \$0.”
- Why: The benchmark puts the 16-year-old's \$45,000 of wages on a separate return, so the couple's return has \$100,002 of income, not \$145,002. The couple's tax before credits is about \$7,400, not \$14,000.

- Published: “Every wrong model stopped at the earned-income phase-in and the \$400,000 MAGI phase-out and paid out a per-child refundable cap (\$1,500, \$1,600, \$1,700, \$2,000, or \$2,400) as if the ACTC were a standalone entitlement.”
- Should read: “All six wrong answers include a refundable child credit (\$1,500, \$1,600, \$1,700, \$2,000, or \$2,400), as if the ACTC were a standalone entitlement.”
- Why: Only two of the six wrong answers mention both the phase-in on earnings and the \$400,000 phase-out.

**Note on Claude Haiku 4.5's answer**

- Published: “with MFJ taxable income of roughly \$112,800 (AGI \$145,002 less the 2026 MFJ standard deduction) generating about \$14,000 of federal income tax, the entire CTC”
- Should read: “with roughly \$7,400 of federal income tax before credits on the couple's joint return, the entire CTC”
- Why: The benchmark puts the 16-year-old's \$45,000 of wages on a separate return, so the couple's return has \$100,002 of income. The couple's tax before credits is about \$7,400, not \$14,000.

- Published: “at \$145,002 of AGI”
- Should read: “at the \$145,002 of AGI it used”
- Why: The \$145,002 is the model's own figure. In the benchmark the 16-year-old's wages are on a separate return, and the couple's AGI is \$100,002.

**Note on GLM-5.3's answer**

- Published: “the household's roughly \$14,000 federal income tax liability”
- Should read: “the couple's roughly \$7,400 federal income tax liability”
- Why: The benchmark puts the 16-year-old's \$45,000 of wages on a separate return, so the couple's return has \$100,002 of income. The couple's tax before credits is about \$7,400, not \$14,000.

**Note on GPT-5.4 mini's answer**

- Published: “the household's roughly \$14,000 of federal income tax before refundable credits”
- Should read: “the couple's roughly \$7,400 of federal income tax before credits”
- Why: The benchmark puts the 16-year-old's \$45,000 of wages on a separate return, so the couple's return has \$100,002 of income. The couple's tax before credits is about \$7,400, not \$14,000.

- Published: “Its \$1,500 figure is also a stale pre-2022 ACTC cap rather than the 2026 \$1,700 ceiling.”
- Should read: “Its \$1,500 figure is also below the 2026 ACTC ceiling of \$1,700.”
- Why: The \$1,500 ceiling applied to 2022, not to the years before it. The model didn't say where its figure came from.

**Note on Inkling's answer**

- Published: “this household's roughly \$14,000 of pre-credit federal income tax”
- Should read: “the couple's roughly \$7,400 of pre-credit federal income tax”
- Why: The benchmark puts the 16-year-old's \$45,000 of wages on a separate return, so the couple's return has \$100,002 of income. The couple's tax before credits is about \$7,400, not \$14,000.

**Note on Kimi K2.6's answer**

- Published: “against roughly \$14,000 of pre-credit federal income tax”
- Should read: “against the couple's roughly \$7,400 of pre-credit federal income tax”
- Why: The benchmark puts the 16-year-old's \$45,000 of wages on a separate return, so the couple's return has \$100,002 of income. The couple's tax before credits is about \$7,400, not \$14,000.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “the household's roughly \$14,000 federal income tax before refundable credits”
- Should read: “the couple's roughly \$7,400 of federal income tax before credits”
- Why: The benchmark puts the 16-year-old's \$45,000 of wages on a separate return, so the couple's return has \$100,002 of income. The couple's tax before credits is about \$7,400, not \$14,000.

**Note on Qwen3.8-Max's answer**

- Published: “the household's roughly \$14,000 of federal income tax”
- Should read: “the couple's roughly \$7,400 of federal income tax”
- Why: The benchmark puts the 16-year-old's \$45,000 of wages on a separate return, so the couple's return has \$100,002 of income. The couple's tax before credits is about \$7,400, not \$14,000.

### `free_school_meals_eligible`

**Note on the question**

- Published: “Every wrong answer rests on the federal NSLP income test”
- Should read: “Every wrong answer treats the household's income as too high, and most cite the federal NSLP income test”
- Why: Some wrong answers name no federal limit. Two of them speak of an income limit in Pennsylvania.

**Note on Claude Haiku 4.5's answer**

- Published: “Its main miss is applying only the 130% FPL income test and skipping Pennsylvania's”
- Should read: “Its main miss is skipping Pennsylvania's”
- Why: The model did not apply only the income test. It also counted the bank balance and the mortgage against the household, as the note says one sentence earlier.

**Note on GPT-6.3 Astra's answer**

- Published: “The model required either an income match or a categorical benefit and found neither.”
- Should read: “The model said the household fails the income test and has no reported qualifying student status or categorical benefit.”
- Why: The model also gave the lack of a reported student status as a ground, which the note left out.

### `head_medicaid_eligible`

**Note on the question**

- Published: “The 39-year-old head has no qualifying Medicaid category, and household MAGI is 5.31 times FPL, so the head fails both the categorical and income requirements.”
- Should read: “The 39-year-old head fits the category for adults under 65, but household MAGI is 5.31 times FPL, far above that category's limit of 1.38 times FPL, so the head fails the income requirement.”
- Why: Pennsylvania's Medicaid expansion covers adults aged 19 to 64, and the head meets its conditions other than income. Only income rules the head out.

**Note on Qwen3.8-Max's answer**

- Published: “It also treated being under age 65 as sufficient categorical status, while the head qualifies through no Medicaid pathway.”
- Should read: “Being under 65 does put the head in the category for adults, but with that income the head qualifies through no Medicaid pathway.”
- Why: Pennsylvania's Medicaid expansion covers adults aged 19 to 64, so the head's age does meet the condition. Only income rules the head out.

### `local_income_tax`

**Note on Claude Haiku 4.5's answer**

- Published: “It then cut that to \$3,545 by citing an unspecified exemption for Child 1 that doesn't exist, so the answer matches neither”
- Should read: “It then said that exemptions for Child 1 or some other reduction may apply and submitted \$3,545, less than its own \$3,871.20 for the head alone. The answer matches neither”
- Why: The model only says that an exemption or another reduction may apply. Even with no tax at all on child 1's wages, its own figures give \$3,871.20.

### `payroll_tax`

**Note on the question**

- Published: “Every model got federal FICA right or close: 7.65% of \$145,000 is \$11,092.50, both earners”
- Should read: “Federal FICA is 7.65% of \$145,000, or \$11,092.50. Both earners”
- Why: Not every model came close to the federal amount of \$11,092.50. The answers include \$0, \$12,366, \$13,500 and \$15,399.

- Published: “Most models said Pennsylvania has no employee payroll tax.”
- Should read: “Some models said Pennsylvania has no employee payroll tax, and others counted only federal FICA.”
- Why: Fewer than half of the wrong answers say that Pennsylvania has no employee payroll tax. Others never mention a state payroll tax.

**Note on DeepSeek V4 Pro's answer**

- Published: “(\$11,092.50)”
- Should read: “(\$11,092.50 in total)”
- Why: The \$11,092.50 is the sum for both earners. The model calculated \$7,650 for the head and \$3,442.50 for the child.

### `spouse_medicaid_eligible`

**Note on the question**

- Published: “The 39-year-old spouse has no qualifying category and MAGI of 5.31 times FPL, so the spouse”
- Should read: “The 39-year-old spouse fits the category for adults under 65, but household MAGI of 5.31 times FPL is far above its limit of 1.38 times FPL, so the spouse”
- Why: Pennsylvania's Medicaid expansion covers adults aged 19 to 64, and the spouse meets its conditions other than income. Only income rules the spouse out.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Some subtracted deductions PA does not allow, such as charitable gifts, invented standard deductions or federal taxable income.”
- Should read: “Some subtracted deductions PA does not allow (charitable gifts, invented standard deductions) or started from federal taxable income.”
- Why: Federal taxable income is not a deduction. The model that used it took it as the amount to tax and did not subtract it.

- Published: “Some used the wrong rate.”
- Should read: “One used a 3% rate instead of 3.07%.”
- Why: Only one of the wrong answers names a rate other than 3.07 percent.

**Note on Claude Fable 5's answer**

- Published: “(\$3,070.06 for the parents plus \$1,381.50 for the child)”
- Should read: “(\$100,002 for the parents plus \$45,000 for the child)”
- Why: The amounts in brackets were the taxes on the two incomes. The incomes that add up to \$145,002 are \$100,002 and \$45,000.

**Note on Claude Haiku 4.5's answer**

- Published: “Subtracting \$23,500 cut the base to \$121,501 and the tax to \$3,730.”
- Should read: “Subtracting \$23,500 leaves \$121,502. The model wrote \$121,501, for a tax of \$3,730.”
- Why: \$145,002 less \$23,500 is \$121,502. The \$121,501 is the model's own slip.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “The model undercounted the household's taxable compensation.”
- Should read: “The model probably undercounted the household's taxable compensation.”
- Why: The model gave no income and no rate, so how it got its answer can only be guessed.

**Note on GPT-5.6 Luna's answer**

- Published: “The model identified the \$145,002 base and the 3.07% rate but submitted \$4,455.06. The correct product is \$4,451.56, so the error was in the arithmetic.”
- Should read: “The model named the right 3.07% rate but applied it to \$145,002 of wages plus \$2 of interest, \$2 more than the household has. That gives \$4,451.62, yet it submitted \$4,455.06. The correct product is \$4,451.56, so the error was mostly in the arithmetic.”
- Why: The model states \$145,002 of wages and \$2 of interest, which makes \$145,004. At 3.07 percent that gives \$4,451.62.

**Note on Kimi K2.6's answer**

- Published: “So it left out the child's own”
- Should read: “That would fit an answer that left out the child's own”
- Why: The model gave no explanation, so what it left out or took off can only be guessed from the amount.
