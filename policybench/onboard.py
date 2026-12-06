"""Onboarding gauntlet: probe a new model's serving stack, emit a ModelCard.

Everything that cost debugging cycles during the 2026-07 open-weight
expansion is a cheap, automatable probe:

1. Forced tool call at 3 variables — Moonshot and Alibaba reject
   ``tool_choice`` outright in thinking mode, and some marketplace hosts
   accept it then reason to the token ceiling without emitting the call.
2. JSON contract at 3 variables — the fallback contract.
3. The surviving contract at 16 variables (whole-scenario shape) — GLM
   reasoned to the ceiling here in both contracts; Kimi overflowed the JSON
   document with its reasoning stream. This probe is the scoring gate:
   every model must answer the canonical whole-scenario prompt, so a
   failure here means the model is listed as not scorable, never chunked.
   (Cards predating this rule keep their chunked treatments; an earlier
   comparison found chunking made little scoring difference.)
4. Latency and token appetite from the probes — models whose calls push the
   default timeout get a larger one on the card, and measured cost per call
   seeds the supervisor's budget projection.

The probes build their requests through the harness, so they run under the
model's card. A model with no card yet is probed under the provisional
thinking-class card the gauntlet derives, registered only while the probes
run. Without a card the harness falls back to family-prefix heuristics or,
for an id no prefix covers, a small default: 384 tokens for 3 variables on a
``gpt-6`` id, which failed ``gpt-6.1-sol`` at the ceiling on 2026-09-29.

The result is a suggested ``ModelCard`` plus a probe log that records the
card the probes ran under. Total cost is a few cents; run it before
committing real money to a full benchmark.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field, fields, replace

from litellm import completion, responses

from policybench import eval_no_tools as harness
from policybench.completion_budget import completion_budget_from_kwargs
from policybench.model_cards import (
    ModelCard,
    card_for,
    openrouter_routing_for,
    provisional_card,
    refuse_unrouted_variant,
)

PROBE_FULL_VARIABLE_COUNT = 16
PROBE_TIMEOUT_SECONDS = 240
# A call whose completion tokens hit the ceiling without producing a
# parseable answer is the reason-to-the-ceiling signature.
CEILING_FRACTION = 0.95
# Probe latency above this fraction of the standard thinking-class timeout
# earns an extended timeout on the card.
SLOW_CALL_FRACTION = 0.5


# Error text marking failures that say nothing about the serving stack —
# probes hitting these abort the gauntlet instead of shaping the card.
ENVIRONMENT_ERROR_MARKERS = (
    "more credits",
    "insufficient credits",
    "insufficient_quota",
    "exceeded your current quota",
    "402",
    "authentication",
    "invalid api key",
    "api key not found",
    "notfounderror",
    "permissiondeniederror",
    "does not exist or you do not have access",
    "model not found",
    "permission denied",
)


# Account/quota/auth markers take precedence over parameter keywords (for
# example "This request requires more credits, or fewer max_tokens.").
_ACCOUNT_ERROR_MARKERS = (
    "more credits",
    "insufficient credits",
    "insufficient_quota",
    "exceeded your current quota",
    "402",
    "authentication",
    "invalid api key",
    "api key not found",
    "permissiondeniederror",
    "permission denied",
)

# OpenRouter routing or shared-parameter refusals: under require_parameters=True
# or allow_fallbacks=False, OpenRouter often returns HTTP 404 (NotFoundError) or
# HTTP 400. These must abort with the provider's error rather than fall back to
# JSON/NOT SCORABLE or be misdiagnosed as a credits-and-keys problem.
ROUTING_REFUSAL_MARKERS = (
    "no endpoints found that can handle the requested parameters",
    "no endpoints found matching",
    "no allowed providers",
    "no providers available",
    "provider routing",
    "require_parameters",
    "allow_fallbacks",
)

# Tail phrases that list supported/allowed parameters rather than naming the
# rejected parameter (e.g. "Unsupported parameter 'tool_choice'; supported
# parameters: max_completion_tokens, tools"). Strip them before matching the
# rejected completion-cap field so a contract refusal is not misclassified.
_SUPPORTED_LIST_TAIL_RE = re.compile(
    r"(?:supported|allowed|valid)\s+parameters?\s*:.*$",
    re.IGNORECASE | re.DOTALL,
)


def _is_account_or_transient_error(error: str) -> bool:
    lowered = error.lower()
    return any(
        marker in lowered for marker in _ACCOUNT_ERROR_MARKERS
    ) or harness.is_retryable_provider_error_text(error)


def _is_cap_field_refusal(error: str | None, *, sent_cap_field: str | None) -> bool:
    """True when the provider explicitly rejected the sent completion-cap field."""
    if not error or not sent_cap_field:
        return False
    if _is_account_or_transient_error(error):
        return False
    head = _SUPPORTED_LIST_TAIL_RE.sub("", error)
    return (
        re.search(rf"\b{re.escape(sent_cap_field)}\b", head, re.IGNORECASE) is not None
    )


def _is_routing_or_parameter_refusal(
    error: str | None,
    *,
    routed: bool = False,
    sent_cap_field: str | None = None,
) -> bool:
    """True for explicit OpenRouter routing or shared-parameter refusals on a
    routed probe. Returns False for unrouted probes so existing unrouted
    onboarding behavior and reports remain unchanged."""
    if not routed or not error or _is_account_or_transient_error(error):
        return False
    lowered = error.lower()
    if any(marker in lowered for marker in ROUTING_REFUSAL_MARKERS):
        return True
    if "no endpoints found" in lowered:
        return True
    return _is_cap_field_refusal(error, sent_cap_field=sent_cap_field)


@dataclass
class ProbeResult:
    name: str
    ok: bool
    seconds: float = 0.0
    completion_tokens: int | None = None
    finish_reason: str | None = None
    parsed: int = 0
    requested: int = 0
    error: str | None = None
    cost_usd: float | None = None
    # The completion budget and provider timeout the request was sent with.
    completion_budget: int | None = None
    timeout_seconds: float | None = None

    @property
    def environment_error(self) -> bool:
        if not self.error:
            return False
        lowered = self.error.lower()
        if any(marker in lowered for marker in ROUTING_REFUSAL_MARKERS):
            return False
        return any(
            marker in lowered for marker in ENVIRONMENT_ERROR_MARKERS
        ) or harness.is_retryable_provider_error_text(self.error)


@dataclass
class GauntletReport:
    model_id: str
    probes: list[ProbeResult] = field(default_factory=list)
    unscorable_reason: str | None = None
    card: ModelCard | None = None
    aborted: str | None = None
    # The card the probes ran under: the model's own card, or the
    # provisional thinking-class card when it had none.
    probe_card: ModelCard | None = None
    probe_card_provisional: bool = False

    def to_dict(self) -> dict:
        return {
            "model_id": self.model_id,
            "probes": [vars(p) for p in self.probes],
            "unscorable_reason": self.unscorable_reason,
            "card": _card_record(self.card) if self.card else None,
            "aborted": self.aborted,
            "probe_card": _card_record(self.probe_card) if self.probe_card else None,
            "probe_card_provisional": self.probe_card_provisional,
        }


def _card_record(card: ModelCard) -> dict:
    """A card's fields as the report writes them.

    ``openrouter_provider`` and ``completion_budget_field`` appear only when
    set, so every unrouted model's report is byte for byte what it was before
    routing existed. ``ModelCard(**record)`` gives the card back either way.
    """
    record = dict(vars(card))
    if record.get("openrouter_provider") is None:
        record.pop("openrouter_provider", None)
    if record.get("completion_budget_field") is None:
        record.pop("completion_budget_field", None)
    return record


def provisional_probe_card(model_id: str) -> ModelCard:
    """Return the card the gauntlet derives, before any probe findings.

    Every derived card is thinking-class; the gauntlet fills in the probe
    findings (contract, timeout, cost) on top of this one, and probes a
    model that has no card under it.

    A model whose own card routes it to one OpenRouter endpoint
    (``openrouter_provider``) keeps that routing: its probes ran on that
    endpoint, so the derived card must send the board's requests there too.
    A model with no card, or an unrouted one, gets no routing. A card-less
    OpenRouter variant of a routed model (``openrouter/amazon/ergo-1.0:nitro``)
    raises ValueError instead (``refuse_unrouted_variant``): its probes would
    otherwise run on whichever endpoint OpenRouter picks.
    """
    refuse_unrouted_variant(model_id)
    own = card_for(model_id)
    return ModelCard(
        litellm_id=model_id,
        thinking_budget=True,
        openrouter_provider=own.openrouter_provider if own is not None else None,
        completion_budget_field=(
            own.completion_budget_field if own is not None else None
        ),
    )


def _probe_request(
    scenario, variables, model_id, contract, *, cap_field: str | None = None
):
    """Build a harness-parity request forcing the given contract."""
    prompt = harness.make_no_tools_batch_prompt(
        scenario,
        variables,
        answer_contract=contract,
        include_explanations=True,
    )
    messages = [{"role": "user", "content": prompt}]
    controls = harness._completion_controls(
        model_id,
        include_explanations=True,
        variables=variables,
    )
    timeout = max(PROBE_TIMEOUT_SECONDS, harness._request_timeout_seconds(model_id))

    if harness._uses_responses_api(model_id):
        kwargs = {
            "model": model_id,
            "input": prompt,
            "timeout": timeout,
            "max_output_tokens": controls["max_completion_tokens"],
        }
        if contract == "tool":
            kwargs.update(
                {
                    "tools": [
                        harness._responses_tool_schema(
                            variables,
                            country=scenario.country,
                            include_explanations=True,
                        )
                    ],
                    "tool_choice": {
                        "type": "function",
                        "name": harness.ANSWER_FUNCTION_NAME,
                    },
                }
            )
        harness._apply_openrouter_routing(kwargs, model_id)
        return messages, kwargs, responses

    if cap_field == "max_tokens" and "max_completion_tokens" in controls:
        controls = {
            **{k: v for k, v in controls.items() if k != "max_completion_tokens"},
            "max_tokens": controls["max_completion_tokens"],
        }

    kwargs = {
        "model": model_id,
        "messages": messages,
        "timeout": timeout,
        **controls,
    }
    if contract == "tool":
        kwargs.update(
            {
                "tools": [
                    harness._build_answer_tool(
                        variables,
                        country=scenario.country,
                        include_explanations=True,
                    )
                ],
                "tool_choice": {
                    "type": "function",
                    "function": {"name": harness.ANSWER_FUNCTION_NAME},
                },
            }
        )
    else:
        kwargs["response_format"] = {"type": "json_object"}
    # Probes reach the same host the board's requests do: a probe on another
    # host would shape the card from a different serving stack.
    harness._apply_openrouter_routing(kwargs, model_id)
    return messages, kwargs, completion


def _sent_cap_field(kwargs: dict) -> str | None:
    for key in ("max_completion_tokens", "max_output_tokens", "max_tokens"):
        if key in kwargs:
            return key
    return None


def _run_probe_detailed(
    name,
    scenario,
    variables,
    model_id,
    contract,
    *,
    cap_field: str | None = None,
) -> tuple[ProbeResult, str | None, str | None]:
    started = time.time()
    budget = timeout = sent_cap = None
    try:
        messages, kwargs, request_fn = _probe_request(
            scenario,
            variables,
            model_id,
            contract,
            cap_field=cap_field,
        )
        budget = completion_budget_from_kwargs(kwargs)
        sent_cap = _sent_cap_field(kwargs)
        timeout = kwargs["timeout"]
        response = harness._run_request_with_wall_timeout(request_fn, kwargs)
    except Exception as error:
        full_error = f"{type(error).__name__}: {error}"
        return (
            ProbeResult(
                name,
                ok=False,
                seconds=time.time() - started,
                requested=len(variables),
                error=full_error[:300],
                completion_budget=budget,
                timeout_seconds=timeout,
            ),
            full_error,
            sent_cap,
        )
    if harness._uses_responses_api(model_id):
        content, tool_calls = harness._responses_content_and_tool_calls(response)
        function_call = None
        finish_reason = getattr(response, "status", None)
    else:
        choice = response.choices[0]
        message = choice.message
        tool_calls = getattr(message, "tool_calls", None)
        content = getattr(message, "content", None)
        function_call = getattr(message, "function_call", None)
        finish_reason = choice.finish_reason
    predictions = harness.extract_predictions(
        content=content,
        variables=variables,
        tool_calls=tool_calls,
        function_call=function_call,
    )
    parsed = sum(1 for v in variables if predictions.get(v) is not None)
    usage = harness._extract_usage_metadata(response, model_id, messages, content or "")
    completion_tokens = usage["completion_tokens"]
    cost = usage["total_cost_usd"]
    hit_ceiling = (
        budget is not None
        and completion_tokens is not None
        and completion_tokens >= budget * CEILING_FRACTION
        and parsed == 0
    )
    return (
        ProbeResult(
            name,
            ok=parsed == len(variables) and not hit_ceiling,
            seconds=time.time() - started,
            completion_tokens=completion_tokens,
            finish_reason=finish_reason,
            parsed=parsed,
            requested=len(variables),
            cost_usd=cost,
            completion_budget=budget,
            timeout_seconds=timeout,
        ),
        None,
        sent_cap,
    )


def _run_probe(
    name,
    scenario,
    variables,
    model_id,
    contract,
    *,
    cap_field: str | None = None,
) -> ProbeResult:
    probe, _, _ = _run_probe_detailed(
        name,
        scenario,
        variables,
        model_id,
        contract,
        cap_field=cap_field,
    )
    return probe


def run_gauntlet(model_id: str, scenario, full_variables: list[str]) -> GauntletReport:
    """Probe one model and derive its suggested ModelCard.

    ``scenario`` is any benchmark scenario; ``full_variables`` its expanded
    output list (16+ entries exercises the whole-scenario request shape).

    A model with a card is probed under it. One without is probed under
    ``provisional_probe_card``, which ``card_for`` serves only while the
    probes run, so the completion budget and timeout match the card the
    gauntlet derives and ``MODEL_CARDS`` is unchanged afterwards, even if a
    probe raises. A card-less OpenRouter variant of a routed model raises
    ValueError before any probe or registration (``provisional_probe_card``).
    """
    report = GauntletReport(model_id=model_id)
    provisional = provisional_probe_card(model_id)
    with provisional_card(provisional) as probe_card:
        report.probe_card = probe_card
        report.probe_card_provisional = probe_card is provisional
        _probe_and_derive(report, scenario, full_variables, provisional)
    return report


def _probe_abort_reason(
    probe: ProbeResult,
    *,
    routed: bool,
    full_error: str | None = None,
    sent_cap_field: str | None = None,
) -> str | None:
    error_text = full_error if full_error is not None else probe.error
    if _is_routing_or_parameter_refusal(
        error_text,
        routed=routed,
        sent_cap_field=sent_cap_field,
    ):
        return (
            "routing or shared-parameter refusal, not a contract failure: "
            f"{probe.error}"
        )
    if probe.environment_error:
        return f"environment error, not a serving fact: {probe.error}"
    return None


def _probe_and_derive(
    report: GauntletReport,
    scenario,
    full_variables: list[str],
    provisional: ModelCard,
) -> None:
    model_id = report.model_id
    routed = openrouter_routing_for(model_id) is not None
    small_variables = full_variables[:3]
    active_cap_field: str | None = provisional.completion_budget_field

    def run_checked(
        name: str, variables: list[str], contract: str
    ) -> tuple[ProbeResult, str | None, str | None]:
        nonlocal active_cap_field
        probe, full_error, sent_cap = _run_probe_detailed(
            name,
            scenario,
            variables,
            model_id,
            contract,
            cap_field=active_cap_field,
        )
        if (
            not probe.ok
            and routed
            and active_cap_field is None
            and sent_cap == "max_completion_tokens"
            and not harness._uses_responses_api(model_id)
            and _is_cap_field_refusal(
                full_error, sent_cap_field="max_completion_tokens"
            )
        ):
            # When OpenRouter rejects max_completion_tokens on a routed endpoint
            # whose listing advertises max_tokens, retry once with max_tokens
            # carrying the exact same budget and provider pin.
            active_cap_field = "max_tokens"
            probe, full_error, sent_cap = _run_probe_detailed(
                name,
                scenario,
                variables,
                model_id,
                contract,
                cap_field=active_cap_field,
            )
        report.probes.append(probe)
        return probe, full_error, sent_cap

    tool_small, tool_error, tool_cap = run_checked("tool-3var", small_variables, "tool")
    if abort := _probe_abort_reason(
        tool_small,
        routed=routed,
        full_error=tool_error,
        sent_cap_field=tool_cap,
    ):
        report.aborted = abort
        return
    contract = "tool" if tool_small.ok else "json"
    if not tool_small.ok:
        json_small, json_error, json_cap = run_checked(
            "json-3var", small_variables, "json"
        )
        if abort := _probe_abort_reason(
            json_small,
            routed=routed,
            full_error=json_error,
            sent_cap_field=json_cap,
        ):
            report.aborted = abort
            return
        if not json_small.ok:
            # Neither contract answers even a 3-variable request.
            report.unscorable_reason = "neither contract answers a 3-variable request"
            return

    full_vars = full_variables[:PROBE_FULL_VARIABLE_COUNT]
    full, full_error, full_cap = run_checked(f"{contract}-full", full_vars, contract)
    if abort := _probe_abort_reason(
        full,
        routed=routed,
        full_error=full_error,
        sent_cap_field=full_cap,
    ):
        report.aborted = abort
        return
    if not full.ok:
        # Scores are only comparable when every model answers the same
        # canonical whole-scenario prompt; per-model chunking would hand
        # this model an easier request than the rest of the board saw.
        report.unscorable_reason = (
            f"{contract} contract answers 3 variables but not the "
            "canonical whole-scenario prompt"
        )
        return

    slow = any(
        p.seconds > harness.THINKING_CLAUDE_REQUEST_TIMEOUT_SECONDS * SLOW_CALL_FRACTION
        for p in report.probes
        if p.ok
    )
    timeout = 600 if slow else None

    expected = full.cost_usd
    if expected is not None:
        expected = round(expected, 3)

    notes = "Derived by `policybench onboard` — verify with a 2-scenario smoke."
    if active_cap_field == "max_tokens":
        notes = (
            "Derived by `policybench onboard` (switched to max_tokens after "
            "max_completion_tokens refusal) — verify with a 2-scenario smoke."
        )

    # ``replace`` keeps the provisional card's OpenRouter routing (the
    # model's own card's) and records ``completion_budget_field`` when a
    # cap-field retry switched to ``max_tokens``, so the harness replays the
    # exact request shape the probes validated.
    report.card = replace(
        provisional,
        answer_contract=contract,
        request_timeout_seconds=timeout,
        completion_budget_field=active_cap_field,
        expected_cost_per_scenario_usd=expected,
        notes=notes,
    )


def _describe_probe_card(report: GauntletReport) -> str:
    card = report.probe_card
    treatment = ", ".join(
        f"{item.name}={getattr(card, item.name)!r}"
        for item in fields(card)
        if item.name not in ("litellm_id", "notes")
        and getattr(card, item.name) is not None
    )
    treatment = treatment or "no serving fields set"
    if report.probe_card_provisional:
        return (
            f"Probe card: provisional ({treatment}). The model has no card in "
            "policybench/model_cards.py, so the probes ran under the "
            "thinking-class card the gauntlet derives; it was not left "
            "registered."
        )
    return f"Probe card: the model's card in policybench/model_cards.py ({treatment})."


def format_report(report: GauntletReport) -> str:
    lines = [f"# Onboarding gauntlet: {report.model_id}", ""]
    if report.probe_card is not None:
        lines.extend([_describe_probe_card(report), ""])
    for probe in report.probes:
        status = "PASS" if probe.ok else "FAIL"
        detail = (
            f"parsed {probe.parsed}/{probe.requested}"
            if probe.error is None
            else probe.error
        )
        timeout = (
            "?" if probe.timeout_seconds is None else f"{probe.timeout_seconds:.0f}s"
        )
        budget = "?" if probe.completion_budget is None else probe.completion_budget
        lines.append(
            f"- {probe.name}: {status} ({probe.seconds:.0f}s of {timeout}, "
            f"tokens={probe.completion_tokens} of {budget}, "
            f"finish={probe.finish_reason}) — {detail}"
        )
    lines.append("")
    if report.aborted:
        lines.append(f"ABORTED — {report.aborted}")
        if report.aborted.startswith("environment error"):
            lines.append(
                "Fix the environment (credits, keys) and rerun; no card derived."
            )
        else:
            lines.append(
                "Fix the request parameters or OpenRouter provider routing and "
                "rerun; no card derived."
            )
        return "\n".join(lines)
    if report.card is None:
        reason = report.unscorable_reason or "no probe produced a viable card"
        lines.append(
            f"NOT SCORABLE — {reason}. Every scored model answers the same "
            "canonical whole-scenario prompt; list the model as not "
            "scorable rather than accommodating it."
        )
    else:
        lines.append("Suggested ModelCard (add to policybench/model_cards.py):")
        lines.append(json.dumps(_card_record(report.card), indent=2))
    return "\n".join(lines)
