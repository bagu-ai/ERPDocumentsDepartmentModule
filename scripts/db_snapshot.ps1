[CmdletBinding()]
param(
    [string]$DbName = "erp_qc_test",
    [string]$Label = "",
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
if (-not $Label) { $Label = Get-Date -Format "yyyyMMdd_HHmmss" }
New-Item -ItemType Directory -Force -Path $BackupRoot | Out-Null

$dumpFile = "${DbName}_${Label}.dump"
$dumpPath = Join-Path $BackupRoot $dumpFile
if (Test-Path $dumpPath) { throw "快照已存在：$dumpPath" }

$env:PGPASSWORD = $PgPassword
$psql = Join-Path $PgBin "psql.exe"
$pgdump = Join-Path $PgBin "pg_dump.exe"
$dbSize = (& $psql -U $PgUser -h $PgHost -d postgres -Atc "select pg_size_pretty(pg_database_size('$DbName'));").Trim()

Write-Host "Dumping $DbName -> $dumpPath"
& $pgdump -U $PgUser -h $PgHost -Fc -d $DbName -f $dumpPath
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed with exit code $LASTEXITCODE" }
$dumpHash = (Get-FileHash $dumpPath -Algorithm SHA256).Hash.ToLower()

$fsZipFile = ""
$fsHash = ""
$srcFs = Join-Path $OdooDataDir "filestore\$DbName"
if ((Test-Path $srcFs) -and (Get-ChildItem $srcFs -Recurse -File | Select-Object -First 1)) {
    $fsZipFile = "filestore_${DbName}_${Label}.zip"
    $fsZipPath = Join-Path $BackupRoot $fsZipFile
    Write-Host "Zipping filestore -> $fsZipPath"
    Compress-Archive -Path (Join-Path $srcFs "*") -DestinationPath $fsZipPath -Force
    $fsHash = (Get-FileHash $fsZipPath -Algorithm SHA256).Hash.ToLower()
}

$gitBranch = (& git -C $repo rev-parse --abbrev-ref HEAD).Trim()
$gitCommit = (& git -C $repo rev-parse --short HEAD).Trim()
$gitTag = "none"
$tagOut = & git -C $repo describe --tags --exact-match 2>$null
if ($LASTEXITCODE -eq 0 -and $tagOut) { $gitTag = ($tagOut | Select-Object -First 1).Trim() }

$moduleVersion = "unknown"
$manifestFile = Join-Path $repo "addons\qa_docs\__manifest__.py"
if (Test-Path $manifestFile) {
    $match = Select-String -Path $manifestFile -Pattern '"version"\s*:\s*"([^"]+)"' | Select-Object -First 1
    if ($match) { $moduleVersion = $match.Matches[0].Groups[1].Value }
}

$manifestPath = Join-Path $BackupRoot "manifest.csv"
$row = [PSCustomObject]@{
    label             = $Label
    created_at        = (Get-Date).ToString("yyyy-MM-ddTHH:mm:sszzz")
    db_name           = $DbName
    db_size           = $dbSize
    module_version    = $moduleVersion
    git_branch        = $gitBranch
    git_commit        = $gitCommit
    git_tag           = $gitTag
    dump_file         = $dumpFile
    dump_sha256       = $dumpHash
    filestore_zip     = $fsZipFile
    filestore_sha256  = $fsHash
    note              = "db snapshot"
}
if (Test-Path $manifestPath) {
    $row | Export-Csv -Path $manifestPath -Append -NoTypeInformation -Encoding UTF8
} else {
    $row | Export-Csv -Path $manifestPath -NoTypeInformation -Encoding UTF8
}

Write-Host ""
Write-Host "Snapshot complete: $Label"
Write-Host "  dump      : $dumpPath"
Write-Host "  sha256    : $dumpHash"
Write-Host "  filestore : $fsZipFile"
Write-Host "  manifest  : $manifestPath"
Write-Host ""
Write-Host "Restore to a new DB (safe):"
Write-Host "  powershell -ExecutionPolicy Bypass -File `"$PSScriptRoot\db_restore.ps1`" -Label `"$Label`""
Write-Host "Restore in place (destructive, stop Odoo first):"
Write-Host "  powershell -ExecutionPolicy Bypass -File `"$PSScriptRoot\db_restore.ps1`" -Label `"$Label`" -TargetDb `"$DbName`" -Force"
