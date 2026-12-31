"""Give each model a process, folder and limit. One lock serializes its homes."""

import argparse
import errno
import fcntl
import hashlib
import json
import math
import os
import re
import time
from contextlib import suppress
from copy import deepcopy
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from functools import cache, partial, wraps
from importlib.metadata import version
from itertools import count
from pathlib import Path
from types import SimpleNamespace

from . import question_v2, reply_v2
from .answers_v2 import asked
from .completion_budget import completion_budget_from_kwargs, with_completion_budget
from .household_facts_v2 import Fact, Household
from .redaction import redact

MAX_OUTPUT_TOKENS = 65_536
TIMEOUT = 900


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


def request(question, model):
    from . import eval_no_tools as v1

    mid = v1.resolve_openrouter_alias(v1.MODELS.get(model, model))
    prompt = question_v2.text(*question) + "\n\n" + reply_v2.INSTRUCTIONS
    # The cards hold documented maximums that litellm's map can have wrong.
    listed = v1.litellm.model_cost.get(mid, {}).get("max_output_tokens")
    documented = v1._completion_budget_ceiling(mid)
    budget = min(MAX_OUTPUT_TOKENS, documented, listed or MAX_OUTPUT_TOKENS)
    req = dict(model=mid, timeout=TIMEOUT, caching=False, num_retries=0, max_retries=0)
    if v1._uses_responses_api(mid):
        req.update(input=prompt, max_output_tokens=budget, store=False)
    else:
        controls = with_completion_budget(v1._completion_controls(mid), budget)
        req.update(messages=[{"role": "user", "content": prompt}], **controls)
    v1._apply_thinking_configuration(req, mid)
    v1._apply_openrouter_routing(req, mid)
    return req


def _message(raw):
    choice = (raw.get("choices") or [{}])[0]
    if "output" not in raw and "output_text" not in raw:
        return choice.get("message") or raw.get("message") or raw
    texts, refused = [], False
    for item in raw.get("output") or []:
        if item.get("type", "message") == "message":
            parts = item.get("content") or []
            chunks = (p["text"] for p in parts if p["type"] == "output_text")
            texts.append("".join(chunks))
            refused |= any(p["type"] == "refusal" for p in parts)
    texts = texts or [raw.get("output_text") or ""]
    return dict(content="\n".join(texts), texts=texts, refusal=refused)


def _cells(text):
    # Models put line breaks inside an explanation.
    decoder = json.JSONDecoder(object_pairs_hook=tuple, strict=False)
    pos = 0
    while (start := text.find("{", pos)) >= 0:
        pos = start + 1
        while match := re.compile(r'\s*("(?:[^"\\]|\\.)*")\s*:\s*').match(text, pos):
            try:
                key = json.loads(match[1])
                cell, pos = decoder.raw_decode(text, match.end())
            except (ValueError, RecursionError):
                return  # Never restart inside an unfinished cell.
            if isinstance(cell, tuple):
                words = dict(cell).get("explanation")
                words = words if isinstance(words, str) else ""
                for field, value in cell:
                    if not reply_v2.missing({key: {field: value}}, [key]):
                        yield key, dict(value=value, explanation=words)
            comma = re.compile(r"\s*,").match(text, pos)
            if not comma:
                break
            pos = comma.end()


def read(reply):
    """Accept only complete numeric cells, even in a truncated object."""
    msg = _message(reply) if isinstance(reply, dict) else {"content": reply}
    answers, conflicts = {}, set()
    for text in msg.get("texts", [msg.get("content")]):
        if isinstance(text, str):
            for key, cell in _cells(text):
                if key in answers and answers[key]["value"] != cell["value"]:
                    conflicts.add(key)
                answers[key] = cell
    return {k: v for k, v in answers.items() if k not in conflicts}


def _finish(raw, req):
    from . import eval_no_tools as v1

    reason = v1._response_finish_reason(
        SimpleNamespace(**raw),
        responses_api="input" in req,
        completion_budget_tokens=completion_budget_from_kwargs(req),
    )
    stop = (raw.get("usage") or {}).get("anthropic_stop_reason")
    message = _message(raw)
    if message.get("refusal") or stop == "refusal":
        return "refusal"
    if stop == "max_tokens" or reason == "max_tokens":
        return "length"
    if reason in ("length", "refusal", "content_filter", "incomplete"):
        return reason
    content = message.get("content")
    return (reason or "stop") if content and str(content).strip() else "empty"


