"""Read the facts of one home and report its 2026 taxes and benefits."""

import math
import re
from dataclasses import replace
from decimal import Decimal
from difflib import get_close_matches
from unicodedata import normalize

from us import states

from . import answers_v2 as answers
from . import census_places_v2 as places
from . import family_facts_v2 as family
from . import household_facts_v2 as records
from .fact_spec_v2 import unit_facts, units
from .health_facts_v2 import MONTHS
from .household_facts_v2 import Fact, Household
from .investment_facts_v2 import TEXT
from .premium_facts_v2 import MEDICARE

__all__ = ["schema", "read", "calculate", "arguments"]

_WHEN = {
    **{k: f"if {v}" for k, v in family.YEARS.items()},
    **dict.fromkeys(family.COLLEGE, "if in college, even for zero or false"),
    **{k: "with " + " or ".join(v).replace("_", " ") for k, v in TEXT.items()},
    "tipped_occupation": "with tip income",
    "plan_holder": "for member coverage, give the holder's name",
    MEDICARE: "at 65+ or 24+ months of Social Security disability, zero if state paid",
}
_LABEL = {
    "relation": "relationship to the first person",
    "age": "age (zero for a newborn)",
    "zip_code": "five digits as text, including leading zeros",
    "employment_income": "wages before deductions, including tips and overtime",
    "pre_subsidy_childcare_expenses": "cost of care for this child before help",
    "state_withheld_income_tax": "state income tax withheld or paid in advance",
    "us_govt_interest_person": "Treasury interest included in taxable interest",
    "qualified_reit_and_ptp_income": "trust share of nonqualified dividends",
    "qualified_bdc_income": "business development company share of dividends",
    "non_sch_d_capital_gains": "capital gains paid by a fund",
    "w2_wages_from_qualified_business": "share of wages the business paid workers",
    "unadjusted_basis_qualified_property": "share of equipment and building cost",
    "ira_active_participant": "took part in an employer retirement plan",
    "financial_assistance": "cash from friends or relatives outside the home",
    "health_insurance_premiums": "paid for the plan after tax",
    "employer_sponsored_insurance_premiums": "employer's payment for the plan",
    "spm_unit_energy_subsidy": "government help with heat or electricity",
    "veterans_benefits_kind": "kind of veterans payment, none without benefits",
    "fsla_overtime_premium": "extra half pay for overtime that federal law requires",
    "sstb_self_employment_income": "net earnings from independent service work",
    "salt_refund_income": "refund of state and local taxes",
    "coverage": "private plan source: former for a past employer, direct from an "
    "insurance company, outside for a job of somebody who lives elsewhere, member if "
    "another person here holds it",
    "works_in_the_business": "worked over 500 hours in each partnership or corporation",
    "tenure": "how the home is owned or rented",
    # The question has a sentence for each. The engine gets the first with any of the
    # others.
    "is_disabled": "a condition limits daily activities, only if stated",
    "meets_ssi_disability_criteria": "a condition prevents any substantial work or, "
    "under 18, severely limits everyday activities, for at least a year, only if "
    "stated",
    "is_permanently_and_totally_disabled": "no substantial work because of a "
    "condition expected to last for life, only if stated",
    "is_incapable_of_self_care": "needs help washing, dressing or eating, only if "
    "stated",
    "months_receiving_social_security_disability": "months of Social Security "
    "disability payments before January 2026",
    "other_medical_expenses": "cost of this person's own medical care, whoever paid",
    "medical_supplies": "cost of this person's own medical supplies, whoever paid",
    "over_the_counter_health_expenses": "cost of this person's own medicine without "
    "a prescription, whoever paid",
    "survivor_benefits": "regular payments of life insurance after a relative died",
    "disability_benefits": "payments from an employer's disability insurance",
    "long_term_capital_gains": "long-term capital gains, negative for a loss",
    "short_term_capital_gains": "short-term capital gains, negative for a loss",
    "partnership_self_employment_net_earnings": "the part of partnership income that "
    "was for this person's work in it",
    "bottled_gas_expense": "propane",
}
RETURNS = (
    "Everybody whom nobody claims has a return here, with a spouse and the people they "
    "claim, even if they don't file."
)
_LINKS = {
    "married": "Spouses",
    "parents": "Parent then child. Leave out only the first person's links to a "
    "child, stepchild or parent of their own",
    "claimed": "Dependent then the person claiming them",
}


