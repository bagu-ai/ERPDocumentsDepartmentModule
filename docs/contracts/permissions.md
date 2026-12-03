# 权限与可见性契约（permissions.md）

> 记录"谁能看到什么、谁能改什么"。本文件依据**本机实测**（Odoo 20，数据库 `erp_qc_test`）与 `security/` 源文件，不抄官方文档。
> 改权限 = 改 `addons/<module>/security/groups.xml` 与 `ir.access.csv`；共享层（`qa_base` / `platform_core`）改动需 2 人 review。

## 1. 本版权限机制（与旧版 Odoo 不同，先看这里）

| 项 | 事实 | 证据 |
|---|---|---|
| ACL 模型 | `ir.access`（表名 `ir_access`），**不是** `ir.model.access` | `select model from ir_model where model like 'ir.%access%'` → `ir.access` |
| 操作位 | 单列 `operation`，取值 `crud` / `r` / `c` / `u` / `d` 组合 | `ir_access` 列：`id, model_id, group_id, name, operation, domain, note, active, …` |
| 行级过滤 | **没有 `ir.rule`**（库中无该表/模型）；过滤条件直接写在 ACL 的 `domain` 列 | `select count(*) from ir_rule` → 表不存在 |
| 后果 | 部门隔离、密级隔离全靠 ACL `domain`；同一模型多组各写一行 | 见 §3 |

> 这条决定了写法：想加行级隔离，**不能**建 `ir.rule`，要在 `ir.access.csv` 的 `domain` 列里写表达式（变量 `company_ids`、`user` 可用）。

## 2. 组层级

| 组 | 名称 | 继承 | 定义文件 |
|---|---|---|---|
| `base.group_system` | Role / Administrator（实测显示名） | — | Odoo 内核 |
| `platform_core.group_platform_user` | 平台用户 | — | `platform_core/security/groups.xml:3` |
| `qa_base.group_qa_user` | 品管用户 | — | `qa_base/security/groups.xml:3` |
| `qa_base.group_qa_manager` | 品管主管 | 品管用户 | `qa_base/security/groups.xml:6` |
| `qa_base.group_qa_readonly` | 品管只读 | — | `qa_base/security/groups.xml:10` |
| `qa_docs.group_docs_user` | 资料组 · 录入 | 品管用户 | `qa_docs/security/groups.xml:3` |
| `qa_docs.group_docs_manager` | 资料组 · 主管 | 资料组·录入 + 品管主管 | `qa_docs/security/groups.xml:7` |
| `qa_flavor.group_flavor_user` / `._manager` | 香精组 · 录入 / 主管 | 主管继承录入 | `qa_flavor/security/groups.xml:3,7` |

要点：**资料组·主管 = 录入 + 品管主管**，所以主管天然具备录入权限，ACL 里不必再给主管重复开读权限（现有 CSV 仍给了，属冗余但无害）。

## 3. 资料部权限矩阵（实测 `ir_access`，2026-12-03）

数据源：`erp_qc_test` 中 `model like 'qa.doc.%'` 的 34 行；下表 `R/W/C/D` 表示读/写/建/删，`—` 表示无该组 ACL 行。

| 模型 | 系统管理员 | 资料组·主管 | 资料组·录入 | 行级 domain |
|---|---|---|---|---|
| `qa.doc.source` | crud | crud | crud | 主管/录入：`company_id in company_ids` |
| `qa.doc.source.slice` | — | — | crud | `company_id in company_ids` |
| `qa.doc.fact` | crud | crud | crud | 主管/录入：`company_id in company_ids` |
| `qa.doc.field` | crud | crud | **r** | 无（字段注册表只有主管能改） |
| `qa.doc.formula` | — | crud | crud | `company_id in company_ids` |
| `qa.doc.ingredient` | — | — | crud | `company_id in company_ids` |
| `qa.doc.rule` | — | crud | crud | 无 |
| `qa.doc.rule.run` | — | — | crud | `company_id in company_ids` |
| `qa.doc.template` | — | crud | crud | `company_id in company_ids` |
| `qa.doc.projection` | — | — | crud | `company_id in company_ids` |
| `qa.doc.document` | crud | crud | crud | 主管/录入：`company_id in company_ids` |
| `qa.doc.check` | crud | crud | crud | 主管/录入：`company_id in company_ids` |
| `qa.doc.check.summary`（SQL 视图） | r | r | r | 无（只读） |
| `qa.doc.banlist` | crud | crud | **r** | 无（清单只有主管能导） |
| `qa.doc.banlist.line` | crud | crud | **r** | 无 |

