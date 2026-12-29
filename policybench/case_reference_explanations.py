"""Reference-computation narratives for each (scenario, variable) case.

For each case in the benchmark, we run the PolicyEngine simulation with the
tracer on, prune the dependency tree to non-zero subtrees, and ask an LLM
to write a 3-5 sentence narrative of how PolicyEngine derived the value.
Results are cached per case in a CSV so re-runs only do new work.

The narrative is keyed by ``(country, scenario_id, variable)`` and is the
*same* for every model — it describes the truth, not a prediction.
"""

from __future__ import annotations

import asyncio
import csv
import json
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Sequence

import litellm
import pandas as pd

from policybench.ground_truth import (
    _pe_variable_for_output,
    get_us_situation_simulation_class,
)
from policybench.redaction import redact
from policybench.saved_csv import read_csv
from policybench.scenarios import scenario_from_dict

REFERENCE_MODEL = "claude-haiku-4-5"
MAX_TOKENS = 500
TEMPERATURE = 0.0
DEFAULT_CONCURRENCY = 8
DEFAULT_YEAR = 2026


@dataclass(frozen=True)
class CaseKey:
    country: str
    scenario_id: str
    variable: str


def _to_python(item):
    if hasattr(item, "item"):
        return item.item()
    return item


def _scalar_repr(item) -> str:
    if isinstance(item, bool):
        return "True" if item else "False"
    if isinstance(item, float):
        return f"{item:.2f}".rstrip("0").rstrip(".") or "0"
    return str(item)


def _value_repr(value) -> str:
    # OpenFisca trace values are numpy arrays of length N (one entry per
    # entity at the variable's level). Length-1 arrays collapse to a scalar
    # — most tax-unit/household variables. Multi-entity arrays render as
    # ``sum (per entity: a, b, ...)`` so the spouse's wages don't silently
    # disappear when summarising a joint household.
    if hasattr(value, "__len__") and not isinstance(value, (str, bytes)):
        items = [_to_python(item) for item in value]
        if len(items) == 0:
            return "[]"
        if len(items) == 1:
            return _scalar_repr(items[0])
        if all(
            isinstance(item, (int, float)) and not isinstance(item, bool)
            for item in items
        ):
            total = sum(items)
            return (
                _scalar_repr(total)
                + " (per entity: "
                + ", ".join(_scalar_repr(item) for item in items)
                + ")"
            )
        return "[" + ", ".join(_scalar_repr(item) for item in items) + "]"
    return _scalar_repr(_to_python(value))


def _is_zero(value) -> bool:
    if hasattr(value, "__len__") and not isinstance(value, (str, bytes)):
        items = [_to_python(item) for item in value]
        if not items:
            return True
        return all(_is_zero(item) for item in items)
    item = _to_python(value)
    if isinstance(item, bool):
        return item is False
    if isinstance(item, (int, float)):
        return item == 0
    return False


def _render_trace(
    node, depth: int = 0, lines: list[str] | None = None, max_depth: int = 8
) -> list[str]:
    if lines is None:
        lines = []
    if depth > max_depth:
        return lines
    if depth > 1 and _is_zero(node.value):
        return lines
    lines.append("  " * depth + node.name + " = " + _value_repr(node.value))
    for child in node.children:
        _render_trace(child, depth + 1, lines, max_depth)
    return lines


def _find_target_tree(roots, target: str):
    for root in roots:
        if root.name == target:
            return root
        match = _find_target_tree(root.children, target)
        if match is not None:
            return match
    return None


def _build_us_trace(scenario_json: str, pe_variable: str, year: int) -> str:
    Simulation = get_us_situation_simulation_class()
    scenario = scenario_from_dict(json.loads(scenario_json))
    sim = Simulation(situation=scenario.to_pe_household())
    sim.trace = True
    sim.calculate(pe_variable, year)
    tree = _find_target_tree(sim.tracer.trees, pe_variable)
    if tree is None:
        raise RuntimeError(f"trace did not produce tree for {pe_variable}")
    return "\n".join(_render_trace(tree))


