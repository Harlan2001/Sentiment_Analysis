# 依赖安装与 JSON 序列化安全

本项目使用 `uv sync --locked` 安装经过审计的锁定依赖。默认索引为官方 PyPI，PyTorch CPU 包仍使用独立、显式的官方 CPU 索引。锁文件包含制品哈希；不要手工替换下载地址、关闭哈希校验或忽略漏洞来通过 CI。

2026-12-17 的修复移除了 LangGraph：其唯一使用点是固定的事件抽取 → 因子关联 → 决策 → 结果组装，没有条件边、并发节点、checkpoint 或图持久化。该顺序现在由本地异步函数执行，保留阶段输入/输出、用量记录、原有结构校验/重试和 MySQL 执行锁；异常立即传播，不执行后续阶段。

这同时移除 LangGraph 引入的 `orjson` 等 16 项间接依赖，未升级其余保留依赖。`orjson` 3.13.0 存在已披露且无上游修复版的问题，不通过降级、忽略审计或替换为另一项已知有漏洞的兼容库处理。来源：[OSV PYSEC-2026-4404](https://osv.dev/vulnerability/PYSEC-2026-4404)、[Trail of Bits 披露与迁移说明](https://blog.trailofbits.com/2026/12/10/unpatched-critical-vulnerabilities-in-orjson/)。

部署时须执行锁定同步，使旧环境中已不再需要的依赖被移除；仅拉取代码不会清理旧环境。安全检查仍对锁文件导出的全部生产依赖运行 pip-audit，不新增忽略项。官方 CPU wheel 不在 PyPI 时，审计工具会显式列出不能审计的包，不将它描述为已通过漏洞核验。

CSV 导入页面的组件测试在 API 函数边界模拟服务端逐行错误，避免 Node/jsdom 的 File 私有字段序列化差异；独立 API 测试继续验证真实 FormData 的字节、文件名、导入方式、版本和响应解包，浏览器 E2E 验证原生浏览器链路。生产上传实现未更改。
