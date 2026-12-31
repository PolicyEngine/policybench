"""Find our pages in the sources a provider disclosed."""

import re
from urllib.parse import unquote, urlsplit

WORDS = ("policyengine", "policy-engine", "policybench", "theaxiomfoundation")
SITES = ("axiom.org", "axiom-foundation.org")
DOMAIN = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", re.I | re.A
)


def ours(url):
    """Whether an address has one of our names in its host or path, or None."""
    if not isinstance(url, str) or any(c.isspace() for c in url):
        return None
    try:
        page = urlsplit(url)
        host = (page.hostname or "").lower().rstrip(".")
        if page.scheme not in ("http", "https") or not host or page.port == 0:
            return None
    except ValueError:
        return None
    if any(host == site or host.endswith("." + site) for site in SITES):
        return True
    address = host + unquote(page.path).lower()
    return any(word in address for word in WORDS)


class RedirectTitle(str):
    """A domain disclosed in place of the destination URL."""


def openai(raw):
    for item in raw.get("output") or []:
        if item.get("type") == "web_search_call":
            action = item.get("action") or {}
            if action.get("type") != "search":
                yield action.get("url")
            elif not isinstance(sources := action.get("sources"), list):
                yield None
            else:
                for source in sources:
                    yield source.get("url")
        else:
            for part in item.get("content") or []:
                for note in part.get("annotations") or []:
                    if note.get("type") == "url_citation" or (
                        "type" not in note and "url" in note
                    ):
                        yield note.get("url")


def anthropic(raw, pending):
    for block in raw.get("content") or []:
        if block.get("type") == "server_tool_use" and block.get("name") == "web_search":
            pending.add(block.get("id"))
        if block.get("type") == "web_search_tool_result":
            pending.discard(block.get("tool_use_id"))
            content = block.get("content")
            if isinstance(content, list):
                for result in content:
                    yield result.get("url")
            elif not isinstance(content, dict):
                yield None
        for citation in block.get("citations") or []:
            yield citation.get("url")


def google(raw):
    """Google only lists pages that supported the reply, so a search leaves it open
    which others the model saw."""
    for candidate in raw.get("candidates") or []:
        meta = candidate.get("groundingMetadata") or {}
        parts = (candidate.get("content") or {}).get("parts") or []
        if meta.get("webSearchQueries") or any(
            "toolCall" in p or "toolResponse" in p for p in parts
        ):
            yield None
        for chunk in meta.get("groundingChunks") or []:
            if web := chunk.get("web"):
                yield None
                uri = web.get("uri")
                try:
                    host = urlsplit(uri).hostname
                except (AttributeError, TypeError, ValueError):
                    host = None
                if host == "vertexaisearch.cloud.google.com":
                    # Its title is the domain of the page behind the link.
                    title = web.get("title")
                    if (
                        isinstance(title, str)
                        and len(title) <= 253
                        and DOMAIN.fullmatch(title)
                    ):
                        yield RedirectTitle(title)
                else:
                    yield uri


def pages(raw, pending):
    yield from openai(raw)
    yield from anthropic(raw, pending)
    yield from google(raw)


def unshown(raw):
    """Claude's searches in its own count, less those whose result is there. The count
    leaves out the ones that failed."""
    tools = (raw.get("usage") or {}).get("server_tool_use") or {}
    return (tools.get("web_search_requests") or 0) - sum(
        b.get("type") == "web_search_tool_result" and isinstance(b.get("content"), list)
        for b in raw.get("content") or []
    )


def mark(record):
    found = {}
    pending = set()
    unknown = False
    missing = 0
    for call in record["calls"]:
        if "raw" not in call:
            # Nobody knows what the model read before the connection broke.
            unknown |= call.get("error", "unknown") == "unknown"
            continue
        try:
            for url in pages(call["raw"], pending):
                match = ours(
                    "https://" + url if isinstance(url, RedirectTitle) else url
                )
                if match:
                    found[url] = None
                unknown |= match is None
            # A result can come one reply after its search, but not before it.
            missing = max(missing, 0) + unshown(call["raw"])
        except (AttributeError, KeyError, TypeError):
            unknown = True
    unknown |= bool(pending) or missing > 0
    label = "ours" if found else "unknown" if unknown else "none"
    return dict(mark=label, pages=list(found))
