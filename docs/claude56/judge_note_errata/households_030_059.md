# Corrections to the judge's notes: households 030 to 059

[What these corrections are, and the other households](README.md)

## Household 030

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “the head's only taxable income is \$13,000 of wages”
- Should read: “the head's only income that counts for tax is \$13,000 of wages”
- Why: The \$13,000 is income before the standard deduction. Taxable income is \$0, as the next sentence of the note says.

**Note on DeepSeek V4 Pro's answer**

- Published: “It also used an old \$15,400 standard deduction and old bracket widths instead of the 2026 single standard deduction of \$16,100.”
- Should read: “It also used a \$15,400 standard deduction and ended the 10% bracket at \$11,900, instead of the 2026 single amounts of \$16,100 and \$12,400.”
- Why: The model's \$15,400 and \$11,900 aren't the previous year's amounts. For a single person those were \$15,750 and \$11,925 in 2025.

### `head_medicaid_eligible`

**Note on the question**

- Published: “Every wrong model applied the non-expansion childless-adult rule to a person the facts explicitly state is pregnant, treating Texas's lack of expansion as dispositive and never reaching the pregnancy pathway.”
- Should read: “Three of the four wrong answers relied on Texas not having expanded Medicaid. Two of those explanations don't mention the pregnancy, and one claimed that pregnant women need dependent children to qualify. The fourth wrong answer mentioned the pregnancy but assumed that it didn't lead to eligibility.”
- Why: Three wrong answers mention that Texas hasn't expanded Medicaid, and the fourth doesn't. Two of the four take up the pregnancy.

**Note on Qwen3.7-Max's answer**

- Published: “Texas's Medicaid for Pregnant Women covers any pregnant individual up to 198% FPL, and the head's \$13,000 in wages scores at 0.60 x FPL in the pregnancy household, so she qualifies on pregnancy alone.”
- Should read: “Texas's Medicaid for Pregnant Women covers pregnant individuals up to 198% FPL who also meet its immigration requirement, as the benchmark finds the head does. The head's \$13,000 in wages scores at 0.60 x FPL in the pregnancy household, so the head qualifies without dependent children.”
- Why: Pregnancy and low income aren't enough by themselves. PolicyEngine's calculation also checks immigration status and finds that the head meets that requirement.

### `snap`

**Note on DeepSeek V4.1 Flash's answer**

- Published: “(its \$497 also missed rounding up)”
- Should read: “(its \$497 came from a \$210 standard deduction instead of \$209)”
- Why: With the \$210 deduction the model used, 30 percent of net income is exactly \$497, so rounding up changes nothing. With \$209 it is \$497.30, which rounds up to \$498.

## Household 031

### `federal_income_tax_before_refundable_credits`

**Note on Qwen3.7-Max's answer**

- Published: “directly contradicts every computation step in its explanation.”
- Should read: “directly contradicts the zero taxable income and zero tax in its explanation.”
- Why: Other steps of the explanation, such as its \$14,408 of income, don't conflict with a positive answer. The conflict is with its zero taxable income and zero tax.

### `snap`

**Note on the question**

- Published: “always gets the minimum allotment, even when”
- Should read: “always gets at least the minimum allotment, even when”
- Why: The minimum is a floor. A one-person household with no net income gets the maximum of \$298 a month.

**Note on Claude Opus 5.5's answer**

- Published: “always gets the minimum allotment of \$24/mo”
- Should read: “always gets at least the minimum allotment of \$24/mo”
- Why: The minimum is a floor. A one-person household with no net income gets the maximum of \$298 a month.

**Note on Gemini 3 Flash Preview's answer**

- Published: “Recognized that BBCE waives the gross limit but still imposed the 100% FPL net income threshold. BBCE categorical eligibility also bypasses the net test,”
- Should read: “Said that California has no gross income limit because of BBCE, although BBCE sets it at 200% FPL, and then imposed the 100% FPL net income threshold. BBCE categorical eligibility bypasses the net test,”
- Why: California's broad-based eligibility has a gross income limit of twice the poverty line, about \$2,608 a month. The note had treated the model's claim of no limit as right.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “Asserted that income and assets exceed SNAP thresholds.”
- Should read: “Said that income and assets exceed SNAP thresholds 'or no SNAP benefit is calculated'.”
- Why: The model gave two possible explanations for its \$0. The note reported one of them as its claim.

**Note on Gemini 3.6 Flash's answer**

- Published: “Applied a net income limit and the 'maximum minus 30% of net' result as bars to benefits.”
- Should read: “Said net income exceeds the 'net income limit / maximum benefit threshold' and returned \$0.”
- Why: The model never mentions 30 percent of net income. The new sentence quotes what it wrote.

**Note on GLM-5.2's answer**

- Published: “by subtracting only one month's standard deduction from annual income.”
- Should read: “by taking only about \$215 off the year's income, although the standard deduction is \$209 a month.”
- Why: The model went from \$23,853 to about \$23,638, which is \$215 less. One month's deduction is \$209, and the model doesn't say what period it used.

**Note on GPT-5.6 Luna's answer**

- Published: “Correctly found that the calculated allotment is zero after deductions but omitted the minimum benefit.”
- Should read: “Said that income leaves 'calculated SNAP eligibility at zero' after deductions and omitted the minimum benefit.”
- Why: The model wrote that eligibility is zero, not that the calculated allotment is. The household is eligible.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “then applies \$312.93 of nonrefundable credits”
- Should read: “then applies \$306 of nonrefundable credits”
- Why: PolicyEngine's calculation has \$306 of nonrefundable credits: the personal exemption credit and the one for people 65 or older, \$153 each.

**Note on Grok Build 0.1's answer**

- Published: “the decisive error is failing to reduce the resulting \$75.37 tax by \$312.93 of nonrefundable credits, which yields \$0.”
- Should read: “the decisive error is leaving out the \$306 of nonrefundable credits. They wipe out both the model's \$72 and the \$75.37 that the \$5,706 deduction gives.”
- Why: The model's \$6,043 deduction leaves \$7,200 of taxable income and \$72 of tax, not \$75.37. The \$75.37 comes from the \$5,706 deduction. PolicyEngine's calculation has \$306 of nonrefundable credits: the personal exemption credit and the one for people 65 or older, \$153 each.

## Household 032

### `child1_chip_eligible`

**Note on the question**

- Published: “Every wrong model instead applied a standalone CHIP income ceiling, most of them quoting Minnesota's 275%/283% FPL child limits, which are the Medical Assistance and MinnesotaCare bands rather than CHIP bands.”
- Should read: “Ten of the 12 wrong answers instead compared income with a limit for children's coverage. Five of them quoted 275% or 283% FPL, which are Medical Assistance limits rather than CHIP limits.”
- Why: Two of the 12 wrong answers name no income limit: one makes CHIP depend on Medicaid not being used, and one only calls the household low-income. Five of the 12 quote 275 or 283 percent, which isn't most of them.

- Published: “They read "income below the child-coverage limit" as qualifying when it is precisely what disqualifies: several stated the Medicaid fact outright and then used it backwards.”
- Should read: “An income below those limits makes the child eligible for Medicaid, which is what rules out CHIP. Ten of the 12 models also answered Yes to the child's Medicaid question.”
- Why: Only one of the wrong answers says outright that the child is eligible for Medicaid. In the separate Medicaid question, 10 of these 12 models answered Yes and two answered No.

**Note on Claude Opus 4.8's answer**

- Published: “Because it never tested Medicaid first, it missed that the 6-year-old qualifies as OLDER\_CHILD under Minnesota Medical Assistance and is therefore excluded from CHIP by the targeted-low-income-child definition.”
- Should read: “It answered Yes to the child's Medicaid question but didn't use that here: the targeted-low-income-child definition excludes a Medicaid-eligible child from CHIP.”
- Why: The model did test Medicaid. In that question it compared the household's income with Minnesota's limit for children and found the child eligible.

**Note on Gemini 3.8 Flash's answer**

- Published: “in the same sentence”
- Should read: “in the next sentence”
- Why: The model says that the child is eligible for Medicaid in one sentence and that the child is eligible for CHIP in the next.

**Note on GPT-5.4 mini's answer**

- Published: “It stated the right predicate — the child 'is eligible for CHIP if Medicaid is not used' — but treated it as an enrollment election and chose CHIP anyway, when”
- Should read: “It used the wrong condition, that the child 'is eligible for CHIP if Medicaid is not used', when”
- Why: The condition the model stated isn't the rule. A child who is eligible for Medicaid can't get CHIP, whether or not the child uses Medicaid.

- Published: “that predicate resolves against CHIP.”
- Should read: “the child is not eligible for CHIP.”
- Why: The model's condition was about using Medicaid, so it doesn't settle the question. The child's eligibility for Medicaid does.

**Note on GPT-5.6 Luna's answer**

- Published: “with no Medicaid screen at all.”
- Should read: “and in its Medicaid answer it wrongly placed the child outside the Medicaid range.”
- Why: The model did look at Medicaid. In that question it says that the child falls in a separate CHIP range rather than the Medicaid range.

### `child1_head_start_eligible`

**Note on the question**

- Published: “Here AGI is \$30,916: \$29,000 in wages plus \$1,916 of taxable Social Security dependent benefits.”
- Should read: “Here PolicyEngine counts \$29,000 of income, the head's wages.”
- Why: PolicyEngine's calculation counts \$29,000 of income for Head Start, the head's wages. The \$30,916 is adjusted gross income, which adds \$1,916 of taxable Social Security benefits.

- Published: “guessed that the income was 'low enough' without comparing it to the guideline,”
- Should read: “guessed that the income was low enough, wrongly said that it was below the guideline,”
- Why: The model that wrote "low enough" did compare the income with the poverty guideline. It wrongly called the income "well below" it.

**Note on Claude Haiku 5.5's answer**

- Published: “Household AGI of \$30,916”
- Should read: “Countable income of \$29,000”
- Why: PolicyEngine's calculation counts \$29,000 of income for Head Start, the head's wages. The \$30,916 is adjusted gross income, which adds \$1,916 of taxable Social Security benefits.

**Note on Claude Opus 4.7's answer**

- Published: “with AGI of \$30,916 above”
- Should read: “with countable income of \$29,000 above”
- Why: PolicyEngine's calculation counts \$29,000 of income for Head Start, the head's wages. The \$30,916 is adjusted gross income, which adds \$1,916 of taxable Social Security benefits.

**Note on Claude Opus 4.8's answer**

- Published: “AGI of \$30,916 (\$29,000 wages plus \$1,916 of taxable SS benefits) is above”
- Should read: “Countable income of \$29,000, the head's wages, is above”
- Why: PolicyEngine's calculation counts \$29,000 of income for Head Start, the head's wages. The \$30,916 is adjusted gross income, which adds \$1,916 of taxable Social Security benefits.

**Note on Claude Sonnet 5's answer**

- Published: “AGI is \$30,916, above”
- Should read: “Countable income is \$29,000, above”
- Why: PolicyEngine's calculation counts \$29,000 of income for Head Start, the head's wages. The \$30,916 is adjusted gross income, which adds \$1,916 of taxable Social Security benefits.

**Note on Kimi K2.6's answer**

- Published: “because AGI of \$30,916 is above”
- Should read: “because countable income of \$29,000 is above”
- Why: PolicyEngine's calculation counts \$29,000 of income for Head Start, the head's wages. The \$30,916 is adjusted gross income, which adds \$1,916 of taxable Social Security benefits.

**Note on MiniMax M3's answer**

- Published: “AGI of \$30,916 is above”
- Should read: “Countable income of \$29,000 is above”
- Why: PolicyEngine's calculation counts \$29,000 of income for Head Start, the head's wages. The \$30,916 is adjusted gross income, which adds \$1,916 of taxable Social Security benefits.

**Note on Qwen3.7-Max's answer**

- Published: “AGI of \$30,916 is over”
- Should read: “countable income of \$29,000 is over”
- Why: PolicyEngine's calculation counts \$29,000 of income for Head Start, the head's wages. The \$30,916 is adjusted gross income, which adds \$1,916 of taxable Social Security benefits.

**Note on Qwen3.8-Max's answer**

- Published: “AGI of \$30,916, which includes \$1,916 of taxable SS dependent benefits on top of \$29,000 in wages, is above”
- Should read: “Countable income of \$29,000, the head's wages, is above”
- Why: PolicyEngine's calculation counts \$29,000 of income for Head Start, the head's wages. The \$30,916 is adjusted gross income, which adds \$1,916 of taxable Social Security benefits.

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “the household receives a \$2,200 CTC, split into \$500 nonrefundable and \$1,700 refundable. The \$500 nonrefundable portion fully eliminates pre-credit income tax, while the refundable CTC and \$4,427 EITC”
- Should read: “the \$32,200 standard deduction exceeds the household's \$30,916 AGI, so there is no income tax before credits. The \$500 nonrefundable part of the \$2,200 CTC goes unused, while the \$1,700 refundable CTC and \$4,427 EITC”
- Why: PolicyEngine's calculation has AGI of \$30,916 and a standard deduction of \$32,200, so taxable income is zero. With no tax to reduce, the \$500 nonrefundable part of the Child Tax Credit goes unused.

**Note on Claude Sonnet 4.6's answer**

- Published: “the \$2,200 CTC supplies \$500 of nonrefundable credit, which fully reduces the liability to \$0; its remaining \$1,700 and the EITC are refundable and do not enter this output”
- Should read: “the \$32,200 standard deduction exceeds the household's \$30,916 AGI, so the liability is \$0 before any credit; the \$1,700 refundable CTC and the EITC do not enter this output”
- Why: PolicyEngine's calculation has AGI of \$30,916 and a standard deduction of \$32,200, so taxable income is zero. With no tax to reduce, the \$500 nonrefundable part of the Child Tax Credit goes unused.

**Note on GLM-5.2's answer**

- Published: “The required computation applies \$500 of nonrefundable CTC to eliminate the positive pre-credit liability, yielding \$0 before refundable credits.”
- Should read: “The \$32,200 standard deduction exceeds the household's \$30,916 AGI, so taxable income is zero and tax before refundable credits is \$0.”
- Why: PolicyEngine's calculation has AGI of \$30,916 and a standard deduction of \$32,200, so taxable income is zero. With no tax to reduce, the \$500 nonrefundable part of the Child Tax Credit goes unused.

**Note on Kimi K2.6's answer**

- Published: “The required computation applies \$500 of nonrefundable CTC to eliminate the positive pre-credit liability, yielding \$0 before refundable credits.”
- Should read: “The \$32,200 standard deduction exceeds the household's \$30,916 AGI, so taxable income is zero and tax before refundable credits is \$0.”
- Why: PolicyEngine's calculation has AGI of \$30,916 and a standard deduction of \$32,200, so taxable income is zero. With no tax to reduce, the \$500 nonrefundable part of the Child Tax Credit goes unused.

### `federal_refundable_credits`

**Note on the question**

- Published: “they began the EITC phase-out at the single-filer threshold or too early”
- Should read: “they began the EITC phase-out too early”
- Why: The models that gave a start for the phase-out gave it for joint filers. No answer says that it used the single-filer threshold.

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “Both figures rest on an expired \$1,000 refundable CTC instead of the 2026 refundable cap of \$1,700.”
- Should read: “It uses an expired \$1,000 refundable CTC instead of the 2026 refundable cap of \$1,700, and it doesn't show where \$5,430 comes from.”
- Why: The explanation adds \$3,797 and \$1,000 and gets \$4,797. It says nothing about how the submitted \$5,430 was reached.

**Note on DeepSeek V4.1 Flash's answer**

- Published: “It started the EITC phase-out at about \$23,052, which is the single-filer threshold, and left out the joint-filer add-on.”
- Should read: “It started the EITC phase-out for joint filers at about \$23,052, which is too low.”
- Why: The model gave \$23,052 as the start for a married couple filing jointly, not for a single filer. The joint start is about \$31,100.

**Note on Gemini 3 Flash Preview's answer**

- Published: “It also phased the EITC down to \$3,599.34”
- Should read: “It also put the EITC at only \$3,599.34”
- Why: The model gave \$3,599.34 as an estimate and mentioned no phase-out.

**Note on Gemini 3.8 Flash's answer**

- Published: “It neither paid the full \$4,427 EITC (AGI \$30,916 is below the 2026 joint phase-out start) nor included the full \$1,700 refundable CTC. The number matches a phased-down EITC plus a reduced or \$1,000 refundable CTC.”
- Should read: “Its answer is less than the full \$4,427 EITC alone, which applies because AGI \$30,916 is below the 2026 joint phase-out start. The \$1,700 refundable CTC comes on top. The model gave no breakdown.”
- Why: The model named both credits without amounts. Its \$4,056 could hold the full \$1,700 child amount and a smaller EITC of \$2,356.

**Note on Grok 4.3's answer**

- Published: “misses both pieces: the full”
- Should read: “falls short of the two credits together: the full”
- Why: The model named both the EITC and the child tax credit, so it didn't overlook them. Its \$2,500 is too low for the two together.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “, roughly the single-filer threshold, and left out the joint-filer add-on, which cut the EITC to \$3,348. The joint threshold is above”
- Should read: “, which it took for the joint-filer threshold, and this cut the EITC to \$3,348. The real joint threshold is above”
- Why: The model called \$22,190 the joint-filer threshold. It didn't say that it used a single-filer amount.

**Note on Qwen3.7-Max's answer**

- Published: “single-filer phase-out thresholds”
- Should read: “joint-filer phase-out thresholds that are too low”
- Why: The model gave \$22,000, \$23,500 and \$22,750 as thresholds for a married couple filing jointly. The joint start is about \$31,100.

### `free_school_meals_eligible`

**Note on Gemini Helium's answer**

- Published: “federal free school meals and the 130% FPL limit.”
- Should read: “federal free school meals: the 130% FPL limit and SNAP or TANF receipt.”
- Why: The model also checked whether the household gets SNAP or TANF.

**Note on GPT-5.4 nano's answer**

- Published: “Assumed that without SNAP/TANF categorical eligibility the household cannot get free meals.”
- Should read: “Assumed No because the facts list no free-meal eligibility and its own SNAP and TANF answers were 0.”
- Why: The model also gave the missing eligibility information as a reason. In its answer on reduced-price meals it named income as another route.

**Note on Kimi K3's answer**

