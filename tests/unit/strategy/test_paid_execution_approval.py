from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from backend.integrations.dream import service
from backend.repositories.strategy_research_repository import StrategyResearchRepository
from backend.routers import ai_strategy_generation as router
from backend.strategy.paid_execution import (
    PaidExecutionNotAuthorized,
    require_paid_execution_approval,
)
from tests.strategy_fixtures import development_strategy_case


@pytest.mark.parametrize("switch,reference", [("false", "approved-ref"), ("true", "")])
def test_general_flag_or_ordinary_confirmation_is_not_a_separate_paid_approval(
    monkeypatch, switch, reference
):
    monkeypatch.setenv("P8_DREAM_STRATEGY_APPROVED", switch)
    monkeypatch.setenv("P7_PAID_EXECUTION_APPROVAL_REFERENCE", reference)
    with pytest.raises(PaidExecutionNotAuthorized):
        require_paid_execution_approval()


def test_recorded_approval_check_does_not_itself_call_a_service(monkeypatch):
    monkeypatch.setenv("P8_DREAM_STRATEGY_APPROVED", "true")
    monkeypatch.setenv("P7_PAID_EXECUTION_APPROVAL_REFERENCE", "unit-mocked-approval-only")
    assert require_paid_execution_approval() is None


def test_both_dream_entrypoints_stop_before_credentials_protocol_or_network(monkeypatch):
    monkeypatch.setenv("P8_DREAM_STRATEGY_APPROVED", "false")
    monkeypatch.delenv("P7_PAID_EXECUTION_APPROVAL_REFERENCE", raising=False)
    protocol, portal = MagicMock(), MagicMock()
    monkeypatch.setattr(service, "prepare_protobuf_modules", protocol)
    monkeypatch.setattr(service, "_load_portal_connection", portal)
    with pytest.raises(PaidExecutionNotAuthorized):
        service.generate_strategy("development_test")
    with pytest.raises(PaidExecutionNotAuthorized):
        service.run_template_backtest(code="self.Buy('T2703', 1)")
    protocol.assert_not_called()
    portal.assert_not_called()


@pytest.mark.asyncio
async def test_confirm_does_not_claim_a_task_or_write_without_paid_authorization(monkeypatch):
    monkeypatch.setenv("P8_DREAM_STRATEGY_APPROVED", "false")
    monkeypatch.delenv("P7_PAID_EXECUTION_APPROVAL_REFERENCE", raising=False)
    monkeypatch.setattr(router, "AUTH_ENABLED", False)
    repo = MagicMock()
    repo.get_prompt_draft.return_value = {"status": "pending_confirmation"}
    monkeypatch.setattr(router, "_history_repository", lambda: repo)
    active = dict(router._active_generation_owners)
    with pytest.raises(HTTPException) as error:
        await router.confirm_prompt_draft(
            SimpleNamespace(state=SimpleNamespace()),
            1,
            1,
            router.PromptDraftConfirmRequest(edited_prompt="development_test"),
        )
    assert error.value.status_code == 403
    repo.confirm_prompt_draft.assert_not_called()
    assert dict(router._active_generation_owners) == active


def test_development_fixture_rejected_by_actual_session_target_before_insert(monkeypatch):
    repo, cursor, conn = StrategyResearchRepository(), MagicMock(), MagicMock()
    cursor.fetchone.return_value = {"database_name": "Sentiment_analysis"}
    conn.cursor.return_value.__enter__.return_value = cursor

    @contextmanager
    def connection():
        yield conn

    monkeypatch.setattr(repo, "_connection", connection)
    with pytest.raises(ValueError, match="_test"):
        repo.create_requirement("development_test", development_strategy_case()[0])
    assert [call.args[0] for call in cursor.execute.call_args_list] == [
        "SELECT DATABASE() AS database_name"
    ]