## 4. 隔离口径

| 维度 | 怎么隔离 | 覆盖哪些表 |
|---|---|---|
| 公司 | ACL `domain`：`company_id in company_ids` | 资料部 10 张业务表（`rule` / `field` / `banlist` / `banlist.line` 四类与 SQL 视图 `check.summary` 不加公司域） |
| 部门 | 仅靠"组"（资料组才能看 `qa.doc.*`）；`qa_doc_*` **没有** `department_id` 字段，不做行级部门过滤 | 资料部全部 |
| 密级 | 资料部无 `security_level`；共享层 `qa.batch` / `qa.test` / `qa.spec` 用 `security_level <= user.clearance_level` | `qa_base` |
| 共享层部门隔离 | ACL `domain` 含 `('department_id', 'child_of', user.department_id.id)` | `qa.batch` / `qa.test`（见 `qa_base/security/ir.access.csv:3,4`） |

测试证据：`qa_base/tests/test_permissions.py:43` `test_department_isolation`（A 部用户看不到 B 部批次；3 级密级批次只对 `clearance_level=3` 主管可见）＋ `test_readonly_cannot_write`（只读组建单报错），均通过。

## 5. 写在代码里的业务权限（ACL 管不到）

| 动作 | 限制 | 位置 |
|---|---|---|
| 文档签发 `action_issue` | 仅 `qa_docs.group_docs_manager` 或 `base.group_system`；签发人本身也必须是主管/管理员，外部签发只能填姓名 | `qa_docs/models/qa_doc_document.py:95-126` |
| 字段注册表写入 | 仅主管（录入组只读） | `security/ir.access.csv:22` |
| 禁用清单导入 | 仅主管（录入组只读） | `security/ir.access.csv:25-30` |

## 6. 已知缺口（实测发现，未擅自补）

1. **4 个模型没有系统管理员 ACL 行**：`qa.doc.source.slice`、`qa.doc.ingredient`、`qa.doc.projection`、`qa.doc.rule.run` 只挂了"资料组·录入"。超管（`sudo()`/`base.group_system` 用户）访问这些模型会因 ACL 拒绝而报错，需要补 `*_system` 行。
2. **主管行缺失**：同上 4 个模型 + `qa.doc.formula` / `qa.doc.template` 有主管行而无系统行；由于"主管继承录入"，功能上能用，但权限矩阵不完整。
3. **没有 `ir.rule` 的版本下无法做真正的行级部门隔离**：如果以后资料部也要按部门隔离（一人多部门场景），只能在 ACL `domain` 上加重写型表达式，或给 `qa_doc_*` 加 `department_id` 字段——**属于模型变更，需先定口径**。
4. `qa.doc.rule` / `qa.doc.field` / `qa.doc.banlist` 没有 `company_id` 域，多公司部署时会互相可见；单公司（当前）无影响。

## 7. 变更流程

1. 改 `addons/<module>/security/*.xml` 或 `ir.access.csv`；
2. 跑 `--test-tags /qa_docs`（含权限相关用例）与 `scripts/check_cross_module.py`；
3. 升级后核对：`select m.model, g.name, a.operation, a.domain from ir_access a join ir_model m on m.id=a.model_id where m.model like 'qa.doc.%'`；
4. 共享层改动需 2 人 review（见 `docs/contracts/ownership.md` §0）。

## 8. 变更记录

| 日期 | 变更 | 影响 |
|---|---|---|
| 2026-12-03 | 建文件：实测 `ir.access` 机制、组层级、15 模型 × 3 组矩阵、4 条已知缺口 | 补齐 `docs/contracts/permissions.md` 缺口 |
