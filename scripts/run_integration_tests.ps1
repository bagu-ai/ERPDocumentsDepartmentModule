[CmdletBinding()]
param(
    [string]$BaseLabel = "20261130_banlists_r6",
    [string]$TestDb = "",
    [switch]$KeepDb,
    [string]$PgBin = "D:\pg17\pgsql\bin",
    [string]$PgUser = "odoo",
    [string]$PgHost = "127.0.0.1",
    [string]$PgPassword = "odoo",
    [string]$Python = "d:\odoo20\venv\Scripts\python.exe",
    [string]$OdooBin = "d:\odoo20\src\odoo-bin",
    [string]$Conf = "d:\odoo20\odoo.conf",
    [string]$Addons = "d:\odoo20\erp-qc\addons,d:\odoo20\src\addons",
    [string]$LogDir = "d:\odoo20\logs"
)

# 三部门联调：从基线恢复一个临时库 -> 安装 qa_integration -> 跑测试 -> 默认删库。
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if (-not $TestDb) { $TestDb = "erp_qc_it_" + (Get-Date -Format "yyyyMMdd_HHmmss") }
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$log = Join-Path $LogDir ("integration_" + $TestDb + ".log")

Write-Host "1/3 从基线 $BaseLabel 恢复测试库 $TestDb ..."
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "db_restore.ps1") `
    -Label $BaseLabel -TargetDb $TestDb -PgBin $PgBin -PgUser $PgUser -PgHost $PgHost -PgPassword $PgPassword
if ($LASTEXITCODE -ne 0) { throw "恢复测试库失败（exit $LASTEXITCODE）" }

Write-Host "2/3 安装 qa_integration 并运行三部门联调测试 ..."
& $Python $OdooBin -c $Conf -d $TestDb --addons-path $Addons `
    -i qa_integration --test-enable --test-tags /qa_integration `
    --stop-after-init --log-level=test --logfile=$log
$code = $LASTEXITCODE
Get-Content $log -Tail 60

Write-Host "3/3 清理 ..."
if (-not $KeepDb) {
    $env:PGPASSWORD = $PgPassword
    & (Join-Path $PgBin "dropdb.exe") -U $PgUser -h $PgHost --if-exists $TestDb
} else {
    Write-Host "已保留测试库：$TestDb"
}

if ($code -ne 0) {
    Write-Host "联调测试失败，日志：$log"
    exit $code
}
Write-Host "联调测试通过，日志：$log"
