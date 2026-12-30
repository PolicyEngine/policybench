"""Ask the next US question. A question is a (Household, names) pair."""

import argparse
import fcntl
import hashlib
import json
import math
import os
import re
import time
from copy import deepcopy
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace

from . import question_v2, reply_v2
from .answers_v2 import asked
from .completion_budget import completion_budget_from_kwargs
from .household_facts_v2 import Fact, Household
from .redaction import redact


def to_entry(h, names):
    """Keep ordered fact keys and provenance, tagging non-JSON scalars."""
    facts = []
    for (entity, members, name), fact in h.facts.items():
        fields = asdict(fact)
        if isinstance(fact.value, (Decimal, date)):
            fields["value"] = {type(fact.value).__name__: str(fact.value)}
        facts.append([entity, members, name, fields])
    return dict(vars(h), facts=facts, names=names)


def from_entry(entry):
    fields = dict(entry)
    names = fields.pop("names")
    facts = {}
    for entity, members, name, item in fields.pop("facts"):
        value = item["value"]
        if isinstance(value, dict):
            tag, text = next(iter(value.items()))
            value = {"Decimal": Decimal, "date": date.fromisoformat}[tag](text)
        key = entity, tuple(members), name
        if key in facts:
            raise ValueError("Duplicate fact")
        facts[key] = Fact(**(item | {"value": value}))
    return Household(**fields, facts=facts), names


def _tools(req, keys):
    """The only tool today is the answer itself."""
    from . import eval_no_tools as v1

    name = reply_v2.FUNCTION
    function = v1._build_answer_tool([])["function"]
    function.update(name=name, parameters=reply_v2.schema(keys))
    if "input" in req:
        req["tools"] = [{"type": "function", **function}]
        req["tool_choice"] = {"type": "function", "name": name}
    else:
        req["tools"] = [{"type": "function", "function": function}]
        req["tool_choice"] = v1._tool_choice_for(name)


def request(question, model):
    from . import eval_no_tools as v1

    mid = v1.resolve_openrouter_alias(v1.MODELS.get(model, model))
    keys = list(asked(*question))
    how = "function" if v1._answer_contract_for_model(mid) == "tool" else "text"
    prompt = question_v2.text(*question) + "\n\n" + reply_v2.instructions(keys, how)
    req = dict(
        model=mid,
        timeout=v1._request_timeout_seconds(mid),
        caching=False,
        num_retries=0,
        max_retries=0,
    )
    controls = v1._completion_controls(mid, variables=keys)
    if v1._uses_responses_api(mid):
        v1._reject_sensitivity_knobs_for_responses(mid)
        req.update(input=prompt, max_output_tokens=controls["max_completion_tokens"])
        req["store"] = False
    else:
        req.update(messages=[{"role": "user", "content": prompt}], **controls)
        if how == "text":
            req["response_format"] = {"type": "json_object"}
    if how == "function":
        _tools(req, keys)
    v1._apply_thinking_configuration(req, mid)
    v1._apply_openrouter_routing(req, mid)
    return req


def _message(raw):
    from . import eval_no_tools as v1

    if "output" in raw or "output_text" in raw:
        text, calls = v1._responses_content_and_tool_calls(SimpleNamespace(**raw))
        return {"content": text, "tool_calls": calls}
    choice = (raw.get("choices") or [{}])[0]
    return choice.get("message") or raw.get("message") or raw


def _payload(raw):
    if isinstance(raw, str) or raw is None:
        return raw
    msg = _message(raw)
    calls = msg.get("tool_calls") or [msg]
    for call in calls:
        fn = call.get("function") or call.get("function_call") or call
        if fn.get("name") == reply_v2.FUNCTION:
            return fn.get("arguments")
    return msg.get("content")


def read(reply):
    """Accept only complete numeric cells, even in a truncated object."""
    from . import eval_no_tools as v1

    data = _payload(reply)
    if isinstance(data, str):
        parsed = v1._parse_json_object_string(data)
        if isinstance(parsed, dict):
            data = parsed
        else:
            keys = re.findall(r'"(\w+)"\s*:\s*{', data)
            data = v1._extract_complete_variable_objects_from_text(data, keys)
    if not isinstance(data, dict):
        return {}
    missing = set(reply_v2.missing(data, data))
    return {
        k: {"value": v["value"], "explanation": v["explanation"]}
        for k, v in data.items()
        if k not in missing
    }


def _finish(raw, req):
    from . import eval_no_tools as v1

    reason = v1._response_finish_reason(
        SimpleNamespace(**raw),
        responses_api="input" in req,
        completion_budget_tokens=completion_budget_from_kwargs(req),
    )
    stop = (raw.get("usage") or {}).get("anthropic_stop_reason")
    refused = any(
        part.get("type") == "refusal"
        for item in raw.get("output") or []
        for part in item.get("content") or []
    )
    if refused or _message(raw).get("refusal") or stop == "refusal":
        return "refusal"
    if stop == "max_tokens" or reason == "max_tokens":
        return "length"
    if reason in ("length", "refusal", "content_filter", "incomplete"):
        return reason
    content = _payload(raw)
    return (reason or "stop") if content and str(content).strip() else "empty"


