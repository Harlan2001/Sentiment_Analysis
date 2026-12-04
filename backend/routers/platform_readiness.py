"""P8 read-only platform capability and readiness endpoints."""

from fastapi import APIRouter
from pydantic import BaseModel

from backend.common.api_response import ok
from backend.config.config import API_PREFIX
from backend.research.platform_readiness import (
    capability_matrix,
    feature_decision,
    readiness_report,
)

router = APIRouter(prefix=f"{API_PREFIX}/research/platform", tags=["platform-readiness"])


class FeatureCheckRequest(BaseModel):
    feature: str
    asset_scope: str | None = None


@router.get("/readiness")
def platform_readiness():
    return ok(readiness_report())


@router.get("/capabilities")
def platform_capabilities():
    return ok(capability_matrix())


@router.post("/feature-check")
def platform_feature_check(payload: FeatureCheckRequest):
    return ok(feature_decision(payload.feature, payload.asset_scope))
