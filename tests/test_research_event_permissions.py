from __future__ import annotations

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from backend.routers import research_events


class FakeRepository:
    def __init__(self, scope: str):
        self.scope = scope

    def get_evidence(self, evidence_id: int):
        return {"id": evidence_id, "authorization_scope": self.scope, "title": "证据"}


def _request(username: str) -> Request:
    request = Request({"type": "http", "method": "GET", "path": "/", "headers": []})
    request.state.username = username
    return request


def test_anonymous_can_read_public_evidence(monkeypatch):
    monkeypatch.setattr(research_events, "_repository", lambda: FakeRepository("public"))
    assert research_events.get_evidence(_request("anonymous"), 1)["data"]["id"] == 1


def test_anonymous_cannot_read_internal_evidence(monkeypatch):
    monkeypatch.setattr(research_events, "_repository", lambda: FakeRepository("internal"))
    with pytest.raises(HTTPException) as exc:
        research_events.get_evidence(_request("anonymous"), 1)
    assert exc.value.status_code == 403


def test_authenticated_user_can_read_internal_evidence(monkeypatch):
    monkeypatch.setattr(research_events, "_repository", lambda: FakeRepository("internal"))
    assert research_events.get_evidence(_request("alice"), 1)["data"]["id"] == 1
