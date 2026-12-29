"""What a judge's transcript must show about its one answer and what it read first.

The runner (scripts/run_audit_claude.sh) and the release driver both apply
answer_problems, so a verdict the runner publishes is one the driver accepts.

A judge answers by calling the StructuredOutput tool that Claude Code builds from
the case's form (--json-schema). When an answer doesn't fit the form, Claude Code
sends back an error and the judge may answer again. That error is text the judge
reads besides the prompt, so an answer given after one doesn't count: the case stays
open and a fresh session judges it.

Besides its prompt a judge reads the reminders Claude Code adds: its folder and
platform, its model, the date and the tokens left. Claude Code writes each from the
fields it records beside it, so the words here have to be those words and no others.
The system prompt can change without a new version of Claude Code, so this module
only gives its sha256; the release holds every judge to the same one.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection

ANSWER_TOOL = "StructuredOutput"
# Claude Code's own words, the same in every isolated transcript kept so far.
ANSWER_TOOL_DESCRIPTION = (
    "Use this tool to return your final response in the requested structured format. "
    "You MUST call this tool exactly once at the end of your response to provide the "
    "structured output."
)
ACCEPTED = "Structured output provided successfully"
SILENT_TURN = (
    "The user hasn't heard from you in a while \u2014 say in a few words what you're "
    "doing, then continue."
)


def form_sha256(form: object) -> str:
    """The sha256 of a case's answer form as the runner passes it."""
    return hashlib.sha256(json.dumps(form).encode("utf-8")).hexdigest()


def _same(one: object, other: object) -> bool:
    return json.dumps(one, sort_keys=True) == json.dumps(other, sort_keys=True)


def _parts(event: dict) -> list[dict]:
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return []
    return [part for part in content if isinstance(part, dict)]


def _plain(value: object, pattern: str) -> bool:
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def context_words(attachment: dict) -> str | None:
    """What Claude Code tells the judge for a context attachment, from the
    attachment's own fields; None for one it says nothing about, and for one whose
    fields aren't the plain values it records."""
    kind = attachment.get("type")
    if kind == "environment":
        place = attachment.get("snapshot")
        if not isinstance(place, dict) or not (
            _plain(place.get("workingDirectory"), r"/[^\n<>]*")
            and place.get("isGitRepo") is False
            and place.get("isWorktree") is False
            and place.get("additionalWorkingDirectories")
            in ([], [place["workingDirectory"].removeprefix("/private")])
            and _plain(place.get("platform"), r"\w+")
            and _plain(place.get("shell"), r"[\w./-]+")
            and _plain(place.get("osVersion"), r"[\w.-]+ [\w.-]+")
        ):
            return None
        # An extra folder can only be the judge's own, under its other macOS name.
        extra = place["additionalWorkingDirectories"]
        also = f" - Additional working directories:\n  - {extra[0]}\n" if extra else ""
        return (
            "# Environment\n"
            "You have been invoked in the following environment: \n"
            f" - Primary working directory: {place['workingDirectory']}\n"
            " - Is a git repository: false\n"
            f"{also}"
            f" - Platform: {place['platform']}\n"
            f" - Shell: {place['shell']}\n"
            f" - OS Version: {place['osVersion']}"
        )
    if kind == "model":
        model = attachment.get("identity")
        # The ID and the name are one model's: claude-opus-5-5 is Opus 5.5.
        if not isinstance(model, dict) or not (
            _plain(name := model.get("marketingName"), r"[A-Z][a-z]+ [0-9.]+")
            and _plain(
                model.get("modelId"),
                f"claude-{re.sub('[ .]', '-', name.lower())}(-[0-9]{{8}})?",
            )
            and _plain(model.get("knowledgeCutoff"), r"[A-Z][a-z]+ [0-9]{4}")
        ):
            return None
        return (
            f"You are powered by the model named {model['marketingName']}. The exact "
            f"model ID is {model['modelId']}. Assistant knowledge cutoff is "
            f"{model['knowledgeCutoff']}."
        )
    if kind == "date" and _plain(attachment.get("date"), r"\d{4}-\d\d-\d\d"):
        return f"Today's date is {attachment['date']}."
    if kind == "total_tokens_reminder":
        text = attachment.get("text")
        tokens = r"<total_tokens>\d+ tokens left</total_tokens>"
        return text if _plain(text, tokens) else None
    if kind == "silent_turn_reminder":
        return SILENT_TURN
    return None


def _context_problems(events: list[dict]) -> list[str]:
    """Context attachments that say anything but Claude Code's own words."""
    problems = []
    for event in events:
        attachment = event.get("attachment")
        if event.get("type") != "attachment" or not isinstance(attachment, dict):
            continue
        words = context_words(attachment)
        said = [{"content": f"<system-reminder>\n{words}\n</system-reminder>"}]
        if (attachment.get("text") is not None and attachment["text"] != words) or (
            event.get("rendered") is not None
            and (words is None or event["rendered"] != said)
        ):
            problems.append(
                f"a {attachment.get('type')!r} attachment says more than Claude Code "
                "does"
            )
    return problems


