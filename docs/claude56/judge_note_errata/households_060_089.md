# Corrections to the judge's notes: households 060 to 089

[What these corrections are, and the other households](README.md)

## Household 060

### `federal_refundable_credits`

**Note on the question**

- Published: “Both models skipped the age test and gave the full 7.65% phase-in credit”
- Should read: “Both models wrongly said that a filer this old can claim the EITC and gave the full 7.65% phase-in credit”
- Why: Both models addressed the filer's age. One said that a childless worker aged 70 can claim the credit, and the other said the same of single filers aged 65 or older.

**Note on Ergo 1.0's answer**

- Published: “The model checked only the investment income limit and then applied”
- Should read: “The model checked the investment income limit and then applied”
- Why: The investment income limit wasn't the only thing the model looked at. It also addressed the filer's age, wrongly, and placed the \$3,000 of earnings in the phase-in range.

### `head_medicaid_eligible`

**Note on GPT-5.4 mini's answer**

- Published: “It also overlooked the listed \$45,600 in veterans benefits;”
- Should read: “Its explanation also says nothing about the listed \$45,600 in veterans benefits;”
- Why: The model names the veterans benefits in its federal tax and SNAP answers, so it knew of them. Its Medicaid explanation doesn't show how it treated them.

### `snap`

**Note on the question**

- Published: “net income lands near \$45,000/year (\~\$3,760/month)”
- Should read: “net income lands near \$42,100/year (\$3,507/month)”
- Why: PolicyEngine's calculation has net income of \$3,507 a month. It deducts medical costs of \$12,000 plus the \$2,434.80 Medicare Part B premium, above \$35 a month.

- Published: “the fourth counted it, derived ineligibility correctly, and then submitted a positive number anyway.”
- Should read: “the fourth counted it, found the household ineligible, and then submitted a positive number anyway.”
- Why: The conclusion was right, but the working wasn't. The model used the monthly \$204 standard deduction and \$35 medical threshold as if they were yearly amounts, so its net income of \$3,994 a month is too high.

**Note on Claude Opus 4.7's answer**

- Published: “The model's own derivation is correct through the end: it counted the \$45,600”
- Should read: “The model rightly found the household ineligible, although it used the monthly \$204 standard deduction and \$35 medical threshold as if they were yearly amounts. It counted the \$45,600”
- Why: The model took \$204 and \$35 once from a full year of income, although both amounts apply every month. PolicyEngine's calculation has net income of \$3,507 a month, not \$3,994.

- Published: “the uncapped excess medical deduction over \$35/month, and the uncapped elderly shelter deduction”
- Should read: “the uncapped medical deduction, and the uncapped elderly shelter deduction”
- Why: The model didn't use a threshold of \$35 a month. It took \$35 once from the year's \$12,450 of medical expenses.

**Note on Claude Sonnet 4.6's answer**

- Published: “half of adjusted income (\~\$23,800/year) exceeds the \$26,400 rent only slightly, leaving net income near \$45,000/year (\~\$3,760/month)”
- Should read: “the \$26,400 rent exceeds half of adjusted income (\~\$22,800/year) only slightly, leaving net income near \$42,100/year (\$3,507/month)”
- Why: The sentence had the comparison backwards. The \$26,400 of rent is more than half of adjusted income, which is about \$22,800 a year. PolicyEngine's calculation has \$3,804.35 a month of income before the shelter deduction, and half of that is about \$22,800 a year. Net income is \$3,507 a month.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “counting it leaves net income around \$3,760/month”
- Should read: “counting it leaves net income of \$3,507/month”
- Why: PolicyEngine's calculation has net income of \$3,507 a month.

**Note on DeepSeek V4 Pro's answer**

- Published: “half of adjusted income is roughly \$1,987/month rather than \$90, so excess shelter is about \$213/month instead of \$2,109.63. Net income is then roughly \$3,760/month”
- Should read: “half of adjusted income is roughly \$1,902/month rather than \$90, so excess shelter is about \$298/month instead of \$2,109.63. Net income is then \$3,507/month”
- Why: PolicyEngine's calculation has \$3,804.35 a month of income before the shelter deduction. Rent of \$2,200 is \$297.82 more than half of that, and net income is \$3,507.

## Household 062

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “\$993 of taxable Social Security under the single \$25,000 threshold”
- Should read: “\$993 of taxable Social Security, half of the \$1,986 by which provisional income exceeds the single \$25,000 threshold”
- Why: Part of the Social Security is taxable because provisional income, \$26,986, is above the \$25,000 threshold, not under it.

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “using an \$8,250 standard deduction plus a \$5,250 personal exemption”
- Should read: “using an \$8,250 standard deduction, \$2,000 more for age and a \$5,250 personal exemption”
- Why: The model also deducted \$2,000 for age. Without it, the amounts don't lead to the \$182.30 of tax in the model's explanation.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “It built AGI by adding all \$21,312 of Social Security and the \$28,800 survivor benefit and leaving out the farm rent.”
- Should read: “It counted all \$21,312 of Social Security and the \$28,800 survivor benefit in AGI and said the farm rent isn't taxable income, but its AGI of \$46,649 is less than the two benefits together.”
- Why: The two benefits alone come to \$50,112, so the amounts the model lists don't add up to its AGI of \$46,649.

### `head_medicaid_eligible`

**Note on the question**

- Published: “The single trap is that an 85-year-old disabled Floridian has exactly one non-MAGI route to Medicaid in the engine — SSI receipt — and SSI is \$0 here because”
- Should read: “An 85-year-old disabled Floridian can qualify outside MAGI through SSI receipt, through Florida's coverage for older and disabled people up to 88% FPL, or as medically needy, and this head's income is far over every limit. SSI is \$0 here because”
- Why: PolicyEngine models three routes for this head outside MAGI, not one. Florida's limit for older and disabled people is \$14,052 a year here, and the medically needy limit is \$2,160.

- Published: “unearned income of about \$37,600 (Social Security survivor benefits \$21,312, private pension \$11,280, farm rent \$4,793, taxable interest \$257) is more than three times the”
- Should read: “countable income of \$61,152 (Social Security survivor benefits \$21,312, other survivor benefits \$28,800 and private pension \$11,280, less a \$240 yearly exclusion) is more than five times the”
- Why: The old total left out the head's \$28,800 of other survivor benefits. PolicyEngine counts them for SSI, and it doesn't count the farm rent or the interest.

- Published: “All six models manufactured a yes by importing a pathway outside the eligibility determination — medically needy share-of-cost spend-down, Medicare Savings Programs, or spousal/institutional protections — or by excluding Social Security survivor benefits from SSI-related countable income, where they count in full past the \$20 general disregard.”
- Should read: “Five of the six wrong answers relied on the medically needy program, Medicare Savings Programs, spousal protections or SSI receipt, or treated Social Security survivor benefits as largely excluded from SSI-related countable income, where they count in full past the \$20 general disregard. The sixth said, without giving figures, that income and assets were low enough.”
- Why: One of the six models named no such route and said, without giving figures, that countable income and assets were low enough. Another assumed the head receives SSI, and none of the six mentions institutional protections.

**Note on Claude Haiku 4.5's answer**

- Published: “The aged/disabled route to Medicaid attaches through SSI receipt, and SSI here is \$0, so medicaid\_category is NONE; medically needy spend-down confers no eligibility.”
- Should read: “SSI here is \$0, and countable income is far over Florida's limits for older and disabled people and for medically needy people, so medicaid\_category is NONE.”
- Why: PolicyEngine also models Florida's coverage for older and disabled people and its medically needy program. This head's income is over both limits.

- Published: “It also omitted the \$4,793 of farm rent from its countable total, understating income by that amount.”
- Should read: “The model's countable total also left out the \$28,800 of other survivor benefits. PolicyEngine's total is \$61,152.”
- Why: PolicyEngine counts the \$28,800 of survivor benefits here and doesn't count the farm rent. The model's \$32,849 is the Social Security, the pension and the interest alone.

**Note on Claude Opus 4.8's answer**

- Published: “past the \$20 general disregard, raising countable income from its stated \$16,330 to about \$37,600 — roughly three times the”
- Should read: “past the \$20 general disregard, and so are the \$28,800 of other survivor benefits. That makes countable income \$61,152, not the model's stated \$16,330 — roughly five times the”
- Why: Adding the \$21,312 to the model's \$16,330 gives \$37,642, and the \$20 monthly disregard takes off \$240 a year, which leaves \$37,402. This sum still left out the head's \$28,800 of other survivor benefits. The old total left out the head's \$28,800 of other survivor benefits. PolicyEngine counts \$21,312 of Social Security, those \$28,800 and \$11,280 of pension, less \$240 a year, which is \$61,152.

- Published: “and it never applied the \$2,000 resource limit to \$29,100 of bank assets”
- Should read: “and this answer never applied the \$2,000 resource limit to \$29,100 of bank assets, although the model's SSI answer did”
- Why: In its SSI answer for the same household, the model said that the \$29,100 in the bank exceeds the \$2,000 resource limit. It left that out of its Medicaid answer.

**Note on Claude Sonnet 5's answer**

