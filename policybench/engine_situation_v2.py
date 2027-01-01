"""A household record as a policyengine-us situation."""

import csv
from functools import cache
from itertools import pairwise
from math import isfinite
from pathlib import Path

from .fact_spec_v2 import units

GROUPS = {
    "couple": "marital_units",
    "tax_unit": "tax_units",
    "spm_unit": "spm_units",
    "household": "households",
}
# The text says that nobody got cash aid before the year, and some states ask about the
# last months before.
EARLIER = ("receives_tanf",)


def situation(h, inputs, variables) -> dict:
    """The home with these inputs. `variables` are the engine's, by name."""

    def periods(name, value):
        period = variables[name].definition_period
        if period == "month":
            years = (h.year - 1, h.year) if name in EARLIER else (h.year,)
            return {f"{y}-{month:02d}": value for y in years for month in range(1, 13)}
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
def looked_up():
    """Amounts for 2026 that a state or an agency has published and that this engine's
    files lack: {parameter: (first day, amount)}. Each holds to the end of 2026."""
    path = Path(__file__).with_name("amounts_2026_v2.csv")
    with path.open(encoding="utf-8", newline="") as file:
        return {
            row["parameter"]: (row["start"], float(row["amount"]))
            for row in csv.DictReader(file)
        }


# Amounts for 2026 that nobody has confirmed, although the engine leaves them as they
# were: the first day and one step.
# - Michigan's limit: the engine has $1,949.99 and rounds it to $1,900.
# - New Hampshire's Medicaid limits for the medically needy rise every year.
# - Utilities: the engine's step for the other states.
# - Iowa's standard deduction for medical costs, which the state raises now and then.
# - Colorado's rebate and the bounds of Utah's credit for renters: by law they follow
#   prices each year. The steps are Colorado's last and half of Utah's since 2023.
_COLORADO = "gov.states.co.tax.property.ptc_rebate"
_NEEDY = "gov.hhs.medicaid.eligibility.categories.medically_needy.limit.income"
_SNAP = "gov.usda.snap.income.deductions"
_UTAH = "gov.states.ut.tax.property.homeowner_renter_relief"
UNPROJECTED = (
    {
        "gov.states.mi.tax.income.credits.homestead_property_tax.cap": (
            "2026-01-01",
            2000 / 1900,
        ),
        f"{_NEEDY}.individual.NH": ("2026-01-01", 1.03),
        f"{_NEEDY}.couple.NH": ("2026-01-01", 1.03),
        f"{_SNAP}.excess_medical_expense.standard.IA": ("2026-10-01", 1.1),
        f"{_UTAH}.income_limit": ("2026-01-01", 1.04),
    }
    | {
        f"{_SNAP}.utility.{name}.{size}": ("2026-10-01", 1.0353)
        for name in (
            "limited.by_household_size.amount.TN",
            "single.by_household_size.electricity.HI",
            "single.by_household_size.gas_and_fuel.HI",
            "single.by_household_size.water.HI",
        )
        for size in range(1, 11)
    }
    | {
        f"{_COLORADO}.{name}": ("2026-01-01", 19094 / 18704)
        for name in (
            "heat.flat_amount",
            "heat.maximum",
            "income_limit.individual",
            "income_limit.spouses",
            "phase_out.threshold.individual",
            "phase_out.threshold.spouses",
            "property_tax.flat_amount",
            "property_tax.maximum",
        )
    }
    | {
        f"{_UTAH}.{name}": ("2026-01-01", 1.04)
        for name in (
            *(f"maximum[{i}].amount" for i in range(7)),
            *(f"maximum[{i}].threshold" for i in range(1, 8)),
            *(f"renter.rate[{i}].threshold" for i in range(1, 8)),
        )
    }
)


def moved(file, engine, steps):
    """The file's amount, moved by the engine's rise since then, `steps` times.

    One step is what the engine projects. A yes or no, and a bound that is infinite in
    one of the two, can't move. It is the file's or the engine's.
    """
    numbers = all(
        isinstance(v, int | float) and not isinstance(v, bool) for v in (file, engine)
    )
    if not numbers or not isfinite(engine - file):
        return engine if steps > 0 else file
    value = file + steps * (engine - file)
    return max(value, 0) if file >= 0 else value


@cache
def in_files():
    """The engine's amounts as its files have them, before any projection."""
    from policyengine_core.parameters import Parameter, ParameterNode
    from policyengine_us.system import COUNTRY_DIR

    source = ParameterNode("", directory_path=COUNTRY_DIR / "parameters")
    found = source.get_descendants()
    return [p for p in found if isinstance(p, Parameter) and p.values_list]


def published_system(*, steps=0):
    """Use file values on their effective dates, before US and Core uprating.

    Amounts that somebody has looked up replace both. With `steps`, every other amount
    that the engine projects for 2026, and those in `UNPROJECTED`, move away from the
    file's. Nobody knows what
    will be published, so an answer that differs between such systems isn't settled.
    """
    return _published(steps)


@cache
def _published(steps):
    from policyengine_core.parameters import Parameter
    from policyengine_core.periods import instant
    from policyengine_us.system import system

    published = system.clone()
    # Both trees include the individual thresholds, rates and amounts of scales.
    targets = {
        p.name: p
        for p in published.parameters.get_descendants()
        if isinstance(p, Parameter)
    }
    for p in in_files():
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
            value, projection = p(start), target(start)
            if value != projection:
                target.update(
                    start=instant(start),
                    stop=instant(end).offset(-1, "day"),
                    value=moved(value, projection, steps),
                )
    for name, (start, step) in UNPROJECTED.items():
        file = targets[name](start)
        targets[name].update(
            start=instant(start),
            stop=instant("2026-12-31"),
            value=moved(file, file * step, steps),
        )
    for name, (start, amount) in looked_up().items():
        targets[name].update(
            start=instant(start), stop=instant("2026-12-31"), value=amount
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


def december_system(*, steps=0):
    """Give annual and monthly eligibility formulas the same December rules."""
    return _december(steps)


@cache
def _december(steps):
    from policyengine_core.parameters import Parameter

    december = published_system(steps=steps).clone()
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
