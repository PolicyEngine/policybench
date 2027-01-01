"""Turn survey rows into v2 records. Randomness comes from random.Random."""

import json
import math
from collections import Counter, defaultdict
from contextlib import suppress
from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from us import states

from . import family_facts_v2 as family
from . import health_facts_v2 as health
from . import housing_facts_v2 as housing
from . import investment_facts_v2 as investment
from . import premium_facts_v2 as premium
from . import retirement_facts_v2 as retirement
from . import work_facts_v2 as work
from .fact_spec_v2 import units
from .household_facts_v2 import FACTS, STATES, Fact, Household, check
from .spending_facts_v2 import COUNT, PAYS, VALUE

ASSUMPTIONS = Path(__file__).with_name("home_assumptions_v2.json")
STATE = {getattr(states, state).fips: state for state in STATES}
UNTAXED = ("AK", "FL", "NV", "NH", "SD", "TN", "TX", "WA", "WY")
EXCLUDED = (
    "is_pregnant",
    "farm_operations_income",
    "farm_rent_income",
    "estate_income",
)
REASONS = (
    *EXCLUDED,
    "changes",
    "known fault",
    "open amount",
    "same survey home",
    "duplicate text",
    "engine error",
    "unsaid input",
    "spm units",
    "not a citizen",
    "foster child",
    "apart",
    "military",
    "multiple claimants",
    "too large",
    "too young for a mortgage",
    "plan without a price",
    "plan that can't be",
    "tax units",
    "tiny earnings",
    "Philadelphia",
    "excluded place",
    "invalid rows",
    "check",
)


BOUGHT = {"NOW_MRK": "marketplace", "NOW_DIR": "direct"}
# How many homes may change places before the choice gives up. The real floors mostly
# need a few hundred at most, and sometimes a new order or two.
STEPS = 20_000


class LeftOut(ValueError):
    def __init__(self, reason, detail=""):
        self.reason = reason
        super().__init__(detail or reason)


def load_assumptions(path=ASSUMPTIONS, *, production=False):
    result = {}
    for key, item in json.loads(Path(path).read_bytes()).items():
        source = item.get("source")
        if (
            not isinstance(source, str)
            or not source.strip()
            or not {"url", "date", "value"} <= item.keys()
        ):
            raise ValueError(f"Missing source or metadata for {key}")
        if production and "invented" in source.lower():
            raise ValueError("Refusing invented assumptions")
        result[key] = item["value"]
    return result


def _id(n):
    return str(int(n)) if isinstance(n, float) and n.is_integer() else str(n)


def _links(rows, a):
    home = rows["household"]
    if len(rows["spm_unit"]) != 1:
        raise LeftOut("spm units")
    if len(rows["person"]) > 8:
        raise LeftOut("too large")
    county = _id(home["county_fips"]).zfill(5)
    # The national file leaves the place of a home outside every place empty.
    place = _id(home["place_fips"]) or "none"
    if place != "none":
        place = place.zfill(5)
    if county == work.PHILADELPHIA:
        raise LeftOut("Philadelphia")
    if {place, family.census_names().get(county[:2] + place)}.intersection(
        a["excluded_places"]
    ):
        raise LeftOut("excluded place")
    ordered = sorted(
        rows["person"], key=lambda r: (r["A_EXPRRP"] not in (1, 2), r["A_LINENO"])
    )
    people = {_id(r["person_id"]): r for r in ordered}
    if (
        not people
        or len(people) != len(ordered)
        or any("age" not in r or "is_female" not in r for r in ordered)
    ):
        raise LeftOut("invalid rows")
    lines = {r["A_LINENO"]: p for p, r in people.items()}
    if len(lines) != len(people):
        raise LeftOut("invalid rows")
    parents, married, claims = [], set(), []
    heads, groups = {}, defaultdict(list)
    for p, r in people.items():
        for key in EXCLUDED:
            if r.get(key) or r.get(key + "_before_lsr"):
                raise LeftOut(key)
        if r.get("passive_estate_income"):
            raise LeftOut("estate_income")
        if r["PRCITSHP"] == 5:
            raise LeftOut("not a citizen")
        if r["A_EXPRRP"] == 11:
            raise LeftOut("foster child")
        status = r.get("A_MARITL", 7)
        if status == 2 or any(
            r.get(k) == 1
            for k in (
                "is_on_active_duty",
                "is_active_duty",
                "is_in_armed_forces",
                "active_duty",
                "PEAFNOW",
                "is_military",
            )
        ):
            raise LeftOut("military")
        if status in (3, 6) or (status == 1 and r.get("A_SPOUSE") not in lines):
            raise LeftOut("apart")
        if r.get("A_SPOUSE", 0) > 0:
            if r["A_SPOUSE"] not in lines:
                raise LeftOut("apart")
            married.add(tuple(sorted((p, lines[r["A_SPOUSE"]]))))
        for key in ("parent_1_id", "parent_2_id"):
            if _id(r.get(key)) in people and _id(r.get(key)) != p:
                parents.append((_id(r[key]), p))
        tax = r["person_tax_unit_id"]
        groups[tax].append(p)
        if r["tax_unit_role_input"] == "HEAD":
            heads[tax] = p
    taxes = {r["tax_unit_id"]: r for r in rows["tax_unit"]}
    if (
        taxes.keys() != groups.keys()
        or heads.keys() != groups.keys()
        or len(taxes) != len(rows["tax_unit"])
    ):
        raise LeftOut("tax units")
    for tax, members in groups.items():
        for p in members:
            if people[p]["tax_unit_role_input"] == "DEPENDENT":
                claims.append((p, heads[tax]))
    if len({filer for _, filer in claims}) > 1:
        raise LeftOut("multiple claimants")
    h = Household(
        _id(home["household_id"]),
        STATE[_id(home["state_fips"]).zfill(2)],
        2026,
        tuple(people),
        parent_of=parents,
        married_to=married,
        dependent_of=claims,
    )
    if set(units(h, "tax_unit")) != set(map(tuple, groups.values())):
        raise LeftOut("tax units")
    for members in groups.values():
        adults = [p for p in members if p not in dict(claims)]
        if [people[p]["tax_unit_role_input"] for p in adults] != ["HEAD", "SPOUSE"][
            : len(adults)
        ]:
            raise LeftOut("tax units")
    return h, people, {tuple(groups[t]): row for t, row in taxes.items()}


