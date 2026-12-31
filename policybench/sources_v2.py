"""Find our pages in the sources a provider disclosed."""

from urllib.parse import unquote, urlsplit

LABELS = ("policyengine", "policy-engine", "policybench")
OWNERS = {"policyengine", "theaxiomfoundation"}
SITES = {"github.com", "raw.githubusercontent.com", "huggingface.co"}


def ours(url):
    if not isinstance(url, str) or any(c.isspace() for c in url):
        return None
    try:
        page = urlsplit(url)
        host = (page.hostname or "").lower().rstrip(".").removeprefix("www.")
        if page.scheme not in ("http", "https") or not host or page.port == 0:
            return None
    except ValueError:
        return None
    if host == "axiom.org" or host.endswith(".axiom.org"):
        return True
    if any(word in host for word in LABELS):
        return True
    parts = unquote(page.path).lower().split("/")[1:] + ["", ""]
    if host == "api.github.com":
        if parts.pop(0) != "repos":
            return False
    elif host == "pypi.org":
        if parts[0] != "project":
            return False
    elif host not in SITES:
        return False
    return (
        parts[0] in OWNERS
        or parts[1] == "policybench"
        or parts[1].startswith("policyengine")
    )


class RedirectTitle(str):
    """A domain disclosed in place of the destination URL."""


def pages(raw, pending):
    for item in raw.get("output") or []:
        if item.get("type") == "web_search_call":
            action = item.get("action") or {}
            if action.get("type") == "search":
                sources = action.get("sources")
                if not isinstance(sources, list):
                    yield None
                    continue
                for source in sources:
                    yield source.get("url") if isinstance(source, dict) else None
            else:
                yield action.get("url")
        else:
            for part in item.get("content") or []:
                for note in part.get("annotations") or []:
                    if note["type"] == "url_citation":
                        yield note.get("url")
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
    for candidate in raw.get("candidates") or []:
        meta = candidate.get("groundingMetadata") or {}
        parts = (candidate.get("content") or {}).get("parts") or []
        if meta.get("webSearchQueries") or any(
            (p.get("toolCall") or {}).get("toolType") == "GOOGLE_SEARCH_WEB"
            for p in parts
        ):
            yield None
        for chunk in meta.get("groundingChunks") or []:
            if web := chunk.get("web"):
                yield None  # Google only lists pages that supported the reply.
                uri = web.get("uri")
                try:
                    host = urlsplit(uri).hostname if isinstance(uri, str) else None
                except ValueError:
                    host = None
                if host == "vertexaisearch.cloud.google.com":
                    title = web.get("title")
                    yield RedirectTitle(title) if isinstance(title, str) else None
                else:
                    yield uri


def mark(record):
    found = {}
    pending = set()
    unknown = False
    for call in record["calls"]:
        raw = call.get("raw", {})
        if not isinstance(raw, dict):
            unknown = True
            continue
        for url in pages(raw, pending):
            match = ours("https://" + url if isinstance(url, RedirectTitle) else url)
            if match:
                found[url] = None
            unknown |= match is None
    label = "ours" if found else "unknown" if unknown or pending else "none"
    return dict(mark=label, pages=list(found))
