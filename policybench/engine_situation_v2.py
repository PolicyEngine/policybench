"""A household record as a policyengine-us situation."""

from functools import cache
from itertools import pairwise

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
def published_system():
    """Use file values on their effective dates, before US and Core uprating."""
    from policyengine_core.parameters import Parameter, ParameterNode
    from policyengine_core.periods import instant
    from policyengine_us.system import COUNTRY_DIR, system

    published = system.clone()
    # Both trees include the individual thresholds, rates and amounts of scales.
    targets = {
        p.name: p
        for p in published.parameters.get_descendants()
        if isinstance(p, Parameter)
    }
    source = ParameterNode("", directory_path=COUNTRY_DIR / "parameters")
    for p in source.get_descendants():
        if not isinstance(p, Parameter) or not p.values_list:
            continue
        # National totals, which are no law. The engine builds more series on them.
        if p.name.startswith("calibration."):
            continue
        target = targets[p.name]
        # Leave generated series and dates before the first file entry alone.
        # Split at changes in either history, including midyear projections.
        dates = {"2026-01-01", "2027-01-01"}
        for history in (p, target):
            dates.update(
                v.instant_str
                for v in history.values_list
                if v.instant_str.startswith("2026")
            )
        for start, end in pairwise(sorted(dates)):
            if start < p.values_list[-1].instant_str:
                continue
            value = p(start)
            if value != target(start):
                target.update(
                    start=instant(start),
                    stop=instant(end).offset(-1, "day"),
                    value=value,
                )
    return published


def december_data(data) -> dict:
    """The home for the December system.

    A program that makes school meals free in December does so for the whole year here.
    SNAP's limits before October come from the poverty guideline of 2025, which is
    lower, so without this a home that gets SNAP from October has other meals before.
    """
    months = {"school_meal_categorical_eligibility_months": {"2026": 12}}
    units = {name: unit | months for name, unit in data["spm_units"].items()}
    return data | {"spm_units": units}


@cache
def december_system():
    """Give annual and monthly eligibility formulas the same December rules."""
    from policyengine_core.parameters import Parameter

    december = published_system().clone()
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