def _money(value):
    return int(Decimal(str(value)).to_integral_value(rounding=ROUND_HALF_UP))


def _observed(value, column):
    return Fact(value, "observed", column)


def _assume(value, rule):
    return Fact(value, "assumed", rule)


ALIASES = (
    {
        k: k + "_before_lsr"
        for k in (work.PAY, work.HOURS, investment.OWN, investment.SERVICE)
    }
    | {investment.LONG: investment.LONG + "_before_response"}
    | {k: k + "_desired" for k in (*retirement.PLAN, *retirement.IRA)}
)


# What comes with hours of work, so it can't become zero alone.
EARNED = (
    work.PAY,
    investment.OWN,
    investment.SERVICE,
    investment.PARTNER,
    investment.COMPANY,
)


INCOME = (
    *EARNED,
    work.BENEFIT,
    work.INJURY,
    retirement.RETIRE,
    retirement.DISABILITY,
    retirement.SURVIVOR,
    retirement.DEPENDENT,
    "taxable_private_pension_income",
    "tax_exempt_private_pension_income",
    *retirement.OUT,
    "disability_benefits",
    "survivor_benefits",
    retirement.VA,
    "child_support_received",
    "alimony_income",
    investment.INTEREST,
    "tax_exempt_interest_income",
    "qualified_dividend_income",
    investment.OTHER,
    investment.RENT,
)
RARE = {
    "tanf": (range(18), 0, 0.6),
    "chip": (range(19), 1.3, 4),
    "head_start": (range(3, 6), 0, 1.3),
    "reduced_price_school_meals": (range(5, 19), 1.3, 1.85),
    # Here the person's own income counts, and the home's only in part.
    "ssi": (range(130), 0, math.inf),
}


def _income(people):
    return sum(
        max(0, r.get(ALIASES.get(k, k), r.get(k, 0))) for r in people for k in INCOME
    )


def _may_get(q, row):
    if q == "chip":
        return all(row.get(k) != 1 for k in ("NOW_GRP", "NOW_OWNGRP", *BOUGHT))
    if q == "ssi":
        # The same signs as in _disability.
        signs = "meets_ssi_disability_criteria", "is_blind", "SSI_VAL"
        signs = *signs, "social_security_disability", "disability_benefits"
        unable = any(row.get(k) for k in signs)
        # About the full benefit for one person.
        return (row["age"] >= 65 or unable) and _income([row]) < 12_000
    return True


def possible(rows):
    people = rows["person"]
    # HHS, January 2026. One guideline for all states for this first look.
    ratio = _income(people) / (15_960 + 5_680 * (len(people) - 1))
    return {
        q
        for q, (ages, low, high) in RARE.items()
        if low <= ratio < high
        and any(r.get("age") in ages and _may_get(q, r) for r in people)
    }


def _worth(value):
    """An imputed amount in dollars. The file's imputation leaves crumbs, such as $1
    put into an IRA, and below $50 they count as none."""
    amount = _money(value)
    return 0 if abs(amount) < 50 else amount


class _Facts(dict):
    """One unit's facts, with convenient access to the underlying values."""

    def __init__(self, entity, row):
        super().__init__()
        for spec in FACTS:
            if spec.entity != entity:
                continue
            k = spec.name
            col = ALIASES.get(k, k)
            if col not in row:
                col = k
            if col not in row:
                if spec.kind != "text":
                    zero = {"bool": False, "enum": "none"}.get(spec.kind, 0)
                    self[k] = _assume(zero, "none reported")
                continue
            value = row[col]
            if spec.kind == "money":
                amount = _worth(value)
                if k in EARNED and _money(value) and not amount:
                    raise LeftOut("tiny earnings", k)
                rule = f"{col}, in dollars of 2026 and rounded"
                if k == VALUE:
                    rule = f"{col}, as the file has it and rounded"
                self[k] = Fact(amount, "imputed", rule)
                continue
            elif spec.kind in ("year", "count"):
                value = int(value)
            elif spec.kind == "bool":
                value = bool(value)
            elif k in ("zip_code", "place_fips", "county_fips") and value != "none":
                value = _id(value).zfill(5) if value != "" else "none"
            self[k] = _observed(value, col)

    def __call__(self, key):
        return self[key].value

    def omit(self, keys):
        for k in keys:
            self.pop(k, None)


