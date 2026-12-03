[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Label,
    [string]$TargetDb = "",
    [switch]$Force,
    [string]$BackupRoot = "",
    [string]$PgBin = "D:\pg17\pgsql\bin",
    [string]$OdooDataDir = "d:\odoo20\data",
    [string]$PgUser = "odoo",
    [string]$PgHost = "127.0.0.1",
    [string]$PgPassword = "odoo"
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if (-not $BackupRoot) { $BackupRoot = Join-Path $repo "backups" }
$manifestPath = Join-Path $BackupRoot "manifest.csv"
if (-not (Test-Path $manifestPath)) { throw "找不到 manifest：$manifestPath" }

$rows = Import-Csv $manifestPath | Where-Object { $_.label -eq $Label }
if (-not $rows) { throw "找不到快照：$Label" }
$row = $rows[-1]

$dumpPath = Join-Path $BackupRoot $row.dump_file
if (-not (Test-Path $dumpPath)) { throw "找不到 dump：$dumpPath" }
$actualHash = (Get-FileHash $dumpPath -Algorithm SHA256).Hash.ToLower()
if ($row.dump_sha256 -and $actualHash -ne $row.dump_sha256) {
    throw "dump 哈希不一致：$actualHash != $($row.dump_sha256)"
}

$target = if ($TargetDb) { $TargetDb } else { "$($row.db_name)_restore_$Label" }
$inPlace = ($target -eq $row.db_name)
if ($inPlace -and -not $Force) {
    throw "原地恢复会覆盖 $($row.db_name)。先停 Odoo，再加 -Force。"
}
if ($inPlace) {
    $portOpen = Test-NetConnection -ComputerName 127.0.0.1 -Port 8069 -InformationLevel Quiet -WarningAction SilentlyContinue
    if ($portOpen) { throw "8069 端口仍在监听，请先停止 Odoo，再执行原地恢复。" }
}

$env:PGPASSWORD = $PgPassword
$psql = Join-Path $PgBin "psql.exe"
$dropdb = Join-Path $PgBin "dropdb.exe"
$createdb = Join-Path $PgBin "createdb.exe"
$pgrestore = Join-Path $PgBin "pg_restore.exe"

Write-Host "Terminating connections to $target ..."
& $psql -U $PgUser -h $PgHost -d postgres -Atc "select pg_terminate_backend(pid) from pg_stat_activity where datname = '$target' and pid <> pg_backend_pid();" | Out-Null
Write-Host "Recreating $target ..."
$existsRaw = & $psql -U $PgUser -h $PgHost -d postgres -Atc "select 1 from pg_database where datname = '$target';"
$exists = (@($existsRaw) -join "").Trim()
if ($exists -eq "1") {
    & $dropdb -U $PgUser -h $PgHost $target
    if ($LASTEXITCODE -ne 0) { throw "dropdb failed with exit code $LASTEXITCODE" }
}
& $createdb -U $PgUser -h $PgHost -T template0 $target
if ($LASTEXITCODE -ne 0) { throw "createdb failed with exit code $LASTEXITCODE" }

Write-Host "Restoring $dumpPath -> $target ..."
$oldEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $pgrestore -U $PgUser -h $PgHost -d $target --no-owner --no-privileges $dumpPath
$restoreExit = $LASTEXITCODE
$ErrorActionPreference = $oldEap
if ($restoreExit -ne 0) { throw "pg_restore failed with exit code $restoreExit" }

$targetFs = Join-Path $OdooDataDir "filestore\$target"
if (Test-Path $targetFs) {
    $backupFs = "{0}.bak_{1}" -f $targetFs, (Get-Date -Format "yyyyMMdd_HHmmss")
    Write-Host "Moving existing filestore -> $backupFs"
    Rename-Item -Path $targetFs -NewName (Split-Path $backupFs -Leaf)
}
if ($row.filestore_zip) {
    $fsZipPath = Join-Path $BackupRoot $row.filestore_zip
    if (Test-Path $fsZipPath) {
        New-Item -ItemType Directory -Force -Path $targetFs | Out-Null
        Write-Host "Extracting filestore -> $targetFs"
        Expand-Archive -Path $fsZipPath -DestinationPath $targetFs -Force
    }
}

$counts = (& $psql -U $PgUser -h $PgHost -d $target -Atc "select (select count(*) from qa_doc_field) || ',' || (select count(*) from qa_doc_fact) || ',' || (select count(*) from qa_doc_document);").Trim()
$params = (& $psql -U $PgUser -h $PgHost -d $target -Atc "select key || '=' || value from ir_config_parameter where key like 'erp_qc.%' order by key;")

Write-Host ""
Write-Host "Restore complete: $target"
Write-Host "  counts (field,fact,document): $counts"
Write-Host "  version params:"
$params | ForEach-Object { Write-Host "    $_" }
Write-Host ""
Write-Host "Open with:"
Write-Host "  d:\odoo20\venv\Scripts\python.exe d:\odoo20\src\odoo-bin -c d:\odoo20\odoo.conf -d $target --addons-path d:\odoo20\erp-qc\addons,d:\odoo20\src\addons"
