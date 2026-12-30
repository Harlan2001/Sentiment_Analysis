# B06 前端接口交接包

状态：**接口交接材料已生成；页面待前端完成后另验收。** 本包不表示页面、客户接入或生产资格已通过。

| 文件 | 用途 |
| --- | --- |
| [openapi.json](openapi.json) | 从当前真实路由及Pydantic模型生成的限定OpenAPI，37个操作；不是手写协议或全站schema |
| [mock-cases.json](mock-cases.json) | 67个真实ASGI路由响应样例，每例有request、response、synthetic、setup及来源读取次数 |
| [error-matrix.json](error-matrix.json) | 每个样例的HTTP状态、业务状态字段、detail形态和schema差异 |
| [错误与状态恢复动作](INTEGRATION.md#错误与状态恢复动作) | 按用户恢复动作整理的错误矩阵，已并入联调说明 |
| [INTEGRATION.md](INTEGRATION.md) | 接口选用、版本链、前端现有客户端、mock及真实环境联调步骤 |
| [UI_ACCEPTANCE.md](UI_ACCEPTANCE.md) | 前端完成后独立执行的页面验收表；本轮全部待验收 |
| [VERIFICATION.md](VERIFICATION.md) | 本轮校验结果、复验命令及边界 |
| [manifest.json](manifest.json) | 导出基线、输入源码hash、工具版本、响应类型缺口、页面验收状态 |

## 使用顺序

1. 阅读联调说明，先接B01目录与解析，再接B04摘要和B03主图。
2. 按mock-cases中的id切换场景，保留response.body的完整响应壳。
3. 对照错误矩阵实现HTTP错误和业务状态两层分支。
4. 核对完整上下文及B05版本链；遇到409停止旧版本操作。
5. 前端完成界面后按UI_ACCEPTANCE单独验收，补充真实浏览器证据。

## schema的真实边界

37个操作均来自实际APIRouter，注册顺序与应用相关路由一致，不启动backend.app的数据库/ML初始化。请求参数、请求体、已声明的响应模型、枚举和引用保留实际生成结果；未修改业务接口或补造未声明的模型。

目前有27个操作未声明完整的200响应模型，逐项列在manifest.response_schema_gaps。不能把自由对象类型当作字段完备保证，也不能仅凭样例反推所有可选字段。B01目录、B02统一读取、B03图表和B04用户摘要有声明模型；B05部分响应及旧接口仍需结合真实样例和对应B01–B05文档使用。

认证和部分业务错误由中间件或运行校验产生，OpenAPI不一定声明相应状态；部分新增路由的实际422.detail为字符串，而自动错误模型仍是数组。真实差异已经写入error-matrix，不伪造一份“看起来完整”的schema。完整部署环境的 `/openapi.json` 是最终运行基线，交接包仅为本次限定操作快照。

## mock边界

所有数字、组合、账号和来源均为合成示例，冻结时钟为2026-12-21，行情示例日期为12月17–18日。没有实际JWT签名验证、数据库、客户端点或模型调用。认证样例复用真实中间件流程，但身份解析已mock；事件/因子/P5凭证缺失等场景在setup.note中明确标注注入，不能称为真实凭证库联调通过。

每个操作至少有一个成功或拒绝场景，不代表每个成功分支均已覆盖。研究事件/因子详情等仅提供不存在或空状态样例；本轮没有假造“审核通过”或“正式资格通过”的成功记录。

## 重新生成及漂移检查

仓库根目录、现有Python 3.12及uv依赖环境：

```powershell
uv run --no-sync python -m scripts.export_multi_asset_handoff
uv run --no-sync python -m scripts.export_multi_asset_handoff --check
```

生成仅写入本目录的4个JSON文件；check不覆盖文件。导出器只加载路由，禁止真实网络和数据库连接，不启动监听服务；业务配置仍按项目既有方式加载，不复制.env或凭据到交接包。若导入配置缺失，使用项目既有开发配置；pytest使用已有conftest的测试默认值，不需要连接数据库。

代码变更后先检查差异再重新生成并复验，不能把自动生成当作人工契约评审。manifest记录导出时HEAD及源码内容hash；为避免提交交接文件本身引起循环漂移，check忽略HEAD单独变化，仍严格检查输入hash、schema、样例及错误矩阵。
