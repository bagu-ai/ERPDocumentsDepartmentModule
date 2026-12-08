# 启动开发环境：PostgreSQL（没起就起）+ Odoo 20（8069）
param(
    [string]$Db = "erp_qc_test",
    [int]$Port = 8069
)
$ErrorActionPreference = "Continue"
$root = "D:\odoo20"

# 1) PostgreSQL
$pg = Get-Process postgres -ErrorAction SilentlyContinue
if (-not $pg) {
    Write-Host "PostgreSQL 没在跑，启动中..."
    & "$root\pg17\pgsql\bin\pg_ctl.exe" -D "$root\pg17\data" -l "$root\pg17\server.log" start
    Start-Sleep -Seconds 3
} else {
    Write-Host "PostgreSQL 已在运行"
}

# 2) 停掉旧 Odoo
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*odoo-bin*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 2

# 3) 起 Odoo
$py = "$root\venv\Scripts\python.exe"
$bin = "$root\src\odoo-bin"
$args = @(
    $bin, "-c", "$root\odoo.conf", "-d", $Db,
    "--addons-path", "$root\erp-qc\addons,$root\src\addons",
    "--http-port", "$Port", "--logfile", "$root\logs\web_$Port.log"
)
Start-Process -FilePath $py -ArgumentList $args -WindowStyle Hidden

$ok = $false
for ($i = 0; $i -lt 120; $i++) {
    if (Test-NetConnection -ComputerName 127.0.0.1 -Port $Port -InformationLevel Quiet -WarningAction SilentlyContinue) { $ok = $true; break }
    Start-Sleep -Seconds 1
}
if ($ok) {
    Write-Host "Odoo 已启动：http://127.0.0.1:$Port/web/login （库 $Db）" -ForegroundColor Green
    Start-Process "http://127.0.0.1:$Port/web/login"
} else {
    Write-Host "Odoo 没起来，看日志：$root\logs\web_$Port.log" -ForegroundColor Red
}