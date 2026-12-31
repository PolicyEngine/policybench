"""Native search conversations. Replay the saved JSON before doing new work."""

import json
import math
import os
import re
import signal
import threading
import time
from collections import Counter
from contextlib import contextmanager, suppress
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Callable

import httpx

from . import reply_v2
from . import run_v2 as runner

CALCULATIONS = 8
CALLS = 24
SEARCHES = 50
GOOGLE_RESERVE = 200
CLOSE_AFTER = 20
REQUESTS = 40
TIMEOUT = 1800
# The largest context window of the models. It only sets what a request holds back.
WINDOW = 1_050_000
# How the three say that a conversation no longer fits into it.
FULL = "context window"
TOO_LONG = r"context_length_exceeded|prompt is too long|input token count.*exceeds"
NOTICES = {
    "web": "Web search is available. Use it or leave it unused, as you see fit.",
    "web+calculator": (
        "Web search and `calculate`, a US tax and benefit calculator, are available. "
        "Use either, both or neither, as you see fit. Up to {limit} successful "
        "calculations are available in {calls} attempts."
    ),
}
CLOSE = "Give your answers now, in the form that was asked for."
BLOCKED = ["policybench.org", "github.com", "githubusercontent.com"]
CLAUDE_SEARCH = dict(
    type="web_search_20260318",
    name="web_search",
    allowed_callers=["direct"],
    blocked_domains=BLOCKED,
)
GPT_SEARCH = dict(type="web_search", filters=dict(blocked_domains=BLOCKED))
# Without storing, a model's earlier reasoning goes back in encrypted form.
INCLUDE = ["reasoning.encrypted_content"]
SOURCES = ["web_search_call.action.sources"]
PAGES = ("open_page", "find_in_page")
GOOGLE_SEARCH = {"googleSearch": {}}
GOOGLE_CONFIG = {"includeServerSideToolInvocations": True}
GOOGLE_MODE = "VALIDATED"
EXHAUSTED = "No calculations are left."
# How the three say that a reply reached its limit on length.
CUTS = ("max_tokens", "max_output_tokens", "MAX_TOKENS", "CONTINUATION")
# How Google says that it held a reply back. OTHER isn't here: it stands for an unknown
# reason, which can be a fault of Google's.
HELD_BACK = (
    "SAFETY",
    "RECITATION",
    "LANGUAGE",
    "BLOCKLIST",
    "PROHIBITED_CONTENT",
    "SPII",
    "ESCALATION",
)
# And that the account is limited or closed.
CLOSED = "PUP_LIMITED_DISABLED"


@dataclass
class Calculator:
    name: str
    description: str
    schema: dict
    calculate: Callable[[dict], dict]
    timeout: float = 60
    # What it calculates with, so that a saved run can't go on with another one.
    version: str = field(kw_only=True)


@dataclass
class Turn:
    items: list
    finish: str
    text: str = ""
    calls: list = field(default_factory=list)
    searches: int = 0
    # Of these, the ones that cost nothing.
    free: int = 0
    pending: bool = False

    def cut(self, in_a_call):
        """A cut-off reply that ends within a call may lack some of its facts. The
        interface can close the call's brackets, so that nobody sees it."""
        if in_a_call and self.calls:
            self.calls[-1] = (*self.calls[-1][:2], None)


