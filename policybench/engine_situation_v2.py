"""A household record as a policyengine-us situation."""

import csv
from functools import cache
from itertools import pairwise
from pathlib import Path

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
def _settled():
    """Amounts of 2026 that the engine works out and somebody has looked up.

    `use` says which one stands: the engine's, because the published amount is the
    same, or the file's, because the older amount still holds.
    """
    path = Path(__file__).with_name("amounts_2026_v2.csv")
    with path.open(encoding="utf-8", newline="") as file:
        return {row["parameter"]: row["use"] for row in csv.DictReader(file)}


def settled(name):
    for parameter, use in _settled().items():
        if name == parameter or name.startswith((parameter + ".", parameter + "[")):
            return use


@cache
def published_system(*, projected=False):
    """Use file values on their effective dates, before US and Core uprating.

    With `projected`, the engine keeps what it works out for 2026 wherever nobody has
    settled the amount. An answer that differs between the two isn't settled either.
    """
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
        use = settled(p.name)
        if use == "engine" or (projected and use is None):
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


@cache
def december_system(*, projected=False):
    """Give annual and monthly eligibility formulas the same December rules."""
    from policyengine_core.parameters import Parameter

    december = published_system(projected=projected).clone()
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
