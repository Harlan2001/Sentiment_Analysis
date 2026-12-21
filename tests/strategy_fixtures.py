"""Explicitly synthetic development_test strategy inputs; never market evidence."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from backend.strategy.p7_contracts import StrategyRequirement
from backend.strategy.p7_sandbox import DevelopmentRunRequest, generate_threshold_strategy


def development_strategy_case():
    start = datetime(2026, 12, 1, 7, tzinfo=timezone.utc)
    requirement = StrategyRequirement(
        usage="development_test",
        max_abs_contracts=1,
        name="T12 development_test - not real trading",
        research_objective="Validate bounded signal execution and evidence gates only",
        instrument_code="FCT_T_MAIN",
        asset_scope="china_government_bond_futures",
        direction="long_short",
        capital_amount=1000000,
        capital_currency="CNY",
        start_date="2026-12-01",
        end_date="2026-12-10",
        signal_rules=["development_test threshold 102/99"],
        position_rules=["development_test maximum one contract"],
        exit_rules=["development_test opposite signal"],
    )
    request = DevelopmentRunRequest.model_validate(
        {
            "idempotency_key": "development-test-t12-run",
            "snapshot": {
                "usage": "development_test",
                "source": "development_test://synthetic-quotes",
                "source_version": "development_test-t12-v1",
                "instrument_code": "FCT_T_MAIN",
                "execution_instrument": "T2703",
                "initial_capital": 1000000,
                "multiplier": 10000,
                "fee_per_contract": 3,
                "slippage_price": "0.005",
                "margin_rate": "0.02",
                "max_position": 1,
                "retrieved_at": start + timedelta(days=10),
                "validation_cutoff_at": start + timedelta(days=11),
                "quotes": [
                    {
                        "observed_at": start + timedelta(days=i),
                        "available_at": start + timedelta(days=i, seconds=1),
                        "price": price,
                    }
                    for i, price in enumerate([100, 103, 105, 98, 101, 100])
                ],
            },
        }
    )
    return requirement, generate_threshold_strategy(Decimal("102"), Decimal("99")), request
