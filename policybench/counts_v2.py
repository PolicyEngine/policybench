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


def known(fn, *args):
    """An unreadable provider field needn't hide the rest of the row."""
    try:
        return fn(*args)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError):
        return None


def total(values):
    values = list(values)
    return None if None in values else sum(values)


def google(raw, name):
    """Google leaves a count out when it's zero."""
    return raw["usageMetadata"].get(name, 0)


def reasoning(raw):
    if "usage" not in raw:
        return google(raw, "thoughtsTokenCount")
    details = (raw["usage"] or {}).get("output_tokens_details") or {}
    return details.get("reasoning_tokens", details.get("thinking_tokens"))


def search_errors(raw):
    """Searches that failed or went beyond a limit. Claude's cost nothing and count
    toward its limit. OpenAI gives no reason and doesn't say what they cost, so our
    estimate counts them. Google's documents name no such errors."""
    for block in raw.get("content") or []:
        if block.get("type") == "web_search_tool_result":
            if isinstance(error := block.get("content"), dict):
                yield error.get("error_code") or "unnamed"
    for item in raw.get("output") or []:
        if item.get("type") == "web_search_call" and item.get("status") == "failed":
            yield "failed"


def refused_searches(raw):
    return sum(1 for _ in search_errors(raw))


def trace(raw):
    """Whether a reply shows a search, whatever its count says."""
    kinds = {b.get("type") for b in raw.get("content") or raw.get("output") or []}
    if kinds & {"server_tool_use", "web_search_tool_result", "web_search_call"}:
        return True
    tools = (raw.get("usage") or {}).get("server_tool_use") or {}
    return bool(tools.get("web_search_requests")) or any(
        (c.get("groundingMetadata") or {}).get("webSearchQueries")
        or any(
            "toolCall" in p or "toolResponse" in p
            for p in (c.get("content") or {}).get("parts") or []
        )
        for c in raw.get("candidates") or []
    )


def did_search(calls):
    """A search that shows decides. A lost request or an odd reply leaves it open."""
    traces = [known(trace, c["raw"]) for c in calls if "raw" in c]
    if any(traces):
        return "yes"
    causes = [known(study_v2.cause, c) for c in calls]
    lost = any(c.get("error") == "unknown" for c in calls) or "unreadable" in causes
    return "unknown" if lost or None in traces or not traces else "no"


def searched(call):
    """A visible search without a disclosed count isn't zero."""
    raw = call["raw"]
    for candidate in raw.get("candidates") or []:
        meta = candidate.get("groundingMetadata") or {}
        parts = (candidate.get("content") or {}).get("parts") or []
        asked = [
            (p["toolCall"] or {}).get("args") or {} for p in parts if "toolCall" in p
        ]
        named = [Counter(filter(str.strip, a.get("queries") or [])) for a in asked]
        listed = Counter(filter(str.strip, meta.get("webSearchQueries") or []))
        # The list has to have something more for each call that names nothing.
        if (listed - sum(named, Counter())).total() < named.count(Counter()):
            return None
    blocks = [b for b in raw.get("content") or [] if isinstance(b, dict)]
    if any(b.get("type") == "web_search_tool_result" for b in blocks):
        tools = (raw.get("usage") or {}).get("server_tool_use") or {}
        if "web_search_requests" not in tools:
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
    if "usage" not in raw:
        return google(raw, "cachedContentTokenCount")
    usage = raw["usage"] or {}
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


def search_limit(api, calls, limit):
    used = kept(calls)
    if api is arms_v2.Anthropic:
        return most_in_a_turn(used) >= limit
    return sum(map(searched, used)) >= limit


def charges(calls):
    return round(sum(map(run_v2._charge, calls)), 12)


