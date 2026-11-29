# AGENTS.md — scripts

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

运维/开发脚本：安装、种子、历史导入、命名/事件检查。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| backup.sh | 备份脚本：pg_dump + filestore 打包，保留 N 天。 |
| check_agents.py | AGENTS.md 合规检查。 |
| create_admin.py | 创建/重置系统管理员账号（登录名/密码/部门/全部权限组）。 |
| remove_apps.py | 移除 Odoo 应用商店菜单。 |
| recognize_images.py | 批量识别订单图片（视觉模型 → 检验明细）。 |
| fill_order_headers.py | 从图片表头/排产计划补全粒径等订单字段。 |
| check_events.py | 事件目录检查（代码 emit 必须登记）。 |
| check_naming.py | 命名检查（前缀/保留字/长度）。 |
| dev_install.sh | 见文件内容 |
| health_check.sh | 见文件内容 |
| import_history.py | 历史数据导入（大文件流式/分块/断点）。 |
| seed_data.py | 见文件内容 |
| storage_migrate.py | 见文件内容 |

## 3. 相关目录（跳转）

- 上级：[上级目录](../AGENTS.md)
- 下级：无
- 架构文档：[docs/系统技术架构-v1.md](../docs/系统技术架构-v1.md)
- 契约目录：[docs/contracts/](../docs/contracts/)
- 根目录说明：[AGENTS.md](../AGENTS.md)

## 4. 修改规则

1. 改模型/字段前读架构 §6.5（命名规范），改完跑 `scripts/check_naming.py`；
2. 跨模块调用前读 `docs/contracts/module-api.md`；新增事件先登记 `docs/contracts/events.md`；
3. 权限相关读 `docs/contracts/permissions.md`；
4. 模块间只通过公开服务或事件交互，禁止直接读写别人表；
5. 改完跑测试与 CI 检查，再提交。
