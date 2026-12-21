"""Paid strategy execution needs its own recorded approval, independent of LLM approval."""

import os


class PaidExecutionNotAuthorized(RuntimeError):
    pass


def require_paid_execution_approval() -> None:
    enabled = os.getenv("P8_DREAM_STRATEGY_APPROVED", "false").strip().lower()
    reference = os.getenv("P7_PAID_EXECUTION_APPROVAL_REFERENCE", "").strip()
    if enabled not in {"1", "true", "yes", "on"} or not reference:
        raise PaidExecutionNotAuthorized("paid_strategy_service_requires_separate_recorded_approval")
