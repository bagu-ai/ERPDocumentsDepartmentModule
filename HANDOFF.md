# HANDOFF.md — 项目交接（2026-12-08 更新）

> 给接手的 Agent / 另一个大模型：**先读本文件**，再读 `AGENTS.md`、`CHANGELOG.md`。
> 上一版交接是 2026-12-03（qa_docs 1.5.0、旧分支、旧库名），已过期——以本文件为准。

## 0. 接手 5 分钟（照抄即可跑起来）

```powershell
# 1) 自检：看 PostgreSQL / Odoo / 8069 状态
powershell -ExecutionPolicy Bypass -File D:\odoo20\erp-qc\scripts\dev_check.ps1

# 2) 起环境（自动起 PG、停旧 Odoo、起 8069、打开浏览器）
powershell -ExecutionPolicy Bypass -File D:\odoo20\erp-qc\scripts\dev_start.ps1

# 3) 停 Odoo（不动数据库）
powershell -ExecutionPolicy Bypass -File D:\odoo20\erp-qc\scripts\dev_stop.ps1
```

打开 `http://127.0.0.1:8069/web/login`，登录后：左上角九宫格 →「品管」→ 资料模块 → 批次作业。
版本自查：资料模块 → **系统信息（版本）**，应为 **qa_docs 20.0.1.203.0**。

## 1. 项目现状（2026-12-08）

- 模块：`qa_docs` **20.0.1.203.0**（依赖 qa_base 20.0.1.3.0 / platform_core）
- 功能：一张作业单五步生成 11 份文件（成分核对 xlsx ×2 / PCT ×2 / MSDS ×4 / CoA ×1 / TDS ×2），
  另有文档台账、审核工作台、配方与成分、导入资料归档、系统信息页。
- 仓库：`D:\odoo20\erp-qc`，分支 **main**，GitHub：
  https://github.com/bagu-ai/ERPDocumentsDepartmentModule
- 最近提交：`acea4d7`（版本 tag `qa_docs-20.0.1.203.0` 打在 `f333bdd` 上）
- 测试：**118 项，0 失败**（命令见 §3；2026-12-08 复核连跑 3 次均 118/118）

### 1.1 接手复核记录（2026-12-08 16:20 实测，可直接对照）

| 检查项 | 复核结果 |
|---|---|
| `dev_check.ps1` | PostgreSQL 运行中 / Odoo 2 进程 / 8069 可访问 / 登录页 HTTP 200 / qa_docs 20.0.1.203.0 |
| 自动化测试 | `erp_qc_docs_dev` **118 项 0 失败**（连跑 3 次一致；日志 `D:\odoo20\logs\odoo.log` 搜 `odoo.tests.result`） |
| 桌面三包 | 升级包 v203.0 / 完整部署包 / 离线包 均与 `acea4d7` **逐字节一致**（272 个文件，0 差异、0 缺漏） |
| 分支 | 本地 `main` 已快进到 `acea4d7` 并跟踪 `origin/main`；旧工作线 `feature/qa-docs-extensible` 与之同一提交，已删除 |
| 版本自检页 | http://127.0.0.1:8069/qa/docs/about → 20.0.1.203.0 |

## 2. 环境（这台机器已验证）

| 项 | 值 |
|---|---|
| Odoo | 20.0 CE，`D:\odoo20\src\odoo-bin` |
| Python | `D:\odoo20\venv\Scripts\python.exe` |
| PostgreSQL | `D:\pg17\pgsql\bin`，端口 5432，数据目录 `D:\pg17\data`（不是系统服务，用 pg_ctl 起） |
| 数据库账号 | odoo / odoo |
| **生产库** | **erp_qc_test**（日常开发与验收都用它） |
| 测试库 | erp_qc_dev_dev / erp_qc_docs_dev（跑自动化测试用） |
| 配置 | `D:\odoo20\odoo.conf` |
| addons | `D:\odoo20\erp-qc\addons,D:\odoo20\src\addons` |
| 数据目录 | `D:\odoo20\data`（filestore） |
| 日志 | `D:\odoo20\logs\web_8069.log`（dev_start 用这个；老日志 web_161.log 是历史） |
| 端口 | **8069** |

> 旧 HANDOFF 里的 `erp_qc_dev_all`、`feature/qa-docs-extensible`、`base commit e3a802b` 都已过期。

## 3. 常用命令