def _repair(req, raw, missing):
    reply = _message(raw).get("content")
    if not reply or not str(reply).strip():
        return  # Some APIs refuse an empty turn, so the same request goes again.
    field = "input" if "input" in req else "messages"
    history = req[field]
    if isinstance(history, str):
        history = [{"role": "user", "content": history}]
    history.append(dict(role="assistant", content=reply))
    history.append(dict(role="user", content=reply_v2.again(missing)))
    req[field] = history


def maximum(req, tokens=None):
    """Allow one token per JSON byte plus provider framing."""
    from . import eval_no_tools as v1

    mid = req["model"]
    if tokens is None:
        tokens = len(json.dumps(req).encode()) + 2_000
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
    return max(prices) * _tier(mid, tokens)


# config.MODEL_PRICES keeps the rates of the days when the first version ran. Google
# has doubled these since, or does on 1 January 2027
# (https://ai.google.dev/gemini-api/docs/pricing, read on 31 December 2026).
DOUBLED = ("gemini-4-argon", "gemini-4-carbon", "gemini-3.7-flash", "gemini-3.8-flash")


def _tier(mid, tokens):
    """How many times the listed price a request costs."""
    name = mid.split("/")[-1]
    if name == "claude-haiku-5-5" and tokens > 100_000:
        return 5
    return 2 if name in DOUBLED or (name == "grok-4.7" and tokens > 200_000) else 1


def _safe(value):
    """Remove long, nonnumeric credential values even in echoed text."""
    secrets = {
        v
        for k, v in os.environ.items()
        if len(v) >= 16
        and not v.isdigit()
        and re.search("key|secret|password|token", k, re.I)
    }

    def clean(item):
        if isinstance(item, list):
            return [clean(x) for x in item]
        if isinstance(item, dict):
            return {clean(str(k)): clean(v) for k, v in item.items()}
        if item is None or isinstance(item, int):
            return item
        if isinstance(item, float) and math.isfinite(item):
            return item
        item = str(item)
        for secret in secrets:
            item = item.replace(secret, "[REDACTED]")
        return item

    return redact(clean(value))


@cache
def _keep_gemini_names():
    """litellm puts the requested name on a reply. Keep the one that Google gives, or
    another model could answer without anybody noticing."""
    from litellm.llms.vertex_ai.gemini.vertex_and_google_ai_studio_gemini import (
        VertexGeminiConfig,
    )

    name = "_transform_google_generate_content_to_openai_model_response"
    inner = getattr(VertexGeminiConfig, name)

    @wraps(inner)
    def transform(self, completion_response, *args, **kwargs):
        reply = inner(self, completion_response, *args, **kwargs)
        reply.model = completion_response.get("modelVersion") or reply.model
        return reply

    setattr(VertexGeminiConfig, name, transform)


def _send(**req):
    from . import eval_no_tools as v1

    _keep_gemini_names()
    fn = v1.responses if "input" in req else v1.completion
    cache = v1.litellm.cache
    try:
        v1.litellm.cache = None
        return v1._run_request_with_wall_timeout(fn, req)
    finally:
        v1.litellm.cache = cache


# A wrong key or name, or too many requests. Nothing ran, so nothing is owed.
REFUSED = (401, 403, 404, 429)


def passing_failure(raw):
    """Whether OpenAI says within a reply that it failed, for a reason that passes."""
    error = raw.get("error") if isinstance(raw, dict) else None
    return isinstance(error, dict) and (
        raw.get("status") == "failed"
        and error.get("code") in ("server_error", "rate_limit_exceeded")
    )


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
        if isinstance(exc, (TimeoutError, v1.litellm.Timeout)):
            call.update(error="unknown", retry=False)
        elif getattr(exc, "status_code", None) in REFUSED:
            # litellm goes by the text, also by that of a reply that it can't read. The
            # error behind its own has the real status. Google says 400 to a wrong key.
            behind = getattr(exc.__context__ or exc, "status_code", None)
            if behind in (400, *REFUSED):
                call["refused"] = True
    else:
        try:
            call["cache_hit"] = v1._response_cache_hit(raw)
            data = raw.model_dump() if hasattr(raw, "model_dump") else raw
            if isinstance(data, str) or data is None:
                data = {"content": data}
            call["raw"] = _safe(data)
            call["answered_by"] = call["raw"].get("model")
        except Exception:
            try:
                call.update(raw=_safe(repr(raw)), answered_by=None)
            except Exception:
                call.update(raw=object.__repr__(raw), answered_by=None)
    call["seconds"] = time.monotonic() - start
    save()
    return call


