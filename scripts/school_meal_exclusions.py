"""Exclude by rule the school-meal cells the engine's gaps can touch (d2758).

Max ruled d2758 on 2026-11-11: exclude by rule the free and reduced-price
school-meal cells of households that policyengine-us 2.90.4's gaps can touch,
in place of prompt conventions that contradict the law. It replaces d2754.

The rule reads three things only: the household's stated facts (the scenario
a prompt renders), the engine's parameter files and the state records file
beside this script (school_meal_state_records.json), each pinned below by
SHA-256. It reads no reference and no model's answer, so it cannot select on
outcomes. It covers both outputs, free_school_meals_eligible and
reduced_price_school_meals_eligible, and writes the study's supplementary
exclusions format ({"exclusions": [{scenario_id, variable, documentation}]}).

A cell is excluded when some reading among those its clauses list can give
another answer than the engine for some value of what the stated facts leave
open. For two kinds of gap, one no one has found yet falls to exclusion: an
income source (U1 takes every source the engine counts as open unless a
citation shows the law counts it in full, F2 takes every source it leaves out
as open, and a stated field the tables do not class stops the rule), and, in
a state whose record is not complete, a state program the engine does not
model (UNRECORDED reads the state as if it had one). That default adds a
program; it takes none away. A program the engine models but a school may
not get (Colorado's, Michigan's and Minnesota's free meals where a school
could take them only through the Community Eligibility Provision, Rhode
Island's and Utah's coverage of the reduced price if the money falls short,
New Hampshire's breakfast coverage where a charge is disputed) is read
without it only where the records mark its participation "condition". A
third kind, a free meal beyond a student's own eligibility and state
programs (the Community Eligibility Provision, Provisions 2 and 3, a
non-pricing program, a district's own funds), the definitions' words leave
out: their school makes meals free only through those. Any other gap counts
only once a clause names it; the study's prep record
(reviews/web-stage-r5-prep/FINDINGS.md, D1 rounds 3 and 4) lists each rule
of the law the definitions name and what covers it.
The clauses, each with its finding:

- guideline-year: 42 U.S.C. 1758(b)(1)(A) sets income guidelines for each
  July-to-June school year, so January to June 2026 use the 2025 HHS poverty
  guideline and July to December the 2026 one; the engine uses the 2026
  guideline all year (gov/usda/school_meals/state_free_income_limit.yaml:6-9).
- program-date: the parameter files date some programs within 2026 (CT, SC, NE,
  SD and HI from 2026-07-01); the engine reads every parameter at 2026-01-01.
- State programs, from the records (school_meal_state_records.json, which
  holds the 51-jurisdiction survey): each program the engine does not model
  adds a reading with it, and each it models that a school gets only on a
  condition adds a reading without it, in the school years the record gives
  the program. The clause takes the program's id. The engine does not model
  F3 (GA, the appropriation for reduced-price meals), F4 (VA, Item 125 para.
  39), F6 (WA, RCW 28A.235.135: free meals at K-4 schools with 30% or more
  eligible students), U2 (MD, Meals for Achievement, Md. Code, Educ. 7-704:
  free breakfast at schools with 40% or more eligible students that the
  Department selects), U3 (OR, ORS 327.535(8): free breakfast at school
  sites with 70% or more eligible students), S-AL (the Alabama School
  Breakfast Grant), S-CO (C.R.S. 22-82.8-103(3)(b): free breakfast at
  schools with 70% or more eligible students, which matters only in the
  reading without CO-meals), S-FL (Fla. Stat. 595.405: free breakfast at
  schools with 80% or more eligible students), S-OK (the Oklahoma agency's
  July 2025 directive that districts pay for all meals), S-TX (Tex. Educ.
  Code 33.901:
  free breakfast at campuses with 80% or more eligible students), S-VA (VA,
  Item 125 C.29.b: breakfast payments a division may use to lower the price
  students pay), S-WV (the Feed to Achieve initiative) and WA-copay-lunch
  (RCW 28A.235.160(7): the lunch mandate, kept where Washington's breakfast
  payment is read as absent). It models, and the records read both ways,
  CO-meals (each participating school food authority must take the
  Community Eligibility Provision for every school that qualifies where the
  department so determines, C.R.S. 22-82.9-204(3)), MI-meals (a district at
  or above that provision's minimum must elect the provision, MCL
  388.1630d(2)(c), and the definitions' school does not operate it),
  MN-meals (a school at or above the
  federal 62.5% identified student percentage takes part only through that
  provision, Minn. Stat. 124D.111, subd. 1c(c)), HI-limit-july (HRS
  302A-404(c) reaches department schools, so not a public charter school),
  NE-copay-july (by statute a school applies and the department selects,
  Neb. Rev. Stat. 79-10,139.04, and a gift-funded cash fund pays),
  NH-copay-breakfast (RSA 189:11-a VII(b) pays a school that applies; the
  survey's researcher and verifier disagree on whether a charge is barred),
  RI-copay (R.I. Gen. Laws 16-8-10 and 16-8-10.1(a) make a reduced-price
  student's meal free "to the extent that federal, state, and other funds
  are available"),
  UT-copay-lunch (an LEA may ask parents to cover a shortfall, Utah Code
  53F-2-423(7)) and WA-copay (the state pays the copay for public school
  districts, breakfast as a budget's allowable use; whether it pays at a
  charter or state-tribal compact school is not established). The school is
  not stated, so each of these reaches every household of its state with
  someone aged 5 to 17.
- UNRECORDED: a state whose record is not complete may have a program the
  record does not list. A record is complete only where a verifier of the
  survey examined every program row and each holds, or holds in part with
  the open part recorded as a condition, or confirmed that the state has no
  program; the records file gives each record's verdict. The rule reads an
  incomplete state with breakfast and lunch free for all students. Premise:
  the survey asked for programs that make meals free, and such a program can
  turn the free output's 0 into 1 and the reduced output's 1 into 0 and
  nothing else; free meals for all do both. A program that lowered the
  reduced price without ending it would move only the reduced output's 1,
  which this reading also reaches. A program that offered the reduced price
  above 185% of the guideline would turn the reduced output's 0 into 1, which
  no clause reaches. The survey's third pass, with a verifier, found no
  state that sets a reduced price other than $0 or offers the reduced price
  above 185% in either school year: every state income limit above 185%
  makes the band free.
- F2: income the engine's school-meal income (income/sources.yaml) leaves
  out, which 7 CFR 245.6(a)(5)(ii) counts or may count: support payments,
  farm, estate and partnership income, workers' compensation, disability
  benefits, capital gains and the rest of LEFT_OUT below, and state
  supplementary payments, which the engine leaves out of school-meal income
  whenever SSI is possible. Whether some of these are income is left open:
  the rule takes each between zero and its stated amount.
- U1: income the engine counts that the law does not count in full. Every
  source in the engine's list carries the law's reading in LAW_INCOME; a
  source with no citation that the law counts it in full counts anywhere
  from zero to its stated amount: educational assistance (20 U.S.C. 1087uu;
  the USDA Eligibility Manual for School Meals, June 29, 2017, pp. 30-31),
  veterans' benefits, cash from outside the household, guaranteed income,
  miscellaneous income and survivor benefits the engine counts as
  survivor_benefits (not Social Security's, a pension's or military retired
  pay's), and the earnings of anyone who may be a child: anyone under 18, a
  head or spouse among them, and anyone at any age who is neither the head
  nor the spouse (a Dependent or a listed child). The Manual counts the
  earnings of
  "a child, regardless of age, or student grade 12 or below" only from
  full-time or regular part-time employment (p. 29), excludes infrequent
  earnings (p. 30) and calls a son or daughter away at college a child (pp.
  22-23); the facts state no one's relationship or enrollment, so such an
  adult may be the household's child. The stated earnings of a head or
  spouse aged 18 or more count in full, as regular earnings: p. 30's
  exclusion of infrequent earnings reaches adults too, but the prompt's
  preface holds work facts constant through the year "with no within-year
  income volatility" and gives wages as annual totals (TASK_PREFACE in
  policybench/prompts.py). The preface says the same of the earnings of a
  Dependent, a child, and a head or spouse under 18. The rule takes those as
  open all the same, a margin: p.
  29 counts them only from "full-time or regular part-time" employment,
  which no fact states, and the survey's fifth pass left open whether p.
  30's adoption of the Social Security Act's exclusions takes out a
  student's earnings (42 U.S.C. 1382a(b)(1)). The study's draw
  (scripts/household_set.py, d1029) leaves out every household where anyone
  but the head and spouse has earnings or other income on the draw's list
  (DEPENDENT_RETURN_INCOME_FIELDS in policybench/scenarios.py) or a loss on
  it, Social Security above $50,000, or gross income the engine counts. So
  the earnings part of U1 reaches a drawn household only through a head or
  spouse under 18, whom the filter does not cover. A member the filter
  covers may still have income off that list: educational assistance,
  veterans' benefits, cash payments from outside the household or survivor
  benefits the engine counts as survivor_benefits (not Social Security's, a
  pension's or military retired pay's), for instance. mafree and the
  board's 100 were drawn before the filter and hold earning dependents and
  children.
- LOSS: the engine nets counted losses (a rental or self-employment loss)
  into school-meal income. The Eligibility Manual (p. 28) lists a negative
  self-employment income as zero, does not reduce wages by a business loss
  and treats rental income the same way; the rule takes a loss between
  netted and zero.
- DCM: direct certification with Medicaid. FNS's demonstrations under
  section 18(c) of the National School Lunch Act (42 U.S.C. 1769(c)) let
  states certify children free when the family income Medicaid records is at
  or under 130% of the poverty level and reduced price at or under 185%
  (Eligibility Manual pp. 36-37; FNS's page, updated 2026-09-10, puts the
  states at 44 and names no list the rule can read, so the rule takes every
  state). Medicaid counts MAGI-based income (42 CFR 435.603(e): the Internal
  Revenue Code's modified adjusted gross income, 26 U.S.C. 36B(d)(2)(B), with
  a lump sum counted only in the month received, (e)(1), and scholarships
  used for education left out, (e)(2)) of the child's household (435.603(d):
  not the income of a child not expected to file, (d)(2)(i), nor that of a
  tax dependent other than a spouse or child not expected to file,
  (d)(2)(ii)) on that
  household's family size (435.603(b): a pregnant woman counts as one or two
  for the others in her household, at state option), and a state subtracts
  five points of the poverty level in some determinations ((d)(4)); the text
  read is in evidence/d2727/sources/ecfr-42-cfr-435-603. The engine models
  none of this. The rule bounds the Medicaid ratio with the stated facts. From
  below: income MAGI counts in full (DCM_COUNTED), counted at the
  self-employment share where self-employment tax applies and with a loss in
  full; every other stated income only where it is a loss; every stated
  amount that may be a deduction in computing adjusted gross income (26
  U.S.C. 62(a), evidence/d2727/sources/usc-26-62) or a pre-tax reduction of
  wages taken off (all of NOT_INCOME but DCM_NOT_DEDUCTIONS); a child's income
  only where it is a loss; each adult other than the head and spouse in or
  out of the child's household; in the young-core shape below, a reading
  that lies under the law's; where the rule takes a household without the
  head and spouse, every member's loss and the household's own over the
  guideline for one person as a floor, since those readings reach smaller
  households than the listed ones (the loss floor);
  one more member for each pregnant member; the 2026 guideline and the five
  points. From above: every stated income in
  full but what MAGI never counts (DCM_NOT_COUNTED), no deduction, a loss as
  zero, each other adult in or out, no extra member, the 2025 guideline, no
  disregard, and no bound where the engine computes unemployment
  compensation. A reading has the children certified free where the lower
  bound is at or under 130%, and reduced price where the range meets 130% to
  185%. A child certified at the reduced price whose household income is
  above 185% pays that price unless a state program makes the meal free. A
  state's free limit above the federal one (North Dakota's 225%) may read
  the certification, which counts the child at the reduced-price limit, or
  the household's income; the rule takes both. The stated annual amounts are
  read as a steady rate (Medicaid counts current monthly income,
  435.603(h)), and a pregnancy as one expected child. The demonstrations
  test the family's income "before expenses and deductions" (Eligibility
  Manual p. 37, evidence/d2727/sources/usda-eligibility-manual-2017/
  manual.txt:1470-1474), so a group Medicaid determines by another method
  (435.603(j): SSI, age, blindness or disability) or a limited-benefit group
  that may count the member alone (435.603(k): family planning under
  435.214) does not change the family income the rule reads, and the range
  stays as it is.
  The child's household (435.603(f)): the rule reads "Child N" as a child of
  the head or spouse, because the prompt labels the people Head, Spouse,
  Dependent N and Child N within one tax and benefit unit. The draw gives
  that label by age, not by parentage: every member under 18 who is not the
  head or spouse is "childN" (policybench/scenarios.py, _person_role_label).
  The household is then the head's ((f)(1), (f)(2)): the head, the spouse
  and every child, with each other adult in or out. A reader who took the
  child for the head's grandchild or sibling would reach a different
  Medicaid household: (f)(2)(i) sends a tax dependent who is not the
  taxpayer's child ((b): a natural, adopted or step child) to (f)(3)(iii),
  whose household is the child, its parents and its siblings under the
  State's age (19, or 21 for a full-time student), without the head. Where
  the household lists only a head, a spouse and children, the rule sets that
  reading aside unless the stated ages rule out a natural parent: where
  some listed child has every head and spouse less than 13 years older
  (DCM_PARENT_GAP), the rule takes it. Where the words state that a listed
  child is not related to the head or spouse (the prompt prints "is related
  to head or spouse: no" under the child), it is not their child, and the
  rule takes it too (DCM_UNRELATED). Where the household also lists
  another adult (a "Dependent N"), who may be the child's parent, the rule
  takes that reading too. The reading is every child with any subset of
  the other adults, without the head and spouse. Every listed child but a
  head or spouse counts as a sibling under the age (the draw lists as a
  child only someone under 18).
  For such a child a State may count cash support from the taxpayer who
  claims it ((d)(3)); the facts state none, so that reading puts no upper
  bound on the ratio.
  The young-core shape: where the household lists a head or spouse under
  18, an adult other than the head and spouse, and no other child, the rule
  leaves the range open. 435.603(d)(2)(ii) takes the income of a tax
  dependent who need not file out of the taxpayer's household income while
  counting the dependent; (d)(2)(i) takes out the income of a member under
  the State's age who lives with a parent and need not file, and a listed
  adult may be that parent (a looser reading reaches a member of any age);
  and the demonstrations certify a child who lives with a child who
  receives Medicaid (Eligibility Manual p. 37). So the rule also takes a
  household in which the members under 18 are the children: those members
  together, with any subset of the other adults, without an adult head or
  spouse, their own income counted only where it is a loss, and no upper
  bound. The loss floor above bounds each member under 18 alone. The rule
  has no filing test, so the floor lies below some of the law's readings, a
  margin; it names every member's income as left out.
- F1: the engine counts is_head_start_eligible
  (school_meals/categorical_eligibility.yaml) over the whole SPM unit, so a
  member aged 3 to 5 who passes Head Start's own income test (on Head Start
  income alone) or whose family may get SSI makes every child free; 7 CFR 245.2
  and 42 U.S.C. 1758(b)(12)(A)(iii) cover only the child enrolled in Head Start.
- F1-status: the engine also spreads a member's foster, runaway or migrant
  status over the unit; 7 CFR 245.2 covers that child.
- FOSTER: the prompt states that a child "was in foster care", which a reader
  can take as care that has ended; 7 CFR 245.2 makes a foster child one
  formally placed by a court or a State agency, so a former foster child
  qualifies by income. The engine's other programs read the same flag as
  past care (former foster youth), so the label stays and the rule reads a
  school-age child whose only status is foster care both ways.
- CHILDREN: the definitions ask whether "the household's children" get the
  meals and then say to "treat everyone aged 5 to 17 as attending a public
  K-12 school" (scripts/tool_pilot_argon.py). Where every member aged 5 to
  17 is the head or spouse (the draw lists such a member among the children
  and the prompt heads it "Head" or "Spouse"), a reader may take that member
  as no child of the household and answer 0, or take the age sentence and
  answer for that member. Both readings are open, so the rule excludes both
  cells of such a household, whatever its income and whatever the engine
  answers: the clause names the shape, not a reading's answer, so it also
  excludes a cell where both readings give the engine's answer (a margin),
  and it reaches a household that states SNAP or TANF receipt, FDPIR or
  homelessness too.
- N5: the engine compares a float32 ratio with float32 limits
  (school_meal_tier.py:38-44); an income within $1 of a limit counts both
  ways. This is a deliberate margin: the engine test found the engine
  inclusive at every exact limit it tried.

The head and spouse are the members the household flags as the tax unit's
head or spouse (is_tax_unit_head, is_tax_unit_spouse), wherever it lists
them. The draw lists anyone under 18 among the children, a head or spouse
too, and the prompt heads that member "Head" or "Spouse" by its name, as the
engine reads it by its flags. So the rule reads it as the head or spouse in
every clause: its count and its income go with the head's in DCM's first
reading (beside another adult and no other child, DCM also takes it as the
child of a household without an adult head or spouse and leaves the range
open, the young-core shape), and its earnings are open by its age (U1).
Where every member aged 5 to 17 is a head or spouse, CHILDREN excludes both
cells. Where no member is flagged, the rule takes the first adult as the
head; where a child is flagged and no adult is, every adult is one other
than the head and spouse.

What the stated facts leave open: SNAP and TANF (computed; when either is
positive both the engine and the law make every child free, so the rule takes
neither), SSI (computed; at most 12 times the individual federal benefit rate
a person, gov/ssa/ssi/amount/individual.yaml), and modeled unemployment
compensation (computed in AL, NJ, NY, OK, PA and UT from each program's
weeks input when no compensation is stated, MODELED_UI_WEEKS; unbounded
here). A household that states SNAP or TANF receipt, FDPIR, or
homelessness is categorically eligible in law and in the engine, so no
clause but CHILDREN excludes its cells. Two of these margins exclude more
than the law needs, and the rule keeps them (the round-2 check, O1 and O2):
SSI counts as possible for anyone aged 65 or more, blind, disabled or
receiving SSI, whatever their own income, and a state supplement is unbounded
wherever SSI is possible.

Every stated field must be in one of the tables below (COUNTED, LEFT_OUT,
COMPONENTS, OVERRIDDEN_BY, NOT_INCOME and the flag sets); an unclassified one
stops the rule. The rule also stops where the head or spouse states
is_related_to_head_or_spouse False and someone is aged 5 to 17
(facts_from_scenario says why). tests/test_school_meal_exclusions.py checks
the logic, and tests/test_v2_free_meal_definition.py checks the field table
against the engine and the words, read from the law and the records, against
the engine outside the rule.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import itertools
import json
import math
import re
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path

import yaml

RULE = "d2758"
ENGINE_VERSION = "2.90.4"
YEAR = 2026
FREE_OUTPUT = "free_school_meals_eligible"
REDUCED_OUTPUT = "reduced_price_school_meals_eligible"
OUTPUTS = (FREE_OUTPUT, REDUCED_OUTPUT)
# The wording treats everyone aged 5 to 17 as attending a public K-12 school.
SCHOOL_AGES = range(5, 18)
JANUARY = "2026-01-01"
JULY = "2026-07-01"
NEXT_YEAR = "2027-01-01"
N5_DOLLARS = 1.0
INF = math.inf

# The parameter files the rule reads, as policyengine-us 2.90.4 ships them.
PARAMETER_SHA256 = {
    "gov/usda/school_meals/state_universal_free_meals.yaml": (
        "f365567a7bdbb1d30f6fde227b5462fc31d5c23606442639fe3b41e50e51cc6b"
    ),
    "gov/usda/school_meals/state_universal_free_breakfast.yaml": (
        "ee081112920b1b04a514960d37aec7b363a70d839d021449bcc9e9a8a894aace"
    ),
    "gov/usda/school_meals/state_covers_reduced_price_copay.yaml": (
        "3ec74d059550e44a5f4fab67aa6682a0eba55b2c81f19a117c1e79c04a778d61"
    ),
    "gov/usda/school_meals/state_covers_reduced_price_copay_breakfast_only.yaml": (
        "2f89c71e19a9a98ed103fc24aa9e969ebe23337e8ceeaedb354f3e2138d4bdfb"
    ),
    "gov/usda/school_meals/state_covers_reduced_price_copay_lunch_only.yaml": (
        "16389c9f2a31907c578d3a835b13045b18528e0b922d3f3bdd7aefec6b066c99"
    ),
    "gov/usda/school_meals/state_free_income_limit.yaml": (
        "0e106fbfb66d564909f1ac54436eb59ed56d0557a0793a4e7c42ecb5925972e7"
    ),
    "gov/usda/school_meals/state_free_income_limit_breakfast_only.yaml": (
        "7e0b3b81c7a50c0d69f8ac2e1f42e6bb04ce64c1ee268bf99da1459be28f5bb1"
    ),
    "gov/usda/school_meals/income/limit.yaml": (
        "55e16f65e67c8f4be430b37ad31dc02aa8e157054cb74acc01fff05550fff8e1"
    ),
    "gov/usda/school_meals/income/sources.yaml": (
        "b4354da07012b75430828fd1137906ed6f9d80caec233658712411a4ed02df86"
    ),
    "gov/usda/school_meals/categorical_eligibility.yaml": (
        "792c9ae44f927cf67cacada61b1aebf2f6f794b1825aeb03c10a3e26bb3aeb67"
    ),
    "gov/hhs/fpg.yaml": (
        "d845e4d9eb377964b53b2d618f0271246dd642fc1f7327a70aa45150f20450ae"
    ),
    "gov/hhs/head_start/age_range.yaml": (
        "db5709e75854283df5dcb49ee5ce2a252697ff31c4a931af45bd8a1126973b9e"
    ),
    "gov/hhs/head_start/income/sources.yaml": (
        "829211d0032185a5c93ad68b1dbec737dff648badc85c23086ed0db9132384ec"
    ),
    "gov/hhs/head_start/income_limit/statutory.yaml": (
        "901316b48318ce38c626d1d20e644781a647d69252541c85ca07bf7271775b3d"
    ),
    "gov/hhs/head_start/income_limit/discretionary.yaml": (
        "f85fc90522d57385aab16fa471e496836ec663018c4c98553c925b38dc207eeb"
    ),
    "gov/states/household/modeled_state_unemployment_compensation.yaml": (
        "2622aad6c8b45ed6c3b0afd642acbc948c4c28090dac6081ab7bd0f4af69d1d2"
    ),
    "gov/ssa/ssi/amount/individual.yaml": (
        "e500c3a587d6d2fc94cace4388e9a97cff18c0c9c7fb16a34a230b2ce6fb4b74"
    ),
    "gov/ssa/ssi/eligibility/aged_threshold.yaml": (
        "6db6fb621418f1661eb7a4ddfbc65a81c238fcf2c76bbeb7a6db8d2778b41e0b"
    ),
}
STATE_PARAMETERS = (
    "state_universal_free_meals",
    "state_universal_free_breakfast",
    "state_covers_reduced_price_copay",
    "state_covers_reduced_price_copay_breakfast_only",
    "state_covers_reduced_price_copay_lunch_only",
    "state_free_income_limit",
    "state_free_income_limit_breakfast_only",
)
# The state records: one per jurisdiction, each listing the state programs
# that serve meals free beyond the federal rules, with the 51-jurisdiction
# survey's verdict (school_meal_state_records.json says what each field
# means). The survey asked for programs that make meals free. Its third pass,
# with a verifier, also looked for a program that only lowers the reduced
# price or offers it above 185% of the guideline, and found none in either
# school year. Four texts would permit a lowered price: two Virginia items
# and Utah's parent-ask clause, each recorded as a condition (F4, S-VA,
# UT-copay-lunch), and Arizona's grant, whose agency requires a $0 charge.
RECORDS_FILE = Path(__file__).resolve().with_name("school_meal_state_records.json")
RECORDS_SHA256 = "d350da24b4c011e1c2e456e9360b45bcffba5d1bd65d780cb41e9d3daceb8ba7"
JURISDICTIONS = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS "
    "MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY"
).split()
# Each kind of program a record can list, and the parameter that models it.
KIND_PARAMETER = {
    "universal_meals": "state_universal_free_meals",
    "universal_breakfast": "state_universal_free_breakfast",
    "copay_both": "state_covers_reduced_price_copay",
    "copay_breakfast": "state_covers_reduced_price_copay_breakfast_only",
    "copay_lunch": "state_covers_reduced_price_copay_lunch_only",
    "free_limit": "state_free_income_limit",
    "free_limit_breakfast": "state_free_income_limit_breakfast_only",
}
LIMIT_KINDS = ("free_limit", "free_limit_breakfast")
# The school years a record's periods name, and the instant the engine reads
# for each.
SCHOOL_YEARS = {"2025-26": "2026-01-01", "2026-27": "2026-07-01"}
PARTICIPATION = ("all", "opt-in", "condition")
# What a record's verdict rests on (the records file's "about" says what each
# basis means). A record may be complete only on one of COMPLETE_BASES: a
# verifier of the 51-jurisdiction survey examined every program row, or
# confirmed that the state has none. "no-verifier" marks a record with a
# program row no verifier examined.
VERDICT_BASES = (
    "verifier-holds",
    "verifier-in-part",
    "none-found-verifier",
    "no-verifier",
)
COMPLETE_BASES = VERDICT_BASES[:-1]
# Why a survey row needs no clause.
NO_CLAUSE_CLASSES = (
    "special-provision",
    "subsumed",
    "no-price-change",
    "not-in-effect",
    "local",
)

# The lists the field table below was written against; the rule stops if a
# parameter file's list differs.
SCHOOL_MEAL_SOURCES = (
    "employment_income",
    "self_employment_income",
    "sstb_self_employment_income",
    "dividend_income",
    "interest_income",
    "gi_cash_assistance",
    "child_support_received",
    "social_security",
    "ssi",
    "tanf",
    "general_assistance",
    "pension_income",
    "survivor_benefits",
    "financial_assistance",
    "miscellaneous_income",
    "veterans_benefits",
    "total_unemployment_compensation",
    "strike_benefits",
    "rental_income",
    "retirement_distributions",
    "educational_assistance",
)
CATEGORICAL_ROUTES = (
    "snap",
    "receives_snap",
    "tanf",
    "receives_tanf",
    "fdpir",
    "was_in_foster_care",
    "is_homeless",
    "is_runaway_child",
    "is_migratory_child",
    "is_head_start_eligible",
)
HEAD_START_SOURCES = (
    "employment_income",
    "self_employment_income",
    "total_unemployment_compensation",
    "pension_income",
    "military_service_income",
)
# The law's reading of each source in the engine's school-meal income (an
# allow-list, U1): "full" where a citation says the law counts it in full,
# "open" otherwise, which the rule takes as anywhere from zero to the stated
# amount. 7 CFR 245.6(a)(5)(ii) lists "earnings, wages, welfare, pensions,
# support payments, unemployment compensation, social security and other cash
# income"; "Manual" is the USDA Eligibility Manual for School Meals (FNS, June
# 29, 2017, SP 36-2017, the newest edition the record could open; printed
# pages).
FULL, OPEN = "full", "open"
CFR_INCOME = "7 CFR 245.6(a)(5)(ii)"
LAW_INCOME = {
    "employment_income": (FULL, f"{CFR_INCOME} 'earnings, wages'; Manual p. 26"),
    "self_employment_income": (
        FULL,
        "Manual pp. 26-27: net income from self-owned business (a loss: LOSS)",
    ),
    "sstb_self_employment_income": (
        FULL,
        "Manual pp. 26-27: net income from self-owned business (a loss: LOSS)",
    ),
    "dividend_income": (
        FULL,
        f"{CFR_INCOME} 'investments'; Manual p. 26 investment income",
    ),
    "interest_income": (
        FULL,
        f"{CFR_INCOME} 'investments'; Manual p. 26 earned interest",
    ),
    "gi_cash_assistance": (
        OPEN,
        "Manual p. 26 counts regular cash payments and p. 32 not lump sums; a stated "
        "amount does not say which",
    ),
    "child_support_received": (
        FULL,
        f"{CFR_INCOME} 'support payments'; Manual pp. 26, 29",
    ),
    "social_security": (FULL, f"{CFR_INCOME} 'social security'; Manual pp. 26, 29"),
    "ssi": (FULL, "Manual pp. 26, 29: Supplemental Security Income"),
    "tanf": (FULL, f"{CFR_INCOME} 'welfare'"),
    "general_assistance": (
        FULL,
        f"{CFR_INCOME} 'welfare'; Manual p. 26 regular cash assistance from State or "
        "local governments",
    ),
    "pension_income": (FULL, f"{CFR_INCOME} 'pensions'; Manual p. 26"),
    "survivor_benefits": (
        OPEN,
        "Manual p. 26 counts pensions and annuities and p. 32 not lump sums such as "
        "insurance payouts",
    ),
    "financial_assistance": (
        OPEN,
        "Manual p. 26 counts regular cash payments from outside the household and p. "
        "32 not lump sums",
    ),
    "miscellaneous_income": (
        OPEN,
        "26 CFR 1.61-14 items; Manual p. 26 counts money regularly available and p. "
        "32 not lump sums",
    ),
    "veterans_benefits": (
        OPEN,
        "Manual p. 26 counts veterans' benefits; p. 30 adopts 20 CFR 416, App. to "
        "Subpart K, which excludes VA payments for children with spina bifida or "
        "certain birth defects (V(k), V(l))",
    ),
    "total_unemployment_compensation": (
        FULL,
        f"{CFR_INCOME} 'unemployment compensation'; Manual p. 26",
    ),
    "strike_benefits": (FULL, "Manual p. 26 strike benefits"),
    "rental_income": (FULL, "Manual pp. 26, 28: net rental income (a loss: LOSS)"),
    "retirement_distributions": (
        FULL,
        f"{CFR_INCOME}: cash withdrawn from savings and investments; Manual p. 26",
    ),
    "educational_assistance": (
        OPEN,
        "20 U.S.C. 1087uu; Manual pp. 30-31: student aid not available to pay for "
        "meals is excluded",
    ),
}
# A child's earnings, at any age, count only from full-time or regular
# part-time employment (Manual p. 29), and infrequent earnings are not counted
# (p. 30). Anyone under 18 (a head or spouse too) and anyone at any age who is
# neither the head nor the spouse may be a child (pp. 22-23: a son or daughter
# away at college is one; the facts state no relationship or enrollment), so
# their earnings are open.
MINOR_AGE = 18
MINOR_EARNINGS = frozenset(
    {"employment_income", "self_employment_income", "sstb_self_employment_income"}
)
MINOR_REASON = (
    "the earnings of someone who may be the household's child: Manual p. 29 "
    "counts a child's earnings only from regular employment, p. 30 excludes "
    "infrequent earnings"
)

# Direct certification with Medicaid (DCM; see the module docstring): the
# shares of the poverty level (Eligibility Manual p. 37) and the stated inputs
# whose amounts Medicaid's MAGI-based income counts (42 CFR 435.603(e); 26
# U.S.C. 36B(d)(2)(B)(ii) and (iii) add tax-exempt interest and the untaxed
# part of Social Security to adjusted gross income; the "taxable" inputs are
# taxable by their names; 26 U.S.C. 61 was not opened for the other entries).
# Self-employment, farm and partnership income enters the lower bound at 92%,
# below what the deduction for half of self-employment tax leaves (at most
# half of 15.3% of 92.35%; 164(f), not opened), and a loss in full.
DCM_FREE_SHARE = 1.30
DCM_REDUCED_SHARE = 1.85
DCM_DISREGARD = 0.05  # 42 CFR 435.603(d)(4)
DCM_COUNTED = {
    "employment_income": 1.0,
    "employment_income_before_lsr": 1.0,
    "self_employment_income": 0.92,
    "self_employment_income_before_lsr": 0.92,
    "sstb_self_employment_income": 0.92,
    "sstb_self_employment_income_before_lsr": 0.92,
    "qualified_dividend_income": 1.0,
    "non_qualified_dividend_income": 1.0,
    "taxable_interest_income": 1.0,
    "tax_exempt_interest_income": 1.0,
    "social_security_dependents": 1.0,
    "social_security_disability": 1.0,
    "social_security_retirement": 1.0,
    "social_security_survivors": 1.0,
    "taxable_private_pension_income": 1.0,
    "taxable_public_pension_income": 1.0,
    "taxable_ira_distributions": 1.0,
    "taxable_401k_distributions": 1.0,
    "taxable_sep_distributions": 1.0,
    "taxable_403b_distributions": 1.0,
    "unemployment_compensation": 1.0,
    "rental_income": 1.0,
    "farm_rent_income": 1.0,
    "farm_operations_income": 0.92,
    "partnership_s_corp_income": 0.92,
    "partnership_income": 0.92,
    "s_corp_income": 0.92,
}
# Stated income MAGI never counts (the upper bound leaves it out): child
# support received; pensions and distributions tax-exempt by their names;
# workers' compensation (26 U.S.C. 104(a)(1), not opened); veterans' benefits
# (38 U.S.C. 5301, not opened); SSI, which is not a social security benefit
# under 26 U.S.C. 86(d) (not opened).
DCM_NOT_COUNTED = frozenset(
    {
        "child_support_received",
        "tax_exempt_private_pension_income",
        "tax_exempt_public_pension_income",
        "tax_exempt_ira_distributions",
        "tax_exempt_401k_distributions",
        "tax_exempt_sep_distributions",
        "tax_exempt_403b_distributions",
        "workers_compensation",
        "veterans_benefits",
        "ssi_reported",
    }
)
# Stated amounts that do not lower adjusted gross income or wages: assets,
# balances and values; rates, hours, weeks and ratios; Roth contributions
# (made after tax); the qualified-business inputs, which are limits, not
# amounts deducted; itemized or personal expenses (medical expenses,
# mortgage interest, real estate taxes, investment interest, child support
# paid, rent), which 26 U.S.C. 62(a) does not list (evidence/d2727/sources/
# usc-26-62; nor does the engine's 2026 list, gov/irs/ald/deductions.yaml:
# 70-84); the domestic production deduction, which 62(a) no longer lists; and
# charitable gifts and car-loan interest, which a non-itemizer deducts from
# adjusted gross income, not in computing it (26 U.S.C. 63(b)(4), 170(p), as
# gov/irs/deductions/deductions_if_not_itemizing.yaml:12-14 and 26-33 read
# them). Every other NOT_INCOME amount may lower Medicaid's income, health
# premiums other than an employer plan's only for someone with self-employment
# income (the self-employed health insurance deduction, deductions.yaml:78),
# and a casualty loss because the property lost may have served a trade,
# business or rental (62(a)(1), (a)(4)), which the words do not say.
DCM_NOT_DEDUCTIONS = frozenset(
    {
        "auto_loan_balance",
        "bank_account_assets",
        "bond_assets",
        "first_home_mortgage_balance",
        "second_home_mortgage_balance",
        "household_vehicles_value",
        "stock_assets",
        "hourly_wage",
        "hours_worked_last_week",
        "weeks_unemployed",
        "nj_unemployment_insurance_weeks_claimed",
        "ut_ui_weeks_unemployed",
        "selected_marketplace_plan_benchmark_ratio",
        "roth_401k_contributions_desired",
        "roth_ira_contributions_desired",
        "unadjusted_basis_qualified_property",
        "sstb_unadjusted_basis_qualified_property",
        "w2_wages_from_qualified_business",
        "sstb_w2_wages_from_qualified_business",
        "other_medical_expenses",
        "over_the_counter_health_expenses",
        "home_mortgage_interest",
        "first_home_mortgage_interest",
        "second_home_mortgage_interest",
        "real_estate_taxes",
        "investment_interest_expense",
        "child_support_expense",
        "pre_subsidy_rent",
        "charitable_cash_donations",
        "charitable_non_cash_donations",
        "auto_loan_interest",
        "qualified_passenger_vehicle_loan_interest",
        "domestic_production_ald",
    }
)
DCM_SELF_EMPLOYED_ONLY = frozenset(
    {
        "health_insurance_premiums",
        "health_insurance_premiums_without_medicare_part_b",
        "other_health_insurance_premiums",
    }
)
SELF_EMPLOYMENT_FIELDS = frozenset(
    {
        "self_employment_income",
        "self_employment_income_before_lsr",
        "sstb_self_employment_income",
        "sstb_self_employment_income_before_lsr",
        "partnership_self_employment_net_earnings",
        "partnership_se_income",
        "farm_operations_income",
        "farm_income",
    }
)

# Each modeled state UI program: its state and the stated input that sets its
# weeks (variables/gov/states/*/.../<program>.py; NJ and UT read their own
# weeks inputs, default 0).
MODELED_UI_WEEKS = {
    "al_ui": ("AL", "weeks_unemployed"),
    "nj_unemployment_insurance": ("NJ", "nj_unemployment_insurance_weeks_claimed"),
    "ny_ui": ("NY", "weeks_unemployed"),
    "ok_ui": ("OK", "weeks_unemployed"),
    "pa_uc": ("PA", "weeks_unemployed"),
    "ut_ui": ("UT", "ut_ui_weeks_unemployed"),
}

# Stated person inputs that feed the engine's school-meal income, by the
# income/sources.yaml entry each feeds (through its adds lists).
COUNTED = {
    "employment_income": "employment_income",
    "employment_income_before_lsr": "employment_income",
    "self_employment_income": "self_employment_income",
    "self_employment_income_before_lsr": "self_employment_income",
    "sstb_self_employment_income": "sstb_self_employment_income",
    "sstb_self_employment_income_before_lsr": "sstb_self_employment_income",
    "qualified_dividend_income": "dividend_income",
    "non_qualified_dividend_income": "dividend_income",
    "taxable_interest_income": "interest_income",
    "tax_exempt_interest_income": "interest_income",
    "gi_cash_assistance": "gi_cash_assistance",
    "child_support_received": "child_support_received",
    "social_security_dependents": "social_security",
    "social_security_disability": "social_security",
    "social_security_retirement": "social_security",
    "social_security_survivors": "social_security",
    "general_assistance": "general_assistance",
    "taxable_private_pension_income": "pension_income",
    "taxable_public_pension_income": "pension_income",
    "tax_exempt_private_pension_income": "pension_income",
    "tax_exempt_public_pension_income": "pension_income",
    "survivor_benefits": "survivor_benefits",
    "financial_assistance": "financial_assistance",
    "miscellaneous_income": "miscellaneous_income",
    "veterans_benefits": "veterans_benefits",
    "unemployment_compensation": "total_unemployment_compensation",
    "strike_benefits": "strike_benefits",
    "rental_income": "rental_income",
    "taxable_ira_distributions": "retirement_distributions",
    "taxable_401k_distributions": "retirement_distributions",
    "taxable_sep_distributions": "retirement_distributions",
    "taxable_403b_distributions": "retirement_distributions",
    "keogh_distributions": "retirement_distributions",
    "tax_exempt_ira_distributions": "retirement_distributions",
    "tax_exempt_401k_distributions": "retirement_distributions",
    "tax_exempt_sep_distributions": "retirement_distributions",
    "tax_exempt_403b_distributions": "retirement_distributions",
    "educational_assistance": "educational_assistance",
}
# Stated person inputs that feed Head Start's gross income
# (head_start/income/sources.yaml).
HEAD_START_COUNTED = frozenset(
    {
        "employment_income",
        "employment_income_before_lsr",
        "self_employment_income",
        "self_employment_income_before_lsr",
        "unemployment_compensation",
        "taxable_private_pension_income",
        "taxable_public_pension_income",
        "tax_exempt_private_pension_income",
        "tax_exempt_public_pension_income",
        "military_service_income",
    }
)
# Income the engine's school-meal income leaves out (F2). Each counts in the
# law's income anywhere between zero and its stated amount: some are income
# under 7 CFR 245.6(a)(5)(ii) (support payments, farm and estate income,
# workers' compensation, other cash income), and for others (capital gains,
# tax refunds, memo amounts) the rule leaves it open.
LEFT_OUT = frozenset(
    {
        "alimony_income",
        "collectibles_gain_or_loss",
        "csrs_retirement_pay",
        "debt_relief",
        "disability_benefits",
        "eitc_passive_income_also_in_earned_income",
        "estate_income",
        "farm_operations_income",
        "farm_rent_income",
        "gambling_winnings",
        "illicit_income",
        "long_term_capital_gains",
        "military_retirement_pay",
        "military_retirement_pay_survivors",
        "military_service_income",
        "non_sch_d_capital_gains",
        "partnership_s_corp_income",
        "passive_estate_income",
        "pension_survivors",
        "pfml_benefits",
        "qualified_bdc_income",
        "qualified_reit_and_ptp_income",
        "s770_active_fica_income",
        "s770_passive_se_income",
        "salt_refund_income",
        "section_1202_gain",
        "short_term_capital_gains",
        "ssi_reported",
        "state_or_federal_salary",
        "taxable_federal_pension_income",
        "taxable_roth_conversions",
        "total_disability_payments",
        "workers_compensation",
        # spm_unit input: energy assistance the engine does not count.
        "spm_unit_energy_subsidy",
    }
)
# Inputs the engine adds into another input only when that input is not
# stated, since a stated value replaces the formula (variables/input/
# employment_income.py, self_employment_income.py and
# sstb_self_employment_income.py each add <name>_before_lsr and a behavioral
# response). The scenario always states employment_income. When the other
# input is stated, the engine ignores the amount, and the rule takes it as
# left-out income; otherwise it is counted (COUNTED).
OVERRIDDEN_BY = {
    "employment_income_before_lsr": "employment_income",
    "self_employment_income_before_lsr": "self_employment_income",
    "sstb_self_employment_income_before_lsr": "sstb_self_employment_income",
}
# Parts of another stated amount (the engine's documentation or the prompt's
# label says so). A part adds nothing when one of its parents is stated;
# otherwise it is left-out income like LEFT_OUT.
COMPONENTS = {
    # prompts.py labels tip income as included in gross wages.
    "tip_income": ("employment_income",),
    # fsla_overtime_premium.py: "included in employment_income".
    "fsla_overtime_premium": ("employment_income",),
    "ga_rla_hourly_component_overtime": ("employment_income",),
    # schedule_d_capital_gain_distributions.py: "already included" in
    # long_term_capital_gains.
    "schedule_d_capital_gain_distributions": ("long_term_capital_gains",),
    "long_term_capital_gains_on_collectibles": ("long_term_capital_gains",),
    "long_term_capital_gains_on_small_business_stock": ("long_term_capital_gains",),
    # partnership_self_employment_net_earnings.py: "not an additional gross
    # income source separate from partnership_income".
    "partnership_self_employment_net_earnings": (
        "partnership_income",
        "partnership_s_corp_income",
    ),
    "partnership_se_income": ("partnership_income", "partnership_s_corp_income"),
    # partnership_s_corp_income.py adds partnership_income and s_corp_income.
    "partnership_income": ("partnership_s_corp_income",),
    "s_corp_income": ("partnership_s_corp_income",),
    "passive_partnership_s_corp_income": (
        "partnership_s_corp_income",
        "partnership_income",
        "s_corp_income",
    ),
    # farm_income.py: Schedule J income averaging, part of farm income.
    "farm_income": ("farm_operations_income",),
    "military_basic_pay": ("military_service_income",),
    # unrecaptured_section_1250_gain.py (a tax-unit input): "Memo item:
    # long_term_capital_gains already includes it." The long-term gain is a
    # member's input, so the parent is looked for among every member's stated
    # inputs.
    "unrecaptured_section_1250_gain": ("long_term_capital_gains",),
    # investment_income_elected_form_4952.py:8-11 (a member's input): "Form
    # 4952 line 4g: net capital gain and qualified dividends the taxpayer
    # elects to include in investment income". The prompt prints the amount
    # with no word that it is a part, so where the member states neither
    # parent it is income the engine leaves out, like the 1250 gain.
    "investment_income_elected_form_4952": (
        "qualified_dividend_income",
        "long_term_capital_gains",
    ),
}
# Stated amounts that are not income in the engine's school-meal income or in
# the law's: expenses and losses, assets, contributions, deductions and the
# limits that shape them, wage rates and hours, and the weeks inputs the
# modeled UI reads. The law counts income before deductions (Eligibility
# Manual p. 24). The engine reads casualty_loss and
# sstb_w2_wages_from_qualified_business only in tax formulas (runs/d2758-
# round4/probes/b8/engine-readings.md), as it reads the two tax amounts in
# COMPONENTS. Their one path to a school-meal output, tax_unit_is_filer to
# Medicaid to a state's SNAP supplement, is closed because the draw's
# situation sets would_file_taxes_voluntarily True (policybench/scenarios.py:
# 222, :708-709; tax_unit_is_filer.py:50, :61), so every drawn tax unit
# files; the class rests on that builder, and a reference built another way
# would reopen the path.
NOT_INCOME = frozenset(
    {
        "alimony_expense",
        "auto_loan_balance",
        "auto_loan_interest",
        "bank_account_assets",
        "bond_assets",
        "casualty_loss",
        "charitable_cash_donations",
        "charitable_non_cash_donations",
        "child_support_expense",
        "domestic_production_ald",
        "educator_expense",
        "employer_sponsored_insurance_premiums",
        "first_home_mortgage_balance",
        "first_home_mortgage_interest",
        "health_insurance_premiums",
        "health_insurance_premiums_without_medicare_part_b",
        "health_savings_account_ald",
        "home_mortgage_interest",
        "hourly_wage",
        "hours_worked_last_week",
        "household_vehicles_value",
        "investment_interest_expense",
        "nj_unemployment_insurance_weeks_claimed",
        "other_health_insurance_premiums",
        "other_medical_expenses",
        "over_the_counter_health_expenses",
        "pre_subsidy_care_expenses",
        "pre_subsidy_rent",
        "qualified_passenger_vehicle_loan_interest",
        "real_estate_taxes",
        "roth_401k_contributions_desired",
        "roth_ira_contributions_desired",
        "second_home_mortgage_balance",
        "second_home_mortgage_interest",
        "selected_marketplace_plan_benchmark_ratio",
        "self_employed_pension_contributions_desired",
        "spm_unit_pre_subsidy_childcare_expenses",
        "sstb_unadjusted_basis_qualified_property",
        "sstb_w2_wages_from_qualified_business",
        "stock_assets",
        "student_loan_interest",
        "traditional_401k_contributions_desired",
        "traditional_ira_contributions_desired",
        "unadjusted_basis_qualified_property",
        "unreimbursed_business_employee_expenses",
        "ut_ui_weeks_unemployed",
        "w2_wages_from_qualified_business",
        "weeks_unemployed",
    }
)
SSI_STATUS_FLAGS = frozenset(
    {"is_blind", "meets_ssi_disability_criteria", "receives_ssi"}
)
STATUS_FLAGS = frozenset(
    {"was_in_foster_care", "is_runaway_child", "is_migratory_child"}
)
RECEIPT_FLAGS = frozenset({"receives_snap", "receives_tanf"})
HEAD_START_FLAGS = frozenset(
    {
        "head_start_uses_discretionary_income_limit",
        "head_start_applies_housing_cost_adjustment",
    }
)
# Flags that reach the school-meal tiers only through SNAP, TANF, SSI or
# unemployment compensation eligibility, which the rule already leaves open
# (the engine's other school-meal income sources are inputs). is_military and
# is_related_to_head_or_spouse are traced in runs/d2758-round4/probes/b8/
# engine-readings.md. A listed child stated not related to the head or spouse
# also opens DCM's second reading (DCM_UNRELATED, _dcm_members).
# is_military: the lead's call (round 4, call 50). Besides combat pay, the
# Eligibility Manual excludes privatized housing allowances and the Family
# Subsistence Supplemental Allowance (manual.txt:1271-1280) and Deployment
# Extension Incentive Pay (:1281-1286), and counts for a deployed member only
# what reaches the household (:1125-1126). None has anything to act on: the
# stated amount is "gross wages and salaries" (prompts.py:94), which an
# allowance is not, and the preface keeps every listed person in the home all
# year and makes an unlisted status false (prompts.py:17-21, :24-25), so no
# member is deployed. Read the other way, it would exclude 196, 37 and 34 free
# cells and 185, 29 and 37 reduced-price cells in the three cached builds
# (check-9b, C9b-1).
# For is_related_to_head_or_spouse on a listed child, "left open" is not the
# reason: MT and DC TANF drop such a child (mt_tanf_demographic_eligible_
# person.py:25, dc_tanf_demographic_eligible_person.py:23), which moves TANF,
# SNAP and the engine's school-meal income (at call 52's points, not its
# school-meal answers); the cells are safe because, with DCM_UNRELATED, the
# rule keeps a cell only where the income answer is free in every reading,
# or, for the reduced-price cell, where the state pays the reduced price for
# both meals, so that no reading charges it (check-9b, Part 3).
OTHER_FLAGS = frozenset(
    {
        "attends_eligible_educational_institution_for_american_opportunity_credit",
        "has_american_opportunity_credit_1098_t_or_exception",
        "has_american_opportunity_credit_institution_ein",
        "has_champva_health_coverage_at_interview",
        "has_esi",
        "has_indian_health_service_coverage_at_interview",
        "has_other_means_tested_health_coverage_at_interview",
        "is_disabled",
        "is_enrolled_at_least_half_time_for_american_opportunity_credit",
        "is_incapable_of_self_care",
        "is_military",
        "is_paid_hourly",
        "is_pregnant",
        "is_pursuing_credential_for_american_opportunity_credit",
        "is_related_to_head_or_spouse",
        "is_self_employed",
        "is_separated",
        "is_snap_abawd_discretionary_exempt",
        "is_surviving_spouse",
        "is_tax_unit_head",
        "is_tax_unit_spouse",
        "is_unmarried_partner_of_household_head",
        "receives_housing_assistance",
        "receives_wic",
        "takes_up_ssi_if_eligible",
    }
)

# The clause order; the records' program clauses (F3, F4, F6, U2, U3, S-AL,
# UT-copay-lunch, ...) go between program-date and UNRECORDED (factor_order).
FACTORS_BEFORE_RECORDS = ("guideline-year", "program-date")
FACTORS_AFTER_RECORDS = (
    "UNRECORDED",
    "F2",
    "U1",
    "LOSS",
    "DCM",
    "F1",
    "F1-status",
    "FOSTER",
    "CHILDREN",
    "N5",
)
STATIC_FACTORS = FACTORS_BEFORE_RECORDS + FACTORS_AFTER_RECORDS
CLAUSES = {
    "guideline-year": (
        "guideline year: 42 U.S.C. 1758(b)(1)(A) sets the income guidelines for "
        "each July-to-June school year, so January to June 2026 use the 2025 HHS "
        "poverty guideline; the engine compares 2026 income with the 2026 "
        "guideline all year (state_free_income_limit.yaml:6-9)"
    ),
    "program-date": (
        "program date: a state program the engine's parameter files date within "
        "2026 (CT, SC, NE, SD, HI from 2026-07-01) applies to part of the year; "
        "the engine reads every parameter at 2026-01-01"
    ),
    "UNRECORDED": (
        "UNRECORDED {state}: no verifier of the 51-jurisdiction survey "
        "(evidence/d2727/state-survey) has examined every program in the record "
        "of {state}'s school-meal programs (school_meal_state_records.json), so "
        "the rule reads the state as if it had a program the engine does not "
        "model that makes breakfast and lunch free for all students, the most "
        "a program that makes meals free can do"
    ),
    "F2": (
        "F2 income left out: the engine's school-meal income "
        "(income/sources.yaml) leaves out {fields}, which 7 CFR 245.6(a)(5)(ii) "
        "counts or may count"
    ),
    "U1": (
        "U1 income the law may not count in full: the engine counts {fields} in "
        "school-meal income (income/sources.yaml), and the rule takes each "
        "between zero and its stated amount"
    ),
    "LOSS": (
        "counted loss: the engine nets {fields} below zero into school-meal "
        "income; the USDA Eligibility Manual for School Meals (June 29, 2017, "
        "p. 28) lists a negative self-employment income as zero, does not "
        "reduce wages by a business loss and treats rental income the same way, "
        "so the rule takes a loss between netted and zero"
    ),
    "DCM": (
        "DCM direct certification with Medicaid: FNS's demonstrations (42 U.S.C. "
        "1769(c); Eligibility Manual pp. 36-37; 44 states, no list the rule "
        "reads) certify children free at a Medicaid family income at or under "
        "130% of the poverty level and reduced price at or under 185%; Medicaid "
        "counts the MAGI-based income of the child's household (42 CFR "
        "435.603(d), (e), (f)), which the stated facts put {range}, leaving out "
        'or taking off {fields}. The rule reads "Child N" as a child of the '
        "head or spouse, because the prompt labels the people Head, Spouse, "
        "Dependent N and Child N within one tax and benefit unit (the draw "
        "gives the label by age, to every member under 18 but the head and "
        "spouse); a reader who took the child for a grandchild or sibling "
        "would reach a different Medicaid household (435.603(f)(2)(i), "
        "(f)(3)(iii)){other_adults}"
    ),
    "F1": (
        "F1 Head Start: a member aged 3 to 5 may be Head Start-eligible in the "
        "engine (Head Start income at or under the guideline, or possible SSI), "
        "and the engine counts is_head_start_eligible over the whole unit "
        "(school_meals/categorical_eligibility.yaml); 7 CFR 245.2 and 42 U.S.C. "
        "1758(b)(12)(A)(iii) cover only the child enrolled in Head Start"
    ),
    "F1-status": (
        "F1 status: the engine spreads a member's foster, runaway or migrant "
        "status over the unit (school_meals/categorical_eligibility.yaml); "
        "7 CFR 245.2 covers that child"
    ),
    "FOSTER": (
        "FOSTER foster care now or before: the prompt says a child aged 5 to 17 "
        "was in foster care; 7 CFR 245.2 makes a child categorically eligible "
        "only as a foster child formally placed by a court or a State agency, so "
        "a former foster child qualifies by income"
    ),
    "CHILDREN": (
        "CHILDREN the household's children: every member aged 5 to 17 is the "
        "household's Head or Spouse; the definitions ask whether the "
        "household's children get the meals and then say to \"treat everyone "
        'aged 5 to 17 as attending a public K-12 school", so a reader may take '
        "a member headed Head or Spouse as no child of the household and answer "
        "0, or take the age sentence and answer for that member; both readings "
        "are open, so the rule excludes both cells"
    ),
    "N5": (
        "N5 limit: income within $1 of a limit, where the engine's float32 ratio "
        "(school_meal_tier.py:38-44) can fall either side; a deliberate margin, "
        "since the engine test found the engine inclusive at each exact limit it "
        "tried"
    ),
}


# What the DCM clause adds where the rule also takes a household without the
# head and spouse, by the reason _dcm_members gives (Facts.dcm_reasons). For a
# household that lists an adult other than the head and spouse beside a
# child:
DCM_OTHER_ADULTS = (
    ". This household also lists an adult other than the head and spouse, who "
    "may be the child's parent, so the rule takes that reading too: a child's "
    "household may be the children and any subset of those adults, without "
    "the head and spouse, and a State may add cash support from the head "
    "(435.603(d)(3)), which the facts do not state"
)
# The fewest years by which a head or spouse can be older than a listed
# child and still be its natural parent, as the rule reads the stated ages.
DCM_PARENT_GAP = 13
# For a household where some listed child has every head and spouse less
# than DCM_PARENT_GAP years older:
DCM_AGE_GAP_TEXT = (
    ". In this household some listed child has every head and spouse less "
    "than 13 years older: the stated ages rule out a natural parent among "
    "them, and the draw's label does not say whose child it is, so the rule "
    "takes that reading too: a child's household may be the children and any "
    "subset of the other adults, without the head and spouse, and a State "
    "may add cash support from the head (435.603(d)(3)), which the facts do "
    "not state"
)
# For a household that lists a head or spouse under 18, another adult and no
# other child, where the rule leaves the range open:
DCM_YOUNG_CORE_TEXT = (
    ". This household lists a head or spouse under 18, an adult other than "
    "the head and spouse, and no other child, so the rule leaves the range "
    "open: it also takes a household in which the members under 18 are the "
    "children, together and with any subset of the other adults, without an "
    "adult head or spouse, their own income counted only where it is a loss, "
    "with no upper bound, and a floor of every member's loss and the "
    "household's own over the guideline for one person bounds each of them "
    "alone. 435.603(d)(2)(ii) takes the income of a tax "
    "dependent who need not file out of the taxpayer's household income while "
    "counting the dependent; (d)(2)(i) takes out the income of a member under "
    "the State's age who lives with a parent and need not file, and a listed "
    "adult may be that parent (a looser reading reaches a member of any age); "
    "and the demonstrations certify a child who lives with a child who "
    "receives Medicaid (Eligibility Manual p. 37)"
)
# The flag the draw prints only when False, as "- is related to head or
# spouse: no" under the member's heading.
UNRELATED_FLAG = "is_related_to_head_or_spouse"
# For a household that states a listed child not related to the head or
# spouse (the prompt prints "- is related to head or spouse: no" under the
# child's heading):
DCM_UNRELATED_TEXT = (
    ". In this household the words state that a listed child is not related "
    "to the head or spouse, so it is not their child: 435.603(f)(2)(i) sends a "
    "tax dependent other than the taxpayer's spouse or child to (f)(3), whose "
    "household is the child, its parents and its siblings under the State's "
    "age, so the rule takes that reading too: a child's household may be the "
    "children and any subset of the other adults, without the head and "
    "spouse, and a State may add cash support from the head (435.603(d)(3)), "
    "which the facts do not state"
)
DCM_BESIDE_ADULT = "beside another adult"
DCM_AGE_GAP = "no parent by age"
DCM_UNRELATED = "stated unrelated"
DCM_YOUNG_CORE = "young head or spouse"
DCM_SECOND_READINGS = {
    DCM_BESIDE_ADULT: DCM_OTHER_ADULTS,
    DCM_AGE_GAP: DCM_AGE_GAP_TEXT,
    DCM_UNRELATED: DCM_UNRELATED_TEXT,
    DCM_YOUNG_CORE: DCM_YOUNG_CORE_TEXT,
}


class UnclassifiedField(ValueError):
    """A stated field the rule has no classification for."""


# Parameters ------------------------------------------------------------------

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _number(text) -> float:
    return float(str(text).replace("_", ""))


def _boolean(text) -> bool:
    value = str(text).strip().lower()
    if value in ("true", "1"):
        return True
    if value in ("false", "0"):
        return False
    raise ValueError(f"not a boolean: {text!r}")


def _series(node: dict, parse) -> list[tuple[str, object]]:
    out = []
    for key, value in node.items():
        if not _DATE.match(str(key)):
            continue
        if isinstance(value, dict):
            value = value["value"]
        out.append((str(key), parse(value)))
    return sorted(out)


def _at(series: list[tuple[str, object]], instant: str):
    value = None
    for start, item in series:
        if start <= instant:
            value = item
    if value is None:
        raise ValueError(f"no value at {instant}")
    return value


@dataclass(frozen=True)
class Programs:
    """One state's school-meal programs at an instant, as the parameter files
    give them."""

    universal_meals: bool
    universal_breakfast: bool
    copay_both: bool
    copay_breakfast: bool
    copay_lunch: bool
    free_limit: float
    free_limit_breakfast: float
    federal_free: float
    federal_reduced: float


@dataclass(frozen=True)
class RuleParameters:
    state: dict
    federal: dict
    guidelines: dict
    head_start_ages: tuple[float, float]
    head_start_statutory: float
    head_start_discretionary: float
    modeled_ui: tuple[str, ...]
    ssi_individual_monthly: float
    ssi_aged_threshold: float
    sha256: dict
    # State -> Record; a state with no record reads as not complete.
    records: dict = field(default_factory=dict)
    records_sha256: str = ""

    def programs(self, state: str, instant: str) -> Programs:
        def get(name):
            return _at(self.state[name][state], instant)

        return Programs(
            universal_meals=get("state_universal_free_meals"),
            universal_breakfast=get("state_universal_free_breakfast"),
            copay_both=get("state_covers_reduced_price_copay"),
            copay_breakfast=get("state_covers_reduced_price_copay_breakfast_only"),
            copay_lunch=get("state_covers_reduced_price_copay_lunch_only"),
            free_limit=get("state_free_income_limit"),
            free_limit_breakfast=get("state_free_income_limit_breakfast_only"),
            federal_free=_at(self.federal["FREE"], instant),
            federal_reduced=_at(self.federal["REDUCED"], instant),
        )

    def change_dates(self, state: str) -> list[str]:
        """Dates within 2026, after January 1, at which a program the household's
        state has, or the federal limits, change."""
        dates = set()
        for name in STATE_PARAMETERS:
            dates |= {start for start, _ in self.state[name][state]}
        for series in self.federal.values():
            dates |= {start for start, _ in series}
        return sorted(d for d in dates if JANUARY < d < NEXT_YEAR)

    def guideline(self, year: int, state: str, size: int) -> float:
        group = state if state in ("AK", "HI") else "CONTIGUOUS_US"
        first, additional = self.guidelines[year][group]
        return first + additional * (size - 1)


@dataclass(frozen=True)
class Program:
    """A state program from the records."""

    id: str
    kind: str
    share: float | None
    name: str
    citation: str
    cited: str
    participation: str
    condition: str | None
    periods: tuple[str, ...]
    engine: str | None
    engine_note: str | None

    @property
    def toggles(self) -> bool:
        """Whether the law has a reading the engine lacks: the engine does not
        model the program, or a school gets it only on a condition."""
        return self.engine is None or self.participation == "condition"


@dataclass(frozen=True)
class Record:
    """A jurisdiction's record: its programs, whether the survey vouches
    that they are every program that serves meals free beyond the federal
    rules, and the verdict that says so (its basis and its source)."""

    state: str
    complete: bool
    source: str
    programs: tuple[Program, ...]
    basis: str = ""
    verdict: str = ""


def load_records(path: Path | None = None) -> tuple[dict, str]:
    """Read the pinned records file; refuse any other or a malformed one."""
    path = Path(path) if path is not None else RECORDS_FILE
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != RECORDS_SHA256:
        raise ValueError(f"{path} is not the d2758 records file (sha256 {digest})")
    raw = json.loads(data.decode("utf-8"))["jurisdictions"]
    if sorted(raw) != sorted(JURISDICTIONS):
        raise ValueError("the records do not cover the 50 states and D.C. exactly")
    records, ids = {}, set()
    for state, entry in raw.items():
        programs = []
        for item in entry["programs"]:
            program = Program(
                id=item["id"],
                kind=item["kind"],
                share=None if item["share"] is None else float(item["share"]),
                name=item["name"],
                citation=item["citation"],
                cited=item["cited"],
                participation=item["participation"],
                condition=item["condition"],
                periods=tuple(item["periods"]),
                engine=item["engine"],
                engine_note=item["engine_note"],
            )
            problems = [
                program.kind not in KIND_PARAMETER,
                (program.share is not None) != (program.kind in LIMIT_KINDS),
                not program.citation.strip(),
                program.cited not in ("opened", "engine-cited"),
                program.participation not in PARTICIPATION,
                bool(program.condition) != (program.participation == "condition"),
                not program.periods or not set(program.periods) <= set(SCHOOL_YEARS),
                program.engine not in (None, KIND_PARAMETER.get(program.kind)),
                program.engine is None and not program.engine_note,
                program.id in ids or program.id in STATIC_FACTORS,
                not str(item["verdict"]).strip(),
            ]
            if any(problems):
                raise ValueError(f"malformed record entry {state} {item}")
            ids.add(program.id)
            programs.append(program)
        verdict = entry["verdict"]
        complete = bool(entry["complete"])
        problems = [
            verdict["basis"] not in VERDICT_BASES,
            not verdict["source"].strip(),
            # A record is complete only on a verifier's verdict.
            complete and verdict["basis"] not in COMPLETE_BASES,
            any(
                item["class"] not in NO_CLAUSE_CLASSES or not item["reason"].strip()
                for item in entry["no_clause"]
            ),
        ]
        if any(problems):
            raise ValueError(f"malformed record {state}: its verdict or reasons")
        records[state] = Record(
            state=state,
            complete=complete,
            source=entry["source"],
            programs=tuple(programs),
            basis=verdict["basis"],
            verdict=verdict["source"],
        )
    return records, digest


def check_records(records: dict, state: dict) -> None:
    """The records' programs the engine models are exactly its parameters'
    2026 values, and the programs they say it leaves out are not among them,
    in every jurisdiction the records cover (load_records holds those to the
    50 states and D.C.)."""
    for kind, name in KIND_PARAMETER.items():
        for year, instant in SCHOOL_YEARS.items():
            engine = {}
            for code in records:
                value = _at(state[name][code], instant)
                if value:
                    engine[code] = value
            modeled, left_out = {}, set()
            for code, record in records.items():
                for program in record.programs:
                    if program.kind != kind or year not in program.periods:
                        continue
                    if program.engine is None:
                        left_out.add(code)
                    else:
                        modeled[code] = program.share if kind in LIMIT_KINDS else True
            if engine != modeled:
                raise ValueError(
                    f"the records' {kind} programs for {year} are {modeled}; the "
                    f"engine's {name} is {engine}"
                )
            if left_out & set(engine):
                raise ValueError(f"{name} models {left_out & set(engine)} in {year}")


def factor_order(parameters: "RuleParameters") -> tuple[str, ...]:
    """Every clause the rule can name, in order."""
    ids = sorted(
        program.id
        for record in parameters.records.values()
        for program in record.programs
        if program.toggles
    )
    return FACTORS_BEFORE_RECORDS + tuple(ids) + FACTORS_AFTER_RECORDS


def default_parameter_root() -> Path:
    spec = importlib.util.find_spec("policyengine_us")
    if spec is None or not spec.submodule_search_locations:
        raise FileNotFoundError(
            "policyengine-us is not installed; pass the parameter folder of "
            f"policyengine-us {ENGINE_VERSION}"
        )
    return Path(list(spec.submodule_search_locations)[0]) / "parameters"


def load_parameters(
    root: Path | None = None, records_path: Path | None = None
) -> RuleParameters:
    """Read the pinned parameter files and records; refuse any that differ
    from 2.90.4's, or records that do not match them."""
    root = Path(root) if root is not None else default_parameter_root()
    raw = {}
    sha = {}
    for relative, expected in PARAMETER_SHA256.items():
        data = (root / relative).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != expected:
            raise ValueError(
                f"{root / relative} is not policyengine-us {ENGINE_VERSION}'s "
                f"(sha256 {digest})"
            )
        sha[relative] = digest
        raw[relative] = yaml.load(data.decode("utf-8"), Loader=yaml.BaseLoader)

    meals = "gov/usda/school_meals/"
    state = {}
    for name in STATE_PARAMETERS:
        node = raw[f"{meals}{name}.yaml"]
        parse = _number if "limit" in name else _boolean
        state[name] = {
            key: _series(value, parse)
            for key, value in node.items()
            if re.fullmatch(r"[A-Z]{2}", str(key))
        }
    limits = raw[f"{meals}income/limit.yaml"]
    federal = {
        tier: _series(limits[tier]["values"], _number) for tier in ("FREE", "REDUCED")
    }
    lists = {
        "sources": f"{meals}income/sources.yaml",
        "categorical": f"{meals}categorical_eligibility.yaml",
        "head_start": "gov/hhs/head_start/income/sources.yaml",
    }
    expected_lists = {
        "sources": SCHOOL_MEAL_SOURCES,
        "categorical": CATEGORICAL_ROUTES,
        "head_start": HEAD_START_SOURCES,
    }
    for key, relative in lists.items():
        value = tuple(_at(_series(raw[relative]["values"], list), JANUARY))
        if value != expected_lists[key]:
            raise ValueError(f"{relative} lists {value}, not the rule's list")

    fpg = raw["gov/hhs/fpg.yaml"]
    guidelines = {}
    for year in (2025, 2026):
        guidelines[year] = {
            group: (
                _at(_series(fpg["first_person"][group], _number), f"{year}-01-01"),
                _at(_series(fpg["additional_person"][group], _number), f"{year}-01-01"),
            )
            for group in ("CONTIGUOUS_US", "AK", "HI")
        }

    brackets = raw["gov/hhs/head_start/age_range.yaml"]["brackets"]
    eligible = [
        (
            _at(_series(b["threshold"], _number), JANUARY),
            _at(_series(b["amount"], _boolean), JANUARY),
        )
        for b in brackets
    ]
    eligible.sort()
    ages = [
        (low, eligible[i + 1][0] if i + 1 < len(eligible) else INF)
        for i, (low, flag) in enumerate(eligible)
        if flag
    ]
    if len(ages) != 1:
        raise ValueError("the Head Start age range is not one band")

    modeled = tuple(
        _at(
            _series(
                raw[
                    "gov/states/household/modeled_state_unemployment_compensation.yaml"
                ]["values"],
                list,
            ),
            JANUARY,
        )
    )
    unknown = set(modeled) - set(MODELED_UI_WEEKS)
    if unknown:
        raise ValueError(f"modeled UI programs the rule does not know: {unknown}")
    if set(LAW_INCOME) != set(SCHOOL_MEAL_SOURCES):
        raise ValueError("LAW_INCOME must give the law's reading of every source")
    records, records_sha256 = load_records(records_path)
    check_records(records, state)

    return RuleParameters(
        state=state,
        federal=federal,
        guidelines=guidelines,
        head_start_ages=ages[0],
        head_start_statutory=_at(
            _series(
                raw["gov/hhs/head_start/income_limit/statutory.yaml"]["values"], _number
            ),
            JANUARY,
        ),
        head_start_discretionary=_at(
            _series(
                raw["gov/hhs/head_start/income_limit/discretionary.yaml"]["values"],
                _number,
            ),
            JANUARY,
        ),
        modeled_ui=modeled,
        ssi_individual_monthly=_at(
            _series(raw["gov/ssa/ssi/amount/individual.yaml"]["values"], _number),
            JANUARY,
        ),
        ssi_aged_threshold=_at(
            _series(
                raw["gov/ssa/ssi/eligibility/aged_threshold.yaml"]["values"], _number
            ),
            JANUARY,
        ),
        sha256=sha,
        records=records,
        records_sha256=records_sha256,
    )


