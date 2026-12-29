---
title: Benchmark card
---

# Benchmark card

This document fixes the intended interpretation of PolicyBench.

## What PolicyBench is

PolicyBench is a public no-tool benchmark for selected person- and
household-facing tax and benefit outputs from structured household facts.

The canonical task is:

1. show the model a household description
2. request the benchmark outputs for that household
3. score the model response against the reference outputs, or, where several
   answers count, against one accepted set of answers for the household

PolicyBench measures a combined task:

- no-tool estimation
- policy-parameter recall
- structured multi-output response generation

It should not be described as a pure reasoning benchmark.

## What PolicyBench is not

PolicyBench is not:

- a production tax-and-benefit calculator
- a certification of tax-advice quality
- a general test of tool use
- an administrative-record benchmark

PolicyEngine outputs are benchmark reference outputs produced by
microsimulation, and no administrative record stands behind them.

## Canonical response contract

PolicyBench has one canonical evaluation mode.

`Benchmark runs`
- canonical leaderboard artifacts
- structured responses: whole-scenario, or one- or three-output subsets for the models recorded in the snapshot's `model_serving_config.json`
- numeric answers for every requested output
- one required non-empty explanation for each output

Structured responses are collected through the transport each model card
records: a forced answer-schema tool call (`submit_outputs`) where the card
selects the tool transport, or the same fields returned as a JSON object where
it selects JSON. For most JSON rows the card records that the provider rejects
a forced tool call: Claude Fable 5.1, Claude Fable 5.2, Claude Opus 5.5, Claude
Opus 5.6, Claude Sonnet 5.5, Claude Sonnet 5.6, DeepSeek V4.1 Flash (whose card
says the same of the V4 rows), Kimi K2.6, Kimi K3, Muse Spark 1.3, Muse Wonder,
Qwen3.7-Max and Qwen3.8-Max. The cards of DeepSeek V4 Pro, Gemini Carbon and
GLM-5.2 select JSON without recording a rejection, and the older Gemini rows
answer as JSON by the Gemini family default. The per-model transport is in the
snapshot's `model_serving_config.json`. The transport only formats the answer:
it runs no tool and returns no calculated result, so the benchmark is no-tool
in every transport.

One household can take several requests. A model that answers in subsets starts
with one request per subset. When a response leaves out an answer or an
explanation, PolicyBench asks again for that output, in up to two rounds by
default, without repeating the model's earlier answers. A synchronous run can also
resend a request cut off by its length limit, with a higher limit. If every answer
is then in but some explanations are still missing, it asks for those
explanations alone and repeats the model's own numbers. None of these follow-ups
replaces a valid earlier answer, and no request contains a reference output.

PolicyBench scores one number for each output: the one in the answer field, when
that field holds a finite number, even if the explanation ends with a different
one. Each explanation must end with `value = X`. If the answer field is missing or
unreadable, PolicyBench scores that X instead. It drops an explanation that does
not end with a readable `value = X`, and keeps the answer. When it asked for the
explanation alone, it also drops one whose X differs from the saved answer.

Other explanations are kept for auditing, scenario exploration, and
qualitative error analysis; they should not be described as faithful reasoning
traces.

## Reference outputs

PolicyBench works out 83 scored US references from the whole dollars that the
questions show, sets 42 to another value than policyengine-us 2.276.19's, each
for a reason that the reference sidecar gives, and computes each of the others
by running `policyengine_us.Simulation` from policyengine-us 2.276.19, the
newest release when PolicyBench began sweeping the references on December 28,
2026 (UTC). The accepted amounts that PolicyEngine gives were worked out on
2.247.2. All 18,731 readings behind them ran again on 2.276.19, and the 526,534
question amounts compared are identical. `docs/disclosures.md` says what the
comparison doesn't test. For household 114's Virginia tax and household 023's
California credit, PolicyBench uses the states' own rules, because PolicyEngine
has an error there. It works out New York's STAR credit, in households 082 and
118, from the law, because PolicyEngine doesn't have it. policyengine-us
2.276.19 was still the newest release when PolicyBench checked PyPI on
2026-12-29 at 14:08 UTC. From the same whole dollars, policyengine-us gives the
same 83 amounts, 81 of them exactly and two within half a cent. Its own run uses
the household data with its cents, which no model sees. No output is excluded
from scoring. The manifest also records policyengine.py 6.1.2 for provenance.
Its certified US bundle carries policyengine-us 2.2.1, and policyengine.py does
not load beside 2.276.19.

Income tax references apply the rate schedule to taxable income, to the cent,
at every income: the section 1 schedules for federal tax, and each state's own
schedule for state tax. Earned Income Tax Credit references use the percentages
with the maximum credit as the IRS prints it. Where the exact percentage
calculation gives another maximum, that answer counts too.

An answer from a printed table counts too: the IRS Tax Table, which the Form
1040 instructions direct filers with taxable income under $100,000 to use
(`reference_audit/2026-10-10-tax-table/`), the IRS's credit table, and the
printed tables or schedules of 13 states. The 2026 tables were not out by the
freeze. Where the rates changed for 2026, PolicyBench works a table amount out
from the 2025 table's income bands and the 2026 rates. Within one accepted set
of answers, an amount that builds on a table amount follows the table too.

