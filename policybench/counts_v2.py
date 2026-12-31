"""Export conversation counts without scoring the replies."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from . import arms_v2, reply_v2, run_v2, sources_v2, study_v2


def instruction(request):
    history = request.get("input") or request.get("messages") or request.get("contents")
    if not isinstance(history, list) or not history:
        return ""
    if history[-1].get("role") != "user":
        return ""
    message = history[-1]
    content = message.get("content") or message.get("parts")
    return content if isinstance(content, str) else content[-1].get("text", "")


def kind(error):
    if error.startswith("HTTP 5"):
        return "server"
    if error in ("ConnectError", "ConnectionError"):
        return "connection"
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


def counts(record):
    calls, log, limits = record["calls"], record["calculations"], record["settings"]
    replies = [c for c in calls if "raw" in c]
    errors = Counter(kind(c["error"]) for c in calls if "error" in c)
    finishes = Counter(c.get("finish") for c in replies)
    prompts = [instruction(c["request"]) for c in calls]
    repair = reply_v2.again([""]).split("`")[0]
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
    capped = "contents" not in limits["first"] and searches is not None
    cuts = ("max_tokens", "max_output_tokens", "MAX_TOKENS")
    return dict(
        model=record["model"],
        home=record["home"],
        condition=record["arm"],
        requests=len(calls),
        replies=len(replies),
        **{k: errors[k] for k in ("time", "rate", "server", "connection", "other")},
        pauses=finishes["pause_turn"],
        searches=searches,
        calls=len(log),
        calculations=success,
        errors=len(log) - success - beyond,
        beyond=beyond,
        repairs=sum(p.startswith(repair) for p in prompts),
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
        searches_limit=searches >= limits["searches"] if capped else None,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    writer = None
    outcomes = {}
    with args.out.open("w", newline="") as stream:
        for path in sorted(args.directory.rglob("v2-web*.json")):
            if path.parent.parent.name == "probe":
                continue
            record = json.loads(path.read_text())
            row = counts(record) | {"mark": sources_v2.mark(record)["mark"]}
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
                    row["failed"] = outcomes[folder][key]
            if writer is None:
                writer = csv.DictWriter(stream, fieldnames=list(row))
                writer.writeheader()
            writer.writerow(row)


if __name__ == "__main__":
    main()