# Stated facts ------------------------------------------------------------------


@dataclass(frozen=True)
class Facts:
    """What the rule reads from a household's stated facts."""

    scenario_id: str
    state: str
    size: int
    school_age: bool
    flagged_school_age: bool
    unflagged_school_age: bool
    any_status_flag: bool
    categorical: str | None
    counted: float
    counted_losses: float
    loss_fields: tuple[str, ...]
    left_out_low: float
    left_out_high: float
    left_out_fields: tuple[str, ...]
    # What the law may take off (or add back to) counted income (U1).
    open_low: float
    open_high: float
    open_fields: tuple[str, ...]
    # A school-age child whose only status is foster care (FOSTER), and one
    # with a runaway or migrant status.
    foster_school_age: bool
    other_status_school_age: bool
    # The lowest and highest Medicaid income ratios the stated facts allow
    # (DCM), and the stated fields that put the lowest under the school-meal
    # income.
    dcm_ratio_min: float
    dcm_ratio_max: float
    dcm_fields: tuple[str, ...]
    ssi_people: int
    modeled_ui: bool
    head_start_age: bool
    head_start_income: float
    head_start_discretionary: bool
    head_start_housing: bool
    # Whether the Medicaid ratios also take a household without the head and
    # spouse (DCM), and why (_dcm_members): another adult listed beside a
    # child, a listed child with no head or spouse old enough to be its
    # natural parent, or a head or spouse under 18 beside another adult with
    # no other child listed.
    dcm_head_out: bool = False
    dcm_reasons: tuple[str, ...] = ()
    # Someone is aged 5 to 17 and every such member is the head or spouse
    # (CHILDREN).
    school_age_core_only: bool = False


