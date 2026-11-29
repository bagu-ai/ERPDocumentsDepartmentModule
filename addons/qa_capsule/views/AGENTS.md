# AGENTS.md — addons/qa_capsule/views

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

胶囊模块的菜单与视图（M0 只放菜单占位，M1 补物理指标/仪器图页面）。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| menus.xml | 胶囊菜单：胶囊批次、胶囊检验（复用 qa_base 动作）。 |
| qa_batch_views.xml | 批次表单扩展：胶囊头字段。 |
| qa_capsule_data_views.xml | 排产/香精台账列表表单、导入向导、菜单。 |
| qa_capsule_order_views.xml | 订单列表/表单/待建订单菜单。 |
| qa_capsule_physical_import_views.xml | 物理指标导入向导与菜单。 |
| qa_capsule_ledger_import_views.xml | 胶囊台账导入向导与菜单。 |
| qa_capsule_image_import_views.xml | 图片识别向导与菜单。 |
| qa_capsule_flavor_views.xml | 香精主数据列表/表单/批次跳转。 |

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