def _family(f, r, head, a, rng):
    age = f("age")
    code = r["A_EXPRRP"]
    relation = {
        1: "self",
        2: "self",
        3: "spouse",
        4: "spouse",
        5: "child",
        7: "grandchild",
        8: "parent",
        9: "sibling",
        12: "unrelated",
        14: "unrelated",
    }
    if code == 10:
        gap = head["age"] - age
        kin = (
            "niece or nephew"
            if gap >= 15
            else "aunt or uncle"
            if gap <= -15
            else "cousin"
        )
        f["relation"] = _assume(kin, "other relative by age gap")
    elif code == 13:
        partner = (
            r.get("PECOHAB") == head["A_LINENO"] or head.get("PECOHAB") == r["A_LINENO"]
        )
        f["relation"] = _assume(
            "partner" if partner else "unrelated", "A_EXPRRP PECOHAB"
        )
    else:
        f["relation"] = _observed(relation[code], "A_EXPRRP")
    f.omit(family.YEARS)
    if r.get("A_MARITL") in (None, 0) and age < 15:
        f["marital_history"] = _assume("never married", "child")
    else:
        history = {1: "married", 4: "widowed", 5: "divorced", 7: "never married"}[
            r["A_MARITL"]
        ]
        f["marital_history"] = _observed(history, "A_MARITL")
        if history == "divorced":
            span = min(max(1, age - 19), a["history_years"]["divorce"])
            f["divorce_year"] = _assume(
                2026 - rng.randrange(span), "recent divorce since age 20"
            )
        if history == "widowed":
            span = min(max(1, age - 19), a["history_years"]["death"])
            year = 2026 - rng.randint(1, span)
            f["spouse_death_year"] = _assume(year, "recent widowhood")
    school = r.get("A_HSCOL")
    if age >= 15 and school == 2:
        if r.get("A_FTPT") == 1:
            f["schooling"] = _observed("college full time", "A_HSCOL A_FTPT")
        else:
            level = "less than" if rng.random() < a["less_than_half"] else "at least"
            f["schooling"] = _assume(f"college {level} half time", "part time split")
        for k in family.FLAGS:
            f[k] = _assume(
                age >= 23 if k == "finished_four_years_of_college" else True,
                "college by age",
            )
        f[family.PRIOR] = _assume(
            min(3, max(0, age - 18)), "years since 18 capped at three"
        )
    else:
        f.omit(family.COLLEGE)
        level = "none"
        # From 16, the survey says who has left school.
        if 5 <= age <= (17 if school is None else 15) or (age >= 15 and school == 1):
            stage = "elementary" if age < 15 else "high"
            kind = "private" if rng.random() < a["private"][stage] else "public"
            level = kind + (
                " elementary or middle school" if age < 15 else " high school"
            )
        f["schooling"] = _assume(level, "age and A_HSCOL with school sector draw")


def _earnings(f, r, a, rng):
    age, pay = f("age"), f(work.PAY)
    limits = a["retirement"]
    extra = (
        limits["enhanced"] if 60 <= age <= 63 else limits["catchup"] if age >= 50 else 0
    )
    plan = min(pay, limits["plan"] + extra)
    own = f(investment.OWN) + f(investment.SERVICE)
    ira = min(
        max(0, pay - f(retirement.PLAN[0])) + own * 9 // 10,
        limits["older_ira" if age >= 50 else "ira"],
    )
    for pair, left in ((retirement.PLAN, plan), (retirement.IRA, ira)):
        for k in pair:
            if f(k) > left:
                f[k] = _assume(
                    max(0, left), "desired contribution capped by age and pay"
                )
            left -= f(k)
    if any(f(k) for k in retirement.PLAN) and not f(retirement.ACTIVE):
        f[retirement.ACTIVE] = _assume(True, "contributes to workplace plan")
    if "PEAFEVER" in r:
        f[retirement.VETERAN] = _observed(r["PEAFEVER"] == 1, "PEAFEVER")
    if f(retirement.VA) and retirement.KIND not in r:
        kind = "disability" if f(retirement.VETERAN) else "survivor"
        f[retirement.KIND] = _assume(kind, "VA payment by veteran status")
    for k in (
        "survivor_benefits",
        "financial_assistance",
        "medical_supplies",
        "second_residence_mortgage_interest",
    ):
        f[k] = _assume(0, "excluded expense or benefit")
    f.omit(k for keys in work.CONDITIONAL.values() for k in keys)
    if f(work.TIPS):
        codes = {code: job for job, code in work.TIPPED.items()}
        if job := codes.get(r.get(work.CODE)):
            f[work.JOB] = _observed(job, work.CODE)
        else:
            job = rng.choice(tuple(work.TIPPED))
            f[work.JOB] = _assume(job, "tipped occupation draw")
    interest = a["federal_interest"]
    share = (
        interest["share"]
        if f(investment.INTEREST) and rng.random() < interest["chance"]
        else 0
    )
    f[investment.FEDERAL] = _assume(
        _money(f(investment.INTEREST) * share), "share of taxable interest"
    )
    if investment.WORKS not in r:
        jobs = sum(
            bool(f(k)) for k in (*work.OWNED, investment.OWN, investment.SERVICE)
        )
        jobs += pay > f(investment.SHAREHOLDER)
        eligible = any(f(k) for k in work.OWNED) and (
            f(work.HOURS) * f(work.WEEKS) > 500 * jobs
        )
        f[investment.WORKS] = _assume(
            bool(f(investment.EARNINGS)) or (eligible and rng.random() < a["works"]),
            "partnership earnings or participation above 500 hours per job",
        )
    f.omit(investment.TEXT)
    for k, sources in investment.TEXT.items():
        if any(f(s) for s in sources):
            if investment.PARTNER in sources and r.get("business_is_sstb"):
                raise LeftOut("check", "The text can't say what the partnership does.")
            word = rng.choice(investment.KINDS[k])
            f[k] = _assume(word, "activity by income type")