def _validate(usage):
    for key, n in usage.items():
        if n is not None and (key.endswith("_tokens") or key == "cost"):
            if type(n) not in (int, float) or not math.isfinite(n) or n < 0:
                raise ValueError
            if key != "cost" and n != int(n):
                raise ValueError
        elif isinstance(n, dict):
            _validate(n)


def _account(call):
    from . import eval_no_tools as v1

    raw, req = call["raw"], call["request"]
    try:
        usage = (raw.get("usage") or {}).copy()
        _validate(usage)
        prompt, written = usage.get("prompt_tokens"), usage.get("completion_tokens")
        if "gemini" in req["model"] and prompt and written is not None:
            # In a filtered reply only the total has the thinking tokens.
            written = max(written, (usage.get("total_tokens") or 0) - prompt)
            usage["completion_tokens"] = written
        for chat, native in (("prompt", "input"), ("completion", "output")):
            if usage.get(chat + "_tokens") == 0:
                usage.setdefault(native + "_tokens", 0)
        meta = v1._extract_usage_metadata(
            SimpleNamespace(**(raw | {"usage": usage})), req["model"], [], ""
        )
        cost = meta["reconstructed_cost_usd"]
        if cost is not None:
            cost *= _tier(req["model"], meta["prompt_tokens"] or 0)
            _validate({"cost": cost})
            meta["reconstructed_cost_usd"] = cost
            meta["total_cost_usd"] = max(cost, usage.get("cost") or 0)
        if not meta["prompt_tokens"]:
            # litellm writes zeros where a reply has no usage.
            meta["total_cost_usd"] = usage.get("cost") or None
        meta["estimated_cost_usd"] = meta["total_cost_usd"]
        call["finish"] = _finish(raw, req)
        if passing_failure(raw):
            call.update(finish="failed", retry=True)
        call["usage"] = meta
        call["answered_by"] = raw.get("model")
        if not isinstance(call["answered_by"], (str, type(None))):
            raise ValueError
    except (AttributeError, TypeError, ValueError, IndexError, KeyError, OverflowError):
        call.update(usage={}, finish="unreadable reply")


def _charge(call):
    if call.get("refused"):
        return 0
    cost = call.get("usage", {}).get("total_cost_usd")
    return call["reserved"] if cost is None else cost


def same_model(answered, requested):
    """Whether a reply names the model that was asked. It may add a date or "latest"
    to a name without one."""
    name, mid = (n.lower().split("/")[-1] for n in (answered, requested))
    mid = mid.removesuffix("-latest")
    return mid in (name, re.sub(r"(-latest|-\d{4}-?\d\d-?\d\d)+$", "", name))


def _drive(question, record, send, remaining, save, again=False, accept_name=()):
    """Replay saved turns first.

    After a refused, rate-limited or broken connection the same request goes again
    at once, up to MAX_ATTEMPTS times, and the most that the lost call could have
    cost stays counted. After a timeout nobody knows the outcome, and the request
    goes again only with --again.
    """
    from . import eval_no_tools as v1

    req = deepcopy(record["request"])
    missing = list(asked(*question))
    answers = {}
    calls = record["calls"]
    saved = iter(calls.copy())
    record.pop("failed", None)
    for turn in range(v1.MAX_REPAIR_ROUNDS + 1):
        attempt = 0
        while True:
            call = next(saved, None)
            fresh = call is None
            if fresh:
                call = _attempt(req, send, calls, remaining, save)
            elif call["request"] != req:
                raise ValueError("Saved and current repair requests differ")
            if "raw" in call:
                if fresh:
                    _account(call)
                if call["finish"] != "unreadable reply" and not call.get("retry"):
                    break
            remaining -= _charge(call)
            error = call.get("error", call.get("finish", "unknown"))
            blocked = error in ("unknown", "unreadable reply")
            if not fresh and (call is not calls[-1] or again or not blocked):
                continue
            attempt += 1
            if not call.get("retry") or attempt >= v1.MAX_ATTEMPTS:
                record["failed"] = error
                break
            time.sleep(v1.RETRY_BASE_DELAY * 2 ** (attempt - 1))
        if record.get("failed"):
            break
        raw = call["raw"]
        if call.get("cache_hit") or v1._response_cache_hit(raw):
            raise RuntimeError("Unexpected cached reply")
        name = call["answered_by"]
        if not (not name or name in accept_name or same_model(name, req["model"])):
            record["spent"] = round(math.fsum(map(_charge, calls)), 12)
            save()
            raise ValueError(f"Requested {req['model']}, answered by {name}")
        remaining -= _charge(call)
        found = read(raw)
        answers.update({key: found[key] for key in missing if key in found})
        missing = reply_v2.missing(answers, missing)
        record.update(answers=answers, missing=missing)
        record["unexplained"] = reply_v2.unexplained(answers, answers)
        if not missing or call["finish"] in ("refusal", "content_filter", "incomplete"):
            break
        if turn < v1.MAX_REPAIR_ROUNDS:
            _repair(req, raw, missing)
            save()
    record.update(
        done="failed" not in record,
        spent=round(math.fsum(map(_charge, calls)), 12),
        includes_reserves=any(
            not c.get("refused") and c.get("usage", {}).get("total_cost_usd") is None
            for c in calls
        ),
    )
    save()
    return record