```powershell
$py  = "D:\odoo20\venv\Scripts\python.exe"
$bin = "D:\odoo20\src\odoo-bin"
$addons = "D:\odoo20\erp-qc\addons,D:\odoo20\src\addons"

# 升级模块（改完代码必须做）
& $py $bin -c D:\odoo20\odoo.conf -d erp_qc_test --addons-path $addons -u qa_docs --stop-after-init --http-port 8072

# 跑全部测试（用测试库，别用生产库）
& $py $bin -c D:\odoo20\odoo.conf -d erp_qc_docs_dev --addons-path $addons --test-enable --test-tags "/qa_docs" --stop-after-init --http-port 8073
```

改代码后固定动作：**升级 → 起服务 → 打开页面验证 → 跑测试**，不要只改不升级。

## 4. 版本与打包（给别的电脑用）

- 改完代码：`__manifest__.py` 与 `controllers/api_v1.py` 里的 `module_version` 一起加版本号（当前 20.0.1.203.0）。
- 交付包都放桌面（发微信/拷 U 盘）：
  - `成分合规工作台-升级包-v20.0.1.203.0.zip`（1.6 MB，已部署的电脑用，一键升级）
  - `成分合规工作台-完整部署包-20261207.zip`（1.6 MB，新电脑联网部署）
  - `成分合规工作台-离线安装包-20261207.zip`（738 MB，含 Odoo + PostgreSQL 安装程序）
- 打包方式：包内 `addons/` 从 `D:\odoo20\erp-qc\addons` 复制 5 个模块
  （qa_docs / qa_base / platform_core / qa_capsule / qa_flavor），再加脚本与说明，用 7z 或 Compress-Archive 压缩。

## 5. 接手必须知道的坑（都踩过）

1. **Odoo 20 的表单标签是 `<list>` 不是 `<tree>`**；`invisible=` 用表达式。
2. **权限表叫 `ir_access`**（不是 ir_model_access）；ACL 在 `security/ir.access.csv`，
   新模型要同时给 `qa_docs.group_docs_user/manager` 和 `base.group_system` 加行，否则管理员打不开。
3. **search view 不能用非存储计算字段**做 domain。
4. **二进制字段/附件**：Odoo 20 用 `BinaryBytes`/`raw`；`attachment.raw` 是 LocalBinaryFile，取内容用 `.content`。
5. **英文名标题式大写**：`services/docx_writer/naming.en_name`——实词首字母大写，to/of/and 等小词小写；
   PCT/TDS/MSDS 三条出文档路径都走它，改规则要一起看。
6. **页眉编号防呆**：`naming.code_conflict` 在 PCT/MSDS/TDS 生成前比对产品编号，不一致直接报错。
7. **导入资料**：`qa.doc.intake` 存每次导入的原文件与识别结果；CoA 的图复用 coa 字段附件，不要再存一份。
8. **filestore GC 偶发 WinError 5**：日志噪声，不影响功能/测试。
9. **LibreOffice**：查看/打印转 PDF 需要；路径可写系统参数 `qa_docs.soffice_path`。
10. **中文乱码**：PowerShell 输出中文可能显示乱码，文件本身是 UTF-8；判断内容用 read 工具/编辑器。

## 6. 常见“运行失败”排查顺序

| 现象 | 先查什么 | 处理 |
|---|---|---|
| 浏览器打不开 8069 | `dev_check.ps1`：Odoo 进程 0 个、端口不通 | 跑 `dev_start.ps1`；看 `D:\odoo20\logs\web_8069.log` |
| 启动报数据库连不上 | PostgreSQL 进程是否在 | `pg_ctl -D D:\pg17\data start` |
| 页面能开但报权限错 | 当前用户不在资料组 | 管理员账号加到「资料组·录入」，或检查 ACL 的 system 行 |
| 改的代码没生效 | 忘了 `-u qa_docs` | 升级后再起服务，浏览器 Ctrl+Shift+R |
| 模板/打印报错 | LibreOffice 是否装了 | 装 LO 或配 `qa_docs.soffice_path` |
| 端口 8069 被占 | 旧 Odoo 进程没停 | `dev_stop.ps1` 再启动 |

## 7. 下一步（按优先级）

1. 桌面版「成分合规工作台」exe 的源码不在本机，HIU 编号防呆等修复同步不过去——需要源工程。
2. 把「导入资料」的历史（升级前）补录脚本（可选）。
3. 控制器 `api_v1.py` 仍 3000+ 行，可继续拆分页面模板与路由。
4. 每次合并前跑 118 项测试；发包前更新版本号 + 重打三个包。

## 8. Git

- 分支 `main`，远端 https://github.com/bagu-ai/ERPDocumentsDepartmentModule
- 推拉如果代理没开：`git -c http.proxy= -c https.proxy= push`（本机 Clash 在 127.0.0.1:7897）
- 生产库 `erp_qc_test` 的数据不要随便清；测试用独立测试库。