def _people(scenario: dict) -> list[dict]:
    return list(scenario.get("adults", [])) + list(scenario.get("children", []))


def _dcm_income(own: dict) -> tuple[float, float, set]:
    """The least and the most MAGI-based income Medicaid can count for one
    person (or the group inputs), and the fields that take the least under
    the stated income."""
    low = high = 0.0
    fields = set()
    self_employed = any(_stated(own.get(name)) for name in SELF_EMPLOYMENT_FIELDS)
    for name, value in own.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not value:
            continue
        amount = float(value)
        if name in COMPONENTS and any(_stated(own.get(p)) for p in COMPONENTS[name]):
            continue
        overridden = name in OVERRIDDEN_BY and OVERRIDDEN_BY[name] in own
        if name in DCM_COUNTED and not overridden:
            low += amount * (DCM_COUNTED[name] if amount > 0 else 1.0)
            high += max(0.0, amount)
        elif name in NOT_INCOME:
            if name in DCM_SELF_EMPLOYED_ONLY and not self_employed:
                continue
            if name not in DCM_NOT_DEDUCTIONS and amount > 0:
                low -= amount
                fields.add(name)
        elif name in DCM_NOT_COUNTED:
            continue
        elif name != "fdpir":
            low += min(0.0, amount)
            high += max(0.0, amount)
            fields.add(name)
    return low, high, fields