def _fit(f):
    """What the national file has and the record can't hold becomes zero, and the fact
    says so. Some of it is possible, but the text has no words for it: it gives a week
    the same hours all year, a sole trader no employees or equipment, one amount of
    wages and property to one business, and a teacher one kind of costs."""
    pay, hours, weeks = f(work.PAY), f(work.HOURS), f(work.WEEKS)
    owned = [
        bool(f(k)) for k in (investment.PARTNER, investment.COMPANY, investment.RENT)
    ]
    owned = sum(owned) == 1 and not f(investment.OWN)
    own = any(f(k) for k in work.SELF_EMPLOYED) or f(investment.WORKS)
    own = own or f(investment.SHAREHOLDER)
    teacher = f("age") >= 21 and hours >= 35 and weeks >= 36 and not f(work.TIPS)
    driver = work.JOB in f and f(work.JOB) == "taxi driver"
    exempt = driver or (teacher and f(work.SCHOOL))
    for key, fits in {
        work.EXTRA: pay and hours > 40 and not (exempt or own or f(work.TIPS)),
        work.TOOLS: pay and not (teacher and f(work.SCHOOL)),
        work.SCHOOL: pay and teacher,
        investment.WAGES: owned,
        investment.PROPERTY: owned,
        work.HOURS: pay or own,
        work.WEEKS: pay or own,
    }.items():
        if f(key) and not fits:
            f[key] = _assume(0, f"{f[key].source}, left out beside other facts")


def _holder(p, col, h, people, facts):
    """Who bought the plan of a person whom the survey has with a bought one: whoever
    pays, first the person and then a spouse or parent, or else the first adult.

    Only people of one tax return share a plan, or its price would have to be divided.
    What somebody on Medicare buys is for that person alone.
    """
    spouses = [x for pair in h.married_to if p in pair for x in pair if x != p]
    parents = [x for x, child in h.parent_of if child == p]
    (together,) = (group for group in units(h, "tax_unit") if p in group)

    def shares(x):
        other = any(people[x].get(k) == 1 for k in ("NOW_OWNGRP", "NOW_GRP"))
        medicare = premium.MEDICARE in facts[x]
        return x in together and people[x].get(col) == 1 and not (other or medicare)

    group = [p]
    if premium.MEDICARE not in facts[p]:
        group += [x for x in (*spouses, *parents) if shares(x)]
    if paying := [x for x in group if facts[x](premium.AFTER)]:
        return paying[0]
    adults = [x for x in group if facts[x]("age") >= 18]
    first = min(adults or [p], key=h.people.index)
    return p if first == p else _holder(first, col, h, people, facts)


def _disability(h, people, facts, a, rng):
    """Disability, the year after a birth, and who is on Medicare."""
    for p, r in people.items():
        f = facts[p]
        disability = f(retirement.DISABILITY)
        if f("age") < 65 and (
            disability or f("disability_benefits") or r.get("SSI_VAL")
        ):
            # What nobody expects to end also lasts the year that SSI asks for.
            for k in (health.PERMANENT, health.SSI):
                f[k] = _assume(True, "disability payments or SSI under 65")
        months = 0
        if disability:
            months = (
                rng.randint(24, 120)
                if rng.random() < a["long_disability"]
                else rng.randint(1, 12)
            )
            # Nobody is paid on a record of their own before 18.
            months = max(1, min(months, 12 * (f("age") - 19)))
        f[health.MONTHS] = _assume(months, "disability duration draw")
        if f("is_female") and any(
            p == parent and facts[c]("age") == 0 for parent, c in h.parent_of
        ):
            f["is_breastfeeding"] = _assume(
                rng.random() < a["breastfeeding"], "January birth in December"
            )
        if f("age") >= 65 or months >= 24:
            # Any amount but zero, which would say that the state pays it.
            f[premium.MEDICARE] = _assume(1, "pending engine estimate")


