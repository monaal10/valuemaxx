"""What the gateway is allowed to write down about a request.

Google's Gemini endpoint takes the API key as a query parameter — `?key=<secret>`
-- rather than a header. Every such call passes through this proxy with a
customer's provider credential sitting in the URL, and uvicorn's access log
writes the full request line, query string included, to stdout. On a hosted
deployment that is shipped to log storage and retained.

So onboarding to a cost tool would hand the customer's provider key to a third
party's logs. Found by an agent integrating a real Gemini codebase, not by
reading this file.
"""

from __future__ import annotations

import logging

from valuemaxx.gateway.access_log import redact_secrets_in_access_log

SECRET = "AIzaSyD-fake-gemini-key-000000000000000"


def _access_record(path: str) -> logging.LogRecord:
    """The shape uvicorn's access logger actually emits."""
    record = logging.LogRecord(
        name="uvicorn.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='%s - "%s %s HTTP/%s" %d',
        args=("1.2.3.4:5678", "POST", path, "1.1", 200),
        exc_info=None,
    )
    return record


def test_a_provider_key_in_the_query_string_never_reaches_the_log() -> None:
    record = _access_record(f"/gemini/v1beta/models/gemini-3.5-flash:generateContent?key={SECRET}")

    assert redact_secrets_in_access_log(record) is True
    assert SECRET not in str(record.args)
    assert SECRET not in record.getMessage()


def test_the_path_itself_survives_so_the_log_is_still_useful() -> None:
    """Redaction must not cost us the ability to see what was called."""
    record = _access_record(f"/gemini/v1beta/models/gemini-3.5-flash:generateContent?key={SECRET}")
    redact_secrets_in_access_log(record)

    assert "/gemini/v1beta/models/gemini-3.5-flash:generateContent" in record.getMessage()
    assert "key=" in record.getMessage()


def test_every_known_spelling_of_a_credential_parameter_goes() -> None:
    for param in ("key", "api_key", "apikey", "access_token", "token"):
        record = _access_record(f"/x?{param}={SECRET}")
        redact_secrets_in_access_log(record)

        assert SECRET not in record.getMessage(), param


def test_a_request_with_no_query_is_left_exactly_as_it_was() -> None:
    record = _access_record("/openai/v1/chat/completions")
    redact_secrets_in_access_log(record)

    assert "/openai/v1/chat/completions" in record.getMessage()


def test_an_innocent_query_parameter_is_kept_readable() -> None:
    """Over-redacting would blind us to the contract options we forward."""
    record = _access_record("/gemini/v1beta/models/x:streamGenerateContent?alt=sse")
    redact_secrets_in_access_log(record)

    assert "alt=sse" in record.getMessage()


# ---- the filter has to actually be installed ----------------------------------------
#
# A redactor that nothing calls is the same as no redactor. This repo has shipped
# that exact bug before (a resolver reachable only from its own tests), so the
# wiring gets its own test rather than being assumed.


def test_serving_the_gateway_installs_the_redaction_filter() -> None:
    from valuemaxx.gateway.__main__ import install_access_log_redaction

    access = logging.getLogger("uvicorn.access")
    before = list(access.filters)
    try:
        access.filters = []
        install_access_log_redaction()

        assert redact_secrets_in_access_log in access.filters
    finally:
        access.filters = before