def _with_member_names(scenario: dict, group: dict) -> dict:
    """The group inputs, with every input a member states added as True, so
    that a group input that is part of a member's amount adds nothing beside
    it (COMPONENTS: unrecaptured_section_1250_gain of long_term_capital_gains).
    The added names are flags, which the income readers skip."""
    stated = {
        name: True
        for person in _people(scenario)
        for name, value in (person.get("inputs") or {}).items()
        if _stated(value)
    }
    return {**stated, **group}


def _head_and_spouse(scenario: dict) -> list:
    """The members the household states as the tax unit's head or spouse,
    adults or children, or its first adult where it states neither.

    The draw lists anyone under 18 among the children, a head or spouse
    too, and keeps the member's flags and its name "head" or "spouse"
    (policybench/scenarios.py, _build_people_from_household); the prompt
    heads the member "Head" or "Spouse" by that name (policybench/prompts.py,
    _person_label_from_name) and the engine reads the flags. So a flagged
    child is the head or spouse. Where a child is flagged and no adult is,
    the first adult is not the head: every adult is one other than the head
    and spouse. Where no member is flagged and no adult is listed, there is
    no head."""
    core = [
        person
        for person in _people(scenario)
        if (person.get("inputs") or {}).get("is_tax_unit_head") is True
        or (person.get("inputs") or {}).get("is_tax_unit_spouse") is True
    ]
    return core or list(scenario.get("adults", []))[:1]