def _record(question, model, arm="none", calculator=None):
    from . import eval_no_tools as v1

    req = request(question, model)
    if v1.MAX_ATTEMPTS < 1 or v1.MAX_REPAIR_ROUNDS < 0:
        raise ValueError("Invalid attempt or repair count")
    if _safe([question[0].id, model, req]) != [question[0].id, model, req]:
        raise ValueError("Unsafe request")
    packages = ("policybench", "policyengine-us", "litellm", "numpy", "openai")
    record = dict(
        home=question[0].id,
        model=model,
        identity=question_v2.identity(*question, reply_v2.INSTRUCTIONS),
        output_limit=MAX_OUTPUT_TOKENS,
        request=req,
        rounds=v1.MAX_REPAIR_ROUNDS,
        attempts=v1.MAX_ATTEMPTS,
        versions={p: version(p) for p in packages},
        calls=[],
        unexplained=[],
    )
    if arm != "none":
        from . import arms_v2

        arms_v2.prepare(record, arm, calculator)
    return record


def ask(question, model, send, arm="none", calculator=None):
    """In-memory conversation for an injected transport. Live runs use run()."""
    record = _record(question, model, arm, calculator)
    return _dispatch(
        question, record, send, math.inf, lambda: None, False, (), calculator
    )


def _dispatch(question, record, send, remaining, save, again, accept_name, calculator):
    args = question, record, send, remaining, save, again, accept_name
    if "arm" in record:
        from . import arms_v2

        return arms_v2.drive(*args, calculator)
    return _drive(*args)


def _reserve(record):
    if "arm" in record:
        from . import arms_v2

        return arms_v2.reserve(record)
    return maximum(record["request"])


def _stem(record):
    prefix = "v2-" + (record["arm"] + "-" if "arm" in record else "")
    return prefix + _digest([record["model"], record["home"]])


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _save(path, record, directory):
    temporary = path.with_suffix(".pending")
    data = json.dumps(record, allow_nan=False)
    for failures in count():
        try:
            temporary.write_text(data)
            break
        except OSError as error:
            if failures and error.errno not in (errno.ENOSPC, errno.EDQUOT):
                raise
        if failures:
            # A paid reply exists only here until there is room for it.
            with suppress(OSError):  # The log may be on the full disk too.
                print("No room to save a reply. Free some disk space.", flush=True)
            time.sleep(60)
    with temporary.open() as stream:
        os.fsync(stream.fileno())
    temporary.replace(path)
    os.fsync(directory)


def _recover(pending):
    path = pending.with_suffix(".json")
    previous = json.loads(path.read_text()) if path.exists() else {}
    old = previous.get("calls", [])
    try:
        new = json.loads(pending.read_text())
        calls = new["calls"]
        valid = path.stem == _stem(new)
        if "arm" in previous:
            log = previous["calculations"]
            valid &= new["calculations"][: len(log)] == log
        if old and not {"raw", "error"}.intersection(old[-1]):
            valid &= old[-1].items() <= calls[len(old) - 1].items()
            old = old[:-1]
        if valid and isinstance(calls, list) and calls[: len(old)] == old:
            pending.replace(path)
            return
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        pass
    i = 1
    while (broken := pending.with_name(f"{pending.name}.broken{i}")).exists():
        i += 1
    pending.rename(broken)