def _repair(req, raw, missing):
    how = "function" if "tools" in req else "text"
    follow = reply_v2.again(missing, how)
    # Replay locally, without provider storage or dangling tool-call IDs.
    previous = _payload(raw) or ""
    if not isinstance(previous, str):
        previous = json.dumps(previous)
    field = "input" if "input" in req else "messages"
    history = req[field]
    if isinstance(history, str):
        history = [{"role": "user", "content": history}]
    req[field] = [
        *history,
        {"role": "assistant", "content": previous},
        {"role": "user", "content": follow},
    ]
    if how == "function":
        _tools(req, missing)


def maximum(req):
    """Reserve the full input window, including any provider framing and history."""
    from . import eval_no_tools as v1

    mid = req["model"]
    info = v1.litellm.model_cost.get(mid, {})
    # Allow four million input tokens for new cards without a published map.
    tokens = v1.GPT_RESPONSES_MAX_INPUT_TOKENS.get(mid) or info.get("max_input_tokens")
    tokens = tokens or 4_194_304
    prices = []
    for cached, written in ((0, 0), (tokens, 0), (0, tokens)):
        cost = v1._reconstruct_token_cost(
            model_name=mid,
            model_id=mid,
            prompt_tokens=tokens,
            completion_tokens=completion_budget_from_kwargs(req),
            cached_prompt_tokens=cached,
            cache_write_prompt_tokens=written,
        ).usd
        if cost is None or not math.isfinite(cost) or cost < 0:
            raise ValueError("Unknown price")
        prices.append(cost)
    if not max(prices):
        raise ValueError("Unknown price")
    return max(prices)


def _safe(value):
    """Remove credentials and opaque environment strings even in echoed text."""
    secrets = {
        v
        for k, v in os.environ.items()
        if v and (len(v) >= 8 or re.search("key|secret|password|token", k, re.I))
    }

    def clean(item):
        if isinstance(item, list):
            return [clean(x) for x in item]
        if isinstance(item, dict):
            return {clean(k): clean(v) for k, v in item.items()}
        if isinstance(item, str):
            for secret in secrets:
                item = item.replace(secret, "[REDACTED]")
        return item

    return clean(redact(json.loads(json.dumps(value, default=vars))))


def _send(**req):
    from . import eval_no_tools as v1

    fn = v1.responses if "input" in req else v1.completion
    cache = v1.litellm.cache
    try:
        v1.litellm.cache = None
        return v1._run_request_with_wall_timeout(fn, req)
    finally:
        v1.litellm.cache = cache


def _attempt(req, send, calls, remaining, save):
    from . import eval_no_tools as v1

    reserve = maximum(req)
    if reserve > remaining:
        raise ValueError("Dollar limit would be exceeded")
    call = dict(request=deepcopy(req), started=time.time(), reserved=reserve)
    calls.append(call)
    save()
    start = time.monotonic()
    try:
        raw = send(**deepcopy(req))
    except Exception as exc:
        retry = v1._should_retry(exc) and (
            isinstance(exc, (ConnectionError, TimeoutError))
            or v1._is_retryable_provider_error(exc)
        )
        call.update(error=type(exc).__name__, retry=retry)
    else:
        if hasattr(raw, "model_dump"):
            raw = raw.model_dump(mode="json")
        if isinstance(raw, str) or raw is None:
            raw = {"content": raw}
        call["raw"] = _safe(raw)
    call["seconds"] = time.monotonic() - start
    save()
    return call


def _charge(call):
    cost = call.get("usage", {}).get("total_cost_usd")
    if cost is None:
        return call["reserved"]
    if not math.isfinite(cost) or cost < 0:
        raise ValueError("Invalid reported cost")
    return cost


