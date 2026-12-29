---
title: The facts that prompts leave open
---

<!-- Made by scripts/make_open_facts.py from docs/open_facts.json. Change that file, not this one. -->

# The facts that prompts leave open

PolicyBench asks AI models 1,984 questions about taxes and benefits in 2026 for 100 US households. Some ask for a dollar amount, such as federal income tax or a year of food benefits. Others ask yes or no, such as whether a child is eligible for Medicaid. Each prompt describes one household in a short list of facts. It says that a number it doesn't list is zero, and that any other fact it doesn't list is false. It says not to infer income, expenses, assets, benefits, rent or health coverage. It also says to assume that people file tax returns and take up benefits.

Some things still change an answer, and the prompt doesn't settle them. A prompt can list a health premium and not say who paid it. A question can ask for income tax and not say whether the extra tax on early withdrawals belongs in it. We call each of these an open fact. This list has the 179 that we found, by subject, and says which answers count.

## How we judged each fact

GPT-6.3 Astra, an OpenAI model, wrote a standard for these facts and applied it to the possible answers. The standard starts from what the prompt says: a number it doesn't list is zero, and any other fact it doesn't list is false. An ordinary interpretation of something that the household actually reports can outweigh that starting assumption. An interpretation that requires a separate transaction that the prompt doesn't report gets less weight. An answer counts if it has an ordinary explanation that fits the household's facts, and if someone could work it out from the law and figures published by July 3, 2026, the benchmark's cutoff. It doesn't count if all that speaks for it is that the law allows it and the prompt doesn't rule it out. Where several answers pass, all of them count, and none is the preferred one.

PolicyBench's maintainer, the person who runs the benchmark, decided 15 of the facts himself. Two are about [single parents](#whether-a-single-parent-files-as-head-of-household). Only head of household, which can lower tax compared with filing single, counts for them. He decided those before GPT-6.3 Astra's audit of December 24. His decisions differed from its earlier rulings and became part of the audit standard. On December 25 he overruled the audit on 12 more. In 11 of them, both answers count:

