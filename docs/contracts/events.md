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
| qa.test.completed | — | **不注册**（口径已定：事实值由使用者录入，事件不写库，见 §3.2） |
| qa.judgement.approved | — | 未注册（口径已定：只记日志） |
| qa_flavor.incoming.judged | — | 未注册（口径已定：缺模块静默） |
| qa_flavor.sensory.evaluated | — | 未注册（口径已定：缺模块静默） |

未注册的原因不是漏写：**交接包只规定了"谁是订阅方"，没有规定收到事件后落到哪张表、什么粒度**。落库口径未定前不注册消费者，避免凭空发明业务规则。

### 3.1 已确认的落库口径（2026-12-03，资料部确认）

1. **`qa.test.completed`**：**不写任何业务表**（原先「只落 `qa.doc.fact`」的口径已被 §3.2 取代），也**不**给已存在的文档补 `qa.doc.check` 待核行。理由：事件负载不带限值来源，凭空造 `pending` 行会卡死签发门禁（`qa_doc_document.py:103` 遇 `pending` 拒绝签发）。
2. **`qa.judgement.approved`**：只写 `plat.event.log`（消费即完成），**不**回写 `qa.doc.check.approval_state`。签发权留在资料部主管（`qa_doc_document.py:95`），不接受外部模块代签。
3. **`qa_flavor.incoming.judged` / `qa_flavor.sensory.evaluated`**：注册消费者，但 `qa_flavor` 未安装（单部门库）时处理函数静默返回；只有单库多模块时才真正执行。写法参考 `qa_capsule/models/qa_batch.py:97`：`if "qa.fla.production" not in self.env: return []`。

### 3.2 `qa.test.completed` 不自动落事实（2026-12-03 使用者判定）

使用者口径原话：**「粒径 / F07 单粒重 / F25 压破力都是真实测算出来才能填入，商品名是看使用者需要哪一个商品才能确定」**。即事实值由使用者决定，不由事件推断。据此定论：

1. **不注册该事件的消费者，不自动写 `qa.doc.fact`**。负载 `measures[]` 只有测量项编码与测得值，没有"使用者选定的商品"和限值来源；自动落事实等于替使用者定值，会直接写错文档内容。
2. **不需要新建映射表：字段注册表本身已经把"规格"和"实测"分开登记了**（`data/qa_doc_field_data.xml`）：
   - 产品级 `entity_scope=product`：`F06` 粒径（mm）、`F07` 单粒重（mg，note 注明原文区间 21.00±1.50 时 `value_num` 取 21.00、`raw_text` 保留原文）；`F01` 商品名（`required`，text）——由使用者选定是哪一个商品。
   - 检验级 `entity_scope=test`：`F22` 粒径实测 / `F23` 粒径规格 / `F24` 粒径通过率；`F25` 压破力实测 / `F26` 压破力规格 / `F27` 压破力通过率；`F28` 单粒重实测（`qa_doc_field_data.xml:140-209`）。
   - 一个测量项不是对一条事实，而是对"实测 / 规格 / 通过率"三条；其中规格与通过率来自检验记录或客户要求，**事件推不出来**。
3. 事件的正当用法是**提示而非写入**：`qa.test.completed` 落 `plat.event.log`，界面按批次/检验号显示"已有检验、待录入事实"，由使用者点开录入。不改 `qa_base` 发布点，不新增配置表（仍在 §5.5 的 14 张表内）。
4. 原先列的 A/B/C 三案作废：A（发布方补 `field_code`）发布方也无法替使用者定商品；B（建映射表）"一对一"假设本身就错且超表数；C（只记日志）是本结论采用的部分，但不再是"什么都不做"——配合第 3 条做待录提示。

**遗留待办**：第 3 条的"待录入事实"界面尚未实现，属前端范围。

## 4. 变更记录

| 日期 | 变更 | 影响 |
|---|---|---|
| 2026-12-03 | 建文件：按设计书 §7.2 登记 6 条事件；标注 2 条已实现、4 条发布点缺失 | 修复 `check_events.py` 因缺文件退出 1 |
| 2026-12-03 | §3 落定三条订阅口径（test.completed 只写 fact、judgement.approved 只记日志、香精事件缺模块静默）；记录阻塞项：measure 与 field_code 无映射 | 消费者仍未注册，需先定映射 |
| 2026-12-03 | §3.2 依使用者判定改为「`qa.test.completed` 不自动落事实」：值必须真实测算后由使用者录入、商品名由使用者选定；注销 A/B/C 三案，改走待录入提示 | 该事件确定不注册消费者，阻塞解除；新增前端待办（待录入事实界面） |
