"""Synthetic credentials in diagnostics and provenance."""

import string

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench.redaction import redact


@pytest.mark.parametrize(
    "prefix",
    ["sk-", "sk-proj-", "sk-ant-api03-", "sk-or-v1-", "xai-", "hf_", "AIza"],
)
@given(st.text(string.ascii_letters + string.digits + "_-", min_size=16, max_size=100))
def test_provider_keys_never_survive_redaction(prefix, suffix):
    secret = prefix + suffix
    result = redact(f"Bad key '{secret}' (401), retry with {secret}")
    assert secret not in result
    assert suffix not in result
    assert result == "Bad key '[REDACTED]' (401), retry with [REDACTED]"


@given(st.text(string.ascii_letters + string.digits + "-._~+/", min_size=12))
def test_bearer_credentials_never_survive_redaction(token):
    result = redact(f"Authorization: bEaReR {token}==, timed out")
    assert token not in result
    assert result == "Authorization: bEaReR [REDACTED], timed out"


@given(st.text(string.ascii_letters + string.digits + "-._~%+:=", min_size=12))
def test_url_credentials_never_survive_redaction(password):
    url = f"git+https://operator:{password}@host.test:443/repo@main?ref=abc"
    result = redact(url)
    assert password not in result
    assert result == "git+https://[REDACTED]@host.test:443/repo@main?ref=abc"
    assert redact(result) == result


@pytest.mark.parametrize(
    "text",
    [
        "API_KEY=sample-private-value",
        "X-Api-Key: sample-private-value",
        "'access_token': 'sample-private-value'",
        "https://sample-private-value@host.test/path",
        "https://host.test/path?key=sample-private-value&v=3",
        "https://host.test/path?X-Amz-Signature=sample-private-value",
        "eyJhbGciOiJub25lIn0.eyJzdWIiOiIxIn0.sample-private-value",
        "-----BEGIN PRIVATE KEY-----\nsample-private-value\n-----END PRIVATE KEY-----",
    ],
)
def test_other_credential_forms(text):
    result = redact(text)
    assert "sample-private-value" not in result
    assert "[REDACTED]" in result
    assert redact(result) == result


def test_ordinary_diagnostics_and_identifiers_are_unchanged():
    text = (
        "RateLimitError: insufficient_quota, check API key. max_tokens=4096 "
        "https://example.org/policy@v2?year=2026#section-2 "
        "file:///tmp/pkg 0123456789abcdef0123456789abcdef"
    )
    assert redact(text) == text