def _field(s):
    kind = {
        "money": "number",
        "hours": "number",
        "count": "integer",
        "year": "integer",
        "bool": "boolean",
    }.get(s.kind, "string")
    who = {"person": "Person", "tax_unit": "Return"}.get(s.entity, "Home")
    unit = "name" if s.name == "plan_holder" else s.unit
    period = "before 2026" if s.name == MONTHS else s.period
    label = _LABEL.get(s.name, s.name.replace("_", " "))
    when = _WHEN.get(s.name)
    need = "Required " + when if when else "Optional"
    if s.name in ("age", "marital_history", "zip_code"):
        need = "Required"
    if s.name == "relation":
        need = "Required after the first person"
    field = dict(type=kind, description=f"{who}: {label} ({unit}, {period}). {need}.")
    if s.choices:
        field["enum"] = list(s.choices)
    for key in ("minimum", "maximum"):
        if (bound := getattr(s, key)) is not None:
            field[key] = bound
    return field


def _object(properties, *required):
    return dict(
        type="object",
        properties=properties,
        required=list(required),
        additionalProperties=False,
    )


def schema() -> dict:
    """Arguments for a single call. Relationship pairs use names throughout.

    Only keywords that OpenAI, Anthropic and Google all document, and no references:
    each provider gets the same form. `read` checks what the form can't say."""
    name = dict(type="string")
    person = {"name": name}
    home, tax = {}, {}
    for s in records.FACTS:
        if s.name not in family.LOCATION:
            group = {"person": person, "tax_unit": tax}.get(s.entity, home)
            group[s.name] = _field(s)
    members = dict(type="array", items=name, minItems=1)
    # Described once, in home.
    bare = {
        k: {a: b for a, b in v.items() if a != "description"} for k, v in tax.items()
    }
    home.update(tax)
    home["returns"] = dict(
        type="array",
        items=_object({"members": members, **bare}, "members"),
        minItems=1,
        description=f"{RETURNS} With several, list each with its members and put its "
        "facts here. With one, put them directly in home.",
    )
    fields = dict(
        state=dict(type="string", description="Two-letter US state abbreviation."),
        county=dict(
            type="string",
            description="County as the question names it, left out only if it "
            "names none.",
        ),
        city=dict(type="string", description="Place name or none outside all places."),
        zip_code=_field(records.SPECS["zip_code"]),
        people=dict(
            type="array",
            minItems=1,
            description="In text order, head first.",
            items=_object(person, "name", "age", "marital_history"),
        ),
        home=_object(home),
    )
    for key, words in _LINKS.items():
        pair = dict(type="array", items=name, minItems=2, maxItems=2)
        fields[key] = dict(type="array", items=pair, description=words + ".")
    return dict(
        _object(fields, "state", "city", "zip_code", "people"),
        description="2026. Omitted optional facts mean none, zero or false.",
    )


# What a record calls its parts, and what the form does.
_WORDS = {
    "The engine": "The calculator",
    "The home's county_fips needs its city's place_fips": "This county is a city, so "
    "city can't be none",
    "county_fips": "county",
    "place_fips": "city",
    "married_to": "married",
    # Between two names, the claimed person comes first.
    " dependent_of p": " claimed by p",
    "dependent_of": "claimed",
    "parent_of": "parents",
    " conflicts with being on Medicare": " is needed at 65 or after 24 months of "
    "disability payments before 2026, and only then",
}


class _Invalid(ValueError):
    """All problems found while reading the arguments."""


def _unknown(path, value, choices):
    match = get_close_matches(str(value), choices, n=1) or get_close_matches(
        str(value).casefold(), choices, n=1
    )
    hint = f" Did you mean {match[0]}?" if match else ""
    return f"Unknown {path} {value!r}.{hint}"


def _key(name):
    return normalize("NFC", name).casefold()


