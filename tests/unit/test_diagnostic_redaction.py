import logging

import pytest

from backend.common.redaction import REDACTED, RedactingFormatter, redact_for_log, redact_text


@pytest.mark.parametrize(
    "message",
    [
        "Authorization: Bearer sentinel-value",
        "X-API-Key=sentinel-value",
        "client-secret=sentinel-value",
        'Authorization: Digest username="alice", response="sentinel-value"',
        "Cookie: name=visible; session=sentinel-value",
        "prompt=First public sentence\nConfidential business sentinel-value",
        "mysql://alice:sentinel-value@localhost/db",
        "password=sentinel-value&ok=1",
        '{"positions": [{"nested": ["sentinel-value"]}], "status": "failed"}',
        "prompt={'nested': ['sentinel-value']} status=failed",
    ],
)
def test_sensitive_text_is_redacted(message):
    assert "sentinel-value" not in redact_text(message)
    assert REDACTED in redact_text(message)


def test_structured_redaction_preserves_metrics_and_input():
    payload = {
        "messages": ["sentinel-value"],
        "tokens": 42,
        "nested": {"api-key": "sentinel-value"},
    }
    result = redact_for_log(payload)
    assert result == {"messages": REDACTED, "tokens": 42, "nested": {"api-key": REDACTED}}
    assert payload["messages"] == ["sentinel-value"]


@pytest.mark.parametrize("args", [("sentinel-value",), {"credential": "sentinel-value"}])
def test_formatter_preserves_placeholders_without_mutating_record(args):
    msg = "token=%s" if isinstance(args, tuple) else "token=%(credential)s"
    record = logging.LogRecord(
        "test", logging.ERROR, __file__, 1, msg, args if isinstance(args, tuple) else (args,), None
    )
    assert "sentinel-value" not in RedactingFormatter("%(message)s").format(record)
    assert record.msg == msg
    assert "sentinel-value" in record.getMessage()


def test_environment_secret_and_traceback_are_redacted(monkeypatch):
    monkeypatch.setenv("T13_API_KEY", "sentinel-value")
    try:
        raise ValueError("request failed sentinel-value")
    except ValueError:
        import sys

        record = logging.LogRecord("test", 40, __file__, 1, "failed", (), sys.exc_info())
    result = RedactingFormatter().format(record)
    assert "sentinel-value" not in result
    assert "ValueError" in result


def test_basic_auth_is_redacted_without_relying_on_environment_secrets():
    import base64

    encoded = base64.b64encode(b"alice:sentinel-value").decode()
    assert encoded not in redact_text("Authorization: Basic " + encoded)
