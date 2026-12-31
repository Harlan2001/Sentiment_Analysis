# B06 交接材料验证记录

当前接口包已更新为 35 个操作、61 个场景。最新统计见 [manifest.json](manifest.json)。

以下为 2026-12-21 的原始验证记录。结论：**接口交接材料已验证；页面未验收、生产未验收。**

| 项目 | 结果 | 证据/范围 |
| --- | --- | --- |
| 实际schema导出 | 通过 | 37个实际操作；真实路径、参数、请求体、已声明响应模型及组件引用 |
| mock响应生成 | 通过 | 67个场景，覆盖37个操作，每操作至少一个成功或拒绝样例 |
| 错误矩阵 | 通过 | 对应67条实际样例；标明HTTP/业务状态及detail形态 |
| 类型缺口披露 | 已记录 | 27个操作未声明完整200响应模型，见manifest；未补造类型保证 |
| 生成文件漂移检查 | 通过 | 4个JSON重新生成一致；check不覆盖文件 |
| 引用、关键语义及隔离恢复 | 通过 | schema全部引用可解析；OHLC缺失/版本冲突不补造；0不变null；版本链一致；无风险/回测放行；mock后恢复来源工厂、认证函数、socket及运行开关 |
| 自动化校验 | 通过 | 8项B06交接测试；加相关接口和领域回归共169项通过 |
| Ruff / git diff --check | 通过 | 本轮脚本及新测试；无空白错误 |
| 既有增量门槛检查 | 通过 | 本次169项回归对未提交B01–B05工作区累计1067/1188，89.8%，strict模式、60%门槛通过；不是新脚本的生产代码覆盖率 |
| 前端代码改造 | 未执行 | 本轮未修改frontend目录；只读取既有客户端和上下文作为交接依据 |
| 页面/浏览器/截图验收 | 未执行 | page_acceptance=pending_frontend，截图与浏览器记录为空 |
| 真实数据库、客户、JWT签名、生产部署 | 未执行 | 来源/身份均为合成或mock；无真实连接及发布 |

前一批B05的743项/98.6%属于其较宽回归选择，详见[B05记录](../B05_下游来源绑定与接口对接.md)。本轮使用针对交接及相关兼容的169项选择，不能把两个覆盖率直接理解为业务覆盖下降或新增页面完成。

## 复验

仓库根目录：

```powershell
uv run --no-sync python -m scripts.export_multi_asset_handoff
uv run --no-sync python -m scripts.export_multi_asset_handoff --check
uv run --no-sync ruff check scripts/export_multi_asset_handoff.py scripts/multi_asset_handoff_fixtures.py tests/unit/test_multi_asset_handoff.py
uv run --no-sync pytest tests/unit/test_multi_asset_handoff.py tests/unit/routers/test_research_summary_routes.py tests/unit/routers/test_daily_chart_routes.py tests/unit/routers/test_source_research_routes.py tests/unit/routers/test_instrument_catalog_routes.py tests/unit/routers/test_source_reader_routes.py tests/unit/routers/test_research_market.py tests/unit/research/test_user_summary.py tests/unit/research/test_source_binding.py tests/unit/research/test_source_consumers.py -q --cov=backend --cov-report=xml:.pytest_cache/b06-coverage.xml
uv run --no-sync python scripts/check_diff_coverage.py --base HEAD --xml .pytest_cache/b06-coverage.xml
git diff --check
```

本机uv缓存改用可写临时目录，pytest basetemp为全新 `.pytest_cache/b06-<随机标识>`；Windows受限环境的asyncio socketpair初始化需允许本机回环机制。生成阶段已阻断socket真实连接和BaseRepository实际连接；测试不会启动监听服务器。未改变应用权限、业务配置或门控。

源码hash按UTF-8读取并规范换行计算，避免Windows/Linux换行差异造成假漂移；已记录的HEAD是导出基线，提交本身改变HEAD时check仍按内容校验。本地覆盖报告不提交。

## 后续验收责任

前端同事完成界面和接口接入后，填[UI_ACCEPTANCE](UI_ACCEPTANCE.md)，记录前后端基线、角色、来源、浏览器、视口、缩放及脱敏请求响应。页面测试、视觉截图、真实环境及正式业务资格分别记录，不由本轮接口结果自动推导。