def _build_us_traces_for_scenario(
    scenario_json: str,
    pe_variables: list[str],
    year: int,
) -> dict[str, str]:
    """Compute traces for many variables on a single simulation.

    Building a fresh ``Simulation`` per ``(scenario, variable)`` is slow
    because the tax/benefit system setup dominates per-call cost. Reusing one
    sim per scenario drops trace generation from hours to a few minutes for
    the full benchmark.
    """
    Simulation = get_us_situation_simulation_class()
    scenario = scenario_from_dict(json.loads(scenario_json))
    sim = Simulation(situation=scenario.to_pe_household())
    sim.trace = True
    traces: dict[str, str] = {}
    for pe_variable in pe_variables:
        sim.tracer.trees.clear()
        sim.calculate(pe_variable, year)
        tree = _find_target_tree(sim.tracer.trees, pe_variable)
        if tree is None:
            traces[pe_variable] = (
                f"[trace unavailable: no tree captured for {pe_variable}]"
            )
            continue
        traces[pe_variable] = "\n".join(_render_trace(tree))
    return traces


class _UKContext:
    """One-time setup for UK narrative generation.

    The UK reference values are produced by the public calibrated transfer
    dataset microsimulation, not a situation-based simulation, because UK
    reference outputs depend on the dataset's benefit-unit and household
    relationships. To narrate using the same numbers, we run the microsim once
    with the tracer on and slice each trace node's vectorised array down to the
    rows that belong to a target household — picking out the per-person,
    per-benunit, and per-household values that contribute to the answer.
    """

    def __init__(self, year: int):
        from policybench.ground_truth import make_uk_transfer_microsimulation
        from policybench.scenarios import get_uk_dataset_path

        self._period = str(year)
        self._sim = make_uk_transfer_microsimulation(get_uk_dataset_path())

        import pandas as _pd

        self._person_hh = _pd.Series(
            self._sim.calculate("person_household_id", self._period, unweighted=True)
        ).astype(int)
        self._person_bu = _pd.Series(
            self._sim.calculate("person_benunit_id", self._period, unweighted=True)
        ).astype(int)
        self._bu_ids = _pd.Series(
            self._sim.calculate("benunit_id", self._period, unweighted=True)
        ).astype(int)
        self._hh_ids = _pd.Series(
            self._sim.calculate("household_id", self._period, unweighted=True)
        ).astype(int)

    def _masks_for(self, household_id: int) -> tuple:
        person_mask = (self._person_hh == household_id).values
        target_bu_ids = set(self._person_bu[person_mask].unique())
        bu_mask = self._bu_ids.isin(target_bu_ids).values
        hh_mask = (self._hh_ids == household_id).values
        return person_mask, bu_mask, hh_mask

    def traces_for_household(
        self,
        household_id: int,
        pe_variables: list[str],
    ) -> dict[str, str]:
        person_mask, bu_mask, hh_mask = self._masks_for(household_id)
        traces: dict[str, str] = {}
        for pe_variable in pe_variables:
            self._sim.trace = True
            self._sim.tracer.trees.clear()
            try:
                self._sim.calculate(pe_variable, self._period, unweighted=True)
            except Exception as exc:
                traces[pe_variable] = (
                    f"[trace unavailable: {type(exc).__name__}: {exc}]"
                )
                continue
            tree = _find_target_tree(self._sim.tracer.trees, pe_variable)
            if tree is None:
                traces[pe_variable] = (
                    f"[trace unavailable: no tree captured for {pe_variable}]"
                )
                continue
            traces[pe_variable] = "\n".join(
                _render_uk_trace(
                    tree,
                    person_mask=person_mask,
                    bu_mask=bu_mask,
                    hh_mask=hh_mask,
                )
            )
        return traces


def _slice_by_mask(
    value,
    person_mask,
    bu_mask,
    hh_mask,
):
    """Return the household-scoped slice of an OpenFisca trace value.

    OpenFisca trace values are numpy arrays sized to the entity the variable
    lives on (persons, benunits, or households). We pick the right mask by
    length so the rendered trace shows only the rows the target household
    contributed to.
    """
    if not hasattr(value, "__len__"):
        return value
    n = len(value)
    if n == len(person_mask):
        return value[person_mask]
    if n == len(bu_mask):
        return value[bu_mask]
    if n == len(hh_mask):
        return value[hh_mask]
    # Fallback: keep the array as-is (rare; some variables live on entities
    # we didn't enumerate).
    return value


def _render_uk_trace(
    node,
    *,
    depth: int = 0,
    lines: list | None = None,
    max_depth: int = 8,
    person_mask=None,
    bu_mask=None,
    hh_mask=None,
):
    if lines is None:
        lines = []
    if depth > max_depth:
        return lines
    sliced = _slice_by_mask(node.value, person_mask, bu_mask, hh_mask)
    if depth > 1 and _is_zero(sliced):
        return lines
    lines.append("  " * depth + node.name + " = " + _value_repr(sliced))
    for child in node.children:
        _render_uk_trace(
            child,
            depth=depth + 1,
            lines=lines,
            max_depth=max_depth,
            person_mask=person_mask,
            bu_mask=bu_mask,
            hh_mask=hh_mask,
        )
    return lines


