# Corrections to the judge's notes: households 000 to 029

[What these corrections are, and the other households](README.md)

## Household 000

### `federal_income_tax_before_refundable_credits`

**Note on Gemini 4 Argon's answer**

- Published: “under OBBBA's permanent rules”
- Should read: “under OBBBA's rules for 2026”
- Why: The \$6,000 senior deduction among these deductions isn't permanent. It runs from 2025 through 2028.

**Note on Grok 4.5's answer**

- Published: “OBBBA kept TCJA rates permanently with a \$6,000 senior deduction”
- Should read: “OBBBA made the TCJA rates permanent and added a temporary \$6,000 senior deduction”
- Why: The rates are permanent, but the \$6,000 senior deduction runs only from 2025 through 2028.

**Note on MiniMax M3's answer**

- Published: “Reached \$0 by subtracting a made-up lifetime learning credit and a \$750 elderly credit.”
- Should read: “Subtracted \$360 for a lifetime learning credit, which it called not applicable, and a \$750 elderly credit from about \$2,200 and reported \$0, although that leaves \$1,090.”
- Why: \$2,200 less \$360 and \$750 is \$1,090, so the model's subtraction doesn't reach \$0.

## Household 001

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Every model assumed the TCJA expired after 2025.”
- Should read: “All five wrong answers used deductions as if the TCJA had expired after 2025.”
- Why: Only five of the 62 models got this question wrong. The other 57 answered \$0.

- Published: “They restored personal exemptions and a pre-TCJA-sized standard deduction of roughly \$12,700 to \$16,600.”
- Should read: “Four of them added personal exemptions, and all five used a standard deduction of \$20,400 or less, age additions included.”
- Why: The answer of \$2,025 subtracts a \$20,400 standard deduction and no personal exemptions. With the age additions, the five standard deductions run from \$18,250 to \$20,400.

### `head_medicaid_eligible`

**Note on the question**

- Published: “leaving only the SSI-linked aged pathway, which requires actually passing SSI's income and asset tests.”
- Should read: “leaving only the pathways for people 65 and older, which have income and asset tests of their own.”
- Why: SSI's test isn't the only one for people 65 and older. Virginia also covers aged couples with countable income up to about \$17,300 a year.

- Published: “roughly \$29,700 of annual countable income”
- Should read: “roughly \$29,100 of annual countable income”
- Why: The \$20 and \$65 exclusions apply every month. That leaves \$14,985 of Social Security and \$14,142 of wages, or \$29,127 a year.

- Published: “so SSI is 0 and the aged category does not attach,”
- Should read: “above both the SSI rate and Virginia's limit of about \$17,300 for an aged couple, so SSI is 0 and the aged category does not attach,”
- Why: Getting no SSI doesn't by itself close the aged category. PolicyEngine's calculation has countable income of \$29,127 for the couple against a limit of \$17,316.

- Published: “All four wrong models skipped that income test — treating age 65+, Medicare Savings Program status, or unquantified disregards as sufficient on their own.”
- Should read: “Of the four wrong answers, two went by age, one relied on low income and Medicare Savings Program status, and one claimed, without working it out, that disregards bring income under the limit.”
- Why: One model named an income limit near 80 percent of the poverty level and claimed the head was within it after disregards. It didn't treat the disregards as enough on their own.

**Note on Claude Sonnet 5's answer**

- Published: “of about \$15,205 from Social Security plus about \$14,500 from wages, roughly \$2,475 per month”
- Should read: “of \$14,985 a year from Social Security plus \$14,142 from wages, about \$2,427 per month”
- Why: The \$20 and \$65 exclusions apply every month. The note took them off only once for the whole year.

**Note on GLM-5.3's answer**

- Published: “the aged/disabled pathway is SSI-linked and requires passing both the SSI income and asset tests, which this household fails with \$44,289 of combined wages and Social Security. Because SSI is 0, no category attaches”
- Should read: “the aged/disabled pathways test income and assets, and this household fails on income, with about \$29,100 of countable income. SSI is 0 and Virginia's limit for an aged couple is about \$17,300, so no category attaches”
- Why: The couple's \$2,300 of countable assets is within the \$3,000 limit, so only income is too high. The test uses countable income, \$29,127 after the disregards, not the full \$44,289.

**Note on GPT-5.4 nano's answer**

- Published: “whose income and asset tests this household fails,”
- Should read: “whose income test this household fails,”
- Why: The couple's \$2,300 of countable assets is within the \$3,000 limit, so only the income test fails.

### `payroll_tax`

**Note on the question**

- Published: “one nearly doubled its total, one shrank it and one rounded it.”
- Should read: “one nearly doubled its total, one shrank it and one gave \$2,220 as the exact amount.”
- Why: The model called \$2,220 the exact liability. It never said that it rounded.

### `snap`

**Note on the question**

- Published: “SNAP first applies the gross-income eligibility limit to this two-person household. Its \$44,289 annual gross income exceeds the applicable 2026 limit, so the calculation ends with no eligibility and deductions cannot produce a benefit.”
- Should read: “SNAP waives the gross-income limit for this two-person household because both members are elderly, but the net-income limit still applies. Its \$44,289 a year is \$3,690.75 a month, and \$693.40 of deductions leave \$2,997, above the limit of about \$1,763 (\$1,803 from October). The household is therefore ineligible and gets \$0.”
- Why: PolicyEngine's calculation passes the household on the gross-income test, because both members are 60 or older, and fails it on the net-income test in every month.

**Note on Claude Sonnet 5's answer**

- Published: “The model incorrectly bypassed the gross-income eligibility limit because both household members are elderly and proceeded directly to a speculative net-income calculation.”
- Should read: “The model was right to skip the gross-income eligibility limit because both household members are elderly, but its net-income calculation was speculative.”
- Why: SNAP waives the gross-income limit for a household with a member who is 60 or older. The note counted the waiver as a mistake.

- Published: “the \$44,289 gross income instead fails the threshold and yields value = 0.”
- Should read: “net income of \$2,997 a month is above the two-person limit and yields value = 0.”
- Why: The household fails the net-income test, not the gross-income test. Income of \$3,690.75 a month less \$693.40 of deductions is \$2,997, and the limit is about \$1,763 a month, or \$1,803 from October.

### `spouse_medicaid_eligible`

**Note on the question**

- Published: “and \$44,289 clears that standard by more than 2.5x even after the \$20 general and \$65-plus-half earned disregards (countable about \$2,427/month)”
- Should read: “and the couple is over the income standard even after the \$20 general and \$65-plus-half earned disregards, with countable income of about \$2,427 a month, or about 1.7 times the standard”
- Why: Countable income of \$2,427 a month is about \$29,100 a year, which is about 1.7 times \$17,300. Only the income before disregards is more than 2.5 times the standard.

- Published: “Every wrong model treated age 65+ as itself creating an aged pathway, or assumed the spouse's own \$0 earnings rather than the couple's combined countable income governs that pathway's income test.”
- Should read: “Of the five wrong answers, two went by age, one looked at the spouse's own income instead of the couple's, one relied on low household income and Medicare Savings Program status, and one claimed, without working it out, that the couple's countable income was under the limit.”
- Why: Two of the five answers fit neither description. One counted the couple's Social Security and wages, and one relied on low household income and Medicare Savings Program status.

**Note on Claude Opus 4.7's answer**

- Published: “is failed by \$44,289 by a factor of 2.5”
- Should read: “is far below the couple's countable income of about \$29,100”
- Why: The test uses countable income, which is about \$29,100 after the disregards. The \$44,289 is the income before them.

**Note on Claude Sonnet 5's answer**

- Published: “but misstated its income limit, claiming”
- Should read: “but wrongly put the couple under its income limit, claiming”
- Why: The model stated no amount for the limit here. Its mistake was to say that the couple's income is under it.

**Note on GPT-5.4 nano's answer**

- Published: “\$44,289 of couple income is far above”
- Should read: “about \$29,100 of countable couple income is far above”
- Why: The test uses countable income, which is \$29,127 after the disregards. The \$44,289 is the income before them.

**Note on MiniMax M3's answer**

- Published: “and the household fails it regardless: the QMB limit is 100% FPL while this couple sits at 2.05x FPL.”
- Should read: “although the couple does qualify for help with its Part B premiums: its countable income is 134.6% of FPL, just under the 135% limit.”
- Why: In PolicyEngine's calculation, both spouses get their \$2,434.80 Part B premiums paid. Their countable income for this test is \$2,427.25 a month, against a poverty guideline of \$1,803.33.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “so Virginia AGI is \$29,064 and AFYA is \$29,064, far below”
- Should read: “so adjusted federal AGI is \$29,064, far below”
- Why: Virginia's return works out Virginia AGI after the \$24,000 of age deductions, which makes it \$5,064. The \$29,064 is adjusted federal AGI, the income before them.

- Published: “\$24,000 of age deductions alone wipes out Virginia AGI before the joint standard deduction and the \$930 personal plus \$800 age exemptions are even applied.”
- Should read: “the \$24,000 of age deductions leaves \$5,064, which the joint standard deduction and the \$930 personal plus \$800 age exemptions more than cover.”
- Why: \$29,064 less \$24,000 is \$5,064, so the age deductions alone don't bring the income to zero.

- Published: “Every wrong answer either replaced the \$12,000-per-person age deduction with Virginia's small \$800 additional 65+ exemption, granted it to only one spouse, or left taxable Social Security inside Virginia AGI.”
- Should read: “Of the seven wrong answers, two used small exemptions for people 65 or older instead of the \$12,000-per-person age deduction, one gave that deduction to only one spouse, and two left Social Security inside Virginia AGI. The other two gave no deduction amounts.”
- Why: The \$560 answer has no breakdown. The \$250.20 answer says it excluded Social Security and used two age deductions, but gives no amounts.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “Two full \$12,000 age deductions exceed the \$29,064 of Virginia AGI on their own, so taxable income is \$0”
- Should read: “Two full \$12,000 age deductions leave \$5,064 of that \$29,064, and the model's own \$16,000 standard deduction covers that, so taxable income is \$0”
- Why: Two deductions of \$12,000 are \$24,000, which is less than \$29,064. Virginia's return works out Virginia AGI after the \$24,000 of age deductions, which makes it \$5,064. The \$29,064 is adjusted federal AGI, the income before them.

**Note on DeepSeek V4 Pro's answer**

- Published: “so its Virginia AGI is \$2,338 too high.”
- Should read: “so its income before the age deductions is \$2,338 too high.”
- Why: Virginia's return works out Virginia AGI after the age deductions. The \$2,338 is the gap in the income before them, \$31,402 instead of \$29,064.

- Published: “Correct Virginia AGI of \$29,064 less”
- Should read: “Correct adjusted federal AGI of \$29,064 less”
- Why: Virginia's return works out Virginia AGI after the \$24,000 of age deductions, which makes it \$5,064. The \$29,064 is adjusted federal AGI, the income before them.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “ — that is \$29,064 of Virginia AGI reduced only by a standard deduction and personal exemptions, with no age deduction at all.”
- Should read: “. Its explanation mentions standard deductions but no age deduction.”
- Why: The model gave no Virginia income and no deduction amounts, so its steps can't be told from the answer.

- Published: “so \$24,000 alone drives taxable income to \$0.”
- Should read: “so \$24,000 comes off, and the standard deduction and exemptions cover the remaining \$5,064.”
- Why: \$29,064 less \$24,000 is \$5,064, so the age deductions alone don't bring the income to zero.

**Note on GLM-5.2's answer**

- Published: “It also applied the \$8,500 single standard deduction to a joint return.”
- Should read: “It also took \$8,500 as the joint standard deduction, which is about what a single filer gets.”
- Why: The model called the \$8,500 a joint deduction. It didn't say that it used the single amount.

- Published: “against \$29,064 of Virginia AGI,”
- Should read: “against \$29,064 of adjusted federal AGI,”
- Why: Virginia's return works out Virginia AGI after the \$24,000 of age deductions, which makes it \$5,064. The \$29,064 is adjusted federal AGI, the income before them.

- Published: “taxable income is \$0, not \$6,704.”
- Should read: “\$5,064 is left. Even the model's own \$8,500 standard deduction covers that, so taxable income is \$0, not \$6,704.”
- Why: \$29,064 less \$24,000 is \$5,064. The note left out the standard deduction that brings the income to zero.

**Note on GPT-5.6 Luna's answer**

- Published: “against \$29,064 of Virginia AGI”
- Should read: “against \$29,064 of adjusted federal AGI”
- Why: Virginia's return works out Virginia AGI after the \$24,000 of age deductions, which makes it \$5,064. The \$29,064 is adjusted federal AGI, the income before them.

- Published: “applies and by itself exceeds Virginia AGI, leaving \$0 of taxable income and \$0 of tax.”
- Should read: “applies. That leaves \$5,064, which the standard deduction and exemptions cover, so taxable income and tax are \$0.”
- Why: \$24,000 is less than the \$29,064 of Virginia income, so the age deductions alone don't bring it to zero.

**Note on Qwen3.7-Max's answer**

- Published: “Virginia AGI is \$29,064.”
- Should read: “adjusted federal AGI is \$29,064.”
- Why: Virginia's return works out Virginia AGI after the \$24,000 of age deductions, which makes it \$5,064. The \$29,064 is adjusted federal AGI, the income before them.

- Published: “It also discarded its own branch that used the correct \$24,000 of age deductions and submitted \$739.15,”
- Should read: “It used the correct \$24,000 of age deductions but submitted \$739.15,”
- Why: The model kept the \$24,000 of age deductions in each calculation, including the last one: \$44,289 less \$9,300 and \$24,000 is \$10,989.

- Published: “Virginia AGI of \$29,064 less”
- Should read: “Adjusted federal AGI of \$29,064 less”
- Why: Virginia's return works out Virginia AGI after the \$24,000 of age deductions, which makes it \$5,064. The \$29,064 is adjusted federal AGI, the income before them.

## Household 002

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “three deduction-side steps”
- Should read: “three steps”
- Why: The first of the three steps works out how much Social Security counts as income. Only the other two are deductions.

- Published: “The wrong answers left out”
- Should read: “Most of the wrong answers left out”
- Why: The explanation submitted with the \$120.30 answer says the tax is \$0 and names none of these mistakes.

- Published: “either taxing all of it or a flat 85% instead of using the threshold formula.”
- Should read: “for example by taxing all of it or a flat 85% instead of using the threshold formula. The answer of \$120.30 came with an explanation that the tax was \$0.”
- Why: One model used the thresholds for a single person and got \$16,299, which is neither all of the \$44,080 of Social Security nor 85 percent of it. The \$120.30 answer contradicts its own explanation.

**Note on Claude Haiku 4.5's answer**

- Published: “(giving \$16,299 instead of the joint result of \$23,663)”
- Should read: “(giving \$16,299 instead of the joint result of \$23,663, since it also left half of the benefits out of the income it tested)”
- Why: The model compared \$42,740 with the thresholds. With half of the Social Security added, that income is \$64,780, and the single thresholds alone would give \$30,663.

**Note on Gemini 3 Flash Preview's answer**

- Published: “It left out the \$6,000-per-senior deduction from OBBBA (\$12,000 total) and missed the full \$35,500 joint standard deduction.”
- Should read: “It mentions senior additions without giving their amount, and its total is \$18,400 short of the \$35,500 joint standard deduction plus the \$12,000 OBBBA senior deduction.”
- Why: The model says its \$29,100 includes senior additions but doesn't break the total down. Its words don't show which senior deduction is missing, only that the total is too low.

### `spouse_medicaid_eligible`

**Note on the question**

- Published: “calculates household MAGI at 2.90 times FPL”
- Should read: “calculates household MAGI at 4.01 times FPL”
- Why: PolicyEngine's calculation has MAGI of \$86,820 for this couple. The 2026 poverty guideline for two people is \$21,640.

**Note on Claude Opus 4.8's answer**

- Published: “has household MAGI of 2.90 times FPL”
- Should read: “has household MAGI of 4.01 times FPL”
- Why: PolicyEngine's calculation has MAGI of \$86,820 for this couple. The 2026 poverty guideline for two people is \$21,640.

## Household 003

### `federal_income_tax_before_refundable_credits`

**Note on Claude Haiku 5.5's answer**

- Published: “which means roughly \$34,500 of taxable income is missing at the 22% margin. That fits its stated uncertainty about 65+ status: it applied age-based deductions neither spouse (64 and 61) qualifies for and shrank taxable income.”
- Should read: “which is the tax on roughly \$34,500 of income at 22%. It called the couple's 65+ status uncertain, although the spouses are 64 and 61, and didn't show how it got \$14,800.”
- Why: The model calls the couple's age-65 status uncertain and its answer an estimate. It names no age-based deduction and shows no calculation.

**Note on Claude Opus 5's answer**

- Published: “But it taxed the \$147,331 ordinary portion as if it reached the 24% bracket, producing \$23,886.”
- Should read: “But it listed a 24% bracket and put the tax on the \$147,331 ordinary portion at \$23,886, which is too high.”
- Why: Even 24 percent on everything above \$100,800 would give only about \$22,767. So the 24 percent bracket alone doesn't produce the model's \$23,886.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “which further distorted taxable income.”
- Should read: “which offset a small part of that error.”
- Why: The retirement deductions lowered taxable income by \$24,618. The smaller standard deduction raised it by \$1,600, so it made the error smaller, not larger.

**Note on DeepSeek V4 Pro's answer**

- Published: “It also mis-summed AGI as \$180,611 instead of \$183,290.50.”
- Should read: “Its AGI of \$180,611, instead of \$183,290.50, leaves out the \$3,760 of qualified dividends and counts the \$1,080 short-term gain twice.”
- Why: The amounts that the model lists do add up to \$180,611. The list has no qualified dividends, and it has the short-term gain both by itself and inside the \$1,582 net loss.

**Note on Gemini 3 Flash Preview's answer**

- Published: “and 10/12/22% brackets, which tax \$151,090.50 to \$22,400.71.”
- Should read: “and 10/12/22% brackets. With 15% on the \$3,760 of qualified dividends, the tax on \$151,090.50 is \$22,400.71.”
- Why: The 10, 12 and 22 percent brackets on the whole \$151,090.50 would give \$22,663.91. The \$22,400.71 also needs the 15 percent rate on the qualified dividends.

**Note on Gemini 3.6 Flash's answer**

- Published: “instead of \$24,800/\$100,800, which overstated the tax by about \$712.”
- Should read: “instead of \$24,800/\$100,800. Together these overstated the tax by \$712.”
- Why: The bracket ceilings account for \$404 of the \$712. The other \$308 comes from the standard deduction that is \$1,400 too small.

**Note on Gemini Carbon's answer**

- Published: “It then dropped the \$564 tax on qualified dividends from the total.”
- Should read: “It then cut its \$21,829 total to \$21,265, citing deduction and exemption adjustments. That \$564 cut equals its tax on qualified dividends.”
- Why: The model's \$21,829 total includes the \$564 on qualified dividends. It explains the lower final figure by standard deduction and exemption adjustments, not by leaving out the dividends.

**Note on Qwen3.8-Max's answer**

- Published: “That means it didn't apply the exact 2026 parameters, which tax \$151,090.50 as \$564”
- Should read: “It gave no taxable income or brackets, so the source of the error isn't clear. The 2026 parameters tax \$151,090.50 as \$564”
- Why: The model shows neither its taxable income nor its brackets. The exact 2026 brackets on a taxable income about \$2,263 too low would give the same \$21,902.90.

### `payroll_tax`

**Note on Claude Haiku 4.5's answer**

- Published: “and its stated total also adds an unexplained \$947.17 beyond its own \$1,354.08 and \$316.68 components.”
- Should read: “and its sum also adds an unexplained \$947.17 to its own \$1,354.08 and \$316.68 components. Those three amounts make \$2,617.93, not the \$2,618.93 it submitted.”
- Why: The three amounts in the model's sum add up to \$2,617.93, one dollar less than its answer.

## Household 004

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Every wrong model produced a positive tax by pulling Social Security benefits into taxable income — fully, at 85%, or by keeping them in the AGI it then reduced by the standard deduction — except Sonnet, which reached \$0 and then overrode it with imputed wages the facts do not list.”
- Should read: “Of the five wrong models, two left the full Social Security benefit in the AGI they taxed and two showed no calculation. The other reached \$0 and then overrode it with imputed wages the facts do not list.”
- Why: Two of the five models keep all \$51,475 of Social Security in an AGI of \$52,540. Two give no figures, so how they treated it isn't known, and no explanation mentions 85 percent.

**Note on Claude Haiku 4.5's answer**

- Published: “and never applied the §86 provisional-income test, under which provisional income of \$26,802.50 falls”
- Should read: “and got the §86 provisional-income test wrong, saying that about \$36,571 of the benefit is included. Under that test, provisional income of \$26,802.50 falls”
- Why: The model does mention provisional income and says that about \$36,571 of Social Security is included. The correct taxable amount is \$0.

**Note on Claude Sonnet 5's answer**

- Published: “It derived the correct chain — Social Security untaxed because provisional income is minimal, AGI”
- Should read: “It first reached the correct \$0, although it left half of the Social Security benefit out of provisional income. It had Social Security untaxed, AGI”
- Why: The model counted only the interest and the partnership loss as provisional income. Half of the \$51,475 benefit belongs in it too, which brings it to \$26,802.50.

- Published: “so imputing wages from the usual-weekly-hours field is the whole error; the household's only income is \$1,200 interest and a \$135 partnership loss.”
- Should read: “so wages can't be imputed from the usual-weekly-hours field. Apart from its untaxed Social Security, the household has only \$1,200 of interest and a \$135 partnership loss.”
- Why: The household also receives \$51,475 of Social Security. The model gave possible taxable Social Security as another reason for its \$4,600, so the wages weren't its whole error.

### `head_medicaid_eligible`

**Note on the question**

- Published: “or 2.39 times FPL,”
- Should read: “or 2.43 times FPL,”
- Why: The 2026 poverty guideline for two people is \$21,640, and the household's \$52,540 is 2.43 times that.

**Note on DeepSeek V4 Pro's answer**

- Published: “or 2.39 times FPL,”
- Should read: “or 2.43 times FPL,”
- Why: The 2026 poverty guideline for two people is \$21,640, and the household's \$52,540 is 2.43 times that.

### `head_medicare_eligible`

**Note on the question**

- Published: “Every wrong model either treated Social Security retirement income as a path to Medicare or misapplied the age-65 test.”
- Should read: “Of the five wrong models, two treated Social Security retirement income as a path to Medicare, one said that 62 meets the age-65 test, and one pointed to unnamed special statuses. The other concluded that the head isn't eligible but submitted 1.”
- Why: One model's explanation ends with "Medicare eligible=0", and another cites only "specific statuses" and "internal logic". Neither relies on retirement income or says that 62 meets the age test.

