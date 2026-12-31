"""Temporary: what moves Maryland's refundable credits between the systems."""

import numpy as np

from policybench.engine_situation_v2 import published_system, situation
from policybench.household_facts_v2 import engine_inputs
from tests.test_question_v2 import PARENT, whole


def test_trace():
    from policyengine_us import Simulation

    lines = []
    for weeks in (24, 38):
        h = whole(
            "MD",
            {},
            dict(age=25, employment_income=8400)
            | dict(weekly_hours_worked=32, weeks_worked=weeks),
            dict(age=4, relation="child", pre_subsidy_childcare_expenses=2400),
            **PARENT,
        )
        seen = {}
        for steps in (0, -1, 2):
            system = published_system(steps=steps)
            data = situation(h, engine_inputs(h), system.variables)
            sim = Simulation(situation=data, tax_benefit_system=system)
            sim.trace = True
            sim.calculate("state_refundable_credits", 2026)
            found = {}
            for node in sim.tracer.browse_trace():
                found[node.name, str(node.period)] = np.array(node.value).tolist()
                for p in node.parameters:
                    value = getattr(p.value, "tolist", lambda p=p: p.value)()
                    found["P " + p.name, str(p.period)] = str(value)[:80]
            seen[steps] = found
        for name in seen[0]:
            values = [seen[s].get(name) for s in (0, -1, 2)]
            if any(v != values[0] for v in values):
                lines.append(f"{weeks} {name} {values}")
        for name in ("cdcc", "md_refundable_cdcc", "md_refundable_eitc", "md_ctc"):
            lines.append(f"{weeks} {name} {seen[0].get((name, '2026'))}")
    raise AssertionError("TRACE\n" + "\n".join(lines)[:12000])