def _prompt(
    country: str,
    scenario_summary: str,
    variable: str,
    pe_variable: str,
    reference_value: float,
    year: int,
    trace_text: str,
    grounding: str = "",
) -> str:
    intro = (
        "You are summarizing how PolicyEngine derived a tax/benefit value "
        "for a benchmark household."
    )
    instructions = (
        "Write a 3-5 sentence narrative explaining how PolicyEngine arrived "
        "at this value. Reference the most important intermediate quantities "
        "by name and amount. Be concrete and quantitative. Do not editorialize "
        "about model performance; just describe the derivation. Plain prose, "
        "no headers, no bullet lists."
    )
    grounding_block = ""
    if grounding:
        grounding_block = (
            "\nAUTHORITATIVE ENGINE FACTS (the narrative MUST agree with "
            "these; never attribute the result to any other mechanism):\n"
            f"{grounding}\n"
        )
    return f"""{intro}

VARIABLE: {variable} (PolicyEngine variable: {pe_variable})
COUNTRY: {country.upper()}
TAX YEAR: {year}
HOUSEHOLD: {scenario_summary}
REFERENCE VALUE: {reference_value}
{grounding_block}
PolicyEngine computation trace (indented dependency tree, non-zero nodes only):
```
{trace_text}
```

{instructions}
"""


def _scenario_summary(row: pd.Series) -> str:
    country = str(row.get("country", "us")).lower()
    currency = "£" if country == "uk" else "$"
    parts = [str(row["state"])]
    filing_status = row.get("filing_status")
    if isinstance(filing_status, str) and filing_status.strip():
        parts.append(filing_status)
    parts.append(f"{int(row['num_adults'])} adults")
    parts.append(f"{int(row['num_children'])} children")
    parts.append(f"household income ~{currency}{float(row['total_income']):,.0f}")
    return ", ".join(parts)


def _complete(row: dict) -> bool:
    return not row.get("error") and bool((row.get("explanation") or "").strip())


def _load_cache(output_path: Path, journal: Path) -> dict[CaseKey, dict]:
    """Replay interrupted work before deciding which cases still need a writer."""
    rows: dict[CaseKey, dict] = {}

    def remember(row: dict) -> None:
        key = CaseKey(row["country"], row["scenario_id"], row["variable"])
        # A retry replaces a failure. A later failure cannot erase a success.
        if key not in rows or not _complete(rows[key]):
            rows[key] = row

    if output_path.exists():
        with output_path.open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                remember(row)
    if journal.exists():
        with journal.open("rb") as stream:
            for line in stream:
                # Only the final append can be incomplete, even mid-character.
                if line.endswith(b"\n"):
                    remember(json.loads(line))
        if rows:
            with TemporaryDirectory(dir=output_path.parent) as staging:
                staged = Path(staging) / output_path.name
                pd.DataFrame(rows.values()).to_csv(staged, index=False)
                staged.replace(output_path)
        # Replaying after a crash between replace and unlink is idempotent.
        journal.unlink()
    return rows


async def _generate_one(
    semaphore: asyncio.Semaphore,
    country: str,
    scenario_id: str,
    variable: str,
    scenario_summary: str,
    pe_variable: str,
    reference_value: float,
    year: int,
    trace_text: str,
    grounding: str = "",
) -> dict:
    trace = (trace_text or "").strip()
    row = {
        "country": country,
        "scenario_id": scenario_id,
        "variable": variable,
        "reference_value": reference_value,
        "trace_lines": len(trace.splitlines()),
        "explanation": "",
        "error": "",
    }
    if not trace or trace.startswith("[trace unavailable"):
        row["trace_lines"] = 0
        row["error"] = redact(trace) or "[trace unavailable]"
        return row

    async with semaphore:
        prompt = _prompt(
            country,
            scenario_summary,
            variable,
            pe_variable,
            reference_value,
            year,
            trace_text,
            grounding=grounding,
        )
        try:
            response = await litellm.acompletion(
                model=REFERENCE_MODEL,
                messages=[{"role": "user", "content": prompt}],
                temperature=TEMPERATURE,
                max_tokens=MAX_TOKENS,
            )
            content = response.choices[0].message.content
            if not isinstance(content, str):
                raise ValueError("Missing explanation content")
            # Drop a stray leading markdown header before checking for text.
            explanation = content.strip()
            if explanation.startswith("#"):
                explanation = explanation.partition("\n")[2].strip()
            if not explanation:
                raise ValueError("Empty explanation")
            row["explanation"] = explanation
        except Exception as exc:
            row["error"] = redact(f"{type(exc).__name__}: {exc}")
        return row


