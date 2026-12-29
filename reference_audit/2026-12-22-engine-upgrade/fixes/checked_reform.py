"""The builder with a check of the parameter tree in its reform.

The convention modules this release adds check the engine's published amounts and
the shape of its tables. The first reference sweep is bound to their bytes and to the
builder's, so what they would let through is checked here, on the tree each one is
handed, right before it changes anything: its part of the tree has to be as the engine
loaded it. The check stops the run or changes nothing.

Every script that builds the engine for this release loads the builder here:
sweep_timing.py for a build and for the publication check's sweep,
alternative_values.py, check_defect_still_fixed.py, and board_release.py for the
unlisted-input sweep.

  checked_reform.py build_references_upgrade.py <builder args>
      Runs the builder with that reform. sweep_timing.py starts it this way, after the
      engine check and in the same process.
"""

import importlib.util
import sys
from numbers import Real
from operator import attrgetter
from pathlib import Path

# The part of the parameter tree each module changes.
CORNERS = {
    "latest_c_irs_local_sales_tax_2025": (
        "gov.irs.deductions.itemized.salt_and_real_estate.local_sales_tax_table.tax"
    ),
    "latest_c_ar_published_2026": "gov.states.ar.tax.income.rates.main",
}


def amounts(node, place=()):
    """Every parameter under a node, by the names that lead to it."""
    if hasattr(node, "values_list"):
        yield place, node
    below = dict(getattr(node, "children", {}))
    for row, bracket in enumerate(getattr(node, "brackets", ())):
        below[f"[{row}]"] = bracket
    for name, child in below.items():
        yield from amounts(child, (*place, name))


def carried(parameters, name):
    """A module's part of the tree: each parameter's values and their dates, spelled
    out, so that a flag isn't a number and the name 1 isn't "1"."""
    return {
        repr(place): repr([(at.instant_str, at.value) for at in parameter.values_list])
        for place, parameter in amounts(attrgetter(CORNERS[name])(parameters))
    }


def misread(place, value):
    """Whether a module would take this for something else: a name that isn't text, a
    card flag that isn't plainly false for 2026, an amount that isn't a number."""
    if not all(isinstance(name, str) for name in place):
        return True
    if place == ("use_published_reduction",):
        return value is not False
    if place[:1] in (("reduction",), ("tax_table",)):
        return False  # the module only looks for their names
    return isinstance(value, bool) or not isinstance(value, Real) or value != value


def checked(name, convention, loaded):
    def change(parameters):
        now, before = carried(parameters, name), loaded[name]
        found = sorted(k for k in {**now, **before} if now.get(k) != before.get(k))
        if found:
            raise ValueError(
                f"{name} stops: this changed after the engine loaded it: {found[:5]}"
            )
        found = [
            (place, value)
            for place, parameter in amounts(attrgetter(CORNERS[name])(parameters))
            if misread(place, value := parameter("2026-01-01"))
        ]
        if found:
            raise ValueError(f"{name} stops: it would misread {found[:5]}")
        return convention(parameters)

    return change


def load_builder(name: str, path: Path):
    """The builder as a module whose ported_reform gives the checked reform."""
    spec = importlib.util.spec_from_file_location(name, path)
    builder = importlib.util.module_from_spec(spec)
    sys.modules[name] = builder
    spec.loader.exec_module(builder)
    unchecked = builder.ported_reform

    def ported_reform(fixes_dir):
        ported, loaded = unchecked(fixes_dir), {}
        for name in builder.ADDED_CONVENTIONS:
            added = sys.modules[f"upgrade_{name}"]
            added._convention = checked(name, added._convention, loaded)

        class Checked(ported):
            def apply(self):
                for name in builder.ADDED_CONVENTIONS:
                    loaded[name] = carried(self.parameters, name)
                ported.apply(self)

        return Checked

    builder.ported_reform = ported_reform
    return builder


if __name__ == "__main__":
    sys.argv = sys.argv[1:]
    load_builder("references_build", Path(sys.argv[0])).main()
