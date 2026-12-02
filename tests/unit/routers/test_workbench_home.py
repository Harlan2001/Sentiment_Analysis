"""账号级首页布局路由的认证、配置校验与响应契约测试。"""

from __future__ import annotations

from copy import deepcopy
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.config.config import API_PREFIX
from backend.repositories.workbench_home_repository import HomeLayoutConflictError
from backend.routers import workbench_home

PATH = f"{API_PREFIX}/workbench/home/layout"
CARD_IDS = [
    "market_snapshot",
    "top_news",
    "research_rankings",
    "forecast_summary",
    "watchlist",
    "portfolio",
    "tasks",
]
DESKTOP_WIDTHS = {
    "market_snapshot": (6, 12),
    "top_news": (4, 12),
    "research_rankings": (4, 12),
    "forecast_summary": (4, 12),
    "watchlist": (3, 12),
    "portfolio": (3, 12),
    "tasks": (3, 12),
}
HEIGHTS = {
    "market_snapshot": (3, 6),
    "top_news": (4, 10),
    "research_rankings": (4, 10),
    "forecast_summary": (3, 8),
    "watchlist": (3, 8),
    "portfolio": (3, 8),
    "tasks": (3, 8),
}


def _item(card_id: str = "market_snapshot", breakpoint: str = "desktop", **changes):
    widths = DESKTOP_WIDTHS if breakpoint == "desktop" else {key: (2, 4) for key in CARD_IDS}
    values = {
        "id": card_id,
        "x": 0,
        "y": 0,
        "w": widths[card_id][0],
        "h": HEIGHTS[card_id][0],
    }
    values.update(changes)
    return values


def _config(desktop_items=None, mobile_items=None):
    if desktop_items is None:
        desktop_items = [_item()]
    if mobile_items is None:
        mobile_items = [_item(breakpoint="mobile")]
    return {
        "schema_version": 1,
        "layouts": {
            "desktop": {"items": desktop_items},
            "mobile": {"items": mobile_items},
        },
    }


def _full_config():
    desktop_items = []
    mobile_items = []
    desktop_y = 0
    mobile_y = 0
    for card_id in CARD_IDS:
        desktop = _item(card_id, y=desktop_y)
        mobile = _item(card_id, "mobile", y=mobile_y)
        desktop_items.append(desktop)
        mobile_items.append(mobile)
        desktop_y += desktop["h"]
        mobile_y += mobile["h"]
    return _config(desktop_items, mobile_items)


def _body(config=None, expected_revision=0):
    return {
        "expected_revision": expected_revision,
        "config": deepcopy(config if config is not None else _config()),
    }


@pytest.fixture
def repo():
    repository = MagicMock()
    repository.get.return_value = None
    repository.save.return_value = {
        "config": _config(),
        "revision": 1,
        "updated_at": "2026-12-01T10:00:00.000000",
    }
    return repository


@pytest.fixture
def client(repo, monkeypatch):
    app = FastAPI()

    @app.middleware("http")
    async def test_identity(request, call_next):
        request.state.username = request.headers.get("X-Test-User", "alice")
        request.state.role = request.headers.get("X-Test-Role", "member")
        return await call_next(request)

    app.include_router(workbench_home.router)
    monkeypatch.setattr(workbench_home, "_repository", lambda: repo)
    return TestClient(app)


def test_get_uninitialized_returns_null_config_without_writing(client, repo):
    response = client.get(PATH)

    assert response.status_code == 200
    assert response.json() == {
        "data": {"config": None, "revision": 0, "updated_at": None}
    }
    repo.get.assert_called_once_with("alice")
    repo.save.assert_not_called()


def test_get_existing_layout_uses_request_identity(client, repo):
    expected = {
        "config": _full_config(),
        "revision": 7,
        "updated_at": "2026-12-01T10:00:00.000000",
    }
    repo.get.return_value = expected

    response = client.get(PATH, headers={"X-Test-User": "bob"})

    assert response.status_code == 200
    assert response.json() == {"data": expected}
    repo.get.assert_called_once_with("bob")