def _build_trace(country: str, scenario_json: str, variable: str, year: int) -> str:
    if country == "us":
        pe_variable = _pe_variable_for_output(variable, "us")
        return _build_us_trace(scenario_json, pe_variable, year)
    raise NotImplementedError(
        f"Tracer is only wired for US scenarios at the moment; got {country!r}"
    )


def _resolve_pe_variable(country: str, variable: str) -> str:
    return _pe_variable_for_output(variable, country)


def _household_id_for_uk_scenario(scenario_row) -> int:
    sc = json.loads(scenario_row["scenario_json"])
    metadata = sc.get("metadata") or {}
    if "household_id" not in metadata:
        raise ValueError(
            f"UK scenario {scenario_row['scenario_id']} is missing "
            "metadata.household_id"
        )
    return int(metadata["household_id"])


async def _run_batch(
    cases: Sequence[tuple[CaseKey, dict]],
    concurrency: int,
    year: int,
    journal: Path,
) -> int:
    semaphore = asyncio.Semaphore(concurrency)
    tasks = []
    for key, payload in cases:
        tasks.append(
            _generate_one(
                semaphore=semaphore,
                country=key.country,
                scenario_id=key.scenario_id,
                variable=key.variable,
                scenario_summary=payload["scenario_summary"],
                pe_variable=payload["pe_variable"],
                reference_value=payload["reference_value"],
                year=year,
                trace_text=payload["trace_text"],
                grounding=payload.get("grounding", ""),
            )
        )
    errors = 0
    with journal.open("a", encoding="utf-8") as stream:
        for fut in asyncio.as_completed(tasks):
            result = await fut
            stream.write(json.dumps(result) + "\n")
            stream.flush()
            if result["error"]:
                errors += 1
    return errors


