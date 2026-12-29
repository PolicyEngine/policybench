"""Arkansas's 2026 income tax schedule, as the 2026 Acts print it.

Rule: a reference rests on amounts published before the 2026-07-03 reference freeze.
Arkansas set its 2026 schedule in Acts 1 and 2 of the 2026 First Extraordinary Session,
section 1, approved 6 May 2026 (A.C.A. 26-51-201(a)(4)). Both Acts print the same one:
  * net income up to $94,700: 0%, 2%, 3%, 3.4% and 3.7%, on the income above $0,
    $5,600, $11,200, $16,000 and $26,400;
  * net income above $94,700: 2% of the first $4,700 and 3.7% of the rest, less a
    bracket adjustment of $290 that falls by $10 with each $100 of income, to $0 above
    $97,600.
The law also raises these bounds each year by the CPI-U for the twelve months to August
(26-51-201(a)(5) and (d)). That figure for 2026 didn't exist on 2026-07-03, so neither
did any raised bound.

Source: Act 1, pages 1 to 3,
https://www.arkleg.state.ar.us/Home/FTPDocument?path=%2FACTS%2F2026S1%2FPublic%2FACT1.pdf
and Act 2, page 2,
https://arkleg.state.ar.us/Home/FTPDocument?path=%2FActs%2F2026S1%2FPublic%2FACT2.pdf#page=2

What the engine carries (policyengine-us 2.247.2):
  * uprating_extensions.py (extend_ar_income_tax_uprating) raises every bound above $0
    for 2026 by a projected CPI-U and rounds it to the nearest $100: $4,700 becomes
    $4,800 and $94,700 becomes $97,500. For 2026 the raised bound replaces the Act's.
  * It leaves the Act's amount readable at 2025: the bounds of the lower schedule were
    the same in 2025, and it copies the others back a year. SCHEDULE is checked there.
  * It doesn't raise the rates or the bracket adjustments. The module checks them and
    leaves them alone.
  * It works out 2026 tax from this schedule, because Arkansas hasn't printed its yearly
    card of raised bounds. The module stops if the engine starts using a card for 2026.
  * It looks the lower schedule's rate and the bracket adjustment up as single amounts:
    each row holds a bound and an `amount`. The high-income rates are marginal ones, a
    bound and a `rate`. Read as another kind, the same numbers would give another tax,
    so the module stops there too (SCALES).

The module checks all of this before it changes anything. It stops by raising Refusal,
which Python still does when it runs with its assertions off.

What it moves: Arkansas income tax before refundable credits, and the engine's estimate
of Arkansas withholding, which uses the lower schedule's rates. Holding the $4,700 bound
adds $1.70 to the tax on net income above the last bracket adjustment. Holding the
others moves the tax only on net income from $5,600 to $100,500.
"""

from policyengine_core.parameters import Parameter, ParameterScale
from policyengine_core.reforms import Reform
from policyengine_core.taxscales import MarginalRateTaxScale, SingleAmountTaxScale

FIX_ID = "latest_c_ar_published_2026"
DESCRIPTION = "Arkansas 2026 income tax schedule as Acts 1 and 2 of 2026 print it"
INFINITE = float("inf")
HIGH_INCOME = 94_700
# Each scale under gov.states.ar.tax.income.rates.main, row by row: the bound in
# dollars, and the rate or adjustment above it for 2026.
SCHEDULE = {
    "rate": (
        (0, 0),
        (5_600, 0.02),
        (11_200, 0.03),
        (16_000, 0.034),
        (26_400, 0.037),
        # Two rows from before 2022, which no income reaches now.
        (INFINITE, None),
        (INFINITE, None),
    ),
    "high_income.rate": ((0, 0.02), (4_700, 0.037)),
    "high_income.bracket_adjustment": tuple(
        (HIGH_INCOME + 100 * row, 290 - 10 * row) for row in range(30)
    ),
}
# How the engine reads each scale, and what a row holds beside its bound.
SCALES = {
    "rate": (SingleAmountTaxScale, "amount"),
    "high_income.rate": (MarginalRateTaxScale, "rate"),
    "high_income.bracket_adjustment": (SingleAmountTaxScale, "amount"),
}
# Everything the engine keeps beside them. A new schedule there would have raised bounds
# this module doesn't know, so it stops.
BESIDE = {
    "": {"high_income", "rate", "reduction", "tax_table", "use_published_reduction"},
    "high_income": {"bracket_adjustment", "rate", "threshold"},
}


class Refusal(Exception):
    """The engine's schedule isn't the one this module was written for."""


def _require(held, *about):
    if not held:
        raise Refusal(f"{FIX_ID} stops: {' '.join(map(str, about))}")


def _child(node, path):
    for name in path.split("."):
        node = node.children[name]
    return node


def _same(carried, value):
    return carried is not None and abs(carried - value) < 1e-9


def _convention(parameters):
    main = parameters.gov.states.ar.tax.income.rates.main
    for path, expected in BESIDE.items():
        carried = set((_child(main, path) if path else main).children)
        changed = sorted(carried ^ expected)
        _require(not changed, path or "main", "gained or lost", changed)
    card = main.children["use_published_reduction"]
    _require(not card("2026-01-01"), "the engine uses a card of raised bounds for 2026")
    path = "high_income.threshold"
    threshold = _child(main, path)
    _require(isinstance(threshold, Parameter), path, "isn't one amount")
    held = [(path, threshold, HIGH_INCOME)]
    for path, rows in SCHEDULE.items():
        scale, (kind, name) = _child(main, path), SCALES[path]
        _require(isinstance(scale, ParameterScale), path, "isn't a scale")
        brackets = scale.brackets
        _require(len(brackets) == len(rows), path, "has", len(brackets), "rows")
        for index, (bracket, (bound, value)) in enumerate(zip(brackets, rows)):
            where, holds = f"{path}[{index}]", sorted(bracket.children)
            _require(holds == sorted(["threshold", name]), where, "holds", holds)
            held.append((where, bracket.children["threshold"], bound))
            if value is None:
                continue
            carried = bracket.children[name]("2026-01-01")
            _require(_same(carried, value), where, "is", carried, "and not", value)
        read = type(scale("2026-01-01"))
        _require(read is kind, path, "is read as a", read.__name__)
    # Every bound is checked before any is changed. The engine raises them from 2026 on
    # and leaves the Act's amount at 2025.
    for path, parameter, bound in held:
        carried = parameter("2025-01-01")
        _require(carried == bound, path, "starts at", carried, "and not", bound)
    for _, parameter, bound in held:
        parameter.update(period="2026", value=bound)
    return parameters


class reform(Reform):
    def apply(self):
        self.modify_parameters(_convention)
