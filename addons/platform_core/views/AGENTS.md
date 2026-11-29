# AGENTS.md — addons/platform_core/views

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

平台内核列表/表单/菜单视图。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| menus.xml | 见文件内容 |
| plat_department_views.xml | 见文件内容 |
| plat_dictionary_views.xml | 见文件内容 |
| plat_event_views.xml | 见文件内容 |
| plat_trace_views.xml | 见文件内容 |
| res_users_views.xml | 见文件内容 |

## 3. 相关目录（跳转）

- 上级：[上级目录](../AGENTS.md)
- 下级：无
- 架构文档：[docs/系统技术架构-v1.md](../../../docs/系统技术架构-v1.md)
- 契约目录：[docs/contracts/](../../../docs/contracts/)
- 根目录说明：[AGENTS.md](../../../AGENTS.md)

## 4. 修改规则

1. 改模型/字段前读架构 §6.5（命名规范），改完跑 `scripts/check_naming.py`；
2. 跨模块调用前读 `docs/contracts/module-api.md`；新增事件先登记 `docs/contracts/events.md`；
3. 权限相关读 `docs/contracts/permissions.md`；
4. 模块间只通过公开服务或事件交互，禁止直接读写别人表；
5. 改完跑测试与 CI 检查，再提交。
