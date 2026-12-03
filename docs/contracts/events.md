# 事件目录（events.md）

> 依据《数据库设计说明书 v1.1》§7.2。本文件是 `scripts/check_events.py` 的登记表：代码里 `plat.event.emit("…")` 的事件名必须出现在下表第一列，否则检查报错。
> 规则：**先改本文件，再改代码**。新增事件、改负载字段、改幂等键都算契约变更，需在 PR 里写清订阅方影响。
> 维护人：资料部（qa_docs）；发布方与订阅方共同确认负载。

## 1. 事件清单

| 事件 | 版本 | 发布方 | 订阅方 | 幂等键 | 负载字段 | 实现状态 |
|---|---|---|---|---|---|---|
| qa.batch.created | 1 | qa_base | qa_flavor、qa_docs、agent_core | batch.name | batch_id、batch_type、name、product_id、lot_no、production_date | 已实现（qa_base/models/qa_batch.py:92） |
| qa.test.completed | 1 | qa_base | qa_docs、agent_core | test.name + judged_at | test_id、batch_id、test_type、result、judged_at、operator_id、measures[] | 已实现（qa_base/models/qa_test.py:270） |
| qa.judgement.approved | 1 | qa_base | qa_docs | judgement_id + revision | 待发布方定义 | 未实现（qa_base 无发布点） |
| qa.batch.released | 1 | qa_base | qa_integration、仓库 | batch_id | 待发布方定义 | 未实现（qa_base 无发布点） |
| qa_flavor.incoming.judged | 1 | qa_flavor | qa_docs、agent_core | incoming_id + revision | 待发布方定义 | 未实现（qa_flavor 无发布点） |
| qa_flavor.sensory.evaluated | 1 | qa_flavor | qa_docs | incoming_id + 日期 | 待发布方定义 | 未实现（qa_flavor 无发布点） |

## 2. 投递与幂等机制（platform_core）

- 发布：`plat.event.emit(event_type, payload, aggregate_model=…, aggregate_id=…, idempotency_key=…, producer=…)`，先落 outbox（`plat.event`，状态 pending）。
- 订阅：一条 `plat.event.consumer` 记录 = `(event_type, model_name, method_name)`，唯一键防重复订阅。
- 投递：`plat.event.dispatch_pending(limit)` 按 `id` 顺序取 pending，逐订阅调用 `env[model_name].method_name(payload)`；成功写 `plat.event.log(state=done)`，失败写 `failed`，同一事件同一订阅只投一次（`unique(event_id, consumer_id)`）。
- 重试：任一订阅失败则事件 attempts+1；累计 5 次置 `failed`。
- 幂等：发布侧由 `unique(event_type, idempotency_key)` 兜底；订阅侧靠 `plat.event.log` 唯一键兜底。

## 3. 资料部（qa_docs）订阅现状

| 事件 | 处理入口 | 状态 |
|---|---|---|
| qa.batch.created | — | 未注册（口径未定） |
| qa.test.completed | — | 未注册（口径已定、映射未定，见 §3.2） |
| qa.judgement.approved | — | 未注册（口径已定：只记日志） |
| qa_flavor.incoming.judged | — | 未注册（口径已定：缺模块静默） |
| qa_flavor.sensory.evaluated | — | 未注册（口径已定：缺模块静默） |

未注册的原因不是漏写：**交接包只规定了"谁是订阅方"，没有规定收到事件后落到哪张表、什么粒度**。落库口径未定前不注册消费者，避免凭空发明业务规则。

### 3.1 已确认的落库口径（2026-12-03，资料部确认）

1. **`qa.test.completed`**：只落 `qa.doc.fact`，**不**自动给已存在的文档补 `qa.doc.check` 待核行。理由：事件负载不带限值来源，凭空造 `pending` 行会直接卡死签发门禁（`qa_doc_document.py:103` 遇 `pending` 拒绝签发）。
2. **`qa.judgement.approved`**：只写 `plat.event.log`（消费即完成），**不**回写 `qa.doc.check.approval_state`。签发权留在资料部主管（`qa_doc_document.py:95`），不接受外部模块代签。
3. **`qa_flavor.incoming.judged` / `qa_flavor.sensory.evaluated`**：注册消费者，但 `qa_flavor` 未安装（单部门库）时处理函数静默返回；只有单库多模块时才真正执行。写法参考 `qa_capsule/models/qa_batch.py:97`：`if "qa.fla.production" not in self.env: return []`。

### 3.2 仍未定、且阻塞实现的一项

`qa.test.completed` 要写 `qa.doc.fact` 就必须给 `field_code`；但负载里只有测量项编码 `measures[]`（如 `cap.pressure`，见 `qa_base/models/qa_measure.py:11`），字段注册表用的却是 `F25` 这类编码（`data/qa_doc_field_data.xml`），**两套编码之间没有映射表，交接包也没规定**。可选方案：

| 方案 | 做法 | 代价 |
|---|---|---|
| A | 发布方在负载里补 `field_code` | 改 `qa_base` 发布点 = 契约变更，需发布方同意 |
| B | 资料部维护 `qa.measure` ↔ `qa.doc.field` 映射（配置数据） | 需业务逐项确认对应关系；新增配置表则超出 §5.5 的 14 张表 |
| C | 暂不落 fact，只记消费日志 | 等于什么都不做，事件白订阅 |

**未选定前不注册该事件的消费者**，避免写入错编码的事实污染文档。

## 4. 变更记录

| 日期 | 变更 | 影响 |
|---|---|---|
| 2026-12-03 | 建文件：按设计书 §7.2 登记 6 条事件；标注 2 条已实现、4 条发布点缺失 | 修复 `check_events.py` 因缺文件退出 1 |
| 2026-12-03 | §3 落定三条订阅口径（test.completed 只写 fact、judgement.approved 只记日志、香精事件缺模块静默）；记录阻塞项：measure 与 field_code 无映射 | 消费者仍未注册，需先定映射 |
