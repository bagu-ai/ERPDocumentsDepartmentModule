# AGENTS.md — addons

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

Odoo 自定义模块集合：平台内核、质量内核、三个业务模块、三部门联调测试模块。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| （空） | — |

## 3. 相关目录（跳转）

- 上级：[上级目录](../AGENTS.md)
- 下级：
- [platform_core/AGENTS.md](./platform_core/AGENTS.md)
- [qa_base/AGENTS.md](./qa_base/AGENTS.md)
- [qa_capsule/AGENTS.md](./qa_capsule/AGENTS.md)
- [qa_docs/AGENTS.md](./qa_docs/AGENTS.md)
- [qa_flavor/AGENTS.md](./qa_flavor/AGENTS.md)
- [qa_integration/AGENTS.md](./qa_integration/AGENTS.md)
- 架构文档：[docs/系统技术架构-v1.md](../docs/系统技术架构-v1.md)
- 契约目录：[docs/contracts/](../docs/contracts/)
- 根目录说明：[AGENTS.md](../AGENTS.md)

## 4. 修改规则

1. 改模型/字段前读架构 §6.5（命名规范），改完跑 `scripts/check_naming.py`；
2. 跨模块调用前读 `docs/contracts/module-api.md`；新增事件先登记 `docs/contracts/events.md`；
3. 权限相关读 `docs/contracts/permissions.md`；
4. 模块间只通过公开服务或事件交互，禁止直接读写别人表；
5. 改完跑测试与 CI 检查，再提交。
