# AGENTS.md — addons/qa_docs/models

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

资料模块模型：素材→事实→规则→投影→文档，含判定与限值快照。表前缀 qa_doc_。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| qa_doc_source.py | 素材 qa.doc.source + 图证切片 qa.doc.source.slice（页码/坐标/置信度）。 |
| qa_doc_fact.py | 事实 qa.doc.fact（fact_no 唯一，product/batch/formula 三维度，variant 进唯一键，null_reason 区分空值语义）。 |
| qa_doc_field.py | 字段注册表 qa.doc.field（新增字段只加行，事实/投影引用时校验）。 |
| qa_doc_formula.py | 配方组 qa.doc.formula（formula_type=aroma/shell；投放率正式字段；壁材不固定行数）+ 成分行 qa.doc.ingredient。 |
| qa_doc_rule.py | 规则 qa.doc.rule / 执行记录 / 模板 / 投影位。 |
| qa_doc_document.py | 文档 qa.doc.document（revision + 重发/作废链 + 签发人字段）+ 判定 qa.doc.check（实测×限值，含审批/清单命中）。 |
| qa_doc_banlist.py | 禁用清单 qa.doc.banlist + 条目 qa.doc.banlist.line（多版本、CAS + 名称双匹配）。 |
| qa_doc_check_summary.py | 待核汇总 qa.doc.check.summary（SQL 视图，一份文档一行）。 |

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
6. **取版式一律走 `qa.doc.template.resolve(doc_type, partner)`**（三级回退：专属 → 通用 → 内置），
   不要自己 `search` 模板记录、更不要写死 `static/docx/xxx.docx`——CoA 就是这么写死过来的。
   新增一类文档：先往 `qa_doc_rule.py` 的 `BUILTIN_DOCX` 登记内置版式，再加 `doc_type` 选项。
