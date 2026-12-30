"""A household record as a policyengine-us situation."""

from functools import cache

from .fact_spec_v2 import units

GROUPS = {
    "couple": "marital_units",
    "tax_unit": "tax_units",
    "spm_unit": "spm_units",
    "household": "households",
}


def situation(h, inputs, variables) -> dict:
    """The home with these inputs. `variables` are the engine's, by name."""

    def periods(name, value):
        period = variables[name].definition_period
        if period == "month":
            return {f"{h.year}-{month:02d}": value for month in range(1, 13)}
        return {"ETERNITY" if period == "eternity" else h.year: value}

    people = {person: {} for person in h.people}
    result = {
        "people": people,
        "families": {"family": {"members": list(h.people)}},
    }
    places = {("person", (person,)): data for person, data in people.items()}
    for entity, group in GROUPS.items():
        found = units(h, entity)
        if entity == "couple":
            married = {person for couple in found for person in couple}
            found += [(person,) for person in h.people if person not in married]
        result[group] = {}
        for i, members in enumerate(found):
            data = {"members": list(members or h.people)}
            result[group][f"{entity}_{i}"] = places[entity, members] = data
    places["household", ()]["state_code"] = {h.year: h.state}
    # Without roles the engine takes an adult dependent for the filer's spouse.
    claimed = dict(h.dependent_of)
    second = {spouse for _, spouse in h.married_to}
    for person, data in people.items():
        role = "DEPENDENT" if person in claimed else "SPOUSE"
        role = role if person in claimed or person in second else "HEAD"
        data["tax_unit_role_input"] = {h.year: role}
    for (entity, members, name), value in inputs.items():
        places[entity, members][name] = periods(name, value)
    return result


@cache
def december_system():
    """Give annual and monthly eligibility formulas the same December rules."""
    from policyengine_core.parameters import Parameter
    from policyengine_us.system import system

    december = system.clone()
    for p in december.parameters.get_descendants():
        if not isinstance(p, Parameter):
            continue
        value = p("2026-12-31")
        # Leave out next year's weekly limits that start partway through December.
        if value != p("2026-12-01"):
            continue
        if p("2026-01-01") != value or any(
            "2026-01-01" < entry.instant_str < "2027" and entry.value != value
            for entry in p.values_list
        ):
            p.update(period="2026", value=value)
    return december