def _dcm_members(scenario: dict) -> tuple[list, list, list, tuple[str, ...]]:
    """The members _dcm_ratios reads: the head and spouse (_head_and_spouse),
    the other adults, the listed children but a head or spouse, and why the
    Medicaid readings also take a child's household without the head and
    spouse (DCM_SECOND_READINGS): DCM_BESIDE_ADULT where another adult is
    listed beside a child; DCM_AGE_GAP where some listed child has every
    head and spouse less than DCM_PARENT_GAP years older; DCM_UNRELATED where
    the words state a listed child not related to the head or spouse
    (is_related_to_head_or_spouse False); DCM_YOUNG_CORE where a head or
    spouse under 18, another adult and no other child are listed.

    The statement counts on a listed child only. On an adult other than the
    head and spouse it moves that adult's own Medicaid household, not a
    child's, and DCM certifies the children; such an adult beside a child
    already brings DCM_BESIDE_ADULT, whose reading holds every subset of the
    other adults. On the head or spouse a reader may take it to say the two
    are no couple, which these readings do not weigh, so facts_from_scenario
    stops where someone is aged 5 to 17 and no such household reaches here."""
    core = _head_and_spouse(scenario)
    adults = list(scenario.get("adults", []))
    others = [a for a in adults if all(a is not c for c in core)]
    children = [
        child
        for child in scenario.get("children", [])
        if all(child is not c for c in core)
    ]
    reasons = []
    if others and children:
        reasons.append(DCM_BESIDE_ADULT)
    if core and any(
        all(int(c["age"]) - int(child["age"]) < DCM_PARENT_GAP for c in core)
        for child in children
    ):
        reasons.append(DCM_AGE_GAP)
    if any(
        (child.get("inputs") or {}).get(UNRELATED_FLAG) is False for child in children
    ):
        reasons.append(DCM_UNRELATED)
    if others and not children and any(int(c["age"]) < MINOR_AGE for c in core):
        reasons.append(DCM_YOUNG_CORE)
    return core, others, children, tuple(reasons)