- Published: “Claimed that PolicyEngine applies only the federal income test (about”
- Should read: “Applied only what it called PolicyEngine's federal school-meal income test (about”
- Why: The model used that test, but it didn't say that PolicyEngine has no other one.

### `head_medicaid_eligible`

**Note on the question**

- Published: “Most models counted only wages,”
- Should read: “Seven of the 15 models that answered Yes counted only wages,”
- Why: Of the 62 models, 46 correctly answered No. Seven of the 15 that answered Yes counted wages alone or added at most the taxable part of Social Security. Another gave income as 113.6% of FPL without saying what it counted.

**Note on GPT-5.6 Terra's answer**

- Published: “all \$13,664 of those benefits”
- Should read: “all \$13,664 of the Social Security benefits, taxable or not”
- Why: The old wording called all \$13,664 non-taxable. That is the whole benefit, of which \$1,916 is taxable and \$11,748 is not.

### `reduced_price_school_meals_eligible`

**Note on the question**

- Published: “Every model that answered 1 applied only that federal band and missed the state override.”
- Should read: “Every model that answered 1 went by an income limit or range in this answer and didn't apply the state override.”
- Why: Some models tested only the upper federal limit, and some had named Minnesota's free meals in their answer on free meals.

**Note on Claude Opus 4.7's answer**

- Published: “It never considered that Minnesota provides universal free school meals, which overrides the income tiers and makes the child free-meal eligible, not reduced-price.”
- Should read: “Its free-meal answer named Minnesota's universal free school meals, but it didn't apply them here. They override the income tiers and make the child free-meal eligible, not reduced-price.”
- Why: In its answer on free meals the model wrote that Minnesota gives free meals to all students, and it answered 1 there too.

**Note on Claude Opus 4.8's answer**

- Published: “It then stopped at the federal tiers and missed Minnesota's universal free school meals program, which assigns the FREE tier to all students and yields no reduced-price benefit.”
- Should read: “It then stopped at the federal tiers, although its own free-meal answer applied Minnesota's universal free school meals program. That program assigns the FREE tier to all students and yields no reduced-price benefit.”
- Why: In its answer on free meals the model used the Minnesota program and answered 1 there too.

**Note on Claude Sonnet 5.6's answer**

- Published: “It overlooked Minnesota's universal free school meals program, which assigns the FREE tier and leaves reduced-price eligibility at No.”
- Should read: “Its free-meal answer assumed that Minnesota's universal free school meals aren't modeled. PolicyEngine does model them, so it assigns the FREE tier and reduced-price eligibility is No.”
- Why: The model knew the program. In its answer on free meals it assumed that the program isn't reflected in PolicyEngine.

**Note on GPT-5.5's answer**

- Published: “income above the federal free-meal limit means reduced-price.”
- Should read: “income between the federal free-meal and reduced-price limits means reduced-price.”
- Why: The model checked both limits: income above the free-meal limit and below the reduced-price limit.

### `snap`

**Note on the question**

- Published: “SNAP eligibility ends at the gross-income screen for this three-person Minnesota household: \$29,000 of wages plus \$13,664 of Social Security dependent benefits produces \$42,664 of annual gross income, above the applicable limit. Take-up assumptions and benefit-allotment calculations do not create eligibility after that screen fails, so the annual benefit is \$0.”
- Should read: “This three-person Minnesota household has \$42,664 of annual gross income: \$29,000 of wages plus \$13,664 of Social Security dependent benefits. That is above SNAP's regular gross-income limit, but the household is eligible through Minnesota's broad-based categorical eligibility. Its benefit is still \$0, because 30% of its net income of \$2,863 a month is \$859, more than the \$785 maximum allotment for three people.”
- Why: PolicyEngine's calculation finds the household eligible for SNAP through broad-based categorical eligibility, although it is over the regular gross-income limit. The benefit is \$0 because 30 percent of its monthly net income, \$859, is more than the \$785 maximum.

**Note on Claude Opus 4.7's answer**

- Published: “The model incorrectly used Minnesota broad-based categorical eligibility to bypass the failed SNAP gross-income screen, then contradicted”
- Should read: “The model used Minnesota broad-based categorical eligibility to get past the failed SNAP gross-income screen, but then contradicted”
- Why: PolicyEngine's calculation finds the household eligible for SNAP through broad-based categorical eligibility, although it is over the regular gross-income limit. The benefit is \$0 because 30 percent of its monthly net income, \$859, is more than the \$785 maximum.

**Note on Claude Opus 4.8's answer**

- Published: “The model incorrectly treated”
- Should read: “The model correctly treated”
- Why: PolicyEngine's calculation finds the household eligible for SNAP through broad-based categorical eligibility, although it is over the regular gross-income limit. The benefit is \$0 because 30 percent of its monthly net income, \$859, is more than the \$785 maximum.

- Published: “this ineligible three-person household”
- Should read: “this three-person household”
- Why: PolicyEngine's calculation finds the household eligible for SNAP. Its benefit is \$0 because its income is too high for any allotment.

**Note on Claude Opus 5's answer**

- Published: “The model incorrectly asserted that Minnesota's 165% broad-based categorical-eligibility threshold made the household eligible despite its \$42,664 gross income. The gross-income screen yields no eligibility, so the model should never have proceeded to calculate a \$127 monthly allotment.”
- Should read: “The model was right that Minnesota's broad-based categorical eligibility makes the household eligible despite its \$42,664 gross income. Its \$127 monthly allotment is wrong: 30% of net income is \$859 a month, more than the \$785 maximum for three people, so the benefit is \$0.”
- Why: PolicyEngine's calculation finds the household eligible for SNAP through broad-based categorical eligibility, although it is over the regular gross-income limit. The benefit is \$0 because 30 percent of its monthly net income, \$859, is more than the \$785 maximum.

**Note on Claude Sonnet 5's answer**

- Published: “Deductions used in the net-income calculation do not reverse the failed gross-income eligibility screen, and the young child's presence does not independently create SNAP eligibility.”
- Should read: “Categorical eligibility does make the household eligible, but no allotment is left: even after deductions, 30% of its net income is \$859 a month, more than the \$785 maximum for three people.”
- Why: The old sentence is true but doesn't explain the \$0. PolicyEngine's calculation finds the household eligible for SNAP through broad-based categorical eligibility, although it is over the regular gross-income limit. The benefit is \$0 because 30 percent of its monthly net income, \$859, is more than the \$785 maximum.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “skips the controlling gross-income screen. The household's \$42,664 annual gross income exceeds the applicable limit, ending SNAP eligibility before any positive allotment calculation.”
- Should read: “is wrong. The household is over the net-income limit and eligible only through Minnesota's broad-based categorical eligibility. Its benefit is \$0, because 30% of its net income is \$859 a month, more than the \$785 maximum for three people.”
- Why: PolicyEngine's calculation finds the household over the regular gross and net income limits but eligible for SNAP through broad-based categorical eligibility. The benefit is \$0 because 30 percent of its net income of \$2,863 a month is more than the \$785 maximum.

**Note on Grok 4.3's answer**

- Published: “without first enforcing the gross-income eligibility limit. Applying that screen to the three-person household's \$42,664 annual gross income yields no SNAP eligibility and therefore no benefit.”
- Should read: “but got the amount wrong. The household is eligible, but 30% of its net income of \$2,863 a month is \$859, more than the \$785 maximum for three people, so the benefit is \$0.”
- Why: PolicyEngine's calculation finds the household eligible for SNAP through broad-based categorical eligibility, although it is over the regular gross-income limit. The benefit is \$0 because 30 percent of its monthly net income, \$859, is more than the \$785 maximum.

**Note on Qwen3.7-Max's answer**

- Published: “\$42,664 of gross income fails the SNAP gross-income screen.”
- Should read: “30% of net income is \$859 a month, more than the \$785 maximum, so the benefit is \$0.”
- Why: The old sentence is true but doesn't explain the \$0. PolicyEngine's calculation finds the household eligible for SNAP through broad-based categorical eligibility, although it is over the regular gross-income limit. The benefit is \$0 because 30 percent of its monthly net income, \$859, is more than the \$785 maximum.

**Note on Qwen3.8-Max's answer**

- Published: “omits the decisive gross-income eligibility test. Wages and Social Security dependent benefits total \$42,664 annually, above the applicable limit, so no allotment is calculated.”
- Should read: “is right only about eligibility, which comes through Minnesota's broad-based categorical eligibility. That alone doesn't produce a benefit: 30% of net income is \$859 a month, more than the \$785 maximum for three people, so the benefit is \$0.”
- Why: PolicyEngine's calculation finds the household eligible for SNAP through broad-based categorical eligibility, although it is over the regular gross-income limit. The benefit is \$0 because 30 percent of its monthly net income, \$859, is more than the \$785 maximum.

### `spouse_chip_eligible`

**Note on Claude Haiku 4.5's answer**

- Published: “The model checked only the spouse's age and household income against a CHIP threshold. It omitted the prior Medicaid eligibility determination:”
- Should read: “The model checked the spouse's age, compared household income with a CHIP threshold and saw no disqualifying factors. It didn't use its own Yes to the spouse's Medicaid question:”
- Why: The model also says that the spouse has no disqualifying factors. In the Medicaid question it found the spouse eligible, which is a disqualifying factor for CHIP.

### `spouse_medicaid_eligible`

**Note on the question**

- Published: “Most models labeled the 18-year-old spouse an "adult" or "parent/caretaker" and applied the 138% FPL expansion limit, which”
- Should read: “Nine of the 17 models that answered No named the limit of about 138% FPL for adults and parents, which”
- Why: Only 17 of the 62 models answered No, and 44 correctly answered Yes. Nine of the 17 name a limit of about 138 percent of the poverty guideline.

**Note on GPT-5.5's answer**

- Published: “but still applied the adult Medicaid income limit.”
- Should read: “but said that income exceeds the Medicaid limit, without saying which limit.”
- Why: The model speaks only of "the applicable Minnesota Medicaid income limit". It gives no percentage and doesn't call it the adult limit.

### `spouse_wic_eligible`

**Note on Claude Opus 4.7's answer**

- Published: “The model correctly stated that the spouse lacks pregnancy, postpartum, and breastfeeding status and therefore is not categorically eligible, but then submitted 1 in direct contradiction to its reasoning.”
- Should read: “The model first called the spouse categorically eligible, then concluded that the spouse is not, because no pregnancy or postpartum status is listed. It still submitted 1, in direct contradiction to that conclusion.”
- Why: The model's explanation opens by calling the spouse categorically eligible and only later says the opposite. It never says whether the spouse is breastfeeding.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “then applies two Minnesota-specific subtractions the models ignored or undersized: the Minnesota Social Security benefit subtraction, which removes the entire \$1,916 for a joint filer at this income (far below the phase-out range), and the Minnesota dependent exemption for Child 1 (roughly \$5,300, indexed). That leaves \$29,000 of Minnesota income against a 2026 joint standard deduction of roughly \$30,700 plus the dependent exemption,”
- Should read: “then applies the Minnesota Social Security benefit subtraction, which removes the entire \$1,916 for a joint filer at this income (far below the phase-out range). That leaves \$29,000 of Minnesota income against a 2026 joint standard deduction of \$30,600 plus a \$5,300 dependent exemption for Child 1,”
- Why: Many models applied both subtractions and got the tax right. Even among the wrong answers, one removes all of the taxable Social Security and another says that it applied exemptions. Only the Social Security subtraction comes off to reach \$29,000. PolicyEngine's calculation then takes a standard deduction of \$30,600 and the \$5,300 dependent exemption, which the old wording also listed among the subtractions that lead to \$29,000.

- Published: “Every wrong answer pairs a too-small joint standard deduction with a missing Social Security subtraction and a missing dependent exemption, manufacturing a few hundred to a few thousand dollars of phantom taxable income taxed at the 5.35% first-bracket rate.”
- Should read: “The six wrong answers make different mistakes. Four use a joint standard deduction that is too small, four leave out the Social Security subtraction, and one shows no calculation. The four that state their taxable income have between \$217 and \$13,000 of it, taxed at the 5.35% first-bracket rate.”
- Why: No single description fits all six. One answer uses a standard deduction of \$30,699, about the right amount, one does subtract the Social Security, two apply exemptions, and one shows no calculation.

**Note on DeepSeek V4 Pro's answer**

- Published: “is roughly \$30,700”
- Should read: “is \$30,600”
- Why: PolicyEngine's calculation has a Minnesota standard deduction of \$30,600 for a joint return in 2026.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “the roughly \$30,700 joint standard deduction”
- Should read: “the \$30,600 joint standard deduction”
- Why: PolicyEngine's calculation has a Minnesota standard deduction of \$30,600 for a joint return in 2026.

**Note on GLM-5.3's answer**

- Published: “deduction of about \$30,700”
- Should read: “deduction of \$30,600”
- Why: PolicyEngine's calculation has a Minnesota standard deduction of \$30,600 for a joint return in 2026.

**Note on Qwen3.7-Max's answer**

- Published: “below Minnesota's 2026 amount with no dependent exemption.”
- Should read: “below Minnesota's 2026 amount. It says that it applied personal and dependent exemptions and credits but gives no amounts for them.”
- Why: The model writes that its tax is "with personal/dependent exemptions and credits applied". It doesn't say how large they are.

- Published: “Its own stated chain of \$42,664 − \$28,500 at 5.35% yields \$758, not the \$128 it submitted, so”
- Should read: “Its own figures, \$42,664 minus \$28,500 at 5.35%, give about \$758 before those exemptions and credits, and it doesn't show how it got to \$128, so”
- Why: The \$758 is the tax before the exemptions and credits that the model says it applied. The old wording left them out of the comparison with \$128.

- Published: “falls below the deduction and yields \$0.”
- Should read: “falls below Minnesota's joint standard deduction of \$30,600 and yields \$0.”
- Why: The only deduction the note had named was the model's \$28,500, and \$29,000 isn't below that. It is below Minnesota's 2026 joint standard deduction of \$30,600. PolicyEngine's calculation has a Minnesota standard deduction of \$30,600 for a joint return in 2026.

### `state_refundable_credits`

**Note on the question**

- Published: “Some rebuilt the pre-2023 working family credit as a share of the federal EITC”
- Should read: “Some worked out the working family credit as a share of the federal EITC”
- Why: The models that took a share of the federal credit didn't describe it as Minnesota's older rule.

**Note on Claude Fable 5's answer**

- Published: “It also inflated the working family part with a roughly \$925 one-child add-on.”
- Should read: “It also put the working family part at roughly \$925 for one child.”
- Why: The model gave about \$925 as the working family part itself, not as an amount added to it.

- Published: “That add-on applies only to qualifying older children (ages 19–24), not to a 6-year-old.”
- Should read: “The working family credit has no extra amount for a 6-year-old.”
- Why: A 6-year-old brings no extra amount, whatever ages the law sets for older children.

**Note on Claude Sonnet 4.6's answer**

- Published: “The model applied the repealed pre-2023 rule that set the working family credit as a percentage (\~35%) of the federal EITC.”
- Should read: “The model took about 35% of its own federal EITC estimate (\$3,209) as the working family credit.”
- Why: The 35 percent is the model's own approximation. It didn't describe it as Minnesota's older rule.

**Note on Claude Sonnet 5's answer**

- Published: “The Child and Working Family Credit needs only earnings and a qualifying child, and this household has both.”
- Should read: “The Child and Working Family Credit asks for neither rent nor education costs, and this household qualifies for it.”
- Why: Earnings and a qualifying child aren't the only conditions. The credit also has identification and dependency requirements.

**Note on Claude Sonnet 5.5's answer**

- Published: “at about \$1,900 using an EITC-style one-child schedule.”
- Should read: “at about \$1,900 for one child at \$29,000 of earnings.”
- Why: The model called \$1,900 a rough estimate and named no schedule.

**Note on Claude Sonnet 5.6's answer**

- Published: “The model rounded the working family credit to \$380, which implies an earnings cap of about \$9,500.”
- Should read: “The model put the working family credit at about \$380 and gave no formula.”
- Why: The model named neither a rate nor an earnings cap.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “45% of the federal EITC, a rule Minnesota replaced in 2023 with 4% of the first \$9,690 of earnings (\$387.60).”
- Should read: “45% of the federal EITC, but the credit is 4% of the first \$9,690 of earnings (\$387.60).”
- Why: The model used 45 percent of its \$4,625 federal EITC. It didn't describe this as Minnesota's older rule.

**Note on DeepSeek V4 Pro's answer**

- Published: “33% of the federal EITC, which is the repealed formula.”
- Should read: “33% of the federal EITC.”
- Why: The model used 33 percent of its \$4,488 federal EITC. It didn't describe this as Minnesota's older rule.

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “a \$1,633 working family credit from the old EITC-linked schedule, when”
- Should read: “a \$1,633 working family credit, when”
- Why: The model gave \$1,633 without a calculation or a schedule.

**Note on DeepSeek V4.1 Flash's answer**

- Published: “The model applied the repealed 45%-of-federal-EITC working family formula.”
- Should read: “The model calculated the working family credit as 45% of its \$3,040 federal EITC.”
- Why: The model multiplied its own \$3,040 federal EITC by 45 percent. It didn't describe this as Minnesota's older rule.

**Note on Ergo 1.0's answer**

- Published: “one-child working family credit maximum from the pre-2023 schedule.”
- Should read: “one-child working family credit maximum.”
- Why: The model called \$2,210 the full credit for one child and named no source for it.

**Note on Gemini 3.5 Flash's answer**

- Published: “at about \$1,200 using the old EITC-style schedule, when”
- Should read: “at about \$1,200, when”
- Why: The model gave about \$1,200 without a calculation or a schedule.

**Note on Gemini 3.7 Flash's answer**

- Published: “on top of \$1,750, which follows the pre-2023 EITC-style schedule.”
- Should read: “on top of \$1,750.”
- Why: The model gave no amount or formula for the working family credit. Only the remainder of \$1,085 can be worked out.

**Note on Gemini 3.8 Flash's answer**

- Published: “The \$2,450 total implies \$1,750 for the child plus about \$700 of working family credit.”
- Should read: “The model gave no breakdown of its \$2,450, which is \$262.40 too high.”
- Why: The model named both credits without amounts, so the split into \$1,750 and \$700 was a guess.

**Note on GPT-5.6 Sol's answer**

- Published: “at \$1,675 using the pre-2023 schedule.”
- Should read: “at \$1,675.”
- Why: The model gave \$1,675 as an estimate at this earnings level and named no schedule.

**Note on GPT-5.6 Terra's answer**

- Published: “The \$3,572 total overstates the working family credit by more than \$1,000, consistent with the old EITC-linked schedule.”
- Should read: “The \$3,572 total is \$1,384.40 too high, and the model gave no breakdown of it.”
- Why: The model named both credits without amounts, so the excess can't be assigned to the working family credit.

**Note on GPT-6 Luna's answer**

- Published: “The model used a large EITC-style working family credit instead.”
- Should read: “The model named both credits but didn't say how much it gave for each.”
- Why: The model gave only the total of \$4,500, with no amount or formula for the working family credit.

**Note on GPT-6 Sol's answer**

- Published: “a \$1,275 working family credit from the old one-child schedule; the”
- Should read: “a \$1,275 working family credit; the”
- Why: The model gave \$1,275 as an estimate and named no schedule.

**Note on GPT-6.1 Terra's answer**

- Published: “The \$3,150 total implies a working family credit of about \$1,400, which follows the repealed EITC-style schedule.”
- Should read: “The model gave no breakdown of its \$3,150, which is \$962.40 too high.”
- Why: The model named both credits without amounts, so the working family credit of \$1,400 was a guess.

**Note on Grok 4.3's answer**

- Published: “The model counted only a rough \$500 working family credit.”
- Should read: “The model gave \$500 in all and named the working family credit as an example.”
- Why: The model wrote of state refundable credits like the working family credit. It didn't say that the \$500 is that credit alone.

**Note on Grok 4.5's answer**

- Published: “40% of the federal EITC, a formula Minnesota replaced with 4% of the first \$9,690 of earnings (\$387.60).”
- Should read: “40% of the federal EITC, but the credit is 4% of the first \$9,690 of earnings (\$387.60).”
- Why: The model used 40 percent of its \$4,436 federal EITC. It didn't describe this as Minnesota's older rule.

**Note on Grok 4.6's answer**

- Published: “a \$1,560 working family credit from the old earnings schedule.”
- Should read: “a \$1,560 working family credit.”
- Why: The model gave \$1,560 as an estimate at this earnings level and named no schedule.

**Note on Grok 4.7's answer**

- Published: “working family credit from the pre-2023 structure.”
- Should read: “working family credit.”
- Why: The model called \$1,577 the inflation-adjusted maximum for one child. It didn't say that the amount comes from an older rule.

**Note on Inkling's answer**

- Published: “a \$1,300 one-child working family credit from the old schedule, when”
- Should read: “a \$1,300 one-child working family credit, when”
- Why: The model gave about \$1,300 as an estimate and named no schedule.

**Note on Muse Spark 1.3's answer**

- Published: “about \$1,100 of working family credit from the old EITC-style schedule, when”
- Should read: “about \$1,100 of working family credit, when”
- Why: The model gave about \$1,100 without a calculation or a schedule.

**Note on Qwen3.7-Max's answer**

- Published: “from federal EITC percentages, which is the repealed formula, and left out”
- Should read: “from federal EITC percentages and left out”
- Why: The model spoke of federal EITC percentages and Minnesota's credit rates for 2026, not of an older formula.

**Note on Qwen3.8-Max's answer**

- Published: “a \$1,648 EITC-style working family credit”
- Should read: “a \$1,648 working family credit”
- Why: The model gave \$1,648 without a formula and didn't link it to the EITC.

## Household 033

### `federal_income_tax_before_refundable_credits`

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “used a \$16,700 standard deduction,”
- Should read: “used a \$20,000 standard deduction,”
- Why: The model adds \$1,650 for each spouse's age to the \$16,700 and gets a standard deduction of \$20,000.

- Published: “the \$12,000 senior deduction, taxed at 10% and 12%.”
- Should read: “the \$12,000 senior deduction, and the rest is taxed at 10% and 12%.”
- Why: The deductions come off the \$83,451 of income. The 10 and 12 percent rates apply to the \$35,951 that is left, not to the deductions.

**Note on DeepSeek V4.1 Flash's answer**

- Published: “a \$16,600 standard deduction,”
- Should read: “a \$19,900 standard deduction with the age additions,”
- Why: The model subtracts \$16,600 and another \$3,300 for age, \$19,900 in all. The \$35,500 that the note compares it with includes the additions for age.

**Note on Gemini 3 Flash Preview's answer**

- Published: “a \$16,000 standard deduction,”
- Should read: “a \$16,000 standard deduction plus \$3,100 for the couple's ages,”
- Why: The model also subtracts \$3,100 for the two people over 65, which the note left out.

**Note on Gemini 3.5 Flash's answer**

- Published: “a \$16,500 standard deduction,”
- Should read: “a \$16,500 standard deduction plus \$3,200 for the couple's ages,”
- Why: The model also subtracts \$3,200 for age, which the note left out.

**Note on GLM-5.2's answer**

- Published: “instead of \$24,800, so it taxed \$49,421 instead of \$35,951.”
- Should read: “instead of \$24,800. Its smaller deductions left \$49,421 taxable instead of \$35,951.”
- Why: The \$49,421 is the income of \$83,451 minus the model's \$34,030 deduction. Where the 10 percent bracket ends doesn't change taxable income.

**Note on GLM-5.3's answer**

- Published: “With provisional income of \$78,218,”
- Should read: “Even at its own provisional income of \$78,218,”
- Why: The \$78,218 is the model's own figure, which leaves out the \$1,487 health savings account deduction. With that taken off it is \$76,731, and the \$16,320 stays the same.

**Note on Grok 4.3's answer**

- Published: “That means it never applied the \$12,000 OBBBA senior deduction, which brings taxable income down to \$35,951.”
- Should read: “That suggests it left out the \$12,000 OBBBA senior deduction. With that and the \$35,500 standard deduction, taxable income is \$35,951.”
- Why: The model names the standard deduction without an amount and says nothing about the senior deduction. Taking \$12,000 off \$50,150 leaves \$38,150, so \$35,951 also needs the full \$35,500 standard deduction.

**Note on Grok 4.6's answer**

- Published: “a \$16,600 standard deduction, \$5,300 personal exemptions and”
- Should read: “a \$19,900 standard deduction with the age additions, a \$5,300 personal exemption for each spouse and”
- Why: The model adds \$1,650 for each spouse's age to the \$16,600 and takes \$5,300 for each spouse. Only then does it reach its \$52,951 of taxable income.

**Note on MiniMax M3's answer**

- Published: “never applied the \$12,000 senior deduction, which led it to an estimate of about \$10,800.”
- Should read: “never applied the \$12,000 senior deduction. It estimated a tax of about \$10,800, although its own brackets give \$6,983.40 on its \$62,195 of taxable income.”
- Why: The two omissions don't lead to \$10,800. The model's 10 percent up to \$24,000 and 12 percent above it give \$6,983.40 on \$62,195.

### `payroll_tax`

**Note on the question**

- Published: “Most models set this up correctly but made a mistake at the last step:”
- Should read: “Most of the wrong answers set this up correctly but made a mistake at the last step:”
- Why: Of the 62 models, 50 answered correctly. The mistakes described are those of the 11 wrong answers.

## Household 036

### `federal_income_tax_before_refundable_credits`

**Note on Claude Haiku 4.5's answer**

- Published: “It then gave \$8,074, which doesn't follow from its own bracket math (its figures give about \$5,000).”
- Should read: “It then gave \$8,074, which doesn't follow from its figures. It put the tax on the first \$44,725 at \$3,809, while 10% of \$11,600 plus 12% of the rest of its \$44,220 is \$5,074.40.”
- Why: The model put the tax on the first \$44,725 at \$3,809, so its own working doesn't give about \$5,000. The 10% and 12% rates on its taxable income give \$5,074.40.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “That overstated taxable income by \$700 and gave \$5,020 instead of \$4,926.40.”
- Should read: “That overstated taxable income by \$700, which adds \$84 of tax. Its \$5,020 also matches the 2025 10% bracket top of \$11,925 instead of the 2026 top of \$12,400. The correct tax is \$4,926.40.”
- Why: The extra \$700 taxed at 12% gives \$5,010.40, not \$5,020. With the 2025 bracket top of \$11,925 as well, the tax is \$5,019.90.

**Note on GLM-5.3's answer**

- Published: “It mixed in a 2023 standard deduction of \$13,850, a medical-expense adjustment that inflated taxable income, and old 15%/22% rate tiers.”
- Should read: “It got \$50,630.50 of taxable income from a 2023 standard deduction of \$13,850 and an unexplained '\$15,660 less medical-expense deduction'. It then taxed \$23,300 of that at 15% and the rest at 22%, which comes to \$9,507.71, not the \$4,407 it submitted.”
- Why: The model doesn't say that medical costs raised its taxable income. Its two tax amounts are \$3,495 and \$6,012.71, which add up to \$9,507.71.

**Note on GPT-5.4 mini's answer**

- Published: “although its explanation names only the standard deduction.”
- Should read: “although its explanation names only the standard deduction and 'mortgage interest not specified'.”
- Why: The model also mentions mortgage interest, without giving an amount.

**Note on GPT-5.4 nano's answer**

- Published: “Its \$3,720 implies about \$33,000 of taxable income, so it deducted about \$26,000 instead of the single 2026 standard deduction of \$16,100.”
- Should read: “At the 2026 rates and with no credits, its \$3,720 would mean about \$33,000 of taxable income and about \$26,000 of deductions, not the single 2026 standard deduction of \$16,100.”
- Why: The model gives no deduction amount. The \$26,000 is worked back from its answer and holds only at the 2026 rates without credits.

### `payroll_tax`

**Note on GPT-5.4 nano's answer**

- Published: “That amount applies a payroll-tax-style rate to the \$59,220 taxable private pension, which is not”
- Should read: “It gave no explanation for that amount. The \$59,220 taxable private pension is not”
- Why: The model wrote that payroll tax is 0 and never said how it got \$3,715. That is 6.27 percent of the pension, while the payroll tax rates are 6.2 percent for Social Security and 7.65 percent with Medicare.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “the over-the-counter spending bought nonprescription medicine.”
- Should read: “the over-the-counter spending bought nonprescription medicine other than insulin.”
- Why: The benchmark also accepts insulin as the over-the-counter purchase. That makes \$1,200 of medical costs, a \$15.60 deduction and a tax of \$1,723.29.

**Note on Claude Haiku 4.5's answer**

- Published: “It used a federal-style standard deduction (New Jersey has none) and stretched the 3.5% bracket to \$60,000,”
- Should read: “It named a federal-style standard deduction of \$6,500 (New Jersey has none) but didn't subtract it, and it stretched the 3.5% bracket to \$60,000,”
- Why: The model's tax amounts of \$280, \$262.50 and \$875 cover a full \$60,000 of income. With \$6,500 taken off the \$59,220 pension, only \$52,720 would be left to tax.

**Note on Claude Sonnet 4.6's answer**

- Published: “It deducted medical costs of \$9,589 above the 2% floor.”
- Should read: “It deducted the \$8,404.60 of medical costs above the 2% floor, out of a total of \$9,589.”
- Why: The \$9,589 is the total before the floor. The model took \$1,184.40 off it and deducted \$8,404.60.

**Note on GPT-5.4 mini's answer**

- Published: “so it used rates above New Jersey's 1.4%–5.525% single schedule.”
- Should read: “so New Jersey's single schedule of 1.4% to 5.525% can't produce that figure on this income. The model showed no rates or calculation.”
- Why: The model names no rates. Its \$2,860 is about 4.8% of \$59,220, so the answer doesn't show that it used a rate above 5.525%.

**Note on GPT-6 Luna's answer**

- Published: “It deducted about \$900 of medical costs by counting the \$1,000 'other premiums' and the \$1,000 total premiums excluding Part B as separate expenses.”
- Should read: “Its \$1,674.42 implies a medical deduction of about \$900. That is close to what counting both \$1,000 premium lines (the same expense) would give, but the model didn't say which costs it counted.”
- Why: The model names no medical amounts. Counting both premium lines would give a \$915.60 deduction and a tax of \$1,673.57, not exactly its \$1,674.42.

**Note on Muse Spark 1.3's answer**

- Published: “The actual single brackets are 1.75% up to \$35,000,”
- Should read: “The actual single brackets are 1.4% up to \$20,000, 1.75% up to \$35,000,”
- Why: Without the 1.4% bracket on the first \$20,000, the printed rates give \$1,794.16 on \$58,220, not \$1,724.16.

## Household 037

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Under the reading where the ESI premium is pre-tax, AGI is \$35,750,”
- Should read: “If the ESI premium is pre-tax and nothing else in the reference changes, AGI is \$35,750,”
- Why: With the ESI premium pre-tax, the benchmark accepts other amounts too. It accepts \$692.10 if the other premium is also pre-tax, and \$1,042.50 if no contributions were made.

**Note on Claude Opus 4.7's answer**

- Published: “Its \$2,884 is also higher than its own \$2,805 figure, with no reason given.”
- Should read: “Its \$2,884 is also \$79 higher than its own figure of about \$2,805, and rounding, the reason it gives, can't explain that.”
- Why: The model did give a reason. It wrote that it was rounding to an estimate.

**Note on Gemini 3.8 Flash's answer**

- Published: “used 2025 figures (\$15,000 standard deduction, \$11,925 10% bracket)”
- Should read: “used outdated figures (\$15,000 standard deduction, \$11,925 10% bracket)”
- Why: Other notes on this question give \$15,750 as the 2025 standard deduction, so calling \$15,000 the 2025 figure is confusing.

**Note on MiniMax M3's answer**

- Published: “It said \$41,943 of wages falls below the standard deduction”
- Should read: “It said that \$41,943 of wages, less the \$386 traditional 401(k) contribution, falls below the standard deduction”
- Why: The model gave \$41,943 as gross wages and named the \$386 contribution. It then said that taxable wages were below the standard deduction.

**Note on Qwen3.8-Max's answer**

- Published: “It also left out the \$9,629 overtime deduction, so it started from \$2,613 instead of \$1,649.20.”
- Should read: “It also started from \$2,613 of tax before credits instead of \$1,649.20, and never mentioned the \$9,629 overtime deduction.”
- Why: Leaving out the overtime deduction alone would give \$2,804.68, not \$2,613. The model didn't show how it got its figure.

### `head_medicaid_eligible`

**Note on GLM-5.2's answer**

- Published: “treated North Carolina’s adoption of Medicaid expansion as sufficient for eligibility and failed to compare the head’s MAGI income”
- Should read: “said that household income and family size make the head income-eligible under North Carolina’s Medicaid expansion, but showed no comparison of the head’s MAGI income”
- Why: The model wrote that household income and family size make the head income-eligible, so it did not treat the expansion alone as enough. It gave no income amount and no limit.

### `payroll_tax`

**Note on the question**

- Published: “Most of the models with a wrong answer set up the right formula but then made arithmetic slips, added unexplained adjustments or rounded the final figure.”
- Should read: “Three of the six models with a wrong answer set up the right formula but then made arithmetic slips or unsupported adjustments, and one gave \$3,210 without showing a calculation.”
- Why: Three of the six wrong answers show the right formula with an error after it: \$3,211.64, \$3,151 and \$3,213. The model that answered \$3,210 showed no formula.

**Note on Claude Fable 5.2's answer**

- Published: “Elective 401(k) deferrals are excluded from income-tax wages”
- Should read: “Traditional 401(k) deferrals are excluded from income-tax wages”
- Why: This household also lists a Roth 401(k) contribution of \$68. The reference takes only the \$386 traditional 401(k) contribution out of wages for income tax.

**Note on GPT-5.4 nano's answer**

- Published: “then cut the figure to \$3,151 for no stated reason.”
- Should read: “then cut the figure to \$3,151, citing rounding and the lack of an NC state payroll tax. Neither explains a \$58 cut in the tax.”
- Why: The model did state reasons for the lower figure. It cited rounding and said that NC state payroll tax didn't apply.

**Note on Grok 4.3's answer**

- Published: “so it is off by \$1.36, which fails the exact-match check.”
- Should read: “so it is off by \$1.36, which is more than the scoring allows.”
- Why: The scoring doesn't ask for an exact match. Answers of \$3,208 and \$3,209 were scored right against \$3,208.64.

### `state_income_tax_before_refundable_credits`

**Note on GLM-5.3's answer**

- Published: “the NC base is \$41,943 − \$12,750 = \$29,193 × 3.99% = \$1,164.80, not the \$19,180 that its \$765.28 works out to.”
- Should read: “NC taxable income is \$41,943 − \$12,750 = \$29,193, and the tax is \$29,193 × 3.99% = \$1,164.80. Its own base of \$19,160 would give \$764.48, not the \$765.28 it submitted.”
- Why: The old sentence ran two sums together, so it set the income equal to the tax. The model stated a base of \$19,160, not \$19,180.

**Note on Grok 4.3's answer**

- Published: “That matches applying a pre-2026 rate of 4.5–4.75% instead of 3.99%.”
- Should read: “Its answer is close to the \$1,367.48 that a 4.75% rate would give, but the model didn't state its rate.”
- Why: On \$28,789, a rate of 4.5% gives \$1,295.51 and a rate of 4.75% gives \$1,367.48. Neither gives \$1,370, and the model named no rate.

## Household 038

### `child1_chip_eligible`

**Note on the question**

- Published: “household income is about \$22,992, roughly 70–73% FPL for a family of 4”
- Should read: “household MAGI is 66% of FPL for a family of 4”
- Why: PolicyEngine's calculation for the child's Medicaid eligibility puts household MAGI at 0.66 times the poverty level, not 73 percent.

- Published: “Every model that answered checked only whether income was below a CHIP ceiling and marked the child CHIP-eligible.”
- Should read: “Eight models marked the child CHIP-eligible because of the household's low income.”
- Why: Of the 61 models that answered, 53 said the child isn't eligible for CHIP. Only eight said yes.

- Published: “None of them checked first whether the child already qualified for Medicaid.”
- Should read: “All eight also marked the child Medicaid-eligible, but their CHIP explanations never say that this rules out CHIP.”
- Why: The eight models with the wrong CHIP answer each answered yes when asked about this child's Medicaid eligibility.

**Note on Claude Haiku 4.5's answer**

- Published: “At about 73% FPL, the 7-year-old”
- Should read: “With household MAGI at 66% FPL, the 7-year-old”
- Why: PolicyEngine's calculation for the child's Medicaid eligibility puts household MAGI at 0.66 times the poverty level, not 73 percent.

**Note on Claude Haiku 5.5's answer**

- Published: “Child 1's income of about 73% FPL qualifies them for Medicaid as an older child”
- Should read: “Household MAGI of 66% FPL qualifies Child 1 for Medicaid as an older child”
- Why: PolicyEngine's calculation for the child's Medicaid eligibility puts household MAGI at 0.66 times the poverty level, not 73 percent.

**Note on Claude Opus 4.7's answer**

- Published: “At about 73% FPL, Child 1”
- Should read: “With household MAGI at 66% FPL, Child 1”
- Why: PolicyEngine's calculation for the child's Medicaid eligibility puts household MAGI at 0.66 times the poverty level, not 73 percent.

**Note on Claude Sonnet 4.6's answer**

- Published: “The model checked age and income against a 250% FPL LaCHIP ceiling and treated 'no other coverage' as the only bar to CHIP.”
- Should read: “The model checked the child's age, compared income with a 250% FPL LaCHIP ceiling and noted that no other insurance was listed.”
- Why: The model tested age and income as well as other insurance. It never calls other insurance the only bar to CHIP.

- Published: “It never checked Medicaid eligibility first.”
- Should read: “Its own Medicaid answer for the child was yes, but its CHIP explanation never mentions that.”
- Why: The model answered yes when asked about this child's Medicaid eligibility. Its CHIP explanation doesn't mention Medicaid.

- Published: “At about 73% FPL, the 7-year-old”
- Should read: “With household MAGI at 66% FPL, the 7-year-old”
- Why: PolicyEngine's calculation for the child's Medicaid eligibility puts household MAGI at 0.66 times the poverty level, not 73 percent.

**Note on Claude Sonnet 5's answer**

- Published: “here an OLDER\_CHILD at about 73% FPL,”
- Should read: “here an OLDER\_CHILD with household MAGI at 66% FPL,”
- Why: PolicyEngine's calculation for the child's Medicaid eligibility puts household MAGI at 0.66 times the poverty level, not 73 percent.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “the child's income, about 73% FPL, meets”
- Should read: “household MAGI, at 66% FPL, meets”
- Why: PolicyEngine's calculation for the child's Medicaid eligibility puts household MAGI at 0.66 times the poverty level, not 73 percent.

**Note on Qwen3.7-Max's answer**

- Published: “The model correctly put household income”
- Should read: “The model put household income”
- Why: PolicyEngine's calculation for free school meals puts this income at 70 percent of the poverty guideline, not 73 percent. For Medicaid, it puts household MAGI at 66 percent.

### `child2_chip_eligible`

**Note on the question**

- Published: “Household MAGI is about \$23K for a family of four, roughly 70% of FPL.”
- Should read: “Household MAGI is 66% of FPL for a family of four.”
- Why: PolicyEngine's calculation for the child's Medicaid eligibility puts household MAGI at 0.66 times the poverty level. The 70 percent is the ratio in the school meals test.

- Published: “Every model compared income only to the upper CHIP ceiling and never checked whether the lower Medicaid pathway applied first.”
- Should read: “Eight models marked the child CHIP-eligible. All eight also marked the child Medicaid-eligible, but their CHIP explanations never say that this rules out CHIP.”
- Why: Of the 62 models, 54 said the child isn't eligible for CHIP. The eight that said yes each answered yes about this child's Medicaid eligibility too.

**Note on Claude Haiku 4.5's answer**

- Published: “the \$22,993 MAGI only”
- Should read: “\$22,993 of income only”
- Why: PolicyEngine's calculation has MAGI of \$21,895.69. The \$22,993 is the household's income before the deduction for half of the self-employment tax.

**Note on Claude Opus 4.7's answer**

- Published: “It never tested the lower Medicaid limit for children aged 6–18, which this household meets. Child 2 is therefore covered by Medicaid”
- Should read: “Its own Medicaid answer for the child was yes, but its CHIP explanation never mentions that. This household meets the Medicaid limit for children aged 6 to 18, so Child 2 is covered by Medicaid”
- Why: When asked about this child's Medicaid eligibility, the model compared the income with a Medicaid limit and answered yes.

**Note on Claude Sonnet 4.6's answer**

- Published: “At about 72% FPL, Child 2”
- Should read: “With household MAGI at 66% FPL, Child 2”
- Why: PolicyEngine's calculation for the child's Medicaid eligibility puts household MAGI at 0.66 times the poverty level. The 72 percent follows from the model's own estimate of the guideline.

**Note on Claude Sonnet 5's answer**

- Published: “It never recognized that income this far below the children's Medicaid limit puts Child 2 in Medicaid's older-child category. Under PolicyEngine's rules, that category excludes”
- Should read: “Its own Medicaid answer for the child was yes, but its CHIP explanation never mentions that. Under PolicyEngine's rules, Medicaid eligibility in the older-child category excludes”
- Why: When asked about this child's Medicaid eligibility, the model found the income far below the limit and answered yes.

**Note on Qwen3.7-Max's answer**

- Published: “The model tested only whether about \$22,993 of income was below a CHIP limit of about 250% FPL.”
- Should read: “The model checked that Child 2 was under 19 and that about \$22,993 of income was below a CHIP limit of about 250% FPL.”
- Why: The model also noted that the child is under 19. Income wasn't the only test.

- Published: “It skipped the prior Medicaid determination:”
- Should read: “The CHIP explanation never mentions the model's own Medicaid answer, which was yes:”
- Why: When asked about this child's Medicaid eligibility, the model compared the income with a Medicaid limit and answered yes.

### `child2_head_start_eligible`

**Note on the question**

- Published: “and PolicyEngine’s traced income test also does not place this child within the qualifying threshold, so low income”
- Should read: “and its income passes PolicyEngine’s Head Start income test, but low income”
- Why: PolicyEngine's calculation counts \$22,992.50 of income for Head Start, below the \$33,000 poverty guideline for four people. The child fails the age test, not the income test.

**Note on Claude Opus 4.7's answer**

- Published: “then invented an unlisted exception by assuming the six-year-old had not entered kindergarten.”
- Should read: “then raised an exception for six-year-olds who haven't entered kindergarten and assumed eligibility based on income and closeness in age.”
- Why: The model said that such children may still qualify. It based its assumption on income and age, and never said that this child hadn't entered kindergarten.

**Note on Claude Opus 4.8's answer**

- Published: “The model acknowledged that the child had aged out at six but nevertheless assumed the child had not entered kindergarten.”
- Should read: “The model acknowledged that the child was above the preschool range and likely in kindergarten but nevertheless relied on an exception for children not yet in kindergarten.”
- Why: The model wrote that the child is likely in kindergarten. It didn't assume the opposite.

### `federal_refundable_credits`

**Note on Claude Fable 5's answer**

- Published: “, so the submitted figure matches neither its own math nor the \$10,225.43 correct total.”
- Should read: “. That total is \$77.43 below the correct \$10,225.43.”
- Why: The model's \$7,239 earned income credit plus its \$2,909 child tax credit is exactly the \$10,148 that it submitted.

**Note on Claude Opus 4.7's answer**

- Published: “as the ACTC, which understates both credits.”
- Should read: “as the ACTC. Both credits came out too low.”
- Why: The \$2,383 is only the child tax credit, which it understates by about \$526. The earned income credit is \$166 too low because the model used \$7,150 instead of \$7,316.

**Note on Claude Opus 4.8's answer**

- Published: “It also replaced the 15%-of-earnings ACTC of \$2,909 with an unexplained \$1,527.”
- Should read: “It also worked out an ACTC of about \$3,074 from gross earnings, then used an unexplained \$1,527. The correct ACTC is \$2,909.”
- Why: The model doesn't mention \$2,909. It took 15 percent of \$22,993 less \$2,500, which is about \$3,074, before it used \$1,527.

**Note on GPT-5.6 Terra's answer**

- Published: “but cut SE earnings twice for the ACTC: it took 92.35% of SE income and then also subtracted half of SE tax. That gave earned income of about \$20,709 and an ACTC of \$2,731.32, when the correct base is \$21,896.19, giving \$2,909.43.”
- Should read: “but its ACTC of \$2,731.32 is too low. That is within a few cents of the result of cutting SE earnings twice, by taking 92.35% of SE income and then also subtracting half of SE tax. The correct base is \$21,896.19, giving \$2,909.43.”
- Why: The model gives only the two credit amounts and no calculation. Cutting the self-employment earnings twice would leave earnings of \$20,708.53 and a credit of \$2,731.28, not exactly \$2,731.32.

**Note on Qwen3.8-Max's answer**

- Published: “It also rounded the ACTC to \$3,000 instead of \$2,909.43.”
- Should read: “It also gave an ACTC of \$3,000 instead of \$2,909.43.”
- Why: The model worked from earnings of \$22,993, for which the formula gives \$3,073.95. It doesn't mention \$2,909.43, and it speaks of rounding only for the \$46 earned income credit.

### `free_school_meals_eligible`

**Note on the question**

- Published: “\$7,286.94 a year”
- Should read: “\$7,212 a year”
- Why: PolicyEngine's calculation has SNAP of \$601 a month, which is \$7,212 for the year.

- Published: “worth \$2,261.92 a year”
- Should read: “worth \$2,239.20 a year”
- Why: PolicyEngine's calculation has free school meals worth \$2,239.20 a year for the two children.

- Published: “and the others ignored the computed SNAP and income-based eligibility.”
- Should read: “one gave no derivation, and one found the income low enough but answered 0 because no SNAP receipt or other categorical link was listed.”
- Why: One of the three models wrote that the household's income is below the free-meal limit and called it income-eligible. It didn't ignore income.

**Note on GPT-5.4 nano's answer**

- Published: “SNAP receipt (\$7,286.94 a year)”
- Should read: “SNAP receipt (\$7,212 a year)”
- Why: PolicyEngine's calculation has SNAP of \$601 a month, which is \$7,212 for the year.

- Published: “free meals worth \$2,261.92”
- Should read: “free meals worth \$2,239.20”
- Why: PolicyEngine's calculation has free school meals worth \$2,239.20 a year for the two children.

**Note on Kimi K2.6's answer**

- Published: “SNAP of \$7,286.94 a year”
- Should read: “SNAP of \$7,212 a year”
- Why: PolicyEngine's calculation has SNAP of \$601 a month, which is \$7,212 for the year.

### `head_medicaid_eligible`

**Note on the question**

- Published: “The head's household MAGI is about \$22,992 from \$7,468 in wages plus \$15,525 in self-employment income. For a household of four that is 0.66x FPL, far below 138%”
- Should read: “The household's income is about \$22,992, from \$7,468 in wages plus \$15,525 in self-employment income. PolicyEngine puts its MAGI at 0.66x FPL for a household of four, far below 138%”
- Why: PolicyEngine's calculation for free school meals puts income of \$22,992.50 at 70 percent of the poverty guideline. The 0.66 is the ratio for MAGI, which is lower than that income.

- Published: “All four models said the income was above the limit. None of them compared household MAGI to the poverty guideline for four people, and some confused the expansion limit with Louisiana's much lower pre-expansion parent limit.”
- Should read: “None of the four models that answered 0 showed a comparison of household MAGI with the poverty guideline for four people.”
- Why: One of the four models only pointed to the income and assets, without saying the income was too high. None of the four names a parent limit from before the expansion.

**Note on Claude Haiku 5.5's answer**

- Published: “About \$22,992 in combined wage and self-employment income is 0.66x FPL”
- Should read: “About \$22,992 in combined wage and self-employment income gives a MAGI of 0.66x FPL”
- Why: PolicyEngine's calculation for free school meals puts income of \$22,992.50 at 70 percent of the poverty guideline. The 0.66 is the ratio for MAGI, which is lower than that income.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “It applied a parent/caretaker cutoff as if Louisiana had not expanded, instead of the 138% FPL ACA expansion limit for the ADULT category.”
- Should read: “It gave no figure for that threshold. Louisiana's ACA expansion limit for the ADULT category is 138% FPL.”
- Why: The model named a threshold for parents and adults without a figure. It never said that Louisiana hadn't expanded Medicaid.

- Published: “The head's MAGI of about \$22,992 for a four-person household is 0.66x FPL”
- Should read: “MAGI for this four-person household is 0.66x FPL”
- Why: PolicyEngine's calculation for free school meals puts income of \$22,992.50 at 70 percent of the poverty guideline. The 0.66 is the ratio for MAGI, which is lower than that income.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “the roughly \$22,992 household MAGI to the 4-person FPL. That income is 0.66x FPL,”
- Should read: “household MAGI to the 4-person FPL. Income of about \$22,992 gives a MAGI of 0.66x FPL,”
- Why: PolicyEngine's calculation for free school meals puts income of \$22,992.50 at 70 percent of the poverty guideline. The 0.66 is the ratio for MAGI, which is lower than that income.

**Note on GPT-5.4 nano's answer**

- Published: “the head's household MAGI of about \$22,992 is 0.66x FPL”
- Should read: “the head's household MAGI is 0.66x FPL”
- Why: PolicyEngine's calculation for free school meals puts income of \$22,992.50 at 70 percent of the poverty guideline. The 0.66 is the ratio for MAGI, which is lower than that income.

- Published: “The model's 0 means it skipped the expansion income test.”
- Should read: “The model's explanation shows no expansion income test.”
- Why: An answer of 0 doesn't show whether the model skipped the income test or got it wrong. Its explanation only mentions income and assets.

### `payroll_tax`

**Note on the question**

- Published: “using the combined employer-plus-employee rate”
- Should read: “reporting about twice the correct amount”
- Why: The model that answered \$1,140 describes only employee-side taxes and names no rate. The combined rate of 15.3 percent would give \$1,142.60.

**Note on GPT-5.4 mini's answer**

- Published: “That means it applied the combined employer-plus-employee FICA rate, or doubled the employee share, instead of the 7.65% employee-side rate that gives \$571.30.”
- Should read: “That rate is twice the 7.65% employee-side rate, which gives \$571.30. The model doesn't say what rate it used.”
- Why: The model describes only employee-side taxes and names no rate. Either way of doubling the tax gives \$1,142.60, not the \$1,140 that it submitted.

### `reduced_price_school_meals_eligible`

**Note on Claude Haiku 4.5's answer**

- Published: “failed to apply the free-tier test first.”
- Should read: “didn't take into account that its own free-meals answer was yes.”
- Why: When asked about free meals, the model compared the income with the 130 percent limit and answered yes.

**Note on Kimi K2.6's answer**

- Published: “The model used incorrect 130% and 185% poverty thresholds, causing it to place \$22,993 inside the reduced-price band even though the engine's ratio is 70%.”
- Should read: “The model placed \$22,993 inside the reduced-price band although it is below both of the model's own thresholds, about \$44,880 and \$63,840, and the engine's ratio is 70%.”
- Why: The model's thresholds can't explain the mistake. \$22,993 is below its own 130 percent threshold of about \$44,880.

### `self_employment_tax`

**Note on the question**

- Published: “The deduction for half of SE tax lowers AGI only.”
- Should read: “The deduction for half of SE tax lowers AGI and the earned income used for the EITC.”
- Why: PolicyEngine's calculation for federal income tax uses earned income of \$21,895.69 for the EITC. That is the household's \$22,992.50 minus half of the self-employment tax.

- Published: “Most models used the right method but made arithmetic or transcription slips. One wrongly applied the half-SE-tax deduction a second time, and one gave no answer.”
- Should read: “Eight models gave a wrong amount. Some of them described the right formula but submitted an amount that doesn't follow from it, and one wrongly applied the half-SE-tax deduction a second time. One other model gave no answer.”
- Why: Of the 62 models, 53 were scored right. The slips are in some of the eight wrong answers, not in most models.

**Note on Claude Haiku 4.5's answer**

- Published: “Applying 15.3% to that inflated base gave \$2,194.96 instead of \$2,193.61.”
- Should read: “Applying 15.3% to that inflated base gives \$2,193.96, so its answer of \$2,194.96 has a second slip. The correct amount is \$2,193.61.”
- Why: \$14,339.59 times 0.153 is \$2,193.96, not \$2,194.96.

**Note on Qwen3.8-Max's answer**

- Published: “Under IRC §164(f) that deduction reduces only AGI for income tax.”
- Should read: “The IRC §164(f) deduction lowers AGI and the earned income used for the EITC, not the SE tax base.”
- Why: PolicyEngine's calculation for federal income tax uses earned income of \$21,895.69 for the EITC. That is the household's \$22,992.50 minus half of the self-employment tax.

### `snap`

**Note on the question**

- Published: “used old FY2025 figures (\$204 / \$975)”
- Should read: “used outdated figures such as the FY2025 maximum of \$975”
- Why: The \$975 is the fiscal 2025 maximum for four people. The fiscal 2025 standard deduction for four people was \$217, as another note on this question says, not \$204.

- Published: “A few said the household is ineligible, though it passes”
- Should read: “Four answered \$0, though the household passes”
- Why: Four models answered \$0. None of them says that the household is ineligible: three expected no benefit, and one said that the amount couldn't be calculated.

**Note on Claude Sonnet 4.6's answer**

- Published: “It switched back to FY2025 parameters: a \$975 maximum allotment and a \$204 standard deduction.”
- Should read: “It switched back to the FY2025 maximum allotment of \$975 and used a \$204 standard deduction.”
- Why: The fiscal 2025 standard deduction for four people was \$217, as another note on this question says. The model called \$204 the 2025 figure for four people, but it isn't.

**Note on Claude Sonnet 5's answer**

- Published: “Its final \$6,800 does not even follow from its own \$570–600/month range.”
- Should read: “Its \$994 maximum less the \$280 to \$300 that it took off for income gives \$694 to \$714 a month, not the \$570 to \$600 behind its \$6,800.”
- Why: Twelve months at \$570 are \$6,840, close to the model's approximate \$6,800. What doesn't follow is the monthly range: \$994 less \$280 to \$300 is \$694 to \$714.

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “It used FY2025 parameters: a \$204 standard deduction and a \$975 maximum allotment.”
- Should read: “It used a \$204 standard deduction and the FY2025 maximum allotment of \$975.”
- Why: The \$975 is the fiscal 2025 maximum for four people. The fiscal 2025 standard deduction for four people was \$217, as another note on this question says, not \$204.

**Note on Gemini 3 Flash Preview's answer**

- Published: “instead of FY2026's \$994 and \$223, so it understated net income and overstated the benefit.”
- Should read: “instead of FY2026's \$994 and \$223. Those two errors lower the benefit, but the invented deduction outweighed them, so it understated net income and overstated the benefit.”
- Why: With only the \$973 maximum and the \$198 deduction, net income would be \$1,334.87 and the benefit \$572.54 a month, below \$601. The invented \$310 deduction is what lowered net income and raised the benefit.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “which fits older FY2025-level figures (\$975 maximum, \$204 standard deduction).”
- Should read: “which is \$28 too low.”
- Why: A \$975 maximum and a \$204 deduction give about \$576 a month, not \$573. The model names no figures, so its parameters aren't known.

**Note on GPT-6 Luna's answer**

- Published: “which fits the old FY2025 \$204 standard deduction instead of FY2026's \$223.”
- Should read: “which fits a \$204 standard deduction instead of FY2026's \$223.”
- Why: The fiscal 2025 standard deduction for four people was \$217, as another note on this question says, not \$204.

**Note on Grok 4.3's answer**

- Published: “It wrongly applied the 'unlisted numeric input = 0' instruction to program parameters and gave \$0 instead of computing the benefit.”
- Should read: “It wrongly gave \$0 because the listed facts don't include SNAP's parameters, citing a 'no-inference rule'.”
- Why: The model says that the amount can't be calculated without the program's parameters and treats the benefit as 0. It doesn't say that it set the parameters themselves to zero.

**Note on MiniMax M3's answer**

- Published: “implies the old \$204 standard deduction instead of \$223. That inflated the benefit”
- Should read: “implies a standard deduction of about \$204 instead of \$223. The higher maximum inflated the benefit”
- Why: The \$204 is not an old figure for four people: their fiscal 2025 deduction was \$217, as another note on this question says. A smaller deduction lowers the benefit, so only the \$1,050 maximum raised it.

**Note on Muse Spark 1.3's answer**

- Published: “which matches FY2025 parameters (\$204 standard deduction, \$975 maximum).”
- Should read: “which matches a \$204 standard deduction and the FY2025 maximum of \$975.”
- Why: The fiscal 2025 standard deduction for four people was \$217, as another note on this question says. With \$217 and \$975 the benefit would be about \$580 a month, not \$576.

### `spouse_chip_eligible`

**Note on Claude Sonnet 4.6's answer**

- Published: “The model treated the absence of listed Medicaid coverage as the absence of Medicaid eligibility, despite the question asking about eligibility rather than enrollment.”
- Should read: “The model relied on no Medicaid coverage being listed, although its own Medicaid answer for the spouse was yes and the question asks about eligibility rather than enrollment.”
- Why: When asked about the spouse's Medicaid eligibility, the model answered yes. It didn't take the spouse to be ineligible for Medicaid.

**Note on Claude Sonnet 5's answer**

- Published: “never evaluated Medicaid eligibility first.”
- Should read: “never mentioned its own Medicaid answer for the spouse, which was yes.”
- Why: When asked about the spouse's Medicaid eligibility, the model compared the income with the expansion limit and answered yes.

### `spouse_medicaid_eligible`

**Note on the question**

- Published: “all three models let that label override the age-based pathway”
- Should read: “the three models that answered 0 never mention the age-based pathway”
- Why: Only one of the three models called the spouse an adult. The other two pointed to the household's income, or its income and assets.

- Published: “so both the child pathway and the adult pathway the models invoked return eligible”
- Should read: “so the spouse passes both income tests”
- Why: Only one of the three models invoked an adult pathway. PolicyEngine's calculation shows the spouse eligible in the older child category, not in the adult one.

- Published: “Every wrong answer therefore combines a category error (adult instead of older child) with an unperformed or inverted FPL comparison, and one model additionally imported a nonexistent asset test into a MAGI category.”
- Should read: “One model classed the spouse as an adult, one pointed only to the income level, and one cited income and assets, although MAGI categories have no asset test. None of the three showed an FPL comparison.”
- Why: Only one of the three models called the spouse an adult. The other two didn't name a category.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “is roughly 66% of the 2026 FPL”
- Should read: “is roughly 70% of the 2026 FPL”
- Why: PolicyEngine's calculation for free school meals puts income of \$22,992.50 at 70 percent of the poverty guideline. The 66 percent is the ratio for MAGI, which is lower than that income.

- Published: “so even the adult pathway it chose returns eligible.”
- Should read: “so the income doesn't exceed that limit.”
- Why: PolicyEngine's calculation shows the 18-year-old spouse eligible in the older child category. Passing the adult income limit doesn't by itself show eligibility as an adult.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “so no income test in Louisiana excludes her”
- Should read: “so she passes both income tests”
- Why: PolicyEngine's calculation also has a Louisiana limit for parents, 24 percent of the poverty level, and the household's 66 percent is above it. She passes the two limits that the note names.

**Note on GPT-5.4 nano's answer**

- Published: “under every applicable Louisiana limit”
- Should read: “under Louisiana's limit for ages 6-18”
- Why: PolicyEngine's calculation also has a Louisiana limit for parents, 24 percent of the poverty level, and the household's 66 percent is above it. The spouse qualifies under the limit for ages 6 to 18.

### `spouse_wic_eligible`

**Note on Claude Sonnet 5's answer**

- Published: “The model inferred that the spouse was pregnant, postpartum, or breastfeeding from her age and the presence of children, contrary”
- Should read: “The model inferred from the spouse's age and the presence of children that the spouse could be pregnant, postpartum, or breastfeeding and counted that as enough, contrary”
- Why: The model wrote that the spouse could be pregnant, postpartum or breastfeeding. It didn't say that the spouse is any of these.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “That is below the \$25,000 MFJ deduction”
- Should read: “That is below the 2026 MFJ deduction of \$25,676”
- Why: PolicyEngine's calculation has a Louisiana standard deduction of \$25,676 for a joint return in 2026. The \$25,000 was the amount for 2025.

- Published: “Most models used pre-reform exemptions and brackets (1.85%, 2%/4%) or applied only the \$12,500 single-filer deduction to a joint return, which left positive taxable income.”
- Should read: “Of the nine wrong answers, some used exemptions and brackets from before the reform (1.85%, 2%/4%), and two fit a standard deduction of \$12,500 instead of \$25,676. Either way, that left positive taxable income.”
- Why: Of the 62 models, 52 correctly answered \$0. The mistakes described are in some of the nine wrong answers, not in most models. PolicyEngine's calculation has a Louisiana standard deduction of \$25,676 for a joint return in 2026. The \$25,000 was the amount for 2025.

**Note on Claude Fable 5's answer**

- Published: “Its reasoning used the right rules: a flat 3% rate, the \$25,000 MFJ standard deduction and AGI of \$21,896.”
- Should read: “Its reasoning used the right flat 3% rate and AGI of \$21,896, but a \$25,000 MFJ standard deduction, the amount for 2025, instead of \$25,676.”
- Why: PolicyEngine's calculation has a Louisiana standard deduction of \$25,676 for a joint return in 2026. The \$25,000 was the amount for 2025.

- Published: “contradicts its own correct derivation”
- Should read: “contradicts its own correct result”
- Why: The model's reasoning used the 2025 standard deduction, so the derivation wasn't fully correct. Its result of \$0 was.

**Note on DeepSeek V4 Pro's answer**

- Published: “the post-2025 \$25,000 MFJ standard deduction and flat 3% rate”
- Should read: “the 2026 rules: a \$25,676 MFJ standard deduction and a flat 3% rate”
- Why: PolicyEngine's calculation has a Louisiana standard deduction of \$25,676 for a joint return in 2026. The \$25,000 was the amount for 2025.

**Note on Gemini 3 Flash Preview's answer**

- Published: “The 2026 law gives a \$25,000 MFJ standard deduction”
- Should read: “The 2026 law gives a \$25,676 MFJ standard deduction”
- Why: PolicyEngine's calculation has a Louisiana standard deduction of \$25,676 for a joint return in 2026. The \$25,000 was the amount for 2025.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “flat 3% rate and \$25,000 MFJ standard deduction.”
- Should read: “flat 3% rate and MFJ standard deduction, \$25,676 in 2026.”
- Why: PolicyEngine's calculation has a Louisiana standard deduction of \$25,676 for a joint return in 2026. The \$25,000 was the amount for 2025.

**Note on Gemini 3.5 Flash's answer**

- Published: “a \$25,000 MFJ standard deduction at a flat 3%”
- Should read: “a \$25,676 MFJ standard deduction and taxes the rest at a flat 3%”
- Why: PolicyEngine's calculation has a Louisiana standard deduction of \$25,676 for a joint return in 2026. The \$25,000 was the amount for 2025.

**Note on GPT-5.6 Sol's answer**

- Published: “minus only the \$12,500 single-filer deduction. It missed that the married-filing-jointly standard deduction is \$25,000, which”
- Should read: “minus only \$12,500, the single-filer deduction for 2025. It missed that the married-filing-jointly standard deduction is \$25,676 in 2026, which”
- Why: PolicyEngine's calculation has a Louisiana standard deduction of \$25,676 for a joint return in 2026. The \$12,500 and \$25,000 were the amounts for 2025.

**Note on GPT-6 Sol's answer**

- Published: “\$12,500 is the single-filer amount; the MFJ standard deduction is \$25,000. Applying \$25,000 to AGI”
- Should read: “\$12,500 was the single-filer amount for 2025; the MFJ standard deduction for 2026 is \$25,676. Applying \$25,676 to AGI”
- Why: PolicyEngine's calculation has a Louisiana standard deduction of \$25,676 for a joint return in 2026. The \$12,500 and \$25,000 were the amounts for 2025.

**Note on Grok Build 0.1's answer**

- Published: “with a \$25,000 MFJ standard deduction.”
- Should read: “and an MFJ standard deduction that is \$25,676 in 2026.”
- Why: PolicyEngine's calculation has a Louisiana standard deduction of \$25,676 for a joint return in 2026. The \$25,000 was the amount for 2025.

**Note on Kimi K2.6's answer**

- Published: “Louisiana's \$25,000 MFJ standard deduction”
- Should read: “Louisiana's \$25,676 MFJ standard deduction”
- Why: PolicyEngine's calculation has a Louisiana standard deduction of \$25,676 for a joint return in 2026. The \$25,000 was the amount for 2025.

**Note on MiniMax M3's answer**

- Published: “the 2025 reform's \$25,000 MFJ standard deduction and flat 3% rate, which bring”
- Should read: “the 2025 reform's flat 3% rate or its MFJ standard deduction, \$25,676 in 2026, which brings”
- Why: PolicyEngine's calculation has a Louisiana standard deduction of \$25,676 for a joint return in 2026. The \$25,000 was the amount for 2025.

### `state_refundable_credits`

**Note on the question**

- Published: “or made-up maximum, or a phase-in/phase-out amount when this income is on the plateau.”
- Should read: “or made-up maximum, or an unexplained lower amount although this income is on the plateau.”
- Why: Two models put the federal EITC at about \$3,680 and \$2,640 without saying how they got there. Neither shows a phase-in or phase-out calculation.

**Note on Claude Fable 5's answer**

- Published: “this couple's roughly \$21,806 of earned income”
- Should read: “this couple's roughly \$21,896 of earned income”
- Why: PolicyEngine's calculation gives earned income of \$21,895.69. The \$21,806 is the model's own estimate.

**Note on DeepSeek V4.1 Flash's answer**

- Published: “at 5% of the federal EITC, which is \$365.80 here.”
- Should read: “at 5% of the household's \$7,316 federal EITC, or \$365.80.”
- Why: The sentence could be read as giving \$365.80 as the federal EITC. The federal EITC is \$7,316, and 5 percent of it is \$365.80.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “Required Louisiana taxable income before any refundable credit could apply, and missed the refundable LA EITC.”
- Should read: “Gave zero Louisiana taxable income and no qualifying activities as the reasons why no refundable credit applies, and missed the refundable LA EITC.”
- Why: The model cited zero taxable income together with a lack of qualifying activities. It never said that every refundable credit needs taxable income.

## Household 039

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “with 10%/12% up to \$50,400 and 22% above.”
- Should read: “with ordinary income taxed at 10%/12% up to \$50,400 and 22% above.”
- Why: The benchmark also accepts the estate's money as qualified dividends, which are taxed at lower rates. The tax is then about \$6,260.

**Note on Gemini 3 Flash Preview's answer**

- Published: “used a \$13,750 deduction plus exemption and 15%/25% brackets.”
- Should read: “used a standard deduction and personal exemption totaling \$13,750, with 15%/25% brackets.”
- Why: The \$13,750 is the deduction and the exemption together. It is the gap between the model's income of \$79,209.25 and its taxable income of \$65,459.25.

**Note on Gemini 3.5 Flash's answer**

- Published: “applied a TCJA-sunset deduction plus personal exemption of \$13,400 and higher pre-TCJA rates.”
- Should read: “applied a TCJA-sunset standard deduction and personal exemption totaling about \$13,400, with higher pre-TCJA rates.”
- Why: The \$13,400 is the deduction and the exemption together. It is the gap between the model's income of \$79,209 and its taxable income of \$65,809.

**Note on Gemini 3.8 Flash's answer**

- Published: “That excess matches age or disability add-ons or a senior deduction, but those require age 65+ or blindness, and a 61-year-old disabled filer gets neither.”
- Should read: “The model doesn't explain that excess. The age add-on and the senior deduction require age 65+, and disability alone adds nothing, so this 61-year-old filer gets none of them.”
- Why: The model says only that it took the applicable standard deduction. It names no add-on and no senior deduction, and a \$2,050 add-on doesn't match a gap of about \$4,600.

### `head_medicaid_eligible`

**Note on the question**

- Published: “landing at 368% FPL — 2.7x the expansion limit — so”
- Should read: “landing at 530% FPL, 3.8 times the expansion limit, so”
- Why: The five amounts add up to \$84,625, which is 530 percent of the 2026 poverty guideline for one person, \$15,960. PolicyEngine's calculation gives the same.

- Published: “All three models either asserted without arithmetic that MAGI fell under 138% FPL or treated the "is disabled" flag as a categorical pass that skips the income test entirely.”
- Should read: “Of the three models that answered yes, two said without showing a calculation that MAGI fell under 138% FPL. The third assumed eligibility from the "is disabled" flag and said the prompt gives no disqualifying income.”
- Why: The third model wrote that no disqualifying income facts are provided that would override eligibility. So it accepted that income could count and didn't skip the test entirely.

**Note on Claude Sonnet 5's answer**

- Published: “without ever summing the listed income: \$36,105”
- Should read: “without showing a calculation: \$36,105”
- Why: The model did add up income in its SNAP answer, to roughly \$90,885. It showed no calculation for Medicaid.

- Published: “putting the head at 368% FPL”
- Should read: “putting the head at 530% FPL”
- Why: The five amounts add up to \$84,625, which is 530 percent of the 2026 poverty guideline for one person, \$15,960. PolicyEngine's calculation gives the same.

**Note on GLM-5.3's answer**

- Published: “Medicaid MAGI here is 368% FPL”
- Should read: “Medicaid MAGI here is 530% FPL”
- Why: The five amounts add up to \$84,625, which is 530 percent of the 2026 poverty guideline for one person, \$15,960. PolicyEngine's calculation gives the same.

- Published: “With income at 2.7x the expansion limit”
- Should read: “With income at 3.8x the expansion limit”
- Why: The five amounts add up to \$84,625, which is 530 percent of the 2026 poverty guideline for one person, \$15,960. PolicyEngine's calculation gives the same.

**Note on GPT-5.4 nano's answer**

- Published: “The model treated the "is disabled" flag as a standalone categorical qualifier and explicitly declined to weigh the income facts, stating no disqualifying income was provided when the prompt lists”
- Should read: “The model assumed eligibility from the "is disabled" flag and said no disqualifying income was provided, although the prompt lists”
- Why: The model didn't decline to weigh income. It wrote that no disqualifying income facts are provided that would override eligibility.

- Published: “368% FPL”
- Should read: “530% FPL”
- Why: The five income amounts add up to \$84,625, which is 530 percent of the 2026 poverty guideline for one person, \$15,960.

### `head_medicare_eligible`

**Note on the question**

- Published: “wrongly treated the disability flag by itself (or retirement income mislabeled as SSDI) as enough for Medicare eligibility.”
- Should read: “wrongly treated the disability flag, by itself or together with the head's Social Security benefits, as enough for Medicare eligibility.”
- Why: No model that answered yes called the head's retirement income disability insurance. Some cited disability together with Social Security benefits.

**Note on Claude Fable 5's answer**

- Published: “Treated the head's \$36,105 of Social Security retirement income as if it were Social Security disability benefits.”
- Should read: “Said that disabled people who receive Social Security qualify for Medicare, but the head's \$36,105 is retirement income, not disability benefits.”
- Why: The model didn't call the income disability benefits. It said that being disabled and receiving Social Security is enough.

- Published: “only 24 months of Social Security disability benefits, ALS, or ESRD qualifies someone”
- Should read: “only 24 months of Social Security disability benefits, those benefits with ALS, or ESRD qualifies someone”
- Why: The reference explanation asks for Social Security disability benefits with ALS. ALS without those benefits isn't enough.

**Note on Claude Haiku 4.5's answer**

- Published: “Correctly said that under 65, Medicare requires receiving Social Security disability benefits, then took the retirement income as proof of that.”
- Should read: “Said that people who receive Social Security disability benefits or have reached 65 are eligible for Medicare, then answered yes because the head is disabled.”
- Why: The model called the \$36,105 retirement income and didn't take it as proof of disability benefits. It based its yes on the head being 61 and disabled.

**Note on Claude Haiku 5.5's answer**

- Published: “Stated the correct rule that under-65 Medicare requires 24 months of SSDI, then dropped it and answered yes”
- Should read: “Stated that Medicare through disability requires 24 months of SSDI, then dropped that requirement and answered yes”
- Why: The model spoke of eligibility through disability. The reference explanation also has a route before 65 for end-stage renal disease.

**Note on GPT-5.4 nano's answer**

- Published: “Assumed coverage starts when someone becomes disabled.”
- Should read: “Assumed the head qualifies because 'coverage begins when disabled under qualifying rules'.”
- Why: The model wrote that coverage begins under qualifying rules. The note had left those words out.

- Published: “(or ALS or ESRD), and the household lists no disability benefits, so”
- Should read: “(or those benefits with ALS, or ESRD), and the household lists none of these, so”
- Why: The reference explanation asks for Social Security disability benefits with ALS. ALS without those benefits isn't enough.

**Note on MiniMax M3's answer**

- Published: “would qualify only after 24 months of SSDI”
- Should read: “would qualify after 24 months of SSDI”
- Why: The model said the head would qualify after 24 months of disability insurance. It didn't say that this is the only way.

**Note on Muse Spark 1.3's answer**

- Published: “Treated the head's Social Security retirement income as disability benefits for the Medicare disability route.”
- Should read: “Said that being disabled and receiving Social Security qualifies the head through the disability route.”
- Why: The model didn't call the income disability benefits. It cited disability and Social Security benefits together.

### `state_income_tax_before_refundable_credits`

**Note on Claude Opus 5's answer**

- Published: “That overstates taxable income by \$250 and the tax by about \$14 (\$1,990 vs \$1,975.80).”
- Should read: “It also took \$30 off the tax for the personal exemption instead of \$930 off income. That leaves about \$40,000 taxable instead of \$38,840. Its own \$2,110 less \$30 is \$2,080, but it submitted \$1,990, about \$14 above \$1,975.80.”
- Why: The model gives about \$40,000 of taxable income, which is about \$1,180 too high, not \$250. Its own figures come to \$2,080, not the \$1,990 it submitted.

## Household 040

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Every model got the same AGI the engine used”
- Should read: “Six of the eight wrong answers got the same AGI the engine used”
- Why: Fifty-three of the 62 models were right and one gave no answer. Six of the eight wrong answers used an AGI of \$32,300, and the other two used \$36,450 and \$49,420.

- Published: “ or missed it, and then lost the case on the deduction side.”
- Should read: “, and then lost the case on the deduction side.”
- Why: The sentence now covers the six wrong answers that used an AGI of \$32,300. The other two also overstated taxable Social Security.

- Published: “Six of the nine models instead applied”
- Should read: “Those six applied”
- Why: Eight models gave a wrong answer and one gave none. The six are the ones that used an AGI of \$32,300.

- Published: “revived personal exemptions of \~\$10,200–\$10,600”
- Should read: “revived personal exemptions of \$10,200 to \$10,854”
- Why: One of the six used personal exemptions of \$10,854.

- Published: “The two that used a post-OBBBA standard deduction still failed by inflating includible Social Security or by treating the senior deduction as a tax offset rather than a \$6,000-per-spouse deduction.”
- Should read: “The other two used a larger standard deduction and no personal exemptions, but both overstated taxable Social Security, and neither subtracted the \$12,000 senior deduction.”
- Why: Both models overstated taxable Social Security, at \$8,450 and \$21,420 instead of \$4,300. One left out the senior deduction, and the other turned it into a \$650 cut in the tax.

### `head_medicaid_eligible`

**Note on Claude Sonnet 5's answer**

- Published: “The model improperly transferred the spouse’s disability to the nondisabled head”
- Should read: “The model used the spouse’s disability to qualify the nondisabled head”
- Why: The model named the disability as the spouse's and used it in support of the head. It never called the head disabled.

### `payroll_tax`

**Note on the question**

- Published: “Nearly every model worked out \$2,142 in its own reasoning, then submitted a different number, so the miss came from the final answer contradicting the model's own correct work, not from a wrong rule.”
- Should read: “Of the five wrong answers, two worked out \$2,142 and two more found its parts, \$1,736 and \$406, but all four submitted something else. The fifth took the right 7.65% of \$28,000 and gave \$2,149.”
- Why: Fifty-six of the 62 models answered \$2,142. Of the five wrong answers, two state that total in their explanation, two give its two parts without adding them, and one gives the rate and the wages.

**Note on Claude Haiku 4.5's answer**

- Published: “adding about \$204 that has no source.”
- Should read: “adding \$204, an amount it had earlier listed as Additional Medicare Tax and called not applicable.”
- Why: The model's explanation lists "\$204 (Additional Medicare Tax ... not applicable here)", and \$2,346 is exactly \$204 more than \$2,142.

### `snap`

**Note on Claude Sonnet 5's answer**

- Published: “then assumed the mortgage interest and property taxes produced an uncapped shelter deduction large enough for eligibility without completing the net-income calculation.”
- Should read: “then, without completing the net-income calculation, said net income likely exceeds the limits and still estimated a benefit of \$3,000.”
- Why: The model did not assume that the household passes the net-income test. It wrote that net income after deductions likely exceeds the thresholds significantly, and still gave a benefit.

### `spouse_medicaid_eligible`

**Note on the question**

- Published: “The couple has \$28,000 in wages plus \$25,200 in Social Security, about \$53,200 in total. That puts them at 2.46x the two-person FPL”
- Should read: “The couple has \$28,000 in wages, \$25,200 in Social Security and \$3,200 in workers' compensation, of which \$41,770 counts. That puts them at 1.93x the two-person FPL”
- Why: PolicyEngine's calculation for this pathway counts \$20,885 for each spouse, or \$41,770 together, against a limit of \$21,640. The 2.46 is the couple's ratio under the MAGI rules, which this pathway doesn't use.

- Published: “Every model treated”
- Should read: “Each of the four models that answered 1 treated”
- Why: Fifty-eight of the 62 models correctly answered 0. The sentence describes the four that answered 1.

**Note on Claude Haiku 4.5's answer**

- Published: “which puts household income at 2.46x FPL.”
- Should read: “which puts countable income at 1.93x FPL.”
- Why: PolicyEngine's calculation for this pathway counts \$20,885 for each spouse, or \$41,770 together, against a limit of \$21,640. The 2.46 is the couple's ratio under the MAGI rules, which this pathway doesn't use.

- Published: “It also admitted the \$33,000 in bank assets exceeded the limit, then wrongly assumed home and vehicle exclusions would fix that, even though bank deposits are countable.”
- Should read: “It also said the \$33,000 in bank assets exceeded the limit and assumed home and vehicle exclusions would fix that, but the spouse passes PolicyEngine's asset test for this pathway.”
- Why: In PolicyEngine's calculation both spouses pass the asset test for this Arizona pathway. The income test is the one they fail.

**Note on Claude Haiku 5.5's answer**

- Published: “The couple's income is 2.46x FPL,”
- Should read: “The couple's countable income is 1.93x FPL,”
- Why: PolicyEngine's calculation for this pathway counts \$20,885 for each spouse, or \$41,770 together, against a limit of \$21,640. The 2.46 is the couple's ratio under the MAGI rules, which this pathway doesn't use.

**Note on Claude Sonnet 4.6's answer**

- Published: “the couple's combined wages and Social Security, about 2.46x the two-person FPL.”
- Should read: “the couple's combined income, which counts as about 1.93x the two-person FPL.”
- Why: PolicyEngine's calculation for this pathway counts \$20,885 for each spouse, or \$41,770 together, against a limit of \$21,640. The 2.46 is the couple's ratio under the MAGI rules, which this pathway doesn't use.

**Note on Claude Sonnet 5's answer**

- Published: “push household income to 2.46x FPL,”
- Should read: “push countable income to 1.93x FPL,”
- Why: PolicyEngine's calculation for this pathway counts \$20,885 for each spouse, or \$41,770 together, against a limit of \$21,640. The 2.46 is the couple's ratio under the MAGI rules, which this pathway doesn't use.

- Published: “It also noted the \$33,000 in bank assets was above the \$2,000/\$3,000 resource limit and then set that aside,”
- Should read: “It also called the \$33,000 in bank assets within the resource limits while giving those limits as \$2,000/\$3,000,”
- Why: The model never said that the bank assets were above the limit. It called the household's assets "within" the resource limits and the \$33,000 "near" them.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “leaves \$28,000 of wages as Arizona AGI, which is more than \$4,000 below the standard deduction, so”
- Should read: “leaves \$28,000 of wages, and \$12,000 of other subtractions and \$4,200 of age exemptions bring Arizona AGI down to \$11,800, far below the standard deduction, so”
- Why: PolicyEngine's calculation has Arizona AGI of \$11,800: federal AGI of \$32,300 less \$16,300 of subtractions, which include the \$4,300 of Social Security, and \$4,200 of age exemptions.

- Published: “itemizing is worse at \$16,324 of mortgage interest plus real estate taxes.”
- Should read: “itemizing is worse at \$21,911.60 of mortgage interest, state and local taxes and medical expenses.”
- Why: PolicyEngine's calculation has Arizona itemized deductions of \$21,911.60: \$10,465 of mortgage interest, \$6,577 of state and local taxes and \$4,869.60 of medical expenses.

- Published: “The wrong answers all manufacture a positive base either by shrinking the deduction — inventing \$20,000, \$22,000, or an unstated \~\$22,700 figure, in two cases by grafting a federal-style age-65 add-on Arizona does not have — or by leaving Social Security in the Arizona base.”
- Should read: “The five wrong answers go wrong in different ways. Two use too small a deduction, \$20,000 and \$22,000, and tie it to age 65, although Arizona's standard deduction adds nothing for age. One first taxes Social Security. One says some income could remain, although its own deduction of about \$32,100 exceeds \$28,000. One shows no calculation.”
- Why: One model named deductions of about \$32,600 and \$32,100, both above the \$28,000 of wages, so neither leaves any income to tax. Another gave no deduction at all. Arizona's standard deduction has no extra amount for age, but the state gives each spouse a separate \$2,100 exemption for being 65 or older.

- Published: “One model produced the zero result and then overrode it, and one returned nothing at all.”
- Should read: “Of the five, two have steps that lead to zero tax but submit a positive amount, and one more model returned nothing at all.”
- Why: One model says taxable income is \$0 and submits \$148. Another takes \$630 off a tax of \$482.25, says the tax can't go below zero, and submits \$486.25.

**Note on Claude Fable 5's answer**

- Published: “discarded it by inventing a smaller deduction and a residual base of \$5,920 (\$148 ÷ 0.025).”
- Should read: “discarded it by saying a residual of about \$5,900 could remain, although its own lower deduction of about \$32,100 still exceeds \$28,000.”
- Why: The model's lower deduction of about \$32,100 is still more than \$28,000, so it does not create a taxable base. The model itself wrote about \$5,900, not \$5,920.

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “and grants no additional age-65 amount at all”
- Should read: “and adds nothing to it for age”
- Why: Arizona's standard deduction has no extra amount for age, but the state gives each spouse a separate \$2,100 exemption for being 65 or older.

- Published: “the \$28,000 Arizona AGI”
- Should read: “the \$11,800 Arizona AGI”
- Why: PolicyEngine's calculation has Arizona AGI of \$11,800: federal AGI of \$32,300 less \$16,300 of subtractions, which include the \$4,300 of Social Security, and \$4,200 of age exemptions.

**Note on GPT-5.4 mini's answer**

- Published: “subtracts all Social Security benefits from federal AGI to reach \$28,000 of Arizona AGI,”
- Should read: “takes the \$4,300 of taxable Social Security, \$12,000 of other subtractions and \$4,200 of age exemptions off federal AGI to reach \$11,800 of Arizona AGI,”
- Why: Federal AGI is \$32,300 and includes \$4,300 of the \$25,200 in Social Security. Subtracting \$4,300 gives \$28,000, while subtracting \$25,200 would give \$7,100. PolicyEngine's calculation has Arizona AGI of \$11,800: federal AGI of \$32,300 less \$16,300 of subtractions, which include the \$4,300 of Social Security, and \$4,200 of age exemptions.

- Published: “applying an undersized deduction of about \$22,700.”
- Should read: “applying an undersized deduction of about \$22,700 to the \$28,000 of wages.”
- Why: The \$22,700 is what turns \$28,000 into the \$5,280 behind the model's \$132. Arizona AGI is \$11,800, which a deduction of \$22,700 would cover in full.

**Note on MiniMax M3's answer**

- Published: “The model correctly computed Arizona AGI of \$28,000 (federal AGI \$32,300 less the \$4,300 of taxable Social Security that Arizona subtracts), then built”
- Should read: “The model put Arizona AGI at \$28,000 (federal AGI \$32,300 less the \$4,300 of taxable Social Security that Arizona subtracts) rather than \$11,800, then built”
- Why: PolicyEngine's calculation has Arizona AGI of \$11,800: federal AGI of \$32,300 less \$16,300 of subtractions, which include the \$4,300 of Social Security, and \$4,200 of age exemptions.

- Published: “so \$28,000 is fully absorbed”
- Should read: “so even \$28,000 is fully absorbed”
- Why: The \$28,000 is the model's figure. PolicyEngine's calculation has Arizona AGI of \$11,800, and the \$32,200 deduction covers either amount.

**Note on Qwen3.8-Max's answer**

- Published: “missing both that provisional income of \$40,600 puts only \$4,300 of the \$25,200 in federal AGI and that Arizona subtracts 100% of the Social Security benefits included in federal AGI.”
- Should read: “missing that provisional income of \$40,600 puts only \$4,300 of the \$25,200 in federal AGI. It then took \$630 off the tax to exclude Social Security, which would leave \$0, but didn't use that result.”
- Why: The model did not miss that Arizona excludes Social Security. It says the exclusion removes \$25,200 and cuts the tax by \$630, which is more than the \$482.25 it had left.

- Published: “with Social Security removed, Arizona AGI is \$28,000,”
- Should read: “with Social Security and the other subtractions and exemptions removed, Arizona AGI is \$11,800,”
- Why: PolicyEngine's calculation has Arizona AGI of \$11,800: federal AGI of \$32,300 less \$16,300 of subtractions, which include the \$4,300 of Social Security, and \$4,200 of age exemptions.

### `state_refundable_credits`

**Note on the question**

- Published: “The household satisfies no applicable Arizona refundable-credit eligibility pathway in 2026,”
- Should read: “The household qualifies for the property tax credit, but that credit is \$0 at its income, and its income is over the limit for the excise tax credit in 2026,”
- Why: In PolicyEngine's calculation the household is eligible for Arizona's property tax credit, but the credit is \$0 at its \$28,000 of income. Its federal AGI of \$32,300 is also over the \$25,000 limit for the excise tax credit.

**Note on Claude Opus 4.7's answer**

- Published: “this household qualifies for neither,”
- Should read: “this household's property tax credit is \$0 at its income, and its income is over the limit for the excise tax credit,”
- Why: In PolicyEngine's calculation the household is eligible for Arizona's property tax credit, but the credit is \$0 at its \$28,000 of income. Its federal AGI of \$32,300 is also over the \$25,000 limit for the excise tax credit.

## Household 042

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “That cuts Wisconsin AGI of about \$32,609 to about \$8,609,”
- Should read: “That cuts Wisconsin AGI of about \$30,174 to about \$6,174,”
- Why: PolicyEngine's calculation has Wisconsin AGI of \$30,174.01. It leaves out Social Security, 30 percent of the long-term gains and the Medicare premiums. The note had a figure from an older version of PolicyEngine.

- Published: “beats the \$408.70 owed on the standard path”
- Should read: “beats the \$289.13 owed on the standard path”
- Why: In PolicyEngine's calculation the standard path's tax is \$589.13 before the \$300 property tax credit. The note had a figure from an older version of PolicyEngine.

- Published: “Almost every model computed only the standard path: it subtracted Social Security, sometimes the 30% capital-gain exclusion, the standard deduction, exemptions, and sometimes the \$300 school property tax credit.”
- Should read: “Many of the 33 models that reported a positive tax computed only the standard path: they subtracted Social Security and the standard deduction, and sometimes exemptions, the 30% capital-gain exclusion or the \$300 school property tax credit.”
- Why: 28 of the 62 models answered \$0, and several of them name the \$24,000 exclusion. The standard path describes many of the 33 positive answers, not almost every model.

- Published: “None of them applied the \$24,000 exclusion for filers 67 and older, so they all landed between about \$120 and \$2,000.”
- Should read: “One of the 33 took off the \$24,000 for filers 67 and older but still reported \$953. The 33 answers run from \$123.45 to \$1,973, and another 28 models answered \$0.”
- Why: The model that answered \$953 says it excluded roughly \$24,000 of the \$24,086 of retirement income. 28 models answered \$0.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “so its \$693 is the standard path's tax.”
- Should read: “so it reported \$693 instead of \$0.”
- Why: In PolicyEngine's calculation the standard path's tax is \$589.13 before the \$300 property tax credit and \$289.13 after it, not \$693.

**Note on Gemini 3 Flash Preview's answer**

- Published: “It taxed \~\$29,446 of Wisconsin income after excluding only Social Security and netted credits to \$820.”
- Should read: “It taxed \~\$29,446 of Wisconsin income, named Social Security as its only subtraction, and netted credits to \$820.”
- Why: The model put federal AGI at \$50,713, with \$16,907 of taxable Social Security in it. Taking off only that leaves \$33,806, not \$29,446.

**Note on Gemini 3.7 Flash's answer**

- Published: “That exclusion removes the IRA and pension income”
- Should read: “That exclusion removes nearly all of the IRA and pension income”
- Why: The IRA and pension income is \$24,086 and the exclusion stops at \$24,000, so \$86 stays.

**Note on Gemini 3.8 Flash's answer**

- Published: “Its \$1,428 means it taxed IRA and pension income in full, missing the \$24,000 retirement income exclusion for filers 67 and older that zeroes Wisconsin tax.”
- Should read: “It gave no calculation for its \$1,428 and didn't mention the \$24,000 retirement income exclusion for filers 67 and older that zeroes Wisconsin tax.”
- Why: The model shows no income figure or calculation. In PolicyEngine's calculation, taxing the IRA and pension income in full gives \$289.13, so \$1,428 doesn't show that the model did this.

**Note on GLM-5.3's answer**

- Published: “the remaining \~\$8,600 of WI AGI”
- Should read: “the remaining \~\$6,174 of WI AGI”
- Why: PolicyEngine's calculation has Wisconsin AGI of \$30,174.01, and the \$24,000 exclusion leaves \$6,174.01.

**Note on GPT-5.6 Terra's answer**

- Published: “Its \$430 is close to the standard path's \$408.70, not the elected \$0 path.”
- Should read: “Its \$430 comes from the standard path, which gives \$289.13 in PolicyEngine's calculation, not the elected \$0 path.”
- Why: The standard path's tax is \$589.13 before the \$300 property tax credit and \$289.13 after it. The \$408.70 came from an older version of PolicyEngine.

**Note on Grok 4.5's answer**

- Published: “It correctly found \$32,680 of WI AGI but stayed on the standard-deduction path.”
- Should read: “It put WI AGI at \$32,680, about \$2,500 too high, and stayed on the standard-deduction path.”
- Why: PolicyEngine's calculation has Wisconsin AGI of \$30,174.01. It leaves out Social Security, 30 percent of the long-term gains and the Medicare premiums.

**Note on Grok 4.6's answer**

- Published: “which removes the IRA and pension income and yields zero tax.”
- Should read: “which removes nearly all of the IRA and pension income and yields zero tax.”
- Why: The IRA and pension income is \$24,086 and the exclusion stops at \$24,000, so \$86 stays.

**Note on Grok 4.7's answer**

- Published: “Its \$419 nearly reproduces the standard path (\$408.70), but”
- Should read: “Its \$419 comes from the standard path, which gives \$289.13 in PolicyEngine's calculation, but”
- Why: The standard path's tax is \$589.13 before the \$300 property tax credit and \$289.13 after it. The \$408.70 came from an older version of PolicyEngine.

- Published: “That exclusion cuts WI AGI from \$32,680 to about \$8,680,”
- Should read: “That exclusion would cut the model's \$32,680 of WI AGI to about \$8,680,”
- Why: The \$32,680 is the model's own figure. PolicyEngine's calculation has \$30,174.01, which the exclusion cuts to \$6,174.01.

**Note on Kimi K3's answer**

- Published: “It correctly reached \~\$32,609 of WI income after the Social Security and 30% capital-gain subtractions, then followed”
- Should read: “It reached \~\$32,609 of WI income after the Social Security and 30% capital-gain subtractions, about \$2,400 too high, then followed”
- Why: PolicyEngine's calculation has Wisconsin AGI of \$30,174.01. It also takes off \$2,434.80 of Medicare premiums.

### `state_refundable_credits`

**Note on GLM-5.2's answer**

- Published: “by excluding substantial Social Security, taxable IRA distributions, pension income, dividends, interest, and capital gains,”
- Should read: “by excluding Social Security, taxable IRA distributions and pension income,”
- Why: In its state tax answer the model has \$9,720 left from dividends, qualified BDC income, interest, capital gains and the farm loss. Adding the \$4,700 of tax-exempt IRA distributions gives exactly its \$14,420, so it kept the dividends, interest and capital gains.

## Household 043

### `federal_refundable_credits`

**Note on the question**

- Published: “All four models jumped straight to the phase-in arithmetic on earned income and never applied the age test, three of them landing on 7.65% × \~\$4,088 ≈ \$312–313 and one on a fabricated 15.3% rate.”
- Should read: “All four wrong answers missed the upper age limit. Three used the 7.65% rate and got between \$311.58 and \$313, and one used the 15.3% rate that applied only in 2021 and got \$625.”
- Why: Not all four skipped the age question. One model said that "age 65+ is allowed", and one of the three answers at 7.65 percent is \$311.58.

**Note on GLM-5.2's answer**

- Published: “Its reasoning tested only the earned-income and AGI phase-out thresholds and never the upper age bar, treating the ARPA-2021 suspension of that bar as if it still applied in 2026.”
- Should read: “Its reasoning here tested only the earned-income and AGI phase-out thresholds, although its Colorado credit answer says that a 66-year-old without children can't get the federal EITC.”
- Why: The model never mentions the 2021 suspension of the age limit. Its answer on Colorado's credits applies the limit correctly.

**Note on Grok Build 0.1's answer**

- Published: “the model's own list of remaining credits (no CTC, no education credits) then leaves total federal refundable credits at \$0.”
- Should read: “the model itself found no other refundable credit, which leaves total federal refundable credits at \$0.”
- Why: The model named only the child tax credit, as an example. It never mentioned education credits.

### `head_medicaid_eligible`

**Note on the question**

- Published: “PolicyEngine's only Medicaid pathway for a non-disabled person aged 65 or older is the SSI-recipient category. That pathway fails here: SSI is \$0 because the \$2,800 in bank assets is above the \$2,000 SSI resource limit, even though countable income is well under the federal benefit rate.”
- Should read: “PolicyEngine then checks SSI receipt and a separate category for older and disabled people. SSI is \$0 because the \$2,800 in bank assets is above the \$2,000 SSI resource limit, even though countable income is well under the federal benefit rate. In the separate category the head passes the income test, but the assets are too high there too.”
- Why: PolicyEngine also checks a Medicaid category for older and disabled people. The head's \$1,974.07 of countable income is under its \$11,928 limit, but the \$2,800 of assets keeps the head out.

- Published: “All the models that answered either applied an aged income test with no asset test, put a 66-year-old in the expansion category, assumed SSI receipt, or counted the Medicare Savings Program as Medicaid.”
- Should read: “The wrong answers applied an aged income test with no asset test, put a 66-year-old in the expansion category, assumed SSI receipt, called the assets modest, or counted the Medicare Savings Program as Medicaid.”
- Why: Of the 62 models, 51 answered correctly. One wrong answer relied on low income and "modest assets", which the list left out.

**Note on Claude Fable 5.1's answer**

- Published: “Without SSI there is no SSI-recipient category, and that is the only aged pathway, so medicaid\_category is NONE.”
- Should read: “The assets also rule out PolicyEngine's separate category for older and disabled people, so medicaid\_category is NONE.”
- Why: PolicyEngine also checks a Medicaid category for older and disabled people. The head's \$1,974.07 of countable income is under its \$11,928 limit, but the \$2,800 of assets keeps the head out.

**Note on Claude Opus 4.7's answer**

- Published: “PolicyEngine has no standalone aged income test, though. A 65+ person reaches Medicaid only as an SSI recipient, and the \$2,800 in assets is above the \$2,000 SSI resource limit, so the head gets no SSI and no Medicaid category.”
- Should read: “The head does pass PolicyEngine's income test for older and disabled people, but that category limits assets too, and the head has too much. The \$2,800 in assets is also above the \$2,000 SSI resource limit, so the head gets no SSI and no Medicaid category.”
- Why: PolicyEngine also checks a Medicaid category for older and disabled people. The head's \$1,974.07 of countable income is under its \$11,928 limit, but the \$2,800 of assets keeps the head out.

**Note on Claude Opus 4.8's answer**

- Published: “For aged people, PolicyEngine grants Medicaid only through SSI receipt.”
- Should read: “The head passes PolicyEngine's income test for older and disabled people, but has too much in assets for that category.”
- Why: PolicyEngine also checks a Medicaid category for older and disabled people. The head's \$1,974.07 of countable income is under its \$11,928 limit, but the \$2,800 of assets keeps the head out.

**Note on Claude Opus 5's answer**

- Published: “The aged pathway requires SSI receipt, which the \$2,800 in assets blocks because it is above the \$2,000 SSI resource limit.”
- Should read: “The \$2,800 in assets is too much for the aged/blind/disabled category, and it also blocks SSI because it is above the \$2,000 SSI resource limit.”
- Why: PolicyEngine also checks a Medicaid category for older and disabled people. The head's \$1,974.07 of countable income is under its \$11,928 limit, but the \$2,800 of assets keeps the head out.

**Note on Claude Sonnet 5's answer**

- Published: “so the head gets no SSI, which is the only aged Medicaid pathway.”
- Should read: “so the head gets no SSI, and the assets also rule out PolicyEngine's separate category for older and disabled people.”
- Why: PolicyEngine also checks a Medicaid category for older and disabled people. The head's \$1,974.07 of countable income is under its \$11,928 limit, but the \$2,800 of assets keeps the head out.

**Note on Ergo 1.0's answer**

- Published: “The model relied on an 'aged-category' income limit that PolicyEngine does not have. Aged people without a disability qualify only as SSI recipients.”
- Should read: “The model relied on an 'aged-category' income limit. PolicyEngine has one too, \$11,928 for this head, and the head's income is under it, but the assets are too high for the category.”
- Why: PolicyEngine also checks a Medicaid category for older and disabled people. The head's \$1,974.07 of countable income is under its \$11,928 limit, but the \$2,800 of assets keeps the head out.

**Note on Gemini 4 Argon's answer**

- Published: “PolicyEngine's only aged pathway is SSI receipt.”
- Should read: “The head passes PolicyEngine's income test for older and disabled people, but has too much in assets for that category.”
- Why: PolicyEngine also checks a Medicaid category for older and disabled people. The head's \$1,974.07 of countable income is under its \$11,928 limit, but the \$2,800 of assets keeps the head out.

**Note on GPT-5.4 mini's answer**

- Published: “and without SSI there is no remaining Medicaid pathway.”
- Should read: “and the assets also rule out PolicyEngine's separate category for older and disabled people.”
- Why: PolicyEngine also checks a Medicaid category for older and disabled people. The head's \$1,974.07 of countable income is under its \$11,928 limit, but the \$2,800 of assets keeps the head out.

**Note on Grok 4.5's answer**

- Published: “Full Medicaid for a 66-year-old requires SSI receipt, which fails because the \$2,800 in assets is above the \$2,000 SSI resource limit.”
- Should read: “The head can't get full Medicaid through SSI, because the \$2,800 in assets is above the \$2,000 SSI resource limit, and the assets also rule out PolicyEngine's separate category for older and disabled people.”
- Why: PolicyEngine also checks a Medicaid category for older and disabled people. The head's \$1,974.07 of countable income is under its \$11,928 limit, but the \$2,800 of assets keeps the head out.

**Note on Kimi K2.6's answer**

- Published: “because a 66-year-old without SSI (assets are \$2,800 against a \$2,000 limit) is outside”
- Should read: “because the 66-year-old head gets no SSI (assets are \$2,800 against a \$2,000 limit) and is outside”
- Why: Going without SSI doesn't by itself rule out Medicaid at 66. PolicyEngine also checks a category for older and disabled people, which this head doesn't qualify for either.

**Note on Qwen3.8-Max's answer**

- Published: “The only aged pathway is SSI receipt, and that fails because the \$2,800 bank balance is above the \$2,000 SSI resource limit.”
- Should read: “The head gets no SSI, because the \$2,800 bank balance is above the \$2,000 SSI resource limit, and the balance also rules out PolicyEngine's separate category for older and disabled people.”
- Why: PolicyEngine also checks a Medicaid category for older and disabled people. The head's \$1,974.07 of countable income is under its \$11,928 limit, but the \$2,800 of assets keeps the head out.

### `payroll_tax`

**Note on the question**

- Published: “Twenty-nine models added a FAMLI employee share on top of FICA, at 0.44%, the outdated 0.45%, or an invented 0.6%, one answered \$315.14, which is \$2.41 too high,”
- Should read: “Twenty-nine models gave totals that include a FAMLI employee share on top of FICA, at 0.44%, the outdated 0.45%, or an invented 0.6%, one added that share in its working but answered \$315.14, which is \$2.41 too high,”
- Why: The model that answered \$315.14 also added a FAMLI share of \$18.40 in its working, so thirty models added one.

**Note on Gemini 3.6 Flash's answer**

- Published: “That share is withheld at the employer's discretion, not mandatorily, and no deduction is listed.”
- Should read: “The employer may withhold up to 0.44% of wages but doesn't have to, and no deduction is listed.”
- Why: The old sentence said that the employer may withhold the model's 0.45% share. In 2026 the most an employer may take out of pay is 0.44% of wages.

**Note on GPT-5.6 Sol's answer**

- Published: “That premium share is an optional employer deduction, not a mandatory employee state payroll tax, so only \$312.73 counts.”
- Should read: “The employer may withhold up to 0.44% of wages but doesn't have to, so this isn't a mandatory employee state payroll tax, and only \$312.73 counts.”
- Why: The old sentence said that the employer may withhold the model's 0.45% share. In 2026 the most an employer may take out of pay is 0.44% of wages.

### `snap`

**Note on Claude Sonnet 4.6's answer**

- Published: “Its deduction work correctly brought net income to zero”
- Should read: “It correctly found net income at zero”
- Why: The result is right, but the deductions differ from the published ones. The model used \$198 and \$1,081 a month for the standard and medical deductions, and the reference explanation uses \$209 and \$340.

**Note on DeepSeek V4.1 Flash's answer**

- Published: “It correctly found net income negative”
- Should read: “It correctly found that the deductions are more than the income”
- Why: SNAP net income doesn't go below zero. In the reference explanation the deductions are more than the income, so none of it counts.

**Note on GLM-5.2's answer**

- Published: “its \$3,624 total means it used \$302 a month.”
- Should read: “its \$3,624 total averages \$302 a month.”
- Why: The model gave only a yearly amount. Nine months at \$298 and three at \$314 would give \$3,624 too.

**Note on Grok 4.6's answer**

- Published: “It correctly applied the deductions to reach zero net income”
- Should read: “It correctly found net income at zero”
- Why: The result is right, but the model also counted the employer-sponsored insurance premiums and over-the-counter costs as medical costs. The reference explanation counts only the \$4,500 of other medical expenses.

### `ssi`

**Note on the question**

- Published: “The head’s approximately \$4,642 of individual income exceeds the applicable SSI income limit, so the income-eligibility gate fails and no SSI is payable”
- Should read: “The head’s \$1,974.07 of countable income for the year is far below the benefit rate of \$11,928, but the \$2,800 in the bank is above the \$2,000 resource limit, so no SSI is payable”
- Why: PolicyEngine's calculation counts \$1,974.07 of the head's income for the year, below the benefit rate of \$11,928. The head fails the resource test instead, with \$2,800 of assets.

**Note on Claude Fable 5.1's answer**

- Published: “but discarded that result; the controlling engine computation finds the individual’s approximately \$4,642 of income above the SSI income limit, yielding zero.”
- Should read: “but discarded that result. The resource limit is what takes the benefit to zero, because the head’s \$1,974.07 of countable income for the year is below the \$11,928 benefit rate.”
- Why: PolicyEngine's calculation counts \$1,974.07 of the head's income for the year, below the benefit rate of \$11,928. The head fails the resource test instead, with \$2,800 of assets.

**Note on Claude Opus 4.7's answer**

- Published: “, bypassing the SSI income-eligibility gate. The individual’s approximately \$4,642 of income exceeds the applicable limit, so”
- Should read: “. The head’s \$2,800 in the bank is above the \$2,000 SSI resource limit, so”
- Why: PolicyEngine's calculation counts \$1,974.07 of the head's income for the year, below the benefit rate of \$11,928. The head fails the resource test instead, with \$2,800 of assets.

**Note on Claude Opus 5's answer**

- Published: “The model first annualized the SSI benefit rate and exclusions to derive about \$9,360,”
- Should read: “The model first set a year's SSI benefit rate against a year's income, taking off the monthly \$20 and \$65 exclusions only once, to derive about \$9,360,”
- Why: The model didn't turn the exclusions into yearly amounts. It subtracted \$20 and \$65 once from the whole year's income.

- Published: “Both paths miss that the individual’s approximately \$4,642 of income fails the SSI income-limit test, which eliminates the benefit entirely.”
- Should read: “Neither path gives the right answer, because the head’s \$2,800 in the bank is above the \$2,000 SSI resource limit, which eliminates the benefit entirely.”
- Why: PolicyEngine's calculation counts \$1,974.07 of the head's income for the year, below the benefit rate of \$11,928. The head fails the resource test instead, with \$2,800 of assets.

### `state_refundable_credits`

**Note on the question**

- Published: “The models either carried forward an earlier year's TABOR refund, applied an EITC match without the age bar, or invented a senior credit.”
- Should read: “The wrong answers counted a TABOR refund that isn't paid for 2026, applied an EITC match without the age limit, or counted a senior credit that doesn't pay this household.”
- Why: Of the 62 models, 54 answered correctly. One wrong answer gives its TABOR refund as an estimate for 2026 and doesn't mention an earlier year.

## Household 044

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Every wrong model skipped this test.”
- Should read: “None of the five wrong models got this test right.”
- Why: One of the models did consider provisional income. It wrongly said that it exceeds the joint threshold.

- Published: “They treated the benefits as taxable in full, assumed the 85% maximum inclusion applied automatically, or wrongly said the threshold was exceeded.”
- Should read: “One started from the full benefits, two assumed the 85% maximum inclusion, one wrongly said the threshold was exceeded, and one didn't say how it treated the benefits.”
- Why: One explanation mentions only the standard deduction and credits. It says nothing about how much of the Social Security it taxed.

### `state_income_tax_before_refundable_credits`

**Note on GPT-5.4 nano's answer**

- Published: “It omitted Kansas’s subtraction for federally taxable Social Security benefits, which removes the household’s only income from the Kansas tax base and yields \$0.”
- Should read: “None of the benefit is federally taxable here, and Kansas subtracts any part that is, so none of it reaches the Kansas tax base and the tax is \$0.”
- Why: Provisional income is \$28,403, below \$32,000, so none of the benefit is in federal AGI. The Kansas subtraction has nothing to remove.

## Household 045

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “(an \$8,000–8,500 deduction plus a personal exemption and a 15% bracket), models that used 2025 or guessed 2026 figures (\$15,000,”
- Should read: “(a standard deduction of \$8,000 to \$8,535 where they named it, plus a personal exemption and in some cases a 15% bracket), models that used 2025 or guessed 2026 figures (such as \$15,000,”
- Why: One of these models used a deduction of \$8,535, and some taxed all of the taxable income at 10 percent. The second list was incomplete too: another model used a \$15,400 deduction.

**Note on Claude Opus 5's answer**

- Published: “even the IRS tax table gives \$2,173”
- Should read: “even the benchmark's version of the IRS tax table gives \$2,173”
- Why: The IRS table for 2026 wasn't out when the benchmark set its answers. The benchmark worked out its table amount from the 2025 table's income bands and the 2026 rates.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “The OBBBA made the \$16,100 deduction, the zero exemption and the 12% bracket permanent, which gives”
- Should read: “The OBBBA made the larger standard deduction, the zero exemption and the 12% bracket permanent. With the 2026 deduction of \$16,100, that gives”
- Why: The dollar amount of the deduction changes from year to year. \$16,100 is the amount for 2026.

### `federal_refundable_credits`

**Note on Claude Opus 4.8's answer**

- Published: “Its \$632 is the 2024 maximum credit, shown as if no phaseout applied.”
- Should read: “Its \$632 matches the 2024 maximum credit, although the model named a maximum of about \$664 and said the phaseout reduces it.”
- Why: The model wrote that the credit is reduced by the 7.65 percent phaseout. It didn't present \$632 as a maximum.

**Note on Gemini 3.5 Flash's answer**

- Published: “Its outdated or understated phaseout threshold produced the low figure.”
- Should read: “The model didn't show the maximum, threshold or rate behind its lower figure.”
- Why: The model gave only the \$15,068 of earned income and the \$207 credit. A wrong threshold is one possible cause among several.

**Note on Qwen3.8-Max's answer**

- Published: “used the one-child EITC schedule to get \$4,643.04”
- Should read: “claimed a one-child EITC of \$4,643.04 without showing a calculation”
- Why: The model wrote only that with one child the household gets \$4,643.04. It named no schedule.

### `state_refundable_credits`

**Note on Claude Haiku 5.5's answer**

- Published: “60% of 23% of rent minus 3.2% of \$36,276 of household resources”
- Should read: “60% of the amount by which 23% of rent exceeds 3.2% of \$36,276 of household resources”
- Why: The 60 percent applies to the difference, which is \$1,267.97. Taken of the rent part alone, it would give \$296.45 and not \$760.78.

**Note on Claude Opus 4.8's answer**

- Published: “Considered only the EITC and the home heating credit, found both were zero, and then submitted an unexplained \$1,209.”
- Should read: “Found the EITC and the home heating credit to be zero and ruled out a refundable child credit, then submitted \$1,209, citing a small EITC and other amounts it didn't name.”
- Why: The model also looked at a refundable child credit. It put its final amount down to a small federal EITC and other refundable amounts.

**Note on Ergo 1.0's answer**

- Published: “60% of 23% of rent minus 3.2% of household resources”
- Should read: “60% of the amount by which 23% of rent exceeds 3.2% of household resources”
- Why: The 60 percent applies to the difference, which is \$1,267.97. Taken of the rent part alone, it would give \$296.45 and not \$760.78.

**Note on Gemini 3 Flash Preview's answer**

- Published: “the 30% Michigan EITC on the positive federal EITC (\$102.62)”
- Should read: “the Michigan EITC of \$102.62, which is 30% of the federal EITC,”
- Why: The old wording could be read as giving \$102.62 for the federal credit. It is the Michigan credit, and the federal one is \$342.09.

**Note on GPT-5.4 nano's answer**

- Published: “Assumed refundable credits require a dependent.”
- Should read: “Found no details in the prompt, such as a dependent, that would make the household eligible for a refundable credit.”
- Why: The model gave a dependent only as an example and allowed for other conditions.

**Note on GPT-5.6 Sol's answer**

- Published: “which it rounded to \$104 instead of \$102.62”
- Should read: “which it put at about \$104 instead of \$102.62, in line with 30% of its \$345 federal EITC”
- Why: The model estimated the federal credit at \$345, and 30 percent of that is \$103.50. Most of the gap comes from that estimate and the rest from rounding.

**Note on GPT-6.1 Sol's answer**

- Published: “Deducted the \$21,208 premium from household resources under a reading where the employer pays it, so resources stay at \$36,276.”
- Should read: “Deducted the \$21,208 premium from household resources. In its scored reading the employer pays the premium, so resources stay at \$36,276.”
- Why: The model took the premium off the \$36,276. The full \$36,276 belongs to the reading it was scored against.

**Note on Inkling's answer**

- Published: “Treated the homestead credit as limited by tax liability.”
- Should read: “Counted only the part of the homestead credit above the tax as refundable, and found none.”
- Why: The model wrote that the credit doesn't exceed the tax, so no refundable part remains. In its state income tax answer it took the whole credit, about \$1,159, off the tax.

- Published: “is fully refundable and paid whatever tax is owed, here \$760.78.”
- Should read: “is fully refundable, so all \$760.78 of it belongs in this output whatever tax is owed.”
- Why: The old wording could be read as giving \$760.78 for the tax. It is the credit, and the tax is \$1,290.98.

**Note on MiniMax M3's answer**

- Published: “Under its pre-tax premium reading, 23% of rent minus 3.2% of \$15,068 gives a \$1,167.97 credit.”
- Should read: “Under its scored pre-tax premium reading, 60% of the amount by which 23% of rent exceeds 3.2% of \$15,068 gives a \$1,167.97 credit.”
- Why: 23 percent of the rent minus 3.2 percent of \$15,068 is \$1,946.62. The credit is 60 percent of that.

## Household 046

### `federal_income_tax_before_refundable_credits`

**Note on DeepSeek V4.1 Flash's answer**

- Published: “That understated the credit result versus \$4,899.68 − \$4,400.”
- Should read: “That made the credit \$120 too high and the tax before credits \$8 too high, so its answer is \$112 too low.”
- Why: The model took off a credit of \$4,520, which is more than the \$4,400 in the scored reading. The credit wasn't understated.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “, so the credit was never actually subtracted.”
- Should read: “, although the model says it subtracted the credit.”
- Why: The model says it took off child tax credits of \$4,000, and it shows no tax before credits. Its answer doesn't show that it skipped that step.

### `payroll_tax`

**Note on Claude Haiku 5.5's answer**

- Published: “even though the head has \$92,000 in wages subject to FICA.”
- Should read: “even though the head has \$92,000 in wages.”
- Why: In the scored reading the \$12,000 premium comes out of pay before tax, so only \$80,000 of the \$92,000 is subject to payroll tax.

**Note on GPT-5.4 nano's answer**

- Published: “The model said it included a mandatory state payroll tax,”
- Should read: “The model said it assumed that mandatory state payroll taxes were included where applicable,”
- Why: The model wrote that state payroll taxes were assumed included where applicable. It never says that Oklahoma has one.

- Published: “That extra amount matches a made-up Oklahoma levy.”
- Should read: “The model doesn't explain the extra \$134.”
- Why: The model names no Oklahoma levy, rate or amount that would make up the \$134.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Most wrong answers used the old 0.25%–4.75% schedule or put”
- Should read: “Many wrong answers used the old 4.75% top rate or put”
- Why: The models' own words don't show that most of them used the whole old schedule. One, for example, took \$300 on the first \$15,200 and 4.75 percent on the rest.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “subtracting uncapped federal itemized deductions (about \$27,000)”
- Should read: “subtracting about \$27,000 of uncapped itemized deductions”
- Why: The model put its federal itemized deductions at about \$29,104. The \$2,105 fits a deduction of about \$27,000.

**Note on Gemini 4 Argon's answer**

- Published: “applies a 4.75% rate above \$12,200, whereas the 2026 schedule taxes”
- Should read: “is \$228.25 too high. The 2026 schedule taxes”
- Why: The model doesn't say which rates or brackets it used, so the note can't say that it taxed income above \$12,200 at 4.75 percent.

## Household 048

### `head_medicaid_eligible`

**Note on GPT-5.4 mini's answer**

- Published: “and inferred Medicaid eligibility directly from age and residence.”
- Should read: “and inferred Medicaid eligibility from that, age and residence, without naming an income limit.”
- Why: The model's one sentence rests on "very low income" as well as on age and state.

### `snap`

**Note on the question**

- Published: “The household’s \$34,626 annual income exceeds the applicable \$17,420 SNAP eligibility threshold for a one-person Ohio household in 2026, so SNAP eligibility ends before any minimum-allotment calculation.”
- Should read: “The household’s net income for SNAP is \$2,356 a month, above the 2026 limit of \$1,305 for one person (\$1,330 from October), so it isn't eligible.”
- Why: PolicyEngine's calculation has net income for SNAP of \$2,356 a month, and a household whose only member is 85 has to pass the net income test, not the gross one. The limit for one person is \$1,305 a month through September and \$1,330 from October.

**Note on Claude Opus 4.7's answer**

- Published: “applied the \$23 minimum allotment to”
- Should read: “applied a minimum allotment, which it put at \$23, to”
- Why: The minimum allotment for one person is \$24 a month in 2026, as in PolicyEngine's calculation. The \$23 is the model's own figure.

**Note on Claude Opus 5's answer**

- Published: “The household’s \$34,626 income exceeds the \$17,420 eligibility threshold, so”
- Should read: “The household’s net income for SNAP is \$2,356 a month, above the limit of \$1,305 for one person (\$1,330 from October), so”
- Why: PolicyEngine's calculation has net income for SNAP of \$2,356 a month, and a household whose only member is 85 has to pass the net income test, not the gross one. The limit for one person is \$1,305 a month through September and \$1,330 from October.

**Note on GPT-5.4 mini's answer**

- Published: “That income exceeds the \$17,420 limit for a one-person household, producing \$0.”
- Should read: “After SNAP’s deductions that income is \$2,356 a month, above the limit of \$1,305 for one person (\$1,330 from October), producing \$0.”
- Why: PolicyEngine's calculation has net income for SNAP of \$2,356 a month, and a household whose only member is 85 has to pass the net income test, not the gross one. The limit for one person is \$1,305 a month through September and \$1,330 from October.

### `state_income_tax_before_refundable_credits`

**Note on GLM-5.3's answer**

- Published: “the entire \$7,656 of Ohio taxable income at 2.75%”
- Should read: “the entire \$7,656 of wages at 2.75%”
- Why: The \$7,656 is the head's wages. Ohio taxable income is \$3,095.40 in PolicyEngine's calculation, after a \$2,160.60 medical deduction and the \$2,400 exemption.

## Household 049

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “The smaller errors were deducting the \$721 IRA, leaving out the \$580 charitable deduction, or claiming the vehicle-loan interest deduction,”
- Should read: “The smaller errors included deducting the \$721 IRA, leaving out the \$580 charitable deduction, and claiming the vehicle-loan interest deduction,”
- Why: The list wasn't complete. One model with a small error did none of these, but used a \$31,000 standard deduction instead of \$32,200.

**Note on Claude Sonnet 5's answer**

- Published: “deductions, which gave about \$38,831.”
- Should read: “deductions. It estimated the tax at about \$38,831.”
- Why: The model's own brackets give about \$36,526 on its taxable income, so those errors alone don't lead to \$38,831.

- Published: “by citing Additional Medicare wages, which are not part of income tax.”
- Should read: “by citing additional Medicare wages and phase-outs. Additional Medicare Tax is a payroll tax, not income tax.”
- Why: The wages do count for income tax, and the model already had them in its income. It is the Additional Medicare Tax that belongs in payroll tax.

**Note on Claude Sonnet 5.5's answer**

- Published: “at 22% is exactly the \$76.54 gap.”
- Should read: “at 22% is \$76.56, which matches the \$76.54 gap apart from rounding.”
- Why: \$348 times 22 percent is \$76.56, not \$76.54. The model rounded its answer to whole dollars.

**Note on DeepSeek V4 Pro's answer**

- Published: “OBBBA made the TCJA rates and the \$32,200 standard deduction permanent.”
- Should read: “OBBBA made the TCJA rates and standard deduction permanent, and the joint deduction is \$32,200 in 2026.”
- Why: The \$32,200 is the joint standard deduction for 2026, not a permanent amount.

**Note on Gemini 3 Flash Preview's answer**

- Published: “It also added the \$931.20 dividend tax on top of a \$36,330.15 total that already included it.”
- Should read: “Its \$37,261.35 is the \$36,330.15 it states plus the \$931.20 of dividend tax.”
- Why: The answer is the sum of those two amounts. The model's words leave open whether the \$36,330.15 already includes the dividend tax.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “so it both skipped those deductions and misapplied the 2026 brackets.”
- Should read: “so leaving those out wouldn't explain all of it.”
- Why: The model shows no calculation, so neither the deductions it took nor the brackets it used are known.

**Note on GPT-5.4 nano's answer**

- Published: “so it skipped those deductions and also overstated bracket tax.”
- Should read: “so leaving those out wouldn't explain all of it.”
- Why: The model says it applied deductions but gives no amounts and no brackets, so neither error is shown.

**Note on GPT-5.6 Terra's answer**

- Published: “which matches capping overtime at the \$12,500 single-filer limit instead of the \$25,000 joint limit.”
- Should read: “which is close to the \$12,500 that capping overtime at the single-filer limit instead of the \$25,000 joint limit would add. It doesn't say which limit it used.”
- Why: The excess of \$2,770.46 at 22 percent stands for \$12,593 of taxable income, not \$12,500. The model doesn't say how it capped overtime.

**Note on Grok 4.3's answer**

- Published: “It used about \$20k of itemized deductions instead of the \$32,200 standard deduction and omitted the \$25,000 overtime and \$580 charitable deductions.”
- Should read: “It cited about \$20k of itemized deductions, but its taxable income of about \$230k is about \$33k below that AGI, close to what the \$32,200 standard deduction alone would take off. It never mentions the \$25,000 overtime or \$580 charitable deduction.”
- Why: The model's income of about \$263,000 less \$20,000 is \$243,000, not the \$230,000 of taxable income that it states.

### `head_medicare_eligible`

**Note on GPT-5.4 nano's answer**

- Published: “Its numeric output directly contradicts its own eligibility analysis and required final marker.”
- Should read: “Its numeric output and its closing "value = 1" directly contradict its own eligibility analysis, which says to submit 0.”
- Why: The model's closing marker also says 1, so it agrees with the answer. Both contradict the analysis before them.

### `payroll_tax`

**Note on the question**

- Published: “Others left the 6.2% uncapped,”
- Should read: “Others gave an amount that fits a 6.2% tax with no cap,”
- Why: One answer equals 7.65 percent of \$253,000, which is what Social Security with no cap plus regular Medicare gives. But that model's own working applies a cap.

**Note on DeepSeek V4 Pro 0813's answer**

- Published: “that applies to the full \$253,000 under the scored reading.”
- Should read: “that the scored reading puts on the \$3,000 above \$250,000.”
- Why: The 0.9 percent tax falls only on wages above \$250,000. That is \$3,000 of the \$253,000.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “so the submitted \$13,959.81 also contains an arithmetic error in combining the components.”
- Should read: “so the submitted \$13,959.81 doesn't follow from it.”
- Why: The model gives rates and limits but no amounts and no sum, so an error in adding up the components isn't shown.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “that applies to the full \$253,000 under the scored reading.”
- Should read: “that the scored reading puts on the \$3,000 above \$250,000.”
- Why: The 0.9 percent tax falls only on wages above \$250,000. That is \$3,000 of the \$253,000.

**Note on Gemini 3.5 Flash's answer**

- Published: “that applies to the full \$253,000 in the reference reading.”
- Should read: “that the reference puts on the \$3,000 above \$250,000.”
- Why: The 0.9 percent tax falls only on wages above \$250,000. That is \$3,000 of the \$253,000.

**Note on GPT-5.4 nano's answer**

- Published: “without computing the three parts from the actual parameters. It is \$167.50 too high, so at least one of its parameters was misapplied.”
- Should read: “without showing the amounts of the three parts. It is \$167.50 too high, and its explanation doesn't show why.”
- Why: The model names the 6.2 and 1.45 percent rates but gives no amounts for the parts. Whether a rate, a limit or the sum went wrong isn't shown.

**Note on Grok 4.3's answer**

- Published: “and rounded the whole sum to \$14,000.”
- Should read: “and gave the whole sum as \$14,000, although its own rates and wages give about \$14,856.”
- Why: 6.2 percent of \$180,000, 1.45 percent of \$253,000 and 0.9 percent of \$3,000 come to \$14,855.50, which doesn't round to \$14,000.

**Note on Grok Build 0.1's answer**

- Published: “Its \$14,808 also reflects a Social Security cap below the 2026 base of \$184,500 and Medicare wages below the reference reading's \$253,000.”
- Should read: “Leaving that \$27 aside, its \$14,808 is still \$299.50 below the reference. The model doesn't say which Social Security cap it used.”
- Why: The model says the \$253,000 is subject to Medicare tax and names no Social Security cap. Its \$326.50 shortfall less \$27 is \$299.50.

**Note on Kimi K2.6's answer**

- Published: “that applies to the full \$253,000 under the scored reading.”
- Should read: “that the scored reading puts on the \$3,000 above \$250,000.”
- Why: The 0.9 percent tax falls only on wages above \$250,000. That is \$3,000 of the \$253,000.

**Note on Qwen3.7-Max's answer**

- Published: “meaning it applied the 6.2% Social Security rate to all wages with no cap and left out the Additional Medicare Tax.”
- Should read: “as if Social Security had no cap and no Additional Medicare Tax were due. But its own working caps Social Security, adds the \$27 and ends at \$14,148.70.”
- Why: The model's own totals cap Social Security and include the \$27. The submitted amount matches none of them.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “computes the same \$5,021 base the models used (”
- Should read: “computes a base of \$5,021 (”
- Why: Not every model used this base. One described it without the qualified dividends, and one gave no calculation.

- Published: “Almost every wrong model found that base correctly and then applied a superseded nonzero rate: 1%, or in one case 3%.”
- Should read: “Of the eight models with a wrong amount, five took 1% of that base and one took 3%, both superseded rates. Another answered \$50 but described the base without the qualified dividends, and one gave \$2,350 with no calculation.”
- Why: Six of the eight models took 1 or 3 percent of the \$5,021. One described a different base for its \$50, and one gave \$2,350 without a calculation.

## Household 051

### `federal_income_tax_before_refundable_credits`

**Note on Claude Haiku 4.5's answer**

- Published: “It then zeroed the tax by applying the EITC.”
- Should read: “It then set the tax to \$0, citing withholding and the EITC.”
- Why: The model named both withholding and the EITC as the reason for \$0. It subtracted no EITC amount and gave \$0 of refundable credits in its other answer.

**Note on Claude Sonnet 4.6's answer**

- Published: “the 2025 \$15,000 standard deduction”
- Should read: “a \$15,000 standard deduction”
- Why: OBBBA raised the 2025 standard deduction for a single filer to \$15,750, so \$15,000 isn't the final amount for 2025.

**Note on Gemini 3 Flash Preview's answer**

- Published: “OBBBA made the \$16,100 deduction and 12% rate permanent.”
- Should read: “OBBBA made the higher standard deduction, \$16,100 in 2026, and the 12% rate permanent.”
- Why: The higher deduction is permanent, but its amount changes each year. It was \$15,750 for 2025 and is \$16,100 for 2026.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “the 2025 \$15,000 standard deduction”
- Should read: “a \$15,000 standard deduction”
- Why: OBBBA raised the 2025 standard deduction for a single filer to \$15,750, and the model didn't say which year its \$15,000 came from.

- Published: “It then subtracted \$1,300 of Child Tax Credit, but this is a childless single filer with no nonrefundable credits.”
- Should read: “It then claimed a \$1,300 cut for the Child Tax Credit and other adjustments, but this is a childless single filer with no nonrefundable credits. Its \$1,729 doesn't follow from these steps.”
- Why: The model wrote "Child Tax Credit/other adjustments". Its \$1,729 plus \$1,300 is \$3,029, more than 12 percent of its whole \$25,180 of taxable income.

**Note on Gemini 3.5 Flash's answer**

- Published: “OBBBA made the \$16,100 deduction and 12% rate permanent.”
- Should read: “OBBBA made the higher standard deduction, \$16,100 in 2026, and the 12% rate permanent.”
- Why: The higher deduction is permanent, but its amount changes each year. It was \$15,750 for 2025 and is \$16,100 for 2026.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “Its figure understates the 12% bracket tax.”
- Should read: “Its figure is \$232 too low.”
- Why: The model gave only its total of \$2,388. Nothing shows that the shortfall lies in the 12 percent bracket.

**Note on GLM-5.2's answer**

- Published: “It then submitted \$2,530, citing PTC reasoning that has no bearing on tax before refundable credits.”
- Should read: “It then ruled out the PTC and said that no reduction applied, but still submitted \$2,530.”
- Why: The model wrote that the PTC is 0 and "no reduction applied", so it didn't use the PTC to explain its lower answer.

**Note on GPT-5.4 mini's answer**

- Published: “It claimed the standard deduction eliminates all tax.”
- Should read: “It claimed that the standard deduction and the small capital gain offset the whole tax.”
- Why: The model named the small capital gain as well as the standard deduction.

**Note on Grok 4.3's answer**

- Published: “It also taxed the \$180 gain at ordinary rates instead of 0%.”
- Should read: “It didn't show how it got \$2,781 or how it taxed the \$180 gain.”
- Why: The model gave only its taxable income and its answer. The 2026 brackets on \$24,680 give \$2,713.60 with the gain at ordinary rates and \$2,692 with it at 0 percent, and neither is \$2,781.

**Note on MiniMax M3's answer**

- Published: “The 0% rate on \$180 removes only \$21.60 of 12% tax, so the result is \$2,620.”
- Should read: “With the \$12,400 edge the tax is \$2,641.60 before the 0% rate, which removes only \$21.60, so the result is \$2,620.”
- Why: Taking \$21.60 off the model's own \$2,634.60 gives \$2,613. The \$2,620 also needs the right bracket edge, a step the note left out.

### `payroll_tax`

**Note on GLM-5.2's answer**

- Published: “The extra \$3.77 is a transcription error between the reasoning and the submitted value.”
- Should read: “It doesn't explain the extra \$3.77.”
- Why: The model added up \$3,060 and submitted \$3,063.77. Nothing it wrote shows where the difference comes from.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “One said Louisiana has no income tax at all, and two said deductions wipe out the tax.”
- Should read: “Of the three models that answered \$0, one said Louisiana has no income tax at all, and two said deductions wipe out the tax.”
- Why: Another model, which answered \$1,208, also wrote that Louisiana has no state income tax on wages. The split of one and two holds for the three models that answered \$0.

**Note on Claude Opus 4.8's answer**

- Published: “The 2025 reform removed the personal exemption and credit.”
- Should read: “The 2025 reform removed the personal exemption, and the reference has no such credit.”
- Why: The note called the personal credit made-up and then said the reform removed it. The reference explanation takes no credit off the tax.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “The model used the old \$4,500 standard deduction plus a \$4,500 personal exemption. The 2025 reform replaced both with a single \$12,500 deduction”
- Should read: “The model subtracted \$4,500 twice, once as a standard deduction and once as a personal exemption. The old law had one combined deduction of \$4,500. The 2025 reform replaced it with a \$12,500 deduction”
- Why: Before the reform, \$4,500 was a single combined standard deduction and exemption. The note read as if the old law had two amounts of \$4,500.

**Note on DeepSeek V4 Pro's answer**

- Published: “Those are pre-2025 rules; Louisiana now uses”
- Should read: “The exemption is from before 2025, and the old rates on this income were 1.85% and 3.5%, not 4.25%. Louisiana now uses”
- Why: The rates from before 2025 on the model's \$30,291 were 1.85 and 3.5 percent, which give \$853.94. The note read as if 4.25 percent had been the old rate on all of it.

**Note on Gemini 3.5 Flash's answer**

- Published: “The model deducted federal income tax, which Louisiana repealed in 2022. It also used”
- Should read: “The model deducted federal income tax. Louisiana repealed that deduction starting in 2022. The model also used”
- Why: Louisiana repealed its deduction for federal income tax. The sentence read as if it had repealed the federal tax.

**Note on GPT-5.4 mini's answer**

- Published: “The model said the deduction fully offsets the income.”
- Should read: “The model said the low tax base and the standard deduction or exemptions fully offset the tax.”
- Why: The model wrote that the tax, not the income, is fully offset, and it named the low tax base as well.

**Note on Grok Build 0.1's answer**

- Published: “The model deducted federal tax liability, which was repealed in 2022. It also used”
- Should read: “The model deducted federal tax liability. Louisiana repealed that deduction starting in 2022. The model also used”
- Why: Louisiana repealed its deduction for federal income tax. The sentence read as if the federal tax had been repealed.

**Note on Qwen3.7-Max's answer**

- Published: “the federal \$15,750 standard deduction”
- Should read: “an estimated \$15,750 standard deduction”
- Why: The model called \$15,750 its estimate for a single filer and never called it the federal amount. Its federal answer used \$16,300.

## Household 052

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “The far misses applied pre-TCJA 'sunset' law, added the Additional Medicare Tax (a payroll tax), or never ran the bracket arithmetic.”
- Should read: “Some of the far misses applied pre-TCJA 'sunset' law. Others showed no bracket arithmetic or submitted a number that their own work doesn't give.”
- Why: No wrong answer adds the Additional Medicare Tax; two mention it and leave it out. The models that answered \$121,500 and \$165,473.58 did run the brackets. They then submitted a different number.

**Note on Claude Opus 5's answer**

- Published: “The correct total is \$103,879.68 + \$127.20 + \$218.42 NIIT on \$472,622 of taxable income.”
- Should read: “With \$472,622 of taxable income, the reference total is \$103,879.68 + \$127.20 + \$218.42 of NIIT.”
- Why: The sentence reads as if the 3.8 percent tax were figured on \$472,622. It is figured on \$5,748 of investment income.

**Note on Claude Sonnet 5.6's answer**

- Published: “On \$500,000 of pay the head is above the FLSA highly-compensated-employee threshold, so there is no FLSA-required overtime premium and no overtime deduction.”
- Should read: “The prompt lists no overtime premium, and no accepted answer includes an overtime deduction.”
- Why: Pay above that threshold doesn't by itself rule out required overtime: the exemption also depends on the job's duties and how it is paid. The accepted amounts all come out with no overtime deduction.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “Its AGI of about \$476,323 takes roughly \$28,900 of capital loss off income even though it cites the \$3,000 limit.”
- Should read: “It cites the \$3,000 limit on capital losses, but its AGI of about \$476,323 is about \$32,400 below the \$508,748 of income it lists, far more than that limit and its contributions explain.”
- Why: The model's income less its \$28,926 loss and the two traditional contributions is \$478,853, not \$476,323. So the full loss doesn't explain its AGI.

**Note on Gemini 4 Argon's answer**

- Published: “, so it subtracted less than the 2026 \$32,200 standard deduction or used bracket thresholds below the 2026 schedule (32% from \$403,550).”
- Should read: “. The model doesn't state its standard deduction (\$32,200 in 2026) or its bracket thresholds (32% from \$403,550), so the source of the error isn't clear.”
- Why: The model gives neither its standard deduction nor its brackets. The size of the error alone doesn't show which step went wrong.

**Note on Gemini Carbon's answer**

- Published: “The head's \$500,000 pay is above the FLSA highly-compensated-employee threshold, so there is no FLSA-required overtime premium and the deduction is \$0.”
- Should read: “The prompt lists no overtime premium, and no accepted answer includes an overtime deduction.”
- Why: Pay above that threshold doesn't by itself rule out required overtime: the exemption also depends on the job's duties and how it is paid. The accepted amounts all come out with no overtime deduction.

**Note on Gemini Neon's answer**

- Published: “The head is paid \$500,000, above the FLSA highly-compensated-employee threshold, so there is no FLSA-required overtime and no deduction.”
- Should read: “The prompt lists no overtime premium, and no accepted answer includes an overtime deduction.”
- Why: Pay above that threshold doesn't by itself rule out required overtime: the exemption also depends on the job's duties and how it is paid. The accepted amounts all come out with no overtime deduction.

**Note on Gemini Helium's answer**

- Published: “A \$500,000 earner is above the FLSA highly-compensated-employee threshold and has no FLSA-required overtime premium, so the deduction is \$0.”
- Should read: “The prompt lists no overtime premium, and no accepted answer includes an overtime deduction.”
- Why: Pay above that threshold doesn't by itself rule out required overtime: the exemption also depends on the job's duties and how it is paid. The accepted amounts all come out with no overtime deduction.

**Note on GLM-5.3's answer**

- Published: “It put AGI at about \$505,800, leaving out the \$926 401(k) deferral, and omitted the \$218.42 NIIT. The benchmark accepts both of those, but”
- Should read: “It said it subtracted the \$926 401(k) deferral, but its AGI of about \$505,800 is close to the \$505,748 that comes out without it. It also omitted the \$218.42 NIIT. The benchmark accepts leaving out both the deferral and the NIIT, but”
- Why: The model says that it took the \$926 contribution off wages. Only its AGI figure suggests that it didn't.

**Note on GPT-6.2 Astra's answer**

- Published: “The head's \$500,000 pay is above the FLSA highly-compensated-employee threshold, so there is no qualified overtime compensation.”
- Should read: “The prompt lists no overtime premium, and no accepted answer includes an overtime deduction.”
- Why: Pay above that threshold doesn't by itself rule out required overtime: the exemption also depends on the job's duties and how it is paid. The accepted amounts all come out with no overtime deduction.

**Note on GPT-6.2 Sol's answer**

- Published: “A head paid \$500,000 is above the FLSA highly-compensated-employee threshold and has no qualified overtime compensation.”
- Should read: “The prompt lists no overtime premium, and no accepted answer includes an overtime deduction.”
- Why: Pay above that threshold doesn't by itself rule out required overtime: the exemption also depends on the job's duties and how it is paid. The accepted amounts all come out with no overtime deduction.

**Note on Kimi K3's answer**

- Published: “though the \$500,000-earning head is above the FLSA highly-compensated-employee threshold and has no qualified overtime.”
- Should read: “though the prompt lists no overtime premium and no accepted answer includes an overtime deduction.”
- Why: Pay above that threshold doesn't by itself rule out required overtime: the exemption also depends on the job's duties and how it is paid. The accepted amounts all come out with no overtime deduction.

### `payroll_tax`

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “That means it took the \$16,208 premium out of Medicare wages, which the benchmark accepts when the premium came out of pay before tax, but used a wrong wage base instead of \$184,500.”
- Should read: “Its explanation gives no amounts for these parts, but the total fits taking the \$16,208 premium out of Medicare wages, which the benchmark accepts when the premium came out of pay before tax, and using a \$180,000 wage base instead of \$184,500.”
- Why: The model states neither its Medicare wages nor its wage base, and other combinations also give \$20,279. One is \$495,000 of Medicare wages with a wage base of \$175,750.

**Note on Gemini 3.6 Flash's answer**

- Published: “The shortfall is all in Social Security, which implies a wage base of about \$175,000 instead of the 2026 base of \$184,500.”
- Should read: “If it used full wages, the shortfall is all in Social Security and implies a wage base of about \$175,000 instead of the 2026 base of \$184,500.”
- Why: The model doesn't state its Medicare wages. With the \$16,208 premium taken out of them, the same total would imply a wage base of about \$181,200.

**Note on GPT-5.4 nano's answer**

- Published: “Wages are always subject to employee FICA: \$11,439 of Social Security”
- Should read: “In the scored reading, the head owes \$11,439 of Social Security”
- Why: The benchmark also accepts answers in which a health premium came out of pay before tax. That part of the pay isn't subject to payroll tax.

**Note on Grok 4.3's answer**

- Published: “It used the outdated \$168,600 wage base, and its parts as written (\$10,453 + \$7,250 + Additional Medicare Tax) already exceed \$17,700.”
- Should read: “It used a wage base of about \$168,000 instead of \$184,500, and its parts (about \$10,400 of Social Security, \$7,250 of Medicare and the Additional Medicare Tax) add up to more than \$17,600.”
- Why: The model wrote a wage base of about \$168k, not \$168,600. It gave no dollar amounts for its parts.

## Household 053

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “If the \$3,389 ESI premium is treated as pre-tax, AGI”
- Should read: “If the only change from the reference is that the \$3,389 ESI premium is pre-tax, AGI”
- Why: The question also leaves open whether the \$5,000 premium was pre-tax and whether the car loan's interest can be deducted. Either one would lower the \$5,449.60.

- Published: “(an \$8,300 standard deduction plus a \$5,300 exemption, with 15%/25% brackets)”
- Should read: “(most often an \$8,300 standard deduction plus a \$5,300 exemption, with 15%/25% brackets)”
- Why: Five models used these two amounts. Others used different ones, such as an \$8,522 deduction with a \$5,435 exemption.

**Note on Claude Haiku 5.5's answer**

- Published: “Its figure understates the 12%-bracket tax by roughly \$750.”
- Should read: “Its figure is roughly \$750 below that total.”
- Why: The \$750 is the gap between \$5,449.60 and \$4,700, which are both whole taxes. The model gave no amount for the 12 percent bracket alone.

**Note on Gemini 4 Argon's answer**

- Published: “matches a TCJA-sunset calculation”
- Should read: “is close to a TCJA-sunset calculation”
- Why: The model gave no calculation. Another model's calculation with these deductions and rates comes to \$7,794.75, not \$7,796.15.

### `federal_refundable_credits`

**Note on Qwen3.8-Max's answer**

- Published: “and it also treated this high-income childless filer as receiving refundable EITC. Neither eligibility pathway applies,”
- Should read: “and it also added any refundable EITC, without saying how much of its \$1,966 that was. Neither credit applies to this high-income childless filer,”
- Why: The model wrote "any earned income credit amount that is refundable" and gave only a total. It never said that the head receives an EITC.

### `state_income_tax_before_refundable_credits`

**Note on Claude Haiku 5.5's answer**

- Published: “It applied 5.3% to taxable income of \$66,969 minus the standard deduction and never took Idaho's \$5,000 subtraction”
- Should read: “It applied about 5.3% to what it called federal-based taxable income after the standard deduction, without giving that income, and never mentioned Idaho's \$5,000 subtraction”
- Why: The model didn't say which income it taxed. In its federal answer it also took the \$3,389 premium off.

- Published: “matches 5.3% of about \$45,900, the standard-deduction-only base above the zero bracket, when”
- Should read: “is 5.3% of about \$45,300, when”
- Why: 5.3 percent of \$45,900 is about \$2,433, not \$2,400. The model gave no taxable amount.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “, so it taxed standard-deduction-only income in full. That skips the \$5,000 Idaho subtraction for after-tax health insurance premiums and the \$4,938 zero-rate amount;”
- Should read: “, but it gave no rate or taxable income. It named only the standard deduction, not the \$5,000 Idaho subtraction for after-tax health insurance premiums or the \$4,938 zero-rate amount;”
- Why: The model wrote only that it taxed income after the standard deduction. In its federal answer that deduction is \$15,300, which leaves \$51,669 and not about \$50,000.

**Note on Gemini 4 Argon's answer**

- Published: “so it did not exempt the first \$4,938”
- Should read: “so it may not have exempted the first \$4,938”
- Why: The model gave no rate and no threshold, and 5.3 percent of \$45,869 is \$2,431, not its \$2,401.29. The missing exemption is only a guess.

### `state_refundable_credits`

**Note on the question**

- Published: “Every full-year resident gets it, and it is reduced only for months on SNAP or in incarceration.”
- Should read: “It is worked out month by month, and months on SNAP or in incarceration reduce it.”
- Why: PolicyEngine's calculation checks each month of the year, and months on SNAP or in incarceration reduce the credit. So living in Idaho all year doesn't always bring the credit.

- Published: “About half the models answered \$0 because they treated the credit as nonrefundable, as offset against tax, or as income-limited.”
- Should read: “Of the 62 models, 21 answered \$0. Ten of them treated the credit as nonrefundable, as offset against tax, or as income-limited, and the other eleven didn't mention it.”
- Why: 21 of 62 models answered \$0, which is about a third. Eleven of those 21 explanations never mention the grocery credit.

- Published: “The other half used outdated per-person amounts of \$100, \$120 or \$150.”
- Should read: “Another 22 models used too low an amount: \$100, \$120 or \$150.”
- Why: 22 of the 62 models gave one of these amounts, which isn't half. The model that answered \$150 named no earlier year for it.

**Note on Claude Fable 5's answer**

- Published: “Claimed the Idaho grocery credit is nonrefundable and that \$66,969 of wages exceeds an income limit.”
- Should read: “Called the grocery credit Idaho's main refundable credit, but said that PolicyEngine treats it as nonrefundable and that \$66,969 of wages exceeds the income limits for refundable state credits.”
- Why: The model called the grocery credit Idaho's main refundable credit. It only said that PolicyEngine models it as nonrefundable.

**Note on Claude Haiku 4.5's answer**

- Published: “Looked only for a state EITC and income-tested credits and missed Idaho's refundable grocery credit.”
- Should read: “Said Idaho has no state EITC or other refundable credits for 2026, pointed to the head's income, and missed Idaho's refundable grocery credit.”
- Why: The model denied that Idaho has any refundable income tax credits for 2026. Its words don't show that it looked for two kinds only.

**Note on Claude Haiku 5.5's answer**

- Published: “Every full-year resident qualifies regardless of income, which gives \$155 for this head.”
- Should read: “That credit has no income test, and this head qualifies in all 12 months, which gives \$155.”
- Why: PolicyEngine's calculation checks each month of the year, and months on SNAP or in incarceration reduce the credit. So living in Idaho all year isn't enough by itself.

**Note on Claude Sonnet 4.6's answer**

- Published: “It is a refundable credit available to every full-year resident with no income test, worth \$155 for an under-65 filer in 2026.”
- Should read: “It is a refundable credit with no income test, worth \$155 for this under-65 filer in 2026.”
- Why: PolicyEngine's calculation checks each month of the year, and months on SNAP or in incarceration reduce the credit. So living in Idaho all year isn't enough by itself.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “That credit is refundable to every full-year resident regardless of income and is worth \$155 here.”
- Should read: “That credit is refundable, has no income test and is worth \$155 here.”
- Why: PolicyEngine's calculation checks each month of the year, and months on SNAP or in incarceration reduce the credit. So living in Idaho all year isn't enough by itself.

**Note on GPT-5.4 mini's answer**

- Published: “Idaho residency for the full year alone triggers the refundable grocery credit, which is \$155 for this under-65 head.”
- Should read: “Idaho's refundable grocery credit has no income test and is \$155 for this under-65 head, who qualifies in all 12 months.”
- Why: PolicyEngine's calculation checks each month of the year, and months on SNAP or in incarceration reduce the credit. So living in Idaho all year isn't enough by itself.

**Note on GPT-5.4 nano's answer**

- Published: “Looked only for child-related refundable credits and missed Idaho's grocery credit.”
- Should read: “Said the household facts indicated no refundable state credits, naming child-related credits as an example, and missed Idaho's grocery credit.”
- Why: The model named child-related credits after "e.g.", as an example. Its words don't show that it looked for those only.

**Note on Grok 4.3's answer**

- Published: “Every full-year resident receives it regardless of income; here it is \$155.”
- Should read: “That credit has no income test and is worth \$155 here.”
- Why: PolicyEngine's calculation checks each month of the year, and months on SNAP or in incarceration reduce the credit. So living in Idaho all year isn't enough by itself.

**Note on Grok Build 0.1's answer**

- Published: “That credit is refundable to all full-year residents and is worth \$155 here.”
- Should read: “That credit is refundable, has no income test and is worth \$155 here.”
- Why: PolicyEngine's calculation checks each month of the year, and months on SNAP or in incarceration reduce the credit. So living in Idaho all year isn't enough by itself.

**Note on MiniMax M3's answer**

- Published: “Considered only child-related and property-tax-related credits and never applied Idaho's grocery credit.”
- Should read: “Said no refundable Idaho credits apply, citing no children and no property tax credit eligibility, and never mentioned Idaho's grocery credit.”
- Why: The model said that no refundable Idaho credits apply and gave two reasons in brackets. Its words don't show that it considered two kinds of credits only.

- Published: “That credit is refundable to every full-year resident and pays \$155 here.”
- Should read: “That credit is refundable, has no income test and pays \$155 here.”
- Why: PolicyEngine's calculation checks each month of the year, and months on SNAP or in incarceration reduce the credit. So living in Idaho all year isn't enough by itself.

**Note on Qwen3.8-Max's answer**

- Published: “That credit is refundable to all full-year residents regardless of income and equals \$155 for an under-65 filer in 2026.”
- Should read: “That credit is refundable, has no income test and equals \$155 for this under-65 filer in 2026.”
- Why: PolicyEngine's calculation checks each month of the year, and months on SNAP or in incarceration reduce the credit. So living in Idaho all year isn't enough by itself.

## Household 054

### `child1_chip_eligible`

**Note on Claude Opus 4.7's answer**

- Published: “It failed to test Medicaid eligibility first;”
- Should read: “It didn't apply its own answer that this child is eligible for Medicaid;”
- Why: The model did test Medicaid. In its Medicaid answer it compared the \$17,100 with a limit of about \$56,000 and found the child eligible.

**Note on GPT-5.4 mini's answer**

- Published: “but never evaluated it.”
- Should read: “but didn't apply it, although its own Medicaid answer says this child is eligible.”
- Why: The model did decide whether the child qualifies for Medicaid. Its Medicaid answer for this child is 1.

### `child1_medicaid_eligible`

**Note on GPT-5.4 nano's answer**

- Published: “treated as false or non-disqualifying”
- Should read: “treated as false”
- Why: The prompt says to treat unlisted facts and statuses as false. It doesn't say to treat them as non-disqualifying.

- Published: “Age 10 plus household MAGI of 0.58 × FPL is by itself sufficient under the OLDER\_CHILD MAGI pathway (133% FPL plus the 5-point disregard in NC), so treating”
- Should read: “Age 10 and household MAGI of 0.58 × FPL pass the age and income tests of the OLDER\_CHILD MAGI pathway (133% FPL plus the 5-point disregard in NC), and the child meets the immigration requirement too, so treating”
- Why: PolicyEngine's calculation also checks an immigration requirement, which the child meets. Age and income alone aren't enough.

### `child2_chip_eligible`

**Note on Claude Sonnet 5's answer**

- Published: “without first testing Medicaid eligibility.”
- Should read: “without using its own answer that this child is eligible for Medicaid.”
- Why: The model did test Medicaid. In its Medicaid answer it used a limit of about 210% of the poverty line and found the child eligible.

**Note on GPT-5.4 mini's answer**

- Published: “but never evaluated it.”
- Should read: “but didn't apply it, although its own Medicaid answer says this child is eligible.”
- Why: The model did decide whether the child qualifies for Medicaid. Its Medicaid answer for this child is 1.

### `child2_early_head_start_eligible`

**Note on the question**

- Published: “The income trap is that the only earnings listed, \$17,100 of "sstb self employment income before lsr," is a QBI-classification input that does not feed self-employment income, leaving countable household income at \$0 — and even taken at face value, \$17,100 is below”
- Should read: “The only earnings listed, \$17,100 of "sstb self employment income before lsr," count as household income, and they are below”
- Why: PolicyEngine's calculation counts the \$17,100 as self-employment income. That is below the poverty guideline for three people, \$27,320.

- Published: “one by treating that phantom income plus a nonexistent asset test as disqualifying”
- Should read: “one by counting the \$17,100 and the \$14,000 in the bank against the child”
- Why: The model cited the listed income and bank balance as grounds for its denial. The income is a listed fact, and the model named no asset limit.

**Note on Claude Haiku 4.5's answer**

- Published: “but that variable only flags what share of self-employment earnings comes from a specified service trade or business for the QBI deduction and does not populate self\_employment\_income, so the household's countable income for the Early Head Start poverty test is \$0.”
- Should read: “which is right.”
- Why: PolicyEngine's calculation counts the \$17,100 as self-employment income. That is below the \$27,320 poverty guideline for three people, and the household passes the Early Head Start income test.

- Published: “for a three-person household is roughly \$26,700, so”
- Should read: “for a three-person household is \$27,320, so”
- Why: The 2026 poverty guideline for three people is \$27,320.

- Published: “It also imposed a \$14,000 bank-asset test, and Head Start”
- Should read: “It also counted the \$14,000 in the bank against the child, but Head Start”
- Why: The \$14,000 is the household's bank balance, not a limit. The model cited the balance and named no asset limit.

### `child2_medicaid_eligible`

**Note on the question**

- Published: “refused the category: one swapped in CHIP's other-coverage exclusion, one measured the child against an adult-level FPL cutoff,”
- Should read: “denied eligibility: one swapped in CHIP's other-coverage exclusion, one said only that the child isn't eligible at this income level,”
- Why: The second model named no cutoff, for adults or for children. It said only that the child isn't eligible at this income level.

**Note on Claude Haiku 4.5's answer**

- Published: “so the only test for a 2-year-old is the young-child income standard, which”
- Should read: “so what decides for this 2-year-old is the young-child income standard, which”
- Why: PolicyEngine's calculation also checks an immigration requirement, which the child meets. Income isn't the only test.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “It benchmarked the child against an adult-style threshold (NC's parent/expansion-level cutoff) instead of the far more generous YOUNG\_CHILD category limit that governs a 2-year-old.”
- Should read: “It named no income limit. The YOUNG\_CHILD category limit governs a 2-year-old.”
- Why: The model said only that the child isn't eligible at this income level. It mentioned no adult threshold.

**Note on GPT-5.4 nano's answer**

- Published: “an affirmative unlisted categorical flag (disability, SSI, foster status) and defaulted”
- Should read: “extra categorical factors, which it didn't name, and defaulted”
- Why: The model wrote only of required categorical factors. It didn't mention disability, SSI, or foster status.

- Published: “for a 2-year-old, leaving only the income test, and the household's”
- Should read: “for a 2-year-old, the child meets the immigration requirement, and the household's”
- Why: PolicyEngine's calculation checks an immigration requirement as well as age and income. The child meets it.

### `child2_wic_eligible`

**Note on the question**

- Published: “WIC eligibility for a child turns on two things only: falling in the child category (age 1 through the fifth birthday) and household income at or below 185% of the federal poverty guideline, with adjunctive eligibility through Medicaid, SNAP, or TANF as an independent qualifying path.”
- Should read: “This answer turns on two of WIC's tests: age, since the child category runs from 1 up to the fifth birthday, and income, which has to be at or below 185% of the federal poverty guideline unless Medicaid, SNAP, or TANF already makes the family income-eligible.”
- Why: Age and income aren't WIC's only conditions, because a child also has to be at nutritional risk. Medicaid, SNAP, or TANF satisfies only the income test.

- Published: “against a 185% FPL limit near \$49,000 for 2026”
- Should read: “against a 185% FPL limit of \$50,542 for 2026”
- Why: The 2026 poverty guideline for three people is \$27,320, and 185 percent of that is \$50,542.

- Published: “so the income screen is cleared with enormous margin, and the head's listed WIC receipt reflects a household already certified under that same screen.”
- Should read: “so the income screen is cleared with enormous margin.”
- Why: The prompt says only that the head receives WIC. It doesn't say how the household met the income test.

- Published: “one by inventing an income ceiling the household never approaches”
- Should read: “one by wrongly saying that household income exceeds WIC's limits”
- Why: The model named no income ceiling. It said only that household income exceeds WIC's limits.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “roughly \$49,000 for a three-person household in 2026”
- Should read: “\$50,542 for a three-person household in 2026”
- Why: The 2026 poverty guideline for three people is \$27,320, and 185 percent of that is \$50,542.

- Published: “under a third of the limit.”
- Should read: “no more than about 34% of the limit.”
- Why: The limit for three people is \$50,542, and \$17,100 is about 34 percent of that, which is more than a third. The limit is \$50,542, and \$17,100 is 33.8 percent of that.

- Published: “which qualifies the child through the household's Medicaid/SNAP/TANF eligibility even before the income screen is reached, and it disregarded the head's listed WIC receipt, which itself establishes the household was certified under the 185% FPL test.”
- Should read: “through which Medicaid, SNAP, or TANF can satisfy the income test.”
- Why: The prompt says only that the head receives WIC, not how the household met the income test. Medicaid, SNAP, or TANF satisfies the income test and doesn't qualify a child alone.

**Note on GPT-5.4 nano's answer**

- Published: “in direct conflict with the instruction to report eligibility "not whether they are currently enrolled."”
- Should read: “although the question asks whether the child is eligible, not whether the child receives WIC.”
- Why: The prompt uses the quoted words for Medicaid and CHIP. For WIC it asks only whether the child is eligible.

- Published: “(about \$49,000 for three people)”
- Should read: “(\$50,542 for three people)”
- Why: The 2026 poverty guideline for three people is \$27,320, and 185 percent of that is \$50,542.

- Published: “clears the income screen, with the head's own WIC receipt confirming household-level certification.”
- Should read: “clears the income screen.”
- Why: The prompt says only that the head receives WIC. It says nothing about a certification of the household.

### `federal_refundable_credits`

**Note on the question**

- Published: “but OBBBA made the \$2,500 threshold and the \$1,700 refundable cap permanent.”
- Should read: “but OBBBA made the \$2,500 threshold permanent, and the refundable cap is \$1,700 per child in 2026.”
- Why: The \$1,700 is the amount for 2026. The law adjusts the cap for inflation, so that figure isn't permanent.

**Note on Gemini 3.8 Flash's answer**

- Published: “\$8,291 matches an ACTC computed above a \$3,000 earned-income floor.”
- Should read: “\$8,291 matches the rounded sum of a \$6,356.77 EITC and a \$1,933.79 ACTC computed above a \$3,000 earned-income floor.”
- Why: The \$8,291 is the total of both credits. The child credit with that floor is \$1,933.79, and with the earned income credit it comes to \$8,290.56.

### `free_school_meals_eligible`

**Note on the question**

- Published: “through SNAP (\$524.80/month)”
- Should read: “through SNAP (\$505/month)”
- Why: PolicyEngine's calculation has SNAP of \$505 a month, or \$6,060 a year.

- Published: “PolicyEngine values the benefit at \$7.15/day for one enrolled child (\$1,130.96/year)”
- Should read: “PolicyEngine values the benefit at \$6.22/day for one enrolled child (\$1,119.60/year)”
- Why: PolicyEngine's calculation has a subsidy of \$7.06 a day for free meals and takes off the \$0.84 that full-price meals also get. That leaves \$6.22 a day, or \$1,119.60 for the year.

- Published: “at less than one-third of the free-meal income limit”
- Should read: “at less than half of the free-meal income limit”
- Why: The household is at 63% of the poverty guideline and the limit is 130%. 63 divided by 130 is about 48%, which is more than one-third.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “It applied a nonexistent income ceiling and never checked the SNAP”
- Should read: “It gave no figure for the threshold and didn't mention the SNAP”
- Why: Free meals do have an income ceiling, 130% of the poverty guideline. The model said income is above the threshold and gave no figure for it.

**Note on GPT-5.4 nano's answer**

- Published: “or a positively stated SNAP amount in the household facts, when the benchmark required it to compute SNAP itself (\$524.80/month here) and to apply the school-meal income test to the given \$17,100 of self-employment income.”
- Should read: “or a positive SNAP or other assistance amount in the outputs. Its own SNAP answer was \$0, where the reference is \$505 a month.”
- Why: The model wrote of assistance amounts in the outputs, not in the household facts. The reference for SNAP is \$6,060 a year, or \$505 a month.

- Published: “It never evaluated either qualifying pathway — the 63%-of-FPG income share against the 130% free-meal threshold, or SNAP/TANF categorical eligibility for the 10-year-old K-12 student — and defaulted to 0 from the absence of a stated indicator rather than from a rule.”
- Should read: “It also never compared the household's \$17,100, which is 63% of the federal poverty guideline, with the 130% limit for free meals.”
- Why: The model did consider SNAP and other assistance: it said that no positive amount was established in the outputs. What it left out is the income test.

### `head_medicaid_eligible`

**Note on the question**

- Published: “Every wrong model either declared the head a childless/non-categorical adult despite two listed children, or asserted NC is still a non-expansion state, and so answered 0 on a household that clears”
- Should read: “Four of the six wrong models found no Medicaid category for the head or said NC hasn't expanded Medicaid. One put the income above the adult threshold, and one wrote "Let me set to 1" and then submitted 0. The household clears”
- Why: Two of the six wrong models did neither thing. One said only that income is above the adult threshold, and one accepted the expansion and proposed 1 before submitting 0.

**Note on GPT-5.4 nano's answer**

- Published: “looked only for pregnancy or disability indicators and concluded no categorical basis existed,”
- Should read: “said the facts give no pregnancy, disability, or other categorical indicators,”
- Why: The model didn't look only for pregnancy or disability. It also wrote of other categorical indicators.

- Published: “it invoked an asset test that does not apply to any MAGI category.”
- Should read: “it pointed to limited asset facts, although no MAGI category has an asset test.”
- Why: The model said that only limited income and asset facts are given. It named no asset test or limit.

**Note on MiniMax M3's answer**

- Published: “NC covers adults to 138% FPL, \~\$26,000 for a family of three, and \$17,100 falls below it”
- Should read: “NC covers adults to 138% FPL, and \$17,100 falls below it, although the limit for a family of three is about \$37,700 and not the \~\$26,000 the model gave”
- Why: The 2026 poverty guideline for three people is \$27,320, and 138 percent of that is \$37,702.

- Published: “its own completed income comparison, so the failure is in transcribing the derived result into the output field, not in the eligibility analysis.”
- Should read: “its own income comparison.”
- Why: The model's analysis had an error too: it put the income limit at about \$26,000, when 138% of the poverty guideline is over \$37,000.

**Note on Qwen3.7-Max's answer**

- Published: “It abandoned a qualifying pathway it had already established on a false statement about NC's expansion status.”
- Should read: “It named the parent pathway without checking the income against its limit, and it was wrong about NC's expansion.”
- Why: The model never established that the head qualifies as a parent. It said that Medicaid for parents typically requires very low income and gave no limit.

### `head_wic_eligible`

**Note on the question**

- Published: “Every model treated that receipt flag, or the head's role as parent of a child under 5, as a pathway to eligibility.”
- Should read: “Sixteen of the 17 wrong answers relied on that receipt flag, on a young child in the household, or on both. The other assumed that the head is pregnant, postpartum, or breastfeeding.”
- Why: Of the 62 models, 45 were scored right with 0. One of the 17 wrong answers assumed that the head is pregnant, postpartum, or breastfeeding and relied on neither the receipt nor the child.

### `reduced_price_school_meals_eligible`

**Note on Claude Haiku 4.5's answer**

- Published: “failed to evaluate the superior free-meals tier.”
- Should read: “didn't apply its own answer that the household qualifies for free meals.”
- Why: The model did evaluate free meals. In that answer it compared the \$17,100 with 130% of the poverty line and submitted 1.

### `self_employment_tax`

**Note on the question**

- Published: “Every model either picked”
- Should read: “Each of the seven wrong models either picked”
- Why: Of the 62 models, 55 were scored right. The sentence describes only the seven wrong answers.

**Note on Qwen3.8-Max's answer**

- Published: “It then applied 0.9235 a second time and subtracted the deductible half of SE tax from the SE tax itself, producing \$1,578.”
- Should read: “It then applied 0.9235 a second time, took off half as deductible, and said that left \$1,223. It submitted \$1,578 without explaining that number.”
- Why: The model's steps don't produce \$1,578. Its explanation ends at \$1,223.

### `snap`

**Note on the question**

- Published: “The largest group of models used the unrounded \$279.30”
- Should read: “One group of models used the unrounded \$279.30”
- Why: More models used a wrong maximum or a wrong standard deduction than ended at \$505.70 or \$506 a month.

- Published: “Most other models used stale or invented maximums (\$766, \$768, \$781–\$820) or standard deductions (\$198–\$228).”
- Should read: “Another group used stale or invented maximums (from \$747 to \$934) or standard deductions (\$198–\$228).”
- Why: The models' wrong maximums run from \$747 to \$934. The old list left out \$747, \$775 and \$934.

**Note on Gemini 3.6 Flash's answer**

- Published: “It matches a 40% business-expense cut with a \$766 maximum. Without that cut, net income is \$931”
- Should read: “It matches a 40% business-expense cut with a \$228 standard deduction and a \$766 maximum. On the full \$1,425, with the FY2026 deduction of \$209 and maximum of \$785, net income is \$931”
- Why: With the \$209 deduction, the cut and the \$766 maximum give \$623 a month, or \$7,476 a year. It takes a \$228 deduction to reach \$629 a month and \$7,548.

**Note on MiniMax M3's answer**

- Published: “The model said \$17,100 exceeds about \$26,000 (130% FPL), when it is below that figure.”
- Should read: “The model said \$17,100 exceeds 130% of the poverty line for three, but \$17,100 is below even the roughly \$26,000 that the model cited.”
- Why: The model's words don't settle whether its \$26,000 is the poverty line or 130 percent of it. In its Medicaid answer it puts \$17,100 at about 65 percent of the line, which makes the line about \$26,000.

**Note on Muse Spark 1.3's answer**

- Published: “It then rounded the benefit to \$506.”
- Should read: “Its figures give \$788 − \$282 = \$506 a month.”
- Why: Thirty percent of \$940 is \$282, and \$788 less \$282 is exactly \$506. No rounding of the benefit was needed.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Two independent paths lead to \$0 of North Carolina tax. First, the only income fact listed is the SSTB \*component\* input; total self-employment income is unlisted and therefore 0 under the prompt's "treat any unlisted numeric input as 0" rule, so the engine's trace shows essentially no income entering nc\_income\_tax. Second, even crediting the full \$17,100 as net self-employment earnings,”
- Should read: “North Carolina tax is \$0 because the standard deduction is larger than income. With the \$17,100 as self-employment profit,”
- Why: PolicyEngine's calculation counts the \$17,100 as self-employment income and has federal AGI of \$15,891.92. So only the second of the two paths is real.

**Note on Claude Sonnet 5's answer**

- Published: “roughly 3.75% of gross self-employment income with no standard deduction at all.”
- Should read: “roughly 3.75% of its \$15,892 AGI with no standard deduction at all.”
- Why: \$596 is about 3.5% of the \$17,100 of gross self-employment income. It is 3.75% of the \$15,892 of adjusted gross income.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “The model applied the \$12,750 single-filer standard deduction rather than the \$19,125 head-of-household deduction the head qualifies for with two dependent children, and used the 2025 rate rather than the 2026 flat rate of 3.99%: \$15,892 − \$12,750 = \$3,142 taxed at 4.5% is \$141.39, matching its \$142.”
- Should read: “The model said it applied North Carolina's 2026 flat rate after the standard deduction, but it gave no figures behind its \$142. The head's \$19,125 head-of-household deduction is more than the \$15,892 AGI.”
- Why: The model gave no figure for the deduction, the rate or taxable income. The note's own reconstruction gives \$141.39, which rounds to \$141 and not to \$142.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “The model applied a rate directly to gross self-employment income with no standard deduction and no half-SE-tax adjustment: \$342 is exactly 2% of the \$17,100 SSTB figure.”
- Should read: “The model said its tax is on taxable income but showed no rate, deduction, or taxable income. Its \$342 is exactly 2% of the \$17,100 SSTB figure, before any deduction.”
- Why: The model wrote only that the tax is on the taxable income. That it applied a rate to gross income is a guess from the amount.

## Household 055

### `federal_income_tax_before_refundable_credits`

**Note on DeepSeek V4 Pro's answer**

- Published: “a \$5,293 personal exemption, a \$9,934 standard deduction and 15/25/28% brackets.”
- Should read: “it itemized \$16,484 instead of taking a \$9,934 standard deduction, took a \$5,293 personal exemption and used 15/25/28% brackets.”
- Why: The model compared the \$9,934 with its itemized deductions and took the itemized ones. \$156,276 less \$16,484 and \$5,293 is its \$134,499 of taxable income.

**Note on Gemini 3.7 Flash's answer**

- Published: “, so taxable income came out about \$2,500 above \$136,002.24 and the tax was \$597.89 too high.”
- Should read: “, which adds \$509.63 of tax. Its answer is \$597.89 too high, and nothing it wrote explains the other \$88.26.”
- Why: The two deductions come to \$2,123.46, not about \$2,500. At 24 percent they account for \$509.63 of the \$597.89.

**Note on GLM-5.3's answer**

- Published: “the 2025 base of \$15,000”
- Should read: “a base of \$15,000”
- Why: OBBBA raised the 2025 standard deduction for a single filer to \$15,750, and the model didn't say which year its \$15,000 came from.

**Note on GPT-5.4 nano's answer**

- Published: “It claimed the standard deduction and itemization offset all income.”
- Should read: “It claimed the standard deduction and itemization largely offset the income and left effectively no tax.”
- Why: The model wrote that income is "largely offset" and the tax "effectively zero". It didn't say all income is offset.

**Note on Grok 4.5's answer**

- Published: “It assumed TCJA expiration, with a \$10,500 standard deduction, a \$5,400 personal exemption and 15/25/28% brackets.”
- Should read: “It assumed TCJA expiration: it itemized \$16,484 instead of taking a \$10,500 standard deduction, took a \$5,400 personal exemption and used 15/25/28% brackets.”
- Why: The model compared the \$10,500 with its itemized deductions and took the itemized ones. \$156,276 less \$16,484 and \$5,400 is about its \$134,400 of taxable income.

**Note on Grok Build 0.1's answer**

- Published: “a \$9,650 standard deduction, itemizing and 15/25/28% brackets.”
- Should read: “it itemized \$16,484 instead of taking a \$9,650 standard deduction and used 15/25/28% brackets.”
- Why: The model only compared the \$9,650 with its itemized deductions. \$156,276 less \$16,484 is its \$139,792 of taxable income.

**Note on Qwen3.8-Max's answer**

- Published: “So it applied none of the \$18,150 standard, \$1,123.46 senior or \$1,000 charitable deductions, and used wrong bracket parameters on top of that.”
- Should read: “It names the 2026 federal tax brackets but gives no taxable income or deductions.”
- Why: The model gave no deductions, taxable income or tax rates. An answer above that tax doesn't show which of them were wrong.

## Household 056

### `federal_income_tax_before_refundable_credits`

**Note on the question**

- Published: “-\$5,882.05”
- Should read: “-\$4,383.52”
- Why: The old figure left out the \$1,498.53 of alimony, which PolicyEngine counts as income.

### `head_medicaid_eligible`

**Note on the question**

- Published: “The wrong answers either imposed that nonexistent ESI exclusion or replaced the Medicaid MAGI calculation with a sum of inputs that the engine does not count as MAGI in that manner.”
- Should read: “Of the 11 wrong answers, nine cited employer-sponsored insurance. Of the other two, one counted the \$12,000 of financial assistance, which the engine’s MAGI leaves out, and one looked only for disability, pregnancy or another qualifying category.”
- Why: One of the 11 wrong answers mentions neither insurance nor income. It says that no disability, pregnancy or other qualifying category is given.

**Note on GPT-5.4 mini's answer**

- Published: “five years since US entry satisfies the modeled immigration rule”
- Should read: “US citizenship satisfies the modeled immigration rule”
- Why: PolicyEngine's calculation treats this person as a US citizen, so the years since entry don't matter for Medicaid.

### `self_employment_tax`

**Note on the question**

- Published: “The models went wrong in three ways. Some dropped or misread the SE income and said it fell below the \$400 threshold.”
- Should read: “Of the six wrong answers, three were \$0. Two of those said the SE income fell below the \$400 threshold, and one said there was no net SE income subject to the tax.”
- Why: Fifty-five of the 62 models were right and one gave no answer. Of the three that answered \$0, two mention the \$400 threshold and one does not.

- Published: “Some applied roughly half the combined rate.”
- Should read: “Two came out below half of \$613.22, at \$305 and \$268.”
- Why: Neither model says that it used half the rate. The one that answered \$305 names the full 15.3%, and the one that answered \$268 names no rate.

**Note on Gemini 4 Argon's answer**

- Published: “The model said the household has no net self-employment income.”
- Should read: “The model said the household has no net self-employment income subject to self-employment tax.”
- Why: The model qualified its statement with the words "subject to self-employment tax", which the note left out.

**Note on GPT-5.4 mini's answer**

- Published: “This means the model in effect applied only the employee-equivalent half of the rate.”
- Should read: “The model did not show how it got from the full rate to \$305.”
- Why: The model names the full 15.3% rate and never says that it used half. Half the rate would give \$306.61, not \$305.

**Note on GPT-5.4 nano's answer**

- Published: “, which means it understated both the rate and the base.”
- Should read: “. Its explanation gives no figure for the rate or the base it used.”
- Why: The model names no rate and no amount for the base. Its \$268 alone can't show that both were too low.

**Note on Grok 4.3's answer**

- Published: “The model used the right method (92.35% of \$4,340 times 15.3%) but did the arithmetic loosely and reported \$612 instead of \$613.22.”
- Should read: “The model started from the \$4,340 and mentioned the 92.35% step, but it named no rate and reported about \$612 instead of \$613.22.”
- Why: The model's explanation never states the 15.3% rate and shows no arithmetic. It says only "at effective rate after 92.35% deduction approx 612".

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “Every wrong model stopped at the 1.4% bracket arithmetic and never applied the threshold exemption; three of them also mis-specified the NJ income and deduction base along the way.”
- Should read: “None of the four wrong answers applied the threshold exemption. Three stopped at the 1.4% bracket arithmetic, and one worked out \$192.82 but submitted \$299.43. Three of the four also got the NJ income or the deductions wrong.”
- Why: One of the four wrong answers did not stop at the bracket arithmetic. It worked out \$192.82 and then submitted \$299.43.

## Household 057

### `federal_refundable_credits`

**Note on Claude Haiku 5.5's answer**

- Published: “Concluded that childless filers get no EITC.”
- Should read: “Concluded that childless filers in this age range get no EITC.”
- Why: The model limited its statement to childless filers "at this age range".

### `head_medicaid_eligible`

**Note on the question**

- Published: “very low countable income (\$10,400 of self-employment income, \$14 of disability benefits)”
- Should read: “very low countable income (\$4,697 for SSI, out of \$10,400 of self-employment income and small disability benefits)”
- Why: The \$10,400 and \$14 are income before SSI's exclusions. PolicyEngine counts \$4,697, which leaves \$7,231 of the \$11,928 maximum benefit.

- Published: “The head would also qualify under Louisiana's adult expansion, because household MAGI is only 0.45× FPL, far below the 138% limit.”
- Should read: “The head's income is also under the limit for Louisiana's adult expansion: household MAGI is only 0.45× FPL, far below 138%.”
- Why: The head's income is under the expansion limit, but the expansion group is only for adults who don't already qualify through a group such as SSI recipients. PolicyEngine qualifies the head as an SSI recipient, not as an expansion adult.

### `head_medicare_eligible`

**Note on the question**

- Published: “concluded that because the head is disabled and gets disability benefits, the head qualifies for Medicare under 65.”
- Should read: “concluded that the head's disability, alone or together with the disability benefits, qualifies the head for Medicare under 65.”
- Why: Six of the ten models mention the disability benefits. The other four mention only the disability.

**Note on Claude Opus 4.8's answer**

- Published: “or ALS or ESRD”
- Should read: “or Social Security disability benefits with ALS, or ESRD”
- Why: The reference explanation asks for Social Security disability benefits with ALS, not ALS alone.

**Note on Claude Sonnet 4.6's answer**

- Published: “concluded that any disabled person receiving disability benefits qualifies.”
- Should read: “concluded that the head qualifies by being disabled and receiving disability benefits.”
- Why: The model says that disabled people who receive disability benefits can qualify. It then finds this head eligible on those two facts.

**Note on GLM-5.2's answer**

- Published: “assumed the \$14 of disability benefits was SSDI and that 24 months had passed. Neither fact is listed,”
- Should read: “took the \$14 of disability benefits as a sign of SSDI or SSI and never said whether 24 months had passed. Neither SSDI nor the 24 months is listed,”
- Why: The model says the benefits indicate "SSDI/SSI receipt". It doesn't say that 24 months had passed.

**Note on GPT-5.6 Sol's answer**

- Published: “or ALS or ESRD”
- Should read: “or those benefits with ALS, or ESRD”
- Why: The reference explanation asks for Social Security disability benefits with ALS, not ALS alone.

### `self_employment_tax`

**Note on the question**

- Published: “Every wrong answer comes from inverting the \$400 floor, inventing a different floor, truncating the 0.9235 base factor, reporting the deduction instead of the tax, or bolting on a nonexistent AMT.”
- Should read: “Of the six wrong answers, one put \$10,400 below the \$400 floor, one invented a \$12,000 floor, one exempted SSTB income, one named the right formula but came out about \$5 low, one reported about half the tax, and one added Additional Medicare Tax.”
- Why: The list left out the model that treated SSTB income as not subject to the tax. The model that came out about \$5 low says it applied 92.35%, so its words don't show a truncated factor.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “The model inverted the §1402(b) de minimis rule,”
- Should read: “The model misapplied the §1402(b) de minimis rule,”
- Why: The model states the rule correctly, as a \$400 threshold required to trigger the tax. Its error is the claim that \$10,400 is below \$400.

**Note on GPT-5.4 mini's answer**

- Published: “but computed with a rounded 92% factor instead of 0.9235, since”
- Should read: “but its result fits a rounded 92% factor instead of 0.9235, since”
- Why: The model says it applied 92.35%. Its \$1,464 matches a 92% factor, but its words don't show that it used one.

**Note on GPT-5.4 nano's answer**

- Published: “is ordinary net earnings from self-employment and produces”
- Should read: “is ordinary self-employment income and produces”
- Why: The \$10,400 is the profit. Net earnings from self-employment are 92.35% of it, or \$9,604.40.

### `snap`

**Note on the question**

- Published: “minus half of the head's net self-employment earnings (92.35% of \$10,400) and \$14 of disability benefits, after the \$20 and \$65 exclusions.”
- Should read: “minus half of the head's monthly income after the \$20 and \$65 exclusions, rounded up to the next cent. Before those exclusions, the income is \$9,618.40 a year, or \$801.53 a month: net self-employment earnings (92.35% of \$10,400) plus \$14 of disability benefits.”
- Why: The \$10,400 and the \$14 are annual amounts, while the \$994 and the exclusions are monthly. The sum now shows the step from the year to the month.

**Note on Gemini 3.1 Flash-Lite Preview's answer**

- Published: “after adding the head's SSI and the 20% and \$209 deductions.”
- Should read: “after adding the head's SSI and taking off the 20% and \$209 deductions.”
- Why: The deductions are subtracted. The old wording could be read as adding them.

**Note on Grok 4.3's answer**

- Published: “Asserted that income and assets exceed the limits, but”
- Should read: “Asserted that either income and assets exceed the limits or the benefit comes to zero after deductions, but”
- Why: The model gave two possible reasons, and the note left one out.

### `spouse_medicaid_eligible`

**Note on the question**

- Published: “plus \$38 of disability benefits, against a two-person 2026 FPL near \$21,150 and a 138% cutoff near \$29,200)”
- Should read: “plus \$38 of disability benefits)”
- Why: \$21,150 is the 2025 poverty guideline for two people, and \$29,200 is about 138% of it. The 2026 guideline is higher.

- Published: “Every wrong model either invented an income excess that does not exist or applied pre-ACA categorical gatekeeping that Louisiana abolished, and each therefore returned 0 where the ADULT expansion pathway returns eligible.”
- Should read: “Of the three wrong models, one said income was too high, one looked for pregnancy or a minor child, and one wanted qualifying details beyond those in the prompt. All three returned 0 where the ADULT expansion pathway returns eligible.”
- Why: One of the three models only said that additional qualifying details were missing. It named neither excess income nor a category such as pregnancy or parenthood.

**Note on Gemini 3.5 Flash-Lite's answer**

- Published: “household MAGI is 0.45 x FPL — roughly \$10,438 against a 138% FPL expansion cutoff near \$29,200 for a household of two in 2026 — so it compared the \$10,400 self-employment figure against a threshold far lower than the one the ACA adult expansion actually applies.”
- Should read: “household MAGI is 0.45 x FPL, about a third of the 138% expansion cutoff. The model named no limit and no income figure.”
- Why: The model doesn't say which income it compared with which limit. The \$10,438 is income before the deduction for half of the self-employment tax, and \$29,200 is the 2025 cutoff.

- Published: “It also gave the spouse's disability status weight while never running the only test that governs a 20-year-old in an expansion state: MAGI at or below 138% FPL under the ADULT category.”
- Should read: “It mentioned the spouse's disability benefits but not the test that the spouse passes: MAGI at or below 138% FPL under the ADULT category.”
- Why: The model mentions the disability benefits but gives income as its reason. The adult income test isn't the only route either, because Louisiana also gives Medicaid to people who receive SSI.

### `spouse_medicare_eligible`

**Note on the question**

- Published: “Eight models treated disability status, or receipt of any disability benefit, as enough for Medicare and answered Yes.”
- Should read: “Eight models answered Yes because of the spouse's disability or disability benefits. One of them assumed that the 24 months had been met.”
- Why: One of the eight models names the 24-month rule and says it assumes the waiting period has been met.

**Note on Claude Fable 5's answer**

- Published: “ALS, or ESRD”
- Should read: “Social Security disability benefits with ALS, or ESRD”
- Why: The reference explanation asks for Social Security disability benefits with ALS, not ALS alone.

**Note on DeepSeek V4.1 Flash's answer**

- Published: “ALS, or ESRD”
- Should read: “Social Security disability benefits with ALS, or ESRD”
- Why: The reference explanation asks for Social Security disability benefits with ALS, not ALS alone.

**Note on GPT-5.6 Sol's answer**

- Published: “ALS, or ESRD”
- Should read: “Social Security disability benefits with ALS, or ESRD”
- Why: The reference explanation asks for Social Security disability benefits with ALS, not ALS alone.

**Note on GPT-6 Astra's answer**

- Published: “ALS, or ESRD”
- Should read: “Social Security disability benefits with ALS, or ESRD”
- Why: The reference explanation asks for Social Security disability benefits with ALS, not ALS alone.

**Note on GPT-6.1 Sol's answer**

- Published: “ALS, or ESRD”
- Should read: “Social Security disability benefits with ALS, or ESRD”
- Why: The reference explanation asks for Social Security disability benefits with ALS, not ALS alone.

**Note on Kimi K3's answer**

- Published: “ALS, or ESRD”
- Should read: “Social Security disability benefits with ALS, or ESRD”
- Why: The reference explanation asks for Social Security disability benefits with ALS, not ALS alone.

### `ssi`

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “paid each the individual FBR, adding up to \$18,615.”
- Should read: “worked out a benefit for each, about \$561 a month for the head and \$991 for the spouse, adding up to about \$18,615 a year.”
- Why: The model took the head's countable income off first. It put the head at about \$561 a month, well below the individual rate.

**Note on Ergo 1.0's answer**

- Published: “the scored reading pays only the head at \$994.”
- Should read: “the scored reading uses the head-only \$994 rate.”
- Why: The \$994 is the monthly rate before income is taken off. The scored reading pays the head \$635.74 a month.

**Note on Gemini 3.7 Flash's answer**

- Published: “The \$13,123 equals a \$1,486 couple FBR minus \$4,709 of countable income from gross \$10,400.”
- Should read: “The \$13,123 fits a couple rate of \$17,832 a year (\$1,486 a month) minus \$4,709 a year of countable income from gross \$10,400, although the model gave neither figure.”
- Why: The note subtracted an annual amount from a monthly rate. Twelve times \$1,486 is \$17,832, and \$17,832 minus \$4,709 is \$13,123.

- Published: “The scored reading pays only the head at \$994, and”
- Should read: “The scored reading uses the head-only \$994 rate and gives \$7,628.88, and”
- Why: The \$994 is the monthly rate before income is taken off. The scored reading pays the head \$635.74 a month, or \$7,628.88 a year.

**Note on GPT-5.6 Luna's answer**

- Published: “The \$12,590 equals the 2025 \$1,450 couple rate minus \$400.84 of monthly countable income.”
- Should read: “The \$12,590 matches 12 payments of \$1,049.16, the 2025 \$1,450 couple rate minus \$400.84 of monthly countable income.”
- Why: The subtraction gives \$1,049.16 a month. Twelve times that is \$12,589.92.

- Published: “the scored reading pays only the head at \$994.”
- Should read: “the scored reading pays only the head, starting from the \$994 individual rate.”
- Why: The \$994 is the monthly rate before income is taken off. The scored reading pays the head \$635.74 a month.

**Note on GPT-5.6 Sol's answer**

- Published: “It paid the 2026 couple maximum”
- Should read: “It started from the 2026 couple maximum”
- Why: The model reduced the couple maximum for countable income. Its \$13,183 is below the maximum of \$17,892.

**Note on GPT-6 Astra's answer**

- Published: “the scored reading pays only the head at \$994 a month.”
- Should read: “the scored reading uses the head-only rate of \$994 a month.”
- Why: The \$994 is the monthly rate before income is taken off. The scored reading pays the head \$635.74 a month.

**Note on GPT-6.1 Terra's answer**

- Published: “The scored reading pays only the head at \$994, and”
- Should read: “The scored reading uses the head-only \$994 rate and gives \$7,628.88, and”
- Why: The \$994 is the monthly rate before income is taken off. The scored reading pays the head \$635.74 a month, or \$7,628.88 a year.

**Note on GPT-6.3 Astra's answer**

- Published: “halved gross earnings instead of”
- Should read: “applied the exclusions and the half disregard to gross earnings instead of”
- Why: The model took the exclusions off the earnings first and halved what was left.

**Note on MiniMax M3's answer**

- Published: “It inferred ineligibility from the small disability-benefit amounts instead of running the SSI test.”
- Should read: “It took the small disability-benefit amounts as a sign that the couple gets no substantial SSI, and said the SSI calculation yields zero without showing it.”
- Why: The model says the small amounts show that no substantial SSI is being received. It then says the calculation under PolicyEngine yields zero.

**Note on Muse Spark 1.3's answer**

- Published: “the scored reading pays only the head at \$994.”
- Should read: “the scored reading uses the head-only \$994 rate.”
- Why: The \$994 is the monthly rate before income is taken off. The scored reading pays the head \$635.74 a month.

**Note on GLM-5.3-Flash (preview)'s answer**

- Published: “the scored reading pays only the head at \$994.”
- Should read: “the scored reading uses the head-only \$994 rate.”
- Why: The \$994 is the monthly rate before income is taken off. The scored reading pays the head \$635.74 a month.

### `state_income_tax_before_refundable_credits`

**Note on the question**

- Published: “This household's only taxable income is \$10,400 of SSTB self-employment income, yielding federal AGI of about \$9,665 after”
- Should read: “This household's only income that counts for tax is \$10,400 of SSTB self-employment income and \$38 of disability benefits, yielding federal AGI of about \$9,703 after”
- Why: PolicyEngine's calculation has federal AGI of \$9,703.26: \$10,400 of self-employment income and \$38 of disability benefits, less \$734.74 for half of the self-employment tax.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “is \$25,000 (indexed beginning 2026), which exceeds the household's \~\$9,665 federal AGI”
- Should read: “is about \$25,700 in 2026 (\$25,000 before indexing), which exceeds the household's \~\$9,703 federal AGI”
- Why: PolicyEngine's calculation has federal AGI of \$9,703.26: \$10,400 of self-employment income and \$38 of disability benefits, less \$734.74 for half of the self-employment tax. It has a 2026 standard deduction of \$25,676, which is \$25,000 raised with prices.

**Note on Grok Build 0.1's answer**

- Published: “The \$25,000 standard deduction alone wipes out the \~\$9,665 federal AGI”
- Should read: “The 2026 standard deduction of about \$25,700 alone wipes out the \~\$9,703 federal AGI”
- Why: PolicyEngine's calculation has federal AGI of \$9,703.26: \$10,400 of self-employment income and \$38 of disability benefits, less \$734.74 for half of the self-employment tax. It has a 2026 standard deduction of \$25,676, which is \$25,000 raised with prices.

**Note on Kimi K2.6's answer**

- Published: “runs \$10,400 of SSTB self-employment income to roughly \$9,665 federal AGI after the deductible half of self-employment tax, then against Louisiana's \$25,000 married-filing-jointly standard deduction”
- Should read: “runs \$10,400 of SSTB self-employment income and \$38 of disability benefits to roughly \$9,703 federal AGI after the deductible half of self-employment tax, then against Louisiana's 2026 married-filing-jointly standard deduction of about \$25,700”
- Why: PolicyEngine's calculation has federal AGI of \$9,703.26: \$10,400 of self-employment income and \$38 of disability benefits, less \$734.74 for half of the self-employment tax. It has a 2026 standard deduction of \$25,676, which is \$25,000 raised with prices.

### `state_refundable_credits`

**Note on the question**

- Published: “Most of the models that missed either said Louisiana has no refundable credit or assumed a childless couple with no wages gets no EITC.”
- Should read: “Of the 35 models with a wrong answer, 27 answered \$0, and most of those said that no refundable Louisiana credit applies to this household.”
- Why: Eight of the 35 wrong answers were above \$0. The \$0 answers give more reasons than the two the note named, such as the spouse's age, and most of them say that no refundable Louisiana credit applies to this household.

**Note on Claude Opus 4.8's answer**

- Published: “but assumed the childless federal EITC was negligible and rounded it to zero.”
- Should read: “but called the childless EITC minimal and rounded the state credit to zero, although 5% of its own \$218 federal EITC is \$10.90.”
- Why: The model rounded the state credits to zero, not the federal one. Its own answer for the federal credit is \$218.

**Note on Claude Sonnet 4.6's answer**

- Published: “It stated Louisiana has no state EITC.”
- Should read: “It stated that Louisiana has no state EITC for this household.”
- Why: The model says that no refundable Louisiana credit, a state EITC included, is available for this household.

**Note on DeepSeek V4 Flash 0731's answer**

- Published: “It used \$632 for the federal childless EITC maximum, which is the 2024 figure.”
- Should read: “It used \$632, the 2024 childless maximum, as the federal EITC, although its own federal answer was \$650.”
- Why: The model calls \$632 the federal credit, not the maximum. In its federal answer it gives \$650 as the 2026 maximum.

**Note on Gemini 3 Flash Preview's answer**

- Published: “but an outdated federal childless EITC of \$630.”
- Should read: “but a wrong estimate of \$630 for the federal childless EITC.”
- Why: The model gives \$630 as its own estimate for 2026, so it isn't an outdated figure.

## Household 059

### `federal_income_tax_before_refundable_credits`

**Note on Claude Haiku 5.5's answer**

- Published: “The model treated taxable Social Security as roughly 85% of benefits. The tiered formula gives only \$6,129.20 because provisional income is just \$152 over \$44,000. It also failed”
- Should read: “The model described taxable Social Security as "about 85% of 37,104 excess over threshold" and gave no amount. The tiered formula gives \$6,129.20, because provisional income is just \$152 over \$44,000. The model also failed”
- Why: The model spoke of an excess over a threshold, not of 85 percent of all benefits. It gave no amount for the taxable part.

**Note on DeepSeek V4.1 Flash's answer**

- Published: “is \$32,200 plus \$3,300 in aged additions plus the \$12,000 senior deduction. That exceeds the \$31,729.20 AGI,”
- Should read: “is \$32,200 plus \$3,300 in aged additions, and a separate senior deduction adds \$12,000. Together they exceed the \$31,729.20 AGI,”
- Why: The couple's standard deduction is \$35,500 in PolicyEngine's calculation. The \$12,000 senior deduction is separate, and the two come to \$47,500.

**Note on Gemini 3 Flash Preview's answer**

- Published: “The model mixed a post-TCJA single-level standard deduction (\$15,875) with reinstated personal exemptions, totaling \$29,125.”
- Should read: “The model added up a \$15,875 standard deduction, \$10,125 of reinstated personal exemptions and \$3,125 of additional senior deductions, \$29,125 in total.”
- Why: The standard deduction and the exemptions come to only \$26,000. The total of \$29,125 includes \$3,125 of senior deductions that the sentence left out.

**Note on Gemini 3.1 Pro Preview's answer**

- Published: “all of which exceed AGI.”
- Should read: “which together exceed AGI.”
- Why: The \$3,300 and the \$12,000 are each smaller than the income of \$31,729. The three amounts together are \$47,500, which is more.

**Note on Qwen3.7-Max's answer**

- Published: “The model applied a flat 85% to misadded gross benefits (\$37,504 instead of \$37,104), getting \$16,876 of taxable Social Security instead of the tiered-formula amount of \$6,129.20.”
- Should read: “The model put taxable Social Security at \$16,876 instead of the tiered-formula amount of \$6,129.20. It called this 85% of \$37,504, but 85% of \$37,504 is \$31,878.40, and the couple's benefits are \$37,104.”
- Why: 85 percent of \$37,504 is \$31,878.40, not \$16,876. The model's own equation doesn't work out.

**Note on Qwen3.8-Max's answer**

- Published: “, and added that credit to the tax instead of subtracting it.”
- Should read: “. A credit lowers the tax, but the model's tax rose from \$2,343.80 to \$6,088.80.”
- Why: Adding the \$6,000 credit to \$2,343.80 would give \$8,343.80. The model's \$6,088.80 is \$3,745 more than \$2,343.80, so it neither added nor subtracted the credit.
