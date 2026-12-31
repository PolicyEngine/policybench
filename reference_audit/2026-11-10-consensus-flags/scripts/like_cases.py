"""List every under-65 person the prompts mark as disabled, with their Medicare output.

Reads only the published payload. It shows which facts separate the Medicare
outputs the board excludes, or gives several accepted answers, from the ones it
scores against one answer, so scenario 102 can be compared with like cases.

    python like_cases.py <data.json.gz> <out.json>
"""

import gzip
import json
import re
import sys

PERSON = re.compile(r"(?m)^(Head|Spouse|Child \d+|Dependent \d+):\n((?:- .*\n?)+)")
AGE = re.compile(r"(?m)^- age: (\d+)")
SSDI = "Social Security disability income"


def prompts(node):
    """Yield (scenario id, prompt text) wherever the payload keeps them."""
    for scenario_id, scenario in node["scenarios"].items():
        found = [
            value
            for value in _strings(scenario)
            if "Household:" in value and "- tax year: 2026" in value
        ]
        if not found:
            raise SystemExit(f"no prompt found for {scenario_id}")
        yield scenario_id, found[0]


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)


def main(payload_path: str, out_path: str) -> None:
    with gzip.open(payload_path) as handle:
        payload = json.load(handle)
    payload = payload.get("countries", {}).get("us", payload)
    excluded = {
        (row["scenarioId"], row["variable"]): row["reasonCode"]
        for row in payload["referenceExclusions"]
    }
    accepted = {
        (entry["scenarioId"], variable): values
        for entry in payload.get("referenceReadings") or []
        for variable, values in entry["acceptedValues"].items()
    }
    rows = []
    for scenario_id, prompt in prompts(payload):
        for name, facts in PERSON.findall(prompt):
            age = int(AGE.search(facts).group(1))
            lines = [line[2:].strip() for line in facts.splitlines()]
            listed = [
                line
                for line in lines
                if "disab" in line.lower() or line.startswith("Social Security")
            ]
            if age >= 65 or not any("disab" in line.lower() for line in listed):
                continue
            variable = name.lower().replace(" ", "") + "_medicare_eligible"
            answers = payload["scenarioPredictions"][scenario_id][variable].values()
            (reference,) = {answer["groundTruth"] for answer in answers}
            key = (scenario_id, variable)
            rows.append(
                {
                    "scenario_id": scenario_id,
                    "variable": variable,
                    "age": age,
                    "facts": listed,
                    "lists_ssdi": any(line.startswith(SSDI) for line in listed),
                    "excluded": excluded.get(key),
                    "reference": reference,
                    "accepted_answers": sorted(accepted.get(key, [reference])),
                }
            )
    rows.sort(key=lambda row: (row["scenario_id"], row["variable"]))
    ssdi = [row for row in rows if row["lists_ssdi"]]
    others = [row for row in rows if not row["lists_ssdi"]]
    summary = {
        "people": len(rows),
        "with_ssdi_listed": len(ssdi),
        "with_ssdi_excluded": sum(bool(row["excluded"]) for row in ssdi),
        "with_ssdi_two_answers": sum(
            row["accepted_answers"] == [0, 1] and not row["excluded"] for row in ssdi
        ),
        "without_ssdi": len(others),
        "without_ssdi_only_no_accepted": sum(
            row["accepted_answers"] == [0] and not row["excluded"] for row in others
        ),
    }
    with open(out_path, "w") as handle:
        json.dump({"summary": summary, "rows": rows}, handle, indent=2)
        handle.write("\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main(*sys.argv[1:3])
