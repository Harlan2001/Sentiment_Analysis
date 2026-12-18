# 多资产前端模块

负责四资产市场、新闻事件、因子、预测、研究关注、组合和回测。工作流、通用聊天、文件库等由各自 feature 维护；这里只使用其公开 API/组件。

## 代码职责

| 位置 | 职责 |
| --- | --- |
| pages/ | 路由参数、页面入口、导航与页面组合 |
| components/ | 研究视图、图表交互与呈现 |
| components/panels/ | 行情、动态、AI、因子筛选、收益日历等独立面板 |
| components/portfolio/ | 持仓与研究组合输入、呈现 |
| components/watchlist/ | 研究关注及提醒 |
| hooks/ | 查询编排及可复用状态行为 |
| utils/ | 不依赖 React、网络与页面状态的纯计算 |
| src/api/（模块外） | 服务端请求契约 |

单资产查询由 `hooks/useAssetResearchQueries.ts` 编排，保持原缓存键与启用条件。同步操作及局部收益日历查询仍在看板中。`utils/chartAnalysis.ts` 负责均线、分位数与事件标记抽稀，不再依赖 UI 面板。

按业务职责命名，不使用 Batch 或开发阶段号命名。直接引用具体模块，不建立汇总所有页面的导出入口。优先复用已有职责，避免为每个小函数创建文件，也不要把不相关功能合并以减少文件数。

## 本轮清理（2026-12-18）

- 两个 MarketTerminalBatch 文件的有效功能归入五个独立面板，删除旧文件。
- 删除无调用的 CompareSymbolKey、COMPARE_OPTIONS、alignCompareSeries。现用对比逻辑保留在 MarketCompareSystem.tsx。
- 删除无消费者的 market/index.ts；路由继续直接懒加载具体页面。
- 原事件抽稀测试继续执行，导入目标改为纯工具模块。

## 后续结构债务与边界

MarketAssetResearchView 仍然较大，后续应结合浏览器回归继续拆分图表模型、交互控制与布局。其他聚合文件也需要逐项核对职责，不代表本轮已完成全模块整理。SingleAssetScope 等类型的历史组件依赖待统一资产契约时再迁移。

后端客户行情适配在 backend/market_data/，研究与资格在 backend/research/，风险与回测在 backend/portfolio/ 和 backend/strategy/ 的多资产模块。搬动前须核对路由注册、脚本导入与同事 T15–T17 的部署基线。

保留新闻详情冻结区域；历史报告、迁移、测试、动态入口不能按“没有前端 import”删除。本轮不改变业务资格或数据来源，不修改部署包和数据库。

## 验证

在 frontend 运行 typecheck、多资产与路由相关 Vitest、build。结构重构保留既有行为；视觉改版及接入功能按后续 M 系列任务独立实施。