def _location(data, errors):
    state = data.get("state")
    if not isinstance(state, str) or state.upper() not in records.STATES:
        errors.append(f"Replace state {state!r} with a two-letter US abbreviation.")
        return "XX", dict(zip_code=data.get("zip_code"))
    region = getattr(states, state.upper())
    county, city = {}, {"none": "none"}
    for code, label in places.names().items():
        if code.startswith(region.fips):
            if len(code) == 5:
                county[_key(label)] = code
            else:
                city[_key(label)] = code[2:]
    town = data.get("city")
    place = city.get(_key(town)) if isinstance(town, str) else None
    if town is None:
        errors.append("Give the city, or none if the question names none.")
    elif not place:
        near = _key(town) if isinstance(town, str) else town
        errors.append(_unknown("city", near, city))
    area = data.get("county")
    code = None
    if isinstance(area, str):
        key = _key(area)
        bare = key.removesuffix(" county")
        code = county.get(key) or county.get(bare) or county.get(bare + " county")
    elif "county" not in data and place:
        code = county.get(_key(town) + " city")
        if not code:
            code = county.get(region.name.casefold())
    if not code and area is None:
        # A wrong name can be that of a city that is no part of a county.
        if place:
            errors.append("Give the county.")
    elif not code:
        options = set(county) | {k.removesuffix(" county") for k in county}
        near = _key(area) if isinstance(area, str) else area
        errors.append(_unknown("county", near, sorted(options)))
    return state.upper(), dict(
        county_fips=code, place_fips=place, zip_code=data.get("zip_code")
    )


def _zero(s):
    if s.kind == "enum":
        return "none" if "none" in s.choices else "NONE"
    return False if s.kind == "bool" else 0


def read(arguments) -> tuple[Household, dict[str, str], list[str]]:
    errors, names, ids, facts = [], {}, {}, {}
    fields = schema()["properties"]

    def obj(value, where, keys):
        if not isinstance(value, dict):
            errors.append(f"Give {where} as an object.")
            return {}
        for key in value:
            if key not in keys:
                errors.append(_unknown(f"field in {where}", key, keys))
        return value

    def rows(value, where):
        if isinstance(value, list):
            return value
        errors.append(f"Give {where} as a list.")
        return []

    def lookup(name, where):
        if isinstance(name, str) and name in ids:
            return ids[name]
        errors.append(_unknown(f"person in {where}", name, ids))
        return ""

    data = obj(arguments, "arguments", fields)
    state, location = _location(data, errors)
    people = {}
    for i, item in enumerate(rows(data.get("people"), "people")):
        p = f"p{i:08d}"
        row = obj(item, f"people[{i}]", fields["people"]["items"]["properties"])
        name = row.get("name")
        if not isinstance(name, str) or not name.isprintable() or not name.strip():
            errors.append(f"Give people[{i}] a nonempty name.")
            continue
        if name.lower() in {n.lower() for n in ids}:
            errors.append(f"Give each person a distinct name. Repeated {name}.")
            continue
        names[p], ids[name] = name, p
        people[p] = row.copy()
    if not people:
        raise _Invalid(*errors, "Give at least one person.")
    head = next(iter(people))
    people[head].setdefault("relation", "self")

    def links(key):
        pairs = []
        for pair in rows(data.get(key, []), key):
            if not isinstance(pair, list) or len(pair) != 2:
                errors.append(f"Give each entry of {key} as a pair of names.")
                continue
            link = tuple(lookup(n, key) for n in pair)
            if all(link):
                pairs.append(link)
        return pairs

    parents = links("parents")
    for p, row in people.items():
        relation = row.get("relation")
        if relation in ("child", "stepchild", "parent"):
            pair = (p, head) if relation == "parent" else (head, p)
            if pair not in parents:
                parents.append(pair)
        if "plan_holder" in row:
            row["plan_holder"] = lookup(row["plan_holder"], "plan_holder")
    h = Household(
        "home",
        state,
        2026,
        tuple(names),
        parent_of=parents,
        married_to=links("married"),
        dependent_of=links("claimed"),
    )
    home = obj(data.get("home", {}), "home", fields["home"]["properties"])
    tax = {s.name for s in records.FACTS if s.entity == "tax_unit"}
    groups = units(h, "tax_unit")
    returns = {}
    if len(groups) == 1 and "returns" not in home:
        returns[groups[0]] = home
    else:
        if tax.intersection(home):
            errors.append("Put all return facts in home.returns with their members.")
        for item in rows(home.get("returns"), "home.returns"):
            row = obj(item, "return", tax | {"members"})
            members = rows(row.get("members"), "members")
            group = tuple(sorted(lookup(n, "members") for n in members))
            if group in returns or group not in groups:
                errors.append(f"Check return members {members} against family links.")
            returns[group] = row
        if missing := [g for g in groups if g not in returns]:
            who = "; ".join(", ".join(map(names.get, g)) for g in missing)
            errors.append(f"{RETURNS} In home.returns there is none for {who}.")

    complete = True
    for s in records.FACTS:
        for group in units(h, s.entity):
            row = home
            if s.entity == "person":
                row = people[group[0]]
            elif s.entity == "tax_unit":
                row = returns.get(group, {})
            elif s.name in family.LOCATION:
                row = location
            if s.name in _WHEN and s.name not in row:
                continue
            value = row.get(s.name, _zero(s))
            if s.kind in ("count", "year") and type(value) is float:
                value = int(value) if value.is_integer() else value
            if s.name in ("age", "relation", "marital_history") and s.name not in row:
                errors.append(f"Give {names[group[0]]}'s {s.name}.")
                complete = False
                continue
            if problem := records.value_error(s, value):
                complete = False
                who = ", ".join(map(names.get, group)) or "home"
                path = f"{who} {s.name}"
                if s.choices:
                    errors.append(_unknown(path, value, s.choices))
                elif s.name == "zip_code":
                    errors.append("Give zip_code as five digits in a string.")
                elif s.name not in family.LOCATION[:2]:
                    errors.append(f"Check {path}: {problem}.")
                continue
            facts[s.entity, group, s.name] = Fact(value, "assumed")
    h = replace(h, facts=facts)
    if complete:
        for message in records.check(h):
            for old, new in _WORDS.items():
                message = message.replace(old, new)
            errors.append(re.sub(r"p\d{8,}", lambda m: names[m[0]], message))
    if errors:
        raise _Invalid(*errors)
    return h, names, _notes(h, names)