### `spouse_medicaid_eligible`

**Note on the question**

- Published: “The household's applicable MAGI is 2.39 times FPL”
- Should read: “The household's applicable MAGI is 2.43 times FPL”
- Why: The 2026 poverty guideline for two people is \$21,640, and the household's \$52,540 is 2.43 times that.

**Note on DeepSeek V4 Pro's answer**

- Published: “places the spouse at 2.39 times FPL”
- Should read: “places the spouse at 2.43 times FPL”
- Why: The 2026 poverty guideline for two people is \$21,640, and the household's \$52,540 is 2.43 times that.

- Published: “evidently omitting the head's Social Security retirement and other relevant tax-unit income from”
- Should read: “omitting the head's \$51,475 of Social Security retirement income from”
- Why: The model's \$1,065 is the \$1,200 of interest less the \$135 partnership loss, so it counted both. The only income missing is the \$51,475 of Social Security.

- Published: “Because 2.39 times FPL exceeds”
- Should read: “Because 2.43 times FPL exceeds”
- Why: The 2026 poverty guideline for two people is \$21,640, and the household's \$52,540 is 2.43 times that.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Every wrong answer either taxed the \$51,475 Social Security benefit, imputed phantom wages from the hours-worked fact, or both.”
- Should read: “Of the five wrong models, one taxed \$38,606 of the Social Security benefit, one imputed wages from the hours-worked fact, and two showed no calculation. The other said New York does not tax Social Security, but its figures don't lead to the taxable income it reported.”
- Why: Two explanations give no calculation, so they don't show which mistake the model made. A third says that New York does not tax Social Security, and it names no wages.

**Note on Claude Haiku 4.5's answer**

- Published: “which produces \$165 at NY's 4% bottom rate”
- Should read: “which produces about \$161 at NY's 3.9% bottom rate”
- Why: New York's four lowest rates for 2026 are 3.9, 4.4, 5.15 and 5.4 percent. The note used the rates for 2025.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “roughly \$34,800 of New York taxable income under the 2026 MFJ brackets (4% to \$17,150, 4.5% to \$23,600, 5.25% to \$27,900, 5.5% above)”
- Should read: “roughly \$35,450 of New York taxable income under the 2026 MFJ brackets (3.9% to \$17,150, 4.4% to \$23,600, 5.15% to \$27,900, 5.4% above)”
- Why: New York's four lowest rates for 2026 are 3.9, 4.4, 5.15 and 5.4 percent. The note used the rates for 2025.

- Published: “, i.e. the household's \$52,540 of gross receipts less a standard-deduction-sized subtraction — so it ran the full \$51,475 Social Security benefit through the NY brackets.”
- Should read: “. That is close to the household's \$52,540 of gross receipts less a standard deduction, which suggests that the model taxed the Social Security benefit. It showed no calculation.”
- Why: The model gives no figures besides its answer. With the full benefit and the \$16,050 standard deduction, taxable income would be \$36,490, not about \$35,450.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “implies about \$64,000 of New York taxable income”
- Should read: “implies about \$65,600 of New York taxable income”
- Why: New York's four lowest rates for 2026 are 3.9, 4.4, 5.15 and 5.4 percent. The note used the rates for 2025.

- Published: “ — so it both taxed the \$51,475 benefit and imputed unlisted wage earnings from the 40-hour work weeks that the prompt requires be treated as 0.”
- Should read: “. The model showed no calculation, so it isn't clear what income it taxed.”
- Why: The model only restates its answer, and it reported \$0 of payroll tax. Nothing shows that it added wages or taxed the benefit.

**Note on Qwen3.7-Max's answer**

- Published: “, never applying the federal provisional-income test (\$26,803 against the \$32,000 MFJ base) that makes the benefit 0% taxable and therefore leaves”
- Should read: “. It ignored the result of the provisional-income test in its own federal answer (\$26,803 against the \$32,000 MFJ base), which makes the benefit 0% taxable and leaves”
- Why: In its federal tax answer the model worked out provisional income of \$26,802.50 and said that it is below \$32,000. It still counted the whole benefit in federal AGI here.

- Published: “\$52,540 less its stated \$16,850 standard deduction is \$35,690, not the \$18,426 it claimed, and”
- Should read: “without Social Security, the \$1,065 of other income plus the \$721 it adds back is less than its stated \$16,850 standard deduction, so nothing is left to tax, not the \$18,426 it claimed, and”
- Why: The model also adds back \$721, subtracts exemptions and says that New York does not tax Social Security. The sum in the note left all three out.

- Published: “against NY's 4%–4.5% brackets at that level (about \$743)”
- Should read: “against NY's 3.9%–4.4% brackets at that level (about \$725)”
- Why: New York's four lowest rates for 2026 are 3.9, 4.4, 5.15 and 5.4 percent. The note used the rates for 2025.

## Household 005

### `federal_income_tax_before_refundable_credits`

**Note on Claude Opus 4.7's answer**

- Published: “but reported about the ordinary-bracket part alone (\$91,458), dropping the \$11,688 tax on qualified dividends.”
- Should read: “but reported \$91,458 'after rounding bracket estimates'. That is close to the \$91,219 it had for the ordinary brackets alone, without the \$11,688 on qualified dividends.”
- Why: The model put the difference down to rounding. It never said that it left out the tax on qualified dividends, and its answer doesn't equal its tax without them.

**Note on Claude Opus 5's answer**

- Published: “Together these push tax to \$141,000, against \$107,034.92 on the standard-deduction path.”
- Should read: “Under the 2026 brackets its own figures come to about \$123,500, not the \$141,000 it submitted. The standard-deduction path gives \$107,034.92.”
- Why: The model's \$466,000 of ordinary income owes about \$102,100 under the 2026 brackets. With its \$15,600 on dividends and about \$5,800 of tax on investment income, that comes to about \$123,500.

**Note on Claude Sonnet 5.5's answer**

- Published: “The benchmark accepts deducting the state income tax owed up to that cap.”
- Should read: “At an AGI of \$538,418 that cap is \$30,374.60. The benchmark accepts deducting the state income tax owed up to the cap, where that lowers the tax.”
- Why: The note could be read as accepting the model's \$31,900. The cap is \$40,400 less 30 percent of the \$33,418 of income above \$505,000, which is \$30,374.60.

**Note on Gemini 3.6 Flash's answer**

- Published: “though its scored reading has the employer paying them.”
- Should read: “though in its scored reading neither came out of pay before tax.”
- Why: The reading this answer was scored on also covers premiums that the household paid with money already taxed.

**Note on GLM-5.2's answer**

- Published: “Used 2025 figures (a \$30,000 standard deduction and 2025 brackets) instead of”
- Should read: “Used a \$30,000 standard deduction and 2025 brackets instead of”
- Why: The 2025 joint standard deduction is \$31,500, as another note on this question says. The model named 2025 only for its brackets.

**Note on GPT-6 Sol's answer**

- Published: “though its scored reading has the employer paying them.”
- Should read: “though in its scored reading neither came out of pay before tax.”
- Why: The reading this answer was scored on also covers premiums that the household paid with money already taxed.

**Note on GPT-6.1 Terra's answer**

- Published: “Claimed an itemized deduction above the \$33,270 that the standard deduction plus \$1,070 of cash gifts provides.”
- Should read: “Claimed an itemized deduction but gave no amount. The scored reading takes \$33,270, the standard deduction plus \$1,070 of cash gifts.”
- Why: The model mentions an itemized deduction without an amount, so nothing shows that it was above \$33,270.

**Note on Muse Wonder's answer**

- Published: “though its scored reading has the employer paying them.”
- Should read: “though in its scored reading neither came out of pay before tax.”
- Why: The reading this answer was scored on also covers premiums that the household paid with money already taxed.

**Note on Qwen3.7-Max's answer**

- Published: “It also imputed \$43,118 of mortgage interest under a \$10,000 SALT cap, and it left out the \$4,148 refund and NIIT,”
- Should read: “It also imputed \$43,118 of mortgage interest, used a \$10,000 SALT cap, and left out the \$4,148 refund and NIIT,”
- Why: The model applied the \$10,000 cap to property tax and deducted the mortgage interest separately.

### `payroll_tax`

**Note on the question**

- Published: “Under the scored reading, payroll tax adds up as follows:”
- Should read: “In the reference, payroll tax adds up as follows:”
- Why: These figures are the reference's. Some models were scored on readings where health premiums came out of pay before tax, which gives other totals.

- Published: “Six models that got the federal part right used the 2025 rate of 1.2% and landed on \$35,614.”
- Should read: “Six models landed on \$35,614, which is the reference's federal part plus SDI at the 2025 rate of 1.2%.”
- Why: One of the six was scored on lower wages, so its federal part wasn't right. Two of the six named neither a rate nor an amount for SDI.

**Note on Claude Fable 5's answer**

- Published: “It then submitted \$33,296.55, a number that matches none of its own figures.”
- Should read: “It then submitted \$33,296.55, which is the same sum with its first SDI figure, \$2,898.35.”
- Why: The model first put SDI at \$2,898.35. With that figure instead of \$5,160, its parts add up to exactly \$33,296.55.

**Note on Claude Haiku 4.5's answer**

- Published: “into payroll tax, which pushed the total up to \$41,859.60.”
- Should read: “into payroll tax. Its parts add up to \$41,922.40, but it submitted \$41,859.60.”
- Why: \$20,906.40 + \$6,235 + \$1,620 + \$3,063.28 + \$11.20 + \$10,086.52 is \$41,922.40.

**Note on GPT-5.6 Luna's answer**

- Published: “That overshoot equals 6.2% on about \$10,000 of spouse wages above \$184,500, so it used a Social Security wage base above the 2026 base.”
- Should read: “That overshoot equals 6.2% of about \$10,000. A Social Security wage base above \$184,500 would explain it, but the model gave no amounts.”
- Why: The model says it used the 2026 wage base and names no figure for it. The size of the gap doesn't prove which part was wrong.

**Note on Inkling's answer**

- Published: “which also wrongly capped the head's \$180,000,”
- Should read: “which also wrongly capped the head's wages,”
- Why: The model put the head's wages at \$173,111 after the health premium, so that is what it capped, not \$180,000.

**Note on MiniMax M3's answer**

- Published: “Employee FICA and CA SDI are flat taxes on wages that deductions do not offset, and they total \$36,044 here.”
- Should read: “Income-tax deductions and exemptions do not offset employee FICA or CA SDI, which total \$36,044 here.”
- Why: FICA isn't flat. Social Security stops at \$184,500 of a worker's wages, and Additional Medicare Tax starts above \$250,000 of joint wages.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “It said California has no required employee payroll tax and left out SDI”
- Should read: “It modeled no mandatory California employee payroll tax, so it left out SDI”
- Why: The model wrote that it modeled no such tax. It didn't say that California has none.

- Published: “It also charged Additional Medicare Tax on the spouse's full \$250,000 (\$2,250), when for a joint return it applies only to combined wages above \$250,000 (\$1,620).”
- Should read: “It also put Additional Medicare Tax at \$2,250. That is 0.9% of the spouse's full \$250,000, though the model said it taxed the wages above \$200,000. For a joint return the tax applies only to combined wages above \$250,000 (\$1,620).”
- Why: The model said it taxed the spouse's wages above \$200,000, which would give \$450. Its \$2,250 is 0.9 percent of \$250,000.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Several near misses also inflated the brackets, threshold and credit to guessed 2026 values, which cuts the tax by about \$200.”
- Should read: “Several near misses also inflated the brackets, threshold and credit to guessed 2026 values. The brackets alone cut the tax by about \$200.”
- Why: For two of these models the higher brackets alone cut the tax by about \$178 and \$207. With the threshold and the credit they came out \$317 and \$368 low.

**Note on Gemini 3 Flash Preview's answer**

- Published: “It also left out the \$2,040.42 limitation and took a \$288 credit instead of \$138, so taxable income came out at \$461,253 instead of \$513,376.78.”
- Should read: “It also left out the \$2,040.42 limitation. Its taxable income was \$461,253 instead of \$513,376.78, and it then took a \$288 credit instead of \$138.”
- Why: The credit comes off the tax, so it doesn't change taxable income. The model's \$534,270 less \$73,017 of deductions is \$461,253.

**Note on Gemini 3.6 Flash's answer**

- Published: “Its bracket arithmetic overshot too: the 2025 schedule on about \$515,484 gives roughly \$40,817, not \$42,150.”
- Should read: “Its bracket arithmetic overshot too. Taking the deductions it lists from the \$525,049 federal AGI in its federal tax answer leaves about \$501,848. The 2025 schedule gives about \$39,549 on that, not \$42,150.”
- Why: The \$515,484 starts from the reference's federal AGI of \$538,418. The model put its own at \$525,049.

**Note on Gemini Hydrogen's answer**

- Published: “Its projected 2026 brackets gave about \$250 less tax than the 2025 schedule, which yields \$39,278.54 on \$498,938.26.”
- Should read: “On its own \$497,617.02 base, its projected 2026 brackets gave about \$250 less tax than the 2025 schedule. That schedule yields \$39,278.54 on the scored reading's \$498,938.26.”
- Why: The 2025 schedule gives \$39,155.66 on the model's own base, about \$250 more than its \$38,906.01. The \$39,278.54 belongs to a different base.

**Note on GLM-5.2's answer**

- Published: “The model left the \$77,920 of qualified dividends out of AGI and limited the capital loss to \$2,000;”
- Should read: “The model left the \$77,920 of qualified dividends out of AGI. It said it limited the capital loss to \$2,000, but its CA AGI takes off \$9,911;”
- Why: The model's wages, interest and other dividends add up to \$459,350. Its California AGI is \$449,439, which is \$9,911 less, not \$2,000.

**Note on Grok 4.7's answer**

- Published: “applied the 6% limitation to CA AGI rather than federal AGI (\$1,754 instead of \$2,040.42).”
- Should read: “put the 6% limitation at \$1,754 instead of \$2,040.42, without showing how.”
- Why: The model doesn't say which income it used. Six percent of its \$534,270 California AGI above \$504,411 would be \$1,791.54, not \$1,754.

**Note on Inkling's answer**

- Published: “to a CA AGI of about \$525,049, which raised it to about \$604,010.”
- Should read: “to its federal AGI of about \$525,049, which gave it a CA AGI of about \$604,010.”
- Why: The model describes its \$604,010 California AGI as federal AGI plus the pension and the interest. The \$525,049 is its federal AGI.

## Household 007

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “The tax-table reading gives \$3,709.”
- Should read: “On the same taxable income, the tax table gives \$3,709.”
- Why: The tax table gives \$3,709 on \$32,964.125 of taxable income. When the early withdrawal tax is counted too, the accepted answers that use the table are higher.

- Published: “The first used parameters from a TCJA-sunset world:”
- Should read: “The first used tax parameters that don't apply in 2026:”
- Why: The note put the older 2024 and 2025 amounts under a TCJA sunset, but those amounts date from years when the TCJA was in force.

**Note on Claude Haiku 4.5's answer**

- Published: “which led to \$2,559 instead of tax on \$32,964.125 of taxable income.”
- Should read: “so it taxed \$20,680 instead of \$32,964.125. The 2026 rates give \$2,233.60 on \$20,680, not its \$2,559.”
- Why: The model's own taxable income is \$20,680. At the 2026 rates the tax on that is \$1,240 plus 12 percent of \$8,280, or \$2,233.60.

**Note on Claude Opus 4.7's answer**

- Published: “It correctly derived taxable SSDI of \$13,784, AGI”
- Should read: “It wrote \$6,000 in its SSDI formula but calculated with the correct \$4,500. It got the correct taxable SSDI of \$13,784, AGI”
- Why: The model's written formula has \$6,000 where the single filer's amount is \$4,500. Its next step uses \$4,500, which gives \$13,784.

**Note on Claude Sonnet 4.6's answer**

- Published: “provisional income. Only tax-exempt interest is added back under §86.”
- Should read: “provisional income, although the §86 formula doesn't count that pension.”
- Why: The word "only" was too strong, because section 86 also adds back some other excluded income. This pension isn't part of it.

- Published: “it used 2025 parameters (a \$15,000 deduction and an \$11,925 bracket)”
- Should read: “it used a \$15,000 deduction and the 2025 \$11,925 bracket”
- Why: The model called both amounts 2025 parameters, but the final 2025 standard deduction for a single filer was \$15,750.

**Note on Claude Sonnet 5's answer**

- Published: “It replaced the correct §86 result (\$13,784.125) with an invented 'worksheet approximation' of \$15,650 and used the 2025”
- Should read: “It took taxable SSDI as \$15,650, an invented 'worksheet approximation', instead of the correct \$13,784.125. It also used the 2025”
- Why: The model never worked out \$13,784.125. It first wrote \$16,392 and then changed that to \$15,650.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “pulled the tax down to \$1,391 from \$3,707.70.”
- Should read: “lowers the tax, but the model shows no calculation that leads to its \$1,391.”
- Why: The model names a deduction and nonrefundable credits but gives no amounts for them. Its words don't show that the deduction alone led to \$1,391.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “which means it understated the taxable SSDI or overstated the deduction.”
- Should read: “but the model gives no amounts that show where the gap comes from.”
- Why: The model also says it subtracted nonrefundable credits, and it gives no amounts. A wrong credit or bracket could explain the gap as well.

**Note on GPT-5.4 mini's answer**

- Published: “It claimed the standard deduction offsets the income.”
- Should read: “It claimed that taxable Social Security and the standard deduction mostly offset the income.”
- Why: The model named both taxable Social Security and the standard deduction as offsets. The note mentioned only the deduction.

**Note on Grok 4.3's answer**

- Published: “which means it excluded most of the \$13,784.125 taxable SSDI from AGI.”
- Should read: “but the model gives no amounts that show where the gap comes from.”
- Why: The model says it counted the SSDI and gives no amounts for the SSDI, the deduction or credits. Its answer alone doesn't show that it left most of the SSDI out.

**Note on Qwen3.8-Max's answer**

- Published: “It excluded the \$13,784.125 of taxable SSDI and applied a nonexistent 12.5% rate, reaching \$2,177.”
- Should read: “It excluded the \$13,784.125 of taxable SSDI and applied a nonexistent 12.5% rate to \$7,605. That is \$950.63, but it wrote \$984.50 and reached \$2,177.”
- Why: 12.5 percent of the model's \$7,605 is \$950.63. The model wrote \$984.50, so the rate alone doesn't lead to \$2,177.

### `state_income_tax_before_refundable_credits`

**Note on Claude Fable 5's answer**

- Published: “Then, with no computation shown, it raised its own \$1,092 figure to \$1,571.”
- Should read: “It worked out \$1,092 on \$19,180 but submitted \$1,571, which is 5.695% of \$27,580, another taxable amount it names.”
- Why: The model's explanation names \$27,580 as taxable at 5.695 percent, and that gives the \$1,571 it submitted.

**Note on Claude Opus 5's answer**

- Published: “which leaves \$17,100 taxable.”
- Should read: “which would have left \$17,100 taxable.”
- Why: The model left out the subtraction and had \$19,180 taxable. Taking the \$2,080 off would have left \$17,100.

**Note on Claude Opus 5.6's answer**

- Published: “so it taxed \$19,180 instead of \$17,100.”
- Should read: “so its taxable income was \$19,180 instead of \$17,100.”
- Why: The model took about \$4,940 off the \$19,180 before it applied the 5.3 percent rate, so it didn't tax all \$19,180.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “so it taxed federal AGI.”
- Should read: “so that amount stayed in the \$35,064 it taxed.”
- Why: The model took a \$14,000 deduction off its \$49,064 of federal AGI and taxed \$35,064.

**Note on DeepSeek V4 Pro's answer**

- Published: “It also omitted the \$2,080 health insurance premium subtraction, which leaves \$17,100 taxable.”
- Should read: “It also omitted the \$2,080 health insurance premium subtraction. With that and the \$16,100 deduction, \$17,100 is taxable.”
- Why: Taking \$2,080 off the model's \$19,980 leaves \$17,900. It takes the \$16,100 deduction as well to reach \$17,100.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “equals 5.3% of about \$23,500, a base that skips the \$2,080 premium subtraction and the \$4,938 zero-rate band and undercounts the \$16,100 standard deduction.”
- Should read: “is 5.3% of about \$23,500, but the model states no rate and no deduction, so its steps can't be traced.”
- Why: The model gives no rate, deduction or taxable income. Its answer is also 5.695 percent of about \$21,880, so the amount alone doesn't show which steps it missed.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “So it applied no Social Security subtraction, no standard deduction and no zero-rate band.”
- Should read: “The model shows no calculation, so its steps can't be traced.”
- Why: Taxing the whole \$54,849 of gross income at 5.3 percent gives only \$2,907. Leaving out those three steps doesn't explain \$3,371.

**Note on Gemini 3.7 Flash's answer**

- Published: “Both figures leave out”
- Should read: “The \$1,092.30 leaves out”
- Why: The model's explanation covers only the \$1,092.30. Nothing in it shows how the submitted \$1,894 was worked out.

**Note on Gemini Hydrogen's answer**

- Published: “so it taxed \$19,180 instead of \$17,100.”
- Should read: “so its taxable income was \$19,180 instead of \$17,100.”
- Why: The model took its \$4,941 threshold off the \$19,180 and taxed \$14,239.

**Note on Gemini Neon's answer**

- Published: “which leaves \$17,100 taxable instead of \$19,180.”
- Should read: “which would have left \$17,100 taxable instead of \$19,180.”
- Why: The model skipped the subtraction and had \$19,180 taxable. Taking the \$2,080 off would have left \$17,100.

**Note on GPT-5.4 mini's answer**

- Published: “It claimed the standard deduction wipes out all income,”
- Should read: “It claimed the standard deduction and excluded or untaxed income wipe out all taxable income,”
- Why: The model named the standard deduction together with excluded or untaxed income items. The note mentioned only the deduction.

**Note on GPT-5.4 nano's answer**

- Published: “Idaho fully taxes the \$35,280 private pension.”
- Should read: “Idaho counts the full \$35,280 private pension as income.”
- Why: Idaho gives this pension no exclusion, but it doesn't tax all \$35,280. After the subtractions and the zero-rate band the reference taxes \$12,162.

**Note on GPT-6 Sol's answer**

- Published: “so it taxed \$19,180 instead of \$17,100.”
- Should read: “so its taxable income was \$19,180 instead of \$17,100.”
- Why: The model took about \$4,990 of zero-rate income off the \$19,180 and taxed about \$14,190.

**Note on GPT-6.1 Sol's answer**

- Published: “which leaves \$17,100 taxable instead of \$19,180.”
- Should read: “which would have left \$17,100 taxable instead of \$19,180.”
- Why: The model skipped the subtraction and had \$19,180 taxable before its zero-rate band. Taking the \$2,080 off would have left \$17,100.

