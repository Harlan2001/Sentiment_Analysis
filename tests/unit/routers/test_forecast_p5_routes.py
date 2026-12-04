from backend.routers import forecast


class FakeEngineeringService:
    def capabilities(self, **filters):
        return {"filters": filters, "targets": [{"target_key": "t1"}]}

    def capability_view(self, target_key):
        if target_key == "missing":
            raise ValueError("未登记")
        return {"target": {"target_key": target_key}, "result_state": "insufficient_evidence"}

    def dataset_preview(self, target_key, *, limit):
        return {"target_key": target_key, "limit": limit, "result_state": "insufficient_evidence"}


def test_capability_and_preview_routes_are_read_only_views(monkeypatch):
    monkeypatch.setattr(forecast, "_engineering_service", lambda: FakeEngineeringService())

    capabilities = forecast.get_forecast_capabilities(
        asset_scope="us_treasury",
        instrument_id="UST_10Y",
    )
    detail = forecast.get_forecast_capability("t1")
    preview = forecast.get_forecast_dataset_preview(target_key="t1", limit=120)

    assert capabilities["data"]["filters"]["asset_scope"] == "us_treasury"
    assert detail["data"]["result_state"] == "insufficient_evidence"
    assert preview["data"]["limit"] == 120


class FakeHistoryRepository:
    @classmethod
    def from_environment(cls):
        return cls()

    def list_runs(self, **filters):
        return [], False


def test_history_route_distinguishes_missing_schema_from_no_predictions(monkeypatch):
    monkeypatch.setattr(forecast, "ResearchForecastRepository", FakeHistoryRepository)

    response = forecast.get_research_forecast_history(
        asset_scope=None,
        target_key=None,
        limit=100,
    )

    assert response["data"]["items"] == []
    assert response["data"]["schema_available"] is False
    assert "尚未部署" in response["data"]["limitations"][0]