def _dcm_ratios(
    scenario: dict, parameters: "RuleParameters", modeled_ui: bool
) -> tuple[float, float, tuple, bool]:
    """A lower bound of the ratio of Medicaid income to the 2026 guideline
    over the readings the stated facts allow, less the five-point
    disregard; the highest ratio to the 2025 guideline; the fields that
    lower the lowest; and whether the readings include a household without
    the head and spouse. The bound is the lowest reading, and wherever the
    second reading is taken also the loss floor below.

    The head and spouse are the members _head_and_spouse gives, wherever the
    household lists them: a head or spouse listed among the children is in
    the core with its count, its income and any pregnancy, and is not one of
    the children.

    A child's Medicaid household (42 CFR 435.603(f)) has two readings. In
    the first the head and spouse (or the first adult) are the child's
    parents and claim it, so the household is theirs: they and every child,
    with each other adult in or out. The second is taken only where the
    household lists another adult beside a child, where some listed child
    has every head and spouse less than DCM_PARENT_GAP years older (the
    stated ages rule out a natural parent among them; the draw gives the
    label "Child N" by age), or where the words state a listed child not
    related to the head or spouse: the child is not the head's or spouse's, so
    (f)(2)(i) sends it to (f)(3)(iii), whose household is the child, its
    parents and its siblings under the State's age. That is every child and
    any subset of the other adults, without the head and spouse. A State may
    then count cash support from the head ((d)(3)), which the facts do not
    state, so the second reading puts no upper bound on the ratio.

    Where the household lists a head or spouse under 18, another adult and
    no other child, the rule leaves the range open: the second reading takes
    the heads and spouses under 18 as its children (the members under 18
    together; the floor below bounds each alone), with any subset of the
    other adults and without an adult head or spouse, and puts no upper
    bound on the ratio. 435.603(d)(2)(ii) takes the income of a tax
    dependent who need not file out of the taxpayer's household income
    while counting the dependent in the household; (d)(2)(i) takes out the
    income of a member under the State's age who lives with a parent and
    need not file, and a listed adult may be that parent (a looser reading
    reaches a member of any age); and the demonstrations certify a child who
    lives with a child on Medicaid. The rule has no filing test, so the
    floor lies below some of the law's readings: a margin.

    In both readings a child adds income to the lowest only where it is a
    loss, and a pregnant member adds one to the lowest's family size.

    Where the second reading is taken, the lowest is also at most every
    member's loss and the household's own over the guideline for one person,
    less the five points: that reading reaches households smaller than the
    ones listed here (a child alone, or with one parent or sibling), where a
    loss weighs more. The second reading's lowest is already at or under
    -0.05, so this floor moves no cell."""
    core, others, children, reasons = _dcm_members(scenario)
    if not core:
        return INF, INF, (), False
    # In the young-core shape, the members under 18 the second reading
    # counts as its children.
    young = (
        [c for c in core if int(c["age"]) < MINOR_AGE]
        if DCM_YOUNG_CORE in reasons
        else []
    )
    group = {}
    for entity in ("tax_unit_inputs", "spm_unit_inputs", "household_inputs"):
        group.update(scenario.get(entity) or {})
    base_low, base_high, fields = _dcm_income(_with_member_names(scenario, group))
    group_low = base_low

    def own_of(person):
        own = {"employment_income": person.get("employment_income", 0.0)}
        own.update(person.get("inputs") or {})
        return own

    def part(person):
        own = own_of(person)
        low, high, named = _dcm_income(own)
        return low, high, named, int(own.get("is_pregnant") is True)

    def income_fields(person):
        return {
            name
            for name, value in own_of(person).items()
            if not isinstance(value, bool)
            and isinstance(value, (int, float))
            and value
            and name not in NOT_INCOME
        }

    for child in children:
        low, high, named, pregnant = part(child)
        base_low += min(0.0, low)
        base_high += high
        # A child's income is left out of the lowest, or counted as a loss.
        fields |= income_fields(child)
    child_pregnancies = sum(part(child)[3] for child in children)
    if young:
        # The young-core reading leaves out every member's income but a
        # loss: the member under 18 alone counts no other income.
        for person in [*core, *others]:
            fields |= income_fields(person)

    subsets = [
        list(chosen)
        for size in range(len(others) + 1)
        for chosen in itertools.combinations(others, size)
    ]
    # The adults in a child's household: the head and spouse with any subset
    # of the other adults and, where the second reading is taken, any subset
    # of the other adults alone (in the young-core shape with the heads and
    # spouses under 18 as children: the members under 18 together; the floor
    # below bounds each alone).
    head_out = bool(reasons)
    households = [([*core, *chosen], []) for chosen in subsets]
    if head_out:
        households += [(chosen, young) for chosen in subsets]
    lowest, highest = INF, -INF
    for adults_in, as_children in households:
        low, high = base_low, base_high
        members = len(adults_in) + len(children) + len(as_children)
        extra = child_pregnancies
        for person in adults_in:
            person_low, person_high, named, pregnant = part(person)
            low += person_low
            high += person_high
            extra += pregnant
            fields |= named
        for person in as_children:
            person_low, person_high, named, pregnant = part(person)
            low += min(0.0, person_low)
            high += person_high
            extra += pregnant
        lowest = min(
            lowest,
            low / parameters.guideline(2026, scenario["state"], members + extra)
            - DCM_DISREGARD,
        )
        highest = max(
            highest, high / parameters.guideline(2025, scenario["state"], members)
        )
    if head_out:
        # A floor under the readings without the head and spouse, which reach
        # households smaller than these (a child alone, or with one parent or
        # sibling): none counts more loss than every member's and the
        # household's own, nor has fewer members than one.
        losses = min(0.0, group_low) + sum(
            min(0.0, part(person)[0]) for person in [*core, *others, *children]
        )
        lowest = min(
            lowest,
            losses / parameters.guideline(2026, scenario["state"], 1) - DCM_DISREGARD,
        )
    if modeled_ui or head_out:
        # Computed unemployment compensation, or cash support from the head
        # (435.603(d)(3)), neither of which the facts state.
        highest = INF
    return lowest, highest, tuple(sorted(fields)), head_out


