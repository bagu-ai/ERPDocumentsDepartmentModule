# 环境自检：PostgreSQL / Odoo 进程 / 8069 / 模块版本
param([int]$Port = 8069)
Write-Host "=== 环境自检 ==="

$pg = Get-Process postgres -ErrorAction SilentlyContinue
Write-Host ("PostgreSQL: " + $(if ($pg) { "运行中" } else { "没在跑" }))

$odoo = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*odoo-bin*" }
Write-Host ("Odoo 进程: " + $(if ($odoo) { $odoo.Count } else { 0 }))

$open = Test-NetConnection -ComputerName 127.0.0.1 -Port $Port -InformationLevel Quiet -WarningAction SilentlyContinue
Write-Host ("端口 " + $Port + ": " + $(if ($open) { "可访问" } else { "不通" }))

if ($open) {
    try {
        $r = Invoke-WebRequest -Uri ("http://127.0.0.1:" + $Port + "/web/login") -UseBasicParsing -TimeoutSec 10
        Write-Host ("登录页: HTTP " + $r.StatusCode)
    } catch { Write-Host ("登录页失败: " + $_.Exception.Message) }
}

$manifest = "D:\odoo20\erp-qc\addons\qa_docs\__manifest__.py"
if (Test-Path $manifest) {
    $ver = (Get-Content $manifest -Encoding UTF8 | Select-String '"version"' | Select-Object -First 1).Line.Trim()
    Write-Host ("qa_docs " + $ver)
}

Write-Host ""
Write-Host "版本页（登录后）：资料模块 → 系统信息（版本） 或 http://127.0.0.1:$Port/qa/docs/about"