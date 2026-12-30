"""A household record as a policyengine-us situation."""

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
    for (entity, members, name), value in inputs.items():
        places[entity, members][name] = periods(name, value)
    return result
