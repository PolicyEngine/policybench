"""Which answers depend on a fact the next US question leaves open?"""

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from . import answers_v2, household_facts_v2
from .engine_situation_v2 import situation

ESTIMATES = {
    "county": "County of residence from FIPS or the first county in the state.",
    "combined_sales_tax_rate": "Locality rate, sometimes from a state average.",
    "local_sales_tax": "Local sales tax paid from the optional tables.",
    "state_sales_tax": "State sales tax paid from the optional tables.",
    "estimated_care_and_support_costs": "Living costs from poverty guidelines.",
    "medicare_irmaa_magi_two_years_prior": "Earlier income from current income.",
    "self_employed_health_insurance_employer_plan_eligible": (
        "Subsidized plan access from a worker's or spouse's job coverage."
    ),
}

ABSENT = "No such payment, receipt or transaction was mentioned."
TABLE = (
    "With actual_state_and_local_sales_tax and major_purchase_sales_tax zero, "
    "this is the engine's optional table calculation."
)
COVERED = {
    "aca_take_up_draw": "Engine sampling instead of takes_up_aca_if_eligible.",
    "county": "The question gives the county and sets county_fips.",
    "local_sales_tax": TABLE,
    "state_sales_tax": TABLE,
    "charitable_cash_donations_50_pct_orgs": (
        "All cash gifts in charitable_cash_donations went to public charities."
    ),
    "charitable_non_cash_donations_50_pct_orgs": (
        "All goods in charitable_non_cash_donations went to public charities."
    ),
    "qualified_passenger_vehicle_loan_interest": (
        "Each borrower's qualified_passenger_vehicle_loan_interest_person is set."
    ),
    "medicaid_tax_dependent_exception_non_custodial_parent": (
        "Every dependent lives with the filer (lives_with_claiming_taxpayer)."
    ),
    "ny_yonkers_nonresident_earnings": (
        "All jobs are in the home locality identified by place_fips."
    ),
    "self_employed_health_insurance_employer_plan_eligible": (
        "The text says who has a job's plan, and that no employer offers another."
    ),
    "or_federal_pension_subtraction": (
        "Every workplace pension is private (taxable_private_pension_income)."
    ),
    **dict.fromkeys(
        (
            "az_530a_distribution",
            "az_charitable_contributions_to_qualifying_charitable_organizations",
            "az_charitable_contributions_to_qualifying_foster_care_organizations",
            "casualty_loss",
            "claim_of_right_repayment",
            "co_non_refundable_credits",
            "early_withdrawal_penalty",
            "estate_income_net_investment_income_adjustment",
            "estate_royalty_income",
            "foreign_earned_income_exclusion_allocable_deductions",
            "foreign_earned_income_exclusion_amount",
            "foreign_earned_income_exclusion_disallowed_deductions",
            "foreign_housing_deduction",
            "foreign_tax_credit_potential",
            "form_4972_lumpsum_distributions",
            "home_mortgage_points",
            "homeowners_association_fees",
            "ia_employee_owner_stock_capital_gain",
            "ia_farm_capital_gain",
            "il_pass_through_entity_tax_credit",
            "il_pass_through_withholding",
            "illicit_income",
            "investment_interest_expense",
            "is_barred_from_american_opportunity_credit_due_to_improper_claims",
            "itemized_only_educator_expense",
            "k12_tuition_and_fees",
            "keogh_distributions",
            "long_term_health_insurance_premiums",
            "military_retirement_pay",
            "military_retirement_pay_survivors",
            "military_service_income",
            "mortgage_insurance_premiums",
            "ny_geothermal_energy_system_credit_carryover",
            "ny_pass_through_entity_tax_direct_share",
            "ny_qualified_geothermal_energy_system_expenditures",
            "ny_qualified_solar_energy_systems_equipment_expenditures",
            "ny_state_only_charitable_deduction",
            "other_limited_miscellaneous_deductions",
            "other_net_gain",
            "pension_survivors",
            "qualified_retirement_penalty",
            "refundable_payroll_tax_credit",
            "roth_403b_contributions_desired",
            "second_residence_mortgage_insurance_premiums",
            "second_residence_mortgage_points",
            "self_employed_pension_contributions_desired",
            "tax_exempt_401k_distributions",
            "tax_exempt_403b_distributions",
            "tax_exempt_public_pension_income",
            "tax_exempt_sep_distributions",
            "tax_preparation_fees",
            "tax_unit_stillborn_children",
            "taxable_public_pension_income",
            "taxable_roth_conversions",
            "taxable_sep_distributions",
            "traditional_403b_contributions_desired",
            "unreported_payroll_tax",
            "us_bonds_for_higher_ed",
        ),
        ABSENT,
    ),
}


# A state's own adjustments of income, for transactions that no home has.
ADJUSTMENTS = ("_other_additions", "_other_subtractions")
# Without local sales taxes, so that the state's rate is the whole rate.
ONE_RATE = "CT DC DE IN KY MA MD ME MI MT NH NJ OR RI".split()


@dataclass(frozen=True)
class Trial:
    name: str
    member: str
    value: object


@dataclass
class Move:
    trial: Trial
    changes: dict[str, tuple[float, float]]


def _home(h):
    from policyengine_us.system import system

    return situation(h, household_facts_v2.engine_inputs(h), system.variables)