**Note on Grok 4.3's answer**

- Published: “which means it subtracted far less than the \$16,100 standard deduction. It also applied no \$4,938 zero-rate band and no \$2,080 premium subtraction.”
- Should read: “but the model states no rate and no deduction amount, so its steps can't be traced. It mentions the standard deduction but not the \$2,080 premium subtraction or the \$4,938 zero-rate band.”
- Why: The model says it taxed the pension after the standard deduction and gives no rate or deduction amount. Its answer alone doesn't show which of them was wrong.

**Note on MiniMax M3's answer**

- Published: “, which applies here to \$17,100 of taxable pension income.”
- Should read: “. In the reference, the tax applies to \$12,162 of the \$17,100 of taxable income.”
- Why: The \$17,100 is taxable income before the zero-rate band. The 5.3 percent rate applies to the \$12,162 above \$4,938.

### `state_refundable_credits`

**Note on the question**

- Published: “One group used outdated per-person amounts: \$120 (the 2023–2024 amount), \$100 (the pre-2023 amount) or \$140 (the old senior amount, or a guessed inflation adjustment).”
- Should read: “One group used a wrong per-person amount: \$120 (the amount for 2023 and 2024), \$100 (the pre-2023 amount) or \$140 (one model guessed an inflation adjustment; the other named \$120 in its reasoning and didn't explain the difference).”
- Why: Neither model that answered \$140 says it used an old senior amount. One calls it an inflation-adjusted amount, and the other names \$120 for someone under 65 and then submits \$140.

- Published: “The other group set the credit to \$0, either by calling it nonrefundable, inventing an income phase-out, or saying Idaho has no such credit.”
- Should read: “The other group answered \$0. Some called the credit nonrefundable, invented an income phase-out or said Idaho has no such credit. Others only said that no refundable credit applies, or gave no reason.”
- Why: Several of the answers of \$0 give none of the three reasons in the note. They only say that no refundable credit applies, and one gives no reason at all.

**Note on GLM-5.2's answer**

- Published: “for 2026, and is refundable”
- Should read: “starting in tax year 2025, and is refundable”
- Why: The credit went up to \$155 in tax year 2025, as the note on this question says. The old wording read as if the increase came in 2026.

## Household 008

### `child1_chip_eligible`

**Note on the question**

- Published: “All nine models tested only the upper CHIP ceiling and read very low income as evidence for CHIP, when low income”
- Should read: “All nine wrong answers counted the household's income in favor of CHIP, when low income”
- Why: Two of the nine wrong answers cite low income without naming any ceiling, and one also checks that no health coverage is listed.

**Note on Claude Sonnet 4.6's answer**

- Published: “treating the absence of listed coverage as the only other condition.”
- Should read: “with age under 19 and no listed health coverage as the only other conditions it checked.”
- Why: The model also checked that age 17 is under the CHIP age limit of 19.

### `child2_chip_eligible`

**Note on the question**

- Published: “Every wrong model tested only the upper CHIP income ceiling and stopped there, converting "income low enough for CHIP" into "CHIP eligible" when that same low income instead routes the child into Medicaid.”
- Should read: “Eight of the nine wrong answers counted the household's income in favor of CHIP, when that same low income instead routes the child into Medicaid. The ninth called the child "eligible for CHIP/Medicaid" without mentioning income.”
- Why: One of the nine wrong answers mentions no income at all. Another also checks for private health coverage, so not every model stopped at the income ceiling.

### `child2_wic_eligible`

**Note on Qwen3.8-Max's answer**

- Published: “, and the benchmark income computation also places the household above the applicable income threshold.”
- Should read: “, although the household does meet the income limit.”
- Why: 185 percent of the \$55,720 poverty guideline for eight people is \$103,082, far above \$30,915. PolicyEngine's calculation also finds that the household meets the WIC income test.

### `child3_chip_eligible`

**Note on the question**

- Published: “Every wrong model tested only the CHIP ceiling (NJ FamilyCare's \~355% FPL child limit) and read "income far below the ceiling" as affirmative evidence of CHIP eligibility, when income that far below is precisely what routes the child into Medicaid instead.”
- Should read: “Ten of the eleven wrong answers counted the household's income in favor of CHIP, when income this low is precisely what routes the child into Medicaid instead. The other one called the child "eligible for CHIP/Medicaid" without mentioning income.”
- Why: One of the eleven wrong answers mentions no income at all. Two others also note that no health coverage is listed, so not every model tested only the ceiling.

- Published: “Several went further and used the household's poverty and receipt of housing assistance as supporting evidence for CHIP, inverting”
- Should read: “Two of the ten also cited the household's housing assistance in support of CHIP, inverting”
- Why: Only two of the wrong answers to this question mention housing assistance.

**Note on Claude Haiku 4.5's answer**

- Published: “The model applied only NJ CHIP's upper income limit for a family of 8 and never ran the prior Medicaid screen, so it missed that at \~\$30,915 (\~56% FPL for 8) child3 is under New Jersey's Medicaid income threshold for children ages 6-18 and qualifies in the OLDER\_CHILD category, which bars CHIP.”
- Should read: “At \~\$30,915 (\~56% FPL for 8), child3 is under New Jersey's Medicaid income threshold for children ages 6-18 and qualifies in the OLDER\_CHILD category, which bars CHIP. The model itself answered yes on Medicaid for child3, but did not let that rule out CHIP.”
- Why: The model did not miss that the child qualifies for Medicaid, because its own answer to that question was yes. It also considered housing assistance and other disqualifying factors, not only the income limit.

**Note on Claude Sonnet 4.6's answer**

- Published: “(\~\$165,537 on its stale \$14,580 + \$5,140 guideline figures)”
- Should read: “(\~\$165,537, from an eight-person FPL it put at about \$46,630)”
- Why: \$14,580 plus seven times \$5,140 is \$50,560, and 355 percent of that is \$179,488. The \$165,537 is 355 percent of the \$46,630 the model stated.

### `child3_wic_eligible`

**Note on the question**

- Published: “Child 3 is age 12 and the household's approximately \$30,915 income exceeds the applicable 185% federal-poverty threshold, so both categorical age and income rules prevent eligibility.”
- Should read: “Child 3 is age 12 and fails the age rule. The household's approximately \$30,915 income is below the 185% federal-poverty threshold, so income is not the obstacle.”
- Why: 185 percent of the \$55,720 poverty guideline for eight people is \$103,082, far above \$30,915. PolicyEngine's calculation also finds that the household meets the WIC income test.

**Note on Qwen3.8-Max's answer**

- Published: “The model misapplied both requirements: a 12-year-old is outside WIC's under-five child category, and household income of approximately \$30,915 exceeds the applicable 185% federal-poverty income limit.”
- Should read: “The model misapplied the age requirement: a 12-year-old is outside WIC's under-five child category. It was right that household income of approximately \$30,915 is within the 185% federal-poverty income limit.”
- Why: 185 percent of the \$55,720 poverty guideline for eight people is \$103,082, far above \$30,915. PolicyEngine's calculation also finds that the household meets the WIC income test.

- Published: “Its eligibility conclusion therefore fails both the age and income tests.”
- Should read: “Its eligibility conclusion fails on age alone.”
- Why: The household's \$30,915 is below the WIC income limit of 185 percent of the poverty guideline, so only the age test fails.

### `child4_chip_eligible`

**Note on the question**

- Published: “Every wrong model applied only the CHIP upper income ceiling (\~355% FPL), observed income far below it, and concluded "eligible" — exactly backwards, since the further below that ceiling income sits, the more certainly the child lands in Medicaid instead of CHIP. The very low income the models cited as proof of CHIP eligibility is the fact that disqualifies them from it.”
- Should read: “Nine of the ten wrong answers counted the household's income in favor of CHIP, although income this low puts the child in Medicaid instead. The tenth called the child "eligible for CHIP/Medicaid" without mentioning income.”
- Why: One of the ten wrong answers mentions no income at all. Another also notes that no disqualifying health coverage is listed, so not every model applied only the income ceiling.

**Note on Claude Sonnet 5's answer**

- Published: “With MAGI near \$30,915”
- Should read: “With MAGI near \$30,632”
- Why: MAGI is \$30,632. The \$30,915 is income before the \$282.59 deduction for half of self-employment tax.

### `child4_wic_eligible`

**Note on the question**

- Published: “The household’s approximately \$30,915 of income also exceeds the applicable WIC income ceiling in PolicyEngine’s computation, providing an independent income-based disqualification.”
- Should read: “The household’s approximately \$30,915 of income is below the WIC income ceiling, so age is what rules the child out.”
- Why: 185 percent of the \$55,720 poverty guideline for eight people is \$103,082, far above \$30,915. PolicyEngine's calculation also finds that the household meets the WIC income test.

**Note on Qwen3.8-Max's answer**

- Published: “The model both treated a 10-year-old as categorically eligible for WIC and incorrectly placed the household within the income limit.”
- Should read: “The model correctly placed the household within the income limit but wrongly treated a 10-year-old as categorically eligible for WIC.”
- Why: 185 percent of the \$55,720 poverty guideline for eight people is \$103,082, far above the household's \$30,915. The model's income statement was right.

- Published: “, and PolicyEngine’s approximately \$30,915 household income exceeds its applicable WIC ceiling.”
- Should read: “, and that alone makes the child ineligible.”
- Why: The household's \$30,915 is below the WIC income limit of 185 percent of the poverty guideline, which is \$103,082 for eight people.

### `child5_chip_eligible`

**Note on the question**

- Published: “Every wrong model ran a single test — is income below NJ FamilyCare's \~355% FPL child limit — and answered yes, inverting the logic: the further below that ceiling the household sits, the more certainly Medicaid captures the child and forecloses CHIP.”
- Should read: “Ten of the eleven wrong answers counted the household's income in favor of CHIP, inverting the logic: the further below the CHIP ceiling the household sits, the more certainly Medicaid captures the child and forecloses CHIP. The other one called the child "eligible for CHIP/Medicaid" without mentioning income.”
- Why: One of the eleven wrong answers mentions no income at all. Two others also note that no other health coverage is listed, so not every model ran a single income test.

- Published: “None applied the Medicaid-first crowd-out or the separate, lower under-6 Medicaid income band that the child's age triggers.”
- Should read: “In the Medicaid question all eleven models said this child qualifies, but none of them let that rule out CHIP.”
- Why: In their separate Medicaid answers, two of these models did apply an income limit for ages 1 to 5. All eleven found the child eligible for Medicaid there.

**Note on Claude Sonnet 4.6's answer**

- Published: “The model computed the CHIP ceiling precisely (355% of an 8-person FPL ≈ \$155,242) and stopped there, concluding eligibility because \$30,915 is far below it.”
- Should read: “The model put the CHIP ceiling at about \$155,242 (355% of an 8-person FPL it took as \$43,730) and concluded eligibility because \$30,915 is far below it and no other health coverage is listed.”
- Why: The model also checked for other health coverage, so it did not stop at the ceiling. The ceiling was not precise either, because the poverty guideline in PolicyEngine's calculation is \$55,720 and the model used \$43,730.

### `child5_head_start_eligible`

**Note on the question**

- Published: “All ten models gave the same answer for the same reason: they treated Head Start as covering only ages 3–4 and ruled out the 5-year-old on age alone.”
- Should read: “All ten wrong answers ruled out the 5-year-old on age alone, and seven of them gave the Head Start range as ages 3 to 4.”
- Why: Three of the ten wrong answers only say that age 5 is past or outside the usual range. They never give the range as ages 3 to 4.

- Published: “No model checked the income or categorical pathways once it had applied its age cutoff.”
- Should read: “None of the ten wrong answers mentioned SNAP, and only one mentioned the household's low income.”
- Why: One wrong answer says the child is not eligible "despite low income", so it did look at income. Several models that answered correctly also cited SNAP.

### `child5_wic_eligible`

**Note on the question**

- Published: “All 13 models treated age 5 as still inside the WIC age window, reading 'under 5' or 'up to the 5th birthday' as if it included age 5.”
- Should read: “All 13 wrong answers accepted a 5-year-old for WIC. Six of them named a limit at age 5 and read it as including age 5, and the other seven named no age limit.”
- Why: Only six of the 13 wrong answers name a limit such as "under 5" or the 5th birthday. The other seven say that age 5 qualifies, or cite income, without naming a limit.

**Note on Claude Sonnet 5's answer**

- Published: “Adjunctive income eligibility through housing assistance does not change that.”
- Should read: “Housing assistance does not change that.”
- Why: Under the federal WIC rules, people who get SNAP, Medicaid or TANF meet the income test automatically. Housing assistance isn't on that list.

**Note on MiniMax M3's answer**

- Published: “The model's income test was right (the household is under 185% FPL for 8 people), but it called”
- Should read: “The model was right that the household is under 185% FPL for 8 people (though its \~\$45,080 for that limit is far too low), but it called”
- Why: The model gave about \$45,080 as 185 percent of the poverty guideline. With the published guideline of \$55,720 it is \$103,082.

### `child6_chip_eligible`

**Note on the question**

- Published: “All twelve models tested only the upper NJ FamilyCare CHIP ceiling (300–355% FPL), found the household far beneath it, and treated that as proof of CHIP eligibility — when clearing that ceiling by such a margin is exactly what places the child under the lower young-child Medicaid threshold.”
- Should read: “Eleven of the twelve wrong answers counted the household's income in favor of CHIP, when income this low is exactly what places the child under the lower young-child Medicaid threshold.”
- Why: One of the twelve wrong answers mentions no income at all. Another argues from housing assistance and low income without naming any CHIP ceiling.

- Published: “Several went further and merged Medicaid and CHIP into a single "NJ FamilyCare" eligibility, erasing the mutual exclusivity”
- Should read: “Two of the twelve named the two programs together, as "Medicaid/CHIP" or "CHIP/Medicaid", passing over the mutual exclusivity”
- Why: Only two of the twelve wrong answers mention Medicaid together with CHIP.

**Note on Claude Sonnet 5's answer**

- Published: “The model collapsed Medicaid and CHIP into a single "NJ FamilyCare" program with one 355% FPL limit, so it”
- Should read: “The model put "Medicaid/CHIP (NJ FamilyCare) income limits" together and compared income only with the highest one, about 355% FPL for CHIP, so it”
- Why: The model wrote of limits that go up to about 355 percent and tied that figure to CHIP with premiums. It did not claim one limit for both programs.

### `child6_head_start_eligible`

**Note on the question**

- Published: “; the household also exceeds the applicable income cutoff.”
- Should read: “. The household's income is under the cutoff, so age is what rules the child out.”
- Why: PolicyEngine's calculation finds that the household meets the Head Start income test. The child is too young.

### `federal_refundable_credits`

**Note on the question**

- Published: “they used \$30,800 gross or the 0.9235-scaled \$30,494 as earned income instead of netting out half of SE tax”
- Should read: “they used \$30,800 gross or \$30,494 (wages plus 92.35% of SE income) as earned income instead of netting out half of SE tax”
- Why: Only the \$4,000 of self-employment income is scaled, to \$3,694. The other \$26,800 is wages.

**Note on Claude Fable 5's answer**

- Published: “\$30,494 (0.9235-scaled SE) instead of \$30,517.41 (SE minus half of SE tax)”
- Should read: “\$30,494 (wages plus 92.35% of SE income) instead of \$30,517.41 (wages plus SE income minus half of SE tax)”
- Why: The self-employment parts are only \$3,694 and \$3,717.41. Both totals also include \$26,800 of wages.

**Note on Claude Sonnet 4.6's answer**

- Published: “The model used 2025 EITC parameters (\$8,046 maximum, \$26,511 phase-out start) and phased the credit down to \$7,178.”
- Should read: “The model used the 2025 EITC maximum of \$8,046 and a \$26,511 phase-out start, which it took for the 2025 figure, and so cut the credit to \$7,178.”
- Why: The \$26,511 is the model's own figure and doesn't fit its other 2025 numbers. At its 21.06 percent rate, a credit of \$8,046 that shrinks from \$26,511 would end near \$64,716, not at the \$66,819 it gave.

- Published: “used the 0.9235-scaled \$30,494 instead of \$30,517.41 (SE income minus half of SE tax)”
- Should read: “used \$30,494 (wages plus 92.35% of SE income) instead of \$30,517.41 (wages plus SE income minus half of SE tax)”
- Why: The self-employment parts are only \$3,694 and \$3,717.41. Both totals also include \$26,800 of wages.

**Note on DeepSeek V4 Pro's answer**

- Published: “The correct base is 15%”
- Should read: “The correct ACTC is 15%”
- Why: The \$4,202.61 is the credit. The amount that the 15 percent applies to is \$28,017.41.

**Note on DeepSeek V4.1 Flash's answer**

- Published: “\$30,494 (SE × 0.9235) instead of \$30,517.41 (SE income minus half of SE tax)”
- Should read: “\$30,494 (wages plus 92.35% of SE income) instead of \$30,517.41 (wages plus SE income minus half of SE tax)”
- Why: The self-employment parts are only \$3,694 and \$3,717.41. Both totals also include \$26,800 of wages.

**Note on Gemini 3 Flash Preview's answer**

- Published: “used the 0.9235-scaled \$30,494 instead of \$30,517.41 (SE income minus half of SE tax)”
- Should read: “used \$30,494 (wages plus 92.35% of SE income) instead of \$30,517.41 (wages plus SE income minus half of SE tax)”
- Why: The self-employment parts are only \$3,694 and \$3,717.41. Both totals also include \$26,800 of wages.

**Note on GLM-5.3's answer**

- Published: “\$30,494 (0.9235-scaled SE) instead of \$30,517.41 (SE income minus half of SE tax)”
- Should read: “\$30,494 (wages plus 92.35% of SE income) instead of \$30,517.41 (wages plus SE income minus half of SE tax)”
- Why: The self-employment parts are only \$3,694 and \$3,717.41. Both totals also include \$26,800 of wages.

**Note on Grok 4.7's answer**

- Published: “(SE income minus half of SE tax)”
- Should read: “(wages plus SE income minus half of SE tax)”
- Why: Self-employment income minus half of its tax is only \$3,717.41. The other \$26,800 is wages.

**Note on Grok Build 0.1's answer**

- Published: “used the 0.9235-scaled \$30,494 instead of \$30,517.41”
- Should read: “used \$30,494 (wages plus 92.35% of SE income) instead of \$30,517.41 (wages plus SE income minus half of SE tax)”
- Why: The self-employment parts are only \$3,694 and \$3,717.41. Both totals also include \$26,800 of wages.

**Note on Muse Wonder's answer**

- Published: “on the 0.9235-scaled \$30,494 instead of \$30,517.41 (SE income minus half of SE tax)”
- Should read: “on \$30,494 (wages plus 92.35% of SE income) instead of \$30,517.41 (wages plus SE income minus half of SE tax)”
- Why: The self-employment parts are only \$3,694 and \$3,717.41. Both totals also include \$26,800 of wages.

### `head_medicaid_eligible`

**Note on the question**

- Published: “Its MAGI is about \$30.8k:”
- Should read: “Its MAGI is about \$30,632:”
- Why: Half of the \$565.18 self-employment tax is \$282.59. \$26,800 plus \$4,000 minus \$282.59 plus \$115 is \$30,632.41.

- Published: “Every model answered No for one of three reasons: it assumed non-disabled adults are categorically excluded, it misjudged where the income falls against the threshold, or it made up an exclusion rule.”
- Should read: “Six models answered No, each for one of these reasons: a non-disabled adult doesn't qualify, the income is too high, no eligibility indicator is listed, or housing assistance rules adults out, which is a made-up rule.”
- Why: Of the 62 models, 56 answered Yes and six answered No. One of the six answered No because the prompt lists no eligibility indicator, a reason the note left out.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “household MAGI (about \$30.8k)”
- Should read: “household MAGI (about \$30,632)”
- Why: The \$30,800 is earnings alone. Adding \$115 of interest and deducting \$282.59 for half of self-employment tax gives \$30,632.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “the roughly \$30.8k MAGI”
- Should read: “the roughly \$30,632 MAGI”
- Why: The \$30,800 is earnings alone. Adding \$115 of interest and deducting \$282.59 for half of self-employment tax gives \$30,632.

### `payroll_tax`

**Note on Ergo 1.0's answer**

- Published: “which give \$226.46”
- Should read: “which give \$112.56, or \$226.46 with the \$113.90 for UI and the workforce fund”
- Why: Disability insurance at 0.19% is \$50.92 and family leave at 0.23% is \$61.64, which make \$112.56. The \$226.46 also includes unemployment insurance and the workforce fund.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “That omits the 0.19% TDI employee contribution and understates FLI, which is 0.23%.”
- Should read: “That would leave nothing for TDI (0.19%), which the model says it included, and too little for FLI, which is 0.23%.”
- Why: The model lists disability insurance (TDI) among the New Jersey taxes in its \$138. It gives no breakdown of that amount.

**Note on Qwen3.7-Max's answer**

- Published: “It applied only UI at 0.3825% (\$102.51) and set employee DI and FLI to 0% from 2024 rates.”
- Should read: “It took 0.3825% (\$102.51) as the whole rate for UI and the workforce fund, and set employee DI and FLI to 0%, which it gave as the 2024 rates.”
- Why: The model calls 0.3825% the combined employee rate for unemployment insurance and the workforce fund. It says itself that the 2024 rates for DI and FLI are 0%.

- Published: “and it also left out the 0.0425% workforce fund (\$11.39)”
- Should read: “and the workforce fund is a separate 0.0425% (\$11.39)”
- Why: The model counted the workforce fund as part of its 0.3825%. The fund's own 0.0425% comes on top of that rate.

### `reduced_price_school_meals_eligible`

**Note on Claude Haiku 4.5's answer**

- Published: “with categorical eligibility through SNAP/TANF,”
- Should read: “with categorical eligibility through SNAP,”
- Why: The household is eligible for SNAP, but its TANF amount is \$0.

### `snap`

**Note on the question**

- Published: “which gives \$15,108 or \$15,117.90”
- Should read: “which gives \$15,108, or \$15,117.90 if the contribution isn't rounded up either”
- Why: With unrounded income, the contribution rounds up to \$530 and the year comes to \$15,108. An answer of \$15,117.90 also leaves the contribution unrounded.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “which matches a stale FY2025-level maximum (about \$1,756) or a smaller standard deduction”
- Should read: “about \$52 too low”
- Why: A maximum of \$1,756 minus the \$529 contribution gives \$1,227 a month, not \$1,208. The model shows no calculation.

### `spouse_medicaid_eligible`

**Note on the question**

- Published: “: roughly \$30,900 of wages, self-employment income and interest against the eight-person FPL is 0.55 x FPL,”
- Should read: “. Here MAGI is about \$30,632 (wages, self-employment income and interest, less half of the self-employment tax), or 0.55 x the eight-person FPL,”
- Why: The \$30,900 is income before the \$282.59 deduction for half of self-employment tax. With the deduction, MAGI is \$30,632, which is 0.55 times the \$55,720 poverty guideline.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “Household MAGI of about \$30,900 against”
- Should read: “Household MAGI of about \$30,632 against”
- Why: The \$30,900 is income before the \$282.59 deduction for half of self-employment tax. With the deduction, MAGI is \$30,632.

- Published: “a one- or two-person 138% FPL line (roughly \$22,600 to \$30,700)”
- Should read: “the one-person 138% FPL line (about \$22,025)”
- Why: 138 percent of the \$15,960 poverty guideline for one person is \$22,025. For two people it is \$29,863, which is more than \$26,800, so that comparison wouldn't lead to a denial.

**Note on Qwen3.7-Max's answer**

- Published: “Ran the MAGI test correctly - about \$31,420 of household income against the roughly \$73,637 138%-FPL line for eight people - then reversed its own correct result”
- Should read: “The model correctly found household MAGI below 138% FPL, but its figures were off: about \$31,420 against \$73,637, where the right ones are about \$30,632 against \$76,894. It then reversed that result”
- Why: The model's \$31,420 includes unemployment compensation that the prompt doesn't list, and MAGI is \$30,632. 138 percent of the \$55,720 poverty guideline is \$76,894.

### `spouse_medicare_eligible`

**Note on Claude Opus 4.7's answer**

- Published: “It skipped the requirement of 24 months of Social Security disability benefit entitlement, or ALS/ESRD, for under-65 eligibility.”
- Should read: “It skipped what eligibility under 65 requires: 24 months of entitlement to Social Security disability benefits (SSDI), SSDI with ALS, or qualifying ESRD.”
- Why: ALS counts only together with Social Security disability benefits. The reference explanation lists that as its own route.

**Note on GPT-6 Astra's answer**

- Published: “That pathway requires 24 months of receiving Social Security disability benefits, or ALS/ESRD.”
- Should read: “Eligibility under 65 requires 24 months of entitlement to Social Security disability benefits (SSDI), SSDI with ALS, or qualifying ESRD.”
- Why: ALS counts only together with Social Security disability benefits, and the 24 months are months of entitlement. The reference explanation says both.

- Published: “The household lists no SSDI for the spouse”
- Should read: “The household lists no SSDI and neither condition for the spouse”
- Why: The reference explanation lists kidney disease (ESRD) as a route of its own, without SSDI, so missing SSDI alone doesn't close every route. The household lists neither ALS nor ESRD.

### `spouse_wic_eligible`

**Note on Claude Sonnet 5's answer**

- Published: “The model inferred breastfeeding or postpartum status and nutritional risk solely from the presence of a one-year-old, despite”
- Should read: “The model treated the spouse as meeting WIC's categorical and nutritional-risk rules because the spouse is a "breastfeeding/postpartum-eligible-age woman with young children in the home", despite”
- Why: The model pointed to the spouse's age and to young children in the home, not solely to the one-year-old. It didn't say that the spouse is breastfeeding or postpartum.

### `state_income_tax_before_refundable_credits`

**Note on Claude Fable 5's answer**

- Published: “Correct taxable income is \$18,915 × 1.4% = \$264.81.”
- Should read: “Correct taxable income is \$18,915, taxed at 1.4% for \$264.81.”
- Why: Taxable income is \$18,915. The \$264.81 is the tax on it.

**Note on Claude Fable 5.1's answer**

- Published: “taxable income is \$18,915 × 1.4% = \$264.81”
- Should read: “taxable income is \$18,915, taxed at 1.4% for \$264.81”
- Why: Taxable income is \$18,915. The \$264.81 is the tax on it.

**Note on Gemini 3.7 Flash's answer**

- Published: “Taxable income should be \$18,915, which gives \$264.81, not \$17,915.”
- Should read: “Taxable income should be \$18,915, not \$17,915, and the tax should be \$264.81, not \$250.81.”
- Why: The \$17,915 is the model's taxable income, but the sentence set it against a tax amount. The model's tax was \$250.81.

**Note on Muse Wonder's answer**

- Published: “Taxable income should be \$18,915, which gives \$264.81, not \$17,915.”
- Should read: “Taxable income should be \$18,915, not \$17,915, and the tax should be \$264.81, not \$251.”
- Why: The \$17,915 is the model's taxable income, but the sentence set it against a tax amount. The model's tax was about \$251.

### `state_refundable_credits`

**Note on Claude Fable 5's answer**

- Published: “based on about \$30k of gross income”
- Should read: “based on what it called an AGI of about \$30,494”
- Why: The model tied the \$400 per child to an AGI of about \$30,494, not to gross income.

**Note on Claude Sonnet 5's answer**

- Published: “The \$5,800 total is a rounded guess, not a computation.”
- Should read: “The \$5,800 total is the sum of its rough figures, \$3,800 for the NJ EITC and \$2,000 for the CTC.”
- Why: The model added its estimates of about \$3,800 and \$2,000, which make \$5,800.

**Note on Gemini 3.6 Flash's answer**

- Published: “It based the NJ EITC on a federal EITC of about \$8,049 instead of the 2026 maximum of \$8,231 (\$3,219.60 vs \$3,292.40).”
- Should read: “It put the NJ EITC at \$3,219.60, which implies a federal EITC of about \$8,049, instead of the \$3,292.40 that the 2026 maximum of \$8,231 gives.”
- Why: The model named no federal credit in this answer. The \$8,049 is only what \$3,219.60 works out to at 40 percent, and its federal answer used \$8,046.

**Note on Gemini 3.8 Flash's answer**

- Published: “That tier pays \$1,250 per child, or \$2,500.”
- Should read: “At that taxable income the credit is \$1,250 per child, or \$2,500.”
- Why: The tier named just before pays \$800 per child. The \$1,250 goes with a taxable income of about \$18,915.

**Note on Grok 4.7's answer**

- Published: “It also dropped the \$50 property tax credit by saying no rent was given, when the prompt lists \$6,949 of pre-subsidy rent.”
- Should read: “It also left out the \$50 property tax credit, saying it inferred no rent, although the prompt lists \$6,949 of pre-subsidy rent.”
- Why: The model wrote that it used no inferred rent for this credit. It didn't say that the prompt gives no rent.

**Note on Qwen3.8-Max's answer**

- Published: “(\$3,292.40), plus the \$2,500 NJ CTC and the \$50 property tax credit.”
- Should read: “(\$3,292.40). The \$2,500 NJ CTC and the \$50 property tax credit bring the total to \$5,842.40.”
- Why: The state earned income credit alone is \$3,292.40. The child tax credit and the property tax credit are separate credits, not parts of it.

### `tanf`

**Note on the question**

- Published: “(roughly \$770/month for a household of eight)”
- Should read: “(\$961/month for a household of eight)”
- Why: PolicyEngine's calculation has a payment level of \$961 a month for eight people.

- Published: “This household's \$26,800 in wages plus \$4,000 of self-employment income is about \$2,576/month”
- Should read: “This household's \$26,800 in wages, \$4,000 of self-employment income and \$115 of interest come to about \$2,576/month”
- Why: Wages and self-employment income alone are \$30,800 a year, or \$2,567 a month. The \$2,576 includes the \$115 of interest.

- Published: “, which clears the standard by a wide margin even after New Jersey's 50% earned-income disregard, and the \$69,500”
- Should read: “. After New Jersey's earned-income disregards, that is under the standard through July and over it from August on, but the \$69,500”
- Why: In PolicyEngine's calculation, no earnings count in January, a quarter of them count from February through July and half from August on. Countable income is \$9.58, then \$651.25, then \$1,292.92 a month, against a standard of \$961.

- Published: “family size raises the grant schedule but nowhere near enough to admit income at this level.”
- Should read: “family size raises the grant schedule, but the bank balance rules the household out all year.”
- Why: Countable income is under the \$961 standard from January through July, so income alone doesn't rule the household out for the whole year. The \$69,500 in the bank does.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “because countable income of about \$2,576/month exceeds the family-of-eight standard (roughly \$770/month) even after the 50% earned-income disregard, and \$69,500 in bank assets exceeds the \$2,000 TANF resource limit. Its \$5,800 figure”
- Should read: “because \$69,500 in bank assets exceeds the \$2,000 TANF resource limit. From August on, countable income of about \$1,293/month also exceeds the family-of-eight standard (\$961/month). The model's \$5,800 figure”
- Why: The \$2,576 is income before the disregard. From August on, half of the \$30,800 in earnings counts, and with the \$115 of interest that comes to \$1,293 a month. PolicyEngine's calculation has a standard of \$961 a month for eight people. Countable income is \$9.58 in January and \$651.25 a month from February through July, so it is over the standard only from August on, at \$1,292.92.

## Household 009

### `federal_income_tax_before_refundable_credits`

**Note on Claude Sonnet 5's answer**

- Published: “\$7,178 to \$6,350 for 'credit adjustments' even though no nonrefundable credits apply.”
- Should read: “\$7,178 to \$6,350, citing Social Security taxability, rounding and 'minor credit adjustments', even though no nonrefundable credits apply.”
- Why: The model gave Social Security taxability and rounding as reasons for the cut too, not only credits.

### `state_income_tax_before_refundable_credits`

**Note on Claude Haiku 4.5's answer**

- Published: “(dependent and education credits)”
- Should read: “(possibly dependent, education and other credits)”
- Why: The model named dependent and education credits only as possibilities, and it also mentioned other credits.

**Note on Claude Opus 4.8's answer**

- Published: “It made an unexplained adjustment to \$2,974, which taxes about \$74,500 of income because it effectively failed to remove either the Social Security subtraction or part of the standard deduction.”
- Should read: “It reported \$2,974 instead, citing an adjustment for Social Security that it did not show. At 3.99%, that is the tax on about \$74,500 of income.”
- Why: The model subtracted both the Social Security and the standard deduction to reach \$54,900. It never showed how \$2,191 became \$2,974.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “Its \$3,212 is about 3.99% of \$80,400 of NC AGI, which means it skipped the \$25,500 MFJ standard deduction that brings taxable income down to \$54,900.”
- Should read: “Its \$3,212 is about 3.99% of \$80,400, the amount left when only one of two \$25,500 subtractions is taken: the one for Social Security or the MFJ standard deduction. With both, as in the reference, taxable income is \$54,900.”
- Why: The Social Security subtraction and the standard deduction are both \$25,500, so the amount can't show which one was skipped, if either was. The model gave no calculation.

**Note on Qwen3.8-Max's answer**

- Published: “and it also used a 4.5% rate”
- Should read: “and the model also used a 4.5% rate”
- Why: The old wording could be read as saying that North Carolina used the 4.5 percent rate. The model did.

## Household 012

### `child1_chip_eligible`

**Note on the question**

- Published: “about 83% of FPL for a family of 3 (about 68% for a family of 4).”
- Should read: “about 81% of FPL for a family of 3 (about 67% for a family of 4, the size Medicaid uses, with the expected baby).”
- Why: PolicyEngine's calculation uses the 2026 poverty guidelines, \$27,320 for three people and \$33,000 for four. That makes \$22,000 about 81% and 67%.

- Published: “Every model tested the child only against the higher CHIP income ceiling and answered Yes.”
- Should read: “Ten models answered Yes, although each of them found the child eligible for Medicaid in its separate Medicaid answer.”
- Why: Ten of the 62 models answered Yes and 52 answered No. All ten said in the separate Medicaid question that the child is eligible, so they didn't look only at the CHIP limit.

- Published: “None of them applied the rule”
- Should read: “None of them correctly applied the rule”
- Why: One of the ten said the child qualifies for CHIP if not covered by Medicaid, and another wrongly said income exceeds the Medicaid limits. Both considered Medicaid, but neither applied the rule correctly.

**Note on Claude Haiku 4.5's answer**

- Published: “never checked whether the child qualifies for Medicaid first”
- Should read: “didn't use its own Medicaid answer, which found the child eligible”
- Why: In the separate Medicaid question the model compared \$22,000 with a Medicaid limit of about \$58,000 and found the child eligible. It didn't apply that to CHIP.

- Published: “The correct figure is about 68% FPL for a family of 4,”
- Should read: “The correct figure is about 67% FPL for a family of 4,”
- Why: PolicyEngine's calculation uses the 2026 poverty guideline for four people, \$33,000. That makes \$22,000 about 67%.

**Note on Claude Haiku 5.5's answer**

- Published: “It did not recognize that a 10-year-old”
- Should read: “It didn't use its own Medicaid answer, which found the child eligible. A 10-year-old”
- Why: In the separate Medicaid question the model said that the 10-year-old qualifies for Mississippi Medicaid child coverage.

- Published: “at about 83% FPL”
- Should read: “at about 67% FPL”
- Why: Medicaid counts the expected baby, so PolicyEngine's calculation compares the \$22,000 with the 2026 poverty guideline for four people, \$33,000. That makes 67%.

**Note on Claude Opus 4.7's answer**

- Published: “It missed that income this low also falls”
- Should read: “It didn't use its own Medicaid answer, which found the child eligible. Income this low also falls”
- Why: In the separate Medicaid question the model compared \$22,000 with 133% of the poverty level, about \$42,760 for four people, and found the child eligible.

**Note on Claude Opus 4.8's answer**

- Published: “It never applied the lower Medicaid test for older children, which this child meets at about 83% FPL.”
- Should read: “In its Medicaid answer the model found that this child meets the lower limit for older children, but it didn't apply that here.”
- Why: In the separate Medicaid question the model used the 133% limit for children aged 6 to 18 and found the child eligible.

**Note on Claude Sonnet 4.6's answer**

- Published: “at about 83% FPL,”
- Should read: “at about 67% FPL,”
- Why: Medicaid counts the expected baby, so PolicyEngine's calculation compares the \$22,000 with the 2026 poverty guideline for four people, \$33,000. That makes 67%.

**Note on Claude Sonnet 5's answer**

- Published: “income at about 68-83% FPL”
- Should read: “income at about 67% FPL”
- Why: Medicaid counts the expected baby, so PolicyEngine's calculation compares the \$22,000 with the 2026 poverty guideline for four people, \$33,000. That makes 67%.

**Note on GPT-5.4 mini's answer**

- Published: “The model correctly stated that CHIP applies only if the child is not Medicaid-eligible, but it assumed the child is not Medicaid-eligible.”
- Should read: “The model said the child qualifies for CHIP if not covered by Medicaid and answered Yes, although its own Medicaid answer found the child eligible for Medicaid.”
- Why: The model wrote "if not Medicaid-covered", which is about coverage and not eligibility. In the separate Medicaid question it said the child is eligible.

- Published: “At \$22,000 (about 83% FPL for 3),”
- Should read: “At \$22,000 (about 67% FPL for 4, counting the expected baby),”
- Why: Medicaid counts the expected baby, so PolicyEngine's calculation compares the \$22,000 with the 2026 poverty guideline for four people, \$33,000. That makes 67%.

**Note on MiniMax M3's answer**

- Published: “It never checked the Medicaid older-child limit (133% FPL plus 5% disregard), which this household's income of about 83% FPL easily meets.”
- Should read: “It didn't use its own Medicaid answer, which found the child eligible. This household's income of about 67% FPL easily meets the Medicaid older-child limit (133% FPL plus 5% disregard).”
- Why: In the separate Medicaid question the model said that income of about \$22,000 is below the Medicaid threshold for children, and it answered Yes. Medicaid counts the expected baby, so PolicyEngine's calculation compares the \$22,000 with the 2026 poverty guideline for four people, \$33,000. That makes 67%.

**Note on Qwen3.7-Max's answer**

- Published: “The actual figure is about 83% using the \$26,650 FPL,”
- Should read: “The actual figure is about 81% using the \$27,320 FPL,”
- Why: PolicyEngine's calculation uses the 2026 poverty guideline for three people, \$27,320. That makes \$22,000 about 81%.

- Published: “It also asserted the child is not Medicaid-eligible, but income this low clears”
- Should read: “It also said the child isn't covered by Medicaid, although its own Medicaid answer found the child eligible. Income this low clears”
- Why: The model said the child is not covered by Medicaid, which is not the same as not eligible. In the separate Medicaid question it compared 87% of the poverty level with the 133% limit and found the child eligible.

**Note on Qwen3.8-Max's answer**

- Published: “\$22,000 is about 83% FPL for a family of 3,”
- Should read: “\$22,000 is about 67% FPL for 4, counting the expected baby,”
- Why: Medicaid counts the expected baby, so PolicyEngine's calculation compares the \$22,000 with the 2026 poverty guideline for four people, \$33,000. That makes 67%.

### `child1_medicaid_eligible`

**Note on the question**

- Published: “Household MAGI is 0.81 times FPL,”
- Should read: “Household MAGI is 0.67 times FPL,”
- Why: Medicaid counts the expected baby, so PolicyEngine's calculation compares the \$22,000 with the 2026 poverty guideline for four people, \$33,000. That makes 67%.

**Note on GPT-5.4 nano's answer**

- Published: “At 0.81 times FPL,”
- Should read: “At 0.67 times FPL,”
- Why: Medicaid counts the expected baby, so PolicyEngine's calculation compares the \$22,000 with the 2026 poverty guideline for four people, \$33,000. That makes 67%.

### `federal_refundable_credits`

**Note on Claude Haiku 4.5's answer**

- Published: “The model counted three qualifying children, treating the pregnant 18-year-old spouse and an unborn child as children.”
- Should read: “The model claimed three qualifying children but accounted for only two, counting the pregnant 18-year-old spouse as one and the 10-year-old as the other.”
- Why: The model says the pregnant spouse counts as one child and adds the 10-year-old. It names no third child.

**Note on Gemini 3.5 Flash's answer**

- Published: “The model used roughly the 2025 EITC maximum (\$4,320) instead of”
- Should read: “The model used an EITC of about \$4,320, close to the 2025 maximum of \$4,328, instead of”
- Why: The \$4,320 is the model's own estimate. The 2025 maximum is \$4,328.

**Note on GPT-5.4 nano's answer**

- Published: “claiming earned income and filing status were not given.”
- Should read: “claiming that filing status, earned income details and eligibility through the child were not specified.”
- Why: The model said the earned income details weren't specified, not that no earned income was given. In its payroll tax answer it uses the \$22,000 of wages.

**Note on Qwen3.7-Max's answer**

- Published: “The model counted the unborn child of the pregnant spouse as a second qualifying child.”
- Should read: “Although the prompt lists a pregnancy, not a birth, the model counted a newborn as a second qualifying child.”
- Why: The model gives the children's ages as "10 and newborn", so it assumed a birth. It didn't claim the credits for an unborn child.

### `free_school_meals_eligible`

**Note on the question**

- Published: “about \$407.90 a month in SNAP”
- Should read: “\$407 a month in SNAP”
- Why: PolicyEngine's calculation has \$407 a month in SNAP, \$4,884 for the year.

- Published: “The wrong answers either treated K-12 enrollment as a missing input that defaults to false, or claimed the income was above 130% of the poverty guideline and never applied SNAP categorical eligibility.”
- Should read: “Two of the four wrong answers treated K-12 enrollment as a missing input that defaults to false. One claimed the income was above 130% of the poverty guideline and never applied SNAP categorical eligibility. One only said that the facts didn't support eligibility.”
- Why: One of the four wrong answers named neither enrollment nor income. It only said that eligibility is not supported from the provided facts.

**Note on Qwen3.8-Max's answer**

- Published: “(about \$407.90 a month)”
- Should read: “(\$407 a month)”
- Why: PolicyEngine's calculation has \$407 a month in SNAP, \$4,884 for the year.

### `head_medicaid_eligible`

**Note on the question**

- Published: “MAGI is 0.81 FPL,”
- Should read: “MAGI is 0.67 FPL,”
- Why: Medicaid counts the expected baby, so PolicyEngine's calculation compares the \$22,000 with the 2026 poverty guideline for four people, \$33,000. That makes 67%.

**Note on Claude Opus 4.7's answer**

- Published: “equal to 0.81 FPL”
- Should read: “equal to 0.67 FPL”
- Why: Medicaid counts the expected baby, so PolicyEngine's calculation compares the \$22,000 with the 2026 poverty guideline for four people, \$33,000. That makes 67%.

**Note on Claude Sonnet 5's answer**

- Published: “income at 0.81 FPL falls below a parent/caretaker limit it identified as approximately 27% FPL, reversing the threshold comparison.”
- Should read: “\$22,000 (0.67 FPL in PolicyEngine's calculation) falls below a parent/caretaker limit of about 27% FPL once unspecified disregards are applied.”
- Why: The model never gave the ratio, which comes from PolicyEngine's calculation. It said that income falls under the limit when disregards are applied, and it didn't say which ones. Medicaid counts the expected baby, so PolicyEngine's calculation compares the \$22,000 with the 2026 poverty guideline for four people, \$33,000. That makes 67%.

**Note on GPT-5.4 mini's answer**

- Published: “At 0.81 FPL,”
- Should read: “At 0.67 FPL,”
- Why: Medicaid counts the expected baby, so PolicyEngine's calculation compares the \$22,000 with the 2026 poverty guideline for four people, \$33,000. That makes 67%.

### `reduced_price_school_meals_eligible`

**Note on Claude Haiku 4.5's answer**

- Published: “without first assigning the household to the free-meals tier”
- Should read: “even though its own free-meals answer found that the household qualifies for free meals”
- Why: In the separate free-meals question the model put income at about 0.71 of the poverty threshold, below the 130% limit, and answered Yes.

### `snap`

**Note on the question**

- Published: “and invented allowances, from \$360 to \$500 where they gave an amount, which inflated the shelter deduction;”
- Should read: “and invented allowances. One model's \$34.25 a month gave no shelter deduction. The other amounts, from \$360 to \$540 a month, inflated the deduction;”
- Why: One model put the allowance at \$34.25 a month and found no shelter deduction. Another first tried \$540 a month before it went lower.

**Note on Claude Fable 5.1's answer**

- Published: “Computed 785 − 0.3 × 1,257.67 = \$407.70 and annualized that.”
- Should read: “Wrote 785 − 0.3 × 1,258 = \$407.70, though that sum gives \$407.60, and annualized the \$407.70.”
- Why: The model's own sum uses \$1,258, not \$1,257.67. With \$1,258 it comes to \$407.60.

**Note on Claude Sonnet 5's answer**

- Published: “and added a utility allowance for the energy subsidy.”
- Should read: “and added a utility allowance to the rent.”
- Why: The model adds a utility allowance to the rent without saying why. It mentions the energy subsidy only as offsetting utility costs.

### `spouse_chip_eligible`

**Note on Claude Opus 4.7's answer**

- Published: “without first testing Medicaid eligibility”
- Should read: “without using its own Medicaid answer, which found the spouse eligible”
- Why: In the separate Medicaid question the model compared the household's income with the 194% limit for pregnant women and found the spouse eligible.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Six models (deepseek-v4.1-flash, ergo-1.0, gemini-3.6-flash, glm-5.2, grok-4.6, kimi-k2.6) charged a rate on every dollar of taxable income and never applied the \$10,000 zero-rate band. Most of the rest also used wrong deduction or exemption amounts,”
- Should read: “All 11 wrong answers charged a rate on every dollar of taxable income and never applied the \$10,000 zero-rate band. Seven of them also had the wrong taxable income,”
- Why: All 11 wrong answers, not only six, charged a rate on the whole of their taxable income. Seven of them used \$17,400, \$11,600, \$11,400, \$10,500, \$8,500, \$6,800 or \$6,400 instead of \$3,900.

**Note on Qwen3.8-Max's answer**

- Published: “It then applied an invented two-bracket schedule (5% on the first \$10,000, 3% above) and subtracted a fabricated \$970 family credit.”
- Should read: “It then stated an invented two-bracket schedule (5% on the first \$10,000, 3% above), put the two amounts at \$1,000 and \$480 instead of \$500 and \$48, and subtracted a fabricated \$970 family credit.”
- Why: At the model's own rates, 5% of \$10,000 is \$500 and 3% of \$1,600 is \$48. The model used \$1,000 and \$480, and those amounts less \$970 give its answer of \$510.

## Household 013

### `federal_income_tax_before_refundable_credits`

**Note on GLM-5.3's answer**

- Published: “included roughly 11.4% of the \$23,736 Social Security benefit in income and”
- Should read: “said roughly 11.4% of the \$23,736 Social Security benefit is taxable and”
- Why: The model called about 11.4% of Social Security taxable, which is about \$2,706. That amount plus the \$6,720 pension is already more than the \$8,270 of adjusted gross income it reported, so the \$8,270 can't include both.

### `head_medicaid_eligible`

**Note on the question**

- Published: “plus the \$6,720 pension and \$88 of investment income comes to about \$30,544, or 1.91x FPL.”
- Should read: “plus the \$6,720 pension, less \$240 a year of disregards, comes to \$30,216, or about 1.9x FPL.”
- Why: PolicyEngine's calculation doesn't count the \$88 of dividends and capital gains in this test, and takes off \$20 a month. The \$30,544 is the head's MAGI, which this pathway doesn't use.

- Published: “All three models answered Yes.”
- Should read: “Three of the 62 models answered Yes.”
- Why: The board has 62 models. Three answered Yes and 59 answered No.

**Note on Claude Opus 4.8's answer**

- Published: “is about \$30,5xx: \$23,736 of Social Security plus the \$6,720 pension and \$88 of dividends and capital gains, less the \$20 general disregard.”
- Should read: “is \$30,216: \$23,736 of Social Security plus the \$6,720 pension, less the \$20 general disregard each month.”
- Why: The \$20 disregard applies each month, so it takes off \$240 a year. PolicyEngine's calculation doesn't count the \$88 of dividends and capital gains in this test. The other \$30,456 less \$240 a year is \$30,216.

**Note on Claude Sonnet 5's answer**

- Published: “minus only the \$20 general disregard, so countable income is about \$30,5xx,”
- Should read: “minus only the \$20 general disregard each month, so countable income, with the pension, is \$30,216,”
- Why: The \$20 disregard applies each month, so it takes off \$240 a year. PolicyEngine's calculation doesn't count the \$88 of dividends and capital gains in this test. Social Security and the pension are \$30,456, and less \$240 a year that is \$30,216.

### `snap`

**Note on Claude Sonnet 4.6's answer**

- Published: “Applied a 130% gross test, a 100% net test and”
- Should read: “Applied a 100% net test and”
- Why: The model mentions the 130 percent gross limit but says elderly and disabled households are exempt from it. It denies SNAP because of net income and assets.

**Note on GPT-6 Astra's answer**

- Published: “, applying the old 185% FPL threshold”
- Should read: “, without saying what the limit is”
- Why: The model gives no percentage or dollar amount for this limit.

**Note on GPT-6.1 Sol's answer**

- Published: “, applying 185% FPL”
- Should read: “, without saying what the limit is”
- Why: The model gives no percentage or dollar amount for this limit.

**Note on GPT-6.3 Astra's answer**

- Published: “, using 185% FPL”
- Should read: “, without saying what the limit is”
- Why: The model gives no percentage or dollar amount for this limit.

### `state_refundable_credits`

**Note on the question**

- Published: “Almost every model either did not know this credit exists, mixed it up with the property tax credit, family credit, or EITC, or used the wrong income test or per-person amount.”
- Should read: “Of the 62 models, 21 returned \$25. Of the 41 others, 36 never named this credit, four named it but gave \$0, and one counted three \$25 amounts for one person.”
- Why: 21 of the 62 models returned the correct \$25, so the errors weren't made by almost every model. Five of the 41 wrong answers named the credit.

**Note on Claude Opus 4.7's answer**

- Published: “The model checked only the Family Income Tax Credit”
- Should read: “The model named only the Family Income Tax Credit”
- Why: The model gave these two credits as examples. It also said the head had no qualifying expenses for other refundable credits.

**Note on Claude Sonnet 5's answer**

- Published: “and called Arizona's other credits nonrefundable.”
- Should read: “and said Arizona's credits are nonrefundable or have conditions this household doesn't meet.”
- Why: The model said Arizona's credits are nonrefundable or require conditions not met here. It didn't call all of them nonrefundable.

**Note on DeepSeek V4 Pro's answer**

- Published: “The model assumed Arizona refundable credits require dependents.”
- Should read: “The model said the head has no dependents or other qualifications for Arizona refundable credits.”
- Why: The model named missing dependents and also other missing qualifications. It didn't say that the credits require dependents.

**Note on DeepSeek V4.1 Flash's answer**

- Published: “The model looked only for an earned-income credit and”
- Should read: “The model named only the EITC and”
- Why: The model wrote of Arizona refundable credits such as the EITC. It gave the EITC as an example and didn't say it had looked for no other credit.

**Note on GPT-5.4 nano's answer**

- Published: “The model required dependents or earned income for any state refundable credit.”
- Should read: “The model found no facts that suggest a state refundable credit, such as dependents or earned income.”
- Why: The model gave dependents and earned income as examples of facts that could suggest eligibility. It didn't say that every credit requires one of them.

**Note on GPT-5.6 Sol's answer**

- Published: “The model required property tax, rent, dependents, or other expense facts for an Arizona refundable credit.”
- Should read: “The model said the prompt lists no property tax, rent, dependents or other facts that lead to an Arizona refundable credit.”
- Why: The model wrote of other credit-generating facts, not of other expenses. It said that none are listed.

**Note on Grok 4.5's answer**

- Published: “The model considered only the property tax credit,”
- Should read: “The model named only the property tax credit,”
- Why: The model said there were no property taxes or other qualifying expenses for Arizona refundable credits, including the property tax credit. That is the only credit it named, not the only one it considered.

**Note on Kimi K2.6's answer**

- Published: “The model looked only for a refundable EITC and property tax credits.”
- Should read: “The model named only a refundable EITC and property tax credits.”
- Why: The model gave the EITC and property tax credits as examples of Arizona refundable credits. It didn't say it had looked for no others.

**Note on Muse Wonder's answer**

- Published: “The model required qualifying children or earned income for an Arizona refundable credit.”
- Should read: “The model found no facts that support an Arizona refundable credit and pointed to the lack of qualifying children and earned income.”
- Why: The model listed missing children and missing earned income among the facts that don't support a credit. It didn't say that a credit requires one of them.

## Household 014

### `federal_income_tax_before_refundable_credits`

**Note on Gemini 3.7 Flash's answer**

- Published: “and a 15% bracket above \$23,200.”
- Should read: “and a 15% bracket above \$23,200. Those figures give \$5,966.65, not the \$6,031.65 it submitted.”
- Why: The model's own figures are 10 percent of \$23,200 plus 15 percent of the other \$24,311, which is \$5,966.65. That is \$65 less than its answer.

**Note on GPT-5.4 mini's answer**

- Published: “which means it applied too small a deduction or too high a rate.”
- Should read: “and it doesn't show the deduction or the rates it used.”
- Why: The model states no deduction amount and no rates. Even with no deduction at all, the 10 and 12 percent rates give \$10,175.36, so too small a deduction can't explain \$10,458 on its own.

**Note on GPT-5.4 nano's answer**

- Published: “It claimed nonrefundable credits and the standard deduction fully offset the tax.”
- Should read: “It claimed that nonrefundable credits, the standard deduction or both fully offset the tax.”
- Why: The model wrote "nonrefundable credits (and/or standard deduction)", so it didn't say that it used both.

**Note on Muse Spark 1.3's answer**

- Published: “It then rounded loosely to \$6,295 instead”
- Should read: “It then estimated about \$6,295 of tax instead”
- Why: The model gives about \$6,295 and no limit for its 10 percent bracket. With the 2026 limit, its \$56,546 of taxable income owes \$6,289.52, so \$6,295 isn't that amount rounded.

### `head_medicaid_eligible`

**Note on the question**

- Published: “The household's MAGI is approximately \$183,584, or 4.11 times FPL,”
- Should read: “The household's MAGI is approximately \$88,928, or 4.11 times FPL,”
- Why: PolicyEngine's calculation has MAGI of \$88,927.65, the spouse's wages. The \$183,584 also counts the couple's veterans benefits, which MAGI leaves out.

**Note on Qwen3.8-Max's answer**

- Published: “The model treated the head's lack of earned income as though Medicaid were tested on the head's income alone, omitting the spouse's wages and other amounts included in household tax-unit MAGI. The resulting MAGI is”
- Should read: “The model said the household's MAGI is below the West Virginia adult Medicaid limit, the opposite of what it said for the spouse. The household's MAGI is”
- Why: The model wrote that household MAGI is below the adult limit, so it did not rely on the head's income alone. For the spouse, it wrote that household MAGI exceeds the limit.

### `payroll_tax`

**Note on the question**

- Published: “they invented an extra tax, added the employer share, used a larger wage base, made an arithmetic slip,”
- Should read: “they invented an extra tax, made an arithmetic slip,”
- Why: None of the explanations behind the wrong answers says that it added the employer share or taxed more than \$88,928 of wages.

**Note on GLM-5.3's answer**

- Published: “cut off at the comma. That broke the rule against commas in the value field.”
- Should read: “cut off at the comma.”
- Why: The recorded answer is \$6.00 and the explanation ends with 6802.99. Neither shows that the model put a comma in the value field.

**Note on GPT-5.4 mini's answer**

- Published: “That means it counted the employer match,”
- Should read: “It may have counted the employer match,”
- Why: The model's explanation names only the employee rates, and its \$13,591.63 isn't exactly the combined \$13,605.98. That it counted the employer match is only a guess.

**Note on GPT-5.4 nano's answer**

- Published: “Its wording "spouses' wages" shows it treated more than one person as an earner, or counted non-wage income (veterans benefits) as FICA wages.”
- Should read: “Its explanation speaks of "the spouses' wages" but gives no amount.”
- Why: The model states no wage amount and doesn't mention veterans benefits here. Taxing either spouse's veterans benefits, or both, on top of the \$88,928 of wages doesn't give \$12,450.

**Note on MiniMax M3's answer**

- Published: “which doesn't match its own calculation, so the value was copied wrong rather than based on a wrong rule.”
- Should read: “which doesn't match its own calculation, and it gives no reason for the difference.”
- Why: The model works out about \$6,803 and submits \$6,581. Nothing in its explanation shows that this was a copying mistake.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “cut their own totals for no stated reason,”
- Should read: “cut their own totals for unsupported credits or rate cuts,”
- Why: The models that cut their own totals did state a reason. They named credits or further rate cuts, without support for them.

**Note on Claude Opus 4.8's answer**

- Published: “then applied an unexplained further cut to reach \$2,849.”
- Should read: “then cut that to \$2,849 for a further "statutory rate cut" that it doesn't work out.”
- Why: The model does give a reason for the cut, a "further small statutory rate cut adjustment". It shows no calculation for it.

**Note on Claude Sonnet 4.6's answer**

- Published: “It then offered \$1,919 for credits it said do not apply.”
- Should read: “It then cut that to \$1,919 for credits it said do not apply.”
- Why: The \$1,919 is the tax the model submitted, not the amount of the credits. The cut from its \$3,360 is \$1,441.

**Note on Gemini 3 Flash Preview's answer**

- Published: “but it used the 2024 rates (about 2.36% to 5.12%).”
- Should read: “but it used rates from 2.365% to 5.12%, close to those of 2024.”
- Why: The model's rates start at 2.365 percent and its tax is \$2,708.55. The 2024 rates start at 2.36 percent and give \$2,706.30.

**Note on Gemini 3.5 Flash's answer**

- Published: “but it applied the 2024 rates (2.36% to 5.12%) instead of the 2026 schedule (2.11/2.81/3.16/4.22/4.58%). That gave about \$2,708 instead of \$2,418.16.”
- Should read: “but its \$2,708 is close to the \$2,706.30 that the 2024 rates (2.36% to 5.12%) give. The 2026 schedule (2.11/2.81/3.16/4.22/4.58%) gives \$2,418.16.”
- Why: The model names no rates. The 2024 rates give \$2,706.30 on its \$70,211, which is near its \$2,708 but not the same.

**Note on Qwen3.8-Max's answer**

- Published: “West Virginia allows neither, so”
- Should read: “West Virginia doesn't allow that deduction, and no nonrefundable credit applies here, so”
- Why: The old sentence could be read to say that West Virginia has no nonrefundable credits at all. What holds is that none applies to this household.

## Household 015

### `federal_income_tax_before_refundable_credits`

**Note on Ergo 1.0's answer**

- Published: “Every input was right (AGI \$42,909, \$16,100 deduction, \$26,809 taxable, 10% up to \$12,400), but the bracket sum was misadded.”
- Should read: “The AGI (\$42,909), the \$16,100 deduction and the \$26,809 of taxable income were right, but the tax was \$5 too high, and the model didn't show its bracket math.”
- Why: The model never said where its 10% bracket ended. An end at \$12,150 would give exactly \$2,974.08, so an adding mistake isn't shown.

**Note on GPT-6.2 Sol's answer**

- Published: “but the bracket arithmetic was off by \$6.”
- Should read: “but the tax was \$6 too low, and the model didn't show its bracket math.”
- Why: The model gave no bracket calculation, so an arithmetic mistake isn't shown. A 10% bracket ending at \$12,700 would give exactly \$2,963.08.

### `head_chip_eligible`

**Note on the question**

- Published: “The \~\$43,450 household income”
- Should read: “The \$42,909 household income”
- Why: PolicyEngine's calculation counts \$42,909.38 of household income, 2.69 times the poverty guideline.

### `head_medicaid_eligible`

**Note on the question**

- Published: “Roughly \$45,000 of earnings and about \$585,000 in bank and stock assets fail both tests, so medicaid\_category is NONE.”
- Should read: “With roughly \$45,000 of earnings the head doesn't count as disabled for SSI, and about \$585,000 in bank and stock assets fails the resource test, so medicaid\_category is NONE.”
- Why: In PolicyEngine's calculation the head passes this pathway's income test. What fails is the \$584,850 of assets, and \$45,000 of earnings is more than SSI allows for someone to count as disabled.

- Published: “Both models treated the disability flag by itself as qualifying, even though disability opens a pathway only when its income and asset tests are met, and PolicyEngine does not model a working-disabled buy-in with relaxed limits.”
- Should read: “One wrong answer relied on the head's disability and Indiana's Medicaid expansion, and mentioned no income or asset test. The other said the head met the disability limits or qualified through Indiana's buy-in for workers with disabilities. Disability opens a pathway only when its income and asset tests are met, and PolicyEngine's check of a buy-in for workers with disabilities comes out no for this head.”
- Why: The two wrong answers gave different reasons. One discussed income, assets and Indiana's buy-in for workers with disabilities, so it didn't treat the disability by itself as enough. PolicyEngine does check a Medicaid buy-in for workers with disabilities. Its calculation gives a no for this head.

**Note on Claude Sonnet 5's answer**

- Published: “Those earnings, plus \$584,850 in bank and stock assets, are far above the aged/blind/disabled income limit and its roughly \$2,000 resource cap.”
- Should read: “With those earnings the head doesn't count as disabled for SSI, and \$584,850 in bank and stock assets is far above the pathway's roughly \$2,000 resource cap.”
- Why: In PolicyEngine's calculation the head passes this pathway's income test. What fails is the \$584,850 of assets, and \$45,000 of earnings is more than SSI allows for someone to count as disabled.

- Published: “but PolicyEngine does not model that pathway.”
- Should read: “but PolicyEngine's check of a buy-in for workers with disabilities comes out no for this head.”
- Why: PolicyEngine does check a Medicaid buy-in for workers with disabilities. Its calculation gives a no for this head.

### `head_medicare_eligible`

**Note on GPT-5.6 Luna's answer**

- Published: “the actual under-65 pathway: 24 months of Social Security disability benefit entitlement, or ALS or ESRD.”
- Should read: “the actual under-65 pathways: 24 months of Social Security disability benefit entitlement, ALS with those benefits, or qualifying ESRD.”
- Why: In the reference explanation, ALS opens Medicare to a person under 65 only together with Social Security disability benefits.

**Note on GPT-6.1 Sol's answer**

- Published: “people under 65 qualify only after 24 months of Social Security disability benefit entitlement or with ALS or ESRD.”
- Should read: “people under 65 qualify only after 24 months of Social Security disability benefit entitlement, with ALS and those benefits, or with qualifying ESRD.”
- Why: In the reference explanation, ALS opens Medicare to a person under 65 only together with Social Security disability benefits.

### `state_income_tax_before_refundable_credits`

**Note on Claude Fable 5's answer**

- Published: “The model subtracted the 401(k) and IRA amounts here, which is inconsistent with its other answers.”
- Should read: “The model subtracted the 401(k) and IRA amounts here and in its federal tax explanation, although the \$3,103 it submitted for federal tax fits the reading without them.”
- Why: The model took the same \$1,042 and \$49 off in its federal income tax explanation. The \$3,103 it submitted there is an amount the benchmark accepts when no contributions were made.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “It also used 3.05% instead of 2.95% and didn't apply the \$1,000 exemption to the \$42,909 AGI.”
- Should read: “It also used 3.05% instead of 2.95%, gave no figure for its AGI and didn't mention the \$1,000 exemption.”
- Why: The model said it taxed adjusted gross income but gave no amount for it, so nothing shows that it used \$42,909.

## Household 016

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “\$47,000 of deductible medical outlays — \$26,000 of health insurance premiums excluding Medicare Part B, \$20,000 of other medical expenses, and \$1,000 of over-the-counter health expenses — against”
- Should read: “\$46,000 of deductible medical outlays — \$26,000 of health insurance premiums excluding Medicare Part B and \$20,000 of other medical expenses — against”
- Why: PolicyEngine counts \$46,000 of medical expenses: \$26,000 of premiums and \$20,000 of other medical expenses. It leaves out the \$1,000 of over-the-counter costs.

- Published: “the itemized medical deduction of roughly \$44,590 exceeds”
- Should read: “the itemized medical deduction of roughly \$43,590 exceeds”
- Why: PolicyEngine counts \$46,000 of medical expenses, without the \$1,000 of over-the-counter costs. Less the floor of \$2,410, the deduction is \$43,590.

- Published: “Seven of the eight models ran only the standard-deduction path and clustered in the \$1,271–\$1,873 band; the eighth recognized the medical deduction but reported the unused excess as a large negative liability instead of flooring the tax at zero.”
- Should read: “Six models took the standard deduction and answered between \$1,271 and \$1,873; one of them had also worked out that itemizing brings the tax to zero. Another recognized the medical costs but answered with a negative tax of \$156,300, and one gave no answer.”
- Why: Six models gave a positive amount, one gave a negative amount and one gave no answer. One of the six also calculated a tax of zero with itemized deductions.

**Note on Claude Fable 5's answer**

- Published: “then discarded that result on an invented benchmark convention that a wage earner's self-paid premiums are pre-tax and therefore not itemizable.”
- Should read: “then dropped that result, saying that an hourly worker's premiums "may be treated as pre-tax reducing wages."”
- Why: The model called the premiums itemizable. It then said that they may be treated as pre-tax, and never that they can't be itemized.

**Note on Claude Haiku 4.5's answer**

- Published: “the roughly \$44,590 net medical expense deduction (\$47,000 of premiums, other medical, and OTC expenses less”
- Should read: “the roughly \$43,590 net medical expense deduction (\$46,000 of premiums and other medical expenses less”
- Why: PolicyEngine counts \$46,000 of medical expenses, without the \$1,000 of over-the-counter costs. Less the floor of \$2,410, the deduction is \$43,590.

**Note on Claude Sonnet 5's answer**

- Published: “which at \$47,000 gross less”
- Should read: “which at \$46,000 gross less”
- Why: PolicyEngine counts \$46,000 of medical expenses: \$26,000 of premiums and \$20,000 of other medical expenses. It leaves out the \$1,000 of over-the-counter costs.

**Note on GLM-5.2's answer**

- Published: “the roughly \$44,590 net medical expense deduction”
- Should read: “the roughly \$43,590 net medical expense deduction”
- Why: PolicyEngine counts \$46,000 of medical expenses, without the \$1,000 of over-the-counter costs. Less the floor of \$2,410, the deduction is \$43,590.

**Note on GLM-5.3's answer**

- Published: “itemizes \$47,000 of medical expenses”
- Should read: “itemizes \$46,000 of medical expenses”
- Why: PolicyEngine counts \$46,000 of medical expenses: \$26,000 of premiums and \$20,000 of other medical expenses. It leaves out the \$1,000 of over-the-counter costs.

**Note on GPT-5.6 Luna's answer**

- Published: “\$26,000 in premiums plus \$20,000 in other medical expenses plus \$1,000 in OTC expenses, less”
- Should read: “\$26,000 in premiums plus \$20,000 in other medical expenses, less”
- Why: PolicyEngine counts \$46,000 of medical expenses: \$26,000 of premiums and \$20,000 of other medical expenses. It leaves out the \$1,000 of over-the-counter costs.

**Note on Kimi K2.6's answer**

- Published: “then reported the excess deduction as a negative liability of -\$156,300.”
- Should read: “then applied nonrefundable credits it didn't name and reported an "excess credit position" as a negative tax of \$156,300.”
- Why: The model put the negative amount down to nonrefundable credits, not to unused deductions.

- Published: “so its answer converts unused deductions into a refund figure that has no place in this computation.”
- Should read: “so the tax can't be negative here.”
- Why: The model didn't say that the amount comes from unused deductions. The deductions it listed exceed the wages by only \$40,462, not \$156,300.

**Note on Qwen3.7-Max's answer**

- Published: “the \$47,000 of medical expenses less”
- Should read: “the \$46,000 of medical expenses less”
- Why: PolicyEngine counts \$46,000 of medical expenses: \$26,000 of premiums and \$20,000 of other medical expenses. It leaves out the \$1,000 of over-the-counter costs.

### `federal_refundable_credits`

**Note on the question**

- Published: “is roughly \$19,100 of earned income/AGI in 2026”
- Should read: “is roughly \$19,540 of earned income/AGI in 2026”
- Why: The 2026 credit for filers without children starts to phase out at \$10,860 and ends at about \$19,540. The note had the 2025 amounts.

- Published: “Both models that produced a number stopped at "the childless EITC exists" without applying the terminating phase-out threshold that zeroes the credit far below this income.”
- Should read: “Two models gave a wrong amount. One claimed a maximum credit of \$3,995. The other said that the credit phases down at this income but still put it at about \$360, although it is gone far below this income.”
- Why: 59 other models answered \$0, so these two weren't the only ones with a number. One of the two did say that the credit phases down at this income.

**Note on Claude Haiku 4.5's answer**

- Published: “phases out completely at roughly \$19,100 in 2026”
- Should read: “phases out completely at roughly \$19,540 in 2026”
- Why: The 2026 credit for filers without children starts to phase out at \$10,860 and ends at about \$19,540. The note had the 2025 amounts.

- Published: “caps near \$650 on an earned-income amount of about \$8,500”
- Should read: “caps at \$664 on an earned-income amount of about \$8,680”
- Why: The 2026 maximum for filers without children is \$664, reached at about \$8,680 of earnings. The note had the 2025 amounts.

**Note on Qwen3.8-Max's answer**

- Published: “treated the phase-out as an asymptotic taper leaving a residual credit at \$34,638,”
- Should read: “said that it phases down at this income and still comes to about \$360,”
- Why: The model only said that the credit phases down at this income and is about \$360. It described no formula.

- Published: “from a phase-out start near \$10,600 and hits exactly \$0 at roughly \$19,100 for a single filer in 2026”
- Should read: “from a phase-out start of \$10,860 and hits exactly \$0 at roughly \$19,540 for a single filer in 2026”
- Why: The 2026 credit for filers without children starts to phase out at \$10,860 and ends at about \$19,540. The note had the 2025 amounts.

### `head_medicaid_eligible`

**Note on Qwen3.8-Max's answer**

- Published: “It also contradicted its own arithmetic: the \$32,138 MAGI it computed is 2.01x the one-person FPL, which is above the 138% FPL expansion limit it claimed to be applying, not below it.”
- Should read: “The model also put the income on the wrong side of the limit: the \$32,138 MAGI it computed is 2.01x the one-person FPL, above the 138% FPL expansion limit, not below it.”
- Why: The model gave neither a ratio to the poverty level nor the 138 percent limit, so it didn't contradict a calculation of its own. It wrongly called \$32,138 lower than the expansion threshold.

### `payroll_tax`

**Note on the question**

- Published: “of wages. Social Security at 6.2% is \$2,147.56, well below the \$184,500 wage base, and Medicare”
- Should read: “of wages, well below the \$184,500 wage base. Social Security at 6.2% is \$2,147.56 and Medicare”
- Why: The \$184,500 limit applies to wages, not to the tax. The note compared it with the \$2,147.56 of tax instead of the \$34,638 of wages.

**Note on GPT-5.4 nano's answer**

- Published: “on \$34,638, about \$2,648. It then”
- Should read: “on \$34,638, but got a total of \$2,648.40 instead of \$2,649.81. It then”
- Why: The model wrote \$2,146.00 and \$502.40 for the two taxes. Its rates give \$2,147.56 and \$502.25, or \$2,649.81 together.

- Published: “That arithmetic break caused the shortfall from \$2,649.81.”
- Should read: “That arithmetic break caused nearly all of the shortfall from \$2,649.81.”
- Why: The answer is \$492.11 too low. Dropping the \$2,648.40 total for \$2,157.70 explains \$490.70 of that, and the slightly low total explains the other \$1.41.

## Household 018

### `federal_income_tax_before_refundable_credits`

**Note on Claude Haiku 4.5's answer**

- Published: “It also taxed everything at 12%, plus 22% above \$46,225, ignoring”
- Should read: “It also taxed the first \$46,225 at 12% and the rest at 22%, ignoring”
- Why: The model applied 12% to \$46,225 and 22% to the remaining \$767, which gives its \$5,716. It didn't charge both rates on the same income.

**Note on Claude Sonnet 4.6's answer**

- Published: “It then took a \$200 Saver's Credit using non-single AGI limits.”
- Should read: “It then took a \$200 Saver's Credit by putting the AGI limit for a single filer at about \$64,000.”
- Why: The model said its limits were the ones for single filers. It put the top one at \$63,750 and then at \$64,000.

**Note on Claude Sonnet 5's answer**

- Published: “even though it had said the Saver's Credit is phased out at AGI of \$61,592.”
- Should read: “even though it had said the Saver's Credit was likely phased out at this income.”
- Why: The model called the credit 'likely phased out due to income level'. It didn't say that for certain.

**Note on Ergo 1.0's answer**

- Published: “Counted the one \$9,000 premium twice (both premium fields describe the same amount) and put medical expenses at \$21,000, for \$17,517.90 of itemized deductions.”
- Should read: “Put medical expenses at \$21,000 without showing how, for \$17,517.90 of itemized deductions. Even counting the one \$9,000 premium twice (both premium fields describe the same amount) would give only \$20,000.”
- Why: The model never says how it got \$21,000. With the premium counted twice, the listed medical costs come to \$20,000.

**Note on Grok 4.3's answer**

- Published: “Gave a rounded guess of \$5,200 and treated the roughly \$61k AGI as taxable income instead of calculating the brackets.”
- Should read: “Gave a rounded \$5,200 without showing the calculation, and called the roughly \$61k AGI 'taxable income'.”
- Why: The model says its figure comes after the standard deduction and brackets. Tax on a full \$61,000 of taxable income would be \$8,132, far above its \$5,200.

**Note on Qwen3.7-Max's answer**

- Published: “It also used a \$15,750 standard deduction and \$12,550 as the 10% bracket top instead of 2026's \$16,100 and \$12,400, which produced \$46,131 of taxable income instead of \$45,492.”
- Should read: “It also used a \$15,750 standard deduction instead of 2026's \$16,100, so its taxable income was \$46,131 instead of \$45,492. It put the 10% bracket top at \$12,550 instead of \$12,400.”
- Why: The model's taxable income is \$61,881 minus \$15,750, or \$46,131. The bracket top changes the tax, not the taxable income.

### `payroll_tax`

**Note on the question**

- Published: “or took the correct FICA sum and then changed it with made-up adjustments.”
- Should read: “or worked out both FICA taxes correctly and then submitted a wrong total because of made-up adjustments.”
- Why: One of these models worked out \$4,216 for Social Security and \$986 for Medicare but never gave the correct sum of the two.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “(\$13,790 to \$15,750)”
- Should read: “(\$7,700 to \$15,750)”
- Why: One model had the right income for its scored reading and the right 2.5% rate, but used a \$7,700 standard deduction.

**Note on Claude Haiku 4.5's answer**

- Published: “It then raised the answer to \$2,175 with an unexplained health-premium adjustment.”
- Should read: “It then brought up a health-premium adjustment and submitted \$2,175, without explaining how that follows from its own \$1,304.40.”
- Why: The model ties its \$2,175 to the brackets and standard deduction, and never says the health-premium adjustment raised it. Its own working had given \$1,304.40.

**Note on Claude Opus 4.8's answer**

- Published: “to \$1,471 with no stated reason, which is the opposite direction of what a higher, indexed standard deduction would do.”
- Should read: “to \$1,471, citing a 'slightly higher standard deduction and indexing', but a higher deduction would lower the tax.”
- Why: The model did state a reason. It wrote that \$1,471 comes after accounting for a slightly higher standard deduction and indexing.

**Note on DeepSeek V4.1 Flash's answer**

- Published: “for a single filer under 65 (it was replaced by the dependent credit), so”
- Should read: “for a single filer under 65, so”
- Why: Arizona's dependent credit is for dependents, and this household has none. It doesn't stand in for the filer's own exemption.

**Note on Gemini 3.8 Flash's answer**

- Published: “(the pre-HB 4168 2025 federal figure)”
- Should read: “(the pre-OBBBA 2025 federal figure)”
- Why: HB 4168 is an Arizona law. The federal figure of \$15,000 for 2025 was replaced by the federal law called OBBBA.

**Note on GLM-5.2's answer**

- Published: “instead of Arizona's 2026 \$16,100, getting \$1,154.80.”
- Should read: “instead of Arizona's 2026 \$16,100, which left \$46,192 of taxable income.”
- Why: The model never wrote \$1,154.80. It wrote \$46,192 of taxable income and then '\$1,1548.0' of tax.

- Published: “submitted \$11,548, ten times its own figure.”
- Should read: “submitted \$11,548, ten times the \$1,154.80 that 2.5% of \$46,192 gives.”
- Why: The model's own figure was '\$1,1548.0', which it submitted as \$11,548. The correct product of \$46,192 and 2.5% is \$1,154.80.

**Note on GPT-5.4 mini's answer**

- Published: “So it must have applied a rate above Arizona's 2.5% flat rate, not 2.5% × (\$61,592 − \$16,100) = \$1,137.30.”
- Should read: “So Arizona's 2.5% flat rate can't produce that figure on this income, and the model showed no calculation. In the scored reading the tax is 2.5% × (\$61,592 − \$16,100) = \$1,137.30.”
- Why: The model names no rate and no taxable income. A wrong income or an arithmetic error could also lead to \$1,941.

## Household 020

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “deducting the \$138,375 of employee business expenses”
- Should read: “deducting employee business expenses”
- Why: The old rules count such expenses only above 2 percent of income. Where a model in this group shows its deduction, it is about \$132,000, not \$138,375.

**Note on Claude Opus 4.8's answer**

- Published: “used pre-OBBBA brackets”
- Should read: “used bracket thresholds below the 2026 ones”
- Why: The model used the current rates of 10 to 35 percent. Its thresholds, such as \$12,150 and \$49,400, are lower than the 2026 ones of \$12,400 and \$50,400.

**Note on GPT-5.4 mini's answer**

- Published: “itemized deductions (\$14,030)”
- Should read: “itemized deductions (at most \$14,030)”
- Why: The \$14,030 counts the \$196 gift in full. From 2026, an itemized gift counts only above 0.5 percent of income, about \$1,500 here.

**Note on Qwen3.7-Max's answer**

- Published: “pre-OBBBA brackets”
- Should read: “bracket thresholds below the 2026 ones”
- Why: The model used the current rates of 10 to 35 percent. Its thresholds, such as \$12,150 and \$49,275, are lower than the 2026 ones of \$12,400 and \$50,400.

**Note on Qwen3.8-Max's answer**

- Published: “It applied married-filing-jointly brackets”
- Should read: “It said it applied married-filing-jointly-style brackets”
- Why: The model names joint-style brackets, but its number doesn't come from them. The 2026 joint brackets give \$49,019 at most on its \$265,931 of taxable income, not \$57,352.

### `payroll_tax`

**Note on Qwen3.8-Max's answer**

- Published: “Its explanation counts overtime premiums as wages on top of the \$300,000, which already includes overtime.”
- Should read: “Its explanation includes overtime premiums in Medicare wages without saying whether it added them to the \$300,000, which already includes overtime.”
- Why: The model only says that Medicare tax applies to all wages, including overtime premiums. It doesn't say that it added them to the \$300,000.

- Published: “That inflated the Medicare and Additional Medicare base and produced \$20,303 instead of \$11,439 + \$4,350 + \$900 = \$16,689.”
- Should read: “It gives no amounts for the parts, and its \$20,303 is \$3,614 above \$11,439 + \$4,350 + \$900 = \$16,689.”
- Why: Counting the overtime premium twice would give about \$17,696. That doesn't explain \$20,303.

## Household 021

### `head_medicaid_eligible`

**Note on the question**

- Published: “At 85 and on Medicare, the head”
- Should read: “At 85, the head”
- Why: The prompt gives the head's age but lists no Medicare coverage, and it says not to infer health coverage.

- Published: “After the \$20 general disregard, countable income is still about 172% of FPL”
- Should read: “After the general disregard of \$20 a month, countable income is still about 171% of FPL”
- Why: The disregard is \$20 a month, or \$240 a year. PolicyEngine counts \$27,288 a year, which is 171 percent of the 2026 poverty guideline of \$15,960.

- Published: “Every model treated age and disability, plus assets below the limit, as enough to qualify.”
- Should read: “Six models answered that the head qualifies. One never mentioned income, and the other five called it low or modest or pointed to disregards and exclusions.”
- Why: 56 of the 62 models answered that the head isn't eligible. Of the six that said yes, one never mentioned assets and two never mentioned disability.

- Published: “None compared the head's actual income with the ABD income limit,”
- Should read: “None of the six recognized that the head's income is over the ABD income limit,”
- Why: One of the six did set the income against the limit. It wrongly said that \$27,530 is below it.

**Note on Claude Haiku 5.5's answer**

- Published: “The model assumed that being 85, disabled and on Medicare opens a Medicaid pathway automatically, and it never ran an income test.”
- Should read: “The model took age 85 and disability as enough for "Medicare-linked and aged/disabled Medicaid pathways," and it never ran an income test.”
- Why: The model didn't say that the head is on Medicare. It named age and disability as its grounds.

- Published: “(about \$27,510 after the \$20 disregard, or 172% of FPL)”
- Should read: “(about \$27,530, or 172% of FPL)”
- Why: The disregard is \$20 a month, so \$27,510 isn't the income after it. The Social Security and pensions add up to \$27,530.

**Note on Claude Opus 4.7's answer**

- Published: “and correctly put countable income at about \$27,508.”
- Should read: “and put countable income at about \$27,508, close to PolicyEngine's \$27,288.”
- Why: PolicyEngine counts \$27,288 for this test: Social Security and pensions, less a disregard of \$20 a month. The model's \$27,508 leaves out the disregard and the \$22 tax-exempt pension.

**Note on Claude Opus 4.8's answer**

- Published: “The only disregard is the \$20 general unearned-income disregard, and PolicyEngine applies no medical-expense spend-down. Countable income stays near 172% of FPL”
- Should read: “The only disregard is the general \$20 a month for unearned income, and PolicyEngine applies no medical-expense spend-down. Countable income stays near 171% of FPL”
- Why: The disregard is \$20 a month, or \$240 a year. PolicyEngine counts \$27,288 a year, which is 171 percent of the 2026 poverty guideline of \$15,960.

**Note on Claude Sonnet 5's answer**

- Published: “The model also leaned on Medicare Savings Program pathways (QMB/SLMB/QI). These are not Medicaid eligibility categories, and their limits of 100–135% of FPL are below this income anyway.”
- Should read: “The model also leaned on Medicare Savings Program pathways, naming QMB and QDWI. These are not Medicaid eligibility categories.”
- Why: The model named QMB and QDWI and never mentioned SLMB or QI. The range of income limits belonged to the programs in the old list.

**Note on Qwen3.8-Max's answer**

- Published: “The model looked only at the low taxable income and the modest resources.”
- Should read: “The model relied on age and on what it called low countable income and resources, including limited taxable income.”
- Why: The model also named the head's age and countable income as grounds, not only taxable income and resources.

- Published: “about \$27,510 after the \$20 disregard, which is about 172% of FPL”
- Should read: “about \$27,530, which is about 172% of FPL”
- Why: The disregard is \$20 a month, so \$27,510 isn't the income after it. The Social Security and pensions add up to \$27,530.

### `payroll_tax`

**Note on the question**

- Published: “Payroll tax applies to covered wages and self-employment earnings, not Social Security retirement benefits or pension income.”
- Should read: “The payroll tax asked for here is the employee's tax on covered wages. It leaves out self-employment tax, and it doesn't apply to Social Security retirement benefits or pension income.”
- Why: The question excludes self-employment tax from this amount.

## Household 022

### `payroll_tax`

**Note on the question**

- Published: “Every model that answered got the federal part right:”
- Should read: “Most models got the federal part right:”
- Why: Not every model did. One put Medicare at \$762.71, another put it at \$763.24, and a third gave \$3,308 for Social Security and Medicare together.

- Published: “The models went wrong on California's mandatory employee SDI.”
- Should read: “The 44 wrong answers all got California's mandatory employee SDI wrong.”
- Why: Seventeen models included the 1.3 percent SDI and were scored right. Of the 44 wrong answers, 26 used an older rate and 18 left SDI out.

- Published: “About 18 left SDI out entirely, wrongly treating California as having no mandatory employee payroll tax.”
- Should read: “Another 18 left SDI out entirely, and some of them said California has no mandatory employee payroll tax.”
- Why: Only some of these answers say that California has no such tax. Others just add up Social Security and Medicare and don't mention California.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “The model said no state payroll tax applies and left out”
- Should read: “The model included no state payroll tax and so left out”
- Why: The model wrote that no state payroll tax was included. It didn't say that none applies.

## Household 023

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “assumed the TCJA would expire (\$8,300–\$8,500 plus a personal exemption), although OBBBA made the \$16,100 deduction permanent.”
- Should read: “assumed the TCJA would expire (\$8,300 to \$8,500, in some cases plus a personal exemption), although OBBBA made the higher deduction permanent (\$16,100 for 2026).”
- Why: Not every model that used a deduction of \$8,300 to \$8,500 added a personal exemption. The \$16,100 is the 2026 amount of the higher deduction.

**Note on Grok Build 0.1's answer**

- Published: “OBBBA kept the \$16,100 deduction and the 10%/12% brackets permanently”
- Should read: “OBBBA made the higher deduction (\$16,100 for 2026) and the 10%/12% brackets permanent”
- Why: The higher standard deduction is permanent. The \$16,100 is its amount for 2026.

### `federal_refundable_credits`

**Note on the question**

- Published: “or they chose an AGI reading that their other answers did not use.”
- Should read: “or they used an AGI other than the one in their scored reading.”
- Why: Some of these models used the same \$22,535 in their federal income tax answers.

**Note on Claude Opus 4.7's answer**

- Published: “Its other answers use the reading where the premium and the \$2,778 traditional 401(k) come out of pay before tax.”
- Should read: “In its scored reading the premium and the \$2,778 traditional 401(k) come out of pay before tax.”
- Why: The model's federal and state income tax answers leave the \$8,089 premium in wages. Its payroll tax answer taxes the full \$17,443.

**Note on Claude Opus 4.8's answer**

- Published: “It also set the EITC to \$0 using AGI of \$22,535.”
- Should read: “It also put the EITC at roughly \$0, using AGI of \$22,535.”
- Why: The model wrote that the EITC phases down to roughly \$0 and then added a minimal EITC to its total. It didn't set it to exactly \$0.

**Note on DeepSeek V4.1 Flash's answer**

- Published: “which treats the \$8,089 premium as employer-paid.”
- Should read: “which subtracts neither health premium.”
- Why: The same \$22,535 results when the head paid the \$8,089 premium with money already taxed. The model didn't say who paid it.

- Published: “Its other answers take both the \$8,089 and \$300 premiums out of pay before tax.”
- Should read: “Its scored reading takes both the \$8,089 and \$300 premiums out of pay before tax.”
- Why: The model's federal and state income tax answers subtract neither premium. Its payroll tax answer taxes the full \$17,443 of wages.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “which treats the premium as employer-paid.”
- Should read: “which doesn't subtract the \$8,089 premium.”
- Why: The same \$22,535 results when the head paid the premium with money already taxed. The model didn't say who paid it.

- Published: “Its other answers take the \$8,089 premium out of pay before tax;”
- Should read: “Its scored reading takes that premium out of pay before tax;”
- Why: The model's payroll tax answer taxes gross wages of \$17,443, with no premium taken out.

**Note on Gemini 3.7 Flash's answer**

- Published: “The model reported \$1,000, the maximum refundable AOTC, though”
- Should read: “The model reported \$1,000 as the total of a refundable AOTC and the EITC, though”
- Why: The model described its \$1,000 as the total of the two credits. It didn't say how much came from each.

**Note on Grok 4.6's answer**

- Published: “which treats the \$8,089 premium as employer-paid.”
- Should read: “which doesn't subtract the \$8,089 premium.”
- Why: The same \$22,535 results when the head paid the premium with money already taxed. The model's state tax answer takes a medical deduction of about \$7,499, the amount that results if the head paid the \$8,089.

- Published: “Its other answers take that premium out of pay before tax.”
- Should read: “Its scored reading takes that premium out of pay before tax.”
- Why: The model's federal income tax and Medi-Cal answers use \$22,535. Its payroll tax answer taxes the full \$17,443 of wages.

### `free_school_meals_eligible`

**Note on Claude Haiku 4.5's answer**

- Published: “It answered 1 on an income test alone and never checked whether the household has a school-age child.”
- Should read: “It answered 1 on an income test alone. In its answer on reduced-price meals it said that the household has no school-age children, but it didn't apply that here.”
- Why: In its answer on reduced-price meals, the model did note that the household has no school-age children.

### `head_chip_eligible`

**Note on the question**

- Published: “which puts them in chip\_category 3: already Medicaid-eligible, so excluded from CHIP.”
- Should read: “which excludes them from CHIP.”
- Why: PolicyEngine's calculation gives the head no CHIP category at all. It finds the head eligible for Medicaid, and that rules out CHIP.

- Published: “The one model that gave a substantive answer skipped the Medicaid determination and applied an income-band test instead. The other two models returned no answer.”
- Should read: “The one model that answered yes found the head eligible for Medicaid in its Medicaid answer, but it didn't apply that exclusion here and used an income band instead. Two models returned no answer.”
- Why: 59 models correctly answered no. The one that answered yes did work out Medicaid eligibility in its separate Medicaid answer, and found the head eligible.

**Note on Claude Sonnet 4.6's answer**

- Published: “It never checked whether the head qualifies for Medicaid first. The head does qualify, through the Working Disabled Buy-In pathway, and that Medicaid eligibility categorically excludes them from CHIP whatever their income.”
- Should read: “In its Medicaid answer it found the head eligible through a disability pathway, but it didn't apply that here. PolicyEngine finds the head eligible for Medicaid too, through the Working Disabled Buy-In pathway, and that categorically excludes them from CHIP whatever their income.”
- Why: The model did work out Medicaid eligibility in its separate Medicaid answer, and found the head eligible.

### `head_medicare_eligible`

**Note on the question**

- Published: “a person is Medicare eligible only if they are at least 65, have end-stage renal disease, or have received Social Security disability benefits for the 24-month waiting period.”
- Should read: “a person is Medicare eligible from age 65, or earlier with end-stage renal disease or with Social Security disability benefits, after 24 months or right away with ALS.”
- Why: The list left out ALS. With it, Social Security disability benefits bring Medicare without the 24 months.

- Published: “Every model that answered treated the \`is\_disabled\` flag alone as enough for Medicare eligibility under age 65.”
- Should read: “The four models that answered yes treated the disability alone as enough for Medicare under age 65.”
- Why: 60 models answered this question, and 56 of them correctly said no. Only the four wrong ones relied on the disability alone.

**Note on Gemini 4 Argon's answer**

- Published: “Under-65 Medicare eligibility requires 24 months of SSDI receipt or ESRD. The head has neither, so the answer is 0.”
- Should read: “Medicare before 65 takes 24 months of Social Security disability benefits, those benefits with ALS, or ESRD. The head has none of these, so the answer is 0.”
- Why: The list left out ALS. With it, Social Security disability benefits bring Medicare without the 24 months.

### `payroll_tax`

**Note on Grok Build 0.1's answer**

- Published: “Elective 401(k) deferrals stay in FICA and SDI wages under IRC §3121(v)(1)(A).”
- Should read: “Elective 401(k) deferrals stay in FICA wages under IRC §3121(v)(1)(A), and they stay in SDI wages too.”
- Why: The cited federal section covers FICA wages, not California's SDI wages. The \$2,778 stays in both.

**Note on Qwen3.8-Max's answer**

- Published: “Its \$261.65 equals 1.5% of \$17,443, which means it applied about a Medicare-level rate alone. It left out the 6.2% Social Security tax (\$1,081.47) and the 1.3% CA SDI (\$226.76).”
- Should read: “It said that it counted Social Security and Medicare, but its \$261.65 is only 1.5% of \$17,443. Social Security alone is 6.2% (\$1,081.47). It also left out the 1.3% CA SDI (\$226.76).”
- Why: The model wrote that its amount was Social Security and Medicare on wages. The note said that it left Social Security out.

### `snap`

**Note on the question**

- Published: “requires receiving SSI, disability-based Social Security, or disability-based Medicaid.”
- Should read: “requires receiving a benefit such as SSI, California's SSI supplement on its own, disability-based Social Security, or disability-based Medicaid.”
- Why: The benchmark also accepts answers in which California's supplement alone makes the head a SNAP disabled member. The note's list left it out.

- Published: “which pushed benefits to \$186–\$328 a month.”
- Should read: “which pushed their benefits far above \$34 a month.”
- Why: The two highest answers, \$328 and \$314 a month, don't come from these deductions. Both models worked out less and then submitted a higher amount.

- Published: “which their selected reading excludes as a one-time cash-out.”
- Should read: “which the scored reading excludes as a one-time cash-out.”
- Why: The models didn't select that reading themselves. Some of them counted the \$8,000 in their SSI answers too.

**Note on Claude Opus 5.6's answer**

- Published: “but the reading its other answers select treats that money”
- Should read: “but the scored reading treats that money”
- Why: The model's SSI answer counts about \$647 a month of unearned income, which is the \$8,000 after SSI's \$20 monthly exclusion.

**Note on Claude Sonnet 5.6's answer**

- Published: “which the reading its other answers select excludes”
- Should read: “which the scored reading excludes”
- Why: The model's SSI answer counts about \$1,340 a month of earned and unearned income, which includes the \$8,000.

**Note on Ergo 1.0's answer**

- Published: “The reading its other answers select computes SNAP”
- Should read: “The scored reading computes SNAP”
- Why: The model's own SSI answer is \$6,676.42, and its Medi-Cal answer rests on that SSI.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “a maximum-allotment answer that requires zero net income, which only the uncapped disabled-member shelter deduction produces.”
- Should read: “close to the \$298 maximum. The model didn't say what deductions or net income it used.”
- Why: The model showed no deductions, net income or maximum. A benefit of \$291 also follows from the \$298 maximum with \$23 of net income, because 30 percent of \$23 rounds up to \$7.

**Note on GPT-6.2 Astra's answer**

- Published: “Wages-only income less the \$744 capped shelter deduction leaves \$210 net”
- Should read: “Wages-only income minus the 20%, \$209 standard and \$744 capped shelter deductions leaves \$210 net”
- Why: Wages of \$1,453.58 less \$744 leave \$709.58. The \$210 also needs the 20 percent earnings deduction of \$290.72 and the \$209 standard deduction.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Most of the wrong answers projected 2026”
- Should read: “Many of the wrong answers projected 2026”
- Why: Of the 24 wrong answers, 13 were between \$1 and \$9, and some of those models didn't say that they had projected anything.

**Note on Gemini 3.8 Flash's answer**

- Published: “The correct gross comes from the published \$5,706 deduction, \$11,079 bracket edge and \$153 credit, and it nets to \$12.79.”
- Should read: “The \$225.79 comes from the published \$5,706 deduction and \$11,079 bracket edge, and the \$153 and \$60 credits take it down to \$12.79.”
- Why: The \$153 credit isn't part of the gross tax. It comes off afterwards, together with the \$60 renter's credit.

**Note on GLM-5.3's answer**

- Published: “so it taxed \$25,443 instead of \$22,535.”
- Should read: “so it started from \$25,443 instead of \$22,535.”
- Why: The model took its \$5,540 standard deduction off the \$25,443 and taxed \$19,903.

**Note on Grok 4.5's answer**

- Published: “and inflated the 1% bracket edge above \$11,079.”
- Should read: “and put the gross tax at about \$227 instead of \$225.79.”
- Why: The model put the tax on \$16,845 at about \$227. A bracket edge above \$11,079 would give less than \$226.11.

**Note on Grok Build 0.1's answer**

- Published: “which every filer gets.”
- Should read: “which this filer gets.”
- Why: The reference explanation takes the credit off for this household. It doesn't say that every filer gets it.

### `state_refundable_credits`

**Note on the question**

- Published: “Most models either zeroed the credit, by tying it to the federal EITC, requiring children, or putting the income ceiling too low, or they estimated it from earned income only, from a guessed maximum, or without the 85% factor.”
- Should read: “Twenty models answered \$0. Some of them tied the credit to the federal EITC, required children, or put the income ceiling too low. Among the other wrong answers, some estimated the credit from earned income only, from a guessed maximum, or without the 85% factor.”
- Why: Not every model that answered \$0 gave one of these reasons. Some gave no reason at all, and one called the credit nonrefundable.

**Note on Claude Opus 4.8's answer**

- Published: “so it used a schedule for a filer with children or no schedule at all.”
- Should read: “so the childless schedule can't produce it.”
- Why: The model said that its \$1,208 was for a filer with no children. It didn't say what schedule it used.

**Note on GLM-5.3's answer**

- Published: “It concluded the filer fails the childless age test, but”
- Should read: “It gave \$0 after citing the childless age test, but”
- Why: The model named the age test and gave \$0. It didn't write in this answer that the filer fails the test.

## Household 026

### `child1_chip_eligible`

**Note on the question**

- Published: “Every model that answered treated the roughly 211%–216% FPL band as separate CHIP and assumed children's Medicaid stopped at a lower limit, so they all answered Yes.”
- Should read: “The five models that answered Yes took 211% or 216% FPL as the limit of a separate CHIP program and assumed children's Medicaid stopped at a lower limit.”
- Why: Only five models answered Yes. Fifty-six answered No, and one gave no answer.

**Note on Claude Fable 5.2's answer**

- Published: “The model checked the income limit but never applied the rule that Medicaid eligibility excludes a child from CHIP.”
- Should read: “The model ruled out Medicaid because it put the limit for children aged 6 to 18 at about 138% FPL.”
- Why: The model did name "not Medicaid eligible" as a condition for CHIP. In its Medicaid answer it compared income of about 213 percent of the poverty level with a limit of about 138 percent.

**Note on Gemini 3.5 Flash's answer**

- Published: “The model also understated household income at \$61,093.”
- Should read: “The model's household income of \$61,093 treats the \$21,208 premium as taken out of pay before tax, which the prompt leaves open.”
- Why: The model's \$61,093 is \$85,209 of wages less the \$21,208 premium and \$2,908 of retirement contributions. The prompt doesn't say whether the premium came out of pay before tax, so the note can't call the figure too low.

### `child2_chip_eligible`

**Note on the question**

- Published: “Each model that answered placed Child 2”
- Should read: “The five models that answered Yes placed Child 2”
- Why: Only five models answered Yes. Fifty-six answered No, and one gave no answer.

- Published: “None of them first checked whether the older-child Medicaid category already covered Child 2, which makes CHIP unavailable.”
- Should read: “In their Medicaid answers they called the household's income too high, but the older-child category covers Child 2, which makes CHIP unavailable.”
- Why: All five did check Medicaid for Child 2, in their answers to the separate Medicaid question. They rejected it because they took the income limit to be lower than it is.

**Note on Gemini 3.5 Flash's answer**

- Published: “The model also understated household income at \$61,093.”
- Should read: “The model's household income of \$61,093 treats the \$21,208 premium as taken out of pay before tax, which the prompt leaves open.”
- Why: The model's \$61,093 is \$85,209 of wages less the \$21,208 premium and \$2,908 of retirement contributions. The prompt doesn't say whether the premium came out of pay before tax, so the note can't call the figure too low.

### `child3_chip_eligible`

**Note on the question**

- Published: “Every model placed the child in a CHIP band above an assumed 133% FPL Medicaid ceiling and never recognized that the Medicaid determination comes first and blocks CHIP.”
- Should read: “The eight models that answered Yes all called the household's income too high for Medicaid and low enough for CHIP.”
- Why: Fifty-four of the 62 models answered No. The eight that answered Yes had rejected Medicaid for the child in their Medicaid answers, and not all of them used a 133 percent limit.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “The model tested MAGI of \$82,301 only against a 216% FPL CHIP limit and never checked whether the child first qualifies for Medicaid.”
- Should read: “The model put the older-child Medicaid limit at 133% FPL, so it called MAGI of \$82,301 too high for Medicaid and compared it with a separate 216% FPL CHIP limit.”
- Why: The model did check Medicaid. Its Medicaid answer for this child says that \$82,301 exceeds a limit of 133 percent of the poverty level and that the child qualifies for CHIP instead.

**Note on GPT-5.5's answer**

- Published: “The model checked only the age and the income range it attributed to NC CHIP, and it never ran the Medicaid-first exclusion.”
- Should read: “The model put the household's income within NC's CHIP range. In its separate Medicaid answer it called earnings of about \$85,209 well above the child Medicaid limit.”
- Why: The model did check Medicaid for this child, in its answer to the separate Medicaid question. Its CHIP answer also mentions Medicare, not only age and income.

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “with the \$1,700-per-child ACTC as the residual”
- Should read: “with the refundable ACTC of up to \$1,700 per child as the residual”
- Why: PolicyEngine's calculation uses \$4,586.51 of the \$6,600 credit against tax, which leaves \$2,013.49. The full \$1,700 for each of three children would be \$5,100.

- Published: “The wrong answers split into two clusters: models that applied the expired pre-TCJA regime (a reverted \~\$16,600 standard deduction, \~\$5,200 personal exemptions, a 15% bracket, a \$1,000-per-child credit), and models that got the deduction stack roughly right but capped the nonrefundable CTC at \$500–\$1,100 per child by treating the refundable ACTC as consumed first.”
- Should read: “Some wrong answers applied the expired pre-TCJA regime (such as a \~\$16,600 standard deduction, \~\$5,200 personal exemptions, a 15% bracket and a \$1,000-per-child credit), some counted only part of the credit, \$3,300 or less, as nonrefundable, and some gave no derivation or submitted a figure that their own work doesn't produce.”
- Why: The wrong answers don't fit two groups. One model applied a full \$6,000 credit but counted the overtime premium twice, another worked out a tax near \$0 and submitted \$4,107, and several show no calculation.

- Published: “Every wrong model ignored the qualified-overtime deduction, and three”
- Should read: “None of the wrong answers mentions the qualified-overtime deduction, and three”
- Why: Several wrong answers show no calculation, so nobody can tell which deductions they took. What can be shown is that none of them mentions this one.

**Note on Claude Opus 4.8's answer**

- Published: “It invented a \~\$605 ceiling on the nonrefundable CTC by treating the \$1,700-per-child refundable ACTC as consumed first;”
- Should read: “It applied only \~\$605 of nonrefundable CTC, which it described as what remains after the refundable portions;”
- Why: The model never mentions \$1,700 per child in this answer. Setting aside \$5,100 of the \$6,000 credit it names in its answer on refundable credits would leave \$900, not \$605.

- Published: “which lowers taxable income from its stated \$50,001 to \$42,354.26”
- Should read: “which lowers taxable income from \$50,100.52 to \$42,354.26”
- Why: PolicyEngine's calculation starts from \$50,100.52, which less \$7,746.26 gives \$42,354.26. The model's \$50,001 less the same amount would give \$42,254.74.

**Note on Claude Opus 5's answer**

- Published: “It asserted the nonrefundable CTC is only \$500 per child because \$1,700 per child is refundable;”
- Should read: “It put the nonrefundable CTC at \$500 per child, because \$1,700 per child is refundable, plus an unexplained \$1,650;”
- Why: The model took off \$1,500 and then another \$1,650, so it used \$3,150 of credit in all and not only \$500 per child.

- Published: “, and its own subtraction (\$5,450 minus \$1,500 minus \$1,650) does not produce the \$2,300 it submitted.”
- Should read: “. Its \$2,300 is \$5,450 of tax minus the \$1,500 and the \$1,650.”
- Why: The model's subtraction is right. \$5,450 minus \$1,500 minus \$1,650 is \$2,300, the amount it submitted.

**Note on DeepSeek V4 Pro's answer**

- Published: “It also itemized roughly \$25,800 of medical costs, but the \$21,208 of employer-sponsored insurance premiums are excluded from income pre-tax and are not deductible, and the \$32,200”
- Should read: “It also itemized \$17,567.90 of medical costs, counting the \$21,208 employer-sponsored premium as paid with taxed money. The prompt leaves that open, but the \$32,200”
- Why: The prompt doesn't say who paid the premium or whether it came out of pay before tax, so the note can't rule the deduction out. The model deducted \$17,567.90, the part of about \$25,800 of costs above 10 percent of its income.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “its \$5,352 matches tentative tax on AGI \$82,301 less a standard deduction with no child tax credit subtracted at all, even though”
- Should read: “its \$5,352 is close to the \$5,516.12 of tax on AGI \$82,301 less the \$32,200 standard deduction with no child tax credit, even though”
- Why: The two amounts don't match. The tax on \$82,301 less the \$32,200 standard deduction is \$5,516.12, which is \$164.12 more than the model's answer.

- Published: “that the \$6,600 nonrefundable CTC for three qualifying children reduces to \$0”
- Should read: “that the \$6,600 CTC for three qualifying children reduces to \$0”
- Why: The \$6,600 is the total credit. PolicyEngine's calculation counts \$4,586.51 of it as the nonrefundable part.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “its \$6,023 is consistent with tentative tax on wages less only a standard deduction,”
- Should read: “its \$6,023 is close to the \$5,865.08 of tax on wages less only the \$32,200 standard deduction,”
- Why: Wages of \$85,209 less the \$32,200 standard deduction give \$5,865.08 of tax, which is \$157.92 less than the model's answer.

**Note on Gemini 3.7 Flash's answer**

- Published: “Its \$1,795.15 is arithmetically a \$4,795.15 tentative tax reduced by a \$3,000 credit, i.e. the expired \$1,000-per-child CTC computed on a base built from reverted standard-deduction and personal-exemption parameters.”
- Should read: “Its \$1,795.15 would fit a \$4,795.15 tentative tax reduced by a \$3,000 credit, the expired \$1,000 per child, but the model names no deductions, exemptions or credit amount.”
- Why: The model says only that it subtracted the nonrefundable child tax credit. How it got its figure is a guess, and the note stated it as fact.

**Note on GLM-5.3's answer**

- Published: “limited the nonrefundable portion to \$3,300, reasoning that the \$1,700-per-child refundable amount is unavailable against tax;”
- Should read: “limited the nonrefundable portion to \$3,300 and also counted \$1,700 per child as refundable, \$8,400 in all;”
- Why: The model didn't give that reason, and it wouldn't lead to \$3,300. Setting aside \$1,700 per child from \$6,600 leaves \$1,500, and the model's two parts add up to more than the whole credit.

**Note on GPT-5.5's answer**

- Published: “so \$6,600 of nonrefundable credit is available against tax.”
- Should read: “so the credit comes to \$6,600, more than the \$4,586.51 of tax.”
- Why: The \$6,600 is the total credit. PolicyEngine's calculation counts \$4,586.51 of it as the nonrefundable part and \$2,013.49 as refundable.

**Note on Grok 4.3's answer**

- Published: “its \$4,520 sits about \$1,000 below tentative tax on wages less a standard deduction, consistent with applying roughly one child's worth of credit and skipping the \$7,746.26 qualified-overtime deduction.”
- Should read: “its \$4,520 sits about \$1,345 below tentative tax on wages less the \$32,200 standard deduction, which would fit only a small part of the child tax credit. It doesn't mention the \$7,746.26 qualified-overtime deduction.”
- Why: Wages of \$85,209 less the \$32,200 standard deduction give \$5,865.08 of tax, which is \$1,345.08 more than the model's \$4,520.

**Note on Grok 4.5's answer**

- Published: “The \$21,208 of employer-sponsored premiums are excluded from income pre-tax and are not itemizable, the \$32,200”
- Should read: “The prompt leaves open whether the household paid the \$21,208 of employer-sponsored premiums with taxed money, but the \$32,200”
- Why: The prompt doesn't say who paid the premium or whether it came out of pay before tax, so the note can't say that it was left out of income and can't be itemized.

**Note on Kimi K2.6's answer**

- Published: “\$0 after the \$6,600 nonrefundable child tax credit.”
- Should read: “\$0 after the \$6,600 child tax credit.”
- Why: The \$6,600 is the total credit. PolicyEngine's calculation counts \$4,586.51 of it as the nonrefundable part.

### `federal_refundable_credits`

**Note on Claude Fable 5's answer**

- Published: “It never subtracted the \$7,746 qualified overtime deduction,”
- Should read: “In this answer it left out the \$7,746 qualified overtime deduction,”
- Why: The model does subtract the \$7,746 in its federal income tax answer. It left the deduction out only in the working for this answer.

**Note on Claude Fable 5.1's answer**

- Published: “The reading that fits the model's full set of answers treats none of those contributions as made.”
- Should read: “The scored reading treats none of those contributions as made.”
- Why: The scored reading doesn't fit all of the model's answers. Its \$2,086.81 of state income tax fits only if the contributions were made.

- Published: “the refundable CTC is \$1,664.44, so the model applied the contributions here but not consistently with its other outputs.”
- Should read: “the refundable CTC is \$1,664.44. The model counted the contributions in its federal and state income tax answers too, but its three No answers on child Medicaid fit the scored reading.”
- Why: The model takes the contributions off in its federal and state income tax answers as well, for income of \$82,301. Only its three answers on child Medicaid point to the reading without them.

**Note on Claude Haiku 4.5's answer**

- Published: “It gave a flat refund of about \$1,000 per child without ever working out the tax that the CTC offsets.”
- Should read: “In this answer it gave a flat refund of about \$1,000 per child without working out the tax that the CTC offsets.”
- Why: The model does work out a tax before credits in its federal income tax answer. It doesn't do so here.

**Note on Claude Opus 5.5's answer**

- Published: “The reading that fits the model's full set of answers treats none of those contributions as made.”
- Should read: “The scored reading treats none of those contributions as made.”
- Why: The scored reading doesn't fit all of the model's answers. Its \$2,086.81 of state income tax fits only if the contributions were made.

**Note on Ergo 1.0's answer**

- Published: “but the reading that fits the model's full set of answers treats none of those contributions as made.”
- Should read: “but the scored reading treats none of those contributions as made.”
- Why: The scored reading doesn't fit all of the model's answers. Its state income tax starts from \$82,301, which counts the contributions as made.

**Note on Gemini 3 Flash Preview's answer**

- Published: “at \$2,200 per child with \$1,700 refundable,”
- Should read: “at \$2,200 per child with up to \$1,700 refundable,”
- Why: The \$1,700 is the most that can be refunded per child, not a fixed amount. Here \$1,664.44 is refunded for all three children together.

**Note on Gemini Helium's answer**

- Published: “Under the reading its other answers fit, neither is subtracted:”
- Should read: “Under the scored reading, neither is subtracted:”
- Why: The model's other answers don't all fit the scored reading. Its \$2,086.81 of state income tax fits only if the contributions were made.

**Note on GLM-5.3's answer**

- Published: “It paid the full \$1,700 × 3 = \$5,100 refundable cap without first applying the CTC against tax.”
- Should read: “It claimed the full \$1,700 × 3 = \$5,100 refundable cap without taking off the part of the CTC used against tax.”
- Why: The model does apply \$3,300 of the \$6,600 credit against tax in its federal income tax answer. It then claims \$5,100 here, though only \$3,300 was left.

**Note on GPT-5.6 Luna's answer**

- Published: “but the reading that fits the model's full set of answers treats none of those contributions as made.”
- Should read: “but the scored reading treats none of those contributions as made.”
- Why: The scored reading doesn't fit all of the model's answers. It gives \$2,202.84 of state income tax, and the model gave \$1,957.29.

**Note on GPT-6 Sol's answer**

- Published: “Under the reading its other answers fit, neither applies:”
- Should read: “Under the scored reading, neither applies:”
- Why: The model's other answers don't all fit the scored reading. Its \$2,086.81 of state income tax fits only if the contributions were made.

**Note on GPT-6.1 Sol's answer**

- Published: “but the reading that fits the model's full set of answers treats none as made.”
- Should read: “but the scored reading treats none as made.”
- Why: The scored reading doesn't fit all of the model's answers. Its state income tax starts from \$82,301, which counts the contributions as made.

**Note on Grok Build 0.1's answer**

- Published: “on top of wages that already include it (\$90,047).”
- Should read: “on top of wages that already include it, which gave AGI of \$90,047 after \$2,908 of retirement contributions.”
- Why: The \$85,209 of wages plus \$7,746 is \$92,955. The \$90,047 is what's left after the \$2,908 of traditional retirement contributions.

**Note on Muse Wonder's answer**

- Published: “Under the reading its other answers fit, no contributions were made,”
- Should read: “Under the scored reading, no contributions were made,”
- Why: The model's other answers don't all fit the scored reading. That reading gives \$2,202.84 of state income tax, and the model gave \$1,907.26.

### `payroll_tax`

**Note on Claude Fable 5.2's answer**

- Published: “Elective 401(k) deferrals are excluded from income tax”
- Should read: “Traditional 401(k) deferrals are excluded from income tax”
- Why: The household also lists a \$490 Roth 401(k) contribution, which is an elective deferral too but isn't taken off income. Only the traditional contributions are.

### `state_income_tax_before_refundable_credits`

**Note on Claude Haiku 4.5's answer**

- Published: “It used the federal \$29,200 standard deduction instead of”
- Should read: “It used a \$29,200 federal standard deduction (the 2026 one is \$32,200) instead of”
- Why: The federal standard deduction for a couple is \$32,200 in 2026. The \$29,200 is the model's own figure.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “so it applied neither NC's \$25,500 MFJ standard deduction nor the \$4,500 child deduction, and it overstated the income base.”
- Should read: “so the answer can't be NC's 3.99% of those wages, with or without the \$25,500 MFJ standard deduction and the \$4,500 child deduction.”
- Why: The model names no rate, income or deductions. Its answer alone doesn't show which of them it got wrong.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “so it skipped the \$25,500 MFJ standard deduction and the \$4,500 child deduction and overstated income.”
- Should read: “so the answer can't be NC's 3.99% of those wages, with or without the \$25,500 MFJ standard deduction and the \$4,500 child deduction.”
- Why: The model names no rate, income or deductions. Its answer alone doesn't show which of them it got wrong.

## Household 027

### `spouse_medicaid_eligible`

**Note on the question**

- Published: “or assumed blindness or disability alone qualifies without applying the resource and income tests.”
- Should read: “or used a disability-based route that the couple's \$48,000 in assets closes.”
- Why: Some of these models did look at income or assets. One of them wrongly said that \$48,000 is below Connecticut's asset limit for a couple.

**Note on Claude Sonnet 4.6's answer**

- Published: “It never applied the ABD resource test,”
- Should read: “This answer left out the ABD resource test,”
- Why: The model did apply asset limits in other answers. Its SSI answer says that \$48,000 is far above the \$3,000 limit for a couple.

**Note on Qwen3.8-Max's answer**

- Published: “and the head's income is deemed to the spouse.”
- Should read: “and SSI counts the couple's income together.”
- Why: The head is 68 and the spouse is disabled, so both fit SSI's categories. PolicyEngine then works out SSI for them as a couple, from their joint income, and doesn't deem one's income to the other.

### `spouse_medicare_eligible`

**Note on the question**

- Published: “The models mistook the disability flag for SSDI entitlement, and some credited the head's SSDI to the spouse.”
- Should read: “Most of the wrong answers treated the disability flag as enough. One relied on the head's SSDI, one claimed 24 months of benefits that the prompt doesn't list, and one explained that the spouse isn't eligible but submitted 1.”
- Why: Only one model relied on the head's disability benefits. Another explained correctly that the spouse isn't eligible and still submitted 1.

**Note on Claude Opus 4.7's answer**

- Published: “Under-65 Medicare requires 24 months of the person's own SSDI entitlement,”
- Should read: “Without ESRD or ALS, Medicare before 65 requires 24 months of the person's own SSDI entitlement,”
- Why: The note on this question also lists ESRD and ALS as ways into Medicare before 65. Neither is listed for this spouse.

**Note on Claude Opus 4.8's answer**

- Published: “The model correctly stated that under-65 Medicare requires prior receipt of disability benefits, then assumed the spouse receives them because they are disabled.”
- Should read: “The model said that Medicare before 65 goes to people who have received disability benefits, then made the spouse eligible for being disabled.”
- Why: The model never said that the spouse receives disability benefits. It said that the spouse is disabled and "receives disability status".

**Note on Claude Sonnet 4.6's answer**

- Published: “The model credited the head's \$30,160 SSDI to the spouse, claiming”
- Should read: “The model counted the head's \$30,160 SSDI toward the spouse's Medicare eligibility, claiming”
- Why: The model said that the head receives the \$30,160. It never treated the money as the spouse's own.

**Note on Qwen3.8-Max's answer**

- Published: “blindness and disability without SSDI lead to SSI/Medicaid, not Medicare.”
- Should read: “blindness and disability alone don't qualify the spouse for Medicare.”
- Why: The spouse is blind and disabled without disability benefits of their own, but gets neither SSI nor Medicaid here.

## Household 028

### `child1_chip_eligible`

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “The model placed income in PA's 158–314% FPL CHIP range and stopped there.”
- Should read: “The model placed income in what it took to be PA's CHIP range, 158% to 314% FPL, and stopped there.”
- Why: The reference explanation for child 3 puts Pennsylvania's Medicaid limit for children aged 6 to 18 at 138% of the poverty guideline and its CHIP limit at 319%. The 158% to 314% range is the model's.

### `child2_chip_eligible`

**Note on the question**

- Published: “Every model that answered yes applied only the age and income screens and either”
- Should read: “Every model that answered yes found the income low enough for CHIP and either”
- Why: Some of these models named only income and no age, and some also mentioned Medicaid.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “income falls within PA's 158–314% FPL CHIP band and ignored”
- Should read: “income falls within 158% to 314% FPL, which it took to be PA's CHIP range, and ignored”
- Why: The reference explanation for child 3 puts Pennsylvania's Medicaid limit for children aged 6 to 18 at 138% of the poverty guideline and its CHIP limit at 319%. The 158% to 314% range is the model's.

### `child3_chip_eligible`

**Note on the question**

- Published: “Every model that answered yes checked only age and income and either”
- Should read: “Every model that answered yes found the income low enough for CHIP and either”
- Why: Some of these models named only income and no age, and some also mentioned Medicaid.

**Note on Claude Fable 5.1's answer**

- Published: “The model correctly placed income (about 182% FPL) above Medicaid and within PA's CHIP band,”
- Should read: “The model put income at about 185% FPL (the reference has 182%), correctly above Medicaid and within PA's CHIP band,”
- Why: The model wrote about 185% of the poverty guideline. The 182% is the reference's figure.

**Note on Qwen3.7-Max's answer**

- Published: “Both claims are wrong: PolicyEngine applies a 319% FPL limit and excludes children with group health plan coverage, and Child 3's ESI makes the child ineligible.”
- Should read: “The first claim is wrong: PolicyEngine excludes children with group health plan coverage, and Child 3's ESI makes the child ineligible. On income, PolicyEngine does apply a cutoff, 319% FPL for subsidized CHIP, and this household is under it.”
- Why: Pennsylvania's 319 percent is the cutoff for subsidized CHIP. That doesn't show that the model was wrong to say Pennsylvania covers children at any income.

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “The wrong answers come from three mistakes: assuming TCJA expired (personal exemptions and a \$1,000 CTC), carving the refundable ACTC out of the CTC before applying the nonrefundable portion, or applying only part of the CTC against the liability.”
- Should read: “Common mistakes were assuming TCJA expired (with a \$1,000 CTC), carving the refundable ACTC out of the CTC before applying the nonrefundable portion, and applying only part of the CTC against the liability. Some models worked out that the credit cancels the tax and still submitted another amount, and others showed no calculation.”
- Why: The three mistakes don't cover every wrong answer. For example, the model that answered \$2,818 had worked out \$0, and the model that answered \$2,890 showed no calculation.

**Note on Claude Haiku 4.5's answer**

- Published: “and used the single standard deduction and brackets instead of head-of-household.”
- Should read: “and, treating the head as single, used a \$23,500 standard deduction and what it called the single tax bracket, not the head-of-household ones.”
- Why: The model called the head single and used \$23,500 as the deduction. The note didn't say what amount it used.

**Note on Claude Opus 5's answer**

- Published: “first and applied only the remainder as a nonrefundable credit.”
- Should read: “first, and only \$2,400 of credit came off its \$3,996 of tax.”
- Why: After \$5,100 is set aside, \$1,500 of the \$6,600 credit remains. The submitted \$1,596 is \$2,400 less than the \$3,996 tax, so it doesn't match that remainder.

**Note on Claude Sonnet 5's answer**

- Published: “It correctly worked out that the nonrefundable CTC reduces the \$4,059 tax to \$0.”
- Should read: “It put the tax at \$4,059 instead of \$3,949.20, but correctly worked out that the nonrefundable CTC reduces it to \$0.”
- Why: PolicyEngine's calculation has tax of \$3,949.20 before credits. The model was right that the credit cancels the tax, but its \$4,059 is too high.

**Note on GPT-5.4 mini's answer**

- Published: “It left about \$3,000 of tax after the CTC, which means it applied only part of the credit, or a \$1,000-per-child credit.”
- Should read: “It left about \$3,000 of tax after the CTC without showing the tax it started from or the credit it took off.”
- Why: The model gave neither amount. A credit of \$1,000 per child would leave \$949.20 of the \$3,949.20 tax, not \$3,000.

### `federal_refundable_credits`

**Note on Claude Sonnet 4.6's answer**

- Published: “It also zeroed the EITC using a \~\$57,310 phaseout end,”
- Should read: “It also zeroed the EITC using an estimated 2026 phaseout end of \$58,000 to \$58,500,”
- Why: The model gave \$57,310 as the figure for 2025. For 2026 it estimated \$58,000 to \$58,500.

**Note on Claude Sonnet 5's answer**

- Published: “using a made-up \~\$56,838 phaseout threshold;”
- Should read: “using a phaseout threshold of about \$56,838, which is too low;”
- Why: The 2026 phaseout ends near \$62,974, so \$56,838 is too low. Nothing in the answer shows that the model made the figure up.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “and \$4,170 of tax from 2025 pre-OBBBA parameters, which gave”
- Should read: “and \$4,170 of tax, which gave”
- Why: The model doesn't say which year its tax figures come from.

**Note on GPT-5.4 mini's answer**

- Published: “The model treated the whole \$2,000-per-child CTC as refundable.”
- Should read: “The model put the refundable part of the CTC at about \$2,000 per child.”
- Why: The model called about \$2,000 per child the refundable portion. It didn't say that this was the whole credit.

### `free_school_meals_eligible`

**Note on the question**

- Published: “Every model that answered tested only the federal NSLP/SBP free-meal rule: income at or below 130% FPL, or categorical eligibility through SNAP or TANF.”
- Should read: “Federal rules give free meals for income at or below 130% FPL or for categorical eligibility, for example through SNAP or TANF. Every model that answered reasoned from income or categorical eligibility.”
- Why: Some models also compared income with the 185% limit for reduced-price meals, and some named no percentage.

**Note on Claude Fable 5's answer**

- Published: “The model computed \$61,277 and stopped at the federal 130% FPL free-meal cutoff.”
- Should read: “The model computed \$61,277 and looked only at the federal income limits.”
- Why: The model also discussed the income range for reduced-price meals, 130% to 185% of the poverty guideline.

**Note on Claude Opus 4.7's answer**

- Published: “free breakfast for all K-12 students,”
- Should read: “free breakfast for all K-12 students at participating schools,”
- Why: The breakfast is free for students at participating schools, and the benchmark assumes that the children attend one.

**Note on Claude Sonnet 5's answer**

- Published: “and applied only the federal 130% FPL free-meal limit.”
- Should read: “and looked only at the federal income limits.”
- Why: The model also compared income with its figure for the 185% limit for reduced-price meals, about \$69,000.

**Note on Claude Sonnet 5.6's answer**

- Published: “gives every K-12 student a free breakfast”
- Should read: “gives every K-12 student at a participating school a free breakfast”
- Why: The breakfast is free for students at participating schools, and the benchmark assumes that the children attend one.

**Note on Gemini 3.7 Flash's answer**

- Published: “gives all K-12 students a free breakfast”
- Should read: “gives all K-12 students at participating schools a free breakfast”
- Why: The breakfast is free for students at participating schools, and the benchmark assumes that the children attend one.

**Note on GPT-5.4 nano's answer**

- Published: “The model looked only for SNAP/TANF receipt or very low income as routes to free meals.”
- Should read: “The model said the facts show no signs of eligibility, such as SNAP/TANF receipt or very low income.”
- Why: The model named SNAP or TANF receipt and very low income as examples, not as the only routes.

**Note on GPT-6.1 Sol's answer**

- Published: “but applied only the federal four-person free-meal limit.”
- Should read: “but applied only the federal four-person free-meal limit and the categorical test.”
- Why: The model also said that no categorical eligibility applies.

**Note on MiniMax M3's answer**

- Published: “free breakfast for all K-12 students under”
- Should read: “free breakfast for all K-12 students at participating schools under”
- Why: The breakfast is free for students at participating schools, and the benchmark assumes that the children attend one.

### `payroll_tax`

**Note on the question**

- Published: “Almost every model stopped at federal FICA (\$4,590)”
- Should read: “Thirty-nine of the 62 models stopped at federal FICA (\$4,590)”
- Why: 39 of the 62 models answered \$4,590, and 18 gave the correct \$4,632.

- Published: “one model that applied the UC rate to a \$10,000 capped base”
- Should read: “one model that put the UC contribution at \$7, as if the rate applied to only \$10,000 of wages”
- Why: The model gave \$7 of unemployment tax and no rate or wage cap. The cap is a guess from the amount.

### `reduced_price_school_meals_eligible`

**Note on the question**

- Published: “The models either left out the child support or set the 185% limit above \$61,277 by using an inflated guideline.”
- Should read: “Of the eight Yes answers, two left out the child support, two put the 185% limit above \$61,277, and four said the income was within the limit without giving the limit in dollars.”
- Why: Four of the eight Yes answers give no dollar limit. One of them counts the child support and still calls the income just under the limit.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “eligibility income of about \$61,277 (child support included)”
- Should read: “eligibility income of \$60,010 (child support not included)”
- Why: PolicyEngine's calculation has Pennsylvania eligibility income of \$60,010, the \$60,000 of wages and \$10 of interest. The \$1,267 of child support isn't counted.

**Note on GLM-5.3's answer**

- Published: “The model also left the \$1,267 of child support out of eligibility income. With eligibility income of about \$61,277,”
- Should read: “The model rightly left the \$1,267 of child support out of eligibility income. With eligibility income of \$60,010,”
- Why: PolicyEngine's calculation has Pennsylvania eligibility income of \$60,010, the \$60,000 of wages and \$10 of interest. The \$1,267 of child support isn't counted.

**Note on GPT-5.4 mini's answer**

- Published: “but did not do the multiplication.”
- Should read: “but got the amount wrong.”
- Why: The model says it applied the 3.07 percent rate and doesn't show the multiplication. All that can be seen is that \$1,650 isn't 3.07 percent of \$60,010.

**Note on GPT-5.4 nano's answer**

- Published: “The model treated PA tax as a federal-style calculation with a standard deduction and graduated rates.”
- Should read: “The model said it took off a standard deduction and nonrefundable credits, and it gave no rate.”
- Why: The model mentions a standard deduction and credits. It never mentions graduated rates.

- Published: “taxes all income at a flat 3.07%.”
- Should read: “taxes the wages and interest at a flat 3.07%.”
- Why: Pennsylvania doesn't tax the \$1,267 of child support. The correct tax is 3.07 percent of the \$60,010 of wages and interest.

### `state_refundable_credits`

**Note on Claude Opus 4.8's answer**

- Published: “The model treated Tax Forgiveness as Pennsylvania's only possible credit and said no other refundable credits exist.”
- Should read: “The model ruled out Tax Forgiveness on income and said no other refundable Pennsylvania credit applies to this household.”
- Why: The model called Tax Forgiveness the main mechanism. It said that no other refundable credit applies to this household, not that none exists.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “The model said no state refundable credits are available.”
- Should read: “The model said no state refundable credits are available for this household.”
- Why: The model limited its statement to this household profile.

**Note on Gemini Hydrogen's answer**

- Published: “The model said outright that Pennsylvania has no state EITC and looked only at the Property Tax/Rent Rebate.”
- Should read: “The model said no refundable Pennsylvania credit applies to this household, listing 'no state EITC' and ruling out the Property Tax/Rent Rebate.”
- Why: The model's sentence is about this household, and it names both a state EITC and the rebate.

**Note on GLM-5.3's answer**

- Published: “which needs age 65 or disability.”
- Should read: “which it said requires age 65 or disability.”
- Why: The age or disability requirement is the model's own statement, and the note gave it as a fact.

**Note on GPT-5.6 Terra's answer**

- Published: “The model treated this income as too high for any Pennsylvania refundable credit.”
- Should read: “The model said no Pennsylvania refundable credit applies at this income or from the listed facts.”
- Why: The model pointed to the income or the listed facts. It didn't say that the income is too high.

**Note on Grok 4.7's answer**

- Published: “The model said outright that Pennsylvania has no refundable earned income credit.”
- Should read: “The model said Pennsylvania has no refundable earned income credit that this household can claim.”
- Why: The model limited its statement to credits that this household can claim.

**Note on Grok Build 0.1's answer**

- Published: “The model said outright that Pennsylvania has no state EITC.”
- Should read: “The model said no refundable Pennsylvania credit applies here, 'such as no state EITC.'”
- Why: The model's sentence is about credits that apply here, with the state EITC as an example.

**Note on Muse Wonder's answer**

- Published: “The model said outright that Pennsylvania pays no state EITC amount.”
- Should read: “The model said Pennsylvania provides no state EITC amount on these facts.”
- Why: The model limited its statement to the facts of this household.

## Household 029

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “All three models converted the \$50,000 assistance figure into taxable income (wages or other ordinary income) and then ran a full bracket computation on roughly \$50,312 of AGI, which is the single step that separates every wrong answer from the reference.”
- Should read: “All three wrong answers counted the \$50,000 of assistance as taxable income, so they started from roughly \$50,312 instead of \$312.”
- Why: Not all three show a bracket calculation. One also subtracted a child tax credit, so the assistance wasn't its only error.

**Note on DeepSeek V4 Pro's answer**

- Published: “Either correction alone puts the \$312 of interest below the standard deduction, yielding \$0 rather than \$5,676.80.”
- Should read: “Leaving out the assistance is enough to bring the tax to \$0, because the \$312 of interest is below either deduction. Correcting only the deduction and brackets would still leave about \$34,200 of taxable income.”
- Why: With the assistance still counted, \$50,312 less a \$16,100 deduction leaves \$34,212 to tax. Correcting the deduction alone therefore doesn't give \$0.

**Note on GLM-5.3's answer**

- Published: “Both errors point the same direction; the correct answer is \$0, not \$2,051.”
- Should read: “The two errors work in opposite directions: the invented wages raised the tax to \$4,051, and the credit took \$2,000 off. The correct answer is \$0, not \$2,051.”
- Why: Counting the assistance as wages raised the tax, and the child tax credit lowered it. The model's own figures are \$4,051 less \$2,000.

### `head_medicaid_eligible`

**Note on the question**

- Published: “Most models wrongly added the \$50,000 to income.”
- Should read: “Most of the wrong answers counted the \$50,000 as income.”
- Why: Of the 62 models, 42 answered correctly. Among the 20 wrong answers, 11 show that they counted the \$50,000.

- Published: “The rest wrongly said Oklahoma never expanded Medicaid, required a disability, pregnancy or parent pathway, or applied asset limits.”
- Should read: “Others said Oklahoma hasn't expanded Medicaid, looked for a disability, pregnancy or similar basis, or applied asset limits. One reasoned that the head is eligible but submitted 0, and one gave no reasoning.”
- Why: The list didn't cover every remaining answer. One model's explanation says that the head is eligible, and another gives no reason at all.

**Note on Claude Opus 4.7's answer**

- Published: “well under the roughly \$21,600 limit (138% FPL) for one person”
- Should read: “well under the roughly \$22,025 limit (138% FPL) for one person”
- Why: The 2026 poverty guideline for one person is \$15,960, and 138 percent of that is \$22,024.80.

**Note on GPT-5.4 nano's answer**

- Published: “Required disability, pregnancy or a dependent child for eligibility and never applied the ACA adult expansion group.”
- Should read: “Looked for disability, pregnancy, a dependent child or another qualifying status, found none, and never applied the ACA adult expansion group.”
- Why: The model gave these three as examples and added "or other qualifying status". It didn't require one of them.

- Published: “In Oklahoma that group covers any non-elderly adult aged 19-64 with MAGI at or below 138% FPL.”
- Should read: “In Oklahoma that group covers adults aged 19-64 who meet the immigration requirements and have MAGI at or below 138% FPL, as this head does.”
- Why: PolicyEngine's calculation also checks an immigration requirement, which the head meets. Age and income alone aren't enough.

**Note on Qwen3.8-Max's answer**

- Published: “That group requires only age 19-64 and MAGI at or below 138% FPL.”
- Should read: “That group requires age 19-64, a qualifying immigration status and MAGI at or below 138% FPL, and the head meets these requirements.”
- Why: PolicyEngine's calculation also checks an immigration requirement, which the head meets. Age and income aren't the only conditions.

### `snap`

**Note on Qwen3.7-Max's answer**

- Published: “The model treated the \$312 of interest as the household's only income and left the \$50,000 of financial assistance out of countable income.”
- Should read: “For SNAP, the model counted only the \$312 of interest and left out the \$50,000 of financial assistance.”
- Why: For TANF and for Medicaid the model counted \$50,312, which includes the assistance.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Every wrong answer is produced by the same step: adding the \$50,000 financial assistance into Oklahoma AGI and then applying the graduated OK rate schedule to roughly \$37,000–\$43,000 of invented taxable income.”
- Should read: “All three wrong answers come from models that counted the \$50,000 of financial assistance as taxable income in their federal answers. Two of them show an Oklahoma taxable income: \$41,712 and \$36,662.”
- Why: Only one of the three shows a graduated rate calculation. Another gives neither its taxable income nor its rates.

**Note on DeepSeek V4 Pro's answer**

- Published: “The model built Oklahoma taxable income of \$50,312 by adding”
- Should read: “The model built Oklahoma income of \$50,312 before deductions by adding”
- Why: The \$50,312 is the model's income before its \$8,600 deduction. Its taxable income was \$41,712.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “The model gave no arithmetic, but \$1,827 is what Oklahoma's graduated schedule yields on roughly \$43,000 of taxable income — \$50,312 of gross income less about \$7,350 of standard deduction and personal exemption — which is reachable only by treating the \$50,000 of financial assistance as taxable income.”
- Should read: “The model gave no arithmetic, so its \$1,827 can't be checked. Its federal answer treated the \$50,000 of financial assistance as taxable income, and doing the same here would explain an Oklahoma tax above \$0.”
- Why: The model shows no figures for its income, deduction or rates. The calculation in the note was a guess, and it doesn't come to exactly \$1,827.