class Anthropic:
    key = "ANTHROPIC_API_KEY"
    url = "https://api.anthropic.com/v1/messages"
    price = 0.010

    @staticmethod
    def headers(key):
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}

    @staticmethod
    def body(mid, history, limit, fn, left, off):
        tools = [dict(CLAUDE_SEARCH, max_uses=SEARCHES)]
        if fn:
            tools.append(
                dict(name=fn.name, description=fn.description, input_schema=fn.schema)
            )
        messages = deepcopy(history)
        user = next(m for m in reversed(messages) if m["role"] == "user")
        user["content"][-1]["cache_control"] = {"type": "ephemeral"}
        body = dict(model=mid, messages=messages, max_tokens=limit, tools=tools)
        if off:
            body["tool_choice"] = {"type": "none"}
        return body

    @staticmethod
    def user(results, text):
        parts = [
            dict(type="tool_result", tool_use_id=i, content=json.dumps(r))
            for i, r in results
        ]
        if text:
            parts.append(dict(type="text", text=text))
        return [dict(role="user", content=parts)] if parts else []

    @staticmethod
    def parse(raw, active):
        blocks = raw.get("content") or []
        reason = raw.get("stop_reason")
        full = reason == "model_context_window_exceeded"
        turn = Turn([dict(role="assistant", content=blocks)], FULL if full else reason)
        for b in blocks:
            kind = b["type"]
            if kind == "text":
                turn.text += b["text"]
            elif kind == "tool_use":
                turn.calls.append((b["id"], b["name"], b.get("input")))
            elif kind == "server_tool_use":
                active.add(b["id"])
                turn.text = ""
            elif kind == "web_search_tool_result":
                active.discard(b["tool_use_id"])
                turn.text = ""
        if turn.finish in (FULL, *CUTS):
            turn.cut(blocks and blocks[-1]["type"] == "tool_use")
        turn.pending = bool(active) or reason == "pause_turn"
        usage = raw.get("usage") or {}
        # Where the count is missing, the results that arrived were searches.
        results = sum(
            b["type"] == "web_search_tool_result" and isinstance(b.get("content"), list)
            for b in blocks
        )
        turn.searches = (usage.get("server_tool_use") or {}).get(
            "web_search_requests", results
        )
        return turn

    @staticmethod
    def tokens(raw):
        u = raw["usage"]
        read = u.get("cache_read_input_tokens", 0)
        write = u.get("cache_creation_input_tokens", 0)
        return u["input_tokens"] + read + write, u["output_tokens"], read, write


def openai_tools(left):
    if left <= 0:
        return [], dict(include=INCLUDE)
    return [GPT_SEARCH], dict(max_tool_calls=left, include=INCLUDE + SOURCES)


class OpenAI:
    key = "OPENAI_API_KEY"
    url = "https://api.openai.com/v1/responses"
    price = 0.010

    @staticmethod
    def headers(key):
        return {"Authorization": "Bearer " + key}

    @staticmethod
    def body(mid, history, limit, fn, left, off):
        tools, extra = openai_tools(left)
        if fn:
            tools.append(
                dict(
                    type="function",
                    name=fn.name,
                    description=fn.description,
                    parameters=fn.schema,
                    # Left out, the API may make every optional field required.
                    strict=False,
                )
            )
        if off and tools:
            extra["tool_choice"] = "none"
        return dict(
            model=mid,
            input=history if len(history) > 1 else history[0]["content"],
            store=False,
            max_output_tokens=limit,
            tools=tools,
            **extra,
        )

    @staticmethod
    def user(results, text):
        items = [
            dict(type="function_call_output", call_id=i, output=json.dumps(r))
            for i, r in results
        ]
        if text:
            items.append(dict(role="user", content=text))
        return items

    @staticmethod
    def parse(raw, active):
        reason = (raw.get("incomplete_details") or {}).get("reason")
        turn = Turn(raw.get("output") or [], reason or raw.get("status"))
        for item in turn.items:
            kind = item["type"]
            if kind == "message":
                for part in item["content"]:
                    if part["type"] == "refusal":
                        turn.finish = "refusal"
                    elif part["type"] == "output_text":
                        turn.text += part["text"]
            elif kind == "web_search_call":
                turn.searches += 1
                # Opening a page or looking for words in it counts, and costs nothing.
                turn.free += (item.get("action") or {}).get("type") in PAGES
                turn.text = ""
            elif kind == "function_call":
                args = item.get("arguments")
                try:
                    found = json.loads(args)
                    json.dumps(found, allow_nan=False)
                    args = found
                except (RecursionError, ValueError, TypeError):
                    pass
                turn.calls.append((item["call_id"], item["name"], args))
        if raw.get("status") == "incomplete":
            turn.cut(turn.items and turn.items[-1]["type"] == "function_call")
        if raw.get("status") == "failed" and not runner.passing_failure(raw):
            error = raw.get("error")
            code = error.get("code") if isinstance(error, dict) else None
            turn.finish = FULL if code == "context_length_exceeded" else "refusal"
        return turn

    @staticmethod
    def tokens(raw):
        u = raw["usage"]
        d = u.get("input_tokens_details") or {}
        return (
            u["input_tokens"],
            u["output_tokens"],
            d.get("cached_tokens", 0),
            d.get("cache_write_tokens", 0),
        )


