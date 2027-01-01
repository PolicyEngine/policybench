"""Family members and relationships."""

import re

from us import states

from .census_places_v2 import counties as census_counties
from .census_places_v2 import names as census_names
from .fact_spec_v2 import (
    FactSpec,
    Key,
    Settled,
    Value,
    missing,
    person_facts,
    some,
    unit_facts,
    units,
)

CARE = "pre_subsidy_childcare_expenses"
# Ohio's cash aid counts what a family paid only under this name.
OHIO_CARE = "oh_owf_verified_private_child_care"
PRIOR = "american_opportunity_credit_claimed_prior_years"
YEARS = {"divorce_year": "divorced", "spouse_death_year": "widowed"}
LOCATION = ("county_fips", "place_fips", "zip_code")
SCHOOLS = (
    "none",
    "public elementary or middle school",
    "private elementary or middle school",
    "public high school",
    "private high school",
    "college full time",
    "college at least half time",
    "college less than half time",
)
RELATIONS = (
    "self",
    "spouse",
    "partner",
    "child",
    "stepchild",
    "parent",
    "grandparent",
    "grandchild",
    "sibling",
    "niece or nephew",
    "aunt or uncle",
    "cousin",
    "unrelated",
)
PAYMENTS = {
    CARE: "Care for {} cost ${:,} so the adults could work.",
    "child_support_expense": "{} paid ${:,} in court-ordered child support.",
    "child_support_received": "{} received ${:,} in court-ordered child support.",
    "alimony_expense": "{} paid ${:,} in alimony.",
    "alimony_income": "{} received ${:,} in alimony.",
    "qualified_tuition_expenses": "{}'s tuition and required fees cost ${:,}.",
    "educational_assistance": "{} received ${:,} in scholarships and grants.",
}
FLAGS = {
    "pursues_degree": (
        "{} is working toward a degree.",
        "is_pursuing_credential_for_american_opportunity_credit",
    ),
    "college_takes_federal_aid": (
        "{}'s college accepts federal student aid.",
        "attends_eligible_educational_institution_for_american_opportunity_credit",
        "attends_eligible_educational_institution_for_lifetime_learning_credit",
    ),
    "got_form_1098_t": (
        "{} received Form 1098-T with the college's tax number.",
        "has_american_opportunity_credit_1098_t_or_exception",
        "has_american_opportunity_credit_institution_ein",
        "has_lifetime_learning_credit_1098_t_or_exception",
    ),
    "finished_four_years_of_college": (
        "{} finished four years of college before this year.",
        "has_completed_first_four_years_of_postsecondary_education",
    ),
}
COLLEGE = (*FLAGS, PRIOR, "qualified_tuition_expenses", "educational_assistance")
FACTS = (
    FactSpec("relation", "person", "enum", "relationship", "year", choices=RELATIONS),
    FactSpec("age", "person", "count", "years", "year", 0),
    FactSpec("is_female", "person", "bool", "yes/no", "year"),
    FactSpec(
        "marital_history",
        "person",
        "enum",
        "history",
        "year",
        choices=("never married", "married", *YEARS.values()),
    ),
    *(FactSpec(k, "person", "year", "year", "year", 1) for k in YEARS),
    FactSpec("schooling", "person", "enum", "school", "year", choices=SCHOOLS),
    *(FactSpec(k, "person", "bool", "yes/no", "year") for k in FLAGS),
    FactSpec(PRIOR, "person", "count", "years", "year", 0, 4),
    *(FactSpec(k, "person", "money", "USD", "year", 0) for k in PAYMENTS),
    *(FactSpec(k, "household", "text", "location", "year") for k in LOCATION),
)


def _all(**values):
    return {("person", k): v for k, v in values.items()}