A scored reference follows from the stated facts and from law published before
PolicyBench froze the references on 2026-07-03. Where policyengine-us projects
a 2026 amount with a price index, or carries one published after the freeze,
the reference takes the amount published before the freeze or, where none was,
the one that the law fixes from figures published by then, or else the last one
published. Eleven publication conventions set most of those amounts in the
engine, and each changes parameter values only: SNAP's October to December
months, for example, hold the FY2026 figures. Four references take a 2026
amount from the law or the state in place of a convention's 2025 one: Idaho's
untaxed income ($4,938, or $9,876 for a head of household) in households 007,
053 and 076, and Maryland's $3,400 standard deduction in household 068.

USDA published SNAP's FY2027 figures on 2026-08-21, after the freeze. An answer
that uses the new figures from October counts too, in 24 households. Every
other accepted answer keeps to the freeze.

PolicyBench first moved the references off the engine version that froze them
on 2026-09-29, to policyengine-us 2.15.17, the newest release when it began
sweeping the references that day (uploaded 00:23 UTC). policyengine-us 2.15.17
counts Maryland county income tax in its state income tax; an adapter takes it
out again, because PolicyBench's state income tax output leaves local tax out,
and every later build keeps the adapter.

Four changes between policyengine-us 1.755.4 and 2.15.17 each moved one scored
reference: New Jersey's child tax credit schedule for 2026 to 2028 (P.L.2026,
c.26, approved June 30, 2026), Arizona's broad-based categorical eligibility
limit for SNAP (200% of the poverty guideline from March 2026, up from 185%),
child support received counting as income for school meals (7 CFR
245.6(a)(5)(ii)), and the rounding of New York's Empire State child credit
phase-out. Three federal income tax outputs left scoring (below), and two state
income tax references moved by less than $1. The reference sidecar's
2026-09-29 `engine_upgrade` revision lists every change, and
`reference_audit/2026-09-28/` records the investigation and the independent
review behind each.

