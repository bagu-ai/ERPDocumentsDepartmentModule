# AGENTS.md — addons/qa_docs/tests

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

资料模块测试：事实唯一性（variant 进键）、文档版本与作废、判定 N:N、产品别名、配方成分。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| test_fact_document.py | 客户版/海关版并存、同版重复拒绝、作废后释放键、事实编号、签发拦截、签发人必填、na 审批、重发版本、待核汇总、新增字段/未注册字段拦截、新增文档模板、一测多限值、产品别名。 |
| test_formula.py | 投放率正式字段、成品%/香精内% 各存一份、壁材 shell 配方、成分行号与配方版本唯一。 |
| test_banlist.py | 禁用清单多版本、CAS 规范化、CAS 优先/名称兜底、版本唯一。 |

## 3. 相关目录（跳转）

- 上级：[上级目录](../AGENTS.md)
- 架构文档：[docs/系统技术架构-v1.md](../../../docs/系统技术架构-v1.md)
- 数据库架构：[docs/数据库架构-v1.1.md](../../../docs/数据库架构-v1.1.md)
- 契约目录：[docs/contracts/](../../../docs/contracts/)
- 根目录说明：[AGENTS.md](../../../AGENTS.md)

## 4. 修改规则

1. 改模型/字段前读架构 §6.5（命名规范）与数据库架构 v1.1，改完跑 `scripts/check_naming.py`；
2. 跨模块调用前读 `docs/contracts/module-api.md`；新增事件先登记 `docs/contracts/events.md`；
3. 权限相关读 `docs/contracts/permissions.md`；
4. 模块间只通过公开服务或事件交互，禁止直接读写别人表；
5. 改完跑测试与 CI 检查（check_naming / check_events / check_agents），再提交。
