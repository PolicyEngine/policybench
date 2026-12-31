"""Write policybench/home_assumptions_v2.json, which completes a survey home.

    python scripts/make_home_assumptions_v2.py FOLDER

The folder holds tables of the Census Bureau's American Community Survey 2025, 1-year,
named acsdt1y2025-bNNNNN.dat (TABLES below), from
www2.census.gov/programs-surveys/acs/summary_file/2025/table-based-SF/data/1YRData,
"State Air Conditioning.xlsx" of the Energy Information Administration, from
www.eia.gov/consumption/residential/data/2020/state/xls, and PMMS_history.csv, Freddie
Mac's Primary Mortgage Market Survey, from www.freddiemac.com/pmms/docs.

Everything that isn't measured is called a choice in the file.
"""

import csv
import json
import sys
from pathlib import Path
from statistics import mean

import us
from openpyxl import load_workbook

OUT = Path(__file__).parents[1] / "policybench" / "home_assumptions_v2.json"
ACS = "https://data.census.gov/table/ACSDT1Y2025."
TABLES = {
    "private": "B14002",
    "heating": "B25040",
    "included": "B25069",
    "home_value": "B25076",
    "median_value": "B25077",
    "upper_value": "B25078",
    "property_rate": "B25103",
    "electricity": "B25132",
    "gas": "B25133",
    "water_and_sewer": "B25134",
    "other_fuel": "B25135",
    "insurance": "B25141",
}
FUELS = {
    "NATURAL_GAS": 2,
    "PROPANE": 3,
    "ELECTRICITY": 4,
    "FUEL_OIL": 5,
    "COAL": 6,
    "WOOD": 7,
    "SOLAR": 8,
    "OTHER": 9,
    "NONE": 10,
}
# The tables' own brackets. How far the first and the last one go is a choice. The bills
# for electricity and gas are those of a month, and the others those of a year.
BRACKETS = {
    "electricity": [[10, 49], [50, 99], [100, 149], [150, 199], [200, 249], [250, 400]],
    "gas": [[5, 24], [25, 49], [50, 74], [75, 99], [100, 149], [150, 250]],
    "water_and_sewer": [
        *([0, 0], [50, 124], [125, 249], [250, 499]),
        *([500, 749], [750, 999], [1000, 1800]),
    ],
    "other_fuel": [[50, 249], [250, 749], [750, 2500]],
    "insurance": [
        *([0, 0], [100, 299], [300, 499], [500, 799], [800, 999], [1000, 1499]),
        *([1500, 1999], [2000, 2499], [2500, 2999], [3000, 3499], [3500, 3999]),
        [4000, 8000],
    ],
}
STATES = (*us.states.STATES, us.states.DC)
CHOICE = "a choice, not a measurement"
NATIONAL = "worked out from the national file that the homes come from"


def table(folder, name):
    """The estimates of one table: for each state, a function from line to number."""
    path = folder / f"acsdt1y2025-{name.lower()}.dat"
    states = {state.fips: state.abbr for state in STATES}
    result = {}
    with path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file, delimiter="|"):
            area, code = row["GEO_ID"].split("US")
            state = "US" if not code else states.get(code)
            if area in ("0100000", "0400000") and state:
                result[state] = {
                    int(key[-3:]): float(value)
                    for key, value in row.items()
                    if key.startswith(f"{name}_E") and value
                }
    assert len(result) == 52, (name, len(result))
    return result


def shares(row, lines):
    total = sum(row[line] for line in lines)
    return [round(row[line] / total, 4) for line in lines]


def cooling(path):
    sheet = load_workbook(path, read_only=True, data_only=True).worksheets[0]
    states = {state.name: state.abbr for state in STATES}
    found = {}
    for label, _, _, percent, *_ in sheet.iter_rows(values_only=True):
        if state := states.get(str(label or "").strip()):
            found[state] = round(float(percent) / 100, 2)
    assert len(found) == 51, len(found)
    return found


