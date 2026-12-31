import pytest

from policybench.sources_v2 import mark

OUR = "https://policybench.org"
OTHER = "https://example.org"


def check(*raw):
    return mark(dict(calls=[dict(raw=r) for r in raw]))


def search(**action):
    return dict(output=[dict(type="web_search_call", action=action)])


@pytest.mark.parametrize(
    "site",
    [
        "WWW.Us.PolicyEngine.Org.:443",
        "policyengine.github.io",
        "foo.axiom.org",
        "github.com/TheAxiomFoundation/a",
        "raw.githubusercontent.com/FORK/PolicyBench/main",
        "api.github.com/repos/PolicyEngine/a",
        "huggingface.co/x/PolicyEngine-us",
        "huggingface.co/datasets/someone/policybench",
        "huggingface.co/spaces/TheAxiomFoundation/rules",
        "web.archive.org/web/2026/https://policyengine.org/us",
        "cdn.jsdelivr.net/gh/PolicyEngine/a",
        "axiom-foundation.org",
        "pypi.org/project/POLICYBENCH/",
        "pypi.org/project/policyengine-us",
    ],
)
def test_first_reply(site):
    url = "https://" + site
    found = check(search(type="open_page", url=url), search(type="search"))
    assert found == dict(mark="ours", pages=[url])


def test_openai():
    for url in (
        OTHER,
        "https://axiom.org.example.com",
        "https://taxiom.org",
        "https://github.com/axiom/policy",
    ):
        sources = [dict(type="url", url=url)]
        assert check(search(type="search", sources=sources))["mark"] == "none"
    assert check(search(type="search"))["mark"] == "unknown"
    assert check(search(type="find_in_page", url="https://["))["mark"] == "unknown"
    part = dict(annotations=[dict(type="url_citation", url=OUR)])
    assert check(dict(output=[dict(type="message", content=[part])]))["mark"] == "ours"


@pytest.mark.parametrize(
    "raw",
    [
        dict(output=["x"]),
        dict(output=[dict(type="message", content=[dict(annotations=["x"])])]),
        dict(content=[dict(type="web_search_tool_result", content=["x"])]),
        dict(candidates=["x"]),
        "x",
    ],
)
def test_a_reply_that_cannot_be_read(raw):
    assert check(raw)["mark"] == "unknown"
    assert check(raw, search(type="open_page", url=OUR))["mark"] == "ours"


def test_calls_without_a_reply():
    def found(**call):
        return mark(dict(calls=[call]))["mark"]

    assert found(error="unknown") == found() == "unknown"
    assert found(error="HTTP 429") == "none"


def test_a_note_without_a_kind():
    part = dict(annotations=[dict(url=OUR)])
    assert check(dict(output=[dict(type="message", content=[part])]))["mark"] == "ours"


def test_anthropic():
    def result(content):
        block = dict(type="web_search_tool_result", content=content)
        return check(dict(content=[block]))["mark"]

    assert result(dict(type="web_search_tool_result_error")) == "none"
    for url, expected in [(OUR, "ours"), (OTHER, "none"), ("?", "unknown")]:
        assert result([dict(type="web_search_result", url=url)]) == expected
    block = dict(type="text", citations=[dict(url=OUR)])
    assert check(dict(content=[block]))["mark"] == "ours"


def test_a_search_whose_pages_dont_show():
    def reply(told, *results):
        blocks = [dict(type="web_search_tool_result", content=r) for r in results]
        usage = dict(server_tool_use=dict(web_search_requests=told))
        return dict(content=blocks, usage=usage)

    page, error = [dict(url=OTHER)], dict(error_code="unavailable")
    assert check(reply(1))["mark"] == "unknown"
    assert check(reply(1, page))["mark"] == "none"
    assert check(reply(1, []))["mark"] == "none"
    assert check(reply(1, error))["mark"] == "unknown"
    assert check(reply(0, error))["mark"] == "none"
    # The result can come one reply later, and not before.
    assert check(reply(1), reply(0, page))["mark"] == "none"
    assert check(reply(0, page), reply(1))["mark"] == "unknown"
    assert check(reply(1, [dict(url=OUR)]), reply(1))["mark"] == "ours"


def test_google():
    for part in (dict(toolCall={}), dict(toolResponse={})):
        candidate = dict(content=dict(parts=[part]))
        assert check(dict(candidates=[candidate]))["mark"] == "unknown"
    assert check(dict(candidates=[{}]))["mark"] == "none"
    for title, expected in [("axiom.org", "ours"), ("uefa.com", "unknown")]:
        uri = "https://vertexaisearch.cloud.google.com/redirect"
        chunk = dict(web=dict(title=title, uri=uri))
        meta = dict(webSearchQueries=["q"], groundingChunks=[chunk])
        raw = dict(candidates=[dict(groundingMetadata=meta)])
        assert check(raw)["mark"] == expected


@pytest.mark.parametrize(
    "host",
    [
        "policyengine.uk",
        "preview-policy-engine.vercel.app",
        "my-policybench.github.io",
        "policyengine-test.hf.space",
        "app-policyengine.modal.run",
        "notpolicyengine.org",
        "policyengine.org.example.com",
    ],
)
def test_host_labels(host):
    assert check(search(type="open_page", url="https://" + host))["mark"] == "ours"


def test_google_destination():
    def result(title, uri):
        meta = dict(groundingChunks=[dict(web=dict(title=title, uri=uri))])
        return check(dict(candidates=[dict(groundingMetadata=meta)]))

    redirect = "https://vertexaisearch.cloud.google.com/link"
    assert result("policyengine.org", redirect)["pages"] == ["policyengine.org"]
    assert result("policyengine.org", OTHER)["mark"] == "unknown"
    assert result("Calculator", OUR)["pages"] == [OUR]


def test_only_bare_domains():
    uri = "https://vertexaisearch.cloud.google.com/link"
    for title in ("another.org/policyengine", "policyengine", "policyengine.org:80"):
        chunk = dict(web=dict(title=title, uri=uri))
        meta = dict(groundingChunks=[chunk])
        raw = dict(candidates=[dict(groundingMetadata=meta)])
        assert check(raw)["mark"] == "unknown"
    note = dict(type="file_citation", url=OUR)
    message = dict(type="message", content=[dict(annotations=[note])])
    assert check(dict(output=[message]))["mark"] == "none"
    del note["type"]
    assert check(dict(output=[message]))["mark"] == "ours"
