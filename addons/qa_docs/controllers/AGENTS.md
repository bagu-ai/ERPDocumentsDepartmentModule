# AGENTS.md — addons/qa_docs/controllers

> 给 AI 编码 Agent 的目录说明。**改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + `docs/contracts/module-api.md`。**

## 1. 本目录做什么

HTTP 接口层：`/api/v1/docs/*`（JSON）与 `/qa/docs/*`（网页/上传/查看/打印/导出）。
认证走 Odoo 原生会话，权限完全走 ORM（ACL + 记录规则），本层不放行任何越权读取。

## 2. 文件清单（2026-12-08 从 3319 行的 api_v1.py 拆出）

| 文件 | 作用 |
|---|---|
| api_v1.py | **只做组合**：`class QaDocsApi(PagesMixin, DocumentsMixin, BatchesMixin, OutputsMixin, ToolsMixin, http.Controller)`，剩下 3 个入口（bootstrap / docs_spa / _docs_spa_legacy）。版本常量 `module_version` 在这里。 |
| common.py | 基础设施：`API` 前缀、`API`/`api` 装饰器（403/422/400 映射）、`ok/err/_response`、参数解析（`body/arg_int/paging/m2o`）、序列化小工具（`s/d/dt/selection`）、附件字节读取。 |
| serializers.py | 通用序列化：`ser_check / ser_document / ser_summary / ser_fact`。 |
| page_templates.py | 网页入口的 HTML 模板常量（纯字符串，41 KB，无 import）。 |
| mixin_pages.py | `PagesMixin` 网页入口：上传页、选择页、查看/下载/打印、MSDS 第 9 节、旧 SPA 跳转。 |
| mixin_documents.py | `DocumentsMixin` JSON：文档台账、核对小结、事实、禁用清单、配方与成分、产物、字段字典、禁用清单校验。 |
| mixin_batches.py | `BatchesMixin` JSON：作业单、五步步骤、屏幕核对、待核批次、工作待办、成分核对运行。 |
| mixin_outputs.py | `OutputsMixin` JSON：五步产出——MSDS / CoA / TDS / PCT / 色素成分（基础料）。 |
| mixin_tools.py | `ToolsMixin` 共用能力：附件字节、LibreOffice 路径、转 PDF。 |

## 3. 组合方式的硬约束

1. **只有一个 `http.Controller` 子类**（`api_v1.QaDocsApi`），其余都是普通类（mixin）——这样每条路由只注册一次，不会重复。
2. **mixin 里不要写 `super()`**：拆分时已确认原文件 0 处 `super()`，MRO 只用来找 `self._helper()`。
3. 新增路由时放进对应功能域的 mixin；跨 mixin 调 `self._xxx()` 是允许的（MRO 解析），但不要反向 import 彼此的模块。

## 4. 改完必须做

1. 最省事：`scripts\dev_check.ps1 -Smoke`（自检 + 27 条指纹比对，默认只警告）、`scripts\dev_check.ps1 -Smoke -Strict`（不一致退出 1，发布前用）。
   手工版：`python scripts/smoke_routes.py --out before.txt`（改动前）→ 改完带 `--baseline before.txt` 再跑，必须「与基线一致」；
   它抓 27 个 GET 端点做状态码/长度/指纹比对（退出码 0=一致、1=不一致、2=登录或连接失败），专门补 HTTP 层没有单测的空档。
2. 跑 118 项测试（见根目录 HANDOFF §3）。
3. `__manifest__.py` 与 `api_v1.py` 的 `module_version` 一起加版本号。

## 5. 相关目录

- 上级：[上级目录](../AGENTS.md)
- 接口契约：[docs/contracts/module-api.md](../docs/contracts/module-api.md)
- 服务层：[../services/](../services/)
- 扩展手册：[docs/qa-docs-extension-playbook.md](../../../docs/qa-docs-extension-playbook.md)
- 权限契约：[docs/contracts/permissions.md](../../../docs/contracts/permissions.md)｜事件契约：[docs/contracts/events.md](../../../docs/contracts/events.md)
