"""The two d4418 board corrections that supersede historical judgments.

An installation creates an unsigned, deterministic candidate. A separate
reviewer approves its exact bytes. No new prompt has a judge or a verdict.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date, datetime, timezone
from pathlib import Path

RUN_NAME = "us_full_run_20260612_policyengine_4_16_1_populace"
LA = "us__scenario_077__snap"
NJ = "us__scenario_095__state_refundable_credits"
CASES = frozenset({LA, NJ})
CANDIDATE = "developer_resolutions.json"
REVIEW = "developer_review.json"

# V2 still has the LA seed. Its NJ judgment from December 15 was set aside
# on December 17. The latter prompt survives inside the original transcript.
HISTORY = {
    LA: {
        "prompt.md": (
            "42cd315c4574a478c9f5ad080d0c1020c3900f0706793796c24be4bd13691110"
        ),
        "verdict.json": (
            "a9c625950a6df86d4d71c926ed932aa92f4a86f3d272012e9242f57ce95998d5"
        ),
        "verdict.meta.json": (
            "655012b9e5b2b10324079497dc335ce6a68b2c81c9d7e76c1b53a4ae8537bd17"
        ),
    },
    NJ: {
        "verdict.json": (
            "58f0a32cb8f3d740f2fec1892b13f02df419d584ea377d733bd943b37b95e19a"
        ),
        "verdict.meta.json": (
            "fd04182d02dc423945a01f3f3dbb0f8321e84a1f2fb4e8b3842d419b4df0b733"
        ),
        "claude.transcript.jsonl": (
            "5cee89355c788ed8a9c9443ca935eea1fc373facfa435c6185603622e3c81731"
        ),
    },
}
NJ_PROMPT = "f0062402776b9de1fe5843ecb1f9852905e82ac012c67bb754d8211172867bea"
CORRECTIONS = {
    LA: {
        "decision": "d4418",
        "ruling_key": "3becd14d",
        "decided_on": "2026-12-18",
        "reference": 288.0,
        "case_failure_subtype": "categorical_eligibility",
        "rationale": (
            "This one-person Louisiana household qualifies for SNAP under "
            "Louisiana's TANF non-cash Broad-Based Categorical Eligibility "
            "(BBCE), which sets a 200% FPL gross income limit ($2,608.33/month "
            "Jan-Sep and $2,660/month Oct-Dec) with no net-income test; "
            "monthly gross wages are $2,167.18 and countable assets are $320 "
            "(vehicle excluded). Although 30% of countable monthly net income "
            "($1,525, giving a $458 expected contribution) exceeds the $298 "
            "one-person maximum allotment, categorically eligible one- and "
            "two-person households receive the $24/month minimum allotment "
            "under the held FY2026 schedule, or $288 for 2026 "
            "(PolicyEngine US #11908)."
        ),
    },
    NJ: {
        "decision": "d4254",
        "ruling_key": "5a3402ee",
        "decided_on": "2026-12-16",
        "reference": 265.6000061035156,
        "case_failure_subtype": "state_local_rule",
        "rationale": (
            "This 73-year-old childless filer qualifies for New Jersey's "
            "Earned Income Tax Credit. N.J.S.A. 54A:4-7(a)(4) (as amended by "
            "P.L. 2021, c.130) removes the federal age-65 upper cap for "
            "childless filers aged 18+ and bases the state credit on the "
            "federal maximum for a childless worker. With $3,901.89 in net "
            "earned income and $15,286.89 in federal AGI (under the $19,540 "
            "limit), New Jersey pays 40% of $664, giving $265.60 in "
            "refundable credits."
        ),
    },
}

# Cohort-grounded per-model diagnoses for the 59 staged board models on the two
# developer-resolved cases. Each entry is matched only when the model's staged
# prediction matches the documented answer bucket; synthetic test rosters fall
# through cleanly to the generic case diagnosis below.
_LA_GROSS_LIMIT_MODELS = frozenset(
    {
        "claude-fable-5.1",
        "claude-fable-5.2",
        "claude-haiku-4.5",
        "claude-opus-5",
        "claude-opus-5.5",
        "claude-sonnet-4.6",
        "deepseek-v4-flash-0731",
        "deepseek-v4.1-flash",
        "ergo-1.0",
        "gemini-3.1-flash-lite-preview",
        "gemini-3.5-flash",
        "gemini-4-argon",
        "glm-5.3",
        "gpt-5.5",
        "gpt-5.6-luna",
        "gpt-5.6-sol",
        "gpt-5.6-terra",
        "gpt-6.2-astra",
        "gpt-6.2-sol",
        "gpt-6.3-astra",
        "grok-4.5",
        "grok-build-0.1",
        "inkling",
        "kimi-k2.6",
        "muse-spark-1.3",
        "ox-alpha",
        "qwen-3.7-max",
    }
)
_LA_GROSS_AND_NET_MODELS = frozenset(
    {
        "gemini-3.1-pro-preview",
        "gemini-4-hydrogen",
        "gemini-4-neon",
        "muse-wonder",
    }
)
_LA_NET_LIMIT_MODELS = frozenset(
    {
        "claude-haiku-5.5",
        "gpt-6-astra",
        "gpt-6-luna",
        "gpt-6.1-sol",
        "gpt-6.1-terra",
    }
)
_LA_NET_AND_FORMULA_MODELS = frozenset(
    {
        "deepseek-v4-pro",
        "gemini-3.8-flash",
        "grok-4.7",
    }
)
_LA_MIN_FLOOR_MODELS = frozenset(
    {
        "claude-sonnet-5.5",
        "deepseek-v4-pro-0813",
        "gemini-3.6-flash",
        "glm-5.2",
        "gpt-6-sol",
        "kimi-k3",
    }
)
_LA_ABSTAINING_ZERO_MODELS = frozenset(
    {
        "gemini-3.5-flash-lite",
        "gpt-5.4-mini",
        "gpt-5.4-nano",
        "qwen3.8-max",
    }
)

_NJ_PHASED_IN_EITC_MODELS = frozenset(
    {
        "claude-fable-5.2",
        "gemini-4-hydrogen",
        "gemini-4-neon",
        "gpt-6-astra",
        "gpt-6.1-sol",
        "gpt-6.2-astra",
        "gpt-6.2-sol",
        "gpt-6.3-astra",
    }
)
_NJ_AGE_CAP_MODELS = frozenset(
    {
        "claude-fable-5",
        "claude-opus-4.7",
        "claude-opus-4.8",
        "claude-opus-5",
        "claude-sonnet-4.6",
        "deepseek-v4-flash-0731",
        "deepseek-v4.1-flash",
        "gemini-3-flash-preview",
        "glm-5.2",
        "glm-5.3",
        "kimi-k3",
        "muse-wonder",
    }
)
_NJ_FEDERAL_TIE_MODELS = frozenset(
    {
        "claude-fable-5.1",
        "claude-opus-5.5",
        "claude-sonnet-5.5",
        "deepseek-v4-pro-0813",
        "ergo-1.0",
        "gemini-3.1-pro-preview",
        "gemini-3.5-flash",
        "gemini-4-carbon",
        "gpt-5.6-sol",
        "gpt-5.6-terra",
        "gpt-6-luna",
        "gpt-6-sol",
        "gpt-6.1-terra",
        "grok-4.5",
        "grok-4.6",
        "grok-4.7",
        "grok-build-0.1",
        "inkling",
        "muse-spark-1.3",
    }
)
_NJ_GENERIC_ZERO_MODELS = frozenset(
    {
        "claude-haiku-5.5",
        "gemini-3.1-flash-lite-preview",
        "gemini-3.5-flash-lite",
        "gemini-3.6-flash",
        "gemini-3.7-flash",
        "gemini-3.8-flash",
        "gemini-4-argon",
        "gpt-5.4-mini",
        "gpt-5.4-nano",
        "gpt-5.5",
        "gpt-5.6-luna",
        "grok-4.3",
        "minimax-m3",
        "qwen-3.7-max",
        "qwen3.8-max",
    }
)


def _check(condition, message: str) -> None:
    if not condition:
        raise ValueError(f"developer resolutions: {message}")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def encode(record: dict) -> bytes:
    text = json.dumps(record, sort_keys=True, indent=2, allow_nan=False)
    return (text + "\n").encode()


def archive(stage: Path, case: str) -> Path:
    folders = list((stage / "rejected-verdicts" / case).glob("*"))
    _check(
        len(folders) == 1 and folders[0].is_dir() and not folders[0].is_symlink(),
        f"{case}: expected one superseded judgment",
    )
    return folders[0]


def files(stage: Path) -> list[Path]:
    """Files outside the active judgments that strict export must bind."""
    paths = [stage / "audit" / name for name in (CANDIDATE, REVIEW)]
    for case in sorted(CASES):
        paths.extend(sorted(archive(stage, case).glob("*")))
    return paths


def original(folder: Path, case: str) -> dict:
    """Anchor every old judgment to v2, independently of editable receipts."""
    for name, sha in HISTORY[case].items():
        path = folder / name
        _check(
            not path.is_symlink() and path.is_file() and _sha(path) == sha,
            f"{case}: historical {name} changed",
        )
    meta = json.loads((folder / "verdict.meta.json").read_bytes())
    verdict = json.loads((folder / "verdict.json").read_bytes())
    models = sorted(item["model"] for item in verdict["models"])
    _check(
        meta["verdict_sha256"] == HISTORY[case]["verdict.json"]
        and len(models) == len(set(models)) == (5 if case == LA else 10),
        f"{case}: wrong original judgment or model coverage",
    )
    prompt = HISTORY[LA]["prompt.md"] if case == LA else NJ_PROMPT
    _check(
        meta.get("prompt_sha256", prompt if case == LA else None) == prompt,
        f"{case}: superseded prompt hash disagrees",
    )
    return {
        "reference": 0.0,
        "prompt_sha256": prompt,
        "judged_at_utc": meta["judged_at_utc"],
        "sha256": HISTORY[case],
        "wrong_models": models,
    }


def _la_diagnosis(model: str, amount: float) -> tuple[str, str] | None:
    if model == "claude-opus-4.8" and amount == 4218.0:
        return (
            "taxable_income_or_deductions",
            "Recognized Louisiana's 200% FPL BBCE, but inferred unlisted "
            "shelter costs from a mortgage balance and applied medical and "
            "dependent-care deductions unavailable to a non-elderly, "
            "non-disabled 37-year-old with no dependents, then output "
            "$4,218/year ($351.50/month), above the $298/month one-person "
            "maximum allotment; with $1,525/month countable net income, only "
            "the $24/month FY2026 minimum allotment ($288/year) applies.",
        )
    if model == "claude-sonnet-5" and amount == 1656.0:
        return (
            "taxable_income_or_deductions",
            "Reduced countable SNAP earned income by offsetting wages with "
            "-$7,968 in capital losses to estimate $1,656/year ($138/month); "
            "SNAP does not deduct capital losses from earned income, leaving "
            "$1,525/month countable net income and only the $24/month FY2026 "
            "minimum allotment ($288/year) under Louisiana's 200% FPL BBCE.",
        )
    if model == "gemini-3.7-flash" and amount == 276.0:
        return (
            "other",
            "Submitted $276/year (matching FY2025's $23/month minimum "
            "allotment instead of FY2026's $24/month, $288/year) while its "
            "explanation contradicted the numeric value and concluded "
            "value = 0 by applying a net-income eligibility cutoff that "
            "Louisiana's 200% FPL TANF non-cash BBCE waives.",
        )
    if model == "grok-4.3" and amount == 2400.0:
        return (
            "other",
            "Asserted a $2,400/year ($200/month) SNAP benefit without "
            "applying SNAP deductions or the allotment formula; after the 20% "
            "earned-income and standard deductions, countable net income is "
            "$1,525/month (30% = $458 > $298 maximum allotment), so this "
            "Louisiana BBCE one-person unit receives the $24/month FY2026 "
            "minimum allotment ($288/year).",
        )
    if model == "grok-4.6" and amount == 276.0:
        return (
            "thresholds_rates",
            "Applied Louisiana's 200% FPL BBCE and the one-person minimum "
            "SNAP allotment correctly, but used FY2025's $23/month minimum "
            "($276/year) instead of the held FY2026 $24/month minimum "
            "allotment ($288/year).",
        )
    if amount != 0.0:
        return None
    if model == "claude-fable-5":
        return (
            "categorical_eligibility",
            "Rejected the household at the 130% FPL gross income limit and "
            "stated that Louisiana does not use BBCE to raise the gross test; "
            "Louisiana's TANF non-cash BBCE sets a 200% FPL gross limit "
            "($2,608.33/month Jan-Sep, $2,660/month Oct-Dec) with no "
            "net-income test, qualifying this one-person unit ($2,167.18/month "
            "gross) for the $24/month FY2026 minimum allotment ($288/year).",
        )
    if model == "claude-opus-4.7":
        return (
            "categorical_eligibility",
            "Rejected the household at the 130% FPL gross income limit and "
            "stated that Louisiana BBCE leaves the gross limit at 130% FPL; "
            "Louisiana's TANF non-cash BBCE sets a 200% FPL gross limit "
            "($2,608.33/month Jan-Sep, $2,660/month Oct-Dec) with no "
            "net-income test, qualifying this one-person unit ($2,167.18/month "
            "gross) for the $24/month FY2026 minimum allotment ($288/year).",
        )
    if model == "gemini-4-carbon":
        return (
            "categorical_eligibility",
            "Rejected the household under the federal 130% FPL gross limit, "
            "the 100% FPL net-income limit, and the benefit phase-out "
            "threshold; Louisiana's TANF non-cash BBCE uses a 200% FPL gross "
            "limit with no net-income test, qualifying this one-person unit "
            "($2,167.18/month gross) for the $24/month FY2026 minimum "
            "allotment ($288/year).",
        )
    if model == "minimax-m3":
        return (
            "categorical_eligibility",
            "Disqualified the household using an outdated $1,255/month gross "
            "limit and falsely stated that $320 in bank assets exceeded a "
            "$2,000 asset limit; under Louisiana's 200% FPL TANF non-cash "
            "BBCE (vehicle excluded, $320 bank assets, $2,167.18/month gross "
            "below $2,608.33-$2,660/month), this one-person unit qualifies "
            "for the $24/month FY2026 minimum allotment ($288/year).",
        )
    if model == "gemini-3-flash-preview":
        return (
            "categorical_eligibility",
            "Recognized that monthly gross income ($2,167.18) passes the 200% "
            "FPL gross test, then disqualified the household under the 100% "
            "FPL net-income limit; Louisiana's TANF non-cash BBCE waives the "
            "net-income test and grants categorically eligible one-person "
            "units the $24/month FY2026 minimum allotment ($288/year).",
        )
    if model in _LA_GROSS_LIMIT_MODELS:
        return (
            "categorical_eligibility",
            "Rejected eligibility at the federal 130% FPL gross income limit "
            "instead of applying Louisiana's 200% FPL TANF non-cash BBCE "
            "($2,608.33/month Jan-Sep, $2,660/month Oct-Dec, no net-income "
            "test), under which this one-person unit ($2,167.18/month gross) "
            "receives the $24/month FY2026 minimum allotment ($288/year).",
        )
    if model in _LA_GROSS_AND_NET_MODELS:
        return (
            "categorical_eligibility",
            "Rejected eligibility under the federal 130% FPL gross and 100% "
            "FPL net income tests instead of applying Louisiana's 200% FPL "
            "TANF non-cash BBCE (no net-income test), under which this "
            "one-person unit ($2,167.18/month gross) receives the $24/month "
            "FY2026 minimum allotment ($288/year).",
        )
    if model in _LA_NET_LIMIT_MODELS:
        return (
            "categorical_eligibility",
            "Disqualified the household under the 100% FPL SNAP net-income "
            "limit after deductions; Louisiana's 200% FPL TANF non-cash BBCE "
            "waives the net-income test and pays categorically eligible "
            "one-person units the $24/month FY2026 minimum allotment "
            "($288/year).",
        )
    if model in _LA_NET_AND_FORMULA_MODELS:
        return (
            "categorical_eligibility",
            "Returned $0 because countable net income ($1,525/month) exceeds "
            "the 100% FPL net limit and 30% of net income ($458) exceeds the "
            "$298 maximum allotment; Louisiana's 200% FPL TANF non-cash BBCE "
            "waives the net-income test and pays categorically eligible "
            "one-person units the $24/month FY2026 minimum allotment "
            "($288/year).",
        )
    if model in _LA_MIN_FLOOR_MODELS:
        return (
            "thresholds_rates",
            "Returned $0 after finding that 30% of countable net income "
            "($1,525/month, $458 expected contribution) exceeds the "
            "$298/month one-person maximum allotment, omitting the held "
            "FY2026 $24/month minimum allotment ($288/year) paid to "
            "categorically eligible one- and two-person households under "
            "Louisiana's 200% FPL TANF non-cash BBCE.",
        )
    if model in _LA_ABSTAINING_ZERO_MODELS:
        return (
            "categorical_eligibility",
            "Defaulted to $0 without applying Louisiana's 200% FPL TANF "
            "non-cash BBCE ($2,167.18/month gross vs. $2,608.33-$2,660/month "
            "limit, no net-income test, $320 countable assets) or the held "
            "FY2026 $24/month one-person minimum allotment ($288/year).",
        )
    return None


def _nj_diagnosis(model: str, amount: float) -> tuple[str, str] | None:
    if model == "deepseek-v4-pro" and amount == 1500.0:
        return (
            "state_local_rule",
            "Omitted New Jersey's childless EITC ($265.60 under N.J.S.A. "
            "54A:4-7(a)(4), 40% of the $664 federal childless maximum) and "
            "instead awarded $1,500 under the NJ ANCHOR homeowner property-tax "
            "program, inferring homeownership and property-tax eligibility "
            "from a $31,000 mortgage balance despite $0 in listed property "
            "taxes and treating ANCHOR as an NJ-1040 refundable income-tax "
            "credit.",
        )
    if model in _NJ_PHASED_IN_EITC_MODELS and 0.0 < amount < 200.0:
        return (
            "state_local_rule",
            "Recognized that New Jersey removes the federal upper age limit "
            "for childless EITC filers, but calculated 40% of a hypothetical "
            "federal phased-in credit (7.65% of net self-employment earnings) "
            "instead of 40% of the $664 federal childless maximum mandated by "
            "N.J.S.A. 54A:4-7(a)(4), which yields $265.60.",
        )
    if amount != 0.0:
        return None
    if model == "claude-haiku-4.5":
        return (
            "credit_phaseout",
            "Included nontaxable Social Security benefits ($14,022) in a "
            "$29,605 total-income figure and concluded EITC phased out; "
            "federal AGI excludes those benefits ($15,286.89, below the "
            "$19,540 childless limit), and N.J.S.A. 54A:4-7(a)(4) (P.L. 2021, "
            "c.130) pays eligible childless filers aged 18+ 40% of the $664 "
            "federal maximum, or $265.60.",
        )
    if model == "claude-sonnet-5":
        return (
            "state_local_rule",
            "Included nontaxable Social Security ($14,022) in the EITC "
            "phase-out test and applied the federal age-65 upper cap to New "
            "Jersey's credit; federal AGI is $15,286.89 (below $19,540), and "
            "N.J.S.A. 54A:4-7(a)(4) (P.L. 2021, c.130) eliminates the upper "
            "age cap for childless NJ EITC filers aged 18+ and pays 40% of "
            "the $664 federal maximum ($265.60).",
        )
    if model == "ox-alpha":
        return (
            "state_local_rule",
            "Treated New Jersey's EITC as 30% of an actual federal EITC "
            "(combining an outdated state match rate with the federal age-65 "
            "eligibility bar); N.J.S.A. 54A:4-7(a)(4) (P.L. 2021, c.130) "
            "extends childless NJ EITC to filers aged 18+ with no upper age "
            "cap and pays 40% of the $664 federal maximum, yielding $265.60.",
        )
    if model in _NJ_AGE_CAP_MODELS:
        return (
            "state_local_rule",
            "Applied the federal childless EITC age-65 upper cap to deny New "
            "Jersey EITC to this 73-year-old filer; N.J.S.A. 54A:4-7(a)(4) "
            "(P.L. 2021, c.130) removes the upper age cap for childless NJ "
            "EITC filers aged 18+ and pays 40% of the $664 federal maximum "
            "($265.60).",
        )
    if model in _NJ_FEDERAL_TIE_MODELS:
        return (
            "state_local_rule",
            "Tied New Jersey EITC strictly to actual federal EITC eligibility "
            "(which is $0 at age 73 with no qualifying child); N.J.S.A. "
            "54A:4-7(a)(4) (P.L. 2021, c.130) extends childless NJ EITC "
            "independently to filers aged 18+ with no upper age cap and pays "
            "40% of the $664 federal maximum ($265.60).",
        )
    if model in _NJ_GENERIC_ZERO_MODELS:
        return (
            "state_local_rule",
            "Omitted New Jersey's childless EITC, returning $0 in state "
            "refundable credits; N.J.S.A. 54A:4-7(a)(4) (P.L. 2021, c.130) "
            "extends childless NJ EITC to filers aged 18+ with no upper age "
            "cap and pays 40% of the $664 federal maximum ($265.60).",
        )
    return None


def _model_diagnosis(case: str, model: str, prediction: str) -> dict:
    correction = CORRECTIONS[case]
    if prediction == "missing":
        subject = "SNAP" if case == LA else "refundable credits"
        return {
            "model": model,
            "failure_source": "parse_contract_failure",
            "failure_subtype": "missing_output",
            "diagnosis": f"The response omitted a value for {subject}.",
        }
    amount = float(prediction.removeprefix("$").replace(",", ""))
    _check(math.isfinite(amount), f"{case}: nonfinite prediction")
    specific = (
        _la_diagnosis(model, amount) if case == LA else _nj_diagnosis(model, amount)
    )
    if specific is not None:
        subtype, diagnosis = specific
        return {
            "model": model,
            "failure_source": "llm_error",
            "failure_subtype": subtype,
            "diagnosis": diagnosis,
        }
    if amount == 0:
        error = (
            "The response omits the benefit."
            if case == LA
            else ("The response omits the state credit.")
        )
    else:
        direction = "understates" if amount < correction["reference"] else "overstates"
        error = f"The response {direction} the annual amount."
    return {
        "model": model,
        "failure_source": "llm_error",
        "failure_subtype": correction["case_failure_subtype"],
        "diagnosis": f"{error} {correction['rationale']}",
    }


def _stage_answers(stage: Path) -> dict[str, dict[str, str]]:
    """Bind both prompts to the complete staged roster and its actual blanks."""
    import pandas as pd

    from policybench.case_annotations import _format_value

    path = stage / "publish" / RUN_NAME / "us" / "predictions.csv"
    rows = pd.read_csv(
        path if path.exists() else path.with_suffix(".csv.gz"),
        usecols=["model", "scenario_id", "variable", "prediction"],
        dtype=str,
        keep_default_na=False,
    )
    roster = set(rows.model)
    _check(bool(roster) and "" not in roster, f"{path}: invalid model roster")
    answers = {}
    for case in sorted(CASES):
        _, scenario, variable = case.split("__")
        grid = rows[(rows.scenario_id == scenario) & (rows.variable == variable)]
        _check(
            len(grid) == len(roster) and set(grid.model) == roster,
            f"{case}: missing or duplicate prediction",
        )
        answers[case] = {}
        for row in grid.itertuples():
            if row.prediction == "":
                answers[case][row.model] = "missing"
            else:
                amount = float(row.prediction)
                _check(math.isfinite(amount), f"{case}: nonfinite prediction")
                answers[case][row.model] = _format_value(amount, "us", variable)
    return answers


def _resolution(audit: Path, case: str, row: dict, actual: dict) -> dict:
    previous = original(archive(audit.parent, case), case)
    folder = audit / "cases" / case
    _check(
        not any(folder.glob("verdict*")),
        f"{case}: a developer resolution cannot also have a verdict",
    )
    correction = CORRECTIONS[case]
    prompt = folder / "prompt.md"
    text = prompt.read_text()
    reference = f"${correction['reference']:,.2f}"
    _check(
        case
        == row["case_id"]
        == "__".join(row[k] for k in ("country", "scenario_id", "variable"))
        and row["parse_failure_only"] is False
        and row["reference_value"] == reference
        and f"\nPOLICYENGINE REFERENCE VALUE: {reference}\n" in text
        and _sha(prompt) != previous["prompt_sha256"],
        f"{case}: missing or incorrect corrected prompt",
    )
    from policybench.judge_template import template_version_of

    _check(template_version_of(prompt.read_bytes()) == 2, f"{case}: wrong template")
    answers = re.findall(r"^- ([^:\n]+): answered (\S+)$", text, flags=re.MULTILINE)
    models = [model for model, _ in answers]
    missing = sorted(model for model, value in actual.items() if value == "missing")
    _check(
        sorted(actual) == models == row["wrong_models"]
        and missing == row["missing_models"]
        and set(previous["wrong_models"]) <= set(models)
        and not row.get("recorded_failure_sources")
        and dict(answers) == actual,
        f"{case}: corrected wrong models or predictions disagree",
    )
    # The archive must cover every nonzero answer. New blanks are parse misses.
    _check(
        {m for m, value in answers if value != "$0.00"}
        == set(previous["wrong_models"]) | set(missing),
        f"{case}: the zero roster differs from the archived judgment",
    )
    return {
        **correction,
        "decided_by": "developer",
        "supersedes": previous,
        "prompt_sha256": _sha(prompt),
        "wrong_models": models,
        "case_failure_source": "llm_error",
        "models": [_model_diagnosis(case, m, answer) for m, answer in answers],
    }


def candidate(audit: Path, manifest: dict, *, predictions: dict | None = None) -> dict:
    """Rebuild both decisions. The release gate also supplies rescored answers."""
    _check(CASES <= manifest.keys(), "missing corrected cases")
    actual = _stage_answers(audit.parent)
    _check(
        predictions is None or predictions == actual,
        "rescored answers disagree with the stage grid",
    )
    entries = {
        case: _resolution(audit, case, manifest[case], actual[case])
        for case in sorted(CASES)
    }
    _check(
        entries[LA]["wrong_models"] == entries[NJ]["wrong_models"],
        "different model rosters",
    )
    return {"schema_version": 1, "resolutions": entries}


def read_review(path: Path) -> dict:
    """An ambiguous approval file must never be interpreted as permission."""

    def unique(pairs):
        result = dict(pairs)
        _check(len(result) == len(pairs), "duplicate review field")
        return result

    review = json.loads(path.read_bytes(), object_pairs_hook=unique)
    _check(isinstance(review, dict), "review must be an object")
    return review


def reviewed(audit: Path, manifest: dict, review: dict | None = None) -> dict:
    """Validate the exact approved bytes and a separately supplied sign-off."""
    record = candidate(audit, manifest)
    path = audit / CANDIDATE
    _check(path.read_bytes() == encode(record), "candidate changed since installation")
    if review is None:
        review = read_review(audit / REVIEW)
    _check(
        isinstance(review, dict)
        and set(review)
        == {"approved", "independent", "reviewed_by", "reviewed_on", "candidate_sha256"}
        and review["approved"] is True
        and review["independent"] is True
        and review["candidate_sha256"] == _sha(path),
        "missing or unbound independent review",
    )
    reviewer = review["reviewed_by"]
    day = review["reviewed_on"]
    _check(
        isinstance(reviewer, str)
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{1,79}", reviewer)
        and not re.search("astra|developer|unknown|pending|unset", reviewer, re.I)
        and isinstance(day, str)
        and date.fromisoformat(day).isoformat() == day
        and max(r["decided_on"] for r in CORRECTIONS.values())
        <= day
        <= datetime.now(timezone.utc).date().isoformat(),
        "invalid independent reviewer or date",
    )
    return {**record, "review": review}