def generate_country_explanations(
    country: str,
    run_dir: Path,
    output_path: Path,
    year: int = DEFAULT_YEAR,
    only_wrong: bool = False,
    annotations_dir: Path | None = None,
    concurrency: int = DEFAULT_CONCURRENCY,
    limit: int | None = None,
    grounding_lookup: dict[tuple[str, str], str] | None = None,
) -> Path:
    """Generate reference explanations for a country's cases.

    Append each result to a journal beside the CSV. On completion or restart,
    fold the journal into the CSV and retry only cases without a clean narrative.
    """
    country_dir = run_dir / country
    key_types = {"scenario_id": str, "variable": str}
    scenarios_df = read_csv(country_dir / "scenarios.csv", dtype=key_types)
    ground_truth = read_csv(country_dir / "reference_outputs.csv", dtype=key_types)

    wrong_cases: set[tuple[str, str]] | None = None
    if only_wrong:
        if annotations_dir is None:
            raise ValueError("only_wrong=True requires annotations_dir")
        ann_files = list(annotations_dir.glob(f"{country}_*_annotations.csv"))
        if not ann_files:
            raise FileNotFoundError(
                f"No annotation files for {country!r} under {annotations_dir}"
            )
        ann = pd.concat(
            [read_csv(f, dtype=key_types) for f in ann_files], ignore_index=True
        )
        wrong_cases = set(zip(ann["scenario_id"], ann["variable"]))

    journal = output_path.with_suffix(output_path.suffix + ".pending.jsonl")
    cache = _load_cache(output_path, journal)
    existing = {key for key, row in cache.items() if _complete(row)}
    scenarios_by_id = {row["scenario_id"]: row for _, row in scenarios_df.iterrows()}

    # Group cases by scenario so we only build one ``Simulation`` per
    # scenario rather than per case. Building a fresh sim is the dominant
    # per-call cost, so this is a >10x speedup.
    cases_by_scenario: dict[str, list[tuple[CaseKey, dict]]] = {}
    skipped_missing_scenario = 0
    for _, row in ground_truth.iterrows():
        scenario_id = row["scenario_id"]
        variable = row["variable"]
        key = CaseKey(country=country, scenario_id=scenario_id, variable=variable)
        if key in existing:
            continue
        if wrong_cases is not None and (scenario_id, variable) not in wrong_cases:
            continue
        scenario_row = scenarios_by_id.get(scenario_id)
        if scenario_row is None:
            skipped_missing_scenario += 1
            continue
        cases_by_scenario.setdefault(scenario_id, []).append(
            (
                key,
                {
                    "scenario_row": scenario_row,
                    "variable": variable,
                    "reference_value": float(row["value"]),
                },
            )
        )

    # UK narration shares one microsim across all scenarios; load lazily so
    # US runs don't pay the cost.
    uk_context: _UKContext | None = None
    if country == "uk" and cases_by_scenario:
        uk_context = _UKContext(year)

    todo: list[tuple[CaseKey, dict]] = []
    for scenario_id, scenario_cases in cases_by_scenario.items():
        scenario_row = scenario_cases[0][1]["scenario_row"]
        pe_variable_map = {
            payload["variable"]: _resolve_pe_variable(country, payload["variable"])
            for _, payload in scenario_cases
        }
        try:
            if country == "us":
                traces = _build_us_traces_for_scenario(
                    scenario_row["scenario_json"],
                    list(pe_variable_map.values()),
                    year,
                )
            elif country == "uk":
                assert uk_context is not None
                traces = uk_context.traces_for_household(
                    _household_id_for_uk_scenario(scenario_row),
                    list(pe_variable_map.values()),
                )
            else:
                raise NotImplementedError(
                    f"Tracer is only wired for US/UK; got {country!r}"
                )
        except Exception as exc:
            traces = {}
            error_text = f"[trace unavailable: {type(exc).__name__}: {exc}]"
            for pe_variable in pe_variable_map.values():
                traces[pe_variable] = error_text
        for key, payload in scenario_cases:
            pe_variable = pe_variable_map[payload["variable"]]
            todo.append(
                (
                    key,
                    {
                        "scenario_summary": _scenario_summary(scenario_row),
                        "pe_variable": pe_variable,
                        "reference_value": payload["reference_value"],
                        "trace_text": traces.get(pe_variable, "[trace unavailable]"),
                        "grounding": (grounding_lookup or {}).get(
                            (key.scenario_id, key.variable), ""
                        ),
                    },
                )
            )
            if limit is not None and len(todo) >= limit:
                break
        if limit is not None and len(todo) >= limit:
            break

    print(
        f"{country}: {len(todo)} cases to generate "
        f"({len(existing)} already cached, "
        f"{skipped_missing_scenario} missing scenarios)"
    )
    if not todo:
        return output_path

    output_path.parent.mkdir(parents=True, exist_ok=True)
    errors = asyncio.run(_run_batch(todo, concurrency, year, journal))
    _load_cache(output_path, journal)
    print(
        f"{country}: wrote {len(todo) - errors} new explanations "
        f"({errors} pending) to {output_path}"
    )
    return output_path


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run-dir",
        required=True,
        help="Full-run directory containing country subdirectories.",
    )
    parser.add_argument(
        "--country", action="append", default=None, help="Country code (repeat to add)."
    )
    parser.add_argument(
        "--output-dir",
        default="annotations/us_full_run_20260612_policyengine_4_16_1_populace",
        help="Destination directory for the explanations CSVs.",
    )
    parser.add_argument("--year", type=int, default=DEFAULT_YEAR)
    parser.add_argument(
        "--only-wrong",
        action="store_true",
        help="Only generate for cases with at least one wrong prediction.",
    )
    parser.add_argument(
        "--annotations-dir",
        default=None,
        help="Annotations directory (required with --only-wrong).",
    )
    parser.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY)
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Cap the number of new cases generated per country (smoke test).",
    )
    args = parser.parse_args()

    run_dir = Path(args.run_dir)
    output_dir = Path(args.output_dir)
    countries = args.country or ["us"]
    annotations_dir = Path(args.annotations_dir) if args.annotations_dir else None
    for country in countries:
        output_path = output_dir / f"{country}_case_reference_explanations.csv"
        generate_country_explanations(
            country=country,
            run_dir=run_dir,
            output_path=output_path,
            year=args.year,
            only_wrong=args.only_wrong,
            annotations_dir=annotations_dir,
            concurrency=args.concurrency,
            limit=args.limit,
        )


if __name__ == "__main__":
    main()