def _insurance(h, people, facts, deposits, a, rng):
    holders = {p for p, r in people.items() if r.get("NOW_OWNGRP") == 1}
    spouses = dict(h.married_to) | {b: a for a, b in h.married_to}
    for f in facts.values():
        f.omit(("plan_holder", premium.MEDICARE))
    _disability(h, people, facts, a, rng)
    claimed = {p for p, _ in h.dependent_of}
    for p, r in people.items():
        f = facts[p]
        relatives = [spouses.get(p), *(x for x, child in h.parent_of if child == p)]
        if p in holders:
            alone = any(f(k) for k in work.SELF_EMPLOYED) and not f(premium.EMPLOYER)
            f["coverage"] = _assume(
                "job" if f(work.PAY) else "business" if alone else "former",
                "NOW_OWNGRP and the kind of work",
            )
        elif r.get("NOW_GRP") == 1:
            holder = next((x for x in relatives if x in holders), None)
            f["coverage"] = _assume(
                "member" if holder else "outside", "group plan by family links"
            )
            if holder:
                f["plan_holder"] = _assume(
                    holder, "spouse then parent with own group plan"
                )
        elif col := next((c for c in BOUGHT if r.get(c) == 1), None):
            holder = _holder(p, col, h, people, facts)
            if holder == p:
                medicare = premium.MEDICARE in f
                if f("age") < 18 or p in claimed or (medicare and col == "NOW_MRK"):
                    raise LeftOut("plan that can't be")
                f["coverage"] = _observed(BOUGHT[col], col)
            else:
                f["coverage"] = _assume("member", f"{col} by family links")
                f["plan_holder"] = _assume(holder, "spouse then parent who pays")
        for col, kind in zip(
            ("NOW_CHAMPVA", "NOW_MIL", "NOW_VACARE", "NOW_IHSFLG", "NOW_OTHMT"),
            ("champva", "tricare", "va", "indian_health_service", "other_means_tested"),
            strict=True,
        ):
            if r.get(col) == 1:
                f["other_coverage"] = _observed(kind, col)
                break
        if r.get("NOW_IHSFLG") == 1:
            f["is_tribal_member"] = _assume(True, "Indian Health Service")
    members = {f("plan_holder") for f in facts.values() if "plan_holder" in f}
    for group in units(h, "tax_unit"):
        for p in group:
            holder = facts[p]("plan_holder") if "plan_holder" in facts[p] else p
            if facts[holder]("coverage") == "business" and holder not in group:
                # The owner's return would deduct the premium of somebody else's.
                raise LeftOut("plan that can't be")
    for f in facts.values():
        if f("coverage") in (*BOUGHT.values(), "business") and not f(premium.AFTER):
            f[premium.AFTER] = _assume(1, "pending engine estimate")
    spouses = {x: y for pair in h.married_to for x, y in (pair, pair[::-1])}
    for p, f in facts.items():
        extra = a["savings"]["extra"] if f("age") >= 55 else 0
        limit = a["savings"]["family" if p in members else "self"] + extra
        if p in spouses and members & {p, spouses[p]}:
            # Spouses share the limit if either's plan covers a family.
            other = facts[spouses[p]]
            left = a["savings"]["family"] + extra
            left -= sum(
                other(k) for k in (health.DEPOSITS, health.PAYROLL) if k in other
            )
            limit = max(0, min(limit, left))
        free = premium.MEDICARE not in f and f("other_coverage") == "none"
        if free and deposits.get(p) and f("coverage") in premium.PLANS:
            f[health.PLAN] = _assume(True, "health savings on the tax return")
            f[health.DEPOSITS] = _assume(
                min(deposits[p], limit), "the return's health savings up to the limit"
            )
        if f("coverage") != "job":
            continue
        cost = f(premium.AFTER) + f(premium.BEFORE)
        if cost:
            before = rng.random() < a["pretax"]
            f[premium.BEFORE] = _assume(cost if before else 0, "job premium split")
            f[premium.AFTER] = _assume(0 if before else cost, "job premium split")
        if not f(health.PLAN) and f[health.PLAN].kind == "assumed":
            f[health.PLAN] = _assume(
                rng.random() < a["high_deductible"], "job plan draw"
            )
        if f(health.PLAN):
            if free and rng.random() < a["saves"]:
                left = min(
                    limit - f(health.DEPOSITS),
                    f(work.PAY) - sum(f(k) for k in work.TAKEN if k != health.PAYROLL),
                )
                if left > 0:
                    f[health.PAYROLL] = _assume(
                        rng.randint(1, left), "within HSA limit and pay"
                    )