def _stated(value) -> bool:
    return value is not None and value is not False and value != 0


def facts_from_scenario(scenario: dict, parameters: RuleParameters) -> Facts:
    """Classify every stated field; stop on one the rule does not know."""
    if int(scenario.get("year", YEAR)) != YEAR:
        raise ValueError(f"{scenario['id']}: the rule is for {YEAR}")
    if scenario.get("country", "us") != "us":
        raise ValueError(f"{scenario['id']}: the rule is for US households")
    state = scenario["state"]
    people = _people(scenario)
    # Who may be the household's child (U1): anyone under 18, and anyone but
    # the head and spouse, wherever the household lists them.
    core = {id(person) for person in _head_and_spouse(scenario)}
    group_inputs = {}
    for entity in ("tax_unit_inputs", "spm_unit_inputs", "household_inputs"):
        group_inputs.update(scenario.get(entity) or {})

    counted = 0.0
    losses = 0.0
    loss_fields = set()
    left_low = 0.0
    left_high = 0.0
    left_fields = set()
    open_low = 0.0
    open_high = 0.0
    open_fields = set()
    head_start_income = 0.0
    ssi_people = 0
    modeled_ui = False
    head_start_age = False
    school_age = flagged = unflagged = any_status = False
    foster_only = other_status = False
    low_age, high_age = parameters.head_start_ages
    ui_programs = {
        MODELED_UI_WEEKS[program][0]: MODELED_UI_WEEKS[program][1]
        for program in parameters.modeled_ui
    }

    def classify(name, value, own, minor=False):
        nonlocal counted, losses, left_low, left_high, open_low, open_high
        if isinstance(value, bool):
            if name in (
                SSI_STATUS_FLAGS
                | STATUS_FLAGS
                | RECEIPT_FLAGS
                | HEAD_START_FLAGS
                | OTHER_FLAGS
                | {"is_homeless"}
            ):
                return
            raise UnclassifiedField(f"{scenario['id']}: flag {name}")
        if not isinstance(value, (int, float)):
            raise UnclassifiedField(f"{scenario['id']}: field {name}={value!r}")
        amount = float(value)
        if name in OVERRIDDEN_BY and OVERRIDDEN_BY[name] in own:
            if amount:
                left_low += min(0.0, amount)
                left_high += max(0.0, amount)
                left_fields.add(name)
            return
        if name in COUNTED:
            counted += amount
            source = COUNTED[name]
            if LAW_INCOME[source][0] == OPEN or (minor and source in MINOR_EARNINGS):
                # The law counts between nothing and the amount (U1); for a
                # negative amount that reaches up to zero.
                if amount:
                    open_low += min(0.0, -amount)
                    open_high += max(0.0, -amount)
                    open_fields.add(name)
            elif amount < 0:
                losses += amount
                loss_fields.add(name)
            return
        kind = name
        if name in COMPONENTS:
            if any(_stated(own.get(parent)) for parent in COMPONENTS[name]):
                return
            kind = "component"
        if name in LEFT_OUT or kind == "component":
            if amount:
                left_low += min(0.0, amount)
                left_high += max(0.0, amount)
                left_fields.add(name)
            return
        if name in NOT_INCOME or name == "fdpir":
            return
        raise UnclassifiedField(f"{scenario['id']}: field {name}")

    for person in people:
        age = int(person["age"])
        own = {"employment_income": person.get("employment_income", 0.0)}
        own.update(person.get("inputs", {}))
        for name, value in own.items():
            classify(name, value, own, minor=age < MINOR_AGE or id(person) not in core)
            overridden = name in OVERRIDDEN_BY and OVERRIDDEN_BY[name] in own
            if (
                name in HEAD_START_COUNTED
                and not overridden
                and not isinstance(value, bool)
            ):
                head_start_income += float(value)
        status = any(own.get(flag) is True for flag in STATUS_FLAGS)
        other = any(
            own.get(flag) is True for flag in STATUS_FLAGS - {"was_in_foster_care"}
        )
        any_status |= status
        if age in SCHOOL_AGES:
            school_age = True
            flagged |= status
            unflagged |= not status
            other_status |= other
            foster_only |= status and not other
        if low_age <= age < high_age:
            head_start_age = True
        if own.get("takes_up_ssi_if_eligible") is not False and (
            age >= parameters.ssi_aged_threshold
            or any(own.get(flag) is True for flag in SSI_STATUS_FLAGS)
            or _stated(own.get("ssi_reported"))
        ):
            ssi_people += 1
        weeks_input = ui_programs.get(state)
        if (
            weeks_input
            and _stated(own.get(weeks_input))
            and not _stated(own.get("unemployment_compensation"))
        ):
            modeled_ui = True
    group_own = _with_member_names(scenario, group_inputs)
    for name, value in group_inputs.items():
        classify(name, value, group_own)
    # The prompt prints "- is related to head or spouse: no" under Head or
    # Spouse where that member states the flag False. A reader may take a
    # Spouse so stated for no spouse of the Head, which leaves a child's
    # Medicaid household with one of the two and that one's income (42 CFR
    # 435.603(f)(1), (f)(4)), a reading _dcm_ratios does not take. Where
    # someone is aged 5 to 17 the rule stops, naming the member, so the
    # freeze sweep counts the build's households and the lead rules; where
    # no one is, both answers are 0 in every reading.
    if school_age:
        for person in _head_and_spouse(scenario):
            if (person.get("inputs") or {}).get(UNRELATED_FLAG) is False:
                raise UnclassifiedField(
                    f"{scenario['id']}: {person.get('name')} is the head or "
                    f"spouse beside a member aged 5 to 17: flag {UNRELATED_FLAG}"
                )

    dcm_low, dcm_high, dcm_fields, dcm_head_out = _dcm_ratios(
        scenario, parameters, modeled_ui
    )
    categorical = None
    for flag in ("receives_snap", "receives_tanf", "is_homeless"):
        if group_inputs.get(flag) is True:
            categorical = flag
    if _stated(group_inputs.get("fdpir")):
        categorical = "fdpir"

    return Facts(
        scenario_id=str(scenario["id"]),
        state=state,
        size=len(people),
        school_age=school_age,
        flagged_school_age=flagged,
        unflagged_school_age=unflagged,
        any_status_flag=any_status,
        categorical=categorical,
        counted=counted,
        counted_losses=losses,
        loss_fields=tuple(sorted(loss_fields)),
        left_out_low=left_low,
        left_out_high=left_high,
        left_out_fields=tuple(sorted(left_fields)),
        open_low=open_low,
        open_high=open_high,
        open_fields=tuple(sorted(open_fields)),
        foster_school_age=foster_only,
        other_status_school_age=other_status,
        dcm_ratio_min=dcm_low,
        dcm_ratio_max=dcm_high,
        dcm_fields=dcm_fields,
        ssi_people=ssi_people,
        modeled_ui=modeled_ui,
        head_start_age=head_start_age,
        head_start_income=head_start_income,
        head_start_discretionary=group_inputs.get(
            "head_start_uses_discretionary_income_limit"
        )
        is True,
        head_start_housing=group_inputs.get(
            "head_start_applies_housing_cost_adjustment"
        )
        is True,
        dcm_head_out=dcm_head_out,
        dcm_reasons=_dcm_members(scenario)[3],
        school_age_core_only=school_age
        and all(
            id(person) in core for person in people if int(person["age"]) in SCHOOL_AGES
        ),
    )


# Tiers and answers ---------------------------------------------------------------

FREE, REDUCED, PAID = "FREE", "REDUCED", "PAID"


@dataclass(frozen=True)
class Limits:
    """A reading's income limits in dollars for the household's size."""

    free_both: float
    reduced: float
    free_breakfast: float | None

    def breakpoints(self) -> list[float]:
        points = {self.free_both, self.reduced}
        if self.free_breakfast is not None:
            points.add(self.free_breakfast)
        return sorted(points)


def limits_for(programs: Programs, guideline: float, shift: float = 0.0) -> Limits:
    return Limits(
        free_both=max(programs.federal_free, programs.free_limit) * guideline + shift,
        reduced=programs.federal_reduced * guideline + shift,
        free_breakfast=(
            programs.free_limit_breakfast * guideline + shift
            if programs.free_limit_breakfast > 0
            else None
        ),
    )


def meal_tiers(income: float, programs: Programs, limits: Limits) -> tuple[str, str]:
    """Breakfast and lunch tiers with no categorical route: school_meal_tier,
    school_meal_breakfast_tier and school_meal_lunch_tier's logic."""
    reduced_band = income <= limits.reduced
    both_free = (
        income <= limits.free_both
        or programs.universal_meals
        or (reduced_band and programs.copay_both)
    )
    both = FREE if both_free else REDUCED if reduced_band else PAID
    breakfast_free = (
        both == FREE
        or programs.universal_breakfast
        or (both == REDUCED and programs.copay_breakfast)
        or (limits.free_breakfast is not None and income <= limits.free_breakfast)
    )
    breakfast = FREE if breakfast_free else REDUCED if both == REDUCED else PAID
    lunch_free = both == FREE or (both == REDUCED and programs.copay_lunch)
    lunch = FREE if lunch_free else REDUCED if both == REDUCED else PAID
    return breakfast, lunch


def answer(
    output: str,
    income: float,
    programs: Programs,
    limits: Limits,
    facts: Facts,
    whole_unit_categorical: bool,
) -> int:
    """The output for one income: 1 if a child aged 5 to 17 gets a free meal
    (free output) or a meal at the reduced price (reduced output)."""
    if not facts.school_age:
        return 0
    if whole_unit_categorical:
        return int(output == FREE_OUTPUT)
    tiers = meal_tiers(income, programs, limits)
    if output == FREE_OUTPUT:
        return int(
            facts.flagged_school_age or (facts.unflagged_school_age and FREE in tiers)
        )
    return int(facts.unflagged_school_age and REDUCED in tiers)