def _trace(h, names, home):
    from policyengine_us import Simulation

    sim = Simulation(situation=home)
    sim.trace = True
    before = answers_v2.values(h, names, sim)
    seen = {node.name for node in sim.tracer.browse_trace()}
    supplied = {k for group in home.values() for row in group.values() for k in row}
    # Some intended inputs (including immigration status) fall back to a
    # formula when omitted. The topics declare these even if the writer slips.
    expected = set(ESTIMATES)
    for topic in household_facts_v2.TOPICS:
        expected.update(name for _, name in topic.INPUTS)
        for rule in topic.ALWAYS:
            expected.update(name for _, name in rule.inputs)
    variables = {}
    for name in sorted(seen - supplied - set(sim.input_variables)):
        v = sim.tax_benefit_system.variables[name]
        if name in expected or not (v.formulas or v.adds or v.subtracts):
            variables[name] = v
    return before, variables


def reads(h, names):
    """Unset names and their engine definitions, including side calculations."""
    return _trace(h, names, _home(h))[1]


def others(v):
    # Other Social Security calculation routes require separate earnings records.
    if v.name.endswith("_id") or (
        v.name.startswith("social_security_") and v.name.endswith("_source")
    ):
        return ()
    if v.value_type is bool:
        if v.formulas:
            return (False, True)
        return (not v.default_value,)
    if hasattr(v, "possible_values"):
        # A formula can select a non-default choice. Include the default too.
        return tuple(
            x.name for x in v.possible_values if v.formulas or x != v.default_value
        )
    if v.value_type is int:
        return (1, 3)
    if v.value_type is float:
        if v.name == "combined_sales_tax_rate":
            return (0.05, 0.10)
        if v.unit == "/1":
            return (0.25, 0.75)
        if v.name == "head_start_compulsory_school_age":
            return (5, 7)
        if v.unit not in (None, "currency-USD"):
            return (1, 3)
        return (100,) if v.definition_period == "month" else (1200, 30000)
    return ()


def _axes(people, count):
    """Repeat the whole situation, shifting every nonzero link by the same step."""
    return [
        dict(
            name=key,
            period=str(period),
            index=i,
            count=count,
            min=value,
            max=value + (count - 1) * len(people),
        )
        for i, row in enumerate(people.values())
        for key in ("person_id", "parent_1_id", "parent_2_id")
        for period, value in row[key].items()
        if value
    ]


def _simulation(home, trials, variables, year):
    from policyengine_us import Simulation

    edits = defaultdict(list)
    for i, trial in enumerate(trials):
        if trial:
            members = list(home[variables[trial.name].entity.plural])
            index = i * len(members) + members.index(trial.member)
            value = trial.value
            if isinstance(value, str):
                value = variables[trial.name].possible_values[value].index
            edits[trial.name].append((index, value))
    estimates = {}
    for name, rows in edits.items():
        v = variables[name]
        if v.formulas or v.adds or v.subtracts:
            indices, values = zip(*rows, strict=True)
            estimates[name] = np.array(indices), np.array(values)

    class Copies(Simulation):
        # A situation input replaces a formula for every row. Keep the formula
        # live everywhere except the rows testing that estimate.
        def _run_formula(self, variable, population, period):
            result = super()._run_formula(variable, population, period)
            if variable.name in estimates:
                result = result.copy()
                indices, values = estimates[variable.name]
                result[indices] = values
            return result

    sim = Copies(situation=home | {"axes": [_axes(home["people"], len(trials))]})
    for name, rows in edits.items():
        if name in estimates:
            continue
        v = variables[name]
        data = sim.get_holder(name).default_array()
        for index, value in rows:
            data[index] = value
        if v.definition_period == "month":
            for m in range(1, 13):
                sim.set_input(name, f"{year}-{m:02}", data)
        else:
            p = "ETERNITY" if v.definition_period == "eternity" else year
            sim.set_input(name, p, data)
    ids = sim.calculate("person_id", year)
    if len(set(ids)) != len(ids):
        raise ValueError("Repeated person identifiers")
    return sim


def moves(h, names):
    """Return the moves and the names for which there was no sensible trial."""
    home = _home(h)
    before, variables = _trace(h, names, home)
    trials = [None]
    untried = []
    for name, v in variables.items():
        choices = others(v)
        if not choices:
            untried.append(name)
        for member in home[v.entity.plural]:
            trials.extend(Trial(name, member, value) for value in choices)
    trials.append(None)
    sim = _simulation(home, trials, variables, h.year)
    changes = defaultdict(dict)
    for key, (answer, person, _) in answers_v2.asked(h, names).items():
        total = 0
        for name in answer.variables:
            v = sim.tax_benefit_system.variables[name]
            last = v.definition_period == "month" and answer.kind == "bool"
            result = sim.calculate(name, f"{h.year}-12" if last else h.year)
            rows = np.asarray(result, dtype=float).reshape(len(trials), -1)
            total += rows[:, h.people.index(person)] if person else rows.sum(axis=1)
        if answer.kind == "bool":
            total = (total > 0).astype(float)
        if total[0] != before[key] or total[-1] != before[key]:
            raise ValueError(f"Unchanged copies disagree on {key}")
        for i in np.flatnonzero(abs(total - before[key]) > 0.005):
            changes[i][key] = before[key], float(total[i])
    return [Move(trials[i], changes[i]) for i in sorted(changes)], untried


def covered(h, name) -> bool:
    """Whether the text settles an input, or it's another state's."""
    from policyengine_us.system import system
    from policyengine_us.tools.local_sales_tax_rates import locality_sales_tax_rates

    state = system.variables[name].defined_for
    if state in household_facts_v2.STATES and state != h.state:
        return True
    if name == "combined_sales_tax_rate":
        # Elsewhere the engine has no local rates and takes the state's rate alone.
        official = locality_sales_tax_rates(h.year).state.index
        return h.state in ONE_RATE or h.state in official
    return name in COVERED or name.endswith(ADJUSTMENTS)


def unsaid(h, names):
    """The moves by inputs that the text leaves open. A home with any can't be used."""
    return [m for m in moves(h, names)[0] if not covered(h, m.trial.name)]
