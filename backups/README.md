# 数据库快照与回滚

> 目标：改动前留一个整库快照；改错了可以整库盖回去。
> 代码也有独立 git 分支/标签；**恢复数据库时，代码要切到同一个 tag**，否则 Odoo 会按新代码升级旧库。

## 1. 当前快照

- label：`20261129_pilot_qa_docs-20.0.1.2.0`
- 数据库：`erp_qc_test`（37 MB）
- dump：`backups/erp_qc_test_20261129_pilot_qa_docs-20.0.1.2.0.dump`（约 2.6 MB）
- 附件：`backups/filestore_erp_qc_test_20261129_pilot_qa_docs-20.0.1.2.0.zip`
- 代码：分支 `feature/qa-docs-extensible`，commit `fb0f856`，tag `db-snapshot-20261129-pilot`
- 版本参数：`erp_qc.db_version=qa_docs-20.0.1.2.0-pilot`

`backups/manifest.csv` 记录每个快照的 label、模块版本、git 分支/commit/tag、dump 与 filestore 的 SHA-256。

## 2. 改动前先拍一张

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File d:\odoo20\erp-qc\scripts\db_snapshot.ps1 -Label "20261201_before_xxx"
```

脚本会：

1. `pg_dump -Fc` 导出整库；
2. 打包 `data/filestore/<db>` 附件；
3. 计算 dump / filestore 的 SHA-256；
4. 追加 `backups/manifest.csv`。

## 3. 先恢复到新库检查（安全）

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File d:\odoo20\erp-qc\scripts\db_restore.ps1 -Label "20261129_pilot_qa_docs-20.0.1.2.0"
```

默认恢复到 `erp_qc_test_restore_<label>`，不会动原库。确认数据没问题再决定是否原地恢复。

## 4. 原地回滚（会覆盖当前库）

1. 先停 Odoo（8069 端口不能监听）；
2. 切到快照对应的代码（否则新代码会升级旧库）：

```powershell
git -C d:\odoo20\erp-qc switch -c rollback/20261129 db-snapshot-20261129-pilot
```

3. 原地恢复：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File d:\odoo20\erp-qc\scripts\db_restore.ps1 -Label "20261129_pilot_qa_docs-20.0.1.2.0" -TargetDb erp_qc_test -Force
```

4. 启动 Odoo：

```powershell
d:\odoo20\venv\Scripts\python.exe d:\odoo20\src\odoo-bin -c d:\odoo20\odoo.conf -d erp_qc_test --addons-path d:\odoo20\erp-qc\addons,d:\odoo20\src\addons
```

脚本会把当前 filestore 改名为 `*.bak_<时间>`，再解压快照里的附件；旧附件不会直接删除。

## 5. 验证数据库版本

```sql
select key, value from ir_config_parameter where key like 'erp_qc.%' order by key;
```

应能看到 `db_version / git_branch / git_commit / git_tag / snapshot_label / snapshot_at`。

## 6. 边界

- 覆盖：schema + 数据 + `ir_config_parameter` + filestore 附件；
- 不覆盖：PostgreSQL WAL/PITR（任意分钟恢复）、外部对象存储；需要更细粒度时再开 WAL 归档；
- `backups/*.dump`、`*.zip` 不进 git，`manifest.csv` 进 git；dump 请另拷一份到其他磁盘/网盘。
