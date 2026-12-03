# AGENTS.md — 仓库根目录

> 给 AI 编码 Agent 的目录说明。**修改本目录任何文件前，先读本文件 + 根目录 AGENTS.md + 架构文档对应章节。**

## 1. 本目录做什么

整个品管系统（QA）仓库：Odoo 自定义模块 + Agent 服务 + 部署 + 契约文档。任何修改前先读本文件。

## 2. 文件清单

| 文件 | 作用 |
|---|---|
| .gitignore | 忽略规则。 |
| README.md | 仓库说明：目录、快速启动。 |
| pyproject.toml | ruff 代码检查配置。 |

## 3. 相关目录（跳转）

- 上级：（无，本文件是根）
- 下级：
- [.github/AGENTS.md](./.github/AGENTS.md)
- [addons/AGENTS.md](./addons/AGENTS.md)
- [docs/AGENTS.md](./docs/AGENTS.md)
- [infra/AGENTS.md](./infra/AGENTS.md)
- [scripts/AGENTS.md](./scripts/AGENTS.md)
- [services/AGENTS.md](./services/AGENTS.md)
- 架构文档：[docs/系统技术架构-v1.md](docs/系统技术架构-v1.md)
- 契约目录：[docs/contracts/](docs/contracts/)
- 责任矩阵与协作规则：[docs/contracts/ownership.md](docs/contracts/ownership.md)
- **项目交接（先读）**：[HANDOFF.md](HANDOFF.md)
- 根目录说明：[AGENTS.md](AGENTS.md)

## 4. 修改规则

1. 改模型/字段前读架构 §6.5（命名规范），改完跑 `scripts/check_naming.py`；
2. 跨模块调用前读 `docs/contracts/module-api.md`；新增事件先登记 `docs/contracts/events.md`；
3. 权限相关读 `docs/contracts/permissions.md`；
4. 模块间只通过公开服务或事件交互，禁止直接读写别人表；
5. 改完跑测试与 CI 检查，再提交。
