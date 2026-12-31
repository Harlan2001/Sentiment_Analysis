"""持久化多资产研究组合的配置、持仓、版本和计算记录。"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, time
from typing import Any

from backend.portfolio.p6_contracts import PortfolioPositionsContract, ResearchRiskResult
from backend.repositories.base import BaseRepository, json_default, serialize_row
from backend.repositories.portfolio_repository import (
    PortfolioNotFoundError,
    PortfolioValidationError,
    PortfolioVersionConflictError,
)

POSITION_FIELDS = (
    "asset_scope",
    "instrument_id",
    "position_direction",
    "original_currency",
    "target_weight",
    "quantity",
    "face_value",
    "market_value",
    "cost_basis",
    "contract_count",
    "notional_exposure",
    "margin_amount",
    "data_as_of",
    "input_source",
    "input_parameter_json",
    "data_quality",
)


class PortfolioResearchRepository(BaseRepository):
    @staticmethod
    def _require_test_database(cursor: Any) -> None:
        """直接查询数据库连接的实际目标，只有确认是测试库才能写入。"""
        cursor.execute("SELECT DATABASE() AS database_name")
        target = cursor.fetchone()
        if not target or not str(target["database_name"]).endswith("_test"):
            raise PortfolioValidationError("test fixtures may only be saved to an _test database")

    @staticmethod
    def _lock_parent(
        cursor: Any,
        username: str,
        portfolio_id: str,
        expected_version: int | None = None,
        *,
        require_active: bool = False,
    ) -> dict[str, Any]:
        """锁定多资产持仓所属的主组合，检查所有者、归档状态和版本。"""
        cursor.execute(
            "SELECT * FROM research_portfolios WHERE id = %s AND owner_username = %s FOR UPDATE",
            (portfolio_id, username),
        )
        row = cursor.fetchone()
        if not row:
            raise PortfolioNotFoundError("研究组合不存在或当前用户无权访问")
        if expected_version is not None and int(row["version"]) != expected_version:
            raise PortfolioVersionConflictError("组合版本已变化，请刷新后重试")
        if require_active and row["status"] != "active":
            raise PortfolioValidationError("研究组合已归档，当前为只读状态")
        return row

    @staticmethod
    def _profile(cursor: Any, portfolio_id: str) -> dict[str, Any]:
        cursor.execute(
            "SELECT * FROM research_portfolio_profiles WHERE portfolio_id = %s", (portfolio_id,)
        )
        return cursor.fetchone() or {
            "portfolio_id": portfolio_id,
            "portfolio_mode": "target_allocation",
            "base_currency": "CNY",
            "hypothetical_capital": None,
            "input_source": "legacy_csv",
        }

    @staticmethod
    def _positions(cursor: Any, portfolio_id: str) -> list[dict[str, Any]]:
        cursor.execute(
            "SELECT * FROM research_positions WHERE portfolio_id = %s ORDER BY created_at, id",
            (portfolio_id,),
        )
        return list(cursor.fetchall())

    @staticmethod
    def _legacy_positions(cursor: Any, portfolio_id: str) -> list[dict[str, Any]]:
        """将旧版债券代码和权重映射为研究持仓，保留来源标识，避免推定缺少的风险参数。"""
        cursor.execute(
            """SELECT id, bond_code, weight_pct, created_at, updated_at
                 FROM research_portfolio_holdings WHERE portfolio_id = %s
                 ORDER BY sort_order, id""",
            (portfolio_id,),
        )
        return [
            {
                "id": f"legacy-{row['id']}",
                "asset_scope": "china_government_bond",
                "instrument_id": row["bond_code"],
                "position_direction": "neutral_or_not_applicable",
                "original_currency": "CNY",
                "target_weight": row["weight_pct"],
                "input_source": "legacy_csv",
                "data_quality": "insufficient",
                "version": 1,
                "legacy_read_only": True,
            }
            for row in cursor.fetchall()
        ]

    @staticmethod
    def _as_of(parent: dict[str, Any]) -> datetime:
        value = parent["as_of_date"]
        return value if isinstance(value, datetime) else datetime.combine(value, time.min)

    def _contract(self, cursor: Any, parent: dict[str, Any]) -> dict[str, Any]:
        """在同一读取范围内合并组合信息、研究配置和持仓，规范化各项输入参数。"""
        profile = self._profile(cursor, parent["id"])
        positions = self._positions(cursor, parent["id"])
        serialized_positions = []
        for row in positions:
            serialized = serialize_row(row) or {}
            serialized["input_parameter_json"] = serialized.get("input_parameter_json") or {}
            serialized_positions.append(serialized)
        if not serialized_positions and profile["portfolio_mode"] == "target_allocation":
            serialized_positions = self._legacy_positions(cursor, parent["id"])
        return {
            "portfolio": {
                "id": parent["id"],
                "mode": profile["portfolio_mode"],
                "name": parent["name"],
                "base_currency": profile["base_currency"],
                "hypothetical_capital": profile.get("hypothetical_capital"),
                "as_of": self._as_of(parent).isoformat(),
                "input_source": profile["input_source"],
                "version": int(parent["version"]),
            },
            "positions": serialized_positions,
        }

    def get_contract(self, username: str, portfolio_id: str) -> dict[str, Any]:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT * FROM research_portfolios WHERE id=%s AND owner_username=%s",
                    (portfolio_id, username),
                )
                parent = cursor.fetchone()
                if not parent:
                    raise PortfolioNotFoundError("研究组合不存在或当前用户无权访问")
                return self._contract(cursor, parent)

    def _snapshot(self, cursor: Any, parent: dict[str, Any]) -> None:
        snapshot = self._contract(cursor, parent)
        cursor.execute(
            """INSERT IGNORE INTO research_portfolio_versions
                 (portfolio_id, portfolio_version, snapshot_json) VALUES (%s, %s, %s)""",
            (
                parent["id"],
                int(parent["version"]),
                json.dumps(snapshot, ensure_ascii=False, default=json_default),
            ),
        )

    @staticmethod
    def _bump(cursor: Any, parent: dict[str, Any]) -> None:
        affected = cursor.execute(
            """UPDATE research_portfolios SET version = version + 1,
                 updated_at = CURRENT_TIMESTAMP(6) WHERE id = %s AND version = %s""",
            (parent["id"], int(parent["version"])),
        )
        if affected != 1:
            raise PortfolioVersionConflictError("组合版本已变化，请刷新后重试")

    def save_profile(
        self, username: str, portfolio_id: str, *, expected_version: int, profile: dict[str, Any]
    ) -> dict[str, Any]:
        """核对主组合版本后保存研究配置，返回更新后的完整组合。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                parent = self._lock_parent(
                    cursor, username, portfolio_id, expected_version, require_active=True
                )
                self._snapshot(cursor, parent)
                cursor.execute(
                    """INSERT INTO research_portfolio_profiles
                         (portfolio_id, portfolio_mode, base_currency, hypothetical_capital, input_source)
                       VALUES (%s, %s, %s, %s, %s)
                       ON DUPLICATE KEY UPDATE portfolio_mode=VALUES(portfolio_mode),
                         base_currency=VALUES(base_currency), hypothetical_capital=VALUES(hypothetical_capital),
                         input_source=VALUES(input_source)""",
                    (
                        portfolio_id,
                        profile["mode"],
                        profile["base_currency"],
                        profile.get("hypothetical_capital"),
                        profile["input_source"],
                    ),
                )
                self._validate(cursor, parent)
                self._bump(cursor, parent)
            conn.commit()
        return self.get_contract(username, portfolio_id)

    def add_position(
        self, username: str, portfolio_id: str, *, expected_version: int, position: dict[str, Any]
    ) -> dict[str, Any]:
        """加锁读取组合并增加研究持仓，同步更新组合版本。"""
        position_id = str(uuid.uuid4())
        with self._connection() as conn:
            with conn.cursor() as cursor:
                if (position.get("input_parameter_json") or {}).get("usage") == "test_fixture":
                    self._require_test_database(cursor)
                parent = self._lock_parent(
                    cursor, username, portfolio_id, expected_version, require_active=True
                )
                self._snapshot(cursor, parent)
                values = [
                    json.dumps(position.get(field), ensure_ascii=False, default=json_default)
                    if field == "input_parameter_json" and position.get(field) is not None
                    else position.get(field)
                    for field in POSITION_FIELDS
                ]
                cursor.execute(
                    f"""INSERT INTO research_positions
                         (id, portfolio_id, {", ".join(POSITION_FIELDS)})
                       VALUES (%s, %s, {", ".join(["%s"] * len(POSITION_FIELDS))})""",
                    (position_id, portfolio_id, *values),
                )
                self._validate(cursor, parent)
                self._bump(cursor, parent)
            conn.commit()
        return self.get_contract(username, portfolio_id)

    def update_position(
        self,
        username: str,
        portfolio_id: str,
        position_id: str,
        *,
        expected_version: int,
        changes: dict[str, Any],
    ) -> dict[str, Any]:
        """将允许修改的字段与现有持仓合并，按当前组合模式重新校验后保存。"""
        updates = {key: value for key, value in changes.items() if key in POSITION_FIELDS}
        if not updates:
            raise PortfolioValidationError("至少提供一个待修改字段")
        with self._connection() as conn:
            with conn.cursor() as cursor:
                if (changes.get("input_parameter_json") or {}).get("usage") == "test_fixture":
                    self._require_test_database(cursor)
                parent = self._lock_parent(
                    cursor, username, portfolio_id, expected_version, require_active=True
                )
                if "input_parameter_json" in updates:
                    cursor.execute(
                        "SELECT input_parameter_json FROM research_positions WHERE id=%s AND portfolio_id=%s",
                        (position_id, portfolio_id),
                    )
                    existing = cursor.fetchone()
                    metadata = (existing or {}).get("input_parameter_json") or {}
                    if isinstance(metadata, str):
                        metadata = json.loads(metadata)
                    replacement = updates["input_parameter_json"] or {}
                    if (
                        metadata.get("usage") == "test_fixture"
                        and replacement.get("usage") != "test_fixture"
                    ):
                        raise PortfolioValidationError("test fixture labels cannot be removed")
                    updates["input_parameter_json"] = json.dumps(
                        replacement, ensure_ascii=False, default=json_default
                    )
                self._snapshot(cursor, parent)
                assignments = ", ".join(f"{field} = %s" for field in updates)
                affected = cursor.execute(
                    f"UPDATE research_positions SET {assignments}, version=version+1 WHERE id=%s AND portfolio_id=%s",
                    (*updates.values(), position_id, portfolio_id),
                )
                if affected != 1:
                    raise PortfolioNotFoundError("P6 持仓不存在")
                self._validate(cursor, parent)
                self._bump(cursor, parent)
            conn.commit()
        return self.get_contract(username, portfolio_id)

    def delete_position(
        self, username: str, portfolio_id: str, position_id: str, *, expected_version: int
    ) -> dict[str, Any]:
        """在主组合锁内删除指定持仓，确保随后的计算看见新版本。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                parent = self._lock_parent(
                    cursor, username, portfolio_id, expected_version, require_active=True
                )
                self._snapshot(cursor, parent)
                affected = cursor.execute(
                    "DELETE FROM research_positions WHERE id=%s AND portfolio_id=%s",
                    (position_id, portfolio_id),
                )
                if affected != 1:
                    raise PortfolioNotFoundError("P6 持仓不存在")
                self._bump(cursor, parent)
            conn.commit()
        return self.get_contract(username, portfolio_id)

    def _validate(self, cursor: Any, parent: dict[str, Any]) -> None:
        try:
            PortfolioPositionsContract.model_validate(self._contract(cursor, parent))
        except ValueError as exc:
            raise PortfolioValidationError(str(exc)) from exc

    def list_versions(self, username: str, portfolio_id: str) -> dict[str, Any]:
        current = self.get_contract(username, portfolio_id)
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT portfolio_version, snapshot_json, created_at
                         FROM research_portfolio_versions WHERE portfolio_id=%s
                         ORDER BY portfolio_version DESC""",
                    (portfolio_id,),
                )
                rows = [serialize_row(row) or {} for row in cursor.fetchall()]
        return {"current": current, "history": rows}

    def save_risk_run(
        self, username: str, portfolio_id: str, response: Any, parameter_snapshot_id: str
    ) -> str:
        """写入风险计算前再次核对组合和参数版本，在同一事务保存运行记录与持仓明细。"""
        current = self.get_contract(username, portfolio_id)
        if int(current["portfolio"]["version"]) != response.portfolio_version:
            raise PortfolioVersionConflictError("组合版本已变化，请刷新后重新计算")
        run_id = str(uuid.uuid4())
        with self._connection() as conn:
            with conn.cursor() as cursor:
                if (
                    response.test_only
                    or any(item.test_only for item in response.results)
                    or any(
                        (p.get("input_parameter_json") or {}).get("usage") == "test_fixture"
                        for p in current.get("positions", [])
                    )
                ):
                    self._require_test_database(cursor)
                # 先与持仓修改和其他计算串行化，再核对幂等键。
                self._lock_parent(cursor, username, portfolio_id, response.portfolio_version)
                if response.parameter_digest:
                    parameter_snapshot_id = "sha256:" + response.parameter_digest
                cursor.execute(
                    """SELECT id FROM research_risk_runs WHERE portfolio_id=%s AND portfolio_version=%s
                       AND valuation_as_of=%s AND parameter_snapshot_id=%s AND calculation_version=%s""",
                    (
                        portfolio_id,
                        response.portfolio_version,
                        response.valuation_as_of,
                        parameter_snapshot_id,
                        response.calculation_version,
                    ),
                )
                old = cursor.fetchone()
                if old:
                    return str(old["id"])
                if not response.results:
                    status = "not_applicable"
                elif all(x.result_state == "normal" for x in response.results):
                    status = "normal"
                elif all(x.result_state == "degraded" for x in response.results):
                    status = "degraded"
                elif any(x.value is not None for x in response.results):
                    status = "partial"
                else:
                    status = "missing_data"
                cursor.execute(
                    "INSERT INTO research_risk_runs (id,portfolio_id,portfolio_version,valuation_as_of,parameter_snapshot_id,calculation_version,status) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (
                        run_id,
                        portfolio_id,
                        response.portfolio_version,
                        response.valuation_as_of,
                        parameter_snapshot_id,
                        response.calculation_version,
                        status,
                    ),
                )
                for item in [*response.results, *response.summaries]:
                    coverage = item.coverage
                    cursor.execute(
                        """INSERT INTO research_risk_results
                           (run_id,position_id,asset_scope,instrument_id,risk_type,risk_factor,risk_direction,value,unit,original_currency,market,data_as_of,parameter_source,parameter_version,calculation_method,result_state,data_quality,coverage_numerator,coverage_denominator,coverage_basis,covered_instrument_count,missing_reason,assumptions_json,limitations_json)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (
                            run_id,
                            item.position_id,
                            item.asset_scope,
                            item.instrument_id,
                            item.risk_type,
                            item.risk_factor,
                            item.risk_direction,
                            item.value,
                            item.unit,
                            item.original_currency,
                            item.market,
                            item.data_as_of,
                            item.parameter_source,
                            item.parameter_version,
                            item.calculation_method,
                            item.result_state,
                            item.data_quality,
                            coverage.numerator if coverage else None,
                            coverage.denominator if coverage else None,
                            coverage.basis if coverage else None,
                            coverage.covered_instrument_count if coverage else 0,
                            item.missing_reason,
                            json.dumps(item.assumptions, ensure_ascii=False),
                            json.dumps(item.limitations, ensure_ascii=False),
                        ),
                    )
            conn.commit()
        return run_id

    def load_risk_run_results(
        self,
        username: str,
        portfolio_id: str,
        run_id: str,
    ) -> tuple[dict[str, Any], list[ResearchRiskResult]]:
        """读取已固化的持仓级敏感度，供情景计算复用。"""
        self.get_contract(username, portfolio_id)
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT * FROM research_risk_runs
                       WHERE id = %s AND portfolio_id = %s""",
                    (run_id, portfolio_id),
                )
                run = cursor.fetchone()
                if not run:
                    raise PortfolioNotFoundError("风险运行不存在或当前用户无权访问")
                cursor.execute(
                    """SELECT * FROM research_risk_results
                       WHERE run_id = %s AND position_id IS NOT NULL
                       ORDER BY id""",
                    (run_id,),
                )
                rows = list(cursor.fetchall())
        results = []
        for row in rows:
            assumptions = row.get("assumptions_json") or []
            limitations = row.get("limitations_json") or []
            if isinstance(assumptions, str):
                assumptions = json.loads(assumptions)
            if isinstance(limitations, str):
                limitations = json.loads(limitations)
            results.append(
                ResearchRiskResult(
                    portfolio_id=portfolio_id,
                    portfolio_version=int(run["portfolio_version"]),
                    position_id=row["position_id"],
                    asset_scope=row["asset_scope"],
                    instrument_id=row.get("instrument_id"),
                    risk_type=row["risk_type"],
                    risk_factor=row["risk_factor"],
                    risk_direction=row["risk_direction"],
                    value=row.get("value"),
                    unit=row["unit"],
                    original_currency=row["original_currency"],
                    market=row["market"],
                    data_as_of=row.get("data_as_of"),
                    parameter_source=row.get("parameter_source"),
                    parameter_version=row.get("parameter_version"),
                    calculation_method=row["calculation_method"],
                    calculation_version=run["calculation_version"],
                    result_state=row["result_state"],
                    data_quality=row["data_quality"],
                    coverage=None,
                    missing_reason=row.get("missing_reason"),
                    assumptions=assumptions,
                    limitations=limitations,
                    test_only="test_fixture_only" in limitations,
                )
            )
        return serialize_row(run) or {}, results

    def save_scenario_run(
        self, username: str, portfolio_id: str, scenario: Any, response: Any, snapshot_id: str
    ) -> str:
        """核对组合版本、情景定义和关联风险计算，按幂等标识保存冲击结果。"""
        current = self.get_contract(username, portfolio_id)
        if int(current["portfolio"]["version"]) != response.portfolio_version:
            raise PortfolioVersionConflictError("组合版本已变化，请刷新后重新计算")
        if not scenario.id:
            scenario.id = str(uuid.uuid4())
            response.scenario_id = scenario.id
        run_id = str(uuid.uuid4())
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT IGNORE INTO research_scenario_definitions
                       (id,owner_username,scenario_type,name,version,shock_set_json,parameter_source,validation_state,effective_from)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (
                        scenario.id,
                        username,
                        scenario.scenario_type,
                        scenario.name,
                        scenario.version,
                        json.dumps(
                            [x.model_dump(mode="json") for x in scenario.shocks], ensure_ascii=False
                        ),
                        scenario.parameter_source,
                        scenario.validation_state,
                        scenario.effective_from,
                    ),
                )
                cursor.execute(
                    "SELECT owner_username FROM research_scenario_definitions WHERE id=%s AND version=%s",
                    (scenario.id, scenario.version),
                )
                owner = cursor.fetchone()
                if not owner or owner["owner_username"] != username:
                    raise PortfolioNotFoundError("情景不存在或当前用户无权访问")
                cursor.execute(
                    """SELECT id FROM research_scenario_runs WHERE portfolio_id=%s AND portfolio_version=%s AND valuation_as_of=%s AND scenario_definition_id=%s AND scenario_version=%s AND risk_parameter_snapshot_id=%s AND calculation_version=%s""",
                    (
                        portfolio_id,
                        response.portfolio_version,
                        response.valuation_as_of,
                        scenario.id,
                        scenario.version,
                        snapshot_id,
                        response.calculation_version,
                    ),
                )
                old = cursor.fetchone()
                if old:
                    return str(old["id"])
                cursor.execute(
                    "INSERT INTO research_scenario_runs (id,portfolio_id,portfolio_version,valuation_as_of,scenario_definition_id,scenario_version,risk_parameter_snapshot_id,calculation_version,status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        run_id,
                        portfolio_id,
                        response.portfolio_version,
                        response.valuation_as_of,
                        scenario.id,
                        scenario.version,
                        snapshot_id,
                        response.calculation_version,
                        response.status,
                    ),
                )
                for item in response.results:
                    coverage = item.coverage
                    cursor.execute(
                        """INSERT INTO research_scenario_results
                           (run_id,position_id,asset_scope,risk_factor,shock_value,shock_unit,calculation_method,estimated_pnl,currency,result_state,coverage_numerator,coverage_denominator,coverage_basis,limitations_json,missing_reason)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (
                            run_id,
                            item.position_id,
                            item.asset_scope,
                            item.risk_factor,
                            item.shock_value,
                            item.shock_unit,
                            item.calculation_method,
                            item.estimated_pnl,
                            item.currency,
                            item.result_state,
                            coverage.numerator if coverage else None,
                            coverage.denominator if coverage else None,
                            coverage.basis if coverage else None,
                            json.dumps(item.limitations, ensure_ascii=False),
                            item.missing_reason,
                        ),
                    )
            conn.commit()
        return run_id

    def list_run_history(self, username: str, portfolio_id: str) -> dict[str, Any]:
        """限定用户和组合范围，返回按时间排列的历史计算记录。"""
        self.get_contract(username, portfolio_id)
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT * FROM research_risk_runs WHERE portfolio_id=%s ORDER BY created_at DESC",
                    (portfolio_id,),
                )
                risks = [serialize_row(row) or {} for row in cursor.fetchall()]
                cursor.execute(
                    "SELECT * FROM research_scenario_runs WHERE portfolio_id=%s ORDER BY created_at DESC",
                    (portfolio_id,),
                )
                scenarios = [serialize_row(row) or {} for row in cursor.fetchall()]
        return {"risk_runs": risks, "scenario_runs": scenarios}