def _notes(h, names):
    return [
        " ".join(lines)
        for topic in records.TOPICS
        if (lines := topic.sentences(h, names))
    ]


def arguments(h, names):
    """Enter a drawn home in the calculator's form, in question order."""
    location = unit_facts(h, "household")[()]
    county, place = location["county_fips"], location["place_fips"]
    people = {p: {"name": names[p]} for p in h.people}
    home = {}
    groups = units(h, "tax_unit")
    returns = {g: {"members": [names[p] for p in g]} for g in groups}
    if len(groups) > 1:
        home["returns"] = list(returns.values())
    for (entity, group, key), fact in h.facts.items():
        if key in ("county_fips", "place_fips", "zip_code"):
            continue
        row = home
        if entity == "person":
            row = people[group[0]]
        elif entity == "tax_unit" and len(groups) > 1:
            row = returns[group]
        value = fact.value
        if key == "plan_holder":
            value = names[value]
        row[key] = float(value) if isinstance(value, Decimal) else value

    def pairs(links):
        return [[names[a], names[b]] for a, b in links]

    return dict(
        state=h.state,
        county=places.names()[county],
        city=places.names().get(county[:2] + place, "none"),
        zip_code=location["zip_code"],
        people=list(people.values()),
        married=pairs(h.married_to),
        parents=pairs(h.parent_of),
        claimed=pairs(h.dependent_of),
        home=home,
    )


def calculate(arguments) -> dict:
    try:
        h, names, notes = read(arguments)
        # The home that a model enters may be another than the one it read about.
        values = answers.key(h, names, strict=False)
        if not all(map(math.isfinite, values.values())):
            raise ValueError("Not a number")
        asked = answers.asked(h, names)
        result = {}
        for a in answers.ANSWERS:
            money = a.kind == "money"
            entry = dict(
                unit="USD" if money else "1 yes, 0 no",
                period="2026" if money else "December 2026",
            )
            if h.state in a.not_in:
                entry["note"] = f"The calculator does not cover this in {h.state}."
            elif a.people:
                entry["people"] = {
                    names[p]: values[k]
                    for k, (item, p, _) in asked.items()
                    if item == a
                }
            else:
                entry["value"] = values[a.name]
            if a.name == "state_refundable_credits" and h.state in answers.LEFT_OUT:
                entry["note"] = f"Excludes {answers.LEFT_OUT[h.state]}."
            result[a.name] = entry
        return {"answers": result, "read": notes}
    except _Invalid as exc:
        return {"error": list(exc.args)}
    except answers.Changes:
        message = "Medicaid or CHIP eligibility changes from January to December."
        return {"error": [message + " This home cannot be calculated for the year."]}
    except TimeoutError:
        raise  # The runner's time limit, which has words of its own.
    except Exception:
        return {"error": ["The calculation failed. Check the home and try again."]}