def _order_problems(events: list[dict], asked: int, accepted: int | None) -> list[str]:
    """Whether the judge read its one prompt, then answered (at ``asked``), and stopped
    once its answer was accepted (at ``accepted``). A user message that holds anything
    but tool results is something the judge was told, whatever its form."""
    problems, turns, prompts = [], [], 0
    for place, event in enumerate(events):
        if event.get("type") == "assistant":
            turns.append(place)
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        results_alone = (
            isinstance(content, list)
            and content
            and all(
                isinstance(part, dict)
                and str(part.get("type", "")).endswith("tool_result")
                for part in content
            )
        )
        if event.get("type") != "user" or results_alone:
            continue
        prompted = event.get("isMeta") is not True
        prompts += prompted
        if prompted and turns:
            problems.append("the judge had begun before its prompt")
        elif place > asked:
            problems.append("a user message after the judge's answer")
    if prompts != 1:
        problems.append(f"{prompts} prompts; exactly 1 is required")
    if accepted is not None and turns and turns[-1] > accepted:
        problems.append("the judge went on after its answer was accepted")
    return problems


def system_prompt_sha256(events: list[dict]) -> list[str | None]:
    """The sha256 of each system prompt a transcript records, in order and once
    each; None where a record of the judge's tools or context leaves it out."""
    found: list[str | None] = []
    for event in events:
        attachment = event.get("attachment")
        if event.get("type") != "attachment" or not isinstance(attachment, dict):
            continue
        if attachment.get("type") != "prompt_snapshot":
            continue
        held = attachment.get("systemPrompt")
        sha = None if held is None else form_sha256(held)
        if sha not in found:
            found.append(sha)
    return found


def other_models(events: list[dict], models: Collection[str]) -> list[str]:
    """What a transcript's assistant turns, Claude Code's reminders of the judge's
    model and its record of what each model used name that isn't among ``models``, the
    ones the run's record says judged, in order and once each. "no model" stands for a
    turn or a reminder that names none; a transcript without a reminder or a record is
    fine."""
    named = []
    for event in events:
        if event.get("type") == "cost-state":
            named += event.get("modelUsage") or []
            continue
        turn = event.get("type") == "assistant"
        held = event.get("message" if turn else "attachment")
        held = held if isinstance(held, dict) else {}
        if turn:
            named.append(held.get("model"))
        elif event.get("type") == "attachment" and held.get("type") == "model":
            named.append(context_words(held) and held["identity"]["modelId"])
    named = [str(name or "no model") for name in named]
    return [name for name in dict.fromkeys(named) if name not in models]


def _form_problems(snapshots: list[dict], form: str | None) -> list[str]:
    """Why the tools Claude Code gave the judge are not the case's form alone."""
    given = [s["tools"] for s in snapshots if "tools" in s]
    if len(given) != 1 or not isinstance(given[0], list) or len(given[0]) != 1:
        return ["the transcript does not record one answer tool given once"]
    tool = given[0][0]
    schema = tool.get("schema") if isinstance(tool, dict) else None
    if not isinstance(schema, dict) or any(
        named.get("name") != ANSWER_TOOL for named in (tool, schema)
    ):
        return ["the judge was given another tool"]
    problems = []
    if schema.get("description") != ANSWER_TOOL_DESCRIPTION:
        problems.append("the answer tool's description is not Claude Code's")
    if form is None or form_sha256(schema.get("input_schema")) != form:
        problems.append("the answer tool's form is not the case's")
    return problems


def answer_problems(events: list[dict], verdict: object, form: str | None) -> list[str]:
    """Why ``events`` do not show a judge that read its prompt and Claude Code's own
    reminders, then answered once, in its own turn, on the case's form (``form``, its
    sha256), with ``verdict``; [] if they do."""
    problems, calls, results, outputs, snapshots = [], [], [], [], []
    for place, event in enumerate(events):
        for part in _parts(event):
            kind = str(part.get("type", ""))
            if kind.endswith("tool_use"):
                if event.get("type") != "assistant":
                    problems.append("a tool call outside the judge's own turns")
                elif kind == "tool_use" and part.get("name") == ANSWER_TOOL:
                    calls.append((place, part))
            elif kind.endswith("tool_result"):
                results.append((place, event.get("type"), part))
        attachment = event.get("attachment")
        if event.get("type") == "attachment" and isinstance(attachment, dict):
            if attachment.get("type") == "structured_output":
                outputs.append((attachment, "rendered" in event))
            elif attachment.get("type") == "prompt_snapshot":
                snapshots.append(attachment)
    problems += _form_problems(snapshots, form)
    problems += _context_problems(events)
    if len(calls) != 1:
        return [*problems, f"{len(calls)} answers; exactly 1 is required"]
    ((asked, call),) = calls
    if not _same(call.get("input"), verdict):
        problems.append("the judge's answer is not the verdict")
    expected = {
        "type": "tool_result",
        "tool_use_id": call.get("id"),
        "content": ACCEPTED,
    }
    if (
        len(results) != 1
        or results[0][0] < asked
        or results[0][1] != "user"
        or {k: v for k, v in results[0][2].items() if (k, v) != ("is_error", False)}
        != expected
    ):
        problems.append("the answer's result is not Claude Code's acceptance alone")
    accepted = results[0][0] if len(results) == 1 else None
    problems += _order_problems(events, asked, accepted)
    recorded = {
        "type": "structured_output",
        "data": verdict,
        "toolUseID": call.get("id"),
    }
    if len(outputs) != 1 or outputs[0][1] or not _same(outputs[0][0], recorded):
        problems.append("the recorded structured output is not the answer alone")
    return problems
