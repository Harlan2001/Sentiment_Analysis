# M01 三页样板验证记录

最新决定为保留原三页方案，不做首页化。当前样板为市场总览、单资产研究和客户数据接入，项目既有LLM保持独立。

此前保存的20张截图为原设计评审证据，未删除。此前已验证：三页四状态共12组合；1440、1920、1024视口无整页横向溢出；研究员无端点/预检/模板入口；期货价格与会员持仓区分；刷新保持资产、期限、周期和研究标签。旧独立样板的验证不能当作正式业务接口验收。

本次撤回首页化修改后将重新核对三页入口、基本交互与控制台，并更新下面的复核结果。只检查离线设计稿，不接数据库、行情接口或LLM。

## 原评审截图

| 页面 | 正常 | 未配置 | 缺数据 | 读取错误 |
| --- | --- | --- | --- | --- |
| 总览 | [截图](screenshots/overview-normal-1440.jpg) | [截图](screenshots/overview-unconfigured-1440.jpg) | [截图](screenshots/overview-missing-1440.jpg) | [截图](screenshots/overview-error-1440.jpg) |
| 单资产 | [截图](screenshots/asset-normal-1440.jpg) | [截图](screenshots/asset-unconfigured-1440.jpg) | [截图](screenshots/asset-missing-1440.jpg) | [截图](screenshots/asset-error-1440.jpg) |
| 接入 | [截图](screenshots/connection-normal-1440.jpg) | [截图](screenshots/connection-unconfigured-1440.jpg) | [截图](screenshots/connection-missing-1440.jpg) | [截图](screenshots/connection-error-1440.jpg) |

截图为明确标注的设计示意，不是生产页面。200%缩放、完整权限/异常矩阵、真实业务数据和生产验收不在本轮。

## 撤回首页化后的复核

- 已恢复“市场总览 / 单资产研究 / 客户数据接入”导航和三页展示；不再提供首页化的LLM状态选择控件。
- 在1440×900下重新检查三页四状态，共12个组合，标题与状态正确，页面scrollWidth为1425px，无整页横向溢出。
- 三页正常态1440截图已重新保存；其他原评审截图保留作历史参考。
- 研究员视图再次确认没有接口端点输入和本地预检按钮；浏览器控制台未发现error/warn。
- JS语法检查与文档链接检查通过；没有访问业务接口、数据库或LLM。
- 原计划中的“仅首页展示”临时需求说明已移除，原M系列计划恢复适用；项目既有LLM能力保持不变。