ALWAYS = (
    Settled(
        "Everybody named here lives in the home for all of 2026, and nobody else does.",
        _all(
            lived_with_tax_filer_all_year=True,
            lives_with_claiming_taxpayer=True,
            eitc_child_lived_with_taxpayer_more_than_half_year=True,
            is_separated=False,
            is_separated_under_decree=False,
        )
        | {("tax_unit", "eitc_spouses_lived_apart_last_six_months"): False},
    ),
    Settled(
        "Everybody in the home shares its food, and meals are cooked for all.",
        about=lambda h: len(h.people) > 1,
    ),
    Settled(
        "The home has a kitchen in which the people who live there can cook and store "
        "food.",
        {("household", "living_arrangements_allow_for_food_preparation"): True},
    ),
    # Where that alone would give the baby Medicaid, `newborn` in known_faults_v2 leaves
    # the home out.
    Settled(
        "When a baby here was born, its mother had Medicaid if she qualified for it.",
        {("person", "mother_had_medicaid_at_birth"): False},
        lambda h: any(f["age"] == 0 for f in person_facts(h).values()),
    ),
    # Indiana gives twice the amount for the first year that anybody can claim a child.
    Settled(
        "Everybody born before 2026 lived in this home for all of 2025 too, and was "
        "already related to the others in the same way.",
        {("person", "in_is_first_year_child_other_reason"): False},
        lambda h: (
            h.state == "IN" and any(0 < f["age"] < 24 for f in person_facts(h).values())
        ),
    ),
    Settled("Nobody's age, health or schooling changes during 2026."),
    Settled(
        "Every school serves breakfast and lunch under the federal school meal "
        "programs, and joins any program of its state for free meals. None has chosen "
        "the federal option to serve free meals to all its pupils.",
        about=lambda h: any(
            "school" in f.get("schooling", "") for f in person_facts(h).values()
        ),
    ),
    Settled(
        "Where a program asks whether a high school student of 18 will finish before "
        "turning 19, the answer is yes.",
        _all(
            **{
                f"{program}_before_19": True
                for program in (
                    "co_tanf_expected_to_finish_school",
                    "ia_fip_expects_to_complete_school",
                    "mo_tanf_expected_to_complete_secondary_school",
                    "nd_tanf_expected_to_finish_school",
                    "ri_works_expects_to_finish_secondary_school",
                    "wi_cts_graduates",
                )
            }
        ),
        lambda h: any(
            f.get("age") == 18 and f.get("schooling", "").endswith("high school")
            for f in person_facts(h).values()
        ),
    ),
    Settled(
        "Everybody is a citizen of the United States and has a Social Security number "
        "that is valid for work.",
        _all(
            immigration_status="CITIZEN",
            ssn_card_type="CITIZEN",
            has_tin=True,
        )
        | {
            ("tax_unit", f"is_nonresident_alien_for_{credit}_credit"): False
            for credit in ("american_opportunity", "lifetime_learning")
        },
    ),
    Settled(
        "Whoever claims a person as a dependent pays more than half of that person's "
        "living costs and of the cost of the home.",
        _all(is_claimed_under_multiple_support_agreement=False),
        lambda h: bool(h.dependent_of),
    ),
    Settled(
        "Nobody outside the home could claim anybody in it as a dependent.",
        _all(
            claimed_as_dependent_on_another_return=False,
            claimable_as_dependent_on_another_return=False,
        ),
    ),
    Settled(
        "Paid child care is at a licensed center, and nobody helps to pay for it.",
        _all(
            childcare_provider_type_group="DCC_SACC",
            dependent_care_employer_benefits=0.0,
            dependent_care_employer_benefits_forfeited_or_carried_forward=0.0,
        )
        | {
            ("spm_unit", "child_care_subsidies"): 0.0,
            # What a provider in Colorado's program may not charge, and the engine
            # takes it off every bill.
            ("spm_unit", "regular_child_care_charges_providers_absorb"): 0.0,
        },
        some(CARE),
    ),
    Settled(
        "",
        _all(
            is_in_foster_care=False,
            was_in_foster_care=False,
            is_in_foster_care_group_home=False,
            is_homeless_child=False,
            is_enrolled_in_head_start=False,
            has_felony_drug_conviction=False,
            pre_subsidy_care_expenses=0.0,
            qualified_adoption_assistance_expense=0.0,
        )
        | {("household", "is_homeless"): False},
    ),
)
PERSON = (
    "age",
    "monthly_age",
    "birth_year",
    "head_start_age_at_public_school_cutoff",
    "is_female",
    "person_id",
    "parent_1_id",
    "parent_2_id",
    "own_children_in_household",
    "is_household_head",
    "is_unmarried_partner_of_household_head",
    "is_related_to_head_or_spouse",
    "is_tafdc_related_to_head_or_spouse",
    "is_parent_of_filer_or_spouse",
    "is_grandparent_of_filer_or_spouse",
    "parent_provides_over_half_of_support",
    "share_of_care_and_support_costs_paid_by_tax_filer",
    "divorce_year",
    "is_surviving_spouse",
    "nd_tanf_ever_married",
    "wv_works_is_emancipated",
    "is_in_k12_school",
    "is_in_k12_nonpublic_school",
    "is_in_secondary_school",
    "is_full_time_college_student",
    "is_part_time_college_student",
    "is_enrolled_at_least_half_time_for_american_opportunity_credit",
    *(key for _, *keys in FLAGS.values() for key in keys),
    PRIOR,
    *PAYMENTS,
)
INPUTS = (
    *(("person", k) for k in PERSON),
    *(("household", k) for k in ("county_fips", "place_fips", "zip_code")),
    ("tax_unit", "tax_unit_childcare_expenses"),
    ("spm_unit", OHIO_CARE),
    ("tax_unit", "cohabitating_spouses"),
)