@pytest.mark.parametrize(
    ("method", "username", "role"),
    [
        ("GET", "anonymous", "visitor"),
        ("GET", "alice", "visitor"),
        ("PUT", "anonymous", "visitor"),
        ("PUT", "alice", "visitor"),
    ],
)
def test_anonymous_and_visitor_are_explicitly_rejected(
    client, repo, method, username, role
):
    response = client.request(
        method,
        PATH,
        json={} if method == "PUT" else None,
        headers={"X-Test-User": username, "X-Test-Role": role},
    )

    assert response.status_code == 401
    repo.get.assert_not_called()
    repo.save.assert_not_called()


def test_auth_disabled_admin_identity_can_read_and_write(client, repo):
    headers = {"X-Test-User": "admin", "X-Test-Role": "admin"}
    empty = _config([], [])
    repo.save.return_value = {
        "config": empty,
        "revision": 1,
        "updated_at": "2026-12-01T10:00:00.000000",
    }

    assert client.get(PATH, headers=headers).status_code == 200
    response = client.put(PATH, headers=headers, json=_body(empty))

    assert response.status_code == 200
    assert response.json()["data"]["config"] == empty
    repo.save.assert_called_once_with("admin", expected_revision=0, config=empty)


def test_put_returns_saved_config_and_increments_revision(client, repo):
    config = _full_config()
    repo.save.return_value = {
        "config": config,
        "revision": 8,
        "updated_at": "2026-12-01T11:22:33.123456",
    }

    response = client.put(PATH, json=_body(config, expected_revision=7))

    assert response.status_code == 200
    assert response.json() == {"data": repo.save.return_value}
    repo.save.assert_called_once_with("alice", expected_revision=7, config=config)


def test_repository_conflict_maps_to_409(client, repo):
    repo.save.side_effect = HomeLayoutConflictError("首页布局版本已变化，请刷新后重试")

    response = client.put(PATH, json=_body(expected_revision=2))

    assert response.status_code == 409
    assert "版本已变化" in response.json()["detail"]


@pytest.mark.parametrize(
    "location",
    ["body", "config", "layouts", "desktop", "mobile", "item"],
)
def test_extra_fields_are_forbidden_at_every_level(client, repo, location):
    body = _body()
    targets = {
        "body": body,
        "config": body["config"],
        "layouts": body["config"]["layouts"],
        "desktop": body["config"]["layouts"]["desktop"],
        "mobile": body["config"]["layouts"]["mobile"],
        "item": body["config"]["layouts"]["desktop"]["items"][0],
    }
    targets[location]["owner_username" if location == "body" else "extra"] = "rejected"

    response = client.put(PATH, json=body)

    assert response.status_code == 422
    repo.save.assert_not_called()


@pytest.mark.parametrize("value", [True, 1.0, "1", -1])
def test_expected_revision_is_strict_nonnegative_integer(client, repo, value):
    body = _body()
    body["expected_revision"] = value

    response = client.put(PATH, json=body)

    assert response.status_code == 422
    repo.save.assert_not_called()


@pytest.mark.parametrize("field", ["x", "y", "w", "h"])
@pytest.mark.parametrize("value", [True, 1.0, "1"])
def test_item_coordinates_are_strict_integers(client, repo, field, value):
    body = _body()
    body["config"]["layouts"]["desktop"]["items"][0][field] = value

    response = client.put(PATH, json=body)

    assert response.status_code == 422
    repo.save.assert_not_called()


@pytest.mark.parametrize("version", [0, 2, "1", True])
def test_only_schema_version_one_is_accepted(client, repo, version):
    body = _body()
    body["config"]["schema_version"] = version

    response = client.put(PATH, json=body)

    assert response.status_code == 422
    repo.save.assert_not_called()


def test_card_id_whitelist_is_exact(client, repo):
    body = _config()
    body["layouts"]["desktop"]["items"][0]["id"] = "unknown_card"
    body["layouts"]["mobile"]["items"][0]["id"] = "unknown_card"

    response = client.put(PATH, json=_body(body))

    assert response.status_code == 422
    repo.save.assert_not_called()


def test_duplicate_id_within_one_breakpoint_is_rejected(client, repo):
    config = _config(
        desktop_items=[_item(), _item(y=10)],
        mobile_items=[_item(breakpoint="mobile")],
    )

    response = client.put(PATH, json=_body(config))

    assert response.status_code == 422
    assert "重复" in response.text
    repo.save.assert_not_called()