def _home_and_loan(h, first, people, taxes, local, a, rng):
    """The value of an owned home, and its mortgage where the survey has one. The
    national file has property tax and mortgages of people who itemize only."""
    balance, year, interest = housing.LOANS["main"]
    rate = local("property_rate")
    for f in people.values():
        if f(housing.TAX):
            f[housing.VALUE] = _assume(
                _money(f(housing.TAX) / rate), "tax divided by state rate"
            )
    owner = people[h.people[0]]
    if not any(f(housing.VALUE) for f in people.values()):
        low, high = local("home_value")
        value = round(rng.uniform(low, high), -3)
        owner[housing.VALUE] = _assume(_money(value), "between the state's quartiles")
        owner[housing.TAX] = _assume(_money(value * rate), "value times state rate")
    # SPM_TENMORTSTATUS 1 is an owner with a mortgage, and 2 one without.
    if first.get("SPM_TENMORTSTATUS") == 2:
        for group, keys in ((people, (interest,)), (taxes, (balance, year))):
            for f in group.values():
                for key in keys:
                    if f(key):
                        f[key] = _assume(0, "no mortgage in SPM_TENMORTSTATUS")
    if first.get("SPM_TENMORTSTATUS") == 1 and not any(
        t(balance) for t in taxes.values()
    ):
        value = sum(f(housing.VALUE) for f in people.values())
        loan = _money(round(value * rng.uniform(*a["loan_share"]), -3))
        years = [
            (start, percent)
            for start, percent in a["mortgage_rates"].items()
            if owner("age") - (h.year - int(start)) >= 18
        ]
        if not years:
            raise LeftOut("too young for a mortgage")
        start, percent = rng.choice(years)
        t = next(t for members, t in taxes.items() if h.people[0] in members)
        rule = "mortgage in SPM_TENMORTSTATUS"
        t[balance] = _assume(loan, f"{rule}, share of the value")
        t[year] = _assume(int(start), f"{rule}, year draw")
        owner[interest] = _assume(
            _money(loan * percent), f"{rule}, average rate of the year"
        )


def _housing(h, row, spm, first, home, bills, people, taxes, a, rng):
    def local(key):
        table = a[key]
        return table[h.state] if h.state in table else table["default"]

    balance, year, interest = housing.LOANS["main"]
    owned = row["H_TENURE"] == 1
    if owned:
        _home_and_loan(h, first, people, taxes, local, a, rng)
    else:
        for group, keys in (
            (people, (housing.TAX, interest)),
            (taxes, (balance, year)),
        ):
            for f in group.values():
                for key in keys:
                    if f(key):
                        f[key] = _assume(0, "ruled out by tenure")
    payment = 0
    for members, t in taxes.items():
        for key in housing.LOANS["second"][:2]:
            t[key] = _assume(0, "the national file has no second mortgage")
        if t(balance):
            # Infer a monthly rate from annual interest and outstanding principal.
            months = 12 * (a["mortgage_years"] - (h.year - t(year)))
            if months <= 0:
                raise LeftOut("invalid rows", "Mortgage term expired.")
            rate = sum(people[p](interest) for p in members) / t(balance) / 12
            if rate:
                payment += t(balance) * rate * 12 / (1 - (1 + rate) ** -months)
    bills[housing.PAY] = _assume(_money(payment), "amortize remaining mortgage term")
    tenure = {
        1: "OWNED_WITH_MORTGAGE"
        if any(t(balance) for t in taxes.values())
        else "OWNED_OUTRIGHT",
        2: "RENTED",
        3: "NONE",
    }[row["H_TENURE"]]
    home["tenure"] = _assume(tenure, "H_TENURE first_home_mortgage_balance")
    if tenure == "RENTED" and spm.get("receives_housing_assistance"):
        rent = sum(f(housing.RENT) for f in people.values())
        bills[housing.HELP] = _assume(
            min(rent, _worth(first.get("SPM_CAPHOUSESUB", 0))),
            "SPM_CAPHOUSESUB up to the rent",
        )
    included = tenure == "RENTED" and rng.random() < a["included"]
    home["utilities_in_rent"] = _assume(included, "renter draw")

    def cost(key, *kind):
        """An amount from the bracket of a home in the state."""
        table = local(key)
        for k in kind:
            table = table[k]
        low, high = rng.choices(a["brackets"][key], weights=table)[0]
        return rng.randint(low, high)

    fuels = local("heating")
    fuel = rng.choices(list(fuels), weights=list(fuels.values()))[0]
    bills["heating_type"] = _assume(fuel, "state fuel mix")
    bills[housing.COOL] = _assume(
        not included and rng.random() < local("cooling"), "state cooling share"
    )
    other = {
        "FUEL_OIL": "fuel_oil_expense",
        "KEROSENE": "fuel_oil_expense",
        "PROPANE": "bottled_gas_expense",
        "WOOD": "wood_expense",
        "COAL": "coal_expense",
        "OTHER": "other_heating_fuel_expense",
    }
    amounts = dict.fromkeys(housing.BILLS, 0) | {"phone_expense": a["phone"]}
    if not included:
        water = cost("water_and_sewer")
        amounts |= {
            housing.POWER: 12 * cost("electricity"),
            "water_expense": water // 2,
            "sewage_expense": water - water // 2,
            "trash_expense": a["trash"],
        }
        if fuel == "NATURAL_GAS":
            amounts[housing.GAS] = 12 * cost("gas")
        elif fuel in other:
            amounts[other[fuel]] = cost("other_fuel")
    if owned:
        amounts[housing.INSURANCE] = cost("insurance", tenure)
    for k, amount in amounts.items():
        bills[k] = _assume(amount, "bracket of a home in the state")


def _assets(home, people, a):
    for asset, sources in PAYS.items():
        for f in people.values():
            target = home if asset in home else f
            if target(asset) and target[asset].kind == "imputed":
                continue
            income = sum(abs(f(k)) for k in sources)
            if investment.INTEREST in sources:
                income -= f(investment.FEDERAL)
            if income:
                amount = max(1, _money(income / a["asset_yields"][asset]))
                target[asset] = _assume(
                    target(asset) + amount, "income divided by asset yield"
                )


