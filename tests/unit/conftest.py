"""单元测试拦截用量写入，真实数据库行为由集成测试覆盖。"""

import pytest


@pytest.fixture(autouse=True)
def isolated_usage_sink(monkeypatch):
    from backend.common import llm_logger, usage_audit

    monkeypatch.setattr(llm_logger, "execute_update", lambda *args, **kwargs: 1)
    monkeypatch.setattr(usage_audit, "audit_column_available", lambda: True)