def google_tools(fn, off):
    tools = [] if off else [GOOGLE_SEARCH]
    config = GOOGLE_CONFIG.copy()
    if fn:
        # `parameters` takes only a part of OpenAPI, without `additionalProperties`.
        declaration = dict(
            name=fn.name, description=fn.description, parametersJsonSchema=fn.schema
        )
        tools.append(dict(functionDeclarations=[declaration]))
    if fn:
        config["functionCallingConfig"] = dict(mode="NONE" if off else GOOGLE_MODE)
    return dict(tools=tools, toolConfig=config)


class Google:
    key = "GEMINI_API_KEY"
    url = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
    price = 0.014

    @staticmethod
    def headers(key):
        return {"x-goog-api-key": key}

    @staticmethod
    def body(mid, history, limit, fn, left, off):
        config = dict(max_output_tokens=limit)
        # Pinned LiteLLM sends this default explicitly on Gemini 3+.
        major = re.match(r"gemini/gemini-(\d+)", mid)
        if major and int(major[1]) >= 3:
            config["temperature"] = 1.0
        return dict(
            contents=history,
            generationConfig=config,
            **google_tools(fn, off),
        )

    @staticmethod
    def user(results, text):
        parts = [
            dict(functionResponse=dict(name="calculate", id=i, response=r))
            for i, r in results
        ]
        if text:
            parts.append(dict(text=text))
        return [dict(role="user", parts=parts)] if parts else []

    @staticmethod
    def ending(raw):
        with suppress(AttributeError, IndexError, KeyError, TypeError):
            return raw["candidates"][0].get("finishReason")

    @staticmethod
    def parse(raw, active):
        candidate = (raw.get("candidates") or [{}])[0]
        content = candidate.get("content") or {}
        reason = candidate.get("finishReason")
        blocked = (raw.get("promptFeedback") or {}).get("blockReason")
        if blocked or reason in HELD_BACK:
            reason = "refusal"
        turn = Turn([content], reason)
        visible = Counter()
        parts = content.get("parts") or []
        for part in parts:
            if "functionCall" in part:
                f = part["functionCall"] or {}
                if not f.get("id") and reason in (
                    "MALFORMED_FUNCTION_CALL",
                    "MALFORMED_RESPONSE",
                    "UNEXPECTED_TOOL_CALL",
                    "TOO_MANY_TOOL_CALLS",
                ):
                    continue
                turn.calls.append((f["id"], f["name"], f.get("args")))
            elif "toolCall" in part or "toolResponse" in part:
                turn.text = ""
                tool = part.get("toolCall")
                if tool:
                    queries = (tool.get("args") or {}).get("queries") or []
                    queries = [q for q in queries if q.strip()]
                    visible.update(queries)
                    if tool.get("id") is None or tool["id"] not in active:
                        active.add(tool.get("id"))
                        turn.searches += len(queries)
            elif not part.get("thought"):
                turn.text += part.get("text", "")
        if reason in CUTS:
            turn.cut(parts and "functionCall" in parts[-1])
        meta = candidate.get("groundingMetadata") or {}
        grounded = Counter(
            q
            for q in meta.get("webSearchQueries") or []
            # An answer can name the queries of an earlier reply.
            if q.strip() and ("query", q) not in active
        )
        turn.searches += (grounded - visible).total()
        active.update(("query", q) for q in visible + grounded)
        return turn

    @staticmethod
    def tokens(raw):
        u = raw["usageMetadata"]
        return (
            u["promptTokenCount"],
            # Google leaves out a count of zero.
            u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0),
            u.get("cachedContentTokenCount", 0),
            0,
        )