def _drive(question, record, send, remaining, save):
    """Replay saved turns first. Only the unrecorded suffix may spend money."""
    from . import eval_no_tools as v1

    req = deepcopy(record["request"])
    missing = list(asked(*question))
    answers = {}
    calls = record["calls"]
    saved = iter(calls.copy())
    for turn in range(v1.MAX_REPAIR_ROUNDS + 1):
        for attempt in range(v1.MAX_ATTEMPTS):
            call = next(saved, None)
            if call is None:
                call = _attempt(req, send, calls, remaining, save)
            elif call["request"] != req:
                raise ValueError("Saved and current repair requests differ")
            if "raw" in call:
                break
            remaining -= _charge(call)
            if not call.get("retry") or attempt + 1 == v1.MAX_ATTEMPTS:
                raise RuntimeError("Provider call failed or outcome unknown")
            time.sleep(v1.RETRY_BASE_DELAY * 2**attempt)
        raw = call["raw"]
        if v1._response_cache_hit(raw):
            raise RuntimeError("Unexpected cached reply")
        if "usage" not in call:
            # v1 falls back to Responses fields for falsy chat counts. Preserve
            # a reported zero (e.g. a filtered answer) without altering raw.
            usage = dict(raw.get("usage") or {})
            for chat, native in (
                ("prompt_tokens", "input_tokens"),
                ("completion_tokens", "output_tokens"),
            ):
                if usage.get(chat) == 0:
                    usage.setdefault(native, 0)
            call["usage"] = v1._extract_usage_metadata(
                SimpleNamespace(**(raw | {"usage": usage})), req["model"], [], ""
            )
        remaining -= _charge(call)
        call["finish"] = _finish(raw, req)
        found = read(raw)
        answers.update({key: found[key] for key in missing if key in found})
        missing = reply_v2.missing(answers, missing)
        record.update(answers=answers, missing=missing)
        if not missing or call["finish"] in ("refusal", "content_filter", "incomplete"):
            break
        if turn < v1.MAX_REPAIR_ROUNDS:
            _repair(req, raw, missing)
            save()
    # Suppress binary arithmetic noise only in the displayed dollar total.
    record.update(
        done=True,
        spent=round(math.fsum(map(_charge, calls)), 12),
        includes_reserves=any(
            c.get("usage", {}).get("total_cost_usd") is None for c in calls
        ),
    )
    save()
    return record


def _record(question, model):
    from . import eval_no_tools as v1

    req = request(question, model)
    if v1.MAX_ATTEMPTS < 1 or v1.MAX_REPAIR_ROUNDS < 0:
        raise ValueError("Invalid attempt or repair count")
    if _safe([question[0].id, model, req]) != [question[0].id, model, req]:
        raise ValueError("Unsafe request")
    how = "function" if "tools" in req else "text"
    packages = ("policybench", "policyengine-us", "litellm", "numpy", "openai")
    return dict(
        home=question[0].id,
        model=model,
        identity=question_v2.identity(*question, how),
        request=req,
        rounds=v1.MAX_REPAIR_ROUNDS,
        attempts=v1.MAX_ATTEMPTS,
        versions={p: version(p) for p in packages},
        calls=[],
    )


def ask(question, model, send):
    """In-memory conversation for an injected transport. Live runs use run()."""
    return _drive(question, _record(question, model), send, math.inf, lambda: None)


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _save(path, record, directory):
    temporary = path.with_suffix(".pending")
    with temporary.open("w") as stream:
        json.dump(record, stream, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)
    os.fsync(directory)


def _check(old, new):
    for field in ("identity", "request", "rounds", "attempts"):
        a, b = old[field], new[field]
        if a != b:
            if field == "request":
                a, b = _digest(a), _digest(b)
            raise ValueError(f"{field} mismatch: saved {a}, requested {b}")


def run(questions, models, folder, send, limit):
    """A folder is one cumulative dollar budget, including previous invocations."""
    if limit is None or not math.isfinite(limit) or limit < 0:
        raise ValueError("A finite dollar limit is required")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    directory = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
        records = {}
        for path in folder.iterdir():
            if path.is_symlink() or not re.fullmatch(
                r"v2-[a-f0-9]{64}\.(json|pending)", path.name
            ):
                raise ValueError("Expected a v2-only folder")
            if path.suffix == ".json":
                saved = json.loads(path.read_text())
                if path.stem != "v2-" + _digest([saved["model"], saved["home"]]):
                    raise ValueError("Misplaced v2 record")
                records[path] = saved
        plan = {}
        questions = list(questions)
        for model in models:
            for question in questions:
                new = _record(question, model)
                maximum(new["request"])
                path = folder / ("v2-" + _digest([model, new["home"]]) + ".json")
                record = records.setdefault(path, new)
                _check(record, new)
                plan[path] = question
        spent = sum(_charge(c) for r in records.values() for c in r["calls"])
        for path, question in plan.items():
            record = records[path]
            if record.get("done"):
                continue
            spent -= sum(map(_charge, record["calls"]))

            def save():
                _save(path, record, directory)

            _drive(question, record, send, limit - spent, save)
            spent += math.fsum(map(_charge, record["calls"]))
        return [records[path] for path in plan]
    finally:
        os.close(directory)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--homes", type=Path, required=True)
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--limit", type=float)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if not args.dry_run and (args.folder is None or args.limit is None):
        parser.error("--folder and --limit are required")
    questions = [from_entry(row) for row in json.loads(args.homes.read_text())]
    if not args.dry_run:
        run(questions, args.models, args.folder, _send, args.limit)
        return
    for model in args.models:
        rows = [_record(q, model) for q in questions]
        size = max((len(json.dumps(r["request"])) for r in rows), default=0)
        total = sum(
            maximum(r["request"]) * (1 + r["rounds"]) * r["attempts"] for r in rows
        )
        print(f"{model}: {len(rows)} homes, up to {size} bytes, at most ${total:.6f}")


if __name__ == "__main__":
    main()