- Published: “It stated the correct aged/disabled tests — roughly 100% FPL income and a \$2,000 asset limit — observed”
- Should read: “It named aged/disabled tests of roughly 100% FPL income (Florida's limit is 88%) and a \$2,000 asset limit, observed”
- Why: The model's income limit wasn't correct. Florida's limit for older and disabled people is \$14,052 a year here, which is 88 percent of the poverty guideline.

**Note on GLM-5.3's answer**

- Published: “unearned income of about \$37,600 (Social Security survivor benefits \$21,312, pension \$11,280, farm rent \$4,793, interest \$257) is more than three times the”
- Should read: “countable income of \$61,152 (Social Security survivor benefits \$21,312, other survivor benefits \$28,800 and pension \$11,280, less a \$240 yearly exclusion) is more than five times the”
- Why: The old total left out the head's \$28,800 of other survivor benefits. PolicyEngine counts them for SSI, and it doesn't count the farm rent or the interest.

- Published: “and medically-needy spend-down is not an eligibility pathway, leaving”
- Should read: “and medically needy spend-down fails too, because this income is far over Florida's \$2,160 limit even after medical costs, leaving”
- Why: PolicyEngine does model Florida's medically needy program. The head has \$6,434.80 of premiums to set against \$61,152 of income, and the limit is \$2,160 a year.

**Note on GPT-5.4 mini's answer**

- Published: “the non-MAGI route requires SSI receipt, which is \$0 —”
- Should read: “SSI is \$0, and income is far over Florida's 88% FPL limit for older and disabled people —”
- Why: SSI receipt isn't the only route outside MAGI. Florida also covers older and disabled people up to 88 percent of the poverty guideline.

**Note on Qwen3.7-Max's answer**

- Published: “It counted the income correctly under ABD rules but then converted”
- Should read: “It said Social Security and survivor benefits count under ABD rules, but here it gave no income total and didn't mention the \$4,793 of farm rent. It then converted”
- Why: The model's Medicaid answer lists some of the income but never adds it up, and it leaves out the farm rent.

- Published: “because about \$37,600 of unearned income far exceeds”
- Should read: “because \$61,392 of unearned income far exceeds”
- Why: PolicyEngine counts \$21,312 of Social Security, \$28,800 of other survivor benefits and \$11,280 of pension, which add up to \$61,392.

- Published: “Its offsetting of the \$4,000 in health insurance premiums and \$240 of over-the-counter expenses is a medically-needy spend-down device with no role in the SSI countable-income test”
- Should read: “It cited over-the-counter expenses and the \$4,000 in health insurance premiums, but deducting such costs is a medically needy spend-down step with no role in the SSI countable-income test”
- Why: The model named the premiums and over-the-counter expenses as a reason the head would qualify. It didn't subtract them from income, and it gave no amount for the over-the-counter expenses.

### `self_employment_tax`

**Note on the question**

- Published: “passive rental income reported on Form 4835”
- Should read: “passive rental income”
- Why: The question lists only farm rent income of \$4,793. It doesn't say how the rent is paid or which tax form it belongs on.

**Note on Claude Haiku 4.5's answer**

- Published: “applied 92.35% × 15.3% to get \$677.27”
- Should read: “applied 92.35% × 15.3%, which gives \$677.23, not the \$677.27 it submitted”
- Why: \$4,793 × 92.35% × 15.3% is \$677.23.

### `ssi`

**Note on the question**

- Published: “Title II Social Security survivor benefits, private pension income, and farm rental income are all countable”
- Should read: “Title II Social Security survivor benefits, other survivor benefits and private pension income are all countable”
- Why: PolicyEngine counts the head's \$28,800 of other survivor benefits for SSI, and it doesn't count the farm rent.

- Published: “Countable unearned income here is about \$37,400 for the year (\$21,312 + \$11,280 + \$4,793 + \$257, less”
- Should read: “Countable unearned income here is \$61,152 for the year (\$21,312 + \$28,800 + \$11,280, less”
- Why: PolicyEngine counts \$21,312 of Social Security, \$28,800 of other survivor benefits and \$11,280 of pension, less \$240 a year. It doesn't count the farm rent or the interest.

**Note on GLM-5.3's answer**

- Published: “all of which are fully countable unearned income for SSI under 20 CFR 416.1121”
- Should read: “although the first two, like the \$28,800 of other survivor benefits, are fully countable unearned income for SSI under 20 CFR 416.1121”
- Why: PolicyEngine counts the Social Security, the pension and the \$28,800 of other survivor benefits for SSI. It doesn't count the farm rent.

- Published: “actual countable unearned income of roughly \$37,400 exceeds”
- Should read: “actual countable unearned income of \$61,152 exceeds”
- Why: The old total left out the head's \$28,800 of other survivor benefits. With them, and without the farm rent and the interest, PolicyEngine's calculation has \$61,152.

## Household 064

### `child1_chip_eligible`

**Note on the question**

- Published: “Every model that answered yes checked only age and income and either ignored this exclusion or wrongly said it did not apply.”
- Should read: “Every model that answered yes either ignored this exclusion or wrongly said or assumed that it did not apply.”
- Why: Some of these models checked more than age and income. One also spoke of citizenship and immigration status, and one argued that the employer coverage was unaffordable.

### `child1_medicaid_eligible`

**Note on the question**

- Published: “The engine puts this 5-person tax unit's MAGI at 3.22 × FPL.”
- Should read: “PolicyEngine puts this 5-person tax unit's MAGI at 2.96 × FPL.”
- Why: PolicyEngine's calculation has MAGI of \$114,421.41. The 2026 poverty guideline for five people is \$38,680.

- Published: “It is also above the \~301%/306% ceiling of the CHIP-funded BadgerCare Plus band, so child1”
- Should read: “It is below the \~301%/306% ceiling of the CHIP-funded BadgerCare Plus band, but that band isn't Medicaid, so child1”
- Why: MAGI of \$114,421.41 is 296 percent of the poverty guideline, which is under 301 percent. The child still has no Medicaid category, because the Medicaid limit is much lower.

- Published: “Most also put household MAGI below that figure, either by deducting the full capital loss (only \$3,000 is allowed), by inflating the household size, or by skipping the income calculation entirely.”
- Should read: “Most also put household MAGI below that figure, usually without giving an amount. One of them counted six people instead of five.”
- Why: None of the seven models that answered yes showed a Medicaid calculation that deducts the full capital loss. One gave a MAGI of \$114,422, and the others that put income below the figure gave no MAGI amount.

**Note on Claude Haiku 4.5's answer**

- Published: “The household is at 3.22 × FPL, which fails even the 300% test the model itself cited.”
- Should read: “The household is at 2.96 × FPL, far above that Medicaid limit.”
- Why: PolicyEngine's calculation has MAGI of \$114,421.41, or 296 percent of the poverty guideline for five people. That is under 300 percent.

**Note on Claude Opus 4.8's answer**

- Published: “It claimed the -\$16,800 farm loss and the -\$18,235 capital loss pull MAGI below 301% FPL, but only \$3,000 of a net capital loss is deductible.”
- Should read: “It said the farm loss, capital losses and other deductions bring MAGI below 301% FPL, without showing the calculation.”
- Why: The model never said it deducted the full \$18,235. Its federal income tax answer limits the capital loss to \$3,000.

- Published: “With the wages, \$19,350 of partnership income and \$20,000 of 401(k) distributions, MAGI stays at 3.22 × FPL. It also used the 301% BadgerCare/CHIP ceiling”
- Should read: “PolicyEngine agrees, with MAGI at 2.96 × FPL. The model's mistake is that it used the 301% BadgerCare/CHIP ceiling”
- Why: PolicyEngine's calculation has MAGI of \$114,421.41, or 296 percent of the poverty guideline for five people. That is under 301 percent.

**Note on Claude Sonnet 4.6's answer**

- Published: “It correctly found household MAGI (\~\$119,845) above 300% FPL for a family of five, then overrode”
- Should read: “It put household MAGI at \~\$119,845, above 300% FPL for a family of five, when PolicyEngine's figure is \$114,421.41, or 296% FPL. It then overrode”
- Why: PolicyEngine's calculation has MAGI of \$114,421.41. The 2026 poverty guideline for five people is \$38,680, and 300 percent of that is \$116,040.

**Note on Claude Sonnet 5's answer**

- Published: “It also treated the full -\$18,235 capital loss as reducing MAGI, although the deduction is capped at \$3,000.”
- Should read: “It also cited the -\$18,235 capital loss as reducing MAGI, without saying that only \$3,000 of it is deductible.”
- Why: The model named the loss but showed no Medicaid calculation, so its answer doesn't show how much it deducted. Its federal income tax answer caps the loss at \$3,000.

- Published: “Correctly computed, income is 3.22 × FPL, above both the \~300% CHIP-funded BadgerCare ceiling and the much lower Medicaid limit for children.”
- Should read: “Correctly computed, income is 2.96 × FPL, below the \~300% CHIP-funded BadgerCare ceiling but above the much lower Medicaid limit for children.”
- Why: PolicyEngine's calculation has MAGI of \$114,421.41, or 296 percent of the poverty guideline for five people.

**Note on DeepSeek V4.1 Flash's answer**

- Published: “without doing any calculation, but household MAGI is 3.22 × FPL. It also applied”
- Should read: “without showing a calculation in this answer. PolicyEngine agrees, with household MAGI at 2.96 × FPL. But the model applied”
- Why: The model did calculate income elsewhere: its federal income tax answer works out an AGI of \$114,422. PolicyEngine's calculation has MAGI of \$114,421.41, or 296 percent of the poverty guideline for five people. That is under 300 percent.

**Note on GPT-6.1 Sol's answer**

- Published: “It also put MAGI below 306%, but the household's MAGI is 3.22 × FPL and fails even that ceiling.”
- Should read: “It put MAGI below 306%, and so does PolicyEngine, at 2.96 × FPL, but that is still far above the Medicaid limit.”
- Why: PolicyEngine's calculation has MAGI of \$114,421.41, or 296 percent of the poverty guideline for five people. That is under 306 percent.

**Note on Grok 4.5's answer**

- Published: “and the engine's 3.22 × FPL MAGI exceeds every child pathway.”
- Should read: “and MAGI of 2.96 × FPL is far above that.”
- Why: PolicyEngine's calculation has MAGI of \$114,421.41, or 296 percent of the poverty guideline for five people. That is over the Medicaid limit but under the 306 percent ceiling.

### `child1_wic_eligible`

**Note on the question**

- Published: “this household's roughly \$98,810 of income for a 5-person unit”
- Should read: “this household's \$117,295 of countable income for a 5-person unit”
- Why: PolicyEngine counts \$117,295 for WIC, the \$97,295 of wages plus \$20,000 of 401(k) distributions. The limit for five people is \$71,558.

**Note on GPT-5.4 mini's answer**

- Published: “this household's \~\$98,810 of income for 5 people”
- Should read: “this household's \$117,295 for 5 people”
- Why: PolicyEngine counts \$117,295 for WIC, the \$97,295 of wages plus \$20,000 of 401(k) distributions. The limit for five people is \$71,558.

### `dependent1_medicare_eligible`

**Note on the question**

- Published: “The five models that answered Yes treated the disability flag as if it meant SSDI receipt.”
- Should read: “The five models that answered Yes treated the disability flag as enough for Medicare.”
- Why: Three of the five never mention SSDI. They say that being disabled is itself what qualifies the person.

**Note on Claude Fable 5's answer**

- Published: “It never checked that SSDI receipt for 24 months is a separate condition.”
- Should read: “It never checked for the separate condition, 24 months of entitlement to Social Security disability benefits.”
- Why: The reference explanation asks for 24 months of entitlement to Social Security disability benefits. The note spoke of receipt.

**Note on GPT-6.1 Sol's answer**

- Published: “The rule requires 24 months of SSDI entitlement, or ALS or ESRD.”
- Should read: “The rule requires 24 months of SSDI entitlement, SSDI with ALS, or qualifying ESRD.”
- Why: In the reference explanation, ALS opens this route only together with Social Security disability benefits.

### `dependent2_chip_eligible`

**Note on the question**

- Published: “Every model that answered yes checked only age and income and either ignored the explicit ESI coverage flag or wrongly assumed that it does not disqualify them.”
- Should read: “Every model that answered yes either ignored the explicit ESI coverage flag or wrongly assumed that it does not disqualify Dependent 2.”
- Why: One of these models went beyond age and income. It argued that the employer coverage doesn't count because its premium is unaffordable.

**Note on Grok 4.7's answer**

- Published: “The model tested only age and the 306% FPL income limit.”
- Should read: “The model checked age, household size, the child Medicaid limit and the 306% FPL CHIP limit.”
- Why: The model speaks of a five-person household with income above the child Medicaid limit and under the CHIP limit.

### `federal_income_tax_before_refundable_credits`

**Note on Gemini 3.7 Flash's answer**

- Published: “on roughly \$66,800 of taxable income, so it left the head's \$19,648 employer-sponsored premium in taxable wages.”
- Should read: “on roughly \$66,800 of taxable income, close to the \$66,017 that would be left with the head's \$19,648 employer-sponsored premium still in taxable wages. But the model's payroll answer takes that premium out, and its federal answer shows no working.”
- Why: The model's payroll tax of \$5,940 is 7.65% of \$97,295 less \$19,648. Its federal answer doesn't say how it treated the premium.

**Note on Gemini 3.8 Flash's answer**

- Published: “on roughly \$64,600 of taxable income, so it never removed the \$19,648 employer-sponsored premium from taxable wages as its scored reading requires.”
- Should read: “on roughly \$64,600 of taxable income, about \$18,200 more than its scored reading leaves. The model's payroll answer takes the \$19,648 employer-sponsored premium out of taxable wages, as that reading does, but its federal answer shows no working.”
- Why: In its payroll answer the model subtracts the \$19,648 from the \$97,295 of wages. Its federal answer doesn't say how it treated the premium.

**Note on Gemini 4 Argon's answer**

- Published: “It deducted half of an SE tax that does not exist, because the \$16,800 farm loss wipes out the \$14,000 of SE earnings.”
- Should read: “It lists a deduction for half of the SE tax, although its own SE tax answer is \$0, because the \$16,800 farm loss wipes out the \$14,000 of SE earnings.”
- Why: The model's own self-employment tax answer is \$0, because its net earnings are below zero. Half of that tax is \$0 too, so the note can't say that it deducted an amount.

**Note on Inkling's answer**

- Published: “Its \$97,723 AGI is \$16,699 below the correct \$114,422, and it took no \$13,899 overtime or \$510 QBI deduction.”
- Should read: “Its \$97,723 AGI is \$16,699 below the correct \$114,422. Its Wisconsin answer adds the \$13,899 overtime deduction back to that AGI, so the model had taken the deduction there, although it belongs after AGI. It left out the \$510 QBI deduction.”
- Why: In its Wisconsin answer the model starts from the same \$97,723 and adds back about \$13,899 for the federal overtime deduction. So it did take that deduction.

**Note on Qwen3.8-Max's answer**

- Published: “It then added a \$12,150 child tax credit to the tax instead of subtracting the \$3,200 of CTC/ODC from \$7,426.04.”
- Should read: “It claimed a \$12,150 child tax credit, yet its \$16,471.63 is higher than its own \$4,564.81 of tax before that credit. The scored reading takes \$3,200 of CTC/ODC off \$7,426.04 of tax.”
- Why: Adding \$12,150 to the model's \$4,564.81 gives \$16,714.81, not the \$16,471.63 it submitted.

### `federal_refundable_credits`

**Note on the question**

- Published: “the \$2,000-per-child CTC first offsets federal income tax”
- Should read: “the \$2,200-per-child CTC first offsets federal income tax”
- Why: The child tax credit for 2026 is \$2,200 per child, not \$2,000.

- Published: “This MFJ household's \~\$98,810 of income (wages”
- Should read: “This MFJ household's income (wages”
- Why: The listed items come to \$116,845, not \$98,810: \$97,295 plus \$20,000 plus \$19,350, less \$16,800 and \$3,000.

- Published: “produces federal income tax before refundable credits far above \$2,000”
- Should read: “produces federal income tax before credits above \$2,200”
- Why: The credit that the tax has to absorb is \$2,200 in 2026, not \$2,000.

- Published: “income is multiples of the MFJ one-child phaseout ceiling”
- Should read: “income is above the credit's limit for joint filers”
- Why: The 2026 limit for joint filers is about \$59,000 with one child and \$70,224 with three. The household's adjusted gross income of \$114,421.41 is less than twice either.

- Published: “Every wrong model reported either the full CTC or the \$1,700 ACTC ceiling as if refundability were automatic rather than conditional on unused credit.”
- Should read: “Three of the four wrong answers were \$2,000, \$1,700 and twice \$1,700, as if refundability were automatic rather than conditional on unused credit. The fourth, \$2,351, has no saved explanation.”
- Why: The four wrong answers are \$1,700, \$2,000, \$2,351 and \$3,400. The last two are neither the full credit nor the \$1,700 ceiling.

**Note on Claude Haiku 4.5's answer**

- Published: “the full \$2,000 CTC for Child 1, skipping”
- Should read: “the full CTC for Child 1, which it put at \$2,000, skipping”
- Why: The child tax credit for 2026 is \$2,200 per child. The \$2,000 is the model's figure.

- Published: “MFJ tax before refundable credits far exceeds \$2,000, so”
- Should read: “MFJ tax before credits exceeds the 2026 credit of \$2,200, so”
- Why: The credit that the tax has to absorb is \$2,200 in 2026, not \$2,000.

- Published: “Its own AGI estimate of \~\$120,610 also double-counted, adding partnership income while ignoring that the capital loss deduction is capped at \$3,000.”
- Should read: “Its own AGI estimate of \~\$120,610 doesn't match the items it listed, which come to \$98,760, and it subtracted the full \$18,235 capital loss although the deduction is capped at \$3,000.”
- Why: The model listed the partnership income once, so nothing is counted twice. \$97,295 less \$16,800 and \$18,235, plus \$19,350 and \$20,000, less \$2,724 and \$126, is \$98,760.

**Note on Claude Opus 4.7's answer**

- Published: “here liability on \~\$98,810 of income absorbs the full \$2,000 for the one under-17 child”
- Should read: “here liability absorbs the full \$2,200 credit for the one under-17 child”
- Why: The child tax credit for 2026 is \$2,200 per child. The \$2,000 is the model's figure. The household's adjusted gross income is \$114,421.41 in PolicyEngine's calculation, not about \$98,810. Its federal income tax before credits is \$7,641.46.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “MFJ tax before refundable credits on \~\$98,810 of income exceeds \$2,000, so”
- Should read: “MFJ tax before credits exceeds the \$2,200 credit, so”
- Why: The child tax credit for 2026 is \$2,200 per child, not \$2,000.

**Note on GLM-5.2's answer**

- Published: “the one under-17 child's \$2,000 CTC”
- Should read: “the one under-17 child's \$2,200 CTC”
- Why: The child tax credit for 2026 is \$2,200 per child, not \$2,000.

- Published: “entirely absorbed by federal income tax liability on \~\$98,810 of income, leaving”
- Should read: “entirely absorbed by federal income tax liability, leaving”
- Why: The household's adjusted gross income is \$114,421.41 in PolicyEngine's calculation, not about \$98,810. Its federal income tax before credits is \$7,641.46.

**Note on GLM-5.3's answer**

- Published: “MFJ tax before refundable credits on \~\$98,810 of income exceeds the \$2,000 CTC generated”
- Should read: “MFJ tax before credits exceeds the \$2,200 CTC generated”
- Why: The child tax credit for 2026 is \$2,200 per child, not \$2,000. The household's adjusted gross income is \$114,421.41 in PolicyEngine's calculation, not about \$98,810. Its federal income tax before credits is \$7,641.46.

**Note on Kimi K2.6's answer**

- Published: “Its \$2,351 exceeds the entire \$2,000 CTC that the household's only under-17 child can generate, so it either credited the 18- or 27-year-old dependents (who produce only the \$500 nonrefundable other-dependent credit) or stacked an EITC on top of a child credit. Both fail: the refundable amount is only”
- Should read: “Its \$2,351 exceeds the entire \$2,200 CTC that the household's only under-17 child can generate, and it has no saved explanation. Its federal income tax answer treated that child's credit as fully nonrefundable, which leaves nothing to refund. The refundable amount is only”
- Why: The model gave no explanation for \$2,351, and its federal income tax answer gives the child credit to the 12-year-old alone. The 2026 credit is \$2,200 per child.

- Published: “MFJ liability on \~\$98,810 of income consumes all \$2,000, while EITC is zero because income is several times the one-child MFJ phaseout ceiling”
- Should read: “MFJ liability consumes all \$2,200, while EITC is zero because income is above the credit's limit for joint filers”
- Why: The 2026 child tax credit is \$2,200. The 2026 EITC limit for joint filers with one child is about \$59,000, and the household's adjusted gross income of \$114,421.41 is about 1.9 times that. The household's adjusted gross income is \$114,421.41 in PolicyEngine's calculation, not about \$98,810. Its federal income tax before credits is \$7,641.46.

### `free_school_meals_eligible`

**Note on the question**

- Published: “counts gross income by source — wages plus taxable retirement distributions — with”
- Should read: “counts gross income by source — wages, partnership income and taxable retirement distributions — with”
- Why: PolicyEngine also counts the head's \$19,350 of partnership or S-corp income for school meals.

- Published: “is \$97,295 in wages plus \$20,000 in taxable 401(k) distributions = \$117,295 against an SPM-unit FPG of \$38,680, a ratio of 3.03,”
- Should read: “is \$97,295 in wages plus \$19,350 in partnership or S-corp income and \$20,000 in taxable 401(k) distributions = \$136,645 against an SPM-unit FPG of \$38,680, a ratio of 3.53,”
- Why: The old sum left out the \$19,350 of partnership or S-corp income. PolicyEngine's calculation has countable income of \$136,645, which is 3.53 times the poverty guideline.

**Note on Claude Opus 4.8's answer**

- Published: “and subtracted the \$16,800 farm loss and the \$18,235 long-term capital loss from wages, but the NSLP test”
- Should read: “and said the farm and capital losses help bring it below the free-meal line, but the NSLP test”
- Why: The model mentioned farm and capital loss adjustments but gave no amounts and showed no subtraction from wages.

- Published: “is \$97,295 in wages plus \$20,000 in taxable 401(k) distributions = \$117,295, which is 3.03 times the”
- Should read: “is \$97,295 in wages plus \$19,350 in partnership or S-corp income and \$20,000 in taxable 401(k) distributions = \$136,645, which is 3.53 times the”
- Why: The old sum left out the \$19,350 of partnership or S-corp income. PolicyEngine's calculation has countable income of \$136,645, which is 3.53 times the poverty guideline.

- Published: “Its 'below 130% of poverty for a household of 6' conclusion is consistent only with netting those losses (and ignoring the retirement distributions) rather than applying the program's gross-income rule.”
- Should read: “Even wages alone, less both losses in full, come to \$62,260. That is still above the free-meal line for the 6 people it counted, about \$57,700, so netting the losses doesn't explain its conclusion.”
- Why: \$97,295 less \$16,800 and \$18,235 is \$62,260. The free-meal line is \$50,284 for five people and about \$57,700 for six.

**Note on GLM-5.3's answer**

- Published: “\$117,295 countable income (\$97,295 wages + \$20,000 taxable 401(k) distributions) against the \$38,680 FPG for a school\_meal\_fpg\_ratio of 3.03”
- Should read: “\$136,645 countable income (\$97,295 wages + \$19,350 partnership or S-corp income + \$20,000 taxable 401(k) distributions) against the \$38,680 FPG for a ratio of 3.53”
- Why: The old sum left out the \$19,350 of partnership or S-corp income. PolicyEngine's calculation has countable income of \$136,645, which is 3.53 times the poverty guideline.

### `payroll_tax`

**Note on the question**

- Published: “inflating the base with non-wage amounts”
- Should read: “reporting more tax than the wages produce without showing a calculation”
- Why: The two models meant here, with \$12,306 and \$8,659, say that they tax wages and show no calculation. Neither names a non-wage amount.

**Note on Claude Haiku 4.5's answer**

- Published: “It then raised the total again to \$12,318.64 with no stated reason.”
- Should read: “It then raised the total again to \$12,318.64, citing a more precise Wisconsin rate and FICA calculations without showing them.”
- Why: The model does give a reason: it says it is adjusting for the precise Wisconsin rate and FICA calculations. It shows no figures for that step.

**Note on GPT-5.4 mini's answer**

- Published: “It therefore applied FICA to about \$63,600 beyond the head's \$97,295 of wages, even though its own explanation says only wages are taxed.”
- Should read: “That is about \$63,600 more than the head's \$97,295 of wages, and its explanation, which speaks only of wages, doesn't account for the difference.”
- Why: The model shows no tax base and no calculation. The \$160,900 is worked back from its answer, so it doesn't show what the model taxed.

### `self_employment_tax`

**Note on the question**

- Published: “is not itself SE earnings — the \$14,000 is the SE-earnings portion carved out of that distributive share, and S-corp and limited-partner shares are excluded under section 1402(a)(13) — so adding the two double-counts the same K-1 income.”
- Should read: “is not itself SE earnings. The prompt lists only the \$14,000 as self-employment partnership income, so the \$19,350 doesn't belong in the base.”
- Why: The prompt doesn't say whether the \$14,000 is part of the \$19,350 or comes on top of it, and the benchmark accepts both readings in this household's other questions.

- Published: “Every wrong model applied 92.35% x 15.3% to a positive base”
- Should read: “Every wrong model taxed a positive base”
- Why: Two of the wrong answers name neither the 92.35% nor the 15.3%, and their amounts, \$1,980.08 and \$2,465, don't match those rates on \$14,000.

**Note on Claude Haiku 4.5's answer**

- Published: “double-counting the same K-1 income and treating non-SE distributive share as SE earnings”
- Should read: “although the prompt lists only the \$14,000 as self-employment partnership income”
- Why: The prompt doesn't say whether the \$14,000 is part of the \$19,350, and the benchmark accepts both readings in this household's other questions. The error is taxing the \$19,350 as self-employment earnings.

**Note on Claude Sonnet 5's answer**

- Published: “on top of the \$14,000 SE partnership portion that is already carved out of it.”
- Should read: “on top of the \$14,000 of self-employment partnership income.”
- Why: The prompt doesn't say whether the \$14,000 is part of the \$19,350, and the benchmark accepts both readings in this household's other questions.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “It applied the 92.35% net-earnings factor and 15.3% rate to the \$14,000 partnership self-employment income in isolation”
- Should read: “It calculated the tax on the \$14,000 of partnership self-employment income in isolation”
- Why: The model named neither rate. The two rates on \$14,000 give \$1,978.14, not its \$1,980.08.

**Note on GPT-5.4 mini's answer**

- Published: “It explicitly restricted the base to the positive \$14,000 partnership self-employment income, deliberately excluding the -\$16,800 farm loss”
- Should read: “It based the tax on the positive partnership self-employment income, which the prompt lists as \$14,000, without mentioning the -\$16,800 farm loss”
- Why: The model's explanation doesn't mention the farm loss or give an amount for the base, so it shows no explicit or deliberate exclusion.

**Note on Kimi K2.6's answer**

- Published: “, not a substantive misapplication of the section 1402 net-earnings rule.”
- Should read: “. In its federal income tax answer, the model did work out self-employment tax: \$1,979 on the \$14,000 alone, without netting the farm loss.”
- Why: The key is missing, but the model's federal income tax answer also gets the self-employment tax wrong: it taxes the \$14,000 and leaves out the farm loss.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “\$19,350 + \$14,000, double-counting the K-1 partnership income: the \$14,000 self-employment partnership figure is the SE-earnings portion carved out of the \$19,350 distributive share, and the S-corp and limited-partner components of that share are excluded from net earnings under section 1402(a)(13).”
- Should read: “\$19,350 + \$14,000. The prompt lists only the \$14,000 as self-employment partnership income, so the \$19,350 doesn't belong in the base.”
- Why: The prompt doesn't say whether the \$14,000 is part of the \$19,350, and the benchmark accepts both readings in this household's other questions.

**Note on Qwen3.7-Max's answer**

- Published: “It reached the correct result three separate times”
- Should read: “It reached the correct result repeatedly”
- Why: The model's explanation states a self-employment tax of \$0 six times, not three.

### `ssi`

**Note on the question**

- Published: “For each of these models, the best-fitting combination of readings across all its answers was the no-SSI reading, so each was scored against \$0.”
- Should read: “All 12 wrong answers were scored against \$0, under a reading without SSI. For 11 of these models, a reading that pays SSI matches just as many of their answers.”
- Why: Counted over all of a model's answers, a reading without SSI and one that pays it match equally many for 11 of the 12 models. The no-SSI reading fits better for only one of them.

- Published: “Wisconsin's supplement rises from \$83.78 to \$92.16 in May, giving \$13,000.40.”
- Should read: “Wisconsin's supplement rises from \$83.78 to \$92.16 in May. With it, the year comes to \$13,000.40 at the full federal rate and \$9,024.44 at the reduced one.”
- Why: The supplement is \$1,072.40 for the year. Added to \$11,928 it gives \$13,000.40, and added to the \$7,952.04 in the sentence before it gives \$9,024.44.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “(the group at \$4,600–\$4,620 that starts from \$114,422)”
- Should read: “(for example, the five answers of \$4,600 to \$4,620 that start from \$114,422)”
- Why: Five of the answers between \$4,600 and \$4,620 name \$114,422 as their starting income, and the others there don't. Models with other amounts skipped the premium subtraction too.

**Note on Claude Fable 5.2's answer**

- Published: “It counted the \$14,000 SE partnership income on top of the \$19,350, so its federal AGI was \$129,408.”
- Should read: “It left the \$16,800 farm loss out of its federal AGI, which came to \$129,408.”
- Why: The model's federal answer counts \$19,350 of partnership income and says that the farm loss is assumed not to reduce income. The \$14,000 isn't in its sum.

**Note on Grok Build 0.1's answer**

- Published: “and skipped the five \$700 exemptions and the \$2,340 premium subtraction.”
- Should read: “and skipped the five \$700 exemptions. Of the \$2,340 of premiums paid with taxed money, its AGI already left out the head's \$1,560, but the model never subtracted dependent 1's \$780.”
- Why: To reach \$106,225 the model takes \$21,208 of premiums out of wages. That is the \$19,648 employer-sponsored premium plus the head's \$1,560.

**Note on Inkling's answer**

- Published: “that is below-the-line and never reduced AGI,”
- Should read: “that is below-the-line and should not have reduced its AGI in the first place,”
- Why: The model says it adds the overtime deduction back to its \$97,723 AGI, so in its own calculation the deduction had reduced AGI.

### `state_refundable_credits`

**Note on the question**

- Published: “Wisconsin's refundable individual income tax credits are the Homestead Credit”
- Should read: “Wisconsin's refundable individual income tax credits include the Homestead Credit”
- Why: The four credits aren't a complete list. Wisconsin has other refundable credits, such as the refundable part of its research credit.

**Note on Claude Opus 4.7's answer**

- Published: “enumerated every Wisconsin refundable credit”
- Should read: “went through four Wisconsin refundable credits”
- Why: The four credits aren't a complete list. Wisconsin has other refundable credits, such as the refundable part of its research credit.

**Note on GLM-5.3's answer**

- Published: “the Farmland Preservation Credit requires an unlisted farmland preservation agreement.”
- Should read: “the Farmland Preservation Credit requires a farmland preservation agreement or certified zoning, neither of which is listed.”
- Why: An agreement isn't the only way to qualify. The note on the question also names certified zoning.

## Household 066

### `head_medicaid_eligible`

**Note on the question**

- Published: “Most models said No because they treated current coverage as a bar,”
- Should read: “Ten of the 62 models said No, and seven of those treated current coverage as a bar,”
- Why: Only 10 of the 62 models said No. The other three of those ten gave none of the listed reasons.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “The model said the head fits no coverage category, missing that”
- Should read: “The model said the head isn't in a mandatory coverage category and isn't eligible by income or household status, missing that”
- Why: The model ruled out only a "mandatory coverage category". It said separately that income and household status don't make the head eligible.

### `snap`

**Note on the question**

- Published: “Two mistakes account for 28 of the 34 wrong answers: 10 models applied an asset limit”
- Should read: “Two mistakes account for 27 of the 34 wrong answers: 9 models applied an asset limit”
- Why: A tenth model only named the household's assets as one possible reason for paying nothing. It applied no limit.

**Note on Claude Sonnet 4.6's answer**

- Published: “Virginia has no broad-based categorical eligibility and applied”
- Should read: “Virginia has no broad-based categorical eligibility that would waive the asset test, and it applied”
- Why: The model said that Virginia has such eligibility, but only for households that receive TANF or SSI.

**Note on GPT-5.4 nano's answer**

- Published: “The model admitted SNAP was available at this income”
- Should read: “The model said SNAP would typically be possible at this income”
- Why: The model said that SNAP would typically be possible. It didn't say that this household could get it.

**Note on Grok 4.3's answer**

- Published: “The model denied SNAP over the \$14,000 balance and the household's other health coverage.”
- Should read: “The model denied SNAP over the \$14,000 balance and also noted other coverage.”
- Why: The model says that the assets exceed a typical limit. It only notes the other coverage and doesn't call it a reason.

### `state_refundable_credits`

**Note on the question**

- Published: “27 missed the refundable credit entirely:”
- Should read: “27 answered \$0:”
- Why: Some of the models that answered \$0 did name Virginia's refundable credit. They then put its amount at zero.

**Note on Qwen3.7-Max's answer**

- Published: “The model asserted that Virginia's EITC needs tax liability and is not refundable for childless filers in 2026.”
- Should read: “The model said that Virginia's EITC requires tax liability or specific eligibility, and that in 2026 it pays nothing beyond the tax owed at this income without qualifying children.”
- Why: The model wrote tax liability or specific eligibility, and it limited its claim to this income level. It didn't speak of childless filers in general.

## Household 067

### `dependent1_medicaid_eligible`

**Note on the question**

- Published: “The wrong answer comes from adding the parents' income to dependent 1's.”
- Should read: “The wrong answer comes from counting the couple's income as dependent 1's household income.”
- Why: The model used about \$87,000, which is the couple's income alone. Adding dependent 1's \$10,800 would have made it \$98,102.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “The model added the couple's roughly \$87K to dependent 1's income and treated all three as one Medicaid household.”
- Should read: “The model treated all three as one Medicaid household with the couple's roughly \$87K of income.”
- Why: The model's figure of roughly \$87K is the couple's \$87,302 alone. It didn't add dependent 1's \$10,800.

### `federal_income_tax_before_refundable_credits`

**Note on Claude Sonnet 4.6's answer**

- Published: “It projected the standard deduction from pre-OBBBA 2025 figures and got \$30,000 instead of \$32,200,”
- Should read: “It projected the standard deduction from \$29,200, which it took for the 2025 amount, and got \$30,000 instead of \$32,200,”
- Why: The model starts from \$29,200 and calls it the 2025 deduction. The 2025 joint deduction was \$30,000 before OBBBA and \$31,500 after it.

**Note on Grok 4.7's answer**

- Published: “OBBBA permanently kept the \$32,200 standard deduction and 10%/12% brackets, giving \$6,116.24.”
- Should read: “OBBBA made the TCJA structure permanent, so 2026 has a \$32,200 joint standard deduction and 10%/12% brackets, which give \$6,116.24.”
- Why: The \$32,200 is the amount for 2026, adjusted for inflation. It isn't a permanent amount: 2025 had \$31,500.

### `payroll_tax`

**Note on the question**

- Published: “The models went wrong by adding wages for the spouse, putting non-wage income into the tax base, or making rounding and arithmetic errors in the simple 7.65% calculation.”
- Should read: “Two models added wages for the spouse, one said the tax covers pension and disability income "where applicable", and three worked from the head's wages alone but gave a wrong total.”
- Why: No model shows that it taxed a pension or disability amount. One only says that such income is covered "where applicable", and another gives a wrong total without any calculation.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “The model said payroll tax applies to pension and disability income, which is wrong.”
- Should read: “The model said payroll tax covers pension and disability income "where applicable", but neither is subject to it.”
- Why: The model limited its statement with the words "where applicable", which the note left out.

- Published: “which equals 7.65% of roughly \$11,500 of non-wage income added to the head's \$82,360.”
- Should read: “which is 7.65% of about \$11,535. That matches neither of the two amounts nor their sum, and the model doesn't say how it got there.”
- Why: The household has no non-wage income of about \$11,500. The pension is \$4,942, the disability benefits are \$10,800, and together they are \$15,742.

**Note on GPT-5.4 mini's answer**

- Published: “of wages, which shows an arithmetic error in combining the Social Security and Medicare pieces.”
- Should read: “of wages, and the model doesn't say how it got there.”
- Why: The model gives no amount for either tax and no addition, so its words don't show which step went wrong.

### `ssi`

**Note on GPT-5.5's answer**

- Published: “That matches the reading where dependent 1 meets SSI's medical standard.”
- Should read: “That matches the reading where dependent 1 meets SSI's medical standard and pays a share of the food and shelter.”
- Why: Meeting the medical standard isn't enough for \$1,368. If the others provide the food and shelter, the federal rate is a third lower and the disability benefits leave no SSI.

- Published: “But its full set of answers scores best under the reading where dependent 1's disability falls short of that standard, which makes SSI \$0.”
- Should read: “But it was scored on another reading, which matches just as many of its answers: dependent 1's disability falls short of that standard, which makes SSI \$0.”
- Why: Both readings match its federal tax of \$5,616.24. The one without SSI also matches its Medicaid answer, and the one with SSI matches its \$1,368 instead, so the two are level.

### `state_income_tax_before_refundable_credits`

**Note on Claude Fable 5's answer**

- Published: “It also used a rate of about 2.9% and then cut the result to \$2,295 with no stated basis.”
- Should read: “It also used a rate of about 2.9% and then cut the result to \$2,295, citing a scheduled rate reduction and minor deductions without showing the sum.”
- Why: The model does name a basis: a rate reduction to about 2.85% to 2.9% and minor deductions. Even 2.85% of its \$83,802 is \$2,388, and it doesn't say what the deductions were.

**Note on Ergo 1.0's answer**

- Published: “It took \$6,000 of exemptions, including dependent and extra child exemptions for dependent 1.”
- Should read: “It took \$6,000 of personal and dependent exemptions without saying how they add up.”
- Why: The model gives only the \$6,000 total for personal and dependent exemptions. It doesn't mention an extra child exemption.

## Household 068

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “taxed \$67,750 of the educational assistance as employer §127 wages.”
- Should read: “taxed \$67,750 of the educational assistance as employer aid above the §127 limit.”
- Why: Some of these models worked out payroll tax on the \$34,084 of wages alone, so they didn't treat the \$67,750 as wages throughout.

- Published: “A third group reported \$0, in most cases by subtracting a refundable EITC or by wrongly saying the income was below the standard deduction.”
- Should read: “A third group of six models reported \$0. Two of them used a refundable EITC to get there, and two others wrongly said no tax was left after the standard deduction.”
- Why: Of the six answers of \$0, two rest on the EITC and two on the standard deduction. One of the others worked out a positive tax first, and one shows no calculation.

**Note on Claude Opus 4.8's answer**

- Published: “taxed the \$67,750 excess as wages”
- Should read: “taxed the \$67,750 excess as income”
- Why: The model calls the excess taxable income. Its payroll tax answer counts only the \$34,084 as wages.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “although a childless single filer qualifies for none”
- Should read: “although this household qualifies for none”
- Why: A childless single filer can qualify for a nonrefundable credit, such as the one for retirement savings. This household lists nothing that would earn one.

### `payroll_tax`

**Note on Claude Haiku 4.5's answer**

- Published: “'Maryland state payroll tax' calculated from Maryland's progressive rate schedule.”
- Should read: “'Maryland state payroll tax', which it said came from Maryland's progressive rates.”
- Why: The model says it used Maryland's rates, but those rates give far more than \$20.15 on \$34,084 of wages.

- Published: “That is state income tax, not a payroll tax, and”
- Should read: “Those rates are for income tax, not payroll tax, and”
- Why: The \$20.15 isn't Maryland's income tax on these wages, which is \$1,252.99 in the scored reading. Only the rates the model named belong to that tax.

### `state_income_tax_before_refundable_credits`

**Note on Claude Fable 5.1's answer**

- Published: “Applied Maryland's 2025 flat standard deduction of \$3,350 to tax year 2026 instead of the inflation-indexed 2026 amount of \$3,400 in Maryland's 2026 withholding guide.”
- Should read: “Took a standard deduction of 20% of income, capped at \$3,350, instead of the flat 2026 amount of \$3,400 in Maryland's 2026 withholding guide.”
- Why: The model describes its deduction as 20% capped at \$3,350, not as a flat amount.

**Note on Claude Haiku 4.5's answer**

- Published: “Even its own figures (\$25,695 AGI minus a \$3,900 deduction and the \$3,200 exemption) leave about \$18,595 taxable at rates starting from the first dollar.”
- Should read: “Even its own figures (\$25,695 AGI minus a \$3,900 deduction) leave \$21,795, or \$18,595 after the \$3,200 exemption, taxable at rates starting from the first dollar.”
- Why: The model names the \$25,695 and the \$3,900 but never mentions an exemption.

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “left out the \$3,200 personal exemption entirely”
- Should read: “left out the personal exemption entirely”
- Why: The exemption is \$3,200 in the scored reading, but only \$1,600 at the \$101,834 of income that the model used.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “although county tax belongs in the separate local output”
- Should read: “although the question excludes local income taxes”
- Why: The separate local output covers only New York City, Philadelphia, Kansas City and St. Louis, so Maryland county tax doesn't belong there either.

**Note on Gemini 3.7 Flash's answer**

- Published: “Its \$4,786 means it taxed the \$73,000 of educational assistance, putting AGI above \$100,000 and into the 5% bracket.”
- Should read: “Its \$4,786 is what Maryland's rate schedule gives on \$101,770 of taxable income. That suggests it taxed most or all of the \$73,000 of educational assistance.”
- Why: The model shows no calculation, so how much of the assistance it taxed isn't known. The 5% rate depends on taxable income, not on AGI.

**Note on Gemini 4 Argon's answer**

- Published: “into this output, adding about \$665 of county tax.”
- Should read: “into this output, without saying how much of it was county tax.”
- Why: The model gives only the total of \$1,920.38. That total also fits \$1,286.24 of state tax plus \$634.14 of county tax.

**Note on Gemini Carbon's answer**

- Published: “which belongs in the separate local output”
- Should read: “although the question excludes local income taxes”
- Why: The separate local output covers only New York City, Philadelphia, Kansas City and St. Louis, so Maryland county tax doesn't belong there either.

## Household 070

### `federal_income_tax_before_refundable_credits`

**Note on Claude Sonnet 4.6's answer**

- Published: “It projected a \$15,700 standard deduction from inflation”
- Should read: “It settled on a projected \$15,700 standard deduction”
- Why: The model's own inflation estimates were \$15,350 and \$15,450. It took the \$15,700 from what it calls the most widely cited projection.

**Note on Claude Sonnet 5's answer**

- Published: “then subtracted about \$843 as a Saver's Credit.”
- Should read: “then gave \$1,329 as the tax after a Saver's Credit 'if eligible', without working out the credit.”
- Why: The model never names a credit of \$843. It says both that it subtracts no additional nonrefundable credits and that \$1,329 is the tax after the Saver's Credit if eligible.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “It used the 2025 \$15,000 standard deduction and 2024 \$11,600 bracket”
- Should read: “It used a \$15,000 standard deduction and the 2024 \$11,600 bracket”
- Why: The model offers \$15,000 as its approximation for 2026. Other notes on this question give the 2025 deduction as \$15,750.

**Note on Gemini 3.7 Flash's answer**

- Published: “OBBBA made the \$16,100 standard deduction and 10%/12% brackets permanent, which gives”
- Should read: “OBBBA made the TCJA structure permanent, so the 2026 figures are a \$16,100 standard deduction and 10%/12% brackets. That gives”
- Why: The \$16,100 is the standard deduction for 2026. It was \$15,750 for 2025, so the amount itself isn't permanent.

**Note on Gemini 3.8 Flash's answer**

- Published: “OBBBA made the TCJA parameters permanent: a \$16,100 standard deduction”
- Should read: “OBBBA made the TCJA structure permanent, so the 2026 figures are a \$16,100 standard deduction”
- Why: The \$16,100 and the \$12,400 are the amounts for 2026. They were \$15,750 and \$11,925 for 2025, so the amounts themselves aren't permanent.

**Note on Grok 4.6's answer**

- Published: “Under OBBBA's permanent \$16,100 standard deduction and 12% bracket, taxable income”
- Should read: “Under OBBBA's permanent rules, with the 2026 standard deduction of \$16,100 and a 12% second bracket, taxable income”
- Why: The \$16,100 is the standard deduction for 2026. It was \$15,750 for 2025, so the amount itself isn't permanent.

**Note on Qwen3.7-Max's answer**

- Published: “used the 2025 \$15,750 standard deduction and \$12,150 bracket.”
- Should read: “used the 2025 standard deduction of \$15,750 and a 10% bracket ending at \$12,150 instead of \$12,400.”
- Why: The 10% bracket ended at \$11,925 in 2025, so \$12,150 isn't the 2025 amount. The model gives it as its figure for 2026.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Illinois tax is 4.95% of federal AGI (\$36,270, or \$35,970 if the \$300 premium was paid pre-tax) minus a single 2026 personal exemption of \$2,925.”
- Should read: “Illinois takes a single 2026 personal exemption of \$2,925 off federal AGI (\$36,270, or \$35,970 if the \$300 premium was paid pre-tax) and taxes the rest at 4.95%.”
- Why: The exemption comes off income before the rate applies: \$36,270 minus \$2,925 is \$33,345, and 4.95% of that is \$1,650.58. The old wording could be read as taking \$2,925 off the tax.

- Published: “That small exemption difference is what separates their answers from \$1,650.58 (or \$1,635.73).”
- Should read: “For 16 of them, apart from rounding, that small exemption difference is all that separates their answers from \$1,650.58 (or \$1,635.73).”
- Why: Three models with the right AGI and an earlier exemption then submitted a different amount from the one they had worked out: \$1,659.83, \$1,699 and \$1,726.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “That corresponds to an exemption of only about \$2,270 off \$36,270, instead of the 2026 Illinois exemption of \$2,925.”
- Should read: “That is \$655 more than the scored base, which is \$36,270 minus the 2026 Illinois exemption of \$2,925. The model doesn't show which income or exemption it used.”
- Why: The model's federal answer puts AGI at \$36,615, not \$36,270, so the gap to \$34,000 would be \$2,615. Its Illinois answer names neither the income nor the exemption.

**Note on Grok 4.3's answer**

- Published: “That means it did not fully apply the traditional 401(k)/IRA and student loan reductions to AGI and the \$2,925 exemption.”
- Should read: “That suggests it didn't take off all of the traditional 401(k)/IRA and student loan reductions and the \$2,925 exemption, but it shows no calculation.”
- Why: The model says only that it applied 4.95% to taxable income after exemptions. Its answer alone can't show which step went wrong.

### `state_refundable_credits`

**Note on the question**

- Published: “so expanding the eligible age range does not create a credit when the federal EITC amount is zero.”
- Should read: “and the state's wider age range doesn't raise the income limit.”
- Why: The old sentence could be read as saying the wider age range never creates a credit, even for filers whose age alone rules out the federal one. This filer is 57, inside the federal age range, and gets no credit because of income.

## Household 071

### `head_medicaid_eligible`

**Note on Claude Haiku 4.5's answer**

- Published: “and simultaneously treated \$62,291 as below a resource limit it described as \$15,900, reversing both comparisons.”
- Should read: “and \$62,291 of assets below a resource limit it put at "typically \$15,900 or higher". It named no limit high enough for either amount.”
- Why: The model called the resource limit "typically \$15,900 or higher depending on the program pathway". The note had left out "or higher".

### `state_refundable_credits`

**Note on the question**

- Published: “This retired head has no earnings,”
- Should read: “This 76-year-old head has no earnings,”
- Why: The question doesn't say that the head is retired. It lists 20 hours of work a week.

## Household 072

### `snap`

**Note on the question**

- Published: “That is far above the gross income limit for a two-person household in Michigan in 2026, so PolicyEngine finds the household ineligible and the benefit is \$0.”
- Should read: “A household with a member aged 60 or older doesn't have to meet the gross income limit, but it does have to pass the net income and asset tests. PolicyEngine finds that this one fails both, with net income of \$2,418 a month and \$149,400 in the bank, so the benefit is \$0.”
- Why: PolicyEngine's calculation passes this household on gross income and fails it on net income and assets. Its net income of \$2,418 a month is above the poverty guideline for two people, about \$1,800 a month, which is the limit.

- Published: “The model applied no gross income test at all. It went straight to a net-income calculation, used a medical deduction”
- Should read: “The model was right to apply no gross income test. But its net-income calculation used a medical deduction”
- Why: SNAP's gross income limit doesn't apply to a household with a member aged 60 or older, and here both are. PolicyEngine's calculation passes the household on that test.

**Note on DeepSeek V4.1 Flash's answer**

- Published: “The model treated the elderly household as exempt from any income screen and never compared its \$73,974 gross income with Michigan's two-person gross income limit, which the household far exceeds, so SNAP is \$0. It also reached”
- Should read: “The model treated the elderly household as exempt from any income screen. Such a household is exempt only from the gross income limit. It still has to pass the net income and asset tests, and this one fails both, with net income of \$2,418 a month and \$149,400 in the bank, so SNAP is \$0. The model also reached”
- Why: PolicyEngine's calculation passes this household on gross income, because both members are over 60. It fails the household on net income, \$2,418 a month, and on its \$149,400 of assets.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Every model instead applied only personal exemptions,”
- Should read: “Most of the 20 wrong answers instead applied only personal exemptions,”
- Why: Of the 62 models, 42 answered correctly, so this wasn't every model. One of the wrong answers, \$850, is exactly 4.25% of \$20,000 with no exemptions taken off.

- Published: “One model found the \$40,000 deduction but cut it by Social Security benefits, and no such reduction exists.”
- Should read: “One wrong answer found the \$40,000 deduction but cut it by all \$34,608 of Social Security benefits, and no such reduction exists.”
- Why: Two models that answered correctly also described a cut for Social Security, but only for the small amount that Michigan subtracts. The wrong answer took off the full \$34,608.

**Note on Claude Sonnet 5.5's answer**

- Published: “It subtracted only about \$11,600 of personal exemptions and taxed \$8,400 at 4.25%.”
- Should read: “From the \$20,166 base it subtracted only \$166 of dividends and interest and about \$11,600 of personal exemptions, and it taxed the remaining \$8,400 at 4.25%.”
- Why: The model says that it also subtracted interest and dividends. Without that, \$20,166 less \$11,600 would leave \$8,566, not \$8,400.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “That means it taxed exempt income (Social Security and/or veterans benefits) on top of the \$20,166 of wages, dividends and interest.”
- Should read: “That is nearly twice the \$20,166 of wages, dividends and interest, and the model didn't explain the difference.”
- Why: The model gave only the tax rate and its answer. It never said that it taxed Social Security or veterans benefits.

## Household 073

### `head_medicaid_eligible`

**Note on the question**

- Published: “Six models wrongly left untaxed SSDI out of MAGI or simply called the income 'low'.”
- Should read: “Three models wrongly left untaxed SSDI out of MAGI, two simply called the income 'low', and one pointed only to the lack of earnings.”
- Why: Five models left out the disability benefit or called the income low. A sixth said only that the head has no wages or self-employment income.

- Published: “One treated SSDI receipt on its own as a disability route into Medicaid.”
- Should read: “One claimed a disability route into Medicaid from SSDI receipt and \$3,600 of assets.”
- Why: The model didn't rely on the disability benefit alone. It also said that \$3,600 of assets falls under the asset limits.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “MAGI is therefore \$25,754, or 1.60 times FPL, not \$3,108, which is above the 138% FPL expansion limit it cited.”
- Should read: “MAGI is therefore not \$3,108 but \$25,754, or 1.60 times FPL, which is above the 138% FPL expansion limit the model cited.”
- Why: The old sentence could be read as saying that \$3,108 is above the limit. The amount above it is \$25,754.

### `snap`

**Note on Claude Haiku 4.5's answer**

- Published: “its \$3,600 in assets is far below Michigan's \$15,000 BBCE asset limit”
- Should read: “its \$3,600 in assets doesn't rule it out”
- Why: The reference explanation finds this household eligible and names no \$15,000 asset limit.

**Note on Claude Haiku 5.5's answer**

- Published: “Its \$0 answer means it did not treat the household as categorically eligible under Michigan's 200% FPL BBCE and did not apply the minimum-benefit floor.”
- Should read: “It returned \$0 after the standard and medical deductions and left out the minimum benefit, which this household gets because it is categorically eligible under Michigan's 200% FPL BBCE.”
- Why: The model doesn't say whether it treated the household as categorically eligible. Leaving out the minimum benefit is enough to give \$0.

**Note on Claude Opus 4.7's answer**

- Published: “then subtracted that annual total as a monthly medical deduction”
- Should read: “then subtracted that annual total, less \$35, as a monthly medical deduction”
- Why: The model took \$35 off the \$5,200 and subtracted \$5,165.

**Note on Claude Sonnet 4.6's answer**

- Published: “It used the 130% FPL gross test and then the 100% FPL net test”
- Should read: “It cited the 130% FPL gross limit, noted that disabled households are exempt from that test, and ruled the household out on the 100% FPL net test”
- Why: The model says that households with a disabled member are exempt from the gross income test. It rejects the household on net income.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “but that did not change the result”
- Should read: “but the minimum benefit applies with or without it”
- Why: Without the \$5,789 premium the model's net income would be about \$1,738 a month, above the poverty-line limit it used, so the premium did matter to its own calculation.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “the \$3,600 in assets is far below Michigan's \$15,000 BBCE asset limit”
- Should read: “the \$3,600 in assets doesn't rule the household out”
- Why: The reference explanation finds this household eligible and names no \$15,000 asset limit.

**Note on Gemini Carbon's answer**

- Published: “It computed a net of about \$1,740”
- Should read: “It put monthly net income above \$1,740”
- Why: The model says net monthly income is above \$1,740 and gives no exact figure.

**Note on GPT-6 Sol's answer**

- Published: “It set SNAP to zero because no shelter costs are listed and the formula benefit is negative.”
- Should read: “It cited income of about \$2,146 a month and no listed shelter costs, and said SNAP comes to zero.”
- Why: The model never says that the formula gives a negative amount.

**Note on Grok 4.5's answer**

- Published: “It recognized eligibility but”
- Should read: “It recognized the disability but”
- Why: The model says the household is disabled and faces a net-income test. It never says that the household is eligible.

**Note on Inkling's answer**

- Published: “It applied the minimum benefit correctly but used \$23 a month”
- Should read: “It reached the minimum benefit by comparing net income with 30% of the maximum, when the test compares 30% of net income with the maximum. It used \$23 a month”
- Why: The model compared its net income of \$1,053 with 30 percent of \$298. The benefit formula compares 30 percent of net income, about \$316, with \$298.

**Note on Muse Spark 1.3's answer**

- Published: “Michigan's BBCE asset limit is \$15,000, and”
- Should read: “The benchmark finds the household eligible with those assets, and”
- Why: The reference explanation finds this household eligible and names no \$15,000 asset limit.

**Note on Qwen3.8-Max's answer**

- Published: “\$3,600 is far below Michigan's \$15,000 BBCE asset limit and also below the \$4,500 limit for disabled households”
- Should read: “\$3,600 is below the \$4,500 limit for disabled households”
- Why: The reference explanation finds this household eligible and names no \$15,000 asset limit.

### `state_refundable_credits`

**Note on the question**

- Published: “Every model stopped at \$0 for one of two reasons: it never computed the Home Heating Credit (only the EITC or the homestead property-tax credit, or it wrongly required heating costs), or it compared 3.5% of the gross \$25,754 against a one-exemption allowance, missing both the disability exemption and the subtraction of the health premium.”
- Should read: “All 62 models answered \$0. Forty-four of them don't mention the Home Heating Credit. Of the 18 that do, 11 say household resources or income are too high for it, and the other seven say that facts it would need aren't listed.”
- Why: A model that turned the credit down for lack of rent fits neither of the note's two reasons. Eight of the 11 models that call resources or income too high don't say how many exemptions they counted.

**Note on Claude Fable 5.1's answer**

- Published: “It tested the Home Heating Credit with one exemption and gross resources of \$25,754.”
- Should read: “It tested the Home Heating Credit with gross resources of \$25,754.”
- Why: The model doesn't say how many exemptions it counted. Resources of \$25,754 are too high even with two.

- Published: “It missed the second exemption for the SSDI-evidenced disability (\$815 allowance) and the \$2,600 health-premium subtraction that brings household resources to \$23,154, which yields”
- Should read: “It missed the \$2,600 health-premium subtraction that brings household resources to \$23,154. With a second exemption for the SSDI-evidenced disability (\$815 allowance), that yields”
- Why: The model doesn't say how many exemptions it counted, so its answer doesn't show that it missed the second one.

**Note on Claude Fable 5.2's answer**

- Published: “It compared 3.5% of \$25,754 against a one-exemption allowance.”
- Should read: “It compared 3.5% of \$25,754 with the Home Heating Credit allowance.”
- Why: The model doesn't say how many exemptions its allowance covers. 3.5 percent of \$25,754 is \$901.39, which is more than the \$815 for two.

**Note on Claude Haiku 5.5's answer**

- Published: “Its \$0 shows it never computed Michigan's refundable Home Heating Credit.”
- Should read: “It said no Michigan refundable credit applies and didn't mention the Home Heating Credit.”
- Why: The model shows no calculation, and an answer of \$0 doesn't show that it skipped one. Other models tested the credit and also got \$0.

**Note on Claude Opus 5.6's answer**

- Published: “It ruled resources too high for the Home Heating Credit because it used one exemption and did not net out the \$2,600 health premium.”
- Should read: “It said household resources are too high for the Home Heating Credit, but the \$2,600 health premium comes off them.”
- Why: The model gives neither a resource amount nor a number of exemptions.

**Note on Claude Sonnet 5's answer**

- Published: “dismissed the Home Heating Credit for lack of heating-cost information”
- Should read: “dismissed the Home Heating Credit because no information for it was provided”
- Why: The model says no home heating credit information was provided. It doesn't name heating costs.

**Note on Claude Sonnet 5.6's answer**

- Published: “It found resources too high for the standard Home Heating Credit because it counted one exemption and ignored the \$2,600 health-premium subtraction.”
- Should read: “It said household resources are too high for the standard Home Heating Credit, but the \$2,600 health premium comes off them.”
- Why: The model gives neither a resource amount nor a number of exemptions.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “Its bare \$0 shows the Home Heating Credit was never computed.”
- Should read: “It gave \$0 without a reason and didn't mention the Home Heating Credit.”
- Why: The model shows no calculation, and an answer of \$0 doesn't show that it skipped one. Other models tested the credit and also got \$0.

**Note on Gemini Neon's answer**

- Published: “using gross resources of \$25,754 and a one-exemption limit”
- Should read: “using gross resources of \$25,754”
- Why: The model doesn't say how many exemptions its limit covers. Resources of \$25,754 are too high even with two.

**Note on Gemini Helium's answer**

- Published: “It counted one exemption, kept resources at the gross \$25,754, and cited”
- Should read: “It kept resources at the gross \$25,754 and cited”
- Why: The model doesn't say how many exemptions it counted. Resources of \$25,754 are too high even with two.

**Note on GLM-5.2's answer**

- Published: “which yields \$2.77 from an \$815 two-exemption allowance less 3.5% of \$23,154.”
- Should read: “which yields 60% × (\$815 two-exemption allowance − 3.5% × \$23,154) = \$2.77.”
- Why: \$815 less 3.5 percent of \$23,154 is \$4.61. The credit is 60 percent of that, or \$2.77.

**Note on GLM-5.3's answer**

- Published: “It linked refundable credits to the zero income tax liability”
- Should read: “It reported zero income tax liability and no refundable credits”
- Why: The model states both points. It doesn't say that one follows from the other.

**Note on GPT-5.5's answer**

- Published: “It required rent or property-tax inputs”
- Should read: “It said no rent, property taxes or other refundable-credit inputs are listed”
- Why: The model names rent and property taxes among several possible inputs. It doesn't say that a credit needs one of those two.

**Note on GPT-6 Astra's answer**

- Published: “It found income above the Home Heating Credit limit because it used one exemption and no premium subtraction.”
- Should read: “It said income exceeds the Home Heating Credit limit, without showing figures.”
- Why: The model gives neither an income amount nor a number of exemptions for this credit.

**Note on GPT-6.1 Sol's answer**

- Published: “It judged resources above the Home Heating Credit allowance using one exemption and gross income.”
- Should read: “It said household resources exceed the Home Heating Credit allowance, without showing figures.”
- Why: The model gives neither a resource amount nor a number of exemptions.

**Note on Grok 4.6's answer**

- Published: “It required property tax or rent as a credit base”
- Should read: “It said no property tax, rent or other credit base is listed”
- Why: The model also allows for other credit bases. It doesn't say that a credit needs property tax or rent.

**Note on Muse Spark 1.3's answer**

- Published: “which pays \$2.77 from an \$815 two-exemption allowance less 3.5% of \$23,154.”
- Should read: “which pays 60% × (\$815 two-exemption allowance − 3.5% × \$23,154) = \$2.77.”
- Why: \$815 less 3.5 percent of \$23,154 is \$4.61. The credit is 60 percent of that, or \$2.77.

## Household 074

### `head_medicaid_eligible`

**Note on the question**

- Published: “alongside the \$384 taxable IRA distribution, producing 2.13 x FPL — roughly 213% of poverty”
- Should read: “alongside the \$384 taxable IRA distribution and the \$3,026 state and local tax refund, producing 2.32 x FPL, roughly 232% of poverty”
- Why: PolicyEngine's calculation has MAGI of \$37,049.59, which includes the \$3,026 state and local tax refund. That is 2.32 times the poverty guideline for one person, \$15,960.

- Published: “four dropped SSDI entirely as "non-taxable," one halved it using the §86 provisional-income 50% factor, and one asserted a disability pathway.”
- Should read: “three counted only taxable income, one counted half of the SSDI, one claimed a disability pathway and said that SSDI is largely excluded, and one called countable income "very low" without saying why.”
- Why: Only one model said outright that it left out the disability benefit because it's untaxed. Two others counted taxable income only, and one called the income very low without an explanation.

**Note on Claude Opus 4.8's answer**

- Published: “in MAGI and then computed the opposite, summing only the \$384 taxable IRA distribution plus a "taxable portion" of Social Security — applying the §86 provisional-income taxability test instead of the §36B(d)(2)(B) MAGI definition, which adds back”
- Should read: “in MAGI, but then counted only the \$384 taxable IRA distribution and the "taxable portion of Social Security and pension". That isn't the §36B(d)(2)(B) MAGI definition, which adds back”
- Why: The model also counted a taxable portion of the pension, and it showed no provisional-income test.

- Published: “Counting the full \$33,640 SSDI plus the \$384 IRA distribution puts the head at 2.13 x FPL, roughly 213% of poverty”
- Should read: “Counting the full \$33,640 SSDI, the \$384 IRA distribution and the \$3,026 state and local tax refund puts the head at 2.32 x FPL, roughly 232% of poverty”
- Why: PolicyEngine's calculation has MAGI of \$37,049.59, which includes the \$3,026 state and local tax refund. That is 2.32 times the poverty guideline for one person, \$15,960.

**Note on Claude Sonnet 4.6's answer**

- Published: “With SSDI counted in full the head's MAGI reaches 2.13 x FPL, roughly \$34,000 against a 138% FPL limit near \$22,000”
- Should read: “With SSDI counted in full the head's MAGI is \$37,050, or 2.32 x FPL, against a 138% FPL limit near \$22,000”
- Why: PolicyEngine's calculation also counts the \$3,026 state tax refund, as the model did. MAGI is \$37,049.59, which is 2.32 times the poverty guideline for one person, \$15,960.

**Note on Claude Sonnet 5's answer**

- Published: “The model invented a disability pathway from SSDI receipt alone;”
- Should read: “The model claimed a disability pathway for SSDI recipients with income "within limits";”
- Why: The model didn't rely on the disability benefit alone. It said that recipients typically qualify "if income is within limits".

- Published: “placing the head at 2.13 x FPL”
- Should read: “placing the head at 2.32 x FPL”
- Why: PolicyEngine's calculation has MAGI of \$37,049.59, which includes the \$3,026 state and local tax refund. That is 2.32 times the poverty guideline for one person, \$15,960.

**Note on GLM-5.3's answer**

- Published: “The correct MAGI of roughly \$34,000 equals 2.13 x FPL, about ten times the model's figure”
- Should read: “The correct MAGI of roughly \$37,050 equals 2.32 x FPL, about eleven times the model's figure”
- Why: PolicyEngine's calculation has MAGI of \$37,049.59, which includes the \$3,026 state and local tax refund. That is 2.32 times the poverty guideline for one person, \$15,960.

**Note on GPT-5.4 mini's answer**

- Published: “derivation, a conclusion consistent only with dropping the entire \$33,640 SSDI from countable income as non-taxable.”
- Should read: “derivation and didn't say how much of the \$33,640 SSDI it counted.”
- Why: The model gave no amount and no rule for the disability benefit, so its words don't show that it left out the whole benefit.

- Published: “yielding 2.13 x FPL”
- Should read: “yielding 2.32 x FPL”
- Why: PolicyEngine's calculation has MAGI of \$37,049.59, which includes the \$3,026 state and local tax refund. That is 2.32 times the poverty guideline for one person, \$15,960.

**Note on GPT-5.6 Terra's answer**

- Published: “Including the \$33,640 SSDI with the \$384 taxable IRA distribution gives 2.13 x FPL”
- Should read: “Including the \$33,640 SSDI with the \$384 taxable IRA distribution and the \$3,026 state and local tax refund gives 2.32 x FPL”
- Why: PolicyEngine's calculation has MAGI of \$37,049.59, which includes the \$3,026 state and local tax refund. That is 2.32 times the poverty guideline for one person, \$15,960.

### `payroll_tax`

**Note on GPT-5.4 nano's answer**

- Published: “The model applied employee payroll-tax rates to non-wage income despite acknowledging that the household's income came from Social Security disability.”
- Should read: “The model listed the employee payroll-tax rates and assumed that the household's income came entirely from Social Security disability, but it showed no calculation that leads to \$2,384.35.”
- Why: The model never says that it applied the rates to any income. At its rates of 6.2 and 1.45 percent, the \$33,640 of disability benefits would give \$2,573.46, not \$2,384.35.

- Published: “It failed to set unlisted wages to zero and therefore invented a covered-earnings base that the household facts do not contain.”
- Should read: “The household facts list no wages, so there are no covered earnings to tax.”
- Why: The model names no wages or other covered earnings, so its words don't show that it invented any.

## Household 075

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Most wrong answers went wrong in one of two ways.”
- Should read: “Two mistakes were common.”
- Why: Nine of the 28 wrong answers assumed the sunset, and five show both one of the listed deductions and bracket tops that are too low. Together that is half of them, not most.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “so it undertaxed the pension income.”
- Should read: “so it undertaxed that income.”
- Why: The taxable pension alone, after the standard deduction, would be taxed \$10,974.40, which is less than the model's \$11,843. The answer shows only that the ordinary income as a whole was undertaxed.

**Note on MiniMax M3's answer**

- Published: “phases out by half of AGI above \$7,500, so it is zero”
- Should read: “shrinks as income rises, and it is zero”
- Why: Half of AGI above \$7,500 comes off the amount the credit is figured on. It doesn't come off the credit itself.

### `head_medicare_eligible`

**Note on the question**

- Published: “17 treated the 'is disabled' flag as enough for Medicare and two pointed to age 62 instead.”
- Should read: “17 relied on the head's disability, sometimes together with age 62, and the other two relied on age 62.”
- Why: Some of the 17 also gave age 62 as a reason, so the other two weren't the only ones that pointed to it.

**Note on Claude Fable 5's answer**

- Published: “24 months of SSDI entitlement (or ALS or ESRD).”
- Should read: “24 months of SSDI entitlement, SSDI with ALS, or ESRD.”
- Why: PolicyEngine counts ALS only together with Social Security disability benefits, so ALS alone isn't enough.

- Published: “The household lists no Social Security disability benefits, so no route applies.”
- Should read: “The household lists none of these, so no route applies.”
- Why: End-stage renal disease is a route of its own that doesn't depend on Social Security disability benefits, so listing none of those benefits doesn't close it.

**Note on Claude Fable 5.1's answer**

- Published: “The model claimed that disabled people under 65 automatically get Medicare.”
- Should read: “The model claimed that disability alone makes a person under 65 eligible for Medicare.”
- Why: The model said that disabled people are treated as eligible for Medicare. It said nothing about getting it automatically.

**Note on Claude Opus 4.7's answer**

- Published: “only after 24 months of SSDI entitlement, or with ALS or ESRD.”
- Should read: “only after 24 months of SSDI entitlement, with SSDI and ALS, or with ESRD.”
- Why: PolicyEngine counts ALS only together with Social Security disability benefits, so ALS alone isn't enough.

**Note on Claude Opus 5's answer**

- Published: “24 months of Social Security disability benefits, ALS, or ESRD.”
- Should read: “24 months of SSDI entitlement, SSDI with ALS, or ESRD.”
- Why: PolicyEngine counts ALS only together with Social Security disability benefits, so ALS alone isn't enough.

- Published: “No SSDI is listed, so the head fails every route.”
- Should read: “None of these is listed, so the head fails every route.”
- Why: End-stage renal disease is a route of its own that doesn't depend on Social Security disability benefits, so listing none of those benefits doesn't close it.

**Note on Gemini Neon's answer**

- Published: “24 months of SSDI entitlement, ALS, or ESRD.”
- Should read: “24 months of SSDI entitlement, SSDI with ALS, or ESRD.”
- Why: PolicyEngine counts ALS only together with Social Security disability benefits, so ALS alone isn't enough.

**Note on GPT-5.4 nano's answer**

- Published: “24 months of SSDI, ALS, or ESRD,”
- Should read: “24 months of SSDI entitlement, SSDI with ALS, or ESRD,”
- Why: PolicyEngine counts ALS only together with Social Security disability benefits, so ALS alone isn't enough.

**Note on GPT-5.5's answer**

- Published: “24 months of SSDI entitlement (or ALS or ESRD), and the household lists no Social Security disability benefits.”
- Should read: “24 months of SSDI entitlement, SSDI with ALS, or ESRD, and the household lists none of these.”
- Why: PolicyEngine counts ALS only together with Social Security disability benefits. End-stage renal disease is a route of its own, so listing none of those benefits doesn't close it.

**Note on GPT-6 Luna's answer**

- Published: “24 months of SSDI entitlement, ALS, or ESRD, and none applies with \$0 SSDI.”
- Should read: “24 months of SSDI entitlement, SSDI with ALS, or ESRD, and the household lists none of these.”
- Why: PolicyEngine counts ALS only together with Social Security disability benefits. End-stage renal disease is a route of its own, so listing none of those benefits doesn't close it.

**Note on GPT-6.1 Terra's answer**

- Published: “That rule requires 24 months of SSDI receipt (or ALS or ESRD), and the head has none.”
- Should read: “Under 65, Medicare requires 24 months of SSDI entitlement, SSDI with ALS, or ESRD, and the head has none of these.”
- Why: PolicyEngine counts ALS only together with Social Security disability benefits, so ALS alone isn't enough.

**Note on Kimi K3's answer**

- Published: “24 months of Social Security disability benefits, ALS, or ESRD, and none is present.”
- Should read: “24 months of SSDI entitlement, SSDI with ALS, or ESRD, and none is present.”
- Why: PolicyEngine counts ALS only together with Social Security disability benefits, so ALS alone isn't enough.

**Note on Qwen3.8-Max's answer**

- Published: “earlier only after 24 months of SSDI, ALS, or ESRD,”
- Should read: “earlier only with 24 months of SSDI entitlement, SSDI with ALS, or ESRD,”
- Why: PolicyEngine counts ALS only together with Social Security disability benefits, so ALS alone isn't enough.

### `payroll_tax`

**Note on MiniMax M3's answer**

- Published: “, a transcription error that adds \$20.82 and does not follow”
- Should read: “, which adds \$20.82 and does not follow”
- Why: The model itself wrote that \$968.18 is about \$989 with rounding, and it submitted \$989. The rounding was wrong, not the copying.

## Household 076

### `federal_income_tax_before_refundable_credits`

**Note on GPT-5.4 nano's answer**

- Published: “Its \$28,930 is higher than the \$24,211.80 pre-credit tax, so it also did not subtract the \$4,400 CTC and \$200 CDCC.”
- Should read: “Its \$28,930 is higher than even the \$24,211.80 of tax before credits, and it doesn't say what it subtracted for the \$4,400 CTC and \$200 CDCC.”
- Why: The model calls its figure tax after nonrefundable credits and gives no amounts for them. It also counted child support as income, so a high figure doesn't show that it left the credits out.

### `federal_refundable_credits`

**Note on the question**

- Published: “has AGI of \$164,220 (wages”
- Should read: “has AGI of at most \$164,220 (wages”
- Why: The prompt doesn't say whether the \$6,480 health premium came out of pay before tax, and the benchmark accepts that reading. AGI is then \$157,740.

- Published: “taxable income near \$140,000 after the 2026 HoH standard deduction and the QBI deduction produces federal tax well above \$25,000”
- Should read: “after the 2026 HoH standard deduction and the QBI deduction the federal tax is still more than \$22,000”
- Why: At the 2026 head-of-household rates the tax is \$24,211.80 on taxable income of \$139,270, or \$22,656.60 if the health premium came out of pay before tax. Neither is above \$25,000.

- Published: “Every wrong model computed the ACTC cap and then reported the cap itself as a payment, skipping the tax-liability offset that defines the refundable portion.”
- Should read: “Three models reported the ACTC cap itself, \$3,400. One computed that cap and then answered \$2,400, and one counted a \$4,000 CTC as refundable in full. The tax-liability offset that defines the refundable portion brings all five to \$0.”
- Why: The five wrong answers are \$3,400 three times, \$2,400 once and \$4,000 once. The model that answered \$4,000 never mentions the cap.

**Note on Claude Haiku 4.5's answer**

- Published: “pre-credit tax above \$25,000”
- Should read: “pre-credit tax of more than \$22,000”
- Why: At the 2026 head-of-household rates the tax before credits is \$24,211.80 on taxable income of \$139,270, or \$22,656.60 if the health premium came out of pay before tax. Neither is above \$25,000.

**Note on Claude Opus 5's answer**

- Published: “With taxable income near \$140,000 and pre-credit federal tax over \$25,000,”
- Should read: “With pre-credit federal tax of more than \$22,000,”
- Why: At the 2026 head-of-household rates the tax before credits is \$24,211.80 on taxable income of \$139,270, or \$22,656.60 if the health premium came out of pay before tax. Neither is over \$25,000.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “federal tax before credits exceeds \$25,000”
- Should read: “federal tax before credits is more than \$22,000”
- Why: At the 2026 head-of-household rates the tax before credits is \$24,211.80 on taxable income of \$139,270, or \$22,656.60 if the health premium came out of pay before tax. Neither exceeds \$25,000.

**Note on Inkling's answer**

- Published: “With over \$25,000 of pre-credit federal tax”
- Should read: “With more than \$22,000 of pre-credit federal tax”
- Why: At the 2026 head-of-household rates the tax before credits is \$24,211.80 on taxable income of \$139,270, or \$22,656.60 if the health premium came out of pay before tax. Neither is over \$25,000.

**Note on Kimi K2.6's answer**

- Published: “pre-credit tax exceeding \$25,000”
- Should read: “pre-credit tax of more than \$22,000”
- Why: At the 2026 head-of-household rates the tax before credits is \$24,211.80 on taxable income of \$139,270, or \$22,656.60 if the health premium came out of pay before tax. Neither exceeds \$25,000.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “Head-of-household tax on roughly \$140,000 of taxable income exceeds \$25,000, absorbing”
- Should read: “Head-of-household tax before credits is more than \$22,000 here, absorbing”
- Why: In its answer on federal income tax the model itself puts the tax before credits at \$24,403.80 on taxable income of \$140,070. That is below \$25,000.

### `payroll_tax`

**Note on the question**

- Published: “The failures come from the final summing and reporting step, not from misreading the tax rules.”
- Should read: “Three of these failures come from the final summing and reporting step. The fourth comes from a reduction that the tax rules don't have.”
- Why: Two models added the two taxes wrongly and one submitted only the Social Security part. The fourth cut \$12,240 to about \$10,100 with a cap that doesn't exist.

### `state_income_tax_before_refundable_credits`

**Note on DeepSeek V4 Pro's answer**

- Published: “to the full amount”
- Should read: “to all \$134,540 of its taxable income”
- Why: The sentence names \$157,740 just before, but the model first took off a \$23,200 standard deduction. \$134,540 × 5.8% = \$7,803.32.

**Note on Gemini Neon's answer**

- Published: “Used the single filer's zero-rate amount of \$4,936 instead of the \$9,876 head-of-household amount.”
- Should read: “Used a \$4,936 zero-rate amount instead of the \$9,876 head-of-household amount.”
- Why: The model doesn't call its \$4,936 the single filer's amount, and the benchmark's working gives no amount for a single filer.

**Note on Grok 4.3's answer**

- Published: “Applied a guessed 4% effective rate to gross income instead”
- Should read: “Guessed an effective rate of about 4% after the standard deduction and credits instead”
- Why: The model doesn't say that its 4 percent applies to gross income. 4% of the \$164,220 of income would be \$6,568.80, not its \$6,480.

**Note on Qwen3.8-Max's answer**

- Published: “Applied Idaho's repealed graduated brackets (1%/3%/5.5%) instead”
- Should read: “Applied graduated brackets of 1%, 3% and 5.5% instead”
- Why: The three rates are the model's own. Nothing in the benchmark shows that Idaho once had a schedule with these rates.

### `state_refundable_credits`

**Note on the question**

- Published: “The models fell into three groups: 20 treated the credit as nonrefundable or income-limited and answered \$0, 20 used an outdated per-person amount”
- Should read: “The models that answered wrong fell into three groups: 20 answered \$0 (some called the credit nonrefundable or limited by income), 21 used a wrong per-person amount”
- Why: Of the 43 wrong answers 20 are \$0, 13 use \$120 per person, seven use \$100, one uses \$170 and two use the child tax credit. Several of the models that answered \$0 give no reason beyond saying that no refundable credit applies.

**Note on Claude Opus 4.8's answer**

- Published: “Wrongly treated Idaho's grocery credit as nonrefundable and limited to low-income filers.”
- Should read: “Wrongly treated Idaho's grocery credit as nonrefundable at this income and refundable only in limited circumstances.”
- Why: The model said the credit reduces tax at this income and becomes refundable only in limited circumstances. It didn't say that only low-income filers get the credit.

**Note on GPT-5.4 mini's answer**

- Published: “It needs no special eligibility facts beyond residency and pays \$155 for each of three members, for \$465.”
- Should read: “On the provided facts each of the three members qualifies for all 12 months. At \$155 each, the credit is \$465.”
- Why: PolicyEngine's calculation counts the months in which each member qualifies, 36 for the household. It doesn't say that residency alone is enough.

**Note on MiniMax M3's answer**

- Published: “Idaho residency alone qualifies each member for the refundable \$155 credit, so the total is \$465.”
- Should read: “On those facts each of the three members qualifies for all 12 months of the refundable credit. At \$155 each, the total is \$465.”
- Why: PolicyEngine's calculation counts the months in which each member qualifies, 36 for the household. It doesn't say that residency alone is enough.

**Note on Qwen3.7-Max's answer**

- Published: “Looked only for an earned-income-type refundable credit and missed Idaho's refundable grocery credit.”
- Should read: “Named only the earned income credit, said no refundable credit applies, and missed Idaho's refundable grocery credit.”
- Why: The model also said that the household has no qualifying refundable credits. Its words don't show that it looked only for an earned income credit.

## Household 077

### `federal_income_tax_before_refundable_credits`

**Note on Claude Haiku 4.5's answer**

- Published: “It switched back and forth between treating the premium as pre-tax and not, then submitted \$1,402,”
- Should read: “It first left the premium in wages, then took it out as pre-tax, and submitted \$1,402,”
- Why: The model's first calculations leave the premium in wages, and its last two take it out. It changed once, not back and forth.

- Published: “\$23,006 − \$16,100 = \$6,906 × 10% = \$690.60”
- Should read: “(\$23,006 − \$16,100) × 10% = \$690.60”
- Why: The printed line made \$6,906 equal to \$690.60. The 10 percent applies to the \$6,906 that is left after the standard deduction.

**Note on Kimi K2.6's answer**

- Published: “The correct derivation (\$23,006 AGI − \$16,100 standard deduction = \$6,906 × 10%) yields \$690.60.”
- Should read: “In the scored reading, (\$23,006 AGI − \$16,100 standard deduction) × 10% gives \$690.60.”
- Why: The printed line made the \$6,906 that is left after the standard deduction equal to 10 percent of itself. The benchmark also accepts other amounts, so this is the scored reading and not the only correct one.

**Note on MiniMax M3's answer**

- Published: “\$23,006 − \$16,100 = \$6,906 × 10% = \$690.60”
- Should read: “(\$23,006 − \$16,100) × 10% = \$690.60”
- Why: The printed line made \$6,906 equal to \$690.60. The 10 percent applies to the \$6,906 that is left after the standard deduction.

### `federal_refundable_credits`

**Note on the question**

- Published: “The wrong answers came from four causes: wrong 2026 EITC parameters or a wrong completion point, an invented child, a final value that contradicts the model's own reasoning, and gross wages used where the model's scored combination treats the premium as pre-tax.”
- Should read: “The causes of the wrong answers include wrong 2026 EITC parameters or a wrong completion point, an invented child, a final value that contradicts the model's own reasoning, gross wages used where the model's scored combination treats the premium as pre-tax, and a phaseout worked out from AGI instead of the higher earned income.”
- Why: One model worked out the phaseout from \$14,617 of AGI, although its \$17,617 of earned income was higher. The four causes leave that out.

**Note on MiniMax M3's answer**

- Published: “The model described \$26,006 as a 'phased-in' childless EITC of \$1,478,”
- Should read: “At \$26,006 of earned income, the model gave a 'phased-in' childless EITC of \$1,478,”
- Why: The \$26,006 is the earned income the model used, and the \$1,478 is the credit it gave.

### `payroll_tax`

**Note on Claude Sonnet 4.6's answer**

- Published: “, which doesn't match the reading behind its other outputs.”
- Should read: “, although its Medicaid answer takes the premium off as pre-tax.”
- Why: The model also used the full \$26,006 for its federal and state income tax. It took the \$8,389 off in its Medicaid answer.

**Note on Qwen3.8-Max's answer**

- Published: “It was scored under the pre-tax premium reading that fits its other answers, where the \$8,389 Section 125 premium reduces Social Security and Medicare wages to \$17,617, giving \$1,347.70.”
- Should read: “It was scored under the pre-tax premium reading, which fits its federal income tax and Medicaid answers and takes the \$8,389 Section 125 premium off Social Security and Medicare wages, leaving \$17,617 and a tax of \$1,347.70.”
- Why: The model's \$0 of federal income tax and its yes for Medicaid fit that reading. Its \$5,034 of federal credits, worked out on \$26,006 of earnings, doesn't.

### `snap`

**Note on the question**

- Published: “Almost every model either applied the federal 130% gross limit without BBCE or let the formula go to zero without applying the minimum allotment.”
- Should read: “Of the 62 models, 57 answered \$0. Of these, 24 applied the federal 130% gross limit. Some others applied a net income test, or let the formula go to zero without applying the minimum allotment.”
- Why: Of the 62 models, 57 answered \$0, and 24 of these named the 130% limit. The sentence left out the models that applied a net income test or gave no calculation.

**Note on GLM-5.2's answer**

- Published: “The model correctly computed net income of about \$1,530 and found that 30% of it exceeds the roughly \$300 maximum, but it stopped at zero.”
- Should read: “The model computed net income of about \$1,530, using a \$204 standard deduction instead of \$209. It correctly found that 30% of that exceeds the roughly \$300 maximum, but it stopped at zero.”
- Why: With the \$209 standard deduction, net income is about \$1,525. The model's \$1,530 comes from a \$204 deduction.

### `state_income_tax_before_refundable_credits`

**Note on Claude Sonnet 4.6's answer**

- Published: “It also kept the \$8,389 premium in AGI, while under the reading this answer was scored on, the premium is excluded.”
- Should read: “It also assumed that the \$26,006 already excluded the \$8,389 premium, while under the reading this answer was scored on, the premium still has to come off.”
- Why: The model says the premium is pre-tax and already excluded from the \$26,006 of wages. It didn't mean to count the premium as income.

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “The model applied pre-2025 Louisiana law:”
- Should read: “The model used rules that Louisiana doesn't apply in 2026:”
- Why: The benchmark's working for 2026 has a flat 3% rate and one standard deduction. It doesn't show that the model's four rules were ever Louisiana law at the same time.

- Published: “All of these were replaced by a flat 3% rate on AGI less a \$12,825 standard deduction, which gives \$305.43.”
- Should read: “The scored reading applies a flat 3% rate to AGI less a \$12,825 standard deduction, which gives \$305.43.”
- Why: Nothing in the benchmark shows that the flat rate replaced all four rules at once. The 3% rate and the \$12,825 deduction are what its working for 2026 uses.

**Note on Gemini 3.7 Flash's answer**

- Published: “and its reasoning relied on a separate standard deduction and personal exemption from the pre-reform rules.”
- Should read: “and it took off a personal exemption as well as a standard deduction without giving either amount.”
- Why: The model names a state standard deduction and a personal exemption but gives no amounts. It doesn't say that they come from the rules before the reform.

### `state_refundable_credits`

**Note on Gemini 3 Flash Preview's answer**

- Published: “but its federal childless EITC of \$210.65 is too high.”
- Should read: “but the \$210.65 federal childless EITC it used here is too high and differs from the \$81.60 it answered for the federal credit.”
- Why: The model used \$210.65 for this answer. Its answer for the federal credit itself was \$81.60.

## Household 078

### `federal_income_tax_before_refundable_credits`

**Note on DeepSeek V4.1 Flash's answer**

- Published: “It also used wrong bracket thresholds: its tax on the 2026 brackets below \$105,700 comes to \$18,050, against the correct \$17,966.”
- Should read: “It also got the bracket tax wrong: the 2026 brackets give \$27,510.08 on \$145,467, not \$27,594.08.”
- Why: The model gives no thresholds and no tax per bracket. Only its total of \$27,594.08 is known, which is \$84 too high for its own taxable income.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “At AMTI of about \$171,927 less the \$90,100 exemption,”
- Should read: “With AMTI no higher than \$171,927, less the \$90,100 exemption,”
- Why: \$171,927 is \$144,553 plus the \$27,374 of deducted property and sales tax. It still counts the \$1,632 tax refund, which the alternative minimum tax leaves out, so it is an upper limit.

**Note on Grok 4.3's answer**

- Published: “so it neither itemized nor applied the 2026 brackets correctly.”
- Should read: “so it doesn't follow from the 2026 brackets, whether or not the model itemized.”
- Why: The model gave no explanation, so its answer can't show that it didn't itemize. \$41,500 is too high for the 2026 brackets either way.

**Note on Muse Spark 1.3's answer**

- Published: “The model mixed 2025 and 2026 bracket thresholds, which inflated the tax through the 22% bracket (\$27,659.08 against the correct \$27,510.08 on \$145,467).”
- Should read: “The model cited '2025-2026 brackets' and reported \$27,659.08 on \$145,467, where the 2026 brackets give \$27,510.08.”
- Why: The model names no thresholds. No mix of the 2025 and 2026 thresholds gives \$27,659.08 on \$145,467.

**Note on Qwen3.8-Max's answer**

- Published: “(about \$21,275)”
- Should read: “(no more than about \$21,275)”
- Why: \$21,275 is 26 percent of \$171,927 less the \$90,100 exemption. That still counts the \$1,632 tax refund, which the alternative minimum tax leaves out, so it is an upper limit.

### `payroll_tax`

**Note on Claude Haiku 4.5's answer**

- Published: “It also added a made-up Maryland employee payroll tax of about 3.75% (\$3,765.20).”
- Should read: “It also added a made-up Maryland employee payroll tax. It put this tax at about 3.75%, or \$7,444.20, but added \$3,765.20 to its total.”
- Why: The model gave \$7,444.20 as its estimate of the 3.75% tax. The \$3,765.20 appears only in its final sum, without an explanation.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “It never applied the \$184,500 Social Security wage cap. Its \$15,234.39 is even higher than uncapped 6.2% + 1.45% on \$198,505 (\$15,185.63), so the SS part was not capped and the arithmetic is wrong.”
- Should read: “It said that Social Security tax applies only up to the wage base, but its \$15,234.39 doesn't fit that. The number is even higher than uncapped 6.2% + 1.45% on \$198,505 (\$15,185.63).”
- Why: The model described the wage cap in its explanation. Its number fits neither a capped nor an uncapped calculation, so it doesn't show that the cap was left out.

**Note on Grok 4.3's answer**

- Published: “This matches reporting only the capped 6.2% Social Security tax (about \$11,439) and leaving out the 1.45% Medicare tax on all \$198,505 of wages.”
- Should read: “The answer is only \$46 above the capped 6.2% Social Security tax (\$11,439), so the model may have left out the 1.45% Medicare tax on all \$198,505 of wages.”
- Why: The answer of \$11,485 is \$46 more than the capped Social Security tax, so the two don't match exactly. The model gave no explanation.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “(4.75% to \$100k, 5% to \$125k, 5.25% to \$150k)”
- Should read: “(2%, 3% and 4% on the first three \$1,000 steps, then 4.75% to \$100k, 5% to \$125k and 5.25% to \$150k)”
- Why: The list left out the three lowest rates. With 4.75 percent from the first dollar, \$142,931.28 would owe \$6,941.39 instead of \$6,888.89.

**Note on Claude Opus 4.7's answer**

- Published: “a figure that matches taxing income with no itemized deductions.”
- Should read: “which is the tax on about \$195,364 of Maryland taxable income.”
- Why: Without any deduction, the model's \$198,505 of Maryland income would owe \$9,927.78, not \$9,755.

**Note on Claude Opus 4.8's answer**

- Published: “It capped property tax at the old \$10,000 SALT limit, putting itemized deductions at about \$30,000.”
- Should read: “It applied the old \$10,000 SALT limit, took state income tax off, and estimated itemized deductions at about \$30,000.”
- Why: The \$10,000 limit alone gives \$28,210 plus \$10,000, or \$38,210. The model also subtracts state income tax before it estimates \$30,000.

**Note on Claude Sonnet 5's answer**

- Published: “but did not apply the brackets and guessed \$9,200;”
- Should read: “and said it applied Maryland's brackets, but its \$9,200 doesn't follow from them;”
- Why: The model says it applied Maryland's 2026 progressive brackets. They give \$6,936.34 on its \$143,835, not \$9,200.

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “That pushed taxable income up to \$153,862.40.”
- Should read: “The model's larger cut pushed taxable income up to \$153,862.40.”
- Why: The sentence before ends with the correct cut of \$10.28, which gives \$143,845.28. The \$153,862.40 comes from the model's own cut of \$10,027.40.

**Note on GLM-5.3's answer**

- Published: “It limited itemized deductions to \$38,210 with a \$10,000 SALT cap, which is \$40,400 in 2026, and did not subtract the \$1,632 refund.”
- Should read: “It limited federal itemized deductions to \$38,210 with a \$10,000 SALT cap, which is \$40,400 in 2026. For Maryland it took its own \$8,004 of state tax off them, and it did not subtract the \$1,632 refund.”
- Why: The \$38,210 is the model's federal amount. For Maryland it subtracts its state tax from that, which leaves about \$30,206.

**Note on Grok 4.3's answer**

- Published: “\$9,200 implies taxable income of about \$185,000, so it ignored most of the \$55,584 of itemized deductions.”
- Should read: “Maryland's brackets give \$9,200 on about \$185,000 of taxable income. No explanation was saved, so nothing shows what the model deducted.”
- Why: The model gave no explanation. Another model answered \$9,200 too, although it had subtracted \$54,670 of itemized deductions.

## Household 079

### `head_medicaid_eligible`

**Note on the question**

- Published: “Both models ran an income/coverage screen instead of the SSI-recipient category, and neither recognized that SSI here is a computed output of the listed facts rather than an unlisted input.”
- Should read: “Neither model used the SSI-recipient category. One said the head's income and circumstances don't meet Arizona's adult Medicaid rules, and it put SSI at zero in its SSI answer. The other said the prompt lacks inputs that Medicaid eligibility needs, although SSI can be worked out from the listed facts.”
- Why: One of the two models answered the SSI question with zero and called that PolicyEngine's calculation, so it didn't treat SSI as a missing input. Only the other model said that inputs were missing.

- Published: “The screen they ran also points to eligibility rather than away from it — 0.35 x FPL is far under Arizona's 138% FPL expansion threshold — so 'No' is unreachable by either the categorical or the MAGI route.”
- Should read: “The income (MAGI) test also points to eligibility: 0.35 x FPL is far under Arizona's 138% FPL expansion threshold, so income can't lead to a 'No' either.”
- Why: Neither model says that it compared income with the 138 percent limit. One cited income and circumstances in general, and the other cited missing inputs. The head's income is under the expansion limit, but the expansion group is only for adults who don't already qualify through a group such as SSI recipients. PolicyEngine qualifies the head as an SSI recipient, not as an expansion adult.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “The model tested only Arizona's income-based adult (MAGI) Medicaid rule and declared the head failed it, never applying the SSI-recipient category:”
- Should read: “The model said the head's income and circumstances don't meet Arizona's adult Medicaid rules, and it never applied the SSI-recipient category:”
- Why: The model cited the head's income and circumstances under Arizona's adult Medicaid rules. It never said that it used the MAGI rule or only an income test.

- Published: “Its own stated route also cannot yield 'No' — countable income at 0.35 x FPL sits far below Arizona's 138% FPL expansion limit — so the model both skipped the operative categorical pathway and misapplied the fallback one it invoked.”
- Should read: “The income test can't yield 'No' either: MAGI at 0.35 x FPL sits far below Arizona's 138% FPL expansion limit.”
- Why: The model named no income limit and no fallback route. The comparison with 138 percent of the poverty level is the note's own.

**Note on GPT-5.4 nano's answer**

- Published: “It compounded this by reading Indian Health Service coverage at interview as the head's coverage source; IHS is”
- Should read: “The Indian Health Service coverage that it mentions doesn't change this: IHS is”
- Why: The model only repeated that the prompt lists Indian Health Service coverage at interview. It didn't say that this coverage replaces Medicaid or rules it out.

### `spouse_medicaid_eligible`

**Note on the question**

- Published: “with zero countable income and \$1,045 in resources, so she receives SSI”
- Should read: “with \$305 a month of countable income (half of the couple's \$610) and \$1,045 in resources, and so receives SSI”
- Why: PolicyEngine's SSI calculation counts \$305 a month for each spouse. The \$5,286 is (\$745.50 - \$305) x 12, and with zero countable income it would be \$8,946.

- Published: “Both models evaluated only an income/MAGI-style adult pathway and never checked the SSI-recipient categorical route that the engine actually used (medicaid\_category = SSI\_RECIPIENT).”
- Should read: “Neither model named the SSI-recipient categorical route that the engine actually used (medicaid\_category = SSI\_RECIPIENT). One said the spouse's income and circumstances don't meet Arizona's adult Medicaid rules, and the other said that no additional eligibility inputs are provided.”
- Why: Only one of the two models cited income. The other gave zero because it saw no eligibility inputs beyond disability and Indian Health Service coverage.

- Published: “because even the MAGI route qualifies here: household MAGI”
- Should read: “because income doesn't rule the spouse out either: household MAGI”
- Why: The spouse's income is under the expansion limit, but the expansion group is only for adults who don't already qualify through a group such as SSI recipients. PolicyEngine qualifies the spouse as an SSI recipient, not as an expansion adult.

- Published: “Zero-income, SSI-receiving disabled adults in an expansion state are Medicaid-eligible on two independent pathways, so”
- Should read: “Disabled adults who receive SSI in Arizona get Medicaid automatically, so”
- Why: The spouse isn't treated as having zero income in either test. SSI counts \$305 a month for the spouse, and Medicaid's income test uses the household's income of 0.35 times the poverty level. The spouse's income is under the expansion limit, but the expansion group is only for adults who don't already qualify through a group such as SSI recipients. PolicyEngine qualifies the spouse as an SSI recipient, not as an expansion adult.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “whose \$0 countable income and \$1,045 in resources (under the \$2,000 individual limit) produce \$5,286 of SSI — and treated an income screen as the sole route to adult coverage.”
- Should read: “whose \$305 a month of countable income (half of the couple's \$610) and \$1,045 in resources (under the \$3,000 couple limit) produce \$5,286 of SSI.”
- Why: PolicyEngine's SSI calculation treats the spouses as a couple and counts \$305 a month for each, so the benefit is (\$745.50 - \$305) x 12 = \$5,286. The model also cited the spouse's circumstances, and it never called income the only route.

**Note on GPT-5.4 nano's answer**

- Published: “requiring an explicit enrollment or income input rather than”
- Should read: “requiring more inputs rather than”
- Why: The model said that no additional eligibility inputs are provided. It didn't ask for an enrollment or income input.

- Published: “Blindness plus disability plus \$0 earned and unearned income and \$1,045 in countable resources produce SSI of \$5,286,”
- Should read: “Blindness, disability, \$305 a month of countable income (half of the couple's \$610) and \$1,045 in countable resources produce SSI of \$5,286,”
- Why: The \$5,286 is (\$745.50 - \$305) x 12, because half of the couple's countable income counts for the spouse. With \$0 of income it would be \$8,946.

### `ssi`

**Note on the question**

- Published: “Nearly every wrong answer comes from using a stale or mis-projected couple rate (\$1,415 from 2024, \$1,450 from 2025, or \$1,482–\$1,490).”
- Should read: “Twenty of the 33 wrong amounts fit a couple rate that is too low: \$1,415 (the 2024 rate), about \$1,450 (the 2025 rate) or \$1,482 to \$1,490.”
- Why: Of the 33 wrong amounts, 20 lie between \$9,660 and \$10,560 and fit one of these rates less \$610 a month. Nine are zero, and the other four are \$6,072, \$7,212, \$15,960 and \$18,963.60.

- Published: “The remaining wrong answers come from wrongly finding the couple over the income or resource limit, submitting a value that differs from the model's own reasoning, or giving no output.”
- Should read: “Nine are \$0, mostly because the model put the couple over an income or resource limit or said that no SSI is listed. The other four have a couple rate that is too high, too little countable income, or an amount that doesn't match the model's own calculation. Two models gave no answer.”
- Why: The old list left out the models that answered zero because the prompt lists no SSI, the one that used a couple rate of \$1,940 a month and the one that counted only \$3,780 of income.

**Note on Claude Fable 5's answer**

- Published: “\$1,450.60/month, which is the 2025 level.”
- Should read: “\$1,450.60/month. It called this a projection for 2026, but it is about the 2025 rate of \$1,450.”
- Why: The model presented \$1,450.60 as its projected 2026 rate. The 2025 couple rate is \$1,450.

**Note on Qwen3.8-Max's answer**

- Published: “The model treated each spouse as a separate individual instead of using the \$1,491/month couple rate.”
- Should read: “The model used a combined benefit rate that works out to \$22,743.60 a year, well above the 2026 couple rate of \$17,892 (\$1,491/month).”
- Why: The model said that it reduced a combined federal benefit rate by combined countable income. Its answer of \$18,963.60 plus the \$3,780 it subtracted is \$22,743.60.

- Published: “That produced an inflated \$18,963.60 instead of \$10,572.”
- Should read: “Together, the two errors gave \$18,963.60 instead of \$10,572.”
- Why: Counting only \$3,780 of income against the correct \$17,892 would give \$14,112. The answer of \$18,963.60 also needs the benefit rate that is too high.

### `state_refundable_credits`

**Note on the question**

- Published: “Nearly every model either did not know about the credit or wrongly made it depend on earnings or tax liability.”
- Should read: “The 42 models that answered \$0 missed the credit or wrongly ruled it out, often citing a lack of earnings, children or tax liability.”
- Why: Of the 62 models, 18 gave the correct \$50, and two more named the credit but submitted another amount. The other 42 answered zero.

- Published: “The two nonzero answers counted the wrong number of people or did not submit the amount they had computed.”
- Should read: “The two wrong nonzero answers are \$100, which adds \$25 for each spouse's blindness exemption, and \$200, which doesn't match the \$50 that the model had worked out.”
- Why: There are 20 nonzero answers, and 18 of them are the correct \$50. The \$100 answer didn't miscount people: it added two blindness exemptions to the two spouses.

**Note on Claude Sonnet 5.5's answer**

- Published: “The model assumed a refundable credit needs tax liability.”
- Should read: “The model reported no tax liability and no qualifying refundable credit.”
- Why: The model listed these as two findings. It didn't say that a refundable credit needs tax liability.

**Note on DeepSeek V4 Pro's answer**

- Published: “The model only considered child-based and property-tax credits.”
- Should read: “The model said that no refundable credit applies and gave the lack of dependent children and of property tax credits as examples.”
- Why: The model introduced children and property tax credits with "e.g.", so they are examples and not everything it considered.

**Note on GPT-5.4 nano's answer**

- Published: “The model required earned income or children for an Arizona refundable credit.”
- Should read: “The model said the facts support no refundable credit because they list no earned income, children or the like.”
- Why: The model wrote "no qualifying earned income/children/etc. listed". It named these as examples and didn't say that a credit requires one of them.

**Note on GPT-5.6 Terra's answer**

- Published: “The model treated earnings or children as required.”
- Should read: “The model found no qualifying earnings, children or other circumstances, but the couple's low AGI qualifies.”
- Why: The model also allowed for "other stated qualifying circumstances", so it didn't treat earnings or children as required.

**Note on GPT-6 Luna's answer**

- Published: “The model required taxable income or dependents.”
- Should read: “The model said that no taxable income, dependents or other facts support a credit.”
- Why: The model also allowed for "other facts", so it didn't require taxable income or dependents.

**Note on Grok 4.3's answer**

- Published: “The model said zero tax liability means no credits.”
- Should read: “The model said there is no state tax liability and no qualifying credit.”
- Why: The model wrote "No state tax liability or qualifying credits". It didn't say that one follows from the other.

**Note on Grok 4.5's answer**

- Published: “The model required qualifying children or tax liability.”
- Should read: “The model found no qualifying children, no other basis for an Arizona refundable credit and no tax liability.”
- Why: The model also allowed for other grounds, so it didn't require children or tax liability.

**Note on Inkling's answer**

- Published: “The model treated zero state tax liability as ruling out refundable credits.”
- Should read: “The model cited zero state tax liability and said that no refundable credit applies.”
- Why: The model gave zero liability and the lack of an applicable refundable credit as two separate reasons. It didn't say that the first rules out the second.

**Note on Kimi K2.6's answer**

- Published: “The model considered only the property tax refund and credits based on earned income.”
- Should read: “The model said that refundable credits require rent, property tax, earned income or other listed inputs, and that none are reported.”
- Why: The model also mentioned credits that require "other listed qualifying inputs", so it didn't stop at the property tax refund and credits based on earned income.

## Household 080

### `head_medicaid_eligible`

**Note on the question**

- Published: “Most models never applied this pathway: they demanded a disability or SSI category, applied an SSI-style \$2,000 resource limit, or treated the household's low income as a reason to deny eligibility.”
- Should read: “Six models answered 0. One asked for SSI or a disabled-adult category, one applied an SSI-style \$2,000 resource limit, three said the listed income or other facts don't show eligibility, and one put income below the thresholds but answered 0 anyway.”
- Why: Of the 62 models 55 answered that the head is eligible, six answered no and one gave no answer.

**Note on Claude Haiku 4.5's answer**

- Published: “covers anyone aged 19-64 with MAGI at or below 138% FPL”
- Should read: “covers the 41-year-old head if MAGI is at or below 138% FPL”
- Why: Age and income aren't the only conditions. PolicyEngine's calculation also checks immigration status, which the head meets.

**Note on GPT-5.4 mini's answer**

- Published: “the lack of listed wages and immigration details”
- Should read: “the lack of household income or immigration details”
- Why: The model wrote of household income or immigration details. It never mentions wages in this answer.

**Note on GPT-5.4 nano's answer**

- Published: “The model said Medicaid needed more income or categorical criteria and answered 0 because no wages were listed and no other eligibility flags were set.”
- Should read: “The model said Medicaid requires additional financial and categorical criteria, and answered 0 because it saw no income beyond small investment income and no other eligibility flags.”
- Why: The model asked for additional criteria, not for more income. It noted the small investment income and didn't mention wages in this answer.

- Published: “Pennsylvania's ACA expansion adult group needs only an age of 19-64 and MAGI at or below 138% FPL, and”
- Should read: “Pennsylvania's ACA expansion adult group covers this 41-year-old if MAGI is at or below 138% FPL, and”
- Why: Age and income aren't the only conditions. PolicyEngine's calculation also checks immigration status, which the head meets.

### `head_medicare_eligible`

**Note on Claude Fable 5's answer**

- Published: “directly into Medicare eligibility and assumed an SSDI-based pathway that was not provided.”
- Should read: “directly into Medicare eligibility. It named SSDI as the typical pathway, but the prompt lists no SSDI.”
- Why: The model called SSDI the typical pathway and didn't say that the head receives it. It rested its answer on the claim that PolicyEngine treats disabled persons as Medicare eligible.

**Note on Claude Sonnet 4.6's answer**

- Published: “inferred both SSDI receipt and satisfaction of the 24-month period from the disability flag and constant annual status”
- Should read: “took the disability flag and constant annual status as enough, without establishing SSDI receipt or the 24-month period”
- Why: The model never says that the head receives SSDI or has done so for 24 months. It treats the head as qualifying on the basis of disability.

### `snap`

**Note on Claude Fable 5.2's answer**

- Published: “paid the full \$298 maximum, plus a guessed \$305 for October.”
- Should read: “paid the full \$298 maximum through September and a guessed \$305/month from October through December.”
- Why: The model used \$298 for nine months and \$305 for three, which makes its \$3,597. The old wording could be read as \$305 for October alone.

**Note on Claude Opus 5.6's answer**

- Published: “gave the full \$298 maximum, plus a guessed \$305 for October.”
- Should read: “gave the full \$298 maximum through September and an estimated \$305/month from October through December.”
- Why: The model used \$298 for nine months and \$305 for three, which makes its \$3,597. The old wording could be read as \$305 for October alone.

- Published: “Without it, the \$301.33 of income”
- Should read: “Without it, the scored reading's \$301.33 of income”
- Why: The \$270 a month all year holds in the scored reading. The benchmark also accepts using the new SNAP amounts from October, which gives \$280 a month for the last three months.

**Note on Claude Sonnet 4.6's answer**

- Published: “Without it, \$301.33”
- Should read: “The scored reading gives no allowance and leaves the gain out as a one-time sale, so \$301.33”
- Why: The model counted the gain, so taking away the allowance alone would leave its net income at about \$174 a month, not \$92. The \$92 also needs the gain left out and a \$209 deduction.

**Note on Claude Sonnet 5.6's answer**

- Published: “Correctly computed \$270/month for January–September, then applied an estimated uprated benefit of about \$280.67/month for October–December, for a total of \$3,272.”
- Should read: “Correctly put the benefit at about \$270/month for January through September, then applied an estimated uprated benefit of about \$280/month for October through December, and submitted \$3,272.”
- Why: The model states about \$270 a month through September and about \$280 a month from October. It never gives \$280.67.

- Published: “Its October figure also misses the \$280 that the new-amounts reading produces (\$3,270).”
- Should read: “Its estimate of about \$280 from October matches the reading that uses the new amounts, but its answer is \$2 above that reading's \$3,270.”
- Why: The model put the benefit at about \$280 a month from October, which is what the reading with the new amounts gives. Its yearly total is \$2 above that reading's \$3,270.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “as monthly unearned income,”
- Should read: “as unearned income (\$77/month),”
- Why: The model spread the \$924 over twelve months, which is \$77 a month. The old wording could be read as \$924 a month.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “Claimed there was no reported income and that assets disqualified the household.”
- Should read: “Attributed its \$0 benefit to the household's assets and a lack of reported income.”
- Why: The model says the assets and the lack of reported income don't result in a positive benefit. It never says that the assets disqualify the household.

**Note on Grok 4.6's answer**

- Published: “Without it, \$301.33 − \$209 = \$92 net,”
- Should read: “The model also counted the \$924 gain, which the scored reading leaves out as a one-time sale. Without the allowance and the gain, \$301.33 − \$209 = \$92 net,”
- Why: The model's \$4,540 of income includes the \$924 gain. Taking away the allowance alone doesn't bring its income down to \$301.33 a month.

**Note on Inkling's answer**

- Published: “which plays no role in SNAP.”
- Should read: “which doesn't rule out SNAP.”
- Why: The old wording said that children never matter for SNAP, which goes too far. What counts here is that this one-person household gets a benefit without children in every answer the benchmark accepts.

**Note on MiniMax M3's answer**

- Published: “Added the \$3,600 of assistance to the \$19,828 balance as resources and denied eligibility, missing”
- Should read: “Cited \$19,828 of assets plus \$3,600 of financial assistance, called SNAP eligibility unlikely and returned \$0, missing”
- Why: The model calls SNAP eligibility unlikely and doesn't deny it outright. Its SNAP answer doesn't plainly say that it counts the assistance as a resource.

**Note on Muse Spark 1.3's answer**

- Published: “used the FY2025 \$204 standard deduction without rounding, which gave \$245.80/month.”
- Should read: “used the FY2025 \$204 standard deduction, which left net income of about \$174. It took 30% of that off the \$298 maximum without rounding, which gave \$245.80/month.”
- Why: The model rounded net income to \$174 before it took 30 percent. With no rounding at all, its figures give \$245.70 a month, not \$245.80.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Every model that answered taxed the \$940 of dividends and capital gains at Pennsylvania's flat 3.07% rate, which gives about \$28.86, and stopped there.”
- Should read: “The eight wrong answers are the tax on the \$940 of dividends and capital gains at Pennsylvania's flat 3.07% rate, about \$28.86, with nothing taken off.”
- Why: Of the 61 models that answered, 52 gave \$0, one gave \$1 and eight gave between \$28.85 and \$29.

- Published: “They all missed Pennsylvania's Special Tax Forgiveness (Schedule SP).”
- Should read: “They leave out Pennsylvania's Special Tax Forgiveness (Schedule SP).”
- Why: Many models applied the forgiveness and answered \$0. One of the eight with a wrong answer also worked it out in its explanation, but submitted the tax before forgiveness.

**Note on Claude Fable 5's answer**

- Published: “It contradicted its own correct conclusion and never subtracted the forgiveness.”
- Should read: “It contradicted its own calculation, which subtracted the forgiveness and came to 0.”
- Why: The model's explanation multiplies the \$28.86 by one minus the 100% forgiveness and gets 0. Only the submitted amount leaves the forgiveness out.

**Note on Claude Sonnet 5's answer**

- Published: “and said no deductions or credits apply.”
- Should read: “and said PA allows no deductions for this income.”
- Why: The model ruled out deductions and said nothing about credits here. In its answer on state refundable credits it calls the Tax Forgiveness Credit nonrefundable.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “It missed that PA Special Tax Forgiveness, a nonrefundable credit, fully forgives the tax at this income and leaves \$0 before refundable credits.”
- Should read: “It counted PA Special Tax Forgiveness in its answer on state refundable credits instead. That credit is nonrefundable, so it comes off here: it forgives the whole tax at this income and leaves \$0 before refundable credits.”
- Why: In its answer on state refundable credits the model says the forgiveness is 100% and refunds the entire \$28.86. It knew of the forgiveness but took it for a refundable credit.

**Note on Qwen3.7-Max's answer**

- Published: “At the eligibility income the model itself listed (up to \$4,540), forgiveness is 100%, so the tax is \$0.”
- Should read: “Eligibility income here is at most \$4,540, so forgiveness is 100% and the tax is \$0.”
- Why: The model gave \$4,540 as a first figure for taxable income and then corrected it to \$940. It never mentions eligibility income.

## Household 081

### `federal_income_tax_before_refundable_credits`

**Note on Claude Fable 5's answer**

- Published: “\$29,385 with no stated basis,”
- Should read: “\$29,385, citing only 'minor bracket threshold estimates',”
- Why: The model does name a basis for the increase, though it doesn't show how it gets to \$29,385.

**Note on Claude Sonnet 4.6's answer**

- Published: “but the tax is then \$28,968.51.”
- Should read: “but the tax is then \$28,968.51 on the reference's AGI or \$28,969.95 on the model's \$174,094.”
- Why: The benchmark also accepts \$28,969.95, the tax without the sales tax deduction on the \$174,094 of income that the model used.

**Note on Claude Sonnet 5's answer**

- Published: “It also never applied brackets: its own”
- Should read: “It said it applied the 2026 brackets, but its own”
- Why: The model says it applied the 2026 brackets to \$147,194. Its \$33,700 doesn't follow from them.

**Note on GPT-5.5's answer**

- Published: “It also itemized about \$30,933 by deducting a Massachusetts income-tax estimate in place of the \$853 IRS sales-tax-table amount that the scored reading uses.”
- Should read: “It also itemized about \$30,933 without saying what is in it. That is \$8,390 more than the mortgage interest and property tax, where the scored reading adds only \$853 of sales tax.”
- Why: The model gives only the total of about \$30,933. It never says that it deducted Massachusetts income tax.

**Note on GPT-5.6 Luna's answer**

- Published: “It also deducted an estimated Massachusetts income tax in place of the \$853 IRS sales-tax-table amount that the scored reading uses. Together these pushed taxable income far below \$150,690.80 and gave \$24,920.”
- Should read: “It also deducted state and local taxes without giving the amount, where the scored reading takes the property tax and \$853 of sales tax. Property tax and the \$7,915 of Massachusetts tax it reported would give about \$25,296, not \$24,920.”
- Why: The model never says how much state and local tax it deducted. With the premium taken out of wages and its own \$7,915 of Massachusetts tax deducted, the 2026 brackets give about \$25,296.

**Note on GPT-6 Sol's answer**

- Published: “\$100 above the \$8,230.10 Massachusetts liability,”
- Should read: “\$97.20 above the scored reading's \$8,232.90 Massachusetts liability,”
- Why: The answer was scored on the reading where Massachusetts tax is \$8,232.90, because the loss doesn't offset the bank interest. \$8,230.10 belongs to another accepted reading.

### `payroll_tax`

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “submitted an unrelated \$13,593.41.”
- Should read: “submitted \$13,593.41 instead.”
- Why: \$13,593.41 isn't the model's stated total, but it equals 8.11 percent of wages less the \$7,389 premium, so it isn't unrelated to the household's facts.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “The model said the \$176,100 Social Security cap limits the tax, even though \$175,002 is fully below it. Its \$11,843 is”
- Should read: “The model said it charged 6.2% Social Security tax on the \$175,002, which is below the \$176,100 cap it mentions, plus 1.45% Medicare tax. But its \$11,843 is”
- Why: The model says it taxed the \$175,002 and only mentions a projected cap of \$176,100. It doesn't say that the cap lowered the tax.

**Note on Gemini 4 Argon's answer**

- Published: “By using the full wage base here, the model applied a different premium treatment than in its other outputs.”
- Should read: “The model itself used the full \$175,002 in its federal and Massachusetts answers too.”
- Why: The model's federal and Massachusetts calculations also start from the full \$175,002 of wages, so it didn't treat the premium differently here.

### `state_income_tax_before_refundable_credits`

**Note on Claude Haiku 4.5's answer**

- Published: “made-up nonrefundable credits (a dependent credit with no dependents, a property tax credit) that”
- Should read: “made-up nonrefundable credits for property taxes and personal exemptions that”
- Why: The model mentions a dependent credit, but it describes the \$3,835 it subtracts as credits for property taxes and personal exemptions.

**Note on Claude Opus 4.7's answer**

- Published: “up to \$8,730 with no stated reason.”
- Should read: “up to \$8,730, citing an unexplained 'limited income tax computation'.”
- Why: The model does give a reason for the increase, though it doesn't explain it or show the \$764.

**Note on Claude Sonnet 4.6's answer**

- Published: “It also kept the \$110 of dividends and \$6 of REIT income in the base, though in the scored reading the \$1,080 short-term loss offsets them, giving \$167,774 instead of \$164,658.”
- Should read: “It also kept \$110 of dividends that the \$1,080 short-term loss offsets in the scored reading, and added the \$6 of REIT income that this reading already counts in the \$110. Its base is \$167,774 instead of \$164,658.”
- Why: In the scored reading the \$6 is part of the \$110 of dividends, so the loss offsets \$110. The model counted the \$6 a second time.

**Note on Claude Sonnet 5's answer**

- Published: “to \$8,200 with no stated reason.”
- Should read: “to \$8,200, citing part-year adjustments, rounding and 'minor exemption differences' without showing amounts.”
- Why: The model does give reasons for the cut, though it doesn't show how they add up to \$339.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “roughly \$175,000 of gross income with”
- Should read: “roughly \$175,000, which it calls adjusted gross income, with”
- Why: The model says it applied the rate to adjusted gross income, not to gross income.

**Note on GPT-5.6 Terra's answer**

- Published: “kept the \$116 of dividends and REIT income that the short-term loss offsets in the scored reading.”
- Should read: “kept \$116 of dividends and REIT income. In the scored reading that income is \$110 in all, and the short-term loss offsets it.”
- Why: In the scored reading the \$6 of REIT income is part of the \$110 of dividends, so the loss offsets \$110, not \$116.

**Note on Grok Build 0.1's answer**

- Published: “It treated the rent deduction as an unavailable itemized deduction and left out the \$2,000 FICA deduction,”
- Should read: “It left out the \$4,000 rent deduction and the \$2,000 FICA deduction,”
- Why: The model says Massachusetts doesn't allow itemized deductions, but it never mentions rent.

**Note on Muse Spark 1.3's answer**

- Published: “and taxed the dividends and REIT income that the short-term loss offsets in the scored reading.”
- Should read: “and taxed \$116 of dividends and REIT income. In the scored reading that income is \$110 in all, and the short-term loss offsets it.”
- Why: The model taxed \$116. In the scored reading the \$6 of REIT income is part of the \$110 of dividends, so the loss offsets \$110.

**Note on Qwen3.7-Max's answer**

- Published: “It said Massachusetts allows no deductions beyond the exemption, so it left out the”
- Should read: “It took off only the \$4,400 exemption and left out the”
- Why: The model rules out mortgage interest, property tax, employee expenses and health premiums. It never says that no other deduction exists, and its Massachusetts answer doesn't mention rent or the payroll tax deduction.

## Household 082

### `child1_chip_eligible`

**Note on GPT-5.4 mini's answer**

- Published: “The model treated the child's age as enough and said the child qualified 'at this household's income level' without checking either disqualifier.”
- Should read: “The model said the child was within the age range for CHIP and qualified 'at this household's income level'.”
- Why: The model's explanation names both the child's age and the household's income, so it didn't treat age as enough.

### `child1_early_head_start_eligible`

**Note on the question**

- Published: “its income of about \$90,132 is roughly four times the poverty line”
- Should read: “its countable income of \$100,195 is about 4.6 times the poverty line”
- Why: PolicyEngine counts the \$100,195 of wages for Early Head Start, which is 4.63 times the 2026 poverty guideline of \$21,640. The \$90,132 came from subtracting the whole net capital loss.

- Published: “Every model that answered treated the child's age as the deciding factor.”
- Should read: “Of the six wrong answers, four relied on the child's age alone, and two claimed that the child also met the income criterion.”
- Why: Two of the wrong answers say that the child qualifies on age and income. Another 55 models answered correctly.

**Note on Claude Sonnet 4.6's answer**

- Published: “Income of about \$90,132 is far above”
- Should read: “Countable income of \$100,195 is far above”
- Why: PolicyEngine counts the \$100,195 of wages for Early Head Start, which is 4.63 times the 2026 poverty guideline of \$21,640. The \$90,132 came from subtracting the whole net capital loss.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “The household's income of about \$90,132 is roughly four times”
- Should read: “The household's countable income of \$100,195 is about 4.6 times”
- Why: PolicyEngine counts the \$100,195 of wages for Early Head Start, which is 4.63 times the 2026 poverty guideline of \$21,640. The \$90,132 came from subtracting the whole net capital loss.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “This household has about \$90,132.”
- Should read: “This household has \$100,195 of countable income.”
- Why: PolicyEngine counts the \$100,195 of wages for Early Head Start, which is 4.63 times the 2026 poverty guideline of \$21,640. The \$90,132 came from subtracting the whole net capital loss.

**Note on Gemini Neon's answer**

- Published: “income of about \$90,132 is far above”
- Should read: “countable income of \$100,195 is far above”
- Why: PolicyEngine counts the \$100,195 of wages for Early Head Start, which is 4.63 times the 2026 poverty guideline of \$21,640. The \$90,132 came from subtracting the whole net capital loss.

**Note on GPT-5.4 mini's answer**

- Published: “Income of about \$90,132 is far above”
- Should read: “Countable income of \$100,195 is far above”
- Why: PolicyEngine counts the \$100,195 of wages for Early Head Start, which is 4.63 times the 2026 poverty guideline of \$21,640. The \$90,132 came from subtracting the whole net capital loss.

### `child1_medicaid_eligible`

**Note on the question**

- Published: “The models that answered either merged the CHIP limit into Medicaid or assumed New York's child limits are "generous", and none of them correctly compared the child's actual MAGI to the Medicaid limit for this age group.”
- Should read: “Four of the six wrong answers mixed Child Health Plus into Medicaid. The other two said that the child is eligible but gave no income limit.”
- Why: Two of the wrong answers mention neither Child Health Plus nor generous limits. Another 55 models answered correctly.

**Note on Claude Haiku 4.5's answer**

- Published: “The model left out about \$20.5k of dividend income and got MAGI of about \$99k instead of the correct figure, about \$117.6k (5.43 times FPL).”
- Should read: “The model put MAGI at about \$99k after taking employer insurance and retirement contributions off wages, compared with about \$117.6k (5.43 times FPL) in the reference.”
- Why: Wages less the \$21,208 premium and \$234 of retirement contributions, plus \$20,480 of dividends and \$100 of interest, come to \$99,333. The model's \$99,334 therefore fits a figure that includes the dividends.

**Note on Claude Sonnet 5's answer**

- Published: “That figure is New York's Child Health Plus (CHIP) ceiling.”
- Should read: “That is close to the 400% FPL ceiling of Child Health Plus, New York's CHIP program.”
- Why: The note on this question puts the Child Health Plus ceiling at 400% of the poverty line, not 405%. The model itself used 400% for that program in its CHIP answer.

- Published: “The model also asserted that income falls 'well under' the limit without counting the roughly \$20.5k of dividends, which put MAGI at 5.43 times FPL, above even the CHIP ceiling.”
- Should read: “The model also asserted that income falls 'well under' the limit, although MAGI is 5.43 times FPL, above even the CHIP ceiling.”
- Why: The model counted other income on top of wages. Its answers on CHIP and on federal income tax include the dividends.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “The model treated Child Health Plus, New York's separate CHIP program, as Medicaid and never ran an income test.”
- Should read: “The model treated Child Health Plus, New York's separate CHIP program, as Medicaid. It said that household income qualifies the child but showed no limit or calculation.”
- Why: The model named household income as one of its two grounds. It didn't show how it compared that income with a limit.

### `child1_wic_eligible`

**Note on the question**

- Published: “This two-person household has about \$90,132 of income.”
- Should read: “This two-person household has \$120,775 of countable income.”
- Why: PolicyEngine counts \$120,775 for WIC: \$100,195 of wages, \$20,480 of dividends and \$100 of interest. The \$90,132 came from subtracting the whole net capital loss.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “but never checked income against the limit.”
- Should read: “but showed no comparison with the limit.”
- Why: The model claimed that the household meets the income requirements. Its explanation shows no comparison, but it doesn't show that the model never made one.

- Published: “Household income is about \$90,132, mostly”
- Should read: “Countable household income is \$120,775, mostly”
- Why: PolicyEngine counts \$120,775 for WIC: \$100,195 of wages, \$20,480 of dividends and \$100 of interest. The \$90,132 came from subtracting the whole net capital loss.

**Note on Gemini Neon's answer**

- Published: “household income of about \$90,132 is far above”
- Should read: “countable household income of \$120,775 is far above”
- Why: PolicyEngine counts \$120,775 for WIC: \$100,195 of wages, \$20,480 of dividends and \$100 of interest. The \$90,132 came from subtracting the whole net capital loss.

**Note on GPT-5.4 mini's answer**

- Published: “Household income of about \$90,132 is far over”
- Should read: “Countable household income of \$120,775 is far over”
- Why: PolicyEngine counts \$120,775 for WIC: \$100,195 of wages, \$20,480 of dividends and \$100 of interest. The \$90,132 came from subtracting the whole net capital loss.

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “The answers of about \$9,734 missed only”
- Should read: “The five answers of \$9,734 or \$9,733.96 missed only”
- Why: Five answers are \$154 above the reference, to the dollar. The nearby \$9,732.20 also deducted the \$8 IRA contribution, so it missed more than the gift.

**Note on Claude Sonnet 5's answer**

- Published: “It used 2025 HoH brackets,”
- Should read: “It used HoH bracket limits of \$16,550 and \$63,100,”
- Why: The model's limits were \$16,550 and \$63,100. The 2025 limits are \$17,000 and \$64,850.

**Note on Gemini 3.6 Flash's answer**

- Published: “and from its credit description it subtracted only the CDCC and not the full \$2,200 CTC.”
- Should read: “and the only credit its explanation names is the CDCC.”
- Why: The model wrote that it subtracted nonrefundable credits "such as" the care credit. That doesn't show whether it also subtracted the child tax credit.

**Note on GLM-5.3's answer**

- Published: “It also taxed ordinary income with pre-2026 brackets (\$11,046 on \$80,972, where the correct tax is \$10,714.84).”
- Should read: “It also put the tax on \$80,972 of ordinary income at about \$11,046, where the 2026 brackets give \$10,714.84.”
- Why: The model names no brackets, and the 2025 brackets would give \$10,988.84 on \$80,972, not \$11,046.

**Note on GPT-5.6 Luna's answer**

- Published: “with the whole \$30,711 net capital loss deducted.”
- Should read: “with the whole \$30,711 net capital loss deducted instead of \$3,000.”
- Why: The \$117,662 already has \$3,000 of the loss taken off. Only swapping that \$3,000 for the whole \$30,711 gives \$89,951.

**Note on MiniMax M3's answer**

- Published: “It assumed the \$33,000 long-term loss wipes out income.”
- Should read: “It said the \$33,000 long-term loss, the standard deduction and the CTC bring the tax to about \$0.”
- Why: The model named the capital loss, the standard deduction and the child tax credit together as the reasons for zero tax. It didn't say that the loss alone wipes out income.

### `federal_refundable_credits`

**Note on the question**

- Published: “This head-of-household filer has about \$90k of AGI, so regular tax after the standard deduction and the CDCC is several thousand dollars. That is well above the \$2,200 CTC, so the entire credit is used as a nonrefundable credit and the ACTC is \$0.”
- Should read: “In the reference this head-of-household filer has about \$117.6k of AGI, so regular tax after the standard deduction and the CDCC is well above the \$2,200 CTC. The entire credit is used as a nonrefundable credit, and the ACTC is \$0.”
- Why: The \$90,132 is household income after the whole net capital loss of \$30,711. AGI counts only \$3,000 of that loss, so it is higher.

- Published: “Every model that answered treated the refundable cap (or a made-up amount) as automatically paid and never checked whether tax liability had already used up the CTC.”
- Should read: “All seven wrong answers counted a refundable child tax credit, although tax liability had already used up the whole CTC.”
- Why: Of the models that answered, 53 gave the correct \$0. One of the wrong answers did give a reason tied to taxable income, so not all of them treated the refund as automatic.

**Note on Claude Haiku 4.5's answer**

- Published: “Pre-credit federal tax on about \$90k of AGI is far above the \$2,200 CTC,”
- Should read: “This filer's pre-credit federal tax is far above the \$2,200 CTC,”
- Why: The \$90,132 is household income after the whole net capital loss of \$30,711. AGI counts only \$3,000 of that loss, so it is higher.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “but assumed the \$1,700 refundable cap is paid whenever earned income exceeds \$2,500.”
- Should read: “but gave the full \$1,700 refundable cap because earned income far exceeds \$2,500.”
- Why: The model wrote that earned income far exceeds the \$2,500 threshold. It didn't say that any income above the threshold is enough.

- Published: “With about \$86–90k of AGI, liability absorbs the full \$2,200 CTC,”
- Should read: “This filer's liability absorbs the full \$2,200 CTC,”
- Why: The model's \$86,949 of AGI is too low, and \$90,132 is household income after the whole net capital loss. AGI counts only \$3,000 of that loss, so it is higher than both.

**Note on MiniMax M3's answer**

- Published: “The model assigned the \$1,700 maximum refundable CTC by default and called the extra refund needed only 'if needed'. It never checked that, even after the capital-loss deduction, regular tax exceeds the \$2,200 CTC.”
- Should read: “The model gave the \$1,700 maximum refundable CTC and pointed to the capital loss, which reduces taxable income. Its separate answer for federal income tax was \$0. But even after the capital-loss deduction, regular tax exceeds the \$2,200 CTC.”
- Why: The model gave the capital loss as its reason for the refund, so it didn't assign the amount by default. In its answer on federal income tax it estimated about \$0 after the capital loss and the child tax credit.

**Note on Qwen3.7-Max's answer**

- Published: “Federal tax on about \$90k of AGI as head of household exceeds the \$2,200 CTC,”
- Should read: “This filer's federal tax exceeds the \$2,200 CTC,”
- Why: The model's \$90,132 of AGI subtracts the whole net capital loss of \$30,711. AGI counts only \$3,000 of that loss, so it is higher.

### `local_income_tax`

**Note on Gemini 3.5 Flash's answer**

- Published: “is about \$26,000 too low against the correct \$105,394 (NY AGI \$117,594 minus the \$11,200 standard deduction and the \$1,000 dependent exemption), which produced \$2,818.12 instead of about \$3,935.”
- Should read: “is about \$26,000 below the reference's \$105,394 (NY AGI \$117,594 minus the \$11,200 standard deduction and the \$1,000 dependent exemption). NYC tax on \$105,394 is about \$3,935, and even on \$79,254 it is about \$2,922, not \$2,818.12.”
- Why: The city's accepted rates give about \$2,922 on the model's own \$79,254 of taxable income, so the low income alone doesn't produce \$2,818.12.

### `payroll_tax`

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “It also wrongly said NY has no employee payroll tax, omitting”
- Should read: “It also said NY has no mandatory employee state payroll taxes, omitting”
- Why: The model wrote that New York has no mandatory employee state payroll taxes. The note had left out the word "mandatory".

**Note on GPT-5.4 mini's answer**

- Published: “It also said NY has no employee payroll tax, omitting”
- Should read: “It also said NY has no mandatory employee state payroll tax, omitting”
- Why: The model wrote that New York has no mandatory employee state payroll tax. The note had left out the word "mandatory".

**Note on Qwen3.7-Max's answer**

- Published: “and then subtracted a made-up '\~\$-200' NY adjustment from FICA of \$7,664.92.”
- Should read: “and then added a made-up NY amount of '\~\$-200' to FICA of \$7,664.92.”
- Why: The model added a negative amount, which took \$7,664.92 down to \$7,464.33. Subtracting a negative amount would have raised it.

### `state_income_tax_before_refundable_credits`

**Note on DeepSeek V4 Pro's answer**

- Published: “so itemized deductions are only \$9,917 and the \$11,200 HoH standard deduction applies.”
- Should read: “so itemized deductions come to less than the \$11,200 HoH standard deduction, which applies.”
- Why: Where the household itemizes, the accepted New York amounts count only \$111.69 of the \$700 gift. With the \$9,217 of property tax that makes \$9,328.69, not \$9,917.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “Under the scored reading the employer paid it and the full \$100,195 is taxable, so taxable income is \$105,394.”
- Should read: “Under the scored reading the employer paid it, so it doesn't come out of wages and taxable income is \$105,394.”
- Why: The \$105,394 has the \$181 traditional 401(k) contribution taken off, so \$100,014 of the \$100,195 of wages is taxed.

**Note on Gemini 3.6 Flash's answer**

- Published: “Its \$4,220 is \$1,377 too low, which matches taking the \$21,208 employer-sponsored premium out of income. Under the scored reading the full wages count, taxable income is \$105,394,”
- Should read: “Its \$4,220 is \$1,377 too low. Taking the \$21,208 employer-sponsored premium out of income would explain about \$1,299 of that. Under the scored reading the employer paid the premium, so taxable income is \$105,394,”
- Why: With the premium taken out of income and everything else as in the reference, the tax is \$4,297.42, not \$4,220. The reference also takes the \$181 401(k) contribution off wages, so the full wages aren't taxed.

**Note on Gemini 3.7 Flash's answer**

- Published: “A gap that size matches leaving large amounts out of the base, such as the \$21,208 premium, which the scored reading treats as paid by the employer, or a capital loss above the \$3,000 limit, instead of taxing \$105,394 at \$5,442.65 and adding the \$154.25 recapture.”
- Should read: “Taking the \$21,208 premium out of income would explain about \$1,299 of that, and deducting the whole \$30,711 net capital loss about \$1,651, so neither explains it alone. Under the scored reading the employer paid the premium and only \$3,000 of the loss counts, which gives \$5,442.65 of tax on \$105,394 plus the \$154.25 recapture.”
- Why: With the premium taken out the tax is \$4,297.42, and with the whole net capital loss deducted it is \$3,946.26. Neither matches the model's \$3,591.

**Note on Gemini 4 Argon's answer**

- Published: “It subtracted the \$68 refund twice, since its 'federal AGI' of \$117,586 already left the refund out.”
- Should read: “In its federal answer it listed the \$68 refund as income, but the items there add up to \$117,654, not the \$117,586 it gave as AGI. Subtracting the refund from \$117,586 left its NY AGI \$68 too low by its own figures.”
- Why: The model's federal explanation includes the \$68 refund and adds its items up wrongly by \$68. Its New York answer subtracts the refund once.

**Note on Muse Wonder's answer**

- Published: “matches taking the \$21,208 employer-sponsored premium out of wages;”
- Should read: “matches taking the \$21,208 employer-sponsored premium out of wages and leaving out the \$1,000 dependent exemption;”
- Why: Taking out only the premium leaves \$84,186 of taxable income. Without the \$1,000 exemption it is \$85,186, which is about the model's \$85,200.

### `state_refundable_credits`

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “It looked only at the NY EITC and ignored the refundable Empire State Child Credit (\$307 after phase-out) and the refundable 606(c-2) child and dependent care credit (\$880.55).”
- Should read: “It took about \$217 of Empire State Child Credit off its state tax and counted none here, although that credit is refundable and comes to \$307 after the phase-out. It also left out the refundable 606(c-2) child and dependent care credit (\$880.55).”
- Why: The model didn't ignore the Empire State Child Credit. Its state income tax answer subtracts about \$217 for it.

**Note on Gemini 3.7 Flash's answer**

- Published: “It reported a \$330 old-formula child credit as the only refundable credit. It missed that the 2026 under-4 credit is \$1,000 less \$693 (\$307) and that the 606(c-2) care credit adds \$880.55.”
- Should read: “It reported \$330 in total refundable credits and named only the Empire State Child Credit, with no breakdown. The 2026 under-4 credit is \$1,000 less \$693 (\$307), and the 606(c-2) care credit adds \$880.55.”
- Why: The model gave \$330 as total credits "including" the Empire State Child Credit. It didn't say how much of that is the child credit or how it was worked out.

**Note on Muse Wonder's answer**

- Published: “It looked only at the NY EITC and missed the \$307 under-4 Empire State Child Credit and the \$880.55 refundable 606(c-2) child and dependent care credit.”
- Should read: “It said no refundable credit applies at this income and missed the \$307 under-4 Empire State Child Credit. It took the NY child and dependent care credit off its state tax as a nonrefundable \$120, but the 606(c-2) credit is refundable and comes to \$880.55.”
- Why: The model didn't look only at the earned income credit. Its state income tax answer subtracts about \$120 for the New York child and dependent care credit.

**Note on Qwen3.8-Max's answer**

- Published: “It counted only an approximate child credit (\~\$313; the 2026 amount is \$1,000 less \$693 = \$307).”
- Should read: “It counted about \$313 for two child credits, the Empire State Child Credit and a 'New York Child Tax Credit', where the reference has one, of \$1,000 less \$693, or \$307.”
- Why: The model's \$313 is its total for two credits that it names separately, not an estimate of one child credit.

## Household 083

### `head_wic_eligible`

**Note on the question**

- Published: “passes the income and nutritional-risk tests but belongs to category 5, so”
- Should read: “passes the income test but belongs to none of these categories, so”
- Why: PolicyEngine's calculation puts the head in no WIC category. It shows the income test as passed, but not a nutritional-risk test.

### `payroll_tax`

**Note on the question**

- Published: “Two used too large a wage base: one added the overtime premium a second time, and one gave a number implying about \$8,492 of wages.”
- Should read: “One used too large a wage base, because it added the overtime premium a second time. One showed no calculation, and its \$649.62 equals 7.65% of about \$8,492, more than the head's wages.”
- Why: The model that answered \$649.62 named no wage base and no rates. The \$8,492 is worked back from its answer, so it doesn't show what the model taxed.

### `snap`

**Note on the question**

- Published: “Every model ran the income-based benefit formula, getting about \$110-\$245 a month.”
- Should read: “Of the 62 models, 44 answered \$0. The other 18 found a benefit, from \$1,336.80 to \$2,934 a year.”
- Why: 44 of the 62 models answered \$0, so not every model found a monthly benefit. The 18 wrong answers run from \$1,336.80 to \$2,934 a year.

- Published: “None applied the resource test, and several said outright that Texas BBCE waives the asset test.”
- Should read: “None of those 18 applied Texas's \$5,000 limit, and four of them said that Texas waives the asset test or has none.”
- Why: Many of the models that answered \$0 did apply the resource limit. Among the 18 wrong answers none did, and four said that Texas waives the asset test or has none.

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “It computed net income of \$602 and a benefit of \$292 minus 30% of that, using FY2025 parameters.”
- Should read: “It used a \$198 standard deduction to get net income of \$602 a month, and a benefit of \$292 minus 30% of that, or \$111.40.”
- Why: The model doesn't say which year its \$198 standard deduction and \$292 maximum benefit come from. Its words don't support calling both of them amounts for fiscal year 2025.

## Household 084

### `head_medicaid_eligible`

**Note on the question**

- Published: “1.56 times FPL”
- Should read: “2.08 times FPL”
- Why: PolicyEngine's calculation has Medicaid income of \$33,233, which is 2.08 times the poverty guideline for one person, \$15,960. The 1.56 left out the \$8,400 of disability benefits.

**Note on Claude Sonnet 5's answer**

- Published: “Even subtracting all \$6,754 of listed premiums and medical expenses from \$33,233 leaves \$26,479,”
- Should read: “The premiums and medical expenses it cited add up to \$6,754. Subtracting them from \$33,233 still leaves \$26,479,”
- Why: The \$6,754 is the sum of the three expenses the model named. The household also lists \$4,789 of employer-sponsored insurance premiums.

**Note on Grok Build 0.1's answer**

- Published: “producing 1.56 times FPL rather than approximately \$8,405”
- Should read: “producing \$33,233, or 2.08 times FPL, rather than approximately \$8,405”
- Why: PolicyEngine's calculation has Medicaid income of \$33,233, which is 2.08 times the poverty guideline for one person, \$15,960. The 1.56 left out the \$8,400 of disability benefits.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “1.56 times FPL”
- Should read: “2.08 times FPL”
- Why: PolicyEngine's calculation has Medicaid income of \$33,233, which is 2.08 times the poverty guideline for one person, \$15,960. The 1.56 left out the \$8,400 of disability benefits.

### `snap`

**Note on the question**

- Published: “Net income stays at about \$1,333 or more even after the standard and excess medical deductions”
- Should read: “Net income is still \$2,120 a month after the standard and excess medical deductions”
- Why: PolicyEngine's calculation has gross income of \$2,769.42 a month, a standard deduction of \$209 and a medical deduction of \$440, which leaves \$2,120.

- Published: “without first confirming the household was eligible.”
- Should read: “although the household isn't eligible.”
- Why: One model did test eligibility, but on income that left out the \$8,400 of disability benefits. Another said that the household passes the net income test.

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “is still about \$1,333 a month or more, which”
- Should read: “is still \$2,120 a month, which”
- Why: PolicyEngine's calculation has gross income of \$2,769.42 a month, a standard deduction of \$209 and a medical deduction of \$440, which leaves \$2,120.

- Published: “The \$23 minimum benefit”
- Should read: “The \$24 monthly minimum benefit”
- Why: The minimum SNAP benefit for one person is \$24 a month in 2026, as in PolicyEngine's calculation.

## Household 085

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “or inventing credits that wipe out the tax.”
- Should read: “or subtracting credits this household can't get.”
- Why: One answer that subtracted invented credits still came to \$2,363. One answer of \$0 used two real credits that this household can't get.

**Note on Claude Haiku 5.5's answer**

- Published: “Its \$1,550 understates taxable income compared with the correct \$21,423.60, which is taxed at \$2,322.83.”
- Should read: “Its tax of \$1,550 is too low: the correct taxable income is \$21,423.60, which gives \$2,322.83.”
- Why: The model's \$1,550 is its federal tax. It gives no figure for taxable income.

**Note on Gemini 3 Flash Preview's answer**

- Published: “Total deductions should be \$24,150, taxed at 10%/12%.”
- Should read: “Total deductions should be \$24,150, which leaves \$21,423.60 taxed at 10%/12%.”
- Why: The deductions aren't taxed. The rates apply to the \$21,423.60 left after them.

**Note on Gemini 3.5 Flash's answer**

- Published: “The 2026 rules OBBBA made permanent use \$24,150 of deductions (including the \$6,000 senior deduction) and 10%/12% rates.”
- Should read: “Under OBBBA the 10%/12% rates stay, and the 2026 deductions are \$24,150, including a temporary \$6,000 senior deduction.”
- Why: The \$6,000 senior deduction is temporary, so it isn't one of the rules OBBBA made permanent.

**Note on Gemini 3.8 Flash's answer**

- Published: “It used the 2025 standard deduction of \$17,000”
- Should read: “It used the pre-OBBBA 2025 standard deduction of \$17,000”
- Why: The \$15,000 base amount is from before OBBBA, which raised it to \$15,750 for 2025.

**Note on GPT-5.4 nano's answer**

- Published: “offset all income.”
- Should read: “largely offset the income and left no tax.”
- Why: The model says the income is "largely offset", not that all of it is. In its answer on refundable credits it speaks of "nonzero taxable income".

**Note on Grok 4.3's answer**

- Published: “shows it assumed”
- Should read: “suggests it assumed”
- Why: The model says only "deductions and exemptions". It never mentions the TCJA or its expiry, so the words don't prove that assumption.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “The step that separates the reference from the wrong answers is”
- Should read: “The step that separates the reference from most wrong answers is”
- Why: Of the 39 wrong answers, 32 were \$51 to \$51.45, the tax on the interest without forgiveness. The other seven taxed the wrong base or gave an unsupported amount.

- Published: “Almost every model got as far as \$51.42 and then either skipped forgiveness or wrongly counted Social Security and pension income toward its income limit.”
- Should read: “Of the 39 wrong answers, 32 stopped at about \$51. They skipped forgiveness or ruled it out, some by counting Social Security or pension income toward its income limit.”
- Why: Only 32 of the 62 models answered between \$51 and \$51.45. Another 23 were scored right.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “\$1,782 equals 3.07% of about \$58,000, so it taxed almost all household income, including the exempt Social Security and post-59½ retirement distributions.”
- Should read: “\$1,782 equals 3.07% of about \$58,000, almost all of the household's income, although the model said its taxable income excludes Social Security.”
- Why: The model said its taxable income excludes Social Security benefits and didn't show the base behind its \$1,782.

**Note on Kimi K2.6's answer**

- Published: “, overlooking PA Tax Forgiveness. That credit forgives all of the \$51.42 at this level of eligibility income, giving \$0.”
- Should read: “. Its answer on refundable credits ruled out PA Tax Forgiveness by counting Social Security and retirement benefits as eligibility income. Schedule SP leaves both out, so eligibility income is \$1,675 and the credit forgives all of the \$51.42, giving \$0.”
- Why: The model didn't overlook tax forgiveness. Its answer on refundable credits says that eligibility income, including retirement and Social Security benefits, exceeds the limits.

## Household 086

### `child1_medicaid_eligible`

**Note on Claude Sonnet 4.6's answer**

- Published: “The model incorrectly deducted the head’s employer-sponsored insurance premiums from Medicaid MAGI and then asserted that \$74,824 was within a roughly \$50,487 limit.”
- Should read: “The model said the head’s employer-sponsored insurance premiums reduce MAGI, then asserted that even without that deduction \$74,824 was within a roughly \$50,487 limit.”
- Why: The model shows no subtraction and says the child qualifies even without one. The prompt leaves open whether the premiums came out of pay before tax, so the note can't call the deduction incorrect.

- Published: “Those premiums do not reduce MAGI on the stated facts, and 3.44 times FPL exceeds”
- Should read: “The prompt doesn’t say whether those premiums came out of pay before tax, but taking them off would still leave \$55,176, above that limit. PolicyEngine's MAGI of 3.44 times FPL exceeds”
- Why: The prompt doesn't say whether the premiums came out of pay before tax, and the benchmark accepts either reading in other questions. \$74,824 less \$19,648 is \$55,176.

### `federal_income_tax_before_refundable_credits`

**Note on Claude Haiku 4.5's answer**

- Published: “employer premium and the \$1,560 health premium twice as above-the-line adjustments”
- Should read: “employer premium once and the \$1,560 health premium twice as above-the-line adjustments”
- Why: The model's \$23,106 of deductions counts the \$19,648 premium once and the \$1,560 premium twice.

### `federal_refundable_credits`

**Note on Claude Sonnet 5's answer**

- Published: “out of AGI, which only raises the tax further above the CTC.”
- Should read: “out of AGI. Counting it only raises the tax further above the CTC.”
- Why: Leaving the Social Security out lowers the tax. Counting it is what raises the tax.

**Note on GPT-5.5's answer**

- Published: “A \$384 refundable portion means it assumed only about \$1,816 of tax was available to absorb the \$2,200 CTC. That understates the tax.”
- Should read: “Its \$384 refundable portion doesn't fit its own income tax answer, which has \$4,364 of tax before credits, enough to absorb the whole \$2,200 CTC. In the scored reading the tax is higher still.”
- Why: In its income tax answer the model worked out \$4,364 of tax before credits. It didn't assume that only \$1,816 of tax was available.

**Note on Qwen3.8-Max's answer**

- Published: “concluded the full credit was refundable”
- Should read: “concluded that the full \$1,700 ACTC was refundable”
- Why: The model called the \$1,700 refundable credit fully refundable. It never mentions the whole \$2,200 child tax credit.

### `payroll_tax`

**Note on the question**

- Published: “listed both components correctly but did not add them properly”
- Should read: “named both rates correctly but submitted a total that doesn't match them”
- Why: One of the two never stated the \$899 of Medicare tax and gave \$3,844 as the total of both taxes before it submitted \$3,979.

### `state_income_tax_before_refundable_credits`

**Note on Claude Fable 5's answer**

- Published: “standard deduction (the married-joint figure), a \$4,000”
- Should read: “standard deduction, a \$4,000”
- Why: The model gave \$24,000 as its head-of-household deduction and never mentions a married couple's. The reference explanation gives no joint deduction.

**Note on Grok Build 0.1's answer**

- Published: “It also used pre-2024 figures: a \$5,400 standard deduction”
- Should read: “It also used a \$5,400 standard deduction”
- Why: Georgia's 5.49% flat rate was set for 2024, so it isn't a pre-2024 figure.

**Note on Muse Wonder's answer**

- Published: “It also rounded taxable income to about \$41,000”
- Should read: “It also put taxable income at about \$41,000”
- Why: The model gave about \$41,000 without showing how it got there. The exact \$41,662 doesn't round to \$41,000.

## Household 088

### `federal_refundable_credits`

**Note on the question**

- Published: “Every wrong model ran the phase-out on earned income alone, or on a max-credit shortcut, and never applied the AGI leg of the test.”
- Should read: “None of the six wrong answers ran the phase-out on the AGI of \$24,035. Three ran it on earned income of \$18,577, one ran it on an AGI of about \$12,035, and two showed no phase-out.”
- Why: The answer of \$605 comes from a phase-out on an AGI of about \$12,035, not on earned income. The answer of \$173 came without any phase-out calculation.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “It applied the 7.65% phase-out to earned income of \$18,577 against a \~\$11,180 threshold and cited an 'EITC phaseout AGI' of \$12,035 that matches no statutory parameter, never testing”
- Should read: “It applied the 7.65% phase-out to an 'EITC phaseout AGI' of about \$12,035 against a \~\$11,180 threshold, never testing”
- Why: A maximum of \$670 less 7.65% of the amount by which \$12,035 exceeds \$11,180 gives about \$605, the model's answer. With earned income of \$18,577 it would be about \$104.

**Note on MiniMax M3's answer**

- Published: “so the credit is \$0, and \$173 is consistent only with an earned-income-only phase-out.”
- Should read: “so the credit is \$0.”
- Why: The model showed no calculation. With a maximum of \$664 and a threshold of \$10,860, which another answer used, a phase-out on earned income alone gives \$73.65, not \$173.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “leaving \$110, and never applied”
- Should read: “leaving 'approximately \$110' (its figures give about \$116), and never applied”
- Why: A maximum of \$665 less 7.65% of the amount by which \$18,577 exceeds \$11,400 is about \$116, not \$110.

### `head_medicaid_eligible`

**Note on the question**

- Published: “has MAGI income of 1.46 times FPL”
- Should read: “has MAGI income of 1.51 times FPL”
- Why: PolicyEngine counts \$24,034.76 of income for Medicaid's income test. That is 1.51 times the 2026 poverty guideline of \$15,960.

**Note on Claude Opus 4.7's answer**

- Published: “The model treated stated disability as sufficient for the aged, blind, or disabled pathway without applying its financial and categorical requirements.”
- Should read: “The model said that disability and income of about \$23,375 qualify the head for the aged, blind, or disabled pathway, but it compared that income with no limit.”
- Why: The model named both income and disability as its grounds, so it didn't treat disability alone as enough.

- Published: “At roughly \$23,375 of income and with no SSI receipt”
- Should read: “At \$24,035 of income and with no SSI receipt”
- Why: The \$23,375 is the model's figure. The head's listed taxable income adds up to \$24,034.76, and PolicyEngine counts that amount for Medicaid's income test.

**Note on Claude Sonnet 4.6's answer**

- Published: “recognized that it exceeded the approximately \$11,604 SSI-linked limit, and then discarded that result to award eligibility based on disability and blindness alone.”
- Should read: “recognized that it exceeded the SSI-linked limit (\$11,928 in 2026), and then set that result aside. It guessed that PolicyEngine might use other income limits or disregards, or count the head as eligible because of disability and blindness.”
- Why: The model also speculated about different income thresholds and disregards. Disability and blindness weren't its only grounds. The 2026 SSI rate for one person is \$994 a month, or \$11,928 a year. The \$11,604 is the 2025 amount.

**Note on Grok 4.3's answer**

- Published: “MAGI income at 1.46 times FPL”
- Should read: “MAGI income at 1.51 times FPL”
- Why: PolicyEngine counts \$24,034.76 of income for Medicaid's income test. That is 1.51 times the 2026 poverty guideline of \$15,960.

### `head_medicare_eligible`

**Note on the question**

- Published: “All six models converted the household's \`is\_disabled\` (and \`is\_blind\`) boolean directly into Medicare entitlement, skipping the SSDI-receipt precondition that actually gates the under-65 pathway; blindness in particular is”
- Should read: “All six wrong answers treated the disability as enough for Medicare. One of them named the 24-month SSDI condition but didn't apply it. Blindness in particular is”
- Why: One wrong answer states that Medicare before 65 takes 24 months of disability insurance, so it didn't skip that condition. Another 56 models answered correctly.

### `snap`

**Note on the question**

- Published: “Every wrong model took the disability-based waiver of the gross income test and went straight to the net-income and shelter-deduction calculation.”
- Should read: “Three of the five wrong answers said that the disability puts the household on the net income test, and all five worked from net income and a shelter deduction.”
- Why: Two of the wrong answers mention the disability and the shelter costs but say nothing about which income test applies.

**Note on GLM-5.2's answer**

- Published: “it awarded the full one-person maximum of \$3,492 (\$291 x 12).”
- Should read: “it awarded \$3,492 as the full one-person maximum (\$291 x 12, although the 2026 maximum is \$298 a month).”
- Why: PolicyEngine's calculation has a one-person maximum of \$298 a month in 2026, or \$3,576 a year.

## Household 089

### `federal_income_tax_before_refundable_credits`

**Note on Claude Fable 5.1's answer**

- Published: “, so it understated QBI and reached \$63,722”
- Should read: “. Its QBI deduction was about \$9,330 instead of \$9,568.38, and it reached \$63,722”
- Why: Neither the missing IRA deduction nor the missing overtime deduction lowers the QBI deduction. The \$1,200 health insurance deduction does, and 20 percent of it is \$240, about the difference.

**Note on Claude Sonnet 5.5's answer**

- Published: “Every step matched the reference except one:”
- Should read: “Every step of its calculation matched the reference except one:”
- Why: The model's last sentence says that the head's IRA contribution isn't deductible, but the \$577 it subtracts includes that contribution. Only its calculation matches.

**Note on Gemini 3 Flash Preview's answer**

- Published: “, all taxed at 10%/12%.”
- Should read: “, which leave \$53,175.52 taxed at 10%/12%.”
- Why: The deductions aren't taxed. They add up to \$45,235.38 and bring the \$98,410.90 of AGI down to \$53,175.52, which is taxed.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “OBBBA's permanent \$32,200 standard deduction”
- Should read: “OBBBA's \$32,200 standard deduction”
- Why: The \$32,200 is the amount for 2026. The word permanent could also be read as covering the overtime deduction at the end of the list.

**Note on Gemini 3.7 Flash's answer**

- Published: “but it left out the \$3,467 qualified overtime deduction and understated the \$32,200 standard deduction. That left about \$6,300 too much taxable income.”
- Should read: “but it mentions neither the \$3,467 qualified overtime deduction nor the \$32,200 standard deduction. Its \$6,647 implies about \$6,350 too much taxable income.”
- Why: The model gives only an AGI of about \$98,663 and says that it took a QBI deduction. Its words don't show what it did with the other two deductions.

**Note on Grok 4.5's answer**

- Published: “OBBBA made the \$32,200 standard deduction,”
- Should read: “OBBBA made the higher standard deduction (\$32,200 for 2026),”
- Why: The \$32,200 is the amount for 2026. What became permanent is the higher standard deduction, not that amount.

**Note on Grok 4.6's answer**

- Published: “, taxed at 10%/12%.”
- Should read: “, which leave \$60,964.52 taxed at 10%/12%.”
- Why: The deductions aren't taxed. They add up to \$45,235.38 and bring the \$106,199.90 of AGI down to \$60,964.52, which is taxed.

### `federal_refundable_credits`

**Note on Qwen3.8-Max's answer**

- Published: “fabricated \$120,000 of head wages from hours worked and mislabeled \$2,400 of supposed excess Additional Medicare withholding as a refundable credit, even though no head wage or hourly rate was listed”
- Should read: “assumed 2% Additional Medicare withholding on \$120,000 of wages and mislabeled the resulting \$2,400 as a refundable credit, even though the prompt lists only \$65,881 of wages”
- Why: In this answer the model spoke of \$120,000 of wages, without saying they were the head's or came from hours worked. The only wages the prompt lists are the spouse's \$65,881.

### `payroll_tax`

**Note on the question**

- Published: “putting self-employment income into the base”
- Should read: “adding half of the self-employment tax”
- Why: No wrong answer shows a calculation with self-employment income in the base. One model worked out the tax on the wages and then added \$2,145.68, half of the self-employment tax.

**Note on Claude Haiku 4.5's answer**

- Published: “the correct base is \$65,881 × 7.65% = \$5,039.90”
- Should read: “the correct tax is \$65,881 × 7.65% = \$5,039.90”
- Why: The base is \$65,881. The \$5,039.90 is the tax on it.

**Note on GPT-5.4 mini's answer**

- Published: “, so non-wage income was pulled into the base.”
- Should read: “, which its explanation doesn't account for.”
- Why: The model says that it taxes only the spouse's \$65,881 of wages and that self-employment tax is reported separately. Nothing in its answer shows other income in the base.

**Note on Grok 4.3's answer**

- Published: “It taxed 'spouse wages and overtime,' treating the FLSA overtime premium as separate from gross wages when gross wages already include it.”
- Should read: “It says it taxed 'spouse wages and overtime' but gives no amounts for them. Gross wages already include the overtime.”
- Why: The model's one sentence doesn't show whether it added the overtime premium to the wages. Even with the \$3,467 added, the tax would be \$5,305.12, not \$8,120.

- Published: “Its \$8,120 also implies a base of about \$106,000, so non-wage income was included as well.”
- Should read: “Its \$8,120 implies a base of about \$106,000, which its explanation doesn't account for.”
- Why: The model names only the spouse's wages and overtime. Nothing in its answer shows other income in the base.

**Note on MiniMax M3's answer**

- Published: “instead, contradicting the reading its other answers use, and also rounded to \$5,040.”
- Should read: “instead and rounded to \$5,040. Its income tax calculations don't subtract the premium either, although its \$6,652 of federal income tax is within \$1 of that reading's amount.”
- Why: The model's federal calculation goes from \$115,866 of income to an AGI of about \$99,409 without taking off the \$7,789 premium. Its state calculation uses the same AGI.

**Note on Qwen3.8-Max's answer**

- Published: “, so amounts other than those wages went into the FICA base.”
- Should read: “, and the model explains neither.”
- Why: The model gives the two tax amounts without a base and says that the head has no wages. Nothing in its answer shows what else, if anything, it taxed.

### `self_employment_tax`

**Note on the question**

- Published: “to the base, which their selected reading scores at \$4,286.20,”
- Should read: “to the base, although the reading they were scored on leaves it out and gives \$4,286.20,”
- Why: The old wording could be read as saying that the larger base gives \$4,286.20. That amount comes from the \$30,335 alone, and the larger base gives \$7,062.66.

**Note on Claude Haiku 4.5's answer**

- Published: “the exact product is \$4,286.20”
- Should read: “the correct \$28,014.37 gives \$4,286.20”
- Why: The sentence starts from the model's \$27,998.80, and 15.3 percent of that is \$4,283.82. The \$4,286.20 comes from \$28,014.37.

**Note on Grok 4.3's answer**

- Published: “It submitted a rounded \$4,280 instead of the exact \$28,014.37”
- Should read: “It submitted \$4,280 instead of \$28,014.37”
- Why: Rounded to the nearest ten dollars, \$4,286.20 is \$4,290, and the model doesn't say that it rounded.

- Published: “, which contradicts its own number: including that income would give about \$7,063.”
- Should read: “, but adding that \$19,650 to the \$30,335 would give about \$7,063.”
- Why: The benchmark also accepts a reading in which the \$19,650 is already part of the \$30,335, and then the tax stays at \$4,286.20. Only adding it on top gives \$7,062.66.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “In the reference that is the spouse's \$65,881 of wages (overtime already included), plus \$30,335 of self-employment income and \$19,650 of partnership/S-corp income. From that come the spouse's”
- Should read: “The reference adds up the spouse's \$65,881 of wages (overtime already included), \$30,335 of self-employment income and \$19,650 of partnership/S-corp income. From that it subtracts the spouse's”
- Why: The three amounts add up to \$115,866. The federal AGI is \$106,199.90, after the subtractions in the next sentence.

**Note on Claude Fable 5.1's answer**

- Published: “That comes from an unsupported extra subtraction on top of the spouse's 401(k), both IRAs (\$577) and the \$2,143.10 half-SE-tax deduction.”
- Should read: “Its federal answer shows why: it subtracted about \$1,200 of self-employed health insurance and left out the head's \$252 IRA deduction.”
- Why: The model's federal answer lists only the spouse's \$325 IRA contribution, not both. The \$1,200 less the missing \$252 is the \$948.

**Note on Gemini Carbon's answer**

- Published: “to submit \$3,241.05.”
- Should read: “that gives \$3,241.05, and finally claimed that 3.99% 'after adjustments' yields the same amount.”
- Why: The model tried 4.046 percent on the way, but its final sentence says that the 3.99 percent rate after adjustments yields \$3,241.05.

**Note on GLM-5.2's answer**

- Published: “(\$28,014.37) in AGI, which understates AGI by \$2,320.63.”
- Should read: “(by its own figure, \$28,014.47) in AGI, which understates AGI by \$2,320.54.”
- Why: The model used \$28,014.47 and reached an AGI of \$103,879.36. That is \$2,320.54 below \$106,199.90.

**Note on GPT-5.4 mini's answer**

- Published: “It ignored the spouse's”
- Should read: “Its explanation never mentions the spouse's”
- Why: The model says that it applied the household's taxable-income facts. It doesn't name any of the three incomes here, but it does name them in other answers.

**Note on MiniMax M3's answer**

- Published: “\$104,545.70”
- Should read: “\$104,545.67”
- Why: The \$115,866 of income less the \$7,789 premium and \$3,531.33, half of the self-employment tax, is \$104,545.67.
