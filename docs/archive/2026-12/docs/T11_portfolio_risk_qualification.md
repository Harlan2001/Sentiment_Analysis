# T11：P6 研究组合和风险资格

> 历史归档：以下日期、命令、环境及批准仅属于原记录，不能作为当前执行依据。当前入口见[文档首页](../../../README.md)。


P6 只管理研究配置和模拟持仓，不代表真实账户。所有风险响应及明细固定为
`usage=research_only`、`formal_eligible=false`。本任务没有开放正式持仓或交易资格。

## 可用范围

- 研究组合、持仓和组合版本；风险运行绑定组合版本、估值时点及参数内容指纹。
- DV01、CS01、期货价格敞口、CTD 敏感度近似、保证金快照和 USD/CNY 金额折算的计算路径。
- 缺参、过期、未来可得、来源未核验、资产/币种不符及版本过期均拒绝计算，数值为 `null`，状态为 `missing_data`。
- 按同资产、同因子、同币种分别汇总净敞口和总绝对敞口；保留分母、覆盖数和排除原因。
- 同一输入并发重放复用风险运行；组合变更与运行保存使用父记录锁及乐观版本检查。

这些计算路径通过明确标记的虚构算术控制样本验证，不构成真实金融数据验收。现有行情、收益率曲线和期货会员持仓不能替代真实现金流、具体合约参数或客户账户。

## 参数契约和资格

接口仍为 `POST /sapi/research/portfolios/{portfolio_id}/risk-calculations`。
服务端读取当前用户拥有的组合，以数据库保存的持仓为准，忽略客户端替换的持仓值。
`risk_parameters` 中每个 `RiskParameterSnapshot` 必须与持仓 ID、`portfolio_version` 绑定。

| 参数组 | 必需信息 |
| --- | --- |
| 共同来源 | `provenance`：标的、币种、source、source_version、evidence_id、observed_at、available_at、retrieved_at、valid_until；时间带时区 |
| 共同资格 | `data_quality=verified`、非 `user_assumption`、服务端核验整个快照内容的凭据；来源时点与估值时点一致，且已可得、未过期 |
| 国债、美债 | 整个持仓的市值、修正久期、凸性、完整未来现金流和币种 |
| 信用债 | 上述参数及独立的利差久期；信用曲线不是全部信用债，期限桶不能替代具体债券现金流 |
| 国债期货 | 具体 TS/TF/T/TL 合约、手数、价格、价格乘数、合约面值、CTD 标的、按一手合约面值归一的 CTD 市值/面值/现金流/修正久期/凸性、转换因子、适用保证金率 |
| USD/CNY | 已合格的原币金额及同一已核验快照中的 `fx_spot`、`fx_pair=USD/CNY`；不默认使用 1，不自动倒数 |

`verified` 是数据声明，不能单独授予资格。计算库的 `verified_receipts` 由可信服务端适配器在核验来源后提供，其指纹覆盖全部参数、证据和组合版本。HTTP 请求不能设置此权限，也不能启用算术测试模式。当前没有接通真实风险参数核验适配器，默认凭据集合为空，真实风险计算保持 `missing_data`。后续接入必须验证真实账户授权、现金流完整性、合约/CTD 的对应关系及各参数的实际来源，不能仅计算一个哈希就视为已核验。

## 计算约定

令多头方向为 +1、空头为 -1。输出的 DV01/CS01 是因子上升 1bp 时的带符号一阶价值变化：

- DV01 = −方向 × 市值 × 修正久期 × 0.0001。
- CS01 = −方向 × 市值 × 利差久期 × 0.0001，与基准利率因子分开。
- 期货价格敞口 = 方向 × 手数 × 合约价格 × 每价格点乘数；本实现的百元报价契约要求乘数 × 100 = 合约面值。
- 期货 DV01 ≈ −方向 × 手数 × CTD 市值 × CTD 修正久期 × 0.0001 / 转换因子。CTD 金额先归一到一手合约面值，不接受直接填入 `per_contract_dv01` 替代 CTD 证据。
- 保证金快照 = 绝对价格敞口 × 适用保证金率，不代表最大亏损或实际账户保证金余额。
- USD/CNY 折算 = 带符号原币市值或期货价格敞口 × CNY 每 USD 汇率。该输出为 CNY 金额，不是 FX DV01；原币 DV01 仍保留原币，不跨币种混加。

凸性是资格必需参数，本轮结果仍是一阶近似，不是完整现金流重估。期货近似不建模 CTD 切换与交割期权。CTD 与转换因子的风险关系参考 [CME 的 Treasury Futures 说明，第 21–22 页](https://www.cmegroup.com/content/dam/cmegroup/markets/interest-rates/files/understanding-treasury-futures.pdf)。本实现不硬编码交易所保证金率或将该资料作为中金所实时合约参数来源。

## 测试隔离和追溯

算术测试参数必须标记 `provenance.is_test_fixture=true`，且由测试代码显式启用
`allow_test_parameters=True`。模拟持仓同时标记
`input_parameter_json.usage=test_fixture`，来源写明 `synthetic_arithmetic_not_market_data`。
成功数值也只能是 `degraded`、`test_only=true`、`formal_eligible=false`。

仓储在任何测试样本/测试结果写入前执行 `SELECT DATABASE()`，实际库名不以 `_test` 结尾即拒绝；测试标签不可通过编辑移除。测试模式不能由环境变量或 HTTP 请求打开。客户端的 `parameter_snapshot_id` 仅是兼容字段，实际幂等键使用服务端生成的 SHA-256 指纹，参数变化不会因相同客户端标签被错误复用。

沿用现有 94 表结构，没有 DDL 或新增配置。每条风险明细保留参数版本、计算版本、缺参原因、研究限制，并在 `assumptions_json` 的 `parameter_snapshot:` 记录中保存冻结参数及来源。该快照是审计记录，不是对参数真实性的认证。不要将其中的真实客户现金流完整输出到日志或公开报告。

## 验证命令

```powershell
uv run pytest tests/unit/test_p6_portfolio_risk.py tests/unit/test_p6_qualification.py tests/unit/routers/test_portfolio_research_p6_routes.py
uv run pytest tests/integration/test_p6_qualification_db.py
```

集成命令必须先显式设置真实测试连接及 `MYSQL_TEST_DATABASE`，且库名严格以 `_test` 结尾。该文件只创建独占 UUID 的研究数据，预先注册清理，不使用 `TRUNCATE`。

真实账户、真实风险参数接入、正式资格和生产发布仍受阻；未执行 T12。