- whether [car loan interest can be deducted](#whether-car-loan-interest-can-be-deducted), although the prompts don't describe the car
- which [SNAP figures to use from October](#which-snap-figures-to-use-from-october), although the new ones came out after the cutoff
- three facts about [last year's tax refunds](#last-years-tax-refunds), although the law can also tax a part of a refund
- five facts about [whether a household lives in New York City, Philadelphia, Kansas City or St. Louis](#where-the-household-lives-or-works), although the prompts name the state and no city
- how much [state income tax was paid during the year](#how-much-state-income-tax-was-paid-during-the-year), although the prompts list no payment

In the twelfth, [whether a 16-year-old pays for most of their own support](#whether-child-1-pays-for-most-of-their-own-support), only one answer counts: they don't, so their parents claim them. On December 27 he decided the fifteenth fact, which the audit hadn't covered: [New York's STAR credit](#whether-a-homeowner-in-new-york-gets-the-star-credit) counts.

GPT-6.3 Astra made its provisional rulings without consulting the evaluated models' answers or explanations. It then reviewed anonymous counts and quotations from the 62 evaluated models, including its own answers and those of Claude Opus 5.6 and Claude Sonnet 5.6, alongside the objections of a second reader on Claude Opus 5.6. It changed 28 rulings, and reported seeing no scores. The audit and the maintainer's decisions came after we had scored models on earlier lists, and he had been sent those scores. An AI agent that runs on Claude Opus 5.6 prepared this release and advised him. GPT-6.3 Astra and Claude Opus 5.6 are both on the leaderboard. [How PolicyBench decided which answers count](https://github.com/PolicyEngine/policybench/blob/main/docs/open_facts_method.md) says what the agent advised, and what the decisions that we could test do to the scores.

On December 27 we scored models on a new set of lists, and the maintainer and the agent saw those scores. After that we found that the lists missed parts of state law in five households, and we corrected them. GPT-6.3 Astra flagged four of the households, among them the one in Virginia, whose error the agent that prepared this release had already found. The agent's helpers flagged the fifth. That check covered state and local income taxes and refundable state credits. Federal taxes and benefits had no comparable review, though the corrections in households 082 and 114 also changed federal tax answers. This list has the corrected answers, on four subjects:

- [Virginia's floor for medical costs](#household-114-which-deduction-it-takes-in-virginia), in household 114
- [Ohio's deduction for health premiums](#whether-the-employer-pays-part-of-the-premium-for-ohios-deduction), in household 110
- [California's earned income credit](#credits-from-their-percentages-or-a-printed-table), in household 023
- [New York's STAR credit](#whether-a-homeowner-in-new-york-gets-the-star-credit), in households 082 and 118

The [disclosures](https://github.com/PolicyEngine/policybench/blob/main/docs/disclosures.md) say how we found each error.

No question is left out of the score because of an open fact.

## How to read the list

Several answers count for 93 of the facts, in at least one household. One answer counts for the other 86. The household numbers, which run from 000 to 123 with gaps, identify the cases considered under each ruling. In a few of those cases the fact changes no answer. Similar facts can appear elsewhere without changing a scored answer, and some entries name such households in their text.

Each combination of facts gives one set of accepted answers for a household. For each model and household, we choose the set that gives the highest weighted Exact score, the leaderboard's default score. Each amount within $1 of its target in that set earns credit, so an amount between two targets can count. A yes-or-no answer has to match the one in that set. A wrong answer takes no credit from the household's others. But all the credited answers come from one set. For example, one of them can't rest on the employer paying a premium while another rests on the worker paying it.

The head is the first adult that a prompt lists. Head of household is something else, a filing status that can lower tax compared with filing single. Children and other dependents go by their number in the prompt, such as child 1 or dependent 1. Some words come up often:

- Medicaid is health coverage for people with low income, and Medi-Cal is California's. CHIP covers children in families with somewhat more income.
- SNAP helps pay for food. The yearly SNAP amounts in this list use the figures published by July 3, 2026. Amounts that switch to the new figures in October count too.
- SSI is cash for people with low income who are blind, disabled or 65 or older. TANF is cash for families with children.
- People who itemize deduct certain costs one by one, such as mortgage interest and gifts to charity. Everyone else takes the standard deduction, a fixed amount. Taxable income is what's left after deductions.
- A credit comes off the tax itself. A refundable credit is paid out even where it exceeds the tax. The earned income credit, for workers with low pay, is one.
- Payroll tax comes out of wages, mostly for Social Security and Medicare. People who work for themselves owe self-employment tax in its place.
- Tax can be worked out by exact rates, also called the rate schedule, with one rate for each band of income, or bracket. Or it can be looked up in a printed table. In each calculation here the two are less than $10 apart, as [Tax tables and exact rates](#tax-tables-and-exact-rates) explains.
- PolicyEngine is the open-source tax and benefit model behind PolicyBench's answer key. Most of the taxes and benefits worked out in this list come from it, and the rest were worked out from the law.

## Contents

- [Health premiums and medical costs](#health-premiums-and-medical-costs), 12 facts
- [Disability](#disability), 15 facts
- [Retirement contributions and withdrawals](#retirement-contributions-and-withdrawals), 17 facts
- [Interest, dividends and other investment income](#interest-dividends-and-other-investment-income), 9 facts
- [Business, farm and rental income](#business-farm-and-rental-income), 14 facts
- [Mortgages, property tax and rent](#mortgages-property-tax-and-rent), 22 facts
- [Where the household lives or works](#where-the-household-lives-or-works), 8 facts
- [Sales tax, income tax or the standard deduction](#sales-tax-income-tax-or-the-standard-deduction), 10 facts
- [Car loans and gifts to charity](#car-loans-and-gifts-to-charity), 3 facts
- [Last year's tax refunds](#last-years-tax-refunds), 4 facts
- [Filing status and dependents](#filing-status-and-dependents), 10 facts
- [Pay, tips and job costs](#pay-tips-and-job-costs), 6 facts
- [Education and alimony](#education-and-alimony), 7 facts
- [Childcare, school meals and WIC](#childcare-school-meals-and-wic), 10 facts
- [Help from others and survivor benefits](#help-from-others-and-survivor-benefits), 5 facts
- [SNAP, SSI and other cash benefits](#snap-ssi-and-other-cash-benefits), 10 facts
- [Tax tables and exact rates](#tax-tables-and-exact-rates), 11 facts
- [What a question covers](#what-a-question-covers), 6 facts

## Health premiums and medical costs

A premium that comes out of pay before tax lowers payroll tax and income tax, and it can lower the income that Medicaid counts. A premium that the household pays with money already taxed is a medical cost, which lowers income tax only for some households. A premium that the employer pays does neither.

### Who paid the employer health premium

**What counts:** Each of these counts: the employer paid it, the household paid it with money already taxed, or it came out of a worker's pay before tax. The worker has to earn enough to cover it and be someone who could carry that coverage. The premium is one payment, so a set of answers can use only one of the three.

**Why:** The prompt lists the premium but not who paid it. In household 093, dependent 1's premium can't come out of a parent's pay. Dependent 1 is 27 and earns too much to stay on a parent's plan because of a disability. In households 007, 036, 073 and 104 nobody has wages, so it can't come out of pay. Who paid matters in household 104 only for SNAP from October, and only if the head lives in New York City and pays for heat apart from the rent.

**Households:** 005, 007, 009, 014, 020, 023, 025, 026, 036, 037, 045, 046, 049, 051, 052, 053, 064, 068, 073, 076, 077, 081, 082, 086, 089, 091, 093, 099, 102, 104, 110, 119, 120, 121.

### Who paid a second premium, on top of the employer plan's

**What counts:** Two answers count: the household paid it with money already taxed, or it came out of a worker's pay before tax. The answer that the employer paid it doesn't count.

**Why:** The prompt lists this premium apart from the employer plan's, so it's a cost to the household. Where nobody has wages, as in households 003, 004, 007, 036, 039, 073 and 084, it can't come out of pay, so only the first answer counts.

**Households:** 003, 004, 005, 007, 009, 023, 025, 026, 036, 037, 039, 046, 049, 051, 052, 053, 064, 073, 081, 084, 086, 089, 091, 093, 099, 100, 102, 110, 119, 120, 121.

### Who paid the only premium listed, with coverage through a job

**What counts:** Each of these counts: the employer paid it, the household paid it with money already taxed, or it came out of a worker's pay before tax. In households 014 and 117 it can come out of the spouse's pay. In households 029, 044 and 085 nobody has wages, so it can't come out of pay.

**Why:** These households have coverage through a job, and the prompt lists no other premium for that person. So this premium can be the employer plan's own.

**Households:** 014, 015, 018, 029, 044, 070, 085, 101, 117.

### Who paid the premium, with no coverage through a job

**What counts:** One answer counts: the household paid it with money already taxed. Taking it out of anyone's pay before tax doesn't count.

**Why:** The prompt lists no coverage through a job for these people, and it says not to assume health coverage that isn't listed.

**Households:** 001, 012, 016, 022, 033, 038, 067, 072, 088.

### One premium under two labels

**What counts:** One answer counts: it's one payment. Adding the two amounts together doesn't count.

**Why:** The two labels describe overlapping amounts for the same person. The amounts are equal, except in households 016 and 067. There the narrower amount is part of the larger total, $26,000 in household 016 and $10,260 in household 067. Household 033 also has both adults' premiums under two labels, but adding them together wouldn't change any of its answers.

**Households:** 005, 007, 009, 014, 015, 016, 018, 023, 025, 026, 029, 036, 037, 044, 046, 049, 051, 052, 053, 062, 067, 070, 072, 073, 081, 085, 086, 089, 091, 093, 099, 100, 101, 110, 117, 119, 120, 121.

### Who paid a retiree's premium, and which deduction follows, in Texas

**What counts:** Three answers count. A former employer paid the $8,389 premium, and the head takes the standard deduction. Or the head paid it with money already taxed and itemizes, deducting either sales tax at the statewide rate or no sales tax. The rate of a particular Texas town doesn't count.

**Why:** The head is retired with no wages, so the premium can't come out of pay. The prompt names no town.

**Household:** 000.

### Whether the employer pays part of the premium, for Ohio's deduction

**What counts:** Both count. If the employer pays none of it, Ohio lets the household deduct in full the premiums it paid with money already taxed. If the employer pays part, those premiums count only with other medical costs, above 7.5 percent of income. In household 110 the medical costs never reach that floor, so there the premiums either count in full or don't count at all. If the employer pays none of it, Ohio's tax is $4,006.11 with the retirement contributions made and $4,122.85 without them. It's $4,032.35 or $4,149.08 if another state issued the tax-exempt bonds.

**Why:** An employer can arrange coverage and leave the whole premium to its workers. The prompts don't say whether these do. Ohio's law gives the full deduction only where no employer pays any part of the plan's cost.

**Households:** 025, 110.

### Health insurance as a business cost of the farm

**What counts:** One answer counts: there's no deduction for self-employed health insurance.

**Why:** The farm money is rent that the head collects without running the farm. The head has no self-employment earnings to deduct insurance from.

**Household:** 062.

### Whether the household's own business provided the insurance

**What counts:** One answer counts: it didn't. Taking part of the cost off income as self-employed health insurance doesn't count.

**Why:** The coverage through a job already explains the premiums. The prompt shows no insurance plan set up through the business.

**Households:** 064, 089.

### Whether the head pays for Medicare Part B

**What counts:** One answer counts: the head pays nothing for Part B, the part of Medicare that covers doctors. Assuming the usual premium doesn't count.

**Why:** Being eligible for Medicare doesn't show that someone signed up for Part B or paid for it. The prompt says not to infer health coverage or expenses.

**Households:** 031, 092, 114, 118.

### What over-the-counter health spending bought

**What counts:** Both count: medical supplies or insulin, which are medical costs for tax, or other nonprescription medicine, which isn't. Each person's amount counts in full or not at all. In household 108 this changes only SNAP, and only where the rent leaves out heat and the survivor benefit was one insurance payment. SNAP counts supplies, but no medicine or insulin without a health professional's approval.

**Why:** The prompt gives the amount and not what it bought, and either is an ordinary purchase. The choice comes before the test of whether medical costs are high enough to deduct.

**Households:** 008, 009, 023, 025, 036, 046, 049, 064, 073, 082, 099, 108, 114.

### What $400 of over-the-counter spending bought

**What counts:** Two answers count. It bought nonprescription medicine, which neither tax nor SNAP counts. Or it bought medical supplies, which tax counts, and which SNAP counts too if the head is disabled under its rules. The answer that it bought insulin doesn't count.

**Why:** Either is an ordinary purchase. Insulin would give a third result, because tax counts it and SNAP wouldn't without a health professional's approval, but nothing suggests that the head uses it.

**Household:** 121.

## Disability

Programs define disability in different ways. The prompt says that someone is disabled, or lists a disability benefit. It doesn't say how severe the disability is.

### What kind of plan paid the disability benefits

**What counts:** The benefits can be tax-free, because the worker paid for the plan with money already taxed, or taxable, because the employer paid for it. Sick pay doesn't count. The answers that count differ by household:

- Household 067: tax-free, or taxable without being earnings.
- Household 084: tax-free, taxable without being earnings, or taxable disability retirement, which counts as earnings until the plan's minimum retirement age.
- Household 107: tax-free, or taxable with no payroll tax.
- Household 121: tax-free, taxable from an employer's insurance or retirement plan, or taxable from a government disability pension. Only the qualifying government disability pension establishes disability for SNAP here. Employer disability retirement before the plan's minimum retirement age counts as earnings for the earned income credit. Ordinary disability insurance does not. Neither taxable answer gives that credit here, because income is too high for it. The tax-free answer does where the $8,389 health premium came out of pay before tax.

**Why:** The prompt gives the amount of the benefits and not the plan behind them. Sick pay all year, on top of steady wages, would need a work arrangement that the prompt doesn't list. In household 067, dependent 1 is 23 with no work history listed, which doesn't fit disability retirement. In household 121, South Carolina takes $3,000 off a government pension or a qualified retirement plan and nothing off insurance. Its larger deduction for people who can't work doesn't apply, because the head earns $2,138.75 a month.

**Households:** 067, 084, 107, 121.

### Who paid for the disability plan

**What counts:** Both count: the employer did, so the benefits are taxed, or the worker did with money already taxed, so they aren't.

**Why:** The prompt lists the benefits but not who paid for the plan.

**Household:** 002.

### Indiana's deduction for disability retirement pay

**What counts:** One answer counts: the deduction doesn't apply. Taking $5,200 off doesn't count.

**Why:** The deduction is for people who retired from a job because of a permanent disability. General disability benefits for a 23-year-old don't show that. So Indiana either taxes the benefits in full or, if they're tax-free, has nothing to deduct from.

**Household:** 067.

### How long someone has had Social Security disability benefits

**What counts:** Both count for the Medicare question: yes, if the benefits have run for 24 months or more, or no, if they haven't.

**Why:** Medicare starts after 24 months of disability benefits. The prompt says that the person got them all year but not when they began.

**Households:** 007, 073, 074, 079, 084.

### Whether a disability meets SSI's medical test

**What counts:** Both count: it does, or it doesn't. In household 057 the question is about the spouse. SSI is $7,628.88 a year if the head alone qualifies and $13,580.88 if both do. In household 067, the finding also settles whether the couple can claim dependent 1 when the disability benefits are taxed and dependent 1 is a close enough relative, such as their child.

**Why:** Being called disabled supports SSI but doesn't settle its medical test. In household 023, the head also earns less than the usual 2026 limit for substantial work, $1,690 a month.

**Households:** 023, 057, 064, 067.

### Whether a disability qualifies a worker for Medicaid

**What counts:** Both count: the disability meets the medical test for the state's Medicaid coverage of workers with disabilities, or it doesn't. In household 102, each of the two workers has a separate answer.

**Why:** The prompt says that these people are disabled. It doesn't say whether they meet the test that each state's program sets.

**Households:** 102, 108, 121.

### Whether dependent 1 counts as disabled for Missouri's Medicaid

**What counts:** Both count: dependent 1 meets the test and can get Missouri's Medicaid for workers with disabilities, or doesn't meet it and can't.

**Why:** Missouri looks at the disability and the earnings separately. So wages of $45,000 don't show by themselves that dependent 1 fails the medical test.

**Household:** 093.

### Whether Missouri's Medicaid for workers with disabilities still ran in 2026

**What counts:** One answer counts: it did. The answer that it had ended doesn't count.

**Why:** The federally approved program and the state's 2026 guidance both show it running. An end date in an older state law doesn't show that coverage had stopped.

**Household:** 093.

### Whether a disability keeps the head from working, for SNAP

**What counts:** Both count: the disability keeps the head from working, so SNAP's time limit doesn't apply, or the head can still work, so SNAP lasts three months.

**Why:** SNAP limits many adults who could work to three months of benefits in three years, unless they work or train for enough hours. The head is disabled and has no earnings, which fits someone who can't work. But someone called disabled may still be able to do some work. The prompt lists no earlier months under the limit, so none are used up.

**Household:** 080.

### Whether SNAP counts the head as disabled

**What counts:** SNAP has its own meaning of disabled. In household 023, two answers count:

- The head isn't disabled for SNAP, because the prompt lists no disability benefit. SNAP is $408 a year if the $8,000 withdrawal is a regular payment, or $2,820 if it's a one-time cash-out.
- The head is, because of a benefit that the head can get for a disability: federal SSI, California's supplement to it, or Medi-Cal because of a disability. Any one of them is enough, so this counts also where no federal SSI is due. It needs a disability that meets SSI's medical test. SNAP is then $3,576. That also counts $663 a month for utilities, because California sends such a household a small energy benefit by itself.

In household 100, one answer counts: SNAP doesn't treat the head as disabled.

**Why:** SNAP goes by the benefits that someone gets, not by the word disabled. Its rules name SSI, state supplements to SSI and Medicaid because of a disability. Once SNAP treats the head as disabled, it deducts qualifying medical expenses above $35 a month. It also deducts shelter costs exceeding half the income left after the other deductions, without the usual shelter cap. In household 100 the prompt lists no such benefit and nothing else shows one.

**Households:** 023, 100.

### Whether the spouse gets a disability benefit, for SNAP

**What counts:** One answer counts: the spouse doesn't get one, so SNAP leaves out the spouse's medical costs. It pays $0 if the IRA withdrawal is regular income. For a one-time cash-out it pays $288 a year, or $291 with the October figures. Assuming a benefit, which gives $300 in place of the $288, doesn't count.

**Why:** Being blind and disabled doesn't show that the spouse gets a benefit that SNAP's rules name. The head's medical costs count anyway, because the head is over 60.

**Household:** 111.

### Whether the head is disabled for Michigan's heating credit

**What counts:** One answer counts: the head is. The answer that the prompt never calls the head disabled doesn't count.

**Why:** The prompt lists Social Security disability income, and Michigan accepts that as proof.

**Household:** 073.

### Whether being called blind is enough for tax and SSI

**What counts:** One answer counts: the person is blind under the federal rules, for the larger standard deduction and for SSI.

**Why:** The prompt states it as a fact about the household. Asking for a second description of the same condition would undo that fact.

**Households:** 057, 079, 088, 122.

### Whether a blind worker has costs of working, for SSI

**What counts:** One answer counts: none are listed, so nothing more comes off the head's earnings. Taking off self-employment tax, which would raise SSI, doesn't count.

**Why:** SSI's formula already adjusts self-employment earnings. The prompt lists no other cost that the head paid in order to work.

**Household:** 057.

### Whether veterans benefits include taxed military retirement pay

**What counts:** One answer counts: they don't, so the head's income for New York's property tax credit is $0.

**Why:** Veterans benefits are ordinarily tax-free. The prompt names no military retirement pay, and New York's credit goes by income as the federal return counts it.

**Household:** 104.

## Retirement contributions and withdrawals

Some prompts list contributions that a person would like to make. Others list a withdrawal or pension payment without its history. A 401(k) or 403(b) is a savings plan at work, and an IRA is an account that people open themselves. Money that goes into a traditional account lowers this year's taxable income. Money that goes into a Roth account doesn't.

### Whether desired retirement contributions were made

**What counts:** Both count: the household made none of them, or it made all the ones that the law allows. Roth IRA contributions stay out where income is too high, as in households 052 and 120. In household 110 they stay out unless the $6,889 health premium came out of pay before tax, which brings income under the limit.

**Why:** The prompt gives exact amounts, which suggests that they were made, but calls them desired, which allows for none. In household 064, dependent 1 has no pay to contribute from. In household 089, the head has no wages for a 401(k) but can use an IRA through the spouse's pay. In households 003, 004, 073 and 085 nobody has pay to contribute from, so both answers come to none.

**Households:** 015, 018, 023, 026, 037, 049, 052, 064, 070, 082, 089, 091, 093, 099, 100, 110, 119, 120.

### How two 401(k) plans were filled

**What counts:** Each of these counts: no contributions were made, or each spouse contributed up to the $24,500 limit. Each spouse can fill the traditional 401(k) first ($23,154 traditional and $1,346 Roth), the Roth 401(k) first ($20,414 and $4,086), or both in proportion ($20,825 and $3,675). The two spouses can differ. Nothing goes into a Roth IRA, because the couple's income is too high.

**Why:** Each spouse wanted to put in $27,240, more than the limit. The prompt doesn't say which part gave way.

**Household:** 005.

### Whether income tax includes the extra tax on early pension payments

**What counts:** Both count. Federal income tax can include the 10 percent tax on early retirement withdrawals, charged on the taxable payment that's left after medical costs above 7.5 percent of income. Or it can leave that tax out, because the return adds it later with other taxes or because an exception covers the pension. Treating the pension as an annuity bought outside a retirement plan doesn't count.

**Why:** The question can mean the return's subtotal after credits or the whole income tax for the year. The prompt also doesn't say whether the pension meets an exception, such as leaving the job at 55 or later. In households 007, 073 and 088, a disability is another possible exception.

**Households:** 007, 009, 025, 036, 073, 088.

### Whether income tax includes the extra tax on other early withdrawals

**What counts:** Both count: federal income tax with the 10 percent tax on early retirement withdrawals, or without it. If it's included, it applies to the taxable withdrawal that's left after medical costs above 7.5 percent of income, even for someone who takes the standard deduction.

**Why:** The return adds this tax later, with other taxes, but the tax code makes it part of the year's income tax. In households 023 and 074, a disability can also lift it. In household 064, the dependent's disability can't, because the head made the withdrawal.

**Households:** 023, 064, 074.

### Whether California tax includes the state's extra tax on early withdrawals

**What counts:** Both count: California income tax with the state's 2.5 percent tax on early retirement withdrawals, or without it. If it's included, it applies to the taxable withdrawal that's left after the federal exception for medical costs.

**Why:** The question can mean California's subtotal after credits or its broader income tax. An exception used for the federal tax has to be used for California's too.

**Household:** 023.

### Whether a disability lifts the extra tax on an early withdrawal

**What counts:** Both count: the person's disability lifts the 10 percent tax, or it doesn't.

**Why:** The tax law's test for this is strict. In household 023, the head is disabled, works part time and earns less than the usual limit for substantial work, so either answer fits. In households 073 and 074, Social Security disability income supports the exception but doesn't prove it.

**Households:** 023, 073, 074.

### Whether Wisconsin income tax includes the state's early withdrawal penalty

**What counts:** One answer counts: leave the penalty out.

**Why:** Wisconsin calls it a penalty and sets it at 33 percent of the federal one. Being on the return doesn't make it part of the state's ordinary income tax.

**Household:** 064.

### Whether money from an IRA was a regular payment

**What counts:** Both count: a regular retirement payment, which SNAP counts as income, or a one-time cash-out of savings, which it doesn't. In household 031, the same two answers count for Medi-Cal, California's Medicaid. There, a cash-out lets the head get Medi-Cal only if a court also ordered the head's alimony. In household 111, a cash-out also opens a second answer on the spouse's Medicaid. It's yes by the month's income, which counts the cash-out only in the month it comes, and no by the year's.

**Why:** A yearly withdrawal can be a regular pension or existing savings turned into cash. Calling it a cash-out adds no income and doesn't mean that money is left in the account. Medicaid counts a one-time payment in the month it comes, but federal rules let a state go by the year's income for people who are covered already. The prompt doesn't say whether they are.

**Households:** 031, 059, 111.

### Whether $11,385 from a 401(k) was a regular payment

**What counts:** Both count: a regular retirement payment, which SNAP and Medicaid count as income, or a one-time cash-out of savings, which they don't.

**Why:** Regular retirement payments are ordinary at 73, and so is cashing out savings.

**Household:** 095.

### Whether $8,000 from a 403(b) was a regular payment

**What counts:** Both count: a regular retirement payment, which SSI and SNAP count as income, or a one-time cash-out of savings, which they don't. A cash-out also opens a second answer on Medi-Cal, where the premium didn't come out of pay and the disability doesn't open Medi-Cal by itself. It's yes by the month's income, which counts the cash-out only in the month it comes, and no by the year's.

**Why:** A 28-year-old could be cashing out savings. The head is also disabled, which is a reason for regular early payments. Medicaid counts a one-time payment in the month it comes, but federal rules let a state go by the year's income for people who are covered already. The prompt doesn't say whether they are.

**Household:** 023.

### Whether $1,560 from a 401(k) followed retirement, for Pennsylvania

**What counts:** Both count: the head had retired under the plan's rules, so Pennsylvania doesn't tax the payment, or hadn't, so Pennsylvania taxes all of it.

**Why:** The head is 67, lists weekly work hours and has coverage through a job, which suggests a current employer. But the money can come from an earlier job that the head retired from. The tax is $0 either way, because Pennsylvania forgives it at so low an income.

**Household:** 085.

### Whether a $20,720 pension followed retirement, for Pennsylvania

**What counts:** One answer counts: the head had retired under the plan's rules, so Pennsylvania doesn't tax the pension.

**Why:** The head is 67 and has a large private pension beside Social Security and other retirement payments. That strongly suggests ordinary retirement.

**Household:** 085.

### Whether a $32,200 pension was paid because of retirement, for Ohio

**What counts:** Both count: it was, so Ohio's retirement income credit applies, or it wasn't, so the credit doesn't.

**Why:** The spouse is 57 and still works. The pension can come from a job that the spouse retired from, or it can be an early payment.

**Household:** 025.

### Whether the head takes Wisconsin's tax break for retirement income

**What counts:** One answer counts: the head takes it, which brings Wisconsin's tax to zero. Skipping it, which leaves about $709, doesn't count.

**Why:** The head is 79 and has income that qualifies. No other credit gives a reason to pass it up.

**Household:** 042.

### How much is left in the 401(k)

**What counts:** One answer counts: nothing. Assuming a balance that puts the head over the asset limit for New Jersey's Medicaid for older people doesn't count.

**Why:** A withdrawal shows that money came out, not that money is left. The prompt says that a number it doesn't list is zero.

**Household:** 095.

### How much is left in the 403(b)

**What counts:** One answer counts: nothing. Assuming more than $2,000, SSI's asset limit for one person, doesn't count.

**Why:** A withdrawal shows that money came out, not that money is left. The prompt says that a number it doesn't list is zero.

**Household:** 023.

### How much of the retirement money Pennsylvania had already taxed

**What counts:** One answer counts: none of it. A payment that Pennsylvania taxes is taxed in full.

**Why:** The prompt lists no contributions that were already taxed. Pennsylvania's exemption for retirement payments comes first, so this matters only for a payment that the exemption doesn't cover.

**Household:** 085.

## Interest, dividends and other investment income

States tax some kinds of interest and leave others alone, and some dividends get a lower rate or an extra deduction. The extra deduction is the 20 percent one for business income, which some dividends from real estate companies get too. The prompts give amounts under short labels.

### Who paid the taxable interest

**What counts:** One answer counts: a bank or a company did, so the state taxes it. The answer that it's from US Treasury bonds, which states can't tax, doesn't count.

**Why:** Ordinary taxable interest fits the bank accounts and investments listed. The prompt names no federal bond.

**Households:** 005, 008, 015, 018, 022, 028, 046, 070, 076, 082, 085, 091, 093, 099, 110, 114, 119, 120, 122, 123.

### Who issued the tax-exempt bonds

**What counts:** Both count: the household's own state or its towns did, so the state doesn't tax the interest, or another state or its towns did, so it does.

**Why:** Tax-exempt interest points to bonds from states and towns. People ordinarily hold both kinds.

**Households:** 005, 110, 115, 120, 122.

### What paid $56 of taxable interest in Massachusetts

**What counts:** Both count: a deposit in a Massachusetts bank, whose interest short-term losses can't reduce, or another ordinary source, whose interest they can.

**Why:** Both fit the assets listed, and Massachusetts treats losses against them differently.

**Household:** 081.

### Whether non-qualified dividends came from real estate investment trusts

**What counts:** One answer counts: they didn't, so they get no extra deduction. Deducting up to 20 percent of them doesn't count.

**Why:** A real estate investment trust is a company that owns property for its investors. Non-qualified dividends are ordinary dividends that don't get the lower tax rates, and that alone doesn't show that they came from one.

**Households:** 003, 005, 020, 049, 075, 082, 091, 099, 110, 122.

### How much of $110 of dividends gets the real estate deduction

**What counts:** One answer counts: only the $6 that the prompt lists as qualified income from real estate trusts and partnerships. Deducting up to 20 percent of all $110 doesn't count.

**Why:** The prompt already gives the qualified amount. Nothing supports raising it.

**Household:** 081.

### Whether $6 is already part of the $110 of dividends

**What counts:** Both count: the $6 is a dividend from a real estate investment trust and part of the $110, or it's $6 of income from a publicly traded partnership, on top of the $110.

**Why:** The prompt's label covers both kinds of income and doesn't say whether the $6 is in the total.

**Household:** 081.

### Where a $71 dividend belongs

**What counts:** One answer counts: the $71, from a company that invests in small businesses, is already in the dividends listed, and none of the dividends get the real estate deduction. Adding the $71 on top doesn't count.

**Why:** The prompt gives totals for qualified and non-qualified dividends, and the $71 can be part of either.

**Household:** 042.

### What kind of income an estate passed on

**What counts:** Two answers count: ordinary income, such as interest, or qualified dividends, which are taxed at lower rates. Business income and long-term capital gains don't count.

**Why:** Interest and dividends are ordinary things for an estate to pass on. Business income or gains would need facts that the prompt doesn't list.

**Households:** 039, 110.

### Whether income tax includes the 3.8 percent tax on investment income

**What counts:** Both count: federal income tax with it, or without it.

**Why:** The return adds this tax later, with other taxes, but the tax code puts it among the income taxes.

**Households:** 005, 020, 049, 052, 120.

## Business, farm and rental income

The label on income decides whether it owes self-employment tax, whether it gets the 20 percent deduction for business income, and whether a loss counts this year.

### Whether rent came from a rental business

**What counts:** In households 022 and 076, one answer counts: it did, so the deduction for business income covers it. In household 120, two answers count: it came from a rental business, or from an investment that the deduction doesn't cover. Which of the two matters there only if the farm rent loss in the next entry came from an investment.

**Why:** Households 022 and 076 list what their property cost, an amount that's used for the deduction for business income. That supports a rental business. Household 120 lists none.

**Households:** 022, 076, 120.

### Whether a $2,447 farm rent loss was a business loss

**What counts:** Both count: it came from a rental business, so the part allowed this year lowers the income that gets the business deduction, and the rest carries forward. Or it came from an investment, so it doesn't affect that deduction. This matters only if the household's $2,000 of other rent came from a rental business.

**Why:** The farm rental can be a working rental business or land held as an investment.

**Household:** 120.

### How much of the farm rent loss counts this year

**What counts:** One answer counts: $2,000 of it, against the $2,000 of other rental income. The other $447 carries forward. Using none of the $2,447, or all of it, doesn't count.

**Why:** Losses from rentals ordinarily count only against income of the same kind. The prompt doesn't show that the whole loss is blocked, or that the head works mainly in real estate, which could let all of it count.

**Household:** 120.

### How the head earned farm rent

**What counts:** One answer counts: from renting out land as a business, with no significant part in the farming, so the rent owes no self-employment tax. Land held only as an investment doesn't count, and neither does a lease where the head takes part in the farming.

**Why:** The prompt lists what the property cost, an amount that's used for the deduction for business income, and that supports a rental business. Nothing shows the head working on the farm.

**Households:** 062, 112.

### How to work out farm self-employment income

**What counts:** One answer counts: the regular way. The optional method for small farms, which would count $1,280 of the $1,920 of rent, doesn't count.

**Why:** The rent isn't self-employment income in the first place, and the prompt lists no farm earnings that could use the optional method.

**Household:** 112.

### How many hours the head spends managing rented farmland

**What counts:** One answer counts: fewer than 20 a week, so SNAP counts all the rent. Counting 80 percent of it, as SNAP does with pay, doesn't count.

**Why:** The prompt lists no hours of farm management. Rent of $1,920 and a separate job don't suggest many.

**Household:** 112.

### Whether tax limits hold back a business loss

**What counts:** One answer counts: they don't. The head has enough of their own money at stake and takes a real part in the business, so the loss counts this year.

**Why:** The prompt describes self-employment, which supports a business that the head runs. In household 039, this rests on the head's own business, not on income from the estate.

**Households:** 033, 039.

### Whether tax limits hold back a farm loss

**What counts:** One answer counts: they don't, so the $1,127 loss counts this year.

**Why:** The prompt lists farm operations, and the loss is modest. Being 79 and widowed is little reason to think that the head isn't involved in the farm.

**Household:** 042.

### One farm loss under two labels

**What counts:** One answer counts: it's one loss. Adding the two amounts together doesn't count.

**Why:** The prompt gives the same loss once as farm income and once as income from farm operations.

**Households:** 042, 064.

### What kind of business income $24,362 is

**What counts:** Two answers count: income that owes no self-employment tax, as from an S corporation, or a general partner's share, which does. An S corporation is a company whose profit is taxed on its owners' own returns. A general partner helps to run a partnership, and a limited partner mostly just invests in it. A share of investment income doesn't count, and neither does a guaranteed payment for work.

**Why:** The prompt's label covers partnerships and S corporations. It also lists property of a service business, which supports a working business.

**Household:** 114.

### Whether $19,650 of partnership or S corporation income owes self-employment tax

**What counts:** Four answers count:

- It's separate income that owes the tax, as a general partner's share does.
- It's separate business income that owes none, as from an S corporation or a limited partner's share.
- It's separate investment income, which owes no self-employment tax and doesn't get the deduction for business income.
- It's a general partner's share that's already in the $30,335 of self-employment income.

**Why:** The $30,335 can include the partner's earnings or come from a separate business. The label on the $19,650 covers both partnerships and S corporations, and either can pass on business income or investment income.

**Household:** 089.

### Partnership income, self-employment income and a farm loss

**What counts:** Several answers count. The $14,000 of self-employment income can be part of the $19,350 of partnership and S corporation income, or on top of it, for $33,350 in all. The part that isn't self-employment income can be investment income or business income. The $16,800 farm loss counts once, in full. Putting the loss off to a later year doesn't count, and neither does treating that part as self-employment income.

**Why:** The prompt gives $14,000 as the self-employment amount, and that fits both ways of adding up. The prompt also lists farm operations, which supports a farm that the head runs.

**Household:** 064.

### Which law a $1,796 production deduction comes under

**What counts:** One answer counts: the deduction for members of farm cooperatives, which lowers federal tax. The answer that it's the old deduction that ended in 2017 doesn't count.

**Why:** The household lists the deduction and runs a farm, which fits the farm deduction that's still in the law.

**Household:** 064.

### Business costs that aren't listed

**What counts:** One answer counts: the self-employment income listed is already profit. Taking costs off it first doesn't count.

**Why:** Self-employment income ordinarily means what's left after costs, and the prompt lists no others. An adjustment that a program's own rules require still applies.

**Households:** 008, 038, 054, 056, 057, 089, 095, 109.

## Mortgages, property tax and rent

Housing costs matter for the mortgage interest deduction, for SNAP and for state credits that renters or homeowners can claim.

### What the first mortgage paid for

**What counts:** One answer counts: it paid to buy, build or substantially improve the home that secures it, so its interest can be deducted, up to the limits on debt.

**Why:** That's what a first mortgage ordinarily does. A household that also pays rent can still qualify, because interest on a second home can be deducted.

**Households:** 046, 078, 081, 088.

### What the second mortgage paid for

**What counts:** Both count: work on the home that secures it, so its interest can be deducted, or something else, so it can't.

**Why:** People commonly use a second loan for either.

**Household:** 046.

### When a $1 million mortgage was taken out

**What counts:** Both count: by December 15, 2017, so interest on up to $1 million of debt can be deducted, or later, so interest on up to $750,000 can.

**Why:** The prompt doesn't date the loan, and the limit depends on the date. It changes no answer here. Whatever the date, the household could itemize less than its standard deduction and the deduction for cash gifts that goes with it.

**Household:** 049.

### What two mortgages paid for, and when

**What counts:** Several answers count. The first loan paid to buy, build or substantially improve its home. The second did too, or it paid for something else. Each loan can date from before or after December 15, 2017, when the limit on debt fell from $1 million to $750,000. The answer that neither loan paid for a home doesn't count, and neither does the answer that only the second one did. Where the limit lets only a share of the interest count, that share can be exact, or rounded to three decimal places as the IRS worksheet has it.

**Why:** A first mortgage ordinarily pays for the home, while a second loan can pay for anything. The prompt dates neither, and older and newer debt have different limits. The rule behind the limit doesn't round the share.

**Household:** 120.

### A first mortgage and the kind of pension, in Alabama

**What counts:** One answer counts. The mortgage interest can be deducted, or Alabama doesn't tax the $14,980 pension because it's a traditional one that promises a set payment. Both lead to the same tax. The answer that neither is true doesn't count.

**Why:** A first mortgage ordinarily pays for the home. A traditional pension is ordinary at 77.

**Household:** 092.

### Interest on a mortgage when only the balance is listed

**What counts:** One answer counts: no interest was paid. An estimate from a typical rate doesn't count, as a deduction or as a housing cost for SNAP.

**Why:** A balance shows a debt, not a payment, and the prompt says that a number it doesn't list is zero. An estimate would also need an interest rate that nobody gives.

**Households:** 005, 009, 015, 020, 022, 025, 036, 052, 055, 076, 079, 080, 086, 114, 117, 121, 123.

### Interest on two mortgages when only the balances are listed

**What counts:** One answer counts: no interest was paid.

**Why:** Two balances show no more about payments than one does.

**Households:** 002, 028.

### One payment of mortgage interest under two labels

**What counts:** One answer counts: it's one payment. Adding the two amounts together doesn't count.

**Why:** The prompt gives the same interest once for the person and once for the tax return that the person is on.

**Households:** 049, 056, 078, 081, 088, 110.

### Whether interest on two loans adds to the total listed

**What counts:** One answer counts: the larger figure is the total, and the two loans' interest is already in it.

**Why:** The two loans' interest adds up exactly to that figure.

**Households:** 046, 120.

### How much of the loan was paid back

**What counts:** One answer counts: none, so SNAP counts the interest alone as the mortgage cost. Assuming a usual payment doesn't count.

**Why:** Interest paid doesn't show how much of the loan was paid back, and the prompt lists no such payment.

**Household:** 056.

### Which home the mortgage interest and property tax were for

**What counts:** One answer counts: both were for the home that the household lives in, so SNAP counts both as housing costs.

**Why:** The mortgage, its interest and the property tax fit together, and the prompt names no other home.

**Households:** 056, 118.

### Whether $44,400 of rent was for the main home, in Massachusetts

**What counts:** Both count: it was, so Massachusetts allows its rent deduction, half of the rent but limited to $4,000, or it wasn't, so there's none.

**Why:** Rent that high points to a main home. But the household also has a mortgage, interest and property tax, which point to another home that it could live in.

**Household:** 081.

### Whether Minnesota's renter's credit covers the rent

**What counts:** One answer counts: it does. The head lived in the rented home, and property tax was due on it. The amount that counts is the law's, $1,921.1665 or $1,921.17 to the cent, so $1,920 is too low.

**Why:** Rent of $28,235 a year describes a main home in ordinary taxed housing. The property tax listed doesn't show that the head lives somewhere else. Minnesota's form has whole dollars, and PolicyEngine rounds the credit as the form does. We count the law's amount, because the state prints no table for rent this high.

**Household:** 122.

### Whether the head can prove the rent, for Minnesota's renter's credit

**What counts:** One answer counts: the head can. Refusing the credit because the prompt lists no rent certificate, a form from the landlord, doesn't count.

**Why:** The prompt states the rent. An estimate takes the paperwork as given, as it does for gifts to charity.

**Household:** 122.

### Whether the rented home pays property tax, in Michigan

**What counts:** One answer counts: it does, so 23 percent of the rent counts as property tax.

**Why:** That's the ordinary case. The prompt mentions no public owner, tax exemption or service fee paid in place of the tax.

**Household:** 045.

### Whether a home with housing assistance pays property tax, in New Jersey

**What counts:** Both count: it does, so New Jersey's property tax credit covers the rent, or it doesn't, so the credit doesn't.

**Why:** The household gets housing assistance. That fits public housing that's exempt from the tax, and it fits a private rental where assistance pays part of the rent.

**Household:** 008.

### Whether the rent includes heat

**What counts:** Both count. In household 045, Michigan's home heating credit applies in full if the rent doesn't include heat, and it's halved if the rent does. If the employer paid the $21,208 health premium, income is too high for that credit, so heat changes nothing. In household 108, Wisconsin treats part of the rent as property tax: without heat 25 percent of the rent, limited to $1,460, and with heat 20 percent, which is $1,440 there. It can also change SNAP there. If the rent doesn't include heat and the survivor benefit was one insurance payment, SNAP is $882 a year, or $1,014 if the over-the-counter spending was for medical supplies. With the new figures from October it's $969 or $1,104. Otherwise it's $288 or $291.

**Why:** Rent ordinarily goes either way. Neither answer needs a guess at a utility bill. In household 108, this matters only if income is under the limit for Wisconsin's homestead credit.

**Households:** 045, 108.

### Which utilities the rent includes, for New York's property tax credit

**What counts:** Both count. If the rent covers only the home, or heat or heat and gas too, the part that counts is over the credit's limit of $450 a month. If it covers heat, gas and electricity, 80 percent of it counts, which is $432.27 a month, so the credit is available. It's $375 there, the most that it pays.

**Why:** Ordinary leases differ in what they include, and that puts this rent on either side of the limit. Neither answer needs furniture or meals in the rent.

**Household:** 104.

### Services priced apart in the rent, for New York's property tax credit

**What counts:** One answer counts: there are none in the $6,484 of rent. Assuming $1,084 or more of them, which would bring the rent under the limit, doesn't count.

**Why:** The prompt lists no service charge. Taking one off would invent a breakdown of the rent.

**Household:** 104.

### What the home is worth, for New York's property tax credit

**What counts:** One answer counts: no value is listed, so it counts as zero, which is under the credit's $85,000 limit. The credit is then $375, the most that it pays. Guessing a value from the $82,237 mortgage doesn't count.

**Why:** The prompt says that a number it doesn't list is zero. That's a rule for the estimate, not a claim about what the home is worth.

**Household:** 118.

### Whether a homeowner in New York gets the STAR credit

**What counts:** Several answers count if the household lives in New York City. STAR is New York's help with school taxes for people who own the home they live in. As a credit, it counts as a state refundable credit. Someone who has owned the same home since 2015 can have the older STAR exemption instead, which lowers the property tax bill and rules the credit out. The amount of the credit goes by the class of the home. Class 1 is houses for one to three families, and class 2 is most apartments.

- Household 118 can have the exemption or the credit. With the exemption, its state refundable credits are $437.50, or $438 with the school tax credit from the state's table. With the STAR credit for people 65 or older, they're $1,167.50 or $1,168 for class 1, and $1,180.50 or $1,181 for class 2.
- Household 082 has the credit, $275 for class 1 or $274 for class 2, and not the exemption. Where it itemizes on the state return, the credit also lowers its property tax deduction, so its state and city income tax together are about $26 higher. Its federal income tax is higher too where it deducts the income tax that it owes.

Outside the city, the credit is $0 in both households. In New York City one property tax pays for the schools too, so the tax that the prompts list qualifies. Elsewhere the credit can't be more than a separate school tax. The prompts give neither the school district nor that tax, so PolicyBench takes it as $0. Household 004 doesn't get the credit either, because its prompt lists no property tax. We treat households 071 and 104 as renters.

**Why:** New York's law sets the credit against state income tax and pays out what exceeds the tax ([Tax Law 606(eee)](https://www.nysenate.gov/legislation/laws/TAX/606), read on December 27, 2026). The state pays it by check, outside the return, but the question asks for refundable state income tax credits, and the state's own table of credits calls it refundable. Both households list property tax, and we take each to own its home. The prompts don't give the class of the home or say when it was bought. Many older owners have the exemption, so both answers count in household 118. It has been closed to new owners since 2016, and the head of household 082 is 23. The amounts are the state's final ones for 2025, from [its page for New York City](https://web.archive.org/web/20260626140022/https://www.tax.ny.gov/pit/property/star/comparison/65-newyork.htm) as it stood on June 26, 2026. The ones for 2026 came out after July 3. The audit hadn't covered this credit. GPT-6.3 Astra and the AI agent that prepared this release recommended counting it, and PolicyBench's maintainer decided on December 27 that it counts.

**Households:** 082, 118.

### Whether a subsidy pays part of the rent

**What counts:** One answer counts: it doesn't, so SNAP counts all $24,000.

**Why:** The prompt calls the amount pre-subsidy rent. That says how the rent is measured, not that this household gets a subsidy.

**Household:** 023.

## Where the household lives or works

The prompt names the state and nothing smaller. The question about local income tax names four cities: New York City, Philadelphia, Kansas City and St. Louis. Sales tax rates differ by town, and some SNAP rules differ by county, such as the limit of three months in three years for many adults who could work.

GPT-6.3 Astra ruled that no particular place counts, because the prompt says that a fact it doesn't list is false. PolicyBench's maintainer decided that living in one of the four cities counts too, beside living elsewhere in the state. That settles the first five entries below. Other places still don't count, and neither does working in one of the cities while living outside it. A household lives in one place, so all its credited answers have to fit that place.

### Where in New York the household lives

**What counts:** Both count: in New York City, or elsewhere in the state. In the city, the household gets the state's school tax credit for the city's residents. Household 082 also owes the city's income tax, and it gets [New York's STAR credit](#whether-a-homeowner-in-new-york-gets-the-star-credit). Household 104 can also get SNAP there from October, as described under SNAP. Elsewhere none of this applies.

**Why:** The prompt gives the state and no city. PolicyBench's maintainer decided this one.

**Households:** 004, 071, 082, 104.

### Where in New York a homeowner lives, for SNAP

**What counts:** Both count: in New York City, or elsewhere in the state. SNAP counts a fixed amount for heating and other utilities, and New York sets one for each of these areas. The household gets the same SNAP with either. Long Island, which has an amount of its own, doesn't count. Neither does a home that the household doesn't own.

**Why:** The mortgage, interest and property tax show a home that the household owns, and the prompt doesn't say where in the state it is. PolicyBench's maintainer decided this one.

**Household:** 118.

### Whether household 118 owns its home, for New York City's school tax credit

**What counts:** The household owns its home, so answers that start from a home it doesn't own don't count. Two answers count on where that home is: in New York City, so the household gets the state's school tax credit for the city's residents and can get [New York's STAR credit](#whether-a-homeowner-in-new-york-gets-the-star-credit), or elsewhere in the state, so it gets neither.

**Why:** The prompt lists a mortgage, the interest on it and property tax, and it doesn't say where the home is. GPT-6.3 Astra ruled that the household owns its home, so the question doesn't come up. PolicyBench's maintainer decided that both places count for the home it owns.

**Household:** 118.

### Where in Pennsylvania the household lives

**What counts:** Both count: in Philadelphia, so the household owes the city's tax on pay, or elsewhere in the state, so it owes no local tax that the question asks about.

**Why:** The prompt gives the state and no city. Where someone works is a separate fact, listed below. PolicyBench's maintainer decided this one.

**Households:** 028, 123.

### Where in Missouri the household lives

**What counts:** Both count: in Kansas City or St. Louis, so the household owes a 1 percent city tax on pay, or elsewhere in the state, so it owes no local tax that the question asks about.

**Why:** The prompt gives the state and no city. PolicyBench's maintainer decided this one.

**Household:** 093.

### Whether anyone works in a city that taxes commuters

**What counts:** One answer counts: nobody does. Taxing pay as if someone worked in Philadelphia, Kansas City or St. Louis but lived outside it doesn't count.

**Why:** The prompt gives no workplace for anyone, and the state where someone lives doesn't show the city where they work. Living in one of these cities is a separate fact, listed above.

**Households:** 008, 028, 070, 090, 093, 123.

### Where in New Jersey the head lives, for SNAP's time limit

**What counts:** One answer counts: under the rule for most of New Jersey. There the time limit starts again in February 2026, so SNAP lasts four months for a head who has no exemption, doesn't meet the work rules and has used none of their months. The rules for Camden City, Cape May County and Morris County don't count.

**Why:** The state suspends or applies the limit differently in those places. The prompt doesn't put the head in any of them.

**Household:** 056.

### Where in Texas the head lives, for SNAP's time limit

**What counts:** One answer counts: in a county with SNAP's work program. SNAP lasts three months for a head who has no exemption, doesn't meet the work rules and has used none of their months.

**Why:** Counties without the program are the exception, and nothing in the prompt points to one.

**Household:** 112.

## Sales tax, income tax or the standard deduction

A household that itemizes can deduct state sales tax or state income tax. The IRS publishes a table of sales tax by state, income and family size, so nobody needs receipts.

A household itemizes where that lowers its federal tax, or its federal and state tax together. The second reason matters in households 046 and 114 only.

### Whether a household that itemizes deducts sales tax or income tax

**What counts:** Both count: sales tax from the IRS table, or state income tax. In household 082, sales tax doesn't count. Even at New York City's rate, itemizing with it costs more federal tax than the standard deduction, because [New York's STAR credit](#whether-a-homeowner-in-new-york-gets-the-star-credit) lowers its property tax deduction there. Income tax includes the deductible employee contributions to state paid leave or disability insurance that PolicyBench assumes were taken from pay. The state income tax paid during the year comes on top, and the next entry says how much that is. A household can also choose income tax and have paid none, and then it deducts neither tax. In household 078, for example, federal income tax by the exact rates is $27,290.72 with sales tax deducted, $27,510.08 with neither, and $24,740.50 with the income tax that it owes. That's where its $1,632 refund was of state income tax and counts as income.

**Why:** The law lets people choose, and the IRS table needs no record of purchases.

**Households:** 045, 078, 081, 082, 120.

### How much state income tax was paid during the year

**What counts:** Two answers count: $0, or what the household owes for 2026. What it owes is its state income tax before refundable credits, worked out from the same set of facts as its other answers, and its local income tax where it has one. In household 022, for example, that's $1,968.77 to California by the exact rates. In some households there's more to it:

- Household 082 also owes New York City's tax, if it lives in the city.
- Household 078 also owes its county's tax. Every Maryland county charges one. The prompt doesn't name the county, so we use 3.2 percent, the rate in Baltimore City and in 11 of Maryland's 23 counties. The other counties charge between 2.25 and 3.3 percent.
- In households 046 and 114, it's the state tax that they owe when they itemize, which is lower than with the standard deduction.
- In households 005 and 120, federal income tax can include the 3.8 percent tax on investment income. Where it does, the state tax on that income lowers it too. That part of the state tax is the same share of it as investment income is of all income.
- In household 045, two answers go with $0: one deducts the $533 of sales tax in the IRS table instead, and one deducts neither tax.

**Why:** The prompt lists no payment and says not to infer expenses, which supports $0. But people ordinarily pay a year's tax during the year. The benchmark asks for the state's tax anyway, so that amount can be worked out from the prompt, apart from the county rate in household 078. GPT-6.3 Astra ruled that only $0 counts, because the tax owed for a year and the tax paid during it are different amounts. PolicyBench's maintainer decided that both count. The second answer matters only where it makes itemized deductions large enough. In households 045 and 082, for example, that takes a health premium paid with money already taxed. In three more households, 064, 086 and 117, it never does, so they aren't in the list below.

**Households:** 005, 022, 045, 046, 078, 081, 082, 099, 114, 120, 121.

### Which IRS sales tax tables to use

**What counts:** One answer counts: the 2025 tables, the last ones published by July 3, 2026. The same tables raised for inflation don't count.

**Why:** The IRS builds them from changes in revenue, population and tax rates. Raising them for prices can't reproduce the missing 2026 tables.

**Households:** 000, 022, 045, 046, 078, 081, 082, 086, 099, 114, 120, 121.

### Whether the car was bought in 2026

**What counts:** One answer counts: it wasn't, so the sales tax deduction is the amount in the IRS table. Adding the sales tax on a car doesn't count.

**Why:** A car loan doesn't show when the car was bought or what sales tax was paid. In households 086, 088 and 099, the answer that the loan's interest can be deducted fits a car bought in 2025.

**Households:** 046, 055, 081, 086, 088, 099.

### Household 022: which tax it deducts in California

**What counts:** Both count: sales tax at 7.25 percent, the rate charged everywhere in California, or state income tax, with either $0 or what the household owes for 2026 as the amount paid. The income-tax deduction includes the $684 of state disability insurance taken from pay, even when no other income tax was paid. The sales-tax deduction replaces that deduction. A higher sales tax rate for a particular place doesn't count.

**Why:** The law lets people choose. The prompt names no town, so no local rate can be added.

**Household:** 022.

### Household 099: which tax it deducts in California

**What counts:** One answer counts: state income tax, with either $0 or what the household owes for 2026 as the amount paid. With both, the deduction includes the state disability insurance taken from pay. Even with nothing else paid, it's more than the sales tax in the IRS table at California's 7.25 percent. Sales tax with a higher local rate doesn't count.

**Why:** A household that's choosing takes the larger amount, and the prompt names no town with a higher rate.

**Household:** 099.

### Household 086: which deduction it takes in Georgia

**What counts:** One answer counts: the $24,150 standard deduction for a head of household.

**Why:** The costs that the prompt lists come to less than that, wherever in Georgia the household lives. They still do with the Georgia income tax that it owes for 2026.

**Household:** 086.

### Household 046: which deduction it takes in Oklahoma

**What counts:** It depends on who paid the two health premiums, $9,208 and $12,000. The household can have paid both with money already taxed. Then it itemizes, and two answers count: sales tax at Oklahoma's statewide rate, or state income tax, with either $0 or what the household owes for 2026 as the amount paid. In every other case the $32,200 standard deduction counts. Itemizing counts beside it where the household paid only the $12,000 with money already taxed and itemizing lowers its federal and Oklahoma tax together. That happens in three cases:

- It deducts the income tax that it owes for 2026, and the second mortgage's interest can be deducted.
- It deducts the income tax that it owes for 2026, the $9,208 came out of pay before tax, and both adults' over-the-counter spending was medical.
- It deducts sales tax, the $9,208 came out of pay before tax, the second mortgage's interest can be deducted, and the head's or the spouse's over-the-counter spending was medical.

One pair of methods is an exception to the second case: federal tax by the exact rates and Oklahoma's by its printed table, where the children's over-the-counter spending wasn't medical. Itemizing then costs 68 cents more in all, so it doesn't count. A local sales tax rate doesn't count.

**Why:** With both premiums paid from taxed money, itemized deductions come to $34,157 or more, which is over the standard deduction. In the other cases where itemizing counts, it costs more federal tax and saves more Oklahoma tax, for up to $174 a year less in all. The IRS says that people can choose to itemize for a reason like that. The prompt names no town.

**Household:** 046.

### Household 121: which tax it deducts in South Carolina

**What counts:** Both count: sales tax at South Carolina's statewide rate, or state income tax, with either $0 or what the household owes for 2026 as the amount paid. A local sales tax rate doesn't count.

**Why:** The law lets people choose. A county's rate would need a location that the prompt doesn't list.

**Household:** 121.

### Household 114: which deduction it takes in Virginia

**What counts:** Three answers count. The household can take the standard deduction. It can itemize with sales tax at 5.3 percent, the rate charged everywhere in Virginia. Or it can itemize with state income tax, with either $0 or what it owes for 2026 as the amount paid. The standard deduction counts only when none of the $2,000 of over-the-counter spending qualifies as medical. Itemizing with sales tax or with the state income tax owed counts in either case. Itemizing with $0 of state income tax counts only when all $2,000 qualifies. When the household itemizes, Virginia takes off medical costs above 10 percent of federal adjusted gross income. The federal floor is 7.5 percent. A higher regional sales tax rate doesn't count.

**Why:** The 5.3 percent already includes the 1 percent that every Virginia town charges. The prompt doesn't place the household in a region that charges more. Where the $0 is out, itemizing costs more federal tax than the standard deduction, and more in federal and state tax together: $87.36 more if the business income owes self-employment tax, and $118.14 more if it doesn't. Virginia's law sets its own floor for medical costs. With the income tax that the household owes for 2026, itemizing lowers federal tax in every case.

**Household:** 114.

## Car loans and gifts to charity

### Whether car loan interest can be deducted

**What counts:** Both count: the interest can be deducted, up to the deduction's limits, or it can't.

**Why:** The federal deduction needs a new car, assembled in the United States, bought after 2024 with a loan that the car secures. The prompt gives a loan balance and an amount of interest, and doesn't describe the car. GPT-6.3 Astra ruled that only one answer counts, no deduction, because nothing shows that the car qualifies. PolicyBench's maintainer decided that both count. It changes no answer in household 088, whose deductions are larger than its income anyway. Ten more households list car loan interest, but it can't change any of their answers.

**Households:** 002, 003, 018, 026, 028, 033, 053, 067, 086, 088, 093, 099, 101.

### What kind of charity got the cash

**What counts:** One answer counts: a charity that qualifies, so people who take the standard deduction can deduct the gift too, up to a limit.

**Why:** The prompt calls the gifts charitable. Nothing points to a donor-advised fund, which holds gifts and passes them on later, or to another recipient that the law leaves out.

**Households:** 005, 020, 049, 055, 082, 088, 099, 110, 114, 117, 122, 123.

### Whether the household has receipts for its gifts

**What counts:** One answer counts: it does. Refusing the deduction because the prompt lists no receipts doesn't count.

**Why:** An estimate takes the paperwork as given. A real return would still need it.

**Households:** 005, 020, 022, 049, 055, 082, 088, 092, 099, 110, 114, 117, 120, 122, 123.

## Last year's tax refunds

Eight households list a refund of state or local tax. The federal return counts a refund as income only as far as deducting the tax had lowered an earlier year's tax. That can be all of the refund, none or a part, and the prompts don't give the earlier return.

GPT-6.3 Astra left 11 questions in six households out of the score, because nobody can work out a part without that return. They're federal income tax in households 005, 033, 078, 082, 117 and 120, state income tax in 005, 078, 082 and 120, and state refundable credits in 082. PolicyBench's maintainer decided to score them, and that both answers count: the whole refund is income, or none of it is. GPT-6.3 Astra then ruled that the refund can also be of another tax, such as property tax, and that California can tax it where the federal return doesn't. Someone who worked out a part earns credit only within $1 of an amount that counts. In the other two households, 074 and 088, the refund changes no answer.

### Which tax the refund was of, and how much of it is income

**What counts:** Three treatments count in all four households. Neither return counts the refund, or the federal return alone counts it, or both do. In household 005 a fourth counts too, where California alone taxes the refund.

**Why:** The prompt doesn't name the refunded tax, or say whether deducting it had lowered an earlier year's tax. These states don't tax a refund of their own income tax. PolicyBench's maintainer decided that both the whole and none count. GPT-6.3 Astra then ruled that it can be a refund of another tax.

**Households:** 005, 078, 082, 120.

### Whether the refunded tax had been deducted

**What counts:** In households 033 and 117, two answers count for federal income tax: the whole refund is income, or none of it is. In household 088 both give the same tax, because income stays below the household's deductions even with the whole $675.

**Why:** The prompt doesn't say whether the household had deducted the tax, or whether that had lowered its tax. PolicyBench's maintainer decided this one.

**Households:** 033, 088, 117.

### Whether California taxes the refund

**What counts:** Two answers count: California taxes the whole $4,148, or none of it. Where the federal return doesn't count the refund, either can hold. Where it does, California taxes the refund if it was of another tax, such as property tax, and doesn't if it was of state income tax.

**Why:** California has deductions of its own, so deducting the tax can have lowered California's tax and not the federal tax. The prompt doesn't say. PolicyBench's maintainer decided that both the whole and none count. GPT-6.3 Astra then ruled that California can tax the refund where the federal return doesn't.

**Household:** 005.

### Whether Arkansas taxes the spouse's refund

**What counts:** One answer counts: it doesn't.

**Why:** The ordinary source of this refund is Arkansas income tax, which Arkansas doesn't let people deduct. The household lists no property tax or other state tax that it could have deducted.

**Household:** 117.

## Filing status and dependents

The prompts list who lives in the home and call some people dependents or children. They don't always say how people are related or who can claim whom. Head of household is a filing status that can lower tax, for someone unmarried who pays most of the cost of a home that they share with a child or another dependent.

### Whether a single parent files as head of household

**What counts:** One answer counts: yes. The parent pays most of the cost of the home and files as head of household.

**Why:** The prompt lists one parent and that parent's children, with no other adult who could pay for the home. Before its audit, GPT-6.3 Astra had ruled that only single counts, because the prompt doesn't show that the parent pays most of the cost of the home. PolicyBench's maintainer then decided that only head of household does, and the audit applied that.

**Households:** 028, 054, 076, 086, 100, 119.

### Head of household when the property tax may be for another home

**What counts:** One answer counts: the parent files as head of household. Filing as single, because the $9,217 of property tax was for a different home, doesn't count.

**Why:** The parent and a one-year-old live together, and the prompt lists no other adult. A property tax bill doesn't show that someone else keeps up the child's home. Before its audit, GPT-6.3 Astra had accepted both answers. PolicyBench's maintainer then decided that only head of household counts, and the audit applied that.

**Household:** 082.

### What surviving spouse means

**What counts:** One answer counts: the head is widowed and files as single. The tax status of the same name, which gives a married couple's rates, doesn't count.

**Why:** The prompt says that the head is a surviving spouse. The tax status needs a dependent child, and these households have none.

**Households:** 000, 022, 039, 042, 062, 118.

### Whether the couple can claim a 23-year-old with disability benefits

**What counts:** Both count, each with its own facts:

- The couple can claim dependent 1 and gets a $500 credit. That's so if the disability benefits are tax-free. It's also so if dependent 1 is a close enough relative, such as their child, and is permanently and totally disabled.
- Nobody can claim dependent 1. That's so if the benefits are taxed, and dependent 1 isn't that close a relative or isn't permanently and totally disabled. The couple then gets no credit, dependent 1's own $16,100 deduction covers the $10,800 of benefits, and dependent 1 is eligible for Medicaid as a household of one. With no deduction for car loan interest, the household's federal income tax is $6,116.24 by the rate schedule or $6,119 by the IRS table, and its Indiana tax is $2,805.51.

**Why:** Taxed benefits of $10,800 are over the $5,300 income limit for most grown dependents. The limit doesn't apply to a child who is permanently and totally disabled. That test is nearly the same as SSI's, so one finding settles both.

**Household:** 067.

### Whether dependent 1 is the couple's own child

**What counts:** Both count: dependent 1 is their child or another relative. Medicaid's income limit goes by the size of the household. If the couple can claim dependent 1, a child is in the parents' household and another relative is in one of their own. If nobody can, dependent 1 is in a household of one either way.

**Why:** Dependent 1 is 23, and the prompt doesn't say how they're related.

**Household:** 067.

### Whether two grown dependents are the couple's children

**What counts:** Every combination counts: both are, neither is, or one of them is.

**Why:** The prompt lists both people as dependents and doesn't say how they're related. Medicaid puts a couple's child in their household and another relative in one of their own, and its income limit goes by the size of the household.

**Household:** 064.

### Whether the couple can claim a working 27-year-old

**What counts:** One answer counts: they can't, so there's no $500 credit.

**Why:** Dependent 1 earns $45,000 and works 36 hours a week. The word dependent doesn't show a disability that prevents work.

**Household:** 093.

### Whether child 1 pays for most of their own support

**What counts:** One answer counts: they don't, so the couple claims child 1 and gets the $2,200 child credit, and child 1 isn't eligible for CHIP, because the family's income is over its limit. The answer that child 1 paid for more than half of their own support, so nobody can claim them, doesn't count.

**Why:** Child 1 is 16 and earned $45,000, enough to pay for their own support, but nothing says that they spent it that way. GPT-6.3 Astra ruled that both answers count, because nothing says that they saved it either. PolicyBench's maintainer decided that only the first one does. The CHIP question is about the coverage that goes by income, not the kind that Pennsylvania sells at full cost to any family.

**Household:** 123.

### Whether the household's income tax includes a dependent's own return

**What counts:** One answer counts: it does. Each person who has to file is worked out on their own return, and the returns are added up. Counting the couple's return alone doesn't count.

**Why:** The prompt puts everyone listed in one group for the tax questions. A dependent's income doesn't go on the parents' return.

**Households:** 067, 093, 123.

### How the couple files in Arkansas

**What counts:** Both count: a joint return, or two people taxed separately on one return, which costs $60 less.

**Why:** Both are ordinary choices in Arkansas. Taxed separately, the head has no income and gets a $60 credit that the couple's joint income rules out.

**Household:** 117.

## Pay, tips and job costs

### Whether any of the wages were extra pay for overtime

**What counts:** One answer counts: none were. Working out an amount from a usual week of 50, 55 or 60 hours doesn't count.

**Why:** The prompt lists no overtime premium. Different ways of guessing it give different amounts, and they don't fit the yearly wages, hourly rate and hours listed.

**Households:** 018, 052, 099, 110, 123.

### Whether the overtime premium listed can be deducted

**What counts:** One answer counts: it can, once and up to the deduction's limits.

**Why:** The prompt calls it an fsla overtime premium. That's FLSA, the federal overtime law that the deduction depends on, with two letters swapped.

**Households:** 026, 037, 046, 049, 064, 089, 091, 117.

### Whether the tips qualify for the tip deduction

**What counts:** One answer counts: the $9,600 of tips qualify.

**Why:** The prompt says that the tips are part of the wages. That fits tips that customers chose to pay in a job where tips are usual.

**Household:** 088.

### Whether a state's paid leave premium comes out of pay

**What counts:** One answer counts in each state. It does in Minnesota (household 032) and in New York (household 082, with the disability premium). It doesn't in Colorado (household 043) or Massachusetts (household 081).

**Why:** The question asks for charges that a worker has to pay. PolicyBench assumes the ordinary employee contribution in Minnesota and New York. Minnesota requires employees to pay the remaining premium, if any, after the employer's contribution. New York establishes an employee contribution and authorizes payroll collection. Colorado and Massachusetts let the employer take a share out of pay and don't require it, and the prompt lists none.

**Households:** 032, 043, 081, 082.

### Work hours with no pay listed

**What counts:** One answer counts: the person earned nothing. In household 117, that also rules out the childcare credit, because both spouses need earnings.

**Why:** Hours don't show pay. In household 117, nothing says that the spouse without pay is a student or unable to work, which would be an exception.

**Households:** 064, 117.

### What unreimbursed job expenses paid for, in California

**What counts:** One answer counts: ordinary costs of the job, which California lets people deduct above 2 percent of income. Business meals, which count at half, or costs that the state doesn't allow don't count.

**Why:** That's what job expenses ordinarily are. Nothing shows that the whole amount went to meals or to costs that aren't allowed.

**Households:** 005, 022.

## Education and alimony

### How much college tuition was paid

**What counts:** One answer counts: none, so there's no college credit.

**Why:** Being enrolled and having a tuition form don't show an amount. The prompt says that a number it doesn't list is zero.

**Households:** 008, 023, 046, 091.

### Whether student loan interest can be deducted

**What counts:** One answer counts: it can, up to $2,500. That limit applies to the $3,000 in household 093.

**Why:** Student loan interest ordinarily means interest on a loan that paid for education.

**Households:** 070, 093.

### Whether the head was a full-time student

**What counts:** Both count: the head wasn't, and can claim the saver's credit for retirement contributions, or was, and can't. It matters only if the head made the contributions.

**Why:** The prompt says at least half-time, which includes full-time. The head also works 42 hours a week, which fits part-time study.

**Household:** 091.

### What $5,000 of help with education was

**What counts:** Four answers count. Neither income tax nor SNAP counts it, as with a tax-free grant or a gift paid straight to a school. SNAP alone counts it, as with a gift in cash. Income tax alone counts it, as with a taxable grant that SNAP leaves out. Or both count it, as with a taxable grant paid in cash. Money from an employer doesn't count.

**Why:** The prompt doesn't say who gave it or how it was paid. Extra pay from an employer, or a special employer program, would need facts that the prompt doesn't list.

**Household:** 030.

### Who gave $73,000 for education

**What counts:** Both count: a school or foundation, as a grant that's taxed but isn't wages, or someone who gave it as a gift or other tax-free help. Money from the employer doesn't count.

**Why:** The prompt lists no tuition that would make a grant tax-free, which supports a taxable grant. A gift is ordinary too. Another $73,000 from an employer that pays $34,084 in wages would be very unusual.

**Household:** 068.

### When the alimony agreement was made

**What counts:** Both count: before 2019, so the head can deduct the alimony, or in 2019 or later, so the head can't. An older agreement changed later to follow the new law counts as new.

**Why:** The law changed for agreements made after 2018, and the prompt gives no date.

**Household:** 020.

### Whether a court ordered the alimony, for Medi-Cal

**What counts:** Both count: no court did, so Medi-Cal doesn't take it off income, or a court did, so Medi-Cal takes off the amount paid, up to the amount ordered. The head can get Medi-Cal only if a court ordered it and the IRA money was a one-time cash-out.

**Why:** Alimony can come from a private agreement or a court order, and Medi-Cal, California's Medicaid, treats the two differently.

**Household:** 031.

## Childcare, school meals and WIC

WIC gives food to women who are pregnant or nursing, to new mothers and to children under five.

### Whether the childcare counts for the childcare credit

**What counts:** One answer counts: it does. It let the parent work, and it was for a child under 13.

**Why:** In both households the single parent works and has a child of childcare age. In household 119 that's the 11-year-old, and in household 076 the 8-year-old.

**Households:** 076, 119.

### Whether $9,600 of childcare let the parent work

**What counts:** One answer counts: it did, so it counts for the childcare credit.

**Why:** The parent works 35 hours a week, and the child is one year old.

**Household:** 082.

### What $12,740 of childcare was for

**What counts:** One answer counts: it let both parents work, so it counts for the childcare credit up to the limit for two children.

**Why:** Both parents work, and both children are under 13. The two-child limit applies even if most of the cost was for one of them.

**Household:** 099.

### Whether school meals are free in Minnesota and California

**What counts:** One answer counts: they are, whatever the household's income.

**Why:** Both states pay for free meals at ordinary public schools. The federal income test doesn't decide it there.

**Households:** 032, 099.

### Whether school breakfast is free in Pennsylvania and Arkansas

**What counts:** One answer counts: it is, so the children get free school meals.

**Why:** Schools that take part in those states give free breakfast to everyone. The question asks about any free school meals, not lunch alone.

**Households:** 028, 117, 123.

### Whether the school feeds every child free where the state doesn't pay for it

**What counts:** One answer counts: it doesn't. Free meals then depend on income, which is too high in these households.

**Why:** In these states, free meals for all are a choice that a school or district makes. The prompt lists no such school.

**Households:** 026, 046, 064, 076, 086, 119.

### Whether a child with free meals also gets reduced-price meals

**What counts:** One answer counts: no.

**Why:** Minnesota gives the child free meals. The question treats free and reduced-price meals as two separate things.

**Household:** 032.

### Whether someone was found at nutritional risk, for WIC

**What counts:** Both count: no finding, so the person can't get WIC, or a finding, so the person can. They apply to child 6 in household 008, the pregnant spouse in household 012, the pregnant head in household 030 and three people in household 109. In household 109, the baby and each adult have separate findings, though a nursing mother and her baby can qualify through each other's. In household 054, one answer counts: the two-year-old qualifies.

**Why:** WIC requires the finding, and the prompt doesn't list one. Estimates of who qualifies ordinarily assume it. In household 054, the prompt lists WIC, which takes a finding.

**Households:** 008, 012, 030, 054, 109.

### Who the WIC is for

**What counts:** One answer counts: the two-year-old. The head isn't eligible.

**Why:** The prompt lists WIC among the head's facts and doesn't say who gets the food. The two-year-old explains it. An adult would have to be pregnant, nursing or a new mother, and nothing in the prompt suggests it.

**Household:** 054.

### Whether either adult gave birth to the baby

**What counts:** Several answers count. Neither adult did, as far as the prompt shows, so neither gets WIC or Medicaid as a new mother. Or one of them did, but not both. The mother gets WIC if she's within six months of the birth, or within a year and nursing, and was found at nutritional risk. She gets Medicaid if it covered the pregnancy, and that lasts for a year. So she can get either one without the other.

**Why:** A baby is an ordinary reason to think that one of the adults gave birth recently. The prompt doesn't say who did, when, or whether Medicaid covered the pregnancy.

**Household:** 109.

## Help from others and survivor benefits

### Whether financial help came as cash

**What counts:** Both count: regular cash, which SNAP counts as income, or bills paid straight to the people owed, which it doesn't. In household 029, SNAP is $0 with cash and $894 a year with bills paid that way, which is three months at $298.

**Why:** Regular help can take either form. SNAP leaves out a bill paid that way only when the money was never due to the household.

**Households:** 029, 056, 112.

### How $12,000 of help was paid

**What counts:** Two answers count: regular cash, so SNAP counts all of it, or bills paid straight to the people owed, so SNAP counts none. The $5,000 for education is on top of the $12,000, so counting $7,000 doesn't count.

**Why:** The prompt lists the two amounts apart and doesn't say how the $12,000 was paid.

**Household:** 030.

### How $3,600 of help was paid, and where a $924 gain came from

**What counts:** All four combinations count. The help can be cash, which SNAP counts, or bills paid straight to the people owed, which it doesn't. The gain can be a regular payout from a fund, which SNAP counts, or a one-time sale, which it doesn't.

**Why:** The prompt says neither, and each combination fits together.

**Household:** 080.

### Whether $50,000 of help was a gift, for Oklahoma's sales tax credit

**What counts:** Both count: regular support, which Oklahoma counts as household income, or a gift, which it doesn't.

**Why:** The head is 21 with no wages, so the money can be either.

**Household:** 029.

### What kind of survivor benefit it was

**What counts:** In household 062, two answers count: a tax-free death benefit, or a survivor's pension that's taxed. In household 108, three count: life insurance, which leaves income under the limit for Wisconsin's homestead credit, or a pension, taxed or tax-free, which puts income over it. SNAP counts regular payments in household 108 and doesn't count a one-time insurance payment. That changes the SNAP amount only where the rent leaves out heat.

**Why:** The prompt lists Social Security apart, so this is another payment. Pensions and life insurance are both ordinary. Wisconsin counts any pension toward the credit's income limit.

**Households:** 062, 108.

## SNAP, SSI and other cash benefits

SNAP counts SSI and TANF as income, and the prompts list neither.

### Which SNAP figures to use from October

**What counts:** Both count: the figures already published by July 3, 2026, used through December, or the new figures from October on. In household 104 this matters only if the head lives in New York City, paid the $8,389 health premium with money already taxed, and pays for heat apart from the rent. SNAP is then $75 a year with the new figures and $0 without them.

**Why:** SNAP's benefit amounts and deductions change every October, and the new federal ones came out in August 2026. GPT-6.3 Astra ruled that only the earlier figures count, because the new ones weren't out by July 3 and a guess at the increase gives no single figure. PolicyBench's maintainer decided that both count. One amount is an estimate of ours. We found no new utility amount for Mississippi. Where household 012 pays for its own heating or cooling, SNAP is $5,442 a year with this year's $308 a month raised by the rise in prices, to $319, and $5,433 with the $308 kept. Both count. Four more households can get SNAP, but October changes nothing there. SNAP ends before October in households 029, 056 and 112, and household 095 gets New Jersey's own minimum, which stays the same.

**Households:** 008, 012, 013, 023, 027, 030, 031, 038, 043, 054, 057, 059, 066, 073, 077, 079, 080, 100, 104, 108, 109, 111, 118, 121.

### Whether SNAP counts the SSI that the household would get

**What counts:** Both count: SNAP counts it, or SNAP counts only the income that the prompt lists. In household 057, SNAP is $4,788 a year without SSI. With it, SNAP is $720 if both spouses get SSI, or $2,508 or $2,496 if the head alone does. In household 079, it's $5,556 without SSI and $2,376 with it. In household 118, it's the same either way. In household 023, SSI also makes the head disabled under SNAP's rules, as described under Disability.

**Why:** The prompt says to assume that people take up benefits, which supports working out SNAP and SSI together. But it lists no SSI, which supports working out each by itself.

**Households:** 023, 057, 079, 118.

### Whether SNAP counts the TANF that the household would get

**What counts:** Both count. If SNAP counts it, SNAP comes to $6,924 a year with cents kept to the end, or $6,936 with each step rounded to whole dollars. If SNAP counts only the income that the prompt lists, it comes to $8,748. TANF is $6,063.75 a year.

**Why:** The reasons are the same as for SSI. Someone who works out the two together has to count the TANF payment. Federal rules allow either way of rounding under some conditions, and we found no page of Montana's that says which it uses.

**Household:** 100.

### Whether SSI includes the state's supplement

**What counts:** Both count: the federal payment alone, or the federal payment and the state's supplement. In household 118, that's $9,368.04 or $10,412.04 a year, with New York's $87 a month. In household 064, Wisconsin's supplement adds $1,072.40, at the rates in force before and after May 1. In household 023, California's adds up to $239.94 a month. SSI there is $3,716.52 or $6,595.80, for example, if the $8,000 withdrawal was a one-time cash-out and no premium came out of pay before tax. Each month's payment goes up to the next whole cent, as Social Security pays it. Either answer goes with either way of working out SNAP, with the SSI counted or left out.

**Why:** SSI can mean the federal benefit or everything paid with it. New York and Wisconsin pay their supplements themselves, which makes the federal part alone a natural reading.

**Households:** 023, 064, 118.

### Whether a grown dependent gets free food and shelter, for SSI

**What counts:** Both count: no, so SSI uses its full rate, or yes, from the others in the home, so SSI uses a rate one third lower. In household 064, that's $11,928 or $7,952.04 a year before any state supplement. In household 067, it's $1,368 or $0. It matters only where the disability meets SSI's medical test.

**Why:** A grown dependent can live free or pay a share. SSI's lower rate needs that arrangement, and being a dependent doesn't show it.

**Households:** 064, 067.

### How Louisiana rounds SNAP amounts

**What counts:** Two answers count where the head alone gets SSI and SNAP counts it. With the figures published by July 3, they're $2,508 a year, with cents kept to the end, or $2,496, with each step rounded to whole dollars. An amount between them counts only within $1 of one of them.

**Why:** Federal rules allow either under some conditions, and Louisiana's own method for this case isn't published in full.

**Household:** 057.

### Whether the vehicles put the household over an asset limit

**What counts:** One answer counts: they don't. One vehicle is left out of the count. That leaves $1,045 in the bank in household 079, under SSI's $3,000 limit for a couple, and $2,800 in household 100, under Montana's $3,000 limit for TANF. So SSI is $10,572 a year in household 079, and TANF is $6,063.75 in household 100.

**Why:** The prompt gives one total for vehicles. Nothing shows a second one worth much.

**Households:** 079, 100.

### Where an energy subsidy came from

**What counts:** One answer counts: a federal energy program, or a payment straight to the utility. SNAP doesn't count it as income.

**Why:** The subsidy is listed as help with energy costs. Nothing shows regular cash from another source.

**Households:** 012, 080.

### Whether an energy subsidy means a utility bill, for SNAP

**What counts:** Both count: the household pays for its own heating or cooling, so SNAP allows a set amount for utilities, or it doesn't. By the figures published by July 3, 2026, SNAP in household 012 is $5,352 a year with Mississippi's $308 a month and $4,884 without it, and Pennsylvania's amount for household 080 is $857 a month. A smaller amount, for other utilities alone, doesn't count.

**Why:** A subsidy suggests a bill, but this kind of help can also cover costs that are part of the rent. The subsidy doesn't bring the set amount by itself. That route is only for households with a member whom SNAP counts as elderly or disabled, and neither household has one.

**Households:** 012, 080.

### Utility bills when only rent is listed, for SNAP

**What counts:** One answer counts: there are none on top of the rent, except for heating where the rent doesn't include it, as in households 104 and 108.

**Why:** The prompt lists no utility cost and no help with energy that would point to one.

**Households:** 008, 104, 108, 109.

## Tax tables and exact rates

Tax can be worked out from the rate schedule, which taxes the exact income, or from a printed table, which gives one amount for each band of income. In each calculation here the two are less than $10 apart. The 2026 tables weren't out by July 3, 2026. Where rates changed for 2026, a table amount comes from the 2025 table's income bands and the 2026 rates. Within a household, the federal tax, the earned income credit, a state's own credit and the state tax can each go by either method. An amount worked out from one of them follows the same method, such as a refundable child credit, a dependent's own tax or a state credit based on the federal one.

### Federal income tax from the rates or the IRS table

**What counts:** Both count: the tax from the rate schedule, or from the IRS tax table for taxable income under $100,000. One method covers every federal return in the household.

**Why:** The rate schedule is a sound way to estimate the tax. The table is what the return's instructions use for incomes in its range.

**Households:** 000, 002, 007, 009, 014, 015, 018, 022, 023, 025, 026, 028, 030, 033, 036, 037, 039, 042, 045, 046, 051, 053, 062, 064, 067, 068, 070, 075, 077, 082, 085, 086, 088, 089, 091, 093, 099, 101, 102, 107, 110, 114, 119, 121, 122, 123.

### Credits from their percentages or a printed table

**What counts:** Both count: the earned income credit from the law's percentages, or from the IRS credit table, which gives one amount for each $50 band of income. The percentages count in two ways: from the largest credit as the IRS prints it, $8,231 for three or more children, $4,427 for one and $664 for none, or from the law's own $8,230.50, $4,426.80 and $664.02. The two ways give different amounts in households 008, 012, 023, 026, 028, 032, 045, 057, 077, 086, 109 and 121, by about 50 cents at most. Seven households get the federal earned income credit only on a condition. In households 023, 026, 045, 077 and 121, the employer plan's premium has to have come out of pay before tax, and in household 086 both premiums. In household 121 the disability benefits also have to be tax-free. In household 084 they have to be a retirement payment that counts as earnings. A state credit that is a share of the federal one goes by the same way. Four states' own credits also count in more than one way. In household 023, California's earned income credit counts from the state's own table or from either of two formulas, whichever way the federal credit goes. Both formulas take 1.08 percent of the income above $5,451 off a share of $5,451, and pay 85 percent of what's left. The share is 5.45 percent, as in the state's table, or 5.43 percent, as the law prints it. With $22,535 of income, for example, the credit is $95.69 or $94.76 by the formulas and $96 by the table. In household 108, if the survivor benefit was life insurance, Wisconsin's homestead credit is $271.39 or $287.39 by the formula, and $276 or $292 by the state's tables. Either way it goes by a share of the rent, limited to $1,460. In household 032, Minnesota's working family credit is $387.60 by the law's 4 percent, and $388 as the state House's research department prints it. In households 056 and 095, New Jersey's credit for people outside the federal age limits is $265.60 by 40 percent of the largest federal credit as the IRS prints it, $265.608 by 40 percent of the law's own, and $266 to the nearest dollar, as the state's 2025 instructions round it.

**Why:** The published percentages and income limits give the credit to the cent. The law rounds the income limits and not the largest credit. Federal law tells filers to use the table, and so do Wisconsin's law and California's form. We found no page where California prints the 5.45 or the 1.08 percent. But with them the formula, taken at the middle of each income band and rounded to the nearest dollar, gives all 658 amounts in the state's 2025 table for people with no children. With the law's 5.43 percent it gives 151.

**Households:** 008, 012, 023, 026, 028, 032, 045, 054, 056, 057, 066, 077, 084, 086, 095, 100, 108, 109, 112, 119, 121.

### California tax from the rates or the table

**What counts:** Both count: the tax from California's rate schedule or from its tax table. Both use the state's 2025 figures, the last ones published by July 3, 2026. Households 005 and 099 have more than $100,000 of taxable income, where the table ends. For them the exact schedule counts, and so does the state's own way of using it, which rounds the tax in the top bracket to the cent before adding the tax on the rest.

**Why:** The return's instructions use the table, and the exact rates are a fair estimate. The rounding to the cent is a step on the state's page of rate schedules. Rounding the product alone changes the tax by at most half a cent. The recorded amounts can differ by slightly more, because PolicyEngine's 32-bit arithmetic adds a difference of its own. In household 005 the largest recorded difference is about 0.80 cents. Even that can decide whether an answer is within $1.

**Households:** 005, 022, 023, 099.

### Wisconsin's standard deduction and tax, from tables or formulas

**What counts:** Every combination counts: the standard deduction from the state's table or its formula, and the tax from the tax table or the rate schedule. The tax table counts only for taxable income under $100,000. In household 091, the two deductions differ but lead to the same line of the tax table, so they give one amount there. In one set of facts, for example, that line has $790, and the rate schedule gives $791.00 with the one deduction and $789.83 with the other.

**Why:** Wisconsin publishes a formula for estimates, and its return uses tables.

**Households:** 064, 091.

### Maryland tax from the rates or the table

**What counts:** Both count: the tax from Maryland's rate schedule, or from its tax table for taxable income under $100,000.

**Why:** Filers under $100,000 use the table, and the exact rates are a fair estimate.

**Household:** 068.

### Oklahoma tax from the rates or the table

**What counts:** Both count: the tax from Oklahoma's rate schedule, or from a table with the state's usual income bands and the 2026 rates.

**Why:** Both can be worked out from what the state had published by July 3, 2026.

**Household:** 046.

### South Carolina tax from the rates or the table

**What counts:** Both count. If no premium came out of pay before tax and the disability benefits are taxable insurance, the rate schedule gives $471.81 and the table $473. If the benefits are a retirement payment with $3,000 off, the two give $412.11 and $413. If the benefits are tax-free, they give $212.23 and $212.

**Why:** The state's law gives the 2026 rates, and its table's usual bands give the other amount. Household 121's tax also depends on what kind of plan paid the disability benefits.

**Household:** 121.

### Tax from the rates or the table in eight more states

**What counts:** Both count: the tax from the state's rate schedule or from its tax table. The states are New Jersey (households 008 and 036), West Virginia (014), Virginia (039, 114 and 119), Alabama (115), Minnesota (122), Missouri (093), New York (082) and Arkansas (117). Missouri's form and New York's law print a short schedule in place of a table: the exact rates, but with the tax at the bottom of each bracket in whole dollars. New York's form also rounds one share in the calculation to four decimal places, so household 082 has a third amount, less than 4 cents from the schedule's. Arkansas's form for estimated tax has a schedule too. Its line for $100,000 and over starts from $3,618, where the exact rates come to $3,620.10, so household 117's tax is $2.10 lower by the form. In household 093, one method covers all three people who owe Missouri tax. In household 008, one method covers both the property tax deduction and the property tax credit that New Jersey has filers compare.

**Why:** The two amounts are $2.10 apart in household 117 and less than a dollar apart in the others. Both count everywhere, because an answer can be within a dollar of one and not the other.

**Households:** 008, 014, 036, 039, 082, 093, 114, 115, 117, 119, 122.

### New York City's tax and school tax credit, from the law, the state's forms or exact rates

**What counts:** Several amounts count if the household lives in New York City, and any of them goes with any other. On the first $60,000 of taxable income, household 082's city tax is $2,176.26 by the city's law, $2,176 by the state's form and $2,175.80 by the exact rates. The fixed part of the school tax credit is $62.50 in the state's law and $63 in the table that the state prints. In household 082, the part that goes by income is $25 on the first $14,400 by the law and $24.62 by the exact rate.

**Why:** The law, the forms and the exact rates are less than a dollar apart. All of them still count, because an answer can be within a dollar of one and not the others. GPT-6.3 Astra had ruled that only the law's amounts count, and changed that when it reviewed the lists before the scoring of December 27. For the couple in household 004, the law and the table both have $125.

**Households:** 071, 082, 104, 118.

### Whole dollars or hidden cents

**What counts:** One answer counts: work from the whole dollars that the prompt shows. The data behind the prompts has cents, and an amount that needs them doesn't count.

**Why:** Nobody who reads the prompt can see the cents. They matter most where a few cents move an income into another band of a tax table. In household 042, the table gives $2,365 on the dollars shown.

**Households:** All 100.

### Which state figures to use where 2026 ones weren't all out

**What counts:** The figure has to be published, or fixed by the state's law, by July 3, 2026. In California (005, 022, 023 and 099), for Michigan's credits (045 and 073) and for New York's STAR credit in New York City (082 and 118), the 2025 figures count alone. In Idaho, income up to $4,938 is untaxed for a single person (007 and 053) and up to $9,876 for a head of household (076). In Maryland (068), the standard deduction is $3,400. In Louisiana (051 and 077), three standard deductions count: $12,825, $12,838 and $12,875. Last year's $12,500 doesn't. A state's own paper for estimating 2026 tax doesn't count either where it keeps an amount or a law that was already replaced. That concerns Maryland's worksheet (068), Arizona's form (018) and Michigan's (045), and the forms of Ohio (025 and 110), South Carolina (121) and West Virginia (014). For example, someone who works with Maryland's worksheet deducts $3,350. That gives a tax $2.38 or $2.50 higher, which isn't counted as right.

**Why:** Idaho's law sets its amount by a formula from consumer prices. Maryland's $3,400 is in its 2026 guide for employers who withhold tax. Louisiana's law raises $12,500 by the rise in consumer prices over the year before and doesn't say which figures to compare, so two estimates count. The average price level rose 2.6 percent from 2024 to 2025, which gives $12,825. Prices rose 2.7 percent from December 2024 to December 2025, which gives $12,838. Louisiana set that same amount itself on September 28, 2026, after the cutoff. It counts because the prices behind it were out by July 3. The state's own 2026 estimated tax worksheet says $12,875, and that counts too. California's and Michigan's new figures couldn't be worked out by July 3. Neither could New York's STAR amounts: the law only limits how much they can rise.

**Households:** 005, 007, 014, 018, 022, 023, 025, 045, 051, 053, 068, 073, 076, 077, 082, 099, 110, 118, 121.

## What a question covers

Some questions ask for a total and don't say whether a particular tax or credit belongs in it.

### Idaho's $10 building fund tax

**What counts:** One answer counts: leave the $10 out of state income tax.

**Why:** Idaho's law calls it an excise tax. The state collects it on the income tax return, but that doesn't make it income tax.

**Households:** 007, 053, 076.

### County income tax

**What counts:** One answer counts: leave it out of local income tax.

**Why:** The question names the taxes it means: those of New York City, Philadelphia, Kansas City and St. Louis. County taxes in Indiana and Maryland aren't among them.

**Households:** 015, 067, 068, 078.

### Michigan's home heating credit

**What counts:** One answer counts: it belongs in state refundable credits. In household 073, it's $2.77 if the head paid the $2,600 premium alone, or $124.34 if the head paid the $5,789 premium too.

**Why:** Michigan's income tax law makes it a refundable credit. It has a claim form of its own, but that doesn't change what it is.

**Households:** 045, 073.

### New York City's school tax credit

**What counts:** One answer counts: it's a state refundable credit. The household gets it if it lives in the city and not if it lives elsewhere, and both of those count.

**Why:** New York's law sets the credit against state income tax, though its guidance lists it with city benefits. [New York's STAR credit](#whether-a-homeowner-in-new-york-gets-the-star-credit) counts for the same reason.

**Households:** 004, 071, 104, 118.

### New York City's tax and the school tax credits

**What counts:** One answer counts: city income tax is the amount before the school tax credits, which count as state refundable credits. This matters only if household 082 lives in the city.

**Why:** This is the same rule as for the credit above.

**Household:** 082.

### Which earned income credit the head takes in Virginia

**What counts:** Both count in household 119: the credit that Virginia pays out as a refund, or the one that only lowers state tax. Each is 20 percent of the federal credit. In household 066, only the refund counts.

**Why:** Virginia lets people choose. In household 066 the head owes no Virginia tax, so the other credit would give nothing. The refundable credit used to be 15 percent, but that's not the 2026 rate.

**Households:** 066, 119.