# Intervals: (low, low_open, high, high_open) -----------------------------------


def _intersect(a, b):
    lo, lo_open = max((a[0], a[1]), (b[0], b[1]), key=lambda x: (x[0], x[1]))
    hi, hi_open = min((a[2], not a[3]), (b[2], not b[3]), key=lambda x: (x[0], x[1]))
    return (lo, lo_open, hi, not hi_open)


def _empty(a) -> bool:
    return a[0] > a[2] or (a[0] == a[2] and (a[1] or a[3]))


def _pieces(points: list[float]):
    """The pieces (a, b] of the line the limits cut it into, each with a point
    where the answer is the piece's."""
    edges = [-INF] + sorted(set(points)) + [INF]
    for low, high in zip(edges, edges[1:]):
        piece = (low, True, high, high == INF)
        point = high if high != INF else (low + 1 if low != -INF else 0.0)
        yield piece, point


def _plus(a, low: float, high: float):
    """a + [low, high]."""
    return (a[0] + low, a[1], a[2] + high, a[3] or high == INF)


# The rule --------------------------------------------------------------------------


def _toggle(programs: Programs, program: Program) -> Programs:
    """The engine's programs with a record's program added (the engine does
    not model it) or taken away (it models it, and a school gets it only on a
    condition)."""
    on = program.engine is None
    if program.kind in LIMIT_KINDS:
        current = getattr(programs, program.kind)
        return replace(
            programs, **{program.kind: max(current, program.share) if on else 0.0}
        )
    return replace(programs, **{program.kind: on})


def _school_year(start: str) -> str:
    """The school year a date in 2026 falls in: January to June is 2025-26,
    July to December 2026-27."""
    return "2025-26" if start < JULY else "2026-27"


def _law_readings(facts: Facts, parameters: RuleParameters, factors) -> list:
    """The law's readings of the state's programs and limits, one set for each
    stretch of 2026. A record's program toggles only in the school years its
    periods name."""
    starts = {JANUARY, JULY}
    if "program-date" in factors:
        starts |= set(parameters.change_dates(facts.state))
    record = parameters.records.get(facts.state)
    toggles = [
        program
        for program in (record.programs if record else ())
        if program.toggles and program.id in factors
    ]
    unrecorded = "UNRECORDED" in factors and not (record and record.complete)
    readings = []
    for start in sorted(starts):
        instant = start if "program-date" in factors else JANUARY
        year = 2025 if ("guideline-year" in factors and start < JULY) else 2026
        programs = parameters.programs(facts.state, instant)
        options = [programs]
        for program in toggles:
            if _school_year(start) not in program.periods:
                continue
            options = options + [_toggle(option, program) for option in options]
        if unrecorded:
            options = options + [
                replace(option, universal_meals=True) for option in options
            ]
        guideline = parameters.guideline(year, facts.state, facts.size)
        for option in options:
            reading = (option, limits_for(option, guideline))
            if reading not in readings:
                readings.append(reading)
    return readings


def _head_start_categorical(
    facts: Facts, parameters: RuleParameters, factors, guideline
):
    if "F1" not in factors or not facts.head_start_age:
        return {False}
    strict = facts.head_start_discretionary
    share = (
        parameters.head_start_discretionary
        if strict
        else parameters.head_start_statutory
    )
    low = -INF if facts.head_start_housing else facts.head_start_income
    high = INF if facts.modeled_ui else facts.head_start_income
    shifts = (-N5_DOLLARS, N5_DOLLARS) if "N5" in factors else (0.0,)
    possible = set()
    for shift in shifts:
        limit = share * guideline + shift
        if low < limit or (low == limit and not strict):
            possible.add(True)
        if high > limit or (high == limit and strict):
            possible.add(False)
    if facts.ssi_people:
        possible.add(True)
    return possible


def can_differ(
    facts: Facts, parameters: RuleParameters, output: str, factors=None
) -> bool:
    """Whether a reading among those the factors allow can give another answer
    than the engine, for some value of what the stated facts leave open."""
    factors = frozenset(factor_order(parameters) if factors is None else factors)
    if "CHILDREN" in factors and facts.school_age_core_only:
        # A reader may take the head or spouse as no child of the household
        # and answer 0, or answer for that member: the clause excludes.
        return True
    if not facts.school_age or facts.categorical:
        return False
    guideline = parameters.guideline(2026, facts.state, facts.size)
    engine_programs = parameters.programs(facts.state, JANUARY)
    shifts = (-N5_DOLLARS, N5_DOLLARS) if "N5" in factors else (0.0,)
    ssi_cap = facts.ssi_people * 12 * parameters.ssi_individual_monthly
    high = INF if facts.modeled_ui else facts.counted + ssi_cap
    engine_range = (facts.counted, False, high, high == INF)
    low_extra = facts.left_out_low if "F2" in factors else 0.0
    high_extra = facts.left_out_high if "F2" in factors else 0.0
    if "F2" in factors and facts.ssi_people:
        high_extra = INF  # state supplementary payments
    if "LOSS" in factors:
        high_extra -= facts.counted_losses
    if "U1" in factors:
        low_extra += facts.open_low
        high_extra += facts.open_high
    readings = _law_readings(facts, parameters, factors)
    status_spread = "F1-status" in factors and facts.any_status_flag
    # The law's reading of the children: as stated, and (FOSTER) with a
    # school-age child whose only status is foster care as a former foster
    # child, who qualifies by income.
    law_facts = [facts]
    if "FOSTER" in factors and facts.foster_school_age:
        law_facts.append(
            replace(
                facts,
                flagged_school_age=facts.other_status_school_age,
                unflagged_school_age=True,
            )
        )

    # DCM: a reading in which the children are certified free, or reduced
    # price. Certified at the reduced price, a child whose household income
    # is above 185% pays that price unless a state program makes the meal
    # free. A state's free limit above the federal one (North Dakota's 225%)
    # may read the certification, which counts the child at the
    # reduced-price limit, or the household's income; the rule takes both.
    dcm_free = "DCM" in factors and facts.dcm_ratio_min <= DCM_FREE_SHARE
    dcm_reduced = (
        "DCM" in factors
        and facts.dcm_ratio_min <= DCM_REDUCED_SHARE
        and facts.dcm_ratio_max > DCM_FREE_SHARE
    )

    for head_start in _head_start_categorical(facts, parameters, factors, guideline):
        whole_unit = head_start or status_spread
        for shift in shifts:
            engine_limits = limits_for(engine_programs, guideline, shift)
            engine_pieces = (
                [((-INF, True, INF, True), 0.0)]
                if whole_unit
                else list(_pieces(engine_limits.breakpoints()))
            )
            for piece, point in engine_pieces:
                incomes = _intersect(piece, engine_range)
                if _empty(incomes):
                    continue
                engine = answer(
                    output, point, engine_programs, engine_limits, facts, whole_unit
                )
                law_incomes = _plus(incomes, low_extra, high_extra)
                for programs, limits in readings:
                    for law_piece, law_point in _pieces(limits.breakpoints()):
                        if _empty(_intersect(law_piece, law_incomes)):
                            continue
                        for children in law_facts:
                            law = answer(
                                output, law_point, programs, limits, children, False
                            )
                            if law != engine:
                                return True
                            if dcm_free and engine != answer(
                                output, law_point, programs, limits, children, True
                            ):
                                return True
                            if dcm_reduced and engine != answer(
                                output,
                                min(law_point, limits.reduced),
                                programs,
                                limits,
                                children,
                                False,
                            ):
                                return True
                            if dcm_reduced and engine != answer(
                                output,
                                law_point,
                                programs,
                                replace(limits, reduced=INF),
                                children,
                                False,
                            ):
                                return True
    return False


def applicable_factors(facts: Facts, parameters: RuleParameters) -> tuple[str, ...]:
    """The factors that can matter for this household."""
    out = ["guideline-year", "N5"]
    if parameters.change_dates(facts.state):
        out.append("program-date")
    record = parameters.records.get(facts.state)
    if record:
        out += [program.id for program in record.programs if program.toggles]
    if not (record and record.complete):
        out.append("UNRECORDED")
    if facts.left_out_fields or facts.ssi_people:
        out.append("F2")
    if facts.open_fields:
        out.append("U1")
    if facts.loss_fields:
        out.append("LOSS")
    if facts.dcm_ratio_min <= DCM_REDUCED_SHARE:
        out.append("DCM")
    if facts.head_start_age:
        out.append("F1")
    if facts.any_status_flag:
        out.append("F1-status")
    if facts.foster_school_age:
        out.append("FOSTER")
    if facts.school_age_core_only:
        out.append("CHILDREN")
    return tuple(f for f in factor_order(parameters) if f in out)


def causes(
    facts: Facts, parameters: RuleParameters, output: str
) -> list[tuple[str, ...]]:
    """The minimal sets of clauses that exclude the cell (empty if none)."""
    factors = applicable_factors(facts, parameters)
    if not can_differ(facts, parameters, output, factors):
        return []
    found: list[tuple[str, ...]] = []
    for size in range(1, len(factors) + 1):
        for subset in itertools.combinations(factors, size):
            if any(set(smaller) <= set(subset) for smaller in found):
                continue
            if can_differ(facts, parameters, output, subset):
                found.append(subset)
    return found


def _program_text(state: str, program: Program) -> str:
    text = f"{program.id} {state} {program.name}: {program.citation}"
    if program.condition:
        text += f"; condition: {program.condition}"
    if program.engine is None:
        text += f"; {program.engine_note}"
    else:
        text += f"; the engine models it for every school ({program.engine})"
    return text


def _clause_text(name: str, facts: Facts, parameters: RuleParameters) -> str:
    if name not in CLAUSES:
        record = parameters.records[facts.state]
        (program,) = [p for p in record.programs if p.id == name]
        return _program_text(facts.state, program)
    text = CLAUSES[name]
    if name == "UNRECORDED":
        text = text.format(state=facts.state)
    if name == "F2":
        fields = list(facts.left_out_fields)
        if facts.ssi_people:
            fields.append("state supplementary payments (SSI is possible)")
        text = text.format(fields=", ".join(fields))
    if name == "U1":
        fields = []
        for field_name in facts.open_fields:
            source = COUNTED[field_name]
            reading, reason = LAW_INCOME[source]
            fields.append(
                f"{field_name} ({reason if reading == OPEN else MINOR_REASON})"
            )
        text = text.format(fields="; ".join(fields))
    if name == "LOSS":
        text = text.format(fields=", ".join(facts.loss_fields))
    if name == "DCM":
        text = text.format(
            range=(
                f"at {100 * facts.dcm_ratio_min:.1f}% of the 2026 guideline or more"
                if facts.dcm_ratio_max == INF
                else f"between {100 * facts.dcm_ratio_min:.1f}% of the 2026 guideline "
                f"and {100 * facts.dcm_ratio_max:.1f}% of the 2025 one"
            ),
            fields=", ".join(facts.dcm_fields) or "nothing (the five-point disregard)",
            other_adults="".join(
                DCM_SECOND_READINGS[reason] for reason in facts.dcm_reasons
            ),
        )
    return text


def documentation(
    facts: Facts, found: list[tuple[str, ...]], parameters: RuleParameters
) -> str:
    sets = "; or ".join(" + ".join(subset) for subset in found)
    order = factor_order(parameters)
    named = sorted({name for subset in found for name in subset}, key=order.index)
    details = " | ".join(_clause_text(name, facts, parameters) for name in named)
    return (
        f"{RULE} rule (stated facts, policyengine-us {ENGINE_VERSION} parameter "
        f"files and the state records only): some reading among those its clauses "
        f"list can give another answer than the engine through {sets}. {details}"
    )


def exclusions(scenarios: list[dict], parameters: RuleParameters) -> list[dict]:
    out = []
    for scenario in scenarios:
        facts = facts_from_scenario(scenario, parameters)
        for output in OUTPUTS:
            found = causes(facts, parameters, output)
            if found:
                out.append(
                    {
                        "scenario_id": facts.scenario_id,
                        "variable": output,
                        "documentation": documentation(facts, found, parameters),
                        "rule": RULE,
                        "clauses": [list(subset) for subset in found],
                    }
                )
    return out


# Command line ------------------------------------------------------------------------


def load_set(path: Path) -> list[dict]:
    """A household set's scenarios.csv (a folder or the file)."""
    path = Path(path)
    if path.is_dir():
        path = path / "scenarios.csv"
    csv.field_size_limit(sys.maxsize)
    with path.open(newline="", encoding="utf-8") as handle:
        return [json.loads(row["scenario_json"]) for row in csv.DictReader(handle)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--set", action="append", required=True, type=Path)
    parser.add_argument("--parameters", type=Path, default=None)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    parameters = load_parameters(args.parameters)
    scenarios = [scenario for path in args.set for scenario in load_set(path)]
    found = exclusions(scenarios, parameters)
    rule_path = Path(__file__).resolve()
    payload = {
        "rule": RULE,
        "engine": f"policyengine-us {ENGINE_VERSION}",
        "rule_sha256": hashlib.sha256(rule_path.read_bytes()).hexdigest(),
        "parameter_sha256": parameters.sha256,
        "records_sha256": parameters.records_sha256,
        "records_complete": sorted(
            state for state, record in parameters.records.items() if record.complete
        ),
        "households": len(scenarios),
        "exclusions": found,
    }
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"{len(found)} cells excluded among {len(scenarios)} households")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