def setup(req, arm, calculator):
    mid = req["model"]
    defaults = dict(
        model=mid, timeout=runner.TIMEOUT, caching=False, num_retries=0, max_retries=0
    )
    if mid.startswith(("gpt-5", "gpt-6")) and "/" not in mid:
        api = OpenAI
        text = req.get("input")
        limit = req.get("max_output_tokens")
        defaults.update(input=text, max_output_tokens=limit, store=False)
    else:
        if mid.startswith("claude-") and "/" not in mid:
            api = Anthropic
        elif mid.startswith("gemini/gemini-") and mid.count("/") == 1:
            api = Google
        else:
            raise ValueError(f"Unsupported provider for {mid}")
        text = req["messages"][0]["content"]
        limit = req.get("max_completion_tokens")
        defaults.update(
            messages=[dict(role="user", content=text)], max_completion_tokens=limit
        )
    if req != defaults or not isinstance(text, str) or not limit:
        raise ValueError(
            f"Unsupported request settings for {mid}: {req.keys() - defaults.keys()}"
        )
    if arm not in NOTICES:
        raise ValueError("Unknown arm")
    if arm == "web+calculator" and (not calculator or calculator.name != "calculate"):
        raise ValueError("A calculator named calculate is required")
    if arm == "web+calculator" and not (
        isinstance(calculator.version, str) and calculator.version.strip()
    ):
        raise ValueError("The calculator needs a version")
    return api, api.user([], text + "\n\n" + notice(arm)), limit


def notice(arm):
    return NOTICES[arm].format(limit=CALCULATIONS, calls=CALLS)


def prepare(record, arm, calculator):
    req = record["request"]
    api, history, limit = setup(req, arm, calculator)
    mid = req["model"]
    fn = calculator if arm == "web+calculator" else None
    first = api.body(mid, history, limit, fn, SEARCHES, False)
    settings = dict(
        first=first,
        notice=notice(arm),
        close=CLOSE,
        calculations=CALCULATIONS,
        calls=CALLS,
        searches=SEARCHES,
        close_after=CLOSE_AFTER,
        requests=REQUESTS,
        timeout=TIMEOUT,
        calculator_timeout=fn.timeout if fn else None,
        calculator_version=fn.version if fn else None,
        window=WINDOW,
        search_price=api.price,
        reserve_queries=GOOGLE_RESERVE if api is Google else SEARCHES,
    )
    if runner._safe(settings) != settings or scrub(settings) != settings:
        raise ValueError("Unsafe arm settings")
    record.update(arm=arm, settings=settings, calculations=[])


def reserve(record):
    """Allow the full window and searches. Rebilling search results within
    one reply can exceed this estimate, so it is not a hard bound.
    """
    s = record["settings"]
    return (
        runner.maximum(record["request"], s["window"])
        + s["reserve_queries"] * s["search_price"]
    )


def account(api, mid, raw, turn):
    from . import eval_no_tools as v1

    usage = dict(
        searches=turn.searches,
        search_cost_usd=(turn.searches - turn.free) * api.price,
        search_cost_lower_bound=api is Google,
    )
    try:
        prompt, output, read, write = api.tokens(raw)
        if any(type(n) is not int or n < 0 for n in (prompt, output, read, write)):
            return usage
        cost = v1._reconstruct_token_cost(
            model_name=mid,
            model_id=mid,
            prompt_tokens=prompt,
            completion_tokens=output,
            cached_prompt_tokens=read,
            cache_write_prompt_tokens=write,
        ).usd
        if cost is not None and math.isfinite(cost) and cost >= 0:
            cost *= runner._tier(mid, prompt)
            usage.update(
                prompt_tokens=prompt,
                completion_tokens=output,
                cached_prompt_tokens=read,
                cache_write_prompt_tokens=write,
                reconstructed_cost_usd=cost,
                total_cost_usd=cost + usage["search_cost_usd"],
            )
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        pass
    return usage


@contextmanager
def deadline(seconds):
    """Bound synchronous work on the CLI thread, including slow streams."""
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("Native arms require the main thread for deadlines")

    def expired(*_):
        raise TimeoutError

    previous = signal.signal(signal.SIGALRM, expired)
    timer = signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, *timer)
        signal.signal(signal.SIGALRM, previous)


def scrub(data):
    # Diagnostic redaction also masks signed thinking blocks. Only remove
    # actual provider keys from replayable JSON.
    keys = [os.getenv(api.key) for api in (Anthropic, OpenAI, Google)]

    def clean(value):
        if isinstance(value, dict):
            return {clean(k): clean(v) for k, v in value.items()}
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, str):
            for key in keys:
                if key:
                    value = value.replace(key, "[REDACTED]")
        return value

    return clean(json.loads(json.dumps(data, allow_nan=False)))