# Counties without a home outside of the Census Bureau's places, because a city or a
# joint government covers the whole county.
COVERED = (
    *("02020", "02110", "02220", "02230", "02275", "02282", "06075", "08014", "08031"),
    *("11001", "12031", "13021", "13053", "13059", "13101", "13215", "13239", "13245"),
    *("13307", "18097", "20071", "20209", "21067", "21111", "22071", "30023", "30093"),
    *("32510", "36005", "36047", "36061", "36081", "36085", "42101", "47037", "47127"),
    *("47169", "51013"),
)
OLDER = ("parent", "grandparent")
YOUNGER = ("child", "stepchild", "grandchild")


def _place(home):
    """The county's name and the place's. A place outside every city has none."""
    county, place = home["county_fips"], home["place_fips"]
    found = "" if place == "none" else census_names().get(county[:2] + place)
    return census_names().get(county), found


def problems(h) -> list[str]:
    optional = (*YEARS, *COLLEGE)
    errors = missing(h, [s for s in FACTS if s.name not in optional])
    home = unit_facts(h, "household")[()]
    if home.keys() >= set(LOCATION):
        code, inside = home["county_fips"], home["place_fips"]
        county, place = _place(home)
        five = re.compile("[0-9]{5}")
        lies_in = census_counties().get(code[:2] + inside, ())
        if (
            not five.fullmatch(code)
            or not county
            or code[:2] != getattr(states, h.state).fips
        ):
            errors.append(f"The home's county_fips isn't a county of {h.state}.")
        elif inside != "none" and not (five.fullmatch(inside) and place):
            errors.append("The home's place_fips has no name of its own.")
        elif inside != "none" and code[2:] not in lies_in:
            errors.append("The home's place_fips isn't in its county_fips.")
        # Baltimore and the independent cities of Virginia have the word in their name.
        elif inside == "none" and (county.endswith(" city") or code in COVERED):
            errors.append("The home's county_fips needs its city's place_fips.")
        if not re.fullmatch("[0-9]{5}", home["zip_code"]):
            errors.append("The home's zip_code isn't five digits.")
    # These states' TANF follows a baby's weeks or months, and the engine has one age
    # for the year.
    if h.state in ("MA", "WI") and any(
        row.get("age") == 0 for row in person_facts(h).values()
    ):
        errors.append(f"The home has a baby of age 0 in {h.state}.")
    # Massachusetts pays cash to whoever raises a child of no kin. The text rules out
    # cash aid that isn't asked about, but for people who are old or disabled.
    claimed = {child for child, _ in h.dependent_of}
    for p, row in person_facts(h).items():
        distant = row.get("relation") in ("unrelated", "partner", "cousin")
        if h.state == "MA" and p in claimed and distant and row.get("age", 0) < 18:
            errors.append(f"{p} is a child of no kin in MA.")
    head = h.people[0]
    ages = {p: row.get("age", 0) for p, row in person_facts(h).items()}
    for parent, child in h.parent_of:
        if ages[parent] <= ages[child]:
            errors.append(f"{parent} is too young for parent_of {child}.")
    if h.year != 2026:
        errors.append("The home needs year 2026.")
    spouses = dict(h.married_to) | {b: a for a, b in h.married_to}
    claims = dict(h.dependent_of)
    payers = set(claims.values())
    people = person_facts(h)
    for p, f in people.items():
        relation = f.get("relation")
        history = f.get("marital_history")
        school = f.get("schooling", "none")
        age = f.get("age", 0)
        if (relation in OLDER and age <= ages[head]) or (
            relation in YOUNGER and age >= ages[head]
        ):
            errors.append(f"{p}'s relation conflicts with age.")
        if age >= 18 and school.endswith("middle school"):
            errors.append(f"{p} is too old for {school}.")
        # Both programs have a rule for the month of the eighteenth birthday, which
        # the text doesn't give.
        works = any(
            f.get(key)
            for key in (
                "employment_income",
                "self_employment_income",
                "sstb_self_employment_income",
            )
        )
        if age == 18 and (
            (h.state == "RI" and not school.endswith("high school"))
            or (h.state == "MI" and works and "school" in school)
        ):
            errors.append(f"{p} is 18, which {h.state}'s TANF has a rule for.")
        if (p == head) != (relation == "self"):
            errors.append(f"{p} has the wrong relation to the first person.")
        if (relation == "spouse") != (spouses.get(p) == head):
            errors.append(f"{p}'s spouse relation conflicts with married_to.")
        if relation == "partner" and (p in spouses or head in spouses):
            errors.append(f"{p}'s partner relation conflicts with married_to.")
        if relation in ("child", "stepchild") and (head, p) not in h.parent_of:
            errors.append(f"{p}'s {relation} relation needs parent_of from {head}.")
        if relation == "parent" and (p, head) not in h.parent_of:
            errors.append(f"{p}'s parent relation needs parent_of to {head}.")
        if (head, p) in h.parent_of and relation not in ("child", "stepchild"):
            errors.append(f"{p}'s relation conflicts with parent_of from {head}.")
        if (p, head) in h.parent_of and relation != "parent":
            errors.append(f"{p}'s relation conflicts with parent_of to {head}.")
        if sum(child == p for _, child in h.parent_of) > 2:
            errors.append(f"{p} has more than two parent_of links.")
        if (p in spouses) != (history == "married"):
            errors.append(f"{p}'s marital_history conflicts with married_to.")
        for k, status in YEARS.items():
            if k in f and f[k] > h.year - (status == "widowed"):
                errors.append(f"{p}'s {k} is too late.")
            if (k in f) != (history == status):
                errors.append(f"{p}'s marital_history requires a change to {k}.")
        # The engine takes every young or disabled relative whom somebody claims for a
        # child in the federal sense. An aunt or uncle isn't one, and nor is somebody
        # who is older than the filer, unless disabled.
        disabled = f.get("is_permanently_and_totally_disabled")
        older = age >= people.get(claims.get(p), {}).get("age", 999)
        if p in claims and (
            (relation == "aunt or uncle" and (age < 24 or disabled))
            or (older and age < 24)
        ):
            errors.append(f"{p}'s relation or age conflicts with dependent_of.")
        # Her own child, whom she supports, can give a widow a surviving spouse's tax
        # return, also a grown one with too much income to be claimed. The engine can't
        # tell a grandchild from a child, and the text doesn't say who supports a child
        # whom nobody claims.
        kept = {child for child, filer in h.dependent_of if filer == p}
        own = {child for parent, child in h.parent_of if parent == p}
        if h.year - f.get("spouse_death_year", 0) in (1, 2) and (
            own - kept or (kept and not own)
        ):
            errors.append(f"{p}'s spouse_death_year conflicts with dependent_of.")
        if p in payers and payers - {p, spouses.get(p)}:
            errors.append(f"{p}'s dependent_of claims conflict over home costs.")
        filer = claims.get(p)
        payer = (filer, spouses.get(filer))
        if filer and head not in payer:
            if not any((a, p) in h.parent_of or (p, a) in h.parent_of for a in payer):
                errors.append(f"{p}'s dependent_of link needs parent_of with {filer}.")
        college = school.startswith("college")
        if (college and age < 16) or ("school" in school and not 5 <= age <= 20):
            errors.append(f"{p}'s schooling conflicts with age.")
        for k in COLLEGE:
            if (k in f) != college:
                errors.append(f"{p}'s schooling conflicts with {k}.")
        if f.get(CARE) and (p not in claims or age >= 13):
            errors.append(f"{p} must be a dependent under 13 for {CARE}.")
        for k in ("alimony_income", "alimony_expense"):
            if f.get(k) and history != "divorced":
                errors.append(f"{p} needs a divorce for {k}.")
    return errors