On 2026-10-10 PolicyBench moved the references again, from 2.15.17 to 2.38.6, a
release that fixes engine defects behind excluded outputs, and recomputed every
output under the same conventions and adapter. That version fixes the
defects behind 18 outputs. Release 20261006 excluded 14 of them, which return to
scoring; the other four are the 2026-10-06 defects below, which stay scored.
Each lands within $1 of its audited corrected value, and the sidecar's
2026-10-10 revision names the upstream fix behind it: the IRA deduction's
compensation limit and a dependent's contributions (#10032, #9801; three
outputs), the IRA deduction's active-participant phase-out (#10032; four
outputs), the IRA deduction's active-participant phase-out and California's
itemized deduction conformity (#10032, #10034), the IRA deduction's
active-participant phase-out and estate income in gross income (#10032,
#10027; two outputs), California's itemized deduction conformity (#10034),
estate income in gross income (#10027, #9633; two outputs), New Jersey's worker
unemployment and workforce contributions (#10031), Arizona's standard deduction
indexing (#9928), Ohio's medical deduction for health insurance premiums
(#10020), Colorado's 2026 sales tax refund (#9946) and New York's 2026 child and
dependent care credit (#9948). The move changes one scored reference beyond the
$1 tolerance: policyengine-us now counts Idaho's $10 permanent building fund
tax (Idaho Code 63-3082) in state income tax (#9810). It also moves two Indiana
households' local income tax onto a county the prompt does not state, and
PolicyBench excluded both outputs. One more output, a California household's
state income tax, landed on its recorded corrected value but stayed excluded: the
release's judge found that its reference rested on a further defect, California's
non-conformity to the federal educator expense deduction (FTB Instructions for
Schedule CA (540), Section C, line 11), which policyengine-us 2.38.6 still
allows. `reference_audit/2026-10-09-engine-upgrade/` holds the builder, its
evidence and the reviewed actions.

On 2026-10-13 PolicyBench moved the references a third time, from 2.38.6 to
2.41.0, the first release with every fix the previous move was waiting on, and
recomputed every output under the same conventions and adapter. The new version
fixes the defects behind nine outputs. Earlier releases excluded them, and they
return to scoring. Each lands within $1 of its audited corrected value, and the
sidecar's 2026-10-13 revision names the upstream fix behind it: Idaho's
subtraction for health insurance premiums (#10023; two outputs), Wisconsin's
retirement income exclusion before refundable credits and Wisconsin's capital
gain subtraction for distributions (#10026; two outputs), the IRA deduction's
active-participant phase-out, California's itemized deduction conformity and
California's educator expense addback (#10032, #10034, #10052) and elective
deferrals in the earned income behind the EITC and the refundable child tax
credit (#10030; four outputs). For the two Idaho outputs, the audited value is
the one the audit's fix modules give on 2.38.6, $10 above the record's, because
policyengine-us counts Idaho's $10 permanent building fund tax from 2.38.6. For
the California output, it is the value the fix modules give on 2.38.6 with the
educator expense addback this audit added, the further defect the previous move
found behind that output. The new version also fixes the heat-and-eat SNAP
utility allowance (#10033), and a SNAP output it excluded landed on its corrected
value, $3,240, but stayed excluded: as the 2026-09-29 recheck found, the stated
facts do not decide it. The prompt calls the head disabled but states no route
by which 7 U.S.C. 2012(j) makes a member disabled (with one, the allowance would
stand, at $3,576), and it does not say whether the household's $2,000 energy
subsidy is a LIHEAP payment or a State-law payment, which 7 U.S.C. 2014(k)(4)
treats differently. The move changes no scored reference, by any amount, and
removes no output from scoring. `reference_audit/2026-10-12-engine-upgrade/` holds the
builder, its evidence and the reviewed actions.

On 2026-10-23 PolicyBench moved the references a fourth time, from 2.41.0 to
2.60.0, the newest release when it began sweeping the references, and
recomputed every output under the same conventions and adapter. The move
returns no excluded output to scoring and removes none from scoring. It
changes four scored references, each for law in force before the freeze. An
elderly Californian who lives alone, whose SNAP was $0, now gets the $24
monthly minimum, $288 a year: California's modified categorical eligibility
for CalFresh applies no net income test, even to a household with an elderly
or disabled member, and the previous version applied one (#10036). Three
households in Pennsylvania and Arkansas have too much income for free or
reduced-price school lunch, but those states give students at covered schools
a free breakfast (Pennsylvania's Act 33 of 2023 and Arkansas's Act 123 of
2025), so the output asking whether PolicyEngine returns free school meal
support is now yes for each (#10238). policyengine-us models both breakfast
laws for a student at a covered school without their conditions: Pennsylvania
reimburses schools to the extent funds are available, and Arkansas serves the
breakfast on request. PolicyBench re-reviewed the 16 excluded outputs whose
values moved on 2.60.0; all stayed excluded.
`reference_audit/2026-10-22-engine-upgrade/` holds the builder, its evidence
and the reviewed actions.

On 2026-12-03 PolicyBench moved the references a fifth time, from 2.60.0 to
2.165.7, the newest release when it began sweeping the references, and
recomputed every output under the same conventions and adapter. The move
returns no excluded output to scoring and removes none from scoring. It
changes two scored references, each for law in force before the freeze.
Arkansas's charitable deduction under Ark. Code 26-51-419(a)(1) adopts IRC
section 170 as of January 1, 2019 without the federal 0.5% floor (#11286),
lowering one Arkansas household's state income tax before refundable credits
from $7,984.53 to $7,936.45. Minnesota's Laws 2026, ch. 128, art. 1, sec. 4
(signed May 27, 2026) sets a 1% charitable contribution floor in Minn. Stat.
290.0122 subd. 4(a) (#10872), raising one Minnesota household's state income
tax before refundable credits from $1,025.54 to $1,034.99. PolicyBench
re-reviewed the 16 excluded outputs whose 2.165.7 values differ from their decided
values by more than $1 (two of which moved by more than $1 from 2.60.0); all stayed
excluded. `reference_audit/2026-12-03-engine-upgrade/` holds the builder, its
evidence and the reviewed actions.

On 2026-12-06 PolicyBench moved the references a sixth time, from 2.165.7 to
2.173.0, the newest release when it began sweeping the references, and
recomputed every output under the same conventions and adapter. The move
returns no excluded output to scoring and removes none from scoring. It
changes two scored references, both under law in force before the freeze:
Wisconsin's 100% medical care insurance subtraction under Wis. Stat.
71.05(6)(b)19, 35, 38, and 42 (Schedule SB line 6; #11695), lowering two
Wisconsin households' state income tax before refundable credits from
$4,599.62 to $4,500.59 and from $878.52 to $789.81. PolicyBench re-reviewed
the 18 excluded outputs whose 2.173.0 values differ from their decided values
by more than $1 (two of which moved by more than $1 from 2.165.7); all stayed
excluded. `reference_audit/2026-12-06-engine-upgrade/` holds the builder, its
evidence and the reviewed actions.

On 2026-12-19 PolicyBench moved the references a seventh time, from 2.173.0 to
2.238.19, the newest release when it began sweeping the references, and
recomputed every output under the same conventions and adapter. The move
returns no excluded output to scoring and removes 93 outputs from scoring
because their references depend on facts the prompts leave open (91 whose
values stayed the same and two Wisconsin Form 1 table changes under #11879).
It changes two scored references, each for law in force before the freeze:
Louisiana's 200% FPL SNAP broad-based categorical eligibility and $24/month
minimum allotment ($288/year, #11908) and New Jersey's childless earned income
tax credit for filers over 64 under N.J.S.A. 54A:4-7(a)(4) ($265.60, #10525).
PolicyBench re-reviewed the 18 excluded outputs whose 2.238.19 values differ
from their decided values by more than $1 (none moved by more than $1 from
2.173.0); all stayed excluded. `reference_audit/2026-12-18-engine-upgrade/` holds
the builder, its evidence and the reviewed actions.

On 2026-12-20 PolicyBench moved the references an eighth time, from 2.238.19 to
2.239.12, the newest release when it began sweeping the references, and
recomputed every output under the same conventions and adapter. The move
returns no excluded output to scoring, removes none from scoring, and moves no
scored output beyond $1; one scored output moves within $1 (Montana TANF on
`scenario_100`, down $1.00 from $6,064.96 to $6,063.96 under #11419 adopting
Montana DPHHS TANF 001's published $725 monthly payment standard). PolicyBench
re-reviewed the 18 excluded outputs whose 2.239.12 values differ from their
decided values by more than $1 (none moved from 2.238.19); all stayed excluded.
`reference_audit/2026-12-20-engine-upgrade/` holds the builder, its evidence
and the reviewed actions.

On 2026-12-28 PolicyBench moved the references a ninth time, from 2.239.12 to
2.276.19, the newest release when it began sweeping the references, and
recomputed every output under the publication conventions, which are eleven now,
and the same adapter. The release returns 143 excluded outputs to scoring. Of
these, 133 accept several answers and ten have one answer. Of those ten, the
release changes five and works out one from the question's whole dollars, and
the prompt settles four. The release changes 130 of the 1,984 references. For 47
of them the reference sidecar gives the reason. policyengine-us 2.276.19 gives
six of those values, and another value for the other 41. The release also keeps
one published reference that policyengine-us 2.276.19 doesn't give, for this
reason: a Medicare premium the question doesn't list. The release works out the
other 83 of the 130 from the whole dollars that the questions show.
policyengine-us 2.276.19 gives the same amounts, to within half a cent, when it
gets the same whole dollars. Its own run uses the household data with its cents,
which no model saw, and gives others. Seven of them also move for another
reason, which the reference sidecar gives. Apart from the references that
rulings change and the ones worked out from the questions' whole dollars, the
move changes no scored reference, by any amount, and removes no output from
scoring. Of the 1,841 outputs that the last release scored, 107 accept several
answers now. `reference_audit/2026-12-22-engine-upgrade/` holds the builder, its
evidence and the rulings.

## Audit scope

The frozen US annotations cover 11,015 scored rows selected because their legacy
threshold score is below 1. This audit universe contains 11,008 of the
snapshot's 11,008 exact-match misses and seven exact hits. Another 3,974 scored
rows have a bounded score below 100 but fall outside the legacy-threshold
selection and have no audit annotation. Three judge models produced the
verdicts, all of them board rows: GPT-5.6 Sol through the Codex CLI for 220
cases, Claude Opus 5 through the Claude Code CLI for the 69 cases the September
5 additions joined that no later judge re-judged, and Claude Opus 5.5 for 369
cases: those the September 22, September 29, September 30, October 9, October
13, October 14, October 27, November 11, December 3, December 6, December 15,
December 20 and December 29 additions joined or a reference revision changed,
and five whose earlier verdicts an audit of the judges' transcripts could not
show came from a judge that saw only its prompt
(docs/judge_isolation_2026-09-30/REPORT.md); the manifest's
audit_annotation_artifacts.judge_provenance block carries the tally. All 658
audit cases now carry judge verdicts, leaving zero developer resolutions outside
the judge tally. Where a question has several accepted answers, the judge sees
all of them, and which one each model's answer was scored against. Verdicts
change no score. A judge verdict outside the final classes, and every
reference-suspect flag, is resolved by a recorded developer adjudication
(annotations/.../us_adjudications.json), which keeps the judge's verdict (the
case's current verdict.json; a flag an earlier judge run raised is kept and says
so) beside the decision and the reasoning. This snapshot carries 12 developer
decisions: three keep a reference that a judge doubted, and nine settle the
class of a miss that a judge left open.

No output is excluded from scoring. The last release left 143 out for every
model: 136 because they depend on an input the prompt never states, five for an
engine defect and two for an amount published after the freeze. Of those 143,
133 accept several answers now and 10 accept one. Every model is scored on all
1,984 of its requested outputs. In this release, 240 outputs in 86 households
accept several answers. `reference_readings.json` beside the frozen references
has each accepted answer, with the readings behind it and their sources, and the
manifest pins it. The [public list of open
facts](https://github.com/PolicyEngine/policybench/blob/main/docs/open_facts.md)
has 179 entries, by subject, and says which answers count for each. [How
PolicyBench decided which answers
count](https://github.com/PolicyEngine/policybench/blob/main/docs/open_facts_method.md)
has the rule and who decided what, and the
[disclosures](https://github.com/PolicyEngine/policybench/blob/main/docs/disclosures.md)
say who did the work.

These limits belong beside the scores. GPT-6.3 Astra wrote the standard and
ruled on the open facts, with Claude Opus 5.6 as second reader, and an AI agent
that runs on Claude Opus 5.6 prepared the release. Both models are on the
leaderboard. After provisional decisions, GPT-6.3 Astra reviewed anonymous
counts and quotations from the 62 evaluated models, including its own answers
and those of Claude Opus 5.6 and Claude Sonnet 5.6, alongside the second
reader's objections. It changed 28 decisions and reported seeing no scores.
PolicyBench's maintainer decided two kinds of filing status before that audit,
against GPT-6.3 Astra's earlier rulings, and overruled the audit on 12 more
kinds. The maintainer allowed either answer on deducting car loan interest. This
raised Claude Opus 5.6's score by 1.39 points, the largest increase, against
0.22 on average. Gemini Helium gained almost as much. The audit and his
decisions came after models had been scored on earlier lists of accepted
answers, and he had been sent those scores. On December 27, 2026, PolicyBench
locked a new set of lists and scored models on it, and he and the agent saw
those scores. It then corrected state taxes and credits in five households,
because the lists missed parts of state law. GPT-6.3 Astra flagged four of the
households, among them the one whose error the agent had already found, and the
agent's helpers flagged the fifth. The corrections in households 082 and 114
also changed federal tax answers. The maintainer decided that New York's STAR
credit counts. The corrections left Claude Opus 5.6's score unchanged and
widened its lead over GPT-6.2 Astra from 0.43 to 0.70 points. Without the
corrections, and with no deduction for car loan interest, Claude Opus 5.6 would
be third. GPT-6.3 Astra's comparison with state law didn't cover federal taxes
or benefits, so errors of this kind can remain there. `docs/scores_by_list.csv`
has every model's score before and after the corrections. GPT-6.3 Astra
recommended that independent reviewers who had seen no performance results
settle and freeze every decision, and PolicyBench did not follow that in full.
Several accepted answers also make a lucky guess more likely: $0 and no for
everything scores 68.1%, and in 16 yes-or-no questions either answer counts,
whatever else a model answers.

The prompt states disability as one general fact (any of the six Current
Population Survey disability-difficulty items). SSI, SNAP, Medicare and the tax
code each apply their own determination, which no benchmark person carries
(manuscript section "Disability in the household facts"). The references take
the non-disabled path unless another listed fact establishes the determination.
Household 080's SNAP is the one exception: there, the disability keeps the head
from working. Do not read a $0 SSI reference for a disabled under-65 household
member as a finding about that person's SSI eligibility. Where the listed facts
support the other reading too, and it changes an answer, both answers count.

The next five paragraphs are history. They say how earlier releases found
defects and open inputs, and which outputs they left out for them. All of those
outputs are scored now.

The September 22 audit implemented each defect it confirmed in policyengine-us
1.755.4 as a sandbox fix on that engine version and recomputed every
reference under it. Eight of those root causes were fixed in policyengine-us
after the references were frozen (#8839, #9162, #9301, #9313, #9318, #9363 and
#9586: capital gain distributions, New York's renter cap, the CalEITC's lookup
at adjusted gross income, the engine's SNAP rounding, and the SNAP child
support option, whose engine values carried the opposite meaning: the engine
excluded child support paid from gross income in Michigan, which deducts it
from net income). For the September 22 references, PolicyBench applied those
fixes on 1.755.4 to the 15 scored references they move; policyengine-us 2.15.17
contains all eight, so the references now take them from the engine. PolicyBench
kept an output excluded where an unfixed cause also moved it. The capital
gain fix as first built also applied Wisconsin's capital gain exclusion to the
distributions, which the upstream fix did not; that part was recorded as its
own defect, which policyengine-us fixed later (#10026).

On policyengine-us 2.15.17, PolicyBench re-ran four of the September 22 sweeps
behind the exclusions of the time over every output: the IRA deduction limit
fix, the net investment income tax definition, and the readings for mortgage
residence and 40 unlisted weekly hours. It ran a new sweep for the state and
local tax refund reading. Set against the same 2.15.17 calculation without its
fix or reading, no sweep moves a scored output by more than the $1 exact-match
tolerance, and three scored outputs move by less. The other ten defect fixes
and the other readings (SSI's definition of disability, months of SSDI receipt,
survivor benefits, disability coverage, adult dependents and Massachusetts bank
interest) ran on 1.755.4 only. The engine-upgrade review covered the outputs
the upgrade moved, and through them it flagged a California household head's
Medicaid eligibility. California's Working Disabled Program requires SSI's
definition of disability (42 CFR 435.540(a)), and the reading of that
definition does not move the output on 2.15.17, because the engine's test for
the program reads the general disability flag. So an output that one of those
fixes or readings would move on 2.15.17, but did not move on 1.755.4, could
still have been scored on one answer.

On 2026-10-05 a review of release dashboard-data-20260930 swept every output on
policyengine-us 2.15.17 under readings of three inputs no prompt states: the
state income tax in the federal state and local tax deduction, which
policyengine-us fills with a formula estimate of withholding on federal
adjusted gross income (`reference_audit/2026-10-05/`); Medicare enrollment and
the Part B premium, which policyengine-us assumes for every Medicare-eligible
person (`reference_audit/2026-10-05-medicare-part-b/`); and whether the
employer deducts an employee share of a state paid-leave or disability premium
that the law lets it deduct but does not require
(`reference_audit/2026-10-05-payroll/`). Each sweep's baseline reproduces all
1,928 references that release scored. Beyond the $1 tolerance the sweeps move
eight scored outputs, which PolicyBench excluded: the federal income tax of
three households, one household's Virginia income tax, and the payroll tax of
four households in Minnesota, Colorado, Massachusetts and New York. They also
move two federal income tax outputs that were already excluded, and no output
that stayed scored, by any amount. No judge had flagged the eight. This release
scores all of them. PolicyBench assumes the ordinary employee contribution in
Minnesota and New York, so those two references count it. Minnesota requires
employees to pay the remaining premium, if any, after the employer's
contribution. New York establishes an employee contribution and authorizes
payroll collection. Colorado and Massachusetts leave the share to the employer,
so those two references do not count it.

On 2026-10-06 PolicyBench ruled to exclude ten more outputs. Eight came from a
reference adversary (`reference_audit/2026-10-05-reference-adversary/`), which
flags the scored outputs where many models, or several of the strongest, agree
on an answer the reference does not give. A judge that cannot yet see the
engine's derivation works each flagged output from primary law, and only then
reconciles its answer with the derivation. The adversary flagged 61 outputs and
ran 52, the other nine belonging to other audits, and it held 45 references. An
independent check of its seven other verdicts confirmed four as engine defects
(Arizona's 2026 standard deduction left unindexed, Ohio's medical deduction for
health insurance premiums, Colorado's 2026 sales tax refund, and New York's
2026 child and dependent care credit), refuted two (the Medicaid eligibility of
two children in a North Carolina household; those references stood), and found
the seventh to be a question of definition: where a dependent must file their
own return, the output definitions do not say whether the household's income
tax includes it, which reaches four outputs in a Pennsylvania and a Missouri
household. The other two are the state income tax of two Louisiana households,
whose references rested on a standard deduction that Louisiana published after
the freeze (`reference_audit/2026-10-05-louisiana/`). The 2026-10-10 engine
move fixed the four defects, so those four outputs stayed scored; PolicyBench
excluded the other six.

On 2026-11-01 PolicyBench ruled to exclude one more output, a Minnesota
household's state refundable credits
(`reference_audit/2026-10-29-mn-renters-crp/`). The second review of release
dashboard-data-20261027 found on 2026-10-29 that its reference rests on an input
no prompt states: a qualifying Certificate of Rent Paid, which Minn. Stat.
290.0693 subd. 4 requires the owner or managing agent of a rented homestead to
furnish to a renter on December 31. policyengine-us 2.60.0 grants Minnesota's
renter's credit only with that certificate, an input that defaults to false. The
prompt lists the household's rent and states no certificate, so the reference
gives no credit, and the prompt's rule that an unlisted boolean is false gives
the same reading. Read as a renter who holds the certificate, the credit, and
with it the output, is $1,921. The audit's sweep reproduces every scored
Minnesota reference as built, and the certificate moves this output alone.
Release dashboard-data-20261027 kept the output scored. The release of December
29, 2026 scores it again, with one accepted target: $1,921.1665, or $1,921.17
rounded to cents, the credit with the certificate.

Canonical runs require numeric answers and explanations for each requested
output. If future prompt-contract ablations omit explanations, they should be
labeled as ablations and not mixed into leaderboard claims.

CLI default outputs under `results/local/` are scratch artifacts. The canonical
leaderboard snapshots are the frozen ones under `paper/snapshot/`.

Operational paid runs should follow the repository runbook
([`docs/runbook.md`](runbook.md)): fixed scenario manifests, Claude models in
serial timeout-safe mode, non-Claude models in bounded parallel mode, and one
final merge/export pass.

## Output specification

Benchmark scope is defined in `policybench/benchmark_specs.json`. New CLI runs
default to `headline`.

`headline`
- headline scope for current runs
- includes person- or household-facing outputs that are directly interpretable
  as taxes, benefits, health-related support, or coverage eligibility
- excludes AGI-like intermediate tax bases and payroll subcomponents from the
  public ranking
- expands person-native coverage outputs to the people shown in the prompt and
  aggregates other lower-entity outputs to the household before scoring
- scores coverage eligibility as binary outputs in the main ranking
- weights each coverage output by a PolicyEngine dollar value for the coverage
  (`impact_weight_variable` in `benchmark_specs.json`), counted for the people or
  households in the source population whose flag is positive

By default the leaderboard ranks models by household-impact-weighted Exact. An
amount is Exact when it is within one currency unit of the accepted answer, and
a flag when it matches. Where an output has one accepted answer, that answer is
the reference. Some outputs accept several answers: the prompt or the question
leaves a fact open, a printed table or a rounding gives another amount than the
exact rates, or SNAP's new amounts from October count beside the earlier ones.
Each valid combination of readings gives one set of answers for the household,
and PolicyBench scores a model on the set that gives it the highest weighted
exact-match rate there. Every other score keeps that set. Where two sets tie,
PolicyBench takes the one that credits the alphabetically first outputs, then
the first listed. The reference is the answer in the first set. An amount
between two accepted ones counts only if it is within one currency unit of the
one the model is scored on.

To decide which readings are valid, PolicyBench follows a written standard
([how PolicyBench decided which answers
count](https://github.com/PolicyEngine/policybench/blob/main/docs/open_facts_method.md)).
The text of the prompt comes first. Then comes the law public by 2026-07-03,
and then what a careful preparer would assume. The prompt says that a number it
doesn't list is zero and that any other fact it doesn't list is false. The
standard starts there. An ordinary interpretation of something that the
household actually reports can outweigh that starting assumption. An
interpretation that requires a separate transaction that the prompt doesn't
report gets less weight. One answer counts where it follows from the prompt and
the others need a fact that nothing supports. Several count where each has an
ordinary explanation. A listed fact can support several legal classifications.
A yes-or-no question accepts both answers only when compatible readings give
different results.

The questions show whole dollars, and the household data has cents. PolicyBench
works out every accepted answer from the whole dollars that the prompt shows.
An answer that is right only with the cents does not count.

Each output has one weight, even when it is asked for several people in a
household. For the default weights, PolicyBench takes the absolute size of each
output in a source household and divides it by the household's absolute net
income, or by the total size of its benchmark outputs where that is larger. It
then averages these shares over the source population, using each household's
population weight. The Aggregate view weights outputs by their total size in that
population, and the Equal view gives every output the same weight. Coverage values
count in the first two. All three sets of weights are in
`policybench/population_weights.json`.

Within a benchmark household, an output's weight is split evenly among the people
it is asked for, and the weights of the outputs scored there are rescaled to sum
to one. Each household then counts equally in a model's score.

Each output spec records the benchmark id, PolicyEngine variable, prompt text,
metric type, aggregation rule, role, output set, and sign in household net
income.

Output selection follows a net-income-oriented rule. The benchmark includes
direct tax, credit, benefit, health-support, and coverage outputs that can be
asked from household facts. It excludes intermediate tax bases, payroll
subcomponents, outputs needing unavailable history or local market data, and
outputs that are primarily take-up or imputation assignments. WIC is requested
as person-level eligibility, with no dollar amount. WIC also requires a finding
of nutritional risk (42 U.S.C. 1786(d)(1)), which the prompt doesn't list. In
households 008, 012, 030 and 109, both answers count: yes with the finding, and
no without it. In household 054, the prompt lists WIC, which takes a finding,
so the two-year-old qualifies.

## Snapshot policy

The live site can change after new runs are added.

Paper tables and manuscript claims should be tied to a frozen export snapshot.
Each paper should report the exact export date, committed export artifact,
artifact hashes, source run labels, model set, household sample, output set, and
policy period used for manuscript claims. For the current US release, that means
US tax year 2026.

The public scenario explorer exposes the household prompts, model outputs, and
reference outputs. The public leaderboard should therefore be treated as an
open-set benchmark with possible leakage from released cases into future model
behavior or benchmark-specific prompting. Future protected leaderboard claims
require a separate held-out or rotating evaluation set.

## Protected split

`policybench reference-outputs --private-fraction <f> --split-seed <n>`
reserves a deterministic subset of sampled households for a private
evaluation split. Public files keep their standard names, so every existing
consumer is unaffected; the private split goes to sibling
`reference_outputs-private.csv` / `scenarios-private.csv` files (with
`.meta.json` sidecars recording `split`, `private_fraction`, and
`split_seed`). Membership is a pure function of the scenario id and the split
seed, so regeneration reproduces the same partition regardless of sampling
order.

Discipline for private files:

- Never commit or publish them, or any dashboard payload made from them. Only
  aggregate scores from the private split may be released.
- Run evaluations on the private split by passing the private manifest
  (`--scenario-manifest .../scenarios-private.csv`), its size (`-n`) and a
  separate predictions path (`-o`).
- Give `analyze` the private references (`-g`), predictions (`-p`) and manifest
  (`-s`), and a separate output folder (`-o`). It also writes a dashboard payload
  holding the private households, by default to `app/src/data.json`, so send that
  to a private path with `--app-data-output`. `--sample-weights` writes no payload,
  but its scores use different weights from the leaderboard's.
- Activation is a snapshot decision: the current 2026-12-29 snapshot scores 100
  public households whose scenario manifest was generated on 2026-06-12 from a
  125-household request split with seed 1042. It does not report protected
  scores. The first snapshot that reports protected scores should state both
  splits' sizes and the split seed's custody (who can regenerate membership).
- Prompt canaries (unique strings embedded in private-split prompts to detect
  future training contamination) are planned for the same snapshot that
  activates the split, since adding them changes prompt text and therefore
  benchmark identity.

## Evaluation conditions

The benchmark currently has one condition, `no_tools`. That label is attached
at dashboard-export time (`build_dashboard_payload` in
`policybench/analysis.py`), and run artifacts do not carry it: prediction
CSVs have no condition column, and the eval loop does not parameterize it.
Adding a second condition (web search, tool-assisted) therefore requires
threading a `condition` field through run storage and analysis before the
export (tracked as part of the run-store cutover). It needs no new UI work:
the site's types and leaderboard already filter on `condition`.

## Cost basis

Each frozen row uses its recorded per-call cost: reconstructed from token counts
at the list price configured at request time, or the provider-reported charge
where no reconstruction was available. A list-price override applies to
requests made after it is set and leaves recorded costs unchanged. Published
model costs retain these recorded totals, and no past call is repriced at
today's rates. GPT-5.5 ran
through OpenAI's batch API, and its costs are reconstructed at standard
synchronous rates. Claude Fable 5's board rows carry no usage fields: they were
rebuilt from release dashboard-data-20260701 without them. Its published cost,
tokens and latency come from the per-call rows of its original run, which that
release publishes as `claude-fable-5-predictions.csv.gz`.

The harness caches provider responses on disk, keyed on the request and the
prompt contract version (`policybench/cache.py`). A request identical to an
earlier one returns the cached response, and its row records that response's
answers and tokens. Its cost is computed from the replayed response when the
row is written: its token counts at the list prices then in effect
(PolicyBench's own price for the model where it sets one, otherwise litellm's
price table), or the provider's charge embedded in it where no reconstruction
exists. Each
household's cost counts its responses once, whether or not the board run paid
for them, and leaves out spend on attempts that did not reach the board.

## Latency basis

Each prediction row records its household's request time divided among the
household's rows, so a household's latency is the sum over its rows
(`analysis.household_latency_seconds`). A household that needs several calls
(one or three outputs per request, a repair, or a re-request with a larger
completion budget) makes them one after another and records their sum. A
request the harness retries after a provider error is timed only on the
attempt that succeeded. Published `latencySeconds` is the median
across households. A household with no recorded time is left out of the
median, so GPT-5.5, whose batch rows record none, has no latency.

A cached response is answered in hundredths of a second, and its row records
that lookup as the call's latency. In the frozen predictions, 332 households
sum to under a second, all under 0.12 s; the fastest live household takes
1.75 s. The audit (`docs/latency_replay_audit.md`, with every household in
`docs/latency_replay_audit/households.csv`) traces 330 of them to an earlier
request on the same household. The other two (Grok 4.3's scenario_000 and
Claude Haiku 4.5's scenario_009) come from runs that predate per-call
timestamps and left no cache or ledger. Another 33 households replay their
first recorded call and then reach the provider, so their times leave out that
call.

- Qwen3.7-Max (93 households), GLM-5.2 (80), Kimi K2.6 (75) and MiniMax M3
  (53) were finished over several passes, each of which replayed the earlier
  passes' successes. Their published medians, 0.003 to 0.033 seconds, are
  cache lookups that measure no model latency, and the paper shows them as a dash.
- Claude Sonnet 5 (9 households) replays its smoke and two restarted chunks.
  Muse Spark 1.3 (4) and Muse Wonder, Claude Opus 5.5, Claude Haiku 5.5 and
  Ergo 1.0 (2 each) replay their onboarding smokes. DeepSeek V4 Pro and GPT-5.6 Sol,
  Luna and Terra (2 each) replay requests sent minutes to an hour before
  their runs. Replays can only lower a median. Dropping these households would
  raise no published median by more than 2.5 seconds (DeepSeek V4 Pro, 169.9
  to 172.4 s).
- The 33 partial replays are in GLM-5.3 (18), GLM-5.3-Flash (preview) (4),
  Kimi K2.6 (4), Claude Sonnet 5 (2), Kimi K3 (2), and GLM-5.2, MiniMax M3 and
  Qwen3.7-Max (1 each).

The leaderboard does not display latency. Whether published medians should
leave out replayed households is an open methodology decision.

## Country data paths

### United States

The US benchmark uses households sampled from the certified PolicyEngine
Microcosm dataset and scores outputs against PolicyEngine US reference outputs.

### United Kingdom

The repository retains legacy UK-calibrated transfer-path support, but the
current public release is US-only. If UK results are revived, describe that path
as a public UK transfer path for benchmarking. It does not replace enhanced
Family Resources Survey (FRS) microdata, and its households are not a
population-representative UK sample.

The UK path samples households from the public calibrated transfer dataset in
`PolicyEngine/policyengine-uk-data` (`enhanced_cps_2025.h5`, pinned to commit
`6b1f80e` and its sha256). Those records are PolicyEngine US households
re-weighted to UK targets, and they carry no State
Pension: every pension-age person in the sample has none, and the prompt says
so by listing none. Since October 2026 the path works as follows.

- **Reference-period inputs.** The artifact stores the 2025 survey year.
  PolicyEngine UK uprates stored incomes, rents and savings when it calculates
  2026-27, so the prompt shows the uprated 2026-27 amounts the reference uses.
- **References from the prompted facts.** Each UK reference is a PolicyEngine
  UK household simulation of exactly the facts the prompt lists, one simulation
  per household, as on the US path. Facts the source record holds and the
  prompt omits (for example Universal Credit deductions, or the seeded draw
  that marks some 2026 health-element claimants as new) cannot move a
  reference. `calculate_uk_transfer_microsimulation_values` recomputes the
  outputs from the full records as a cross-check.
- **Derived facts stated.** Where PolicyEngine UK derives a fact that changes
  an output, the prompt states it: each person's sex and date of birth (State
  Pension age and the Pension Credit savings credit cutoff), the education
  status of anyone aged 16 to 19 (qualifying young person rules), and an
  adult's limited capability for work and work-related activity for Universal
  Credit, held since before 6 April 2026.
- **Relationships and locality stated.** The prompt says two listed adults are
  a couple who are not married or in a civil partnership, and the reference
  supplies exactly that (claimant and partner flags, no marriage), so neither
  PE-UK's presumed-child rule nor its presumption that couples are married
  applies. A private renter's prompt states a Broad Rental Market Area: a
  fixed area within each region, since the transfer data records none and
  PE-UK otherwise reads Maidstone's Local Housing Allowance everywhere.
  Someone in non-advanced education has the age it began stated (16 where
  the scenario gives none).
- **Facts as shown.** Every UK amount is the whole number the prompt shows,
  and every rate the four significant figures it shows, so the reference uses
  the stated figure in place of an unrounded uprated one.
- **Pension contributions.** PolicyEngine UK deducts both kinds of
  contribution from taxable income and neither from adjusted net income, so
  they do not lower the High Income Child Benefit Charge or the personal
  allowance taper (policyengine-uk #2243). The prompt states that convention
  for each: employee contributions under a net pay arrangement, and personal
  contributions as a gross amount. It does not call personal contributions
  relief at source, which works differently and which the reference does not
  model.
- **One canonical scenario.** The prompt renderer and the reference builder
  both start from `canonical_uk_scenario`, which applies these conventions,
  so a scenario loaded from a manifest gives each the same facts.
- **Engine-version guards.** Reference generation stops if the artifact stores
  a variable the installed PolicyEngine UK does not define, or if a derived
  fact the prompt states is renamed, so a model release cannot silently drop
  an input from the reference while it still reaches the prompt.

## Naming discipline

Public prose should prefer:

- `reference outputs`
- `frozen snapshot`
- `public calibrated transfer dataset`
- separate country leaderboards

Public prose should avoid:

- unqualified `truth` language for reference outputs
- `current best model` without a dated snapshot
- `first public benchmark`
- collapsing country scores into a universal model ranking

### Model display names

- **Artifact keys stay immutable:** Every model's canonical artifact key, API id record, and `/model/<id>` URL slug stay fixed as queried (for example, `gemini-4-hydrogen` or `ox-alpha`), so display-name updates never alter sealed release payloads or break links.
- **Display names track current provider naming:** Leaderboard labels, charts, model pages, and the current manuscript use each model's current official display name from its provider's primary model or pricing documentation (for example, `Gemini Carbon`, `Gemini Hydrogen`, `Gemini Neon`, and `Gemini Helium`; `GLM-5.3-Flash (preview)` for `ox-alpha`).
- **Retired models keep their last official name:** A model deprecated and removed before a provider rebranding retains its last official provider display name (for example, `Gemini 4 Argon`, shut down December 15, 2026).
- **Historical notes stay as published:** Dated release notes (`app/src/notes/`) keep the names used when written.
- **App and paper stay synced:** `app/src/modelMeta.ts` (`MODEL_LABELS`) and `policybench/paper_results.py` (`MODEL_DISPLAY_NAMES`) must agree on every board model (enforced in CI).

## Minimum reporting standard

Every public writeup should state:

- the frozen export artifact and, when available, source run labels
- the frozen scenario manifests and reference-output artifacts, or a durable
  external artifact bundle containing them
- the scored outputs included
- the output set used
- whether the claim refers to the live site or a frozen paper snapshot
- whether UK results come from the public transfer dataset or a later artifact
- whether any cross-country comparison is descriptive or score-producing
- sensitivity checks for at least amount-only, binary-only, positive-reference
  cases, zero-reference cases, country-only rankings, and household-equal
  impact scores when available