def attempt(api, mid, call, send):
    start = time.monotonic()
    try:
        with deadline(TIMEOUT):
            if send is runner._send:
                headers = {"Content-Type": "application/json"}
                response = httpx.post(
                    api.url.format(mid.split("/")[-1]),
                    headers=headers | api.headers(os.environ[api.key]),
                    # In ASCII even half of a surrogate pair can go back.
                    content=json.dumps(call["request"]),
                    timeout=TIMEOUT,
                )
                response.raise_for_status()
                data = response.content
            else:
                data = send(**deepcopy(call["request"]))
            try:
                call["raw"] = scrub(json.loads(data) if type(data) is bytes else data)
            except (RecursionError, ValueError) as exc:
                raise httpx.DecodingError("No JSON") from exc
        if api is Google and api.ending(call["raw"]) == CLOSED:
            # As if it had refused the request, so that the model stops.
            del call["raw"]
            call.update(error="HTTP 403", detail=CLOSED, retry=False, refused=True)
        elif runner.passing_failure(call["raw"]):
            call.update(error="failed", detail=call["raw"]["error"], retry=True)
            # What it says it used, if it does, with the searches that it made.
            with suppress(AttributeError, KeyError, TypeError, ValueError):
                turn = api.parse(call["raw"], set())
                call["usage"] = account(api, mid, call["raw"], turn)
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        detail = runner._safe(scrub(exc.response.text))
        full = code == 400 and re.search(TOO_LONG, detail, re.I)
        call.update(
            error=FULL if full else f"HTTP {code}",
            detail=detail,
            retry=code in (409, 429) or 500 <= code < 600,
            refused=bool(full) or code in runner.REFUSED,
        )
        if code in (408, 504):
            # Somebody on the way gave up. The model may have finished, for money.
            call.update(error="unknown", detail=f"Timeout: HTTP {code}", retry=False)
    except (
        ConnectionRefusedError,
        httpx.ConnectError,
        httpx.ConnectTimeout,
        httpx.PoolTimeout,
    ) as exc:
        # It was never sent.
        call.update(error=type(exc).__name__, retry=True, refused=True)
    except (TimeoutError, ConnectionError, httpx.RequestError) as exc:
        # The provider may have answered it, for money.
        call.update(error="unknown", detail=type(exc).__name__, retry=False)
    except Exception as exc:
        call.update(error=type(exc).__name__, retry=False)
    call["seconds"] = time.monotonic() - start


def calculate(fn, name, args, allowed):
    if not allowed:
        return dict(error=[EXHAUSTED])
    if not isinstance(args, dict):
        return dict(error=["The arguments aren't a JSON object."])
    if name != fn.name:
        return dict(error=["Unknown function."])
    try:
        with deadline(fn.timeout):
            result = scrub(fn.calculate(deepcopy(args)))
            if isinstance(result, dict):
                return result
    except TimeoutError:
        return dict(error=["The calculation timed out."])
    except Exception:
        pass
    return dict(error=["The calculation failed."])