def run(
    questions,
    models,
    folder,
    send,
    limit,
    again=False,
    accept_name=(),
    arm="none",
    calculator=None,
):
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
            if path.name == ".DS_Store":
                continue  # macOS writes one when somebody opens the folder.
            pattern = (
                r"v2-(web(\+calculator)?-)?[a-f0-9]{64}\.(json|pending(\.broken\d+)?)"
            )
            valid = re.fullmatch(pattern, path.name)
            if path.is_symlink() or not path.is_file() or not valid:
                raise ValueError("Expected a v2-only folder")
        for path in folder.glob("*.pending"):
            _recover(path)
        for path in folder.glob("*.json"):
            saved = json.loads(path.read_text())
            if path.stem != _stem(saved):
                raise ValueError("Misplaced v2 record")
            records[path] = saved
        plan = {}
        questions = list(questions)
        for model in models:
            for question in questions:
                new = _record(question, model, arm, calculator)
                _reserve(new)
                path = folder / (_stem(new) + ".json")
                record = records.setdefault(path, new)
                fields = ("identity", "request", "rounds", "attempts", "output_limit")
                for key in fields + ("settings",):
                    if record.get(key) != new.get(key):
                        raise ValueError(f"saved {key} differs from requested {key}")
                plan[path] = question
        seen, versions = set(), set()
        for row in records.values():
            if row.get("arm") == arm == "web+calculator":
                versions.add(row["settings"]["calculator_version"])
            key = row["home"], row.get("arm"), _digest(row["request"])
            if key in seen:
                raise ValueError("Duplicate request for one home")
            seen.add(key)
            for call in row["calls"]:
                if "raw" in call and "arm" not in row:
                    _account(call)
        if len(versions) > 1:
            raise ValueError("saved calculator differs from requested calculator")
        spent = sum(_charge(c) for r in records.values() for c in r["calls"])
        for path, question in plan.items():
            record = records[path]
            if record.get("done"):
                continue
            spent -= sum(map(_charge, record["calls"]))
            save = partial(_save, path, record, directory)
            _dispatch(
                question,
                record,
                send,
                limit - spent,
                save,
                again,
                accept_name,
                calculator,
            )
            spent += math.fsum(map(_charge, record["calls"]))
        return [records[path] for path in plan]
    finally:
        os.close(directory)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--homes", type=Path, required=True)
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument(
        "--arm", choices=("none", "web", "web+calculator"), default="none"
    )
    parser.add_argument(
        "--calculator", help="module:attribute exporting an arms_v2.Calculator"
    )
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--limit", type=float)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--again", action="store_true")
    parser.add_argument("--accept-name", action="append", default=[])
    args = parser.parse_args(argv)
    calculator = None
    if args.arm == "web+calculator":
        from importlib import import_module

        if not args.calculator or ":" not in args.calculator:
            parser.error("--calculator module:attribute is required")
        module, name = args.calculator.split(":", 1)
        calculator = getattr(import_module(module), name)
    if not args.dry_run and (args.folder is None or args.limit is None):
        parser.error("--folder and --limit are required")
    questions = [from_entry(row) for row in json.loads(args.homes.read_text())]
    if not args.dry_run:
        models, folder = args.models, args.folder
        rows = run(
            questions,
            models,
            folder,
            _send,
            args.limit,
            args.again,
            args.accept_name,
            args.arm,
            calculator,
        )
        failed = [f"{r['model']} {r['home']}" for r in rows if r.get("failed")]
        if failed:
            print("Failed homes:", *failed, sep="\n")
            raise SystemExit(1)
        return
    for model in args.models:
        rows = [_record(q, model, args.arm, calculator) for q in questions]
        bodies = (r.get("settings", {}).get("first", r["request"]) for r in rows)
        size = max((len(json.dumps(body)) for body in bodies), default=0)
        total = sum(_reserve(r) * r["attempts"] for r in rows)
        label = f"{model}: {len(rows)} homes, up to {size} bytes"
        print(f"{label}, about ${total:.6f} for the first requests with retries")


if __name__ == "__main__":
    main()