def mortgage_rates(path):
    """The average rate of a new 30-year loan in each year, as a share."""
    found = {str(year): [] for year in range(2012, 2025)}
    with path.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            if row["date"][-4:] in found:
                found[row["date"][-4:]].append(float(row["pmms30"]))
    assert all(len(weeks) >= 52 for weeks in found.values())
    return {year: round(mean(weeks) / 100, 4) for year, weeks in found.items()}


def main(folder):
    folder = Path(folder)
    acs = {key: table(folder, name) for key, name in TABLES.items()}
    nation = {key: rows.pop("US") for key, rows in acs.items()}
    states = sorted(acs["heating"])

    def private(*lines):
        """The share of pupils of both sexes; a line is that of private schools."""
        row = nation["private"]
        lines = [line + sex for line in lines for sex in (0, 24)]
        paid = sum(row[line] for line in lines)
        return round(paid / (paid + sum(row[line - 1] for line in lines)), 3)

    values = {
        "private": {"elementary": private(9, 12, 15), "high": private(18)},
        "heating": {
            s: dict(zip(FUELS, shares(acs["heating"][s], FUELS.values()), strict=True))
            for s in states
        },
        "included": shares(nation["included"], (3, 2))[0],
        "home_value": {
            s: [int(acs[key][s][1]) for key in ("home_value", "upper_value")]
            for s in states
        },
        "property_rate": {
            s: round(acs["property_rate"][s][1] / acs["median_value"][s][1], 5)
            for s in states
        },
        "electricity": {s: shares(acs["electricity"][s], range(4, 10)) for s in states},
        "gas": {s: shares(acs["gas"][s], range(4, 10)) for s in states},
        "water_and_sewer": {
            s: shares(acs["water_and_sewer"][s], (2, *range(4, 10))) for s in states
        },
        "other_fuel": {s: shares(acs["other_fuel"][s], range(4, 7)) for s in states},
        "insurance": {
            s: {
                "OWNED_WITH_MORTGAGE": shares(acs["insurance"][s], range(3, 15)),
                "OWNED_OUTRIGHT": shares(acs["insurance"][s], range(16, 28)),
            }
            for s in states
        },
    }
    survey = "American Community Survey 2025, 1-year"
    result = {
        key: entry(value, f"{survey}, table {TABLES[key]}", ACS + TABLES[key], "2026")
        for key, value in values.items()
    }
    result["home_value"]["source"] += " and B25078 (lower and upper quartile)"
    result["property_rate"]["source"] += (
        " (median tax) over table B25077 (median value)"
    )
    result |= {
        "brackets": entry(BRACKETS, f"{survey}; the first and last ends are {CHOICE}"),
        "cooling": entry(
            cooling(folder / "State Air Conditioning.xlsx"),
            "Residential Energy Consumption Survey 2020, homes that use air "
            "conditioning",
            "https://www.eia.gov/consumption/residential/data/2020/",
            "2023-03",
        ),
        "breastfeeding": entry(
            0.408,
            "National Immunization Survey-Child, babies born in 2023, at 12 months",
            "https://www.cdc.gov/breastfeeding-data/survey/results.html",
            "2026-07-31",
        ),
        "high_deductible": entry(
            0.29,
            "Employer Health Benefits Survey 2026, covered workers whose plan "
            "qualifies for health savings",
            "https://www.kff.org/health-costs/2026-employer-health-benefits-survey/",
            "2026-10-22",
        ),
        "savings": entry(
            {"self": 4400, "family": 8750, "extra": 1000},
            "Revenue Procedure 2025-19 and section 223(b)(3), limits for 2026",
            "https://www.irs.gov/pub/irs-drop/rp-25-19.pdf",
            "2025-05-01",
        ),
        "retirement": entry(
            {
                "ira": 7500,
                "older_ira": 8600,
                "plan": 24500,
                "catchup": 8000,
                "enhanced": 11250,
            },
            "Notice 2025-67, limits for 2026",
            "https://www.irs.gov/pub/irs-drop/n-25-67.pdf",
            "2025-11-13",
        ),
        "mortgage_rates": entry(
            mortgage_rates(folder / "PMMS_history.csv"),
            "Freddie Mac, Primary Mortgage Market Survey, 30-year loans, average of "
            "each year",
            "https://www.freddiemac.com/pmms",
            "2026-12-24",
        ),
        "loan_share": entry([0.2, 0.8], f"what is owed over the value, {CHOICE}"),
        "phone": entry(
            552,
            "$46 a month, near what most states allow for a telephone in SNAP, "
            f"{CHOICE}",
        ),
        "new_car": entry(
            0.146, f"share of car loan interest that qualifies, {NATIONAL}"
        ),
        "asset_yields": entry(
            {
                "bank_account_assets": 0.046,
                "bond_assets": 0.046,
                "stock_assets": 0.032,
                "household_rental_property_equity": 1 / 12,
            },
            f"interest over accounts and dividends over stocks, {NATIONAL}; bonds like "
            f"accounts, and 12 years of rent for a property, are {CHOICE}",
        ),
        "state_income_tax": entry({}, "policyengine-us, for each home"),
        "plan_price": entry({}, "policyengine-us, for each home"),
        "price_range": entry(
            [0.8, 1.2],
            f"what a bought plan costs, over the plan in the source, {CHOICE}",
        ),
        "medicare_supplement": entry(
            2926,
            "KFF, average premium of a Medigap policy in 2025, $244 a month",
            "https://www.kff.org/medicare/key-facts-about-medigap-enrollment-and-"
            "premiums-for-medicare-beneficiaries/",
            "2026-10-13",
        ),
        "medicare_part_b_premium": entry({}, "policyengine-us, for each home"),
        "excluded_places": entry(
            [], "none, since answers_v2 leaves out states whose local taxes are missing"
        ),
        "less_than_half": entry(0.5, CHOICE),
        "history_years": entry({"divorce": 15, "death": 10}, CHOICE),
        "withholding": entry([0.85, 1.15], CHOICE),
        "withheld_untaxed": entry(
            [0, 0.02], f"state tax taken out of pay on which none is due, {CHOICE}"
        ),
        "federal_interest": entry({"chance": 0.1, "share": 0.5}, CHOICE),
        "works": entry(0.5, CHOICE),
        "long_disability": entry(0.9, CHOICE),
        "saves": entry(0.5, CHOICE),
        "pretax": entry(0.9, CHOICE),
        "trash": entry(300, CHOICE),
        "mortgage_years": entry(30, CHOICE),
        "floors": entry(
            {
                "federal_income_tax": 50,
                "federal_refundable_credits": 35,
                "payroll_tax": 70,
                "self_employment_tax": 20,
                "state_income_tax": 45,
                "state_refundable_credits": 25,
                "local_income_tax": 12,
                "snap": 30,
                "ssi": 15,
                "tanf": 10,
                "premium_tax_credit": 25,
                "free_school_meals": 25,
                "reduced_price_school_meals": 10,
                "wic": 15,
                "medicaid": 40,
                "chip": 12,
                "medicare": 20,
                "head_start": 10,
                "early_head_start": 10,
            },
            f"homes out of 120 with an answer other than zero or no, {CHOICE}",
        ),
        "states": entry(25, f"states out of 120 homes, {CHOICE}"),
    }
    # One line for each key, and one for each state.
    lines = []
    for key, item in result.items():
        value = item.pop("value")
        head = json.dumps(item)[1:-1]
        if isinstance(value, dict) and value.keys() >= {"AL", "WY"}:
            rows = ",\n".join(f"    {json.dumps(s)}: {short(value[s])}" for s in value)
            lines.append(f'  "{key}": {{{head}, "value": {{\n{rows}\n  }}}}')
        else:
            lines.append(f'  "{key}": {{{head}, "value": {short(value)}}}')
    OUT.write_text("{\n" + ",\n".join(lines) + "\n}\n")


def entry(value, source, url=None, date=None):
    return {"source": source, "url": url, "date": date, "value": value}


def short(value):
    return json.dumps(value, separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[1])