def test_breakpoints_must_have_identical_id_sets(client, repo):
    config = _config(
        desktop_items=[_item()],
        mobile_items=[_item("top_news", "mobile")],
    )

    response = client.put(PATH, json=_body(config))

    assert response.status_code == 422
    assert "相同的卡片 ID 集合" in response.text
    repo.save.assert_not_called()


def test_empty_layouts_and_full_seven_card_layouts_are_allowed(client, repo):
    for config in (_config([], []), _full_config()):
        response = client.put(PATH, json=_body(config))
        assert response.status_code == 200, response.text

    assert repo.save.call_count == 2


def test_more_than_seven_items_in_a_breakpoint_are_rejected(client, repo):
    config = _full_config()
    config["layouts"]["desktop"]["items"].append(_item(y=100))

    response = client.put(PATH, json=_body(config))

    assert response.status_code == 422
    repo.save.assert_not_called()


@pytest.mark.parametrize("breakpoint", ["desktop", "mobile"])
@pytest.mark.parametrize("card_id", CARD_IDS)
def test_every_card_enforces_and_accepts_its_min_max_dimensions(
    client, repo, breakpoint, card_id
):
    min_width, max_width = (
        DESKTOP_WIDTHS[card_id] if breakpoint == "desktop" else (2, 4)
    )
    min_height, max_height = HEIGHTS[card_id]

    for width, height in ((min_width, min_height), (max_width, max_height)):
        config = _config()
        config["layouts"][breakpoint]["items"] = [
            _item(card_id, breakpoint, w=width, h=height)
        ]
        if breakpoint == "desktop":
            config["layouts"]["mobile"]["items"] = [_item(card_id, "mobile")]
        else:
            config["layouts"]["desktop"]["items"] = [_item(card_id)]
        response = client.put(PATH, json=_body(config))
        assert response.status_code == 200, (breakpoint, card_id, width, height, response.text)

    for field, value in (
        ("w", min_width - 1),
        ("w", max_width + 1),
        ("h", min_height - 1),
        ("h", max_height + 1),
    ):
        config = _config()
        config["layouts"][breakpoint]["items"] = [_item(card_id, breakpoint, **{field: value})]
        if breakpoint == "desktop":
            config["layouts"]["mobile"]["items"] = [_item(card_id, "mobile")]
        else:
            config["layouts"]["desktop"]["items"] = [_item(card_id)]
        response = client.put(PATH, json=_body(config))
        assert response.status_code == 422, (breakpoint, card_id, field, value, response.text)


@pytest.mark.parametrize(
    ("breakpoint", "changes"),
    [
        ("desktop", {"x": -1}),
        ("mobile", {"y": -1}),
        ("desktop", {"x": 7}),
        ("mobile", {"x": 3}),
        ("desktop", {"y": 1001}),
        ("mobile", {"y": 998, "h": 3}),
    ],
)
def test_grid_and_vertical_bounds_are_enforced(client, repo, breakpoint, changes):
    config = _config()
    config["layouts"][breakpoint]["items"] = [_item(breakpoint=breakpoint, **changes)]

    response = client.put(PATH, json=_body(config))

    assert response.status_code == 422
    repo.save.assert_not_called()


def test_y_plus_h_equal_to_1000_is_allowed(client, repo):
    config = _config()
    config["layouts"]["desktop"]["items"] = [_item(y=997, h=3)]

    response = client.put(PATH, json=_body(config))

    assert response.status_code == 200


def _two_cards(breakpoint: str):
    if breakpoint == "desktop":
        return [_item(), _item("top_news", x=6)]
    return [
        _item(breakpoint="mobile"),
        _item("top_news", "mobile", x=2),
    ]


@pytest.mark.parametrize("breakpoint", ["desktop", "mobile"])
def test_touching_rectangles_are_allowed_but_overlap_is_rejected(client, repo, breakpoint):
    other = "mobile" if breakpoint == "desktop" else "desktop"
    config = _config()
    config["layouts"][breakpoint]["items"] = _two_cards(breakpoint)
    config["layouts"][other]["items"] = _two_cards(other)

    touching = client.put(PATH, json=_body(config))
    assert touching.status_code == 200, touching.text

    config["layouts"][breakpoint]["items"][1].update({"x": 0, "y": 1})
    overlapping = client.put(PATH, json=_body(config))

    assert overlapping.status_code == 422
    assert "重叠" in overlapping.text
    assert repo.save.call_count == 1