def sentences(h, names) -> list[str]:
    home = unit_facts(h, "household")[()]
    county, place = _place(home)
    first = h.people[0]
    head = names[first]
    state = getattr(states, h.state).name
    alone = county in (state, f"{place} city")
    area = state if alone else f"in {county}, {state}"
    code = f"with ZIP code {home['zip_code']}"
    # Many states have towns that the Census Bureau doesn't count as places.
    lines = [
        f"The home is in {place}, {area}, {code}."
        if place
        else f"The home is {area}, {code}, in none of the Census Bureau's places.",
        f"{head} runs the home.",
    ]
    people = person_facts(h)
    for p, f in people.items():
        name = names[p]
        age = f["age"]
        noun = (("boy", "girl"), ("man", "woman"))[age >= 18][f["is_female"]]
        if age:
            lines.append(f"{name} is a {noun} of {age}.")
        else:
            # The only baby that is under one in every month of the year.
            lines.append(f"{name} is a {noun} born on January 1, {h.year}.")
        relation = f["relation"]
        if relation == "unrelated":
            lines.append(f"{name} is unrelated to {head}.")
        elif relation not in ("self", "spouse"):
            words = relation.split(" or ")
            label = words[0] if f["is_female"] else words[-1]
            lines.append(f"{name} is {head}'s {label}.")
        history = f["marital_history"]
        if history == "never married":
            lines.append(f"{name} has never married.")
        elif history == "divorced":
            lines.append(f"{name} divorced in {f['divorce_year']}.")
        elif history == "widowed":
            lines.append(f"{name}'s spouse died in {f['spouse_death_year']}.")
        school = f["schooling"]
        if school != "none":
            if school == "college at least half time":
                school += " but less than full time"
            elif "school" in school:
                school += " full time"
            lines.append(f"{name} attends {school}.")
        for k, (words, *_) in FLAGS.items():
            if f.get(k):
                lines.append(words.format(name))
        if count := f.get(PRIOR):
            years = "one earlier year" if count == 1 else f"{count} earlier years"
            lines.append(
                f"The American opportunity credit was claimed for {name} in {years}."
            )
        for k, words in PAYMENTS.items():
            if amount := f.get(k):
                lines.append(words.format(name, amount))
    for a, b in h.married_to:
        lines.append(f"{names[a]} and {names[b]} are married.")
    for a, b in h.parent_of:
        if first in (a, b):
            continue
        lines.append(f"{names[a]} is a parent of {names[b]}.")
    for child, filer in h.dependent_of:
        lines.append(f"{names[filer]} claims {names[child]} as a dependent.")
    return lines


