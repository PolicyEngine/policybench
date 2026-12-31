"""Export conversation counts without scoring the replies."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from . import arms_v2, run_v2, sources_v2, study_v2

CAUSES = "time connection stopped rate server unreadable window other".split()


def instruction(request):
    history = request.get("input") or request.get("messages") or request.get("contents")
    if not isinstance(history, list) or not history:
        return ""
    if history[-1].get("role") != "user":
        return ""
    message = history[-1]
    content = message.get("content") or message.get("parts")
    return content if isinstance(content, str) else content[-1].get("text", "")


def total(values):
    values = list(values)
    return None if None in values else sum(values)


def reasoning(raw):
    if "usageMetadata" in raw:
        return (raw["usageMetadata"] or {}).get("thoughtsTokenCount")
    details = (raw.get("usage") or {}).get("output_tokens_details") or {}
    return details.get("reasoning_tokens", details.get("thinking_tokens"))


def refused_searches(raw):
    """Searches that failed or went beyond a limit. They cost nothing, and Claude's
    count toward its limit."""
    blocks = [b for b in raw.get("content") or [] if isinstance(b, dict)]
    results = [b for b in blocks if b.get("type") == "web_search_tool_result"]
    items = [i for i in raw.get("output") or [] if isinstance(i, dict)]
    return sum(isinstance(b.get("content"), dict) for b in results) + sum(
        i.get("type") == "web_search_call" and i.get("status") == "failed"
        for i in items
    )


def searched(call):
    """The searches of a reply, or None where Claude got results and gives no number."""
    raw = call["raw"] if isinstance(call["raw"], dict) else {}
    blocks = [b for b in raw.get("content") or [] if isinstance(b, dict)]
    used = any(b.get("type") == "web_search_tool_result" for b in blocks)
    if used and not (raw.get("usage") or {}).get("server_tool_use"):
        return None
    return call.get("usage", {}).get("searches")


def kept(calls):
    """The replies without an empty one, after which the same request went out again."""
    after = [c["request"] for c in calls[1:]] + [None]
    return [
        c
        for c, following in zip(calls, after)
        if "raw" in c and "error" not in c and c["request"] != following
    ]


def most_in_a_turn(replies):
    """Claude's limit holds for a turn. It goes on through pauses and results of the
    calculator, and begins again where we write something."""
    most = now = 0
    for call in replies:
        if instruction(call["request"]):
            now = 0
        now += searched(call) + refused_searches(call["raw"])
        most = max(most, now)
    return most


def cached(raw):
    if "usageMetadata" in raw:
        return (raw["usageMetadata"] or {}).get("cachedContentTokenCount")
    usage = raw.get("usage") or {}
    if "content" in raw:
        return usage.get("cache_read_input_tokens")
    return (usage.get("input_tokens_details") or {}).get("cached_tokens")


def repairs(calls, api, failed):
    active = set()
    count = 0
    pending = False
    for call in calls:
        if "raw" not in call or "error" in call:
            continue
        count += pending
        pending = False
        if call.get("finish") == "unreadable reply":
            continue
        turn = api.parse(call["raw"], active)
        pending = not turn.calls and not turn.pending
    return count + int(bool(pending and failed and "error" in calls[-1]))


def counts(record, order=None):
    calls, log, limits = record["calls"], record["calculations"], record["settings"]
    replies = [c for c in calls if "raw" in c and "error" not in c]
    causes = Counter(map(study_v2.cause, calls))
    finishes = Counter(c.get("finish") for c in replies)
    prompts = [instruction(c["request"]) for c in calls]
    results = [entry["result"] for entry in log]
    success = sum("error" not in r for r in results)
    beyond = sum(r.get("error") == [arms_v2.EXHAUSTED] for r in results)
    raw = [c["raw"] if isinstance(c["raw"], dict) else {} for c in replies]

    def read(values):
        return total(values) if replies else None

    def usage(name):
        return read(c.get("usage", {}).get(name) for c in replies)

    searches = read(map(searched, replies))
    paid, held = [], []
    for c in calls:
        known = c.get("usage", {}).get("total_cost_usd") is not None
        (paid if known else held).append(c)
    first = limits["first"]
    search_limit = None
    if "contents" in first:
        api = arms_v2.Google
    elif "messages" in first:
        api = arms_v2.Anthropic
    else:
        api = arms_v2.OpenAI
    # Google has no limit, and OpenAI's holds for the conversation.
    if api is not arms_v2.Google and searches is not None:
        used = kept(calls)
        if api is arms_v2.Anthropic:
            used = most_in_a_turn(used)
        else:
            used = sum(map(searched, used))
        search_limit = used >= limits["searches"]
    last = calls[-1] if calls else {}
    ended = None
    if last.get("started") is not None and last.get("seconds") is not None:
        ended = last["started"] + last["seconds"]
    cuts = ("max_tokens", "max_output_tokens", "MAX_TOKENS")
    return dict(
        model=record["model"],
        home=record["home"],
        condition=record["arm"],
        started=calls[0].get("started") if calls else None,
        ended=ended,
        order=order,
        requests=len(calls),
        replies=len(replies),
        **{k: causes[k] for k in CAUSES},
        pauses=finishes["pause_turn"],
        searches=searches,
        refused_searches=sum(map(refused_searches, raw)),
        calls=len(log) - beyond,
        calculations=success,
        errors=len(log) - success - beyond,
        beyond=beyond,
        repairs=repairs(calls, api, record.get("failed")),
        closing=limits["close"] in prompts,
        cut_off=sum(finishes[k] for k in cuts),
        refusals=finishes["refusal"] + finishes["content_filter"],
        failed=record.get("failed"),
        request_seconds=total(c.get("seconds") for c in calls),
        calculation_seconds=total(c.get("seconds") for c in log),
        input_tokens=usage("prompt_tokens"),
        cached_tokens=read(map(cached, raw)),
        # Google's count of what its search read, which isn't in the input.
        tool_tokens=sum(
            (r.get("usageMetadata") or {}).get("toolUsePromptTokenCount") or 0
            for r in raw
        ),
        output_tokens=usage("completion_tokens"),
        reasoning_tokens=read(map(reasoning, raw)),
        dollars=round(sum(map(run_v2._charge, paid)), 12),
        # The most that calls without a known price can have cost.
        held=round(sum(map(run_v2._charge, held)), 12),
        calculations_limit=success >= limits["calculations"],
        calls_limit=len(log) - beyond >= limits["calls"],
        replies_limit=len(replies) >= limits["requests"],
        searches_limit=search_limit,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--schedule", type=Path)
    args = parser.parse_args()
    first = {}
    if args.schedule:
        study = json.loads(args.schedule.read_text())
        first = {r["id"]: r["first"] for r in study["homes"]}
    writer = None
    outcomes = {}
    with args.out.open("w", newline="") as stream:
        for path in sorted(args.directory.rglob("v2-web*.json")):
            if path.parent.parent.name == "probe":
                continue
            record = json.loads(path.read_text())
            order = None
            if args.schedule:
                arm = first[record["home"]][record["model"]]
                order = "first" if record["arm"] == arm else "second"
            folder, state = path.parent, None
            if folder.name == "records":
                if folder not in outcomes:
                    log = study_v2.events(folder.parent / "events.jsonl")
                    outcomes[folder] = {
                        (e["home"], e["arm"]): e for e in log[1:] if not e["probe"]
                    }
                key = record["home"], record["arm"]
                if event := outcomes[folder].get(key):
                    record["failed"], state = event["reason"], event["state"]
            mark = sources_v2.mark(record)["mark"]
            # Only "done" and "failed" are over.
            row = counts(record, order) | dict(state=state, mark=mark)
            if writer is None:
                writer = csv.DictWriter(stream, fieldnames=list(row))
                writer.writeheader()
            writer.writerow(row)


if __name__ == "__main__":
    main()