def counts(record, order=None):
    calls, log, limits = record["calls"], record["calculations"], record["settings"]
    replies = [c for c in calls if "raw" in c and "error" not in c]
    failed = [c for c in calls if "raw" in c and c.get("error") == "failed"]
    billed = replies + failed
    causes = Counter(known(study_v2.cause, c) for c in calls)
    finishes = Counter(c["finish"] for c in replies if isinstance(c.get("finish"), str))
    prompts = [instruction(c["request"]) for c in calls]
    results = [entry["result"] for entry in log]
    success = sum("error" not in r for r in results)
    beyond = sum(r.get("error") == [arms_v2.EXHAUSTED] for r in results)
    raw = [c["raw"] for c in billed]

    def read(values):
        return known(total, values) if billed else None

    def usage(name):
        return read(c.get("usage", {}).get(name) for c in billed)

    searches = read(map(searched, billed))
    codes = (code for r in raw for code in search_errors(r))
    errors = known(Counter, codes) if billed else None
    paid, held = [], []
    for c in calls:
        usage_data = c.get("usage")
        if isinstance(usage_data, dict) and isinstance(
            usage_data.get("total_cost_usd"), (int, float)
        ):
            paid.append(c)
        else:
            held.append(dict(c, usage={}))
    first = limits["first"]
    reached = None
    if "contents" in first:
        api = arms_v2.Google
    elif "messages" in first:
        api = arms_v2.Anthropic
    else:
        api = arms_v2.OpenAI
    # Google has no limit, and OpenAI's holds for the conversation.
    if api is not arms_v2.Google and billed:
        reached = known(search_limit, api, calls, limits["searches"])
    last = calls[-1] if calls else {}
    ended = None
    if last.get("started") is not None and last.get("seconds") is not None:
        ended = last["started"] + last["seconds"]
    started = calls[0].get("started") if calls else None
    request_seconds = total(c.get("seconds") for c in calls)
    calculation_seconds = total(c.get("seconds") for c in log)
    times = started, ended, request_seconds, calculation_seconds
    return dict(
        model=record["model"],
        home=record["home"],
        condition=record["arm"],
        started=started,
        ended=ended,
        # Waiting between requests, a stop of our program included.
        idle_seconds=(
            None
            if None in times
            else max(0, ended - started - request_seconds - calculation_seconds)
        ),
        order=order,
        requests=len(calls),
        replies=len(replies),
        failed_replies=len(failed),
        **{k: causes[k] for k in CAUSES},
        pauses=finishes["pause_turn"],
        searched=did_search(calls),
        searches=searches,
        refused_searches=read(map(refused_searches, raw)),
        # By the company's own words, such as "unavailable:2".
        search_errors=(
            " ".join(sorted(f"{k}:{n}" for k, n in errors.items()))
            if errors is not None
            else None
        ),
        search_limit_errors=errors["max_uses_exceeded"] if errors is not None else None,
        search_service_errors=(
            errors["too_many_requests"] + errors["unavailable"]
            if errors is not None
            else None
        ),
        calls=len(log) - beyond,
        calculations=success,
        errors=len(log) - success - beyond,
        beyond=beyond,
        repairs=known(repairs, calls, api, record.get("failed")),
        closing=limits["close"] in prompts,
        cut_off=sum(finishes[k] for k in arms_v2.CUTS),
        # All of them in the company's words, so that a new one is noticed.
        endings=" ".join(sorted(f"{k}:{n}" for k, n in finishes.items())),
        windows=finishes[arms_v2.FULL],
        refusals=finishes["refusal"] + finishes["content_filter"],
        failed=record.get("failed"),
        request_seconds=request_seconds,
        calculation_seconds=calculation_seconds,
        input_tokens=usage("prompt_tokens"),
        cached_tokens=read(map(cached, raw)),
        # Google's count of what its search read, which isn't in the input.
        tool_tokens=read(
            google(r, "toolUsePromptTokenCount") if api is arms_v2.Google else 0
            for r in raw
        ),
        output_tokens=usage("completion_tokens"),
        reasoning_tokens=read(map(reasoning, raw)),
        dollars=known(charges, paid),
        # The most that calls without a known price can have cost.
        held=known(charges, held),
        calculations_limit=success >= limits["calculations"],
        calls_limit=len(log) - beyond >= limits["calls"],
        replies_limit=len(replies) >= limits["requests"],
        searches_limit=reached,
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
                        (e["home"], e["arm"]): e
                        for e in log[1:]
                        if "approval" not in e and not e["probe"]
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
