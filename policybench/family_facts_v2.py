"""Family members and relationships."""

from us import states

from .fact_spec_v2 import FactSpec, Key, Value, missing, person_facts, unit_facts, units

CARE = "pre_subsidy_childcare_expenses"
PRIOR = "american_opportunity_credit_claimed_prior_years"
YEARS = {"divorce_year": "divorced", "spouse_death_year": "widowed"}
LOCATION = ("county_fips", "county_name", "place_fips", "place_name", "zip_code")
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
    # For a baby under one, whose age is zero.
    FactSpec("months_old", "person", "count", "months", "year", 0, 11),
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
    (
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
    ("Everybody in the home shares its food, and meals are cooked for all.", {}),
    (
        "Each person's age, health and schooling are as given here in every month of "
        "2026.",
        {},
    ),
    (
        "Everybody was born in the United States and has a Social Security number "
        "that is valid for work.",
        _all(
            is_born_outside_us=False,
            immigration_status="CITIZEN",
            ssn_card_type="CITIZEN",
            has_tin=True,
        )
        | {
            ("tax_unit", f"is_nonresident_alien_for_{credit}_credit"): False
            for credit in ("american_opportunity", "lifetime_learning")
        },
    ),
    (
        "Whoever claims a person as a dependent pays more than half of that person's "
        "living costs and of the cost of the home.",
        _all(is_claimed_under_multiple_support_agreement=False),
    ),
    (
        "Nobody outside the home could claim anybody in it as a dependent.",
        _all(
            claimed_as_dependent_on_another_return=False,
            claimable_as_dependent_on_another_return=False,
        ),
    ),
    (
        "Nobody is or was in foster care, and the family has never been without "
        "a home.",
        _all(
            is_in_foster_care=False,
            was_in_foster_care=False,
            is_in_foster_care_group_home=False,
            is_homeless_child=False,
        )
        | {("household", "is_homeless"): False},
    ),
    (
        "Nobody has been convicted of a drug crime.",
        _all(has_felony_drug_conviction=False),
    ),
    (
        "Paid child care is at a licensed center, and nobody helps to pay for it.",
        _all(
            childcare_provider_type_group="DCC_SACC",
            dependent_care_employer_benefits=0.0,
            dependent_care_employer_benefits_forfeited_or_carried_forward=0.0,
        )
        | {("spm_unit", "child_care_subsidies"): 0.0},
    ),
    (
        "Nobody pays for the care of an adult, and nobody is adopting a child.",
        _all(pre_subsidy_care_expenses=0.0, qualified_adoption_assistance_expense=0.0),
    ),
    ("No child has attended Head Start so far.", _all(is_enrolled_in_head_start=False)),
)
PERSON = (
    "age",
    "monthly_age",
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
    ("tax_unit", "cohabitating_spouses"),
)


# Places and counties with a tax of their own, by the names that the text gives.
# Whoever draws the homes checks every other name and code against Census lists.
TAXED = {
    ("MO", "place", "38000"): "Kansas City",
    ("MO", "county", "29510"): "St. Louis",
    ("DE", "place", "77580"): "Wilmington",
    ("NY", "place", "84000"): "Yonkers",
    ("NY", "place", "51000"): "New York City",
    ("PA", "county", "42101"): "Philadelphia County",
}
NYC = ("36005", "36047", "36061", "36081", "36085")


def problems(h) -> list[str]:
    optional = (*YEARS, *COLLEGE, "months_old")
    errors = missing(h, [s for s in FACTS if s.name not in optional])
    home = unit_facts(h, "household")[()]
    for key in ("county_fips", "place_fips", "zip_code"):
        code = home.get(key)
        if code is None or (key == "place_fips" and code == "none"):
            continue
        if not (len(code) == 5 and code.isascii() and code.isdigit()):
            errors.append(f"The home needs five digits for {key}.")
        elif key == "county_fips" and code[:2] != getattr(states, h.state).fips:
            errors.append(f"The home's county_fips is outside {h.state}.")
    if (home.get("place_name") == "none") != (home.get("place_fips") == "none"):
        errors.append("The home's place_name and place_fips disagree.")
    for (state, kind, code), name in TAXED.items():
        coded = home.get(f"{kind}_fips") == code
        if h.state == state and coded != (home.get(f"{kind}_name") == name):
            errors.append(f"The home's {kind}_name and {kind}_fips disagree.")
    in_city = h.state == "NY" and home.get("place_fips") == "51000"
    if in_city != (home.get("county_fips") in NYC):
        errors.append("The home's county_fips and place_fips disagree.")
    head = h.people[0]
    if h.year != 2026:
        errors.append("The home needs year 2026.")
    spouses = dict(h.married_to) | {b: a for a, b in h.married_to}
    claims = dict(h.dependent_of)
    payers = set(claims.values())
    for p, f in person_facts(h).items():
        relation = f.get("relation")
        history = f.get("marital_history")
        school = f.get("schooling", "none")
        age = f.get("age", 0)
        if "age" in f and ("months_old" in f) != (age == 0):
            errors.append(f"{p}'s age conflicts with months_old.")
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
    place = home["place_name"]
    where = "outside any city or town" if place == "none" else f"in {place}"
    first = h.people[0]
    head = names[first]
    state = getattr(states, h.state).name
    county = home["county_name"]
    area = state if county == state else f"{county}, {state}"
    lines = [
        f"The home is {where}, in {area}, with ZIP code {home['zip_code']}.",
        f"{head} runs the home.",
    ]
    people = person_facts(h)
    for p, f in people.items():
        name = names[p]
        age = f["age"]
        noun = (("boy", "girl"), ("man", "woman"))[age >= 18][f["is_female"]]
        if age:
            lines.append(f"{name} is a {noun} of {age}.")
        elif months := f["months_old"]:
            span = "one month" if months == 1 else f"{months} months"
            lines.append(f"{name} is a {noun} of {span}.")
        else:
            lines.append(f"{name} is a {noun} less than a month old.")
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
            "age": f["age"] + f.get("months_old", 0) / 12,
            "monthly_age": f["age"] + f.get("months_old", 0) / 12,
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
