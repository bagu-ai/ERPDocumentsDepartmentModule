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
| qa.batch.created | — | 未注册 |
| qa.test.completed | — | 未注册 |
| qa.judgement.approved | — | 未注册 |
| qa_flavor.incoming.judged | — | 未注册 |
| qa_flavor.sensory.evaluated | — | 未注册 |

未注册的原因不是漏写：**交接包只规定了"谁是订阅方"，没有规定收到事件后落到哪张表、什么粒度**。落库口径未定前不注册消费者，避免凭空发明业务规则。待定项：

1. `qa.test.completed` 进来的检验结论，是否要为该批次已存在的文档补 `qa.doc.check` 待核行？还是只写 `qa.doc.fact`？
2. `qa.judgement.approved` 是否只用于更新 `qa.doc.check` 的确认状态？
3. 香精两个事件在单库多模块下才会到达；资料部库（不装 qa_flavor）永远收不到，需不需要做缺省处理？

## 4. 变更记录

| 日期 | 变更 | 影响 |
|---|---|---|
| 2026-12-03 | 建文件：按设计书 §7.2 登记 6 条事件；标注 2 条已实现、4 条发布点缺失 | 修复 `check_events.py` 因缺文件退出 1 |
