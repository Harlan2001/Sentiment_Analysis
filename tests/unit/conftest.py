"""Unit tests never persist provider usage; DB behavior is covered in integration tests."""

import pytest


@pytest.fixture(autouse=True)
def isolated_usage_sink(monkeypatch):
    from backend.common import llm_logger, usage_audit

    monkeypatch.setattr(llm_logger, "_table_checked", True)
    monkeypatch.setattr(llm_logger, "execute_update", lambda *args, **kwargs: 1)
    monkeypatch.setattr(usage_audit, "audit_column_available", lambda: True)