def _estimate(table, h, members):
    if callable(table):
        try:
            return float(table(h, members))
        except (OSError, MemoryError):
            raise
        except Exception as error:
            raise RuntimeError("Engine estimate failed") from error
    for key in ((h.id, members), h.id, h.state, "default"):
        if key in table:
            return float(table[key])
    raise RuntimeError("Missing estimate")


def _record(rows, a, rng):
    h, people, returns = _links(rows, a)
    home = _Facts("household", rows["household"])
    home["zip_code"] = _assume(home("zip_code"), "ZIP code area of the census tract")
    spm = rows["spm_unit"][0]
    bills = _Facts("spm_unit", spm)
    taxes = {m: _Facts("tax_unit", row) for m, row in returns.items()}
    facts = {p: _Facts("person", row) for p, row in people.items()}
    loan = {
        key: _worth(rows["household"].get(key, 0))
        for key in ("auto_loan_balance", "auto_loan_interest")
    }
    for key, amount in loan.items():
        facts[h.people[0]][key] = _assume(
            amount if home("household_vehicles_owned") and all(loan.values()) else 0,
            "the home's loan as the first person's",
        )
    children = [p for p, _ in h.dependent_of if facts[p]("age") < 13]
    care = "spm_unit_pre_subsidy_childcare_expenses"
    # The text says that the care let the adults work.
    works = any(
        f("age") >= 18 and any(f(k) for k in (work.PAY, *work.SELF_EMPLOYED))
        for f in facts.values()
    )
    cost = _worth(spm.get(care, 0)) if works else 0
    share, extra = divmod(cost, len(children) or 1)
    for p, f in facts.items():
        _family(f, people[p], people[h.people[0]], a, rng)
        _earnings(f, people[p], a, rng)
        _fit(f)
        if care in spm:
            amount = share + (children.index(p) < extra) if p in children else 0
            f[family.CARE] = _assume(
                amount, "split SPM childcare among claimed children under 13"
            )
        if owed := f("auto_loan_balance"):
            # A new car is worth what somebody owes on it, and all have the same value.
            each = home(VALUE) / max(home(COUNT), 1)
            new = rng.random() < a["new_car"] and each >= owed
            f["car_loan"] = _assume("new" if new else "used", "car age draw")
    deposits = {
        p: _worth(returns[m].get("health_savings_account_ald", 0))
        for m in returns
        for p in m
        if people[p]["tax_unit_role_input"] == "HEAD"
    }
    _insurance(h, people, facts, deposits, a, rng)
    first = people[h.people[0]]
    _housing(h, rows["household"], spm, first, home, bills, facts, taxes, a, rng)
    _assets(home, facts, a)
    groups = {
        "household": {(): home},
        "spm_unit": {h.people: bills},
        "person": {(p,): f for p, f in facts.items()},
        "tax_unit": taxes,
    }
    data = {
        (e, m, k): v
        for e, group in groups.items()
        for m, f in group.items()
        for k, v in f.items()
    }

    def checked():
        result = replace(h, facts=data)
        if errors := check(result):
            raise LeftOut("check", errors[0])
        return result

    draft = checked()
    for p, f in facts.items():
        if premium.MEDICARE in f:
            cost = _estimate(a[premium.MEDICARE], draft, (p,))
            data["person", (p,), premium.MEDICARE] = _assume(
                _money(cost), "Part B estimate"
            )
    for p, f in facts.items():
        if premium.AFTER in f and f[premium.AFTER].source == "pending engine estimate":
            covered = [
                x
                for x in facts
                if x == p or "plan_holder" in facts[x] and facts[x]("plan_holder") == p
            ]
            # Insurers charge for the three oldest children (45 CFR 147.102(c)(1)).
            covered.sort(key=lambda x: -facts[x]("age"))
            children = [x for x in covered if facts[x]("age") < 21]
            paid_for = [x for x in covered if x not in children[3:]]
            if premium.MEDICARE in f:
                price, source = a["medicare_supplement"], "average Medicare supplement"
            else:
                price = sum(_estimate(a["plan_price"], draft, (x,)) for x in paid_for)
                source = "price of the benchmark silver plan"
            if not price:
                raise LeftOut("plan without a price")
            # Not to the dollar, since one question asks about the benchmark plan.
            data["person", (p,), premium.AFTER] = _assume(
                _money(price * rng.uniform(*a["price_range"])),
                f"{source}, more or less",
            )
    draft = checked()
    estimates = {m: _estimate(a["state_income_tax"], draft, m) for m in taxes}
    paid = {}
    for m, estimate in estimates.items():
        if h.state in UNTAXED:
            paid[m] = 0
        elif estimate > 0:
            paid[m] = round(estimate * rng.uniform(*a["withholding"]) / 10) * 10
            if paid[m] == estimate:
                paid[m] += 10
        else:  # An employer can take out tax that comes back.
            pay = sum(facts[p](work.PAY) for p in m)
            paid[m] = round(pay * rng.uniform(*a["withheld_untaxed"]) / 10) * 10
    if any(paid.values()) and sum(paid.values()) == sum(estimates.values()):
        m = next(iter(paid))
        paid[m] += 20 if paid[m] + 10 == estimates[m] else 10
    for m, amount in paid.items():
        data["tax_unit", m, work.TAX] = _assume(
            amount, "share of the tax or of untaxed pay, rounded to ten, no ties"
        )
    return checked()