def engine_inputs(h) -> dict[Key, Value]:
    home = unit_facts(h, "household")[()]
    inputs = {
        ("household", (), k): "" if home[k] == "none" else home[k]
        for k in ("county_fips", "place_fips", "zip_code")
    }
    people = person_facts(h)
    ids = {p: i for i, p in enumerate(h.people, 1)}
    claims = dict(h.dependent_of)
    second = {b for _, b in h.married_to}
    for members in units(h, "tax_unit"):
        bill = sum(people[p][CARE] for p in members)
        inputs["tax_unit", members, "tax_unit_childcare_expenses"] = float(bill)
        inputs["tax_unit", members, "cohabitating_spouses"] = not second.isdisjoint(
            members
        )
    for members in units(h, "spm_unit"):
        bill = sum(people[p][CARE] for p in members)
        inputs["spm_unit", members, OHIO_CARE] = float(bill) / 12
    for p, f in people.items():
        parents = [a for a, b in h.parent_of if b == p]
        one, two = ([ids[a] for a in parents] + [0, 0])[:2]
        relation = f["relation"]
        ever = f["marital_history"] != "never married"
        school = f["schooling"]
        full = school == "college full time"
        part = school == "college at least half time"
        filer = claims.get(p)
        couple = next((pair for pair in h.married_to if filer in pair), (filer,))
        parent = any((p, a) in h.parent_of for a in couple)
        with_head = h.people[0] in couple
        linked = parent or not set(parents).isdisjoint(couple)
        kin = with_head and relation not in ("unrelated", "partner", "cousin")
        related = not filer or linked or kin
        half_time = full or part
        values = {
            # A baby born on January 1 is eleven months old in December.
            "age": float(f["age"]) or 11 / 12,
            "monthly_age": float(f["age"]) or 11 / 12,
            # From eleven months the engine would take the year before.
            "birth_year": h.year - f["age"],
            # Nobody's age changes, so it's the same when a school year starts.
            "head_start_age_at_public_school_cutoff": float(f["age"]),
            "is_female": f["is_female"],
            "person_id": ids[p],
            "parent_1_id": one,
            "parent_2_id": two,
            "own_children_in_household": sum(a == p for a, _ in h.parent_of),
            "is_household_head": p == h.people[0],
            "is_unmarried_partner_of_household_head": relation == "partner",
            "is_related_to_head_or_spouse": related,
            "is_tafdc_related_to_head_or_spouse": related
            or (with_head and relation == "cousin"),
            "is_parent_of_filer_or_spouse": parent,
            "is_grandparent_of_filer_or_spouse": with_head
            and relation == "grandparent",
            "parent_provides_over_half_of_support": filer in parents,
            # The federal, Arizona and Idaho readers only compare with one half.
            "share_of_care_and_support_costs_paid_by_tax_filer": 0.51 if filer else 0.0,
            "divorce_year": f.get("divorce_year", 0),
            "is_surviving_spouse": h.year - f.get("spouse_death_year", 0) in (1, 2),
            "nd_tanf_ever_married": ever,
            "wv_works_is_emancipated": ever,
            "is_in_k12_school": "school" in school,
            "is_in_k12_nonpublic_school": school.startswith("private"),
            "is_in_secondary_school": school.endswith("high school"),
            "is_full_time_college_student": full,
            "is_part_time_college_student": part,
            "is_enrolled_at_least_half_time_for_american_opportunity_credit": half_time,
            PRIOR: f.get(PRIOR, 0),
            **{key: f.get(k, False) for k, (_, *keys) in FLAGS.items() for key in keys},
            **{k: float(f.get(k, 0)) for k in PAYMENTS},
        }
        inputs.update({("person", (p,), k): v for k, v in values.items()})
    return inputs
