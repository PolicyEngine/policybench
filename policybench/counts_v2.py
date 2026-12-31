"""Export conversation counts without scoring the replies."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from . import arms_v2, run_v2, sources_v2, study_v2


def instruction(request):
    history = request.get("input") or request.get("messages") or request.get("contents")
    if not isinstance(history, list) or not history:
        return ""
    if history[-1].get("role") != "user":
        return ""
    message = history[-1]
    content = message.get("content") or message.get("parts")
    return content if isinstance(content, str) else content[-1].get("text", "")


CONNECTION = ("ConnectError", "ConnectionError", "ConnectTimeout", "PoolTimeout")
BROKEN = ("ReadError", "WriteError", "CloseError", "RemoteProtocolError")


def kind(call):
    error, detail = call["error"], call.get("detail") or ""
    if error.startswith("HTTP 5"):
        return "server"
    if error in CONNECTION or (error == "unknown" and detail in BROKEN):
        return "connection"
    if error == "unknown" and detail == "JSONDecodeError":
        return "other"
    return {"unknown": "time", "HTTP 429": "rate"}.get(error, "other")


def total(values):
    values = list(values)
    return None if None in values else sum(values)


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
        if "raw" not in call:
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
    replies = [c for c in calls if "raw" in c]
    errors = Counter(kind(c) for c in calls if "error" in c)
    finishes = Counter(c.get("finish") for c in replies)
    prompts = [instruction(c["request"]) for c in calls]
    results = [entry["result"] for entry in log]
    success = sum("error" not in r for r in results)
    beyond = sum(r.get("error") == [arms_v2.EXHAUSTED] for r in results)
    raw = [c["raw"] if isinstance(c["raw"], dict) else {} for c in replies]
    reasoning = total(
        (r.get("usageMetadata") or {}).get("thoughtsTokenCount")
        if "usageMetadata" in r
        else ((r.get("usage") or {}).get("output_tokens_details") or {}).get(
            "reasoning_tokens"
        )
        for r in raw
    )

    def usage(name):
        return total(c.get("usage", {}).get(name) for c in replies)

    searches = usage("searches")
    first = limits["first"]
    search_limit = None
    if "contents" in first:
        api = arms_v2.Google
    elif "messages" in first:
        api = arms_v2.Anthropic
    else:
        api = arms_v2.OpenAI
    # Google has no limit. OpenAI's holds for the conversation and Anthropic's for
    # a turn, which goes on through pauses and results of the calculator.
    if api is not arms_v2.Google and searches is not None:
        search_limit = searches >= limits["searches"]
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
        **{k: errors[k] for k in ("time", "rate", "server", "connection", "other")},
        pauses=finishes["pause_turn"],
        searches=searches,
        calls=len(log),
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
        cached_tokens=total(map(cached, raw)),
        output_tokens=usage("completion_tokens"),
        reasoning_tokens=reasoning,
        dollars=round(sum(map(run_v2._charge, calls)), 12),
        reserves=any(c.get("usage", {}).get("total_cost_usd") is None for c in calls),
        calculations_limit=success >= limits["calculations"],
        calls_limit=len(log) >= limits["calls"],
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
            folder = path.parent
            if folder.name == "records":
                if folder not in outcomes:
                    log = study_v2.events(folder.parent / "events.jsonl")
                    outcomes[folder] = {
                        (e["home"], e["arm"]): e["reason"]
                        for e in log[1:]
                        if not e["probe"]
                    }
                key = record["home"], record["arm"]
                if key in outcomes[folder]:
                    record["failed"] = outcomes[folder][key]
            row = counts(record, order) | {"mark": sources_v2.mark(record)["mark"]}
            if writer is None:
                writer = csv.DictWriter(stream, fieldnames=list(row))
                writer.writeheader()
            writer.writerow(row)


if __name__ == "__main__":
    main()