def record(rows, assumed, rng):
    """Estimates are tables or functions taking a draft home and unit members."""
    try:
        return _record(rows, assumed, rng)
    except LeftOut:
        raise
    except (LookupError, ValueError, ArithmeticError, TypeError) as error:
        raise LeftOut("invalid rows") from error


def names(h, rng):
    pools = {
        True: (
            "Alice Anna Beth Clara Dana Diane Ella Emma Helen Irene Iris Jane Julia "
            "Karen Laura Linda Lucy Maria Maya Nina Nora Paula Rosa Ruth Sara Tara Vera"
        ).split(),
        False: (
            "Adam Alan Ben Carl Daniel David Eric George Henry Hugo Ivan James Kevin "
            "Leo Lewis Luis Martin Noah Omar Oscar Paul Peter Sam Simon Tom Victor"
        ).split(),
    }
    result = {}
    for p in h.people:
        pool = pools[h.facts["person", (p,), "is_female"].value]
        result[p] = pool.pop(rng.randrange(len(pool)))
    return result


def choose(answers, floors, size, states, rng, extra=frozenset()):
    """Map home ID to state and question values. Return selected IDs.

    One pass through the shuffled homes takes whatever helps a floor. If that isn't
    enough, homes change places one by one: one with something that is short comes in,
    and the one that is missed least goes. What is left over fills up in random order.
    Extras only come in where the search finds no set without them.
    """
    if extra:
        others = {i: row for i, row in answers.items() if i not in extra}
        with suppress(ValueError):
            return choose(others, floors, size, states, rng)
    pool = sorted(answers)
    rng.shuffle(pool)
    pool.sort(key=extra.__contains__)
    if size < 0 or len(pool) < size:
        raise ValueError(f"size short by {abs(len(pool) - size)}")
    floors = {q: n for q, n in floors.items() if n > 0}
    hits = {i: frozenset(q for q in floors if answers[i].get(q)) for i in pool}
    state = {i: answers[i]["state"] for i in pool}
    there = Counter(q for i in pool for q in hits[i])
    gaps = {q: n - min(size, there[q]) for q, n in floors.items()}
    gaps["states"] = states - min(size, len(set(state.values())))
    gap = max(gaps, key=gaps.get)
    if gaps[gap] > 0:
        raise ValueError(f"{gap} short by {gaps[gap]}")

    def finish(result):
        # A later home can cover a gap that an earlier extra filled, and so can one
        # that takes an extra's place here. So go on until nothing changes.
        if not extra:
            return result
        before = list(result)
        used = set(result)
        unused = [i for i in pool if i not in extra and i not in used]
        for j, i in enumerate(result):
            if i not in extra or not unused:
                continue
            rest = result[:j] + result[j + 1 :]
            counts = Counter(q for k in rest for q in hits[k])
            gaps = {q for q in hits[i] if counts[q] < floors[q]}
            seen = {state[k] for k in rest}
            for k in unused:
                if gaps <= hits[k] and len(seen | {state[k]}) >= states:
                    result[j] = k
                    unused.remove(k)
                    break
        return result if result == before else finish(result)

    # A large national pool usually meets every floor in one pass.
    need = Counter(floors)
    seen, picked = set(), []
    for i in pool:
        if len(picked) == size or (not need and len(seen) >= states):
            break
        if hits[i].isdisjoint(need) and (len(seen) >= states or state[i] in seen):
            continue
        picked.append(i)
        seen.add(state[i])
        for q in hits[i] & need.keys():
            need[q] -= 1
            if not need[q]:
                del need[q]
    if not need and len(seen) >= states:
        used = set(picked)
        return finish(picked + [i for i in pool if i not in used][: size - len(picked)])

    for step in range(STEPS):
        if step % 1_000 == 0:  # A new order.
            rng.shuffle(pool)
            pool.sort(key=extra.__contains__)
            result, others = pool[:size], pool[size:]
            counts = Counter(q for i in result for q in hits[i])
            homes = Counter(state[i] for i in result)
        short = [q for q, n in floors.items() if counts[q] < n]
        if short:
            q = rng.choice(short)
            helps = [i for i in others if q in hits[i]]
        elif len(homes) < states:
            helps = [i for i in others if state[i] not in homes]
        else:
            return finish(result)
        # Extras only where no other home helps, and if that leads nowhere, like all.
        last = extra if step < STEPS / 2 else ()
        new = rng.choice([i for i in helps if i not in last] or helps)

        def missed(i):
            alone = homes[state[i]] == 1 and state[i] != state[new]
            lost = sum(counts[q] + (q in hits[new]) <= floors[q] for q in hits[i])
            return lost + (alone and len(homes) <= states), i not in last, rng.random()

        old = min(result, key=missed)
        result[result.index(old)] = new
        others[others.index(new)] = old
        counts.update(hits[new])
        counts.subtract(hits[old])
        homes.update([state[new]])
        homes -= Counter([state[old]])
    raise ValueError("No set found that meets every floor. Use a larger pool.")