def drive(question, record, send, remaining, save, again, accept_name, calculator):
    from . import eval_no_tools as v1

    req = record["request"]
    mid = req["model"]
    fn = calculator if record["arm"] == "web+calculator" else None
    api, history, limit = setup(req, record["arm"], fn)
    if send is runner._send and not os.environ.get(api.key):
        raise ValueError(f"{api.key} is missing")
    calls, log = record["calls"], record["calculations"]
    answers, missing = {}, list(runner.asked(*question))
    active = set()
    left, searches = CALCULATIONS, SEARCHES
    index = streak = repairs = retries = replies = rounds = 0
    off = closing = False
    # The text of a reply whose search isn't over. It counts if nothing follows.
    draft = ""
    previous_failure = record.pop("failed", None)
    step = -1

    def take(text):
        nonlocal missing
        found = runner.read(text)
        answers.update({k: found[k] for k in missing if k in found})
        missing = reply_v2.missing(answers, missing)

    # Failed requests have a limit of their own and don't count as replies.
    while replies < REQUESTS:
        step += 1
        body = api.body(mid, history, limit, fn, searches, off)
        fresh = step == len(calls)
        if fresh:
            amount = reserve(record)
            if amount > remaining:
                raise ValueError("Dollar limit would be exceeded")
            calls.append(
                dict(
                    request=body,
                    started=time.time(),
                    reserved=amount,
                    attempt=retries + 1,
                )
            )
            save()
        call = calls[step]
        # A provider reads the bytes, so another order of the keys counts too.
        if json.dumps(call["request"]) != json.dumps(body):
            raise ValueError("Saved and current requests differ")
        if fresh:
            attempt(api, mid, call, send)
        elif "raw" not in call and "error" not in call:
            call.update(error="unknown", retry=False)
            save()
        if "error" in call:
            if fresh:
                save()
            remaining -= runner._charge(call)
            retries = call["attempt"]
            if not fresh and (
                step + 1 < len(calls)
                or again
                or (previous_failure and call["error"] not in ("unknown", FULL))
            ):
                if step + 1 == len(calls):
                    retries = 0
                continue
            if not call["retry"] or retries >= record["attempts"]:
                record["failed"] = call["error"]
                break
            time.sleep(v1.RETRY_BASE_DELAY * 2 ** (retries - 1))
            continue
        retries = 0
        replies += 1
        raw = call["raw"]
        try:
            name = raw.get("modelVersion" if api is Google else "model")
            turn = api.parse(raw, active)
            usage = account(api, mid, raw, turn)
            call.update(answered_by=name, finish=turn.finish, usage=usage)
        except (AttributeError, KeyError, TypeError, ValueError):
            call.update(finish="unreadable reply", usage={})
            if fresh:
                save()
            if not fresh and (step + 1 < len(calls) or again):
                remaining -= runner._charge(call)
                continue
            record["failed"] = call["finish"]
            break
        if fresh:
            save()
        remaining -= runner._charge(call)
        if not (not name or name in accept_name or runner.same_model(name, mid)):
            record["spent"] = math.fsum(map(runner._charge, calls))
            save()
            raise ValueError(f"Requested {mid}, answered by {name}")
        ended = turn.finish in ("refusal", "content_filter", "incomplete", FULL)
        draft = ""
        if not turn.calls:
            if ended or not turn.pending:
                take(turn.text)
            else:
                draft = turn.text
        if ended:
            if turn.finish == FULL and missing:
                record["failed"] = FULL
            break
        results = []
        beyond = bool(turn.calls) and (not left or index >= CALLS)
        streak = streak + 1 if beyond else 0
        for ident, name, args in turn.calls:
            allowed = bool(fn and not off and left and index < CALLS)
            if index == len(log):
                start = time.monotonic()
                result = calculate(fn, name, args, allowed)
                available = left - int("error" not in result)
                result["calculations_left"] = (
                    available if allowed and index + 1 < CALLS else 0
                )
                log.append(
                    dict(
                        id=ident,
                        arguments=args,
                        result=result,
                        seconds=time.monotonic() - start,
                    )
                )
                save()
            if log[index]["id"] != ident or log[index]["arguments"] != args:
                raise ValueError("Saved and current calculations differ")
            result = log[index]["result"]
            left = result["calculations_left"]
            index += 1
            results.append((ident, result))
        text = None
        # A pause of Claude's search isn't a round with the calculator.
        rounds += bool(turn.calls)
        if turn.calls or turn.pending:
            closing |= rounds >= CLOSE_AFTER or streak >= 2
            if closing and not turn.pending and not off:
                text, off = CLOSE, True
        else:
            if not missing or repairs >= record["rounds"]:
                break
            repairs += 1
            if not turn.text.strip():
                # The same request goes again. This reply is left out, and its
                # searches don't count.
                continue
            text, off = reply_v2.again(missing), True
        searches -= turn.searches
        history = history + turn.items + api.user(results, text)
    else:
        record["failed"] = "Request limit reached"
    take(draft)
    record.update(
        answers=answers,
        missing=missing,
        done="failed" not in record,
        unexplained=reply_v2.unexplained(answers, answers),
        spent=round(math.fsum(map(runner._charge, calls)), 12),
        includes_reserves=any(
            not c.get("refused") and "total_cost_usd" not in c.get("usage", {})
            for c in calls
        ),
    )
    save()
    return record
