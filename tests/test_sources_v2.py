import pytest

from policybench.sources_v2 import mark

OUR = "https://policybench.org"
OTHER = "https://notpolicyengine.org"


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
        "https://github.com/policyengine2/policybench2",
        "https://api.github.com/x/policyengine/a",
        "https://policyengine.org.example.com",
    ):
        sources = [dict(type="url", url=url)]
        assert check(search(type="search", sources=sources))["mark"] == "none"
    assert check(search(type="search"))["mark"] == "unknown"
    assert check(search(type="find_in_page", url="https://["))["mark"] == "unknown"
    part = dict(annotations=[dict(type="url_citation", url=OUR)])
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


def test_google():
    part = dict(toolCall=dict(toolType="GOOGLE_SEARCH_WEB"))
    candidate = dict(content=dict(parts=[part]))
    assert check(dict(candidates=[candidate]))["mark"] == "unknown"
    assert check(dict(candidates=[{}]))["mark"] == "none"
    for title, expected in [("axiom.org", "ours"), ("uefa.com", "unknown")]:
        chunk = dict(web=dict(title=title, uri="https://redirect.example"))
        meta = dict(webSearchQueries=["q"], groundingChunks=[chunk])
        raw = dict(candidates=[dict(groundingMetadata=meta)])
        assert check(raw)["mark"] == expected
