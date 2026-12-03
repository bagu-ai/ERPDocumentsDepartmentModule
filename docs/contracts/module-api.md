# 模块服务接口契约（module-api.md）

> 依据《数据库设计说明书 v1.1》§7.1。规则：**跨模块只允许调用下表方法**；入参必须是基本类型（int / str / bool / list / dict），返回 dict 或 list，**不返回数据库记录集**（避免调用方持有写权限、避免依赖对方字段结构）。
> 本文件是"谁能调什么"的登记表：新增/改名/改返回结构都算契约变更，先改本文件，再改代码，PR 里写清受影响模块。
> 维护人：资料部（qa_docs）；跨部门接口由双方共同确认。

## 1. 现状总览

| 项 | 数量 |
|---|---|
| §7.1 规定的方法 | 16（11 行，含多方法行） |
| 已实现且符合口径 | 10 |
| 已实现但返回记录集（**待改**） | 3 |
| 未实现 | 4（`create_batch` / `add_sample` / `add_test` / `get_spec`） |

## 2. 接口清单

| # | 接口 | 实现位置 | 入参 | 返回 | 状态 |
|---|---|---|---|---|---|
| 1 | `qa.batch.create_batch` | — | — | — | ❌ 未实现（只有 ORM `create`，见 `qa_base/models/qa_batch.py:77`） |
| 2 | `qa.batch.find_batch` | `qa_base/models/qa_batch.py:120` | `batch_type, product_id, lot_no=None, production_date=None` | **记录集**（`search(..., limit=1)`） | ⚠️ 返回记录集，待改为 dict |
| 3 | `qa.batch.get_batch_summary` | `qa_base/models/qa_batch.py:132` | `batch_id` | dict：`batch_id, name, batch_type, product, lot_no, production_date, qty, uom, state, company_id, department_id, test_count`；不存在返回 `{}` | ✅ |
| 4 | `qa.sample.add_sample` | — | — | — | ❌ 未实现（`qa_base/models/qa_sample.py:32` 只有 `create`） |
| 5 | `qa.test.add_test` | — | — | — | ❌ 未实现 |
| 6 | `qa.test.write_values` | `qa_base/models/qa_test.py:107` | `values, group_no=None` | True | ✅ |
| 7 | `qa.test.action_compute_judgement` | `qa_base/models/qa_test.py:210` | 无 | True | ✅ |
| 8 | `qa.test.action_approve` | `qa_base/models/qa_test.py:295` | 无 | True | ✅ |
| 9 | `qa.spec.get_spec` | — | — | — | ❌ 未实现（取生效规格与规格行没有服务方法） |
| 10 | `qa.test.get_test_summary` | `qa_base/models/qa_test.py:299` | `test_ids`（list[int]） | list[dict]：`test_id, name, batch_id, batch_name, test_type, group_no, state, result, judged_at`，`judgements[]` 含 `measure, result, mean, pass_rate` | ✅ |
| 11 | `qa.fla.incoming.find_by_material` | `qa_flavor/models/qa_fla_incoming.py:217` | `code=False, date_from=False, date_to=False, lot_no=False, limit=20, offset=0` | **记录集** | ⚠️ 返回记录集，待改为 dict 列表 |
| 12 | `qa.fla.incoming.find_by_ledger` | `qa_flavor/models/qa_fla_incoming.py:232` | `source_id, sheet=False, row=False, lot_no=False` | dict：`status`＝`matched` / `conflict_candidate` / `none`，`lines[]`、`candidates[]` | ✅ |
| 13 | `qa.fla.production.ledger_summary` | `qa_flavor/models/qa_fla_production.py:193` | `code, lot_no=False, limit=20` | list[dict]：台账行 + `values{measure_code: {value_num, value_text, unit_text, condition_num, condition_unit}}` | ✅ |
| 14 | `qa.batch.search_capsules_by_flavor` | `qa_capsule/models/qa_batch.py:63` | `flavor_batch_id=False, flavor_code=False, limit=50, offset=0` | list[dict]：`batch_id, name, capsule_code, product, lot_no, production_date, flavor_code, flavor_batch_id, flavor_link_state, state` | ✅ |
| 15 | `qa.doc.banlist.find_matches` | `qa_docs/models/qa_doc_banlist.py:58` | `cas_no=None, name_cn=None, list_codes=None` | **记录集** | ⚠️ 返回记录集，待改为 dict 列表（当前资料部内部用，未跨模块调用） |
| 16 | `qa.doc.banlist.normalize_cas` | `qa_docs/models/qa_doc_banlist.py:43` | `value` | str | False | ✅ |

## 3. 调用约定

1. **只读服务不 `sudo()`**：返回摘要的方法本身用 `@api.model`，靠 ACL 控制可见性；调用方拿到 dict，不再二次查询对方表。
2. **跨部门只调上表方法**，不 `import` 对方模块、不 `env["qa_fla.*"]` 直查（`scripts/check_cross_module.py` 会拦）。
3. **模块可能不存在**：单部门库（如资料部只装 `qa_docs`）里对方模型不存在，调用前先判断，参考 `qa_capsule/models/qa_batch.py:97`：
   ```python
   if "qa.fla.production" not in self.env:
       return []
   ```
4. **错误**：入参非法抛 `UserError`（面向用户）或 `ValidationError`（数据约束）；不返回 `None`/空串表示失败，用 `{}`、`[]` 或 `status` 字段表达。
5. **事务**：服务方法不自行 `commit`；跨模块写操作（如资料部按事件写事实）与事件投递同事务。

## 4. 未实现/待改的处置（不擅自补业务规则）

| 项 | 为什么没做 | 需要谁定 |
|---|---|---|
| `create_batch` / `add_sample` / `add_test` | 交接包只写了"建批/建样/建检验"，没写入参字段与默认值口径；现在各模块直接用 ORM `create`，补服务等于重定一套入参 | 平台组 + 三部门 |
| `get_spec` | "生效规格"的判定（`active` ＋ 有效期 ＋ 规格版本）未在 §7.1 细化 | 平台组 |
| `find_batch` / `find_by_material` / `find_matches` 返回记录集 | 已有调用方在用；改返回结构要同步改调用点与测试 | 各模块负责人 |

## 5. 变更记录

| 日期 | 变更 | 影响 |
|---|---|---|
| 2026-12-03 | 建文件：按 §7.1 逐方法核对代码，标注 10 项符合、3 项返回记录集、4 项未实现 | 补齐 `docs/contracts/module-api.md` 缺口 |
